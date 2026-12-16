import asyncio
import json

from app.contracts import ExpertRequest, HistoryMessage, TripPlan
from app.graph.build import TeamDependencies, execute_expert_stream
from app.registry import ToolRegistry
from conftest import (
    FakeChatModel,
    FakeChunk,
    RecordingSink,
    ai_text,
    fake_spec,
    make_settings,
)


def single_trip_request(message: str, history=None, trip=None) -> ExpertRequest:
    return ExpertRequest.model_validate({
        "userMessage": message,
        "trip": trip or TripPlan(
            departureCity="广州", city="长沙",
            startDate="2026-12-20", endDate="2026-12-21",
        ),
        "history": history or [],
    })


def test_graph_asks_single_trip_days_without_dispatching():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = single_trip_request("好的，改为单程")
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("get_tickets", source="train", result='{"trains":[]}'),
    ], sink)
    sub_model = FakeChatModel([])
    synth_model = FakeChatModel([])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    assert sink.of("agent_start") == []
    assert sink.of("agent_end") == []
    statuses = sink.of("butler_status")
    assert any(
        item["phase"] == "clarifying" and "单程游玩几天" in item["text"]
        for item in statuses
    )
    answers = "".join(
        item["text"] for item in sink.of("delta") if item["channel"] == "answer"
    )
    assert "单程游玩几天" in answers
    assert "不查询返程车票" in answers
    assert sub_model.invocations == []
    assert sub_model.stream_messages is None
    assert synth_model.stream_messages is None
    assert sink.names()[-2:] == ["usage", "done"]


def test_graph_follow_up_days_plans_with_effective_dates_and_single_trip_constraint():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    history = [
        HistoryMessage(role="user", content="好的，改为单程"),
        HistoryMessage(role="assistant", content=(
            "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
            "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
        )),
    ]
    request = single_trip_request("玩3天", history=history)
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("get_tickets", source="train", result='{"trains":[]}'),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({
            "rejected": False,
            "reason": "",
            "tasks": [{"expert": "transport", "task": "查广州到长沙去程车票"}],
        }, ensure_ascii=False)),
        ai_text("去程 G600 二等座有票"),
    ])
    synth_model = FakeChatModel(stream_chunks=[FakeChunk(content="已为您查到去程车票。")])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    assert len(sink.of("agent_start")) == 1
    assert sink.of("agent_start")[0]["agent"] == "transport"
    planner_message = sub_model.invocations[0][1].content
    assert "游玩天数=3天" in planner_message
    assert "日期=2026-12-20~2026-12-22" in planner_message
    assert "行程天数=3天" in planner_message
    assert sub_model.stream_messages is not None
    transport_system = sub_model.stream_messages[0].content
    assert "【单程约束】" in transport_system
    assert "禁止查询返程车票" in transport_system
    assert "日期：2026-12-20 ~ 2026-12-22" in transport_system
    assert sink.names()[-2:] == ["usage", "done"]


def test_graph_writes_back_trip_extracted_from_natural_language():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    request = ExpertRequest.model_validate({
        "userMessage": "12月20日到22日从广州去长沙玩三天，2个人",
    })
    assert request.trip is None
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("get_tickets", source="train", result='{"trains":[]}'),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({
            "trip": {
                "departureCity": "广州",
                "city": "长沙",
                "startDate": "2026-12-20",
                "endDate": "2026-12-22",
                "travelers": 2,
            },
            "tasks": [{"expert": "transport", "task": "查广州到长沙往返车票"}],
        }, ensure_ascii=False)),
        ai_text("G100 广州南到长沙南"),
    ])
    synth_model = FakeChatModel(stream_chunks=[FakeChunk(content="已为您规划。")])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))
    assert sink.of("agent_start")[0]["agent"] == "transport"
    transport_system = sub_model.stream_messages[0].content
    assert "出发城市：广州" in transport_system
    assert "目的地：长沙" in transport_system
    assert "日期：2026-12-20 ~ 2026-12-22" in transport_system
    synth_human = synth_model.stream_messages[-1].content
    assert "[出行条件] 出发城市：广州；目的地：长沙" in synth_human
    assert sink.names()[-2:] == ["usage", "done"]
