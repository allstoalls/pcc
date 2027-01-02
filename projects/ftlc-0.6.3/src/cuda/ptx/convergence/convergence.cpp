// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

template <class Inside>
static Block* split_join(Function& f, Block* join, const Inside& inside, bool always_phis) {
    const Vec<Block*> preds(join->preds.begin(), join->preds.end());
    Block* own = f.new_block();
    IRBuilder ib(f, own);
    for (Inst* p : join->phis()) {
        Vec<Inst*> mine, rest;
        for (usize k = 0; k < preds.size(); ++k) (inside(preds[k]) ? mine : rest).push_back(p->ops[k]);
        Inst* v = mine[0];
        if (always_phis || any_of(mine, [&](const Inst* o) { return o != mine[0]; }))
            v = ib.make(Op::Phi, p->ty), set_operands(v, mine.begin(), mine.end());
        rest.push_back(v);
        set_operands(p, rest.begin(), rest.end());
    }
    join->preds.clear();
    for (Block* p : preds) {
        if (inside(p)) p->succs.replace(join, own), own->preds.push_back(p);
        else join->preds.push_back(p);
    }
    join->preds.push_back(own);
    return own;
}

static UnorderedSet<const Inst*> own_values(const Function& f) {
    UnorderedSet<const Inst*> own;
    const auto is_own = [&](const Inst* v) { return own.contains(v); };
    const auto differs = [&](const Inst* i) {
        if (i->op == Op::Call) {
            const Function* g = i->callee;
            return g && (g->name.starts_with("%tid") || g->name.starts_with("%lane"));
        }
        if (any_of(i->ops, is_own)) return true;
        const Inst* t = i->op == Op::Phi && i->block->idom ? i->block->idom->terminator() : nullptr;
        return t && t->op == Op::CondBr && is_own(t->ops[0])
            && any_of(i->ops, [&](const Inst* o) { return o != i->ops[0]; });
    };
    for (bool more = true; exchange(more, false);)
        for (const Inst* i : insts_of(f))
            if (!is_own(i) && differs(i)) own.insert(i), more = true;
    return own;
}

class DifferingValues {
   public:
    explicit DifferingValues(const Function& f)
        : f_(f), order_(f.blocks), loop_(f.blocks.size(), nullptr), around_(f.blocks.size(), nullptr),
          left_apart_(f.blocks.size(), 0), parted_(f.blocks.size(), 0), meet_(f.blocks.size(), 0),
          meet_in_rounds_(f.blocks.size(), 0) {
        sort(order_, {}, &Block::rpo);
        find_loops();
        takes_turns_ = !f.kernel || any_inst(f, [](const Inst* i) {
            return i->op == Op::Syscall || (i->op == Op::Call && !pure_call(i));
        });
        for (bool more = true; exchange(more, false);) {
            for (const Inst* i : insts_of(f))
                if (!has(i) && differs(i)) differ_.insert(i), more = true;
            for (const Block* b : f.blocks)
                if (!parted_[b->id] && parts_threads(b)) parted_[b->id] = 1, follow_from(b), more = true;
        }
    }
    bool threads_part_at(const Block* b) const { return parted_[b->id]; }

   private:
    struct Way {
        const Block *from, *to;
    };
    const Function& f_;
    Vec<Block*> order_;
    Vec<const Block*> loop_, around_;
    Vec<u8> left_apart_;
    Vec<const Block*> left_;
    Vec<u8> parted_;
    Vec<u8> meet_, meet_in_rounds_;
    bool several_entries_ = false;
    bool takes_turns_ = false;
    UnorderedSet<const Inst*> differ_;

    void find_loops() {
        Vec<Block*> latches, outside, body;
        for (Block* h : order_) {
            loop_entries(h, latches, outside);
            if (h->rpo < 0) continue;
            several_entries_ |= any_of(outside, [&](const Block* p) { return p->rpo >= h->rpo; });
            if (latches.empty()) continue;
            Vec<u8> inside(f_.blocks.size(), 0);
            loop_body(h, latches, body, inside);
            around_[h->id] = loop_[h->id];
            for (const Block* b : body) loop_[b->id] = h;
        }
    }
    bool in_loop(const Block* h, const Block* b) const {
        const Block* l = loop_[b->id];
        while (l && l != h) l = around_[l->id];
        return l == h;
    }
    bool has(const Inst* v) const { return differ_.contains(v); }
    bool parts_threads(const Block* b) const {
        const Inst* t = b->terminator();
        return t && !t->ops.empty() && b->succs.size() > 1 && differs_in(t->ops[0], b);
    }

