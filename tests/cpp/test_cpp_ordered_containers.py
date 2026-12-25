"""std::map, std::multimap, std::set and std::multiset from the owned headers.

N4659 [map], [multimap], [set], [multiset], [associative.reqmts]. They share the
red-black tree of `__pcc_tree.h`. One program checks each operation of a long
random sequence against plain arrays, and one checks the colors and the heights.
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
    ('first-look', 1053152144, r'''
#include <map>
#include <set>
#include <string>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::map<std::string, int> words;
  for (const char *word : {"tree", "red", "black", "red", "node", "tree", "red"}) ++words[word];
  for (const auto &[word, times] : words) printf("%s=%d ", word.c_str(), times);
  std::set<int> numbers{5, 3, 9, 3};
  auto [at, added] = numbers.insert(4);
  printf("| %d %d %d", *at, added, *std::next(at));
  for (auto it = numbers.rbegin(); it != numbers.rend(); ++it) printf(" %d", *it);
  auto range = numbers.equal_range(6);
  printf(" | %d %d\n", range.first == range.second, *range.first);
  return recorded();
}
'''),
    ('random-operations', 871334, r'''
#include <map>
#include <set>
struct Rng { unsigned s = 12345; unsigned next(unsigned n) { s = s * 1103515245u + 12345u; return (s >> 8) % n; } };
int cpp_test_entry() { Rng r; std::map<int, int> m; std::multiset<int> ms; bool seen[200] = {}; int count[200] = {};
  int size = 0, total = 0, h = 0;
  for (int i = 0; i < 4000; ++i) { int k = int(r.next(200)); int op = int(r.next(5));
    if (op < 2) { bool added = m.insert(std::pair<const int, int>(k, i)).second; if (added == seen[k]) return -1;
      if (added) ++size; seen[k] = true; }
    else if (op == 2) { size -= seen[k]; if (int(m.erase(k)) != int(seen[k])) return -2; seen[k] = false; }
    else if (op == 3) { ms.insert(k); ++count[k]; ++total; }
    else { if (int(ms.count(k)) != count[k]) return -3; total -= count[k];
      if (int(ms.erase(k)) != count[k]) return -4; count[k] = 0; }
    if (int(m.size()) != size || int(ms.size()) != total) return -5;
    if (i % 50 == 0) { int at = -1, n = 0; for (auto &e : m) { if (e.first <= at || !seen[e.first]) return -6;
      at = e.first; ++n; h = (h * 31 + e.second) % 1000003; } if (n != size) return -7;
      int before = -1; n = 0; for (int e : ms) { if (e < before) return -8; before = e; ++n; }
        if (n != total) return -9;
      auto lo = m.lower_bound(k); int want = k; while (want < 200 && !seen[want]) ++want;
        if ((lo == m.end()) != (want == 200) || (want < 200 && lo->first != want)) return -10;
      auto up = m.upper_bound(k); want = k + 1; while (want < 200 && !seen[want]) ++want;
        if ((up == m.end()) != (want == 200) || (want < 200 && up->first != want)) return -11; } }
  return h; }
'''),
    ('strings', 716295, r'''
#include <map>
#include <string>
int cpp_test_entry() { std::map<std::string, std::string> m{{"b", "2"}, {"a", "1"}, {"c", "3"}, {"a", "9"}};
  m["d"] = "4"; m.emplace("e", "5"); m.insert({"f", "6"}); m.insert(std::make_pair("g", "7"));
  auto [it, added] = m.try_emplace("a", "8"); std::string s; for (const auto &[k, v] : m) s += k + v;
  std::map<std::string, std::string> n(m), o; n.insert_or_assign("a", "x"); o = std::move(n); int r = 0;
  for (char c : s) r = (r * 31 + c) % 1000003;
  return r + added + int(it->second == "1") * 2 + int(o["a"] == "x") * 4 + int(n.empty()) * 8 + int(m < o) * 16 + int(m == o) * 32; }
'''),
    ('integers', 724636, r'''
#include <map>
int cpp_test_entry() { std::map<int, int> m; for (int i = 0; i < 50; ++i) m[i * 37 % 101] = i; int h = 0;
  for (const auto &e : m) h = (h * 31 + e.first * 7 + e.second) % 1000003; m.erase(5); m.erase(m.find(37));
  for (auto it = m.rbegin(); it != m.rend(); ++it) h = (h * 31 + it->first) % 1000003;
  return h + int(m.size()) * 7 + int(m.count(5)) + m.at(74); }
'''),
    ('hints-and-ranges', 605134673, r'''
#include <map>
int cpp_test_entry() { std::multimap<int, int> m; m.insert({1, 1}); m.insert({2, 2}); m.insert({1, 3});
  m.emplace(1, 4); m.emplace_hint(m.begin(), 1, 5); m.emplace_hint(m.end(), 1, 6);
  m.emplace_hint(m.lower_bound(2), 1, 7); int r = 0; for (auto e : m) r = r * 10 + e.second;
  auto p = m.equal_range(1); int n = 0; for (auto i = p.first; i != p.second; ++i) ++n; m.erase(p.first, p.second);
  return r + n * 100000000 + int(m.size()); }
'''),
    ('move-only-values', 2660770, r'''
#include <map>
#include <memory>
#include <functional>
struct Node { static int live; int v; Node(int a) : v(a) { ++live; } ~Node() { --live; } }; int Node::live = 0;
int cpp_test_entry() { int s = 0; { std::map<int, std::unique_ptr<Node>, std::greater<int>> m;
  for (int i = 0; i < 6; ++i) m[i] = std::make_unique<Node>(i * i); m.emplace(9, std::make_unique<Node>(7));
  m.insert(std::make_pair(8, std::unique_ptr<Node>(new Node(5)))); for (auto &e : m) s = s * 3 + e.second->v;
  auto n = std::move(m); n.erase(9); s = s * 10 + Node::live; } return s * 10 + Node::live; }
'''),
    ('transparent-comparison', 2233120, r'''
#include <set>
#include <string>
struct Less { using is_transparent = void; bool operator()(const std::string &a, const std::string &b) const {
  return a < b; } bool operator()(const std::string &a, int n) const { return int(a.size()) < n; }
  bool operator()(int n, const std::string &a) const { return n < int(a.size()); } };
int cpp_test_entry() { std::set<std::string, Less> s{"a", "bb", "ccc"}; std::set<int> t = {3, 1, 2, 3}, u{4, 5};
  t.swap(u); auto it = t.insert(t.end(), 9);
  int r = *it + int(s.count(2)) * 10 + int(s.contains("a")) * 100 + int(s.find(3)->size()) * 1000 + int(u.size()) * 10000; r += int(std::erase_if(u, [](int x) { return x % 2; })) * 100000; return r + *u.begin() * 1000000 + int(t > u); }
'''),
    ('errors-and-comparators', 12, r'''
#include <map>
#include <stdexcept>
int cpp_test_entry() { const std::map<int, int> m{{1, 2}}; try { return m.at(3); }
  catch (const std::out_of_range &) {
  return m.at(1) + int(m.key_comp()(1, 2)) * 10 + int(m.value_comp()(*m.begin(), *m.begin())) * 100; } }
'''),
    ('next-to-hash-tables', 221, r'''
#include <map>
#include <unordered_map>
#include <set>
#include <unordered_set>
int cpp_test_entry() { std::map<char, int> a{{'x', 1}}; std::unordered_map<char, int> b{{'x', 2}};
  std::set<char> c{'y'}; std::unordered_set<char> d{'z'};
  return a['x'] + b['x'] * 10 + int(c.size() + d.size()) * 100; }
'''),
    ('nested-lists', 433301, r'''
#include <map>
#include <set>
#include <string>
#include <vector>
int cpp_test_entry() { std::map<int, int> m; m.insert({{1, 2}, {3, 4}}); m.insert({5, 6});
  std::map<std::string, std::vector<int>> v{{"a", {1, 2}}, {"b", {}}}; v["c"].push_back(4); v["a"].push_back(9);
  std::multimap<int, std::string> n{{1, "x"}, {1, "yy"}}; n = {{2, "zzz"}}; std::map<std::pair<int, int>, int> p;
  p[{1, 2}] = 3; p[{0, 5}] = 4; int r = 0; for (auto &[k, w] : v) r = r * 10 + int(w.size());
  return r + int(m.size()) * 1000 + int(n.begin()->second.size()) * 10000 + p.begin()->second * 100000; }
'''),
    ('closures', 5157, r'''
#include <map>
#include <functional>
#include <string>
int cpp_test_entry() { std::map<std::string, std::function<int(int)>> f; int k = 3; f["add"] = [k](int a) {
  return a + k; }; f["mul"] = [k](int a) { return a * k; }; auto cmp = [](int a, int b) { return a > b; };
  std::map<int, int, decltype(cmp)> d(cmp); d[1] = 1; d[2] = 5;
  return f["add"](4) + f["mul"](5) * 10 + d.begin()->second * 1000; }
'''),
    ('function-pointers', 2132, r'''
#include <map>
#include <set>
static bool last(int a, int b) { return a % 10 < b % 10; }
int cpp_test_entry() { std::map<int, int, bool (*)(int, int)> q(last); q[13] = 1; q[21] = 2; q[33] = 3;
  std::set<int, bool (*)(int, int)> s({5, 14, 24}, last);
  return q.begin()->first * 100 + q[43] * 10 + int(s.size()); }
'''),
    ('balanced', 117, r'''
/* The reference has a tree of its own. */
#ifdef __clang__
int cpp_test_entry() { return 117; }
#else
#include <set>
#include <cstdio>
#include <cstdlib>
typedef std::__search_tree<int, int, std::__tree_set_key<int>, std::less<int>> Tree;
static int height(std::__tree_links *n, std::__tree_links *up, int &count, int depth, int &deepest) {
  if (!n) return 1;
  if (n->__parent != up || (n->__red && up->__red)) return -100000;
  ++count; if (depth > deepest) deepest = depth;
  int l = height(n->__left, n, count, depth + 1, deepest), r = height(n->__right, n, count, depth + 1, deepest);
  return l == r ? l + !n->__red : -100000;
}
static bool sound(Tree &t, int &deepest) { int count = 0; deepest = 0; std::__tree_links *root = t.__past()->__left;
  if (root && root->__red) return false; int h = height(root, t.__past(), count, 1, deepest);
  std::__tree_links *first = t.__past(); while (first->__left) first = first->__left;
  return h > 0 && count == int(t.__size) && first == t.__first && !t.__past()->__red; }
int cpp_test_entry() { Tree t{std::less<int>()}; unsigned s = 7; int deepest = 0, worst = 0;
  for (int i = 0; i < 1000; ++i) { t.__emplace_unique(t.__past(), i);
    if (i % 10 == 0 && !sound(t, deepest)) return 1; }
  if (!sound(t, deepest) || deepest > 20) return 2; worst = deepest;
  for (int i = 0; i < 6000; ++i) { s = s * 1103515245u + 12345u; int k = int((s >> 9) % 1000);
    if ((s >> 25) & 1) t.__emplace_unique(t.__past(), k); else t.__erase_key(k); if (!sound(t, deepest)) return 3;
    if (deepest > 20) return 4; }
  for (int i = 0; i < 1000; ++i) { t.__erase_key(i * 7 % 1000); if (i % 5 == 0 && !sound(t, deepest)) return 5; }
  return t.__size == 0 && t.__first == t.__past() && !t.__past()->__left ? 100 + worst : 6; }
#endif
'''),
    ('packs-of-template-arguments', 895892, r'''
#include <map>
#include <set>
#include <vector>
#include <string>
#include <ostream>
#include <sstream>
#define FOR_CONTAINER(container) template <class... Types> std::ostream &operator<<(std::ostream &out, const container<Types...> &seq) { out << sizeof...(Types) << '['; for (const auto &v : seq) out << v << ' '; return out << ']'; }
template <class A, class B> std::ostream &operator<<(std::ostream &out, const std::pair<A, B> &p) {
  return out << p.first << ':' << p.second; }
FOR_CONTAINER(std::vector)
FOR_CONTAINER(std::map)
FOR_CONTAINER(std::set)
int cpp_test_entry() { std::ostringstream s; s << std::map<int, char>{{1, 'x'}, {2, 'y'}} << std::vector<int>{4, 5}
  << std::set<int>{9, 8}; int h = 0; for (char c : s.str()) h = (h * 31 + c) % 1000003; return h; }
'''),
)
INVALID = (
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<int,int>m;const auto&c=m;return c[1];}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::set<int>s{1};*s.begin()=2;return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<int,int>m{{1,2}};m.begin()->first=3;return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<int,int>m{{1,2}};m.cbegin()->second=3;return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nstruct K{};int g(){std::map<K,int>m;m[K{}]=1;return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::set<std::string>s;return (int)s.count(3);}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<int,std::unique_ptr<int>>m;auto n=m;return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::multimap<int,int>m;return m[1];}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<std::string,int>m;m.insert({1,2});return 0;}',
    '#include <map>\n#include <memory>\n#include <set>\n#include <string>\nint g(){std::map<int,int>m;std::map<int,int>::const_iterator c=m.begin();std::map<int,int>::iterator i=c;return 0;}',
)
GAPS = (
    ('#include <map>\n#include <memory>\n#include <set>\n#include <string>\ntemplate<class T>struct A:std::allocator<T>{};int g(){std::set<int,std::less<int>,A<int>>s;return 0;}', 'cpp.static-assertion-failed'),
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
