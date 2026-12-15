from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["user", "assistant"]
    content: str


class TripPlan(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    departure_city: str | None = Field(default=None, alias="departureCity")
    city: str | None = None
    start_date: str | None = Field(default=None, alias="startDate")
    end_date: str | None = Field(default=None, alias="endDate")
    travelers: int | None = None
    budget: str | None = None
    pace: str | None = None
    interests: list[str] = Field(default_factory=list)


class ExpertRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    request_id: str = Field(default="", alias="requestId")
    trace_id: str = Field(default="", alias="traceId")
    user_id: str = Field(default="", alias="userId")
    model: str = ""
    thinking: bool = False
    search_enabled: bool = Field(default=False, alias="searchEnabled")
    system_prompt: str = Field(default="", alias="systemPrompt")
    user_message: str = Field(default="", alias="userMessage")
    trip: TripPlan | None = None
    history: list[HistoryMessage] = Field(default_factory=list)
    deadline_seconds: int = Field(default=170, alias="deadlineSeconds")


class DispatchTask(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    expert: str
    task: str = ""
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")


class DispatchPlan(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    tasks: list[DispatchTask] = Field(default_factory=list)
    rejected: bool = False
    reason: str = ""


class ExpertResult(BaseModel):
    expert: str
    task: str
    ok: bool
    status: Literal["ok", "timeout", "error", "cancelled"]
    content: str = ""
    error: str | None = None
    ms: int = 0


@dataclass
class UsageTracker:
    prompt: int = 0
    completion: int = 0
    reasoning: int = 0
    total: int = 0
    estimated: bool = False
    calls: int = 0

    def add(self, prompt: int, completion: int, reasoning: int, total: int,
            *, estimated: bool = False) -> None:
        self.prompt += max(0, prompt)
        self.completion += max(0, completion)
        self.reasoning += max(0, reasoning)
        self.total += max(0, total) if total > 0 else max(0, prompt) + max(0, completion)
        self.calls += 1
        self.estimated = self.estimated or estimated

    def snapshot(self) -> dict[str, int | str]:
        source = "ESTIMATE" if self.estimated or self.calls == 0 else "API"
        return {
            "prompt": self.prompt,
            "completion": self.completion,
            "reasoning": self.reasoning,
            "total": self.total,
            "source": source,
        }
