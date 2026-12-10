"""Dependency-free Jalali conversion and subscription cycle arithmetic."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")


def _div(a: int, b: int) -> int:
    return a // b


def to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    gdm = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + _div(gy2 + 3, 4) - _div(gy2 + 99, 100) + _div(gy2 + 399, 400) + gd + gdm[gm - 1]
    jy = -1595 + 33 * _div(days, 12053)
    days %= 12053
    jy += 4 * _div(days, 1461)
    days %= 1461
    if days > 365:
        jy += _div(days - 1, 365)
        days = (days - 1) % 365
    jm = 1 + _div(days, 31) if days < 186 else 7 + _div(days - 186, 30)
    jd = 1 + (days % 31 if days < 186 else (days - 186) % 30)
    return jy, jm, jd


def to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    jy += 1595
    days = -355668 + 365 * jy + _div(jy, 33) * 8 + _div((jy % 33) + 3, 4) + jd
    days += (jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186
    gy = 400 * _div(days, 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * _div(days, 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * _div(days, 1461)
    days %= 1461
    if days > 365:
        gy += _div(days - 1, 365)
        days = (days - 1) % 365
    gd = days + 1
    leap = gy % 4 == 0 and (gy % 100 != 0 or gy % 400 == 0)
    month_days = (0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 1
    while gm <= 12 and gd > month_days[gm]:
        gd -= month_days[gm]
        gm += 1
    return gy, gm, gd


def jalali_month_days(jy: int, jm: int) -> int:
    if 1 <= jm <= 6:
        return 31
    if 7 <= jm <= 11:
        return 30
    if jm != 12:
        raise ValueError("invalid Jalali month")
    next_jy = jy + 1
    next_year_start = datetime(*to_gregorian(next_jy, 1, 1), tzinfo=TEHRAN)
    year_start = datetime(*to_gregorian(jy, 1, 1), tzinfo=TEHRAN)
    return (next_year_start - year_start).days - 336


def add_jalali_months(start: datetime, months: int, anchor_day: int | None = None) -> datetime:
    if months not in (1, 3, 12):
        raise ValueError("duration must be 1, 3, or 12 months")
    local = start.astimezone(TEHRAN)
    jy, jm, jd = to_jalali(local.year, local.month, local.day)
    anchor = anchor_day or jd
    index = jy * 12 + (jm - 1) + months
    target_year, target_month_zero = divmod(index, 12)
    target_month = target_month_zero + 1
    target_day = min(anchor, jalali_month_days(target_year, target_month))
    gy, gm, gd = to_gregorian(target_year, target_month, target_day)
    return datetime(gy, gm, gd, local.hour, local.minute, local.second, local.microsecond, tzinfo=TEHRAN)
