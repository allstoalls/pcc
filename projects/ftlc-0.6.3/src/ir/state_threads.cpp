// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

struct StateThreads {
    Function& f;

    static constexpr usize max_body = 8, max_growth = 200;

    static bool copyable(const Block* b) {
        usize n = 0;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Phi || is_terminator(i->op) || i->is_const()) continue;
            if (has_side_effects(i->op) || i->op == Op::Alloca || (i->op != Op::Load && !is_pure(i->op)) || ++n > max_body)
                return false;
        }
        return true;
    }
    static bool slot_ty(Ty t) { return t == Ty::I32 || t == Ty::I64 || t == Ty::F32 || t == Ty::F64; }

    bool merges_only(const Block* p, const Block* b) const {
        if (p == f.blocks[0] || p->succs.size() != 1 || p->succs[0] != b || p->preds.size() < 2) return false;
        if (p->count_leading(Op::Phi) + 1 != p->insts.size() || p->insts.back()->op != Op::Br) return false;
        for (const Block* q : p->preds)
            if (contains(b->preds, q) || std::ranges::count(q->succs, p) != 1) return false;
        usize at = pred_index(b, p);
        return !any_inst(f, [&](const Inst* u) {
            for (usize k = 0; k < u->ops.size(); ++k)
                if (u->ops[k]->block == p && !(u->op == Op::Phi && u->block == b && k == at)) return true;
            return false;
        });
    }
    static void forward(Block* p, Block* b) {
        usize at = pred_index(b, p);
        for (usize k = 0; k < p->preds.size(); ++k) {
            Block* q = p->preds[k];
            for (Inst* i : b->phis()) {
                Inst* v = i->ops[at];
                add_operand(i, v->op == Op::Phi && v->block == p ? v->ops[k] : v);
            }
            b->preds.push_back(q);
            q->succs.replace(p, b);
        }
        remove_pred(b, p);
        p->preds.clear(), p->succs.clear();
    }

    struct Edge {
        Block* from;
        Block* arm;
    };

    bool run(Block* h) {
        const Inst* sw = h->terminator();
        if (!sw || sw->op != Op::Switch || h == f.blocks[0] || h->cold || !copyable(h)) return false;
        Inst* st = sw->ops[0];
        if (st->op != Op::Phi || st->block != h) return false;
        Block* latch = nullptr;
        usize back = 0;
        for (usize k = 0; k < h->preds.size(); ++k)
            if (Block* p = h->preds[k]; dominates(h, p)) {
                if (latch) return false;
                latch = p, back = k;
            }
        if (!latch || latch == h || latch->preds.size() < 2 || latch->preds.size() > 64 || !copyable(latch)) return false;
        Inst* lt = latch->terminator();
        if ((lt->op != Op::Br && lt->op != Op::CondBr) || std::ranges::count(latch->succs, h) != 1) return false;
        Inst* next = st->ops[back];
        if (next->op != Op::Phi || next->block != latch) return false;

        auto arm_of = [&](Block* p, const Inst* v) -> Block* {
            if (p == h || std::ranges::count(p->succs, latch) > 1) return nullptr;
            Block* arm = nullptr;
            if (v->is_const()) arm = h->succs[switch_succ(f, sw, v->imm)];
            else if (v == st)
                for (Block* s : h->succs)
                    if (s != latch && s->preds.size() == 1 && dominates(s, p)) arm = s;
            return arm && arm != latch && arm != h && std::ranges::count(h->succs, arm) == 1 ? arm : nullptr;
        };
        usize known = 0, all = 0;
        auto count = [&](auto&& self, Block* b, const Inst* n, int depth) -> void {
            for (usize k = 0; k < b->preds.size(); ++k) {
                Block* p = b->preds[k];
                const Inst* v = n->ops[k];
                if (depth < 8 && merges_only(p, b) && v->op == Op::Phi && v->block == p) self(self, p, v, depth + 1);
                else ++all, known += arm_of(p, v) != nullptr;
            }
        };
        count(count, latch, next, 0);
        usize body = h->insts.size() + latch->insts.size() - h->count_leading(Op::Phi) - latch->count_leading(Op::Phi);
        if (known < 2 || known * 2 < all || all > 64 || known * body > max_growth) return false;

        for (const Block* b : {h, latch})
            for (const Inst* i : b->insts)
                if (!is_terminator(i->op) && !i->is_const() && !slot_ty(i->ty)) return false;
        for (bool again = true; again;) {
            again = false;
            for (Block* p : latch->preds)
                if (next->ops[pred_index(latch, p)]->block == p && merges_only(p, latch)) {
                    forward(p, latch);
                    again = true;
                    break;
                }
        }
        Vec<Edge> edges;
        for (usize k = 0; k < latch->preds.size(); ++k)
            if (Block* arm = arm_of(latch->preds[k], next->ops[k])) edges.push_back({latch->preds[k], arm});

        Vec<Inst*> defs, slots;
        for (Block* b : {h, latch})
            for (Inst* i : b->insts) {
                if (is_terminator(i->op) || i->is_const()) continue;
                bool outside = any_inst(f, [&](const Inst* u) {
                    if (u->op != Op::Phi) return u->block != b && contains(u->ops, i);
                    for (usize k = 0; k < u->ops.size(); ++k)
                        if (u->ops[k] == i && u->block->preds[k] != b) return true;
                    return false;
                });
                if (!outside) continue;
                defs.push_back(i);
            }
        IRBuilder top = IRBuilder(f).at_index(f.blocks[0], f.blocks[0]->count_leading(Op::Alloca));
        for (Inst* d : defs) {
            Inst* a = top.make(Op::Alloca, ptr_ty);
            set_imm(a, 8), a->set_align(8);
            slots.push_back(a);
        }
        auto slot = [&](const Inst* v) -> Inst* {
            auto it = std::find(defs.begin(), defs.end(), v);
            return it == defs.end() ? nullptr : slots[usize(it - defs.begin())];
        };
        for (Block* b : Vec<Block*>(f.blocks.begin(), f.blocks.end()))
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* u = b->insts[k];
                for (usize o = 0; o < u->ops.size(); ++o) {
                    Inst* d = u->ops[o];
                    Inst* a = slot(d);
                    if (!a) continue;
                    Block* at = u->op == Op::Phi ? b->preds[o] : b;
                    if (at == d->block) continue;
                    IRBuilder ib = u->op == Op::Phi ? IRBuilder(f).before_terminator(at) : IRBuilder(f).at(b, k);
                    set_operand(u, o, ib.load(d->ty, d->ty, a));
                }
            }
        for (usize k = 0; k < defs.size(); ++k) {
            Block* b = defs[k]->block;
            usize at = max(b->index_of(defs[k]) + 1, b->count_leading(Op::Phi));
            IRBuilder(f).at_index(b, at).store(defs[k]->ty, slots[k], defs[k]);
        }

        Block* exit = lt->op == Op::CondBr ? latch->succs[latch->succs[0] == h ? 1 : 0] : nullptr;
        for (const Edge& e : edges) {
            Block* le = f.new_block();
            Block* he = exit ? f.new_block() : le;
            for (Block* n : {le, he})
                n->loop_depth = h->loop_depth, n->in_handler = h->in_handler, n->count = min(e.from->count, h->count);
            ValueMap vm;
            usize in = pred_index(latch, e.from);
            auto copy = [&](Block* from, Block* to, usize pred) {
                Vec<Inst*> vals;
                for (Inst* p : from->phis()) vals.push_back(vm.get(p->ops[pred]));
                usize n = 0;
                for (Inst* p : from->phis()) vm.set(p, vals[n++]);
                for (Inst* i : from->insts) {
                    if (i->op == Op::Phi || is_terminator(i->op)) continue;
                    if (i->is_const()) {
                        vm.set(i, IRBuilder(f, to).constant(i->ty, i->imm));
                        continue;
                    }
                    Inst* c = clone_inst(f, i);
                    for (Inst* o : i->ops) c->ops.push_back(vm.get(o));
                    IRBuilder(f, to).put(c);
                    vm.set(i, c);
                }
            };
            copy(latch, le, in);
            if (exit) {
                IRBuilder(f, le).make(Op::CondBr, Ty::None, {vm.get(lt->ops[0])});
                bool first = latch->succs[0] == h;
                le->succs = {first ? he : exit, first ? exit : he};
                he->preds.push_back(le);
                usize from = pred_index(exit, latch);
                exit->preds.push_back(le);
                for (Inst* p : exit->phis()) add_operand(p, vm.get(p->ops[from]));
            }
            copy(h, he, back);
            IRBuilder(f, he).make(Op::Br, Ty::None);
            he->succs = {e.arm};
            usize from = pred_index(e.arm, h);
            e.arm->preds.push_back(he);
            for (Inst* p : e.arm->phis()) add_operand(p, vm.get(p->ops[from]));
            remove_pred(latch, e.from);
            e.from->succs.replace(latch, le);
            le->preds.push_back(e.from);
        }
        f.cfg_changed();
        remove_unreachable(f);
        promote_allocas(f, &slots);
        return true;
    }
};
}

bool thread_state_machines(Function& f) {
    if (f.switches.empty() || std::ranges::none_of(f.blocks, [](const Block* b) {
            const Inst* t = b->terminator();
            return t && t->op == Op::Switch && t->ops[0]->op == Op::Phi && t->ops[0]->block == b;
        }))
        return false;
    bool changed = false;
    for (int round = 0; round < 8; ++round) {
        compute_rpo(f);
        compute_dominators(f);
        compute_loop_depth(f);
        bool any = false;
        for (usize k = 0; k < f.blocks.size() && !any; ++k) any = StateThreads{f}.run(f.blocks[k]);
        if (!any) break;
        changed = true;
    }
    return changed;
}

}
