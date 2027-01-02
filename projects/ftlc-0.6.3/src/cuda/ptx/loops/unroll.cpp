// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

constexpr usize even_size = 256, wide_size = 300, wide_words = 32, turning_size = 360;
constexpr usize most_passed = 8, most_in_rows = 8;
constexpr usize long_round = 24;
constexpr usize few_size = 64, few_size_shared = 128;

class LoopUnroller {
   public:
    LoopUnroller(Function& f, usize room) : f_(f), room_(room) {}

    static usize room(const Function& f) { return 32768 + 8 * size(f); }

    bool full() { return round(true, false) || round(true, true); }
    bool partial() { return round(false, false); }
    bool partial_rest() {
        rest_only_ = true;
        return round(false, false);
    }
    bool pairs() {
        pairs_only_ = true;
        return round(false, false);
    }
    bool split_choices();
    bool single() {
        once_ = Once::Only;
        return round(true, false);
    }
    bool full_and_single() {
        once_ = Once::Too;
        return round(true, false);
    }

   private:
    struct Copies {
        Vec<Block*> heads, latches;
        Vec<Inst*> carried;
        ValueMap vm;
    };
    struct Partial {
        Loop& l;
        Inst* test = l.latch->terminator();
        i64 left = 0;
        i64 n = 0;
        bool stay = l.latch->succs[0] == l.h;
        bool asked = false;
        bool wide = false;
        bool even = false;
        bool shared_out = false;
        bool exact = true;
        bool entered = false;
        Vec<Limit> limits;

        Block* pre = nullptr;
        Vec<Inst*> phis, first;
        Copies copies;
        Block *guard = nullptr, *after = nullptr;
        Vec<Inst*> starts, moved;
        Inst* rounds_to_go = nullptr;

        explicit Partial(Loop& loop) : l(loop) {}
    };

    Function& f_;
    usize room_, size_ = 0, passed_ = 0, in_rows_ = 0;
    IRBuilder ib_{f_};
    Vec<Inst*> slots_;
    Vec<const Block*> arms_;
    bool rest_only_ = false, pairs_only_ = false;
    enum class Once : u8 { Stay, Only, Too } once_ = Once::Stay;

    static usize size(const Function& f) {
        usize n = 0;
        for (const Block* b : f.blocks) n += usize(count_if(b->insts, counts));
        return n;
    }
    bool uniform(const Inst* v) const { return Ptx::uniform(f_, v); }

    static Vec<const Inst*> choices_at(const Block* j);
    bool find_region(Block* j, Loop& l) const;
    bool choose_elements(const Loop& l, const Vec<const Inst*>& choices) const;
    void split_ways(Block* j, const Loop& l);

    bool round(bool full, bool outer);
    void count_places(Vec<Loop>& loops, bool full);
    usize passed_places(const Loop* l) const;
    const Block* arm_of(const Block* b) const;

    void demote_live_outs(const Loop& l);
    void copy(const Loop& l, i64 n, const Vec<Inst*>& phis, Vec<Inst*> values, bool drop_tests, Copies& c);
    bool unroll_all(Loop& l);

    bool unroll_some(Loop& l);
    bool plan(Partial& p) const;
    bool due(const Inst* test) const;
    static bool read_limits(Partial& p);
    bool worth_many(const Partial& p, i64 rounds) const;
    static bool costly(const Loop& l, const Limit& x);
    bool same_rounds(const Partial& p) const;
    static void copy_evenly(Partial& p);
    bool allow_row(const Partial& p);
    void run_evenly(Partial& p);
    void run_with_rest(Partial& p);
    Inst* test_room(Partial& p, IRBuilder& gb);
    Inst* room_for(IRBuilder& gb, const Limit& t, Inst* from, i64 span, Inst*& limit, bool known);
    Inst* room_by(IRBuilder& gb, const Limit& t, Inst* from, i64 times, Inst*& limit, const Inst* below);
    static bool stays_in_range(const Limit& t, const Inst* below);
    static bool same_each_time(Block* pre, std::initializer_list<const Inst*> values);
    Inst* rounds_left(IRBuilder& gb, const Limit& t, const Inst* from, i64 by, Block* pre);
    Inst* has_rounds(IRBuilder b, Inst* rounds, i64 bits);
    void copy_bounded(Partial& p);
    Inst* joined(const Partial& p, Inst* after, Inst* before);
    Inst* test_limits(const Partial& p, IRBuilder b, bool whole_copy);
    void enter_rest(Partial& p, Block* exit, usize at);
    i64 mark_of_rest(const Partial& p) const;
};

