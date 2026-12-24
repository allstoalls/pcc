"""This module provides various functions to manipulate time values.

There are two standard representations of time.  One is the number
of seconds since the Epoch, in UTC (a.k.a. GMT).  It may be an integer
or a floating-point number (to represent fractions of seconds).
The epoch is the point where the time starts, the return value of time.gmtime(0).
It is January 1, 1970, 00:00:00 (UTC) on all platforms.

The other representation is a tuple of 9 integers giving local time.
The tuple items are:
  year (including century, e.g. 1998)
  month (1-12)
  day (1-31)
  hours (0-23)
  minutes (0-59)
  seconds (0-59)
  weekday (0-6, Monday is 0)
  Julian day (day in the year, 1-366)
  DST (Daylight Savings Time) flag (-1, 0 or 1)
If the DST flag is 0, the time is given in the regular time zone;
if it is 1, the time is given in the DST time zone;
if it is -1, mktime() should guess based on the date and time.
"""
# The clocks by number and tzset are in _time_posix, a system's own part in
# _time_darwin, _time_linux or _time_windows.

from __future__ import annotations

import time as _native_time
import sys as _native_sys

from pcc.extern import c_double, c_int, c_int64, c_obj, c_ptr, c_rawptr, c_str, c_void, extern
from pcc.unsafe import (
    clock_gettime as _clock_gettime, free, load_i32, load_i64, load_ptr, malloc, null, ptr_is_null,
    stack_alloc, store_i32, store_i64, store_ptr, strlen,
)
from pcc.stdlib import _structseq

if _native_sys.platform != "win32":
    from _time_posix import *
    from _time_posix import _clock_facts, _mktime, _read_zone
else:
    from _time_windows import _clock_facts, _mktime

_STRUCT_TM_ITEMS = 11

# PCC calls the owned runtime ABI directly: its "time" import resolves to
# this provider. The sys implementation guard also preserves interpreted use.
_time_time: "extern" = extern("py_time_time", (), c_obj)
_time_monotonic: "extern" = extern("py_time_monotonic", (), c_obj)
_time_perf_counter: "extern" = extern("py_time_perf_counter", (), c_obj)
_time_time_ns: "extern" = extern("py_time_time_ns", (), c_obj)
_time_monotonic_ns: "extern" = extern("py_time_monotonic_ns", (), c_obj)
_time_perf_counter_ns: "extern" = extern("py_time_perf_counter_ns", (), c_obj)
_time_strftime: "extern" = extern("py_time_strftime", (c_obj,), c_obj)
_time_sleep: "extern" = extern("py_time_sleep", (c_obj,), c_obj)
_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)


def time() -> float:
    """Seconds since the epoch, as a float."""
    if _native_sys.implementation.name != "pcc":
        return float(_native_time.time())
    return float(_time_time())


def monotonic() -> float:
    if _native_sys.implementation.name != "pcc":
        return float(_native_time.monotonic())
    return float(_time_monotonic())


def perf_counter() -> float:
    if _native_sys.implementation.name != "pcc":
        return float(_native_time.perf_counter())
    return float(_time_perf_counter())


def time_ns() -> int:
    """Integer nanoseconds from the existing owned wall-clock ABI."""
    if _native_sys.implementation.name != "pcc":
        return int(_native_time.time_ns())
    return int(_time_time_ns())


def monotonic_ns() -> int:
    if _native_sys.implementation.name != "pcc":
        return int(_native_time.monotonic_ns())
    return int(_time_monotonic_ns())


def perf_counter_ns() -> int:
    if _native_sys.implementation.name != "pcc":
        return int(_native_time.perf_counter_ns())
    return int(_time_perf_counter_ns())


