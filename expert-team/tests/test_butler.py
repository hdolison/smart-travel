import asyncio
import json
import time

from app.contracts import DispatchTask, ExpertRequest, HistoryMessage, TripPlan, UsageTracker
from app.domain.city_transport import (
    CITY_TRANSPORT_OFFER,
    CITY_TRANSPORT_OFFER_MARKER,
    is_city_transport_request,
)
from app.graph.butler import (
    heuristic_plan,
    normalize_tasks,
    parse_plan_text,
    plan_tasks,
    resolve_dependencies,
)
from conftest import FakeChatModel, Slow, ai_text, usage_meta


def complete_request(**overrides):
    data = {
        "userMessage": "帮我规划长沙三天亲子游，从广州出发",
        "trip": TripPlan(departureCity="广州", city="长沙", startDate="2026-12-20",
                         endDate="2026-12-22", travelers=2, interests=["亲子"]),
        "history": [HistoryMessage(role="user", content="你好")],
        "searchEnabled": True,
    }
    data.update(overrides)
    return ExpertRequest.model_validate(data)


ALL_EXPERTS = ["itinerary", "transport", "hotel", "ticket", "map", "weather", "search"]
COMPLETE_TRIP_EXPERTS = ["itinerary", "transport", "hotel", "ticket", "weather", "search"]


def test_parse_plan_text_accepts_plain_and_fenced_json():
    plain = parse_plan_text('{"tasks":[{"expert":"hotel","task":"查酒店"}]}')
    assert plain is not None and plain.tasks[0].expert == "hotel"
    fenced = parse_plan_text('```json\n{"tasks":[{"expert":"weather","task":"查天气"}]}\n```')
    assert fenced is not None and fenced.tasks[0].expert == "weather"
    rejected = parse_plan_text('{"rejected":true,"reason":"天数不足","tasks":[]}')
    assert rejected is not None and rejected.rejected is True and rejected.reason == "天数不足"
    with_deps = parse_plan_text('{"tasks":[{"expert":"itinerary","task":"x","dependsOn":["weather"]}]}')
    assert with_deps is not None and with_deps.tasks[0].depends_on == ["weather"]
    assert parse_plan_text("not json") is None
    assert parse_plan_text("") is None


def test_plan_tasks_with_model_output_filters_and_orders():
    request = complete_request()
    model_content = json.dumps({"tasks": [
        {"expert": "transport", "task": "查车票"},
        {"expert": "unknown", "task": "x"},
        {"expert": "search", "task": "不可用专家"},
        {"expert": "hotel", "task": "查酒店"},
        {"expert": "itinerary", "task": "先排行程"},
        {"expert": "hotel", "task": "重复酒店"},
    ]}, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content, usage=usage_meta(100, 20))])
    tracker = UsageTracker()
    decision = asyncio.run(
        plan_tasks(request, ["itinerary", "transport", "hotel"], model, tracker, 1.0)
    )
    assert decision.fallback is False
    assert decision.rejected is False
    tasks = decision.tasks
    assert [task.expert for task in tasks] == ["transport", "hotel", "itinerary"]
    assert tasks[0].task == "查车票"
    assert tasks[2].task == "先排行程"
    deps = {task.expert: task.depends_on for task in tasks}
    assert deps == {"itinerary": [], "transport": [], "hotel": ["itinerary"]}
    assert tracker.snapshot()["total"] == 120
    assert model.bind_kwargs.get("response_format") == {"type": "json_object"}


def test_complete_trip_keeps_butler_returned_tasks_without_adding_fixed_experts():
    request = complete_request()
    model = FakeChatModel([ai_text('{"tasks":[{"expert":"hotel","task":"查酒店"}]}')])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.fallback is False
    tasks = decision.tasks
    assert [task.expert for task in tasks] == ["hotel"]
    assert tasks[0].task == "查酒店"
    assert tasks[0].depends_on == []


