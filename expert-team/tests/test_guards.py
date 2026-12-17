import asyncio
import json

import httpx

from app.registry import ToolRegistry
from app.tools.compress import (
    COMPRESS_SYSTEM_PROMPT,
    ToolResultCompressor,
    slim_itinerary_result,
    slim_map_directions_result,
)
from conftest import FakeChatModel, RecordingSink, fake_spec, make_settings
from app.tools.guards import (
    parse_args,
    redact_text,
    summarize_args,
    truncate_result,
    validate_map_tool,
    validate_weather_tool,
)
from app.tools.deepseek import DeepSeekClient, validate_url


def test_weather_search_guard_rejects_chinese_query_without_invoking_backend():
    calls = []

    async def scenario():
        settings = make_settings()
        sink = RecordingSink()
        spec = fake_spec("weather_search_locations", calls=calls, source="openmeteo")
        registry = ToolRegistry(settings, [spec], sink)
        tool = registry.build_tools(["weather_search_locations"])[0]
        chinese = await tool.ainvoke({"query": "长沙"})
        missing = await tool.ainvoke({})
        valid = await tool.ainvoke({"query": "Changsha", "limit": 1})
        return chinese, missing, valid, sink

    chinese, missing, valid, sink = asyncio.run(scenario())
    assert "必须使用英文城市名" in chinese
    assert "weather_search_locations 需要 query" in missing
    assert "Changsha" in valid
    assert len(calls) == 1
    assert calls[0][1] == {"query": "Changsha", "limit": 1}
    assert sink.names() == ["tool_start", "tool_end"] * 3


def test_weather_guards_validate_locations_and_forecast_params():
    assert validate_weather_tool("weather_search_locations", {"query": "Changsha"}) is None
    assert validate_weather_tool("weather_search_locations", {"query": "Shantou, China"}) is None
    assert validate_weather_tool("weather_search_locations", {"query": " "}) is not None
    assert validate_weather_tool("weather_search_locations", {"query": "长沙"}) is not None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709, "days": 16,
    }) is None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709,
    }) is None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709, "days": 17,
    }) is not None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709, "days": 0,
    }) is not None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709, "days": 1.5,
    }) is not None
    assert validate_weather_tool("weather_forecast", {
        "latitude": 28.1987, "longitude": 112.9709, "days": "many",
    }) is not None
    assert validate_weather_tool("weather_forecast", {"latitude": 28.1987}) is not None
    assert validate_weather_tool("weather_forecast", {"latitude": 91, "longitude": 112.9}) is not None
    assert validate_weather_tool("weather_current", {
        "latitude": 28.1987, "longitude": 112.9709,
    }) is None
    assert validate_weather_tool("weather_current", {"latitude": -181, "longitude": 0}) is not None
    assert validate_weather_tool("weather_current", {}) is not None


def test_map_other_guards():
    assert validate_map_tool("map_geocode", {}) is not None
    assert validate_map_tool("map_geocode", {"address": "长沙"}) is None
    assert validate_map_tool("map_directions", {"origin": "a"}) is not None
    assert validate_map_tool("map_directions", {"origin": "a", "destination": "b"}) is not None
    assert validate_map_tool("map_directions", {
        "origin": "112.9,28.2", "destination": "112.9,28.3", "city": "长沙", "cityd": "长沙",
    }) is None
    assert validate_map_tool("map_directions", {
        "origin": "112.9,28.2", "destination": "112.9,28.3",
    }) is not None
    assert validate_map_tool("map_ip_location", {}) is not None
    assert validate_map_tool("map_ip_location", {"ip": "1.1.1.1"}) is None
    assert parse_args("{not json")[1] is not None


def test_truncate_result_appends_marker():
    text = "x" * 20
    assert truncate_result(text, 10) == "x" * 10 + "\n...[truncated by expert-team]"
    assert truncate_result("short", 10) == "short"


def test_registry_compresses_oversized_tool_result_before_truncating():
    seen = []

    class FakeCompressor:
        async def compress(self, tool_name, text):
            seen.append((tool_name, text))
            return "压缩结果：Day 1 / Day 2 / Day 3 全部景点"

    async def scenario():
        settings = make_settings(tool_result_max_chars=10)
        sink = RecordingSink()
        spec = fake_spec("plan_itinerary", result="x" * 50, source="china-travel-kit")
        registry = ToolRegistry(settings, [spec], sink, compressor=FakeCompressor())
        tool = registry.build_tools(["plan_itinerary"])[0]
        return await tool.ainvoke({}), sink

    result, sink = asyncio.run(scenario())
    assert result == "压缩结果：Day 1 / Day 2 / Day 3 全部景点"
    assert "truncated by expert-team" not in result
    assert seen == [("plan_itinerary", "x" * 50)]
    assert sink.of("tool_end")[0]["ok"] is True


