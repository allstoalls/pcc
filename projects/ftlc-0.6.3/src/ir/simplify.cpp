// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"

namespace Ftl::IR {

void signed_magic(i64 d, int bits, i64* M, int* shift) {
    const u64 two = 1ull << (bits - 1);
    u64 ad = u64(d), anc = two - 1 - two % ad;
    int p = bits - 1;
    u64 q1 = two / anc, r1 = two - q1 * anc, q2 = two / ad, r2 = two - q2 * ad, delta;
    do {
        ++p;
        q1 *= 2;
        r1 *= 2;
        if (r1 >= anc) {
            ++q1;
            r1 -= anc;
        }
        q2 *= 2;
        r2 *= 2;
        if (r2 >= ad) {
            ++q2;
            r2 -= ad;
        }
        delta = ad - r2;
    } while (q1 < delta || (q1 == delta && r1 == 0));
    i64 m = i64(q2 + 1);
    if (bits == 32 && m >= (1ll << 31)) m -= (1ll << 32);
    *M = m;
    *shift = p - bits;
}

static bool known_multiple_of_pow2(Inst* x, int bits, Block* b) {
    i64 low = (i64{1} << bits) - 1;
    for (int steps = 0; steps < 8 && b->preds.size() == 1; ++steps) {
        Block* p = b->preds[0];
        Inst* t = p->terminator();
        if (t && t->op == Op::CondBr && p->succs[0] != p->succs[1]) {
            Inst* c = t->ops[0];
            bool on_true = p->succs[0] == b;
            if ((c->op == Op::Eq && on_true) || (c->op == Op::Ne && !on_true)) {
                Inst* m = c->ops[0];
                if (c->ops[1]->is_const(0) && m->ops.size() == 2 && m->ops[0] == x && m->ops[1]->is_const()) {
                    i64 k = m->ops[1]->imm;
                    if (m->op == Op::And && (k & low) == low) return true;
                    if ((m->op == Op::SRem || m->op == Op::URem) && is_pow2(k) && (k & low) == 0) return true;
                }
            }
        }
        b = p;
    }
    return false;
}

void unsigned_magic64(u64 d, int bits, u64* m, int* s, bool* add, int* pre) {
    if (pre) *pre = 0;
    u128 q = ~0ULL / d, r = ~0ULL % d + 1;
    if (r == d) ++q, r = 0;
    for (int sh = 0; sh < 64; ++sh) {
        if (sh) {
            q *= 2;
            r *= 2;
            if (r >= d) ++q, r -= d;
        }
        u128 mm = q + (r != 0);
        if (mm >> 64) break;
        u128 err = r != 0 ? d - r : 0;
        if (err <= (u128(1) << (sh + 64 - bits))) {
            *m = u64(mm);
            *s = sh;
            *add = false;
            return;
        }
    }
    if (pre && bits == 64 && !(d & 1)) {
        int z = __builtin_ctzll(d);
        unsigned_magic64(d >> z, 64 - z, m, s, add);
        if (!*add) {
            *pre = z;
            return;
        }
    }
    int l = 64 - __builtin_clzll(d - 1);
    u128 mm = ((u128(1) << 64) * ((u128(1) << l) - d)) / d + 1;
    *m = u64(mm);
    *s = l - 1;
    *add = true;
}

bool unsigned_magic32(u32 d, u64* m, int* p) {
    for (int sh = 32; sh < 64; ++sh) {
        u128 two = u128(1) << sh;
        u128 mm = (two + d - 1) / d;
        if (mm >= (u128(1) << 32)) break;
        if (mm * d - two <= (u128(1) << (sh - 32))) {
            *m = u64(mm);
            *p = sh;
            return true;
        }
    }
    return false;
}

bool is_boolean(const Inst* v, int depth) {
    if (is_compare(v->op) || v->op == Op::Ovf || v->op == Op::Carry) return true;
    if (v->op == Op::Load && v->boolean && v->mem == Ty::I8 && v->ty == Ty::I32) return true;
    if (v->op == Op::Const) return v->imm == 0 || v->imm == 1;
    if (depth >= 4) return false;
    if (v->op == Op::And)
        return is_boolean(v->ops[0], depth + 1) || is_boolean(v->ops[1], depth + 1);
    if (v->op == Op::Or || v->op == Op::Xor)
        return is_boolean(v->ops[0], depth + 1) && is_boolean(v->ops[1], depth + 1);
    if (v->op == Op::Trunc || v->op == Op::ZExt) return is_boolean(v->ops[0], depth + 1);
    if (v->op == Op::Select) return is_boolean(v->ops[1], depth + 1) && is_boolean(v->ops[2], depth + 1);
    if (v->op == Op::Phi) {
        if (v->ops.size() > 8) return false;
        for (const Inst* o : v->ops)
            if (o != v && !is_boolean(o, depth + 2)) return false;
        return true;
    }
    return false;
}

static i64 signed_imm(const Inst* c) { return c->ty == Ty::I32 ? i64(i32(c->imm)) : c->imm; }

static bool edge_implies(const Inst* v, i64 k, bool at_least, const Block* from, const Block* to) {
    for (int steps = 0; steps < (at_least ? 4 : 1); ++steps) {
        const Inst* br = from->terminator();
        if (br && br->op == Op::CondBr && from->succs.size() == 2 && from->succs[0] != from->succs[1]) {
            const Inst* c = br->ops[0];
            Op op = Op::Eq;
            const Inst* m = compare_with_const(c, v, from->succs[0] == to, op);
            if (m && c->ops[0]->ty == v->ty && c->ops[1]->ty == v->ty) {
                i64 mv = signed_imm(m);
                if (at_least) {
                    if ((op == Op::Sge || op == Op::Eq) && mv >= k) return true;
                    if (op == Op::Sgt && mv >= k - 1) return true;
                    if ((op == Op::Ult || op == Op::Ule) && mv >= 0 && k <= 0) return true;
                } else if (((op == Op::Sle || op == Op::Eq) && mv <= k)
                           || ((op == Op::Slt || op == Op::Ult) && i64(u64(mv) - 1) <= k
                               && (op == Op::Slt || mv >= 1))
                           || (op == Op::Ule && mv >= 0 && mv <= k)) {
                    return true;
                }
            }
        }
        if (from->preds.size() != 1) return false;
        to = from;
        from = from->preds[0];
    }
    return false;
}

struct NonNegative {
    Inst* v;
    bool this_trip;
};
static bool known_non_negative(Inst* v, int depth, Vec<NonNegative>& assumed);

static bool known_bound(Inst* v, i64 k, bool upper, int depth, Vec<Pair<Inst*, i64>>& assumed) {
    constexpr i64 lim = i64{1} << 40;
    if (depth > (upper ? 6 : 8) || (!upper && (k <= -lim || k >= lim))) return false;
    if (v->is_const()) return upper ? signed_imm(v) <= k : signed_imm(v) >= k;
    if (!upper && k <= 0) {
        Vec<NonNegative> a;
        if (known_non_negative(v, depth + 1, a)) return true;
    }
    if (v->op == Op::Add && v->ty == v->ops[0]->ty && (v->ops[1]->is_const() || (!upper && v->ops[0]->is_const()))) {
        usize ci = v->ops[1]->is_const() ? 1 : 0;
        i64 c = signed_imm(v->ops[ci]), kc = 0;
        if (((upper ? c > 0 : c < 0) || v->nsw) && c > -lim && c < lim && !__builtin_sub_overflow(k, c, &kc))
            return known_bound(v->ops[1 - ci], kc, upper, depth + 1, assumed);
        return false;
    }
    if (v->op == Op::Phi) {
        for (auto& [p, pk] : assumed)
            if (p == v && (upper ? pk <= k : pk >= k)) return true;
        if (v->block->preds.size() != v->ops.size()) return false;
        usize mark = assumed.size();
        assumed.push_back({v, k});
        for (usize j = 0; j < v->ops.size(); ++j) {
            auto edge = [&] { return edge_implies(v->ops[j], k, !upper, v->block->preds[j], v->block); };
            if (upper ? !edge() && !known_bound(v->ops[j], k, true, depth + 1, assumed)
                      : !known_bound(v->ops[j], k, false, depth + 1, assumed) && !edge()) {
                assumed.resize(mark);
                return false;
            }
        }
        return true;
    }
    return false;
}

static bool known_non_negative(Inst* v, int depth, Vec<NonNegative>& assumed) {
    if (depth > 8) return false;
    if (contains(assumed, v, &NonNegative::v)) return true;
    if (is_compare(v->op)) return true;
    switch (v->op) {
        case Op::Const: return v->imm >= 0;
        case Op::ZExt:
        case Op::ZExt8:
        case Op::ZExt16: return true;
        case Op::Load: return ty_size(v->mem) < 4 && !v->mem_signed;
        case Op::Shr:
            return v->ops[1]->is_const() && (v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63)) >= 1;
        case Op::And:
            return known_non_negative(v->ops[0], depth + 1, assumed)
                || known_non_negative(v->ops[1], depth + 1, assumed);
        case Op::URem:
            if (v->ops[1]->is_const() && v->ops[1]->imm > 0) return true;
            [[fallthrough]];
        case Op::Or:
        case Op::Sar:
        case Op::UDiv:
            return known_non_negative(v->ops[0], depth + 1, assumed)
                && (v->op != Op::Or || known_non_negative(v->ops[1], depth + 1, assumed));
        case Op::SDiv:
        case Op::SRem:
            return v->ops[1]->is_const() && v->ops[1]->imm > 0 && known_non_negative(v->ops[0], depth + 1, assumed);
        case Op::Shl:
            return v->nsw && v->ops[1]->is_const() && known_non_negative(v->ops[0], depth + 1, assumed);
        case Op::Add:
            if (v->ops[1]->is_const() && signed_imm(v->ops[1]) < 0 && v->ty == v->ops[0]->ty) {
                Vec<Pair<Inst*, i64>> pairs;
                if (known_bound(v->ops[0], i64(0 - u64(signed_imm(v->ops[1]))), false, depth + 1, pairs))
                    return true;
            }
            if (!v->nsw && v->ops[1]->is_const() && signed_imm(v->ops[1]) > 0 && v->ty == v->ops[0]->ty
                && known_non_negative(v->ops[0], depth + 1, assumed)) {
                Vec<Pair<Inst*, i64>> pairs;
                i64 top = v->ty == Ty::I32 ? INT32_MAX : INT64_MAX;
                if (known_bound(v->ops[0], top - signed_imm(v->ops[1]), true, depth + 1, pairs)) return true;
            }
            [[fallthrough]];
        case Op::Mul:
            return v->nsw && known_non_negative(v->ops[0], depth + 1, assumed)
                && known_non_negative(v->ops[1], depth + 1, assumed);
        case Op::Select: {
            Inst* c = v->ops[0];
            Inst* y = nullptr;
            int arm = 0;
            if ((c->op == Op::Slt || c->op == Op::Sge) && c->ops[1]->is_const(0))
                y = c->ops[0], arm = c->op == Op::Slt ? 2 : 1;
            else if ((c->op == Op::Sgt || c->op == Op::Sle) && c->ops[1]->is_const(-1))
                y = c->ops[0], arm = c->op == Op::Sle ? 2 : 1;
            if (!y || y->is_const()) arm = 0;
            for (int k = 1; k <= 2; ++k) {
                usize mark = assumed.size();
                if (k == arm) assumed.push_back({y, true});
                bool ok = known_non_negative(v->ops[k], depth + 1, assumed);
                assumed.resize(mark);
                if (!ok) return false;
            }
            return true;
        }
        case Op::Phi: {
            Vec<Pair<usize, Inst*>> hidden;
            for (usize j = 0; j < assumed.size(); ++j)
                if (assumed[j].v && assumed[j].this_trip) hidden.push_back({j, assumed[j].v}), assumed[j].v = nullptr;
            usize mark = assumed.size();
            assumed.push_back({v, false});
            bool ok = true;
            for (usize j = 0; j < v->ops.size() && ok; ++j)
                ok = known_non_negative(v->ops[j], depth + 1, assumed)
                    || (v->block->preds.size() == v->ops.size()
                        && edge_implies(v->ops[j], 0, true, v->block->preds[j], v->block));
            if (!ok) assumed.resize(mark);
            for (auto [j, a] : hidden) assumed[j].v = a;
            return ok;
        }
        default: return false;
    }
}
static bool known_non_negative(Inst* v) {
    Vec<NonNegative> assumed;
    return known_non_negative(v, 0, assumed);
}

static bool known_non_zero(const Inst* v, int depth = 0) {
    if (v->is_const()) return v->imm != 0;
    if (v->op == Op::StrAddr || v->op == Op::Alloca) return true;
    if (depth > 3) return false;
    if (v->op == Op::Or) return known_non_zero(v->ops[0], depth + 1) || known_non_zero(v->ops[1], depth + 1);
    return false;
}

static u64 known_umax_if(const Inst* c, bool holds, const Inst* x, u64 m) {
#if FTLC_CUDA
    if (!machine.tuned_for_cpus || !is_int_compare(c->op) || !c->ops[1]->is_const()) return m;
    if (x->ty != Ty::I32 && x->ty != Ty::I64) return m;
#else
    if (!is_int_compare(c->op) || !c->ops[1]->is_const() || (x->ty != Ty::I32 && x->ty != Ty::I64)) return m;
#endif
    const Inst* y = c->ops[0];
    if ((x->op == Op::SExt || x->op == Op::ZExt) && x->ops[0]->ty == Ty::I32 && y != x) {
        const u64 low = known_umax_if(c, holds, x->ops[0], min(m, u64{0xFFFFFFFFu}));
        return x->op == Op::ZExt || low <= u64(INT32_MAX) ? min(m, low) : m;
    }
    const u64 all = x->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu, k = u64(c->ops[1]->imm) & all;
    const Op op = holds ? c->op : inverted_compare(c->op);
    if (op == Op::Eq && !k && y->op == Op::And && y->ops[0] == x && y->ops[1]->is_const()) return min(m, ~u64(y->ops[1]->imm) & all);
    if (y != x) return m;
    const bool positive = m <= all >> 1;
    if (op == Op::Sgt || op == Op::Sge) return k <= all >> 1 || (op == Op::Sgt && k == all) ? min(m, all >> 1) : m;
    if (op == Op::Ule || (op == Op::Sle && positive && k <= all >> 1)) return min(m, k);
    if (k && (op == Op::Ult || (op == Op::Slt && positive && k <= all >> 1))) return min(m, k - 1);
    return m;
}
u64 known_umax(const Inst* v, int depth) {
    u64 all = v->ty == Ty::I64 ? ~u64{0} : v->ty == Ty::I32 ? 0xFFFFFFFFu : v->ty == Ty::I16 ? 0xFFFFu : 0xFFu;
    if (depth > 6) return all;
    if (is_compare(v->op)) return 1;
    switch (v->op) {
        case Op::Const: return u64(v->imm) & all;
        case Op::ZExt: return known_umax(v->ops[0], depth + 1) & 0xFFFFFFFFu;
        case Op::SExt: {
            u64 m = known_umax(v->ops[0], depth + 1);
#if FTLC_CUDA
            return v->ops[0]->ty == Ty::I32 && m <= u64(INT32_MAX) && machine.tuned_for_cpus ? m : all;
#else
            return v->ops[0]->ty == Ty::I32 && m <= u64(INT32_MAX) ? m : all;
#endif
        }
        case Op::ZExt8: return 0xFF;
        case Op::ZExt16: return 0xFFFF;
#if FTLC_CUDA
        case Op::Call:
            if (v->callee && v->callee->ptx && v->ty == Ty::I32) [[unlikely]] return ptx_umax(v->callee->ptx, all);
            return all;
#endif
        case Op::Trunc: return min(known_umax(v->ops[0], depth + 1), all);
        case Op::And: return min(known_umax(v->ops[0], depth + 1), known_umax(v->ops[1], depth + 1));
        case Op::Select:
            return max(known_umax_if(v->ops[0], true, v->ops[1], known_umax(v->ops[1], depth + 1)),
                       known_umax_if(v->ops[0], false, v->ops[2], known_umax(v->ops[2], depth + 1)));
        case Op::Sar: {
            u64 x = known_umax(v->ops[0], depth + 1);
            return v->ops[1]->is_const() && x <= all >> 1 ? x >> (v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63)) : all;
        }
        case Op::Load: return v->mem_signed ? all : v->mem == Ty::I8 ? 0xFFu : v->mem == Ty::I16 ? 0xFFFFu : all;
        case Op::UDiv:
            return v->ops[1]->is_const() && (u64(v->ops[1]->imm) & all) != 0
                ? known_umax(v->ops[0], depth + 1) / (u64(v->ops[1]->imm) & all)
                : all;
        case Op::URem:
            return v->ops[1]->is_const() && (u64(v->ops[1]->imm) & all) != 0
                ? min(known_umax(v->ops[0], depth + 1), (u64(v->ops[1]->imm) & all) - 1)
                : all;
        case Op::Shr:
            return v->ops[1]->is_const() ? known_umax(v->ops[0], depth + 1) >> (v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63))
                                         : all;
        case Op::Shl: {
            u64 m = known_umax(v->ops[0], depth + 1);
            int c = v->ops[1]->is_const() ? int(v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63)) : 0;
            return v->ops[1]->is_const() && m <= all >> c ? m << c : all;
        }
        case Op::Or: {
            u64 m = max(known_umax(v->ops[0], depth + 1), known_umax(v->ops[1], depth + 1));
            return m ? ~u64{0} >> __builtin_clzll(m) & all : 0;
        }
        case Op::MulHU:
            return v->ty == Ty::I64 && v->ops[1]->is_const()
                ? u64((u128(known_umax(v->ops[0], depth + 1)) * u64(v->ops[1]->imm)) >> 64)
                : all;
        case Op::Popcnt: {
            u64 m = known_umax(v->ops[0], depth + 1);
            return m ? u64(64 - __builtin_clzll(m)) : 0;
        }
        case Op::VToInt: {
            bool wide = v->ops[0]->ty == Ty::V256;
            switch (static_cast<VToIntKind>(v->imm & ~vtest_lane_mask)) {
                case VToIntKind::MoveMaskB: return wide ? 0xFFFFFFFFu : 0xFFFFu;
                case VToIntKind::MoveMaskPs: return wide ? 0xFFu : 0xFu;
                case VToIntKind::MoveMaskPd: return wide ? 0xFu : 0x3u;
                case VToIntKind::PTestZ:
                case VToIntKind::PTestC:
                case VToIntKind::PTestNzc: return 1;
                default: return all;
            }
        }
        default: return all;
    }
}

static u64 known_umax_mul(const Inst* v, int depth = 0) {
    if (depth > 4 || (v->ty != Ty::I64 && v->ty != Ty::I32)) return known_umax(v);
    u64 all = v->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
    if (v->op == Op::Mul && v->ops[1]->is_const() && v->ops[1]->imm > 0) {
        u64 m = known_umax_mul(v->ops[0], depth + 1), c = u64(v->ops[1]->imm) & all, r;
        return __builtin_mul_overflow(m, c, &r) || r > all ? all : r;
    }
    if (v->op == Op::Shr && v->ops[1]->is_const())
        return known_umax_mul(v->ops[0], depth + 1) >> (v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63));
    if (v->op == Op::Trunc) return min(known_umax_mul(v->ops[0], depth + 1), all);
    return known_umax(v);
}

struct BytePerm {
    const Inst* leaf = nullptr;
    i8 src[8];
};
static bool byte_perm(const Inst* v, int nb, int depth, BytePerm& out) {
    auto as_leaf = [&] {
        out.leaf = v;
        for (int j = 0; j < nb; ++j) out.src[j] = i8(j);
        return true;
    };
#if FTLC_CUDA
    const int max_depth = machine.tuned_for_cpus ? nb + 2 : 6;
    if (depth >= max_depth || v->ops.empty() || v->ty != (nb == 8 ? Ty::I64 : Ty::I32)) return as_leaf();
#else
    if (depth >= nb + 2 || v->ops.empty() || v->ty != (nb == 8 ? Ty::I64 : Ty::I32)) return as_leaf();
#endif
    auto sh = [&](int& bytes) {
        if (!v->ops[1]->is_const()) return false;
        i64 c = v->ops[1]->imm;
        if (c <= 0 || c >= nb * 8 || (c & 7)) return false;
        bytes = int(c / 8);
        return true;
    };
    BytePerm a;
    int n;
    switch (v->op) {
        case Op::And: {
            if (!v->ops[1]->is_const()) return as_leaf();
            u64 m = u64(v->ops[1]->imm);
            for (int j = 0; j < nb; ++j) {
                u64 byte = (m >> (8 * j)) & 0xFF;
                if (byte != 0 && byte != 0xFF) return as_leaf();
            }
            if (!byte_perm(v->ops[0], nb, depth + 1, a)) return false;
            out.leaf = a.leaf;
            for (int j = 0; j < nb; ++j) out.src[j] = ((m >> (8 * j)) & 0xFF) ? a.src[j] : -1;
            return true;
        }
        case Op::Shl:
        case Op::Shr:
        case Op::Rotl:
            if (!sh(n)) return as_leaf();
            if (!byte_perm(v->ops[0], nb, depth + 1, a)) return false;
            out.leaf = a.leaf;
            for (int j = 0; j < nb; ++j) {
                int from = v->op == Op::Shl ? j - n : v->op == Op::Shr ? j + n : (j - n + nb) % nb;
                out.src[j] = from < 0 || from >= nb ? -1 : a.src[from];
            }
            return true;
        case Op::Or: {
            BytePerm c;
            if (!byte_perm(v->ops[0], nb, depth + 1, a) || !byte_perm(v->ops[1], nb, depth + 1, c)) return false;
            auto all_zero = [&](const BytePerm& q) {
                for (int j = 0; j < nb; ++j)
                    if (q.src[j] >= 0) return false;
                return true;
            };
            if (all_zero(a)) a.leaf = c.leaf;
            if (all_zero(c)) c.leaf = a.leaf;
            if (a.leaf != c.leaf) return depth == 0 ? false : as_leaf();
            out.leaf = a.leaf;
            for (int j = 0; j < nb; ++j) {
                if (a.src[j] >= 0 && c.src[j] >= 0) {
                    if (a.src[j] != c.src[j]) return depth == 0 ? false : as_leaf();
                    out.src[j] = a.src[j];
                } else {
                    out.src[j] = a.src[j] >= 0 ? a.src[j] : c.src[j];
                }
            }
            return true;
        }
        default: return as_leaf();
    }
}
static Inst* match_bswap(Inst* root) {
    auto permutes = [](const Inst* o) {
        return o->op == Op::And || o->op == Op::Or || o->op == Op::Shl || o->op == Op::Shr || o->op == Op::Rotl;
    };
    if (root->op == Op::Or && (!permutes(root->ops[0]) || !permutes(root->ops[1]))) return nullptr;
    int nb = root->ty == Ty::I64 ? 8 : 4;
    BytePerm p;
    if (!byte_perm(root, nb, 0, p) || p.leaf == root) return nullptr;
    for (int j = 0; j < nb; ++j)
        if (p.src[j] != nb - 1 - j) return nullptr;
    return const_cast<Inst*>(p.leaf);
}

