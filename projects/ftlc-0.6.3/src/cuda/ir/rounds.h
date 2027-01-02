// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

bool steps_by_launch(const Inst* v, int depth) {
    if (v->op == Op::Call) return v->callee && v->callee->ptx && v->callee->name.starts_with("%nct");
    return depth < 6 && (is_int_alu(v->op) || v->op == Op::Mul || v->op == Op::SExt || v->op == Op::ZExt)
        && std::any_of(v->ops.begin(), v->ops.end(), [&](const Inst* o) { return steps_by_launch(o, depth + 1); });
}
bool goes_round_once(const Block* h) {
    for (const Inst* p : h->insts) {
        if (p->op != Op::Phi) break;
        for (const Inst* n : p->ops) {
            if (n->op != Op::Add) continue;
            if (n->ops[0] == p && steps_by_launch(n->ops[1], 0)) return true;
            if (n->ops[1] == p && steps_by_launch(n->ops[0], 0)) return true;
        }
    }
    return false;
}
bool waits_before_loop(const Block* h) { return Cuda::arch.sm >= 100 && goes_round_once(h); }
