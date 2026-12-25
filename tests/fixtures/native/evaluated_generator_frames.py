"""Frames of source whose generators and coroutines wait for one another:
f_back passes through ``yield from`` and ``await``, and f_generator is the generator."""
import sys
SOURCE = '''
import sys, types

def names(frame=None, stop="top"):
    frame = frame or sys._getframe(1)
    found = []
    while frame is not None:
        found.append(frame.f_code.co_name + ":" + str(frame.f_lineno))
        if frame.f_code.co_name == stop:
            break
        frame = frame.f_back
    return found

class Tree:
    def __init__(self, value, *children):
        self.value, self.children = value, children
    def __iter__(self):
        yield self.value, names()
        for child in self.children:
            yield from child

def leaf(n):
    got = yield names()
    yield got, names(sys._getframe()), [sys._getframe(i).f_code.co_name for i in range(3)]
    return n

def middle(n):
    result = yield from leaf(n)
    yield "middle", result, names()
    try:
        1 / 0
    except ZeroDivisionError:
        yield from leaf("handled")

def outer():
    yield from middle(5)
    yield from [1, 2]
    yield from Tree("root", Tree("a", Tree("b")), Tree("c"))
    yield from middle(6)

def top():
    generator = outer()
    print(generator.gi_yieldfrom)
    for item in generator:
        print(item)
    generator = outer()
    next(generator)
    print(generator.gi_yieldfrom.__name__, generator.gi_yieldfrom.gi_yieldfrom.__name__)
    print(generator.send("sent"))
    print(names(None))
    return generator

rest = top()

# What a frame knows of its generator.
def show():
    frame = sys._getframe()
    yield frame.f_generator, frame
    yield frame.f_generator
generator = show()
found, frame = next(generator)
print(found is generator, frame.f_generator is generator, frame.f_back, frame.f_generator.__name__)
print(next(generator) is generator, sys._getframe().f_generator)
del generator, found
print(frame.f_generator)

@types.coroutine
def pause(value):
    got = yield value, names()
    return got

class Future:
    def __await__(self):
        got = yield names()
        return got

async def inner(n):
    first = await pause(n)
    second = await Future()
    return first, second, names()

async def many():
    yield names()
    await pause("many")
    yield names()

async def main():
    print(await inner(3))
    async for item in many():
        print(item)
    print([item async for item in many()])
    generator = many()
    print(await generator.asend(None))
    await generator.aclose()
    frame = sys._getframe()
    return frame.f_generator

def top():
    coroutine = main()
    value = None
    try:
        while True:
            value = coroutine.send(value and len(value))
            print(value)
    except StopIteration as end:
        print(end.value is coroutine)
top()

# After an error the frames of its traceback keep their callers.
def broken():
    yield 1
    raise ValueError("broken")
def passing():
    yield from broken()
def caller():
    for item in passing():
        pass
def back(frame):
    return None if frame.f_back is None else frame.f_back.f_code.co_name
try:
    caller()
except ValueError as error:
    trace = error.__traceback__
    while trace:
        print(trace.tb_frame.f_code.co_name, trace.tb_lineno, back(trace.tb_frame))
        trace = trace.tb_next

generator = passing()
next(generator)
try:
    generator.throw(KeyError("thrown"))
except KeyError as error:
    trace = error.__traceback__
    while trace:
        print(trace.tb_frame.f_code.co_name, trace.tb_lineno, back(trace.tb_frame))
        trace = trace.tb_next

# A generator that two wait for, one after the other.
shared = leaf("shared")
def waits(name):
    print(name, (yield from shared))
one, two = waits("one"), waits("two")
def top():
    print(next(one))
    print(next(one))
    try:
        print(next(two))
    except StopIteration:
        print("done")
    for generator in one, two:
        try:
            next(generator)
        except StopIteration:
            pass
top()

class Odd:
    def __iter__(self):
        return Bare()
class Bare:
    def __init__(self):
        self.left = 2
    def __next__(self):
        self.left -= 1
        if self.left < 0:
            raise StopIteration("bare")
        return self.left
def odd():
    print((yield from Odd()))
print(list(odd()))
for wrong in 5, None:
    def bad():
        yield from wrong
    try:
        list(bad())
    except TypeError as error:
        print(error)
    async def bad():
        await wrong
    try:
        bad().send(None)
    except TypeError as error:
        print(error)

# Two frames that want the same generator: the second one cannot have it.
def again():
    def second():
        yield from busy
    try:
        next(second())
    except ValueError as error:
        print(error)
    yield names()
def first():
    yield from busy
def top():
    print(next(first()))
busy = again()
top()
'''
exec(compile(SOURCE, "source", "exec"), {"__name__": "source"})
