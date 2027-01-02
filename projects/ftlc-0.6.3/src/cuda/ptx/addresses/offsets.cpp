// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

class UnsignedIndices {
   public:
    explicit UnsignedIndices(Function& f) : f_(f) {}
    bool run();

   private:
    static constexpr u64 all = UINT32_MAX;
    Function& f_;
    UseLists uses_;

    static bool worth(const Inst* x) {
        return (x->op == Op::Add || x->op == Op::Mul || x->op == Op::Shl) && x->ops[1]->is_const()
            && (x->op != Op::Add || x->ops[1]->imm > 0);
    }
    bool in_address(const Inst* v, int depth = 0) const;
    bool fits(const Inst* x) const;
    static bool free_bit(const Inst* y, u64 k);
    u64 top(const Inst* v, int depth = 0) const;
    u64 top_of_counter(const Inst* p, int depth) const;
    struct Counter {
        const Inst *phi, *next;
        u64 step;
    };
    u64 top_of_next(const Inst* c, bool want, const Counter& n, int depth) const;
};

bool UnsignedIndices::run() {
    Vec<Inst*> work;
    for (Inst* i : insts_of(f_))
        if (i->op == Op::ZExt && i->ty == Ty::I64 && i->ops[0]->ty == Ty::I32 && worth(i->ops[0])) work.push_back(i);
    if (work.empty()) return false;
    number_blocks(f_);
    compute_rpo(f_);
    compute_dominators(f_);
    uses_.build(f_);
    bool any = false;
    while (!work.empty()) {
        Inst* z = take_back(work);
        const Inst* x = z->ops[0];
        if (!worth(x) || !in_address(z) || !fits(x)) continue;
        const i64 k = u32(x->ops[1]->imm);
        Inst* wide = IRBuilder(f_).before(z).make(Op::ZExt, Ty::I64, {x->ops[0]});
        set_form(z, x->op, {wide, IRBuilder(f_).entry_const(Ty::I64, k)});
        z->mem = Ty::None;
        work.push_back(wide), any = true;
    }
    return any;
}

bool UnsignedIndices::in_address(const Inst* v, int depth) const {
    if (usize(v->id) + 1 >= uses_.start.size()) return true;
    for (const Inst* u : uses_.of(v)) {
        if ((u->op == Op::Load || u->op == Op::Store) && u->ops[0] == v) return true;
        if (u->op == Op::Call && u->callee && u->callee->ptx) return true;
        const bool scales = (u->op == Op::Mul || u->op == Op::Shl) && u->ops[1]->is_const();
        if (depth < 4 && u->ty == Ty::I64 && (u->op == Op::Add || scales) && in_address(u, depth + 1)) return true;
    }
    return false;
}

bool UnsignedIndices::fits(const Inst* x) const {
    const Inst* y = x->ops[0];
    const u64 k = u32(x->ops[1]->imm), t = top(y);
    if (x->op == Op::Add) return t + k <= all || free_bit(y, k);
    if (x->op == Op::Mul) return k && t <= all / k;
    return k < 32 && t <= all >> k;
}

bool UnsignedIndices::free_bit(const Inst* y, u64 k) {
    if (y->op != Op::Add || y->ops[1]->op != Op::And) return false;
    const Inst* masked = y->ops[1];
    return masked->ops[0] == y->ops[0] && masked->ops[1]->is_const() && std::has_single_bit(k)
        && u32(masked->ops[1]->imm) == u32(0 - k);
}

u64 UnsignedIndices::top(const Inst* v, int depth) const {
    if (v->ty != Ty::I32) return all;
    const u64 known = known_umax(v);
    if (depth > 6 || v->is_const()) return known;
    if (v->op == Op::Phi) return min(top_of_counter(v, depth), known);
    if (v->ops.size() != 2 || !v->ops[1]->is_const()) return known;
    const u64 k = u32(v->ops[1]->imm);
    if (v->op == Op::Add) {
        const u64 x = top(v->ops[0], depth + 1), less = u32(0 - k);
        if (v->inbounds && less <= INT32_MAX) return min(x > less ? x - less : 0, known);
        return x + k <= all ? min(x + k, known) : known;
    }
    if (v->op == Op::Mul) {
        const u64 x = top(v->ops[0], depth + 1);
        return k && x <= all / k ? min(x * k, known) : known;
    }
    if (v->op == Op::Shl && k < 32) {
        const u64 x = top(v->ops[0], depth + 1);
        return x <= all >> k ? min(x << k, known) : known;
    }
    return v->op == Op::Shr && k < 32 ? min(top(v->ops[0], depth + 1) >> k, known) : known;
}

