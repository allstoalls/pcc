// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

bool lower_target_ops(Function& f) {
    TargetOps ops = target_ops();
    if (ops.all()) return false;
    auto expand_mulh = [](IRBuilder& ib, Inst* i) {
        Inst* x = i->ops[0];
        Inst* y = i->ops[1];
        Inst* m32 = ib.constant(Ty::I64, 0xffffffffll);
        Inst* s32 = ib.constant(Ty::I64, 32);
        auto op = [&](Op o, Inst* a, Inst* b) { return ib.make(o, Ty::I64, {a, b}); };
        Inst* xl = op(Op::And, x, m32);
        Inst* xh = op(Op::Shr, x, s32);
        Inst* yl = op(Op::And, y, m32);
        Inst* yh = op(Op::Shr, y, s32);
        Inst* p1 = op(Op::Mul, xl, yh);
        Inst* p2 = op(Op::Mul, xh, yl);
        Inst* mid = op(Op::Add, op(Op::Shr, op(Op::Mul, xl, yl), s32), op(Op::And, p1, m32));
        mid = op(Op::Add, mid, op(Op::And, p2, m32));
        Inst* hi = op(Op::Add, op(Op::Add, op(Op::Mul, xh, yh), op(Op::Shr, p1, s32)), op(Op::Shr, p2, s32));
        if (i->op == Op::MulHU) {
            set_form(i, Op::Add, {hi, op(Op::Shr, mid, s32)});
            return;
        }
        Inst* s63 = ib.constant(Ty::I64, 63);
        hi = op(Op::Sub, op(Op::Add, hi, op(Op::Shr, mid, s32)), op(Op::And, op(Op::Sar, x, s63), y));
        set_form(i, Op::Sub, {hi, op(Op::And, op(Op::Sar, y, s63), x)});
    };
    auto to_u64 = [](const Inst* i) -> Inst* {
        auto converts = [](const Inst* c) { return c->op == Op::FToSI && c->ty == Ty::I64 && c->imm != fp_to_u64; };
        for (usize k : {0, 1}) {
            Inst* low = i->ops[k];
            const Inst* both = i->ops[1 - k];
            if (!converts(low) || both->op != Op::And) continue;
            for (usize j : {0, 1}) {
                const Inst *hi = both->ops[j], *sign = both->ops[1 - j];
                if (sign->op != Op::Sar || sign->ops[0] != low || !sign->ops[1]->is_const(63) || !converts(hi)) continue;
                const Inst *d = hi->ops[0], *x = low->ops[0];
                f64 bias = d->op == Op::FAdd ? -0x1p63 : 0x1p63;
                if ((d->op == Op::FSub || d->op == Op::FAdd)
                    && (d->ops[0] == x || (d->ops[0]->op == Op::FExt && d->ops[0]->ops[0] == x))
                    && d->ops[1]->op == Op::FConst && d->ops[1]->fimm == bias)
                    return low->ops[0];
            }
        }
        return nullptr;
    };
    auto has = [&](Op o) {
        return any_of(f.blocks, [&](const Block* b) {
            return any_of(b->insts, [&](const Inst* i) { return i->op == o; });
        });
    };
    bool changed = false;
    if (!ops.overflow_flags && has(Op::Ovf)) expand_ovf(f), changed = true;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            if ((i->op == Op::MulHU || i->op == Op::MulHS) && !ops.mulh && i->ty == Ty::I64) {
                expand_mulh(ib, i);
            } else if ((i->op == Op::FMin || i->op == Op::FMax) && !ops.min_x86) {
                Inst* c = ib.cmp(i->op == Op::FMin ? Op::FLt : Op::FGt, i->ops[0], i->ops[1]);
                set_form(i, Op::Select, {c, i->ops[0], i->ops[1]});
            } else if (Inst* x = target_has_fp_to_u64 && i->op == Op::Or && i->ty == Ty::I64 ? to_u64(i) : nullptr) {
                set_form(i, Op::FToSI, {x});
                set_imm(i, fp_to_u64);
            } else continue;
            k += b->insts.size() - before;
            changed = true;
        }
    if (changed) canonicalize_constants(f);
    return changed;
}

}
