// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

namespace {

enum Known : u8 { Top = 0, Clear = 1, Set = 2, Unknown = 3 };
Known meet(Known a, Known b) { return a == Top ? b : b == Top ? a : a == b ? a : Unknown; }

bool zero_test(const Inst* c, const Inst* v) {
    return (c->op == Op::Eq || c->op == Op::Ne) && c->ops.size() == 2
        && ((c->ops[0] == v && c->ops[1]->is_const(0))
            || (c->ops[1] == v && c->ops[0]->is_const(0)));
}

struct FlagFlow {
    const Function& f;
    i64 flag;
    bool lazy_guard;
    Vec<Known> in;
    Vec<Known> out0, out1;
    Vec<Inst*> out_val;

    bool is_addr(const Inst* a) const { return a->op == Op::GlobalAddr && a->imm == flag; }
    bool is_flag_load(const Inst* i) const {
        return i->op == Op::Load && is_addr(i->ops[0]) && i->mem == i->ty
            && (i->ty == Ty::I32 || (lazy_guard && i->ty == Ty::I64));
    }
    bool step(const Inst* i, Known& s, const Inst*& cur) const {
        if (i->op == Op::Store && is_addr(i->ops[0])) {
            const Inst* v = i->ops[1];
            s = lazy_guard ? Set : v->is_const() ? (v->imm ? Set : Clear) : Unknown;
            cur = v->ty == Ty::I32 || v->ty == Ty::I64 ? v : nullptr;
            return true;
        }
        if (i->op == Op::Call) {
            if (lazy_guard ? s == Set : i->callee && i->callee->keeps_exc_flag) return false;
            s = !lazy_guard && i->callee && i->callee->exc_always ? Set : Unknown;
            cur = nullptr;
            return true;
        }
        if (is_flag_load(i)) cur = i;
        return false;
    }
    void transfer(const Block* b, Known s) {
        const Inst* cur = nullptr;
        for (const Inst* i : b->insts) step(i, s, cur);
        auto id = usize(b->id);
        out0[id] = out1[id] = s;
        out_val[id] = const_cast<Inst*>(cur);
        const Inst* t = b->terminator();
#if FTLC_CUDA
        if (s == Top || !cur || !t || t->op != Op::CondBr || b->succs.size() != 2 || b->succs[0] == b->succs[1])
#else
        if (s != Unknown || !cur || !t || t->op != Op::CondBr || b->succs.size() != 2 || b->succs[0] == b->succs[1])
#endif
            return;
        if (!zero_test(t->ops[0], cur)) return;
        bool ne = t->ops[0]->op == Op::Ne;
#if FTLC_CUDA
        out0[id] = s == Unknown || s == (ne ? Set : Clear) ? (ne ? Set : Clear) : Top;
        out1[id] = s == Unknown || s == (ne ? Clear : Set) ? (ne ? Clear : Set) : Top;
#else
        out0[id] = ne ? Set : Clear;
        out1[id] = ne ? Clear : Set;
#endif
    }
    Known edge(const Block* p, const Block* b) const {
        auto id = usize(p->id);
        return p->succs.size() == 2 && p->succs[1] == b && p->succs[0] != b ? out1[id] : out0[id];
    }
    void solve() {
        usize n = 0;
        for (const Block* b : f.blocks) n = max(n, usize(b->id) + 1);
        in.assign(n, Top);
        out0.assign(n, Top);
        out1.assign(n, Top);
        out_val.assign(n, nullptr);
        Vec<u8> queued(n, 0);
        Vec<const Block*> work;
        const Block* entry = f.blocks[0];
        in[entry->id] = !lazy_guard && f.exc_entry_clear ? Clear : Unknown;
        work.push_back(entry);
        queued[entry->id] = 1;
        while (!work.empty()) {
            const Block* b = take_back(work);
            auto id = usize(b->id);
            queued[id] = 0;
            Known o0 = out0[id], o1 = out1[id];
            transfer(b, in[id]);
            if (o0 == out0[id] && o1 == out1[id]) continue;
            for (const Block* s : b->succs) {
                auto sid = usize(s->id);
                Known k = s == entry ? Unknown : Top;
                if (o0 == Top && k == Top)
                    k = meet(in[sid], edge(b, s));
                else
                    for (const Block* p : s->preds)
                        if (k == Unknown || (k = meet(k, edge(p, s))) == Unknown) break;
#if FTLC_CUDA
                if (k == Top || (k == in[sid] && (out0[sid] != Top || out1[sid] != Top))) continue;
#else
                if (k == in[sid] && out0[sid] != Top) continue;
#endif
                in[sid] = k;
                if (!queued[sid]) queued[sid] = 1, work.push_back(s);
            }
        }
    }
};
bool only_zero_tested(const Function& f, const Inst* v) {
    for (const Inst* i : insts_of(f))
        for (const Inst* o : i->ops)
            if (o == v && !zero_test(i, v)) return false;
    return true;
}

template <class Constant>
bool phi_join(FlagFlow& ff, Block* b, Inst* l, Constant&& constant) {
    auto id = usize(b->id);
    if (ff.out_val[id] != l || ff.out0[id] == ff.out1[id]) return false;
    usize known = 0;
    for (const Block* p : b->preds) {
        Known k = ff.edge(p, b);
        if (k == Top) return false;
        known += k != Unknown;
    }
    if (!known) return false;
    if (ff.lazy_guard && !only_zero_tested(ff.f, l)) return false;
    if (b->insts.size() > 12) return false;
    for (const Inst* i : b->insts)
        if (i != l && i != b->terminator() && i->op != Op::Phi && !decision_op(i->op)) return false;
    Function& f = const_cast<Function&>(ff.f);
    IRBuilder B(f);
    Inst* addr = l->ops[0];
    Vec<Inst*> vals;
    for (Block* p : b->preds) {
        Known k = ff.edge(p, b);
        if (k != Unknown) {
            vals.push_back(constant(l->ty, k == Set));
            continue;
        }
        Inst* v = ff.out_val[p->id];
        if (!v || v->ty != l->ty) {
            Inst* a = addr->block == f.blocks[0] ? addr : nullptr;
            if (!a) {
                a = f.new_inst(Op::GlobalAddr, ptr_ty);
                a->imm = ff.flag;
                Block* e = f.blocks[0];
                e->insert_at(0, a);
                addr = a;
            }
            v = B.before_terminator(p).load(l->ty, l->ty, a);
            v->tbaa = l->tbaa;
            touch(v);
            ff.out_val[p->id] = v;
        }
        vals.push_back(v);
    }
    b->erase_at(b->index_of(l));
    b->insert_at(b->count_leading(Op::Phi), l);
    l->set_op(Op::Phi);
    l->mem = Ty::None;
    l->tbaa = 0;
    set_operands(l, vals.begin(), vals.end());
    return true;
}

bool fold_flag(Function& f, i64 flag, bool lazy_guard) {
    FlagFlow ff{f, flag, lazy_guard, {}, {}, {}, {}};
    ff.solve();
    IRBuilder B(f);
    Inst* consts[2][2] = {{nullptr, nullptr}, {nullptr, nullptr}};
    auto constant = [&](Ty ty, bool one) {
        Inst*& c = consts[ty == Ty::I64][one];
        if (!c) c = B.entry_const(ty, one);
        return c;
    };
    bool any = false;
    Vec<Inst*> nonzero;
    for (Block* b : f.blocks) {
        auto id = usize(b->id);
        Known s = ff.in[id];
        if (s == Top) continue;
        const Inst* cur = nullptr;
        bool fresh = true;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            bool fl = ff.is_flag_load(i);
            if (fl && (s == Clear || (s == Set && !lazy_guard))) {
                become_const(i, s == Set);
                any = true;
                continue;
            }
            if (fl && s == Set) nonzero.push_back(i);
            if (fl && fresh && !cur && s == Unknown && b != f.blocks[0] && b->preds.size() >= 2
                && phi_join(ff, b, i, constant)) {
                any = true;
                cur = i;
                continue;
            }
            if (ff.step(i, s, cur)) fresh = false;
        }
    }
    if (!nonzero.empty()) {
        sort(nonzero);
        for (Inst* i : insts_of(f))
            if ((i->op == Op::Eq || i->op == Op::Ne) && i->ops.size() == 2) {
                const Inst* v = i->ops[0]->is_const() ? i->ops[1] : i->ops[0];
                if (zero_test(i, v) && std::binary_search(nonzero.begin(), nonzero.end(), v)) {
                    become_const(i, i->op == Op::Ne);
                    any = true;
                }
            }
    }
    return any;
}

