"""C library functions that take a callback, and the overloads of std::abs and std::div.

N4659 [alg.c.library], [support.start.term], [c.math.abs]. A callback can have
C or C++ language linkage. As in GCC and Clang, the linkage is no part of the
function type, so the one function of the C library takes both.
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
    ('sorting-and-searching', 986020, '''
#include <cstdlib>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
static int less(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }
extern "C" int greater(const void *a, const void *b) { return *(const int *)b - *(const int *)a; }
int cpp_test_entry() {
  int v[] = {3, 1, 2}, key = 2;
  std::qsort(v, 3, sizeof(int), less);
  int *p = (int *)std::bsearch(&key, v, 3, sizeof(int), less);
  note(v[0]); note(v[1]); note(v[2]); note((int)(p - v));
  qsort(v, 3, sizeof(int), greater);
  note(v[0]);
  return trace;
}
'''),
    ('division-and-absolute-values', 652261, '''
#include <cmath>
#include <cstdlib>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
int cpp_test_entry() {
  std::ldiv_t d = std::div(17L, 5L);
  std::lldiv_t e = std::div(19LL, 4LL);
  std::div_t f = std::div(23, 7);
  note((int)d.quot); note((int)d.rem); note((int)e.quot); note((int)e.rem); note(f.quot); note(f.rem);
  long a = -3;
  long long b = -4;
  float g = -1.5f;
  double h = -2.5;
  long double l = -3.5L;
  note((int)std::abs(a)); note((int)std::abs(b)); note((int)(std::abs(g) * 2)); note((int)(std::abs(h) * 2));
  note((int)(std::abs(l) * 2)); note(std::abs(-6)); note(sizeof(std::abs(g)) == sizeof(float));
  return trace;
}
'''),
    ('exit-handlers-with-either-linkage', 42, '''
#include <cstdlib>
static int trace;
static void note(int value) { trace = (trace * 31 + value) % 1000003; }
static void finish() { if (trace != 4932) _Exit(1); }
static void first() { note(3); }
extern "C" { static void second() { note(4); } }
int cpp_test_entry() {
  std::atexit(finish);
  std::atexit(first);
  atexit(second);
  note(5);
  return 42;
}
'''),
]
INVALID = [
    ('#include <cstdlib>\nstatic void f(int){}int main(){return std::atexit(f);}', 'cpp.no-viable-overload'),
]
# Valid C++17 that stays diagnosed.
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
