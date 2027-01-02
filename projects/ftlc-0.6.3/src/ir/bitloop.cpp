// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

bool bit_test(Inst* c, Inst*& v, int& bit, bool& true_when_clear) {
    if (c->ops.size() != 2 || !c->ops[1]->is_const()) return false;
    Inst* a = c->ops[0];
    if (a->ty != Ty::I32 && a->ty != Ty::I64) return false;
    int w = a->ty == Ty::I64 ? 64 : 32;
    i64 k = c->ops[1]->imm;
    if ((c->op == Op::Eq || c->op == Op::Ne) && k == 0 && a->op == Op::And && a->ops[1]->is_const()) {
        u64 m = u64(a->ops[1]->imm);
        if (w == 32) m = u32(m);
        if (!m || (m & (m - 1))) return false;
        v = a->ops[0];
        bit = __builtin_ctzll(m);
        true_when_clear = c->op == Op::Eq;
        return true;
    }
    if ((c->op == Op::Sge && k == 0) || (c->op == Op::Sgt && k == -1)) {
        v = a, bit = w - 1, true_when_clear = true;
        return true;
    }
    if ((c->op == Op::Slt && k == 0) || (c->op == Op::Sle && k == -1)) {
        v = a, bit = w - 1, true_when_clear = false;
        return true;
    }
    return false;
}

bool try_loop(Function& f, Block* B) {
    if (B->preds.size() != 2 || B->succs.size() != 2) return false;
    int self = B->preds[0] == B ? 0 : B->preds[1] == B ? 1 : -1;
    if (self < 0) return false;
    Block* P = B->preds[1 - self];
    Inst* br = B->terminator();
    if (br->op != Op::CondBr || (B->succs[0] == B) == (B->succs[1] == B)) return false;
    Block* E = B->succs[0] == B ? B->succs[1] : B->succs[0];
    bool cont_on_true = B->succs[0] == B;
    Inst* v;
    int bit;
    bool clear;
    if (!bit_test(br->ops[0], v, bit, clear) || clear != cont_on_true) return false;
    if ((v->op != Op::Shl && v->op != Op::Shr && v->op != Op::Sar) || v->block != B || !v->ops[1]->is_const(1))
        return false;
    Inst* x = v->ops[0];
    if (x->op != Op::Phi || x->block != B || x->ops[self] != v) return false;
    int w = x->ty == Ty::I64 ? 64 : 32;
    bool left = v->op == Op::Shl;
    if (bit != (left ? w - 1 : 0)) return false;
    Inst* x0 = x->ops[1 - self];
    Inst* and_i = br->ops[0]->ops[0] != v ? br->ops[0]->ops[0] : nullptr;
    for (Inst* i : B->insts) {
        if (i == x || i == v || i == br || i == br->ops[0] || i == and_i || i->op == Op::Const) continue;
        if (i->op == Op::Phi) {
            Inst* u = i->ops[self];
            if (u->op != Op::Add || u->block != B || u->ops[0] != i || !u->ops[1]->is_const()) return false;
            continue;
        }
        if (i->op == Op::Add && i->ops[0]->op == Op::Phi && i->ops[0]->block == B && i->ops[0]->ops[self] == i
            && i->ops[1]->is_const())
            continue;
        return false;
    }
    Block* G = P;
    if (P->succs.size() == 1) {
        if (P->insts.size() != 1 || P->preds.size() != 1) return false;
        G = P->preds[0];
    }
    Inst* gbr = G->terminator();
    if (!gbr || gbr->op != Op::CondBr || G->succs.size() != 2) return false;
    Inst* gv;
    int gbit;
    bool gclear;
    if (!bit_test(gbr->ops[0], gv, gbit, gclear) || gv != x0 || gbit != bit) return false;
    Block* g_cont = gclear ? G->succs[0] : G->succs[1];
    Block* g_exit = gclear ? G->succs[1] : G->succs[0];
    if (g_cont != (G == P ? B : P) || g_exit != E || E == B || E == G) return false;
    usize eg = pred_index(E, G), eb = pred_index(E, B);
    if (eg == SIZE_MAX || eb == SIZE_MAX) return false;
    for (Inst* phi : E->phis()) {
        Inst* vb = phi->ops[eb];
        Inst* vg = phi->ops[eg];
        if (vb->block != B) {
            if (!same_value(vb, vg)) return false;
        } else if (vb == v) {
            if (!same_value(vg, x0)) return false;
        } else if (vb->op == Op::Add && vb->ops[0]->op == Op::Phi && vb->ops[0]->block == B) {
            if (!same_value(vg, vb->ops[0]->ops[1 - self])) return false;
        } else {
            return false;
        }
    }
    for (Block* b : f.blocks) {
        if (b == B) continue;
        for (Inst* i : b->insts) {
            if (b == E && i->op == Op::Phi) continue;
            for (Inst* o : i->ops)
                if (o->block == B) return false;
        }
    }

    Block* G2 = f.new_block();
    Block* Q = f.new_block();
    Q->count = G->count;
    G->take_last();
    G2->append(gbr);
    G2->succs = G->succs;
    G2->preds = {G};
    for (Block* s : G2->succs)
        s->preds.replace(G, G2);
    IRBuilder gb(f, G);
    Inst* zero = gb.constant(x->ty, 0);
    Inst* nz = gb.make(Op::Ne, Ty::I32, {x0, zero});
    gb.end(nz, Q, G2);
    Q->preds = {G};
    IRBuilder qb(f, Q);
    Inst* k = qb.make(left ? Op::Clz : Op::Ctz, x->ty, {x0});
    Inst* x_exit = qb.make(v->op, x->ty, {x0, k});
    Inst* k64 = nullptr;
    Inst* k32 = nullptr;
    for (Inst* phi : E->phis()) {
        Inst* vb = phi->ops[eb];
        Inst* q;
        if (vb->block != B) {
            q = vb;
        } else if (vb == v) {
            q = x_exit;
        } else {
            Ty t = vb->ty;
            Inst* kk;
            if (t == x->ty) kk = k;
            else if (t == Ty::I64) kk = k64 ? k64 : (k64 = qb.make(Op::ZExt, Ty::I64, {k}));
            else kk = k32 ? k32 : (k32 = qb.make(Op::Trunc, Ty::I32, {k}));
            i64 s = vb->ops[1]->imm;
            if (s != 1) kk = qb.make(Op::Mul, t, {kk, qb.constant(t, s)});
            q = qb.make(Op::Add, t, {vb->ops[0]->ops[1 - self], kk});
        }
        add_operand(phi, q);
    }
    qb.branch(nullptr, E);
    return true;
}

