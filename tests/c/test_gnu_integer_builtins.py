"""GNU integer builtins: exact overflow checks and bit counts.

The overflow builtins work with infinite precision and ask whether the result
type can hold the value. Converting the operands to that type first lost the
overflow for mixed signs and widths.
"""

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus

OVERFLOW = r"""
#include <stdio.h>
int big[0400]; struct s { char a[010]; };
int main(void) {
    int r; unsigned u; long long l; unsigned long long ul; short s; unsigned char c; int o;
    int tab[0400];
    printf("%d %d %d\n", (int)(sizeof big / sizeof(int)), (int)sizeof(struct s), (int)(sizeof tab / sizeof(int)));
    o = __builtin_add_overflow(-1, 1u, &r); printf("%d %d\n", o, r);
    o = __builtin_add_overflow(-1, 1u, &u); printf("%d %u\n", o, u);
    o = __builtin_sub_overflow(1u, 2u, &r); printf("%d %d\n", o, r);
    o = __builtin_sub_overflow(1u, 2u, &u); printf("%d %u\n", o, u);
    o = __builtin_mul_overflow(-1, 4000000000u, &l); printf("%d %lld\n", o, l);
    o = __builtin_mul_overflow(-1LL, 18446744073709551615ull, &l); printf("%d %lld\n", o, l);
    o = __builtin_mul_overflow(18446744073709551615ull, 18446744073709551615ull, &ul); printf("%d %llu\n", o, ul);
    o = __builtin_mul_overflow(9223372036854775807LL, 2, &ul); printf("%d %llu\n", o, ul);
    o = __builtin_add_overflow(300, 1, &c); printf("%d %d\n", o, c);
    o = __builtin_add_overflow(30000, 2767, &s); printf("%d %d\n", o, s);
    o = __builtin_add_overflow(30000, 2768, &s); printf("%d %d\n", o, s);
    o = __builtin_add_overflow(9223372036854775807LL, 1, &l); printf("%d %lld\n", o, l);
    o = __builtin_add_overflow(9223372036854775807LL, 1, &ul); printf("%d %llu\n", o, ul);
    o = __builtin_sub_overflow(-9223372036854775807LL - 1, 1, &l); printf("%d %lld\n", o, l);
    return 0;
}
"""

OVERFLOW_RESULTS = """\
256 8 256
0 0
0 0
0 -1
1 4294967295
0 -4000000000
1 1
1 1
0 18446744073709551614
1 45
0 32767
1 -32768
1 -9223372036854775808
0 9223372036854775808
1 9223372036854775807
"""

PREDICATE = r"""
int counter;
int main(void) {
    if (__builtin_mul_overflow_p(4, (unsigned char)254, 0)) return 1;
    if (!__builtin_add_overflow_p(2147483647, 1, 0)) return 2;
    if (__builtin_add_overflow_p(2147483647, 1, 0u)) return 3;
    if (!__builtin_sub_overflow_p(0u, 1u, (unsigned char)0)) return 4;
    if (!__builtin_add_overflow_p(255, 1, (unsigned char)counter++)) return 5;
    return counter == 1 ? 0 : 6;
}
"""

BIT_COUNTS = r"""
static int sign_bits(long long value, int width) {
    int count = 0;
    while (count < width - 1 && ((value >> (width - 2 - count)) & 1) == ((value >> (width - 1)) & 1)) count++;
    return count;
}
static int odd(unsigned long long value) {
    int count = 0;
    for (; value; value >>= 1) count ^= value & 1;
    return count;
}
static int first(unsigned long long value) {
    int index = 1;
    if (!value) return 0;
    for (; !(value & 1); value >>= 1) index++;
    return index;
}
static int values[] = {0, 1, -1, 0x7fffffff, -2147483647 - 1, 0x00f0, -8};
int main(void) {
    for (int i = 0; i < 7; i++) {
        int x = values[i]; long l = (long)x * 2; long long q = (long long)x * 1073741824;
        if (__builtin_clrsb(x) != sign_bits(x, 32) || __builtin_clrsbl(l) != sign_bits(l, sizeof l * 8)
            || __builtin_clrsbll(q) != sign_bits(q, 64)) return 10 + i;
        if (__builtin_parity(x) != odd((unsigned)x) || __builtin_parityl(l) != odd((unsigned long)l)
            || __builtin_parityll(q) != odd(q)) return 20 + i;
        if (__builtin_ffs(x) != first((unsigned)x) || __builtin_ffsl(l) != first((unsigned long)l)
            || __builtin_ffsll(q) != first(q)) return 30 + i;
    }
    return 0;
}
"""


def _run(tmp_path, source):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    return run_owned_c_corpus(CEvaluator(), [unit], timeout=60)


def test_bit_count_builtins_of_every_width(tmp_path):
    result = _run(tmp_path, BIT_COUNTS)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr


def test_overflow_builtins_compare_the_exact_result(tmp_path):
    result = _run(tmp_path, OVERFLOW)
    assert (result.returncode, result.stdout) == (0, OVERFLOW_RESULTS), result.stderr


def test_overflow_predicates_only_ask(tmp_path):
    result = _run(tmp_path, PREDICATE)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr


def test_mixed_width_mul_overflow_predicate_matches_unbounded_integer_oracle(tmp_path):
    # GCC torture pr123864 is self-checking. Older GCC versions return false
    # even when this exact signed result overflows. Keep its original program
    # in the self-checking manifest bucket and independently check the values
    # using unbounded integers, not the potentially broken host compiler.
    values = [0, 2**31, 2**31 + 1, -2**31, -2**31 - 1]
    source = r"""
#include <stdio.h>
static int probe(long long x) { return __builtin_mul_overflow_p(x, ~0U, x); }
int main(void) {
    long long values[] = {0, 2147483648LL, 2147483649LL, -2147483648LL, -2147483649LL};
    for (int i = 0; i < 5; ++i) printf("%d\n", probe(values[i]));
    return 0;
}
"""
    expected = "".join(str(int(not -(2**63) <= x * (2**32 - 1) < 2**63)) + "\n" for x in values)
    result = _run(tmp_path, source)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, "")
