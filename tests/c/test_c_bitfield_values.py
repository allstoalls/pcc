"""Bit-field values, storage and initializers in structures and unions.

A bit-field promotes by its width, not its declared type (C17 6.3.1.1p2); a
union member with a width was read and written as its whole declared type; all
``_Bool`` bit-fields of one byte shared its lowest bit; and a constant of
another type stored in a ``_Bool`` kept its bits. The results come from the
platform compiler.
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus

PROGRAMS = (
    ("promotion", r"""
#include <stdio.h>
typedef enum { A, B, C, D } E;
struct X { unsigned u3 : 3; signed long long s31 : 31; signed long long s32 : 32; unsigned long long u31 : 31; unsigned long long u32 : 32;
  unsigned long long ull3 : 3; unsigned long long ull35 : 35; signed long long sll35 : 35; unsigned u15 : 15; unsigned u32i : 32;
  unsigned short us : 9; unsigned char uc : 8; _Bool b : 1; E e : 2; signed int s7 : 7; unsigned u7 : 7; long long l24 : 24; } x, *p = &x;
union { int f1; int f2 : 1; unsigned f3 : 5; } un;
#define SIGN(e) printf("%s=%d ", #e, ((e) - 2) < 0)
#define SIZE(e) printf("%d ", (int)sizeof(+(e)))
#define SHOW(e) printf("%s=%lld\n", #e, (long long)(e))
int main(void) {
  SIGN(x.u3); SIGN(x.s31); SIGN(x.s32); SIGN(x.u31); SIGN(x.u32); SIGN(x.ull3); SIGN(x.ull35); SIGN(x.sll35); SIGN(x.u15);
  SIGN(x.u32i); SIGN(x.us); SIGN(x.uc); SIGN(x.b); SIGN(x.e); SIGN(p->ull3); printf("\n");
  x.s7 = -13; x.u7 = 61; int i = -13; unsigned u = 61;
  SHOW(i % x.u7); SHOW(x.s7 % x.u7); SHOW(i % (unsigned)x.u7); SHOW(x.s7 % (unsigned)x.u7); SHOW((unsigned)x.u7 - 62 > 0);
  x.l24 = 0xFEFEFEFE; SHOW(x.l24); SHOW(x.l24 == 0xFFFEFEFE); SHOW(x.l24 = 0x1FFFFFF); SHOW(x.u3 = 13); SHOW(x.u3 += 5); SHOW(x.ull35 = -1); SHOW(-x.u3); SHOW(~x.u3);
  un.f1 = 56374; SHOW(un.f2); SHOW(un.f3); un.f2 = 1; SHOW(un.f1); SHOW(un.f2); un.f3 = 3; SHOW(un.f1);
  x.u32 = 5; SHOW(-x.u32); x.u31 = 5; SHOW(-x.u31); SHOW(x.u32 * 1000000000); SHOW(x.u32 > -1); SHOW(x.u31 > -1);
  SHOW(x.u3 ? x.ull3 : 1); SHOW((x.ull3 = 7, x.ull3) - 8); x.ull3++; SHOW(x.ull3); SHOW(--x.ull3); SHOW(x.ull3-- - 8);
  x.b = 6; SHOW(x.b); x.e = D; SHOW(x.e); SHOW(x.e - 4 < 0);
  return 0;
}
""", """\
x.u3=1 x.s31=1 x.s32=1 x.u31=1 x.u32=0 x.ull3=1 x.ull35=0 x.sll35=1 x.u15=1 x.u32i=0 x.us=1 x.uc=1 x.b=1 x.e=1 p->ull3=1
i % x.u7=-13
x.s7 % x.u7=-13
i % (unsigned)x.u7=44
x.s7 % (unsigned)x.u7=44
(unsigned)x.u7 - 62 > 0=1
x.l24=-65794
x.l24 == 0xFFFEFEFE=1
x.l24 = 0x1FFFFFF=-1
x.u3 = 13=5
x.u3 += 5=2
x.ull35 = -1=34359738367
-x.u3=-2
~x.u3=-3
un.f2=0
un.f3=22
un.f1=56375
un.f2=-1
un.f1=56355
-x.u32=4294967291
-x.u31=-5
x.u32 * 1000000000=705032704
x.u32 > -1=0
x.u31 > -1=1
x.u3 ? x.ull3 : 1=0
(x.ull3 = 7, x.ull3) - 8=-1
x.ull3=0
--x.ull3=7
x.ull3-- - 8=-1
x.b=1
x.e=3
x.e - 4 < 0=1
"""),
    ("unions", r"""
