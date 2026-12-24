"""``pcc.virtual_thread.event_loop``: an asyncio event loop in a virtual thread.

``asyncio.run(main(), loop_factory=vt.event_loop)`` runs its loop in one
virtual thread. Callbacks run one after another as in every event loop. Where
another loop blocks its OS thread to wait for files and timers, this one parks
its virtual thread, so the carrier runs other virtual threads meanwhile.

The compiler replaces ``vt.event_loop`` by this module's function, and in
functions the calls that wait for such a loop by ``call(function, ...)``, which
can park (vthread_loop_lowering).

What asyncio and contextvars keep per thread, they keep per virtual thread in
one, so nothing here changes when the loop resumes on another carrier.
"""

import functools
import signal
import threading
import time
import warnings

import pcc.virtual_thread as vt
from pcc.extern import c_int64, extern

import concurrent.futures
import contextvars
from _pcc_vthread_scope import _pause, _pool_enter, _pool_leave
from asyncio import base_events, constants, events, futures, runners, tasks
from asyncio import timeouts, unix_events

_thread_key: "extern" = extern("py_threading_state_key", (), c_int64)
_io_descriptor: "extern" = extern("py_asyncio_io_descriptor", (c_int64,), c_int64)

# Without a descriptor to wait for, a loop looks after 1, 2, 4 and then every
# 8 milliseconds whether a file is ready or another thread called it.
_LONGEST_NAP_MS = 8


def event_loop():
    """A new event loop that runs in a virtual thread."""
    return EventLoop()


# An asyncio Future never waits, but the compiler knows a result() that does,
# so methods that park do not call it themselves.

def _consume_exception(future):
    # The caller cannot reach the task.
    if future.done() and not future.cancelled():
        future.exception()


def _result_after_run(future):
    if not future.done():
        raise RuntimeError('Event loop stopped before Future completed.')
    return future.result()


class EventLoop(unix_events._UnixSelectorEventLoop):
    """The event loop whose waits park a virtual thread.

    An ordinary thread that runs it waits while a virtual thread of its own
    does the work. A virtual thread that runs it does the work itself.
    """

    def __init__(self):
        super().__init__()
        self._descriptor = _io_descriptor(self._notifier) if self._notifier else -1
        self._carried = None

    def run_forever(self):
        """Run until stop() is called."""
        if vt.current() is None:
            self._check_closed()
            self._check_running()
            _from_thread(self, self.run_forever)
            return
        self._run_forever_setup()
        try:
            while True:
                self._park(self._next_timeout())
                self._run_ready()
                if self._stopping:
                    break
        finally:
            self._run_forever_cleanup()

    def run_until_complete(self, future):
        """Run until the Future is done; return its result or raise its error."""
        self._check_closed()
        self._check_running()

        # In the caller's thread: a new task copies the caller's context.
        new_task = not futures.isfuture(future)
        future = tasks.ensure_future(future, loop=self)
        if new_task:
            future._log_destroy_pending = False

        future.add_done_callback(base_events._run_until_complete_cb)
        try:
            self.run_forever()
        except:
            if new_task:
                _consume_exception(future)
            raise
        finally:
            future.remove_done_callback(base_events._run_until_complete_cb)
        return _result_after_run(future)

    def _park(self, timeout):
        """Wait at most ``timeout`` seconds, None for no limit, for a file, a
        call from another thread or a cancellation of this virtual thread."""
        if self._changed:
            self._arm()
        if timeout == 0:
            # Callbacks are ready. Let the other virtual threads run first.
            vt.yield_now()
            self._wait_for_events(0)
            return
        limit = -1
        if timeout is not None:
            # Whole milliseconds, not less than asked for.
            limit = min(int(timeout * 1000) + 1, 86400000)
        if self._descriptor >= 0:
            # Readable while the notifier holds an event for this loop, such as
            # a call from another thread. Take them all, or it stays readable.
            vt.wait_current_on_fd(self._descriptor, 1, limit)
            self._take_events(0)
            return
        nap = 1
        while limit != 0:
            if limit > 0:
                nap = min(nap, limit)
                limit -= nap
            vt.sleep_current(nap)
            self._wait_for_events(0)
            if self._ready or self._incoming:
                return
            nap = min(nap * 2, _LONGEST_NAP_MS)

    def _cancel_from_signal(self, task):
        # A signal's handler runs on the main thread, not on the loop's.
        self.call_soon_threadsafe(task.cancel)

    def _set_signal(self, sig, handler):
        carried = self._carried
        if carried is None or not self._called_from_loop():
            signal.signal(sig, handler)
        else:
            carried.call(signal.signal, sig, handler)

    def _called_from_loop(self):
        return self._thread_id == _thread_key()

    def _new_default_executor(self):
        return Executor()

    async def shutdown_default_executor(self, timeout=None):
        """Wait until the functions that the default executor runs have ended."""
        executor = self._default_executor
        if not isinstance(executor, Executor):
            await unix_events._UnixSelectorEventLoop.shutdown_default_executor(self, timeout)
            return
        self._executor_shutdown_called = True
        executor.shutdown(wait=False)
        future = self.create_future()

        def idle():
            if not self.is_closed():
                self.call_soon_threadsafe(futures._set_result_unless_cancelled, future, None)

        executor._call_when_idle(idle)
        try:
            async with timeouts.timeout(timeout):
                await future
        except TimeoutError:
            warnings.warn("The executor did not finishing joining "
                          f"its threads within {timeout} seconds.",
                          RuntimeWarning, stacklevel=2)


