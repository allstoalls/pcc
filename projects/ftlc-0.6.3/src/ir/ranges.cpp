// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

namespace {

struct CheckRange {
    i64 lo, hi;
};

template <class T>
T* other_operand(T* v, const Inst* x) {
    return v->ops[0] == x ? v->ops[1] : v->ops[1] == x ? v->ops[0] : nullptr;
}

bool fits(__int128 v, Ty t) {
    return t == Ty::I32 ? v >= INT32_MIN && v <= INT32_MAX : v >= INT64_MIN && v <= INT64_MAX;
}

template <class Get>
bool induction_range(const Inst* p, CheckRange& r, Get get, const Block** latch_out = nullptr) {
    const Block* h = p->block;
    if (p->ops.size() != 2 || h->preds.size() != 2) return false;
    for (int back = 0; back < 2; ++back) {
        const Inst* c0 = p->ops[1 - back];
        const Inst* v = p->ops[back];
        const Block* latch = h->preds[back];
        if (v->op != Op::Add || v->ty != p->ty) continue;
        const Inst* s = other_operand(v, p);
        const Inst* br = latch->terminator();
        if (!s || !br || br->op != Op::CondBr || latch->succs.size() != 2) continue;
        const Inst* c = br->ops[0];
        if (!is_int_compare(c->op) || c->ops[1]->ty != p->ty) continue;
        CheckRange init, step;
        if (!get(c0, init) || !get(s, step) || (step.lo <= 0 && step.hi >= 0)) continue;
        i64 d = 0;
        if (const Inst* cv = c->ops[0]; cv != v) {
            if (cv->op != Op::Add || cv->ty != p->ty || !cv->ops[1]->is_const() || step.lo <= 0) continue;
            if (cv->ops[0] == v) d = cv->ops[1]->imm;
            else if (cv->ops[0] == p && s->is_const()) d = const_span(s, cv->ops[1]);
            else continue;
            if (d < 0 || d > (i64{1} << 30)) continue;
        }
        bool stay_if_true = latch->succs[0] == h;
        Op op = stay_if_true ? c->op : inverted_compare(c->op);
        CheckRange kr;
        if (!get(c->ops[1], kr)) {
            bool w = p->ty == Ty::I64;
            kr = {w ? INT64_MIN : INT32_MIN, w ? INT64_MAX : INT32_MAX};
        }
        i64 k = step.lo > 0 ? kr.hi : kr.lo;
        if (d) {
            if (!fits(__int128(k) - d, p->ty)) continue;
            k -= d;
        }
        if (step.lo > 0 && (op == Op::Slt || op == Op::Sle || ((op == Op::Ult || op == Op::Ule) && init.lo >= 0 && k >= 0))) {
            if ((op == Op::Ult || op == Op::Ule) && kr.lo < 0) return false;
            if ((op == Op::Slt || op == Op::Ult) && k == INT64_MIN) return false;
            i64 last = op == Op::Slt || op == Op::Ult ? k - 1 : k;
            r = {init.lo, max(init.hi, last)};
            if (!fits(__int128(r.hi) + step.hi + d, p->ty)) return false;
            if (latch_out) *latch_out = latch;
            return true;
        }
        if (step.hi < 0 && (op == Op::Sgt || op == Op::Sge)) {
            if (op == Op::Sgt && k == INT64_MAX) return false;
            i64 first = op == Op::Sgt ? k + 1 : k;
            r = {min(init.lo, first), init.hi};
            if (!fits(__int128(r.lo) + step.lo, p->ty)) return false;
            if (latch_out) *latch_out = latch;
            return true;
        }
    }
    return false;
}
bool exact_range(Op op, const CheckRange& x, const CheckRange& y, Ty t, CheckRange& r) {
    __int128 c[4];
    if (op == Op::Mul) {
        c[0] = __int128(x.lo) * y.lo, c[1] = __int128(x.lo) * y.hi;
        c[2] = __int128(x.hi) * y.lo, c[3] = __int128(x.hi) * y.hi;
    } else {
        i64 s = op == Op::Add ? 1 : -1;
        c[0] = __int128(x.lo) + s * __int128(s > 0 ? y.lo : y.hi);
        c[1] = __int128(x.hi) + s * __int128(s > 0 ? y.hi : y.lo);
        c[2] = c[0], c[3] = c[1];
    }
    __int128 lo = c[0], hi = c[0];
    for (__int128 v : c) lo = v < lo ? v : lo, hi = v > hi ? v : hi;
    if (!fits(lo, t) || !fits(hi, t)) return false;
    r = {static_cast<i64>(lo), i64(hi)};
    return true;
}
}

