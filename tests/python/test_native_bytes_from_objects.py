"""bytes(x) and bytearray(x) of objects without a buffer.

CPython takes ``__bytes__`` (bytes only), then ``__index__`` as a count,
then the items of any iterable: range, iterators, generators, sets, dicts,
map and zip objects and classes with ``__iter__``. Anything else raises
"cannot convert 'float' object to bytes". bytearray.extend takes any
iterable of ints too. The program prints the same in CPython and compiled
with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
def t(f):
    try: print(repr(f()))
    except Exception as e: print(type(e).__name__, e)
class B:
    def __bytes__(self): return b"via-bytes"
class BadB:
    def __bytes__(self): return "no"
class I:
    def __index__(self): return 3
class It:
    def __iter__(self): return iter([7, 8])
class BI:
    def __bytes__(self): return b"b"
    def __iter__(self): return iter([1])
def gen():
    yield 65; yield 66
for make in (bytes, bytearray):
    print(make.__name__)
    for arg in (lambda: range(3), lambda: range(250, 256), lambda: iter(range(2)), lambda: {5}, lambda: {6: 7},
                lambda: gen(), lambda: B(), lambda: BadB(), lambda: I(), lambda: It(), lambda: BI(),
                lambda: "abc", lambda: 1.5, lambda: None, lambda: -1, lambda: 0, lambda: True,
                lambda: range(255, 257), lambda: iter([1, "x"]), lambda: iter([-1]), lambda: map(int, "12"),
                lambda: zip([1], [2]), lambda: reversed([3, 4]), lambda: (1, 2), lambda: [300], lambda: frozenset()):
        t(lambda: make(arg()))
x = bytearray(b"ab"); x.extend(range(3)); print(x)
x.extend(iter([9])); print(x)
for bad in (5, "s", 1.5):
    try: x.extend(bad)
    except TypeError as e: print("TypeError", e)
try: x.extend([256])
except ValueError as e: print("ValueError", e)
x.extend({7}); x.extend(i for i in [8]); x.extend(range(1)); print(x)
x += range(2) if False else b"z"; print(x)
'''


def test_bytes_from_objects_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "bytes_objects.py"
    binary = tmp_path / "bytes_objects.out"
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
