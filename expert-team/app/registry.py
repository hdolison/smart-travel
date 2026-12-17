import asyncio
import contextvars
import json
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterable

from langchain_core.tools import BaseTool, StructuredTool

from .config import Settings
from .sse import EventSink
from .tools.guards import (
    error_json,
    redact_text,
    summarize_args,
    truncate_result,
    validate_map_tool,
    validate_weather_tool,
)
from .tools.spec import ToolInputError, ToolSpec, ToolUpstreamError

log = logging.getLogger(__name__)

MCP_SOURCES = {"train", "amap", "openmeteo", "rollinggo"}

TOTAL_LIMIT_MESSAGE = "工具调用次数已达上限，请基于已有信息给出结论"
SEARCH_LIMIT_MESSAGE = "联网搜索次数已达上限，请基于已有搜索结果回答或直接给出结论"
FETCH_LIMIT_MESSAGE = "网页阅读次数已达上限，请基于已有内容回答"
SOURCE_LABELS = {
    "train": "12306 火车票",
    "amap": "高德地图",
    "openmeteo": "Open-Meteo 天气",
    "rollinggo": "RollingGo 酒店与门票",
    "china-travel-kit": "china-travel-kit",
    "deepseek": "联网搜索",
}


@dataclass
class _Counter:
    limit: int
    used: int = 0

    def try_acquire(self) -> bool:
        if self.used >= max(0, self.limit):
            return False
        self.used += 1
        return True


class ToolRegistry:
    def __init__(self, settings: Settings, specs: Iterable[ToolSpec], sink: EventSink,
                 compressor: Any | None = None) -> None:
        self._settings = settings
        self._sink = sink
        self._specs = {spec.name: spec for spec in specs}
        self._compressor = compressor
        self._total = _Counter(settings.max_tool_calls)
        self._search = _Counter(settings.max_search_calls)
        self._fetch = _Counter(settings.max_fetch_calls)
        self._lc_tools: dict[str, BaseTool] = {}
        self._active_agent: contextvars.ContextVar[str | None] = contextvars.ContextVar(
            f"active_agent_{id(self)}", default=None)

    @contextmanager
    def active_agent(self, expert_id: str):
        token = self._active_agent.set(expert_id)
        try:
            yield
        finally:
            self._active_agent.reset(token)

    @property
    def tool_names(self) -> set[str]:
        return set(self._specs)

    @property
    def total_used(self) -> int:
        return self._total.used

    @property
    def search_used(self) -> int:
        return self._search.used

    @property
    def fetch_used(self) -> int:
        return self._fetch.used

    def has(self, name: str) -> bool:
        return name in self._specs

    def build_tools(self, names: Iterable[str]) -> list[BaseTool]:
        tools: list[BaseTool] = []
        for name in names:
            spec = self._specs.get(name)
            if spec is None:
                continue
            tool = self._lc_tools.get(name)
            if tool is None:
                tool = self._make_tool(spec)
                self._lc_tools[name] = tool
            tools.append(tool)
        return tools

    def _make_tool(self, spec: ToolSpec) -> BaseTool:
        async def runner(**kwargs: Any) -> str:
            return await self._invoke(spec, kwargs)

        return StructuredTool(
            name=spec.name,
            description=spec.description,
            args_schema=spec.schema,
            coroutine=runner,
        )

    async def _invoke(self, spec: ToolSpec, args: dict[str, Any]) -> str:
        agent = self._active_agent.get()
        start_payload: dict[str, Any] = {"tool": spec.name, "argsSummary": summarize_args(args)}
        if agent:
            start_payload["agent"] = agent
        self._sink.emit("tool_start", start_payload)
        started = time.monotonic()
        ok = False
        try:
            if spec.name.startswith("map_"):
                guard_error = validate_map_tool(spec.name, args)
                if guard_error is not None:
                    return error_json(guard_error)
            if spec.name.startswith("weather_"):
                guard_error = validate_weather_tool(spec.name, args)
                if guard_error is not None:
                    return error_json(guard_error)
            if spec.category == "search":
                if not self._search.try_acquire():
                    return error_json(SEARCH_LIMIT_MESSAGE)
            elif spec.category == "fetch":
                if not self._fetch.try_acquire():
                    return error_json(FETCH_LIMIT_MESSAGE)
            if not self._total.try_acquire():
                return error_json(TOTAL_LIMIT_MESSAGE)
            timeout = spec.timeout_seconds
            if timeout is None:
                timeout = (self._settings.mcp_timeout_seconds
                           if spec.source in MCP_SOURCES
                           else self._settings.http_timeout_seconds)
            result = await asyncio.wait_for(spec.call(args), timeout=timeout)
            ok = True
            text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
            text = redact_text(text)
            limit = self._settings.tool_result_max_chars
            if len(text) > limit and self._compressor is not None:
                try:
                    compressed = await self._compressor.compress(spec.name, text)
                    if compressed and len(compressed) < len(text):
                        log.info("tool %s result compressed: %d -> %d chars",
                                 spec.name, len(text), len(compressed))
                        return compressed
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - compression failure falls back to truncation
                    log.warning("tool %s result compression failed: %s", spec.name, type(exc).__name__)
            return truncate_result(text, limit)
        except ToolInputError as exc:
            return error_json(str(exc))
        except ToolUpstreamError as exc:
            return error_json(exc.message or spec.error_message or "工具暂时不可用，请说明限制")
        except asyncio.TimeoutError:
            label = SOURCE_LABELS.get(spec.source, spec.source)
            return error_json(f"{label}工具调用超时，请说明限制或改用其他方式")
        except Exception as exc:
            log.warning("tool %s failed: %s", spec.name, type(exc).__name__)
            return error_json(spec.error_message or "工具调用失败，请说明限制")
        finally:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            end_payload: dict[str, Any] = {"tool": spec.name, "ok": ok, "ms": elapsed_ms}
            if agent:
                end_payload["agent"] = agent
            self._sink.emit("tool_end", end_payload)
