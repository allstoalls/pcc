"""A union member whose class has a base keeps the union's implicit constructors, N4659 [class.ctor], [class.union]."""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('members', 1915790805, r'''
#include <stdio.h>
''' + RECORDER + r'''
struct B { int a; };
struct D : B { int b; };
union U { D d; long c; };
struct E { union { D d; int k; }; int z; };
static U s;
int cpp_test_entry() {
  U u; u.c = 0; u.d.b = 4; u.d.a = 3; U v = u; E e; e.d.a = 5; e.z = 1; E f = e; f = e; printf("%d %d %d %d %d\n", s.d.a, v.d.a, v.d.b, f.d.a, (int)sizeof(E));
  return recorded();
}
'''),
    ('traits', 1751910137, r'''
#include <stdio.h>
#include <type_traits>
''' + RECORDER + r'''
struct B { int a; };
struct D : B { int b; };
struct Dtor : B { ~Dtor() {} };
struct Defaulted : B { Defaulted() = default; int c; };
struct Ctor { Ctor() {} int a; };
struct DCtor : Ctor { int b; };
struct DM : B { int d = 1; };
struct V { virtual void f() {} };
struct DV : B { V v; };
union U1 { D d; long c; };
union U2 { Dtor d; int c; };
union U3 { Defaulted d; int c; };
union U4 { DCtor d; int c; };
union U5 { DM d; int c; };
union U6 { DV d; int c; };
union U7 { D d[2]; int c; };
union U8 { Defaulted d; int c = 7; };
template <class T> void show(const char *n) {
    printf("%s %d %d %d %d %d %d\n", n, std::is_default_constructible<T>::value, std::is_trivially_default_constructible<T>::value,
           std::is_copy_constructible<T>::value, std::is_trivially_copyable<T>::value, std::is_destructible<T>::value,
           std::is_copy_assignable<T>::value);
}
int cpp_test_entry() {
    show<U1>("U1"); show<U2>("U2"); show<U3>("U3"); show<U4>("U4"); show<U5>("U5"); show<U6>("U6"); show<U7>("U7"); show<U8>("U8");
    U7 u; u.d[1].b = 9; u.d[1].a = 2; U7 w = u; U3 t; t.d.c = 6; U3 r; r = t; U8 e;
    printf("%d %d %d %d\n", w.d[1].b, w.d[1].a, r.d.c, e.c);
    return recorded();
}
'''),
    ('nested', 67437080, r'''
#include <stdio.h>
''' + RECORDER + r'''
struct B { int a; };
struct D : B { int b; };
struct O { struct N { N() = default; int a; }; union { N n; int k; }; union Q { N n; char c; } q; struct { D d; int z; }; };
struct P { union { struct { D d; int z; }; long w; }; };
template <class T> struct H { union { T t; char raw[sizeof(T)]; }; int tag; };
int cpp_test_entry() {
    O o; o.n.a = 4; o.q.n.a = 5; o.d.a = 6; o.d.b = 7; o.z = 8; O p = o;
    P s; s.d.a = 1; s.z = 2; P t; t = s;
    H<D> h; h.t.a = 11; h.tag = 1; H<D> g = h;
    printf("%d %d %d %d %d %d %d %d %d\n", p.k, p.q.n.a, p.d.a, p.d.b, p.z, t.d.a, t.z, g.t.a, (int)sizeof(H<D>));
    return recorded();
}
'''),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected
