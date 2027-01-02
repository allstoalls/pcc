// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

using Computations = Vec<Inst*>;

static bool same_computation(const Inst* i, const Inst* a) {
    if (i->op != a->op || i->ty != a->ty || i->ops.size() != a->ops.size()) return false;
    if (i->op == Op::GlobalAddr && i->imm != a->imm) return false;
    for (usize o = 0; o < i->ops.size(); ++o) {
        const Inst *x = i->ops[o], *y = a->ops[o];
        if (x != y && !(x->is_const() && y->is_const() && x->imm == y->imm)) return false;
    }
    return true;
}

static bool folds_into_access(const Inst* i) {
    if (i->ops.size() != 2 || !i->ops[1]->is_const()) return false;
    const i64 c = i->ops[1]->imm;
    return i->op == Op::Add || i->op == Op::Sub || (i->op == Op::Shl && c <= 3)
        || (i->op == Op::Mul && c > 0 && c <= 8);
}

static bool same_way(const Block* a, const Block* b) {
    auto condition = [](const Block* x) -> Pair<const Inst*, bool> {
        const Block* p = x->preds.size() == 1 ? x->preds[0] : nullptr;
        const Inst* t = p ? p->terminator() : nullptr;
        const bool parts = t && t->op == Op::CondBr && p->succs.size() == 2 && p->succs[0] != p->succs[1];
        return {parts ? t->ops[0] : nullptr, p && p->succs[0] == x};
    };
    return condition(a).first && condition(a) == condition(b);
}

static bool comes_after(Block* first, const Block* second) {
    Vec<Block*> work{first};
    for (usize k = 0; k < work.size() && work.size() < 48; ++k)
        for (Block* s : work[k]->succs) {
            if (s == second) return true;
            if (s->rpo > work[k]->rpo && s->rpo < second->rpo && !contains(work, s)) work.push_back(s);
        }
    return false;
}

static bool hoist_group(Computations& g, Replacer& replacer) {
    if (g.size() < 2) return false;
    Inst* a = g[0];
    Block* to = a->block;
    bool nsw = true;
    usize blocks = 0;
    for (usize k = 0; k < g.size(); ++k) {
        const Inst* i = g[k];
        if (!same_computation(i, a)) return false;
        nsw &= i->nsw;
        blocks += k == 0 || i->block != g[k - 1]->block;
        while (to && !dominates(to, i->block)) to = to->idom == to ? nullptr : to->idom;
    }
    if (!to || !to->terminator()) return false;
    Block *first = g.front()->block, *last = g.back()->block;
    const bool enough = blocks >= 3
        || (blocks == 2 && !folds_into_access(a) && (same_way(first, last) || comes_after(first, last)));
    if (!enough || any_of(g, [&](const Inst* i) { return i->block == to; })) return false;
    if (any_of(a->ops, [&](const Inst* o) { return !o->is_const() && o->block && !dominates(o->block, to); }))
        return false;
    std::erase(a->block->insts, a);
    to->insert_before_terminator(a);
    a->block = to, a->nsw = nsw;
    for (usize k = 1; k < g.size(); ++k) replacer.set(g[k], a), kill(g[k]);
    return true;
}

static bool hoist_from_branches(Function& f) {
    compute_rpo(f);
    compute_dominators(f);
    Vec<Block*> order = f.blocks;
    std::ranges::stable_sort(order, {}, &Block::rpo);
    auto cheap = [](const Inst* i) {
        const bool simple = i->op == Op::Add || i->op == Op::Sub || i->op == Op::Mul || i->op == Op::Shl
            || i->op == Op::SExt || i->op == Op::ZExt || i->op == Op::GlobalAddr;
        return simple && (i->ty == Ty::I32 || i->ty == Ty::I64);
    };
    auto hash_of = [](const Inst* i) {
        u64 h = u64(i->op) * 131 + u64(i->ty) + (i->op == Op::GlobalAddr ? u64(i->imm) * 0x3000005 + 77 : 0);
        for (const Inst* o : i->ops)
            h = (h ^ (o->is_const() ? u64(o->imm) + 0x51ED27 : u64(o->id) << 20)) * 0x9E3779B97F4A7C15ull;
        return h;
    };
    bool any = false;
    for (int round = 0; round < 6; ++round) {
        UnorderedMap<u64, Computations> groups;
        Vec<u64> keys;
        for (const Block* b : order)
            for (Inst* i : b->insts) {
                if (!cheap(i)) continue;
                const u64 h = hash_of(i);
                Computations& g = groups[h];
                if (g.empty()) keys.push_back(h);
                g.push_back(i);
            }
        Replacer replacer(f);
        bool moved = false;
        for (const u64 h : keys) moved |= hoist_group(groups[h], replacer);
        if (!moved) break;
        replacer.apply(f, true);
        any = true;
    }
    return any;
}

class ArmJoiner {
   public:
    explicit ArmJoiner(Function& f) : f_(f) {}
    bool run() {
        compute_rpo(f_);
        count_operand_uses(f_, uses_);
        bool any = false;
        for (Block* j : f_.blocks)
            if (joins_arms(j))
                while (join_stores(j) || join_values(j)) any = true;
        return any;
    }

   private:
    Function& f_;
    Vec<u32> uses_;

    static bool joins_arms(const Block* j) {
        const usize n = j->preds.size();
        return n >= 2 && n <= 4 && j->rpo >= 0 && std::ranges::all_of(j->preds, [&](const Block* p) {
            return p->succs.size() == 1 && p->rpo < j->rpo && std::ranges::count(j->preds, p) == 1;
        });
    }
    static bool pure(const Inst* i);
    bool same_space(const Inst* a, const Inst* b) const;
    bool differ_in(const Vec<Inst*>& v, usize most, Vec<usize>& at) const;
    static bool copies_apart(const Vec<Inst*>& stores);
    static bool runs_last(const Inst* load);
    void take(Block* j, const Vec<Inst*>& v, const Vec<usize>& at);
    bool join_stores(Block* j);
    bool join_values(Block* j);
};

bool ArmJoiner::pure(const Inst* i) {
    switch (i->op) {
        case Op::Add: case Op::Sub: case Op::Mul: case Op::Shl: case Op::Shr: case Op::Sar: case Op::And: case Op::Or:
        case Op::Xor: case Op::SExt: case Op::ZExt: case Op::Trunc: case Op::FAdd: case Op::FSub: case Op::FMul:
        case Op::FFma: case Op::FNeg: case Op::SIToF: case Op::UIToF: return true;
        default: return false;
    }
}

bool ArmJoiner::same_space(const Inst* a, const Inst* b) const {
    auto root = [](const Inst* v) {
        while (v->op == Op::Add && v->ty == Ty::I64) v = v->ops[0];
        return v;
    };
    const Inst *x = root(a), *y = root(b);
    return x == y ? x->op != Op::Alloca : f_.kernel && x->op == Op::Arg && y->op == Op::Arg;
}

bool ArmJoiner::differ_in(const Vec<Inst*>& v, usize most, Vec<usize>& at) const {
    const Inst* a = v[0];
    for (const Inst* i : v) {
        if (i->op != a->op || i->ty != a->ty || i->mem != a->mem || i->mem_signed != a->mem_signed
            || i->boolean != a->boolean || i->align_log != a->align_log || i->streamed != a->streamed
            || i->ops.size() != a->ops.size() || i->lifetime || i->imm != a->imm)
            return false;
        for (usize k = 0; k < i->ops.size(); ++k) {
            if (i->ops[k]->ty != a->ops[k]->ty) return false;
            if (!same_value(i->ops[k], a->ops[k]) && !contains(at, k)) at.push_back(k);
        }
    }
    if (at.size() > most) return false;
    if (a->op != Op::Load && a->op != Op::Store) return true;
    return std::ranges::all_of(v, [&](const Inst* i) { return same_space(i->ops[0], a->ops[0]); });
}

void ArmJoiner::take(Block* j, const Vec<Inst*>& v, const Vec<usize>& at) {
    const usize to = j->count_leading(Op::Phi);
    Inst* a = v[0];
    for (const Inst* i : v) {
        a->nsw = a->nsw && i->nsw, a->inbounds = a->inbounds && i->inbounds;
        a->whole = a->whole && i->whole, a->extent = a->extent && i->extent, a->step = a->step || i->step;
        if (i->tbaa != a->tbaa) a->tbaa = 0;
    }
    Vec<Inst*> phis;
    for (const usize k : at) {
        Inst* p = f_.new_inst(Op::Phi, a->ops[k]->ty);
        for (const Inst* i : v) add_operand(p, i->ops[k]);
        phis.push_back(p);
    }
    for (Inst* i : v) i->block->erase_inst(i);
    for (usize k = 0; k < at.size(); ++k) set_operand(a, at[k], phis[k]);
    j->insert_at(to, a);
    for (Inst* p : phis) j->insert_at(0, p);
    if (uses_.size() < usize(f_.next_id)) uses_.resize(usize(f_.next_id), 1);
}

bool ArmJoiner::copies_apart(const Vec<Inst*>& stores) {
    auto copies = [](const Inst* i) { return i->ops[1]->op == Op::Load && i->ops[1]->block == i->block; };
    const Inst* from = stores[0]->ops[1];
    return std::ranges::all_of(stores, copies)
        && any_of(stores, [&](const Inst* i) { return !same_value(i->ops[1]->ops[0], from->ops[0]); });
}

bool ArmJoiner::join_stores(Block* j) {
    Vec<Inst*> last;
    auto number = [](const Inst* i) { return pure(i) || i->op == Op::Const || i->op == Op::FConst; };
    for (const Block* p : j->preds) {
        usize k = p->insts.size() - 1;
        while (k > 0 && number(p->insts[k - 1])) --k;
        if (k == 0) return false;
        last.push_back(p->insts[k - 1]);
    }
    Vec<usize> at;
    if (last[0]->op != Op::Store || !differ_in(last, 2, at)) return false;
    if (at.size() == 2 && copies_apart(last)) return false;
    take(j, last, at);
    return true;
}

bool ArmJoiner::runs_last(const Inst* load) {
    const auto& insts = load->block->insts;
    for (usize k = insts.size() - 1; insts[k] != load; --k) {
        const Op op = insts[k]->op;
        if (op == Op::Store || op == Op::Call || op == Op::MemCopy || op == Op::VMem || op == Op::Syscall) return false;
    }
    return true;
}

bool ArmJoiner::join_values(Block* j) {
    for (Inst* p : j->phis()) {
        bool own = true;
        for (usize k = 0; k < j->preds.size() && own; ++k) {
            const Inst* i = p->ops[k];
            own = i->block == j->preds[k] && !i->is_const() && uses_[i->id] == 1
                && (pure(i) || (i->op == Op::Load && runs_last(i)));
        }
        const Vec<Inst*> v(p->ops.begin(), p->ops.end());
        Vec<usize> at;
        if (!own || !differ_in(v, 1, at)) continue;
        take(j, v, at);
        for (Inst* i : insts_of(f_))
            for (usize o = 0; o < i->ops.size(); ++o)
                if (i->ops[o] == p) set_operand(i, o, v[0]);
        uses_[v[0]->id] = 2;
        j->erase_inst(p);
        return true;
    }
    return false;
}

}
