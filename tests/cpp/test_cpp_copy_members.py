"""Defaulted, inherited and named copy functions.

N4659 [class.copy], [namespace.udecl]/15, [class.inhctor.init].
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
    ('protected-defaulted-copies', 6442876, r'''
struct A {
  virtual int f() { return k; }
  virtual ~A() {}

 protected:
  A() = default;
  A(const A &) = default;
  A &operator=(const A &) = default;
  int k = 3;
};
struct B : A {
  int v = 4;
  int s() { return k * 10 + v; }
  void set(int a) { k = a; }
};
class C {
  C(const C &) = default;
  C &operator=(const C &) = default;
  int w = 6;

 public:
  C() {}
  explicit C(int x) : w(x) {}
  int v = 1;
  C copy() const { return *this; }
  void put(const C &o) { *this = o; }
  friend int peek(C c);
  static int by(C c) { return c.w; }
  static int make(int n) {
    C a(n);
    C b = a;
    b.v++;
    a = b;
    return by(a) + a.v;
  }
  friend struct Fr;
};
int peek(C c) { return c.w * 100 + c.v; }
struct Fr {
  C c;
  int g() {
    Fr o = *this;
    return o.c.v;
  }
};
struct D : private B {
  D() { set(8); }
  int g() {
    D o = *this;
    o.v = 9;
    *this = o;
    return s();
  }
};
struct E {
 protected:
  E(E &&) = default;
  E &operator=(E &&) = default;
  E() = default;

 public:
  int q = 2;
};
struct F : E {
  F() = default;
  F(F &&) = default;
  F &operator=(F &&) = default;
  int r = 5;
};
void give(F &to) {
  F f;
  f.q = 7;
  to = static_cast<F &&>(f);
  F more(static_cast<F &&>(f));
  to.r += more.q;
}
struct Tag {
 protected:
  Tag() = default;
  Tag(const Tag &) = default;
  ~Tag() = default;
};
struct T1 : Tag {
  int z;
  T1(int a) : z(a) {}
};
T1 twice(T1 t) {
  t.z *= 2;
  return t;
}
template <class T>
struct Pt {
 protected:
  Pt() = default;
  Pt(const Pt &) = default;
  Pt &operator=(const Pt &) = default;
  T t = T(3);
};
struct P2 : Pt<long> {
  long get() const { return t; }
  void up() { t++; }
};
int cpp_test_entry() {
  B b, c = b;
  c.set(5);
  b = c;
  D d;
  F g;
  give(g);
  T1 t = twice(T1(21));
  P2 p, q(p);
  q.up();
  p = q;
  C x(11), y = x.copy();
  y.v = 3;
  x.put(y);
  Fr fr;
  return b.s() + d.g() + g.q * 100 + g.r + t.z * 1000 + p.get() * 100000 + C::make(4) * 1000000 + C::by(x.copy()) +
         x.v + fr.g() * 7;
}
'''),
    ('assignment-through-using', 2102118884, r'''
template <class, class>
struct Same {
  static const bool value = false;
};
template <class T>
struct Same<T, T> {
  static const bool value = true;
};
struct Log {
  int seen;
};
static int trace;
struct A {
  int x;
  A &operator=(int v) {
    x = v;
    trace = trace * 10 + 1;
    return *this;
  }
  A &operator=(const char *s) {
    x = s[0];
    trace = trace * 10 + 2;
    return *this;
  }
};
struct B : A {
  using A::operator=;
  int y;
};
struct C0 {
  int x;
  C0 &operator=(const C0 &o) {
    x = o.x + 100;
    trace = trace * 10 + 3;
    return *this;
  }
  C0() : x(0) {}
};
struct C : C0 {
  using C0::operator=;
  int y;
  C() : y(5) {}
};
struct D0 {
  int a, b;
};
struct D : D0 {
  using D0::operator=;
  int c;
};
struct T0 {
  long x;
  template <class T>
  T0 &operator=(T v) {
    x = sizeof(T) + v;
    return *this;
  }
};
struct T : T0 {
  using T0::operator=;
  long y;
};
template <class E>
struct M0 {
  E x;
  M0() : x() {}
  M0 &operator=(E v) {
    x = v;
    return *this;
  }
  M0 &operator=(E *v) {
    x = *v + 1;
    return *this;
  }
};
template <class E>
struct M : M0<E> {
  using Base = M0<E>;
  using Base::Base;
  using Base::operator=;
  E y;
};
struct Deep : B {
  using B::operator=;
  int z;
};
struct Own : A {
  using A::operator=;
  Own &operator=(int v) {
    x = v * 2;
    trace = trace * 10 + 4;
    return *this;
  }
};
class Prot {
 protected:
  int p;
  Prot &operator=(int v) {
    p = v + 7;
    return *this;
  }

 public:
  int get() const { return p; }
};
struct Open : Prot {
  using Prot::operator=;
  int q;
};
struct Multi1 {
  int m;
  Multi1 &operator=(int v) {
    m = v;
    return *this;
  }
};
struct Multi2 {
  double n;
  Multi2 &operator=(double v) {
    n = v;
    return *this;
  }
};
struct Multi : Multi1, Multi2 {
  using Multi1::operator=;
  using Multi2::operator=;
};
B &pick(B &b) {
  trace = trace * 10 + 7;
  return b;
}
int value() {
  trace = trace * 10 + 8;
  return 6;
}
static_assert(__is_assignable(B &, int) && !__is_assignable(D &, int) && __is_assignable(D &, const D0 &), "");
static_assert(__is_trivially_copyable(D) && __is_trivially_copyable(B) && !__is_trivially_copyable(C), "");
static_assert(__is_trivially_assignable(D &, const D &) && !__is_trivially_assignable(B &, int), "");
static_assert(Same<decltype(static_cast<B *>(nullptr)->operator=(3)), A &>::value, "");
static_assert(noexcept(*static_cast<D *>(nullptr) = *static_cast<D0 *>(nullptr)), "");
static_assert(!noexcept(*static_cast<B *>(nullptr) = 4), "");
int cpp_test_entry() {
  long total = 0;
  B b;
  b.y = 1;
  b = 5;
  total += b.x;
  b = "0";
  total = total * 3 + b.x + b.y;
  B b2;
  b2.x = 0;
  b2.y = 9;
  b2 = b;
  total = total * 3 + b2.x + b2.y;
  A &same = (b2 = 4);
  total = total * 3 + (&same == &b2) + same.x;
  C0 c0;
  c0.x = 3;
  C c;
  c = c0;
  total = total * 3 + c.x + c.y;
  C c2;
  c2.y = 8;
  c2 = c;
  total = total * 3 + c2.x + c2.y;
  D0 d0 = {1, 2};
  D d;
  d.c = 3;
  d = d0;
  total = total * 3 + d.a * 100 + d.b * 10 + d.c;
  D d2;
  d2 = d;
  total = total * 3 + d2.a + d2.b + d2.c;
  d = D0();
  total = total * 3 + d.a * 100 + d.b * 10 + d.c;
  T t;
  t.y = 1;
  t = 'a';
  total = total * 3 + t.x;
  t = 7L;
  total = total * 3 + t.x;
  T t2;
  t2 = t;
  total = total * 3 + t2.x + t2.y;
  M<int> m;
  m.y = 2;
  m = 9;
  total = total * 3 + m.x + m.y;
  int k = 30;
  m = &k;
  total = total * 3 + m.x;
  M<int> m2;
  m2 = m;
  total = total * 3 + m2.x + m2.y;
  Deep e;
  e.y = 1;
  e.z = 2;
  e = 8;
  total = total * 3 + e.x + e.y + e.z;
  e = b;
  total = total * 3 + e.x + e.y + e.z;
  A a;
  a.x = 77;
  e = a;
  total = total * 3 + e.x + e.y + e.z;
  Own o;
  o = 5;
  total = total * 3 + o.x;
  o = "a";
  total = total * 3 + o.x;
  Open open;
  open.q = 1;
  open = 5;
  total = total * 3 + open.get();
  Multi mu;
  mu = 4;
  mu = 2.5;
  total = total * 3 + mu.m + (int)(mu.n * 2);
  pick(b) = value();
  total = total * 3 + b.x;
  return (int)((total * 31 + trace) % 2147483647);
}
'''),
    ('inherited-constructors', 273508, r'''
struct K {
  const int n;
  int &r;
  virtual int f() { return n + r; }
  K(int a, int &b) : n(a), r(b) {}
};
struct L : K {
  using K::K;
  int f() override { return n * 100 + r; }
};
struct M : K {
  using K::K;
  int z = 3;
};
struct P {
  int v;
  P(int x) : v(x) {}
};
struct Q : P {
  using P::P;
  const int w = 2;
};
int cpp_test_entry() {
  int y = 4;
  L l(2, y);
  L *p = new L(3, y);
  M m(1, y);
  Q q(7);
  int r = l.f() + p->f() + m.z * 1000 + q.v * 10000 + q.w * 100000;
  delete p;
  return r;
}
'''),
    ('rvalue-reference-members', 245475, r'''
template <class T>
struct RR {
  typedef T type;
};
template <class T>
struct RR<T &> {
  typedef T type;
};
template <class T>
struct RR<T &&> {
  typedef T type;
};
template <class T>
typename RR<T>::type &&mv(T &&t) {
  return static_cast<typename RR<T>::type &&>(t);
}
struct Big {
  long a[4];
  Big(long x) {
    a[0] = x;
    a[1] = a[2] = a[3] = 1;
  }
  Big(const Big &o) { a[0] = o.a[0] + 1000; }
  Big(Big &&o) {
    a[0] = o.a[0] + 1;
    o.a[0] = -5;
  }
};
struct D : Big {
  D() : Big(50) {}
};
struct H {
  int &&r;
  Big &&b;
  int k;
  H(int &&x, Big &&y) : r(mv(x)), b(static_cast<Big &&>(y)), k(3) {}
  int sum() const { return r + (int)b.a[0] + k; }
  void add() {
    r += 4;
    b.a[0] += 5;
  }
};
struct Agg {
  int &&r;
  const long &&c;
};
template <class T>
struct Box {
  T v;
  Box(T &&x) : v(static_cast<T &&>(x)) {}
  Box(Box &&) = default;
  T &&take() { return static_cast<T &&>(v); }
};
struct Outer {
  Agg a;
  int z;
};
int byval(H h) {
  h.add();
  return h.sum();
}
int agg(Agg a) {
  a.r++;
  return a.r + (int)a.c;
}
H make(int &x, Big &b) { return H(mv(x), mv(b)); }
int cpp_test_entry() {
  int i = 1;
  Big b(10);
  H h(mv(i), mv(b));
  h.add();
  int t = h.sum();
  H m(mv(h));
  m.add();
  t = t * 100 + m.sum();
  t = t * 10 + byval(mv(m));
  t = t * 10 + make(i, b).sum();
  D d;
  H e(mv(i), mv(d));
  Big moved(mv(e.b));
  Big copied(e.b);
  t += (int)moved.a[0] * 7 + (int)copied.a[0] * 11 + (int)d.a[0];
  long c = 6;
  Agg a = {mv(i), static_cast<const long &&>(c)};
  a.r = 8;
  t += agg(mv(a)) * 13 + i;
  Outer o = {{mv(i), static_cast<const long &&>(c)}, 4};
  o.a.r += 2;
  t += o.a.r * o.z + sizeof(H) + sizeof(Outer);
  int u = 5;
  Box<int &&> x(mv(u));
  Box<int &&> y(mv(x));
  {
    int &&w = y.take();
    w += 3;
  }
  Box<int &> z(u);
  z.v++;
  t += u * 17 + (&y.v == &u);
  const H *p = &e;
  p->r = 77;
  t += i;
  return t;
}
'''),
    ('empty-captures', 23419921, r'''
int log_ = 0;
struct E {};
E make(int k) {
  log_ = log_ * 10 + k;
  return E{};
}
struct Tag {
  int operator()(int a) const { return a * 2; }
};
struct Big {
  E e;
  int k;
};
template <class T>
struct rr {
  typedef T t;
};
template <class T>
struct rr<T &> {
  typedef T t;
};
template <class T>
constexpr typename rr<T>::t &&mv(T &&v) noexcept {
  return static_cast<typename rr<T>::t &&>(v);
}
template <class T>
struct P {
  T t;
  P(T &&a) : t(mv(a)) {}
  int run() {
    t();
    return sizeof(T);
  }
};
template <class F>
auto once(F &&f) {
  auto f2 = [x = f()]() mutable { return mv(x); };
  return P<decltype(f2)>(mv(f2));
}
int cpp_test_entry() {
  E e;
  Tag t;
  int k = 5;
  auto a = [x = make(1)] { return sizeof(x); };
  auto b = [e, t, k] {
    E f = e;
    (void)f;
    return t(k);
  };
  auto c = [t] { return t(4); };
  auto d = [x = Big{make(2), 7}, y = Tag{}] { return y(x.k); };
  auto g = [&e, t]() mutable {
    e = make(3);
    return t(1);
  };
  int r = a() + b() * 3 + c() * 5 + d() * 7 + g() * 11 + sizeof(a) + sizeof(b) * 100 + sizeof(c) * 1000;
  return r * 10 + once([] { return make(4); }).run() + log_ % 1000 * 100000;
}
'''),
)
VALID = (
    'struct A { A() {} int v; private: A(const A &) = default; }; static_assert(!__is_constructible(A, '
    'const A &), ""); static_assert(__is_trivially_copyable(A), "");',
    'struct A { A() {} int v; protected: A(const A &) = default; A &operator=(const A &) = default; }; '
    'struct B : A { }; static_assert(__is_trivially_copyable(B), ""); static_assert(__is_constructible(B, '
    'const B &) && __is_trivially_constructible(B, const B &), ""); static_assert(!__is_assignable(A &, '
    'const A &) && __is_trivially_assignable(B &, const B &), "");',
    'struct A { A() {} int v; private: A(const A &) = default; }; struct B : A { }; '
    'static_assert(!__is_constructible(B, const B &), "");',
    'class A { ~A() = default; public: int v; }; static_assert(__is_trivially_copyable(A), "");',
    'struct A { A(const A &) = delete; A &operator=(const A &) = default; int v; }; '
    'static_assert(__is_trivially_copyable(A), "");',
    'struct A { A(A &&) = default; A() {} int v; }; int f(A a) { return a.v; } int g() { return f(A()); }',
    'struct A { A(A &&) = default; A() {} int v; }; A f() { A a; return a; } int g() { return f().v; }',
    'struct A { A(A &&) = default; A(const A &) = delete; A() {} int v; }; A f() { A a; return a; } int '
    'g() { return f().v; }',
    'struct Tag { protected: Tag() = default; Tag(const Tag &) = default; ~Tag() = default; }; struct T1 : '
    'Tag { int z; T1(int a) : z(a) {} }; T1 twice(T1 t) { t.z *= 2; return t; } int f() { return '
    'twice(T1(4)).z; }',
    'struct Tag { protected: Tag() = default; Tag(const Tag &) = default; }; struct T1 : Tag { int z; '
    'T1(int a) : z(a) {} }; T1 twice(T1 t) { t.z *= 2; return t; } int f() { return twice(T1(4)).z; }',
    'struct Tag { protected: Tag() = default; ~Tag() = default; }; struct T1 : Tag { int z; T1(int a) : '
    'z(a) {} }; T1 twice(T1 t) { t.z *= 2; return t; } int f() { return twice(T1(4)).z; }',
    'struct Tag { protected: Tag() = default; Tag(const Tag &) = default; }; struct T1 : Tag { T1(int a) '
    '{} }; T1 twice(T1 t) { return t; } void f() { twice(T1(4)); }',
    'struct Tag { private: Tag(const Tag &) = default; public: Tag() {} }; Tag twice(Tag *t) { return '
    'Tag(); } void f() { Tag t; twice(&t); }',
    'struct A { A() {} int v = 1; protected: A &operator=(const A &o) { v = o.v; return *this; } }; struct '
    'B : A { }; void f() { B a, b; b = a; }',
    'struct A { A() {} int v = 1; protected: A &operator=(const A &o) = default; }; struct B : A { }; void '
    'f() { B a, b; b = a; }',
    'struct A { A() {} int v; protected: A(const A &) = default; A &operator=(const A &) = default; }; '
    'struct B : A { }; static_assert(__is_assignable(B &, const B &), "");',
    'struct A { A() {} int v; protected: A(const A &) = default; A &operator=(const A &) = default; }; '
    'struct B : A { }; static_assert(__is_trivially_assignable(B &, const B &), "");',
    'struct A { A() {} int v; protected: A(const A &) = default; A &operator=(const A &) = default; }; '
    'struct B : A { }; static_assert(!__is_assignable(A &, const A &), "");',
    'struct A { A() {} int v = 1; protected: A &operator=(const A &o) { v = o.v; return *this; } }; struct '
    'B : A { B &operator=(const B &o) { A::operator=(o); return *this; } }; void f() { B a, b; b = a; }',
    'struct A { A() {} int v; protected: A(const A &) = default; }; struct B : A { }; '
    'static_assert(__is_trivially_constructible(B, const B &), "");',
    'struct A { A() {} int v; protected: A(const A &) = default; }; struct B : A { }; '
    'static_assert(__is_constructible(B, const B &), "");',
    'struct A { A(A &&) = default; A() {} int v; }; A f(A b) { A a; if (b.v) return b; return a; } int g(A '
    'b) { A c = f(static_cast<A &&>(b)); return c.v; } void h() { A a; g(f(A())); g(static_cast<A &&>(a)); }',
    'struct S { int &&r; }; void f(S &a) { S b = static_cast<S &&>(a); }',
    'struct S { int &&r; }; void f(S &a) { int &x = a.r; int &y = static_cast<S &&>(a).r; }',
    'struct S { int &&r; }; struct T : S { }; void f(T &a) { T b(static_cast<T &&>(a)); }',
    'struct S { int &&r; }; static_assert(!__is_constructible(S, const S &), ""); '
    'static_assert(__is_constructible(S, S), ""); static_assert(!__is_assignable(S &, S), "");',
    'struct S { int &&r; }; static_assert(__is_trivially_copyable(S), ""); '
    'static_assert(__is_trivially_constructible(S, S), "");',
    'struct S { int &&r; }; static_assert(!__is_standard_layout(S), "");',
    'struct S { int &&r; static int f(); }; void f(S s) { decltype(s.r) x = 5; decltype((s.r)) y = s.r; '
    'int *p = &s.r; }',
    'struct S { int (&&r)[3]; S(int (&&x)[3]) : r(static_cast<int (&&)[3]>(x)) {} int g() { return r[1]; } };',
    'struct B {}; struct D : B {}; struct S { B &&r; S(D &&d) : r(static_cast<D &&>(d)) {} };',
    '#include <utility>\n'
    'struct E {}; template <class F> auto g(F &&f) { auto f2 = [x = f()]() mutable { return std::move(x); '
    '}; return f2(); } int h() { g([] { return E{}; }); return 1; }',
    '#include <utility>\n'
    'struct E { int k; }; template <class F> auto g(F &&f) { auto f2 = [x = f()]() mutable { return '
    'std::move(x); }; return f2(); } int h() { return g([] { return E{3}; }).k; }',
    '#include <utility>\n'
    'struct E { int k; E(int a) : k(a) {} E(E &&) = default; E(const E &) = delete; }; template <class F> '
    'auto g(F &&f) { auto f2 = [x = f()]() mutable { return std::move(x); }; return f2(); } int h() { '
    'return g([] { return E(3); }).k; }',
    '#include <utility>\n'
    'struct E { int k; E(int a) : k(a) {} E(E &&o) : k(o.k) {} ~E() {} }; template <class F> auto g(F &&f) '
    '{ auto f2 = [x = f()]() mutable { return std::move(x); }; return f2(); } int h() { return g([] { '
    'return E(3); }).k; }',
    '#include <utility>\n'
    'struct E { int k; E(int a) : k(a) {} E(E &&o) : k(o.k) {} ~E() {} }; template <class T> struct P { T '
    't; P(T &&a) : t(std::move(a)) {} }; template <class F> auto g(F &&f) { auto f2 = [x = f()]() mutable '
    '{ return std::move(x); }; return P<decltype(f2)>(std::move(f2)); } int h() { return g([] { return '
    'E(3); }).t().k; }',
    '#include <utility>\n'
    'struct E {}; template <class T> struct P { T t; P(T &&a) : t(std::move(a)) {} }; template <class F> '
    'auto g(F &&f) { auto f2 = [x = f()]() mutable { return std::move(x); }; return '
    'P<decltype(f2)>(std::move(f2)); } int h() { g([] { return E{}; }).t(); return 1; }',
    'struct E {}; E f(); int h() { auto f2 = [x = f()]() mutable { E e = x; return 3; }; return f2(); }',
    'struct E {}; E f(); int h() { auto f2 = [x = E{}]() mutable { E e = x; return 3; }; return f2(); }',
    'struct E {}; E f(); int h(E e) { auto f2 = [e]() mutable { E g = e; return 3; }; return f2(); }',
    'struct E {}; E f(); int h(E e) { auto f2 = [x = e]() mutable { E g = x; return 3; }; return f2(); }',
    'struct E {}; E f(); struct C { C(const C &); C(); ~C(); }; int h(C c) { auto f2 = [x = f(), c]() '
    'mutable { E e = x; return 3; }; return f2(); }',
    'struct E {}; E f(); struct C { C(const C &); C(); ~C(); }; int h(C c, E e) { auto f2 = [e, c]() '
    'mutable { return 3; }; return f2(); }',
)
INVALID = (
    ('struct A { A() {} protected: A(const A &) = default; }; void f() { A a; A b = a; }',
     'cpp.member-access'),
    ('struct A { A() {} protected: A &operator=(const A &) = default; }; void f() { A a, b; b = a; }',
     'cpp.member-access'),
    ('struct A { A() {} private: A(const A &) = default; }; struct B : A { }; void f() { B a; B b = a; }',
     'cpp.use-of-deleted-function'),
    ('struct A { A() {} protected: A(const A &) = default; }; struct B { A a; }; void f() { B a; B b = a; }',
     'cpp.use-of-deleted-function'),
    ('struct A { A() {} int v; private: A(const A &) = default; }; void g(A a); void f() { A a; g(a); }',
     'cpp.member-access'),
    ('struct A { A() {} int v; private: A(A &&) = default; }; A f() { A a; return a; }',
     'cpp.member-access'),
    ('struct Tag { private: Tag(const Tag &) = default; public: Tag() {} }; void twice(Tag t); void f() { '
     'Tag t; twice(t); }',
     'cpp.member-access'),
    ('struct Tag { private: Tag(const Tag &) = default; public: Tag() {} }; struct T2 { Tag t; int k; }; '
     'void twice(T2 t); void f() { T2 t; twice(t); }',
     'cpp.use-of-deleted-function'),
    ('struct A { A() {} int v = 1; protected: A &operator=(const A &o) { v = o.v; return *this; } }; '
     'struct B : A { B &operator=(const B &o) { static_cast<A &>(*this) = o; return *this; } };',
     'cpp.member-access'),
    ('struct A { A(A &&) = default; A() {} int v; }; A f(A b) { A a; if (b.v) return b; return a; } int '
     'g(A b) { A c = f(static_cast<A &&>(b)); return c.v; } void h() { A a; g(f(A())); g(a); }',
     'cpp.use-of-deleted-function'),
    ('struct S { int &&r; S(int &&x) : r(x) {} };',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; S() : r(5) {} };',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; S(long &x) : r(x) {} };',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; S(long &&x) : r(static_cast<long &&>(x)) {} };',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; S() {} };',
     'cpp.reference-initializer-required'),
    ('struct S { int &&r; }; S s;',
     'cpp.deleted-default-constructor'),
    ('struct S { int &&r; }; void f(S &a) { S b = a; }',
     'cpp.use-of-deleted-function'),
    ('struct S { int &&r; }; void f(S &a, S &b) { a = b; }',
     'cpp.use-of-deleted-function'),
    ('struct S { int &&r; }; void f(S &a, S &b) { a = static_cast<S &&>(b); }',
     'cpp.use-of-deleted-function'),
    ('struct S { int &&r; }; void f(S &a) { int &&x = a.r; }',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; }; void f(S &a) { int &&x = static_cast<S &&>(a).r; }',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; }; struct T { S s; }; void f(T &a) { T b = a; }',
     'cpp.use-of-deleted-function'),
    ('struct S { int &&r; }; static_assert(!__is_constructible(S), ""); '
     'static_assert(__is_standard_layout(S), "");',
     'cpp.static-assertion-failed'),
    ('struct S { mutable int &&r; };',
     'cpp.invalid-mutable'),
    ('union S { int &&r; };',
     'cpp.invalid-union-member'),
    ('struct B {}; struct D : B {}; struct S { D &&r; S(B &&d) : r(static_cast<B &&>(d)) {} };',
     'cpp.invalid-reference-binding'),
    ('struct S { int &&r; }; void f(int x) { S s = {x}; }',
     'cpp.invalid-reference-binding'),
    ('struct S { const int &&r; S(int &&x) : r(static_cast<int &&>(x)) {} }; void f(S &s) { s.r = 4; }',
     'cpp.const-assignment'),
)
GAPS = (
    ('struct A { A(A &&) = default; int v; const int c; }; static_assert(__is_trivially_copyable(A), "");',
     'cpp.unsupported.class-initialization'),
    ('struct S { int &&r; const int &c; S(int &&x) : r(static_cast<int &&>(x)), c(r) {} }; '
     'static_assert(__is_same(decltype(S::r), int &&), "");',
     'cpp.unsupported.references'),
    ('struct S { int &&r = 5; }; ',
     'cpp.unsupported.default-member-initializer-path'),
    ('struct S { int &&r; S(S &&) = default; S(const S &) = default; }; void f(S &a) { S b(a); }',
     'cpp.unsupported.class-initialization'),
    ('struct S { int &&r; }; void f(long x) { S s = {static_cast<long &&>(x)}; }',
     'cpp.unsupported.references'),
    ('#include <utility>\n'
     '#include <memory>\n'
     'struct E {}; template <class T> struct P { [[no_unique_address]] T t; P(T &&a) : t(std::move(a)) {} '
     '}; template <class F> auto g(F &&f) { auto f2 = [x = f()]() mutable { return std::move(x); }; return '
     'P<decltype(f2)>(std::move(f2)); } int h(std::shared_ptr<int> p) { g([p] { ++*p; return E{}; }).t(); '
     'return 1; }',
     'cpp.unsupported.attributes'),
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
