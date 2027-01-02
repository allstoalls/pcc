// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

struct IndexedAddress {
    Inst *base = nullptr, *index = nullptr;
    i64 scale = 1;
};

static IndexedAddress indexed_address(const Inst* sum, usize side) {
    IndexedAddress a{sum->ops[1 - side]};
    const Inst* x = sum->ops[side];
    if ((x->op == Op::Mul || x->op == Op::Shl) && x->ops[1]->is_const()) {
        const i64 c = x->ops[1]->imm;
        a.scale = x->op == Op::Mul ? c : c >= 0 && c < 16 ? i64{1} << c : 0;
        x = x->ops[0];
    }
    if (x->op == Op::SExt && x->ops[0]->ty == Ty::I32 && a.scale > 0) a.index = x->ops[0];
    return a;
}

static bool comes_before(const Inst* a, const Inst* b) {
    return a->block == b->block ? a->block->index_of(a) < b->block->index_of(b) : dominates(a->block, b->block);
}

class StrideReducer {
   public:
    explicit StrideReducer(Function& f) : f_(f) {}
    bool run() {
        number_blocks(f_);
        compute_rpo(f_);
        compute_dominators(f_);
        bool any = false;
        for (Block* h : f_.blocks) {
            if (!l_.find(h)) continue;
            l_.find_body(f_);
            groups_.clear();
            for (const Block* b : l_.body)
                for (Inst* i : b->insts)
                    if (i->op == Op::Mul && (i->ty == Ty::I32 || i->ty == Ty::I64)) note_product(i);
            for (Group& g : groups_)
                if (worth(g)) reduce(g), stale_ = any = true;
        }
        return any;
    }

   private:
    static constexpr i64 max_distance = 64;
    struct Use {
        Inst *sum, *product;
        i64 k;
        bool exact;
    };
    struct Group {
        Inst *iv, *by, *base;
        Vec<Use> uses;
        int cost = 0;
    };
    struct Values {
        Inst* phi;
        Vec<Pair<i64, Inst*>> made;
    };
    Function& f_;
    SimpleLoop l_;
    UseLists uses_;
    bool stale_ = true;
    Vec<Group> groups_;

    void note_product(Inst* m);
    static bool worth(const Group& g);
    Inst* times(IRBuilder& ib, const Group& g, i64 k);
    Inst* value(const Group& g, Values& values, i64 k, const Inst* before);
    void reduce(Group& g);
};

void StrideReducer::note_product(Inst* m) {
    const usize side = !m->ops[1]->is_const() && l_.outside(m->ops[1]) ? 0 : 1;
    Inst *x = m->ops[side], *by = m->ops[1 - side];
    if (by->is_const() || !l_.outside(by)) return;
    const Inst* first = x;
    i64 k = 0;
    for (; x->op == Op::Add && x->ops[1]->is_const(); x = x->ops[0]) k += x->ops[1]->imm;
    if (!l_.is_phi(x) || k < 0 || k > max_distance) return;
    const Inst* next = l_.next(x);
    if (next->op != Op::Add || next->ops[0] != x || !next->ops[1]->is_const()) return;
    const i64 step = next->ops[1]->imm;
    if (step <= 0 || step > max_distance || k > step) return;
    if (std::exchange(stale_, false)) uses_.build(f_);
    if (usize(m->id) + 1 >= uses_.start.size()) return;
    Inst *sum = m, *base = nullptr;
    if (use_count(uses_, m) == 1)
        if (Inst* u = *uses_.of(m).begin(); u->op == Op::Add && u->ty == m->ty)
            if (Inst* other = u->ops[u->ops[0] == m ? 1 : 0]; other != m && l_.outside(other)) sum = u, base = other;
    auto g = find_if(groups_, [&](const Group& o) { return o.iv == x && o.by == by && o.base == base; });
    if (g == groups_.end()) g = groups_.insert(groups_.end(), {x, by, base, {}, 0});
    const bool exact = m->ty == Ty::I32 && m->nsw && (sum == m || sum->nsw || sum->whole) && (!k || first->nsw);
    g->uses.push_back({sum, m, k, exact});
    if (!dominates(m->block, l_.latch)) return;
    const bool wide = m->ty == Ty::I64, own_sum = k && first != next && use_count(uses_, first) == 1;
    g->cost += (wide ? 3 : 1) + (own_sum ? wide ? 2 : 1 : 0);
}

