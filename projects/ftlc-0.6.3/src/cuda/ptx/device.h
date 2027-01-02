// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "cuda/cuda.h"

namespace Ftl::Ptx {

using namespace IR;

inline bool is_float(Ty t) { return t == Ty::F32 || t == Ty::F64; }

inline bool has_slots(const Function& f) {
    return any_inst(f, [](const Inst* i) { return i->op == Op::Alloca; });
}

inline void clean(Function& f) {
    for (int k = 0; k < 6; ++k) {
        bool c = simplify(f, true);
        c |= simplify_cfg(f);
        c |= eliminate_dead_code(f);
        if (!c) break;
    }
}

inline bool writes(const Inst* i) {
    return has_side_effects(i->op)
        && !(i->op == Op::Call && i->callee && i->callee->ptx && (i->callee->attrs & (FnAttr::Const | FnAttr::Pure)));
}

inline bool has_text(const Inst* i, StringView text) {
    return i->op == Op::Call && i->callee && i->callee->ptx && text == i->callee->ptx;
}

inline void forget_access(Inst* i) {
    i->mem = Ty::None, i->mem_signed = false, i->align_log = 0, i->tbaa = 0;
}

inline bool drop_copies(Function& f) {
    Replacer rp(f);
    bool any = false;
    for (Inst* i : insts_of(f))
        if (i->op == Op::Copy && i->ty == i->ops[0]->ty) rp.set(i, i->ops[0]), kill(i), any = true;
    if (any) rp.apply(f, true);
    return any;
}

inline bool in_shared_memory(const Module& m, const Inst* a) {
    if (a->op != Op::GlobalAddr || a->imm < 0) return false;
    const Cuda::Space space = m.globals[usize(a->imm)].space;
    return space == Cuda::Space::Shared || space == Cuda::Space::SharedDynamic;
}

inline void number_loops(Function& f) {
    number_blocks(f);
    compute_rpo(f);
    compute_dominators(f);
    compute_loop_depth(f);
}

inline usize use_count(const UseLists& uses, const Inst* v) { return usize(uses.of(v).end() - uses.of(v).begin()); }

inline Block* nearest_common(Block* a, Block* b) {
    while (a && b && a != b) {
        Block*& later = a->rpo > b->rpo ? a : b;
        later = later->idom;
    }
    return a == b ? a : nullptr;
}

struct SimpleLoop {
    Block *h = nullptr, *latch = nullptr, *pre = nullptr;
    usize back = 0;
    Vec<Block*> body;
    Vec<u8> in;

    bool find(Block* head) {
        h = head;
        if (h->preds.size() != 2 || h->rpo < 0) return false;
        back = h->preds[0]->rpo >= h->rpo && dominates(h, h->preds[0]) ? 0 : 1;
        latch = h->preds[back], pre = h->preds[1 - back];
        return latch->rpo >= h->rpo && dominates(h, latch) && dominates(pre, h) && pre->succs.size() == 1;
    }
    void find_body(const Function& f) {
        in.assign(f.blocks.size(), 0);
        loop_body(h, {latch}, body, in);
    }
    [[nodiscard]] bool inside(const Inst* v) const { return !v->is_const() && v->block && in[v->block->id]; }
    [[nodiscard]] bool outside(const Inst* v) const { return !inside(v); }
    [[nodiscard]] bool is_phi(const Inst* v) const { return v->op == Op::Phi && v->block == h; }
    [[nodiscard]] Inst* start(const Inst* phi) const { return phi->ops[1 - back]; }
    [[nodiscard]] Inst* next(const Inst* phi) const { return phi->ops[back]; }
    Inst* add_phi(Function& f, Ty ty, Inst* first, Inst* later) const {
        Inst* p = f.new_inst(Op::Phi, ty);
        for (usize k = 0; k < 2; ++k) add_operand(p, k == back ? later : first);
        h->insert_at(0, p);
        return p;
    }
};

inline Block* split_block(Function& f, Block* b, usize at) {
    Block* rest = f.new_block();
    rest->set_insts(Vec<Inst*>(b->insts.begin() + at, b->insts.end()));
    for (Inst* i : rest->insts) i->block = rest;
    b->truncate(at);
    rest->succs = b->succs.list();
    for (Block* s : rest->succs) s->preds.replace(b, rest);
    b->succs = BlockList{};
    rest->count = b->count, rest->loop_depth = b->loop_depth;
    return rest;
}

inline Function* device_function(const char* name, const char* text, Ty result, std::initializer_list<Ty> params) {
    Function* g = arena().make<Function>();
    g->name = name, g->ptx = text, g->ret_ty = result, g->undefined = true;
    for (Ty t : params) g->params.push_back(t);
    return g;
}

inline Function* pure_device_function(const char* name, const char* text, Ty result,
    std::initializer_list<Ty> params) {
    Function* g = device_function(name, text, result, params);
    g->attrs = FnAttr::Const, g->writes_other = false, g->written_params = 0;
    return g;
}

}
