// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <algorithm>
#include <cstring>

#include "ir/builder.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

struct LaneBytes {
    u8 b[32];
    bool operator==(const LaneBytes& o) const { return std::memcmp(b, o.b, 32) == 0; }
};

class LaneShuffler {
   public:
    static constexpr u8 absent = 0x80;
    static constexpr i64 ymm = vop_l256 | vop_d256 | vop_x256 | vop_y256 | vop_vex;

    LaneShuffler(Function& f, Block* loop, Block* consts)
        : f_(f), vb_(IRBuilder(f).before_terminator(loop)), gb_(IRBuilder(f).before_terminator(consts)) {}

    Inst* constant(const LaneBytes& k) {
        for (auto& [bytes, c] : consts_)
            if (bytes == k) return c;
        f_.local_consts.emplace_back(k.b, k.b + 32);
        Inst* c = gb_.make(Op::VConst, Ty::V256);
        c->imm = -i64(f_.local_consts.size());
        c->mem = Ty::I8;
        consts_.push_back({k, c});
        return c;
    }
    Inst* vop(InitList<Inst*> ops, i64 enc, Ty ty = Ty::V256) {
        Inst* x = vb_.make(Op::VOp, ty, ops);
        x->imm = enc;
        x->mem = Ty::I32;
        return x;
    }
    static constexpr i64 with_imm(i64 enc, int imm) { return enc | vop_has_imm | i64(imm) << vop_imm_shift; }
    static constexpr i64 map1(int op) { return op | 1 << vop_map_shift | ymm; }
    static constexpr i64 map2(int op, int imm) { return with_imm(op | 2 << vop_map_shift | ymm, imm); }

    Inst* either(Inst* x, Inst* y) { return vop({x, y}, 0xEB | ymm); }
    Inst* keep(Inst* x, const LaneBytes& mask) { return vop({x, constant(mask)}, 0xDB | ymm); }
    Inst* lanes(Inst* x, bool x_high, Inst* y, bool y_high) { return vop({x, y}, map2(0x46, int(x_high) | (2 + int(y_high)) << 4)); }

    Inst* in_order(Inst* const* v, usize n, usize j) {
        const usize x = 2 * j, y = x + 1;
        return n == 1 ? v[0] : lanes(v[x % n], x >= n, v[y % n], y >= n);
    }

    static bool identity(const LaneBytes& s) {
        for (int k = 0; k < 32; ++k)
            if (s.b[k] != absent && s.b[k] != (k & 15)) return false;
        return true;
    }
    static bool complete(const LaneBytes& s) {
        return std::find(s.b, s.b + 32, absent) == s.b + 32;
    }
    static LaneBytes chosen(const LaneBytes& s) {
        LaneBytes m;
        for (int k = 0; k < 32; ++k) m.b[k] = s.b[k] == absent ? 0 : 0xFF;
        return m;
    }
    Inst* permute(Inst* x, const LaneBytes& s) {
        if (identity(s)) {
            return complete(s) ? x : keep(x, chosen(s));
        }
        if (int imm = dword_order(s, s, false); imm >= 0)
            return vop({x}, with_imm(0x70 | vop_unary | vop_l256 | vop_d256 | vop_x256 | vop_vex, imm));
        return vop({x, constant(s)}, map1(0x00));
    }
    struct Join {
        enum Kind : u8 { None, Unpack, Shufps, Pack, Blend } kind = None;
        bool flip = false, high = false;
        int width = 0, imm = 0;
        explicit operator bool() const { return kind != None; }
    };
    static Join find_join(const LaneBytes& s, const LaneBytes& t) {
        for (bool flip : {false, true}) {
            const LaneBytes &a = flip ? t : s, &b = flip ? s : t;
            for (int w = 1; w <= 8; w *= 2)
                for (bool high : {false, true})
                    if (interleaves(a, b, w, high)) return {Join::Unpack, flip, high, w, 0};
            if (int imm = dword_order(a, b, true); imm >= 0) return {Join::Shufps, flip, false, 4, imm};
            for (int w = 1; w <= 2; ++w)
                for (bool odd : {false, true})
                    if (halves(a, b, w, odd)) return {Join::Pack, flip, odd, w, 0};
        }
        if (!identity(s) || !identity(t)) return {};
        int m = 0;
        for (int k = 0; k < 32; ++k) {
            bool from_t = t.b[k] != absent;
            if ((s.b[k] == absent) != from_t || (k % 4 && (m >> (k / 4) & 1) != from_t)) return {};
            m |= int(from_t) << (k / 4);
        }
        return {Join::Blend, false, false, 4, m};
    }
    Inst* join(const Join& j, Inst* x, Inst* y) {
        if (j.flip) std::swap(x, y);
        switch (j.kind) {
            case Join::Unpack: return vop({x, y}, unpack_op(j.width, j.high));
            case Join::Shufps: return vop({x, y}, with_imm(0xC6 | 3 << vop_prefix_shift | ymm, j.imm));
            case Join::Pack: return vop({narrowed(x, j.width, j.high), narrowed(y, j.width, j.high)}, pack_op(j.width));
            default: return vop({x, y}, map2(0x02, j.imm));
        }
    }
    static i64 unpack_op(int w, bool hi) {
        int op = w == 1 ? 0x60 : w == 2 ? 0x61 : w == 4 ? 0x62 : 0x6C;
        return (hi ? (w == 8 ? 0x6D : op + 8) : op) | ymm;
    }