[[gnu::noinline]] static Inst* match_popcount(const Inst* root) {
    u64 wm = root->ty == Ty::I64 ? ~0ull : 0xFFFFFFFFull;
    int w = root->ty == Ty::I64 ? 64 : 32;
    auto is_c = [wm](const Inst* v, u64 c) { return v->is_const() && (u64(v->imm) & wm) == (c & wm); };
    auto shr_of = [&](const Inst* v, int s) -> const Inst* {
        return (v->op == Op::Shr || v->op == Op::Sar) && is_c(v->ops[1], s) ? v->ops[0] : nullptr;
    };
    auto and_of = [&](const Inst* v, u64 m) -> const Inst* {
        if (v->op != Op::And) return nullptr;
        return is_c(v->ops[1], m) ? v->ops[0] : is_c(v->ops[0], m) ? v->ops[1] : nullptr;
    };
    auto pair_sum = [&](const Inst* v, u64 m, int s) -> const Inst* {
        if (v->op != Op::Add) return nullptr;
        for (int j = 0; j < 2; ++j) {
            const Inst* a = and_of(v->ops[j], m);
            const Inst* t = and_of(v->ops[1 - j], m);
            if (a && t && shr_of(t, s) == a) return a;
        }
        return nullptr;
    };
    auto fold_add = [&](const Inst* v, int s) -> const Inst* {
        if (v->op != Op::Add) return nullptr;
        for (int j = 0; j < 2; ++j)
            if (shr_of(v->ops[1 - j], s) == v->ops[j]) return v->ops[j];
        return nullptr;
    };
    const Inst* s3 = nullptr;
    if (root->op == Op::And) {
        u64 m = u64(root->ops[1]->imm) & wm;
        if (m > 0xFF || (m & (w == 64 ? 0x7F : 0x3F)) != (w == 64 ? 0x7Fu : 0x3Fu))
            return nullptr;
        const Inst* v = root->ops[0];
        for (int s = w / 2; v && s >= 8; s /= 2) v = fold_add(v, s);
        s3 = v;
    } else if (root->ops[0]->op == Op::Mul && is_c(root->ops[0]->ops[1], 0x0101010101010101ull)
               && is_c(root->ops[1], w - 8)) {
        s3 = root->ops[0]->ops[0];
    }
    if (!s3) return nullptr;
    const Inst* s2 = pair_sum(s3, 0x0F0F0F0F0F0F0F0Full, 4);
    if (!s2) {
        const Inst* a = and_of(s3, 0x0F0F0F0F0F0F0F0Full);
        s2 = a ? fold_add(a, 4) : nullptr;
    }
    const Inst* s1 = s2 ? pair_sum(s2, 0x3333333333333333ull, 2) : nullptr;
    if (!s1) return nullptr;
    if (const Inst* x = pair_sum(s1, 0x5555555555555555ull, 1)) return const_cast<Inst*>(x);
    if (s1->op != Op::Sub) return nullptr;
    const Inst* t = and_of(s1->ops[1], 0x5555555555555555ull);
    return t && shr_of(t, 1) == s1->ops[0] ? s1->ops[0] : nullptr;
}

[[gnu::always_inline]] static inline bool no_simplify_rule(Op op) {
#define FTL_NO_RULE(b) \
    (b(Op::Const) | b(Op::FConst) | b(Op::Arg) | b(Op::Alloca) | b(Op::GlobalAddr) | b(Op::StrAddr) | \
    b(Op::Load) | b(Op::Store) | b(Op::Copy) | b(Op::FFma) | \
    b(Op::Call) | b(Op::Syscall) | b(Op::MemCopy) | b(Op::Splat) | b(Op::VSad) | b(Op::VPack) | b(Op::VLane) | \
    b(Op::VOp) | b(Op::VToInt) | b(Op::VMem) | b(Op::VConst) | b(Op::GOp) | b(Op::Br) | b(Op::CondBr) | b(Op::Ret) | \
    b(Op::Unreachable))
    return op_in(op, FTL_NO_RULE(op_bit_lo), FTL_NO_RULE(op_bit_hi));
#undef FTL_NO_RULE
}

[[gnu::always_inline]] static inline bool int_rule_op(Op op) {
#define FTL_INT_RULE(b) \
    (b(Op::Add) | b(Op::Sub) | b(Op::Mul) | b(Op::SDiv) | b(Op::UDiv) | b(Op::SRem) | b(Op::URem) | b(Op::And) | \
    b(Op::Or) | b(Op::Xor) | b(Op::Shl) | b(Op::Sar) | b(Op::Shr) | b(Op::MulHS) | b(Op::MulHU) | b(Op::Rotl) | \
    b(Op::Eq) | b(Op::Ne) | b(Op::Slt) | b(Op::Sle) | b(Op::Sgt) | b(Op::Sge) | b(Op::Ult) | b(Op::Ule) | \
    b(Op::Ugt) | b(Op::Uge) | b(Op::SExt) | b(Op::ZExt) | b(Op::UIToF))
    return op_in(op, FTL_INT_RULE(op_bit_lo), FTL_INT_RULE(op_bit_hi));
#undef FTL_INT_RULE
}

[[gnu::always_inline]] static inline bool mul_of_add_const(const Inst* x) {
    return x->op == Op::Mul && x->ops[1]->is_const() && x->ops[0]->op == Op::Add && x->ops[0]->ops[1]->is_const()
           && !x->ops[0]->ops[0]->is_const();
}

[[gnu::always_inline]] static inline bool plain_add(const Inst* i) {
    if (i->op != Op::Add) return false;
    const Inst* x = i->ops[0];
    const Inst* y = i->ops[1];
    return x->op != Op::Add && x->op != Op::Const && !(y->op == Op::Const && mul_of_add_const(x))
           && (y->op == Op::Const ? y->imm != 0 : y->op != Op::Add && y->op != Op::Sub && y->op != Op::Neg)
           && !(x->op == Op::Not && y->op == Op::Const && y->imm == 1);
}

[[gnu::always_inline]] static inline bool bounded_op(Op op) {
#define FTL_BOUNDED(b) \
    (b(Op::ZExt) | b(Op::ZExt8) | b(Op::ZExt16) | b(Op::Trunc) | b(Op::And) | b(Op::Shr) | b(Op::Popcnt) | \
    b(Op::VToInt) | b(Op::UDiv) | b(Op::URem) | b(Op::Load) | b(Op::Eq) | b(Op::Ne) | b(Op::Slt) | b(Op::Sle) | \
    b(Op::Sgt) | b(Op::Sge) | b(Op::Ult) | b(Op::Ule) | b(Op::Ugt) | b(Op::Uge))
    return op_in(op, FTL_BOUNDED(op_bit_lo), FTL_BOUNDED(op_bit_hi));
#undef FTL_BOUNDED
}

static int known_range_compare(const Inst* i) {
    const Inst* x = i->ops[0];
    if (!bounded_op(x->op) || (x->op == Op::Load && (x->mem_signed || (x->mem != Ty::I8 && x->mem != Ty::I16)))) {
        if (i->ops[1]->imm != 0) return -1;
        return i->op == Op::Ult ? 0 : i->op == Op::Uge ? 1 : -1;
    }
    return compare_in_range(i->op, known_umax(x), i->ops[1]->imm, x->ty == Ty::I64);
}

int compare_in_range(Op op, u64 m, i64 imm, bool wide) {
    u64 all = wide ? ~u64{0} : 0xFFFFFFFFu;
    u64 c = u64(imm) & all;
    i64 sc = wide ? imm : i32(c);
    bool nonneg = m <= all >> 1;
    i64 sm = i64(m);
    switch (op) {
        case Op::Eq: return c > m ? 0 : -1;
        case Op::Ne: return c > m ? 1 : -1;
        case Op::Ult: return m < c ? 1 : c == 0 ? 0 : -1;
        case Op::Ule: return m <= c ? 1 : -1;
        case Op::Ugt: return m <= c ? 0 : -1;
        case Op::Uge: return m < c ? 0 : c == 0 ? 1 : -1;
        case Op::Slt: return !nonneg ? -1 : sc > sm ? 1 : sc <= 0 ? 0 : -1;
        case Op::Sle: return !nonneg ? -1 : sc >= sm ? 1 : sc < 0 ? 0 : -1;
        case Op::Sgt: return !nonneg ? -1 : sc >= sm ? 0 : sc < 0 ? 1 : -1;
        case Op::Sge: return !nonneg ? -1 : sc > sm ? 0 : sc <= 0 ? 1 : -1;
        default: return -1;
    }
}

static bool ult_one_as_eq(const Inst* i) {
    const Inst* x = i->ops[0];
    return (i->op == Op::Ult || i->op == Op::Uge) && (u64(i->ops[1]->imm) & 0xFFFFFFFFu) == 1
        && (x->ty == Ty::I64 ? i->ops[1]->imm == 1 : true) && x->op != Op::Phi && x->op != Op::Add;
}

[[gnu::always_inline]] static inline bool plain_compare(const Inst* i) {
    if (!is_int_compare(i->op) || i->ops[0]->op == Op::Const) return false;
    return (i->op != Op::Eq && i->op != Op::Ne && i->op != Op::Sle) || i->ops[1]->op != Op::Const;
}

