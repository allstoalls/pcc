// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

constexpr usize min_chain = 3;

Inst* chain_compare(const Function& f, Block* b, Vec<u32>& uses) {
    Inst* t = b->terminator();
    if (!t || t->op != Op::CondBr || b->insts.size() < 2) return nullptr;
    Inst* c = t->ops[0];
    if (c != b->insts[b->insts.size() - 2] || c->op != Op::Eq || !c->ops[1]->is_const()) return nullptr;
    if (c->ops[0]->ty != Ty::I32 && c->ops[0]->ty != Ty::I64) return nullptr;
    if (uses.empty()) count_operand_uses(f, uses);
    if (usize(c->id) < uses.size() && uses[c->id] != 1) return nullptr;
    return c;
}

Inst* merged_bound(Function& f, Block* b1, Inst* c1, Inst* c2, bool is_and) {
    if (c1->op != c2->op || c1->ops[0] != c2->ops[0] || !is_int_compare(c1->op) || c1->op == Op::Eq
        || c1->op == Op::Ne)
        return nullptr;
    Inst* a = c1->ops[1];
    Inst* k = c2->ops[1];
    if (a->is_const()) swap(a, k);
    if (a->is_const() || !k->is_const() || (a->ty != Ty::I32 && a->ty != Ty::I64)) return nullptr;
    if (a->block->loop_depth >= b1->loop_depth) return nullptr;
    bool lt = c1->op == Op::Slt || c1->op == Op::Sle || c1->op == Op::Ult || c1->op == Op::Ule;
    bool sgn = c1->op == Op::Slt || c1->op == Op::Sle || c1->op == Op::Sgt || c1->op == Op::Sge;
    bool min = lt == is_and;
    Op pick = sgn ? (min ? Op::Slt : Op::Sgt) : (min ? Op::Ult : Op::Ugt);
    i32 depth = a->block->loop_depth;
    Block* p = b1->idom;
    while (p && p != p->idom && (p->loop_depth > depth || p->insts.empty())) p = p->idom;
    if (!p || p->loop_depth > depth || p->insts.empty()) return nullptr;
    usize at = p->insts.size() - 1;
    if (at > 0 && p->insts[at]->op == Op::CondBr && p->insts[at - 1] == p->insts[at]->ops[0] && p->insts[at - 1] != a) --at;
    IRBuilder ib = IRBuilder(f).at_index(p, at);
    Inst* kc = ib.constant(a->ty, k->imm);
    return ib.make(Op::Select, a->ty, {ib.make(pick, Ty::I32, {a, kc}), a, kc});
}

bool bound_pairs(Function& f) {
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || !is_int_compare(t->ops[0]->op)) continue;
        for (Block* s : b->succs) {
            Inst* t2 = s->terminator();
            if (s != b && s->insts.size() == 2 && s->preds.size() == 1 && t2->op == Op::CondBr
                && t2->ops[0]->op == t->ops[0]->op && t2->ops[0]->ops[0] == t->ops[0]->ops[0]
                && t2->ops[0]->ops[1]->is_const() != t->ops[0]->ops[1]->is_const()) {
                compute_rpo(f);
                compute_dominators(f);
                compute_loop_depth(f);
                return true;
            }
        }
    }
    return false;
}

}

