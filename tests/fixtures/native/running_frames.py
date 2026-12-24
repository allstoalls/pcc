"""gi_frame, cr_frame and ag_frame of what another thread runs."""

import threading

started = threading.Event()
finish = threading.Event()


def wait():
    started.set()
    finish.wait()


def numbers():
    yield 1
    wait()
    yield 2


async def work():
    wait()


async def items():
    wait()
    yield 3


def looks(thing, prefix, step):
    started.clear()
    finish.clear()
    thread = threading.Thread(target=step)
    thread.start()
    started.wait()
    frame = getattr(thing, prefix + "_frame")
    print(getattr(thing, prefix + "_running"), type(frame).__name__, frame.f_code.co_name,
          frame.f_generator is thing, frame.f_lineno >= frame.f_code.co_firstlineno)
    finish.set()
    thread.join()


def finished(step):
    try:
        step()
    except StopIteration:
        pass


generator = numbers()
print(next(generator))
looks(generator, "gi", lambda: next(generator))
print(generator.gi_frame.f_lineno - generator.gi_code.co_firstlineno)
coroutine = work()
looks(coroutine, "cr", lambda: finished(lambda: coroutine.send(None)))
print(coroutine.cr_frame)
asynchronous = items()
looks(asynchronous, "ag", lambda: finished(lambda: asynchronous.asend(None).send(None)))