def process_time_ns() -> int:
    """Nanoseconds of CPU time, user and system, this process has used."""
    if _native_sys.implementation.name != "pcc":
        return int(_native_time.process_time_ns())
    buffer = stack_alloc(16)
    if _clock_gettime(2, buffer) != 0:
        raise RuntimeError("the processor time used is not available or its value cannot be represented")
    return load_i64(buffer, 0) * 1000000000 + load_i64(buffer, 8)


def process_time() -> float:
    """Seconds of CPU time, user and system, this process has used."""
    return process_time_ns() / 1000000000


def thread_time_ns() -> int:
    """Nanoseconds of CPU time the calling thread has used."""
    if _native_sys.implementation.name != "pcc":
        return int(_native_time.thread_time_ns())
    buffer = stack_alloc(16)
    if _clock_gettime(3, buffer) != 0:
        raise RuntimeError("the processor time used is not available or its value cannot be represented")
    return load_i64(buffer, 0) * 1000000000 + load_i64(buffer, 8)


def thread_time() -> float:
    """Seconds of CPU time the calling thread has used."""
    return thread_time_ns() / 1000000000


def strftime(format, /, *time_tuple):
    """Format a time tuple, or the current local time, with C strftime."""
    if len(time_tuple) > 1:
        raise TypeError("strftime() takes at most 2 arguments ("
                        + str(len(time_tuple) + 1) + " given)")
    if _native_sys.implementation.name != "pcc":
        return str(_native_time.strftime(format, *time_tuple))
    if not isinstance(format, str):
        raise TypeError("strftime() argument 1 must be str, not " + type(format).__name__)
    if not time_tuple:
        return str(_time_strftime(format))
    # The tuple argument keeps a struct_time's zone text alive while tm
    # points at it.
    tm = stack_alloc(_TM_SIZE)
    _tm_from_tuple(tm, time_tuple[0])
    if "\0" not in format:
        return _format_tm(format, tm)
    # C strftime stops at a NUL. Format each piece and keep the NULs, as
    # CPython does.
    pieces = []
    for piece in format.split("\0"):
        pieces.append(_format_tm(piece, tm))
    return "\0".join(pieces)


_nanosleep: "extern" = extern(
    "usleep",
    (c_int64,),
    c_int64,
)


def sleep(seconds: float) -> None:
    """Use the same owned delay/error protocol as time.sleep dispatch."""
    if _native_sys.implementation.name != "pcc":
        _native_time.sleep(seconds)
        return
    _time_sleep(seconds)


_index_value = extern("py_obj_index", (c_obj,), c_obj)
_float_value = extern("py_float_to_f64", (c_obj,), c_double)
_localtime_r = extern("localtime_r", (c_rawptr, c_rawptr), c_rawptr)
_breakdown = extern("pcc_time_breakdown", (c_int64, c_int64, c_int64, c_str, c_rawptr), c_int64)
_errno_get = extern("pcc_errno_get", (), c_int)
_errno_set = extern("pcc_errno_set", (c_int,), c_void)
_errno_message = extern("pcc_errno_message_into", (c_int, c_rawptr, c_int64), c_int)
_new_text = extern("py_str_new", (c_rawptr, c_int64), c_obj)
_str_utf8 = extern("py_str_utf8", (c_obj,), c_rawptr)
_format_time = extern("strftime", (c_rawptr, c_int64, c_str, c_rawptr), c_int64)

# Platform struct tm: nine C int fields, then long tm_gmtoff and
# char *tm_zone. Darwin and glibc agree on this layout.
_TM_SEC = 0
_TM_MIN = 4
_TM_HOUR = 8
_TM_MDAY = 12
_TM_MON = 16
_TM_YEAR = 20
_TM_WDAY = 24
_TM_YDAY = 28
_TM_ISDST = 32
_TM_GMTOFF = 40
_TM_ZONE = 48
_TM_SIZE = 56


