// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

class SumSharer {
   public:
    explicit SumSharer(Function& f) : f_(f), memo_(usize(f.next_id), nullptr) {}
    bool run();
    bool split_invariants();

   private:
    struct Sum {
        static constexpr u32 most = 6;
        Inst* v[most];
        i64 k[most], c = 0;
        u32 n = 0;

        [[nodiscard]] bool same(const Sum& o) const {
            if (n != o.n) return false;
            for (u32 t = 0; t < n; ++t)
                if (v[t] != o.v[t] || k[t] != o.k[t]) return false;
            return true;
        }
        [[nodiscard]] i64 factor(const Inst* x) const {
            for (u32 t = 0; t < n; ++t)
                if (v[t] == x) return k[t];
            return 0;
        }
        bool add(Inst* x, i64 by) {
            u32 at = 0;
            while (at < n && v[at]->id < x->id) ++at;
            if (at < n && v[at] == x) {
                if ((k[at] += by) == 0)
                    for (--n; at < n; ++at) v[at] = v[at + 1], k[at] = k[at + 1];
                return true;
            }
            if (n == most) return false;
            for (u32 t = n++; t > at; --t) v[t] = v[t - 1], k[t] = k[t - 1];
            v[at] = x, k[at] = by;
            return true;
        }
    };
    struct Known {
        Sum sum;
        Block* at;
    };
    Function& f_;
    Vec<Sum*> memo_, values_;
    UseLists uses_;

    static bool is_sum(const Inst* i) {
        return (i->op == Op::Add || i->op == Op::Sub) && (i->ty == Ty::I32 || i->ty == Ty::I64);
    }
    Inst* earlier(Inst* i, const Vec<Inst*>& same) const;
    const Sum& sum(Inst* i, int depth = 0);
    bool parts(Inst* i, Sum& s, int depth);
    const Sum& values(Inst* i, int depth = 0);
    bool in_range(Inst* i, const Sum& want, int depth = 0);
    static bool exact_parts(Inst* i, Sum& s, i64 sign = 1, int depth = 0);
    static bool counts_exactly(Inst* i, const Inst* moving);

    bool split_in(const SimpleLoop& l);
    int own_steps(const Inst* i, const SimpleLoop& l, int depth = 0) const;
    Inst* moving_part(const Inst* i, const Sum& s, const SimpleLoop& l) const;
    bool stays_exact(Inst* i, const Inst* moving, const Vec<Known>& known);
};

bool SumSharer::run() {
    compute_rpo(f_);
    compute_dominators(f_);
    Vec<Block*> order = f_.blocks;
    std::ranges::stable_sort(order, {}, &Block::rpo);
    UnorderedMap<u64, Vec<Inst*>> seen;
    bool any = false;
    for (Block* b : order)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (!is_sum(i)) continue;
            const Sum& s = sum(i);
            if (s.n < 2) continue;
            u64 hash = u64(i->ty);
            for (u32 t = 0; t < s.n; ++t)
                hash += (u64(s.v[t]->id) * 0x9E3779B97F4A7C15ull) ^ (u64(s.k[t]) * 0xC2B2AE3D27D4EB4Full);
            Vec<Inst*>& same = seen[hash];
            Inst* from = earlier(i, same);
            same.push_back(i);
            if (!from || i->ops[1]->is_const()) continue;
            const bool exact = i->nsw && from->nsw && values(i).same(values(from));
            const i64 more = wrap_to(i->ty, s.c - memo_[from->id]->c);
            set_form(i, Op::Add, {from, IRBuilder(f_).at(b, k).constant(i->ty, more)});
            k = b->index_near(i, k);
            i->nsw = exact && i->ty == Ty::I32;
            any = true;
        }
    return any;
}

Inst* SumSharer::earlier(Inst* i, const Vec<Inst*>& same) const {
    const Sum& s = *memo_[i->id];
    for (usize c = same.size(); c-- > 0 && same.size() - c < 12;) {
        Inst* o = same[c];
        const bool before = o->block == i->block || dominates(o->block, i->block);
        if (before && o->ty == i->ty && memo_[o->id]->same(s)) return o;
    }
    return nullptr;
}

const SumSharer::Sum& SumSharer::sum(Inst* i, int depth) {
    if (usize(i->id) >= memo_.size()) memo_.resize(usize(f_.next_id), nullptr);
    if (memo_[i->id]) return *memo_[i->id];
    Sum* s = arena().make<Sum>();
    if (i->is_const()) {
        s->c = i->imm;
    } else if (depth > 16 || !parts(i, *s, depth)) {
        *s = Sum{};
        s->add(i, 1);
    }
    return *(memo_[i->id] = s);
}

bool SumSharer::parts(Inst* i, Sum& s, int depth) {
    if (!i->block || !is_sum(i)) return false;
    const i64 sign = i->op == Op::Add ? 1 : -1;
    s = sum(i->ops[0], depth + 1);
    const Sum& o = sum(i->ops[1], depth + 1);
    for (u32 t = 0; t < o.n; ++t)
        if (!s.add(o.v[t], sign * o.k[t])) return false;
    s.c = wrap_to(i->ty, i64(u64(s.c) + u64(sign) * u64(o.c)));
    return true;
}

