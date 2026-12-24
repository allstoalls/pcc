"""``concurrent.futures``: the results of calls that run in other threads.

``ThreadPoolExecutor`` runs its calls in native threads, which work in
parallel. ``ProcessPoolExecutor`` runs each call at once in the calling
process: pcc's own C evaluator uses it, and a compiled program has no
interpreter to start in another process.
"""
from __future__ import annotations

import collections
import os
import sys
import threading
import time
import traceback
import weakref

__all__ = [
    "ALL_COMPLETED", "BrokenExecutor", "CancelledError", "Executor", "FIRST_COMPLETED", "FIRST_EXCEPTION", "Future",
    "InvalidStateError", "ProcessPoolExecutor", "ThreadPoolExecutor", "TimeoutError", "as_completed", "wait",
]

FIRST_COMPLETED = "FIRST_COMPLETED"
FIRST_EXCEPTION = "FIRST_EXCEPTION"
ALL_COMPLETED = "ALL_COMPLETED"

_PENDING = "PENDING"
_RUNNING = "RUNNING"
_CANCELLED = "CANCELLED"
# Cancelled, and a worker has seen it: only now do wait() and as_completed()
# count the future as done.
_CANCELLED_AND_NOTIFIED = "CANCELLED_AND_NOTIFIED"
_FINISHED = "FINISHED"

TimeoutError = TimeoutError


class Error(Exception):
    """Base class for all future-related exceptions."""


class CancelledError(Error):
    """The Future was cancelled."""


class InvalidStateError(Error):
    """The operation is not allowed in this state."""


class BrokenExecutor(RuntimeError):
    """Raised when an executor has become non-functional after a failure."""


class BrokenThreadPool(BrokenExecutor):
    """Raised when a worker of a ThreadPoolExecutor failed initializing."""


def _report(level, message, *args, error=None):
    """Log to "concurrent.futures".

    A program that has not imported logging gets what its handler of last
    resort would write for one that has.
    """
    logging = sys.modules.get("logging")
    if logging is not None:
        getattr(logging.getLogger("concurrent.futures"), level)(message, *args, exc_info=error)
    elif sys.stderr is not None:
        text = message % args if args else message
        if error is not None:
            text += "\n" + "".join(traceback.format_exception(error)).rstrip("\n")
        sys.stderr.write(text + "\n")


class _Waiter:
    """The futures that finished since a wait() or as_completed() began."""

    def __init__(self):
        self.changed = threading.Condition()
        self.finished = []

    def add(self, future):
        with self.changed:
            self.finished.append(future)
            self.changed.notify_all()

    def take(self, deadline):
        """The new futures, none if ``deadline`` passes first."""
        with self.changed:
            while not self.finished:
                remaining = _remaining(deadline)
                if remaining is not None and remaining <= 0:
                    break
                self.changed.wait(remaining)
            found = self.finished
            self.finished = []
        return found


def _deadline(timeout):
    return None if timeout is None else time.monotonic() + timeout


def _remaining(deadline):
    return None if deadline is None else deadline - time.monotonic()