bool merge_equality_chains(Function& f) {
    bool changed = false;
    Vec<u32> uses;
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b1 = f.blocks[bi];
        Inst* c1 = chain_compare(f, b1, uses);
        if (!c1) continue;
        Inst* x = c1->ops[0];
        Block* t = b1->succs[0];
        Vec<Block*> chain{b1};
        Vec<i64> keys{c1->ops[1]->imm};
        Block* cur = b1->succs[1];
        i64 lo = keys[0], hi = keys[0];
        bool wide = false;
        while (cur != t && cur->preds.size() == 1 && cur->preds[0] == chain.back() && cur->insts.size() == 2) {
            Inst* c = chain_compare(f, cur, uses);
            if (!c || c->ops[0] != x || cur->succs[0] != t) break;
            i64 k = c->ops[1]->imm;
            lo = min(lo, k), hi = max(hi, k);
            if ((wide = u64(hi) - u64(lo) >= 64)) break;
            chain.push_back(cur);
            keys.push_back(k);
            cur = cur->succs[1];
        }
        Block* fb = cur;
        if (wide || chain.size() < min_chain || fb == t || contains(chain, fb)) continue;
        bool ok = true;
        for (Inst* phi : t->phis()) {
            Inst* v = phi->ops[pred_index(t, b1)];
            for (Block* cb : chain)
                if (phi->ops[pred_index(t, cb)] != v) ok = false;
        }
        if (!ok) continue;
        u64 mask = 0;
        for (i64 k : keys) mask |= 1ull << (u64(k) - u64(lo));
        u64 span = u64(hi) - u64(lo) + 1;
        b1->take_last();
        IRBuilder bb(f, b1);
        Inst* d = bb.make(Op::Sub, x->ty, {x, bb.entry_const(x->ty, lo)});
        if (x->ty == Ty::I32) d = bb.make(Op::ZExt, Ty::I64, {d});
        Inst* hit;
        if (mask == (span == 64 ? ~0ull : (1ull << span) - 1)) {
            hit = bb.make(Op::Ult, Ty::I32, {d, bb.entry_const(Ty::I64, i64(span))});
        } else if (span < 64) {
            Inst* in_range = bb.make(Op::Ult, Ty::I32, {d, bb.entry_const(Ty::I64, 64)});
            Inst* dc = bb.make(Op::Select, Ty::I64, {in_range, d, bb.entry_const(Ty::I64, 63)});
            Inst* bits = bb.make(Op::Shr, Ty::I64, {bb.entry_const(Ty::I64, i64(mask)), dc});
            Inst* bit = bb.make(Op::And, Ty::I64, {bits, bb.entry_const(Ty::I64, 1)});
            hit = bb.make(Op::Ne, Ty::I32, {bit, bb.entry_const(Ty::I64, 0)});
        } else {
            Inst* in_range = bb.make(Op::Ult, Ty::I32, {d, bb.entry_const(Ty::I64, i64(span))});
            Inst* bits = bb.make(Op::Shr, Ty::I64, {bb.entry_const(Ty::I64, i64(mask)), d});
            Inst* bit = bb.make(Op::Trunc, Ty::I32, {bb.make(Op::And, Ty::I64, {bits, bb.entry_const(Ty::I64, 1)})});
            hit = bb.make(Op::And, Ty::I32, {in_range, bit});
        }
        bb.end(hit, t, fb);
        fb->preds.replace(chain.back(), b1);
        for (usize k = 1; k < chain.size(); ++k) {
            remove_pred(t, chain[k]);
            chain[k]->preds.clear();
            chain[k]->succs.clear();
        }
        changed = true;
    }
    if (changed) remove_unreachable(f);
    return changed;
}

bool drop_implied_tests(Function& f) {
    auto equality = [](const Block* b) -> const Inst* {
        const Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs[0] == b->succs[1]) return nullptr;
        const Inst* c = t->ops[0];
        return c->op == Op::Eq && c->ops[1]->is_const() && !c->ops[0]->is_const() ? c : nullptr;
    };
    bool changed = false;
    for (Block* b : f.blocks) {
        const Inst* c = equality(b);
        if (!c) continue;
        Block* j = b->succs[0];
        const Block* from = b;
        const Block* x = b->succs[1];
        for (int steps = 0; steps < 16 && x != j; ++steps) {
            const Inst* e = x->preds.size() == 1 && x->insts.size() == 2 ? equality(x) : nullptr;
            if (!e || e->block != x || e->ops[0] != c->ops[0] || e->ops[1]->imm == c->ops[1]->imm) break;
            from = x, x = x->succs[1];
        }
        if (x != j || from == b) continue;
        usize kb = pred_index(j, b), kx = pred_index(j, from);
        if (any_of(j->insts, [&](const Inst* p) { return p->op == Op::Phi && !same_value(p->ops[kb], p->ops[kx]); }))
            continue;
        remove_pred(j, b);
        set_form(b->terminator(), Op::Br, {});
        b->succs = {b->succs[1]};
        changed = true;
    }
    if (changed) f.cfg_changed();
    return changed;
}

