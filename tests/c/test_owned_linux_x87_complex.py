"""The complex long double functions of x86-64 Linux against exact values."""

import ast
import os
from pathlib import Path
import random
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage
from tests.x87_complex_reference import complex_function, pi_fixed, rounded, value

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_linux_x87_complex.py"
FUNCTIONS = ("csinhl", "ccoshl", "ctanhl", "csinl", "ccosl", "ctanl")
ONE = 1 << 63

PROGRAM = r"""
#include <complex.h>
#include <errno.h>
#include <fenv.h>
#include <stdio.h>
#include <string.h>
typedef unsigned long long u64;
static const u64 cases[][4] = {%s};
static long double make(u64 significand, u64 tag) {
    long double x = 0;
    unsigned short high = tag;
    memcpy(&x, &significand, 8);
    memcpy((char *)&x + 8, &high, 2);
    return x;
}
static void show(long double x) {
    u64 significand;
    unsigned short high;
    memcpy(&significand, &x, 8);
    memcpy(&high, (char *)&x + 8, 2);
    printf("%%llx %%x ", significand, (unsigned)high);
}
static int same_class(long double x, double y) {
    if (x != x || y != y) return x != x && y != y;
    if (x == 0 || y == 0) return x == 0 && y == 0 && !__builtin_signbit(x) == !__builtin_signbit(y);
    return x == (long double)y;
}
#define RUN(name) { \
    feclearexcept(FE_ALL_EXCEPT); \
    long double complex w = name##l(z); \
    int raised = fetestexcept(FE_ALL_EXCEPT); \
    show(creall(w)); show(cimagl(w)); printf("%%x\n", raised); \
    if (special) { \
        double complex d = name(CMPLX((double)creall(z), (double)cimagl(z))); \
        if (!same_class(creall(w), creal(d)) || !same_class(cimagl(w), cimag(d))) \
            return printf("special %%d " #name "\n", i), 1; \
    } \
}
int main(void) {
    errno = 7;
    for (int i = 0; i < (int)(sizeof cases / sizeof cases[0]); i++) {
        long double complex z = CMPLXL(make(cases[i][0], cases[i][1]), make(cases[i][2], cases[i][3]));
        int special = i >= %d;
        RUN(csinh) RUN(ccosh) RUN(ctanh) RUN(csin) RUN(ccos) RUN(ctan)
        show(creall(conjl(z))); show(cimagl(conjl(z))); printf("0\n");
    }
    return errno != 7;
}
"""


def _cases():
    """(significand, tag, significand, tag) of finite and of special operands."""
    corners = [
        (0, 0), (0, 0x8000), (1, 0), (1, 0x8000), (ONE, 1), ((1 << 64) - 1, 32766),
        (ONE, 16383), (ONE | 1, 0xBFFF), (ONE, 16343), (ONE, 16342), (ONE, 16381),
        (0xC90FDAA22168C235, 16383), (0xC90FDAA22168C234, 0xC000),  # pi/2, -pi
        (0xB17217F7D1CF79AC, 16396), (0xB400000000000000, 16396),  # about ln(2**16384)
        (0x8A00000000000000, 16389),  # exp(69) leaves exp(-69) out
    ]
    chosen = random.Random(217)
    finite = [left + right for left in corners for right in corners[::3] + corners[1:3]]
    for _ in range(120):
        spread = chosen.choice((4, 14, 70, 16382))
        finite.append(tuple(part for _ in range(2) for part in (
            chosen.getrandbits(63) | ONE,
            chosen.randint(16383 - spread, 16383 + min(spread, 60 if spread < 100 else spread))
            | chosen.choice((0, 0x8000)))))
    beyond = [(ONE, 32767), (ONE, 0xFFFF), (3 << 62, 32767)]
    angles = corners[:2] + [(ONE, 16383), (ONE, 16384), (5 << 61, 16384), (5 << 61, 0xC000), (ONE, 0xBFFF)]
    special = [left + right for left in beyond for right in beyond + angles]
    special += [left + right for left in corners[:2] + [(ONE, 16383)] for right in beyond]
    return finite, special


