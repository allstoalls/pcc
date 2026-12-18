"""Slice assignment and deletion work for every type that has them.

Language Reference 7.2 and 7.5: ``x[i:j] = v`` and ``del x[i:j]`` pass one
slice object to the type. A list takes any iterable on the right, a class sees
the slice in ``__setitem__`` and ``__delitem__``, and every other type answers
with CPython's TypeError.
"""
from __future__ import annotations

import os
import subprocess
import sys

_LIST_SLICES = '''\
class Q:
    def __init__(self, n): self.n = n
    def __len__(self): return self.n
    def __getitem__(self, i):
        if i >= self.n: raise IndexError(i)
        return i * 10
class R:
    def __iter__(self): return iter((7, 8))
class Bad:
    def __iter__(self): raise ValueError("bad")
class Later:
    def __init__(self): self.i = 0
    def __iter__(self): return self
    def __next__(self):
        self.i += 1
        if self.i == 2: raise KeyError("later")
        return self.i
def gen():
    yield 1
    yield 2
def put(a, v, lo=1, hi=2, step=None):
    try:
        if step is None: a[lo:hi] = v
        else: a[lo:hi:step] = v
        print(a)
    except Exception as e:
        print(type(e).__name__, e, a)
class L(list): pass
for v in (Q(3), R(), Bad(), Later(), gen(), "ab", b"ab", {1: 2}, {3}, range(2), (5,), [6], 4, None, iter([1]), map(str, (1, 2)), L([9]), {1: 2}.items()):
    put([0, 0, 0], v)
for v in (Q(2), R(), "ab", range(2), 4, (1, 2), [1], Bad(), gen()):
    put([0, 0, 0, 0], v, 0, 4, 2)
a = [1, 2, 3]; a[1:1] = a; print(a)
class S:
    def __init__(self): self.data = [1, 2, 3]
    def __setitem__(self, i, v): self.data[i] = v
    def __delitem__(self, i): del self.data[i]
    def __getitem__(self, i): return self.data[i]
    def __len__(self): return len(self.data)
s = S(); s[0:1] = S(); print(s.data); del s[1:3]; print(s.data); s[-1] = 4; print(s.data, s[1:], s[0])
'''

_OTHER_TYPES = '''\
def t(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
def s(o): o[1:2] = 5
def d(o): del o[1:2]
def i(o): o[1] = 5
def e(o): del o[1]
class N: pass
for o in ((1, 2), "ab", 5, None, N(), b"ab", {1}, frozenset(), 1.5, range(3)):
    for f in (s, d, i, e): t(lambda: f(o))
x = {slice(1, 2): 7}; s(x); print(x); d(x); print(x); t(lambda: d(x))
'''


def _native_output(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_slice_assignment_matches_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "list_slices", _LIST_SLICES)
    assert native == expected


def test_types_without_slice_stores_match_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "other_types", _OTHER_TYPES)
    assert native == expected
