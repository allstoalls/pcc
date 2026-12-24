"""sys.set_asyncgen_hooks, and whose frame that of suspended source is."""
import asyncio
import sys
import threading


async def numbers():
    try:
        yield 1
        yield 2
    finally:
        print("cleaned up")


def step(awaitable):
    """What an awaitable that never waits returns."""
    try:
        awaitable.send(None)
    except StopIteration as stop:
        return stop.value


def first(generator):
    print("first", type(generator).__name__, generator.ag_code.co_name)


def last(generator):
    print("last", type(generator).__name__, generator.ag_code.co_name, generator.ag_running)
    step(generator.aclose())


def names():
    return [None if hook is None else hook.__name__ for hook in sys.get_asyncgen_hooks()]


def rejected(**hooks):
    try:
        sys.set_asyncgen_hooks(**hooks)
    except TypeError as error:
        print("rejected", error, names())


print(names(), sys.set_asyncgen_hooks(first), names())
sys.set_asyncgen_hooks(finalizer=last)
print(names())
rejected(firstiter=3)
rejected(finalizer=3)
rejected(firstiter=None, finalizer=3)

values = numbers()
print(step(values.__anext__()), step(values.__anext__()))
del values
values = numbers()
print("never started")
del values
values = numbers()
print(step(values.asend(None)))
step(values.aclose())
del values

sys.set_asyncgen_hooks(None)
print(names())
values = numbers()
print(step(values.__anext__()))
del values
sys.set_asyncgen_hooks(first, None)
print(names())
values = numbers()
print(step(values.__anext__()))
del values

thread = threading.Thread(target=lambda: print("thread", names()))
thread.start()
thread.join()


async def main():
    print("loop", names())
    values = numbers()
    print(await anext(values))


asyncio.run(main())
print("after", names())


def fails(generator):
    raise ValueError("no")


sys.set_asyncgen_hooks(firstiter=fails, finalizer=None)
values = numbers()
try:
    values.__anext__()
except ValueError as error:
    print("raised", error)
print(step(values.__anext__()))
sys.set_asyncgen_hooks(None, None)
del values

found = {}
exec('''
import types

@types.coroutine
def waits():
    yield 1

async def reads():
    await waits()
''', found)
reading = found["reads"]()
print(reading.cr_frame.f_generator is reading, reading.cr_await)
reading.send(None)
print(reading.cr_frame.f_generator is reading, reading.cr_frame.f_code.co_name)
reading.close()
