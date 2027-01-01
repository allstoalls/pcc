"""C++17 <numeric> and std::midpoint: sums, products, scans, iota, gcd and lcm.

N4659 [numeric.ops], N4861 [numeric.ops.midpoint].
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
    ('valarray-storage', 42, r'''
#include <valarray>
#include <utility>
int cpp_test_entry() {
    std::valarray<int> a;
    if (std::begin(a) != std::end(a)) return 1;
    a.resize(3);
    if (a.sum() != 0) return 2;
    a[1] = 10;
    std::valarray<int> b(a);
    a.resize(3, a[1]);
    const std::valarray<int> c(std::move(b));
    int n = 0;
    for (int v : c) n += v;
    std::valarray<bool> flags(false, 1);
    bool &flag = flags[0];
    flag = true;
    return a.sum() + n + (flags[0] ? 2 : 0);
}
'''),
    ('sums-scans-and-divisors', 1702907024, r'''
#include <numeric>
#include <climits>
#include <string>
''' + RECORDER + r'''
template <class It> static void show(const char *name, It f, It l) { printf("%s:", name); for (; f != l; ++f) printf(" %d", (int)*f); printf("\n"); }
static_assert(std::gcd(12, -18) == 6 && std::lcm(4, 6) == 12 && std::midpoint(1, 4) == 2);
int cpp_test_entry() {
  int a[] = {3, 1, 4, 1, 5, 9, 2, 6}, o[8];
  printf("%d %d %g\n", std::accumulate(a, a + 8, 0), std::accumulate(a, a + 8, 1, [](int x, int y) { return x * y; }), std::accumulate(a, a + 8, 0.5));
  printf("%d %d %d\n", std::reduce(a, a + 8), std::reduce(a, a + 8, 10), std::reduce(a, a + 8, 100, [](int x, int y) { return x > y ? x : y; }));
  printf("%d %d %d\n", std::inner_product(a, a + 8, a, 0), std::transform_reduce(a, a + 8, a, 5), std::transform_reduce(a, a + 8, 0, [](int x, int y) { return x + y; }, [](int x) { return x * 2; }));
  show("ps", o, std::partial_sum(a, a + 8, o)); show("ad", o, std::adjacent_difference(a, a + 8, o)); show("ex", o, std::exclusive_scan(a, a + 8, o, 7)); show("in", o, std::inclusive_scan(a, a + 8, o));
  show("ex*", o, std::exclusive_scan(a, a + 8, o, 1, [](int x, int y) { return x * y; })); show("in*", o, std::inclusive_scan(a, a + 8, o, [](int x, int y) { return x * y; }, 2));
  show("te", o, std::transform_exclusive_scan(a, a + 8, o, 1, [](int x, int y) { return x + y; }, [](int x) { return x * x; })); show("ti", o, std::transform_inclusive_scan(a, a + 8, o, [](int x, int y) { return x + y; }, [](int x) { return x * x; }));
  std::exclusive_scan(a, a + 8, a, 0); show("self", a, a + 8); std::iota(o, o + 8, -3); show("iota", o, o + 8);
  printf("%d %ld %u %d\n", std::gcd(12, -18), std::gcd(100L, 75), std::gcd(48u, 36u), std::gcd(0, 5)); printf("%d %ld %d %d\n", std::lcm(4, 6), std::lcm(21L, -6), std::lcm(0, 6), std::gcd(INT_MIN + 1, INT_MIN + 1));
  printf("%d %d %u %d %g %g\n", std::midpoint(1, 4), std::midpoint(4, 1), std::midpoint(0u, UINT_MAX), std::midpoint(INT_MIN, INT_MAX), std::midpoint(1.0, 4.0), std::midpoint(1.7e308, 1.6e308)); printf("%d\n", (int)(std::midpoint(a, a + 7) - a));
  signed char c = std::midpoint((signed char)-128, (signed char)127); printf("%d %d\n", c, std::gcd((short)-32768, 6));
  return recorded();
}
'''),
)
INVALID = (
    '#include <numeric>\nint f() { return std::gcd(1.5, 2); }',
    '#include <numeric>\nbool f(bool a) { return std::lcm(a, 2); }',
    '#include <numeric>\nbool f(bool a, bool b) { return std::midpoint(a, b); }',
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
