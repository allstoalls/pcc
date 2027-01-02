// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

#include <optional>

namespace Ftl::Ptx {

class BranchFacts {
   public:
    BranchFacts(Function& f, const KnownBits& known) : f_(f), known_(known) {}
    bool run() {
        users_.build(f_);
        const bool useful = any_of(f_.blocks, [&](const Block* b) {
            const Inst* t = b->terminator();
            return t && t->op == Op::CondBr && tells(t->ops[0]);
        });
        if (!useful) return false;
        facts_.resize(usize(f_.next_id));
        compute_rpo(f_), compute_dominators(f_), number_dominators(f_);
        bool any = false;
        for (Block* b : f_.blocks) {
            const Inst* t = b->terminator();
            if (b->rpo < 0 || !t || t->op != Op::CondBr || b->succs[0] == b->succs[1] || !tells(t->ops[0])) continue;
            Inst* c = t->ops[0];
            for (usize k = 0; k < 2; ++k)
                if (const Block* s = b->succs[k]; s->preds.size() == 1) any |= apply(c, k == 0, s);
        }
        return any;
    }

   private:
    static constexpr usize max_facts = 64;
    struct Fact {
        bool known = false;
        i64 lo = 0, hi = 0;
        Inst* same = nullptr;
        bool single() const { return known && lo == hi; }
    };
    Function& f_;
    const KnownBits& known_;
    UseLists users_;
    Vec<Fact> facts_;
    Vec<Inst*> found_;

    bool tells(const Inst* c) const {
        const auto shared = [&](const Inst* v) {
            const auto u = users_.of(v);
            return u.end() - u.begin() > 1;
        };
        if (c->is_const()) return false;
        if (shared(c) || !is_int_compare(c->op)) return true;
        const Inst* v = c->ops[0];
        const bool made_of_others = v->op == Op::Select || v->op == Op::And || v->op == Op::Or || v->op == Op::ZExt;
        return c->ops[1]->is_const() && !v->is_const() && (shared(v) || made_of_others);
    }

    static Fact any_number(Ty t) {
        return t == Ty::I32 ? Fact{true, INT32_MIN, INT32_MAX} : Fact{true, INT64_MIN, INT64_MAX};
    }
    Fact of(const Inst* v) const {
        if (v->is_const()) return {true, signed_value(v), signed_value(v)};
        const Fact& x = facts_[v->id];
        if (x.known) return x;
        const Fact any = any_number(v->ty);
        const u64 most = known_.most(v);
        return most <= u64(any.hi) ? Fact{true, i64(known_.least(v)), i64(most)} : any;
    }
    bool is_flag(const Inst* v) const { return known_.most(v) <= 1; }

    void learn(Inst* v, i64 lo, i64 hi, Inst* same = nullptr) {
        if (v->is_const() || !integer(v->ty)) return;
        Fact& x = facts_[v->id];
        const Fact was = of(v);
        lo = max(lo, was.lo), hi = min(hi, was.hi);
        if (lo > hi || (x.known && lo == x.lo && hi == x.hi) || (lo == was.lo && hi == was.hi && !same)) return;
        if (!x.known) {
            if (found_.size() == max_facts) return;
            found_.push_back(v);
        }
        x = {true, lo, hi, same ? same : x.same};
        if (x.single()) learn_operands(v, lo);
    }
    void decide(Inst* c, bool yes) {
        if (!yes || is_flag(c)) learn(c, yes, yes);
    }

    Fact where(const Inst* c, bool yes, const Inst* v) const {
        Fact x = of(v);
        if (!is_int_compare(c->op) || c->ops[0] != v || !c->ops[1]->is_const()) return x;
        const Op op = yes ? c->op : inverted_compare(c->op);
        const i64 k = signed_value(c->ops[1]);
        const bool above_zero = k >= 0 && x.lo >= 0;
        if (op == Op::Eq) x.lo = max(x.lo, k), x.hi = min(x.hi, k);
        else if (op == Op::Ne) x.lo += x.lo == k, x.hi -= x.hi == k;
        else if (op == Op::Slt || (op == Op::Ult && k > 0)) x.hi = min(x.hi, k - (k > x.lo));
        else if (op == Op::Sle || (op == Op::Ule && k >= 0)) x.hi = min(x.hi, k);
        else if (op == Op::Sgt || (op == Op::Ugt && above_zero)) x.lo = max(x.lo, k + (k < x.hi));
        else if (op == Op::Sge || (op == Op::Uge && above_zero)) x.lo = max(x.lo, k);
        if (k >= 0 && (op == Op::Ult || op == Op::Ule)) x.lo = max(x.lo, i64{0});
        return x;
    }

    void learn_operands(const Inst* v, i64 n) {
        if (v->op == Op::Select) {
            for (usize k = 1; k < 3; ++k) {
                const Fact x = where(v->ops[0], k == 1, v->ops[k]);
                if (n < x.lo || n > x.hi) decide(v->ops[0], k == 2), learn(v->ops[3 - k], n, n);
            }
        } else if ((v->op == Op::And && n == 1) || (v->op == Op::Or && n == 0)) {
            for (Inst* o : v->ops)
                if (n == 0 || is_flag(o)) learn(o, n, n);
        } else if (v->op == Op::ZExt) {
            learn(v->ops[0], n, n);
        } else if (is_int_compare(v->op) && integer(v->ops[0]->ty)) {
            const Fact x = where(v, n, v->ops[0]);
            learn(v->ops[0], x.lo, x.hi);
        }
    }