#if FTLC_CUDA
static int same_distance(const Inst* i) {
    i64 off[2] = {0, 0};
    const Inst* root[2];
#else
static bool offset_of_other(const Inst* i) {
#endif
    for (usize s = 0; s < 2; ++s) {
#if FTLC_CUDA
        const Inst* a = i->ops[s];
        if (a->op == Op::Add && a->ops[1]->is_const()) off[s] = a->ops[1]->imm, a = a->ops[0];
        root[s] = a;
#else
        const Inst *a = i->ops[s], *c = i->ops[1 - s];
        if (c->op == Op::Add && c->ops[0] == a && c->ops[1]->is_const()
            && (a->ty == Ty::I64 ? c->ops[1]->imm != 0 : i32(c->ops[1]->imm) != 0))
            return true;
#endif
    }
#if FTLC_CUDA
    if (root[0] != root[1]) return -1;
    return root[0]->ty == Ty::I64 ? off[0] == off[1] : static_cast<i32>(off[0]) == static_cast<i32>(off[1]);
#else
    return false;
#endif
}

static int sign_test(const Inst* t) {
    if (!t->ops[1]->is_const() || (t->ops[0]->ty != Ty::I32 && t->ops[0]->ty != Ty::I64)) return -1;
    i64 c = t->ops[1]->imm;
    if ((t->op == Op::Slt && c == 0) || (t->op == Op::Sle && c == -1)) return 0;
    return (t->op == Op::Sge && c == 0) || (t->op == Op::Sgt && c == -1) ? 1 : -1;
}

static bool mask_of(const Inst* m, const Inst* x) {
    return m->op == Op::And && m->ops[0] == x && m->ops[1]->is_const() && !x->is_const();
}

[[gnu::noinline]] static int fold_compare_of_parts(Function& f, Block* b, usize k, Inst* i) {
    Inst *x = i->ops[0], *y = i->ops[1];
    if ((i->op == Op::Ugt || i->op == Op::Ule) ? x->op == Op::Sub && x->ops[0] == y
        : (i->op == Op::Ult || i->op == Op::Uge) && y->op == Op::Sub && y->ops[0] == x) {
        usize s = i->op == Op::Ugt || i->op == Op::Ule ? 0 : 1;
        set_operand(i, s, i->ops[s]->ops[1]);
        return 0;
    }
    if ((i->op != Op::Eq && i->op != Op::Ne) || (!mask_of(x, y) && !mask_of(y, x))) return -1;
    usize s = mask_of(x, y) ? 0 : 1;
    Inst *m = i->ops[s], *o = i->ops[1 - s];
    auto ib = IRBuilder(f).at_index(b, k);
    Inst* rest = ib.make(Op::And, o->ty, {o, ib.constant(o->ty, ~m->ops[1]->imm)});
    set_operands(i, {rest, ib.constant(o->ty, 0)});
    return 3;
}

#if FTLC_CUDA
static int compare_of_exact_sums(const Inst* i) {
    if (i->op != Op::Slt && i->op != Op::Sle && i->op != Op::Sgt && i->op != Op::Sge) return -1;
    const Inst* base[2];
    i64 off[2] = {};
    for (usize k = 0; k < 2; ++k) {
        base[k] = i->ops[k];
        if (base[k]->op == Op::Add && base[k]->nsw && base[k]->ops[1]->is_const()) {
            off[k] = signed_imm(base[k]->ops[1]);
            base[k] = base[k]->ops[0];
        }
    }
    if (base[0] != base[1]) return -1;
    switch (i->op) {
        case Op::Slt: return off[0] < off[1];
        case Op::Sle: return off[0] <= off[1];
        case Op::Sgt: return off[0] > off[1];
        default: return off[0] >= off[1];
    }
}

#endif
bool fold_known_compares(Function& f) {
    bool changed = false;
    for (Block* b : f.blocks) {
        for (usize k = 0;; ++k) {
            {
                Inst* const* v = b->insts.data();
                usize n = b->insts.size();
                while (k < n && !is_int_compare(v[k]->op)) ++k;
                if (k >= n) break;
            }
            Inst* i = b->insts[k];
            Inst* x = i->ops[0];
            if (x->ty != Ty::I32 && x->ty != Ty::I64) continue;
            if (x == i->ops[1]) {
                bool eq = i->op == Op::Eq || i->op == Op::Sle || i->op == Op::Sge || i->op == Op::Ule || i->op == Op::Uge;
                become_const(i, eq);
                changed = true;
#if FTLC_CUDA
            } else if ((i->op == Op::Eq || i->op == Op::Ne) && same_distance(i) >= 0) {
                become_const(i, (i->op == Op::Eq) == (same_distance(i) == 1));
#else
            } else if ((i->op == Op::Eq || i->op == Op::Ne) && offset_of_other(i)) {
                become_const(i, i->op == Op::Ne);
#endif
                changed = true;
            } else if ((i->op == Op::Ne || i->op == Op::Eq) && is_compare(x->op) && is_compare(i->ops[1]->op)) {
                Inst* y = i->ops[1];
                if (int sx = sign_test(x), sy = sign_test(y); sx >= 0 && sy >= 0 && x->ops[0]->ty == y->ops[0]->ty) {
                    Ty t = x->ops[0]->ty;
                    auto ib = IRBuilder(f).at_index(b, k);
                    Inst* d = ib.make(Op::Xor, t, {x->ops[0], y->ops[0]});
                    set_operands(i, {d, ib.constant(t, 0)});
                    i->set_op((i->op == Op::Eq) == (sx == sy) ? Op::Sge : Op::Slt);
                    k += 2;
                    changed = true;
                    continue;
                }
                if (i->op == Op::Eq) {
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* d = ib.make(Op::Xor, Ty::I32, {x, i->ops[1]});
                    set_operands(i, {d, ib.entry_const(Ty::I32, 1)});
                }
                i->set_op(Op::Xor);
                changed = true;
            } else if (i->ops[1]->op == Op::Const && x->op != Op::Const) {
                if (int r = known_range_compare(i); r >= 0) {
                    become_const(i, r);
                    changed = true;
                } else if ((i->op == Op::Slt || i->op == Op::Sge) && i->ops[1]->imm == 0 && known_non_negative(x)) {
                    become_const(i, i->op == Op::Sge);
                    changed = true;
                } else if ((x->op == Op::Sar || x->op == Op::Shr || x->op == Op::And)
                           && (i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->imm == 0 && x->ops[1]->is_const()
                           && x->ops[1]->imm == (x->op == Op::And ? (x->ty == Ty::I64 ? INT64_MIN : INT32_MIN)
                                                                  : (x->ty == Ty::I64 ? 63 : 31))) {
                    i->set_op(i->op == Op::Ne ? Op::Slt : Op::Sge);
                    set_operand(i, 0, x->ops[0]);
                    changed = true;
                } else if (ult_one_as_eq(i)) {
                    i->set_op(i->op == Op::Ult ? Op::Eq : Op::Ne);
                    set_operand(i, 1, IRBuilder(f).at_index(b, k).constant(x->ty, 0));
                    ++k;
                    changed = true;
                }
#if FTLC_CUDA
            } else if (int r = compare_of_exact_sums(i); r >= 0) {
                become_const(i, r);
                changed = true;
#endif
            } else if (int n = i->ops[1]->op != Op::Const ? fold_compare_of_parts(f, b, k, i) : -1; n >= 0) {
                k += usize(n);
                changed = true;
            }
        }
    }
    return changed;
}

[[gnu::always_inline]] static inline bool fp_rule_op(Op op) {
#define FTL_FP_RULE(b) \
    (b(Op::FAdd) | b(Op::FSub) | b(Op::FMul) | b(Op::FDiv) | b(Op::FNeg) | b(Op::FEq) | b(Op::FNe) | \
    b(Op::FLt) | b(Op::FLe) | b(Op::FGt) | b(Op::FGe) | b(Op::FRound32) | b(Op::FTrunc) | b(Op::FExt) | \
    b(Op::FToSI) | b(Op::FRound) | b(Op::FSqrt) | b(Op::Bitcast))
    return op_in(op, FTL_FP_RULE(op_bit_lo), FTL_FP_RULE(op_bit_hi));
#undef FTL_FP_RULE
}

static bool range_test(const Inst* v, bool negated, const Inst* want, const Inst*& x, u64& lo, u64& n) {
    Op eq = negated ? Op::Ne : Op::Eq, lt = negated ? Op::Uge : Op::Ult;
    if (v->ops.size() != 2 || !v->ops[1]->is_const() || (v->ops[0]->ty != Ty::I32 && v->ops[0]->ty != Ty::I64))
        return false;
    u64 mask = v->ops[0]->ty == Ty::I32 ? 0xFFFFFFFFull : ~0ull;
    u64 c = u64(v->ops[1]->imm) & mask;
    const Inst* a = v->ops[0];
    if (v->op == eq) {
        x = a, lo = c, n = 1;
    } else if (v->op == lt && c > 0) {
        n = c;
        if (a->op == Op::Add && a->ops[1]->is_const() && (!want || a->ops[0] == want))
            x = a->ops[0], lo = (0 - u64(a->ops[1]->imm)) & mask;
        else x = a, lo = 0;
    } else {
        return false;
    }
    return (!want || x == want) && lo + n - 1 >= lo && lo + n - 1 <= mask;
}

static thread_local OfferedUses* offered_uses;
static thread_local const bool* simplify_changed;
[[gnu::noinline]] static void count_uses(const Function& f, Vec<u32>& nuses) {
    if (OfferedUses* o = offered_uses) {
        o->asked = true;
        if (!*simplify_changed && o->counts.size() == usize(f.next_id)) {
            nuses.swap(o->counts);
            if (verify_memos()) [[unlikely]] {
                Vec<u32> again;
                count_operand_uses(f, again);
                if (again != nuses) fatal("internal: {}: offered use counts differ from a recount", f.name);
            }
            return;
        }
    }
    count_operand_uses(f, nuses);
}

static Inst* merge_range_tests(Function& f, Block* b, usize& k, Inst* i, Vec<u32>& nuses) {
    bool neg = i->op == Op::And;
    const Inst *x, *y;
    u64 lo1, n1, lo2, n2;
    if (!range_test(i->ops[0], neg, nullptr, x, lo1, n1) || !range_test(i->ops[1], neg, x, y, lo2, n2)) {
        if (!range_test(i->ops[1], neg, nullptr, x, lo2, n2) || !range_test(i->ops[0], neg, x, y, lo1, n1))
            return nullptr;
    }
    if (nuses.empty()) count_uses(f, nuses);
    auto single = [&](const Inst* v) { return usize(v->id) < nuses.size() && nuses[v->id] == 1; };
    if (!single(i->ops[0]) || !single(i->ops[1])) return nullptr;
    if (lo2 < lo1) swap(lo1, lo2), swap(n1, n2);
    u64 gap = lo2 - lo1;
    bool separated = gap > n1;
    if (separated && (n1 != n2 || (gap & (gap - 1)))) return nullptr;
    u64 n = separated ? n1 : max(lo1 + n1 - 1, lo2 + n2 - 1) - lo1 + 1;
    Ty t = x->ty;
    if (n == 0 || n > (t == Ty::I32 ? 0xFFFFFFFFull : ~0ull)) return nullptr;
    Inst* base = const_cast<Inst*>(x);
    auto ib = IRBuilder(f).at(b, k);
    if (separated && n == 1 && !(lo1 & gap)) {
        base = ib.make(Op::And, t, {base, ib.constant(t, i64(~gap))});
        return ib.make(neg ? Op::Ne : Op::Eq, Ty::I32, {base, ib.constant(t, i64(lo1))});
    }
    if (lo1) base = ib.make(Op::Add, t, {base, ib.constant(t, i64(0 - lo1))});
    if (separated) base = ib.make(Op::And, t, {base, ib.constant(t, i64(~gap))});
    return ib.make(neg ? Op::Uge : Op::Ult, Ty::I32, {base, ib.constant(t, i64(n))});
}

[[gnu::noinline]] static bool fold_bitfield_chain(Function& f, Block* b, usize& k, Inst* i, const Vec<u32>& nuses) {
    Inst* a = i->ops[0];
    if ((i->ty != Ty::I32 && i->ty != Ty::I64) || a->ty != i->ty || a->ops[0]->is_const()) return false;
    i64 c1 = a->ops[1]->imm, c2 = i->ops[1]->imm;
    if (a->op == i->op) {
        set_operands(i, {a->ops[0], IRBuilder(f).at(b, k).constant(i->ty, i->op == Op::And ? c1 & c2 : c1 | c2)});
        return true;
    }
    if (i->op == Op::And && a->op == Op::Or && (c2 & ~c1 & (i->ty == Ty::I32 ? i64{0xFFFFFFFF} : i64{-1})) == 0) {
        become_const(i, wrap_to(i->ty, c2));
        return true;
    }
    if (i->op != Op::And || a->op != Op::Or || a->ops[0]->op != Op::And || !a->ops[0]->ops[1]->is_const()
        || usize(a->id) >= nuses.size())
        return false;
    u32 others = 0;
    if (a->block == b && nuses[a->id] > 1)
        for (usize j = k, steps = 0; j-- > 0 && steps < 16 && b->insts[j] != a; ++steps) {
            const Inst* u = b->insts[j];
            others += u->op == Op::Store && u->ops[1] == a && u->ops[0] != a;
        }
    if (nuses[a->id] != 1 + others) return false;
    auto ib = IRBuilder(f).at(b, k);
    Inst* m = ib.make(Op::And, i->ty, {a->ops[0]->ops[0], ib.constant(i->ty, a->ops[0]->ops[1]->imm & c2)});
    i->set_op(Op::Or);
    set_operands(i, {m, ib.constant(i->ty, c1 & c2)});
    return true;
}

static bool result_word(const Inst* v) {
    const Inst* c = v->op == Op::CallHi ? v->ops[0] : v;
    return c->op == Op::Call && c->callee && c->callee->reg_ret && !c->callee->naked_asm;
}
static u64 result_word_padding(const Inst* v) {
    if (!result_word(v)) return 0;
    const Inst* c = v->op == Op::CallHi ? v->ops[0] : v;
    u64 used = 0;
    for (const Function::RetPiece& p : c->callee->ret_pieces)
        if (p.offset / 8 == (v == c ? 0 : 1)) {
            u64 n = ty_size(p.mem);
            used |= (n >= 8 ? ~u64{0} : (u64{1} << n * 8) - 1) << p.offset % 8 * 8;
        }
    return ~used;
}

static u64 known_zero_bits(const Inst* v, int depth = 0) {
    if (v->is_const()) return ~u64(v->imm);
#if FTLC_CUDA
    if (v->op == Op::Alloca) return (v->align() - 1) | u64{1} << 62;
#else
    if (v->op == Op::Alloca) return v->align() - 1;
#endif
    if (v->ty != Ty::I32 && v->ty != Ty::I64) return 0;
    if (v->op == Op::Call || v->op == Op::CallHi) return result_word_padding(v);
    if (v->op == Op::ZExt8 || (v->op == Op::Load && v->mem == Ty::I8 && !v->mem_signed)) return ~u64{0xff};
    if (v->op == Op::ZExt16 || (v->op == Op::Load && v->mem == Ty::I16 && !v->mem_signed)) return ~u64{0xffff};
#if FTLC_CUDA
    if (v->op == Op::ZExt && v->ops[0]->ty == Ty::I32)
        return ~u64{0xFFFFFFFF} | (depth > 4 ? 0 : known_zero_bits(v->ops[0], depth + 1));
#endif
    if (depth > 4 || v->ops.size() != 2) return 0;
    int w = v->ty == Ty::I64 ? 64 : 32;
    u64 high = w == 64 ? 0 : ~u64{0} << 32;
    auto s = [&] { return int(v->ops[1]->imm & (w - 1)); };
    switch (v->op) {
        case Op::And: return known_zero_bits(v->ops[0], depth + 1) | known_zero_bits(v->ops[1], depth + 1);
        case Op::Or:
        case Op::Xor: return known_zero_bits(v->ops[0], depth + 1) & known_zero_bits(v->ops[1], depth + 1);
        case Op::Add:
        case Op::Sub:
        case Op::Mul: {
            u64 z0 = known_zero_bits(v->ops[0], depth + 1), z1 = known_zero_bits(v->ops[1], depth + 1);
            int a = std::countr_one(z0), b = std::countr_one(z1);
            auto below = [&](int n) { return n >= w ? ~u64{0} : (u64{1} << n) - 1; };
            if (v->op == Op::Mul) return below(a + b);
            return v->op == Op::Add ? z0 & z1 & below(max(a, b)) : z0 & below(b);
        }
        case Op::Shl:
            return v->ops[1]->is_const() ? known_zero_bits(v->ops[0], depth + 1) << s() | ((u64{1} << s()) - 1) : 0;
        case Op::Shr:
            return v->ops[1]->is_const() ? (known_zero_bits(v->ops[0], depth + 1) | high) >> s() | ~(~u64{0} >> s())
                                         : 0;
        default: return 0;
    }
}

struct BitField {
    Inst* r;
    u64 m;
    int sh;
};
static BitField bit_field(Inst* v, Replacer& rep, const Block* at, usize p, int depth = 0) {
    auto in = [&](Inst* x) {
        x = rep.resolve(x);
        if (!at || x->op != Op::Phi || x->block != at) return x;
        at = nullptr;
        return rep.resolve(x->ops[p]);
    };
    v = in(v);
    u64 w = v->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
    Op op = v->op;
    if (op == Op::Bitcast && depth < 6) {
        Inst* x = in(v->ops[0]);
        if (Inst* d = x->op == Op::FTrunc ? in(x->ops[0]) : nullptr; d && d->op == Op::FExt) x = in(d->ops[0]);
        if (x->op == Op::Bitcast && x->ops[0]->ty == v->ty) return bit_field(x->ops[0], rep, at, p, depth + 1);
    }
    bool by_const = v->ops.size() == 2 && v->ops[1]->is_const();
    if (depth == 6
        || !(op == Op::Trunc || op == Op::ZExt || op == Op::ZExt8 || op == Op::ZExt16
             || (by_const && (op == Op::And || op == Op::Shr || op == Op::Shl))))
        return {v, w, 0};
    BitField f = bit_field(v->ops[0], rep, at, p, depth + 1);
    int c = by_const ? int(v->ops[1]->imm & (v->ty == Ty::I64 ? 63 : 31)) : 0;
    switch (op) {
        case Op::And: f.m &= u64(v->ops[1]->imm); break;
        case Op::Shr: f.sh += c, f.m >>= c; break;
        case Op::Shl:
            if (c > f.sh) return {v, w, 0};
            f.sh -= c, f.m <<= c;
            break;
        case Op::ZExt8: f.m &= 0xFF; break;
        case Op::ZExt16: f.m &= 0xFFFF; break;
        default: f.m &= 0xFFFFFFFFu; break;
    }
    f.m &= w;
    return f;
}

static bool may_reassemble(const Inst* i) {
#define FTL_FIELD(b)                                                                                                   \
    (b(Op::Trunc) | b(Op::ZExt) | b(Op::ZExt8) | b(Op::ZExt16) | b(Op::And) | b(Op::Shr) | b(Op::Shl) | b(Op::Bitcast) \
     | b(Op::Or) | b(Op::Phi))
    auto field = [](const Inst* v) { return op_in(v->op, FTL_FIELD(op_bit_lo), FTL_FIELD(op_bit_hi)); };
#undef FTL_FIELD
    return !i->ops[0]->is_const() && !i->ops[1]->is_const() && (field(i->ops[0]) || field(i->ops[1]));
}

[[gnu::noinline]] static Inst* reassembled(Function& f, Block* b, usize& k, Inst* i, Replacer& rep) {
    SmallVec<Inst*, 8> leaves, work = {i};
    for (int n = 0; !work.empty(); ++n) {
        Inst* v = rep.resolve(work.back());
        work.pop_back();
        if (v->op != Op::Or || v->ty != i->ty) leaves.push_back(v);
#if FTLC_CUDA
        else if (n >= 16) return nullptr;
#else
        else if (n == 16) return nullptr;
#endif
        else work.push_back(v->ops[0]), work.push_back(v->ops[1]);
    }
    u64 w = i->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
    Block* at = nullptr;
    auto root = [&](usize p) -> Inst* {
        Inst* r = nullptr;
        u64 m = 0;
        for (Inst* v : leaves) {
            BitField bf = bit_field(v, rep, at, p);
            if (bf.sh || (r && bf.r != r)) return nullptr;
            r = bf.r, m |= bf.m;
        }
        return r->ty == i->ty && (~m & w & ~result_word_padding(r)) == 0 ? r : nullptr;
    };
    for (Inst* v : leaves) {
        Inst* x = bit_field(v, rep, nullptr, 0).r;
        for (int n = 0; n < 2 && (x->op == Op::Bitcast || x->op == Op::FTrunc); ++n)
            x = rep.resolve(x->ops[0]);
        if (result_word(x) || x->op == Op::Arg || x->op == Op::Load) return root(0);
        if (x->op == Op::Phi) {
            if (Inst* r = root(0)) return r;
            at = x->block;
            break;
        }
    }
    if (!at || at->preds.size() > 8) return nullptr;
    SmallVec<Inst*, 8> rs;
    for (usize p = 0; p < at->preds.size(); ++p)
        if (Inst* r = root(p)) rs.push_back(r);
        else return nullptr;
    Inst* phi = f.new_inst(Op::Phi, i->ty);
    at->insert_at(0, phi);
    if (at == b) ++k;
    for (Inst* r : rs) add_operand(phi, r);
    return phi;
}

static bool is_sign_splat(const Inst* v, int w) {
    return (v->op == Op::Sub && v->ops[0]->is_const(0) && known_umax(v->ops[1]) <= 1)
        || (v->op == Op::Neg && known_umax(v->ops[0]) <= 1)
        || (v->op == Op::Sar && v->ops[1]->is_const() && (v->ops[1]->imm & (w - 1)) == w - 1);
}

static bool computed_from(const Inst* v, const Vec<const Inst*>& from, int depth) {
    if (contains(from, v)) return true;
    if (depth == 0 || v->op == Op::Phi) return false;
    for (const Inst* o : v->ops)
        if (!o->is_const() && computed_from(o, from, depth - 1)) return true;
    return false;
}
static void inputs_of(const Inst* v, Vec<const Inst*>& out, int depth) {
    if (v->is_const() || contains(out, v)) return;
    out.push_back(v);
    if (depth == 0 || v->op == Op::Phi) return;
    for (const Inst* o : v->ops) inputs_of(o, out, depth - 1);
}

[[gnu::noinline]] static bool drop_undemanded_operand(Function& f, Block* b, usize& k, Inst* i, Replacer& rep,
                                                      Vec<u32>& nuses) {
    if (i->ty != Ty::I32 && i->ty != Ty::I64) return false;
    int w = i->ty == Ty::I64 ? 64 : 32, sh = 0, best_sh = 0;
    u64 c = u64(i->ops[1]->imm), mask = w == 64 ? ~u64{0} : 0xFFFFFFFFu;
    Inst *y = i->ops[0], *best = nullptr;
    if (!y->is_const() && (known_zero_bits(y) & c & mask) == (c & mask)) {
        set_operand(i, 0, IRBuilder(f).at(b, k).constant(i->ty, 0));
        return true;
    }
    if (y->op == Op::Shr && y->ops[1]->is_const() && y->ty == i->ty) {
        int t = int(y->ops[1]->imm & (w - 1));
        Inst* m = rep.resolve(y->ops[0]);
        if (is_sign_splat(m, w) && t > 0 && ((c & mask) >> (w - t)) == 0) {
            set_operand(i, 0, m);
            return true;
        }
    }
    for (int n = 0; n < 16 && y->ty == i->ty && y->ops.size() == 2; ++n) {
        if (y->op == Op::Shr && y->ops[1]->is_const()) {
            sh += int(y->ops[1]->imm & (w - 1));
            if (sh >= w) break;
            y = rep.resolve(y->ops[0]);
            continue;
        }
        if (y->op != Op::Xor && y->op != Op::Or) break;
        u64 need = c << sh & mask;
        auto drops = [&](const Inst* o) { return (known_zero_bits(o) & need) == need; };
        int j = drops(y->ops[1]) ? 1 : drops(y->ops[0]) ? 0 : -1;
        if (j < 0) break;
        Inst *keep = rep.resolve(y->ops[1 - j]), *drop = rep.resolve(y->ops[j]);
        if (nuses.empty()) count_uses(f, nuses);
        if (usize(y->id) >= nuses.size() || nuses[y->id] != 1) {
            Vec<const Inst*> from;
            inputs_of(keep, from, 5);
            bool cond_const =
                drop->op == Op::And && drop->ops[1]->is_const() && is_sign_splat(rep.resolve(drop->ops[0]), w);
            if (!cond_const || !computed_from(drop, from, 6)) break;
        }
        y = best = keep;
        best_sh = sh;
    }
    if (!best) return false;
    if (best_sh) {
        IRBuilder ib = IRBuilder(f).at(b, k);
        best = ib.make(Op::Shr, i->ty, {best, ib.constant(i->ty, best_sh)});
    }
    set_operand(i, 0, best);
    return true;
}

static Inst* peel_undemanded(Inst* v, u64 need, Replacer& rep) {
    for (int n = 0; n < 8 && v->ops.size() == 2; ++n) {
        Inst *a = rep.resolve(v->ops[0]), *c = rep.resolve(v->ops[1]);
        if (a->ty != v->ty || c->ty != v->ty) break;
        if (v->op == Op::Or || v->op == Op::Xor) {
            auto zero = [&](const Inst* o) { return !o->is_const() && (known_zero_bits(o) & need) == need; };
            if (zero(c)) v = a;
            else if (zero(a)) v = c;
            else break;
        } else if (v->op == Op::And && c->is_const() && (u64(c->imm) & need) == need) {
            v = a;
        } else {
            break;
        }
    }
    return v;
}

[[gnu::noinline]] static bool peel_demanded_operands(Function& f, Block* b, usize& k, Inst* i, Replacer& rep, Vec<u32>& nuses) {
    Inst* x = rep.resolve(i->ops[0]);
    if (x->ty != Ty::I64 && x->ty != Ty::I32) return false;
    u64 mask = x->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
    auto used = [&](const Inst* v) {
        if (usize(v->id) < nuses.size()) ++nuses[v->id];
    };
    if (i->op == Op::Shr) {
        if (x->ty != i->ty) return false;
        u64 need = mask << (i->ops[1]->imm & (x->ty == Ty::I64 ? 63 : 31)) & mask;
        Inst* p = peel_undemanded(x, need, rep);
        if (p == x) return false;
        set_operand(i, 0, p);
        used(p);
        return true;
    }
    if (x->ty != Ty::I64 || i->ty != Ty::I32) return false;
    u64 need = 0xFFFFFFFFu;
    Inst* p = peel_undemanded(x, need, rep);
    if (p != x) {
        set_operand(i, 0, p);
        used(p);
        return true;
    }
    if (x->op != Op::Or && x->op != Op::Xor && x->op != Op::And) return false;
    if (nuses.empty()) count_uses(f, nuses);
    if (usize(x->id) >= nuses.size() || nuses[x->id] != 1) return false;
    Inst* o[2];
    bool changed = false;
    for (usize j = 0; j < 2; ++j) {
        o[j] = rep.resolve(x->ops[j]);
        if (o[j]->is_const()) continue;
        Inst* q = peel_undemanded(o[j], need, rep);
        if (q != o[j] && q->ty == o[j]->ty) o[j] = q, changed = true;
    }
    if (!changed) return false;
    Inst* n = IRBuilder(f).at(b, k).make(x->op, x->ty, {o[0], o[1]});
    used(o[0]), used(o[1]);
    if (nuses.size() <= usize(n->id)) nuses.resize(usize(n->id) + 1, 0);
    nuses[n->id] = 1;
    set_operand(i, 0, n);
    return true;
}

static int shr_tree(IRBuilder* ib, Inst*& v, int t, int w, Replacer& rep, Vec<u32>& nuses, int depth) {
    Ty ty = v->ty;
    auto made = [&](Inst* n) {
        if (nuses.size() <= usize(n->id)) nuses.resize(usize(n->id) + 1, 0);
        nuses[n->id] = 1;
        return n;
    };
    bool single = usize(v->id) < nuses.size() && nuses[v->id] == 1;
    u64 mask = w == 64 ? ~u64{0} : 0xFFFFFFFFu;
    if (v->is_const()) {
        if (ib) v = ib->constant(ty, i64((u64(v->imm) & mask) >> t));
        return 0;
    }
    if ((v->op == Op::Xor || v->op == Op::Or) && single && depth < 6) {
        Inst *a = rep.resolve(v->ops[0]), *b = rep.resolve(v->ops[1]);
        int n = shr_tree(ib, a, t, w, rep, nuses, depth + 1) + shr_tree(ib, b, t, w, rep, nuses, depth + 1);
        if (ib) v = made(ib->make(v->op, ty, {a, b}));
        return n;
    }
    if (v->op == Op::Shr && v->ops[1]->is_const() && int(v->ops[1]->imm & (w - 1)) + t < w) {
        if (ib) {
            Inst* st = ib->constant(ty, (v->ops[1]->imm & (w - 1)) + t);
            v = made(ib->make(Op::Shr, ty, {rep.resolve(v->ops[0]), st}));
        }
        return single ? 0 : 1;
    }
    if (v->op == Op::And && v->ops[1]->is_const() && is_sign_splat(rep.resolve(v->ops[0]), w)) {
        if (ib) {
            u64 c = u64(v->ops[1]->imm) & mask;
            v = made(ib->make(Op::And, ty, {rep.resolve(v->ops[0]), ib->constant(ty, i64(c >> t))}));
        }
        return single ? 0 : 1;
    }
    if (ib) v = made(ib->make(Op::Shr, ty, {v, ib->constant(ty, t)}));
    return 1;
}

[[gnu::noinline]] static bool fold_constant_shift(Function& f, Block* b, usize& k, Inst* i, Replacer& rep,
                                                  Vec<u32>& nuses) {
    if (i->ty != Ty::I32 && i->ty != Ty::I64) return false;
    int w = i->ty == Ty::I64 ? 64 : 32;
    int t = int(i->ops[1]->imm & (w - 1));
    Inst* x = i->ops[0];
    if (t == 0 || x->ty != i->ty || x->ops.size() != 2 || (x->op == i->op && !x->ops[1]->is_const())) return false;
    if (nuses.empty()) count_uses(f, nuses);
    IRBuilder ib = IRBuilder(f).at(b, k);
    if (x->op == i->op && x->ops[1]->is_const()) {
        if (usize(x->id) >= nuses.size() || nuses[x->id] != 1) return false;
        int st = int(x->ops[1]->imm & (w - 1)) + t;
        i->nsw = i->nsw && x->nsw;
        set_operands(i, {rep.resolve(x->ops[0]), ib.constant(i->ty, min(st, w - 1))});
        return true;
    }
    if (i->op != Op::Shr || (x->op != Op::Xor && x->op != Op::Or)) return false;
    Inst* v = x;
    if (usize(x->id) >= nuses.size() || nuses[x->id] != 1 || shr_tree(nullptr, v, t, w, rep, nuses, 0) > 1)
        return false;
    Inst *l = rep.resolve(x->ops[0]), *r = rep.resolve(x->ops[1]);
    shr_tree(&ib, l, t, w, rep, nuses, 1);
    shr_tree(&ib, r, t, w, rep, nuses, 1);
    i->set_op(x->op);
    set_operands(i, {l, r});
    return true;
}

static bool replaced(Replacer& rep, Inst* i, Inst* v) {
    rep.set(i, v);
    kill(i);
    return true;
}

[[gnu::noinline]] static usize next_rule_candidate(Block* b, usize k, Replacer& rep) {
    Inst* const* v = b->insts.data();
    usize n = b->insts.size();
    if (rep.to.empty()) {
        while (k < n && (no_simplify_rule(v[k]->op) || plain_add(v[k]) || plain_compare(v[k]))) ++k;
    } else {
        for (; k < n; ++k) {
            rep.resolve_ops(v[k]);
            if (!no_simplify_rule(v[k]->op) && !plain_add(v[k]) && !plain_compare(v[k])) break;
        }
    }
    return k;
}

bool range_pair_one_bit_apart(const Inst* p, const Inst* q, Inst** x, i64* lo, i64* bit, i64* c) {
    if (p->op != Op::Ule || q->op != Op::Ule || !p->ops[1]->is_const() || !q->ops[1]->is_const()
        || p->ops[1]->imm != q->ops[1]->imm)
        return false;
    auto low = [](const Inst* d, Inst*& v, i64& l) {
        if (d->ops.size() != 2 || !d->ops[1]->is_const() || (d->op != Op::Sub && d->op != Op::Add)
            || (d->ty != Ty::I32 && d->ty != Ty::I64))
            return false;
        v = d->ops[0];
        l = d->op == Op::Sub ? d->ops[1]->imm : i64(0ull - u64(d->ops[1]->imm));
        return true;
    };
    Inst *x1, *x2;
    i64 l1, l2;
    i64 n = p->ops[1]->imm;
    if (!low(p->ops[0], x1, l1) || !low(q->ops[0], x2, l2) || x1 != x2 || l1 == l2 || n < 0 || n >= (1 << 30)
        || l1 < 0 || l2 < 0 || l1 >= (1 << 30) || l2 >= (1 << 30))
        return false;
    i64 l = min(l1, l2), b = max(l1, l2) - l;
    if ((b & (b - 1)) != 0 || (l & b) != 0 || l / b != (l + n) / b) return false;
    *x = x1, *lo = l, *bit = b, *c = n;
    return true;
}

static bool value_where_equal(const Inst* e, const Inst* x, const Inst* y, i64 v) {
    if (x->is_const()) swap(x, y);
    if ((e->op == Op::Sub || e->op == Op::Xor) && v == 0
        && ((e->ops[0] == x && e->ops[1] == y) || (e->ops[0] == y && e->ops[1] == x)))
        return true;
    if (!y->is_const() || x->is_const() || x->ty != e->ty) return false;
    bool wide = e->ty == Ty::I64;
    auto same = [&](i64 a) { return wide ? a == v : i32(a) == i32(v); };
    if (e == x) return same(y->imm);
    i64 r;
    if (e->ops.size() != 2 || !int_rule_op(e->op) || is_compare(e->op)) return false;
    if (e->ops[0] == x && e->ops[1]->is_const())
        return fold_int_binary(e->op, y->imm, e->ops[1]->imm, wide, r) && same(r);
    return e->ops[1] == x && e->ops[0]->is_const() && fold_int_binary(e->op, e->ops[0]->imm, y->imm, wide, r)
        && same(r);
}

[[gnu::always_inline]] static inline bool self_part_candidate(const Inst* i) {
    Op a = i->ops.size() == 2 ? i->ops[0]->op : Op::Const, c = i->ops.size() == 2 ? i->ops[1]->op : Op::Const;
    switch (i->op) {
        case Op::Sub: return a == Op::Sub || c == Op::Sub;
        case Op::Or:
        case Op::Xor: return a == Op::Not || c == Op::Not || a == Op::And || c == Op::And;
#if FTLC_CUDA
        case Op::And: return a == Op::Not || c == Op::Not || a == Op::Or || c == Op::Or;
#else
        case Op::And: return a == Op::Or || c == Op::Or;
#endif
        default: return false;
    }
}

[[gnu::noinline]] static Inst* fold_self_parts(Function& f, Block* b, usize& k, Inst* i) {
    Inst *x = i->ops[0], *y = i->ops[1];
    switch (i->op) {
        case Op::Sub:
            if (y->op == Op::Sub && y->ops[0] == x) return y->ops[1];
            if (x->op == Op::Sub && x->ops[0] == y) {
                i->set_op(Op::Neg);
                i->nsw = false;
                set_operands(i, {x->ops[1]});
                return i;
            }
            return nullptr;
        case Op::Or:
        case Op::Xor:
        case Op::And:
            for (usize s = 0; s < 2; ++s) {
                Inst *p = i->ops[s], *q = i->ops[1 - s];
#if FTLC_CUDA
                if (p->op == Op::Not && p->ops[0] == q)
                    return IRBuilder(f).at(b, k).constant(i->ty, i->op == Op::And ? 0 : -1);
#else
                if (i->op != Op::And && p->op == Op::Not && p->ops[0] == q)
                    return IRBuilder(f).at(b, k).constant(i->ty, -1);
#endif
                Op absorbing = i->op == Op::Or ? Op::And : Op::Or;
                if (i->op != Op::Xor && p->op == absorbing && (p->ops[0] == q || p->ops[1] == q))
                    return q;
            }
            return nullptr;
        default: return nullptr;
    }
}

struct HalfPairs {
    Vec<Pair<const Inst*, const Inst*>> pairs;
    Vec<Inst*> made;
};
static const Inst* low_source(const Inst* t) {
    if (t->ty == Ty::I64) return t;
    return t->op == Op::Trunc && t->ops[0]->ty == Ty::I64 ? t->ops[0] : nullptr;
}
static const Inst* high_source(const Inst* u) {
    if (u->op == Op::Trunc && u->ops[0]->ty == Ty::I64) u = u->ops[0];
    if ((u->op == Op::Shr || u->op == Op::Sar) && u->ty == Ty::I64 && u->ops[1]->is_const(32))
        return u->ops[0];
    return nullptr;
}
static const Inst* half_core(const Inst* v) {
    if (v->op == Op::Trunc && v->ops[0]->ty == Ty::I64) return v->ops[0];
    return v->op == Op::ZExt && v->ops[0]->ty == Ty::I32 ? v->ops[0] : v;
}
static bool halves_pair(const Inst* t, const Inst* u, HalfPairs& hp) {
    t = half_core(t), u = half_core(u);
    if (const Inst* x = low_source(t); x && x == high_source(u)) return true;
    if (t->is_const() && u->is_const()) return true;
    if (t->op != Op::Phi || u->op != Op::Phi || t->block != u->block) return false;
    for (const auto& [a, c] : hp.pairs)
        if (a == t && c == u) return true;
    if (hp.pairs.size() >= 16) return false;
    hp.pairs.push_back({t, u});
    for (usize k = 0; k < t->ops.size(); ++k)
        if (!halves_pair(t->ops[k], u->ops[k], hp)) return false;
    return true;
}
static Inst* join_halves(Function& f, Block* b, usize& k, Inst* t, Inst* u, HalfPairs& hp) {
    t = const_cast<Inst*>(half_core(t)), u = const_cast<Inst*>(half_core(u));
    if (const Inst* x = low_source(t); x && x == high_source(u)) return const_cast<Inst*>(x);
    if (t->is_const() && u->is_const()) {
        i64 v = i64((u64(u->imm) << 32) | u32(u64(t->imm)));
        return IRBuilder(f).at(b, k).entry_const(Ty::I64, v);
    }
    usize at = 0;
    while (hp.pairs[at].first != t || hp.pairs[at].second != u) ++at;
    if (hp.made.size() <= at) hp.made.resize(at + 1, nullptr);
    if (hp.made[at]) return hp.made[at];
    Inst* phi = f.new_inst(Op::Phi, Ty::I64);
    t->block->insert_at(0, phi);
    if (t->block == b) ++k;
    hp.made[at] = phi;
    for (usize j = 0; j < t->ops.size(); ++j) add_operand(phi, nullptr);
    for (usize j = 0; j < t->ops.size(); ++j) set_operand(phi, j, join_halves(f, b, k, t->ops[j], u->ops[j], hp));
    return phi;
}
[[gnu::noinline]] static Inst* fold_rejoined_halves(Function& f, Block* b, usize& k, Inst* i) {
    for (usize s = 0; s < 2; ++s) {
        Inst *p = i->ops[s], *q = i->ops[1 - s];
        if (q->op != Op::Shl || !q->ops[1]->is_const(32)) continue;
        Inst* u = q->ops[0];
        if (u->op == Op::ZExt && u->ops[0]->ty == Ty::I32) u = u->ops[0];
        Inst* t = nullptr;
        if (p->op == Op::ZExt && p->ops[0]->ty == Ty::I32) t = p->ops[0];
        else if (p->op == Op::And && p->ops[1]->is_const(0xffffffffll)) t = p->ops[0];
        if (!t) continue;
        HalfPairs hp;
        if (halves_pair(t, u, hp)) return join_halves(f, b, k, t, u, hp);
    }
    return nullptr;
}

[[gnu::noinline]] static int fold_compares_of_one_value(Function& f, Block* b, usize& k, Inst* i, Replacer& rep) {
    Inst* p = i->ops[0];
    Inst* q = i->ops[1];
    bool is_or = i->op == Op::Or;
    auto replace = [&](Inst* v) {
        if (!v) v = IRBuilder(f).at_index(b, k++).constant(Ty::I32, is_or);
        return replaced(rep, i, v), 2;
    };
    auto pred = [](Op o) { return int(o) - int(Op::Eq); };
    Op qop = same_value(p->ops[0], q->ops[0]) && same_value(p->ops[1], q->ops[1]) ? q->op
             : same_value(p->ops[0], q->ops[1]) && same_value(p->ops[1], q->ops[0]) ? mirrored_compare(q->op)
                                                                                    : Op::Const;
    if (qop != Op::Const) {
        static constexpr u8 outcomes[] = {2, 5, 4, 6, 1, 3, 4, 6, 1, 3};
        auto order = [](int o) { return o < 2 ? 0 : o < 6 ? 1 : 2; };
        int s = order(pred(p->op)) | order(pred(qop));
        int m = is_or ? outcomes[pred(p->op)] | outcomes[pred(qop)] : outcomes[pred(p->op)] & outcomes[pred(qop)];
        if (s == 3) return 0;
        if (m == (is_or ? 7 : 0)) return replace(nullptr);
        for (int o = 0; o < 10; ++o)
            if (outcomes[o] == m && (order(o) == 0 || order(o) == s)) {
                i->set_op(static_cast<Op>(int(Op::Eq) + o));
                set_operands(i, {p->ops[0], p->ops[1]});
                return 1;
            }
        return 0;
    }
    auto split = [](const Inst* c, const Inst*& x, Op& op, i64& kv) {
        bool left = c->ops[0]->is_const();
        x = c->ops[left], op = left ? mirrored_compare(c->op) : c->op;
        if (!c->ops[!left]->is_const() || x->is_const()) return false;
        kv = c->ops[!left]->imm;
        return true;
    };
    const Inst *x, *y;
    Op pop, op2;
    i64 pk, qk;
    if (!split(p, x, pop, pk) || !split(q, y, op2, qk) || x != y || (x->ty != Ty::I32 && x->ty != Ty::I64)) return 0;
    bool wide = x->ty == Ty::I64;
    for (int s = 0; s < 2; ++s) {
        int r = s ? implied_by_range(op2, qk, !is_or, pop, pk, wide)
                  : implied_by_range(pop, pk, !is_or, op2, qk, wide);
        if (r == is_or) return replace(nullptr);
        if (r >= 0) return replace(s ? q : p);
    }
    return 0;
}

static void count_value_uses(const Function& f, Vec<u32>& value_uses) {
    if (!value_uses.empty()) return;
    value_uses.assign(usize(f.next_id), 0);
    for (Inst* u : insts_of(f))
        if (u->op != Op::CondBr)
            for (Inst* o : u->ops)
                if (usize(o->id) < value_uses.size()) ++value_uses[o->id];
}
[[gnu::noinline]] static bool fold_compare_pair(Function& f, Block* b, usize& k, Inst* i, Vec<u32>& value_uses) {
    Inst* p = i->ops[0];
    Inst* q = i->ops[1];
    if (!is_int_compare(q->op) || !p->ops[1]->is_const() || !q->ops[1]->is_const()) return false;
    Inst* x;
    i64 lo, bit, c;
    if (i->op == Op::Or && range_pair_one_bit_apart(p, q, &x, &lo, &bit, &c)) {
        auto ib = IRBuilder(f).at(b, k);
        Ty xt = x->ty;
        Inst* m = ib.make(Op::And, xt, {x, ib.constant(xt, ~bit)});
        Inst* d = lo ? ib.make(Op::Sub, xt, {m, ib.constant(xt, lo)}) : m;
        i->set_op(Op::Ule);
        set_operands(i, {d, ib.constant(xt, c)});
        return true;
    }
    if (p->ops[0]->ty != q->ops[0]->ty || p->ops[0] == q->ops[0]
        || (p->ops[0]->ty != Ty::I32 && p->ops[0]->ty != Ty::I64))
        return false;
    auto kind = [](const Inst* t) {
        i64 v = t->ops[1]->imm;
        if (v == 0) return t->op == Op::Eq ? 0 : t->op == Op::Ne ? 1 : t->op == Op::Slt ? 2 : t->op == Op::Sge ? 3 : -1;
        if (v == -1) return t->op == Op::Sle ? 2 : t->op == Op::Sgt ? 3 : -1;
        return -1;
    };
    int kp = kind(p), kq = kind(q);
    if (kp != kq || kp < 0) return false;
    bool is_or = i->op == Op::Or;
    Op comb, cmp;
    if (kp == 0 && !is_or) comb = Op::Or, cmp = Op::Eq;
    else if (kp == 1 && is_or) comb = Op::Or, cmp = Op::Ne;
    else if (kp == 2) comb = is_or ? Op::Or : Op::And, cmp = Op::Slt;
    else if (kp == 3) comb = is_or ? Op::And : Op::Or, cmp = Op::Sge;
    else return false;
    count_value_uses(f, value_uses);
    auto uses = [&](const Inst* v) { return usize(v->id) < value_uses.size() ? value_uses[v->id] : 0u; };
    if (uses(p) != 1 || uses(q) != 1) return false;
    if (uses(i) == 0 && (uses(p->ops[0]) != 1 || uses(q->ops[0]) != 1)) return false;
    x = p->ops[0];
    Inst* y = q->ops[0];
    auto ib = IRBuilder(f).at(b, k);
    Inst* v = ib.make(comb, x->ty, {x, y});
    i->set_op(cmp);
    set_operands(i, {v, ib.constant(x->ty, 0)});
    return true;
}

static void from_quotient(IRBuilder& ib, Inst* i, Inst* x, i64 c, Inst* q) {
    if (i->op == Op::SDiv || i->op == Op::UDiv) i->set_op(Op::Add), set_operands(i, {q, ib.constant(i->ty, 0)});
    else i->set_op(Op::Sub), set_operands(i, {x, ib.make(Op::Mul, i->ty, {q, ib.constant(i->ty, c)})});
}

static u64 shifted_test_mask(const Inst* a) {
    if (a->op != Op::And || !a->ops[1]->is_const() || (a->ty != Ty::I32 && a->ty != Ty::I64)) return 0;
    const Inst* s = a->ops[0];
    if ((s->op != Op::Shr && s->op != Op::Sar) || s->ty != a->ty || !s->ops[1]->is_const()) return 0;
    i64 w = a->ty == Ty::I64 ? 64 : 32, sh = s->ops[1]->imm;
    if (sh <= 0 || sh >= w) return 0;
    u64 m = u64(a->ops[1]->imm), from_x = ~u64{0} >> (64 - (w - sh));
    if (s->op == Op::Sar && (m & ~from_x & (~u64{0} >> (64 - w)))) return 0;
    m = (m & from_x) << sh;
    return w == 64 && m > INT32_MAX ? 0 : m;
}

static Inst* decided_arm(const Inst* i) {
    const Inst* s = i->ops[0];
    bool phi = s->op == Op::Phi;
    if (phi && s->ops.size() == 1) return s->ops[0];
    if ((s->op != Op::Select && (!phi || s->ops.size() != 2)) || !i->ops[1]->is_const()) return nullptr;
    i64 k3 = i->ops[1]->imm;
    auto through = [](Block* p) {
        return p->insts.size() == 1 && p->preds.size() == 1 && p->succs.size() == 1 ? p->preds[0] : p;
    };
    for (usize a = 0; a < 2; ++a) {
        Inst *ka = s->ops[phi ? a : 1 + a], *x = s->ops[phi ? 1 - a : 2 - a];
        const Inst* c = s->ops[0];
        bool on_true = a == 0;
        if (!ka->is_const() || ka->is_const(k3)) continue;
        if (phi) {
            Block *j = s->block, *pk = j->preds[a], *px = j->preds[1 - a], *d = through(pk);
            Block *sk = pk == d ? j : pk, *sx = px == d ? j : px;
            if (d->insts.back()->op != Op::CondBr || (px != d && through(px) != d) || sk == sx) continue;
            on_true = d->succs[0] == sk;
            if (d->succs[on_true ? 1 : 0] != sx || d->succs[on_true ? 0 : 1] != sk) continue;
            c = d->insts.back()->ops[0];
        }
        if (c->op == (on_true ? Op::Eq : Op::Ne) && c->ops[0] == x && c->ops[1]->is_const()
            && !c->ops[1]->is_const(k3))
            return x;
    }
    return nullptr;
}

bool simplify(Function& f, bool lower_div, OfferedUses* offered) {
    Replacer rep(f);
    bool changed = false;
    if (offered) offered->asked = false;
    offered_uses = offered, simplify_changed = &changed;
    Vec<u32> nuses, value_uses;
    auto single_use = [&](const Inst* v) {
        if (nuses.empty()) count_uses(f, nuses);
        return usize(v->id) < nuses.size() && nuses[v->id] == 1;
    };
    struct Quotient {
        Inst* x;
        i64 c;
        Inst* q;
        Block* b;
        Ty ty;
        bool sgn;
    };
    Vec<Quotient> quotients;
    Vec<Pair<const Inst*, u64>> lowered_max;
    auto umax = [&](const Inst* v) {
        for (const auto& [w, m] : lowered_max)
            if (w == v && !v->dead) return m;
        return known_umax(v);
    };
    auto find_quotient = [&](Inst* x, i64 c, Ty ty, bool sgn, Block* b) -> Inst* {
        bool doms = f.dom_epoch == f.cfg_epoch;
        for (const Quotient& e : quotients)
            if (e.x == x && e.c == c && e.ty == ty && e.sgn == sgn && !e.q->dead
                && (e.b == b || (doms && dominates(e.b, b))))
                return e.q;
        return nullptr;
    };
    Vec<u8> neg_users;
    auto absorbs_negation = [&](const Inst* v) {
        if (neg_users.empty()) {
            neg_users.assign(usize(f.next_id), 2);
            for (Inst* i : insts_of(f))
                for (usize k = 0; k < i->ops.size(); ++k) {
                    usize id = usize(i->ops[k]->id);
                    if (id >= neg_users.size()) continue;
                    bool ok = (i->ty == Ty::F64 && (i->op == Op::FAdd || (i->op == Op::FSub && k == 1)))
                        || (i->op == Op::Store && k == 1);
                    if (!ok) neg_users[id] = 0;
                    else if (neg_users[id] == 2) neg_users[id] = 1;
                }
        }
        return usize(v->id) < neg_users.size() && neg_users[v->id] == 1;
    };
    auto iv_increment = [&](const Inst* q) {
        const Inst* y = q->ops[0];
        if (y->op != Op::Phi) return false;
        if (!single_use(y)) return false;
        return contains(y->ops, q);
    };
    Vec<Pair<Inst*, Inst*>> muls;
    Vec<u8> tests;
    for (int pass = lower_div ? 0 : 1; pass < 2 && f.may_rem; pass += tests.empty() ? 2 : 1) for (Block* b : f.blocks)
        for (usize k = 0;; ++k) {
            {
                Inst* const* v = b->insts.data();
                usize n = b->insts.size();
                while (k < n && v[k]->op != Op::Eq && v[k]->op != Op::Ne) ++k;
                if (k >= n) break;
            }
            Inst* i = b->insts[k];
            if (Inst* x = pass ? nullptr : decided_arm(i)) {
                if (!single_use(i->ops[0]) && usize(x->id) < nuses.size()) ++nuses[x->id];
                set_operand(i, 0, x);
                changed = true;
            }
            Inst *op0 = i->ops[0], *r = op0->op == Op::Trunc ? op0->ops[0] : op0;
            if ((r->op != Op::SRem && r->op != Op::URem) || !r->ops[1]->is_const() || !i->ops[1]->is_const()
                || (r->ty != Ty::I32 && r->ty != Ty::I64) || (r != op0 && op0->ty != Ty::I32))
                continue;
            int w = r->ty == Ty::I64 ? 64 : 32;
            u64 wmask = w == 64 ? ~u64{0} : 0xffffffffULL, smax = wmask >> 1;
            bool sgn = r->op == Op::SRem;
            i64 c = i->ops[1]->imm, dv = r->ops[1]->imm;
            if (r != op0) c = sgn ? i64{i32(c)} : i64{u32(c)};
            u64 d = (sgn && dv < 0 ? 0 - u64(dv) : u64(dv)) & wmask;
            u64 ac = (sgn && c < 0 ? 0 - u64(c) : u64(c)) & wmask;
            if (d < 2 || (sgn && d > smax + 1) || ac >= d || (r != op0 && d > u64{1} << 31)) continue;
            if (!pass) {
                if (tests.empty()) tests.assign(usize(f.next_id) + 1, 0);
                tests[op0->id] = u8(min(tests[op0->id] + 1, 9));
                continue;
            }
            if (sgn && c && !(d & (d - 1))) {
                if (nuses.empty()) count_uses(f, nuses);
                if (tests.empty() || nuses[op0->id] != tests[op0->id]) continue;
            }
            auto ib = IRBuilder(f).at(b, k);
            auto cst = [&](u64 v) { return ib.constant(r->ty, i64(v & wmask)); };
            if (!(d & (d - 1))) {
                u64 m = d - 1, keep = sgn && c ? (smax + 1) | m : m;
                u64 want = c < 0 ? (smax + 1) | (c & m) : c;
                set_operands(i, {ib.make(Op::And, r->ty, {r->ops[0], cst(keep)}), cst(want)});
                changed = true;
                continue;
            }
            if (nuses.empty()) count_uses(f, nuses);
            if (!lower_div || (r != op0 && !single_use(r)) || nuses[op0->id] != tests[op0->id] || tests[op0->id] > 3)
                continue;
            int sh = __builtin_ctzll(d);
            u64 d0 = d >> sh, inv = d0;
            for (int it = 0; it < 5; ++it) inv *= 2 - d0 * inv;
            bool neg = sgn && c < 0;
            u64 ku = u64(c), bias = neg ? ku * inv : 0 - ku * inv;
            u64 limit = ((sgn ? smax : wmask) + neg - ac) / d;
            if (sgn && !c) {
                u64 a = smax / d0 & ~((u64{1} << sh) - 1);
                bias = a, limit = 2 * a >> sh;
            }
            Inst* xm = nullptr;
            for (auto [rr, m] : muls)
                if (rr == r) xm = m;
            if (!xm) {
                usize n0 = r->block->insts.size();
                auto rb = IRBuilder(f).before(r);
                xm = rb.make(Op::Mul, r->ty, {r->ops[0], rb.constant(r->ty, i64(inv & wmask))});
                if (r->block == b) k += r->block->insts.size() - n0;
                muls.push_back({r, xm});
            }
            Inst* t = neg ? ib.make(Op::Sub, r->ty, {cst(bias), xm})
                          : bias & wmask ? ib.make(Op::Add, r->ty, {xm, cst(bias)}) : xm;
            if (sh) t = ib.make(Op::Rotl, r->ty, {t, cst(u64(w - sh))});
            i->set_op(i->op == Op::Eq ? Op::Ule : Op::Ugt);
            set_operands(i, {t, cst(limit)});
            --nuses[op0->id], --tests[op0->id];
            changed = true;
        }
    f.may_rem = false;
    bool rem_left = false;
    for (Block* b : f.blocks) {
        for (usize k = 0; (k = next_rule_candidate(b, k, rep)) < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op == Op::Phi) {
                Inst* same = nullptr;
                bool uniq = true;
                for (Inst* o : i->ops) {
                    if (o == i || o == same) continue;
                    if (same) {
                        uniq = false;
                        break;
                    }
                    same = o;
                }
                if (uniq && same) {
                    changed = replaced(rep, i, same);
                    continue;
                }
                int truncs = 0;
                if (i->ty == Ty::I32 && (i->ops[0]->op == Op::Trunc || i->ops[0]->is_const()))
                    for (Inst* o : i->ops)
                        if (o->op == Op::Trunc && o->ops[0]->ty == Ty::I64) ++truncs;
                        else if (!o->is_const()) truncs = -1000;
                if (truncs >= 2) {
                    Inst* p = IRBuilder(f).at(b, k).make(Op::Phi, Ty::I64);
                    for (Inst* o : i->ops)
                        add_operand(p, o->is_const() ? IRBuilder(f).at(b, k).entry_const(Ty::I64, o->imm) : o->ops[0]);
                    changed = replaced(rep, i, IRBuilder(f).after_phis(b).make(Op::Trunc, Ty::I32, {p}));
                }
                continue;
            }
            if (i->op == Op::Select && (i->ops[0]->op == Op::Const || i->ops[1] == i->ops[2])) {
                changed = replaced(rep, i, i->ops[0]->op != Op::Const || i->ops[0]->imm ? i->ops[1] : i->ops[2]);
                continue;
            }
            if (const Inst *c = i->op == Op::Select ? i->ops[0] : nullptr, *m = c ? i->ops[2] : nullptr; target_has_neon && c && c->op == Op::FNe
                && c->ops[0] == c->ops[1] && (m->op == Op::FMin || m->op == Op::FMax) && m->ops[0] == i->ops[1] && m->ops[1] == c->ops[0]) {
                Inst *x = c->ops[0], *y = i->ops[1];
                i->set_op(m->op == Op::FMin ? Op::FMinNum : Op::FMaxNum);
                set_operands(i, {x, y});
                changed = true;
                continue;
            }
            if ((i->op == Op::FMin || i->op == Op::FMax)
                && (i->ops[0] == i->ops[1]
                    || (i->ops[0]->op == Op::FConst && i->ops[1]->op == Op::FConst && i->ops[0]->ty == i->ops[1]->ty
                        && std::bit_cast<u64>(i->ops[0]->fimm) == std::bit_cast<u64>(i->ops[1]->fimm)))) {
                changed = replaced(rep, i, i->ops[0]);
                continue;
            }
            if (i->op == Op::Select && i->ty == Ty::I32 && i->ops[0]->ty == Ty::I32 && i->ops[1]->op == Op::Const
                && i->ops[1]->imm == 1 && i->ops[2]->op == Op::Const && i->ops[2]->imm == 0 && is_boolean(i->ops[0])) {
                changed = replaced(rep, i, i->ops[0]);
                continue;
            }
            if (i->op == Op::Select && (i->ty == Ty::I32 || i->ty == Ty::I64)
                && (i->ops[0]->op == Op::Eq || i->ops[0]->op == Op::Ne) && i->ops[0]->ops.size() == 2) {
                bool eq = i->ops[0]->op == Op::Eq;
                Inst* e = i->ops[eq ? 2 : 1];
                if (i->ops[eq ? 1 : 2]->is_const()
                    && value_where_equal(e, i->ops[0]->ops[0], i->ops[0]->ops[1], i->ops[eq ? 1 : 2]->imm)) {
                    changed = replaced(rep, i, e);
                    continue;
                }
            }
            if (i->op == Op::Ovf) {
                Inst* x = i->ops[0];
                Inst* y = i->ops[1];
                bool wide = x->ty == Ty::I64;
                i64 op = i->imm & 3;
                auto is = [](const Inst* v, i64 k) { return v->is_const(k); };
                int v = x->is_const() && y->is_const() ? ovf_of_consts(i->imm, x->imm, y->imm, wide)
                    : is(y, 0) || (op != ovf_sub && is(x, 0)) || (op == ovf_mul && (is(x, 1) || is(y, 1))) ? 0
                                                                                                                 : -1;
                if (v >= 0) {
                    become_const(i, const_imm(Ty::I32, v));
                    changed = true;
                }
                continue;
            }
            if (i->ops.size() == 2 && i->ops[0]->is_const() && i->ops[1]->is_const()) {
                i64 r = 0;
                if (fold_int_binary(i->op, i->ops[0]->imm, i->ops[1]->imm, i->ops[0]->ty == Ty::I64, r)) {
                    become_const(i, const_imm(i->ty, r));
                    changed = true;
                    continue;
                }
            }
#if FTLC_CUDA
            if (machine.shifts_all_out && (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && i->ops[1]->is_const()
                && u32(i->ops[1]->imm) >= (i->ty == Ty::I64 ? 64u : 32u)) [[unlikely]] {
                if (i->op == Op::Sar)
                    set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ops[1]->ty, i->ty == Ty::I64 ? 63 : 31));
                else become_const(i, 0);
                changed = true;
                continue;
            }
#endif
            if (i->ops.size() == 1 && i->ops[0]->is_const()) {
                i64 x = i->ops[0]->imm;
                bool ok = true;
                i64 r = 0;
                switch (i->op) {
                    case Op::SExt:
                    case Op::Trunc: r = i32(x); break;
                    case Op::ZExt: r = u32(x); break;
                    case Op::SExt8: r = i8(x); break;
                    case Op::ZExt8: r = u8(x); break;
                    case Op::SExt16: r = i16(x); break;
                    case Op::ZExt16: r = u16(x); break;
                    case Op::Neg: r = i64(0ull - u64(x)); break;
                    case Op::Not: r = ~x; break;
                    case Op::Bswap:
                        r = i->ty == Ty::I64 ? i64(__builtin_bswap64(u64(x)))
                                             : i32(__builtin_bswap32(u32(x)));
                        break;
                    case Op::Popcnt:
                        r = __builtin_popcountll(i->ty == Ty::I64 ? u64(x) : u32(x));
                        break;
                    case Op::Clz:
                    case Op::Ctz: {
                        u64 ux = i->ty == Ty::I64 ? u64(x) : u32(x);
                        if (!ux && i->imm == 1) {
                            r = i->ty == Ty::I64 ? 64 : 32;
                            break;
                        }
                        if (!ux) {
                            ok = false;
                            break;
                        }
                        r = i->op == Op::Ctz ? __builtin_ctzll(ux) : __builtin_clzll(ux) - (i->ty == Ty::I64 ? 0 : 32);
                        break;
                    }
                    default: ok = false;
                }
                if (ok) {
                    become_const(i, const_imm(i->ty, r));
                    changed = true;
                    continue;
                }
                if (i->op == Op::Bitcast) {
                    become_fconst(i, i->ty == Ty::F32 ? f32_as_f64(std::bit_cast<f32>(u32(x)))
                                                      : std::bit_cast<f64>(x));
                    changed = true;
                    continue;
                }
                if (i->op == Op::SIToF && (!rounding_math || int_to_fp_exact(x, false, i->ty == Ty::F32))) {
                    become_fconst(i, int_to_fp(x, false, i->ty == Ty::F32));
                    changed = true;
                    continue;
                }
            }
            if (i->op == Op::Not && i->ops[0]->op == Op::Add && i->ops[0]->ops[1]->is_const()
                && i->ops[0]->ops[1]->imm == -1) {
                i->set_op(Op::Neg);
                set_operands(i, {i->ops[0]->ops[0]});
                changed = true;
                continue;
            }
            if (i->op == Op::Trunc && (i->ops[0]->op == Op::ZExt || i->ops[0]->op == Op::SExt)
                && i->ops[0]->ops[0]->ty == i->ty) {
                changed = replaced(rep, i, i->ops[0]->ops[0]);
                continue;
            }
            if (i->op == Op::Trunc && i->ty == Ty::I32 && i->ops[0]->op == Op::Ctz && i->ops[0]->imm == 0
                && i->ops[0]->ops[0]->op == Op::ZExt && i->ops[0]->ops[0]->ops[0]->ty == Ty::I32) {
                i->set_op(Op::Ctz);
                set_imm(i, 0);
                set_operands(i, {i->ops[0]->ops[0]->ops[0]});
                changed = true;
                continue;
            }
            if (((i->op == Op::Shr && i->ops[1]->is_const()) || i->op == Op::Trunc)
                && peel_demanded_operands(f, b, k, i, rep, nuses)) {
                changed = true;
                continue;
            }
            if (((i->op == Op::ZExt8 || i->op == Op::SExt8)
                 && (i->ops[0]->op == Op::ZExt8 || i->ops[0]->op == Op::SExt8))
                || ((i->op == Op::ZExt16 || i->op == Op::SExt16)
                    && (i->ops[0]->op == Op::ZExt16 || i->ops[0]->op == Op::SExt16))) {
                set_operand(i, 0, i->ops[0]->ops[0]);
                changed = true;
                continue;
            }
            if (i->op == Op::And && i->ops[1]->is_const() && (i->ty == Ty::I32 || i->ty == Ty::I64)
                && i->ops[0]->ty == i->ty && !i->ops[0]->is_const()) {
                u64 m = known_umax(i->ops[0]), c = u64(i->ops[1]->imm);
                if (i64(c) > 0 && (c & (c + 1)) == 0 && m <= c) {
                    changed = replaced(rep, i, i->ops[0]);
                    continue;
                }
                u64 can = m ? ~u64{0} >> __builtin_clzll(m) : 0;
                u64 all = i->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
                if ((can & c & all) == 0) {
                    changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, 0));
                    continue;
                }
            }
            if ((i->op == Op::Shr || i->op == Op::Sar) && i->ops[1]->is_const()
                && (i->ty == Ty::I32 || i->ty == Ty::I64) && bounded_op(i->ops[0]->op)
                && known_umax(i->ops[0]) >> (i->ops[1]->imm & (i->ty == Ty::I32 ? 31 : 63)) == 0) {
                changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, 0));
                continue;
            }
            if ((i->op == Op::Shr || i->op == Op::Sar) && i->ops[1]->is_const()
                && (i->ops[0]->op == i->op
                    || (i->op == Op::Shr && (i->ops[0]->op == Op::Xor || i->ops[0]->op == Op::Or)))) {
                if (fold_constant_shift(f, b, k, i, rep, nuses)) {
                    changed = true;
                    continue;
                }
            }
            if (i->op == Op::And && i->ops[1]->is_const()
                && (i->ops[0]->op == Op::Xor || i->ops[0]->op == Op::Or || i->ops[0]->op == Op::Shr
                    || i->ops[0]->op == Op::Add || i->ops[0]->op == Op::Mul || i->ops[0]->op == Op::Alloca)
                && drop_undemanded_operand(f, b, k, i, rep, nuses)) {
                changed = true;
                continue;
            }
            if (i->op == Op::And && i->ops[1]->is_const() && i->ops[0]->op == Op::Or && i->ops[0]->ty == i->ty
                && u64(const_imm(i->ty, i64(known_zero_bits(i->ops[0]) | u64(i->ops[1]->imm)))) == ~u64{0}) {
                changed = replaced(rep, i, i->ops[0]);
                continue;
            }
            if (i->op == Op::And && i->ops[1]->is_const() && i->ops[1]->imm >= 0
                && (i->ops[0]->op == Op::ZExt8 || i->ops[0]->op == Op::ZExt16) && i->ops[0]->ops[0]->ty == i->ty
                && i->ops[1]->imm <= (i->ops[0]->op == Op::ZExt8 ? 0xff : 0xffff)) {
                set_operand(i, 0, i->ops[0]->ops[0]);
                changed = true;
                continue;
            }
            if (fp_rule_op(i->op)) {
                if (i->ops.size() == 2 && i->ops[0]->op == Op::FConst && i->ops[1]->op == Op::FConst) {
                    f64 x = i->ops[0]->fimm, y = i->ops[1]->fimm;
                    bool is_f = !is_fcompare(i->op), ok = true;
                    f64 r = 0;
                    i64 c = 0;
                    switch (i->op) {
                        case Op::FAdd: r = x + y; break;
                        case Op::FSub: r = x - y; break;
                        case Op::FMul: r = x * y; break;
                        case Op::FDiv: r = x / y; break;
                        case Op::FEq: c = x == y; break;
                        case Op::FNe: c = x != y; break;
                        case Op::FLt: c = x < y; break;
                        case Op::FLe: c = x <= y; break;
                        case Op::FGt: c = x > y; break;
                        case Op::FGe: c = x >= y; break;
                        default: ok = false;
                    }
                    if constexpr (!target_default_nan_negative)
                        if (std::isnan(r) && !std::isnan(x) && !std::isnan(y)) r = __builtin_nan("");
                    if (ok && is_f && rounding_math) {
                        f64 rr = i->ty == Ty::F32 ? f64(f32(r)) : r;
                        char opc = i->op == Op::FAdd ? '+' : i->op == Op::FSub ? '-' : i->op == Op::FMul ? '*' : '/';
                        ok = fp_fold_exact(opc, x, y, rr, i->ty == Ty::F32);
                    }
                    if (ok) {
                        truncate_operands(i, 0);
                        if (is_f) {
                            i->set_op(Op::FConst);
                            i->fimm = i->ty == Ty::F32 ? f64(f32(r)) : r;
                            touch(i);
                        } else {
                            i->set_op(Op::Const);
                            set_imm(i, c);
                        }
                        changed = true;
                        continue;
                    }
                }
                if (i->ops.size() == 1 && i->ops[0]->op == Op::FConst) {
                    f64 x = i->ops[0]->fimm;
#if FTLC_CUDA
                    const u32 b32 = std::bit_cast<u32>(f32_value(x));
                    const bool snan32 = (b32 & 0x7fc00000) == 0x7f800000 && (b32 & 0x003fffff);
                    if ((i->op == Op::FRound32 || i->op == Op::FTrunc || (i->op == Op::FExt && !snan32))
#else
                    if ((i->op == Op::FRound32 || i->op == Op::FTrunc || i->op == Op::FExt)
#endif
                        && !(rounding_math && !std::isnan(x) && f64(f32(x)) != x)) {
                        f64 r = f64(f32(x));
                        become_fconst(i, i->op != Op::FRound32 ? f32_as_f64(f32_value(x)) : r);
                        changed = true;
                        continue;
                    }
                    if (i->op == Op::Bitcast) {
                        become_const(i, i->ty == Ty::I32 ? i32(std::bit_cast<u32>(f32_value(x)))
                                                         : std::bit_cast<i64>(x));
                        changed = true;
                        continue;
                    }
                    if (i->op == Op::FRound && ((i->imm & 7) != 4 || x == std::trunc(x))) {
                        int m = int(i->imm & 7);
                        f64 r = i->imm & 16 ? std::round(x)
                            : m == 1 ? std::floor(x)
                            : m == 2   ? std::ceil(x)
                            : m == 3   ? std::trunc(x)
                                       : std::nearbyint(x);
                        become_fconst(i, r);
                        changed = true;
                        continue;
                    }
                    if (i->op == Op::FSqrt && x >= 0 && std::isfinite(x)) {
                        f64 r = i->ty == Ty::F32 ? f64(std::sqrt(f32(x))) : std::sqrt(x);
                        if (!rounding_math || fp_fold_exact('*', r, r, x, i->ty == Ty::F32)) {
                            become_fconst(i, r);
                            changed = true;
                            continue;
                        }
                    }
                    if (i->op == Op::FNeg) {
                        become_fconst(i, -x);
                        changed = true;
                        continue;
                    }
#if FTLC_CUDA
                    if (i->op == Op::FToSI && (i->imm <= fp_to_u64 || machine.fp_to_int_saturates)
                        && (i->ty == Ty::I64 || i->ty == Ty::I32)) {
                        const bool saturates = i->imm > fp_to_u64;
                        const int bytes = i->imm == fp_to_u32_saturated ? 4 : 8;
                        become_const(i, saturates ? fp_to_int(x, bytes, true) : fp_to_int_insn(x, i->ty == Ty::I64));
#else
                    if (i->op == Op::FToSI && i->imm <= fp_to_u64 && (i->ty == Ty::I64 || i->ty == Ty::I32)) {
                        become_const(i, fp_to_int_insn(x, i->ty == Ty::I64));
#endif
                        changed = true;
                        continue;
                    }
                }
                if (i->op == Op::FToSI && i->ops[0]->op == Op::FRound && (i->ops[0]->imm & 3) == 3) {
                    set_operand(i, 0, i->ops[0]->ops[0]);
                    changed = true;
                    continue;
                }
                if (!rounding_math && i->ty == Ty::F64
                    && (i->op == Op::FMul || i->op == Op::FDiv || i->op == Op::FRound32)) {
                    Inst* p = i->op == Op::FRound32 ? i->ops[0] : i;
                    if ((p->op == Op::FMul || p->op == Op::FDiv)
                        && (p->ops[0]->op == Op::FNeg || p->ops[1]->op == Op::FNeg) && absorbs_negation(i)) {
                        Inst* m = f.new_inst(p->op, Ty::F64);
                        m->ops = p->ops;
                        for (Inst*& o : m->ops)
                            if (o->op == Op::FNeg) {
                                o = o->ops[0];
                                break;
                            }
                        b->insert_at(k, m);
                        ++k;
                        if (i->op == Op::FRound32) {
                            Inst* r = IRBuilder(f).at(b, k).make(Op::FRound32, Ty::F64, {m});
                            m = r;
                        }
                        i->set_op(Op::FNeg);
                        set_operands(i, {m});
                        changed = true;
                        continue;
                    }
                }
                if (i->ty == Ty::F64 && (i->op == Op::FAdd || i->op == Op::FSub) && i->ops[1]->op == Op::FNeg) {
                    i->set_op(i->op == Op::FAdd ? Op::FSub : Op::FAdd);
                    set_operand(i, 1, i->ops[1]->ops[0]);
                    changed = true;
                    continue;
                }
                if (i->ty == Ty::F64 && i->op == Op::FAdd && i->ops[0]->op == Op::FNeg) {
                    Inst* y = i->ops[0]->ops[0];
                    i->set_op(Op::FSub);
                    set_operand(i, 0, i->ops[1]);
                    set_operand(i, 1, y);
                    changed = true;
                    continue;
                }
                if ((i->op == Op::Bitcast && i->ops[0]->op == Op::Bitcast && i->ops[0]->ops[0]->ty == i->ty)
                    || (i->op == Op::FTrunc && i->ops[0]->op == Op::FExt)
                    || (i->op == Op::FExt && i->ops[0]->op == Op::FTrunc && is_float_exact(i->ops[0]->ops[0], 0))) {
                    changed = replaced(rep, i, i->ops[0]->ops[0]);
                    continue;
                }
#if FTLC_CUDA
                if (Inst* s = i->ops[0];
                    machine.tuned_for_cpus && i->op == Op::Bitcast && i->ty == Ty::F64 && s->op == Op::Select
#else
                if (Inst* s = i->ops[0]; i->op == Op::Bitcast && i->ty == Ty::F64 && s->op == Op::Select
#endif
                    && s->ops[1]->op == Op::Bitcast && s->ops[2]->op == Op::Bitcast
                    && (s->ops[0]->op == Op::FLt || s->ops[0]->op == Op::FGt)) {
                    Inst *c = s->ops[0], *x = s->ops[1]->ops[0], *y = s->ops[2]->ops[0];
                    bool same = c->ops[0] == x && c->ops[1] == y;
                    if (same || (c->ops[0] == y && c->ops[1] == x)) {
                        i->set_op((c->op == Op::FLt) == same ? Op::FMin : Op::FMax);
                        set_operands(i, {x, y});
                        changed = true;
                        continue;
                    }
                }
                if (i->op == Op::FNeg && i->ops[0]->op == Op::FNeg) {
                    changed = replaced(rep, i, i->ops[0]->ops[0]);
                    continue;
                }
                if ((i->op == Op::FAdd || i->op == Op::FMul) && i->ops[0]->op == Op::FConst
                    && i->ops[1]->op != Op::FConst) {
                    edit_ops(i, [](OpList& o) { swap(o[0], o[1]); });
                    changed = true;
                }
                if (i->op == Op::FMul && i->ops[1]->op == Op::FConst && i->ops[1]->fimm == 2.0) {
                    i->set_op(Op::FAdd);
                    set_operand(i, 1, i->ops[0]);
                    changed = true;
                }
                if ((i->op == Op::FMul || i->op == Op::FDiv) && i->ops[1]->op == Op::FConst
                    && i->ops[1]->fimm == 1.0) {
                    changed = replaced(rep, i, i->ops[0]);
                    continue;
                }
                if ((i->op == Op::FMul || i->op == Op::FDiv) && i->ops[1]->op == Op::FConst
                    && i->ops[1]->fimm == -1.0) {
                    i->set_op(Op::FNeg);
                    set_operands(i, {i->ops[0]});
                    changed = true;
                    continue;
                }
                if (i->op == Op::FDiv && i->ty == Ty::F64 && i->ops[1]->op == Op::FConst) {
                    int e = 0;
                    f64 c = i->ops[1]->fimm;
                    if (std::isfinite(c) && std::fabs(std::frexp(c, &e)) == 0.5 && std::isnormal(1.0 / c)) {
                        Inst* r = IRBuilder(f).at(b, k).make(Op::FConst, Ty::F64);
                        r->fimm = 1.0 / c;
                        touch(r);
                        i->set_op(Op::FMul);
                        set_operand(i, 1, r);
                        changed = true;
                        continue;
                    }
                }
                if (!rounding_math && (i->op == Op::FSub || i->op == Op::FAdd) && i->ops[1]->op == Op::FConst
                    && i->ops[1]->fimm == 0.0 && std::signbit(i->ops[1]->fimm) == (i->op == Op::FAdd)) {
                    changed = replaced(rep, i, i->ops[0]);
                    continue;
                }
                if (i->op == Op::FAdd && i->ops[1]->op == Op::FConst && i->ops[1]->fimm == 0.0
                    && !std::signbit(i->ops[1]->fimm)
                    && ((i->ops[0]->op == Op::FMul && i->ops[0]->ops[0] == i->ops[0]->ops[1])
                        || i->ops[0]->op == Op::FAbs)) {
                    changed = replaced(rep, i, i->ops[0]);
                    continue;
                }
            }
            if (!int_rule_op(i->op)) goto commute_rule;
            if (i->op == Op::Sub) {
                if ((i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[1]->is_const() && !i->ops[0]->is_const()
                    && i->ops[1]->imm != 0) {
                    i64 c = i->ops[1]->imm;
                    bool min_val = i->ty == Ty::I32 ? c == INT32_MIN : c == INT64_MIN;
                    i->set_op(Op::Add, !min_val);
                    set_operand(i, 1,
                                IRBuilder(f).at(b, k).constant(i->ty, i64(0ull - u64(c))));
                    changed = true;
                }
                if (i->op == Op::Sub && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[1]->op == Op::Sub
                    && i->ops[1]->ops[0]->is_const() && !i->ops[1]->ops[1]->is_const() && !i->ops[0]->is_const()) {
                    auto ib = IRBuilder(f).at(b, k);
                    i64 c = i->ops[1]->ops[0]->imm;
                    Inst* sum = ib.make(Op::Add, i->ty, {i->ops[0], i->ops[1]->ops[1]});
                    sum->int_addr = i->int_addr;
                    i->set_op(Op::Add);
                    set_operands(i, {sum, ib.constant(i->ty, i64(0ull - u64(c)))});
                    changed = true;
                }
                if (i->op == Op::Sub && i->ops[0]->is_const() && i->ops[1]->op == Op::And
                    && i->ops[1]->ops[1]->is_const() && (i->ops[1]->ops[1]->imm & ~i->ops[0]->imm) == 0) {
                    i->set_op(Op::Xor);
                    edit_ops(i, [](OpList& o) { swap(o[0], o[1]); });
                    changed = true;
                }
                if (i->op == Op::Sub && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[0]->is_const()
                    && i->ops[1]->op == Op::Add && i->ops[1]->ops[1]->is_const() && !i->ops[1]->ops[0]->is_const()) {
                    if (single_use(i->ops[1])) {
                        u64 c = u64(i->ops[0]->imm) - u64(i->ops[1]->ops[1]->imm);
                        Inst* y = i->ops[1]->ops[0];
                        i->nsw = false;
                        set_operands(i, {IRBuilder(f).at(b, k).constant(i->ty, i64(c)), y});
                        changed = true;
                    }
                }
            }
            if ((i->op == Op::Sub || i->op == Op::Add) && (i->ty == Ty::I32 || i->ty == Ty::I64)
                && i->ops[1]->ty == i->ty
                && (i->ops[1]->op == Op::Neg
                    || (i->ops[1]->op == Op::Sub && i->ops[1]->ops[0]->is_const() && i->ops[1]->ops[0]->imm == 0))) {
                Inst* x = i->ops[0];
                Inst* y = i->ops[1]->ops[i->ops[1]->op == Op::Neg ? 0 : 1];
                bool fold = i->op == Op::Sub && x->is_const();
                if (!fold && i->ops[1]->block == b) {
                    fold = single_use(i->ops[1]);
                }
                if (fold) {
                    if (i->op == Op::Sub && x->is_const()) set_operands(i, {y, x});
                    else set_operands(i, {x, y});
                    i->set_op(i->op == Op::Sub ? Op::Add : Op::Sub);
                    changed = true;
                }
            }
            if (i->op == Op::Add && i->ops[1]->is_const() && i->ops[0]->op == Op::Add && i->ops[0]->ops[1]->is_const()
                && !i->ops[0]->ops[0]->is_const()) {
                Inst* a = i->ops[0];
                i64 sum = i64(u64(a->ops[1]->imm) + u64(i->ops[1]->imm));
                bool fits = i->ty == Ty::I32 ? sum == i64(i32(sum))
                                             : !__builtin_add_overflow(a->ops[1]->imm, i->ops[1]->imm, &sum);
                i->nsw = i->nsw && a->nsw && fits && (i->ty == Ty::I32 || i->ty == Ty::I64);
                set_operands(i, {a->ops[0], IRBuilder(f).at(b, k).constant(i->ty, sum)});
                changed = true;
            }
            if ((i->op == Op::And || i->op == Op::Or) && i->ops[1]->is_const() && i->ops[0]->ops.size() == 2
                && i->ops[0]->ops[1]->is_const()) {
                if (i->op == Op::And && i->ops[0]->op == Op::Or && nuses.empty()) count_uses(f, nuses);
                changed |= fold_bitfield_chain(f, b, k, i, nuses);
            }
            if (Inst* t = nullptr; (i->op == Op::And && (t = b->insts.back())->op == Op::CondBr && t->ops[0] == i)
                || ((i->op == Op::Eq || i->op == Op::Ne) && i->ops[0]->op == Op::And && i->ops[1]->is_const()
                    && i->ops[1]->imm == 0)) {
                Inst* a = i->op == Op::And ? i : i->ops[0];
                if (u64 m = shifted_test_mask(a); m && single_use(a)) [[unlikely]] {
                    IRBuilder ib = IRBuilder(f).at(b, k);
                    Inst* c = ib.constant(a->ty, i64(m));
                    set_operand(a == i ? t : i, 0, ib.make(Op::And, a->ty, {a->ops[0]->ops[0], c}));
                    changed = true;
                    if (a == i) continue;
                }
            }
            if (Inst* r = nullptr;
                i->op == Op::Or && (i->ty == Ty::I32 || i->ty == Ty::I64) && may_reassemble(i)
                && (r = reassembled(f, b, k, i, rep))) {
                changed = replaced(rep, i, r);
                continue;
            }
            if (i->op == Op::Or && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[0]->op == Op::And
                && i->ops[1]->op == Op::And) {
                auto sign_mask = [&](const Inst* m) {
                    return m->op == Op::Sar && m->ty == i->ty && m->ops[1]->is_const()
                        && m->ops[1]->imm == (i->ty == Ty::I64 ? 63 : 31);
                };
                Inst* p = i->ops[0];
                Inst* q = i->ops[1];
                Inst *m = nullptr, *a = nullptr, *e = nullptr;
                for (int s = 0; s < 2 && !m; ++s) {
                    if (sign_mask(p->ops[s])) m = p->ops[s], a = p->ops[1 - s];
                    else if (sign_mask(q->ops[s])) m = q->ops[s], a = q->ops[1 - s], swap(p, q);
                }
                if (m) {
                    for (int s = 0; s < 2; ++s)
                        if (q->ops[s]->op == Op::Not && q->ops[s]->ops[0] == m) e = q->ops[1 - s];
                }
                if (m && e) {
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* lt = ib.make(Op::Slt, Ty::I32, {m->ops[0], ib.constant(m->ty, 0)});
                    i->set_op(Op::Select);
                    set_operands(i, {lt, a, e});
                    changed = true;
                    continue;
                }
            }
            if ((i->op == Op::Or || i->op == Op::And) && i->ty == Ty::I32) {
                if (Inst* r = merge_range_tests(f, b, k, i, nuses)) {
                    changed = replaced(rep, i, r);
                    continue;
                }
            }
            if (i->op == Op::Add && i->ops[1]->is_const(1) && i->ops[0]->op == Op::Not) {
                i->set_op(Op::Neg);
                set_operands(i, {i->ops[0]->ops[0]});
                changed = true;
                continue;
            }
            switch (i->op) {
                case Op::Eq:
                case Op::Ne: {
                    if (i->ops[1]->is_const(0) && known_non_zero(i->ops[0])) {
                        changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(Ty::I32, i->op == Op::Ne));
                        continue;
                    }
                    if (i->ops[1]->is_const(0) && i->ops[0]->op == Op::Sub && i->ops[0]->ops[0]->is_const()) {
                        set_operands(i, {i->ops[0]->ops[1], i->ops[0]->ops[0]});
                        changed = true;
                        continue;
                    }
                    if (i->ops[1]->is_const(0) && i->ops[0]->op == Op::Xor && i->ops[0]->ops[1]->is_const()) {
                        set_operands(i, {i->ops[0]->ops[0], i->ops[0]->ops[1]});
                        changed = true;
                        continue;
                    }
                    if (i->ops[1]->is_const(0)) {
                        Inst* v = i->ops[0];
                        if (v->op == Op::ZExt && v->ops[0]->ty == Ty::I32) {
                            set_operand(i, 0, v->ops[0]);
                            set_operand(i, 1, IRBuilder(f).at(b, k).constant(Ty::I32, 0));
                            changed = true;
                            v = i->ops[0];
                        }
                        if (i->op == Op::Ne && v->ty == Ty::I32 && bounded_op(v->op) && known_umax(v) <= 1) {
                            changed = replaced(rep, i, v);
                            continue;
                        }
                    }
                    if (i->op == Op::Eq && i->ops[1]->is_const(1) && i->ops[0]->ty == Ty::I32
                        && bounded_op(i->ops[0]->op) && known_umax(i->ops[0]) <= 1) {
                        changed = replaced(rep, i, i->ops[0]);
                        continue;
                    }
                    break;
                }
                case Op::SExt:
                case Op::ZExt: {
                    if (i->op == Op::ZExt && i->ty == Ty::I64 && i->ops[0]->op == Op::Sub && i->ops[0]->ty == Ty::I32
                        && i->ops[0]->ops[0]->is_const()
                        && known_umax(i->ops[0]->ops[1]) <= u32(i->ops[0]->ops[0]->imm)) {
                        auto ib = IRBuilder(f).at(b, k);
                        Inst* x = i->ops[0]->ops[1];
                        i64 c = u32(i->ops[0]->ops[0]->imm);
                        set_operands(i, {ib.constant(Ty::I64, c), ib.make(Op::ZExt, Ty::I64, {x})});
                        i->set_op(Op::Sub);
                        changed = true;
                        continue;
                    }
                    if (i->ops[0]->op == Op::Trunc && i->ops[0]->ops[0]->ty == Ty::I64
                        && std::countl_zero(known_umax(i->ops[0]->ops[0])) >= (i->op == Op::SExt ? 33 : 32)) {
                        changed = replaced(rep, i, i->ops[0]->ops[0]);
                        continue;
                    }
                    if (i->ty == Ty::I64 && i->ops[0]->op == Op::Shl && i->ops[0]->ty == Ty::I32
                        && i->ops[0]->ops[1]->is_const()) {
                        Inst* s = i->ops[0];
                        int c = int(s->ops[1]->imm & 31);
                        if (c > 0 && single_use(s)
                            && known_umax_mul(s->ops[0]) <= (i->op == Op::SExt ? 0x7FFFFFFFu : 0xFFFFFFFFu) >> c) {
                            auto ib = IRBuilder(f).at(b, k);
                            set_operands(i, {ib.make(Op::ZExt, Ty::I64, {s->ops[0]}), ib.constant(Ty::I64, c)});
                            i->set_op(Op::Shl);
                            changed = true;
                            continue;
                        }
                    }
                    break;
                }
                case Op::Or:
                case Op::Rotl: {
                    if (i->op == Op::Or && (i->ty == Ty::I32 || i->ty == Ty::I64) && self_part_candidate(i)) {
                        if (Inst* v = fold_self_parts(f, b, k, i)) {
                            changed = replaced(rep, i, v);
                            continue;
                        }
                    }
                    if (i->op == Op::Or && i->ty == Ty::I64
                        && (i->ops[0]->op == Op::Shl || i->ops[1]->op == Op::Shl)) {
                        if (Inst* v = fold_rejoined_halves(f, b, k, i)) {
                            changed = replaced(rep, i, v);
                            continue;
                        }
                    }
                    if (i->ty == Ty::I32 || i->ty == Ty::I64) {
                        if (Inst* src = match_bswap(i)) {
                            i->set_op(Op::Bswap);
                            set_operands(i, {src});
                            changed = true;
                            continue;
                        }
                    }
                    break;
                }
                case Op::UIToF: {
                    if (known_non_negative(i->ops[0])) {
                        i->set_op(Op::SIToF);
                        changed = true;
                    }
                    break;
                }
                case Op::Shr:
                case Op::Sar:
                case Op::And:
                    if ((isa_of(popcnt_insn ? Popcnt : 0, f) & Popcnt) && !f.no_popcnt && !f.is_runtime
                        && i->ops[0]->op == (i->op == Op::And ? Op::Add : Op::Mul) && i->ops[1]->is_const()
                        && (i->ty == Ty::I32 || i->ty == Ty::I64)) {
                        if (Inst* x = match_popcount(i)) {
                            i->set_op(Op::Popcnt);
                            set_operands(i, {x});
                            changed = true;
                            continue;
                        }
                    }
                    if (i->op != Op::And) break;
                    [[fallthrough]];
                case Op::Sub:
                case Op::Xor:
                    if ((i->ty == Ty::I32 || i->ty == Ty::I64) && self_part_candidate(i)) {
                        if (Inst* v = fold_self_parts(f, b, k, i)) {
                            changed = v == i || replaced(rep, i, v);
                            if (v != i) continue;
                        }
                    }
                    break;
#if FTLC_CUDA
                case Op::SDiv:
                case Op::UDiv: {
                    if (!machine.divides_once || !target_is_x64 || (i->ty != Ty::I32 && i->ty != Ty::I64)) break;
                    if (i->ops[1]->is_const() || k + 2 >= b->insts.size()) break;
                    Inst *product = b->insts[k + 1], *diff = b->insts[k + 2];
                    if (product->op != Op::Mul || diff->op != Op::Sub || product->ty != i->ty || diff->ty != i->ty
                        || diff->ops[0] != i->ops[0] || diff->ops[1] != product) break;
                    const int side = product->ops[0] == i ? 0 : 1;
                    if (product->ops[side] != i || product->ops[1 - side] != i->ops[1] || !single_use(product)) break;
                    diff->set_op(i->op == Op::SDiv ? Op::SRem : Op::URem);
                    set_operands(diff, {i->ops[0], i->ops[1]});
                    changed = true;
                    break;
                }
#endif
                case Op::SRem:
                case Op::URem: rem_left = true; break;
                default: break;
            }
            if (i->op == Op::SExt
                && (is_boolean(i->ops[0])
                    || ((i->ops[0]->op == Op::And || i->ops[0]->op == Op::Shr || i->ops[0]->op == Op::Load
                         || i->ops[0]->op == Op::Select)
                        && known_non_negative(i->ops[0])))) {
                i->set_op(Op::ZExt);
                changed = true;
            }
            if (i->op == Op::Or && (i->ty == Ty::I32 || i->ty == Ty::I64)) {
                int wbits = i->ty == Ty::I64 ? 64 : 32;
                for (int side = 0; side < 2; ++side) {
                    Inst* l = i->ops[side];
                    Inst* r = i->ops[1 - side];
                    if (l->op == Op::Shl && r->op == Op::Shr && l->ops[0] == r->ops[0] && l->ops[1]->is_const()
                        && r->ops[1]->is_const() && l->ops[1]->imm > 0 && l->ops[1]->imm < wbits
                        && l->ops[1]->imm + r->ops[1]->imm == wbits) {
                        i->set_op(Op::Rotl);
                        set_operands(i, {l->ops[0], l->ops[1]});
                        changed = true;
                        break;
                    }
                    if (!((l->op == Op::Shl && r->op == Op::Shr) || (l->op == Op::Shr && r->op == Op::Shl))
                        || l->ops[0] != r->ops[0] || l->ops[1]->is_const())
                        continue;
                    auto core = [&](Inst* v) {
                        while ((v->op == Op::And && v->ops[1]->is_const() && v->ops[1]->imm == wbits - 1)
                               || v->op == Op::ZExt || v->op == Op::SExt)
                            v = v->ops[0];
                        return v;
                    };
                    Inst* n = core(l->ops[1]);
                    Inst* t = core(r->ops[1]);
                    bool neg = (t->op == Op::Neg && core(t->ops[0]) == n)
                        || (t->op == Op::Sub && core(t->ops[1]) == n && t->ops[0]->is_const(wbits));
                    if (!neg) continue;
                    Inst* cnt = l->ops[1];
                    if (n->ty == cnt->ty) cnt = n;
                    else if (n->ty == Ty::I32 && cnt->ty == Ty::I64) cnt = IRBuilder(f).at(b, k).make(Op::ZExt, Ty::I64, {n});
                    n = cnt;
                    if (l->op == Op::Shr) {
                        cnt = IRBuilder(f).at(b, k).make(Op::Neg, n->ty, {n});
                    }
                    i->set_op(Op::Rotl);
                    set_operands(i, {l->ops[0], cnt});
                    changed = true;
                    break;
                }
            }
            if (is_compare(i->op) && i->op < Op::FEq && i->ops[0]->is_const() && !i->ops[1]->is_const()) {
                i->set_op(mirrored_compare(i->op));
                edit_ops(i, [](OpList& o) { swap(o[0], o[1]); });
                changed = true;
            }
            if ((i->op == Op::Or || i->op == Op::And) && i->ty == Ty::I32) {
                if (is_int_compare(i->ops[0]->op) && is_int_compare(i->ops[1]->op)
                    && i->ops[0]->ops[0] == i->ops[1]->ops[0]
                    && (i->ops[0]->ops[0]->ty == Ty::I32 || i->ops[0]->ops[0]->ty == Ty::I64)) {
                    bool is_or = i->op == Op::Or;
                    Inst* p = i->ops[0];
                    Inst* q = i->ops[1];
#if FTLC_CUDA
                    const bool uns = machine.tuned_for_cpus && min(p->op, q->op) >= Op::Ult
                        && max(p->op, q->op) <= Op::Uge;
#else
                    const bool uns = min(p->op, q->op) >= Op::Ult && max(p->op, q->op) <= Op::Uge;
#endif
                    auto bound = [&](Inst* c, bool lower, i64* v) {
                        if (!c->ops[1]->is_const()) return false;
                        i64 k = c->ops[1]->imm;
                        Op o = is_or ? inverted_compare(c->op) : c->op;
                        if (uns && (k <= 0 || k >= INT32_MAX)) return false;
                        if (uns) o = Op(int(o) - int(Op::Ult) + int(Op::Slt));
                        if (lower && o == Op::Sge) return *v = k, true;
                        if (lower && o == Op::Sgt && k != INT64_MAX) return *v = k + 1, true;
                        if (!lower && o == Op::Sle) return *v = k, true;
                        if (!lower && o == Op::Slt && k != INT64_MIN) return *v = k - 1, true;
                        return false;
                    };
                    i64 lo, hi;
                    if (!bound(p, true, &lo) || !bound(q, false, &hi)) swap(p, q);
                    if (bound(p, true, &lo) && bound(q, false, &hi) && lo <= hi && lo > INT32_MIN && hi < INT32_MAX) {
                        Ty xt = p->ops[0]->ty;
                        Inst* d = p->ops[0];
                        if (lo != 0) {
                            Inst* kl = IRBuilder(f).at(b, k).constant(xt, lo);
                            d = IRBuilder(f).at(b, k).make(Op::Sub, xt, {p->ops[0], kl});
                        }
                        i->set_op(is_or ? Op::Ugt : Op::Ule);
                        set_operands(i, {d, IRBuilder(f).at(b, k).constant(xt, hi - lo)});
                        changed = true;
                    }
                }
                if ((i->op == Op::Or || i->op == Op::And) && i->ty == Ty::I32 && is_int_compare(i->ops[0]->op)
                    && is_int_compare(i->ops[1]->op) && i->ops[0]->ops.size() == 2 && i->ops[1]->ops.size() == 2) {
                    int r = fold_compares_of_one_value(f, b, k, i, rep);
                    if (r) changed = true;
                    if (r == 2) continue;
                }
                if ((i->op == Op::Or || i->op == Op::And) && i->ty == Ty::I32 && is_int_compare(i->ops[0]->op)
                    && fold_compare_pair(f, b, k, i, value_uses))
                    changed = true;
                if ((i->op == Op::Or || i->op == Op::And) && i->ty == Ty::I32
                    && i->ops[0]->op == (i->op == Op::Or ? Op::Eq : Op::Ne) && i->ops[1]->op == i->ops[0]->op
                    && i->ops[0]->ops[0] == i->ops[1]->ops[0] && i->ops[0]->ops[1]->is_const()
                    && i->ops[1]->ops[1]->is_const()
                    && (i->ops[0]->ops[0]->ty == Ty::I32 || i->ops[0]->ops[0]->ty == Ty::I64)) {
                    i64 a = i->ops[0]->ops[1]->imm, c = i->ops[1]->ops[1]->imm;
                    if (a > c) swap(a, c);
                    count_value_uses(f, value_uses);
                    auto single = [&](const Inst* q) {
                        return usize(q->id) < value_uses.size() && value_uses[q->id] == 1;
                    };
                    if (a != INT64_MAX && c == a + 1 && single(i->ops[0]) && single(i->ops[1])) {
                        Inst* x = i->ops[0]->ops[0];
                        Inst* d = x;
                        if (a != 0) {
                            Inst* ka = IRBuilder(f).at(b, k).constant(x->ty, a);
                            d = IRBuilder(f).at(b, k).make(Op::Sub, x->ty, {x, ka});
                        }
                        i->set_op(i->op == Op::Or ? Op::Ult : Op::Uge);
                        set_operands(i, {d, IRBuilder(f).at(b, k).constant(x->ty, 2)});
                        changed = true;
                    }
                }
            }
            if (i->op == Op::Sle && i->ops[1]->is_const() && !i->ops[0]->is_const()
                && i->ops[1]->imm < (i->ops[0]->ty == Ty::I32 ? INT32_MAX : INT64_MAX)) {
                i->set_op(Op::Slt);
                set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ops[0]->ty, i->ops[1]->imm + 1));
                changed = true;
            }
            if (is_int_compare(i->op) && i->ops[1]->is_const()) {
                i64 c = i->ops[1]->imm;
                Inst* x = i->ops[0];
                if ((x->op == Op::SDiv || x->op == Op::UDiv) && x->ops[1]->is_const()
                    && x->ops[1]->imm >= 2 && (x->ty == Ty::I32 || x->ty == Ty::I64)
                    && !(x->op == Op::SDiv && i->op >= Op::Ult)) {
                    bool sg = x->op == Op::SDiv;
                    int w = x->ty == Ty::I64 ? 64 : 32;
                    __int128 C = x->ops[1]->imm, mn = sg ? -(__int128{1} << (w - 1)) : 0;
                    __int128 mx = (__int128{1} << (sg ? w - 1 : w)) - 1;
                    __int128 K = i->op < Op::Ult ? __int128{c}
                                 : w == 64        ? __int128{u64(c)}
                                                  : __int128{u32(c)};
                    Op p = i->op;
                    if (p == Op::Slt || p == Op::Ult) K -= 1, p = Op::Sle;
                    if (p == Op::Sgt || p == Op::Ugt) K += 1, p = Op::Sge;
                    if (p == Op::Ule) p = Op::Sle;
                    if (p == Op::Uge) p = Op::Sge;
                    K = std::clamp(K, mn - 1, mx + 1);
                    __int128 lo = p == Op::Sle ? mn : K > 0 ? K * C : K * C - (C - 1);
                    __int128 hi = p == Op::Sge ? mx : K >= 0 ? K * C + (C - 1) : K * C;
                    lo = max(lo, mn), hi = min(hi, mx);
                    bool ne = p == Op::Ne;
                    auto at = [&](__int128 v) {
                        return IRBuilder(f).at(b, k).constant(x->ty, i64(u64(v)));
                    };
                    Inst* d = x->ops[0];
                    if (lo > hi || (lo == mn && hi == mx)) {
                        become_const(i, (lo <= hi) != ne);
                    } else if (lo == mn) {
                        i->set_op(ne ? (sg ? Op::Sgt : Op::Ugt) : sg ? Op::Sle : Op::Ule);
                        set_operands(i, {d, at(hi)});
                    } else if (hi == mx) {
                        i->set_op(ne ? (sg ? Op::Slt : Op::Ult) : sg ? Op::Sge : Op::Uge);
                        set_operands(i, {d, at(lo)});
                    } else {
                        Inst* off = IRBuilder(f).at(b, k).make(Op::Sub, x->ty, {d, at(lo)});
                        i->set_op(ne ? Op::Ugt : Op::Ule);
                        set_operands(i, {off, at(hi - lo)});
                    }
                    if (usize(x->id) < nuses.size() && nuses[x->id]) --nuses[x->id];
                    if (i->op != Op::Const && usize(d->id) < nuses.size()) ++nuses[d->id];
                    changed = true;
                    continue;
                }
            }
            if (is_compare(i->op)) goto commute_rule;
            if (i->ops.size() == 2 && i->ops[0] == i->ops[1] && (i->ty == Ty::I32 || i->ty == Ty::I64)
                && (i->op == Op::Sub || i->op == Op::Xor || i->op == Op::And || i->op == Op::Or)) {
                if (i->op == Op::And || i->op == Op::Or) changed = replaced(rep, i, i->ops[0]);
                else changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, 0));
                continue;
            }
            if ((i->op == Op::Xor || i->op == Op::Sub) && (i->ty == Ty::I32 || i->ty == Ty::I64)) {
                Inst* v = nullptr;
                for (usize s = 0; s < (i->op == Op::Xor ? 2u : 1u) && !v; ++s) {
                    Inst *a = i->ops[s], *c = i->ops[1 - s];
                    if (a->op == (i->op == Op::Xor ? Op::Xor : Op::Add) && a->ty == i->ty)
                        v = a->ops[0] == c ? a->ops[1] : a->ops[1] == c ? a->ops[0] : nullptr;
                }
                if (v) {
                    changed = replaced(rep, i, v);
                    continue;
                }
            }
            if (i->op == Op::Sub && (i->ty == Ty::I32 || i->ty == Ty::I64)) {
                auto split = [](Inst* v, Inst*& base) -> i64 {
                    if (v->op == Op::Add && v->ops[1]->is_const() && !v->ops[0]->is_const()) {
                        base = v->ops[0];
                        return v->ops[1]->imm;
                    }
                    base = v;
                    return 0;
                };
                Inst *x, *y;
                i64 c1 = split(i->ops[0], x), c2 = split(i->ops[1], y);
                if (x == y && !x->is_const() && (c1 || c2)) {
                    u64 d = u64(c1) - u64(c2);
                    if (i->ty == Ty::I32) d = u64(i64(i32(u32(d))));
                    changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, i64(d)));
                    continue;
                }
                if (c1 && c2 && !iv_increment(i->ops[0]) && !iv_increment(i->ops[1]) && single_use(i->ops[1])) {
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* d = ib.make(Op::Sub, i->ty, {x, y});
                    d->int_addr = i->int_addr;
                    i->set_op(Op::Add);
                    set_operands(i, {d, ib.constant(i->ty, i64(u64(c1) - u64(c2)))});
                    changed = true;
                }
            }
            if (i->op == Op::Add && i->ty == Ty::I32 && i->ops[1]->is_const(-32)
                && i->ops[0]->op == Op::Trunc && i->ops[0]->ops[0]->op == Op::Clz
                && i->ops[0]->ops[0]->ty == Ty::I64 && i->ops[0]->ops[0]->ops[0]->op == Op::ZExt
                && i->ops[0]->ops[0]->ops[0]->ops[0]->ty == Ty::I32) {
                Inst* clz = i->ops[0]->ops[0];
                i->set_op(Op::Clz);
                set_imm(i, clz->imm);
                set_operands(i, {clz->ops[0]->ops[0]});
                changed = true;
                continue;
            }
            if (i->op == Op::Sub && i->ty == Ty::I32 && i->ops[0]->is_const() && !i->ops[1]->is_const()) {
                Inst* c = i->ops[1];
                const Inst* z = c->op == Op::Trunc ? c->ops[0] : c;
                i64 top = z->ty == Ty::I64 ? 63 : 31;
                if (z->op == Op::Clz && z->imm != 1 && i->ops[0]->imm == top && (c == z || z->ty == Ty::I64)) {
                    i->set_op(Op::Xor);
                    set_operands(i, {c, i->ops[0]});
                    changed = true;
                }
            }
            if (i->ty == Ty::I64 && i->op == Op::Shl && i->ops[1]->is_const() && i->ops[0]->op == Op::Add
                && i->ops[0]->ops[1]->is_const() && !i->ops[0]->ops[0]->is_const() && i->ops[1]->imm >= 0
                && i->ops[1]->imm < 8 && !iv_increment(i->ops[0])) {
                Inst* a = i->ops[0];
                Inst* sh = IRBuilder(f).at(b, k).make(Op::Shl, Ty::I64, {a->ops[0], i->ops[1]});
                i->set_op(Op::Add);
                set_operands(i, {
                    sh,
                    IRBuilder(f).at(b, k).constant(Ty::I64, i64(u64(a->ops[1]->imm) << i->ops[1]->imm)
                    )
                });
                changed = true;
            }
            if (i->ty == Ty::I64 && i->op == Op::Add && !i->ops[1]->is_const() && i->ops[1]->op == Op::Add
                && i->ops[1]->ops[1]->is_const() && !i->ops[1]->ops[0]->is_const() && !iv_increment(i->ops[1])) {
                Inst* q = i->ops[1];
                Inst* inner = IRBuilder(f).at(b, k).make(Op::Add, Ty::I64, {i->ops[0], q->ops[0]});
                inner->int_addr = i->int_addr;
                i->nsw = false;
                set_operands(i, {inner, q->ops[1]});
                changed = true;
            }
            if (i->ops.size() == 2 && i->ops[1]->is_const() && !is_vec_ty(i->ty)) {
                i64 c = i->ops[1]->imm;
                Inst* x = i->ops[0];
                if ((i->op == Op::SRem || (i->op == Op::SDiv && !i->nsw)) && c > 0 && known_non_negative(x)) {
                    i->set_op(i->op == Op::SDiv ? Op::UDiv : Op::URem);
                    changed = true;
                }
                if (i->op == Op::Sar && (i->ty == Ty::I32 || i->ty == Ty::I64) && x->ty == i->ty
                    && c == (i->ty == Ty::I32 ? 31 : 63) && known_non_negative(x)) {
                    become_const(i, const_imm(i->ty, 0));
                    changed = true;
                    continue;
                }
                if ((i->op == Op::SDiv || i->op == Op::SRem) && !i->ops[0]->is_const()) {
                    i64 sc = i->ty == Ty::I32 ? i64(i32(c)) : c;
                    i64 smin = i->ty == Ty::I32 ? INT32_MIN : INT64_MIN;
                    if ((sc == -1 || sc == 1) && i->op == Op::SRem) {
                        become_const(i, const_imm(i->ty, 0));
                        changed = true;
                        continue;
                    }
                    if (sc == -1) {
                        i->set_op(Op::Neg);
                        set_operands(i, {x});
                        changed = true;
                        continue;
                    }
                    if (sc < -1 && sc != smin) {
                        Inst* pc = IRBuilder(f).at(b, k).constant(i->ty, -sc);
                        if (i->op == Op::SRem) {
                            set_operand(i, 1, pc);
                        } else {
                            Inst* q = IRBuilder(f).at(b, k).make(Op::SDiv, i->ty, {x, pc});
                            i->set_op(Op::Neg);
                            set_operands(i, {q});
                        }
                        changed = true;
                        continue;
                    }
                }
                if ((c == 0
                     && (i->op == Op::Add || i->op == Op::Sub || i->op == Op::Or || i->op == Op::Xor
                         || i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar || i->op == Op::Rotl))
                    || (c == 1 && (i->op == Op::Mul || i->op == Op::SDiv || i->op == Op::UDiv))
                    || (c == 1 && i->op == Op::And && is_boolean(x))
                    || (i->op == Op::And
                        && ((i->ty == Ty::I64 && c == -1) || (i->ty == Ty::I32 && u32(c) == ~0u)))) {
                    changed = replaced(rep, i, x);
                    continue;
                }
                if (c == 0 && (i->op == Op::Mul || i->op == Op::And || i->op == Op::MulHU || i->op == Op::MulHS)) {
                    changed = replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, 0));
                    continue;
                }
                if (i->op == Op::Or
                    && ((i->ty == Ty::I64 && c == -1) || (i->ty == Ty::I32 && u32(c) == ~0u))) {
                    changed = replaced(rep, i, i->ops[1]);
                    continue;
                }
                if (i->op == Op::Xor && (i->ty == Ty::I64 ? c == -1 : i->ty == Ty::I32 && i32(c) == -1)) {
                    i->set_op(Op::Not);
                    set_operands(i, {x});
                    changed = true;
                    continue;
                }
                if (i->op == Op::Shl && c > 0 && c < (i->ty == Ty::I64 ? 64 : 32) && x->op == Op::Mul
                    && x->ty == i->ty && x->ops[1]->is_const() && !is_pow2(x->ops[1]->imm)) {
                    if (single_use(x)) {
                        i64 m = i64(u64(x->ops[1]->imm) << c);
                        i->set_op(Op::Mul);
                        set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, m)});
                        if (usize(x->ops[0]->id) < nuses.size()) ++nuses[x->ops[0]->id];
                        --nuses[x->id];
                        changed = true;
                        continue;
                    }
                }
                if (i->op == Op::Shl && i->ty == Ty::I64 && c >= 32 && c < 64 && x->op == Op::SExt
                    && x->ops[0]->ty == Ty::I32 && single_use(x)) {
                    Inst* z = IRBuilder(f).at(b, k).make(Op::ZExt, Ty::I64, {x->ops[0]});
                    if (usize(x->ops[0]->id) < nuses.size()) ++nuses[x->ops[0]->id];
                    --nuses[x->id];
                    set_operands(i, {z, i->ops[1]});
                    changed = true;
                    continue;
                }
                if (i->op == Op::Mul && x->ty == i->ty && !is_pow2(c)
#if FTLC_CUDA
                    && ((x->op == Op::Mul && x->ops[1]->is_const() && machine.tuned_for_cpus)
#else
                    && ((x->op == Op::Mul && x->ops[1]->is_const())
#endif
                        || (x->op == Op::Shl && x->ops[1]->is_const() && x->ops[1]->imm > 0
                            && x->ops[1]->imm < (i->ty == Ty::I64 ? 64 : 32)))) {
                    if (single_use(x)) {
                        i64 m = i64(x->op == Op::Mul ? u64(c) * u64(x->ops[1]->imm) : u64(c) << x->ops[1]->imm);
#if FTLC_CUDA
                        i->nsw = machine.int_offsets && i->nsw && x->nsw && i->ty == Ty::I32
                            && m == static_cast<i64>(static_cast<i32>(m)) && std::abs(c) < 65536;
#else
                        i->nsw = false;
#endif
                        set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, m)});
                        if (usize(x->ops[0]->id) < nuses.size()) ++nuses[x->ops[0]->id];
                        --nuses[x->id];
                        changed = true;
                        continue;
                    }
                }
