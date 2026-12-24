"""Initializer lists: designators, brace elision and the order of C11 6.7.9p17-20.

A designator starts at the subobject it names and the expressions after it
continue with the next one, also inside a member. A designator for a member of
an anonymous record was dropped, and an expression after a nested designator
went to the next outer member. The results come from the platform compiler.
"""

import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from pcc.frontends.c.parse.c_parser import CParser
from tests.owned_c_corpus import run_owned_c_corpus

PROGRAMS = (
    ("compound-literals", r"""
#include <stdio.h>
typedef union { struct { int a, b; long c; int d; } f; char s[40]; } T;
typedef struct { struct { int a, b; } f; int z; } R;
void show(const char *n, T *t) { printf("%s %d %d %ld %d\n", n, t->f.a, t->f.b, t->f.c, t->f.d); }
int main(void) {
  int i = 1; T t; R r;
  t = (T) { { ++i, 0, 7, 0 } }; show("assign", &t); printf("i=%d\n", i);
  T u = { { ++i, 0, 8, 0 } }; show("init", &u); printf("i=%d\n", i);
  r = (R) { { ++i, 5 }, 6 }; printf("r %d %d %d i=%d\n", r.f.a, r.f.b, r.z, i);
  show("ptr", &(T) { { ++i, 1, 2, 3 } }); printf("i=%d\n", i);
  show("des", &(T) { .f.c = ++i }); printf("i=%d\n", i);
  return 0;
}
""", """\
assign 2 0 7 0
i=2
init 3 0 8 0
i=3
r 4 5 6 i=4
ptr 5 1 2 3
i=5
des 0 0 6 0
i=6
"""),
    ("unions", r"""
#include <stdio.h>
typedef union { struct { int a, b; long c; int d; } f; char s[40]; int w[4]; } T;
typedef union { int first; struct { short x, y; }; struct { int p; union { int q; char r[4]; } n; } g; } A;
void show(const char *n, T *t) { printf("%s %d %d %ld %d\n", n, t->f.a, t->f.b, t->f.c, t->f.d); }
T g1 = { .f.c = 4 }, g2 = { .f.a = 1, .f.b = 2, 3 }, g3 = { .s = "abc", .f.d = 9 }, g4 = { .f = { 1, 2, 3, 4 }, .f.b = 7 };
T g5[2] = { [1].f.b = 5, [0] = { .w[2] = 6 } };
A h1 = { .y = 3 }, h2 = { .g.n.r[1] = 'x' }, h3 = { .g.p = 2, .g.n.q = 8 };
int main(void) {
  int i = 1;
  show("g1", &g1); show("g2", &g2); show("g3", &g3); show("g4", &g4); show("g5", &g5[1]); printf("%d %d\n", g5[0].w[2], g5[0].w[0]);
  printf("%d %d %d %c %d %d\n", h1.x, h1.y, h2.g.p, h2.g.n.r[1], h3.g.p, h3.g.n.q);
  show("des", &(T) { .f.c = ++i }); printf("i=%d\n", i);
  show("two", &(T) { .f.a = ++i, .f.d = ++i }); printf("i=%d\n", i);
  T u = { .f.b = i, i + 1 }; show("next", &u);
  T v = { .f = { 5, 6, 7, 8 }, .f.c = i }; show("override", &v);
  A a = { .y = i }, b = { .g.n.q = i, .g.p = 1 };
  printf("%d %d %d %d\n", a.x, a.y, b.g.p, b.g.n.q);
  return 0;
}
""", """\
g1 0 0 4 0
g2 1 2 3 0
g3 0 0 0 9
g4 1 7 3 4
g5 0 5 0 0
6 0
0 3 0 x 2 8
des 0 0 2 0
i=2
two 3 0 0 4
i=4
next 0 4 5 0
override 5 6 4 8
0 4 1 4
"""),
    ("anonymous-members", r"""
#include <stdio.h>
typedef struct { int k; struct { int x, y; }; union { int u; char c[4]; }; int z; } S;
S a = { .y = 3, 7, 9 }, b = { .x = 1, .z = 4, .c = "hi" };
S t[2] = { [1].y = 8 };
int main(void) {
  int i = 5;
  S l = { .y = i, .u = i + 1 };
  printf("%d %d %d %d %d\n", a.k, a.x, a.y, a.u, a.z);
  printf("%d %d %d %s %d\n", b.k, b.x, b.y, b.c, b.z);
  printf("%d %d\n", t[1].x, t[1].y);
  printf("%d %d %d %d %d\n", l.k, l.x, l.y, l.u, l.z);
  return 0;
}
""", """\
0 0 3 7 9
0 1 0 hi 4
0 8
0 0 5 6 0
"""),
    ("positions-after-a-designator", r"""
#include <stdio.h>
typedef struct { struct { int a, b; } f; int z; int y; } S;
typedef struct { int a; int b[2]; struct { int c, d; } e; int g; } E;
S s1 = { .f.a = 1, 2, 3 }, s2 = { .f.b = 1, 2, 3 }, s3 = { .f = { 1 }, 2, .f.b = 7, 8 };
E e1 = { .a = 1, 2, 3, 4, 5, 6 }, e2 = { .b[1] = 5, 6, 7, 8 }, e3 = { .b = { 1, 2 }, { 3 }, 4 };
S t[2] = { [0].f.b = 4, 5, 6, 7 };
void s(S *p) { printf("%d %d %d %d\n", p->f.a, p->f.b, p->z, p->y); }
void e(E *p) { printf("%d %d %d %d %d %d\n", p->a, p->b[0], p->b[1], p->e.c, p->e.d, p->g); }
int main(void) {
  int i = 4;
  s(&s1); s(&s2); s(&s3); e(&e1); e(&e2); e(&e3); s(t); s(t + 1);
  S l = { .f.a = i, i + 1, i + 2 }; E m = { .a = i, 1, 2, 3, i }; s(&l); e(&m);
  return 0;
}
""", """\
1 2 3 0
0 1 2 3
1 7 8 0
1 2 3 4 5 6
0 0 5 6 7 8
0 1 2 3 0 4
0 4 5 6
7 0 0 0
4 5 6 0
4 1 2 3 4 0
"""),
    ("arrays-and-overrides", r"""
#include <stdio.h>
#include <string.h>
struct P { int x, y; }; struct B { unsigned a : 3; int : 5; unsigned b : 8; int c; };
struct P arr[] = { [2].x = 1, 2, 3, 4, [0] = { 9, 8 } };
int m[][3] = { { 1 }, [2][1] = 5, 6, 7 }, r[] = { 1, [2 ... 4] = 7, 8 };
struct B b1 = { 1, 2, 3 }, b2 = { .b = 4, 5 };
struct { char s[4]; struct P p; } st[] = { { "ab", 1, 2 }, "cd", 3, 4, [2].p.y = 5, [2].s = "ef" };
struct F { int n; int tail[]; } fl = { .n = 2, .tail = { 5, 6 } };
struct W { struct P p; int z; } w = { .p = { 1, 2 }, .p.y = 3, 4 };
union { struct P p; int v[4]; } un[2] = { [1].v[1] = 2, 3, [0].p.y = 6 };
const char *names[] = { [1] = "one", "two" };
int main(void) {
  int i; int k = 3; struct P q = { 7, 8 }; struct W l = { .p = q, k }; struct P la[] = { [1].y = k, k + 1 };
  for (i = 0; i < sizeof arr / sizeof *arr; i++) printf("%d,%d ", arr[i].x, arr[i].y);
  printf("| %d\n", (int)(sizeof m / sizeof *m));
  for (i = 0; i < 12; i++) printf("%d ", ((int *)m)[i]); for (i = 0; i < sizeof r / sizeof *r; i++) printf("%d ", r[i]);
  printf("\n%d %d %d %d %d %d\n", b1.a, b1.b, b1.c, b2.a, b2.b, b2.c);
  for (i = 0; i < 3; i++) printf("%s %d %d ", st[i].s, st[i].p.x, st[i].p.y);
  printf("\n%d %d %d %d %d %d\n", fl.n, fl.tail[1], w.p.x, w.p.y, w.z, (int)(sizeof names / sizeof *names));
  printf("%d %d %d %d %s %s\n", un[1].v[0], un[1].v[1], un[1].v[2], un[0].p.y, names[1], names[2]);
  printf("%d %d %d %d %d %d %d\n", l.p.x, l.p.y, l.z, (int)(sizeof la / sizeof *la), la[1].x, la[1].y, la[2].x);
  return 0;
}
""", """\
9,8 0,0 1,2 3,4 | 4
1 0 0 0 0 0 0 5 6 7 0 0 1 0 7 7 7 8
1 2 3 0 4 5
ab 1 2 cd 3 4 ef 0 5
2 6 1 3 4 3
0 2 3 6 one two
7 8 3 3 0 3 4
"""),
    ("unnamed-bit-fields", r"""
#include <stdio.h>
struct B { int : 4; unsigned a : 3; int : 5; unsigned b : 8; int : 0; int c; };
struct N { struct B b; int z; };
struct B g[2] = { 1, 2, 3, 4, 5, 6 }; struct N n = { 1, 2, 3, 4 };
int main(void) {
  int k = 5; struct B l = { k, k + 1, k + 2 }; struct N m = { { k, 1 }, 2 };
  printf("%d %d %d %d %d %d\n", g[0].a, g[0].b, g[0].c, g[1].a, g[1].b, g[1].c);
  printf("%d %d %d %d\n", n.b.a, n.b.b, n.b.c, n.z);
  printf("%d %d %d %d %d %d %d\n", l.a, l.b, l.c, m.b.a, m.b.b, m.b.c, m.z);
  return 0;
}
""", """\
1 2 3 4 5 6
1 2 3 4
5 6 7 5 1 0 2
"""),
)


@pytest.mark.parametrize("name,source,expected", PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_initialized_objects_match_the_platform_compiler(name, source, expected, tmp_path):
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=source)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n") == (
        0, expected), result.stderr


@pytest.mark.parametrize("source", (
    "struct s { int a; } v = { .missing = 1 };",
    "int v[2] = { [2] = 1 };",
    "int v[2] = { [-1] = 1 };",
))
def test_a_designator_without_a_subobject_is_an_error(source):
    with pytest.raises(CodegenError, match="designator"):
        CCodeGenerator().generate_code(CParser().parse(source, "main.c"))
