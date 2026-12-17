import asyncio
import time
from dataclasses import dataclass
from typing import Any, Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from ..contracts import ExpertRequest, ExpertResult, UsageTracker
from ..domain.city_transport import (
    extract_itinerary_plan,
    is_city_transport_request,
    last_assistant_content,
)
from ..domain.prompts import MAP_CITY_TRANSPORT_PROMPT
from ..domain.travel_dates import single_trip_context
from ..model import (
    chunk_reasoning_text,
    message_text,
    message_texts,
    record_response_usage,
)
from ..registry import ToolRegistry
from .definitions import EXPERT_DEFS, ExpertDef, available_experts

MAX_CONTEXT_CHARS = 6000
MAX_PRIOR_CHARS = 3000
CITY_TRANSPORT_PREVIOUS_MAX_CHARS = 4000
DeltaCallback = Callable[[str, str], None]


def _is_complete_trip(request: ExpertRequest) -> bool:
    trip = request.trip
    return bool(
        trip is not None
        and (trip.city or "").strip()
        and (trip.start_date or "").strip()
        and (trip.end_date or "").strip()
    )


@dataclass
class ExpertExecution:
    content: str
    ok: bool
    status: str


def _trip_context(request: ExpertRequest) -> str:
    trip = request.trip
    if trip is None:
        return ""
    parts: list[str] = []
    if trip.departure_city:
        parts.append(f"出发城市：{trip.departure_city}")
    if trip.city:
        parts.append(f"目的地：{trip.city}")
    if trip.start_date or trip.end_date:
        parts.append(f"日期：{trip.start_date or '未定'} ~ {trip.end_date or '未定'}")
    if trip.travelers:
        parts.append(f"人数：{trip.travelers}")
    if trip.budget:
        parts.append(f"预算档位：{trip.budget}")
    if trip.pace:
        parts.append(f"节奏：{trip.pace}")
    if trip.interests:
        parts.append(f"兴趣：{'、'.join(trip.interests)}")
    return "；".join(parts)


def build_expert_messages(definition: ExpertDef, task: str, request: ExpertRequest,
                          prior_text: str) -> list[Any]:
    context_parts: list[str] = []
    trip = _trip_context(request)
    if trip:
        context_parts.append(f"[出行条件] {trip}")
    if prior_text:
        context_parts.append(f"[前序助手结论]\n{prior_text[:MAX_PRIOR_CHARS]}")
    single_trip = single_trip_context(request.user_message or "", request.history)
    if definition.id == "transport" and (single_trip or "不查返程" in (task or "")):
        context_parts.append(
            "【单程约束】用户已确认单程出行：只调用一次 get_tickets 查询去程车票，"
            "禁止查询返程车票，也不要推荐返程车次。"
        )
    city_transport = definition.id == "map" and is_city_transport_request(
        request.user_message or "", request.history,
    )
    destination = (request.trip.city or "").strip() if request.trip and request.trip.city else ""
    if definition.id == "map" and destination:
        context_parts.append(
            f"【目的地约束】市内路线一律以目的地 {destination} 为准；"
            f"市内路线的 origin/destination 必须是 {destination} 市内地点，"
            "出发城市仅作背景，禁止作为市内路线 origin。"
        )
    if definition.id == "weather" and destination:
        context_parts.append(
            f"【目的地约束】天气一律以目的地 {destination} 为准，禁止用出发城市代替；"
            f"weather_search_locations 的 query 使用 {destination} 的英文城市名（可带国名），"
            "禁止直接把中文城市名传给该工具。"
        )
    if definition.id == "weather" and _is_complete_trip(request):
        context_parts.append(
            "【天气任务约束】完整行程汇总阶段只查询目的地天气：先调用 weather_search_locations"
            "（query=英文城市名）获取坐标，再调用 weather_forecast（days 最多 16，按需覆盖行程日期）；"
            "禁止调用 map_* 工具，禁止规划路线或市内交通。"
        )
    if city_transport:
        previous = extract_itinerary_plan(
            last_assistant_content(request.history),
            CITY_TRANSPORT_PREVIOUS_MAX_CHARS,
        )
        if previous:
            context_parts.append(f"【上一轮行程方案】\n{previous}")
        context_parts.append(
            "【市内交通专项】本轮按天做目的地市内公共交通规划：先用 map_geocode 将起终点景点全名转为 经度,纬度 坐标，"
            "再调用 map_directions（origin/destination=坐标，city=cityd=目的地城市）；"
            "每天最多调用 1 次 map_directions 查询当天主要公交/地铁路线，禁止查询 walking/driving/riding 等其他方式；"
            "起终点只使用上一轮行程方案中的目的地市内景点全名；"
            "不要重新规划完整行程，不要查询车票、酒店、门票、天气或搜索。"
        )
    system = MAP_CITY_TRANSPORT_PROMPT if city_transport else definition.system_prompt
    if context_parts:
        system = system + "\n\n" + "\n\n".join(context_parts)
    user = (
        f"用户原始问题：{request.user_message}\n\n"
        f"本次分配给你的任务：{task or '请根据用户问题完成你负责的查询'}"
    )
    return [SystemMessage(content=system), HumanMessage(content=user)]


