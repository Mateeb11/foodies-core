from datetime import UTC, datetime, timedelta

from foodies_core.status import kitchen_status, seconds_since

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


def at(seconds: float) -> str:
    return kitchen_status("confirmed", NOW - timedelta(seconds=seconds), NOW)


def test_draft_and_cancelled_are_not_time_based():
    assert kitchen_status("draft", None, NOW) == "draft"
    assert kitchen_status("cancelled", None, NOW) == "cancelled"


def test_confirmed_then_preparing_then_served():
    assert at(0) == "confirmed"
    assert at(9.9) == "confirmed"
    assert at(10) == "preparing"
    assert at(29.9) == "preparing"
    assert at(30) == "served"  # same 30 s rule as internal.order_is_served
    assert at(86400 * 30) == "served"


def test_seconds_since():
    assert seconds_since(None, NOW) is None
    assert seconds_since(NOW - timedelta(seconds=12.7), NOW) == 12
