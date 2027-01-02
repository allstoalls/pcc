"""Addresses inside unions and packed records of static storage, and array compound literals.

pcc gives a union the IR type ``{iN, [n x i8]}`` and a packed record a byte
array. Neither has a place for the address of an object at any other offset
than the head's, and the object became zero without a diagnostic. An array
compound literal as a pointer's initializer gave the pointer its first
element's value. GCC prints every line of OUTPUT too.
"""
import platform

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.owned_c_execution import compile_and_run_owned_c

TARGETS = ("arm64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
           "x86_64-pc-windows-msvc", "wasm64-unknown-unknown")

PROGRAM = r"""
#include <stdio.h>
#include <string.h>
typedef __INTPTR_TYPE__ word;
static int a, b, c[4];
static int one(void) { return 1; }
union N { word words[3]; struct { int n; int *p; } at; struct { int *p, *q, *r; } all; };
struct H { char tag; union N n; short end; };
union N tail = {.at = {7, &b}};
union N full = {.all = {&a, &c[2], c}};
union N table[3] = {{.at = {1, &a}}, {.all = {&a, &b, 0}}, {{4, 5, 6}}};
struct H nested[2] = {{'x', {.at = {3, &c[1]}}, -1}, {'y', {{1, 2, 3}}, -2}};
union N *inside[] = {&table[1], &nested[1].n, table + 2};
short *last = &nested[1].end;
struct F { int n; union N u[]; };
struct F flexible = {2, {{.at = {1, &a}}, {.at = {2, &b}}}};
union W { word v[2]; struct { char k; word where; } s; };
union W where = {.s = {9, (word)&c[3]}};
union W moved = {.s = {9, (word)&c[1] + sizeof(int)}};
struct V { int tag; union { struct { const char *p; int n; } text; double d; int (*f)(void); } u; };
static const struct V values[] = {{1, {{"abc", 3}}}, {2, {.d = 1.5}}, {3, {.f = one}}};
union D { struct { float f; double d; void *p; } m; word z[3]; } mixed = {{1.5f, -2.25, &c[3]}};
union T { __WCHAR_TYPE__ w[4]; word z[2]; } wide = {L"ab"};
union I { void *p; word z; } number = {(void *)5};
_Alignas(64) union N lined = {.at = {7, &b}};
struct L { const char *const *names; int n; } list = {(const char *const[]){"p", "q", 0}, 2};
int *ints = (int[]){[2] = 9, 8};
int *past = (int[]){4, 5, 6} + 1;
int **boxed = (int *[]){&a, c + 3};
int *const same = (int *){&c[2]};
struct Node { int v; struct Node *next; } *chain = &(struct Node){1, &(struct Node){2, 0}};
static int total(struct L s) { return s.n + (int)strlen(s.names[s.n - 1]); }
struct S { int n; const int *v; };
static int sum(struct S s) { int t = 0; for (int i = 0; i < s.n; i++) t += s.v[i]; return t; }
int main(void) {
    static union N local = {.at = {8, &c[3]}};
    struct S held = {3, (const int[]){4, 5, 6 + a}}, pair[2] = {{1, (int[]){7}}, {2, (int[]){8, 9}}};
    int narrow = (signed char){300}, *automatic = (int[]){1, 2, 3}, *row[2] = {(int[]){3, 4}, (int[2]){5}};
    printf("%d %d\n", tail.at.n == 7 && tail.at.p == &b, full.all.p == &a && full.all.q == c + 2 && full.all.r == c);
    printf("%d %d %d\n", table[0].at.p == &a, table[1].all.q == &b && !table[1].all.r, table[2].words[2] == 6);
    printf("%d %d\n", nested[0].tag == 'x' && nested[0].n.at.p == c + 1 && nested[0].end == -1,
           nested[1].n.words[1] == 2 && *last == -2);
    printf("%d\n", inside[0]->all.q == &b && inside[1]->words[2] == 3 && inside[2]->words[0] == 4);
    printf("%d %d\n", flexible.u[0].at.p == &a, flexible.u[1].at.p == &b && flexible.u[1].at.n == 2);
    printf("%d %d\n", where.s.k == 9 && where.s.where == (word)&c[3], moved.s.where == (word)&c[2]);
    printf("%s %d %.1f %d\n", values[0].u.text.p, values[0].u.text.n, values[1].u.d, values[2].u.f());
    printf("%.1f %.2f %d\n", mixed.m.f, mixed.m.d, mixed.m.p == &c[3]);
    printf("%d %d %d\n", wide.w[0] == L'a' && wide.w[1] == L'b' && !wide.w[2], (int)number.z, (int)((word)&lined % 64));
    printf("%d %d %d %d\n", total(list), ints[2] + ints[3], *past, narrow);
    printf("%d %d %d\n", boxed[0] == &a && boxed[1] == c + 3, same == c + 2, chain->v * 10 + chain->next->v);
    ints[0] = 3; /* The unnamed object can be written. */
    printf("%d %d\n", local.at.p == c + 3, ints[0]);
    printf("%d %d %d %d %d\n", sum(held), sum(pair[1]), sum((struct S){2, (int[]){10, 20}}), automatic[2], row[0][1] + row[1][0]);
    return 0;
}
"""
OUTPUT = """1 1
1 1 1
1 1
1
1 1
1 1
abc 3 1.5 1
1.5 -2.25 1
1 5 0
3 17 5 44
1 1 12
1 3
15 17 30 3 9
"""

