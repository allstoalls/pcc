"""What ``select``'s calls have in common: the timeout, and beginning again
after a signal with the time that is left (PEP 475)."""
import _posixcall as _k
from pcc.unsafe import store_i64 as _store_i64


def timeout_argument(value, unit=1000000000):
    """A timeout in nanoseconds."""
    kind = type(value)
    if not hasattr(kind, "__index__") and not hasattr(kind, "__float__"):
        raise TypeError("timeout must be a real number or None, not "
                        + (kind.__qualname__ if kind.__module__ == "builtins"
                           else kind.__module__ + "." + kind.__qualname__))
    return _k.nanoseconds(value, unit)


def wait(call, duration):
    """The result of ``call(nanoseconds left)``, which gets -1 for no limit.
    0 when the time passes while a signal's handler runs."""
    left = -1
    deadline = 0
    if duration is not None:
        left = duration
        deadline = _k.monotonic_ns() + duration
    while True:
        result = call(left)
        if result != -4:
            return _k.check(result)
        _k.check_signals()
        if duration is not None:
            left = deadline - _k.monotonic_ns()
            if left < 0:
                return 0


def timespec(duration, address: int):
    """Write a struct timespec for a duration; its address, or 0 for none."""
    if duration < 0:
        return 0
    _store_i64(address, 0, duration // 1000000000)
    _store_i64(address, 8, duration % 1000000000)
    return address