    void learn_result(Inst* u) {
        if (!integer(u->ty)) return;
        if (u->op == Op::Select) return learn_choice(u);
        if (u->ops.empty() || u->ops.size() > 2 || has_side_effects(u->op)) return;
        if (!std::ranges::all_of(u->ops, [](const Inst* o) { return integer(o->ty); })) return;
        const Fact x = of(u->ops[0]);
        if (u->ops.size() == 1) {
            if (!x.single()) return;
            if (u->op == Op::ZExt) learn(u, i64(u32(x.lo)), i64(u32(x.lo)));
            else if (u->op == Op::Trunc) learn(u, i32(x.lo), i32(x.lo));
            else if (u->op == Op::SExt) learn(u, x.lo, x.lo);
            return;
        }
        const Fact y = of(u->ops[1]);
        i64 r = 0;
        if (x.single() && y.single()) {
            if (!fold_int_binary(u->op, x.lo, y.lo, u->ops[0]->ty == Ty::I64, r)) return;
            if (u->ty == Ty::I32) r = i32(r);
            learn(u, r, r);
        } else if (is_int_compare(u->op) && y.single()) {
            learn_compare(u, x, y.lo);
        }
    }
    void learn_choice(Inst* u) {
        const Fact c = of(u->ops[0]);
        const bool may_be_zero = c.lo <= 0 && c.hi >= 0;
        if (!c.known || (may_be_zero && !c.single())) return;
        Inst* v = u->ops[c.single() && c.lo == 0 ? 2 : 1];
        const Fact x = of(v);
        learn(u, x.lo, x.hi, x.same ? x.same : v);
    }
    void learn_compare(Inst* u, const Fact& x, i64 k) {
        const Op op = u->op;
        const bool without_sign = op == Op::Ult || op == Op::Ule || op == Op::Ugt || op == Op::Uge;
        if (without_sign && (x.lo < 0 || k < 0)) return;
        const bool below = x.hi < k, above = x.lo > k;
        const bool or_equal = op == Op::Sle || op == Op::Ule || op == Op::Sge || op == Op::Uge;
        const bool asks_not_above = op == Op::Sle || op == Op::Ule || op == Op::Sgt || op == Op::Ugt;
        const bool asks_not_below = op == Op::Sge || op == Op::Uge || op == Op::Slt || op == Op::Ult;
        if (below || above) {
            const bool r = eval_compare(op, below ? 0 : 1, below ? 1 : 0, true);
            learn(u, r, r);
        } else if ((x.hi == k && asks_not_above) || (x.lo == k && asks_not_below)) {
            learn(u, or_equal, or_equal);
        }
    }

    bool apply(Inst* c, bool yes, const Block* s) {
        decide(c, yes);
        for (usize k = 0; k < found_.size(); ++k)
            for (Inst* u : users_.of(found_[k])) {
                if (found_.size() == max_facts) break;
                learn_result(u);
            }
        bool any = false;
        for (Inst* v : found_) {
            const Fact x = exchange(facts_[v->id], {});
            Inst* with = x.single() ? IRBuilder(f_).entry_const(v->ty, x.lo) : x.same;
            if (!with) continue;
            for (Inst* u : users_.of(v)) {
                if (u->op == Op::Phi || !dominates(s, u->block)) continue;
                const bool holds_constant = u->op == Op::Select && (u->ops[1]->is_const() || u->ops[2]->is_const());
                if (holds_constant && u->ops[0] != v) continue;
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (u->ops[k] == v) set_operand(u, k, with), any = true;
            }
        }
        found_.clear();
        return any;
    }
};

static bool tests_for_zero(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (!is_int_compare(i->op) || !i->ops[1]->is_const() || i->ops[0]->is_const()) continue;
            const u64 c = u64(i->ops[1]->imm) & KnownBits::mask(i->ops[1]->ty);
            if ((i->op == Op::Ugt || i->op == Op::Ule) && c == 0) {
                i->set_op(i->op == Op::Ugt ? Op::Ne : Op::Eq), any = true;
            } else if ((i->op == Op::Uge || i->op == Op::Ult) && c == 1) {
                Inst* zero = IRBuilder(f).at_index(b, k).constant(i->ops[0]->ty, 0);
                i->set_op(i->op == Op::Uge ? Op::Ne : Op::Eq), set_operand(i, 1, zero), any = true, k = b->index_of(i);
            }
        }
    return any;
}

class AccessedPointers {
   public:
    explicit AccessedPointers(Function& f) : f_(f) {}
    bool run() {
        if (!any_inst(f_, tests_pointer)) return false;
        compute_rpo(f_), compute_dominators(f_);
        find_accesses();
        bool any = false;
        for (Block* b : f_.blocks)
            for (usize k = 0; b->rpo >= 0 && k < b->insts.size(); ++k) {
                Inst* i = b->insts[k];
                if (tests_pointer(i) && accessed_before(i->ops[0], b, k)) become_const(i, i->op == Op::Ne), any = true;
            }
        return any;
    }

   private:
    Function& f_;
    UnorderedMap<const Inst*, Vec<const Inst*>> accesses_;

    static bool tests_pointer(const Inst* i) {
        return (i->op == Op::Eq || i->op == Op::Ne) && i->ops[0]->ty == Ty::I64 && !i->ops[0]->is_const()
            && i->ops[1]->is_const(0);
    }

    bool comes_from_pointers(const Inst* v, Vec<const Inst*>& phis, bool& found) const {
        if (v->is_const()) return v->is_const(0);
        if (v->op == Op::Load) return found = v->pointer;
        if (v->op == Op::Arg) return found = f_.kernel && f_.kernel->params[usize(v->imm)].pointer;
        if (v->op == Op::Add) return comes_from_pointers(v->ops[0], phis, found);
        if (v->op != Op::Phi || phis.size() > 64) return false;
        if (contains(phis, v)) return true;
        phis.push_back(v);
        return std::ranges::all_of(v->ops, [&](const Inst* o) { return comes_from_pointers(o, phis, found); });
    }
    bool is_pointer(const Inst* v) const {
        Vec<const Inst*> phis;
        bool found = false;
        return comes_from_pointers(v, phis, found) && found;
    }

    void find_accesses() {
        const auto small = [](const Inst* v) { return v->is_const() && v->imm >= 0 && v->imm < 4096; };
        for (const Inst* i : insts_of(f_)) {
            if (i->op != Op::Load && i->op != Op::Store) continue;
            const Inst* a = i->ops[0];
            accesses_[a].push_back(i);
            while (a->op == Op::Add && (small(a->ops[1]) || is_pointer(a->ops[0])))
                a = a->ops[0], accesses_[a].push_back(i);
        }
    }
    bool accessed_before(const Inst* v, const Block* b, usize k) const {
        const auto accessed = [&](const Inst* p) {
            const auto of = accesses_.find(p);
            return of != accesses_.end() && any_of(of->second, [&](const Inst* a) {
                return a->block == b ? b->index_of(a) < k : a->block->rpo >= 0 && dominates(a->block, b);
            });
        };
        while (!accessed(v)) {
            if (v->op != Op::Add || !v->inbounds || !is_pointer(v->ops[0])) return false;
            v = v->ops[0];
        }
        return true;
    }
};

static bool accessed_pointers(Function& f) { return AccessedPointers(f).run(); }

class OrderedValues {
   public:
    explicit OrderedValues(Function& f) : f_(f), signs_(f) {}
    bool run() {
        bool any = false;
        for (Inst* i : insts_of(f_)) any |= divide_row_index(i);
        for (Inst* i : listed_insts_of(f_)) any |= wrap_neighbor(i);
        for (Block* b : f_.blocks) {
            if (b->rpo < 0) continue;
            for (Inst* i : b->insts) any |= decide(i, b);
        }
        return any;
    }

   private:
    static constexpr i64 no_limit = INT64_MAX;
    struct Sum {
        const Inst* v;
        i64 c;
    };
    Function& f_;
    Signs signs_;

    static bool is_moderate(const Inst* c) {
        return c->is_const() && signed_value(c) > -(i64{1} << 60) && signed_value(c) < i64{1} << 60;
    }
    static Sum split(const Inst* v) {
        i64 c = 0;
        for (int k = 0; k < 4 && v->op == Op::Add && v->nsw && v->ops[1]->is_const(); ++k) {
            const i64 n = signed_value(v->ops[1]);
            if (std::abs(n) >= 1 << 30) break;
            c += n, v = v->ops[0];
        }
        return {v, c};
    }

    static i64 gap_by_test(const Inst* c, bool yes, const Inst* x, const Inst* y, int depth = 0) {
        const auto is_truth = [](const Inst* v) {
            return is_int_compare(v->op) || v->op == Op::And || v->op == Op::Or;
        };
        if (c->ops.size() != 2 || depth > 4) return no_limit;
        if (c->op == (yes ? Op::And : Op::Or) && is_truth(c->ops[0]) && is_truth(c->ops[1])) {
            const i64 first = gap_by_test(c->ops[0], yes, x, y, depth + 1);
            return min(first, gap_by_test(c->ops[1], yes, x, y, depth + 1));
        }
        const bool ordered = is_signed_order(c->op);
        if (!ordered && c->op != Op::Eq && c->op != Op::Ne) return no_limit;
        Sum a = split(c->ops[0]), b = split(c->ops[1]);
        const auto is = [](const Sum& s, const Inst* v) {
            return s.v == v || (is_moderate(s.v) && is_moderate(v));
        };
        const bool straight = is(a, x) && is(b, y), turned = is(a, y) && is(b, x);
        if (!straight && !turned) return no_limit;
        if (is_moderate(a.v)) a.c += signed_value(a.v) - signed_value(straight ? x : y);
        if (is_moderate(b.v)) b.c += signed_value(b.v) - signed_value(straight ? y : x);
        if (!ordered) {
            if ((c->op == Op::Eq) != yes) return no_limit;
            return straight ? b.c - a.c : a.c - b.c;
        }
        const Op op = yes ? c->op : inverted_compare(c->op);
        if (straight && (op == Op::Slt || op == Op::Sle)) return b.c - a.c - (op == Op::Slt);
        if (turned && (op == Op::Sgt || op == Op::Sge)) return a.c - b.c - (op == Op::Sgt);
        return no_limit;
    }
    static i64 gap_on_edge(const Block* from, const Block* to, const Inst* x, const Inst* y) {
        const Inst* t = from->terminator();
        if (!t || t->op != Op::CondBr || from->succs.size() != 2 || from->succs[0] == from->succs[1]) return no_limit;
        return gap_by_test(t->ops[0], from->succs[0] == to, x, y);
    }
    static i64 gap(const Inst* x, const Inst* y, const Block* b, int depth = 0) {
        i64 best = no_limit;
        int steps = 0;
        for (const Block* d = b; d && d->idom && d->idom != d && steps < 16; d = d->idom, ++steps) {
            if (d->preds.size() == 1) {
                best = min(best, gap_on_edge(d->preds[0], d, x, y));
                continue;
            }
            const bool made_here = (x->op == Op::Phi && x->block == d) || (y->op == Op::Phi && y->block == d);
            if (made_here) return min(best, gap_on_all_ways(x, y, d, depth));
        }
        return best;
    }
    static i64 gap_on_all_ways(const Inst* x, const Inst* y, const Block* d, int depth) {
        i64 worst = INT64_MIN;
        for (usize k = 0; k < d->preds.size(); ++k) {
            const Block* from = d->preds[k];
            const auto on_edge = [&](const Inst* v) { return v->op == Op::Phi && v->block == d ? v->ops[k] : v; };
            const Sum p = split(on_edge(x)), q = split(on_edge(y));
            i64 g = no_limit;
            if (p.v == q.v) g = 0;
            else if (is_moderate(p.v) && is_moderate(q.v)) g = signed_value(p.v) - signed_value(q.v);
            if (g == no_limit) g = gap_on_edge(from, d, p.v, q.v);
            if (g == no_limit && depth < 3 && !is_back_edge(d, from)) g = gap(p.v, q.v, from, depth + 1);
            if (g == no_limit) return no_limit;
            worst = max(worst, g + p.c - q.c);
        }
        return worst;
    }
    static bool is_less(const Inst* x, const Inst* y, const Block* b) { return gap(x, y, b) <= -1; }

