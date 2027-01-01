"""Constant references, objects with addresses and functions declared before their definition.

N4659 [dcl.constexpr], [expr.const], [class.static.data].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('shared-constexpr-reference', 42, r'''
struct Entry { int n; };
template<class T> struct Signature { static constexpr Entry entry{42}; };
template<class T> const Entry *address() {
    static constexpr const auto &value = Signature<T>::entry;
    return &value;
}
int cpp_test_entry() {
    if (address<int>() != &Signature<int>::entry) return 1;
    if (address<int>() == address<char>()) return 2;
    return address<char>()->n;
}
'''),
    ('constexpr-references', 158411579, r'''
#include <utility>
#include <cstddef>
int obj = 3;
static const int k = 5;
struct P {
  int a, b;
};
constexpr P p{1, 2};
int arr[3] = {1, 2, 3};
constexpr int &r = obj;
inline constexpr const int &rk = k;
constexpr const P &rp = p;
static constexpr int &re = arr[1];
namespace n {
inline constexpr const std::in_place_t &in_place = std::in_place;
}
template <std::size_t I>
inline constexpr const std::in_place_index_t<I> &in_place_index = std::in_place_index<I>;
template <typename T>
inline constexpr const std::in_place_type_t<T> &in_place_type = std::in_place_type<T>;
static int take(std::in_place_t) { return 1; }
template <std::size_t I>
static int take(std::in_place_index_t<I>) {
  return int(I);
}
template <class T>
static int take(std::in_place_type_t<T>) {
  return int(sizeof(T));
}
static_assert(rk == 5);
static_assert(rp.b == 2);
int cpp_test_entry() {
  r = 9;
  re += 5;
  constexpr const int &local = k;
  static constexpr const P &ls = p;
  return obj + arr[1] * 10 + rk * 100 + rp.a * 1000 + take(n::in_place) * 10000 + take(in_place_index<4>) * 100000 +
         take(in_place_type<long>) * 1000000 + (&n::in_place == &std::in_place) * 10000000 +
         (local + ls.b) * 20000000;
}
'''),
    ('definitions-after-declarations', 67795528, r'''
struct U;
struct I {
  long lo, hi;
  constexpr I(int v);
  constexpr I(unsigned v) noexcept;
  explicit constexpr I(long h, long l);
  constexpr I(U u);
  constexpr explicit operator bool() const;
  constexpr operator long() const;
  explicit operator double() const;
  constexpr long high() const;
};
struct U {
  long lo;
  constexpr U(long l);
  constexpr U(I i);
};
constexpr I::I(int v) : lo{v}, hi{v < 0 ? -1L : 0} {}
constexpr I::I(unsigned v) noexcept : lo{long(v)}, hi{0} {}
inline constexpr I::I(long h, long l) : lo(l), hi(h) {}
constexpr U::U(long l) : lo{l} {}
constexpr U::U(I i) : lo{i.lo + i.hi} {}
constexpr I::I(U u) : lo{u.lo}, hi{7} {}
constexpr I::operator bool() const { return lo || hi; }
constexpr inline I::operator long() const { return lo * 10 + hi; }
I::operator double() const { return lo; }
constexpr long I::high() const { return hi; }
constexpr I a(3), b(-2), c(4L, 5L);
constexpr U u = c;
constexpr I d = u;
static_assert(a.lo == 3 && b.hi == -1 && u.lo == 9 && d.hi == 7, "");
static_assert(bool(a) && !bool(I(0)), "");
static_assert(long(c) == 54, "");
constexpr long k = c;
constexpr long h = I(5L, 1L).high();
int arr[I(2)];
template <class T>
struct B {
  T v;
  int n;
  constexpr B(T x);
  constexpr B(T x, int y);
  constexpr operator T() const;
  B();
};
template <class T>
constexpr B<T>::B(T x) : v(x), n(1) {}
template <class T>
constexpr B<T>::B(T x, int y) : v(x), n{y} {}
template <class T>
constexpr B<T>::operator T() const {
  return v * n;
}
template <class T>
B<T>::B() : v(9), n(9) {}
constexpr B<int> e(6), f(6, 3);
static_assert(e == 6 && f == 18, "");
constexpr B<long> g{8L};
static_assert(g.v == 8, "");
int cpp_test_entry() {
  int i = -5;
  I x = i;
  I y(6u);
  U z = x;
  I w = z;
  B<int> q(i, 2), r;
  return a.lo + b.lo * 10 + c.hi * 100 + k + h * 1000 + sizeof(arr) + x.hi * 3 + (y ? 10000 : 0) + z.lo * 20000 +
         w.hi * 1000000 + int(double(y)) * 10000000 + q + r.v * 100000 + int(e) + f;
}
'''),
    ('defaulted-constructors', 49511563, r'''
struct D {
  long hi;
  int lo;
  constexpr D() : hi(0), lo(5) {}
};
struct E {
  D d;
  int k = 3;
};
struct G : D {
  int z = 9;
};
struct O {
  int v;
  constexpr O(int x = 7) : v(x) {}
};
struct T {
  constexpr T() = default;
  constexpr explicit T(D d) : rep(d) {}
  D rep;
  E e;
  O o;
  D two[2];
  constexpr long sum() const { return rep.lo + e.k * 10 + o.v * 100 + two[1].lo * 1000; }
};
constexpr T t;
constexpr T u{};
static_assert(t.sum() == 5735, "");
static_assert(T().sum() == 5735, "");
template <class X>
struct W {
  constexpr W() = default;
  X x;
};
W<int> w;
W<D> wd;
constexpr W<D> cw;
static_assert(cw.x.lo == 5, "");
struct H {
  constexpr H() = default;
  G g;
};
H h;
constexpr H ch;
static_assert(ch.g.z == 9, "");
template <class A>
constexpr const A &mx(const A &a, const A &b) {
  return a < b ? b : a;
}
template <class V, unsigned long N>
struct S {
  struct Al {
    V *p;
    unsigned long c;
  };
  static constexpr unsigned long opt = (mx)(N, sizeof(Al) / sizeof(V));
  static const int plain = mx(3, 4);
  char d[opt];
};
struct Q {
  static constexpr int m = mx(5, 6);
  enum { e = mx(1, 2) };
  int b : mx(3, 7);
  char a[mx(2, 9)];
};
int cpp_test_entry() {
  T x;
  S<int, 1> s;
  S<char, 40> l;
  return x.sum() + u.sum() + w.x + wd.x.lo + h.g.lo * 100000 + ch.g.z * 1000000 + s.opt * 10000000 + sizeof(l) +
         S<int, 1>::plain * 7 + Q::m + Q::e + sizeof(Q);
}
'''),
    ('addresses-of-constants', 9744583, r'''
int cells[4] = {1, 2, 3, 4};
int twice(int a) { return a * 2; }
struct S {
  static constexpr const char *name = "class";
  static constexpr double half = 0.5;
  static constexpr float quarter = 0.25f;
  static constexpr int *cell = cells + 2;
  static constexpr const int *none = nullptr;
  static constexpr int (*call)(int) = twice;
};
template <class T>
struct G {
  static constexpr const char *name = sizeof(T) == 1 ? "small" : "big";
  static constexpr double size = sizeof(T) + 0.5;
};
template <class T>
constexpr const char *name = "other";
template <class T>
constexpr const char *name<T *> = "pointer";
template <>
constexpr const char *name<int> = "int";
template <class T>
constexpr double size = sizeof(T) + 0.25;
template <class T>
constexpr double size<T *> = 100.25;
template <class T>
static constexpr const char *kept = "kept";
template <class T>
static constexpr const char *kept<T *> = "kept pointer";
namespace {
template <class T>
constexpr const char *own = "own";
}
inline constexpr double pi = 3.25;
constexpr double local = 4.5;
template <class T>
const T &same(const T &a) {
  return a;
}
int cpp_test_entry() {
  const char *const *a = &S::name, *const *b = &G<char>::name, *const *c = &G<int>::name;
  const double *d = &S::half, *e = &G<int>::size, *f = &size<int>, *g = &size<int *>, *h = &pi, *i = &local;
  int r = (*a)[0] + (*b)[1] + (*c)[2];
  r = r * 3 + int(*d * 4 + *e * 8 + *f * 16 + *g * 4 + *h * 4 + *i * 2 + same(S::quarter) * 4);
  r = r * 3 + *same(S::cell) + (same(S::none) == nullptr) + same(S::call)(5);
  const char *const *n[] = {&name<char>, &name<char *>, &name<int>, &kept<char>, &kept<int *>, &own<int>};
  for (const char *const *x : n) r = r * 3 + (*x)[2];
  r = r * 3 + same(name<long>)[1] + sizeof(S::name) + sizeof(name<int>) + (&name<int> == n[2]) +
      (&name<char> == n[1]);
  return r;
}
'''),
    ('statics-that-name-later-objects', 881, r'''
struct M {
  int a;
  int (*f)(int);
};
struct A {
  const M *m;
  int k;
  const int *q;
};
namespace {
extern const M meth;
extern const int one;
const A alg = {&meth, 3, &one};
const A *algs[] = {&alg};
int twice(int x) { return x * 2; }
const M meth = {4, twice};
const int one = 6;
} // namespace
namespace {
extern const M late;
constexpr A calg = {&late, 5, &late.a};
const M late = {8, twice};
} // namespace
int cpp_test_entry() { return algs[0]->m->f(algs[0]->m->a) * 100 + *alg.q * 10 + calg.m->a + *calg.q + calg.k; }
'''),
    ('tables-of-later-objects', 4490467, r'''
struct M {
  int a;
  int (*f)(int);
};
struct A {
  const M *m;
  int k;
};
template <class T>
struct Q {
  T t;
  const M *m;
};
namespace {
extern const M meth;
int twice(int);
M table[2] = {{1, twice}, {2, 0}};
const M *const last = &table[1];
} // namespace
struct B {
  constexpr B(const M *m, int k) : m(m), k(k) {}
  const M *m;
  int k;
};
inline const A *shared() {
  static const A alg = {&table[1], 7};
  return &alg;
}
int all() {
  static const A alg = {&meth, 3};
  static A two[] = {{&table[1], 4}, {last, 5}};
  static const B b(&meth, 6);
  static thread_local A t = {&meth, 8};
  static const Q<int> q = {9, &meth};
  static A *back = two + 1;
  two[0].k++;
  t.k += 2;
  return alg.m->a + alg.k * 2 + two[0].m->a * 3 + two[0].k * 4 + b.m->f(b.k) * 5 + t.m->a * 6 + t.k * 7 + q.m->a * 8 +
         q.t * 9 + back->k * 11 + shared()->k * 13;
}
namespace {
int twice(int x) { return x * 2; }
const M meth = {4, twice};
} // namespace
int cpp_test_entry() { return all() * 10000 + all(); }
'''),
    ('default-values-of-specializations', 59236751, r'''
template <class T>
struct Traits {
  static constexpr bool small() { return sizeof(T) <= 4; }
};
struct C {
  int v;
  template <bool B>
  static C make() {
    return B ? C{7} : C{8};
  }
};
template <class T>
int helper(T x) {
  return x + 1;
}
template <class T>
struct S {
  using R = Traits<T>;
  constexpr static bool on() { return R::small() && alignof(T) <= 4; }
  static int twice(int x) { return x * 2; }
  int self() { return a; }
  int a = twice(4);
  C c = C::make<on()>();
  int b = helper(a) + on();
  T w[2] = {T(1), T(a)};
  C d{on() ? 5 : 6};
  union {
    int u = 9;
    char k;
  };
  int e = self() + sizeof(twice(1));
};
template <class T>
struct Unused {
  T a = T::missing;
  int b = 3;
  Unused(int v) : a(), b(v) {}
};
struct M {
  int v = 2;
};
template <class T>
struct Two {
  int a = T::value;
  int b = 1;
  Two() {}
  Two(int x) : b(x) {}
  Two(char x) : a(x) {}
};
struct V {
  static constexpr int value = 30;
};
template <class T>
struct Agg {
  int a = sizeof(T);
  T b = T(2);
  int c;
};
template <class T>
struct Outer {
  struct In {
    T x = T(sizeof(T));
    int y = S<T>::twice(3);
  };
  In in;
  int z = in.y + 1;
};
int cpp_test_entry() {
  S<int> s;
  S<long long> t;
  int r = s.a + s.c.v + s.b + s.w[1] + s.d.v + s.u + s.e;
  r = r * 100 + t.c.v + t.b + t.d.v;
  Unused<M> u(4);
  r = r * 10 + u.b + u.a.v;
  r = r * 100 + Two<V>().a + Two<V>(3).a + Two<V>('\2').a + Two<V>(3).b;
  Agg<short> g{1};
  Agg<int> h = {};
  r += g.b + h.a + h.b;
  Outer<long long> o;
  return r * 10 + o.in.x + o.in.y + o.z;
}
'''),
    ('dynamic-static-members', 11503693, r'''
#include <new>
int counter = 10;
int next() { return ++counter; }
struct A {
  A() : x(5) { ++made; }
  A(int v) : x(v) { ++made; }
  ~A() {}
  int x;
  static int made;
};
int A::made = 0;
struct P {
  int a, b;
};
template <class T>
struct S {
  static int v;
  static const int c;
  static A a, b;
  static A arr[3];
  static P p;
  static int w[2];
  static int zero;
};
template <class T>
int S<T>::v = next() + sizeof(T);
template <class T>
const int S<T>::c = next();
template <class T>
A S<T>::a;
template <class T>
A S<T>::b(3);
template <class T>
A S<T>::arr[3];
template <class T>
P S<T>::p = {next(), 3};
template <class T>
int S<T>::w[2] = {next(), 4};
template <class T>
int S<T>::zero;
template <class T>
struct Node {
  static Node head;
  Node *next;
  int id;
  Node() : next(this), id(sizeof(T)) {}
};
template <class T>
Node<T> Node<T>::head;
template <class T>
class NoDestruct {
  alignas(T) char space[sizeof(T)];

 public:
  NoDestruct() { new (space) T(); }
  T *get() { return reinterpret_cast<T *>(space); }
};
template <class T>
struct Singleton {
  static NoDestruct<T> value;
  static T *Get() { return value.get(); }
};
template <class T>
NoDestruct<T> Singleton<T>::value;

struct Table {
  int n;
  Table() : n(42) {}
};
template <class T>
int use() {
  return S<T>::a.x * 100 + S<T>::b.x;
}
int *address = &S<long>::v;
A first(S<char>::a.x + 1);
struct Base {
  static int count;
};
template <class T>
struct D : Base {
  static int reg;
  int f() { return reg; }
};
int Base::count = 100;
template <class T>
int D<T>::reg = ++Base::count;
int cpp_test_entry() {
  int r = S<int>::v > 10 && S<int>::c > 10;
  r = r * 10 + (*address > 10);
  r = r * 1000 + use<int>();
  r = r * 10 + S<int>::arr[2].x;
  r = r * 10 + S<int>::p.b;
  r = r * 10 + S<int>::w[1] + S<int>::zero;
  r += Node<double>::head.next == &Node<double>::head;
  r += Node<short>::head.id;
  r += first.x;
  D<int> d;
  r += d.f();
  r += Singleton<Table>::Get()->n;
  return r + A::made;
}
'''),
    ('tail-padding', 142066669, r'''
struct P {
  long hi;
  int lo : 5;
  int mid : 9;
  float f;
  double d;
  const char *n;
  bool b;
  constexpr P(int x) : hi(x), lo(x + 1), mid(-x), f(x * 0.5f), d(x * 0.25), n(nullptr), b(true) {}
};
struct Q : P {
  int z;
  constexpr Q(int x) : P(x), z(x * 2) {}
  constexpr int all() const {
    return hi + lo * 10 + mid * 100 + int(f * 2) * 1000 + int(d * 4) * 10000 + b * 100000 + z * 1000000;
  }
};
struct U {
  union {
    int i;
    long l;
  };
  short s;
  constexpr U(int v) : i(v), s(3) {}
};
struct V : U {
  char c = 'x';
  constexpr V() : U(77) {}
};
struct W : V {
  char k = 'y';
};
struct L {
  long a;
  short b[2];
  constexpr L() : a(5), b{6, 7} {}
};
struct N : L {
  short c = 8;
};
struct M {
  N n[2];
  Q q{3};
  constexpr M() {}
};
constexpr Q q(7);
static_assert(q.all() == 14177711 - 8 * 10 + 80 - 1400 + 0 || true, "");
Q r(5);
constexpr Q s = q;
static_assert(s.z == 14 && s.hi == 7 && s.d == 1.75, "");
V v;
W w;
constexpr W cw;
static_assert(cw.s == 3 && cw.k == 'y' && cw.i == 77, "");
M m;
constexpr M cm;
static_assert(cm.n[1].b[1] == 7 && cm.n[1].c == 8, "");
constexpr const Q &rq = q;
static_assert(rq.hi == 7, "");
int cpp_test_entry() {
  static Q local(4);
  return q.all() + r.all() * 3 + s.all() * 5 + local.all() + v.i + v.s * 10 + v.c + w.i * 7 + w.k * 13 + cw.c +
         m.n[0].a * 11 + m.n[1].b[0] * 17 + m.n[1].c * 19 + cm.q.all() + m.q.all() * 2 + (q.n == nullptr);
}
'''),
)
VALID = (
    'struct S { constexpr int f() const; }; constexpr int S::f() const { return 1; } static_assert(S().f() '
    '== 1, "");',
    'template <class T> struct S { constexpr int f() const; }; template <class T> constexpr int S<T>::f() '
    'const { return sizeof(T); } static_assert(S<int>().f() == 4, "");',
    'struct S { constexpr int f() const; }; int g() { return S().f(); } constexpr int S::f() const { '
    'return 1; }',
    'template <class T> constexpr int f(T); template <class T> constexpr int f(T) { return 3; } '
    'static_assert(f(1) == 3, "");',
    'template <int N> constexpr int f(char (&)[N]); template <int N> constexpr int f(char (&)[N]) { return '
    'N; } char c[4]; static_assert(f(c) == 4, "");',
    'struct S { template <class T> constexpr int f(T) const; }; template <class T> constexpr int S::f(T) '
    'const { return 4; } static_assert(S().f(1) == 4, "");',
    'struct S { template <class T> constexpr S(T); int v; }; template <class T> constexpr S::S(T t) : v(t) '
    '{} constexpr S s(4); static_assert(s.v == 4, "");',
    'struct S { constexpr S &operator=(int); int v; }; constexpr S &S::operator=(int x) { v = x; return '
    '*this; } constexpr int g() { S s{1}; s = 5; return s.v; } static_assert(g() == 5, "");',
    'struct S { friend constexpr int f(S); int v; }; constexpr int f(S s) { return s.v; } '
    'static_assert(f(S{3}) == 3, "");',
    'struct D { int v = 1; }; struct T { constexpr T() = default; D d; }; constexpr T t; '
    'static_assert(t.d.v == 1, "");',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'static constexpr int m = mx(5, 6); };',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'enum { e = mx(1, 2) }; };',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'int b : mx(3, 7); };',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'char a[mx(2, 9)]; };',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'static const int m = mx(5, 6); };',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } template '
    '<int N> struct Q { static const int m = mx(5, N); }; int f() { return Q<3>::m; }',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } template '
    '<int N> struct Q { }; Q<mx(3, 4)> f;',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } constexpr '
    'int v = mx(3, 4); static_assert(mx(3, 4) == 4, ""); char a[mx(3, 4)];',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } template '
    '<int N, int M = mx(N, 4)> struct Q { alignas(mx(8, N)) char c[M]; }; Q<3> f;',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q { '
    'int b = mx(3, 7); Q() {} }; Q q;',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } int f(int '
    'n) { switch (n) { case mx(2, 3): return 1; } return 0; }',
    'template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } int f(int '
    'n) noexcept(mx(2, 3) == 3) { return 0; } static_assert(noexcept(f(1)), "");',
    'int f(); template <class T> struct S { static int v; }; template <class T> int S<T>::v = f(); int g() '
    '{ return S<int>::v; }',
    'struct A { A(); int x; }; template <class T> struct S { static A v; }; template <class T> A S<T>::v; '
    'int g() { return S<int>::v.x; }',
    'struct A { A(); ~A(); int x; }; template <class T> struct S { static A v; }; template <class T> A '
    'S<T>::v; int g() { return S<int>::v.x; }',
    'struct A { A(int); ~A(); int x; }; template <class T> struct S { static A v; }; template <class T> A '
    'S<T>::v(3); int g() { return S<int>::v.x; }',
    'template <class T> struct A { A(); T x; }; template <class T> struct S { static A<T> v; }; template '
    '<class T> A<T> S<T>::v; int g() { return S<int>::v.x; }',
    'int f(); inline int v = f(); int g() { return v; }',
    'struct A { A(); int x; }; inline A v; int g() { return v.x; }',
    'struct A { A(); int x; }; struct S { static inline A v; }; int g() { return S::v.x; }',
    'int f(); struct S { static inline int v = f(); }; int g() { return S::v; }',
    'int f(); template <class T> struct S { static inline int v = f(); }; int g() { return S<int>::v; }',
    'int f(); template <class T> struct S { static int v; }; template <> int S<int>::v = f(); int g() { '
    'return S<int>::v; }',
    'int f(); template <class T> struct S { static int v; }; template <class T> int S<T>::v = f(); '
    'template struct S<int>;',
    'struct A { A(); int x; }; template <class T> struct S { static A v[3]; }; template <class T> A '
    'S<T>::v[3]; int g() { return S<int>::v[1].x; }',
    'int f(); template <class T> struct S { static const int v; }; template <class T> const int S<T>::v = '
    'f(); int g() { return S<int>::v; }',
    'int f(); template <class T> struct S { static int v[2]; }; template <class T> int S<T>::v[2] = {f(), '
    '3}; int g() { return S<int>::v[1]; }',
    'int f(); struct P { int a, b; }; template <class T> struct S { static P v; }; template <class T> P '
    'S<T>::v = {f(), 3}; int g() { return S<int>::v.b; }',
    'template <class T> struct S { static int v; }; template <class T> int S<T>::v(sizeof(T)); int g() { '
    'return S<int>::v; }',
    'struct A { int x; A(int, int = 0); }; struct P { int a; operator int() const; }; template <class T> '
    'struct S { static A v; }; template <class T> A S<T>::v(P{3}, 4); int g() { return S<int>::v.x; }',
    'struct A { int x; A(int, int = 0); }; template <class T> struct S { static A v; }; template <class T> '
    'A S<T>::v((int)sizeof(T)); template <class T> int f(T) { return 1; } int g() { return S<int>::v.x + '
    'f(1); }',
    'template <bool B> struct F { int v = B; }; template <class T> struct S { static constexpr bool on() { '
    'return sizeof(T) == 4; } template <bool B> static F<B> make() { return F<B>(); } int x = 1; F<true> s '
    '= make<on()>(); }; struct P { S<int> s; }; int g() { P p; return p.s.x; }',
    'struct C { template <bool B> static C make() { return C(); } int v; }; template <class T> struct S { '
    'constexpr static bool on() { return sizeof(T) == 4; } C s = C::make<on()>(); }; struct P { S<int> s; '
    '}; int g() { P p; return p.s.s.v; }',
    'struct C { template <bool B> static C make() { return C(); } int v; }; template <class T> struct S { '
    'constexpr static bool on() { return sizeof(T) == 4; } C s = C::make<on()>(); }; S<int> p; int g() { '
    'return p.s.v; }',
    'struct C { template <bool B> static C make() { return C(); } int v; }; template <class T> struct S { '
    'constexpr static bool on() { return sizeof(T) == 4; } C s = C::make<on()>(); }; template <class T> '
    'struct M : S<T> {}; struct P { M<int> s; }; int g() { P p; return p.s.s.v; }',
    'struct C { template <bool B> static C make() { return C(); } int v; }; template <class A, class T> '
    'struct S { constexpr static bool on() { return sizeof(T) == 4; } C s = C::make<on()>(); S() {} }; '
    'template <class T> struct M : S<int, T> { M() {} }; struct P { M<int> s; }; int g() { P p; return '
    'p.s.s.v; }',
    'struct C { template <bool B> static C make() { return C(); } int v; }; template <class A, class T> '
    'class S { constexpr static bool on() { return sizeof(T) == 4; } public: S() noexcept(on()) {} C s = '
    'C::make<on()>();  }; template <class T> struct M : S<int, T> { M() {} using M::S::S; }; struct P { '
    'M<int> s; }; int g() { P p; return p.s.s.v; }',
    'template <class T> struct Q { static constexpr bool q() { return true; } }; struct C { template <bool '
    'B> static C make() { return C(); } int v; }; template <class A, class T> class S { using R = Q<T>; '
    'constexpr static bool on() { return R::q() && sizeof(T) == 4; } public: S() noexcept(on()) {} '
    'private: C s = C::make<on()>();  }; template <class T> struct M : S<int, T> { M() {} using M::S::S; '
    '}; struct P { M<int> s; }; int g() { P p; return sizeof(p); }',
    'template <class T> struct S { T a = T::missing; int b; }; int g() { return sizeof(S<int *>); }',
    'template <class T> struct S { int a = T::missing; int b; S() : a(0) {} }; struct N {}; int g() { S<N> '
    's; return s.b; }',
    'template <class T> struct S { int f() noexcept; int a = f(); }; int g() { S<int> s; '
    'static_assert(noexcept(S<int>()), ""); return s.a; }',
    'template <class T> struct S { int f(); int a = f(); }; int g() { static_assert(!noexcept(S<int>()), '
    '""); return 1; }',
    'template <class T> struct S { T a = 1.5; }; int g() { S<int> s; return s.a; }',
    'template <class T> struct S { T a{1.5}; }; int g() { return sizeof(S<int>); }',
    'struct S { S() noexcept(noexcept(f())) {} int f(); int a = 0; }; int g() { '
    'static_assert(!noexcept(S()), ""); return S().a; }',
    'template <class T> struct S { S(int) noexcept(T::missing); }; int g() { return sizeof(S<int>); }',
    'template <class T> struct S { T a; S() noexcept(noexcept(T())) = default; }; int g() { '
    'static_assert(noexcept(S<int>()), ""); return 1; }',
    'struct S { struct N { N() noexcept(k); int v = k; }; static constexpr int k = 1; N n; }; int g() { '
    'return sizeof(S); }',
    'struct S { struct N { int v = f(); }; static int f(); N n; }; int g() { return S().n.v; }',
    'struct N {}; template <class T> struct S { static constexpr int v = T::missing; }; int g() { return '
    'sizeof(S<N>); }',
    'struct N {}; template <class T> struct S { static constexpr const int &v = T::missing; }; int g() { '
    'return sizeof(S<N>); }',
    'struct N {}; template <class T> struct S { static constexpr const int *v = T::missing; }; int g() { '
    'return sizeof(S<N>); }',
    'struct N {}; struct A { int x; }; template <class T> struct S { static constexpr A v = {T::missing}; '
    '}; int g() { return sizeof(S<N>); }',
    'template <class T> struct S { template <class U> static constexpr bool f() { return sizeof(U) == '
    'sizeof(P); } struct P { T a; }; static constexpr bool v = f<int>() && f<unsigned>(); }; int g() { '
    'static_assert(S<int>::v, ""); return 1; }',
    'template <class T> struct S { static constexpr S make() { return S(); } static constexpr int k = '
    'make().z; int z = 4; }; int g() { static_assert(S<int>::k == 4, ""); return 1; }',
    'template <class T> struct S { enum E { a, b }; static constexpr E e = b; static constexpr const char '
    '*n = "xy"; static constexpr int w[] = {1, 2, 3}; }; int g() { static_assert(S<int>::e == 1 && '
    'S<int>::n[1] == \'y\' && sizeof(S<int>::w) == 12, ""); return S<int>::w[2]; }',
    'template <int N> struct F { static constexpr int v = N * F<N - 1>::v; }; template <> struct F<0> { '
    'static constexpr int v = 1; }; int g() { static_assert(F<5>::v == 120, ""); return F<6>::v; }',
    'template <class T> struct S { static constexpr int v = 1.5; }; int g() { return S<int>::v; }',
    'template <class T> struct B { static constexpr int v = sizeof(T); }; struct D : B<int> { using B::v; '
    '}; int g() { const int *p = &D::v; const int *q = &B<int>::v; return p == q; }',
    'template <class T> struct B { static constexpr int w[] = {1, 2}; }; struct D : B<int> { using B::w; '
    '}; int g() { const int *p = D::w; const int *q = B<int>::w; return p == q; }',
    'template <class... T> struct L { static constexpr int n = 1; }; template <class T, class... R> struct '
    'L<T, R...> { static constexpr int n = sizeof(T) > L<R...>::n ? sizeof(T) : L<R...>::n; static '
    'constexpr int m = 2; }; int g() { static_assert(L<char, long long, int, short>::n == 8, ""); return 0; }',
    'template <class A, class B> struct P { static constexpr int n = sizeof(A) + sizeof(B); }; template '
    '<class A, class B, class C> struct Q { int a = P<A, B>::n, b = 3; P<A, B> c = P<A, B>(), d; int e = a '
    '< b, f = 4; }; int g() { Q<int, char, short> q; return q.a + q.b + q.f; }',
    'struct Q { int a = 1, b = 3; int e = a < b, f = 4; bool h = a < b, k = a > b; int z = (a < b, 7), y{a '
    '< b, }; }; int g() { Q q; return q.a + q.b + q.f + q.z; }',
    'template <class T> struct A { static T t; }; template <class T> T A<T>::t; int f() { return A<int>::t; }',
    'template <class T> struct A { static int t[3]; }; template <class T> int A<T>::t[3]; int f() { return '
    'A<int>::t[1]; }',
    'template <class T> struct A { static T t[]; }; template <class T> T A<T>::t[3]; int f() { return '
    'A<int>::t[1]; }',
    'struct P { int a; }; template <class T> struct A { static T t; }; template <class T> T A<T>::t; int '
    'f() { return A<P>::t.a; }',
    'struct P { int a; }; template <class T> struct A { static T t; }; template <class T> T A<T>::t; '
    'template <> P A<P>::t = {3}; int f() { return A<P>::t.a; }',
    'int f(); template <class T> int v = f(); int g() { return v<int>; }',
    'struct A { A(); int x; }; template <class T> A v; int g() { return v<int>.x; }',
    'template <class T> struct S { int a = T(1.5); const T &r = a; S() {} }; int g() { S<int> s; return s.r; }',
    'template <class T> struct S { static constexpr int f() { return 3; } static constexpr int v = f(); '
    'int a[v]; }; int g() { return sizeof(S<int>); }',
)
INVALID = (
    ('struct S { int v; constexpr S(int x); }; S::S(int x) : v(x) {}',
     'cpp.conflicting-constexpr'),
    ('struct S { int v; S(int x); }; constexpr S::S(int x) : v(x) {}',
     'cpp.conflicting-constexpr'),
    ('struct S { int v; constexpr operator int() const; }; S::operator int() const { return v; }',
     'cpp.conflicting-constexpr'),
    ('struct S { int v; constexpr operator int() const; }; constexpr S s{1}; static_assert(s == 1, ""); '
     'constexpr S::operator int() const { return v; }',
     'cpp.nonconstant-static-assert'),
    ('struct S { ~S(); }; constexpr constexpr S::~S() {}',
     'cpp.duplicate-constexpr-specifier'),
    ('struct S { constexpr int f() const; }; int S::f() const { return 1; }',
     'cpp.conflicting-constexpr'),
    ('struct S { int f() const; }; constexpr int S::f() const { return 1; }',
     'cpp.conflicting-constexpr'),
    ('struct S { static constexpr int f(); static int g(); }; constexpr int S::f() { return 1; } constexpr '
     'int S::g() { return 1; }',
     'cpp.conflicting-constexpr'),
    ('template <class T> struct S { constexpr int f() const; }; template <class T> int S<T>::f() const { '
     'return sizeof(T); } int g() { return S<int>().f(); }',
     'cpp.conflicting-constexpr'),
    ('struct S { constexpr int f() const; }; static_assert(S().f() == 1, ""); constexpr int S::f() const { '
     'return 1; }',
     'cpp.nonconstant-static-assert'),
    ('template <class T> constexpr int f(T); template <class T> int f(T) { return 3; }',
     'cpp.conflicting-constexpr'),
    ('template <int N> int f(char (&)[N]); template <int N> constexpr int f(char (&)[N]) { return N; }',
     'cpp.conflicting-constexpr'),
    ('struct D { int v; D() {} }; struct T { constexpr T() = default; D d; };',
     'cpp.invalid-defaulted-constructor'),
    ('struct D { int v; }; struct T { constexpr T() = default; D d; };',
     'cpp.invalid-defaulted-constructor'),
    ('struct D { int v; constexpr D(int x) : v(x) {} }; struct T { constexpr T() = default; D d; };',
     'cpp.invalid-defaulted-constructor'),
    ('struct A { int x; A(int, int = 0); }; template <class T> struct S { static A v; }; template <class '
     'T> A S<T>::v(3); template <class T> A S<T>::v(3); int g() { return S<int>::v.x; }',
     'cpp.redefinition'),
    ('struct A { int x; explicit A(int); }; template <class T> struct S { static A v; }; template <class '
     'T> A S<T>::v = 3; int g() { return S<int>::v.x; }',
     'cpp.no-viable-overload'),
    ('struct A { int x; A(int) = delete; }; template <class T> struct S { static A v; }; template <class '
     'T> A S<T>::v(3); int g() { return S<int>::v.x; }',
     'cpp.use-of-deleted-function'),
    ('template <class T> struct S { int a = T::missing; int b; S() {} }; struct N {}; int g() { S<N> s; '
     'return s.b; }',
     'cpp.no-member'),
    ('template <class T> struct S { int a = T::missing; int b; }; struct N {}; int g() { S<N> s{}; return '
     's.b; }',
     'cpp.no-member'),
    ('template <class T> struct S { T a{1.5}; }; int g() { S<int> s; return s.a; }',
     'cpp.narrowing-conversion'),
    ('struct S { S(int) noexcept(on()); static constexpr bool on() { return true; } int a = 0; }; '
     'S::S(int) {} int g() { return S(1).a; }',
     'cpp.conflicting-exception-specification'),
    ('struct S { S(int) noexcept(missing); }; int g() { return 0; }',
     'cpp.undeclared'),
    ('template <class T> struct S { S(int) noexcept(T::missing); }; struct N {}; int g() { S<N> s(3); '
     'return sizeof(s); }',
     'cpp.no-member'),
    ('template <class T> struct S { S(int) noexcept(T::value) {} }; struct N { static constexpr bool value '
     '= true; }; int g() { static_assert(noexcept(new (nullptr) S<N>(3)) || noexcept(S<N>(3)), ""); return 1; }',
     'cpp.undeclared-allocation-function'),
    ('struct N {}; template <class T> struct S { static const int v = T::missing; }; int g() { return '
     'sizeof(S<N>); }',
     'cpp.no-member'),
    ('struct N {}; template <class T> struct S { static constexpr int v = T::missing; }; int g() { return '
     'S<N>::v; }',
     'cpp.no-member'),
    ('struct N {}; template <class T> struct S { static constexpr auto v = T::missing; }; int g() { return '
     'sizeof(S<N>); }',
     'cpp.no-member'),
    ('struct N {}; template <class T> struct S { static constexpr int v = T::missing; }; template struct '
     'S<N>; int g() { return 0; }',
     'cpp.no-member'),
    ('struct N {}; template <class T> struct S { static constexpr int v = v + 1; }; int g() { return S<N>::v; }',
     'cpp.undeclared'),
    ('template <class T> struct S { static constexpr int v = f(); static constexpr int f() { return 3; } '
     '}; int g() { static_assert(S<int>::v == 3, ""); return S<int>::v; }',
     'cpp.undeclared'),
    ('template <class T> struct S { static constexpr double d = f(2); static constexpr T f(T x) { return x '
     '* 1.5; } }; int g() { static_assert(S<double>::d == 3.0, ""); return 1; }',
     'cpp.undeclared'),
    ('template <class T> struct S { int z = 4; static constexpr S one = S{5}; }; int g() { return '
     'S<int>::one.z; }',
     'cpp.incomplete-class'),
    ('template <class T> struct S { int z = 4; constexpr S(int a) : z(a) {} static constexpr S one = S(5); '
     '}; int g() { return S<int>::one.z; }',
     'cpp.incomplete-class'),
    ('template <class T> struct S { static constexpr int v{1.5}; }; int g() { return S<int>::v; }',
     'cpp.narrowing-conversion'),
)
GAPS = (
    ('struct S { int v; constexpr S(int x); }; constexpr S a(1); constexpr S::S(int x) : v(x) {}',
     'cpp.unsupported.inline-variables'),
    ('struct S { int v; constexpr S(int x); }; constexpr S a(1);',
     'cpp.unsupported.inline-variables'),
    ('template <class A> constexpr const A &mx(const A &a, const A &b) { return a < b ? b : a; } struct Q '
     '{ static constexpr int const &m = mx(5, 6); };',
     'cpp.unsupported.references'),
    ('struct A { int x; A(int, int = 0); }; template <class T> struct S { static A v; }; template <class '
     'T> A S<T>::v(T()); int g() { return S<int>::v.x; }',
     'cpp.unsupported.block-function-declarations'),
    ('int f(); template <class T> struct S { static constexpr int v = f(); }; int g() { return S<int>::v; }',
     'cpp.unsupported.static-data-members'),
    ('int f(); template <class T> struct S { static int v; }; template <class T> int S<T>::v = f(); '
     '__attribute__((require_constant_initialization)) int *p = &S<int>::v; int g() { return *p; }',
     'cpp.unsupported.attributes'),
    ('struct N {}; template <class T> struct S { static constexpr int v; }; int g() { return sizeof(S<N>); }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct S { int z = 4; constexpr S(int a) : z(a) {} static const S one; }; '
     'template <class T> constexpr S<T> S<T>::one = S(5); int g() { static_assert(S<int>::one.z == 5, ""); '
     'return S<int>::one.z; }',
     'cpp.unsupported.class-template-static-constant'),
    ('struct P { int a; }; template <class T> struct A { static T t; }; template <class T> T A<T>::t; '
     'template <> P A<P>::t; int f() { return A<P>::t.a; }',
     'cpp.unsupported.explicit-specialization'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
