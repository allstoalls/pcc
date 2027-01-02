// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static void tabulate_string_lengths(Module& m) {
    usize n = m.globals.size();
    Vec<i32> lengths(n, -1);
    auto table = [&](usize g) {
        const Global& t = m.globals[g];
        if (m.written_globals[g] || t.tls || t.lazy_guard || t.align < 8 || t.size % 8 || t.relocs.size() < 2 || t.relocs.size() > 256
            || t.relocs.size() * 8 != t.size)
            return -1;
        Global l;
        l.name = ".strlen", l.size = t.size, l.zero = false, l.readonly = true;
        l.data.assign(t.size, 0);
        for (const Global::Reloc& r : t.relocs) {
            if (r.global_index >= 0 || r.string_index < 0 || usize(r.string_index) >= m.strings.size() || r.offset % 8) return -1;
            const String& text = m.strings[r.string_index];
            if (r.addend < 0 || u64(r.addend) > text.size()) return -1;
            u64 k = min(text.find('\0', usize(r.addend)), text.size()) - usize(r.addend);
            std::memcpy(&l.data[r.offset], &k, 8);
        }
        m.globals.push_back(std::move(l));
        m.written_globals.push_back(0), m.address_taken_globals.push_back(0);
        return i32(m.globals.size() - 1);
    };
    if (none_of(m.funcs, [](const Function* f) { return f->is_runtime && f->name == "strlen"; })
        || none_of(m.globals, [](const Global& g) { return g.relocs.size() >= 2 && g.relocs.size() * 8 == g.size && g.relocs[0].string_index >= 0; }))
        return;
    for (Function* f : m.funcs) {
        if (f->is_runtime) continue;
        bool changed = false;
        for (Block* b : f->blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* c = b->insts[k];
                if (c->op != Op::Call || c->ops.size() != 1 || !c->callee || !c->callee->is_runtime || c->callee->user_body
                    || c->callee->name != "strlen" || c->ops[0]->op != Op::Load || c->ops[0]->mem != Ty::I64)
                    continue;
                Inst* p = c->ops[0]->ops[0];
                Inst* off = nullptr;
                if (p->op == Op::Add) {
                    bool left = p->ops[0]->op == Op::GlobalAddr;
                    off = p->ops[left], p = p->ops[!left];
                }
                if (p->op != Op::GlobalAddr || p->imm < 0 || usize(p->imm) >= n) continue;
                i32& at = lengths[p->imm];
                if (at == -1) at = table(usize(p->imm));
                if (at < 0) {
                    at = -2;
                    continue;
                }
                auto ib = IRBuilder(*f).at(b, k);
                Inst* g = ib.make(Op::GlobalAddr, Ty::I64);
                set_imm(g, at);
                if (off) g = ib.make(Op::Add, Ty::I64, {g, off});
                c->set_op(Op::Load);
                c->callee = nullptr, c->mem = Ty::I64;
                set_operands(c, {g});
                touch(c);
                changed = true;
            }
        if (changed) list_calls(*f);
    }
}
