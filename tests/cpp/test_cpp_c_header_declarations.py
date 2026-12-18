"""Declarations that C headers write and C++ units include.

N4659 [dcl.link], [basic.link], [dcl.enum], [dcl.type.elab], [dcl.stc].
https://timsong-cpp.github.io/cppwp/n4659/dcl.link
A static function inside `extern "C"` keeps internal linkage. `typedef enum`,
elaborated `struct`/`enum` types, `visibility` attributes, and declarations of
class objects defined elsewhere follow CPython's and NumPy's public headers;
the programs below are original.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('static-functions-typedef-enums-and-unions', 40, r'''
extern "C"{ static inline int twice(int x){return x*2;} static int base=20; static inline double half(double d){return d/2;} int cpp_c_named(int x){return twice(x)+base;} }
typedef enum Lock{L0=0,L1=1,L2}Lock; typedef enum{A=4,B}Anon;
__attribute__((visibility("hidden"))) int hid(void);
int hid(void){return 2;}
int cpp_test_entry(){Lock l=L2; Anon b=B; const union{unsigned i;float f;}u={0x7f800000UL}; struct{int x,y;}p={1,2};
 if(!(u.f>1e38f))return 1; if(p.x+p.y!=3)return 2; return cpp_c_named(10)+(int)half(4)-(int)l+(int)b-hid()-3;}'''),
    ('extern-objects-and-elaborated-types', 35, r'''
extern "C"{struct Big;extern struct Big g1,g2;extern int c1,c2,*c3;struct Pt{int x,y;};extern Pt p1,p2;struct Big{long v[4];};}
struct Q{int x;};extern const Q q1;union U{int x;};extern U u1;
enum Col{red=3};enum Col paint(enum Col c){return c;}typedef enum Col Col2;
int cpp_test_entry(){Col2 c=paint(red);return (int)c+(int)sizeof(Big);}'''),
    ('function-pointer-members-and-parameters', 16, r'''
struct S{int k;};using F=int(S*,int);using G=int(F*,S*);struct Table{F*call;G*apply;};
int cpp_test_entry(){return (int)sizeof(Table);}'''),
)
# Valid C++17 that must stay diagnosed, never miscompiled.
GAPS = (
    ('static-then-c-linkage-redeclaration',
     'extern "C"{static int f(){return 1;}}extern "C" int f();',
     'cpp.unsupported.c-linkage-internal'),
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


@pytest.mark.parametrize('name,source,code', GAPS, ids=[row[0] for row in GAPS])
def test_unimplemented_forms_stay_diagnosed(name, source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code
