"""A for loop that rebinds a parameter on some paths only.

``for s in d`` inside a branch rebinds the parameter ``s`` there; after the
branch ``s`` is the argument on one path and a loop item on the other. Both
must stay alive, and released once, whichever path ran. The program prints
the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_PROGRAM = '''\
# A parameter rebound by a for loop on only some paths.
import gc
class D:
    live = 0
    def __init__(self, n): self.n = n; D.live += 1
    def __del__(self): D.live -= 1
def branch(s, d):
    if s.n == 0:
        for s in d: pass
    return s.n
def twice(s, d):
    for s in d: pass
    if s.n == 1:
        for s in d: s = D(s.n + 1)
    return s.n
def empty(s, d, t):
    while t:
        t -= 1
        if t == 1:
            for s in d: break
    return s
def nested(s, d):
    try:
        for s in d:
            for s in d:
                if s.n == 2: raise ValueError(s.n)
    except ValueError as e:
        return s.n, str(e)
    return s.n, None
def rng(i, k):
    if k:
        for i in range(k): pass
    return i
def text(c, k):
    if k:
        for c in k: pass
    return c
def items(a, b, d):
    if d:
        for a, b in d.items(): pass
    return a, b
def comp(s, d):
    q = [s.n for s in d]
    return s.n, q
def gen(s, d):
    if d:
        for s in d: yield s.n
    yield s.n
def run():
    ds = [D(3), D(1)]
    out = [branch(D(0), ds), branch(D(7), ds), branch(D(0), []), twice(D(9), ds), twice(D(9), [])]
    out += [empty(D(5), ds, 3).n, empty(D(5), ds, 1).n, empty(D(5), [], 3).n]
    out += [nested(D(4), ds), nested(D(4), ds + [D(2)]), nested(D(4), [])]
    out += [rng("x", 0), rng("x", 3), rng(8, 2), text("q", ""), text("q", "abc"), text(None, "")]
    out += [items(1, 2, {}), items(1, 2, {"k": ds[0].n}), comp(D(6), ds), list(gen(D(6), ds)), list(gen(D(6), []))]
    return out
for _ in range(3): r = run()
print(r); gc.collect(); print(D.live)
'''


def test_loop_rebound_parameters_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "loop_parameters.py"
    binary = tmp_path / "loop_parameters.out"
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
