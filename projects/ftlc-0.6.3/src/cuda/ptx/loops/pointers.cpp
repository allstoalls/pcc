// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool is_scaling(const Inst* v) { return v->op == Op::Mul || v->op == Op::Shl; }

class PointerWalker {
   public:
    explicit PointerWalker(Function& f) : f_(f) {}
    bool run() {
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_), compute_loop_depth(f_);
        bool any = false;
        const Vec<Block*> blocks = f_.blocks;
        for (Block* h : blocks)
            if (loop_.find(h) && find_ways()) any |= walk();
        return any;
    }

   private:
    struct Way {
        Inst *j, *base;
        i64 by;
        Vec<Inst*> at;
        bool always, narrow;
    };
    static constexpr isize long_round = 8;
    static constexpr usize most_ways = 6;
    Function& f_;
    SimpleLoop loop_;
    Vec<Way> ways_;

    static Inst* step_of(const Inst* j, const Inst* next) { return next->ops[next->ops[0] == j]; }

    bool find_ways() {
        ways_.clear();
        loop_.find_body(f_);
        const Block* h = loop_.h;
        const auto accesses = count_if(h->insts, [](const Inst* i) { return i->op == Op::Load || i->op == Op::Store; });
        const bool narrow_too = f_.kernel && h->loop_depth == 1 && loop_.body.size() == 1 && accesses >= long_round;
        for (const Block* b : loop_.body)
            for (Inst* i : b->insts)
                if (i->op == Op::Add && i->ty == Ty::I64 && !add_way(i, 0, narrow_too)) add_way(i, 1, narrow_too);
        Vec<const Inst*> read;
        for (const Way& w : ways_)
            if (w.narrow && !only_addresses(w)) read.push_back(w.j);
        erase_if(ways_, [&](const Way& w) { return w.narrow && contains(read, w.j); });
        return !ways_.empty() && ways_.size() <= most_ways && any_of(ways_, &Way::always);
    }
    bool add_way(Inst* i, usize k, bool narrow_too) {
        const Inst* t = i->ops[k];
        Inst* base = i->ops[1 - k];
        if (base->is_const() || loop_.inside(base)) return false;
        const i64 by = constant_factor(t, 6);
        if (!by) return false;
        Inst* j = t->ops[0];
        const bool narrow = narrow_too && base->op == Op::Arg && j->op == Op::SExt && j->ops[0]->ty == Ty::I32;
        if (narrow) j = j->ops[0];
        if (!loop_.is_phi(j)) return false;
        const Inst* n = loop_.next(j);
        if (n->op != Op::Add || (n->ops[0] != j && n->ops[1] != j) || loop_.inside(step_of(j, n))) return false;
        if (narrow && (!n->nsw || !n->ops[1]->is_const())) return false;
        auto w = find_if(ways_, [&](const Way& x) { return x.j == j && x.base == base && x.by == by; });
        if (w == ways_.end()) w = ways_.insert(ways_.end(), {j, base, by, {}, false, narrow});
        w->at.push_back(i), w->always |= dominates(i->block, loop_.latch);
        return true;
    }
    bool only_addresses(const Way& w) const {
        const Inst* next = loop_.next(w.j);
        const auto extended = [&](const Inst* v) { return v->op == Op::SExt && v->ops[0] == w.j; };
        const auto fits = [&](const Inst* user, const Inst* v) {
            if (v == w.j) return user == next || user->op == Op::SExt;
            if (extended(v)) return is_scaling(user) && user->ops[1]->is_const();
            if (!is_scaling(v) || !extended(v->ops[0])) return true;
            return any_of(ways_, [&](const Way& x) { return x.j == w.j && contains(x.at, user); });
        };
        return std::ranges::all_of(loop_.h->insts, [&](const Inst* i) {
            return std::ranges::all_of(i->ops, [&](const Inst* o) { return fits(i, o); });
        });
    }

    bool walk() {
        bool any = false;
        for (const Way& w : ways_) {
            const auto alike = count_if(ways_, [&](const Way& x) { return x.j == w.j && x.by == w.by; });
            if (!w.narrow && ways_.size() > 1 && alike < 2) continue;
            if (ways_.size() > 1 && !step_of(w.j, loop_.next(w.j))->is_const()) continue;
            add_pointer(w), any = true;
        }
        return any;
    }
    void add_pointer(const Way& w) {
        IRBuilder ib = IRBuilder(f_).before_terminator(loop_.pre);
        const auto scaled = [&](Inst* v) {
            if (w.narrow) v = ib.make(Op::SExt, Ty::I64, {v});
            return ib.make(Op::Mul, Ty::I64, {v, ib.constant(Ty::I64, w.by)});
        };
        Inst *from = loop_.start(w.j), *start = w.base;
        if (!from->is_const(0)) start = ib.make(Op::Add, Ty::I64, {w.base, scaled(from)});
        Inst* step = scaled(step_of(w.j, loop_.next(w.j)));
        Inst* q = f_.new_inst(Op::Phi, Ty::I64);
        Inst* next = IRBuilder(f_).before_terminator(loop_.latch).make(Op::Add, Ty::I64, {q, step});
        if (loop_.back == 0) set_operands(q, {next, start});
        else set_operands(q, {start, next});
        loop_.h->insert_at(loop_.h->count_leading(Op::Phi), q);
        for (Inst* i : w.at) set_form(i, Op::Copy, {q});
    }
};

