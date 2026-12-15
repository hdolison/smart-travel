import asyncio
import json
from typing import Any, AsyncIterator, Protocol


class EventSink(Protocol):
    def emit(self, event: str, data: dict[str, Any]) -> None: ...


def format_event(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


class QueueSink:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.closed = False

    def emit(self, event: str, data: dict[str, Any]) -> None:
        if not self.closed:
            self._queue.put_nowait(format_event(event, data))

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._queue.put_nowait(None)

    async def stream(self, heartbeat_seconds: float = 10.0) -> AsyncIterator[str]:
        try:
            while True:
                try:
                    item = await asyncio.wait_for(self._queue.get(), timeout=heartbeat_seconds)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if item is None:
                    return
                yield item
        finally:
            self.closed = True
