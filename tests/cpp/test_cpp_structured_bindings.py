"""Structured bindings: the elements of arrays, of classes and of classes with std::tuple_size.

N4659 [dcl.struct.bind], [dcl.type.simple]/4, [expr.prim.lambda.capture]/8.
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
    ('one-hidden-object', 568586203, r'''
''' + RECORDER + r'''
// The hidden object is made once, before the names, and ends with the block.
int made = 0;
struct Log {
    int id;
    Log(int i) : id(i) { ++made; printf("+%d ", id); }
    Log(const Log &o) : id(o.id * 10) { ++made; printf("c%d ", id); }
    ~Log() { printf("-%d ", id); }
};
struct Two { Log first, second; };
Two two(int a, int b) { return {a, b}; }
int cpp_test_entry() {
    {
        auto [a, b] = two(1, 2);
        printf("| %d %d %d\n", a.id, b.id, made);
    }
    printf("\n");
    {
        Two t = two(3, 4);
        auto [a, b] = t;
        auto &[c, d] = t;
        const auto &[e, f] = two(5, 6);
        a.id = 7;
        d.id = 8;
        printf("| %d %d %d %d %d %d\n", a.id, b.id, c.id, t.second.id, e.id, f.id);
    }
    printf("\n");
    Log source[2] = {1, 2};
    {
        auto [x, y] = source;
        x.id = 9;
        printf("| %d %d %d\n", x.id, y.id, source[0].id);
    }
    int turn = 0;
    for (auto [i, j] = two(1, 3); i.id < j.id; ++i.id) printf("%d/%d ", i.id, ++turn);
    printf("%d\n", turn);
  return recorded();
}
'''),
    ('members', 16445, r'''
#include <type_traits>
struct P { int a; long b; const char *c; }; P make(int k) { return {k, k * 2L, "xyz"}; } struct Base { int u, v; }; struct D : Base {}; struct R { int &r; const int c; mutable int m; };
int cpp_test_entry() { auto [a, b, c] = make(3); int s = a + int(b) * 10 + c[1]; P p = make(4); auto &[x, y, z] = p; x = 50; y += 1; s += p.a * 100 + int(p.b); const auto &[k, l, m] = make(5); s += k * 7 + int(l) + m[2]; auto copy = p; auto [q, r, t] = copy; q = 1; s += copy.a; D d; d.u = 3; d.v = 4; auto [u, v] = d; s += u * 1000 + v * 2000; int n = 5; R ref{n, 6, 7}; const auto [rr, cc, mm] = ref; rr = 9; mm = 2; static_assert(std::is_same_v<decltype(rr), int &> && std::is_same_v<decltype(cc), const int> && std::is_same_v<decltype(mm), int> && std::is_same_v<decltype(k), const int> && std::is_same_v<decltype(x), int> && std::is_same_v<decltype((x)), int &>, ""); return s + n * 3 + cc + mm; }
'''),
    ('arrays', 40459, r'''
#include <type_traits>
int cpp_test_entry() { int g[3] = {1, 2, 3}; auto [a, b, c] = g; g[0] = 40; int s = a + b * 10 + c * 100; auto &[x, y, z] = g; y = 7; s += x * 1000 + g[1]; const auto [k, l, m] = g; static_assert(std::is_same_v<decltype(k), const int> && std::is_same_v<decltype(a), int>, ""); int h[2][2] = {{1, 2}, {3, 4}}; auto &[r0, r1] = h; r1[0] = 9; const char *names[2] = {"ab", "cd"}; auto &&[n0, n1] = names; return s + l * 3 + h[1][0] + r0[1] + n1[0]; }
'''),
    ('tuples', 8780, r'''
#include <tuple>
#include <utility>
#include <string>
std::pair<int, std::string> named(int k) { return {k, "abc"}; } std::tuple<int, double, char> triple() { return {1, 2.5, 'x'}; }
int cpp_test_entry() { auto [k, name] = named(5); int s = k * 10 + int(name.size()); name += "de"; s += int(name.size()) * 100; auto [i, d, c] = triple(); s += i + int(d * 2) + c; std::pair<int, int> p(1, 2); auto &[f, g] = p; f = 8; s += p.first * 1000 + g; const auto &[u, v] = p; static_assert(std::is_same_v<decltype(u), const int> && std::is_same_v<decltype(f), int> && std::is_same_v<decltype(name), std::string>, ""); int z = 4; std::tuple<int &, const int> t(z, 6); auto [zr, zc] = t; zr = 77; static_assert(std::is_same_v<decltype(zr), int &> && std::is_same_v<decltype(zc), const int>, ""); return s + z + zc + u * v; }
'''),
    ('loops', 9982, r'''
#include <unordered_map>
#include <string>
#include <utility>
#include <vector>
struct Item { int id; std::string text; };
int cpp_test_entry() { std::vector<Item> items; items.push_back({1, "a"}); items.push_back({2, "bcd"}); int s = 0; for (const auto &[id, text] : items) s = s * 10 + id + int(text.size()); for (auto &[id, text] : items) { id *= 2; text += "z"; } for (auto [id, text] : items) { s = s * 10 + id + int(text.size()); id = 0; } std::unordered_map<int, int> m; if (auto [it, inserted] = m.insert({3, 4}); inserted) s += it->second; if (auto [it, inserted] = m.insert({3, 5}); !inserted) s += it->second * 100; for (auto &[key, value] : m) { value += key; if (key == 3) continue; s = 0; } for (auto [i, j] = std::pair<int, int>(0, 10); i < j; ++i, --j) s += j - i; return s + m[3] * 1000; }
'''),
    ('own-tuple', 5509, r'''
#include <utility>
#include <cstddef>
namespace lib { struct T { int a = 3; int b = 4; template <std::size_t I> int &get() & { if constexpr (I == 0) return a; else return b; } template <std::size_t I> int get() && { return int(I) * 100 + a; } }; struct U { int v; }; template <std::size_t I> long get(const U &u) { return u.v * long(I + 1); } } template <> struct std::tuple_size<lib::T> : std::integral_constant<std::size_t, 2> {}; template <std::size_t I> struct std::tuple_element<I, lib::T> { using type = int; }; template <> struct std::tuple_size<lib::U> { static constexpr std::size_t value = 3; }; template <std::size_t I> struct std::tuple_element<I, lib::U> { using type = long; };
int cpp_test_entry() { lib::T t; auto &[a, b] = t; a = 5; auto [c, d] = t; auto [x, y, z] = lib::U{7}; return t.a * 10 + b + c * 1000 + d * 3 + int(x + y * 2 + z * 5); }
'''),
    ('captures', 2118, r'''
#include <string>
struct S { int n; std::string s; }; int cpp_test_entry() { auto [n, s] = S{3, "four"}; auto f = [n, &s] { s += "!"; return n + int(s.size()); }; auto g = [&] { n += 10; return n; }; int r = f() + g(); return r * 100 + n + int(s.size()); }
'''),
    ('templates', 481245, r'''
#include <utility>
template <class T> int sum(const T &v) { auto [a, b] = v; auto &[c, d] = v; return int(a + b) * 10 + int(c * d); } template <class M> int all(M &m) { int s = 0; for (auto &[k, v] : m) { v += 1; s = s * 10 + int(k + v); } return s; } struct Q { char x; long y; };
int cpp_test_entry() { std::pair<int, int> arr[2] = {{1, 2}, {3, 4}}; return sum(std::make_pair(2, 3)) + sum(Q{'a', 2}) + all(arr) * 10000 + arr[1].second; }
'''),
)
INVALID = (
    'struct P{int a;int b;};P f();int g(){auto[a]=f();return a;}',
    'struct P{int a;int b;};P f();int g(){auto&[a,b]=f();return a;}',
    'struct P{int a;int b;};P f();int g(){auto[a,a]=f();return a;}',
    'struct P{int a;int b;};P f();int g(){int a=1;auto[a,b]=f();return a;}',
    'struct P{int a;int b;};P f();int g(){P a=f();{auto[a,b]=a;return b;}}',
    'struct P{int a;int b;};P f();int g(){const auto[a,b]=f();a=2;return a;}',
    'struct P{int a;int b;};P f();int g(){auto[a,b]={1,2};return a;}',
    'struct P{int a;int b;};P f();int g(){auto[a,b];return a;}',
    'struct P{int a;int b;};P f();int g(){auto[a,b]=f(),c=f();return a;}',
    'int g(){auto[a]=5;return a;}',
    'int g(){int x[2]={1,2};auto[a,b,c]=x;return a;}',
    'class Q{int a;public:int b;};int g(Q q){auto[a,b]=q;return b;}',
    'struct B{int a;};struct D:B{int b;};int g(D d){auto[a,b]=d;return b;}',
    'struct U{union{int a;long b;};};int g(U u){auto[a]=u;return a;}',
    'struct E{};int g(){auto[a]=E{};return 0;}',
)
GAPS = (
    ('struct F{int a:3;int b;};int g(F u){auto[a,b]=u;return a;}', 'cpp.unsupported.structured-bindings'),
    ('struct P{int a;int b;};P f();auto[a,b]=f();int g(){return a;}', 'cpp.unsupported.placeholder-types'),
    ('int g(){int x[2][2]={};auto[a,b]=x;return a[0];}', 'cpp.unsupported.structured-bindings'),
    ('int g(){int x[2]={};auto[a,b]=static_cast<int(&&)[2]>(x);return a;}', 'cpp.unsupported.structured-bindings'),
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


def test_only_cpp20_captures_a_structured_binding():
    source = 'struct P{int a;int b;};P f();int g(){auto[a,b]=f();return[%s]{return a;}();}'
    for capture in ('=', '&', 'a', '&a'):
        CppParser(target_triple='arm64-apple-darwin').parse(units(source % capture)[0][1], 'unit.cpp')
        with pytest.raises(CppDiagnostic) as error:
            CppParser(target_triple='arm64-apple-darwin').parse(units(source % capture, standard='c++17')[0][1], 'unit.cpp')
        assert error.value.code == 'cpp.invalid-lambda-capture'