bool StrideReducer::worth(const Group& g) {
    Vec<i64> steps;
    for (const Use& u : g.uses)
        if (u.k && !contains(steps, u.k)) steps.push_back(u.k);
    bool row = true;
    for (usize k = 0; k < steps.size(); ++k) row &= steps[k] == i64(k) + 1;
    const int each = g.by->ty == Ty::I64 ? 2 : 1;
    return g.cost > each * (int(steps.size()) + 1) && steps.size() <= (row ? 32u : 8u);
}

Inst* StrideReducer::times(IRBuilder& ib, const Group& g, i64 k) {
    return k == 1 ? g.by : ib.make(Op::Mul, g.by->ty, {g.by, IRBuilder(f_).entry_const(g.by->ty, k)});
}

Inst* StrideReducer::value(const Group& g, Values& values, i64 k, const Inst* before) {
    for (const auto& [at, v] : values.made)
        if (at == k && (v == values.phi || comes_before(v, before))) return v;
    Pair<i64, Inst*> from = values.made[0];
    for (const auto& x : values.made)
        if (k - x.first == 1 && x.second != values.phi && x.second->block == before->block
            && comes_before(x.second, before))
            from = x;
    IRBuilder ib = IRBuilder(f_).before(before), pre = IRBuilder(f_).before_terminator(l_.pre);
    Inst* v = ib.make(Op::Add, g.by->ty, {from.second, times(pre, g, k - from.first)});
    values.made.push_back({k, v});
    return v;
}

void StrideReducer::reduce(Group& g) {
    const Ty ty = g.by->ty;
    IRBuilder pre = IRBuilder(f_).before_terminator(l_.pre);
    Inst* start = pre.make(Op::Mul, ty, {l_.start(g.iv), g.by});
    if (g.base) start = pre.make(Op::Add, ty, {start, g.base});
    Inst* q = f_.new_inst(Op::Phi, ty);
    std::ranges::stable_sort(g.uses, {}, &Use::k);
    Values values{q, {{0, q}}};
    Vec<Pair<Inst*, Inst*>> replaced;
    for (const Use& u : g.uses) {
        Inst* v = value(g, values, u.k, u.sum);
        v->whole |= u.exact;
        replaced.push_back({u.sum, v});
    }
    const i64 step = l_.next(g.iv)->ops[1]->imm;
    const bool chained = std::ranges::all_of(g.uses, &Use::exact);
    if (chained) q->whole = true;
    IRBuilder end = IRBuilder(f_).before_terminator(l_.latch);
    Inst* next = chained ? end.make(Op::Add, ty, {q, times(pre, g, step)})
        : value(g, values, step, l_.latch->terminator());
    for (usize k = 0; k < 2; ++k) add_operand(q, k == l_.back ? next : start);
    l_.h->insert_at(0, q);
    for (const auto& [old, now] : replaced) replace_reads(uses_, old, now);
}

class AddressChainer {
   public:
    explicit AddressChainer(Function& f) : f_(f) {}
    bool run() {
        bool any = false;
        for (Block* b : f_.blocks) {
            Vec<Address> known;
            for (usize k = 0; k < b->insts.size(); ++k) {
                const Address a = address(b->insts[k]);
                if (!a.at) continue;
                if (chain(a, known)) any = true, k = b->index_near(a.at, k);
                known.push_back(a);
            }
        }
        return any;
    }

   private:
    struct Address {
        Inst *at = nullptr, *base = nullptr, *index = nullptr;
        i64 scale = 0;
    };
    Function& f_;
    bool ready_ = false;
    UnorderedMap<const Inst*, Vec<Pair<i64, Inst*>>> steps_;

    static Address address(Inst* i) {
        if (i->op != Op::Add || i->ty != Ty::I64) return {};
        for (const usize side : {1, 0})
            if (const auto [base, index, scale] = indexed_address(i, side); index && scale > 1 && scale <= 64)
                return {i, base, index, scale};
        return {};
    }
    Inst* step(Inst* by, i64 scale, const Block* b);
    bool chain(const Address& a, const Vec<Address>& known);
};

