import asyncio
import json

from app.contracts import ExpertRequest
from app.experts.runner import run_expert
from app.experts.definitions import EXPERT_DEFS
from app.graph.build import TeamDependencies, execute_expert_stream
from app.registry import ToolRegistry
from conftest import (
    FakeChatModel,
    FakeChunk,
    RecordingSink,
    ai_text,
    ai_tools,
    fake_spec,
    make_settings,
    tool_call,
    usage_meta,
)


def simple_request(message="长沙明天天气怎么样", **overrides):
    data = {"userMessage": message, "systemPrompt": "系统提示"}
    data.update(overrides)
    return ExpertRequest.model_validate(data)


def test_multi_node_usage_accumulates_across_planner_expert_and_synthesis():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = simple_request()
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("weather_search_locations", source="openmeteo",
                  result="Location: Changsha Coordinates: 28.1987, 112.9709"),
        fake_spec("weather_forecast", source="openmeteo", result="2026-12-18 Sunny 10/2C"),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({"tasks": [{"expert": "weather", "task": "查长沙天气"}]}),
                usage=usage_meta(50, 5)),
        ai_tools(tool_call("weather_search_locations", {"query": "Changsha"}, "c1"),
                 usage=usage_meta(60, 6)),
        ai_text("长沙明天晴", usage=usage_meta(70, 7)),
    ])
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="长沙明天晴。"),
        FakeChunk(content=" 适合出行。", usage_metadata=usage_meta(80, 8, 3)),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    usage = sink.of("usage")
    assert len(usage) == 1
    assert usage[0] == {
        "prompt": 50 + 60 + 70 + 80,
        "completion": 5 + 6 + 7 + 8,
        "reasoning": 3,
        "total": 55 + 66 + 77 + 88,
        "source": "API",
    }
    assert sink.names()[-1] == "done"


def test_missing_usage_metadata_falls_back_to_estimate():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = simple_request()
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("weather_search_locations", source="openmeteo"),
        fake_spec("weather_forecast", source="openmeteo"),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({"tasks": [{"expert": "weather", "task": "查天气"}]})),
        ai_tools(tool_call("weather_search_locations", {"query": "Changsha"}, "c1")),
        ai_text("长沙明天晴"),
    ])
    synth_model = FakeChatModel(stream_chunks=[FakeChunk(content="长沙明天晴，适合出行。")])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    usage = sink.of("usage")[0]
    assert usage["source"] == "ESTIMATE"
    assert usage["total"] > 0
    assert usage["prompt"] > 0
    assert usage["completion"] > 0
    assert sink.names()[-1] == "done"


def test_error_path_emits_usage_before_error_and_no_done():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = simple_request()
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("weather_search_locations", source="openmeteo"),
        fake_spec("weather_forecast", source="openmeteo"),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({"tasks": [{"expert": "weather", "task": "查天气"}]}),
                usage=usage_meta(10, 2)),
        ai_text("长沙明天晴", usage=usage_meta(20, 3)),
    ])
    synth_model = FakeChatModel(stream_chunks=[RuntimeError("upstream failed Bearer secret-token")])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    names = sink.names()
    assert names[-2:] == ["usage", "error"]
    assert "done" not in names
    usage = sink.of("usage")[0]
    assert usage["total"] == 35
    error = sink.of("error")[0]
    assert error["code"] == "EXPERT_ERROR"
    assert "secret-token" not in error["message"]


def test_single_expert_runner_none_usage_still_succeeds_with_tool():
    settings = make_settings()
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("weather_search_locations", source="openmeteo"),
        fake_spec("weather_forecast", source="openmeteo"),
    ], sink)
    model = FakeChatModel([
        ai_tools(tool_call("weather_search_locations", {"query": "Changsha"}, "c1")),
        ai_text("查询完成"),
    ])
    from app.contracts import UsageTracker
    tracker = UsageTracker()
    execution = asyncio.run(run_expert(
        EXPERT_DEFS["weather"], "查长沙天气", simple_request(), model, registry, tracker,
        max_iterations=6,
    ))
    assert execution.ok is True
    assert execution.status == "ok"
    assert execution.content == "查询完成"
    assert tracker.snapshot()["source"] == "ESTIMATE"
    assert sink.names() == ["tool_start", "tool_end"]
    assert len(sink.of("tool_start")) == 1
    assert len(sink.of("tool_end")) == 1


def test_streamed_chunks_with_cumulative_usage_are_not_summed():
    from langchain_core.messages import AIMessageChunk

    from app.contracts import UsageTracker

    class CumulativeUsageModel:
        def bind_tools(self, tools, **kwargs):
            return self

        async def astream(self, messages, **kwargs):
            yield AIMessageChunk(content="长沙", usage_metadata=usage_meta(35, 1, 1))
            yield AIMessageChunk(content="晴", usage_metadata=usage_meta(35, 2, 2))

    settings = make_settings()
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("weather_search_locations", source="openmeteo"),
        fake_spec("weather_forecast", source="openmeteo"),
    ], sink)
    tracker = UsageTracker()
    deltas = []
    execution = asyncio.run(run_expert(
        EXPERT_DEFS["weather"], "查长沙天气", simple_request(), CumulativeUsageModel(),
        registry, tracker, on_delta=lambda channel, text: deltas.append((channel, text)),
    ))
    assert execution.ok is True
    assert execution.content == "长沙晴"
    assert deltas == [("answer", "长沙"), ("answer", "晴")]
    assert tracker.snapshot() == {
        "prompt": 35,
        "completion": 2,
        "reasoning": 2,
        "total": 37,
        "source": "API",
    }
