"""Base classes that are template-ids or template parameters.

N4659 [temp.dep]/3: an unqualified name in a class template does not find the
members of a dependent base. `this->f()` and `B::f()` do, and so does a using
declaration. A base that names no template parameter is searched normally.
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
    ('members-through-three-classes', 42, '''
template<class T,class K>struct KL{using L=T;static constexpr int n(){return sizeof(K);}template<class D>T add(D d,T a)const{return a+d;}T sw(T a)const{return a*2;}};
struct KV:public KL<unsigned long long,int>{static constexpr bool kv(){return true;}L twice(L a)const{return sw(a);}};
struct O:public KV{L go(L a)const{return twice(add(1,a));}};
static_assert(O::n()==4);
static_assert(sizeof(O)==1);
static int check(){O o;return o.go(4)-10+o.n()-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('namespace-template', 42, '''
namespace n{template<class T,int N>struct A{T a[N];int s()const{int r=0;for(int i=0;i<N;i++)r+=a[i];return r;}};}
struct D:n::A<int,3>{int e;};
static int check(){D d;d.a[0]=1;d.a[1]=2;d.a[2]=3;d.e=9;return d.s()+d.e-15+sizeof(D)-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('dependent-template-id', 42, '''
template<class T>struct B{T x;int m()const{return x;}};
template<class T>struct D:public B<T>{int k()const{return this->m()+this->x;}};
struct F:D<int>{};
static int check(){F f;f.x=4;D<char>g;g.x=2;return f.k()+g.k()-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('parameter-as-a-base', 42, '''
template<class T>struct Base{typedef T type;T v;};
struct D:Base<int>{type w;};
template<class Q>struct U:public Q{int z()const{return Q::v+this->v;}};
static int check(){U<D>u;u.v=2;u.w=3;return u.z()+u.w-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('unqualified-name-skips-the-base', 42, '''
int f(){return 1;}
template<class B>struct L:B{int g(){return f();}int h(){return this->f();}int i(){return B::f();}};
struct X{int f(){return 2;}};
static int check(){L<X>l;return l.g()*100+l.h()*10+l.i()-122;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('using-declaration', 42, '''
int f(){return 1;}
struct X{int f(){return 2;}};
template<class B>struct L:B{using B::f;int g(){return f();}};
template<class B>struct M:B{typedef X P;};
struct Q:L<X>{int k(){return f();}};
static int check(){L<X>l;Q q;return l.g()*10+q.k()-22;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('qualified-names', 42, '''
template<class B>struct L:B{int g(){return this->v+B::w;}static int s(){return B::t();}typename B::T u(){typename B::T r=5;return r;}};
struct X{int v,w;typedef long T;static int t(){return 7;}};
static int check(){L<X>l;l.v=1;l.w=2;return l.g()+L<X>::s()+sizeof(l.u())-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('outer-object-hides-nothing', 42, '''
int v=1;
struct X{int v;};
template<class B>struct L:B{int m=4;int g(){return v+m;}};
static int check(){L<X>l;l.v=9;return l.g()-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-type', 42, '''
typedef char T;
struct X{typedef long T;};
template<class B>struct L:B{T a;typename B::T b;};
static int check(){return sizeof(L<X>)-16+0;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-functions-of-both', 42, '''
template<class T>struct X{int f(){return 2;}int v;};
int f(){return 1;}
int g(){return 5;}
template<class T>struct O{typedef X<T> P;typedef X<int> R;struct A:P{int g(){return f();}};struct B:R{int g(){return f();}};struct C:B{int h(){return g()+f();}};};
static int check(){O<long>::A a;O<long>::B b;O<long>::C c;return a.g()*10+b.g()+c.h()-18;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-templates', 42, '''
template<class T>struct B{typedef T type;template<class Q>int m(Q q){return q;}T v;};
struct D:B<int>{type w;};
template<class Q>struct U:public Q{typedef int me;template<class Z>int k(Z z)const{return Q::v+z+this->w;}int l()const{return Q::v*this->w;}};
static int check(){U<D>u;u.v=2;u.w=3;return u.k(1)+u.l()+u.m(4)-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-base-with-members', 42, '''
template<class T,T q>struct I{static constexpr T v=q;using type=T;};
struct B{};
struct D:B{};
template<class T>struct X:I<bool,__is_base_of(B,T)>{static int g(){return 1;}};
static int check(){return X<D>::g()-1+!X<D>::v+X<I<int,1>>::v;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-base-with-data', 42, '''
template<class T,T q>struct I{static constexpr T v=q;using type=T;};
struct B{};
struct D:B{};
template<class T>struct X:I<bool,__is_base_of(B,T)>{int v;};
static int check(){X<D> x;x.v=3;return x.v-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('empty-base-with-a-member-type', 42, '''
template<class T,T q>struct I{static constexpr T v=q;using type=T;};
struct B{};
struct D:B{};
template<class T>struct X:I<bool,__is_base_of(B,T)>{using Z=int;};
static int check(){return X<D>::v-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('data-member-of-a-base', 42, '''
template<int N>struct A{int x;};
template<int N>struct D:A<N>{};
static int check(){D<3> d;d.x=3;return d.x-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('enumerator-of-a-base', 42, '''
template<int N>struct A{enum{K=N};};
template<int N>struct D:A<N+1>{};
static int check(){return D<3>::K*10+D<4>::K-45;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('enumerator-of-a-parameter', 42, '''
template<class T>struct B:T{};
struct E{enum{K=3};};
static int check(){return B<E>::K-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('specializations-derive-from-each-other', 42, '''
template<int N>struct F:F<N-1>{int k(){return N;}};
template<>struct F<0>{};
static int check(){F<30> f;return f.k()-30;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('template<class T>struct B;struct D:B<int>{};int main(){return 0;}', 'cpp.incomplete-class'),
    ('struct X{int f(){return 2;}};template<class B>struct L:B{int g(){return f();}};int main(){L<X>l;return l.g();}', 'cpp.undeclared'),
    ('template<class T>struct B:B<T>{};int main(){B<int> b;return 3;}', 'cpp.incomplete-class'),
    ('template<class T>struct A;template<class T>struct B:A<T*>{};template<class T>struct A:B<T>{};int main(){B<int> b;return 3;}', 'cpp.unsupported.instantiation-depth'),
]
GAPS = [
    ('template<class T>struct B{T v;T w=3;B(T x):v(x){}T get()const{return v+w;}};struct D:B<int>{int z;D(int a):B<int>(a),z(a+1){}};int main(){D d(5);const B<int>&b=d;return d.get()+b.v+d.z-19+sizeof(D)-12;}', 'cpp.unsupported.class-templates'),
    ('int n=0;template<class T>struct B{~B(){n+=sizeof(T);}virtual int f(){return 1;}};struct D:B<short>{int f()override{return 5;}~D(){n*=10;}};int main(){{D d;B<short>&b=d;n=b.f();}return n-52;}', 'cpp.unsupported.namespace-object-templates'),
    ('template<class T>struct B{T v;T w;explicit B(T x):v(x),w(3){}T get()const{return v+w;}};struct D:B<int>{int z;D(int a):B<int>(a),z(a+1){}};int main(){D d(5);const B<int>&b=d;return d.get()+b.v+d.z-19+sizeof(D)-12;}', 'cpp.unsupported.syntax'),
    ('template<class T>struct A{A(){}};template<class T>struct B:A<T>{};int main(){B<int> b;return 0;}', 'cpp.unsupported.constructor-subobjects'),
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
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