bool try_drain_loop(Function& f, Block* B, bool popcnt) {
    if (B->preds.size() != 2 || B->succs.size() != 2) return false;
    int self = B->preds[0] == B ? 0 : B->preds[1] == B ? 1 : -1;
    if (self < 0) return false;
    Block* P = B->preds[1 - self];
    Inst* br = B->terminator();
    if (br->op != Op::CondBr || (B->succs[0] == B) == (B->succs[1] == B)) return false;
    bool cont_on_true = B->succs[0] == B;
    Block* E = B->succs[cont_on_true];
    Inst* c = br->ops[0];
    if (c->block != B || !is_int_compare(c->op) || !c->ops[1]->is_const()) return false;
    Inst* v = c->ops[0];
    if (v->block != B || (v->ty != Ty::I32 && v->ty != Ty::I64)) return false;
    int w = v->ty == Ty::I64 ? 64 : 32;

    i64 k = c->ops[1]->imm;
    if (k < 0) return false;
    u64 bound;
    if (cont_on_true) {
        if (c->op == Op::Ne && k == 0) bound = 1;
        else if (c->op == Op::Ugt || c->op == Op::Sgt) bound = u64(k) + 1;
        else if (c->op == Op::Uge || c->op == Op::Sge) bound = u64(k);
        else return false;
    } else {
        if (c->op == Op::Eq && k == 0) bound = 1;
        else if (c->op == Op::Ule || c->op == Op::Sle) bound = u64(k) + 1;
        else if (c->op == Op::Ult || c->op == Op::Slt) bound = u64(k);
        else return false;
    }
    if (!bound || (bound & (bound - 1)) || bound >= u64{1} << (w - 2)) return false;
    int j = __builtin_ctzll(bound);

    Inst* x = v->ops[0];
    Inst* minus1 = nullptr;
    i64 s = 0;
    if (v->op == Op::Shr || v->op == Op::Sar) {
        if (!v->ops[1]->is_const()) return false;
        s = v->ops[1]->imm;
        if (s < 1 || s >= w) return false;
    } else if (v->op == Op::And && popcnt && j == 0) {
        auto lowered = [&](Inst* a, Inst* m) {
            return a->op == Op::Phi && m->block == B
                && ((m->op == Op::Add && m->ops[0] == a && m->ops[1]->is_const(-1))
                    || (m->op == Op::Sub && m->ops[0] == a && m->ops[1]->is_const(1)));
        };
        minus1 = v->ops[1];
        if (!lowered(x, minus1)) swap(x, minus1);
        if (!lowered(x, minus1)) return false;
    } else {
        return false;
    }
    if (x->op != Op::Phi || x->block != B || x->ops[self] != v) return false;
    Inst* x0 = x->ops[1 - self];

    auto low_bit = [&](const Inst* i) {
        return i->op == Op::And && i->block == B && i->ops[0] == x && i->ops[1]->is_const(1) && s == 1 && j == 0 && popcnt;
    };
    auto step = [&](Inst* phi) -> Inst* {
        if (phi->op != Op::Phi || phi->block != B || (phi->ty != Ty::I32 && phi->ty != Ty::I64)) return nullptr;
        Inst* u = phi->ops[self];
        if (u->op != Op::Add || u->block != B) return nullptr;
        Inst* by = u->ops[0] == phi ? u->ops[1] : u->ops[1] == phi ? u->ops[0] : nullptr;
        if (!by || by == phi) return nullptr;
        return by->is_const() || (by->ty == phi->ty && low_bit(by)) ? by : nullptr;
    };
    for (Inst* i : B->insts) {
        if (i == x || i == v || i == br || i == c || i == minus1 || i->op == Op::Const || low_bit(i)) continue;
        if (i->op == Op::Phi && step(i)) continue;
        if (i->op == Op::Add) {
            Inst* phi = i->ops[0]->op == Op::Phi ? i->ops[0] : i->ops[1];
            if (phi->op == Op::Phi && phi->block == B && phi->ops[self] == i && step(phi)) continue;
        }
        return false;
    }
    auto leaves = [&](Inst* o) {
        if (o == v) return s <= 1 || j == 0;
        return o->op == Op::Add && o != minus1;
    };
    SmallVec<Inst*, 4> direct;
    for (Block* b : f.blocks) {
        if (b == B) continue;
        for (Inst* i : b->insts)
            for (usize n = 0; n < i->ops.size(); ++n) {
                Inst* o = i->ops[n];
                if (o->block != B || o->is_const()) continue;
                if (!leaves(o)) return false;
                if (b == E && i->op == Op::Phi && E->preds[n] == B) continue;
                if (E->preds.size() != 1) return false;
                if (find(direct, o) == direct.end()) direct.push_back(o);
            }
    }
    usize eb = pred_index(E, B);
    if (eb == SIZE_MAX) return false;
    for (Block* b : f.blocks)
        if (b != B)
            for (const Inst* i : b->insts)
                for (const Inst* o : i->ops)
                    if (o->block == B && o->is_const() && !(b == E && i->op == Op::Phi)) return false;
    for (Inst* o : direct) {
        Inst* phi = f.new_inst(Op::Phi, o->ty);
        phi->ops = {o};
        for (Block* b : f.blocks) {
            if (b == B) continue;
            for (Inst* i : b->insts)
                if (!(b == E && i->op == Op::Phi)) replace_operand(i, o, phi);
        }
        E->insert_at(0, phi);
    }

    Block* D = f.new_block();
    Block* Q = f.new_block();
    P->succs.replace(B, D);
    D->preds = {P};
    B->preds.set(1 - self, D);
    IRBuilder db(f, D);
    Inst* zero = db.constant(x->ty, 0);
    bool sign_test = c->op == Op::Sgt || c->op == Op::Sge || c->op == Op::Sle || c->op == Op::Slt;
    Inst* fits = minus1 ? db.make(sign_test ? Op::Sgt : Op::Ne, Ty::I32, {x0, zero})
        : v->op == Op::Sar ? db.make(Op::Sge, Ty::I32, {x0, zero})
                           : db.constant(Ty::I32, 1);
    db.end(fits, Q, B);
    Q->preds = {D};
    IRBuilder qb(f, Q);
    Inst* trips;
    if (minus1) {
        trips = qb.make(Op::Popcnt, x->ty, {x0});
    } else {
        Inst* clz = qb.make(Op::Clz, x->ty, {qb.make(Op::Or, x->ty, {x0, qb.constant(x->ty, i64(bound))})});
        trips = qb.make(Op::Sub, x->ty, {qb.constant(x->ty, w - j + s - 1), clz});
        if (s != 1 && (s & (s - 1)) == 0)
            trips = qb.make(Op::Shr, x->ty, {trips, qb.constant(x->ty, __builtin_ctzll(u64(s)))});
        else if (s != 1) trips = qb.make(Op::UDiv, x->ty, {trips, qb.constant(x->ty, s)});
    }
    auto as = [&](Inst* n, Ty t) {
        return n->ty == t ? n : qb.make(t == Ty::I64 ? Op::ZExt : Op::Trunc, t, {n});
    };
    for (Inst* phi : E->phis()) {
        Inst* vb = phi->ops[eb];
        Inst* q = vb;
        if (vb == v) {
            q = j == 0 ? qb.constant(x->ty, 0) : qb.make(Op::Shr, x->ty, {x0, trips});
        } else if (vb->block == B && vb->is_const()) {
            q = qb.constant(vb->ty, vb->imm);
        } else if (vb->block == B) {
            Inst* rec = vb->ops[0]->op == Op::Phi && vb->ops[0]->block == B && vb->ops[0]->ops[self] == vb
                ? vb->ops[0] : vb->ops[1];
            Inst* by = step(rec);
            Inst* n = !by->is_const() ? as(qb.make(Op::Popcnt, x->ty, {x0}), vb->ty) : as(trips, vb->ty);
            if (by->is_const() && by->imm != 1) n = qb.make(Op::Mul, vb->ty, {n, qb.constant(vb->ty, by->imm)});
            q = qb.make(Op::Add, vb->ty, {rec->ops[1 - self], n});
        }
        add_operand(phi, q);
    }
    qb.branch(nullptr, E);
    return true;
}

}

bool recognize_bit_loops(Function& f, bool popcnt) {
    bool changed = false;
    usize n = f.blocks.size();
    for (usize bi = 0; bi < n; ++bi) {
        Block* B = f.blocks[bi];
        if (B->preds.size() != 2 || B->succs.size() != 2 || (B->succs[0] != B && B->succs[1] != B)) continue;
        changed |= try_loop(f, B) || try_drain_loop(f, B, popcnt);
    }
    return changed;
}

}