def test_complete_trip_keeps_selected_subset_and_dependencies_between_selected_only():
    request = complete_request()
    model_content = json.dumps({"tasks": [
        {"expert": "itinerary", "task": "先排行程"},
        {"expert": "hotel", "task": "查酒店"},
    ]}, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content)])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert [task.expert for task in decision.tasks] == ["itinerary", "hotel"]
    deps = {task.expert: task.depends_on for task in decision.tasks}
    assert deps == {"itinerary": [], "hotel": ["itinerary"]}


def test_complete_trip_converts_legacy_map_weather_task_to_weather_expert():
    request = complete_request()
    model_content = json.dumps({"tasks": [
        {"expert": "itinerary", "task": "先排行程", "dependsOn": ["map"]},
        {"expert": "map", "task": "查询长沙天气与路线"},
    ]}, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content)])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert [task.expert for task in decision.tasks] == ["itinerary", "weather"]
    weather = next(task for task in decision.tasks if task.expert == "weather")
    assert "查询目的地 长沙 的天气" in weather.task
    assert "仅查询目的地天气" in weather.task
    assert "不规划路线" in weather.task
    deps = {task.expert: task.depends_on for task in decision.tasks}
    assert deps["itinerary"] == ["weather"]


def test_plan_tasks_invalid_json_uses_heuristic_fallback():
    request = complete_request()
    model = FakeChatModel([ai_text("抱歉，我无法输出 JSON")])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.fallback is True
    assert decision.rejected is False
    assert [task.expert for task in decision.tasks] == COMPLETE_TRIP_EXPERTS
    assert {task.expert: task.depends_on for task in decision.tasks}["itinerary"] == ["weather"]


def test_plan_tasks_timeout_uses_heuristic_fallback():
    request = complete_request()
    model = FakeChatModel([Slow(0.3, ai_text('{"tasks":[{"expert":"hotel","task":"x"}]}'))])
    started = time.monotonic()
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 0.02)
    )
    elapsed = time.monotonic() - started
    assert decision.fallback is True
    assert elapsed < 0.25
    assert decision.tasks[0].expert == "itinerary"


def test_plan_tasks_rejects_round_trip_two_day_trip_before_calling_model():
    request = complete_request()
    request.trip = TripPlan(departureCity="广州", city="长沙",
                            startDate="2026-12-20", endDate="2026-12-21")
    model = FakeChatModel([])
    tracker = UsageTracker()
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, tracker, 1.0)
    )
    assert decision.rejected is True
    assert decision.fallback is False
    assert decision.tasks == []
    assert "往返交通至少需要占用 2 天" in decision.reason
    assert "仅 2 天" in decision.reason
    assert tracker.calls == 0


def test_plan_tasks_accepts_butler_rejection_with_reason():
    request = complete_request()
    model = FakeChatModel([ai_text(json.dumps({
        "rejected": True,
        "reason": "行程天数不足以覆盖往返交通与游玩，请延长行程。",
        "tasks": [],
    }, ensure_ascii=False), usage=usage_meta(30, 8))])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.rejected is True
    assert decision.fallback is False
    assert decision.tasks == []
    assert decision.reason == "行程天数不足以覆盖往返交通与游玩，请延长行程。"


def test_single_trip_confirmation_skips_rejection_and_marks_transport_only_one_way():
    request = complete_request(userMessage="好的，确认改为单程，只去不回，玩3天")
    request.trip = TripPlan(departureCity="广州", city="长沙",
                            startDate="2026-12-20", endDate="2026-12-21")
    model = FakeChatModel([ai_text(json.dumps({
        "rejected": True,
        "reason": "往返占用2天",
        "tasks": [],
    }, ensure_ascii=False), usage=usage_meta(20, 5))])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.rejected is False
    assert decision.clarifying is False
    assert decision.trip is not None and decision.trip.end_date == "2026-12-22"
    transport = next(task for task in decision.tasks if task.expert == "transport")
    assert "只查询去程车票，不查返程车票" in transport.task
    planner_message = model.invocations[0][1].content
    assert "[单程确认]" in planner_message
    assert "游玩天数=3天" in planner_message
    assert "日期=2026-12-20~2026-12-22" in planner_message
    assert "不要再按往返交通占用天数判断合理性" in planner_message