PACKED = r"""
#include <stdio.h>
static int one(void) { return 1; }
static int two(void) { return 2; }
#pragma pack(push, 1)
struct P { char c; int (*f)(void); short s; const char *name; unsigned bits : 5; };
#pragma pack(pop)
static struct P ops[] = {{1, one, 300, "one", 17}, {2, two, -4, "two", 3}, {3}};
static struct P *second = &ops[1];
int main(void) {
    printf("%d %d %s %d %zu\n", ops[0].f(), ops[0].s, ops[0].name, ops[0].bits, sizeof(struct P));
    printf("%d %d %s %d %d\n", second->f(), second->s, second->name, second->bits, ops[2].c + !ops[2].f);
    return 0;
}
"""

LONG_DOUBLE = r"""
#include <stdio.h>
static long double widened = 0.1, literal = 0.1L, single = 0.1f, added = 0.1L + 0.2L, third = 1.0L / 3, whole = 5;
static union { long double d; unsigned char bytes[16]; } u = {-0.3L};
static void show(const void *p) {
    for (int i = 9; i >= 0; i--) printf("%02x", ((const unsigned char *)p)[i]);
    printf("\n");
}
int main(void) {
    show(&widened); show(&literal); show(&single); show(&added); show(&third); show(&whole); show(&u);
    return 0;
}
"""


def _object(source, target, tmp_path):
    evaluator = CEvaluator(backend="self", target_triple=target)
    source = source.replace("#include <stdio.h>", "int printf(const char *, ...);")
    source = source.replace("#include <string.h>", "__SIZE_TYPE__ strlen(const char *);")
    (_name, text, *_rest), = evaluator.compile_translation_units([TranslationUnit("unit.c", str(tmp_path), source)])
    return text, emit_owned_object(text, target)


def test_static_addresses_reach_the_program():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout) == (0, OUTPUT), result.stderr


@pytest.mark.parametrize("target", TARGETS)
def test_every_target_writes_the_addresses(target, tmp_path):
    text, data = _object(PROGRAM, target, tmp_path)
    assert data
    image, = [line for line in text.splitlines() if line.startswith("@full = ")]
    assert image.count("ptr @") == 3 and image.endswith(", align 8")


# An instruction set or object format with aligned relocations refuses this record.
@pytest.mark.skipif(platform.machine().lower() not in ("x86_64", "amd64"), reason="the addresses are not aligned")
def test_a_packed_record_holds_addresses():
    result = compile_and_run_owned_c(PACKED)
    assert (result.returncode, result.stdout) == (0, "1 300 one 17 20\n2 -4 two 3 4\n"), result.stderr


@pytest.mark.pcc_gate(platforms=("linux",))
@pytest.mark.skipif(platform.machine().lower() not in ("x86_64", "amd64"), reason="an x87 format")
def test_long_double_constants_keep_their_precision():
    result = compile_and_run_owned_c(LONG_DOUBLE)
    assert (result.returncode, result.stdout.split()) == (0, [
        "3ffbccccccccccccd000", "3ffbcccccccccccccccd", "3ffbcccccd0000000000", "3ffd999999999999999a",
        "3ffdaaaaaaaaaaaaaaab", "4001a000000000000000", "bffd999999999999999a"]), result.stderr


@pytest.mark.parametrize("declaration", (
    "int f(void); union { struct { int n; int v; } s; long long z; } u = {{1, f()}};",
    "int x; union { struct { int n; int v; } s; long long z; } u = {{1, x}};",
    "int x; struct __attribute__((packed)) { char c; int v; } s = {1, x};",
    "int x; struct { int a : 4, b : 4; } s = {1, x};",
    "int x; union { double d; long long z; } u = {x};",
    "int x; union { short s[2]; int *p; } u = {(short)(long long)&x};",
    "struct S { int v; } a; union { struct S s; long long z; } u = {a};",
))
def test_an_initializer_that_is_not_constant_is_an_error(declaration, tmp_path):
    with pytest.raises(Exception, match="constant"):
        _object(declaration, "x86_64-unknown-linux-gnu", tmp_path)


@pytest.mark.parametrize("body, message", (
    ("3 = 4;", "lvalue"),
    ("int x; (x + 1) = 4;", "lvalue"),
    ("3 += 4;", "lvalue"),
))
def test_an_assignment_needs_an_lvalue(body, message, tmp_path):
    with pytest.raises(Exception, match=message):
        _object("int main(void) { " + body + " return 0; }", "x86_64-unknown-linux-gnu", tmp_path)
