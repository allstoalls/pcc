// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/neon_vops.h"

namespace Ftl::IR {

struct NeonForm {
    enum Kind : u8 {
        None, Bin, Flip, Shr, Sar, Shl, ShiftVar, ShiftNeg, MulHigh, MulEven, Madd, Pack, Abs, Extend, Narrow, Bytes,
        Align, Shuffle, ShuffleTwo, FromInt, ToInt, DupLane, Reverse, SwapBytes, ShiftNarrow, CountBits, Across,
        LeftBytes, RightBytes, PairSums, Insert, Blend, Accumulate, NarrowFloats
    } kind = None;
    u8 lane = 0;
    u8 to = 0;
    bool uns = false;
    u32 word = 0;
    bool high = false;
};

[[nodiscard]] constexpr u32 neon_same(u32 u, u32 size, u32 opc) { return 0x4E200400u | u << 29 | size << 22 | opc << 11; }
[[nodiscard]] constexpr u32 neon_permute(u32 size, u32 opc) { return 0x4E000800u | size << 22 | opc << 12; }

[[nodiscard]] constexpr NeonForm neon_form(i64 enc) {
    using F = NeonForm;
    if ((enc & vop_neon) == vop_neon) {
        u32 u = enc >> 7 & 1, size = enc >> 5 & 3, opc = enc & 31, kind = enc >> vop_map_shift & 3;
        if (kind == 0) return {F::Bin, u8(size), 0, u != 0, neon_same(u, size, opc)};
        if (kind == 1) return {F::Accumulate, u8(size), 0, false, neon_same(u, size, opc)};
        if (kind == 3) {
            if (opc == 0) return {F::Extend, u8(size), u8(size + 1), u != 0, 0, true};
            if (opc == 2) return {F::SwapBytes, u8(size)};
            if (opc == 7) return {F::FromInt, u8(size), 0, u != 0};
            if (opc == 8) return {F::ShiftVar, u8(size), 0, u != 0};
            if (opc == 9) return {F::ShiftNeg, u8(size), 0, u != 0};
            if (opc == 13) return {F::MulHigh, u8(size), 0, u != 0};
            if (opc == 14) return {F::ShiftNarrow, u8(size), 0, u != 0};
            if (opc == 10) return {F::DupLane, u8(size)};
            if (opc == 11 || opc == 12) return {F::Reverse, u8(size), u8(opc == 11 ? 3 : 2)};
            if (opc > 16 && opc < 24) return {F::Bin, u8(size), 0, false, neon_permute(size, opc - 16)};
            if (opc == 24) return {F::Across, u8(size), 0, u != 0, 0x0E617800u | u << 30};
            if (opc >= 26 && opc <= 28)
                return {F::Bin, u8(size), 0, false, (opc == 26 ? 0x6EA0E400u : opc == 27 ? 0x6E20E400u : 0x4E20E400u) | (size & 1) << 22};
            if (opc == 25) return {F::NarrowFloats, u8(size)};
            if (opc == 29) return {F::Across, u8(size), 0, false, 0x4EA1B800u};
            if (opc == 6) return {F::PairSums, u8(size), 0, u != 0};
            if (opc == 30) {
                if (size == 1) return {F::Across, 0, 0, false, 0x4E286800u};
                return {F::Accumulate, u8(size), 1, false, size ? 0x5E282800u : 0x4E284800u};
            }
            if (opc == 31) return {F::Bin, u8(size), 0, false, 0x0EE0E000u | u << 30};
            if (opc == 15) return {F::Accumulate, u8(size), 0, false, 0x5E004000u | size << 12};
            if (opc == 3) return {F::CountBits, u8(size)};
            if (opc == 4 || opc == 5) return {F::Across, u8(size), 0, u != 0, 0x4E30A800u | u << 29 | size << 22 | (opc - 4) << 16};
            return {F::Bin, u8(size), 0, false, neon_permute(size, 1)};
        }
        return {F::Accumulate, u8(size), 1, false, 0x4E200800u | u << 29 | size << 22 | opc << 12};
    }
    enc &= ~vop_vex;
    u8 op = u8(enc);
    int map = int(enc >> vop_map_shift & 3), pre = int(enc >> vop_prefix_shift & 3);
    u32 imm = u32(enc >> vop_imm_shift) & 255, ext = u32(enc >> vop_ext_shift) & 7;
    i64 flags = enc >> 12 << 12 & ~(i64{0xFF} << vop_imm_shift) & ~(i64{7} << vop_ext_shift);
    constexpr u32 Add = 16, Eq = 17, Gt = 6, Max = 12, Min = 13, QAdd = 1, QSub = 5, Avg = 2, Mul = 19;
    constexpr u32 And = neon_same(0, 0, 3), Bic = neon_same(0, 1, 3), Orr = neon_same(0, 2, 3), Eor = neon_same(1, 0, 3);
    if (map == 1 && pre == 2 && flags == (vop_unary | vop_rev | vop_evex)) {
        if (op == 0x30) return {F::Narrow, 1, 0};
        if (op == 0x31) return {F::Narrow, 2, 0};
        if (op == 0x33) return {F::Narrow, 2, 1};
        if (op == 0x32) return {F::Narrow, 3, 0};
        if (op == 0x34) return {F::Narrow, 3, 1};
        if (op == 0x35) return {F::Narrow, 3, 2};
        return {};
    }
    if (map == 1 && pre == 0 && (flags == 0 || flags == vop_w) && op >= 0x45 && op <= 0x47) {
        u8 lane = flags ? 3 : 2;
        if (op == 0x47) return {F::ShiftVar, lane, 0, true};
        return {F::ShiftNeg, lane, 0, op == 0x45};
    }
    if (flags == vop_is4 && map == 2 && pre == 0 && op >= 0x4A && op <= 0x4C)
        return {F::Blend, u8(op == 0x4C ? 0 : op == 0x4B ? 3 : 2)};
    if (map == 0 && pre == 0 && flags == (vop_ext_form | vop_has_imm) && op >= 0x71 && op <= 0x73) {
        u8 lane = u8(op - 0x70);
        if (op == 0x73 && ext == 3) return {F::RightBytes};
        if (op == 0x73 && ext == 7) return {F::LeftBytes};
        if (ext == 2) return {F::Shr, lane, 0, true};
        if (ext == 6) return {F::Shl, lane};
        if (ext == 4 && lane != 3) return {F::Sar, lane};
        return {};
    }
    if (map == 0 && pre == 0 && op == 0x70 && flags == (vop_unary | vop_has_imm)) return {F::Shuffle, 2};
    if (map == 0 && pre == 3 && op == 0xC6 && flags == vop_has_imm) return {F::ShuffleTwo, 2};
    if (map == 0 && op == 0x5B && flags == vop_unary && pre >= 2) return {pre == 3 ? F::FromInt : F::ToInt, 2};
    if (map == 2 && pre == 0 && op == 0x0F && flags == vop_has_imm) return {F::Align};
    if (map == 2 && pre == 0 && op == 0x0E && flags == vop_has_imm) return {F::Insert};
    if (map == 1 && pre == 0 && flags == vop_unary) {
        constexpr u8 from[6] = {0, 0, 0, 1, 1, 2}, to[6] = {1, 2, 3, 2, 3, 3};
        if (op >= 0x1C && op <= 0x1E) return {F::Abs, u8(op - 0x1C)};
        if ((op >= 0x20 && op <= 0x25) || (op >= 0x30 && op <= 0x35))
            return {F::Extend, from[op & 15], to[op & 15], op >= 0x30};
        return {};
    }
    if (flags || imm || ext) return {};
    if (map == 0 && (pre == 0 || pre == 3)) switch (op) {
        case 0x14: return {F::Bin, 0, 0, false, neon_permute(pre ? 2 : 3, 3)};
        case 0x15: return {F::Bin, 0, 0, false, neon_permute(pre ? 2 : 3, 7)};
        case 0x54: return {F::Bin, 0, 0, false, And};
        case 0x55: return {F::Flip, 0, 0, false, Bic};
        case 0x56: return {F::Bin, 0, 0, false, Orr};
        case 0x57: return {F::Bin, 0, 0, false, Eor};
        default: break;
    }
    if (pre) return {};
    if (map == 0) switch (op) {
        case 0xFC: case 0xFD: case 0xFE: return {F::Bin, 0, 0, false, neon_same(0, op - 0xFCu, Add)};
        case 0xD4: return {F::Bin, 0, 0, false, neon_same(0, 3, Add)};
        case 0xF8: case 0xF9: case 0xFA: case 0xFB: return {F::Bin, 0, 0, false, neon_same(1, op - 0xF8u, Add)};
        case 0x74: case 0x75: case 0x76: return {F::Bin, 0, 0, false, neon_same(1, op - 0x74u, Eq)};
        case 0x64: case 0x65: case 0x66: return {F::Bin, 0, 0, false, neon_same(0, op - 0x64u, Gt)};
        case 0xDA: return {F::Bin, 0, 0, false, neon_same(1, 0, Min)};
        case 0xDE: return {F::Bin, 0, 0, false, neon_same(1, 0, Max)};
        case 0xEA: return {F::Bin, 0, 0, false, neon_same(0, 1, Min)};
        case 0xEE: return {F::Bin, 0, 0, false, neon_same(0, 1, Max)};
        case 0xEC: case 0xED: return {F::Bin, 0, 0, false, neon_same(0, op - 0xECu, QAdd)};
        case 0xDC: case 0xDD: return {F::Bin, 0, 0, false, neon_same(1, op - 0xDCu, QAdd)};
        case 0xE8: case 0xE9: return {F::Bin, 0, 0, false, neon_same(0, op - 0xE8u, QSub)};
        case 0xD8: case 0xD9: return {F::Bin, 0, 0, false, neon_same(1, op - 0xD8u, QSub)};
        case 0xE0: return {F::Bin, 0, 0, false, neon_same(1, 0, Avg)};
        case 0xE3: return {F::Bin, 0, 0, false, neon_same(1, 1, Avg)};
        case 0xD5: return {F::Bin, 0, 0, false, neon_same(0, 1, Mul)};
        case 0xDB: return {F::Bin, 0, 0, false, And};
        case 0xDF: return {F::Flip, 0, 0, false, Bic};
        case 0xEB: return {F::Bin, 0, 0, false, Orr};
        case 0xEF: return {F::Bin, 0, 0, false, Eor};
        case 0xE4: return {F::MulHigh, 1, 0, true};
        case 0xE5: return {F::MulHigh, 1, 0, false};
        case 0xF4: return {F::MulEven, 2, 0, true};
        case 0xF5: return {F::Madd, 1};
        case 0x60: case 0x61: case 0x62: return {F::Bin, 0, 0, false, neon_permute(op - 0x60u, 3)};
        case 0x6C: return {F::Bin, 0, 0, false, neon_permute(3, 3)};
        case 0x68: case 0x69: case 0x6A: return {F::Bin, 0, 0, false, neon_permute(op - 0x68u, 7)};
        case 0x6D: return {F::Bin, 0, 0, false, neon_permute(3, 7)};
        case 0x63: return {F::Pack, 0, 0, false};
        case 0x67: return {F::Pack, 0, 0, true};
        case 0x6B: return {F::Pack, 1, 0, false};
        default: return {};
    }
    if (map == 1) switch (op) {
        case 0x00: return {F::Bytes};
        case 0x28: return {F::MulEven, 2, 0, false};
        case 0x29: return {F::Bin, 0, 0, false, neon_same(1, 3, Eq)};
        case 0x37: return {F::Bin, 0, 0, false, neon_same(0, 3, Gt)};
        case 0x2B: return {F::Pack, 1, 0, true};
        case 0x40: return {F::Bin, 0, 0, false, neon_same(0, 2, Mul)};
        case 0x38: return {F::Bin, 0, 0, false, neon_same(0, 0, Min)};
        case 0x39: return {F::Bin, 0, 0, false, neon_same(0, 2, Min)};
        case 0x3A: return {F::Bin, 0, 0, false, neon_same(1, 1, Min)};
        case 0x3B: return {F::Bin, 0, 0, false, neon_same(1, 2, Min)};
        case 0x3C: return {F::Bin, 0, 0, false, neon_same(0, 0, Max)};
        case 0x3D: return {F::Bin, 0, 0, false, neon_same(0, 2, Max)};
        case 0x3E: return {F::Bin, 0, 0, false, neon_same(1, 1, Max)};
        case 0x3F: return {F::Bin, 0, 0, false, neon_same(1, 2, Max)};
        default: return {};
    }
    return {};
}

[[nodiscard]] constexpr bool neon_is_compare(i64 enc) {
    NeonForm f = neon_form(enc);
    u32 opc = f.word >> 11 & 31;
    return f.kind == NeonForm::Bin && (f.word & 0xDF200400u) == 0x4E200400u
        && (opc == neon_gt || opc == neon_ge || opc == 28 || (opc == neon_eq && f.word >> 29 & 1));
}

}
