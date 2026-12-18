"""Free function templates whose bodies are bound once per specialization.

N4659 [temp.res], [temp.dep], [temp.param]/9, [temp.deduct], [stmt.if]/2,
[dcl.dcl]/6, [except.spec].
https://timsong-cpp.github.io/cppwp/n4659/temp.dep
An `inline`, `static` or `constexpr` template, one with default template
arguments or one with a `const T&` parameter keeps its body until it is used.
A nondependent name is still looked up where the template is defined; only
argument-dependent lookup sees later declarations. A discarded `if constexpr`
branch is not instantiated. `noexcept` needs a body that is proven not to
throw. NumPy's `np::BitCast` and `np::half_private::FromFloatBits` have this
shape; the programs below are original.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('bit-cast-defaults-and-overloads', 42, r'''
extern "C" void*memcpy(void*to,const void*from,unsigned long size){
 char*d=static_cast<char*>(to);const char*s=static_cast<const char*>(from);
 for(unsigned long i=0;i<size;++i)d[i]=s[i];return to;}
using uint32_t=unsigned;using uint64_t=unsigned long;
typedef unsigned short u16;
static int log=0;
int late(long){return 7;}
namespace np{
 struct H{H()=default;explicit H(int v):b((u16)v){}u16 bits()const{return b;}bool operator==(H o)const{return b==o.b;} private:u16 b;};
 template<typename To,typename From> inline To BitCast(const From &from) noexcept{static_assert(sizeof(To)==sizeof(From),"size");To to;memcpy(&to,&from,sizeof(from));return to;}
 template<bool up=true,int step=3,typename T=long> inline T add(int x){if constexpr(up){T r=x,q=step;return r+q;}else{return x-step;}}
 template<typename T> static T twice(T v){T r=v+v;return r;}
 template<typename T> inline int pick(uint32_t a){return (int)sizeof(T)*100+(int)a;}
 inline int pick(uint64_t a){return -(int)a;}
 template<typename T> inline int uses_late(T v){return late(v);}
 template<typename T> inline T fact(T n){return n<=1?1:n*fact(n-1);}
 template<typename T> inline T &ref(T *p,int i){return p[i];}
 constexpr int sq(int x){return x*x;}
 constexpr int kTen=10; constexpr unsigned kMask=1u<<kTen;
}
int late(int){return 9;}
enum E{e0,e1=5};
template<class T> inline int val(const T&x){return (int)x;}
int cpp_test_entry(){
 using namespace np;
 if(BitCast<uint32_t>(1.0f)!=0x3f800000u)return 1; float f=2; if(BitCast<uint32_t>(f)!=0x40000000u)return 2;
 if(BitCast<u16>(H(77))!=77)return 3; H h=BitCast<H>((u16)5); if(h.bits()!=5)return 4; if(!(BitCast<H>(h)==H(5)))return 5;
 if(BitCast<double>(BitCast<uint64_t>(3.5))!=3.5)return 6;
 if(add(4)!=7)return 7; if(add<false>(4)!=1)return 8; if(add<true,9>(1)!=10)return 9; if(sizeof(add<true,1,char>(1))!=1)return 10;
 if(twice(4)!=8||twice(1.25)!=2.5)return 11; if(pick<double>(3)!=803)return 12; if(pick((uint64_t)6)!=-6)return 13;
 if(uses_late(1)!=7)return 14; if(fact(5)!=120||fact(5L)!=120)return 15;
 int a[3]={1,2,3}; ref(a,1)=9; if(a[1]!=9)return 16; if(sq(kTen)!=100||kMask!=1024)return 17; int arr[kTen]; if(sizeof(arr)!=40)return 18;
 if(val(e1)!=5||val('a')!=97||val(a[2])!=3)return 19;
 return 42;}'''),
    ('default-arguments-and-static-templates', 13421, r'''
template<int N=1> int g(){return N;}
template<class T=int> int h(){return sizeof(T);}
template<class T>static int k(T n){return n+sizeof(T);}
template<class T>const T&id(const T&x){return x;}
int cpp_test_entry(){long v=9;return g()*10000+g<3>()*1000+h()*100+h<char>()*10+k('\1')+int(id(v));}'''),
    ('class-arguments-by-value-and-const-reference', 18, r'''
struct S{int n;};template<class T>T same(T v){return v;}template<class T>inline T tw(const T&v){T c=v;return c;}
int cpp_test_entry(){S s{5};S t=tw(s);return t.n+tw(6)+tw<long>(7);}'''),
    ('discarded-branches', 1010508, r'''
template<bool g> int pick(int x){if constexpr(g){return x+1;}else{return x*2;}}
template<class T> inline int kind(T v){if constexpr(sizeof(T)==1)return 1;else if constexpr(sizeof(T)==8){return int(v)+8;}else{for(int i=0;i<2;++i){if(v[i])return v[0];}do{--v;}while(v[0]);return 0;}}
int cpp_test_entry(){return pick<true>(4)*100+pick<false>(4)+kind('x')*10000+kind(2L)*100000;}'''),
    ('const-reference-binds-a-converted-constant', 43003, r'''
int f(const int&x){return x+1;}int f(long){return -5;}
int h(const int*const&p){return *p;}
int cpp_test_entry(){int n=8;int*p=&n;return f(42)*1000+h(p)+f(7L);}'''),
    ('later-using-directive-does-not-change-the-definition', 1, r'''
namespace A{int pick(long){return 1;}}
using A::pick;
template<class T> inline int f(T){return pick(1);}
namespace B{int pick(int){return 2;}}
using namespace B;
int cpp_test_entry(){return f(0);}'''),
)
INVALID = (
    ('static-assert-of-a-specialization',
     'template<class T> inline int f(T x){static_assert(sizeof(T)==8,"eight");return 1;}int g(){return f(1);}'),
    ('undeduced-parameter',
     'template<class T> inline int f(){return 1;}int g(){return f();}'),
    ('nondependent-name-declared-later',
     'template<class T> inline int f(T x){return g(1);}int g(int n){return n;}int h(){return f(1);}'),
    ('write-through-const-reference',
     'template<class T> inline void f(const T&x){x=1;}void g(){f(1);}'),
    ('member-of-a-scalar-specialization',
     'template<class T> inline int f(T x){return x.n;}int g(){return f(1);}'),
    ('too-many-arguments',
     'template<bool B=true,class T> inline int f(T x){return B;}int g(){return f<false,int,int>(1);}'),
)
# Valid C++17 that must stay diagnosed, never miscompiled.
GAPS = (
    ('unproven-noexcept',
     'int g(int);template<class T> inline T f(T x) noexcept{return g(x);}int h(){return f(1);}',
     'cpp.unsupported.exceptions'),
)


def units(source):
    return (('unit.cpp', source),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    assert compile_host_cpp(units(source)) == compile_host_cpp(units(source))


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
    assert run_reference_cpp(units(source), tmp_path) == expected


@pytest.mark.parametrize('name,source', INVALID, ids=[row[0] for row in INVALID])
def test_invalid_programs_are_rejected(name, source):
    with pytest.raises(CppDiagnostic):
        CppParser(target_triple='arm64-apple-darwin').parse(source)


@pytest.mark.parametrize('name,source', INVALID, ids=[row[0] for row in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_them_too(name, source, tmp_path):
    assert reference_rejects(units(source), tmp_path)


@pytest.mark.parametrize('name,source,code', GAPS, ids=[row[0] for row in GAPS])
def test_unimplemented_forms_stay_diagnosed(name, source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code
