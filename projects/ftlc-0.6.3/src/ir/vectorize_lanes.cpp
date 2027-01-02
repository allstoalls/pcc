// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/lane_shuffle.h"
#include "ir/loop_driver.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
namespace {

enum class LaneOp : u8 {
    Uniform, Load, Alias, Add, Sub, Mul, And, Or, Xor, Shl, Shr, Sar, ShlV, ShrV, SarV, RotlV, Select,
    Eq, Gt, Le, GtU, LeU, MinS, MaxS, MinU, MaxU, Abs, AbsDiff, AddSat, SubSat, AddSatU, SubSatU, Avg,
    MulHi, MulHiU, MulHiRound, MulHiRoundSat, SQuot, MulHi32, MulHi32U, Quot, Bswap, Bitrev, Popcnt, Clz, Ctz, Member,
    Lookup, Gather,
    FAdd, FSub, FMul, FDiv, FMin, FMax, FSqrt, FAbs, FNeg, FRound, FCmp, FSelect, IntToF, WordToF, LongToF, ULongToF,
    FToInt, FExtend, FNarrow, ToBits, FromBits
};

struct Lane {
    LaneOp op = LaneOp::Uniform;
    u8 w = 0;
    u8 scalar = 4;
    bool fp = false;
    bool partial = false;
#if FTLC_CUDA
    u8 right = 0;
#endif
    bool live = false;
    u8 demand = 0;
    i32 a = -1, b = -1, c = -1;
    i64 imm = 0;
    i64 lo = INT64_MIN, hi = INT64_MAX;
    f64 flo = -__builtin_inf(), fhi = __builtin_inf();
    Inst* src = nullptr;
};

struct LaneAccess {
    Inst* inst;
    Vec<Pair<Inst*, i64>> terms;
    i64 coef = 0, off = 0;
    usize base = 0;
    i32 group = -1;
    Inst* index = nullptr;
    i64 index_coef = 0;
    [[nodiscard]] i64 size() const { return ty_size(inst->mem); }
    [[nodiscard]] const Inst* object() const { return terms.size() == 1 && terms[0].second == 1 ? terms[0].first : nullptr; }
};

struct LaneGroup {
    usize first;
    bool store;
    i64 lo, hi;
    Vec<usize> members;
};

struct LaneParts {
    Inst* p[8] = {};
    int n = 0;
    bool same = false;
    Inst*& operator[](int k) { return p[same ? 0 : k]; }
};

[[nodiscard]] inline int signed_bits(i64 lo, i64 hi) {
    auto bits = [](i64 x) { return std::bit_width(u64(x < 0 ? ~x : x)) + 1; };
    return max(bits(lo), bits(hi));
}
[[nodiscard]] inline int unsigned_bits(i64 lo, i64 hi) { return lo < 0 ? 65 : max(1, std::bit_width(u64(hi))); }
[[nodiscard]] inline int bytes_of_bits(int bits) { return bits <= 8 ? 1 : bits <= 16 ? 2 : bits <= 32 ? 4 : 8; }

class LanesVectorizer : public LoopDriver<LanesVectorizer> {
   public:
    static constexpr const char* facts_name = "mixed-width lanes";
    LanesVectorizer(Function& f, bool narrow, const Module* m) : f_(f), narrow_only_(narrow), m_(m) {}

    bool run_regions() {
        bool changed = false;
        for (usize bi = 0, nb = f_.blocks.size(); bi < nb; ++bi)
            if (Block* l = f_.blocks[bi]; region_latch(l)) changed |= try_region(l->succs[0], l);
        return changed;
    }