bool LoopUnroller::round(bool full, bool outer) {
    remove_unreachable(f_);
    number_blocks(f_);
    compute_rpo(f_);
    compute_dominators(f_);
    Vec<Loop> loops;
    for (Block* h : f_.blocks) {
        Loop l;
        if (h->rpo >= 0 && find_loop(f_, h, l, outer)) loops.push_back(std::move(l));
    }
    size_ = size(f_);
    if (!loops.empty()) count_places(loops, full);
    bool any = false;
    Vec<u8> done(f_.blocks.size(), 0);
    for (Loop& l : loops) {
        const auto& p = l.h->preds;
        if (p.size() != 2 || p[l.pre_idx] != l.pre || p[1 - l.pre_idx] != l.latch) continue;
        if (outer && any_of(l.body, [&](const Block* b) { return done[b->id] != 0; })) continue;
        const i64 rounds = l.passed ? trip(l) : 0;
        const usize more = rounds > 1 ? l.passed * usize(rounds) : 0;
        if (more && passed_ + more > most_passed) {
            if (Inst* t = l.latch->terminator(); t->op == Op::CondBr) t->imm = keep_loop;
            continue;
        }
        if (!(full ? unroll_all(l) : unroll_some(l))) continue;
        passed_ += more;
        any = true;
        for (usize k = 0; k < done.size(); ++k) done[k] |= l.in[k];
    }
    if (!any) return false;
    remove_unreachable(f_), number_blocks(f_);
    if (!slots_.empty()) promote_allocas(f_, &slots_);
    slots_.clear();
    return true;
}

void LoopUnroller::count_places(Vec<Loop>& loops, bool full) {
    compute_loop_depth(f_);
    const Block* last = nullptr;
    for (const Block* b : f_.blocks)
        if (b->loop_depth && b->rpo >= 0 && (!last || b->rpo > last->rpo)) last = b;
    for (Loop& l : loops)
        if (!l.pre->loop_depth && (l.nest || (last && !l.has(last)))) l.passed = passed_places(&l);
    if (any_of(loops, [](const Loop& l) { return l.passed != 0; })) passed_ = passed_places(nullptr);
    if (full || loops.size() <= most_in_rows) return;
    for (Loop& l : loops)
        if (!l.pre->loop_depth) l.arm = arm_of(l.pre);
}

const Block* LoopUnroller::arm_of(const Block* b) const {
    for (const Block* d = b->idom; d && d != b; b = d, d = b->idom) {
        Vec<const Block*> todo{d};
        Vec<u8> seen(f_.blocks.size(), 0);
        seen[b->id] = 1;
        while (!todo.empty()) {
            const Block* q = take_back(todo);
            if (q->succs.empty() && q->terminator()->op != Op::Unreachable) return b;
            for (const Block* s : q->succs)
                if (!std::exchange(seen[s->id], 1)) todo.push_back(s);
        }
    }
    return b;
}

usize LoopUnroller::passed_places(const Loop* l) const {
    const Vec<usize> times = l ? copies_inside(f_, *l) : Vec<usize>(f_.blocks.size(), 1);
    auto within = [&](const Block* b) { return !l || (b != l->h && l->has(b)); };
    auto ends_here = [&](const Block* b) {
        return l ? contains(b->succs, l->h) : b->succs.empty() && b->terminator()->op != Op::Unreachable;
    };
    Vec<u8> known(f_.blocks.size(), 0);
    usize n = 0;
    auto count = [&](const Block* place, Block* from) {
        if (n > most_passed || known[place->id] || !within(place) || (!l && place->loop_depth)) return;
        known[place->id] = 1;
        Vec<u8> seen(f_.blocks.size(), 0);
        Vec<Block*> todo{from};
        while (!todo.empty()) {
            const Block* b = take_back(todo);
            if (ends_here(b)) {
                n += times[place->id];
                return;
            }
            for (Block* t : b->succs)
                if (t != place && within(t) && !seen[t->id]) seen[t->id] = 1, todo.push_back(t);
        }
    };
    for (Block* b : l ? l->body : f_.blocks) {
        if (b->rpo < 0 || !within(b)) continue;
        if (!loop_header(b)) {
            if (b->preds.size() > 1) count(b, b->idom);
            continue;
        }
        Vec<Block*> latches, body;
        Vec<u8> in(f_.blocks.size(), 0);
        for (Block* q : b->preds)
            if (dominates(b, q)) latches.push_back(q);
        loop_body(b, latches, body, in);
        for (const Block* q : body)
            for (const Block* t : q->succs)
                if (!in[t->id]) count(t, b);
    }
    return n;
}

