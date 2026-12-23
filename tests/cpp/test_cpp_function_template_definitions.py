"""Default arguments and bodies of function templates, bound for each specialization.

N4659 [dcl.fct.default], [temp.deduct.call]: a default is bound when a call
uses it, in the scope of the declaration that gives it, and the parameters
that it covers take no part in deduction. A body can declare arrays, pointers
and constants of dependent types. GAPS are valid C++17 that is not implemented.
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
    ('defaults-from-the-template-parameters', 42, '''
template<class T>T sum(T a,T b=T(3),T c=sizeof(T)){return a+b+c;}
static int check(){if(sum(1)!=8||sum(1.5)!=12.5||sum(1,1)!=6)return 2;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('defaults-are-evaluated-for-each-call', 42, '''
static int k=4;
static int next(){return k++;}
template<class T,int N=2>static T f(T a,int b=N,int c=next()){return a*100+b*10+c;}
static int check(){if(f(1)!=124||f(1)!=125||f(1,3,4)!=134||f<int,7>(1,8,0)!=180||f<int,7>(0)!=76)return 3;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('null-pointer-defaults', 42, '''
using P=void*(*)(void*,unsigned long);
static unsigned long h(unsigned long n,P p=nullptr,void*q=nullptr){return p?1:q?2:n;}
static int check(){char b[4];if(h(3)!=3||h(1,nullptr,b)!=2)return 4;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('null-pointer-defaults-of-templates', 42, '''
template<class T> int f(T *p=nullptr);
template<class T>int g(T*p=nullptr){return p==nullptr;}
static int check(){int x;return g<int>()-1+g(&x);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('default-of-an-earlier-declaration', 42, '''
namespace N{const int z=5;template<class T>int g(T a,int b=z);template<class T>int g(T a,int b){return a+b;}}
static int check(){if(N::g(2)!=7)return 5;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('call-before-the-definition', 42, '''
template<class T>int g(T a,int b=5);
int k(){return g(1);}
template<class U>int g(U a,int b){return a+b;}
template<class T>int g(T a,T b,int c){return 9;}
static int check(){return k()-6+g(1,2,3)-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('explicit-specialization', 42, '''
template<class T>int f(T a,int b=1){return b;}
template<>int f(char a,int b){return b+5;}
int g(int);
template<class T>int k(T a,int b=g(1)){return b;}
int g(int x){return x+1;}
int g(char)=delete;
static int check(){return f('a')*10+f(1)-61+k(1)-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('unused-default-is-not-bound', 42, '''
template<class T>int f(T a,int b=T::none){return a+b;}
static int check(){return f(3,4)-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('explicit-argument', 42, '''
template<class T>int f(T a=5){return a;}
static int check(){return f<int>()-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('aligned-pointer', 42, '''
#include <cstdint>
template<typename T>static inline constexpr bool al(T*p,unsigned long a=16){return reinterpret_cast<uintptr_t>(p)%a==0;}
static int check(){char b0[64];char*b=b0+(16-(unsigned long)b0%16)%16;if(!al(b))return 1;if(al(b+8))return 2;if(!al(b+8,8))return 3;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('constants-and-arrays', 42, '''
template<class V>V x3(const V a,const V b){const V c=a^b;return c;}
template<class T>int arr(T v){char s[8]={1,2};T t[3]={v,v};T*q=t;return s[1]+q[1]+sizeof(s);}
static int check(){return x3(5,1)-4+arr(3)-13;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('array-with-a-deduced-bound', 42, '''
template<class T>int f(T x){int a[]={1,2};return a[0]+a[1]+x+sizeof(a);}
static int check(){return f(1)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('dependent-array-bound', 42, '''
template<int N> int f(){int values[N];return sizeof(values);}
static int check(){return f<3>()-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pointer-to-a-parameter', 42, '''
template<class T>T f(T value){T*local=&value;return*local;}
template<class T>T g(T value){const T local=value;return local;}
static int check(){return f(3)-3+g(4.5)-4.5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-class-parameter', 42, '''
struct E{};
template<class T>int f(T t,int a){T*p=&t;return p==&t?a:0;}
static int check(){return f(E{},3)-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('thread-local-object', 42, '''
struct S{int f(){thread_local int n=0;return ++n;}};
static int check(){S s;s.f();return s.f()-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('dependent-member-type', 42, '''
template<int N>struct S{using type=int;};
template<>struct S<3>{using type=char;};
template<int N>struct W{using type=typename S<N+1>::type;};
static int check(){return sizeof(W<2>::type)*10+sizeof(W<3>::type)-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('result-from-an-expression', 42, '''
template<class T> auto f(T x)->decltype(x+1){return x+1;}
static int check(){return f(2)-3+sizeof(f('a'))-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('result-with-a-dependent-argument', 42, '''
template<unsigned long N> struct S{int k(){return N;}};
template<class T> S<sizeof(T)> f(){return S<sizeof(T)>();}
static int check(){return f<int>().k()-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('result-from-two-parameters', 42, '''
template<class T,class U>auto mul(T a,U b)->decltype(a*b){return a*b;}
static int check(){return mul(1,2)-2+mul(3,1.5)*2-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('omitted-dependent-argument', 42, '''
template<class T,int N=16/sizeof(T)>struct V{typedef T E;T r[N];};
template<class T>int f(V<T>v){return v.r[3];}
static int check(){V<int>a;a.r[3]=5;return f(a)-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('argument-from-a-call', 42, '''
template<class T,int N>struct V{typedef T E;T r[N];};
struct Q{static constexpr int n=4;};
template<class D>constexpr int lanes(D){return D::n;}
template<class D,class T>static int f(D,V<T,lanes(D())>v){return v.r[2];}
static int check(){V<int,4>a;a.r[2]=6;return f(Q(),a)-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('template<class T>int f(T a,int b=T::none){return 1;}int main(){return f(3);}', 'cpp.not-a-namespace'),
    ('template<class T>int f(T a=5){return a;}int main(){return f();}', 'cpp.no-viable-overload'),
    ('template<class T>int f(T a,int b=1){return 1;}template<class T>int f(T a){return 2;}int main(){return f(1);}', 'cpp.ambiguous-overload'),
    ('template<class T>int g(T a,int b=5);template<class T>int g(T a,int b=6){return a+b;}int main(){return g(1);}', 'cpp.default-argument-redefinition'),
    ('template<class T>int g(T a=1,int b);int main(){return 0;}', 'cpp.default-argument-trailing'),
]
GAPS = [
    ('template<class T>struct B{int v;B(int x):v(x){}~B(){}};template<class T>int g(T a,const B<T>&b=B<T>(5)){return a+b.v;}int main(){return g(1)-6;}', 'cpp.unsupported.default-argument-context'),
    ("template<class T>int f(T x){static int a[]={42};return a[0]+=x;}int main(){f(1);return f(1)-44+f('a')-42-'a';}", 'cpp.unsupported.static-initialization-analysis'),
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
