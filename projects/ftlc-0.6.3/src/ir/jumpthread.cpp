// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

bool end_noreturn_blocks(Function& f) {
    bool any = false;
    for (Block* b : f.blocks) {
        usize n = b->insts.size();
        usize k = 0;
        bool ub = false;
        for (; k < n; ++k) {
            const Inst* i = b->insts[k];
            if (i->op != Op::Call || !i->callee) continue;
            if (i->callee->never_entered || (i->callee->is_runtime && i->callee->name == "__builtin_unreachable")) {
                ub = true;
                break;
            }
            if (never_returns(i->callee)) break;
        }
        if (k >= n || (!ub && k + 2 == n && b->insts[k + 1]->op == Op::Unreachable)) continue;
        b->truncate(ub ? k : k + 1);
        IRBuilder(f, b).make(Op::Unreachable, Ty::None);
        for (Block* s : b->succs) remove_pred(s, b);
        b->succs.clear();
        any = true;
    }
    if (any) remove_unreachable(f);
    return any;
}

bool infer_noreturn(Module& m) {
    enum : u8 { Check, Settled, Waits, Ends };
    constexpr usize chunk = 32;
    usize n = m.funcs.size();
    Vec<u8> state(n, Check);
    Vec<Pair<u32, u32>> calls_at(n);
    Vec<Vec<const Function*>> calls(n / chunk + 1);
    u64 work = 0;
    for (const Function* f : m.funcs) work += f->blocks.size();
    bool any = false;
    Vec<u32> active, next, ended;
    UnorderedMap<const Function*, Vec<u32>> callers;
    u64 scanned = 0;
    for (;;) {
        bool sparse = !active.empty();
        usize count = sparse ? active.size() : n;
        parallel_runs(count, chunk, 8 * work * work_ns, [&](usize c, usize begin, usize end) {
            Vec<u8> seen;
            Vec<Block*> todo;
            Vec<const Function*>& cs = calls[c];
            for (usize j = begin; j < end; ++j) {
                usize k = sparse ? active[j] : j;
                Function& f = *m.funcs[k];
                if (state[k] != Check) continue;
                if (f.blocks.empty() || (f.attrs & FnAttr::NoReturn)) {
                    state[k] = Settled;
                    continue;
                }
                i32 ids = 0;
                for (const Block* b : f.blocks) ids = max(ids, b->id);
                seen.assign(usize(ids) + 1, 0);
                todo.clear();
                todo.push_back(f.blocks[0]);
                seen[f.blocks[0]->id] = 1;
                u32 first = u32(cs.size());
                bool returns = false;
                while (!todo.empty() && !returns) {
                    Block* b = take_back(todo);
                    bool ends = false;
                    for (const Inst* i : b->insts) {
                        if (i->op == Op::Ret) returns = true;
                        if (i->op != Op::Call || !i->callee) continue;
                        if (never_returns(i->callee)) {
                            ends = true;
                            break;
                        }
                        if (!sparse && !i->callee->blocks.empty()) cs.push_back(i->callee);
                    }
                    if (ends) continue;
                    for (Block* s : b->succs)
                        if (!seen[s->id]) seen[s->id] = 1, todo.push_back(s);
                }
                if (!sparse) calls_at[k] = {first, u32(cs.size())};
                state[k] = !returns ? Ends : !sparse && cs.size() == first ? Settled : Waits;
            }
        });
        ended.clear();
        for (usize j = 0; j < count; ++j) {
            usize k = sparse ? active[j] : j;
            if (state[k] != Ends) continue;
            Function& f = *m.funcs[k];
            f.attrs |= FnAttr::NoReturn;
            for (const Inst* i : f.blocks[0]->insts)
                if (has_side_effects(i->op) || i->op == Op::Load) {
                    f.never_entered = i->op == Op::Unreachable;
                    break;
                }
            state[k] = Settled;
            ended.push_back(u32(k));
        }
        if (ended.empty()) break;
        any = true;
        if (!sparse && scanned < work) {
            scanned += n;
            bool check = false;
            for (usize k = 0; k < n; ++k)
                if (state[k] == Waits) {
                    const Vec<const Function*>& cs = calls[k / chunk];
                    if (std::any_of(cs.begin() + calls_at[k].first, cs.begin() + calls_at[k].second, never_returns))
                        state[k] = Check, check = true;
                }
            if (!check) break;
            continue;
        }
        if (!sparse)
            for (usize k = 0; k < n; ++k)
                if (state[k] == Waits) {
                    check_calls(*m.funcs[k]);
                    for (const Inst* i : m.funcs[k]->calls)
                        if (i->callee) callers[i->callee].push_back(u32(k));
                }
        next.clear();
        work = 0;
        for (u32 k : ended)
            if (auto it = callers.find(m.funcs[k]); it != callers.end())
                for (u32 c : it->second)
                    if (state[c] == Waits) {
                        state[c] = Check;
                        next.push_back(c);
                        work += m.funcs[c]->blocks.size();
                    }
        if (next.empty()) break;
        active.swap(next);
    }
    return any;
}

bool decision_op(Op op) {
    return (op >= Op::Add && op <= Op::Shr) || is_int_compare(op) || op == Op::Select || op == Op::ZExt
#if FTLC_CUDA
        || op == Op::SExt || op == Op::Trunc || op == Op::Const || op == Op::Not || narrow_extension(op);
#else
        || op == Op::SExt || op == Op::Trunc || op == Op::Const || op == Op::Not;
#endif
}

