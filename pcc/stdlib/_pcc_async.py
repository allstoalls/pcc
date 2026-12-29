"""Asynchronous generators, and the builtins ``aiter`` and ``anext``.

The compiler turns an ``async def`` that yields into a function returning an
``async_generator``. Its body is a coroutine: what the body awaits passes
through to the caller. The body marks a yield in the resume word or,
when the compiler declined that representation, in a ``Yielded`` wrapper.
"""

from pcc.extern import c_int64, c_obj, c_ptr, c_void, extern

# CPython has all of this in C, so between the body of a generator and the
# coroutine that awaits it there is no frame.
__pcc_recursion_counts__ = ()

# Type-level lookup is shared with async for. Only the messages differ.
_call_aiter = extern("py_builtin_aiter_call", (c_ptr,), c_obj)
_call_anext = extern("py_builtin_anext", (c_ptr,), c_obj)
_has_anext = extern("py_async_has_next", (c_ptr,), c_int64)

# A normal send has no pending exception. GeneratorExit uses the raw throw
# entry so it reaches the suspended body, including an awaited finally.
_coroutine_send = extern("py_await_send", (c_ptr, c_ptr), c_obj)
_coroutine_throw = extern("py_coroutine_send", (c_ptr, c_ptr, c_ptr), c_obj)

# (coroutine, the async generator whose body it runs)
_show_as = extern("py_coroutine_show_as", (c_ptr, c_ptr), c_void)
_async_yielded = extern("py_coroutine_async_yielded", (c_ptr,), c_int64)


# Identifies the calling thread, or the calling virtual thread.
_thread_key: "extern" = extern("py_threading_state_key", (), c_int64)

# Thread key -> (firstiter, finalizer), each a callable or None:
# sys.set_asyncgen_hooks. The thread's running event loop sets both.
_hooks = {}


def get_hooks():
    """The calling thread's hooks."""
    return _hooks.get(_thread_key(), (None, None))


def set_hooks(hooks):
    """Set the calling thread's hooks, or None; return the previous ones."""
    key = _thread_key()
    previous = _hooks.pop(key, None)
    if hooks is not None:
        _hooks[key] = hooks
    return previous


class Yielded:
    """A value the body yields, not one that its awaits pass out."""

    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


def _error_of(kind, value):
    """The exception ``throw(kind, value)`` raises."""
    if isinstance(kind, BaseException):
        if value is not None:
            raise TypeError("instance exception may not have a separate value")
        return kind
    if isinstance(kind, type) and issubclass(kind, BaseException):
        if isinstance(value, kind):
            return value
        if value is None:
            return kind()
        if isinstance(value, tuple):
            return kind(*value)
        return kind(value)
    raise TypeError("exceptions must be classes or instances deriving from BaseException, not "
                    + type(kind).__name__)


class async_generator:
    __module__ = "builtins"
    __slots__ = (
        "_body", "_started", "_finished", "_closed", "_hooked",
        "_finalizer", "ag_running", "ag_code", "__name__", "__qualname__", "__weakref__",
    )

    def __init__(self, body, name):
        self._body = body
        self._started = False
        self._finished = False
        self._closed = False
        # The finalizer once the first step has run the hooks, or None.
        self._hooked = False
        self._finalizer = None
        self.ag_running = False
        self.ag_code = body.cr_code
        self.__name__ = name
        self.__qualname__ = self.ag_code.co_qualname
        _show_as(body, self)

    @property
    def ag_frame(self):
        if self._finished or self._closed:
            return None
        return self._body.cr_frame

    @property
    def ag_await(self):
        return None if self._body is None else self._body.cr_await

    @property
    def ag_suspended(self):
        return self.ag_state == "AGEN_SUSPENDED"

    @property
    def ag_state(self):
        if self.ag_running:
            return "AGEN_RUNNING"
        if self._finished or self._closed:
            return "AGEN_CLOSED"
        return "AGEN_SUSPENDED" if self._started else "AGEN_CREATED"

    def __repr__(self):
        return "<async_generator object " + self.__qualname__ + " at " + hex(id(self)) + ">"

    def __aiter__(self):
        return self

    def __anext__(self):
        if not self._hooked:
            self._run_hooks()
        return async_generator_asend(self, None)

    def asend(self, value):
        if not self._hooked:
            self._run_hooks()
        return async_generator_asend(self, value)

    def athrow(self, typ, val=None, tb=None):
        if not self._hooked:
            self._run_hooks()
        return async_generator_athrow(self, _error_of(typ, val))

    def aclose(self):
        if not self._hooked:
            self._run_hooks()
        return async_generator_athrow(self, None)

    def _run_hooks(self):
        self._hooked = True
        hooks = _hooks.get(_thread_key())
        if hooks is not None:
            firstiter, self._finalizer = hooks
            if firstiter is not None:
                firstiter(self)

    def __del__(self):
        finalizer = self._finalizer
        if finalizer is None or not self._started or self._body is None or self._closed:
            return
        # The finalizer closes the body later, and this object is already
        # going away: another one takes the body over.
        heir = async_generator(self._body, self.__name__)
        heir._started = True
        heir._hooked = True
        self._body = None
        finalizer(heir)

    def _finish(self):
        self._finished = True
        self._body = None

    def _resume(self, value, error):
        """Return the next step, keeping the body suspended until it is read."""
        if self._finished:
            raise StopAsyncIteration
        if not self._started:
            if error is not None:
                self._finish()
                raise error
            self._started = True
        try:
            if error is None:
                return _coroutine_send(self._body, value)
            return _coroutine_throw(self._body, None, error)
        except StopIteration:
            self._finish()
        except StopAsyncIteration as stop:
            self._finish()
            raise RuntimeError("async generator raised StopAsyncIteration") from stop
        except RuntimeError as failure:
            self._finish()
            cause = failure.__cause__
            if isinstance(cause, StopIteration) and str(failure) == "coroutine raised StopIteration":
                raise RuntimeError("async generator raised StopIteration") from cause
            raise
        except BaseException:
            self._finish()
            raise
        raise StopAsyncIteration


