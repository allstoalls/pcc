"""GNU vector types: element-wise operators, conversions, layout and by-value use.

The expected results of OPERATORS come from the platform compiler. Clang has no
``__builtin_shuffle`` and no vector ``++``, so GNU_ONLY checks itself.
"""

import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from pcc.frontends.c.parse.c_parser import CParser
from tests.owned_c_corpus import run_owned_c_corpus

OPERATORS = r"""
#include <stdio.h>
#include <string.h>
#define VECTOR(name, type, bytes) typedef type name __attribute__((vector_size(bytes)))
VECTOR(sc, signed char, 16); VECTOR(uc, unsigned char, 16); VECTOR(ss, short, 16); VECTOR(us, unsigned short, 16);
VECTOR(si, int, 16); VECTOR(ui, unsigned, 16); VECTOR(sl, long long, 16); VECTOR(ul, unsigned long long, 16);
VECTOR(vf, float, 16); VECTOR(vd, double, 16); VECTOR(one, int, 4); VECTOR(wide, int, 32);

static unsigned long long total;
static void mix(const void *bytes, unsigned long size) {
    const unsigned char *p = bytes;
    while (size--) total = total * 1099511628211ull + *p++ + 1;
}
#define SHOW(v) mix(&(v), sizeof(v))
#define INTEGER(type) do { \
    type a, b, r; type *p = &a; int i, n = sizeof(a) / sizeof(a[0]); \
    for (i = 0; i < n; i++) { a[i] = (i - 3) * 77; b[i] = i % 5 + 1; } \
    total = 0; r = a + b; SHOW(r); r = a - b; SHOW(r); r = a * b; SHOW(r); \
    r = a / b; SHOW(r); r = a % b; SHOW(r); r = a << b; SHOW(r); r = a >> b; SHOW(r); \
    r = (a & b) | (a ^ ~b); SHOW(r); r = -a; SHOW(r); \
    r = 2 * a + 1; SHOW(r); a += b; a <<= 1; SHOW(*p); \
    r = (type)(a < b); SHOW(r); r = (type)(a >= b); SHOW(r); r = (type)(a == b); SHOW(r); \
    printf(#type " %llx\n", total); \
} while (0)
#define FLOATING(type, mask) do { \
    type a, b, r; mask m; int i, n = sizeof(a) / sizeof(a[0]); \
    for (i = 0; i < n; i++) { a[i] = 1.5 - i * 2.25; b[i] = i * 3.5 + 0.5; } \
    total = 0; r = a + b; SHOW(r); r = a - b * 2; SHOW(r); r = a / b; SHOW(r); r = -a; SHOW(r); \
    m = a < b; SHOW(m); m = a != a; SHOW(m); \
    printf(#type " %llx\n", total); \
} while (0)

struct pair { char tag; si v; };
union view { si v; int i[4]; unsigned char c[16]; };
si global = {1, 2, 3}, table[2] = {{4, 5}, {6, 7, 8, 9}};
static si twice(si v) { return v + v; }
static struct pair wrap(si v, char tag) { struct pair p = {tag, v}; p.v[1] = 40; return p; }
static int sum(wide v) { int i, s = 0; for (i = 0; i < 8; i++) s += v[i]; return s; }

int main(void) {
    INTEGER(sc); INTEGER(uc); INTEGER(ss); INTEGER(us); INTEGER(si); INTEGER(ui); INTEGER(sl); INTEGER(ul);
    FLOATING(vf, si); FLOATING(vd, sl);
    printf("%d %d %d %d\n", (int)sizeof(si), (int)_Alignof(si), (int)sizeof(struct pair), (int)_Alignof(one));
    global = twice(global); printf("%d %d %d %d\n", global[0], global[1], global[2], global[3]);
    struct pair p = wrap(table[1], 'x'); printf("%c %d %d %d\n", p.tag, p.v[0], p.v[1], p.v[3]);
    union view u = {.v = table[0]}; u.c[4] = 200; printf("%d %d\n", u.v[1], u.i[0]);
    wide w = {1, 2, 3, 4, 5, 6, 7, 8}; printf("%d\n", sum(w * 3));
    one o = {7}; printf("%d\n", (int)o + 1);
    sl halves = (sl)(si){1, 0, 0, 1}; printf("%lld %lld\n", halves[0], halves[1]);
    si *q = table; q++; (*q)[2]++; printf("%d %d\n", (*q)[2], q[-1][1]);
    si c = global; c = c == global; printf("%d\n", c[0] & c[3]);
    return 0;
}
"""