namespace {

bool defined_in(const Block* b, const Inst* v) { return v->block == b; }

bool int_compare(const Inst* c) { return is_int_compare(c->op) && c->ops.size() == 2; }

u8 order_set(Op op) {
    static constexpr u8 set[] = {2, 5, 1, 3, 4, 6, 1, 3, 4, 6};
    return set[int(op) - int(Op::Eq)];
}
int order_kind(Op op) { return op <= Op::Ne ? 0 : op <= Op::Sge ? 1 : 2; }

template <class Visit>
int above_edge(const Block* b, const Block* q, Visit visit) {
    const Block* from = b;
    for (int steps = 0; steps < 8 && q != b; ++steps) {
        if (const Inst* t = q->terminator())
            if (int r = visit(q, from, t); r >= 0) return r;
        if (q->preds.size() != 1) break;
        from = q;
        q = q->preds[0];
    }
    return -1;
}
bool two_way(const Block* at, const Inst* t) {
    return t->op == Op::CondBr && at->succs.size() == 2 && at->succs[0] != at->succs[1];
}

int decided_on_edge(const Block* b, const Block* q, const Inst* v, Op op, const Inst* x, const Inst* y) {
    return above_edge(b, q, [&](const Block* at, const Block* from, const Inst* t) -> int {
        if (two_way(at, t)) {
            bool val = at->succs[0] == from;
            const Inst* c = t->ops[0];
            if (c == v) return val;
            if (x && int_compare(c)) {
                bool direct = same_value(x, c->ops[0]) && same_value(y, c->ops[1]);
                if (direct || (same_value(x, c->ops[1]) && same_value(y, c->ops[0]))) {
                    u8 fact = val ? order_set(c->op) : u8(~order_set(c->op) & 7);
                    u8 want = order_set(op);
                    if (!direct) want = u8((want & 2) | (want & 1) << 2 | (want & 4) >> 2);
                    int kf = order_kind(c->op), kq = order_kind(op);
                    if (kf && kq && kf != kq) fact = fact == 2 ? 2 : (fact & 2) ? 7 : 5;
                    if ((fact & ~want & 7) == 0) return 1;
                    if ((fact & want) == 0) return 0;
                } else if (y->op == Op::Const && (x->ty == Ty::I32 || x->ty == Ty::I64)) {
                    bool kr = c->ops[1]->op == Op::Const;
                    const Inst* fx = kr ? c->ops[0] : c->ops[1];
                    const Inst* fk = kr ? c->ops[1] : c->ops[0];
                    if (fx == x && fk->op == Op::Const) {
                        Op fop = kr ? c->op : mirrored_compare(c->op);
                        int r = implied_by_range(fop, fk->imm, val, op, y->imm, x->ty == Ty::I64);
                        if (r >= 0) return r;
                    }
                }
            }
        }
        return -1;
    });
}

bool masked_test(const Inst* c, const Inst*& x, u64& m, u64& k, bool& eq) {
    if ((c->op != Op::Eq && c->op != Op::Ne) || c->ops.size() != 2 || !c->ops[1]->is_const()) return false;
    const Inst* a = c->ops[0];
    if (c->ops[1]->imm == 0 && (a->op == Op::Eq || a->op == Op::Ne) && masked_test(a, x, m, k, eq)) {
        eq = eq != (c->op == Op::Eq);
        return true;
    }
    if ((a->ty != Ty::I32 && a->ty != Ty::I64) || a->is_const()) return false;
    u64 w = a->ty == Ty::I64 ? ~0ULL : 0xffffffffULL;
    bool masked = a->op == Op::And && a->ops[1]->is_const() && !a->ops[0]->is_const();
    x = masked ? a->ops[0] : a;
    m = masked ? u64(a->ops[1]->imm) & w : w;
    k = u64(c->ops[1]->imm) & w;
    eq = c->op == Op::Eq;
    return true;
}

constexpr usize max_decision = 8, max_work = 6;
constexpr usize max_threaded_preds = 512;
bool copies_within(usize n, usize insts) { return (n - 1) * insts <= max_work * n; }

bool known_on_edges(const Inst* v) {
    const Inst* x;
    u64 m, k;
    bool eq;
    return v->is_const() || masked_test(v, x, m, k, eq);
}

bool masked_test_above(const Block* j, const Block* q) {
    while (q->terminator()->op == Op::Br && q->preds.size() == 1 && q != j) q = q->preds[0];
    const Inst* t = q->terminator();
    return t->op == Op::CondBr && !t->ops[0]->is_const() && known_on_edges(t->ops[0]);
}

int masked_decided(const Block* b, const Block* q, const Inst* v) {
    const Inst* x;
    u64 m, k;
    bool eq;
    if (!masked_test(v, x, m, k, eq) || defined_in(b, x)) return -1;
    return above_edge(b, q, [&](const Block* at, const Block* from, const Inst* t) -> int {
        const Inst* fx;
        u64 fm, fk;
        bool feq;
        if (!two_way(at, t) || !masked_test(t->ops[0], fx, fm, fk, feq) || fx != x) return -1;
        int r = -1;
        if ((at->succs[0] == from) == feq) {
            if ((m & ~fm) == 0) r = (fk & m) == k;
            else if ((fk ^ k) & fm & m) r = 0;
        } else if ((fm & ~m) == 0 && (k & fm) == fk) {
            r = 0;
        }
        return r < 0 ? -1 : eq ? r : !r;
    });
}

bool phis_pass_through(const Block* b, const Block* s) {
    usize kb = pred_index(s, b);
    for (const Inst* p : s->phis())
        if (p->ops[kb]->op != Op::Phi && defined_in(b, p->ops[kb])) return false;
    return true;
}

void add_edge_through(Block* b, usize k, Block* s, Vec<u32>& uses) {
    usize kb = pred_index(s, b);
    s->preds.push_back(b->preds[k]);
    for (Inst* p : s->phis()) {
        Inst* v = p->ops[kb];
        if (v->op == Op::Phi && defined_in(b, v)) v = v->ops[k];
        add_operand(p, v);
        ++uses[v->id];
    }
}

void drop_phi_uses(const Block* b, usize k, Vec<u32>& uses) {
    for (const Inst* p : b->phis()) --uses[p->ops[k]->id];
}

}

