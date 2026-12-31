"""One structure or union definition without a tag gives all its declarators the same type.

C11 6.7.2.1p8: the declaration list declares one type, so the objects can be
assigned to each other. The expected values are the ones Clang and GCC produce.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PROGRAMS = {
    "block-scope": (
        "int f(int k){struct {int base; int len;} best, cur, *p = &cur; best.base=1; cur.base=k; cur.len=4; best=cur;\n"
        "p->len += best.base; return best.base*100 + best.len*10 + cur.len;}\n"
        "int run(void){return f(3);}", 347),
    "unions": (
        "int run(void){union {int a; char b;} u, v[2]; u.a=7; v[1]=u; return v[1].a;}", 7),
    "file-scope": (
        "static struct {int a; long b;} s1 = {1, 2}, s2;\n"
        "int run(void){s2=s1; return s2.a*10 + (int)s2.b;}", 12),
    "typedefs": (
        "typedef struct {int z;} T, *TP;\n"
        "int run(void){T t={5}; TP p=&t; T u=*p; return u.z;}", 5),
    "members": (
        "struct O {struct {int m;} i, j;};\n"
        "int run(void){struct O o; o.i.m=3; o.j=o.i; return o.j.m;}", 3),
    "bit-fields": (
        "int run(void){struct {unsigned a:3; unsigned b:7;} x, y; x.a=5; x.b=99; y=x; return y.a*1000 + y.b;}", 5099),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_declarators_share_the_type(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c("int printf(const char *, ...);\n" + program
                                     + '\nint main(void) { printf("%d\\n", run()); return 0; }\n')
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{expected}\n"
