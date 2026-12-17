import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..contracts import DispatchPlan, DispatchTask, ExpertRequest, TripPlan, UsageTracker
from ..domain.city_transport import (
    extract_itinerary_plan,
    is_city_transport_request,
    last_assistant_content,
)
from ..domain.history import clip_text, complete_turns
from ..domain.prompts import BUTLER_PLAN_PROMPT
from ..domain.travel_dates import (
    apply_single_trip_days,
    extract_trip_days,
    parse_trip_dates,
    single_trip_context,
    validate_trip_dates,
)
from ..experts.definitions import EXPERT_DEFS, EXPERT_ORDER, available_experts
from ..model import message_text, record_response_usage

log = logging.getLogger(__name__)

EXPERT_SUMMARIES = {
    "itinerary": "china-travel-kit 行程草案、景点样本、住宿区域与行前准备（依赖天气结果）",
    "transport": "12306 车票：城市车站编码、去程/返程余票与票价",
    "map": "高德地图交通：目的地市内公交/地铁路线与坐标查询；完整行程阶段不调度，用户确认后单独规划市内交通",
    "weather": "Open-Meteo 天气：目的地天气与未来最多 16 天预报；完整行程阶段仅查目的地天气",
    "hotel": "RollingGo 酒店搜索与详情（实时房价，依赖行程草案）",
    "ticket": "RollingGo 景点门票产品、详情与价格日历（依赖行程草案）",
    "search": "DeepSeek 联网搜索与网页读取（补充最新公开信息）",
}

HARD_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "itinerary": ("weather",),
    "hotel": ("itinerary",),
    "ticket": ("itinerary",),
}

TRANSPORT_WORDS = ("火车票", "高铁", "动车", "车次", "12306", "去程", "返程", "单程", "车票", "怎么去", "卧铺", "二等座")
HOTEL_WORDS = ("酒店", "住宿", "住哪", "宾馆", "民宿", "住处")
TICKET_WORDS = ("门票", "景点票", "预约", "票价", "买票")
WEATHER_WORDS = ("天气", "温度", "气温", "下雨", "降水", "冷不冷", "热不热")
MAP_WORDS = ("地图", "路线", "怎么走", "距离", "交通", "导航", "公交", "地铁")
ITINERARY_WORDS = ("行程", "规划", "日游", "几天", "怎么玩", "游玩", "安排", "旅游攻略", "路线")
SEARCH_WORDS = ("最新", "新闻", "搜索", "攻略", "近期", "评价", "推荐", "2026", "2027")


@dataclass
class DispatchDecision:
    tasks: list[DispatchTask] = field(default_factory=list)
    fallback: bool = False
    rejected: bool = False
    clarifying: bool = False
    reason: str = ""
    trip: TripPlan | None = None


def is_complete_trip(trip: TripPlan | None) -> bool:
    return bool(
        trip is not None
        and (trip.city or "").strip()
        and (trip.start_date or "").strip()
        and (trip.end_date or "").strip()
    )


def _trip_text(trip: TripPlan | None) -> str:
    if trip is None:
        return ""
    parts: list[str] = []
    if trip.departure_city:
        parts.append(f"出发城市={trip.departure_city}")
    if trip.city:
        parts.append(f"目的地={trip.city}")
    if trip.start_date or trip.end_date:
        parts.append(f"日期={trip.start_date or '未定'}~{trip.end_date or '未定'}")
    if trip.travelers:
        parts.append(f"人数={trip.travelers}")
    if trip.budget:
        parts.append(f"预算={trip.budget}")
    if trip.pace:
        parts.append(f"节奏={trip.pace}")
    if trip.interests:
        parts.append(f"兴趣={'、'.join(trip.interests)}")
    return "；".join(parts)