    static int candidates(const Function& f) {
        int r = 0;
        for (const Block* b : f.blocks)
            if (b->succs.size() == 2 && (r |= b->succs[0] == b ? b->preds.size() == 2 ? self_candidate(b) : 0
                                                 : region_latch(b) ? 2 : 0) == 3)
                break;
        return r;
    }
    static int self_candidate(const Block* b) {
        if (b->insts.size() > max_nodes || b->lane_rest) return 0;
        bool narrow = false, stores = false, mem = false, products = false;
        usize widths = 0;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Load || i->op == Op::Store) {
                narrow |= ty_size(i->mem) < 4, stores |= i->op == Op::Store, mem = true, widths |= ty_size(i->mem);
                continue;
            }
#if FTLC_CUDA
            if (i->op == Op::Phi ? i->ty != Ty::I32 && i->ty != Ty::I64 && i->ty != Ty::F64
                                 : !is_pure(i->op) && i != b->terminator()) return 0;
#else
            if (i->op == Op::Phi ? i->ty != Ty::I32 && i->ty != Ty::I64 : !is_pure(i->op) && i != b->terminator()) return 0;
#endif
            if (is_vec_ty(i->ty)) return 0;
            products |= i->op == Op::Mul;
        }
        return !mem ? 0 : (!stores && products) || (narrow && stores && !std::has_single_bit(widths)) ? 3 : 2;
    }
    static bool region_latch(const Block* l) {
        if (l->succs.size() != 2 || l->succs[0] == l || l->succs[1] == l || l->terminator()->op != Op::CondBr) return false;
        const Block* h = l->succs[0];
        if (h->preds.size() != 2 || !contains(h->preds, l)) return false;
        const Inst* cmp = l->terminator()->ops[0];
        if (!op_in(cmp->op, op_bit_lo(Op::Slt) | op_bit_lo(Op::Ult), 0) || cmp->ops[0]->op != Op::Add) return false;
        const Inst* iv = cmp->ops[0]->ops[0];
        return iv->op == Op::Phi && iv->block == h && iv->ty == Ty::I64 && h->count_leading(Op::Phi) == 1;
    }

   private:
    friend LoopDriver<LanesVectorizer>;
    static constexpr i64 ymm = vop_l256 | vop_d256 | vop_x256 | vop_y256;
    static constexpr i64 map38 = 1 << vop_map_shift, map3a = 2 << vop_map_shift, ps = 3 << vop_prefix_shift,
                         f3 = 2 << vop_prefix_shift;
    static constexpr usize max_nodes = 160, max_accesses = 12, max_checks = 12;
    static constexpr int max_doubled_ops = 14;

    struct LaneReduction {
        Inst* phi;
        Inst* upd;
        LaneOp op;
        Vec<i32> terms;
        Inst* acc = nullptr;
    };

    Function& f_;
    IRBuilder ib_{f_};
    bool narrow_only_;
    const Module* m_;
    int gathers_ = 0;
    Vec<Lane> lanes_;
    Vec<i32> of_;
    Vec<Pair<const Inst*, i32>> uniform_;
    Vec<LaneAccess> acc_;
    Vec<LaneAccess> tables_;
    Vec<Pair<usize, i32>> stores_;
    Vec<LaneReduction> reds_;
    int min_w_ = 8;
    bool interleaved_ = false;
    CountedLoop c_{};
    Block *g_ = nullptr, *v_ = nullptr;
    Vec<LaneParts> parts_, biased_;
    Vec<Pair<Pair<i64, int>, Inst*>> consts_;
    Vec<Inst*> bases_;
    Vec<Pair<i64, Inst*>> offsets_at_;
    Inst* jv_ = nullptr;
    static constexpr i64 max_record = 32, max_group_span = 128;
    Vec<LaneGroup> groups_;
    ByteGather loads_from_, members_of_;
    Optional<LaneShuffler> shuffler_;
    struct Window {
        int source;
        i64 lo, hi;
        Inst* v;
    };
    Vec<Window> windows_;
    i64 needed_ = 0;
    Block* latch_ = nullptr;
    Vec<Block*> region_;
    ValueMap flat_;
    Block* flat_block_ = nullptr;
    int paths_ = 0;
    bool xmm_ = false, scalar_entered_ = false, entered_below_ = false;
    Block* rest_ = nullptr;
    Inst* rest_j_ = nullptr;
    Vec<Inst*> rest_sums_;
    Vec<int> steps_;
    int vf_ = 0, copy_ = 0, ops_ = 0;

    i32 add(Lane l) {
        lanes_.push_back(l);
        return i32(lanes_.size()) - 1;
    }
    Lane& at(i32 n) { return lanes_[usize(n)]; }
    bool is_const(i32 n) const {
        const Lane& l = lanes_[usize(n)];
        return l.op == LaneOp::Uniform && !l.fp && l.src->is_const();
    }
    bool is_const(i32 n, i64 k) const { return is_const(n) && lanes_[usize(n)].imm == k; }
    bool same(i32 x, i32 y) const { return x == y || (is_const(x) && is_const(y) && lanes_[usize(x)].imm == lanes_[usize(y)].imm); }
    bool fits_u(i32 n, int bits) const { return unsigned_bits(lanes_[usize(n)].lo, lanes_[usize(n)].hi) <= bits; }
    bool fits_s(i32 n, int bits) const { return signed_bits(lanes_[usize(n)].lo, lanes_[usize(n)].hi) <= bits; }
    int value_bits(i32 n) const {
        const Lane& l = lanes_[usize(n)];
        return min(signed_bits(l.lo, l.hi), unsigned_bits(l.lo, l.hi));
    }
    static i64 type_lo(int scalar) { return scalar == 4 ? INT32_MIN : INT64_MIN; }
    static i64 type_hi(int scalar) { return scalar == 4 ? INT32_MAX : INT64_MAX; }
    i32 ranged(LaneOp op, int scalar, i32 a, i32 b, i64 lo, i64 hi, i64 imm = 0, i32 c = -1) {
        Lane l;
        l.op = op, l.scalar = u8(scalar), l.a = a, l.b = b, l.c = c, l.imm = imm, l.lo = lo, l.hi = hi;
        return add(l);
    }
    i32 constant(int scalar, i64 k) {
        for (auto [src, n] : uniform_)
            if (src->is_const() && lanes_[usize(n)].scalar == scalar && lanes_[usize(n)].imm == k) return n;
        Inst* c = f_.new_inst(Op::Const, scalar == 8 ? Ty::I64 : Ty::I32);
        c->imm = k;
        Lane l;
        l.scalar = u8(scalar), l.imm = l.lo = l.hi = k, l.src = c;
        uniform_.push_back({c, add(l)});
        return uniform_.back().second;
    }
    i32 uniform(Inst* x) {
        for (auto [src, n] : uniform_)
            if (src == x) return n;
        Lane l;
        l.src = x;
        if (x->ty == Ty::F32 || x->ty == Ty::F64) {
            l.fp = true;
            l.w = l.scalar = x->ty == Ty::F32 || is_float_exact(x) ? 4 : 8;
            if (x->op == Op::FConst) l.flo = l.fhi = x->fimm;
            if (__builtin_isnan(l.flo)) l.flo = -__builtin_inf(), l.fhi = __builtin_inf();
        } else if (x->ty == Ty::I32 || x->ty == Ty::I64) {
            l.scalar = u8(ty_size(x->ty));
            l.lo = type_lo(l.scalar), l.hi = type_hi(l.scalar);
            if (x->is_const()) l.imm = l.lo = l.hi = x->ty == Ty::I32 ? i64(i32(x->imm)) : x->imm;
            else if (u64 m = known_umax(x); m <= u64(l.hi)) l.lo = 0, l.hi = i64(m);
        } else {
            return -1;
        }
        i32 n = add(l);
        uniform_.push_back({x, n});
        return n;
    }
    i32 value(Inst* x) {
        if (x->is_const() || x->op == Op::FConst || x->block != c_.body) return uniform(x);
        return of_[usize(x->id)];
    }

    i32 low_bits(int scalar, i32 a, int bits, bool sign) {
        if (sign ? fits_s(a, bits) : fits_u(a, bits)) return a;
        i64 hi = sign ? i64((u64{1} << (bits - 1)) - 1) : i64((u64{1} << bits) - 1);
        return ranged(LaneOp::Alias, scalar, a, -1, sign ? -hi - 1 : 0, hi, sign ? -bits : bits);
    }

    i32 arith(LaneOp op, int scalar, i32 a, i32 b) {
        const Lane x = at(a), y = at(b);
        i64 lo = 0, hi = 0;
        bool wraps = false;
        if (op == LaneOp::Add) {
            if (is_const(b, 0)) return a;
            if (is_const(a, 0)) return b;
            wraps = __builtin_add_overflow(x.lo, y.lo, &lo) | __builtin_add_overflow(x.hi, y.hi, &hi);
        } else if (op == LaneOp::Sub) {
            wraps = __builtin_sub_overflow(x.lo, y.hi, &lo) | __builtin_sub_overflow(x.hi, y.lo, &hi);
        } else {
            i64 p[4];
            wraps = __builtin_mul_overflow(x.lo, y.lo, &p[0]) | __builtin_mul_overflow(x.lo, y.hi, &p[1])
                | __builtin_mul_overflow(x.hi, y.lo, &p[2]) | __builtin_mul_overflow(x.hi, y.hi, &p[3]);
            lo = min(min(p[0], p[1]), min(p[2], p[3])), hi = max(max(p[0], p[1]), max(p[2], p[3]));
        }
        if (wraps || lo < type_lo(scalar) || hi > type_hi(scalar)) lo = type_lo(scalar), hi = type_hi(scalar);
        return ranged(op, scalar, a, b, lo, hi);
    }
    i32 bitwise(LaneOp op, int scalar, i32 a, i32 b) {
        if (is_const(a)) std::swap(a, b);
        const Lane x = at(a), y = at(b);
        if (op == LaneOp::And && y.op == LaneOp::Uniform && is_const(b)) {
            if (y.imm == -1) return a;
            if (y.imm > 0 && (y.imm & (y.imm + 1)) == 0 && unsigned_bits(0, x.hi) <= std::bit_width(u64(y.imm)) && x.lo >= 0)
                return a;
            if (y.imm == 0xFF || y.imm == 0xFFFF || (y.imm == 0xFFFFFFFF && scalar == 8))
                return low_bits(scalar, a, std::bit_width(u64(y.imm)), false);
        }
        i64 lo, hi;
        if (op == LaneOp::And && (x.lo >= 0 || y.lo >= 0)) {
            lo = 0, hi = x.lo < 0 ? y.hi : y.lo < 0 ? x.hi : min(x.hi, y.hi);
        } else if (x.lo >= 0 && y.lo >= 0) {
            lo = 0, hi = i64(~u64{0} >> (64 - max(unsigned_bits(0, x.hi), unsigned_bits(0, y.hi))));
        } else {
            int s = max(signed_bits(x.lo, x.hi), signed_bits(y.lo, y.hi));
            hi = i64((u64{1} << (s - 1)) - 1), lo = -hi - 1;
        }
        return ranged(op, scalar, a, b, lo, hi);
    }

    bool is_mask(i32 n) const { return lanes_[usize(n)].lo >= -1 && lanes_[usize(n)].hi == 0; }
    i32 boolean(i32 mask) { return ranged(LaneOp::And, 4, mask, constant(4, 1), 0, 1); }
    i32 mask_of(i32 n) {
        if (n < 0) return -1;
        const Lane l = at(n);
        if (l.op == LaneOp::And && is_const(l.b, 1) && is_mask(l.a)) return l.a;
        return inverted(ranged(LaneOp::Eq, l.scalar, n, constant(l.scalar, 0), -1, 0, equal_bits(n, constant(l.scalar, 0))));
    }
    i32 inverted(i32 m) {
        Lane l = at(m);
        switch (l.op) {
            case LaneOp::Gt: l.op = LaneOp::Le; break;
            case LaneOp::Le: l.op = LaneOp::Gt; break;
            case LaneOp::GtU: l.op = LaneOp::LeU; break;
            case LaneOp::LeU: l.op = LaneOp::GtU; break;
            case LaneOp::FCmp: l.imm = negated_pred(l.imm); break;
            case LaneOp::Xor:
                if (is_const(l.b, -1)) return l.a;
                [[fallthrough]];
            default: return ranged(LaneOp::Xor, l.scalar, m, constant(l.scalar, -1), -1, 0);
        }
        return add(l);
    }
    static i64 negated_pred(i64 p) {
        static constexpr u8 pairs[][2] = {{0x00, 0x04}, {0x01, 0x05}, {0x02, 0x06}, {0x0E, 0x0A}, {0x0D, 0x09}};
        for (auto [x, y] : pairs)
            if (p == x || p == y) return p == x ? y : x;
        return p;
    }

    int equal_bits(i32 a, i32 b) {
        const Lane &x = at(a), &y = at(b);
        u64 span = u64(max(x.hi, y.hi)) - u64(min(x.lo, y.lo));
        return span == 0 ? 1 : std::bit_width(span);
    }
    i32 compare(Op op, int scalar, i32 a, i32 b) {
        if (op == Op::Eq || op == Op::Ne) {
            i32 ma = -1;
            if (is_const(b, 0) && at(a).op == LaneOp::And && is_const(at(a).b, 1) && is_mask(at(a).a)) ma = at(a).a;
            if (ma >= 0) return op == Op::Eq ? inverted(ma) : ma;
            i32 e = ranged(LaneOp::Eq, scalar, a, b, -1, 0, equal_bits(a, b));
            return op == Op::Eq ? e : inverted(e);
        }
        bool uns = op >= Op::Ult;
        bool plain = !uns || (at(a).lo >= 0 && at(b).lo >= 0);
        bool swapped = op == Op::Slt || op == Op::Sge || op == Op::Ult || op == Op::Uge;
        bool not_gt = op == Op::Sle || op == Op::Sge || op == Op::Ule || op == Op::Uge;
        if (plain) {
            if (swapped) std::swap(a, b);
            return ranged(not_gt ? LaneOp::Le : LaneOp::Gt, scalar, a, b, -1, 0);
        }
        int n = 8 * scalar;
        if (is_const(b) && at(b).imm >= 0 && !(swapped && at(b).imm == 0)) {
            i64 k = at(b).imm - (swapped ? 1 : 0);
            for (int bits = 8; bits < n; bits *= 2)
                if (i64 m = i64{1} << bits; k < m && at(a).hi < m && at(a).lo > k - m) n = bits;
            bool le = op == Op::Ult || op == Op::Ule;
            return ranged(le ? LaneOp::LeU : LaneOp::GtU, scalar, a, constant(scalar, k), -1, 0, n);
        }
        if (swapped) std::swap(a, b);
        return ranged(not_gt ? LaneOp::LeU : LaneOp::GtU, scalar, a, b, -1, 0, n);
    }

    i32 extreme(LaneOp op, int scalar, i32 a, i32 b) {
        if (is_const(a)) std::swap(a, b);
        const Lane x = at(a), y = at(b);
        bool mx = op == LaneOp::MaxS || op == LaneOp::MaxU;
        if (op == LaneOp::MinU || op == LaneOp::MaxU) return ranged(op, scalar, a, b, type_lo(scalar), type_hi(scalar));
        if (is_const(b)) {
            if (mx ? y.hi <= x.lo : y.lo >= x.hi) return a;
            if (x.op == LaneOp::MulHiRound && !mx && y.imm == INT16_MAX)
                return ranged(LaneOp::MulHiRoundSat, scalar, x.a, x.b, INT16_MIN, INT16_MAX);
            i32 sum = a;
            i64 bound = 0;
            bool clamped = (x.op == LaneOp::MinS || x.op == LaneOp::MaxS) && x.op != op && is_const(x.b)
                && (mx ? y.imm <= at(x.b).imm : at(x.b).imm <= y.imm);
            if (clamped) sum = x.a, bound = at(x.b).imm;
            if (const Lane s = at(sum); s.op == LaneOp::Add || s.op == LaneOp::Sub) {
                bool sub = s.op == LaneOp::Sub;
                for (int w = max(1, min_w_); w <= 2; ++w) {
                    int bits = 8 * w;
                    if (fits_u(s.a, bits) && fits_u(s.b, bits) && !clamped
                        && (sub ? mx && y.imm == 0 : !mx && y.imm == (i64{1} << bits) - 1))
                        return ranged(sub ? LaneOp::SubSatU : LaneOp::AddSatU, scalar, s.a, s.b, 0, (i64{1} << bits) - 1, w);
                    i64 top = (i64{1} << (bits - 1)) - 1;
                    if (clamped && fits_s(s.a, bits) && fits_s(s.b, bits) && min(bound, y.imm) == -top - 1
                        && max(bound, y.imm) == top)
                        return ranged(sub ? LaneOp::SubSat : LaneOp::AddSat, scalar, s.a, s.b, -top - 1, top, w);
                }
            }
        }
        return ranged(op, scalar, a, b, mx ? max(x.lo, y.lo) : min(x.lo, y.lo), mx ? max(x.hi, y.hi) : min(x.hi, y.hi));
    }
    i32 select(int scalar, i32 m, i32 t, i32 e) {
        Lane c = at(m);
        if (c.op == LaneOp::Xor && is_const(c.b, -1)) m = c.a, c = at(m), std::swap(t, e);
        if (c.op == LaneOp::Le || c.op == LaneOp::LeU) std::swap(t, e);
        bool uns = c.op == LaneOp::GtU || c.op == LaneOp::LeU;
        if ((c.op == LaneOp::Gt || c.op == LaneOp::Le || uns) && !(uns && c.imm < 8 * scalar)) {
            i32 a = c.a, b = c.b;
            auto off_by = [&](i32 x, i32 y, i64 d) {
                if (!is_const(x) || !is_const(y)) return false;
                i64 lhs = at(x).imm, rhs = at(y).imm;
                if (uns && (lhs < 0) != (rhs < 0)) return false;
                return d == 1 ? rhs < INT64_MAX && lhs == rhs + 1 : rhs > INT64_MIN && lhs == rhs - 1;
            };
            if (same(t, a) && (same(e, b) || off_by(e, b, 1))) return extreme(uns ? LaneOp::MaxU : LaneOp::MaxS, scalar, a, e);
            if (same(e, a) && (same(t, b) || off_by(t, b, 1))) return extreme(uns ? LaneOp::MinU : LaneOp::MinS, scalar, a, t);
            if (same(t, b) && off_by(e, a, -1)) return extreme(uns ? LaneOp::MinU : LaneOp::MinS, scalar, b, e);
            if (same(e, b) && off_by(t, a, -1)) return extreme(uns ? LaneOp::MaxU : LaneOp::MaxS, scalar, b, t);
            if (!uns)
                if (i32 r = clamp_arm(scalar, a, b, t, e); r >= 0) return r;
            auto is_sub = [&](i32 n, i32 x, i32 y) { return at(n).op == LaneOp::Sub && same(at(n).a, x) && same(at(n).b, y); };
            auto is_neg = [&](i32 n, i32 x) { return at(n).op == LaneOp::Sub && is_const(at(n).a, 0) && at(n).b == x; };
            if (!uns) {
                i32 x = is_const(b, 0) || is_const(b, -1) ? a : is_const(a, 0) || is_const(a, 1) ? b : -1;
                bool positive = x == a;
                if (x >= 0 && is_neg(positive ? e : t, x) && (positive ? t : e) == x && fits_s(x, 32)) {
#if FTLC_CUDA
                    const int bits = at(positive ? e : t).scalar;
                    bool wraps = bits == 4 && at(x).lo == INT32_MIN;
                    const i64 high = wraps ? INT32_MAX : max(-at(x).lo, at(x).hi);
                    return ranged(LaneOp::Abs, bits, x, -1, wraps ? INT32_MIN : 0, high);
#else
                    bool wraps = scalar == 4 && at(x).lo == INT32_MIN;
                    return ranged(LaneOp::Abs, scalar, x, -1, wraps ? INT32_MIN : 0, wraps ? INT32_MAX : max(-at(x).lo, at(x).hi));
#endif
                }
                for (int w = max(1, min_w_); w <= 2; ++w) {
                    if (!fits_u(a, 8 * w) || !fits_u(b, 8 * w)) continue;
                    if (is_sub(t, a, b) && is_const(e, 0))
                        return ranged(LaneOp::SubSatU, scalar, a, b, 0, (i64{1} << (8 * w)) - 1, w);
                    if (is_sub(t, a, b) && is_sub(e, b, a))
                        return ranged(LaneOp::AbsDiff, scalar, a, b, 0, (i64{1} << (8 * w)) - 1, w);
                }
            }
        }
        if (c.op == LaneOp::Le || c.op == LaneOp::LeU) std::swap(t, e);
        i64 lo = min(at(t).lo, at(e).lo), hi = max(at(t).hi, at(e).hi);
        return ranged(LaneOp::Select, scalar, t, e, lo, hi, 0, m);
    }
    i32 clamp_arm(int scalar, i32 a, i32 b, i32 t, i32 e) {
        auto clamp = [&](i32 n, LaneOp op, i32 x) { return at(n).op == op && at(n).a == x && is_const(at(n).b); };
        bool above = is_const(b);
        if (!above && !is_const(a)) return -1;
        i32 x = above ? a : b, k = is_const(t) ? t : e, n = k == t ? e : t;
        if (!is_const(k)) return -1;
        i64 bound = at(above ? b : a).imm, v = at(k).imm;
        if (v != bound && v != bound + (above ? 1 : -1)) return -1;
        LaneOp inner = (k == t) == above ? LaneOp::MaxS : LaneOp::MinS;
        if (!clamp(n, inner, x)) return -1;
        i64 far = at(at(n).b).imm;
        if (inner == LaneOp::MaxS) return far <= v ? extreme(LaneOp::MinS, scalar, n, k) : -1;
        return far >= v ? extreme(LaneOp::MaxS, scalar, n, k) : -1;
    }
    i32 absolute(i32 x) {
        const Lane l = at(x);
        if (l.op != LaneOp::Abs) return x;
        const Lane s = at(l.a);
        for (int w = max(1, min_w_); w <= 2 && s.op == LaneOp::Sub; ++w)
            if (fits_u(s.a, 8 * w) && fits_u(s.b, 8 * w))
                return ranged(LaneOp::AbsDiff, l.scalar, s.a, s.b, 0, (i64{1} << (8 * w)) - 1, w);
        return x;
    }

    static u64 divisor_of(u64 c, int k, u64 hi) {
        if (c < 2 || k > 64) return 0;
        u128 p = u128{1} << k;
        u64 d = u64((p + c / 2) / c);
        if (d < 3 || u128(c) * d < p) return 0;
        u128 e = u128(c) * d - p;
        return e < p && (e == 0 || u128(hi) <= (p - 1) / e) ? d : 0;
    }
    struct Magic {
        u64 m = 0;
        int shift = 0;
        bool add = false;
    };
    static Magic magic_of(u64 d, int bits, u64 hi) {
        for (int s = 0; s < bits; ++s) {
            u128 p = u128{1} << (bits + s);
            u128 m = (p + d - 1) / d;
            if (m >> bits) break;
            u128 e = m * d - p;
            if (e == 0 || u128(hi) <= (p - 1) / e) return {u64(m), s, false};
        }
        if (bits != 32) return {};
        int s = std::bit_width(d - 1);
        u128 p = u128{1} << (32 + s);
        return {u64((p + d - 1) / d - (u128{1} << 32)), s - 1, true};
    }
    i32 quotient(int scalar, i32 x, u64 d) {
        if (min_w_ > 4 || !fits_u(x, 32)) return -1;
        return ranged(LaneOp::Quot, scalar, x, -1, at(x).lo / i64(d), at(x).hi / i64(d), i64(d));
    }

    static int signed_magic(i64 d, i64* m) {
        for (int s = 0; s < 15; ++s) {
            const i64 p = i64{1} << (16 + s), c = (p + d - 1) / d, e = c * d - p;
            if (c > INT16_MAX) return -1;
            if (e > 0 && e * 32768 < p) return *m = c, s;
        }
        return -1;
    }
    i32 signed_quotient(int scalar, i32 p, i32 q) {
        if (scalar != 4 || min_w_ > 2) return -1;
        if (at(p).op == LaneOp::Shr && at(p).imm == 31) std::swap(p, q);
        const Lane sign = at(q);
        if (sign.op != LaneOp::Shr || sign.imm != 31 || !fits_s(sign.a, 16)) return -1;
        const i32 x = sign.a;
        int s = 0;
        if (at(p).op == LaneOp::Sar) s = i32(at(p).imm), p = at(p).a;
        i64 c = 0;
        if (at(p).op == LaneOp::Add && (at(p).a == x || at(p).b == x)) c = i64{1} << 32, p = at(p).a == x ? at(p).b : at(p).a;
        const Lane h = at(p);
        if (h.op != LaneOp::MulHi32 || h.a != x || !is_const(h.b)) return -1;
        c += at(h.b).imm;
        const u64 d = c > 0 ? divisor_of(u64(c), 32 + s, 32768) : 0;
        i64 m;
        if (!d || d > INT16_MAX || std::has_single_bit(d) || signed_magic(i64(d), &m) < 0) return -1;
        return ranged(LaneOp::SQuot, scalar, x, -1, at(x).lo / i64(d), at(x).hi / i64(d), i64(d));
    }

    i32 shift(LaneOp op, int scalar, i32 a, int k) {
        if (k == 0) return a;
        const Lane x = at(a);
        const int bits = 8 * scalar;
        if (op == LaneOp::Shl) {
            i64 lo, hi;
            if (k > 62 || __builtin_mul_overflow(x.lo, i64{1} << k, &lo) || __builtin_mul_overflow(x.hi, i64{1} << k, &hi)
                || lo < type_lo(scalar) || hi > type_hi(scalar))
                lo = type_lo(scalar), hi = type_hi(scalar);
            return ranged(op, scalar, a, -1, lo, hi, k);
        }
        if (x.lo >= 0) op = LaneOp::Shr;
        if (x.op == LaneOp::Mul && x.lo >= 0 && is_const(x.b) && at(x.b).imm > 0 && at(x.a).lo >= 0)
            if (u64 d = divisor_of(u64(at(x.b).imm), k, u64(at(x.a).hi)))
                if (i32 q = quotient(scalar, x.a, d); q >= 0) return q;
#if FTLC_CUDA
        const bool widened = x.scalar < scalar && x.lo < 0;
        if (x.op == LaneOp::Mul && scalar == 8 && !widened && k >= 32 && min_w_ <= 4) {
#else
        if (x.op == LaneOp::Mul && scalar == 8 && k >= 32 && min_w_ <= 4) {
#endif
            bool u = fits_u(x.a, 32) && fits_u(x.b, 32), s = fits_s(x.a, 32) && fits_s(x.b, 32);
            if ((u && op == LaneOp::Shr) || (s && (op == LaneOp::Sar || x.lo >= 0))) {
                i64 top = u && !s ? i64((u128(u64(at(x.a).hi)) * u64(at(x.b).hi)) >> 32) : x.hi >> 32;
                i32 h = ranged(u && !s ? LaneOp::MulHi32U : LaneOp::MulHi32, scalar, x.a, x.b, u && !s ? 0 : x.lo >> 32, top);
                return k == 32 ? h : shift(op, scalar, h, k - 32);
            }
        }
        if (min_w_ <= 2 && x.op == LaneOp::Mul && k >= 16) {
            bool s = fits_s(x.a, 16) && fits_s(x.b, 16), u = fits_u(x.a, 16) && fits_u(x.b, 16);
#if FTLC_CUDA
            if (u && op == LaneOp::Shr && !s && !widened) {
#else
            if (u && op == LaneOp::Shr && !s) {
#endif
                i64 top = i64((u64(at(x.a).hi) * u64(at(x.b).hi)) >> 16);
                i32 h = ranged(LaneOp::MulHiU, scalar, x.a, x.b, 0, top);
                return shift(op, scalar, h, k - 16);
            }
            if (s && (op == LaneOp::Sar || x.lo >= 0))
                return shift(op, scalar, ranged(LaneOp::MulHi, scalar, x.a, x.b, x.lo >> 16, x.hi >> 16), k - 16);
        }
        if (x.op == LaneOp::Add) {
            const Lane l = at(x.a), r = at(x.b);
            if (k == 15 && min_w_ <= 2 && op == LaneOp::Sar && is_const(x.b, 0x4000) && l.op == LaneOp::Mul && fits_s(l.a, 16)
                && fits_s(l.b, 16))
                return ranged(LaneOp::MulHiRound, scalar, l.a, l.b, x.lo >> 15, x.hi >> 15);
            if (k == 1) {
                i32 p = -1, q = -1;
                if (is_const(x.b, 1) && l.op == LaneOp::Add) p = l.a, q = l.b;
                else if (l.op == LaneOp::Add && is_const(l.b, 1)) p = l.a, q = x.b;
                else if (r.op == LaneOp::Add && is_const(r.b, 1)) p = x.a, q = r.a;
                for (int w = max(1, min_w_); p >= 0 && w <= 2; ++w)
                    if (fits_u(p, 8 * w) && fits_u(q, 8 * w))
                        return ranged(LaneOp::Avg, scalar, p, q, x.lo >> 1, x.hi >> 1, w);
            }
        }
        if (op == LaneOp::Shr && x.lo < 0) {
            u64 top = (bits == 32 ? 0xFFFFFFFFull : ~u64{0}) >> k;
            return ranged(op, scalar, a, -1, 0, i64(top), k);
        }
        return ranged(op, scalar, a, -1, x.lo >> k, x.hi >> k, k);
    }

    i32 bit_test(const Inst* i) {
        const Inst* n = i->ops[0];
        if (!i->ops[1]->is_const(0) || n->op != Op::And || !n->ops[1]->is_const(1) || n->ops[0]->op != Op::Shr) return -1;
        const Inst *set = n->ops[0]->ops[0], *s = n->ops[0]->ops[1];
        if (!set->is_const() || set->ty != Ty::I64 || set->imm < 0 || s->op != Op::Select || !s->ops[2]->is_const(63)) return -1;
        const Inst *lt = s->ops[0], *z = s->ops[1];
        if (lt->op != Op::Ult || lt->ops[0] != z || !lt->ops[1]->is_const(64)) return -1;
        if (z->op == Op::ZExt) z = z->ops[0];
        i64 off = 0;
        if (z->op == Op::Add && z->ops[1]->is_const()) off = z->ops[1]->imm, z = z->ops[0];
        i32 x = z->block == c_.body ? of_[usize(z->id)] : -1;
        if (x < 0 || !fits_u(x, 8) || off > 0 || off < -192 || min_w_ != 1) return -1;
        return ranged(LaneOp::Member, 4, x, -1, -1, 0, set->imm, i32(-off));
    }

    i32 fnode(LaneOp op, int w, i32 a, i32 b = -1, i64 imm = 0) {
        Lane l;
        l.op = op, l.fp = true, l.w = l.scalar = u8(w), l.a = a, l.b = b, l.imm = imm;
        auto r32 = [&](f64 v) { return w == 4 ? f64(f32(v)) : v; };
        if (a >= 0 && at(a).fp) {
            const Lane &x = at(a), &y = at(b >= 0 ? b : a);
            if (op == LaneOp::FAdd) l.flo = r32(x.flo + y.flo), l.fhi = r32(x.fhi + y.fhi);
            if (op == LaneOp::FRound) l.flo = std::floor(x.flo), l.fhi = std::ceil(x.fhi);
            if (op == LaneOp::FMin && (x.flo == x.fhi || y.flo == y.fhi)) l.flo = min(x.flo, y.flo), l.fhi = min(x.fhi, y.fhi);
            if (op == LaneOp::FMax && (x.flo == x.fhi || y.flo == y.fhi)) l.flo = max(x.flo, y.flo), l.fhi = max(x.fhi, y.fhi);
            if (!(l.flo <= l.fhi)) l.flo = -__builtin_inf(), l.fhi = __builtin_inf();
        }
        return add(l);
    }
    bool single(i32 n) const { return lanes_[usize(n)].w == 4; }
    i32 to_float(i32 x) {
        const Lane l = at(x);
        if (l.w == 4) return x;
        if (l.op >= LaneOp::FAdd && l.op <= LaneOp::FDiv && single(l.a) && single(l.b)) return fnode(l.op, 4, l.a, l.b);
        if (l.op == LaneOp::FSqrt && single(l.a)) return fnode(l.op, 4, l.a);
        if (l.op == LaneOp::IntToF) return fnode(l.op, 4, l.a);
        return fnode(LaneOp::FNarrow, 4, x);
    }
    i32 int_to_float(Ty ty, i32 a, bool uns) {
        int w = ty == Ty::F32 ? 4 : 8;
        const bool huge = uns && at(a).lo < 0;
        if (huge && w == 4) return -1;
        if (!huge && fits_s(a, 32)) return min_w_ <= 4 ? fnode(LaneOp::IntToF, w, a) : -1;
        if (rounding_math) return -1;
        if (fits_u(a, 32) && w == 4) return fnode(LaneOp::WordToF, 4, a);
        if (w == 4) return -1;
        return fnode(uns && at(a).lo < 0 ? LaneOp::ULongToF : LaneOp::LongToF, 8, a);
    }

    bool holds_table(const LaneAccess& x) const {
        const Inst* p = x.object();
        if (!m_ || x.off < 0 || (p->op != Op::GlobalAddr && p->op != Op::StrAddr)) return false;
        if (p->op == Op::StrAddr) return x.off + 16 <= i64(m_->strings[usize(p->imm)].size()) + 1;
        if (p->imm < 0) return x.off + 16 <= i64(f_.local_consts[usize(-1 - p->imm)].size());
        return !m_->globals[usize(p->imm)].tls && x.off + 16 <= i64(m_->globals[usize(p->imm)].size);
    }
    bool unwritten(const LaneAccess& x) const {
        const Inst* p = x.object();
        if (p->op == Op::StrAddr) return true;
        if (m_ && p->op == Op::GlobalAddr) {
            if (p->imm < 0) return true;
            usize g = usize(p->imm);
            if (m_->globals[g].readonly || (g < m_->written_globals.size() && !m_->written_globals[g])) return true;
        }
        return none_of(acc_, [&](const LaneAccess& s) {
            return s.inst->op == Op::Store && !(s.object() && distinct_objects(f_, s.object(), p));
        });
    }
    i32 lookup(const LaneAccess& x) {
        Inst* i = x.inst;
        i32 n = x.index->block == c_.body ? of_[usize(x.index->id)] : -1;
        if (n < 0 || at(n).fp || !unwritten(x)) return -1;
        Lane l;
        l.src = i, l.a = n, l.imm = &x - tables_.data(), l.scalar = u8(ty_size(i->ty));
        if (i->mem == Ty::I8 && min_w_ == 1 && at(n).lo >= 0 && at(n).hi < 16 && holds_table(x)) {
            l.op = LaneOp::Lookup, l.w = 1;
            l.lo = i->mem_signed ? -128 : 0, l.hi = i->mem_signed ? 127 : 255;
            return add(l);
        }
        if (x.size() != 4 || min_w_ > 4 || !fits_s(n, 32)) return -1;
        l.op = LaneOp::Gather, l.w = 4, l.fp = i->mem == Ty::F32;
        if (!l.fp) l.lo = i->ty == Ty::I32 || i->mem_signed ? INT32_MIN : 0, l.hi = l.lo ? INT32_MAX : i64{0xFFFFFFFF};
        ++gathers_;
        return add(l);
    }

    i32 reversal_step(int scalar, i32 p, i32 q) {
        const u64 all = scalar == 8 ? ~u64{0} : 0xFFFFFFFFu;
        for (int turn = 0; turn < 2; ++turn, std::swap(p, q)) {
            i32 down = -1, up = -1;
            i64 k = 0;
            u64 low_mask = 0;
            auto masked = [&](i32 n, u64* mask) {
                const Lane& l = at(n);
                if (l.op == LaneOp::And && is_const(l.b)) return *mask = u64(at(l.b).imm) & all, l.a;
                return *mask = all, n;
            };
            u64 m0, m1, m2;
            i32 s = masked(p, &m0);
            if ((at(s).op != LaneOp::Shr && at(s).op != LaneOp::Sar)) continue;
            down = masked(at(s).a, &m1), k = at(s).imm;
            if (k != 1 && k != 2 && k != 4) continue;
#if FTLC_CUDA
            const bool sign = at(s).op == LaneOp::Sar;
            low_mask = m0 & (sign ? u64((scalar == 4 ? i64(i32(m1)) : i64(m1)) >> k) & all : m1 >> k);
#else
            low_mask = m0 & (m1 >> k);
#endif
            i32 t = masked(q, &m0);
            if (at(t).op != LaneOp::Shl || at(t).imm != k) continue;
            up = masked(at(t).a, &m2);
            const u64 want = (k == 1 ? 0x5555555555555555 : k == 2 ? 0x3333333333333333 : 0x0F0F0F0F0F0F0F0F) & all;
            if (up != down) continue;
#if FTLC_CUDA
            auto widened = [&](i32 n) { return at(n).scalar < scalar && (at(n).lo < 0 || at(up).lo < 0); };
            if (widened(s) || widened(t)) continue;
#endif
            const u64 value = at(up).lo >= 0 ? u64(at(up).hi) : all;
            const u64 seen = value ? ~u64{0} >> std::countl_zero(value) : 0;
#if FTLC_CUDA
            if ((low_mask ^ want) & (sign ? all : seen >> k) || ((m2 & (m0 >> k)) ^ want) & seen) continue;
#else
            if ((low_mask ^ want) & (seen >> k) || ((m2 & (m0 >> k)) ^ want) & seen) continue;
#endif
            i64 steps = k, from = up;
#if FTLC_CUDA
            if (const Lane& l = at(up); l.op == LaneOp::Or && l.imm && !(l.imm & 7 & k) && !widened(up)) {
                steps |= l.imm & 7;
                from = l.imm >> 8;
            }
#else
            if (const Lane& l = at(up); l.op == LaneOp::Or && l.imm && !(l.imm & 7 & k)) steps |= l.imm & 7, from = l.imm >> 8;
#endif
            if (steps == 7) {
                int bits = (unsigned_bits(at(i32(from)).lo, at(i32(from)).hi) + 7) & ~7;
                bool whole = bits >= 8 * scalar;
                return ranged(LaneOp::Bitrev, scalar, i32(from), -1, whole ? type_lo(scalar) : 0,
                              whole ? type_hi(scalar) : (i64{1} << bits) - 1);
            }
            i32 n = bitwise(LaneOp::Or, scalar, p, q);
            if (at(n).op == LaneOp::Or) at(n).imm = steps | from << 8;
            return n;
        }
        return -1;
    }

    i32 build(Inst* i) {
        if (i->op == Op::Load) {
            for (const LaneAccess& x : tables_)
                if (x.inst == i) return lookup(x);
            Lane l;
            l.op = LaneOp::Load, l.src = i, l.w = u8(ty_size(i->mem)), l.scalar = u8(ty_size(i->ty));
            for (const LaneAccess& x : acc_)
                if (x.inst == i) l.imm = &x - acc_.data();
            if (i->mem == Ty::F32 || i->mem == Ty::F64) {
                l.fp = true;
                return add(l);
            }
            int bits = 8 * l.w;
            if (bits == 64 || (bits == 32 && (i->ty == Ty::I32 || i->mem_signed))) l.lo = type_lo(l.w), l.hi = type_hi(l.w);
            else if (i->mem_signed) l.hi = (i64{1} << (bits - 1)) - 1, l.lo = -l.hi - 1;
            else l.lo = 0, l.hi = (i64{1} << bits) - 1;
            return add(l);
        }
        i32 o[3] = {-1, -1, -1};
        if (i->ops.size() > 3 || i->ops.empty()) return -1;
        if (i->op == Op::Ne)
            if (i32 m = bit_test(i); m >= 0) return boolean(m);
        for (usize k = 0; k < i->ops.size(); ++k)
            if ((o[k] = value(i->ops[k])) < 0) return -1;
        const int scalar = i->ty == Ty::I64 ? 8 : 4;
        const bool narrow_int = i->ty == Ty::I32 || i->ty == Ty::I64;
        auto count = [&] { return is_const(o[1]) ? int(at(o[1]).imm & (8 * scalar - 1)) : -1; };
        auto count_lane = [&] {
            i32 n = o[1];
            return at(n).lo >= 0 && at(n).hi < 8 * scalar ? n : bitwise(LaneOp::And, at(n).scalar, n, constant(at(n).scalar, 8 * scalar - 1));
        };
        if (is_int_compare(i->op)) return boolean(compare(i->op, i32(ty_size(i->ops[0]->ty)), o[0], o[1]));
        if (is_fcompare(i->op)) {
            static constexpr u8 pred[] = {0x00, 0x04, 0x01, 0x02, 0x0E, 0x0D};
            i32 m = ranged(LaneOp::FCmp, 4, o[0], o[1], -1, 0, pred[int(i->op) - int(Op::FEq)]);
            at(m).w = single(o[0]) && single(o[1]) ? 4 : 8;
            return boolean(m);
        }
        auto both = [&] { return single(o[0]) && single(o[1]) ? 4 : 8; };
        switch (i->op) {
            case Op::Add:
                if (i32 n = signed_quotient(scalar, o[0], o[1]); n >= 0) return n;
                return narrow_int ? arith(LaneOp::Add, scalar, o[0], o[1]) : -1;
            case Op::Sub: return narrow_int ? arith(LaneOp::Sub, scalar, o[0], o[1]) : -1;
            case Op::Mul: return arith(LaneOp::Mul, scalar, o[0], o[1]);
            case Op::Neg: return arith(LaneOp::Sub, scalar, constant(scalar, 0), o[0]);
            case Op::Not: return bitwise(LaneOp::Xor, scalar, o[0], constant(scalar, -1));
            case Op::And:
            case Op::Or:
            case Op::Xor: {
                LaneOp op = i->op == Op::And ? LaneOp::And : i->op == Op::Or ? LaneOp::Or : LaneOp::Xor;
                auto bare = [&](i32 n) { return at(n).op == LaneOp::And && is_const(at(n).b, 1) && is_mask(at(n).a) ? at(n).a : -1; };
                i32 ma = bare(o[0]), mb = bare(o[1]);
                if (ma >= 0 && mb >= 0) return boolean(ranged(op, 4, ma, mb, -1, 0));
                if (op == LaneOp::Xor && ma >= 0 && is_const(o[1], 1)) return boolean(inverted(ma));
                if (op == LaneOp::Or)
                    if (i32 n = reversal_step(scalar, o[0], o[1]); n >= 0) return n;
                return bitwise(op, scalar, o[0], o[1]);
            }
            case Op::Shl:
            case Op::Shr:
            case Op::Sar: {
                LaneOp op = i->op == Op::Shl ? LaneOp::Shl : i->op == Op::Shr ? LaneOp::Shr : LaneOp::Sar;
                if (int k = count(); k >= 0) return shift(op, scalar, o[0], k);
                if (i->op == Op::Sar && at(o[0]).lo >= 0) op = LaneOp::Shr;
                if (min_w_ > scalar || (op == LaneOp::Sar && scalar == 8)) return -1;
                i64 lo = type_lo(scalar), hi = type_hi(scalar);
                if (op == LaneOp::Sar) lo = min<i64>(at(o[0]).lo, 0), hi = max<i64>(at(o[0]).hi, 0);
                if (op == LaneOp::Shr && at(o[0]).lo >= 0) lo = 0, hi = at(o[0]).hi;
                op = op == LaneOp::Shl ? LaneOp::ShlV : op == LaneOp::Shr ? LaneOp::ShrV : LaneOp::SarV;
                return ranged(op, scalar, o[0], count_lane(), lo, hi);
            }
            case Op::Rotl:
                if (scalar == 4 && min_w_ > 4) return -1;
                if (int k = count(); k > 0) {
                    return ranged(LaneOp::Or, scalar, shift(LaneOp::Shl, scalar, o[0], k),
                                  shift(LaneOp::Shr, scalar, o[0], 8 * scalar - k), type_lo(scalar), type_hi(scalar));
                }
                if (count() == 0) return o[0];
                return ranged(LaneOp::RotlV, scalar, o[0], count_lane(), type_lo(scalar), type_hi(scalar));
            case Op::MulHU:
                if (scalar == 8 && is_const(o[1]) && at(o[0]).lo >= 0 && fits_u(o[0], 32))
                    if (u64 d = divisor_of(u64(at(o[1]).imm), 64, u64(at(o[0]).hi))) return quotient(8, o[0], d);
                return -1;
            case Op::SExt: return o[0];
            case Op::ZExt: return low_bits(8, o[0], 32, false);
            case Op::Trunc: return i->ty == Ty::I32 ? low_bits(4, o[0], 32, true) : -1;
            case Op::SExt8: return low_bits(scalar, o[0], 8, true);
            case Op::ZExt8: return low_bits(scalar, o[0], 8, false);
            case Op::SExt16: return low_bits(scalar, o[0], 16, true);
            case Op::ZExt16: return low_bits(scalar, o[0], 16, false);
            case Op::Select: {
                i32 m = mask_of(o[0]);
                if (at(o[1]).fp) {
                    i32 n = fnode(LaneOp::FSelect, single(o[1]) && single(o[2]) ? 4 : 8, o[1], o[2]);
                    at(n).c = m, at(n).flo = min(at(o[1]).flo, at(o[2]).flo), at(n).fhi = max(at(o[1]).fhi, at(o[2]).fhi);
                    return n;
                }
                return absolute(select(scalar, m, o[1], o[2]));
            }
            case Op::Bswap: return min_w_ <= scalar ? ranged(LaneOp::Bswap, scalar, o[0], -1, type_lo(scalar), type_hi(scalar)) : -1;
#if FTLC_CUDA
            case Op::Popcnt:
                if (min_w_ > scalar && at(o[0]).lo < 0) return -1;
                return ranged(LaneOp::Popcnt, scalar, o[0], -1, 0,
                              min(8 * scalar, unsigned_bits(at(o[0]).lo, at(o[0]).hi)));
#else
            case Op::Popcnt: return ranged(LaneOp::Popcnt, scalar, o[0], -1, 0, min(8 * scalar, unsigned_bits(at(o[0]).lo, at(o[0]).hi)));
#endif
            case Op::Clz:
            case Op::Ctz:
                if (min_w_ > scalar || (scalar != 4 && !has_lzcnt())) return -1;
                return ranged(i->op == Op::Clz ? LaneOp::Clz : LaneOp::Ctz, scalar, o[0], -1, 0, 8 * scalar);
            case Op::FAdd: return fnode(LaneOp::FAdd, i->ty == Ty::F32 ? 4 : 8, o[0], o[1]);
            case Op::FSub: return fnode(LaneOp::FSub, i->ty == Ty::F32 ? 4 : 8, o[0], o[1]);
            case Op::FMul: return fnode(LaneOp::FMul, i->ty == Ty::F32 ? 4 : 8, o[0], o[1]);
            case Op::FDiv: return fnode(LaneOp::FDiv, i->ty == Ty::F32 ? 4 : 8, o[0], o[1]);
            case Op::FSqrt: return fnode(LaneOp::FSqrt, i->ty == Ty::F32 ? 4 : 8, o[0]);
            case Op::FMin: return fnode(LaneOp::FMin, both(), o[0], o[1]);
            case Op::FMax: return fnode(LaneOp::FMax, both(), o[0], o[1]);
            case Op::FAbs: return i->ops.size() == 1 ? fnode(LaneOp::FAbs, at(o[0]).w, o[0]) : -1;
            case Op::FNeg: return fnode(LaneOp::FNeg, at(o[0]).w, o[0]);
            case Op::FRound: return fnode(LaneOp::FRound, at(o[0]).w, o[0], -1, i->imm);
            case Op::FRound32:
            case Op::FTrunc: return to_float(o[0]);
            case Op::FExt: return o[0];
            case Op::SIToF:
            case Op::UIToF: return int_to_float(i->ty, o[0], i->op == Op::UIToF);
            case Op::FToSI: {
                const Lane x = at(o[0]);
                if (i->ty != Ty::I32 && !(i->ty == Ty::I64 && x.flo >= -0x1p31 && x.fhi < 0x1p31)) return -1;
                i32 n = ranged(LaneOp::FToInt, scalar, o[0], -1, type_lo(scalar), type_hi(scalar));
                at(n).imm = x.flo >= 0 && x.fhi < 65536;
                return n;
            }
            case Op::Bitcast: {
                bool to_int = narrow_int;
                int w = i32(ty_size(i->ty));
                if (to_int) {
                    if (at(o[0]).w != w) return -1;
                    i32 n = ranged(LaneOp::ToBits, w, o[0], -1, type_lo(w), type_hi(w));
                    at(n).w = u8(w);
                    return n;
                }
                return w == 4 || w == 8 ? fnode(LaneOp::FromBits, w, o[0]) : -1;
            }
            default: return -1;
        }
    }

    bool linear(LaneAccess& x, Inst* a, i64 k, int depth) const {
        if (a == c_.iv) return x.coef += k, true;
        if (a->is_const()) return x.off += k * a->imm, true;
        if (a->ty != Ty::I64 || depth > 8) return false;
        if (a->block != c_.body) {
            auto [root, off] = base_offset(a);
            x.off += k * off;
            if (root->is_const()) return x.off += k * root->imm, true;
            for (auto& [t, n] : x.terms)
                if (t == root) return n += k, true;
            x.terms.push_back({root, k});
            return true;
        }
        switch (a->op) {
            case Op::Add: return linear(x, a->ops[0], k, depth + 1) && linear(x, a->ops[1], k, depth + 1);
            case Op::Sub: return linear(x, a->ops[0], k, depth + 1) && linear(x, a->ops[1], -k, depth + 1);
            case Op::Shl:
                return a->ops[1]->is_const() && u64(a->ops[1]->imm) < 16 && linear(x, a->ops[0], k << a->ops[1]->imm, depth + 1);
            case Op::Mul:
                return a->ops[1]->is_const() && a->ops[1]->imm > 0 && a->ops[1]->imm < 65536
                    && linear(x, a->ops[0], k * a->ops[1]->imm, depth + 1);
            default: return !x.index && k > 0 ? (x.index = a, x.index_coef = k, true) : false;
        }
    }
    bool take_access(Inst* i) {
        if (acc_.size() == max_accesses) return false;
        LaneAccess x{i, {}};
        if (i->mem == Ty::None || is_vec_ty(i->mem) || !linear(x, i->ops[0], 1, 0)) return false;
        if (x.index) {
            if (i->op != Op::Load || x.coef || !x.object() || x.index_coef != x.size()) return false;
            tables_.push_back(std::move(x));
            return true;
        }
        const i64 stride = x.coef < 0 ? -x.coef : x.coef;
        if (stride < x.size() || stride > max_record) return false;
        std::ranges::sort(x.terms, [](const auto& p, const auto& q) { return p.first->id < q.first->id; });
        x.base = acc_.size();
        for (usize k = 0; k < acc_.size(); ++k)
            if (acc_[k].terms == x.terms) {
                x.base = acc_[k].base;
                break;
            }
        min_w_ = min(min_w_, i32(x.size()));
        acc_.push_back(std::move(x));
        return stride == acc_.back().size() || join_group(acc_.size() - 1);
    }
    bool join_group(usize k) {
        LaneAccess& x = acc_[k];
        if (x.size() < 4 && std::abs(x.coef) > 4 * x.size()) return false;
        const bool store = x.inst->op == Op::Store;
        const i64 end = x.off + x.size();
        for (LaneGroup& g : groups_) {
            const LaneAccess& f = acc_[g.first];
            if (g.store != store || f.base != x.base || f.coef != x.coef) continue;
            g.lo = min(g.lo, x.off), g.hi = max(g.hi, end);
            g.members.push_back(k);
            x.group = f.group;
            return g.hi - g.lo <= max_group_span;
        }
        x.group = i32(groups_.size());
        groups_.push_back({k, store, x.off, end, {k}});
        return !store || x.coef > 0;
    }
    bool store_groups_full() const {
        for (const LaneGroup& g : groups_) {
            if (!g.store) continue;
            const LaneAccess& f = acc_[g.first];
            if (g.hi - g.lo != f.coef || i64(g.members.size()) * f.size() != f.coef) return false;
            u32 seen = 0;
            for (usize m : g.members) {
                const i64 at = acc_[m].off - g.lo;
                if (acc_[m].size() != f.size() || at % f.size() || (seen >> at & 1)) return false;
                seen |= u32{1} << at;
            }
        }
        return true;
    }
    bool leads(usize k) const { return acc_[k].group < 0 || groups_[usize(acc_[k].group)].first == k; }
    i64 low(const LaneAccess& x) const { return x.group < 0 ? x.off : groups_[usize(x.group)].lo; }
    i64 high(const LaneAccess& x) const { return x.group < 0 ? x.off + x.size() : groups_[usize(x.group)].hi; }

    enum class Dep : u8 { None, Check, Never };
    Dep dependence(usize load, usize store, bool load_first) const {
        const LaneAccess &l = acc_[load], &s = acc_[store];
        if (l.base != s.base) {
            const Inst *x = l.object(), *y = s.object();
            return x && y && distinct_objects(f_, x, y) ? Dep::None : Dep::Check;
        }
        if (l.coef != s.coef) return Dep::Check;
        if (s.group >= 0) {
            if (l.inst->op == Op::Store) return Dep::None;
            const bool apart = l.off + l.size() <= s.off || s.off + s.size() <= l.off;
            return l.off >= low(s) && l.off + l.size() <= high(s) && (load_first || apart) ? Dep::None : Dep::Never;
        }
        i64 d = (l.off - s.off) * (s.coef < 0 ? -1 : 1);
        if (d <= -span(s)) return Dep::None;
        return load_first && d >= 0 ? Dep::None : d >= span(s) ? Dep::None : Dep::Never;
    }
    i64 span(const LaneAccess& s) const { return i64(32 / min_w_) * s.size(); }

    void need(i32 n, int bits) {
        if (n < 0) return;
        Lane& l = at(n);
        l.live = true;
        if (!l.fp) l.demand = u8(max(int(l.demand), min(bits, 64)));
    }
    int lane_bits(i32 n) const { return min(int(lanes_[usize(n)].demand), value_bits(n)); }
    int compare_bits(i32 a, i32 b) const {
        int s = 0, u = 0;
        for (i32 n : {a, b}) {
            const Lane& l = lanes_[usize(n)];
            s = max(s, signed_bits(l.lo, l.hi)), u = max(u, unsigned_bits(l.lo, l.hi));
        }
        return min(s, u);
    }
#if FTLC_CUDA
    static int whole_lane(int bits) { return 8 * max(2, bytes_of_bits(bits)); }
#endif
    void demand(i32 n) {
        const Lane l = at(n);
        if (l.fp && l.op != LaneOp::Gather) {
            int bits = l.op == LaneOp::IntToF || l.op == LaneOp::WordToF ? 32 : 64;
            need(l.a, l.op == LaneOp::FromBits ? 8 * l.w : bits), need(l.b, 64), need(l.c, 64);
            return;
        }
        const int m = lane_bits(n), all = 8 * l.scalar;
        switch (l.op) {
            case LaneOp::Uniform:
            case LaneOp::Load: return;
            case LaneOp::Bitrev: return need(l.a, min(all, (m + 7) & ~7));
            case LaneOp::Lookup: return need(l.a, 8);
            case LaneOp::Gather: return need(l.a, 32);
            case LaneOp::Alias: return need(l.a, min(m, i32(l.imm < 0 ? -l.imm : l.imm)));
            case LaneOp::And: {
                int bits = is_const(l.b) && at(l.b).imm >= 0 ? min(m, unsigned_bits(0, at(l.b).imm)) : m;
                return need(l.a, bits), need(l.b, m);
            }
#if FTLC_CUDA
            case LaneOp::Or:
#else
            case LaneOp::Add: case LaneOp::Sub: case LaneOp::Mul: case LaneOp::Or:
#endif
            case LaneOp::Xor: return need(l.a, m), need(l.b, m);
#if FTLC_CUDA
            case LaneOp::Add: case LaneOp::Sub: case LaneOp::Mul: {
                int bits = value_bits(n) <= whole_lane(m) ? whole_lane(m) : m;
                return need(l.a, bits), need(l.b, bits);
            }
#endif
            case LaneOp::Select: return need(l.a, m), need(l.b, m), need(l.c, 1);
            case LaneOp::Shl: return need(l.a, max(1, m - i32(l.imm)));
            case LaneOp::Shr: case LaneOp::Sar: return need(l.a, shift_bits(l, m));
#if FTLC_CUDA
            case LaneOp::Eq: case LaneOp::GtU: case LaneOp::LeU: {
                int bits = min(all, whole_lane(i32(l.imm)));
                return need(l.a, bits), need(l.b, bits);
            }
#else
            case LaneOp::Eq: case LaneOp::GtU:
            case LaneOp::LeU: return need(l.a, min(all, i32(l.imm))), need(l.b, min(all, i32(l.imm)));
#endif
            case LaneOp::Quot: case LaneOp::Popcnt: case LaneOp::Member: return need(l.a, min(all, value_bits(l.a)));
            case LaneOp::FCmp: case LaneOp::FToInt: case LaneOp::ToBits: return need(l.a, 64), need(l.b, 64);
            default: return need(l.a, all), need(l.b, all), need(l.c, all);
        }
    }
    int shift_bits(const Lane& l, int m) const {
        const Lane& x = lanes_[usize(l.a)];
        int all = 8 * l.scalar, k = i32(l.imm);
        int full = l.op == LaneOp::Sar ? signed_bits(x.lo, x.hi) : min(all, unsigned_bits(x.lo, x.hi));
        return min(full, m + k);
    }
#if FTLC_CUDA
    int right_at(i32 n, int w) const {
        const Lane& l = lanes_[usize(n)];
        const int bits = 8 * w, own = 8 * l.w;
        if (l.op == LaneOp::Uniform) return bits;
        if (l.fp) return l.right ? bits : 0;
        if (w <= l.w) return min(bits, int(l.right));
        if (l.op == LaneOp::Alias && lanes_[usize(l.a)].op != LaneOp::Uniform && lanes_[usize(l.a)].w == w)
            return right_at(l.a, w) >= i32(l.imm < 0 ? -l.imm : l.imm) ? bits : 0;
        return l.right == own && (l.lo < 0 ? fits_s(n, own) : fits_u(n, own)) ? bits : min(own, int(l.right));
    }
    int right_bits(i32 n) const {
        const Lane& l = lanes_[usize(n)];
        const int w = l.w, all = 8 * w, k = i32(l.imm);
        auto whole_at = [&](i32 o, int bytes) { return o < 0 || right_at(o, bytes) == 8 * bytes; };
        auto whole = [&](i32 o) { return whole_at(o, w); };
        auto low = [&](i32 o) { return right_at(o, w); };
        switch (l.op) {
            case LaneOp::Uniform: case LaneOp::Load: return all;
            case LaneOp::Lookup: return whole_at(l.a, 1) ? all : 0;
            case LaneOp::Gather: case LaneOp::IntToF: return whole_at(l.a, 4) ? all : 0;
            case LaneOp::FNarrow: return whole_at(l.a, 8) ? all : 0;
            case LaneOp::Alias: return low(l.a) >= min(all, k < 0 ? -k : k) ? all : low(l.a);
            case LaneOp::And:
                if (is_const(l.b) && lanes_[usize(l.b)].imm >= 0
                    && low(l.a) >= min(all, unsigned_bits(0, lanes_[usize(l.b)].imm)))
                    return all;
                [[fallthrough]];
            case LaneOp::Add: case LaneOp::Sub: case LaneOp::Mul: case LaneOp::Or: case LaneOp::Xor:
                return min(low(l.a), low(l.b));
            case LaneOp::Shl: return min(all, low(l.a) + k);
            case LaneOp::Shr:
                return whole(l.a) && (fits_u(l.a, all) || (w == l.scalar && l.lo >= 0)) ? all : max(0, low(l.a) - k);
            case LaneOp::Sar: return whole(l.a) && fits_s(l.a, all) ? all : max(0, low(l.a) - k);
            case LaneOp::Bitrev: return low(l.a) & ~7;
            case LaneOp::Select: return whole(l.c) ? min(low(l.a), low(l.b)) : 0;
            case LaneOp::FToInt: return !lanes_[usize(l.a)].right ? 0 : l.scalar == 8 ? all - 1 : all;
            case LaneOp::Member: return whole(l.a) ? all : 0;
            case LaneOp::Eq: case LaneOp::Gt: case LaneOp::GtU: case LaneOp::Le: case LaneOp::LeU: case LaneOp::FCmp:
            case LaneOp::MinS: case LaneOp::MaxS: case LaneOp::MinU: case LaneOp::MaxU: case LaneOp::Abs:
            case LaneOp::AbsDiff: case LaneOp::Avg: case LaneOp::SQuot: case LaneOp::Quot:
            case LaneOp::AddSat: case LaneOp::SubSat: case LaneOp::AddSatU: case LaneOp::SubSatU:
            case LaneOp::MulHi: case LaneOp::MulHiU: case LaneOp::MulHiRound: case LaneOp::MulHiRoundSat:
            case LaneOp::MulHi32: case LaneOp::MulHi32U: case LaneOp::Popcnt: case LaneOp::Clz: case LaneOp::Ctz:
            case LaneOp::Bswap: case LaneOp::ShlV: case LaneOp::ShrV: case LaneOp::SarV: case LaneOp::RotlV:
            case LaneOp::FAdd: case LaneOp::FSub: case LaneOp::FMul: case LaneOp::FDiv: case LaneOp::FMin:
            case LaneOp::FMax: case LaneOp::FSqrt: case LaneOp::FAbs: case LaneOp::FNeg: case LaneOp::FRound:
            case LaneOp::FSelect: case LaneOp::FExtend: case LaneOp::WordToF: case LaneOp::LongToF:
            case LaneOp::ULongToF: case LaneOp::ToBits: case LaneOp::FromBits:
                return whole(l.a) && whole(l.b) && whole(l.c) ? all : 0;
            default: return 0;
        }
    }
    bool results_right() const {
        for (auto [k, x] : stores_)
            if (const int size = i32(acc_[k].size()); right_at(x, size) != 8 * size) return false;
        for (const LaneReduction& r : reds_)
            for (i32 n : r.terms) {
                const int scalar = i32(ty_size(r.phi->ty)), pairs = r.op == LaneOp::Add ? paired_product(scalar, n) : 0;
                const Lane& l = lanes_[usize(n)];
                const bool right = pairs ? right_at(l.a, pairs) == 8 * pairs && right_at(l.b, pairs) == 8 * pairs
                                         : right_at(n, scalar) == 8 * scalar;
                if (!right) return false;
            }
        return true;
    }
#endif
    bool choose_width(i32 n) {
        if (!pick_width(n)) return false;
#if FTLC_CUDA
        Lane& l = at(n);
        l.right = u8(right_bits(n));
        if (!l.fp && l.right < 8 * l.w) l.partial = true;
#else
        const Lane& l = at(n);
#endif
        if (l.fp || l.op == LaneOp::Uniform) return true;
        bool wraps = l.op == LaneOp::Add || l.op == LaneOp::Sub || l.op == LaneOp::Mul || l.op == LaneOp::Shl
            || l.op == LaneOp::Shr || l.op == LaneOp::Abs || l.op == LaneOp::Bitrev;
        return lane_bits(n) <= 8 * l.w && !(wraps && l.w > l.scalar);
    }
    bool pick_width(i32 n) {
        Lane& l = at(n);
        const Lane *x = l.a >= 0 ? &at(l.a) : nullptr, *y = l.b >= 0 ? &at(l.b) : nullptr;
        auto natural = [&](int bits, int least = 1, int most = 8) {
            int from = 8;
            for (const Lane* o : {x, y})
                if (o && o->op != LaneOp::Uniform) from = min(from, i32(o->w));
            if ((!x || x->op == LaneOp::Uniform) && (!y || y->op == LaneOp::Uniform)) from = 1;
            int w = max(max(bytes_of_bits(bits), from), max(least, min_w_));
            l.w = u8(min(w, max(most, max(least, min_w_))));
        };
        if (l.fp || l.op == LaneOp::FCmp) {
            return l.op == LaneOp::Uniform || l.w >= min_w_;
        }
        const int m = lane_bits(n), all = l.scalar;
        bool inherits = false;
        switch (l.op) {
            case LaneOp::Uniform: l.w = 1; return true;
            case LaneOp::Load:
            case LaneOp::ToBits: return true;
            case LaneOp::Alias: {
                int bits = i32(l.imm < 0 ? -l.imm : l.imm);
                natural(m, 1, bits / 8);
                inherits = true;
                break;
            }
            case LaneOp::Lookup: case LaneOp::Gather: return true;
            case LaneOp::Add: case LaneOp::Sub: case LaneOp::And: case LaneOp::Or: case LaneOp::Xor:
            case LaneOp::Bitrev: case LaneOp::Shl: natural(m, 1, all), inherits = true; break;
            case LaneOp::Select: natural(m, 1, all), inherits = true; break;
            case LaneOp::Mul: natural(m, 2, all), inherits = true; break;
            case LaneOp::Shr: case LaneOp::Sar: {
                int bits = shift_bits(l, m);
                natural(bits, 1, all);
                inherits = true;
                int full = l.op == LaneOp::Sar ? signed_bits(x->lo, x->hi) : min(8 * all, unsigned_bits(x->lo, x->hi));
                l.partial = 8 * l.w < full;
                if (l.op == LaneOp::Sar && l.w == 8 && l.demand < value_bits(n) && l.demand + l.imm <= 64) l.op = LaneOp::Shr, l.partial = true;
                break;
            }
            case LaneOp::Eq: case LaneOp::GtU: case LaneOp::LeU:
                natural(min(8 * all, i32(l.imm)), 1, all);
                if (x->partial || y->partial) l.w = u8(max(min_w_, bytes_of_bits(i32(l.imm))));
                return true;
            case LaneOp::Gt: case LaneOp::Le: case LaneOp::MinS:
            case LaneOp::MaxS: natural(compare_bits(l.a, l.b), 1, all); return true;
            case LaneOp::Abs: natural(signed_bits(x->lo, x->hi), 1, all); return l.w <= 4;
            case LaneOp::AddSat: case LaneOp::SubSat: case LaneOp::AddSatU: case LaneOp::SubSatU: case LaneOp::AbsDiff:
            case LaneOp::Avg: l.w = u8(l.imm); return true;
            case LaneOp::MulHi: case LaneOp::MulHiU: case LaneOp::MulHiRound: case LaneOp::MulHiRoundSat:
            case LaneOp::SQuot: l.w = 2; return true;
            case LaneOp::Quot: natural(value_bits(l.a), x->hi < 65536 && magic_of(u64(l.imm), 16, u64(x->hi)).m ? 2 : 4, 4); return true;
            case LaneOp::Popcnt: natural(min(8 * all, unsigned_bits(x->lo, x->hi)), 1, all); return true;
            case LaneOp::Member: l.w = 1; return true;
            case LaneOp::MulHi32: case LaneOp::MulHi32U: l.w = 4; return min_w_ <= 4;
            case LaneOp::Clz: case LaneOp::Ctz: l.w = l.scalar; return min_w_ <= l.w;
            case LaneOp::FToInt:
                l.w = 4;
                l.partial = l.scalar == 8;
                return min_w_ <= 4 && (l.scalar == 4 || m <= 31);
            default: l.w = u8(all); return min_w_ <= all;
        }
        if (inherits)
            for (const Lane* o : {x, y}) l.partial |= o && o->partial;
        return true;
    }
    int cost(i32 n) const {
        const Lane& l = lanes_[usize(n)];
        int parts = max(1, 32 / min_w_ * max<int>(l.w, 1) / 32), ops = 1;
        switch (l.op) {
            case LaneOp::Uniform: return 0;
            case LaneOp::Load: ops = acc_[usize(l.imm)].group < 0 ? 1 : i32(min<i64>(4, acc_[usize(l.imm)].coef / l.w)); break;
            case LaneOp::Mul: ops = l.w == 4 ? 2 : l.w == 8 ? 8 : 1; break;
            case LaneOp::Sar: ops = l.w == 8 || l.w == 1 ? 4 : 1; break;
            case LaneOp::Quot: case LaneOp::MulHi32: case LaneOp::MulHi32U: case LaneOp::LongToF:
            case LaneOp::ULongToF: ops = 6; break;
            case LaneOp::Popcnt: ops = 7; break;
            case LaneOp::Clz: case LaneOp::Ctz: ops = has_lzcnt() ? 3 : 7; break;
            case LaneOp::Bitrev: case LaneOp::Gather: case LaneOp::Member: ops = 6; break;
            case LaneOp::WordToF: case LaneOp::RotlV: ops = 4; break;
            case LaneOp::Select: case LaneOp::FSelect: ops = 2; break;
            default: break;
        }
        for (i32 o : {l.a, l.b, l.op == LaneOp::Member ? -1 : l.c})
            if (o >= 0 && lanes_[usize(o)].op != LaneOp::Uniform && lanes_[usize(o)].w && lanes_[usize(o)].w != l.w)
                ops += lanes_[usize(o)].w < l.w ? l.w / lanes_[usize(o)].w : 1;
        return parts * ops;
    }

    bool take_reduction(Inst* phi) {
        Inst* upd = phi->ops[c_.back_idx];
#if FTLC_CUDA
        if (upd->block != c_.body || upd->ty != phi->ty) return false;
#else
        if ((phi->ty != Ty::I32 && phi->ty != Ty::I64) || upd->block != c_.body || upd->ty != phi->ty) return false;
#endif
        LaneReduction r{phi, upd, LaneOp::Add, {}};
        const int scalar = i32(ty_size(phi->ty));
        if (uses_in(c_.body, phi) != (upd->op == Op::Select ? 2u : 1u) || uses_.outside(f_, phi)) return false;
        if (min_w_ > scalar) return false;
#if FTLC_CUDA
        if (phi->ty == Ty::F64) {
            if (groups_.empty() || !stores_.empty()) return false;
            const bool rounded = upd->op == Op::FRound32;
            const Inst* add = rounded ? upd->ops[0] : upd;
            if (add->op != Op::FAdd || min_w_ != (rounded ? 4 : 8)) return false;
            if ((add->ops[0] == phi) == (add->ops[1] == phi)) return false;
            const i32 term = value(add->ops[add->ops[0] == phi]);
            if (term < 0 || !at(term).fp || at(term).w != min_w_) return false;
            reds_.push_back({phi, upd, LaneOp::FAdd, {term}});
            return true;
        }
#endif
        if (upd->op == Op::Add) {
            Vec<Inst*> work{upd};
            bool met = false;
            while (!work.empty()) {
                Inst* x = take_back(work);
                for (Inst* o : x->ops) {
                    if (o == phi) {
                        if (std::exchange(met, true)) return false;
                    } else if (o->op == Op::Add && o->block == c_.body && uses_.uses(f_, o) == 1 && !met) {
                        work.push_back(o);
                    } else {
                        r.terms.push_back(value(o));
                    }
                }
            }
            if (!met) return false;
        } else if ((upd->op == Op::Or || upd->op == Op::Xor || upd->op == Op::And) && (upd->ops[0] == phi) != (upd->ops[1] == phi)) {
            r.op = upd->op == Op::Or ? LaneOp::Or : upd->op == Op::Xor ? LaneOp::Xor : LaneOp::And;
            r.terms.push_back(value(upd->ops[upd->ops[0] == phi]));
        } else {
            return false;
        }
        for (i32 t : r.terms)
            if (t < 0 || at(t).fp) return false;
        reds_.push_back(std::move(r));
        return true;
    }

    bool match(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c, op_bit_lo(Op::Slt) | op_bit_lo(Op::Ult)) || c.step != 1 || c.next->ty != Ty::I64) return false;
        if (b->insts.size() > max_nodes || b->lane_rest) return false;
        c_ = c, min_w_ = 8, gathers_ = 0;
        groups_.clear(), acc_.clear(), tables_.clear(), stores_.clear(), reds_.clear(), lanes_.clear(), uniform_.clear();
        bool narrow = false, stores = false;
        usize widths = 0;
        for (Inst* i : b->insts) {
            if (i->op == Op::Load || i->op == Op::Store) {
                narrow |= ty_size(i->mem) < 4, stores |= i->op == Op::Store, widths |= ty_size(i->mem);
                continue;
            }
#if FTLC_CUDA
            if (i->op == Op::Phi ? i->ty != Ty::I32 && i->ty != Ty::I64 && i->ty != Ty::F64
                                 : !is_pure(i->op) && i != b->terminator()) return false;
#else
            if (i->op == Op::Phi ? i->ty != Ty::I32 && i->ty != Ty::I64 : !is_pure(i->op) && i != b->terminator()) return false;
#endif
            if (is_vec_ty(i->ty)) return false;
        }
        const bool products = !stores && any_of(b->insts, [](const Inst* i) { return i->op == Op::Mul; });
        if (narrow_only_ && !products && (!narrow || !stores || std::has_single_bit(widths))) return false;
        refused_ = counter_refusal;
        if (c.start->ty != Ty::I64 || tiny_trip(c.start, c.bound)) return false;
        refused_ = "an access that is not one element per iteration at a[i + k] or a[k - i]";
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && !take_access(i)) return refused_at_ = i, false;
        if (acc_.empty() || min_w_ > 8) return false;
        refused_ = "a store that leaves holes in its record";
        if (!store_groups_full()) return false;
        if (c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 32 / min_w_) return false;
        refused_ = "a store that later iterations may read";
        usize checks = 0;
        for (usize s = 0; s < acc_.size(); ++s) {
            if (acc_[s].inst->op != Op::Store) continue;
            for (usize l = 0; l < acc_.size(); ++l) {
                bool store = acc_[l].inst->op == Op::Store;
                if (l == s || (store && l > s)) continue;
                Dep d = dependence(l, s, l < s);
                if (store && acc_[l].base == acc_[s].base && acc_[l].off == acc_[s].off && acc_[l].coef == acc_[s].coef)
                    d = Dep::None;
                if (d == Dep::Check && (!leads(l) || !leads(s))) continue;
                if (d == Dep::Never || (d == Dep::Check && ++checks > max_checks)) return refused_at_ = acc_[l].inst, false;
            }
        }
        refused_ = "an operation without a vector form";
        of_.assign(usize(f_.next_id), -1);
        const Inst* t = b->terminator();
        for (Inst* i : b->insts) {
            if (i->op == Op::Phi || i->op == Op::Store || i == c.next || i == c.cmp || i == t) continue;
            if (usize(i->id) < of_.size()) of_[usize(i->id)] = build(i);
            if (lanes_.size() > 2 * max_nodes) return false;
        }
        for (usize k = 0; k < acc_.size(); ++k) {
            Inst* i = acc_[k].inst;
            if (i->op != Op::Store) continue;
            i32 x = value(i->ops[1]);
            if (x < 0) return refused_at_ = i->ops[1], false;
            bool fp = i->mem == Ty::F32 || i->mem == Ty::F64;
            if (at(x).fp != fp) return refused_at_ = i, false;
            if (i->mem == Ty::F32) x = to_float(x);
            stores_.push_back({k, x});
        }
        refused_ = live_out_refusal;
        for (Inst* i : b->insts) {
            if (i->op == Op::Phi && i != c.iv && !take_reduction(i)) return refused_at_ = i, false;
        }
        for (Inst* i : b->insts)
            if (uses_.outside(f_, i) && none_of(reds_, [&](const LaneReduction& r) { return r.upd == i; })) return refused_at_ = i, false;
        for (auto [k, x] : stores_) need(x, 8 * i32(acc_[k].size()));
        for (const LaneReduction& r : reds_)
            for (i32 n : r.terms) need(n, 8 * i32(ty_size(r.phi->ty)));
        for (i32 n = i32(lanes_.size()); n-- > 0;)
            if (at(n).live) demand(n);
        if (narrow_only_ && products)
            for (const LaneReduction& r : reds_)
                for (i32 n : r.terms)
                    if (r.op != LaneOp::Add || !paired_product(i32(ty_size(r.phi->ty)), n)) return false;
        refused_ = "a value whose lanes are narrower than the memory";
        for (i32 n = 0; n < i32(lanes_.size()); ++n)
            if (at(n).live && !choose_width(n)) return false;
