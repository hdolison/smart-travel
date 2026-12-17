import asyncio
import logging
from typing import Any, Callable
from urllib.parse import quote

from langchain_core.tools import BaseTool

from ..config import Settings
from .names import (
    AMAP_TOOL_ALIASES,
    ROLLINGGO_ALLOWED,
    TRAIN_ALLOWED,
    WEATHER_TOOL_ALIASES,
    is_amap_allowed,
)
from .spec import ToolSpec

log = logging.getLogger(__name__)

MCP_ERROR_MESSAGES = {
    "train": "12306 火车票工具调用失败，请说明限制或改用其他工具",
    "amap": "高德地图工具调用失败，请说明限制或改用其他工具",
    "openmeteo": "Open-Meteo 天气工具调用失败，请说明限制或改用其他工具",
    "rollinggo": "RollingGo 酒店与门票工具调用失败，请说明限制或改用其他工具",
}

DEFAULT_DESCRIPTIONS = {
    "train": "12306 火车票工具",
    "amap": "高德地图工具",
    "openmeteo": "Open-Meteo 天气工具",
    "rollinggo": "RollingGo 酒店与门票工具",
}


def build_connections(settings: Settings) -> dict[str, dict[str, Any]]:
    connections: dict[str, dict[str, Any]] = {}
    train_url = settings.train_mcp_url.rstrip("/")
    if not train_url.endswith("/sse"):
        train_url = train_url + "/sse"
    connections["train"] = {
        "transport": "sse",
        "url": train_url,
        "timeout": settings.mcp_timeout_seconds,
        "sse_read_timeout": max(60.0, settings.mcp_timeout_seconds * 3),
    }
    key = settings.amap_mcp_key.strip()
    if key:
        endpoint = settings.amap_mcp_url.rstrip("/") + "/mcp?key=" + quote(key, safe="")
        connections["amap"] = {
            "transport": "streamable_http",
            "url": endpoint,
            "timeout": settings.mcp_timeout_seconds,
            "sse_read_timeout": settings.mcp_timeout_seconds,
        }
    if settings.openmeteo_mcp_enabled:
        endpoint = settings.openmeteo_mcp_url.strip()
        if endpoint:
            endpoint = endpoint.rstrip("/")
            if not endpoint.endswith("/mcp"):
                endpoint = endpoint + "/mcp"
            connections["openmeteo"] = {
                "transport": "streamable_http",
                "url": endpoint,
                "timeout": settings.mcp_timeout_seconds,
                "sse_read_timeout": settings.mcp_timeout_seconds,
            }
    token = settings.rollinggo_mcp_token.strip()
    if settings.rollinggo_mcp_enabled and token:
        endpoint = (settings.rollinggo_mcp_url.rstrip("/") + "/"
                    + settings.rollinggo_mcp_endpoint.lstrip("/"))
        connections["rollinggo"] = {
            "transport": "streamable_http",
            "url": endpoint,
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": settings.mcp_timeout_seconds,
            "sse_read_timeout": settings.mcp_timeout_seconds,
        }
    return connections


def canonical_name(group: str, name: str) -> str | None:
    if group == "train":
        canonical = (name or "").replace("-", "_")
        return canonical if canonical in TRAIN_ALLOWED else None
    if group == "amap":
        if name in AMAP_TOOL_ALIASES:
            return AMAP_TOOL_ALIASES[name]
        return name if name in AMAP_TOOL_ALIASES.values() else None
    if group == "rollinggo":
        return name if name in ROLLINGGO_ALLOWED else None
    if group == "openmeteo":
        if name in WEATHER_TOOL_ALIASES:
            return WEATHER_TOOL_ALIASES[name]
        return name if name in WEATHER_TOOL_ALIASES.values() else None
    return None


async def load_mcp_group(group: str, settings: Settings,
                         client_factory: Callable[[dict[str, Any]], Any] | None = None
                         ) -> dict[str, BaseTool]:
    connections = build_connections(settings)
    connection = connections.get(group)
    if connection is None:
        return {}
    if client_factory is None:
        from langchain_mcp_adapters.client import MultiServerMCPClient
        client_factory = lambda conns: MultiServerMCPClient(conns)  # noqa: E731
    raw_tools: list[BaseTool] | None = None
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            client = client_factory({group: connection})
            raw_tools = await asyncio.wait_for(
                client.get_tools(server_name=group),
                timeout=settings.mcp_timeout_seconds,
            )
            break
        except Exception as exc:  # noqa: BLE001 - retry transient MCP startup failures
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(0.8 * (attempt + 1))
    if raw_tools is None:
        log.warning("MCP group %s unavailable: %s", group,
                    type(last_exc).__name__ if last_exc else "unknown")
        return {}
    loaded: dict[str, BaseTool] = {}
    for tool in raw_tools or []:
        raw_name = getattr(tool, "name", "")
        canonical = canonical_name(group, raw_name)
        if canonical is None or canonical in loaded:
            continue
        loaded[canonical] = tool
    if not loaded:
        log.warning("MCP group %s exposed no allowed tools", group)
    return loaded


async def load_mcp_tools(settings: Settings,
                         client_factory: Callable[[dict[str, Any]], Any] | None = None
                         ) -> dict[str, dict[str, BaseTool]]:
    groups = ("train", "amap", "openmeteo", "rollinggo")
    results = await asyncio.gather(
        *(load_mcp_group(group, settings, client_factory) for group in groups)
    )
    return {group: result for group, result in zip(groups, results)}


def _schema_of(tool: BaseTool) -> dict[str, Any]:
    schema = getattr(tool, "args_schema", None)
    if isinstance(schema, dict) and schema:
        return schema
    if hasattr(schema, "model_json_schema"):
        return schema.model_json_schema()
    return {"type": "object", "properties": {}}


def _output_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for block in value:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts) if parts else str(value)
    return str(value)


def specs_from_mcp(group: str, raw_tools: dict[str, BaseTool],
                   timeout_seconds: float) -> list[ToolSpec]:
    specs: list[ToolSpec] = []
    for raw_name, tool in raw_tools.items():
        name = canonical_name(group, raw_name)
        if name is None or any(spec.name == name for spec in specs):
            continue
        async def call(args: dict[str, Any], _tool: BaseTool = tool) -> str:
            result = await _tool.ainvoke(args)
            return _output_text(result)
        specs.append(ToolSpec(
            name=name,
            description=getattr(tool, "description", None) or DEFAULT_DESCRIPTIONS.get(group, group),
            schema=_schema_of(tool),
            source=group,
            call=call,
            timeout_seconds=timeout_seconds,
            error_message=MCP_ERROR_MESSAGES.get(group),
        ))
    return specs
