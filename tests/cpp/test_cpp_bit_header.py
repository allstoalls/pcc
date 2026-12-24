"""C++20 <bit>: counts, powers of two, rotations, std::endian and std::bit_cast.

N4861 [bit]. Each program also asserts at compile time what [bit.syn] declares
constexpr, except for bit_cast, which has no value in a constant expression (GAPS).
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + '.globl memcpy\nmemcpy:\n  ud2\n'
PROGRAMS = (
    ('counts-and-powers', 1454458337, r'''
#include <bit>
#include <cstdint>
#include <type_traits>
''' + RECORDER + r'''
static_assert(std::countl_zero(std::uint8_t(1)) == 7 && std::countl_zero(std::uint16_t(0)) == 16);
static_assert(std::countr_zero(8u) == 3 && std::countr_zero(0ull) == 64 && std::popcount(0xf0ul) == 4);
static_assert(std::has_single_bit(64u) && !std::has_single_bit(0u) && !std::has_single_bit(65u));
static_assert(std::bit_width(0u) == 0 && std::bit_width(255u) == 8 && std::bit_ceil(17u) == 32 && std::bit_floor(17u) == 16);
static_assert(std::is_same_v<decltype(std::bit_width(1ul)), int> && std::is_same_v<decltype(std::bit_ceil(std::uint8_t(1))), std::uint8_t>);
template <class T> static void row(T v) {
  printf("%d %d %d %d %d %d\n", std::countl_zero(v), std::countr_zero(v), std::countl_one(v), std::countr_one(v), std::popcount(v), std::bit_width(v));
  printf("%d %llu", std::has_single_bit(v), (unsigned long long)std::bit_floor(v));
  if (v <= T(~T(0)) / 2) printf(" %llu", (unsigned long long)std::bit_ceil(v));
  printf("\n");
}
template <class T> static void rows() {
  const T all = ~T(0); row(T(0)); row(T(1)); row(T(2)); row(T(3)); row(T(100)); row(all); row(T(all / 2)); row(T(all / 2 + 1)); row(T(all - 1)); row(T(all / 3));
}
int cpp_test_entry() {
  rows<unsigned char>(); rows<unsigned short>(); rows<unsigned int>(); rows<unsigned long>(); rows<unsigned long long>(); rows<std::uint32_t>();
  return recorded();
}
'''),
    ('rotations-order-and-casts', 1346816640, r'''
#include <bit>
#include <cstdint>
''' + RECORDER + r'''
static_assert(std::rotl(std::uint8_t(0x81), 1) == 3 && std::rotr(std::uint8_t(0x81), 1) == 0xc0);
static_assert(std::rotl(1u, -1) == 0x80000000u && std::rotr(1ull, 64) == 1 && std::rotl(std::uint16_t(1), 17) == 2);
static_assert(std::endian::native == std::endian::little && std::endian::little != std::endian::big);
struct Pair { std::uint16_t low, high; };
template <class T> static void turn(T v) {
  for (int n = -70; n <= 70; n += 7) printf("%llx %llx ", (unsigned long long)std::rotl(v, n), (unsigned long long)std::rotr(v, n));
  printf("\n");
}
int cpp_test_entry() {
  turn(std::uint8_t(0x96)); turn(std::uint16_t(0x1234)); turn(0xdeadbeefu); turn(0x0123456789abcdefull);
  printf("%x %llx\n", std::bit_cast<std::uint32_t>(1.5f), (unsigned long long)std::bit_cast<std::uint64_t>(-2.25));
  Pair p = std::bit_cast<Pair>(0x00020001u); printf("%d %d %x\n", p.low, p.high, std::bit_cast<std::uint32_t>(p));
  printf("%d %d\n", std::bit_cast<float>(0x40490fdbu) > 3.14f, std::bit_cast<int>(~0u));
  return recorded();
}
'''),
)
INVALID = (
    '#include <bit>\nint f(int v){return std::popcount(v);}',
    '#include <bit>\nint f(bool v){return std::bit_width(v);}',
    '#include <bit>\nint f(char v){return std::countl_zero(v);}',
    '#include <bit>\nshort f(int v){return std::bit_cast<short>(v);}',
)
GAPS = (
    ('#include <bit>\nstatic_assert(std::bit_cast<unsigned>(1.0f) != 0);', 'cpp.nonconstant-static-assert'),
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
def test_invalid_operands_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_constant_casts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code


def test_cpp17_has_no_bit_operations():
    assert 'popcount' not in units('#include <bit>', standard='c++17')[0][1]
