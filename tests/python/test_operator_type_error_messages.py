"""Operators on mismatched operands raise CPython's TypeError, no-libpython.

An augmented assignment names its operator with ``=`` ("for +=") whatever
the target's inferred type (int, str, float, a parameter), as
PyNumber_InPlace* does. A float operand meets a non-number with a
TypeError, not a NULL result. Concatenation names the sequence ("can only
concatenate list (not "float") to list", "can't concat str to bytes"), and
repetition takes a count by the index protocol, raising "can't multiply
sequence by non-int" for any other count; ``b *= 2`` repeats bytes and a
bool count repeats a str.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent(
    """
    def run(f, *args):
        try:
            print(f.__name__, repr(f(*args)))
        except Exception as e:
            print(f.__name__, type(e).__name__, e)


    def i_add(x):
        n = 1
        n += x
        return n


    def i_sub(x):
        n = 1
        n -= x
        return n


    def i_mod(x):
        n = 7
        n %= x
        return n


    def i_div(x):
        n = 7
        n /= x
        return n


    def i_fdiv(x):
        n = 7
        n //= x
        return n


    def s_add(x):
        s = "a"
        s += x
        return s


    def f_mul(x):
        f = 1.5
        f *= x
        return f


    def p_mul(x, y):
        x *= y
        return x


    def b_add(x, y):
        return x + y


    def b_mul(x, y):
        return x * y


    def b_sub(x, y):
        return x - y


    for fn in (i_add, i_sub, i_mod, i_div, i_fdiv, f_mul):
        run(fn, 2)
        run(fn, "s")
    run(i_mod, 0)
    run(i_div, 0)
    run(s_add, "b")
    run(s_add, 1)
    for x, y in ((b"ab", 2), ((1,), 2), ("ab", "x"), ([1], 1.5), (1.5, [1]), (b"a", "x"),
                 (2, b"ab"), (True, "ab"), ("ab", 1.5), ((1,), True)):
        run(p_mul, x, y)
        run(b_mul, x, y)
    for x, y in ((1.5, "s"), ("s", 1.5), (1.5, None), (None, 1.5), ([1], 1.5), ((1,), 2),
                 (b"a", "x"), (bytearray(b"a"), 1), ([1], (2,)), (True, "s")):
        run(b_add, x, y)
        run(b_sub, x, y)
    """
)


@pytest.mark.integration
def test_operator_type_errors_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "operator_errors.py"
    binary = tmp_path / "operator_errors.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "i_add TypeError unsupported operand type(s) for +=: 'int' and 'str'" in expected.stdout
    assert "b_add TypeError can only concatenate list (not \"float\") to list" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60, env=environment,
    )
    assert native.returncode == 0, native.stdout + native.stderr
    assert native.stdout == expected.stdout
