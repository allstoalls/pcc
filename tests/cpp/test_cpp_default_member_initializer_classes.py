"""Default member initializers of class type, and those that make class temporaries.

N4659 [class.mem]/6-7, [class.base.init]/9: every constructor evaluates them anew.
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
    ('bound-for-each-constructor', 2075761662, r'''
#include <optional>
#include <string>
#include <type_traits>
''' + RECORDER + r'''
int serial; int next() { return ++serial; }
struct Loud { int id; Loud(int n) : id(n) { printf("+%d ", n); } Loud(const Loud &o) : id(o.id + 100) { printf("c%d ", id); } ~Loud() { printf("-%d ", id); } };
struct Pair { Loud a, b; int c = 9; };
struct Values {
    std::string text = "text", copy = text + "!", empty;
    Loud loud = 5, made = Loud(6), direct{7};
    Pair pair = {1, 2}, other{3, 4};
    int length = (int)std::string("temporary").size(), order = next();
    std::optional<int> none = std::nullopt, some = 4;
    double x = 1.5, y{2.5}; unsigned char small{200}; const char *p = nullptr, *q = text.c_str();
    Values() = default;
    Values(int n) : text("given"), loud(n) {}
};
template<class T, class U> struct Two { T t; U u; };
struct Templates { int before = 1; Two<int, long> two = Two<int, long>{1, 2}; int less = before < 3, after = 4; };
struct Quiet { std::optional<int> n = std::nullopt; };
struct Noisy { Loud l = 1; };
int cpp_test_entry() {
    { Values v; printf("| %s %s %s %d %d %d ", v.text.c_str(), v.copy.c_str(), v.empty.c_str(), v.loud.id, v.pair.b.id, v.other.c); 
      printf("%d %d %d %d %g %d %d ", v.length, v.order, v.none.has_value(), *v.some, v.x + v.y, v.small, v.q == v.text.c_str()); } printf("\n");
    { Values v(8); printf("| %s %s %d ", v.text.c_str(), v.copy.c_str(), v.order); } printf("\n");
    Templates t; printf("%d %ld %d %d\n", t.two.t, t.two.u, t.less, t.after);
    printf("%d %d\n", std::is_nothrow_default_constructible<Quiet>::value, std::is_nothrow_default_constructible<Noisy>::value);
  return recorded();
}
'''),
)
INVALID = (
    'struct S { explicit S(int); }; struct T { S s = 1; };',
    'struct S { S(int); }; struct T { S s = "x"; };',
    'struct S { S(int); }; struct T { S s = {1, 2}; };',
    'struct S { S(int); }; struct T { S s{}; };',
    'struct S { int n; }; struct T { S s = 1; };',
    'struct T { int a = 1 b; };',
)
GAPS = (
    ('struct S { static int f(int n = __builtin_LINE()); int line = __builtin_LINE(); };', 'cpp.unsupported.source-positions'),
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