void LoopUnroller::demote_live_outs(const Loop& l) {
    Vec<Inst*> slot(usize(f_.next_id), nullptr);
    Vec<u8> mine(slot.size(), 0);
    for (const Block* b : l.body)
        for (const Inst* i : b->insts) mine[i->id] = 1;
    auto slot_of = [&](Inst* v) {
        Inst*& s = slot[v->id];
        if (s) return s;
        s = f_.new_inst(Op::Alloca, Ty::I64);
        s->imm = v->ty == Ty::I64 || v->ty == Ty::F64 ? 8 : 4;
        s->set_align(u64(s->imm));
        f_.blocks[0]->insert_at(0, s);
        slots_.push_back(s);
        const usize at = v->op == Op::Phi ? v->block->count_leading(Op::Phi) : v->block->index_of(v) + 1;
        ib_.at_index(v->block, at).store(v->ty, s, v);
        return s;
    };
    for (usize bi = 0, nb = f_.blocks.size(); bi < nb; ++bi) {
        Block* b = f_.blocks[bi];
        if (l.has(b)) continue;
        const bool earlier = b->rpo >= 0 && b->rpo < l.h->rpo;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (earlier && i->op != Op::Phi) break;
            for (usize o = 0; o < i->ops.size(); ++o) {
                Inst* v = i->ops[o];
                if (usize(v->id) >= mine.size() || !mine[v->id] || v->is_const() || v->op == Op::FConst) continue;
                Inst* s = slot_of(v);
                if (i->op == Op::Phi) {
                    set_operand(i, o, ib_.before_terminator(b->preds[o]).load(v->ty, v->ty, s));
                } else {
                    set_operand(i, o, ib_.at_index(b, b->index_near(i, k)).load(v->ty, v->ty, s));
                    k = b->index_near(i, k);
                }
            }
        }
    }
    for (Block* b : l.body) {
        Vec<Inst*> constants;
        for (Inst* i : b->insts)
            if (i->op == Op::Const || i->op == Op::FConst) constants.push_back(i);
        for (Inst* i : constants) b->erase_inst(i), f_.blocks[0]->insert_at(0, i);
    }
}

static void always_leave(Block* q, const Block* head) {
    Block* exit = q->succs[q->succs[0] == head ? 1 : 0];
    set_form(q->insts.back(), Op::Br, {});
    q->succs = {exit};
}

void LoopUnroller::copy(const Loop& l, i64 n, const Vec<Inst*>& phis, Vec<Inst*> values, bool drop_tests, Copies& c) {
    ValueMap vm(usize(f_.next_id));
    for (i64 u = 0; u < n; ++u) {
        Vec<Block*> map(f_.blocks.size(), nullptr);
        for (usize k = 0; k < phis.size(); ++k) vm.set(phis[k], values[k]);
        clone_region(f_, l.body, map, vm, l.h);
        for (Block* x : l.body) {
            Block* nx = map[x->id];
            nx->cold = x->cold;
            for (Block* s : x->succs) {
                if (l.has(s)) continue;
                const usize k = pred_index(s, x);
                s->preds.push_back(nx);
                for (Inst* p : s->phis()) add_operand(p, vm.get(p->ops[k]));
            }
        }
        Block *head = map[l.h->id], *latch = map[l.latch->id];
        head->preds = {};
        if (u) {
            Block* q = c.latches.back();
            q->succs.replace(c.heads.back(), head);
            head->preds.push_back(q);
            if (drop_tests && q->succs.size() == 2) {
                remove_pred(q->succs[q->succs[0] == head ? 1 : 0], q);
                set_form(q->insts.back(), Op::Br, {});
                q->succs = {head};
            }
        }
        c.heads.push_back(head), c.latches.push_back(latch);
        Vec<Inst*> next;
        for (const Inst* p : phis) next.push_back(vm.get(l.next(p)));
        values = std::move(next);
    }
    c.carried = std::move(values);
    c.vm = std::move(vm);
}

static Vec<Inst*> header_phis(const Loop& l) {
    Vec<Inst*> phis;
    for (Inst* p : l.h->phis()) phis.push_back(p);
    return phis;
}

