"""Definitions of one name in several branches: the executed one counts.

https://docs.python.org/3/reference/compound_stmts.html#function-definitions
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython


PROGRAM = '''
import os

kind = os.environ["KIND"]
if kind == "a":
    def f(): return "f a"
    def g(): yield "g a"
    async def h(): return "h a"
    async def k(): yield "k a"

    class C:
        def m(self): return "C a"
        async def n(self): return "n a"

    last = lambda: "l a"
else:
    def f(): return "f b"
    def g(): yield "g b"
    async def h(): return "h b"
    async def k(): yield "k b"

    class C:
        def m(self): return "C b"
        async def n(self): return "n b"

    last = lambda: "l b"


def run(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as end:
        return end.value


async def first(generator):
    async for value in generator:
        return value


print(f(), list(g()), run(h()), run(first(k())), C().m(), run(C().n()), last())


def inside(kind):
    if kind == "a":
        def g(): yield "g a"
        async def h(): return "h a"
        async def k(): yield "k a"
    else:
        def g(): yield "g b"
        async def h(): return "h b"
        async def k(): yield "k b"
    return list(g()), run(h()), run(first(k()))


print(inside(kind))


def g(): yield "g last"


async def h(): return "h last"


print(list(g()), run(h()))
'''


# ``register`` reads the annotation of the function that it gets.
DECORATED = '''
import contextlib
import functools
import traceback


@functools.singledispatch
def show(value):
    return "other", value


@show.register
def _(value: str) -> tuple:
    return "str", value


@show.register
def _(value: None) -> tuple:
    return "none", value


@show.register(int)
@contextlib.contextmanager
def _(value):
    yield "int", value


print(show("a"), show(None), show(1.5))
with show(7) as shown:
    print(shown)
try:
    show.register(5)
except TypeError:
    traceback.print_exc(limit=1, file=__import__("sys").stdout)
'''


@pytest.mark.parametrize("kind", ("a", "b"))
def test_the_executed_definition_counts(tmp_path, pcc_runtime_archive, python_program_compiler, kind):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive, {"KIND": kind})


def test_each_decorator_gets_its_definition_with_annotations(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert_same_as_cpython(tmp_path, {"main.py": DECORATED}, python_program_compiler, pcc_runtime_archive)
