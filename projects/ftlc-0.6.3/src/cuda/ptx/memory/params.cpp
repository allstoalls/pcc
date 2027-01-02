// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::IR {

static bool only_read_by(const Inst* call, const Inst* a) {
    for (usize k = 0; k < call->ops.size(); ++k) {
        if (call->ops[k] != a) continue;
        if (!call->callee || k >= call->callee->no_capture.size() || call->callee->no_capture[k] != 2) return false;
    }
    return true;
}

static Optional<Vec<Inst*>> only_loads(const Function& f, const UseLists& uses, const Inst* object,
    Vec<Inst*>* writes) {
    Vec<u8> seen(usize(f.next_id), 0);
    Vec<const Inst*> work{object};
    Vec<Inst*> loads, compares;
    while (!work.empty()) {
        const Inst* a = take_back(work);
        for (Inst* i : uses.of(a)) {
            const bool copied_from = i->op == Op::MemCopy && i->ops[0] != a;
            const bool address = i->ty == Ty::I64 && (i->op == Op::Add || i->op == Op::Sub || i->op == Op::Phi
                || i->op == Op::Select || i->op == Op::Copy);
            if (i->op == Op::Load) loads.push_back(i);
            else if (is_int_compare(i->op)) compares.push_back(i);
            else if (writes && (i->op == Op::Store || i->op == Op::MemCopy) && i->ops[1] != a) writes->push_back(i);
            else if (copied_from || (i->op == Op::Call && only_read_by(i, a))) continue;
            else if (!address) return {};
            else if (!exchange(seen[usize(i->id)], 1)) work.push_back(i);
        }
    }
    if (!compares.empty() && (writes || !f.kernel)) {
        auto inside = [&](const Inst* o) { return o == object || seen[usize(o->id)]; };
        for (const Inst* c : compares)
            if (!std::ranges::all_of(c->ops, inside)) return {};
        for (const Inst* i : insts_of(f)) {
            if (!seen[usize(i->id)]) continue;
            if (i->op == Op::Phi && !std::ranges::all_of(i->ops, inside)) return {};
            if (i->op == Op::Select && !(inside(i->ops[1]) && inside(i->ops[2]))) return {};
        }
    }
    return loads;
}

bool needs_address(const Function& f, const UseLists& uses, const Inst* object) {
    Vec<Inst*> writes;
    return !only_loads(f, uses, object, &writes);
}

void find_only_read_params(Module& m) {
    Vec<Function*> called;
    for (Function* f : m.funcs) {
        if (f->kernel || f->blocks.empty()) continue;
        called.push_back(f);
        for (u8& k : f->no_capture) k *= 2;
    }
    for (bool more = true; more;) {
        more = false;
        for (Function* f : called) {
            UseLists uses;
            uses.build(*f);
            for (const Inst* i : f->blocks[0]->insts) {
                if (i->op != Op::Arg || i->ty != Ty::I64) continue;
                u8& known = f->no_capture[usize(i->imm)];
                if (known == 2 && !only_loads(*f, uses, i, nullptr)) known = 1, more = true;
            }
        }
    }
}

Vec<u8> read_only_params(const Function& f) {
    const Vec<KernelParam>& params = f.kernel->params;
    Vec<u8> only_read(params.size(), 0);
    if (none_of(params, &KernelParam::by_ref)) return only_read;
    UseLists uses;
    uses.build(f);
    for (const Inst* i : insts_of(f)) {
        if (i->op != Op::Arg || !params[usize(i->imm)].by_ref) continue;
        only_read[usize(i->imm)] = params[usize(i->imm)].grid_constant || only_loads(f, uses, i, nullptr).has_value();
    }
    return only_read;
}

struct CopiedParam {
    Inst* param = nullptr;
    i64 at = 0;
};

