"""goto and labels in functions, members and templates, executed and compared with a reference compiler.

N4659 [stmt.goto], [stmt.label], [stmt.dcl]/3. NumPy's merge sorts leave
through a label after releasing their buffers. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('jumps', 140469, '''
struct Walker { int n; int run() { top: if (n % 7) { ++n; goto top; } return n; } };
namespace {
struct Pod { int a, b; };
int cleanup(int n) {
    int err = 0, *p = nullptr, value = n;
    if (n == 0) return -1;
    if (n == 1) { err = 10; goto fail_0; }
    p = &value;
    if (n == 2) { err = 20; goto fail_1; }
    err = *p;
fail_1:
    err += 1;
fail_0:
    return err;
}
int backward(int n) { int s = 0; again: s += n; if (--n > 0) goto again; return s; }
int nested(int n) {
    for (int i = 0; i < 9; i++) { int k = i * i; for (int j = 0; j < 9; ++j) { if (k + j == n) goto done; } }
    return 99;
done:
    return 7;
}
int uninitialized(int n) { goto in; int y; int v[3]; in: y = n; v[2] = y; { goto deep; } n = 0;
    deep: return y + v[2] + n; }
int into(int n) { int s = 0; goto in; while (n > 0) { s += 100; in: s++; n--; } return s; }
int same(int n) { l: if (n > 4) { n -= 3; goto l; } { int n = 5; l2: if (n < 7) { n++; goto l2; } return n * 10; } }
int record(int n) { Pod p = {n, 2}; again: if (p.a > 10) { p.a -= 7; goto again; } out: return p.a * 10 + p.b;
    goto out; }
int selected(int n) { switch (n) { case 1: n = 8; goto common; case 2: return 2; common: case 3: return n + 1;
    default: goto common; } }
template <class T> static T down(T n) { T s = 0; next: if (n > 0) { s += n; n -= 2; goto next; } return s; }
template <class T> T plain(T *items, int count) { T best = items[0]; int i = 1; scan: if (i < count) {
    if (best < items[i]) best = items[i]; i++; goto scan; } return best; }
int declared(int n) { if (n) goto x; x: int k = n + 1; return k; }
}
int cpp_test_entry() {
    int items[4] = {3, 9, 4, 1}; double reals[3] = {1.5, 0.5, 2.25}; Walker w = {15};
    long total = cleanup(0) + cleanup(1) * 3 + cleanup(2) * 5 + cleanup(7) * 7;
    total = total * 31 + backward(4); total = total * 31 + nested(12) + nested(80);
        total = total * 31 + uninitialized(6);
    total = total * 31 + into(2); total = total * 31 + same(9); total = total * 31 + record(30);
    total = total * 31 + selected(1) * 100 + selected(2) * 10 + selected(3) + selected(5);
    total = total * 31 + w.run(); total = total * 31 + down(9) + (int)down(5.5);
        total = total * 31 + plain(items, 4) + (int)(plain(reals, 3) * 4);
    total = total * 31 + declared(0) + declared(5);
    return (int)(total % 1000003);
}
'''),
    ('members-of-templates', 31817, '''
struct K {
    int b[2];
    template <class T> T loop(T x, int n) { int i = 0; again: x += b[1]; if (++i < n) goto again; return x; }
    template <class T> static int first(const T *p, int n, T want) {
        for (int i = 0; i < n; ++i) { if (p[i] == want) { n = i; goto found; } }
        return -1;
    found:
        return n;
    }
    template <class T> int past(T x);
};
template <class T> int K::past(T x) { if (x > 2) goto out; b[0] += 5; out: return b[0] + (int)x; }
template <class U> struct Box {
    U value;
    int halves() { int n = 0; more: if (value > 1) { value = value / 2; ++n; goto more; } return n; }
};
int cpp_test_entry() {
    K k{{1, 2}};
    int v[] = {4, 5, 6}; char c[] = {'a', 'b'};
    Box<int> whole{40}; Box<double> real{40.0};
    int total = k.loop(1, 3) + (int)(k.loop(0.5, 4) * 10);
    total = total * 7 + K::first(v, 3, 6) + K::first(c, 2, 'b') * 3 + K::first(v, 3, 9) * 5;
    total = total * 7 + k.past(1) + k.past(3.5) * 3;
    return total * 7 + whole.halves() + real.halves() * 3;
}
'''),
)
ADMITTED = (
    'struct S { ~S(); int a; }; int f(int n) { S s; again: if (n--) goto again; return n; }',
    'int f(int n) { int x = 1; goto x; x: return x; }',
    'int f(int n) { goto x; int y; x: y = n; return y; }',
    'int f(int n) { x: ; return n; goto x; }',
    'int f(int n) { if (n) x: n = 3; else goto x; return n; }',
    'int f(int n) { goto x; using T = int; typedef long U; x: return sizeof(U) + T(n); }',
)
INVALID = (
    ('int f(int n) { goto x; }', 'cpp.undeclared-label'),
    ('int f(int n) { x: return n; x: return 1; }', 'cpp.duplicate-label'),
    ('int f(int n) { x: }', 'cpp.label-statement-required'),
    ('int f(int n) { goto x; int y = 3; x: return y; }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { goto x; { int y = 3; x: return y; } }', 'cpp.jump-bypasses-initialization'),
    ('struct S { S(); int a; }; int f(int n) { goto x; S s; x: return n; }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { if (n) goto x; switch (n) { case 1: int k = 2; x: return k; } return 0; }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { goto x; int &r = n; x: return n; }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { goto x; const int c = 4; x: return n; }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { for (int i = 0; i < n; ++i) { in: n--; } if (n > 4) goto in; return n; }', 'cpp.jump-bypasses-initialization'),
    ('template <class T> T f(T n) { goto x; T y = 3; x: return n; } int g() { return f(3); }', 'cpp.jump-bypasses-initialization'),
    ('int f(int n) { x: n++; return n; } int g(int n) { goto x; }', 'cpp.undeclared-label'),
    ('template <class T> T f(T n) { goto x; } int g() { return f(3); }', 'cpp.undeclared-label'),
)
GAPS = (
    ('struct S { ~S(); int a; }; int f(int n) { { S s; goto x; } x: return n; }', 'cpp.unsupported.goto-lifetime'),
    ('struct S { ~S(); int a; }; int f(int n) { again: S s; if (n--) goto again; return n; }', 'cpp.unsupported.goto-lifetime'),
    ('template <class T> T f(T n) { if constexpr (sizeof(T) == 4) { goto x; x: n = 1; } return n; } int g() { return f(3); }', 'cpp.unsupported.goto'),
    ('int f(int n) { goto x; struct P { int a; } p; x: p.a = n; return p.a; }', 'cpp.unsupported.goto-lifetime'),
    ('int f(int n) { goto x; static int k = 4; x: return k; }', 'cpp.unsupported.goto-lifetime'),
)


def units(source):
    return (('%s.cpp', source),)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output
