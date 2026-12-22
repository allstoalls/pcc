"""Rvalue references: parameters, results, locals and moves.

N4659 [dcl.ref], [dcl.init.ref], [over.ics.ref], [class.copy.elision]/3. An
rvalue reference binds to a temporary or to the object of an xvalue, never to
an lvalue of its type. A name of such a reference is itself an lvalue. A
`return` of an automatic object prefers the constructor that takes `T &&`.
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
    ('move-constructor-takes-the-pointer', 42, '''
int pool[8],used,freed;
static int*take(int v){pool[used]=v;return &pool[used++];}
static void drop(int*p){if(p)freed++;}
struct S{int*p;S(int v):p(take(v)){}S(S&&o):p(o.p){o.p=nullptr;}~S(){drop(p);}};
int f(S&&s){return *s.p;}
static int g(){S a(3);S b(static_cast<S&&>(a));return f(static_cast<S&&>(b))-3+(a.p!=nullptr);}
static int check(){int r=g();return r+used-1+freed-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalar-parameter', 42, '''
int f(int&&x){x+=1;return x;}
static int check(){return f(4)-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('move-and-copy-constructors', 42, '''
template<class T>struct R{using type=T;};
template<class T>struct R<T&>{using type=T;};
template<class T>constexpr typename R<T>::type&&mv(T&&t)noexcept{return static_cast<typename R<T>::type&&>(t);}
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+10){}S(S&&o):v(o.v+100){}};
static int check(){S a(1);S b(a);S c(mv(a));return b.v+c.v-112;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('assignments', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v){}S(S&&o):v(o.v){o.v=0;}S&operator=(const S&o){v=o.v+10;return *this;}S&operator=(S&&o){v=o.v+100;o.v=0;return *this;}~S(){}};
static int check(){S a(1),b(2);a=static_cast<S&&>(b);int r=a.v*10+b.v;S c(3);a=c;return r+a.v+c.v-1036;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-access-on-an-xvalue', 42, '''
struct S{int v;int inc(){return ++v;}int g()const{return v;}};
static int check(){S a{1};static_cast<S&&>(a).inc();return a.v*10+static_cast<S&&>(a).v+static_cast<S&&>(a).g()-24;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-objects-move', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+10){}S(S&&o):v(o.v+100){}~S(){}int g(){return v;}};
struct P{S a;int k;P(int x):a(x),k(x){}P(P&&o):a(static_cast<P&&>(o).a),k(o.k){}~P(){}};
static int check(){P p(1);P q(static_cast<P&&>(p));return q.a.v+static_cast<P&&>(q).a.g()+q.k-203;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('overloads', 42, '''
int f(int&&x){return x+1;}
int f(const int&x){return x+2;}
static int check(){int a=1;const int b=1;return f(a)*1000+f(1)*100+f(static_cast<int&&>(a))*10+f(b)-3223;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('functions-that-return-xvalues', 42, '''
int&&f(int&a){return static_cast<int&&>(a);}
int g(int&&x){x=7;return 1;}
static int check(){int a=1;g(f(a));int b=f(a);return a+b-14;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('local-references-extend-scalars', 42, '''
static int check(){int&&r=4;r+=1;const int&c=6;int a=2;int&&s=static_cast<int&&>(a);s=9;return r+c+a-20;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('local-reference-to-a-converted-value', 42, '''
static int check(){double d=2.5;int&&r=d;r=3;const int&q=d;d=9.5;return r*10+q-32;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('trivially-copied-class', 42, '''
struct S{int v;};
int f(S&&s){s.v++;return s.v;}
static int check(){S a{3};int x=f(static_cast<S&&>(a));return x*10+a.v-44+f(S{4})-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('converted-argument', 42, '''
int f(int&&x){return x;}
static int check(){long a=1;return f(a)-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('named-rvalue-reference-is-an-lvalue', 42, '''
int&f(int&&x){return x;}
static int check(){int a=4;return f(static_cast<int&&>(a))-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forwarding', 42, '''
template<class T>struct R{using type=T;};
template<class T>struct R<T&>{using type=T;};
template<class T>constexpr T&&fw(typename R<T>::type&t)noexcept{return static_cast<T&&>(t);}
int g(int&){return 1;}
int g(int&&){return 2;}
template<class T>int h(T&&t){return g(fw<T>(t));}
static int check(){int a=0;return h(a)*10+h(3)-12;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('collapsing', 42, '''
using R=int&;
using X=int&&;
int f(R&&a){a=4;return a;}
int g(X&a){a=5;return a;}
int h(X&&a){return a;}
static int check(){int v=1;int r=f(v);r=r*10+v;r=r*10+g(v);return r*10+h(6)-4456;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forwarding-reference-arguments', 42, '''
template<class T>int f(T&&a){return a;}
static int check(){int v=1;return f<int&>(v)+f<int&&>(2)+f<int>(3)-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('collapsing-local', 42, '''
static int check(){using R=int&;int n=3;R&x=n;R&&y=x;y=4;return x-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('extension-in-a-loop', 42, '''
static int check(){int s=0;for(int i=0;i<3;i++){int&&r=i*2;r++;s+=r;}return s-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('extension-in-a-switch', 42, '''
int f(int a){switch(a){case 1:{const int&r=a+1;return r;}default:{int&&q=7;q++;return q;}}}
static int check(){return f(1)*10+f(2)-28;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pointer-and-floating-extension', 42, '''
static int check(){const char*const&p="abc";const double&d=3;return p[1]-'b'+(int)d-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('returned-object-moves', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+1){}S(S&&o):v(o.v+5){}};
static S f(S&a){S&b=a;return b;}
static S g(int k){S a(1);S b(2);if(k)return a;return b;}
static S h(int k){S a(1);S b(2);if(k)return static_cast<S&&>(b);return a;}
static int check(){S a(1);return f(a).v*1000+g(1).v*100+h(1).v*10+h(0).v-2676;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('const-xvalue-is-copied', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+1){}S(S&&o):v(o.v+5){}};
static S f(const S&a){return static_cast<const S&&>(a);}
static int check(){S a(1);return f(a).v-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('const-xvalue-overload', 42, '''
int f(int&&){return 1;}
int f(const int&){return 2;}
int g(int&&){return 1;}
static int check(){const int a=1;return f(static_cast<const int&&>(a))-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('const-xvalue-values', 42, '''
int g(long&&x){return x;}
static int check(){const int a=1;auto b=static_cast<const int&&>(a);b++;return g(a)+g(static_cast<const int&&>(a))+b-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-template-move-constructor', 42, '''
template<class T>struct Box{T v;Box(T x):v(x){}Box(Box&&o):v(o.v){}};
static int check(){Box<int>b(1);Box<int>c(static_cast<Box<int>&&>(b));return b.v+c.v-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-template-parameter', 42, '''
template<class T>struct Box{T v;Box(T x):v(x){}void f(T&&o){v=o;}};
static int check(){Box<int>b(1);b.f(4);return b.v-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-template-owner', 42, '''
int pool[8],used,freed;
static int*take(int v){pool[used]=v;return &pool[used++];}
static void drop(int*p){if(p)freed++;}
template<class T>struct Box{T*v;Box(T x):v(take(x)){}Box(Box&&o):v(o.v){o.v=nullptr;}Box(const Box&)=delete;Box&operator=(Box&&o){T*t=v;v=o.v;o.v=t;return*this;}~Box(){drop(v);}};
static int g(){Box<int>b(1);Box<int>c(static_cast<Box<int>&&>(b));Box<int>d(3);d=static_cast<Box<int>&&>(c);return *d.v*10+*c.v+(b.v!=nullptr)-13;}
static int check(){int r=g();return r+used-2+freed-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forwarding-member-template', 42, '''
template<class T>struct Box{T v;Box(T x):v(x){}template<class U>Box&set(U&&u){v=u;return*this;}};
static int check(){Box<int>b(1);int k=5;b.set(k);int r=b.v;b.set(7);return r*10+b.v-57;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-overloads', 42, '''
int f(const int&a){return 1;}
int f(int&&a){return 2;}
struct S{int f(const S&){return 1;}int f(S&&){return 2;}int v;};
static int check(){S a{0};return f(3)*1000+a.f(a)*100+a.f(S{1})*10+a.f(static_cast<S&&>(a))-2122;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-initializer-moves', 42, '''
struct S{int v;S(int x):v(x){}S(S&&o):v(o.v){}};
struct T{S s;T(S&&x):s(static_cast<S&&>(x)){}T(T&&o):s(static_cast<T&&>(o).s){}};
static int check(){T a(S(4));T b(static_cast<T&&>(a));return b.s.v-4;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('base-moves', 42, '''
struct A{int v;A(int x):v(x){}A(A&&o):v(o.v+1){}};
struct B:A{int w;B(int x):A(x),w(x){}B(B&&o):A(static_cast<B&&>(o)),w(o.w){}};
static int check(){B a(4);B b(static_cast<B&&>(a));return b.v*10+b.w-54;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copy-constructor-takes-an-xvalue', 42, '''
struct S{int v;S(int a):v(a){}S(const S&o):v(o.v+1){}};
static int check(){S a(1);S b=static_cast<S&&>(a);return b.v-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('aliased-reference', 42, '''
template<class T>struct Id{using type=T;};
using R=typename Id<int&&>::type;
static int check(){R alias=42;return alias-42;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('nothing-is-moved-by-the-cast', 42, '''
struct S{int v;S(int x):v(x){}S(S&&o):v(o.v){o.v=0;}};
static int check(){S a(3);static_cast<S&&>(a);S&&r=static_cast<S&&>(a);int k=a.v+r.v;S b(static_cast<S&&>(r));return k*10+a.v+b.v-63;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct S{int v;S(int x):v(x){}S(const S&o)=delete;S(S&&o):v(o.v){}};int main(){S a(1);S b(a);return b.v;}', 'cpp.use-of-deleted-function'),
    ('int f(int&&x){return x;}int main(){int a=1;return f(a);}', 'cpp.no-viable-overload'),
    ('int f(int&&x){return x;}int g(int&&y){return f(y);}int main(){return g(1);}', 'cpp.no-viable-overload'),
    ('struct S{int v;S(int x):v(x){}S&operator=(S&&o){v=o.v+1;return *this;}};int main(){S a(1),b(2);a=b;return a.v;}', 'cpp.invalid-reference-binding'),
    ('int main(){int a=5;int&&r=a;return r;}', 'cpp.invalid-reference-binding'),
    ('int main(){int a=1;int& &r=a;return r;}', 'cpp.invalid-reference-type'),
    ('int main(){int a=1;int& &&r=a;return r;}', 'cpp.invalid-reference-type'),
    ('int f(int& &&);int main(){return 0;}', 'cpp.invalid-reference-type'),
    ('int main(){int a=1;return sizeof(int& &);}', 'cpp.invalid-reference-type'),
    ('using R=int& &&;int main(){return 0;}', 'cpp.invalid-reference-type'),
    ('int main(){int&r=5;return r;}', 'cpp.invalid-reference-binding'),
    ('int g(int&&){return 1;}int main(){const int a=1;return g(static_cast<const int&&>(a));}', 'cpp.no-viable-overload'),
    ('int main(){const int a=1;int&&r=static_cast<const int&&>(a);return r;}', 'cpp.invalid-reference-binding'),
]
GAPS = [
    ('int main(){int x=3,y=4;return (x,static_cast<int&&>(y))-4;}', 'cpp.unsupported.references'),
    ('int f(int&&,...)=delete;int main(){return 0;}', 'cpp.unsupported.references'),
    ('struct A{int v;A(int x):v(x){}A(const A&o):v(o.v+10){}A(A&&o):v(o.v+100){}~A(){}};struct B:A{B(int x):A(x){}};A f(B&b){return static_cast<B&&>(b);}int main(){B b(1);return f(b).v-101;}', 'cpp.unsupported.class-result-prvalue'),
    ('struct S{int v;S(int x):v(x){}S(const S&o):v(o.v+10){}S(S&&o):v(o.v+100){}~S(){}};int main(){S a(1);S b=static_cast<S&&>(a);S c{static_cast<S&&>(a)};S&&d=static_cast<S&&>(a);S e(d);return b.v+c.v+e.v+d.v-214;}', 'cpp.unsupported.constructor-list-initialization'),
    ('struct S{int v;S(int x):v(x){}S(const S&)=delete;S(S&&o):v(o.v+1){}~S(){}};int f(S s){return s.v;}int main(){S a(4);return f(static_cast<S&&>(a))-5;}', 'cpp.unsupported.class-value-abi'),
    ('struct S{int v;S(int x):v(x){}S(S&&o):v(o.v+1){}};S*f(S&&s){return new S(static_cast<S&&>(s));}int main(){S a(4);S*p=f(static_cast<S&&>(a));int r=p->v;delete p;return r-5;}', 'cpp.unsupported.class-values'),
    ('struct S{int v;S(int x):v(x){}S(S&&o):v(o.v+1){}~S(){}};struct T{S s;T(int x):s(x){}};int main(){T a(4);T b(static_cast<T&&>(a));return b.s.v-5;}', 'cpp.unsupported.destructor-subobjects'),
    ('struct S{int a[2];};int f(S&&s){return static_cast<S&&>(s).a[1];}int main(){return f(S{0,0});}', 'cpp.unsupported.references'),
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
