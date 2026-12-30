"""128-bit integers to and from floating point, and checked operations, without compiler-rt."""

from fractions import Fraction
import random
import struct

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_wide_int import legalize_wide_integers
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.c.test_owned_wide_division import MASK, TARGETS, _wide

SIGNED = (-(1 << 127), (1 << 127) - 1)
UNSIGNED = (0, MASK)
COMPILER_RT = ("tidf", "tisf", "tixf", "dfti", "sfti", "xfti", "multi3", "muloti4", "udivti3")


def _nearest(value, digits):
    """The nearest value with ``digits`` binary digits, ties to even, from integers alone."""
    size = abs(value)
    drop = size.bit_length() - digits
    if drop > 0:
        kept, rest = size >> drop, size & ((1 << drop) - 1)
        half = 1 << (drop - 1)
        size = (kept + (rest > half or (rest == half and kept & 1))) << drop
    return -size if value < 0 else size


def _numbers():
    """Values around each place where the rounding of a double or a float decides."""
    rng = random.Random(1851)
    values = {0, 1, 2, 3, MASK, MASK - 1, 1 << 64, (1 << 64) - 1, (1 << 64) + 1, 1 << 127, (1 << 127) - 1}
    for digits in (24, 53):
        for width in (digits, digits + 1, digits + 2, 63, 64, 65, 66, 64 + digits, 100, 127, 128):
            for kept in (1 << (digits - 1), (1 << digits) - 1, (1 << (digits - 1)) | rng.getrandbits(digits - 2) | 1):
                if width <= digits:
                    values.add(kept >> (digits - width))
                    continue
                drop = width - digits
                half = 1 << (drop - 1)
                values.update((kept << drop) + rest for rest in (0, 1, half - 1, half, half + 1, (1 << drop) - 1)
                              if 0 <= rest < 1 << drop)
    values.update(rng.getrandbits(rng.randrange(1, 129)) for _ in range(40))
    return sorted(values)


def _to_float_source():
    numbers = _numbers()
    signed = [v for n in numbers if n <= SIGNED[1] + 1 for v in (n, -n) if SIGNED[0] <= v <= SIGNED[1]]
    lines = ['typedef unsigned __int128 U; typedef __int128 S;',
             'static int ud(U a,double w){volatile U x=a;return (double)x==w;}',
             'static int sd(S a,double w){volatile S x=a;return (double)x==w;}',
             'static int uf(U a,float w){volatile U x=a;return (float)x==w;}',
             'static int sf(S a,float w){volatile S x=a;return (float)x==w;}']
    checks = []
    for name, values in (('u', numbers), ('s', signed)):
        for value in values:
            # A power of two and an integer of at most 53 digits: the literal is exact.
            text = float(_nearest(value, 53)).hex()
            assert float.fromhex(text) == float(value)
            checks.append(f"{name}d({_wide(value, name == 's')},{text})")
            if abs(_nearest(value, 24)) < 1 << 128:  # The largest unsigned values become an infinity.
                checks.append(f"{name}f({_wide(value, name == 's')},{float(_nearest(value, 24)).hex()}f)")
    return _program(lines, checks)


def _from_float_source():
    rng = random.Random(1978)
    lines = ['typedef unsigned __int128 U; typedef __int128 S;',
             'static int du(double a,U w){volatile double x=a;return (U)x==w;}',
             'static int ds(double a,S w){volatile double x=a;return (S)x==w;}',
             'static int fu(float a,U w){volatile float x=a;return (U)x==w;}',
             'static int fs(float a,S w){volatile float x=a;return (S)x==w;}']
    checks = []
    for name, digits, suffix in (('d', 53, ''), ('f', 24, 'f')):
        values = [0.0, 0.25, 0.99, 1.0, 1.5, 2.75, 2.0 ** 63, 2.0 ** 64, 2.0 ** 126]
        for power in (1, digits - 1, digits, 62, 63, 64, 65, 100, 126, 127):
            values.append(float((rng.getrandbits(digits) | 1 << (digits - 1)) * Fraction(2) ** (power - digits + 1)))
        for value in values:
            if name == 'f':
                value = struct.unpack('f', struct.pack('f', value))[0]
            for item in (value, -value):
                whole = int(item)
                if item > -1:
                    checks.append(f"{name}u({item.hex()}{suffix},{_wide(whole)})")
                if SIGNED[0] <= whole <= SIGNED[1]:
                    checks.append(f"{name}s({item.hex()}{suffix},{_wide(whole, True)})")
    return _program(lines, checks)