#if FTLC_CUDA
        refused_ = "a value whose bits are not all known to be right in its lanes";
        if (!results_right()) return false;
#endif
        refused_ = "its cost";
        int ops = i32(acc_.size()), scalar = i32(b->insts.size());
        for (i32 n = 0; n < i32(lanes_.size()); ++n)
            if (at(n).live) ops += cost(n);
        ops_ = ops;
        if (ops > scalar * (32 / min_w_) / 2) return false;
#if !FTLC_CUDA
        if (gathers_) {
#endif
#if FTLC_CUDA
        int work = 0;
        for (const Lane& l : lanes_)
            work += l.live && l.op != LaneOp::Uniform && l.op != LaneOp::Load && l.op != LaneOp::Gather && l.op != LaneOp::Alias;
        if (work < 4 * gathers_) return false;
        if (min_w_ == 8 && work < 3 * i32(reds_.size()) && any_of(reds_, [](const LaneReduction& r) { return r.op == LaneOp::FAdd; }))
            return false;
#else
            int work = 0;
            for (const Lane& l : lanes_)
                work += l.live && l.op != LaneOp::Uniform && l.op != LaneOp::Load && l.op != LaneOp::Gather && l.op != LaneOp::Alias;
            if (work < 4 * gathers_) return refused_ = "its cost", false;
        }
