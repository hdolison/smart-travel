import json
import re
from typing import Any

_SENSITIVE_KEY = re.compile(
    r"(?i)\b(ak|api[_-]?key|access[_-]?key|token|secret|password)\b"
    r"(['\"]?\s*[:=]\s*)(['\"]?)[^&\"'\s,}]+"
)
_BEARER = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._\-]+")
_QUERY_AK = re.compile(r"(?i)([?&]ak=)[^&\s\"]+")


def redact_text(text: str) -> str:
    if not text:
        return ""
    redacted = _BEARER.sub("Bearer ***", text)
    redacted = _SENSITIVE_KEY.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}***", redacted)
    redacted = _QUERY_AK.sub(r"\1***", redacted)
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


def validate_map_tool(tool_name: str, args: Any) -> str | None:
    parsed, error = parse_args(args)
    if error is not None:
        return error
    assert parsed is not None
    if tool_name == "map_weather":
        district = parsed.get("district_id")
        location = parsed.get("location")
        has_district = district is not None and str(district).strip() != ""
        has_location = location is not None and str(location).strip() != ""
        if not has_district and not has_location:
            return "map_weather 需要 6 位 district_id 或 location=经度,纬度；请先调用 map_geocode 获取坐标"
    if tool_name == "map_road_traffic" and parsed.get("model") is None:
        return "map_road_traffic 需要 model=road|bound|polygon|around"
    if tool_name == "map_directions":
        if not parsed.get("origin") or not parsed.get("destination"):
            return "map_directions 需要 origin 与 destination"
    if tool_name == "map_search_places" and not parsed.get("query"):
        return "map_search_places 需要 query"
    return None


def error_json(message: str) -> str:
    return json.dumps({"error": message}, ensure_ascii=False)
