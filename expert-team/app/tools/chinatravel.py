import json
from typing import Any
from urllib.parse import urljoin

import httpx

from .spec import ToolInputError, ToolSpec, ToolUpstreamError

MAX_RAW_RESPONSE_CHARS = 12_000


def _empty_schema(properties: dict[str, Any] | None = None,
                  required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties or {},
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def _text(args: dict[str, Any], key: str) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    return str(value)


def _text_or(args: dict[str, Any], key: str, fallback: str) -> str:
    value = _text(args, key)
    return value if value is not None and value.strip() else fallback


def _int(args: dict[str, Any], key: str, fallback: int) -> int:
    value = args.get(key)
    if isinstance(value, bool):
        return fallback
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return fallback


def _nullable_int(args: dict[str, Any], key: str) -> int | None:
    value = args.get(key)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _nullable_float(args: dict[str, Any], key: str) -> float | None:
    value = args.get(key)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _bool(args: dict[str, Any], key: str) -> bool:
    value = args.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return False


def _nullable_bool(args: dict[str, Any], key: str) -> bool | None:
    value = args.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lower = value.strip().lower()
        if lower in ("true", "1", "yes"):
            return True
        if lower in ("false", "0", "no"):
            return False
    return None


def _string_list(args: dict[str, Any], key: str) -> list[str]:
    value = args.get(key)
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if item is not None and str(item).strip()]


def _join(values: list[str]) -> str:
    return ",".join(values)