#endif
        interleaved_ = true;
        for (const LaneAccess& x : acc_) interleaved_ &= x.size() == min_w_;
        for (const Lane& l : lanes_)
            if (l.live)
                interleaved_ &= !((l.op == LaneOp::IntToF && l.w == 8) || l.op == LaneOp::FNarrow || l.op == LaneOp::FExtend
                                  || ((l.fp || l.op == LaneOp::FCmp) && l.op != LaneOp::Uniform && l.op != LaneOp::Load && l.w != min_w_)
                                  || (l.op == LaneOp::FToInt && at(l.a).w == 8));
        refused_ = "a record layout without a short shuffle";
        if (!groups_.empty() && !groups_plan()) return false;
        refused_ = nullptr;
        if (!interleaved_) sink_widening();
        return true;
    }
    void sink_widening() {
        Vec<u8> read(lanes_.size(), 8);
        auto use = [&](i32 n, int w) {
            if (n >= 0) read[usize(n)] = min(read[usize(n)], u8(w));
        };
        for (auto [k, x] : stores_) use(x, i32(acc_[k].size()));
        for (const LaneReduction& r : reds_)
            for (i32 n : r.terms) use(n, 1);
        for (i32 n = i32(lanes_.size()); n-- > 0;) {
            Lane& l = at(n);
            if (!l.live) continue;
            auto from_load = [&](i32 o) {
                const Lane& x = at(o);
                return x.op == LaneOp::Uniform || (x.op == LaneOp::Load && !x.fp && acc_[usize(x.imm)].coef > 0);
            };
            bool plain = l.op == LaneOp::Add || l.op == LaneOp::Sub || l.op == LaneOp::And || l.op == LaneOp::Or || l.op == LaneOp::Xor;
            if (plain && !l.partial && read[usize(n)] > l.w && read[usize(n)] <= l.scalar && from_load(l.a) && from_load(l.b))
                l.w = read[usize(n)];
            const int w = l.op == LaneOp::IntToF ? 4 : max<int>(l.w, 1);
            use(l.a, w), use(l.b, w);
            if (l.op != LaneOp::Member) use(l.c, w);
        }
    }

    Inst* vop(i64 enc, InitList<Inst*> ops, Ty t = Ty::V256) {
        if (xmm_) {
            t = Ty::V128, enc &= ~ymm;
            if (enc & vop_is4) enc |= vop_vex;
        }
        Inst* x = ib_.before_terminator(v_).make(Op::VOp, t, ops);
        x->imm = enc;
        x->mem = Ty::I32;
        return x;
    }
    Inst* two(i64 enc, Inst* x, Inst* y) { return vop(enc | ymm, {x, y}); }
    Inst* one(i64 enc, Inst* x) { return vop(enc | vop_unary | vop_l256 | vop_d256 | vop_x256, {x}); }
    Inst* vmake(Op op, int w, InitList<Inst*> ops) {
        Inst* x = ib_.before_terminator(v_).make(op, xmm_ ? Ty::V128 : Ty::V256, ops);
        x->mem = w == 1 ? Ty::I8 : w == 2 ? Ty::I16 : w == 4 ? Ty::I32 : Ty::I64;
        return x;
    }
    Inst* fmake(Op op, int w, InitList<Inst*> ops) {
        Inst* x = ib_.before_terminator(v_).make(op, xmm_ ? Ty::V128 : Ty::V256, ops);
        x->mem = w == 4 ? Ty::F32 : Ty::F64;
        return x;
    }
    Inst* splat(Inst* x, Ty lane) {
        Inst* s = ib_.before_terminator(g_).make(Op::Splat, xmm_ ? Ty::V128 : Ty::V256, {x});
        s->mem = lane;
        return s;
    }
    Inst* cst(int w, i64 k) {
        if (w == 1) k = i64(i32(u32(u8(k)) * 0x01010101u));
        if (w == 2) k = i64(i32(u32(u16(k)) * 0x00010001u));
        if (w == 4) k = i64(i32(k));
        if (w < 8) k = i64(i32(k));
        else if (i32(k) == i32(k >> 32)) w = 4, k = i64(i32(k));
        int form = w == 8 ? 8 : 4;
        for (auto& [key, x] : consts_)
            if (key.first == k && key.second == form) return x;
        Ty t = form == 8 ? Ty::I64 : Ty::I32;
        Inst* s = splat(ib_.entry_const(t, k), t);
        consts_.push_back({{k, form}, s});
        return s;
    }
    Inst* table(const u8 (&bytes)[32]) {
        return local_vconst(f_, g_, bytes, xmm_ ? 16 : 32, xmm_ ? Ty::V128 : Ty::V256, Ty::I8);
    }
    Inst* uniform_splat(const Lane& l, int w) {
        Inst* x = l.src;
        auto gb = ib_.before_terminator(g_);
        if (l.fp) {
            if (x->op == Op::FConst) {
                Inst* c = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, w == 4 ? Ty::F32 : Ty::F64);
                c->fimm = x->fimm, x = c;
            } else if (w == 4 && x->ty == Ty::F64) {
                x = x->op == Op::FExt ? x->ops[0] : gb.make(Op::FTrunc, Ty::F32, {x});
            } else if (w == 8 && x->ty == Ty::F32) {
                x = gb.make(Op::FExt, Ty::F64, {x});
            }
            return splat(x, w == 4 ? Ty::F32 : Ty::F64);
        }
        if (x->is_const()) return cst(w, l.imm);
        if (w == 8) return splat(x->ty == Ty::I32 ? gb.make(Op::SExt, Ty::I64, {x}) : x, Ty::I64);
        if (x->ty == Ty::I64) x = gb.make(Op::Trunc, Ty::I32, {x});
        if (w < 4) {
            x = gb.make(Op::And, Ty::I32, {x, ib_.entry_const(Ty::I32, w == 1 ? 0xFF : 0xFFFF)});
            x = gb.make(Op::Mul, Ty::I32, {x, ib_.entry_const(Ty::I32, w == 1 ? 0x01010101 : 0x00010001)});
        }
        return splat(x, Ty::I32);
    }

    Inst* address(const LaneAccess& x, i64 bytes_in) {
        auto gb = ib_.before_terminator(g_);
        Inst*& base = bases_[x.base];
        if (!base) {
            for (auto [t, k] : x.terms) {
                if (k == 0) continue;
                bool minus = k < 0 && base;
                i64 m = minus ? -k : k;
                Inst* p = m == 1 ? t : gb.make(Op::Mul, Ty::I64, {t, ib_.entry_const(Ty::I64, m)});
                base = base ? gb.make(minus ? Op::Sub : Op::Add, Ty::I64, {base, p}) : p;
            }
            if (!base) base = ib_.entry_const(Ty::I64, 0);
        }
        auto vb = ib_.before_terminator(v_);
        i64 size = x.coef < 0 ? -x.coef : x.coef;
        Inst* off = nullptr;
        for (auto [s, o] : offsets_at_)
            if (s == size) off = o;
        if (!off) {
            off = size == 1 ? jv_
                : std::has_single_bit(u64(size)) ? vb.make(Op::Shl, Ty::I64, {jv_, ib_.entry_const(Ty::I64, std::countr_zero(u64(size)))})
                                                 : vb.make(Op::Mul, Ty::I64, {jv_, ib_.entry_const(Ty::I64, size)});
            offsets_at_.push_back({size, off});
        }
        Inst* p = vb.make(x.coef < 0 ? Op::Sub : Op::Add, Ty::I64, {base, off});
        i64 disp = x.off + bytes_in + i64(copy_) * vf_ * x.coef;
        return disp ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, disp)}) : p;
    }
    Inst* reverse(Inst* x, int w) {
        constexpr i64 permq = 0x00 | map3a | vop_w | vop_vex | vop_has_imm;
        if (xmm_) {
            u8 idx[32] = {};
            const int used = min(16, vf_ * w);
            for (int k = 0; k < used; ++k) idx[k] = u8(used - w - k / w * w + k % w);
            return two(0x00 | map38, x, table(idx));
        }
        if (w == 8) return one(permq | 0x1B << vop_imm_shift, x);
        if (w == 4) {
            u8 idx[32] = {};
            for (int k = 0; k < 8; ++k) idx[4 * k] = u8(7 - k);
            return vop(0x36 | map38 | ymm | vop_vex, {table(idx), x});
        }
        u8 idx[32];
        for (int k = 0; k < 32; ++k) idx[k] = u8(16 / w - 1 - (k & 15) / w) * u8(w) + u8(k % w);
        return one(permq | 0x4E << vop_imm_shift, two(0x00 | map38, x, table(idx)));
    }
    int parts(int w) const { return xmm_ ? max(1, vf_ * w / 16) : vf_ * w / 32; }
    Inst* read_low(Inst* a, int bytes) {
        auto vb = ib_.before_terminator(v_);
        if (bytes == 16) return vb.load(Ty::V128, Ty::V128, a);
        Ty t = bytes == 8 ? Ty::I64 : Ty::I32;
        Inst* s = vb.make(Op::Splat, Ty::V128, {vb.load(t, t, a)});
        s->mem = t, s->imm = splat_low_zero;
        return s;
    }
    void write_low(Inst* a, Inst* v, int bytes) {
        auto vb = ib_.before_terminator(v_);
        if (bytes == 16) return void(vb.store(Ty::V128, a, v));
        Ty t = bytes == 8 ? Ty::I64 : Ty::I32;
        Inst* e = vb.make(Op::VToInt, t, {v});
        e->imm = i64(bytes == 8 ? VToIntKind::Low64 : VToIntKind::Low32);
        vb.store(t, a, e);
    }

    LaneParts load(const Lane& l) {
        const LaneAccess& x = acc_[usize(l.imm)];
        if (x.group >= 0) return load_member(x, l.w);
        LaneParts r;
        r.n = parts(l.w);
        for (int k = 0; k < r.n; ++k) {
            i64 at = x.coef < 0 ? x.coef * i64(vf_ / r.n * (k + 1) - 1) : (xmm_ ? 16 : 32) * k;
            r[k] = xmm_ ? read_low(address(x, at), min(16, vf_ * l.w)) : ib_.before_terminator(v_).load(Ty::V256, Ty::V256, address(x, at));
            if (x.coef < 0) r[k] = reverse(r[k], l.w);
        }
        return r;
    }
    void store(const LaneAccess& x, LaneParts v) {
        for (int k = 0; k < v.n; ++k) {
            i64 at = x.coef < 0 ? x.coef * i64(vf_ / v.n * (k + 1) - 1) : (xmm_ ? 16 : 32) * k;
            Inst* p = v[k];
            if (x.coef < 0) p = reverse(p, i32(x.size()));
            Inst* a = address(x, at);
            if (xmm_) {
                write_low(a, p, min(16, vf_ * i32(x.size())));
                continue;
            }
            auto vb = ib_.before_terminator(v_);
            if (p->op == Op::VOp && p->imm == x86_vop_inserti128_hi) {
                vb.store(Ty::V128, a, p->ops[0]->ops[0]);
                vb.store(Ty::V128, address(x, at + 16), p->ops[1]);
                continue;
            }
            vb.store(Ty::V256, a, p);
        }
    }

    Inst* window(const ByteGather::Part& p, bool own) {
        if (!own)
            for (const Window& w : windows_)
                if (w.source == p.stream && w.lo == p.at[0] && w.hi == p.at[1]) return w.v;
        const LaneAccess& x = acc_[groups_[usize(p.stream)].first];
        auto vb = ib_.before_terminator(v_);
        Inst* r;
        if (p.at[1] == p.at[0] + 16) {
            r = vb.load(Ty::V256, Ty::V256, address(x, p.at[0] - x.off));
        } else {
            Inst* lo = vb.load(Ty::V128, Ty::V128, address(x, p.at[0] - x.off));
            Inst* hi = p.at[1] == p.at[0] ? lo : vb.load(Ty::V128, Ty::V128, address(x, p.at[1] - x.off));
            r = vop(x86_vop_inserti128_hi, {lo, hi});
        }
        if (!own) windows_.push_back({p.stream, p.at[0], p.at[1], r});
        return r;
    }
    bool plan_member(const LaneAccess& x, int w, int part, bool high, ByteGather::Out& o) const {
        const int size = i32(x.size()), per = 16 / w, skip = high ? w - size : 0;
        ByteGather::Byte want[32];
        for (int j = 0; j < 32; ++j) {
            const int half = j / 16, first = interleaved_ ? half * (16 / min_w_) + part * per : (2 * part + half) * per;
            const i64 it = first + j % 16 / w;
            if (const int at = j % w - skip; at >= 0 && at < size)
                want[j] = {ByteGather::From::Memory, i16(x.group), i32(x.off + it * x.coef + at), nullptr};
        }
        return loads_from_.plan_vector(want, o);
    }
    bool plan_record(const LaneGroup& g, const Vec<usize>& value_at, int v, ByteGather::Out& o) const {
        const int w = i32(acc_[g.first].size()), n = i32(value_at.size());
        ByteGather::Byte want[32];
        for (int j = 0; j < 32; ++j) {
            const int at = 16 * (v + j / 16 * n) + j % 16, m = at / w % n;
            const i32 x = stores_[value_at[usize(m)]].second;
            if (is_const(x) && !std::has_single_bit(u32(n))) want[j] = {ByteGather::From::Constant, 0, i32(lanes_[usize(x)].imm >> (8 * (at % w)) & 255), nullptr};
            else want[j] = {ByteGather::From::Memory, i16(m), at / (w * n) * w + at % w, nullptr};
        }
        return members_of_.plan_vector(want, o);
    }
    Vec<usize> record_values(const LaneGroup& g) const {
        const i64 w = acc_[g.first].size();
        Vec<usize> at(usize((g.hi - g.lo) / w), 0);
        for (usize k = 0; k < stores_.size(); ++k)
            if (const LaneAccess& x = acc_[stores_[k].first]; x.group == acc_[g.first].group) at[usize((x.off - g.lo) / w)] = k;
        return at;
    }
    bool groups_plan() {
        vf_ = 32 / min_w_;
        set_sources();
        for (const Lane& l : lanes_) {
            if (!l.live || l.op != LaneOp::Load || acc_[usize(l.imm)].group < 0) continue;
            for (int w = l.w; w <= (l.fp ? l.w : l.lo < 0 ? max<int>(l.w, 4) : 8); w *= 2)
                for (int k = 0; k < parts(w); ++k)
                    if (ByteGather::Out o{}; !plan_member(acc_[usize(l.imm)], w, k, l.lo < 0, o)) return false;
        }
        for (const LaneGroup& g : groups_) {
            if (!g.store) continue;
            const Vec<usize> values = record_values(g);
            for (int v = 0; v < i32(values.size()); ++v) {
                ByteGather::Out o{};
                if (!plan_record(g, values, v, o)) return false;
                for (int k = 0; k < o.parts; ++k)
                    if (o.part[k].at[0] != 0 || o.part[k].at[1] != 16) return false;
            }
        }
        return true;
    }
    LaneParts load_member(const LaneAccess& x, int w, bool sign = false) {
        LaneParts r;
        r.n = parts(w);
        auto read = [&](const ByteGather::Part& p, bool own) { return window(p, own); };
        auto gb = ib_.before_terminator(g_);
        for (int k = 0; k < r.n; ++k) {
            ByteGather::Out o{};
            plan_member(x, w, k, sign, o);
            needed_ = max(needed_, loads_from_.reach(o));
            r[k] = loads_from_.assemble(o, *shuffler_, read, gb);
            if (sign) r[k] = vmake(Op::Sar, w, {r[k], imm(8 * (w - i32(x.size())))});
        }
        return r;
    }
    void store_group(const LaneGroup& g, const Vec<LaneParts>& values) {
        const LaneAccess& f = acc_[g.first];
        const Vec<usize> value_at = record_values(g);
        const int w = i32(f.size()), n = i32(value_at.size());
        auto gb = ib_.before_terminator(g_);
        for (int b = 0; b < parts(w); ++b) {
            auto read = [&](const ByteGather::Part& p, bool) {
                LaneParts v = values[value_at[usize(p.stream)]];
                return v[b];
            };
            Vec<Inst*> made;
            for (int v = 0; v < n; ++v) {
                ByteGather::Out o{};
                plan_record(g, value_at, v, o);
                made.push_back(members_of_.assemble(o, *shuffler_, read, gb));
            }
            for (int v = 0; v < n; ++v)
                ib_.before_terminator(v_).store(Ty::V256, address(f, g.lo - f.off + 32 * (i64(b) * n + v)),
                                                shuffler_->in_order(made.data(), usize(n), usize(v)));
        }
    }
    Inst* half(Inst* x, bool high) {
        if (xmm_) return high ? vop(0x70 | vop_unary | vop_has_imm | 0x4E << vop_imm_shift, {x}) : x;
        return vop(high ? x86_vop_high128 : x86_vop_low128, {x}, Ty::V128);
    }
    Inst* joined(Inst* lo, Inst* hi) {
        if (xmm_) return hi ? vop(0x6C, {lo, hi}) : lo;
        Inst* x = vop(0x6F | vop_unary | vop_vex | vop_d256, {lo});
        return vop(x86_vop_inserti128_hi, {x, hi});
    }

    int widened_bytes(const Lane& l, int w) const { return xmm_ ? min(vf_, 16 / w) * l.w : 32 / (w / l.w); }
    LaneParts widened_load(const Lane& l, int w) {
        const LaneAccess& x = acc_[usize(l.imm)];
        const int ratio = w / l.w, bytes = widened_bytes(l, w);
        static constexpr int first[] = {0, 0, 3, 0, 5};
        const i64 enc = x86_vop_pmovx_ymm(l.lo < 0, first[l.w] + (ratio == 2 ? 0 : ratio == 4 ? 1 : 2));
        LaneParts r;
        r.n = parts(w);
        auto vb = ib_.before_terminator(v_);
        for (int k = 0; k < r.n; ++k) {
            Inst* a = address(x, bytes * k);
            Inst* s;
            if (bytes == 16) {
                s = vb.load(Ty::V128, Ty::V128, a);
            } else {
                Ty t = bytes == 8 ? Ty::I64 : Ty::I32;
                s = vb.make(Op::Splat, Ty::V128, {vb.load(t, t, a)});
                s->mem = t, s->imm = splat_low_zero;
            }
            r[k] = vop(enc, {s});
        }
        return r;
    }
    LaneParts widen(LaneParts x, int w, bool sign, bool mask) {
        LaneParts r;
        r.n = xmm_ ? parts(2 * w) : 2 * x.n;
        const i64 lo = w == 1 ? 0x60 : w == 2 ? 0x61 : 0x62;
        for (int k = 0; k < x.n; ++k) {
            if (xmm_) {
                r[2 * k] = vop(x86_vop_pmovx_ymm(sign || mask, w == 1 ? 0 : w == 2 ? 3 : 5), {x[k]});
                if (2 * k + 1 == r.n) break;
                Inst* top = mask ? x[k] : !sign ? cst(4, 0) : vmake(Op::Sgt, w, {cst(4, 0), x[k]});
                r[2 * k + 1] = two(lo + 8, x[k], top);
            } else if (interleaved_) {
                Inst* top = mask ? x[k] : !sign ? cst(4, 0) : w == 4 ? vmake(Op::Sar, 4, {x[k], imm(31)})
                                                                     : vmake(Op::Sgt, w, {cst(4, 0), x[k]});
                r[2 * k] = two(lo, x[k], top), r[2 * k + 1] = two(lo + 8, x[k], top);
            } else {
                const i64 enc = x86_vop_pmovx_ymm(sign || mask, w == 1 ? 0 : w == 2 ? 3 : 5);
                r[2 * k] = vop(enc, {half(x[k], false)}), r[2 * k + 1] = vop(enc, {half(x[k], true)});
            }
        }
        return r;
    }
    Inst* imm(i64 k) { return ib_.entry_const(Ty::I32, k); }

    LaneParts narrow(i32 n, int from, int to) {
        const Lane l = at(n);
        LaneParts x;
        bool sign = false, mask = false;
        i32 inner = n;
        const int bits = 8 * to;
        auto clamps = [&](const Lane& k) { return (k.op == LaneOp::MinS || k.op == LaneOp::MaxS) && is_const(k.b); };
        if (from <= 4 && clamps(l)) {
            const Lane in = at(l.a);
            i64 b0 = at(l.b).imm, b1 = clamps(in) ? at(in.b).imm : 0;
            bool two_sided = clamps(in) && in.op != l.op && (l.op == LaneOp::MaxS ? b0 <= b1 : b1 <= b0);
            i32 src = two_sided ? in.a : l.a;
            i64 lo = two_sided ? min(b0, b1) : l.op == LaneOp::MaxS ? b0 : at(src).lo;
            i64 hi = two_sided ? max(b0, b1) : l.op == LaneOp::MinS ? b0 : at(src).hi;
            i64 top = (i64{1} << (bits - 1)) - 1;
            bool usat = lo >= 0 && (lo == 0 || !two_sided) && hi == 2 * top + 1, ssat = lo == -top - 1 && hi == top;
            if (!two_sided) usat = l.op == LaneOp::MinS && at(src).lo >= 0 && b0 == 2 * top + 1;
            if (at(src).w == from && fits_s(src, 8 * from) && !at(src).partial && (usat || ssat))
                inner = src, sign = ssat;
        }
        if (inner == n) {
            bool zero_or_min = l.op == LaneOp::FToInt && l.imm && from == 4;
            if (zero_or_min) sign = false;
            else if (!l.partial && l.lo >= 0 && l.hi <= (i64{1} << bits) - 1) sign = false;
            else if (!l.partial && signed_bits(l.lo, l.hi) <= bits) sign = true;
            else mask = to < 4;
            if (zero_or_min && to == 1 && !(at(l.a).fhi < 256)) mask = true;
        }
        x = get(inner, from);
        int levels = 0;
        for (int w = from; w > to; w /= 2) {
            LaneParts r;
            r.n = max(1, x.n / 2);
            if (mask && w <= 4) {
                for (int k = 0; k < x.n; ++k) x[k] = vmake(Op::And, 4, {x[k], cst(w, (i64{1} << bits) - 1)});
                mask = false;
            }
            for (int k = 0; k < r.n; ++k) {
                Inst *p = x[2 * k], *q = 2 * k + 1 < x.n ? x[2 * k + 1] : p;
                if (w == 8) r[k] = two(0xC6 | ps | vop_has_imm | 0x88 << vop_imm_shift, p, q);
                else if (w == 4) r[k] = two(!sign && (to == 2 || inner == n) ? 0x2B | map38 : 0x6B, p, q);
                else r[k] = two(sign ? 0x63 : 0x67, p, q);
            }
            ++levels;
            bool last = w / 2 == to, order = !xmm_ && !interleaved_ && (levels == 2 || last);
            if (order && levels == 1) {
                for (int k = 0; k < r.n; ++k)
                    r[k] = one(0x00 | map3a | vop_w | vop_vex | vop_has_imm | 0xD8 << vop_imm_shift, r[k]);
            } else if (order) {
                u8 idx[32] = {};
                for (int k = 0; k < 8; ++k) idx[4 * k] = u8((k & 1) * 4 + k / 2);
                for (int k = 0; k < r.n; ++k) r[k] = vop(0x36 | map38 | ymm | vop_vex, {table(idx), r[k]});
            }
            if (order) levels = 0;
            x = r;
        }
        return x;
    }

    LaneParts get(i32 n, int w) {
        usize slot = usize(n) * 4 + usize(std::countr_zero(u32(w)));
        if (parts_[slot].n) return parts_[slot];
        const Lane l = at(n);
        LaneParts r;
        if (l.op == LaneOp::Uniform) {
            r.n = max(1, parts(w)), r.same = true;
            r.p[0] = uniform_splat(l, w);
        } else if (l.fp && w != l.w) {
            r = convert_float(n, w);
        } else if (w == l.w) {
            r = emit(n);
        } else if (l.op == LaneOp::Alias && at(l.a).op != LaneOp::Uniform && at(l.a).w == w && w > l.w) {
            r = in_place(get(l.a, w), w, l.imm);
        } else if (l.op == LaneOp::Load && w > l.w && (l.lo >= 0 || w <= 4) && acc_[usize(l.imm)].group >= 0) {
            r = load_member(acc_[usize(l.imm)], w, l.lo < 0);
        } else if (l.op == LaneOp::Load && w > l.w && (xmm_ || !interleaved_) && acc_[usize(l.imm)].coef == l.w && widened_bytes(l, w) >= 4) {
            r = widened_load(l, w);
        } else if (w > l.w) {
            r = widen(get(n, w / 2), w / 2, l.lo < 0 && signed_bits(l.lo, l.hi) <= 8 * l.w, is_mask(n));
        } else {
            r = narrow(n, l.w, w);
        }
        parts_[slot] = r;
        return r;
    }
    LaneParts convert_float(i32 n, int w) {
        LaneParts x = get(n, at(n).w), r;
        if (w == 8) {
            r.n = xmm_ ? parts(8) : 2 * x.n;
            constexpr i64 enc = 0x5A | ps | vop_unary | vop_l256 | vop_d256;
            for (int k = 0; k < r.n; ++k) r[k] = vop(enc, {half(x[k / 2], k & 1)});
            return r;
        }
        r.n = max(1, x.n / 2);
        for (int k = 0; k < r.n; ++k) r[k] = halved(0x5A | vop_unary | vop_l256 | vop_x256, x, k);
        return r;
    }
    Inst* halved(i64 enc, LaneParts x, int k) {
        return joined(vop(enc, {x[2 * k]}, Ty::V128), 2 * k + 1 < x.n ? vop(enc, {x[2 * k + 1]}, Ty::V128) : nullptr);
    }
    LaneParts in_place(LaneParts x, int w, i64 bits) {
        for (int k = 0; k < (x.same ? 1 : x.n); ++k) {
            if (bits > 0) {
                x[k] = vmake(Op::And, w, {x[k], cst(w, i64(~u64{0} >> (64 - bits)))});
            } else if (w == 8) {
                Inst* m = cst(8, i64{1} << (-bits - 1));
                Inst* lo = vmake(Op::And, w, {x[k], cst(w, i64(~u64{0} >> (64 + bits)))});
                x[k] = vmake(Op::Sub, w, {vmake(Op::Xor, w, {lo, m}), m});
            } else {
                Inst* s = imm(8 * w + bits);
                x[k] = vmake(Op::Sar, w, {vmake(Op::Shl, w, {x[k], s}), s});
            }
        }
        return x;
    }

    Inst* shifted(LaneOp op, int w, Inst* x, int k) {
        const int bits = 8 * w;
        if (op == LaneOp::Shl) {
            if (k >= bits) return cst(4, 0);
            if (k == 1) return vmake(Op::Add, w, {x, x});
            if (w > 1) return vmake(Op::Shl, w, {x, imm(k)});
            return vmake(Op::And, 4, {vmake(Op::Shl, 2, {x, imm(k)}), cst(1, 0xFF << k)});
        }
        if (op == LaneOp::Shr) {
            if (k >= bits) return cst(4, 0);
            if (w > 1) return vmake(Op::Shr, w, {x, imm(k)});
            return vmake(Op::And, 4, {vmake(Op::Shr, 2, {x, imm(k)}), cst(1, 0xFF >> k)});
        }
        k = min(k, bits - 1);
        if (k == bits - 1 && (w == 1 || w == 8)) return w == 8 ? two(0x37 | map38, cst(4, 0), x) : vmake(Op::Sgt, w, {cst(4, 0), x});
        if (w == 2 || w == 4) return vmake(Op::Sar, w, {x, imm(k)});
        Inst* m = cst(w, i64(u64{1} << (bits - 1 - k)));
        return vmake(Op::Sub, w, {vmake(Op::Xor, w, {shifted(LaneOp::Shr, w, x, k), m}), m});
    }
    Inst* extreme_of(LaneOp op, int w, bool uns, Inst* x, Inst* y) {
        bool mx = op == LaneOp::MaxS || op == LaneOp::MaxU;
        if (w == 8) {
            Inst *p = x, *q = y;
            if (uns) p = vmake(Op::Xor, 8, {x, cst(8, INT64_MIN)}), q = vmake(Op::Xor, 8, {y, cst(8, INT64_MIN)});
            Inst* gt = two(0x37 | map38, p, q);
            return mx ? vop(x86_vop_pblendvb_ymm, {y, x, gt}) : vop(x86_vop_pblendvb_ymm, {x, y, gt});
        }
        static constexpr i64 enc[2][2][3] = {{{0x38 | map38, 0xEA, 0x39 | map38}, {0xDA, 0x3A | map38, 0x3B | map38}},
                                             {{0x3C | map38, 0xEE, 0x3D | map38}, {0xDE, 0x3E | map38, 0x3F | map38}}};
        return two(enc[mx][uns][w == 1 ? 0 : w == 2 ? 1 : 2], x, y);
    }
    Inst* biased_side(i32 n, int w, int k) {
        i64 top = i64(u64{1} << (8 * w - 1));
        if (is_const(n)) return cst(w, at(n).imm ^ top);
        const usize slot = usize(n) * 4 + usize(std::countr_zero(u32(w)));
        if (Inst* r = biased_[slot].p[k]) return r;
        const Lane l = at(n);
        bool folds = l.op == LaneOp::Add && l.w == w && is_const(l.b);
        Inst* r = folds ? vmake(Op::Add, w, {get(l.a, w)[k], cst(w, at(l.b).imm ^ top)}) : vmake(Op::Xor, w, {get(n, w)[k], cst(w, top)});
        return biased_[slot].p[k] = r;
    }
    Inst* greater(int w, bool uns, i32 a, i32 b, int k) {
        auto side = [&](i32 n) { return uns ? biased_side(n, w, k) : get(n, w)[k]; };
        Inst *x = side(a), *y = side(b);
        return w == 8 ? two(0x37 | map38, x, y) : vmake(Op::Sgt, w, {x, y});
    }
    Inst* equal(int w, Inst* x, Inst* y) { return w == 8 ? two(0x29 | map38, x, y) : vmake(Op::Eq, w, {x, y}); }

    Inst* multiply(const Lane& l, int k) {
        const int w = l.w;
        Inst *x = get(l.a, w)[k], *y = get(l.b, w)[k];
        if (w == 2) return two(0xD5, x, y);
        if (w == 4) {
            bool madd = fits_s(l.a, 16) && fits_s(l.b, 16) && (at(l.a).lo >= 0 || at(l.b).lo >= 0) && !at(l.a).partial && !at(l.b).partial;
            return two(madd ? 0xF5 : 0x40 | map38, x, y);
        }
        bool u = fits_u(l.a, 32) && fits_u(l.b, 32);
        if (u || (fits_s(l.a, 32) && fits_s(l.b, 32))) return two(u ? 0xF4 : 0x28 | map38, x, y);
        Inst* mid = nullptr;
        for (int s = 0; s < 2; ++s) {
            if (fits_u(s ? l.b : l.a, 32)) continue;
            Inst* t = two(0xF4, vmake(Op::Shr, 8, {s ? y : x, imm(32)}), s ? x : y);
            mid = mid ? vmake(Op::Add, 8, {mid, t}) : t;
        }
        return vmake(Op::Add, 8, {two(0xF4, x, y), vmake(Op::Shl, 8, {mid, imm(32)})});
    }
    Inst* high_product(Inst* x, Inst* y, bool sign, Inst* y_odd) {
        const i64 enc = sign ? 0x28 | map38 : 0xF4;
        Inst* even = two(enc, x, y);
        Inst* odd = two(enc, vmake(Op::Shr, 8, {x, imm(32)}), y_odd ? y_odd : vmake(Op::Shr, 8, {y, imm(32)}));
        return two(0x02 | map3a | vop_vex | vop_has_imm | 0xAA << vop_imm_shift, vmake(Op::Shr, 8, {even, imm(32)}), odd);
    }
    Inst* quotient_of(const Lane& l, Inst* x) {
        const u64 d = u64(l.imm), hi = u64(at(l.a).hi);
        if (hi < 65536)
            if (Magic m = magic_of(d, 16, hi); m.m) {
                Inst* q = two(0xE4, x, cst(l.w, i64(m.m)));
                return m.shift ? shifted(LaneOp::Shr, l.w, q, m.shift) : q;
            }
        Magic m = magic_of(d, 32, hi);
        Inst* c = cst(4, i64(m.m));
        Inst* q = high_product(x, c, false, c);
        if (m.add) q = vmake(Op::Add, 4, {vmake(Op::Shr, 4, {vmake(Op::Sub, 4, {x, q}), imm(1)}), q});
        return m.shift ? vmake(Op::Shr, 4, {q, imm(m.shift)}) : q;
    }
    bool has_lzcnt() const { return m_ && (isa_of(m_->isa, f_) & Avx512); }
    Inst* lzcnt(int w, Inst* x) { return one(0x44 | map38 | vop_evex | (w == 8 ? vop_w : 0), x); }
    Inst* byte_popcount(Inst* x) {
        u8 t[32];
        for (int k = 0; k < 32; ++k) t[k] = u8(std::popcount(u32(k & 15)));
        Inst *lut = table(t), *m = cst(1, 15);
        Inst* lo = two(0x00 | map38, lut, vmake(Op::And, 4, {x, m}));
        Inst* hi = two(0x00 | map38, lut, vmake(Op::And, 4, {vmake(Op::Shr, 2, {x, imm(4)}), m}));
        return vmake(Op::Add, 1, {lo, hi});
    }
    Inst* member(const Lane& l, Inst* x) {
        u8 lo[32] = {}, hi[32] = {};
        const u64 set = u64(l.imm);
        if (std::popcount(set) <= 2) {
            Inst* r = nullptr;
            for (int k = 0; k < 64; ++k)
                if (set >> k & 1) {
                    Inst* e = vmake(Op::Eq, 1, {x, cst(1, k + l.c)});
                    r = r ? vmake(Op::Or, 4, {r, e}) : e;
                }
            return r ? r : cst(4, 0);
        }
        const int first = l.c >> 4;
        bool above = false;
        for (int k = 0; k < 64; ++k)
            if (int v = k + l.c; set >> k & 1) lo[v & 15] |= u8(1 << ((v >> 4) - first)), above |= v >= 128;
        for (int k = 0; k < 16; ++k)
            if (k >= first && k - first < 8) hi[k] = u8(1 << (k - first));
        for (int k = 0; k < 16; ++k) lo[k + 16] = lo[k], hi[k + 16] = hi[k];
        Inst* m = cst(1, 15);
        Inst* p = two(0x00 | map38, table(lo), above ? vmake(Op::And, 4, {x, m}) : x);
        Inst* q = two(0x00 | map38, table(hi), vmake(Op::And, 4, {vmake(Op::Shr, 2, {x, imm(4)}), m}));
        return vmake(Op::Sgt, 1, {vmake(Op::And, 4, {p, q}), cst(4, 0)});
    }
    Inst* long_to_double(const Lane& l, Inst* x) {
        const bool sign = l.op == LaneOp::LongToF;
        const i64 magic_hi = sign ? 0x4530000080000000 : 0x4530000000000000;
        const i64 both = sign ? 0x4530000080100000 : 0x4530000000100000;
        Inst* hi = vmake(Op::Xor, 8, {vmake(Op::Shr, 8, {x, imm(32)}), cst(8, magic_hi)});
        Inst* lo = two(0x02 | map3a | vop_vex | vop_has_imm | 0xAA << vop_imm_shift, x, cst(8, 0x4330000000000000));
        return fmake(Op::FAdd, 8, {fmake(Op::FSub, 8, {hi, cst(8, both)}), lo});
    }
    Inst* rotated(const Lane& l, int k) {
        if (l.op != LaneOp::Or) return nullptr;
        const Lane p = at(l.a), q = at(l.b);
        const Lane &sl = p.op == LaneOp::Shl ? p : q, &sr = p.op == LaneOp::Shl ? q : p;
        if (sl.op != LaneOp::Shl || (sr.op != LaneOp::Shr && sr.op != LaneOp::Sar) || sl.a != sr.a) return nullptr;
        const int w = l.w, by = i32(sl.imm);
        if (w == 1 || by + sr.imm != 8 * w || by % 8) return nullptr;
        if (!(at(sl.a).lo >= 0 && fits_u(sl.a, 8 * w)) && !(w == l.scalar && sr.op == LaneOp::Shr)) return nullptr;
        u8 idx[32];
        for (int j = 0; j < 32; ++j) idx[j] = u8((j & 15) / w * w + (j % w + w - by / 8) % w);
        return two(0x00 | map38, get(sl.a, w)[k], table(idx));
    }

    LaneParts emit(i32 n) {
        const Lane l = at(n);
        const int w = l.w;
        LaneParts r;
        if (l.op == LaneOp::Load) return load(l);
        if (l.op == LaneOp::Alias) {
            const int bits = i32(l.imm < 0 ? -l.imm : l.imm);
            LaneParts x = get(l.a, w);
            return 8 * w > bits ? in_place(x, w, l.imm) : x;
        }
        r.n = parts(w);
        for (int k = 0; k < r.n; ++k) r[k] = l.fp || l.op == LaneOp::FCmp ? emit_float(l, k) : emit_int(l, k);
        return r;
    }
    Inst* emit_int(const Lane& l, int k) {
        const int w = l.w;
        auto x = [&] { return get(l.a, w)[k]; };
        auto y = [&] { return get(l.b, w)[k]; };
        auto fits = [&](i32 n) { return fits_s(n, 8 * w); };
        const i64 word = w == 2;
        switch (l.op) {
            case LaneOp::Add: return vmake(Op::Add, w, {x(), y()});
            case LaneOp::Sub: return vmake(Op::Sub, w, {x(), y()});
            case LaneOp::Mul: return multiply(l, k);
            case LaneOp::And: return vmake(Op::And, w, {x(), y()});
            case LaneOp::Or:
                if (Inst* q = rotated(l, k)) return q;
                return vmake(Op::Or, w, {x(), y()});
            case LaneOp::Xor: return vmake(Op::Xor, w, {x(), y()});
            case LaneOp::Shl:
            case LaneOp::Shr:
            case LaneOp::Sar: return shifted(l.op, w, x(), i32(l.imm));
            case LaneOp::ShlV: return two(0x47 | map38 | (w == 8 ? vop_w : 0), x(), y());
            case LaneOp::ShrV: return two(0x45 | map38 | (w == 8 ? vop_w : 0), x(), y());
            case LaneOp::SarV: return two(0x46 | map38, x(), y());
            case LaneOp::RotlV: {
                const i64 q = w == 8 ? vop_w : 0;
                Inst* back = vmake(Op::Sub, w, {cst(w, 8 * w), y()});
                return vmake(Op::Or, w, {two(0x47 | map38 | q, x(), y()), two(0x45 | map38 | q, x(), back)});
            }
            case LaneOp::Select: {
                Inst* m = get(l.c, w)[k];
                if (is_const(l.b, 0)) return vmake(Op::And, w, {m, x()});
                if (is_const(l.a, 0)) return two(0xDF, m, y());
                if (is_const(l.a) && (at(l.a).imm & i64(~u64{0} >> (64 - 8 * w))) == i64(~u64{0} >> (64 - 8 * w)))
                    return vmake(Op::Or, w, {m, y()});
                const Lane t = at(l.a);
                bool step = t.op == LaneOp::Add || t.op == LaneOp::Sub || t.op == LaneOp::Or || t.op == LaneOp::Xor;
                if (step && t.a == l.b && t.w == w) {
                    Op op = t.op == LaneOp::Add ? Op::Add : t.op == LaneOp::Sub ? Op::Sub : t.op == LaneOp::Or ? Op::Or : Op::Xor;
                    return vmake(op, w, {y(), vmake(Op::And, w, {m, get(t.b, w)[k]})});
                }
                return vop(x86_vop_pblendvb_ymm, {y(), x(), m});
            }
            case LaneOp::Eq: return equal(w, x(), y());
            case LaneOp::Gt: return greater(w, !(fits(l.a) && fits(l.b)), l.a, l.b, k);
            case LaneOp::GtU: return greater(w, true, l.a, l.b, k);
            case LaneOp::Le:
            case LaneOp::LeU: {
                bool uns = l.op == LaneOp::LeU || !(fits(l.a) && fits(l.b));
                if (w == 8) return vmake(Op::Xor, w, {greater(w, uns, l.a, l.b, k), cst(4, -1)});
                i64 top = (i64{1} << (8 * w - 1)) - 1;
                if (l.op == LaneOp::LeU && is_const(l.b) && at(l.b).imm < 2 * top + 1 && at(l.a).op == LaneOp::Add && at(l.a).w == w
                    && is_const(at(l.a).b))
                    return vmake(Op::Sgt, w, {cst(w, (at(l.b).imm + 1) ^ (top + 1)), biased_side(l.a, w, k)});
                if (!uns && is_const(l.b) && at(l.b).imm < top) return vmake(Op::Sgt, w, {cst(w, at(l.b).imm + 1), x()});
                return equal(w, extreme_of(LaneOp::MinS, w, uns, x(), y()), x());
            }
            case LaneOp::MinS:
            case LaneOp::MaxS: return extreme_of(l.op, w, !(fits(l.a) && fits(l.b)), x(), y());
            case LaneOp::MinU:
            case LaneOp::MaxU: return extreme_of(l.op, w, true, x(), y());
            case LaneOp::Abs: return one((w == 1 ? 0x1C : w == 2 ? 0x1D : 0x1E) | map38, x());
            case LaneOp::AbsDiff: {
                Inst *p = x(), *q = y();
                return vmake(Op::Or, w, {two(0xD8 + word, p, q), two(0xD8 + word, q, p)});
            }
            case LaneOp::AddSat: return two(0xEC + word, x(), y());
            case LaneOp::SubSat: return two(0xE8 + word, x(), y());
            case LaneOp::AddSatU: return two(0xDC + word, x(), y());
            case LaneOp::SubSatU: return two(0xD8 + word, x(), y());
            case LaneOp::Avg: return two(word ? 0xE3 : 0xE0, x(), y());
            case LaneOp::MulHi: return two(0xE5, x(), y());
            case LaneOp::MulHiU: return two(0xE4, x(), y());
            case LaneOp::MulHiRound: return two(0x0B | map38, x(), y());
            case LaneOp::MulHiRoundSat: {
                Inst* p = two(0x0B | map38, x(), y());
                return vmake(Op::Xor, 4, {p, vmake(Op::Eq, 2, {p, cst(2, INT16_MIN)})});
            }
            case LaneOp::SQuot: {
                i64 m = 0;
                const int s = signed_magic(l.imm, &m);
                Inst *v = x(), *q = two(0xE5, v, cst(2, m));
                if (s) q = vmake(Op::Sar, 2, {q, imm(s)});
                return vmake(Op::Add, 2, {q, vmake(Op::Shr, 2, {v, imm(15)})});
            }
            case LaneOp::MulHi32:
            case LaneOp::MulHi32U: {
                Inst* q = y();
                return high_product(x(), q, l.op == LaneOp::MulHi32, at(l.b).op == LaneOp::Uniform ? q : nullptr);
            }
            case LaneOp::Quot: return quotient_of(l, x());
            case LaneOp::Bswap: {
                u8 idx[32];
                for (int j = 0; j < 32; ++j) idx[j] = u8((j & 15) / w * w + w - 1 - j % w);
                return two(0x00 | map38, x(), table(idx));
            }
            case LaneOp::Bitrev: {
                u8 lo[32], hi[32];
                for (int j = 0; j < 32; ++j) {
                    int v = j & 15, back = (v & 1) << 3 | (v & 2) << 1 | (v & 4) >> 1 | v >> 3;
                    hi[j] = u8(back), lo[j] = u8(back << 4);
                }
                Inst *v = x(), *m = cst(1, 15);
                Inst* p = two(0x00 | map38, table(lo), vmake(Op::And, 4, {v, m}));
                Inst* q = two(0x00 | map38, table(hi), vmake(Op::And, 4, {vmake(Op::Shr, 2, {v, imm(4)}), m}));
                return vmake(Op::Or, 4, {p, q});
            }
            case LaneOp::Lookup: {
                const LaneAccess& t = tables_[usize(l.imm)];
                auto gb = ib_.before_terminator(g_);
                Inst* half_table = gb.load(Ty::V128, Ty::V128, gb.offset(t.terms[0].first, t.off));
                if (xmm_) return two(0x00 | map38, half_table, x());
                Inst* both = gb.make(Op::VOp, Ty::V256, {half_table});
                both->imm = 0x6F | vop_unary | vop_vex | vop_d256;
                both = gb.make(Op::VOp, Ty::V256, {both, half_table});
                both->imm = x86_vop_inserti128_hi;
                return two(0x00 | map38, both, x());
            }
            case LaneOp::Gather: return gather(l, k);
            case LaneOp::Popcnt: {
                if (w >= 4 && m_ && (isa_of(m_->isa, f_) & Avx512Icl)) return one(0x55 | map38 | vop_evex | (w == 8 ? vop_w : 0), x());
                Inst* c = byte_popcount(x());
                if (w == 1) return c;
                if (w == 8) return two(0xF6, c, cst(4, 0));
                c = two(0x04 | map38, c, cst(1, 1));
                return w == 2 ? c : two(0xF5, c, cst(2, 1));
            }
            case LaneOp::Clz: {
                Inst* v = x();
                if (has_lzcnt()) return lzcnt(w, v);
                Inst* top = two(0xDF, vmake(Op::Shr, 4, {v, imm(1)}), v);
                Inst* e = vmake(Op::Shr, 4, {one(0x5B | ps, top), imm(23)});
                return extreme_of(LaneOp::MinS, 2, false, two(0xD9, cst(4, 158), e), cst(4, 32));
            }
            case LaneOp::Ctz: {
                Inst* v = x();
                if (has_lzcnt()) return vmake(Op::Sub, w, {cst(w, 8 * w), lzcnt(w, two(0xDF, v, vmake(Op::Add, w, {v, cst(w, -1)})))});
                Inst* low = vmake(Op::And, 4, {v, vmake(Op::Sub, 4, {cst(4, 0), v})});
                Inst* f = one(0x5B | ps, low);
                Inst* e = vmake(Op::Shr, 4, {vmake(Op::Add, 4, {f, f}), imm(24)});
                return extreme_of(LaneOp::MinU, 4, true, vmake(Op::Sub, 4, {e, cst(4, 127)}), cst(4, 32));
            }
            case LaneOp::Member: return member(l, x());
            case LaneOp::ToBits: return x();
            case LaneOp::FToInt: {
                if (at(l.a).w == 4) {
                    const Lane s = at(l.a);
                    if (s.op == LaneOp::FRound && (s.imm & 7) == 4) return one(0x5B, get(s.a, 4)[k]);
                    return one(0x5B | f3, x());
                }
                return halved(0xE6 | vop_unary | vop_l256 | vop_x256, get(l.a, 8), k);
            }
            default: fatal("internal: a lane operation without a form");
        }
    }
    Inst* gather(const Lane& l, int k) {
        const LaneAccess& t = tables_[usize(l.imm)];
        Inst* base = ib_.before_terminator(g_).offset(t.terms[0].first, t.off);
        Inst* r = ib_.before_terminator(v_).make(Op::VMem, Ty::V256, {base, cst(4, -1), get(l.a, 4)[k], cst(4, 0)});
        r->imm = 0x90 | map38 | vop_l256 | vop_has_imm | t.index_coef << vop_imm_shift;
        return r;
    }
    Inst* emit_float(const Lane& l, int k) {
        const int w = l.w;
        const i64 pp = w == 4 ? ps : 0;
        auto x = [&] { return get(l.a, w)[k]; };
        auto y = [&] { return get(l.b, w)[k]; };
        switch (l.op) {
            case LaneOp::FAdd: return fmake(Op::FAdd, w, {x(), y()});
            case LaneOp::FSub: return fmake(Op::FSub, w, {x(), y()});
            case LaneOp::FMul: return fmake(Op::FMul, w, {x(), y()});
            case LaneOp::FDiv: return fmake(Op::FDiv, w, {x(), y()});
            case LaneOp::FMin: return fmake(Op::FMin, w, {x(), y()});
            case LaneOp::FMax: return fmake(Op::FMax, w, {x(), y()});
            case LaneOp::FSqrt: return xmm_ ? one(0x51 | pp, x()) : fmake(Op::FSqrt, w, {x()});
            case LaneOp::FAbs: return two(0x54 | pp, x(), cst(w, w == 4 ? INT32_MAX : INT64_MAX));
            case LaneOp::FNeg: return two(0x57 | pp, x(), cst(w, w == 4 ? INT32_MIN : INT64_MIN));
            case LaneOp::FRound:
                return one((w == 4 ? 0x08 : 0x09) | map3a | vop_has_imm | (l.imm & 15) << vop_imm_shift, x());
            case LaneOp::FCmp: return two(0xC2 | pp | vop_has_imm | l.imm << vop_imm_shift, x(), y());
            case LaneOp::FSelect: return vop((w == 4 ? 0x4A : 0x4B) | map3a | vop_is4 | ymm, {y(), x(), get(l.c, w)[k]});
            case LaneOp::FromBits: return x();
            case LaneOp::Gather: return gather(l, k);
            case LaneOp::FNarrow: return convert_narrow(l, k);
            case LaneOp::IntToF: {
                if (w == 4) return one(0x5B | ps, x());
                Inst* s = get(l.a, 4)[k / 2];
                return vop(0xE6 | f3 | vop_unary | vop_l256 | vop_d256, {half(s, k & 1)});
            }
            case LaneOp::WordToF: {
                Inst* v = x();
                Inst* hi = one(0x5B | ps, vmake(Op::Shr, 4, {v, imm(16)}));
                Inst* lo = one(0x5B | ps, vmake(Op::And, 4, {v, cst(4, 0xFFFF)}));
                return fmake(Op::FAdd, 4, {fmake(Op::FMul, 4, {hi, cst(4, 0x47800000)}), lo});
            }
            case LaneOp::LongToF:
            case LaneOp::ULongToF: return long_to_double(l, x());
            default: fatal("internal: a float lane operation without a form");
        }
    }
    Inst* convert_narrow(const Lane& l, int k) {
        return halved(0x5A | vop_unary | vop_l256 | vop_x256, get(l.a, 8), k);
    }

    static constexpr usize max_region = 16;
    static constexpr int max_paths = 24;

    bool take_region(Block* h, Block* l) {
        Vec<Block*> body{l};
        for (usize k = 0; k < body.size(); ++k) {
            if (body[k] == h) continue;
            for (Block* p : body[k]->preds) {
                if (contains(body, p)) continue;
                if (body.size() == max_region) return false;
                body.push_back(p);
            }
        }
        if (!contains(body, h)) return false;
        usize insts = 0;
        for (Block* x : body) {
            insts += x->insts.size();
            const Op t = x->terminator()->op;
            if (x != l && ((t != Op::Br && t != Op::CondBr) || any_of(x->succs, [&](Block* s) { return s == h || !contains(body, s); })))
                return false;
        }
        if (insts > max_nodes) return false;
        region_.assign(1, h);
        while (region_.size() < body.size()) {
            usize before = region_.size();
            for (Block* x : body)
                if (!contains(region_, x) && none_of(x->preds, [&](Block* p) { return !contains(region_, p); })) region_.push_back(x);
            if (region_.size() == before) return false;
        }
        return true;
    }
    bool runs_always(Block* h, Block* l, Block* x) const {
        if (x == h || x == l) return true;
        Vec<Block*> seen{h};
        for (usize k = 0; k < seen.size(); ++k)
            for (Block* s : seen[k]->succs)
                if (s != x && contains(region_, s) && !contains(seen, s)) seen.push_back(s);
        return !contains(seen, l);
    }
    Inst* path_value(const Inst* p, Block* y, Block* x, Vec<Pair<Block*, Block*>>& way) {
        if (++paths_ > max_paths) return nullptr;
        const Inst* t = x->terminator();
        if (x == latch_) return nullptr;
        Inst* arm[2] = {};
        for (usize k = 0; k < x->succs.size(); ++k) {
            Block* s = x->succs[k];
            if (s != y) {
                way.push_back({s, x});
                arm[k] = path_value(p, y, s, way);
                way.pop_back();
                continue;
            }
            Inst* v = p->ops[pred_index(y, x)];
            for (usize w = way.size(); w-- > 0;)
                if (v->op == Op::Phi && v->block == way[w].first) v = v->ops[pred_index(v->block, way[w].second)];
            arm[k] = flat_.get(v);
        }
        if (!arm[0] || !arm[1] || arm[0] == arm[1]) return arm[0] ? arm[0] : arm[1];
        return IRBuilder(f_, flat_block_).make(Op::Select, p->ty, {flat_.get(t->ops[0]), arm[0], arm[1]});
    }
    Block* nearest_dominator(const Vec<Block*>& idom, Block* y) const {
        auto rank = [&](Block* x) { return usize(find(region_, x) - region_.begin()); };
        Block* d = y->preds[0];
        for (Block* p : y->preds)
            for (Block* q = p; q != d;) {
                if (rank(q) > rank(d)) q = idom[rank(q)];
                else d = idom[rank(d)];
            }
        return d;
    }
    static bool same_address(const Inst* a, const Inst* b, int depth = 0) {
        if (same_value(a, b)) return true;
        if (depth > 3 || a->op != b->op || a->ty != b->ty || a->ops.size() != 2 || b->ops.size() != 2 || !is_int_alu(a->op)) return false;
        return same_address(a->ops[0], b->ops[0], depth + 1) && same_address(a->ops[1], b->ops[1], depth + 1);
    }
    static Vec<Inst*> stores_of(const Block* x) {
        Vec<Inst*> v;
        for (Inst* i : x->insts)
            if (i->op == Op::Store) v.push_back(i);
        return v;
    }
    static Block* storing_twin(const Block* x) {
        if (x->preds.size() != 1 || x->succs.size() != 1 || x->preds[0]->succs.size() != 2) return nullptr;
        Block *d = x->preds[0], *o = d->succs[d->succs[0] == x];
        if (o == x || o->preds.size() != 1 || o->succs.size() != 1 || o->succs[0] != x->succs[0] || x->succs[0]->preds.size() != 2)
            return nullptr;
        Vec<Inst*> p = stores_of(x), q = stores_of(o);
        if (p.size() != q.size()) return nullptr;
        for (usize k = 0; k < p.size(); ++k)
            if (p[k]->mem != q[k]->mem || p[k]->ops[1]->ty != q[k]->ops[1]->ty || !same_address(p[k]->ops[0], q[k]->ops[0])) return nullptr;
        return o;
    }
    void join_stores(Block* y) {
        for (Block* x : y->preds) {
            Block* o = x == y->preds[0] && !stores_of(x).empty() ? storing_twin(x) : nullptr;
            if (!o) continue;
            const Block* d = x->preds[0];
            Vec<Inst*> p = stores_of(d->succs[0]), q = stores_of(d->succs[1]);
            IRBuilder ib(f_, flat_block_);
            for (usize k = 0; k < p.size(); ++k) {
                Inst *a = flat_.get(p[k]->ops[1]), *b = flat_.get(q[k]->ops[1]);
                if (a != b) a = ib.make(Op::Select, a->ty, {flat_.get(d->terminator()->ops[0]), a, b});
                ib.store(p[k]->mem, flat_.get(p[k]->ops[0]), a);
            }
        }
    }
    bool flattens(Block* h, Block* l) {
        for (Block* x : region_) {
            for (const Inst* i : x->insts)
                if (i->op != Op::Load && i->op != Op::Store && i->op != Op::Phi && !is_pure(i->op) && i != x->terminator()) return false;
            bool loads = any_of(x->insts, [](const Inst* i) { return i->op == Op::Load; });
            if ((loads || !stores_of(x).empty()) && !runs_always(h, l, x)
                && (loads || !storing_twin(x) || !runs_always(h, l, x->succs[0])))
                return false;
            if (rounding_math && !runs_always(h, l, x) && any_of(x->insts, [](const Inst* i) { return raises_fp_flag(i); }))
                return false;
        }
        return true;
    }
    bool flatten(Block* h, Block* l, usize pre) {
        Inst* cmp = l->terminator()->ops[0];
        Inst* iv = cmp->ops[0]->ops[0];
        Block* b = flat_block_;
        flat_ = ValueMap(usize(f_.next_id));
        Inst* j = IRBuilder(f_, b).make(Op::Phi, Ty::I64);
        flat_.set(iv, j);
        Vec<Block*> idom;
        for (Block* x : region_) {
            idom.push_back(x == h ? h : nearest_dominator(idom, x));
            const bool conditional = !runs_always(h, l, x);
            bool stored = false;
            for (Inst* i : x->insts) {
                if (i == x->terminator()) {
                    if (!stored) join_stores(x);
                    break;
                }
                if (i->op != Op::Phi && !std::exchange(stored, true)) join_stores(x);
                if (i->op == Op::Store && conditional) continue;
                if (i->op != Op::Phi) {
                    clone_mapped(f_, i, b, flat_);
                } else if (i != iv) {
                    Vec<Pair<Block*, Block*>> way;
                    paths_ = 0;
                    Inst* v = path_value(i, x, idom.back(), way);
                    if (!v || paths_ > max_paths) return false;
                    flat_.set(i, v);
                }
            }
        }
        Inst* next = flat_.find(iv->ops[1 - pre]);
        if (!next) return false;
        set_operands(j, {iv->ops[pre], next});
        IRBuilder(f_, b).end(flat_.get(cmp), b, l->succs[1]);
        b->preds = {h->preds[pre], b};
        return true;
    }
    bool try_region(Block* h, Block* l) {
        const usize pre = h->preds[0] == l ? 1 : 0;
        if (h->preds[pre] == l || h->preds[pre]->succs.size() != 1 || !take_region(h, l)) return false;
        if (!flattens(h, l)) {
            if (Facts::on) [[unlikely]]
                Facts::not_vectorized(f_, h, facts_name, "branches that do more than choose between computed values", nullptr);
            return false;
        }
        latch_ = l;
        Block* b = flat_block_ = f_.new_block();
        CountedLoop c;
        refused_ = "branches that do more than choose between computed values", refused_at_ = nullptr;
        bool ok = flatten(h, l, pre);
        if (ok) {
            uses_.invalidate();
            ok = match(b, c) && reds_.empty();
        }
        Inst* iv = ok ? h->insts[0] : nullptr;
        f_.blocks.pop_back();
        f_.cfg_changed();
        uses_.invalidate();
        if (!ok) {
            if (Facts::on && refused_) [[unlikely]] Facts::not_vectorized(f_, h, facts_name, refused_, refused_at_);
            return false;
        }
        for (const Block* x : f_.blocks)
            if (!contains(region_, x))
                for (const Inst* i : x->insts)
                    for (const Inst* o : i->ops)
                        if (contains(region_, o->block)) return false;
        if (Facts::on) [[unlikely]] Facts::vectorized(f_, h, facts_name);
        c.body = h, c.iv = iv, c.pre_idx = pre, c.back_idx = 1 - pre;
        c_ = c;
        emit_loop(c);
        return true;
    }

    Inst* no_overlap(const LaneAccess& l, const LaneAccess& s, bool load_first) {
        auto gb = ib_.before_terminator(g_);
        auto start = [&](const LaneAccess& x) {
            Inst* base = nullptr;
            for (auto [t, k] : x.terms) {
                Inst* p = k == 1 ? t : gb.make(Op::Mul, Ty::I64, {t, ib_.entry_const(Ty::I64, k)});
                base = base ? gb.make(Op::Add, Ty::I64, {base, p}) : p;
            }
            return base ? base : ib_.entry_const(Ty::I64, 0);
        };
        Inst *lb = start(l), *sb = start(s);
        if (l.coef == s.coef && l.group < 0 && s.group < 0) {
            Inst *x = gb.offset(lb, l.off), *y = gb.offset(sb, s.off);
            if (!load_first && l.inst->op == Op::Load)
                return gb.make(Op::Uge, Ty::I32, {gb.offset(gb.make(Op::Sub, Ty::I64, {x, y}), span(s) - 1), ib_.entry_const(Ty::I64, 2 * span(s) - 1)});
            return s.coef > 0 ? same_or_span_apart(f_, g_, x, y, span(s), load_first)
                              : same_or_span_apart(f_, g_, y, x, span(s), load_first);
        }
        auto edge = [&](const LaneAccess& x, Inst* base, bool high) {
            bool last = (x.coef > 0) == high;
            Inst* j = last ? c_.bound : c_.start;
            Inst* p = gb.make(Op::Add, Ty::I64, {base, gb.make(Op::Mul, Ty::I64, {j, ib_.entry_const(Ty::I64, x.coef)})});
            i64 fix = (high ? this->high(x) : low(x)) + (last ? -x.coef : 0);
            return gb.offset(p, fix);
        };
        return ranges_apart(
            gb, [&] { return edge(l, lb, false); }, [&] { return edge(l, lb, true); }, [&] { return edge(s, sb, false); },
            [&] { return edge(s, sb, true); }
        );
    }

    int paired_product(int scalar, i32 n) const {
        const Lane& l = lanes_[usize(n)];
        if (l.op != LaneOp::Mul) return 0;
        if (scalar == 4 && min_w_ <= 2 && fits_s(l.a, 16) && fits_s(l.b, 16)) return 2;
        if (scalar == 8 && l.scalar == 8 && min_w_ <= 4 && fits_u(l.a, 32) && fits_u(l.b, 32)) return 4;
        return scalar == 8 && l.scalar == 8 && min_w_ <= 4 && fits_s(l.a, 32) && fits_s(l.b, 32) ? 4 : 0;
    }
    Inst* sum_term(const LaneReduction& r, i32 n) {
        const int scalar = i32(ty_size(r.phi->ty));
        const Lane l = at(n);
        Inst* sum = nullptr;
        auto take = [&](Inst* x) { sum = sum ? vmake(Op::Add, scalar, {sum, x}) : x; };
        if (int w = paired_product(scalar, n)) {
            LaneParts x = get(l.a, w), y = get(l.b, w);
            const i64 enc = w == 2 ? 0xF5 : fits_u(l.a, 32) && fits_u(l.b, 32) ? 0xF4 : 0x28 | map38;
            auto odd = [&](i32 o, Inst* v) { return at(o).op == LaneOp::Uniform ? v : vmake(Op::Shr, 8, {v, imm(32)}); };
            for (int k = 0; k < parts(w); ++k) {
                take(two(enc, x[k], y[k]));
                if (w == 4) take(two(enc, odd(l.a, x[k]), odd(l.b, y[k])));
            }
            return sum;
        }
        const Lane bare = l.op == LaneOp::And && is_const(l.b, 1) && is_mask(l.a) ? at(l.a) : Lane{};
        if (bare.w == 1 || (l.w == 1 && min_w_ == 1 && l.lo >= 0 && !l.partial && fits_u(n, 8))) {
            LaneParts x = get(n, 1);
            for (int k = 0; k < x.n; ++k) {
                if (xmm_ && vf_ < 16) x[k] = vop(0x7E | f3 | vop_unary, {x[k]});
                take(two(0xF6, x[k], cst(4, 0)));
            }
            return sum;
        }
        if (bare.w == scalar) {
            LaneParts x = get(l.a, scalar);
            for (int k = 0; k < x.n; ++k) take(x[k]);
            return vmake(Op::Sub, scalar, {cst(4, 0), sum});
        }
        if (scalar == 4 && l.w == 2 && !l.partial && fits_s(n, 16)) {
            LaneParts x = get(n, 2);
            for (int k = 0; k < x.n; ++k) take(two(0xF5, x[k], cst(2, 1)));
            return sum;
        }
        LaneParts x = get(n, scalar);
        for (int k = 0; k < x.n; ++k) take(x[k]);
        return sum;
    }
    static Op ir_op(LaneOp op) {
        return op == LaneOp::Add ? Op::Add : op == LaneOp::Or ? Op::Or : op == LaneOp::Xor ? Op::Xor : Op::And;
    }
    Inst* folded(Block* m, const LaneReduction& r, Inst* x, Inst* from) {
        auto mb = ib_.before_terminator(m);
        const Ty lane = r.phi->ty;
        const Op op = ir_op(r.op);
        auto part = [&](Inst* p, i64 enc) {
            Inst* h = mb.make(Op::VOp, Ty::V128, {p});
            h->imm = enc;
            return h;
        };
        auto join = [&](Inst* p, Inst* q) {
            Inst* h = mb.make(op, Ty::V128, {p, q});
            h->mem = lane;
            return h;
        };
        Inst* h = xmm_ ? x : join(part(x, x86_vop_low128), part(x, x86_vop_high128));
        for (i64 sh : {i64{0x4E}, i64{0xB1}})
            if (sh == 0x4E || lane == Ty::I32) h = join(h, part(h, 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift));
        Inst* e = mb.make(Op::VToInt, lane, {h});
        e->imm = i64(lane == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32);
        return mb.make(op, lane, {from, e});
    }

    void set_sources() {
        loads_from_.sources.clear(), members_of_.sources.clear();
        for (const LaneGroup& g : groups_) loads_from_.sources.push_back({acc_[g.first].coef, g.lo, g.hi});
        loads_from_.blocks_only = false;
        members_of_.sources.assign(usize(max_record), {1, 0, 32});
        members_of_.blocks_only = true;
    }
    void start_groups() {
        windows_.clear();
        set_sources();
        needed_ = vf_;
        shuffler_.emplace(f_, v_, g_);
    }
    void emit_stores() {
        Vec<LaneParts> values;
        for (auto [k, x] : stores_) values.push_back(get(x, i32(acc_[k].size())));
        for (usize k = 0; k < stores_.size(); ++k) {
            const LaneAccess& x = acc_[stores_[k].first];
            if (x.group < 0) store(x, values[k]);
            else if (leads(stores_[k].first)) store_group(groups_[usize(x.group)], values);
        }
    }

    bool overlapping_tail(Inst** apart) {
        if (!reds_.empty()) return false;
        auto gb = ib_.before_terminator(g_);
        for (usize s = 0; s < acc_.size(); ++s) {
            if (acc_[s].inst->op != Op::Store) continue;
            for (usize l = 0; l < acc_.size(); ++l) {
                if (acc_[l].inst->op != Op::Load || acc_[l].coef != acc_[s].coef) continue;
                if (acc_[l].base == acc_[s].base) {
                    i64 d = acc_[l].off - acc_[s].off;
                    if (d < span(acc_[s]) && d > -span(acc_[s])) return false;
                } else if (dependence(l, s, l < s) == Dep::Check) {
                    Inst* far = no_overlap(acc_[l], acc_[s], false);
                    *apart = *apart ? gb.make(Op::And, Ty::I32, {*apart, far}) : far;
                }
            }
        }
        return true;
    }
    void join(Block* from, const Vec<Inst*>& upd = {}, const Vec<Inst*>& sums = {}) {
        CountedLoop c = c_;
        c.body = latch_;
        join_exit(f_, c, from, upd, sums);
    }
    void emit_at(Block* at, Inst* j, int copies) {
        v_ = at, jv_ = j;
        offsets_at_.clear();
        for (copy_ = 0; copy_ < copies; ++copy_) {
            parts_.assign(parts_.size(), {});
            biased_.assign(parts_.size(), {});
            emit_stores();
        }
        copy_ = 0;
    }

    void to_scalar(Block* from, Inst* j, const Vec<Inst*>& sums) {
        Block* b = c_.body;
        if (!std::exchange(scalar_entered_, true)) {
            b->preds.set(c_.pre_idx, from);
            set_operand(c_.iv, c_.pre_idx, j);
            for (usize k = 0; k < reds_.size(); ++k) set_operand(reds_[k].phi, c_.pre_idx, sums[k]);
            return;
        }
        b->preds.push_back(from);
        add_operand(c_.iv, j);
        for (usize k = 0; k < reds_.size(); ++k) add_operand(reds_[k].phi, sums[k]);
    }
    void to_rest(Block* from, Inst* j, const Vec<Inst*>& sums) {
        if (!rest_) return to_scalar(from, j, sums);
        rest_->preds.push_back(from);
        add_operand(rest_j_, j);
        for (usize k = 0; k < reds_.size(); ++k) add_operand(rest_sums_[k], sums[k]);
    }
    Block* rest_target() const { return rest_ ? rest_ : c_.body; }

    void open_rest() {
        rest_ = f_.new_block();
        IRBuilder ib(f_, rest_);
        rest_j_ = ib.make(Op::Phi, Ty::I64);
        rest_sums_.clear();
        for (const LaneReduction& r : reds_) rest_sums_.push_back(ib.make(Op::Phi, r.phi->ty));
    }
    void begin_short(Block* at, int bytes) {
        xmm_ = true, vf_ = bytes / min_w_, g_ = v_ = at;
        consts_.clear();
        bases_.assign(acc_.size(), nullptr);
    }
    void short_chain() {
        Block* at = rest_;
        Inst* j = rest_j_;
        Vec<Inst*> sums = rest_sums_;
        for (int bytes : steps_) {
            Block *x = f_.new_block(), *next = f_.new_block();
            IRBuilder ab(f_, at);
            Inst* count = ib_.entry_const(Ty::I64, bytes / min_w_);
            ab.end(ab.make(Op::Sge, Ty::I32, {ab.make(Op::Sub, Ty::I64, {c_.bound, j}), count}), x, next);
            x->preds = {at}, next->preds = {at, x};
            begin_short(x, bytes);
            Vec<Inst*> after;
            if (!reds_.empty()) {
                jv_ = j, copy_ = 0;
                offsets_at_.clear();
                parts_.assign(parts_.size(), {});
                biased_.assign(parts_.size(), {});
                for (usize k = 0; k < reds_.size(); ++k) after.push_back(folded(x, reds_[k], reduced(reds_[k], nullptr), sums[k]));
                emit_stores();
            } else {
                emit_at(x, j, 1);
            }
            IRBuilder xb(f_, x);
            Inst* jx = xb.make(Op::Add, Ty::I64, {j, count});
            xb.end(nullptr, next);
            IRBuilder nb(f_, next);
            j = nb.make(Op::Phi, Ty::I64, {j, jx});
            for (usize k = 0; k < reds_.size(); ++k) sums[k] = nb.make(Op::Phi, sums[k]->ty, {sums[k], after[k]});
            at = next;
        }
        IRBuilder ab(f_, at);
        if (steps_.empty()) {
            ab.end(nullptr, c_.body);
        } else {
            Inst* left = ab.make(Op::Slt, Ty::I32, {j, c_.bound});
            if (!entered_below_) left = ab.make(Op::Or, Ty::I32, {left, ab.make(Op::Eq, Ty::I32, {j, c_.start})});
            ab.end(left, c_.body, c_.exit);
            join(at, updates(), sums);
        }
        to_scalar(at, j, sums);
    }
    void short_pairs(Block* at, Inst* trip) {
        for (int bytes : steps_) {
            Block *x = f_.new_block(), *next = bytes == steps_.back() ? c_.body : f_.new_block();
            IRBuilder ab(f_, at);
            Inst* count = ib_.entry_const(Ty::I64, bytes / min_w_);
            ab.end(ab.make(Op::Sge, Ty::I32, {trip, count}), x, next);
            x->preds = {at};
            if (next == c_.body) to_scalar(at, c_.start, {});
            else next->preds = {at};
            begin_short(x, bytes);
            emit_at(x, c_.start, 1);
            emit_at(x, ib_.before_terminator(x).make(Op::Sub, Ty::I64, {c_.bound, count}), 1);
            IRBuilder(f_, x).end(nullptr, c_.exit);
            join(x);
            at = next;
        }
    }
    Vec<Inst*> updates() const {
        Vec<Inst*> v;
        for (const LaneReduction& r : reds_) v.push_back(r.upd);
        return v;
    }
    Vec<Inst*> initial_sums() const {
        Vec<Inst*> v;
        for (const LaneReduction& r : reds_) v.push_back(r.phi->ops[c_.pre_idx]);
        return v;
    }
    Inst* reduced(const LaneReduction& r, Inst* x) {
        const int scalar = i32(ty_size(r.phi->ty));
        for (i32 n : r.terms) {
            if (r.op == LaneOp::Add) {
                Inst* t = sum_term(r, n);
                x = x ? vmake(Op::Add, scalar, {x, t}) : t;
                continue;
            }
            LaneParts p = get(n, scalar);
            for (int k = 0; k < p.n; ++k) x = x ? vmake(ir_op(r.op), scalar, {x, p[k]}) : p[k];
        }
        return x;
    }
    bool sums_filled() const {
        for (const LaneReduction& r : reds_) {
            const int scalar = i32(ty_size(r.phi->ty));
            if (scalar < 2 * min_w_) return false;
            for (i32 n : r.terms)
                if (int w = r.op == LaneOp::Add ? paired_product(scalar, n) : 0; w && w < 2 * min_w_) return false;
                else if (!w && r.op == LaneOp::Add && min_w_ > 1 && scalar == 4 && lanes_[usize(n)].w == 2) return false;
        }
        return true;
    }
    void pick_steps(bool pairs) {
        steps_.clear();
        if (!groups_.empty() || gathers_) return;
        const bool known = c_.start->is_const() && c_.bound->is_const();
        const i64 left = known ? const_span(c_.start, c_.bound) % vf_ : 0;
        if (known && pairs) return;
        for (auto [bytes, limit] : {Pair<int, int>{16, 100}, Pair<int, int>{8, 56}, Pair<int, int>{4, 24}})
            if (bytes / min_w_ >= (reds_.empty() ? 2 : 4) && ops_ <= limit && (!known || left >= bytes / min_w_) && (bytes == 16 || reds_.empty() || (bytes == 8 && sums_filled())))
                steps_.push_back(bytes);
    }

    void finish_overlapped(Block* q, Inst* next, Inst* apart) {
        Block* t = q;
        if (apart) {
            t = f_.new_block();
            IRBuilder(f_, q).end(apart, t, rest_target());
            t->preds = {q};
            to_rest(q, next, {});
        }
        emit_at(t, ib_.before_terminator(t).make(Op::Sub, Ty::I64, {c_.bound, ib_.entry_const(Ty::I64, vf_)}), 1);
        IRBuilder(f_, t).end(nullptr, c_.exit);
        join(t);
    }
    void transform_twice(Block* s, Block* v, Block* m, Inst* trip, Inst* apart) {
        Block *r = f_.new_block(), *x = f_.new_block(), *q = f_.new_block();
        const i64 step = 2 * vf_;
        IRBuilder sb(f_, s);
        sb.end(sb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, step)}), v, r);
        Inst* j = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {s, v};
        emit_at(v, j, 2);
        Inst* next = vector_latch(f_, c_, s, v, m, j, step, c_.bound, step - 1);
        IRBuilder mb(f_, m);
        mb.end(mb.make(Op::Slt, Ty::I32, {next, c_.bound}), r, c_.exit);
        join(m);
        r->preds = {s, m};
        IRBuilder rb(f_, r);
        Inst* jr = rb.make(Op::Phi, Ty::I64, {c_.start, next});
        rb.end(rb.make(Op::Sge, Ty::I32, {rb.make(Op::Sub, Ty::I64, {c_.bound, jr}), ib_.entry_const(Ty::I64, vf_)}), x, q);
        x->preds = {r};
        emit_at(x, jr, 1);
        IRBuilder xb(f_, x);
        Inst* jx = xb.make(Op::Add, Ty::I64, {jr, ib_.entry_const(Ty::I64, vf_)});
        xb.end(xb.make(Op::Slt, Ty::I32, {jx, c_.bound}), q, c_.exit);
        join(x);
        q->preds = {r, x};
        Inst* jq = apart ? IRBuilder(f_, q).make(Op::Phi, Ty::I64, {jr, jx}) : nullptr;
        finish_overlapped(q, jq, apart);
    }

