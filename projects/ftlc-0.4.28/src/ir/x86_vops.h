// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <bit>
#include <cmath>
#include <cstring>

#include "support/common.h"

namespace Ftl::IR {

constexpr i64 vop_map_shift = 8, vop_prefix_shift = 10, vop_has_imm = 1 << 12, vop_ext_form = 1 << 13,
              vop_unary = 1 << 14, vop_l256 = 1 << 15, vop_imm_shift = 16, vop_ext_shift = 24, vop_w = 1 << 28,
              vop_d256 = 1 << 29, vop_x256 = 1LL << 30, vop_y256 = 1LL << 31, vop_rev = 1LL << 32,
              vop_vex = 1LL << 33, vop_is4 = 1LL << 34, vop_xmm0 = 1LL << 35, vop_sse_only = 1LL << 36,
              vop_evex = 1LL << 37, vop_l512 = 1LL << 38, vop_d512 = 1LL << 39, vop_x512 = 1LL << 40,
              vop_y512 = 1LL << 41, vop_kmask = 1LL << 42, vop_kzero = 1LL << 43, vop_kdst = 1LL << 44,
              vop_ksrc = 1LL << 45, vop_dst_src = 1LL << 46,
              vop_er = 1LL << 47, vop_rc_shift = 48, vop_strcmp = 1LL << 50, vop_str_cc_shift = 51;

[[nodiscard]] constexpr i64 x86_vop_pmaxminsd(bool max, bool ymm) {
    return (max ? 0x3D : 0x39) | (1 << vop_map_shift) | vop_vex | (ymm ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
}
[[nodiscard]] constexpr i64 x86_vop_pmaxminud(bool max, bool ymm) {
    return (max ? 0x3F : 0x3B) | (1 << vop_map_shift) | vop_vex | (ymm ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
}
[[nodiscard]] constexpr i64 x86_vop_pcmpgtq(bool ymm) {
    return 0x37 | (1 << vop_map_shift) | vop_vex | (ymm ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
}
constexpr i64 x86_vop_pcmpeqq_ymm = 0x29 | (1 << vop_map_shift) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
[[nodiscard]] constexpr i64 x86_vop_pmovx_ymm(bool sign, int form) {
    return ((sign ? 0x20 : 0x30) + form) | (1 << vop_map_shift) | vop_unary | vop_l256 | vop_d256;
}
[[nodiscard]] constexpr i64 x86_vop_pmull(bool i16, bool ymm) {
    return (i16 ? 0xD5 : 0x40 | (1 << vop_map_shift)) | (ymm ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
}
[[nodiscard]] constexpr i64 x86_vop_pmuldq(bool sign) {
    return (sign ? 0x28 | (1 << vop_map_shift) : 0xF4) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
}
[[nodiscard]] constexpr i64 x86_vop_pcmpd(bool eq, bool ymm) {
    return (eq ? 0x76 : 0x66) | (ymm ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
}
[[nodiscard]] constexpr i64 x86_vop_maskmov(bool fp, bool q) {
    return (fp ? (q ? 0x2D : 0x2C) : 0x8C | (q ? vop_w : 0)) | vop_l256;
}
constexpr i64 x86_vop_pblendvb_ymm = 0x4C | (2 << vop_map_shift) | vop_is4 | vop_l256 | vop_d256 | vop_x256 | vop_y256;
constexpr i64 x86_vop_pblendvb_xmm = 0x4C | (2 << vop_map_shift) | vop_is4 | vop_vex;
[[nodiscard]] constexpr i64 x86_vop_cmp_scalar(bool f64, int pred) {
    return 0xC2 | ((f64 ? 1 : 2) << vop_prefix_shift) | vop_has_imm | (i64(pred) << vop_imm_shift);
}
[[nodiscard]] constexpr i64 x86_vop_blendv_xmm(bool f64) { return (f64 ? 0x4B : 0x4A) | (2 << vop_map_shift) | vop_is4 | vop_vex; }
[[nodiscard]] constexpr i64 x86_vop_logic_xmm(bool f64, int op) { return (0x54 + op) | ((f64 ? 0 : 3) << vop_prefix_shift); }
constexpr i64 x86_vop_low128 = 0x6F | vop_unary | vop_vex | vop_x256;
constexpr i64 x86_vop_high128 =
    0x39 | (2 << vop_map_shift) | vop_l256 | vop_rev | vop_has_imm | (1 << vop_imm_shift) | vop_unary | vop_vex
    | vop_x256;
constexpr i64 x86_vop_inserti128_hi =
    0x38 | (2 << vop_map_shift) | vop_l256 | vop_d256 | vop_x256 | vop_has_imm | (1 << vop_imm_shift);
[[nodiscard]] constexpr i64 x86_vop_shufps(int imm) {
    return 0xC6 | 3 << vop_prefix_shift | vop_has_imm | i64(imm) << vop_imm_shift;
}
constexpr i64 x86_vop_unpcklps = 0x14 | 3 << vop_prefix_shift;

[[nodiscard]] constexpr bool x86_vop_is_evex(i64 enc) { return (enc & vop_evex) != 0; }
[[nodiscard]] constexpr int x86_vop_mask_lanes(i64 enc) {
    if (!(enc & vop_kdst)) return 0;
    int op = int(enc & 0xFF), map = int((enc >> vop_map_shift) & 3);
    int pre = int((enc >> vop_prefix_shift) & 3), dq = enc & vop_w ? 8 : 4, bw = enc & vop_w ? 2 : 1, size = 0;
    if (map == 0) size = op == 0x74 || op == 0x64 ? 1 : op == 0x75 || op == 0x65 ? 2 : op == 0x76 || op == 0x66 ? 4 : op == 0xC2 ? dq : 0;
    else if (map == 1) size = op == 0x29 ? (pre == 2 ? bw : 8) : op == 0x37 ? 8 : op == 0x26 ? bw : op == 0x27 || op == 0x39 ? dq : op == 0x8F ? 1 : 0;
    else if (map == 2) size = op == 0x3E || op == 0x3F ? bw : op == 0x1E || op == 0x1F || op == 0x66 ? dq : 0;
    return size ? (enc & vop_l512 ? 64 : enc & vop_l256 ? 32 : 16) / size : 0;
}
[[nodiscard]] constexpr bool x86_vop_is_unary(i64 enc) { return (enc & (vop_ext_form | vop_unary)) != 0; }

inline bool x86_vop_fold_more(i64 enc, u32 n, u32 nx, u32 ny, bool two, const u8* x, const u8* y, u8* out) {
    if (enc & (vop_w | vop_evex)) return false;
    auto op = u8(enc);
    int map = int((enc >> vop_map_shift) & 3), pre = int((enc >> vop_prefix_shift) & 3);
    bool imm8 = (enc & vop_has_imm) != 0;
    u32 imm = u32(enc >> vop_imm_shift) & 255;
    auto get = [](const u8* p, u32 at, u32 w) {
        u64 v = 0;
        std::memcpy(&v, p + at, w);
        return v;
    };
    auto sget = [&](const u8* p, u32 at, u32 w) {
        u32 sh = 64 - 8 * w;
        return i64(get(p, at, w) << sh) >> sh;
    };
    auto put = [&](u32 at, u32 w, u64 v) { std::memcpy(out + at, &v, w); };
    auto sat = [](i64 v, i64 lo, i64 hi) { return u64(v < lo ? lo : v > hi ? hi : v); };
    int xs = op >> 4, xl = op & 15;
    bool by_xmm = map == 0 && pre == 0 && two && !imm8 && nx == n && ny >= 8 && xl >= 1 && xl <= 3
        && (xs == 0xD || xs == 0xF || (xs == 0xE && xl < 3));
    if (by_xmm || (map == 0 && pre == 0 && (enc & vop_ext_form) && imm8 && nx == n && op >= 0x71 && op <= 0x73)) {
        u32 ext = u32(enc >> vop_ext_shift) & 7;
        if (by_xmm) {
            u64 c = get(y, 0, 8);
            imm = c > 255 ? 255 : u32(c);
            ext = xs == 0xD ? 2 : xs == 0xE ? 4 : 6;
            op = u8(0x70 + xl);
        }
        if (op == 0x73 && (ext == 3 || ext == 7)) {
            u32 s = imm > 16 ? 16 : imm;
            for (u32 l = 0; l < n; l += 16)
                for (u32 k = 0; k < 16; ++k) {
                    u32 from = ext == 3 ? k + s : k - s;
                    out[l + k] = from < 16 ? x[l + from] : u8{0};
                }
            return true;
        }
        u32 w = op == 0x71 ? 2 : op == 0x72 ? 4 : 8, bits = 8 * w;
        if (!(ext == 2 || ext == 6 || (ext == 4 && w != 8))) return false;
        for (u32 l = 0; l < n; l += w) {
            u64 a = get(x, l, w), r;
            if (ext == 4) r = u64(sget(x, l, w) >> (imm >= bits ? bits - 1 : imm));
            else if (imm >= bits) r = 0;
            else r = ext == 2 ? a >> imm : a << imm;
            put(l, w, r);
        }
        return true;
    }
    if (map == 0 && op == 0x70 && pre != 3 && imm8 && (enc & vop_unary) && nx == n) {
        std::memcpy(out, x, n);
        for (u32 l = 0; l < n; l += 16)
            for (u32 k = 0; k < 4; ++k) {
                u32 sel = (imm >> (2 * k)) & 3;
                if (pre == 0) std::memcpy(out + l + 4 * k, x + l + 4 * sel, 4);
                else std::memcpy(out + l + (pre == 1 ? 0 : 8) + 2 * k, x + l + (pre == 1 ? 0 : 8) + 2 * sel, 2);
            }
        return true;
    }
    if (pre == 0 && two && nx == n && ny == n) {
        if (map == 1 && op == 0x00 && !imm8) {
            for (u32 l = 0; l < n; l += 16)
                for (u32 k = 0; k < 16; ++k) out[l + k] = y[l + k] & 0x80 ? u8{0} : x[l + (y[l + k] & 15)];
            return true;
        }
        if (map == 2 && op == 0x0F && imm8) {
            for (u32 l = 0; l < n; l += 16)
                for (u32 k = 0; k < 16; ++k) {
                    u32 at = k + imm;
                    out[l + k] = at < 16 ? y[l + at] : at < 32 ? x[l + at - 16] : u8{0};
                }
            return true;
        }
        if (map == 2 && op == 0x0E && imm8) {
            for (u32 k = 0; k < n; k += 2) std::memcpy(out + k, ((imm >> (k / 2 % 8)) & 1 ? y : x) + k, 2);
            return true;
        }
        u32 uw = 0, hi = 0;
        int im = imm8 ? 3 : map;
        if (im == 0 && op >= 0x60 && op <= 0x62) uw = 1u << (op - 0x60);
        if (im == 0 && op >= 0x68 && op <= 0x6A) uw = 1u << (op - 0x68), hi = 8;
        if (im == 0 && op == 0x6D) uw = 8, hi = 8;
        if (uw) {
            for (u32 l = 0; l < n; l += 16)
                for (u32 k = 0; k < 8 / uw; ++k) {
                    std::memcpy(out + l + 2 * uw * k, x + l + hi + uw * k, uw);
                    std::memcpy(out + l + 2 * uw * k + uw, y + l + hi + uw * k, uw);
                }
            return true;
        }
        if ((im == 0 && (op == 0x63 || op == 0x67 || op == 0x6B)) || (im == 1 && op == 0x2B)) {
            u32 w = op == 0x6B || op == 0x2B ? 4 : 2, h = w / 2;
            bool u = op == 0x67 || op == 0x2B;
            i64 lo = u ? 0 : -(i64{1} << (8 * h - 1)), top = u ? (i64{1} << (8 * h)) - 1 : (i64{1} << (8 * h - 1)) - 1;
            for (u32 l = 0; l < n; l += 16)
                for (u32 k = 0; k < 16 / w; ++k) {
                    put(l + h * k, h, sat(sget(x, l + w * k, w), lo, top));
                    put(l + 8 + h * k, h, sat(sget(y, l + w * k, w), lo, top));
                }
            return true;
        }
        enum K { Mul, MulHS, MulHU, MulUdq, Madd, AddS, AddU, SubS, SubU, Avg, MinS, MinU, MaxS, MaxU, None };
        struct Kind { int im; u8 op; K k; u32 w; };
        static constexpr Kind kinds[] = {
            {0, 0xD5, Mul, 2}, {0, 0xE5, MulHS, 2}, {0, 0xE4, MulHU, 2}, {0, 0xF4, MulUdq, 8}, {0, 0xF5, Madd, 4},
            {0, 0xEC, AddS, 1}, {0, 0xED, AddS, 2}, {0, 0xDC, AddU, 1}, {0, 0xDD, AddU, 2}, {0, 0xE8, SubS, 1},
            {0, 0xE9, SubS, 2}, {0, 0xD8, SubU, 1}, {0, 0xD9, SubU, 2}, {0, 0xE0, Avg, 1}, {0, 0xE3, Avg, 2},
            {1, 0x40, Mul, 4}, {1, 0x38, MinS, 1}, {1, 0x39, MinS, 4}, {1, 0x3A, MinU, 2}, {1, 0x3B, MinU, 4},
            {1, 0x3C, MaxS, 1}, {1, 0x3D, MaxS, 4}, {1, 0x3E, MaxU, 2}, {1, 0x3F, MaxU, 4}};
        K k = None;
        u32 w = 0;
        for (const Kind& e : kinds)
            if (e.im == im && e.op == op) k = e.k, w = e.w;
        if (k != None) {
            u32 bits = 8 * w;
            u64 sign = u64{1} << (bits - 1);
            i64 smin = i64(0 - sign), smax = i64(sign - 1),
                umax = i64(sign + (sign - 1));
            for (u32 l = 0; l < n; l += w) {
                u64 a = get(x, l, w), b = get(y, l, w), r = 0;
                i64 sa = sget(x, l, w), sb = sget(y, l, w);
                switch (k) {
                    case Mul: r = a * b; break;
                    case MulHS: r = u64(sa * sb >> 16); break;
                    case MulHU: r = a * b >> 16; break;
                    case MulUdq: r = (a & 0xFFFFFFFFu) * (b & 0xFFFFFFFFu); break;
                    case Madd:
                        r = u64(sget(x, l, 2) * sget(y, l, 2) + sget(x, l + 2, 2) * sget(y, l + 2, 2));
                        break;
                    case AddS: r = sat(sa + sb, smin, smax); break;
                    case AddU: r = sat(i64(a + b), 0, umax); break;
                    case SubS: r = sat(sa - sb, smin, smax); break;
                    case SubU: r = sat(i64(a) - i64(b), 0, umax); break;
                    case Avg: r = (a + b + 1) >> 1; break;
                    case MinS: r = sa < sb ? a : b; break;
                    case MinU: r = a < b ? a : b; break;
                    case MaxS: r = sa > sb ? a : b; break;
                    case MaxU: r = a > b ? a : b; break;
                    case None: break;
                }
                put(l, w, r);
            }
            return true;
        }
    }
    if (pre == 0 && map == 1 && (enc & vop_unary) && !imm8) {
        if (op >= 0x1C && op <= 0x1E && nx == n) {
            u32 w = 1u << (op - 0x1C);
            for (u32 l = 0; l < n; l += w) {
                i64 a = sget(x, l, w);
                put(l, w, u64(a < 0 ? -a : a));
            }
            return true;
        }
        if ((op >= 0x20 && op <= 0x25) || (op >= 0x30 && op <= 0x35)) {
            static constexpr u8 from[6] = {1, 1, 1, 2, 2, 4}, to[6] = {2, 4, 8, 4, 8, 8};
            u32 f = from[op & 15], t = to[op & 15];
            if (n / t * f > nx) return false;
            for (u32 k = 0; k < n / t; ++k)
                put(t * k, t, op >= 0x30 ? get(x, f * k, f) : u64(sget(x, f * k, f)));
            return true;
        }
        return false;
    }
    if (map != 0) return false;
    bool dbl = pre == 0 || pre == 1, scalar = pre == 1 || pre == 2;
    u32 fw = dbl ? 8 : 4;
    auto fget = [&](const u8* p, u32 at) {
        if (dbl) return std::bit_cast<f64>(get(p, at, 8));
        return f64(std::bit_cast<f32>(u32(get(p, at, 4))));
    };
    auto fput = [&](u32 at, f64 v) {
        if (dbl) put(at, 8, std::bit_cast<u64>(v));
        else put(at, 4, std::bit_cast<u32>(f32_value(v)));
    };
    auto subnormal = [&](f64 v) { return v != 0 && (v < 0 ? -v : v) < (dbl ? 0x1p-1022 : 0x1p-126); };
    if (op == 0x5B && (enc & vop_unary) && nx == n && pre != 1) {
        for (u32 l = 0; l < n; l += 4) {
            u32 a = u32(get(x, l, 4));
            if (pre == 3) {
                auto v = f32(i32(a));
                if (i64(v) != i32(a)) return false;
                put(l, 4, std::bit_cast<u32>(v));
                continue;
            }
            f64 d = f64(std::bit_cast<f32>(a));
            if (!(d > -2147483649.0 && d < 2147483648.0)) return false;
            i64 t = i64(d);
            if ((pre == 0 && f64(t) != d) || t < -2147483648LL || t > 2147483647LL) return false;
            put(l, 4, u32(t));
        }
        return true;
    }
    if (nx != n || (two && ny != n)) return false;
    if (op >= 0x54 && op <= 0x57 && two && !scalar && !imm8) {
        for (u32 k = 0; k < n; ++k)
            out[k] = op == 0x54 ? x[k] & y[k] : op == 0x55 ? ~x[k] & y[k] : op == 0x56 ? x[k] | y[k] : x[k] ^ y[k];
        return true;
    }
    if (op == 0xC6 && two && imm8 && !scalar) {
        for (u32 l = 0; l < n; l += 16) {
            if (dbl) {
                u32 s = imm >> (2 * (l / 16));
                std::memcpy(out + l, x + l + 8 * (s & 1), 8);
                std::memcpy(out + l + 8, y + l + 8 * ((s >> 1) & 1), 8);
            } else {
                for (u32 k = 0; k < 4; ++k) std::memcpy(out + l + 4 * k, (k < 2 ? x : y) + l + 4 * ((imm >> (2 * k)) & 3), 4);
            }
        }
        return true;
    }
    if (op == 0x15 && two && !imm8 && !scalar) {
        for (u32 l = 0; l < n; l += 16)
            for (u32 k = 0; k < 8 / fw; ++k) {
                std::memcpy(out + l + 2 * fw * k, x + l + 8 + fw * k, fw);
                std::memcpy(out + l + 2 * fw * k + fw, y + l + 8 + fw * k, fw);
            }
        return true;
    }
    bool arith = op == 0x58 || op == 0x59 || op == 0x5C || op == 0x5D || op == 0x5E || op == 0x5F;
    bool sqrt = op == 0x51, cmp = op == 0xC2 && imm8;
    if (!(arith || sqrt || cmp) || (!two && !(sqrt && !scalar)) || (imm8 && !cmp)) return false;
    if (cmp && imm > 31) return false;
    std::memcpy(out, x, n);
    for (u32 l = 0; l < (scalar ? fw : n); l += fw) {
        f64 a = fget(x, l), b = two ? fget(y, l) : 0, r = 0;
        if (subnormal(a) || subnormal(b)) return false;
        if (cmp) {
            if (a != a || b != b) return false;
            bool v = false;
            switch (imm & 15) {
                case 0: case 8:  v = a == b; break;
                case 1: case 9:  v = a < b;  break;
                case 2: case 10: v = a <= b; break;
                case 3: case 11: v = false;  break;
                case 4: case 12: v = a != b; break;
                case 5: case 13: v = a >= b; break;
                case 6: case 14: v = a > b;  break;
                default: v = true; break;
            }
            put(l, fw, v ? ~u64{0} : 0);
            continue;
        }
        if (sqrt) {
            f64 s = two ? b : a;
            if (s != s || s < 0) return false;
            r = dbl ? std::sqrt(s) : f64(std::sqrt(f32(s)));
        } else {
            if (a != a || b != b) return false;
            if (dbl) {
                r = op == 0x58 ? a + b : op == 0x59 ? a * b : op == 0x5C ? a - b : op == 0x5E ? a / b
                    : op == 0x5D ? (a < b ? a : b) : (a > b ? a : b);
            } else {
                f32 fa = f32(a), fb = f32(b);
                r = op == 0x58 ? fa + fb : op == 0x59 ? fa * fb : op == 0x5C ? fa - fb : op == 0x5E ? fa / fb
                    : op == 0x5D ? (fa < fb ? fa : fb) : (fa > fb ? fa : fb);
            }
            auto inf = [](f64 v) { return (v < 0 ? -v : v) > 0x1.fffffffffffffp1023; };
            if (r != r || subnormal(r) || (inf(r) && !inf(a) && !inf(b)) || (op == 0x5E && b == 0)) return false;
        }
        fput(l, r);
    }
    return true;
}

inline bool x86_vop_fold(i64 enc, u32 n, u32 nx, u32 ny, usize nops, const u8* x, const u8* y, u8* out) {
    if (enc & (vop_kmask | vop_kdst | vop_ksrc | vop_dst_src | vop_rev | vop_is4 | vop_xmm0 | vop_er | vop_strcmp))
        return false;
    auto op = u8(enc);
    int map = int((enc >> vop_map_shift) & 3);
    bool two = nops == 2 && !x86_vop_is_unary(enc);
    if (!two) y = nullptr;
    if (x86_vop_fold_more(enc, n, nx, ny, two, x, y, out)) return true;
    if (((((enc >> vop_prefix_shift) & 3) == 3 && op == 0x14) || (((enc >> vop_prefix_shift) & 3) == 0 && op == 0x62))
        && map == 0 && two && !(enc & vop_has_imm) && ny == n && nx == n) {
        for (u32 l = 0; l < n; l += 16)
            for (u32 k = 0; k < 2; ++k) {
                std::memcpy(out + l + 8 * k, x + l + 4 * k, 4);
                std::memcpy(out + l + 8 * k + 4, y + l + 4 * k, 4);
            }
        return true;
    }
    if (((enc >> vop_prefix_shift) & 3) != 0) return false;
    if (map == 0 && two && (op == 0xDB || op == 0xDF || op == 0xEB || op == 0xEF)) {
        for (u32 k = 0; k < n; ++k)
            out[k] = op == 0xDB ? x[k] & y[k] : op == 0xDF ? ~x[k] & y[k] : op == 0xEB ? x[k] | y[k] : x[k] ^ y[k];
        return true;
    }
    if ((map == 0 || map == 1) && two && !(enc & (vop_has_imm | vop_unary | vop_ext_form)) && nx == n && ny == n) {
        enum K { Add, Sub, Eq, Gt, MinU, MaxU, MinS, MaxS, None };
        struct Kind { int map; u8 op; K k; u32 w; };
        static constexpr Kind kinds[] = {
            {0, 0xFC, Add, 1}, {0, 0xFD, Add, 2}, {0, 0xFE, Add, 4}, {0, 0xD4, Add, 8}, {0, 0xF8, Sub, 1},
            {0, 0xF9, Sub, 2}, {0, 0xFA, Sub, 4}, {0, 0xFB, Sub, 8}, {0, 0x74, Eq, 1}, {0, 0x75, Eq, 2},
            {0, 0x76, Eq, 4}, {0, 0x64, Gt, 1}, {0, 0x65, Gt, 2}, {0, 0x66, Gt, 4}, {0, 0xDA, MinU, 1},
            {0, 0xDE, MaxU, 1}, {0, 0xEA, MinS, 2}, {0, 0xEE, MaxS, 2}, {1, 0x29, Eq, 8}, {1, 0x37, Gt, 8}};
        K k = None;
        u32 w = 0;
        for (const Kind& e : kinds)
            if (e.map == map && e.op == op) k = e.k, w = e.w;
        if (k != None) {
            for (u32 l = 0; l < n; l += w) {
                u64 a = 0, b = 0;
                std::memcpy(&a, x + l, w);
                std::memcpy(&b, y + l, w);
                u32 sh = 64 - 8 * w;
                i64 sa = i64(a << sh) >> sh, sb = i64(b << sh) >> sh;
                u64 r = k == Add    ? a + b
                    : k == Sub      ? a - b
                    : k == Eq       ? (a == b ? ~u64{0} : 0)
                    : k == Gt       ? (sa > sb ? ~u64{0} : 0)
                    : k == MinU     ? (a < b ? a : b)
                    : k == MaxU     ? (a > b ? a : b)
                    : k == MinS     ? (sa < sb ? a : b)
                                    : (sa > sb ? a : b);
                std::memcpy(out + l, &r, w);
            }
            return true;
        }
    }
    if (map == 0 && two && (op == 0x6C || op == 0x14) && !(enc & vop_has_imm) && ny == n
        && nx == n) {
        for (u32 l = 0; l < n; l += 16) {
            std::memcpy(out + l, x + l, 8);
            std::memcpy(out + l + 8, y + l, 8);
        }
        return true;
    }
    if (map == 0 && (enc & vop_unary) && !(enc & vop_has_imm) && op == 0x6F) {
        std::memset(out, 0, n);
        std::memcpy(out, x, n < nx ? n : nx);
        return true;
    }
    bool fb = op == 0x18 || (op == 0x19 && (enc & vop_w));
    if (map == 1 && (enc & vop_unary) && (op == 0x58 || op == 0x59 || op == 0x78 || op == 0x79 || fb)) {
        u32 w = op == 0x58 || op == 0x18 ? 4 : op == 0x59 || op == 0x19 ? 8 : op == 0x78 ? 1 : 2;
        for (u32 k = 0; k < n; ++k) out[k] = x[k % w];
        return true;
    }
    if (map == 2 && two && (enc & vop_has_imm) && (op == 0x38 || op == 0x3A || op == 0x18) && nx <= n) {
        u32 w = op == 0x3A ? 32 : 16, slot = u32(enc >> vop_imm_shift) & (n / w - 1);
        std::memset(out, 0, n);
        std::memcpy(out, x, nx);
        std::memcpy(out + slot * w, y, w);
        return true;
    }
    if (map == 2 && two && (enc & vop_has_imm) && op == 0x43 && n == 64 && nx == 64) {
        u32 imm = u32(enc >> vop_imm_shift) & 255;
        for (u32 l = 0; l < 4; ++l) std::memcpy(out + 16 * l, (l < 2 ? x : y) + 16 * ((imm >> (2 * l)) & 3), 16);
        return true;
    }
    return false;
}

}
