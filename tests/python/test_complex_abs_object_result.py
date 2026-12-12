"""abs() of a complex number is a new float object, as CPython's.

abs(z) for a complex z takes the runtime's abs protocol, which returns
the magnitude as an owned float: it can be the receiver of a method
call (abs(z).hex()) and is released like any call result. The
magnitude follows CPython's complex_abs: an infinite part gives inf
even beside a NaN, and finite parts whose magnitude overflows raise
OverflowError("absolute value too large").
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROGRAM = """\
import math
print(abs(complex(3.0, 4.0)).hex())
z = complex(-1.5, 2.25)
print(abs(z), type(abs(z)).__name__)
for v in (complex(1e308, 1e308), complex(float("inf"), float("nan")), complex(float("nan"), 1.0), complex(-0.0, 0.0)):
    try:
        print(repr(abs(v)))
    except OverflowError as e:
        print("OverflowError", e)
vals = [complex(1.0, 2.0), 3 + 4j]
print([abs(c) for c in vals], sum(abs(c) for c in vals))
try:
    print(abs(complex(1.7e308, 1.7e308)))
except OverflowError as e:
    print("OverflowError", e)
"""


@pytest.mark.integration
def test_complex_abs_is_an_owned_float_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "complex_abs.py"
    binary = tmp_path / "complex_abs.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.startswith("0x1.4000000000000p+2\n")
    assert "OverflowError absolute value too large" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=60, env=environment,
    )
    assert native.returncode == 0, native.stdout + native.stderr
    assert native.stdout == expected.stdout