def _task_text(expert_id: str, request: ExpertRequest) -> str:
    label = EXPERT_DEFS[expert_id].label if expert_id in EXPERT_DEFS else expert_id
    trip = _trip_text(request.trip)
    base = request.user_message.strip() or "请根据用户问题完成查询"
    city = (request.trip.city or "").strip() if request.trip and request.trip.city else ""
    city_transport = is_city_transport_request(request.user_message or "", request.history)
    if expert_id == "map" and city_transport:
        detail = f"；出行条件：{trip}" if trip else ""
        return (
            f"【{label}】单独规划市内交通：根据上一轮行程按天规划目的地"
            f"{f' {city} ' if city else ''}市内公共交通，每天最多查询 1 次当天主要路线，"
            f"先用 map_geocode 将起终点景点全名转为坐标，再调用 map_directions 查询高德公交/地铁综合路线，"
            f"禁止查询步行/驾车/骑行等其他方式，"
            f"同一路段不要重复查询，不要逐个景点逐段查询"
            f"（起终点必须是目的地市内景点全名，禁止使用出发城市作为起点；"
            f"只做市内交通规划，不要重新规划完整行程{detail}）。用户问题：{base}"
        )
    if expert_id == "map" and city:
        detail = f"；出行条件：{trip}" if trip else ""
        return (
            f"【{label}】查询目的地 {city} 的市内路线"
            f"（路线起终点必须是 {city} 市内地点，出发城市仅作背景{detail}）。用户问题：{base}"
        )
    if expert_id == "weather" and city:
        detail = f"；出行条件：{trip}" if trip else ""
        if is_complete_trip(request.trip):
            return (
                f"【{label}】查询目的地 {city} 的天气（未来最多 16 天预报）"
                f"（仅查询目的地天气，不规划路线{detail}）。用户问题：{base}"
            )
        return (
            f"【{label}】查询目的地 {city} 的天气"
            f"（天气一律以目的地为准，出发城市仅作背景{detail}）。用户问题：{base}"
        )
    if trip:
        return f"【{label}】结合出行条件（{trip}）完成：{base}"
    return f"【{label}】完成：{base}"


SINGLE_TRIP_SUFFIX = "（已确认单程：只查询去程车票，不查返程车票）"
SINGLE_TRIP_DAYS_QUESTION = (
    "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
    "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
)

_SHANGHAI_TZ = timezone(timedelta(hours=8))
_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
HISTORY_BRIEF_TURNS = 3
HISTORY_MESSAGE_MAX_CHARS = 500
CITY_TRANSPORT_PREVIOUS_MAX_CHARS = 4000

_BUDGET_ALIASES = {
    "budget": "budget", "economic": "budget", "economy": "budget", "cheap": "budget", "low": "budget",
    "moderate": "moderate", "mid": "moderate", "medium": "moderate", "standard": "moderate",
    "comfortable": "comfortable", "comfort": "comfortable", "premium": "comfortable",
    "high": "comfortable", "luxury": "comfortable",
}
_PACE_ALIASES = {
    "relaxed": "relaxed", "slow": "relaxed", "easy": "relaxed", "chill": "relaxed",
    "balanced": "balanced", "moderate": "balanced", "normal": "balanced", "standard": "balanced",
    "full": "full", "packed": "full", "intense": "full", "tight": "full",
}


def _today_text() -> str:
    now = datetime.now(_SHANGHAI_TZ)
    return f"[当前日期] {now.date().isoformat()}（{_WEEKDAYS[now.weekday()]}，Asia/Shanghai）"


