"""Conversions of narrow integers to floating types, C11 6.3.1.4/2.

The arm64 backend keeps a narrow value zero-extended in its register and let
`scvtf` read the whole register, so `(double)(signed char)-120` was 136. NumPy's
int8 and int16 casts showed it.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

HELPERS = r'''
struct bits { int a : 5; unsigned b : 5; int c : 13; unsigned d : 20; long long e : 40; };
static double from_char(signed char v) { return (double)v; }
static float from_short(short v) { return v; }
static double truncated(int n) { return (double)(signed char)n + (float)(short)n; }
static double unsigned_parts(int n) { return (double)(unsigned char)n + (double)(unsigned short)n; }
static double through_double(double x) { return (double)(signed char)x + (double)(short)x; }
static double load(const signed char *p, const short *q, int i) { return p[i] * 0.5 + q[i]; }
static double twice(signed char v) { double d = v; return d * 1000 + v + (double)v; }
static double choose(int c, signed char a, short b) { return c ? a : b; }
static double compound(signed char *p) { p[0] += 1.5; p[1] *= 2.0; return p[0] + p[1]; }
static double fields(const struct bits *p) { return (double)p->a + (float)p->b + (double)p->c + (double)p->d + (double)p->e; }
'''

CASES = (
    ('parameters', 'from_char(-120) == -120.0 && from_char(127) == 127.0 && from_short(-30000) == -30000.0f'),
    ('truncations', 'truncated(40200) == 8.0 - 25336.0 && truncated(-1) == -2.0 && unsigned_parts(-1) == 65790.0'),
    ('from-double', 'through_double(-7.9) == -14.0'),
    ('loads', 'load(chars, shorts, 0) == -32832.0 && load(chars, shorts, 1) == -2.5'),
    ('live-after-conversion', 'twice(-3) == -3006.0'),
    ('conditional', 'choose(1, -4, 9) == -4.0 && choose(0, 4, -900) == -900.0'),
    ('compound-assignment', 'compound(chars) == -128.0'),
    ('bit-fields', 'fields(&field) == -3.0 + 30.0 - 4000.0 + 1000000.0 - 500000000000.0'),
)


@pytest.mark.parametrize('name,condition', CASES, ids=[row[0] for row in CASES])
def test_signed_narrow_integers_keep_their_sign(name, condition):
    result = compile_and_run_owned_c(HELPERS + r'''
int main(void) {
    signed char chars[2] = {-128, -1};
    short shorts[2] = {-32768, -2};
    struct bits field = {-3, 30, -4000, 1000000, -500000000000LL};
    (void)chars; (void)shorts; (void)field;
    return !(''' + condition + r''');
}
''')
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