bool fold_ranged_checks(Function& f) {
    struct Counter {
        const Inst* p;
        CheckRange r;
        const Block* latch;
    };
    Scratch<Vec<Counter>> counters;
    auto counter_range_of = [&](const Inst* i, CheckRange& r) {
        if (i->is_const()) return r = {i->imm, i->imm}, true;
        for (const Counter& c : counters)
            if (c.p == i) return r = c.r, true;
        return false;
    };
    for (Block* h : f.blocks) {
        if (h->preds.size() != 2) continue;
        for (Inst* p : h->phis()) {
            CheckRange r;
            const Block* latch = nullptr;
            if ((p->ty == Ty::I32 || p->ty == Ty::I64) && induction_range(p, r, counter_range_of, &latch))
                counters.push_back({p, r, latch});
        }
    }
    if (counters.empty() && !sanitize.checks) return false;
    thread_local Vec<CheckRange> table;
    if (table.size() < usize(f.next_id)) table.resize(usize(f.next_id), CheckRange{1, 0});
    Vec<CheckRange>& range = table;
    Scratch<Vec<i32>> set;
    auto put = [&](const Inst* i, CheckRange r) {
        range[i->id] = r;
        set.push_back(i->id);
    };
    for (const Counter& c : counters) put(c.p, c.r);
    auto range_of = [&](const Inst* i, CheckRange& r) {
        r = i->is_const() ? CheckRange{i->imm, i->imm} : range[i->id];
        return r.lo <= r.hi;
    };
    auto known = [&](const Inst* i) {
        const CheckRange& r = range[i->id];
        return r.lo <= r.hi;
    };
    auto derive = [&](Inst* i) {
        if ((i->ty != Ty::I32 && i->ty != Ty::I64) || known(i)) return false;
        CheckRange r, x, y;
        bool ok = false;
        switch (i->op) {
            case Op::Phi: ok = induction_range(i, r, range_of); break;
            case Op::Add:
            case Op::Sub:
            case Op::Mul: ok = range_of(i->ops[0], x) && range_of(i->ops[1], y) && exact_range(i->op, x, y, i->ty, r); break;
            case Op::Shl: {
                const Inst* s = i->ops[1];
                ok = range_of(i->ops[0], x) && s->is_const() && s->imm >= 0 && s->imm <= 32
                    && exact_range(Op::Mul, x, {i64{1} << s->imm, i64{1} << s->imm}, i->ty, r);
                break;
            }
            case Op::SExt: ok = i->ops[0]->ty == Ty::I32 && range_of(i->ops[0], r); break;
            case Op::ZExt: ok = i->ops[0]->ty == Ty::I32 && range_of(i->ops[0], r) && r.lo >= 0; break;
            case Op::And:
                for (int k = 0; k < 2 && !ok; ++k)
                    if (i->ops[k]->is_const() && i->ops[k]->imm >= 0) r = {0, i->ops[k]->imm}, ok = true;
                break;
            default: break;
        }
        if (ok) put(i, r);
        return ok;
    };
    Scratch<Vec<Pair<Inst*, bool>>> divs;
    auto fold = [&](Inst* i) {
        if ((i->op == Op::URem || i->op == Op::SRem || i->op == Op::UDiv || i->op == Op::SDiv)
            && (i->ty == Ty::I32 || i->ty == Ty::I64) && i->ops[1]->is_const()) {
            CheckRange x;
            i64 c = i->ops[1]->imm;
            if (c > 0 && c < (i64{1} << 30) && range_of(i->ops[0], x) && x.lo >= 0 && x.hi < 2 * c)
                divs.push_back({i, x.hi < c});
            return false;
        }
        if (i->op == Op::Ovf && !(i->imm & ovf_unsigned)) {
            CheckRange x, y, r;
            if (!range_of(i->ops[0], x) || !range_of(i->ops[1], y) || !exact_range(ovf_arith(i->imm), x, y, i->ops[0]->ty, r))
                return false;
            become_const(i, 0);
            return true;
        }
        if (!is_int_compare(i->op) || i->ops.size() != 2) return false;
        CheckRange xr, yr;
        if (!range_of(i->ops[0], xr) || !range_of(i->ops[1], yr) || (i->ops[0]->is_const() && i->ops[1]->is_const()))
            return false;
        Ty t = i->ops[0]->ty;
        __int128 x[2] = {xr.lo, xr.hi}, y[2] = {yr.lo, yr.hi};
        if (i->op >= Op::Ult) {
            for (__int128* v : {x, y}) {
                if (v[0] >= 0) continue;
                if (v[1] >= 0 || (t != Ty::I32 && t != Ty::I64)) return false;
                __int128 m = __int128{1} << (t == Ty::I32 ? 32 : 64);
                v[0] += m, v[1] += m;
            }
        }
        int v = -1;
        switch (i->op) {
            case Op::Eq: v = x[1] < y[0] || x[0] > y[1] ? 0 : x[0] == x[1] && y[0] == y[1] && x[0] == y[0] ? 1 : -1; break;
            case Op::Ne: v = x[1] < y[0] || x[0] > y[1] ? 1 : x[0] == x[1] && y[0] == y[1] && x[0] == y[0] ? 0 : -1; break;
            case Op::Slt: case Op::Ult: v = x[1] < y[0] ? 1 : x[0] >= y[1] ? 0 : -1; break;
            case Op::Sle: case Op::Ule: v = x[1] <= y[0] ? 1 : x[0] > y[1] ? 0 : -1; break;
            case Op::Sgt: case Op::Ugt: v = x[0] > y[1] ? 1 : x[1] <= y[0] ? 0 : -1; break;
            case Op::Sge: case Op::Uge: v = x[0] >= y[1] ? 1 : x[1] < y[0] ? 0 : -1; break;
            default: break;
        }
        if (v < 0) return false;
        become_const(i, v);
        return true;
    };
    bool rounds = sanitize.checks;
    for (int round = 0; rounds && round < 3; ++round) {
        bool grew = false;
        for (Inst* i : insts_of(f)) grew |= derive(i);
        if (!grew) break;
    }
    Scratch<Vec<const Block*>> open;
    usize next = 0;
    bool changed = false;
    for (Block* b : f.blocks) {
        for (; next < counters.size() && counters[next].p->block == b; ++next) open.push_back(counters[next].latch);
        if (!rounds && open.empty()) continue;
        for (Inst* i : b->insts) {
            if (!rounds) derive(i);
            changed |= fold(i);
        }
        std::erase(open, b);
    }
    for (auto [i, below] : divs) {
        Inst *x = i->ops[0], *c = i->ops[1];
        IRBuilder ib = IRBuilder(f).before(i);
        if (i->op == Op::UDiv || i->op == Op::SDiv) {
            if (below) {
                become_const(i, 0);
            } else if (i->ty == Ty::I32) {
                i->set_op(Op::Uge), set_operands(i, {x, c});
            } else {
                i->set_op(Op::ZExt), set_operands(i, {ib.cmp(Op::Uge, x, c)});
            }
        } else {
            Inst* lt = below ? ib.constant(Ty::I32, 1) : ib.cmp(Op::Ult, x, c);
            Inst* sub = ib.make(Op::Sub, i->ty, {x, c});
            i->set_op(Op::Select), set_operands(i, {lt, x, sub});
        }
        changed = true;
    }
    for (i32 id : set) range[id] = {1, 0};
    return changed;
}

