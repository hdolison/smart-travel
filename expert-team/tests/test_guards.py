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
)
from app.tools.deepseek import DeepSeekClient, validate_url


def test_map_weather_guard_blocks_call_without_location():
    calls = []

    async def scenario():
        settings = make_settings()
        sink = RecordingSink()
        spec = fake_spec("map_weather", calls=calls, source="baidu")
        registry = ToolRegistry(settings, [spec], sink)
        tool = registry.build_tools(["map_weather"])[0]
        result = await tool.ainvoke({"query": "长沙天气"})
        return result, sink

    result, sink = asyncio.run(scenario())
    assert "map_weather 需要 6 位 district_id 或 location" in result
    assert calls == []
    assert sink.names() == ["tool_start", "tool_end"]
    assert sink.of("tool_end")[0]["ok"] is False


def test_map_weather_guard_allows_location_and_district():
    assert validate_map_tool("map_weather", {"location": "112.9,28.2"}) is None
    assert validate_map_tool("map_weather", {"district_id": "430100"}) is None
    assert validate_map_tool("map_weather", {"district_id": " "}) is not None


def test_map_other_guards():
    assert validate_map_tool("map_road_traffic", {}) is not None
    assert validate_map_tool("map_road_traffic", {"model": "road"}) is None
    assert validate_map_tool("map_directions", {"origin": "a"}) is not None
    assert validate_map_tool("map_directions", {"origin": "a", "destination": "b"}) is None
    assert validate_map_tool("map_geocode", {"address": "长沙"}) is None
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
        "status": 0,
        "message": "ok",
        "result": {
            "origin": {"lng": 112.9, "lat": 28.1},
            "destination": {"lng": 112.9, "lat": 28.2},
            "routes": [{
                "distance": 2853,
                "duration": 1705,
                "price": 2,
                "steps": [[{
                    "distance": 1171,
                    "duration": 120,
                    "type": 2,
                    "instruction": "乘坐地铁8号线",
                    "path": "112.957,28.199;" * 500,
                    "start_location": {"lng": 112.9, "lat": 28.1},
                    "vehicle": {"name": "8号线", "start_name": "岳麓山站",
                                "end_name": "橘子洲站", "stop_num": 2, "line_id": ""},
                }]],
            }],
            "taxi": {"detail": [{"total_price": 21}], "remark": "x" * 1000},
        },
    }
    raw = json.dumps([{"type": "text", "text": json.dumps(inner, ensure_ascii=False)}],
                     ensure_ascii=False)
    slim = slim_map_directions_result(raw)
    parsed = json.loads(slim)
    route = parsed["result"]["routes"][0]
    assert route["distance"] == 2853 and route["duration"] == 1705
    assert route["steps"][0][0]["instruction"] == "乘坐地铁8号线"
    assert route["steps"][0][0]["vehicle"]["start_name"] == "岳麓山站"
    assert "taxi" not in parsed["result"]
    assert "path" not in slim and "112.957" not in slim
    assert len(slim) < len(raw)

    async def scenario():
        class NoModelProvider:
            def create(self, **kwargs):
                raise AssertionError("deterministic slim should skip small model")

        settings = make_settings(tool_result_max_chars=8000)
        compressor = ToolResultCompressor(settings, NoModelProvider())
        return await compressor.compress("map_directions", raw)

    result = asyncio.run(scenario())
    assert json.loads(result)["result"]["routes"][0]["steps"][0][0]["instruction"] == "乘坐地铁8号线"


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
    raw = '{"ak=SECRETAK","api_key":"my-key","Authorization":"Bearer abc.def","token": "tok123"}'
    redacted = redact_text(raw)
    for secret in ("SECRETAK", "my-key", "abc.def", "tok123"):
        assert secret not in redacted
    assert "Bearer ***" in redacted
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
