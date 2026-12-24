"""Compiled context managers. Static @contextmanager uses compiler lowering."""

from __future__ import annotations

import os
import sys
from abc import ABCMeta, abstractmethod


def _alias(cls, item):
    # types imports pcc.extern, and pcc's own modules import contextlib.
    from types import GenericAlias

    return GenericAlias(cls, item)


def _defines(cls, names):
    """True when every name is defined for ``cls`` and none is None there."""
    for name in names:
        for base in cls.__mro__:
            namespace = base.__dict__
            if name in namespace:
                if namespace[name] is None:
                    return NotImplemented
                break
        else:
            return NotImplemented
    return True


class AbstractContextManager(metaclass=ABCMeta):
    """An abstract base class for context managers."""

    __slots__ = ()

    def __enter__(self):
        """Return `self` upon entering the runtime context."""
        return self

    @abstractmethod
    def __exit__(self, exc_type, exc_value, traceback):
        """Raise any exception triggered within the runtime context."""
        return None

    @classmethod
    def __subclasshook__(cls, C):
        if cls is AbstractContextManager:
            return _defines(C, ("__enter__", "__exit__"))
        return NotImplemented

    __class_getitem__ = classmethod(_alias)


class AbstractAsyncContextManager(metaclass=ABCMeta):
    """An abstract base class for asynchronous context managers."""

    __slots__ = ()

    async def __aenter__(self):
        """Return `self` upon entering the runtime context."""
        return self

    @abstractmethod
    async def __aexit__(self, exc_type, exc_value, traceback):
        """Raise any exception triggered within the runtime context."""
        return None

    @classmethod
    def __subclasshook__(cls, C):
        if cls is AbstractAsyncContextManager:
            return _defines(C, ("__aenter__", "__aexit__"))
        return NotImplemented

    __class_getitem__ = classmethod(_alias)


class nullcontext:
    """Context manager that returns its argument and otherwise does nothing."""

    def __init__(self, enter_result=None) -> None:
        self.enter_result = enter_result

    def __enter__(self):
        return self.enter_result

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class closing:
    """Return the resource itself and call close on every exit."""

    def __init__(self, thing):
        self.thing = thing

    def __enter__(self):
        return self.thing

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.thing.close()


class aclosing:
    """Return an asynchronous generator and await its aclose on every exit."""

    def __init__(self, thing):
        self.thing = thing

    async def __aenter__(self):
        return self.thing

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.thing.aclose()


class suppress:
    """Context manager to suppress specified exceptions."""

    def __init__(self, *excs) -> None:
        self._excs = excs

    def __enter__(self):
        return None

    def __exit__(self, exc_type, exc_val, exc_tb):
        return exc_type is not None and issubclass(exc_type, self._excs)


class _RedirectStream:
    def __init__(self, new_target) -> None:
        self._new_target = new_target
        # A list, so that one manager can be entered again inside itself.
        self._old_targets = []


class redirect_stdout(_RedirectStream):
    """Send what is written to sys.stdout to another stream."""

    def __enter__(self):
        self._old_targets.append(sys.stdout)
        sys.stdout = self._new_target
        return self._new_target

    def __exit__(self, exc_type, exc_val, exc_tb):
        sys.stdout = self._old_targets.pop()


class redirect_stderr(_RedirectStream):
    """Send what is written to sys.stderr to another stream."""

    def __enter__(self):
        self._old_targets.append(sys.stderr)
        sys.stderr = self._new_target
        return self._new_target

    def __exit__(self, exc_type, exc_val, exc_tb):
        sys.stderr = self._old_targets.pop()


class chdir:
    """Change the current working directory, and restore it on exit."""

    def __init__(self, path) -> None:
        self.path = path
        # A list, so that one manager can be entered again inside itself.
        self._old_cwd = []

    def __enter__(self):
        self._old_cwd.append(os.getcwd())
        os.chdir(self.path)

    def __exit__(self, *excinfo):
        os.chdir(self._old_cwd.pop())


def _context_method(manager, name):
    method = getattr(manager, name, None)
    if method is None:
        cls = type(manager)
        raise TypeError("'" + cls.__module__ + "." + cls.__qualname__
                        + "' object does not support the context manager protocol")
    return method


def _set_context(error, previous, handled):
    """End the chain of exceptions of ``error`` in ``previous``, as nested
    with statements would. It stops at ``handled``, the exception that was
    being handled when the stack was left."""
    while True:
        context = error.__context__
        if context is None or context is previous:
            return
        if context is handled:
            error.__context__ = previous
            return
        error = context


