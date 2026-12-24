"""``SimpleQueue`` and the exception ``Empty``, for ``queue``.

CPython implements this module in C (Modules/_queuemodule.c). Here a
semaphore counts the items of a deque: ``put`` appends one and then releases
it, and ``get`` takes the count before the item, so each waiting thread gets
its own item. ``put`` never waits.
"""

import threading
from collections import deque
from _pcc_type_alias import GenericAlias

__all__ = ["Empty", "SimpleQueue"]


class Empty(Exception):
    "Exception raised by Queue.get(block=0)/get_nowait()."


def _seconds(timeout):
    """The timeout as a float, or the error of C's conversion to a time."""
    kind = type(timeout)
    if not hasattr(kind, "__float__") and not hasattr(kind, "__index__"):
        raise TypeError("must be real number, not " + kind.__name__)
    seconds = float(timeout)
    if seconds != seconds:
        raise ValueError("Invalid value NaN (not a number)")
    if abs(seconds) > threading.TIMEOUT_MAX:
        raise OverflowError("timestamp out of range for C PyTime_t")
    if seconds < 0:
        raise ValueError("'timeout' must be a non-negative number")
    return seconds


class SimpleQueue:
    """Simple, unbounded, reentrant FIFO queue."""

    __slots__ = ("_items", "_count", "__weakref__")

    def __init__(self):
        self._items = deque()
        self._count = threading.Semaphore(0)

    def put(self, item, block=True, timeout=None):
        """Put the item on the queue.

        The optional 'block' and 'timeout' arguments are ignored, as this method
        never blocks.  They are provided for compatibility with the Queue class.
        """
        self._items.append(item)
        self._count.release()

    def put_nowait(self, item):
        """Put an item into the queue without blocking.

        This is exactly equivalent to `put(item)` and is only provided
        for compatibility with the Queue class.
        """
        self.put(item)

    def get(self, block=True, timeout=None):
        """Remove and return an item from the queue.

        If optional args 'block' is true and 'timeout' is None (the default),
        block if necessary until an item is available. If 'timeout' is
        a non-negative number, it blocks at most 'timeout' seconds and raises
        the Empty exception if no item was available within that time.
        Otherwise ('block' is false), return an item if one is immediately
        available, else raise the Empty exception ('timeout' is ignored
        in that case).
        """
        if not block:
            taken = self._count.acquire(False)
        elif timeout is None:
            taken = self._count.acquire()
        else:
            taken = self._count.acquire(True, _seconds(timeout))
        if not taken:
            raise Empty
        return self._items.popleft()

    def get_nowait(self):
        """Remove and return an item from the queue without blocking.

        Only get an item if one is immediately available. Otherwise
        raise the Empty exception.
        """
        return self.get(False)

    def empty(self):
        """Return True if the queue is empty, False otherwise (not reliable!)."""
        return not self._items

    def qsize(self):
        """Return the approximate size of the queue (not reliable!)."""
        return len(self._items)

    __class_getitem__ = classmethod(GenericAlias)