def test_registry_falls_back_to_truncate_when_compression_fails():
    class BrokenCompressor:
        async def compress(self, tool_name, text):
            raise RuntimeError("small model unavailable")

    async def scenario():
        settings = make_settings(tool_result_max_chars=10)
        sink = RecordingSink()
        spec = fake_spec("plan_itinerary", result="x" * 50, source="china-travel-kit")
        registry = ToolRegistry(settings, [spec], sink, compressor=BrokenCompressor())
        tool = registry.build_tools(["plan_itinerary"])[0]
        return await tool.ainvoke({})

    result = asyncio.run(scenario())
    assert result == "x" * 10 + "\n...[truncated by expert-team]"


def test_tool_result_compressor_uses_configured_small_model_and_keeps_all_days():
    created = []
    model = FakeChatModel(script=["Day 1 外滩；Day 2 豫园；Day 3 博物馆"])

    class FakeProvider:
        def create(self, **kwargs):
            created.append(kwargs)
            return model

    async def scenario():
        settings = make_settings(tool_result_max_chars=8000, tool_compress_max_tokens=2048)
        compressor = ToolResultCompressor(settings, FakeProvider())
        return await compressor.compress("plan_itinerary", "原始结果" * 3000), model

    result, invoked_model = asyncio.run(scenario())
    assert result == "Day 1 外滩；Day 2 豫园；Day 3 博物馆"
    assert created == [{
        "model": "Qwen/Qwen2.5-7B-Instruct",
        "thinking": False,
        "streaming": False,
        "temperature": 0,
        "max_tokens": 2048,
        "timeout": 20.0,
        "max_retries": 0,
    }]
    messages = invoked_model.invocations[0]
    assert messages[0].content == COMPRESS_SYSTEM_PROMPT
    assert "Day 1、Day 2、Day 3" in COMPRESS_SYSTEM_PROMPT
    assert "plan_itinerary" in messages[1].content
    assert "原始结果" in messages[1].content


def test_slim_map_directions_result_strips_paths_and_skips_small_model():
    inner = {
        "origin": "112.9,28.1",
        "destination": "112.9,28.2",
        "distance": "2853",
        "transits": [{
            "duration": "1705",
            "walking_distance": "300",
            "segments": [
                {
                    "walking": {
                        "origin": "112.9,28.1",
                        "destination": "112.95,28.19",
                        "distance": "300",
                        "duration": "240",
                        "steps": [{
                            "instruction": "步行300米到地铁站",
                            "road": "",
                            "distance": "300",
                            "action": "直行",
                            "assistant_action": "",
                        }],
                    },
                    "bus": {"buslines": [{
                        "name": "地铁8号线",
                        "distance": "2500",
                        "duration": "900",
                        "departure_stop": {"name": "岳麓山站"},
                        "arrival_stop": {"name": "橘子洲站"},
                        "via_stops": [{"name": "x"}] * 20,
                        "polyline": "112.957,28.199;" * 500,
                    }]},
                },
                {"entrance": {"name": "A口"}},
            ],
        }],
        "taxi": {"detail": [{"total_price": 21}], "remark": "x" * 1000},
    }
    raw = json.dumps([{"type": "text", "text": json.dumps(inner, ensure_ascii=False)}],
                     ensure_ascii=False)
    slim = slim_map_directions_result(raw)
    parsed = json.loads(slim)
    transit = parsed["transits"][0]
    assert transit["duration"] == "1705" and transit["walking_distance"] == "300"
    walking = transit["segments"][0]["walking"]
    assert walking["steps"][0]["instruction"] == "步行300米到地铁站"
    bus_line = transit["segments"][0]["bus"][0]
    assert bus_line["name"] == "地铁8号线"
    assert bus_line["departure_stop"] == "岳麓山站"
    assert transit["segments"][1]["entrance"] == "A口"
    assert "taxi" not in parsed and "polyline" not in slim and "112.957" not in slim
    assert len(slim) < len(raw)

    async def scenario():
        class NoModelProvider:
            def create(self, **kwargs):
                raise AssertionError("deterministic slim should skip small model")

        settings = make_settings(tool_result_max_chars=8000)
        compressor = ToolResultCompressor(settings, NoModelProvider())
        return await compressor.compress("map_directions", raw)

    result = asyncio.run(scenario())
    bus = json.loads(result)["transits"][0]["segments"][0]["bus"][0]
    assert bus["name"] == "地铁8号线"


