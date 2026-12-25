"""Partial ordering of function templates with class template arguments.

N4659 [temp.deduct.partial], [temp.func.order], [temp.deduct.type]/4,8. NumPy's
umath_linalg.cpp overloads its helpers by pointer, class template and tag
arguments. Candidates whose order is not modeled are refused, never guessed.
INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('overloads-by-template-shape', 317559, r'''
static int hash = 0;
static void note(int a, int b, int c, int d = 0) { hash = (((hash * 7 + a) * 5 + b) * 5 + c) * 5 + d; hash %= 1000003; }
template <class T> struct B { T v; };
template <class T, int N> struct V { T v[N]; };
template <class T> static int f2(T, T) { return 1; }
template <class T, class U> static int f2(T, U) { return 2; }
template <class T> static int f3(T, int) { return 1; }
template <class T, class U> static int f3(T, U) { return 2; }
template <class T> static int f4(T *) { return 1; }
template <class T> static int f4(T) { return 2; }
template <class T> static int f5(const T *) { return 1; }
template <class T> static int f5(T *) { return 2; }
template <class T> static int f6(B<T> *) { return 1; }
template <class T> static int f6(T *) { return 2; }
template <class T> static int f6(B<T *> *) { return 3; }
template <class T, int N> static int f7(V<T, N> *) { return 1; }
template <class T> static int f7(V<T, 2> *) { return 2; }
template <class T> static int f7(V<T, 3> *) { return 3; }
template <class T> static int f8(T x, const char *) { return 1; }
template <class T> static int f8(T x, const T *) { return 2; }
template <class T> static int f9(B<T> *, T) { return 1; }
template <class T, class U> static int f9(B<T> *, U) { return 2; }
template <class T> static int f9(B<long> *, T) { return 3; }
template <class T> static int f10(T **) { return 1; }
template <class T> static int f10(const T *) { return 2; }
template <class T> static int f10(T *) { return 3; }
template <class T, class U> static int nested(T a, U b) { return f2(a, b) * 10 + f3(a, b); }
int cpp_test_entry() {
    int x = 1;
    const int k = 2;
    int *p = &x;
    B<int> b = {1};
    B<int *> bp = {&x};
    B<long> bl = {3};
    V<int, 1> v1 = {{1}};
    V<int, 2> v2 = {{1, 2}};
    V<int, 3> v3 = {{1, 2, 3}};
    note(f2(1, 2), f2(1, 2L), f3(1, 2), f3(1, 'x'));
    note(f4(p), f4(x), f5(p), f5(&k));
    note(f6(&b), f6(p), f6(&bp));
    note(f7(&v1), f7(&v2), f7(&v3));
    note(f8(1, "a"), f8(1, p), f8(1.5, "b"));
    note(f9(&b, 1), f9(&b, 1L), f9(&bl, 1));
    note(f10(&p), f10(&k), f10(p));
    note(nested(1, 2), nested(1, 2L), nested(1.5, 2));
    return hash;
}
'''),
    ('static-members-and-defaults', 3412, r'''
#include <type_traits>
template <class A, class B> int copy(A a, A b, B c) { return 1; }
  template <class A, class B> int copy(A *a, A *b, B *c, std::enable_if_t<std::is_same_v<std::remove_const_t<A>, B>> * = nullptr) { return 2; }
struct X { template <class A, class B> static int go(A a, A b, B c) { return 3; }
  template <class A, class B> static int go(A *a, A *b, B *c, std::enable_if_t<std::is_same_v<std::remove_const_t<A>, B>> * = nullptr) { return 4; } };
int cpp_test_entry() { int v[2]; const int *p = v; long l;
  return copy(p, p, v) + copy(p, p, &l) * 10 + X::go(p, p, v) * 100 + X::go(p, p, &l) * 1000; }
'''),
    ('member-types-in-an-order', 36934, r'''
template<class T> struct Id { typedef T type; }; template<class T, class U> struct Two { T t; U u; };
  template<class T> struct Box { T v; };
template<class T> int g(Two<T, typename Id<T>::type>) { return 1; } template<class T, class U> int g(Two<T, U>) {
  return 2; }
template<class T> int k(Box<T>, Two<typename Id<T>::type, int>) { return 1; }
  template<class T, class U> int k(T, U) { return 2; }
template<class T> int m(T *, typename Id<T>::type) { return 1; } template<class T, class U> int m(T, U) { return 2;
  }
template<class T> int n(Box<T>, typename Id<T>::type) { return 1; }
  template<class T> int n(T, typename Id<T>::type) { return 2; }
template<class T> int p(T *, Box<typename Id<T>::type>) { return 1; } template<class T> int p(const T *, Box<int>) {
  return 2; }
template<class T> int r(const Two<T, typename Id<T>::type> &) { return 1; }
  template<class T> int r(Two<T, typename Id<T>::type> &) { return 2; }
template<class T> int s(const T &, const Two<T, typename Id<T>::type> &) { return 1; }
  template<class T, class U> int s(const U &, const Two<T, typename Id<T>::type> &) { return 2; }
int cpp_test_entry() { int v = 0; const int c = 1; Two<int, int> w = {1, 2}; int q = g(w);
  q = q * 3 + g(Two<int, long>()); q = q * 3 + k(Box<int>(), w); q = q * 3 + k(Box<int>(), Two<long, int>());
  q = q * 3 + m(&v, 1); q = q * 3 + m(v, 1); q = q * 3 + n(Box<int>(), Box<int>()); q = q * 3 + p(&c, Box<int>());
    q = q * 3 + r(w); return q * 3 + s(v, w); }
'''),
    ('member-types-in-equal-orders', 15, r'''
#include <string>
template<class T> struct Id { typedef T type; }; template<class T> struct View { const T *p; };
template<class T> bool operator==(const View<T> &a, const std::basic_string<typename Id<T>::type> &b) {
  return b == a.p; }
template<class T> bool operator!=(const View<T> &a, const std::basic_string<typename Id<T>::type> &b) {
  return !(a == b); }
template<class T> bool operator==(const std::basic_string<typename Id<T>::type> &b, const View<T> &a) {
  return a == b; }
template<class T> bool operator!=(const std::basic_string<typename Id<T>::type> &b, const View<T> &a) {
  return !(a == b); }
int cpp_test_entry() { View<char> v{"ab"}; std::string s("ab"), t("b");
  return (v == s) + 2 * (s == v) + 4 * (v != t) + 8 * (t != v) + 16 * (v != s); }
'''),
)
ADMITTED = (
    'template<class T> static int f(T x,T y){return 11;}\ntemplate<class T,class U> static int f(T x,U y){return 22;}\nint g(){return f(1,2);}',
    'template<class T> static int f(T x,int y){return 11;}\ntemplate<class T,class U> static int f(T x,U y){return 22;}\nint g(){return f(1,2);}',
    'template<class T> static int f(T *x){return 11;}\ntemplate<class T> static int f(T x){return 22;}\nint g(int*p){return f(p);}',
    'template<class T> static int f(const T *x){return 11;}\ntemplate<class T> static int f(T *x){return 22;}\nint g(const int*p){return f(p);}',
    'template<class T> static int f(const T *x){return 11;}\ntemplate<class T> static int f(T *x){return 22;}\nint g(int*p){return f(p);}',
    'template<class T> struct B{T v;};\ntemplate<class T> static int f(B<T> *x){return 11;}\ntemplate<class T> static int f(T *x){return 22;}\nint g(B<int>*p){return f(p);}',
    'template<class T> struct B{T v;};\ntemplate<class T> static int f(B<T> *x){return 11;}\ntemplate<class T> static int f(B<T*> *x){return 22;}\nint g(B<int*>*p){return f(p);}',
    'template<class T,int N> struct B{T v;};\ntemplate<class T,int N> static int f(B<T,N> *x){return 11;}\ntemplate<class T> static int f(B<T,2> *x){return 22;}\nint g(B<int,2>*p){return f(p);}',
    'template<class T> static int f(T &x){return 11;}\ntemplate<class T> static int f(const T &x){return 22;}\nint g(const int p){return f(p);}',
    'template<class T> static int f(T &x){return 11;}\ntemplate<class T> static int f(T *&x){return 22;}\nint g(int*p){return f(p);}',
    'namespace N{template<class T> static int f(T *x){return 11;}}\nusing namespace N;\ntemplate<class T> static int f(T x){return 22;}\nint g(int*p){return f(p);}',
    'template<class T> static T f(T x,T y){return x;}\ntemplate<class T,class U> static T f(T x,U y){return y;}\ntemplate<class T,class U> static int h(T a,U b){return (int)f(a,b);}\nint g(){return h(1.5,2.5)+h(1,2L);}',
    'template<class T> static int f(T *x,T*y){return 11;}\ntemplate<class T> static int f(const T *x,T y){return 22;}\nint g(int*p){return f(p,p);}',
    'template<class T> struct B{T v;};\ntemplate<class T> static int f(B<const T*> *x){return 22;}\nint g(B<const int*>*p,B<const int*const>*q){return f(p);}',
    'template<class T> struct B{T v;};\ntemplate<class T> static int f(B<B<T>> *x){return 22;}\nint g(B<B<int>>*p){return f(p);}',
)
INVALID = (
    ('template<class T> static int f(T x,T y){return 11;}\ntemplate<class T> static int f(T x,int y){return 22;}\nint g(){return f(1,2);}', 'cpp.ambiguous-overload'),
    ('template<class T> static int f(T x,int *y){return 11;}\ntemplate<class T> static int f(int x,T *y){return 22;}\nint g(int*p){return f(1,p);}', 'cpp.ambiguous-overload'),
    ('template<class U,class T> static int f(T x){return 11;}\ntemplate<class T> static int f(T x){return 22;}\nint g(int*p){return f<int>(1);}', 'cpp.ambiguous-overload'),
    ('template<class T> static int f(T x,int y=0){return 11;}\ntemplate<class T> static int f(T x){return 22;}\nint g(int*p){return f(1);}', 'cpp.ambiguous-overload'),
    ('template<class T> static int f(T x){return 11;}\ntemplate<class T> static int f(T &x){return 22;}\nint g(int p){return f(p);}', 'cpp.ambiguous-overload'),
    ('template<class T> static int f(T x,const char*s){return 11;}\ntemplate<class T> static int f(T x,const T*s){return 22;}\nint g(){return f(\'a\',"b");}', 'cpp.ambiguous-overload'),
    ('struct A{typedef long type;};\ntemplate<class T> static int f(typename T::type *x){return 1;}\ntemplate<class T> static int f(long *x){return 2;}\nint g(long *p){return f<A>(p);}', 'cpp.ambiguous-overload'),
    ('template<class T> struct B{T v;};\ntemplate<class T> static int f(B<const T> *x){return 22;}\nint g(B<int>*p){return f(p);}', 'cpp.no-viable-overload'),
    ('template<class T> struct B{T v;};\ntemplate<class T> static int f(B<const T*> *x){return 22;}\nint g(B<int*>*p){return f(p);}', 'cpp.no-viable-overload'),
    ('template<class T> struct B{T v;};\ntemplate<class T> static int f(B<B<T>> *x){return 22;}\nint g(B<const B<int>>*p){return f(p);}', 'cpp.no-viable-overload'),
    ('template<class T> struct B{T v;};\ntemplate<class T> static int f(B<T*const> *x){return 22;}\nint g(B<int*>*p){return f(p);}', 'cpp.no-viable-overload'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