#if FTLC_CUDA
#endif
                if (i->op == Op::Add && (i->ty == Ty::I32 || i->ty == Ty::I64) && mul_of_add_const(x) && x->ty == i->ty
#if FTLC_CUDA
                    && !iv_increment(x->ops[0])
                    && !(machine.int_offsets && i->ty == Ty::I32 && i->nsw && x->nsw && x->ops[0]->nsw)) {
#else
                    && !iv_increment(x->ops[0])) {
#endif
                    if (single_use(x)) {
                        Inst* y = x->ops[0]->ops[0];
                        u64 n = u64(x->ops[1]->imm), m = n;
                        if (y->op == Op::Mul && y->ops[1]->is_const()) m *= u64(y->ops[1]->imm), y = y->ops[0];
                        u64 a = u64(x->ops[0]->ops[1]->imm) * n + u64(c);
                        auto ib = IRBuilder(f).at(b, k);
                        Inst* mul = ib.make(Op::Mul, i->ty, {y, ib.constant(i->ty, i64(m))});
                        i->nsw = false;
                        set_operands(i, {mul, ib.constant(i->ty, i64(a))});
                        changed = true;
                        continue;
                    }
                }
                if ((i->op == Op::Mul || i->op == Op::Shl) && x->op == Op::Sar && x->nsw && x->ty == i->ty
                    && x->ops[1]->is_const()) {
                    i64 s2 = x->ops[1]->imm;
                    if (s2 > 0 && s2 < 32 && i->op == Op::Mul && c != 0 && (c & ((i64{1} << s2) - 1)) == 0) {
                        i->nsw = false;
                        set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, c >> s2)});
                        changed = true;
                    } else if (s2 > 0 && i->op == Op::Shl && c >= s2 && c < (i->ty == Ty::I64 ? 64 : 32)) {
                        if (c == s2) {
                            changed = replaced(rep, i, x->ops[0]);
                            continue;
                        }
                        set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, c - s2)});
                        changed = true;
                    }
                    c = i->ops[1]->imm;
                    x = i->ops[0];
                }
                if (i->op == Op::Shl && (i->ty == Ty::I32 || i->ty == Ty::I64) && (x->op == Op::Shr || x->op == Op::Sar)
                    && x->ty == i->ty && x->ops[1]->is_const(c) && c > 0 && c < (i->ty == Ty::I64 ? 64 : 32)) {
                    if (single_use(x)) {
                        i->set_op(Op::And);
                        i64 m = i64(~u64{0} << c);
                        set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, m)});
                        if (usize(i->ops[0]->id) < nuses.size()) ++nuses[i->ops[0]->id];
                        --nuses[x->id];
                        changed = true;
                        continue;
                    }
                }
                auto pow2_as_unsigned = [&] {
                    return is_pow2(c) || (i->ty == Ty::I32 && c == INT32_MIN) || (i->ty == Ty::I64 && c == INT64_MIN);
                };
                if (i->op == Op::Mul && pow2_as_unsigned()) {
                    i->set_op(Op::Shl, is_pow2(c));
                    set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ty, __builtin_ctzll(u64(c))));
                    changed = true;
                } else if (i->op == Op::UDiv && pow2_as_unsigned()) {
                    i->set_op(Op::Shr);
                    set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ty, __builtin_ctzll(u64(c))));
                    changed = true;
                } else if ((i->op == Op::SDiv || i->op == Op::SRem) && is_pow2(c) && c > 1
                           && ((i->op == Op::SDiv && i->nsw) || (known_zero_bits(x) & (c - 1)) == u64(c - 1)
                               || known_multiple_of_pow2(x, __builtin_ctzll(u64(c)), b))) {
                    if (i->op == Op::SDiv) {
                        i->set_op(Op::Sar);
                        i->nsw = true;
                        set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ty, __builtin_ctzll(u64(c))));
                    } else {
                        replaced(rep, i, IRBuilder(f).at_index(b, k++).constant(i->ty, 0));
                    }
                    changed = true;
                    continue;
                } else if (lower_div && (i->op == Op::SDiv || i->op == Op::SRem) && is_pow2(c) && c > 1) {
                    int w = i->ty == Ty::I64 ? 64 : 32;
                    int sh = __builtin_ctzll(u64(c));
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* adj = find_quotient(x, -c, i->ty, true, b);
                    if (!adj) {
                        Inst* sign = sh == 1 ? x : ib.make(Op::Sar, i->ty, {x, ib.constant(i->ty, w - 1)});
                        Inst* bias = ib.make(Op::Shr, i->ty, {sign, ib.constant(i->ty, w - sh)});
                        adj = ib.make(Op::Add, i->ty, {x, bias});
                        quotients.push_back({x, -c, adj, b, i->ty, true});
                    }
                    if (i->op == Op::SDiv) {
                        i->set_op(Op::Sar);
                        set_operands(i, {adj, ib.constant(i->ty, sh)});
                    } else {
                        Inst* rounded = ib.make(Op::And, i->ty, {adj, ib.constant(i->ty, -c)});
                        i->set_op(Op::Sub);
                        set_operands(i, {x, rounded});
                    }
                    changed = true;
                } else if (Inst* q0 = lower_div && !quotients.empty() && is_div(i->op)
                               ? find_quotient(x, c, i->ty, i->op == Op::SDiv || i->op == Op::SRem, b)
                               : nullptr) {
                    auto ib = IRBuilder(f).at(b, k);
                    i->nsw = false;
                    from_quotient(ib, i, x, c, q0);
                    changed = true;
                } else if (lower_div && (i->op == Op::SDiv || i->op == Op::SRem) && i->ty == Ty::I32 && c >= 3
                           && c <= INT32_MAX) {
                    i64 M;
                    int sh;
                    signed_magic(i32(c), 32, &M, &sh);
                    auto ib = IRBuilder(f).at(b, k);
                    if (arch_info.arch == Arch::A64) {
                        bool pos = known_zero_bits(x) >> 31 & 1;
                        Inst* p = ib.make(Op::Mul, Ty::I64, {ib.make(pos ? Op::ZExt : Op::SExt, Ty::I64, {x}), ib.constant(Ty::I64, i64(u32(M)))});
                        Inst* q = ib.make(Op::Trunc, Ty::I32, {ib.make(pos ? Op::Shr : Op::Sar, Ty::I64, {p, ib.constant(Ty::I64, 32 + sh)})});
                        if (!pos) q = ib.make(Op::Add, Ty::I32, {q, ib.make(Op::Shr, Ty::I32, {x, ib.constant(Ty::I32, 31)})});
                        quotients.push_back({x, c, q, b, i->ty, true});
                        from_quotient(ib, i, x, c, q);
                        changed = true;
                        continue;
                    }
                    Inst* wide = ib.make(Op::SExt, Ty::I64, {x});
                    Inst* prod = ib.make(Op::Mul, Ty::I64, {wide, ib.constant(Ty::I64, M)});
                    Inst* hi = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::Sar, Ty::I64, {prod, ib.constant(Ty::I64, M < 0 ? 32 : 32 + sh)})});
                    if (M < 0) hi = ib.make(Op::Add, Ty::I32, {hi, x});
                    if (M < 0 && sh) hi = ib.make(Op::Sar, Ty::I32, {hi, ib.constant(Ty::I32, sh)});
                    Inst* q = ib.make(Op::Add, Ty::I32, {hi, ib.make(Op::Shr, Ty::I32, {x, ib.constant(Ty::I32, 31)})});
                    quotients.push_back({x, c, q, b, i->ty, true});
                    from_quotient(ib, i, x, c, q);
                    changed = true;
                } else if (lower_div && i->op == Op::SDiv && i->nsw && c >= 3) {
                    int sh = __builtin_ctzll(u64(c));
                    u64 d = u64(c) >> sh, inv = d;
                    for (int it = 0; it < 5; ++it) inv *= 2 - d * inv;
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* q = x;
                    if (sh) {
                        q = ib.make(Op::Sar, i->ty, {x, ib.constant(i->ty, sh)});
                        q->nsw = true;
                        touch(q);
                    }
                    i->set_op(Op::Mul);
                    set_operands(i, {q, ib.constant(i->ty, i64(inv))});
                    changed = true;
                } else if (lower_div && (i->op == Op::SDiv || i->op == Op::SRem) && i->ty == Ty::I64 && c >= 3
                           && target_ops().mulh) {
                    i64 M;
                    int sh;
                    signed_magic(c, 64, &M, &sh);
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* hi = ib.make(Op::MulHS, Ty::I64, {x, ib.constant(Ty::I64, M)});
                    if (M < 0) hi = ib.make(Op::Add, Ty::I64, {hi, x});
                    if (sh) hi = ib.make(Op::Sar, Ty::I64, {hi, ib.constant(Ty::I64, sh)});
                    Inst* q = ib.make(Op::Add, Ty::I64, {hi, ib.make(Op::Shr, Ty::I64, {x, ib.constant(Ty::I64, 63)})});
                    quotients.push_back({x, c, q, b, i->ty, true});
                    from_quotient(ib, i, x, c, q);
                    changed = true;
                } else if (lower_div && (i->op == Op::UDiv || i->op == Op::URem) && !pow2_as_unsigned() && c != 0) {
                    u64 d = i->ty == Ty::I64 ? u64(c) : u32(c);
                    if (i->ty == Ty::I64) lowered_max.push_back({i, i->op == Op::URem ? d - 1 : umax(x) / d});
#if FTLC_CUDA
                    if (machine.slow_division && umax(x) / d <= 1) [[unlikely]] {
                        auto ib = IRBuilder(f).at(b, k);
                        Inst* by = ib.constant(i->ty, c);
                        Inst* one = ib.cmp(Op::Uge, x, by);
                        if (i->op == Op::URem) set_form(i, Op::Select, {one, ib.make(Op::Sub, i->ty, {x, by}), x});
                        else if (i->ty == Ty::I64) set_form(i, Op::ZExt, {one});
                        else set_form(i, Op::Copy, {one});
                        changed = true;
                        continue;
                    }
#endif
                    int p32 = 0;
                    u64 m32 = 0;
                    auto narrow = [&] {
                        return umax(x) <= UINT32_MAX || (x->op == Op::Load && !x->mem_signed && x->mem == Ty::I32);
                    };
                    if ((i->ty == Ty::I32 || (i->ty == Ty::I64 && d <= UINT32_MAX && narrow()))
                        && unsigned_magic32(u32(d), &m32, &p32)) {
                        auto ib = IRBuilder(f).at(b, k);
                        Inst* n = i->ty == Ty::I32 ? ib.make(Op::ZExt, Ty::I64, {x}) : x;
                        Inst* prod = ib.make(Op::Mul, Ty::I64, {n, ib.constant(Ty::I64, i64(m32))});
                        Inst* q = ib.make(Op::Shr, Ty::I64, {prod, ib.constant(Ty::I64, p32)});
                        if (i->ty == Ty::I32) q = ib.make(Op::Trunc, Ty::I32, {q});
                        quotients.push_back({x, c, q, b, i->ty, false});
                        from_quotient(ib, i, x, c, q);
                        changed = true;
                        continue;
                    }
                    if (!target_ops().mulh) continue;
                    u64 m;
                    int sh;
                    bool add_variant;
                    int pre_shift = 0;
                    unsigned_magic64(d, i->ty == Ty::I64 ? 64 : 32, &m, &sh, &add_variant, &pre_shift);
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* n = i->ty == Ty::I64 ? x : ib.make(Op::ZExt, Ty::I64, {x});
                    if (pre_shift) n = ib.make(Op::Shr, Ty::I64, {n, ib.constant(Ty::I64, pre_shift)});
                    Inst* t = ib.make(Op::MulHU, Ty::I64, {n, ib.constant(Ty::I64, i64(m))});
                    Inst* q = t;
                    if (add_variant) {
                        Inst* half = ib.make(Op::Shr, Ty::I64, {ib.make(Op::Sub, Ty::I64, {n, t}), ib.constant(Ty::I64, 1)});
                        q = ib.make(Op::Add, Ty::I64, {t, half});
                    }
                    if (sh) q = ib.make(Op::Shr, Ty::I64, {q, ib.constant(Ty::I64, sh)});
                    if (i->ty == Ty::I32) q = ib.make(Op::Trunc, Ty::I32, {q});
                    quotients.push_back({x, c, q, b, i->ty, false});
                    from_quotient(ib, i, x, c, q);
                    changed = true;
                } else if (i->op == Op::URem && pow2_as_unsigned()) {
                    i->set_op(Op::And);
                    set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ty, i64(u64(c) - 1)));
                    changed = true;
                } else if (i->op == Op::MulHU && i->ty == Ty::I64 && pow2_as_unsigned() && c != 1) {
                    i->set_op(Op::Shr);
                    set_operand(i, 1, IRBuilder(f).at(b, k).constant(Ty::I64, 64 - __builtin_ctzll(u64(c))));
                    changed = true;
                } else if (i->op == Op::Shr && c > 0 && c < (i->ty == Ty::I64 ? 64 : 32) && x->ty == i->ty
                           && x->ops.size() == 2 && x->ops[1]->is_const()
                           && ((x->op == Op::Shl && x->ops[1]->imm == c)
                               || (x->op == Op::Mul && u64(x->ops[1]->imm) == u64{1} << c))) {
                    i->set_op(Op::And);
                    set_operands(i, {x->ops[0], IRBuilder(f).at(b, k).constant(i->ty, i64(~u64{0} >> (64 - (i->ty == Ty::I64 ? 64 : 32) + c)))});
                    changed = true;
                }
            }
        commute_rule:
            if (i->ops.size() == 2 && i->ops[0]->is_const() && (is_commutative(i->op) || i->op == Op::MulHU)
                && !i->ops[1]->is_const()) {
                edit_ops(i, [](OpList& o) { swap(o[0], o[1]); });
                changed = true;
            }
            if (i->op != Op::Select && i->op != Op::Eq && i->op != Op::Ne) continue;
            if (i->op == Op::Select && (i->ops[0]->op == Op::Eq || i->ops[0]->op == Op::Ne) && i->ops[0]->ty == Ty::I32
                && i->ops[0]->ops[1]->is_const() && i->ops[0]->ops[1]->imm == 0 && is_compare(i->ops[0]->ops[0]->op)) {
                bool eq = i->ops[0]->op == Op::Eq;
                set_operand(i, 0, i->ops[0]->ops[0]);
                if (eq) edit_ops(i, [](OpList& o) { swap(o[1], o[2]); });
                changed = true;
                continue;
            }
            if (i->op == Op::Select && (i->ops[0]->op == Op::Eq || i->ops[0]->op == Op::Ne)
                && i->ops[0]->ops[1]->is_const() && i->ops[0]->ops[1]->imm == 0) {
                Inst* x = i->ops[0]->ops[0];
                bool eq = i->ops[0]->op == Op::Eq;
                Inst* z = eq ? i->ops[1] : i->ops[2];
                Inst* n = eq ? i->ops[2] : i->ops[1];
                i64 w = x->ty == Ty::I64 ? 64 : 32;
                if (z->is_const() && (x->ty == Ty::I32 || x->ty == Ty::I64)) {
                    Inst* scan = nullptr;
                    if ((n->op == Op::Ctz || n->op == Op::Clz) && n->ops[0] == x && n->ty == x->ty && i->ty == x->ty
                        && z->imm == w) {
                        set_imm(n, 1);
                        scan = n;
                    } else if (n->op == Op::Trunc && i->ty == Ty::I32 && x->ty == Ty::I64 && z->imm == 64
                               && (n->ops[0]->op == Op::Ctz || n->ops[0]->op == Op::Clz) && n->ops[0]->ops[0] == x) {
                        set_imm(n->ops[0], 1);
                        scan = n;
                    }
                    if (scan) {
                        changed = replaced(rep, i, scan);
                        continue;
                    }
                }
            }
            if (i->op == Op::Select && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[0]->ty == Ty::I32
                && is_boolean(i->ops[0])) {
                Inst* c = i->ops[0];
                Inst* a = i->ops[1];
                Inst* e = i->ops[2];
                auto step = [](const Inst* x, const Inst* y) {
                    return (x->op == Op::Add || x->op == Op::Xor) && x->ops[0] == y && x->ops[1]->is_const()
                            && x->ops[1]->imm == 1 ? x->op : Op::Const;
                };
                Op sa = step(a, e), se = step(e, a);
                bool inc = sa != Op::Const, inc_neg = !inc && se != Op::Const;
                if (is_compare(c->op)) {
                    bool counter = false;
                    Inst* x = inc ? e : a;
                    if ((inc ? sa : se) == Op::Add && x->op == Op::Phi)
                        for (Inst* o : x->ops) counter |= o == i;
                    inc = inc && counter;
                    inc_neg = inc_neg && counter;
                }
                if (inc || inc_neg) {
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* bit = c;
                    bool sub = inc_neg && is_compare(c->op);
                    if (inc_neg && !sub) bit = ib.make(Op::Xor, Ty::I32, {c, ib.constant(Ty::I32, 1)});
                    if (i->ty == Ty::I64) bit = ib.make(Op::ZExt, Ty::I64, {bit});
                    i->set_op(sub ? Op::Sub : inc ? sa : se);
                    set_operands(i, {sub ? e : inc ? e : a, bit});
                    changed = true;
                    continue;
                }
                auto xk = [](const Inst* v, const Inst* x) {
                    return v->op == Op::Xor && v->ops[0] == x && v->ops[1]->is_const();
                };
                bool on = !is_compare(c->op) && xk(a, e), off = !is_compare(c->op) && xk(e, a);
                if (on || off) {
                    auto ib = IRBuilder(f).at(b, k);
                    Inst* bit = c;
                    if (i->ty == Ty::I64) bit = ib.make(Op::ZExt, Ty::I64, {bit});
                    Inst* m = on ? ib.make(Op::Sub, i->ty, {ib.constant(i->ty, 0), bit})
                                 : ib.make(Op::Add, i->ty, {bit, ib.constant(i->ty, -1)});
                    Inst* x = on ? e : a;
                    i->set_op(Op::Xor);
                    set_operands(i, {x, ib.make(Op::And, i->ty, {m, (on ? a : e)->ops[1]})});
                    changed = true;
                    continue;
                }
                if (i->ty == Ty::I32 && !is_compare(c->op) && a->op == Op::Xor && (a->ops[0] == e || a->ops[1] == e)) {
                    Inst* y = a->ops[0] == e ? a->ops[1] : a->ops[0];
                    if (y != e && is_boolean(y)) {
                        Inst* bit = IRBuilder(f).at(b, k).make(Op::And, Ty::I32, {c, y});
                        i->set_op(Op::Xor);
                        set_operands(i, {e, bit});
                        changed = true;
                        continue;
                    }
                }
            }
            if ((i->op == Op::Ne || i->op == Op::Eq) && i->ops[0]->op == Op::Select && i->ops[1]->is_const()) {
                Inst* sel = i->ops[0];
                Inst* c = sel->ops[0];
                i64 k3 = i->ops[1]->imm;
                auto differs = [&](const Inst* x, bool on_true) {
                    if (c->ops.size() != 2 || c->ops[0] != x || !c->ops[1]->is_const(k3)) return false;
                    Op o = c->op;
                    return on_true ? o == Op::Ult || o == Op::Ugt || o == Op::Slt || o == Op::Sgt
                                   : o == Op::Ule || o == Op::Uge || o == Op::Sle || o == Op::Sge;
                };
                auto known = [&](const Inst* x, bool on_true) { return x->is_const() || differs(x, on_true); };
                if (known(sel->ops[1], true) && known(sel->ops[2], false) && c->ty == Ty::I32 && is_boolean(c)) {
                    bool eq = i->op == Op::Eq;
                    bool t = sel->ops[1]->is_const(k3) == eq;
                    bool e = sel->ops[2]->is_const(k3) == eq;
                    if (t && !e) {
                        changed = replaced(rep, i, c);
                        continue;
                    }
                    if (!t && e) {
                        i->set_op(Op::Eq);
                        set_operands(i, {c, IRBuilder(f).at(b, k).constant(Ty::I32, 0)});
                        changed = true;
                        continue;
                    }
                }
                if (Inst* x = decided_arm(i)) {
                    set_operand(i, 0, x);
                    changed = true;
                }
            }
            if (i->op == Op::Ne && i->ops[1]->is_const(0)
                       && (is_compare(i->ops[0]->op)
                           || (i->ty == i->ops[0]->ty && i->ops[0]->op != Op::Load && is_boolean(i->ops[0]))
                           || (i->ops[0]->op == Op::Call && i->ops[0]->callee == &f && f.ret_bool))) {
                changed = replaced(rep, i, i->ops[0]);
            } else if (i->op == Op::Eq && i->ops[1]->is_const(0) && is_compare(i->ops[0]->op)
                       && i->ops[0]->op < Op::FEq) {
                Inst* c = i->ops[0];
                i->set_op(inverted_compare(c->op));
                set_operands(i, c->ops);
                changed = true;
            }
        }
    }
    f.may_rem |= rem_left;
    if (changed) {
        rep.apply(f, true);
    }
    return changed;
}

