"""<list>, N4659 [list], and the erasure of C++20.

An iterator stays valid until its element is erased, also when splice moves the element to another list.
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
    ('first-look', 982539452, r'''
#include <list>
#include <string>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::list<std::string> words{"pear", "fig", "apple"}, more{"plum"};
  auto fig = ++words.begin();
  words.sort();
  words.splice(words.begin(), more);
  printf("%zu %zu %s\n", words.size(), more.size(), fig->c_str());
  for (const auto &word : words) printf("%s ", word.c_str());
  words.erase(fig);
  words.reverse();
  for (const auto &word : words) printf("%s ", word.c_str());
  printf("%s\n", words.back().c_str());
  return recorded();
}
'''),
    ('lists', 156732586, r'''
#include <list>
#include <string>
#include <memory>
#include <functional>
#include <numeric>
#include <vector>
''' + RECORDER + r'''
int live = 0; int bomb = -1;
struct Counted { int v; Counted(int n) : v(n) { if (bomb == 0) throw n; if (bomb > 0) --bomb; ++live; } Counted(const Counted &o) : Counted(o.v) {} ~Counted() { --live; } bool operator<(const Counted &o) const { return v / 10 < o.v / 10; } };
template <class L> void show(const char *n, const L &l) { printf("%s:", n); for (const auto &x : l) printf(" %d", (int)x); printf(" #%zu\n", l.size()); }
int entry() {
  std::list<int> a{5, 1, 4, 1, 3}, b(3, 7), c; c = a; c.push_front(0); c.emplace_back(9);
  a.sort(); show("sorted", a); a.unique(); show("unique", a); b.push_back(8); a.merge(b); show("merged", a); show("empty", b);
  a.reverse(); show("reversed", a); a.remove(7); show("removed", a); a.remove_if([](int x) { return x % 2; }); show("even", a);
  auto i = c.begin(); std::advance(i, 2); i = c.insert(i, {20, 21, 22}); printf("%d\n", *i); show("inserted", c);
  a.splice(a.begin(), c, i); show("one", a); show("rest", c); a.splice(std::next(a.begin()), c, c.begin(), std::next(c.begin(), 3)); show("some", a); show("rest", c);
  a.splice(a.end(), c); show("all", a); show("none", c); c.splice(c.begin(), a, a.begin()); c.splice(c.begin(), std::move(a)); show("moved", c);
  auto e = c.erase(std::next(c.begin()), std::prev(c.end(), 2)); printf("%d\n", *e); show("erased", c); c.resize(5); show("grown", c); c.resize(2); show("cut", c);
  c.assign({3, 2, 1}); c.sort(std::greater<int>()); std::list<int> d(std::move(c)), f(d); show("d", d); printf("%zu %d %d %d\n", c.size(), d == f, d < f, d != f);
  swap(d, c); c.swap(d); d.swap(d); show("d", d);  printf("%d %d %d\n", *d.rbegin(), d.front(), d.back());
  std::list<int> big; for (int k = 0; k < 1000; ++k) big.push_back((k * 7919) % 1000); big.sort(); int bad = 0, prev = -1; for (int x : big) { if (x != prev + 1) ++bad; prev = x; } printf("bad %d %d\n", bad, std::accumulate(big.begin(), big.end(), 0));
  { std::list<Counted> s; for (int k : {31, 12, 33, 11, 35, 13}) s.emplace_back(k); s.sort(); for (auto &x : s) printf("%d ", x.v); printf("live %d\n", live);
    bomb = 2; try { s.insert(s.begin(), 5, Counted(1)); } catch (int n) { printf("threw %d size %zu live %d\n", n, s.size(), live); } bomb = -1;
    bomb = 3; try { std::list<Counted> t(s); } catch (int) { printf("live %d\n", live); } bomb = -1; }
  printf("live %d\n", live);
  std::list<std::unique_ptr<int>> u; u.push_back(std::make_unique<int>(4)); u.emplace_front(new int(5)); std::list<std::string> w{"b", "a", "c"}; w.sort(); std::string all; for (auto &x : w) all += x;
  std::vector<std::list<int>> v(2); v[0].push_back(3); v.resize(10); printf("%d %d %s %d\n", *u.front(), *u.back(), all.c_str(), v[0].front());
  std::list<int>::const_iterator k = d.begin(); d.insert(k, 50); d.remove(d.front()); show("d", d); std::erase_if(d, [](int x) { return x == 2; }); show("d", d); return (int)std::erase(d, 1);
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
)
INVALID = (
    '#include <list>\nint f(std::list<int>&l){return l[0];}',
    '#include <list>\nauto f(std::list<int>&l){return l.begin()+1;}',
    '#include <list>\nvoid f(const std::list<int>&l){l.push_back(1);}',
    '#include <list>\n#include <memory>\nstd::list<std::unique_ptr<int>> f(std::list<std::unique_ptr<int>>&l){return std::list<std::unique_ptr<int>>(l);}',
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