static bool pinned_on_edge(const Function& f, const Block* b, const Block* q, const Inst* v, i64& out) {
    return above_edge(b, q, [&](const Block* at, const Block* from, const Inst* t) -> int {
        if (two_way(at, t)) {
            const Inst* c = t->ops[0];
            bool val = at->succs[0] == from;
            if (int_compare(c) && (c->op == Op::Eq) == val && (c->op == Op::Eq || c->op == Op::Ne)) {
                const Inst* k = c->ops[0] == v ? c->ops[1] : c->ops[1] == v ? c->ops[0] : nullptr;
                if (k && k->is_const()) return out = k->imm, 1;
            }
        } else if (t->op == Op::Switch && t->ops[0] == v && from != at->succs[0]) {
            u32 k = u32(find(at->succs, from) - at->succs.begin());
            const SwitchCase* one = nullptr;
            usize n = 0;
            for (auto [c, end] = switch_cases(f, t); c != end; ++c)
                if (c->succ == k) one = c, ++n;
            if (n == 1 && one->lo == one->hi) return out = const_imm(v->ty, i64(one->lo)), 1;
            return 0;
        }
        return -1;
    }) == 1;
}

static bool held_on_entry(const Inst* h, Op op, const Inst* n) {
    const Block* hb = h->block;
    if (!n->is_const() && (!n->block || n->block == hb || !n->block->preds.empty())) return false;
    if (hb->preds.size() > 4 || h->ops.size() != hb->preds.size()) return false;
    for (usize k = 0; k < hb->preds.size(); ++k) {
        const Inst* o = h->ops[k];
        if (o == h) continue;
        if (o->is_const() && n->is_const()) {
            if (!eval_compare(op, o->imm, n->imm, o->ty == Ty::I64)) return false;
        } else if (decided_on_edge(hb, hb->preds[k], nullptr, op, o, n) != 1) {
            return false;
        }
    }
    return true;
}

bool value_on_edge(const Block* b, const Block* q, const Inst* v, int depth, i64& out, bool decide) {
    if (v->op == Op::Const) return out = v->imm, true;
    if (!defined_in(b, v)) {
        if (!decide) return false;
        int r = int_compare(v) ? decided_on_edge(b, q, v, v->op, v->ops[0], v->ops[1])
                               : decided_on_edge(b, q, v, v->op, nullptr, nullptr);
        if (r == 1 && !is_compare(v->op)) return false;
        return r >= 0 && (out = r, true);
    }
    if (depth > 6) return false;
    if (v->op == Op::Phi) {
        const Inst* o = v->ops[pred_index(b, q)];
        return !defined_in(b, o) && value_on_edge(b, q, o, depth + 1, out, decide);
    }
    if (v->op == Op::Select) {
        i64 c;
        return value_on_edge(b, q, v->ops[0], depth + 1, c, decide)
            && value_on_edge(b, q, v->ops[c ? 1 : 2], depth + 1, out, decide);
    }
    if (v->op == Op::ZExt || v->op == Op::SExt || v->op == Op::Trunc || v->op == Op::Not) {
        i64 x;
        if (!value_on_edge(b, q, v->ops[0], depth + 1, x, decide)) return false;
        out = v->op == Op::ZExt ? i64(u32(x))
            : v->op == Op::Not  ? ~x
                                : i64(i32(x));
        return true;
    }
#if FTLC_CUDA
    if (narrow_extension(v->op)) {
        i64 x;
        if (!value_on_edge(b, q, v->ops[0], depth + 1, x, decide)) return false;
        return out = narrow_extended(v->op, x), true;
    }
#endif
    if (v->ops.size() != 2 || (v->ops[0]->ty != Ty::I32 && v->ops[0]->ty != Ty::I64)) return false;
    i64 x, y;
    if (!value_on_edge(b, q, v->ops[0], depth + 1, x, decide)
        || !value_on_edge(b, q, v->ops[1], depth + 1, y, decide)) {
        if (!decide || !int_compare(v)) return false;
        const Inst* ops[2];
        for (int k = 0; k < 2; ++k) {
            const Inst* o = v->ops[k];
            if (defined_in(b, o)) {
                if (o->op != Op::Phi) return false;
                o = o->ops[pred_index(b, q)];
            }
            ops[k] = o;
        }
        int r = decided_on_edge(b, q, nullptr, v->op, ops[0], ops[1]);
        if (r < 0 && ops[0]->op == Op::Phi && held_on_entry(ops[0], v->op, ops[1])) r = 1;
        if (r < 0 && ops[1]->op == Op::Phi && held_on_entry(ops[1], mirrored_compare(v->op), ops[0])) r = 1;
        return r >= 0 && (out = r, true);
    }
    switch (v->op) {
        case Op::And: out = x & y; return true;
        case Op::Or: out = x | y; return true;
        case Op::Xor: out = x ^ y; return true;
        default:
            if (!int_compare(v)) return false;
            out = eval_compare(v->op, x, y, v->ops[0]->ty == Ty::I64);
            return true;
    }
}

