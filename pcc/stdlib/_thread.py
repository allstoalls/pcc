"""Native low-level threads and locks, as CPython's C module ``_thread``.

A thread runs on its own native thread in parallel with the caller: there is
no GIL. Locks are the runtime's own objects.
"""

import sys as _sys

from pcc.extern import c_int64, c_obj, c_ptr, c_str, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_get_ident = extern("py_threading_get_ident", (), c_int64)
_box_int = extern("py_int_from_i64", (c_int64,), c_obj)
_lock_new = extern("py_threading_lock_new", (), c_obj)
_rlock_new = extern("py_threading_rlock_new", (), c_obj)
_register_class = extern("py_threading_register_class", (c_int64, c_obj), c_int64)
_lock_acquire = extern("py_threading_lock_acquire_args", (c_obj, c_obj, c_obj), c_int64)
_lock_release = extern("py_threading_lock_release", (c_obj,), c_int64)
_rlock_release = extern("py_threading_rlock_release", (c_obj,), c_int64)
_lock_locked = extern("py_threading_lock_locked", (c_obj,), c_int64)
_lock_reinit = extern("py_threading_lock_reinit", (c_obj,), c_int64)
_state_key = extern("py_threading_state_key", (), c_int64)
_context_changed = extern("py_context_changed", (c_obj,), c_void)
_event_new = extern("py_threading_event_new", (), c_obj)
_event_wait = extern("py_threading_event_wait", (c_ptr,), c_int64)
# The target is an object: a function named in a c_ptr place is passed as
# the address of its code.
_thread_new = extern("py_threading_thread_new", (c_obj, c_obj), c_obj)
_thread_start = extern("py_threading_thread_start", (c_ptr,), c_int64)
_thread_join = extern("py_threading_thread_join_args", (c_ptr, c_ptr), c_int64)
_thread_is_alive = extern("py_threading_thread_is_alive", (c_ptr,), c_int64)
_weakref_new = extern("py_weakref_new", (c_obj, c_obj), c_obj)
_format_exception = extern("py_exc_traceback_format_exc", (c_obj,), c_obj)
_error_pending = extern("py_err_occurred", (), c_int64)

error = RuntimeError
TIMEOUT_MAX = 9223372036.0


def get_ident():
    """Return a non-zero integer that uniquely identifies the current thread."""
    return _box_int(_get_ident())


_system_number = extern("pcc_system_thread_number", (), c_int64)


def get_native_id():
    """Return a non-negative integer identifying the thread as reported
    by the OS (kernel). This may be used to uniquely identify a
    particular thread within a system."""
    return _box_int(_system_number())


_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
_system_set_name = extern("pcc_system_thread_set_name", (c_str,), c_int64)


def set_name(name):
    """Set the name of the current thread."""
    if type(name) is not str:
        raise TypeError(f"set_name() argument 'name' must be str, not {type(name).__name__}")
    # The longest names that the systems take, without the end byte.
    data = name.encode(errors="replace")[:63 if _sys.platform in ("darwin", "ios") else 15]
    data = data.split(b"\0")[0]
    error = _system_set_name(data.decode(errors="ignore"))
    if error < 0:
        raise OSError(_errno_public(-error), "cannot set the name of the thread")


_main_ident = get_ident()


def _get_main_thread_ident():
    return _main_ident


def _is_main_interpreter():
    return True


def daemon_threads_allowed():
    """Return True if daemon threads are allowed in the current interpreter."""
    return True


def _refuse_arguments(name, args):
    raise TypeError(f"{name}() takes no {'positional' if args else 'keyword'} arguments")