class ExitStack:
    """A stack of exit callbacks that a program fills while it runs."""

    def __init__(self) -> None:
        self._callbacks = []

    def pop_all(self):
        """Move the callbacks to a new stack, which this one no longer runs."""
        stack = type(self)()
        stack._callbacks = self._callbacks
        self._callbacks = []
        return stack

    def push(self, exit):
        """Add the ``__exit__`` of a manager, or a function called like one."""
        method = getattr(exit, "__exit__", None)
        self._callbacks.append(exit if method is None else method)
        return exit

    def enter_context(self, cm):
        enter = _context_method(cm, "__enter__")
        leave = _context_method(cm, "__exit__")
        result = enter()
        self._callbacks.append(leave)
        return result

    def callback(self, callback, /, *args, **kwds):
        """Add a call. It cannot suppress an exception."""
        def leave(exc_type, exc, tb):
            callback(*args, **kwds)

        self._callbacks.append(leave)
        return callback

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        received = exc is not None
        handled = sys.exception()
        suppressed = False
        raising = False
        while self._callbacks:
            leave = self._callbacks.pop()
            try:
                if exc is None:
                    done = leave(None, None, None)
                else:
                    done = leave(type(exc), exc, exc.__traceback__)
                if done:
                    suppressed = True
                    raising = False
                    exc = None
            except BaseException as error:
                _set_context(error, exc, handled)
                raising = True
                exc = error
        if raising:
            context = exc.__context__
            try:
                raise exc
            except BaseException:
                # The raise replaced the context set above.
                exc.__context__ = context
                raise
        return received and suppressed

    def close(self):
        self.__exit__(None, None, None)


class _GeneratorContextManager:
    """One generator per invocation of a decorated factory or bound method."""

    def __init__(self, gen):
        self.gen = gen

    def __enter__(self):
        try:
            return next(self.gen)
        except StopIteration:
            raise RuntimeError("generator didn't yield") from None

    def __exit__(self, exc_type, value, traceback):
        if exc_type is None:
            try:
                next(self.gen)
            except StopIteration:
                return False
            try:
                raise RuntimeError("generator didn't stop")
            finally:
                self.gen.close()

        if value is None:
            value = exc_type()
        try:
            self.gen.throw(value)
        except StopIteration as stopped:
            return stopped is not value
        except BaseException as error:
            # Returning False lets the with statement re-raise the original
            # exception with its original traceback. PEP 479 can wrap a
            # StopIteration thrown into a generator in RuntimeError.
            if error is value or (isinstance(error, RuntimeError)
                                  and isinstance(value, StopIteration)
                                  and error.__cause__ is value):
                value.__traceback__ = traceback
                return False
            raise
        try:
            raise RuntimeError("generator didn't stop after throw()")
        finally:
            self.gen.close()


def contextmanager(fn):
    """Adapt a generator factory when the decorator runs as a Python value."""
    from functools import wraps

    @wraps(fn)
    def helper(*args, **kwargs):
        return _GeneratorContextManager(fn(*args, **kwargs))

    return helper


class _AsyncGeneratorContextManager:
    """One asynchronous generator per call of a decorated factory."""

    def __init__(self, gen):
        self.gen = gen

    async def __aenter__(self):
        try:
            return await self.gen.__anext__()
        except StopAsyncIteration:
            raise RuntimeError("generator didn't yield") from None

    async def __aexit__(self, exc_type, value, traceback):
        if exc_type is None:
            try:
                await self.gen.__anext__()
            except StopAsyncIteration:
                return False
            try:
                raise RuntimeError("generator didn't stop")
            finally:
                await self.gen.aclose()

        if value is None:
            value = exc_type()
        try:
            await self.gen.athrow(value)
        except StopAsyncIteration as stopped:
            return stopped is not value
        except BaseException as error:
            # The generator reports either stop exception thrown into it as a
            # RuntimeError caused by it (PEP 479).
            if error is value or (isinstance(error, RuntimeError)
                                  and isinstance(value, (StopIteration, StopAsyncIteration))
                                  and error.__cause__ is value):
                value.__traceback__ = traceback
                return False
            raise
        try:
            raise RuntimeError("generator didn't stop after athrow()")
        finally:
            await self.gen.aclose()


def asynccontextmanager(fn):
    """Adapt an asynchronous generator factory to ``async with``."""
    from functools import wraps

    @wraps(fn)
    def helper(*args, **kwargs):
        return _AsyncGeneratorContextManager(fn(*args, **kwargs))

    return helper
