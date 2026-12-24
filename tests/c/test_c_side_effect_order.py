"""Side effects that an operator or builtin must not lose or see too early.

A compound assignment reads its left operand after a call in the right one has
stored to it, as GCC and Clang do; ``__builtin_expect`` evaluates its second
argument; and incrementing a true ``_Bool`` keeps it true. The results come
from the platform compiler.
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus

PROGRAMS = (
    ("order", r"""
#include <stdio.h>
static int x[2]; static double d = 1; static struct { unsigned b : 5; int *p; } s = { 1, x };
static int foo(void) { x[0] |= 128; d = 10; s.b = 8; s.p = x + 1; return 1; }
static int count(int *p) { return ++*p; }
int main(void) {
  x[0] = 64; x[0] |= foo(); printf("%d\n", x[0]); d = 1; d += foo(); printf("%g\n", d); s.b = 1; s.b += foo(); printf("%d\n", s.b);
  s.p = x; s.p += foo(); printf("%d\n", (int)(s.p - x)); x[0] = 0; x[0] = x[0] + 1; printf("%d\n", x[0]);
  int z = 0, w = 5; if (__builtin_expect(w > 3, z++)) printf("%d %d\n", z, w); printf("%ld\n", __builtin_expect(count(&w), count(&z)) + 0L); printf("%d %d\n", z, w);
  _Bool b = 0; b++; b++; printf("%d", b); b--; printf("%d", b); b--; printf("%d", b); b += 5; printf("%d", b); b -= 1; printf("%d", b); b |= 4; printf("%d\n", b);
  _Bool t = "x", u = 0.25; printf("%d %d %d\n", t, u, (b = "") ? 3 : 4); return 0;
}
""", """\
193
11
9
2
1
1 5
6
2 6
101101
1 1 3
"""),
)


@pytest.mark.parametrize("name,source,expected", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_side_effects_match_the_platform_compiler(name, source, expected, tmp_path):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n") == (
        0, expected), result.stderr