def _history_brief(history: list[Any] | None, itinerary_only: bool = False) -> str:
    turns = complete_turns(history)[-HISTORY_BRIEF_TURNS:]
    if not turns:
        return ""
    lines = ["[最近对话]"]
    for user, assistant in turns:
        assistant_text = assistant.content
        if itinerary_only:
            assistant_text = extract_itinerary_plan(assistant_text, HISTORY_MESSAGE_MAX_CHARS)
        else:
            assistant_text = clip_text(assistant_text, HISTORY_MESSAGE_MAX_CHARS)
        lines.append(f"用户：{clip_text(user.content, HISTORY_MESSAGE_MAX_CHARS)}")
        lines.append(f"助手：{assistant_text}")
    lines.append("[/最近对话]")
    return "\n".join(lines)


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _normalize_budget(value: Any) -> str | None:
    text = _clean_text(value)
    if not text:
        return None
    lowered = text.lower()
    if lowered in _BUDGET_ALIASES:
        return _BUDGET_ALIASES[lowered]
    if any(word in text for word in ("经济", "省钱", "穷游", "低预算", "预算有限")):
        return "budget"
    if any(word in text for word in ("舒适", "品质", "高端", "豪华", "轻奢", "高档")):
        return "comfortable"
    if any(word in text for word in ("适中", "中等", "常规")):
        return "moderate"
    return lowered


def _normalize_pace(value: Any) -> str | None:
    text = _clean_text(value)
    if not text:
        return None
    lowered = text.lower()
    if lowered in _PACE_ALIASES:
        return _PACE_ALIASES[lowered]
    if any(word in text for word in ("轻松", "休闲", "慢节奏", "松弛")):
        return "relaxed"
    if any(word in text for word in ("紧凑", "充实", "特种兵", "高强度")):
        return "full"
    if any(word in text for word in ("适中", "均衡", "正常")):
        return "balanced"
    return lowered


def _clean_trip(trip: TripPlan | None) -> TripPlan | None:
    if trip is None:
        return None
    travelers = trip.travelers if isinstance(trip.travelers, int) and trip.travelers > 0 else None
    interests: list[str] = []
    for item in trip.interests or []:
        text = str(item).strip()
        if text and text not in interests:
            interests.append(text)
    cleaned = TripPlan(
        departure_city=_clean_text(trip.departure_city),
        city=_clean_text(trip.city),
        start_date=_clean_text(trip.start_date),
        end_date=_clean_text(trip.end_date),
        travelers=travelers,
        budget=_normalize_budget(trip.budget),
        pace=_normalize_pace(trip.pace),
        interests=interests[:8],
    )
    if not any((
        cleaned.departure_city, cleaned.city, cleaned.start_date, cleaned.end_date,
        cleaned.travelers, cleaned.budget, cleaned.pace, cleaned.interests,
    )):
        return None
    return cleaned


def _merge_trip(base: TripPlan | None, extracted: TripPlan | None) -> TripPlan | None:
    cleaned = _clean_trip(extracted)
    if base is None:
        return cleaned
    if cleaned is None:
        return base
    updates: dict[str, Any] = {}
    for name in ("departure_city", "city", "start_date", "end_date", "budget", "pace"):
        value = getattr(cleaned, name)
        if value:
            updates[name] = value
    if cleaned.travelers:
        updates["travelers"] = cleaned.travelers
    if cleaned.interests:
        updates["interests"] = cleaned.interests
    return base.model_copy(update=updates) if updates else base


def _single_trip_mode(request: ExpertRequest) -> bool:
    return single_trip_context(request.user_message or "", request.history)


def _apply_single_trip_constraints(tasks: list[DispatchTask],
                                   request: ExpertRequest,
                                   single_trip: bool | None = None) -> list[DispatchTask]:
    if single_trip is None:
        single_trip = _single_trip_mode(request)
    if not single_trip:
        return tasks
    result: list[DispatchTask] = []
    for task in tasks:
        text = task.task
        if task.expert == "transport" and "不查返程" not in text:
            text = f"{text}{SINGLE_TRIP_SUFFIX}" if text else SINGLE_TRIP_SUFFIX
        result.append(DispatchTask(
            expert=task.expert,
            task=text,
            depends_on=list(task.depends_on),
        ))
    return result