bool AddressChainer::chain(const Address& a, const Vec<Address>& known) {
    const Inst* q = a.index;
    if (q->op != Op::Add || !(q->nsw || q->whole) || q->ops[1]->is_const() || q->ops[0]->is_const()) return false;
    for (const Address& p : known) {
        if (p.base != a.base || p.scale != a.scale || (p.index != q->ops[0] && p.index != q->ops[1])) continue;
        if (!q->nsw && !p.index->whole) continue;
        Inst* s = step(p.index == q->ops[0] ? q->ops[1] : q->ops[0], a.scale, a.at->block);
        if (!s) return false;
        set_operand(a.at, 0, p.at), set_operand(a.at, 1, s);
        return true;
    }
    return false;
}

Inst* AddressChainer::step(Inst* by, i64 scale, const Block* b) {
    if (!std::exchange(ready_, true)) number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
    if (by->block == b) return nullptr;
    Vec<Pair<i64, Inst*>>& made = steps_[by];
    for (const auto& [c, v] : made)
        if (c == scale) return v;
    Block* home = by->block ? by->block : f_.blocks[0];
    if (home != f_.blocks[0] && !dominates(home, b)) return nullptr;
    IRBuilder ib = IRBuilder(f_).before_terminator(home);
    Inst* wide = ib.make(Op::SExt, Ty::I64, {by});
    Inst* s = ib.make(Op::Mul, Ty::I64, {wide, ib.constant(Ty::I64, scale)});
    made.push_back({scale, s});
    return s;
}

struct Term {
    Inst* f[3] = {};
    i64 k = 0;
    [[nodiscard]] bool same(const Term& o) const { return f[0] == o.f[0] && f[1] == o.f[1] && f[2] == o.f[2]; }
};

struct Poly {
    Vec<Term> t;
    bool ok = true;

    static Poly constant(i64 k) {
        Poly p;
        if (k) p.t.push_back(Term{{}, k});
        return p;
    }
    static Poly unknown() {
        Poly p;
        p.ok = false;
        return p;
    }
    void add(const Term& x, i64 by) {
        i64 v = 0;
        if (__builtin_mul_overflow(x.k, by, &v)) return void(ok = false);
        const auto same = find_if(t, [&](const Term& o) { return o.same(x); });
        if (same != t.end()) {
            if (__builtin_add_overflow(same->k, v, &same->k)) ok = false;
            if (!same->k) t.erase(same);
            return;
        }
        if (!v) return;
        t.push_back(x), t.back().k = v;
        ok &= t.size() <= 10;
    }
    void add(const Poly& o, i64 by) {
        for (const Term& x : o.t) add(x, by);
    }
    [[nodiscard]] bool equals(const Poly& o) const {
        return t.size() == o.t.size() && std::ranges::all_of(t, [&](const Term& x) {
            return any_of(o.t, [&](const Term& y) { return y.same(x) && y.k == x.k; });
        });
    }
};

static Poly product(const Poly& a, const Poly& b) {
    if (!a.ok || !b.ok || a.t.size() * b.t.size() > 12) return Poly::unknown();
    Poly r;
    for (const Term& x : a.t)
        for (const Term& y : b.t) {
            Term z;
            Vec<Inst*> f;
            for (Inst* i : x.f) if (i) f.push_back(i);
            for (Inst* i : y.f) if (i) f.push_back(i);
            if (f.size() > 3 || __builtin_mul_overflow(x.k, y.k, &z.k)) return Poly::unknown();
            std::ranges::sort(f, {}, &Inst::id);
            for (usize k = 0; k < f.size(); ++k) z.f[k] = f[k];
            r.add(z, 1);
        }
    return r;
}

class StrideFolder {
   public:
    explicit StrideFolder(Function& f) : f_(f) {}
    bool run();
    bool loops();

