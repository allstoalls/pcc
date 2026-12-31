"""Alias templates in signatures and the names in their type-ids.

N4659 [temp.alias], CWG 1558.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'template <class A, class B> struct D { static constexpr int n = sizeof(A) + sizeof(B); }; template '
    '<class T> struct S { template <class... U> using D = D<T, U...>; template <class U> using E = D<U>; '
    '}; int g() { static_assert(S<int>::D<char>::n == 5, ""); static_assert(S<char>::E<char>::n == 2, ""); '
    'return 0; }',
    'template <class A, class B> struct D { static constexpr int n = sizeof(A) + sizeof(B); }; struct S { '
    'template <class U> using D = D<int, U>; }; int g() { static_assert(S::D<char>::n == 5, ""); return 0; }',
    'template <class A, class B> struct D { static constexpr int n = sizeof(A) + sizeof(B); }; namespace n '
    '{ template <class U> using D = D<int, U>; } int g() { static_assert(n::D<char>::n == 5, ""); return 0; }',
    'template <class A> struct D { A a; }; template <class T> struct S { template <class U> using D = '
    'D<U>; template <class U> int f(D<U> x) { return x.a; } }; int g() { S<int> s; return s.f(::D<int>{3}) '
    '+ s.f(S<int>::D<int>{4}); }',
    'struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(T); int g() { return v<int>; }',
    '#include <type_traits>\n'
    'struct A { A(int); template <class T> A(const T &); }; template <class T, class = '
    'std::enable_if_t<false && std::is_arithmetic<T>{} && !std::is_same<T, char>{}>> using E = T; template '
    '<class T> int f(E<T> a) { return a.nothing; } int f(const A &a) { return 1; } struct D {}; int '
    'g(const D &d) { return f(d); }',
    '#include <type_traits>\n'
    'template <class T, class = std::enable_if_t<std::is_arithmetic<T>{}>> using E = T; template <class T> '
    'int f(E<T> a) { return a.nothing; } struct D {}; struct A { A(const D &); }; int f(const A &a) { '
    'return 1; } int g(const D &d) { return f(d); }',
    '#include <type_traits>\n'
    'template <class T, class = std::enable_if_t<std::is_arithmetic<T>{}>> using E = T; template <class T> '
    'int f(E<T> a) { return a; } struct D {}; struct A { A(const D &); }; char f(const A &a); '
    'static_assert(sizeof(f(3)) == 4 && sizeof(f(D())) == 1, "");',
    '#include <type_traits>\n'
    'template <class T, class = typename T::type> using E = T; template <class T> int f(E<T> *a); char '
    'f(...); struct S { typedef int type; }; struct D {}; static_assert(sizeof(f((S *)0)) == 4 && '
    'sizeof(f((D *)0)) == 1, "");',
    'template <class T, class U = typename T::type> using E = T; template <class T> E<T> f(T *a); char '
    'f(...); struct S { typedef int type; int v; }; struct D { int v; }; static_assert(sizeof(f((S *)0)) '
    '== 4 && sizeof(f((D *)0)) == 1, "");',
    'template <class T, int = sizeof(T)> using E = int; template <class T> int f(T *, E<T> = 0); char '
    'f(...); struct S { int v; }; struct D; static_assert(sizeof(f((S *)0)) == 4 && sizeof(f((D *)0)) == '
    '1, "");',
    'template <class T, int N = T::n> using E = T; template <class T> int f(E<T>); char f(...); struct S { '
    'static constexpr int n = 1; }; struct D { int v; }; static_assert(sizeof(f(S())) == 4 && '
    'sizeof(f(D())) == 1, "");',
    '#include <functional>\n'
    '#include <vector>\n'
    '#include <tuple>\n'
    'template <class P, class... V> auto st(P &&p, V &&...values) { return [values = '
    'std::tuple<V...>(std::forward<V>(values)...), n = sizeof...(V)](auto first) mutable { return '
    "std::get<0>(values) + n + first; }; } int g() { return st(1, 2, 'a')(3); }",
    '#include <tuple>\n'
    'int g(int a, int b) { return [v = std::tuple<int, int>(a, b), w = a < b, x = (a > b)] { return '
    'std::get<1>(v) + w + x; }(); }',
    '#include <tuple>\n'
    'int g(int a, int b) { auto l = [v = std::tuple<int, std::pair<int, int>>(a, {b, a})] { return '
    'std::get<1>(v).first; }; return l(); }',
    'template <class F, class T, class V, V v> struct A { static constexpr int k = 0; }; template <class '
    'F, class T, void (F::Call::*m)(typename T::type &)> struct A<F, T, void (F::Call::*)(typename T::type '
    '&), m> { static constexpr int k = 1; }; struct F { struct Call { void g(int &); void h(long &); }; }; '
    'struct T { typedef int type; }; static_assert(A<F, T, decltype(&F::Call::g), &F::Call::g>::k == 1 && '
    'A<F, T, decltype(&F::Call::h), &F::Call::h>::k == 0, "");',
    'template <class F, class V, V v> struct A { static constexpr int k = 0; }; template <class F, int '
    '(F::Call::*m)(int) const> struct A<F, int (F::Call::*)(int) const, m> { static constexpr int k = 1; '
    'static int run(typename F::Call &c) { return (c.*m)(3); } }; struct F { struct Call { int v; int '
    'g(int a) const { return a + v; } }; }; int h(F::Call &c) { return A<F, decltype(&F::Call::g), '
    '&F::Call::g>::run(c); }',
    'template <class F> int f(int (F::Call::*m)(int), typename F::Call &c) { return (c.*m)(3); } struct F '
    '{ struct Call { int g(int); }; }; int h(F::Call &c) { return f<F>(&F::Call::g, c); }',
    'template <class F> int f(int F::Call::*m, typename F::Call &c) { return c.*m; } struct F { struct '
    'Call { int v; }; }; int h(F::Call &c) { return f<F>(&F::Call::v, c); }',
    'template <class...> using V = void; template <class T> V<typename T::type> f(int); template <class T> '
    'int f(...); struct S { typedef int type; }; static_assert(sizeof(f<int>(0)) == 4, ""); void g() { '
    'f<S>(0); }',
    'template <class T, class U> using P = T; template <class T> P<int, T &> f(int); template <class T> '
    'char f(...); static_assert(sizeof(f<int>(0)) == 4 && sizeof(f<void>(0)) == 1, "");',
    'template <class T, class U = T &> using P = int; template <class T> P<T> f(int); template <class T> '
    'char f(...); static_assert(sizeof(f<int>(0)) == 4 && sizeof(f<void>(0)) == 1, "");',
    'template <class...> using V = void; template <class T, V<typename T::type> * = nullptr> int f(int); '
    'template <class T> char f(...); struct S { typedef int type; }; static_assert(sizeof(f<int>(0)) == 1 '
    '&& sizeof(f<S>(0)) == 4, "");',
    'template <class...> using V = void; template <class T, class = V<typename T::type>> int f(int); '
    'template <class T> char f(...); struct S { typedef int type; }; static_assert(sizeof(f<int>(0)) == 1 '
    '&& sizeof(f<S>(0)) == 4, "");',
    'template <class...> using V = int; struct S { typedef int type; }; struct A { template <class T> A(T, '
    'V<typename T::type> = 0); }; struct B { template <class T> B(T); }; int f(A); char f(B); int f(A, '
    'int); void g() { f(A(S())); } static_assert(sizeof(f(S(), 0)) == 4, ""); A a = S();',
    'template <class T, class U> using P = T; struct A { template <class T> operator P<T *, typename '
    'T::type>() const; }; struct S { typedef int type; }; S *p = A();',
    'template <class T, class U> using P = T; template <class T> P<int, typename T::type> f(T) { return 1; '
    '} struct S { typedef int type; }; template int f(S); ',
    'template <class T, class U> using P = T; template <class... T> P<int, void(typename T::type...)> '
    'f(T...) { return 1; } template <class... T> char f(...); struct S { typedef int type; }; '
    'static_assert(sizeof(f(S(), S())) == 4 && sizeof(f<int, S>(3, S())) == 1, "");',
    'template <class T, class U> using P = T; template <class T> using Q = P<T, typename T::type>; '
    'template <class T> int f(Q<T>); char f(...); struct S { typedef int type; }; struct D {}; '
    'static_assert(sizeof(f(S())) == 4 && sizeof(f(D())) == 1, "");',
    'template <class T, class U> using P = T; template <class T> P<int, decltype(T() + 1)> f(T); char '
    'f(...); struct D {}; static_assert(sizeof(f(3)) == 4 && sizeof(f(D())) == 1, "");',
    'template <class T, class U> using P = T; template <class T> auto f(T a) -> P<int, decltype(a + 1)>; '
    'char f(...); struct D {}; static_assert(sizeof(f(3)) == 4 && sizeof(f(D())) == 1, "");',
    'template <class T, T v> struct A { static constexpr int k = 0; }; template <int v> struct A<int, v> { '
    'static constexpr int k = 1; }; static_assert(A<int, 3>::k == 1 && A<long, 3>::k == 0, "");',
    'template <class T, T v> struct A { static constexpr int k = 0; }; template <class T, T *v> struct A<T '
    '*, v> { static constexpr int k = 1; }; int x; static_assert(A<int *, &x>::k == 1 && A<long, 3>::k == '
    '0, "");',
    'template <class T, class U> struct A { static constexpr int k = 0; }; template <class T> struct A<T, '
    'int (T::C::*)()> { static constexpr int k = 1; }; struct X { struct C {}; }; struct Y {}; '
    'static_assert(A<X, int (X::C::*)()>::k == 1 && A<Y, int>::k == 0 && A<Y, int (X::C::*)()>::k == 0, "");',
    'template <class T, class U> struct A { static constexpr int k = 0; }; template <class T> struct A<T, '
    'int T::C::*> { static constexpr int k = 1; }; struct X { struct C {}; }; static_assert(A<X, int '
    'X::C::*>::k == 1 && A<X, long X::C::*>::k == 0, "");',
    'template <class T, class U> struct A { static constexpr int k = 0; }; template <class T> struct A<T, '
    'int T::C::*> { static constexpr int k = 1; }; template <class T, class V> struct A<T, V T::C::*> { '
    'static constexpr int k = 2; }; struct X { struct C {}; }; static_assert(A<X, long X::C::*>::k == 2, "");',
    'template <class T, class U> struct A; template <class T> struct A<T, int (T::C::*)()>; template '
    '<class T> struct A<T, int (T::C::*)()> { static constexpr int k = 1; }; struct X { struct C {}; }; '
    'static_assert(A<X, int (X::C::*)()>::k == 1, "");',
    'template <class T, int (T::C::*m)()> struct A { int run(typename T::C &c) { return (c.*m)(); } }; '
    'struct X { struct C { int f() { return 3; } }; }; int g(X::C &c) { return A<X, &X::C::f>().run(c); }',
    'template <class T> struct P { T v; }; template <class T, class V, P<T> (T::*m)(V)> struct A { static '
    'T run(T &t, V v) { return (t.*m)(v).v; } }; struct S { int k; P<S> f(int) { return {*this}; } }; S '
    'g(S &s) { return A<S, int, &S::f>::run(s, 3); }',
    'template <class T> struct P { T v; }; template <class T, void (T::C::*m)(P<typename T::I> &)> struct '
    'A { static void run(typename T::C &c, P<typename T::I> &v) { (c.*m)(v); } }; struct S { typedef int '
    'I; struct C { void f(P<int> &) {} }; }; void g(S::C &s, P<int> &p) { A<S, &S::C::f>::run(s, p); }',
    'template <class T> struct P { T v; }; template <class T, void (T::*m)(P<int> &)> int f(T &t, P<int> '
    '&p) { (t.*m)(p); return p.v; } struct S { void g(P<int> &p) { p.v = 3; } }; int h(S &s, P<int> &p) { '
    'return f<S, &S::g>(s, p); }',
    'template <class T> struct P { T v; }; template <class T, P<T> *p> struct A { static T run() { return '
    'p->v; } }; P<int> q; int g() { return A<int, &q>::run(); }',
    'template <class T> struct P { T v; }; template <class T, P<T> (*m)(T)> struct A { static T run(T v) { '
    'return m(v).v; } }; P<int> f(int a) { return {a}; } int g() { return A<int, f>::run(4); }',
    'template <class T> struct P { T v; }; template <class T, P<T> (*m)(T)> T run(T v) { return m(v).v; } '
    'P<int> f(int a) { return {a}; } int g() { return run<int, f>(4); }',
    'template <class T> struct P { T v; }; template <class T, class V, V v> struct A { static constexpr '
    'int k = 0; }; template <class T, void (T::C::*m)(P<typename T::I> &)> struct A<T, void '
    '(T::C::*)(P<typename T::I> &), m> { static constexpr int k = 1; }; struct S { typedef int I; struct C '
    '{ void f(P<int> &); void g(P<long> &); }; }; static_assert(A<S, decltype(&S::C::f), &S::C::f>::k == 1 '
    '&& A<S, decltype(&S::C::g), &S::C::g>::k == 0, "");',
    'template <class T> struct P { T v; }; template <class T, P<T> *p> struct A { static constexpr int k = '
    '0; }; P<int> q; template <P<int> *p> struct A<int, p> { static constexpr int k = 1; }; '
    'static_assert(A<int, &q>::k == 1, "");',
    'template <class T> struct P { T v; }; template <class T, P<T> *p> struct A { static constexpr int k = '
    '0; }; P<int *> q; template <class T, P<T *> *p> struct A<T *, p> { static constexpr int k = 1; }; '
    'static_assert(A<int *, &q>::k == 1, "");',
    'template <class T> struct P { T v; }; template <class T, P<T> *p> struct A { static constexpr int k = '
    '0; }; template <class T, P<T> *p> struct B { A<T, p> a; static constexpr int k = A<T, p>::k + 1; }; '
    'P<int> q; static_assert(B<int, &q>::k == 1, "");',
    'template <class T> struct P { T v; }; template <class T, P<T> *p = nullptr> struct A { static '
    'constexpr bool k = p == nullptr; }; static_assert(A<int>::k, "");',
    'template <class T> struct P { T v; }; template <class T, void (*f)(P<T> &)> void run(P<T> &p) { f(p); '
    '} void g(P<int> &p) { p.v = 3; } void h(P<int> &p) { run<int, g>(p); }',
    'template <class T, typename T::I *p> struct A { static constexpr int k = 0; }; struct S { typedef '
    'int I; }; int q; template <class T> struct W { typedef T I; }; template <class T, typename W<T>::I '
    '*p> struct A<W<T>, p> { static constexpr int k = 1; }; static_assert(A<W<int>, &q>::k == 1 && A<S, '
    '&q>::k == 0, "");',
)
INVALID = (
    ('struct S { template <class U> using D = D<int, U>; }; int g() { return 0; }',
     'cpp.undeclared'),
    ('template <class U> using D = D<U>; int g() { return 0; }',
     'cpp.undeclared'),
    ('struct C;template<class T> inline constexpr bool v=__is_trivially_copyable(T); int g() { return v<C>; }',
     'cpp.incomplete-class'),
    ('template <class...> using V = int; struct S { typedef int type; }; struct A { template <class T> '
     'A(T, V<typename T::type> = 0); }; A a = 3;',
     'cpp.no-viable-overload'),
    ('template <class T, class U> using P = T; struct A { template <class T> operator P<T *, typename '
     'T::type>() const; }; int *p = A();',
     'cpp.invalid-conversion'),
    ('template <class T, class U> using P = T; template <class T> P<int, typename T::type> f(T) { return '
     '1; } struct S { }; template int f(S);',
     'cpp.no-matching-function'),
    ('template <class T, class U> using P = T; struct C { template <class T> P<int, typename T::type> '
     'f(T); template <class T> char f(T, ...); }; struct S { typedef int type; }; struct D {}; '
     'static_assert(sizeof(C().f(S())) == 4 && sizeof(C().f(D())) == 1, "");',
     'cpp.ambiguous-overload'),
    ('template <class T, class U> struct A; template <class T> struct A<T, int (T::C::*)()> { static '
     'constexpr int k = 1; }; template <class T> struct A<T, int (T::C::*)()> { static constexpr int k = 1; };',
     'cpp.redeclaration'),
    ('template <class T, int (T::C::*m)()> struct A {}; struct X { struct C { long f(); }; }; A<X, &X::C::f> a;',
     'cpp.invalid-template-argument'),
    ('template <class T, int (T::C::*m)()> struct A {}; struct X { }; A<X, nullptr> a;',
     'cpp.no-member'),
)
GAPS = (
    ('template <class F> struct S { int (F::Call::*m)(int); int F::Call::*d; }; struct F { struct Call { '
     'int g(int); int v; }; }; int h(F::Call &c) { S<F> s = {&F::Call::g, &F::Call::v}; return (c.*s.m)(3) '
     '+ c.*s.d; }',
     'cpp.unsupported.member-pointers'),
    ('template <class T, T v> struct A { static constexpr int k = 0; }; template <class T, int v> struct '
     'A<T, v> { static constexpr int k = 1; }; static_assert(A<int, 3>::k == 1 && A<long, 3>::k == 0, "");',
     'cpp.unsupported.class-templates'),
    ('template <class T, class U, T v> struct A { static constexpr int k = 0; }; template <class T, class '
     'U, U v> struct A<T, U, v> { static constexpr int k = 1; }; static_assert(A<int, int, 3>::k == 1 && '
     'A<int, long, 3>::k == 0, "");',
     'cpp.unsupported.class-templates'),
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