bool fold_branch_conditions(Function& f, bool one_bit_ranges_only) {
    bool changed = false;
    bool depths = !one_bit_ranges_only && bound_pairs(f);
    auto bool_of = [](Inst* c) {
        return c->ty == Ty::I32 && (is_compare(c->op) || c->op == Op::And || c->op == Op::Or);
    };
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b1 = f.blocks[bi];
        Inst* t1 = b1->terminator();
        if (!t1 || t1->op != Op::CondBr || !bool_of(t1->ops[0])) continue;
        if (one_bit_ranges_only && t1->ops[0]->op != Op::Ule) continue;
        auto sign_test = [](const Inst* c) {
            i64 v = c->ops.size() == 2 && c->ops[1]->is_const() ? c->ops[1]->imm : 1;
            return (v == 0 && (c->op == Op::Eq || c->op == Op::Ne || c->op == Op::Slt || c->op == Op::Sge))
                || (v == -1 && (c->op == Op::Sle || c->op == Op::Sgt));
        };
        auto tests = [&](Block* b2, Block* other, int side, bool wide, usize& n) {
            if (b2 == b1 || b2->preds.size() != 1 || b2->succs.size() != 2) return false;
            Inst* t2 = b2->terminator();
            if (t2->op != Op::CondBr || !bool_of(t2->ops[0])) return false;
            int shared = side == 0 ? 1 : 0;
            if (b2->succs[shared] != other || b2->succs[1 - shared] == other) return false;
            n = 0;
            for (Inst* i : b2->insts) {
                if (i == t2) continue;
                bool w = (i->op == Op::Mul && sign_test(t1->ops[0]) && sign_test(t2->ops[0]))
                    || (wide && (i->op == Op::Mul || i->op == Op::Rotl
                        || ((i->op == Op::URem || i->op == Op::SRem) && i->ops[1]->is_const() && i->ops[1]->imm != 0
                            && i->ops[1]->imm != -1)));
                if (!is_compare(i->op) && i->op != Op::Const && i->op != Op::Add && i->op != Op::Sub
                    && i->op != Op::And && !w)
                    return false;
                n += !wide || i->op != Op::Const;
            }
            return true;
        };
        auto root = [&](const Inst* c) -> const Inst* {
            if (!is_compare(c->op) || !c->ops[1]->is_const()) return nullptr;
            const Inst* x = c->ops[0];
            for (int d = 0; d < 4 && x->ops.size() == 2 && x->ops[1]->is_const()
                 && (x->op == Op::Mul || x->op == Op::Rotl || x->op == Op::Add || x->op == Op::And
                     || x->op == Op::URem || x->op == Op::SRem);
                 ++d)
                x = x->ops[0];
            return x->op == Op::Phi && x->block == b1 ? x : nullptr;
        };
        auto value_chain = [&](Block* b2, Block* other, int side) {
            if (other->insts.size() != 1 || other->succs.size() != 1) return false;
            const Inst* r = root(t1->ops[0]);
            if (!r) return false;
            usize n, k = 0;
            for (; k < 6 && tests(b2, other, side, true, n) && n <= 3 && root(b2->terminator()->ops[0]) == r; ++k)
                b2 = b2->succs[side == 0 ? 0 : 1];
            return k >= 2 && b2->preds.size() == 1 && b2->succs.size() == 1 && b2->succs[0] == other->succs[0]
                && b2->insts.size() <= 4;
        };
        bool wide = false;
        for (int side = 0, merges = 0; side < 2; ++side) {
            Block* b2 = b1->succs[side];
            Block* other = b1->succs[1 - side];
            if (merges == 0) wide = value_chain(b2, other, side);
            usize n = 0;
            if (!tests(b2, other, side, wide, n)) continue;
            Inst* t2 = b2->terminator();
            if (side == 0 && !(is_boolean(t1->ops[0]) && is_boolean(t2->ops[0]))) continue;
            int shared = side == 0 ? 1 : 0;
            Inst *rx;
            i64 rlo, rbit, rc;
            bool ranges = side == 1 && n <= 4 && t1->ops[0]->op == Op::Ule && t2->ops[0]->op == Op::Ule
                       && range_pair_one_bit_apart(t1->ops[0], t2->ops[0], &rx, &rlo, &rbit, &rc);
            if ((n > 3 && !ranges) || (one_bit_ranges_only && !ranges)) continue;
            Block* tgt = b2->succs[1 - shared];
            if (ranges) {
                bool more = false;
                for (const Inst* i : tgt->insts)
                    for (const Inst* o : i->ops) more |= o == rx || (o->ops.size() == 2 && o->ops[0] == rx);
                if (more) continue;
            }
            bool ok = true;
            usize kb1 = pred_index(other, b1), kb2 = pred_index(other, b2);
            for (Inst* phi : other->phis())
                if (phi->ops[kb1] != phi->ops[kb2]) ok = false;
            if (!ok || pred_index(tgt, b1) != SIZE_MAX) continue;
            for (Inst* i : b2->insts) {
                if (i == t2) continue;
                i->drop_ub_flags();
                b1->insert_before_terminator(i);
            }
            Op comb = side == 0 ? Op::And : Op::Or;
            Inst* bound = depths ? merged_bound(f, b1, t1->ops[0], t2->ops[0], side == 0) : nullptr;
            IRBuilder ib = IRBuilder(f).before_terminator(b1);
#ifdef FTL_CHECKED
            if (comb == Op::And && !(is_boolean(t1->ops[0]) && is_boolean(t2->ops[0])))
                fatal("internal: condchain: %s ANDs a branch condition that is not 0/1 (b%d)", f.name.c_str(), b1->id);
#endif
            set_operand(t1, 0, bound ? ib.make(t1->ops[0]->op, Ty::I32, {t1->ops[0]->ops[0], bound})
                                     : ib.make(comb, Ty::I32, {t1->ops[0], t2->ops[0]}));
            if (f.profiled) {
                f32 x = taken_share(t1), y = taken_share(t2);
                set_taken_share(t1, x < 0 || y < 0 ? -1 : side == 0 ? x * y : 1 - (1 - x) * (1 - y));
            }
            b1->succs.set(side, tgt);
            tgt->preds.replace(b2, b1);
            remove_pred(other, b2);
            b2->truncate(0);
            b2->preds.clear();
            b2->succs.clear();
            changed = true;
            if (!wide || ++merges == 6) break;
            side = -1;
        }
    }
    if (changed) remove_unreachable(f);
    return changed;
}

}
