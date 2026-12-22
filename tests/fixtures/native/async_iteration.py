"""``async for`` over iterators that suspend, end, fail or are left early."""

import asyncio
import gc


class Counter:
    alive = 0

    def __init__(self, items, wait=True, fail=None):
        self.items = iter(items)
        self.wait = wait
        self.fail = fail
        Counter.alive += 1

    def __del__(self):
        Counter.alive -= 1

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.wait:
            await asyncio.sleep(0)
        for item in self.items:
            if item == self.fail:
                raise KeyError(item)
            return item
        raise StopAsyncIteration


class Source:
    def __init__(self, items):
        self.items = items

    def __aiter__(self):
        return Counter(self.items)


class Ready:
    """__anext__ is an ordinary method returning an awaitable."""

    def __init__(self, count):
        self.count = count

    def __aiter__(self):
        return self

    def __anext__(self):
        if self.count == 0:
            raise StopAsyncIteration
        self.count -= 1
        return asyncio.sleep(0, self.count)


async def collect(source):
    out = []
    async for x in source:
        out.append(x)
    return out


async def with_else(source, stop):
    out = []
    async for x in source:
        if x == stop:
            out.append("stop")
            break
        if x == 1:
            continue
        out.append(x)
    else:
        out.append("else")
    return out, x


async def returns(source):
    async for x in source:
        await asyncio.sleep(0)
        if x == 2:
            return x
    return None


async def nested():
    out = []
    async for x in Source([1, 2]):
        async for y in Source("ab"):
            out.append((x, y))
            if y == "a" and x == 2:
                break
        else:
            out.append("inner else")
    return out


async def targets(box):
    out = []
    async for box.item in Source([(1, 2), (3, 4)]):
        out.append(box.item)
    async for [a, *b] in Source([(1, 2), (3, 4, 5)]):
        out.append((a, b))
    async for a, (*b,) in Source([(1, "ab")]):
        out.append((a, b))
    async for box.table["k"] in Source([5]):
        out.append(dict(box.table))
    return out


class Stops:
    @property
    def item(self):
        return None

    @item.setter
    def item(self, value):
        raise StopAsyncIteration("setter")


async def leaked_stop():
    async for Stops().item in Source([1]):
        pass


async def body_stop():
    async for x in Source([1]):
        raise StopAsyncIteration("body")


async def fails():
    out = []
    try:
        async for x in Counter([1, 2, 3], fail=2):
            out.append(x)
    except KeyError as error:
        out.append(repr(error))
    return out


async def empty():
    async for x in Source([]):
        pass
    return x


async def swallow(source):
    out = []
    async for x in source:
        try:
            if x == 1:
                raise ValueError(x)
            out.append(x)
        except ValueError as error:
            out.append(str(error))
            continue
        finally:
            out.append("f")
    return out


async def untyped(value):
    async for x in value:
        pass


class NoNext:
    def __aiter__(self):
        return 5


class Box:
    def __init__(self):
        self.table = {}


async def interleaved():
    log = []

    async def worker(name):
        async for x in Source([1, 2]):
            log.append((name, x))
        return name
    done = await asyncio.gather(worker("a"), worker("b"))
    return done, log


def show(label, action):
    try:
        print(label, asyncio.run(action()))
    except Exception as error:
        print(label, type(error).__name__, error)
    gc.collect()
    print("alive", Counter.alive)


show("wait", lambda: collect(Counter([1, 2, 3])))
show("ready", lambda: collect(Counter([1, 2, 3], wait=False)))
show("source", lambda: collect(Source("xyz")))
show("plain next", lambda: collect(Ready(3)))
show("else", lambda: with_else(Source([0, 1, 2]), 9))
show("break", lambda: with_else(Source([0, 1, 2, 3]), 2))
show("return", lambda: returns(Source([1, 2, 3])))
show("nested", nested)
show("targets", lambda: targets(Box()))
show("setter", leaked_stop)
show("body", body_stop)
show("fails", fails)
show("empty", empty)
show("swallow", lambda: swallow(Source([0, 1, 2])))
show("interleaved", interleaved)
for value in (5, [1], None, "ab", NoNext(), Box()):
    show("bad", lambda: untyped(value))
