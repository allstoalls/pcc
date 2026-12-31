"""Local arrays whose initializer is a long list of literals start as a copy of read-only data."""
import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.parse.c_parser import CParser
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAM = r"""
int printf(const char *, ...);
struct pair { short a; unsigned char b; };
int bits(void) {
    const struct { const unsigned int length: 11; } index[] = {
        {6}, {2}, {232}, {64}, {54}, {1978}, {36}, {179}, {61}, {48}, {56}, {1}, {1}, {1}, {1}, {1}, {2047}};
    int sum = 0;
    for (unsigned i = 0; i < sizeof(index) / sizeof(index[0]); i++) sum += index[i].length;
    return sum * 100 + sizeof(index) / sizeof(index[0]);
}
int changed(int add) {
    int a[20] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, -17};
    int sum = 0;
    a[3] += add; a[19] += add;
    for (int i = 0; i < 20; i++) sum += a[i];
    return sum;
}
int nested(void) {
    long long a[17][3] = {{1, 2, 3}, {4}, {0, 5}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {0}, {6, 7, -8}};
    long long sum = 0;
    for (int i = 0; i < 17; i++) for (int j = 0; j < 3; j++) sum = sum * 3 + a[i][j];
    return (int)(sum % 100003);
}
int records(void) {
    struct pair a[18] = {{1, 'a'}, {-2, 200}, {3}, {4, 4}, {5, 5}, {6, 6}, {7, 7}, {8, 8}, {9, 9}, {10, 10}, {11, 11},
                         {12, 12}, {13, 13}, {14, 14}, {15, 15}, {16, 16}};
    int sum = 0;
    for (int i = 0; i < 18; i++) sum = sum * 7 % 10007 + a[i].a + a[i].b;
    return sum;
}
double floating(void) {
    double a[] = {0.5, 1.5, -2.5, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15e2};
    float b[16] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 0.25f};
    return a[2] + a[15] + b[15] + b[0];
}
int converted(void) {
    int a[16] = {(int)2.75, -(int)3.5, (unsigned char)300, (int)(short)65535, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, (int)-1.5f};
    int sum = 0;
    for (int i = 0; i < 16; i++) sum = sum * 3 + a[i];
    return sum;
}
int main(void) {
    printf("%d %d %d %d ", bits(), changed(100), changed(0), changed(100));
    printf("%d %d %g %d\n", nested(), records(), floating(), converted());
    return 0;
}
"""


def test_tables_are_fresh_copies():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout) == (0, "476817 319 119 319 17019 6256 1498.75 84366239\n"), result.stderr


@pytest.mark.parametrize("body, tables", [
    ("int a[16] = {1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,-16}; return a[i];", 1),
    ("int a[15] = {1,2,3,4,5,6,7,8,9,10,11,12,13,14,15}; return a[i];", 0),
    ("int a[16] = {1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,i}; return a[i];", 0),
    ("int a[16] = {(int)1.5,2,3,4,5,6,7,8,9,10,11,12,13,14,15,(int)(char)300}; return a[i];", 1),
    ("typedef int *P; P a[16] = {(P)0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0}; return a[i] == 0;", 0),
    ("volatile int a[16] = {1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16}; return a[i];", 0),
], ids=["literals", "short", "computed", "converted", "pointers", "volatile"])
def test_only_long_literal_lists_become_tables(body, tables):
    source = "int f(int i) { " + body + " }"
    codegen = CCodeGenerator()
    codegen.generate_code(CParser().parse(source, "table.c"))
    assert str(codegen.module).count("@localtable") == 2 * tables  # its definition and its one use
