"""The Windows side of ``time``."""
from pcc.unsafe import load_i32

from _time_search import seconds

_CLOCKS = {
    "time": ("GetSystemTimePreciseAsFileTime()", False, True, 1e-07),
    "monotonic": ("QueryPerformanceCounter()", True, False, 1e-07),
    "perf_counter": ("QueryPerformanceCounter()", True, False, 1e-07),
    "process_time": ("GetProcessTimes()", True, False, 1e-07),
    "thread_time": ("GetThreadTimes()", True, False, 1e-07),
}


def _mktime(record):
    """The seconds since the epoch of a struct tm in local time."""
    return seconds(load_i32(record, 20) + 1900, load_i32(record, 16), load_i32(record, 12), load_i32(record, 8),
                   load_i32(record, 4), load_i32(record, 0), load_i32(record, 32))


def _clock_facts(name):
    """The implementation, monotonic, adjustable and resolution of a clock."""
    return _CLOCKS.get(name)
