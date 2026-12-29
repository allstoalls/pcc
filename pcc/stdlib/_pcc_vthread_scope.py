"""``pcc.virtual_thread.scope``: tasks that end before their block does.

The compiler turns ``with vt.scope(timeout=...) as s:`` into a ``Scope``, the
block, and a call of ``finish`` when the block ends, however it ends
(vthread_scope_lowering). ``s.spawn(fn, *args)`` starts a task; ``finish``
waits for all of them.

- When a task or the block raises, the other tasks are cancelled, and the
  block ends with that first error once their cleanup is done.
- When the time is up while tasks remain, they are cancelled, and the block
  ends with TimeoutError.

A task's state changes under the scope's lock, in functions that never park:
a cancellation arrives only where a virtual thread parks, so it cannot
separate a task's end from its record.
"""

import threading

import pcc.virtual_thread as vt
from pcc.extern import c_int64, extern

_cpu_count: "extern" = extern("pcc_platform_cpu_count", (), c_int64)
_carrier_pool_claim: "extern" = extern(
    "py_virtual_thread_carrier_pool_claim", (c_int64,), c_int64
)
_carrier_pool_release: "extern" = extern(
    "py_virtual_thread_carrier_pool_release", (), c_int64
)
_run_until_idle: "extern" = extern(
    "py_virtual_thread_run_until_idle", (c_int64,), c_int64
)
_poll_io: "extern" = extern("py_virtual_thread_poll_io", (c_int64,), c_int64)

_RUNNING = 0
_RETURNED = 1
_RAISED = 2
_CANCELLED = 3

# The most carriers that the runtime runs.
_MAX_CARRIERS = 64
# An ordinary thread rechecks this often, in seconds, that carriers still run:
# another thread may have stopped their pool.
_POOL_CHECK = 0.1
# How many steps of virtual threads an ordinary thread runs between its checks.
_STEPS = 64
# The errors after the first that its notes name; the rest are counted.
_NAMED_ERRORS = 8

_pool_lock = threading.Lock()
_pool_users = 0


class TaskCancelled(RuntimeError):
    """The awaited task was cancelled, so it has no result."""

    __module__ = "pcc.virtual_thread"


def _pool_enter() -> bool:
    """Have carriers run at least until the matching ``_pool_leave``.

    Returns whether the system has threads for them (WebAssembly has none).
    """
    global _pool_users
    with _pool_lock:
        _pool_users += 1
        return _carrier_pool_claim(min(max(_cpu_count(), 1), _MAX_CARRIERS)) != -2


def _pool_leave() -> None:
    global _pool_users
    with _pool_lock:
        _pool_users -= 1
        if _pool_users == 0:
            # Leaves a pool alone that the program started itself.
            _carrier_pool_release()


def _pause(event: threading.Event) -> None:
    """Wait for ``event``; an ordinary thread may return before it is set."""
    if vt.current() is None:
        carriers = _pool_enter()
        try:
            if carriers:
                event.wait(_POOL_CHECK)
            elif _run_until_idle(_STEPS) == 0:
                # No carrier: this thread runs the tasks, and sleeps until
                # the next timer when none of them is ready.
                _poll_io(int(_POOL_CHECK * 1000))
        finally:
            _pool_leave()
    else:
        event.wait()


def _milliseconds(timeout) -> int:
    """``timeout`` seconds in whole milliseconds, -1 for no limit."""
    if timeout is None:
        return -1
    if not isinstance(timeout, (int, float)):
        raise TypeError(
            "timeout must be a number of seconds or None, not " + type(timeout).__name__
        )
    if timeout != timeout:
        raise ValueError("timeout must not be NaN")
    if timeout <= 0:
        return 0
    if timeout > 1000000000:
        return -1
    exact = timeout * 1000
    whole = int(exact)
    return whole if whole >= exact else whole + 1


class Task:
    """A function that a scope runs in its own virtual thread."""

    def __init__(self, scope, fn, args):
        self._lock = scope._lock
        self._scope = scope
        self._fn = fn
        self._args = args
        self._serial = 0
        self._handle = None
        self._ended = None
        self._state = _RUNNING
        self._outcome = None

    def result(self):
        """Wait for the task; return its value or raise its error."""
        while True:
            waiter = self._waiter()
            if waiter is None:
                break
            _pause(waiter)
        if self._state == _RETURNED:
            return self._outcome
        if self._state == _RAISED:
            raise self._outcome
        raise TaskCancelled("virtual thread cancelled")

    def _waiter(self):
        """The event that the end of the task sets, or None if it has ended."""
        with self._lock:
            if self._state != _RUNNING:
                return None
            if self._ended is None:
                self._ended = threading.Event()
            return self._ended