   private:
    struct Stride {
        Term t;
        u32 uses = 0;
        Inst* value = nullptr;
    };
    struct Step {
        Inst *to, *from;
        usize stride;
        bool minus;
    };
    struct Use {
        Inst* at;
        IndexedAddress address;
        Poly rest;
    };
    struct Grid {
        const Inst* iv;
        Vec<Use> uses;
        Poly by;
        Inst* lead = nullptr;
    };
    Function& f_;
    Vec<Poly*> memo_;
    Vec<Inst*> seen_;
    Vec<Stride> strides_;
    Vec<Step> steps_;

    const Poly& poly(Inst* v, int depth = 0);
    Poly sum(Inst* v, int depth);

    void visit(Inst* a);
    usize stride_of(const Term& t);
    Inst* narrow(const Stride& s, const Inst* user) const;
    Inst* materialize(Stride& s);

    bool grid(const SimpleLoop& l, const Inst* iv);
    void note_address(const SimpleLoop& l, Inst* i, Grid& g);
    bool split_index(const SimpleLoop& l, const Inst* iv, const Poly& index, Poly& step, Poly& rest);
    static usize saved_products(const SimpleLoop& l, const Grid& g);
    Inst* compute(IRBuilder& ib, const Poly& p, Ty ty, i64 k);
};

const Poly& StrideFolder::poly(Inst* v, int depth) {
    if (usize(v->id) >= memo_.size()) memo_.resize(usize(f_.next_id), nullptr);
    if (memo_[v->id]) return *memo_[v->id];
    Poly* p = arena().make<Poly>(sum(v, depth));
    if (!p->ok) {
        *p = Poly{};
        p->t.push_back(Term{{v}, 1});
    }
    return *(memo_[v->id] = p);
}

Poly StrideFolder::sum(Inst* v, int depth) {
    if (v->is_const()) return Poly::constant(v->imm);
    const bool wide = v->ty == Ty::I64;
    if (depth > 12 || !v->block || (v->ty != Ty::I32 && !wide)) return Poly::unknown();
    if (v->op == Op::SExt && v->ops[0]->ty == Ty::I32) return poly(v->ops[0], depth + 1);
    if (!wide && !v->nsw) return Poly::unknown();
    switch (v->op) {
        case Op::Add: case Op::Sub: {
            Poly p = poly(v->ops[0], depth + 1);
            p.add(poly(v->ops[1], depth + 1), v->op == Op::Add ? 1 : -1);
            return p;
        }
        case Op::Mul: return product(poly(v->ops[0], depth + 1), poly(v->ops[1], depth + 1));
        case Op::Shl:
            if (!v->ops[1]->is_const() || v->ops[1]->imm < 0 || v->ops[1]->imm > 30) return Poly::unknown();
            return product(poly(v->ops[0], depth + 1), Poly::constant(i64{1} << v->ops[1]->imm));
        default: return Poly::unknown();
    }
}

bool StrideFolder::run() {
    auto accesses = [](const Inst* i) { return i->op == Op::Load || i->op == Op::Store; };
    if (none_of(f_.blocks, [&](const Block* b) { return count_if(b->insts, accesses) >= 2; })) return false;
    compute_rpo(f_);
    compute_dominators(f_);
    memo_.assign(usize(f_.next_id), nullptr);
    Vec<Block*> order = f_.blocks;
    std::ranges::stable_sort(order, {}, &Block::rpo);
    for (const Block* b : order)
        for (const Inst* i : b->insts)
            if (accesses(i)) visit(base_offset(i->ops[0]).base);
    bool any = false;
    for (const Step& s : steps_) {
        Stride& stride = strides_[s.stride];
        if (Inst* n = narrow(stride, s.to)) {
            IRBuilder ib = IRBuilder(f_).before(s.to);
            Inst* wide = ib.make(Op::SExt, Ty::I64, {n});
            Inst* factor = ib.constant(Ty::I64, s.minus ? -stride.t.k : stride.t.k);
            set_form(s.to, Op::Add, {s.from, ib.make(Op::Mul, Ty::I64, {wide, factor})});
        } else {
            if (stride.uses < 2) continue;
            set_form(s.to, s.minus ? Op::Sub : Op::Add, {s.from, materialize(stride)});
        }
        any = true;
    }
    return any;
}

