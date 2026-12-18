"""Decorated dunder methods and class-body-bound __init__ match CPython.

A decorator on a method is applied when the class is created and binds the
result to the name; pcc refused any general decorator on a dunder method
("Layer 1 does not handle decorator 'cython.locals' on method
CCodeWriter.__init__", in Cython's Code.py). A dunder method is now split
like any other, so the class binds __init__, __eq__ or __len__ as an
attribute. Construction then calls the bound __init__ through the class,
as it must for __init__ = _init in a class body too: Box() with no
arguments never ran such an __init__. Each program prints the same in
CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'assigned_dunders': r'''
def _init(self, x):
    self.x = x


def _eq(self, other):
    return isinstance(other, Box) and self.x == other.x


def _repr(self):
    return "Box(%r)" % (self.x,)


class Box:
    __init__ = _init
    __eq__ = _eq
    __repr__ = _repr
    __hash__ = None


b = Box(3)
print(b, b == Box(3), b == Box(4), Box.__hash__)
''',
    'assigned_init_without_arguments': r'''
def _init(self, x=None):
    self.x = 5 if x is None else x


class Box:
    __init__ = _init

    def get(self):
        return self.x


print(Box().get(), Box(3).get())
''',
    'decorated_dunders': r'''
import functools


def locals(**arg_types):
    return lambda fn: fn


calls = []


def logged(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        calls.append(fn.__name__)
        return fn(*args, **kwargs)
    return wrapper


class Writer:
    @locals(create_from='Writer')
    def __init__(self, create_from=None, buffer=None):
        if buffer is None:
            buffer = []
        self.buffer = buffer
        self.level = 0 if create_from is None else create_from.level + 1

    def put(self, text):
        self.buffer.append("  " * self.level + text)
        return self

    @logged
    def __eq__(self, other):
        return isinstance(other, Writer) and self.buffer == other.buffer

    __hash__ = None

    @logged
    def __len__(self):
        return len(self.buffer)

    @logged
    def __repr__(self):
        return "Writer(%d)" % self.level


class Sub(Writer):
    def __init__(self, create_from=None):
        super().__init__(create_from)
        self.sub = True


w = Writer()
w.put("a").put("b")
inner = Writer(w, w.buffer)
inner.put("c")
s = Sub(inner)
s.put("d")
print(w.buffer, s.buffer, s.level, s.sub)
print(w == inner, w == s, len(w), len(s), repr(inner), str(s))
print(calls, Writer.__init__.__name__, Writer.__eq__.__name__, Writer.__eq__.__wrapped__.__name__)
''',
}


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_class_bound_dunders_match_cpython(tmp_path, name):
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
