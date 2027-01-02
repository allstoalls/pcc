// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"

namespace Ftl::IR {

[[nodiscard]] inline i64 const_imm(Ty ty, i64 v) { return ty == Ty::I32 ? i64(i32(v)) : v; }

struct IRBuilder {
    Function& f;

    explicit IRBuilder(Function& fn) : f(fn) {}
    IRBuilder(Function& fn, Block* end) : f(fn), b_(end) {}

    [[nodiscard]] IRBuilder at_end(Block* at) const { return moved(at, Where::End); }
    [[nodiscard]] IRBuilder before_terminator(Block* at) const { return moved(at, Where::BeforeTerm); }
    [[nodiscard]] IRBuilder at(Block* at, usize& pos) const {
        IRBuilder r = moved(at, Where::Cursor);
        r.cursor_ = &pos;
        return r;
    }
    [[nodiscard]] IRBuilder at_index(Block* at, usize pos) const {
        IRBuilder r = moved(at, Where::Cursor);
        r.own_pos_ = pos;
        return r;
    }
    [[nodiscard]] IRBuilder before(const Inst* i) const { return at_index(i->block, i->block->index_of(i)); }
    [[nodiscard]] IRBuilder after_phis(Block* at) const { return at_index(at, at->count_leading(Op::Phi)); }
    [[nodiscard]] IRBuilder collect(Block* at, Vec<Inst*>& seq) const {
        IRBuilder r = moved(at, Where::Sink);
        r.sink_ = &seq;
        return r;
    }

    Inst* make(Op op, Ty ty, InitList<Inst*> ops = {}) { return place(unplaced(op, ty, ops)); }
    Inst* put(Inst* n) { return place(n); }
    Inst* constant(Ty ty, i64 v) {
        Inst* c = f.new_inst(Op::Const, ty);
        c->imm = const_imm(ty, v);
        return place(c);
    }
#if FTLC_CUDA
#endif
    Inst* entry_const(Ty ty, i64 v) {
        Inst* c = f.new_inst(Op::Const, ty);
        c->imm = const_imm(ty, v);
        Block* e = f.blocks[0];
        e->insert_at(0, c);
        if (where_ == Where::Cursor && b_ == e) ++pos();
        return c;
    }
    Inst* offset(Inst* base, i64 off) { return off ? make(Op::Add, ptr_ty, {base, constant(ptr_ty, off)}) : base; }
    Inst* load(Ty ty, Ty mem, Inst* addr, bool sign = false) {
        Inst* l = unplaced(Op::Load, ty, {addr});
        l->mem = mem;
        l->mem_signed = sign;
        return place(l);
    }
    Inst* store(Ty mem, Inst* addr, Inst* v) {
        Inst* s = unplaced(Op::Store, Ty::None, {addr, v});
        s->mem = mem;
        return place(s);
    }
    Inst* cmp(Op op, Inst* a, Inst* c) { return make(op, Ty::I32, {a, c}); }
    Inst* select(Inst* c, Inst* t, Inst* e) { return make(Op::Select, t->ty, {c, t, e}); }
    void end(Inst* cond, Block* t, Block* e = nullptr) {
        Inst* br = f.new_inst(cond ? Op::CondBr : Op::Br, Ty::None);
        if (cond) br->ops = {cond};
        b_->append(br);
        b_->succs = cond ? BlockList{t, e} : BlockList{t};
    }
    void branch(Inst* cond, Block* t, Block* e = nullptr) {
        end(cond, t, e);
        t->preds.push_back(b_);
        if (cond) e->preds.push_back(b_);
    }

private:
    enum class Where : u8 { End, BeforeTerm, Cursor, Sink };
    Block* b_ = nullptr;
    Where where_ = Where::End;
    usize* cursor_ = nullptr;
    Vec<Inst*>* sink_ = nullptr;
    usize own_pos_ = 0;

    [[nodiscard]] IRBuilder moved(Block* at, Where w) const {
        IRBuilder r(f, at);
        r.where_ = w;
        return r;
    }
    usize& pos() { return cursor_ ? *cursor_ : own_pos_; }
    Inst* unplaced(Op op, Ty ty, InitList<Inst*> ops) {
        Inst* n = f.new_inst(op, ty);
        n->ops.assign(ops.begin(), ops.end());
        return n;
    }
    [[gnu::always_inline]] Inst* place(Inst* n) {
        const Vec<Inst*>& v = b_->insts;
        switch (where_) {
        case Where::End: b_->append(n); break;
        case Where::BeforeTerm:
            if (v.empty() || !is_terminator(v.back()->op)) b_->append(n);
            else b_->insert_at(v.size() - 1, n);
            break;
        case Where::Cursor: b_->insert_at(pos()++, n); break;
        case Where::Sink: n->block = b_, sink_->push_back(n); break;
        }
        return n;
    }
};

}
