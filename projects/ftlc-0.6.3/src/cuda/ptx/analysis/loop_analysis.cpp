// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

constexpr i64 max_trip = 128, max_asked_trip = 1024, max_few = 8, max_step = 1 << 20;
constexpr usize full_size = 800, full_size_local = 5000, partial_size = 210;

constexpr i64 keep_loop = 1;
constexpr i64 unrolled_some = -1;
constexpr i64 wide_rest = -2;
constexpr i64 few = -100;
constexpr i64 last_three = few - 16;

static i64 few_trips(const Inst* t) {
    if (t->op != Op::CondBr || t->imm >= few || t->imm < last_three) return 0;
    return t->imm == last_three ? 3 : few - t->imm;
}

struct Loop {
    Block *h = nullptr, *latch = nullptr, *pre = nullptr;
    usize pre_idx = 0;
    Vec<Block*> body;
    Vec<u8> in;
    usize size = 0, passed = 0;
    const Block* arm = nullptr;
    bool convergent = false;
    bool local = false;
    bool nest = false;

    [[nodiscard]] bool has(const Block* b) const { return usize(b->id) < in.size() && in[b->id]; }
    [[nodiscard]] bool outside(const Inst* v) const { return !v->block || v->is_const() || !has(v->block); }
    [[nodiscard]] Inst* start(const Inst* phi) const { return phi->ops[pre_idx]; }
    [[nodiscard]] Inst* next(const Inst* phi) const { return phi->ops[1 - pre_idx]; }
    [[nodiscard]] bool is_phi(const Inst* v) const { return v->op == Op::Phi && v->block == h; }
    [[nodiscard]] bool may_leave(const Block* b) const {
        return b->terminator()->op == Op::CondBr && has(b->succs[0]) != has(b->succs[1]);
    }
};

static bool counts(const Inst* i) {
    return i->op != Op::Phi && i->op != Op::Const && i->op != Op::FConst && i->op != Op::Br;
}

static bool calls_atomic(const Inst* i) {
    return i->op == Op::Call && i->callee && i->callee->ptx
        && StringView(i->callee->ptx).find("atom.") != StringView::npos;
}

static bool is_convergent(const Inst* i) {
    if (i->op != Op::Call) return false;
    if (!i->callee) return true;
    if (i->callee->name.starts_with("__ftl_m_")) return false;
    if (!i->callee->ptx) return true;
    if (i->callee->attrs & (FnAttr::Const | FnAttr::Pure)) return false;
    if (!calls_atomic(i)) return true;
    const StringView text = i->callee->ptx;
    return any_of(std::array{"bar.", "barrier", "vote", "shfl", "match", "warp"},
                  [&](const char* word) { return text.find(word) != StringView::npos; });
}

static bool indexes_local(const Inst* a) {
    bool variable = false;
    for (int d = 0; d < 8; ++d) {
        if (a->op == Op::Alloca) return variable && a->imm <= device_split_max;
        if (a->op != Op::Add) return false;
        const Inst *x = a->ops[0], *y = a->ops[1];
        variable |= !y->is_const();
        a = y->op == Op::Alloca || (y->op == Op::Add && x->op != Op::Add && x->op != Op::Alloca) ? y : x;
    }
    return false;
}

static bool find_loop(const Function& f, Block* h, Loop& l, bool nest) {
    if (h->preds.size() != 2) return false;
    for (usize k = 0; k < 2; ++k) {
        Block* p = h->preds[k];
        if (p->rpo >= h->rpo && dominates(h, p)) l.latch = p;
        else l.pre = p, l.pre_idx = k;
    }
    if (!l.latch || !l.pre || (l.latch->succs.size() == 2 && l.latch->succs[0] == l.latch->succs[1])) return false;
    l.h = h;
    l.in.assign(f.blocks.size(), 0);
    loop_body(h, {l.latch}, l.body, l.in);
    for (const Block* b : l.body) {
        if (b != h && loop_header(b)) {
            if (!nest) return false;
            l.nest = true;
        }
        const Inst* t = b->terminator();
        if (!t || (t->op != Op::Br && t->op != Op::CondBr && t->op != Op::Unreachable)) return false;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Alloca) return false;
            l.convergent |= is_convergent(i);
            l.size += counts(i);
            l.local |= (i->op == Op::Load || i->op == Op::Store) && indexes_local(i->ops[0]);
        }
    }
    return l.nest == nest;
}

