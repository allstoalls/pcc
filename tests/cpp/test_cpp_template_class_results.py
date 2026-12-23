"""Templates whose specializations return classes in memory the caller provides.

N4659 [temp.inst], [dcl.init]/17.6, [class.copy.elision]. The result of a
specialization that keeps its tokens is classified after substitution, and
the specialization is declared as an ordinary function with such a result is.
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
    ('functions-and-members-of-class-templates', 42, '''
struct R{int v;R(int x):v(x){}R(const R&o):v(o.v+1){}~R(){}};
template<class T>R mk(T x){R r(x+1);return r;}
template<class T>struct H{T k;H(T x):k(x){}R get()const{return R(k);}static R st(T a){R r(a);return r;}template<class U>R mt(U u){return R(u+k);}};
static int check(){H<int> h(4);return mk(3).v-4+h.get().v-4+H<int>::st(5).v-5+h.mt(2L).v-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('results-that-are-specializations', 42, '''
template<class T>struct A{T*p;A(int n):p(new T[n]){}A(const A&)=delete;A(A&&o):p(o.p){o.p=nullptr;}~A(){delete[] p;}};
template<class T>A<T> mk(int n){A<T> a(n);a.p[0]=n;return a;}
template<class T>struct F{A<T> make(int n)const{A<T> r(n);r.p[0]=n+1;return r;}};
static int check(){A<double> a=mk<double>(3);A<int> b=mk<int>(4);F<long> f;A<long> c=f.make(6);return (int)a.p[0]-3+b.p[0]-4+(int)c.p[0]-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('returns-that-copy-and-returns-that-do-not', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
struct L{int v;L(int x):v(x){note(1, v);}L(const L&o):v(o.v+100){note(2, v);}~L(){note(3, v);}};
template<class T>L pick(T a,bool k){L x(a),y(a+1);if(k)return x;return y;}
template<class T>L pass(const L&a,T k){if(k>1)return pick(k,true);return a;}
template<class T,class F>auto apply(F f,T k)->L{return f(k);}
static int check(){L a=pick(1,true);L b=pick(2L,false);{L c=pass(a,0);note(4, c.v);}note(4, pass(b,3).v);const L&r=pick(9,true);note(4, r.v);L d=apply([](int k){return L(k*2);},21);note(4, d.v);return trace - 573224;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('overloads-that-return-a-buffer', 42, '''
#include <stddef.h>
#include <stdlib.h>
template<typename T>struct arr{private:T*p;size_t sz;static T*ralloc(size_t n){return n?(T*)malloc(n*sizeof(T)):nullptr;}public:arr():p(0),sz(0){}arr(size_t n):p(ralloc(n)),sz(n){}arr(arr&&o):p(o.p),sz(o.sz){o.p=nullptr;o.sz=0;}~arr(){free(p);}T&operator[](size_t i){return p[i];}const T&operator[](size_t i)const{return p[i];}size_t size()const{return sz;}T*data(){return p;}};
template<typename T>struct V{static constexpr size_t val=1;};
template<>struct V<float>{static constexpr size_t val=4;};
template<typename T>arr<char> alloc_tmp(const size_t&shape,size_t ax,size_t el){auto o=shape/ax;auto t=ax*((o>=V<T>::val)?V<T>::val:1);return arr<char>(t*el);}
template<typename T>arr<char> alloc_tmp(const size_t&shape,const arr<int>&axes,size_t el){size_t t=0;for(size_t i=0;i<axes.size();++i)t+=size_t(axes[i]);return arr<char>(t*el*shape);}
static int check(){arr<int> x(2);x[0]=3;x[1]=4;auto s=alloc_tmp<float>(100,10,4);auto t=alloc_tmp<double>(2,x,8);s[159]=1;return (int)(s.size()+t.size())-160-112;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('members-that-return-their-own-class', 42, '''
struct R{int v;R(int x):v(x){}R(const R&o):v(o.v+1){}~R(){}};
template<class T>struct H{T k;H(T x):k(x){}R get()const{return R(k);}static R st(T a){R r(a);return r;}H<T> next(){H<T> n(k+1);return n;}template<class U>R mt(U u)const{return R(u+k);}H self()const{return *this;}};
template<class T>struct Q{R r;Q(T x):r(x){}Q dup()const{return *this;}Q<T> dup2()const{Q<T> q(*this);return q;}};
static int check(){H<int> h(4);Q<long> q(5);Q<long> d=q.dup();Q<long> e=q.dup2();return h.next().k-5+h.self().k-4+h.mt(2L).v-6+d.r.v-6+e.r.v-6+h.get().v-4+H<int>::st(5).v-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('explicit-specialization-and-instantiation', 42, '''
struct R{int v;R(int x):v(x){}R(const R&o):v(o.v+1){}~R(){}};
template<class T>R f(T x);
template<class T>R g(T x){return R(x);}
template<>R g<long>(long x){R r((int)x*2);return r;}
template<class T>R f(T x){return R(x+1);}
template R f<short>(short);
static int check(){return f(1).v-2+g(3).v-3+g(4L).v-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('counted-pointer', 42, '''
template<class T>struct B{T*p;long*c;B():p(nullptr),c(nullptr){}explicit B(T*q):p(q),c(new long(1)){}B(const B&o):p(o.p),c(o.c){if(c)++*c;}B(B&&o):p(o.p),c(o.c){o.p=nullptr;o.c=nullptr;}
~B(){drop();}void drop(){if(c&&--*c==0){delete p;delete c;}}B&operator=(const B&o){B t(o);swap(t);return *this;}B&operator=(B&&o){B t(static_cast<B&&>(o));swap(t);return *this;}void swap(B&o){T*a=p;p=o.p;o.p=a;long*b=c;c=o.c;o.c=b;}T*operator->()const{return p;}explicit operator bool()const{return p!=nullptr;}};
int n;
struct X{int v;X(int a):v(a){++n;}~X(){--n;}};
B<X> mk(int v){B<X> r(new X(v));return r;}
static int check(){{B<X> a=mk(3);B<X> b;b=a;B<X> c;c=mk(4);b=c;if(!b)return 9;if(n!=2||b->v!=4||a->v!=3)return 1;a=B<X>();if(a||n!=1)return 2;}return n;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct R{int v;R(int x):v(x){}R(const R&o)=delete;~R(){}};template<class T>R f(T x){R r(x);return r;}int main(){return f(1).v;}', 'cpp.use-of-deleted-function'),
]
GAPS = [
    ('struct R{int v;R(int x):v(x){}R(const R&o):v(o.v+1){}~R(){}};template<class T>R f(T x){return R(x);}int main(){R(*p)(int)=f<int>;return p(1).v-1;}', 'cpp.unsupported.function-pointers'),
    ('struct R{int v;R(int x):v(x){}R(const R&o):v(o.v+1){}~R(){}};template<class T>T f(int x){return T(x);}template<class T>T g(const T&x){return x;}int main(){R r(3);return f<R>(1).v-1+g(r).v-4+f<int>(3)-3;}', 'cpp.unsupported.template-type-arguments'),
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