namespace {
bool as_less(Op op, Inst* a, Inst* b, Inst*& x, Inst*& y, bool& strict) {
    switch (op) {
        case Op::Slt: x = a, y = b, strict = true; return true;
        case Op::Sle: x = a, y = b, strict = false; return true;
        case Op::Sgt: x = b, y = a, strict = true; return true;
        case Op::Sge: x = b, y = a, strict = false; return true;
        default: return false;
    }
}
bool guarded_below(const Block* entry, const Block* to, const Inst* c0, const Inst* n) {
    const Block* g = entry;
    const Inst* br = g->terminator();
    if (!br || br->op != Op::CondBr) {
        if (entry->preds.size() != 1) return false;
        to = entry, g = entry->preds[0], br = g->terminator();
        if (!br || br->op != Op::CondBr) return false;
    }
    if (g->succs.size() != 2 || g->succs[0] == g->succs[1] || (g->succs[0] != to && g->succs[1] != to)) return false;
    Inst* c = br->ops[0];
    if (!is_int_compare(c->op)) return false;
    Op op = g->succs[0] == to ? c->op : inverted_compare(c->op);
    Inst *x, *y;
    bool strict;
    if (!as_less(op, c->ops[0], c->ops[1], x, y, strict) || y != n) return false;
    if (x == c0) return strict;
    return x->is_const() && c0->is_const() && (strict ? x->imm >= c0->imm : x->imm > c0->imm);
}
}