OPERATOR_RESULTS = """\
sc ac5be44582243376
uc 6e78cbcc858be3e0
ss d3cffc5b15216aa5
us 25f8637ff8a066dc
si d8d878f6a44c44a5
ui b9c6fc0d971198d8
sl c2625bab5312922f
ul bc4277894393586f
vf 1e1b0a9b862f23c1
vd aecd11a4db8f2f6d
16 16 32 4
2 4 6 0
x 6 40 9
200 4
108
8
1 4294967296
9 5
-1
"""

GNU_ONLY = """
typedef unsigned short us __attribute__((vector_size(16))); typedef double vd __attribute__((vector_size(16)));
typedef long long sl __attribute__((vector_size(16)));
int main(void) {
    us a = {10, 11, 12, 13, 14, 15, 16, 17}, b = {20, 21, 22, 23, 24, 25, 26, 27}, m = {7, 0, 9, 15, 16, 25, 3, 8}, r;
    int i; vd d = {1.5, 2.5}; sl flip = {1, 0};
    r = __builtin_shuffle(a, m);
    for (i = 0; i < 8; i++) if (r[i] != a[m[i] % 8]) return 1 + i;
    r = __builtin_shuffle(a, b, m);
    for (i = 0; i < 8; i++) if (r[i] != (m[i] % 16 < 8 ? a[m[i] % 8] : b[m[i] % 8])) return 11 + i;
    d = __builtin_shuffle(d, flip);
    if (d[0] != 2.5 || d[1] != 1.5 || sizeof(__builtin_shuffle(d, flip)) != 16) return 21;
    (void)a; a++; --b; if (a[0] != 11 || b[7] != 26 || (a++)[1] != 12 || (++a)[2] != 15) return 22;
    return 0;
}
"""

TYPES = """
typedef int si __attribute__((vector_size(16)));
typedef short ss __attribute__((vector_size(16)));
typedef float sf __attribute__((vector_size(16)));
"""
INVALID = (
    ("si f(si a, sf b) { return a + b; }", "invalid vector operands to binary '+'"),
    ("sf f(sf a) { return a % a; }", "invalid vector operands to binary '%'"),
    ("ss f(si a) { return a; }", "incompatible types"),
    ("ss f(ss a, int b) { return a + b; }", "involves truncation"),
    ("si f(si a, sf b) { return __builtin_shuffle(a, b); }", "arguments do not match"),
    ("typedef int bad __attribute__((vector_size(12))); bad b;", "not a power of two"),
    ("typedef int bad __attribute__((vector_size(6))); bad b;", "not a positive multiple"),
    ("struct s { int a; }; typedef struct s bad __attribute__((vector_size(16))); bad b;", "invalid vector type"),
)
# The platform ABI passes these in vector registers.
UNDEFINED_CALLEES = (
    "si g(si); si f(si a) { return g(a); }",
    "si g(void); int f(void) { return g()[0]; }",
    "struct s { char tag; si v[2]; }; void g(struct s); void f(void) { struct s v = {0}; g(v); }",
    "void g(si); void (*f(void))(si) { return g; }",
)


def _run(tmp_path, source):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    return run_owned_c_corpus(CEvaluator(), [unit], timeout=60)


def _lower(source):
    CCodeGenerator().generate_code(CParser().parse(TYPES + source, "main.c"))


def test_operators_on_every_element_type_match_the_platform_compiler(tmp_path):
    result = _run(tmp_path, OPERATORS)
    assert (result.returncode, result.stdout) == (0, OPERATOR_RESULTS), result.stderr


def test_shuffles_and_increments(tmp_path):
    result = _run(tmp_path, GNU_ONLY)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr


@pytest.mark.parametrize("source,message", INVALID)
def test_invalid_vector_programs_are_rejected(source, message):
    with pytest.raises(CodegenError, match=message.replace("+", "[+]")):
        _lower(source)


@pytest.mark.parametrize("source", UNDEFINED_CALLEES)
def test_a_vector_for_a_function_of_another_unit_is_an_error(source):
    with pytest.raises(CodegenError, match="vector registers of the platform ABI"):
        _lower(source)