def test_slim_itinerary_result_keeps_all_days_and_spots():
    raw = json.dumps({
        "city": {"zh": "成都", "en": "Chengdu"},
        "days": [
            {"day": 1, "spots": [{"name": {"zh": "A", "en": "A-en"},
                                    "nearby_spots": [{"x": 1}],
                                    "amenities_guidance": {"zh": "long"},
                                    "summary": {"zh": "好看", "en": "nice"}}]},
            {"day": 2, "spots": [{"name": {"zh": "B", "en": "B-en"},
                                    "nearby_spots": [], "amenities_guidance": {}, "summary": {}}]},
            {"day": 3, "spots": [{"name": {"zh": "C", "en": "C-en"},
                                    "nearby_spots": [], "amenities_guidance": {}, "summary": {}}]},
        ],
    }, ensure_ascii=False)
    slim = slim_itinerary_result("plan_itinerary", raw)
    parsed = json.loads(slim)
    assert [day["day"] for day in parsed["days"]] == [1, 2, 3]
    assert [day["spots"][0]["name"] for day in parsed["days"]] == ["A", "B", "C"]
    assert all("nearby_spots" not in spot
               for day in parsed["days"] for spot in day["spots"])
    assert len(slim) < len(raw)


def test_redact_text_hides_keys_and_bearer_tokens():
    raw = ('{"ak=SECRETAK","api_key":"my-key","Authorization":"Bearer abc.def","token": "tok123"}'
           ' https://mcp.amap.com/mcp?key=SECRETAMAPKEY&x=1')
    redacted = redact_text(raw)
    for secret in ("SECRETAK", "my-key", "abc.def", "tok123", "SECRETAMAPKEY"):
        assert secret not in redacted
    assert "Bearer ***" in redacted
    assert "key=***" in redacted
    assert "***" in redacted


def test_summarize_args_truncates_and_redacts():
    summary = summarize_args({"token": "secret-value", "query": "x" * 300})
    assert "secret-value" not in summary
    assert len(summary) <= 200


def test_validate_url_rejects_unsafe_urls():
    async def check(url: str, resolver=None):
        return await validate_url(url, resolver=resolver)

    assert asyncio.run(check("ftp://example.com/a")) == "只允许 http/https 链接"
    assert asyncio.run(check("http://user:pass@example.com/a")) == "链接不能包含用户名或密码"
    assert asyncio.run(check("http://localhost:8000")) == "不允许访问本机地址"
    assert asyncio.run(check("http://127.0.0.1/a")) == "不允许访问本机地址"
    assert asyncio.run(check("http://10.0.0.8/a")) == "不允许访问内网地址"
    assert asyncio.run(check("http://169.254.169.254/latest")) == "不允许访问本机地址"
    assert asyncio.run(check("http://[::1]/a")) == "不允许访问本机地址"
    assert asyncio.run(check("https://example.com/a", resolver=lambda host: ["93.184.216.34"])) is None
    assert asyncio.run(check("https://evil.example.com/a", resolver=lambda host: ["192.168.1.5"])) == "不允许访问内网地址"


def test_deepseek_client_uses_configured_endpoints_and_maps_results():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization"),
                     json.loads(request.content.decode("utf-8"))))
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json={"results": [
                {"title": "T", "url": "https://example.com", "snippet": "s", "summary": "sm",
                 "date": "2026-12-01", "authority": 3}
            ]})
        return httpx.Response(200, json={"title": "Page", "content": "c" * 9000})

    transport = httpx.MockTransport(handler)
    client = DeepSeekClient("https://api.deepseek.com", "key-123", 5, transport=transport,
                            resolver=lambda host: ["93.184.216.34"])

    async def scenario():
        search = await client.search({"query": "长沙 天气", "count": 99})
        fetched = await client.fetch({"url": "https://example.com/page"})

        async def unsafe_fetch():
            try:
                await client.fetch({"url": "http://127.0.0.1/admin"})
            except Exception as exc:  # noqa: BLE001
                return str(exc)
            return None

        blocked = await unsafe_fetch()
        return search, fetched, blocked

    search, fetched, blocked = asyncio.run(scenario())
    mapped = json.loads(search)
    assert mapped[0]["url"] == "https://example.com"
    assert mapped[0]["title"] == "T"
    assert json.loads(fetched)["title"] == "Page"
    assert len(json.loads(fetched)["content"]) > 8000
    assert blocked is not None and "不允许" in blocked
    assert seen[0][1] == "https://api.deepseek.com/v1/tools/search"
    assert seen[0][2] == "Bearer key-123"
    assert seen[0][3]["count"] == 10
    assert seen[0][3]["need_content"] is False
    assert seen[1][1] == "https://api.deepseek.com/v1/tools/fetch"
    assert len(seen) == 2
