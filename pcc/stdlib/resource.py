"""Resource usage and limits of the process (POSIX ``resource``).

``getrusage``, ``getrlimit`` and ``setrlimit`` call the platform's functions.
``prlimit`` is not provided.
"""
from __future__ import annotations

import operator
import os as _os
import sys

from pcc.extern import c_int, c_rawptr, extern
from pcc.stdlib import _structseq
from pcc.unsafe import load_i32, load_i64, stack_alloc, store_i64

if sys.platform == "win32":
    raise ImportError("No module named 'resource'")

_getrusage = extern("getrusage", (c_int, c_rawptr), c_int)
_getrlimit = extern("getrlimit", (c_int, c_rawptr), c_int)
_setrlimit = extern("setrlimit", (c_int, c_rawptr), c_int)
_getpagesize = extern("getpagesize", (), c_int)
_errno_get = extern("pcc_errno_get", (), c_int)

error = OSError

RUSAGE_SELF = 0
RUSAGE_CHILDREN = -1
RLIMIT_CPU = 0
RLIMIT_FSIZE = 1
RLIMIT_DATA = 2
RLIMIT_STACK = 3
RLIMIT_CORE = 4
if sys.platform == "darwin":
    RLIMIT_AS = 5
    RLIMIT_RSS = 5
    RLIMIT_MEMLOCK = 6
    RLIMIT_NPROC = 7
    RLIMIT_NOFILE = 8
    RLIM_INFINITY = 9223372036854775807
    _LIMIT_COUNT = 9
else:
    RUSAGE_THREAD = 1
    RLIMIT_RSS = 5
    RLIMIT_NPROC = 6
    RLIMIT_NOFILE = 7
    RLIMIT_OFILE = 7
    RLIMIT_MEMLOCK = 8
    RLIMIT_AS = 9
    RLIMIT_SIGPENDING = 11
    RLIMIT_MSGQUEUE = 12
    RLIMIT_NICE = 13
    RLIMIT_RTPRIO = 14
    RLIMIT_RTTIME = 15
    RLIM_INFINITY = 18446744073709551615
    _LIMIT_COUNT = 16
RLIM_SAVED_CUR = RLIM_INFINITY
RLIM_SAVED_MAX = RLIM_INFINITY

_EPERM = 1
_EINVAL = 22
_FIELDS = (
    "ru_utime", "ru_stime", "ru_maxrss", "ru_ixrss", "ru_idrss", "ru_isrss",
    "ru_minflt", "ru_majflt", "ru_nswap", "ru_inblock", "ru_oublock",
    "ru_msgsnd", "ru_msgrcv", "ru_nsignals", "ru_nvcsw", "ru_nivcsw",
)


class struct_rusage(tuple):
    """The resource usage ``getrusage`` reports."""

    __slots__ = ()
    __pcc_struct_sequence__ = True
    n_fields = 16
    n_sequence_fields = 16
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _FIELDS, 16, "resource.struct_rusage")

    @property
    def ru_utime(self):
        return self[0]

    @property
    def ru_stime(self):
        return self[1]

    @property
    def ru_maxrss(self):
        return self[2]

    @property
    def ru_ixrss(self):
        return self[3]

    @property
    def ru_idrss(self):
        return self[4]

    @property
    def ru_isrss(self):
        return self[5]

    @property
    def ru_minflt(self):
        return self[6]

    @property
    def ru_majflt(self):
        return self[7]

    @property
    def ru_nswap(self):
        return self[8]

    @property
    def ru_inblock(self):
        return self[9]

    @property
    def ru_oublock(self):
        return self[10]

    @property
    def ru_msgsnd(self):
        return self[11]

    @property
    def ru_msgrcv(self):
        return self[12]

    @property
    def ru_nsignals(self):
        return self[13]

    @property
    def ru_nvcsw(self):
        return self[14]

    @property
    def ru_nivcsw(self):
        return self[15]

    def __repr__(self):
        parts = []
        for index in range(16):
            parts.append(_FIELDS[index] + "=" + repr(self[index]))
        return "resource.struct_rusage(" + ", ".join(parts) + ")"

    def __reduce__(self):
        return type(self), (tuple(self), {})


def _c_int(value):
    number = operator.index(value)
    if number < -2147483648 or number > 2147483647:
        raise OverflowError("Python int too large to convert to C int")
    return number


def getrusage(who, /):
    """The resources used by RUSAGE_SELF or RUSAGE_CHILDREN."""
    selector = _c_int(who)
    # Two timevals, then fourteen C longs.
    usage = stack_alloc(144)
    if _getrusage(selector, usage) != 0:
        number = _errno_get()
        if number == _EINVAL:
            raise ValueError("invalid who parameter")
        raise OSError(number, _os.strerror(number))
    values = []
    for index in range(2):
        start = index * 16
        # tv_usec is 32 bits wide on Darwin and below 2**31 on Linux.
        values.append(load_i64(usage, start) + load_i32(usage, start + 8) * 0.000001)
    for index in range(14):
        values.append(load_i64(usage, 32 + index * 8))
    return struct_rusage(values)


def _limit_kind(value):
    number = _c_int(value)
    if number < 0 or number >= _LIMIT_COUNT:
        raise ValueError("invalid resource specified")
    return number


def getrlimit(resource, /):
    """The current soft and hard limits of a resource."""
    kind = _limit_kind(resource)
    limits = stack_alloc(16)
    if _getrlimit(kind, limits) != 0:
        number = _errno_get()
        raise OSError(number, _os.strerror(number))
    return _from_rlim(load_i64(limits, 0)), _from_rlim(load_i64(limits, 8))


def _from_rlim(value):
    # rlim_t is unsigned.
    if value < 0:
        return value + 18446744073709551616
    return value


def _to_rlim(value):
    number = operator.index(value)
    if number < 0:
        # Linux's RLIM_INFINITY is all ones, which older code spells -1.
        if number == -1 and RLIM_INFINITY == 18446744073709551615:
            return -1
        raise ValueError("Cannot convert negative int")
    if number > 18446744073709551615:
        raise OverflowError("Python int too large to convert to C rlim_t")
    if number > 9223372036854775807:
        return number - 18446744073709551616
    return number


def setrlimit(resource, limits, /):
    """Set a resource's soft and hard limits from a pair."""
    kind = _limit_kind(resource)
    pair = tuple(limits)
    if len(pair) != 2:
        raise ValueError("expected a tuple of 2 integers")
    soft = _to_rlim(pair[0])
    hard = _to_rlim(pair[1])
    buffer = stack_alloc(16)
    store_i64(buffer, 0, soft)
    store_i64(buffer, 8, hard)
    if _setrlimit(kind, buffer) != 0:
        number = _errno_get()
        if number == _EINVAL:
            raise ValueError("current limit exceeds maximum limit")
        if number == _EPERM:
            raise ValueError("not allowed to raise maximum limit")
        raise OSError(number, _os.strerror(number))


def getpagesize():
    """The number of bytes in a memory page."""
    return _getpagesize()
