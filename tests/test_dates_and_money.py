from datetime import date
from decimal import Decimal

from app.utils import (
    calculate_end_date,
    default_renewal_start_date,
    format_date_indian,
    format_inr,
    validate_phone,
)


def test_calculate_end_date_standard():
    assert calculate_end_date(date(2026, 1, 1), 1) == date(2026, 1, 31)
    assert calculate_end_date(date(2026, 1, 15), 3) == date(2026, 4, 14)
    assert calculate_end_date(date(2026, 1, 1), 12) == date(2026, 12, 31)


def test_calculate_end_date_month_end_and_leap_year():
    assert calculate_end_date(date(2026, 1, 31), 1) == date(2026, 2, 27)
    assert calculate_end_date(date(2024, 1, 31), 1) == date(2024, 2, 28)


def test_renewal_start_date():
    today = date(2026, 12, 26)
    # Active membership ending in future -> day after end date
    assert default_renewal_start_date(date(2026, 12, 31), today=today) == date(2027, 1, 1)
    # Ending today -> tomorrow
    assert default_renewal_start_date(date(2026, 12, 26), today=today) == date(2026, 12, 27)
    # Already expired -> today
    assert default_renewal_start_date(date(2026, 12, 20), today=today) == today
    # No previous membership -> today
    assert default_renewal_start_date(None, today=today) == today


def test_format_inr_indian_grouping():
    assert format_inr(Decimal("0")) == "₹0"
    assert format_inr(Decimal("999")) == "₹999"
    assert format_inr(Decimal("1000")) == "₹1,000"
    assert format_inr(Decimal("12345")) == "₹12,345"
    assert format_inr(Decimal("123456")) == "₹1,23,456"
    assert format_inr(Decimal("1234567.50")) == "₹12,34,567.50"


def test_format_date_indian():
    assert format_date_indian(date(2026, 12, 26)) == "26 Dec 2026"
    assert format_date_indian(date(2026, 1, 5)) == "5 Jan 2026"


def test_validate_phone():
    assert validate_phone("9876543210") == "9876543210"
    assert validate_phone("+91 98765 43210") == "9876543210"
    assert validate_phone("09876543210") == "9876543210"
    assert validate_phone("12345") is None