struct Simulation {
    const Loop& l;
    Vec<Pair<const Inst*, i64>> state;

    bool start(const Inst* p) {
        if (any_of(state, [&](const auto& s) { return s.first == p; })) return true;
        const Inst* v = l.start(p);
        const usize n = state.size();
        if (!v->is_const() || n >= 4) return false;
        state.push_back({p, v->imm});
        i64 x = 0;
        if (value(l.next(p), x)) return true;
        state.resize(n);
        return false;
    }

    bool value(const Inst* v, i64& out, int depth = 0) {
        if (v->is_const()) return out = v->imm, true;
        if (v->op == Op::Phi) {
            if (v->block != l.h || !start(v)) return false;
            for (const auto& [phi, x] : state)
                if (phi == v) return out = x, true;
            return false;
        }
        if (depth > 8 || v->ops.empty() || v->ops.size() > 2 || l.outside(v)) return false;
        i64 x = 0, y = 0;
        if (!value(v->ops[0], x, depth + 1)) return false;
        if (v->ops.size() == 2) {
            if (!value(v->ops[1], y, depth + 1) || !fold_int_binary(v->op, x, y, v->ops[0]->ty == Ty::I64, out))
                return false;
            return out = wrap_to(v->ty, out), true;
        }
        switch (v->op) {
            case Op::SExt: case Op::ZExt: case Op::Trunc: case Op::Neg: case Op::Not:
            case Op::SExt8: case Op::ZExt8: case Op::SExt16: case Op::ZExt16:
                return out = wrap_to(v->ty, fold_int_unary(v->op, x)), true;
            default: return false;
        }
    }

    [[nodiscard]] bool knows(const Inst* v) {
        i64 x = 0;
        return value(v, x);
    }

    bool step() {
        Vec<i64> next;
        for (usize k = 0; k < state.size(); ++k) {
            i64 x = 0;
            if (!value(l.next(state[k].first), x)) return false;
            next.push_back(x);
        }
        for (usize k = 0; k < next.size(); ++k) state[k].second = next[k];
        return true;
    }
};

static const Inst* without_constants(const Inst* v, i64& off) {
    for (; v->op == Op::Add && v->ops[1]->is_const(); v = v->ops[0]) off += v->ops[1]->imm;
    return v;
}

static i64 distance_trip(const Loop& l, const Inst* t, bool stay) {
    if (t->op != (stay ? Op::Ne : Op::Eq)) return 0;
    for (usize k = 0; k < 2; ++k) {
        i64 at = 0, end = 0, from = 0, step = 0;
        const Inst *p = without_constants(t->ops[k], at), *root = without_constants(t->ops[1 - k], end);
        if (!l.is_phi(p) || root->is_const() || !l.outside(root)) continue;
        if (without_constants(l.start(p), from) != root || without_constants(l.next(p), step) != p || !step) continue;
        const i64 way = end - from - at;
        if (way % step == 0 && way / step >= 0 && way / step < max_trip) return way / step + 1;
    }
    return 0;
}

static bool ends(Simulation& s, const Inst* test, bool stay) {
    i64 c = 0;
    if (s.value(test, c)) return (c != 0) != stay;
    return test->op == (stay ? Op::And : Op::Or) && (ends(s, test->ops[0], stay) || ends(s, test->ops[1], stay));
}

static bool only_counts(const Loop& l, const Inst* v, int depth = 0) {
    if (l.outside(v)) return true;
    if (v->op == Op::Phi) {
        const Inst* next = v->block == l.h ? l.next(v) : v;
        return next->op == Op::Add && next->ops[0] == v && next->ops[1]->is_const();
    }
    const bool plain = is_int_compare(v->op) || v->op == Op::And || v->op == Op::Or || v->op == Op::Add
        || v->op == Op::SExt || v->op == Op::ZExt;
    return plain && depth < 6
        && std::ranges::all_of(v->ops, [&](const Inst* o) { return only_counts(l, o, depth + 1); });
}

