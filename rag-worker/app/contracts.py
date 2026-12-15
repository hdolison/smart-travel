from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class TaskMessage(BaseModel):
    v: int = 1
    eventId: str
    documentId: int
    kbId: int
    userId: str
    objectKey: str | None = None
    fileName: str = ""
    mimeType: str = ""
    fileExt: str = ""
    fileSize: int = 0
    attempt: int = 0
    traceId: str | None = None
    requestedAt: str | None = None


class RecallRequest(BaseModel):
    userId: str
    kbId: int
    query: str = Field(min_length=1, max_length=4000)
    topK: int = 8


class RecallHit(BaseModel):
    chunkId: int
    documentId: int
    chunkType: str
    titlePath: str | None = None
    pageNo: int | None = None
    content: str
    imageKeys: list[str] = Field(default_factory=list)
    bm25Rank: int | None = None
    vectorRank: int | None = None
    fusionScore: float
    rerankScore: float | None = None


class RecallResponse(BaseModel):
    hits: list[RecallHit]
    degraded: bool = False


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def event_payload(
    task: TaskMessage,
    *,
    event_type: str,
    stage: str,
    status: str,
    message: str | None = None,
    error_code: str | None = None,
    attempt: int | None = None,
    duration_ms: int | None = None,
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "v": 1,
        "eventId": f"{task.documentId}:{stage}:{task.attempt if attempt is None else attempt}",
        "documentId": task.documentId,
        "kbId": task.kbId,
        "userId": task.userId,
        "type": event_type,
        "stage": stage,
        "status": status,
        "attempt": task.attempt if attempt is None else attempt,
        "traceId": task.traceId,
        "occurredAt": utc_now(),
    }
    if message:
        payload["message"] = message[:500]
    if error_code:
        payload["errorCode"] = error_code
    if duration_ms is not None:
        payload["durationMs"] = duration_ms
    payload.update(extra)
    return payload