#include <stdio.h>
typedef enum { A, B, C, D } E; enum N { M = -1, Z, P };
union U { unsigned a : 3; int b : 5; long c : 40; unsigned char d : 4; _Bool e : 1; E f : 2; enum N g : 2; struct { unsigned x : 4, y : 4; }; };
union U gu = { 13 }, gb = { .b = 17 }, gx = { .y = 9 }, gc = { .c = -2 }, ga[2] = { { .d = 31 }, 5 };
struct S { char t; union U u; int : 3; union { int : 4; int k : 4; }; } gs = { 'a', { 6 }, { 7 } };
#define SHOW(e) printf("%s=%lld\n", #e, (long long)(e))
int main(void) {
  int i = 13; union U u = { i }, v = { .b = i + 4 }, w; struct S s = { 'b', { .g = M }, { i } }; union U *p = &w;
  SHOW(gu.a); SHOW(gb.b); SHOW(gb.a); SHOW(gx.x); SHOW(gx.y); SHOW(gc.c); SHOW(ga[0].d); SHOW(ga[1].a);
  SHOW(gs.u.a); SHOW(gs.k); SHOW(u.a); SHOW(v.b); SHOW(s.u.g); SHOW(s.k);
  w.c = 0; w.e = 6; SHOW(w.a); p->f = D; SHOW(p->f); SHOW(p->g); p->b = -9; SHOW(p->b); SHOW(p->d); SHOW(p->b += 30); SHOW(++p->b); SHOW(p->b--); SHOW(p->b);
  p->a = 7; SHOW(p->a - 8 < 0); SHOW(p->a++); SHOW(p->a); p->c = 1L << 39; SHOW(p->c); SHOW(p->c < 0);
  p->e = 0; p->e++; SHOW(p->e); p->e++; SHOW(p->e); p->e--; SHOW(p->e);
  SHOW(sizeof(union U)); SHOW((p->a = 3, p->a) * 2.5); SHOW(1 ? p->a : 0u); SHOW((1 ? p->a : 0) - 5 < 0); SHOW(-p->a / 2);
  switch (p->a - 4) { case -1: SHOW(1); }
  long long big = p->a - 9; SHOW(big); double dd = p->a - 9; SHOW(dd); unsigned char *cp = (void *)p; SHOW(cp[p->a - 3] & 7);
  return 0;
}
""", """\
gu.a=5
gb.b=-15
gb.a=1
gx.x=0
gx.y=9
gc.c=-2
ga[0].d=15
ga[1].a=5
gs.u.a=6
gs.k=7
u.a=5
v.b=-15
s.u.g=-1
s.k=-3
w.a=1
p->f=3
p->g=-1
p->b=-9
p->d=7
p->b += 30=-11
++p->b=-10
p->b--=-10
p->b=-11
p->a - 8 < 0=1
p->a++=7
p->a=0
p->c=-549755813888
p->c < 0=1
p->e=1
p->e=1
p->e=0
sizeof(union U)=8
(p->a = 3, p->a) * 2.5=7
1 ? p->a : 0u=3
(1 ? p->a : 0) - 5 < 0=1
-p->a / 2=-1
1=1
big=-6
dd=-6
cp[p->a - 3] & 7=3
"""),
    ("bool-fields", r"""
#include <stdio.h>
struct A { _Bool a : 1, b : 1, c : 1; unsigned d : 3; _Bool e : 1, f : 1, g : 1; int h : 5; _Bool i; _Bool j : 1; } ga = { 1, 0, 7, 5, 0, 2, 1, -3, 9, 4 };
struct __attribute__((packed)) P { _Bool a : 1; unsigned b : 13; _Bool c : 1; long long d : 33; } gp = { 1, 4097, 1, -5 };
union U { _Bool a : 1; _Bool b; unsigned char c; } gu = { 6 };
struct W { _Bool a : 1; long long b : 40; _Bool c : 1; short d; } gw[2] = { { 1, -7, 1, 3 }, { .c = 5 } };
static void show(const char *n, const void *p, int s) { const unsigned char *b = p; printf("%s %d:", n, s); while (s--) printf(" %02x", *b++); puts(""); }
#define S(v) show(#v, &(v), sizeof(v))
int main(void) {
  S(ga); S(gp); S(gu); S(gw);
  int k = 4; struct A a = { k, 0, k, 5, 0, k, 1, -3, k, k }; struct P p = { k, 4097, k, -5 }; union U u = { k }; struct W w = { k, -7, k, 3 };
  a.a = a.a; printf("%d%d%d %d %d%d%d %d %d%d\n", a.a, a.b, a.c, a.d, a.e, a.f, a.g, a.h, a.i, a.j);
  printf("%d %d %d %ld %d %d %ld %d\n", p.a, p.b, p.c, (long)p.d, u.a, w.a, (long)w.b, w.c);
  a.b = 1; a.a = 0; a.c ^= 1; a.f = !a.f; a.g++; a.e--; p.c = 0; p.a &= 0; w.c = k - 4;
  printf("%d%d%d %d %d%d%d %d %d%d\n", a.a, a.b, a.c, a.d, a.e, a.f, a.g, a.h, a.i, a.j);
  printf("%d %d %d %ld %d %ld %d\n", p.a, p.b, p.c, (long)p.d, w.a, (long)w.b, w.c);
  a.a = 0.25; printf("%d %d\n", a.a, (a.b = "x") ? 1 : 0); struct A c = a; printf("%d%d%d %d\n", c.a, c.b, c.c, c.a - 2 < 0);
  return 0;
}
""", """\
ga 4: ad 3b 01 01
gp 6: 03 e0 fd ff ff ff
gu 1: 01
gw 16: f3 ff ff ff ff 03 03 00 00 00 00 00 00 02 00 00
101 5 011 -3 11
1 4097 1 -5 1 1 -7 1
010 5 101 -3 11
0 4097 0 -5 1 -7 0
1 1
110 1
"""),
    ("overlapping-units", r"""
