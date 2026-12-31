"""Explicit instantiations and specializations, their access and their choice of a template.

N4659 [temp.explicit], [temp.expl.spec], [temp.func.order].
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
    ('private-names-and-operators', 3454541, r'''
class C {
  enum K { a, b, c };
  typedef int Priv;
  struct In {
    int v;
  };
  template <K k>
  int pick(int);

 public:
  int all(int v) { return pick<a>(v) * 100 + pick<b>(v) * 10 + pick<c>(v); }
  template <class T>
  int twice(T t);
  C &operator<<(int v) { return operator<< <int>(v); }
  template <class T>
  C &operator<<(const T &v) {
    total += v;
    return *this;
  }
  template <int N>
  C &operator<<(const char (&s)[N]) {
    total += N * 100;
    return *this;
  }
  int total = 0;
};
template <C::K k>
int C::pick(int v) {
  return v + k;
}
template <class T>
int C::twice(T t) {
  return sizeof(T) + t.v * 2;
}
template int C::pick<C::K::a>(int);
template int C::pick<C::b>(int);
template int C::twice(C::In);
extern template C &C::operator<<(const long &v);
template <>
C &C::operator<< <short>(const short &v) {
  total -= v;
  return *this;
}
template <class T>
struct Name {
  static constexpr int value = 1;
};
template <>
struct Name<C::Priv> {
  static constexpr int value = 20;
};
template <>
struct Name<C::In> {
  static constexpr int value = 300;
};
template <class T>
struct Name<T C::*> {
  static constexpr int value = Name<T>::value + 5;
};
template <class T>
int size(T *) {
  return Name<T>::value;
}
template <>
int size<char>(char *) {
  return 4000;
}
int cpp_test_entry() {
  C c;
  short s = 7;
  long l = 9;
  c << 5 << s << "abc" << 'a';
  return c.all(3) * 10000 + c.total + Name<int>::value + Name<int C::*>::value + size((char *)nullptr) + size(&s);
}
'''),
    ('named-operator-templates', 13901746, r'''
struct Out {
  long total;
  Out() : total(0) {}
  Out &operator<<(char v) { return operator<< <char>(v); }
  Out &operator<<(int v) { return this->operator<< <int>(v); }
  template <class T>
  Out &operator<<(const T &v) {
    total = total * 31 + sizeof(T) * 100 + v;
    return *this;
  }
  template <class T>
  bool operator<(T v) const {
    return total < v;
  }
  bool less(int v) const { return operator< <long>(v); }
  template <int N>
  int operator()(int v) const {
    return v * N;
  }
  int twice(int v) const { return operator()<2>(v) + this->operator()<3>(v); }
  Out operator+(const Out &o) const {
    Out r;
    r.total = total + o.total;
    return r;
  }
};
int apply(Out (Out::*f)(const Out &) const, const Out &a, const Out &b) { return (a.*f)(b).total; }
namespace n {
struct P {
  int x;
};
P operator-(P a, P b) {
  P r = {a.x - b.x};
  return r;
}
template <class T>
P operator*(P a, T b) {
  P r = {(int)(a.x * b)};
  return r;
}
int use(P a, P b) {
  P (*f)(P, P) = operator-;
  P (*g)(P, P) = &operator-;
  P (*h)(P, long) = operator* <long>;
  return f(a, b).x * 100 + g(b, a).x + h(a, 3L).x + operator-(a, b).x + operator* <short>(a, 5).x;
}
} // namespace n
template <class T>
int apply(T a, T b, T (*f)(T, T)) {
  return f(a, b).x;
}
int cpp_test_entry() {
  Out o;
  o << 'a' << 5;
  o << 2.5;
  o << 7L;
  Out p;
  p.total = 40;
  long r = o.total % 1000003;
  r = r * 7 + p.less(41) + p.less(40) * 2 + p.twice(4) + apply(&Out::operator+, p, p);
  n::P a = {9}, b = {4};
  r = r * 7 + n::use(a, b) + apply(a, b, n::operator-) + apply(b, a, &n::operator-);
  return (int)(r % 2147483647);
}
'''),
)
VALID = (
    'template <class T> constexpr int conv() { return sizeof(T); } template <int... C> struct Spec { int '
    'n; }; template <class... A> using F = Spec<conv<A>()...>; template <class... A> int fmt(const F<A...> '
    '&f, const A &...a) { return f.n + sizeof...(A); } int g() { Spec<4, 8> s = {3}; return fmt(s, 1, 2L); }',
    'template <class T> constexpr int conv() { return sizeof(T); } template <int C> struct Spec { int n; '
    '}; template <class A> using F = Spec<conv<A>()>; template <class A> int fmt(const F<A> &f, const A '
    '&a) { return f.n; } int g() { Spec<4> s = {3}; return fmt(s, 1); }',
    'template <class T> constexpr int conv() { return sizeof(T); } template <int C> struct Spec { int n; '
    '}; template <class A> int fmt(const Spec<conv<A>()> &f, const A &a) { return f.n; } int g() { Spec<4> '
    's = {3}; return fmt(s, 1); }',
    'template <class T> constexpr int conv() { return sizeof(T); } template <int... C> struct Spec { int '
    'n; }; template <class... A> int fmt(const Spec<conv<A>()...> &f, const A &...a) { return f.n + '
    'sizeof...(A); } int g() { Spec<4, 8> s = {3}; return fmt(s, 1, 2L); }',
    'struct M { template <class T> M &operator<<(const T &v) { return *this; } int k; }; template <> M '
    '&M::operator<< <const char *>(const char *const &v); inline int g(M &m) { m << "a"; const char *p = '
    '"b"; m << p; return m.k; } template <> M &M::operator<< <const char *>(const char *const &v) { k = 5; '
    'return *this; }',
    'struct M { template <class T> bool operator()(T v) const { return v; } }; template <> bool '
    'M::operator()<int>(int v) const { return !v; } bool f() { return M()(0) && !M()(0L); }',
    'template <int... N> struct Spec { int n; }; template <int... N> using F = Spec<(N + 1)...>; template '
    '<int... N> int fmt(const F<N...> &f, Spec<N...>) { return f.n + sizeof...(N); } int g() { Spec<4, 8> '
    's = {3}; return fmt(s, Spec<3, 7>()); }',
    'template <class... A> struct Spec { int n; }; template <class... A> using F = Spec<A *...>; template '
    '<class... A> int fmt(const F<A...> &f) { return f.n + sizeof...(A); } int g() { Spec<int *, long *> s '
    '= {3}; return fmt(s); }',
    'class C { enum K { a, b }; typedef int Priv; public: template <K k> int f(int); template <class T> '
    'int g(T); }; template <C::K k> int C::f(int v) { return v + k; } template <class T> int C::g(T t) { '
    'return t; } extern template int C::f<C::K::a>(int); template int C::g<C::Priv>(C::Priv); template int '
    'C::f<C::b>(int);',
    'class C { typedef int Priv; class In { }; }; template <class T> struct W { int v; }; template struct '
    'W<C::Priv>; extern template struct W<C::In>; template <class T> T *h(T *p) { return p; } template '
    'C::In *h<C::In>(C::In *);',
    'class C { typedef int Priv; class In { }; }; template <class T> struct W { int v; }; template <> '
    'struct W<C::Priv> { long k; };',
    'class C { typedef int Priv; class In { }; }; template <class T> int h(T *p) { return 1; } template <> '
    'int h<C::In>(C::In *p) { return 2; }',
    'class C { typedef int Priv; }; template <class T> struct W { int f(); }; template <class T> int '
    'W<T>::f() { return 1; } template <> int W<C::Priv>::f() { return 2; }',
    'template <class T> class C { public: enum K { a, b }; private: enum L { c }; template <L k> int f(); '
    '}; template <class T> template <typename C<T>::L k> int C<T>::f() { return k; } int g() { return 1; }',
    'class D { enum K { a }; friend class C; }; class C { template <D::K k> int f(); }; template <D::K k> '
    'int C::f() { return k; }',
    'class C { enum K { a, b }; template <K k> friend int f(); }; template <C::K k> int f() { return k; }',
    'class C { enum K { a, b }; public: template <K k = a> int f(); int g() { return f<b>(); } }; template '
    '<C::K k> int C::f() { return k; } int h(C c) { return c.f() + c.g(); }',
    'class C { class In { enum K { a }; template <K k> int f(); }; }; template <C::In::K k> int C::In::f() '
    '{ return k; }',
    'class C { enum K { a, b }; template <K k> C(int, char (*)[2]); }; template <C::K k> C::C(int, char '
    '(*p)[2]) { }',
    'template <class T> int f(T &&x) { return sizeof(x); } template int f(int &&); template int f(const '
    'int &x); template int f(int &x); int g() { return f(3); }',
    'template <class T> int f(T &&x) { return sizeof(x); } template int f<const int &>(const int &x);',
    'struct C { template <class T> int f(T &&x) { return sizeof(x); } }; template int C::f(int &&); '
    'template int C::f(const int &x);',
    'template <class T> int f(T &&x) { return 1; } template <> int f(int &) { return 2; } int g() { int i '
    '= 1; return f(i) * 10 + f(3); }',
    'template <class T> int f(T &&x) { return 1; } template <class T> int f(T &x) { return 2; } template '
    'int f(int &);',
    'template <class T> int f(const T &x) { return 1; } template <class T> int f(T &x) { return 2; } '
    'template int f(const int &);',
    'template <class T> int f(T x) { return 1; } template <class T> int f(T *x) { return 2; } template int '
    'f(int *); int g() { return f((int *)0); }',
    'template <class T> int f(T x) { return 1; } template <class T> int f(T *x) { return 2; } template <> '
    'int f(int *) { return 3; } int g() { return f((int *)0) * 100 + f((char *)0) * 10 + f(1); }',
    'template <class T> int f(T &&x) { return 1; } int g() { int (*p)(int &) = f; int (*q)(int &&) = f; '
    'int (*r)(const int &) = f; int i = 0; return p(i) + q(3) + r(4); }',
    'template <class T> int f(T x) { return 1; } template <class T> int f(T *x) { return 2; } int g() { '
    'int (*p)(int *) = f; return p(0); }',
    'template <class T> int f(T x) { return 1; } template <class U, class T> int f(T x) { return 2; } '
    'template int f(int);',
    'struct C { template <class T> int f(T) { return 1; } template <class T> int f(T *) { return 2; } }; '
    'template int C::f(int *); template <> int C::f(char *) { return 3; } int g() { char c; return C().f(&c); }',
    'template <class T> struct F { typedef int type; }; template <> struct F<char *> { typedef long type; '
    '}; F<char *>::type x; template <class T> struct F<T *> { typedef char type; }; '
    'static_assert(sizeof(F<int *>::type) == 1);',
    'template <class T> struct F { typedef int type; }; template <> struct F<char *> { typedef long type; '
    '}; template <class T> struct F<T *> { typedef char type; }; static_assert(sizeof(F<int *>::type) == 1 '
    '&& sizeof(F<char *>::type) == 8);',
    'template <class T> struct F { typedef int type; }; template <> struct F<char *> { int v; }; F<char *> '
    'x; template <class T> struct F<const T *> { typedef char type; }; template <class T> struct F<T *> { '
    'typedef char type; };',
    'template <class T> struct F { typedef int type; }; template <> struct F<char *>; template <class T> '
    'struct F<T *> { typedef char type; }; template <> struct F<char *> { int v; }; int g() { return '
    'F<char *>().v; }',
    'template <class T> struct F { typedef int type; }; F<char *> *p; template <class T> struct F<T *> { '
    'typedef char type; }; F<char *>::type x; static_assert(sizeof(x) == 1);',
    'template <class T> struct P { T v; }; template <class T> struct P<T &&>; int g() { P<int> p{3}; '
    'return p.v; }',
    'template <class T> struct P { T *v; }; template <class T> struct P<T &&>; int g() { P<int &&> *p; '
    'return sizeof(p); }',
    'template <class T> struct P { T *v; }; template <class T> struct P<T *>; template <class T> struct '
    'P<T *> { T a[4]; }; int g() { static_assert(sizeof(P<int *>) == 16, ""); return 0; }',
    'template <class T> struct P { T *v; }; template <class T> struct P<T *>; template <class T> struct '
    'P<T *>; template <class T> struct P<T *> { T a[4]; }; template <class T> struct P<T *>; int g() { '
    'static_assert(sizeof(P<int *>) == 16, ""); return 0; }',
    'template <class T> struct P { T *v; }; template <class T> struct P<T *>; P<int *> *q; template <class '
    'T> struct P<T *> { T a[4]; }; int g() { return sizeof(*q); }',
    'template <class T> struct P { T *v; }; template <> struct P<char *>; int g() { P<int *> p; return '
    'sizeof(p); }',
    'template <class T> struct P { T *v; }; template <> struct P<char *>; template <> struct P<char *> { '
    'int a[5]; }; int g() { P<char *> p; static_assert(sizeof(p) == 20, ""); return 0; }',
    'template <class T> struct P { T *v; }; template <> struct P<char *>; P<char *> *f(); template <> '
    'struct P<char *> { int a[5]; }; int g() { return sizeof(*f()); }',
    'template <class T> struct P { T *v; }; template <> struct P<char *> { int a[5]; }; template <> struct '
    'P<char *>; int g() { P<char *> p; static_assert(sizeof(p) == 20, ""); return 0; }',
    'template <class T> struct P; template <> struct P<int>; template <class T> struct P { T v; }; int g() '
    '{ return sizeof(P<char>); }',
    'template <class... T> struct P { int v; }; template <class T, class... U> struct P<T *, U...>; int '
    'g() { P<int, char *> p; return sizeof(p); }',
    'template <class... T> struct P { int v; }; template <class T, class... U> struct P<T *, U...>; '
    'template <class T, class... U> struct P<T *, U...> { char c[7]; }; int g() { P<int *, char *> p; '
    'static_assert(sizeof(p) == 7, ""); return 0; }',
    'template <class T, int N> struct P { int v; }; template <class T> struct P<T, 0>; template <class T> '
    'struct P<T, 0> { char c; }; int g() { static_assert(sizeof(P<int, 0>) == 1 && sizeof(P<int, 1>) == 4, '
    '""); return 0; }',
    'struct O { template <class T> struct P { T *v; }; template <class T> struct P<T &>; }; int g() { '
    'return sizeof(O::P<int>); }',
    'template <class T> struct P { T *v; }; template <class T> struct P<T &&>; template <class T, class = '
    'void> struct C { static const int n = 0; }; template <class T> struct C<T, '
    'decltype(void(sizeof(P<T>)))> { static const int n = 1; }; static_assert(C<int>::n == 1 && C<int '
    '&&>::n == 0, "");',
    'template <class T> struct P { static const bool b = true; }; template <class T> void f(P<T> p, char '
    '(*)[P<T>::b ? 1 : 2] = 0) {} void g() { f(P<int>()); }',
    'template <class T> struct P { static constexpr bool b = true; }; template <bool B, class T> struct E '
    '{ using type = T; }; template <class T> typename E<P<T>::b, int>::type f(P<T> p) { return 1; } int '
    'g() { return f(P<int>()); }',
    'template <class T> struct P { static constexpr bool b(int) { return true; } }; template <bool B, '
    'class T> struct E { using type = T; }; template <class T> typename E<P<T>::b(1), int>::type f(P<T> p) '
    '{ return 1; } int g() { return f(P<int>()); }',
    'template <class T> struct Q { static constexpr bool c = true; }; template <class T> struct P : Q<T> { '
    '}; template <bool B, class T> struct E { using type = T; }; template <class T> typename E<P<T>::c, '
    'int>::type f(P<T> p) { return 1; } int g() { return f(P<int>()); }',
    'template <class A, class B> struct V { using T = void; }; struct Pol { template <class F, class... X> '
    'static auto apply(F f, X... x) -> decltype(f(x...)); }; template <class K> struct R { template '
    '<class... A> int operator()(const A &...) const; }; template <class E, class P, class... Ts> struct D '
    '{ static constexpr bool v = false; }; template <class T> using vt = void; template <class P, class... '
    'Ts> struct D<vt<decltype(P::apply(R<int>(), Ts()...))>, P, Ts...> { static constexpr bool v = true; '
    '}; static_assert(D<void, Pol, int>::v, "");',
    'template <class A, class F> class O { public: using Arg = A; int m(); O(F f); int v; static int s; '
    'template <class U> int t(U); }; template <class A, class F> int O<A, F>::m() { return 1; } int g() { '
    "return O<int, char>('a').m(); }",
    'template <class A, class F> class O { public: using Arg = A; O(F f); int v; }; template <class A, '
    "class F> O<A, F>::O(F f) : v(f) { } int g() { return O<int, char>('a').v; }",
    'template <class A, class F> class O { public: using Promise = A; struct W { int k; }; Promise '
    'Make(Promise a); W w(); }; template <class A, class F> typename O<A, F>::Promise O<A, '
    'F>::Make(Promise a) { return a; } template <class A, class F> typename O<A, F>::W O<A, F>::w() { '
    'return W{4}; } int g() { return O<int, char>().Make(3) + O<int, char>().w().k; }',
    'class C { typedef int Priv; }; template <class T> const int V = 1; template <> const int V<C::Priv> = 3;',
)
INVALID = (
    ('class C { typedef int Priv; class In { }; }; template <class T> int h(T *p) { return 1; } int f() { '
     'return h<C::In>(nullptr); }',
     'cpp.member-access'),
    ('class C { enum K { a }; }; template <class T> int h(T p) { return sizeof(C::a); } template int '
     'h<C::K>(C::K);',
     'cpp.member-access'),
    ('class C { enum K { a, b }; }; template <C::K k> int f() { return k; }',
     'cpp.member-access'),
    ('class C { enum K { a, b }; }; template <C::K k> struct S { };',
     'cpp.member-access'),
    ('class C { enum K { a, b }; }; template <C::K k> constexpr int v = 1;',
     'cpp.member-access'),
    ('class D { enum K { a }; }; class C { template <int> int f(); }; template <D::K k> int C::f() { '
     'return k; }',
     'cpp.member-access'),
    ('class D { enum K { a }; }; class C { template <D::K k> int f() { return k; } };',
     'cpp.member-access'),
    ('class C { class In { template <class T> int f(T *t); int k; public: int g() { return f("a"); } }; '
     'public: int g() { In i; return i.g(); } }; template <class T> int C::In::f(T *t) { return t->k; } '
     'int h(C c) { return 1; }',
     'cpp.invalid-member-access'),
    ('template <class T> int f(T x) { return 1; } template <class T, class U = int> int f(T x) { return 2; '
     '} int g() { int (*p)(int *) = f; return p(0); }',
     'cpp.ambiguous-overload'),
    ('template <class T> int f(T, int *) { return 1; } template <class T> int f(int *, T) { return 2; } '
     'template int f(int *, int *);',
     'cpp.ambiguous-overload'),
    ('template <class T> struct A; template <class T> struct A<void(T &&)> { static const int v = 2; }; '
     'int g() { return A<void(int &)>::v; }',
     'cpp.incomplete-class'),
    ('template <class T> struct F { typedef int type; }; template <class T> struct F<T *> { typedef char '
     'type; }; F<char *>::type x; template <> struct F<char *> {};',
     'cpp.specialization-after-instantiation'),
    ('template <class T> struct P { T *v; }; template <class T> struct P<T &&>; int g() { P<int &&> p; '
     'return 0; }',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T *v; }; template <class T> struct P<T &&>; int g() { return '
     'sizeof(P<int &&>); }',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T *v; }; template <class T> struct P<T *> { T a[4]; }; template <class '
     'T> struct P<T *> { T a[4]; };',
     'cpp.redeclaration'),
    ('template <class T> struct P { T *v; }; template <> struct P<char *>; int g() { P<char *> p; return '
     'sizeof(p); }',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T *v; }; template <> struct P<char *> { int a[5]; }; template <> '
     'struct P<char *> { int a[5]; };',
     'cpp.redeclaration'),
    ('template <class T> struct P { T *v; }; P<char *> p; template <> struct P<char *>;',
     'cpp.specialization-after-instantiation'),
    ('template <class T> struct P; template <> struct P<int>; template <class T> struct P { T v; }; int '
     'g() { return sizeof(P<int>); }',
     'cpp.incomplete-class'),
    ('template <class... T> struct P { int v; }; template <class T, class... U> struct P<T *, U...>; int '
     'g() { P<int *, char *> p; return sizeof(p); }',
     'cpp.incomplete-class'),
    ('template <class T> struct P { T *v; }; template <class T> union P<T *>;',
     'cpp.class-key-mismatch'),
    ('template <class T> struct P { T *v; }; template <class T> struct P<T *>; template <class T> union '
     'P<T *> { T a; };',
     'cpp.class-key-mismatch'),
    ('struct O { template <class T> struct P { T *v; }; template <class T> struct P<T &>; }; int g() { '
     'return sizeof(O::P<int &>); }',
     'cpp.incomplete-class'),
)
GAPS = (
    ('class C { typedef int Priv; class In { }; }; template <class T> struct W { int v; }; template <class '
     'T> struct W<T *> { int k; }; template <> struct W<C::Priv *> { long k; }; template <class T> int '
     'W<T>::* m(); W<C::In> *p;',
     'cpp.unsupported.class-templates'),
    ('class C { enum K { a, b }; template <K k> C(int (*)[k]); }; template <C::K k> C::C(int (*p)[k]) { }',
     'cpp.unsupported.array-templates'),
    ('template <class T> struct P { T *v; }; template <class T> struct P<T>;',
     'cpp.unsupported.class-templates'),
    ('template <class A> struct C { template <class U> struct D { int f(U); }; }; template <class A> '
     'template <class U> int C<A>::D<U>::f(U u) { return u; } int g() { return C<int>::D<int>().f(3); }',
     'cpp.unsupported.templates'),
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