class struct_time(tuple):
    __slots__ = ()
    __pcc_struct_sequence__ = True
    n_fields = 11
    n_sequence_fields = 9
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict,
            ("tm_year", "tm_mon", "tm_mday", "tm_hour", "tm_min", "tm_sec",
             "tm_wday", "tm_yday", "tm_isdst", "tm_zone", "tm_gmtoff"), 9, "time.struct_time")

    @property
    def tm_year(self):
        return self[0]

    @property
    def tm_mon(self):
        return self[1]

    @property
    def tm_mday(self):
        return self[2]

    @property
    def tm_hour(self):
        return self[3]

    @property
    def tm_min(self):
        return self[4]

    @property
    def tm_sec(self):
        return self[5]

    @property
    def tm_wday(self):
        return self[6]

    @property
    def tm_yday(self):
        return self[7]

    @property
    def tm_isdst(self):
        return self[8]

    @property
    def tm_zone(self):
        return _structseq.hidden_fields(self)[0]

    @property
    def tm_gmtoff(self):
        return _structseq.hidden_fields(self)[1]

    def __repr__(self):
        names = ("tm_year", "tm_mon", "tm_mday", "tm_hour", "tm_min", "tm_sec",
                 "tm_wday", "tm_yday", "tm_isdst")
        parts = []
        for index in range(9):
            parts.append(names[index] + "=" + repr(self[index]))
        return "time.struct_time(" + ", ".join(parts) + ")"

    def __reduce__(self):
        return type(self), (tuple(self), {"tm_zone": self.tm_zone, "tm_gmtoff": self.tm_gmtoff})


def _timestamp_seconds(seconds):
    if seconds is None:
        seconds = time()
    if isinstance(seconds, int) or hasattr(type(seconds), "__index__"):
        integer = _index_value(seconds)
        if integer < -9223372036854775808 or integer >= 9223372036854775808:
            raise OverflowError("timestamp out of range for platform time_t")
        return integer
    if isinstance(seconds, float):
        value = _float_value(seconds)
    else:
        if not hasattr(type(seconds), "__float__") and not hasattr(type(seconds), "__index__"):
            raise TypeError("must be real number, not " + type(seconds).__name__)
        value = float(seconds)
    if value != value:
        raise ValueError("Invalid value NaN (not a number)")
    if value < -9223372036854775808 or value >= 9223372036854775808:
        raise OverflowError("timestamp out of range for platform time_t")
    integral = int(value)
    if integral > value:
        integral -= 1
    return integral


def _time_error(number):
    buffer = stack_alloc(256)
    size = _errno_message(number, buffer, 256)
    if size < 0:
        raise OSError(number, "time conversion failed")
    message = _new_text(buffer, strlen(buffer))
    if message is None:
        raise MemoryError("time error message allocation failed")
    raise OSError(number, message)


def _record_from_tm(buffer):
    zone_pointer = load_ptr(buffer, _TM_ZONE)
    zone = None
    if not ptr_is_null(zone_pointer):
        zone = _new_text(zone_pointer, strlen(zone_pointer))
    return struct_time((
        load_i32(buffer, _TM_YEAR) + 1900, load_i32(buffer, _TM_MON) + 1,
        load_i32(buffer, _TM_MDAY), load_i32(buffer, _TM_HOUR), load_i32(buffer, _TM_MIN),
        load_i32(buffer, _TM_SEC), (load_i32(buffer, _TM_WDAY) + 6) % 7,
        load_i32(buffer, _TM_YDAY) + 1, load_i32(buffer, _TM_ISDST), zone,
        load_i64(buffer, _TM_GMTOFF),
    ))


def _tm_int(value):
    """One struct tm field: CPython's ``i`` argument conversion."""
    number = _index_value(value)
    if number > 2147483647:
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        raise OverflowError("signed integer is less than minimum")
    return number