   private:
    Function& f_;
    IRBuilder vb_, gb_;
    Vec<Pair<LaneBytes, Inst*>> consts_;

    static i64 pack_op(int w) { return w == 1 ? 0x67 | ymm : map1(0x2B); }
    Inst* narrowed(Inst* x, int w, bool odd) {
        if (odd)
            return vop({x}, with_imm((w == 1 ? 0x71 : 0x72) | vop_ext_form | i64{2} << vop_ext_shift | vop_l256 | vop_d256
                                         | vop_x256 | vop_vex, 8 * w));
        LaneBytes m;
        for (int k = 0; k < 32; ++k) m.b[k] = k & w ? 0 : 0xFF;
        return keep(x, m);
    }
    static bool interleaves(const LaneBytes& a, const LaneBytes& b, int w, bool hi) {
        for (int k = 0; k < 32; ++k) {
            int p = k & 15, e = p / w, from = e / 2 * w + p % w + (hi ? 8 : 0);
            if (a.b[k] != (e & 1 ? absent : from) || b.b[k] != (e & 1 ? from : absent)) return false;
        }
        return true;
    }
    static bool halves(const LaneBytes& a, const LaneBytes& b, int w, bool odd) {
        for (int k = 0; k < 32; ++k) {
            int p = k & 7, from = p / w * 2 * w + p % w + (odd ? w : 0);
            if (a.b[k] != (k & 8 ? absent : from) || b.b[k] != (k & 8 ? from : absent)) return false;
        }
        return true;
    }
    static int dword_order(const LaneBytes& a, const LaneBytes& b, bool split) {
        int imm = 0;
        for (int k = 0; k < 32; ++k) {
            bool high = split && (k & 8);
            const LaneBytes& s = high ? b : a;
            if (split && (high ? a : b).b[k] != absent) return -1;
            int e = (k & 15) / 4, at = s.b[k];
            if (at == absent || at % 4 != k % 4) return -1;
            if (k < 4 || (k < 16 && k % 4 == 0)) imm |= at / 4 << (2 * e);
            if ((imm >> (2 * e) & 3) != at / 4) return -1;
        }
        return imm;
    }
};

