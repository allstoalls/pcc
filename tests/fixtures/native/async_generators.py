"""Asynchronous generators: iteration, asend, athrow, aclose and their errors."""

import asyncio
import gc


class Later:
    def __init__(self, value):
        self.value = value

    def __await__(self):
        yield "wait " + str(self.value)
        return self.value


def run(coro):
    waits = []
    while True:
        try:
            waits.append(coro.send(None))
        except StopIteration as stop:
            print("  waits", len(waits))
            return stop.value


async def ticks(n, *extra, step=1, **named):
    "Doc of ticks."
    for i in range(0, n, step):
        await Later(i)
        got = yield i
        if got is not None:
            print("got", got)
    for item in extra:
        yield item
    for key in named:
        yield key, named[key]


async def collect():
    out = []
    async for x in ticks(4, "a", step=2, k=1):
        out.append(x)
    return out


print(run(collect()))
print(ticks.__doc__, type(ticks(1)).__name__, ticks.__name__)


async def sending():
    agen = ticks(3)
    print(await agen.asend(None))
    print(await agen.asend("hello"))
    print(await agen.__anext__())
    try:
        await agen.__anext__()
    except StopAsyncIteration as stop:
        print("stop", stop.args)
    try:
        await agen.__anext__()
    except StopAsyncIteration as stop:
        print("stop again")


run(sending())


async def guarded():
    try:
        yield 1
        yield 2
    except ValueError as error:
        print("caught", error)
        yield "after"
    finally:
        await Later("closing")
        print("finally")


async def throwing():
    agen = guarded()
    print(await agen.__anext__())
    print(await agen.athrow(ValueError("x")))
    await agen.aclose()
    await agen.aclose()
    agen = guarded()
    print(await agen.__anext__())
    try:
        await agen.athrow(KeyError("k"))
    except KeyError as error:
        print("out", repr(error))
    agen = guarded()
    await agen.aclose()
    try:
        await agen.__anext__()
    except StopAsyncIteration:
        print("closed before start")
    agen = guarded()
    await agen.__anext__()
    await agen.aclose()
    try:
        await agen.__anext__()
    except StopAsyncIteration:
        print("closed")


run(throwing())


async def stubborn():
    try:
        yield 1
    except GeneratorExit:
        print("ignoring")
        yield 2


async def errors():
    agen = stubborn()
    await agen.__anext__()
    try:
        await agen.aclose()
    except RuntimeError as error:
        print(error)

    async def raises(error):
        yield 1
        raise error

    for error in (StopIteration(5), StopAsyncIteration(6), ValueError(7)):
        agen = raises(error)
        await agen.__anext__()
        try:
            await agen.__anext__()
        except Exception as caught:
            print(repr(caught), repr(caught.__cause__))
    step = raises(ValueError()).__anext__()
    print(await step)
    try:
        await step
    except RuntimeError as error:
        print(error)
    step = raises(ValueError()).aclose()
    print(await step)
    try:
        await step
    except RuntimeError as error:
        print(error)


run(errors())


class Tree:
    def __init__(self, value, *children):
        self.value = value
        self.children = children

    async def walk(self, depth=0):
        yield depth, self.value
        for child in self.children:
            async for item in child.walk(depth + 1):
                yield item

    @classmethod
    async def make(cls, *values):
        for value in values:
            yield cls(value).value

    @staticmethod
    async def fixed():
        yield "fixed"


async def tree():
    root = Tree("root", Tree("a", Tree("b")), Tree("c"))
    async for item in root.walk():
        print(item)
    async for item in Tree.make(1, 2):
        print(item)
    async for item in Tree.fixed():
        print(item)


run(tree())


async def sleeper(n):
    for i in range(n):
        await asyncio.sleep(0)
        yield i


async def main():
    total = 0
    async for i in sleeper(5):
        total += i
    print("total", total)
    results = await asyncio.gather(*(one(k) for k in range(3)))
    print(results)


async def one(k):
    out = []
    async for i in sleeper(k):
        out.append(i)
    return out


asyncio.run(main())


class Value:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("del", self.name)


async def closing(name):
    kept = Value(name + " local")
    try:
        yield Value(name + " yielded")
    finally:
        print(name, "finally")


async def asend_and_drop():
    agen = closing("asend")
    await agen.asend(None)
    print("end of asend")


async def early():
    async for x in closing("early"):
        break
    print("end of early")


run(asend_and_drop())
print("after")
run(early())
print("after")
gc.collect()
print("collected")


async def step():
    agen = closing("step")
    s = agen.asend(None)
    try:
        s.send(None)
    except StopIteration as stop:
        print("got", stop.value.name)
    s = None
    print("dropping agen")
    agen = None
    print("dropped agen")


run(step())
gc.collect()
