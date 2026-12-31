"""Declarations of one function template in several ways.

N4659 [temp.over.link], [temp.param]/9-12.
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
    ('overloads-with-pointers', 330996, r'''
template <class T>
int f(T x) {
  return 1 + sizeof(T);
}
template <class T>
int f(T *x) {
  return 100 + sizeof(T);
}
template <class T>
int f(const T *x) {
  return 200 + sizeof(T);
}
template <class T>
T h(T x) {
  return x;
}
int *h(int *x) {
  *x += 1;
  return x;
}
template <class T>
int n(T *x, int k) {
  return x ? *x + k : -k;
}
template <class T>
int n(T x, long k) {
  return 7;
}
struct S {
  int a[3];
  template <class T>
  int m(T *p) {
    return a[0] + sizeof(*p);
  }
  template <class T>
  int m(T p) {
    return a[1];
  }
};
template <class T, class U>
int two(T *a, U b) {
  return 1;
}
template <class T, class U>
int two(T a, U *b) {
  return 2;
}
template <class T, class U>
int two(T *a, U *b) {
  return 3;
}
template <class T>
void swp(T &a, T &b) {
  T t = a;
  a = b;
  b = t;
}
template <class T>
int arr(T (&a)[3]) {
  return sizeof(T) * 3;
}
template <class T>
int arrp(T *a, int = 0) {
  return 1;
}
enum E { e1, e2 };
int cpp_test_entry() {
  int i = 5;
  const char *s = "ab";
  S o = {{1, 2, 3}};
  S *so = &o;
  E e = e2;
  E *pe = &e;
  const S *cs = so;
  void *v = &i;
  int **pp;
  int *pi = &i;
  pp = &pi;
  int r =
      f(i) + f(&i) * 3 + f(s) * 5 + f(so) * 7 + f(pe) * 11 + f(cs) * 13 + f(nullptr) * 17 + f(pp) * 19 + f(&s) * 23;
  r = r * 10 + *h(&i) + h(3) + (h(s) == s);
  r = r * 3 + n(&i, 2) + n(&i, 2L) + n(i, 3L) + n((int *)nullptr, 9);
  r = r + o.m(&i) * 31 + o.m(i) * 37 + o.m(so) * 41;
  r = r + two(&i, i) + two(i, &i) * 10 + two(&i, &i) * 100;
  int j = 9, *pj = &j;
  swp(pi, pj);
  r += *pi * 1000 + *pj;
  int a3[3] = {1, 2, 3};
  r += arr(a3) + arrp(&a3[0]) + arrp(so, 1);
  return r;
}
'''),
    ('bounds-in-signatures', 26, r'''
namespace n {
template <class T>
struct Box {
  T t;
  operator T() const { return t; }
  template <class U>
  operator U *() const {
    return 0;
  }
};
} // namespace n
template <class T>
T &&dv();
template <class T, class U>
int a1(char (*)[sizeof(dv<U>().operator n::Box<T>())]) {
  return 1;
}
template <class T>
auto a2(const T &t) -> decltype(t.operator int()) {
  return t.operator int();
}
template <class T>
auto a3(const T *t) -> decltype(t->operator int()) {
  return t->operator int();
}
template <class T, class U>
auto a4(const T &t, U) -> decltype(t.operator U *()) {
  return t.operator U *();
}
template <class T, int N>
int a5(T (&)[N + 1]) {
  return N;
}
template <class T>
int a6(const T (*)[sizeof(T) + 1]) {
  return 1;
}
template <class T>
char (&a7(T))[sizeof(T) * 2];
template <class T>
char (&a7(T))[sizeof(T) * 2] {
  static char b[sizeof(T) * 2];
  return b;
}
template <class T, int N>
int a8(T (*)[2][N * 2]) {
  return 1;
}
template <class T>
int a9(T, char (*)[sizeof(T{} + 1)]) {
  return 1;
}
struct K {
  operator n::Box<int>() { return {}; }
};
int cpp_test_entry() {
  n::Box<int> b = {5};
  int arr[4];
  char c5[5];
  return a1<int, K>(0) + a2(b) + a3(&b) + (a4(b, 'c') == 0) + a5<int, 3>(arr) + a6<int>(0) + sizeof(a7(3)) +
         a8<int, 3>(0) + a9<short>(1, 0);
}
'''),
)
VALID = (
    'template <class... Ts> inline void check(); template <class... Ts> inline void check() { } int f() { '
    'check<char, long, short>(); check<>(); return 0; }',
    'struct C { template <class K> static int DoIt() { return 1; } static void Sink(...) {} }; template '
    '<class... Ts> inline void check() { using H = C; H::Sink(H::DoIt<Ts>()...); } int f() { check<char, '
    'long, short>(); check<>(); return 0; }',
    'struct C { template <class K> static int DoIt() { return 1; } static void Sink(...) {} }; template '
    '<class... Ts> inline void check() { C::Sink(C::DoIt<Ts>()...); } int f() { check<char, long, '
    'short>(); check<>(); return 0; }',
    'struct C { template <class... Ts> friend void check(); }; template <class... Ts> inline void check() '
    '{ } int f() { check<char, long, short>(); check<>(); return 0; }',
    'struct C { template <class... Ts> friend void check(); }; template <class... Ts> void check() { } int '
    'f() { check<char>(); return 0; }',
    'struct C { template <class... Ts> friend void check(Ts...); }; template <class... Ts> void '
    'check(Ts...) { } int f() { check(1); return 0; }',
    'struct C { template <class Ts> friend void check(); }; template <class Ts> void check() { } int f() { '
    'check<char>(); return 0; }',
    'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} }; '
    'template <class T> auto r5(T) -> decltype(P(dv<T>(), 1).a) { return 1; } int f() { return r5(3); }',
    'template <class T> T &&dv(); int h(int, int); template <class T> auto r5(T) -> decltype(h(dv<T>(), '
    '1)) { return 1; } int f() { return r5(3); }',
    'template <class T> T &&dv(); struct P { int a; }; template <class T> auto r5(T) -> '
    'decltype(P{dv<T>()}.a) { return 1; } int f() { return r5(3); }',
    'template <class T> T &&dv(); struct Q { int z; }; struct P { Q a; int f(int) const { return 1; } }; '
    'template <class T> auto r5(T) -> decltype(P{dv<T>()}.a.z) { return 1; } int f() { return r5(Q{3}); }',
    'template <class T> T &&dv(); struct P { int a; int f(int) const { return 1; } }; template <class T> '
    'auto r5(T) -> decltype(P{dv<T>()}.f(3)) { return 1; } int f() { return r5(3); }',
    'template <class... Ts> void check(); template <class... Ts> void check() { } int f() { check<>(); '
    'return 0; }',
    'template <class... Ts> void check() { } int f() { check<>(); return 0; }',
    'template <class... Ts> void check(); template <class... Ts> void check() { } int f() { check(); '
    'return 0; }',
    'template <class... Ts> void check(); int f() { check<>(); return 0; }',
    'template <class... Ts> void check(Ts...); template <class... Ts> void check(Ts...) {} int f() { '
    'check<>(); check(); return 0; }',
    'template <class T = int, class... Ts> int check(Ts...); template <class T, class... Ts> int '
    'check(Ts...) { return sizeof(T); } int f() { return check() + check<char>() + check<char>(1); }',
    'struct S { template <class... Ts> static int check(); }; template <class... Ts> int S::check() { '
    'return sizeof...(Ts); } int f() { return S::check<>() + S::check<int>(); }',
    'template <class T> T &&dv(); struct O {}; O &operator<<(O &, int); template <class T, class = '
    'decltype(dv<O &>() << dv<const T &>())> const T &detect(int); template <class T> char detect(char); '
    'struct N {}; int g() { return sizeof(detect<int>(0)) * 10 + sizeof(detect<N>(0)); }',
    'template <class T, class U = T> U f(T); template <class T, class U> U f(T t) { return t + 1; } int '
    'g() { return f(3); }',
    'template <class T, class U> U f(T); template <class T, class U = T> U f(T t) { return t + 1; } int '
    'g() { return f(3); }',
    'template <class T, class U = long> int f(T); int g() { return f(3); } template <class T, class U> int '
    'f(T t) { return sizeof(U); }',
    'template <class T, int N = 3> int f(T); int g() { return f(3); } template <class T, int N> int f(T t) '
    '{ return N; }',
    'template <class T = int> int f(); template <class T> int f(); template <class T> int f() { return '
    'sizeof(T); } int g() { return f(); }',
    'template <class T, class U, class V = T> int f(T); template <class T, class U = long, class V> int '
    'f(T); template <class T, class U, class V> int f(T) { return sizeof(U) + sizeof(V); } int g() { '
    "return f('a'); }",
    'template <class T = int, class U> int f(U); int g() { return f(1); } template <class T, class U> int '
    'f(U u) { return u; }',
    'template <class T, class = typename T::type> int f(int); template <class T> int f(long); struct S { '
    'typedef int type; }; template <class T> int f(long) { return 1; } template <class T, class> int '
    'f(int) { return 2; } int g() { return f<S>(0) * 10 + f<int>(0); }',
    'template <class A, class B = A *> int f(A); template <class X, class Y> int f(X x) { return sizeof(Y) '
    '+ x; } int g() { return f(1); }',
    'struct S { template <class T, class U = int> friend int f(T, S) { return sizeof(U); } }; int g() { '
    'return f(1, S()); }',
    'namespace n { struct O {}; int operator<<(O &, int); long operator<<(O &, char *); char operator+(O); '
    '} int g(n::O &o) { return sizeof(n::operator<<(o, 3)) + sizeof(n::operator+(o)); }',
    'namespace n { struct O {}; int operator<<(O &, int); long operator<<(O &, char *); } template <class '
    'T> T &&dv(); template <class T> decltype(n::operator<<(dv<n::O &>(), dv<const T &>())) f(char); int '
    "g() { return sizeof(f<int>('a')) + sizeof(f<char *>('a')); }",
    'struct O {}; int operator<<(O &, int); long operator<<(O &, char *); template <class T> T &&dv(); '
    'template <class T> decltype(operator<<(dv<O &>(), dv<const T &>())) f(char); int g() { return '
    "sizeof(f<int>('a')) + sizeof(::operator<<(dv<O &>(), 1)); }",
    'struct O { int operator()(int) const; long operator[](int); }; template <class T> T &&dv(); template '
    "<class T> decltype(dv<const T &>().operator()(1)) f(char); int g() { return sizeof(f<O>('a')); }",
    'template <class T> T &&dv(); template <class T> struct V { static const bool value = false; }; '
    'template <> struct V<void> { static const bool value = true; }; template <bool, class T> struct E { '
    'typedef T type; }; template <class T> struct E<false, T> { }; template <bool b, class T> using ET = '
    'typename E<b, T>::type; struct Sink {}; void str(); template <class T> auto f(const T &v, int) -> '
    'ET<V<decltype(str(dv<Sink &>(), v))>::value, int> { return 1; } template <class T> long f(const T &v, '
    'long) { return 2; } enum A { a }; void str(Sink &, A); namespace n { enum B { b }; void str(Sink &, '
    'B); } int g() { return sizeof(f(1, 2)) * 10 + sizeof(f(n::b, 2)); }',
    'template <class T> T &&dv(); template <class...> using VT = void; struct Sink {}; template <class T, '
    'class = void> struct H { static const int v = 1; }; template <class T> struct H<T, '
    'VT<decltype(conv(dv<const T &>(), dv<Sink *>()))>> { static const int v = 2; }; namespace n { struct '
    'A {}; int conv(const A &, Sink *); struct B {}; } int g() { return H<int>::v * 100 + H<n::A>::v * 10 '
    '+ H<n::B>::v; }',
    'template <class T> T &&dv(); template <class T> decltype(conv(dv<T>())) f(int); template <class T> '
    'char f(long); namespace n { struct A {}; int conv(A); } int g() { return sizeof(f<int>(0)) * 10 + '
    'sizeof(f<n::A>(0)); }',
    'template <class T> auto f(T v) -> decltype(conv(v)) { return conv(v); } namespace n { struct A {}; '
    'int conv(A) { return 1; } } int g() { return f(n::A()); }',
    'template <int... I> struct Seq {}; template <int... A> struct S { template <int a, int b, int i> '
    'static int one() { return a * b + i; } template <int... C, int... I> static int all(Seq<I...>) { int '
    'r[] = {0, one<A, C, I + 1>()...}; return r[1] + r[2]; } int g() { return all<4, 5>(Seq<0, 1>()); } }; '
    'int g() { return S<2, 3>().g(); }',
    'template <int... I> struct Seq {}; template <int... A> struct S { template <int a, int i> static int '
    'one() { return a + i; } template <int... I> static int all(Seq<I...>) { int r[] = {0, one<A, I + '
    '1>()...}; return r[1] + r[2]; } int g() { return all(Seq<0, 1>()); } }; int g() { return S<2, 3>().g(); }',
    'template <int... I> struct Seq {}; template <class... A> struct S { template <class a, int b, int i> '
    'static int one() { return sizeof(a) * b + i; } template <int... C, int... I> static int '
    'all(Seq<I...>) { int r[] = {0, one<A, C, I + 1>()...}; return r[1] + r[2]; } int g() { return all<4, '
    '5>(Seq<0, 1>()); } }; int g() { return S<int, char>().g(); }',
    'template <int... I> struct Seq {}; template <int... A> struct S { template <int... C, int... I> '
    'static int all(Seq<I...>) { int r[] = {0, A..., C..., I...}; return sizeof...(A) + sizeof...(C) + (A '
    '+ ...) + r[1]; } int g() { return all<4, 5>(Seq<0, 1>()); } }; int g() { return S<2, 3>().g(); }',
    'template <int... I> struct Seq {}; template <int... A> struct S { template <int a, int b, int i> '
    'static int one() { return a * b + i; } template <int... C, int... I> static int all(Seq<I...>) { int '
    'r[] = {0, S::one<A, C, I + 1>()..., S::template two<A, C>()...}; return r[1] + r[4]; } template <int '
    'a, int b> static int two() { return a - b; } int g() { return all<4, 5>(Seq<0, 1>()); } }; int g() { '
    'return S<2, 3>().g(); }',
    'template <int... A> struct S { template <int... B> struct In { static const int v = sizeof...(B); }; '
    'template <int b> using W = In<b, A...>; template <int... B> static int all() { int r[] = {0, In<A, '
    'B>::v..., W<B>::v...}; return r[1] + r[4]; } }; int g() { return S<2, 3>::all<4, 5>(); }',
    'template <int A> struct S { template <int a> static int one() { return a; } template <int b> static '
    'int all() { return S::one<b>(); } }; int g() { return S<2>::all<4>(); }',
    'template <int A> struct S { template <int a> static int one() { return a; } template <int b> static '
    'int all() { return S::template one<b>(); } }; int g() { return S<2>::all<4>(); }',
    'template <int A> struct S { template <int a> static int one() { return a; } static int all() { return '
    'S::one<A>(); } }; int g() { return S<2>::all(); }',
    'template <int A> struct S { template <int a> static int one() { return a; } static int all() { int '
    'r[] = {S::one<A>(), 1}; return r[0]; } }; int g() { return S<2>::all(); }',
    'template <int... A> struct S { template <int a> static int one() { return a; } static int all() { int '
    'r[] = {S::one<A>()..., 1}; return r[0]; } }; int g() { return S<2>::all(); }',
    'template <int... A> struct S { template <int a> static int one() { return a; } template <int b> '
    'static int all() { int r[] = {S::one<A>()..., b}; return r[0]; } }; int g() { return S<2>::all<3>(); }',
    'template <int... A> struct S { template <int a, int b> static int two() { return a; } template '
    '<int... b> static int all() { int r[] = {S::two<A, b>()..., 1}; return r[0]; } }; int g() { return '
    'S<2>::all<3>(); }',
    'template <int... A> struct S { template <int a, int b> static int two() { return a; } template '
    '<int... b> static int all() { int r[] = {S::template two<A, b>()..., 1}; return r[0]; } }; int g() { '
    'return S<2>::all<3>(); }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'struct C { template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T, '
    'E<T> = 0> C &operator=(T &&x); int v; }; template <class T, C::E<T>> C &C::operator=(T &&x) { v = x; '
    'return *this; } int g() { C c; c = 5; return c.v; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'struct C { template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T, '
    'E<T> = 0> C &set(T &&x); int v; }; template <class T, C::E<T>> C &C::set(T &&x) { v = x; return '
    '*this; } int g() { C c; c.set(5); return c.v; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'struct C { template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T, '
    'E<T> = 0> C &set(T &&x); int v; }; template <class T, typename EI<sizeof(T) == 4, int>::type> C '
    '&C::set(T &&x) { v = x; return *this; } int g() { C c; c.set(5); return c.v; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'struct C { template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T, '
    'E<T> = 0> C &set(T &&x); template <class T, E<T> = 0> void set(T *x); int v; }; template <class T, '
    'C::E<T>> C &C::set(T &&x) { v = x; return *this; } template <class T, C::E<T>> void C::set(T *x) { v '
    '= 1; } int g() { C c; c.set(5); return c.v; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'struct C { template <class T> using E = typename EI<sizeof(T) == 4, int>::type; C &operator=(const C '
    '&); C &operator=(C &&); template <class T, E<T> = 0> C &operator=(T &&x); int v; }; inline C '
    '&C::operator=(const C &o) { return *this; } inline C &C::operator=(C &&o) { return *this; } template '
    '<class T, C::E<T>> C &C::operator=(T &&x) { v = x; return *this; } int g() { C c; c = 5; return c.v; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T, E<T> = 0> int '
    'f(T); int g() { return f(2); } template <class T, typename EI<sizeof(T) == 4, int>::type> int f(T x) '
    '{ return x; }',
    'template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
    'template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T> using F = '
    'typename EI<sizeof(T) != 4, int>::type; template <class T, E<T> = 0> int f(T) { return 1; } template '
    "<class T, F<T> = 0> int f(T) { return 2; } int g() { return f(1) * 10 + f('a'); }",
    'namespace n { template <class T> struct Q { typedef T type; }; struct C { template <class T> typename '
    'Q<T>::type f(T); }; } template <class T> typename n::Q<T>::type n::C::f(T x) { return x; } int g() { '
    'return n::C().f(3); }',
    'struct C { typedef int I; template <class T, I N> int f(T); template <class T, long N> int f(T); }; '
    'template <class T, C::I N> int C::f(T) { return N; } template <class T, long N> int C::f(T) { return 1; }',
    'struct C { template <class T> static auto f(T x) -> decltype(x + 1); }; template <class U> auto '
    'C::f(U y) -> decltype(y + 1) { return y + 1; } int g() { return C::f(2); }',
    'struct C { struct I { int v; }; I i; static I mk(int); explicit C(I); }; inline C::C(I x) : i(x) {} '
    'inline C::I C::mk(int v) { I i = {v}; return i; } int g() { return C(C::mk(3)).i.v; }',
    'struct C { C(int); int v; }; inline C::C(int x) : v(x) {} inline C &id(C &c) { return c; } int g() { '
    'C c(4); return id(c).v; }',
    'struct S { S(int x) : v(x) {} S(const S &); S(S &&) noexcept; ~S(); int v; }; inline S::S(const S &o) '
    ': v(o.v) {} inline S::S(S &&o) noexcept : v(o.v) {} inline S::~S() {} int g() { S a(1); S b(a); '
    'return b.v; }',
    'template <class T> int f(char (*)[sizeof(T)]) { return sizeof(T); } int g() { return f<int>(0); }',
    'template <class T> int f(char (*)[sizeof(T) - 4]) { return 1; } template <class T> int f(...) { '
    'return 2; } int g() { return f<int>(0) * 10 + f<long>(0); }',
    'template <class T> T &&dv(); struct C { operator int(); }; template <class T> void t(char '
    '(*)[sizeof(dv<T>().operator int())]); template <class T, class = void> struct H { static const int v '
    '= 0; }; template <class T> struct H<T, decltype(t<T>(0))> { static const int v = 1; }; int g() { '
    'return H<C>::v * 10 + H<int>::v; }',
    'template <class T> T &&dv(); template <class T> char f(char (*)[sizeof(dv<T>() + 1)]); template '
    '<class T> long f(...); struct S {}; int g() { return sizeof(f<int>(0)) * 10 + sizeof(f<S>(0)); }',
    'template <class T, int N> int f(T (&a)[N + 1]) { return N; } int g() { int a[4]; return f<int, 3>(a); }',
    'template <int N, class T> int f(T (&a)[N + 1]) { return N + sizeof(T); } int g() { int a[4]; return '
    'f<3>(a); }',
    'template <class T> int f(T a[sizeof(T)]) { return sizeof(a); } int g() { int a[4]; return f(a); }',
    'template <class T> char (&sz(T))[sizeof(T) + 1]; int g() { return sizeof(sz(3L)); }',
    'template <class T, int N> char (&sz(T (&)[N]))[N + 1]; int g() { long a[3]; return sizeof(sz(a)); }',
    'template <class T> auto f(T x) -> char (*)[sizeof(x + 1)] { return 0; } int g() { return '
    "sizeof(*f('a')); }",
    'template <class T> void f(char (*)[sizeof(T)]); template <class T> void f(char (*)[sizeof(T)]) {} int '
    'g() { f<int>(0); return 0; }',
    'template <class T> void f(char (*)[sizeof(T)]) {} template <class U> int f(char (*)[sizeof(U) + 1]) { '
    'return 1; }',
    'template <int N> int f(int (*)[N > 2 ? N : -1]) { return N; } template <int N> int f(...) { return 0; '
    '} int g() { return f<3>(0) + f<2>(0); }',
    'struct C { template <class T> static int f(char (*)[sizeof(T)]) { return 1; } template <class T> '
    'static int h(char (*)[sizeof(T)]); }; template <class T> int C::h(char (*)[sizeof(T)]) { return 5; } '
    'int g() { return C::f<int>(0) + C::h<char>(0); }',
    'template <class U> struct C { template <class T> static int f(char (*)[sizeof(T) + sizeof(U)]) { '
    'return sizeof(T) + sizeof(U); } }; int g() { return C<char>::f<int>(0); }',
    'char (*f())[2] { return 0; } int g() { return f() == nullptr; }',
    'typedef char A[2]; A *f() { return 0; } int g() { return f() == nullptr; }',
    'auto f() -> char (*)[2] { return 0; } int g() { return f() == nullptr; }',
    'auto f() -> char (*)[2]; int g() { return sizeof(*f()); }',
    'int f(char (*)[2]) { return 1; } int g() { char a[2]; return f(&a) + f(0) + f(nullptr); }',
    'int f(char (*)) { return 1; } int g() { char a[2]; return f(a); }',
    'int f(char (**)) { return 1; } int g() { char *a; return f(&a); }',
    'int f(char (*)[2][3]) { return 1; } int g() { char a[4][2][3]; return f(a); }',
    'int f(char (*p)[2]) { return (*p)[1]; } int g() { char a[2] = {3, 4}; return f(&a); }',
    'int f(char (*)[2]); int f(char (*p)[2]) { return (*p)[1]; } int f(char (*)[3]) { return 9; } int g() '
    '{ char a[2] = {3, 4}, b[3]; return f(&a) * 10 + f(&b); }',
    'int f(char (*)[]) { return 1; } int g() { char a[2]; return 1; }',
    'template <class T> int f(T (*)[2]) { return sizeof(T); } int g() { long a[2]; return f(&a); }',
    'template <class T, int N> int f(T (*)[N]) { return sizeof(T) * N; } int g() { long a[2]; return f(&a); }',
    'template <class A> struct Left { template <class T> struct Deep { template <class U> struct Size { '
    'static constexpr int value = sizeof(A) * 100 + sizeof(T) * 10 + sizeof(U); }; }; }; template '
    '<template <class> class C> int of() { return C<int>::value; } int g() { return '
    'of<Left<char>::Deep<short>::Size>(); }',
    'template <class A> struct Left { template <class T> struct Size { static constexpr int value = '
    'sizeof(A) * 10 + sizeof(T); }; }; template <template <class> class C> int of() { return '
    'C<int>::value; } int g() { return of<Left<char>::Size>() + of<Left<char>::template Size>(); }',
    'struct R { template <class T> struct Size { static constexpr int value = sizeof(T); }; }; template '
    '<template <class> class C> int of() { return C<int>::value; } int g() { return of<R::Size>(); }',
    'int f(int a = [] { return 3; }()) { return a; } int g() { return f(); }',
    'int f(int (*p)(int) = [](int a) { return a + 1; }) { return p(3); } int g() { return f(); }',
    'template <class F> struct Fn { F f; }; struct Any { int (*p)(); template <class F> Any(F f) : p(f) {} '
    '}; int f(Any a = [] { return 4; }) { return a.p(); } int g() { return f() + f(); }',
    'struct S { int f(int a = [] { return 3; }()) { return a; } }; int g(S &s) { return s.f(); }',
    'template <class T> int f(T a = [] { return T(3); }()) { return a; } int g() { return f<int>() + '
    'f<long>(); }',
    'template <class T> struct S { int f(T a = [] { return T(3); }()) { return a; } }; int g(S<int> &s) { '
    'return s.f(); }',
    'struct S { int v = [] { return 3; }(); }; int g() { S s; return s.v; }',
    'struct S { int k = 2; int v = [this] { return k + 3; }(); S() {} S(int) : k(5) {} }; int g() { S s, '
    't(1); return s.v + t.v; }',
    'struct S { int k = 2; int v = [&] { return k + 3; }(); }; int g() { S s; return s.v; }',
    'int k; int f(int a = [] { return k; }()); int g() { k = 3; return f(); }',
    '#include <functional>\n'
    'int k; int f(std::function<int(int)> a = [](int v) { return v + k; }) { return a(3); } int g() { '
    'return f() + f([](int v) { return v; }); }',
    'int f(int i) { return [] { return sizeof i; }(); }',
    'int f(int i) { return [] { decltype(i) j = 3; return j; }(); }',
    'int f(int b, int a = [] { return sizeof b; }()) { return a; } int g() { return f(3); }',
    'int f(int i) { return [] { return [] { return sizeof i; }(); }(); }',
    'int f(int i) { return [] { return noexcept(i + 1); }(); }',
    'struct S { int k; int f() { return [] { return sizeof k; }(); } };',
    'int f() { int a(int = int{3}); return a(); }',
    'struct P { int a, b; }; int f() { int a(P = {3, 4}); return a(); }',
    'template <class A, class B> int f(A); template <class X, class Y = X[3]> int f(X x) { return '
    'sizeof(Y) + x; } int g() { return f(1); }',
)
INVALID = (
    ('struct C { template <class... A> static void Take(A... a) { int v[] = {0, a...}; } }; template '
     '<class... Ts> inline void check() { C::Take(Ts()...); } int f() { check<char, long, short>(); '
     'check<>(); return 0; }',
     'cpp.narrowing-conversion'),
    ('template <class T, class U = T> U f(T); template <class T, class U = T> U f(T t) { return t + 1; } '
     'int g() { return f(3); }',
     'cpp.default-argument-redefinition'),
    ('template <class T, class U = T *> int f(T); template <class T, class U = T *> int f(T);',
     'cpp.default-argument-redefinition'),
    ('template <class A, class... B> int f(A, B...); template <class A, class C = long, class... B> int '
     'f(A, B...); template <class A, class... B> int f(A, B...) { return sizeof...(B); } int g() { return '
     'f(1, 2, 3); }',
     'cpp.ambiguous-overload'),
    ('struct S { template <class T, class U = int> friend int f(T, S); };',
     'cpp.invalid-friend'),
    ('template <class T> T &&dv(); template <class T> decltype(conv(dv<T>())) f(int); int g() { return '
     'sizeof(f<int>(0)); }',
     'cpp.no-viable-overload'),
    ('template <int... I> struct Seq {}; template <int... A> struct S { template <int... C, int... I> '
     'static int all(Seq<I...>) { int r[] = {0, (A + C + I)...}; return r[1]; } int g() { return '
     'all<4>(Seq<0, 1>()); } }; int g() { return S<2, 3>().g(); }',
     'cpp.no-viable-overload'),
    ('template <bool B, class T> struct EI {}; template <class T> struct EI<true, T> { typedef T type; }; '
     'template <class T> using E = typename EI<sizeof(T) == 4, int>::type; template <class T> E<T> f(T x) '
     '{ return x; } template <class T> typename EI<sizeof(T) == 4, int>::type f(T x) { return x; }',
     'cpp.redefinition'),
    ('namespace n { template <class T> struct Q { typedef T type; }; struct C { template <class T> '
     'typename Q<T>::type f(T); }; } template <class T> typename n::Q<T *>::type n::C::f(T x) { return '
     'nullptr; }',
     'cpp.no-matching-member'),
    ('struct C { template <class T> static auto f(T x) -> decltype(x + 1); }; template <class U> auto '
     'C::f(U y) -> decltype(y + 2) { return y + 1; }',
     'cpp.no-matching-member'),
    ('template <class T, int N> int f(T (&a)[N + 1]) { return N; } int g() { int a[4]; return f<int, 2>(a); }',
     'cpp.no-viable-overload'),
    ('template <class T> void f(char (*)[sizeof(T)]) {} template <class U> void f(char (*)[sizeof(U)]) {}',
     'cpp.redefinition'),
    ('void f() { int i = 1; void g1(int = ([i] { return i; })()); }',
     'cpp.undeclared'),
    ('void f() { int i = 1; void g2(int = ([i] { return 0; })()); }',
     'cpp.undeclared'),
    ('void f() { int i = 1; void g3(int = ([=] { return i; })()); }',
     'cpp.invalid-lambda-capture'),
    ('void g(int = ([=] { return 0; })());',
     'cpp.invalid-lambda-capture'),
    ('struct S { int k; void f(int = [this] { return k; }()); };',
     'cpp.this-outside-member'),
    ('struct S { int k; void f(int = [=] { return 1; }()); };',
     'cpp.invalid-lambda-capture'),
    ('template <class T> int f(T a = [=] { return T(3); }()) { return a; } int g() { return f<int>(); }',
     'cpp.invalid-lambda-capture'),
    ('#include <functional>\nint f(std::function<int(int)> a = [](int v) { return v + k0; }); int k0;',
     'cpp.undeclared'),
    ('int f(int i) { return [] { return i; }(); }',
     'cpp.lambda-uncaptured'),
    ('struct S { int k; int f() { return [] { return k; }(); } };',
     'cpp.lambda-uncaptured'),
    ('void f() { int a() { return 3; } }',
     'cpp.invalid-function-definition'),
)
GAPS = (
    ('template <class T> T &&dv(); struct P { int a; const P *operator->() const { return this; } }; '
     'template <class T> auto r5(T) -> decltype(P{dv<T>()}->a) { return 1; } int f() { return r5(3); }',
     'cpp.unsupported.template-abi'),
    ('struct S { template <class T, class U> int f(T); }; template <class T, class U = long> int S::f(T t) '
     '{ return sizeof(U); } int g() { return S().f(3); }',
     'cpp.unsupported.template-default-arguments'),
    ('struct S { template <class T, class U = int> int f(T); }; template <class T, class U = int> int '
     'S::f(T t) { return sizeof(U); }',
     'cpp.unsupported.template-default-arguments'),
    ('namespace n { template <class T> struct Q { typedef T type; }; template <class T> void f(typename '
     'Q<T>::type *, T); } template <class T> void n::f(typename n::Q<T>::type *, T) {} void g() { '
     'n::f<int>(nullptr, 1); }',
     'cpp.unsupported.namespace-templates'),
    ('template <int N, class T> int f(T (&a)[N * 2]) { return N; } int g() { int a[4]; return f(a); }',
     'cpp.unsupported.non-type-template-deduction'),
    ('template <class T> int f(T x, char (*)[sizeof(x)] = 0) { return 1; }',
     'cpp.unsupported.sizeof-types'),
    ('int f(char (*[])[2]) { return 1; } int g() { char (*a[3])[2]; return f(a); }',
     'cpp.unsupported.arrays-or-lambdas'),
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