#if FTLC_CUDA
bool only_accessed(const Function& f, i64 g, bool& loads) {
    loads = false;
#else
bool only_accessed(const Function& f, i64 g) {
    bool loads = false;
#endif
    for (const Inst* i : insts_of(f)) {
        for (usize k = 0; k < i->ops.size(); ++k) {
            const Inst* o = i->ops[k];
            if (o->op != Op::GlobalAddr || o->imm != g) continue;
            if (k != 0 || (i->op != Op::Load && i->op != Op::Store)) return false;
            loads |= i->op == Op::Load;
        }
    }
#if FTLC_CUDA
    return true;
#else
    return loads;
#endif
}

}

#if FTLC_CUDA
void infer_exc_always(Module& m) {
    if (m.exc_flag < 0) return;
    constexpr usize max_blocks = 40;
    Vec<Function*> open;
    bool loads = false;
    for (Function* f : m.funcs)
        if (!f->blocks.empty() && f->blocks.size() <= max_blocks && !f->keeps_exc_flag && !f->exc_always
            && only_accessed(*f, m.exc_flag, loads))
            open.push_back(f);
    for (bool again = true; again;) {
        again = false;
        erase_if(open, [&](Function* f) {
            FlagFlow ff{*f, m.exc_flag, false, {}, {}, {}, {}};
            ff.solve();
            bool returns = false;
            for (const Block* b : f->blocks)
                if (const Inst* t = b->terminator(); t && t->op == Op::Ret && ff.in[b->id] != Top) {
                    returns = true;
                    if (ff.out0[b->id] != Set) return false;
                }
            f->exc_always = returns;
            again |= returns;
            return true;
        });
    }
}

