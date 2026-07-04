from datetime import datetime
from zoneinfo import ZoneInfo

from cru_monitor.schedule import BusinessHours, ScheduleConfig

TZ = ZoneInfo("Europe/Warsaw")


def dt(y, m, d, h=0, minute=0):
    return datetime(y, m, d, h, minute, tzinfo=TZ)


def make(**kwargs):
    return BusinessHours(ScheduleConfig(**kwargs))


# 2026-07-06 is a Monday; 2026-07-11 a Saturday; 2026-07-12 a Sunday.


def test_open_during_business_hours_on_weekday():
    b = make()
    assert b.is_open(dt(2026, 7, 6, 9, 0)) is True
    assert b.is_open(dt(2026, 7, 6, 17, 59)) is True


def test_closed_before_and_after_hours():
    b = make()
    assert b.is_open(dt(2026, 7, 6, 7, 59)) is False
    # end_hour is exclusive: 18:00 is closed.
    assert b.is_open(dt(2026, 7, 6, 18, 0)) is False


def test_closed_on_weekend():
    b = make()
    assert b.is_open(dt(2026, 7, 11, 10, 0)) is False  # Saturday
    assert b.is_open(dt(2026, 7, 12, 10, 0)) is False  # Sunday


def test_closed_on_polish_holiday():
    b = make()
    # 2026-04-06 is Easter Monday (a movable public holiday), a Monday.
    assert b.is_open(dt(2026, 4, 6, 10, 0)) is False


def test_skip_holidays_disabled_allows_holiday():
    b = make(skip_holidays=False)
    assert b.is_open(dt(2026, 4, 6, 10, 0)) is True


def test_disabled_always_open():
    b = make(enabled=False)
    assert b.is_open(dt(2026, 7, 12, 3, 0)) is True  # Sunday, 3am
    assert b.seconds_until_open(dt(2026, 7, 12, 3, 0)) == 0.0


def test_next_open_before_hours_same_day():
    b = make()
    now = dt(2026, 7, 6, 6, 0)  # Monday pre-dawn
    assert b.next_open(now) == dt(2026, 7, 6, 8, 0)


def test_next_open_after_hours_rolls_to_next_day():
    b = make()
    now = dt(2026, 7, 6, 20, 0)  # Monday evening
    assert b.next_open(now) == dt(2026, 7, 7, 8, 0)  # Tuesday morning


def test_next_open_skips_weekend():
    b = make()
    now = dt(2026, 7, 10, 20, 0)  # Friday evening
    assert b.next_open(now) == dt(2026, 7, 13, 8, 0)  # Monday morning


def test_next_open_returns_now_when_open():
    b = make()
    now = dt(2026, 7, 6, 10, 30)
    assert b.next_open(now) == now


def test_seconds_until_open_is_positive_when_closed():
    b = make()
    now = dt(2026, 7, 6, 6, 0)
    assert b.seconds_until_open(now) == 2 * 3600