class Future:
    """The result of a call that may still be running."""

    def __init__(self):
        self._condition = threading.Condition()
        self._state = _PENDING
        self._result = None
        self._exception = None
        self._waiters = []
        self._done_callbacks = []

    def _over(self):
        return self._state in (_CANCELLED, _CANCELLED_AND_NOTIFIED, _FINISHED)

    def __repr__(self):
        state = self._state
        text = "cancelled" if state == _CANCELLED_AND_NOTIFIED else state.lower()
        if state == _FINISHED:
            if self._exception:
                text += " raised " + type(self._exception).__name__
            else:
                text += " returned " + type(self._result).__name__
        return "<%s at %#x state=%s>" % (type(self).__name__, id(self), text)

    def cancel(self):
        """Cancel the call unless it runs or has finished."""
        with self._condition:
            if self._state in (_RUNNING, _FINISHED):
                return False
            if self._over():
                return True
            self._state = _CANCELLED
            self._condition.notify_all()
        self._call_back()
        return True

    def cancelled(self):
        with self._condition:
            return self._state in (_CANCELLED, _CANCELLED_AND_NOTIFIED)

    def running(self):
        with self._condition:
            return self._state == _RUNNING

    def done(self):
        with self._condition:
            return self._over()

    def _call_back(self):
        for callback in self._done_callbacks:
            self._call_one(callback)

    def _call_one(self, callback):
        try:
            callback(self)
        except Exception as error:
            _report("error", "exception calling callback for %r", self, error=error)

    def add_done_callback(self, fn):
        """Call ``fn(self)`` when the future is done, at once if it is."""
        with self._condition:
            if not self._over():
                self._done_callbacks.append(fn)
                return
        self._call_one(fn)

    def _wait_over(self, timeout):
        deadline = _deadline(timeout)
        with self._condition:
            while not self._over():
                remaining = _remaining(deadline)
                if remaining is not None and remaining <= 0:
                    raise TimeoutError()
                self._condition.wait(remaining)
            if self._state != _FINISHED:
                raise CancelledError()

    def result(self, timeout=None):
        """What the call returned; raises what the call raised."""
        self._wait_over(timeout)
        if self._exception is not None:
            try:
                raise self._exception
            finally:
                # The traceback holds this frame, and the future the exception.
                self = None
        return self._result

    def exception(self, timeout=None):
        """What the call raised, or None."""
        self._wait_over(timeout)
        return self._exception

    def set_running_or_notify_cancel(self):
        """Whether the executor is to make the call; False once cancelled."""
        with self._condition:
            if self._state == _PENDING:
                self._state = _RUNNING
                return True
            if self._state != _CANCELLED:
                _report("critical", "Future %s in unexpected state: %s", id(self), self._state)
                raise RuntimeError("Future in unexpected state")
            self._state = _CANCELLED_AND_NOTIFIED
            waiters = self._waiters
            self._waiters = []
        for waiter in waiters:
            waiter.add(self)
        return False

    def _finish(self, result, exception):
        with self._condition:
            if self._over():
                raise InvalidStateError("{}: {!r}".format(self._state, self))
            self._result = result
            self._exception = exception
            self._state = _FINISHED
            waiters = self._waiters
            self._waiters = []
            self._condition.notify_all()
        for waiter in waiters:
            waiter.add(self)
        self._call_back()

    def set_result(self, result):
        self._finish(result, None)

    def set_exception(self, exception):
        self._finish(None, exception)

    def _watch(self, waiter):
        """Tell ``waiter`` when the future is done. False if it is already."""
        with self._condition:
            if self._state in (_CANCELLED_AND_NOTIFIED, _FINISHED):
                return False
            self._waiters.append(waiter)
            return True

    def _forget(self, waiter):
        with self._condition:
            if waiter in self._waiters:
                self._waiters.remove(waiter)


DoneAndNotDoneFutures = collections.namedtuple("DoneAndNotDoneFutures", "done not_done")


def _enough(done, total, return_when):
    if len(done) == total:
        return True
    if return_when == FIRST_COMPLETED:
        return len(done) > 0
    if return_when == FIRST_EXCEPTION:
        for future in done:
            if not future.cancelled() and future.exception() is not None:
                return True
    elif return_when != ALL_COMPLETED:
        raise ValueError("Invalid return condition: %r" % return_when)
    return False


def wait(fs, timeout=None, return_when=ALL_COMPLETED):
    """Wait for futures: a named tuple of the sets ``done`` and ``not_done``."""
    fs = set(fs)
    deadline = _deadline(timeout)
    waiter = _Waiter()
    done = {future for future in fs if not future._watch(waiter)}
    try:
        while not _enough(done, len(fs), return_when):
            found = waiter.take(deadline)
            if not found:
                break
            done.update(found)
    finally:
        for future in fs:
            future._forget(waiter)
    return DoneAndNotDoneFutures(done, fs - done)


def as_completed(fs, timeout=None):
    """Yield each of the futures as it is done."""
    deadline = _deadline(timeout)
    pending = set(fs)
    total = len(pending)
    waiter = _Waiter()
    found = [future for future in pending if not future._watch(waiter)]
    try:
        while pending:
            if not found:
                found = waiter.take(deadline)
                if not found:
                    raise TimeoutError("%d (of %d) futures unfinished" % (len(pending), total))
            found.reverse()
            while found:
                pending.remove(found[-1])
                yield found.pop()
    finally:
        for future in pending:
            future._forget(waiter)


class Executor:
    """The interface of the executors."""

    def submit(self, fn, /, *args, **kwargs):
        """Schedule ``fn(*args, **kwargs)`` and return its Future."""
        raise NotImplementedError()

    def map(self, fn, *iterables, timeout=None, chunksize=1, buffersize=None):
        """An iterator over ``fn`` of the items, in their order.

        ``buffersize`` bounds the calls whose results have not been read."""
        if buffersize is not None and not isinstance(buffersize, int):
            raise TypeError("buffersize must be an integer or None")
        if buffersize is not None and buffersize < 1:
            raise ValueError("buffersize must be None or > 0")
        items = zip(*iterables)
        futures = collections.deque()
        for args in items:
            futures.append(self.submit(fn, *args))
            if buffersize is not None and len(futures) == buffersize:
                break
        # The iterator does not keep an executor alive that nobody else uses.
        return _results(weakref.ref(self), fn, items, futures, buffersize, _deadline(timeout))

    def shutdown(self, wait=True, *, cancel_futures=False):
        """Accept no more calls; ``wait`` for those that were accepted."""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.shutdown(wait=True)
        return False


