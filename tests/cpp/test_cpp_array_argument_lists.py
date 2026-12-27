"""Braced lists for array parameters, arrays as xvalues, and what <array> builds on them.

N4659 [temp.deduct.call]/1, [over.ics.list]/6, [over.ics.rank]/3.1, [dcl.init.ref]/5,
N4861 [array.creation].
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
    ('lists-for-array-parameters', 845451927, r'''
#include <cstddef>
#include <initializer_list>
#include <vector>
''' + RECORDER + r'''
// [temp.deduct.call]/1: an array parameter deduces its element type and its bound from a list.
template <class T, size_t N> int sum(const T (&a)[N]) {
    int r = 0;
    for (const T &x : a) r = r * 10 + int(x);
    return r + int(N) * 1000;
}
template <size_t N> int length(const char *const (&a)[N]) { return int(N) + a[0][0]; }
template <class T, size_t N> int own(T (&&a)[N]) { a[0] = T(a[0] + 1); return int(a[0] * 2) + int(N); }
struct Pair { int a, b; };
template <size_t N> int pairs(const Pair (&a)[N]) { return a[N - 1].b * int(N); }
template <class T> int three(const T (&a)[3]) { return int(a[2]); }
struct Counted {
    static int alive;
    int v;
    Counted(int a) : v(a) { ++alive; }
    Counted(const Counted &o) : v(o.v) { ++alive; }
    ~Counted() { --alive; }
};
int Counted::alive = 0;
int counted(const Counted (&a)[3]) { return a[0].v * 100 + a[1].v * 10 + a[2].v + Counted::alive * 1000; }
struct Wide { int v; Wide(int a = 7) : v(a) {} };
int filled(const Wide (&a)[4]) { return a[0].v * 1000 + a[1].v * 100 + a[2].v * 10 + a[3].v; }
int zeros(const int (&a)[4]) { return a[0] * 1000 + a[1] * 100 + a[2] * 10 + a[3]; }
// [over.ics.rank]/3.1: a std::initializer_list comes first, then the shorter array.
template <class T, size_t N> int f(const T (&)[N]) { return int(N); }
template <class T> int f(std::initializer_list<T> l) { return int(l.size()) * 10; }
template <class T, size_t N> int g(const T (&)[N]) { return int(N); }
int g(std::vector<int> v) { return int(v.size()) * 100; }
int h(const int (&)[2]) { return 2; }
int h(const int (&)[3]) { return 3; }
int k(int *) { return 1; }
int k(const int (&)[1]) { return 2; }
constexpr int second(const Pair (&a)[2]) { return a[1].a * 10 + a[0].b; }
static_assert(second({{1, 2}, {3, 4}}) == 32, "");
int cpp_test_entry() {
    printf("%d %d %d %d\n", sum({1, 2, 3}), length({"abc", "d"}), own({1.5, 2.5}), sum<long>({4, 5L}));
    printf("%d %d %d\n", pairs({{1, 2}, {3, 4}}), three({7, 8, 9}), sum({'a'}));
    printf("%d %d\n", counted({1, Counted(2), {3}}), Counted::alive);
    printf("%d %d %d\n", filled({1, {2}}), filled({}), zeros({4, 5}));
    printf("%d %d %d %d %d\n", f({1, 2}), g({1, 2, 3}), h({1, 2}), h({1, 2, 3}), k({5}));
  return recorded();
}
'''),
    ('categories-of-array-arguments', 311213158, r'''
#include <utility>
#include <cstddef>
template <class T> int k(T &&) { return std::is_lvalue_reference_v<T> * 2 + std::is_array_v<std::remove_reference_t<T>>; } template <class T, size_t N> int h(T (&)[N]) { return 1; } template <class T, size_t N> int h(T (&&)[N]) { return 2; } template <class T, size_t N> int h(const T (&&)[N]) { return 3; } int p(const int (&)[2]) { return 1; } int p(int (&&)[2]) { return 2; } int q(int *) { return 1; } int q(int (&&)[2]) { return 2; } int r(int *const &) { return 7; }
struct M { template <class T> int k(T &&) { return std::is_lvalue_reference_v<T> * 2 + std::is_array_v<std::remove_reference_t<T>>; } template <class T, size_t N> int h(T (&&)[N]) { return 5; } };
int cpp_test_entry() { int a[2] = {1, 2}; const int c[2] = {1, 2}; M m; int v = k(a); v = v * 10 + k(std::move(a)); v = v * 10 + h(a); v = v * 10 + h(std::move(a)); v = v * 10 + h(c); v = v * 10 + h(std::move(c)); v = v * 10 + p(a); v = v * 10 + p(std::move(a)); v = v * 10 + r(std::move(a)); return v + m.k(a) * 3 + m.k(std::move(a)) * 17 + m.h(std::move(a)); }
'''),
    ('to-array', 14353, r'''
#include <array>
#include <string_view>
enum class Kind { a, b, c }; constexpr auto a1 = Kind::a; constexpr auto b1 = Kind::b;
constexpr auto kinds = std::to_array<Kind>({a1, b1, Kind::c, a1}); static_assert(kinds.size() == 4 && kinds[1] == Kind::b, "");
constexpr std::array<int, 4> inverse() { std::array<int, 4> r = {}; for (auto &x : r) x = -1; for (int i = 0; i < 3; ++i) r[static_cast<size_t>(kinds[i])] = i; return r; } constexpr auto inv = inverse();
int cpp_test_entry() { static constexpr auto names = std::to_array<std::string_view>({"cpu", "cuda", "mkldnn"}); int raw[] = {4, 5, 6}; auto copy = std::to_array(raw); raw[0] = 9; auto text = std::to_array("abc"); std::array<int, 3> other{4, 5, 6}; return int(names[1].size()) * 1000 + int(names.size()) * 100 + copy[0] * 10 + int(text.size()) + inv[2] * 5 + inv[3] + (copy == other) * 10000 + (copy != other) * 7; }
'''),
    ('array-equality', 11, r'''
#include <array>
struct P { int a; bool operator==(const P &o) const { return a == o.a; } }; int cpp_test_entry() { std::array<P, 2> x{{{1}, {2}}}, y = x; bool same = x == y; y[1].a = 3; return same * 10 + (x != y); }
'''),
    ('arguments-of-derived-classes', 1853532196, r'''
''' + RECORDER + r'''
struct T { int t = 4; };
struct D : T { int x; };
struct E {};
struct F : E {};
struct G : T { ~G() { printf("~G %d\n", t); } };
int one(D d) { return d.t * 10 + d.x; }
int two(int a, E, F, int b) { return a - b; }
int three(const D &d) { return d.t + d.x; }
int four(D &&d) { d.x += 3; return d.x; }
int pick(F) { return 1; }
int pick(int *) { return 2; }
int five(const G &g) { return g.t; }
struct H { D d; int m(D v, int k) const { return v.t + v.x + k; } H(D v) : d(v) {} };
struct P : private T { int y; int get() const { return t + y; } };
struct V { virtual int v() { return 6; } int w = 1; };
int six(P p, V &&v) { return p.get() * 10 + v.v() + v.w; }
int cpp_test_entry() {
  printf("%d\n", six({}, {}));
  printf("%d %d %d %d\n", one({}), two(9, {}, {}, 2), three({}), four({}));
  printf("%d\n", five({}));
  H h({});
  printf("%d %d\n", h.d.t, h.m({}, 5));
  printf("%d\n", pick(F{}));
  return recorded();
}
'''),
)
INVALID = (
    'int f(int (&&)[2]); int g() { int a[2] = {1, 2}; return f(a); }',
    'template <class T, unsigned long N> int f(T (&&)[N]); int g() { int a[2] = {1, 2}; return f(a); }',
    'int f(int (&)[2]); int g() { return f({1, 2}); }',
    'int f(const int (&)[2]); int g() { return f({1, 2, 3}); }',
    'int f(const int (&)[2]); int g() { return f({1, 2.5}); }',
    'template <class T, unsigned long N> int f(const T (&)[N]); int g() { return f({1, 2.5}); }',
    'struct E { explicit E(int); }; int f(const E (&)[1]); int g() { return f({1}); }',
    'int f(int (&&)[2]); int g() { const int a[2] = {1, 2}; return f(static_cast<const int (&&)[2]>(a)); }',
    'int f(const short (&)[2]); int f(const long (&)[2]); int g() { return f({1, 2}); }',
    'int f(volatile int (&&)[2]); int g() { volatile int a[2] = {1, 2}; return f(a); }',
)
GAPS = (
    ('int f(const char (&)[4]); int g() { return f({"abc"}); }', 'cpp.unsupported.braced-lists'),
    ('int f(const int (&)[2][2]); int g() { return f({{1, 2}, {3, 4}}); }', 'cpp.unsupported.braced-lists'),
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
