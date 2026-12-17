import asyncio
import json

import httpx

from app.experts.definitions import EXPERT_DEFS, available_experts
from app.registry import ToolRegistry
from app.sse import EventSink
from app.tools.catalog import load_catalog
from app.tools.chinatravel import ChinaTravelKitClient
from app.tools.names import ALL_TRAVEL_TOOLS
from conftest import RecordingSink, fake_spec, make_settings


def test_expert_tool_sets_are_pairwise_disjoint_and_complete():
    seen: dict[str, str] = {}
    for expert_id, definition in EXPERT_DEFS.items():
        assert len(set(definition.tools)) == len(definition.tools)
        for tool_name in definition.tools:
            assert tool_name not in seen, f"{tool_name} shared by {seen[tool_name]} and {expert_id}"
            seen[tool_name] = expert_id
    travel_tools = {name for name, owner in seen.items() if owner != "search"}
    assert travel_tools == set(ALL_TRAVEL_TOOLS)
    assert len(travel_tools) == 26
    assert set(seen) - travel_tools == {"deepseek_web_search", "deepseek_read_url"}


def test_27th_tool_call_is_rejected_without_invoking_backend():
    calls = []

    async def scenario():
        sink = RecordingSink()
        settings = make_settings(max_tool_calls=26)
        registry = ToolRegistry(settings, [fake_spec("demo", calls=calls)], sink)
        tool = registry.build_tools(["demo"])[0]
        results = [await tool.ainvoke({"i": i}) for i in range(27)]
        return results, sink

    results, sink = asyncio.run(scenario())
    assert len(calls) == 26
    assert "上限" not in results[25]
    assert "工具调用次数已达上限" in results[26]
    ends = sink.of("tool_end")
    assert len(ends) == 27
    assert ends[25]["ok"] is True
    assert ends[26]["ok"] is False
    assert len(sink.of("tool_start")) == 27


def test_search_and_fetch_budgets_are_independent():
    calls = []

    async def scenario():
        sink = RecordingSink()
        settings = make_settings(max_tool_calls=50, max_search_calls=3, max_fetch_calls=3)
        specs = [
            fake_spec("deepseek_web_search", category="search", source="deepseek", calls=calls),
            fake_spec("deepseek_read_url", category="fetch", source="deepseek", calls=calls),
        ]
        registry = ToolRegistry(settings, specs, sink)
        search_tool = registry.build_tools(["deepseek_web_search"])[0]
        fetch_tool = registry.build_tools(["deepseek_read_url"])[0]
        search_results = [await search_tool.ainvoke({"query": str(i)}) for i in range(4)]
        fetch_results = [await fetch_tool.ainvoke({"url": str(i)}) for i in range(4)]
        return search_results, fetch_results, registry

    search_results, fetch_results, registry = asyncio.run(scenario())
    assert "联网搜索次数已达上限" not in search_results[2]
    assert "联网搜索次数已达上限" in search_results[3]
    assert "网页阅读次数已达上限" not in fetch_results[2]
    assert "网页阅读次数已达上限" in fetch_results[3]
    assert registry.search_used == 3
    assert registry.fetch_used == 3
    assert registry.total_used == 6


def test_synthesis_mentions_unavailable_experts_for_complete_trip():
    from app.contracts import ExpertRequest, TripPlan
    from app.graph.synthesize import build_synthesis_messages

    request = ExpertRequest.model_validate({
        "userMessage": "广州去长沙三天",
        "trip": TripPlan(departureCity="广州", city="长沙",
                         startDate="2026-12-20", endDate="2026-12-22"),
    })
    messages = build_synthesis_messages(
        request, [], [], [], unavailable=["hotel", "ticket"],
    )
    human = messages[-1].content
    assert "本轮不可用的助手" in human
    assert "酒店助手" in human and "门票助手" in human


