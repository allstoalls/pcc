// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

struct ScaledSum {
    Inst* x;
    int up = 0, steps = 0;
    i64 add = 0;
    explicit ScaledSum(Inst* v) : x(v) {
        for (;; ++steps) {
            if (x->ops.size() != 2 || !x->ops[1]->is_const() || std::abs(add) >= i64{1} << 31) break;
            const i64 n = i32(x->ops[1]->imm);
            const int log = n > 0 && std::has_single_bit(u64(n)) ? std::countr_zero(u64(n)) : -1;
            if (x->op == Op::Add) add += n * (i64{1} << up);
            else if (x->op == Op::Sub) add -= n * (i64{1} << up);
            else if (x->op == Op::Shl && n >= 0 && up + n < 31) up += int(n);
            else if (x->op == Op::Mul && log >= 0 && up + log < 31) up += log;
            else break;
            x = x->ops[0];
        }
    }
};

static bool shift_of_sum(Function& f, const KnownBits& known, Inst* i) {
    if ((i->op != Op::Shr && i->op != Op::Sar) || i->ty != Ty::I32 || !i->ops[1]->is_const()) return false;
    if (i->ops[1]->imm <= 0 || i->ops[1]->imm > 30) return false;
    const int s = int(i->ops[1]->imm);
    const ScaledSum sum(i->ops[0]);
    Inst* x = sum.x;
    const int up = sum.up;
    const i64 c = sum.add;
    if (!sum.steps || x->is_const() || x->ty != Ty::I32) return false;
    const u64 zero = known.of(x).zero, most = ~zero & 0xFFFFFFFFu;
    const int low = up + std::countr_one(zero);
    if (low == 0 || low > 31) return false;
    const bool fills = up == 0 && c >= 0 && c < i64{1} << low;
    if (!fills && (c < 0 || (most << up) + u64(c) > INT32_MAX)) return false;

    IRBuilder ib = IRBuilder(f).before(i);
    const auto shift = [&](Op op, Inst* v, i64 by) { return ib.make(op, Ty::I32, {v, ib.constant(Ty::I32, by)}); };
    const auto plus = [&](Inst* v, i64 add) {
        return add ? ib.make(Op::Add, Ty::I32, {v, ib.constant(Ty::I32, add)}) : v;
    };
    const Op op = fills ? i->op : Op::Shr;
    const i64 carried = c >> low << low;
    if (s <= low) {
        if (sum.steps < 2 && up == 0 && c >> s) return false;
        Inst* v = up > s ? shift(Op::Shl, x, up - s) : up < s ? shift(op, x, s - up) : x;
        if (c >> s) set_form(i, Op::Add, {v, ib.constant(Ty::I32, c >> s)});
        else set_form(i, Op::Copy, {v});
        return true;
    }
    if (up == 0) {
        if (carried == c) return false;
        set_form(i, op, {plus(x, carried), ib.constant(Ty::I32, s)});
        return true;
    }
    if (sum.steps < 2 && carried == c && x->op == Op::Add) return false;
    set_form(i, Op::Shr, {plus(x, carried >> up), ib.constant(Ty::I32, s - up)});
    return true;
}

static bool widened_sum(Function& f, const KnownBits& known, Inst* i) {
    if ((i->op != Op::ZExt && i->op != Op::SExt) || i->ty != Ty::I64 || i->ops[0]->ty != Ty::I32) return false;
    const Inst* sum = i->ops[0];
    if (sum->op != Op::Add || !sum->ops[1]->is_const() || sum->ops[0]->is_const()) return false;
    const i64 c = sum->ops[1]->imm;
    if (c <= 0 || c > INT32_MAX || (u64(c) & ~known.of(sum->ops[0]).zero) != 0) return false;
    IRBuilder ib = IRBuilder(f).before(i);
    set_form(i, Op::Add, {ib.make(i->op, Ty::I64, {sum->ops[0]}), ib.constant(Ty::I64, c)});
    return true;
}