static bool gains_constants(const Loop& l) {
    Simulation s{l, {}};
    auto of_variable = [](const Inst* o) { return o->op == Op::GlobalAddr || o->op == Op::Alloca; };
    for (const Block* b : l.body)
        for (const Inst* i : b->insts) {
            if (i->op == Op::Phi || i->op == Op::CondBr || is_boolean(i) || i->ops.empty() || s.knows(i)) continue;
            if (i->op == Op::Add && none_of(i->ops, of_variable)) continue;
            if (any_of(i->ops, [&](const Inst* o) { return !o->is_const() && s.knows(o); })) return true;
        }
    return false;
}

static u64 largest(const Inst* v, int depth = 0) {
    if (depth > 8 || v->ty != Ty::I32) return known_umax(v);
    if (v->op == Op::Select) return max(largest(v->ops[1], depth + 1), largest(v->ops[2], depth + 1));
    if (v->op != Op::Add && v->op != Op::Mul) return known_umax(v);
    const u64 a = largest(v->ops[0], depth + 1), b = largest(v->ops[1], depth + 1);
    return min<u64>(v->op == Op::Add ? a + b : a * b, UINT32_MAX);
}

static bool starts_below(const Inst* start, Op op, const Inst* bound) {
    if ((op != Op::Slt && op != Op::Ult) || !start->is_const()) return false;
    if (bound->ty != Ty::I32 || bound->op != Op::Add || !bound->ops[1]->is_const()) return false;
    const i64 first = i32(start->imm), least = i32(bound->ops[1]->imm);
    return first >= 0 && least > first && largest(bound) <= INT32_MAX;
}

static i64 few_rounds(const Loop& l) {
    const Inst* end = l.latch->terminator();
    if (!l.local || end->op != Op::CondBr || l.latch->succs[0] != l.h) return 0;
    const Inst* t = end->ops[0];
    if (t->op != Op::Slt && t->op != Op::Ult) return 0;
    const Inst *next = t->ops[0], *bound = t->ops[1];
    if (next->op != Op::Add || next->ty != Ty::I32 || !next->ops[1]->is_const() || !l.outside(bound)) return 0;
    const Inst* p = next->ops[0];
    if (!l.is_phi(p) || l.next(p) != next || !l.start(p)->is_const()) return 0;
    const i64 from = l.start(p)->imm, step = next->ops[1]->imm;
    const u64 most = largest(bound);
    if (from < 0 || step <= 0 || step > max_step || most > max_few) return 0;
    return max<i64>(1, (i64(most) - from + step - 1) / step);
}

static i64 trip(const Loop& l) {
    const Inst* end = l.latch->terminator();
    const i64 most = end->op == Op::CondBr && end->imm == Cuda::unroll_fully ? max_asked_trip : max_trip;
    i64 best = few_trips(end);
    for (const Block* x : l.body) {
        const Inst* t = x->terminator();
        if (!dominates(x, l.latch) || !l.may_leave(x)) continue;
        const bool stay = l.has(x->succs[0]);
        Simulation s{l, {}};
        for (i64 u = 1; u <= most && (!best || u < best); ++u) {
            if (ends(s, t->ops[0], stay)) {
                if (s.knows(t->ops[0]) || l.local || only_counts(l, t->ops[0]) || gains_constants(l)) best = u;
                break;
            }
            if (s.state.empty() || !s.step()) break;
        }
        if (const i64 n = distance_trip(l, t->ops[0], stay); n && (!best || n < best)) best = n;
    }
    return best ? best : few_rounds(l);
}

static usize full_limit(const Loop& l) { return l.local ? full_size_local : full_size; }

static bool known_in_copy(Simulation& outer, const Loop& r, const Inst* v, const Inst* seen = nullptr, int depth = 0) {
    if (v == seen || outer.knows(v)) return true;
    if (depth > 8 || v->ops.empty() || r.outside(v) || v->op == Op::Load || v->op == Op::Call) return false;
    auto known = [&](const Inst* o, const Inst* counter) { return known_in_copy(outer, r, o, counter, depth + 1); };
    if (v->op != Op::Phi) return std::ranges::all_of(v->ops, [&](const Inst* o) { return known(o, seen); });
    return v->block == r.h && !seen && known(r.start(v), v) && known(r.next(v), v);
}