    bool divide_row_index(Inst* i) {
        if (!is_div(i->op) || i->ty != Ty::I32 || i->ops[1]->is_const() || i->block->rpo < 0) return false;
        const Block* b = i->block;
        const Inst *n = i->ops[0], *w = i->ops[1];
        if (n->op != Op::Add || !n->nsw || !signs_.positive(w, b)) return false;
        for (usize s = 0; s < 2; ++s) {
            const Inst* p = n->ops[s];
            Inst* x = n->ops[1 - s];
            if (p->op != Op::Mul || !p->nsw || (p->ops[0] != w && p->ops[1] != w)) continue;
            Inst* y = p->ops[p->ops[0] == w];
            if (x->is_const() || !signs_.positive(x, b) || !signs_.positive(y, b) || !is_less(x, w, b)) continue;
            set_form(i, Op::Copy, {i->op == Op::SDiv || i->op == Op::UDiv ? y : x});
            i->nsw = false;
            return true;
        }
        return false;
    }

    struct Neighbor {
        Inst* x = nullptr;
        i64 c = 0;
        int whole = 0;
    };
    static bool take_apart(Inst* v, const Inst* n, const Block* b, Neighbor& sum, int depth = 0) {
        if (v->is_const()) return sum.c += signed_value(v), true;
        if (v == n) return ++sum.whole <= 1;
        const bool remainder = (v->op == Op::SRem || v->op == Op::URem) && v->ops[1] == n;
        if (remainder || is_less(v, n, b)) return !exchange(sum.x, v);
        if (!v->nsw || depth >= 4) return false;
        if (v->op == Op::Add)
            return take_apart(v->ops[0], n, b, sum, depth + 1) && take_apart(v->ops[1], n, b, sum, depth + 1);
        if (v->op != Op::Sub || !v->ops[1]->is_const()) return false;
        sum.c -= signed_value(v->ops[1]);
        return take_apart(v->ops[0], n, b, sum, depth + 1);
    }
    bool wrap_neighbor(Inst* i) {
        if ((i->op != Op::SRem && i->op != Op::URem) || i->ty != Ty::I32 || i->ops[1]->is_const()) return false;
        const Block* b = i->block;
        if (b->rpo < 0) return false;
        Inst* n = i->ops[1];
        Neighbor sum;
        if (!take_apart(i->ops[0], n, b, sum) || !sum.x || sum.c > 1 || sum.c < -sum.whole) return false;
        Inst* x = sum.x;
        if (!signs_.positive(n, b) || !signs_.positive(x, b)) return false;
        i->nsw = false;
        if (!sum.c) {
            set_form(i, Op::Copy, {x});
            return true;
        }
        IRBuilder ib = IRBuilder(f_).before(i);
        Inst* s = i->ops[0];
        if (sum.c > 0 && sum.whole) s = ib.make(Op::Add, Ty::I32, {x, ib.constant(Ty::I32, 1)});
        Inst* d = nullptr;
        if (sum.c > 0) d = ib.make(Op::Sub, Ty::I32, {s, n});
        else d = ib.make(Op::Add, Ty::I32, {x, ib.constant(Ty::I32, -1)});
        set_form(i, Op::Select, {ib.cmp(Op::Ult, d, s), d, s});
        return true;
    }