def test_table_holds_the_digits_of_two_over_pi():
    digits = next(
        [argument.value for argument in node.args[1:]]
        for node in ast.walk(ast.parse(SOURCE.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "define_global_i64_array"
    )
    # The reduction of 2**16383 reads the digits up to number 692.
    assert len(digits) == 696
    bits = 24 * len(digits)
    exact = (2 << (2 * bits + 64)) // pi_fixed(bits + 64)
    assert sum(digit << (24 * number) for number, digit in enumerate(reversed(digits))) == exact


def _run(tmp_path, runtime, text):
    source, binary = tmp_path / "program.c", tmp_path / "program"
    source.write_text(text, encoding="utf-8")
    environment = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
                       PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(runtime))
    subprocess.run([sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
                   env=environment, check=True, capture_output=True, timeout=120)
    assert check_native_linkage(binary) == []
    return subprocess.run([binary], capture_output=True, text=True, timeout=60, check=False)


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.integration
def test_long_double_results_are_correctly_rounded(tmp_path, pcc_runtime_archive):
    finite, special = _cases()
    rows = ", ".join("{%dULL, %d, %dULL, %d}" % case for case in finite + special)
    ran = _run(tmp_path, pcc_runtime_archive, PROGRAM % (rows, len(finite)))
    lines = [tuple(int(word, 16) for word in line.split()) for line in ran.stdout.splitlines() if "special" not in line]
    assert (ran.returncode, ran.stdout.splitlines()[-1:]) == (0, ["%x %x %x %x 0" % (
        special[-1][0], special[-1][1], special[-1][2], special[-1][3] ^ 0x8000)])
    assert len(lines) == 7 * len(finite + special)
    for number, case in enumerate(finite):
        x, y = value(*case[:2]), value(*case[2:])
        for offset, name in enumerate(FUNCTIONS):
            got = lines[7 * number + offset]
            exact = complex_function(name, x, y)
            wanted = [rounded(part) for part in exact]
            for part in (0, 1):
                if exact[part] == 0:
                    # The function is odd or even in each operand.
                    assert got[2 * part] == 0 and got[2 * part + 1] & 32767 == 0, (name, case)
                else:
                    assert got[2 * part:2 * part + 2] == wanted[part], (name, part, case)
            inexact = 32 if x or y else 0
            assert got[4] & 0x23 == inexact, (name, case, got[4])
            infinite = any(tag & 32767 == 32767 for _, tag in wanted)
            assert bool(got[4] & 8) == infinite, (name, case, got[4])


@pytest.mark.pcc_gate(platforms=("linux",))
@pytest.mark.integration
def test_float_results_are_rounded_double_results(tmp_path, pcc_runtime_archive):
    ran = _run(tmp_path, pcc_runtime_archive, r"""
#include <complex.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
static const float values[] = {0.0f, -0.0f, 0x1p-149f, -1.5f, 0.75f, 3.1415927f, -20.0f, 88.0f, 89.5f, 120.0f,
                               0x1.fffffep127f, -__builtin_inff(), __builtin_nanf("")};
#define COUNT (int)(sizeof values / sizeof values[0])
static int same(float complex x, double complex y) {
    float complex narrow = CMPLXF((float)creal(y), (float)cimag(y));
    return memcmp(&x, &narrow, sizeof x) == 0;
}
#define CHECK(name) if (!same(name##f(z), name(CMPLX(values[i], values[j])))) return printf(#name " %d %d\n", i, j), 1;
int main(void) {
    errno = 7;
    for (int i = 0; i < COUNT; i++)
        for (int j = 0; j < COUNT; j++) {
            float complex z = CMPLXF(values[i], values[j]);
            CHECK(csinh) CHECK(ccosh) CHECK(ctanh) CHECK(csin) CHECK(ccos) CHECK(ctan) CHECK(conj)
        }
    return errno != 7;
}
""")
    assert (ran.returncode, ran.stdout) == (0, "")