static bool walk_pointers(Function& f) { return PointerWalker(f).run(); }

class CopyWalker {
   public:
    explicit CopyWalker(Function& f) : f_(f) {}
    bool run() {
        Vec<Inst*> counters = counters_of_copies();
        if (counters.empty()) return false;
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_), compute_loop_depth(f_);
        erase_if(counters, [](const Inst* p) { return p->block->rpo < 0 || p->block->loop_depth < 2; });
        if (counters.empty()) return false;
        uses_.build(f_);
        bool any = false;
        Vec<const Inst*> seen;
        for (Inst* counter : counters) {
            if (contains(seen, counter)) continue;
            const bool fits = find_web(counter);
            seen.insert(seen.end(), web_.begin(), web_.end());
            if (!fits || ways_.empty() || ways_.size() > most_ways) continue;
            if (std::ranges::count(web_, Op::Phi, &Inst::op) < 2) continue;
            if (!std::ranges::all_of(ways_, [&](const Way& w) { return base_known_at_starts(w); })) continue;
            for (const Way& w : ways_) walk(w);
            any = true;
        }
        return any;
    }

   private:
    struct Way {
        Inst* base;
        i64 by;
        Vec<Inst*> at;
    };
    static constexpr i64 many_copies = 8;
    static constexpr usize most_ways = 3, largest_web = 32;
    Function& f_;
    UseLists uses_;
    Vec<Inst*> web_;
    Vec<Way> ways_;

    Vec<Inst*> counters_of_copies() const {
        Vec<Inst*> counters;
        for (const Block* h : f_.blocks)
            for (Inst* p : h->phis()) {
                const bool by_many = p->ty == Ty::I32 && any_of(p->ops, [&](const Inst* n) {
                    return n->op == Op::Add && n->ops[0] == p && n->ops[1]->is_const()
                        && i32(n->ops[1]->imm) >= many_copies;
                });
                if (by_many) counters.push_back(p);
            }
        return counters;
    }

    static bool counts(const Inst* v) {
        return v->ty == Ty::I32 && (v->op == Op::Phi || (v->op == Op::Add && v->ops[1]->is_const()));
    }
    void add_to_web(Inst* v) {
        if (!contains(web_, v)) web_.push_back(v);
    }
    bool find_web(Inst* counter) {
        web_.assign(1, counter), ways_.clear();
        for (usize k = 0; k < web_.size(); ++k) {
            const Inst* v = web_[k];
            bool good = web_.size() <= largest_web && (v->op == Op::Phi || v->nsw);
            for (Inst* o : v->ops)
                if (counts(o)) add_to_web(o);
            for (Inst* u : uses_.of(v)) {
                if (counts(u)) {
                    add_to_web(u);
                    continue;
                }
                if (is_int_compare(u->op)) continue;
                good &= u->op == Op::SExt;
                if (!good) break;
                for (const Inst* e : uses_.of(u)) good &= add_addresses(e);
            }
            if (!good) return false;
        }
        return true;
    }
    bool add_addresses(const Inst* e) {
        const i64 by = constant_factor(e, 6);
        if (!by) return false;
        for (Inst* a : uses_.of(e)) {
            const bool sum = a->op == Op::Add && a->ty == Ty::I64 && a->ops[0] != a->ops[1];
            Inst* base = sum ? a->ops[a->ops[0] == e] : nullptr;
            if (!base || base->is_const()) return false;
            const auto variable = [](const Inst* v) { return v->op == Op::GlobalAddr; };
            if (variable(base) || (base->op == Op::Add && any_of(base->ops, variable))) return false;
            auto w = find_if(ways_, [&](const Way& x) { return x.base == base && x.by == by; });
            if (w == ways_.end()) w = ways_.insert(ways_.end(), {base, by, {}});
            w->at.push_back(a);
        }
        return true;
    }

    bool base_known_at_starts(const Way& w) const {
        const Block* made = w.base->block;
        if (!made) return true;
        for (const Inst* v : web_)
            for (usize k = 0; k < v->ops.size(); ++k) {
                if (contains(web_, v->ops[k]) || (v->op == Op::Add && k == 1)) continue;
                const bool known = v->op == Op::Phi ? dominates(made, v->block->preds[k])
                                                    : made != v->block && dominates(made, v->block);
                if (!known) return false;
            }
        return true;
    }

    void walk(const Way& w) {
        Vec<Inst*> pointers;
        for (const Inst* v : web_) {
            Inst* q = f_.new_inst(v->op, Ty::I64);
            v->block->insert_at(v->op == Op::Phi ? 0 : v->block->index_of(v) + 1, q);
            pointers.push_back(q);
        }
        const auto pointer_of = [&](const Inst* v) { return pointers[usize(find(web_, v) - web_.begin())]; };
        const auto pointer_at = [&](IRBuilder ib, Inst* v) {
            if (contains(web_, v)) return pointer_of(v);
            if (v->is_const(0)) return w.base;
            Inst* wide = ib.make(Op::SExt, Ty::I64, {v});
            Inst* offset = ib.make(Op::Mul, Ty::I64, {wide, ib.entry_const(Ty::I64, w.by)});
            return ib.make(Op::Add, Ty::I64, {w.base, offset});
        };
        for (usize i = 0; i < web_.size(); ++i) {
            const Inst* v = web_[i];
            Inst* q = pointers[i];
            if (v->op == Op::Add) {
                Inst* from = pointer_at(IRBuilder(f_).before(q), v->ops[0]);
                set_operands(q, {from, IRBuilder(f_).entry_const(Ty::I64, i64{i32(v->ops[1]->imm)} * w.by)});
                continue;
            }
            for (usize k = 0; k < v->ops.size(); ++k)
                add_operand(q, pointer_at(IRBuilder(f_).before_terminator(v->block->preds[k]), v->ops[k]));
        }
        for (Inst* a : w.at) {
            const Inst* scaled = a->ops[a->ops[0] == w.base];
            set_form(a, Op::Copy, {pointer_of(scaled->ops[0]->ops[0])});
        }
    }
};

