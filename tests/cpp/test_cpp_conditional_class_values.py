"""Conditional expressions whose value is a class object or an xvalue, and casts to references.

N4659 [expr.cond]/4 to 6: one operand converts to the class of the other, and
the result object is constructed once, in the selected arm. [expr.const.cast]/4.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl memcpy\nmemcpy:\n  ud2\n.globl strlen\nstrlen:\n  ud2\n.globl __cxa_allocate_exception\n__cxa_allocate_exception:\n  ud2\n.globl __cxa_throw\n__cxa_throw:\n  ud2\n.globl __cxa_begin_catch\n__cxa_begin_catch:\n  ud2\n.globl __cxa_end_catch\n__cxa_end_catch:\n  ud2\n.globl __cxa_rethrow\n__cxa_rethrow:\n  ud2\n.globl __cxa_free_exception\n__cxa_free_exception:\n  ud2\n.globl _Unwind_Resume\n_Unwind_Resume:\n  ud2\n.globl __gxx_personality_v0\n__gxx_personality_v0:\n  ud2\n.globl _ZTIi\n_ZTIi:\n  ud2\n'
PROGRAMS = (
    ('construction-in-the-selected-arm', 1766917252, r'''
#include <string>
''' + RECORDER + r'''
static int live, made;
struct S { int v; S(int x) : v(x) { ++live; ++made; printf("c%d ", v); } S(const S &o) : v(o.v + 100) { ++live; printf("k%d ", v); } S(S &&o) noexcept : v(o.v + 1000) { ++live; printf("m%d ", v); } ~S() { --live; printf("d%d ", v); } };
struct D : S { D(int x) : S(x) {} };
struct P { int a, b; }; struct Q { int a; Q(int x) : a(x) {} };
static S make(int x) { return S(x); }
static int use(const S &s) { return s.v; }
static S pick(bool c, const S &a) { return c ? a : S(9); }
static S pick2(bool c) { return c ? make(1) : make(2); }
struct F { operator P() const { return P{7, 8}; } operator S() const { return S(70); } };
struct Boom { Boom(int) { throw 1; } Boom(const Boom &) {} ~Boom() { printf("never "); } };
int cpp_test_entry() {
  for (int c = 0; c < 2; ++c) {
    { S a = c ? S(1) : S(2); printf("%d\n", a.v); }
    { S x(5); S a = c ? x : S(2); printf("%d\n", a.v); S b = c ? S(3) : x; printf("%d\n", b.v); S y(6); S d = c ? x : y; printf("%d\n", d.v); S &r = c ? x : y; printf("%d\n", r.v); }
    { S x(5); const S y(7); S a = c ? static_cast<S &&>(x) : static_cast<S &&>(const_cast<S &>(y)); printf("%d\n", a.v); }
    printf("%d\n", use(c ? S(1) : S(2))); printf("%d\n", (c ? S(1) : make(2)).v); { S a = pick(c, S(4)); printf("%d\n", a.v); } { S a = pick2(c); printf("%d\n", a.v); }
    { S a = c ? S(1) : 2; printf("%d\n", a.v); S b = c ? 3 : S(4); printf("%d\n", b.v); D d(8); S e = c ? d : S(1); printf("%d\n", e.v); }
    std::string s = c ? std::string("long enough to be allocated") : "x"; std::string t = c ? "y" : s; printf("%s %s\n", s.c_str(), t.c_str()); printf("%s\n", (c ? s : std::string("temp")).c_str());
    P p1{1, 2}, p2{3, 4}; P p = c ? p1 : P{5, 6}; Q q = c ? Q(1) : 2; printf("%d %d %d\n", p.a, (c ? p1 : p2).b, q.a);
    { S a = c ? S(1) : c == 0 ? S(2) : S(3); printf("%d\n", a.v); } try { S g(1); Boom b = c ? Boom(1) : Boom(2); } catch (int) { printf("caught\n"); }
    int i = 1, j = 2; int &&rr = c ? static_cast<int &&>(i) : static_cast<int &&>(j); rr = 9; printf("%d %d\n", i, j);
  }
  { F f; P p{1, 2}; S s(4); for (int c = 0; c < 2; ++c) { printf("%d\n", (c ? f : p).b); S r = c ? s : f; printf("%d\n", r.v); } }
  printf("live %d\n", live);
  return recorded();
}
'''),
    ('null-pointer-xvalues-and-const-casts', 1387629127, r'''
#include <cstddef>
#include <utility>
''' + RECORDER + r'''
int n; std::nullptr_t o; std::nullptr_t &&f() { ++n; return static_cast<std::nullptr_t &&>(o); }
template <class T> void g(T &&t) { int *p = std::forward<T>(t); printf("%d", p == nullptr); }
struct S { int v; mutable int seen; S(int x) : v(x), seen(0) {} S(S &&o) : v(o.v), seen(1) { o.v = 0; } const S &self() const { return *this; } S &self() { return const_cast<S &>(static_cast<const S *>(this)->self()); } };
int cpp_test_entry() {
  int *p = f(); std::nullptr_t q = f(); f(); const std::nullptr_t &r = f(); printf("%d %d %d %d\n", p == nullptr, q == nullptr, n, r == nullptr);
  g(nullptr); g(o); g(f()); g(std::move(o)); printf("%d\n", n);
  int i = 3; const int &c = i; const_cast<int &>(c) = 8; const int a[2] = {1, 2}; int m[2] = {5, 6}; const int (&b)[2] = m; const_cast<int (&)[2]>(b)[1] = 9; printf("%d %d %d\n", i, m[1], const_cast<int &>(a[1]));
  S s(4); s.self().v = 6; const S &k = s; S moved(const_cast<S &&>(k)); printf("%d %d %d\n", s.v, moved.v, moved.seen); const int *cp = &i; const_cast<int *&>(cp) = m; printf("%d\n", *cp);
  return recorded();
}
'''),
)
INVALID = (
    'struct A {}; struct B {}; void f(bool c, A a, B b) { c ? a : b; }',
    'struct B; struct A { A(const B &); }; struct B { B(const A &); }; void f(bool c, A a, B b) { c ? a : b; }',
    'struct A { explicit A(int); }; A f(bool c, A a) { return c ? a : 1; }',
    'struct A { A(int); A(const A &) = delete; }; A f(bool c, A &a) { return c ? a : A(1); }',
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