def _tm_from_tuple(tm, value, function="strftime", checked=True):
    """Fill ``tm`` from a time tuple as CPython's gettmarg() does and, when
    ``checked``, require each field in its range as checktm() does."""
    if not isinstance(value, tuple):
        raise TypeError("Tuple or struct_time argument required")
    if len(value) != 9:
        raise TypeError(function + "(): illegal time tuple argument")
    year = _tm_int(value[0])
    month = _tm_int(value[1]) - 1
    day = _tm_int(value[2])
    hour = _tm_int(value[3])
    minute = _tm_int(value[4])
    second = _tm_int(value[5])
    # C ``%`` truncates toward zero, so a weekday below -1 stays negative.
    weekday = _tm_int(value[6]) + 1
    weekday = weekday % 7 if weekday >= 0 else -(-weekday % 7)
    yearday = _tm_int(value[7]) - 1
    dst = _tm_int(value[8])
    if year < -2147483648 + 1900:
        raise OverflowError("year out of range")
    if checked:
        if month == -1:
            month = 0
        elif month < 0 or month > 11:
            raise ValueError("month out of range")
        if day == 0:
            day = 1
        elif day < 0 or day > 31:
            raise ValueError("day of month out of range")
        if hour < 0 or hour > 23:
            raise ValueError("hour out of range")
        if minute < 0 or minute > 59:
            raise ValueError("minute out of range")
        if second < 0 or second > 61:
            raise ValueError("seconds out of range")
        if weekday < 0:
            raise ValueError("day of week out of range")
        if yearday == -1:
            yearday = 0
        elif yearday < 0 or yearday > 365:
            raise ValueError("day of year out of range")
        if dst < -1:
            dst = -1
        elif dst > 1:
            dst = 1
    store_i64(tm, _TM_GMTOFF, 0)
    store_ptr(tm, _TM_ZONE, null())
    if type(value) is struct_time:
        zone = value.tm_zone
        if zone is not None:
            if not isinstance(zone, str):
                raise TypeError("bad argument type for built-in operation")
            store_ptr(tm, _TM_ZONE, _str_utf8(zone))
        offset = value.tm_gmtoff
        if offset is not None:
            store_i64(tm, _TM_GMTOFF, _tm_long(offset))
    store_i32(tm, _TM_SEC, second)
    store_i32(tm, _TM_MIN, minute)
    store_i32(tm, _TM_HOUR, hour)
    store_i32(tm, _TM_MDAY, day)
    store_i32(tm, _TM_MON, month)
    store_i32(tm, _TM_YEAR, year - 1900)
    store_i32(tm, _TM_WDAY, weekday)
    store_i32(tm, _TM_YDAY, yearday)
    store_i32(tm, _TM_ISDST, dst)


def _tm_long(value):
    number = _index_value(value)
    if number > 9223372036854775807 or number < -9223372036854775808:
        raise OverflowError("Python int too large to convert to C long")
    return number


def _format_tm(format, tm):
    """C strftime into a growing buffer, like CPython's time_strftime()."""
    limit = 256 * len(format.encode("utf-8"))
    capacity = 1024
    while True:
        output = malloc(capacity)
        if ptr_is_null(output):
            raise MemoryError("strftime buffer allocation failed")
        count = _format_time(output, capacity, format, tm)
        # A zero count is ambiguous. Once the buffer is 256 times the format,
        # the format yields an empty result (an empty format, or an empty %Z).
        if count > 0 or capacity >= limit:
            text = _new_text(output, count)
            free(output)
            if text is None:
                raise MemoryError("strftime result allocation failed")
            return text
        free(output)
        capacity += capacity


def localtime(seconds=None, /):
    value = _timestamp_seconds(seconds)
    clock = stack_alloc(8)
    buffer = stack_alloc(64)
    store_i64(clock, 0, value)
    _errno_set(0)
    if ptr_is_null(_localtime_r(clock, buffer)):
        number = _errno_get()
        if number == 0:
            raise NotImplementedError("owned localtime platform lacks a failure-status contract")
        if number == 95 and _native_sys.platform == "linux":
            raise NotImplementedError("owned localtime cannot decode the selected timezone data or rule")
        _time_error(number)
    return _record_from_tm(buffer)


