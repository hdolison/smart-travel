from typing import Any

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI

from .config import Settings
from .contracts import UsageTracker


class ModelNotConfigured(RuntimeError):
    pass


class ModelProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def configured(self) -> bool:
        return bool(self._settings.siliconflow_api_key.strip())

    def create(self, *, thinking: bool = False, streaming: bool = False,
               model: str | None = None, temperature: float | None = None,
               max_tokens: int | None = None, timeout: float | None = None,
               max_retries: int | None = None) -> ChatOpenAI:
        settings = self._settings
        if not self.configured:
            raise ModelNotConfigured("EXPERT_SILICONFLOW_API_KEY is not configured")
        base_url = settings.siliconflow_base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"
        kwargs: dict[str, Any] = {
            "model": model or settings.model,
            "api_key": settings.siliconflow_api_key,
            "base_url": base_url,
            "temperature": settings.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or settings.max_output_tokens,
            "timeout": settings.http_timeout_seconds if timeout is None else timeout,
            "max_retries": 1 if max_retries is None else max_retries,
        }
        if streaming:
            kwargs["streaming"] = True
            kwargs["stream_usage"] = True
        if thinking:
            kwargs["extra_body"] = {"enable_thinking": True}
        return ChatOpenAI(**kwargs)


def extract_usage(response: Any) -> tuple[int, int, int, int] | None:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict) and usage:
        prompt = _as_int(usage.get("input_tokens"))
        completion = _as_int(usage.get("output_tokens"))
        total = _as_int(usage.get("total_tokens"))
        details = usage.get("output_token_details") or {}
        reasoning = _as_int(details.get("reasoning") if isinstance(details, dict) else None)
        if total > 0 or prompt > 0 or completion > 0:
            return prompt, completion, reasoning, total or prompt + completion
    meta = getattr(response, "response_metadata", None) or {}
    token_usage = None
    if isinstance(meta, dict):
        token_usage = meta.get("token_usage") or meta.get("usage")
    if isinstance(token_usage, dict) and token_usage:
        prompt = _as_int(token_usage.get("prompt_tokens"))
        completion = _as_int(token_usage.get("completion_tokens"))
        total = _as_int(token_usage.get("total_tokens"))
        details = token_usage.get("completion_tokens_details") or {}
        reasoning = _as_int(details.get("reasoning_tokens") if isinstance(details, dict) else None)
        if total > 0 or prompt > 0 or completion > 0:
            return prompt, completion, reasoning, total or prompt + completion
    return None


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 1) // 2)


def record_response_usage(tracker: UsageTracker, response: Any, prompt_text: str,
                          output_text: str) -> None:
    usage = extract_usage(response)
    if usage is not None:
        tracker.add(*usage)
        return
    prompt = estimate_tokens(prompt_text)
    completion = estimate_tokens(output_text)
    tracker.add(prompt, completion, 0, prompt + completion, estimated=True)


def _as_int(value: Any) -> int:
    if value is None:
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") in ("text", "output_text"):
                    text = block.get("text")
                    if isinstance(text, str):
                        parts.append(text)
        return "".join(parts)
    return str(content or "")


def chunk_reasoning_text(chunk: Any) -> str:
    if chunk is None:
        return ""
    extra = getattr(chunk, "additional_kwargs", None) or {}
    if isinstance(extra, dict):
        for key in ("reasoning_content", "reasoning"):
            value = extra.get(key)
            if isinstance(value, str) and value:
                return value
    content = getattr(chunk, "content", None)
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in ("reasoning", "thinking"):
                value = block.get("reasoning") or block.get("thinking") or block.get("text")
                if isinstance(value, str):
                    parts.append(value)
        return "".join(parts)
    return ""


def message_texts(messages: list[BaseMessage]) -> str:
    return "\n".join(message_text(message) for message in messages)
