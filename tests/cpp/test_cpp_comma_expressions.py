"""Comma expressions with class operands and the comma operator function.

N4659 [expr.comma], [over.match.oper]/9: without a viable function the comma is the built-in one.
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
    ('comma-expressions', 289299620, r'''
#include <string>
''' + RECORDER + r'''
struct Pair { int a, b; };
struct Trace { int id; explicit Trace(int n) : id(n) { printf("+%d ", n); } ~Trace() { printf("-%d ", id); } };
struct List { int items[8]; int n = 0; List &operator,(int k) { items[n++] = k; return *this; } List &operator,(const char *s) { items[n++] = s[0]; return *this; } };
struct Left { int v; }; struct Right { int v; };
int operator,(Left l, Right r) { return l.v * 10 + r.v; }
Trace make(int n) { return Trace(n); } std::string text() { return "text"; }
int cpp_test_entry() {
    Pair p{1, 2}, q{3, 4}; int n = (p, 5); Pair &r = (p, q); (r, p).a = 9; printf("%d %d %d\n", n, r.b, p.a);
    List l; (l, 1, 2, "x"), 7; printf("%d %d %d %d\n", l.n, l.items[0], l.items[1], l.items[2]);
    Left a{4}; Right b{2}; printf("%d %d\n", (a, b), (b, a).v);
    int m = (make(1), Trace(2), printf("in "), 6); printf("%d\n", m);
    std::string s; for (int i = 0; i < 2; ++i, s += "k") s += "i"; printf("%s %zu\n", s.c_str(), (text(), s += "z", s.size()));
  return recorded();
}
'''),
)
INVALID = (
    'struct S { int n; }; int f(S a, S b) { return (a, b); }',
    'struct S { int n; void operator,(int); }; int f(S a) { return (a, 1); }',
    'struct S { int n; void operator,(int) = delete; }; void f(S a) { a, 1; }',
)
GAPS = (
    ('enum E { x }; int operator,(E, int);', 'cpp.unsupported.class-operators'),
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