def test_no_arg_china_travel_kit_tool_invokes_through_registry():
    async def scenario():
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/cities"
            return httpx.Response(200, json=[{"id": "beijing", "name": {"zh": "北京"}}])

        sink = RecordingSink()
        client = ChinaTravelKitClient("http://kit", 1.0, transport=httpx.MockTransport(handler))
        specs = [spec for spec in client.tool_specs() if spec.name == "list_covered_cities"]
        assert len(specs) == 1
        registry = ToolRegistry(make_settings(), specs, sink)
        tool = registry.build_tools(["list_covered_cities"])[0]
        result = await tool.ainvoke({})
        return result, sink

    result, sink = asyncio.run(scenario())
    assert "beijing" in result
    ends = sink.of("tool_end")
    assert len(ends) == 1 and ends[0]["tool"] == "list_covered_cities" and ends[0]["ok"] is True


def test_available_experts_excludes_rollinggo_when_disabled():
    train_tools = {"get_tickets", "get_station_code_of_citys"}
    base = (set(EXPERT_DEFS["itinerary"].tools) | set(EXPERT_DEFS["map"].tools)
            | set(EXPERT_DEFS["weather"].tools) | train_tools)
    experts = available_experts(base, search_enabled=False)
    assert "itinerary" in experts
    assert "transport" in experts
    assert "map" in experts
    assert "weather" in experts
    assert "hotel" not in experts
    assert "ticket" not in experts
    assert "search" not in experts


def test_available_experts_requires_search_enabled_and_both_tools():
    base = set(EXPERT_DEFS["itinerary"].tools) | {"deepseek_web_search", "deepseek_read_url"}
    assert "search" not in available_experts(base, search_enabled=False)
    assert "search" in available_experts(base, search_enabled=True)
    assert "search" not in available_experts(base - {"deepseek_read_url"}, search_enabled=True)


def test_catalog_marks_disabled_rollinggo_and_loads_deepseek_when_configured():
    async def fake_loader(settings):
        return {
            "train": {
                "get_tickets": _FakeRawTool("get-tickets"),
                "not_allowed": _FakeRawTool("delete_everything"),
            },
            "amap": {
                "maps_geo": _FakeRawTool("maps_geo"),
                "maps_weather": _FakeRawTool("maps_weather"),
                "maps_schema_navi": _FakeRawTool("maps_schema_navi"),
            },
            "openmeteo": {
                "search_locations": _FakeRawTool("search_locations"),
                "get_weather_forecast": _FakeRawTool("get_weather_forecast"),
                "get_historical_weather": _FakeRawTool("get_historical_weather"),
            },
            "rollinggo": {},
        }

    settings = make_settings(
        deepseek_api_key="ds-key", rollinggo_mcp_enabled=False, amap_mcp_key="key",
        openmeteo_mcp_enabled=True,
    )
    catalog = asyncio.run(load_catalog(settings, mcp_loader=fake_loader))
    names = catalog.tool_names
    assert "get_tickets" in names
    assert "delete_everything" not in names
    assert "map_geocode" in names
    assert "map_geocode" in EXPERT_DEFS["map"].tools
    assert "maps_geo" not in names
    assert "maps_weather" not in names
    assert "map_weather" not in names
    assert "map_schema_navi" not in names
    assert "weather_search_locations" in names
    assert "weather_forecast" in names
    assert "get_weather_forecast" not in names
    assert "get_historical_weather" not in names
    assert "deepseek_web_search" in names
    assert "searchHotels" not in names
    components = catalog.components(model_configured=True)
    assert components["itinerary"] is True
    assert components["transport"] is True
    assert components["map"] is True
    assert components["weather"] is True
    assert components["hotel"] is False
    assert components["ticket"] is False
    assert components["search"] is True
    assert catalog.ready(model_configured=True) is True
    assert catalog.ready(model_configured=False) is False


