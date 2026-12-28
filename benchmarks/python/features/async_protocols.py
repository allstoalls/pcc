"""Coroutine and asynchronous iterator protocols driven without an event loop."""


def _drive(coro):
    # Each suspended await exchanges an integer request for its successor.
    reply = None
    while True:
        try:
            request = coro.send(reply)
        except StopIteration as done:
            return done.value
        reply = request + 1


async def _increment(value):
    return value + 1


async def _immediate(count):
    total = 0
    for i in range(count):
        total += await _increment(i)
    return total


def await_immediate(count: int) -> int:
    return _drive(_immediate(count))


class _Exchange:
    def __init__(self, request):
        self.request = request

    def __await__(self):
        reply = yield self.request
        return reply


async def _suspend(count):
    total = 0
    for i in range(count):
        total += await _Exchange(i + 1)
    return total


def suspend_resume(count: int) -> int:
    return _drive(_suspend(count))


class _Counter:
    def __init__(self, stop):
        self.stop = stop
        self.current = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.current >= self.stop:
            raise StopAsyncIteration
        self.current += 1
        return self.current


async def _consume(source):
    total = 0
    async for value in source:
        total += value
    return total


def async_for(count: int) -> int:
    return _drive(_consume(_Counter(count)))


async def _numbers(count):
    for i in range(count):
        yield i + 1


def async_generator(count: int) -> int:
    return _drive(_consume(_numbers(count)))


class _Scope:
    def __init__(self):
        self.exits = 0
        self.suppressed = 0

    async def __aenter__(self):
        return self.exits + 1

    async def __aexit__(self, kind, error, traceback):
        self.exits += 1
        if kind is KeyError:
            self.suppressed += 1
            return True
        return False


async def _scopes(count):
    scope = _Scope()
    total = 0
    for i in range(count):
        try:
            async with scope as value:
                total += value
                if i % 3 == 1:
                    raise KeyError(i)
                if i % 3 == 2:
                    raise ValueError(i)
            total += 1
        except ValueError:
            total += 2
    return total + scope.exits + scope.suppressed


def async_with(count: int) -> int:
    return _drive(_scopes(count))


async def _dialogue(value, closed):
    try:
        reply = yield value
        yield reply + 1
    finally:
        receipt = await _Exchange(1)
        closed[0] += receipt


async def _send_and_close(count):
    total = 0
    closed = [0]
    for i in range(count):
        stream = _dialogue(i + 1, closed)
        try:
            first = await stream.__anext__()
            total += await stream.asend(first)
        finally:
            await stream.aclose()
    return total + closed[0]


def generator_send_close(count: int) -> int:
    return _drive(_send_and_close(count))


async def _interruptible(value, closed):
    try:
        await _Exchange(value)
    except ValueError as error:
        return error
    finally:
        closed[0] += 1


def coroutine_throw(count: int) -> int:
    total = 0
    closed = [0]
    for i in range(count):
        coro = _interruptible(i + 1, closed)
        marker = ValueError(coro.send(None))
        try:
            coro.throw(marker)
        except StopIteration as done:
            if done.value is not marker:
                raise AssertionError("lost thrown exception")
            total += marker.args[0]
    return total + closed[0]


def coroutine_close(count: int) -> int:
    total = 0
    closed = [0]
    for i in range(count):
        coro = _interruptible(i + 1, closed)
        total += coro.send(None)
        coro.close()
    return total + closed[0]


CASES = {
    "core.async.await": (await_immediate, 2080),
    "core.async.suspend": (suspend_resume, 2144),
    "core.async.for": (async_for, 2080),
    "core.async.generator": (async_generator, 2080),
    "core.async.with": (async_with, 2250),
    "core.async.generator-send-close": (generator_send_close, 2272),
    "core.async.throw": (coroutine_throw, 2144),
    "core.async.close": (coroutine_close, 2144),
}
