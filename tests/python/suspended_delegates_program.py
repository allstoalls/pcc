"""What a generator, coroutine or async generator waits for, and whose frame a
frame object is. Compared with CPython."""

import re
import sys
import types
import weakref


def show(label, *values):
    print(label, *(re.sub(r"0x[0-9a-f]+", "0x", str(value)).replace(__file__, "FILE") for value in values))


def owner():
    """The generator of the caller's frame, and of the frame that called it."""
    frame = sys._getframe(1)
    return frame.f_generator, frame.f_back.f_generator


# --- generators ---------------------------------------------------------------
def leaf():
    got = yield "leaf"
    show("leaf got", got)
    return "returned"


def middle():
    yield "before"
    result = yield from leaf()
    show("middle got", result)
    yield from iter((1, 2))


def generators():
    outer = middle()
    show("new", outer.gi_yieldfrom, outer.gi_frame.f_generator is outer)
    show("first", next(outer), outer.gi_yieldfrom)
    show("second", next(outer), type(outer.gi_yieldfrom).__name__, outer.gi_yieldfrom.gi_code.co_name)
    show("inner", outer.gi_yieldfrom.gi_yieldfrom, outer.gi_yieldfrom is outer.gi_yieldfrom)
    show("lines", outer.gi_frame.f_lineno, outer.gi_yieldfrom.gi_frame.f_lineno)
    show("tuple", outer.send("value"), type(outer.gi_yieldfrom).__name__)
    show("rest", list(outer), outer.gi_yieldfrom, outer.gi_frame)


def watches_itself():
    me, caller = owner()
    yield me, caller
    yield me.gi_running, me.gi_yieldfrom, me.gi_frame.f_lineno, me.gi_frame.f_generator is me


def own_frames():
    watcher = watches_itself()
    me, caller = next(watcher)
    show("own", me is watcher, caller)
    show("running", next(watcher))
    show("function", owner(), sys._getframe().f_generator)
    expression = (owner()[0] for _ in range(1))
    show("expression", next(expression) is expression)


# --- coroutines ---------------------------------------------------------------
class Waits:
    def __await__(self):
        yield "waits"
        return 5


class Iterator:
    def __init__(self):
        self.left = 2

    def __await__(self):
        return self

    def __iter__(self):
        return self

    def __next__(self):
        self.left -= 1
        if self.left < 0:
            raise StopIteration("done")
        return self.left


@types.coroutine
def old_style():
    yield "old"


async def first():
    show("awaited object", await Waits())
    show("awaited iterator", await Iterator())
    await old_style()


async def second():
    await first()


def coroutines():
    coro = second()
    show("coroutine", coro, coro.cr_await, coro.cr_frame.f_generator is coro)
    show("step", coro.send(None))
    inner = coro.cr_await
    show("awaits", inner, inner.cr_code.co_name, inner.cr_frame.f_lineno, inner.cr_frame.f_generator is inner)
    show("awaits object", type(inner.cr_await).__name__, inner.cr_await.gi_code.co_qualname)
    show("step", coro.send(None), type(inner.cr_await).__name__, inner.cr_await.left)
    show("step", coro.send(None))
    show("step", coro.send(None), inner.cr_await)
    show("old", inner.cr_await.gi_yieldfrom, inner.cr_await.gi_frame.f_code.co_name)
    try:
        coro.send(None)
    except StopIteration as stop:
        show("end", stop.value, coro.cr_await, coro.cr_frame, inner.cr_await)
    unused = second()
    unused.close()
    show("closed", unused.cr_await, unused.cr_frame)


async def looks_at_itself():
    me, caller = owner()
    show("self", me, caller, me.cr_running, me.cr_await)
    show("own frame", me.cr_frame.f_lineno, me.cr_frame.f_generator is me)
    frame = sys._getframe()
    names = []
    while frame is not None:
        names.append((frame.f_code.co_name, type(frame.f_generator).__name__))
        frame = frame.f_back
    show("frames", names[:3])


async def calls_it():
    await looks_at_itself()


def run(coro):
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


# --- async generators ---------------------------------------------------------
async def numbers():
    me, caller = owner()
    show("async generator", me, type(caller).__name__, me.ag_running, me.ag_await)
    show("its frame", me.ag_frame.f_lineno, me.ag_frame.f_generator is me)
    await old_style()
    sent = yield 1
    yield 2 if sent is None else sent


async def reads():
    async for number in numbers():
        show("number", number)


def check_layout(obj):
    show("dict", type(obj).__name__, hasattr(obj, "__dict__"))
    try:
        obj.extra = 1
    except AttributeError:
        show("fixed layout")
    try:
        show("weakref", weakref.ref(obj)() is obj)
    except TypeError:
        show("no weakref")


def async_generators():
    made = numbers()
    check_layout(made)
    show("made", made.ag_await, made.ag_frame.f_generator is made)
    step = made.__anext__()
    check_layout(step)
    show("step", step.send(None))
    show("waits", made.ag_await, made.ag_frame.f_lineno, made.ag_frame.f_generator is made)
    try:
        step.send(None)
    except StopIteration as stop:
        show("value", stop.value, made.ag_await, made.ag_frame.f_generator is made)
    try:
        step.throw(None)
    except RuntimeError as error:
        show("reuse", error)
    try:
        next(made.asend(42))
    except StopIteration as stop:
        show("sent", stop.value)
    close = made.aclose()
    check_layout(close)
    run(close)
    show("closed", made.ag_await, made.ag_frame)
    coro = reads()
    coro.send(None)
    show("reader", type(coro.cr_await).__name__)
    run(coro)


# --- frames -------------------------------------------------------------------
class Holder:
    def method(self):
        return sys._getframe()


def frames():
    show("frame", sys._getframe(), Holder().method())
    frame = sys._getframe()
    show("print", str(frame) == repr(frame))
    show("names", "f_generator" in dir(sys._getframe()), "cr_await" in dir(types.CoroutineType),
         "gi_yieldfrom" in dir(types.GeneratorType), "ag_await" in dir(types.AsyncGeneratorType))
    try:
        next(raises())
    except ValueError as error:
        trace = error.__traceback__
        show("traceback", trace.tb_frame.f_generator, trace.tb_next.tb_frame.f_code.co_name)


def raises():
    raise ValueError("no")
    yield


generators()
own_frames()
coroutines()
run(calls_it())
async_generators()
frames()