    void follow(const Vec<Way>& ways, const Block* inner) {
        constexpr usize none = SIZE_MAX;
        Vec<usize> arrived(f_.blocks.size(), 0);
        usize open = 0;
        Vec<usize> by(f_.blocks.size(), none), round_by(f_.blocks.size(), none);
        const auto go = [&](const Block* from, const Block* to, usize way) {
            const bool on = to->rpo > from->rpo;
            usize& here = (on ? by : round_by)[to->id];
            const bool met = here != none && here != way;
            if (met) (on ? meet_ : meet_in_rounds_)[to->id] = 1;
            here = met ? ways.size() + to->id : way;
            if (on) ++open, ++arrived[to->id];
            else if (by[to->id] == none) ++open;
            for (const Block* l = inner; l && !in_loop(l, to); l = around_[l->id])
                if (!exchange(left_apart_[l->id], 1)) left_.push_back(l);
        };
        for (usize k = 0; k < ways.size(); ++k) go(ways[k].from, ways[k].to, k);
        for (const Block* b : order_) {
            if (b->rpo < 0 || by[b->id] == none) continue;
            if (!(open -= arrived[b->id])) return;
            for (const Block* s : b->succs) go(b, s, by[b->id]);
        }
    }
    void follow_from(const Block* b) {
        Vec<Way> ways;
        for (const Block* s : b->succs) ways.push_back({b, s});
        follow(ways, loop_[b->id]);
        while (!left_.empty()) {
            const Block* l = take_back(left_);
            follow(ways_out(l), around_[l->id]);
        }
    }
    Vec<Way> ways_out(const Block* loop) const {
        Vec<Way> ways;
        for (const Block* b : f_.blocks)
            for (const Block* s : b->succs)
                if (in_loop(loop, b) && !in_loop(loop, s)) ways.push_back({b, s});
        return ways;
    }

    bool differs_in(const Inst* v, const Block* user) const {
        if (has(v)) return true;
        if (!v->block) return false;
        for (const Block* l = loop_[v->block->id]; l && !in_loop(l, user); l = around_[l->id])
            if (left_apart_[l->id]) return true;
        return false;
    }
    bool differs(const Inst* i) const {
        if (i->op == Op::Alloca) return true;
        if (i->op == Op::Syscall) return true;
        if (i->op == Op::Load && takes_turns_) return true;
        if (i->op == Op::Arg) return !f_.kernel;
        if (i->op == Op::Call && (!pure_call(i) || !i->callee->ptx || i->ops.empty())) {
            const Function* g = i->callee;
            return !g || !(g->name.starts_with("%nt") || g->name.starts_with("%ct") || g->name.starts_with("%nct"));
        }
        if (i->op == Op::Phi) return choice_differs(i);
        return any_of(i->ops, [&](const Inst* o) { return differs_in(o, i->block); });
    }
    bool choice_differs(const Inst* i) const {
        const Block* b = i->block;
        Vec<const Inst*> entries, rounds;
        for (usize k = 0; k < i->ops.size(); ++k) {
            const Inst* v = i->ops[k];
            if (differs_in(v, b->preds[k]) || differs_in(v, b)) return true;
            (is_back_edge(b, b->preds[k]) ? rounds : entries).push_back(v);
        }
        const auto several = [](const Vec<const Inst*>& values) {
            return any_of(values, [&](const Inst* v) { return v != values[0]; });
        };
        return ((several_entries_ || meet_[b->id]) && several(entries))
            || ((several_entries_ || meet_in_rounds_[b->id]) && several(rounds));
    }
};

class DividedWays {
   public:
    explicit DividedWays(Function& f) : f_(f) {
        number_blocks(f), compute_rpo(f), compute_dominators(f);
        own_ = own_values(f);
    }
    void join() {
        const Vec<Block*> all = f_.blocks;
        for (Block* j : all) {
            if (j->preds.size() < 3 || j->insts[0]->op != Op::Phi) continue;
            if (any_of(j->preds, [&](const Block* p) { return p->rpo >= j->rpo; })) continue;
            while (Block* from = nearest(j)) {
                if (nested(from, j) || !is_plain(from, j)) break;
                Block* m = split_join(f_, j, [&](const Block* p) { return dominates(from, p); }, false);
                IRBuilder(f_, m).end(nullptr, j);
                m->idom = from, m->rpo = from->rpo;
            }
        }
    }

