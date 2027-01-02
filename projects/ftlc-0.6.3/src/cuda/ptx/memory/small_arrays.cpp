// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

constexpr i64 largest_small_array = 256, small_array_size = 1500;
constexpr i64 most_elements = 8, most_inner_rounds = 16;

static const Inst* array_of(const Inst* v) {
    for (int d = 0; d < 8 && v->op == Op::Add; ++d) {
        const Inst *x = v->ops[0], *y = v->ops[1];
        if (y->op == Op::Alloca) return y;
        v = x->op == Op::Add || x->op == Op::Alloca || y->op != Op::Add ? x : y;
    }
    return v->op == Op::Alloca ? v : nullptr;
}

struct ArrayPlace {
    i64 off = 0;
    Vec<Pair<const Inst*, i64>> counters;
    bool known = false;

    explicit ArrayPlace(const Inst* address) { known = add(address, 1, 0); }
    [[nodiscard]] bool constant() const { return known && counters.empty(); }

   private:
    bool add(const Inst* v, i64 by, int depth) {
        if (v->is_const()) return off += v->imm * by, true;
        if (v->op == Op::Alloca) return true;
        if (depth > 8) return false;
        if (v->op == Op::Add) return add(v->ops[0], by, depth + 1) && add(v->ops[1], by, depth + 1);
        if (v->op == Op::SExt || v->op == Op::ZExt) return add(v->ops[0], by, depth + 1);
        const i64 n = v->ops.size() == 2 && v->ops[1]->is_const() ? v->ops[1]->imm : -1;
        if (v->op == Op::Shl && n >= 0 && n < 8) return add(v->ops[0], by << n, depth + 1);
        if (v->op == Op::Mul && n > 0 && n < 256) return add(v->ops[0], by * n, depth + 1);
        if (v->op != Op::Phi) return false;
        counters.push_back({v, by});
        return true;
    }
};

static bool is_access(const Inst* i) { return i->op == Op::Load || i->op == Op::Store; }

class SmallArrays {
   public:
    explicit SmallArrays(Function& f) : f_(f) {}

    void mark_loops() {
        Vec<const Inst*> arrays;
        for (const Inst* i : f_.blocks[0]->insts)
            if (i->op == Op::Alloca && i->imm >= 8 && i->imm <= largest_small_array) arrays.push_back(i);
        if (arrays.empty()) return;
        remove_unreachable(f_), number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        for (Block* h : f_.blocks)
            for (const bool nest : {false, true})
                if (Loop l; h->rpo >= 0 && find_loop(f_, h, l, nest)) {
                    loops_.push_back(std::move(l));
                    break;
                }
        for (const Inst* a : arrays)
            if (note_accesses(a) && all_bounded(a) && size_written_out() <= small_array_size) mark();
    }

   private:
    struct Rounds {
        i64 most = 0;
        bool follows = false;
        [[nodiscard]] bool few_enough() const { return most && most <= (follows ? most_inner_rounds : most_elements); }
    };
    Function& f_;
    Vec<Loop> loops_;
    Vec<Rounds> rounds_;

    usize loop_at(const Block* h) const {
        usize n = 0;
        while (n < loops_.size() && loops_[n].h != h) ++n;
        return n;
    }
    bool counts_in_loop_around(const Inst* v, const Loop& inner) const {
        if (v->op != Op::Phi) return false;
        return any_of(loops_, [&](const Loop& o) { return o.h == v->block && o.h != inner.h && o.has(inner.h); });
    }

    bool note_accesses(const Inst* a) {
        rounds_.assign(loops_.size(), {});
        i64 anywhere = 0;
        bool any = false;
        for (const Block* b : f_.blocks) {
            if (b->rpo < 0) continue;
            for (const Inst* i : b->insts) {
                for (usize k = is_access(i); k < i->ops.size(); ++k)
                    if (i->op != Op::Add && array_of(i->ops[k]) == a) return false;
                if (!is_access(i) || array_of(i->ops[0]) != a) continue;
                if (i->lifetime) return false;
                switch (note_access(a, i)) {
                    case Access::Bounded: any = true; break;
                    case Access::Anywhere: ++anywhere; break;
                    case Access::Convergent: return false;
                    case Access::Known: break;
                }
            }
        }
        return any && (!anywhere || (a->imm <= 64 && anywhere * a->imm <= 1000));
    }

