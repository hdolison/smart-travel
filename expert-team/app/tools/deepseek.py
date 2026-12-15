import asyncio
import ipaddress
import json
import socket
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from .spec import ToolInputError, ToolSpec, ToolUpstreamError

MAX_CONTENT_CHARS = 8_000


def _resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None)
    addresses: list[str] = []
    for info in infos:
        try:
            addresses.append(str(info[4][0]))
        except (IndexError, TypeError):
            continue
    return addresses


async def validate_url(raw_url: str,
                       resolver: Callable[[str], list[str]] | None = None) -> str | None:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return "链接格式不正确或无法解析"
    try:
        parsed = urlparse(raw_url)
    except ValueError:
        return "链接格式不正确或无法解析"
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return "只允许 http/https 链接"
    if parsed.username is not None or parsed.password is not None:
        return "链接不能包含用户名或密码"
    host = parsed.hostname
    if not host:
        return "链接缺少 host"
    lower_host = host.lower()
    if lower_host == "localhost" or lower_host.endswith(".localhost"):
        return "不允许访问本机地址"
    try:
        literal = ipaddress.ip_address(lower_host)
        addresses = [str(literal)]
    except ValueError:
        try:
            if resolver is not None:
                addresses = resolver(host)
            else:
                loop = asyncio.get_running_loop()
                addresses = await loop.getaddrinfo(host, None)
                addresses = [str(info[4][0]) for info in addresses]
        except (socket.gaierror, OSError, UnicodeError):
            return "链接格式不正确或无法解析"
    if not addresses:
        return "链接格式不正确或无法解析"
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError:
            return "链接格式不正确或无法解析"
        if ip.is_unspecified or ip.is_loopback or ip.is_link_local:
            return "不允许访问本机地址"
        if ip.is_private or ip.is_reserved or ip.is_multicast or not ip.is_global:
            return "不允许访问内网地址"
    return None


def _endpoint(base_url: str, path: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1") and path.startswith("/v1/"):
        return base + path[len("/v1"):]
    return base + path


class DeepSeekClient:
    def __init__(self, base_url: str, api_key: str, timeout_seconds: float,
                 provider: str = "deepseek",
                 transport: httpx.AsyncBaseTransport | None = None,
                 resolver: Callable[[str], list[str]] | None = None) -> None:
        self._base_url = base_url
        self._api_key = (api_key or "").strip()
        self._timeout = timeout_seconds
        self._provider = (provider or "").strip().lower()
        self._transport = transport
        self._resolver = resolver

    @property
    def configured(self) -> bool:
        return bool(self._api_key) and self._provider == "deepseek"

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise ToolUpstreamError("联网搜索未配置")
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                response = await client.post(_endpoint(self._base_url, path), json=body, headers=headers)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ToolUpstreamError() from exc
        if not isinstance(payload, dict):
            raise ToolUpstreamError()
        return payload

    async def search(self, args: dict[str, Any]) -> str:
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ToolInputError("deepseek_web_search 需要 query")
        count = args.get("count", 5)
        try:
            count_int = int(count)
        except (TypeError, ValueError):
            count_int = 5
        count_int = max(1, min(count_int, 10))
        payload = await self._post("/v1/tools/search", {
            "query": query.strip(),
            "count": count_int,
            "need_content": False,
        })
        results = payload.get("results")
        if not isinstance(results, list):
            return "[]"
        mapped = []
        for item in results:
            if not isinstance(item, dict):
                continue
            mapped.append({
                "title": item.get("title") or "",
                "url": item.get("url") or "",
                "snippet": item.get("snippet") or "",
                "summary": item.get("summary") or "",
                "date": item.get("date"),
                "authority": item.get("authority"),
            })
        return json.dumps(mapped, ensure_ascii=False)

    async def fetch(self, args: dict[str, Any]) -> str:
        url = args.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ToolInputError("deepseek_read_url 需要 url")
        url = url.strip()
        safety_error = await validate_url(url, resolver=self._resolver)
        if safety_error is not None:
            raise ToolInputError(safety_error)
        payload = await self._post("/v1/tools/fetch", {"url": url})
        content = payload.get("content")
        if not isinstance(content, str):
            content = ""
        if len(content) > MAX_CONTENT_CHARS:
            content = content[:MAX_CONTENT_CHARS] + "\n...[truncated]"
        return json.dumps({
            "url": url,
            "title": payload.get("title") or "",
            "content": content,
        }, ensure_ascii=False)


SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "要联网搜索的问题或关键词"},
        "count": {"type": "integer", "minimum": 1, "maximum": 10, "description": "返回条数，默认5"},
    },
    "required": ["query"],
    "additionalProperties": False,
}

FETCH_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "description": "要阅读的 http/https 链接"},
    },
    "required": ["url"],
    "additionalProperties": False,
}


def build_specs(client: DeepSeekClient) -> list[ToolSpec]:
    if not client.configured:
        return []
    return [
        ToolSpec(
            name="deepseek_web_search",
            description="联网搜索公开网页，返回标题、URL、摘要与发布时间。必须把结果中的链接列在回答的参考来源中。",
            schema=SEARCH_SCHEMA,
            source="deepseek",
            call=client.search,
            category="search",
            error_message="联网搜索失败，请说明限制或换一个查询",
        ),
        ToolSpec(
            name="deepseek_read_url",
            description="阅读一个公开网页并提取正文，仅用于联网搜索返回的链接。",
            schema=FETCH_SCHEMA,
            source="deepseek",
            call=client.fetch,
            category="fetch",
            error_message="网页读取失败，请更换链接或基于搜索摘要回答",
        ),
    ]
