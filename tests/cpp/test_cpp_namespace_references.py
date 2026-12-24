"""References at namespace scope.

N4659 [dcl.init.ref], [basic.start.static], [basic.start.dynamic]: a constant address, or code before main.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('references', 1273235648, r'''
''' + RECORDER + r'''
struct Object { int n; Object(int k) : n(k) {} void add() { ++n; } };
inline Object &make() { static Object o(3); return o; }
static Object &shared = make();
int g = 3;
int &r = g;
const int &c = g;
int a[4] = {1, 2, 3, 4};
int &e = a[2];
namespace n { extern int &later; int f() { return later; } int &later = g; }
int fn(int x) { return x; }
int (&fr)(int) = fn;
int &&no = static_cast<int &&>(g);
struct S { int x, y; };
S s{5, 6};
int &m = s.y;
int *allocate() { return new int(7); }
int &h = *allocate();
int &q(h);
int &p{h};
struct B { int b = 1; virtual ~B() {} };
struct D : B { int d = 2; };
D &d = *new D;
B &b = d;
int x = 1, &y = x, z = 3;
template<class T> struct H { static H &get() { static H h; return h; } T n = 2; };
static H<int> &instance = H<int>::get();
int &local() { static int &kept = *new int(5); return kept; }
int cpp_test_entry() {
    shared.add();
    r = 4;
    y = 2;
    local() = 8;
    printf("%d %d %d %d %d %d %d\n", shared.n, make().n, c, e, n::f(), fr(2), no);
    printf("%d %d %d %d %d\n", m, h, int(&q == &h), p, b.b);
    printf("%d %d %d %d\n", x, z, instance.n, local());
  return recorded();
}
'''),
)
INVALID = (
    'int &r;',
    'const int g = 1; int &r = g;',
    'int &r = 5;',
    'int g; int &r = g; int &r = g;',
    'extern int &r; extern long &r;',
)
GAPS = (
    ('const int &r = 5;', 'cpp.unsupported.references'),
    ('int g; inline int &r = g;', 'cpp.unsupported.references'),
    ('int g; constexpr int &r = g;', 'cpp.unsupported.references'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
