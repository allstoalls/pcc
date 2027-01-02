"""The integer type of an enumeration is the one that GCC and Clang choose, as libraries built by them expect."""

import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.passes.context import PassContext
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAMS = {
    "compare": ("""
enum e { A, B }; enum n { M = -1, N };
int below(enum e a) { return a < 0; }
int wraps(enum e a) { return a - 1 > 5; }
int negative(enum n a) { return a < 0; }
int main(void) { printf("%d %d %d %d\\n", below(-1), wraps(A), negative(M), A - 1 < 0); return 0; }
""", "0 1 1 1\n"),
    "typedef": ("""
typedef enum { A, B } T; typedef T U; typedef T (*F)(int);
struct s { T t; U u[2]; T b : 2; };
T made(int x) { return x; }
int ask(F f, const U *p, struct s *q) { return (f(-1) < 0) + (*p < 0) * 2 + (q->t < 0) * 4 + (q->u[1] < 0) * 8 + (q->b == 3) * 16; }
int main(void) { U u = -1; struct s s = {-1, {0, -1}, 3}; printf("%d\\n", ask(made, &u, &s)); return 0; }
""", "16\n"),
    "convert": ("""
enum e { A, B }; static enum e kept = -1;
int half(void) { enum e a = 0; for (int i = 0; i < 2; i++) a--; return a / 2 > 5; }
int main(void) { long l = kept; printf("%ld %.0f %d %d %d\\n", l, (double)kept, half(), (enum e)-1 > 0, kept >> 31); return 0; }
""", "4294967295 4294967295 1 1 1\n"),
    "anonymous": ("""
enum { A, B } x = -1;
int main(void) { enum { C, D } y = -1; printf("%d %d\\n", x < 0, y < 0); return 0; }
""", "0 0\n"),
    "wide": ("""
enum w { A = 1ul << 40, B }; enum m { C = -1, D = 0x80000000u }; enum u { E, F = 0x80000000u };
struct s { char c; enum w w; };
int pick(enum w a) { switch (a) { case A: return 1; case B: return 2; } return 3; }
int main(void) {
    enum w x = B; enum m y = D; enum u z = F; struct s s = {1, A};
    printf("%zu %zu %zu %zu\\n", sizeof x, sizeof(enum m), sizeof(enum u), sizeof s);
    printf("%d %d %d %d %d\\n", x == A + 1, y > 0, z > 0, pick(s.w), pick(x));
    return 0;
}
""", "8 8 4 16\n1 1 1 1 2\n"),
    "generic": ("""
enum e { A, B }; enum f { C, D };
#define KIND(x) _Generic(x, enum e: 1, enum f: 2, int: 3, default: 4)
int main(void) {
    enum e a = B; enum f c = C; enum e *p = &a;
    printf("%d %d %d\\n", KIND(a), KIND(c), KIND(A));
    printf("%d %d %d\\n", _Generic(a, unsigned: 1, default: 2), _Generic(a + 1, unsigned int: 1, int: 2), _Generic(p, unsigned *: 1, default: 2));
    printf("%d\\n", __builtin_types_compatible_p(enum e, unsigned) + 2 * __builtin_types_compatible_p(enum e, int));
    return 0;
}
""", "1 2 3\n1 1 1\n1\n"),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_enumerations_have_the_type_that_gcc_gives_them(name):
    source, expected = PROGRAMS[name]
    run = compile_and_run_owned_c("#include <stdio.h>\n" + source)
    assert (run.returncode, run.stdout) == (0, expected), run.stderr


def test_microsoft_enumerations_are_int():
    unit = "enum e { A, B }; enum e x; int f(enum e a) { return a < 0; }"
    texts = {}
    for target in ("x86_64-pc-windows-msvc", "x86_64-unknown-linux-gnu"):
        generator = CCodeGenerator(translation_unit_name="enum.c", pass_ctx=PassContext(opt_level=0, target_triple=target))
        generator.module.triple = target
        generator.generate_code(CParser().parse(unit))
        texts[target] = str(generator.module)
    assert "icmp slt" in texts["x86_64-pc-windows-msvc"] and "icmp ult" in texts["x86_64-unknown-linux-gnu"]