def test_mcp_group_retries_transient_startup_failure(monkeypatch):
    from app.tools import mcp as mcp_module

    attempts = []

    class FakeClient:
        def __init__(self, conns):
            self.conns = conns

        async def get_tools(self, server_name):
            attempts.append(server_name)
            if len(attempts) == 1:
                raise RuntimeError("transient")
            return [_FakeRawTool("get_tickets")]

    monkeypatch.setattr(mcp_module.asyncio, "sleep", _no_sleep)
    settings = make_settings(train_mcp_url="http://train/sse")
    loaded = asyncio.run(mcp_module.load_mcp_group("train", settings, lambda conns: FakeClient(conns)))
    assert attempts == ["train", "train"]
    assert list(loaded) == ["get_tickets"]


def test_amap_connection_uses_key_query_and_canonical_aliases():
    from app.tools import mcp as mcp_module

    settings = make_settings(amap_mcp_key="amap-test-key")
    connections = mcp_module.build_connections(settings)
    assert "baidu" not in connections
    conn = connections["amap"]
    assert conn["transport"] == "streamable_http"
    assert conn["url"] == "https://mcp.amap.com/mcp?key=amap-test-key"
    assert mcp_module.canonical_name("amap", "maps_geo") == "map_geocode"
    assert mcp_module.canonical_name("amap", "map_geocode") == "map_geocode"
    assert mcp_module.canonical_name("amap", "maps_direction_transit_integrated") == "map_directions"
    assert mcp_module.canonical_name("amap", "maps_weather") is None
    assert mcp_module.canonical_name("amap", "maps_schema_navi") is None

    loaded = asyncio.run(mcp_module.load_mcp_group(
        "amap", settings,
        lambda conns: _AmapFakeClient([[ _FakeRawTool("maps_geo"), _FakeRawTool("maps_schema_navi") ]]),
    ))
    assert list(loaded) == ["map_geocode"]
    specs = mcp_module.specs_from_mcp("amap", loaded, 20.0)
    assert [spec.name for spec in specs] == ["map_geocode"]
    assert specs[0].source == "amap"
    assert specs[0].error_message.startswith("高德地图")


def test_openmeteo_connection_uses_streamable_http_and_canonical_weather_tools():
    from app.tools import mcp as mcp_module

    disabled = make_settings()
    assert "openmeteo" not in mcp_module.build_connections(disabled)

    settings = make_settings(
        openmeteo_mcp_enabled=True,
        openmeteo_mcp_url="http://openmeteo-mcp:8000",
    )
    connections = mcp_module.build_connections(settings)
    conn = connections["openmeteo"]
    assert conn["transport"] == "streamable_http"
    assert conn["url"] == "http://openmeteo-mcp:8000/mcp"
    assert mcp_module.canonical_name("openmeteo", "search_locations") == "weather_search_locations"
    assert mcp_module.canonical_name("openmeteo", "get_current_weather") == "weather_current"
    assert mcp_module.canonical_name("openmeteo", "get_weather_forecast") == "weather_forecast"
    assert mcp_module.canonical_name("openmeteo", "weather_forecast") == "weather_forecast"
    assert mcp_module.canonical_name("openmeteo", "get_historical_weather") is None

    loaded = asyncio.run(mcp_module.load_mcp_group(
        "openmeteo", settings,
        lambda conns: _AmapFakeClient([[
            _FakeRawTool("search_locations"),
            _FakeRawTool("get_weather_forecast"),
            _FakeRawTool("get_historical_weather"),
        ]]),
    ))
    assert list(loaded) == ["weather_search_locations", "weather_forecast"]
    specs = mcp_module.specs_from_mcp("openmeteo", loaded, 20.0)
    assert [spec.name for spec in specs] == ["weather_search_locations", "weather_forecast"]
    assert all(spec.source == "openmeteo" for spec in specs)
    assert all(spec.error_message.startswith("Open-Meteo") for spec in specs)


class _AmapFakeClient:
    def __init__(self, tools):
        self.tools = list(tools)

    async def get_tools(self, server_name):
        return self.tools.pop(0)


async def _no_sleep(_seconds):
    return None


class _FakeRawTool:
    def __init__(self, name: str) -> None:
        self.name = name
        self.description = f"{name} desc"
        self.args_schema = {"type": "object", "properties": {}}

    async def ainvoke(self, args):
        return json.dumps({"tool": self.name, "args": args})
