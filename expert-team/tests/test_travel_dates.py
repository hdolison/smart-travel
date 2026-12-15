from app.contracts import TripPlan
from app.domain.travel_dates import (
    apply_single_trip_days,
    extract_trip_days,
    parse_trip_dates,
    prefers_single_trip,
    requires_round_trip,
    validate_trip_dates,
)


def trip(start: str, end: str, departure: str = "广州", city: str = "长沙") -> TripPlan:
    return TripPlan(departureCity=departure, city=city, startDate=start, endDate=end)


def test_round_trip_two_day_trip_is_rejected():
    reason = validate_trip_dates(trip("2026-12-20", "2026-12-21"), "帮我规划长沙两天游")
    assert reason is not None
    assert "往返交通至少需要占用 2 天" in reason
    assert "仅 2 天" in reason


def test_round_trip_three_day_trip_is_allowed():
    assert validate_trip_dates(trip("2026-12-20", "2026-12-22"), "帮我规划长沙三天游") is None


def test_single_trip_confirmation_skips_round_trip_days_rule():
    message = "好的，确认改为单程"
    assert prefers_single_trip(message) is True
    assert requires_round_trip(trip("2026-12-20", "2026-12-21"), message) is False
    assert validate_trip_dates(trip("2026-12-20", "2026-12-21"), message) is None


def test_invalid_and_reversed_dates_are_still_rejected_for_single_trip():
    assert "格式不正确" in (validate_trip_dates(trip("2026/12/20", "2026-12-21")) or "")
    assert "结束日期不能早于开始日期" in (
        validate_trip_dates(trip("2026-12-22", "2026-12-20"), "单程") or ""
    )
    assert validate_trip_dates(trip("2026-12-20", "2026-12-21", city="广州"), "两天游") is None


def test_parse_trip_dates_returns_none_without_both_dates():
    partial = TripPlan(city="长沙", startDate="2026-12-20")
    assert parse_trip_dates(partial) is None
    assert validate_trip_dates(partial, "往返") is None


def test_extract_trip_days_parses_arabic_and_chinese_day_counts():
    assert extract_trip_days("玩3天") == 3
    assert extract_trip_days("三天两晚") == 3
    assert extract_trip_days("四日游") == 4
    assert extract_trip_days("两天") == 2
    assert extract_trip_days("玩十二天") == 12
    assert extract_trip_days("一周") == 7
    assert extract_trip_days("2026-12-20 到 2026-12-22") is None
    assert extract_trip_days("12月20日到12月22日") is None
    assert extract_trip_days("天气怎么样") is None


def test_apply_single_trip_days_extends_end_date_from_start():
    base = trip("2026-12-20", "2026-12-21")
    updated = apply_single_trip_days(base, 3)
    assert updated is not None and updated.end_date == "2026-12-22"
    assert apply_single_trip_days(base, 1).end_date == "2026-12-20"
    assert apply_single_trip_days(base, None) == base