#if FTLC_CUDA
    bool can_pack_sums(const Vec<Inst*>& initial) const {
        if (min_w_ != 4 || reds_.size() < 3 || reds_.size() > 4) return false;
        for (usize k = 0; k < reds_.size(); ++k)
            if (reds_[k].op != LaneOp::FAdd || initial[k]->op != Op::FConst || std::bit_cast<u64>(initial[k]->fimm))
                return false;
        return true;
    }

    Vec<Inst*> packed_sums(IRBuilder& vb, IRBuilder& mb) {
        Inst* zero = ib_.before_terminator(g_).make(Op::Splat, Ty::V128, {ib_.entry_const(Ty::I32, 0)});
        zero->mem = Ty::I32;
        Inst* acc = vb.make(Op::Phi, Ty::V128, {zero});
        acc->mem = Ty::F32;
        Inst* fields[4];
        for (usize k = 0; k < reds_.size(); ++k) fields[k] = get(reds_[k].terms[0], 4)[0];
        if (reds_.size() == 3) fields[3] = fields[2];
        Inst* rows[4];
        for (int j = 0; j < 2; ++j) {
            Inst* a = vop(LaneShuffler::unpack_op(4, j != 0), {fields[0], fields[1]});
            Inst* b = vop(LaneShuffler::unpack_op(4, j != 0), {fields[2], fields[3]});
            rows[2 * j] = vop(LaneShuffler::unpack_op(8, false), {a, b});
            rows[2 * j + 1] = vop(LaneShuffler::unpack_op(8, true), {a, b});
        }
        Inst* sum = acc;
        for (bool high : {false, true})
            for (Inst* row : rows) {
                sum = vb.make(Op::FAdd, Ty::V128, {sum, half(row, high)});
                sum->mem = Ty::F32;
            }
        add_operand(acc, sum);
        Vec<Inst*> sums;
        for (usize k = 0; k < reds_.size(); ++k) {
            Inst* x = sum;
            if (k) {
                x = mb.make(Op::VOp, Ty::V128, {sum, sum});
                x->imm = x86_vop_shufps(int(k));
            }
            Inst* lane = mb.make(Op::VToInt, Ty::F32, {x});
            lane->imm = i64(VToIntKind::LowF32);
            sums.push_back(mb.make(Op::FExt, Ty::F64, {lane}));
        }
        return sums;
    }