static bool low_bits_of_sum(Function& f, const KnownBits& known, Inst* i) {
    if (i->op != Op::And || i->ty != Ty::I32 || !i->ops[1]->is_const() || i->ops[0]->op != Op::Add) return false;
    const u32 mask = u32(i->ops[1]->imm);
    if (mask == 0 || (mask & (mask + 1)) != 0 || mask >> 20) return false;
    Vec<Inst*> work{i->ops[0]}, terms;
    u32 c = 0;
    bool fewer = false;
    while (!work.empty()) {
        Inst* v = take_back(work);
        if (v->is_const()) c += u32(v->imm);
        else if (v->op == Op::Add && terms.size() + work.size() < 6)
            work.push_back(v->ops[0]), work.push_back(v->ops[1]);
        else if ((~known.of(v).zero & mask) == 0) fewer = true;
        else terms.push_back(v);
    }
    if (terms.empty() || terms.size() > 3) return false;
    const bool other_parity = mask == 1 && (c & mask) == 1;
    if (!fewer && (c & mask) == c && !other_parity) return false;
    c &= mask;
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* sum = terms[0];
    for (usize k = 1; k < terms.size(); ++k) sum = ib.make(Op::Add, Ty::I32, {sum, terms[k]});
    if (other_parity) {
        Inst* parity = ib.make(Op::And, Ty::I32, {sum, ib.constant(Ty::I32, 1)});
        set_form(i, Op::Xor, {parity, ib.constant(Ty::I32, 1)});
        return true;
    }
    if (c) sum = ib.make(Op::Add, Ty::I32, {sum, ib.constant(Ty::I32, c)});
    set_operand(i, 0, sum);
    return true;
}

class PairIndex {
   public:
    PairIndex(Function& f, const KnownBits& known) : f_(f), known_(known) {}
    bool simplify(Inst* i) {
        if ((i->op != Op::Add && i->op != Op::Or) || i->ty != Ty::I32) return false;
        for (usize k = 0; k < 2; ++k) {
            const Inst *twice = i->ops[k], *rest = i->ops[1 - k];
            if (twice->ops.size() != 2 || rest->ops.size() != 2) continue;
            const bool sum = i->op == Op::Add || u32(~known_.of(twice).zero & ~known_.of(rest).zero) == 0;
            if (rest->op == Op::And) {
                if (rest->ops[1]->is_const() ? by_constant_mask(i, twice, rest, sum) : by_mask(i, twice, rest, sum))
                    return true;
            } else if ((rest->op == Op::URem || rest->op == Op::SRem) && by_remainder(i, twice, rest, sum)) {
                return true;
            }
        }
        return false;
    }

   private:
    Function& f_;
    const KnownBits& known_;

    static bool minus_one(const Inst* v) { return v->is_const() && i32(v->imm) == -1; }
    static Inst* doubled(const Inst* v) {
        const bool twice = (v->op == Op::Shl && v->ops[1]->is_const(1)) || (v->op == Op::Mul && v->ops[1]->is_const(2));
        return twice ? v->ops[0] : nullptr;
    }
    static u32 factor(const Inst* v) {
        const Inst* by = v->ops[1];
        if (!by->is_const()) return 0;
        if (v->op == Op::Mul) return u32(by->imm);
        return v->op == Op::Shl && by->imm >= 0 && by->imm < 32 ? 1u << by->imm : 0;
    }

    bool by_constant_mask(Inst* i, const Inst* twice, const Inst* rest, bool sum) {
        const u32 m = u32(rest->ops[1]->imm);
        const bool low_ones = (m & (m + 1)) == 0;
        if (m == 0 || m >> 30 || (!sum && !low_ones)) return false;
        Inst* x = rest->ops[0];
        const Inst* high = twice->ops[0];
        const u32 by = factor(twice), possible = ~u32(known_.of(x).zero);
        const bool masked = by == 2 && high->op == Op::And && high->ops[0] == x && high->ops[1]->is_const()
            && (possible & (u32(high->ops[1]->imm) ^ ~m)) == 0;
        const bool shifted = low_ones && by == 2 * (m + 1) && (high->op == Op::Shr || high->op == Op::Sar)
            && high->ops[0] == x && high->ops[1]->is_const(std::popcount(m));
        if (!masked && !shifted) return false;
        IRBuilder ib = IRBuilder(f_).before(i);
        set_form(i, Op::Add, {x, ib.make(Op::And, Ty::I32, {x, ib.constant(Ty::I32, i32(~m))})}), i->nsw = false;
        return true;
    }