class ByteGather {
   public:
    static constexpr int max_parts = 4;
    struct Source {
        i64 step, lo, hi;
    };
    Vec<Source> sources;
    enum class From : u8 { Memory, Constant, Invariant };
    struct Byte {
        From from = From::Constant;
        i16 stream = 0;
        i32 off = 0;
        Inst* value = nullptr;
    };
    struct Part {
        i64 at[2];
        int stream;
        int shared = -1;
        LaneBytes sel;
        bool same_window(const Part& p) const { return stream == p.stream && at[0] == p.at[0] && at[1] == p.at[1]; }
    };
    struct Out {
        i64 at[2];
        Part part[max_parts];
        Inst* invariant = nullptr;
        int stream;
        int parts = 0;
        int invariant_size = 0;
        LaneBytes fixed, invariant_at;
    };
    struct Cost {
        i64 loads = 0, inserts = 0, shuffles = 0, other = 0, stores = 0;
        f64 cycles() const {
            i64 vec = shuffles + other + inserts;
            return max(max(f64(max(shuffles, stores)), f64(vec) / 3), max(f64(loads) / 2, f64(vec + loads - inserts + stores + 3) / 4));
        }
    };
    bool blocks_only = false;
    static i64 floor_to(i64 x, i64 k) { return x - ((x % k) + k) % k; }
    struct Cluster {
        i64 lo, hi, at;
        int stream;
        bool taken = false;
    };
    int cluster(const Byte (&want)[16], Cluster* out) const {
        if (blocks_only) return cluster(want, out, true);
        int n = cluster(want, out, false);
        Cluster blocks[max_parts + 1];
        if (n < 2 || cluster(want, blocks, true) > n) return n;
        return cluster(want, out, true);
    }
    int cluster(const Byte (&want)[16], Cluster* out, bool by_block) const {
        int n = 0;
        bool done[16] = {};
        for (;;) {
            int best = -1;
            for (int k = 0; k < 16; ++k) {
                if (done[k] || want[k].from != From::Memory) continue;
                if (best < 0 || want[k].stream < want[best].stream
                    || (want[k].stream == want[best].stream && want[k].off < want[best].off))
                    best = k;
            }
            if (best < 0) return n;
            if (n == max_parts) return max_parts + 1;
            Cluster& w = out[n++];
            w = {want[best].off, want[best].off, 0, want[best].stream};
            const Source& s = sources[w.stream];
            const i64 block = floor_to(w.lo - s.lo, 16) + s.lo, end = by_block && s.step >= 0 ? block + 16 : w.lo + 16;
            for (int k = 0; k < 16; ++k)
                if (!done[k] && want[k].from == From::Memory && want[k].stream == w.stream && want[k].off < end)
                    done[k] = true, w.hi = max(w.hi, i64(want[k].off));
            w.at = w.hi - 15;
            if (s.step < 0) continue;
            if (!s.step) {
                w.at = max(s.lo, min(w.lo, s.hi - 16));
                continue;
            }
            w.at = block >= w.at ? block : max(floor_to(w.lo - s.lo, max<i64>(s.step, 1)) + s.lo, w.at);
        }
    }
    bool plan_vector(const Byte (&want)[32], Out& o) const {
        Cluster lanes[2][max_parts + 1];
        int n[2];
        Byte half[16];
        for (int l = 0; l < 2; ++l) {
            std::copy(want + 16 * l, want + 16 * l + 16, half);
            n[l] = cluster(half, lanes[l]);
            if (n[l] > max_parts) return false;
        }
        auto add = [&](const Cluster* a, const Cluster* b) {
            if (o.parts == max_parts) return false;
            Part& p = o.part[o.parts++];
            p.stream = a ? a->stream : b->stream;
            p.at[0] = a ? a->at : b->at, p.at[1] = b ? b->at : a->at;
            if (a && b && sources[p.stream].step > 0 && p.at[0] + 16 <= b->lo && p.at[0] + 31 >= b->hi) p.at[1] = p.at[0] + 16;
            for (int k = 0; k < 32; ++k) {
                const Cluster* w = k < 16 ? a : b;
                bool mine = w && want[k].from == From::Memory && want[k].stream == w->stream && want[k].off >= w->lo && want[k].off <= w->hi;
                p.sel.b[k] = mine ? u8(want[k].off - p.at[k / 16]) : LaneShuffler::absent;
            }
            return true;
        };
        for (int k = 0; k < n[0]; ++k) {
            Cluster* mate = nullptr;
            for (int j = 0; j < n[1] && !mate; ++j)
                if (!lanes[1][j].taken && lanes[1][j].stream == lanes[0][k].stream) mate = &lanes[1][j];
            if (mate) mate->taken = true;
            if (!add(&lanes[0][k], mate)) return false;
        }
        for (int j = 0; j < n[1]; ++j)
            if (!lanes[1][j].taken && !add(nullptr, &lanes[1][j])) return false;
        for (int k = 0; k < 32; ++k) {
            const Byte& w = want[k];
            o.fixed.b[k] = w.from == From::Constant ? u8(w.off) : 0;
            o.invariant_at.b[k] = w.from == From::Invariant ? 0xFF : 0;
            if (w.from != From::Invariant) continue;
            if (o.invariant && o.invariant != w.value) return false;
            o.invariant = w.value;
            o.invariant_size = max(o.invariant_size, w.off + 1);
        }
        if (o.invariant) {
            o.invariant_size = int(std::bit_ceil(u32(o.invariant_size)));
            for (int k = 0; k < 32; ++k)
                if (want[k].from == From::Invariant && k % o.invariant_size != want[k].off) return false;
        }
        return true;
    }
    static constexpr i64 never = i64{1} << 40;
    i64 reach(const Out& o) const {
        i64 needed = 0;
        for (int k = 0; k < o.parts; ++k)
            for (i64 at : o.part[k].at) {
                const Source& s = sources[o.part[k].stream];
                const i64 past = s.step >= 0 ? at + 16 - s.hi : s.lo - at, per = std::abs(s.step);
                if (past > 0) needed = max(needed, per ? (past + per - 1) / per + 1 : never);
            }
        return needed;
    }
    void price(Out& o, Cost& cost, Vec<Part>& windows, bool crossed, Vec<Part>* sharing) {
        if (o.parts == 1 && doubled(o)) return void(++cost.loads);
        for (int k = 0; k < o.parts; ++k)
            if (none_of(windows, [&](const Part& w) { return w.same_window(o.part[k]); })) {
                windows.push_back(o.part[k]);
                bool one = o.part[k].at[1] == o.part[k].at[0] + 16;
                cost.loads += one ? 1 : 2, cost.inserts += !one;
            }
        const bool plain = o.fixed == LaneBytes{} && !o.invariant;
        if (LaneShuffler::Join j; o.parts == 2 && plain && (j = LaneShuffler::find_join(o.part[0].sel, o.part[1].sel))) {
            cost.shuffles += j.kind != LaneShuffler::Join::Blend;
            cost.other += j.kind == LaneShuffler::Join::Blend ? 1 : j.kind == LaneShuffler::Join::Pack ? 2 : 0;
        } else if (o.parts == 4 && plain && weave_base(o, nullptr) >= 0) {
            cost.shuffles += crossed ? 2 : 3;
        } else if (LaneBytes sel; blend_order(o, sel)) {
            cost.other += o.parts - 1 + !plain;
            cost.shuffles += !LaneShuffler::identity(sel);
        } else {
            cost.other += o.parts - 1 + !plain;
            for (int k = 0; k < o.parts; ++k) {
                if (LaneShuffler::identity(o.part[k].sel)) cost.other += !LaneShuffler::complete(o.part[k].sel);
                else if (!sharing || o.parts < 3) ++cost.shuffles;
                else cost.shuffles += share(*sharing, o.part[k]), ++cost.other;
            }
        }
    }
    static int blend_order(const Out& o, LaneBytes& sel) {
        if (o.parts < 2) return 0;
        i8 from[8];
        std::memset(from, -1, 8);
        std::memset(sel.b, LaneShuffler::absent, 32);
        for (int j = 0; j < o.parts; ++j)
            for (int k = 0; k < 32; ++k) {
                u8 s = o.part[j].sel.b[k];
                if (s == LaneShuffler::absent) continue;
                i8& f = from[k / 16 * 4 + s / 4];
                if (f >= 0 && f != j) return 0;
                f = i8(j), sel.b[k] = s;
            }
        int masks = 1 << 30;
        for (int d = 0; d < 8; ++d)
            if (from[d] > 0) masks |= 1 << (8 * (from[d] - 1) + d);
        return masks;
    }
    static i64 doubled(const Out& o) {
        const Part& p = o.part[0];
        if (p.at[1] != p.at[0] + 16 || !LaneShuffler::complete(p.sel)) return 0;
        bool low = true, high = true, wide = true;
        for (int k = 0; k < 32; ++k) {
            int at = p.sel.b[k];
            low &= at == (k & 11), high &= at == ((k & 11) | 4), wide &= at == (k & 7);
        }
        constexpr i64 y = vop_unary | vop_l256 | vop_d256 | vop_x256 | vop_vex;
        return low ? 0x12 | i64{2} << vop_prefix_shift | y : high ? 0x16 | i64{2} << vop_prefix_shift | y
            : wide ? 0x12 | i64{1} << vop_prefix_shift | y : 0;
    }

