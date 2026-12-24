"""The Linux side of ``time``."""
from pcc.unsafe import load_i32

from _time_search import seconds

CLOCK_REALTIME = 0
CLOCK_MONOTONIC = 1
CLOCK_PROCESS_CPUTIME_ID = 2
CLOCK_THREAD_CPUTIME_ID = 3
CLOCK_MONOTONIC_RAW = 4
CLOCK_BOOTTIME = 7
CLOCK_TAI = 11


def _mktime(record):
    """The seconds since the epoch of a struct tm in local time."""
    return seconds(load_i32(record, 20) + 1900, load_i32(record, 16), load_i32(record, 12), load_i32(record, 8),
                   load_i32(record, 4), load_i32(record, 0), load_i32(record, 32))


def _read_zone():
    """localtime_r reads TZ at each call."""


def _monotonic_clock():
    """What time.monotonic() reads, and its resolution."""
    from _time_posix import clock_getres
    return "clock_gettime(CLOCK_MONOTONIC)", clock_getres(CLOCK_MONOTONIC)
