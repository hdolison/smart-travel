import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..contracts import DispatchPlan, DispatchTask, ExpertRequest, TripPlan, UsageTracker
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
    "itinerary": "china-travel-kit 行程草案、景点样本、住宿区域与行前准备（完整行程必选，依赖天气结果）",
    "transport": "12306 车票：城市车站编码、去程/返程余票与票价",
    "map": "百度地图：地理编码、未来 5 天天气、路线规划、路况",
    "hotel": "RollingGo 酒店搜索与详情（实时房价，依赖行程草案）",
    "ticket": "RollingGo 景点门票产品、详情与价格日历（依赖行程草案）",
    "search": "DeepSeek 联网搜索与网页读取（补充最新公开信息）",
}

HARD_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "itinerary": ("map",),
    "hotel": ("itinerary",),
    "ticket": ("itinerary",),
}

TRANSPORT_WORDS = ("火车票", "高铁", "动车", "车次", "12306", "去程", "返程", "单程", "车票", "怎么去", "卧铺", "二等座")
HOTEL_WORDS = ("酒店", "住宿", "住哪", "宾馆", "民宿", "住处")
TICKET_WORDS = ("门票", "景点票", "预约", "票价", "买票")
MAP_WORDS = ("天气", "地图", "路线", "怎么走", "距离", "交通", "导航", "温度", "下雨")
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
    if trip:
        return f"【{label}】结合出行条件（{trip}）完成：{base}"
    return f"【{label}】完成：{base}"


SINGLE_TRIP_SUFFIX = "（已确认单程：只查询去程车票，不查返程车票）"
SINGLE_TRIP_DAYS_QUESTION = (
    "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
    "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
)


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
        add("map")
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
        if _has_any(message, MAP_WORDS):
            add("map")
        if not selected:
            if search_available:
                add("search")
            elif city:
                add("itinerary")
            else:
                for fallback in ("itinerary", "map", "transport", "hotel", "ticket"):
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
    if is_complete_trip(request.trip) and available_set:
        existing = {task.expert: task for task in result}
        trip = request.trip
        departure = (trip.departure_city if trip and trip.departure_city else "").strip()
        city = (trip.city if trip and trip.city else "").strip()
        message = request.user_message or ""
        canonical: list[str] = []
        if "itinerary" in available_set:
            canonical.append("itinerary")
        if ((departure and city and departure != city) or _has_any(message, TRANSPORT_WORDS)) \
                and "transport" in available_set:
            canonical.append("transport")
        for expert_id in ("hotel", "ticket", "map"):
            if expert_id in available_set:
                canonical.append(expert_id)
        if request.search_enabled and "search" in available_set:
            canonical.append("search")
        result = [
            existing.get(expert_id)
            or DispatchTask(expert=expert_id, task=_task_text(expert_id, request))
            for expert_id in canonical
        ]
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
                        days: int | None = None) -> str:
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
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


async def plan_tasks(request: ExpertRequest, available: list[str], model: Any,
                     tracker: UsageTracker, timeout_seconds: float) -> DispatchDecision:
    if not available:
        return DispatchDecision()
    message = request.user_message or ""
    single_trip = _single_trip_mode(request)
    days = extract_trip_days(message) if single_trip else None
    effective_request = request
    adjusted_trip: TripPlan | None = None
    if single_trip:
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
        HumanMessage(content=message + _planner_conditions(effective_request, single_trip, days)),
    ]
    try:
        bound = _bind_json_mode(model)
        response = await asyncio.wait_for(bound.ainvoke(messages), timeout=timeout_seconds)
        prompt_text = messages[0].content + "\n" + messages[1].content
        record_response_usage(tracker, response, prompt_text, message_text(response))
        parsed = parse_plan_text(message_text(response))
        if parsed is not None:
            if parsed.rejected and not single_trip:
                reason = (parsed.reason or "").strip() or "当前出行时间安排不合理，请调整日期后再试。"
                return DispatchDecision(rejected=True, reason=reason, trip=adjusted_trip)
            if parsed.rejected and single_trip:
                log.info("ignoring planner rejection after user confirmed single trip")
            normalized = normalize_tasks(parsed.tasks, effective_request, available)
            if normalized:
                return DispatchDecision(
                    tasks=resolve_dependencies(normalized), trip=adjusted_trip,
                )
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    return DispatchDecision(
        tasks=heuristic_plan(effective_request, available),
        fallback=True,
        trip=adjusted_trip,
    )
