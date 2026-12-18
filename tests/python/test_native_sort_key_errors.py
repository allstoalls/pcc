"""list.sort(key=...) reports a key's exception and keeps the list.

A key that raises, or keys that cannot be compared, leave ``list.sort`` with
that exception and the list with all of its items, as in CPython. The inline
evaluation of simple keys (attributes, items, negation, tuples) used to go on
with a missing key instead.
"""
from __future__ import annotations

import os
import subprocess
import sys

_SORT_KEYS = '''\
class D:
    live = 0
    def __init__(self, v): self.v = v; D.live += 1
    def __del__(self): D.live -= 1
    def __repr__(self): return "D(%r)" % (self.v,)
class O:
    def __init__(self): self.m = [D(1), D(2)]
def a():
    x = [D(1), D(2)]
    try: x.sort(key=lambda v: v.zz)
    finally: print(x)
def b():
    o = O()
    try: o.m.sort(key=lambda v: v.zz)
    finally: print(o.m)
def c(): return sorted([D(1), D(2)], key=lambda v: v.zz)
def d():
    x = [[1], []]
    try: x.sort(key=lambda v: v[0])
    finally: print(x)
def e():
    x = [1, 0]
    try: x.sort(key=lambda v: 1 // v)
    finally: print(x)
def f(): return max([D(1), D(2)], key=lambda v: v.zz)
def g():
    x = [D(1), D("a"), D(0)]
    try: x.sort(key=lambda v: v.v)
    finally: print(x)
def h():
    x = [D(1), D(2), D(0)]; x.sort(key=lambda v: -v.v); y = x[:]; x.sort(key=lambda v: (v.v, v)); return y, x
def i():
    x = ["b", "A", "c"]; x.sort(key=str.lower); y = x[:]; x.sort(key=lambda v: v.upper(), reverse=True); return y, x
def j():
    x = [1, "a"]
    try: x.sort(key=len)
    finally: print(x)
def k():
    x = [[1, 2], [0], [5, 5, 5]]; x.sort(key=len); y = x[:]; x.sort(key=lambda v: sum(v)); z = x[:]; x.sort(key=lambda v: (-len(v), v[0])); return y, z, x
def l():
    x = [D("a"), D("b")]
    try: x.sort(key=lambda v: -v.v)
    finally: print(x)
def m():
    x = [3, 1, 2]; x.sort(key=lambda v: v); y = x[:]; x.sort(key=lambda v: v, reverse=True); return y, x
def n():
    x = [O(), O()]; x[1].m = D(0); x[0].m = D(9); x.sort(key=lambda v: v.m.v); return [q.m for q in x]
def o():
    x = [(1, D(2)), (1, D(1))]
    try: x.sort(key=lambda v: (v[0], v[1].q))
    finally: print(x)
def p():
    x = [(2, "b"), (1, "z"), (2, "a")]; x.sort(key=lambda v: (v[0], v[1])); y = x[:]; x.sort(key=lambda v: v[1], reverse=True); return y, x
F = (a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p)
for q in F:
    try: print(q.__name__, q())
    except Exception as x: print(q.__name__, type(x).__name__, x)
    print(D.live)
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


def test_sort_key_errors_match_cpython(tmp_path):
    expected, native = _native_output(tmp_path, "sort_keys", _SORT_KEYS)
    assert native == expected