void StrideFolder::visit(Inst* a) {
    if (a->op != Op::Add || a->ty != Ty::I64 || contains(seen_, a)) return;
    const Poly& p = poly(a);
    if (p.t.size() >= 3) {
        Optional<Step> best;
        for (usize k = seen_.size(), tried = 0; k-- > 0 && tried < 16; ++tried) {
            Inst* from = seen_[k];
            if (!comes_before(from, a)) continue;
            Poly d = p;
            d.add(poly(from), -1);
            if (!d.ok || d.t.size() != 1 || !d.t[0].f[0] || d.t[0].f[2]) continue;
            Term t = d.t[0];
            const bool minus = t.k < 0;
            if (minus) t.k = -t.k;
            const usize s = stride_of(t);
            if (!best || strides_[s].uses > strides_[best->stride].uses) best = Step{a, from, s, minus};
        }
        if (best) ++strides_[best->stride].uses, steps_.push_back(*best);
    }
    seen_.push_back(a);
}

usize StrideFolder::stride_of(const Term& t) {
    const auto it = find_if(strides_, [&](const Stride& s) { return s.t.same(t) && s.t.k == t.k; });
    if (it != strides_.end()) return usize(it - strides_.begin());
    strides_.push_back({t});
    return strides_.size() - 1;
}

Inst* StrideFolder::narrow(const Stride& s, const Inst* user) const {
    if (s.t.k > (i64{1} << 30)) return nullptr;
    Inst *a = s.t.f[0], *b = s.t.f[1];
    if (!b) return a->ty == Ty::I32 ? a : nullptr;
    if (a->ty != Ty::I32 || b->ty != Ty::I32) return nullptr;
    for (Inst* i : insts_of(f_)) {
        if (i->op != Op::Mul || i->ty != Ty::I32 || !i->nsw) continue;
        const bool same = (i->ops[0] == a && i->ops[1] == b) || (i->ops[0] == b && i->ops[1] == a);
        if (same && comes_before(i, user)) return i;
    }
    return nullptr;
}

Inst* StrideFolder::materialize(Stride& s) {
    if (s.value) return s.value;
    Inst *a = s.t.f[0], *b = s.t.f[1];
    const Inst* last = b && comes_before(a, b) ? b : a;
    Block* home = last->block;
    IRBuilder ib = IRBuilder(f_).at_index(home, max(home->index_of(last) + 1, home->count_leading(Op::Phi)));
    auto widened = [&](Inst* x) { return x->ty == Ty::I64 ? x : ib.make(Op::SExt, Ty::I64, {x}); };
    Inst* v = widened(a);
    if (b) v = ib.make(Op::Mul, Ty::I64, {v, widened(b)});
    if (s.t.k != 1) v = ib.make(Op::Mul, Ty::I64, {v, ib.constant(Ty::I64, s.t.k)});
    return s.value = v;
}

bool StrideFolder::loops() {
    number_blocks(f_);
    compute_rpo(f_);
    compute_dominators(f_);
    bool any = false;
    SimpleLoop l;
    for (Block* h : f_.blocks) {
        if (!l.find(h)) continue;
        l.find_body(f_);
        for (usize n = 0; n < h->count_leading(Op::Phi); ++n) any |= grid(l, h->insts[n]);
    }
    return any;
}

