"""Members of a derived class in the tail padding of its base, Itanium C++ ABI 2.4.

LAYOUTS checks sizes and offsets for each target against the reference compiler. An
assignment to the base must leave a member in its tail padding alone.
"""
import sys

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('layouts-and-assignments', 1007248351, r'''
#include <cstddef>
''' + RECORDER + r'''
class A { int x; char c; public: int get() const { return x * 100 + c; } A(int n, char k) : x(n), c(k) {} };
struct B : A { char d; B() : A(1, 2), d(3) {} char e = 4; }; struct C : B { short s = 5; int i = 6; C() {} };
struct Pod { int x; char c; }; struct D : Pod { char d; }; struct E : D { char e; };
struct V { virtual ~V() {} int n = 1; }; struct W : V { int m = 2; char c = 3; }; struct X : W { char k = 4; short z = 5; };
struct Trivial { private: int x; char c; }; struct F : Trivial { char d; };
struct Inits { int x = 1; char c = 2; }; struct G : Inits { char d = 7; };
struct Ctor { int x; char c; Ctor() = default; Ctor(int n) : x(n), c(1) {} }; struct H : Ctor { char d; };
struct Holds { G g; char k; }; struct I : Holds { char d; };
struct Assigning { char v; Assigning &operator=(const Assigning &o) { v = char(v * 10 + o.v); return *this; } };
struct J : Inits { Assigning a; }; struct K : Inits { char d = 9; K &operator=(const K &) = default; };
struct Ref { int &r; char c; }; struct L : Ref { char d; };
struct EmptyBase {}; struct M : EmptyBase { int x; char c; }; struct N : M { char d; };
template <class T> struct Tail : T { char d = 1; char e = 2; };
#define SIZE(T) printf(#T " %d ", (int)sizeof(T))
struct Two { C a, b; };
int cpp_test_entry() {
    SIZE(B); SIZE(C); SIZE(D); SIZE(E); SIZE(W); SIZE(X); SIZE(F); SIZE(G); SIZE(H); SIZE(I); SIZE(J); SIZE(K); SIZE(L); SIZE(M); SIZE(N); SIZE(Tail<A *>*); printf("\n");
    C c; A &a = c; a = A(8, 9); printf("%d %d %d %d %d\n", c.get(), c.d, c.e, c.s, c.i); B &b = c; b = B(); printf("%d %d %d %d\n", b.get(), b.d, b.e, c.s);
    G g; Inits &i = g; i = Inits{5, 6}; (i = Inits{7, 8}).x++; printf("%d %d %d\n", g.x, g.c, g.d); X x; W other; other.m = 50; other.c = 60; static_cast<W &>(x) = other; printf("%d %d %d %d\n", x.m, x.c, x.k, x.z);
    J j{}; j.a.v = 1; J k{}; k.a.v = 2; k.x = 77; j = k; printf("%d %d\n", j.x, j.a.v); K p, q; p.d = 1; q.x = 3; p = q; printf("%d %d\n", p.x, p.d);
    X y = x; y.k = 9; x = y; printf("%d %d %d\n", x.k, x.z, x.m); Two e; e.b.i = 3; e.a = e.b; printf("%d %d\n", e.a.i, (int)sizeof(Two));
  return recorded();
}
'''),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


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
    # The Itanium ABI ignores the tail padding of different POD bases on
    # these targets. F, H and N are each 8 bytes on Linux and 12 on Darwin;
    # all other sizes and the assignment transcript are identical.
    if sys.platform == 'linux':
        expected = 1652734530
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


CLASSES = '''
struct Pod { int x; char c; }; class Hidden { public: int x; private: char c; }; struct Kept { int x; char c; Kept() = default; Kept(int); };
struct Set { int x; char c; Set &operator=(const Set &); }; struct Gone { int x; char c; ~Gone(); }; struct Init { int x = 1; char c; };
class AllHidden { int x; char c; }; struct Inner { Init i; char c; }; struct Empty {}; struct Based : Empty { int x; char c; };
struct Virtual { virtual void f(); char c; }; struct Ref { int &r; char c; };
template <class T> struct Derived : T { char d; }; template <class T> struct Further : Derived<T> { short s; char e; };
template <class T> struct Bare : T {}; template <class T> struct After : Bare<T> { char d; }; template <class T> struct Holds { Derived<T> d; char c; };
'''
BASES = ('Pod', 'Hidden', 'Kept', 'Set', 'Gone', 'Init', 'AllHidden', 'Inner', 'Based', 'Virtual', 'Ref')
SHAPES = ('Derived', 'Further', 'After', 'Holds')


@pytest.mark.parametrize('target', ('arm64-apple-macosx14.0', 'x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_sizes_agree_with_the_reference_compiler(target, tmp_path):
    import subprocess
    from tests.cpp.darwin_execution import REFERENCE
    from pcc.frontends.cpp import CppParser
    from pcc.frontends.cpp.size_queries import sizeof_type
    names = [shape + '<' + base + '>' for shape in SHAPES for base in BASES]
    source = CLASSES
    for name in names:
        checked = CppParser(target)
        checked.parse(CLASSES + 'typedef ' + name + ' Checked; const unsigned long size = sizeof(Checked);')
        size = sizeof_type(checked.scope.names['Checked'].dtype, checked.types, None)
        source += 'static_assert(sizeof(%s) == %d, "%s");\n' % (name, size, name)
    path = tmp_path / 'layout.cpp'
    path.write_text(source)
    result = subprocess.run([REFERENCE, '-target', target, '-std=c++17', '-fsyntax-only', str(path)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