    bool decide(Inst* i, const Block* b) {
        if (!is_int_compare(i->op)) return false;
        const Inst *x = i->ops[0], *y = i->ops[1];
        if ((i->op == Op::Eq || i->op == Op::Ne) && x->ty == Ty::I32 && y->is_const(0) && !x->is_const()) {
            if (!signs_.nonzero(x, b)) return false;
            become_const(i, i->op == Op::Ne);
            return true;
        }
        if (!is_signed_order(i->op) || !integer(x->ty)) return false;
        return y->is_const() ? decide_by_sign(i, b) : decide_by_distance(i, b);
    }
    bool decide_by_sign(Inst* i, const Block* b) {
        const Inst* x = i->ops[0];
        const i64 c = signed_value(i->ops[1]);
        if (x->is_const()) return false;
        const bool holds = i->op == Op::Sgt || i->op == Op::Sge, or_zero = i->op == Op::Slt || i->op == Op::Sge;
        const bool asks_for_one = x->ty == Ty::I32 && c == or_zero;
        const bool above = asks_for_one && signs_.positive(x, b) && signs_.nonzero(x, b);
        if (!above && ((or_zero ? c > 0 : c >= 0) || !signs_.positive(x, b))) return false;
        become_const(i, holds);
        return true;
    }
    bool decide_by_distance(Inst* i, const Block* b) {
        const Sum l = split(i->ops[0]), r = split(i->ops[1]);
        if (l.v == r.v || l.v->is_const()) return false;
        i64 up = gap(l.v, r.v, b), down = gap(r.v, l.v, b);
        const auto remainder = [&](const Inst* v, const Inst* w) {
            return (v->op == Op::SRem || v->op == Op::URem) && v->ops[1] == w && signs_.positive(w, b);
        };
        if (remainder(l.v, r.v)) up = min(up, i64{-1});
        if (remainder(r.v, l.v)) down = min(down, i64{-1});
        const bool less = i->op == Op::Slt || i->op == Op::Sge, holds = i->op == Op::Slt || i->op == Op::Sle;
        const i64 need = r.c - l.c - (less ? 1 : 0);
        if (up != no_limit && up <= need) become_const(i, holds);
        else if (down != no_limit && -down > need) become_const(i, !holds);
        else return false;
        return true;
    }
};

static bool tests_after_tests(Function& f) {
    compute_rpo(f);
    return OrderedValues(f).run();
}

static bool turned_truth(Function& f, Inst* i) {
    const bool test = i->op == Op::Eq || i->op == Op::Ne;
    if (i->op != Op::Select && i->op != Op::Xor && !test) return false;
    Inst *c = i->ops[0], *other = i->ops[1];
    const auto turn_test = [&] { i->set_op(i->op == Op::Eq ? Op::Ne : Op::Eq); };
    if (test && is_compare(c->op) && other->op == Op::Xor && other->ty == Ty::I32 && !other->ops[1]->is_const()
        && is_boolean(other->ops[0]) && is_boolean(other->ops[1])) {
        Inst* same = IRBuilder(f).before(i).cmp(Op::Eq, other->ops[0], other->ops[1]);
        turn_test(), set_operand(i, 1, same);
        return true;
    }
    if (test && is_int_compare(c->op) && other->is_const(1)) {
        set_form(i, i->op == Op::Eq ? c->op : inverted_compare(c->op), {c->ops[0], c->ops[1]});
        return true;
    }
    if (c->op != Op::Xor || c->ty != Ty::I32 || !c->ops[1]->is_const(1)) return false;
    if (!is_boolean(c->ops[0]) || c->ops[0]->is_const()) return false;
    if (i->op == Op::Select) set_operands(i, {c->ops[0], i->ops[2], other});
    else if (i->op == Op::Xor && other->is_const(1)) set_form(i, Op::Copy, {c->ops[0]});
    else if (test && (other->is_const(0) || is_boolean(other))) turn_test(), set_operand(i, 0, c->ops[0]);
    else return false;
    return true;
}

static bool turned_truths(Function& f) {
    bool any = false;
    for (Inst* i : listed_insts_of(f)) any |= turned_truth(f, i);
    return any;
}

static Op opposite_test(Op op) {
    if (is_int_compare(op)) return inverted_compare(op);
    return op == Op::FEq ? Op::FNe : op == Op::FNe ? Op::FEq : Op::Copy;
}

static bool one_test_of_two(Function& f) {
    compute_rpo(f), compute_dominators(f);
    Vec<Block*> order = f.blocks;
    stable_sort(order, {}, &Block::rpo);
    const auto key = [](const Inst* c) {
        const Inst* y = c->ops[1];
        return (u64(c->ops[0]->id) * 0x9E3779B97F4A7C15ull) ^ (y->is_const() ? u64(y->imm) * 31 + 7 : u64(y->id) << 24);
    };
    UnorderedMap<u64, Vec<Inst*>> tests;
    UnorderedMap<const Inst*, Inst*> opposites;
    for (Block* b : order)
        for (Inst* i : b->insts) {
            if (b->rpo < 0) continue;
            const Op turned = opposite_test(i->op);
            if (turned == Op::Copy || i->ops[0]->is_const()) continue;
            Vec<Inst*>& alike = tests[key(i)];
            const auto t = find_if(alike, [&](const Inst* o) {
                return o->op == turned && o->ops[0] == i->ops[0] && same_value(o->ops[1], i->ops[1])
                    && (o->block == b || dominates(o->block, b));
            });
            if (t != alike.end()) opposites[i] = *t;
            else alike.push_back(i);
        }
    if (opposites.empty()) return false;
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Select) continue;
        const auto p = opposites.find(i->ops[0]);
        if (p != opposites.end()) set_operands(i, {p->second, i->ops[2], i->ops[1]}), any = true;
    }
    return any;
}

