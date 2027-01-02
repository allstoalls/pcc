// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

bool carry_loop_values(Function& f) {
    constexpr usize max_carried = 4;
    auto costly = [](const Inst* i) {
        switch (i->op) {
            case Op::FAdd: case Op::FSub: case Op::FMul: case Op::FDiv: case Op::FSqrt: case Op::Mul: return i->ty != Ty::None && !is_vec_ty(i->ty);
            default: return false;
        }
    };
    if (rounding_math || none_of(f.blocks, [&](const Block* b) {
            return !b->insts.empty() && b->insts[0]->op == Op::Phi && any_of(b->insts, costly);
        }))
        return false;
    compute_rpo(f);
    compute_dominators(f);
    UseLists uses;
    uses.build(f);
    usize known = usize(f.next_id);
    struct Carried {
        Inst *old, *phi;
    };
    Vec<Carried> done;
    for (Block* h : f.blocks) {
        if (h->preds.size() != 2) continue;
        usize back = is_back_edge(h, h->preds[1]);
        Block *latch = h->preds[back], *entry = h->preds[1 - back];
        if (!is_back_edge(h, latch) || is_back_edge(h, entry) || entry->succs.size() != 1) continue;
        usize first = done.size();
        auto carried = [&](const Inst* v) -> Inst* {
            for (usize k = first; k < done.size(); ++k)
                if (done[k].old == v) return done[k].phi;
            return v->op == Op::Phi && v->block == h ? const_cast<Inst*>(v) : nullptr;
        };
        for (Inst* i : h->insts) {
            if (i->dead || !costly(i) || i->ops.empty() || i->ops.size() > 2 || done.size() - first >= max_carried) continue;
            bool any = false, ok = true;
            Inst* at_latch[2] = {};
            Inst* at_entry[2] = {};
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* o = i->ops[k];
                if (const Inst* p = carried(o)) at_latch[k] = p->ops[back], at_entry[k] = p->ops[1 - back], any = true;
                else if (o->is_const() || o->op == Op::FConst || (o->block != h && dominates(o->block, h))) at_latch[k] = at_entry[k] = o;
                else ok = false;
            }
            if (!any || !ok || usize(at_latch[0]->id) >= known) continue;
            Inst* found = nullptr;
            for (Inst* j : uses.of(at_latch[0])) {
                if (j->dead || j == i || j->op != i->op || j->ty != i->ty || j->imm != i->imm || j->ops.size() != i->ops.size()
                    || !j->block || !dominates(j->block, latch) || !dominates(h, j->block))
                    continue;
                bool same = i->ops.size() == 1
                    || (same_value(j->ops[0], at_latch[0]) && same_value(j->ops[1], at_latch[1]))
                    || (is_commutative(i->op) && same_value(j->ops[1], at_latch[0]) && same_value(j->ops[0], at_latch[1]));
                if (same) {
                    found = j;
                    break;
                }
            }
            if (!found) continue;
            Inst* start = clone_inst(f, i);
            for (usize k = 0; k < i->ops.size(); ++k) start->ops.push_back(at_entry[k]);
            start->nsw = false;
            entry->insert_before_terminator(start);
            Inst* phi = f.new_inst(Op::Phi, i->ty);
            phi->ops.push_back(back ? start : found);
            phi->ops.push_back(back ? found : start);
            done.push_back({i, phi});
        }
        for (usize k = first; k < done.size(); ++k) h->insert_at(0, done[k].phi), done[k].phi->block = h;
    }
    if (done.empty()) return false;
    ValueMap to(usize(f.next_id));
    for (const Carried& c : done) to.set(c.old, c.phi);
    for (Inst* i : insts_of(f))
        for (usize k = 0; k < i->ops.size(); ++k)
            if (Inst* n = to.find(i->ops[k]); n && n != i) set_operand(i, k, n);
    return true;
}

}