class Executor(concurrent.futures.Executor):
    """Runs every function in a virtual thread of its own."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active = 0
        self._closed = False
        self._idle_callbacks = []

    def submit(self, fn, /, *args, **kwargs):
        future = concurrent.futures.Future()
        with self._lock:
            if self._closed:
                raise RuntimeError('cannot schedule new futures after shutdown')
            self._active += 1
        try:
            vt.spawn(_work, self, future, fn, args, kwargs)
        except BaseException:
            self._ended()
            raise
        return future

    def shutdown(self, wait=True, *, cancel_futures=False):
        with self._lock:
            self._closed = True
        if wait:
            idle = threading.Event()
            self._call_when_idle(idle.set)
            while not idle.is_set():
                _pause(idle)

    def _call_when_idle(self, callback):
        with self._lock:
            if self._active:
                self._idle_callbacks.append(callback)
                return
        callback()

    def _ended(self):
        callbacks = ()
        with self._lock:
            self._active -= 1
            if self._active == 0:
                callbacks = self._idle_callbacks
                self._idle_callbacks = []
        for callback in callbacks:
            callback()


def _work(executor, future, fn, args, kwargs):
    try:
        if future.set_running_or_notify_cancel():
            try:
                result = _invoke(fn, args, kwargs)
            except BaseException as error:
                future.set_exception(error)
            else:
                future.set_result(result)
    finally:
        executor._ended()


def _invoke(fn, args, kwargs):
    """``fn(*args, **kwargs)``, where the function that ``Context.run`` or
    ``functools.partial`` calls can wait too."""
    if isinstance(fn, functools.partial):
        args = fn.args + args
        kwargs = {**fn.keywords, **kwargs}
        fn = fn.func
    context = getattr(fn, '__self__', None)
    if not isinstance(context, contextvars.Context) or fn.__name__ != 'run' or not args:
        return _call(fn, args, kwargs)
    previous = context._enter()
    try:
        return _call(args[0], args[1:], kwargs)
    finally:
        context._leave(previous)


def _call(fn, args, kwargs):
    if kwargs:
        fn = functools.partial(fn, **kwargs)
    return vt.call(fn, *args)


class _Carried:
    """What an ordinary thread shares with the virtual thread it waits for."""

    def __init__(self):
        self._lock = threading.Lock()
        self._changed = threading.Event()
        self._thread = None
        self._cancelled = False
        self._ended = False
        self._error = None
        self._requests = []

    def started(self, thread):
        with self._lock:
            self._thread = thread
            cancelled = self._cancelled
        if cancelled:
            vt.cancel(thread)

    def ended(self, error):
        with self._lock:
            self._thread = None
            self._error = error
            self._ended = True
        self._changed.set()

    def cancel(self):
        with self._lock:
            self._cancelled = True
            thread = self._thread
        if thread is not None:
            vt.cancel(thread)

    def call(self, function, *args):
        """Have the waiting thread call ``function``; for a short call, during
        which the carrier waits."""
        answer = concurrent.futures.Future()
        with self._lock:
            self._requests.append((answer, function, args))
        self._changed.set()
        return _answer(answer)

    def _serve(self):
        with self._lock:
            requests = self._requests
            self._requests = []
        for answer, function, args in requests:
            try:
                answer.set_result(function(*args))
            except Exception as error:
                answer.set_exception(error)

    def wait(self):
        interruption = None
        while not self._ended:
            try:
                _pause(self._changed)
                self._changed.clear()
                self._serve()
            except BaseException as error:
                # A signal's handler raised, as for KeyboardInterrupt. End the
                # loop's virtual thread before the error goes on.
                if interruption is None:
                    interruption = error
                self.cancel()
        self._serve()
        if interruption is not None:
            raise interruption
        if self._error is not None:
            raise self._error


def _answer(answer):
    while not answer.done():
        time.sleep(0.0005)
    return answer.result()


def _carry(carried, function, args):
    carried.started(vt.current())
    try:
        vt.call(function, *args)
    except BaseException as error:
        carried.ended(error)
    else:
        carried.ended(None)


def _from_thread(loop, function, *args):
    """Call ``function`` in a virtual thread and wait in this ordinary one."""
    carried = _Carried()
    loop._carried = carried
    _pool_enter()
    try:
        vt.spawn(_carry, carried, function, args)
        carried.wait()
    finally:
        _pool_leave()
        loop._carried = None


def call(function, /, *args, **kwargs):
    """``function(*args, **kwargs)``, where a virtual thread can wait for the
    end of an event loop or of ``function`` itself."""
    if vt.current() is None:
        return function(*args, **kwargs)
    if function is runners.run:
        function = _run
    else:
        runner = getattr(function, '__self__', None)
        if isinstance(runner, runners.Runner):
            if function.__name__ == 'run':
                function = _runner_run
                args = (runner,) + args
            elif function.__name__ == 'close':
                function = _runner_close
                args = (runner,)
    return _call(function, args, kwargs)


def _run(main, *, debug=None, loop_factory=None):
    """asyncio.run() in a virtual thread."""
    if events._get_running_loop() is not None:
        raise RuntimeError(
            "asyncio.run() cannot be called from a running event loop")
    runner = runners.Runner(debug=debug, loop_factory=loop_factory)
    runner._lazy_init()
    try:
        return _runner_run(runner, main)
    finally:
        _runner_close(runner)


def _runner_run(runner, coro, *, context=None):
    """Runner.run() in a virtual thread, which gets no signals."""
    if events._get_running_loop() is not None:
        raise RuntimeError(
            "Runner.run() cannot be called from a running event loop")
    runner._lazy_init()
    task = runner._create_task(coro, context)
    return vt.call(runner._loop.run_until_complete, task)


def _runner_close(runner):
    """Runner.close() in a virtual thread."""
    if runner._state is not runners._State.INITIALIZED:
        return
    loop = runner._loop
    try:
        left = runners._cancel_tasks(loop)
        if left:
            vt.call(loop.run_until_complete, tasks.gather(*left, return_exceptions=True))
            runners._report_cancelled(loop, left)
        vt.call(loop.run_until_complete, loop.shutdown_asyncgens())
        vt.call(loop.run_until_complete,
                loop.shutdown_default_executor(constants.THREAD_JOIN_TIMEOUT))
    finally:
        runner._close_loop()