    enum class Access : u8 { Known, Bounded, Anywhere, Convergent };
    Access note_access(const Inst* a, const Inst* i) {
        const ArrayPlace place(i->ops[0]);
        if (place.constant()) return Access::Known;
        if (!place.known || place.counters.size() > 1) return Access::Anywhere;
        const auto [counter, scale] = place.counters[0];
        const usize n = loop_at(counter->block);
        if (n == loops_.size()) return Access::Anywhere;
        const Loop& l = loops_[n];
        if (l.convergent) return Access::Convergent;
        const Inst *from = l.start(counter), *next = l.next(counter);
        if (next->op != Op::Add || next->ops[0] != counter || !next->ops[1]->is_const()) return Access::Anywhere;
        const i64 width = i64(ty_size(i->mem));
        Rounds& r = rounds_[n];
        if (!from->is_const()) {
            while (from->op == Op::Add && from->ops[1]->is_const()) from = from->ops[0];
            if (!counts_in_loop_around(from, l)) return Access::Anywhere;
            r.follows = true, r.most = a->imm / width;
            return Access::Known;
        }
        const i64 step = next->ops[1]->imm * scale, first = place.off + from->imm * scale, last = a->imm - width;
        if (!step || first < 0 || first > last || !l.has(i->block) || !dominates(i->block, l.latch))
            return Access::Bounded;
        if (any_of(l.body, [&](const Block* x) { return x != l.latch && l.may_leave(x); })) return Access::Bounded;
        const i64 most = (step > 0 ? last - first : first) / (step > 0 ? step : -step) + 1;
        if (!r.most || most < r.most) r.most = most;
        return Access::Bounded;
    }

    bool all_bounded(const Inst* a) const {
        for (const Block* b : f_.blocks) {
            if (b->rpo < 0) continue;
            for (const Inst* i : b->insts) {
                if (!is_access(i) || array_of(i->ops[0]) != a) continue;
                for (const auto& [counter, scale] : ArrayPlace(i->ops[0]).counters) {
                    const usize n = loop_at(counter->block);
                    if (n == loops_.size()) continue;
                    const Inst* test = loops_[n].latch->terminator();
                    if (!rounds_[n].few_enough() || test->op != Op::CondBr || test->imm == keep_loop) return false;
                }
            }
        }
        return true;
    }

    i64 size_written_out() const {
        i64 all = 0;
        for (usize n = 0; n < loops_.size(); ++n) {
            bool outermost = rounds_[n].most != 0;
            for (usize k = 0; k < loops_.size(); ++k)
                outermost &= k == n || !rounds_[k].most || !loops_[k].has(loops_[n].h);
            if (outermost) all += size_written_out(n);
        }
        return all;
    }
    i64 size_written_out(usize n) const {
        Vec<usize> inner;
        for (usize k = 0; k < loops_.size(); ++k) {
            if (k == n || !loops_[n].has(loops_[k].h)) continue;
            bool direct = true;
            for (usize o = 0; o < loops_.size(); ++o)
                direct &= o == n || o == k || !loops_[n].has(loops_[o].h) || !loops_[o].has(loops_[k].h);
            if (direct) inner.push_back(k);
        }
        i64 size = 0;
        for (const Block* b : loops_[n].body)
            if (none_of(inner, [&](usize k) { return loops_[k].has(b); })) size += i64(b->insts.size());
        for (const usize k : inner) size += size_written_out(k);
        const Rounds& r = rounds_[n];
        return size * max<i64>(r.follows ? (r.most + 1) / 2 : r.most, 1);
    }

    void mark() {
        for (usize n = 0; n < loops_.size(); ++n) {
            Inst* test = loops_[n].latch->terminator();
            const Rounds& r = rounds_[n];
            if (!r.most || r.follows || test->op != Op::CondBr || test->imm == keep_loop) continue;
            if (const i64 marked = few_trips(test); !marked || marked > r.most) test->imm = few - r.most;
        }
    }
};

bool LoopUnroller::split_choices() {
    remove_unreachable(f_), number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
    for (const usize limit : {160, 300, 700})
        for (Block* j : f_.blocks) {
            const Vec<const Inst*> choices = choices_at(j);
            if (choices.empty()) continue;
            Loop l;
            if (!find_region(j, l)) continue;
            const usize ways = j->preds.size();
            if (l.size * ways > (ways < 4 ? min<usize>(limit, 300) : limit) || !choose_elements(l, choices)) continue;
            split_ways(j, l);
            return true;
        }
    return false;
}

Vec<const Inst*> LoopUnroller::choices_at(const Block* j) {
    Vec<const Inst*> choices;
    if (j->rpo <= 0 || j->preds.size() < 2 || j->preds.size() > 8) return choices;
    for (const Block* p : j->preds)
        if (p->rpo < 0 || p->rpo >= j->rpo || std::ranges::count(j->preds, p) != 1) return choices;
    auto is_known = [](const Inst* o) { return o->is_const() || (array_of(o) && ArrayPlace(o).constant()); };
    for (const Inst* p : j->phis()) {
        if (p->ty != Ty::I32 && p->ty != Ty::I64) continue;
        if (std::ranges::all_of(p->ops, is_known) && any_of(p->ops, [&](const Inst* o) { return o != p->ops[0]; }))
            choices.push_back(p);
    }
    return choices;
}

