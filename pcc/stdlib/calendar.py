"""Finite port of CPython's ``calendar``: the date arithmetic, not the printing.

CPython's module decorates ``Month`` and ``Day`` with ``enum.global_enum``,
which copies the members into the module namespace while the module runs, and
its functions then read ``JANUARY`` or ``MONDAY`` as globals no statement
assigns.  pcc lowers ``IntEnum`` classes at compile time (members are the
class's integer attributes; no metaclass runs), so there is no member mapping
to copy.  This module assigns those globals explicitly instead.

Owned: the ``Month``/``Day`` constants, ``isleap``, ``leapdays``, ``weekday``,
``monthrange`` and ``timegm`` (protobuf's ``Timestamp.FromDatetime`` reads
it), with CPython's errors.  The arithmetic is proleptic Gregorian and needs
no ``datetime``.  The calendar classes, the text and HTML formatters and the
locale-dependent day and month names are not claimed.
"""
from __future__ import annotations

from enum import IntEnum

__all__ = ["IllegalMonthError", "IllegalWeekdayError", "isleap", "leapdays",
           "weekday", "monthrange", "timegm", "mdays", "error",
           "Day", "Month", "JANUARY", "FEBRUARY", "MARCH",
           "APRIL", "MAY", "JUNE", "JULY",
           "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
           "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY",
           "SATURDAY", "SUNDAY"]

error = ValueError


class IllegalMonthError(ValueError, IndexError):
    def __init__(self, month):
        self.month = month

    def __str__(self):
        return "bad month number %r; must be 1-12" % self.month


class IllegalWeekdayError(ValueError):
    def __init__(self, weekday):
        self.weekday = weekday

    def __str__(self):
        return "bad weekday number %r; must be 0 (Monday) to 6 (Sunday)" % self.weekday


class Month(IntEnum):
    JANUARY = 1
    FEBRUARY = 2
    MARCH = 3
    APRIL = 4
    MAY = 5
    JUNE = 6
    JULY = 7
    AUGUST = 8
    SEPTEMBER = 9
    OCTOBER = 10
    NOVEMBER = 11
    DECEMBER = 12


class Day(IntEnum):
    MONDAY = 0
    TUESDAY = 1
    WEDNESDAY = 2
    THURSDAY = 3
    FRIDAY = 4
    SATURDAY = 5
    SUNDAY = 6


JANUARY = Month.JANUARY
FEBRUARY = Month.FEBRUARY
MARCH = Month.MARCH
APRIL = Month.APRIL
MAY = Month.MAY
JUNE = Month.JUNE
JULY = Month.JULY
AUGUST = Month.AUGUST
SEPTEMBER = Month.SEPTEMBER
OCTOBER = Month.OCTOBER
NOVEMBER = Month.NOVEMBER
DECEMBER = Month.DECEMBER

MONDAY = Day.MONDAY
TUESDAY = Day.TUESDAY
WEDNESDAY = Day.WEDNESDAY
THURSDAY = Day.THURSDAY
FRIDAY = Day.FRIDAY
SATURDAY = Day.SATURDAY
SUNDAY = Day.SUNDAY

# Number of days per month (except for February in leap years)
mdays = [0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

# Days before the first of each month in a common year.
_DAYS_BEFORE_MONTH = [0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]

EPOCH = 1970


def isleap(year):
    """Return True for leap years, False for non-leap years."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def leapdays(y1, y2):
    """Return number of leap years in range [y1, y2).
       Assume y1 <= y2."""
    y1 -= 1
    y2 -= 1
    return (y2//4 - y1//4) - (y2//100 - y1//100) + (y2//400 - y1//400)


def _validate_month(month):
    if not 1 <= month <= 12:
        raise IllegalMonthError(month)


def _ordinal(year, month, day):
    """Proleptic Gregorian ordinal, January 1 of year 1 being day 1."""
    y = year - 1
    days = y*365 + y//4 - y//100 + y//400 + _DAYS_BEFORE_MONTH[month]
    if month > 2 and isleap(year):
        days += 1
    return days + day


def _monthlen(year, month):
    return mdays[month] + (month == FEBRUARY and isleap(year))


def _check_date(year, month, day):
    """``datetime.date``'s field checks, with its messages."""
    if not 1 <= year <= 9999:
        raise ValueError("year must be in 1..9999, not %d" % year)
    if not 1 <= month <= 12:
        raise ValueError("month must be in 1..12, not %d" % month)
    dim = _monthlen(year, month)
    if not 1 <= day <= dim:
        raise ValueError("day %d must be in range 1..%d for month %d in year %d"
                         % (day, dim, month, year))


def weekday(year, month, day):
    """Return weekday (0-6 ~ Mon-Sun) for year, month (1-12), day (1-31)."""
    if not 1 <= year <= 9999:
        year = 2000 + year % 400
    _check_date(year, month, day)
    # Day 1 (0001-01-01) was a Monday.
    return (_ordinal(year, month, day) + 6) % 7


def monthrange(year, month):
    """Return weekday of first day of month (0-6 ~ Mon-Sun)
       and number of days (28-31) for year, month."""
    _validate_month(month)
    return weekday(year, month, 1), _monthlen(year, month)


_EPOCH_ORD = _ordinal(EPOCH, 1, 1)


def timegm(tuple):
    """Unrelated but handy function to calculate Unix timestamp from GMT."""
    year, month, day, hour, minute, second = tuple[:6]
    _check_date(year, month, 1)
    days = _ordinal(year, month, 1) - _EPOCH_ORD + day - 1
    hours = days*24 + hour
    minutes = hours*60 + minute
    seconds = minutes*60 + second
    return seconds
