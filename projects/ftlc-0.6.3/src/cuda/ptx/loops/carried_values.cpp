// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static void replace_reads(const UseLists& uses, const Inst* from, Inst* with) {
    for (Inst* i : uses.of(from))
        for (usize k = 0; k < i->ops.size(); ++k)
            if (i->ops[k] == from) set_operand(i, k, with);
}

class LoadCarrier {
   public:
    LoadCarrier(const Module& m, Function& f) : m_(m), f_(f) {}
    bool run() {
        number_blocks(f_);
        compute_rpo(f_);
        compute_dominators(f_);
        bool any = false;
        for (Block* h : f_.blocks) {
            if (!l_.find(h)) continue;
            writes_.reset();
            while (carry_one()) any = true;
        }
        return any;
    }

   private:
    using Made = Vec<Pair<const Inst*, Inst*>>;
    const Module& m_;
    Function& f_;
    std::optional<AliasInfo> alias_;
    SimpleLoop l_;
    Optional<bool> writes_;

    static bool clobbers(const Inst* i) {
        if (i->op == Op::Call) return writes(i);
        return i->op == Op::Store || i->op == Op::MemCopy || i->op == Op::VMem || i->op == Op::Syscall;
    }
    bool only_reads();
    bool apart(const Inst* store, const Inst* address, i64 width);
    bool same_next(const Inst* a, const Inst* x, bool moved = true, int depth = 0) const;
    Inst* known_at_end(const Inst* load);
    Inst* value_before(Inst* v, Made& made, int depth = 0);
    bool carry_one();
};

bool LoadCarrier::only_reads() {
    if (!writes_) {
        l_.find_body(f_);
        writes_ = any_of(l_.body, [](const Block* b) { return any_of(b->insts, clobbers); });
    }
    return !*writes_;
}

static void address_terms(const Inst* v, Vec<const Inst*>& terms, i64& off, int depth = 0) {
    if (v->op == Op::Const) {
        off += v->imm;
    } else if (v->op == Op::Add && v->ty == Ty::I64 && depth < 8) {
        for (const Inst* o : v->ops) address_terms(o, terms, off, depth + 1);
    } else {
        terms.push_back(v);
    }
}

bool LoadCarrier::apart(const Inst* store, const Inst* address, i64 width) {
    Vec<const Inst*> a, b;
    i64 x = 0, y = 0;
    address_terms(store->ops[0], a, x), address_terms(address, b, y);
    std::ranges::sort(a), std::ranges::sort(b);
    if (equal(a, b)) return x + i64(ty_size(store->mem)) <= y || y + width <= x;
    if (!alias_) alias_.emplace(m_, f_);
    return alias_->disjoint(store->ops[0], address);
}

bool LoadCarrier::same_next(const Inst* a, const Inst* x, bool moved, int depth) const {
    auto plus_constant = [](const Inst* v) { return v->op == Op::Add && v->ops[1]->is_const(); };
    i64 off = 0;
    for (;;) {
        if (plus_constant(a)) off += a->ops[1]->imm, a = a->ops[0];
        else if (moved && l_.is_phi(a) && plus_constant(l_.next(a))) a = l_.next(a), moved = false;
        else break;
    }
    for (; plus_constant(x); x = x->ops[0]) off -= x->ops[1]->imm;
    if (a->ty != x->ty || wrap_to(a->ty, off) != 0) return false;
    if (a->is_const() || x->is_const()) return a->is_const() && x->is_const() && a->imm == x->imm;
    if (moved && l_.is_phi(a)) return same_next(l_.next(a), x, false, depth + 1);
    const bool outside = !a->block || a->block != l_.h;
    if (a == x) return !moved || (outside && (!a->block || dominates(a->block, l_.pre)));
    if (depth > 8 || (moved && outside) || a->op != x->op || a->imm != x->imm) return false;
    if (a->op == Op::Phi || a->op == Op::Load || a->op == Op::Call || a->op == Op::Alloca) return false;
    if (a->ops.empty() || a->ops.size() != x->ops.size()) return false;
    for (usize k = 0; k < a->ops.size(); ++k)
        if (!same_next(a->ops[k], x->ops[k], moved, depth + 1)) return false;
    return true;
}