def test_single_trip_without_days_asks_how_many_days_before_scheduling():
    request = complete_request(userMessage="好的，确认改为单程")
    request.trip = TripPlan(departureCity="广州", city="长沙",
                            startDate="2026-12-20", endDate="2026-12-21")
    model = FakeChatModel([])
    tracker = UsageTracker()
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, tracker, 1.0)
    )
    assert decision.clarifying is True
    assert decision.rejected is False
    assert decision.tasks == []
    assert "单程游玩几天" in decision.reason
    assert "不查询返程车票" in decision.reason
    assert tracker.calls == 0
    assert model.invocations == []


def test_single_trip_follow_up_days_uses_history_and_updates_end_date():
    history = [
        HistoryMessage(role="user", content="好的，改为单程"),
        HistoryMessage(role="assistant", content=(
            "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
            "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
        )),
    ]
    request = complete_request(userMessage="玩3天", history=history)
    request.trip = TripPlan(departureCity="广州", city="长沙",
                            startDate="2026-12-20", endDate="2026-12-21")
    model = FakeChatModel([ai_text(json.dumps({
        "rejected": False,
        "reason": "",
        "tasks": [{"expert": "transport", "task": "查广州到长沙去程车票"}],
    }, ensure_ascii=False))])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.clarifying is False
    assert decision.rejected is False
    assert decision.trip is not None and decision.trip.end_date == "2026-12-22"
    transport = next(task for task in decision.tasks if task.expert == "transport")
    assert "不查返程车票" in transport.task
    planner_message = model.invocations[0][1].content
    assert "[单程确认]" in planner_message
    assert "游玩天数=3天" in planner_message
    assert "行程天数=3天" in planner_message


def test_single_trip_follow_up_can_cancel_back_to_round_trip():
    history = [
        HistoryMessage(role="assistant", content=(
            "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
            "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
        )),
    ]
    request = complete_request(userMessage="算了还是往返吧", history=history)
    request.trip = TripPlan(departureCity="广州", city="长沙",
                            startDate="2026-12-20", endDate="2026-12-21")
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, FakeChatModel([]), UsageTracker(), 1.0)
    )
    assert decision.clarifying is False
    assert decision.rejected is True
    assert "往返交通至少需要占用 2 天" in decision.reason


def test_transport_expert_gets_single_trip_constraint_when_confirmed():
    from app.experts.definitions import EXPERT_DEFS
    from app.experts.runner import build_expert_messages

    request = complete_request(userMessage="确认改为单程")
    messages = build_expert_messages(EXPERT_DEFS["transport"], "查广州到长沙车票", request, "")
    system = messages[0].content
    assert "【单程约束】" in system
    assert "禁止查询返程车票" in system


def test_map_expert_gets_destination_only_route_constraint():
    from app.experts.definitions import EXPERT_DEFS
    from app.experts.runner import build_expert_messages

    request = ExpertRequest.model_validate({
        "userMessage": "汕头市内景点间距离和交通耗时",
        "trip": {
            "departureCity": "广州",
            "city": "汕头",
            "startDate": "2026-12-20",
            "endDate": "2026-12-22",
        },
    })
    messages = build_expert_messages(EXPERT_DEFS["map"], "查汕头市内路线", request, "")
    system = messages[0].content
    assert "【目的地约束】市内路线一律以目的地 汕头 为准" in system
    assert "禁止作为市内路线 origin" in system
    assert "【天气任务约束】" not in system