    bool by_mask(Inst* i, const Inst* twice, const Inst* rest, bool sum) {
        const Inst* both = twice->ops[0];
        if (factor(twice) != 2 || both->op != Op::And) return false;
        const auto inverse = [&](const Inst* v) -> const Inst* {
            return v->op == Op::Not || (v->op == Op::Xor && minus_one(v->ops[1])) ? v->ops[0] : nullptr;
        };
        for (usize a = 0; a < 4; ++a) {
            Inst *x = rest->ops[a & 1], *high = both->ops[1 - (a >> 1)];
            const Inst* low = rest->ops[1 - (a & 1)];
            if (both->ops[a >> 1] != x) continue;
            const bool below = low->op == Op::Add && minus_one(low->ops[1]);
            const bool negated = high->op == Op::Sub && high->ops[0]->is_const(0) && below
                && high->ops[1] == low->ops[0];
            if (inverse(high) != low && !negated) continue;
            const Inst* ones = inverse(low);
            const bool low_ones = (below && power_of_two(low->ops[0]))
                || (ones && ones->op == Op::Shl && minus_one(ones->ops[0]));
            if (!sum && !low_ones) continue;
            set_form(i, Op::Add, {x, IRBuilder(f_).before(i).make(Op::And, Ty::I32, {x, high})}), i->nsw = false;
            return true;
        }
        return false;
    }

    bool by_remainder(Inst* i, const Inst* twice, const Inst* rest, bool sum) {
        Inst *x = rest->ops[0], *s = rest->ops[1];
        if (!sum && (rest->op == Op::SRem || !power_of_two(s))) return false;
        const auto quotient = [&](const Inst* v) {
            return v->op == (rest->op == Op::URem ? Op::UDiv : Op::SDiv) && v->ops[0] == x && v->ops[1] == s;
        };
        Inst* q = nullptr;
        if (const Inst* p = doubled(twice); p && p->op == Op::Mul) {
            if (quotient(p->ops[0]) && p->ops[1] == s) q = p->ops[0];
            else if (quotient(p->ops[1]) && p->ops[0] == s) q = p->ops[1];
        } else if (twice->op == Op::Mul) {
            for (usize a = 0; a < 2 && !q; ++a) {
                Inst *u = twice->ops[a], *v = twice->ops[1 - a];
                if (quotient(u) && doubled(v) == s) q = u;
                else if (Inst* w = doubled(u); w && v == s && quotient(w)) q = w;
            }
        }
        if (!q) return false;
        set_form(i, Op::Add, {x, IRBuilder(f_).before(i).make(Op::Mul, Ty::I32, {q, s})}), i->nsw = false;
        return true;
    }
};

static bool decide_compare(Function& f, const KnownBits& known, const UnorderedSet<const Inst*>& conditions, Inst* i) {
    if (const int r = known.decide(i); r >= 0) {
        become_const(i, r);
        return true;
    }
    if ((i->op != Op::Eq && i->op != Op::Ne) || !i->ops[1]->is_const()) return false;
    Inst* x = i->ops[0];
    const u64 c = u64(i->ops[1]->imm);
    if (std::has_single_bit(c) && known.most(x) == c) {
        i->set_op(inverted_compare(i->op)), set_operand(i, 1, IRBuilder(f).entry_const(x->ty, 0));
        return true;
    }
    const bool turns_flag = i->op == Op::Eq && x->op == Op::Phi && c == 0 && !(known.most(x) & ~u64{1});
    if (turns_flag && i->ty == x->ty && !conditions.contains(i)) {
        set_form(i, Op::Xor, {x, IRBuilder(f).entry_const(i->ty, 1)});
        return true;
    }
    return false;
}

