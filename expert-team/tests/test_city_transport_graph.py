import asyncio
import json

from app.contracts import ExpertRequest, HistoryMessage
from app.domain.city_transport import CITY_TRANSPORT_OFFER, CITY_TRANSPORT_OFFER_MARKER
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
)


def test_graph_city_transport_confirmation_only_runs_map_with_date_and_plan():
    settings = make_settings(plan_timeout_seconds=1, expert_timeout_seconds=5)
    history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游，从广州出发"),
        HistoryMessage(role="assistant", content=(
            "## 长沙三日游\n"
            "D1 上午岳麓山，下午橘子洲\n"
            "D2 五一广场、太平街\n"
            "D3 坡子街\n"
            "### 实时价格参考\n- 车票：314 元\n- 酒店：未获取到实时报价"
            + CITY_TRANSPORT_OFFER
        )),
    ]
    request = ExpertRequest.model_validate({
        "userMessage": "需要",
        "history": [item.model_dump() for item in history],
    })
    sink = RecordingSink()
    registry = ToolRegistry(settings, [
        fake_spec("plan_itinerary", source="china-travel-kit"),
        fake_spec(
            "map_geocode",
            source="amap",
            result='{"location":"112.936763,28.187549"}',
        ),
        fake_spec(
            "map_directions",
            source="amap",
            result='{"routes":[{"duration":20,"distance":3500,"summary":"地铁2号线"}]}',
        ),
        fake_spec("searchHotels", source="rollinggo"),
    ], sink)
    sub_model = FakeChatModel([
        ai_text(json.dumps({
            "trip": {
                "departureCity": "广州",
                "city": "长沙",
                "startDate": "2026-12-20",
                "endDate": "2026-12-22",
            },
            "tasks": [
                {"expert": "itinerary", "task": "重新规划完整行程"},
                {"expert": "map", "task": "规划长沙市内交通：岳麓山→橘子洲"},
                {"expert": "hotel", "task": "查酒店"},
            ],
        }, ensure_ascii=False)),
        ai_tools(
            tool_call("map_geocode", {"address": "长沙市岳麓山", "city": "长沙"}, "c-geo1"),
            tool_call("map_geocode", {"address": "长沙市橘子洲", "city": "长沙"}, "c-geo2"),
        ),
        ai_tools(tool_call("map_directions", {
            "origin": "112.936763,28.187549",
            "destination": "112.960976,28.184095",
            "city": "长沙",
            "cityd": "长沙",
        }, "c-route")),
        ai_text("岳麓山→橘子洲：地铁2号线约20分钟，距离约3.5公里。"),
    ])
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(content="岳麓山到橘子洲可乘地铁2号线，约20分钟，距离约3.5公里。"),
    ])
    deps = TeamDependencies(
        settings=settings, sink=sink, registry=registry,
        model_provider=FakeChatModel(), sub_model=sub_model, synth_model=synth_model,
    )
    asyncio.run(execute_expert_stream(request, deps))

    starts = sink.of("agent_start")
    assert [item["agent"] for item in starts] == ["map"]
    assert starts[0]["label"] == "交通助手"
    assert "市内交通" in starts[0]["task"]
    ends = sink.of("agent_end")
    assert [item["agent"] for item in ends] == ["map"]
    assert ends[0]["ok"] is True

    planner_message = sub_model.invocations[0][1].content
    assert "[市内交通确认]" in planner_message
    assert "只安排 map" in planner_message
    assert "[上一轮行程]" in planner_message
    assert "D1 上午岳麓山，下午橘子洲" in planner_message
    assert "实时价格参考" not in planner_message

    map_system = sub_model.stream_messages[0].content
    assert "你负责高德地图交通助手" in map_system
    assert "市内交通规划专项" in map_system
    assert "日期：2026-12-20 ~ 2026-12-22" in map_system
    assert "目的地：长沙" in map_system
    assert "【上一轮行程方案】" in map_system
    assert "D1 上午岳麓山，下午橘子洲" in map_system
    assert "【市内交通专项】" in map_system
    assert "每天最多调用 1 次 map_directions" in map_system
    assert "先用 map_geocode" in map_system
    assert "禁止查询 walking/driving/riding" in map_system
    assert "【天气任务约束】" not in map_system
    for omitted in ("实时价格参考", "314 元", "未获取到实时报价", "需要规划市内交通"):
        assert omitted not in map_system

    tool_starts = sink.of("tool_start")
    assert [item["tool"] for item in tool_starts] == [
        "map_geocode", "map_geocode", "map_directions",
    ]
    assert tool_starts[0]["argsSummary"]
    assert "长沙市岳麓山" in tool_starts[0]["argsSummary"]
    assert "112.936763,28.187549" in tool_starts[2]["argsSummary"]

    synth_human = synth_model.stream_messages[-1].content
    assert "[本轮任务]" in synth_human
    assert "只汇总交通助手" in synth_human
    assert "[本轮约束]" not in synth_human

    answer = "".join(
        item["text"] for item in sink.of("delta") if item["channel"] == "answer"
    )
    assert "岳麓山到橘子洲" in answer
    assert CITY_TRANSPORT_OFFER_MARKER not in answer
    assert "是否需要继续为您规划市内交通" not in answer
    assert sink.names()[-2:] == ["usage", "done"]
