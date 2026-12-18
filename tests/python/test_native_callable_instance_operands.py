"""A callable instance called as another call's operand matches CPython.

A local bound to an instance of a class with ``__call__`` is called through
that method directly. As the operand of another call, ``fn(add(i))``, the
outer call takes the result in a root it registered first; the direct call
did not publish there, and compilation stopped with "slot-call Call lacks an
immediate owned-result handoff" (Cython's Code.py calls a functools.partial
so). The program prints the same in CPython and compiled with pcc's self
backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM = r'''
import re
from functools import partial


class Adder:
    def __init__(self, n):
        self.n = n

    def __call__(self, x, *rest, **extra):
        return x + self.n + len(rest) + len(extra)


class Twice:
    def __call__(self, x):
        return [x, x]


def run(fn_obj, items):
    add = Adder(10)
    twice = Twice()
    out = []
    for i in items:
        out.append(fn_obj(add(i)))
        out.append(fn_obj(add(i, 1, k=2)))
        out.append(fn_obj(twice(i)))
    return out


def strip(lines_in, ext):
    if ext == ".py":
        strip_comments = partial(re.compile(r'^\s*#.*').sub, '')
        rstrip = str.rstrip
    else:
        strip_comments = partial(re.compile(r'^\s*//.*').sub, '')
        rstrip = partial(re.compile(r'\s+(\\?)$').sub, r'\1')
    lines = []
    for line in lines_in:
        lines.append(rstrip(strip_comments(line)))
    return lines


print(run(str, [1, 2]), run(repr, [3]))
print(strip(["a = 1  ", "# c", "b"], ".py"), strip(["x;  ", "// c", "y \\"], ".c"))
'''


def test_callable_instance_operands_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "callable_operands.py"
    binary = tmp_path / "callable_operands.out"
    source.write_text(PROGRAM, encoding="utf-8")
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
