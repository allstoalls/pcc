"""Owned 128-bit div/rem across both halves, without compiler-rt."""

import random

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_wide_int import legalize_wide_integers
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

TARGETS = (
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
    "arm64-apple-darwin", "x86_64-pc-windows-msvc",
)
MASK = (1 << 128) - 1
WORD = (1 << 64) - 1


def _wide(value, signed=False):
    value &= MASK
    expr = f"(((U)0x{value >> 64:016x}ULL << 64) | (U)0x{value & WORD:016x}ULL)"
    return f"((S){expr})" if signed else expr


def _cases():
    # Include the carry across the high word, unequal high halves, signed
    # truncation and remainder signs, and the ordinary single-word fast path.
    unsigned = [
        (0, 1), (1, 1), (WORD, 3), (1 << 64, 3), (MASK, 1),
        (MASK, (1 << 127) + 1), (MASK, (1 << 64) + 1),
        (1 << 127, MASK), (1 << 127, 1 << 127),
        ((1 << 127) + WORD, (1 << 127) - 1),
        (MASK, WORD), (MASK, 1 << 64),
    ]
    signed = [
        (0, -3), (15, -4), (-15, 4), (-15, -4),
        (-(1 << 127), 1), (-(1 << 127), 3),
        ((1 << 127) - 1, -1), (-(1 << 96), (1 << 65) + 1),
        ((1 << 96) + WORD, -(1 << 65)),
    ]
    rng = random.Random(1729)
    unsigned.extend((rng.getrandbits(128), rng.getrandbits(width) or 1)
                    for width in (2, 16, 32, 63, 64, 65, 96, 127, 128) for _ in range(8))
    signed.extend((rng.randrange(-(1 << 127), 1 << 127),
                   (rng.randrange(-(1 << width), 1 << width) or 1))
                  for width in (2, 32, 63, 64, 65, 96, 126) for _ in range(8))
    return unsigned, signed


def _source():
    unsigned, signed = _cases()
    lines = [
        "typedef unsigned __int128 U; typedef __int128 S;",
        "static int uc(U a,U b,U q,U r) { volatile U x=a,y=b; return x/y==q && x%y==r; }",
        "static int sc(S a,S b,S q,S r) { volatile S x=a,y=b; return x/y==q && x%y==r; }",
        "int main(void) {",
    ]
    for i, (a, b) in enumerate(unsigned + signed, 1):
        is_signed = i > len(unsigned)
        q = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            q = -q
        r = a - q * b
        args = ",".join(_wide(v, is_signed) for v in (a, b, q, r))
        lines.append(f"if (!{'sc' if is_signed else 'uc'}({args})) return {i};")
    lines.append("return 0; }")
    return "\n".join(lines)


@pytest.mark.parametrize("target", TARGETS)
def test_wide_division_helper_is_owned_and_single_per_module(target):
    # Include an existing symbol with the base helper name to check collision
    # avoidance. No external compiler-rt division symbols may remain.
    original = f'''target triple = "{target}"
define i64 @__pcc_owned_wide_divmod() {{
entry:
  ret i64 42
}}
define i128 @q(i128 %a, i128 %b) {{
entry:
  %quotient = udiv i128 %a, %b
  ret i128 %quotient
}}
define i128 @r(i128 %a, i128 %b) {{
entry:
  %remainder = srem i128 %a, %b
  ret i128 %remainder
}}
'''
    ir = legalize_wide_integers(original)
    assert ir.count("define internal { i64, i64 } @__pcc_owned_wide_divmod_1(") == 1
    assert ir.count("call { i64, i64 } @__pcc_owned_wide_divmod_1(") == 2
    assert all(name not in ir for name in ("__udivti3", "__divti3", "__umodti3", "__modti3"))
    assert emit_owned_object(original, target)


@pytest.mark.parametrize("optimize", (False, True))
def test_wide_division_matches_exact_integer_oracle(optimize):
    # Every division operates on volatile values, so constants cannot erase
    # the operations under test. The expected values are exact Python ints.
    assert CEvaluator(backend="self").evaluate(_source(), optimize=optimize, use_compile_cache=False) == 0


def test_owned_wide_division_links_multiple_translation_units():
    from tests.owned_c_corpus import run_owned_c_corpus

    prefix = "typedef unsigned __int128 U; "
    a, b = (1 << 127) + (1 << 65) + 19, (1 << 64) + 7
    main = prefix + f"""
        extern U quotient(U, U);
        extern U remainder(U, U);
        int main(void) {{
            volatile U a={_wide(a)}, b={_wide(b)};
            return quotient(a,b)!={_wide(a//b)} || remainder(a,b)!={_wide(a%b)};
        }}
    """
    units = [
        TranslationUnit("main.c", "main.c", main),
        TranslationUnit("quotient.c", "quotient.c", prefix + "U quotient(U a,U b){return a/b;}"),
        TranslationUnit("remainder.c", "remainder.c", prefix + "U remainder(U a,U b){return a%b;}"),
    ]
    result = run_owned_c_corpus(CEvaluator(backend="self"), units, base_dir=".")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