static bool idle_mask(const KnownBits& known, const Inst* i) {
    if ((i->op != Op::And && i->op != Op::Or) || !i->ops[1]->is_const() || i->ops[0]->is_const()) return false;
    const u64 all = KnownBits::mask(i->ty), c = u64(i->ops[1]->imm) & all;
    const KnownBits::Bits x = known.of(i->ops[0]);
    return i->op == Op::And ? !(~c & all & ~x.zero) : !(c & ~x.one);
}

static bool use_known_bits(Function& f, const KnownBits& known) {
    Replacer rp(f);
    bool any = false, phis = false;
    UnorderedSet<const Inst*> conditions;
    for (const Inst* i : insts_of(f))
        if (i->op == Op::CondBr || i->op == Op::Select) conditions.insert(i->ops[0]);
    for (Block* b : f.blocks) {
        if (b->rpo < 0) continue;
        for (Inst* i : Vec<Inst*>(b->insts)) {
            if (!integer(i->ty) || i->is_const() || has_side_effects(i->op) || i->op == Op::Load || i->op == Op::Call)
                continue;
            if (is_int_compare(i->op)) {
                any |= decide_compare(f, known, conditions, i);
                continue;
            }
            const KnownBits::Bits k = known.of(i);
            if (k.known() == KnownBits::mask(i->ty)) {
                const i64 v = i->ty == Ty::I32 ? i32(k.one) : i64(k.one);
                if (i->op != Op::Phi) become_const(i, v);
                else rp.set(i, IRBuilder(f).entry_const(i->ty, v)), phis = true;
                any = true;
            } else if (idle_mask(known, i)) {
                set_form(i, Op::Copy, {i->ops[0]}), any = true;
            }
        }
    }
    if (phis) rp.apply(f, true);
    PairIndex pairs(f, known);
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (shift_of_sum(f, known, i) || pairs.simplify(i) || low_bits_of_sum(f, known, i)
                || widened_sum(f, known, i))
                any = true, k = b->index_of(i);
        }
    return any;
}

static bool one_widening(Function& f) {
    UnorderedSet<const Inst*> with_sign;
    Vec<Inst*> zeros;
    for (Inst* i : insts_of(f)) {
        if ((i->op != Op::SExt && i->op != Op::ZExt) || i->ty != Ty::I64 || i->ops[0]->ty != Ty::I32) continue;
        if (i->op == Op::SExt) with_sign.insert(i->ops[0]);
        else zeros.push_back(i);
    }
    erase_if(zeros, [&](const Inst* i) { return !with_sign.contains(i->ops[0]); });
    if (zeros.empty()) return false;
    const KnownBits known(f);
    bool any = false;
    for (Inst* i : zeros)
        if (known.of(i->ops[0]).zero >> 31 & 1) i->set_op(Op::SExt), any = true;
    return any;
}

static bool shift_masked_products(Function& f) {
    Vec<u32> uses;
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Shl || i->ty != Ty::I32 || !i->ops[1]->is_const()) continue;
        const Inst *a = i->ops[0], *x = a->op == Op::And && a->ops[1]->is_const() ? a->ops[0] : nullptr;
        if (!x || x->op != Op::Mul || !x->ops[1]->is_const()) continue;
        if (uses.empty()) count_operand_uses(f, uses);
        const i64 by = i->ops[1]->imm;
        if (!used_once(uses, a) || !used_once(uses, x) || by <= 0 || by > 31) continue;
        const auto up = [&](const Inst* c) { return i32(u32(c->imm) << by); };
        IRBuilder ib = IRBuilder(f).before(i);
        Inst* v = ib.make(Op::Mul, Ty::I32, {x->ops[0], ib.constant(Ty::I32, up(x->ops[1]))});
        i->nsw = false, set_form(i, Op::And, {v, ib.constant(Ty::I32, up(a->ops[1]))}), any = true;
    }
    return any;
}