def test_weather_expert_main_plan_weather_only_constraint():
    from app.experts.definitions import EXPERT_DEFS
    from app.experts.runner import build_expert_messages

    request = complete_request()
    messages = build_expert_messages(
        EXPERT_DEFS["weather"], "查询目的地 长沙 的天气（仅查询目的地天气，不规划路线）", request, "",
    )
    system = messages[0].content
    assert "Open-Meteo 天气助手" in system
    assert "【目的地约束】天气一律以目的地 长沙 为准" in system
    assert "英文城市名" in system
    assert "【天气任务约束】" in system
    assert "weather_search_locations" in system
    assert "weather_forecast" in system
    assert "禁止调用 map_*" in system


def test_map_expert_city_transport_follow_up_gets_previous_plan():
    from app.experts.definitions import EXPERT_DEFS
    from app.experts.runner import build_expert_messages

    previous = (
        "长沙三日游：\nD1 岳麓山、橘子洲\nD2 五一广场\nD3 太平街。"
        "\n### 实时价格参考\n- 车票：高铁二等座 314 元\n- 酒店：未获取到实时报价"
        + CITY_TRANSPORT_OFFER
    )
    history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游"),
        HistoryMessage(role="assistant", content=previous),
    ]
    request = complete_request(userMessage="需要", history=history)
    messages = build_expert_messages(
        EXPERT_DEFS["map"], "规划长沙市内交通：岳麓山→橘子洲", request, "",
    )
    system = messages[0].content
    assert "市内交通规划专项" in system
    assert "日期：2026-12-20 ~ 2026-12-22" in system
    assert "【目的地约束】" in system
    assert "【上一轮行程方案】" in system
    assert "岳麓山、橘子洲" in system
    assert "【市内交通专项】" in system
    assert "【天气任务约束】" not in system
    for omitted in ("实时价格参考", "314 元", "未获取到实时报价", "需要规划市内交通"):
        assert omitted not in system


def test_city_transport_confirmation_detection():
    offer_history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游"),
        HistoryMessage(
            role="assistant",
            content="长沙三日游行程如下。" + CITY_TRANSPORT_OFFER,
        ),
    ]
    single_trip_history = [
        HistoryMessage(
            role="assistant",
            content="好的，已按单程出行处理。请问您计划单程游玩几天？",
        ),
    ]
    assert is_city_transport_request("需要", offer_history) is True
    assert is_city_transport_request("需要，只规划岳麓山到橘子洲这一段", offer_history) is True
    assert is_city_transport_request("需要规划市内交通", []) is True
    assert is_city_transport_request("不需要", offer_history) is False
    assert is_city_transport_request("不用规划市内交通", offer_history) is False
    assert is_city_transport_request("好的，改为单程", offer_history) is False
    assert is_city_transport_request("需要，顺便查下酒店", offer_history) is False
    assert is_city_transport_request("需要", single_trip_history) is False
    assert CITY_TRANSPORT_OFFER_MARKER in CITY_TRANSPORT_OFFER


def test_plan_tasks_city_transport_follow_up_only_dispatches_map():
    previous_plan = (
        "长沙三日游行程：\nD1 上午岳麓山，下午橘子洲\n"
        + "补充说明：" + "详情" * 400
        + "\nD3 太平街、坡子街"
        + CITY_TRANSPORT_OFFER
    )
    history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游"),
        HistoryMessage(role="assistant", content=previous_plan),
    ]
    request = ExpertRequest.model_validate({
        "userMessage": "需要",
        "history": [item.model_dump() for item in history],
        "trip": TripPlan(
            departureCity="广州", city="长沙",
            startDate="2026-12-20", endDate="2026-12-21",
        ),
        "searchEnabled": True,
    })
    model_content = json.dumps({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-21",
        },
        "tasks": [
            {"expert": "itinerary", "task": "重新规划完整行程"},
            {"expert": "map", "task": "规划长沙市内交通：岳麓山→橘子洲→太平街"},
            {"expert": "hotel", "task": "查酒店"},
        ],
    }, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content)])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.rejected is False
    assert decision.fallback is False
    assert [task.expert for task in decision.tasks] == ["map"]
    assert decision.tasks[0].depends_on == []
    assert "市内交通" in decision.tasks[0].task
    planner_message = model.invocations[0][1].content
    assert "[市内交通确认]" in planner_message
    assert "只安排 map" in planner_message
    assert "[上一轮行程]" in planner_message
    assert "D3 太平街、坡子街" in planner_message


