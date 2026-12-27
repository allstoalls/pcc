"""<array> and the traits of swap, N4659 [array], [meta.unary.prop], [utility.swap].

std::array has at(), reverse iterators, comparisons and no elements. A swap that lookup finds with the arguments counts.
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
    ('first-look', 731505405, r'''
#include <array>
#include <type_traits>
#include <utility>
''' + RECORDER + r'''
struct Fixed { Fixed(Fixed &&) = delete; };
int cpp_test_entry() {
  std::array<int, 3> a{3, 1, 2}, b{3, 1, 4};
  printf("%d %d %d\n", int(a < b), a.at(2), *b.rbegin());
  a.swap(b);
  auto [x, y, z] = a;
  printf("%d %d %d %d\n", x, y, z, int(std::array<int, 0>().empty()));
  printf("%d %d\n", int(std::is_swappable_v<Fixed>), int(std::is_nothrow_swappable_v<std::array<int, 3>>));
  return recorded();
}
'''),
    ('swap-traits', 21182512, r'''
#include <type_traits>
#include <utility>
#include <string>
#include <vector>
#include <memory>
struct Pinned { Pinned(Pinned &&) = delete; Pinned &operator=(Pinned &&) = delete; };
namespace n { struct Own { Own(Own &&) = delete; int v; Own(int k) : v(k) {} }; void swap(Own &a, Own &b) noexcept {
  int t = a.v; a.v = b.v; b.v = t; } }
struct Loud { Loud() {} Loud(Loud &&) {} Loud &operator=(Loud &&) { return *this; } };
struct A {}; struct B {}; void swap(A &, B &) {} void swap(B &, A &) {}
struct Mine { int v; }; namespace std { template <> void swap<Mine>(Mine &a, Mine &b) noexcept { int t = a.v;
  a.v = b.v + 1; b.v = t + 1; } }
int cpp_test_entry() {
  static_assert(std::is_swappable_v<int> && std::is_nothrow_swappable_v<int> && !std::is_swappable_v<const int> && !std::is_swappable_v<Pinned>);
  static_assert(std::is_swappable_v<n::Own> && std::is_nothrow_swappable_v<n::Own> && std::is_swappable_v<Loud> && !std::is_nothrow_swappable_v<Loud>);
  static_assert(std::is_swappable_with_v<A &, B &> && !std::is_swappable_with_v<A, B> && !std::is_swappable_v<void> && std::is_swappable<int[3]>::value);
  static_assert(!std::is_swappable_v<Pinned[2]> && std::is_swappable_v<n::Own[2]> && std::is_swappable_v<std::string> && std::is_nothrow_swappable_v<std::vector<int>>);
  static_assert(std::is_swappable_v<std::unique_ptr<int>> && std::is_swappable_v<std::pair<int, std::string>> && !std::is_nothrow_swappable_v<Loud[2]>);
  int a = 1, b = 2; std::swap(a, b); int x[2] = {3, 4}, y[2] = {5, 6}; std::swap(x, y);
    std::string s = "a", t = "bc"; std::swap(s, t);
  n::Own o(7), p(8); swap(o, p); Mine m{1}, k{10}; std::swap(m, k);
  return a + b * 10 + x[0] * 100 + (int)s.size() * 1000 + o.v * 10000 + m.v * 100000 + k.v * 10000000;
}
'''),
    ('arrays', 642878259, r'''
#include <array>
#include <stdexcept>
#include <string>
#include <tuple>
''' + RECORDER + r'''
struct Move { int v; Move(int n) : v(n) {} Move(Move &&o) : v(o.v) { o.v = -1; } };
constexpr int third(const std::array<int, 4> &a) { return a.at(2) + a.back(); }
int entry() {
  std::array<int, 4> a{4, 2, 9, 1}; const std::array<int, 4> b{4, 2, 10, 0};
  static_assert(third(std::array<int, 4>{1, 2, 3, 4}) == 7 && std::tuple_size<std::array<int, 4>>::value == 4 && std::is_same_v<std::tuple_element_t<1, const std::array<long, 2>>, const long>);
  printf("%d%d%d%d%d%d ", a < b, a > b, a <= b, a >= b, a == b, a != b);
  for (auto i = a.rbegin(); i != a.rend(); ++i) printf("%d ", *i);
  for (auto i = b.crbegin(); i != b.crend(); ++i) printf("%d ", *i);
  try { a.at(4) = 1; } catch (const std::out_of_range &) { printf("out "); }
  try { (void)b.at(100); } catch (const std::exception &) { printf("out "); }
  std::array<int, 4> c = b; a.swap(c); swap(a, c); std::swap(a, c);
  auto [p, q, r, s] = a; std::get<1>(a) = 77; int m = std::get<0>(std::array<Move, 2>{Move(5), Move(6)}).v;
  std::array<int, 0> none; std::array<std::string, 0> words{};
  for (int x : none) printf("never %d", x);
  try { none.at(0); } catch (const std::out_of_range &) { printf("none "); }
  printf("%d %d %d %d %d %d %zu %d %d %d\n", p, q, r, s, a[1], m, none.size(), none.empty(), none.begin() == none.end(), words.empty());
  std::array<std::array<int, 2>, 2> grid{{{1, 2}, {3, 4}}}; std::array<const char *, 2> text = {"x", "y"}; auto t = std::tuple_cat(std::make_tuple(1), std::make_tuple('c'));
  return grid[1][0] * 10 + (int)std::tuple_size_v<decltype(t)> + (text[1][0] == 'y') * 100 + (int)std::apply([](int x, int y) { return x * y; }, std::array<int, 2>{6, 7}) * 1000;
}
int cpp_test_entry() {
  printf(" %d\n", entry());
  return recorded();
}
'''),
    ('array-at', -54931, r'''
#include <array>
#include <stdexcept>
template <class T> int read(T &a, int i) { try { return a.at(i); } catch (const std::out_of_range &) { return -5; }
  }
constexpr std::array<int, 3> fixed{1, 2, 3}; static_assert(fixed.at(1) == 2);
int cpp_test_entry() { std::array<int, 3> a{4, 5, 6}; const std::array<int, 3> &c = a; a.at(1) = 9;
  return read(a, 1) + read(c, 2) * 10 + read(a, 3) * 1000 + read(c, 77) * 10000; }
'''),
)
INVALID = (
    '#include <array>\nstd::array<int,2> a;std::array<int,3> b;bool f(){return a==b;}',
    '#include <array>\nint f(const std::array<int,2>&a){return a.at(0)=1;}',
    '#include <array>\nint f(std::array<int,2> a){return std::get<2>(a);}',
    '#include <utility>\nstruct S{S(S&&)=delete;};void f(S&a,S&b){std::swap(a,b);}',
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
