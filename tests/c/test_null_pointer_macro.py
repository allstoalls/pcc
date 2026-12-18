"""`NULL` of pcc's C headers is a pointer.

A variadic function reads a pointer, so `f(a, NULL)` must pass one. With
`#define NULL 0` the call stored four bytes of the eight and CPython's
PyObject_CallFunctionObjArgs(f, a, NULL) read past its arguments.
"""
import pytest

from pcc.frontends.c.preprocessor import preprocess
from tests.owned_c_execution import compile_and_run_owned_c

VARIADIC = r'''
#include <stdarg.h>
#include <stddef.h>
static int count(const char *first, ...) {
    va_list ap;
    const char *p = first;
    int n = 0;
    va_start(ap, first);
    while (p && n < 20) { n++; p = va_arg(ap, const char *); }
    va_end(ap);
    return n;
}
static long fill(int n, ...) {
    va_list ap;
    long sum = 0;
    va_start(ap, n);
    while (n--) sum += va_arg(ap, long);
    va_end(ap);
    return sum;
}
int main(void) {
    if (fill(10, -1L, -1L, -1L, -1L, -1L, -1L, -1L, -1L, -1L, -1L) != -10) return 1;
    if (count("a", "b", NULL) != 2) return 2;
    if (count("a", "b", "c", "d", "e", "f", "g", "h", "i", NULL) != 9) return 3;
    return 0;
}
'''

CONVERSIONS = r'''
#include <stddef.h>
struct ops { int (*call)(int); const char *name; void *data; };
static struct ops table[] = {{NULL, NULL, NULL}, {.name = "x", .call = NULL}, {NULL}};
static int (*function)(int) = NULL;
static const void *const constant = NULL;
static int same(int x) { return x; }
static int *pick(int c, int *p) { return c ? p : NULL; }
static int *other(int c, int *p) { return c ? NULL : p; }
static int (*choose(int c))(int) { return c ? same : NULL; }
int main(void) {
    int v = 7, *p = &v;
    if (sizeof(NULL) != sizeof(void *)) return 1;
    if (function != NULL || constant || table[0].call != NULL || table[1].name[0] != 'x') return 2;
    if (*pick(1, p) != 7 || pick(0, p) != NULL || *other(0, p) != 7 || other(1, p)) return 3;
    if (choose(1)(3) != 3 || choose(0) != NULL) return 4;
    if (NULL) return 5;
    p = NULL;
    if (!(p == NULL) || (v && NULL) || (int *)NULL != p) return 6;
    return !!NULL;
}
'''


@pytest.mark.parametrize('source', (VARIADIC, CONVERSIONS), ids=('variadic', 'conversions'))
def test_null_is_a_pointer_in_every_context(source):
    result = compile_and_run_owned_c(source)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize('header', ('stddef.h', 'stdio.h', 'stdlib.h', 'string.h', 'time.h', 'locale.h', 'wchar.h'))
def test_every_header_that_defines_null_makes_it_a_pointer(header):
    text = preprocess('#include <' + header + '>\nint *p = NULL;\n')
    assert text.rstrip().endswith('int *p = ((void *)0);')