def test_normalize_tasks_city_transport_filters_other_experts_and_defaults_task():
    history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游"),
        HistoryMessage(
            role="assistant",
            content="D1 岳麓山、橘子洲。" + CITY_TRANSPORT_OFFER,
        ),
    ]
    request = ExpertRequest.model_validate({
        "userMessage": "需要",
        "history": [item.model_dump() for item in history],
        "trip": TripPlan(
            departureCity="广州", city="长沙",
            startDate="2026-12-20", endDate="2026-12-22",
        ),
    })
    tasks = normalize_tasks(
        [
            DispatchTask(expert="itinerary", task="重新规划"),
            DispatchTask(expert="hotel", task="查酒店"),
        ],
        request,
        ALL_EXPERTS,
    )
    assert [task.expert for task in tasks] == ["map"]
    assert "单独规划市内交通" in tasks[0].task


def test_heuristic_plan_city_transport_only_selects_map_and_main_plan_uses_weather_expert():
    history = [
        HistoryMessage(role="user", content="帮我规划长沙三天游"),
        HistoryMessage(
            role="assistant",
            content="D1 岳麓山、橘子洲。" + CITY_TRANSPORT_OFFER,
        ),
    ]
    city_request = complete_request(
        userMessage="需要",
        history=[item.model_dump() for item in history],
    )
    tasks = heuristic_plan(city_request, ALL_EXPERTS)
    assert [task.expert for task in tasks] == ["map"]
    assert "单独规划市内交通" in tasks[0].task

    main_request = complete_request()
    main_tasks = heuristic_plan(main_request, ALL_EXPERTS)
    assert "map" not in [task.expert for task in main_tasks]
    weather_task = next(task for task in main_tasks if task.expert == "weather")
    assert "查询目的地 长沙 的天气" in weather_task.task
    assert "未来最多 16 天预报" in weather_task.task
    assert "不规划路线" in weather_task.task


def test_resolve_dependencies_keeps_declared_edges_and_drops_cycles():
    tasks = [
        DispatchTask(expert="itinerary", task="行程", depends_on=["weather"]),
        DispatchTask(expert="weather", task="天气", depends_on=["itinerary"]),
        DispatchTask(expert="hotel", task="酒店", depends_on=["itinerary", "unknown"]),
        DispatchTask(expert="transport", task="车票", depends_on=["itinerary"]),
        DispatchTask(expert="search", task="搜索", depends_on=["transport"]),
    ]
    resolved = resolve_dependencies(tasks)
    deps = {task.expert: task.depends_on for task in resolved}
    assert deps["itinerary"] == ["weather"]
    assert deps["weather"] == []
    assert deps["hotel"] == ["itinerary"]
    assert deps["transport"] == ["itinerary"]
    assert deps["search"] == ["transport"]


def test_resolve_dependencies_adds_hard_weather_before_itinerary():
    tasks = [
        DispatchTask(expert="itinerary", task="行程"),
        DispatchTask(expert="weather", task="天气"),
        DispatchTask(expert="transport", task="车票"),
    ]
    deps = {task.expert: task.depends_on for task in resolve_dependencies(tasks)}
    assert deps == {"itinerary": ["weather"], "weather": [], "transport": []}