template <bool Count> static bool dead_code(Function& f, u32* uses) {
    thread_local Vec<u8> state;
    thread_local u8 gen = 0;
    if ((gen = u8(gen + 2)) == 0) state.assign(state.size(), 0), gen = 2;
    if (state.size() < usize(f.next_id)) state.resize(usize(f.next_id));
    u8* st = state.data();
    const u8 live = gen, passed = u8(gen + 1);
    Scratch<Vec<Inst*>> revived;
    Scratch<Vec<Block*>> holes;
    usize dead = 0;
    auto mark_operands = [&](Inst* i) {
        for (Inst* o : i->ops) {
            if constexpr (Count) ++uses[o->id];
            u8& s = st[o->id];
            if (s == live) continue;
            if (s == passed) --dead, revived.push_back(o);
            s = live;
        }
    };
    for (usize bi = f.blocks.size(); bi-- > 0;) {
        Block* b = f.blocks[bi];
        bool any = false;
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* i = b->insts[k];
            u8& s = st[i->id];
            if (s != live) {
                if (!((has_side_effects(i->op) && !pure_call(i)) || i->op == Op::Arg)) {
                    s = passed, ++dead, any = true;
                    continue;
                }
                s = live;
            }
            mark_operands(i);
        }
        while (!revived.empty()) mark_operands(take_back(revived));
        if (any) holes.push_back(b);
    }
    if (!dead) return false;
    for (Block* b : holes) b->erase_if([st, live](Inst* i) { return st[i->id] != live; });
    return true;
}

