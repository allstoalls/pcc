"""The Linux side of ``time``."""
from _time_search import _mktime, _read_zone

CLOCK_REALTIME = 0
CLOCK_MONOTONIC = 1
CLOCK_PROCESS_CPUTIME_ID = 2
CLOCK_THREAD_CPUTIME_ID = 3
CLOCK_MONOTONIC_RAW = 4
CLOCK_BOOTTIME = 7
CLOCK_TAI = 11


def _monotonic_clock():
    """What time.monotonic() reads, and its resolution."""
    from _time_posix import clock_getres
    return "clock_gettime(CLOCK_MONOTONIC)", clock_getres(CLOCK_MONOTONIC)
