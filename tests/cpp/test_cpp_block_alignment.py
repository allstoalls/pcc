"""`alignas` on objects of block scope.

N4659 [dcl.align]: the strictest specifier applies, zero has no effect, and an
alignment weaker than that of the type is an error. The object has the address
that the alignment asks for, also above the alignment of the stack.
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
    ('scalars-arrays-and-templates', 42, '''
typedef unsigned long U;
template<class T,int N>int f(){alignas(16) T a[N];alignas(8) char c;a[0]=1;return (U(&a[0])%16)+(U(&c)%8)+sizeof(a);}
static int check(){alignas(16) int a[3]={1,2,3},b=4;alignas(double) char c=1;alignas(4) alignas(16) char d;alignas(0) int e=3;alignas(16) const long g=5;return U(a)%16+U(&b)%16+U(&c)%8+U(&d)%16+a[2]+b+c+e+g-16+f<int,3>()+f<char,5>()-17;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('above-the-stack-alignment', 42, '''
typedef unsigned long U;
int g(char*p){return U(p)%64;}
static int check(){char x;alignas(64) char a[7];alignas(32) char b[3];int s=0;for(int i=0;i<3;i++){alignas(64) char z[5];z[0]=x=i;s+=g(z);}return g(a)+U(b)%32+s;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('classes', 42, '''
struct S{int a;S(int x):a(x){}~S(){a=0;}};
typedef unsigned long U;
static int check(){alignas(16) S s(3);alignas(16) S t=S(4);struct P{int x,y;};alignas(16) P p={1,2};return s.a+t.a+p.x+p.y-10+U(&s)%16+U(&t)%16+U(&p)%16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('promoted-constant', 42, '''
static int check(){alignas(16) const long g=5;return g-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('int main(){alignas(2) int a;return 0;}', 'cpp.invalid-alignment'),
    ('int main(){alignas(3) int a;return 0;}', 'cpp.invalid-alignment'),
]
GAPS = [
    ('int f(){alignas(16) static int a=0;return a;}', 'cpp.unsupported.alignment'),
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
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
