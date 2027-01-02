// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

class LeastValue {
   public:
    static constexpr i64 unknown = INT64_MIN;
    static constexpr i64 never = INT64_MAX;

    i64 of(const Inst* v) {
        sums_.clear(), work_.clear(), least_ = never;
        if (!follow(v, 0)) return unknown;
        for (usize k = 0; k < work_.size(); ++k) {
            const Inst* p = work_[k];
            const i64 sum = sums_[p];
            if (!std::ranges::all_of(p->ops, [&](const Inst* o) { return follow(o, sum); })) return unknown;
        }
        return least_;
    }

   private:
    static constexpr usize most_phis = 64;
    UnorderedMap<const Inst*, i64> sums_;
    Vec<const Inst*> work_;
    i64 least_ = never;

    bool follow(const Inst* v, i64 sum) {
        i64 more = 0;
        for (; v->op == Op::Add && v->nsw && v->ops[1]->is_const(); v = v->ops[0]) more += i32(v->ops[1]->imm);
        sum += more;
        if (v->op != Op::Phi) {
            if (!v->is_const() && known_umax(v) > INT32_MAX) return false;
            least_ = min(least_, sum + (v->is_const() ? i32(v->imm) : 0));
            return true;
        }
        if (more < 0 && !work_.empty()) return false;
        const auto [p, fresh] = sums_.try_emplace(v, sum);
        if (!fresh && p->second <= sum) return true;
        p->second = sum, work_.push_back(v);
        return sums_.size() <= most_phis;
    }
};

static bool fold_counter_tests(Function& f) {
    LeastValue least;
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op < Op::Eq || i->op > Op::Sge) continue;
        const Inst *v = i->ops[0], *bound = i->ops[1];
        if (v->ty != Ty::I32 || !bound->is_const() || (v->op != Op::Add && v->op != Op::Phi)) continue;
        const i64 lo = least.of(v), k = i32(bound->imm);
        if (lo == LeastValue::unknown || lo == LeastValue::never || lo < k) continue;
        const bool above = lo > k;
        if (i->op == Op::Slt || (above && (i->op == Op::Eq || i->op == Op::Sle))) become_const(i, 0);
        else if (i->op == Op::Sge || (above && (i->op == Op::Ne || i->op == Op::Sgt))) become_const(i, 1);
        else continue;
        any = true;
    }
    return any;
}

static i64 room_above(const Inst* r, const Block* b, Op less) {
    i64 room = 0;
    for (; b; b = b->idom != b ? b->idom : nullptr) {
        if (b->preds.size() != 1) continue;
        const Block* from = b->preds[0];
        const Inst* t = from->terminator();
        if (t->op != Op::CondBr || from->succs[0] != b || from->succs[1] == b) continue;
        const Inst* test = t->ops[0];
        if (test->op != less || test->ops[0] != r) continue;
        const Inst* sum = test->ops[1];
        if (sum->op == Op::Add && sum->ops[0] == r && sum->ops[1]->is_const()) room = max(room, sum->ops[1]->imm);
    }
    return room;
}

static bool widen_sums(Function& f) {
    number_blocks(f), compute_rpo(f), compute_dominators(f);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::ZExt) continue;
            const Inst* sum = i->ops[0];
            if (sum->op != Op::Add || sum->ty != Ty::I32 || !sum->ops[1]->is_const()) continue;
            Inst* r = sum->ops[0];
            const i64 n = sum->ops[1]->imm;
            if (n <= 0 || n > room_above(r, b, Op::Ult)) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            Inst* wide = ib.make(Op::ZExt, i->ty, {r});
            set_form(i, Op::Add, {wide, ib.constant(i->ty, n)});
            any = true;
        }
    return any;
}

static bool narrow_sums(Function& f) {
    Vec<u32> uses;
    count_operand_uses(f, uses);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* t = b->insts[at];
            if (t->op != Op::Trunc || t->ty != Ty::I32) continue;
            const Inst* s = t->ops[0];
            if (s->op != Op::Add || s->ty != Ty::I64 || uses[s->id] != 1) continue;
            for (usize k = 0; k < 2; ++k) {
                const Inst* wide = s->ops[k];
                if ((wide->op != Op::SExt && wide->op != Op::ZExt) || wide->ops[0]->ty != Ty::I32) continue;
                Inst* low = IRBuilder(f).at(b, at).make(Op::Trunc, Ty::I32, {s->ops[1 - k]});
                set_form(t, Op::Add, {wide->ops[0], low});
                at = b->index_near(t, at), any = true;
                break;
            }
        }
    return any;
}

