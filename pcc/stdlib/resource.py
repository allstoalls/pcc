"""Resource usage and limits of the process (POSIX ``resource``)."""
import sys as _sys

import _posixcall as _k
from pcc.extern import c_int, extern
from pcc.stdlib import _structseq
from pcc.unsafe import load_i32, load_i64, stack_alloc, store_i64

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_page_size = extern("getpagesize", (), c_int)

error = OSError

RUSAGE_SELF = 0
RUSAGE_CHILDREN = -1
RLIMIT_CPU = 0
RLIMIT_FSIZE = 1
RLIMIT_DATA = 2
RLIMIT_STACK = 3
RLIMIT_CORE = 4
if _sys.platform in ("darwin", "ios"):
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

    ru_utime = _structseq.named(0)
    ru_stime = _structseq.named(1)
    ru_maxrss = _structseq.named(2)
    ru_ixrss = _structseq.named(3)
    ru_idrss = _structseq.named(4)
    ru_isrss = _structseq.named(5)
    ru_minflt = _structseq.named(6)
    ru_majflt = _structseq.named(7)
    ru_nswap = _structseq.named(8)
    ru_inblock = _structseq.named(9)
    ru_oublock = _structseq.named(10)
    ru_msgsnd = _structseq.named(11)
    ru_msgrcv = _structseq.named(12)
    ru_nsignals = _structseq.named(13)
    ru_nvcsw = _structseq.named(14)
    ru_nivcsw = _structseq.named(15)

    def __repr__(self):
        return _structseq.described(self, "resource.struct_rusage", _FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def _c_int(value):
    return _k.int_argument(value)


def _usage_result(usage: int):
    values = []
    for index in range(2):
        start = index * 16
        # tv_usec is 32 bits wide on Darwin and below 2**31 on Linux.
        values.append(load_i64(usage, start) + load_i32(usage, start + 8) * 0.000001)
    for index in range(14):
        values.append(load_i64(usage, 32 + index * 8))
    return struct_rusage(values)


def getrusage(who, /):
    """The resources used by RUSAGE_SELF or RUSAGE_CHILDREN."""
    # Two timevals, then fourteen C longs.
    usage = stack_alloc(144)
    result = _k.call(98, _c_int(who), usage, 0, 0, 0, 0)
    if result == -_EINVAL:
        raise ValueError("invalid who parameter")
    _k.check(result)
    return _usage_result(usage)


def _limit_kind(value):
    number = _c_int(value)
    if number < 0 or number >= _LIMIT_COUNT:
        raise ValueError("invalid resource specified")
    return number


def getrlimit(resource, /):
    """The current soft and hard limits of a resource."""
    limits = stack_alloc(16)
    _k.check(_k.call(97, _limit_kind(resource), limits, 0, 0, 0, 0))
    return _from_rlim(load_i64(limits, 0)), _from_rlim(load_i64(limits, 8))


def _from_rlim(value):
    # rlim_t is unsigned.
    if value < 0:
        return value + 18446744073709551616
    return value


def _to_rlim(value):
    number = _k.index(value)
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


def _limits_argument(limits):
    pair = tuple(limits)
    if len(pair) != 2:
        raise ValueError("expected a tuple of 2 integers")
    return _to_rlim(pair[0]), _to_rlim(pair[1])


def _check_new_limits(result):
    if result == -_EINVAL:
        raise ValueError("current limit exceeds maximum limit")
    if result == -_EPERM:
        raise ValueError("not allowed to raise maximum limit")
    _k.check(result)


def setrlimit(resource, limits, /):
    """Set a resource's soft and hard limits from a pair."""
    kind = _limit_kind(resource)
    soft, hard = _limits_argument(limits)
    buffer = stack_alloc(16)
    store_i64(buffer, 0, soft)
    store_i64(buffer, 8, hard)
    _check_new_limits(_k.call(160, kind, buffer, 0, 0, 0, 0))


if not _k.DARWIN:
    def prlimit(pid, resource, limits=None, /):
        """Set or get a resource's soft and hard limits of a process."""
        process = _c_int(pid)
        kind = _limit_kind(resource)
        old = stack_alloc(16)
        new = stack_alloc(16)
        if limits is None:
            _k.check(_k.call(302, process, kind, 0, old, 0, 0))
        else:
            soft, hard = _limits_argument(limits)
            store_i64(new, 0, soft)
            store_i64(new, 8, hard)
            _check_new_limits(_k.call(302, process, kind, new, old, 0, 0))
        return _from_rlim(load_i64(old, 0)), _from_rlim(load_i64(old, 8))


def getpagesize():
    """The number of bytes in a memory page."""
    return _page_size()