bool fold_edge_decided_compares(Function& f, Vec<Block*>* joins) {
    bool changed = false;
    for (Block* h : f.blocks) {
        if (h->preds.size() < 2) continue;
        if (joins && h != f.blocks[0] && h->insts[0]->op == Op::Phi
            && copies_within(h->preds.size(), h->insts.size() - h->count_leading(Op::Phi) - 1)
            && std::ranges::all_of(h->preds, [&](const Block* q) { return masked_test_above(h, q); })
            && std::ranges::all_of(h->insts, [](const Inst* p) {
                   return p->op != Op::Phi || std::ranges::all_of(p->ops, known_on_edges);
               }))
            joins->push_back(h);
        for (Inst* c : h->insts) {
            if (!is_int_compare(c->op) || c->ops.size() != 2
                || !((c->ops[0]->op == Op::Phi && c->ops[0]->block == h)
                     || (c->ops[1]->op == Op::Phi && c->ops[1]->block == h)))
                continue;
            i64 v = -1, x = 0;
            for (const Block* q : h->preds)
                if (!value_on_edge(h, q, c, 0, x, true) || (v >= 0 && x != v)) {
                    v = -1;
                    break;
                } else {
                    v = x;
                }
            if (v < 0) continue;
            become_const(c, v);
            changed = true;
        }
    }
    return changed;
}

static bool copy_joins_into_deciding_preds(Function& f, const Vec<Block*>& joins) {
    auto pure_checks = [](const Block* b) {
        const Inst* t = b->terminator();
        if (!t || (t->op != Op::Br && t->op != Op::CondBr) || (b->succs.size() == 2 && b->succs[0] == b->succs[1]))
            return false;
        return std::all_of(b->insts.begin(), b->insts.end() - 1, [](const Inst* i) {
            return i->op == Op::Phi || decision_op(i->op);
        });
    };
    auto cost = [](const Block* b) {
        return usize(count_if(b->insts, [](const Inst* i) {
            return i->op != Op::Phi && i->op != Op::Const && i->op != Op::Br;
        }));
    };
    bool rpo = false, any = false;
    Vec<u32> uses;
    Vec<Block*> region, deciding;
    for (usize bi = 0; bi < joins.size(); ++bi) {
        Block* j = joins[bi];
        if (j->preds.size() < 2 || !pure_checks(j)) continue;
        auto decided_preds = [&](const Block* d) {
            deciding.clear();
            const Inst* t = d->terminator();
            const Inst* x;
            u64 m, k;
            bool eq;
            if (d->preds.size() != 1 || !t || t->op != Op::CondBr || d->insts.size() > max_decision + 1
                || !masked_test(t->ops[0], x, m, k, eq) || !pure_checks(d)
                || any_of(region, [&](const Block* r) { return defined_in(r, x); }))
                return false;
            bool chain = false;
            for (const Block* s : d->succs) {
                const Inst* st = s->terminator();
                const Inst* sx;
                chain |= s->preds.size() == 1 && st && st->op == Op::CondBr && masked_test(st->ops[0], sx, m, k, eq)
                    && sx == x;
            }
            if (!chain) return false;
            for (usize kp = 0; kp < j->preds.size(); ++kp) {
                Block* p = j->preds[kp];
                Inst* pt = p->terminator();
                bool constants = true;
                for (const Inst* phi : j->phis())
                    constants &= phi->ops[kp]->is_const() || masked_decided(j, p, phi->ops[kp]) >= 0;
                if (!constants || p == j || !pt || (pt->op != Op::Br && pt->op != Op::CondBr)
                    || std::ranges::count(p->succs, j) != 1 || masked_decided(j, p, t->ops[0]) < 0)
                    return false;
                deciding.push_back(p);
            }
            return true;
        };
        region.assign(1, j);
        usize c = cost(j);
        Block* d = nullptr;
        while (!d && copies_within(j->preds.size(), c)) {
            Block* cur = region.back();
            Block* next = nullptr;
            for (Block* s : cur->succs)
                if (s != j && s->preds.size() == 1 && !d) {
                    if (decided_preds(s)) d = s;
                    else if (!next && pure_checks(s)) next = s;
                }
            if (d || !next) break;
            region.push_back(next);
            c += cost(next);
        }
        if (!d || !copies_within(j->preds.size(), c)) continue;
        bool ok = true;
        if (uses.empty()) count_operand_uses(f, uses);
        auto in_region = [&](const Block* b) { return contains(region, b); };
        for (const Block* r : region)
            for (const Inst* o : r->insts) {
                u32 inside = 0;
                for (const Block* x : region) {
                    for (const Inst* i : x->insts)
                        for (const Inst* y : i->ops) inside += y == o;
                    for (const Block* s : x->succs)
                        if (!in_region(s))
                            for (const Inst* p : s->phis()) inside += p->ops[pred_index(s, x)] == o;
                }
                ok &= usize(o->id) < uses.size() && inside == uses[o->id];
            }
        if (!ok) continue;
        if (!rpo) {
            compute_rpo(f), rpo = true;
            bi = usize(-1);
            continue;
        }
        ok = std::ranges::all_of(j->preds, [&](const Block* p) { return p->rpo < j->rpo; });
        for (const Block* r : region)
            for (const Block* s : r->succs) ok &= s->rpo > r->rpo;
        if (!ok) continue;
        for (Block* p : deciding) {
            ValueMap vm;
            usize kp = pred_index(j, p);
            for (Inst* phi : j->phis()) vm.set(phi, phi->ops[kp]);
            Vec<Block*> copies;
            const u64 part = f.profiled ? edge_count(f, p, j) : 0, whole = j->count;
            for (Block* r : region) {
                Block* to = f.new_block();
                if (f.profiled) move_count(r, to, part, whole);
                copies.push_back(to);
                for (const Inst* i : r->insts) {
                    if (i->op == Op::Phi) continue;
                    Inst* x = clone_mapped(f, i, to, vm);
                    bool ints = (x->ty == Ty::I32 || x->ty == Ty::I64)
                        && std::ranges::all_of(x->ops, [](const Inst* o) { return o->op == Op::Const; });
                    i64 r = 0;
                    if (ints && x->ops.size() == 1 && (x->op == Op::ZExt || x->op == Op::SExt) && x->ops[0]->ty == Ty::I32)
                        become_const(x, x->op == Op::ZExt ? i64(u32(x->ops[0]->imm))
                                                          : i32(x->ops[0]->imm));
                    else if (ints && x->ops.size() == 2 && x->ops[0]->ty == x->ops[1]->ty
                             && fold_int_binary(x->op, x->ops[0]->imm, x->ops[1]->imm, x->ops[0]->ty == Ty::I64, r))
                        become_const(x, wrap_to(x->ty, r));
                }
            }
            uses.resize(usize(f.next_id), 0);
            for (usize k = 0; k < region.size(); ++k) {
                Block* to = copies[k];
                for (Inst* x : to->insts)
                    for (Inst* o : x->ops) ++uses[o->id];
                for (Block* s : region[k]->succs) {
                    if (k + 1 < region.size() && s == region[k + 1]) {
                        to->succs.push_back(copies[k + 1]);
                        copies[k + 1]->preds.push_back(to);
                        continue;
                    }
                    usize ks = pred_index(s, region[k]);
                    to->succs.push_back(s);
                    s->preds.push_back(to);
                    for (Inst* phi : s->phis()) {
                        Inst* v = vm.get(phi->ops[ks]);
                        add_operand(phi, v);
                        ++uses[v->id];
                    }
                }
            }
            if (Inst* t = region.back()->terminator(); f.profiled && t->op == Op::CondBr)
                if (const Inst* c = copies.back()->terminator()->ops[0]; c->op == Op::Const)
                    if (f32 e = taken_share(t); e >= 0) {
                        f64 gone = f64(copies.back()->count), was = f64(region.back()->count) + gone;
                        set_taken_share(t, f32(max(f64(e) * was - (c->imm ? gone : 0), 0.0) / max(was - gone, 1.0)));
                    }
            p->succs.replace(j, copies[0]);
            copies[0]->preds.push_back(p);
            remove_pred(j, p);
        }
        any = true;
        f.cfg_changed();
    }
    if (any) remove_unreachable(f);
    return any;
}

