"""The functions of the owned <arm_neon.h>, which are those of the Arm Neon Intrinsics Reference.

Each function is written with GCC vector types and operators. The program runs
the operations for each element type and mixes all bytes of the results.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

PROGRAM = r'''
#include <arm_neon.h>
unsigned long long trail = 7;
template <class V> void show(const V &v) { const unsigned char *p = reinterpret_cast<const unsigned char *>(&v); for (unsigned i = 0; i < sizeof(v); i++) trail = (trail * 31 + p[i]) % 1000000007; }
#define TRY(Q, S, E, N) { E a[N], b[N], c[N]; for (int i = 0; i < N; i++) { a[i] = (E)(i * 3 + 1); b[i] = (E)(i % 2 ? 4 : 5); } \
  auto x = vld1##Q##_##S(a); auto y = vld1##Q##_##S(b); show(x); show(vadd##Q##_##S(x, y)); show(vsub##Q##_##S(x, y)); show(vdup##Q##_n_##S((E)9)); show(vceq##Q##_##S(x, y)); \
  vst1##Q##_##S(c, vmov##Q##_n_##S((E)3)); show(c); x = vset##Q##_lane_##S((E)77, x, 1); show(x); show(vget##Q##_lane_##S(x, 1)); }
#define BITS(Q, S, E, N) { E a[N]; for (int i = 0; i < N; i++) a[i] = (E)(i * 37 + 1); auto x = vld1##Q##_##S(a); auto y = vdup##Q##_n_##S((E)0x5a); \
  show(vand##Q##_##S(x, y)); show(vorr##Q##_##S(x, y)); show(veor##Q##_##S(x, y)); show(vbic##Q##_##S(x, y)); }
int cpp_test_entry() {
  TRY(q, s8, int8_t, 16) TRY(q, u8, uint8_t, 16) TRY(q, s16, int16_t, 8) TRY(q, u16, uint16_t, 8) TRY(q, s32, int32_t, 4) TRY(q, u32, uint32_t, 4) TRY(q, s64, int64_t, 2) TRY(q, u64, uint64_t, 2)
  TRY(q, f32, float32_t, 4) TRY(q, f64, float64_t, 2) TRY(, s8, int8_t, 8) TRY(, u16, uint16_t, 4) TRY(, f32, float32_t, 2)
  BITS(q, s8, int8_t, 16) BITS(q, u32, uint32_t, 4) BITS(q, s64, int64_t, 2) BITS(, u8, uint8_t, 8)
  float64x2_t d = {1.5, -2}; show(vreinterpretq_s64_f64(d)); show(vreinterpretq_u8_f64(d)); show(vreinterpret_u8_s32((int32x2_t){1, -1}));
  int8x16_t z = vreinterpretq_s8_u64((uint64x2_t){1, 2}); show(z);
  return (int)(trail % 1000000007) + (int)sizeof(uint8x8_t);
}
'''
EXPECTED = 221464946


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_operations_run_natively_with_owned_compile_assemble_and_link(tmp_path, monkeypatch):
    unit = preprocess_cpp(PROGRAM, target_triple='arm64-apple-darwin', source_name='unit.cpp', cpp_args=['-std=c++17'])
    assert run_owned_cpp((('unit.cpp', unit),), tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp((('unit.cpp', PROGRAM),), tmp_path) == EXPECTED
