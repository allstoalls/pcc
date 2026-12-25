"""Classes that declare a trivial destructor with `~C() = default;`.

N4659 [class.dtor]/6, [class.copy.ctor]/8, [class.temporary]/3. The declaration
only takes the implicit moves away. The class stays trivially copyable, passes
in registers and can be a literal type.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('declared-destructor-copies', 1479895850, r'''
#include <utility>
''' + RECORDER + r'''
struct Part { const char *n; Part(const char *s) : n(s) {} Part(const Part &o) : n(o.n) { printf("copy "); } Part(Part &&o) : n(o.n) { printf("move "); } };
struct Declared { Part p; ~Declared() = default; }; struct Plain { Part p; };
struct Base { Base() = default; ~Base() = default; int k = 3; }; struct Derived : Base { int z = 1; ~Derived() = default; };
struct Holder { Declared d; int n; };
Declared pass(Declared d) { return d; }
int cpp_test_entry() {
    Declared a{"a"}; Declared b(std::move(a)); Plain c{"c"}; Plain d(std::move(c)); printf("%s %s\n", b.p.n, d.p.n);
    Declared e = pass(b); printf("%s\n", e.p.n); Holder h{{"h"}, 4}; Holder i(std::move(h)); printf("%s %d\n", i.d.p.n, i.n);
    Derived x; Derived y = x; y.k = 5; x = y; y.~Derived(); printf("%d %d\n", x.k, x.z);
  return recorded();
}
'''),
    ('values', 343, r'''
struct S { int a; explicit S(int x) : a(x) {} ~S() = default; S(const S &) = default; S &operator=(const S &) = default; S next() const { return S(a + 1); } static int read(S s) { return s.a; } int self() const { return read(*this); } };
S make(int a) { return S(a); } int take(S s, S t) { return s.a * 10 + t.a; } int cpp_test_entry() { S s = make(3); return take(s, s.next()) * 10 + s.self(); }
'''),
    ('aggregate', 4, r'''
struct S { int a; ~S() = default; }; S make(int a) { return S{a}; } int take(S s) { return s.a; } int cpp_test_entry() { return take(make(4)); }
'''),
    ('every-copy-defaulted', 79, r'''
struct S { S() noexcept; ~S() = default; S(const S &o) noexcept = default; S &operator=(const S &o) noexcept = default; S &operator=(S &&o) noexcept = default; S(S &&o) noexcept = default; S &operator=(int k) noexcept { a = k; return *this; } explicit S(unsigned short k) noexcept : a(k) {} int bad() const { fail(*this); } int ok() const { return look(*this); } private: [[noreturn]] static void fail(S s); static int look(S s) { return s.a; } unsigned short a; };
inline S::S() noexcept : a(7) {} void S::fail(S s) { throw s.a; }
int cpp_test_entry() { S s; S t(s); t = 9; int r = 0; try { t.bad(); } catch (unsigned short k) { r = k; } return s.ok() * 10 + r; }
'''),
    ('traits', 31, r'''
#include <type_traits>
struct S { int a; ~S() = default; }; struct T { S s; }; struct U { int a; U(int x) : a(x) {} ~U() = default; };
int cpp_test_entry() { return std::is_trivially_copyable<S>::value + std::is_trivially_destructible<T>::value * 2 + std::is_trivially_copyable<U>::value * 4 + std::is_trivially_default_constructible<S>::value * 8 + std::is_aggregate<S>::value * 16; }
'''),
    ('implicit-moves', 101124, r'''
#include <utility>
struct M { int v; M(int a) : v(a) {} M(const M &o) : v(o.v + 100) {} M(M &&o) : v(o.v) { o.v = 0; } }; struct A { M m; ~A() = default; }; struct B { M m; }; struct C { C() = default; ~C() = default; int k = 3; }; struct D : C { int z = 1; ~D() = default; };
int cpp_test_entry() { A a{M(1)}; A b(std::move(a)); B c{M(2)}; B d(std::move(c)); D e; D f = e; f.~D(); return b.m.v * 1000 + a.m.v * 100 + d.m.v * 10 + c.m.v + f.k + f.z; }
'''),
    ('places', 13740, r'''
struct S { int a = 2; ~S() = default; constexpr S(int k = 5) : a(k) {} }; constexpr S one(4); static_assert(one.a == 4, ""); S global;  struct W { S s; int b; ~W() = default; };
template <class T> struct Box { T t; ~Box() = default; Box(T a) : t(a) {} T get() const { return t; } }; Box<int> make(int a) { return Box<int>(a); }
int cpp_test_entry() { static S local(7); S *p = new S(8); S *q = new S[2]; int r = p->a + q[1].a; delete p; delete[] q; W w{S(1), 2}; W x = w; return global.a + 30 + local.a * 100 + r * 1000 + x.b + make(3).get(); }
'''),
)
INVALID = (
    'class C{~C()=default;public:int n;};int f(C c){return c.n;}int g(){C c;return f(c);}',
    'struct M{~M()=delete;};struct C{M m;~C()=default;};void f(){C c;}',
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message