static bool sums_without_carries(Function& f) {
    const KnownBits known(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    const auto masked = [&](const Inst* v) { return (v->op == Op::And || v->op == Op::Or) && used_once(uses, v); };
    const auto part = [&](const Inst* v) { return (v->op == Op::Shl || v->op == Op::Mul) && used_once(uses, v); };
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Add || i->ty != Ty::I32 || i->ops[1]->is_const()) continue;
        const Inst *x = i->ops[0], *y = i->ops[1];
        if (part(x) || part(y) || (!masked(x) && !masked(y))) continue;
        if ((known.most(x) & known.most(y)) != 0) continue;
        i->nsw = i->whole = i->step = false, i->set_op(Op::Or), any = true;
    }
    return any;
}

static bool join_moved_fields(Function& f) {
    struct Field {
        Inst* x = nullptr;
        i64 up = 0;
        u32 mask = 0;
    };
    Vec<u32> uses;
    count_operand_uses(f, uses);
    const auto field = [&](const Inst* v) -> Field {
        if (!used_once(uses, v) || (v->op != Op::And && v->op != Op::Shl) || !v->ops[1]->is_const()) return {};
        Inst* a = v->ops[0];
        const u32 c = u32(v->ops[1]->imm);
        if (v->op == Op::Shl) {
            if (c >= 32 || a->op != Op::And || !a->ops[1]->is_const() || !used_once(uses, a)) return {};
            return {a->ops[0], c, u32(a->ops[1]->imm) << c};
        }
        if ((a->op != Op::Shl && a->op != Op::Shr) || !a->ops[1]->is_const()) return {a, 0, c};
        const i64 by = a->ops[1]->imm;
        if (by <= 0 || by >= 32) return {a, 0, c};
        if (a->op == Op::Shl) return {a->ops[0], by, c & (~0u << by)};
        return {a->ops[0], -by, c & (~0u >> by)};
    };
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Or || i->ty != Ty::I32) continue;
        const Field x = field(i->ops[0]), y = field(i->ops[1]);
        if (!x.x || x.x != y.x || x.up != y.up || x.x->ty != Ty::I32) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        Inst* v = x.x;
        if (x.up) v = ib.make(x.up > 0 ? Op::Shl : Op::Shr, Ty::I32, {v, ib.constant(Ty::I32, std::abs(x.up))});
        set_form(i, Op::And, {v, ib.constant(Ty::I32, i32(x.mask | y.mask))}), any = true;
    }
    return any;
}

static bool join_fields(Function& f) {
    const bool masks = any_inst(f, [](const Inst* i) {
        return i->op == Op::And && i->ty == Ty::I32 && i->ops[1]->is_const();
    });
    bool any = shift_masked_products(f);
    if (masks) any |= sums_without_carries(f), any |= join_moved_fields(f);
    return any;
}

static bool load_signed(Function& f) {
    UnorderedMap<Inst*, bool> only;
    for (const Inst* i : insts_of(f))
        for (Inst* o : i->ops) {
            const bool narrow = o->op == Op::Load && o->ty == Ty::I32 && (o->mem == Ty::I8 || o->mem == Ty::I16);
            if (!narrow || o->mem_signed) continue;
            const bool fits = i->op == (o->mem == Ty::I8 ? Op::SExt8 : Op::SExt16);
            const auto [at, fresh] = only.try_emplace(o, fits);
            if (!fresh) at->second &= fits;
        }
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::SExt8 && i->op != Op::SExt16) continue;
        if (const auto at = only.find(i->ops[0]); at == only.end() || !at->second) continue;
        i->ops[0]->mem_signed = true, set_form(i, Op::Copy, {i->ops[0]}), any = true;
    }
    return any;
}

static bool shift_once(Function& f) {
    Vec<u32> uses;
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Shl || i->ty != Ty::I32 || !i->ops[1]->is_const()) continue;
        const Inst *a = i->ops[0], *x = a->op == Op::And && a->ops[1]->is_const() ? a->ops[0] : nullptr;
        if (!x || (x->op != Op::Shr && x->op != Op::Sar) || !x->ops[1]->is_const()) continue;
        if (uses.empty()) count_operand_uses(f, uses);
        if (!used_once(uses, a) || !used_once(uses, x)) continue;
        const i64 up = i->ops[1]->imm, down = x->ops[1]->imm;
        const u32 mask = u32(a->ops[1]->imm);
        if (up <= 0 || up > 31 || down <= 0 || down > 31 || (x->op == Op::Sar && mask >> (32 - down))) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        Inst* v = x->ops[0];
        if (up != down)
            v = ib.make(up > down ? Op::Shl : Op::Shr, Ty::I32, {v, ib.constant(Ty::I32, std::abs(up - down))});
        i->nsw = false, set_form(i, Op::And, {v, ib.constant(Ty::I32, i32(mask << up))}), any = true;
    }
    return any;
}

