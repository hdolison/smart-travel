import json
import re
from typing import Any

_SENSITIVE_KEY = re.compile(
    r"(?i)\b(ak|api[_-]?key|access[_-]?key|token|secret|password)\b"
    r"(['\"]?\s*[:=]\s*)(['\"]?)[^&\"'\s,}]+"
)
_BEARER = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._\-]+")
_QUERY_KEY = re.compile(r"(?i)([?&](?:ak|key|api_key)=)[^&\s\"]+")


def redact_text(text: str) -> str:
    if not text:
        return ""
    redacted = _BEARER.sub("Bearer ***", text)
    redacted = _SENSITIVE_KEY.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}***", redacted)
    redacted = _QUERY_KEY.sub(r"\1***", redacted)
    return redacted


def truncate_result(text: str, max_chars: int) -> str:
    if text is None:
        return ""
    limit = max_chars if max_chars > 0 else 8000
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated by expert-team]"


def sanitize_for_log(text: str, limit: int = 200) -> str:
    if not text:
        return ""
    compact = re.sub(r"\s+", " ", str(text)).strip()
    redacted = redact_text(compact)
    return redacted if len(redacted) <= limit else redacted[:limit]


def summarize_args(args: Any) -> str:
    if args is None:
        raw = "{}"
    elif isinstance(args, str):
        raw = args
    else:
        try:
            raw = json.dumps(args, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        except (TypeError, ValueError):
            raw = str(args)
    return sanitize_for_log(raw)


def parse_args(args: Any) -> tuple[dict[str, Any] | None, str | None]:
    if isinstance(args, dict):
        return args, None
    if args is None or (isinstance(args, str) and not args.strip()):
        return {}, None
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
        except ValueError:
            return None, "参数不是合法 JSON，请按工具 schema 重新调用"
        if not isinstance(parsed, dict):
            return None, "参数必须是 JSON 对象，请按工具 schema 重新调用"
        return parsed, None
    return None, "参数格式不正确，请按工具 schema 重新调用"


def _text_field(parsed: dict[str, Any], field: str) -> str:
    value = parsed.get(field)
    return str(value).strip() if value is not None else ""


def _is_coord(value: str) -> bool:
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?", value))


def validate_map_tool(tool_name: str, args: Any) -> str | None:
    parsed, error = parse_args(args)
    if error is not None:
        return error
    assert parsed is not None
    if tool_name == "map_geocode" and not _text_field(parsed, "address"):
        return "map_geocode 需要 address"
    if tool_name == "map_directions":
        origin = _text_field(parsed, "origin")
        destination = _text_field(parsed, "destination")
        if not origin or not destination:
            return "map_directions 需要 origin 与 destination"
        if not _is_coord(origin) or not _is_coord(destination):
            return "map_directions 的 origin 与 destination 必须是 经度,纬度 坐标；请先调用 map_geocode 获取坐标"
        if not _text_field(parsed, "city") or not _text_field(parsed, "cityd"):
            return "map_directions 需要 city 与 cityd（起终点城市名）"
    if tool_name == "map_search_places" and not _text_field(parsed, "keywords"):
        return "map_search_places 需要 keywords"
    if tool_name == "map_place_details" and not _text_field(parsed, "id"):
        return "map_place_details 需要 id"
    if tool_name == "map_reverse_geocode" and not _text_field(parsed, "location"):
        return "map_reverse_geocode 需要 location=经度,纬度"
    if tool_name == "map_ip_location" and not _text_field(parsed, "ip"):
        return "map_ip_location 需要 ip"
    return None


def _number_field(parsed: dict[str, Any], field: str) -> float | None:
    value = parsed.get(field)
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def validate_weather_tool(tool_name: str, args: Any) -> str | None:
    parsed, error = parse_args(args)
    if error is not None:
        return error
    assert parsed is not None
    if tool_name == "weather_search_locations":
        query = _text_field(parsed, "query")
        if not query:
            return "weather_search_locations 需要 query（英文城市名，如 Changsha、Shantou, China）"
        if _has_cjk(query):
            return (
                "weather_search_locations 的 query 必须使用英文城市名（如 Changsha、Shantou, China），"
                "中文城市名会查不到，请翻译后重试"
            )
        return None
    if tool_name in ("weather_current", "weather_forecast"):
        latitude = _number_field(parsed, "latitude")
        longitude = _number_field(parsed, "longitude")
        if latitude is None or longitude is None:
            return f"{tool_name} 需要数值型 latitude 与 longitude"
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            return f"{tool_name} 的 latitude 需在 -90~90、longitude 需在 -180~180"
        if tool_name == "weather_forecast" and parsed.get("days") is not None:
            days_value = parsed.get("days")
            if isinstance(days_value, bool):
                return "weather_forecast 的 days 必须是 1-16 的整数"
            try:
                numeric_days = float(days_value)
            except (TypeError, ValueError):
                return "weather_forecast 的 days 必须是 1-16 的整数"
            if not numeric_days.is_integer():
                return "weather_forecast 的 days 必须是 1-16 的整数"
            if not 1 <= int(numeric_days) <= 16:
                return "weather_forecast 的 days 必须在 1-16 之间（最多 16 天预报）"
    return None


def error_json(message: str) -> str:
    return json.dumps({"error": message}, ensure_ascii=False)