bool LoopUnroller::unroll_all(Loop& l) {
    const Inst* test = l.latch->terminator();
    if (once_ != Once::Too && (few_trips(test) == 1) != (once_ == Once::Only)) return false;
    const i64 n = trip(l);
    if (!n) return false;
    const i64 asked = test->op == Op::CondBr ? test->imm : 0;
    if (asked == keep_loop) return false;
    const usize limit = asked >= n || asked == Cuda::unroll_fully ? 16384 : full_limit(l);
    const usize copies = kept(f_, l) * usize(n);
    if (n > 1 && (copies > limit || size_ + copies > room_)) return false;
    size_ += copies;
    const Vec<Inst*> phis = header_phis(l);
    demote_live_outs(l);
    Vec<Inst*> values;
    for (const Inst* p : phis) values.push_back(l.start(p));
    Copies c;
    copy(l, n, phis, values, false, c);
    l.pre->succs.replace(l.h, c.heads[0]);
    c.heads[0]->preds.push_back(l.pre);
    Block* q = c.latches.back();
    if (q->succs.size() == 2) {
        always_leave(q, c.heads.back());
    } else {
        q->take_last();
        q->append(f_.new_inst(Op::Unreachable, Ty::None));
        q->succs = {};
    }
    remove_pred(l.h, l.pre);
    f_.cfg_changed();
    return true;
}

bool LoopUnroller::unroll_some(Loop& l) {
    if (!due(l.latch->terminator())) return false;
    Partial p(l);
    if (p.test->imm == Cuda::unroll_fully) p.test->imm = 0;
    if (!plan(p) || !allow_row(p)) return false;
    const usize copies = l.size * usize(p.n);
    if (size_ + copies > room_) return false;
    size_ += copies;
    p.pre = dedicated_preheader(f_, l.h, l.pre);
    p.phis = header_phis(l);
    demote_live_outs(l);
    for (const Inst* phi : p.phis) p.first.push_back(f_.new_inst(Op::Phi, phi->ty));
    if (p.even) run_evenly(p);
    else run_with_rest(p);
    f_.cfg_changed();
    return true;
}

bool LoopUnroller::due(const Inst* test) const {
    if (test->op != Op::CondBr || test->imm == keep_loop || test->imm == unrolled_some) return false;
    const i64 left = few_trips(test);
    if (pairs_only_) return left == 3;
    return rest_only_ ? left > 3 || test->imm == wide_rest : left == 0;
}

bool LoopUnroller::plan(Partial& p) const {
    const Loop& l = p.l;
    p.asked = p.test->imm > 1, p.left = few_trips(p.test);
    const bool turns = any_of(l.h->insts, [&](const Inst* i) {
        return i->op == Op::Phi && l.next(i) != i && l.is_phi(l.next(i));
    });
    const usize most = turns ? turning_size : partial_size;
    if (pairs_only_) p.n = 2;
    else if (p.left > 3) p.n = (p.left + 1) / 2;
    else if (p.asked) p.n = p.test->imm;
    else p.n = l.size * 4 <= most ? 4 : l.size * 2 <= most ? 2 : 0;
    if (p.n < 2 && l.size * 2 > even_size) return false;
    if (!read_limits(p)) return false;
    const i64 step = p.limits[0].step, rounds = most_rounds(l, p.limits);
    p.shared_out = !p.limits[0].by && (step >= 32 || step <= -32);
    if (pairs_only_ && l.body.size() > 1 && !p.shared_out && steps_known(l)) return false;
    if (!p.asked && rounds < 4) return false;
    p.wide = worth_many(p, rounds);
    if (p.wide) {
        const bool sixteen = rounds >= 16 && l.size * 16 <= wide_size && l.body.size() == 1
            && loaded_words(l) * 16 <= wide_words;
        p.n = sixteen ? 16 : 8;
    }
    if (!p.asked && any_of(p.limits, [&](const Limit& x) { return costly(l, x); })) return false;
    if (l.convergent && !same_rounds(p)) return false;
    copy_evenly(p);
    if (p.n < 2) return false;
    if (p.even || p.asked) return true;
    return none_of(l.body, [&](const Block* b) {
        return b != l.latch && any_of(b->succs, [&](const Block* s) { return !l.has(s); });
    });
}

bool LoopUnroller::read_limits(Partial& p) {
    const Loop& l = p.l;
    Vec<Inst*> tests{p.test->ops[0]};
    for (usize k = 0; k < tests.size(); ++k) {
        Inst* c = tests[k];
        if (c->op == (p.stay ? Op::And : Op::Or) && c->ty == Ty::I32 && c->block && l.has(c->block) && tests.size() < 6
            && is_boolean(c->ops[0]) && is_boolean(c->ops[1])) {
            tests.push_back(c->ops[0]), tests.push_back(c->ops[1]);
            continue;
        }
        Limit r;
        if (!limit_of(l, c, p.stay, r)) return false;
        p.limits.push_back(std::move(r));
    }
    return !p.limits.empty();
}

bool LoopUnroller::worth_many(const Partial& p, i64 rounds) const {
    const Loop& l = p.l;
    if (p.left || pairs_only_ || p.asked || p.test->imm == wide_rest) return false;
    if (rounds < 8 || p.limits.size() != 1) return false;
    if (l.size * 8 > wide_size || loaded_words(l) * 8 > wide_words || l.body.size() > 4) return false;
    if (l.body.size() != 1 && (l.convergent || !steps_known(l))) return false;
    const Limit& x = p.limits[0];
    return uniform(x.bound) && (p.shared_out || uniform(l.start(x.iv)));
}

bool LoopUnroller::costly(const Loop& l, const Limit& x) {
    if (!x.by) return false;
    const Inst* start = l.start(x.iv);
    return !adds_up(l)
        || (x.iv->ty == Ty::I64 && !(tested(start, x.op, x.bound, l.pre, l.h) && stays_in_range(x, start)));
}

bool LoopUnroller::same_rounds(const Partial& p) const {
    return std::ranges::all_of(p.limits, [&](const Limit& x) {
        return (!x.by || uniform(x.by)) && uniform(x.bound) && uniform(p.l.start(x.iv))
            && std::ranges::all_of(x.plus, [&](const Inst* o) { return uniform(o); });
    });
}

static __int128 constant_rounds(const Loop& l, const Limit& x) {
    const Inst* start = l.start(x.iv);
    if (x.by || x.wraps || x.value != l.next(x.iv) || !start->is_const() || !x.bound->is_const()) return 0;
    const __int128 a = start->imm, e = x.bound->imm, step = x.step < 0 ? -x.step : x.step;
    const bool positive = a >= 0 && e >= 0;
    __int128 way = 0;
    if (x.op == Op::Slt || (x.op == Op::Ult && positive)) way = e - a;
    else if (x.op == Op::Sle) way = e - a + 1;
    else if (x.op == Op::Sgt || (x.op == Op::Ugt && positive)) way = a - e;
    else if (x.op == Op::Sge) way = a - e + 1;
    return way > 0 ? (way + step - 1) / step : 0;
}

void LoopUnroller::copy_evenly(Partial& p) {
    if (p.limits.size() != 1) return;
    const __int128 rounds = constant_rounds(p.l, p.limits[0]);
    if (!rounds) return;
    if (!p.asked)
        for (i64 k = 16; k > p.n; k /= 2)
            if (rounds % k == 0 && rounds >= 2 * k && p.l.size * usize(k) <= even_size) p.n = k;
    p.even = p.n > 1 && rounds % p.n == 0;
}

bool LoopUnroller::allow_row(const Partial& p) {
    const Loop& l = p.l;
    if (!l.arm || p.even) return true;
    auto runs_once = [&](const Limit& x) {
        const Inst* start = l.start(x.iv);
        return (!x.by && x.plus.empty() && x.add == x.step && starts_below(start, x.op, x.bound))
            || tested(start, x.op, x.bound, l.pre, l.h);
    };
    if (std::ranges::all_of(p.limits, runs_once)) return true;
    if (contains(arms_, l.arm) && ++in_rows_ >= most_in_rows) {
        p.test->imm = keep_loop;
        return false;
    }
    arms_.push_back(l.arm);
    return true;
}

void LoopUnroller::run_evenly(Partial& p) {
    const Loop& l = p.l;
    Copies& c = p.copies;
    copy(l, p.n, p.phis, p.first, true, c);
    Block *head = c.heads[0], *latch = c.latches.back();
    for (usize k = 0; k < p.phis.size(); ++k) head->insert_at(k, p.first[k]);
    latch->succs.replace(c.heads.back(), head);
    latch->insts.back()->imm = p.asked ? keep_loop : unrolled_some;
    p.pre->succs.replace(l.h, head);
    head->preds.push_back(p.pre), head->preds.push_back(latch);
    for (usize k = 0; k < p.phis.size(); ++k) set_operands(p.first[k], {l.start(p.phis[k]), c.carried[k]});
    remove_pred(l.h, p.pre);
}

