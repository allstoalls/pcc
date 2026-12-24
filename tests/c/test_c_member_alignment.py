"""Alignment that attributes give to records and members.

A record aligned to eight bytes with a less aligned body was placed by that
body wherever it was nested, in an array or on the stack. The results come from
the platform compiler.
"""

import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from pcc.frontends.c.parse.c_parser import CParser
from tests.owned_c_corpus import run_owned_c_corpus

PROGRAMS = (
    ("nested", r"""
int printf(const char *, ...);
struct __attribute__((packed)) P { long long a; }; struct Q { char c; struct P p; char d; } gq = { 1, { 2 }, 3 }, aq[2] = { { 4, { 5 }, 6 }, { 7, { 8 }, 9 } };
struct __attribute__((packed)) PP { void *p; }; struct R { char c[8]; struct PP p; } gr = { { 1 }, { &gq } };
struct A2 { short x; } __attribute__((aligned(4))); struct B2 { char c; struct A2 a[2]; char d; } gb = { 1, { { 2 }, { 3 } }, 4 };
struct A8 { short x; short y; } __attribute__((aligned(8))); struct B8 { short s; struct A8 a; struct A8 *p; } gb8 = { 1, { 2, 3 }, &gb8.a };
union U8 { char c; short s; } __attribute__((aligned(8))); struct C8 { char c; union U8 u; } gc = { 1, { 2 } };
struct D { struct { int i; } __attribute__((aligned(8))) in; int j; } gd = { { 1 }, 2 };
static void show(const char *n, const void *p, int s) { const unsigned char *b = p; printf("%s %d %d:", n, s, (int)((unsigned long)p & 7)); while (s--) printf(" %02x", *b++); printf("\n"); }
#define S(v) show(#v, &(v), sizeof(v))
struct B8 f(struct B8 b, struct A8 a, struct Q q) { b.a.x += a.y; b.s += q.p.a; return b; }
int main(void) {
  S(gq); S(aq); S(gr.c); printf("%d\n", gr.p.p == &gq); S(gb); S(gb8.a); S(gb8.s); printf("%d\n", gb8.p == &gb8.a); S(gc); S(gd);
  struct Q lq = gq; struct B8 lb = f(gb8, (struct A8){ 5, 6 }, lq); struct A8 la[3] = { { 1, 2 }, { 3, 4 }, { 5, 6 } }; struct C8 lc = gc;
  lq.p.a++; S(lq.c); S(lq.p); S(lq.d); S(lb.s); S(lb.a.x); S(la[1].x); S(la[2].y); S(lc.u.s); printf("%d %d\n", (int)sizeof lb, (int)sizeof la);
  return 0;
}
""", """\
gq 10 0: 01 02 00 00 00 00 00 00 00 03
aq 20 2: 04 05 00 00 00 00 00 00 00 06 07 08 00 00 00 00 00 00 00 09
gr.c 8 0: 01 00 00 00 00 00 00 00
1
gb 16 0: 01 00 00 00 02 00 00 00 03 00 00 00 04 00 00 00
gb8.a 8 0: 02 00 03 00 00 00 00 00
gb8.s 2 0: 01 00
1
gc 16 0: 01 00 00 00 00 00 00 00 02 00 00 00 00 00 00 00
gd 16 0: 01 00 00 00 00 00 00 00 02 00 00 00 00 00 00 00
lq.c 1 0: 01
lq.p 8 1: 03 00 00 00 00 00 00 00
lq.d 1 1: 03
lb.s 2 0: 03 00
lb.a.x 2 0: 08 00
la[1].x 2 0: 03 00
la[2].y 2 2: 06 00
lc.u.s 2 0: 02 00
24 24
"""),
    ("queries", r"""
int printf(const char *, ...);
struct s1 { int __attribute__((aligned(8))) a; };
struct { char c; struct s1 m; } v; char pad1 = 1; struct s1 w; char pad2 = 1; struct s1 iw = { 3 }; static struct s1 sw; char p3 = 1; struct s1 aw[2] = { { 1 }, { 2 } };
struct { char c; struct s1 m; } iv = { 1, { 2 } };
struct o { char c; int d[3] __attribute__((aligned(16))); } o1; char p4 = 2; struct o o2 = { 1, { 2 } };
void func(void) __attribute__((aligned(4))); void func(void) {} void plain(void) {}
__attribute__((aligned(2))) int sfn(int x) { return x; } int (*fp)(int) = sfn;
#define A(x) printf("%s %d %d\n", #x, (int)__alignof__(x), (int)((unsigned long)&x & (__alignof__(x) - 1)))
int main(void) {
  A(v); A(v.m); A(w); A(iw); A(sw); A(aw); A(iv); A(iv.m); A(o1); A(o2); A(o2.d);
  struct s1 lw; struct { char c; struct s1 m; } lv; A(lw); A(lv.m);
  printf("%d %d %d\n", (int)sizeof v, (int)sizeof o1, (int)sizeof aw);
  func(); return sfn(0);
}
""", """\
v 8 0
v.m 8 0
w 8 0
iw 8 0
sw 8 0
aw 8 0
iv 8 0
iv.m 8 0
o1 16 0
o2 16 0
o2.d 16 0
lw 8 0
lv.m 8 0
16 32 16
"""),
)


@pytest.mark.parametrize("name,source,expected", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_aligned_records_match_the_platform_compiler(name, source, expected, tmp_path):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n") == (
        0, expected), result.stderr


@pytest.mark.parametrize("source", (
    "void f(void) __attribute__((aligned(256))); int main(void) { return 0; }",
    "__attribute__((aligned(64))) int f(void) { return 0; }",
))
def test_an_over_aligned_function_is_a_reported_gap(source):
    with pytest.raises(CodegenError, match=r"GNU aligned\(\d+\) on function 'f'"):
        CCodeGenerator().generate_code(CParser().parse(source, "main.c"))
