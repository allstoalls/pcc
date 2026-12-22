"""static_cast to pointer and reference types, and casts of class values to void.

N4659 [expr.static.cast]: the cast performs any implicit conversion and
converts a pointer or lvalue of a base class to its derived class. It cannot
remove const. `static_cast<T &&>(x)` is an xvalue: it gives the object x to a
`const T &`, its value to everything else, and is no lvalue. GAPS are valid
C++17 that is not implemented; INVALID must be rejected by both compilers.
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
    ('implicit-conversions', 42, '''
struct B{int b;int g()const{return b;}};
struct D:B{int d;const B*p()const{return static_cast<const B*>(this);}};
static int check(){D d;d.b=3;d.d=4;const B*q=d.p();B*r=static_cast<B*>(&d);const void*v=static_cast<const void*>(r);int*n=static_cast<int*>(nullptr);int x;int*y=static_cast<int*>(&x);const int*z=static_cast<const int*>(y);return q->g()-3+(r!=&d)+(v!=&d)+(n!=0)+(z!=&x);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('to-derived', 42, '''
struct B{int b;};
struct D:B{int d;};
static int check(){D d;d.d=9;B*b=&d;D*e=static_cast<D*>(b);const B*c=b;const D*f=static_cast<const D*>(c);return e->d-9+f->d-9+(static_cast<D*>((B*)nullptr)!=nullptr);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('selects-an-overload', 42, '''
int f(int){return 1;}
int f(long){return 2;}
static int check(){auto p=static_cast<int(*)(long)>(f);auto q=static_cast<int(*)(int)>(&f);int a[3]={4,5,6};int*z=static_cast<int*>(a);static_cast<int*>(a)[1]=8;return p(1)*10+q(1)-21+z[1]-8;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copies-from-a-reference', 42, '''
struct R{int x;R(){}R(R&&)=delete;R(const R&o):x(o.x){}};
static int check(){R r;R*p=&r;p->x=6;R b(static_cast<R&>(*p));return b.x-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('constant-template-arguments', 42, '''
int w(int x){return x+4;}
template<int (*f)(int)> int h(int x){return f(x);}
static int check(){ return h<static_cast<int(*)(int)>(w)>(0)-4; }
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-addresses', 42, '''
template<class T> int f(T*p){return 1;}
static int check(){return !(static_cast<int(*)(int*)>(f<int>)!=nullptr)+!(reinterpret_cast<long>(f<int>)!=0);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-base', 42, '''
template<class B>struct L:public B{int s()const{const B*b=static_cast<const B*>(this);return b->k();}};
struct Q{int k()const{return 6;}};
static int check(){L<Q>l;return l.s()-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('lvalue-reference', 42, '''
static int check(){int x=3;static_cast<int&>(x)=5;const int&r=static_cast<const int&>(x);return x-5+(&r!=&x);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('forwarded-parameter', 42, '''
template<class T>T g(T v){return v;}
template<class T>T f(T in){return g(static_cast<T&&>(in));}
static int check(){return f(5)-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('xvalue-binds-to-its-object', 42, '''
static int check(){int x=3;int y=static_cast<int&&>(x);const int&r=static_cast<int&&>(x);return y-3+(&r!=&x);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-references', 42, '''
struct B{int b;};
struct D:B{int d;};
static int check(){D d;d.b=1;d.d=2;B&b=d;D&e=static_cast<D&>(b);const B&c=static_cast<const B&>(d);const D&f=static_cast<const D&>(c);static_cast<B&>(d).b=7;return e.d-2+f.b-7+(&e!=&d)+(&c!=&b);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('zero-is-a-null-pointer', 42, '''
enum M{A,B};
template<class T>constexpr T g(T v){return v;}
template<class T>constexpr T f(T in){return g(static_cast<T&&>(in));}
struct E{int z;};
static_assert(f(3L)==3,"");
static int check(){int*n=static_cast<int*>(0);constexpr int k=f(5);int x=1;int*p=f(&x);E e;e.z=8;return (n!=nullptr)+k-5+*p-1+f(e).z-8+(f(B)-1);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-values-to-void', 42, '''
int n;
struct S{int a[3];};
struct E{};
struct C{int v;C():v(1){}C(const C&o):v(o.v){n++;}~C(){n+=10;}};
S mk(){n+=100;return S();}
static int check(){S s;E e;C c;(void)s;(void)e;(void)c;static_cast<void>(s);(void)(e);(void)mk();(void)E();S*p=&s;(void)*p;const S&r=s;(void)r;for((void)s;n<101;n++)(void)c;return n-101;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct B{int b;};struct D:B{};int main(){const B*b=0;return static_cast<D*>(b)!=0;}', 'cpp.invalid-conversion'),
    ('struct B{int b;};struct D{};int main(){B*b=0;return static_cast<D*>(b)!=0;}', 'cpp.invalid-conversion'),
    ('int main(){const int*b=0;return static_cast<int*>(b)!=0;}', 'cpp.invalid-conversion'),
    ('int main(){long b=0;return static_cast<int*>(b)!=0;}', 'cpp.invalid-conversion'),
    ('struct B{int b;};class D:B{};int main(){D*b=0;return static_cast<B*>(b)!=0;}', 'cpp.inaccessible-base'),
    ('struct B{int b;};struct D:private B{};int main(){B*b=0;return static_cast<D*>(b)!=0;}', 'cpp.inaccessible-base'),
    ('int main(){int x=3;static_cast<int&&>(x)=5;return x;}', 'cpp.not-lvalue'),
    ('int main(){int x=3;int&r=static_cast<int&&>(x);return r;}', 'cpp.invalid-reference-binding'),
    ('int main(){const int x=3;int&r=static_cast<int&>(x);return r;}', 'cpp.invalid-reference-binding'),
]
GAPS = [
    ('int main(){const long&r=static_cast<const long&>(1);return r-1;}', 'cpp.unsupported.static-cast'),
    ('int main(){int x=3;int&&r=static_cast<int&&>(x);return r;}', 'cpp.unsupported.references'),
    ('int main(){int x=3,y=4;return (x,static_cast<int&&>(y));}', 'cpp.unsupported.references'),
    ('struct S{int v;S(int a):v(a){}S(const S&o):v(o.v+1){}};int main(){S a(1);S b=static_cast<S&&>(a);return b.v;}', 'cpp.unsupported.static-cast'),
    ('constexpr const char*s=static_cast<const char*>("ab");', 'cpp.unsupported.constexpr-objects'),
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