bool eliminate_dead_code(Function& f) {
    return dead_code<false>(f, nullptr);
}

bool eliminate_dead_code(Function& f, Vec<u32>& uses) {
    uses.assign(usize(f.next_id), 0);
    return dead_code<true>(f, uses.data());
}

bool fold_constant_branches(Function& f) {
    bool changed = false;
    bool int_ret = f.ret_ty == Ty::I32 || f.ret_ty == Ty::I64 || f.ret_ty == Ty::I8 || f.ret_ty == Ty::I16;
    auto bool_returns = [&f, int_ret](const Block* x, const Block* y, const Inst* c) {
        if (!int_ret || !(is_compare(c->op) || (c->op == Op::Call && c->callee == &f && f.ret_bool)) || c->ty != Ty::I32)
            return -1;
        auto k = [&f](const Block* z) -> i64 {
            const Inst* t = z->terminator();
            if (!t || t->op != Op::Ret || t->ops.size() != 1 || z->insts.size() > 2
                || (z->insts.size() == 2 && z->insts[0] != t->ops[0]))
                return -1;
            const Inst* r = t->ops[0];
            return r->op == Op::Const && r->ty == f.ret_ty && (r->imm == 0 || r->imm == 1) ? r->imm : -1;
        };
        i64 a = k(x), d = k(y);
        return a >= 0 && d >= 0 && a != d ? int(a) : -1;
    };
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (t && t->op == Op::Switch && t->ops[0]->is_const()) {
            Block* keep = b->succs[switch_succ(f, t, t->ops[0]->imm)];
            for (Block* x : b->succs)
                if (x != keep) remove_pred(x, b);
            b->succs = {keep};
        } else if (t && t->op == Op::Switch && f.switches[t->imm].weights == ~0u
                   && !f.switches[t->imm].in_range) {
            Block* d = b->succs[0];
            Vec<u32> to(b->succs.size(), 0);
            BlockList keep{d};
            for (usize k = 1; k < b->succs.size(); ++k) {
                Block* x = b->succs[k];
                if (same_successor(b, x, d)) continue;
                to[k] = u32(keep.size());
                keep.push_back(x);
            }
            if (keep.size() == b->succs.size()) continue;
            for (Block* x : b->succs)
                if (!contains(keep, x)) remove_pred(x, b);
            b->succs = keep;
            if (keep.size() > 1) {
                SwitchTable sw = f.switches[t->imm];
                auto begin = u32(f.switch_cases.size());
                for (u32 c = sw.begin; c < sw.end; ++c)
                    f.switch_cases.push_back({f.switch_cases[c].lo, f.switch_cases[c].hi, to[f.switch_cases[c].succ]});
                set_imm(t, i64(f.switches.size()));
                f.switches.push_back({begin, u32(f.switch_cases.size()), false, ~0u});
                changed = true;
                continue;
            }
        } else if (!t || t->op != Op::CondBr) {
            continue;
        } else if (t->ops[0]->is_const()) {
            Block* keep = t->ops[0]->imm ? b->succs[0] : b->succs[1];
            remove_pred(t->ops[0]->imm ? b->succs[1] : b->succs[0], b);
            b->succs = {keep};
        } else if ((b->succs[0]->insts.size() == 1 || b->succs[1]->insts.size() == 1 || b->succs[0] == b->succs[1])
                   && same_successor(b, b->succs[0], b->succs[1])) {
            usize x = b->succs[0]->insts.size() == 1 && b->succs[0]->succs.size() == 1
                && b->succs[0]->succs[0] == b->succs[1];
            remove_pred(b->succs[1 - x], b);
            b->succs = {b->succs[x]};
        } else if (int k = bool_returns(b->succs[0], b->succs[1], t->ops[0]); k >= 0) {
            Inst* v = t->ops[0];
            IRBuilder ib = IRBuilder(f).before_terminator(b);
            if (k == 0 && is_int_compare(v->op)) v = ib.make(inverted_compare(v->op), Ty::I32, {v->ops[0], v->ops[1]});
            else if (k == 0) v = ib.make(Op::Xor, Ty::I32, {v, ib.constant(Ty::I32, 1)});
            if (f.ret_ty == Ty::I64) v = ib.make(Op::ZExt, Ty::I64, {v});
            else if (f.ret_ty != Ty::I32) v = ib.make(Op::Trunc, f.ret_ty, {v});
            remove_pred(b->succs[0], b);
            remove_pred(b->succs[1], b);
            b->succs.clear();
            set_form(t, Op::Ret, {v});
            changed = true;
            continue;
        } else {
            continue;
        }
        set_form(t, Op::Br, {});
        changed = true;
    }
    return remove_unreachable(f) || changed;
}

