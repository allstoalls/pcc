"""The part of ``time`` that Windows does not have: clocks by number and tzset."""
import sys as _sys

from pcc.extern import c_int64 as _c_int64, extern as _extern
from pcc.unsafe import load_i64 as _load_i64, stack_alloc as _stack_alloc, store_i64 as _store_i64

# CPython has these functions in C, in the module time.
__name__ = "time"
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _time_darwin import *
    from _time_darwin import _mktime, _monotonic_clock, _read_zone
else:
    from _time_linux import *
    from _time_linux import _mktime, _monotonic_clock, _read_zone

_call = _extern(
    "pcc_posix_call",
    (_c_int64, _c_int64, _c_int64, _c_int64, _c_int64, _c_int64, _c_int64), _c_int64)
_SETTIME = 227
_GETTIME = 228
_GETRES = 229


def _int(value):
    """A C int argument."""
    if not isinstance(value, int) and not hasattr(type(value), "__index__"):
        raise TypeError("'" + type(value).__name__ + "' object cannot be interpreted as an integer")
    number = value.__index__()
    if number > 2147483647:
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        raise OverflowError("signed integer is less than minimum")
    return number


def _clock_id(value):
    try:
        return _int(value)
    except Exception:
        raise TypeError("clk_id should be integer, not " + type(value).__name__) from None


def _clock(number, clock, record):
    result = _call(number, clock, record, 0, 0, 0, 0)
    if result < 0:
        from _posixcall import fail
        fail(result)


def clock_gettime(clk_id, /):
    """Return the time of the specified clock clk_id as a float."""
    record = _stack_alloc(16)
    _clock(_GETTIME, _clock_id(clk_id), record)
    return _load_i64(record, 0) + _load_i64(record, 8) * 1e-9


def clock_gettime_ns(clk_id, /):
    """Return the time of the specified clock clk_id as nanoseconds (int)."""
    record = _stack_alloc(16)
    _clock(_GETTIME, _clock_id(clk_id), record)
    return _load_i64(record, 0) * 1000000000 + _load_i64(record, 8)


def clock_getres(clk_id, /):
    """clock_getres(clk_id) -> floating-point number

    Return the resolution (precision) of the specified clock clk_id."""
    record = _stack_alloc(16)
    if isinstance(clk_id, int) and not -9223372036854775808 <= clk_id <= 9223372036854775807:
        raise OverflowError("Python int too large to convert to C long")
    _clock(_GETRES, _int(clk_id), record)
    return _load_i64(record, 0) + _load_i64(record, 8) * 1e-9


def clock_settime(clk_id, time, /):
    """clock_settime(clk_id, time)

    Set the time of the specified clock clk_id."""
    clock = _int(clk_id)
    if isinstance(time, float):
        if time != time:
            raise ValueError("Invalid value NaN (not a number)")
        if not -9223372036.854775 <= time <= 9223372036.854775:
            raise OverflowError("timestamp out of range for C PyTime_t")
        whole = time * 1e9
        nanoseconds = int(whole)
        if nanoseconds > whole:
            nanoseconds -= 1
    else:
        if not isinstance(time, int) and not hasattr(type(time), "__index__"):
            raise TypeError("must be real number, not " + type(time).__name__)
        nanoseconds = time.__index__() * 1000000000
        if not -9223372036854775808 <= nanoseconds <= 9223372036854775807:
            raise OverflowError("timestamp out of range for C PyTime_t")
    _set_clock(clock, nanoseconds)


def clock_settime_ns(clk_id, time, /):
    """clock_settime_ns(clk_id, time)

    Set the time of the specified clock clk_id with nanoseconds."""
    clock = _int(clk_id)
    if not isinstance(time, int) and not hasattr(type(time), "__index__"):
        raise TypeError("'" + type(time).__name__ + "' object cannot be interpreted as an integer")
    nanoseconds = time.__index__()
    if not -9223372036854775808 <= nanoseconds <= 9223372036854775807:
        raise OverflowError("Python int too large to convert to C int64_t")
    _set_clock(clock, nanoseconds)


def _set_clock(clock, nanoseconds):
    record = _stack_alloc(16)
    _store_i64(record, 0, nanoseconds // 1000000000)
    _store_i64(record, 8, nanoseconds % 1000000000)
    _clock(_SETTIME, clock, record)


def _clock_facts(name):
    """The implementation, monotonic, adjustable and resolution of a clock."""
    if name == "time":
        return "clock_gettime(CLOCK_REALTIME)", False, True, clock_getres(CLOCK_REALTIME)
    if name == "monotonic" or name == "perf_counter":
        implementation, resolution = _monotonic_clock()
        return implementation, True, False, resolution
    if name == "process_time":
        return ("clock_gettime(CLOCK_PROCESS_CPUTIME_ID)", True, False,
                clock_getres(CLOCK_PROCESS_CPUTIME_ID))
    if name == "thread_time":
        return "clock_gettime(CLOCK_THREAD_CPUTIME_ID)", True, False, clock_getres(CLOCK_THREAD_CPUTIME_ID)
    return None
