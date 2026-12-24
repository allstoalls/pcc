"""<vector> and the algorithms for raw storage of <memory>, N4659 [vector], [vector.bool], [specialized.algorithms].

The programs count copies, moves and live objects, also when a constructor throws.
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
    ('elements-of-any-class', 2051166024, r'''
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
''' + RECORDER + r'''
int live, copies, moves, bomb;
struct T {
    int v;
    T(int n = 0) : v(n) { ++live; }
    T(const T &o) : v(o.v) { if (bomb && !--bomb) throw o.v; ++live, ++copies; }
    T(T &&o) noexcept : v(o.v) { o.v = -1; ++live, ++moves; }
    T &operator=(const T &o) { v = o.v; ++copies; return *this; }
    T &operator=(T &&o) noexcept { v = o.v; if (this != &o) o.v = -1; ++moves; return *this; }
    ~T() { --live; }
    bool operator==(const T &o) const { return v == o.v; }
    bool operator<(const T &o) const { return v < o.v; }
};
struct Copies { std::string s; Copies(const char *p) : s(p) {} Copies(const Copies &o) : s(o.s) { if (bomb && !--bomb) throw 7; } };
struct Node { int id; std::vector<Node> children; };
template<class V> void show(const char *what, const V &v) { printf("%s", what); for (const auto &x : v) printf(" %d", x.v); printf(" [%d]\n", (int)v.size()); }
int sum(const Node &n) { int s = n.id; for (const Node &c : n.children) s += sum(c); return s; }
std::vector<std::string> words(const char *text) {
    std::vector<std::string> out; std::string word;
    for (; *text; ++text) if (*text == ' ') { out.push_back(word); word.clear(); } else word += *text;
    out.push_back(std::move(word)); return out;
}
int cpp_test_entry() {
    {
        std::vector<T> v{1, 2, 3}, w(v), x(2, T(9)), y(3), z(v.begin() + 1, v.end());
        show("v", v); show("w", w); show("x", x); show("y", y); show("z", z);
        v.push_back(4); v.emplace_back(5); v.push_back(v[0]); show("push", v);
        printf("%d\n", v.emplace_back(6).v);
        v.insert(v.begin(), T(0)); show("insert", v); v.insert(v.begin() + 2, 3, v[1]); show("fill", v);
        v.insert(v.end(), z.begin(), z.end()); show("range", v); v.insert(v.begin() + 1, {T(70), T(80)}); show("list", v);
        printf("%d ", v.emplace(v.begin() + 3, v[0])->v); show("emplace", v);
        printf("%d ", v.erase(v.begin())->v); printf("%d ", v.erase(v.begin() + 1, v.begin() + 5)->v); show("erase", v);
        v.pop_back(); v.resize(3); show("shrink", v); v.resize(5); show("grow", v); v.resize(6, v[0]); show("grow", v);
        w = v; show("assigned", w); w = {T(5), T(6)}; show("listed", w); w.assign(4, w[1]); show("filled", w); w.assign(z.begin(), z.end()); show("ranged", w);
        x = std::move(v); show("moved", x); printf("%d %d\n", (int)v.size(), v.empty()); v.swap(x); swap(v, x);
        std::vector<T> u(std::move(x)); show("taken", u); u.shrink_to_fit(); printf("%d\n", (int)(u.capacity() - u.size()));
        printf("%d %d %d %d %d %d\n", w == z, w != z, w < z, w <= u, w > u, w >= z);
        printf("%d %d %d %d\n", u.front().v, u.back().v, u.at(1).v, u.data()[2].v);
        for (auto i = u.rbegin(); i != u.rend(); ++i) printf("%d ", i->v); printf("%d\n", u.crbegin()->v);
        u.clear(); printf("%d %d\n", (int)u.size(), u.capacity() > 0);
    }
    printf("live %d\n", live);
    { std::vector<T> v; v.reserve(4); for (int i = 0; i < 4; ++i) v.emplace_back(i); copies = moves = 0; v.emplace_back(4); printf("copies %d moves %d\n", copies, moves); }
    { std::vector<T> v{1, 2, 3, 4}; bomb = 3; try { std::vector<T> w(v); printf("no\n"); } catch (int n) { printf("caught %d live %d\n", n, live); } bomb = 0; }
    { std::vector<Copies> v; v.reserve(2); v.emplace_back("a"); v.emplace_back("b"); bomb = 2;
      try { v.emplace_back("c"); printf("no\n"); } catch (int n) { printf("caught %d %s%s %d\n", n, v[0].s.c_str(), v[1].s.c_str(), (int)v.size()); } bomb = 0; }
    { std::vector<int> v(3); try { v.at(3); } catch (const std::out_of_range &) { printf("range\n"); } try { v.reserve(~0ul); } catch (const std::length_error &) { printf("length\n"); } }
    Node tree{1, {{2, {}}, {3, {{4, {}}, {5, {}}}}}}; printf("%d\n", sum(tree));
    std::vector<std::string> list = words("the quick brown fox"); for (const std::string &s : list) printf("%s,", s.c_str()); printf("%d\n", (int)list.size());
    std::vector<std::unique_ptr<int>> owners; for (int i = 0; i < 5; ++i) owners.push_back(std::make_unique<int>(i * i));
    owners.erase(owners.begin() + 1); int total = 0; for (auto &p : owners) total += *p; printf("%d\n", total);
    std::vector<std::vector<int>> grid(3, std::vector<int>(2, 7)); grid[1][0] = 1; grid.push_back({1, 2, 3}); printf("%d %d %d\n", (int)grid.size(), grid[1][0] + grid[2][1], (int)grid[3].size());
    std::vector<std::pair<int, std::string>> pairs; pairs.emplace_back(1, "one"); pairs.push_back({2, "two"}); printf("%d %s\n", pairs[1].first, pairs[0].second.c_str());
    std::vector<long> numbers(4, 2); numbers.insert(numbers.begin() + 1, 100, 3); long n = 0; for (long k : numbers) n += k; printf("%ld %d\n", n, (int)numbers.size());
    std::vector<long>().swap(numbers); printf("%d %d\n", (int)numbers.capacity(), (int)sizeof(numbers));
  return recorded();
}
'''),
    ('bits-and-input-iterators', 375127995, r'''
#include <functional>
#include <stdexcept>
#include <vector>
''' + RECORDER + r'''
void show(const char *what, const std::vector<bool> &v) { printf("%s ", what); for (bool b : v) printf("%d", b); printf(" %d\n", (int)v.size()); }
struct Input { const int *p; using iterator_category = std::input_iterator_tag; using value_type = int; using difference_type = long; using pointer = const int *; using reference = const int &;
  const int &operator*() const { return *p; } Input &operator++() { ++p; return *this; } Input operator++(int) { Input o = *this; ++p; return o; }
  bool operator==(const Input &o) const { return p == o.p; } bool operator!=(const Input &o) const { return p != o.p; } };
int cpp_test_entry() {
    std::vector<bool> v(5), w(3, true), x{true, false, true}, y; const bool raw[] = {true, true, false};
    show("v", v); show("w", w); show("x", x); show("y", y); show("z", std::vector<bool>(raw, raw + 3));
    v[1] = true; v[4] = v[1]; v.push_back(true); v.back().flip(); v.emplace_back(true); show("set", v);
    for (int i = 0; i < 130; ++i) y.push_back(i % 3 == 0); show("long", y); y.erase(y.begin() + 3, y.begin() + 70); show("cut", y);
    y.insert(y.begin() + 5, 70, true); show("fill", y); y.insert(y.begin(), {false, true}); show("list", y); y.resize(4); show("short", y); y.resize(70, true); show("grown", y);
    y.flip(); show("flip", y); y.pop_back(); printf("%d %d\n", y == y, (int)y.size());
    printf("%d %d %d %d\n", x == w, x != w, x < w, w < x); std::vector<bool> c = x; c.swap(w); show("c", c); std::vector<bool>::swap(c[0], c[1]); std::swap(c, x); show("x", x);
    int ones = 0; for (auto i = c.begin(); i != c.end(); ++i) if (*i) ++ones; for (auto &&b : c) b = !b; show("not", c); printf("%d %ld %d\n", ones, c.end() - c.begin(), (bool)*c.rbegin());
    try { c.at(3); } catch (const std::out_of_range &) { printf("range\n"); } auto r = c[0]; r = true; bool b = c.front(); printf("%d %d %d\n", b, c.empty(), std::hash<std::vector<bool>>()(c) == std::hash<std::vector<bool>>()(std::vector<bool>(c)));
    std::vector<bool> moved(std::move(c)); show("moved", moved); show("empty", c); c = {true, true}; show("again", c); c.assign(66, true); c.clear(); c.resize(3); show("zero", c);
    const int numbers[] = {4, 5, 6, 7}; std::vector<int> n(Input{numbers}, Input{numbers + 4}); n.insert(n.begin() + 1, Input{numbers + 1}, Input{numbers + 3});
    for (int k : n) printf("%d ", k); n.assign(Input{numbers}, Input{numbers + 2}); printf("%d\n", (int)n.size());
    n = {1, 2, 3, 4, 5, 6, 7}; n.insert(n.begin() + 2, 2, 9); n.insert(n.end() - 1, 5); n.reserve(100); n.insert(n.begin() + 1, 3, n[2]); n.insert(n.begin(), n.back()); for (int k : n) printf("%d ", k); printf("\n");
  return recorded();
}
'''),
)
INVALID = (
    '#include <vector>\nstd::vector<int> f() { return 3; }',
    '#include <vector>\nvoid f(const std::vector<int> &v) { v.push_back(1); }',
    '#include <vector>\nvoid f(std::vector<int> &v) { v.push_back("a"); }',
    '#include <vector>\nstruct M { M(M &&); }; void f(std::vector<M> &v, const M &m) { v.push_back(m); }',
    '#include <vector>\nstruct M { M(M &&); }; void f(const std::vector<M> &v) { std::vector<M> w(v); }',
    '#include <vector>\nstruct N {}; bool f(const std::vector<N> &a) { return a == a; }',
    '#include <vector>\nint *f(std::vector<bool> &v) { return &v[0]; }',
)
GAPS = (
    ('#include <vector>\ntemplate<class T> struct A { using value_type = T; T *allocate(unsigned long); void deallocate(T *, unsigned long); };std::vector<int, A<int>> v;', 'cpp.static-assertion-failed'),
    ('#include <vector>\nstd::vector v{1, 2};', 'cpp.unsupported.class-templates'),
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
