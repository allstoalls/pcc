"""Assignment to an object whose class declares `operator=`, from values of any type.

N4659 [expr.ass]/1, [over.ass], [class.copy.assign]. The right operand is
evaluated first. A class prvalue gets an object that the function can bind.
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
    ('values-that-are-not-of-the-class', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
struct A{int v;A():v(0){}A(const char*s):v(s[0]){}A&operator=(int x){v=x+1;return *this;}A&operator=(double x){v=(int)(x*10);return *this;}};
struct B{int a,b;B(int x=0):a(x),b(x){}B&operator=(const int&x){a=x*2;b=x;return *this;}};
struct C{int v;C(int x):v(x){}C&operator=(const char*p){v=p?p[0]:-1;return *this;}};
struct D{long v;D&operator=(long x){v=x;return *this;}};
struct R{int v;R&operator=(int&x){v=x++;return *this;}};
A*g[2];
int n;
A&at(){note(1, 0);return *g[n];}
int val(){note(2, 0);n=1;return 5;}
static int check(){A a;a=3;note(3, a.v);a=2.5;note(3, a.v);a='a';note(3, a.v);(a=1)=7;note(3, a.v);A g0,g1;g[0]=&g0;g[1]=&g1;at()=val();note(3, g0.v);note(3, g1.v);B b;b=b.b=4;note(3, b.a);note(3, b.b);b=b.a;note(3, b.a);note(3, b.b);C c(1);c=9;note(3, c.v);c=0;note(3, c.v);int z=6;R r;r=z;note(3, r.v);note(3, z);const int q=3;b=q;b=true;note(3, b.a);return trace - 529921;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('class-values-beside-another-overload', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
struct A{int v,w;A(int x=0):v(x),w(x+1){}A&operator=(int x){v=x*10;w=x;return *this;}};
template<class T>struct B{T r,i;B(T a=T(),T b=T()):r(a),i(b){}B&operator=(T x){r=x;i=T();return *this;}};
A mk(int x){return A(x);}
static int check(){A a,b(3);a=b;note(1, a.v);note(1, a.w);a=A(7);note(1, a.v);note(1, a.w);a=mk(4);note(1, a.v);note(1, a.w);a=2;note(1, a.v);note(1, a.w);
B<double> p,q(1,2);p=q;note(2, p.r);note(2, p.i);p=B<double>(3,4);note(2, p.r);note(2, p.i);p=5;note(2, p.r);note(2, p.i);B<double>*z=&p;z[0]=B<double>(8,9);note(2, p.r);note(2, p.i);z[0]=q;note(2, p.r);note(2, p.i);return trace - 123218;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('user-copy-assignment-of-class-values', 42, '''
static int trace;
static void note(int kind, int value) { trace = (trace * 31 + kind * 7 + value) % 1000003; }
struct A{int v;A(int x=0):v(x){}A&operator=(const A&o){v=o.v+100;return *this;}A&operator=(int x){v=x*10;return *this;}};
struct D:A{D(int x):A(x){}};
struct E{int a,b,c,d,e;E(int x=0):a(x),b(x),c(x),d(x),e(x){}E&operator=(const char*s){a=s[0];return *this;}};
A*k[2];
int n;
A&at(){note(1, n);return *k[n];}
A val(){note(2, 0);n=1;return A(5);}
E big(int x){return E(x);}
static int check(){A a,b;a=A(7);note(3, a.v);b=a=A(3);note(3, a.v);note(3, b.v);A g(1),h(2);k[0]=&g;k[1]=&h;at()=val();note(3, g.v);note(3, h.v);a=D(6);note(3, a.v);(a=A(1))=2;note(3, a.v);
E e;e=big(4);note(3, e.a);note(3, e.e);e="a";note(3, e.a);note(3, e.e);e=E(9);note(3, e.a);note(3, e.e);return trace - 831410;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('declared-in-a-template', 42, '''
template<class T>class C;
template<>class C<double>{double r;public:C& operator=(double x){r=x;return *this;}double g()const{return r;}};
static int check(){C<double> c;c=3;return (int)c.g()-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-void-result', 9, r'''
template<class T>struct Box{int v;void operator=(const Box&o){v=o.v+1;}};void f(Box<int>*p,Box<int>*q){*p=*q;}
  int cpp_test_entry(){Box<int> a{3},b{8};f(&a,&b);return a.v;}
'''),
]
INVALID = [
    ('struct R{int v;R&operator=(int&x){v=x;return *this;}};int main(){R r;r=5;return 0;}', 'cpp.no-viable-overload'),
    ('struct R{int v;R&operator=(int x){v=x;return *this;}};int main(){const R r{1};r=5;return 0;}', 'cpp.no-viable-overload'),
    ('struct R{int v;R&operator=(int x)=delete;R&operator=(double x){v=1;return *this;}};int main(){R r{1};r=5;return 0;}', 'cpp.use-of-deleted-function'),
    ('struct R{int v;R&operator=(long x){v=x;return *this;}R&operator=(double x){v=1;return *this;}};int main(){R r{1};r=5;return 0;}', 'cpp.ambiguous-overload'),
    ('struct A{int v;A(int x=0):v(x){}A&operator=(const A&)=delete;A&operator=(int x){v=x;return *this;}};int main(){A a;a=A(7);return 0;}', 'cpp.use-of-deleted-function'),
    ('struct A{const int v;A(int x=0):v(x){}A&operator=(int x){return *this;}};int main(){A a;a=A(7);return 0;}', 'cpp.use-of-deleted-function'),
]
GAPS = [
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