static bool ends_known_in_copy(const Loop& l, const Loop& r) {
    Simulation outer{l, {}};
    return any_of(r.body, [&](const Block* b) {
        return r.may_leave(b) && known_in_copy(outer, r, b->terminator()->ops[0]);
    });
}

static usize kept(const Function& f, const Loop& l);

static Vec<usize> copies_inside(const Function& f, const Loop& l) {
    Vec<usize> times(f.blocks.size(), 1);
    for (Block* b : l.body) {
        if (b == l.h || !loop_header(b)) continue;
        Loop r;
        if (!find_loop(f, b, r, false)) {
            r = {};
            if (!find_loop(f, b, r, true)) continue;
        }
        const auto n = usize(trip(r));
        usize copies = 1;
        if (n > 1 && kept(f, r) * n <= full_limit(r)) copies = n;
        else if (!n && !r.nest && r.size * 4 <= partial_size && !ends_known_in_copy(l, r)) copies = 5;
        for (const Block* x : r.body) times[x->id] *= copies;
    }
    return times;
}

static usize kept(const Function& f, const Loop& l) {
    Simulation s{l, {}};
    usize n = 0;
    const Vec<usize> times = l.nest ? copies_inside(f, l) : Vec<usize>();
    auto folds = [&](const Inst* i) {
        if (i->op == Op::CondBr) return s.knows(i->ops[0]);
        return i->ty != Ty::None && i->op != Op::Call && i->op != Op::Load && s.knows(i);
    };
    for (const Block* b : l.body)
        for (const Inst* i : b->insts)
            if (counts(i) && !folds(i)) n += l.nest ? times[b->id] : 1;
    return n;
}

static bool adds_up(const Loop& l) {
    if (l.h->count_leading(Op::Phi) > 1) return true;
    const Inst* counter = l.h->insts[0];
    auto chosen = [&](auto& self, const Inst* a, int depth) -> bool {
        if (a == counter) return true;
        return depth < 8 && a->op != Op::Load && a->op != Op::Phi && a->op != Op::Call && !l.outside(a)
            && any_of(a->ops, [&](const Inst* o) { return self(self, o, depth + 1); });
    };
    return any_of(l.body, [&](const Block* b) {
        return any_of(b->insts, [&](const Inst* i) {
            if (is_asm(i, AsmOp::AtomicStore)) return !chosen(chosen, i->ops[1], 0);
            return (calls_atomic(i) || i->op == Op::Store) && !i->ops.empty() && !chosen(chosen, i->ops[0], 0);
        });
    });
}

static bool by_grid(const Inst* v, int depth = 0) {
    if (v->op == Op::Call) return v->callee && v->callee->name.starts_with("%nct");
    const bool passes_on =
        v->op == Op::Mul || v->op == Op::Shl || v->op == Op::SExt || v->op == Op::ZExt || v->op == Op::Add;
    return depth < 6 && passes_on && any_of(v->ops, [&](const Inst* o) { return by_grid(o, depth + 1); });
}

struct Limit {
    Inst *value = nullptr, *bound = nullptr, *iv = nullptr;
    i64 step = 0;
    Inst* by = nullptr;
    Vec<Inst*> plus;
    i64 add = 0;
    Optional<Op> widen;
    Op op = Op::Slt;
    bool wraps = false;
};

static Inst* counter_of(const Loop& l, Inst* v, Limit& r, bool& exact) {
    const Ty ty = v->ty;
    for (int d = 0; d < 6 && v->op != Op::Phi; ++d) {
        if (v->op != Op::Add) return nullptr;
        exact &= v->nsw;
        const usize fixed = l.outside(v->ops[1]) ? 1 : 0;
        Inst* o = v->ops[fixed];
        if (!l.outside(o)) return nullptr;
        if (o->is_const()) r.add += o->imm;
        else r.plus.push_back(o);
        v = v->ops[1 - fixed];
    }
    return l.is_phi(v) && v->ty == ty ? v : nullptr;
}