class RoundCounter {
   public:
    RoundCounter(Function& f, bool unrolled) : f_(f), unrolled_(unrolled) {}
    bool run() {
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        for (Block* b : f_.blocks)
            if (const Inst* last = b->terminator(); last->op == Op::CondBr) note_tests(last->ops[0], b, false, false);
        bool any = false;
        for (const Test& t : tests_) any |= count(t, 0) || count(t, 1);
        return any;
    }

   private:
    struct Test {
        Inst* compare;
        Block* at;
        bool both, either;
    };
    Function& f_;
    bool unrolled_;
    Vec<Test> tests_;

    void note_tests(Inst* c, Block* b, bool both, bool either) {
        if (is_int_compare(c->op)) tests_.push_back({c, b, both, either});
        else if (c->op == Op::And || c->op == Op::Or)
            for (Inst* o : c->ops) note_tests(o, b, both || c->op == Op::And, either || c->op == Op::Or);
    }
    bool count(const Test& test, usize side);
};

bool RoundCounter::count(const Test& test, usize side) {
    bool exact = true;
    auto without_constants = [&](Inst* v, i64& off) {
        for (; v->op == Op::Add && v->ops[1]->is_const(); v = v->ops[0]) off += v->ops[1]->imm, exact &= v->nsw;
        return v;
    };
    Inst* t = test.compare;
    i64 at = 0, end = 0, from = 0, step = 0;
    Inst *p = without_constants(t->ops[side], at), *r = without_constants(t->ops[1 - side], end);
    if (p->op != Op::Phi || p->block->preds.size() != 2 || r->is_const()) return false;
    Block* h = p->block;
    const usize back = is_back_edge(h, h->preds[1]);
    Block *latch = h->preds[back], *pre = h->preds[1 - back];
    if (!is_back_edge(h, latch) || !dominates(h, t->block) || !dominates(test.at, latch)) return false;
    if (without_constants(p->ops[1 - back], from) != r || without_constants(p->ops[back], step) != p || !step)
        return false;
    Inst* last = latch->terminator();
    if (last->imm == keep_loop) return false;
    Vec<Block*> body;
    Vec<u8> in(f_.blocks.size(), 0);
    loop_body(h, {latch}, body, in);
    if (any_of(body, [&](const Block* b) { return b != h && loop_header(b); })) return false;
    const bool stays = in[test.at->succs[0]->id];
    if ((stays && in[test.at->succs[1]->id]) || (stays ? test.either : test.both)) return false;

    const bool is_unsigned = t->op == Op::Ult || t->op == Op::Ule || t->op == Op::Ugt || t->op == Op::Uge;
    const bool less = t->op == Op::Ult || t->op == Op::Ule || t->op == Op::Slt || t->op == Op::Sle;
    const bool below = less == (side == 0), towards_end = (below == stays) == (step > 0);
    constexpr i64 small = 1 << 29;
    const auto offsets = std::array{at, end, from, step};
    const bool in_range = std::ranges::all_of(offsets, [](i64 c) { return -small < c && c < small; })
        && (is_unsigned ? known_umax(r) <= INT32_MAX && std::ranges::min(offsets) >= 0
                        : exact || known_umax(r) <= 2 * small);
    const bool meets = (t->op == Op::Ult || t->op == Op::Slt) && !side && !from && at == step && step > 0 && end > 0
        && end % step == 0 && end <= room_above(r, pre, t->op);
    const bool equal = t->op == Op::Eq || t->op == Op::Ne;
    if (!equal && !(towards_end && (in_range || meets))) {
        if (unrolled_) last->imm = keep_loop;
        return false;
    }

    const IRBuilder ib(f_);
    Inst* c = f_.new_inst(Op::Phi, p->ty);
    h->insert_at(0, c);
    Inst* begin = ib.before(pre->terminator()).constant(p->ty, from);
    auto plus = [&](i64 n, const Inst* where) {
        IRBuilder here = ib.before(where);
        return here.make(Op::Add, p->ty, {c, here.constant(p->ty, n)});
    };
    const bool in_latch = t->block == latch;
    Inst* next = plus(step, in_latch ? t : last);
    set_operands(c, {back ? begin : next, back ? next : begin});
    set_operand(t, side, !at ? c : at == step && in_latch ? next : plus(at, t));
    set_operand(t, 1 - side, ib.before(t).constant(p->ty, end));
    return true;
}