bool StrideFolder::grid(const SimpleLoop& l, const Inst* iv) {
    const Inst* n = l.next(iv);
    if (iv->ty != Ty::I32 || n->op != Op::Add || n->ops[0] != iv || !n->ops[1]->is_const() || !n->nsw) return false;
    Inst* begin = l.start(iv);
    if (l.inside(begin)) return false;
    memo_.assign(usize(f_.next_id), nullptr);
    Grid g{iv};
    for (const Block* b : l.body)
        for (Inst* i : b->insts)
            if (i->op == Op::Add && i->ty == Ty::I64) note_address(l, i, g);
    if (!g.lead || g.uses.size() > 16 || saved_products(l, g) < 2) return false;
    const Poly first = find_if(g.uses, [&](const Use& u) { return u.address.index == g.lead; })->rest;
    for (Use& u : g.uses) {
        u.rest.add(first, -1);
        if (!u.rest.ok || u.rest.t.size() > 4) return false;
    }
    IRBuilder pre = IRBuilder(f_).before_terminator(l.pre);
    Inst* start = compute(pre, first, Ty::I32, 1);
    if (!begin->is_const() || begin->imm) {
        Inst* before = pre.make(Op::Mul, Ty::I32, {compute(pre, g.by, Ty::I32, 1), begin});
        start = pre.make(Op::Add, Ty::I32, {start, before});
    }
    Inst* step = compute(pre, g.by, Ty::I32, n->ops[1]->imm);
    Inst* q = f_.new_inst(Op::Phi, Ty::I32);
    Inst* next = IRBuilder(f_).before_terminator(l.latch).make(Op::Add, Ty::I32, {q, step});
    for (usize k = 0; k < 2; ++k) add_operand(q, k == l.back ? next : start);
    l.h->insert_at(0, q);
    q->whole = true;
    for (const Use& u : g.uses) {
        auto [base, index, scale] = u.address;
        if (!u.rest.t.empty()) base = pre.make(Op::Add, Ty::I64, {base, compute(pre, u.rest, Ty::I64, scale)});
        IRBuilder ib = IRBuilder(f_).before(u.at);
        Inst* e = ib.make(Op::SExt, Ty::I64, {q});
        if (scale != 1) e = ib.make(Op::Mul, Ty::I64, {e, IRBuilder(f_).entry_const(Ty::I64, scale)});
        set_form(u.at, Op::Add, {base, e});
        u.at->nsw = false;
    }
    return true;
}

void StrideFolder::note_address(const SimpleLoop& l, Inst* i, Grid& g) {
    IndexedAddress a;
    for (const usize side : {1, 0}) {
        a = indexed_address(i, side);
        if (a.index && a.scale <= 4096 && l.outside(a.base)) break;
        a.index = nullptr;
    }
    if (!a.index || l.outside(a.index) || a.index == g.iv) return;
    Poly step, rest;
    if (!split_index(l, g.iv, poly(a.index), step, rest)) return;
    if (g.by.t.empty()) g.by = step;
    if (!step.equals(g.by)) return;
    const Block* b = i->block;
    if (dominates(b, l.latch) && (!g.lead || b->rpo < g.lead->block->rpo)) g.lead = a.index;
    g.uses.push_back({i, a, std::move(rest)});
}

bool StrideFolder::split_index(const SimpleLoop& l, const Inst* iv, const Poly& index, Poly& step, Poly& rest) {
    for (const Term& t : index.t) {
        Term others{{}, t.k};
        usize moving = 0, n = 0;
        for (Inst* o : t.f) {
            if (!o) continue;
            if (o == iv) ++moving;
            else if (l.outside(o)) others.f[n++] = o;
            else return false;
        }
        if (moving > 1) return false;
        (moving ? step : rest).add(others, 1);
    }
    return step.ok && rest.ok && any_of(step.t, [](const Term& t) { return t.f[0] != nullptr; });
}

usize StrideFolder::saved_products(const SimpleLoop& l, const Grid& g) {
    Vec<const Inst*> made;
    auto collect = [&](auto& self, const Inst* v) -> void {
        if (l.outside(v) || v == g.iv || contains(made, v)) return;
        made.push_back(v);
        for (const Inst* o : v->ops) self(self, o);
    };
    for (const Use& u : g.uses) collect(collect, u.address.index);
    return usize(count_if(made, [](const Inst* i) { return i->op == Op::Mul && !i->ops[1]->is_const(); }));
}

Inst* StrideFolder::compute(IRBuilder& ib, const Poly& p, Ty ty, i64 k) {
    auto as_type = [&](Inst* v) {
        return v->ty == ty ? v : ib.make(ty == Ty::I64 ? Op::SExt : Op::Trunc, ty, {v});
    };
    Inst* all = nullptr;
    i64 fixed = 0;
    for (const Term& t : p.t) {
        if (!t.f[0]) {
            fixed += t.k * k;
            continue;
        }
        Inst* v = nullptr;
        for (Inst* o : t.f) {
            if (!o) break;
            Inst* x = as_type(o);
            v = v ? ib.make(Op::Mul, ty, {v, x}) : x;
        }
        if (t.k * k != 1) v = ib.make(Op::Mul, ty, {v, IRBuilder(f_).entry_const(ty, t.k * k)});
        all = all ? ib.make(Op::Add, ty, {all, v}) : v;
    }
    if (all && !fixed) return all;
    Inst* c = IRBuilder(f_).entry_const(ty, fixed);
    return all ? ib.make(Op::Add, ty, {all, c}) : c;
}

