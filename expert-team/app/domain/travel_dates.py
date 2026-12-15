import re
from datetime import date, timedelta

from ..contracts import TripPlan

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROUND_TRIP_WORDS = ("往返", "返程", "回程")
SINGLE_TRIP_WORDS = (
    "单程",
    "只去不回",
    "只查去程",
    "不查返程",
    "不用返程",
    "不需要返程",
    "不要返程",
    "取消返程",
)
SINGLE_TRIP_CANCEL_WORDS = ("往返", "双程", "要返程", "需要返程", "恢复往返")
MIN_ROUND_TRIP_DAYS = 3
MAX_TRIP_DAYS = 30
_DIGITS = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_NUM = r"(\d{1,2}|[一二两三四五六七八九十]{1,3})"
_DAYS_PATTERN = re.compile(rf"(?:玩|游玩|待|呆|住|安排|计划)?\s*{_NUM}\s*(?:天|日游)")
_WEEK_PATTERN = re.compile(r"([一两二\d])\s*周")


def prefers_single_trip(message: str = "") -> bool:
    text = message or ""
    return any(word in text for word in SINGLE_TRIP_WORDS)


def single_trip_context(message: str = "", history: list | None = None) -> bool:
    text = message or ""
    if prefers_single_trip(text):
        return True
    if any(word in text for word in SINGLE_TRIP_CANCEL_WORDS):
        return False
    for item in reversed((history or [])[-4:]):
        if getattr(item, "role", "") != "assistant":
            continue
        content = getattr(item, "content", "") or ""
        if "单程" in content and "几天" in content:
            return True
    return False


def _parse_number(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    if token == "十":
        return 10
    if "十" in token:
        tens_text, _, ones_text = token.partition("十")
        tens = _DIGITS.get(tens_text, 1) if tens_text else 1
        ones = _DIGITS.get(ones_text, 0) if ones_text else 0
        return tens * 10 + ones
    if len(token) == 1:
        return _DIGITS.get(token)
    return None


def extract_trip_days(message: str = "") -> int | None:
    text = message or ""
    for match in _DAYS_PATTERN.finditer(text):
        value = _parse_number(match.group(1))
        if value is not None and 1 <= value <= MAX_TRIP_DAYS:
            return value
    week = _WEEK_PATTERN.search(text)
    if week:
        value = _parse_number(week.group(1))
        if value is not None and 1 <= value <= 4:
            return value * 7
    return None


def apply_single_trip_days(trip: TripPlan | None, days: int | None) -> TripPlan | None:
    if trip is None or days is None or days < 1:
        return trip
    raw_start = (trip.start_date or "").strip()
    if not raw_start:
        return trip
    try:
        start = date.fromisoformat(raw_start)
    except ValueError:
        return trip
    end = start + timedelta(days=days - 1)
    if trip.end_date == end.isoformat():
        return trip
    return trip.model_copy(update={"end_date": end.isoformat()})


def requires_round_trip(trip: TripPlan | None, message: str = "",
                        single_trip: bool | None = None) -> bool:
    if single_trip is None:
        single_trip = prefers_single_trip(message)
    if single_trip:
        return False
    if trip is not None:
        departure = (trip.departure_city or "").strip()
        city = (trip.city or "").strip()
        if departure and city and departure != city:
            return True
    text = message or ""
    return any(word in text for word in ROUND_TRIP_WORDS)


def parse_trip_dates(trip: TripPlan | None) -> tuple[date, date] | None:
    if trip is None:
        return None
    raw_start = (trip.start_date or "").strip()
    raw_end = (trip.end_date or "").strip()
    if not raw_start or not raw_end:
        return None
    if not _ISO_DATE.match(raw_start) or not _ISO_DATE.match(raw_end):
        raise ValueError("出行日期格式不正确，请使用 YYYY-MM-DD（例如 2026-12-20）。")
    try:
        start = date.fromisoformat(raw_start)
        end = date.fromisoformat(raw_end)
    except ValueError as exc:
        raise ValueError("出行日期无效，请检查开始日期与结束日期。") from exc
    if end < start:
        raise ValueError("出行结束日期不能早于开始日期，请检查行程时间。")
    return start, end


def validate_trip_dates(trip: TripPlan | None, message: str = "",
                        single_trip: bool | None = None) -> str | None:
    try:
        parsed = parse_trip_dates(trip)
    except ValueError as exc:
        return str(exc)
    if parsed is None:
        return None
    start, end = parsed
    days = (end - start).days + 1
    if requires_round_trip(trip, message, single_trip) and days < MIN_ROUND_TRIP_DAYS:
        return (
            f"往返交通至少需要占用 2 天，而本次行程仅 {days} 天，无法安排游玩。"
            "请延长行程天数，或改为单程出行。"
        )
    return None