bool simplify_cfg(Function& f) {
    bool changed = fold_constant_branches(f);
    Vec<Pair<Inst*, Inst*>> merged_phis;
    usize nblocks = f.blocks.size();
    Vec<u8> gone;
    for (usize bi = 0; bi < nblocks;) {
        Block* b = f.blocks[bi];
        while (b->succs.size() == 1) {
            Block* s = b->succs[0];
            if (s == b || s->preds.size() != 1 || s == f.blocks[0]) break;
            for (Inst* i : s->insts)
                if (i->op == Op::Phi) {
                    merged_phis.push_back({i, i->ops[0]});
                    kill(i);
                }
            b->edit_insts([&](Vec<Inst*>& v) {
                v.pop_back();
                for (Inst* i : s->insts) {
                    if (i->dead) continue;
                    i->block = b;
                    v.push_back(i);
                }
            });
            b->succs = s->succs;
            for (Block* x : s->succs)
                x->preds.replace(s, b);
            s->succs.clear();
            s->preds.clear();
            s->truncate(0);
            if (gone.empty()) gone.assign(nblocks, 0);
            gone[s->id] = 1;
            changed = true;
        }
        do ++bi;
        while (bi < nblocks && !gone.empty() && gone[bi]);
    }
    if (!gone.empty()) {
        usize w = 0;
        for (usize k = 0; k < nblocks; ++k)
            if (!gone[k]) f.blocks[w++] = f.blocks[k];
        f.blocks.resize(w);
        f.cfg_changed();
    }
    if (!merged_phis.empty()) {
        auto by_phi = [](const Pair<Inst*, Inst*>& a, const Inst* b) { return a.first < b; };
        sort(merged_phis, [](const auto& a, const auto& b) {
            return a.first < b.first;
        });
        auto resolve = [&](Inst* v) {
            while (v->dead) {
                auto it = std::lower_bound(merged_phis.begin(), merged_phis.end(), v, by_phi);
                if (it == merged_phis.end() || it->first != v) break;
                v = it->second;
            }
            return v;
        };
        for (Inst* i : insts_of(f))
            for (Inst* const& o : i->ops)
                if (o->dead) set_operand(i, usize(&o - i->ops.data()), resolve(o));
    }
    for (usize bi = 1; bi < f.blocks.size(); ++bi) {
        Block* e = f.blocks[bi];
        if (e->insts.size() != 1 || e->insts[0]->op != Op::Br) continue;
        Block* s = e->succs[0];
        if (s == e || (!s->insts.empty() && s->insts[0]->op == Op::Phi)) continue;
        if (any_of(e->preds, [&](const Block* p) {
                return p->insts.back()->op == Op::Switch && contains(p->succs, s);
            }))
            continue;
        BlockList preds = e->preds;
        for (Block* p : preds) {
            p->succs.replace(e, s);
            s->preds.push_back(p);
        }
        remove_pred(s, e);
        e->preds.clear();
        e->succs.clear();
        changed = true;
    }
    if (changed) remove_unreachable(f);
    return changed;
}

bool is_float_exact(const Inst* v, int depth) {
    switch (v->op) {
        case Op::FRound32:
        case Op::FExt: return true;
        case Op::Load: return v->mem == Ty::F32;
        case Op::FConst: return f64(f32(v->fimm)) == v->fimm;
        case Op::FNeg: return is_float_exact(v->ops[0], depth);
        case Op::Phi:
            if (depth >= 3) return false;
            for (const Inst* o : v->ops)
                if (o != v && !is_float_exact(o, depth + 1)) return false;
            return true;
        default: return false;
    }
}

}
