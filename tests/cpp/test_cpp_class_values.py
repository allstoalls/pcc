"""Classes that the C ABI copies: by-value parameters, results, copies, temporaries.

N4659 [class.copy.ctor], [class.copy.assign], [class.temporary], [expr.call],
[basic.lookup.argdep], [class.local].
https://timsong-cpp.github.io/cppwp/n4659/class.temporary
A complete nonempty class without a base, virtual function, destructor or copy
constructor of its own is passed, returned and assigned as the C aggregate of
the same layout. A class prvalue that needs an object gets one temporary.
Explicit gaps: empty classes, classes with a destructor or a copy constructor
by value, results that can refer to a temporary, and class values in templates
that are bound once at their definition. NumPy's `np::Half` has this shape
(`Half::FromBits(h)`, `operator==(Half r)`); the programs below are original.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('overloaded-user-assignment', 42, r'''
struct S{int n;S&operator=(const S&);S&operator=(int);};void f(S*a,S*b){*a=*b;}
S& S::operator=(const S& other) { n=other.n+2;return *this; }
int cpp_test_entry() {
    S a{0}; S b{40};
    f(&a,&b);
    if(b.n!=40)return 1;
    return a.n;
}
'''),
    ('parameters-results-copies-assignments', 1111, r'''
struct P{int x;short y;double z;};
static int trace=0;
int take(P p){p.x+=1;return p.x*100+p.y*10+(int)p.z;}
P make(int x){P p{x,2,3.5};trace=trace*10+1;return p;}
P pass(P p){p.y=7;return p;}
int cpp_test_entry(){
  P a{4,5,6.0}; int r=take(a); if(a.x!=4)return 1; if(r!=556)return r;
  P b=a; b.x=9; if(a.x!=4)return 2;
  P c(b); if(c.x!=9)return 3;
  a=c; if(a.x!=9||a.y!=5)return 4;
  P d=make(8); if(d.x!=8)return 5;
  if(make(3).y!=2)return 6;
  if(pass(make(6)).y!=7)return 7;
  a=b=d; if(a.x!=8||b.x!=8)return 8;
  P*p=&a; *p=pass(*p); if(a.y!=7)return 9;
  make(1);
  return trace;
}'''),
    ('explicit-constructors-and-temporaries', 42, r'''
class H{public:H()=default;explicit H(int v):n(v){}explicit H(double d){n=(int)(d*2);}
int get()const{return n;}int add(H o)const{return n+o.n;}static H of(int v){H h{};h.n=v;return h;}
H next()const{H h(n+1);return h;}
private:int n;};
int use(const H&h){return h.get();}
int cpp_test_entry(){
  if(H(5).get()!=5)return 1; if(H(2.5).get()!=5)return 2; if(H().get()!=0)return 3; if(H{}.get()!=0)return 4;
  if(H::of(7).add(H(3))!=10)return 5; H a=H(9); if(use(a)!=9)return 6;
  H b{a}; H c(a); if(b.add(c)!=18)return 7;
  if(a.next().next().get()!=11)return 8;
  const H k(4); H m=k; if(m.get()!=4)return 9;
  return H{42}.get();
}'''),
    ('nested-arrays-unions-and-large-classes', 42, r'''
struct In{float a[2];}; struct Out{In i;char c;const char*s;}; union U{int i;float f;};
struct Z{double v[2];};
Out mk(float x){Out o{{{x,x+1}},'q',"hey"};return o;}
double re(const Z z){return z.v[0];} double im(Z z){return z.v[1];}
U u(float f){U r;r.f=f;return r;}
struct Big{long a[6];}; Big big(Big b,int k){b.a[k]=k;return b;}
int cpp_test_entry(){
  Out o=mk(1.5f); Out p=o; p.i.a[0]=3; if(o.i.a[0]!=1.5f)return 1; if(p.s[1]!='e'||p.c!='q')return 2;
  Z z={{2.5,-4}}; if(re(z)!=2.5||im(z)!=-4)return 3;
  if(u(1.0f).i!=0x3f800000)return 4;
  Big b{{1,2,3,4,5,6}}; Big c=big(b,0); if(b.a[0]!=1||c.a[0]!=0||c.a[5]!=6)return 5;
  if(mk(2).s[0]!='h')return 6;
  In q=mk(8).i; if(q.a[1]!=9)return 7;
  bool t=true; return (int)re(Z{{42,0}});
}'''),
    ('member-functions-and-namespaces', 42, r'''
struct V{int x,y;V operator_add(V o)const;V scaled(int k)const{V r=*this;r.x*=k;r.y*=k;return r;}
 int dot(V o)const{return x*o.x+y*o.y;}};
V V::operator_add(V o)const{V r{x+o.x,y+o.y};return r;}
namespace n{struct W{long a,b,c;};W twice(W w){w.a*=2;w.b*=2;w.c*=2;return w;}}
V swap(V v){return V{v.y,v.x};}
int cpp_test_entry(){
  V a{1,2},b{3,4};
  if(a.operator_add(b).dot(a)!=16)return 1;
  if(swap(a.scaled(3)).x!=6)return 2;
  n::W w{1,2,3}; w=twice(w); if(w.c!=6)return 3;
  V c=a.scaled(2).operator_add(swap(b)); if(c.x!=6||c.y!=7)return 4;
  for(int i=0;i<3;++i)a=a.scaled(2);
  if(a.x!=8)return 5;
  return 42;
}'''),
    ('evaluation-order', 42, r'''
int log=0; struct S{int v;S inc(int k)const{S s{v+k};return s;}int get()const{return v;}};
S mk(int d){log=log*10+d;return S{d};} int arg(int d){log=log*10+d;return d;}
int f(S a,S b){return a.v-b.v;}
int cpp_test_entry(){
  if(mk(1).inc(arg(2)).get()!=3)return 1; if(log!=12)return 2; log=0;
  if(f(mk(5),S{2})!=3)return 3; if(log!=5)return 4;
  S a[2]; a[0]=mk(3); a[1]=a[0]; a[0].v=9; if(a[1].v!=3)return 5;
  S*p=a; log=0; *(p+arg(1))=mk(4); if(a[1].v!=4)return 6; if(log!=41)return log;
  return 42;
}'''),
    ('argument-dependent-lookup', 142242, r'''
namespace N{struct S{int n;};int f(const S&s){return s.n+100;}int g(S s){return s.n+200;}}
int cpp_test_entry(){N::S s{42};return f(s)*1000+g(s);}'''),
    ('by-value-beats-wider-namespace-candidate', 126039, r'''
namespace N{struct S{int n;};struct T{int m;};int f(S s,T t){return s.n*t.m;}int f(S s,int t){return s.n-t;}}
int f(int,int){return -1;}
int cpp_test_entry(){N::S s{42};N::T t{3};return f(s,t)*1000+f(s,2)+f(1,1);}'''),
    ('associated-namespace-is-searched-past-an-inner-name', 43, r'''
namespace N{struct S{int n;};int f(S s){return s.n+1;}}
namespace M{int f(int){return 3;} int call(N::S s){return f(s);} }
int cpp_test_entry(){N::S s{42};return M::call(s);}'''),
    ('member-name-stops-argument-dependent-lookup', 51043, r'''
namespace N{struct S{int n;};int f(S s){return s.n+1;}}
struct Q{int k;int f(N::S s){return s.n+9;} int call(N::S s){return f(s);} };
int cpp_test_entry(){N::S s{42};Q q{};return q.call(s)*1000+f(s);}'''),
    ('mutable-reference-beats-const-reference', 43007, r'''
namespace N{struct S{int n;};int f(S&s){return s.n+1;}}
int f(const N::S&s){return s.n+2;}
int cpp_test_entry(){N::S s{42};const N::S c{5};return f(s)*1000+f(c);}'''),
    ('array-members-are-copied', 41015, r'''
struct S{int data[3];double d;};
S make(int a){S s{{a,a+1,a+2},a*0.5};return s;}
int take(S s){s.data[0]=99;return s.data[1]+s.data[2]+int(s.d*2);}
int cpp_test_entry(){S a{},b{};a=b;a=make(4);b=a;b.data[0]=1;int t=take(a);return a.data[0]*10000+b.data[0]*1000+t;}'''),
    ('registers-float-pairs-and-memory', 165, r'''
struct big{long a,b,c;};struct pair{long a;int b;};struct hf{float x,y;};struct one{char c;};
big mk(long a){big r{a,a+1,a+2};return r;}pair mp(long a){pair r{a,int(a)+1};return r;}hf mh(float a){hf r{a,a*2};return r;}one mo(char c){one r{c};return r;}
long us(big b,pair p,hf h,one o){return b.a+b.b*2+b.c*3+p.a*5+p.b*7+long(h.x*11)+long(h.y*13)+o.c;}
int cpp_test_entry(){return int(us(mk(1),mp(2),mh(1.5f),mo('A')));}'''),
    ('user-assignment-operator', 42, r'''
struct S{int n;S&operator=(const S&o){n=o.n;return *this;}};void f(S*a,S*b){*a=*b;}
int cpp_test_entry(){S a{17};S b{42};f(&a,&b);return a.n;}'''),
    ('copies-of-copies', 126, r'''
struct S{int n;};S&ref(S*p){return *p;}
int cpp_test_entry(){S g{3};S c=ref(&g);S d(c);S e=d;S f=S(e);S h=f,i=h;h.n=1;i.n+=2;const S k=i;S l=k;return g.n+c.n*2+d.n*3+e.n*4+f.n*5+h.n*6+i.n*7+l.n*8;}'''),
    ('value-initialized-temporaries', 3, r'''
struct S{int n;double d;};int f(S s){return s.n+int(s.d);}int g(const S&s){return s.n+3;}
int cpp_test_entry(){S a=S();S b{4,2.0};b=S();return a.n*100+b.n*10+f(S())+g(S());}'''),
    ('local-classes', 18926, r'''
template<class T> inline int local(T v){struct R{T a;char c;}r={v,'c'};struct R s=r;return (int)sizeof(R)+(int)s.a;}
int cpp_test_entry(){struct L{int a;L*next;};L x={1,0},y={2,&x};struct L z=y;struct{short h;}an;an.h=5;
 return z.next->a+z.a*10+an.h+local(1)*100+local(2.0)*1000;}'''),
    ('local-static-constants-are-read-through-a-temporary', 76, r'''
struct S{int n;S(int v):n(v){}int get()const{return n;}};
int read(const S&s){return s.get();}
int cpp_test_entry(){int r=0;for(int i=0;i<4;++i)r=r*3+read(S(i))+S(i+1).get();return r;}'''),
)
INVALID = (
    ('const-member-assignment',
     'struct S{const int n;};void f(){S a{1};S b{2};a=b;}'),
    ('explicit-constructor-result',
     'struct S{int n;explicit S(int v):n(v){} };S f(){return 3;}'),
    ('unrelated-class-result',
     'struct A{int n;};struct B{int n;};A f(B b){return b;}'),
    ('scalar-for-class-parameter',
     'struct A{int n;};int f(A a);int g(){return f(1);}'),
    ('incomplete-class-definition',
     'struct S;S f(S s){return s;}'),
    ('local-class-outside-its-function',
     'int f(){struct L{int a;};return 0;}L x;'),
)
# Valid C++17 that must stay diagnosed, never miscompiled.
GAPS = (
    ('destructor-by-value',
     'struct S{int n;~S(){}};S f(S s){return s;}',
     'cpp.unsupported.class-value-abi'),
    ('copy-constructor-by-value',
     'struct S{int n;S(const S&o):n(o.n){}S(int v):n(v){}};int f(S s){return s.n;}',
     'cpp.unsupported.class-value-abi'),
    ('empty-class-by-value',
     'struct S{};S f(){S s;return s;}',
     'cpp.unsupported.class-value-abi'),
    ('class-through-ellipsis',
     'struct S{int n;};int v(int,...);int f(){S s{1};return v(1,s);}',
     'cpp.unsupported.class-value-abi'),
    ('class-value-in-a-definition-bound-template',
     'struct S{int n;};template<class T>int f(T x){S s{1};S t=s;return t.n;}',
     'cpp.unsupported.class-templates'),
    ('array-of-a-temporary',
     'struct S{int data[2];};S mk();int f(){return mk().data[1];}',
     'cpp.unsupported.class-temporaries'),
    ('reference-result-to-a-temporary',
     'struct S{int x;};const S&f(const S&s){return s;}int g(){return f(S{3}).x;}',
     'cpp.unsupported.reference-temporaries'),
    ('local-class-member-function',
     'int f(){struct L{int a;int get(){return a;}};L x{1};return x.get();}',
     'cpp.unsupported.class-linkage'),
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
