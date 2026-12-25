"""Random numbers: <random>, N4659 [rand].

The engines and seed_seq have the numbers of the standard ([rand.predef], [rand.util.seedseq]). A
distribution has no fixed numbers, so its rows check ranges and averages.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl getentropy\ngetentropy:\n  ud2\n.globl log\nlog:\n  ud2\n.globl logf\nlogf:\n  ud2\n.globl sqrtf\nsqrtf:\n  ud2\n'
PROGRAMS = (
    ('first-look', 1819536569, r'''
#include <random>
#include <vector>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::mt19937 engine(2024);
  std::vector<unsigned> first;
  for (int i = 0; i < 3; i++) first.push_back(engine());
  engine.seed(2024);
  printf("%u %u %u %d\n", first[0], first[1], first[2], engine() == first[0]);
  std::seed_seq words{3, 1, 4, 1, 5};
  std::mt19937_64 wide(words);
  printf("%llu\n", (unsigned long long)wide());
  std::uniform_int_distribution<int> die(1, 6);
  int throws = 0;
  while (die(engine) != 6) throws++;
  printf("%d\n", throws >= 0 && die.min() == 1 && die.max() == 6);
  return recorded();
}
'''),
    ('engines', 379127, r'''
#include <random>
int cpp_test_entry() { std::mt19937 g; for (int i = 0; i < 9999; i++) g(); bool a = g() == 4123659995u;
  std::mt19937_64 h; h.discard(9999); bool b = h() == 9981545732273789042ull; std::minstd_rand0 p; p.discard(9999);
  bool c = p() == 1043618065u; std::minstd_rand q; q.discard(9999); bool d = q() == 399268537u;
  std::mt19937 s(12345u), t(12345u); s.discard(700); bool e = s != t; t.discard(700);
  return a + b * 2 + c * 4 + d * 8 + e * 16 + (s == t) * 32 + (g.min() == 0 && g.max() == 0xffffffffu && q.min() == 1 && q.max() == 2147483646u) * 64 + int(s() % 1000) * 1000; }
'''),
    ('seed-sequence', 5506496, r'''
#include <random>
int cpp_test_entry() { std::seed_seq q{1, 2, 3, 4, 5}; unsigned v[8]; q.generate(v, v + 8); unsigned r = 0;
  for (unsigned x : v) r = r * 31 + x; std::mt19937 g(q); std::mt19937_64 h(q); std::minstd_rand p(q);
  unsigned back[5]; q.param(back); std::seed_seq none; unsigned w[3]; none.generate(w, w + 3);
  return int((r ^ g() ^ unsigned(h()) ^ unsigned(p()) ^ w[2]) & 0xffffff) + back[4] + q.size(); }
'''),
    ('device', 7, r'''
#include <random>
int cpp_test_entry() { std::random_device d; unsigned a = d(), b = d(), c = d();
  return (a != b || b != c) + 2 * (std::random_device::min() == 0) + 4 * (std::random_device::max() == 0xffffffffu);
  }
'''),
    ('distributions', 132, r'''
#include <random>
int cpp_test_entry() { std::mt19937 g(7); std::uniform_int_distribution<int> die(1, 6);
  int seen = 0, count[7] = {0}; for (int i = 0; i < 6000; i++) { int v = die(g); if (v < 1 || v > 6) return 1;
  seen |= 1 << v; ++count[v]; } for (int i = 1; i < 7; i++) if (count[i] < 800 || count[i] > 1200) return 2;
  std::uniform_real_distribution<> u(2, 5); double sum = 0; for (int i = 0; i < 20000; i++) { double v = u(g);
  if (v < 2 || v >= 5) return 3; sum += v; } if (sum / 20000 < 3.45 || sum / 20000 > 3.55) return 4;
  std::normal_distribution<float> n(10, 2); double m = 0, s = 0; for (int i = 0; i < 20000; i++) { double v = n(g);
  m += v; s += v * v; } m /= 20000; s = s / 20000 - m * m; if (m < 9.9 || m > 10.1 || s < 3.8 || s > 4.2) return 5;
  std::bernoulli_distribution b(0.25); int hits = 0; for (int i = 0; i < 20000; i++) hits += b(g);
  if (hits < 4700 || hits > 5300) return 6; std::exponential_distribution<> e(4); m = 0;
  for (int i = 0; i < 20000; i++) m += e(g); if (m / 20000 < 0.24 || m / 20000 > 0.26) return 7;
  std::uniform_int_distribution<long long> all(-9223372036854775807ll - 1, 9223372036854775807ll);
  long long low = all(g), high = all(g); std::uniform_int_distribution<int> one(4, 4);
  return seen + one(g) + (low != high) + (die.a() == 1 && die.max() == 6 && die.param() == std::uniform_int_distribution<int>::param_type(1, 6)); }
'''),
    ('linear-engine', 2225520, r'''
#include <random>
int cpp_test_entry() {
  std::linear_congruential_engine<unsigned long long, 6364136223846793005ull, 1442695040888963407ull, 0> a(9);
  std::linear_congruential_engine<unsigned long long, 6364136223846793005ull, 1442695040888963407ull, 9223372036854775837ull> b(9); std::linear_congruential_engine<unsigned, 1103515245u, 12345u, 2147483648u> c; std::linear_congruential_engine<unsigned short, 5, 1, 0> d(3); a.discard(20); b.discard(20); c.discard(20); d.discard(20); return int((a() ^ b() ^ c() ^ d()) & 0xffffff); }
'''),
)
INVALID = (
    '#include <random>\nstd::random_device a;std::random_device b(a);',
    '#include <random>\nint f(const std::mt19937&g){return g();}',
    '#include <random>\nstd::seed_seq a;std::seed_seq b(a);',
)
GAPS = (
    ('#include <random>\nstd::ranlux24 g;', 'cpp.not-a-type'),
    ('#include <random>\nstd::poisson_distribution<int> d(3);', 'cpp.not-a-type'),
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