_NEW = 0
_RUNNING = 1
_CLOSED = 2


class async_generator_asend:
    """What ``__anext__()`` and ``asend(value)`` return: an awaitable whose
    result is the next value the generator yields."""

    __module__ = "builtins"
    __slots__ = ("_generator", "_value", "_state")

    def __init__(self, generator, value):
        self._generator = generator
        self._value = value
        self._state = _NEW

    def __await__(self):
        return self

    def __iter__(self):
        return self

    def __next__(self):
        return self._step(None, None)

    def send(self, value):
        return self._step(value, None)

    def throw(self, typ, val=None, tb=None):
        return self._step(None, (typ, val))

    def _step(self, value, thrown):
        state = self._state
        if state == _CLOSED:
            raise RuntimeError("cannot reuse already awaited __anext__()/asend()")
        generator = self._generator
        if state == _NEW:
            if generator.ag_running:
                self._state = _CLOSED
                raise RuntimeError("anext(): asynchronous generator is already running")
            self._state = _RUNNING
            if value is None and thrown is None:
                value = self._value
        # Reuse and re-entry errors take precedence over an invalid throw.
        error = None if thrown is None else _error_of(thrown[0], thrown[1])
        generator.ag_running = True
        try:
            result = generator._resume(value, error)
        except BaseException as stop:
            if isinstance(stop, (StopAsyncIteration, GeneratorExit)):
                generator._closed = True
            generator.ag_running = False
            self._state = _CLOSED
            raise
        direct = _async_yielded(generator._body)
        if direct < 0 or (direct == 0 and type(result) is not Yielded):
            return result
        generator.ag_running = False
        self._state = _CLOSED
        raise StopIteration(result if direct else result.value)

    def close(self):
        _close(self)


class async_generator_athrow:
    """What ``athrow(...)`` and ``aclose()`` return."""

    __module__ = "builtins"
    __slots__ = ("_generator", "_error", "_state")

    def __init__(self, generator, error):
        self._generator = generator
        # None for aclose().
        self._error = error
        self._state = _NEW

    def __await__(self):
        return self

    def __iter__(self):
        return self

    def __next__(self):
        return self.send(None)

    def send(self, value):
        generator = self._generator
        if self._state == _CLOSED:
            raise RuntimeError("cannot reuse already awaited aclose()/athrow()")
        if generator._finished:
            self._state = _CLOSED
            raise StopIteration
        if self._state == _RUNNING:
            return self._step(value, None)
        self._start()
        if generator._closed:
            self._state = _CLOSED
            raise StopAsyncIteration
        if value is not None:
            raise RuntimeError("can't send non-None value to a just-started coroutine")
        self._state = _RUNNING
        if self._error is None:
            generator._closed = True
            return self._step(None, GeneratorExit())
        return self._step(None, self._error)

    def _start(self):
        if self._generator.ag_running:
            self._state = _CLOSED
            name = "aclose" if self._error is None else "athrow"
            raise RuntimeError(name + "(): asynchronous generator is already running")

    def throw(self, typ, val=None, tb=None):
        if self._state == _CLOSED:
            raise RuntimeError("cannot reuse already awaited aclose()/athrow()")
        if self._state == _NEW:
            self._start()
            self._state = _RUNNING
        return self._step(None, _error_of(typ, val))

    def _step(self, value, error):
        generator = self._generator
        generator.ag_running = True
        try:
            result = generator._resume(value, error)
        except BaseException as stop:
            generator.ag_running = False
            self._state = _CLOSED
            if isinstance(stop, (StopAsyncIteration, GeneratorExit)):
                generator._closed = True
                closed = self._error is None
            else:
                closed = False
            if not closed:
                raise
        else:
            direct = _async_yielded(generator._body)
            if direct < 0 or (direct == 0 and type(result) is not Yielded):
                return result
            generator.ag_running = False
            self._state = _CLOSED
            if self._error is None:
                raise RuntimeError("async generator ignored GeneratorExit")
            raise StopIteration(result if direct else result.value)
        raise StopIteration

    def close(self):
        _close(self)


def _close(step):
    if step._state == _CLOSED:
        return
    try:
        step.throw(GeneratorExit())
    except (StopIteration, StopAsyncIteration, GeneratorExit):
        return
    raise RuntimeError("coroutine ignored GeneratorExit")


def _type_name(kind):
    module = kind.__module__
    if module == "builtins" or module == "__main__":
        return kind.__qualname__
    return module + "." + kind.__qualname__


def aiter(iterable):
    iterator = _call_aiter(iterable)
    if not _has_anext(iterator):
        raise TypeError(_type_name(type(iterable)) + ".__aiter__() must return an async iterator, not "
                        + _type_name(type(iterator)))
    return iterator


def anext(iterator):
    return _call_anext(iterator)


async def anext_or_default(waited, default):
    try:
        return await waited
    except StopAsyncIteration:
        return default
