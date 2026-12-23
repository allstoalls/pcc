"""Automatic aggregates larger than 4096 bytes, partly initialized.

C11 6.7.9p21 zeroes every element that the initializer does not mention. The
stack is filled with nonzero bytes first, so a missed element is visible.
"""
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAM = r"""
int printf(const char *, ...);
#define COUNT(object) count((const unsigned char *)&object, sizeof(object))
int count(const unsigned char *bytes, unsigned long size) {
    int nonzero = 0; unsigned long i;
    for (i = 0; i < size; i++) nonzero += bytes[i] != 0;
    return nonzero;
}
void fill(int n) {
    char bytes[90000]; int i;
    for (i = 0; i < 90000; i++) bytes[i] = i * n | 1;
    if (bytes[n] == 77) printf("unused");
}
int flat(void) { long long a[1024] = {0}; return COUNT(a); }
int first(void) { long long a[1024] = {-1}; return COUNT(a); }
int last(void) { long long a[1024] = {[1023] = 1}; return COUNT(a) * 10 + (int)a[1023]; }
int nested(void) { long long a[8][256] = {{0}}; return COUNT(a); }
int rows(void) { int a[40][40][3] = {{{1}}, {{2, 3}}}; return COUNT(a) * 100 + a[1][0][1]; }
int bytes(void) { char a[70001] = "ab"; return COUNT(a); }
int record(void) { struct { long long a[600]; int b; } r = {{5}, 6}; return COUNT(r) * 100 + r.b; }
int records(void) { struct { long long a[300]; short b; } r[3] = {{{0}, 1}, {{2}}}; return COUNT(r) * 10 + (int)r[1].a[0]; }
int main(void) {
    int (*tests[8])(void) = {flat, first, last, nested, rows, bytes, record, records}; int i;
    for (i = 0; i < 8; i++) { fill(3); printf("%d ", tests[i]()); }
    printf("\n");
    return 0;
}
"""


def test_large_locals_are_zeroed_past_the_initializer():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout) == (0, "0 8 11 0 303 2 206 22 \n"), result.stderr