bool LoopUnroller::find_region(Block* j, Loop& l) const {
    Vec<u8> around;
    usize least = ~usize{0};
    for (Block* h : f_.blocks) {
        if (h->rpo < 0 || h == j || !dominates(h, j)) continue;
        Vec<Block*> latches, body;
        for (Block* p : h->preds)
            if (p->rpo >= h->rpo && dominates(h, p)) latches.push_back(p);
        if (latches.empty()) continue;
        Vec<u8> in(f_.blocks.size(), 0);
        loop_body(h, latches, body, in);
        if (in[j->id] && body.size() < least) least = body.size(), around = std::move(in);
    }
    l.h = j, l.in.assign(f_.blocks.size(), 0);
    for (Block* b : f_.blocks) {
        if (b->rpo < 0 || !dominates(j, b) || (!around.empty() && !around[b->id])) continue;
        l.body.push_back(b), l.in[b->id] = 1, l.size += b->insts.size();
        const Inst* t = b->terminator();
        if (!t || (t->op != Op::Br && t->op != Op::CondBr)) return false;
        if (any_of(b->insts, [](const Inst* i) { return i->op == Op::Alloca || is_convergent(i); })) return false;
    }
    return true;
}

bool LoopUnroller::choose_elements(const Loop& l, const Vec<const Inst*>& choices) const {
    auto is_choice = [&](const Inst* v) { return contains(choices, v); };
    auto depends = [&](auto& self, const Inst* v, int depth) -> bool {
        if (is_choice(v)) return true;
        if (depth >= 10 || v->is_const() || !v->block || !l.has(v->block) || v->op == Op::Load) return false;
        return any_of(v->ops, [&](const Inst* o) { return self(self, o, depth + 1); });
    };
    auto array_at = [&](const Inst* v) -> const Inst* {
        if (const Inst* a = array_of(v)) return a;
        for (int d = 0; d < 6 && v->op == Op::Add; ++d) v = v->ops[0];
        return v->op == Op::Phi && is_choice(v) ? array_of(v->ops[0]) : nullptr;
    };
    struct Candidate {
        const Inst* array;
        i64 vague = 0;
        bool good = true;
    };
    Vec<Candidate> arrays;
    for (const Block* b : l.body)
        for (const Inst* i : b->insts) {
            const Inst* a = is_access(i) ? array_at(i->ops[0]) : nullptr;
            if (!a || a->imm > largest_small_array || any_of(arrays, [&](const Candidate& c) { return c.array == a; }))
                continue;
            if (depends(depends, i->ops[0], 0)) arrays.push_back({a});
        }
    if (arrays.empty()) return false;
    for (const Block* b : f_.blocks) {
        if (b->rpo < 0) continue;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Add || is_choice(i)) continue;
            for (usize k = 0; k < i->ops.size(); ++k) {
                const Inst* a = array_of(i->ops[k]);
                for (Candidate& c : arrays) {
                    if (c.array != a) continue;
                    if (k || !is_access(i)) c.good = false;
                    else if (!l.has(b) && !ArrayPlace(i->ops[0]).constant())
                        c.good &= a->imm <= 64 && ++c.vague <= max<i64>(8, 240 / a->imm);
                }
            }
        }
    }
    return any_of(arrays, [](const Candidate& c) { return c.good; });
}

void LoopUnroller::split_ways(Block* j, const Loop& l) {
    demote_live_outs(l);
    const Vec<Inst*> phis = header_phis(l);
    const Vec<Block*> from(j->preds.begin(), j->preds.end());
    for (usize way = 0; way < from.size(); ++way) {
        Vec<Inst*> values;
        for (const Inst* p : phis) values.push_back(p->ops[way]);
        Vec<Block*> map(f_.blocks.size(), nullptr);
        ValueMap vm(usize(f_.next_id));
        for (usize k = 0; k < phis.size(); ++k) vm.set(phis[k], values[k]);
        clone_region(f_, l.body, map, vm, j);
        for (Block* x : l.body) {
            Block* copy = map[x->id];
            copy->cold = x->cold;
            for (Block* s : x->succs) {
                if (l.has(s)) continue;
                const usize k = pred_index(s, x);
                s->preds.push_back(copy);
                for (Inst* p : s->phis()) add_operand(p, vm.get(p->ops[k]));
            }
        }
        Block* first = map[j->id];
        first->preds = {from[way]};
        from[way]->succs.replace(j, first);
    }
    while (!j->preds.empty()) remove_pred(j, j->preds[0]);
    f_.cfg_changed();
    remove_unreachable(f_), number_blocks(f_);
    if (!slots_.empty()) promote_allocas(f_, &slots_);
    slots_.clear();
}

}