def _results(executor, fn, items, futures, buffersize, deadline):
    try:
        while futures:
            if buffersize is not None:
                owner = executor()
                if owner is not None:
                    for args in items:
                        futures.append(owner.submit(fn, *args))
                        break
                owner = None
            future = futures.popleft()
            try:
                value = future.result(_remaining(deadline))
            finally:
                future.cancel()
                future = None
            yield value
    finally:
        for future in futures:
            future.cancel()


class _Calls:
    """The calls of one executor. Its workers hold this and not the executor,
    so they can end when nobody uses the executor any more."""

    def __init__(self):
        self.waiting = collections.deque()
        # One count for each call, and one that a worker passes on at the end.
        self.ready = threading.Semaphore(0)
        # The workers that found no call and wait for one.
        self.idle = threading.Semaphore(0)
        self.closed = False
        self.broken = ""

    def close(self):
        self.closed = True
        self.ready.release()

    def take_all(self):
        found = []
        while self.waiting:
            found.append(self.waiting.popleft())
        return found


def _run_calls(calls, initializer, initargs):
    """What each thread of a ThreadPoolExecutor does."""
    if initializer is not None:
        try:
            initializer(*initargs)
        except BaseException as error:
            _report("critical", "Exception in initializer:", error=error)
            calls.broken = "A thread initializer failed, the thread pool is not usable anymore"
            for future, _, _, _ in calls.take_all():
                future.set_exception(BrokenThreadPool(calls.broken))
            return
    while True:
        if not calls.ready.acquire(blocking=False):
            calls.idle.release()
            calls.ready.acquire()
        try:
            future, fn, args, kwargs = calls.waiting.popleft()
        except IndexError:
            if calls.closed:
                calls.ready.release()
                return
            continue
        if future.set_running_or_notify_cancel():
            try:
                result = fn(*args, **kwargs)
            except BaseException as error:
                future.set_exception(error)
            else:
                future.set_result(result)
                result = None
        future = fn = args = kwargs = None


_pool_count = 0


class ThreadPoolExecutor(Executor):
    """Runs its calls in at most ``max_workers`` threads."""

    def __init__(self, max_workers=None, thread_name_prefix="", initializer=None, initargs=()):
        global _pool_count
        if max_workers is None:
            max_workers = min(32, (os.cpu_count() or 1) + 4)
        if max_workers <= 0:
            raise ValueError("max_workers must be greater than 0")
        if initializer is not None and not callable(initializer):
            raise TypeError("initializer must be a callable")
        self._max_workers = max_workers
        self._initializer = initializer
        self._initargs = initargs
        self._calls = _Calls()
        self._threads = []
        self._shutdown = False
        self._shutdown_lock = threading.Lock()
        if not thread_name_prefix:
            thread_name_prefix = "ThreadPoolExecutor-%d" % _pool_count
            _pool_count += 1
        self._thread_name_prefix = thread_name_prefix

    def submit(self, fn, /, *args, **kwargs):
        with self._shutdown_lock:
            calls = self._calls
            if calls.broken:
                raise BrokenThreadPool(calls.broken)
            if self._shutdown:
                raise RuntimeError("cannot schedule new futures after shutdown")
            future = Future()
            calls.waiting.append((future, fn, args, kwargs))
            calls.ready.release()
            if not calls.idle.acquire(blocking=False) and len(self._threads) < self._max_workers:
                thread = threading.Thread(
                    target=_run_calls, args=(calls, self._initializer, self._initargs),
                    name="%s_%d" % (self._thread_name_prefix, len(self._threads)),
                )
                thread.start()
                self._threads.append(thread)
            return future

    def shutdown(self, wait=True, *, cancel_futures=False):
        with self._shutdown_lock:
            self._shutdown = True
            if cancel_futures:
                for future, _, _, _ in self._calls.take_all():
                    future.cancel()
            self._calls.close()
        if wait:
            for thread in self._threads:
                thread.join()

    def __del__(self):
        calls = getattr(self, "_calls", None)
        if calls is not None:
            calls.close()


class ProcessPoolExecutor(Executor):
    """Makes each call at once, in the calling process."""

    def __init__(self, max_workers=None, *args, **kwargs):
        self._shutdown = False

    def submit(self, fn, /, *args, **kwargs):
        if self._shutdown:
            raise RuntimeError("cannot schedule new futures after shutdown")
        future = Future()
        future.set_running_or_notify_cancel()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as error:
            future.set_exception(error)
        return future

    def map(self, fn, *iterables, timeout=None, chunksize=1, buffersize=None):
        for args in zip(*iterables):
            yield fn(*args)

    def shutdown(self, wait=True, *, cancel_futures=False):
        self._shutdown = True
