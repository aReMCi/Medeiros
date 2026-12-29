import pytest

from app.subscriptions import subscription_period


@pytest.mark.parametrize("start,months,expiration", [
    ("2026-01-31", "1", "2026-02-28"),
    ("2028-01-31", "1", "2028-02-29"),
    ("2028-01-31", "2", "2028-03-31"),
    ("2028-02-29", "12", "2029-02-28"),
    ("2026-11-15", "3", "2027-02-15"),
    ("2026-12-31", "4", "2027-04-30"),
])
def test_calendar_months(start, months, expiration):
    assert subscription_period(start, months)[2].date().isoformat() == expiration
