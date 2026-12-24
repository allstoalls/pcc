"""Subscripts with a class operand: operators of a base class, braced arguments, temporaries and conversions.

N4659 [expr.sub], [over.sub]. Compared with a reference compiler.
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
    ('operands-and-arguments', 488167570, r'''
#include <string>
#include <vector>
''' + RECORDER + r'''
struct Cell { int row, column; };
struct Table {
  int cells[2][3] = {{1, 2, 3}, {4, 5, 6}};
  int &operator[](const Cell &c) { return cells[c.row][c.column]; }
  int operator[](const char *) const { return -1; }
};
struct Named : Table { std::string name = "table"; };
struct Window { int v[2] = {7, 8}; operator int *() { return v; } };
std::vector<int> numbers() { return {10, 20, 30}; }
int cpp_test_entry() {
  Named n; n[{1, 2}] = 60; printf("%d %d %d\n", n[{1, 2}], n[Cell{0, 1}], n["x"]);
  Window w; w[1] += 1; printf("%d %d %c\n", w[1], numbers()[2], std::string("abc")[1]);
  return recorded();
}
'''),
)
INVALID = (
    'struct K{private:int operator[](int i)const{return i;}};struct M:K{};int f(M&m){return m[3];}',
    'struct K{int operator[](int i)const{return i;}};int f(K&m){return m[{1,2}];}',
    'struct K{};int f(K&m){return m[1];}',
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