#endif
    void transform(const CountedLoop& c) {
        latch_ = c.body;
        emit_loop(c);
    }
    void emit_loop(const CountedLoop& loop) {
        c_ = loop;
        const CountedLoop& c = c_;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        Block *b = c.body, *p = f_.new_block();
        xmm_ = false, g_ = g, v_ = v, vf_ = 32 / min_w_;
        rest_ = nullptr, scalar_entered_ = false;
        parts_.assign(lanes_.size() * 4, {});
        biased_.assign(parts_.size(), {});
        consts_.clear(), offsets_at_.clear();
        bases_.assign(acc_.size(), nullptr);
        enter_guard(c, g);
        entered_below_ = (c.start->is_const() && c.bound->is_const() && c.start->imm < c.bound->imm)
                      || entered_below(g, c.start, c.bound, c.cmp->op == Op::Ult);
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* least = ib_.entry_const(Ty::I64, vf_);
        Inst* free = ib_.entry_const(Ty::I32, 1);
        Inst* ok = guard_trip_wrap(f_, g, free, c.bound, c.start);
        if (c.cmp->op == Op::Ult) ok = and_nonnegative(f_, g, ok, c);
        for (usize s = 0; s < acc_.size(); ++s) {
            if (acc_[s].inst->op != Op::Store) continue;
            for (usize l = 0; l < acc_.size(); ++l) {
                if (l == s || (acc_[l].inst->op == Op::Store && l > s) || dependence(l, s, l < s) != Dep::Check
                    || !leads(l) || !leads(s))
                    continue;
                Inst* apart = no_overlap(acc_[l], acc_[s], l < s && acc_[l].inst->op == Op::Load);
                ok = ok == free ? apart : gb.make(Op::And, Ty::I32, {ok, apart});
            }
        }
        Inst* apart = nullptr;
        const bool overlap = groups_.empty() && overlapping_tail(&apart), pairs = overlap && !apart;
        const bool known = c.start->is_const() && c.bound->is_const();
        const Vec<Inst*> initial = initial_sums();
        pick_steps(pairs);
        Block *a = g, *fewer = nullptr;
        if (steps_.empty() && (groups_.empty() || known)) {
            Inst* enough = gb.make(Op::Sge, Ty::I32, {trip, least});
            gb.end(ok == free ? enough : gb.make(Op::And, Ty::I32, {enough, ok}), p, b);
            to_scalar(g, c.start, initial);
        } else {
            if (ok != free) {
                a = f_.new_block();
                IRBuilder(f_, g).end(ok, a, b);
                a->preds = {g};
                to_scalar(g, c.start, initial);
            }
            if (!pairs) open_rest();
            fewer = pairs ? f_.new_block() : rest_;
            IRBuilder ab(f_, a);
            ab.end(ab.make(Op::Sge, Ty::I32, {trip, least}), p, fewer);
            if (pairs) fewer->preds = {a};
            else to_rest(a, c.start, initial);
        }
        p->preds = {a};
        g_ = p;
        start_groups();
        const bool long_trip = !(known && const_span(c.start, c.bound) < 8 * vf_);
        if (overlap && ops_ <= max_doubled_ops && long_trip) {
            transform_twice(p, v, m, trip, apart);
        } else {
            IRBuilder(f_, p).end(nullptr, v);
            jv_ = ib_.at_end(v).make(Op::Phi, Ty::I64);
            v->preds = {p, v};
#if !FTLC_CUDA
            for (LaneReduction& r : reds_) {
                Ty lane = r.phi->ty;
                r.acc = ib_.at_end(v).make(Op::Phi, Ty::V256);
                r.acc->mem = lane;
                set_operands(r.acc, {splat(ib_.entry_const(lane, r.op == LaneOp::And ? -1 : 0), lane)});
            }
#endif
            Vec<Inst*> sums;
#if FTLC_CUDA
            if (can_pack_sums(initial)) sums = packed_sums(vb, mb);
            else {
                for (LaneReduction& r : reds_) {
                    Ty lane = r.phi->ty;
                    if (r.op == LaneOp::FAdd) {
                        r.acc = ib_.at_end(v).make(Op::Phi, lane, {r.phi->ops[c.pre_idx]});
                        continue;
                    }
                    r.acc = ib_.at_end(v).make(Op::Phi, Ty::V256);
                    r.acc->mem = lane;
                    set_operands(r.acc, {splat(ib_.entry_const(lane, r.op == LaneOp::And ? -1 : 0), lane)});
                }
                for (usize k = 0; k < reds_.size(); ++k) {
                    LaneReduction& r = reds_[k];
                    if (r.op == LaneOp::FAdd) {
                        Inst* sum = ordered_sum(vb, r.acc, get(r.terms[0], min_w_)[0], min_w_ == 4);
                        add_operand(r.acc, sum);
                        sums.push_back(sum);
                    } else {
                        Inst* x = reduced(r, r.acc);
                        add_operand(r.acc, x);
                        sums.push_back(folded(m, r, x, initial[k]));
                    }
                }
#else
            for (usize k = 0; k < reds_.size(); ++k) {
                Inst* x = reduced(reds_[k], reds_[k].acc);
                add_operand(reds_[k].acc, x);
                sums.push_back(folded(m, reds_[k], x, initial[k]));
#endif
            }
            emit_stores();
            least->imm = max<i64>(needed_, vf_);
            Inst* jv2 = vector_latch(f_, c, p, v, m, jv_, vf_, c.bound, least->imm - 1);
            Block* q = overlap ? f_.new_block() : rest_target();
            IRBuilder(f_, m).end(mb.make(Op::Slt, Ty::I32, {jv2, c.bound}), q, c.exit);
            join(m, updates(), sums);
            if (overlap) {
                q->preds = {m};
                finish_overlapped(q, jv2, apart);
            } else {
                to_rest(m, jv2, sums);
            }
        }
        if (pairs && fewer) short_pairs(fewer, trip);
        if (rest_) short_chain();
        xmm_ = false;
        b->lane_rest = true;
    }
};

}

int lane_candidates(const Function& f) { return f.c_runtime ? 0 : LanesVectorizer::candidates(f); }
bool vectorize_lanes(Function& f, const Module* m, bool narrow) {
    LanesVectorizer v(f, narrow, m);
    bool changed = v.run();
    return (!narrow && v.run_regions()) || changed;
}
bool vectorize_lanes(Function& f, const Module* m, Block* b) {
    return !f.c_runtime && LanesVectorizer::self_candidate(b) && LanesVectorizer(f, false, m).run_block(b);
}

}
