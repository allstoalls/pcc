// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace {

bool lower_fp_to_int(Function& f, bool optimized, bool& changed) {
    auto fconst = [](IRBuilder& ib, Ty ty, f64 v) {
        Inst* c = ib.make(Op::FConst, ty);
        c->fimm = v;
        return c;
    };
    auto guarded = [&](IRBuilder& ib, Inst* i, Inst* x, i64 kind) {
        bool wide = i->ty == Ty::I64;
        Inst* n = ib.make(Op::FToSI, i->ty, {x});
        n->imm = kind;
        Inst* fits = ib.cmp(Op::FLt, x, fconst(ib, x->ty, kind == fp_to_u64_saturated ? 0x1p64 : wide ? 0x1p63 : 0x1p31));
        Inst* min = ib.constant(i->ty, wide ? INT64_MIN : INT32_MIN);
        set_form(i, Op::Select, {fits, n, min});
        set_imm(i, 0);
    };
    auto negative = [](const Inst* i) -> const Inst* {
        if (i->op != Op::Select || i->ty != Ty::I64 || !i->ops[1]->is_const(0) || i->ops[0]->op != Op::FLt) return nullptr;
        const Inst* z = i->ops[0]->ops[1];
        return z->op == Op::FConst && z->fimm == 0 ? i->ops[0]->ops[0] : nullptr;
    };
    bool narrow = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            if (i->op == Op::FToSI && i->imm == fp_to_u64) {
                guarded(ib, i, i->ops[0], fp_to_u64_saturated);
            } else if (const Inst* x = negative(i)) {
                Inst* v = i->ops[2];
                if (v->op == Op::Select && v->ops[1]->op == Op::FToSI && v->ops[1]->imm == fp_to_u64_saturated && v->ops[1]->ops[0] == x) {
                    set_operands(i, {v->ops[0], v->ops[1], v->ops[2]});
                } else {
                    narrow |= v->op == Op::FToSI && v->imm == 0 && v->ops[0] == x;
                    continue;
                }
            } else continue;
            k += b->insts.size() - before;
            changed = true;
        }
    if (narrow) {
        InstMap<u32> uses(f), truncs(f);
        for (Inst* i : insts_of(f))
            for (const Inst* o : i->ops) ++uses[o], truncs[o] += i->op == Op::Trunc && i->ty == Ty::I32;
        for (Block* b : f.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                const Inst* x = negative(i);
                if (!x || i->ops[2]->op != Op::FToSI || i->ops[2]->imm || i->ops[2]->ops[0] != x || uses[i] != truncs[i]) continue;
                usize before = b->insts.size();
                IRBuilder ib = IRBuilder(f).at_index(b, k);
                Inst* n = ib.make(Op::FToSI, Ty::I64, {i->ops[2]->ops[0]});
                n->imm = fp_to_u64_saturated;
                set_operands(i, {ib.cmp(Op::Slt, n, i->ops[1]), i->ops[1], n});
                k += b->insts.size() - before;
                changed = true;
            }
    }
    if (changed) eliminate_dead_code(f);
    if (!optimized) return changed;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::FToSI || i->imm || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            guarded(ib, i, i->ops[0], fp_to_i64_saturated);
            k += b->insts.size() - before;
            changed = true;
        }
    return changed;
}

}