class RepeatedTests {
   public:
    explicit RepeatedTests(Function& f) : f_(f) {}
    bool join() {
        bool any = decide_nested_switches();
        for (usize at = 0; at < f_.blocks.size(); ++at) {
            Block* j = f_.blocks[at];
            if (!is_meeting(j)) continue;
            if (!fresh_) compute_rpo(f_), compute_dominators(f_), fresh_ = true;
            if (!find_ways(j) || !join_at(j)) continue;
            any = true, fresh_ = false, at = usize(-1);
        }
        if (any) simplify_cfg(f_);
        return any;
    }

   private:
    struct Read {
        Inst* by;
        usize operand, side;
    };
    Function& f_;
    bool fresh_ = false;
    Vec<usize> way_;

    static bool parts(const Block* b) {
        const Inst* t = b->terminator();
        if (!t || (t->op != Op::CondBr && t->op != Op::Switch) || t->ops[0]->is_const() || b->succs.size() < 2)
            return false;
        return std::ranges::all_of(b->succs, [&](const Block* s) { return std::ranges::count(b->succs, s) == 1; });
    }
    static bool is_meeting(const Block* j) {
        if (j->preds.size() < 2 || !parts(j)) return false;
        const Inst* t = j->terminator();
        return t->ops[0]->block != j
            && std::ranges::all_of(j->insts, [&](const Inst* i) { return i == t || i->op == Op::Phi; });
    }

    i64 same_way(const Inst* d, const Inst* t, usize k) const {
        if (d->op != t->op || d->ops[0] != t->ops[0]) return -1;
        if (d->op == Op::CondBr) return i64(k);
        const u64 last = t->ops[0]->ty == Ty::I64 ? ~0ull : 0xFFFFFFFFull;
        Vec<u64> bounds{0};
        for (const Inst* x : {d, t})
            for (auto [c, end] = switch_cases(f_, x); c != end; ++c) {
                bounds.push_back(c->lo);
                if (c->hi != last) bounds.push_back(c->hi + 1);
            }
        i64 way = -1;
        for (const u64 v : bounds) {
            if (switch_succ(f_, d, i64(v)) != k) continue;
            const i64 w = switch_succ(f_, t, i64(v));
            if (way >= 0 && w != way) return -1;
            way = w;
        }
        return way;
    }

    bool decide_nested_switches() {
        bool any = false;
        for (const Block* b : f_.blocks) {
            Inst* t = b->terminator();
            const Block* d = b->preds.size() == 1 ? b->preds[0] : nullptr;
            if (!d || !t || t->op != Op::Switch || t->ops[0]->is_const() || b->succs.size() < 2 || !parts(d)) continue;
            const i64 way = same_way(d->terminator(), t, usize(find(d->succs, b) - d->succs.begin()));
            if (way < 0) continue;
            set_operand(t, 0, IRBuilder(f_).entry_const(t->ops[0]->ty, switch_value(f_, t, u32(way)))), any = true;
        }
        return any;
    }

    bool find_ways(const Block* j) {
        const Block* d = j->idom;
        if (j->rpo < 0 || !d || !parts(d)) return false;
        if (any_of(j->succs, [&](const Block* s) { return s->rpo <= j->rpo; })) return false;
        way_.clear();
        for (const Block* p : j->preds) {
            if (p->rpo < 0 || p->rpo >= j->rpo || std::ranges::count(p->succs, j) != 1) return false;
            i64 w = -1;
            for (usize k = 0; k < d->succs.size(); ++k) {
                const Block* s = d->succs[k];
                if (p == d ? s == j : s->preds.size() == 1 && dominates(s, p))
                    w = same_way(d->terminator(), j->terminator(), k);
            }
            if (w < 0) return false;
            way_.push_back(usize(w));
        }
        return j->preds.size() != 2 || !std::ranges::all_of(j->preds, [&](const Block* p) {
            return p != d && p->idom == d && any_of(p->insts, [](const Inst* i) { return i->op == Op::Load; });
        });
    }