static bool limit_of(const Loop& l, Inst* cmp, bool stay, Limit& r) {
    if (!is_int_compare(cmp->op) || !l.has(cmp->block)) return false;
    r.op = stay ? cmp->op : inverted_compare(cmp->op), r.value = cmp->ops[0], r.bound = cmp->ops[1];
    if (!l.outside(r.bound)) return false;
    Inst* sum = r.value;
    if ((sum->op == Op::SExt || sum->op == Op::ZExt) && sum->ops[0]->ty == Ty::I32)
        r.widen = sum->op, sum = sum->ops[0];
    bool exact = true;
    const Inst* iv = r.iv = counter_of(l, sum, r, exact);
    if (!iv) return false;
    const Inst* next = l.next(iv);
    if (next->op != Op::Add) return false;
    if (Inst* by = next->ops[next->ops[0] == iv ? 1 : 0]; !by->is_const()) {
        if ((next->ops[0] != iv && next->ops[1] != iv) || by == iv || sum != next || !l.outside(by)) return false;
        if (r.widen && (r.widen != Op::SExt || r.op != Op::Slt)) return false;
        if (by_grid(by) && !adds_up(l)) return false;
        r.by = by;
        return r.op == Op::Slt || r.op == Op::Ult;
    }
    if (next->ops[0] != iv) return false;
    r.step = next->ops[1]->imm;
    if (r.step == 0 || r.step > max_step || r.step < -max_step) return false;
    const bool up = r.op == Op::Slt || r.op == Op::Ult || r.op == Op::Sle;
    const bool down = r.op == Op::Sgt || r.op == Op::Ugt || r.op == Op::Sge;
    if (!(r.step > 0 ? up : down)) return false;
    const bool is_unsigned = r.op == Op::Ult || r.op == Op::Ugt, or_equal = r.op == Op::Sle || r.op == Op::Sge;
    if (sum != next && (!exact || !next->nsw || is_unsigned || r.widen == Op::ZExt)) return false;
    if (r.widen == Op::SExt && is_unsigned && !next->nsw) return false;
    r.wraps = !next->nsw && (r.widen || (r.step != 1 && r.step != -1));
    return !or_equal || next->nsw;
}

static bool branch_says(const Block* at, const Block* next, const Inst* v, Op op, const Inst* bound) {
    const Inst* br = at->terminator();
    if (!br || br->op != Op::CondBr || at->succs.size() != 2 || at->succs[0] == at->succs[1]) return false;
    const bool yes = at->succs[0] == next;
    auto same = [](const Inst* a, const Inst* b) {
        return same_value(a, b)
            || (a->op == b->op && (a->op == Op::SExt || a->op == Op::ZExt) && a->ty == b->ty && a->ops[0] == b->ops[0]);
    };
    auto holds = [&](const Inst* c, Op o, const Inst* x, const Inst* y) {
        return c->op == (yes ? o : inverted_compare(o)) && same(c->ops[0], x) && same(c->ops[1], y);
    };
    Vec<const Inst*> all{br->ops[0]};
    for (usize k = 0; k < all.size() && k < 8; ++k) {
        const Inst* c = all[k];
        if (c->ops.size() != 2) continue;
        if (holds(c, op, v, bound) || holds(c, mirrored_compare(op), bound, v)) return true;
        if (c->op == (yes ? Op::And : Op::Or) && is_boolean(c->ops[0]) && is_boolean(c->ops[1]))
            all.push_back(c->ops[0]), all.push_back(c->ops[1]);
    }
    return false;
}

static bool tested(const Inst* v, Op op, const Inst* bound, const Block* from, const Block* to, int depth = 0) {
    for (int step = 0; step < 4; ++step) {
        if (branch_says(from, to, v, op, bound)) return true;
        if (from->preds.size() != 1) break;
        to = from, from = from->preds[0];
    }
    for (const Block* d = from; d->idom && d->idom != d; d = d->idom)
        if (d->preds.size() == 1 && d->preds[0] == d->idom && branch_says(d->idom, d, v, op, bound)) return true;
    if (depth > 1 || from->preds.size() != 2) return false;
    const bool joined = v->op == Op::Phi && v->block == from;
    for (usize k = 0; k < 2; ++k)
        if (!tested(joined ? v->ops[k] : v, op, bound, from->preds[k], from, depth + 1)) return false;
    return true;
}