class ChinaTravelKitClient:
    def __init__(self, base_url: str, timeout_seconds: float,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._timeout = timeout_seconds
        self._transport = transport

    def _url(self, path: str) -> str:
        return urljoin(self._base_url, path.lstrip("/"))

    async def _get(self, path: str, params: dict[str, Any]) -> str:
        cleaned = {k: v for k, v in params.items() if v is not None and v != ""}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                response = await client.get(self._url(path), params=cleaned)
                response.raise_for_status()
                body = response.text
        except httpx.HTTPError as exc:
            raise ToolUpstreamError("china-travel-kit 暂时不可用，请说明限制或改用联网搜索") from exc
        if len(body) > MAX_RAW_RESPONSE_CHARS:
            return body[:MAX_RAW_RESPONSE_CHARS] + "\n...[truncated by backend]"
        return body

    async def cities(self, args: dict[str, Any] | None = None) -> str:
        return await self._get("/cities", {})

    async def search_spots(self, args: dict[str, Any]) -> str:
        params = {
            "q": _text(args, "keyword"),
            "city": _text(args, "city"),
            "category": _text(args, "category"),
            "month": _nullable_int(args, "month"),
            "free": True if _nullable_bool(args, "free_only") is True else None,
            "max_hours": _nullable_float(args, "max_hours"),
        }
        return await self._get("/search", params)

    async def discover_areas(self, args: dict[str, Any]) -> str:
        params = {
            "q": _text(args, "keyword"),
            "city": _text(args, "city"),
            "province": _text(args, "province"),
        }
        return await self._get("/areas", params)

    async def plan_itinerary(self, args: dict[str, Any]) -> str:
        days = max(1, min(_int(args, "days", 1), 14))
        params = {
            "city": _text_or(args, "city", ""),
            "days": days,
            "interests": _join(_string_list(args, "interests")),
        }
        return await self._get("/plan", params)

    async def recommend_trip(self, args: dict[str, Any]) -> str:
        params = {
            "traveler_count": max(1, min(_int(args, "traveler_count", 1), 20)),
            "start_date": _text(args, "start_date"),
            "end_date": _text(args, "end_date"),
            "month": _nullable_int(args, "month"),
            "days": _nullable_int(args, "days"),
            "city": _text(args, "city"),
            "desired_places": _join(_string_list(args, "desired_places")),
            "interests": _join(_string_list(args, "interests")),
            "pace": _text_or(args, "pace", "balanced"),
            "budget": _text_or(args, "budget", "moderate"),
            "mobility": _text_or(args, "mobility", "standard"),
            "children": True if _bool(args, "children") else None,
            "origin_country": _text(args, "origin_country"),
            "requirements": _text(args, "requirements"),
        }
        return await self._get("/recommend", params)

    async def prepare(self, args: dict[str, Any]) -> str:
        month = max(1, min(_int(args, "month", 1), 12))
        params = {"city": _text_or(args, "city", ""), "month": month}
        return await self._get("/prepare", params)

    async def emergency(self, args: dict[str, Any]) -> str:
        return await self._get("/emergency", {"city": _text_or(args, "city", "")})

    async def freshness(self, args: dict[str, Any]) -> str:
        days = max(1, _int(args, "max_age_days", 365))
        return await self._get("/freshness", {"days": days})

    def tool_specs(self) -> list[ToolSpec]:
        error = "china-travel-kit 暂时不可用，请说明限制或改用联网搜索"
        return [
            ToolSpec(
                name="recommend_trip",
                description="china-travel-kit：根据人数、日期、兴趣、节奏、预算匹配已覆盖城市并生成可解释的行程草案。仅覆盖 8 城 alpha 数据。",
                schema=_empty_schema({
                    "traveler_count": {"type": "integer", "minimum": 1, "maximum": 20},
                    "start_date": {"type": "string"},
                    "end_date": {"type": "string"},
                    "month": {"type": "integer", "minimum": 1, "maximum": 12},
                    "days": {"type": "integer", "minimum": 1, "maximum": 14},
                    "city": {"type": "string"},
                    "desired_places": {"type": "array", "items": {"type": "string"}},
                    "interests": {"type": "array", "items": {"type": "string"}},
                    "pace": {"enum": ["relaxed", "balanced", "full"]},
                    "budget": {"enum": ["budget", "moderate", "comfortable"]},
                    "mobility": {"enum": ["standard", "reduced"]},
                    "children": {"type": "boolean"},
                    "origin_country": {"type": "string"},
                    "requirements": {"type": "string"},
                }),
                source="china-travel-kit",
                call=self.recommend_trip,
                error_message=error,
            ),
            ToolSpec(
                name="search_spots",
                description="china-travel-kit：搜索已覆盖城市的景点样本，返回来源、核验日期、票价/预约提示（未知为 null）。",
                schema=_empty_schema({
                    "keyword": {"type": "string"},
                    "city": {"type": "string"},
                    "category": {"type": "string"},
                    "month": {"type": "integer", "minimum": 1, "maximum": 12},
                    "free_only": {"type": "boolean"},
                    "max_hours": {"type": "number", "minimum": 0},
                }),
                source="china-travel-kit",
                call=self.search_spots,
                error_message=error,
            ),
            ToolSpec(
                name="discover_areas",
                description="china-travel-kit：查询住宿区域与景点街区，不包含居民隐私数据。",
                schema=_empty_schema({
                    "keyword": {"type": "string"},
                    "city": {"type": "string"},
                    "province": {"type": "string"},
                }),
                source="china-travel-kit",
                call=self.discover_areas,
                error_message=error,
            ),
            ToolSpec(
                name="plan_itinerary",
                description="china-travel-kit：按城市与天数生成规则化行程草案；天气/路线/实时营业状态需另查高德地图。",
                schema=_empty_schema({
                    "city": {"type": "string"},
                    "days": {"type": "integer", "minimum": 1, "maximum": 14},
                    "interests": {"type": "array", "items": {"type": "string"}},
                }, required=["city"]),
                source="china-travel-kit",
                call=self.plan_itinerary,
                error_message=error,
            ),
            ToolSpec(
                name="get_trip_preparation",
                description="china-travel-kit：按城市与月份返回穿衣、装备、季节风险和交通准备建议；不是实时天气。",
                schema=_empty_schema({
                    "city": {"type": "string"},
                    "month": {"type": "integer", "minimum": 1, "maximum": 12},
                }, required=["city", "month"]),
                source="china-travel-kit",
                call=self.prepare,
                error_message=error,
            ),
            ToolSpec(
                name="get_emergency_help",
                description="china-travel-kit：返回带来源的应急电话与双语使用提示；不替代官方应急服务。",
                schema=_empty_schema({"city": {"type": "string"}}, required=["city"]),
                source="china-travel-kit",
                call=self.emergency,
                error_message=error,
            ),
            ToolSpec(
                name="check_data_freshness",
                description="china-travel-kit：列出未核验或过期记录，回答时必须避免把旧数据当实时信息。",
                schema=_empty_schema({"max_age_days": {"type": "integer", "minimum": 1}}),
                source="china-travel-kit",
                call=self.freshness,
                error_message=error,
            ),
            ToolSpec(
                name="list_covered_cities",
                description="china-travel-kit：列出当前 alpha 数据覆盖的城市；未覆盖城市不要编造景点数据。",
                schema=_empty_schema(),
                source="china-travel-kit",
                call=self.cities,
                error_message=error,
            ),
        ]


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
