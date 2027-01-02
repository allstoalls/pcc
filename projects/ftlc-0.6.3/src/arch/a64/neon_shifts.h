// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Ftl::IR {

bool neon_shift_immediates(const Module& m, Function& f) {
    bool any = false;
    for (Inst* i : insts_of(f)) {
        NeonForm n = i->op == Op::VOp && i->ops.size() == 2 ? neon_form(i->imm) : NeonForm{};
        if (n.kind != NeonForm::ShiftVar && n.kind != NeonForm::ShiftNeg) continue;
        const Inst* c = i->ops[1];
        u8 at[16];
        if (c->op == Op::VConst) std::memcpy(at, vconst_bytes(m, f, c), 16);
        else if (c->op == Op::Splat && !c->imm && c->ops[0]->is_const() && (c->mem == Ty::I32 || c->mem == Ty::I64))
            for (u32 k = 0, w = ty_size(c->mem); k < 16; ++k) at[k] = u8(u64(c->ops[0]->imm) >> (8 * (k % w)));
        else continue;
        u32 w = 1u << n.lane, count = at[0];
        bool same = count > 0 && count < 8 * w;
        for (u32 k = 0; k < 16; ++k) same &= at[k] == (k % w ? 0 : count);
        if (!same) continue;
        set_opcode(i, n.kind == NeonForm::ShiftVar ? Op::Shl : n.uns ? Op::Shr : Op::Sar);
        i->mem = w == 1 ? Ty::I8 : w == 2 ? Ty::I16 : w == 4 ? Ty::I32 : Ty::I64;
        set_imm(i, 0);
        set_operand(i, 1, IRBuilder(f).entry_const(Ty::I32, count));
        any = true;
    }
    return any;
}

}