u64 UnsignedIndices::top_of_counter(const Inst* p, int depth) const {
    const Block* h = p->block;
    if (p->ops.size() != 2) return all;
    for (usize b = 0; b < 2; ++b) {
        const Block* latch = h->preds[b];
        const Inst* n = p->ops[b];
        if (latch->rpo < h->rpo || !dominates(h, latch)) continue;
        if (n->op != Op::Add || n->ops[0] != p || !n->ops[1]->is_const() || n->ops[1]->imm <= 0) return all;
        const Counter counter{p, n, u64(n->ops[1]->imm)};
        const u64 start = top(p->ops[1 - b], depth + 1);
        for (const Block* at : {latch, h}) {
            const Inst* t = at->terminator();
            if (t->op != Op::CondBr || at->succs[0] == at->succs[1]) continue;
            auto goes_on = [&](const Block* s) { return at == latch ? s == h : dominates(s, latch); };
            const bool stay = goes_on(at->succs[0]);
            if (!stay && !goes_on(at->succs[1])) continue;
            const u64 most = top_of_next(t->ops[0], stay, counter, depth);
            if (most <= all) return max(start, most);
        }
        return all;
    }
    return max(top(p->ops[0], depth + 2), top(p->ops[1], depth + 2));
}

u64 UnsignedIndices::top_of_next(const Inst* c, bool want, const Counter& n, int depth) const {
    constexpr u64 none = ~u64{0};
    if (c->op == (want ? Op::And : Op::Or) && c->ty == Ty::I32 && is_compare(c->ops[0]->op)
        && is_compare(c->ops[1]->op))
        return min(top_of_next(c->ops[0], want, n, depth), top_of_next(c->ops[1], want, n, depth));
    if (c->ops.size() != 2 || !is_int_compare(c->op)) return none;
    const Inst *x = c->ops[0], *bound = c->ops[1];
    Op op = c->op;
    if (bound == n.next || bound == n.phi) swap(x, bound), op = mirrored_compare(op);
    if (x != n.next && x != n.phi) return none;
    if (!want) op = inverted_compare(op);
    if (op != Op::Ult && op != Op::Ule) return none;
    const u64 t = top(bound, depth + 1), last = op == Op::Ule || !t ? t : t - 1;
    return x == n.next ? last : last + n.step;
}

static void mark_exact(Function& f) {
    IntRanges ranges(f);
    for (Inst* i : insts_of(f)) {
        const bool may_wrap = i->op == Op::Add || i->op == Op::Sub || i->op == Op::Mul || i->op == Op::Shl;
        if (i->ty == Ty::I32 && !i->nsw && may_wrap) ranges.of(i);
    }
}

static bool join_products(Function& f) {
    constexpr i64 limit = i64{1} << 30;
    auto factor = [](const Inst* i) -> i64 {
        if (i->ops.size() != 2 || !i->ops[1]->is_const()) return 0;
        const i64 c = i->ops[1]->imm;
        if (i->op == Op::Mul) return c > 0 && c < limit ? c : 0;
        return i->op == Op::Shl && c >= 0 && c < 30 ? i64{1} << c : 0;
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            const i64 outer = i->ty == Ty::I64 ? factor(i) : 0;
            if (!outer) continue;
            const Inst* x = i->ops[0];
            if (const i64 inner = x->ty == Ty::I64 ? factor(x) : 0; inner && inner * outer < limit) {
                set_form(i, Op::Mul, {x->ops[0], IRBuilder(f).at(b, k).constant(Ty::I64, inner * outer)});
                any = true, --k;
                continue;
            }
            if (x->op != Op::SExt && x->op != Op::ZExt) continue;
            const Inst* p = x->ops[0];
            const i64 inner = p->ty == Ty::I32 && p->nsw ? factor(p) : 0;
            if (!inner || inner * outer >= limit || (x->op == Op::ZExt && known_umax(p) > INT32_MAX)) continue;
            Inst* wide = IRBuilder(f).at(b, k).make(x->op, Ty::I64, {p->ops[0]});
            set_form(i, Op::Mul, {wide, IRBuilder(f).at(b, k).constant(Ty::I64, inner * outer)});
            k = b->index_near(i, k) - 1, any = true;
        }
    return any;
}

static bool is_atomic_text(const Inst* i) { return calls_atomic(i) && !i->ops.empty(); }

class OffsetSplitter {
   public:
    explicit OffsetSplitter(Function& f) : f_(f), ranges_(f), memo_(usize(f.next_id)) {}
    bool run() {
        bool any = false;
        note_sums();
        for (Block* b : f_.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                const bool one = is_atomic_text(i) || i->op == Op::Load || i->op == Op::Store;
                const usize addresses = one ? 1 : i->op == Op::MemCopy ? 2 : 0;
                for (usize o = 0; o < addresses; ++o) {
                    Inst* a = i->ops[o];
                    if (a->op != Op::Add || a->ty != Ty::I64) continue;
                    const Split s = split(a);
                    if (s.v == a || !s.v) continue;
                    Inst* v = s.v;
                    if (s.c) v = IRBuilder(f_).at_index(b, b->index_near(i, k)).offset(v, s.c);
                    set_operand(i, o, v);
                    any = true;
                    k = b->index_near(i, k);
                }
            }
        return any;
    }

   private:
    struct Split {
        Inst* v = nullptr;
        i64 c = 0;
        bool known = false;
    };
    struct Sum {
        const Inst* y;
        i64 c;
    };
    Function& f_;
    IntRanges ranges_;
    Vec<Split> memo_;
    UnorderedMap<const Inst*, Vec<Sum>> sums_;

    static bool small(i64 c) { return c > -(i64{1} << 30) && c < (i64{1} << 30); }
    void note_sums();
    bool fits(Op op, Inst* a, Inst* b, i64 c);
    Split split(Inst* v, int depth = 0);
    Split compute(Inst* v, int depth);
    Split split_sum(Inst* v, int depth);
    Split split_product(Inst* v, int depth);
    Inst* make(Inst* v, InitList<Inst*> ops);
};

void OffsetSplitter::note_sums() {
    auto part = [](const Inst* v, i64& c) {
        for (; (v->op == Op::Add || v->op == Op::Sub) && v->nsw && v->ops[1]->is_const(); v = v->ops[0]) {
            if (!small(v->ops[1]->imm) || !small(c)) break;
            c += v->op == Op::Add ? v->ops[1]->imm : -v->ops[1]->imm;
        }
        return v;
    };
    for (const Inst* i : insts_of(f_)) {
        if ((i->op != Op::Add && i->op != Op::Sub) || i->ty != Ty::I32 || !i->nsw) continue;
        i64 c = 0;
        const Inst* sum = part(i, c);
        if (sum->op != Op::Add || !sum->nsw || sum->ops[1]->is_const()) continue;
        const Inst *x = part(sum->ops[0], c), *y = part(sum->ops[1], c);
        sums_[x].push_back({y, c}), sums_[y].push_back({x, c});
    }
}

bool OffsetSplitter::fits(Op op, Inst* a, Inst* b, i64 c) {
    if (c >= 0) return true;
    const IntRanges::Range x = ranges_.of(a), y = ranges_.of(b);
    if (IntRanges::exact(op, x, y).hi <= INT32_MAX) return true;
    const auto it = op == Op::Add ? sums_.find(a) : sums_.end();
    return it != sums_.end() && any_of(it->second, [&](const Sum& s) { return s.y == b && s.c != c; });
}

OffsetSplitter::Split OffsetSplitter::split(Inst* v, int depth) {
    if (v->is_const()) return small(v->imm) ? Split{nullptr, v->imm, true} : Split{v, 0, true};
    const usize id = usize(v->id);
    if (id < memo_.size() && memo_[id].known) return memo_[id];
    Split s = depth < 10 && v->block ? compute(v, depth) : Split{v, 0, true};
    if (!s.known || !small(s.c)) s = Split{v, 0, true};
    if (id < memo_.size()) memo_[id] = s;
    return s;
}

OffsetSplitter::Split OffsetSplitter::compute(Inst* v, int depth) {
    const Split same{v, 0, true};
    if (v->ty != Ty::I64 && (v->ty != Ty::I32 || !v->nsw)) return same;
    switch (v->op) {
        case Op::Add: case Op::Sub: return split_sum(v, depth);
        case Op::Mul: case Op::Shl: return split_product(v, depth);
        case Op::SExt: {
            if (v->ops[0]->ty != Ty::I32) return same;
            const Split a = split(v->ops[0], depth + 1);
            if (!a.v || (!a.c && a.v == v->ops[0])) return same;
            return {make(v, {a.v}), a.c, true};
        }
        default: return same;
    }
}

Inst* OffsetSplitter::make(Inst* v, InitList<Inst*> ops) {
    Inst* n = IRBuilder(f_).before(v).make(v->op, v->ty, ops);
    n->nsw = v->ty != Ty::I64;
    return n;
}

OffsetSplitter::Split OffsetSplitter::split_sum(Inst* v, int depth) {
    const Split same{v, 0, true};
    const Split a = split(v->ops[0], depth + 1), b = split(v->ops[1], depth + 1);
    if (!a.c && !b.c) {
        const bool changed = a.v && b.v && (a.v != v->ops[0] || b.v != v->ops[1]);
        return changed ? Split{make(v, {a.v, b.v}), 0, true} : same;
    }
    const i64 c = v->op == Op::Add ? a.c + b.c : a.c - b.c;
    if (!b.v) return {a.v, c, true};
    if (!a.v) return v->op == Op::Add ? Split{b.v, c, true} : same;
    if (v->ty != Ty::I64 && !fits(v->op, a.v, b.v, c)) return same;
    return {make(v, {a.v, b.v}), c, true};
}

OffsetSplitter::Split OffsetSplitter::split_product(Inst* v, int depth) {
    const Split same{v, 0, true};
    if (!v->ops[1]->is_const()) return same;
    i64 k = v->ops[1]->imm;
    if (v->op == Op::Shl) {
        if (k < 0 || k > 30) return same;
        k = i64{1} << k;
    }
    if (!small(k)) return same;
    const Split a = split(v->ops[0], depth + 1);
    if (!a.v || (!a.c && a.v == v->ops[0]) || !small(a.c * k)) return same;
    if (v->ty != Ty::I64 && !fits(v->op, a.v, v->ops[1], a.c * k)) return same;
    return {make(v, {a.v, v->ops[1]}), a.c * k, true};
}

}