static bool walk_through_copies(Function& f) { return CopyWalker(f).run(); }

class TableCounters {
   public:
    TableCounters(const Module& m, Function& f) : m_(m), f_(f) {}
    bool scale() {
        if (Cuda::arch.sm < 100) return false;
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        bool any = false;
        for (const Inst* i : listed_insts_of(f_))
            if (i->op == Op::Load) any |= scale_index(i->ops[0]);
        return any;
    }

   private:
    struct Scaled {
        const Inst* j;
        i64 by;
        Inst* v;
    };
    const Module& m_;
    Function& f_;
    Vec<Scaled> made_;

    bool scale_index(Inst* a) {
        while (a->op == Op::Add && a->ops[1]->is_const()) a = a->ops[0];
        if (a->op != Op::Add || a->ty != Ty::I64) return false;
        const usize k = a->ops[0]->op == Op::GlobalAddr ? 1 : 0;
        const Inst *table = a->ops[1 - k], *t = a->ops[k];
        if (table->op != Op::GlobalAddr || table->imm < 0) return false;
        if (m_.globals[usize(table->imm)].space != Cuda::Space::Const) return false;
        const i64 by = constant_factor(t, 12);
        if (!by || (t->op == Op::Shl && by == 1)) return false;
        const Inst* wide = t->ops[0];
        const Inst* j = wide->op == Op::SExt && wide->ops[0]->ty == Ty::I32 ? wide->ops[0] : wide;
        Vec<const Inst*> web;
        bool loops = false;
        if (j->is_const() || !starts_from_constants(j, web, loops) || !loops) return false;
        set_operand(a, k, scaled(j, by));
        return true;
    }
    static bool starts_from_constants(const Inst* j, Vec<const Inst*>& web, bool& loops) {
        if (j->is_const() || contains(web, j)) return true;
        if (web.size() > 16) return false;
        web.push_back(j);
        if (j->op == Op::Add) {
            const bool exact = j->ty == Ty::I64 || j->nsw || j->whole;
            return j->ops[1]->is_const() && exact && starts_from_constants(j->ops[0], web, loops);
        }
        if (j->op != Op::Phi) return false;
        for (const Block* p : j->block->preds) loops |= p->rpo >= j->block->rpo;
        return std::ranges::all_of(j->ops, [&](const Inst* o) { return starts_from_constants(o, web, loops); });
    }
    Inst* scaled(const Inst* j, i64 by) {
        if (j->is_const()) return IRBuilder(f_).entry_const(Ty::I64, (j->ty == Ty::I32 ? i32(j->imm) : j->imm) * by);
        for (const Scaled& s : made_)
            if (s.j == j && s.by == by) return s.v;
        Inst* v = f_.new_inst(j->op, Ty::I64);
        made_.push_back({j, by, v});
        j->block->insert_at(j->op == Op::Phi ? 0 : j->block->index_of(j) + 1, v);
        for (const Inst* o : j->ops) add_operand(v, scaled(o, by));
        return v;
    }
};

