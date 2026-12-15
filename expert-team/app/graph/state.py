from typing import Any, TypedDict

from ..contracts import ExpertRequest, UsageTracker


class TeamState(TypedDict, total=False):
    request: ExpertRequest
    available: list[str]
    tasks: list[dict[str, Any]]
    results: list[dict[str, Any]]
    pending_tasks: list[dict[str, Any]]
    rejected_reason: str
    clarify_question: str
    tracker: UsageTracker
    deadline_at: float
    planner_fallback: bool
