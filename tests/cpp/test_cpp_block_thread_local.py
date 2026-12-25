"""Block-scope thread_local objects with constant initializers.

N4659 [basic.stc.thread], [stmt.dcl]/4: each thread has its own object, which a
constant initializer sets before the thread runs any code. The object of an
inline function or of a template specialization is the same one in every unit
([dcl.inline]/6). GAPS are valid C++17 that is not implemented.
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
    ('objects-keep-their-values', 42, '''
int f(){thread_local static int n=1;for(int i=0;i<3;i++){thread_local unsigned long long q=5;q+=i;n+=q;}return n;}
static int check(){if(f()!=1+5+6+8)return 1;return f()-(20+8+9+11);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('specializations-have-their-own-objects', 42, '''
template<class T>T*f(){thread_local T n=T(3);return &n;}
static int check(){*f<int>()+=1;*f<int>()+=2;return *f<int>()+int(*f<long>())-9;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('member-function', 42, '''
struct S{static int*p(){thread_local int n=6;return &n;}int f(){thread_local int n=2;return n+++*p();}};
static int check(){S a,b;*S::p()=7;return a.f()+b.f()-(9+10);}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('template-body', 42, '''
template<class T>int f(T v){thread_local T n=3;n+=v;return int(n);}
int cpp_test_entry() { f(1); f(30L); return f(4) + f(1L); }
'''),
    ('constant-object', 42, '''
int f(){thread_local const int k=3;return k;}
static int check(){return f()+f()-6;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('int f(){thread_local thread_local int n=1;return n;}int main(){return 0;}', 'cpp.invalid-storage-specifier'),
    ('constexpr int f(){thread_local int n=1;return n;}int main(){return 0;}', 'cpp.invalid-constexpr-function'),
]
GAPS = [
    ('int g();int f(){thread_local int n=g();return n;}int main(){return 0;}', 'cpp.unsupported.dynamic-initialization'),
    ('int f(){thread_local constexpr int c=4;return c;}', 'cpp.unsupported.syntax'),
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


STATE = '''
inline int *state() { thread_local int s[3] = {0, 4}; return s; }
inline int &count() { static thread_local int n = 5; return n; }
template<class T> T *slot() { thread_local T v = T(7); return &v; }
inline unsigned long long *zero() { thread_local unsigned long long z[40]; return z; }
int *other_state();
int &other_count();
int *other_slot();
unsigned long long *other_zero();
'''
OWNER = STATE + '''
int cpp_test_entry() {
    state()[0] = 9;
    count() = 11;
    *slot<int>() = 1;
    zero()[39] = 5;
    if (state()[0] != 9 || state()[1] != 4 || count() != 11 || *slot<long>() != 7) return 1;
    if (other_state() != state() || &other_count() != &count() || other_slot() != slot<int>()) return 2;
    if (other_count() != 11 || *other_slot() != 1 || other_zero()[39] != 5) return 3;
    return 42;
}
'''
USER = STATE + '''
int *other_state() { return state(); }
int &other_count() { return count(); }
int *other_slot() { return slot<int>(); }
unsigned long long *other_zero() { return zero(); }
'''


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_share_the_object_of_an_inline_function(tmp_path, monkeypatch):
    owner, user = units(OWNER)[0][1], units(USER)[0][1]
    assert run_owned_cpp((('owner.cpp', owner), ('user.cpp', user)), tmp_path, monkeypatch) == 42


def test_units_share_the_object_of_an_inline_function_in_linux_artifacts(owned_only):
    sources = tuple((name, units(text, 'x86_64-unknown-linux-gnu')[0][1])
                    for name, text in (('owner.cpp', OWNER), ('user.cpp', USER)))
    artifact = compile_host_cpp(sources)
    assert 'weak_odr thread_local global' in artifact.ir[0]
    assert 'weak_odr thread_local global' in artifact.ir[1]
