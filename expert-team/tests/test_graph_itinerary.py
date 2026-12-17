import asyncio
import json

from app.contracts import ExpertRequest, HistoryMessage, TripPlan
from app.domain.prompts import NO_LIVE_QUOTE, NO_SPECIFIC_QUOTE, PRICE_SECTION, WEATHER_LIMIT
from app.experts.definitions import EXPERT_DEFS
from app.graph.build import TeamDependencies, execute_expert_stream
from app.registry import ToolRegistry
from app.tools.names import (
    ALL_TRAVEL_TOOLS,
    HOTEL_TOOLS,
    ITINERARY_TOOLS,
    MAP_TOOLS,
    SEARCH_TOOLS,
    TICKET_TOOLS,
    TRANSPORT_TOOLS,
    WEATHER_TOOLS,
)
from conftest import (
    FakeChatModel,
    FakeChunk,
    RecordingSink,
    RoutedChatModel,
    ai_text,
    ai_tools,
    fake_spec,
    make_settings,
    tool_call,
    usage_meta,
)

SOURCE_BY_TOOL = {}
for name in ITINERARY_TOOLS:
    SOURCE_BY_TOOL[name] = "china-travel-kit"
for name in TRANSPORT_TOOLS:
    SOURCE_BY_TOOL[name] = "train"
for name in MAP_TOOLS:
    SOURCE_BY_TOOL[name] = "amap"
for name in WEATHER_TOOLS:
    SOURCE_BY_TOOL[name] = "openmeteo"
for name in HOTEL_TOOLS + TICKET_TOOLS:
    SOURCE_BY_TOOL[name] = "rollinggo"
for name in SEARCH_TOOLS:
    SOURCE_BY_TOOL[name] = "deepseek"

SPECIAL_RESULTS = {
    "plan_itinerary": json.dumps({
        "city": "长沙",
        "days": 3,
        "days_plan": [{"day": 1, "spots": ["岳麓山", "橘子洲"]}],
        "paid_spots": ["岳麓山"],
        "stay_areas": ["五一广场"],
    }, ensure_ascii=False),
    "get_station_code_of_citys": json.dumps({"stations": ["广州南", "长沙南"]}, ensure_ascii=False),
    "get_tickets": json.dumps({"trains": [{"trainNo": "G100", "secondClass": "314元"}]}, ensure_ascii=False),
    "searchHotels": json.dumps({"hotels": [{"id": "h1", "name": "H1"}, {"id": "h2", "name": "H2"}]}, ensure_ascii=False),
    "getHotelDetail": json.dumps({"note": NO_LIVE_QUOTE}, ensure_ascii=False),
    "searchTicketProducts": json.dumps({"products": [{"productCode": "P1", "name": "岳麓山门票"}]}, ensure_ascii=False),
    "getTicketProductDetail": json.dumps({"productCode": "P1", "note": NO_SPECIFIC_QUOTE}, ensure_ascii=False),
    "getTicketPriceCalendar": json.dumps({"note": NO_SPECIFIC_QUOTE}, ensure_ascii=False),
    "map_geocode": json.dumps({"location": "112.9,28.2"}, ensure_ascii=False),
    "weather_search_locations": "📍 Changsha, Hunan, China\n📍 Coordinates: 28.1987°, 112.9709°",
    "weather_forecast": "🌍 16-Day Weather Forecast\n📅 2026-12-20\n🌡️ 10.0°C / 2.0°C\n☀️ Sunny",
    "deepseek_web_search": json.dumps([
        {"title": "长沙亲子攻略", "url": "https://example.com/a", "snippet": "..."}
    ], ensure_ascii=False),
}


def build_request() -> ExpertRequest:
    return ExpertRequest.model_validate({
        "requestId": "req-full",
        "traceId": "trace-full",
        "userId": "user-1",
        "model": "test-model",
        "thinking": True,
        "searchEnabled": True,
        "systemPrompt": "基础系统提示词",
        "userMessage": "帮我规划长沙三天亲子游，从广州出发",
        "trip": TripPlan(
            departureCity="广州",
            city="长沙",
            startDate="2026-12-20",
            endDate="2026-12-22",
            travelers=2,
            budget="moderate",
            pace="balanced",
            interests=["亲子", "美食"],
        ),
        "history": [
            HistoryMessage(role="user", content="上次我们想去南方过冬"),
            HistoryMessage(role="assistant", content="好的，可以看看长沙。"),
        ],
        "deadlineSeconds": 30,
    })


