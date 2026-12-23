"""math.h declares the C99 float functions on every target.

Without a prototype a call takes the implicit-int path: the argument is
promoted to double and the float result is read from an integer register.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = """#include <math.h>
float round_up(float x) { return roundf(x) + truncf(x) + floorf(x) + fmaxf(x, 2.5f) + fmaf(x, x, x); }
double wide(double x) { return trunc(x) + fmax(x, 2.5) + fma(x, x, x); }
long nearest(float x) { return lroundf(x); }
"""


@pytest.mark.parametrize("target", (
    "arm64-apple-darwin", "aarch64-unknown-linux-gnu",
    "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
))
def test_float_functions_have_prototypes(tmp_path, target, host_compiler):
    source, output = tmp_path / "round.c", tmp_path / "round.ll"
    source.write_text(SOURCE)
    done = subprocess.run(
        [sys.executable, "-m", "pcc", "--target", target, f"--emit-llvm={output}", str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stderr
    text = output.read_text()
    for name, arity in (("roundf", 1), ("truncf", 1), ("floorf", 1), ("fmaxf", 2), ("fmaf", 3)):
        assert re.search(rf"call float (?:\([^)]*\) )?@{name}\({', '.join(['float [^,)]+'] * arity)}\)", text), name
    for name, arity in (("trunc", 1), ("fmax", 2), ("fma", 3)):
        assert re.search(rf"call double (?:\([^)]*\) )?@{name}\({', '.join(['double [^,)]+'] * arity)}\)", text), name
    word = "i32" if "windows" in target else "i64"
    assert re.search(rf"call {word} (?:\([^)]*\) )?@lroundf\(float [^,)]+\)", text)