   private:
    struct Ways {
        Vec<usize> at;
        bool divides = false;
    };
    Function& f_;
    UnorderedSet<const Inst*> own_;
    UnorderedMap<const Block*, Ways> ways_;

    void find_ways(const Block* j) {
        ways_.clear();
        for (usize k = 0; k < j->preds.size(); ++k)
            for (const Block* d = j->preds[k]; d && d != j->idom; d = d->idom) ways_[d].at.push_back(k);
        for (auto& [d, w] : ways_) {
            if (w.at.size() < 2) continue;
            for (const Inst* i : j->phis()) {
                const Inst* v = i->ops[w.at[0]];
                w.divides |= !own_.contains(v) && std::ranges::all_of(w.at, [&](usize k) { return i->ops[k] == v; });
            }
        }
    }
    Block* nearest(const Block* j) {
        find_ways(j);
        Block* from = nullptr;
        for (Block* p : j->preds)
            for (Block* d = p; d != j->idom && (!from || d->rpo > from->rpo); d = d->idom)
                if (ways_[d].divides) {
                    from = d;
                    break;
                }
        return from;
    }
    static bool is_plain(const Block* d, const Block* j) {
        return std::ranges::all_of(d->succs, [&](const Block* s) {
            return s == j || (s->preds.size() == 1 && s->succs.size() == 1 && s->succs[0] == j);
        });
    }
    bool nested(const Block* inner, const Block* j) {
        for (const Block* d = inner->idom; d && d != j->idom; d = d->idom)
            if (ways_[d].divides && ways_[d].at.size() > ways_[inner].at.size()) return true;
        return false;
    }
};

static void join_divided_ways(Function& f) { DividedWays(f).join(); }

static Inst* never(Function& f, bool at_start = false) {
    static Function* const lane = device_function("%lanemask_eq", "ptx:mov.u32 %0, %lanemask_eq;", Ty::I32, {});
    IRBuilder ib = at_start ? IRBuilder(f).after_phis(f.blocks[0]) : IRBuilder(f).before_terminator(f.blocks[0]);
    Inst* mask = ib.make(Op::Call, Ty::I32);
    mask->callee = lane;
    return ib.cmp(Op::Eq, mask, ib.entry_const(Ty::I32, 0));
}

static void choose_on_edge(Function& f, Inst* no, Inst* p, usize k) {
    IRBuilder ib = IRBuilder(f).before_terminator(p->block->preds[k]);
    Inst* other = ib.make(Op::Add, p->ty, {p->ops[k], ib.entry_const(p->ty, 1)});
    set_operand(p, k, ib.make(Op::Select, p->ty, {no, other, p->ops[k]}));
}

static void divide_at_far_exits(Function& f) {
    compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
    Inst* no = nullptr;
    for (const Block* b : f.blocks) {
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->loop_depth < 2) continue;
        const bool far = any_of(b->succs, [&](const Block* s) {
            const bool head = any_of(s->preds, [&](const Block* p) { return dominates(s, p); });
            return s->insts[0]->op == Op::Phi && s->loop_depth - head + 2 <= b->loop_depth;
        });
        if (!far) continue;
        if (!no) no = never(f);
        set_operand(br, 0, IRBuilder(f).before(br).make(Op::Or, br->ops[0]->ty, {br->ops[0], no}));
    }
}

static void wait_for_itself(IRBuilder& ib) {
    static Function* const wait = device_function(
        "__syncself", "ptx:{ .reg .b32 l; mov.u32 l, %lanemask_eq; bar.warp.sync l; }", Ty::None, {}
    );
    ib.make(Op::Call, Ty::None)->callee = wait;
}

static void wait_for_those_here(IRBuilder& ib) {
    static Function* const wait = device_function(
        "__synchere",
        "ptx:{ .reg .pred p; .reg .b32 a, l; activemask.b32 a; mov.u32 l, %lanemask_eq; "
        "setp.ne.b32 p, l, 0; selp.b32 a, a, 0, p; bar.warp.sync a; }",
        Ty::None, {}
    );
    ib.make(Op::Call, Ty::None)->callee = wait;
}

static void add_new(Vec<Block*>& blocks, Block* b) {
    if (!contains(blocks, b)) blocks.push_back(b);
}

