// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/x86_vops.h"

namespace Ftl::IR {

constexpr i64 vop_neon = vop_evex | vop_is4;
constexpr u32 neon_gt = 6, neon_ge = 7, neon_eq = 17, neon_halving_add = 0, neon_abs_diff = 14, neon_mla = 18;
[[nodiscard]] constexpr i64 neon_vop(bool uns, int lane, u32 opc) { return vop_neon | i64{uns} << 7 | lane << 5 | opc; }
[[nodiscard]] constexpr i64 neon_vop_mla(int lane) { return neon_vop(false, lane, neon_mla) | 1 << vop_map_shift; }
[[nodiscard]] constexpr i64 neon_vop_add_pairs(bool uns, int lane) { return neon_vop(uns, lane, 6) | 2 << vop_map_shift; }

[[nodiscard]] constexpr i64 neon_vop_extend_high(bool uns, int lane) { return neon_vop(uns, lane, 0) | 3 << vop_map_shift; }
[[nodiscard]] constexpr i64 neon_vop_even_lanes(int lane) { return neon_vop(false, lane, 1) | 3 << vop_map_shift; }

[[nodiscard]] constexpr i64 neon_vop_swap_bytes(int lane) { return neon_vop(false, lane, 2) | 3 << vop_map_shift; }
[[nodiscard]] constexpr i64 neon_vop_count_bits(int lane) { return neon_vop(false, lane, 3) | 3 << vop_map_shift; }

[[nodiscard]] constexpr i64 neon_vop_pair_sums(bool uns, int lane) { return neon_vop(uns, lane, 6) | 3 << vop_map_shift; }
[[nodiscard]] constexpr i64 neon_vop_misc(bool uns, int lane, u32 opc) { return neon_vop(uns, lane, opc) | 3 << vop_map_shift; }
[[nodiscard]] constexpr i64 neon_vop_shift(bool left, bool uns, int lane) { return neon_vop_misc(left || uns, lane, left ? 8 : 9); }
[[nodiscard]] constexpr i64 neon_vop_dup_lane(int lane, i64 at) { return neon_vop_misc(false, lane, 10) | at << vop_imm_shift; }
[[nodiscard]] constexpr i64 neon_vop_shift_narrow(int lane, i64 k) { return neon_vop_misc(false, lane, 14) | k << vop_imm_shift; }
[[nodiscard]] constexpr i64 neon_vop_reverse(int lane, bool in64) { return neon_vop_misc(false, lane, in64 ? 11 : 12); }
[[nodiscard]] constexpr i64 neon_vop_permute(int lane, u32 opc) { return neon_vop_misc(false, lane, 16 + opc); }
[[nodiscard]] constexpr i64 neon_vop_widen_float(bool high) { return neon_vop_misc(high, 2, 24); }
[[nodiscard]] constexpr i64 neon_vop_float_compare(int lane, bool ge, bool eq) { return neon_vop_misc(false, lane, eq ? 28 : ge ? 27 : 26); }
[[nodiscard]] constexpr i64 neon_vmem_fields(i64 n, int lane, i64 field = 0) { return n << 8 | lane << 4 | field; }
constexpr i64 neon_vop_narrow_floats = neon_vop_misc(false, 3, 25), neon_vop_f32_to_i32 = neon_vop_misc(false, 2, 29);
[[nodiscard]] constexpr i64 neon_vop_from_int(bool uns, int lane) { return neon_vop_misc(uns, lane, 7); }
constexpr i64 neon_vop_aese = neon_vop_misc(false, 0, 30), neon_vop_aesmc = neon_vop_misc(false, 1, 30),
              neon_vop_sha256su0 = neon_vop_misc(false, 2, 30), neon_vop_pmull = neon_vop_misc(false, 3, 31),
              neon_vop_pmull2 = neon_vop_misc(true, 3, 31), neon_vop_sha256h = neon_vop_misc(false, 0, 15),
              neon_vop_sha256h2 = neon_vop_misc(false, 1, 15), neon_vop_sha256su1 = neon_vop_misc(false, 2, 15);
constexpr i64 neon_vop_from_i64 = neon_vop(false, 3, 7) | 3 << vop_map_shift;
[[nodiscard]] constexpr i64 neon_vop_across(bool uns, bool most, int lane) { return neon_vop(uns, lane, most ? 4 : 5) | 3 << vop_map_shift; }

[[nodiscard]] constexpr i64 x86_vop_narrow(int from, int to) {
    int form = from == 1 ? 0 : from == 2 ? (to == 0 ? 1 : 3) : to == 0 ? 2 : to == 1 ? 4 : 5;
    return (0x30 + form) | 1 << vop_map_shift | 2 << vop_prefix_shift | vop_unary | vop_rev | vop_evex;
}
[[nodiscard]] constexpr i64 x86_vop_pmovx_xmm(bool sign, int form) {
    return ((sign ? 0x20 : 0x30) + form) | 1 << vop_map_shift | vop_unary;
}

}
