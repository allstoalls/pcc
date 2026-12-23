"""Reference data members and the names and temporaries of a mem-initializer.

N4659 [class.base.init], [class.mem], [dcl.init.aggr], [class.qual]. The C
record holds the address of the referent (`reference_members.py`). `sizeof` a
class counts the address, and `sizeof` a member is the size of its referent.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY as LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('members-refer-to-objects-of-the-caller', 42, '''
struct I{int n;int a[3];int get()const{return n;}void set(int k){n=k;}};
class It{const I&i;int p;public:It(const I&x):i(x),p(0){}int next(){return i.a[p++]+i.n+i.get();}const I&ref()const{return i;}};
struct W{int&r;I&o;double d;W(int&a,I&b):r(a),o(b),d(1){}void inc()const{++r;o.set(o.n+1);r+=o.n;}int*addr(){return &r;}};
static int check(){I x={1,{2,3,4}};It t(x);if(t.next()!=4||t.next()!=5)return 1;x.n=5;if(t.next()!=14||&t.ref()!=&x)return 2;int k=10;W w(k,x);w.inc();if(k!=17||x.n!=6||w.addr()!=&k)return 3;const W c(w);c.r=3;W v=c;v.r++;if(k!=4)return 4;W*p=&v;p->r=9;(*p).o.a[1]=8;return k+x.a[1]-17+(int)(sizeof(W)-24)+(int)(sizeof(w.r)-4);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('aggregate-list-binds-the-member', 42, '''
struct S{int&r;int k;};
static int check(){int x=3;S s{x,4};s.r=7;return x+s.k-11;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('const-object-does-not-qualify-the-referent', 42, '''
struct S{int&r;S(int&x):r(x){}};
static int check(){int a=1;const S s(a);s.r=5;return a-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-reference-keeps-virtual-dispatch', 42, '''
struct B{int v;B(int x):v(x){}virtual int f(){return v;}};
struct D:B{D(int x):B(x){}int f()override{return v+1;}};
struct H{B&b;const B&c;H(D&d):b(d),c(d){}};
static int check(){D d(3);H h(d);return h.b.f()-4+h.c.v-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('implicit-copy-binds-the-same-object', 42, '''
struct A{int v;A(int x):v(x){}A(const A&o):v(o.v+1){}};
struct S{A a;int&r;S(int&x):a(1),r(x){}};
static int check(){int k=2;S s(k);S t(s);t.r=8;return k-8+t.a.v-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('container-behind-a-reference', 42, '''
#include <vector>
struct I{std::vector<int> v;int n;};
struct It{private:std::vector<int> pos;const I&arr;long p;public:It(const I&a):pos(a.v.size(),0),arr(a),p(0){}int go(){for(int i=int(pos.size())-1;i>=0;--i)if(++pos[i]<arr.v[i])return i;return arr.n;}};
static int check(){I x;x.v.push_back(2);x.v.push_back(3);x.n=9;It t(x);int r=0;for(int i=0;i<4;++i)r=r*10+t.go();return r-1109;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('captured-and-allocated-objects', 42, '''
struct S{int&r;S(int&x):r(x){}};
int g=1;
static int check(){int a=2;S s(g);auto f=[&s,&a]{s.r=a;return s.r;};S*p=new S(a);p->r=6;int k=p->r;delete p;return f()-6+g-6+k-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-named-by-its-template-id-and-constructor', 42, '''
template<class T>struct A{int a;int c;A(int x,int y):a(x),c(y){}};
template<class T>struct B:A<T>{B(int x):A<T>::A(x,1){}};
template<class T>struct C:A<T>{C(int x):A<T>(x,2){}};
static int check(){B<int> b(3);C<long> c(4);return b.a+b.c+c.a+c.c-10;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('initializers-in-one-full-expression-each', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
struct L{int v;L(int x):v(x){note(1, v);}L(const L&o):v(o.v){note(2, v);}~L(){note(3, v);}};
int sum(const L&a,const L&b){return a.v+b.v;}
struct S{L a;int k;L b;S(int x):a(L(x)),k(sum(L(x+1),L(x+2))),b(k>5?x+3:x+4){note(4, 0);}};
struct Q{L b;Q(const L&x,const int&y):b(y+x.v){}};
struct R:Q{R():Q(L(20),3){note(5, 0);}};
static int check(){S s(1);note(6, s.a.v);note(6, s.k);note(6, s.b.v);R r;note(6, r.b.v);return trace - 699289;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-named-through-its-namespace', 42, '''
struct B{int v;B(int x):v(x){}};
namespace n{struct B2:B{B2(int x):B(x){}};}
struct D:n::B2{D(int x):n::B2(x){}};
struct E:n::B2{E(int x):n::B2::B2(x){}};
static int check(){D d(3);E e(4);return d.v+e.v-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-with-an-expression-argument', 42, '''
template<int N>struct A{int v;A(int x):v(x+N){}};
template<>struct A<0>{int v;A(int x):v(x){}};
template<int N>struct C:A<(N>1)>{C(int x):A<(N>1)>(x){}};
static int check(){C<2> a(3);C<1> b(3);return a.v*10+b.v-43;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('list-of-a-namespace-object', 42, '''
struct S{int k;const int&r;};
static int g=4;
static S t={1,g};
static int check(){int x=3;S s={x,x};x=5;S u=s;return s.r+u.r+t.r-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('temporary-outlives-the-constructor-call', 42, '''
struct T{const int&r;T(const int&x):r(x){}int g()const{return r;}};
static int check(){return T(4).g()-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('hidden-member-of-the-base', 42, '''
struct B{int x;B():x(1){}};
struct D:B{int x;D():x(2){}int f(){return B::x*10+D::x*100+x;}void s(){B::x=5;}};
static int check(){D d;int r=d.f();d.s();return r-212+d.f()-252;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('hidden-member-of-a-template-base', 42, '''
template<class T>struct B{protected:T x;B(T v):x(v){}};
template<class T>struct D:B<T>{T x;D():B<T>(4),x(2){}T f()const{return B<T>::x*10+D<T>::x*100+this->x+3;}T*p(){return &(B<T>::x);}};
static int check(){D<int> d;*d.p()=5;return d.f()-255;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('hidden-member-in-a-closure', 42, '''
struct B{int x;B():x(1){}};
struct D:B{int x;D():x(2){}int f(){auto g=[this]{return B::x*10+x;};return g();}};
static int check(){D d;return d.f()-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('array-view-over-two-template-bases', 42, '''
#include <vector>
#include <cstddef>
using shape_t=std::vector<size_t>;
using stride_t=std::vector<ptrdiff_t>;
struct arr_info{shape_t shp;stride_t str;arr_info(const shape_t&s,const stride_t&t):shp(s),str(t){}size_t ndim()const{return shp.size();}size_t size()const{size_t r=1;for(auto s:shp)r*=s;return r;}const shape_t&shape()const{return shp;}size_t shape(size_t i)const{return shp[i];}};
template<typename T>struct cndarr:public arr_info{const char*d;cndarr(const void*data_,const shape_t&shape_,const stride_t&stride_):arr_info(shape_,stride_),d(reinterpret_cast<const char*>(data_)){}const T&operator[](ptrdiff_t ofs)const{return *reinterpret_cast<const T*>(d+ofs);}};
template<typename T>struct ndarr:public cndarr<T>{ndarr(void*data_,const shape_t&shape_,const stride_t&stride_):cndarr<T>::cndarr(const_cast<const void*>(data_),shape_,stride_){}T&operator[](ptrdiff_t ofs){return *reinterpret_cast<T*>(const_cast<char*>(cndarr<T>::d+ofs));}};
static int check(){double v[6]={1,2,3,4,5,6};shape_t s{2,3};stride_t t{24,8};cndarr<double> a(v,s,t);ndarr<double> b(v,s,t);b[8]=9;return (int)(a[8]-9)+(int)a.size()-6+(int)b.shape(1)-3+(a.shape()!=b.shape());}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct S{int&r;S(int&x):r(x){}};int main(){int a=1,b=2;S s(a),t(b);s=t;return 0;}', 'cpp.use-of-deleted-function'),
    ('struct S{int&r;};int main(){S s;return 0;}', 'cpp.deleted-default-constructor'),
    ('struct S{int&r;S(){}};int main(){S s;return 0;}', 'cpp.reference-initializer-required'),
    ('struct S{const int&r;S(int x):r(5){}};int main(){S s(1);return 0;}', 'cpp.invalid-reference-binding'),
    ('struct S{int&r;S(const int&x):r(x){}};int main(){int a=1;S s(a);return 0;}', 'cpp.invalid-reference-binding'),
    ('struct S{mutable int&r;S(int&x):r(x){}};int main(){return 0;}', 'cpp.invalid-mutable'),
    ('union S{int&r;int k;};int main(){return 0;}', 'cpp.invalid-union-member'),
    ('struct S{int&r;};int main(){S s{};return 0;}', 'cpp.reference-initializer-required'),
    ('struct A{int v;A(int x):v(x){}};struct B:A{B(int x):A(x){}};struct C:B{C(int x):A(x){}};int main(){C c(1);return 0;}', 'cpp.invalid-member-initializer'),
    ('template<class T>struct B{private:T x;public:B():x(1){}};template<class T>struct D:B<T>{T f()const{return B<T>::x;}};int main(){D<int> d;return d.f();}', 'cpp.member-access'),
    ('template<class T>struct B{int x;B():x(1){}};struct D{int f()const{return B<int>::x;}};int main(){D d;return d.f();}', 'cpp.nonstatic-member-without-object'),
]
GAPS = [
    ('template<class T>struct S{T&r;const T&c;T k;S(T&x):r(x),c(x),k(x){}T sum()const{r=r+1;return r+c+k;}};template<class T>struct P{const T&t;explicit P(const T&x);T g()const{return t;}};template<class T>P<T>::P(const T&x):t(x){}int main(){int n=4;S<int> s(n);P<int> p(n);return s.sum()-14+p.g()-5;}', 'cpp.unsupported.class-templates'),
    ('struct S{int&&r;S(int&&x):r(static_cast<int&&>(x)){}};int main(){int a=1;S s(static_cast<int&&>(a));s.r=3;return a-3;}', 'cpp.unsupported.references'),
    ('int g;struct S{int&r=g;};int main(){S s;return s.r;}', 'cpp.unsupported.default-member-initializers'),
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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
