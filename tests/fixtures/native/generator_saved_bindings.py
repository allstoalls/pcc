"""Every kind of binding survives a suspension and a collection."""

import asyncio
import gc


def inner_def(n):
    def add(x, y=[n]):
        return x + y[0]
    yield 1
    gc.collect()
    yield add(2)


def inner_class(n):
    class Point:
        size = [n]

        def get(self):
            return self.size
    yield 1
    gc.collect()
    yield Point().get()


def inner_import():
    import math as m
    from math import floor, ceil as up
    yield 1
    gc.collect()
    yield m.sqrt(4.0), floor(2.5), up(2.5)


def inner_walrus(values):
    if (found := [v for v in values if v > 1]):
        yield 1
        gc.collect()
        yield found
    print([(last := [v]) for v in values])
    yield 2
    gc.collect()
    yield last


def listed(pair):
    [a, b] = pair
    yield a
    gc.collect()
    yield b


def lambda_after(n):
    f = lambda x: x + n
    yield 1
    gc.collect()
    yield f(3)


def handler():
    try:
        raise ValueError([1, 2])
    except ValueError as error:
        yield 1
        gc.collect()
        yield error.args


async def co(rows):
    for k, (a, *b) in rows:
        await asyncio.sleep(0)
        gc.collect()
        print(k, a, b)
    def g(x):
        return [x, k]
    await asyncio.sleep(0)
    gc.collect()
    return g(b)


def make(*items):
    return [list(items)]


print(list(inner_def(5)))
print(list(inner_class(5)))
print(list(inner_import()))
print(list(inner_walrus([1, 2, 3])))
print(list(listed([make(1), make(2)])))
print(list(lambda_after(4)))
print(list(handler()))
print(asyncio.run(co([(1, make(1, 2)), (2, (make(3), make(4)))])))
