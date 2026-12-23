"""Calls of constexpr member functions in constant expressions.

N4659 [expr.const]/2: a call is a constant expression when the evaluation of
the body is. A static member function needs no object. A non-static one does
not read its object unless it uses a data member, so a call through a named
object of an empty class is constant, and one through a pointer or a reference
of unknown value is not. The same rule covers a parameter of an empty class.
GAPS are valid C++17 that is not implemented.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('static-members-later-in-the-class', 42, '''
struct C{static constexpr int k=16;static constexpr int f(int n){return n*k;}static constexpr int g(int n){return f(n)+later(n);}static constexpr int later(int n){if(n>3)return n;return 0;}};
static_assert(C::f(2)==32);
static_assert(C::g(4)==68);
static int check(){int a[C::f(1)];return sizeof(a)/sizeof(int)-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('static-member-templates', 42, '''
struct C{static constexpr int k=16;template<int L>static constexpr inline int f(int n){return ((n/L)>=4?k:8)*(n<k?n:k);}template<class T>static constexpr int s(){return 2*g(sizeof(T));}static constexpr int g(int n){return 64/n;}template<class T,int L>static constexpr int b(int n){return s<T>()+f<L>(n)+n;}};
static_assert(C::f<2>(8)==128);
static_assert(C::b<short,1>(4)==132);
static int check(){int n=8;if(C::f<2>(n)!=128)return 1;int a[C::b<int,1>(4)];return sizeof(a)/sizeof(int)-(32+64+4);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-template', 42, '''
template<class T>struct B{static constexpr int f(int n){return n+sizeof(T);}template<int K>static constexpr int g(int n){return f(n)*K;}};
static_assert(B<int>::f(1)==5);
static_assert(B<char>::g<3>(1)==6);
static int check(){return B<long>::g<2>(1)-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('data-member-is-not-read', 42, '''
struct C{int v;constexpr int get()const{return v;}static constexpr int f(){return 3;}};
static int check(){C c{5};static_assert(c.f()==3);int a[c.f()];return c.get()+sizeof(a)/sizeof(int)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-templates', 42, '''
struct C{template<class T>static constexpr T f(T n){return n+1;}template<class T>constexpr T h(T n)const{return n+f(n);}};
static_assert(C::f(1)==2);
static int check(){C c;return c.h(2)-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('object-expression-is-evaluated', 42, '''
int calls=0;
struct C{static constexpr int f(int n){return n;}C&me(){calls++;return*this;}};
static int check(){C c;C&r=c;C*p=&c;int a=c.me().f(2);if(calls!=1||a!=2)return 1;if(r.f(3)!=3||p->f(4)!=4)return 2;return c.f(0);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('nested-classes-and-default-arguments', 42, '''
struct O{struct I{static constexpr int g(){return O::h()+1;}int a=g();};static constexpr int h(){return 4;}static int d(int x=I::g()){return x;}};
static_assert(O::I::g()==5);
static int check(){O::I i;return i.a+O::d()-10;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('recursive-class-template', 42, '''
template<int N>struct F{static constexpr int v(){return N*F<N-1>::v();}};
template<>struct F<0>{static constexpr int v(){return 1;}};
static_assert(F<5>::v()==120);
static int check(){int a[F<3>::v()];return sizeof(a)/4-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('address-of-a-local', 42, '''
struct C{template<class T>static constexpr T f(T n){return n+1;}};
static int check(){int x=3;constexpr int k=C::f(4);int(*q)(int)=nullptr;return C::f(x)+k-9+(q!=nullptr);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('namespace-class-template', 42, '''
namespace a{template<class T>struct C{template<unsigned long L>static constexpr inline unsigned long f(unsigned long n){return n/L*sizeof(T);}static constexpr unsigned long m(unsigned long n){return f<2>(n)+1;}};}
static_assert(a::C<short>::m(8)==9);
static int check(){unsigned long n=8;return a::C<short>::m(n)+a::C<int>::f<4>(n)-17;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('object-of-an-empty-class', 42, '''
struct S{constexpr S()=default;constexpr int n()const{return 4;}constexpr int m()const{return n()*2;}template<class T>constexpr int k()const{return sizeof(T)+m();}constexpr int p(int a)const{return a>1?a*p(a-1):1;}};
template<int N>int id(){return N;}
template<class D>int f(D d){int a[d.m()];constexpr int q=d.n();return sizeof(a)/4+q+id<d.p(4)>()+id<d.template k<short>()>();}
static int check(){S s;static_assert(s.m()==8);constexpr int e=s.k<char>();int b[s.n()];return f(s)+e+sizeof(b)-(8+4+24+10+9+16);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('bases', 42, '''
struct B{constexpr int n()const{return 4;}};
struct D:B{constexpr int m()const{return n()+1;}};
template<class T>struct E:T{constexpr int z()const{return T::n()+this->m();}};
static int check(){E<D> e;constexpr int a=e.n()+e.m()+e.z();return a-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('temporary', 42, '''
struct S{constexpr int n()const{return 4;}};
static int check(){constexpr int a=S().n()+S{}.n();int b[S().n()];return a-8+sizeof(b)-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-class-parameters', 42, '''
typedef unsigned long U;
template<class T,U N>struct Sm{static constexpr U k=N;constexpr U m()const{return N;}};
template<class D>constexpr U Mx(D){return D::k;}
template<class D>constexpr U My(D d){return d.m()+Mx(d);}
template<class D>int f(D d){constexpr U a=Mx(d);constexpr U b=My(d)/2;constexpr U c=Mx(D());int z[b];return a+b+c+sizeof(z)/sizeof(int);}
static int check(){Sm<int,4>s;constexpr U q=Mx(s);constexpr U r=Mx(Sm<char,3>());return f(s)-16+q-4+r-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct C{static constexpr int f(int n){return n;}static_assert(f(1)==1);};int main(){return 0;}', 'cpp.nonconstant-static-assert'),
    ('struct C{static int f(int n){return n;}};static_assert(C::f(1)==1);int main(){return 0;}', 'cpp.nonconstant-static-assert'),
    ('struct C{private:static constexpr int f(int n){return n;}};static_assert(C::f(1)==1);int main(){return 0;}', 'cpp.member-access'),
    ('struct C{template<class T>static constexpr T f(T n){return n+1;}static_assert(f(1)==2);};int main(){return 0;}', 'cpp.nonconstant-static-assert'),
    ('struct C{template<class T>static constexpr T f(T n){return T::x;}template<class T>static T u(T n){return n;}};static_assert(C::u(1)==1);int main(){return 0;}', 'cpp.nonconstant-static-assert'),
    ('struct S{constexpr int n()const{return 4;}int g()const{constexpr int a=n();return a;}};int main(){S s;return s.g();}', 'cpp.unsupported.dynamic-initialization'),
    ('struct S{int v;constexpr int n()const{return v;}};int main(){S s={3};constexpr int a=s.n();return a;}', 'cpp.unsupported.dynamic-initialization'),
    ('struct S{constexpr int n()const{return 4;}};int f(const S&s){constexpr int a=s.n();return a;}int main(){S s;return f(s);}', 'cpp.unsupported.dynamic-initialization'),
    ('struct S{constexpr int n()const{return 4;}};int main(){S s;S*p=&s;constexpr int a=p->n();return a;}', 'cpp.unsupported.dynamic-initialization'),
    ('struct D{static constexpr int k=2;int v;};constexpr int f(D d){return d.k;}int main(){D d;d.v=1;constexpr int a=f(d);return a-2;}', 'cpp.unsupported.dynamic-initialization'),
    ('struct D{static constexpr int k=2;};constexpr int f(D d){return d.k;}int g(const D&d){constexpr int a=f(d);return a-2;}int main(){D d;return g(d);}', 'cpp.unsupported.dynamic-initialization'),
    ('struct D{static constexpr int k=2;};constexpr int f(D d){return d.k;}int g(D*d){constexpr int a=f(*d);return a-2;}int main(){D d;return g(&d);}', 'cpp.unsupported.dynamic-initialization'),
]
GAPS = [
]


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
