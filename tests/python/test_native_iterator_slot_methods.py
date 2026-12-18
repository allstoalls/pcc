"""__next__ and __iter__ of the native iterators and generators as values.

``it.__next__()``, ``n = it.__next__; n()``, ``getattr(it, "__next__")`` and
``hasattr`` work for every builtin iterator, generator and itertools object,
and a wrong argument count reports CPython's slot-wrapper message. The
program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
import itertools
def gen():
    x = yield 1
    print("got", x)
    yield 2
def t(f):
    try: print(repr(f()))
    except BaseException as e: print(type(e).__name__, e)
class C:
    def __iter__(self): return self
    def __next__(self): return 7
for mk in (lambda: iter([1, 2]), lambda: iter((1, 2)), lambda: iter("ab"), lambda: iter({1: 2}), lambda: iter({1}), lambda: iter(range(2)), lambda: iter(b"ab"), lambda: map(str, [1]), lambda: zip([1], [2]), lambda: enumerate([5]), lambda: reversed([1, 2]), lambda: filter(None, [0, 3]), gen, lambda: itertools.chain([1], [2]), lambda: iter(lambda: 3, 4), C, lambda: iter({1: 2}.items()), lambda: itertools.count(4), lambda: iter(bytearray(b"c")), lambda: itertools.islice([4], 1)):
    t(lambda: mk().__next__())
    def two():
        i = mk(); n = i.__next__; a = n(); return a, i.__iter__() is i, callable(n), n.__name__
    t(two)
    def dyn():
        i = mk(); return getattr(i, "__next__")(), hasattr(i, "__next__"), hasattr(i, "__iter__")
    t(dyn)
g = gen(); s = g.send; n = g.__next__
t(n); t(lambda: s(5)); t(n)
c = gen().close; t(c); th = gen().throw; t(lambda: th(ValueError("x")))
t(lambda: iter([]).__next__(1))
print(list(iter(iter([1, 2, 3]).__next__, 3)))
'''


def test_iterator_slot_methods_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "iterator_slots.py"
    binary = tmp_path / "iterator_slots.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout
