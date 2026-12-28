// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

constexpr usize max_inner = 24;
constexpr usize max_header = 16;

struct Jam {
    Function& f;
    const Module& m;
    Optional<AliasInfo> ai{}, eager{};
    Vec<u8> in_l;
    Vec<Inst*> checked{};
    Vec<Inst*> accs{};
    Block* P = nullptr;

    bool variant(const Inst* v, const Inst* k, const Inst* j) const {
        if (v == k || v == j) return true;
        if (!defined_in(v)) return false;
        for (const Inst* o : v->ops)
            if (variant(o, k, j)) return true;
        return false;
    }
    bool affine(const Inst* v, const Inst* k, const Inst* j, int depth = 0) const {
        if (v == k || v == j || !defined_in(v)) return true;
        if (depth > 12 || v->op == Op::Phi) return false;
        switch (v->op) {
            case Op::Add:
            case Op::Sub: break;
            case Op::Mul:
                if (variant(v->ops[0], k, j) && variant(v->ops[1], k, j)) return false;
                break;
            case Op::Shl:
                if (!v->ops[1]->is_const()) return false;
                break;
            case Op::SExt: {
                const Inst* o = v->ops[0];
                if (o != k && o != j && !(o->nsw && (o->op == Op::Add || o->op == Op::Sub || o->op == Op::Mul)))
                    return false;
                break;
            }
            default: return false;
        }
        if ((v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul) && v->ty == Ty::I32 && !v->nsw) return false;
        for (const Inst* o : v->ops)
            if (!affine(o, k, j, depth + 1)) return false;
        return true;
    }
    Inst* eval_at(Inst* v, Inst* k, Inst* kv, Inst* j, Inst* jv, Block* b, Vec<Pair<Inst*, Inst*>>& memo) {
        if (v == k) return kv;
        if (v == j) return jv;
        if (!defined_in(v)) return v;
        if (v->op == Op::Const) return IRBuilder(f).entry_const(v->ty, v->imm);
        for (auto& m : memo)
            if (m.first == v) return m.second;
        Inst* n = f.new_inst(v->op, v->ty);
        n->nsw = v->nsw, n->int_addr = v->int_addr;
        n->imm = v->imm;
        for (Inst* o : v->ops) n->ops.push_back(eval_at(o, k, kv, j, jv, b, memo));
        b->append(n);
        memo.push_back({v, n});
        return n;
    }
    void covered_bytes(
        Inst* a, u32 width, Inst* k, Inst* k0, Inst* kl, Inst* j, Inst* j0, Inst* jl, Block* b, Inst** lo, Inst** hi
    ) {
        Inst* c[4];
        int nc = 0;
        for (Inst* kv : {k0, kl})
            for (Inst* jv : {j0, jl}) {
                Vec<Pair<Inst*, Inst*>> memo;
                Inst* v = eval_at(a, k, kv, j, jv, b, memo);
                if (std::find(c, c + nc, v) == c + nc) c[nc++] = v;
            }
        Inst* mn = c[0];
        Inst* mx = c[0];
        IRBuilder bb(f, b);
        for (int q = 1; q < nc; ++q) {
            mn = bb.make(Op::Select, Ty::I64, {bb.make(Op::Ult, Ty::I32, {c[q], mn}), c[q], mn});
            mx = bb.make(Op::Select, Ty::I64, {bb.make(Op::Ugt, Ty::I32, {c[q], mx}), c[q], mx});
        }
        *lo = mn;
        *hi = bb.make(Op::Add, Ty::I64, {mx, bb.constant(Ty::I64, width)});
    }

    bool defined_in(const Inst* v) const { return usize(v->id) < in_l.size() && in_l[v->id]; }

    bool injective_in(const Inst* a, const Inst* j, Block* I, u32 width) const {
        if (a->op != Op::Add || a->ty != Ty::I64) return false;
        for (int s = 0; s < 2; ++s) {
            const Inst* inv = a->ops[s];
            const Inst* x = a->ops[1 - s];
            if (defined_in(inv)) continue;
            i64 st = 0;
            if (x == j) st = 1;
            else if (x->block == I && x->op == Op::Shl && x->ops[0] == j && x->ops[1]->is_const()
                     && x->ops[1]->imm < 8)
                st = i64{1} << x->ops[1]->imm;
            else if (x->block == I && x->op == Op::Mul && x->ops[0] == j && x->ops[1]->is_const()) st = x->ops[1]->imm;
            if (st >= i64(width)) return true;
        }
        return false;
    }

    bool disjoint(const Inst* a, const Inst* b) {
        bool r = (ai ? *ai : ai.emplace(m, f, true)).disjoint(a, b);
        if (eager && eager->disjoint(a, b) != r) [[unlikely]]
            fatal("internal: {}: an AliasInfo built at the first query answers differently", f.name);
        return r;
    }

    bool try_loop(Block* I) {
        CountedLoop c;
        if (I->insts.size() > max_inner || !counted_loop(I, c) || c.cmp->op != Op::Slt) return false;
        int self = int(c.back_idx);
        Block *H = c.pre, *Lt = c.exit;
        P = nullptr;
        if (H->preds.size() == 1 && H->succs.size() == 1 && H->insts.size() <= max_header) {
            Block* g = H->preds[0];
            if (g->succs.size() == 2 && g->succs[0] == H && g->succs[1] == Lt && g->terminator()->op == Op::CondBr)
                P = H, H = g;
        }
        if (H->insts.size() > max_header || Lt->preds.size() != (P ? 2u : 1u) || Lt->succs.size() != 2
            || H->preds.size() != 2)
            return false;
        Inst* lbr = Lt->terminator();
        if (lbr->op != Op::CondBr || Lt->succs[0] != H) return false;
        Block* E = Lt->succs[1];
        int hl = H->preds[0] == Lt ? 0 : H->preds[1] == Lt ? 1 : -1;
        if (hl < 0) return false;
        Block* pre = H->preds[1 - hl];
        if (pre->succs.size() != 1 || pre == E || E == H || E == I) return false;
        Inst* k = nullptr;
        for (Inst* i : H->phis()) {
            if (k) return false;
            k = i;
        }
        if (!k || (k->ty != Ty::I32 && k->ty != Ty::I64)) return false;
        Inst* kn = k->ops[hl];
        Inst* kc = lbr->ops[0];
        if (kn->op != Op::Add || kn->ops[0] != k || !kn->ops[1]->is_const(1) || kn->block != Lt)
            return false;
        if (kc->op != Op::Slt || kc->ops[0] != kn || kc->block != Lt) return false;
        for (Inst* i : Lt->insts)
            if (i != kn && i != kc && i != lbr && i->op != Op::Const) return false;
        Inst* K = kc->ops[1];
        Inst *j = c.iv, *jn = c.next, *jc = c.cmp;
        accs.clear();
        for (Inst* i : I->phis())
            if (i != j) accs.push_back(i);
        bool reduce = !accs.empty();
        in_l.assign(usize(f.next_id), 0);
        for (Block* b : {H, I, Lt, P})
            if (b)
                for (Inst* i : b->insts) in_l[i->id] = 1;
        if (P) {
            if (defined_in(H->terminator()->ops[0])) return false;
            for (Inst* i : P->insts)
                if (i->op == Op::Phi) return false;
        }
        if (defined_in(jc->ops[1]) || defined_in(j->ops[1 - self]) || defined_in(K)) return false;
        for (Inst* a : accs)
            if (a->ops.size() != 2 || a->ops[self]->block != I) return false;
        Vec<Inst*> stores, loads;
        checked.clear();
        for (Block* b : {H, I, P})
            if (b)
                for (Inst* i : b->insts) {
                    if (i->op == Op::Phi || i->op == Op::Br || i->op == Op::CondBr || i->op == Op::Const) continue;
                    if (i->op == Op::Load) loads.push_back(i);
                    else if (i->op == Op::Store && (b == I || reduce)) stores.push_back(i);
                    else if (has_side_effects(i->op) || i->op == Op::Alloca || is_vec_ty(i->ty)) return false;
                }
        if (stores.empty()) return false;
        for (Inst* s1 : stores)
            for (Inst* s2 : stores)
                if (s1 != s2 && s1->ops[0] != s2->ops[0] && !disjoint(s1->ops[0], s2->ops[0])) return false;
        if (reduce) {
            for (Inst* s : stores)
                if (!injective_in(s->ops[0], k, H, ty_size(s->mem))) return false;
            for (Inst* l : loads)
                for (Inst* s : stores)
                    if (!(s->ops[0] == l->ops[0] && s->mem == l->mem) && !disjoint(s->ops[0], l->ops[0])) return false;
        }
        for (Inst* s : stores) {
            if (reduce) break;
            Inst* a = s->ops[0];
            if (depends_on_header(a, H, I) || !injective_in(a, j, I, ty_size(s->mem))) return false;
        }
        bool rmw = reduce;
        for (Inst* l : loads) {
            if (reduce) break;
            Inst* a = l->ops[0];
            bool same = any_of(stores, [&](const Inst* s) {
                return s->ops[0] == a && s->mem == l->mem;
            });
            if (same && l->block == I) {
                for (Inst* s : stores)
                    if (s->ops[0] != a && !disjoint(s->ops[0], a)) return false;
                rmw = true;
                continue;
            }
            if (std::all_of(stores.begin(), stores.end(), [&](Inst* s) { return disjoint(s->ops[0], a); })) continue;
            if (!affine(a, k, j)) return false;
            checked.push_back(l);
        }
        if (!rmw) return false;
        if (!checked.empty()) {
            if (jn->ops[1]->imm != 1) return false;
            for (Inst* s : stores)
                if (!affine(s->ops[0], k, j)) return false;
        }
        for (Block* b : f.blocks) {
            if (b == H || b == I || b == Lt || b == P) continue;
            for (Inst* i : b->insts)
                for (Inst* o : i->ops)
                    if (defined_in(o) && !(b == E && i->op == Op::Phi && o == kn)) return false;
        }
        transform({pre, H, I, Lt, E, k, kn, K, j, jn, jc, self, hl});
        return true;
    }