void LoopUnroller::run_with_rest(Partial& p) {
    Loop& l = p.l;
    p.guard = f_.new_block(), p.after = f_.new_block();
    IRBuilder gb = ib_.at_end(p.guard);
    Inst* enough = test_room(p, gb);
    if (p.exact && p.limits.size() == 1 && !p.asked && (p.wide || p.left > 3 || p.test->imm == last_three))
        p.rounds_to_go = rounds_left(gb, p.limits[0], p.starts[0], p.left ? 2 * p.n : p.n, p.pre);
    if (p.rounds_to_go && p.left) enough = has_rounds(gb, p.rounds_to_go, p.n);
    copy_bounded(p);
    const Copies& c = p.copies;
    Block *head = c.heads[0], *latch = c.latches.back();
    for (usize k = 0; k < p.phis.size(); ++k) head->insert_at(k, p.first[k]);
    Inst* last_test = latch->insts.back();
    set_operands(last_test, {test_limits(p, ib_.before_terminator(latch), true)});
    if (p.left) last_test->imm = few - p.left / p.n;
    else last_test->imm = p.asked || p.wide || p.test->imm == wide_rest || p.shared_out ? keep_loop : unrolled_some;
    Block* exit = l.latch->succs[p.stay ? 1 : 0];
    const usize at = pred_index(exit, latch);
    exit->preds.set(at, p.after);
    latch->succs = {head, p.after};
    p.after->preds = {latch};
    Inst* more = p.rounds_to_go && !p.entered ? has_rounds(ib_.at_end(p.after), p.rounds_to_go, p.n - 1)
        : test_limits(p, ib_.at_end(p.after), false);
    ib_.at_end(p.after).end(more, l.h, exit);
    head->preds.push_back(p.guard), head->preds.push_back(latch);
    for (usize k = 0; k < p.phis.size(); ++k) set_operands(p.first[k], {l.start(p.phis[k]), c.carried[k]});
    p.pre->succs.replace(l.h, p.guard);
    p.guard->preds = {p.pre};
    gb.end(enough, head, p.entered ? p.after : l.h);
    if (p.entered) {
        enter_rest(p, exit, at);
    } else {
        l.h->preds.set(l.pre_idx, p.guard);
        l.h->preds.push_back(p.after);
        for (usize k = 0; k < p.phis.size(); ++k) add_operand(p.phis[k], c.carried[k]);
    }
    p.test->imm = mark_of_rest(p);
}

Inst* LoopUnroller::test_room(Partial& p, IRBuilder& gb) {
    const Loop& l = p.l;
    Inst* enough = nullptr;
    p.entered = !pairs_only_ && !rest_only_ && !p.shared_out && (l.size >= long_round || !l.pre->loop_depth);
    for (Limit& x : p.limits) {
        auto widened = [&](Inst* v) {
            if (!x.widen) return v;
            if (!v->is_const()) return gb.make(*x.widen, Ty::I64, {v});
            return ib_.entry_const(Ty::I64, x.widen == Op::ZExt ? i64(u32(v->imm)) : i64(i32(v->imm)));
        };
        Inst *const iv_start = l.start(x.iv), *from = iv_start;
        for (Inst* o : x.plus) from = gb.make(Op::Add, from->ty, {from, o});
        if (!x.by && x.add != x.step)
            from = gb.make(Op::Add, from->ty, {from, ib_.entry_const(from->ty, x.add - x.step)});
        const bool moved_start = from != iv_start;
        from = widened(from);
        if (x.by) x.by = widened(x.by);
        const bool own_end = (x.op == Op::Sle || x.op == Op::Sge) && !uniform(x.bound);
        const bool below = !l.pre->loop_depth && starts_below(from, x.op, x.bound);
        const bool start_below =
            !(moved_start && !x.by) && !own_end && (below || tested(from, x.op, x.bound, p.pre, l.h));
        const bool known = p.left || (start_below && !moved_start);
        p.exact &= known && !x.by && !x.wraps, p.entered &= known;
        p.starts.push_back(from);
        Inst* limit = nullptr;
        Inst* fits = x.by ? room_by(gb, x, from, p.n - 1, limit, start_below ? from : nullptr)
            : room_for(gb, x, from, (p.n - 1) * x.step, limit, known);
        p.moved.push_back(limit);
        enough = enough ? gb.make(Op::And, Ty::I32, {enough, fits}) : fits;
    }
    return enough;
}

bool LoopUnroller::stays_in_range(const Limit& t, const Inst* below) {
    auto short_number = [](const Inst* v) {
        if (v->op != Op::SExt && v->op != Op::ZExt) return known_umax(v) <= INT32_MAX;
        v = v->ops[0];
        return (v->op == Op::Add ? known_umax(v->ops[0]) + known_umax(v->ops[1]) : known_umax(v)) <= INT32_MAX;
    };
    return below && t.op == Op::Slt && t.value->ty == Ty::I64 && short_number(below) && short_number(t.by);
}

