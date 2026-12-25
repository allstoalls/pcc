"""Several declarators in one declaration, in blocks, namespaces and for loops.

N4659 [dcl.decl]/3: each init-declarator is analyzed as if it were alone, in
order, so a later one sees the earlier names and their initialized values.
https://timsong-cpp.github.io/cppwp/n4659/dcl.decl#3
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('pointers-arrays-references-and-loops', 1591, r'''
int cpp_test_entry(){int a=1,*p=&a,b[3]={1,2,3},&r=b[1];int s=0;for(int i=0,j=3;i<j;++i,--j)s+=i*10+j;r=9;return *p+b[1]*10+s*100;}'''),
    ('objects-are-destroyed-in-reverse-order', 24891590, r'''
int n;struct D{int k;D(int a){k=a;n=n*10+k;}~D(){n=n*10+k+5;}};
int run(){D a(1),b(2);for(int i=0,j=2;i<j;++i){D c(3);}return n;}
int cpp_test_entry(){int r=run();return n*2+r;}'''),
    ('every-initializer-form', 54324, r'''
struct S{int n;S(int v):n(v){}~S(){++dead;}static int dead;};int S::dead=0;
int f(int k){int a=k,b=a+1,*p=&b,c[2]={a,b};const int d=3,e=d+1;unsigned u=1u,v(2u);
 int &r=a,&q=b;r=10;q+=1; int z,w;z=1;w=2;
 for(int i=0,j=5;i<j;++i,--j)z+=i*j; return a+b+*p+c[0]+c[1]+d+e+(int)u+(int)v+z+w;}
int g(){S a(1),b{2},c=3;return a.n+b.n*10+c.n*100;}
int cpp_test_entry(){return f(4)*1000+g()+S::dead;}'''),
    ('namespace-objects', 43236, r'''
int ga=1,gb=2,*gp=&gb;static int sa=3,sb=4;constexpr int ka=5,kb=ka+1;
namespace N{int x,y=7;const int z=8,w=9;}
int cpp_test_entry(){*gp=20;return ga+gb*10+sa*1000+sb*10000+ka+kb+N::x+N::y+N::z+N::w;}'''),
    ('templates', 982, r'''
template<class T> int sum(T a){T x=a,y=x+1;int r=0;for(T i=0,j=3;i<j;++i,--j)r+=i+j;return r+x*10+y*100;}
int cpp_test_entry(){return sum(5)+sum(2L);}'''),
    ('static-const-declarators', 42, r'''
int cpp_test_entry() { static const int a = 40, b = 2; const static unsigned char k[] = {1, 2, 3}, z = 4;
  int v[a + b]; constexpr static int c = 1, d = 2;
  return sizeof v / sizeof *v == 42 && k[2] + z == 7 && c + d == 3 ? 42 : 0; }
'''),
)
INVALID = (
    ('duplicate-name',
     'int f(){int a=1,a=2;return a;}'),
    ('later-name-is-not-visible',
     'int f(){int a=b,b=1;return a;}'),
    ('duplicate-namespace-object',
     'int a=1,a=2;'),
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
    rejected, message = reference_rejects(units(source), tmp_path)
    assert rejected, message
