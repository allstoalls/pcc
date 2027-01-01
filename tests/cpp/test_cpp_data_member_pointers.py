"""Pointers to data members.

N4659 [conv.mem], [expr.mptr.oper], [expr.unary.op]/3, [temp.arg.nontype]. The Itanium
ABI stores the offset, and -1 for null.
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
    ('loads-stores-and-conversions', 7866745, r'''
#include <cstdint>
struct B0 {
  long head;
};
struct Base {
  int first;
  const int fixed;
  mutable int hot;
  union {
    int as_int;
    float as_float;
  };
  int row[3];
  struct In {
    short s;
  } in;
  static int shared;
  Base() : first(1), fixed(2), hot(3), as_int(4), row{5, 6, 7}, in{8} {}
  int Base::*own() { return &Base::first; }
};
struct Derived : B0, Base {
  double extra = 2.5;
  int tail = 9;
};
int Base::shared = 77;
static int Base::*global = &Base::as_int;
static int Derived::*nothing;
static int Derived::*moved = &Base::first;
static const int Base::*wide = &Base::first;
int Base::*const none = nullptr;
static int read(const Base &b, const int Base::*m) { return b.*m; }
static int calls = 0;
static Base &where(Base &b) {
  calls = calls * 10 + 1;
  return b;
}
static int Base::*which() {
  calls = calls * 10 + 2;
  return &Base::hot;
}
static bool given(int Base::*m) { return m; }
template<class C, class D> D readonly(const D C::*m) {
  C object;
  return object.*m;
}
int cpp_test_entry() {
  if (readonly(&Base::first) != 1 || readonly(&Base::fixed) != 2) return 0;
  Derived d;
  Base b;
  const Base c;
  int Base::*p = &Base::first;
  Base *q = &d;
  int r = 0;
  b.*p = 40;
  q->*p += 100;
  r += b.first + d.first;
  p = &Base::hot;
  c.*p;
  b.*p = 5;
  r += b.hot * 1000;
  int Derived::*w = p;
  d.*w = 6;
  r += d.hot * 10000;
  int (Base::*rows)[3] = &Base::row;
  (b.*rows)[1] = 60;
  r += b.row[1];
  r += (d.*rows)[2];
  Base::In Base::*inner = &Base::in;
  short Base::In::*s = &Base::In::s;
  r += (b.*inner).*s;
  r += b.*inner.*s * 100000;
  r += read(c, global) + read(b, wide) + (nothing == nullptr) * 1000000 + (moved != nullptr) * 2000000 +
       (none == 0) * 4000000;
  r += d.*moved;
  r += (p == &Base::hot) * 3 + (p == global) * 5 + given(p) * 7 + given(nullptr) * 11 + !given(0) * 13;
  where(b).*which() = 50;
  r += calls * 100 + b.hot;
  const int Base::*f = &Base::fixed;
  r += c.*f;
  r += b.*b.own();
  w = nullptr;
  int Derived::*z = global;
  r += (w == nullptr) + (d.*z);
  double Derived::*x = &Derived::extra;
  r += int(d.*x * 2);
  r += int(reinterpret_cast<uintptr_t>(&(static_cast<Derived *>(nullptr)->*w)) != 0);
  p = {};
  r += p == nullptr;
  int Base::*y{};
  r += !y;
  int Base::*l{&Base::first};
  r += b.*l;
  r += int(sizeof(p) + alignof(int Base::*));
  return r;
}
'''),
    ('addresses-of-members', 106121025, r'''
struct In {
  int len;
  const char *in;
};
struct Io {
  int len;
  char *in;
  const char *out;
};
template <class V, class R = const char *, R V::*Read = &V::in>
R first(V *v) {
  return v->*Read;
}
struct P {
  int a;
  int b[3];
  double d;
  struct Q {
    short s;
  } q;
  static int z;
};
static int sum(P *p, int P::*m, int n) {
  int t = 0;
  for (int i = 0; i < n; i++) t += p[i].*m;
  return t;
}
static int P::*const only = &P::a;
template <class T, class M>
M get(const T &t, M T::*m) {
  return t.*m;
}
int cpp_test_entry() {
  In i = {1, "abc"};
  Io o = {2, nullptr, "xyz"};
  P p[2] = {{1, {2, 3, 4}, 1.5, {7}}, {5, {6, 7, 8}, 2.5, {9}}};
  int (P::*arr)[3] = &P::b;
  int P::*none = nullptr;
  short P::Q::*s = &P::Q::s;
  P *pp = p;
  pp->*only += 100;
  return *first(&i) + *first<Io, const char *, &Io::out>(&o) * 1000 + sum(p, &P::a, 2) * 1000000 + (p[0].*arr)[2] +
         (none == nullptr) * 10 + (p[1].q.*s) * 100 + int(get(p[1], &P::d) * 2) + (only ? 1 : 0) + int(sizeof(s));
}
'''),
    ('comparisons', 8191, r'''
struct B {
  long h;
  int a;
};
template <class T>
T make() {
  return T();
}
static bool isnull(int B::*p) { return p == nullptr; }
struct H {
  bool n;
  H(int B::*p) : n(p == nullptr) {}
};
int cpp_test_entry() {
  using P = int B::*;
  P y{};
  P p = &B::a;
  p = {};
  P z = P();
  P w = P{};
  P v = make<P>();
  static P s;
  static P t{};
  P *heap = new P();
  H one({});
  H two{P()};
  const P k = {};
  auto l = [y] { return y == nullptr; };
  return !y + !p * 2 + !z * 4 + !w * 8 + !v * 16 + !s * 32 + !t * 64 + isnull({}) * 128 + (*heap == nullptr) * 256 +
         one.n * 512 + two.n * 1024 + !k * 2048 + l() * 4096;
}
'''),
    ('null-and-conversions', 4095, r'''
struct B {
  long h;
  int a;
};
template <class T>
T make() {
  return T();
}
static bool isnull(int B::*p) { return p == nullptr; }
struct H {
  bool n;
  H(int B::*p) : n(p == nullptr) {}
};
int cpp_test_entry() {
  using P = int B::*;
  P y{};
  P p = &B::a;
  p = {};
  P z = P();
  P w = P{};
  P v = make<P>();
  static P s;
  static P t{};
  P *heap = new P();
  H one({});
  H two{P()};
  const P k = {};
  return !y + !p * 2 + !z * 4 + !w * 8 + !v * 16 + !s * 32 + !t * 64 + isnull({}) * 128 + (*heap == nullptr) * 256 +
         one.n * 512 + two.n * 1024 + !k * 2048;
}
'''),
    ('qualified-members', 127, r'''
struct B {
  long h;
  int a;
};
static int B::*g;
int (B::*mf)(int);
static int *plain;
int cpp_test_entry() {
  using P = int B::*;
  static P s;
  static P t{};
  static P u = nullptr;
  static P v = &B::a;
  return !s + !t * 2 + !u * 4 + !!v * 8 + !g * 16 + !mf * 32 + !plain * 64;
}
'''),
    ('template-parameters', 15935, r'''
struct B {
  long h;
  int a;
  int f(int x) { return x + a; }
};
static int B::* g = {};
static int B::* h{&B::a};
int (B::*mf)(int) = {&B::f};
int (B::*mn)(int) = {};
int B::* const k = {};
static int (B::*zero)(int);
static int B::* pick() { return &B::a; }
static int B::* late = pick();
int cpp_test_entry() {
  using P = int B::*;
  static P s;
  static P t = {};
  static P u = {&B::a};
  static P v = pick();
  B b{1, 5};
  return !s + !t * 2 + !!u * 4 + !!v * 8 + !g * 16 + (b.*h == 5) * 32 + (b.*mf)(3) * 64 + !mn * 1024 + !k * 2048 +
         (b.*late == 5) * 4096 + !zero * 8192;
}
'''),
    ('default-template-arguments', 81438279, r'''
struct S {
  int v;
  int w;
};
template <int S::*M>
int get(S &s) {
  return s.*M;
}
template <class T, T (*f)(T) = nullptr>
static int none(T) {
  return f == nullptr;
}
int g(int x) { return x + 1; }
int d(int x) { return x * 2; }
template <typename T, T (*f)(T) = g>
static int h(T x) {
  return f(x);
}
template <int (*f)(int), int (*k)(int) = f>
static int twice(int x) {
  return k(f(x));
}
struct V {
  int in;
  int out;
};
template <class T, int T::*From = &T::in, int T::*To = &T::out>
struct Copy {
  static void run(T &t) { t.*To = t.*From + 1; }
};
template <class T>
struct Kind {
  static const int value = 0;
};
template <class T, class C>
struct Kind<T C::*> {
  static const int value = 1;
  using type = T;
  using owner = C;
};
int cpp_test_entry() {
  S s = {4, 6};
  V v = {7, 0};
  Copy<V>::run(v);
  int r = get<&S::v>(s) + get<&S::w>(s) * 10 + h(1) * 100 + h<int, d>(4) * 1000 + twice<g>(1) * 10000 +
          twice<g, d>(1) * 100000 + none(3) * 1000000 + v.out * 10000000;
  Kind<int S::*>::owner o = {3, 0};
  return r + Kind<int S::*>::value * 7 + Kind<int *>::value + Kind<int (S::*)(int)>::value * 5 + o.v;
}
'''),
    ('members-of-unnamed-structs', 16865432, r'''
struct S {
  int x;
  struct {
    int y;
    short z;
  };
  union {
    int u;
    float f;
  };
};
struct D {
  long h;
};
struct E : D, S {};
template <class M>
struct Box {
  M held;
};
template <class T>
int size() {
  return int(sizeof(T));
}
static int cv(const S &s, int S::*p) { return s.*p; }
int cpp_test_entry() {
  S s;
  s.x = 1;
  s.y = 2;
  s.z = 3;
  s.u = 4;
  int S::*py = &S::y;
  short S::*pz = &S::z;
  int S::*pu = &S::u;
  E e;
  e.y = 5;
  e.u = 6;
  int E::*ey = &E::y;
  int E::*eu = &S::u;
  return s.*py + s.*pz * 10 + cv(s, pu) * 100 + e.*ey * 1000 + e.*eu * 10000 + size<int S::*>() * 100000 +
         size<int (S::*)(int)>() * 1000000;
}
'''),
    ('offsets-in-unnamed-structs', 130804, r'''
#include <cstddef>
struct S {
  int x;
  struct {
    int y;
    short z;
  };
  union {
    int u;
    struct {
      char a, b;
    };
  };
};
int cpp_test_entry() { return int(offsetof(S, y)) + int(offsetof(S, z)) * 100 + int(offsetof(S, b)) * 10000; }
'''),
    ('bit-fields-in-unnamed-structs', 1331274822, r'''
struct S {
  int x;
  struct {
    int a : 3;
    unsigned b : 5;
    unsigned long c : 40;
  };
  union {
    struct {
      unsigned short lo : 4, hi : 12;
    };
    unsigned short raw;
  };
};
static int kind(int) { return 1; }
static int kind(unsigned) { return 2; }
static int kind(unsigned long) { return 3; }
int cpp_test_entry() {
  S s = {};
  s.a = 5;
  s.b = 33;
  s.raw = 0xabcd;
  s.c = 1;
  s.c += (1ul << 39);
  s.b++;
  return s.a + s.b * 10 + s.hi * 100 + kind(+s.b) * 1000000 + kind(+s.c) * 10000000 + s.lo * 100000000 +
         (s.c > 5 ? 7 : 0) + int((s.a = 6));
}
'''),
    ('casts-and-temporaries', 718242, r'''
struct A {
  int a;
  int fa() const { return a; }
  int set(int v) { return a = v; }
  virtual ~A() {}
};
struct B {
  int b;
  int fb(int k) { return b * k; }
};
struct C : A, B {
  int c;
  C() : c(7) {
    a = 5;
    b = 6;
  }
  int fc() { return c; }
};
using F = int (C::*)(int);
static F table[2] = {&B::fb, nullptr};
static const F lone = &C::fb;
static int call(C &c, F f) { return f ? (c.*f)(3) : -1; }
static int pick(int (B::*)(int)) { return 1; }
static int pick(...) { return 2; }
struct H {
  int (C::*m)(int);
};
template <class T>
static int run(T &t, int (T::*f)(int)) {
  return (t.*f)(4);
}
int cpp_test_entry() {
  C c;
  int (B::*p)(int) = &B::fb;
  F q = p, z = static_cast<int (B::*)(int)>(nullptr), s = &A::set;
  H h{&B::fb};
  int (C::*g)() const = &A::fa;
  int r = call(c, q) + call(c, table[0]) * 2 + call(c, z) + call(c, lone);
  r = r * 10 + (q == lone) + (q != s) * 2 + (z == nullptr) * 4;
  r = r * 10 + (c.*h.m)(1) + (c.*g)() + pick(&B::fb);
  return r * 100 + run<C>(c, &C::fb) + (c.*s)(9) + c.a;
}
'''),
    ('type-traits', 5244381, r'''
struct B {
  int n;
  int get() const { return n; }
  int add(int v) { return n += v; }
};
struct C : B {
  long w;
  C(int v) : B{v}, w(v * 2) { ++made; }
  ~C() { ++gone; }
  static int made, gone;
};
int C::made = 0;
int C::gone = 0;
struct P {
  int a, b;
};
static P make(int v) { return {v, v + 1}; }
static C &&pass(C &c) { return static_cast<C &&>(c); }
template <class T, class M>
static int read(T &&t, M m) {
  return int(static_cast<T &&>(t).*m);
}
static int over(int &) { return 1; }
static int over(int &&) { return 2; }
static int over(const int &) { return 3; }
int cpp_test_entry() {
  int P::*b = &P::b;
  int (C::*g)() const = &C::get;
  int (C::*add)(int) = &C::add;
  long C::*w = &C::w;
  int B::*n = &B::n;
  const P k{7, 8};
  int r = make(3).*b + (C(5).*g)() * 10 + (C(6).*add)(3) * 100 + int(C(7).*w) * 1000;
  r += (C(4).*n) * 100000;
  C c(9);
  r += over(c.*n) * 10 + over(pass(c).*n) * 200 + over(k.*b) * 3000 + over(P{1, 2}.*b) * 50000 + read(c, w) +
       read(C(3), w);
  int &&ref = static_cast<C &&>(c).*n;
  ref = 50;
  return (r + c.n) * 10 + (C::made - C::gone);
}
'''),
    ('invoke-with-data-members', 2110856848, r'''
#include <functional>
#include <memory>
#include <type_traits>
#include <algorithm>
struct C {
  int n;
  const long k;
  int get() const { return n * 2; }
  int plus(int v) { return n += v; }
};
struct D : C {
  int m;
  D(int a, long b, int c) : C{a, b}, m(c) {}
};
struct F {
  int operator()(std::reference_wrapper<C> c) const { return c.get().n + 100; }
};
struct Fake {
  C c;
  C &get() { return c; }
};
using N = int C::*;
using K = const long C::*;
using G = int (C::*)() const;
static_assert(std::is_member_pointer_v<N> && std::is_member_pointer_v<G const> && !std::is_member_pointer_v<int *> &&
              !std::is_member_pointer_v<N &>);
static_assert(std::is_member_object_pointer_v<K> && !std::is_member_object_pointer_v<G> &&
              std::is_member_function_pointer_v<G> && !std::is_member_function_pointer<N>::value);
static_assert(std::is_scalar_v<N> && std::is_same_v<std::invoke_result_t<N, C &>, int &> &&
              std::is_same_v<std::invoke_result_t<N, C>, int &&> &&
              std::is_same_v<std::invoke_result_t<N, const C *>, const int &>);
static_assert(std::is_same_v<std::invoke_result_t<N, std::reference_wrapper<const D>>, const int &> &&
              std::is_same_v<std::invoke_result_t<G, std::reference_wrapper<C>>, int>);
static_assert(std::is_invocable_v<K, D &> && !std::is_invocable_v<N, C &, int> && !std::is_invocable_v<N, int> &&
              !std::is_invocable_v<N> && !std::is_invocable_v<N, Fake> && std::is_nothrow_invocable_v<N, C *> &&
              std::is_invocable_r_v<long, N, C>);
int cpp_test_entry() {
  C c{3, 9};
  D d(4, 8, 5);
  const C cc{6, 7};
  int r = std::invoke(&C::n, c);
  std::invoke(&C::n, c) += 10;
  r = r * 31 + c.n;
  std::invoke(&C::n, &c) = 5;
  r = r * 31 + c.n + int(std::invoke(&C::k, d));
  r = r * 31 + std::invoke(&C::n, std::ref(d));
  std::invoke(&C::n, std::ref(c)) = 7;
  r = r * 31 + c.n + std::invoke(&C::n, std::cref(cc)) * 2 + std::invoke(&C::get, std::cref(cc)) +
      std::invoke(&C::plus, std::ref(c), 4);
  auto p = std::make_unique<C>(C{11, 1});
  r = r * 31 + std::invoke(&C::n, p) + std::invoke(&C::get, p) + std::invoke(F(), std::ref(c));
  std::function<int(const C &)> f = &C::n;
  std::function<int(std::reference_wrapper<C>)> g = &C::get;
  r = r * 31 + f(cc) + g(std::ref(c));
  return (r * 31 + d.m) & 0x7fffffff;
}
'''),
    ('constants-with-functions-and-members', 16089, r'''
struct B {
  int b = 7;
  int base(int a) { return a + b; }
};
struct S : B {
  int v = 3, w = 5;
  int f(int a) { return a * v; }
  int g(int a) const noexcept { return a * w; }
  static constexpr int (S::*first)(int) = &S::f;
  static constexpr auto second = &S::g;
  static constexpr int (S::*none)(int) = nullptr;
  static int (S::*later)(int);
  static int (*plain)(int);
  static int (*table[2])(int);
};
int twice(int a) { return a * 2; }
int thrice(int a) { return a * 3; }
int (S::*S::later)(int) = &S::f;
int (*S::plain)(int) = twice;
int (*S::table[2])(int) = {twice, thrice};
constexpr int S::*data = &S::w;
constexpr int B::*inherited = &B::b;
constexpr int S::*converted = inherited;
constexpr int (S::*raised)(int) = &B::base;
template <class T>
constexpr int T::*lost = nullptr;
template <class T, int (T::*M)(int)>
struct Call {
  static constexpr bool named = M != nullptr;
  static int run(T &t, int a) { return (t.*M)(a); }
};
template <class T>
struct Holder {
  int cell = 11;
  int add(int a) { return a + cell; }
  static constexpr auto call = &Holder::add;
  static constexpr int (*free)(int) = thrice;
};
static_assert(S::first != nullptr && S::none == nullptr && S::first != S::none, "");
static_assert(data != nullptr && lost<S> == nullptr && data == &S::w, "");
static_assert(Call<S, S::first>::named && !Call<S, nullptr>::named, "");
int cpp_test_entry() {
  S s;
  Holder<int> h;
  constexpr auto local = &S::f;
  constexpr int S::*field = &S::v;
  static constexpr int (S::*kept)(int) const = &S::g;
  int (S::*const *address)(int) = &S::first;
  int r = (s.*S::first)(4) + (s.*S::second)(5);
  r = r * 3 + (s.*S::later)(6) + S::plain(7) + S::table[1](8);
  r = r * 3 + s.*data + s.*converted + (s.*raised)(9) + Call<S, S::first>::run(s, 10);
  r = r * 3 + (h.*Holder<int>::call)(11) + Holder<int>::free(12);
  r = r * 3 + (s.*local)(13) + s.*field + (s.*kept)(14) + (s.**address)(15);
  S::later = nullptr;
  r = r * 3 + (S::later == nullptr) + (S::none == S::later) + (lost<S> == nullptr);
  return r;
}
'''),
)
VALID = (
    'template <class T> struct Same { typedef T type; }; struct B { int n; bool odd() { return n & 1; } }; '
    'struct D : B {}; template <class T> int f(T *t, bool (Same<T>::type::*m)()) { return (t->*m)(); } int '
    'g() { D d; d.n = 3; return f(&d, &B::odd); }',
    'template <class T> struct Same { typedef T type; }; struct B { int n; }; struct D : B {}; template '
    '<class T> int f(T *t, int Same<T>::type::*m) { return t->*m; } int g() { D d; d.n = 3; return f(&d, '
    '&B::n); }',
    'struct B { struct In { int n; }; typedef In Alias; }; template <class T> int f(typename T::In *t, int '
    'T::In::*m, int T::Alias::*k) { return t->*m + t->*k; } int g() { B::In d; d.n = 3; return f<B>(&d, '
    '&B::In::n, &B::In::n); }',
    'template <class T> struct Same { typedef T type; }; template <class T> int f(T *t, int '
    'Same<T>::type::*m); template <class T> int f(...) { return 5; } int g() { return f<int>(nullptr, '
    'nullptr); }',
    'template <class T> struct Same { typedef T type; }; struct B { int n; }; int g(int Same<B>::type::*m, '
    'B b) { return b.*m; } int h() { return g(&B::n, B{4}); }',
    'template <class T> struct Same { typedef T type; }; struct B { int n; int odd(long) { return n & 1; } '
    '}; struct D : B {}; template <class T, class R, class A> int f(T *t, R (Same<T>::type::*m)(A)) { '
    'return sizeof(A) + (t->*m)(4); } int g() { D d; d.n = 3; return f((B *)&d, &B::odd); }',
    'struct S { int f(); int v; }; constexpr int (S::*m)() = &S::f; constexpr int S::*d = &S::v; '
    'static_assert(m != nullptr && d == &S::v, "");',
    'struct S { int f(); int v; }; constexpr auto m = &S::f; int g(S &s) { return (s.*m)(); }',
    'int twice(int); constexpr int (*p)(int) = twice; static_assert(p != nullptr, ""); static_assert(p == '
    'twice, "");',
    'int twice(int); static_assert(twice != nullptr, ""); static_assert(&twice != nullptr, "");',
    'int twice(int); int once(int); static_assert(twice != once, ""); constexpr bool b = &twice == &once; '
    'static_assert(!b, "");',
    'int twice(int); constexpr int (*p)(int) = twice; static_assert(p ? true : false, ""); '
    'static_assert(!!p, ""); ',
    'int x, y; constexpr int *p = &x; static_assert(p == &x && p != &y && p != nullptr && p, "");',
    'int x; template <int *p> struct S { static constexpr bool v = p != nullptr; }; static_assert(S<&x>::v '
    '&& !S<nullptr>::v, "");',
    'int f(int); template <int (*p)(int)> struct S { static constexpr bool v = p != nullptr; }; '
    'static_assert(S<&f>::v && !S<nullptr>::v, "");',
    'struct T { int f(); }; template <int (T::*p)()> struct S { static constexpr bool v = p != nullptr; }; '
    'static_assert(S<&T::f>::v && !S<nullptr>::v, "");',
    'struct T { int v; }; template <int T::*p> struct S { static constexpr bool v = p != nullptr; }; '
    'static_assert(S<&T::v>::v && !S<nullptr>::v, "");',
    'constexpr bool same(int (*a)(int), int (*b)(int)) { return a == b; } int f(int); int g(int); '
    'static_assert(same(f, f) && !same(f, g) && !same(f, nullptr), "");',
    'constexpr int twice(int a) { return a * 2; } constexpr int call(int (*a)(int), int b) { return a(b); '
    '} static_assert(call(twice, 4) == 8, "");',
    'constexpr int twice(int a) { return a * 2; } struct S { static constexpr int (*call)(int) = twice; }; '
    'static_assert(S::call(4) == 8, "");',
    'struct S { int v; constexpr int f() const { return v + 1; } }; constexpr int call(const S &s, int '
    '(S::*m)() const) { return (s.*m)(); } static_assert(call(S{3}, &S::f) == 4, "");',
    'struct S { int v, w; }; constexpr int get(const S &s, int S::*m) { return s.*m; } '
    'static_assert(get(S{3, 4}, &S::w) == 4, "");',
    'struct S { int f(); static constexpr int (S::*m)() = &S::f; }; template <int (S::*p)()> struct A { '
    'static constexpr int k = 1; }; static_assert(A<S::m>::k == 1, "");',
    'struct S { int f(); }; int g(S &s) { constexpr auto m = &S::f; return (s.*m)(); }',
    'struct S { int v; }; int g(S &s) { constexpr int S::*m = &S::v; static_assert(m != nullptr, ""); '
    'return s.*m; }',
    'struct S { int v; }; template <class T> constexpr int T::*m = nullptr; static_assert(m<S> == nullptr, "");',
    'int f(int); int x = 3; int (*p)(int) = f; int y = p(3); int z = f(4);',
    'int cells[3]; template <int *p> struct S { static constexpr bool v = p != nullptr; static constexpr '
    'int *q = p + 1; }; static_assert(S<cells>::v && S<cells>::q == cells + 1, "");',
    'template <class T> static constexpr int v = 1; template <class T> static constexpr int v<T *> = 2; '
    'static_assert(v<int *> == 2, "");',
    'template <class T> constexpr int v = 1; template <class T> static constexpr int v<T *> = 2; '
    'static_assert(v<int *> == 2, "");',
    'template <class T> static constexpr int v = 1; template <class T> constexpr int v<T *> = 2; const int '
    '*p = &v<int *>;',
    'struct S { int f(); static constexpr int (S::*m)() = &S::f; }; int g(S &s) { return (s.*S::m)(); }',
    'struct S { int f(); static constexpr auto m = &S::f; }; int g(S &s) { return (s.*S::m)(); }',
    'template <class T> struct S { T f(); static constexpr auto m = &S::f; static constexpr T (S::*n)() = '
    '&S::f; }; static_assert(S<int>::m == S<int>::n, "");',
    'struct S { struct T { int f(); static constexpr auto m = &T::f; }; static constexpr auto n = &T::f; '
    '}; static_assert(S::n == S::T::m, "");',
    'template <class T> constexpr const char *name = "other"; template <class T> constexpr const char '
    '*name<T *> = "pointer"; const char *const *address() { return &name<long>; }',
    'template <class T> constexpr const char *name = "other"; template <class T> constexpr const char '
    '*name<T *> = "pointer"; char f() { return name<char *>[1]; }',
    'template <class T> constexpr const char *name = "other"; template <class T> constexpr const char '
    '*name<T *> = "pointer"; const char *const *address() { return &name<long *>; }',
    'template <class T> constexpr const char *name = "other"; template <> constexpr const char *name<int> '
    '= "int"; const char *const *address() { return &name<int>; } unsigned long g() { return '
    'sizeof(name<int>); }',
    'template <class T> struct S { static constexpr const char *name = "other"; }; const char *const '
    '*address() { return &S<int>::name; } unsigned long g() { return sizeof(S<int>::name); }',
    'struct S { static constexpr const char *name = "other"; }; const char *const *address() { return '
    '&S::name; } unsigned long g() { return sizeof(S::name); }',
)
INVALID = (
    ('template <class T> struct Same { typedef T type; }; struct B { int n; bool odd() { return n & 1; } '
     '}; struct D : B {}; template <class T> int f(T *t, bool (Same<T>::type::*m)()) { return (t->*m)(); } '
     'int g() { D d; d.n = 3; return f(&d, 3); }',
     'cpp.no-viable-overload'),
    ('template <class T> struct Same { typedef T type; }; struct B { int n; }; template <class T> int f(T '
     '*t, int Same<T>::*m) { return 1; } int g() { B d; return f(&d, nullptr); }',
     'cpp.no-viable-overload'),
    ('template <class T> struct Same { typedef T type; }; struct B { int n; int odd(long) { return n & 1; '
     '} }; struct D : B {}; template <class T, class R, class A> int f(T *t, R (Same<T>::type::*m)(A)) { '
     'return sizeof(A) + (t->*m)(4); } int g() { D d; d.n = 3; return f(&d, &B::odd); }',
     'cpp.no-viable-overload'),
    ('template <class T> struct Same { typedef T type; }; struct B { int n; }; template <class T> int '
     'f(int Same<T>::type::*m) { return 1; } int g() { return f(&B::n); }',
     'cpp.no-viable-overload'),
    ('int f(int); static_assert(f(3) == 3, "");',
     'cpp.nonconstant-static-assert'),
    ('int f(int); constexpr int (*p)(int) = f; static_assert(p(3) == 3, "");',
     'cpp.nonconstant-static-assert'),
    ('struct S { int f(); }; int (S::*m)() = &S::f; static_assert(m == nullptr, "");',
     'cpp.nonconstant-static-assert'),
    ('int f(int); constexpr int (*p)(int) = f; static_assert(p == nullptr, "");',
     'cpp.static-assertion-failed'),
    ('struct S { static constexpr auto m = &S::f; int f(); };',
     'cpp.no-member'),
)
GAPS = (
    ('template <class T> struct Same { typedef T type; }; template <class T> struct W { int '
     'Same<T>::type::*m; int get(T *t) { return t->*m; } }; struct B { int n; }; int h() { B b = {4}; W<B> '
     'w = {&B::n}; return w.get(&b); }',
     'cpp.unsupported.member-pointers'),
    ('struct S { int v; static constexpr int S::*m = &S::v; }; int g(S &s) { return s.*S::m; }',
     'cpp.unsupported.member-pointers'),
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