#if FTLC_CUDA
#include "cuda/ir/jumpthread.h"
bool thread_decided_branches(Function& f, bool copy_joins, bool in_loops) {
    if (!in_loops) compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
    auto excluded = [&](const Block* b) { return b == f.blocks[0] || (!in_loops && b->loop_depth > 0); };
    auto out_of_loop = [&](const Block* p) {
        if (in_loops) return false;
        auto in_loop = [](const Block* q) { return q->loop_depth > 0; };
        return in_loop(p) || (p->succs.size() == 1 && std::ranges::any_of(p->preds, in_loop));
    };
#else
bool thread_decided_branches(Function& f, bool copy_joins) {
#endif
    Vec<Block*> joins;
    bool folded = fold_edge_decided_compares(f, copy_joins ? &joins : nullptr);
    bool masked = !joins.empty() && copy_joins_into_deciding_preds(f, joins);
    folded |= masked;
    auto is_decision_block = [&](const Block* b) {
        if (b->preds.size() < 2 || b->preds.size() > max_threaded_preds || b->insts.size() > max_decision + 1
#if FTLC_CUDA
            || excluded(b))
#else
            || b == f.blocks[0])
#endif
            return false;
        const Inst* t = b->terminator();
        if (!t || (t->op != Op::CondBr && t->op != Op::Switch) || b->succs.size() < 2
            || b->succs[0] == b->succs[1]) return false;
        for (const Inst* i : b->insts)
            if (i != t && i->op != Op::Phi && !decision_op(i->op)) return false;
        return true;
    };
    auto decided_edge = [&](const Block* b, usize k, i64& c) {
        const Block* q = b->preds[k];
        const Inst* qt = q->terminator();
#if FTLC_CUDA
        if (q == b || out_of_loop(q) || !qt || (qt->op != Op::Br && qt->op != Op::CondBr) || q->succs.size() > 2
#else
        if (q == b || !qt || (qt->op != Op::Br && qt->op != Op::CondBr) || q->succs.size() > 2
#endif
            || (q->succs.size() == 2 && q->succs[0] == q->succs[1]))
            return false;
        const Inst* t = b->terminator();
        if (int r = masked ? masked_decided(b, q, t->ops[0]) : -1; r >= 0) return c = r, true;
#if FTLC_CUDA
        if (value_on_edge(b, q, t->ops[0], 0, c, true)) return !between_short_arms(b, k, t);
#else
        if (value_on_edge(b, q, t->ops[0], 0, c, true)) return true;
#endif
        if (t->op != Op::Switch) return false;
        const Inst* v = t->ops[0];
        if (v->op == Op::Phi && defined_in(b, v)) v = v->ops[k];
        return !defined_in(b, v) && pinned_on_edge(f, b, q, v, c);
    };
    auto successor_taken = [&](const Block* b, i64 c) {
        const Inst* t = b->terminator();
        return t->op == Op::Switch ? switch_succ(f, t, c) : c ? 0u : 1u;
    };
    auto forwardable_phi_edge = [&](const Block* b, usize k) {
        const Block* q = b->preds[k];
        const Inst* qt = q->terminator();
        const Inst* c = b->terminator()->ops[0];
#if FTLC_CUDA
        return q != b && !out_of_loop(q) && qt && qt->op == Op::Br && c->op == Op::Phi && defined_in(b, c)
            && !c->ops[k]->is_const();
#else
        return q != b && qt && qt->op == Op::Br && c->op == Op::Phi && defined_in(b, c) && !c->ops[k]->is_const();
#endif
    };
    bool sunk = false;
    {
        Vec<u32> wuses;
        bool rpo = false;
        Vec<Inst*> work, decision;
        for (usize bi = 0; bi < f.blocks.size(); ++bi) {
            Block* b = f.blocks[bi];
#if FTLC_CUDA
            if (b->preds.size() < 2 || b->insts.size() > max_decision + max_work + 1 || excluded(b)) continue;
#else
            if (b->preds.size() < 2 || b->insts.size() > max_decision + max_work + 1 || b == f.blocks[0]) continue;
#endif
            Inst* t = b->terminator();
            if (!t || t->op != Op::CondBr || b->succs.size() != 2 || b->succs[0] == b->succs[1]) continue;
            auto in_decision = [&](const Inst* v) { return contains(decision, v); };
            decision.clear();
            decision.push_back(t->ops[0]);
            bool ok = true;
            for (usize w = 0; w < decision.size() && ok; ++w) {
                Inst* v = decision[w];
                if (!defined_in(b, v) || v->op == Op::Phi) continue;
                ok = decision_op(v->op);
                for (Inst* o : v->ops)
                    if (!in_decision(o)) decision.push_back(o);
            }
            if (!ok) continue;
            work.clear();
            for (Inst* i : b->insts)
                if (i != t && i->op != Op::Phi && !in_decision(i)) work.push_back(i);
            if (work.empty() || work.size() > max_work || b->insts.size() - work.size() > max_decision + 1) continue;
            for (const Inst* i : work) ok &= i->op == Op::Load || i->op == Op::Store || decision_op(i->op);
            if (!ok) continue;
            bool decided = false;
            for (usize k = 0; k < b->preds.size() && !decided; ++k) {
                i64 c;
                decided = decided_edge(b, k, c);
            }
            if (!decided) continue;
            if (!rpo) {
                compute_rpo(f), rpo = true;
                bi = usize(-1);
                continue;
            }
            for (const Block* q : b->preds) ok &= q->rpo < b->rpo;
            for (const Block* s : b->succs) ok &= s->rpo > b->rpo;
            if (!ok) continue;
            auto sites = [&](const Block* s, auto&& at) {
                bool own = s->preds.size() == 1;
                const Block* from = own ? s : b;
                for (Inst* i : s->insts)
                    for (usize j = 0; j < i->ops.size(); ++j)
                        if (i->op == Op::Phi ? !own && s->preds[j] == b : own) at(i, j);
                for (usize k = 0; own && k < s->succs.size(); ++k)
                    if (k == 0 || s->succs[k] != s->succs[0])
                        for (Inst* i : s->succs[k]->insts)
                            for (usize j = 0; i->op == Op::Phi && j < i->ops.size(); ++j)
                                if (s->succs[k]->preds[j] == from) at(i, j);
            };
            bool memory = any_of(work, [](const Inst* i) {
                return i->op == Op::Load || i->op == Op::Store;
            });
            if (wuses.empty()) count_operand_uses(f, wuses);
            for (const Inst* o : work) {
                u32 inside = 0;
                for (const Inst* i : work)
                    for (const Inst* x : i->ops) inside += x == o;
                for (const Block* s : b->succs)
                    if (!memory) sites(s, [&](Inst* i, usize j) { inside += i->ops[j] == o; });
                ok &= usize(o->id) < wuses.size() && inside == wuses[o->id];
            }
            if (!ok) continue;
            for (usize k = 0; k < 2; ++k) {
                Block* s = b->succs[k];
                Vec<Pair<Inst*, usize>> reads;
                if (!memory) sites(s, [&](Inst* i, usize j) { reads.push_back({i, j}); });
                Block* to = s;
                if (s->preds.size() > 1) to = split_edge(f, b, k);
                usize at = to->count_leading(Op::Phi);
                ValueMap vm;
                for (const Inst* i : work) {
                    Inst* c = clone_inst(f, i);
                    for (Inst* o : i->ops) c->ops.push_back(vm.get(o));
                    vm.set(i, c);
                    to->insert_at(at++, c);
                }
                for (auto [i, j] : reads) set_operand(i, j, vm.get(i->ops[j]));
            }
            b->erase_if([&](Inst* i) { return contains(work, i); });
            sunk = true;
        }
    }
    bool any_edge = sunk;
    for (const Block* b : f.blocks) {
        if (!is_decision_block(b)) continue;
        for (usize k = 0; k < b->preds.size() && !any_edge; ++k) {
            i64 c;
            any_edge = decided_edge(b, k, c) || forwardable_phi_edge(b, k);
        }
        if (any_edge) break;
    }
    if (!any_edge) return folded || sunk;
    compute_rpo(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    bool any = false, orphaned = false;
    Vec<u8> in_b;
    auto outside_uses = [&](const Block* b) {
        if (in_b.size() < usize(f.next_id)) in_b.resize(usize(f.next_id), 0);
        u32 n = 0;
        for (const Inst* o : b->insts) {
            n += uses[o->id];
            in_b[o->id] = 1;
        }
        auto inside = [&](const Inst* x) { return in_b[x->id]; };
        for (const Inst* i : b->insts)
            for (const Inst* x : i->ops) n -= inside(x);
        for (const Block* s : b->succs) {
            usize ks = pred_index(s, b);
            for (const Inst* p : s->phis()) n -= inside(p->ops[ks]);
        }
        for (const Inst* o : b->insts) in_b[o->id] = 0;
        return n;
    };
    bool doms = false;
    Vec<i32> edge_seen;
    Vec<Block*> stale;
    auto rehome = [&](Block* s, Block* b) {
        if (!doms || s->idom != b) return;
        Block* d = b->idom;
        stale.push_back(b);
        s->idom = d;
        if (d) d->add_dom_child(s);
    };
    Vec<Pair<Block*, Block*>> walk;
    auto thread_whole = [&](Block* b) {
        Vec<Block*> to;
        usize n_to = 0;
        usize dup_at = SIZE_MAX;
        if (usize n = b->preds.size(); n <= 16) {
            for (usize k = 1; k < n && dup_at == SIZE_MAX; ++k)
                for (usize j = 0; j < k; ++j)
                    if (b->preds[j] == b->preds[k]) dup_at = k;
        } else {
            Vec<Pair<Block*, usize>> by;
            by.reserve(n);
            for (usize k = 0; k < n; ++k) by.push_back({b->preds[k], k});
            sort(by, std::ranges::less{});
            for (usize k = 1; k < n; ++k)
                if (by[k].first == by[k - 1].first) dup_at = min(dup_at, by[k].second);
        }
        for (usize k = 0; k < b->preds.size(); ++k) {
            i64 c;
            Block* q = b->preds[k];
            i32 seen = edge_seen[k];
            bool d = seen < 0 ? decided_edge(b, k, c) : seen > 0;
            u32 tk = seen > 0 ? u32(seen - 1) : d ? successor_taken(b, c) : 0;
            edge_seen[k] = d ? 1 + i32(tk) : 0;
            Block* s = d ? b->succs[tk] : nullptr;
            if (s && contains(q->succs, s)) s = nullptr;
            if (k == dup_at) return false;
            to.push_back(s);
            n_to += s != nullptr;
        }
        if (!n_to) return false;
        bool whole = n_to == to.size();
        u32 want = outside_uses(b);
        if (!want) return false;
        if (!std::ranges::all_of(b->succs, [&](const Block* s) { return phis_pass_through(b, s); })) return false;
        if (!doms) {
            Vec<Block*> before(b->preds.begin(), b->preds.end());
            edge_seen.clear();
            compute_rpo(f);
            compute_dominators(f);
            doms = true;
            if (!std::equal(before.begin(), before.end(), b->preds.begin(), b->preds.end())) return false;
        }
        struct Use {
            Inst* user;
            usize op;
            Block* in;
            Block* at;
            Block* s;
        };
        Vec<Use> found;
        auto use = [&](Inst* i, usize k, Block* x, Block* at, Block* s) {
            Inst* o = i->ops[k];
            if (o->block != b) return true;
            if (o->op != Op::Phi || !s) return false;
            found.push_back({i, k, x, at, s});
            return true;
        };
        walk.clear();
        for (Block* c : b->dom_children())
            if (c->idom == b) walk.push_back({c, c->preds.size() == 1 && c->preds[0] == b ? c : nullptr});
        for (usize w = 0; w < walk.size() && found.size() < want; ++w) {
            auto [y, s] = walk[w];
            for (Inst* i : y->insts)
                if (i->op != Op::Phi)
                    for (usize k = 0; k < i->ops.size(); ++k)
                        if (!use(i, k, y, y, s)) return false;
            for (Block* x : y->succs) {
                usize k = pred_index(x, y);
                for (Inst* i : x->phis())
                    if (!use(i, k, x, y, s)) return false;
            }
            for (Block* c : y->dom_children())
                if (c->idom == y) walk.push_back({c, s});
        }
        if (found.size() != want) return false;
        Vec<Block*> from(b->preds.begin(), b->preds.end());
        Vec<Pair<Inst*, Vec<Inst*>>> was;
        for (Inst* p : b->phis()) was.push_back({p, Vec<Inst*>(p->ops.begin(), p->ops.end())});
        auto value_from = [&](Inst* p, Block* q) -> Inst* {
            if (q == b) return p;
            usize k = usize(find(from, q) - from.begin());
            for (auto& [ph, ops] : was)
                if (ph == p) return ops[k];
            return nullptr;
        };
        for (usize k = 0; k < from.size(); ++k) {
            Block* q = from[k];
            Block* s = to[k];
            if (!s) continue;
            usize kb = pred_index(s, b);
            leave_count(f, q, b, int(find(b->succs, s) - b->succs.begin()));
            s->preds.push_back(q);
            for (Inst* p : s->phis()) {
                Inst* v = p->ops[kb];
                if (v->op == Op::Phi && defined_in(b, v)) v = v->ops[k];
                add_operand(p, v);
                ++uses[v->id];
            }
            q->succs.replace(b, s);
            rehome(s, b);
        }
        if (whole)
            for (Block* s : b->succs) remove_pred(s, b);
        else
            keep_preds(b, [&](usize k) { return !to[k]; });
        Vec<Pair<Pair<Inst*, Block*>, Inst*>> made;
        for (const Use& u : found) {
            bool entered = false;
            for (usize k = 0; k < from.size(); ++k) entered |= to[k] == u.s;
            if (!entered) continue;
            usize op = u.user->op == Op::Phi ? pred_index(u.in, u.at) : u.op;
            Inst* p = u.user->ops[op];
            Inst* v = nullptr;
            for (auto& [key, val] : made)
                if (key.first == p && key.second == u.s) v = val;
            if (!v) {
                if (u.s->preds.size() == 1) {
                    v = value_from(p, u.s->preds[0]);
                } else {
                    v = IRBuilder(f).at_index(u.s, 0).make(Op::Phi, p->ty);
                    uses.resize(usize(f.next_id), 0);
                    for (Block* q : u.s->preds) {
                        Inst* x = value_from(p, q);
                        add_operand(v, x);
                        ++uses[x->id];
                    }
                }
                made.push_back({{p, u.s}, v});
            }
            set_operand(u.user, op, v);
            ++uses[v->id];
            --uses[p->id];
        }
        if (whole) {
            b->preds.clear();
            b->succs.clear();
        }
        return true;
    };
    Vec<Block*> blocks(f.blocks.begin(), f.blocks.end());
    for (Block* b : blocks) {
        if (!is_decision_block(b)) continue;
        edge_seen.assign(b->preds.size(), -1);
        if (Inst* c = b->terminator()->ops[0]; int_compare(c) && defined_in(b, c)) {
            i64 v0 = 0;
            bool alike = true;
            for (usize k = 0; k < b->preds.size() && alike; ++k) {
                i64 v = 0;
                bool d = decided_edge(b, k, v);
                edge_seen[k] = d ? 1 + i32(successor_taken(b, v)) : 0;
                alike = d && (k == 0 || v == v0);
                if (k == 0) v0 = v;
            }
            if (alike) {
                become_const(c, v0);
                any = true;
                continue;
            }
        }
        bool ok = true;
        for (const Block* q : b->preds) ok &= q->rpo < b->rpo;
        bool back = false;
        for (const Block* s : b->succs) back |= s->rpo <= b->rpo;
        if (!ok) continue;
        if (!back && thread_whole(b)) {
            edge_seen.clear();
            any = true;
            orphaned |= b->preds.empty();
            if (b->preds.empty()) continue;
        }
        bool checked = false;
        for (usize k = b->preds.size(); k-- > 0;) {
            i64 c = 0;
            bool passed = false;
            i32 seen = k < edge_seen.size() ? edge_seen[k] : -1;
            bool decided = seen > 0;
            u32 succ = seen > 0 ? u32(seen - 1) : 0;
            if (seen < 0 && (decided = decided_edge(b, k, c))) succ = successor_taken(b, c);
            if (!decided) {
                if (back || !forwardable_phi_edge(b, k)) continue;
                passed = true;
            }
            if (back) {
                bool dom = false;
                for (const Inst* p : b->phis()) dom |= p->ops[k]->block == b->succs[succ];
                if (!dom || b->succs[succ]->rpo > b->rpo) continue;
            }
            if (!checked) ok = outside_uses(b) == 0, checked = true;
            if (!ok) break;
            Block* q = b->preds[k];
            if (passed) {
                if (!std::ranges::all_of(b->succs, [&](const Block* s) { return phis_pass_through(b, s); })) continue;
                Inst* cond = b->terminator()->ops[0]->ops[k];
                for (Block* s : b->succs) add_edge_through(b, k, s, uses);
                Inst* qt = q->terminator();
                leave_count(f, q, b, -1);
                set_opcode(qt, b->terminator()->op);
                if (qt->op == Op::CondBr && f.profiled) set_taken_share(qt, taken_share(b->terminator()));
                if (qt->op == Op::Switch) set_imm(qt, b->terminator()->imm);
                set_operands(qt, {cond});
                ++uses[cond->id];
                q->succs = b->succs;
                drop_phi_uses(b, k, uses);
                remove_pred(b, q);
                for (Block* s : b->succs) rehome(s, b);
                any = true;
                edge_seen.clear();
                continue;
            }
            Block* to = b->succs[succ];
            if (contains(q->succs, to)) continue;
            if (!phis_pass_through(b, to)) continue;
            add_edge_through(b, k, to, uses);
            leave_count(f, q, b, int(succ));
            q->succs.replace(b, to);
            drop_phi_uses(b, k, uses);
            remove_pred(b, q);
            rehome(to, b);
            any = true;
            edge_seen.clear();
        }
        if (b->preds.empty()) {
            for (Block* s : b->succs) remove_pred(s, b);
            b->succs.clear();
            orphaned = true;
        }
    }
    sort_unique(stale);
    for (Block* b : stale) {
        Vec<Block*> kids;
        for (Block* c : b->dom_children())
            if (c->idom == b) kids.push_back(c);
        b->last_kid = 0;
        for (Block* c : kids) b->add_dom_child(c);
    }
    if (orphaned) remove_unreachable(f);
#if FTLC_CUDA
    if (any && !in_loops && drop_decided_tests(f)) thread_decided_branches(f, copy_joins, in_loops);
#endif
    return any || folded || sunk;
}

}
