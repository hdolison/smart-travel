import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..config import Settings
from ..model import message_text

COMPRESS_SYSTEM_PROMPT = (
    "你是旅行工具结果压缩助手，只做信息提取与压缩。"
    "规则："
    "1. 只能保留原始结果中已有的事实，禁止补充、推测、改写数字或名称。"
    "2. 必须保留所有天/日期以及每一天的全部条目，尤其是多日行程中的 Day 1、Day 2、Day 3 等后续天，"
    "不得只保留前面的天或省略任何景点、时间、时长、地点、价格、状态。"
    "3. 删除重复中英文、长段介绍、来源 URL、重复坐标和冗余修饰，输出紧凑的 Markdown 或精简 JSON。"
    "4. 只输出压缩后的工具结果本身，不要输出解释或额外前后缀。"
)

VERBOSE_SPOT_FIELDS = {"nearby_spots", "amenities_guidance", "sources", "cultural_context"}


def _zh_only(value: Any) -> Any:
    if isinstance(value, dict):
        if isinstance(value.get("zh"), str):
            return value["zh"]
        return {key: _zh_only(item) for key, item in value.items() if key != "en"}
    if isinstance(value, list):
        return [_zh_only(item) for item in value]
    return value


def slim_itinerary_result(tool_name: str, text: str) -> str:
    if tool_name != "plan_itinerary":
        return text
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if not isinstance(data, dict) or not isinstance(data.get("days"), list):
        return text
    days = []
    for day in data["days"]:
        if not isinstance(day, dict):
            continue
        spots = [
            {key: value for key, value in spot.items() if key not in VERBOSE_SPOT_FIELDS}
            for spot in day.get("spots") or []
            if isinstance(spot, dict)
        ]
        days.append({**day, "spots": spots})
    slim = _zh_only({**data, "days": days})
    compact = json.dumps(slim, ensure_ascii=False, separators=(",", ":"))
    return compact if len(compact) < len(text) else text


AMAP_WALK_STEP_FIELDS = ("instruction", "distance", "duration")
AMAP_BUS_LINE_FIELDS = ("name", "duration", "distance")


def _directions_payload(text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if isinstance(data, list):
        for block in data:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                try:
                    data = json.loads(block["text"])
                except ValueError:
                    return None
                break
    return data if isinstance(data, dict) else None


def _amap_stop_name(stop: Any) -> str:
    if isinstance(stop, dict):
        name = stop.get("name")
        if isinstance(name, str):
            return name
    return ""


def slim_map_directions_result(text: str) -> str:
    data = _directions_payload(text)
    if not data or not isinstance(data.get("transits"), list):
        return text
    transits = []
    for transit in data["transits"]:
        if not isinstance(transit, dict):
            continue
        item: dict[str, Any] = {
            key: transit[key] for key in ("duration", "walking_distance")
            if transit.get(key) not in (None, "")
        }
        segments = []
        for segment in transit.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            cleaned: dict[str, Any] = {}
            walking = segment.get("walking")
            if isinstance(walking, dict):
                steps = [
                    {key: step[key] for key in AMAP_WALK_STEP_FIELDS
                     if step.get(key) not in (None, "")}
                    for step in walking.get("steps") or []
                    if isinstance(step, dict) and step.get("instruction")
                ]
                cleaned["walking"] = {
                    key: walking[key] for key in ("distance", "duration")
                    if walking.get(key) not in (None, "")
                } | ({"steps": steps} if steps else {})
            bus = segment.get("bus")
            if isinstance(bus, dict):
                lines = []
                for line in bus.get("buslines") or []:
                    if not isinstance(line, dict):
                        continue
                    entry = {key: line[key] for key in AMAP_BUS_LINE_FIELDS
                             if line.get(key) not in (None, "")}
                    departure = _amap_stop_name(line.get("departure_stop"))
                    arrival = _amap_stop_name(line.get("arrival_stop"))
                    if departure:
                        entry["departure_stop"] = departure
                    if arrival:
                        entry["arrival_stop"] = arrival
                    if entry:
                        lines.append(entry)
                if lines:
                    cleaned["bus"] = lines
            for key in ("entrance", "exit", "railway"):
                value = segment.get(key)
                if isinstance(value, dict) and isinstance(value.get("name"), str):
                    cleaned[key] = value["name"]
            if cleaned:
                segments.append(cleaned)
        item["segments"] = segments
        transits.append(item)
    slim = {
        "origin": data.get("origin"),
        "destination": data.get("destination"),
        "distance": data.get("distance"),
        "transits": transits,
    }
    compact = json.dumps(slim, ensure_ascii=False, separators=(",", ":"))
    return compact if len(compact) < len(text) else text


class ToolResultCompressor:
    def __init__(self, settings: Settings, model_provider: Any | None = None) -> None:
        self._settings = settings
        self._provider = model_provider

    @property
    def enabled(self) -> bool:
        return self._provider is not None and hasattr(self._provider, "create")

    async def compress(self, tool_name: str, text: str) -> str:
        if not self.enabled or not text:
            return ""
        settings = self._settings
        target = max(1000, int(settings.tool_result_max_chars * 0.5))
        payload = slim_itinerary_result(tool_name, text)
        if tool_name == "map_directions":
            payload = slim_map_directions_result(payload)
            if len(payload) <= target:
                return payload
        model = self._provider.create(
            model=settings.compress_model,
            thinking=False,
            streaming=False,
            temperature=0,
            max_tokens=settings.tool_compress_max_tokens,
            timeout=min(settings.http_timeout_seconds, 20.0),
            max_retries=0,
        )
        messages = [
            SystemMessage(content=COMPRESS_SYSTEM_PROMPT),
            HumanMessage(content=(
                f"工具名：{tool_name}\n"
                f"请把下面的原始工具结果压缩为不超过 {target} 字符的完整事实摘要：\n\n{payload}"
            )),
        ]
        response = await model.ainvoke(messages)
        return message_text(response).strip()