    bool join_at(Block* j) {
        const usize sides = j->succs.size();
        const Vec<Block*> after(j->succs.begin(), j->succs.end());
        Vec<Block*> meeting;
        for (Block* c : j->dom_children())
            if (c->idom == j && !(c->preds.size() == 1 && c->preds[0] == j)) meeting.push_back(c);
        if (meeting.size() > 1) return false;
        const auto side_of = [&](const Block* from, const Block* to) {
            for (usize k = 0; k < sides; ++k)
                if (from == j ? after[k] == to : after[k]->preds.size() == 1 && dominates(after[k], from)) return k;
            return sides;
        };
        const Vec<Read> reads = reads_of_phis(j, side_of);
        Vec<usize> from;
        if (!meeting.empty())
            for (const Block* p : meeting[0]->preds) from.push_back(side_of(p, meeting[0]));
        Vec<Block*> copies;
        for (usize k = 0; k < sides; ++k) {
            Block* c = copies.emplace_back(f_.new_block());
            for (usize e = 0; e < way_.size(); ++e)
                if (way_[e] == k) c->preds.push_back(j->preds[e]), j->preds[e]->succs.replace(j, c);
        }
        UnorderedMap<const Inst*, Vec<Inst*>> values;
        for (const Inst* p : j->phis()) {
            Vec<Inst*>& v = values[p];
            for (usize k = 0; k < sides; ++k) {
                v.push_back(IRBuilder(f_, copies[k]).make(Op::Phi, p->ty));
                for (usize e = 0; e < way_.size(); ++e)
                    if (way_[e] == k) add_operand(v[k], p->ops[e]);
            }
            if (none_of(reads, [&](const Read& r) { return r.side == sides && r.by->ops[r.operand] == p; })) continue;
            v.push_back(IRBuilder(f_).at_index(meeting[0], 0).make(Op::Phi, p->ty));
            for (const usize k : from) add_operand(v[sides], v[k]);
        }
        for (const Read& r : reads) set_operand(r.by, r.operand, values[r.by->ops[r.operand]][r.side]);
        for (usize k = 0; k < sides; ++k) lead_to_side(j, copies[k], after[k]);
        j->preds.clear(), j->succs.clear();
        f_.cfg_changed();
        remove_unreachable(f_);
        return true;
    }
    template <class SideOf>
    Vec<Read> reads_of_phis(const Block* j, const SideOf& side_of) const {
        Vec<Read> reads;
        if (j->insts[0]->op != Op::Phi) return reads;
        for (Block* b : f_.blocks) {
            if (b->rpo < 0 || b == j) continue;
            for (Inst* i : b->insts) {
                if (b->rpo < j->rpo && i->op != Op::Phi) break;
                for (usize k = 0; k < i->ops.size(); ++k) {
                    if (i->ops[k]->op != Op::Phi || i->ops[k]->block != j) continue;
                    reads.push_back({i, k, side_of(i->op == Op::Phi ? b->preds[k] : b, b)});
                }
            }
        }
        return reads;
    }
    void lead_to_side(Block* j, Block* copy, Block* after) {
        IRBuilder(f_, copy).make(Op::Br, Ty::None);
        copy->succs.push_back(after);
        after->preds.replace(j, copy);
        const Vec<Block*> ways(copy->preds.begin(), copy->preds.end());
        if (after->preds.size() == 1 || any_of(ways, [&](const Block* p) { return contains(p->succs, after); })) return;
        const usize edge = pred_index(after, copy);
        for (usize e = 0; e < ways.size(); ++e) {
            for (Inst* p : after->phis()) {
                Inst* v = p->ops[edge];
                add_operand(p, v->block == copy ? v->ops[e] : v);
            }
            after->preds.push_back(ways[e]), ways[e]->succs.replace(copy, after);
        }
        copy->preds.clear();
    }
};

static bool join_repeated_tests(Function& f) { return RepeatedTests(f).join(); }

static bool is_condition(const Inst* v, int levels) {
    if (is_compare(v->op)) return true;
    return (v->op == Op::And || v->op == Op::Or) && levels > 0 && is_condition(v->ops[0], levels - 1)
        && is_condition(v->ops[1], levels - 1);
}

static bool join_choices(Function& f) {
    bool any = false;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* s = b->insts[k];
            if (s->op != Op::Select) continue;
            for (usize arm = 1; arm <= 2; ++arm) {
                const Inst* in = s->ops[arm];
                Inst* other = s->ops[3 - arm];
                if (in->op != Op::Select || in->block != b || !used_once(uses, in)) continue;
                if (!same_value(in->ops[3 - arm], other)) continue;
                if (!is_condition(s->ops[0], 4) || !is_condition(in->ops[0], 4)) continue;
                const Op join = arm == 2 ? Op::Or : Op::And;
                Inst* p = IRBuilder(f).at_index(b, k).make(join, Ty::I32, {s->ops[0], in->ops[0]});
                set_operands(s, {p, arm == 1 ? in->ops[1] : other, arm == 1 ? other : in->ops[2]});
                ++k, any = true;
                break;
            }
        }
    return any;
}

static bool sums_in_tests(Function& f) {
    bool any = false;
    Vec<u32> uses;
    for (Inst* i : listed_insts_of(f)) {
        if (!is_int_compare(i->op) || !i->ops[1]->is_const()) continue;
        const Inst* sum = i->ops[0];
        if (sum->op != Op::Add || !sum->ops[1]->is_const() || sum->ops[0]->is_const()) continue;
        const bool order = is_signed_order(i->op);
        if (order ? !sum->nsw : i->op != Op::Eq && i->op != Op::Ne) continue;
        i64 k = 0;
        if (__builtin_sub_overflow(i->ops[1]->imm, sum->ops[1]->imm, &k)) continue;
        if (wrap_to(sum->ty, k) != k) {
            if (order) continue;
            k = wrap_to(sum->ty, k);
        }
        if (uses.empty()) count_operand_uses(f, uses);
        if (!used_once(uses, sum)) continue;
        Inst* c = IRBuilder(f).before(i).constant(sum->ty, k);
        set_operands(i, {sum->ops[0], c}), any = true;
    }
    return any;
}

class TruthChains {
   public:
    explicit TruthChains(Function& f) : f_(f), inner_(usize(f.next_id), 0) {}
    bool join() {
        count_operand_uses(f_, uses_);
        const Vec<Inst*> all = listed_insts_of(f_);
        for (const Inst* i : all)
            if (joins(i))
                for (const Inst* o : i->ops)
                    if (o->op == i->op && o->block == i->block && used_once(uses_, o)) inner_[o->id] = 1;
        bool any = false;
        for (Inst* i : all)
            if (joins(i) && !inner_[i->id]) any |= join_chain(i);
        return any;
    }

   private:
    static constexpr usize longest = 64;
    Function& f_;
    Vec<u32> uses_;
    Vec<u8> inner_;
    std::optional<KnownBits> known_;