    bool depends_on_header(const Inst* a, Block* H, Block* I) const {
        if (a->block == H || (P && a->block == P)) return true;
        if (a->block != I || a->op == Op::Phi) return false;
        for (const Inst* o : a->ops)
            if (depends_on_header(o, H, I)) return true;
        return false;
    }

    struct Nest {
        Block *pre, *header, *inner, *latch, *exit;
        Inst *k, *kn, *k_bound, *j, *jn, *jc;
        int self, hl;
    };
    void transform(const Nest& nest) {
        auto [pre, H, I, Lt, E, k, kn, K, j, jn, jc, self, hl] = nest;
        Ty kt = k->ty;
        Inst* k0 = k->ops[1 - hl];
        Block* H2 = f.new_block();
        Block* I2 = f.new_block();
        Block* L2 = f.new_block();
        Block* R = f.new_block();
        Inst* pbr = pre->take_last();
        IRBuilder pb(f, pre);
        Inst* k01 = pb.make(Op::Add, kt, {k0, pb.constant(kt, 1)});
        k01->nsw = kn->nsw;
        touch(k01);
        Inst* c0 = pb.make(Op::Slt, Ty::I32, {k01, K});
        Inst* kl = pb.make(Op::Sub, kt, {K, pb.constant(kt, 1)});
        if (!checked.empty()) {
            Inst* j0 = j->ops[1 - self];
            Inst* N = jc->ops[1];
            Inst* nl = pb.make(Op::Sub, j->ty, {N, pb.constant(j->ty, 1)});
            Inst* jl = pb.make(Op::Select, j->ty, {pb.make(Op::Slt, Ty::I32, {nl, j0}), j0, nl});
            Vec<Inst*> stl, sth;
            for (Inst* i : I->insts)
                if (i->op == Op::Store) {
                    Inst *lo, *hi;
                    covered_bytes(i->ops[0], ty_size(i->mem), k, k0, kl, j, j0, jl, pre, &lo, &hi);
                    stl.push_back(lo);
                    sth.push_back(hi);
                }
            for (Inst* l : checked) {
                Inst *lo, *hi;
                covered_bytes(l->ops[0], ty_size(l->mem), k, k0, kl, j, j0, jl, pre, &lo, &hi);
                for (usize q = 0; q < stl.size(); ++q) {
                    Inst* sep = pb.make(
                        Op::Or, Ty::I32,
                        {pb.make(Op::Ule, Ty::I32, {hi, stl[q]}), pb.make(Op::Ule, Ty::I32, {sth[q], lo})}
                    );
                    c0 = pb.make(Op::And, Ty::I32, {c0, sep});
                }
            }
        }
        set_form(pbr, Op::CondBr, {c0});
        pre->append(pbr);
        pre->succs = {H2, H};
        H2->preds = {pre, L2};
        IRBuilder h2b(f, H2);
        Inst* k2 = h2b.make(Op::Phi, kt);
        ValueMap m1(usize(f.next_id)), m2(usize(f.next_id));
        m1.set(k, k2);
        Inst* kp1 = h2b.make(Op::Add, kt, {k2, h2b.constant(kt, 1)});
        kp1->nsw = kn->nsw;
        touch(kp1);
        m2.set(k, kp1);
        for (Inst* i : H->insts)
            if (i->op != Op::Phi && i != H->terminator()) clone_mapped(f, i, H2, m1);
        for (Inst* i : H->insts)
            if (i->op != Op::Phi && i != H->terminator()) clone_mapped(f, i, H2, m2);
        Block* P2 = P ? f.new_block() : nullptr;
        if (P2) {
            h2b.end(H->terminator()->ops[0], P2, L2);
            for (Inst* i : P->insts)
                if (i != P->terminator()) clone_mapped(f, i, P2, m1);
            for (Inst* i : P->insts)
                if (i != P->terminator()) clone_mapped(f, i, P2, m2);
            IRBuilder(f, P2).end(nullptr, I2);
            P2->preds = {H2};
        } else {
            h2b.end(nullptr, I2);
        }
        I2->preds = {P2 ? P2 : H2, I2};
        Inst* j2 = IRBuilder(f, I2).make(Op::Phi, j->ty);
        m1.set(j, j2);
        m2.set(j, j2);
        Vec<Inst*> acc1, acc2;
        for (Inst* a : accs) {
            acc1.push_back(IRBuilder(f, I2).make(Op::Phi, a->ty));
            acc2.push_back(IRBuilder(f, I2).make(Op::Phi, a->ty));
            m1.set(a, acc1.back());
            m2.set(a, acc2.back());
        }
        for (Inst* i : I->insts)
            if (i->op != Op::Phi && i->op != Op::CondBr) clone_mapped(f, i, I2, m1);
        m2.set(jn, m1.get(jn));
        m2.set(jc, m1.get(jc));
        for (Inst* i : I->insts)
            if (i->op != Op::Phi && i->op != Op::CondBr && i != jn && i != jc) clone_mapped(f, i, I2, m2);
        set_operands(j2, {j->ops[1 - self], m1.get(jn)});
        for (usize q = 0; q < accs.size(); ++q) {
            Inst* init = accs[q]->ops[1 - self];
            Inst* next = accs[q]->ops[self];
            set_operands(acc1[q], {m1.get(init), m1.get(next)});
            set_operands(acc2[q], {m2.get(init), m2.get(next)});
        }
        IRBuilder(f, I2).make(Op::CondBr, Ty::None, {m1.get(jc)});
        I2->succs = {I2, L2};
        L2->preds = P2 ? BlockList{I2, H2} : BlockList{I2};
        IRBuilder l2b(f, L2);
        Inst* k22 = l2b.make(Op::Add, kt, {k2, l2b.constant(kt, 2)});
        k22->nsw = kn->nsw;
        touch(k22);
        Inst* c2 = l2b.make(Op::Slt, Ty::I32, {k22, kl});
        l2b.make(Op::CondBr, Ty::None, {c2});
        L2->succs = {H2, R};
        set_operands(k2, {k0, k22});
        R->preds = {L2};
        IRBuilder rb(f, R);
        Inst* c3 = rb.make(Op::Slt, Ty::I32, {k22, K});
        rb.make(Op::CondBr, Ty::None, {c3});
        R->succs = {H, E};
        H->preds.push_back(R);
        add_operand(k, k22);
        E->preds.push_back(R);
        usize el = pred_index(E, Lt);
        for (Inst* phi : E->phis()) {
            Inst* v = phi->ops[el];
            add_operand(phi, v == kn ? k22 : v);
        }
    }
};

}

bool unroll_and_jam(const Module& m, Function& f) {
    if (none_of(f.blocks, [](const Block* b) {
            return contains(b->succs, b)
                && any_of(b->insts, [](const Inst* i) { return i->op == Op::Store; });
        }))
        return false;
    compute_rpo(f);
    Jam jam{f, m, {}};
    if (verify_memos()) [[unlikely]]
        jam.eager.emplace(m, f);
    usize n = f.blocks.size();
    for (usize bi = 0; bi < n; ++bi)
        if (jam.try_loop(f.blocks[bi])) return true;
    return false;
}

}
