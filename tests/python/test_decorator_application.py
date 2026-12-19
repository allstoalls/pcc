"""Decorators run once, at definition, and decorator factories are accepted.

A call to a decorated module function rebuilt the decorated object at every
call site execution, so each decorator ran once per call (a recording
decorator saw ['f', 'f', 'f', 'f'] for one definition and three calls) and a
stateful decorator started from fresh state each time. A decorator written as
a call to a module function (``@tag("b")``) was refused at compile time.

A nested def is hoisted to module scope, and its decorators stayed on the
hoisted function: a decorator naming an enclosing local was refused, and a
module-level decorator never ran. The enclosing scope now evaluates them
before the defaults and applies them each time the def executes.

An imported or builtin decorator on a nested def (@unittest.skip(...),
@functools.partial(...), @staticmethod) was still left on the hoisted
function and refused there, which stopped whole CPython Lib/test modules
from compiling. It now applies where the def executes too; only the decorators
function declaration lowers itself (C-ABI exports and the compiled no-ops
such as pytest.fixture) stay on the hoisted function.

The name of a decorated module function, read as a value (``h = sq``,
``sq.tag``, ``fib.cache_info()``), still gave the undecorated function, and
functools.lru_cache and functools.cache were compiled as no-ops on functions,
nested defs and methods alike: only a module function with a return
annotation got a private unbounded cache, and cache_info() was missing.
functools.wraps was a no-op on functions too, so a wrapper kept its own name
and had no __wrapped__. They now apply like any decorator, and the name reads
its binding.
"""

from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''
applied = []


def record(fn):
    applied.append(fn.__name__)
    def wrapper(*args):
        return fn(*args) + 1
    return wrapper


def tag(label):
    applied.append("factory " + label)
    def deco(fn):
        def wrapper(*args, **kwargs):
            return "<" + label + ">" + fn(*args, **kwargs) + "</" + label + ">"
        return wrapper
    return deco


def counted(fn):
    state = {"calls": 0}
    def wrapper(x):
        state["calls"] += 1
        return (fn(x), state["calls"])
    return wrapper


@record
def double(x):
    return x * 2


@tag("b")
@tag("i")
def greet(name, punct="!"):
    return "hi " + name + punct


@counted
def square(x):
    return x * x


def main() -> None:
    print(double(1), double(2), double(3))
    print(greet("pcc"), greet("you", punct="?"))
    print(square(2), square(3), square(4))
    print(applied)


main()
'''


_NESTED_PROGRAM = '''
events = []


def register(function):
    events.append("register " + function.__name__)
    return function


def tagged(label):
    events.append("factory " + label)
    def apply(function):
        events.append("apply " + label + " " + function.__name__)
        return function
    return apply


def note(label):
    events.append("default " + label)
    return label


def build(tag):
    def mark(function):
        events.append("mark " + tag)
        def wrapper(*args):
            return function(*args) + "|" + tag
        return wrapper

    @mark
    @tagged(tag)
    def inner(value=note(tag)):
        return value

    @register
    def plain():
        return tag

    return inner, plain


def failing(error):
    def reject(function):
        events.append("reject " + function.__name__)
        raise error

    @reject
    def never(value=note("never")):
        return value
    return never


def main() -> None:
    first, first_plain = build("a")
    second, second_plain = build("b")
    print(first(), first("x"), second(), first_plain(), second_plain())
    print(first is second, first.__name__, first_plain.__name__)
    try:
        failing(ValueError("rejected"))
    except ValueError as caught:
        print("caught", caught)
    print(events)


main()
'''


_IMPORTED_NESTED_PROGRAM = '''
import functools
import unittest

events = []


def tag(label, function):
    def tagged(*args):
        return label + ":" + function(*args)
    return tagged


def build(label):
    @staticmethod
    def plain():
        return "static " + label

    @property
    def prop(self):
        return "property " + label

    @functools.partial(tag, "partial " + label)
    def tagged():
        return "body"

    @unittest.skip("nested " + label)
    def skipped():
        events.append("ran " + label)

    return plain, prop, tagged, skipped


def main() -> None:
    plain, prop, tagged, skipped = build("a")
    print(type(plain).__name__, plain())
    print(type(prop).__name__, prop.fget(None))
    print(tagged())
    print(skipped.__unittest_skip__, skipped.__unittest_skip_why__)
    try:
        skipped()
    except unittest.SkipTest as caught:
        print("skip", caught)
    print(events)
    second = build("b")
    print(second[0](), second[2](), second[0] is plain)


main()
'''


_DECORATED_VALUE_PROGRAM = '''import functools
from functools import cache, lru_cache

calls = []


def deco(f):
    def w(x):
        return f(x) + 100
    w.tag = "wrapped"
    return w


@deco
def sq(x):
    return x * x


h = sq
print(sq(3), h(3), sq.tag, h is sq)


@functools.lru_cache(maxsize=None)
def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)


@lru_cache
def double(x: int) -> int:
    calls.append(x)
    return 2 * x


@cache
def triple(x):
    calls.append(-x)
    return 3 * x


print(fib(20), fib.cache_info())
print(double(3), double(3), double(4), double.cache_info())
print(triple(2), triple(2), triple.cache_info(), calls)
info = fib.cache_info()
print(info.hits, info.misses, info.maxsize, info.currsize, tuple(info), isinstance(info, tuple))
fib.cache_clear()
print(fib.cache_info(), double.cache_parameters())
f = fib
print(f(10), fib.cache_info(), f is fib)


