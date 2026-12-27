"""<bitset>, N4659 [template.bitset], [bitset.hash].

to_string, the stream operators and the errors of the positions are included.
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
    ('first-look', 1833517885, r'''
#include <bitset>
''' + RECORDER + r'''
int cpp_test_entry() {
  std::bitset<8> flags("00100110");
  flags.set(0).flip(1);
  printf("%s %zu %lu %d\n", flags.to_string().c_str(), flags.count(), flags.to_ulong(), int(flags.test(2)));
  std::bitset<8> low = flags & std::bitset<8>(0x0f);
  printf("%s %d %d\n", (low << 4).to_string().c_str(), int(low.any()), int((low ^ low).none()));
  return recorded();
}
'''),
    ('basic', 1118850847, r'''
#include <bitset>
#include <string>
#include <unordered_set>
int cpp_test_entry() {
  std::bitset<10> a(0x2f5), b("0110011"), c(std::string("xx1010"), 2);
  int r = a.count() + 100 * b.count() + 1000 * c.count(); r = r * 7 + a.to_ulong() % 1000;
    r = r * 7 + (a & b).to_ulong();
  r = r * 7 + (a | b).to_ullong(); r = r * 7 + (a ^ b).to_ullong(); r = r * 7 + (a << 3).to_ulong();
    r = r * 7 + (a >> 2).to_ulong();
  r = r * 7 + (~a).to_ulong(); a[1] = true; a[9] = a[8]; a.flip(3); a.set(4, false).reset(0);
    r = r * 7 + a.to_ulong(); a[2].flip();
  r = r * 7 + ~a[2] + a.test(1) * 2 + a.any() * 4 + a.none() * 8 + a.all() * 16; a.set(); r += a.all() + a.size();
    a.reset(); r += a.none();
  std::string s = b.to_string(); for (char x : s) r = r * 3 + x; r += b.to_string('.', '#')[8] == '#';
  std::unordered_set<std::bitset<10>> seen; seen.insert(b); seen.insert(b); seen.insert(a);
    r += seen.size() + (a == b) * 10 + (a != b) * 20;
  return r;
}
'''),
    ('wide', -734306523, r'''
#include <bitset>
int cpp_test_entry() {
  std::bitset<200> a; a[0] = a[63] = a[64] = a[130] = a[199] = 1; int r = 0;
  for (int by : {0, 1, 63, 64, 65, 128, 135, 199, 200, 500}) {
    std::bitset<200> l = a << by, h = a >> by; for (int i = 0; i < 200; i++) { r = r * 3 + l[i]; r = r * 5 + h[i]; }
      r += l.count() * 7 + h.count(); }
  a.flip(); r = r * 3 + a.count(); std::bitset<128> f(~0ull); r = r * 3 + f.count() + f.all() + (~f).count();
    std::bitset<0> z; r += z.all() + z.none() * 2 + z.count();
  std::bitset<64> full; full.set(); r = r * 3 + full.all() + (full.to_ullong() == ~0ull); full >>= 64;
    r += full.none(); return r;
}
'''),
    ('errors', 127106, r'''
#include <bitset>
#include <stdexcept>
int cpp_test_entry() {
  int r = 0; std::bitset<70> a;
  try { a.set(70); } catch (const std::out_of_range &) { r += 1; }
  try { a.test(71); } catch (const std::out_of_range &) { r += 2; }
  try { std::bitset<4> b("01a0"); } catch (const std::invalid_argument &) { r += 4; }
  try { std::bitset<4> b(std::string("01"), 3); } catch (const std::out_of_range &) { r += 8; }
  a[69] = true; try { a.to_ullong(); } catch (const std::overflow_error &) { r += 16; }
  try { a.flip(100); } catch (const std::out_of_range &) { r += 32; } try { a.reset(100); }
    catch (const std::out_of_range &) { r += 64; }
  std::bitset<4> chosen("abba", 4, 'a', 'b'), first("1010xx", 4);
    return r * 1000 + chosen.to_ulong() * 16 + first.to_ulong();
}
'''),
    ('constant', 80, r'''
#include <bitset>
constexpr std::bitset<12> mask(0xfff0);
static_assert(mask[4] && !mask[3] && mask.size() == 12);
constexpr std::bitset<80> none;
static_assert(!none[79]);
int cpp_test_entry() { return mask.count() * 10 + none.count(); }
'''),
    ('streams', -1363133654, r'''
#include <bitset>
#include <sstream>
int cpp_test_entry() {
  std::istringstream in(" 1011 00012 x"); std::bitset<4> a; std::bitset<9> b; std::bitset<3> c; in >> a >> b;
    int r = a.to_ulong() * 100 + b.to_ulong();
  char rest = 0; in >> rest; r = r * 100 + rest; in >> c; r = r * 10 + in.fail(); std::ostringstream out;
    out << a << '/' << b; for (char x : out.str()) r = r * 3 + x; return r;
}
'''),
)
INVALID = (
    '#include <bitset>\nstd::bitset<4> a;std::bitset<5> b;bool f(){return a==b;}',
    '#include <bitset>\nvoid f(const std::bitset<4>&b){b.set(1);}',
    '#include <bitset>\nint f(std::bitset<4> b){return b;}',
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