    static bool share(Vec<Part>& shared, Part& w) {
        for (usize j = 0; j < shared.size(); ++j) {
            Part& s = shared[j];
            bool agree = s.same_window(w);
            for (int k = 0; k < 32 && agree; ++k)
                agree = s.sel.b[k] == LaneShuffler::absent || w.sel.b[k] == LaneShuffler::absent || s.sel.b[k] == w.sel.b[k];
            if (!agree) continue;
            for (int k = 0; k < 32; ++k)
                if (w.sel.b[k] != LaneShuffler::absent) s.sel.b[k] = w.sel.b[k];
            return w.shared = int(j), false;
        }
        w.shared = int(shared.size());
        shared.push_back(w);
        return true;
    }

    template <class W>
    Inst* assemble(const Out& o, LaneShuffler& sh, W& window, IRBuilder& gb) {
        LaneBytes zero{};
        Inst* fixed = o.fixed == zero && o.parts ? nullptr : sh.constant(o.fixed);
        if (o.invariant) {
            Inst* k = o.invariant;
            if (k->ty == Ty::I64 && o.invariant_size < 8) k = gb.make(Op::Trunc, Ty::I32, {k});
            if (o.invariant_size < 4) {
                const bool byte = o.invariant_size == 1;
                k = gb.make(Op::And, Ty::I32, {k, gb.entry_const(Ty::I32, byte ? 0xFF : 0xFFFF)});
                k = gb.make(Op::Mul, Ty::I32, {k, gb.entry_const(Ty::I32, byte ? 0x01010101 : 0x00010001)});
            }
            Inst* x = gb.make(Op::Splat, Ty::V256, {k});
            x->mem = k->ty;
            LaneBytes all;
            std::memset(all.b, 0xFF, 32);
            if (!(o.invariant_at == all)) {
                x = gb.make(Op::And, Ty::V256, {x, sh.constant(o.invariant_at)});
                x->mem = Ty::I32;
            }
            if (fixed) x = gb.make(Op::Or, Ty::V256, {x, fixed}), x->mem = Ty::I32;
            fixed = x;
        }
        if (!o.parts) return fixed;
        if (i64 dup = o.parts == 1 ? doubled(o) : 0) return sh.vop({window(o.part[0], true)}, dup);
        Inst* x[max_parts];
        for (int k = 0; k < o.parts; ++k) x[k] = window(o.part[k], false);
        if (o.parts == 1) {
            LaneBytes s = o.part[0].sel;
            bool ones = true;
            for (int k = 0; k < 32; ++k) ones &= s.b[k] != LaneShuffler::absent || o.fixed.b[k] == 0xFF;
            if (ones && LaneShuffler::identity(s)) return fixed ? sh.either(x[0], fixed) : x[0];
        }
        if (o.parts == 2 && !fixed)
            if (auto j = LaneShuffler::find_join(o.part[0].sel, o.part[1].sel)) return sh.join(j, x[0], x[1]);
        if (int at[4], base = o.parts == 4 && !fixed ? weave_base(o, at) : -1; base >= 0) {
            const int w = base & 15;
            const bool outer = base >> 4 & 2, inner = base >> 4 & 1;
            Inst* lo = sh.vop({x[at[0]], x[at[1]]}, LaneShuffler::unpack_op(w, outer));
            Inst* hi = sh.vop({x[at[2]], x[at[3]]}, LaneShuffler::unpack_op(w, outer));
            return sh.vop({lo, hi}, LaneShuffler::unpack_op(2 * w, inner));
        }
        Inst* r = nullptr;
        if (LaneBytes sel; int masks = blend_order(o, sel)) {
            r = x[0];
            for (int k = 1; k < o.parts; ++k)
                r = sh.vop({r, x[k]}, LaneShuffler::map2(0x02, masks >> (8 * (k - 1)) & 255));
            r = sh.permute(r, sel);
            return fixed ? sh.either(r, fixed) : r;
        }
        for (int k = 0; k < o.parts; ++k) {
            const Part& w = o.part[k];
            Inst* p = w.shared < 0 ? sh.permute(x[k], w.sel) : sh.keep(shared_parts[usize(w.shared)], LaneShuffler::chosen(w.sel));
            r = r ? sh.either(r, p) : p;
        }
        return fixed ? sh.either(r, fixed) : r;
    }
    static int weave_base(const Out& o, int* order) {
        for (int w = 1; w <= 4; w *= 2) {
            int at[4] = {-1, -1, -1, -1}, first = -1;
            bool ok = true;
            for (int k = 0; k < 32 && ok; ++k) {
                int p = k & 15, e = p / w;
#if FTLC_CUDA
                ok = any_of(o.part, [&](const Part& q) { return q.sel.b[k] != LaneShuffler::absent; });
#endif
                for (int j = 0; j < 4; ++j) {
                    int s = o.part[j].sel.b[k];
                    if (s == LaneShuffler::absent) continue;
                    if (at[e & 3] < 0) at[e & 3] = j;
                    if (first < 0) first = s;
                    ok &= at[e & 3] == j && s == first + e / 4 * w + p % w;
                }
            }
            if (!ok || first % 4) continue;
            if (order) std::copy(at, at + 4, order);
            return w | first / 4 << 4;
        }
        return -1;
    }
    Vec<Inst*> shared_parts;
};

}