static Optional<CopiedParam> copied_param(const Inst* local, const Vec<Inst*>& writes, const Vec<u8>& only_read) {
    CopiedParam from;
    for (const Inst* w : writes) {
        const Inst* v = w->ops[1];
        if (w->op == Op::Store && (v->op != Op::Load || v->mem != w->mem || w->lifetime)) return {};
        const auto [to, off] = base_offset(w->ops[0]);
        const auto [param, start] = base_offset(w->op == Op::Store ? v->ops[0] : w->ops[1]);
        if (to != local || param->op != Op::Arg || !only_read[usize(param->imm)]) return {};
        if (from.param && (param != from.param || start - off != from.at)) return {};
        from = {param, start - off};
    }
    return from;
}

static bool read_param_not_copy(Function& f, const Vec<u8>& only_read) {
    UseLists uses;
    uses.build(f);
    for (Inst* copy : insts_of(f)) {
        if (copy->op != Op::Alloca) continue;
        Vec<Inst*> writes;
        const Optional<Vec<Inst*>> loads = only_loads(f, uses, copy, &writes);
        if (!loads || writes.empty()) continue;
        const Optional<CopiedParam> from = copied_param(copy, writes, only_read);
        if (!from) continue;
        const i64 align = f.kernel->params[usize(from->param->imm)].align;
        if (any_of(*loads, [&](const Inst* l) { return ty_size(l->mem) > align || from->at % ty_size(l->mem); }))
            continue;
        Block* b = from->param->block;
        IRBuilder ib = IRBuilder(f).at_index(b, b->index_of(from->param) + 1);
        Inst* start = from->param;
        if (from->at) start = ib.make(Op::Add, Ty::I64, {start, ib.entry_const(Ty::I64, from->at)});
        for (Inst* w : writes) kill(w);
        Replacer rp(f);
        rp.set(copy, start), kill(copy), rp.apply(f, true);
        return true;
    }
    return false;
}

bool read_params_not_copies(Function& f) {
    if (!f.kernel) return false;
    const Vec<u8> only_read = read_only_params(f);
    if (!contains(only_read, 1)) return false;
    bool any = false;
    while (read_param_not_copy(f, only_read)) any = true;
    return any;
}

}

namespace Ftl::Ptx {

static bool only_known_places(const UseLists& uses, const Inst* a) {
    return std::ranges::all_of(uses.of(a), [&](const Inst* i) {
        if (i->op == Op::Add) return i->ops[0] == a && i->ops[1]->is_const() && only_known_places(uses, i);
        return i->op == Op::Load || i->op == Op::MemCopy || (i->op == Op::Store && i->ops[1] != a);
    });
}

static bool copy_changed_params(Function& f) {
    if (!f.kernel) return false;
    const Vec<KernelParam>& params = f.kernel->params;
    if (none_of(params, &KernelParam::by_ref)) return false;
    Vec<u8> stays = read_only_params(f);
    UseLists uses;
    uses.build(f);
    for (const Inst* i : insts_of(f))
        if (i->op == Op::Arg && params[usize(i->imm)].by_ref && !only_known_places(uses, i)) stays[usize(i->imm)] = 1;
    Vec<Inst*> slots(params.size(), nullptr);
    Replacer rp(f);
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Arg) continue;
        const usize k = usize(i->imm);
        if (!params[k].by_ref || stays[k] || params[k].size > device_split_max) continue;
        if (!slots[k]) {
            slots[k] = IRBuilder(f).at_index(f.blocks[0], 0).make(Op::Alloca, ptr_ty);
            slots[k]->imm = params[k].size;
            slots[k]->set_align(params[k].align);
        }
        rp.set(i, slots[k]);
    }
    if (none_of(slots, [](const Inst* s) { return s; })) return false;
    rp.apply(f, true);
    for (usize k = 0; k < slots.size(); ++k) {
        if (!slots[k]) continue;
        IRBuilder ib = IRBuilder(f).at_index(f.blocks[0], f.blocks[0]->index_of(slots[k]) + 1);
        Inst* param = ib.make(Op::Arg, ptr_ty);
        param->imm = i64(k);
        Inst* copy = ib.make(Op::MemCopy, Ty::None, {slots[k], param});
        copy->imm = params[k].size, copy->align_log = slots[k]->align_log;
    }
    return true;
}

}
