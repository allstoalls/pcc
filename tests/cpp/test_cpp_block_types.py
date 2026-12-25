"""Classes and enumerations that a function defines, N4659 [class.local], [dcl.enum], [basic.scope.block].

Their functions are static functions of the unit, named as the Itanium C++ ABI
5.1.6 names local entities. A function of such a class can use the types, the
enumerators, the static objects and the constants around it, but no automatic
object. Enumerations are also defined with objects of their type here.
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
    ('first-look', 2020584984, r'''
''' + RECORDER + r'''
struct Shape { virtual ~Shape() {} virtual double area() const = 0; };
double doubled(const Shape &shape) { return shape.area() * 2; }
int cpp_test_entry() {
  enum Unit { millimeter = 1, meter = 1000 };
  class Square : public Shape {
  public:
    explicit Square(double side, Unit unit) : side(side), unit(unit) {}
    double area() const override { return side * side * unit; }
  private:
    double side;
    Unit unit;
  };
  struct Point {
    int x, y;
    Point operator+(const Point &other) const { return {x + other.x, y + other.y}; }
    int norm() const { return x * x + y * y; }
  };
  Square small(3, millimeter), large(2, meter);
  Point sum = Point{1, 2} + Point{2, 2};
  printf("%.1f %.1f %d\n", doubled(small), doubled(large), sum.norm());
  return recorded();
}
'''),
    ('methods', 2158, r'''
int cpp_test_entry() { struct L { int v; int get() const { return v * 2; } static int two() { return 2; } }; L l{4};
  int r = 0; { struct L { int v; int get() const { return v * 3; } }; L m{5}; r = m.get(); }
  return l.get() + r * 10 + L::two() * 1000; }
'''),
    ('constructors', 574, r'''
int cpp_test_entry() { struct L { int v; L(int x) : v(x) {} L() : v(9) {} ~L() { v = 0; }
  L(const L &o) : v(o.v + 1) {} L &operator=(const L &o) { v = o.v + 2; return *this; } }; L a(4), b, c(a); b = c;
  return a.v + b.v * 10 + c.v * 100; }
'''),
    ('virtual-local', 63, r'''
struct B { virtual ~B() {} virtual int f() = 0; }; int call(B &b) { return b.f(); } int cpp_test_entry() {
  struct L : B { int v; L(int x) : v(x) {} int f() override { return v; } }; L l(6); struct M : B {
  int f() override { return 3; } }; M m; return call(l) * 10 + call(m); }
'''),
    ('same-name-two-functions', 37, r'''
int f() { struct L { int v; L(int x) : v(x) {} int get() { return v; } }; return L(3).get(); } int g() { struct L {
  int v; L(int x) : v(x * 2) {} int get() { return v + 1; } }; return L(3).get(); } int cpp_test_entry() {
  return f() * 10 + g(); }
'''),
    ('inline-function', 24, r'''
inline int f(int k) { struct L { int v; L(int x) : v(x) {} int get() { static int n = 0; return v + ++n; } };
  return L(k).get(); } int cpp_test_entry() { return f(1) * 10 + f(2); }
'''),
    ('in-member-function', 5, r'''
struct O { int k; int run() { struct L { int v; explicit L(int x) : v(x) {} int get() const { return v + 1; } };
  L l(k); return l.get(); } }; int cpp_test_entry() { O o{4}; return o.run(); }
'''),
    ('in-template', 599, r'''
template <class T> int f(T k) { struct L { T v; L(T x) : v(x) {} int get() const { return sizeof(v) + v; } };
  L l(k); return l.get(); } int cpp_test_entry() { return f(1) * 100 + f('b'); }
'''),
    ('outer-names', 340, r'''
static int g = 5; int cpp_test_entry() { const int k = 7; static int s = 100; int x = 1; typedef long W; struct L {
  W w = k; int f() { return g + k + (int)sizeof(x) + (int)w; } }; L l; g = 6; x++; return l.f() * 10 + s; }
'''),
    ('nested-local', 96, r'''
int cpp_test_entry() { struct O { struct I { int v; I(int x) : v(x) {} int twice() const { return v * 2; } };
  I i{4}; int run() { return i.twice() + 1; } }; O o; O::I j(3); return o.run() * 10 + j.twice(); }
'''),
    ('library', 61233211, r'''
#include <vector>
#include <algorithm>
#include <map>
#include <string>
#include <functional>
int cpp_test_entry() { struct P { int a; std::string s; bool operator<(const P &o) const { return a < o.a; } };
  struct By { bool operator()(const P &x, const P &y) const { return x.s < y.s; } };
std::vector<P> v{{3, "a"}, {1, "c"}, {2, "b"}}; std::sort(v.begin(), v.end());
  int r = v[0].a * 100 + v[1].a * 10 + v[2].a; std::sort(v.begin(), v.end(), By());
  r = r * 1000 + v[0].a * 100 + v[1].a * 10 + v[2].a; std::map<P, int, By> m; m[v[1]] = 4;
  std::function<int(int)> f; struct Add { int n; int operator()(int x) const { return x + n; } }; f = Add{5};
  return r * 10 + m.size() + f(1) * 10000000; }
'''),
    ('recursion-and-references', 10, r'''
int cpp_test_entry() { struct T { T *next; int v; int sum() const { return v + (next ? next->sum() : 0); }
  T &add(int x) { v += x; return *this; } }; T a{nullptr, 1}, b{&a, 2}; b.add(3).add(4); return b.sum(); }
'''),
    ('in-lambda', 45, r'''
int cpp_test_entry() { auto f = [](int k) { struct L { int v; L(int x) : v(x + 1) {} int get() const { return v; }
  }; return L(k).get(); }; return f(3) * 10 + f(4); }
'''),
    ('lambda-in-method', 26, r'''
int cpp_test_entry() { struct L { int v; int go(int n) { auto add = [&](int x) { return x + v + n; }; return add(1);
  } }; L l{5}; return l.go(20); }
'''),
    ('unnamed-with-functions', 45, r'''
int cpp_test_entry() { struct { int v; int get() { return v + 1; } } a{3}; struct { int v; int get() { return v + 2;
  } } b{3}; return a.get() * 10 + b.get(); }
'''),
    ('operators', 61561, r'''
int cpp_test_entry() { struct V { int x, y; V operator+(const V &o) const { return {x + o.x, y + o.y}; }
  bool operator==(const V &o) const { return x == o.x && y == o.y; } explicit operator bool() const { return x; }
  V &operator++() { ++x; return *this; } int operator[](int i) const { return i ? y : x; } };
  V a{1, 2}, b{3, 4}, c = a + b; ++c; return c.x * 100 + c.y * 10 + (c == V{5, 6}) + (c ? 1000 : 0) + c[1] * 10000;
  }
'''),
    ('static-local-in-method', 1213, r'''
int cpp_test_entry() { struct C { int next() { static int n = 10; return ++n; } }; C a, b; a.next();
  return b.next() * 100 + a.next(); }
'''),
    ('raii', 21, r'''
int cpp_test_entry() { int log = 0; { struct G { int &l; int k; G(int &r, int n) : l(r), k(n) {} ~G() {
  l = l * 10 + k; } }; G a(log, 1); G b(log, 2); } return log; }
'''),
    ('throw-local', 42, r'''
int cpp_test_entry() { struct E { int c; int code() const { return c; } }; try { throw E{42}; } catch (const E &e) {
  return e.code(); } }
'''),
    ('block-enums-2', 1931216, r'''
int cpp_test_entry() { enum E { A, B = 5, C }; enum class F : char { X = 'x', Y }; enum { N = 3, M }; E e = C;
  F f = F::Y; int v[N] = {1, 2, 3}; int r = 0; { enum E { A = 9 }; E g = A; r = g; }
  return e + (int)f * 10 + v[M - 2] * 10000 + A * 7 + r * 100000 + sizeof(F) * 1000000; }
'''),
    ('enum-objects', 118617151, r'''
enum K { P, Q } k1 = Q, *kp = &k1; enum { R = 4, S } anon = S; enum class T { U, V } t = T::V; struct H { enum {
  a = 2, b } m; enum Z { c = 7 } z, y; int sum() { return m + z + y; } }; typedef enum { L1 = 11 } L;
  int cpp_test_entry() { H h{H::b, H::c, H::c}; enum G { g1 = 6 } g = g1; const enum { w1 = 8 } w = w1; L l = L1;
  return *kp + anon * 10 + (int)t * 100 + h.sum() * 1000 + g * 100000 + w * 1000000 + l * 10000000; }
'''),
    ('enum-templates', 26454454, r'''
template <class T> int size(T t) { return sizeof(T) * 10 + static_cast<int>(t); } template <class T> struct W { T t;
  int get() { return (int)t; } }; enum { A1 = 3 }; enum { B1 = 4 }; int cpp_test_entry() { enum L { l1 = 5 };
  enum class M : short { m1 = 6 }; W<L> w{l1}; W<M> v{M::m1};
  return size(A1) + size(B1) * 100 + size(l1) * 10000 + size(M::m1) * 1000000 + w.get() + v.get(); }
'''),
    ('enum-in-functions', 14221, r'''
#include <vector>
#include <map>
int cpp_test_entry() { enum Color { red, green, blue }; std::vector<Color> v{red, blue};
  std::map<Color, int> m{{green, 4}}; struct Node { Color c; enum Kind { leaf, inner } k; int f() const {
  return c * 10 + k; } }; Node n{blue, Node::inner}; auto f = [](Color c) { return c == blue; };
  return n.f() + v.size() * 100 + m[green] * 1000 + f(v[1]) * 10000; }
'''),
    ('enum-operators', 1174, r'''
int cpp_test_entry() { enum F { a = 1, b = 2, c = 4 }; int m = a | c; F f = F(m & ~a); m |= b; bool x = f == c;
  return m * 10 + f + x * 100 + (f > a) * 1000; }
'''),
    ('forward-local', 416532, r'''
struct Q { int z; }; int cpp_test_entry() { struct L; struct L { int v; L *n; }; L b{2, nullptr}, a{1, &b};
  struct Q; Q *q = nullptr; struct Q { int w[4]; }; Q r{{1, 2, 3, 4}}; q = &r; struct N *p = nullptr; struct N {
  int k; }; N n{5}; p = &n; return a.n->v + q->w[2] * 10 + p->k * 100 + sizeof(Q) * 1000 + sizeof(::Q) * 100000; }
'''),
    ('elaborated', 25432, r'''
enum E { A = 2 }; struct S { int v; }; int cpp_test_entry() { enum E e = A; struct S s = {3}; int S = 4;
  struct S t = {5}; const enum E c = A; return e + s.v * 10 + S * 100 + t.v * 1000 + c * 10000; }
'''),
    ('internal-signatures', 825, r'''
namespace { enum class K { a = 1, b }; enum J { c = 5 }; int f(K k) { return (int)k; } struct H { K k; J j;
  int go(K x) const { return (int)k + (int)x + j; } }; } int g(K k, J j) { return f(k) * 10 + j; } static J h() {
  return c; } int cpp_test_entry() { H x{K::a, c}; return x.go(K::b) * 100 + g(K::b, h()); }
'''),
    ('unnamed-enum-signature', 43, r'''
enum { A = 3, B }; int f(decltype(A) a) { return a; } int cpp_test_entry() { return f(B) * 10 + f(A); }
'''),
    ('statics-in-closures', 114222, r'''
struct A { int a, b; }; int g = 3; int twice(int x) { return x * 2; } int cpp_test_entry() { static int n = 1;
  static int *p = &g; static int (*f)(int) = twice; static const char *s = "abc"; static A a = {1, 2};
  static int v[] = {4, 5, 6}; static A u; auto k = [] { n++; u.b = 9;
  return n + *p * 10 + f(v[1]) * 100 + s[1] + a.b + u.b; }; k(); struct L { int go() {
  return n + *p + v[2] + a.a + u.b; } }; return k() * 100 + L().go(); }
'''),
    ('statics-in-switch', 701614, r'''
int run(int k) { switch (k) { static int n = 5; case 1: { static int m = 7; return ++n + ++m; }
  case 2: return n * 10; } return 0; } int cpp_test_entry() { return run(1) + run(1) * 100 + run(2) * 10000; }
'''),
    ('self-reference', 55, r'''
struct N { N *next; int v; }; int cpp_test_entry() { static N a = {&a, 3}; static N b = {&a, 4};
  static void *self = &self; { static int n = 1; n++; { static int n = 5; n++; } a.v += n; }
  return b.next->v * 10 + b.v + (self == &self); }
'''),
    ('dynamic-statics', 7108, r'''
#include <string>
int count = 0; int next() { return ++count; } int cpp_test_entry() { static int n = next();
  static std::string s = "hello"; auto k = [] { s += "!"; return n + (int)s.size() * 10; }; struct L { int go() {
  return s.size() + n; } }; k(); return k() * 100 + L().go(); }
'''),
    ('thread-local', 82, r'''
int cpp_test_entry() { static thread_local int n = 4; thread_local int m; auto k = [] { return ++n + ++m; }; k();
  return k() * 10 + m; }
'''),
    ('member-enums-with-objects', 408243, r'''
template <int N> struct P { enum { K = N } k; enum E { X = N + 1 } e; }; struct S { enum { } object; enum { A = 2 }
  value; }; int cpp_test_entry() { P<3> p{P<3>::K, P<3>::X}; S s{}; s.value = S::A;
  return p.k + p.e * 10 + s.value * 100 + sizeof(s) * 1000 + sizeof(s.object) * 100000; }
'''),
)
INVALID = (
    'int f(){struct L{int v;friend int q(L l){return l.v;}};return 0;}',
    'int f(){int n=1;struct L{int g(){return n;}};return L().g();}',
    'int f(int n){struct L{int g(){return n;}};return L().g();}',
    'int f(){int n=1;struct L{int v=n;};L l;return l.v;}',
    'int f(){int n=1;struct L{int v;L():v(n){}};L l;return l.v;}',
    'int f(){int n=1;struct L{int g(int a=n){return a;}};L l;return l.g();}',
    'int f(){const int n=1;struct L{int h(){const int&r=n;return r;}};L l;return l.h();}',
    'int f(){const int n=1;struct L{const int*h(){return &n;}};return 0;}',
    'int f(){int a[3];struct L{int g(){return a[0];}};return L().g();}',
    'int f(int n){auto k=[&]{struct L{int g(){return n;}};return L().g();};return k();}',
    'int f(int n){struct L{int g(){auto k=[&]{return n;};return k();}};return L().g();}',
    'int f(){struct L{static int s;};return 0;}',
    'int f(){struct L{static constexpr int s=1;};return L::s;}',
    'int f(){struct L{template<class T>int g(T t){return 1;}};return L().g(1);}',
    'int f(){struct L{template<class T>struct M{};};return 0;}',
    'int f(){class L{int g(){return 1;}};return L().g();}',
    'int f(){struct L{~L()=delete;};L l;return 0;}',
    'struct B{virtual int g()=0;};int f(){struct L:B{int g(int)override{return 1;}};return 0;}',
    'struct O{int m;int f(){struct L{int g(){return m;}};return L().g();}};',
    'int f(){struct L{int v;};return 0;}int g(){L l;return 0;}',
    'int f(){struct L{int v;int g(){return w;}};int w=1;return 0;}',
    'int f(){struct L;L l;return 0;}',
    'struct L{int v;};int f(){struct L;return sizeof(L);}',
    'int f(){struct L*p=nullptr;return p->v;}',
    'int f(){struct L;union L{int v;};return 0;}',
    'int f(){{enum E{A};}return A;}',
    'int f(){enum E{A};enum E{B};return 0;}',
    'int f(){enum E{A};int A=1;return A;}',
    'int f(){enum E{A};E e=0;return e;}',
    'int f(){enum class E{A};return E::A;}',
    'enum E{A}f();',
    'int f(enum E{A}x);',
    'const enum E{A}x;',
    'int f(){return sizeof(enum E{A});}',
    'struct S{private:enum E{A}e;};int f(){return S::A;}',
)
GAPS = (
    ('int f(){struct L{int v;friend int q(L);};return 0;}', 'cpp.unsupported.classes'),
    ('int f(){struct L{int v;friend class Q;};return 0;}', 'cpp.unsupported.classes'),
    ('int f(){extern int e;struct L{int g(){return e;}};return L().g();}', 'cpp.unsupported.syntax'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