static void leave_wrapping_counters(Function& f) {
    compute_rpo(f);
    for (const Block* latch : f.blocks) {
        Inst* last = latch->terminator();
        const Inst* t = last && last->op == Op::CondBr ? last->ops[0] : nullptr;
        if (!t || (t->op != Op::Ne && t->op != Op::Eq) || t->ops[0]->ty != Ty::I32) continue;
        for (const Inst* p : t->ops) {
            while (p->op == Op::Add && p->ops[1]->is_const()) p = p->ops[0];
            if (p->op != Op::Phi || p->block->preds.size() != 2) continue;
            const Block* h = p->block;
            const usize back = is_back_edge(h, h->preds[1]);
            const Inst* next = p->ops[back];
            const bool may_wrap = next->op == Op::Add && next->ops[1]->is_const() && !next->nsw
                && known_umax(p->ops[1 - back]) > INT32_MAX / 2;
            if (may_wrap && h->preds[back] == latch && is_back_edge(h, latch)) last->imm = keep_loop;
        }
    }
}

static bool one_block_loop(const Block* b, usize most, usize& back) {
    if (b->preds.size() != 2 || b->succs.size() != 2 || b->insts.size() > most) return false;
    back = b->preds[0] == b ? 0 : 1;
    return b->preds[back] == b && b->terminator()->op == Op::CondBr;
}

static void leave_after_one_round(Function& f, Block* b) {
    Block* out = b->succs[b->succs[0] == b ? 1 : 0];
    remove_pred(b, b);
    set_form(b->insts.back(), Op::Br, {});
    b->succs = {out};
    f.cfg_changed();
}

static const Inst* before_cut(const Inst* v) {
    const bool cut = v->op == Op::SExt8 || v->op == Op::ZExt8 || v->op == Op::SExt16 || v->op == Op::ZExt16;
    return cut ? v->ops[0] : v;
}

static Inst* add_bit_count(IRBuilder& ib, Inst* start, Inst* bits, const Inst* counter) {
    Inst* all = ib.make(Op::Add, Ty::I32, {start, bits});
    return before_cut(counter) == counter ? all : ib.make(counter->op, counter->ty, {all});
}

static Inst* count_ones(IRBuilder& ib, Inst* x) {
    Inst* bits = ib.make(Op::Popcnt, x->ty, {x});
    return x->ty == Ty::I64 ? ib.make(Op::Trunc, Ty::I32, {bits}) : bits;
}

static i64 rounds_of_bits(const Inst* c, i64 v, const Inst* next, bool stay) {
    if (c->ops[0] != next && c->ops[0] != before_cut(next)) return 0;
    if (!is_int_compare(c->op) || c->op == Op::Ule || c->op == Op::Ugt || c->op == Op::Uge) return 0;
    for (i64 rounds = 1; rounds <= 64; ++rounds) {
        const i64 sum = i32(v + 1);
        v = fold_int_unary(next->op, sum);
        if (eval_compare(c->op, c->ops[0] == next ? v : sum, c->ops[1]->imm, false) != stay) return rounds;
    }
    return 0;
}

static bool sum_bits(Function& f, Block* b) {
    usize back = 0, phis = 0;
    if (!one_block_loop(b, 18, back)) return false;
    const Inst *x = nullptr, *n = nullptr, *i = nullptr, *t = b->terminator();
    for (const Inst* p : b->phis()) {
        ++phis;
        const Inst *v = p->ops[back], *sum = before_cut(v);
        if (v->op == Op::Shr && v->ops[0] == p && v->ops[1]->is_const(1)) x = p;
        else if (sum->op != Op::Add) continue;
        else if (sum->ops[0] == p && sum->ops[1]->is_const(1) && p->ops[1 - back]->is_const()) i = p;
        else n = p;
    }
    if (!x || !n || phis != (i ? 3u : 2u) || n->ty != Ty::I32) return false;
    const Inst *next = x->ops[back], *up = n->ops[back], *sum = before_cut(up);
    const Inst* one = sum->ops[0] == n ? sum->ops[1] : sum->ops[1] == n ? sum->ops[0] : nullptr;
    if (!one || sum->ty != Ty::I32) return false;
    const Inst* bit = one->op == Op::Trunc ? one->ops[0] : one;
    if (bit->op != Op::And || !bit->ops[1]->is_const(1)) return false;
    const Inst* low = bit->ops[0];
    if (low != x && (low->op != Op::Trunc || low->ops[0] != x)) return false;

    const Inst* c = t->ops[0];
    const bool stay = b->succs[0] == b;
    if (c->ops.size() != 2 || !c->ops[1]->is_const()) return false;
    i64 rounds = 0;
    if (i) {
        rounds = rounds_of_bits(c, i->ops[1 - back]->imm, i->ops[back], stay);
        if (rounds < 4) return false;
    } else if (c->ops[0] != next || c->ops[1]->imm != 0 || c->op != (stay ? Op::Ne : Op::Eq)) {
        return false;
    }
    const Inst* moved = i ? i->ops[back] : nullptr;
    const auto known = std::array{x, n, i, next, up, sum, one, bit, low, c, t, moved, i ? before_cut(moved) : nullptr};
    if (any_of(b->insts, [&](const Inst* q) { return q->op != Op::Const && !contains(known, q); })) return false;
    for (const Inst* q : insts_of(f))
        if (q->block != b && any_of(q->ops, [&](const Inst* o) { return o != up && o->block == b; })) return false;

    Inst* from = x->ops[1 - back];
    IRBuilder ib = IRBuilder(f).before_terminator(b);
    if (i && rounds < (x->ty == Ty::I64 ? 64 : 32))
        from = ib.make(Op::And, x->ty, {from, ib.constant(x->ty, i64((u64{1} << rounds) - 1))});
    Inst* all = add_bit_count(ib, n->ops[1 - back], count_ones(ib, from), up);
    for (Inst* q : insts_of(f))
        for (usize o = 0; o < q->ops.size(); ++o)
            if (q->ops[o] == up && q != n) set_operand(q, o, all);
    leave_after_one_round(f, b);
    return true;
}