class LoopExits {
   public:
    explicit LoopExits(Function& f) : f_(f) {}
    void join() {
        while (join_one()) {}
        for (Block* b : waits_) {
            IRBuilder ib = IRBuilder(f_).after_phis(b);
            wait_for_those_here(ib);
        }
    }

   private:
    struct Way {
        Block *from, *to;
    };
    struct Read {
        Inst* v;
        Vec<Inst*> readers;
    };
    Function& f_;
    Vec<Way> ways_;
    Vec<Block*> waits_;

    bool join_one() {
        const Vec<LoopBlocks> loops = loops_of(f_);
        for (const LoopBlocks& l : loops) {
            const LoopBlocks* around = nullptr;
            for (const LoopBlocks& o : loops)
                if (o.head != l.head && o.has(l.head) && (!around || o.size < around->size)) around = &o;
            if (join_ways(l, around)) return true;
        }
        return false;
    }

    bool join_ways(const LoopBlocks& l, const LoopBlocks* around) {
        find_ways(l, around);
        Block *next = nullptr, *past = nullptr;
        if (!choose_targets(around, next, past)) return false;
        erase_if(ways_, [&](const Way& w) { return w.to != next && w.to != past; });
        Vec<Read> partly;
        if (!find_reads(l, next, past, partly)) return false;
        Block* m = f_.new_block();
        IRBuilder ib(f_, m);
        Vec<Inst*> from;
        for (const Way& w : ways_) from.push_back(entry_const(Ty::I32, w.to == past));
        Inst* leaves = merged(ib, Ty::I32, from);
        redirect(ib, m, next), redirect(ib, m, past);
        for (const Read& r : partly) {
            from.clear();
            for (const Way& w : ways_) from.push_back(dominates(r.v->block, w.from) ? r.v : nullptr);
            Inst* p = merged(ib, r.v->ty, from);
            for (Inst* u : r.readers)
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (u->ops[k] == r.v && (u->op != Op::Phi || !l.has(u->block->preds[k]))) set_operand(u, k, p);
        }
        for (const Way& w : ways_) w.from->succs.replace(w.to, m), m->preds.push_back(w.from);
        ib.end(ib.cmp(Op::Ne, leaves, entry_const(Ty::I32, 0)), past, next);
        add_new(waits_, past);
        return true;
    }
    Inst* entry_const(Ty ty, i64 v) { return IRBuilder(f_).entry_const(ty, v); }

    void find_ways(const LoopBlocks& l, const LoopBlocks* around) {
        ways_.clear();
        for (Block* b : f_.blocks)
            for (Block* s : b->succs)
                if (l.has(b) && !l.has(s) && (!around || around->has(s))) ways_.push_back({b, s});
    }
    bool choose_targets(const LoopBlocks* around, Block*& next, Block*& past) const {
        Vec<Block*> targets;
        for (const Way& w : ways_) add_new(targets, w.to);
        for (Block* x : targets)
            for (Block* j : targets)
                if (x != j && branch_before(x, j, around)) {
                    next = x, past = j;
                    return true;
                }
        return false;
    }
    bool branch_before(Block* x, Block* j, const LoopBlocks* around) const {
        Vec<u8> seen(f_.blocks.size(), 0);
        bool branch = false;
        for (Block* start : {j, x}) {
            Vec<const Block*> work{start};
            while (!work.empty()) {
                const Block* b = take_back(work);
                if (around && (b == around->head || !around->has(b))) continue;
                if (exchange(seen[b->id], 1)) continue;
                branch |= start == x && b->succs.size() > 1;
                for (const Block* s : b->succs) work.push_back(s);
            }
        }
        return branch;
    }

    bool on_all_ways(const Inst* v) const {
        return !v->block || std::ranges::all_of(ways_, [&](const Way& w) { return dominates(v->block, w.from); });
    }
    bool find_reads(const LoopBlocks& l, const Block* next, const Block* past, Vec<Read>& partly) const {
        const auto comes_only_here = [&](const Block* to, const Block* at) {
            return dominates(to, at)
                && std::ranges::all_of(to->preds, [&](const Block* p) { return l.has(p) || dominates(to, p); });
        };
        UseLists uses;
        uses.build(f_);
        for (Inst* v : insts_of(f_)) {
            if (!l.has(v->block) || on_all_ways(v)) continue;
            Vec<Inst*> readers;
            for (Inst* u : uses.of(v)) {
                bool behind = false;
                for (usize k = 0; k < u->ops.size(); ++k) {
                    const Block* at = u->op == Op::Phi ? u->block->preds[k] : u->block;
                    if (u->ops[k] != v || l.has(at)) continue;
                    if (!comes_only_here(next, at) && !comes_only_here(past, at)) return false;
                    behind = true;
                }
                if (behind) readers.push_back(u);
            }
            if (!readers.empty()) partly.push_back({v, std::move(readers)});
        }
        return true;
    }

