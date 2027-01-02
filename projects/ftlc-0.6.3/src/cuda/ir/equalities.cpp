// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Ftl::IR {

void propagate_on_device(Function& f, bool wide_constants) {
    compute_rpo(f);
    compute_dominators(f);
    i64 budget = i64(4 * function_size(f) + 1000);
    Vec<Block*> work;
    for (Block* p : f.blocks) {
        Inst* t = p->terminator();
        if (!t || t->op != Op::CondBr || p->succs.size() != 2 || p->succs[0] == p->succs[1]) continue;
        Inst* c = t->ops[0];
        if ((c->op != Op::Eq && c->op != Op::Ne) || c->ops.size() != 2) continue;
        Block* s = p->succs[c->op == Op::Eq ? 0 : 1];
        if (s->preds.size() != 1) continue;
        Inst* a = c->ops[0];
        Inst* b = c->ops[1];
        if (a->ty != b->ty || (a->ty != Ty::I32 && a->ty != Ty::I64) || a == b) continue;
        Inst *from, *to;
        if (a->is_const() || b->is_const() != wide_constants || (wide_constants && b->ty != Ty::I64)) continue;
        if (b->is_const()) from = a, to = b;
        else if (a->block != b->block && dominates(a->block, b->block)) from = b, to = a;
        else if (a->block != b->block && dominates(b->block, a->block)) from = a, to = b;
        else if (a->op == Op::Arg && b->op == Op::Arg && a->block == b->block) {
            auto& v = a->block->insts;
            auto ia = std::find(v.begin(), v.end(), a), ib = std::find(v.begin(), v.end(), b);
            if (ia == v.end() || ib == v.end()) continue;
            if (ia < ib) from = b, to = a;
            else from = a, to = b;
        } else continue;
        if (a->ty == Ty::I64 && !b->is_const() && !interchangeable(a, b)) continue;
        for (;;) {
            work.assign(1, s);
            while (!work.empty() && budget > 0) {
                Block* x = take_back(work);
                budget -= i64(x->insts.size()) + 1;
                for (Inst* i : x->insts) {
                    if (i->op == Op::Phi) {
                        if (to->is_const()) continue;
                        for (usize k = 0; k < i->ops.size(); ++k)
                            if (i->ops[k] == from && dominates(s, x->preds[k])) set_operand(i, k, to);
                        continue;
                    }
                    replace_operand(i, from, to);
                    if (!to->is_const()) continue;
                    for (usize k = 0; k < i->ops.size(); ++k) {
                        const Inst* o = i->ops[k];
                        i64 value;
                        const bool is_int = o->ty == Ty::I32 || o->ty == Ty::I64;
                        if (!o->is_const() && is_int && eval_at(o, from, to->imm, value, 5))
                            set_operand(i, k, IRBuilder(f).before(c).constant(o->ty, value));
                    }
                }
                for (Block* y : x->succs)
                    if (!to->is_const() && !dominates(s, y))
                        for (Inst* i : y->phis())
                            for (usize k = 0; k < i->ops.size(); ++k)
                                if (y->preds[k] == x && i->ops[k] == from) set_operand(i, k, to);
                for (Block* d : x->dom_children()) work.push_back(d);
            }
            if (!to->is_const() || (from->op != Op::Add && from->op != Op::Xor)) break;
            if (!from->ops[1]->is_const() || from->ops[0]->is_const()) break;
            const u64 k = u64(from->ops[1]->imm), v = u64(to->imm);
            to = IRBuilder(f).before(c).constant(from->ty, wrap_to(from->ty, i64(from->op == Op::Add ? v - k : v ^ k)));
            from = from->ops[0];
        }
    }
}

}