int printf(const char *, ...);
struct W { char a : 1; long long b : 40; char c : 1; short d; } gw[2] = { { -1, -7, -1, 3 }, { .c = -1 } };
struct V { int a : 3; long long b : 50; int c : 5; } gv = { 3, -7, 9 };
_Bool gb = 9, ga[3] = { 4, 0, 2 }; struct { char c; _Bool b; } gs = { 1, 6 }; _Bool gd = 0.5;
static void show(const void *p, int s) { const unsigned char *b = p; while (s--) printf(" %02x", *b++); printf("\n"); }
int main(void) { static _Bool sb = 12; show(gw, sizeof gw); show(&gv, sizeof gv); show(&gb, 1); show(ga, 3); show(&gs, 2); show(&gd, 1); show(&sb, 1); return 0; }
""", """\
 f3 ff ff ff ff 03 03 00 00 00 00 00 00 02 00 00
 cb ff ff ff ff ff 3f 01
 01
 01 00 01
 01 01
 01
 01
"""),
)


@pytest.mark.parametrize("name,source,expected", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_bit_fields_match_the_platform_compiler(name, source, expected, tmp_path):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n") == (
        0, expected), result.stderr


# GNU wide bit-fields retain their nonstandard precision in arithmetic. The
# fixed oracle was obtained with GCC -std=gnu17, rather than assuming Clang's
# distinct wide-field promotion rules. The register carrier is still 64 bits.
WIDE_EXPRESSIONS = r"""
#include <stdio.h>
struct S { unsigned long long a:33,b:40,c:41; signed long long d:40; } x={1,1,1,-2};
int main(int argc,char **argv) {
  unsigned long long ordinary=x.b;
  printf("%llu %llu %llu %llu\n", (unsigned long long)(x.b-2), (unsigned long long)((unsigned long long)x.b-2), (unsigned long long)(-x.b), (unsigned long long)(~x.b));
  printf("%llu %llu %llu %llu\n", (unsigned long long)((argc ? x.b : x.c)-2), (unsigned long long)((argc ? x.b : 1)-2), (unsigned long long)((1 ? x.b : x.c)-2), (unsigned long long)((1 ? x.b : 1ULL)-2));
  printf("%llu %lld %llu %llu\n", (unsigned long long)(x.d+x.b), (long long)(x.d-1), (unsigned long long)(ordinary-2), (unsigned long long)((ordinary=x.b)-2));
  x.b=256;
  printf("%llu %llu %llu\n", (unsigned long long)(x.b<<32), (unsigned long long)((x.b<<32)+1), (unsigned long long)((x.b<<32) | 2));
  x.b=0xffffffffffULL;
  printf("%llu ", (unsigned long long)(x.b+1)); printf("%llu ", (unsigned long long)(++x.b)); printf("%llu ", (unsigned long long)(x.b--)); printf("%llu\n", (unsigned long long)x.b);
  return 0;
}
"""
WIDE_EXPECTED = """\
1099511627775 18446744073709551615 1099511627775 1099511627774
2199023255551 1099511627775 2199023255551 18446744073709551615
1099511627775 -3 18446744073709551615 18446744073709551615
0 1 2
0 0 0 1099511627775
"""


@pytest.mark.parametrize("optimize", [False, True])
def test_gnu_wide_bitfield_expression_precision(optimize, tmp_path):
    unit = TranslationUnit(name="wide.c", path=str(tmp_path / "wide.c"), source=WIDE_EXPRESSIONS)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60, optimize=optimize)
    assert (result.returncode, result.stdout, result.stderr) == (0, WIDE_EXPECTED, "")


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                  "arm64-apple-darwin", "x86_64-pc-windows-msvc"])
@pytest.mark.parametrize("name", ["pr32244-1.c", "pr34971.c"])
def test_wide_bitfield_original_cases_emit_owned_objects(target, name):
    from pathlib import Path
    from pcc.backend.owned_object_emit import emit_owned_object

    path = Path(__file__).resolve().parents[2] / "projects" / "gcc-torture-execute" / name
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit(name, str(path), path.read_text(encoding="utf-8"))],
        base_dir=str(path.parent), cpp_args=["-std=gnu17"], use_system_cpp=False,
        frontend_opt_level=0, use_compile_cache=False,
    )
    ir_text = units[0][1]
    assert "shl i64" in ir_text and "bitfield.precision" in ir_text
    assert "1099511627775" in ir_text
    assert emit_owned_object(ir_text, target)
