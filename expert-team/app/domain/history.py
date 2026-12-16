from ..contracts import HistoryMessage


def complete_turns(history: list[HistoryMessage] | None) -> list[tuple[HistoryMessage, HistoryMessage]]:
    turns: list[tuple[HistoryMessage, HistoryMessage]] = []
    pending: HistoryMessage | None = None
    for item in history or []:
        if not (item.content or "").strip():
            continue
        if item.role == "user":
            pending = item
        elif item.role == "assistant" and pending is not None:
            turns.append((pending, item))
            pending = None
    return turns


def recent_complete_history(history: list[HistoryMessage] | None,
                            max_messages: int = 20) -> list[HistoryMessage]:
    if max_messages < 2:
        return []
    turns = complete_turns(history)[-(max_messages // 2):]
    recent: list[HistoryMessage] = []
    for user, assistant in turns:
        recent.extend((user, assistant))
    return recent


def clip_text(text: str, limit: int) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    if limit < 5:
        return compact[:limit]
    head = (limit - 1) // 2
    tail = limit - 1 - head
    return compact[:head] + "…" + compact[-tail:]