const SumSharer::Sum& SumSharer::values(Inst* i, int depth) {
    if (usize(i->id) >= values_.size()) values_.resize(usize(f_.next_id), nullptr);
    if (values_[i->id]) return *values_[i->id];
    Sum* s = arena().make<Sum>();
    bool ok = false;
    if (i->is_const()) {
        s->c = i->imm, ok = true;
    } else if (depth <= 16 && i->block && i->nsw && i->ty == Ty::I32 && is_sum(i)) {
        const i64 sign = i->op == Op::Add ? 1 : -1;
        *s = values(i->ops[0], depth + 1);
        const Sum& o = values(i->ops[1], depth + 1);
        ok = true;
        for (u32 t = 0; t < o.n && ok; ++t) ok = s->add(o.v[t], sign * o.k[t]);
        s->c += sign * o.c;
    }
    if (!ok) *s = Sum{}, s->add(i, 1);
    return *(values_[i->id] = s);
}

bool SumSharer::in_range(Inst* i, const Sum& want, int depth) {
    if (depth > 6 || i->is_const() || !i->nsw || i->ty != Ty::I32 || !is_sum(i)) return false;
    const Sum& s = values(i);
    return (s.c == 0 && s.same(want)) || in_range(i->ops[0], want, depth + 1) || in_range(i->ops[1], want, depth + 1);
}

bool SumSharer::exact_parts(Inst* i, Sum& s, i64 sign, int depth) {
    if (i->is_const()) {
        s.c += sign * i32(i->imm);
        return true;
    }
    if (depth > 16) return false;
    if (i->ty != Ty::I32 || !is_sum(i) || !(i->nsw || i->whole || i->step)) return s.add(i, sign);
    return exact_parts(i->ops[0], s, sign, depth + 1)
        && exact_parts(i->ops[1], s, i->op == Op::Add ? sign : -sign, depth + 1);
}

bool SumSharer::counts_exactly(Inst* i, const Inst* moving) {
    Sum all;
    return i->ty == Ty::I32 && (i->nsw || i->whole) && exact_parts(i, all) && !all.c && all.factor(moving) == 1;
}

bool SumSharer::split_invariants() {
    number_blocks(f_);
    compute_rpo(f_);
    compute_dominators(f_);
    compute_loop_depth(f_);
    uses_.build(f_);
    bool any = false;
    SimpleLoop l;
    for (Block* h : f_.blocks)
        if (l.find(h)) l.find_body(f_), any |= split_in(l);
    return any;
}

bool SumSharer::split_in(const SimpleLoop& l) {
    bool any = false;
    Vec<Known> known;
    for (Block* b : l.body) {
        if (b->loop_depth != l.h->loop_depth) continue;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (!is_sum(i) || usize(i->id) >= memo_.size()) continue;
            if (use_count(uses_, i) == 1)
                if (const Inst* u = *uses_.of(i).begin(); is_sum(u) && u->ty == i->ty && l.inside(u)) continue;
            const Sum s = sum(i);
            if (i->nsw && i->ty == Ty::I32 && values(i).c == 0) known.push_back({values(i), b});
            Inst* moving = moving_part(i, s, l);
            if (!moving) continue;
            const bool whole = !s.c && counts_exactly(i, moving), exact = stays_exact(i, moving, known);
            IRBuilder ib = IRBuilder(f_).before_terminator(l.pre);
            Inst* fixed = nullptr;
            for (const i64 sign : {1, -1})
                for (u32 t = 0; t < s.n; ++t) {
                    if (s.v[t] == moving || s.k[t] != sign) continue;
                    if (!fixed) {
                        fixed = s.v[t];
                        continue;
                    }
                    fixed = ib.make(sign < 0 ? Op::Sub : Op::Add, i->ty, {fixed, s.v[t]});
                    fixed->step = whole;
                }
            Inst* v = IRBuilder(f_).at(b, k).make(Op::Add, i->ty, {moving, fixed});
            k = b->index_near(i, k);
            set_form(i, Op::Add, {v, IRBuilder(f_).at(b, k).constant(i->ty, s.c)});
            i->nsw = v->nsw = exact, i->whole = v->whole = whole;
            k = b->index_near(i, k);
            any = true;
        }
    }
    return any;
}

int SumSharer::own_steps(const Inst* i, const SimpleLoop& l, int depth) const {
    if (depth > 6 || !l.inside(i) || (i->op != Op::Add && i->op != Op::Sub)) return 0;
    if (depth && use_count(uses_, i) != 1) return 0;
    return 1 + own_steps(i->ops[0], l, depth + 1) + own_steps(i->ops[1], l, depth + 1);
}

Inst* SumSharer::moving_part(const Inst* i, const Sum& s, const SimpleLoop& l) const {
    Inst* moving = nullptr;
    bool added = false;
    for (u32 t = 0; t < s.n; ++t) {
        if (s.k[t] != 1 && s.k[t] != -1) return nullptr;
        if (l.outside(s.v[t])) {
            added |= s.k[t] == 1;
        } else {
            if (moving || s.k[t] != 1) return nullptr;
            moving = s.v[t];
        }
    }
    return moving && s.n >= 3 && added && own_steps(i, l) >= 2 ? moving : nullptr;
}

bool SumSharer::stays_exact(Inst* i, const Inst* moving, const Vec<Known>& known) {
    if (!i->nsw || i->ty != Ty::I32) return false;
    Sum rest, whole = values(i);
    if (whole.factor(moving) != 1) return false;
    for (u32 t = 0; t < whole.n; ++t)
        if (whole.v[t] != moving) rest.add(whole.v[t], whole.k[t]);
    if (!(rest.n == 1 && rest.k[0] == 1) && !in_range(i, rest)) return false;
    if (!whole.c) return true;
    whole.c = 0;
    return in_range(i, whole) || any_of(known, [&](const Known& o) {
        return o.sum.same(whole) && (o.at == i->block || dominates(o.at, i->block));
    });
}

}
