import asyncio
import json

import httpx

from app.registry import ToolRegistry
from conftest import RecordingSink, fake_spec, make_settings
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
