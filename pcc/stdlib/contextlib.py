"""Compiled context managers. Static @contextmanager uses compiler lowering."""

from __future__ import annotations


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
    """Context manager that suppresses a specific exception class."""

    def __init__(self, *excs) -> None:
        self._excs = excs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return exc_type is not None and issubclass(exc_type, self._excs)


class ExitStack:
    def __init__(self) -> None:
        self._callbacks: list = []

    def callback(self, fn, *args, **kwargs):
        self._callbacks.append(lambda: fn(*args, **kwargs))
        return fn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        while self._callbacks:
            cb = self._callbacks.pop()
            try:
                cb()
            except Exception:
                pass
        return False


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