def test_heuristic_plan_selects_only_needed_experts_for_simple_questions():
    def experts(message):
        request = ExpertRequest.model_validate({"userMessage": message, "searchEnabled": True})
        return [task.expert for task in heuristic_plan(request, ALL_EXPERTS)]

    assert experts("长沙到广州还有高铁票吗") == ["transport"]
    assert experts("长沙明天天气怎么样") == ["weather"]
    assert experts("长沙五一广场到岳麓山怎么走") == ["map"]
    assert experts("五一广场附近酒店推荐") == ["hotel"]
    assert experts("岳麓山门票多少钱") == ["ticket"]
    assert experts("长沙三日游怎么安排") == ["itinerary"]
    assert "search" in experts("长沙最近有什么新开的亲子乐园")


def test_heuristic_plan_excludes_unavailable_experts_and_transport_when_same_city():
    request = complete_request()
    request.trip = TripPlan(departureCity="长沙", city="长沙", startDate="2026-12-20",
                            endDate="2026-12-22")
    tasks = heuristic_plan(request, ["itinerary", "transport", "map", "weather"])
    assert [task.expert for task in tasks] == ["itinerary", "weather"]
    tasks = heuristic_plan(request, ["itinerary", "hotel"])
    assert [task.expert for task in tasks] == ["itinerary", "hotel"]


def test_plan_tasks_extracts_trip_from_natural_language():
    request = ExpertRequest.model_validate({
        "userMessage": "12月20日到22日从广州去长沙玩三天，2个人，预算适中，节奏轻松，喜欢美食和亲子",
        "searchEnabled": True,
    })
    assert request.trip is None
    model_content = json.dumps({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-22",
            "travelers": 2,
            "budget": "适中",
            "pace": "轻松",
            "interests": ["美食", "亲子"],
        },
        "tasks": [
            {"expert": "itinerary", "task": "规划长沙三日行程", "dependsOn": ["weather"]},
            {"expert": "transport", "task": "查广州到长沙往返车票"},
            {"expert": "hotel", "task": ""},
            {"expert": "ticket", "task": "查岳麓山门票"},
            {"expert": "weather", "task": "查长沙天气"},
        ],
    }, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content, usage=usage_meta(80, 20))])
    decision = asyncio.run(plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0))
    assert decision.fallback is False
    assert decision.rejected is False
    trip = decision.trip
    assert trip is not None
    assert trip.departure_city == "广州"
    assert trip.city == "长沙"
    assert trip.start_date == "2026-12-20" and trip.end_date == "2026-12-22"
    assert trip.travelers == 2
    assert trip.budget == "moderate"
    assert trip.pace == "relaxed"
    assert trip.interests == ["美食", "亲子"]
    tasks = decision.tasks
    assert [task.expert for task in tasks] == ["itinerary", "transport", "hotel", "ticket", "weather"]
    hotel = next(task for task in tasks if task.expert == "hotel")
    assert "目的地=长沙" in hotel.task
    assert "预算=moderate" in hotel.task
    planner_message = model.invocations[0][1].content
    assert planner_message.startswith("12月20日到22日")
    assert "[当前日期]" in planner_message
    assert "Asia/Shanghai" in planner_message
    deps = {task.expert: task.depends_on for task in tasks}
    assert deps["itinerary"] == ["weather"]
    assert deps["hotel"] == ["itinerary"]


