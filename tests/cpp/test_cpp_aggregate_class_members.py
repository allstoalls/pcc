"""Aggregates and results whose members are empty classes with constructors.

N4659 [dcl.init.aggr]/3 and /12, [class.temporary]/3: an expression or a
converting constructor initializes such a member, and a call returns and takes the class
as C does.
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
    ('empty-members', 1140631297, r'''
''' + RECORDER + r'''
struct D { D() noexcept = default; template<class... A> D(A&&...) noexcept {} };
struct R { D in; char *out; };
R f(char *p) { return {D(), p}; }
struct Q { double a; D gone; Q(double d) : a(d) {} };
Q q(double d) { return Q(d); }
struct W { D x, y; int n; W(int k) : n(k) {} };
W w(W a, W b) { return W(a.n * b.n); }
struct F { D x; float a, b; F(float p, float q) : a(p), b(q) {} };
F swap(F v) { return F(v.b, v.a); }
struct Big { D x; long a[4]; Big(long k) { for (int i = 0; i < 4; ++i) a[i] = k + i; } };
long sum(Big b) { return b.a[0] + b.a[3]; }
Big make(long k) { Big b(k); b.a[1] = 100; return b; }
template<class T> struct Pair { T in; char tag; };
template<class T> Pair<T> pack(T t, char c) { return {t, c}; }
int cpp_test_entry() {
    char text[] = "text";
    R r = f(text);
    printf("%s %zu\n", r.out, sizeof(R));
    printf("%g %zu\n", q(2.5).a, sizeof(Q));
    printf("%d %zu\n", w(W(6), W(7)).n, sizeof(W));
    F s = swap(F(1.5f, 2.5f));
    printf("%g %g %zu\n", s.a, s.b, sizeof(F));
    Big b = make(5);
    printf("%ld %ld %zu\n", sum(b), b.a[1], sizeof(Big));
    R converted = {5, text + 1};
    printf("%s\n", converted.out);
    auto p = pack(D(), 'x');
    printf("%c %zu\n", p.tag, sizeof(p));
    R other = r;
    r.out = nullptr;
    r = other;
    printf("%s\n", r.out);
  return recorded();
}
'''),
)
INVALID = (
    'struct D { explicit D(int) {} }; struct R { D d; int n; }; R f() { return {1, 2}; }',
    'struct D { D(int) {} }; struct R { D d; int n; }; struct Z {}; R f() { return {Z(), 2}; }',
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
