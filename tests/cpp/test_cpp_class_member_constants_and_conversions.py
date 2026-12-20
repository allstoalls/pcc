"""Conversion functions, comparison operators and constant static members.

N4659 [class.conv.fct], [over.binary], [class.static.data]/3, [dcl.constexpr],
[temp.static]. https://timsong-cpp.github.io/cppwp/n4659/class.conv.fct
An explicit conversion function to an arithmetic type is used by a cast to that
type. A `static constexpr` integral member is used by value. Where the target
has no weak data definitions (Mach-O) the same holds for the static members of
class templates and for inline variable templates: their value is used, and
taking their address or binding a reference to them is diagnosed. NumPy's
`np::Half` and `np::FloatStatus` have this shape; the programs are original.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('template-assignment-sequencing', 42, r'''
template<class T> struct Owner {
    T value;
    Owner &operator=(const Owner &other) { value = other.value; return *this; }
    Owner &operator=(const T *p) { value = *p; return *this; }
};
int trace = 0;
const Owner<int> &right(const Owner<int> &b) { trace = trace*10 + 1; return b; }
Owner<int> &left(Owner<int> &a, Owner<int> &b) { trace = trace*10 + 2; b.value = 40; return a; }
int cpp_test_entry() {
    Owner<int> a{1}, b{2};
    Owner<int> &result = (left(a, b) = right(b));
    if (&result != &a || trace != 12 || a.value != 40) return 1;
    const int v = 2;
    b = &v;
    return a.value + b.value;
}
'''),
    ('contextual-bool', 42, r'''
struct Choice {
    int *calls;
    bool state;
    explicit operator bool() const { ++*calls; return state; }
    explicit operator int() const { return 100; }
};
int cpp_test_entry() {
    int calls = 0;
    const Choice yes{&calls, true}, no{&calls, false};
    if (no && yes) return 1;
    if (!(yes || no)) return 2;
    if (calls != 2) return 3;
    if (!yes || no) return 4;
    bool direct(yes);
    if (!direct || calls != 5) return 5;
    int result = yes ? 36 : 0;
    return result + calls;
}
'''),
    ('negation-prefers-member', 42, r'''
struct Choice {
    int n;
    explicit operator bool() const { return true; }
    bool operator!() const { return true; }
};
int cpp_test_entry() { const Choice c{42}; return !c ? c.n : 1; }
'''),
    ('explicit-conversions-and-comparisons', 227, r'''
typedef unsigned short u16; typedef unsigned int u32;
namespace np{ class Half final{public: Half()=default;
 inline explicit Half(float f){bits_=(u16)(f*4);} inline explicit Half(double d){bits_=(u16)(d*8);}
 inline explicit operator float()const{return bits_/4.0f;} explicit operator double()const{return bits_/8.0;}
 static constexpr Half FromBits(u16 b){Half h{};h.bits_=b;return h;}
 constexpr u16 Bits()const{return bits_;}
 constexpr bool operator==(Half r)const{return !(IsNaN()||r.IsNaN())&&Equal(r);}
 constexpr bool operator<(Half r)const{return Less(r);} constexpr bool operator<=(Half r)const{return Less(r)||Equal(r);}
 constexpr bool operator>(Half r)const{return r<*this;} constexpr bool operator>=(Half r)const{return r<=*this;}
 constexpr bool operator!=(Half r)const{return !(*this==r);}
 constexpr bool Less(Half r)const{u32 a=static_cast<u32>(bits_),b=static_cast<u32>(r.bits_);return a<b;}
 constexpr bool Equal(Half r)const{u16 a=bits_,b=r.bits_;return a==b;}
 constexpr bool IsNaN()const{return bits_==0x7fffu;}
private: u16 bits_;};}
using np::Half;
int cpp_test_entry(){
 if(Half(2.5f).Bits()!=10)return 1; if(Half(2.5).Bits()!=20)return 2;
 if(static_cast<float>(Half::FromBits(6))!=1.5f)return 3; if((double)Half::FromBits(6)!=0.75)return 4; if(float(Half(3.0f))!=3)return 5;
 Half a=Half::FromBits(3),b=Half::FromBits(4),n=Half::FromBits(0x7fff);
 int r=0; r=r*2+(a==b);r=r*2+(a!=b);r=r*2+(a<b);r=r*2+(a<=b);r=r*2+(a>b);r=r*2+(a>=b);r=r*2+(n==n);r=r*2+(Half::FromBits(3)==a);r=r*2+(n!=n);
 return r;}'''),
    ('static-constants-and-if-constexpr', 508, r'''
static int raised=0; static int flags=5;
int fetest(int m){return flags&m;} int feraise(int m){raised|=m;return 0;} int feclear(int m){flags&=~m;return 0;}
class St{public: static constexpr int kA=1; static constexpr int kB=2; constexpr static unsigned long kBig=1UL<<40; static constexpr bool kYes=true;
 static constexpr int kAll=(kA|kB|4); static constexpr int kNone=0;
 St(bool c=true):clear_(c){if constexpr(kAll!=0){s_=fetest(kAll);}else{s_=0;}}
 ~St(){if constexpr(kAll!=0){if(s_!=0&&clear_){feclear(kAll);}}}
 constexpr bool IsA()const{return (s_&kA)!=0;} constexpr bool IsB()const{return (s_&kB)!=0;}
 static void RaiseB(){if constexpr(kB!=0){feraise(kB);}} static void RaiseNone(){if constexpr(kNone!=0)feraise(64);else raised|=8;}
private: bool clear_; int s_;};
template<bool g> int pick(int x){if constexpr(g){return x+1;}else{return x*2;}}
int cpp_test_entry(){
 {St s(false); if(!s.IsA()||s.IsB())return 1; if(flags!=5)return 2;} {St s; } if(flags!=0)return 3;
 St::RaiseB();St::RaiseNone(); if(raised!=10)return 4;
 if(St::kBig>>40!=1)return 5; int a[St::kAll]; if(sizeof(a)!=7*sizeof(int))return 6; St q(false); if(q.kA+St::kB!=3)return 7;
 if(!St::kYes)return 8; switch(2){case St::kB:break;default:return 9;}
 return pick<true>(4)*100+pick<false>(4);}'''),
    ('inline-constants-of-templates', 8871, r'''
template<class T> inline constexpr int width=sizeof(T);
template<class T,T v> struct constant{static constexpr T value=v;};
int cpp_test_entry(){int a[width<short>];return width<double>*1000+sizeof(a)*100+constant<int,7>::value*10+constant<bool,true>::value;}'''),
    ('objects-of-constants-of-templates', 83817, r'''
template<class T> inline constexpr int width=sizeof(T);
template<class T,T v> struct constant{static constexpr T value=v;};
const int*p(){return &width<double>;} const int*q(){return &constant<int,3>::value;}
int read(const int&r){return r;}
int cpp_test_entry(){return *p()*10000+*q()*1000+read(width<double>)*100+(p()==&width<double>)*10+read(constant<int,7>::value);}'''),
)
INVALID = (
    ('explicit-bool-copy', 'struct S{int i;explicit operator bool()const{return true;}};void f(S s){bool v=s;}'),
    ('explicit-bool-return', 'struct S{int i;explicit operator bool()const{return true;}};bool f(S s){return s;}'),
    ('explicit-int-is-not-bool', 'struct S{int i;explicit operator int()const{return 1;}};void f(S s){if(s){}}'),
    ('explicit-conversion-is-not-implicit',
     'struct S{int n;explicit operator int()const{return 1;}};int f(){S s{2};return s;}'),
    ('static-assert-in-a-namespace',
     'static_assert(sizeof(int)==2,"int");'),
    ('static-assert-in-a-class',
     'struct S{int n;static_assert(sizeof(int)==2,"member");};'),
    ('static-assert-in-a-block',
     'int f(){static_assert(1>2);return 0;}'),
    ('static-object-in-a-constexpr-function',
     'constexpr int f(int x){static int n=0;return n+x;}'),
    ('constexpr-object-without-initializer',
     'constexpr int k;'),
    ('constexpr-object-with-runtime-initializer',
     'int g();constexpr int k=g();'),
    ('comparison-operator-arity',
     'struct S{int n;bool operator==(S o,int x)const{return true;}};'),
    ('comparison-is-not-reversed',
     'struct S{int n;bool operator<(S o)const{return n<o.n;}};int f(){const S a{1};S b{2};return a>b;}'),
    ('static-constant-without-initializer',
     'struct S{static constexpr int k;};'),
    ('write-to-a-static-constant',
     'struct S{static constexpr int k=3;};void f(){S::k=4;}'),
)
# Valid C++17 that must stay diagnosed, never miscompiled.
GAPS = (
    ('address-of-a-static-constant',
     'struct S{static constexpr int k=3;};const int*p(){return &S::k;}',
     'cpp.unsupported.static-data-members'),
    ('reference-to-a-static-constant',
     'struct S{static constexpr int k=3;};int f(const int&r){return r;}int g(){return f(S::k);}',
     'cpp.unsupported.static-data-members'),
    ('address-of-a-conditional-static-constant',
     'struct S{static constexpr int k=3;static constexpr int m=4;};int f(int c){const int*q=&(c?S::k:S::m);return *q;}',
     'cpp.unsupported.static-data-members'),
    ('conversion-to-a-pointer',
     'struct S{int n;operator int*(){return &n;}};',
     'cpp.unsupported.classes'),
    ('conversion-defined-outside-its-class',
     'struct S{int n;explicit operator int()const;};S::operator int()const{return n;}',
     'cpp.unsupported.classes'),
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