    Inst* merged(IRBuilder& ib, Ty ty, const Vec<Inst*>& from) {
        Inst* one = *find_if(from, [](const Inst* v) { return v != nullptr; });
        if (std::ranges::all_of(from, [&](const Inst* v) { return !v || v == one; }) && on_all_ways(one)) return one;
        Vec<Inst*> ops;
        for (Inst* v : from) ops.push_back(v ? v : entry_const(ty, 0));
        Inst* p = ib.make(Op::Phi, ty);
        set_operands(p, ops.begin(), ops.end());
        return p;
    }
    void redirect(IRBuilder& ib, Block* m, Block* to) {
        const Vec<Block*> preds(to->preds.begin(), to->preds.end());
        const auto comes = [&](const Way& w, const Block* p) { return w.to == to && w.from == p; };
        const auto stays = [&](const Block* p) { return none_of(ways_, [&](const Way& w) { return comes(w, p); }); };
        for (Inst* p : to->phis()) {
            Vec<Inst*> ops, from(ways_.size(), nullptr);
            for (usize k = 0; k < preds.size(); ++k) {
                if (stays(preds[k])) ops.push_back(p->ops[k]);
                for (usize i = 0; i < ways_.size(); ++i)
                    if (comes(ways_[i], preds[k])) from[i] = p->ops[k];
            }
            ops.push_back(merged(ib, p->ty, from));
            set_operands(p, ops.begin(), ops.end());
        }
        to->preds.clear();
        for (Block* p : preds)
            if (stays(p)) to->preds.push_back(p);
        to->preds.push_back(m);
    }
};

static void meet_behind_loops(Function& f) { LoopExits(f).join(); }

class ArmsWithLoops {
   public:
    explicit ArmsWithLoops(Function& f) : f_(f) {}
    void part() {
        find_heads();
        if (heads_.empty()) return;
        for (const Block* b : f_.blocks) find_arms(b);
        sort(arms_, [](const Arm& x, const Arm& y) { return x.first->rpo > y.first->rpo; });
        for (const Arm& arm : arms_) add_place(arm);
        if (!arms_.empty()) f_.cfg_changed();
    }

   private:
    struct Arm {
        const Block* first;
        Block* join;
    };
    Function& f_;
    Vec<const Block*> heads_;
    Vec<Arm> arms_;

    void find_heads() {
        for (const LoopBlocks& l : loops_of(f_)) {
            isize out = 0;
            for (const Block* b : f_.blocks)
                if (l.has(b)) out += count_if(b->succs, [&](const Block* s) { return !l.has(s); });
            if (out > 1) heads_.push_back(l.head);
        }
    }
    void find_arms(const Block* b) {
        const Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs[0] == b->succs[1]) return;
        Block* join = nullptr;
        bool any_loop = false;
        for (const Block* arm : b->succs) {
            if (arm->preds.size() != 1) return;
            const bool loop = any_of(heads_, [&](const Block* h) { return dominates(arm, h); });
            any_loop |= loop;
            usize ways = 0;
            for (const Block* x : f_.blocks) {
                if (!dominates(arm, x)) continue;
                for (Block* s : x->succs) {
                    if (dominates(arm, s)) continue;
                    if (join && join != s) return;
                    join = s, ++ways;
                }
            }
            if (!join || (!loop && ways < 2)) return;
        }
        if (!any_loop || join->insts[0]->op != Op::Phi) return;
        for (const Block* arm : b->succs) arms_.push_back({arm, join});
    }

    static Function* same_number(bool wide) {
        static Function* const same = device_function(
            "ptx same",
            "ptx:{ .reg .b32 same; mov.b32 same, %1; add.s32 same, same, 1; "
            "add.s32 same, same, -1; mov.b32 %0, same; }",
            Ty::None, {}
        );
        static Function* const wide_same = device_function(
            "ptx same",
            "ptx:{ .reg .b64 same; mov.b64 same, %1; add.s64 same, same, 1; "
            "add.s64 same, same, -1; mov.b64 %0, same; }",
            Ty::None, {}
        );
        return wide ? wide_same : same;
    }
    void add_place(const Arm& arm) {
        compute_rpo(f_), compute_dominators(f_);
        Block* join = arm.join;
        Block* own = split_join(f_, join, [&](const Block* p) { return dominates(arm.first, p); }, true);
        IRBuilder ib(f_, own);
        for (Inst* p : join->phis()) {
            const bool wide = p->ty == Ty::I64 || p->ty == Ty::F64;
            if (!wide && p->ty != Ty::I32 && p->ty != Ty::F32) continue;
            const usize last = p->ops.size() - 1;
            Inst* c = ib.make(Op::Call, p->ty, {p->ops[last]});
            c->callee = same_number(wide);
            set_operand(p, last, c);
            break;
        }
        ib.end(nullptr, join);
    }
};