def _has_any(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def resolve_dependencies(tasks: list[DispatchTask]) -> list[DispatchTask]:
    expert_ids = {task.expert for task in tasks}
    graph: dict[str, set[str]] = {expert_id: set() for expert_id in expert_ids}
    deps: dict[str, set[str]] = {expert_id: set() for expert_id in expert_ids}

    def would_cycle(prerequisite: str, task: str) -> bool:
        stack = [task]
        seen: set[str] = set()
        while stack:
            current = stack.pop()
            if current == prerequisite:
                return True
            if current in seen:
                continue
            seen.add(current)
            stack.extend(graph.get(current, ()))
        return False

    for task in tasks:
        for prerequisite in HARD_DEPENDENCIES.get(task.expert, ()):
            if prerequisite in expert_ids and prerequisite != task.expert:
                deps[task.expert].add(prerequisite)
                graph[prerequisite].add(task.expert)

    for task in tasks:
        for prerequisite in task.depends_on:
            if prerequisite not in expert_ids or prerequisite == task.expert:
                continue
            if prerequisite in deps[task.expert]:
                continue
            if would_cycle(prerequisite, task.expert):
                log.warning("dropping cyclic dependency %s -> %s", prerequisite, task.expert)
                continue
            deps[task.expert].add(prerequisite)
            graph[prerequisite].add(task.expert)

    ordered_ids = [expert_id for expert_id in EXPERT_ORDER if expert_id in expert_ids]
    ordered_ids.extend(sorted(expert_id for expert_id in expert_ids if expert_id not in EXPERT_ORDER))
    resolved: list[DispatchTask] = []
    for task in tasks:
        ordered_deps = [expert_id for expert_id in ordered_ids if expert_id in deps[task.expert]]
        resolved.append(DispatchTask(
            expert=task.expert,
            task=task.task,
            depends_on=ordered_deps,
        ))
    return resolved


def heuristic_plan(request: ExpertRequest, available: list[str]) -> list[DispatchTask]:
    available_set = set(available)
    message = request.user_message or ""
    if is_city_transport_request(message, request.history):
        if "map" in available_set:
            return [DispatchTask(expert="map", task=_task_text("map", request))]
        return []
    trip = request.trip
    city = (trip.city if trip and trip.city else "").strip()
    departure = (trip.departure_city if trip and trip.departure_city else "").strip()
    selected: list[str] = []

    def add(expert_id: str) -> None:
        if expert_id in available_set and expert_id not in selected:
            selected.append(expert_id)

    search_available = "search" in available_set and request.search_enabled
    if is_complete_trip(trip):
        add("itinerary")
        if (departure and city and departure != city) or _has_any(message, TRANSPORT_WORDS):
            add("transport")
        add("hotel")
        add("ticket")
        add("weather")
        if search_available:
            add("search")
    else:
        if _has_any(message, ITINERARY_WORDS) or (city and is_complete_trip(trip)):
            add("itinerary")
        if _has_any(message, TRANSPORT_WORDS):
            add("transport")
        if _has_any(message, HOTEL_WORDS):
            add("hotel")
        if _has_any(message, TICKET_WORDS):
            add("ticket")
        if _has_any(message, WEATHER_WORDS):
            add("weather")
        if _has_any(message, MAP_WORDS):
            add("map")
        if not selected:
            if search_available:
                add("search")
            elif city:
                add("itinerary")
            else:
                for fallback in ("itinerary", "weather", "map", "transport", "hotel", "ticket"):
                    if fallback in available_set:
                        add(fallback)
                        break
    tasks = [DispatchTask(expert=expert_id, task=_task_text(expert_id, request))
             for expert_id in selected]
    return resolve_dependencies(_apply_single_trip_constraints(tasks, request))


def normalize_tasks(tasks: list[DispatchTask], request: ExpertRequest,
                    available: list[str]) -> list[DispatchTask]:
    available_set = set(available)
    seen: set[str] = set()
    result: list[DispatchTask] = []
    for task in tasks:
        expert_id = (task.expert or "").strip()
        if expert_id not in EXPERT_DEFS or expert_id not in available_set or expert_id in seen:
            continue
        seen.add(expert_id)
        text = (task.task or "").strip() or _task_text(expert_id, request)
        deps = [dep.strip() for dep in (task.depends_on or []) if dep and dep.strip()]
        result.append(DispatchTask(expert=expert_id, task=text, depends_on=deps))
    if is_city_transport_request(request.user_message or "", request.history):
        if "map" not in available_set:
            return []
        existing_map = next((task for task in result if task.expert == "map"), None)
        text = existing_map.task if existing_map else ""
        if not text or not any(word in text for word in ("市内", "交通", "景点")):
            text = _task_text("map", request)
        return [DispatchTask(expert="map", task=text, depends_on=[])]
    if is_complete_trip(request.trip):
        has_weather = any(task.expert == "weather" for task in result)
        converted: list[DispatchTask] = []
        for task in result:
            if task.expert == "map":
                if not has_weather and "weather" in available_set:
                    converted.append(DispatchTask(
                        expert="weather",
                        task=_task_text("weather", request),
                        depends_on=[dep for dep in task.depends_on if dep != "map"],
                    ))
                    has_weather = True
                continue
            deps = ["weather" if dep == "map" else dep for dep in task.depends_on]
            if task.expert == "itinerary" and "weather" in available_set and "weather" not in deps:
                deps.append("weather")
            text = _task_text("weather", request) if task.expert == "weather" else task.task
            converted.append(DispatchTask(expert=task.expert, task=text, depends_on=deps))
        result = converted
    return _apply_single_trip_constraints(result, request)


def parse_plan_text(raw: str) -> DispatchPlan | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        payload = json.loads(text[start:end + 1])
        return DispatchPlan.model_validate(payload)
    except (ValueError, TypeError):
        return None


def _planner_prompt(available: list[str]) -> str:
    lines = [
        f"- {expert_id}（{EXPERT_DEFS[expert_id].label}）：{EXPERT_SUMMARIES.get(expert_id, '')}"
        for expert_id in available
    ]
    return BUTLER_PLAN_PROMPT.replace("{experts}", "\n".join(lines) if lines else "（无可用助手）")


def _bind_json_mode(model: Any) -> Any:
    bind = getattr(model, "bind", None)
    if callable(bind):
        try:
            return bind(response_format={"type": "json_object"})
        except Exception:  # noqa: BLE001 - provider may not support bind kwargs
            return model
    return model


def _planner_conditions(request: ExpertRequest, single_trip: bool = False,
                        days: int | None = None,
                        city_transport: bool = False) -> str:
    parts: list[str] = []
    trip_text = _trip_text(request.trip)
    if trip_text:
        try:
            parsed = parse_trip_dates(request.trip)
        except ValueError:
            parsed = None
        if parsed is not None:
            start, end = parsed
            trip_text = f"{trip_text}；行程天数={(end - start).days + 1}天"
        parts.append(f"[出行条件] {trip_text}")
    if single_trip:
        days_text = f"游玩天数={days}天；" if days else ""
        parts.append(
            "[单程确认] 用户已确认改为单程：只安排去程车票，不查询返程车票；"
            f"{days_text}不要再按往返交通占用天数判断合理性，也不要因此拒绝。"
        )
    if city_transport:
        parts.append(
            "[市内交通确认] 用户已确认需要规划市内交通：本轮只安排 map 一个助手，"
            "基于上一轮行程按天规划目的地市内公共交通，每天最多查询 1 次主要路线、"
            "只查公交/地铁综合路线（先用 map_geocode 转坐标再调 map_directions），禁止查询步行/驾车等其他方式，不要逐个景点逐段查询；"
            "tasks 只包含 map，不要安排 itinerary/transport/hotel/ticket/search 等其他助手，"
            "不要重新规划完整行程，也不要按往返交通占用天数拒绝。"
        )
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def _planner_human_message(request: ExpertRequest, single_trip: bool,
                           days: int | None, city_transport: bool = False) -> str:
    parts = [request.user_message or ""]
    conditions = _planner_conditions(
        request, single_trip, days, city_transport=city_transport,
    ).strip()
    if conditions:
        parts.append(conditions)
    if city_transport:
        previous = extract_itinerary_plan(
            last_assistant_content(request.history),
            CITY_TRANSPORT_PREVIOUS_MAX_CHARS,
        )
        if previous:
            parts.append(f"[上一轮行程]\n{previous}")
    parts.append(_today_text())
    brief = _history_brief(request.history, itinerary_only=city_transport)
    if brief:
        parts.append(brief)
    return "\n\n".join(part for part in parts if part)


async def plan_tasks(request: ExpertRequest, available: list[str], model: Any,
                     tracker: UsageTracker, timeout_seconds: float) -> DispatchDecision:
    if not available:
        return DispatchDecision()
    message = request.user_message or ""
    city_transport = is_city_transport_request(message, request.history)
    single_trip = False if city_transport else _single_trip_mode(request)
    days = None if city_transport else extract_trip_days(message)
    effective_request = request
    adjusted_trip: TripPlan | None = None
    if city_transport:
        pass
    elif single_trip:
        if days is None:
            date_error = validate_trip_dates(request.trip, message, single_trip=True)
            if date_error:
                return DispatchDecision(rejected=True, reason=date_error)
            return DispatchDecision(clarifying=True, reason=SINGLE_TRIP_DAYS_QUESTION)
        new_trip = apply_single_trip_days(request.trip, days)
        if new_trip is not None and new_trip != request.trip:
            effective_request = request.model_copy(update={"trip": new_trip})
            adjusted_trip = new_trip
        date_error = validate_trip_dates(effective_request.trip, message, single_trip=True)
        if date_error:
            return DispatchDecision(rejected=True, reason=date_error, trip=adjusted_trip)
    else:
        date_error = validate_trip_dates(request.trip, message, single_trip=False)
        if date_error:
            return DispatchDecision(rejected=True, reason=date_error)
    messages = [
        SystemMessage(content=_planner_prompt(available)),
        HumanMessage(content=_planner_human_message(
            effective_request, single_trip, days, city_transport=city_transport,
        )),
    ]
    try:
        bound = _bind_json_mode(model)
        response = await asyncio.wait_for(bound.ainvoke(messages), timeout=timeout_seconds)
        prompt_text = messages[0].content + "\n" + messages[1].content
        record_response_usage(tracker, response, prompt_text, message_text(response))
        parsed = parse_plan_text(message_text(response))
        if parsed is not None:
            merged_trip = _merge_trip(effective_request.trip, parsed.trip)
            if merged_trip is not None and merged_trip != effective_request.trip:
                effective_request = effective_request.model_copy(update={"trip": merged_trip})
                adjusted_trip = merged_trip
            if not city_transport:
                if single_trip and days is not None:
                    recalculated = apply_single_trip_days(effective_request.trip, days)
                    if recalculated is not None and recalculated != effective_request.trip:
                        effective_request = effective_request.model_copy(update={"trip": recalculated})
                        adjusted_trip = recalculated
                date_error = validate_trip_dates(
                    effective_request.trip, message, single_trip=single_trip,
                )
                if date_error:
                    return DispatchDecision(
                        rejected=True, reason=date_error,
                        trip=adjusted_trip or effective_request.trip,
                    )
                if parsed.rejected and not single_trip:
                    reason = (parsed.reason or "").strip() or "当前出行时间安排不合理，请调整日期后再试。"
                    return DispatchDecision(
                        rejected=True, reason=reason,
                        trip=adjusted_trip or effective_request.trip,
                    )
                if parsed.rejected and single_trip:
                    log.info("ignoring planner rejection after user confirmed single trip")
            elif parsed.rejected:
                log.info("ignoring planner rejection for city transport follow-up")
            normalized = normalize_tasks(parsed.tasks, effective_request, available)
            if normalized:
                return DispatchDecision(
                    tasks=resolve_dependencies(normalized),
                    trip=adjusted_trip or effective_request.trip,
                )
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    return DispatchDecision(
        tasks=heuristic_plan(effective_request, available),
        fallback=True,
        trip=adjusted_trip or effective_request.trip,
    )