def build_tools(calls):
    specs = []
    for name in ALL_TRAVEL_TOOLS + SEARCH_TOOLS:
        category = "search" if name == "deepseek_web_search" else (
            "fetch" if name == "deepseek_read_url" else "normal"
        )
        specs.append(fake_spec(
            name,
            result=SPECIAL_RESULTS.get(name),
            source=SOURCE_BY_TOOL.get(name, "fake"),
            category=category,
            calls=calls,
        ))
    return specs


def build_script():
    planner = json.dumps({"tasks": [
        {"expert": "itinerary", "task": "规划长沙3日行程并列出收费景点与住宿区域", "dependsOn": ["weather"]},
        {"expert": "transport", "task": "查询广州往返长沙火车票"},
        {"expert": "hotel", "task": "查询五一广场附近2-3家酒店", "dependsOn": ["itinerary"]},
        {"expert": "ticket", "task": "查询岳麓山门票", "dependsOn": ["itinerary"]},
        {"expert": "weather", "task": "查询长沙天气（未来最多16天预报）"},
        {"expert": "search", "task": "搜索长沙亲子攻略"},
    ]}, ensure_ascii=False)
    u = usage_meta(100, 10)
    return {
        "planner": [ai_text(planner, usage=u)],
        "itinerary": [
            ai_tools(tool_call("plan_itinerary", {"city": "长沙", "days": 3, "interests": ["亲子"]}, "c-plan"), usage=u),
            ai_text("D1 岳麓山、橘子洲；收费景点：岳麓山；住宿区域：五一广场", usage=u),
        ],
        "transport": [
            ai_tools(
                tool_call("get_station_code_of_citys", {"city": "广州"}, "c-st1"),
                tool_call("get_station_code_of_citys", {"city": "长沙"}, "c-st2"),
                usage=u,
            ),
            ai_tools(
                tool_call("get_tickets", {"from_station": "广州南", "to_station": "长沙南", "date": "2026-12-20"}, "c-tk1"),
                tool_call("get_tickets", {"from_station": "长沙南", "to_station": "广州南", "date": "2026-12-22"}, "c-tk2"),
                usage=u,
            ),
            ai_text("推荐 G100 广州南→长沙南 二等座 314元；返程 G101 长沙南→广州南", usage=u),
        ],
        "hotel": [
            ai_tools(tool_call("searchHotels", {"city": "长沙", "checkIn": "2026-12-20", "checkOut": "2026-12-22"}, "c-hs"), usage=u),
            ai_tools(
                tool_call("getHotelDetail", {"hotel_id": "h1", "checkIn": "2026-12-20"}, "c-hd1"),
                tool_call("getHotelDetail", {"hotel_id": "h2", "checkIn": "2026-12-20"}, "c-hd2"),
                usage=u,
            ),
            ai_text("推荐 H1、H2 两家五一广场附近酒店；" + NO_LIVE_QUOTE, usage=u),
        ],
        "ticket": [
            ai_tools(tool_call("searchTicketProducts", {"city": "长沙", "keyword": "岳麓山"}, "c-ts"), usage=u),
            ai_tools(
                tool_call("getTicketProductDetail", {"productCode": "P1"}, "c-td"),
                tool_call("getTicketPriceCalendar", {"productCode": "P1", "date": "2026-12-21"}, "c-tc"),
                usage=u,
            ),
            ai_text("岳麓山门票 " + NO_SPECIFIC_QUOTE, usage=u),
        ],
        "weather": [
            ai_tools(
                tool_call("weather_search_locations", {"query": "Changsha", "limit": 1}, "c-wloc"),
                usage=u,
            ),
            ai_tools(
                tool_call("weather_forecast", {
                    "latitude": 28.1987, "longitude": 112.9709, "days": 16,
                }, "c-wfc"),
                usage=u,
            ),
            ai_text("长沙 12-20 晴，10/2℃，未来 16 天预报；五一广场到岳麓山地铁 4 号线", usage=u),
        ],
        "search": [
            ai_tools(tool_call("deepseek_web_search", {"query": "长沙 亲子 攻略"}, "c-ws"), usage=u),
            ai_text("参考：长沙亲子攻略 https://example.com/a", usage=u),
        ],
    }