static bool offsets_before_masks(Function& f) {
    struct Offset {
        Inst *i, *root;
        i64 add;
    };
    Vec<Offset> found;
    Vec<u32> uses;
    Vec<u8> not_in_sum;
    UnorderedMap<const Inst*, u32> times;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Shl || i->ty != Ty::I32 || !i->ops[1]->is_const(2)) continue;
        const Inst* a = i->ops[0];
        ++times[a];
        if ((a->op != Op::And && a->op != Op::Xor && a->op != Op::Or) || !a->ops[1]->is_const()) continue;
        if (uses.empty()) {
            count_operand_uses(f, uses);
            not_in_sum.assign(uses.size(), 0);
            for (const Inst* u : insts_of(f))
                if (u->op != Op::Add)
                    for (const Inst* o : u->ops) not_in_sum[o->id] = 1;
        }
        if (uses[a->id] != 1 || not_in_sum[i->id]) continue;
        Inst* y = a->ops[0];
        const bool sum = y->op == Op::Add && y->ops[1]->is_const() && uses[y->id] == 1;
        found.push_back({i, sum ? y->ops[0] : y, sum ? y->ops[1]->imm : 0});
        ++times[found.back().root];
    }
    bool any = false;
    for (const auto& [i, root, add] : found) {
        if (times[root] < 2) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        const auto up = [](i64 v) { return wrap_to(Ty::I32, i64(u64(v) << 2)); };
        const i64 mask = i->ops[0]->ops[1]->imm;
        Inst* t = ib.make(Op::Shl, Ty::I32, {root, ib.constant(Ty::I32, 2)});
        if (add) t = ib.make(Op::Add, Ty::I32, {t, ib.constant(Ty::I32, up(add))});
        i->nsw = false, set_form(i, i->ops[0]->op, {t, ib.constant(Ty::I32, up(mask))}), any = true;
    }
    return any;
}

struct WordPart {
    u32 bits = 0;
    bool sign = false;
    i64 at = 0;
    explicit WordPart(const Inst* i) {
        const Inst* by = i->ops.size() > 1 ? i->ops[1] : nullptr;
        if (i->op == Op::And && by->is_const()) {
            bits = by->imm == 255 ? 8 : by->imm == 65535 ? 16 : 0;
        } else if (i->op == Op::ZExt8 || i->op == Op::SExt8) {
            bits = 8, sign = i->op == Op::SExt8;
        } else if (i->op == Op::ZExt16 || i->op == Op::SExt16) {
            bits = 16, sign = i->op == Op::SExt16;
        } else if ((i->op == Op::Shr || i->op == Op::Sar) && (by->is_const(24) || by->is_const(16))) {
            bits = 32 - u32(by->imm), at = by->imm / 8, sign = i->op == Op::Sar;
        }
    }
};

static bool loads_neighbor(const Inst* load) {
    const auto [base, off] = base_offset(load->ops[0], false);
    return any_of(load->block->insts, [&](const Inst* o) {
        if (o == load || o->op != Op::Load || o->mem != Ty::I32) return false;
        const auto [other_base, other_off] = base_offset(o->ops[0], false);
        return other_base == base && std::abs(other_off - off) < 16;
    });
}

