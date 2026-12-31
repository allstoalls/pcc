"""Functions that return references and pointers to arrays: `auto f(T (&)[N]) -> char (&)[N]`.

N4659 [dcl.fct]/2,11, [temp.deduct.type]/8. The bound of the array can be a
template parameter, before the name of the function or in a trailing result.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('templates-with-either-form', 992, r'''
template <class T, unsigned long N> auto Dep(T (&v)[N]) -> T (&)[N] { return v; }
template <class T, unsigned long N> T (&Dep2(T (&v)[N]))[N] { return v; }
template <class T, unsigned long N> auto Point(T (&v)[N]) -> T (*)[N] { return &v; }
int cpp_test_entry() { int v[3] = {1, 2, 3}; Dep(v)[1] = 9; Dep2(v)[2] = 8; return (*Point(v))[1] * 100 + v[2] * 10 + sizeof(Dep(v)); }
'''),
    ('classes-and-ordinary-functions', 4050, r'''
struct P { int a, b; };
static P store[3] = {{1, 2}, {3, 4}, {5, 6}};
P (&all())[3] { return store; }
auto more() -> P (&)[3] { return store; }
template <class T, unsigned long N> T (&same(T (&v)[N]))[N] { return v; }
template <class T, unsigned long N> auto again(T (&v)[N]) -> T (&)[N] { return v; }
int cpp_test_entry() { same(store)[1].b = 40; again(store)[2].a = 50; return all()[1].b * 100 + more()[2].a; }
'''),
    ('pointers-rows-and-members', 60679, r'''
struct P { int a, b; };
template <class T, unsigned long N> int total(T (*v)[N]) { int r = 0; for (unsigned long i = 0; i < N; ++i) r += (*v)[i]; return r; }
template <class T, unsigned long N> T (*prefix(T (&v)[N]))[N] { return &v; }
template <class T, unsigned long N, unsigned long M> auto inner(T (&v)[N][M]) -> T (&)[M] { return v[N - 1]; }
template <class T, unsigned long N> auto counted(T (&v)[N]) -> char (&)[N];
struct Holder { int v[4] = {1, 2, 3, 4}; template <class T> auto pick(T) -> int (&)[4] { return v; } int (&raw())[4] { return v; } };
int cpp_test_entry() {
  int v[3] = {1, 2, 3}, w[2][5] = {}; w[1][4] = 7; Holder h; h.pick(1.5)[0] = 30; h.raw()[1] = 20;
  return total(&v) * 10000 + total(prefix(v)) * 100 + inner(w)[4] + sizeof(inner(w)) + sizeof(counted(w)) + h.v[0] + h.v[1];
}
'''),
    ('sizes-of-arrays', 7367, r'''
#include <cstddef>
template <typename T, size_t N> auto Helper(const T (&array)[N]) -> char (&)[N];
template <typename T, size_t N> char (&Plain(const T (&array)[N]))[N];
struct P { int a, b, c; };
static const P table[] = {{1, 2, 3}, {4, 5, 6}, {7, 8, 9}};
int cpp_test_entry() {
  int v[7]; char text[] = "hello";
  int total[sizeof(Helper(v))] = {};
  return sizeof(Helper(v)) * 1000 + sizeof(Helper(table)) * 100 + sizeof(Plain(text)) * 10 + sizeof(total) / sizeof(int);
}
'''),
)
INVALID = (
    ('int f()[3];', 'cpp.invalid-function-return'),
    ('auto f() -> int[3];', 'cpp.invalid-function-return'),
    ('template<class T,int N>T f(T(&v)[N])[N];', 'cpp.invalid-function-return'),
    ('template<class T,int N>auto f(T(&v)[N])->T(&)[N];int g(){int v[2];return sizeof(f(v,1));}', 'cpp.no-viable-overload'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux)
    assert artifact == compile_host_cpp(linux)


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
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


def test_the_bound_is_a_template_parameter_in_the_symbol_name():
    # The reference compiler gives these names.
    ir = compile_host_cpp(units('''template <class T, unsigned long N> T (*prefix(T (&v)[N]))[N] { return &v; }
template <class T, unsigned long N> auto again(T (&v)[N]) -> T (&)[N] { return v; }
template <class T, unsigned long N> int total(T (*v)[N]) { return (*v)[0]; }
int cpp_test_entry() { int v[3] = {1, 2, 3}; return total(&v) + again(v)[1] + (*prefix(v))[2]; }''')).ir[0]
    for name in ('_Z5againIiLm3EERAT0__T_S2_', '_Z5totalIiLm3EEiPAT0__T_', '_Z6prefixIiLm3EEPAT0__T_RS1_'):
        assert '@' + name + '(' in ir
