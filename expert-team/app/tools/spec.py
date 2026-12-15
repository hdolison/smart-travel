from dataclasses import dataclass
from typing import Any, Awaitable, Callable


class ToolInputError(Exception):
    pass


class ToolUpstreamError(Exception):
    def __init__(self, message: str = "") -> None:
        super().__init__(message)
        self.message = message


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    source: str
    call: Callable[[dict[str, Any]], Awaitable[str]]
    category: str = "normal"
    timeout_seconds: float | None = None
    error_message: str | None = None