def outer():
    seen = []

    @lru_cache(maxsize=None)
    def walk(n: int) -> int:
        seen.append(n)
        return n if n < 2 else walk(n - 1) + walk(n - 2)

    print(walk(25), len(seen), walk.cache_info())


outer()


class K:
    def __init__(self):
        self.computed = []

    @functools.lru_cache(maxsize=None)
    def sq(self, x: int) -> int:
        self.computed.append(x)
        return x * x

    @cache
    def neg(self, x):
        self.computed.append(-x)
        return -x


k = K()
print(k.sq(4), k.sq(4), k.neg(1), k.neg(1), k.computed, K.sq.cache_info())


def logged(fn):
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        calls.append(fn.__name__)
        return fn(*args, **kwargs)
    return inner


@logged
def halve(x: int) -> float:
    """Half of x."""
    return x / 2


def nested_wraps():
    @logged
    def third(x):
        return x / 3
    return third


print(halve.__name__, halve.__doc__, halve.__wrapped__.__name__, halve(5), calls[-1])
print(nested_wraps().__name__, nested_wraps()(6))
'''


_SINGLEDISPATCH_PROGRAM = """\
from functools import singledispatch, singledispatchmethod


@singledispatch
def show(x):
    return "object " + repr(x)


@show.register(int)
def _(x):
    return "int " + str(x)


@show.register
def _(x: str):
    return "str " + x


def _sized(x):
    return "list of " + str(len(x))


show.register(list, _sized)


class Base:
    pass


class Child(Base):
    pass


@show.register(Base)
def _(x):
    return "base " + type(x).__name__


@singledispatch
def f(x):
    return x + 1


class Shape:
    @singledispatchmethod
    def area(self, arg):
        return "shape " + repr(arg)

    @area.register(int)
    def _(self, arg):
        return "shape int " + str(arg * 2)


def main() -> None:
    print(f(1))
    print(show(1))
    print(show("a"))
    print(show([1, 2]))
    print(show(2.5))
    print(show(Child()))
    print(show(True))
    print(show.dispatch(bool) is show.dispatch(int))
    print(sorted(t.__name__ for t in show.registry))
    print(show.__name__)
    try:
        show()
    except TypeError as exc:
        print(exc)
    s = Shape()
    print(s.area(3))
    print(s.area("x"))


if __name__ == "__main__":
    main()
"""


def _assert_native_matches_cpython(program, name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    output = tmp_path / name
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    for gc in (0,):
        ran = subprocess.run(
            [str(output)], capture_output=True, text=True, timeout=60,
            env=dict(os.environ, PCC_GC_BACKEND=str(gc)),
        )
        assert ran.returncode == 0, f"GC{gc}: {ran.stdout}{ran.stderr}"
        assert ran.stdout == expected.stdout, f"GC{gc}: {ran.stdout}"


def test_contextmanager_factory_is_a_decorated_export(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    """https://docs.python.org/3/library/contextlib.html#contextlib.contextmanager"""
    (tmp_path / "managed_values.py").write_text('''from contextlib import contextmanager

@contextmanager
def collect(ignore=False):
    items = []
    try:
        yield items
    except KeyError:
        if not ignore:
            raise
        items.append("caught")
    finally:
        items.append("released")

def inside():
    with collect() as items:
        items.append("local")
    return items
''', encoding="utf-8")
    program = '''from contextlib import contextmanager
from managed_values import collect, inside
import managed_values

def nested(value):
    decorator = contextmanager
    assert decorator is contextmanager
    @contextmanager
    def manager():
        yield value
    return manager

def main():
    print(inside(), collect is managed_values.collect)
    with collect(ignore=True) as errors:
        errors.append("exception")
        raise KeyError("ignored")
    print(errors)
    factory = managed_values.collect
    manager = factory(ignore=False)
    with manager as values:
        values.append(42)
    print(values, factory.__name__, factory.__wrapped__.__name__)
    first = nested(1)
    second = nested(2)
    with first() as one, second() as two:
        print(one, two)

main()
'''
    _assert_native_matches_cpython(
        program, "imported_context", tmp_path, pcc_runtime_archive, python_program_compiler,
    )


def test_decorators_run_once_and_factories_apply(tmp_path, pcc_runtime_archive, python_program_compiler):
    _assert_native_matches_cpython(
        _PROGRAM, "decorators", tmp_path, pcc_runtime_archive, python_program_compiler,
    )


def test_nested_decorators_apply_where_the_def_executes(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    _assert_native_matches_cpython(
        _NESTED_PROGRAM, "nested_decorators", tmp_path, pcc_runtime_archive,
        python_program_compiler,
    )


def test_nested_imported_decorators_apply_where_the_def_executes(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    _assert_native_matches_cpython(
        _IMPORTED_NESTED_PROGRAM, "nested_imported_decorators", tmp_path,
        pcc_runtime_archive, python_program_compiler,
    )


def test_decorated_module_functions_are_their_binding_and_functools_caches_apply(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    _assert_native_matches_cpython(
        _DECORATED_VALUE_PROGRAM, "decorated_values", tmp_path,
        pcc_runtime_archive, python_program_compiler,
    )


def test_singledispatch_registers_by_class_annotation_and_mro(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    # @show.register(int) and @show.register read the decorated binding of
    # show; the annotation form reads the new function's __annotations__.
    _assert_native_matches_cpython(
        _SINGLEDISPATCH_PROGRAM, "singledispatch", tmp_path, pcc_runtime_archive,
        python_program_compiler,
    )
