"""The macOS side of ``time``."""
from pcc.extern import c_int, c_rawptr, extern
from pcc.unsafe import load_i32, stack_alloc

from _time_search import _mktime, _read_zone

CLOCK_REALTIME = 0
CLOCK_MONOTONIC_RAW = 4
CLOCK_MONOTONIC_RAW_APPROX = 5
CLOCK_MONOTONIC = 6
CLOCK_UPTIME_RAW = 8
CLOCK_UPTIME_RAW_APPROX = 9
CLOCK_PROCESS_CPUTIME_ID = 12
CLOCK_THREAD_CPUTIME_ID = 16

_c_timebase = extern("mach_timebase_info", (c_rawptr,), c_int)


def _monotonic_clock():
    """What time.monotonic() reads, and its resolution."""
    ratio = stack_alloc(8)
    _c_timebase(ratio)
    return "mach_absolute_time()", load_i32(ratio, 0) / load_i32(ratio, 4) / 1e9