static void own_places_behind_loops(Function& f) { ArmsWithLoops(f).part(); }

static void wait_behind_nests(Function& f) {
    const Vec<LoopBlocks> loops = loops_of(f);
    const UnorderedSet<const Inst*> own = own_values(f);
    Vec<Block*> waits;
    for (const LoopBlocks& around : loops)
        for (const LoopBlocks& l : loops) {
            if (l.head == around.head || !around.has(l.head)) continue;
            for (const Block* b : f.blocks) {
                if (!l.has(b)) continue;
                for (Block* s : b->succs)
                    if (!around.has(s) && !own.contains(b->terminator()->ops[0])) add_new(waits, s);
            }
        }
    for (Block* b : waits) {
        IRBuilder ib = IRBuilder(f).after_phis(b);
        wait_for_those_here(ib);
    }
}

class NumbersInTurn {
   public:
    explicit NumbersInTurn(Function& f) : f_(f) {}
    void part() {
        if (!any_inst(f_, changes_at_once) || !any_inst(f_, may_wait)) return;
        compute_rpo(f_), compute_dominators(f_);
        find_deciding(), find_written();
        const UnorderedSet<const Inst*> own = own_values(f_);
        Vec<Inst*> numbers;
        for (Inst* i : insts_of(f_)) {
            const bool is_volatile = is_asm(i, AsmOp::AtomicLoad);
            if ((i->op != Op::Load && !is_volatile) || (!integer(i->ty) && !is_float(i->ty))) continue;
            const Inst* address = i->ops[is_volatile];
            if (own.contains(i) || address_root(address)->op == Op::Alloca) continue;
            const Place place = base_offset(address);
            if (behind_atomic(i) && any_of(written_, [&](const Place& w) { return same(w, place); }))
                numbers.push_back(i);
        }
        if (numbers.empty()) return;
        UseLists uses;
        uses.build(f_);
        Inst* no = never(f_, true);
        for (Inst* i : numbers) {
            IRBuilder ib = IRBuilder(f_).at_index(i->block, i->block->index_of(i) + 1);
            Inst* zero = ib.put(f_.new_inst(is_float(i->ty) ? Op::FConst : Op::Const, i->ty));
            Inst* v = ib.make(Op::Select, i->ty, {no, zero, i});
            for (Inst* u : uses.of(i)) replace_operand(u, i, v);
        }
    }

   private:
    using Place = BaseOffset<const Inst>;
    Function& f_;
    UnorderedSet<const Inst*> decide_;
    Vec<Place> written_;

