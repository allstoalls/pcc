"""Default arguments that are braced lists, N4659 [dcl.fct.default], [dcl.init.list].

Each call that uses one makes its objects, so each call has an array of its own for a list.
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
    ('first-look', 48985163, r'''
#include <string>
#include <utility>
#include <vector>
''' + RECORDER + r'''
using Pool = std::pair<int, int>;
struct Allocator {
  virtual ~Allocator() {}
  virtual void empty(Pool pool = {0, 7}) { printf("all %d %d\n", pool.first, pool.second); }
};
struct Cached : Allocator {
  void empty(Pool pool = {1, 1}) override { printf("cached %d %d\n", pool.first, pool.second); }
};
int total(const std::vector<int> &values = {1, 2, 3}, int extra = {4}, const std::string &name = {}) {
  int sum = extra + int(name.size());
  for (int value : values) sum += value;
  return sum;
}
int cpp_test_entry() {
  Cached cached;
  Allocator &base = cached;
  base.empty();
  cached.empty();
  base.empty({5, 6});
  printf("%d %d %d\n", total(), total({9}), total({}, 1, "abc"));
  return recorded();
}
'''),
    ('braced-defaults', 1504431, r'''
#include <string>
#include <vector>
struct P { int x, y; }; struct S { int v; S(int a, int b) : v(a * b) {} S() : v(9) {} };
  int f(int n = {3}, P p = {1, 2}, const S &s = {4, 5}, double d = {}) {
  return n * 1000 + p.x * 100 + p.y * 10 + s.v + int(d); } struct V { virtual ~V() {}
  virtual int g(std::pair<int, int> m = {7, 8}) { return m.first * m.second; }
  int h(const std::string &s = {}, std::vector<int> v = {1, 2, 3}, S = {}) const { return s.size() + v.size(); }
  V(P p = {5, 6}) : k(p.y) {} int k; }; struct W : V { int g(std::pair<int, int> m = {1, 1}) override {
  return m.first + m.second; } }; int cpp_test_entry() { W w; V &v = w;
  return f() + f(1, {2, 3}) + v.g() * 100000 + w.h("ab") * 7 + w.k; }
'''),
    ('template-defaults', 1615, r'''
#include <vector>
struct P { int x, y; }; template<class T> int f(T t, std::vector<T> v = {1, 2}, P p = {3, 4}) { int s = t;
  for (T x : v) s += x; return s * p.y; } template<class T> struct C { T v; int g(T a = {5}, P p = {}) {
  return a + v + p.x; } }; int cpp_test_entry() { C<int> c{2}; return f(1) * 100 + f<long>(2, {}) + c.g(); }
'''),
    ('pointer-and-enum', 104, r'''
enum class E { A, B = 4 }; int f(const char *s = {"abc"}, E e = {E::B}, const int *p = {}, bool b = {true}) {
  return s[1] + int(e) + !p + b; } int cpp_test_entry() { return f(); }
'''),
    ('list-defaults', 1676367, r'''
#include <vector>
#include <initializer_list>
int count(std::initializer_list<int> l = {1, 2, 3}) { int s = 0; for (int v : l) s = s * 10 + v; return s; }
  int deep(std::vector<std::vector<int>> v = {{1, 2}, {3}}) { return v.size() * 10 + v[0].size(); } struct M {
  int k = count(); std::vector<int> v; M(std::vector<int> a = {5, 6}, int n = count({9, 9})) : k(k + 0 * n), v(a) {
  k = n + count(); } }; int g = count() + deep(); int cpp_test_entry() { M m; int a[3];
  for (int i = 0; i < 3; ++i) a[i] = count() + deep() * i; return m.k + m.v[1] * 1000 + a[2] * 10000 + g; }
'''),
)
INVALID = (
    'int f(int x={1,2});',
    'int f(char c={300});',
    'struct P{int x;};int f(P p={1,2});',
    'struct S{explicit S(int);};int f(S s={1});',
    'int f(int &x={1});',
    'int f(const int &x={1.5});',
    'int f(int x={1};',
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
