"""Unions with functions, constructors, default member initializers and class members.

N4659 [class.union], [class.base.init]/8-9, [class.mem]/9, [class.ctor]/5. A
constructor initializes at most one member. A member can have a class with
constructors if its copies and its destruction are trivial.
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
    ('order-of-calls', 1675556580, r'''
''' + RECORDER + r'''
struct P { int x; P() : x(1) { printf("P()\n"); } P(int v) : x(v) { printf("P(%d)\n", v); } };
union U { int i; P p; U() { printf("U()\n"); } U(int v) : p(v) { printf("U(int)\n"); } U(P q, int) : p{q} {} ~U() { printf("~U\n"); } };
union D { P p = 5; int i; D() {} D(int v) : i(v) {} };
struct Tagged { bool number; union Value { double d{}; P p; Value() {} } v; Tagged() : number(true) {} Tagged(int k) : number(false) { v.p = P(k); } void show() const { if (number) printf("number %g\n", v.d); else printf("object %d\n", v.p.x); } };
int cpp_test_entry() { { U a, b(3); U c(P(4), 0); printf("%d %d\n", b.p.x, c.p.x); } D d, e(7); printf("%d %d\n", d.p.x, e.i); Tagged t, u(8), w = u; t.show(); w.show(); t = u; t.show();
  return recorded();
}
'''),
    ('scalar-union', 273504, r'''
#include <cstdint>
#include <new>
template <class T> struct Cx { T re; T im; constexpr Cx(const T &r = T(), const T &i = T()) : re(r), im(i) {} };
class Scalar { enum class Tag { d, i, z, p }; Tag tag; union v_t { double d{}; int64_t i; uint64_t u; Cx<double> z; int *p; v_t() {} } v; public: Scalar() : Scalar(int64_t(0)) {} Scalar(int64_t vv) : tag(Tag::i) { v.i = vv; } Scalar(double vv) : tag(Tag::d) { v.d = vv; } Scalar(Cx<double> vv) : tag(Tag::z) { v.z = vv; } Scalar(int *q) : tag(Tag::p) { v.p = q; } Scalar(Scalar &&o) noexcept : tag(o.tag) { moveFrom(static_cast<Scalar &&>(o)); } Scalar(const Scalar &) = default; Scalar &operator=(const Scalar &) = default; void moveFrom(Scalar &&o) { v = o.v; tag = o.tag; o.tag = Tag::i; o.v.i = 0; } int get() const { switch (tag) { case Tag::d: return int(v.d); case Tag::i: return int(v.i); case Tag::z: return int(v.z.re * 10 + v.z.im); case Tag::p: return *v.p; } return -1; } };
int cpp_test_entry() { int n = 8; Scalar a(2.5), b(int64_t(7)), c(Cx<double>(3, 4)), d(&n), e; Scalar f = c; Scalar g(static_cast<Scalar &&>(b)); e = d; int r = a.get(); r = r * 10 + g.get(); r = r * 100 + f.get(); r = r * 10 + e.get(); return r * 10 + b.get() + int(sizeof(Scalar)); }
'''),
    ('functions', 352329, r'''
union U { int i; unsigned char b[4]; float f; static int count(int n) { return n + 1; } int low() const { return b[0]; } void set(int v) { i = v; } U &add(int k) { i += k; return *this; } int far() const; explicit operator bool() const { return i != 0; } friend int peek(const U &u) { return u.b[1]; } bool operator==(const U &o) const { return i == o.i; } template <class T> T as() const { return T(i); } typedef int type; enum { K = 4 }; }; int U::far() const { return b[2]; }
int cpp_test_entry() { U u; u.set(0x030201); U w = u; w.add(1); int r = u.low() + peek(u) * 10 + u.far() * 100 + w.b[0] * 1000; r += U::count(4) * 10000 + (u == w ? 1 : 0) + (bool(w) ? 100000 : 0) + int(u.as<long>() == 0x030201) * 200000; return r + U::K + int(sizeof(U)); }
'''),
    ('constructors', 143742, r'''
union A { int i; double d; A(int v) : i(v) {} A(double v) : d(v) {} A() : A(5) {} A(const char *s) : d{} { i = s[0]; } }; union B { char c; int i = 7; short s; }; union C { char c; int i = 9; long l; C(char x) : c(x) {} C() {} C(long x, int) : l(x) {} }; struct H { int t; A a; B b; C c; H() : t(1), a(2.5) {} H(int k) : t(k), a(k), c('x') {} };
int cpp_test_entry() { A a, a2(3), a3(4.5), a4("A"); B b, b1{}, b2 = {'a'}; C c, c1('b'), c2(6L, 0); H h, k(2); int r = a.i + a2.i * 10 + int(a3.d) * 100 + (a4.i == 'A') * 1000; r = r * 10 + b.i; r = r * 10 + b1.i; r += (b2.c == 'a') * 2 + c.i + (c1.c == 'b') + int(c2.l); return r + int(h.a.d) + h.b.i + h.c.i + k.a.i + k.b.i + k.c.c; }
'''),
    ('class-members', 16221, r'''
struct T { int a; int b; constexpr T(int x = 3, int y = 4) : a(x), b(y) {} int sum() const { return a + b; } }; struct D { int q = 6; }; union U { int i; T t; U() : t() {} U(int v) : i(v) {} U(int x, int y) : t(x, y) {} U(const T &o) : t(o) {} }; union V { D d; int j; V() : j(2) {} V(int k) : d{k} {} }; union W { int i; T t; }; struct K { U u; W w; int n; K() : u(1, 2), w{5}, n(0) {} };
int cpp_test_entry() { U a, b(9), c(5, 6), d(T(7, 8)); V v, w(3); K k; W x{4}; W y = x; T t = d.t; return a.t.sum() + b.i * 10 + c.t.sum() * 100 + d.t.sum() * 1000 + v.j + w.d.q + k.u.t.sum() + k.w.i + y.i + t.a; }
'''),
    ('arrays-and-heap', 12558, r'''
#include <new>
struct T { int a; T(int x = 3) : a(x) {} }; union Slot { long pad; T t; int raw[2]; Slot() : raw{1, 2} {} ~Slot() {} }; union Node { Node *next; T t; int k = 11; }; template <class X> union Box { X x; char raw[sizeof(X)]; Box(X v) : x(v) {} X take() { return x; } };
int cpp_test_entry() { Slot s[3]; Slot *p = new Slot(); Slot *q = new Slot[2]; new (&s[1].t) T(5); Node n; Node *m = new Node(); Box<int> b(12); Box<double> e(1.5); int r = s[0].raw[0] + s[0].raw[1] * 10 + s[1].t.a * 100 + p->raw[1] * 1000 + q[1].raw[0] * 10000; delete p; delete[] q; r += n.k + m->k + b.take() + int(e.take() * 2); delete m; return r; }
'''),
    ('constant', 65, r'''
union U { int i; double d; constexpr U(int v) : i(v) {} constexpr U(double v) : d(v) {} constexpr int get() const { return i; } }; union B { char c; int i = 7; }; constexpr U u(5); constexpr U w(2.5); constexpr B b{}; struct S { B b; int n = 3; }; constexpr S s{}; static_assert(u.get() == 5 && w.d == 2.5 && b.i == 7 && s.b.i == 7, "");
int cpp_test_entry() { static U k(8); static const U m(4.0); constexpr U z(6); return u.i + int(w.d * 10) + b.i + s.b.i + s.n + k.i + int(m.d) + z.get(); }
'''),
    ('static-members', 497, r'''
union U { int a; static int s; static constexpr int k = 4; static int next() { return s++; } }; int U::s = 3;
template <class T> union V { T a; char raw[sizeof(T)]; T c = 2; V() {} V(T x) : a(x) {} V(T x, int) : c(x) {} T get() const { return a; } static T twice(T x) { return x * 2; } T far(T o); }; template <class T> T V<T>::far(T o) { return a - o; }
struct S { union In { int a; S *b; In() : a(3) {} int g() const { return a; } } v, *w; const In x; struct P { int a, b; } one = {1, 2}, two[2]; S() : w(&v) { two[1].b = 6; } };
int cpp_test_entry() { U::next(); V<int> v(7), d; V<double> e(2.5, 0), h; S s; return U::next() + U::s * 10 + U::k * 100 + v.get() + V<int>::twice(4) + v.far(2) + d.c + int(e.c * 2) + int(h.c) + s.w->g() + s.x.g() + s.one.b + s.two[1].b; }
'''),
    ('dirty-union', 10020, r'''
union U { char c; long l; }; union D { char c = 5; long l; }; struct S { int a; U u; }; union A { char c; long v[3]; };
static void dirty() { volatile long a[24]; for (int i = 0; i < 24; ++i) a[i] = -1; } static long one(int k) { U u{}; if (k) u.c = 1; return u.l; } static long two() { S s{}; return s.u.l + s.a; } static long three() { A a = {}; return a.v[0] | a.v[2]; } static long four() { S s = {3}; return s.u.l; } static long five() { A a = A(); return a.v[1]; }
int cpp_test_entry() { dirty(); long r = one(0); dirty(); r = r * 2 + one(1); dirty(); r = r * 10 + two(); dirty(); r = r * 10 + three(); dirty(); r = r * 10 + four(); dirty(); r = r * 10 + five(); static U s{}; static D d{}; D e{}; return int(r) + int(s.l) + d.c * 3 + e.c; }
'''),
    ('former-gaps', 72372, r'''
struct P { int x; P() : x(6) {} P(int v) : x(v) {} }; struct S { union { int a; P p{}; }; int z = 1; }; struct Q { int n; union { int a = 3; long b; }; }; union W { char a; int b; }; static W ws[2] = {{1}, {2}}; union F { int v; friend int f(F u) { return u.v; } }; union M { P p; int k; }; struct H { union { P q; char c; }; H() : q(8) {} H(int) : c('c') {} };
int cpp_test_entry() { S s; Q q{1, {5}}, q2{2}; F u{7}; M m = {P(4)}; M o = m; H h, g(1); W w[3] = {{'x'}, {}, 'y'}; return s.p.x + s.z + q.a * 10 + q2.a * 100 + ws[1].a * 1000 + f(u) * 10000 + o.p.x + h.q.x + (g.c == 'c') + (w[0].a == 'x') + w[1].b + (w[2].a == 'y'); }
'''),
    ('union-optional', 280339345, r'''
#include <new>
#include <utility>
#include <string>
int live; struct N { int v; N(int v) : v(v) { live++; } N(const N &o) : v(o.v) { live++; }
  N(N &&o) noexcept : v(o.v) { o.v = -1; live++; } ~N() { live--; } };
template <class T> class Opt { bool has; union { char none; T value; }; public: Opt() : has(false), none(0) {}
  Opt(const T &v) : has(true), value(v) {} Opt(const Opt &o) : has(o.has), none(0) {
  if (has) new (&value) T(o.value); } Opt(Opt &&o) : has(o.has), none(0) {
  if (has) new (&value) T(std::move(o.value)); } Opt &operator=(const Opt &o) { if (this != &o) { reset();
  if (o.has) { new (&value) T(o.value); has = true; } } return *this; } ~Opt() { reset(); } void reset() {
  if (has) value.~T(); has = false; } const T &operator*() const { return value; } explicit operator bool() const {
  return has; } };
Opt<N> make(int v) { return Opt<N>(N(v)); }
int cpp_test_entry() { int r = 0; { Opt<N> a = make(4), b, c(a); b = c; r = (*a).v + (*b).v * 10 + live * 100;
  Opt<N> d(std::move(a)); r += (*a).v * 1000 + (*d).v * 10000; a.reset(); r += live * 100000; }
  Opt<std::string> s(std::string("hello, a string that is long")); Opt<std::string> t(s);
  return r + live * 1000000 + (*t).size() * 10000000 + !Opt<int>(); }
'''),
    ('named-union', 447, r'''
#include <string>
#include <new>
union U { std::string s; int i; U() : i(7) {} U(const char *p) : s(p) {} ~U() {} };
struct H { U u; bool str; H() : str(false) {} H(const char *p) : u(p), str(true) {} ~H() {
  if (str) u.s.~basic_string(); } };
int cpp_test_entry() { H a, b("four"); U *p = new U("heap"); int r = p->s.size(); using S = std::string; p->s.~S();
  delete p; return a.u.i + b.u.s.size() * 10 + r * 100; }
'''),
    ('union-traits', 175235976, r'''
#include <type_traits>
#include <string>
union A { std::string s; int i; }; union B { std::string s; int i; B(); ~B(); }; struct C { union { std::string s;
  int i; }; C(); ~C(); }; struct D { union { std::string s; int i; }; }; union E { int a; float b; }; struct Dt {
  ~Dt(); }; union F { Dt d; int i; }; struct Cp { Cp(const Cp &); Cp(); }; union G { Cp c; int i; };
struct As { As &operator=(const As &); }; union I { As a; int i; };
template <class T> constexpr int traits() {
  return std::is_default_constructible<T>::value + 2 * std::is_copy_constructible<T>::value + 4 * std::is_move_constructible<T>::value + 8 * std::is_copy_assignable<T>::value + 16 * std::is_move_assignable<T>::value + 32 * std::is_destructible<T>::value + 64 * std::is_trivially_destructible<T>::value + 128 * std::is_trivially_copyable<T>::value; }
int cpp_test_entry() { int r = 0;
  for (int v : {traits<A>(), traits<B>(), traits<C>(), traits<D>(), traits<E>(), traits<F>(), traits<G>(), traits<I>()}) r = r * 31 + v; return r; }
'''),
    ('union-throw', 2103012, r'''
#include <new>
int log_; struct N { int k; N(int k) : k(k) {} ~N() { log_ = log_ * 10 + k; } }; struct T { T(bool b) {
  if (b) throw 1; } };
struct X { union { N n; int i; }; N m; T t; X(bool b) : n(1), m(2), t(b) {} X(int v) : i(v), m(3), t(true) {} ~X() {
  n.~N(); } };
int cpp_test_entry() { try { X x(true); } catch (int) {} log_ = log_ * 10; try { X x(5); } catch (int) {}
  log_ = log_ * 10; { X x(false); } return log_; }
'''),
    ('union-values', 29453, r'''
#include <string>
#include <new>
template <class T> struct Slot { signed char d = -1; Slot() {} ~Slot() {} template <class... A> void put(A &&...a) {
  new (&value) T(static_cast<A &&>(a)...); d = 1; } void drop() { value.~T(); d = -1; } union { T value; }; };
  struct U { union { std::string s; int i; }; U() : i(3) {} ~U() {} }; int cpp_test_entry() { Slot<std::string> s;
  s.put("abc"); int r = s.value.size(); s.value += "de"; r += s.value.size() * 10; s.drop(); Slot<int> i; i.put(4);
  U u; return r + i.value * 100 + s.d * 1000 + u.i * 10000; }
'''),
)
INVALID = (
    'union U{int a;int b;U():a(1),b(2){}};',
    'union U{int a=1;int b=2;};',
    'union U{const int a;const long b;};int f(){U u;return 0;}',
    'struct T{int x;T(int v):x(v){}};union U{int a;T t;};int f(){U u;return 0;}',
    'struct T{int x;T():x(2){}};union U{int a;T t;U()=default;};int f(){U u;return u.a;}',
    'struct T{int x;T():x(2){}};union U{T t;int a;};int f(){U u=U();return u.t.x;}',
    'struct T{int x;T(int v):x(v){}};struct S{union{T t;int a;};};int f(){S s;return 0;}',
    'struct T{int x;T(int v):x(v){}};struct S{union{T t;int a;}u;};int f(){S s;return 0;}',
    'struct T{const int c;T():c(1){}};union U{T t;int a;U():t(){}};int f(){U u,v;u=v;return 1;}',
    'union U{virtual int f();};',
    'union U{int a;U(int);};int f(){U u;return 0;}',
    'union U{int a;private:int b;public:int g(){return b;}};int f(){U u;return u.b;}',
    'union U{int a;int f()const{a=3;return a;}};',
    'union U{int a;long b;constexpr U():a(1){}};constexpr U u;static_assert(u.b==1,"");',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;};void f(){U u;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}};void f(){U u;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}~U(){}};void f(){U u;U v(u);}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}~U(){}};void f(){U u,v;u=v;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};struct U{union{N n;int i;};U(){}~U(){}};void f(){U u;U v(u);}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};struct U{union{N n;int i;};U(){}~U(){}};void f(){U u,v;u=v;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};struct U{union{N n;int i;};U(){}};void f(){U u;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};struct U{union{N n;int i;};};void f(){U u;}',
    'struct D{~D();};union U{D d;int i;};void f(){U u;}',
    'struct D{~D();};union U{D d;int i=2;};void f(){U u;}',
    'struct C{C();C(const C&);};union U{C c;int i;};void f(){U u;}',
    'struct C{C();C(const C&);};union U{C c;int i=1;};void f(){U u;U v(u);}',
    'struct A{A&operator=(const A&);};union U{A a;int i;};void f(){U u,v;u=v;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;~U(){}};struct S{U u;S(){}};',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}};struct S{U u;S(){}};',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}};struct S{U u;~S(){}};',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;int i;U(){}~U(){}U(const U&)=default;};void f(){U u;U v(u);}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};template<class T>struct S{union{T n;int i;};S():i(1){}};void f(){S<N>t;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};void f(){union{N n;int i;};}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;~U()=default;};void f(U*p){delete p;}',
    'struct N{N(int);N(const N&);N&operator=(const N&);~N();int v;};union U{N n;U()=default;};void f(){new U;}',
)
GAPS = (
    ('struct T{int x;T():x(2){}};union U{T t;int a;};int f(){U u{};return u.t.x;}', 'cpp.unsupported.constructor-list-initialization'),
    ('struct S{union{int a=5;long b;}u;};', 'cpp.unsupported.classes'),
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