class Scope:
    def __init__(self, timeout):
        self._lock = threading.Lock()
        self._limit = timeout
        self._active = 1  # the block, and every task that has not ended
        self._tasks = {}
        self._serial = 0
        self._cancelled = False
        self._error = None
        self._later = []
        self._later_count = 0
        self._idle = threading.Event()
        self._timer = None
        self._timer_stopped = False
        self._timer_ended = threading.Event()
        milliseconds = _milliseconds(timeout)
        self._expired = milliseconds == 0
        self._uses_pool = vt.current() is None
        if self._uses_pool:
            _pool_enter()
        if milliseconds <= 0:
            self._timer_ended.set()
            return
        try:
            vt.spawn(_run_timer, self, milliseconds)
        except BaseException:
            if self._uses_pool:
                _pool_leave()
            raise

    def spawn(self, fn, *args):
        """Run ``fn(*args)`` in its own virtual thread and return its Task."""
        task = Task(self, fn, args)
        self._add(task)
        try:
            vt.spawn(_run_task, task)
        except BaseException:
            self._task_ended(task, _CANCELLED, None)
            raise
        return task

    def _add(self, task) -> None:
        with self._lock:
            if self._active == 0:
                raise RuntimeError("cannot spawn in a scope whose block has ended")
            if self._expired and self._error is None:
                self._fail(self._timeout_error())
            if self._cancelled:
                raise TaskCancelled("cannot spawn in a cancelled scope")
            self._serial += 1
            task._serial = self._serial
            self._tasks[task._serial] = task
            self._active += 1

    def _timeout_error(self):
        return TimeoutError("tasks were still running after " + str(self._limit) + " seconds")

    def _fail(self, error) -> bool:
        """Record an error, with the lock held; the first one ends the block.

        A later KeyboardInterrupt, SystemExit or cancellation still replaces
        an ordinary error. Returns whether the caller must cancel the tasks.
        """
        first = self._error
        if first is None:
            self._error = error
            self._cancelled = True
            return True
        if error is first or isinstance(error, TaskCancelled):
            return False
        if isinstance(first, Exception) and not isinstance(error, Exception):
            self._error = error
            error = first
        self._later_count += 1
        if len(self._later) < _NAMED_ERRORS:
            self._later.append(error)
        return False

    def _cancel_tasks(self) -> None:
        with self._lock:
            handles = [task._handle for task in self._tasks.values() if task._handle is not None]
        for handle in handles:
            vt.cancel(handle)

    def _task_started(self, task, handle) -> bool:
        with self._lock:
            if self._cancelled:
                return False
            task._handle = handle
            return True

    def _task_ended(self, task, state, outcome) -> None:
        # Only the task itself uses these. Dropping the arguments can run
        # their finalizers, which may spawn here: not with the lock held.
        task._scope = None
        task._fn = None
        task._args = None
        task._outcome = outcome
        with self._lock:
            del self._tasks[task._serial]
            task._handle = None
            task._state = state
            ended = task._ended
            cancel = state == _RAISED and self._fail(outcome)
            self._active -= 1
            idle = self._active == 0
        if ended is not None:
            ended.set()
        if cancel:
            self._cancel_tasks()
        if idle:
            self._idle.set()

    def _block_ended(self, error) -> None:
        with self._lock:
            cancel = error is not None and self._fail(error)
            self._active -= 1
            idle = self._active == 0
        if cancel:
            self._cancel_tasks()
        if idle:
            self._idle.set()

    def _interrupted(self, error) -> None:
        """The wait for the tasks was interrupted: end them, and wait on."""
        with self._lock:
            cancel = self._fail(error)
        if cancel:
            self._cancel_tasks()

    def _failure(self):
        """The error that ends the block, with notes on the later ones."""
        failure = self._error
        if failure is None:
            return None
        for later in self._later:
            text = str(later)
            failure.add_note(
                "also failed: " + type(later).__name__ + (": " + text if text else "")
            )
        unnamed = self._later_count - len(self._later)
        if unnamed > 0:
            failure.add_note("also failed: " + str(unnamed) + " more")
        self._error = None
        self._later = []
        return failure

    def _timer_started(self, handle) -> bool:
        with self._lock:
            if self._timer_stopped:
                return False
            self._timer = handle
            return True

    def _time_up(self) -> None:
        with self._lock:
            self._expired = True
            if not self._tasks or self._cancelled:
                return
            self._fail(self._timeout_error())
        self._cancel_tasks()

    def _stop_timer(self) -> None:
        with self._lock:
            self._timer_stopped = True
            timer = self._timer
            self._timer = None
        if timer is not None:
            vt.cancel(timer)


def _wait(scope: Scope, event: threading.Event) -> None:
    while not event.is_set():
        try:
            _pause(event)
        except BaseException as error:
            scope._interrupted(error)


def finish(scope: Scope, error) -> None:
    """Wait for the tasks once the block has ended, with ``error`` or None.

    Raises the error that ends the block unless it is ``error`` itself, which
    the caller raises again.
    """
    scope._block_ended(error)
    _wait(scope, scope._idle)
    scope._stop_timer()
    _wait(scope, scope._timer_ended)
    if scope._uses_pool:
        _pool_leave()
    failure = scope._failure()
    if failure is not None and failure is not error:
        raise failure


def result(value):
    """``value.result()`` in a function with a scope, able to wait for a task."""
    return vt.call(value.result)


def _run_task(task) -> None:
    scope = task._scope
    if not scope._task_started(task, vt.current()):
        scope._task_ended(task, _CANCELLED, None)
        return
    try:
        value = vt.call(task._fn, *task._args)
    except GeneratorExit:
        scope._task_ended(task, _CANCELLED, None)
    except BaseException as error:
        scope._task_ended(task, _RAISED, error)
    else:
        scope._task_ended(task, _RETURNED, value)


def _run_timer(scope, milliseconds: int) -> None:
    try:
        if scope._timer_started(vt.current()):
            vt.sleep_current(milliseconds)
            scope._time_up()
    finally:
        scope._timer_ended.set()
