"""contextlib's asynchronous context managers."""

import asyncio
from contextlib import aclosing, asynccontextmanager


@asynccontextmanager
async def opened(name, *, swallow=()):
    """Doc of opened."""
    print("open", name)
    await asyncio.sleep(0)
    try:
        yield name.upper()
    except swallow as error:
        print("swallowed", repr(error))
    finally:
        await asyncio.sleep(0)
        print("close", name)


class Pool:
    def __init__(self, size):
        self.size = size

    @asynccontextmanager
    async def connection(self):
        self.size -= 1
        try:
            yield self
        finally:
            self.size += 1


async def ticks():
    try:
        for i in range(5):
            yield i
    finally:
        print("ticks closed")


@asynccontextmanager
async def never():
    if False:
        yield


@asynccontextmanager
async def twice():
    yield 1
    yield 2


async def main():
    async with opened("a") as value, opened("b") as other:
        print(value, other)
    async with opened("c", swallow=(KeyError, ValueError)):
        raise KeyError("k")
    try:
        async with opened("d", swallow=(KeyError,)):
            raise ValueError("v")
    except ValueError as error:
        print("out", error)
    for error in (StopIteration(1), StopAsyncIteration(2), RuntimeError(3)):
        try:
            async with opened("e"):
                raise error
        except Exception as caught:
            print(caught is error, repr(caught))
    pool = Pool(3)
    async with pool.connection() as connection:
        print(connection is pool, pool.size)
    print(pool.size, opened.__name__, opened.__doc__)
    async with aclosing(ticks()) as numbers:
        async for number in numbers:
            if number == 2:
                break
    print("after ticks")
    for manager in (never, twice):
        try:
            async with manager():
                print("inside")
        except RuntimeError as error:
            print(error)


asyncio.run(main())
