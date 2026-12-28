// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <cmath>
#include <cstring>

#include "support/common.h"

namespace Ftl {

struct X87Bits {
    u64 m = 0;
    u16 se = 0;
    bool top_exponent() const { return (se & 0x7FFF) == 0x7FFF; }
    bool zero() const { return m == 0 && (se & 0x7FFF) == 0; }
    bool inf() const { return m == u64{1} << 63 && top_exponent(); }
    bool nan() const { return top_exponent() && m != u64{1} << 63; }
};

inline X87Bits x87_from_double(f64 d) {
    u64 b;
    std::memcpy(&b, &d, 8);
    X87Bits r;
    u16 sign = u16((b >> 63) << 15);
    u64 frac = b & ((u64{1} << 52) - 1);
    int ex = int((b >> 52) & 0x7FF);
    if (ex == 0x7FF) {
        r.m = (u64{1} << 63) | (frac << 11);
        r.se = u16(sign | 0x7FFF);
        return r;
    }
    if (ex == 0) {
        if (!frac) {
            r.se = sign;
            return r;
        }
        int sh = 0;
        while (!(frac & (u64{1} << 52))) frac <<= 1, ++sh;
        ex = 1 - sh;
    }
    r.m = (u64{1} << 63) | ((frac & ((u64{1} << 52) - 1)) << 11);
    r.se = u16(sign | (ex - 1023 + 16383));
    return r;
}

inline f64 x87_to_f64(X87Bits b) {
    int x = b.se & 0x7FFF;
    f64 v;
    if (x == 0x7FFF && (b.m << 1)) {
        u64 bits = u64{0x7FF} << 52 | u64{1} << 51 | ((b.m << 1) >> 12);
        std::memcpy(&v, &bits, 8);
    } else if (x == 0x7FFF) {
        v = __builtin_huge_val();
    } else if (int e2 = (x ? x : 1) - 16383 - 63, drop = -1074 - e2; drop > 11) {
        u64 q = 0;
        if (drop <= 64) {
            u64 rest = drop == 64 ? b.m : b.m & ((u64{1} << drop) - 1), half = u64{1} << (drop - 1);
            q = drop == 64 ? 0 : b.m >> drop;
            q += rest > half || (rest == half && (q & 1));
        }
        v = std::ldexp(f64(q), -1074);
    } else {
        v = std::ldexp(f64(b.m), e2);
    }
    return b.se & 0x8000 ? -v : v;
}

inline X87Bits x87_from_u64(u64 v, bool neg) {
    X87Bits r;
    if (!v) {
        r.se = u16(neg ? 0x8000 : 0);
        return r;
    }
    int lead = __builtin_clzll(v);
    r.m = v << lead;
    r.se = u16((neg ? 0x8000 : 0) | (16383 + 63 - lead));
    return r;
}

namespace Detail {
using Big = Vec<u32>;
inline void big_trim(Big& a) {
    while (!a.empty() && !a.back()) a.pop_back();
}
inline void big_mul_add(Big& a, u32 m, u32 add) {
    u64 c = add;
    for (u32& x : a) {
        u64 v = u64{x} * m + c;
        x = u32(v);
        c = v >> 32;
    }
    if (c) a.push_back(u32(c));
}
inline usize big_bits(const Big& a) {
    if (a.empty()) return 0;
    return (a.size() - 1) * 32 + usize(32 - __builtin_clz(a.back()));
}
inline Big big_shl(const Big& a, usize n) {
    Big r(n / 32, 0);
    u32 s = u32(n % 32), c = 0;
    for (u32 x : a) {
        r.push_back(s ? (x << s) | c : x);
        c = s ? x >> (32 - s) : 0;
    }
    if (c) r.push_back(c);
    big_trim(r);
    return r;
}
inline void big_half(Big& a) {
    for (usize i = 0; i < a.size(); ++i) a[i] = a[i] >> 1 | (i + 1 < a.size() ? a[i + 1] << 31 : 0);
    big_trim(a);
}
inline int big_cmp(const Big& a, const Big& b) {
    if (a.size() != b.size()) return a.size() < b.size() ? -1 : 1;
    for (usize i = a.size(); i-- > 0;)
        if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
    return 0;
}
inline void big_sub(Big& a, const Big& b) {
    i64 borrow = 0;
    for (usize i = 0; i < a.size(); ++i) {
        i64 v = i64(a[i]) - borrow - (i < b.size() ? i64(b[i]) : 0);
        borrow = v < 0;
        a[i] = u32(v + (borrow ? (i64{1} << 32) : 0));
    }
    big_trim(a);
}
}

struct SfBits {
    u64 lo = 0, hi = 0;
};
struct SfFormat {
    int p;
    int emax;
};
inline constexpr SfFormat sf_formats[] = {{64, 16383}, {113, 16383}, {11, 15}, {8, 127}};

inline SfBits sf_round(bool neg, u64 hi, u64 lo, i64 e, bool sticky, const SfFormat& f) {
    if (hi | lo)
        for (; !(hi >> 63); --e) hi = hi << 1 | lo >> 63, lo <<= 1;
    i64 x = hi ? e + 127 + f.emax : 0;
    i64 drop = 128 - f.p + (x < 1 ? 1 - x : 0);
    bool round = false;
    for (; drop > 0 && (hi | lo); --drop) sticky |= round, round = lo & 1, lo = lo >> 1 | hi << 63, hi >>= 1;
    if (drop > 0) sticky |= round, round = false;
    if (round && (sticky || (lo & 1))) hi += !++lo;
    int at = f.p - 1;
    u64 ex = u64(x < 1 ? 0 : x - 1);
    if (at < 64) {
        u64 add = ex << at;
        lo += add, hi += (lo < add) + (at ? ex >> (64 - at) : 0);
    } else {
        hi += ex << (at - 64);
    }
    u64 top = at < 64 ? lo >> at | hi << (64 - at) : hi >> (at - 64), inf = 2 * u64(f.emax) + 1;
    if (top >= inf) {
        hi = at < 64 ? inf >> (64 - at) : inf << (at - 64);
        lo = at < 64 ? inf << at : 0;
    }
    if (f.p == 64) {
        u64 se = lo >> 63 | hi << 1;
        return {se ? lo | u64{1} << 63 : lo, se | u64{neg} << 15};
    }
    if (f.p == 113) return {lo, hi | u64{neg} << 63};
    return {lo | u64{neg} << 15, 0};
}

inline SfBits sf_inf(const SfFormat& f, bool neg = false) { return sf_round(neg, u64{1} << 63, 0, f.emax, false, f); }
inline SfBits sf_from_double(f64 d, const SfFormat& f) {
    X87Bits b = x87_from_double(d);
    bool neg = b.se >> 15;
    if (f.p == 64) return {b.m, b.se};
    if (!b.top_exponent()) return sf_round(neg, b.m, 0, (b.se & 0x7FFF) - 16383 - 127, false, f);
    SfBits r = sf_inf(f, neg);
    u64 frac = b.nan() ? b.m << 1 | u64{1} << 63 : 0;
    (f.p == 113 ? r.hi : r.lo) |= frac >> (f.p == 113 ? 16 : 65 - f.p);
    if (f.p == 113) r.lo |= frac << 48;
    return r;
}

inline bool sf_from_text(StringView s, const SfFormat& f, SfBits* out) {
    using namespace Detail;
    bool hex = s.size() > 2 && s[0] == '0' && (s[1] | 32) == 'x', any = false, dot = false, sticky = false;
    Big num;
    i64 scale = 0, ndig = 0;
    usize i = hex ? 2 : 0;
    for (; i < s.size(); ++i) {
        char c = s[i];
        if (c == '\'') continue;
        if (c == '.') {
            if (dot) return false;
            dot = true;
            continue;
        }
        int v = c >= '0' && c <= '9' ? c - '0' : hex && (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10 : -1;
        if (v < 0) break;
        any = true;
        if (ndig > (hex ? 32 : 12000)) {
            sticky |= v != 0;
            scale += dot ? 0 : hex ? 4 : 1;
            continue;
        }
        if (dot) scale -= hex ? 4 : 1;
        if (num.empty() && !v) continue;
        big_mul_add(num, hex ? 16 : 10, u32(v));
        ++ndig;
    }
    if (!any) return false;
    if (i < s.size() && (s[i] | 32) == (hex ? 'p' : 'e')) {
        ++i;
        bool neg = false;
        if (i < s.size() && (s[i] == '+' || s[i] == '-')) neg = s[i++] == '-';
        i64 x = 0;
        bool digits = false;
        for (; i < s.size() && s[i] >= '0' && s[i] <= '9'; ++i) {
            digits = true;
            if (x < (i64{1} << 40)) x = x * 10 + (s[i] - '0');
        }
        if (!digits) return false;
        scale += neg ? -x : x;
    } else if (hex) {
        return false;
    }
    for (; i < s.size(); ++i)
        if (!std::strchr("lLfF", s[i])) return false;
    if (num.empty() || (!hex && scale + ndig < -5100)) return *out = {}, true;
    if (!hex && scale + ndig > 5000) return *out = sf_inf(f), true;
    Big q;
    i64 e = scale;
    if (hex) {
        q = std::move(num);
    } else {
        Big den{1};
        for (i64 k = 0; k < (scale < 0 ? -scale : scale); ++k) big_mul_add(scale < 0 ? den : num, 10, 0);
        i64 sh = f.p + 3 - (i64(big_bits(num)) - i64(big_bits(den)));
        Big n = sh > 0 ? big_shl(num, usize(sh)) : num;
        Big d = big_shl(den, usize((sh < 0 ? -sh : 0) + f.p + 5));
        for (int bit = f.p + 5; bit >= 0; --bit) {
            if (big_cmp(n, d) >= 0) {
                big_sub(n, d);
                if (q.size() <= usize(bit / 32)) q.resize(usize(bit / 32) + 1, 0);
                q[bit / 32] |= u32{1} << (bit % 32);
            }
            big_half(d);
        }
        sticky |= !n.empty();
        e = -sh;
    }
    usize bits = big_bits(q);
    if (bits > 128) {
        for (usize k = 0; k < bits - 128; ++k) sticky |= q[0] & 1, big_half(q);
        e += i64(bits) - 128;
    }
    q.resize(4, 0);
    *out = sf_round(false, u64{q[3]} << 32 | q[2], u64{q[1]} << 32 | q[0], e, sticky, f);
    return true;
}

inline int x87_cmp(X87Bits a, X87Bits b) {
    if (a.nan() || b.nan()) return 6;
    if (a.zero() && b.zero()) return 0;
    auto key = [](const X87Bits& v) {
        return Pair<int, Pair<u64, u64>>(v.zero() ? 0 : (v.se & 0x8000) ? -1 : 1, {v.se & 0x7FFF, v.m});
    };
    auto ka = key(a), kb = key(b);
    if (ka == kb) return 0;
    bool less = ka.first != kb.first ? ka.first < kb.first : ka.first < 0 ? kb.second < ka.second : ka.second < kb.second;
    return less ? 2 : 1;
}

inline bool x87_fold(char op, X87Bits a, X87Bits b, X87Bits* out) {
    auto normal = [](const X87Bits& v) { return (v.m >> 63) && (v.se & 0x7FFF) != 0 && (v.se & 0x7FFF) != 0x7FFF; };
    auto finite = [&](const X87Bits& v) { return v.zero() || normal(v) || (v.se & 0x7FFF) == 0; };
    if (a.nan() || b.nan()) {
        X87Bits r = a.nan() ? a : b;
        r.m |= u64{3} << 62;
        return *out = r, true;
    }
    auto invalid = [&](u16 sign) { return *out = X87Bits{u64{3} << 62, u16(sign | 0x7FFF)}, true; };
    if (op == '-') b.se ^= 0x8000, op = '+';
    u16 sa = a.se & 0x8000, sb = b.se & 0x8000;
    if (a.inf() || b.inf()) {
        X87Bits r{u64{1} << 63, u16((op == '+' ? (a.inf() ? sa : sb) : sa ^ sb) | 0x7FFF)};
        if (op == '+' && a.inf() && b.inf() && sa != sb) return invalid(0);
        if (op == '*' && (a.zero() || b.zero())) return invalid(sa ^ sb);
        if (op == '/' && a.inf() && b.inf()) return invalid(sa ^ sb);
        if (op == '/' && b.inf()) r = X87Bits{0, u16(sa ^ sb)};
        if ((!a.inf() && !finite(a)) || (!b.inf() && !finite(b))) return false;
        return *out = r, true;
    }
    if (!finite(a) || !finite(b)) return false;
    auto expo = [](X87Bits& v) {
        i64 x = v.se & 0x7FFF;
        if (x || !v.m) return x;
        for (x = 1; !(v.m >> 63); --x) v.m <<= 1;
        return x;
    };
    const X87Bits a0 = a, b0 = b;
    i64 ea = expo(a), eb = expo(b);
    u64 hi = 0, lo = 0;
    bool sticky = false;
    i64 e = 0;
    u16 sign = 0;
    if (op == '*' || op == '/') {
        sign = sa ^ sb;
        if (b.zero() && op == '/') return a.zero() ? invalid(sign) : (*out = X87Bits{u64{1} << 63, u16(sign | 0x7FFF)}, true);
        if (a.zero() || b.zero()) return *out = X87Bits{0, sign}, true;
    }
    if (op == '*') {
        u64 al = a.m & 0xFFFFFFFF, ah = a.m >> 32, bl = b.m & 0xFFFFFFFF, bh = b.m >> 32;
        u64 ll = al * bl, lh = al * bh, hl = ah * bl, hh = ah * bh;
        u64 mid = (ll >> 32) + (lh & 0xFFFFFFFF) + (hl & 0xFFFFFFFF);
        lo = (ll & 0xFFFFFFFF) | (mid << 32);
        hi = hh + (lh >> 32) + (hl >> 32) + (mid >> 32);
        e = ea + eb - 16383 + 1;
        if (!(hi >> 63)) hi = (hi << 1) | (lo >> 63), lo <<= 1, --e;
    } else if (op == '/') {
        u64 r = a.m, q = 0;
        int steps = 64;
        e = ea - eb + 16383;
        if (r >= b.m) r -= b.m, q = 1, steps = 63;
        else --e;
        for (int i = 0; i <= steps; ++i) {
            bool carry = r >> 63;
            r <<= 1;
            bool bit = carry || r >= b.m;
            if (bit) r -= b.m;
            if (i < steps)
                q = (q << 1) | (bit ? 1 : 0);
            else
                lo = bit ? u64{1} << 63 : 0;
        }
        hi = q;
        sticky = r != 0;
    } else {
        if (a.zero()) return *out = b.zero() && sa != sb ? X87Bits{} : b0, true;
        if (b.zero()) return *out = a0, true;
        if (ea < eb || (ea == eb && a.m < b.m)) swap(a, b), swap(ea, eb), swap(sa, sb);
        sign = sa;
        e = ea;
        u64 bh = b.m, bl = 0;
        i64 d = ea - eb;
        if (d >= 128) bh = 0, sticky = true;
        else if (d >= 64) sticky = (bh << (128 - d - 1) << 1) != 0, bl = bh >> (d - 64), bh = 0;
        else if (d > 0) bl = bh << (64 - d), bh >>= d;
        if (sa == sb) {
            hi = a.m + bh, lo = bl;
            if (hi < a.m) {
                sticky = sticky || (lo & 1);
                lo = (lo >> 1) | (hi << 63);
                hi = (hi >> 1) | (u64{1} << 63);
                ++e;
            }
        } else {
            u64 sl = bl + (sticky ? 1 : 0);
            u64 borrow = sl < bl || sl != 0 ? 1 : 0;
            lo = 0 - sl;
            hi = a.m - bh - borrow;
            if (!hi && !lo) return *out = X87Bits{}, true;
            while (!(hi >> 63)) hi = (hi << 1) | (lo >> 63), lo <<= 1, --e;
        }
    }
    if (e <= 0) {
        i64 sh = 1 - e;
        if (sh >= 128) {
            sticky = sticky || hi || lo;
            hi = lo = 0;
        } else if (sh >= 64) {
            sticky = sticky || lo || (sh > 64 && (hi << (128 - sh)) != 0);
            lo = hi >> (sh - 64), hi = 0;
        } else {
            sticky = sticky || (lo << (64 - sh)) != 0;
            lo = (lo >> sh) | (hi << (64 - sh)), hi >>= sh;
        }
        e = 0;
    }
    bool half = lo >> 63;
    sticky = sticky || (lo << 1) != 0;
    if (half && (sticky || (hi & 1)))
        if (++hi == 0) hi = u64{1} << 63, ++e;
    if (e >= 0x7FFF) return *out = X87Bits{u64{1} << 63, u16(sign | 0x7FFF)}, true;
    if (e == 0 && hi >> 63) e = 1;
    *out = X87Bits{hi, u16(sign | e)};
    return true;
}

}