Inst* LoadCarrier::known_at_end(const Inst* load) {
    const i64 width = ty_size(load->mem);
    auto same_kind = [&](const Inst* x) {
        if (x->mem != load->mem || x->lifetime) return false;
        if (x->op == Op::Load) return x != load && x->ty == load->ty && x->mem_signed == load->mem_signed;
        return x->op == Op::Store && x->ops[1]->ty == load->ty && width == i64(ty_size(load->ty));
    };
    Vec<const Inst*> below;
    for (const Block* b = l_.latch; b; b = b == l_.h || !only_reads() ? nullptr : b->idom)
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* x = b->insts[k];
            const bool stored = x->op == Op::Store && !x->lifetime;
            if (stored ? below.size() > 64 : clobbers(x)) return nullptr;
            if (same_kind(x) && same_next(load->ops[0], x->ops[0])) {
                if (any_of(below, [&](const Inst* s) { return !apart(s, x->ops[0], width); })) return nullptr;
                return stored ? x->ops[1] : x;
            }
            if (stored) below.push_back(x);
        }
    return nullptr;
}

Inst* LoadCarrier::value_before(Inst* v, Made& made, int depth) {
    if (v->is_const() || !v->block || v->block != l_.h) return v;
    if (v->op == Op::Phi) return l_.start(v);
    for (const auto& [old, now] : made)
        if (old == v) return now;
    if (depth > 8 || v->op == Op::Load || v->op == Op::Call || !is_pure(v->op)) return nullptr;
    Vec<Inst*> ops;
    for (Inst* o : v->ops) {
        ops.push_back(value_before(o, made, depth + 1));
        if (!ops.back()) return nullptr;
    }
    Inst* n = f_.new_inst(v->op, v->ty);
    n->imm = v->imm, n->mem = v->mem, n->nsw = v->nsw;
    for (Inst* o : ops) add_operand(n, o);
    l_.pre->insert_before_terminator(n);
    made.push_back({v, n});
    return n;
}

bool LoadCarrier::carry_one() {
    Block* h = l_.h;
    Vec<const Inst*> above;
    for (usize at = h->count_leading(Op::Phi); at < h->insts.size(); ++at) {
        Inst* load = h->insts[at];
        if (load->op == Op::Store && !load->lifetime) {
            above.push_back(load);
            continue;
        }
        if (clobbers(load)) return false;
        if (load->op != Op::Load || load->lifetime) continue;
        const i64 width = ty_size(load->mem);
        if (any_of(above, [&](const Inst* s) { return !apart(s, load->ops[0], width); })) continue;
        Inst* later = known_at_end(load);
        if (!later) continue;
        Made made;
        Inst* address = value_before(load->ops[0], made);
        if (!address) continue;
        IRBuilder ib = IRBuilder(f_).before_terminator(l_.pre);
        Inst* first = ib.load(load->ty, load->mem, address, load->mem_signed);
        first->set_align(load->align());
        Inst* p = l_.add_phi(f_, load->ty, first, later);
        for (Inst* i : insts_of(f_))
            for (usize o = 0; o < i->ops.size(); ++o)
                if (i->ops[o] == load) set_operand(i, o, p);
        h->erase_inst(load);
        return true;
    }
    return false;
}

static bool worth_carrying(const Inst* i) {
    switch (i->op) {
        case Op::Add: case Op::Sub: return !i->ops[0]->is_const() && !i->ops[1]->is_const();
        case Op::Mul: case Op::MulHU: case Op::MulHS: case Op::Shl: case Op::Shr: case Op::Sar: case Op::And:
        case Op::Or: case Op::Xor: case Op::SExt: case Op::ZExt: case Op::FAdd: case Op::FSub: case Op::FMul:
        case Op::FFma: case Op::FDiv: case Op::FSqrt: case Op::SIToF: case Op::UIToF: case Op::FToSI: return true;
        default: return false;
    }
}

struct Repeated {
    Inst *now = nullptr, *end = nullptr;
};

