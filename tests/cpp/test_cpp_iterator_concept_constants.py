"""Iterator and range concepts as constants, integer comparisons, <version>, <semaphore> and file status.

C++20 [iterator.concepts], [range.range], [utility.intcmp], [version.syn], [thread.sema]. The concepts are variables: `requires` is not
implemented.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl nan\nnan:\n  ud2\n.globl nanf\nnanf:\n  ud2\n.globl chmod\nchmod:\n  ud2\n.globl fclose\nfclose:\n  ud2\n.globl fopen\nfopen:\n  ud2\n.globl fputs\nfputs:\n  ud2\n.globl lstat\nlstat:\n  ud2\n.globl mkdtemp\nmkdtemp:\n  ud2\n.globl rmdir\nrmdir:\n  ud2\n.globl stat\nstat:\n  ud2\n.globl time\ntime:\n  ud2\n.globl unlink\nunlink:\n  ud2\n'
PROGRAMS = (
    ('first-look', 486425196, r'''
#include <iterator>
#include <list>
#include <ranges>
#include <semaphore>
#include <utility>
#include <vector>
''' + RECORDER + r'''
template <class R> const char *kind() {
  if (std::ranges::random_access_range<R>) return "random";
  return std::ranges::forward_range<R> ? "forward" : "none";
}
int cpp_test_entry() {
  printf("%s %s %s\n", kind<std::vector<int>>(), kind<std::list<int>>(), kind<int>());
  printf("%d %d %d\n", int(std::cmp_less(-1, 1u)), int(std::in_range<signed char>(200)), int(std::input_iterator<int *>));
  std::binary_semaphore ready(1);
  ready.acquire();
  printf("%d\n", int(ready.try_acquire()));
  return recorded();
}
'''),
    ('ranges-and-integers', 127, r'''
#include <ranges>
#include <list>
#include <vector>
#include <map>
#include <deque>
#include <utility>
#include <cmath>
#include <version>
#include <array>
#include <iterator>
#include <sstream>
struct Sent {}; struct Gen { int i = 0; using value_type = int; using difference_type = std::ptrdiff_t;
  using iterator_category = std::input_iterator_tag; using pointer = int *; using reference = int;
  int operator*() const { return i; } Gen &operator++() { ++i; return *this; } void operator++(int) { ++i; }
  bool operator==(Sent) const { return i == 3; } bool operator==(const Gen &o) const { return i == o.i; } };
struct Range { Gen begin() const { return {}; } Sent end() const { return {}; } }; struct Not { int begin; };
template <class R> constexpr int kind = std::ranges::range<R> + std::ranges::input_range<R> + std::ranges::forward_range<R> + std::ranges::bidirectional_range<R> + std::ranges::random_access_range<R> + std::ranges::contiguous_range<R> + 10 * std::ranges::common_range<R> + 100 * std::ranges::sized_range<R>;
int cpp_test_entry() {
  static_assert(kind<int[3]> == 116 && kind<int> == 0 && kind<Not> == 0 && kind<Range> == 2 && kind<const std::list<int>> == 114 && kind<std::map<int, int> &> == 114 && kind<std::deque<int>> == 115);
  static_assert(std::random_access_iterator<int *> && std::contiguous_iterator<const char *> && !std::input_iterator<int> && std::input_iterator<std::istream_iterator<int>> && std::bidirectional_iterator<std::list<int>::iterator> && !std::random_access_iterator<std::list<int>::iterator>);
  static_assert(std::sentinel_for<Sent, Gen> && !std::forward_iterator<Gen> && std::sized_sentinel_for<int *, const int *> && std::random_access_iterator<std::vector<bool>::iterator> && std::random_access_iterator<std::reverse_iterator<int *>>);
  static_assert(std::cmp_less(-1, 1u) && !std::cmp_less(1u, -1) && std::cmp_equal(5, 5ull) && !std::cmp_equal(-1, 0xffffffffu) && std::cmp_greater(3u, -3) && std::cmp_less_equal(-1l, 0ul) && std::cmp_greater_equal(1ul, -1) && std::cmp_not_equal(-1, ~0u));
  static_assert(std::in_range<unsigned char>(255) && !std::in_range<unsigned char>(256) && !std::in_range<unsigned>(-1) && std::in_range<signed char>(-128) && !std::in_range<signed char>(-129) && !std::in_range<int>(1ll << 40) && std::in_range<unsigned long long>(5) && !std::in_range<long long>(~0ull));
#if __cpp_lib_semaphore < 201907L || __cpp_lib_to_array < 1
#error version
#endif
  double i = INFINITY, m = NAN, h = HUGE_VAL; float f = HUGE_VALF; long double l = HUGE_VALL;
  return (i > 1e308) + (m != m) * 2 + (h == i) * 4 + (f == i) * 8 + (l == i) * 16 + std::isnan(nan("")) * 32 + std::isnan(std::nanf("1")) * 64;
}
'''),
    ('stat-and-semaphore', 3555012, r'''
#include <semaphore>
#include <thread>
#include <atomic>
#include <chrono>
#include <vector>
#include <sys/stat.h>
#include <cstdlib>
#include <cstdio>
#include <unistd.h>
static int kind(const char *p) { struct stat st{}; if (stat(p, &st)) return 0;
  return S_ISDIR(st.st_mode) ? 2 : S_ISREG(st.st_mode) ? 1 : 3; }
int cpp_test_entry() {
  char d[] = "/tmp/pccXXXXXX"; if (!mkdtemp(d)) return 1; char p[64]; snprintf(p, sizeof p, "%s/f", d);
    FILE *f = fopen(p, "w"); fputs("hello", f); fclose(f);
  struct stat st;
    int a = kind(d), b = kind(p), c = kind("/nonexistent"), n = stat(p, &st) == 0 ? (int)st.st_size : -1;
    chmod(p, 0600); lstat(p, &st); int mode = st.st_mode & 0777; bool now = time(nullptr) - st.st_mtime < 100;
    unlink(p); rmdir(d);
  std::counting_semaphore<8> s(2); std::binary_semaphore one(0); std::atomic<int> in{0}, most{0}, sum{0};
    std::vector<std::thread> t;
  for (int k = 0; k < 6; ++k) t.emplace_back([&, k] { for (int r = 0; r < 200; ++r) { s.acquire(); int now = ++in; int m = most; while (m < now && !most.compare_exchange_weak(m, now)) {} sum += k; --in; s.release(); } });
  for (auto &x : t) x.join();
    bool taken = one.try_acquire(), timed = one.try_acquire_for(std::chrono::milliseconds(5));
    std::thread w([&] { one.release(); }); one.acquire(); w.join();
  std::counting_semaphore<> many(0); std::atomic<int> done{0}; std::vector<std::thread> v;
    for (int k = 0; k < 4; ++k) v.emplace_back([&] { many.acquire(); ++done; }); many.release(4);
    for (auto &x : v) x.join();
  return a + b * 10 + c * 100 + n * 1000 + (most <= 2) * 10000 + (sum == 3000) * 20000 + (!taken && !timed) * 40000 + (mode == 0600) * 80000 + done * 100000 + now * 1000000 + (s.max() == 8) * 2000000;
}
'''),
    ('input-range', 47, r'''
#include <ranges>
#include <vector>
#include <iterator>
struct Bits { unsigned v; struct iterator { using iterator_category = std::input_iterator_tag;
  using value_type = int; using difference_type = std::ptrdiff_t; using reference = value_type &&;
  using pointer = value_type *;
    unsigned rest = 0; int at = 0; bool operator==(const iterator &o) const { return rest == o.rest; }
      bool operator!=(const iterator &o) const { return rest != o.rest; }
    iterator &operator++() { rest &= rest - 1; return *this; } iterator operator++(int) { iterator old = *this;
      ++*this; return old; } int operator*() const { return __builtin_ctz(rest); } };
  iterator begin() const { return iterator{v}; } iterator end() const { return iterator{0}; } };
static_assert(std::ranges::input_range<Bits>); static_assert(std::ranges::input_range<std::vector<int>>);
  static_assert(!std::ranges::input_range<int>);
static_assert(std::ranges::range<Bits> && std::ranges::forward_range<std::vector<int>> && std::ranges::random_access_range<std::vector<int>>);
int cpp_test_entry() { int r = 0; for (int b : Bits{0x90}) r = r * 10 + b; return r; }
'''),
)
INVALID = (
    '#include <utility>\nbool b=std::cmp_less(1.0,2);',
    '#include <utility>\nbool b=std::in_range<bool>(1);',
    '#include <semaphore>\nstd::binary_semaphore s;',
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
