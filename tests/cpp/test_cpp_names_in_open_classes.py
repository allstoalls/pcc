"""Members that a class names while its own definition is being read.

N4659 [class.mem]/6, [basic.scope.class], [temp.inst]/2, [temp.friend], [expr.const].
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
    ('nothrow-deletion', 7113, r'''
#include <new>
#include <cstdlib>
static int log_ = 0, count_ = 0;
struct S {
  int k;
  S() {
    if (++count_ == 3) throw 7;
  }
  ~S() { log_ = log_ * 10 + 1; }
};
int cpp_test_entry() {
  int r = 0;
  try {
    S *p = new (std::nothrow) S[4];
    r = p != nullptr;
  } catch (int e) { r = e; }
  void *q = ::operator new[](16, std::nothrow);
  ::operator delete[](q, std::nothrow);
  void *z = ::operator new(16, std::nothrow);
  ::operator delete(z, std::nothrow);
  return r * 1000 + log_ * 10 + count_;
}
'''),
)
VALID = (
    'template <class P> struct N { using T = typename P::t; constexpr static int size(const int n) { '
    'return sizeof(T) * n + 8; } constexpr static int slots(const int b, const int e) { return b == e ? b '
    ': size((b + e) / 2 + 1) > P::k ? slots(b, (b + e) / 2) : slots((b + e) / 2 + 1, e); } constexpr '
    'static int kT = slots(0, P::k); constexpr static int kS = kT >= 4 ? kT : 4; using A = int[kS]; A a; '
    '}; struct Q { using t = int; static constexpr int k = 256; }; static_assert(N<Q>::kS == 62, ""); '
    'static_assert(sizeof(N<Q>) == 248, ""); int f() { return N<Q>::kS; }',
    'template <class P> struct N { constexpr static int slots(const int b, const int e) { return b == e ? '
    'b : slots(b + 1, e); } constexpr static int kT = slots(0, P::k); constexpr static int kS = kT >= 4 ? '
    'kT : 4; using A = int[kS]; A a; }; struct Q { static constexpr int k = 25; }; int f() { return '
    'N<Q>::kS + sizeof(N<Q>); }',
    'template <class P> struct N { constexpr static int one(const int b) { return b + 1; } constexpr '
    'static int slots(const int b, const int e) { return b == e ? b : one(b); } constexpr static int kT = '
    'slots(0, P::k); using A = int[kT]; A a; }; struct Q { static constexpr int k = 25; }; int f() { '
    'return N<Q>::kT + sizeof(N<Q>); }',
    'template <class T, int... I> struct L { constexpr L(int n) : n(n) {} constexpr int size() const { '
    'return n * sizeof(T); } int n; }; template <class P> struct N { using l = L<typename P::t, 1>; '
    'constexpr static int size(int n) { return l(n).size(); } constexpr static int slots(const int b, '
    'const int e) { return b == e ? b : size((b + e) / 2 + 1) > P::k ? slots(b, (b + e) / 2) : slots((b + '
    'e) / 2 + 1, e); } constexpr static int kT = slots(0, P::k); constexpr static int kS = kT >= 4 ? kT : '
    '4; using M = L<typename P::t, kS>; M a{3}; }; struct Q { using t = int; static constexpr int k = 256; '
    '}; static_assert(N<Q>::kS == 64, ""); int f() { return sizeof(N<Q>); }',
    'template <class P> struct N { constexpr static int slots(const int b, const int e) { return b == e ? '
    'b : slots(b + 1, e); } enum { E = P::k }; constexpr static int kT = slots(0, E); constexpr static int '
    'kS = kT >= 4 ? kT : 4; int a[kS]; }; struct Q { static constexpr int k = 25; }; int f() { return '
    'N<Q>::kS + sizeof(N<Q>); }',
    'template <int I> struct G { static constexpr int v = I; }; template <class P> struct N { constexpr '
    'static int slots(const int b, const int e) { return b == e ? b : slots(b + 1, e); } constexpr static '
    'int kT = slots(0, P::k); constexpr static int kS = kT >= 4 ? kT : 4; using g = G<kS>; static '
    'constexpr int o = g::v; g x; }; struct Q { static constexpr int k = 25; }; int f() { return N<Q>::o + '
    'sizeof(N<Q>); }',
    'template <class T> struct N { constexpr static int one(T b) { return b + 1; } constexpr static int k '
    '= one(3); int a[k]; }; int f() { return sizeof(N<int>); }',
    'template <class T> struct N { template <class U> constexpr static int one(U b) { return b + '
    'sizeof(T); } constexpr static int k = one(3); int a[k]; }; static_assert(sizeof(N<int>) == 28, ""); '
    'int f() { return sizeof(N<int>); }',
    'template <class T> struct N { struct I { constexpr I(int a) : a(a) {} constexpr int get() const { '
    'return a + sizeof(T); } int a; }; constexpr static int k = I(3).get(); int a[k]; }; '
    'static_assert(sizeof(N<int>) == 28, ""); int f() { return sizeof(N<int>); }',
    'struct O { template <class T> struct N { constexpr static int one(T b) { return b + 1; } constexpr '
    'static int k = one(3); int a[k]; }; int m; }; static_assert(sizeof(O::N<int>) == 16, ""); int f() { '
    'return sizeof(O::N<int>); }',
    'template <class T> struct N { constexpr static int one(T b) { return b + 1; } struct I { constexpr '
    'static int two(T b) { return one(b) * 2; } int a[two(3)]; }; I i; }; static_assert(sizeof(N<int>) == '
    '32, ""); int f() { return sizeof(N<int>); }',
    'template <class T> struct N { constexpr static bool ok() { return sizeof(T) > 2; } template <bool B = '
    'ok(), int = B ? 1 : 0> void g() {} static_assert(ok(), "small"); int a; }; int f() { N<int> n; n.g(); '
    'return sizeof(n); }',
    'template <class T> struct N { constexpr static int ok() { return sizeof(T); } enum { E = ok() }; int '
    'b : ok(); alignas(ok()) char c; }; static_assert(N<int>::E == 4 && sizeof(N<int>) == 8, ""); int f() '
    '{ return N<int>::E; }',
    'template <class T> struct N { constexpr static int ok() { return sizeof(T); } constexpr static int '
    'up(int n) { return n ? ok() + up(n - 1) : 0; } constexpr static int k = up(3); constexpr static int '
    'z[2] = {ok(), up(2)}; int a[k + z[1]]; }; static_assert(sizeof(N<int>) == 80, ""); int f() { return '
    'sizeof(N<int>); }',
    'template <class T> struct B { constexpr static int ok() { return sizeof(T); } }; template <class T> '
    'struct N : B<T> { using B<T>::ok; int a[ok()]; int b[B<T>::ok()]; }; static_assert(sizeof(N<int>) == '
    '32, ""); int f() { return sizeof(N<int>); }',
    'template <class T> struct N { constexpr static auto ok() { return sizeof(T); } int a[ok()]; }; '
    'static_assert(sizeof(N<int>) == 16, ""); int f() { return sizeof(N<int>); }',
    'template <class T> struct N { template <class U> int f(U u); T t; }; template <class P> template '
    '<class V> int N<P>::f(V u) { P x = 3; return sizeof(P) + sizeof(V) + int(x); } '
    'static_assert(sizeof(N<int>) == 4, ""); int f() { N<char> n; return n.f(2); }',
    'template <class T> struct N { template <class U> int f(U u); T t; }; template <class T> template '
    '<class V> int N<T>::f(V u) { T x = 3; return sizeof(T) + sizeof(V) + int(x); } int f() { N<char> n; '
    'return n.f(2); }',
    'template <class T> struct N { template <class... U> int f(U &&... u); T t; }; template <class P> '
    'template <class... Args> int N<P>::f(Args &&... u) { P x = 3; return sizeof(P) + sizeof...(Args) + '
    'int(x); } int f() { N<char> n; return n.f(2, 3); }',
    'template <class T> struct N { template <class U> int f(U u); T t; }; template <class U> template '
    '<class T> int N<U>::f(T u) { U x = 3; return sizeof(U) + sizeof(T) * 10 + int(x); } int f() { N<char> '
    'n; return n.f(2); }',
    'template <class T, class S> struct N { template <class U> int f(U u); T t; S s; }; template <class S, '
    'class T> template <class U> int N<S, T>::f(U u) { S x = 3; T y = 4; return sizeof(S) + sizeof(T) * 10 '
    '+ int(x) + int(y); } int f() { N<char, int> n; return n.f(2); }',
    'template <class T, int I> struct N { template <class U, int J> int f(U u); T t; }; template <class A, '
    'int B> template <class U, int I> int N<A, B>::f(U u) { return B * 100 + I + sizeof(A); } int f() { '
    'N<char, 3> n; return n.f<int, 5>(2); }',
    'template <class T> struct N { template <class U> static T f(U u); template <class U> N(U u); T t; }; '
    'template <class P> template <class V> P N<P>::f(V u) { return P(u); } template <class P> template '
    '<class V> N<P>::N(V v) : t(P(v)) {} int f() { N<char> n(3); return n.f(2) + n.t; }',
    'template <class T> struct N { template <class U> bool operator==(const N<U> &o) const; template '
    '<class U> N &operator=(const N<U> &o); T t; }; template <class P> template <class V> bool '
    'N<P>::operator==(const N<V> &o) const { return t == P(o.t); } template <class P> template <class V> '
    'N<P> &N<P>::operator=(const N<V> &o) { t = P(o.t); return *this; } int f() { N<char> a{1}; N<int> '
    'b{2}; a = b; return a == b; }',
    'template <class T> struct N { struct I; template <class U> I f(U u); T t; }; template <class T> '
    'struct N<T>::I { T t; }; template <class P> template <class V> typename N<P>::I N<P>::f(V u) { return '
    'I{P(u)}; } int f() { N<char> n; return n.f(2).t; }',
    'template <class T> struct N { template <class U> int f(U u); T V; }; template <class P> template '
    '<class V> int N<P>::f(V u) { V x = 3; return sizeof(x); } int f() { N<char> n; return n.f(2); }',
    'template <class T> struct N { template <class U> int f(U u); int g() { return f(3); } }; int k = '
    'N<char>().g(); template <class P> template <class V> int N<P>::f(V u) { return sizeof(P) + u; } int '
    'f() { return k; }',
    'template <class... T> struct N { template <class U> int f(U u); }; template <class... P> template '
    '<class V> int N<P...>::f(V u) { return sizeof...(P) + u; } int f() { return N<int, char>().f(3); }',
    'template <class T> struct N { template <class U> auto f(U u) -> decltype(u + T()); }; template <class '
    'P> template <class V> auto N<P>::f(V u) -> decltype(u + P()) { return u + P(4); } int f() { return '
    'N<int>().f(3); }',
    'template <class T> struct N { template <class U> int f(U u); template <class U> int f(U *u); }; '
    'template <class P> template <class V> int N<P>::f(V u) { return 1; } template <class P> template '
    '<class V> int N<P>::f(V *u) { return 2; } int f() { int k; return N<int>().f(3) * 10 + N<int>().f(&k); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C : B<A> '
    '{ template <class K> using key = typename B<A>::template key<K>; template <class K = int> int f(const '
    'key<K> &k) { return sizeof(k); } }; int f() { return C<char>().f(3); }',
    'template <bool B> struct KA { template <class K, class D> using type = D; }; template <> struct '
    'KA<true> { template <class K, class D> using type = K; }; template <class P> struct C { template '
    '<class K> using key_arg = typename KA<P::t>::template type<K, int>; }; template <class T> struct D : '
    'T { using S = D; using super = T; using par = typename T::P; template <class K> using key_arg = '
    'typename super::template key_arg<K>; template <class K = int> int f(const key_arg<K> &k) { return '
    'sizeof(k); } }; struct Q { static constexpr bool t = false; }; struct E : C<Q> { using P = Q; }; int '
    'f() { return D<E>().f(3); }',
    'template <class T> struct N { template <class U> int f(U u); T t; }; template <class T> struct M { '
    'template <class T1> int f(T1 u); }; template <class T1> template <class T> int M<T1>::f(T u) { return '
    'sizeof(T1) * 10 + sizeof(T); } int f() { return M<char>().f(2); }',
    'template <class T> struct N { template <int J, class U> int f(U u); }; template <class U> template '
    '<int T, class V> int N<U>::f(V u) { return sizeof(U) + T + u; } int f() { return N<char>().f<4>(2); }',
    'template <class T> struct N { template <class U, class V = T> V f(U u); }; template <class U> '
    'template <class T, class V> V N<U>::f(T u) { V r = u; return r; } int f() { return N<char>().f(2) + '
    'sizeof(N<char>().f(2)); }',
    'template <class T> struct N { template <class U, class V = T> V f(U u); }; template <class P> '
    'template <class T, class P2> P2 N<P>::f(T u) { struct L { P p; T t; } l = {P(1), u}; auto g = [&](P '
    'x) { return x + l.t; }; return g(l.p); } int f() { return N<char>().f(2); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C : B<A> '
    '{ template <class K> using key2 = typename B<A>::template key<K>; key2<int> k; }; int f() { return '
    'sizeof(C<char>); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C { '
    'template <class K> using key = typename B<A>::template key<K>; key<int> k; }; int f() { return '
    'sizeof(C<char>); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C { '
    'using S = B<A>; template <class K> using key2 = typename S::template key<K>; key2<int> k; }; int f() '
    '{ return sizeof(C<char>); }',
    'template <class A> struct B { template <class K> struct key { K k; }; }; template <class A> struct C '
    '{ template <class K> using key2 = typename B<A>::template key<K>; key2<int> k; }; int f() { return '
    'sizeof(C<char>); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A, class K> using '
    'key2 = typename B<A>::template key<K>; int f() { return sizeof(key2<char, int>); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C { '
    'template <class K> using key2 = typename B<A>::template key<K> *; key2<int> k; }; int f() { return '
    'sizeof(C<char>); }',
    'template <class A> struct B { template <class K> using key = K; }; template <class A> struct C { '
    'template <class K = int> int f(const typename B<A>::template key<K> &k) { return sizeof(k); } }; int '
    'f() { return C<char>().f(3); }',
    'struct B { template <class K> using key = K; }; template <class A> struct C { template <class K> '
    'using key2 = typename B::template key<K>; key2<int> k; }; int f() { return sizeof(C<char>); }',
    'struct S { int f(); char g(int) const; }; static_assert(sizeof(S().g(2)) == 1, ""); '
    'static_assert(sizeof(S().f()) == 4, ""); int f() { return 0; }',
    'template <class T> struct S { T f(); int k; }; static_assert(sizeof(S<char>().f()) == 1 && '
    'sizeof(S<char>().k) == 4 && sizeof(S<char>{}.k) == 4, ""); int f() { return 0; }',
    'struct S { int k; }; int f() { return sizeof(S(*)()) + sizeof(S(*)(int)); }',
    'struct S { char k; int f(int); }; static_assert(sizeof(decltype(S().f(2))) == 4, ""); template <class '
    'T> int g() { return sizeof(T().f(2)) + sizeof(T().k); } int f() { return g<S>(); }',
    'struct S { S(int); S(const S *); char k; }; int f(int *p) { const S *s = nullptr; return '
    'sizeof(S(*p)) + sizeof(S(*p).k) + sizeof(S(&*s)) + sizeof(int(*p)); }',
    'struct S { char k; }; int f() { return sizeof(S(&)[2]) + sizeof(S(*)[2]) + sizeof(S(*const)(int)) + '
    'sizeof(int(S::*)()) + sizeof(int(S::*)(int) const); }',
    'struct S { S(int); char k; int operator()(int) const; }; int f() { return sizeof(S(1)(2)) + '
    'sizeof(S(1).k) + sizeof(S(int(3)).k); }',
    'struct S { int operator+(S); long operator-(); }; static_assert(sizeof(S() + S()) == 4 && '
    'sizeof(-S()) == 8, ""); int f() { return 0; }',
    'template <class T> using V = T; template <class A> struct B { template <class K> using key = K; }; '
    'template <class A> struct C { template <class K> using V = typename B<A>::template key<V<K>>; V<int> '
    'k; }; int f() { return sizeof(C<char>); }',
    'template <class S> struct It { using V = int; const S *s; typename S::D d; typename S::P p; }; '
    'template <class T> struct Tr { using V = typename T::V; }; template <class DD, class PP> struct Sp { '
    'using D = DD; using P = PP; using I = It<Sp>; using V = typename Tr<I>::V; D d; P p; V k; }; struct A '
    '{}; int g() { Sp<A, long> s; s.k = 3; return s.k; }',
    'template <class S> struct It { using V = int; const S *s; typename S::D d; }; template <class T, '
    'class = void> struct Tr0 {}; template <class T> using vt = void; template <class T> struct Tr0<T, '
    'vt<typename T::V>> { using V = typename T::V; }; template <class T> struct Tr : Tr0<T> {}; template '
    '<class DD> struct Sp { using D = DD; using I = It<Sp>; using V = typename Tr<I>::V; D d; V k; }; int '
    'g() { Sp<long> s; s.k = 3; return s.k; }',
    'template <class S> struct It { typename S::D d; }; struct Sp { using D = long; It<Sp> i; int k; }; '
    'int g() { Sp s; s.k = 3; return s.k + sizeof(Sp); }',
    'template <class S> struct It { typename S::D d; }; struct B { using D = long; }; struct Sp : B { '
    'It<Sp> i; int k; }; int g() { return sizeof(Sp); }',
    'template <class S, class = void> struct H { static const int v = 0; }; template <class S> struct H<S, '
    'decltype(void(sizeof(typename S::D)))> { static const int v = 1; }; struct Sp { static const int a = '
    'H<Sp>::v; using D = int; static const int b = H<Sp>::v; }; static_assert(Sp::a == 0 && Sp::b == 0, '
    '""); int g() { return 0; }',
    'template <class S> struct It { static const int n = S::k; int a[S::k]; }; struct Sp { static const '
    'int k = 3; It<Sp> i; }; int g() { return sizeof(Sp); }',
    'template <class S> struct It { typename S::template X<int> d; }; struct Sp { template <class T> '
    'struct X { T t[4]; }; It<Sp> i; }; int g() { return sizeof(Sp); }',
)
INVALID = (
    ('template <class T> struct N { constexpr static int k = one(3); constexpr static int one(const int b) '
     '{ return b + 1; } }; int f() { return N<int>::k; }',
     'cpp.undeclared'),
    ('template <class T> struct N { constexpr static int one(T b) { return sizeof(N); } constexpr static '
     'int k = one(3); int a[k]; }; int f() { return sizeof(N<int>); }',
     'cpp.incomplete-class'),
    ('template <class T> struct N { constexpr int one(T b) const { return b + 1; } int a[N().one(3)]; }; '
     'int f() { return sizeof(N<int>); }',
     'cpp.incomplete-class'),
    ('template <class T> struct N { constexpr static bool ok() { return sizeof(T) > 2; } '
     'static_assert(ok(), "small"); int a; }; int f() { N<char> n; return sizeof(n); }',
     'cpp.static-assertion-failed'),
    ('template <class T> struct N { static int s; constexpr static int ok() { return s; } int a[ok()]; }; '
     'int f() { return sizeof(N<int>); }',
     'cpp.nonconstant-array-bound'),
    ('template <class T> struct N { template <class U> int f(U u); }; template <class P> template <class '
     'V, class W> int N<P>::f(V u) { return sizeof(P) + u; } int f() { return N<int>().f(3); }',
     'cpp.no-matching-member'),
    ('struct S { int k; }; static_assert(sizeof(int(3) + 1L) == 8 && alignof(int()) == 4, ""); int f() { '
     'return 0; }',
     'cpp.invalid-alignof'),
    ('struct S { int k; }; int f() { return sizeof(S()); }',
     'cpp.invalid-sizeof'),
    ('struct S { int k; }; int f() { return sizeof S().k + sizeof(S().k) + sizeof(S()).k; }',
     'cpp.invalid-sizeof'),
    ('int f() { return sizeof(int()); }',
     'cpp.invalid-sizeof'),
    ('int f() { return sizeof(int(int)); }',
     'cpp.invalid-sizeof'),
    ('struct S { int k; }; int f() { return sizeof(S() -> k); }',
     'cpp.invalid-member-access'),
    ('template <class S> struct It { using V = int; const S *s; typename S::D d; }; template <class T> '
     'struct Tr { using V = typename T::V; }; template <class DD> struct Sp { using I = It<Sp>; using V = '
     'typename Tr<I>::V; using D = DD; D d; V k; }; int g() { Sp<long> s; s.k = 3; return s.k; }',
     'cpp.no-member'),
    ('template <class S> struct It { typename S::D d; }; struct Sp { It<Sp> i; using D = long; int k; }; '
     'int g() { Sp s; s.k = 3; return s.k + sizeof(Sp); }',
     'cpp.no-member'),
    ('template <class S> struct It { S s; typename S::D d; }; struct Sp { using D = long; It<Sp> i; int k; '
     '}; int g() { return 0; }',
     'cpp.incomplete-class'),
    ('template <class S> struct It { typename S::D d; }; class Sp { using D = long; It<Sp> i; }; int g() { '
     'return sizeof(Sp); }',
     'cpp.member-access'),
)
GAPS = (
    ('struct N { constexpr static int one(const int b) { return b + 1; } constexpr static int k = one(3); '
     '}; int f() { return N::k; }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct N; template <> struct N<int> { constexpr static int one(const int b) { '
     'return b + 1; } constexpr static int k = one(3); }; int f() { return N<int>::k; }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct N { constexpr static int one(T b); constexpr static int k = one(3); int '
     'a[k]; }; template <class T> constexpr int N<T>::one(T b) { return b + 1; } int f() { return '
     'sizeof(N<int>); }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct N { constexpr static int one(T b); constexpr static int k = one(3); int '
     'a[k]; }; int f() { return sizeof(N<int>); }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct N { static int one(T b) { return b + 1; } constexpr static int k = one(3); '
     'int a[k]; }; int f() { return sizeof(N<int>); }',
     'cpp.unsupported.static-data-members'),
    ('struct O { template <class T> struct N { constexpr static int one(T b) { return b + 1; } constexpr '
     'static int k = one(3); int a[k]; }; N<int> m; }; static_assert(sizeof(O) == 16, ""); int f() { '
     'return sizeof(O); }',
     'cpp.unsupported.static-data-members'),
    ('template <class T> struct N { using P = T *; template <class U> int f(U u); }; template <class P> '
     'template <class V> int N<P>::f(V u) { return sizeof(P); } int f() { N<char> n; return n.f(2); }',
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
