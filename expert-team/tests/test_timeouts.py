import asyncio
import json
import time

from app.config import Settings
from app.contracts import ExpertRequest
from app.experts.definitions import EXPERT_DEFS
from app.experts.runner import resolve_expert_timeout
from app.graph.build import TeamDependencies, execute_expert_stream
from app.main import build_streaming_response
from app.registry import ToolRegistry
from app.tools.catalog import ToolCatalog
from conftest import (
    FakeChatModel,
    FakeChunk,
    RecordingSink,
    Slow,
    ai_text,
    ai_tools,
    fake_spec,
    make_settings,
    tool_call,
    usage_meta,
)


class _Provider:
    configured = True


def _timeout_specs():
    return [
        fake_spec("get_station_code_of_citys", source="train"),
        fake_spec("get_tickets", source="train"),
        fake_spec("map_geocode", source="amap"),
        fake_spec("weather_search_locations", source="openmeteo"),
        fake_spec("weather_forecast", source="openmeteo"),
    ]


def test_long_running_experts_use_90_second_timeout():
    settings = Settings()
    for expert_id in ("itinerary", "hotel", "ticket"):
        assert resolve_expert_timeout(settings, EXPERT_DEFS[expert_id]) == 90.0
    assert resolve_expert_timeout(settings, EXPERT_DEFS["transport"]) == 40.0
    assert resolve_expert_timeout(settings, EXPERT_DEFS["map"]) == 40.0
    assert resolve_expert_timeout(settings, EXPERT_DEFS["weather"]) == 40.0
    assert resolve_expert_timeout(settings, EXPERT_DEFS["search"]) == 30.0


def test_expert_timeout_degrades_and_continues_to_next_expert():
    settings = make_settings(
        plan_timeout_seconds=1,
        expert_timeout_seconds=0.05,
        search_expert_timeout_seconds=0.05,
    )
    request = ExpertRequest.model_validate({
        "userMessage": "帮我查长沙到广州的火车票，再看看长沙天气",
        "systemPrompt": "系统提示",
    })
    sink = RecordingSink()
    registry = ToolRegistry(settings, _timeout_specs(), sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({"tasks": [
            {"expert": "transport", "task": "查火车票"},
            {"expert": "weather", "task": "查长沙天气"},
        ]}), usage=usage_meta(10, 2)),
        Slow(0.3, ai_text("车票结果")),
        ai_tools(tool_call("weather_search_locations", {"query": "Changsha", "limit": 1}, "c1"),
                 usage=usage_meta(10, 2)),
        ai_text("长沙明天晴", usage=usage_meta(12, 3)),
    ])
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="火车票未获取到，长沙明天晴。", usage_metadata=usage_meta(20, 5)),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    started = time.monotonic()
    asyncio.run(execute_expert_stream(request, deps))
    assert time.monotonic() - started < 1.0

    ends = {d["agent"]: d for d in sink.of("agent_end")}
    assert ends["transport"]["ok"] is False
    assert ends["transport"]["status"] == "timeout"
    assert ends["weather"]["ok"] is True
    starts = [d["agent"] for d in sink.of("agent_start")]
    assert starts == ["transport", "weather"]
    assert [d["label"] for d in sink.of("agent_start")] == ["车票助手", "天气助手"]
    # synthesis was told about the timeout and still ran
    human = synth_model.stream_messages[-1].content
    assert "查询超时，未获取到结果" in human
    assert "长沙明天晴" in human
    assert sink.names()[-2:] == ["usage", "done"]
    assert any(d["channel"] == "answer" for d in sink.of("delta"))
    assert any(d["agent"] == "weather" and d["channel"] == "answer"
               for d in sink.of("agent_delta"))
    tool_agents = {d["tool"]: d["agent"] for d in sink.of("tool_start")}
    assert tool_agents == {"weather_search_locations": "weather"}


def test_deadline_stops_further_expert_scheduling():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = ExpertRequest.model_validate({
        "userMessage": "帮我查长沙到广州的火车票，再看看长沙天气",
        "systemPrompt": "系统提示",
        "deadlineSeconds": 1,
    })
    sink = RecordingSink()
    registry = ToolRegistry(settings, _timeout_specs(), sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({"tasks": [
            {"expert": "transport", "task": "查火车票"},
            {"expert": "weather", "task": "查长沙天气", "dependsOn": ["transport"]},
        ]}), usage=usage_meta(10, 2)),
        Slow(1.4, ai_text("车票结果")),
    ])
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="时间不足，仅完成部分查询。", usage_metadata=usage_meta(20, 5)),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))

    expert_starts = [d["agent"] for d in sink.of("agent_start")]
    assert expert_starts == ["transport"]
    ends = [d for d in sink.of("agent_end") if d["agent"] == "transport"]
    assert ends[0]["ok"] is False
    human = synth_model.stream_messages[-1].content
    assert "未执行的助手" in human
    assert "天气助手" in human
    assert sink.of("done")[0]["finishReason"] == "stop"


def test_client_disconnect_cancels_graph_task():
    async def scenario():
        settings = make_settings(sse_heartbeat_seconds=0.05)
        catalog = ToolCatalog(specs={s.name: s for s in _timeout_specs()})
        request = ExpertRequest.model_validate({"userMessage": "长沙天气", "systemPrompt": "s"})
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def runner(_request, deps):
            started.set()
            deps.sink.emit("delta", {"channel": "answer", "text": "第一段"})
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        response = build_streaming_response(settings, request, catalog, _Provider(), runner)
        iterator = response.body_iterator
        first = await iterator.__anext__()
        assert "第一段" in first
        await iterator.aclose()
        await asyncio.sleep(0.05)
        return started.is_set(), cancelled.is_set(), response.media_type

    started, cancelled, media_type = asyncio.run(scenario())
    assert started is True
    assert cancelled is True
    assert media_type == "text/event-stream"
