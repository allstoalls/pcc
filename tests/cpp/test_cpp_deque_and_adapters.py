"""std::deque, std::stack, std::queue and std::priority_queue, N4659 [deque], [container.adaptors].

The invalidation rules and the order of construction and destruction are those of the reference library.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('first-look', 1576340597, r'''
#include <deque>
#include <queue>
#include <stack>
#include <string>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::deque<std::string> line{"b", "c"};
  line.push_front("a");
  line.emplace_back(2, 'd');
  const std::string &kept = line.front();
  for (int i = 0; i < 40; i++) line.push_back(std::to_string(i));
  printf("%s %s %s %d\n", kept.c_str(), line[3].c_str(), line.back().c_str(), int(line.size()));
  line.erase(line.begin() + 1, line.end() - 1);
  for (const std::string &word : line) printf("%s ", word.c_str());
  std::priority_queue<int> largest;
  for (int n : {4, 9, 1, 7}) largest.push(n);
  std::queue<int> waiting;
  std::stack<int> done;
  while (!largest.empty()) waiting.push(largest.top()), largest.pop();
  while (!waiting.empty()) done.push(waiting.front()), waiting.pop();
  while (!done.empty()) printf("%d ", done.top()), done.pop();
  printf("\n");
  return recorded();
}
'''),
    ('deque-basic', 7361264, r'''
#include <deque>
int cpp_test_entry() { std::deque<int> d; for (int i = 0; i < 1000; i++) { if (i % 3) d.push_back(i);
  else d.push_front(-i); } int r = d.size(); d.pop_front(); d.pop_back(); long s = 0;
  for (int v : d) s = s * 7 % 1000003 + v;
  for (auto it = d.rbegin(); it != d.rend(); ++it) s = (s * 5 + *it) % 1000003;
  return r + s % 1000 * 10000 + (d.end() - d.begin() == 998) * 1000 + d[500] + d.at(3); }
'''),
    ('deque-edit', 5299531, r'''
#include <deque>
#include <string>
#include <stdexcept>
int cpp_test_entry() { std::deque<std::string> d{"a", "b", "c", "dd", "eee"}; d.insert(d.begin() + 1, "xx");
  d.insert(d.end() - 1, 3, "yyyy"); d.erase(d.begin() + 2); d.erase(d.end() - 3, d.end() - 1);
  d.emplace(d.begin(), 7, 'q'); std::string all; for (const auto &x : d) all += x + ",";
  std::deque<std::string> e(d), f; f = std::move(d); bool eq = e == f && !(e < f); f[0] = "z"; int thrown = 0; try {
  e.at(100); } catch (const std::out_of_range &) { thrown = 1; } e.resize(2); e.resize(4, "k"); f.assign(3, "mm");
  e.swap(f); int h = 0; for (char c : all) h = (h * 31 + c) % 100003;
  return h * 100 + eq + thrown * 2 + d.empty() * 4 + (e.size() == 3) * 8 + (f.back() == "k") * 16; }
'''),
    ('deque-iterators', 2640496, r'''
#include <deque>
#include <algorithm>
#include <numeric>
int cpp_test_entry() { std::deque<long> d(300); std::iota(d.begin(), d.end(), 0); std::reverse(d.begin(), d.end());
  std::sort(d.begin(), d.end(), [](long a, long b) { return a % 17 < b % 17 || (a % 17 == b % 17 && a < b); });
  std::deque<long>::const_iterator c = d.begin(); c += 200; auto e = c - 150; int r = *c + *e * 1000;
  r += (c > e) + (c - e) * 2; d.erase(std::remove_if(d.begin(), d.end(), [](long v) { return v % 2; }), d.end());
  auto l = std::lower_bound(d.begin(), d.end(), 7, [](long a, long b) { return a % 17 < b; });
  return r + *l * 100000 + d.size(); }
'''),
    ('deque-lifetimes', 1101977, r'''
#include <deque>
int live, copies; struct N { int v; N(int v) : v(v) { live++; } N(const N &o) : v(o.v) { live++; copies++;
  if (v == 13) throw 1; } N(N &&o) noexcept : v(o.v) { live++; } N &operator=(const N &) = default; ~N() { live--; }
  }; int cpp_test_entry() { int r = 0; { std::deque<N> d; for (int i = 0; i < 100; i++) d.emplace_front(i);
  std::deque<N> e; try { for (const N &x : d) e.push_back(x); } catch (int) { r = live + e.size() * 7; }
  for (int i = 0; i < 1000; i++) { d.push_back(N(200 + i)); d.pop_front(); } r += d.size() * 1000 + d.front().v;
  d.clear(); r += live; } return r + live + (copies == 87) * 1000000; }
'''),
    ('queues', 101333022, r'''
#include <queue>
#include <stack>
#include <string>
#include <vector>
#include <functional>
int cpp_test_entry() { std::queue<std::function<int()>> q;
  for (int i = 0; i < 40; i++) q.push([i] { return i * 2; }); int r = 0; while (q.size() > 3) { r += q.front()();
  q.pop(); } std::priority_queue<int> p; for (int v : {3, 9, 1, 7}) p.push(v); r = r * 10 + p.top(); p.pop();
  r = r * 10 + p.top();
  std::priority_queue<std::pair<int, std::string>, std::vector<std::pair<int, std::string>>, std::greater<>> m;
  m.emplace(3, "c"); m.emplace(1, "aaaa"); r += m.top().second.size(); std::stack<long> s; s.push(4); s.push(6);
  s.pop(); std::stack<int, std::vector<int>> v; v.emplace(8);
  return r * 10 + s.top() + v.top() + (q.back()() == 78) * 100000000; }
'''),
    ('queue-members', 909941, r'''
#include <queue>
#include <string>
struct Job { std::string name; int k; bool operator<(const Job &o) const { return k < o.k; } };
  struct Q : std::priority_queue<Job> { int raw() const { return c.size(); } };
int cpp_test_entry() { Q q; q.push({"a", 4}); q.push({"bcd", 9}); q.push(Job{"ef", 1}); std::queue<Job> f, g;
  f.push(q.top()); f.emplace(Job{"zz", 5}); g.swap(f); std::queue<int> x, y; x.push(1); y.push(2);
  int r = q.top().name.size() * 10 + q.raw() + g.size() * 100 + f.empty() * 1000 + (x < y) * 10000 + (x == y) * 100000; int v[] = {5, 2, 8, 1}; std::priority_queue<int, std::vector<int>, std::greater<int>> h(v, v + 4); while (!h.empty()) { r = r * 3 + h.top(); h.pop(); } return r; }
'''),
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