def gmtime(seconds=None, /):
    value = _timestamp_seconds(seconds)
    buffer = stack_alloc(64)
    status = _breakdown(value, 0, 0, "GMT", buffer)
    if status != 0:
        # Calendar status -75 is an owned overflow code; errno numbers are
        # platform ABI values (Darwin EOVERFLOW is 84, Linux is 75).
        if status == -75 and _native_sys.platform == "darwin":
            _time_error(84)
        _time_error(-status)
    return _record_from_tm(buffer)


_WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _tm_text(tm):
    return "%s %s%3d %.2d:%.2d:%.2d %d" % (
        _WEEKDAYS[load_i32(tm, _TM_WDAY)], _MONTHS[load_i32(tm, _TM_MON)], load_i32(tm, _TM_MDAY),
        load_i32(tm, _TM_HOUR), load_i32(tm, _TM_MIN), load_i32(tm, _TM_SEC), 1900 + load_i32(tm, _TM_YEAR))


def asctime(*time_tuple):
    """asctime([time_tuple]) -> string

    Convert a time tuple to a string, e.g. 'Sat Jun 06 16:26:11 1998'.
    When the time tuple is not present, current time as returned by localtime()
    is used."""
    if len(time_tuple) > 1:
        raise TypeError("asctime expected at most 1 argument, got " + str(len(time_tuple)))
    tm = stack_alloc(_TM_SIZE)
    # The tuple keeps a zone text alive while tm points at it.
    value = time_tuple[0] if time_tuple else tuple(localtime())
    _tm_from_tuple(tm, value, "asctime")
    return _tm_text(tm)


def ctime(seconds=None, /):
    """ctime([seconds]) -> string

    Convert a time in seconds since the Epoch to a string in local time.
    This is equivalent to asctime(localtime(seconds)). When 'seconds' is not
    passed in, convert the current time instead."""
    return asctime(tuple(localtime(seconds)))


def mktime(time_tuple, /):
    """mktime(time_tuple) -> floating-point number

    Convert a time tuple in local time to seconds since the Epoch.
    Note that mktime(gmtime(0)) will not generally return zero for most
    time zones; instead the returned value will either be equal to that
    of the timezone or altzone attributes on the time module."""
    tm = stack_alloc(_TM_SIZE)
    _tm_from_tuple(tm, time_tuple, "mktime", False)
    return float(_mktime(tm))


def strptime(*args):
    """strptime(string[, format]) -> struct_time

    Parse a string to a time tuple according to a format specification.
    See the library reference manual for formatting codes (same as
    strftime()).

    Commonly used format codes:

    %Y  Year with century as a decimal number.
    %m  Month as a decimal number [01,12].
    %d  Day of the month as a decimal number [01,31].
    %H  Hour (24-hour clock) as a decimal number [00,23].
    %M  Minute as a decimal number [00,59].
    %S  Second as a decimal number [00,61].
    %z  Time zone offset from UTC.
    %a  Locale's abbreviated weekday name.
    %A  Locale's full weekday name.
    %b  Locale's abbreviated month name.
    %B  Locale's full month name.
    %c  Locale's appropriate date and time representation.
    %I  Hour (12-hour clock) as a decimal number [01,12].
    %p  Locale's equivalent of either AM or PM.

    Other codes may be available on your platform.  See documentation for
    the C library strftime function."""
    # A program links _strptime when it writes the name strptime.
    import _strptime
    return _strptime._strptime_time(*args)


def get_clock_info(name, /):
    """get_clock_info(name: str) -> dict

    Get information of the specified clock."""
    if not isinstance(name, str):
        raise TypeError("get_clock_info() argument 1 must be str, not " + type(name).__name__)
    facts = _clock_facts(name)
    if facts is None:
        raise ValueError("unknown clock")
    implementation, monotonic, adjustable, resolution = facts
    return type(_native_sys.implementation)(
        implementation=implementation, monotonic=monotonic, adjustable=adjustable, resolution=resolution)


