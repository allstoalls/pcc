"""Member function templates and member alias templates, bound for each specialization.

N4659 [temp.mem], [temp.deduct], [temp.over]: constraints in unnamed template
parameters and in the result, default arguments, conversion of the arguments,
operators, and alias templates as members, also of a base class or of a
specialization that a dependent name selects. An alias template-id names the
class whose static members, constants and enumerators it qualifies
([temp.alias]/2). GAPS are valid C++17 that is not implemented.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# [temp.dep.candidate] The definition sees no declaration of choose.
ADL_CALL = 'struct C{template<class T>int f(T a)const{return choose(a,a);}};'
UNUSED = ('struct C{template<class T>void bad(T a){a.nothing();}'
          'template<class T>int f(T a){return undeclared_name(a);}};int main(){return 0;}')


PROGRAMS = [
    ('adl-only-member-call', 42, ADL_CALL + '''
namespace N {struct Tag{}; int choose(Tag*,Tag*){return 42;}}
int cpp_test_entry(){C c;N::Tag x;return c.f(&x);}
'''),
    ('constraints-and-default-arguments', 42, '''
template<bool C,class T=void>struct En{};
template<class T>struct En<true,T>{typedef T type;};
template<bool C>using EnIf=typename En<C>::type;
template<class T,int N>struct V{typedef T E;T r[N];};
template<class T,int N>struct S{using Tt=T;enum{n=N};};
template<class D>using TF=typename D::Tt;
template<class T,int N>static V<T,N> zero(S<T,N>){V<T,N>v;for(int i=0;i<N;i++)v.r[i]=0;return v;}
template<class D>using Vec=decltype(zero(D()));
struct K{static constexpr bool is(){return true;}constexpr int lanes()const{return 2;}template<class D,EnIf<sizeof(TF<D>)==8>* =nullptr>inline Vec<D> set(D d,const TF<D>*k)const{Vec<D>v=zero(d);v.r[0]=k[0];v.r[1]=k[1];return v;}template<class D,EnIf<sizeof(TF<D>)==4>* =nullptr>inline Vec<D> set(D d,const TF<D>*k)const{Vec<D>v=zero(d);v.r[0]=k[1];v.r[1]=k[0];return v;}template<class D>int sum(D,const Vec<D>v)const{return int(v.r[0]*10+v.r[1]);}template<class T>int def(T a,int b=sizeof(T),T c=T(2))const{return int(a+b+c);}};
struct K2:public K{template<class D>int both(D d,const TF<D>*k)const{return sum(d,set(d,k));}};
static int check(){K2 k;long long a[2]={1,2};int b[2]={3,4};S<long long,2>d;S<int,2>e;if(k.sum(d,k.set(d,a))!=12)return 1;if(k.sum(e,k.set(e,b))!=43)return 2;if(k.both(e,b)!=43)return 3;if(k.def(1)!=7||k.def(1.5,1)!=4||k.def('a',1,'b')!='a'+1+'b')return 4;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('arrays-and-pointers-in-the-body', 42, '''
struct C{template<class T>inline int f(T a)const{T b[3]={a,a,a};const T*q=b;return static_cast<int>(q[2])+sizeof(b)/sizeof(b[0]);}};
static int check(){C c;return c.f(5.5)-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('function-pointer-member', 42, '''
struct C{using FP=int(*)(int);C(FP p):fn(p){}template<class T>int operator()(T a)const{return fn(int(a))+1;}private:FP fn;};
int dbl(int x){return 2*x;}
static int check(){C c(dbl);return c(4.5)-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('dependent-result-type', 42, '''
template<class T,int N>struct V{typedef T E;T r[N];};
template<class T,int N>struct S{constexpr S()=default;using Tt=T;static constexpr int n=N;};
template<class D>using TF=typename D::Tt;
template<class T,int N>static V<T,N> zero(S<T,N>){V<T,N>v;for(int i=0;i<N;i++)v.r[i]=0;return v;}
template<class D>using Vec=decltype(zero(D()));
struct K{template<class D>Vec<D> set(D d,const TF<D>*k)const{Vec<D>v=zero(d);v.r[0]=k[0];v.r[1]=k[1];return v;}template<class D>int sum(D,const Vec<D>v)const{return int(v.r[0]*10+v.r[1]);}};
static int check(){K k;long long a[2]={1,2};S<long long,2>d;if(k.sum(d,k.set(d,a))!=12)return 1;return 0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('call-operator', 42, '''
struct C{template<class T>int operator()(T a)const{return int(a)+1;}};
static int check(){C c;return c(4.5)-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('function-pointer-argument', 42, '''
struct S{ template<int (*f)(int)> int r(int x){return f(x)+1;} };
int g(int x){return x*3;}
static int check(){ S s; return s.r<g>(2)-7; }
int cpp_test_entry() { return 42 + check(); }
'''),
    ('conversion-in-the-body', 42, '''
template<class T>struct B{B(T v):v(v){}template<class U>U as()const{return (U)v/2;}T v;};
static int check(){B<int> b(3);return b.template as<double>()*2-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-class-arguments', 42, '''
struct E{};
struct C{template<class T>int f(T){return 1;}template<class T>int g(T a,int b){return sizeof(a)+b;}};
static int check(){C c;E e;return c.f(e)+c.f(E())+c.g(e,3)-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('operator-templates', 42, '''
struct F{template<class T,class U>bool operator()(T a,U b)const{return a<b;}template<class T>T*operator+(T*p)const{return p+1;}template<class T>int operator[](T a){return a+1;}};
static int check(){F f;int x[2]={1,2};if(!f(1,2.5)||f(3,2))return 1;return *(f+&x[0])+f[4]-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('default-arguments', 42, '''
struct C{template<class T>int def(T a,int b=sizeof(T),T c=T(2))const{return int(a+b+c);}template<class T>int d2(T a,int b=3)const{return int(a+b);}};
static int check(){C k;if(k.d2(1)!=4||k.d2('a',1)!='b')return 5;if(k.def(1)!=7)return 1;if(k.def(1.5,1)!=4)return 2;return k.def('a',1,'b')-('a'+1+'b');}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-keyword', 42, '''
struct S{template<class T>int k()const{return sizeof(T);}int j()const{return 1;}};
template<class D>int f(D d){return d.template k<short>()+d.template k<char>();}
static int check(){S s;return f(s)-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('selected-by-a-dependent-alias', 42, '''
template<bool C,class A,class B>struct IfT{using type=A;};
template<class A,class B>struct IfT<false,A,B>{using type=B;};
template<bool C,class A,class B>using If=typename IfT<C,A,B>::type;
struct Asc{static constexpr bool up(){return true;}};
struct Desc{static constexpr bool up(){return false;}};
template<class K>struct OA{using LaneType=K;static int f(){return 1;}};
template<class K>struct OD{using LaneType=K;static int f(){return 2;}};
template<class B>struct Lane:public B{int g()const{return B::f()+10;}};
template<class B>struct Lane2:public B{int g()const{return B::f()+20;}};
template<class K>struct Ad{template<class O>using Tr=Lane<If<O::up(),OA<K>,OD<K>>>;};
template<>struct Ad<short>{template<class O>using Tr=Lane2<If<O::up(),OA<int>,OD<int>>>;};
template<class B>struct Sh:public B{using X=B;};
template<class K,class O>using Mk=Sh<typename Ad<K>::template Tr<O>>;
template<class K,class O>int run(K*k,O){const Mk<K,O> st;using L=typename decltype(st)::LaneType;const L v=3;return st.g()*10+sizeof(v);}
static int check(){short s;long l;if(run(&l,Asc())!=118)return 1;if(run(&l,Desc())!=128)return 2;if(run(&s,Asc())!=214)return 3;return run(&s,Desc())-224;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('alias-members-of-a-base', 42, '''
struct C{template<class T>using P=T*;template<class T>using A=T[3];typedef int I;};
struct D:C{template<class T>using Q=P<const T>;};
static int check(){int x=4;C::P<int>p=&x;C::A<char>a;D::Q<int>q=&x;D::P<int>r=p;return *p+*q+*r+sizeof(a)-15;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('nested-member-types', 42, '''
template<class T>struct C{struct N{using type=T;enum{k=sizeof(T)};};typedef N M;};
static int check(){C<long>::N::type a=1;typename C<char>::M::type b=2;return sizeof(a)+sizeof(b)-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('members-through-an-alias', 42, '''
template<class T>struct M{static int f(){return sizeof(T);}static constexpr int k=3;enum{E=4};};
template<class T>using A=M<T>;
template<class T>using P=const M<T>;
static int check(){return A<int>::f()-4+A<char>::k-3+A<int>::E-4+P<short>::f()-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('alias-of-a-class', 42, '''
struct S{int v;static int f(){return 1;}};
template<class T>using A=T;
typedef S Q;
static int check(){return A<S>::f()-1+Q::f()-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('construction-through-an-alias', 42, '''
template<class T>struct M{T v;M():v(2){}M(T a):v(a){}};
template<class T>using A=M<T>;
template<class T>using I=T;
static int check(){A<int>a=A<int>();return A<int>(5).v-5+a.v-2+I<int>(7)-7+I<int>{3}-3+I<int>()+A<char>{'a'}.v-'a';}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('function-pointers-with-an-empty-class', 42, '''
typedef unsigned long U;
struct Tr{constexpr U k()const{return 2;}constexpr Tr()=default;};
template<class T,class V>int s2(T st,V*k,U n){constexpr U z=st.k();return k[0]+n*z;}
template<U N,class T,class V>int s8(T st,V*k,U n){return N*100+k[1]+n;}
template<class T,class V>int run(T st,V*k,U n){constexpr U m=4;using F=decltype(&s2<T,V>);const F fs[4]={nullptr,&s2<T,V>,&s8<1,T,V>,m>=8?&s8<8,T,V>:nullptr};if(fs[3]!=nullptr)return 9;return fs[n](st,k,n);}
static int check(){int k[2]={10,20};Tr t;return run(t,k,1)-12+run(t,k,2)-122;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('unknown-bound-array-argument', 42, '''
template<class T>struct P{typedef T E;E*p;};
template<class T>struct P<T[]>{typedef T E;E*p;int k(){return 2;}};
template<class T>P<T[]>mk(T*a){P<T[]>r;r.p=a;return r;}
template<class T>int gt(P<T[]>a){return sizeof(T);}
template<class T>int gt(P<T[3]>a){return 100;}
static int check(){int x[2]={5,6};P<int[]>q=mk(x);return q.p[1]+q.k()+gt(q)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('static-member-order', 321104, r'''
struct C{template<class T,class U=T>U f(T a){return U(a)/2;}template<class T>static int g(T*p){return sizeof(*p);}template<class T>static int g(T p){return 100;}
template<class T>static int h(const T&){return 1;} template<class T>static int h(T*){return 2;}
  template<class T>static int h(const T*){return 3;}
  int run(){int x=0;const int y=0;return h(x)+h(&x)*10+h(&y)*100;}};
int cpp_test_entry(){C c;int x;if(c.f(5)!=2)return 1;if(c.f<int,double>(5)!=2.5)return 2;return C::g(&x)+C::g(x)+c.run()*1000;}
'''),
]
INVALID = [
    (ADL_CALL + 'int main(){C c;return c.f(1);}', 'cpp.undeclared'),
    (ADL_CALL + 'int choose(int,int){return 0;}int main(){C c;return c.f(1);}', 'cpp.undeclared'),
    ('struct C{template<class T>int f(T a){return choose(0);}};', 'cpp.undeclared'),
    ('struct C{template<class T>int f(T a){return ::choose(a);}};', 'cpp.undeclared'),
    ('class C{template<class T>using P=T*;};int main(){int x=4;C::P<int>p=&x;return 0;}', 'cpp.member-access'),
    ('struct C{template<class T>using C=T*;};int main(){return 0;}', 'cpp.class-name-member'),
    ('struct S{int v;};template<class T>using A=T;int main(){return A<S>+1;}', 'cpp.unsupported.class-initialization'),
    ('template<class T>struct M{int f(){return 1;}};template<class T>using A=M<T>;int main(){return A<int>::f();}', 'cpp.nonstatic-member-without-object'),
]
GAPS = [
    ('struct C{template<class T>typename T::type f(T a){return a.v;}template<class T>int f(T*a){return *a+1;}int f(...){return 7;}};struct H{typedef int type;int v;};int main(){C c;H h={5};int x=2;return c.f(h)+c.f(&x)+c.f(1)-15;}', 'cpp.unsupported.variadic-functions'),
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


def test_adl_only_calls_in_unused_members_wait_for_instantiation():
    CppParser(target_triple='arm64-apple-darwin').parse(units(UNUSED)[0][1], 'unit.cpp')


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(UNUSED, True)] + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
