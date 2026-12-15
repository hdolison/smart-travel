import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.tools.catalog import ToolCatalog
from app.tools.chinatravel import ChinaTravelKitClient
from conftest import make_settings


class _Provider:
    def __init__(self, configured: bool = True) -> None:
        self.configured = configured


def _catalog(with_itinerary: bool = True) -> ToolCatalog:
    specs = {}
    if with_itinerary:
        client = ChinaTravelKitClient("http://ctk", 5)
        for spec in client.tool_specs():
            specs[spec.name] = spec
    return ToolCatalog(specs=specs)


def _client(settings: Settings, *, provider=None, runner=None, catalog=None) -> TestClient:
    app = create_app(
        settings,
        catalog=catalog if catalog is not None else _catalog(),
        model_provider=provider or _Provider(True),
        mcp_loader=lambda _settings: _async_empty(),
        runner=runner,
    )
    return TestClient(app)


async def _async_empty():
    return {}


def test_internal_stream_requires_valid_token():
    settings = make_settings(internal_token="secret-token")
    seen = []

    async def runner(request, deps):
        seen.append(request)
        deps.sink.emit("done", {"finishReason": "stop"})

    with _client(settings, runner=runner) as client:
        missing = client.post("/internal/expert/stream", json={"userMessage": "hi"})
        wrong = client.post("/internal/expert/stream", json={"userMessage": "hi"},
                            headers={"X-Internal-Token": "wrong"})
        ok = client.post("/internal/expert/stream", json={"userMessage": "hi"},
                         headers={"X-Internal-Token": "secret-token"})
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert ok.status_code == 200
    assert len(seen) == 1 and seen[0].user_message == "hi"


def test_empty_server_token_always_rejects():
    settings = make_settings(internal_token="")

    async def runner(request, deps):
        deps.sink.emit("done", {"finishReason": "stop"})

    with _client(settings, runner=runner) as client:
        response = client.post("/internal/expert/stream", json={"userMessage": "hi"},
                               headers={"X-Internal-Token": ""})
        response2 = client.post("/internal/expert/stream", json={"userMessage": "hi"})
    assert response.status_code == 401
    assert response2.status_code == 401


def test_stream_route_frames_and_terminal_events():
    settings = make_settings(internal_token="secret-token")
    received = []

    async def runner(request, deps):
        received.append(request)
        deps.sink.emit("tool_start", {"tool": "expert_itinerary", "argsSummary": "{}"})
        deps.sink.emit("tool_end", {"tool": "expert_itinerary", "ok": True, "ms": 12})
        deps.sink.emit("delta", {"channel": "answer", "text": "你好"})
        deps.sink.emit("usage", {"prompt": 10, "completion": 5, "reasoning": 0,
                                 "total": 15, "source": "API"})
        deps.sink.emit("done", {"finishReason": "stop"})

    payload = {
        "requestId": "req-1",
        "traceId": "trace-1",
        "userId": "u1",
        "model": "m1",
        "thinking": False,
        "searchEnabled": True,
        "systemPrompt": "sp",
        "userMessage": "长沙三日游",
        "trip": {"departureCity": "广州", "city": "长沙",
                 "startDate": "2026-12-20", "endDate": "2026-12-22"},
        "history": [{"role": "user", "content": "之前的问题"}],
        "deadlineSeconds": 60,
    }
    with _client(settings, runner=runner) as client:
        response = client.post("/internal/expert/stream", json=payload,
                               headers={"X-Internal-Token": "secret-token"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = [frame for frame in response.text.split("\n\n") if frame.strip()]
    assert len(frames) == 5
    parsed = []
    for frame in frames:
        lines = frame.split("\n")
        assert lines[0].startswith("event: ")
        assert lines[1].startswith("data: ")
        parsed.append((lines[0][len("event: "):], json.loads(lines[1][len("data: "):])))
    assert [name for name, _ in parsed] == [
        "tool_start", "tool_end", "delta", "usage", "done",
    ]
    assert parsed[2][1] == {"channel": "answer", "text": "你好"}
    assert parsed[4][1] == {"finishReason": "stop"}
    assert received[0].request_id == "req-1"
    assert received[0].trip is not None and received[0].trip.departure_city == "广州"


def test_runner_exception_is_reported_as_sse_error_and_stream_closes():
    settings = make_settings(internal_token="secret-token")

    async def runner(request, deps):
        raise RuntimeError("boom Bearer top-secret")

    with _client(settings, runner=runner) as client:
        response = client.post("/internal/expert/stream", json={"userMessage": "hi"},
                               headers={"X-Internal-Token": "secret-token"})
    assert response.status_code == 200
    events = [line for line in response.text.splitlines() if line.startswith("event: ")]
    assert events == ["event: usage", "event: error"]
    assert "top-secret" not in response.text


def test_health_and_ready_depend_on_model_and_travel_experts():
    settings = make_settings(internal_token="secret-token")
    with _client(settings, provider=_Provider(False)) as client:
        health = client.get("/health")
        ready = client.get("/ready")
    assert health.status_code == 503
    assert health.json()["components"]["model"] is False
    assert ready.status_code == 503

    with _client(settings, provider=_Provider(True)) as client:
        health = client.get("/health")
        ready = client.get("/ready")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert ready.status_code == 200
    components = health.json()["components"]
    assert components["model"] is True
    assert components["itinerary"] is True
    assert components["transport"] is False
    assert components["hotel"] is False

    with _client(settings, provider=_Provider(True), catalog=ToolCatalog()) as client:
        health = client.get("/health")
        ready = client.get("/ready")
    assert health.status_code == 200
    assert ready.status_code == 503
