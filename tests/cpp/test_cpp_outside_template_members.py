"""Members of class templates that are defined outside their class.

N4659 [temp.mem.func], [temp.static], [temp.mem.class], [temp.explicit].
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
    ('members-of-member-classes', 435304080, r'''
template <class T, int N>
struct C {
  typedef int size;
  struct In {
    T v;
    In(T x);
    ~In();
    T get(int k) const;
    static int count;
    operator T() const;
    struct Deep {
      int d;
      int f() const;
    };
    Deep deep;
    typedef T type;
    void set(typename C<T, N>::size n);
  };
  class Late;
  In in;
  C(T x);
  int total();
  T sum(const In &o) { return in.get(1) + o.get(2); }
  static int probe();
};
template <class T, int N>
C<T, N>::C(T x) : in(x) {}
template <class T, int N>
C<T, N>::In::In(T x) : v(x) {
  deep.d = N;
  ++count;
}
template <class U, int M>
C<U, M>::In::~In() {
  --count;
}
template <class U, int M>
U C<U, M>::In::get(int k) const {
  type t = v;
  return t * M + k;
}
template <class T, int N>
int C<T, N>::In::count = N;
template <class T, int N>
C<T, N>::In::operator T() const {
  return v;
}
template <class T, int N>
int C<T, N>::In::Deep::f() const {
  return d * 100;
}
template <class T, int N>
void C<T, N>::In::set(typename C<T, N>::size n) {
  v = n;
}
template <class T, int N>
class C<T, N>::Late {
 public:
  int q;
  int g();
};
template <class T, int N>
int C<T, N>::Late::g() {
  return q + N;
}
template <class T, int N>
int C<T, N>::probe() {
  Late l;
  l.q = 40;
  return l.g();
}
template <class T, int N>
int C<T, N>::total() {
  return in.deep.f() + in.count;
}
template <>
struct C<char, 1> {
  struct In {
    int f();
  };
};
int C<char, 1>::In::f() { return 5; }
int cpp_test_entry() {
  C<int, 3> c(7);
  {
    C<int, 3>::In other(2);
    c.in.set(int(other) + 10);
  }
  C<char, 1>::In e;
  return c.sum(c.in) + c.total() * 1000 + C<int, 3>::probe() * 10000000 + e.f() * 1000000 + C<long, 5>::In::count;
}
'''),
    ('nested-member-classes', 1011132044, r'''
int N = 1000;
template <class T, int N>
struct C {
  struct U {
    int q;
  };
  T v;
  static int s;
  static const T init;
  int f();
  int g();
  int h(int T2);
  template <class X>
  int m(X x) {
    return x + N;
  }
  int d(int k = N + 1) { return k; }
  int e = N * 2;
};
template <class A, int B>
int C<A, B>::s = B * 3;
template <class A, int B>
const A C<A, B>::init = A(B) + 1;
template <class U, int M>
int C<U, M>::f() {
  U u;
  u.q = M;
  return u.q + N + s + m(1);
}
template <class T, int M>
int C<T, M>::g() {
  C<T, M + 1> other;
  return N + init + other.f() + d() + e + (M > 2 ? s : M);
}
template <class T, int K>
int C<T, K>::h(int N) {
  return N + K + s;
}
int cpp_test_entry() {
  C<int, 3> c;
  C<long, 2> d;
  return c.g() + d.h(5) * 10000 + d.f() * 1000000;
}
'''),
    ('member-templates-with-packs', 28939305, r'''
template <class H>
struct State {
  int v;
  template <class T, class... Ts>
  static H combine(H s, const T &a, const Ts &...r);
  static H combine(H s);
  template <class... Ts>
  int sum(int k, Ts... t) const;
  template <class T>
  int one(T t) const;
};
template <class H>
template <class T, class... Ts>
H State<H>::combine(H s, const T &a, const Ts &...r) {
  s.v = s.v * 31 + (int)a;
  return H::combine(s, r...);
}
template <class H>
H State<H>::combine(H s) {
  return s;
}
template <class H>
template <class... Ts>
int State<H>::sum(int k, Ts... t) const {
  int all[] = {v, (int)t...};
  int r = 0;
  for (int x : all) r = r * k + x;
  return r + (int)sizeof...(Ts);
}
template <class H>
template <class T>
int State<H>::one(T t) const {
  return (int)t + v;
}
struct Mine : State<Mine> {
  using State<Mine>::combine;
};
struct Other {
  template <class... T>
  int count(T... t);
  int base;
};
template <class... T>
int Other::count(T... t) {
  int s = base;
  int unused[] = {0, (s = s * 10 + (int)t, 0)...};
  (void)unused;
  return s;
}
int cpp_test_entry() {
  Mine m;
  m.v = 1;
  m = Mine::combine(m, 2, 3L, 'a');
  Mine n = State<Mine>::combine(m, 5);
  Other o;
  o.base = 3;
  return m.v * 7 + n.v * 3 + n.sum(3) + n.sum(5, 1, 2L) + m.one(4.5) + o.count(1, 2, 3) + o.count();
}
'''),
    ('members-of-variadic-templates', 6610027, r'''
#include <utility>
#include <string>
static int log_;
template <class Derived, class... Traits>
class Table {
 public:
  explicit Table(Traits... values);
  Table(Table &&other) noexcept;
  Derived &operator=(Table &&other) noexcept;
  ~Table();
  void clear();
  int sum(Traits... more) const;
  template <class U>
  int with(U u, Traits... rest) const;
  template <class... U>
  static int count(U... u);
  static const int size;
  static int made;
  struct Inner;
  class Later {
   public:
    int run(Traits... t) const;
    int base = 3;
  };
  int inner() const;
  int total;
};
template <class Derived, class... Traits>
Table<Derived, Traits...>::Table(Traits... values) : total((0 + ... + values)) {
  ++made;
}
template <class Derived, class... Traits>
Table<Derived, Traits...>::Table(Table &&other) noexcept : total(std::move(other.total)) {
  other.total = 0;
  ++made;
}
template <class Derived, class... Traits>
Derived &Table<Derived, Traits...>::operator=(Table &&other) noexcept {
  total = other.total;
  other.total = -1;
  return static_cast<Derived &>(*this);
}
template <class Derived, class... Traits>
Table<Derived, Traits...>::~Table() {
  log_ = log_ * 3 + total;
}
template <class Derived, class... Traits>
void Table<Derived, Traits...>::clear() {
  total = 0;
}
template <class Derived, class... Other>
int Table<Derived, Other...>::sum(Other... more) const {
  return ((total + ... + more) + ... + sizeof(Other));
}
template <class Derived, class... Traits>
template <class U>
int Table<Derived, Traits...>::with(U u, Traits... rest) const {
  return u * sum(rest...);
}
template <class Derived, class... Traits>
template <class... U>
int Table<Derived, Traits...>::count(U... u) {
  return sizeof...(Traits) * 10 + sizeof...(U) + (0 + ... + u);
}
template <class Derived, class... Traits>
const int Table<Derived, Traits...>::size = sizeof...(Traits);
template <class Derived, class... Traits>
int Table<Derived, Traits...>::made = 100 * sizeof...(Traits);
template <class Derived, class... Traits>
struct Table<Derived, Traits...>::Inner {
  int widths[sizeof...(Traits)] = {int(sizeof(Traits))...};
  int first() const { return widths[0]; }
};
template <class Derived, class... Traits>
int Table<Derived, Traits...>::Later::run(Traits... t) const {
  return (base * ... * t);
}
template <class Derived, class... Traits>
int Table<Derived, Traits...>::inner() const {
  return Inner().first() + sizeof(Inner);
}

struct Mine : Table<Mine, short, int, long> {
  using Table::Table;
  using Table::operator=;
};
template <auto... N>
struct Values {
  static int sum();
};
template <auto... N>
int Values<N...>::sum() {
  return (0 + ... + N);
}

int cpp_test_entry() {
  int r = 0;
  {
    Mine a(1, 2, 3), b(4, 5, 6);
    r = a.sum(1, 1, 1) * 7 + a.with(3, 1, 2, 3);
    Mine &c = (a = std::move(b));
    r = r * 7 + (&c == &a) + a.total + b.total;
    r = r * 7 + Mine::count(1, 'a') + Mine::size + Mine::made;
    r = r * 7 + a.inner() + Mine::Later().run(2, 3, 4);
    b.clear();
    r = r * 7 + b.total;
  }
  return r * 11 + log_ + Values<1, 'a', 3L>::sum();
}
'''),
    ('explicit-instantiation-of-members', 349696, r'''
namespace n {
template <class T>
struct A {
  T v;
  static int k;
  A(T x) : v(x) {}
  ~A() { k += 1; }
  int f() { return v + 1; }
  int f() const;
  int f(int);
  static T g(T x) { return x * 2; }
  template <class U>
  U h(U u) const {
    return u + v;
  }
  template <class U>
  A(U *p) : v(*p + 1) {}
  operator int() const { return v; }
  bool operator==(const A &) const;
  A &operator=(const A &o) {
    v = o.v + 1;
    return *this;
  }
  struct In {
    int q() { return 5; }
  };
};
template <class T>
int A<T>::k = 3;
template <class T>
int A<T>::f() const {
  return v + 100;
}
template <class T>
int A<T>::f(int x) {
  return v + x;
}
template <class T>
bool A<T>::operator==(const A &o) const {
  return v == o.v;
}
} // namespace n
template int n::A<int>::f();
template int n::A<int>::f() const;
template int n::A<int>::f(int);
template int n::A<int>::g(int);
template int n::A<int>::k;
template n::A<int>::A(int);
template n::A<int>::~A();
template long n::A<int>::h<long>(long) const;
template char n::A<int>::h(char) const;
template n::A<int>::A(short *);
template bool n::A<int>::operator==(const n::A<int> &) const;
template n::A<int> &n::A<int>::operator=(const n::A<int> &);
template int n::A<int>::In::q();
extern template int n::A<char>::f();
extern template n::A<char>::A(char);
namespace m {
template <class T>
struct B {
  void f();
};
template <class T>
void B<T>::f() {}
template void B<int>::f();
} // namespace m
int cpp_test_entry() {
  int r;
  {
    n::A<int> a(4);
    const n::A<int> b(5);
    r = a.f() + b.f() * 3 + a.f(7) + n::A<int>::g(6) + a.h(2L) + (a == b);
    a = b;
    r = r * 10 + a.v;
    short s = 8;
    n::A<int> c(&s);
    r = r * 10 + c.v;
  }
  return r * 10 + n::A<int>::k;
}
'''),
)
VALID = (
    'template <class T> struct C { typedef T a; typename C<T>::a f(typename C::a x) { return x; } typename '
    'C<T>::a v; typedef typename C<T>::a b; b w; }; C<int> c; int g() { return c.f(1) + c.v + c.w; }',
    'template <class T> struct C { typedef T a; struct I { typename C<T>::a v; struct J { typename C<T>::a '
    'w; typename C<T>::I *p; } j; } i; }; C<int> c; int g() { return c.i.v + c.i.j.w; }',
    'template <class T> struct A { typedef T t; }; template <class T> struct C : A<T> { typename C<T>::t '
    'v; typename C::t w; }; C<int> c; int g() { return c.v + c.w; }',
    'struct S{constexpr S(int);int n;};',
    'template <class T> struct A { A(T) {} }; template A<int>::A(int);',
    'template <class T> struct A { ~A() {} }; template A<int>::~A();',
    'template <class T> struct A { void f() {} static int g() { return 1; } static int v; }; template '
    '<class T> int A<T>::v = 3; template void A<int>::f(); template int A<int>::g(); template int A<int>::v;',
    'template <class T> struct A { template <class U> A(U) {} }; template A<int>::A(char);',
    'template <class T> struct A { template <class U> int f(U) { return 1; } }; template int A<int>::f(char);',
    'template <class T> struct A { void f(); }; extern template void A<int>::f();',
    'template <class T> struct A { int f(T x) { return x; } }; template <> int A<int>::f(int) { return 7; '
    '} template int A<int>::f(int); int g() { return A<int>().f(1); }',
    'template <class T> struct A { private: int f(T x) { return x; } }; template int A<int>::f(int);',
    'namespace n { template <class T> struct A { int f(T x) { return x; } }; } using n::A; template int '
    'A<int>::f(int);',
    'namespace n { template <class T> struct A { int f(T x) { return x; } }; } template int n::A<int>::f(int);',
    'template <class T> struct A { A() = default; }; template A<int>::A();',
    'template <class... T> struct C { int f(); }; template <class... T> int C<T...>::f() { return '
    'sizeof...(T); } int g() { return C<int, char>().f() + C<>().f(); }',
    'template <class D, class... T> struct C { C(C &&o) noexcept; C() {} C &operator=(C &&) noexcept; '
    '~C(); int f(T... t) const; int v; }; template <class D, class... T> C<D, T...>::C(C &&o) noexcept : '
    'v(o.v) {} template <class D, class... T> C<D, T...> &C<D, T...>::operator=(C &&o) noexcept { v = o.v; '
    'return *this; } template <class D, class... T> C<D, T...>::~C() = default; template <class D, '
    'class... T> int C<D, T...>::f(T... t) const { return (v + ... + t); } int g() { C<int, char, long> a; '
    'C<int, char, long> b(static_cast<C<int, char, long> &&>(a)); a = static_cast<C<int, char, long> '
    "&&>(b); return a.f('a', 2); }",
    'template <class... T> struct C { int f(); }; template <class... U> int C<U...>::f() { return '
    'sizeof...(U) + (0 + ... + sizeof(U)); } int g() { return C<int, char>().f(); }',
    'template <class... T> struct C { template <class U> int f(U u, T... t); }; template <class... T> '
    'template <class U> int C<T...>::f(U u, T... t) { return (u + ... + t); } int g() { return C<int, '
    "char>().f(3L, 1, 'a'); }",
    'template <class... T> struct C { template <class... U> int f(U... u); }; template <class... T> '
    'template <class... U> int C<T...>::f(U... u) { return sizeof...(T) * 10 + sizeof...(U); } int g() { '
    "return C<int, char>().f(3L, 1, 'a'); }",
    'template <class... T> struct C { static const int n; static int m; }; template <class... T> const int '
    'C<T...>::n = sizeof...(T); template <class... T> int C<T...>::m = sizeof...(T) + 1; int g() { return '
    'C<int, char>::n + C<int>::m; }',
    'template <class... T> struct C { struct I; int f(); }; template <class... T> struct C<T...>::I { int '
    'v[sizeof...(T)]; int h(T... t) { return (0 + ... + t); } }; template <class... T> int C<T...>::f() { '
    'return sizeof(I); } int g() { return C<int, char>().f() + C<int>::I().h(3); }',
    'template <class... T> struct B {}; template <class... T> struct C { struct I; }; template <class... '
    'T> struct C<T...>::I : B<T...>, B<T>... { int v; }; int g() { return sizeof(C<int, char>::I); }',
    'template <class... T> struct C { struct I { int h(T...); }; }; template <class... T> int '
    "C<T...>::I::h(T... t) { return (0 + ... + t); } int g() { return C<int, char>::I().h(3, 'a'); }",
    'template <auto... N> struct C { int f(); }; template <auto... N> int C<N...>::f() { return (0 + ... + '
    "N); } int g() { return C<1, 'a'>().f(); }",
    'template <int... N> struct C { int f(); }; template <int... N> int C<N...>::f() { return (0 + ... + '
    "N); } int g() { return C<1, 'a'>().f(); }",
    'namespace n { template <class... T> struct C { int f(); }; } template <class... T> int '
    'n::C<T...>::f() { return sizeof...(T); } int g() { return n::C<int, char>().f(); }',
    'template <class T, class U = int, class... V> struct C { int f(); }; template <class T, class U, '
    'class... V> int C<T, U, V...>::f() { return sizeof...(V); } int g() { return C<int, char, int>().f() '
    '+ C<int>().f(); }',
    'template <class... T> struct C { typedef int type; type f(); }; template <class... T> typename '
    'C<T...>::type C<T...>::f() { return sizeof...(T); } int g() { return C<int, char>().f(); }',
    'template <class... T> struct C { typedef int type; }; template <class... T> typename C<T...>::type '
    'h(C<T...>) { return sizeof...(T); } int g() { return h(C<int, char>()); }',
    'template <class... T> struct C { static int s(int); }; template <class... T> int C<T...>::s(int a) { '
    'return sizeof...(T) + a; } template <class... T> int h(C<T...>) { return C<T...>::s(3); } int g() { '
    'return h(C<int, char>()); }',
    'template <class T, class... U> struct C { int f(); }; int g() { return C<int, char>().f(); } template '
    '<class T, class... U> int C<T, U...>::f() { return sizeof...(U); }',
    'template <class U> struct A { A() : v(1) {} ~A() {} int v; }; template A<int>::~A();',
    'template <class T> constexpr const char *name = "other"; template <> constexpr const char *name<int> '
    '= "int"; unsigned long g() { return sizeof(name<int>); } const char *const *address() { return '
    '&name<int>; }',
    'int twice(int); struct S { static constexpr int (*call)(int) = twice; };',
    'int twice(int); struct S { static int (*call)(int); }; int (*S::call)(int) = twice; int f() { return '
    'S::call(3); }',
    'int twice(int); struct S { static inline int (*call)(int) = twice; static const int (*const k)(int); '
    'static int (*row[2])(int); }; int f() { return S::call(3); }',
    'int twice(int); template <class T> struct S { static constexpr T (*call)(T) = twice; }; '
    'static_assert(S<int>::call != nullptr, ""); int f() { return S<int>::call(3); }',
    'struct S { static constexpr int (S::*m)() = nullptr; static constexpr int S::*d = nullptr; int f(); '
    'int v; }; static_assert(S::m == nullptr && S::d == nullptr, "");',
    'struct B { int b; }; struct S : B { int v; }; constexpr int B::*p = &B::b; constexpr int S::*q = p; '
    'template <int S::*> struct A {}; A<&S::v> a; A<q> b;',
    'struct S { int f(); }; constexpr int (S::*m)() = &S::f; constexpr int (S::*n)() = m; template <int '
    '(S::*)()> struct A {}; A<n> a; static_assert(m == n, "");',
    'struct S { int f(); }; int (S::*m)() = &S::f; int (S::*n)() = m;',
    'struct S { static int (*a)(int), (*b)(long); }; int (*S::a)(int), (*S::b)(long); int f() { return '
    'S::a(1) + S::b(2); }',
    'struct S { typedef int I; static I (*p)(I); }; S::I (*S::p)(I) = nullptr;',
    'struct S { static int (&r)(int); }; int g(int); int (&S::r)(int) = g; int f() { return S::r(3); }',
    'template <class T> struct S { static T (*p)(T); }; template <class T> T (*S<T>::p)(T) = nullptr; bool '
    'f() { return S<int>::p == nullptr; }',
    'struct S { template <class T> static int f(T); static constexpr int (*p)(int) = f<int>; }; int g() { '
    'return S::p(3); }',
    'struct S { typedef int I; static I (*p)(I); }; int (*S::p)(int) = nullptr;',
    'struct S { typedef int I; static I (*p)(int); }; int (*S::p)(I) = nullptr;',
    'struct S { typedef int I; static I (*p)(int); }; S::I (*S::p)(int) = nullptr;',
    'struct S { typedef int I; static I *p; }; S::I *S::p = nullptr;',
    'struct S { typedef int I; static I f(I); }; S::I S::f(I a) { return a; }',
    'template <int (*)(int)> struct A {}; int f(int); A<f> a; template <int (*)(int) = nullptr> struct B '
    '{}; B<> b;',
    'struct S { int v; int f(); }; template <int S::*, int (S::*)() = nullptr, int S::* = nullptr> struct '
    'A {}; A<&S::v> a;',
    'template <class T, int T::*> struct A {}; struct S { int v; }; A<S, &S::v> a; template <class T, int '
    '(T::*)()> int f(T) { return 1; }',
    'template <class T, void (T::*)()> struct A { char x; }; template <class T> char g(A<T, &T::f> *); '
    'template <class T> int g(...); struct S { void f(); }; struct U {}; static_assert(sizeof(g<S>(0)) == '
    '1 && sizeof(g<U>(0)) == 4, "");',
    'template <class T, class U, void (T::Call::*impl)(U &)> struct A; template <class T, class U, void '
    '(T::Call::*impl)(typename U::type &)> struct B {};',
    'template <class T> struct S { T (*f(T a))(T); }; int g(int); template <class T> T (*S<T>::f(T a))(T) '
    '{ return g; } int h(S<int> &s) { return s.f(1)(2); }',
    'template <class T> struct S { typedef T type; }; int g(int); S<int>::type (*f)(int) = g; int h() { '
    'return f(3); }',
    'template <class T> struct S { static T (*p)(T); }; int g(int); template <> int (*S<int>::p)(int) = g; '
    'int h() { return S<int>::p(3); }',
    'template <class U> struct A { A(int t) : v(1) {} int v; }; template <> A<int>::A(int) : v(2) {} int '
    'f() { return A<int>(3).v; }',
)
INVALID = (
    ('template <class T> struct C { struct I { void f(); }; }; template <class T> void C<T>::I::g() {} '
     'C<int> c;',
     'cpp.no-matching-member'),
    ('template <class T> struct C { struct I { void f(); }; }; template <class T> void C<T>::J::f() {}',
     'cpp.no-matching-member'),
    ('template <class T> struct C { struct I { void f(); }; }; template <class T> void C<T>::I::f() {} '
     'template <class T> void C<T>::I::f() {} C<int> c;',
     'cpp.redefinition'),
    ('template <class T> struct C { struct I { static int n; }; }; template <class T> int C<T>::I::n; '
     'template <class T> int C<T>::I::n; C<int> c;',
     'cpp.redefinition'),
    ('template <class T> struct C { struct I { void f(); }; }; template <class T> int C<T>::I::f() { '
     'return 1; } C<int> c;',
     'cpp.conflicting-return-type'),
    ('template <class T> struct C { typename C<T>::a v; typedef T a; }; C<int> c;',
     'cpp.no-member'),
    ('template <class D> struct B { typedef typename D::a b; }; struct D : B<D> { typedef int a; };',
     'cpp.incomplete-class'),
    ('template <class D> struct B { typedef typename D::a b; }; template <class T> struct D : B<D<T>> { '
     'typedef int a; }; D<int> d;',
     'cpp.incomplete-class'),
    ('struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(C);',
     'cpp.incomplete-class'),
    ('struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(C); int f() { return v<int>; }',
     'cpp.incomplete-class'),
    ('struct C;template<class T> inline constexpr int v=sizeof(C);',
     'cpp.incomplete-class'),
    ('struct C;template<class T> int f() { return sizeof(C); }',
     'cpp.incomplete-class'),
    ('template <class T> struct A { A(T); }; template A<int>::A(int); ',
     'cpp.template-definition'),
    ('template <class T> struct A { A(T) {} }; template A<int>::A(char);',
     'cpp.no-matching-function'),
    ('template <class T> struct A { void f() {} }; template void A<int>::g();',
     'cpp.invalid-explicit-instantiation'),
    ('template <class T> struct A { void f() {} }; template void A<int>::f(); template void A<int>::f();',
     'cpp.redefinition'),
    ('template <class T> struct A { void f(); }; template void A<int>::f();',
     'cpp.template-definition'),
    ('template <class T> struct A { static int v; }; template int A<int>::v;',
     'cpp.template-definition'),
    ('template <class T> struct A { void f() {} }; template int A<int>::f();',
     'cpp.no-matching-function'),
    ('template <class T> struct A { void f() {} }; template void A<int>::f(int);',
     'cpp.no-matching-function'),
    ('template <class T> struct A { void f() {} }; template void A<int>::f() const;',
     'cpp.no-matching-function'),
    ('template <class T> struct A { int f; }; template int A<int>::f;',
     'cpp.invalid-explicit-instantiation'),
    ('template <class T> struct A { int f(T x) { return x.y; } }; template int A<int>::f(int);',
     'cpp.invalid-member-access'),
    ('namespace n { template <class T> struct A { int f(T x) { return x; } }; } namespace m { template int '
     'n::A<int>::f(int); }',
     'cpp.invalid-explicit-instantiation'),
    ('struct S { void f() {} }; template void S::f();',
     'cpp.invalid-explicit-instantiation'),
    ('template <class T, class... U> struct C { int f(); }; template <class... T> int C<T...>::f() { '
     'return 0; }',
     'cpp.redeclaration'),
    ('template <class... T> struct C { int f(); }; template <int... T> int C<T...>::f() { return 0; }',
     'cpp.redeclaration'),
    ('template <class... T> struct C { int f(); }; template <class... T> int C<T...>::g() { return 0; }',
     'cpp.no-matching-member'),
    ('template <class... T> struct C { int f(); }; template <class... T> int C<T...>::f() { return T; } '
     'int g() { return C<int>().f(); }',
     'cpp.invalid-pack'),
    ('struct M { template <class T> M(T t) : v(1) {} int v; }; template <> M::M<int>(int) : v(2) {} int '
     'f() { return M(3).v; }',
     'cpp.not-a-type'),
    ('template <class U> struct A { A() : v(1) {} ~A() {} int v; }; typedef A<int> I; template I::~B();',
     'cpp.invalid-destructor'),
    ('struct S { int f(); }; int (S::*m)() = &S::f; template <int (S::*)()> struct A {}; A<m> a;',
     'cpp.nonconstant-template-argument'),
    ('struct S { int f(); }; constexpr int (S::*m)(); ',
     'cpp.invalid-constexpr-object'),
    ('struct S { int f(); static int (S::*m)() = &S::f; };',
     'cpp.invalid-member-initializer'),
    ('struct S { int f(); static const int (S::*m)() = &S::f; };',
     'cpp.invalid-member-initializer'),
    ('struct S { static int (*p)(int); }; int (*S::p)(long) = nullptr;',
     'cpp.conflicting-object-type'),
    ('struct S { static int (*p)(int); }; int (*S::q)(int) = nullptr;',
     'cpp.no-matching-member'),
    ('struct S { static int (*p)(int); int (*r)(int); }; int (*S::r)(int) = nullptr;',
     'cpp.no-matching-member'),
    ('struct S { static constexpr int (*p)(int) = nullptr; }; int f() { S::p = nullptr; return 0; }',
     'cpp.const-assignment'),
    ('template <class T> struct S { static T (*p)(T); }; template <class T> T (*S<T>::q)(T) = nullptr;',
     'cpp.no-matching-member'),
    ('template <class T> struct S { static T (*p)(T); }; template <class T> T (*S<T>::p)(T, T) = nullptr; '
     'bool h() { return S<int>::p == nullptr; }',
     'cpp.conflicting-object-type'),
)
GAPS = (
    ('struct M{template<class T>M(T);};template<>M::M(int){}',
     'cpp.unsupported.explicit-specialization'),
    ('struct M{template<class T>M(T);};template<>M::M(int){} int f() { M m(1); return 0; }',
     'cpp.unsupported.explicit-specialization'),
    ("struct M{int v; template<class T>M(T):v(1){}};template<>M::M(int):v(2){} int f() { M m(1), n('c'); "
     'return m.v * 10 + n.v; }',
     'cpp.unsupported.explicit-specialization'),
    ('template <class T> struct A { }; template A<int>::~A();',
     'cpp.unsupported.explicit-instantiation'),
    ('template <class... T> struct C { int f(); }; template <class T> int C<T>::f() { return 0; }',
     'cpp.unsupported.class-templates'),
    ('template <class... T> struct L {}; template <class T> struct C; template <class... T> struct '
     'C<L<T...>> { int f(); }; template <class... T> int C<L<T...>>::f() { return sizeof...(T); } int g() '
     '{ return C<L<int, char>>().f(); }',
     'cpp.unsupported.class-templates'),
    ('struct M { template <class T> M(T); int v; }; template <class T> M::M(T) : v(1) {} template <> '
     "M::M(int) : v(2) {} int f() { return M(3).v + M('a').v; }",
     'cpp.unsupported.explicit-specialization'),
    ('struct M { template <class T> M(T t) : v(1) {} int v; }; template <> M::M(int) : v(2) {} int f() { '
     "return M(3).v + M('a').v; }",
     'cpp.unsupported.explicit-specialization'),
    ('struct M { template <class T> M(T t) : v(1) {} int v; }; template <> M::M(int); int f() { return '
     'M(3).v; } template <> M::M(int) : v(2) {}',
     'cpp.unsupported.explicit-specialization'),
    ('struct M { template <class T> M(T *t) : v(1) {} int v; }; template <> M::M(int) : v(2) {}',
     'cpp.unsupported.explicit-specialization'),
    ('struct M { template <class T> M(T t) : v(1) {} int v; }; template <> inline M::M(int) : v(2) {} int '
     'f() { return M(3).v; }',
     'cpp.unsupported.explicit-specialization'),
    ('struct M { template <class T> M(T t) : v(1) {} int v; }; int g() { return M(3).v; } template <> '
     'M::M(int) : v(2) {}',
     'cpp.unsupported.explicit-specialization'),
    ('namespace n { struct M { template <class T> M(T t) : v(1) {} int v; }; } template <> n::M::M(int) : '
     'v(2) {} int f() { return n::M(3).v; }',
     'cpp.unsupported.explicit-specialization'),
    ('template <class U> struct A { template <class T> A(T t) : v(1) {} int v; }; template <> template <> '
     'A<int>::A(int) : v(2) {} int f() { return A<int>(3).v; }',
     'cpp.unsupported.explicit-specialization'),
    ('template <class U> struct A { A(int t) : v(1) {} int v; }; typedef A<int> I; template <> I::A(int) : '
     'v(2) {} int f() { return I(3).v; }',
     'cpp.unsupported.explicit-specialization'),
    ('struct P { ~P() {} }; template P::~P();',
     'cpp.unsupported.explicit-instantiation'),
    ('struct S { int f(); static constexpr int (S::*m)(); };',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct S { static T (*p)(T); static T (&r)[2]; static T (*a[2])(T); static T '
     '(S::*m)(T); T f(T); }; int g(int); int cells[2]; template <class T> T (*S<T>::p)(T) = g; template '
     '<class T> T (&S<T>::r)[2] = cells; template <class T> T (*S<T>::a[2])(T) = {g, g}; template <class '
     'T> T (S<T>::*S<T>::m)(T) = &S<T>::f; int h(S<int> &s) { return S<int>::p(1) + S<int>::r[1] + '
     'S<int>::a[1](2) + (s.*S<int>::m)(3); }',
     'cpp.unsupported.class-templates'),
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
