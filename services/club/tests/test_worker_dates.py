from datetime import datetime, timezone

from app.worker import _jalali_date


def test_expiry_date_is_formatted_in_jalali_calendar():
    assert _jalali_date(datetime(2024, 3, 20, 6, 30, tzinfo=timezone.utc)) == "1403/01/01"


def test_naive_expiry_timestamp_is_treated_as_utc_before_jalali_conversion():
    assert _jalali_date(datetime(2024, 3, 19, 21)) == "1403/01/01"
