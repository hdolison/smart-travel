import asyncio
import json
import time

from app.contracts import DispatchTask, ExpertRequest, HistoryMessage, TripPlan, UsageTracker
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


ALL_EXPERTS = ["itinerary", "transport", "hotel", "ticket", "map", "search"]


def test_parse_plan_text_accepts_plain_and_fenced_json():
    plain = parse_plan_text('{"tasks":[{"expert":"hotel","task":"查酒店"}]}')
    assert plain is not None and plain.tasks[0].expert == "hotel"
    fenced = parse_plan_text('```json\n{"tasks":[{"expert":"map","task":"查天气"}]}\n```')
    assert fenced is not None and fenced.tasks[0].expert == "map"
    rejected = parse_plan_text('{"rejected":true,"reason":"天数不足","tasks":[]}')
    assert rejected is not None and rejected.rejected is True and rejected.reason == "天数不足"
    with_deps = parse_plan_text('{"tasks":[{"expert":"itinerary","task":"x","dependsOn":["map"]}]}')
    assert with_deps is not None and with_deps.tasks[0].depends_on == ["map"]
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
    assert [task.expert for task in tasks] == ["itinerary", "transport", "hotel"]
    assert tasks[0].task == "先排行程"
    deps = {task.expert: task.depends_on for task in tasks}
    assert deps == {"itinerary": [], "transport": [], "hotel": ["itinerary"]}
    assert tracker.snapshot()["total"] == 120
    assert model.bind_kwargs.get("response_format") == {"type": "json_object"}


def test_complete_trip_adds_all_experts_and_hard_dependencies():
    request = complete_request()
    model = FakeChatModel([ai_text('{"tasks":[{"expert":"hotel","task":"查酒店"}]}')])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.fallback is False
    tasks = decision.tasks
    assert [task.expert for task in tasks] == ALL_EXPERTS
    assert next(task for task in tasks if task.expert == "hotel").task == "查酒店"
    deps = {task.expert: task.depends_on for task in tasks}
    assert deps["itinerary"] == ["map"]
    assert deps["hotel"] == ["itinerary"]
    assert deps["ticket"] == ["itinerary"]
    assert deps["transport"] == []
    assert deps["map"] == []
    assert deps["search"] == []


def test_plan_tasks_invalid_json_uses_heuristic_fallback():
    request = complete_request()
    model = FakeChatModel([ai_text("抱歉，我无法输出 JSON")])
    decision = asyncio.run(
        plan_tasks(request, ALL_EXPERTS, model, UsageTracker(), 1.0)
    )
    assert decision.fallback is True
    assert decision.rejected is False
    assert [task.expert for task in decision.tasks] == ALL_EXPERTS
    assert {task.expert: task.depends_on for task in decision.tasks}["itinerary"] == ["map"]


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


def test_resolve_dependencies_keeps_declared_edges_and_drops_cycles():
    tasks = [
        DispatchTask(expert="itinerary", task="行程", depends_on=["map"]),
        DispatchTask(expert="map", task="天气", depends_on=["itinerary"]),
        DispatchTask(expert="hotel", task="酒店", depends_on=["itinerary", "unknown"]),
        DispatchTask(expert="transport", task="车票", depends_on=["itinerary"]),
        DispatchTask(expert="search", task="搜索", depends_on=["transport"]),
    ]
    resolved = resolve_dependencies(tasks)
    deps = {task.expert: task.depends_on for task in resolved}
    assert deps["itinerary"] == ["map"]
    assert deps["map"] == []
    assert deps["hotel"] == ["itinerary"]
    assert deps["transport"] == ["itinerary"]
    assert deps["search"] == ["transport"]


def test_resolve_dependencies_adds_hard_map_before_itinerary():
    tasks = [
        DispatchTask(expert="itinerary", task="行程"),
        DispatchTask(expert="map", task="天气"),
        DispatchTask(expert="transport", task="车票"),
    ]
    deps = {task.expert: task.depends_on for task in resolve_dependencies(tasks)}
    assert deps == {"itinerary": ["map"], "map": [], "transport": []}


def test_heuristic_plan_selects_only_needed_experts_for_simple_questions():
    def experts(message):
        request = ExpertRequest.model_validate({"userMessage": message, "searchEnabled": True})
        return [task.expert for task in heuristic_plan(request, ALL_EXPERTS)]

    assert experts("长沙到广州还有高铁票吗") == ["transport"]
    assert experts("长沙明天天气怎么样") == ["map"]
    assert experts("五一广场附近酒店推荐") == ["hotel"]
    assert experts("岳麓山门票多少钱") == ["ticket"]
    assert experts("长沙三日游怎么安排") == ["itinerary"]
    assert "search" in experts("长沙最近有什么新开的亲子乐园")


def test_heuristic_plan_excludes_unavailable_experts_and_transport_when_same_city():
    request = complete_request()
    request.trip = TripPlan(departureCity="长沙", city="长沙", startDate="2026-12-20",
                            endDate="2026-12-22")
    tasks = heuristic_plan(request, ["itinerary", "transport", "map"])
    assert [task.expert for task in tasks] == ["itinerary", "map"]
    tasks = heuristic_plan(request, ["itinerary", "hotel"])
    assert [task.expert for task in tasks] == ["itinerary", "hotel"]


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
