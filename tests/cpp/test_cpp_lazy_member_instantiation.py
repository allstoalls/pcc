"""What a specialization of a class template instantiates only for a use, N4659 [temp.inst]/2,3,11.

A default argument of a member function and the definition of a member class can be invalid for some template arguments.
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
    ('first-look', 578576493, r'''
''' + RECORDER + r'''
struct NoDefault { int v; explicit NoDefault(int n) : v(n) {} };
template <class T> struct Row {
  T cells[2];
  explicit Row(const T &fill = T()) : cells{fill, fill} {}
  void set(int at, const T &value = T()) { cells[at] = value; }
  struct Key { typename T::key_type value; };
  Key key() const { return Key{cells[0].key()}; }
};
struct Name { using key_type = char; char c; char key() const { return c; } };
int cpp_test_entry() {
  Row<int> numbers;
  Row<NoDefault> others(NoDefault(5));
  numbers.set(1, 7);
  numbers.set(0);
  others.set(0, NoDefault(6));
  Row<Name> names(Name{'k'});
  printf("%d %d %d %d %c\n", numbers.cells[0], numbers.cells[1], others.cells[0].v, others.cells[1].v, names.key().value);
  return recorded();
}
'''),
    ('ctor-default', 551, r'''
struct R { int &x; R(int &y) : x(y) {} };
template <class T> struct V { int n; V() : n(1) {} explicit V(int k, const T &v = T()) : n(k) {}
  int m(const T &v = T()) { return n; } };
int cpp_test_entry() { V<R> a; int k = 4; R r(k); V<R> b(5, r); return a.n + b.n * 10 + b.m(r) * 100; }
'''),
    ('member-default', 343, r'''
struct R { int &x; R(int &y) : x(y) {} };
template <class T> struct V { int m(int k, T v = T()) { return k; } static int s(T v = T()) { return 3; } };
int cpp_test_entry() { V<R> a; V<int> b; int k = 4; R r(k); return a.m(3, r) + b.m(4) * 10 + V<int>::s() * 100; }
'''),
    ('lazy-names', 8615958, r'''
int pick(long) { return 1; }
template <class T> struct V { static constexpr int k = sizeof(T);
  int m(int a = pick(3), int b = k, int c = V::zero()) { return a + b * 10 + c * 100; } static int zero() {
  return 6; } struct In { int q(T t = T(8)) { return (int)t; } }; };
int pick(int) { return 2; }
template <class T> int f() { V<T> v; return v.m(); }
struct C : V<short> { int r(int x = V<char>().m()) { return x; } };
int cpp_test_entry() { return V<long>().m() + f<char>() * 1000 + V<int>::In().q() * 1000000 + C().r() * 7; }
'''),
    ('lazy-virtual', 12601384, r'''
template <class T> struct B { virtual int m(T t = T(2)) { return (int)t; } virtual ~B() {}
  B(const char *s = "ab", T t = 3) : n(s[1] + (int)t) {} int n; B operator()(T x = 4) const { B r("xy", x);
  return r; } };
struct D : B<int> { int m(int t = 9) override { return t * 2; } };
int cpp_test_entry() { D d; B<int> &b = d; B<long> c;
  return b.m() + d.m() * 10 + c.m() * 100 + c.n * 1000 + c().n * 100000; }
'''),
    ('lazy-nested', 241, r'''
#include <iterator>
template <class I> struct En {
  struct Proxy { using reference = typename std::iterator_traits<I>::reference; reference r; reference get() const {
    return r; } };
  using value_type = Proxy; I i; Proxy operator*() const { return Proxy{*i}; }
    template <class J> bool operator==(const En<J> &o) const { return i == o.i; }
    template <class J> bool operator!=(const En<J> &o) const { return !(i == o.i); } };
struct End {}; bool operator==(const char *p, End) { return *p == 0; }
int cpp_test_entry() { En<const char *> a{"xy"}; En<End> b{}; int n = 0; while (a != b) { n += (*a).get(); ++a.i; }
  return n; }
'''),
    ('lazy-nested-kinds', 14538, r'''
template <class T> struct V { struct In { T t[2]; int f() const { return sizeof(t); } }; struct Late; enum E {
  x = 3 }; union U { int i; T t; }; struct Late { typename T::type q; }; int g() { return In().f(); }
  In *p = nullptr; };
struct R { int &r; };
struct W { using type = long; };
int cpp_test_entry() { V<int> a; V<W>::Late l{5}; V<int>::U u; u.t = 4;
  return a.g() + V<int>::x * 10 + (int)l.q * 100 + u.i * 1000 + (a.p == nullptr) * 10000; }
'''),
    ('unused-functions', 9, r'''
template <class T> struct V { struct In { typename T::type q; }; In f() { return In(); } In *p; int g() { return 1;
  } static In s(); };
int cpp_test_entry() { V<int> v; v.p = nullptr; return v.g() + sizeof(v); }
'''),
    ('member-call-initializers', 22, r'''
template <class T> struct S { S() {} explicit S(int) {} int n = 2; T *p = make(); T *make() { T *r = new T[2]();
  r[0] = n; return r; } };
int cpp_test_entry() { S<int> s; S<int> t(1); int v = s.p[0] * 10 + t.p[0]; delete[] s.p; delete[] t.p; return v; }
'''),
    ('member-call-forms', 341250, r'''
#include <initializer_list>
template <class T> struct V { T v; V(T a) : v(a) {} T get() const { return v; } static T twice(T a) { return a * 2;
  } operator T() const { return v; } };
template <class T> struct S {
  T a = first(); T b = this->second(3); T c = S::third(); T d{fourth()}; T e[2] = {first(), fourth()};
    V<T> f = fifth(); T g = V<T>::twice(4); T h = V<T>(5).get() + V<T>(1).get(); T i = tmpl(6);
    T (*j)() = &S::third;
  T first() { return 1; } T second(T x) const { return x + a; } static T third() { return 7; } T fourth();
    V<T> fifth() { return V<T>(9); } template <class U> U tmpl(U u) { return u + 1; }
};
template <class T> T S<T>::fourth() { return 8; }
template <class T> struct D : S<T> { T k = this->first() + this->fourth(); D() {} };
int cpp_test_entry() { D<int> d; S<int> s{}; long t = 0;
  for (int x : {d.a, d.b, d.c, d.d, d.e[0], d.e[1], d.f.v, d.g, d.h, d.i, d.j(), d.k, s.b, s.i}) t = (t * 11 + x) % 1000003; return t; }
'''),
    ('unused-initializer', 9, r'''
template <class T> struct S { T n = bad(); T bad() { return T::missing; } S(int a) : n(a) {} };
template <class T> struct A { T n = bad(); T bad() { return T::missing; } };
int cpp_test_entry() { S<int> s(4); A<int> a{5}; return s.n + a.n; }
'''),
    ('default-arguments', 907, r'''
template <class T> struct S { T n; S(T a = make()) : n(a) {} static T make() { return 6; } T get(T b = other()) {
  return n + b; } static T other(); };
template <class T> T S<T>::other() { return 3; }
int cpp_test_entry() { S<int> s; return s.get() * 100 + s.get(1); }
'''),
    ('inherited-and-private', 913, r'''
template <class T> struct Base { protected: T make() { return 4; } };
  template <class T> struct S : private Base<T> { using Base<T>::make; S() = default; explicit S(T b) : m(b) {}
  T sum() { return n + m; } private: T n = make(); T m = this->make() + 1; };
int cpp_test_entry() { S<int> a; S<int> b(9); return a.sum() * 100 + b.sum(); }
'''),
    ('aggregates', 689565, r'''
template <class T> struct A { T n = make(); T m = this->twice(4); static T make() { return 6; } T twice(T a) {
  return a * 2; } };
template <class T> struct B { T n = make(); static T make() { return 5; } };
int f(B<int> b) { return b.n; } static B<int> g; static B<int> h = {};
int cpp_test_entry() { A<int> a; A<int> b{}; A<int> c{1}; B<int> d = {}; B<int> e[2] = {{1}};
  return ((((a.n * 10 + b.m) * 10 + c.m + c.n) * 10 + d.n) * 10 + e[1].n) * 10 + f({}) + g.n + h.n; }
'''),
)
INVALID = (
    'struct R{R(int);};template<class T>struct V{int m(T t=T()){return 1;}};int f(){V<R> v;return v.m();}',
    'struct R{R(int);};template<class T>struct V{V(int,T t=T()){}};V<R> v(1);',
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