class lock:
    """A lock object is a synchronization primitive.  To create a lock,
    call threading.Lock().  Methods are:

    acquire() -- lock the lock, possibly blocking until it can be obtained
    release() -- unlock of the lock
    locked() -- test whether the lock is currently locked

    A lock is not owned by the thread that locked it; another thread may
    unlock it.  A thread attempting to lock a lock that it has already locked
    will block until another thread unlocks it.  Deadlocks may ensue."""

    __slots__ = ()

    def __new__(cls, /, *args, **kwargs):
        if args or kwargs:
            _refuse_arguments("lock", args)
        return _lock_new()

    def __init_subclass__(cls):
        raise TypeError("type '_thread.lock' is not an acceptable base type")

    def acquire(self, /, blocking=True, timeout=-1):
        """Lock the lock.

        Without argument, this blocks if the lock is already locked
        (even by the same thread), waiting for another thread to release
        the lock, and return True once the lock is acquired.
        With an argument, this will only block if the argument is true,
        and the return value reflects whether the lock is acquired.
        The blocking operation is interruptible."""
        return _acquired(_lock_acquire(self, blocking, timeout))

    def release(self, /):
        """Release the lock.

        Allows another thread that is blocked waiting for
        the lock to acquire the lock.  The lock must be in the locked state,
        but it needn't be locked by the same thread that unlocks it."""
        if _lock_release(self) != 0:
            raise

    def locked(self, /):
        """Return whether the lock is in the locked state."""
        return _lock_locked(self) != 0

    def acquire_lock(self, /, blocking=True, timeout=-1):
        """An obsolete synonym of acquire()."""
        return self.acquire(blocking, timeout)

    def release_lock(self, /):
        """An obsolete synonym of release()."""
        self.release()

    def locked_lock(self, /):
        """An obsolete synonym of locked()."""
        return self.locked()

    def __enter__(self, /):
        """Lock the lock."""
        return self.acquire()

    def __exit__(self, exc_type, exc_value, exc_tb, /):
        """Release the lock."""
        self.release()

    def __repr__(self, /):
        return f"<{'locked' if self.locked() else 'unlocked'} _thread.lock object at {hex(id(self))}>"

    def _at_fork_reinit(self, /):
        _lock_reinit(self)


class RLock:
    def __new__(cls, /, *args, **kwargs):
        if (args or kwargs) and cls.__init__ is RLock.__init__:
            _refuse_arguments("RLock", args)
        if cls is RLock:
            return _rlock_new()
        made = object.__new__(cls)
        made._native = _rlock_new()
        return made

    # An instance of a subclass holds the runtime's lock; an instance of this
    # class is one.

    def acquire(self, /, blocking=True, timeout=-1):
        """Lock the lock.

        `blocking` indicates whether we should wait
        for the lock to be available or not.  If `blocking` is False
        and another thread holds the lock, the method will return False
        immediately.  If `blocking` is True and another thread holds
        the lock, the method will wait for the lock to be released,
        take it and then return True.
        (note: the blocking operation is interruptible.)

        In all other cases, the method will return True immediately.
        Precisely, if the current thread already holds the lock, its
        internal counter is simply incremented. If nobody holds the lock,
        the lock is taken and its internal counter initialized to 1."""
        return _acquired(_lock_acquire(_native_rlock(self), blocking, timeout))

    def release(self, /):
        """Release the lock.

        Allows another thread that is blocked waiting for the lock
        to acquire the lock.  The lock must be in the locked state,
        and must be locked by the same thread that unlocks it; otherwise a
        `RuntimeError` is raised.

        Do note that if the lock was acquire()d several times in a row by
        the current thread, release() needs to be called as many times for
        the lock to be available for other threads."""
        if _rlock_release(_native_rlock(self)) != 0:
            raise

    def locked(self, /):
        """Return a boolean indicating whether this object is locked right now."""
        return _lock_locked(_native_rlock(self)) != 0

    def __enter__(self, /):
        """Lock the lock."""
        return self.acquire()

    def __exit__(self, exc_type, exc_value, exc_tb, /):
        """Release the lock."""
        self.release()

    def __repr__(self, /):
        native = _native_rlock(self)
        kind = "_thread.RLock" if type(self) is RLock else type(self).__name__
        return (f"<{'locked' if self.locked() else 'unlocked'} {kind} object "
                f"owner={native._owner} count={native._count} at {hex(id(self))}>")

    def _is_owned(self, /):
        """For internal use by `threading.Condition`."""
        native = _native_rlock(self)
        return native._count > 0 and native._owner == _state_key()

    def _recursion_count(self, /):
        """For internal use by reentrancy checks."""
        return _native_rlock(self)._count if self._is_owned() else 0

    def _release_save(self, /):
        """For internal use by `threading.Condition`."""
        native = _native_rlock(self)
        state = native._count, native._owner
        if state[0] == 0:
            raise RuntimeError("cannot release un-acquired lock")
        for _ in range(state[0]):
            self.release()
        return state

    def _acquire_restore(self, state, /):
        """For internal use by `threading.Condition`."""
        for _ in range(state[0]):
            self.acquire()

    def _at_fork_reinit(self, /):
        _lock_reinit(_native_rlock(self))