_YEAR = (365 * 24 + 6) * 3600


def _zone_facts():
    """tzname, timezone, altzone and daylight, from the zone in January and July."""
    start = int(time()) // _YEAR * _YEAR
    january = localtime(start)
    july = localtime(start + _YEAR // 2)
    names = january.tm_zone, july.tm_zone
    winter, summer = -january.tm_gmtoff, -july.tm_gmtoff
    if winter < summer:
        # The southern hemisphere has its summer time in January.
        return (names[1], names[0]), summer, winter, 1
    return names, winter, summer, int(winter != summer)


tzname, timezone, altzone, daylight = _zone_facts()

if _native_sys.platform != "win32":
    def tzset():
        """tzset()

        Initialize, or reinitialize, the local timezone to the value stored in
        os.environ['TZ']. The TZ environment variable should be specified in
        standard Unix timezone format as documented in the tzset man page
        (eg. 'US/Eastern', 'Europe/Amsterdam'). Unknown timezones will silently
        fall back to UTC. If the TZ environment variable is not set, the local
        timezone is set to the systems best guess of wallclock time.
        Changing the TZ environment variable without calling tzset *may* change
        the local timezone used by methods such as localtime, but this behaviour
        should not be relied on."""
        global tzname, timezone, altzone, daylight
        _read_zone()
        tzname, timezone, altzone, daylight = _zone_facts()


if _native_sys.implementation.name == "pcc":
    # Builtin functions in CPython: a class attribute that holds one, such as
    # logging.Formatter.converter, does not bind it to the instance.
    _publish_builtin(time, "time", "time", "time.time")
    _publish_builtin(time_ns, "time", "time_ns", "time.time_ns")
    _publish_builtin(monotonic, "time", "monotonic", "time.monotonic")
    _publish_builtin(monotonic_ns, "time", "monotonic_ns", "time.monotonic_ns")
    _publish_builtin(perf_counter, "time", "perf_counter", "time.perf_counter")
    _publish_builtin(perf_counter_ns, "time", "perf_counter_ns", "time.perf_counter_ns")
    _publish_builtin(process_time, "time", "process_time", "time.process_time")
    _publish_builtin(process_time_ns, "time", "process_time_ns", "time.process_time_ns")
    _publish_builtin(thread_time, "time", "thread_time", "time.thread_time")
    _publish_builtin(thread_time_ns, "time", "thread_time_ns", "time.thread_time_ns")
    _publish_builtin(sleep, "time", "sleep", "time.sleep")
    _publish_builtin(strftime, "time", "strftime", "time.strftime")
    _publish_builtin(localtime, "time", "localtime", "time.localtime")
    _publish_builtin(gmtime, "time", "gmtime", "time.gmtime")
    _publish_builtin(asctime, "time", "asctime", "time.asctime")
    _publish_builtin(ctime, "time", "ctime", "time.ctime")
    _publish_builtin(mktime, "time", "mktime", "time.mktime")
    _publish_builtin(strptime, "time", "strptime", "time.strptime")
    _publish_builtin(get_clock_info, "time", "get_clock_info", "time.get_clock_info")
    if _native_sys.platform != "win32":
        _publish_builtin(tzset, "time", "tzset", "time.tzset")
        _publish_builtin(clock_gettime, "time", "clock_gettime", "time.clock_gettime")
        _publish_builtin(clock_gettime_ns, "time", "clock_gettime_ns", "time.clock_gettime_ns")
        _publish_builtin(clock_getres, "time", "clock_getres", "time.clock_getres")
        _publish_builtin(clock_settime, "time", "clock_settime", "time.clock_settime")
        _publish_builtin(clock_settime_ns, "time", "clock_settime_ns", "time.clock_settime_ns")