#endif
bool fold_exception_flag(const Module& m, Function& f) {
    if (f.blocks.empty() || (m.exc_flag < 0 && !m.lazy_guards)) return false;
#if FTLC_CUDA
    bool any = false, loads = false;
    if (m.exc_flag >= 0 && only_accessed(f, m.exc_flag, loads) && loads) {
        if (thread_decided_branches(f)) simplify_cfg(f), eliminate_dead_code(f);
        any |= fold_flag(f, m.exc_flag, false);
    }
#else
    bool any = false;
    if (m.exc_flag >= 0 && only_accessed(f, m.exc_flag)) any |= fold_flag(f, m.exc_flag, false);
#endif
    if (!m.lazy_guards) return any;
    Vec<i64> guards;
    for (const Inst* i : insts_of(f))
        if (i->op == Op::GlobalAddr && i->imm >= 0 && usize(i->imm) < m.globals.size()
            && m.globals[i->imm].lazy_guard)
            guards.push_back(i->imm);
    sort_unique(guards);
    for (i64 g : guards)
#if FTLC_CUDA
        if (only_accessed(f, g, loads) && loads) any |= fold_flag(f, g, true);
#else
        if (only_accessed(f, g)) any |= fold_flag(f, g, true);
#endif
    return any;
}

}