    static bool text_has(const Inst* i, StringView part) {
        return i->op == Op::Call && i->callee && i->callee->ptx && StringView(i->callee->ptx).contains(part);
    }
    static bool calls_writer(const Inst* i) {
        return i->op == Op::Call && i->callee && !i->callee->ptx && writes(i);
    }
    static bool changes_at_once(const Inst* i) {
        return i->op == Op::Syscall ? !is_asm(i, AsmOp::AtomicLoad) : calls_atomic(i) || calls_writer(i);
    }
    static bool may_wait(const Inst* i) {
        return i->op == Op::Call && (!i->callee || !i->callee->ptx || text_has(i, "bar."));
    }
    void find_deciding() {
        Vec<const Inst*> work;
        for (const Block* b : f_.blocks)
            if (b->succs.size() > 1) work.push_back(b->terminator());
        while (!work.empty())
            if (const Inst* i = take_back(work); decide_.insert(i).second)
                work.insert(work.end(), i->ops.begin(), i->ops.end());
    }
    bool behind_atomic(const Inst* i) const {
        const Block* b = i->block;
        for (usize k = b->index_of(i);; b = b->idom, k = b->insts.size()) {
            while (k-- > 0) {
                const Inst* at = b->insts[k];
                if (text_has(at, "bar.sync") || text_has(at, "bar.red")) return false;
                if (calls_writer(at)) return true;
                if (b != i->block && changes_at_once(at) && decide_.contains(at)) return true;
            }
            if (!b->idom || b->idom == b) return false;
        }
    }
    void find_written() {
        for (const Inst* i : insts_of(f_)) {
            if (i->op != Op::Store && !changes_at_once(i)) continue;
            for (const Inst* o : i->ops) {
                const Place w = base_offset(o);
                written_.push_back(w);
                if (w.base->op != Op::Phi && w.base->op != Op::Select) continue;
                for (const Inst* from : w.base->ops) {
                    const auto [base, off] = base_offset(from);
                    written_.push_back({base, off + w.off});
                }
            }
        }
    }
    static bool same(const Place& a, const Place& b) {
        const Inst *x = a.base, *y = b.base;
        return a.off == b.off
            && (x == y || (x->op == Op::GlobalAddr && y->op == Op::GlobalAddr && x->imm == y->imm));
    }
};

static void part_numbers_read_in_turn(Function& f) { NumbersInTurn(f).part(); }

static void count_for_each_thread(Function& f) {
    const Vec<LoopBlocks> loops = loops_of(f);
    const UnorderedSet<const Inst*> own = own_values(f);
    const DifferingValues differ(f);
    Inst* no = nullptr;
    for (const LoopBlocks& l : loops) {
        const bool threads_part = any_of(f.blocks, [&](const Block* b) {
            return l.has(b) && differ.threads_part_at(b)
                && std::ranges::all_of(b->succs, [&](const Block* s) { return l.has(s); });
        });
        if (!threads_part) continue;
        for (Inst* p : l.head->phis()) {
            if (!integer(p->ty)) continue;
            for (usize k = 0; k < p->ops.size(); ++k) {
                if (l.has(l.head->preds[k]) || own.contains(p->ops[k])) continue;
                if (!no) no = never(f);
                choose_on_edge(f, no, p, k);
            }
        }
    }
}

static void part_shared_beginnings(Function& f) {
    constexpr usize most_shared = 8;
    number_blocks(f), compute_rpo(f), compute_dominators(f);
    Vec<Block*> order;
    for (Block* b : f.blocks) {
        const auto enters = [&](const Block* p) { return p->rpo >= 0 && !dominates(b, p); };
        if (b->rpo >= 0 && b->idom && count_if(b->preds, enters) > 1) order.push_back(b);
    }
    sort(order, {}, &Block::rpo);
    Vec<Vec<Block*>> places(f.blocks.size());
    for (Block* b : order) places[b->idom->id].push_back(b);
    usize shared = 0;
    for (const Vec<Block*>& of : places) shared += of.empty() ? 0 : of.size() - 1;
    if (shared <= most_shared) return;

    Inst* no = never(f);
    IRBuilder entry = IRBuilder(f).before_terminator(f.blocks[0]);
    for (usize k = 0; k < places.size(); ++k) {
        const Block* parting = f.blocks[k];
        Block* from = f.blocks[k];
        for (usize n = places[k].size(); n-- > 1;) {
            Block *outer = places[k][n], *rest = f.new_block();
            rest->append(from->take_last());
            rest->succs = from->succs;
            for (Block* s : rest->succs) s->preds.replace(from, rest);
            rest->preds = {from}, rest->idom = from, rest->rpo = from->rpo;
            for (Inst* p : outer->phis()) {
                const auto known = find_if(p->ops, [&](const Inst* o) {
                    return !o->block || dominates(o->block, parting);
                });
                if (known != p->ops.end()) add_operand(p, *known);
                else add_operand(p, entry.put(f.new_inst(is_float(p->ty) ? Op::FConst : Op::Const, p->ty)));
            }
            outer->preds.push_back(from);
            from->succs.clear();
            IRBuilder(f).at_end(from).end(no, outer, rest);
            from = rest;
        }
    }
    f.cfg_changed();
}

