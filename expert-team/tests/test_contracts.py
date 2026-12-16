from app.contracts import DispatchPlan, ExpertRequest, TripPlan, UsageTracker


def test_request_parses_java_camel_case_payload():
    payload = {
        "requestId": "req-1",
        "traceId": "trace-1",
        "userId": "user-1",
        "model": "deepseek-ai/DeepSeek-V4.1-Flash",
        "thinking": True,
        "searchEnabled": True,
        "systemPrompt": "system prompt",
        "userMessage": "长沙三日游",
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-22",
            "travelers": 2,
            "budget": "moderate",
            "pace": "balanced",
            "interests": ["美食", "亲子"],
        },
        "history": [{"role": "user", "content": "你好"}, {"role": "assistant", "content": "你好！"}],
        "deadlineSeconds": 170,
        "unknownField": "ignored",
    }
    request = ExpertRequest.model_validate(payload)
    assert request.request_id == "req-1"
    assert request.model == "deepseek-ai/DeepSeek-V4.1-Flash"
    assert request.search_enabled is True
    assert request.deadline_seconds == 170
    assert request.trip is not None
    assert request.trip.departure_city == "广州"
    assert request.trip.start_date == "2026-12-20"
    assert request.trip.interests == ["美食", "亲子"]
    assert [item.role for item in request.history] == ["user", "assistant"]


def test_request_defaults_when_optional_fields_missing():
    request = ExpertRequest.model_validate({"userMessage": "长沙天气"})
    assert request.model == ""
    assert request.trip is None
    assert request.history == []
    assert request.deadline_seconds == 170
    assert request.thinking is False
    assert request.search_enabled is False


def test_trip_plan_populates_by_python_name():
    trip = TripPlan(departure_city="广州", city="长沙", start_date="2026-12-20", end_date="2026-12-22")
    assert trip.departure_city == "广州"
    assert trip.interests == []


def test_dispatch_plan_validation():
    plan = DispatchPlan.model_validate({"tasks": [{"expert": "itinerary", "task": "行程"}]})
    assert plan.tasks[0].expert == "itinerary"
    empty = DispatchPlan.model_validate({})
    assert empty.tasks == []


def test_dispatch_plan_parses_extracted_trip_with_lenient_fields():
    plan = DispatchPlan.model_validate({
        "trip": {
            "departureCity": "广州",
            "city": "长沙",
            "startDate": "2026-12-20",
            "endDate": "2026-12-22",
            "travelers": "2人",
            "budget": "适中",
            "pace": "轻松",
            "interests": None,
        },
        "tasks": [],
    })
    assert plan.trip is not None
    assert plan.trip.departure_city == "广州"
    assert plan.trip.city == "长沙"
    assert plan.trip.travelers == 2
    assert plan.trip.budget == "适中"
    assert plan.trip.interests == []


def test_usage_tracker_aggregates_api_usage():
    tracker = UsageTracker()
    tracker.add(100, 20, 5, 120)
    tracker.add(200, 30, 0, 230)
    snapshot = tracker.snapshot()
    assert snapshot == {"prompt": 300, "completion": 50, "reasoning": 5, "total": 350, "source": "API"}
    assert tracker.calls == 2


def test_usage_tracker_marks_estimate_and_zero_calls():
    tracker = UsageTracker()
    empty = tracker.snapshot()
    assert empty["source"] == "ESTIMATE"
    assert empty["total"] == 0
    tracker.add(10, 5, 0, 0, estimated=True)
    snapshot = tracker.snapshot()
    assert snapshot["total"] == 15
    assert snapshot["source"] == "ESTIMATE"
