"""Static pointer initializers accept integer constants converted to pointers.

GCC and Clang accept ``(void *)(long)5`` as an address constant in a static
initializer.  The constant builder handled only the null pointer constant and
rejected every other value with "pointer initializer is not a compile-time
constant".
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus


SOURCE = r"""
#include <stdio.h>

struct entry {
    const char *name;
    void *tag;
};

static struct entry table[] = {
    { "five", (void *)(long)5 },
    { "null", (void *)0 },
    { "ones", (void *)(unsigned long)-1 },
};

static void *direct = (void *)(long)(3 * 7);

int main(void) {
    printf("%ld %d %d %ld\n", (long)table[0].tag, table[1].tag == 0,
           table[2].tag == (void *)(unsigned long)-1, (long)direct);
    return 0;
}
"""


@pytest.mark.parametrize("backend", [pytest.param(None, id="default-self"), pytest.param("self", id="explicit-self")])
def test_integer_constant_pointer_initializers(tmp_path, backend):
    unit = TranslationUnit(
        name="main.c", path=str(tmp_path / "main.c"), source=SOURCE
    )
    if backend == "self":
        evaluator = CEvaluator(backend="self", allow_unimplemented_backend=True)
    else:
        evaluator = CEvaluator()
    result = run_owned_c_corpus(
        evaluator, [unit], timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "5 1 1 21\n"


ADDRESS_SOURCE = r"""
#include <stdio.h>
int v[4] = {1,2,3,4};
int m[2][3] = {{1,2,3},{4,5,6}};
struct N { int a; int b[3]; struct { char c; long d[2]; } in; } n[2] = {{1,{2,3,4},{'x',{7,8}}},{5,{6,7,8},{'y',{9,10}}}};
char *bytes = (char *)v + 4;
char *third = &((char *)v)[8];
int *row = m[1];
int *cell = m[1] + 2;
int *cell2 = *(m + 1) + 1;
int *cell3 = &m[0][0] + 4;
long *d = n[1].in.d + 1;
int *b = (n + 1)->b;
int *b2 = &(&n[0])->b[2];
struct N *last = n + 1;
struct N *first = &n[2] - 2;
int f(void) { return 77; }
int (*fp)(void) = f; int (*fq)(void) = &f; void *fv = (void *)f;
int *pick = sizeof(int) == 4 ? v + 3 : 0;
int *one = 1 + v;
int *flip = &2[v];
char *none = (char *)0; void *five = (void *)(long)5; char *star = &*(char *)0;
static long long gap = (long long)&v[2];
const int *const table[] = { v, v + 1, &v[2], *&v + 3 };
struct P { const char *s; int *i; } ps[] = { { "abc" + 1, v + 1 }, { 0, m[1] } };
int main(void) {
    static int *local = v + 2; static char *lit = "qrs" + 1;
    printf("%d %d %d %d %d %d\n", *(int *)bytes, *(int *)third, *row, *cell, *cell2, *cell3);
    printf("%ld %d %d %d %d\n", *d, *b, *b2, last->a, first->a);
    printf("%d %d %d %d %d %d\n", fp(), fq(), fv == (void *)f, *pick, *one, *flip);
    printf("%d %ld %d %d\n", none == 0, (long)five, star == 0, gap == (long long)(v + 2));
    printf("%d %d %d %d %s %d %d %d %d %s\n", *table[0], *table[1], *table[2], *table[3], ps[0].s, *ps[0].i, ps[1].s == 0, *ps[1].i, *local, lit);
    return 0;
}
"""
ADDRESS_OUTPUT = """\
2 3 4 6 5 5
10 6 4 5 1
77 77 1 4 2 3
1 5 1 1
1 2 3 4 bc 2 1 4 3 rs
"""


def test_address_constants_with_offsets(tmp_path):
    # Every form of C11 6.6p9 that moves an address. ``char *q = p + 4;`` was
    # compiled to a null pointer, and ``&((char *)v)[8]`` counted ints.
    unit = TranslationUnit(name="main.c", path=str(tmp_path / "main.c"), source=ADDRESS_SOURCE)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, ADDRESS_OUTPUT, "")


@pytest.mark.parametrize("declaration", [
    "int *q; int *r = q + 1;", "int a[2], i; int *r = a + i;", "int x; int *r = &x + x;",
])
def test_pointer_initializer_that_is_not_constant_is_refused(declaration):
    unit = TranslationUnit(name="main.c", path="main.c", source=declaration)
    with pytest.raises(ValueError, match="compile-time constant"):
        CEvaluator().compile_translation_units([unit], use_system_cpp=False)
