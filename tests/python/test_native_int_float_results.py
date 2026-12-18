"""int() and float() return exact numbers of their own.

Language Reference 3.3.8 and the built-in functions ``int`` and ``float``: the
result is an exact int or float also when the argument is a bool or an
instance of a subclass, and a class converts through ``__int__`` or
``__index__``. A value that ``isinstance`` narrowed to int or float takes the
same path, so the result must be a reference of its own: a borrowed one was
released twice and crashed. The programs print the same in CPython and
compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_NARROWED = '''\
class N(int): pass
class F(float): pass
def exact(x):
    if isinstance(x, int):
        return int(x)
    if isinstance(x, float):
        return float(x)
    return x
def group(index, names):
    """Narrowed to int, then used after the caller's reference is gone."""
    if not isinstance(index, int):
        index = names[index]
    return int(index)
def churn(n):
    kept = []
    for i in range(n):
        kept.append(exact((1 << 70) + i)); kept.append(exact(i + 0.5)); kept.append(group("k", {"k": (1 << 80) + i}))
        if len(kept) > 30: del kept[:20]
    return kept[-3:]
print([(v, type(v).__name__) for v in map(exact, (True, N(5), N(1 << 70), 1 << 70, 3, F(2.5), 2.5, "s", None))])
print(group("k", {"k": N(4)}), group(1 << 90, {}), churn(2000))
big = 1 << 70
same = int(big)
del big
print(same, int(same) is same or int(same) == same)
'''

_CONVERSIONS = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
class I(D):
    def __int__(self): return self.v
class X(D):
    def __index__(self): return self.v
class B(D):
    def __int__(self): return "s"
def a(): return int(I(3)), int(X(4)), int(I(2**70)), int(X(2**63))
def b(): return int(D(1))
def c(): return int(B(1))
class N(int): pass
class BN(D):
    def __int__(self): return N(7)
class BB(D):
    def __int__(self): return True
def c2(): return int(BN(1)), type(int(BN(1))) is int, type(int(BB(1))) is int, int(N(9)), type(int(N(9))) is int
def d(): x = I(5); return int(x) + 1
def e(): x = D(5); return int(x) + 1
for q in (a, b, c, c2, d, e):
    try: print(q.__name__, q())
    except Exception as x: print(q.__name__, type(x).__name__, x)
    print(D.live)
    D.live = 0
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


def test_narrowed_numbers_convert_to_exact_ones(tmp_path):
    expected, native = _native_output(tmp_path, "narrowed", _NARROWED)
    assert native == expected


def test_instances_convert_through_int_and_index(tmp_path):
    expected, native = _native_output(tmp_path, "conversions", _CONVERSIONS)
    assert native == expected