static bool count_bits(Function& f, Block* b) {
    usize back = 0, phis = 0;
    if (!one_block_loop(b, 14, back)) return false;
    const Inst *x = nullptr, *n = nullptr, *t = b->terminator();
    for (const Inst* p : b->phis()) ++phis, (p->ops[back]->op == Op::And ? x : n) = p;
    if (phis != 2 || !x || !n) return false;
    const Inst *next = x->ops[back], *up = n->ops[back];
    if (next->block != b || up->block != b || (x->ty != Ty::I32 && x->ty != Ty::I64)) return false;
    const usize at = next->ops[0] == x ? 1 : 0;
    const Inst* less = next->ops[at];
    if (next->ops[1 - at] != x || less->op != Op::Add || less->ops[0] != x || !less->ops[1]->is_const()
        || wrap_to(x->ty, less->ops[1]->imm) != -1)
        return false;
    const Inst* c = t->ops[0];
    const bool stay = b->succs[0] == b;
    const bool tests_zero = c->op == (stay ? Op::Ne : Op::Eq) && c->ops[0] == next && c->ops[1]->is_const(0);
    if (!(c == next ? stay : tests_zero)) return false;
    const Inst* sum = before_cut(up);
    if (n->ty != Ty::I32 || sum->ty != Ty::I32 || sum->op != Op::Add || sum->ops[0] != n || !sum->ops[1]->is_const(1))
        return false;
    const auto known = std::array{x, n, next, up, less, c, sum, t};
    if (any_of(b->insts, [&](const Inst* i) { return i->op != Op::Const && !contains(known, i); })) return false;
    auto inner = [&](const Inst* o) { return o == x || o == n || o == less || o == c || (o == sum && sum != up); };
    for (const Inst* i : insts_of(f))
        if (i->block != b && any_of(i->ops, inner)) return false;

    Inst* from = x->ops[1 - back];
    IRBuilder ib = IRBuilder(f).before_terminator(b);
    Inst* bits = count_ones(ib, from);
    const bool never_zero = chain_decides(b->preds[1 - back], b, false, [&](const Inst* test, bool taken) {
        if (test->ops.size() != 2 || test->ops[0] != from || !test->ops[1]->is_const(0)) return -1;
        return test->op == (taken ? Op::Ne : Op::Eq) ? 1 : -1;
    });
    if (!never_zero) bits = ib.make(Op::Add, Ty::I32, {bits, ib.cmp(Op::Eq, from, ib.constant(x->ty, 0))});
    Inst *all = add_bit_count(ib, n->ops[1 - back], bits, up), *none = ib.constant(x->ty, 0);
    for (Inst* i : insts_of(f))
        for (usize o = 0; o < i->ops.size(); ++o) {
            if (i->ops[o] == up && i != x && i != n) set_operand(i, o, all);
            else if (i->ops[o] == next && i->block != b) set_operand(i, o, none);
        }
    leave_after_one_round(f, b);
    return true;
}

static bool count_bits_at_once(Function& f) {
    bool any = false;
    for (Block* b : f.blocks) any |= count_bits(f, b);
    for (Block* b : f.blocks) any |= sum_bits(f, b);
    return any;
}

}
