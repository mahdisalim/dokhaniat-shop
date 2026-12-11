from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.worker import maintenance_window_open


TEHRAN = ZoneInfo("Asia/Tehran")


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [(0, 0, False), (7, 59, False), (8, 0, True), (23, 59, True)],
)
def test_wallet_maintenance_respects_tehran_quiet_hours(hour, minute, expected):
    moment = datetime(2026, 12, 11, hour, minute, tzinfo=TEHRAN)
    assert maintenance_window_open(moment) is expected


def test_wallet_maintenance_rejects_timezone_naive_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        maintenance_window_open(datetime(2026, 12, 11, 8, 0))
