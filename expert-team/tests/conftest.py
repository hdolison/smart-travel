import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk

from app.config import Settings
from app.tools.spec import ToolSpec


class RecordingSink:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, event: str, data: dict[str, Any]) -> None:
        self.events.append((event, dict(data)))

    def names(self) -> list[str]:
        return [event for event, _ in self.events]

    def of(self, event: str) -> list[dict[str, Any]]:
        return [data for name, data in self.events if name == event]


@dataclass
class Slow:
    delay: float
    response: Any = None


@dataclass
class FakeChunk:
    content: str = ""
    usage_metadata: dict[str, Any] | None = None
    additional_kwargs: dict[str, Any] = field(default_factory=dict)


class FakeChatModel:
    def __init__(self, script: list[Any] | None = None,
                 stream_chunks: list[Any] | None = None) -> None:
        self.script = list(script or [])
        self.stream_chunks = list(stream_chunks or [])
        self.invocations: list[list[Any]] = []
        self.stream_messages: list[Any] | None = None
        self.bind_kwargs: dict[str, Any] = {}
        self.bound_tools: list[Any] = []

    def bind(self, **kwargs: Any) -> "FakeChatModel":
        self.bind_kwargs.update(kwargs)
        return self

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> "FakeChatModel":
        self.bound_tools = list(tools)
        return self

    async def ainvoke(self, messages: list[Any], **kwargs: Any) -> Any:
        self.invocations.append(list(messages))
        if not self.script:
            raise AssertionError("FakeChatModel has no scripted ainvoke response left")
        item = self.script.pop(0)
        if isinstance(item, Slow):
            await asyncio.sleep(item.delay)
            item = item.response
        if callable(item):
            item = item(messages)
            if isinstance(item, Slow):
                await asyncio.sleep(item.delay)
                item = item.response
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, str):
            return AIMessage(content=item)
        return item

    async def astream(self, messages: list[Any], **kwargs: Any):
        self.stream_messages = list(messages)
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Slow):
                await asyncio.sleep(item.delay)
                item = item.response
            if callable(item):
                item = item(messages)
                if isinstance(item, Slow):
                    await asyncio.sleep(item.delay)
                    item = item.response
            if isinstance(item, BaseException):
                raise item
            if isinstance(item, str):
                item = AIMessage(content=item)
            if isinstance(item, FakeChunk):
                await asyncio.sleep(0)
                yield item
                return
            if isinstance(item, AIMessage):
                tool_chunks = []
                for index, call in enumerate(getattr(item, "tool_calls", None) or []):
                    args = call.get("args")
                    if not isinstance(args, str):
                        args = json.dumps(args or {}, ensure_ascii=False)
                    tool_chunks.append({
                        "name": call.get("name", ""),
                        "args": args,
                        "id": call.get("id") or f"call_{index}",
                        "index": index,
                        "type": "tool_call_chunk",
                    })
                content = item.content
                if isinstance(content, str) and len(content) > 8 and not tool_chunks:
                    middle = len(content) // 2
                    yield AIMessageChunk(content=content[:middle])
                    yield AIMessageChunk(content=content[middle:],
                                         usage_metadata=item.usage_metadata)
                else:
                    yield AIMessageChunk(content=content,
                                         tool_call_chunks=tool_chunks,
                                         usage_metadata=item.usage_metadata)
                return
            yield item
            return
        for chunk in self.stream_chunks:
            await asyncio.sleep(0)
            if isinstance(chunk, BaseException):
                raise chunk
            if isinstance(chunk, Slow):
                await asyncio.sleep(chunk.delay)
                chunk = chunk.response
            yield chunk


class RoutedChatModel:
    ROUTES = (
        ("你是出行管家，负责校验", "planner"),
        ("你负责行程助手", "itinerary"),
        ("车票助手", "transport"),
        ("你负责高德地图交通助手", "map"),
        ("你负责 Open-Meteo 天气助手", "weather"),
        ("酒店助手", "hotel"),
        ("门票助手", "ticket"),
        ("搜索助手", "search"),
    )

    def __init__(self, scripts: dict[str, list[Any]]) -> None:
        self.models = {key: FakeChatModel(script=list(value)) for key, value in scripts.items()}
        self.bind_kwargs: dict[str, Any] = {}
        self.bound_tools: list[Any] = []

    def bind(self, **kwargs: Any) -> "RoutedChatModel":
        self.bind_kwargs.update(kwargs)
        return self

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> "RoutedChatModel":
        self.bound_tools = list(tools)
        return self

    def _key(self, messages: list[Any]) -> str:
        system = messages[0].content if messages else ""
        for marker, key in self.ROUTES:
            if marker in system:
                return key
        raise AssertionError(f"RoutedChatModel cannot route system prompt: {system[:80]}")

    def _model(self, messages: list[Any]) -> FakeChatModel:
        key = self._key(messages)
        if key not in self.models:
            raise AssertionError(f"RoutedChatModel has no scripted model for {key}")
        return self.models[key]

    async def ainvoke(self, messages: list[Any], **kwargs: Any) -> Any:
        return await self._model(messages).ainvoke(messages, **kwargs)

    async def astream(self, messages: list[Any], **kwargs: Any):
        async for chunk in self._model(messages).astream(messages, **kwargs):
            yield chunk


def tool_call(name: str, args: dict[str, Any] | None = None, call_id: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "args": args or {},
        "id": call_id or f"call_{name}_{id(args)}",
        "type": "tool_call",
    }


def ai_tools(*calls: dict[str, Any], content: str = "",
             usage: dict[str, Any] | None = None) -> AIMessage:
    return AIMessage(content=content, tool_calls=list(calls), usage_metadata=usage)


def ai_text(text: str, usage: dict[str, Any] | None = None) -> AIMessage:
    return AIMessage(content=text, usage_metadata=usage)


def fake_spec(name: str, *, result: Any = None, source: str = "fake",
              category: str = "normal", delay: float = 0.0,
              calls: list[tuple[str, dict[str, Any]]] | None = None,
              timeout_seconds: float | None = None) -> ToolSpec:
    async def call(args: dict[str, Any]) -> str:
        if delay:
            await asyncio.sleep(delay)
        if calls is not None:
            calls.append((name, dict(args)))
        if result is None:
            return json.dumps({"ok": True, "tool": name, "args": args}, ensure_ascii=False)
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)

    return ToolSpec(
        name=name,
        description=f"{name} fake tool",
        schema={"type": "object", "properties": {}, "additionalProperties": True},
        source=source,
        call=call,
        category=category,
        timeout_seconds=timeout_seconds,
    )


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "internal_token": "test-internal-token",
        "siliconflow_api_key": "test-model-key",
        "model": "test-model",
        "deepseek_api_key": "",
        "rollinggo_mcp_enabled": False,
        "amap_mcp_key": "",
        "openmeteo_mcp_enabled": False,
        "openmeteo_mcp_url": "http://openmeteo-mcp:8000/mcp",
        "sse_heartbeat_seconds": 5.0,
    }
    values.update(overrides)
    return Settings(**values)


def usage_meta(prompt: int, completion: int, reasoning: int = 0) -> dict[str, Any]:
    details = {"reasoning": reasoning} if reasoning else {}
    return {
        "input_tokens": prompt,
        "output_tokens": completion,
        "total_tokens": prompt + completion,
        "output_token_details": details,
    }
