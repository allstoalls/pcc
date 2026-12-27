"""Member class templates with packs, and overloads for base classes. N4659 [temp.class.spec], [over.ics.rank]/4.4.

A partial specialization of a member template can stand in a class template.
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
    ('first-look', 58678869, r'''
''' + RECORDER + r'''
template <class... Ts> struct Total {
  template <int n, class... Us> struct Sum;
  template <int n> struct Sum<n> { static const int value = n; };
  template <int n, class U, class... Us> struct Sum<n, U, Us...> { static const int value = Sum<n + sizeof(U), Us...>::value; };
  static int bytes() { return Sum<0, Ts...>::value; }
};
struct Base { int n; };
struct Text : Base {
  int from = 0;
  Text(int k) : Base{k} {}
  Text(Base &&b) : Base(b) {}
  Text &operator=(Text &&) { from = 1; return *this; }
  Text &operator=(Base &&) { from = 2; return *this; }
};
int cpp_test_entry() {
  Text a(1), b(2);
  a = static_cast<Base &&>(b);
  int first = a.from;
  a = Text(3);
  printf("%d %d %d %d\n", Total<char, int, double>::bytes(), Total<>::bytes(), first, a.from);
  return recorded();
}
'''),
    ('tuple-hash', 7123, r'''
#include <tuple>
template <class T> struct H;
template <class... Ts> struct H<std::tuple<Ts...>> {
  template <unsigned long i, class... Us> struct In { int operator()(const std::tuple<Us...> &t) const {
    return (int)std::get<i>(t) + 10 * In<i - 1, Us...>()(t); } };
  template <class... Us> struct In<0, Us...> { int operator()(const std::tuple<Us...> &t) const {
    return (int)std::get<0>(t); } };
  int operator()(const std::tuple<Ts...> &t) const { return In<sizeof...(Ts) - 1, Ts...>()(t); }
};
int cpp_test_entry() {
  return H<std::tuple<int, long, char>>()(std::make_tuple(1, 2L, '\3')) + 1000 * H<std::tuple<int>>()(std::make_tuple(7)); }
'''),
    ('member-pack', 2409, r'''
template <class A> struct H { template <class... U> struct In { static int f() { return sizeof...(U); } };
  template <int i, class... U> struct Q { static int f() { return i + sizeof...(U); } }; int g() {
  return In<int, A>::f() * 10 + Q<3, A>::f(); } };
struct P { template <class... U> struct In { static int f() { return sizeof...(U); } };
  template <class U> struct In<U> { static int f() { return 9; } }; };
int cpp_test_entry() { return H<char>().g() * 100 + P::In<>::f() * 10 + P::In<int>::f(); }
'''),
    ('assign-rank', 4315, r'''
#include <type_traits>
#include <utility>
template <class T> struct Impl { int n = 1; };
template <class C> using Ok = std::enable_if_t<std::is_convertible_v<decltype(std::declval<C>().n), int>, int>;
template <class T> struct Vec : Impl<T> {
  int how = 0;
  Vec &operator=(const Vec &) { how = 1; return *this; }
  template <class C, Ok<C> = 0> Vec &operator=(const C &) { how = 2; return *this; }
  Vec &operator=(Vec &&) { how = 3; return *this; }
  Vec &operator=(Impl<T> &&) { how = 4; return *this; }
  template <class C, Ok<C> = 0> Vec &operator=(C &&) { how = 5; return *this; }
};
int cpp_test_entry() {
  Vec<int> a, b; int r = 0;
  a = std::move(static_cast<Impl<int> &>(b)); r = r * 10 + a.how;
  a = std::move(b); r = r * 10 + a.how;
  a = static_cast<const Vec<int> &>(b); r = r * 10 + a.how;
  a = b; r = r * 10 + a.how;
  return r;
}
'''),
    ('derived-conversion', 3232222, r'''
#include <utility>
struct B { int n = 1; };
struct D : B { int how = 0; D() {} D(const D &) = default; D(B &&) {}
  D &operator=(const D &) { how = 1; return *this; }
  D &operator=(D &&) { how = 2; return *this; }
  D &operator=(B &&) { how = 3; return *this; } };
struct E1 : B {}; struct F : E1 {};
int g(const B &) { return 1; } int g(const E1 &) { return 2; }
int h(B) { return 1; } int h(E1) { return 2; }
struct From { From(const B &) {} };
int k(const From &) { return 1; } int k(const B &) { return 2; }
int cpp_test_entry() { D a; B b; F f; a = std::move(b); int r = a.how; a = D(); r = r * 10 + a.how;
  a = std::move(f);
  return r * 100000 + a.how * 10000 + g(f) * 1000 + h(f) * 100 + k(f) * 10 + k(b); }
'''),
    ('derived-pointer', 213, r'''
struct B {}; struct D : B {}; struct E : D {};
int g(B *) { return 1; } int g(D *) { return 2; } int g(void *) { return 3; }
int cpp_test_entry() { E e; B b; int i; return g(&e) * 100 + g(&b) * 10 + g(&i); }
'''),
    ('converted-final-class', 4, r'''
struct Root { int v; Root(int n) : v(n) {} virtual ~Root() {} };
template <class T> struct Mid : Root { using Root::Root; };
template <class T> struct Leaf final : public Mid<T> { using Mid<T>::Mid; };
template <class T, class N> T *pass(T *p) { return p; }
struct N0 {};
template <class T> struct Ptr { T *t; template <class U> friend struct Ptr; Ptr(T *p) : t(p) {}
  template <class F> Ptr(Ptr<F> &&o) : t(pass<T, N0>(o.t)) {} };
int cpp_test_entry() { Leaf<int> l(4); Ptr<Root> r = Ptr<Leaf<int>>(&l); return r.t->v; }
'''),
    ('converted-null-final-class', 1, r'''
struct Root { int v; Root(int n) : v(n) {} virtual ~Root() {} };
template <class T> struct Mid : Root { Mid(T n) : Root(n) {} };
template <class T> struct Leaf final : public Mid<T> { using Mid<T>::Mid; };
template <class T> T *pass(T *p) { return p; }
int cpp_test_entry() { Leaf<int> *l = nullptr; Root *r = pass<Root>(l); return r == nullptr; }
'''),
)
INVALID = (
    'struct H{template<class...U>struct In;template<class...U>struct In<U...>{};};',
    'struct B{};struct C{};struct D:B,C{};int f(B&&);int f(C&&);int g(D&d){return f(static_cast<D&&>(d));}',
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