static bool load_masked(Function& f) {
    Vec<u32> uses;
    bool any = false;
    for (Block* b : f.blocks)
        for (usize n = 0; n < b->insts.size(); ++n) {
            Inst* i = b->insts[n];
            if (i->ty != Ty::I32) continue;
            WordPart part(i);
            if (!part.bits) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            Inst* x = i->ops[0];
            const bool shifted = (x->op == Op::Shr || x->op == Op::Sar) && x->ty == Ty::I32 && x->ops[1]->is_const();
            if (!part.at && shifted && used_once(uses, x)) {
                const i64 by = x->ops[1]->imm;
                if (by % part.bits || by + part.bits > 32) continue;
                part.at = by / 8, x = x->ops[0];
            }
            if (x->op != Op::Load || x->ty != Ty::I32 || x->mem != Ty::I32 || !used_once(uses, x)) continue;
            if (loads_neighbor(x)) continue;
            if (part.at) {
                Inst* a = x->ops[0];
                IRBuilder ib = IRBuilder(f).before(x);
                set_operands(x, {ib.make(Op::Add, a->ty, {a, ib.entry_const(a->ty, part.at)})});
            }
            x->mem = part.bits == 8 ? Ty::I8 : Ty::I16, x->mem_signed = part.sign;
            set_form(i, Op::Copy, {x});
            any = true;
        }
    return any;
}

static bool order_fields(Function& f, Inst* i, const Vec<u32>& uses) {
    Vec<Inst*> parts, work{i};
    while (!work.empty() && parts.size() < 9) {
        const Inst* v = work.back();
        if (v != i && (v->op != Op::Or || v->ty != Ty::I32 || !used_once(uses, v))) {
            parts.push_back(take_back(work));
            continue;
        }
        work.pop_back(), work.push_back(v->ops[1]), work.push_back(v->ops[0]);
    }
    const auto up = [&](const Inst* v) -> i64 {
        if (v->is_const()) return 99;
        return v->op == Op::Shl && v->ops[1]->is_const() && used_once(uses, v) ? v->ops[1]->imm : 0;
    };
    if (parts.size() < 3 || parts.size() > 8) return false;
    if (count_if(parts, [&](const Inst* v) { return up(v) > 0 && up(v) < 32; }) < 2) return false;
    if (count_if(parts, [&](const Inst* v) { return !up(v); }) != 1) return false;
    if (std::ranges::is_sorted(parts, {}, up)) return false;
    stable_sort(parts, {}, up);
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* v = parts[0];
    for (usize k = 1; k + 1 < parts.size(); ++k) v = ib.make(Op::Or, Ty::I32, {v, parts[k]});
    set_form(i, Op::Or, {v, parts.back()});
    return true;
}

static bool choose_float(Function& f, Inst* i) {
    Inst* c = i->ops[0]->op == Op::ZExt || i->ops[0]->op == Op::SExt ? i->ops[0]->ops[0] : i->ops[0];
    if (!is_compare(c->op) || c->ty != Ty::I32) return false;
    Inst *yes = f.new_inst(Op::FConst, Ty::F32), *no = f.new_inst(Op::FConst, Ty::F32);
    IRBuilder ib = IRBuilder(f).before(i);
    yes->fimm = 1, no->fimm = 0, ib.put(yes), ib.put(no);
    set_form(i, Op::Select, {c, yes, no});
    return true;
}

static bool parts_of_words(Function& f) {
    bool any = false;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    Vec<u8> inner(uses.size(), 0);
    for (const Inst* i : insts_of(f))
        if (i->op == Op::Or && i->ty == Ty::I32)
            for (const Inst* o : i->ops)
                if (o->op == Op::Or && used_once(uses, o)) inner[o->id] = 1;
    for (Inst* i : listed_insts_of(f)) {
        const Inst* x = i->ops.empty() ? nullptr : i->ops[0];
        if (i->op == Op::Trunc && i->ty == Ty::I32 && x->op == Op::FToSI && x->imm == fp_to_u32_saturated
            && used_once(uses, x)) {
            set_form(i, Op::FToSI, {x->ops[0]}), i->nsw = false, i->imm = fp_to_u32_saturated, any = true;
        } else if ((i->op == Op::SIToF || i->op == Op::UIToF) && i->ty == Ty::F32) {
            any |= choose_float(f, i);
        } else if (i->op == Op::Or && i->ty == Ty::I32 && usize(i->id) < inner.size() && !inner[i->id]) {
            any |= order_fields(f, i, uses);
        }
    }
    return any;
}

}
