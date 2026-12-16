import re

from .history import complete_turns
from .prompts import PRICE_SECTION

CITY_TRANSPORT_OFFER_MARKER = "需要规划市内交通"
CITY_TRANSPORT_OFFER_PREFIX = "是否需要继续为您规划市内交通"
CITY_TRANSPORT_OFFER = (
    "\n\n---\n" + CITY_TRANSPORT_OFFER_PREFIX + "（景点之间的交通方式、路线与耗时）？"
    "如需规划，请回复“需要规划市内交通”。"
)

_NEGATIVE_PHRASES = (
    "不需要", "不用", "无需", "暂不", "先不", "不要", "不规划", "别规划", "取消",
    "不了",
)
_POSITIVE_PHRASES = (
    "规划市内交通", "市内交通规划", "需要市内交通", "要市内交通", "需要规划市内",
    "市内景点间交通", "景点间交通", "景点之间的交通", "景点之间交通",
    "市内路线", "市内景点之间", "市内怎么走", "市内交通",
)
_AFFIRMATIVE = {
    "需要", "要", "需要啊", "需要的", "要的", "需要的谢谢", "需要谢谢",
    "好的需要", "好需要", "可以需要", "确认需要", "是的需要",
    "好的", "好", "可以", "行", "是的", "是", "确认", "嗯", "恩",
    "ok", "okay", "yes",
}
_AFFIRMATIVE_STARTS = (
    "需要", "要", "好的", "好", "可以", "行", "是的", "确认", "嗯", "恩", "ok", "yes",
)
_AFFIRMATIVE_BLOCKERS = (
    "改为", "改成", "换成", "换目的地", "单程", "往返", "预算", "天数",
    "酒店", "门票", "车票", "天气", "为什么", "怎么", "多久", "多少", "什么", "哪里", "吗",
)
_PUNCTUATION = re.compile(r"[\s，。,.!！?？、；;：:~～…\-—\"'“”‘’()（）]+")


def _compact(text: str) -> str:
    return _PUNCTUATION.sub("", (text or "").lower())


def last_assistant_content(history: list | None) -> str:
    turns = complete_turns(history)
    if turns:
        return turns[-1][1].content or ""
    for item in reversed(history or []):
        if getattr(item, "role", "") == "assistant":
            return getattr(item, "content", "") or ""
    return ""


def extract_itinerary_plan(content: str | None, max_chars: int = 4000) -> str:
    raw = (content or "").strip()
    if not raw:
        return ""
    cut = len(raw)
    for marker in (CITY_TRANSPORT_OFFER_PREFIX, PRICE_SECTION):
        index = raw.find(marker)
        if index != -1:
            line_start = raw.rfind("\n", 0, index) + 1
            cut = min(cut, line_start)
    raw = raw[:cut].strip()
    if len(raw) > max_chars:
        raw = raw[:max_chars].rstrip() + "…"
    return raw


def is_city_transport_request(message: str = "", history: list | None = None) -> bool:
    text = message or ""
    if not text.strip():
        return False
    if any(phrase in text for phrase in _NEGATIVE_PHRASES):
        return False
    if any(phrase in text for phrase in _POSITIVE_PHRASES):
        return True
    compact = _compact(text)
    previous = last_assistant_content(history)
    if CITY_TRANSPORT_OFFER_MARKER not in previous:
        return False
    if compact in _AFFIRMATIVE:
        return True
    if any(compact.startswith(prefix) for prefix in _AFFIRMATIVE_STARTS):
        return not any(blocker in compact for blocker in _AFFIRMATIVE_BLOCKERS)
    return False