def test_plan_tasks_injects_complete_history_brief_for_modifications():
    long_answer = "已规划行程。" + "详情" * 1000
    history = [
        HistoryMessage(role="user", content="从广州去长沙，12月20日到22日，2个人"),
        HistoryMessage(role="assistant", content=long_answer),
        HistoryMessage(role="user", content="预算改成舒适"),
        HistoryMessage(role="assistant", content="好的，已按舒适预算记录。"),
    ]
    request = ExpertRequest.model_validate({
        "userMessage": "节奏改成紧凑，酒店要五一广场附近",
        "history": [item.model_dump() for item in history],
    })
    model_content = json.dumps({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-22",
            "travelers": 2,
            "budget": "comfortable",
            "pace": "紧凑",
        },
        "tasks": [{"expert": "hotel", "task": "查五一广场附近酒店"}],
    }, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content)])
    decision = asyncio.run(plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0))
    planner_message = model.invocations[0][1].content
    assert "[最近对话]" in planner_message
    assert "用户：从广州去长沙，12月20日到22日，2个人" in planner_message
    assert "预算改成舒适" in planner_message
    assert "…" in planner_message
    assert len(planner_message) < 1500
    assert decision.trip is not None
    assert decision.trip.budget == "comfortable"
    assert decision.trip.pace == "full"
    assert "目的地=长沙" in planner_message or decision.trip.city == "长沙"


def test_plan_tasks_extraction_failure_falls_back_to_keywords_without_trip():
    request = ExpertRequest.model_validate({"userMessage": "长沙明天天气怎么样"})
    model = FakeChatModel([ai_text("抱歉，无法输出 JSON")])
    decision = asyncio.run(plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0))
    assert decision.fallback is True
    assert decision.trip is None
    assert [task.expert for task in decision.tasks] == ["weather"]


def test_plan_tasks_rejects_two_day_round_trip_extracted_from_natural_language():
    request = ExpertRequest.model_validate({"userMessage": "广州到长沙12月20日到21日玩两天"})
    model_content = json.dumps({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-21",
        },
        "tasks": [{"expert": "transport", "task": "查车票"}],
    }, ensure_ascii=False)
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, FakeChatModel([ai_text(model_content)]), UsageTracker(), 1.0)
    )
    assert decision.rejected is True
    assert decision.tasks == []
    assert "往返交通至少需要占用 2 天" in decision.reason
    assert decision.trip is not None and decision.trip.end_date == "2026-12-21"


def test_single_trip_extraction_recalculates_end_date_and_keeps_transport_constraint():
    request = ExpertRequest.model_validate({"userMessage": "好的，确认改为单程，玩3天"})
    model_content = json.dumps({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-21",
        },
        "tasks": [{"expert": "transport", "task": "查广州到长沙车票"}],
    }, ensure_ascii=False)
    model = FakeChatModel([ai_text(model_content)])
    decision = asyncio.run(plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0))
    assert decision.rejected is False
    assert decision.clarifying is False
    assert decision.trip is not None and decision.trip.end_date == "2026-12-22"
    transport = next(task for task in decision.tasks if task.expert == "transport")
    assert "不查返程" in transport.task
    planner_message = model.invocations[0][1].content
    assert "[单程确认]" in planner_message
    assert "游玩天数=3天" in planner_message


def test_plan_tasks_merges_extracted_trip_with_existing_conditions():
    request = complete_request()
    model_content = json.dumps({
        "trip": {"city": "长沙", "budget": "舒适"},
        "tasks": [{"expert": "hotel", "task": "查酒店"}],
    }, ensure_ascii=False)
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, FakeChatModel([ai_text(model_content)]), UsageTracker(), 1.0)
    )
    trip = decision.trip
    assert trip is not None
    assert trip.departure_city == "广州"
    assert trip.start_date == "2026-12-20"
    assert trip.travelers == 2
    assert trip.budget == "comfortable"


def test_normalize_tasks_drops_unavailable_and_adds_default_task_text():
    request = ExpertRequest.model_validate({"userMessage": "查酒店"})
    tasks = normalize_tasks([], request, ["itinerary", "hotel"])
    assert tasks == []
    from app.contracts import DispatchTask
    normalized = normalize_tasks(
        [DispatchTask(expert="hotel", task=" "), DispatchTask(expert="ticket", task="x")],
        request,
        ["hotel"],
    )
    assert len(normalized) == 1
    assert normalized[0].expert == "hotel"
    assert normalized[0].task
