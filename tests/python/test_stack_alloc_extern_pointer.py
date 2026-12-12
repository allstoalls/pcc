"""A stack_alloc address held in an int local reaches a c_ptr extern as itself.

``pcc.unsafe.stack_alloc`` returns a raw address, which application modules
type as ``int`` (``pcc.extern``: c_rawptr results and raw addresses are
ints). A ``c_ptr`` parameter given an int-typed value receives the address
that int holds: the i64 lane converts it with ``inttoptr``. When the planner
kept the local as an exact int object instead (here a function with a
printing loop over its argument and tuple-returning helpers), the extern
call passed the boxed int itself -- the tagged word ``address * 2 + 1`` --
and ``frexp`` wrote its exponent through that word: SIGBUS. The boxed form
now converts like the i64 lane (extern_lowering._coerce_to_extern), and the
box stays rooted while it is unboxed.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.python.test_text_type_members import REPO_ROOT, _run_pcc


PROGRAM = '''\
from pcc.extern import extern, c_double, c_int, c_ptr
from pcc.unsafe import load_i32, stack_alloc

ldexp_c: "extern" = extern("ldexp", (c_double, c_int), c_double)
frexp_c: "extern" = extern("frexp", (c_double, c_ptr), c_double)
sqrt_c: "extern" = extern("sqrt", (c_double,), c_double)


def _dl_split(x: float) -> tuple[float, float]:
    t = x * 134217729.0
    hi = t - (t - x)
    return hi, x - hi


def _dl_mul(x: float, y: float) -> tuple[float, float]:
    xh, xl = _dl_split(x)
    yh, yl = _dl_split(y)
    p = xh * yh
    q = xh * yl + xl * yh
    z = p + q
    return z, p - z + q + xl * yl


def norm(values, n: int, largest: float, found_nan: bool) -> float:
    exponent = stack_alloc(4)
    mantissa = float(frexp_c(largest, exponent))
    max_e = load_i32(exponent, 0) if mantissa != 0.0 else 0
    scale = float(ldexp_c(1.0, -max_e))
    print("scale", scale)
    csum = 1.0
    frac1 = 0.0
    frac2 = 0.0
    for value in values:
        print("value", value)
        x = value * scale
        hi, lo = _dl_mul(x, x)
        print("mul", hi, lo)
        total = csum + hi
        frac2 = frac2 + ((csum - total) + hi)
        csum = total
        frac1 = frac1 + lo
    print("loop done", csum, frac1, frac2)
    h = float(sqrt_c(csum - 1.0 + (frac1 + frac2)))
    print("h", h)
    hi, lo = _dl_mul(-h, h)
    total = csum + hi
    frac2 = frac2 + ((csum - total) + hi)
    csum = total
    frac1 = frac1 + lo
    x = csum - 1.0 + (frac1 + frac2)
    h = h + x / (2.0 * h)
    return h / scale


def main():
    print("norm2", norm([3.0, 4.0], 2, 4.0, False))


main()
'''

# norm2 is math.hypot(3, 4) == 5.0; math.frexp(4.0) == (0.5, 3), so the
# scale is 2**-3.
EXPECTED = (
    "scale 0.125\n"
    "value 3.0\n"
    "mul 0.140625 0.0\n"
    "value 4.0\n"
    "mul 0.25 0.0\n"
    "loop done 1.390625 0.0 0.0\n"
    "h 0.625\n"
    "norm2 5.0\n"
)


@pytest.mark.pcc_gate(probe="self_backend")
def test_stack_alloc_int_local_reaches_c_ptr_extern_as_address(tmp_path: Path):
    source = tmp_path / "stack_alloc_extern.py"
    source.write_text(PROGRAM, encoding="utf-8")
    ir_path = tmp_path / "stack_alloc_extern.ll"
    emitted = subprocess.run(
        [sys.executable, "-m", "pcc", "--ir-scaffold=on", "--backend", "self",
         "--emit-llvm", "-o", str(ir_path), str(source)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=600,
    )
    assert emitted.returncode == 0, emitted.stdout + emitted.stderr
    ir_text = ir_path.read_text(encoding="utf-8")
    body = re.search(
        r"^define[^\n]*@user_stack_alloc_extern_norm\([^\n]*\{\n(.*?)^\}",
        ir_text,
        re.M | re.S,
    )[1]
    call = re.search(r"@frexp\(double [^,]+, ptr (%[\w.]+)\)", body)
    assert call is not None
    # The pointer argument is the address the int holds, never a box.
    assert re.search(re.escape(call[1]) + r" = inttoptr i64 ", body)
    assert _run_pcc(source, tmp_path) == EXPECTED