def _checked_source():
    rng = random.Random(2003)
    lines = ['typedef unsigned __int128 U; typedef __int128 S;']
    checks = []
    for kind, (low, high) in (('U', UNSIGNED), ('S', SIGNED)):
        for name in ('add', 'sub', 'mul'):
            lines.append(f"static int {name}{kind}({kind} a,{kind} b,{kind} w,int o){{volatile {kind} x=a,y=b;"
                         f"{kind} r;int f=__builtin_{name}_overflow(x,y,&r);return f==o&&r==w;}}")
        edges = [low, low + 1, high, high - 1, 0, 1, 2, 3, (1 << 64) - 1, 1 << 64, (1 << 64) + 1, 1 << 63, 1 << 126]
        if low:
            edges += [-1, -2, -(1 << 63), -(1 << 64), -(1 << 64) - 1]
        pairs = [(a, b) for a in edges for b in edges]
        for width in (32, 63, 64, 65, 96, 127):
            for _ in range(6):
                a, b = rng.getrandbits(width), rng.getrandbits(128 - width + rng.randrange(-1, 2))
                pairs.append((a if not low or rng.random() < .5 else -a, b if not low or rng.random() < .5 else -b))
        for a, b in pairs:
            if not (low <= a <= high and low <= b <= high):
                continue
            for name, exact in (('add', a + b), ('sub', a - b), ('mul', a * b)):
                args = ','.join(_wide(v, kind == 'S') for v in (a, b, exact))
                checks.append(f"{name}{kind}({args},{int(not low <= exact <= high)})")
    return _program(lines, checks)


def _program(lines, checks):
    """A program that ends with the number of the first check that fails, by groups that a status can hold."""
    lines = list(lines)
    groups = [checks[i:i + 100] for i in range(0, len(checks), 100)]
    for number, group in enumerate(groups):
        tests = ''.join(f"if(!{check})return {i};\n" for i, check in enumerate(group, 1))
        lines.append(f"static int group{number}(void){{\n{tests}return 0;}}")
    calls = ''.join(f"if((n=group{i}())){{printf(\"%d\\n\",{i}*100+n-1);return 1;}}\n" for i in range(len(groups)))
    return '\n'.join(['#include <stdio.h>', *lines, 'int main(void){int n;', calls + 'return 0;}'])


@pytest.mark.parametrize("optimize", (False, True))
@pytest.mark.parametrize("source", (_to_float_source, _from_float_source, _checked_source))
def test_results_match_an_exact_integer_oracle(source, optimize):
    # Every operand is volatile: a constant cannot replace the operation.
    assert CEvaluator(backend="self").evaluate(source(), optimize=optimize, use_compile_cache=False) == 0


@pytest.mark.parametrize("target", TARGETS)
def test_each_operation_is_a_function_of_the_module(target):
    floats = ("float", "double") + (("x86_fp80",) if target.startswith("x86_64") and "linux" in target else ())
    text = [f'target triple = "{target}"', "declare { i128, i1 } @llvm.smul.with.overflow.i128(i128, i128)"]
    for dtype in floats:
        for op in ("sitofp", "uitofp"):
            text.append(f"define {dtype} @{op}_{dtype}(i128 %a) {{\nentry:\n  %r = {op} i128 %a to {dtype}\n"
                        f"  ret {dtype} %r\n}}")
        for op in ("fptosi", "fptoui"):
            text.append(f"define i128 @{op}_{dtype}({dtype} %a) {{\nentry:\n  %r = {op} {dtype} %a to i128\n"
                        "  ret i128 %r\n}")
    text.append("""define i32 @checked(i128 %a, i128 %b, ptr %out) {
entry:
  %pair = call { i128, i1 } @llvm.smul.with.overflow.i128(i128 %a, i128 %b)
  %value = extractvalue { i128, i1 } %pair, 0
  %flag = extractvalue { i128, i1 } %pair, 1
  store i128 %value, ptr %out
  %r = zext i1 %flag to i32
  ret i32 %r
}""")
    ir = legalize_wide_integers("\n".join(text) + "\n")
    for dtype in floats:
        # One function serves the signed and the unsigned conversion.
        assert ir.count(f"define internal {dtype} @__pcc_owned_wide_to_{dtype}(") == 1
        assert ir.count(f"call {dtype} @__pcc_owned_wide_to_{dtype}(") == 2
        assert ir.count(f"define internal {{ i64, i64 }} @__pcc_owned_wide_from_{dtype}(") == 1
    assert ir.count("define internal i64 @__pcc_owned_wide_multiply_overflow(") == 1
    assert "overflow.i128" not in ir and all(name not in ir for name in COMPILER_RT)
    assert emit_owned_object("\n".join(text) + "\n", target)