def tool_output_for_llm(content: str) -> str:
    return content or ""


async def _invoke_model(bound: Any, messages: list[Any],
                        on_delta: DeltaCallback | None) -> Any:
    if on_delta is None or not hasattr(bound, "astream"):
        return await bound.ainvoke(messages)
    accumulated: Any = None
    last_usage: dict[str, Any] | None = None
    last_token_usage: dict[str, Any] | None = None
    try:
        async for chunk in bound.astream(messages):
            accumulated = chunk if accumulated is None else accumulated + chunk
            usage = getattr(chunk, "usage_metadata", None)
            if isinstance(usage, dict) and usage:
                last_usage = usage
            meta = getattr(chunk, "response_metadata", None) or {}
            if isinstance(meta, dict):
                token_usage = meta.get("token_usage") or meta.get("usage")
                if isinstance(token_usage, dict) and token_usage:
                    last_token_usage = token_usage
            reasoning = chunk_reasoning_text(chunk)
            if reasoning:
                on_delta("thinking", reasoning)
            text = message_text(chunk)
            if text:
                on_delta("answer", text)
    except Exception:
        if accumulated is None:
            return await bound.ainvoke(messages)
        raise
    if accumulated is None:
        return await bound.ainvoke(messages)
    # Some OpenAI-compatible providers repeat cumulative usage on every chunk;
    # chunk addition would sum them, so keep only the final snapshot.
    if last_usage is not None:
        accumulated = accumulated.model_copy(update={"usage_metadata": last_usage})
    if last_token_usage is not None:
        meta = dict(getattr(accumulated, "response_metadata", None) or {})
        if "usage" in meta:
            meta["usage"] = last_token_usage
        meta["token_usage"] = last_token_usage
        accumulated = accumulated.model_copy(update={"response_metadata": meta})
    return accumulated


async def run_expert(definition: ExpertDef, task: str, request: ExpertRequest,
                     model: Any, registry: ToolRegistry, tracker: UsageTracker,
                     prior_text: str = "", max_iterations: int | None = None,
                     on_delta: DeltaCallback | None = None) -> ExpertExecution:
    tool_names = [name for name in definition.tools if registry.has(name)]
    if not tool_names:
        return ExpertExecution(content="", ok=False, status="error")
    tools = registry.build_tools(tool_names)
    bound = model.bind_tools(tools)
    messages = build_expert_messages(definition, task, request, prior_text)
    limit = max_iterations or 6
    last_text = ""

    for _ in range(limit):
        started = time.monotonic()
        response = await _invoke_model(bound, messages, on_delta)
        output_text = message_text(response)
        prompt_text = message_texts(messages)
        record_response_usage(tracker, response, prompt_text, output_text)
        messages.append(response)
        calls = getattr(response, "tool_calls", None) or []
        if not calls:
            return ExpertExecution(content=output_text.strip(), ok=True, status="ok")
        last_text = output_text.strip() or last_text
        for call in calls:
            name = call.get("name", "")
            call_id = call.get("id") or f"call_{int(time.monotonic() * 1000)}"
            args = call.get("args")
            if not isinstance(args, dict):
                args = {}
            if name in tool_names:
                tool = next(t for t in tools if t.name == name)
                try:
                    result = await tool.ainvoke(args)
                except Exception as exc:  # noqa: BLE001 - surface failure to the model
                    result = f'{{"error":"工具调用失败: {type(exc).__name__}"}}'
                result_text = result if isinstance(result, str) else str(result)
            else:
                result_text = '{"error":"未提供该工具，请只使用已绑定的工具"}'
            messages.append(ToolMessage(content=tool_output_for_llm(result_text),
                                        tool_call_id=call_id, name=name))
    return ExpertExecution(content=last_text or "已达到最大推理轮次，未形成完整结论",
                           ok=True, status="ok")


LONG_RUNNING_EXPERTS = {"itinerary", "hotel", "ticket"}


def resolve_expert_timeout(settings: Any, definition: ExpertDef) -> float:
    if definition.timeout_kind == "search":
        return settings.search_expert_timeout_seconds
    if definition.id in LONG_RUNNING_EXPERTS:
        return settings.long_expert_timeout_seconds
    return settings.expert_timeout_seconds


def expert_label(expert_id: str) -> str:
    definition = EXPERT_DEFS.get(expert_id)
    return definition.label if definition else expert_id


__all__ = [
    "ExpertExecution",
    "run_expert",
    "resolve_expert_timeout",
    "build_expert_messages",
    "available_experts",
]
