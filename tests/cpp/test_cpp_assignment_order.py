"""The right operand of an assignment to a class object comes first.

N4659 [expr.ass]/1, [over.match.oper]/2. This also holds for `=` and `+=` that
call an operator function, whatever the operands do. INVALID selects no usable
assignment operator, or misuses the result of one; both compilers reject it.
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
    ('observed-order', 42, '''
static int t=0;
static int log[8];
static int n=0;
struct C{double r,i;C(){}C(double a,double b):r(a),i(b){}C&operator+=(const C&o){r+=o.r;i+=o.i;return *this;}C operator+(const C&o)const{return C(r+o.r,i+o.i);}template<class U>C&operator*=(U k){r*=k;i*=k;return *this;}};
struct A{C w,x,y,z;C&get(int k){return k==0?w:k==1?x:k==2?y:z;}C&at(int k){log[n++]=k;t=t*10+k;return get(k);}};
static C mk(int k){t=t*10+k;return C(k,k);}
static int check(){A a;for(int i=0;i<4;++i)a.get(i)=C(i,i);a.at(1)=a.at(2)+a.at(3);if(t!=231&&t!=321)return 1;t=0;a.at(1)+=a.at(2);if(t!=21)return 2;t=0;a.at(0)=mk(5);if(t!=50)return 3;t=0;a.at(0)+=mk(6);if(t!=60)return 4;t=0;a.at(0)*=(t=7,2);if(t!=70)return 5;return (int)(a.w.r+a.x.r)-29;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('copies-and-moves', 42, '''
struct S{int v;S(int x):v(x){}S(const S&o):v(o.v){}S&operator=(const S&o){v=o.v+1;return *this;}S&operator=(S&&o){v=o.v+100;o.v=0;return *this;}~S(){}};
static int t=0;
static S&pick(S&s,int k){t=t*10+k;return s;}
static S mk(int k){t=t*10+k;return S(k);}
static int check(){S a(1),b(2);pick(a,1)=mk(2);if(t!=21||a.v!=102)return 1;t=0;pick(a,1)=pick(b,2);if(t!=21||a.v!=3)return 2;t=0;pick(a,1)=static_cast<S&&>(pick(b,2));if(t!=21||a.v!=102||b.v!=0)return 3;t=0;pick(a,3)=7;return a.v-107+t-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('pointers-and-values', 42, '''
struct V{int*p;int&operator[](int i){return p[i];}V&operator-=(int k){p[0]=p[0]+k;return *this;}V&operator+=(const char*s){p[0]+=s[0]-'a';return *this;}};
static int c=0;
static V&id(V&v){c++;return v;}
static int check(){int a[2]={1,2};V v={a};id(v)-=c+1;if(a[0]!=2)return 1;id(v)+="c";const char*q="d";id(v)+=q;return a[0]-7+c-3;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('receiver-with-effects', 42, '''
struct V{int k;V&operator+=(int x){k+=x;return *this;}V&operator-=(double x){k-=(int)x;return *this;}};
static int check(){V a[2]={{1},{2}};V*p=a;*p++ +=3;p->k=9;(*p)+=p->k;V&r=(*p-=2.0)+=1;return a[0].k-4+r.k-17;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('assignment-results', 42, '''
struct Sum{int n;Sum&operator+=(Sum o){n+=o.n;return *this;}};
static int check(){Sum s{1};(s+=Sum{2})+=Sum{3};return s.n-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('returned-list-of-a-destroyed-class', 42, '''
struct S{int v;S(int x):v(x){}~S(){}};
static S f(){return {1};}
static int check(){S s=f();return s.v-1;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('struct S{int v;S&operator=(const S&o){v=o.v;return *this;}};struct T{int v;};void f(S&s,T&t){s=t;}', 'cpp.no-viable-overload'),
    ('struct S{int v;S&operator+=(const S&o){v+=o.v;return *this;}};struct T{int v;};void f(S&s,T&t){s+=t;}', 'cpp.no-viable-overload'),
    ('struct S{int v;S&operator=(const S&o){v=o.v;return *this;}};void f(const S&a,S&b){a=b;}', 'cpp.no-viable-overload'),
    ('struct S{int v;};void f(const S&a,S&b){a=b;}', 'cpp.const-assignment'),
    ('struct S{const int v;};void f(S&a,S&b){a=b;}', 'cpp.use-of-deleted-function'),
    ('struct S{int v;S&operator=(S&&o){v=o.v;return *this;}};void f(S&a,S&b){a=b;}', 'cpp.use-of-deleted-function'),
    ('class S{int v;S&operator=(const S&o){v=o.v;return *this;}};void f(S&a,S&b){a=b;}', 'cpp.member-access'),
    ('struct S{int v;S&operator+=(long){return *this;}S&operator+=(double){return *this;}};void f(S&s){s+=1;}', 'cpp.ambiguous-overload'),
    ('struct S{int v;S operator+=(int x){v+=x;return *this;}};void f(S&s){S&r=(s+=1);}', 'cpp.invalid-reference-binding'),
    ('struct S{int v;void operator+=(int x){v+=x;}};void f(S&s){(s+=1)+=2;}', 'cpp.not-lvalue'),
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


@pytest.mark.parametrize('source,code', INVALID)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source', [source for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_them_too(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
