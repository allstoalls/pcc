// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static bool drop_decided_tests(Function& f) {
    f.cfg_changed(), compute_rpo(f), compute_dominators(f);
    bool any = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (b->loop_depth > 0 || b->rpo < 0 || !t || !two_way(b, t)) continue;
        const Block* in = b;
        for (int steps = 0; steps < 256 && in->idom && in->idom != in; ++steps, in = in->idom) {
            const Block* d = in->idom;
            const Inst* above = d->terminator();
            if (!two_way(d, above) || above->ops[0] != t->ops[0]) continue;
            if (in->preds.size() != 1 || in->preds[0] != d) continue;
            const usize way = d->succs[0] == in ? 0 : 1;
            remove_pred(b->succs[1 - way], b);
            set_form(t, Op::Br, {});
            b->succs = {b->succs[way]};
            any = true;
            break;
        }
    }
    if (any) f.cfg_changed(), remove_unreachable(f);
    return any;
}

static bool between_short_arms(const Block* b, usize k, const Inst* t) {
    if (!Cuda::device() || b->preds.size() != 2 || t->op != Op::CondBr || t->ops[0]->op == Op::Phi) return false;
    auto slow = [](const Inst* i) { return i->op == Op::Call || i->op == Op::FDiv || i->op == Op::MemCopy; };
    auto short_arm = [&](const Block* arm, const Block* from, const Block* to) {
        return arm->preds.size() == 1 && arm->preds[0] == from && arm->succs.size() == 1 && arm->succs[0] == to
            && std::ranges::count_if(arm->insts, [](const Inst* i) { return i->op != Op::Const; }) <= 10
            && std::ranges::none_of(arm->insts, slow);
    };
    const Block *q = b->preds[k], *arm = b->preds[1 - k];
    if (q->succs.size() != 2 || !short_arm(arm, q, b)) return false;
    const Block *yes = b->succs[0], *no = b->succs[1];
    if (!short_arm(yes, b, no) && !short_arm(no, b, yes)) return false;
    i64 other;
    return !value_on_edge(b, arm, t->ops[0], 0, other, true);
}