def test_cancun_three_day_full_chain_fake():
    settings = make_settings(
        max_tool_calls=26,
        max_search_calls=3,
        max_fetch_calls=3,
        max_expert_iterations=6,
        expert_timeout_seconds=5,
        search_expert_timeout_seconds=5,
        plan_timeout_seconds=1,
    )
    request = build_request()
    calls = []
    sink = RecordingSink()
    registry = ToolRegistry(settings, build_tools(calls), sink)
    sub_model = RoutedChatModel(build_script())
    synth_model = FakeChatModel(stream_chunks=[
        FakeChunk(additional_kwargs={"reasoning_content": "先核对助手结果"}, content=""),
        FakeChunk(content="## 长沙三日游\nD1 岳麓山、橘子洲。\n"),
        FakeChunk(
            content=(
                "\n### " + PRICE_SECTION + "\n"
                "- 车票：G100 二等座 314元\n"
                "- 酒店：" + NO_LIVE_QUOTE + "\n"
                "- 门票：" + NO_SPECIFIC_QUOTE + "\n"
            ),
            usage_metadata=usage_meta(1000, 200, 30),
        ),
    ])
    deps = TeamDependencies(
        settings=settings,
        sink=sink,
        registry=registry,
        model_provider=FakeChatModel(),
        sub_model=sub_model,
        synth_model=synth_model,
    )

    asyncio.run(execute_expert_stream(request, deps))

    # independent assistants run concurrently, dependent ones wait for prerequisites
    agent_starts = sink.of("agent_start")
    expected = {
        "itinerary": ("行程助手", 1),
        "transport": ("车票助手", 2),
        "hotel": ("酒店助手", 3),
        "ticket": ("门票助手", 4),
        "weather": ("天气助手", 5),
        "search": ("搜索助手", 6),
    }
    assert set(d["agent"] for d in agent_starts) == set(expected)
    assert len(agent_starts) == 6
    for item in agent_starts:
        label, index = expected[item["agent"]]
        assert item["label"] == label
        assert item["index"] == index
        assert item["total"] == 6
        assert item["tool"] == f"expert_{item['agent']}"
        assert item["task"]
        assert len(item["task"]) <= 200

    positions: dict[tuple[str, str], int] = {}
    for position, (event, data) in enumerate(sink.events):
        if event in ("agent_start", "agent_end"):
            positions[(event, data["agent"])] = position
    assert positions[("agent_end", "weather")] < positions[("agent_start", "itinerary")]
    assert positions[("agent_end", "itinerary")] < positions[("agent_start", "hotel")]
    assert positions[("agent_end", "itinerary")] < positions[("agent_start", "ticket")]

    active_agents: set[str] = set()
    stacks: dict[str, list[str]] = {}
    for event, data in sink.events:
        if event == "agent_start":
            assert data["agent"] not in active_agents
            active_agents.add(data["agent"])
            stacks[data["agent"]] = []
        elif event == "agent_end":
            assert data["agent"] in active_agents
            assert stacks[data["agent"]] == []
            active_agents.remove(data["agent"])
        elif event == "tool_start":
            assert data["agent"] in active_agents, f"tool without active agent: {data}"
            stacks[data["agent"]].append(data["tool"])
        elif event == "tool_end":
            assert data["agent"] in active_agents, f"tool without active agent: {data}"
            assert stacks[data["agent"]] and stacks[data["agent"]][-1] == data["tool"], (
                f"unpaired tool_end {data['tool']} stack={stacks[data['agent']]}")
            stacks[data["agent"]].pop()
    assert all(not stack for stack in stacks.values())
    assert active_agents == set()
    assert not any(d["tool"].startswith("expert_") for d in sink.of("tool_start"))
    assert all(d["ok"] for d in sink.of("agent_end"))
    assert len(sink.of("agent_end")) == 6

    # butler status narrates planning -> dispatched -> synthesizing
    statuses = sink.of("butler_status")
    phases = [d["phase"] for d in statuses]
    assert phases[0] == "planning" and phases[-1] == "synthesizing"
    dispatched = next(d for d in statuses if d["phase"] == "dispatched")
    assert "6 位助手" in dispatched["text"]
    assert [task["agent"] for task in dispatched["tasks"]] == [
        "itinerary", "transport", "hotel", "ticket", "weather", "search",
    ]
    deps = {task["agent"]: task["dependsOn"] for task in dispatched["tasks"]}
    assert deps["itinerary"] == ["weather"]
    assert deps["hotel"] == ["itinerary"]
    assert deps["ticket"] == ["itinerary"]
    assert deps["transport"] == []
    assert phases.index("dispatched") < phases.index("synthesizing")

    # each assistant streams its own deltas (not only final synthesis delta)
    agent_deltas = sink.of("agent_delta")
    assert agent_deltas
    answer_by_agent = {}
    for item in agent_deltas:
        if item["channel"] == "answer":
            answer_by_agent[item["agent"]] = answer_by_agent.get(item["agent"], "") + item["text"]
    assert "D1 岳麓山" in answer_by_agent["itinerary"]
    assert "G100" in answer_by_agent["transport"]
    assert "未来 16 天" in answer_by_agent["weather"]
    assert "https://example.com/a" in answer_by_agent["search"]
    assert len(answer_by_agent) == 6

    # plan_itinerary called exactly once
    assert sum(1 for name, _ in calls if name == "plan_itinerary") == 1
    # round trip tickets exactly twice
    assert sum(1 for name, _ in calls if name == "get_tickets") == 2
    # hotel details per hotel at most once
    detail_ids = [args.get("hotel_id") for name, args in calls if name == "getHotelDetail"]
    assert sorted(detail_ids) == ["h1", "h2"]
    assert all(detail_ids.count(hotel_id) <= 1 for hotel_id in set(detail_ids))
    # ticket tools per trip at most 3 and detail per product at most once
    ticket_calls = [(name, args) for name, args in calls if name in TICKET_TOOLS]
    assert len(ticket_calls) <= 3
    product_codes = [args.get("productCode") for name, args in ticket_calls
                     if name == "getTicketProductDetail"]
    assert all(product_codes.count(code) <= 1 for code in set(product_codes))

    # synthesis receives system constraints, history, expert results and pending info
    synth_messages = synth_model.stream_messages
    assert synth_messages is not None
    system_text = synth_messages[0].content
    assert PRICE_SECTION in system_text
    assert WEATHER_LIMIT in system_text
    assert NO_LIVE_QUOTE in system_text
    history_contents = [m.content for m in synth_messages[1:-1]]
    assert "上次我们想去南方过冬" in history_contents
    human_text = synth_messages[-1].content
    assert "各助手查询结果" in human_text
    assert "岳麓山" in human_text
    assert "[本轮约束]" in human_text
    assert "不要规划或输出市内景点之间的交通路线" in human_text
    assert NO_LIVE_QUOTE in human_text
    assert NO_SPECIFIC_QUOTE in human_text
    assert "https://example.com/a" in human_text

    # main plan weather task only; city transport waits for user confirmation
    weather_start = next(d for d in sink.of("agent_start") if d["agent"] == "weather")
    assert "查询目的地 长沙 的天气" in weather_start["task"]
    assert "不规划路线" in weather_start["task"]
    weather_system = sub_model.models["weather"].stream_messages[0].content
    assert "【天气任务约束】" in weather_system
    assert "weather_search_locations" in weather_system
    assert "禁止调用 map_*" in weather_system
    assert not any(name.startswith("map_") for name, _ in calls)
    assert sum(1 for name, _ in calls if name == "weather_search_locations") == 1
    assert sum(1 for name, _ in calls if name == "weather_forecast") == 1

    # streamed deltas: thinking then answer chunks
    deltas = sink.of("delta")
    thinking = "".join(d["text"] for d in deltas if d["channel"] == "thinking")
    answer = "".join(d["text"] for d in deltas if d["channel"] == "answer")
    assert thinking == "先核对助手结果"
    assert PRICE_SECTION in answer
    assert NO_LIVE_QUOTE in answer
    assert "是否需要继续为您规划市内交通" in answer
    assert "需要规划市内交通" in answer

    # usage = 17 expert/planner calls * (100,10) + synth (1000,200,30)
    usage = sink.of("usage")
    assert len(usage) == 1
    assert usage[0]["prompt"] == 17 * 100 + 1000
    assert usage[0]["completion"] == 17 * 10 + 200
    assert usage[0]["reasoning"] == 30
    assert usage[0]["total"] == 17 * 110 + 1200
    assert usage[0]["source"] == "API"

    # terminal events
    assert sink.names()[-2:] == ["usage", "done"]
    assert sink.of("done")[0]["finishReason"] == "stop"
    assert sink.of("error") == []
    # args summaries stay sanitized and bounded
    assert all(len(d["argsSummary"]) <= 200 for d in sink.of("tool_start"))