class RowSplitter {
   public:
    explicit RowSplitter(Function& f) : f_(f) {}
    bool run() {
        number_blocks(f_);
        compute_rpo(f_);
        compute_dominators(f_);
        const bool any = loops();
        if (any) eliminate_dead_code(f_);
        return rows() || any;
    }

   private:
    struct Leaf {
        Inst* v;
        i64 k;
        bool operator==(const Leaf&) const = default;
    };
    struct Address {
        Inst *at = nullptr, *base = nullptr, *sum = nullptr;
        i64 scale = 0, c = 0;
        Vec<Leaf> leaves;
    };
    Function& f_;
    UseLists uses_;

    static bool parts(Inst* i, Address& a, i64 sign = 1, int depth = 0);
    static Address address(Inst* i);
    bool readers(const Inst* sum, Vec<Inst*>& out) const;
    static Inst* scaled(IRBuilder& ib, const Leaf& l, i64 scale);
    static Inst* plus(IRBuilder& ib, Inst* base, const Leaf& l, i64 scale);

    bool loops();
    bool row_stays(const SimpleLoop& l, const Address& a) const;
    bool rows();
    static bool in_row(const Address& a, const Address& first, const Leaf& row);
    template <class Moving> void put(const Address& a, Inst* row, Moving moving);
};

bool RowSplitter::parts(Inst* i, Address& a, i64 sign, int depth) {
    if (i->is_const()) {
        a.c += sign * i32(i->imm);
        return true;
    }
    if ((i->op == Op::Add || i->op == Op::Sub) && i->ty == Ty::I32 && (i->nsw || i->whole || i->step) && depth < 8)
        return parts(i->ops[0], a, sign, depth + 1) && parts(i->ops[1], a, i->op == Op::Add ? sign : -sign, depth + 1);
    if (contains(a.leaves, i, &Leaf::v)) return false;
    a.leaves.push_back({i, sign});
    return a.leaves.size() <= 4;
}

RowSplitter::Address RowSplitter::address(Inst* i) {
    if (i->op != Op::Add || i->ty != Ty::I64) return {};
    for (const usize side : {1, 0}) {
        const auto [base, sum, scale] = indexed_address(i, side);
        if (!sum || scale > 65536 || base->is_const()) continue;
        if ((sum->op != Op::Add && sum->op != Op::Sub) || !(sum->nsw || sum->whole)) continue;
        Address a{i, base, sum, scale};
        return parts(sum, a) && a.leaves.size() >= 2 ? a : Address{};
    }
    return {};
}

bool RowSplitter::readers(const Inst* sum, Vec<Inst*>& out) const {
    auto adds = [](const Inst* i) { return i->op == Op::Add && i->ty == Ty::I64; };
    for (const Inst* wide : uses_.of(sum)) {
        if (wide->op != Op::SExt) return false;
        for (Inst* p : uses_.of(wide)) {
            if (adds(p)) {
                out.push_back(p);
                continue;
            }
            if ((p->op != Op::Mul && p->op != Op::Shl) || !p->ops[1]->is_const()) return false;
            for (Inst* a : uses_.of(p)) {
                if (!adds(a)) return false;
                out.push_back(a);
            }
        }
    }
    return !out.empty();
}

Inst* RowSplitter::scaled(IRBuilder& ib, const Leaf& l, i64 scale) {
    Inst* e = ib.make(Op::SExt, Ty::I64, {l.v});
    return l.k * scale == 1 ? e : ib.make(Op::Mul, Ty::I64, {e, ib.constant(Ty::I64, l.k * scale)});
}

