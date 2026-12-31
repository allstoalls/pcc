"""Types that a dependent class names, in alias templates, bases and arguments.

N4659 [temp.alias], [temp.dep.type], [temp.arg.nontype].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'struct N { }; template <class F, class T, class Fn, Fn impl, class V = void> struct I; template '
    '<class Fn, Fn impl, class F, class T> void add(F *c, T &t) { I<F, T, Fn, impl>::Add(c, t); } template '
    '<class F, class T, void (F::Call::*impl)(typename T::e &)> struct I<F, T, void (F::Call::*)(typename '
    'T::e &), impl> { static void Add(F *, T &) {} }; struct M { typedef int e; }; struct Q { struct Call '
    '{ void f(int &); }; }; int g() { Q q; M m; add<decltype(&Q::Call::f), &Q::Call::f>(&q, m); return 1; }',
    'struct N { }; template <class F, class T, class Fn, Fn impl, class V = void> struct I; template '
    '<class Fn, Fn impl, class F, class T> void add(F *c, T &t) { I<F, T, Fn, impl>::Add(c, t); } template '
    '<class F, class T, const N *w> struct I<F, T, const N *, w> { static void Add(F *, T &) {} }; struct '
    'M { typedef int e; }; struct Q { struct Call { static const N f; }; }; int g() { Q q; M m; '
    'add<decltype(&Q::Call::f), &Q::Call::f>(&q, m); return 1; }',
    'template <class F, class T, class Fn, Fn impl, class V = void> struct I { static const int v = 0; }; '
    'template <class F, class T, void (F::Call::*impl)(typename T::e &, F *)> struct I<F, T, void '
    '(F::Call::*)(typename T::e &, F *), impl> { static const int v = 1; }; template <class F, class T, '
    'void (F::Call::*impl)(typename T::e &)> struct I<F, T, void (F::Call::*)(typename T::e &), impl> { '
    'static const int v = 2; }; template <class F, class T, int (F::Call::*impl)(T)> struct I<F, T, int '
    '(F::Call::*)(T), impl> { static const int v = 3; }; struct M { typedef int e; }; struct Q { struct '
    'Call { void a(int &); void b(int &, Q *); int c(M); void d(); }; }; static_assert(I<Q, M, '
    'decltype(&Q::Call::a), &Q::Call::a>::v == 2, ""); static_assert(I<Q, M, decltype(&Q::Call::b), '
    '&Q::Call::b>::v == 1, ""); static_assert(I<Q, M, decltype(&Q::Call::c), &Q::Call::c>::v == 3, ""); '
    'static_assert(I<Q, M, decltype(&Q::Call::d), &Q::Call::d>::v == 0, ""); int g() { return 1; }',
    'template <class... B> struct A : B... { template <class... X> explicit A(X &&... x); class S : public '
    'B::R... { public: explicit S(A *a) : B::R(static_cast<B *>(a))... {} }; }; int g() { return 1; }',
    'template <class T> struct H { struct R { explicit R(H *h) {} }; }; template <class T> struct W { '
    'typedef H<T> type; }; template <class... B> struct A : H<B>... { class S : public H<B>::R... { '
    'public: explicit S(A *a) : H<B>::R(static_cast<H<B> *>(a))... {} }; }; int g() { A<int, char> a; '
    'A<int, char>::S s(&a); return 1; }',
    'template <class T> struct X { explicit X(T *t) {} }; template <class T> struct H { using C = T; T *v; '
    'T *get() { return v; } }; template <class T> using CF = typename H<T>::C; template <class... B> '
    'struct A : H<B>... { class S : public X<CF<B>>... { public: explicit S(A *a) : '
    'X<CF<B>>(static_cast<H<B> *>(a)->get())... {} }; }; int g() { A<int, char> a; A<int, char>::S s(&a); '
    'return 1; }',
    'template <class T> struct RR { typedef T type; }; template <class T> struct RR<T &> { typedef T type; '
    '}; template <class T> struct X { explicit X(T *t) {} }; template <class T> struct H { using C = T; T '
    '*v; T *get() { return v; } }; template <class T> using CF = typename H<typename RR<T>::type>::C; '
    'template <class... B> struct A : H<typename RR<B>::type>... { class S : public X<CF<B>>... { public: '
    'explicit S(A *a) : X<CF<B>>(static_cast<H<typename RR<B>::type> *>(a)->get())... {} }; }; int g() { '
    'A<int, char &> a; A<int, char &>::S s(&a); return 1; }',
    'template <class T> struct RR { typedef T type; }; template <class T> struct RR<T &> { typedef T type; '
    '}; template <class T> struct H { explicit H(T &&t) {} }; template <class T> T &&fw(typename '
    'RR<T>::type &t) { return static_cast<T &&>(t); } template <class... B> struct A : H<typename '
    'RR<B>::type>... { explicit A(B &&... b) : H<typename RR<B>::type>(fw<B>(b))... {} }; int g() { A<int, '
    "char> a(1, 'a'); return 1; }",
    'template <class T> struct X { T v; X(T t) : v(t) {} }; template <class... B> struct A { struct L : '
    'public X<B>... { L(B... c) : X<B>(c)... {} int s() { return (X<B>::v + ... + 0); } }; static int '
    'm(B... b) { L l(b...); return l.s(); } struct K : L { using L::L; }; struct E : ::X<B>... { int z; }; '
    "}; int g() { return A<int, char>::m(1, 'a') + A<>::m() + sizeof(A<int>::K); }",
    'template <class F> struct W { F fn; struct Call { auto on(int &a, W *w) { return w->fn(a); } auto '
    'one() { return 1; } }; }; template <class Q, class Fn, Fn f> int run(Q q) { typename Q::Call c; int k '
    '= 3; return (c.*f)(k, &q); } int g() { auto l = [](int a) { return a + 1; }; W<decltype(l)> w{l}; '
    'auto p = &W<decltype(l)>::Call::one; return run<W<decltype(l)>, decltype(&W<decltype(l)>::Call::on), '
    '&W<decltype(l)>::Call::on>(w); }',
    'struct Z { struct V { int k; }; struct Call { int v; explicit Call(Z *z) : v(z->q) {} Call(int a) : '
    'v(a) {} }; int q = 5; }; template <class D> class W : public D::Call { public: explicit W(D *c) : '
    'D::Call(c) {} }; int f() { Z z; W<Z> w(&z); return w.v; }',
    'struct Z { struct Call { int v = 7; }; }; template <class D> class W : public D::Call { public: '
    'explicit W(D *) : D::Call() {} int k = 1; }; int f() { Z z; W<Z> w(&z); return w.v + w.k; }',
    'struct Z { template <class T> struct Call { T v; explicit Call(T t) : v(t) {} }; }; template <class '
    'D> class W : public D::template Call<int> { public: explicit W(int k) : D::template Call<int>(k) {} '
    '}; int f() { W<Z> w(3); return w.v; }',
    'template <class T> struct T1 { using V = T; }; template <class V, V k> struct Kn {}; template <class '
    'M, class C> struct Comp { static constexpr int v = 0; }; template <class M, typename M::V k> struct '
    'Comp<M, Kn<typename M::V, k>> { static constexpr int v = 10 + (int)k; }; static_assert(Comp<T1<int>, '
    'Kn<int, 3>>::v == 13, ""); static_assert(Comp<T1<int>, Kn<long, 3>>::v == 0, ""); int f() { return '
    "Comp<T1<char>, Kn<char, 'a'>>::v; }",
    'template <class T> struct Hdl { T t; }; template <class T, class M, M m, class = void> struct Ad { '
    'static constexpr int v = 0; }; template <class T, class R, class C, R (C::*m)(Hdl<T>)> struct Ad<T, R '
    '(C::*)(Hdl<T>), m, void> { static constexpr int v = 1; static int run(C *c, T t) { return '
    '(int)(c->*m)(Hdl<T>{t}); } }; struct Q { int g(Hdl<int> h) { return h.t + 1; } }; int f() { Q q; '
    'return Ad<int, int (Q::*)(Hdl<int>), &Q::g>::run(&q, 4); }',
    'template <class T> struct Hdl { T t; }; template <class T, class M, M m, class = void> struct Ad { '
    'static constexpr int v = 0; }; template <class T, class R, class C, class A, R (C::*m)(Hdl<T>, A *)> '
    'struct Ad<T, R (C::*)(Hdl<T>, A *), m, void> { static constexpr int v = 2; }; template <class T, '
    'class C, void (C::*m)(const T &)> struct Ad<T, void (C::*)(const T &), m, void> { static constexpr '
    'int v = 3; }; struct Q { int g(Hdl<int>, char *); void h(const int &); }; static_assert(Ad<int, int '
    '(Q::*)(Hdl<int>, char *), &Q::g>::v == 2 && Ad<int, void (Q::*)(const int &), &Q::h>::v == 3 && '
    'Ad<long, void (Q::*)(const int &), &Q::h>::v == 0, ""); int f() { return 1; }',
    'class L { public: struct P { virtual int m() = 0; }; int go(); private: template <class T> class Sp; '
    'int x = 3; }; template <class T> class L::Sp : public L::P { public: T t; explicit Sp(T a) : t(a) {} '
    'int m() override { const auto &o = static_cast<const Sp<T> &>(*this); return o.t; } }; int L::go() { '
    'Sp<int> s(4); P &p = s; return p.m() + x; } int f() { L l; return l.go(); }',
    'class L { public: int go(); private: template <class T> class Sp; struct Hid { int k; }; }; template '
    '<class T> class L::Sp { public: Hid h; T t; Sp<T> *next = nullptr; static int make(Hid h) { L::Sp<T> '
    's{h, 1}; return s.h.k + s.t; } }; int L::go() { return Sp<int>::make(Hid{4}); } int f() { L l; return '
    'l.go(); }',
    'namespace std { template <class> struct vt { using t = void; }; } struct FT { static constexpr bool '
    'value = false; }; struct TT { static constexpr bool value = true; }; class B { template <template '
    '<class...> class Tr, class A, class... As> struct det : FT {}; template <template <class...> class '
    'Tr, class... As> struct det<Tr, typename std::vt<Tr<As...>>::t, As...> : TT {}; template <class T> '
    'using has = decltype(static_cast<T *>(nullptr)->operator B()); template <class T> using Has = '
    'det<has, void, T>; public: template <class T> static constexpr bool q() { return Has<T>::value; } }; '
    'struct C { operator B(); }; static_assert(B::q<C>() && !B::q<int>(), ""); int f() { return 1; }',
    'template <class T> struct rr { using type = T; }; template <class T> struct rr<T &> { using type = T; '
    '}; template <class C> struct H { using CT = C; C v; explicit H(C &&c) : v(c) {} C *get() { return &v; '
    '} }; template <class C> struct Cx { static C *cur; C *old; explicit Cx(C *c) : old(cur) { cur = c; } '
    '~Cx() { cur = old; } }; template <class C> C *Cx<C>::cur = nullptr; template <class X> using TF = '
    'typename H<typename rr<X>::type>::CT; template <class... Cs> class A : public H<typename '
    'rr<Cs>::type>... { public: explicit A(Cs &&...c) : H<typename rr<Cs>::type>(static_cast<Cs &&>(c))... '
    '{} class Sc : public Cx<TF<Cs>>... { public: explicit Sc(A *a) : Cx<TF<Cs>>(static_cast<H<typename '
    'rr<Cs>::type> *>(a)->get())... { (void)a; } }; }; int f() { A<int, long> a(3, 4L); A<int, long>::Sc '
    's(&a); A<> n; A<>::Sc m(&n); return *Cx<int>::cur + (int)*Cx<long>::cur; }',
    'template <class T> T &&dv(); template <class...> using vt = void; template <class T, class = void> '
    'struct RO; template <class F, class... As> struct RO<F(As...), vt<decltype(dv<F>()(dv<As>()...))>> { '
    'using T = decltype(dv<F>()(dv<As>()...)); static constexpr int k = 1; }; template <class F, class... '
    'As> struct RO<F(As...) &, vt<decltype(dv<F>()(dv<As>()...))>> { using T = '
    'decltype(dv<F>()(dv<As>()...)); static constexpr int k = 2; }; template <class F, class... As> struct '
    'RO<const F(As...) &, vt<decltype(dv<F>()(dv<As>()...))>> { using T = decltype(dv<F>()(dv<As>()...)); '
    'static constexpr int k = 3; }; struct Fn { int operator()(int a) { return a; } }; template <class F> '
    'int g(F) { return RO<F(int)>::k; } int f() { return RO<Fn(int)>::k * 100 + g([](int) { return 1; }) * '
    '10 + sizeof(RO<Fn(char)>::T); }',
    '#include <type_traits>\n'
    'struct AnyT { template <class T, std::enable_if_t<!std::is_same_v<T, long>, int> = 0> constexpr '
    'operator T() { return T(); } }; template <class V, class T, class... A> struct Br : std::false_type '
    '{}; template <class T, class... A> struct Br<std::void_t<decltype(T{std::declval<A>()...})>, T, A...> '
    ': std::true_type {}; struct S3 { int a; char b; int *c; }; struct S1 { S3 s; }; '
    'static_assert(Br<void, S3, AnyT, AnyT, AnyT>::value, ""); static_assert(!Br<void, S3, AnyT, AnyT, '
    'AnyT, AnyT>::value, ""); static_assert(!Br<void, S1, AnyT, AnyT>::value, ""); int f() { return 1; }',
    '#include <type_traits>\n'
    'template <class T> constexpr bool any = true; template <class T> using En = '
    'std::enable_if_t<std::is_invocable_v<T>, void>; template <class R, class = void> struct Has { static '
    'constexpr bool value = false; }; template <class T> struct Has<T, En<T>> { static constexpr bool '
    'value = true; }; struct Fn { int operator()(); }; int f() { return Has<Fn>::value * 10 + '
    'Has<int>::value + std::is_invocable_v<Fn>; }',
    '#include <type_traits>\n'
    'template <class T, class = void> constexpr bool Hm = false; template <class T> constexpr bool Hm<T, '
    'std::void_t<decltype(std::declval<T>().size())>> = true; struct Q { int size() const { return 4; } }; '
    'template <class T> int u(const T &t) { if constexpr (Hm<T>) return t.size(); else return sizeof(T); } '
    "int f() { return u(Q()) * 10 + u('a'); }",
    'template <class T> struct Tr { using V = T; }; template <class V, V k> struct Kn {}; template <class '
    'V, V k> struct Kd {}; template <class M, class C> struct Co { static constexpr int v = 0; }; template '
    '<class M, typename M::V k> struct Co<M, Kn<typename M::V, k>> { static constexpr int v = 1; }; '
    'template <class M, typename M::V k> struct Co<M, Kd<typename M::V, k>> { static constexpr int v = 2; '
    '}; static_assert(Co<Tr<int>, Kn<int, 3>>::v == 1 && Co<Tr<int>, Kd<int, 3>>::v == 2 && Co<Tr<int>, '
    'int>::v == 0 && Co<Tr<char>, Kn<int, 3>>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class V, class U> struct P {}; template '
    '<class C> struct Co { static constexpr int v = 0; }; template <class M> struct Co<P<typename M::V, '
    'M>> { static constexpr int v = 1; }; static_assert(Co<P<int, Tr<int>>>::v == 1 && Co<P<char, '
    'Tr<int>>>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class V, class U> struct P {}; template '
    '<class C> struct Co { static constexpr int v = 0; }; template <class M> struct Co<P<P<typename M::V, '
    'int>, P<int, M>>> { static constexpr int v = 1; }; static_assert(Co<P<P<char, int>, P<int, '
    'Tr<char>>>>::v == 1 && Co<P<P<int, int>, P<int, Tr<char>>>>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class... Us> struct Tu {}; template <class '
    'C> struct Co { static constexpr int v = 0; }; template <class M, class... Us> struct Co<Tu<typename '
    'M::V, M, Us...>> { static constexpr int v = 1 + sizeof...(Us); }; static_assert(Co<Tu<char, Tr<char>, '
    'int, int>>::v == 3 && Co<Tu<int, Tr<char>>>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class V, class U> struct P {}; template '
    '<class C> struct Co { static constexpr int v = 0; }; template <class M> struct Co<P<decltype(M().q), '
    'M>> { static constexpr int v = 1; }; struct Q { long q; }; static_assert(Co<P<long, Q>>::v == 1 && '
    'Co<P<char, Q>>::v == 0 && Co<P<int, int>>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class V, class U> struct P {}; template '
    '<class C> struct Co { static constexpr int v = 0; }; template <class U, class M> struct Co<P<U, M>> { '
    'static constexpr int v = 1; }; template <class M> struct Co<P<typename M::V, M>> { static constexpr '
    'int v = 2; }; static_assert(Co<P<int, Tr<int>>>::v == 2 && Co<P<char, Tr<int>>>::v == 1, ""); int f() '
    '{ return 1; }',
    'template <class T> struct Tr { using V = T; }; template <class V, V k> struct Kn {}; template <class '
    'M, class C> class Co { public: int g() { return 0; } }; template <class M, typename M::V kv> class '
    'Co<M, Kn<typename M::V, kv>> { public: int g(const typename M::V &x) { if (x != kv) return 5; return '
    'h(kv); } int h(typename M::V y); }; template <class M, typename M::V kv> int Co<M, Kn<typename M::V, '
    'kv>>::h(typename M::V y) { return (int)y + (int)kv; } enum class E { a = 3, b }; int f() { Co<Tr<E>, '
    'Kn<E, E::b>> c; return c.g(E::b) * 10 + c.g(E::a); }',
    'class O { template <class T> struct I; template <class T> struct I<T *>; public: static int g(); }; '
    'template <class T> struct O::I { int k = 1; }; template <class T> struct O::I<T *> { int k = 2; }; '
    'template <> struct O::I<char> { int k = 3; }; int O::g() { return I<int>().k * 100 + I<int *>().k * '
    '10 + I<char>().k; } int f() { return O::g(); }',
    'struct B1 { int v; B1(int a) : v(a) {} }; namespace n { template <class T> struct B2 { T w; B2(T a) : '
    'w(a) {} }; } template <class T> struct D : T, n::B2<T *> { D(T *p) : T(3), n::B2<T *>(p) {} }; int '
    'f() { D<B1> d(nullptr); return d.v + (d.w == nullptr); }',
    'template <class T> struct D : T::A, T::template C<int> { int q; D() : T::A{1, 2}, T::template '
    'C<int>{{}, 4}, q(T::k) {} }; struct E {}; struct Z { struct A { int a, b; }; template <class U> '
    'struct C { E e; U u; }; static const int k = 9; }; int f() { D<Z> d; return d.a * 1000 + d.b * 100 + '
    'd.u * 10 + d.q; }',
    'template <class T, class D> struct U { T *p; D d; }; struct Ar { struct Pd { int z; }; template '
    '<class T> using PP = U<T, Pd>; }; template <class T> using Hdl = Ar::PP<T>; template <class T, class '
    'M, M m, class = void> struct Ad { static constexpr int v = 0; }; template <class T, class R, class C, '
    'R (C::*m)(Hdl<T>)> struct Ad<T, R (C::*)(Hdl<T>), m, void> { static constexpr int v = 1; }; struct Q '
    '{ int g(Hdl<int> h); }; static_assert(Ad<int, int (Q::*)(Hdl<int>), &Q::g>::v == 1, ""); int f() { '
    'return 1; }',
    'template <class T, class D> struct U { T *p; D d; }; struct Ar { struct Pd { int z; }; template '
    '<class T> using PP = U<T, Pd>; }; template <class T> using Hdl = Ar::PP<T>; template <class T> struct '
    'Ad { static constexpr int v = 0; }; template <class T> struct Ad<Hdl<T>> { static constexpr int v = '
    '1; }; static_assert(Ad<U<char, Ar::Pd>>::v == 1 && Ad<U<char, int>>::v == 0, ""); int f() { return 1; }',
    '#include <memory>\n'
    'template <class T> struct so { T t; }; template <class T> using Hdl = std::unique_ptr<T>; template '
    '<class T, class M, M m, class = void> struct Ad { static constexpr int v = 0; }; template <class T, '
    'class R, class C, so<R> (C::*m)(Hdl<T>)> struct Ad<T, so<R> (C::*)(Hdl<T>), m, void> { static '
    'constexpr int v = 1; }; struct Q { so<int> g(Hdl<int> h); }; static_assert(Ad<int, so<int> '
    '(Q::*)(Hdl<int>), &Q::g>::v == 1, ""); int f() { return 1; }',
    'struct S; struct L { S *h; S *t; }; struct T { L ls[3] = {}; int k = 2; ~T() {} T() {} }; int f() { T '
    't; return t.k + (t.ls[2].h == nullptr); }',
    'struct S; struct L { S *h; S *t; }; struct T { L ls[3] = {}; int k = 2; }; int f() { T t; return t.k '
    '+ (t.ls[2].h == nullptr); }',
    'struct S; struct L { S *h; S *t; }; struct T { L ls[3]{}; L q[2] = {{nullptr, nullptr}}; explicit '
    'T(int) {} }; int f() { T t(3); return t.q[1].t == nullptr; }',
    'struct L { int a, b = 4; }; struct T { L ls[3] = {{1, 2}, {3}}; T() {} }; int f() { T t; return '
    't.ls[0].b * 100 + t.ls[1].b * 10 + t.ls[2].a; }',
    'struct L { int a; ~L() {} L(int x = 5) : a(x) {} }; struct T { L ls[3] = {1, {3}}; T() {} }; int f() '
    '{ T t; return t.ls[0].a * 100 + t.ls[1].a * 10 + t.ls[2].a; }',
    'template <class T, class D> struct U { T *p; D d; }; template <class T, class A, class B> struct If { '
    'using R = A; }; template <class T, class A, class B> struct If<T[], A, B> { using R = B; }; struct Ar '
    '{ struct Pd { int z; }; struct Ad {}; template <class T> using PP = U<T, typename If<T, Pd, Ad>::R>; '
    '}; template <class T> using Hdl = Ar::PP<T>; template <class T, class M, M m, class = void> struct Ad '
    '{ static constexpr int v = 0; }; template <class T, class R, class C, R (C::*m)(Hdl<T>)> struct Ad<T, '
    'R (C::*)(Hdl<T>), m, void> { static constexpr int v = 1; }; struct Q { int g(Hdl<int> h); char '
    'h(Hdl<char>, int *); }; static_assert(Ad<int, int (Q::*)(Hdl<int>), &Q::g>::v == 1, ""); '
    'static_assert(Ad<char, int (Q::*)(Hdl<int>), &Q::g>::v == 0, ""); int f() { return 1; }',
    'template <class T> struct I { using R = T *; using S = char; }; template <class T> struct I<T[]>; '
    'template <class A, class B> struct P {}; template <class T> struct X { static constexpr int v = 0; }; '
    'template <class T> struct X<P<T, typename I<T>::R>> { static constexpr int v = 1; }; template <class '
    'T> struct X<P<T *, typename I<T>::S>> { static constexpr int v = 2; }; static_assert(X<P<int, int '
    '*>>::v == 1 && X<P<int, int>>::v == 0 && X<P<int *, char>>::v == 2 && X<P<int[], int>>::v == 0, ""); '
    'int f() { return 1; }',
    'template <class T> struct I { using R = T; }; template <class A, class B> struct P {}; template '
    '<class T> struct X { static constexpr int v = 0; }; template <class T, class U> struct X<P<T, U>> { '
    'static constexpr int v = 1; }; template <class T> struct X<P<T, typename I<T>::R>> { static constexpr '
    'int v = 2; }; static_assert(X<P<int, int>>::v == 2 && X<P<int, char>>::v == 1, ""); int f() { return 1; }',
    'template <class N, class... H> constexpr bool el = false; template <class N, class... H> constexpr '
    'bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, A, H...> = '
    'el<N, H...>; static_assert(el<int, char, int> && !el<int, char, long> && !el<int> && el<int, int>, '
    '""); int f() { return 1; }',
    'template <class N, class... H> constexpr int el = 0; template <class N, class A, class... H> '
    'constexpr int el<N, A, H...> = el<N, H...> + 1; static_assert(el<int, char, int> == 2, ""); int f() { '
    'return el<int, int, int, int>; }',
    '#include <cstddef>\n'
    'template <std::size_t... I> struct Is {}; template <std::size_t, class> struct H; template '
    '<std::size_t N, std::size_t... NN> struct H<N, Is<NN...>> : Is<(N - NN)...> {}; template '
    '<std::size_t... I> int sum(Is<I...>) { int s = 0; ((s = s * 10 + (int)I), ...); return s; } int f() { '
    'return sum(H<4, Is<0, 1, 2, 3>>()); }',
    '#include <utility>\n'
    'template <std::size_t, class> struct H; template <std::size_t N, std::size_t... NN> struct H<N, '
    'std::index_sequence<NN...>> : std::index_sequence<(N - NN)...> {}; template <size_t N> struct M : H<N '
    '- 1, decltype(std::make_index_sequence<N>{})> {}; template <std::size_t... I> int '
    'sum(std::index_sequence<I...>) { int s = 0; ((s = s * 10 + (int)I), ...); return s; } template '
    "<auto... fs> struct RF { using I = M<sizeof...(fs)>; }; int f() { return sum(RF<1, 'a', 3L>::I()); }",
    'namespace d { template <class N, class... H> constexpr bool el = false; template <class N, class... '
    'H> constexpr bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, '
    'A, H...> = el<N, H...>; } static_assert(d::el<int, char, int> && !d::el<int, char, long>, ""); int '
    'f() { return 1; }',
    'namespace d { template <class N, class... H> constexpr bool el = false; template <class N, class... '
    'H> constexpr bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, '
    'A, H...> = el<N, H...>; } template <class... D> struct Z { template <class X> int ap(X x) { if '
    'constexpr (d::el<X, D...>) return 1; else return 2; } }; int f() { Z<int, long, char> z; return '
    "z.ap(3) * 100 + z.ap('a') * 10 + z.ap(2.0); }",
    'namespace d { template <class N, class... H> constexpr bool el = false; template <class N, class... '
    'H> constexpr bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, '
    'A, H...> = el<N, H...>; } template <class C, class... D> struct Z { template <class X> int ap(X x) { '
    'if constexpr (d::el<X, D...>) return 1; else { return 2 + sizeof(x()); } } }; int f() { Z<int, long, '
    "char> z; return z.ap('a') * 10 + z.ap([]() { return 1; }); }",
    'template <class T> struct Q { using t = T; }; template <class T> struct D : Q<decltype(Q<T>{})> { int '
    'k = 1; }; template <class T> struct E : Q<decltype(T{})> {}; int f() { D<int> d; return d.k + '
    'sizeof(D<int>::t) + sizeof(E<int>::t); }',
    'template <int N> struct A { static const int v = N; }; template <class T> struct D : A<sizeof(T{})>, '
    'A<sizeof(T{1}) + 1> { int g() { return A<4>::v; } }; int f() { return D<int>().g(); }',
    'struct P { int a, b; }; template <class T> struct Q { using t = T; }; struct D : Q<decltype(P{1, 2})> '
    '{ int k = 1; }; template <> struct Q<decltype(P{}) *> : Q<decltype(int{})> { int z = 3; }; int f() { '
    'struct L : Q<decltype(P{1, 2})> { int m = 2; } l; return D().k + Q<P *>().z + l.m; }',
    'template <class N, class... H> constexpr bool el = false; template <class N, class... H> constexpr '
    'bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, A, H...> = '
    'el<N, H...>; static_assert(el<char, int, long, char>, ""); int f() { return 1; }',
    'template <class N, class... H> constexpr bool el = false; template <class N, class... H> constexpr '
    'bool el<N, N, H...> = true; template <class N, class A, class... H> constexpr bool el<N, A, H...> = '
    'el<N, H...>; static_assert(!el<double, int, long, char>, ""); int f() { return 1; }',
    'template <class N, class... H> constexpr int el = 0; template <class N, class A, class... H> '
    'constexpr int el<N, A, H...> = 1 + el<N, H...>; static_assert(el<double, int, long, char> == 3, ""); '
    'int f() { return 1; }',
    'namespace d { template <class A, class B, class C> constexpr int n = sizeof(A) + sizeof(B) * 10 + '
    'sizeof(C) * 100; } struct S { using a = int; using b = char; using c = short; int e = 1, h = 9; int m '
    '= d::n<a, b, c>, k = 3; bool p = e < h, c2 = h > e; }; int f() { S s; int x = 3; auto l = [q = '
    'd::n<char, int, short>, r = x < 4, t = x > 5] { return q + r + t; }; return s.m + s.k + s.p + s.c2 + '
    'l(); }',
    'struct P { int a = 0, b = 0; }; template <int N> struct A { static const int v = N; }; template '
    '<class T> struct Q { using t = T; }; template <class... T> struct V : Q<decltype(P{})>, '
    'A<int{sizeof...(T)}> { int k = 1; }; template <class T> struct V<T> : A<int{7}> { int k = 2; }; '
    'template <class T> struct Q<T *> : A<int{3} + 1> { struct I; }; template <class T> struct Q<T *>::I : '
    'Q<decltype(T{})> { int z = 5; }; int f() { return V<int, char>::v * 100 + V<int>::v * 10 + V<int>().k '
    '+ Q<int *>::I().z; }',
    'template <int N, int M> struct A { static const int v = N * 10 + M; }; template <class T> struct D { '
    'struct E : A<int{4}, int{sizeof(T)}> { T m; }; E e; }; struct F { struct G : A<int{1}, 2> { int m = '
    '3; } g; }; struct H final : A<int{1}, int{2}> {}; int f() { return D<char>().e.v + F().g.v + H::v; }',
)
INVALID = (
    ('class O { template <class T> struct I; }; template <class T> struct O::I { int k = 1; }; O::I<int> '
     'x; int f() { return x.k; }',
     'cpp.member-access'),
)
GAPS = (
    ('template <class T> struct X { T v; X(T t) : v(t) {} }; struct Y { int y = 5; }; template <class... '
     'B> int f(B... b) { struct L : X<B>..., Y { L(B... c) : X<B>(c)... {} int s() { return (X<B>::v + ... '
     "+ y); } } l(b...); return l.s(); } int g() { return f(1, 'a') + f(); }",
     'cpp.unsupported.block-function-declarations'),
    ('template <class T> struct Tr { using V = T; }; template <class V, int n> struct A {}; template '
     '<class C> struct Co { static constexpr int v = 0; }; template <class M, int n> struct Co<A<M, n> *> '
     '{ static constexpr int v = 1; }; template <class M, int n> struct Co<P1<typename M::V>>; int f() { '
     'return 1; }',
     'cpp.unsupported.class-templates'),
    ('template <class T> struct Tr { using V = T; }; template <class C> struct Co { static constexpr int v '
     '= 0; }; template <class T> struct B { }; template <class M> struct Co<B<typename M::V>> { static '
     'constexpr int v = 1; }; int f() { return 1; }',
     'cpp.unsupported.class-templates'),
    ('template <class A, class B, class C> constexpr int n = sizeof(A) + sizeof(B) * 10 + sizeof(C) * 100; '
     'template <class A, class B, class C> int g(int x) { return x + sizeof(A); } struct S { using a = '
     'int; using b = char; using c = short; int m = n<a, b, c>, k = g<a, b, c>(3), z = 5; static constexpr '
     'int v = n<a, b, c>, w = 2; }; int f() { S s; auto l = [q = n<char, int, short>, r = g<char, int, '
     'short>(1)] { return q + r; }; return s.m + s.k + s.z + S::v + S::w + l(); }',
     'cpp.unsupported.init-declarator-list'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
