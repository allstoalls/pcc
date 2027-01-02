"""Binary search and insertion in sequences ordered by less-than."""
from operator import index as _index
from sys import maxsize as _maxsize

__pcc_builtin_functions__ = ("bisect_left", "bisect_right", "insort_left", "insort_right")


def _position(a, x, lo, hi, key, right, inserting):
    lo = _index(lo)
    if lo > _maxsize or lo < -_maxsize - 1:
        raise OverflowError("Python int too large to convert to C ssize_t")
    if hi is None:
        hi = -1
    else:
        if not hasattr(type(hi), "__index__"):
            raise TypeError("argument should be integer or None, not '" + type(hi).__name__ + "'")
        upper = _index(hi)
        if upper > _maxsize or upper < -_maxsize - 1:
            raise OverflowError("cannot fit '" + type(hi).__name__ + "' into an index-sized integer")
        hi = upper
    if lo < 0:
        raise ValueError("lo cannot be negative")
    # A search receives a key directly. Insertion projects the new item
    # once and keeps the original object for the subsequent insert call.
    if inserting and key is not None:
        x = key(x)
    if hi == -1:
        hi = len(a)
    if type(a) is dict:
        raise TypeError("dict is not a sequence")
    if not hasattr(type(a), "__getitem__"):
        raise TypeError("'" + type(a).__name__ + "' object does not support indexing")
    while lo < hi:
        mid = lo + (hi - lo) // 2
        item = a[mid]
        if key is not None:
            item = key(item)
        # Do not use <= or ==. Sorting only requires __lt__, and the two
        # sides may support different operand types.
        if right:
            if x < item:
                hi = mid
            else:
                lo = mid + 1
        elif item < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def bisect_left(a, x, lo=0, hi=None, *, key=None):
    """Return the insertion point before equal keys."""
    return _position(a, x, lo, hi, key, False, False)


def bisect_right(a, x, lo=0, hi=None, *, key=None):
    """Return the insertion point after equal keys."""
    return _position(a, x, lo, hi, key, True, False)


def insort_left(a, x, lo=0, hi=None, *, key=None):
    """Insert x before equal keys."""
    at = _position(a, x, lo, hi, key, False, True)
    a.insert(at, x)


def insort_right(a, x, lo=0, hi=None, *, key=None):
    """Insert x after equal keys."""
    at = _position(a, x, lo, hi, key, True, True)
    a.insert(at, x)


bisect = bisect_right
insort = insort_right