class SeveralEntries {
   public:
    explicit SeveralEntries(Function& f) : f_(f) {}
    void wait_behind() {
        number_blocks(f_), compute_rpo(f_), compute_dominators(f_);
        for (Block* h : f_.blocks)
            for (Block* p : h->preds)
                if (p->rpo >= h->rpo && !dominates(h, p)) find_waits(h, p);
        if (waits_.empty()) return;
        for (Inst* i : warp_operations()) {
            IRBuilder ib = IRBuilder(f_).before(i);
            wait_for_itself(ib);
        }
        for (Block* b : waits_) {
            IRBuilder ib = IRBuilder(f_).after_phis(b);
            wait_for_itself(ib);
        }
    }

   private:
    Function& f_;
    Vec<Block*> waits_;

    void find_waits(Block* h, const Block* p) {
        const Vec<u8> after = reached(h, h, true), before = reached(p, h, false);
        const auto in = [&](const Block* b) { return after[b->id] && before[b->id]; };
        for (const Block* b : f_.blocks) {
            if (!in(b)) continue;
            for (Block* s : b->succs)
                if (!in(s)) add_new(waits_, s);
            if (count_if(b->succs, in) > 1) add_new(waits_, h);
        }
    }
    Vec<u8> reached(const Block* from, const Block* h, bool on) const {
        Vec<u8> seen(f_.blocks.size(), 0);
        Vec<const Block*> work{from};
        const auto add = [&](const Block* b) { work.push_back(b); };
        while (!work.empty()) {
            const Block* b = take_back(work);
            if ((b != h && dominates(b, h)) || exchange(seen[b->id], 1)) continue;
            if (on) std::ranges::for_each(b->succs, add);
            else std::ranges::for_each(b->preds, add);
        }
        return seen;
    }

    Vec<Inst*> warp_operations() const {
        Vec<const Block*> together;
        for (const Block* b = f_.blocks[0]; b;) {
            together.push_back(b);
            b = b->succs.size() == 1 && b->succs[0]->preds.size() == 1 ? b->succs[0] : nullptr;
        }
        Vec<Inst*> found;
        for (Inst* i : insts_of(f_)) {
            if (i->op != Op::Call || !i->callee || !i->callee->ptx || contains(together, i->block)) continue;
            const StringView text = i->callee->ptx;
            const bool own_wait = i->callee->name == "__syncself" || i->callee->name == "__synchere";
            if ((text.contains(".sync") && !own_wait) || text.contains("bar.red")) found.push_back(i);
        }
        return found;
    }
};

static void wait_behind_several_entries(Function& f) { SeveralEntries(f).wait_behind(); }

static bool leads_to(const Block* x, const Block* b) {
    constexpr int most_between = 4;
    for (int n = 0; n < most_between && x->succs.size() == 1; ++n) {
        if (x->succs[0] == b || x->succs[0]->insts.size() != 1) break;
        x = x->succs[0];
    }
    return x->succs.size() == 1 && x->succs[0] == b;
}

static bool meets_product(const Inst* p) {
    constexpr usize nearest = 8;
    const Block* b = p->block;
    const bool from_product = any_of(p->ops, [&](const Inst* v) {
        const bool product = (v->op == Op::Mul || v->op == Op::Shl)
            && (v->ops[0]->op == Op::ZExt || v->ops[0]->op == Op::SExt);
        return product && leads_to(v->block, b);
    });
    const usize first = b->count_leading(Op::Phi);
    for (usize k = first; k < min(b->insts.size(), first + nearest); ++k) {
        const Inst* i = b->insts[k];
        const bool adds = i->op == Op::Add && (i->ops[0]->op == Op::Mul || i->ops[1]->op == Op::Mul);
        if ((from_product || adds) && contains(i->ops, p)) return true;
    }
    return false;
}

static void hide_zeros_of_arms(Function& f) {
    compute_rpo(f);
    Inst* no = nullptr;
    for (const Block* b : f.blocks)
        for (Inst* p : b->phis()) {
            if (p->ty != Ty::I64 || !meets_product(p)) continue;
            for (usize k = 0; k < p->ops.size(); ++k) {
                if (b->preds[k]->rpo >= b->rpo || !p->ops[k]->is_const(0)) continue;
                if (!no) no = never(f);
                choose_on_edge(f, no, p, k);
            }
        }
}

}