static bool scale_table_counters(const Module& m, Function& f) { return TableCounters(m, f).scale(); }

class NextIndex {
   public:
    explicit NextIndex(Function& f) : f_(f) {}
    bool run() {
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        bool any = false;
        for (Block* h : f_.blocks) {
            if (h->rpo < 0 || h->preds.size() != 2) continue;
            const usize back = h->preds[0]->rpo >= h->rpo && dominates(h, h->preds[0]) ? 0 : 1;
            if (h->preds[back]->rpo < h->rpo || !dominates(h, h->preds[back])) continue;
            for (usize at = 0; at < h->insts.size() && h->insts[at]->op == Op::Phi; ++at)
                any |= read_next(h->insts[at], h->insts[at]->ops[back]);
        }
        return any;
    }

   private:
    struct Address {
        Inst* a;
        i64 less;
    };
    static constexpr i64 largest_step = 4096;
    Function& f_;
    UseLists uses_;
    Vec<Inst*> wide_;
    Vec<Address> addresses_;

    bool read_next(const Inst* q, Inst* next) {
        if (q->ty != Ty::I32 || next->op != Op::Add || next->ops[0] != q || !next->nsw || !next->ops[1]->is_const())
            return false;
        if (uses_.empty()) uses_.build(f_);
        wide_.clear(), addresses_.clear();
        for (Inst* e : uses_.of(q))
            if (e != next && !find_addresses(e, next)) return false;
        if (addresses_.empty()) return false;
        for (Inst* e : wide_) set_operand(e, 0, next);
        for (const Address& x : addresses_)
            for (Inst* u : uses_.of(x.a)) {
                IRBuilder ib = IRBuilder(f_).before(u);
                if (u->op == Op::Add) set_operand(u, 1, ib.entry_const(Ty::I64, u->ops[1]->imm - x.less));
                else set_operand(u, 0, ib.make(Op::Add, Ty::I64, {x.a, ib.entry_const(Ty::I64, -x.less)}));
            }
        uses_.build(f_);
        return true;
    }
    static bool is_behind(const Inst* u, const Inst* next) {
        if (u->block != next->block) return dominates(next->block, u->block);
        return next->block->index_of(next) < u->block->index_of(u);
    }
    static bool takes_address(const Inst* u, const Inst* a) {
        if (u->op == Op::Load) return u->ops[0] == a;
        if (u->op == Op::Store) return u->ops[0] == a && u->ops[1] != a;
        return u->op == Op::Add && u->ty == Ty::I64 && u->ops[0] == a && u->ops[1]->is_const();
    }
    bool find_addresses(Inst* e, const Inst* next) {
        if (e->op != Op::SExt || e->ty != Ty::I64 || !is_behind(e, next)) return false;
        wide_.push_back(e);
        const i64 step = i32(next->ops[1]->imm);
        for (const Inst* m : uses_.of(e)) {
            const i64 factor = is_scaling(m) && m->ops[0] == e ? constant_factor(m, 12) : 0;
            if (!factor || factor * std::abs(step) > largest_step) return false;
            for (Inst* a : uses_.of(m)) {
                if (a->op != Op::Add || a->ty != Ty::I64 || (a->ops[0] == m) == (a->ops[1] == m)) return false;
                for (const Inst* u : uses_.of(a))
                    if (!takes_address(u, a)) return false;
                addresses_.push_back({a, factor * step});
            }
        }
        return true;
    }
};

static bool index_by_next(Function& f) { return NextIndex(f).run(); }