Inst* LoopUnroller::room_for(IRBuilder& gb, const Limit& t, Inst* from, i64 span, Inst*& limit, bool known) {
    const Ty ty = t.value->ty;
    const bool is_unsigned = t.op == Op::Ult || t.op == Op::Ugt, wide = ty == Ty::I64, up = span > 0;
    limit = gb.make(Op::Add, ty, {t.bound, ib_.entry_const(ty, -span)});
    limit->inbounds = is_unsigned && !wide && up;
    if (known) {
        const Op enough = t.op == Op::Sle || t.op == Op::Sge ? Op::Uge : Op::Ugt;
        Inst* way = gb.make(Op::Sub, ty, {up ? t.bound : from, up ? from : t.bound});
        return gb.cmp(enough, way, ib_.entry_const(ty, up ? span : -span));
    }
    const i64 least = is_unsigned ? 0 : wide ? INT64_MIN : INT32_MIN;
    const i64 greatest = is_unsigned ? -1 : wide ? INT64_MAX : INT32_MAX;
    const Op safe_op = up ? (is_unsigned ? Op::Uge : Op::Sge) : (is_unsigned ? Op::Ule : Op::Sle);
    Inst* safe = gb.cmp(safe_op, t.bound, ib_.entry_const(ty, (up ? least : greatest) + span));
    return gb.make(Op::And, Ty::I32, {safe, gb.cmp(t.op, from, limit)});
}

Inst* LoopUnroller::room_by(IRBuilder& gb, const Limit& t, Inst* from, i64 times, Inst*& limit, const Inst* below) {
    const bool is_unsigned = t.op == Op::Ult;
    auto number = [&](Ty ty, i64 v) { return ib_.entry_const(ty, v); };
    auto less_strides = [&](Ty ty, Inst* bound, Inst* by) {
        return gb.make(Op::Sub, ty, {bound, gb.make(Op::Mul, ty, {by, number(ty, times)})});
    };
    const bool by_block = t.by->op == Op::Call && t.by->callee && t.by->callee->name.starts_with("%nt");
    const bool short_strides =
        below && t.op == Op::Slt && from->ty == Ty::I32 && known_umax(below) <= INT32_MAX && by_block;
    if (short_strides || stays_in_range(t, below)) {
        limit = less_strides(short_strides ? Ty::I32 : Ty::I64, t.bound, t.by);
        return gb.cmp(Op::Slt, from, limit);
    }
    if (t.value->ty == Ty::I64) {
        limit = less_strides(Ty::I64, t.bound, t.by);
        Inst* less_one = gb.make(Op::Add, Ty::I64, {t.by, number(Ty::I64, -1)});
        Inst* small = gb.cmp(Op::Ult, less_one, number(Ty::I64, i64{1} << 56));
        Inst* high = gb.cmp(is_unsigned ? Op::Uge : Op::Sge, t.bound,
                            number(Ty::I64, is_unsigned ? i64{1} << 60 : -(i64{1} << 62)));
        if (is_unsigned) {
            Inst* span = gb.make(Op::Mul, Ty::I64, {t.by, number(Ty::I64, times)});
            high = gb.make(Op::Or, Ty::I32, {high, gb.cmp(Op::Uge, t.bound, span)});
        }
        Inst* safe = gb.make(Op::And, Ty::I32, {small, high});
        return gb.make(Op::And, Ty::I32, {safe, gb.cmp(t.op, from, limit)});
    }
    const Op widen = is_unsigned ? Op::ZExt : Op::SExt;
    Inst *bound = gb.make(widen, Ty::I64, {t.bound}), *by = gb.make(widen, Ty::I64, {t.by});
    Inst* rest = less_strides(Ty::I64, bound, by);
    limit = gb.make(Op::Trunc, Ty::I32, {rest});
    Inst* positive = gb.cmp(is_unsigned ? Op::Ne : Op::Sgt, t.by, number(Ty::I32, 0));
    Inst* in_range = gb.cmp(Op::Sge, rest, number(Ty::I64, is_unsigned ? 0 : INT32_MIN));
    Inst* safe = gb.make(Op::And, Ty::I32, {positive, in_range});
    return gb.make(Op::And, Ty::I32, {safe, gb.cmp(t.op, from, limit)});
}

bool LoopUnroller::same_each_time(Block* pre, std::initializer_list<const Inst*> values) {
    const i32 depth = pre->loop_depth;
    auto stays = [&](const Inst* v) {
        return !v || v->is_const() || v->op == Op::Arg || (v->block && v->block->loop_depth < depth);
    };
    if (!depth || !std::ranges::all_of(values, stays)) return false;
    for (const Block* d = pre;; d = d->idom) {
        if (d->loop_depth == depth && any_of(d->preds, [&](const Block* p) { return dominates(d, p); }))
            return Cuda::arch.sm < 100 || !goes_round_once(d);
        if (!d->idom || d->idom == d) return false;
    }
}

