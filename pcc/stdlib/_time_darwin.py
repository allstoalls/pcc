"""The macOS side of ``time``."""
from pcc.extern import c_int, c_int64, c_rawptr, c_void, extern
from pcc.unsafe import load_i32, stack_alloc, store_i32

CLOCK_REALTIME = 0
CLOCK_MONOTONIC_RAW = 4
CLOCK_MONOTONIC_RAW_APPROX = 5
CLOCK_MONOTONIC = 6
CLOCK_UPTIME_RAW = 8
CLOCK_UPTIME_RAW_APPROX = 9
CLOCK_PROCESS_CPUTIME_ID = 12
CLOCK_THREAD_CPUTIME_ID = 16

_c_mktime = extern("mktime", (c_rawptr,), c_int64)
_c_tzset = extern("tzset", (), c_void)
_c_timebase = extern("mach_timebase_info", (c_rawptr,), c_int)


def _mktime(record):
    """C mktime of a struct tm, whose weekday it replaces when it succeeds."""
    store_i32(record, 24, -1)
    value = _c_mktime(record)
    if value == -1 and load_i32(record, 24) == -1:
        raise OverflowError("mktime argument out of range")
    return value


def _read_zone():
    _c_tzset()


def _monotonic_clock():
    """What time.monotonic() reads, and its resolution."""
    ratio = stack_alloc(8)
    _c_timebase(ratio)
    return "mach_absolute_time()", load_i32(ratio, 0) / load_i32(ratio, 4) * 1e-9