static Repeated find_repeated(const SimpleLoop& l) {
    constexpr usize most_ends = 400;
    Vec<Inst*> ends;
    for (const Block* b : l.body) {
        if (!dominates(b, l.latch)) continue;
        for (Inst* v : b->insts)
            if (worth_carrying(v) && any_of(v->ops, [&](const Inst* o) { return l.inside(o); })) ends.push_back(v);
    }
    if (ends.size() > most_ends) return {};
    auto comes_next = [&](const Inst* now, const Inst* end) {
        if (end == now || end->op != now->op || end->ty != now->ty || end->imm != now->imm) return false;
        if (end->ops.size() != now->ops.size()) return false;
        for (usize k = 0; k < now->ops.size(); ++k) {
            const Inst* o = now->ops[k];
            if (!same_value(l.is_phi(o) ? l.next(o) : o, end->ops[k])) return false;
        }
        return true;
    };
    for (const Block* b : l.body)
        for (Inst* now : b->insts) {
            if (!worth_carrying(now) || none_of(now->ops, [&](const Inst* o) { return l.is_phi(o); })) continue;
            if (any_of(now->ops, [&](const Inst* o) { return !l.is_phi(o) && l.inside(o); })) continue;
            const auto end = find_if(ends, [&](const Inst* v) { return comes_next(now, v); });
            if (end != ends.end()) return {now, *end};
        }
    return {};
}

static bool carry_values(Function& f) {
    constexpr int most_carried = 4;
    number_blocks(f);
    compute_rpo(f);
    compute_dominators(f);
    bool any = false;
    UseLists uses;
    Vec<Pair<Inst*, Inst*>> widened;
    SimpleLoop l;
    for (Block* h : f.blocks) {
        if (!l.find(h)) continue;
        l.find_body(f);
        for (int made = 0; made < most_carried; ++made) {
            const auto [now, end] = find_repeated(l);
            if (!now) break;
            Inst* first = IRBuilder(f).before_terminator(l.pre).make(now->op, now->ty);
            first->imm = now->imm;
            for (Inst* o : now->ops) add_operand(first, l.is_phi(o) ? l.start(o) : o);
            Inst* p = l.add_phi(f, now->ty, first, end);
            uses.build(f);
            replace_reads(uses, now, p);
            if (now->op == Op::SExt || now->op == Op::ZExt) widened.push_back({p, now});
            any = true;
        }
    }
    if (!widened.empty()) uses.build(f);
    for (const auto& [carried, own] : widened) replace_reads(uses, carried, own);
    return any;
}

static bool settle_exits(Function& f) {
    number_blocks(f);
    compute_rpo(f);
    compute_dominators(f);
    bool any = false, stale = true;
    UseLists uses;
    for (const Block* b : f.blocks) {
        const Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs[0] == b->succs[1]) continue;
        const Inst* c = t->ops[0];
        if (c->op != Op::Ne && c->op != Op::Eq) continue;
        for (usize side = 0; side < 2; ++side) {
            Inst *p = c->ops[side], *n = c->ops[1 - side];
            if (p->op != Op::Phi || p->ty != n->ty || p->block->preds.size() != 2 || n->is_const() || n == p) continue;
            const Block* h = p->block;
            const usize stay = c->op == Op::Ne ? 0 : 1;
            if (b->succs[stay] != h || !dominates(h, b) || p->ops[pred_index(h, b)] != n) continue;
            const Block* out = b->succs[1 - stay];
            if (dominates(out, b)) continue;
            if (std::exchange(stale, false)) uses.build(f);
            const bool one_way = out->preds.size() == 1;
            for (Inst* u : uses.of(p))
                for (usize k = 0; k < u->ops.size(); ++k) {
                    if (u->ops[k] != p) continue;
                    const Block* at = u->op == Op::Phi ? u->block->preds[k] : u->block;
                    const bool on_exit = u->op == Op::Phi && u->block == out && at == b;
                    if (on_exit || (one_way && dominates(out, at))) set_operand(u, k, n), any = stale = true;
                }
        }
    }
    return any;
}

}