static bool counts_from(const Inst* v, i64 by, const Inst*& root, i64& off) {
    struct Way { const Inst* v; i64 off; };
    Vec<Way> ways{{v, 0}};
    bool found = false;
    auto go = [&](const Inst* o, i64 d) {
        d &= by - 1;
        if (const auto seen = find(ways, o, &Way::v); seen != ways.end()) return seen->off == d;
        ways.push_back({o, d});
        return true;
    };
    for (usize k = 0; k < ways.size(); ++k) {
        const Way w = ways[k];
        if (k > 32) return false;
        if (w.v->op == Op::Phi) {
            for (const Inst* o : w.v->ops)
                if (!go(o, w.off)) return false;
        } else if (w.v->op == Op::Add && w.v->ops[1]->is_const()) {
            if (!go(w.v->ops[0], w.off + w.v->ops[1]->imm)) return false;
        } else {
            const Inst* r = w.v->is_const() ? nullptr : w.v;
            const i64 d = (r ? w.off : w.off + w.v->imm) & (by - 1);
            if (found && (r != root || d != off)) return false;
            root = r, off = d, found = true;
        }
    }
    return found;
}

static bool uniform(const Function& f, const Inst* v, int depth = 0) {
    if (v->is_const()) return true;
    if (depth > 6) return false;
    switch (v->op) {
        case Op::Arg: return f.kernel && !f.kernel->params[v->imm].by_ref;
        case Op::Call:
            return v->callee && any_of(std::array{"%nt", "%ct", "%nct"},
                                       [&](const char* s) { return v->callee->name.starts_with(s); });
        case Op::Add: case Op::Sub: case Op::Mul: case Op::Shl: case Op::Shr: case Op::Sar: case Op::And: case Op::Or:
        case Op::SDiv: case Op::UDiv: case Op::SRem: case Op::URem: case Op::SExt: case Op::ZExt: case Op::Trunc:
            return std::ranges::all_of(v->ops, [&](const Inst* o) { return uniform(f, o, depth + 1); });
        default: return false;
    }
}

static bool steps_known(const Loop& l) {
    for (const Inst* p : l.h->phis()) {
        const Inst* v = l.next(p);
        if ((v->op == Op::Add || v->op == Op::Sub) && contains(v->ops, p) && !v->ops[1]->is_const()) return false;
    }
    auto times_counter = [&](const Inst* i) {
        return i->op == Op::Mul && !i->ops[1]->is_const() && any_of(i->ops, [&](const Inst* o) { return l.is_phi(o); });
    };
    return none_of(l.body, [&](const Block* b) { return any_of(b->insts, times_counter); });
}

static i64 most_rounds(const Loop& l, const Vec<Limit>& limits) {
    i64 most = INT32_MAX;
    for (const Limit& x : limits) {
        const bool plain = !x.by && !x.widen && x.step > 0 && x.plus.empty() && x.add == x.step && x.iv->ty == Ty::I32;
        if (!plain || (x.op != Op::Slt && x.op != Op::Ult) || !x.bound->is_const()) continue;
        const i64 bound = i32(x.bound->imm);
        if (bound >= 0 && largest(l.start(x.iv)) <= INT32_MAX)
            most = min(most, max<i64>(1, (bound + x.step - 1) / x.step));
    }
    return most;
}

static usize loaded_words(const Loop& l) {
    auto of_variable = [](const Inst* o) { return base_offset(o, false).base->op == Op::GlobalAddr; };
    auto in_variable = [&](const Inst* p) {
        p = base_offset(p, false).base;
        return p->op == Op::GlobalAddr || (p->op == Op::Add && any_of(p->ops, of_variable));
    };
    usize words = 0;
    for (const Block* b : l.body)
        for (const Inst* i : b->insts)
            if (i->op == Op::Load && !in_variable(i->ops[0])) words += (usize(ty_size(i->mem)) + 3) / 4;
    return words;
}

}
