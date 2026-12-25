"""Objects that one object of their class, or of a class derived from it, initializes, N4659 [dcl.init.list]/3.1,
[class.copy.assign]/9, [dcl.init.ref].

A list with that object alone copies it, also into an aggregate. `auto &r{e}` binds to `e`.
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
    ('first-look', 1937505790, r'''
''' + RECORDER + r'''
struct Point { int x, y; };
struct Named : Point {
  const char *name;
  Named(int n, const char *name) : Point{n, n + 1}, name(name) {}
};
union Number { long whole; double real; Point point; };
struct Pair { Point first, second; };
Named find(int n) { return {n, "found"}; }
int cpp_test_entry() {
  Point a{3, 4};
  Point b{a};
  const Point c{find(7)};
  Pair pair{b, {c}};
  Point *made = new Point{pair.second};
  auto &bound{a};
  bound.x = 9;
  printf("%d %d %d %d %d\n", a.x, b.x, pair.second.x, made->y, bound.y);
  delete made;
  Number number, copy;
  number.point = b;
  copy = number;
  printf("%d %d\n", copy.point.x, copy.point.y);
  return recorded();
}
'''),
    ('aggregate-from-same', 9, r'''
struct B { int (*f)(int); int k; }; int twice(int v) { return 2 * v; } struct W { B b; explicit W(B v) : b{v} {} };
  int cpp_test_entry() { B a{twice, 3}; B c{a}; const B d{c}; W w(d); B e = {w.b}; return w.b.f(e.k) + c.k; }
'''),
    ('aggregate-from-derived', 14, r'''
struct B { int k; }; struct D : B { int m; }; B make() { return {7}; } struct H { B b; H(B v) : b{v} {}
  H(int) : b{make()} {} }; int cpp_test_entry() { B a{make()}; H h(a), i(1); B *p = new B{h.b};
  int r = p->k + i.b.k; delete p; return r; }
'''),
    ('auto-reference-brace', 77, r'''
struct S { int v; S &self() { return *this; } }; int cpp_test_entry() { S s{4}; auto &r{s.self()};
  const auto &c{r.v}; int &q{s.v}; r.v += 3; return c * 10 + q; }
'''),
    ('union-copy', 234, r'''
template<class T> struct Cx { T r, i; constexpr Cx() : r(), i() {} constexpr Cx(T a, T b) : r(a), i(b) {}
  template<class U> constexpr Cx &operator=(const Cx<U> &o) { r = o.r; i = o.i; return *this; }
  constexpr Cx &operator=(T v) { r = v; i = T(); return *this; } }; struct Sc { union V { double d{}; long i;
  Cx<double> z; void *p; V() {} } v; int tag; Sc() : tag(0) {} void take(Sc &&o) noexcept { v = o.v; tag = o.tag; }
  }; int cpp_test_entry() { Sc a, b; b.v.z = Cx<double>(3, 4); b.tag = 2; a.take(static_cast<Sc &&>(b));
  return a.v.z.r * 10 + a.v.z.i + a.tag * 100; }
'''),
    ('members-from-objects', 377483, r'''
struct P { int x, y; }; struct Q { P a, b; }; int cpp_test_entry() { P b{3, 4}; const P c{7, 8}; Q q{b, {c}};
  Q r = {{b}, c}; P t[2] = {b, {c}};
  return q.a.x + q.b.y * 10 + r.a.y * 100 + r.b.x * 1000 + t[1].x * 10000 + t[0].x * 100000; }
'''),
    ('members-with-constructors', 5375153, r'''
#include <string>
struct P { int x; std::string s; }; struct D : P { D(int v) : P{v, "d"} {} }; struct Q { P a, b; int k; };
  int cpp_test_entry() { P b{3, "abc"}; const P c{7, "defgh"}; D d(5); Q q{b, {c}, 4}; Q r = {{b}, {d}};
  P t[2] = {{c}, b}; Q *n = new Q{{b}, c}; int v = n->a.x + n->b.s.size() * 10; delete n;
  return q.a.x + q.b.s.size() * 10 + r.b.s.size() * 100 + r.b.x * 1000 + t[0].x * 10000 + v * 100000; }
'''),
    ('derived-members', 56, r'''
struct P { int x, y; }; struct D : P { D(int v) : P{v, v + 1} {} }; struct Q { P a, b; }; int cpp_test_entry() {
  D d(5); Q q{{d}, d}; return q.a.y + q.b.x * 10; }
'''),
    ('base-part', 8331485, r'''
struct P { int x, y; }; struct D : P { int z; D(int v) : P{v, v + 1}, z(9) {} }; int take(P p) { return p.x + p.y; }
  P back(D d) { return d; } int cpp_test_entry() { D d(5); P p = d; P q(d); d.x = 8; q = d; const D c(2); P r{c};
  P s = static_cast<D &&>(d);
  return p.x + q.x * 10 + take(d) * 100 + r.y * 10000 + back(c).y * 100000 + s.x * 1000000; }
'''),
    ('base-part-members', 566565, r'''
struct P { int x, y; }; struct O { int k = 3; }; struct D : O, P { D(int v) : P{v, v + 1} {} }; struct M { P p;
  int n; M(const D &d) : p(d), n(1) {} M(D &d, int) : p{d}, n(2) {} }; struct Q { P a, b; }; int cpp_test_entry() {
  D d(5); M m(d), k(d, 0); Q q{d, {d}}; P a[2] = {d, k.p}; bool yes = m.n == 1; P w = yes ? d : a[1];
  return m.p.x + k.p.y * 10 + q.a.x * 100 + q.b.y * 1000 + a[0].y * 10000 + w.x * 100000; }
'''),
    ('base-part-argument', 985469, r'''
struct H { int n; H(int v) : n(v) {} }; struct R : H { int m; R(int v) : H(v), m(v * 2) {} }; int g(H h) {
  return ++h.n; } int h(H a, const H &b, R c) { return a.n + b.n * 10 + c.m * 100; } H back(R r) { return r; }
  int cpp_test_entry() { R r(4); const R c(5); int (*p)(H) = g; H t = c;
  return g(r) + p(c) * 10 + h(r, c, r) * 100 + (back(r).n + t.n) * 100000 + r.n; }
'''),
    ('base-part-of-prvalue', 7, r'''
struct P { int x, y; }; struct D : P { int z; D(int v) : P{v, v + 1}, z(9) {} }; int cpp_test_entry() { P p = D(3);
  return p.x + p.y; }
'''),
    ('base-part-of-prvalue-argument', 7, r'''
struct P { int x, y; }; struct D : P { int z; D(int v) : P{v, v + 1}, z(9) {} }; int take(P p) { return p.x + p.y; }
  int cpp_test_entry() { return take(D(3)); }
'''),
    ('base-part-of-prvalue-result', 7, r'''
struct P { int x, y; }; struct D : P { int z; D(int v) : P{v, v + 1}, z(9) {} }; P back() { return D(6); }
  int cpp_test_entry() { return back().y; }
'''),
    ('base-part-of-prvalue-assignment', 7, r'''
struct P { int x, y; }; struct D : P { int z; D(int v) : P{v, v + 1}, z(9) {} }; int cpp_test_entry() { P p{1, 2};
  p = D(3); return p.x + p.y; }
'''),
    ('base-part-of-prvalue-members', 49763, r'''
struct O { int k = 3; }; struct P { int x, y; }; struct D : O, P { D(int v) : P{v, v + 1} {} }; D make(int v) {
  return D(v); } struct Q { P a, b; }; int cpp_test_entry() { Q q{make(3), {make(5)}}; P a[2] = {make(7), D(8)};
  bool yes = q.a.x == 3; P w = yes ? make(4) : D(9);
  return q.a.x + q.b.y * 10 + a[0].x * 100 + a[1].y * 1000 + w.x * 10000; }
'''),
    ('base-part-of-empty-derived', 54344, r'''
struct B { int x; }; struct D : B {}; struct E {}; struct F : E { int n; }; int f(B b) { return b.x; }
  int g(E, int k) { return k; } int cpp_test_entry() { D d; d.x = 4; F w; w.n = 3; const D c = d;
  return f(d) + f(c) * 10 + g(w, w.n) * 100 + f(D(d)) * 1000 + g(F(w), 5) * 10000; }
'''),
    ('object-of-a-named-member', 233654, r'''
struct P { int x, y; }; struct N { P first; int k; }; struct Q { N n; P p; }; int cpp_test_entry() { P b{3, 4};
  Q q{.n = {.first = b, .k = 2}, .p = {.y = 5}}; Q r{{.first = {.x = 6}}, {b}}; N n{.first = {b}};
  return q.n.first.y + q.p.y * 10 + r.n.first.x * 100 + r.p.x * 1000 + n.first.x * 10000 + q.n.k * 100000; }
'''),
)
INVALID = (
    'struct P{int x,y;};struct Q{int x,y;};Q q{};P p{q};',
    'struct P{int x;};struct D:P{};P p{};D*d=new D{p,1,2};',
    'struct P{int x;};const P c{};auto&r{c};void f(){r.x=1;}',
    'void f(){auto&r{1};}',
    'void f(){int a=1,b=2;auto&r{a,b};}',
    'struct N{N();N(const N&)=delete;N&operator=(const N&)=delete;};union U{int a;N n;U():a(0){}~U(){}};void f(U&a,U&b){a=b;}',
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