def _native_rlock(lock):
    return lock if type(lock) is RLock else lock._native


def _acquired(status):
    if status < 0:
        raise
    return status == 0


LockType = lock
_register_class(0, lock)
_register_class(1, RLock)


def allocate_lock():
    """Create a new lock object. See help(type(threading.Lock())) for
information about locks."""
    return _lock_new()


allocate = allocate_lock


class _LocalState:
    """One ``local`` object's attributes in every thread."""

    def __init__(self, args, kwargs, initialize):
        self.args = args
        self.kwargs = kwargs
        # Whether a subclass has an __init__ to run in each thread.
        self.initialize = initialize
        self.dicts = {}


# The states with attributes of each running thread this module started, held
# weakly. They lose them when the thread ends.
_thread_states = {}


def _forget_nothing(_):
    return None


def _local_dict(self):
    """The calling thread's attributes of a ``local`` object."""
    state = object.__getattribute__(self, "_local__impl")
    ident = get_ident()
    attributes = state.dicts.get(ident)
    if attributes is None:
        attributes = {}
        state.dicts[ident] = attributes
        states = _thread_states.get(ident)
        if states is not None:
            states.append(_weakref_new(state, _forget_nothing))
        if state.initialize:
            try:
                type(self).__init__(self, *state.args, **state.kwargs)
            except BaseException:
                state.dicts.pop(ident, None)
                raise
    return attributes


def _is_data_attribute(cls, name):
    """Whether a subclass of ``local`` defines ``name`` as a data descriptor,
    such as a property or a slot, which comes before a thread's attribute."""
    if cls is _local:
        return False
    for base in cls.__mro__:
        if base is _local:
            return False
        namespace = base.__dict__
        if name in namespace:
            kind = type(namespace[name])
            return hasattr(kind, "__set__") or hasattr(kind, "__delete__")
    return False


def _local_error(self, text):
    cls = type(self)
    kind = "_thread._local" if cls is _local else cls.__name__
    return AttributeError("'" + kind + "' object " + text)


class _local:
    """Thread-local data"""

    def __new__(cls, /, *args, **kwargs):
        initialize = False
        for base in cls.__mro__:
            if base is _local:
                break
            if "__init__" in base.__dict__:
                initialize = True
                break
        if (args or kwargs) and not initialize:
            raise TypeError("Initialization arguments are not supported")
        self = object.__new__(cls)
        state = _LocalState(args, kwargs, initialize)
        object.__setattr__(self, "_local__impl", state)
        # The creating thread's __init__ runs as for any class.
        state.initialize = False
        _local_dict(self)
        state.initialize = initialize
        return self

    def __getattribute__(self, name):
        attributes = _local_dict(self)
        if name == "__dict__":
            return attributes
        if name in attributes and not _is_data_attribute(type(self), name):
            return attributes[name]
        if name == "_local__impl":
            raise _local_error(self, "has no attribute '" + name + "'")
        try:
            return object.__getattribute__(self, name)
        except AttributeError:
            if _is_data_attribute(type(self), name):
                raise
        raise _local_error(self, "has no attribute '" + name + "'")

    def __setattr__(self, name, value):
        if name == "__dict__":
            raise _local_error(self, "attribute '__dict__' is read-only")
        attributes = _local_dict(self)
        if _is_data_attribute(type(self), name):
            object.__setattr__(self, name, value)
        else:
            attributes[name] = value

    def __delattr__(self, name):
        if name == "__dict__":
            raise _local_error(self, "attribute '__dict__' is read-only")
        attributes = _local_dict(self)
        if _is_data_attribute(type(self), name):
            object.__delattr__(self, name)
        elif name in attributes:
            del attributes[name]
        else:
            raise _local_error(self, "has no attribute '" + name + "'")


def _end_thread_locals(ident):
    for state_ref in _thread_states.pop(ident, ()):
        state = state_ref()
        if state is not None:
            ended = state.dicts.pop(ident, None)
            _context_changed(ended)


# Threads that _shutdown() waits for: every started one that is not a daemon.
_waited_handles = {}
_handles_lock = _lock_new()
_running = 0


