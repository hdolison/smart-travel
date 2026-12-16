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


_MAP_STEP_FIELDS = ("distance", "duration", "type", "instruction")
_MAP_VEHICLE_FIELDS = ("name", "start_name", "end_name", "start_time", "end_time", "stop_num")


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


def slim_map_directions_result(text: str) -> str:
    data = _directions_payload(text)
    if not data or data.get("status") not in (None, 0):
        return text
    result = data.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("routes"), list):
        return text
    routes = []
    for route in result["routes"]:
        if not isinstance(route, dict):
            continue
        steps = []
        for group in route.get("steps") or []:
            if not isinstance(group, list):
                continue
            cleaned_group = []
            for step in group:
                if not isinstance(step, dict):
                    continue
                item = {key: step[key] for key in _MAP_STEP_FIELDS if step.get(key) not in (None, "")}
                vehicle = step.get("vehicle")
                if isinstance(vehicle, dict):
                    cleaned_vehicle = {
                        key: vehicle[key] for key in _MAP_VEHICLE_FIELDS
                        if vehicle.get(key) not in (None, "", 0)
                    }
                    if cleaned_vehicle:
                        item["vehicle"] = cleaned_vehicle
                cleaned_group.append(item)
            if cleaned_group:
                steps.append(cleaned_group)
        routes.append({
            key: route[key] for key in ("distance", "duration", "price", "line_price")
            if route.get(key) not in (None, "", [])
        } | {"steps": steps})
    slim = {
        "status": data.get("status", 0),
        "message": data.get("message", "ok"),
        "result": {"routes": routes},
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