Inst* RowSplitter::plus(IRBuilder& ib, Inst* base, const Leaf& l, i64 scale) {
    return ib.make(Op::Add, Ty::I64, {base, scaled(ib, l, scale)});
}

bool RowSplitter::loops() {
    Vec<SimpleLoop> all;
    for (Block* h : f_.blocks)
        if (SimpleLoop l; l.find(h)) l.find_body(f_), all.push_back(std::move(l));
    std::ranges::stable_sort(all, {}, [](const SimpleLoop& l) { return l.body.size(); });
    bool any = false, stale = true;
    for (const SimpleLoop& l : all) {
        if (std::exchange(stale, false)) uses_.build(f_);
        Vec<Address> found;
        for (const Block* b : l.body)
            for (Inst* i : b->insts)
                if (Address a = address(i); a.at && row_stays(l, a)) found.push_back(std::move(a));
        for (const Address& a : found) {
            IRBuilder pre = IRBuilder(f_).before_terminator(l.pre);
            Inst* row = a.base;
            for (const Leaf& x : a.leaves)
                if (l.outside(x.v)) row = plus(pre, row, x, a.scale);
            put(a, row, [&](const Leaf& x) { return l.inside(x.v); });
            any = stale = true;
        }
    }
    return any;
}

bool RowSplitter::row_stays(const SimpleLoop& l, const Address& a) const {
    if (l.inside(a.base) || l.outside(a.sum)) return false;
    usize moving = 0;
    for (const Leaf& x : a.leaves) {
        if (l.outside(x.v)) continue;
        if (x.v->op == Op::Mul || x.v->op == Op::Shl) return false;
        ++moving;
    }
    Vec<Inst*> to;
    if (!moving || moving == a.leaves.size() || !readers(a.sum, to) || (moving > 1 && to.size() > 1)) return false;
    return std::ranges::all_of(to, [&](Inst* t) {
        const Address o = address(t);
        return o.at && o.sum == a.sum && l.outside(o.base);
    });
}

template <class Moving>
void RowSplitter::put(const Address& a, Inst* row, Moving moving) {
    IRBuilder ib = IRBuilder(f_).before(a.at);
    const Leaf* last = nullptr;
    for (const Leaf& x : a.leaves) {
        if (!moving(x)) continue;
        if (last) row = plus(ib, row, *last, a.scale);
        last = &x;
    }
    if (a.c) {
        row = plus(ib, row, *last, a.scale);
        set_form(a.at, Op::Add, {row, ib.constant(Ty::I64, a.c * a.scale)});
    } else {
        set_form(a.at, Op::Add, {row, scaled(ib, *last, a.scale)});
    }
    a.at->nsw = false;
}

bool RowSplitter::in_row(const Address& a, const Address& first, const Leaf& row) {
    return a.base == first.base && a.scale == first.scale && a.at->block == first.at->block && contains(a.leaves, row);
}

bool RowSplitter::rows() {
    uses_.build(f_);
    Vec<Address> all;
    for (Inst* i : insts_of(f_)) {
        Address a = address(i);
        if (Vec<Inst*> to; a.at && a.leaves.size() == 2 && readers(a.sum, to) && to.size() == 1)
            all.push_back(std::move(a));
    }
    bool any = false;
    while (all.size() >= 2 && all.size() < 200) {
        i64 most = 0;
        Address first;
        Leaf row{};
        for (const Address& a : all)
            for (const Leaf& x : a.leaves) {
                const i64 n = count_if(all, [&](const Address& o) { return in_row(o, a, x); });
                if (n > most) most = n, first = a, row = x;
            }
        if (most < (row.v->op == Op::Mul ? 3 : 2)) break;
        Vec<Address> group, rest;
        const Inst* at = nullptr;
        for (const Address& a : all) {
            if (!in_row(a, first, row)) {
                rest.push_back(a);
                continue;
            }
            group.push_back(a);
            if (!at || comes_before(a.at, at)) at = a.at;
        }
        IRBuilder ib = IRBuilder(f_).before(at);
        Inst* base = plus(ib, first.base, row, first.scale);
        for (const Address& a : group) put(a, base, [&](const Leaf& x) { return x.v != row.v; });
        all = std::move(rest);
        any = true;
    }
    return any;
}

}