    static bool joins(const Inst* i) { return (i->op == Op::And || i->op == Op::Or) && i->ty == Ty::I32; }

    bool join_chain(Inst* i) {
        const bool both = i->op == Op::And;
        Vec<Inst*> work{i}, tests, rest;
        while (!work.empty() && tests.size() + rest.size() < longest) {
            const Inst* v = take_back(work);
            for (Inst* o : v->ops)
                if (o->op == i->op && usize(o->id) < inner_.size() && inner_[o->id]) work.push_back(o);
                else (is_compare(o->op) && used_once(uses_, o) ? tests : rest).push_back(o);
        }
        if (!work.empty() || tests.empty() || tests.size() + rest.size() < 2) return false;
        IRBuilder ib = IRBuilder(f_).before(i);
        const bool changed = Cuda::arch.sm >= 100 && test_extremes(ib, tests, both);
        const bool chosen = !rest.empty() && are_flags(rest);
        if (!changed && !chosen) return false;
        const auto joined = [&](const Vec<Inst*>& v) {
            Inst* r = v[0];
            for (usize n = 1; n < v.size(); ++n) r = ib.make(i->op, Ty::I32, {r, v[n]});
            return r;
        };
        Inst* t = joined(tests);
        if (chosen) {
            Inst* v = joined(rest);
            Inst* end = ib.constant(Ty::I32, both ? 0 : 1);
            set_form(i, Op::Select, {t, both ? v : end, both ? end : v});
        } else if (rest.empty()) {
            set_form(i, Op::Copy, {t});
        } else {
            set_operands(i, {t, joined(rest)});
        }
        return true;
    }
    bool are_flags(const Vec<Inst*>& v) {
        if (!known_) known_.emplace(f_);
        return std::ranges::all_of(v, [&](const Inst* x) {
            return (known_->of(x).zero & 0xFFFFFFFEu) == 0xFFFFFFFEu && !is_condition(x, 6);
        });
    }

    static bool test_extremes(IRBuilder& ib, Vec<Inst*>& tests, bool both) {
        bool changed = false;
        for (usize k = 0; k < tests.size(); ++k) {
            const Op op = tests[k]->op;
            Inst* bound = tests[k]->ops[1];
            if (!is_int_compare(op) || op == Op::Eq || op == Op::Ne || !bound->is_const()) continue;
            const auto alike = [&](const Inst* t) {
                return t->op == op && t->ops[1]->is_const(bound->imm) && t->ops[0]->ty == Ty::I32
                    && t->ops[1]->ty == bound->ty;
            };
            Vec<Inst*> numbers;
            for (const Inst* t : tests)
                if (alike(t)) numbers.push_back(t->ops[0]);
            if (numbers.size() < 3) continue;
            const bool above = op == Op::Sgt || op == Op::Sge || op == Op::Ugt || op == Op::Uge;
            const bool smallest = above == both;
            const Op less = is_signed_order(op) ? smallest ? Op::Slt : Op::Sgt : smallest ? Op::Ult : Op::Ugt;
            Inst* m = numbers[0];
            for (usize n = 1; n < numbers.size(); ++n)
                m = ib.make(Op::Select, Ty::I32, {ib.cmp(less, m, numbers[n]), m, numbers[n]});
            Inst* one = ib.cmp(op, m, bound);
            erase_if(tests, alike);
            tests.push_back(one), changed = true, k = usize(-1);
            if (none_of(tests, [&](const Inst* t) { return t != one && is_int_compare(t->op); })) break;
        }
        return changed;
    }
};

static bool truth_chains(Function& f) { return TruthChains(f).join(); }

static bool join_at_once(Function& f) {
    constexpr usize most_ways = 4, most_phis = 4;
    bool any = false;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    for (Block* b : f.blocks) {
        const usize n = b->count_leading(Op::Phi);
        if (!n || n > most_phis || b->insts.size() != n + 1 || b->insts[n]->op != Op::Br) continue;
        if (b->preds.size() < 2 || b->preds.size() > most_ways) continue;
        Block* j = b->succs[0];
        if (j == b || !j->count_leading(Op::Phi) || j->preds.size() > most_ways) continue;
        const usize k = pred_index(j, b);
        const bool one_edge_each = k != SIZE_MAX && std::ranges::all_of(b->preds, [&](const Block* p) {
            return !contains(j->preds, p) && std::ranges::count(b->preds, p) == 1;
        });
        if (!one_edge_each) continue;
        const bool read_there_only = std::ranges::all_of(b->insts, [&](const Inst* v) {
            const auto reads = [&](const Inst* p) { return p->op == Op::Phi && p->ops[k] == v; };
            return v->op != Op::Phi || uses[v->id] == u32(count_if(j->insts, reads));
        });
        if (!read_there_only) continue;
        for (Inst* p : j->phis()) {
            Inst* v = p->ops[k];
            const bool own = v->op == Op::Phi && v->block == b;
            if (own) set_operand(p, k, v->ops[0]);
            for (usize i = 1; i < b->preds.size(); ++i) add_operand(p, own ? v->ops[i] : v);
        }
        const Vec<Block*> from(b->preds.begin(), b->preds.end());
        for (usize i = 0; i < from.size(); ++i) {
            from[i]->succs.replace(b, j);
            if (i) j->preds.push_back(from[i]);
            else j->preds.set(k, from[i]);
        }
        b->preds.clear(), b->succs.clear(), any = true;
    }
    if (any) remove_unreachable(f);
    return any;
}

}
