"""Any decorator of a module-level def is applied when the def executes.

CPython evaluates each decorator expression top to bottom, creates the
function, applies the decorators bottom to top and binds the result. pcc
compiled that only for module functions, partial and functools factories and
attributes of decorated definitions; an attribute of another object such as
Cython's ``@cython.cfunc``, a callable instance or a class stopped compilation
with "Layer 1 does not handle decorators". Each program prints the same in
CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    "runtime_decorators": r'''
import functools

order = []


class Registry:
    def __init__(self):
        self.names = []

    def add(self, fn):
        self.names.append(fn.__name__)
        return fn


class _Identity:
    def __call__(self, fn):
        return fn


class Wrap:
    def __init__(self, fn):
        self.fn = fn

    def __call__(self, *args):
        return ("wrapped", self.fn(*args))


class Trace:
    def __init__(self, label):
        order.append("eval " + label)
        self.label = label

    def __call__(self, fn):
        order.append("apply " + self.label)
        fn.labels = getattr(fn, "labels", ()) + (self.label,)
        return fn


registry = Registry()
cfunc = _Identity()


@registry.add
def first(x):
    return x + 1


@cfunc
def second(x) -> tuple:
    return (x, x)


@Wrap
def third(x):
    return x * 3


@Trace("outer")
@Trace("inner")
def fourth():
    return "four"


@functools.singledispatch
def show(value):
    return "object " + repr(value)


@show.register(int)
def _(value):
    return "int " + str(value)


def use_all():
    return first(1), second(2), third(3), fourth(), show(4), show("s")


print(use_all())
print(registry.names, type(third).__name__, third.fn.__name__)
print(order, fourth.labels, fourth.__name__, second.__name__)
print(first(10), [f(1) for f in (first, second, third)])
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_module_decorators_match_cpython(tmp_path, name):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(_PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
