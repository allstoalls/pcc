"""Dependent template-id bases and std::is_base_of, executed and compared with a reference compiler.

N4659 [temp.dep]/3, [meta.rel]. `is_base_of` derives from
`integral_constant<bool, __is_base_of(Base, Derived)>`, so each specialization
names its own base. Its class template has no members, whose lookup would have
to ignore that base. GAPS are valid C++17 that stays diagnosed; INVALID must be
rejected by both compilers.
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
    ('bases', 1011348622, '''
#include <type_traits>
struct Base {};
struct Middle : Base {};
struct Leaf : Middle {};
struct Other;
union Choice { int a; };
template <class B, class D> struct related : std::integral_constant<bool, __is_base_of(B, D)> {};
template <int N> struct Number { enum { value = N }; };
template <class T> struct Size : Number<sizeof(T)> {};
template <class T> struct Identity { using type = T; };
template <class T> struct Constant : Identity<const T> {};
template <class T, class U> struct Same : Number<0> {};
template <class T> struct Same<T, T> : Number<1> {};
template <class T> struct IsInt : Same<int, T> {};
template <class T> struct Element { T value; };
int which(const std::true_type &) { return 1; }
int which(const std::false_type &) { return 2; }
template <class T> int kind(const T &) { return std::is_base_of_v<Base, T> ? 1 : 0; }
int cpp_test_entry() {
    int total = std::is_base_of<Base, Leaf>::value * 100 + std::is_base_of_v<Leaf, Base> * 10
                + std::is_base_of_v<const Base, Middle>;                                  // 101
    total = total * 10 + std::is_base_of_v<Base, Base> + std::is_base_of_v<int, int>
            + std::is_base_of_v<Choice, Choice> + std::is_base_of_v<Base, int>;           // 1
    total = total * 10 + which(related<Base, Leaf>{}) + which(related<Leaf, Base>{});     // 3
    total = total * 10 + std::is_base_of_v<Other, Leaf> + (__is_base_of(Base, Leaf) ? 4 : 5);
    total = total * 10 + Size<double>::value;                                             // 8
    Constant<int>::type at = 6;
    total = total * 10 + at;                                                              // 6
    total = total * 10 + sizeof(related<Base, Leaf>) + related<Base, Leaf>::value;        // 2
    return total * 10 + kind(Leaf{}) + std::is_base_of<Element<int>, Element<int> >::value;
}
'''),
)
ADMITTED = (
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D;template<class T>struct X:I<bool,__is_base_of(B,T)>{};struct D:B{};int run(){return X<D>::v;}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D;template<class T>struct X:I<bool,__is_base_of(B,T)>{};int run(){X<D>*p=0;return p==0;}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};template<class A,class C>struct X:I<bool,__is_base_of(A,C)>{};struct B{};struct D:B{};int run(){return X<B,D>::v*100+X<D,B>::v*10+X<const D,D>::v;}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};template<class A,class C>struct X:I<bool,__is_base_of(A,C)>{};struct B{};struct D:B{};int run(){return sizeof(X<B,D>);}',
    'template<int N>struct A{int x;};template<int N>struct D:A<N>{};int run(){return 1;}',
    'template<int N>struct A{enum{K=N};};template<int N>struct D:A<N>{};int run(){return D<3>::K*10+D<4>::K;}',
    'template<int N>struct A{enum{K=N};};template<class T>struct D:A<sizeof(T)>{};int run(){return D<int>::K*10+D<char>::K;}',
    'template<class T>struct A{};template<class T>struct D:A<D<T> >{};int f(const A<D<int> >&){return 4;}int run(){return f(D<int>{});}',
    'template<class T>struct A{};template<class T>struct D:A<T*>{};int f(const A<int*>&){return 4;}int run(){return f(D<int>{});}',
    'template<class T>struct A{};template<class T>struct D:A<const T>{};int f(const A<const int>&){return 4;}int f(const A<int>&){return 5;}int run(){return f(D<int>{});}',
    'template<class T>struct A{using type=T;};template<class T>struct B:A<typename A<T>::type>{};int run(){B<int>::type x=3;return x;}',
    'template<class T>struct A{int f(){return 3;}};template<class T>struct B:A<T>{};int run(){B<int> b;return b.f();}',
    'template<class T>struct A;template<class T>struct B:A<T>{};int run(){return 3;}',
    'template<class T>struct A{};template<class T>struct B:A<T>{};int g(const A<int>*){return 3;}int run(){B<int> b;return g(&b);}',
    'template<class T>struct A{enum{K=1};};template<>struct A<int>{enum{K=2};};template<class T>struct B:A<T>{};int run(){return B<int>::K*10+B<char>::K;}',
    'template<class T>struct A{enum{K=1};};template<class T>struct B:A<T>{};template<>struct A<int>{enum{K=2};};int run(){return B<int>::K*10+B<char>::K;}',
    'template<class T,class U>struct A{enum{K=1};};template<class T>struct A<T,T>{enum{K=2};};template<class T>struct B:A<T,int>{};int run(){return B<int>::K*10+B<char>::K;}',
    'template<class T>struct B:B<T*>{};int run(){return 3;}',
    'namespace n{template<class T>struct A{enum{K=3};};}template<class T>struct B:n::A<T>{};int run(){return B<int>::K;}',
    'template<class T>struct A{};template<class T>struct B:A<T>{};template<class T>int f(T const&a,const A<int>&){return a;}int run(){return f(3,B<int>{});}',
    'struct B{};struct D:B{};int run(){return __is_base_of(B,D)*10+__is_base_of(D,B);}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{};int run(){return X<D>::v*10+X<int>::v;}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<int,__is_base_of(B,T)>{};int run(){return X<D>::v;}',
    'template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{};int f(const I<bool,true>&){return 1;}int f(const I<bool,false>&){return 2;}int run(){return f(X<D>{})*10+f(X<int>{});}',
    'template<class T>struct A{enum{K=1};};template<class T>struct B:A<T>{};int run(){return B<B<int> >::K;}',
)
INVALID = (
    ('int run(){return __is_base_of(int);}', 'cpp.unsupported.syntax'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D;template<class T>struct X:I<bool,__is_base_of(B,T)>{};int run(){return X<D>::v;}', 'cpp.incomplete-class'),
    ('template<class T>struct A;template<class T>struct B:A<T>{};int run(){B<int> b;return 3;}', 'cpp.incomplete-class'),
    ('template<class T>struct A{private:enum{K=3};};template<class T>struct B:A<T>{};int run(){return B<int>::K;}', 'cpp.member-access'),
    ('template<class T>struct A{enum{K=3};};template<class T>class B:A<T>{};int run(){return B<int>::K;}', 'cpp.member-access'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:private I<bool,__is_base_of(B,T)>{};int run(){return X<D>::v;}', 'cpp.member-access'),
    ('template<class T>struct B:B<T>{};int run(){B<int> b;return 3;}', 'cpp.incomplete-class'),
    ('template<class T>struct B:B<T*>{};int run(){B<int> b;return 3;}', 'cpp.unsupported.base-classes'),
    ('template<class T>struct A;template<class T>struct B:A<T>{};template<class T>struct A:B<T>{};int run(){B<int> b;return 3;}', 'cpp.incomplete-class'),
    ('template<class T>struct A;template<class T>struct B:A<T*>{};template<class T>struct A:B<T>{};int run(){B<int> b;return 3;}', 'cpp.unsupported.base-classes'),
)
GAPS = (
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{static int g(){return 1;}};int run(){return X<D>::g();}', 'cpp.unsupported.base-classes'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{int v;};int run(){X<D> x;x.v=3;return x.v;}', 'cpp.unsupported.base-classes'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{using Z=int;};int run(){return X<D>::v;}', 'cpp.unsupported.base-classes'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>{};template<class T>struct Y:X<T>{};int run(){return Y<D>::v;}', 'cpp.unsupported.base-classes'),
    ('template<int N>struct A{int x;};template<int N>struct D:A<N>{};int run(){D<3> d;d.x=3;return d.x;}', 'cpp.unsupported.base-classes'),
    ('template<int N>struct A{enum{K=N};};template<int N>struct D:A<N+1>{};int run(){return D<3>::K*10+D<4>::K;}', 'cpp.unsupported.base-classes'),
    ('template<class T>struct A{};template<class T>struct B:A<T>{};template<class T>struct D:B<T>{};int f(const A<int>&){return 4;}int f(const B<int>&){return 5;}int run(){return f(D<int>{})*10+f(A<int>{});}', 'cpp.unsupported.base-classes'),
    ('template<class T>struct A{A(){}};template<class T>struct B:A<T>{};int run(){B<int> b;return 3;}', 'cpp.unsupported.base-classes'),
    ('template<class T>struct A{virtual int f(){return 3;}};template<class T>struct B:A<T>{};int run(){B<int> b;return b.f();}', 'cpp.unsupported.virtual-functions'),
    ('template<class T>struct A{static int f(){return 3;}};template<class T>struct B:A<T>{};int run(){return B<int>::f();}', 'cpp.unsupported.class-templates'),
    ('template<class T>struct B:T{};struct E{enum{K=3};};int run(){return B<E>::K;}', 'cpp.unsupported.class-templates'),
    ('template<class T,T q>struct I{static constexpr T v=q;using type=T;};struct B{};struct D:B{};template<class T>struct X:I<bool,__is_base_of(B,T)>,B{};int run(){return 1;}', 'cpp.unsupported.base-classes'),
)


def units(source, target='arm64-apple-darwin'):
    return (('bases.cpp', preprocess_cpp(source, target_triple=target, source_name='bases.cpp')),)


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
    assert run_reference_cpp((('bases.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output
