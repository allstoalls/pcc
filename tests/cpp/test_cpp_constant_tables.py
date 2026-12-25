"""Constant arrays in functions, N4659 [dcl.constexpr], [basic.def.odr], [stmt.dcl].

The tables of inline functions and template specializations are one object in
the whole program. The expected values come from the reference compiler.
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
    ('shared', 1047280845, r'''
#include <cstddef>
''' + RECORDER + r'''
inline unsigned long mod0(unsigned long) { return 0; }
inline unsigned long mod2(unsigned long h) { return h % 2; }
struct Policy {
    unsigned long (*at)(unsigned long);
    int pick(int i) {
        static constexpr unsigned long (*const table[])(unsigned long) = {&mod0, &mod2};
        at = table[i];
        return int(at(7));
    }
};
int g = 4;
enum class E : unsigned char { a = 3 };
struct Named { int a; const char *b; constexpr Named(int x, const char *y) : a(x + 1), b(y) {} };
struct Row { int a; const char *b; };
inline double sum() { static constexpr double k = 1.5; static double total = 2.5; total += k; return total + *&k; }
inline int pointers() {
    static constexpr int *p = &g; static int *const q = &g; static int *r = &g;
    return *p + *q + *r + (&p != nullptr);
}
inline const char *text(int i) {
    static constexpr const char *names[] = {"ab", "cd"}; static const char *other[] = {"ef", "gh"};
    other[0] = "xy";
    return i ? names[i - 1] : other[0];
}
inline float floats(int i) { static const float k[3] = {1.5f, 2.5f}; static constexpr double z[2] = {0.5}; return k[i] + float(z[0]); }
inline int scalars() {
    static constexpr E e = E::a; static const float x = 2.5f; static constexpr bool b = true;
    const E *p = &e; const float *q = &x;
    return int(*p) * 10 + int(*q) + b;
}
inline double grid(int i, int j) { static const double m[2][3] = {{1, 2.5}, {3, 4, 5}}; return m[i][j]; }
inline int *places(int i) { static int *const m[2][2] = {{&g}, {nullptr, &g}}; return m[i][i]; }
inline const Named *named() { static constexpr Named n(3, "ab"); static_assert(n.a == 4, ""); return &n; }
inline const Row *rows() { static constexpr Row r[] = {{3, "ab"}, {4, "cd"}}; static_assert(r[1].a == 4, ""); return r; }
using F = int (*)();
inline int four() { return 4; }
inline F *functions() { static F t[2] = {four}; return t; }
template <class T> T *slot(int i) { static T a = 3; static T b = 4; static T *const table[2] = {&a, &b}; return table[i]; }
template <int... N> int packed(int i) { constexpr int t[] = {N...}; static constexpr int u[] = {(N * 2)...}; return t[i] + u[i]; }
int cpp_test_entry() {
    Policy p; printf("%d %d\n", p.pick(0), p.pick(1));
    sum(); printf("%d %d %d\n", int(sum() * 10), pointers(), scalars());
    printf("%s %s %s\n", text(0), text(1), text(2));
    printf("%d %d\n", int(floats(1) * 10), int(floats(2) * 10));
    printf("%d %d %d\n", int(grid(0, 1) * 2), int(grid(1, 2)), places(0) == places(1));
    printf("%d %s %d %s\n", named()->a, named()->b, rows()[1].a, rows()->b);
    functions()[1] = functions()[0]; printf("%d\n", functions()[1]());
    ++*slot<int>(0); ++*slot<long>(1); printf("%d %d %ld\n", *slot<int>(0), *slot<int>(1), *slot<long>(1));
    printf("%d %d\n", packed<1, 2, 3>(2), packed<4>(0));
  return recorded();
}
'''),
    ('blocks', 1788318115, r'''
#include <cstddef>
''' + RECORDER + r'''
struct P { int a, b; };
constexpr P points[] = {{1, 2}, {3, 4}};
static_assert(points[1].b == 4, "");
constexpr int total(int n) { constexpr int t[] = {5, 6, 7}; int s = 0; for (int i = 0; i < n; ++i) s += t[i]; return s; }
static_assert(total(3) == 18, "");
int g;
int past(int n) {
    switch (n) {
    case 1: static constexpr int t[] = {1, 2}; return t[0];
    case 2: return t[1];
    }
    return 0;
}
int cpp_test_entry() {
    constexpr int t[] = {1, 2, 3}; static_assert(t[1] == 2, ""); int k[t[2]];
    printf("%d %d\n", t[2], int(sizeof(k) / sizeof(k[0])));
    static constexpr P q[] = {{5, 6}, {7, 8}}; constexpr P r[2] = {{9, 10}}; static_assert(q[1].b == 8, "");
    printf("%d %d %d %d\n", points[1].a, q[1].a, r[0].b, r[1].b);
    constexpr char s[] = "abc"; static constexpr char u[8] = "de"; static_assert(sizeof(s) == 4 && s[1] == 'b' && u[2] == 0, "");
    printf("%s %s %d\n", s, u, total(2));
    constexpr int a = 2, w[2] = {a, a * 2}, b = w[1]; constexpr int *x[] = {&g, nullptr};
    printf("%d %d %d %d\n", b, w[0], x[0] == &g, x[1] == nullptr);
    printf("%d %d %d\n", past(1), past(2), past(3));
  return recorded();
}
'''),
)
INVALID = (
    'int h(); inline int f() { static constexpr int t[] = {1, h()}; return t[1]; }',
    'int *h(); inline int f() { static constexpr int *t[] = {nullptr, h()}; return t[1] != nullptr; }',
    'inline int f() { static constexpr int t[] = {1, 2}; t[1] = 3; return t[1]; }',
    'inline int f() { static constexpr int t[2]; return t[1]; }',
    'int f() { constexpr int t[] = {1, 2, 3}; t[1] = 2; return t[2]; }',
    'int h(); constexpr int t[] = {1, h()};',
    'int f() { constexpr char t[] = {300}; return t[0]; }',
    'int f() { constexpr int t[1] = {1, 2}; return t[0]; }',
    'int f() { int x = 1; constexpr int *t[] = {&x}; return *t[0]; }',
    'int f() { int x = 1; constexpr int t[] = {x}; return t[0]; }',
)
GAPS = (
    ('struct S { int n; S(int i) { static const int t[] = {1, 2, 3}; n = t[i]; } };', 'cpp.unsupported.static-initialization-analysis'),
    ('struct P { int a; constexpr P(int x) : a(x) {} }; int f() { static constexpr P t[] = {1, 2}; return t[1].a; }', 'cpp.unsupported.class-array-lifetime'),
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