static bool counters_apart(const Inst* p, const Inst* q, i64& distance, bool& exact) {
    if (!integer(p->ty) || p->ops.size() != q->ops.size()) return false;
    bool found = false;
    exact = true;
    for (usize k = 0; k < p->ops.size(); ++k) {
        const Inst *a = p->ops[k], *b = q->ops[k];
        if (a->is_const() && b->is_const()) {
            const i64 d = p->ty == Ty::I32 ? i32(u32(a->imm) - u32(b->imm)) : i64(u64(a->imm) - u64(b->imm));
            if (found && d != distance) return false;
            distance = d, found = true;
            i64 whole = 0;
            exact &= !__builtin_sub_overflow(a->imm, b->imm, &whole) && d == whole;
            continue;
        }
        if (a->op != Op::Add || b->op != Op::Add || a->ops[0] != p || b->ops[0] != q) return false;
        const Inst *step_a = a->ops[1], *step_b = b->ops[1];
        if (!step_a->is_const() || !step_b->is_const() || step_a->imm != step_b->imm) return false;
        exact &= a->nsw && b->nsw;
    }
    return found;
}

class AlikeValues {
   public:
    bool operator()(const Inst* a, const Inst* b) {
        taken_.clear();
        return alike(a, b, 0);
    }

   private:
    Vec<Pair<const Inst*, const Inst*>> taken_;

    bool alike(const Inst* a, const Inst* b, int depth) {
        if (same_value(a, b)) return true;
        if (a->op != b->op || a->ty != b->ty || a->imm != b->imm || a->ops.size() != b->ops.size() || depth > 6)
            return false;
        if (contains(taken_, Pair<const Inst*, const Inst*>{a, b})) return true;
        if (a->op == Op::Phi) {
            if (a->block != b->block || taken_.size() > 8) return false;
            taken_.push_back({a, b});
        } else if (!is_pure(a->op) || a->op == Op::Const || a->op == Op::FConst) {
            return false;
        }
        for (usize k = 0; k < a->ops.size(); ++k)
            if (!alike(a->ops[k], b->ops[k], depth + 1)) return false;
        return true;
    }
};

static bool join_counters(Function& f) {
    constexpr usize most_phis = 24;
    Replacer rp(f);
    AlikeValues alike;
    bool any = false;
    for (Block* b : f.blocks) {
        const usize n = b->count_leading(Op::Phi);
        if (n < 2 || n > most_phis) continue;
        for (usize i = 1; i < n; ++i) {
            Inst* p = b->insts[i];
            for (usize j = 0; j < i; ++j) {
                Inst* q = b->insts[j];
                if (q->dead || q->ty != p->ty) continue;
                Inst* same = q;
                if (!alike(p, q)) {
                    i64 distance = 0;
                    bool exact = false;
                    if (!counters_apart(p, q, distance, exact)) continue;
                    Inst* apart = IRBuilder(f).entry_const(p->ty, distance);
                    same = IRBuilder(f).after_phis(b).make(Op::Add, p->ty, {q, apart}), same->nsw = exact;
                }
                rp.set(p, same), kill(p), any = true;
                break;
            }
        }
    }
    if (any) rp.apply(f, true);
    return any;
}

static Vec<Pair<const Inst*, const Block*>> sums_in_addresses(const Function& f) {
    Vec<Pair<const Inst*, const Block*>> sums;
    for (const Block* b : f.blocks)
        for (const Inst* i : b->insts) {
            if (i->op != Op::Load && i->op != Op::Store) continue;
            const Inst* a = i->ops[0];
            while (a->op == Op::Add && a->ops[1]->is_const() && a->ops[0]->op != Op::Phi) a = a->ops[0];
            if (a->op == Op::Add) sums.push_back({a, b});
        }
    return sums;
}

static void step_last(Function& f) {
    number_blocks(f), compute_rpo(f), compute_dominators(f);
    const auto reads = sums_in_addresses(f);
    const auto move_behind_last_use = [&](const Inst* p, Inst* next, Block* latch) {
        if (next->op != Op::Add || next->block != latch || next->ops[0] != p || !next->ops[1]->is_const()) return;
        if (none_of(reads, [&](const auto& r) { return r.first == next && !dominates(r.second, latch); })) return;
        const usize from = latch->index_of(next);
        usize to = from;
        for (usize j = from + 1; j < latch->insts.size(); ++j)
            for (const Inst* o : latch->insts[j]->ops) {
                if (o == next) return;
                if (o == p) to = j;
            }
        if (to == from || to + 1 >= latch->insts.size()) return;
        latch->erase_at(from), latch->insert_at(to, next);
    };
    for (Block* h : f.blocks) {
        if (h->rpo < 0) continue;
        for (usize k = 0; k < h->preds.size(); ++k) {
            Block* latch = h->preds[k];
            if (latch->rpo < h->rpo || !dominates(h, latch)) continue;
            for (const Inst* p : h->phis()) move_behind_last_use(p, p->ops[k], latch);
        }
    }
}

}
