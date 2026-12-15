import asyncio
import json

from app.sse import QueueSink, format_event


def test_format_event_is_single_sse_frame():
    frame = format_event("delta", {"channel": "answer", "text": "你好"})
    assert frame.startswith("event: delta\ndata: ")
    assert frame.endswith("\n\n")
    payload = frame.split("data: ", 1)[1].strip()
    assert json.loads(payload) == {"channel": "answer", "text": "你好"}


def test_queue_sink_streams_events_then_closes():
    async def scenario():
        sink = QueueSink()
        sink.emit("tool_start", {"tool": "plan_itinerary", "argsSummary": "{}"})
        sink.emit("done", {"finishReason": "stop"})
        sink.close()
        frames = []
        async for frame in sink.stream(heartbeat_seconds=1):
            frames.append(frame)
        return frames

    frames = asyncio.run(scenario())
    assert len(frames) == 2
    assert frames[0].startswith("event: tool_start\n")
    assert frames[1].startswith("event: done\n")
    assert sink_closed_check(frames)


def sink_closed_check(frames):
    return all(frame.endswith("\n\n") for frame in frames)


def test_queue_sink_emits_heartbeat_then_event():
    async def scenario():
        sink = QueueSink()
        generator = sink.stream(heartbeat_seconds=0.01)
        first = await generator.__anext__()
        sink.emit("done", {"finishReason": "stop"})
        second = await generator.__anext__()
        sink.close()
        try:
            await generator.__anext__()
            third = None
        except StopAsyncIteration:
            third = "stopped"
        await generator.aclose()
        return first, second, third

    first, second, third = asyncio.run(scenario())
    assert first == ": ping\n\n"
    assert second.startswith("event: done\n")
    assert third == "stopped"


def test_queue_sink_ignores_events_after_close():
    sink = QueueSink()
    sink.close()
    sink.emit("delta", {"channel": "answer", "text": "ignored"})
    assert sink._queue.qsize() == 1