Inst* LoopUnroller::rounds_left(IRBuilder& gb, const Limit& t, const Inst* from, i64 by, Block* pre) {
    const Inst* root = nullptr;
    i64 off = 0;
    if (t.by || t.widen || (t.step != 1 && t.step != -1) || !counts_from(from, by, root, off)
        || !same_each_time(pre, {t.bound, root}))
        return nullptr;
    if (t.op == Op::Sle || t.op == Op::Sge) off -= t.step;
    const Ty ty = from->ty;
    Inst* way = root ? gb.make(Op::Sub, ty, {t.bound, const_cast<Inst*>(root)}) : t.bound;
    if (off) way = gb.make(Op::Add, ty, {way, ib_.entry_const(ty, -off)});
    return t.step > 0 ? way : gb.make(Op::Sub, ty, {ib_.entry_const(ty, 0), way});
}

Inst* LoopUnroller::has_rounds(IRBuilder b, Inst* rounds, i64 bits) {
    const Ty ty = rounds->ty;
    Inst* masked = b.make(Op::And, ty, {rounds, ib_.entry_const(ty, bits)});
    return b.cmp(Op::Ne, masked, ib_.entry_const(ty, 0));
}

void LoopUnroller::copy_bounded(Partial& p) {
    Vec<Inst*> exact;
    for (const Limit& x : p.limits)
        if (Inst* sum = p.l.next(x.iv); x.wraps && !x.widen && (x.op == Op::Slt || x.op == Op::Sgt))
            sum->nsw = true, exact.push_back(sum);
    copy(p.l, p.n, p.phis, p.first, true, p.copies);
    for (Inst* sum : exact) sum->nsw = p.copies.vm.get(sum)->nsw = false;
}

Inst* LoopUnroller::joined(const Partial& p, Inst* after, Inst* before) {
    if (!p.entered || after == before) return after;
    for (Inst* i : p.after->phis())
        if (i->ops[0] == after && i->ops[1] == before) return i;
    Inst* i = f_.new_inst(Op::Phi, after->ty);
    p.after->insert_at(0, i);
    set_operands(i, {after, before});
    return i;
}

Inst* LoopUnroller::test_limits(const Partial& p, IRBuilder b, bool whole_copy) {
    Inst* all = nullptr;
    for (usize k = 0; k < p.limits.size(); ++k) {
        const Limit& t = p.limits[k];
        Inst* value = p.copies.vm.get(t.value);
        if (!whole_copy) value = joined(p, value, p.starts[k]);
        Inst* holds = b.cmp(t.op, value, whole_copy ? p.moved[k] : t.bound);
        all = all ? b.make(Op::And, Ty::I32, {all, holds}) : holds;
    }
    return all;
}

void LoopUnroller::enter_rest(Partial& p, Block* exit, usize at) {
    const Loop& l = p.l;
    Block* latch = p.copies.latches.back();
    p.after->preds.push_back(p.guard);
    l.h->preds.set(l.pre_idx, p.after);
    for (usize k = 0; k < p.phis.size(); ++k)
        set_operand(p.phis[k], l.pre_idx, joined(p, p.copies.carried[k], l.start(p.phis[k])));
    for (const Inst* i : exit->phis())
        if (Inst* v = i->ops[at]; v->op == Op::Load && v->block == latch)
            latch->erase_inst(v), ib_.before_terminator(p.after).put(v);
    for (usize k = 0; k < p.phis.size(); ++k) {
        const Inst* next = l.next(p.phis[k]);
        if (!next->block) continue;
        for (const Inst* x : next->block->insts)
            if (x->op == Op::Store && x->ops[1] == next && contains(slots_, x->ops[0]))
                ib_.before_terminator(p.guard).store(next->ty, x->ops[0], p.first[k]->ops[0]);
    }
}

i64 LoopUnroller::mark_of_rest(const Partial& p) const {
    const Loop& l = p.l;
    if (pairs_only_) return few - 1;
    if (p.left == 7 && p.rounds_to_go) return last_three;
    if (p.wide && !p.rounds_to_go) return wide_rest;
    if (p.wide || p.left > 7) return few - (p.n - 1);
    const bool end_together = p.limits.size() == 1 && uniform(p.limits[0].bound) && uniform(p.starts[0]);
    const bool short_rest = l.size * usize(p.n - 1) <= (p.shared_out ? few_size_shared : few_size)
        || (p.n == 4 && l.body.size() == 1 && end_together);
    return p.exact && !p.asked && p.n <= 4 && short_rest ? few - (p.n - 1) : keep_loop;
}

}
