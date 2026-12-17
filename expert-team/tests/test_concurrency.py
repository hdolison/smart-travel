import asyncio
import contextlib
import json
import time

from app.contracts import ExpertRequest, TripPlan
from app.graph.build import TeamDependencies, execute_expert_stream
from app.registry import ToolRegistry
from conftest import (
    FakeChatModel,
    FakeChunk,
    RecordingSink,
    RoutedChatModel,
    Slow,
    ai_text,
    fake_spec,
    make_settings,
    usage_meta,
)


def _request(message: str, trip: TripPlan | None = None) -> ExpertRequest:
    data = {"userMessage": message, "systemPrompt": "系统提示"}
    if trip is not None:
        data["trip"] = trip
    return ExpertRequest.model_validate(data)


def _event_positions(sink: RecordingSink) -> dict[tuple[str, str], int]:
    positions: dict[tuple[str, str], int] = {}
    for position, (event, data) in enumerate(sink.events):
        if event in ("agent_start", "agent_end") and data.get("agent"):
            positions[(event, data["agent"])] = position
    return positions


def test_independent_experts_run_concurrently_and_stream_interleaved():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = _request("帮我查长沙到广州的火车票，再看长沙天气")
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("get_tickets", source="train"),
        fake_spec("weather_search_locations", source="openmeteo"),
    ], sink)
    usage = usage_meta(20, 5)
    sub_model = RoutedChatModel({
        "planner": [ai_text(json.dumps({"tasks": [
            {"expert": "transport", "task": "查火车票"},
            {"expert": "weather", "task": "查长沙天气"},
        ]}), usage=usage)],
        "transport": [Slow(0.06, ai_text("车票结果", usage=usage))],
        "weather": [Slow(0.06, ai_text("天气结果", usage=usage))],
    })
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="车票与天气结果汇总。", usage_metadata=usage_meta(30, 10)),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))

    positions = _event_positions(sink)
    first_end = min(positions[("agent_end", "transport")], positions[("agent_end", "weather")])
    assert positions[("agent_start", "transport")] < first_end
    assert positions[("agent_start", "weather")] < first_end
    assert all(d["ok"] for d in sink.of("agent_end"))
    assert "车票与天气结果汇总" in sink.of("delta")[-1]["text"]


def test_weather_finishes_before_itinerary_and_itinerary_receives_weather():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    trip = TripPlan(departureCity="广州", city="长沙",
                    startDate="2026-12-20", endDate="2026-12-22")
    request = _request("帮我规划长沙三天游", trip)
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("plan_itinerary", source="china-travel-kit"),
        fake_spec("weather_search_locations", source="openmeteo"),
    ], sink)
    usage = usage_meta(20, 5)
    sub_model = RoutedChatModel({
        "planner": [ai_text(json.dumps({"tasks": [
            {"expert": "itinerary", "task": "规划行程"},
            {"expert": "weather", "task": "查长沙天气"},
        ]}, ensure_ascii=False), usage=usage)],
        "weather": [Slow(0.05, ai_text("长沙三天晴", usage=usage))],
        "itinerary": [Slow(0.02, ai_text("D1 岳麓山", usage=usage))],
    })
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="汇总完成", usage_metadata=usage_meta(30, 10)),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))

    positions = _event_positions(sink)
    assert positions[("agent_end", "weather")] < positions[("agent_start", "itinerary")]
    itinerary_model = sub_model.models["itinerary"]
    system_text = itinerary_model.stream_messages[0].content
    assert "天气助手结论" in system_text
    assert "长沙三天晴" in system_text


def test_cancellation_marks_all_running_experts_cancelled():
    async def scenario():
        settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
        request = _request("查火车票和天气")
        sink = RecordingSink()
        registry = ToolRegistry(settings, [
            fake_spec("get_tickets", source="train"),
            fake_spec("weather_search_locations", source="openmeteo"),
        ], sink)
        usage = usage_meta(10, 2)
        sub_model = RoutedChatModel({
            "planner": [ai_text(json.dumps({"tasks": [
                {"expert": "transport", "task": "查火车票"},
                {"expert": "weather", "task": "查天气"},
            ]}), usage=usage)],
            "transport": [Slow(5, ai_text("车票结果", usage=usage))],
            "weather": [Slow(5, ai_text("天气结果", usage=usage))],
        })
        synth_model = FakeChatModel(stream_chunks=[FakeChunk(content="汇总")])
        deps = TeamDependencies(
            settings=settings, sink=sink, registry=registry,
            model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
        )
        task = asyncio.create_task(execute_expert_stream(request, deps))
        for _ in range(100):
            if len(sink.of("agent_start")) == 2:
                break
            await asyncio.sleep(0.01)
        assert len(sink.of("agent_start")) == 2
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return sink

    sink = asyncio.run(scenario())
    ends = sink.of("agent_end")
    assert {d["agent"] for d in ends} == {"transport", "weather"}
    assert all(d["status"] == "cancelled" for d in ends)
    assert "done" not in sink.names()
