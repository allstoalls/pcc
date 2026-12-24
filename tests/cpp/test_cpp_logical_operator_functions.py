"""Functions named `operator&&` and `operator||`, N4659 [over.oper], [over.match.oper]/2.

A call evaluates both operands, the left one first. The built-in operators keep their short circuit.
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
    ('members-and-functions', 859314779, r'''
#include <cstdint>
''' + RECORDER + r'''
struct Bool { int8_t v; Bool operator&&(const Bool &o) const { return Bool{int8_t(v && o.v)}; } Bool operator||(const Bool &o) const { return Bool{int8_t(v || o.v)}; } Bool operator!() const { return Bool{int8_t(!v)}; } };
struct Term { int v; };
Term operator&&(Term a, Term b) { return Term{a.v * 10 + b.v}; }
int operator||(Term a, int b) { return a.v + b; }
Term next(int k) { printf("(%d) ", k); return Term{k}; }
struct Loud { int v; Loud(int k) : v(k) { printf("+%d ", v); } Loud(const Loud &o) : v(o.v) { printf("copy "); } ~Loud() { printf("-%d ", v); } bool operator||(const Loud &o) const { printf("or "); return false; } };
struct Converts { bool v; operator bool() const { return v; } };
struct Prefers { bool v; operator bool() const { return v; } Prefers operator&&(const Prefers &) const { return Prefers{true}; } };
enum class Mode { a = 1, b = 2 };
int operator&&(Mode x, Mode y) { return int(x) * 10 + int(y); }
Mode operator||(Mode x, Mode y) { return y; }
bool hit() { printf("hit "); return true; }
int cpp_test_entry() {
    Bool t{1}, n{0}; printf("%d %d %d\n", (t && n).v, (t || n).v, (!t || !n).v);
    printf("%d %d\n", (Term{1} && Term{2} && Term{3}).v, Term{4} || 5);
    printf("%d\n", (next(0) && next(1)).v); printf("%d\n", next(2) || 3);
    printf("%d\n", int(Loud(1) || Loud(2)));
    Converts c{false}; bool r = c && hit(); printf("%d ", r); r = r || (Converts{true} || hit()) || hit(); printf("%d\n", r);
    Prefers p{false}, q{false}; printf("%d %d\n", int(bool(p && q)), int(p && true));
    printf("%d %d\n", Mode::a && Mode::b, int(Mode::a || Mode::b));
    printf("%d %d\n", t.operator||(n).v, operator&&(Term{5}, Term{6}).v);
  return recorded();
}
'''),
)
INVALID = (
    'struct B {}; int operator&&(B a);',
    'int operator||(int a, int b);',
    'struct B {}; int operator||(B a, B b = B());',
    'struct B { int operator&&(int, int); };',
    'struct B {}; struct C {}; int operator&&(B, B); int f() { return C{} && C{}; }',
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