bool fold_loop_bound_compares(Function& f) {
    struct Fact {
        Inst* n;
        Inst* c0;
    };
    UnorderedMap<const Inst*, Fact> facts;
    for (Block* h : f.blocks) {
        if (h->preds.size() != 2) continue;
        for (Inst* p : h->phis()) {
            if ((p->ty != Ty::I32 && p->ty != Ty::I64) || p->ops.size() != 2) continue;
            for (int back = 0; back < 2; ++back) {
                Block* latch = h->preds[back];
                Block* entry = h->preds[1 - back];
                Inst* v = p->ops[back];
                Inst* c0 = p->ops[1 - back];
                if (latch == entry || v->op != Op::Add || v->ty != p->ty) continue;
                Inst* s = other_operand(v, p);
                if (!s || !s->is_const(1)) continue;
                const Inst* br = latch->terminator();
                if (!br || br->op != Op::CondBr || latch->succs.size() != 2 || latch->succs[0] == latch->succs[1])
                    continue;
                Inst* c = br->ops[0];
                if (!is_int_compare(c->op)) continue;
                Op op = latch->succs[0] == h ? c->op : inverted_compare(c->op);
                Inst *x, *n;
                bool strict;
                if (!as_less(op, c->ops[0], c->ops[1], x, n, strict) || !strict || x != v || n == p || n == v) continue;
                if (n->ty != p->ty || !guarded_below(entry, h, c0, n)) continue;
                facts.emplace(p, Fact{n, c0});
                break;
            }
        }
    }
    if (facts.empty()) return false;
    bool changed = false;
    for (Inst* i : insts_of(f)) {
        if (!is_int_compare(i->op) || i->ops.size() != 2) continue;
        Op op = i->op;
        i64 d = 0, lo = 0;
        auto fact_of = [&](const Inst* a) {
            d = a->op == Op::Add && a->ops[1]->is_const() ? a->ops[1]->imm : 0;
            auto it = facts.find(d ? a->ops[0] : a);
            if (it == facts.end() || !d) return it;
            const Inst* c0 = it->second.c0;
            i64 least = a->ty == Ty::I32 ? INT32_MIN : INT64_MIN;
            return d == 1 || (d < 0 && c0->is_const() && c0->imm >= least - d) ? it : facts.end();
        };
        auto it = fact_of(i->ops[0]);
        Inst* o = i->ops[1];
        if (it == facts.end()) {
            it = fact_of(i->ops[1]);
            if (it == facts.end()) continue;
            o = i->ops[0];
            op = mirrored_compare(op);
        }
        const Fact& fa = it->second;
        int v = -1;
        if (o == fa.n && d == 1) {
            v = op == Op::Sle ? 1 : op == Op::Sgt ? 0 : -1;
        } else if (o == fa.n) {
            v = op == Op::Slt || op == Op::Sle || op == Op::Ne ? 1 : op == Op::Sgt || op == Op::Sge || op == Op::Eq ? 0 : -1;
        } else if (o->is_const() && fa.c0->is_const() && !__builtin_add_overflow(fa.c0->imm, d, &lo)) {
            i64 k = o->imm;
            if (op == Op::Sge && k <= lo) v = 1;
            else if (op == Op::Slt && k <= lo) v = 0;
            else if (op == Op::Sgt && k < lo) v = 1;
            else if (op == Op::Sle && k < lo) v = 0;
            else if ((op == Op::Eq || op == Op::Ne) && k < lo) v = op == Op::Ne;
            else if ((op == Op::Uge || op == Op::Ugt || op == Op::Ult || op == Op::Ule) && lo >= 0 && k >= 0 && k <= lo)
                v = op == Op::Uge || (op == Op::Ugt && k < lo) ? 1 : op == Op::Ult ? 0 : -1;
        }
        if (v < 0) continue;
        become_const(i, v);
        changed = true;
    }
    return changed;
}