class _ThreadHandle:
    """One native thread: its identifier, whether it ended, and join()."""

    def __init__(self):
        self._native = None
        self._ident = None
        self._done = False

    @property
    def ident(self):
        return self._ident

    def is_done(self):
        """True once join() would return at once."""
        if self._done:
            return True
        native = self._native
        return native is not None and _thread_is_alive(native) == 0

    def join(self, timeout=None):
        if self._done:
            return
        native = self._native
        if native is None:
            raise RuntimeError("thread not started")
        if _thread_join(native, timeout) != 0 and _error_pending():
            raise
        if _thread_is_alive(native) == 0:
            self._done = True

    def _set_done(self):
        self._done = True

    def __repr__(self):
        return "<_ThreadHandle object: ident=" + repr(self._ident or 0) + ">"


def _make_thread_handle(ident):
    """A handle for a thread this module did not start."""
    handle = _ThreadHandle()
    handle._ident = ident
    return handle


def _run_thread(box):
    # The native thread keeps its arguments until it is collected. Emptying
    # the box leaves it no reference to the handle, which refers to it.
    global _running
    handle, function, args, kwargs, started = box.pop()
    ident = handle._ident = get_ident()
    _thread_states[ident] = []
    with _handles_lock:
        _running += 1
    started.set()
    try:
        function(*args, **kwargs)
    except SystemExit:
        pass
    except BaseException as error:
        stderr = _sys.stderr
        if stderr is not None:
            print("Exception ignored in thread started by " + repr(function) + ":", file=stderr)
            stderr.write(_format_exception(error))
    finally:
        _end_thread_locals(ident)
        with _handles_lock:
            _running -= 1
            _waited_handles.pop(id(handle), None)


def _start(function, args, kwargs, handle, daemon):
    if handle._native is not None or handle._done:
        raise RuntimeError("thread already started")
    started = _event_new()
    native = _thread_new(_run_thread, ([(handle, function, args, kwargs, started)],))
    handle._native = native
    if not daemon:
        with _handles_lock:
            _waited_handles[id(handle)] = handle
    begun = False
    try:
        begun = _thread_start(native) == 0
    finally:
        if not begun:
            # Nothing may wait for a thread that never ran.
            handle._native = None
            with _handles_lock:
                _waited_handles.pop(id(handle), None)
    if not begun:
        raise RuntimeError("can't start new thread")
    # Its identifier exists once the thread runs.
    if _event_wait(started) != 0:
        raise RuntimeError("can't start new thread")
    return handle


def start_joinable_thread(function, handle=None, daemon=True):
    """Start a thread that runs ``function()`` and return its handle.

    Unless ``daemon`` is true, the program waits for the thread at its end.
    """
    if not callable(function):
        raise TypeError("thread function must be callable")
    if handle is None:
        handle = _ThreadHandle()
    elif not isinstance(handle, _ThreadHandle):
        raise TypeError("'handle' must be a _ThreadHandle")
    return _start(function, (), {}, handle, daemon)


def start_new_thread(function, args, kwargs={}, /):
    """Start a thread that calls ``function(*args, **kwargs)`` and return its
    identifier."""
    if not callable(function):
        raise TypeError("first arg must be callable")
    if not isinstance(args, tuple):
        raise TypeError("2nd arg must be a tuple")
    if not isinstance(kwargs, dict):
        raise TypeError("optional 3rd arg must be a dictionary")
    return _start(function, args, kwargs, _ThreadHandle(), True)._ident


start_new = start_new_thread


def stack_size(size=0, /):
    """The stack size of new threads: 0, the platform's default. Another size
    is not supported, which CPython also reports as an error."""
    if size < 0:
        raise ValueError("size must be 0 or a positive value")
    if size:
        raise error("setting stack size not supported")
    return 0


def exit():
    """Raise SystemExit, which ends the calling thread silently."""
    raise SystemExit


exit_thread = exit


def _after_fork():
    """In the new process of a fork, which has the calling thread alone."""
    global _handles_lock, _main_ident
    _handles_lock = _lock_new()  # another thread may have held it
    _main_ident = get_ident()
    for ident in list(_thread_states):
        if ident != _main_ident:
            _end_thread_locals(ident)


def _count():
    """The number of running threads this module started."""
    with _handles_lock:
        return _running


def _shutdown():
    """Wait for every thread that is not a daemon."""
    ident = get_ident()
    while True:
        handle = None
        with _handles_lock:
            for candidate in _waited_handles.values():
                if candidate._ident != ident:
                    handle = candidate
                    break
        if handle is None:
            return
        handle.join()
        with _handles_lock:
            _waited_handles.pop(id(handle), None)
