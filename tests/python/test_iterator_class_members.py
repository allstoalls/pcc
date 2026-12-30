"""The classes of iterators, generators and coroutines have the methods that
step them, and ``coroutine.__await__`` gives a wrapper that is an iterator.
"""

import os
import subprocess
import sys


PROGRAM = r'''
import collections.abc
import inspect


async def child(n):
    return n * 2


class Pause:
    def __await__(self):
        got = yield "pause"
        return got


async def waits(tag):
    got = await Pause()
    return tag, got


class Delegate:
    def __init__(self, tag):
        self.tag = tag

    def __await__(self):
        return waits(self.tag).__await__()


async def main():
    a = await Delegate("a")
    b = await child(4)
    return a, b


def show(label, f):
    try:
        print(label, f())
    except BaseException as error:
        print(label, type(error).__name__, error)


coro = waits("w")
w = coro.__await__()
print(type(w).__name__, type(coro).__name__, iter(w) is w, hasattr(coro, "__await__"), callable(coro.__await__))
print(isinstance(coro, collections.abc.Awaitable), isinstance(w, collections.abc.Iterator), inspect.isawaitable(coro))
print(next(w), coro.cr_running, inspect.getcoroutinestate(coro))
show("send", lambda: w.send("x"))
show("again", lambda: next(w))
w = waits("t").__await__()
next(w)
show("throw", lambda: w.throw(KeyError("k")))
w = waits("c").__await__()
next(w)
show("close", lambda: w.close())
show("closed", lambda: next(w))
m = main()
print(m.send(None))
try:
    m.send("sent")
except StopIteration as stop:
    print("main", stop.value)


def through():
    value = yield from waits("y").__await__()
    print("through", value)


g = through()
print(next(g))
show("end", lambda: g.send(5))
print([name for name in ("send", "throw", "close", "__next__", "__iter__", "__del__") if hasattr(type(w), name)])
show("bad", lambda: type(w)())
unused = waits("n")
show("iter", lambda: iter(unused))
unused.close()
print(type(coro).__await__(waits("u")).send(None))
def gen():
    yield 1
print(hasattr(gen(), "__await__"))


abc = collections.abc


async def co():
    return 1


async def agen():
    yield 1


c, g, a = co(), gen(), agen()
w = co().__await__()
for name, value in (("coroutine", c), ("generator", g), ("async_generator", a), ("wrapper", w), ("map", map(str, [1])),
                    ("filter", filter(None, [1])), ("zip", zip([1])), ("enumerate", enumerate([1])),
                    ("reversed", reversed([1])), ("range", iter(range(2))), ("list", iter([1])), ("dict", iter({1: 2})),
                    ("callable", iter(int, 0)), ("str", iter("a")), ("set", iter({1})), ("tuple", iter((1,)))):
    kind = type(value)
    names = [n for n in ("__iter__", "__next__", "__await__", "__aiter__", "__anext__", "send", "throw", "close", "asend")
             if hasattr(kind, n)]
    print(name, names == [n for n in names if hasattr(value, n)], names,
          [k.__name__ for k in (abc.Iterable, abc.Iterator, abc.Awaitable, abc.Coroutine, abc.Generator, abc.AsyncIterator)
           if isinstance(value, k)])
w.close()
print(type(g).send(g, None), type(c).__name__, type(map(str, [1])).__next__(map(str, [5])))
print(next(type(iter([1])).__iter__(iter([3]))))
try:
    type(c).send(c, None)
except StopIteration as stop:
    print(stop.value)
try:
    type(g).send(5, None)
except TypeError as error:
    print(error)
try:
    map.__next__(iter([1]))
except TypeError as error:
    print(error)
c.close()
'''


def test_iterator_class_members_match_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "program.py", tmp_path / "program.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, "")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                                env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, ""), values
        assert native.stdout.splitlines() == expected.stdout.splitlines(), values