void expand_ovf(Function& f) {
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Ovf) continue;
            bool flags = arch_info.arch == Arch::A64;
            if (flags && !(i->imm & ovf_unsigned) && (i->imm & 3) != ovf_mul) continue;
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            Inst* x = i->ops[0];
            Inst* y = i->ops[1];
            i64 op = i->imm & 3;
            bool uns = i->imm & ovf_unsigned;
            Op o = ovf_arith(op);
            usize before = b->insts.size();
            Inst* same = nullptr;
            for (usize j = 0; flags && j < k; ++j)
                if (Inst* r = b->insts[j]; r->op == o && r->ty == x->ty && r->ops[0] == x && r->ops[1] == y) same = r;
            if (flags && uns && op == ovf_add) {
                set_form(i, Op::Ult, {same ? same : ib.make(Op::Add, x->ty, {x, y}), x});
            } else if (flags && uns && op == ovf_sub) {
                set_opcode(i, Op::Ult);
                set_operands(i, {x, y});
            } else if (flags && !uns && x->ty == Ty::I32) {
                Inst* w = ib.make(Op::Mul, Ty::I64, {ib.make(Op::SExt, Ty::I64, {x}), ib.make(Op::SExt, Ty::I64, {y})});
                set_form(i, Op::Ne, {w, ib.make(Op::SExt, Ty::I64, {ib.make(Op::Trunc, Ty::I32, {w})})});
            } else if (x->ty == Ty::I32) {
                Op ext = uns ? Op::ZExt : Op::SExt;
                Inst* w = ib.make(o, Ty::I64, {ib.make(ext, Ty::I64, {x}), ib.make(ext, Ty::I64, {y})});
                if (uns) {
                    set_form(i, Op::Ugt, {w, ib.constant(Ty::I64, 0xffffffffll)});
                } else {
                    Inst* hi = ib.make(Op::Sgt, Ty::I32, {w, ib.constant(Ty::I64, INT32_MAX)});
                    Inst* lo = ib.make(Op::Slt, Ty::I32, {w, ib.constant(Ty::I64, INT32_MIN)});
                    i->set_op(Op::Or);
                    set_operands(i, {hi, lo});
                }
            } else if (uns) {
                set_opcode(i, Op::Ult);
                set_operands(i, op == ovf_sub ? OpList{x, y} : OpList{ib.make(Op::Add, Ty::I64, {x, y}), x});
            } else if (op == ovf_mul) {
                Inst* lo = same ? same : ib.make(Op::Mul, Ty::I64, {x, y});
                Inst* hi = ib.make(Op::MulHS, Ty::I64, {x, y});
                set_form(i, Op::Ne, {hi, ib.make(Op::Sar, Ty::I64, {lo, ib.constant(Ty::I64, 63)})});
            } else {
                Inst* r = ib.make(o, Ty::I64, {x, y});
                Inst* p = ib.make(Op::Xor, Ty::I64, {x, op == ovf_add ? r : y});
                Inst* q = ib.make(Op::Xor, Ty::I64, {op == ovf_add ? y : x, r});
                set_form(i, Op::Slt, {ib.make(Op::And, Ty::I64, {p, q}), ib.constant(Ty::I64, 0)});
            }
            set_imm(i, 0);
            k += b->insts.size() - before;
        }
}

}
