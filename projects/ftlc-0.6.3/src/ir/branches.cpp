// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"

namespace Ftl::IR {

bool thread_constant_branches(Function& f) {
    constexpr usize max_body = 8;
    constexpr int max_threads_per_function = 32;
    int threads = 0;
    bool any = false;
    Vec<Inst*> repair_slots;
    UseLists uses;
    Vec<Pair<Inst*, Inst*>> extra_uses;
    compute_rpo(f);
    for (usize bi = 0; bi < f.blocks.size() && threads < max_threads_per_function; ++bi) {
        Block* b = f.blocks[bi];
        for (bool again = true; again && threads < max_threads_per_function;) {
            again = false;
            Inst* t = b->terminator();
            if (b == f.blocks[0] || !t || (t->op != Op::CondBr && t->op != Op::Switch) || b->preds.size() < 2
                || b->succs[0] == b->succs.back())
                continue;
            usize body = 0;
            bool ok = true;
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi || i == t) continue;
                if (has_side_effects(i->op) || i->op == Op::Load || i->op == Op::Alloca || is_ivec_ty(i->ty)
                    || i->ty == Ty::V2F64 || i->op == Op::Call)
                    ok = false;
                ++body;
            }
            if (!ok || body > max_body) continue;
            for (Block* p : b->preds)
                if (p->rpo >= b->rpo) ok = false;
            if (!ok) continue;
            Block* p = nullptr;
            Block* target = nullptr;
            for (Block* q : b->preds) {
                Inst* qt = q->terminator();
                i64 c;
                if (q == b || !qt || qt->op != Op::Br || !value_on_edge(b, q, t->ops[0], 0, c, false)) continue;
                p = q;
                target = t->op == Op::Switch ? b->succs[switch_succ(f, t, c)] : c ? b->succs[0] : b->succs[1];
                break;
            }
            if (!p) continue;
            if (uses.empty()) uses.build(f);
            Vec<Inst*> outside;
            bool repairable = true;
            for (Inst* o : b->insts) {
                if (o == t) continue;
                bool out = false;
                auto check = [&](Inst* i) {
                    Block* x = i->block;
                    if (x == b || (usize(x->id) <= bi && i->op != Op::Phi)) return;
                    for (usize k = 0; k < i->ops.size(); ++k)
                        if (i->ops[k] == o && !(i->op == Op::Phi && x->preds[k] == b)) out = true;
                };
                if (usize(o->id) + 1 < uses.start.size())
                    for (u32 e = uses.start[o->id]; e < uses.start[o->id + 1]; ++e) check(uses.list[e]);
                for (auto [v, u] : extra_uses)
                    if (v == o) check(u);
                if (!out) continue;
                outside.push_back(o);
                if (o->ty != Ty::I32 && o->ty != Ty::I64 && o->ty != Ty::F64) repairable = false;
            }
            if (!repairable) continue;
            UnorderedMap<Inst*, Inst*> map;
            usize ip = pred_index(b, p);
            auto mapped = [&](Inst* v) {
                auto it = map.find(v);
                return it == map.end() ? v : it->second;
            };
            for (Inst* i : b->insts)
                if (i->op == Op::Phi) map[i] = i->ops[ip];
            Inst* pbr = p->take_last();
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi || i == t) continue;
                Inst* c = clone_inst(f, i);
                for (Inst* o : i->ops) c->ops.push_back(mapped(o)), extra_uses.push_back({c->ops.back(), c});
                p->append(c);
                map[i] = c;
            }
            Vec<Pair<Inst*, Inst*>> repaired;
            for (Inst* i : outside) {
                Inst* slot = IRBuilder(f).at_index(f.blocks[0], 0).make(Op::Alloca, ptr_ty);
                set_imm(slot, 8);
                slot->set_align(8);
                repair_slots.push_back(slot);
                for (Pair<Block*, Inst*> at : {Pair<Block*, Inst*>{b, i}, Pair<Block*, Inst*>{p, mapped(i)}}) {
                    IRBuilder sb = at.first == p ? IRBuilder(f, p) : IRBuilder(f).before_terminator(b);
                    extra_uses.push_back({at.second, sb.store(i->ty, slot, at.second)});
                }
                repaired.push_back({i, slot});
            }
            p->append(pbr);
            usize it_b = pred_index(target, b);
            for (Inst* i : target->insts)
                if (i->op == Op::Phi) add_operand(i, mapped(i->ops[it_b])), extra_uses.push_back({i->ops.back(), i});
            leave_count(f, p, b, int(target == b->succs[1]));
            target->preds.push_back(p);
            remove_pred(b, p);
            p->succs.replace(b, target);
            if (!repaired.empty()) {
                UnorderedMap<Inst*, Inst*> slot_of(repaired.begin(), repaired.end());
                BlockMap<u8> has_use(f);
                for (auto [v, slot] : repaired) {
                    auto mark = [&](Inst* u) {
                        if (contains(u->ops, v)) has_use[u->block] = 1;
                    };
                    if (usize(v->id) + 1 < uses.start.size())
                        for (u32 e = uses.start[v->id]; e < uses.start[v->id + 1]; ++e) mark(uses.list[e]);
                    for (auto [w, u] : extra_uses)
                        if (w == v) mark(u);
                }
                for (usize xi = 0; xi < f.blocks.size(); ++xi) {
                    Block* x = f.blocks[xi];
                    if (x == b || !has_use[xi]) continue;
                    for (usize k = 0; k < x->insts.size(); ++k) {
                        Inst* i = x->insts[k];
                        if (xi <= bi && i->op != Op::Phi) break;
                        for (usize j = 0; j < i->ops.size(); ++j) {
                            auto si = slot_of.find(i->ops[j]);
                            if (si == slot_of.end() || (i->op == Op::Phi && x->preds[j] == b)) continue;
                            Inst* v = i->ops[j];
                            IRBuilder lb =
                                i->op == Op::Phi ? IRBuilder(f).before_terminator(x->preds[j]) : IRBuilder(f).at(x, k);
                            Inst* l = lb.load(v->ty, v->ty, si->second);
                            set_operand(i, j, l);
                            extra_uses.push_back({l, i});
                        }
                    }
                }
            }
            any = again = true;
            ++threads;
        }
    }
    if (!repair_slots.empty()) promote_allocas(f, &repair_slots);
    return any;
}

bool duplicate_small_joins(Function& f) {
    auto body = [](const Block* b) {
        usize k = b->count_leading(Op::Phi);
        return b->insts.size() - k;
    };
    bool shape = false;
    for (Block* b : f.blocks)
        if (b->preds.size() >= 2 && b != f.blocks[0] && body(b) <= 4) {
            bool jumps = true;
            for (Block* p : b->preds) jumps &= p->succs.size() == 1;
            shape |= jumps;
        }
    if (!shape) return false;
    usize n = usize(f.next_id);
    usize nb = f.blocks.size();
    Vec<u8> cand(nb, 0);
    Vec<Block*> chain(nb, nullptr);
    Vec<Block*> def(n, nullptr);
    Vec<Block*> head(nb, nullptr);
    compute_rpo(f);
    compute_dominators(f);
    auto latch = [](const Block* b) {
        for (const Block* s : b->succs)
            if (s->rpo <= b->rpo && dominates(s, b)) return true;
        return false;
    };
    auto plain = [](const Block* b, bool phis) {
        for (const Inst* i : b->insts)
            if ((i->op == Op::Phi && !phis) || i->op == Op::Call || i->op == Op::Syscall || i->op == Op::Alloca
                || i->op == Op::VMem || is_vec_ty(i->ty))
                return false;
        return true;
    };
    bool anycand = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (b == f.blocks[0] || !t || body(b) > 4 || b->preds.size() < 2) continue;
        bool ret = t->op == Op::Ret && body(b) <= 2;
        if (!ret && ((t->op != Op::Br && t->op != Op::CondBr) || (t->op == Op::CondBr && b->succs[0] == b->succs[1])))
            continue;
        Block* c = nullptr;
        if (!ret && !latch(b)) {
            if (t->op != Op::CondBr) continue;
            for (Block* s : b->succs) {
                Inst* st = s->terminator();
                if (s != b && s->preds.size() == 1 && s->insts.size() <= 3 && st && st->op == Op::CondBr
                    && s->succs[0] != s->succs[1] && latch(s) && plain(s, false))
                    c = s;
            }
            if (!c) continue;
            for (Block* s : c->succs) {
                if (s == b || s == c) c = nullptr;
                if (!c) break;
            }
            if (!c) continue;
        }
        bool ok = true;
        for (Block* s : b->succs) ok &= s != b;
        for (Block* p : b->preds) ok &= p != b && p != c && p->succs.size() == 1 && !dominates(b, p);
        if (!ok || !plain(b, true)) continue;
        if ((c || ret || b->insts[0]->op == Op::Phi) && b->preds.size() > 8) continue;
        if (!ret && b->insts.size() - body(b) > 4) continue;
        cand[b->id] = 1;
        anycand = true;
        chain[b->id] = c;
        head[b->id] = b;
        for (Inst* i : b->insts) def[i->id] = b;
        if (c) {
            head[c->id] = b;
            for (Inst* i : c->insts) def[i->id] = b;
        }
    }
    if (!anycand) return false;
    for (Block* b : f.blocks)
        for (Inst* u : b->insts)
            for (usize k = 0; k < u->ops.size(); ++k) {
                Block* d = usize(u->ops[k]->id) < n ? def[u->ops[k]->id] : nullptr;
                if (!d || head[b->id] == d) continue;
                if (u->op == Op::Phi && head[b->preds[k]->id] == d) continue;
                cand[d->id] = 0;
            }
    bool any = false;
    Vec<u8> touched(nb, 0);
    Vec<Inst*> copy(n, nullptr);
    for (usize bk = 0; bk < nb; ++bk) {
        Block* j = f.blocks[bk];
        if (!cand[bk] || touched[bk]) continue;
        Block* c = chain[bk];
        auto mapped = [&](Inst* v) {
            usize id = usize(v->id);
            return id < n && def[id] == j ? copy[id] : v;
        };
        bool clash = false;
        for (Block* p : j->preds) clash |= touched[p->id] != 0;
        for (Block* s : j->succs) clash |= s != c && touched[s->id] != 0;
        if (c)
            for (Block* s : c->succs) clash |= touched[s->id] != 0;
        if (clash) continue;
        auto add_edges = [&](Block* from, Block* orig) {
            for (Block* s : orig->succs) {
                if (s == c) continue;
                usize at = pred_index(s, orig);
                s->preds.push_back(from);
                for (Inst* phi : s->phis()) add_operand(phi, mapped(phi->ops[at]));
            }
        };
        auto clone_into = [&](Block* to, const Block* from) {
            for (Inst* i : from->insts) {
                if (i->op == Op::Phi) continue;
                if ((i->op == Op::Add || i->op == Op::Sub || i->op == Op::Or || i->op == Op::Xor) && i->ops.size() == 2
                    && (i->ty == Ty::I32 || i->ty == Ty::I64) && usize(i->id) < n) {
                    Inst* y = mapped(i->ops[1]);
                    if (y->is_const(0) && mapped(i->ops[0])->ty == i->ty) {
                        copy[i->id] = mapped(i->ops[0]);
                        continue;
                    }
                }
                Inst* x = clone_inst(f, i);
                x->ops = i->ops;
                for (Inst*& o : x->ops) o = mapped(o);
                if (i64 r; from->terminator()->op == Op::Ret && x->ops.size() == 2 && x->ops[0]->op == Op::Const && x->ops[1]->op == Op::Const
                           && (x->ty == Ty::I32 || x->ty == Ty::I64) && x->ops[0]->ty == x->ops[1]->ty
                           && fold_int_binary(x->op, x->ops[0]->imm, x->ops[1]->imm, x->ops[0]->ty == Ty::I64, r))
                    become_const(x, wrap_to(x->ty, r));
                to->append(x);
                if (usize(i->id) < n) copy[i->id] = x;
            }
        };
        Vec<Block*> preds(j->preds.begin(), j->preds.end());
        for (Block* p : preds) {
            usize at = pred_index(j, p);
            for (Inst* phi : j->phis()) copy[phi->id] = phi->ops[at];
            p->take_last();
            clone_into(p, j);
            p->succs = j->succs;
            if (c) {
                Block* cc = f.new_block();
                cc->cold = c->cold, cc->hint_cold = c->hint_cold, cc->in_handler = c->in_handler;
                if (j->count) cc->count = to_count(f64(c->count) * min(f64(p->count) / f64(j->count), 1.0));
                clone_into(cc, c);
                p->succs.replace(c, cc);
                cc->preds.push_back(p);
                cc->succs = c->succs;
                add_edges(cc, c);
            }
            add_edges(p, j);
            touched[p->id] = 1;
        }
        for (Block* s : j->succs) touched[s->id] = 1;
        if (c)
            for (Block* s : c->succs) touched[s->id] = 1;
        touched[bk] = 1;
        for (Block* p : preds) remove_pred(j, p);
        any = true;
    }
    if (any) remove_unreachable(f);
    return any;
}

static Inst* accessed_base(const Inst* i) {
    if ((i->op != Op::Load && i->op != Op::Store) || i->ops.empty()) return nullptr;
    Inst* a = i->ops[0];
    if (a->op == Op::Add && a->ops[1]->is_const() && a->ops[1]->imm >= 0 && a->ops[1]->imm < 4096) a = a->ops[0];
    return a->ty == Ty::I64 && !a->is_const() ? a : nullptr;
}

static bool after_check(const Block* b, const Block* p) {
    if (!sanitize.checks || b->preds.size() < 2) return false;
    const Inst* t = p->terminator();
    if (!t || t->op != Op::CondBr || p->succs.size() != 2 || p->succs[1] != b || p->succs[0] == b) return false;
    const Block* s = p->succs[0];
    if (!s->cold || s->preds.size() != 1) return false;
    for (const Block* q : b->preds)
        if (q != p && !dominates(s, q)) return false;
    const Block* work[8] = {s};
    usize n = 1;
    for (usize k = 0; k < n; ++k) {
        for (const Inst* i : work[k]->insts)
            if (i->op == Op::Call && i->callee && i->callee->name == "__ftl_ubsan" && !i->ops.empty()
                && i->ops[0]->is_const()) {
                i64 kind = i->ops[0]->imm & 0xff;
                if (kind >= 9 && kind <= 11) return true;
            }
        for (const Block* x : work[k]->succs)
            if (x != b && n < 8 && x->idom == work[k]) work[n++] = x;
    }
    return false;
}

bool fold_dominated_branches(Function& f, bool null_facts, bool* signs) {
    bool phis = fold_edge_decided_compares(f);
    compute_rpo(f);
    compute_dominators(f);
    InstMap<i8> known(f, -1);
    Inst* consts[2] = {nullptr, nullptr};
    bool changed = false;
    struct Frame {
        Block* b;
        usize child;
        Inst* set;
        usize nonnull_mark = 0;
        usize facts_mark = 0;
        Inst* checked = nullptr;
    };
    Vec<u8> checked;
    Vec<u32> nonnull;
    Vec<Inst*> nonnull_list;
    struct Fact {
        Inst* a;
        Inst* b;
        i32 next;
        Op op;
        i8 v;
    };
    Vec<Fact> facts;
    Vec<i32> head;
    auto int_compare = [](const Inst* c) {
        return is_int_compare(c->op) && c->ops.size() == 2 && !(c->ops[0]->is_const() && c->ops[1]->is_const());
    };
    auto add_fact = [&](Inst* a, Inst* b, Op op, i8 v) {
        if (head.empty()) head.assign(known.size(), -1);
        usize k = usize((a->is_const() ? b : a)->id);
        facts.push_back({a, b, head[k], op, v});
        head[k] = i32(facts.size() - 1);
    };
    auto push_fact = [&](Inst* c, i8 v) { add_fact(c->ops[0], c->ops[1], c->op, v); };
    auto pop_fact = [&]() {
        const Fact& x = facts.back();
        head[(x.a->is_const() ? x.b : x.a)->id] = x.next;
        facts.pop_back();
    };
    auto known_nonzero = [&](const Inst* x) {
        usize id = usize(x->id);
        if (id < nonnull.size() && nonnull[id]) return true;
        if (id >= head.size()) return false;
        for (i32 k = head[id]; k >= 0; k = facts[k].next) {
            const Fact& f = facts[k];
            const Inst* z = f.a == x ? f.b : f.b == x ? f.a : nullptr;
            if (z && z->is_const(0) && ((f.op == Op::Ne && f.v == 1) || (f.op == Op::Eq && f.v == 0)))
                return true;
        }
        return false;
    };
    auto pair_value = [&](Op cop, const Inst* a, const Inst* b) -> int {
        for (const Inst* key : {a, b}) {
            if (key->is_const() || usize(key->id) >= head.size()) continue;
            for (i32 k = head[key->id]; k >= 0; k = facts[k].next) {
                const Fact& x = facts[k];
                Op op = cop;
                if (same_value(a, x.b) && same_value(b, x.a)) op = mirrored_compare(op);
                else if (!same_value(a, x.a) || !same_value(b, x.b)) continue;
                if (op == x.op) return x.v;
                if (op == inverted_compare(x.op)) return !x.v;
                if (x.v == 1 && (x.op == Op::Ult || x.op == Op::Slt)) {
                    bool u = x.op == Op::Ult;
                    if (op == (u ? Op::Ugt : Op::Sgt) || op == Op::Eq) return 0;
                    if (op == (u ? Op::Ule : Op::Sle) || op == Op::Ne) return 1;
                }
            }
        }
        return -1;
    };
    auto range_value = [&](const Inst* cv, Op cop, i64 kv) -> int {
        if (usize(cv->id) >= head.size()) return -1;
        bool w = cv->ty == Ty::I64;
        RangeMeet meet;
        for (i32 k = head[cv->id]; k >= 0; k = facts[k].next) {
            const Fact& x = facts[k];
            const Inst* xk = x.a->is_const() ? x.a : x.b;
            if ((x.a->is_const() ? x.b : x.a) != cv || !xk->is_const()) continue;
            Op xop = x.a->is_const() ? mirrored_compare(x.op) : x.op;
            int r = implied_by_range(xop, xk->imm, x.v, cop, kv, w);
            if (r >= 0) return r;
            meet.add(xop, xk->imm, x.v, w);
        }
        return meet.decide(cop, kv, w);
    };
    auto refers = [&](const Inst* x) {
        return x->op == Op::Arg && usize(x->imm) < f.deref_params.size() && f.deref_params[x->imm];
    };
    auto compare_value = [&](const Inst* c) -> int {
        if (known.has(c) && known[c] >= 0) return known[c];
        if (null_facts && !f.deref_params.empty() && (c->op == Op::Eq || c->op == Op::Ne) && c->ops.size() == 2
            && c->ops[1]->is_const(0) && refers(c->ops[0]))
            return c->op == Op::Ne;
        if (!nonnull_list.empty() && (c->op == Op::Eq || c->op == Op::Ne) && c->ops.size() == 2) {
            const Inst* x = c->ops[1]->is_const() ? c->ops[0] : c->ops[1];
            const Inst* z = c->ops[1]->is_const() ? c->ops[1] : c->ops[0];
            if (z->is_const(0) && usize(x->id) < nonnull.size() && nonnull[x->id])
                return c->op == Op::Ne;
        }
        if ((c->op == Op::Eq || c->op == Op::Ne) && c->ops.size() == 2 && c->ops[1]->is_const(0)
#if FTLC_CUDA
            && c->ops[0]->op == Op::Add && c->ops[0]->ty == Ty::I64 && c->ops[0]->inbounds)
#else
            && c->ops[0]->op == Op::Add && c->ops[0]->inbounds)
#endif
            for (const Inst* x : c->ops[0]->ops)
                if (!x->is_const() && x->op != Op::Add && x->op != Op::Sub && known_nonzero(x)) return c->op == Op::Ne;
        if (facts.empty() || !int_compare(c)) return -1;
        if (int r = pair_value(c->op, c->ops[0], c->ops[1]); r >= 0) return r;
        const Inst* ck = c->ops[0]->is_const() ? c->ops[0] : c->ops[1];
        if (!ck->is_const()) return -1;
        return range_value(c->ops[0]->is_const() ? c->ops[1] : c->ops[0],
                           c->ops[0]->is_const() ? mirrored_compare(c->op) : c->op, ck->imm);
    };
    auto non_negative = [&](const Inst* x) {
        if (facts.empty()) return false;
        if (range_value(x, Op::Sge, 0) == 1) return true;
        if (x->op == Op::Add && x->ops[1]->is_const() && !x->ops[0]->is_const() && (x->nsw || x->ops[1]->imm < 0)) {
            i64 c = x->ops[1]->imm;
            return c != (x->ty == Ty::I64 ? INT64_MIN : INT32_MIN) && range_value(x->ops[0], Op::Sge, -c) == 1;
        }
        return x->op == Op::Sub && x->nsw && pair_value(Op::Sle, x->ops[1], x->ops[0]) == 1;
    };
    auto value_of = [&](const Inst* c) -> int {
        if ((c->op != Op::And && c->op != Op::Or) || c->ty != Ty::I32 || c->ops.size() != 2
            || !is_compare(c->ops[0]->op) || !is_compare(c->ops[1]->op))
            return compare_value(c);
        if (known.has(c) && known[c] >= 0) return known[c];
        int x = compare_value(c->ops[0]), y = compare_value(c->ops[1]), dominant = c->op == Op::Or;
        if (x == dominant || y == dominant) return dominant;
        return x >= 0 && y >= 0 ? !dominant : -1;
    };
    Vec<Inst*> decided;
    const Inst* by_t = nullptr;
    Vec<Pair<const SwitchCase*, u32>> by_succ;
    Vec<u32> succ_at;
    Vec<Pair<Inst*, Inst*>> absorbed_ands;
    Vec<Frame> st;
    st.push_back({f.blocks[0], 0, nullptr});
    while (!st.empty()) {
        Frame& fr = st.back();
        if (fr.child == 0) {
            Block* b = fr.b;
            fr.nonnull_mark = nonnull_list.size();
            fr.facts_mark = facts.size();
            Block* p = b->idom;
            if (p && b->preds.size() != 1 && after_check(b, p)) {
                Inst* c = p->terminator()->ops[0];
                if (checked.empty()) checked.assign(known.size(), 0);
                if (usize(c->id) < checked.size() && !checked[c->id]) checked[c->id] = 1, fr.checked = c;
            }
            if (p && b->preds.size() == 1 && b->preds[0] == p) {
                Inst* t = p->terminator();
                if (t && t->op == Op::Switch && b != p->succs[0] && !t->ops[0]->is_const()) {
                    auto [c0, end] = switch_cases(f, t);
                    if (t != by_t) {
                        by_t = t;
                        by_succ.assign(p->succs.size(), {nullptr, 0});
                        for (const SwitchCase* c = c0; c != end; ++c) by_succ[c->succ] = {c, by_succ[c->succ].second + 1};
                        for (u32 k = 0; k < p->succs.size(); ++k) {
                            usize id = usize(p->succs[k]->id);
                            if (succ_at.size() <= id) succ_at.resize(id + 1);
                            succ_at[id] = k;
                        }
                    }
                    auto [one, spans] = by_succ[succ_at[b->id]];
                    Inst* v = t->ops[0];
                    if (spans == 1) {
                        auto fact = [&](Op op, u64 x) {
                            add_fact(v, IRBuilder(f).entry_const(v->ty, i64(x)), op, 1);
                        };
                        if (one->lo == one->hi) fact(Op::Eq, one->lo);
                        else fact(Op::Uge, one->lo), fact(Op::Ule, one->hi);
                    }
                }
                if (t && t->op == Op::CondBr && p->succs.size() == 2 && p->succs[0] != p->succs[1]
                    && !t->ops[0]->is_const() && known[t->ops[0]] < 0) {
                    Inst* c = t->ops[0];
                    known[c] = b == p->succs[0] ? 1 : 0;
                    fr.set = c;
                    if (int_compare(c)) push_fact(c, known[c]);
                    else if ((c->op == Op::Or || c->op == Op::And) && c->ty == Ty::I32 && c->ops.size() == 2
                             && known[c] == (c->op == Op::And))
                        for (Inst* o : c->ops)
                            if (int_compare(o) && o->ty == Ty::I32) push_fact(o, known[c]);
                    Inst* a = int_compare(c) ? c->ops[0] : nullptr;
                    bool le = (c->op == Op::Ule && known[c]) || (c->op == Op::Ugt && !known[c]);
                    bool lt = (c->op == Op::Ult && known[c]) || (c->op == Op::Uge && !known[c]);
                    if (a && (le || lt) && (a->op == Op::Add || a->op == Op::Sub) && a->ty == Ty::I32
                        && a->ops[1]->is_const() && c->ops[1]->is_const() && !a->ops[0]->is_const()
                        && (a->op == Op::Add || i32(a->ops[1]->imm) != INT32_MIN)) {
                        i64 n = i64(u32(c->ops[1]->imm)) - (lt ? 1 : 0);
                        i64 k = a->op == Op::Add ? i32(a->ops[1]->imm) : -i64(i32(a->ops[1]->imm));
                        i64 lo = -k, hi = n - k;
                        if (n >= 0 && n < (i64{1} << 31) && lo >= INT32_MIN && hi <= INT32_MAX) {
                            bool u = lo >= 0;
                            for (int e = 0; e < 2; ++e)
                                add_fact(a->ops[0], IRBuilder(f).entry_const(Ty::I32, e ? hi : lo),
                                         e ? (u ? Op::Ule : Op::Sle) : (u ? Op::Uge : Op::Sge), 1);
                        }
                    }
                }
            }
            if (b->preds.size() >= 2 && any_of(b->preds, [&](const Block* q) {
                    return q->rpo >= b->rpo && dominates(b, q);
                }))
                for (Inst* ph : b->phis()) {
                    if (ph->ty != Ty::I64 && ph->ty != Ty::I32) continue;
                    Inst* n = nullptr;
                    Inst* ms[8];
                    bool one_n = true;
                    Op rel = Op::Eq;
                    bool all = true;
                    for (usize k = 0; k < b->preds.size() && all; ++k) {
                        Inst* v = ph->ops[k];
                        Block *x = b->preds[k], *to = b;
                        for (int d = 0; d < 4 && x->terminator() && x->terminator()->op == Op::Br && x->preds.size() == 1;
                             ++d)
                            to = x, x = x->preds[0];
                        Inst* t = x->terminator();
                        if (!t || t->op != Op::CondBr || x->succs[0] == x->succs[1] || !int_compare(t->ops[0])) {
                            if (v->is_const() && k < 8) {
                                ms[k] = nullptr, one_n = false;
                                continue;
                            }
                            all = false;
                            break;
                        }
                        Inst* c = t->ops[0];
                        Op op = to == x->succs[0] ? c->op : inverted_compare(c->op);
                        Inst *a = c->ops[0], *m = c->ops[1];
                        if (same_value(m, v) || (!same_value(a, v) && v->is_const() && a->is_const())) swap(a, m), op = mirrored_compare(op);
                        if (v->is_const(0) && m->is_const(0) && (op == Op::Ne || op == Op::Ugt) && !a->is_const())
                            swap(a, m), op = Op::Ult;
                        if (!same_value(a, v) || (op != Op::Ult && op != Op::Slt && op != Op::Ule && op != Op::Sle)
                            || (rel != Op::Eq && rel != op)) {
                            all = false;
                            break;
                        }
                        one_n &= !m->is_const() && (!n || n == m);
                        if (k < 8) ms[k] = m;
                        n = m, rel = op;
                    }
                    if (!all || !n) continue;
                    if (!one_n || !dominates(n->block, b) || n->block == b) {
                        n = nullptr;
                        for (Inst* q : b->phis()) {
                            bool same = q != ph && q->ty == ph->ty && b->preds.size() <= 8;
                            for (usize k = 0; k < b->preds.size() && same; ++k)
                                same = ms[k] ? same_value(q->ops[k], ms[k])
                                             : q->ops[k]->is_const()
                                        && eval_compare(rel, ph->ops[k]->imm, q->ops[k]->imm, ph->ty == Ty::I64);
                            if (same) {
                                n = q;
                                break;
                            }
                        }
                        if (!n) continue;
                    }
                    add_fact(ph, n, rel, 1);
                }
            for (usize ii = 0; ii < b->insts.size(); ++ii) {
                Inst* i = b->insts[ii];
                if (i->op == Op::Phi || i->op == Op::CondBr) continue;
                if ((i->op == Op::Sar || i->op == Op::Shr) && (i->ty == Ty::I32 || i->ty == Ty::I64)
                    && i->ops[1]->is_const() && i->ops[1]->imm == (i->ty == Ty::I32 ? 31 : 63) && non_negative(i->ops[0])) {
                    become_const(i, 0);
                    changed = true;
                    if (signs) *signs = true;
                    continue;
                }
                for (usize oi = 0; oi < i->ops.size(); ++oi) {
                    Inst* o = i->ops[oi];
                    if (o->op == Op::Select && o->block != b && o->ops[1]->ty == o->ty) {
                        int v = value_of(o->ops[0]);
                        if (v >= 0) {
                            set_operand(i, oi, o = o->ops[v ? 1 : 2]);
                            changed = true;
                        }
                    }
                    if (!is_compare(o->op) || o->ty != Ty::I32) continue;
                    int v = value_of(o);
                    if (v < 0) continue;
                    Inst*& k = consts[v];
                    if (!k) {
                        k = IRBuilder(f).entry_const(Ty::I32, v);
                        if (b == f.blocks[0]) ++ii;
                    }
                    if (i->op == Op::Select && o == i->ops[0] && i->ops[1]->ty == i->ty) decided.push_back(i);
                    if ((i->op == Op::And || i->op == Op::Or) && i->ty == Ty::I32 && v == (i->op == Op::And)) {
                        Inst* q = i->ops[0] == o ? i->ops[1] : i->ops[0];
                        if (q != o && is_compare(q->op) && q->ty == Ty::I32) absorbed_ands.push_back({i, q});
                    }
                    set_operand(i, oi, k);
                    changed = true;
                }
                if (Inst* base = null_facts ? accessed_base(i) : nullptr) {
                    if (nonnull.empty()) nonnull.assign(known.size(), 0);
                    if (usize(base->id) < nonnull.size()) {
                        ++nonnull[base->id];
                        nonnull_list.push_back(base);
                    }
                }
            }
            Inst* t = b->terminator();
            int tv = t && t->op == Op::CondBr && b->succs.size() == 2 && b->succs[0] != b->succs[1]
                ? value_of(t->ops[0])
                : -1;
            if (tv < 0 && t && t->op == Op::CondBr && !checked.empty() && b->succs.size() == 2 && b->succs[0]->cold
                && usize(t->ops[0]->id) < checked.size() && checked[t->ops[0]->id]) {
                Inst* c = t->ops[0];
                if (c->op == Op::Eq) {
                    tv = 0;
                } else if (c->op == Op::Or && c->ops[0]->op == Op::Eq) {
                    set_operand(t, 0, c->ops[1]);
                    changed = true;
                }
            }
            if (tv >= 0) {
                Block* keep = b->succs[tv ? 0 : 1];
                Block* drop = b->succs[tv ? 1 : 0];
                remove_pred(drop, b);
                set_form(t, Op::Br, {});
                b->succs = {keep};
                changed = true;
            }
        }
        if (Block* c = fr.b->next_dom_child(fr.child)) {
            st.push_back({c, 0, nullptr});
            continue;
        }
        if (fr.set) known[fr.set] = -1;
        if (fr.checked) checked[fr.checked->id] = 0;
        while (facts.size() > fr.facts_mark) pop_fact();
        while (nonnull_list.size() > fr.nonnull_mark) {
            --nonnull[nonnull_list.back()->id];
            nonnull_list.pop_back();
        }
        st.pop_back();
    }
    if (!decided.empty() || !absorbed_ands.empty()) {
        Replacer rp(f);
        for (Inst* i : decided) rp.set(i, i->ops[i->ops[0]->imm ? 1 : 2]);
        for (auto [i, q] : absorbed_ands)
            if (i->ops[0] == q || i->ops[1] == q) rp.set(i, q);
            else if (i->ops[0]->is_const() && i->ops[1]->is_const())
                rp.set(i, i->op == Op::And ? (i->ops[0]->imm ? i->ops[1] : i->ops[0]) : (i->ops[0]->imm ? i->ops[0] : i->ops[1]));
        rp.apply(f);
    }
    if (changed) remove_unreachable(f);
    return changed || phis;
}

bool thread_phi_branches(Function& f) {
    bool candidates = false;
    for (usize bi = 1; bi < f.blocks.size() && !candidates; ++bi) {
        const Block* b = f.blocks[bi];
        candidates = b->insts.size() == 2 && b->insts[0]->op == Op::Phi && b->insts[1]->op == Op::CondBr;
    }
    if (!candidates) return false;
    compute_rpo(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    bool any = false;
    for (Block* b : f.blocks) {
        if (b == f.blocks[0] || b->insts.size() != 2 || b->preds.size() < 2) continue;
        Inst* p = b->insts[0];
        Inst* br = b->insts[1];
        if (p->op != Op::Phi || br->op != Op::CondBr || br->ops[0] != p || uses[p->id] != 1) continue;
        Block* t = b->succs[0];
        Block* e = b->succs[1];
        if (t == e || t->rpo <= b->rpo || e->rpo <= b->rpo) continue;
        usize kt = pred_index(t, b), ke = pred_index(e, b);
        for (usize k = b->preds.size(); k-- > 0;) {
            Block* q = b->preds[k];
            Inst* qt = q->terminator();
            if (!qt || qt->op != Op::Br || q->rpo >= b->rpo || q == t || q == e) continue;
            Inst* v = p->ops[k];
            if (v == p) continue;
            leave_count(f, q, b, -1);
            set_form(qt, Op::CondBr, {v});
            if (f.profiled) set_taken_share(qt, taken_share(br));
            q->succs = {t, e};
            for (Block* s : {t, e}) {
                usize ks = s == t ? kt : ke;
                s->preds.push_back(q);
                for (Inst* i : s->phis()) add_operand(i, i->ops[ks]);
            }
            b->preds.erase(b->preds.begin() + k);
            erase_operand(p, k);
            any = true;
        }
        if (b->preds.empty()) {
            b->truncate(0);
            remove_pred(t, b);
            remove_pred(e, b);
            b->succs.clear();
        }
    }
    return any;
}

void split_branch_compares(Function& f, Vec<u32>& uses) {
    count_operand_uses(f, uses);
    bool any = false;
    for (Block* b : f.blocks) {
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr) continue;
        Inst* c = br->ops[0];
        if ((c->op == Op::And || c->op == Op::Or) && c->block == b && c->ty == Ty::I32 && uses[c->id] > 1
            && is_compare(c->ops[0]->op) && is_compare(c->ops[1]->op)) {
            Inst* n = IRBuilder(f).before_terminator(b).make(c->op, c->ty, {c->ops[0], c->ops[1]});
            set_operand(br, 0, n);
            --uses[c->id];
            for (Inst* o : n->ops) ++uses[o->id];
            c = n;
            uses.resize(usize(f.next_id), 0);
            uses[n->id] = 1;
            any = true;
        }
        if ((c->op == Op::And || c->op == Op::Or) && c->block == b && c->ty == Ty::I32 && uses[c->id] == 1) {
            usize at = usize(find(b->insts, c) - b->insts.begin());
            for (usize oi = 0; oi < c->ops.size(); ++oi) {
                Inst* o = c->ops[oi];
                if (!is_compare(o->op) || (o->block == b && uses[o->id] < 2)) continue;
                Inst* n = f.new_inst(o->op, o->ty);
                n->ops = o->ops;
                b->insert_at(at++, n);
                set_operand(c, oi, n);
                any = true;
            }
            continue;
        }
        if (!is_compare(c->op) || (c->block == b && uses[c->id] < 2)) continue;
        any = true;
        set_operand(br, 0, IRBuilder(f).before_terminator(b).make(c->op, c->ty, {c->ops[0], c->ops[1]}));
    }
    if (any) eliminate_dead_code(f, uses);
}

void split_branch_conjunctions(Function& f, const Vec<u32>& uses) {
    auto single = [&](Inst* x, Block* b) {
        return x->block == b && uses[x->id] == 1 && x->ty == Ty::I32
            && (is_compare(x->op) || x->op == Op::And || x->op == Op::Or);
    };
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* b = f.blocks[bi];
        Inst* br = b->terminator();
        if (!br || br->op != Op::CondBr || b->succs.size() != 2 || b->succs[0] == b->succs[1]) continue;
        Inst* c = br->ops[0];
        if ((c->op != Op::And && c->op != Op::Or) || !single(c, b) || c->ops[0] == c->ops[1]) continue;
        Inst* c1 = c->ops[0];
        Inst* c2 = c->ops[1];
        if (!single(c1, b) || !single(c2, b) || !is_compare(c2->op)) continue;
        bool is_and = c->op == Op::And;
        if (is_and && !is_boolean(c1)) continue;
        Block* shared = b->succs[is_and ? 1 : 0];
        Block* b2 = f.new_block();
        b2->loop_depth = b->loop_depth;
        Vec<Inst*> keep;
        for (Inst* i : b->insts)
            if (i != c && i != c2 && i != c1 && i != br) keep.push_back(i);
        keep.push_back(c1);
        keep.push_back(br);
        b->set_insts(std::move(keep));
        Inst* br2 = f.new_inst(Op::CondBr, Ty::None);
        br2->ops = {c2};
        if (f32 e = taken_share(br); e >= 0) {
            f32 x = is_and ? std::sqrt(e) : 1 - std::sqrt(1 - e);
            set_taken_share(br, x), set_taken_share(br2, x);
            b2->count = to_count(f64(b->count) * (is_and ? x : 1 - x) + 0.5);
        }
        b2->append(c2);
        b2->append(br2);
        set_operand(br, 0, c1);
        b2->succs = b->succs;
        b2->preds = {b};
        Block* moved = b->succs[is_and ? 0 : 1];
        moved->preds.replace(b, b2);
        b->succs.set(is_and ? 0 : 1, b2);
        usize k = pred_index(shared, b);
        shared->preds.push_back(b2);
        for (Inst* phi : shared->phis()) add_operand(phi, phi->ops[k]);
        kill(c);
        --bi;
    }
}

static bool entered_from(const Block* s, const Block* b) {
    if (s == b) return false;
    for (const Block* p : s->preds)
        if (p != b && (p == s || p->preds.size() != 1 || p->preds[0] != b)) return false;
    return true;
}

static void sink_to_successor(Function& f) {
    Vec<Inst*> found;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr) continue;
        for (Block* s : b->succs) {
            if (!entered_from(s, b) || s->insts.size() < 2) continue;
            Inst* st = s->insts.back();
            if (st->op != Op::CondBr || st->ops.empty()) continue;
            Inst* c = st->ops[0];
            if (!is_compare(c->op) || c->ops.size() != 2) continue;
            Inst* a = c->ops[c->ops[0]->block == b ? 0 : 1];
            if (a->block != b || (a->op != Op::Add && a->op != Op::Sub) || !a->ops[1]->is_const()
                || (a->ty != Ty::I64 && a->ty != Ty::I32))
                continue;
            auto at = find(b->insts, a);
            bool here = false;
            for (auto j = at + (at != b->insts.end()); j < b->insts.end() && !here; ++j)
                here = contains((*j)->ops, a);
            if (at != b->insts.end() && !here && !contains(found, a))
                found.push_back(a);
        }
    }
    if (found.empty()) return;
    usize n = usize(f.next_id);
    Vec<u8> cand(n, 0);
    for (Inst* a : found) cand[a->id] = 1;
    Vec<Block*> only(n, nullptr);
    Block* many = f.blocks[0];
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* o = i->ops[k];
                if (usize(o->id) >= n || !cand[o->id]) continue;
                Block* at = i->op == Op::Phi ? b->preds[k] : b;
                Block*& w = only[o->id];
                w = !w || w == at ? at : many;
            }
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr) continue;
        const Vec<Inst*>& v = b->insts;
        for (usize k = v.size() - 1; k-- > 0;) {
            Inst* a = v[k];
            if (!cand[a->id]) continue;
            Block* s = only[a->id];
            if (!s || s == many || !entered_from(s, b) || !contains(b->succs, s))
                continue;
            usize at = s->count_leading(Op::Phi);
            b->erase_at(k);
            s->insert_at(at, a);
        }
    }
}

static void fold_trunc_phis_and_unit_compares(Function& f) {
    Vec<u32> uses;
    bool changed = false;
    auto narrow = [](const Inst* p) {
        bool any = false;
        for (const Inst* o : p->ops)
            if (!o->is_const()) {
                if (o->op != Op::Trunc || o->ops[0]->ty != Ty::I64) return false;
                any = true;
            }
        return p->ty == Ty::I32 && any;
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size() && b->insts[k]->op == Op::Phi; ++k) any |= narrow(b->insts[k]);
    if (any) compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
    for (Block* b : f.blocks) {
        usize np = b->count_leading(Op::Phi);
        for (usize k = 0; k < np; ++k) {
            Inst* p = b->insts[k];
            if (!narrow(p)) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            bool ok = true;
            for (Inst* o : p->ops)
                ok &= o->is_const() || (usize(o->id) < uses.size() && uses[o->id] == 1
                                        && o->block->loop_depth > b->loop_depth);
            if (!ok) continue;
            Inst* w = f.new_inst(Op::Phi, Ty::I64);
            w->block = b;
            for (Inst* o : p->ops)
                w->ops.push_back(o->is_const() ? IRBuilder(f).entry_const(Ty::I64, o->imm) : o->ops[0]);
            b->replace_at(k, w);
            b->insert_at(np, p);
            p->set_op(Op::Trunc);
            set_operands(p, {w});
            changed = true;
        }
        for (Inst* c : b->insts) {
            if ((c->op != Op::Slt && c->op != Op::Sle && c->op != Op::Sgt && c->op != Op::Sge)) continue;
            for (usize side = 0; side < 2; ++side) {
                Inst* a = c->ops[side];
                if (a->op != Op::Add || !a->ops[1]->is_const() || a->ops[0]->is_const()
                    || (a->ops[1]->imm != 1 && a->ops[1]->imm != -1) || (a->ty != Ty::I32 && a->ty != Ty::I64))
                    continue;
                u64 smax = a->ty == Ty::I64 ? u64{INT64_MAX} : u64{INT32_MAX};
                if (known_umax(a->ops[0]) >= smax) continue;
                if (uses.empty()) count_operand_uses(f, uses);
                if (usize(a->id) >= uses.size() || uses[a->id] != 1) continue;
                Op op = side == 0 ? mirrored_compare(c->op) : c->op;
                bool up = a->ops[1]->imm == 1;
                Op to;
                if (op == Op::Sgt && !up) to = Op::Sge;
                else if (op == Op::Sge && up) to = Op::Sgt;
                else if (op == Op::Slt && up) to = Op::Sle;
                else if (op == Op::Sle && !up) to = Op::Slt;
                else continue;
                c->set_op(side == 0 ? mirrored_compare(to) : to);
                set_operand(c, side, a->ops[0]);
                uses[a->id] = 0;
                changed = true;
                break;
            }
        }
    }
    if (changed) eliminate_dead_code(f);
}

bool sink_into_arms(Function& f) {
    auto costly = [](Op op) {
        return op == Op::Load || is_div(op) || op == Op::Mul || op == Op::FMul || op == Op::FDiv || op == Op::FSqrt;
    };
    auto movable = [](const Inst* i) {
        switch (i->op) {
            case Op::Const: case Op::FConst: case Op::GlobalAddr: case Op::StrAddr: case Op::Ovf: case Op::MulHS:
            case Op::MulHU: return false;
            case Op::SDiv: case Op::UDiv: case Op::SRem: case Op::URem: case Op::Load: return true;
            default: return is_pure(i->op);
        }
    };
    auto tested = [](const Block* x) -> const Inst* {
        const Inst* t = x->terminator();
        if (!t || t->op != Op::CondBr || !is_compare(t->ops[0]->op) || !t->ops[0]->ops[1]->is_const()) return nullptr;
        const Inst* o = t->ops[0]->ops[0];
        if (((o->op == Op::Add || o->op == Op::Sub) && o->ops[1]->is_const()) || o->op == Op::ZExt || o->op == Op::SExt)
            o = o->ops[0];
        return o;
    };
    auto chain_node = [&](const Block* b, const Block* s) {
        const Inst* o = tested(s);
        return o && o == tested(b) && s->insts.size() <= 3
            && std::all_of(s->insts.begin(), s->insts.end() - 1, [&](const Inst* i) {
                   return i == s->terminator()->ops[0] || (i->ops.size() == 2 && i->ops[0] == o && i->ops[1]->is_const());
               });
    };
    auto counter_offset = [](const Inst* i, const Block* b, const Block* to) {
        if (!((i->op == Op::Add && i->ops[1]->is_const()) || i->op == Op::Trunc) || i->ops[0]->op != Op::Phi)
            return false;
        const Inst* iv = i->ops[0];
        for (const Inst* next : iv->ops)
            if (next->op == Op::Add && next->ops[0] == iv && next->ops[1]->is_const() && next->block != b
                && !dominates(next->block, b) && !dominates(to, next->block) && dominates(iv->block, b))
                return true;
        return false;
    };
    usize n = usize(f.next_id);
    Vec<u32> slot(n, 0);
    u32 m = 0;
    bool any = false;
    for (Block* b : f.blocks)
        if (b->succs.size() >= 2)
            for (usize k = b->insts.size(); k-- > 0;) {
                const Inst* i = b->insts[k];
                bool moves = movable(i);
                any |= moves && costly(i->op);
                if (moves && !slot[i->id]) {
                    slot[i->id] = ++m;
                } else {
                    slot[i->id] = 0;
                    if (i->op != Op::Phi)
                        for (const Inst* o : i->ops)
                            if (o->block == b) slot[o->id] = 1;
                }
            }
    if (!any || !m) return false;
    compute_rpo(f);
    compute_dominators(f);
    Vec<u32> at(m + 2, 0);
    for (Inst* i : insts_of(f))
        for (Inst* o : i->ops) ++at[slot[o->id] + 1];
    for (u32 k = 0; k <= m; ++k) at[k + 1] += at[k];
    Vec<Pair<Inst*, u32>> users(at[m + 1] - at[1]);
    {
        Vec<u32> fill(at.begin() + 1, at.end() - 1);
        for (Inst* i : insts_of(f))
            for (u32 k = 0; k < i->ops.size(); ++k)
                if (u32 q = slot[i->ops[k]->id]) users[fill[q - 1]++ - at[1]] = {i, k};
    }
    Vec<u8> sunk(n, 0);
    bool changed = false;
    Vec<Pair<Block*, Inst*>> moves;
    for (Block* b : f.blocks) {
        if (b->succs.size() < 2) continue;
        const Vec<Inst*>& v = b->insts;
        bool writes = false;
        moves.clear();
        for (usize k = v.size() - 1; k-- > 0;) {
            Inst* i = v[k];
            if (has_side_effects(i->op)) writes = true;
            if (!movable(i) || (i->op == Op::Load && writes) || v[k + 1]->op == Op::Ovf || v[k + 1]->op == Op::CallHi
                || (k && (v[k - 1]->op == Op::MulHS || v[k - 1]->op == Op::MulHU)))
                continue;
            Block* to = nullptr;
            u32 q = slot[i->id];
            bool ok = q && at[q] < at[q + 1];
            bool alone = true;
            for (u32 u = at[q]; ok && u < at[q + 1]; ++u) {
                auto [user, opi] = users[u - at[1]];
                Block* ub = user->op == Op::Phi ? user->block->preds[opi] : user->block;
                if (ub == b) {
                    ok = false;
                } else if (!to) {
                    for (Block* s : b->succs)
                        if (s != b && s->preds.size() == 1 && dominates(s, ub)) to = s;
                    ok = to && !chain_node(b, to);
                } else {
                    ok = dominates(to, ub);
                }
                alone &= user->op != Op::Phi && sunk[user->id];
            }
            if (!ok || (!costly(i->op) && !alone && !counter_offset(i, b, to))) continue;
            sunk[i->id] = 1;
            moves.push_back({to, i});
            i->block = to;
        }
        if (moves.empty()) continue;
        changed = true;
        b->erase_if([&](const Inst* i) { return i->block != b; });
        Vec<Pair<Block*, usize>> pos;
        for (usize k = moves.size(); k-- > 0;) {
            auto [s, i] = moves[k];
            usize* p = nullptr;
            for (auto& [t, q] : pos)
                if (t == s) p = &q;
            if (!p) {
                usize q = s->count_leading(Op::Phi);
                pos.push_back({s, q});
                p = &pos.back().second;
            }
            s->insert_at((*p)++, i);
        }
    }
    return changed;
}

void sink_increments(Function& f) {
    fold_trunc_phis_and_unit_compares(f);
    InstMap<u8> moved(f);
    Vec<u32> uses, total;
    Vec<Inst*> user;
    auto read_at = [&](const Vec<Inst*>& v, Inst* u, usize j) {
        if ((u->op != Op::Shl || !u->ops[1]->is_const()) && (u->op != Op::Add || u->ops[1]->is_const())) return j;
        if (uses.empty()) count_operand_uses(f, uses, user);
        for (int depth = 0; depth < 2; ++depth) {
            if (usize(u->id) >= uses.size() || uses[u->id] != 1) return j;
            Inst* w = user[u->id];
            if (w->block != u->block) return j;
            if ((w->op == Op::Load || w->op == Op::Store) && w->ops[0] == u) {
                for (usize q = j + 1; q < v.size(); ++q)
                    if (v[q] == w) return q;
                return j;
            }
            if (w->op != Op::Add) return j;
            u = w;
        }
        return j;
    };
    for (Block* b : f.blocks) {
        const Vec<Inst*>& v = b->insts;
        for (usize k = 0; k + 1 < v.size(); ++k) {
            Inst* a = v[k];
            if ((a->op != Op::Add && a->op != Op::Sub) || !a->ops[1]->is_const() || a->ops[0]->is_const()
                || (a->ty != Ty::I64 && a->ty != Ty::I32) || moved[a])
                continue;
            Inst* x = a->ops[0];
            if (v.size() > 128 && x->op != Op::Phi) {
                if (total.empty()) count_operand_uses(f, total);
                if (usize(x->id) < total.size() && total[x->id] == 1) continue;
            }
            usize last = k, folded = k, j = k + 1;
            const Inst* addr = nullptr;
            usize until = x->op == Op::Phi ? v.size() : min(v.size(), k + 2048);
            for (; j + 1 < until; ++j) {
                Inst* u = v[j];
                if (contains(u->ops, a)) break;
                if (contains(u->ops, x)) {
                    last = j;
                    if (u->op == Op::Add) addr = u;
                    if (x->op == Op::Phi && contains(x->ops, a))
                        folded = max(folded, read_at(v, u, j));
                } else if (addr && (u->op == Op::Load || u->op == Op::Store) && u->ops[0] == addr) {
                    last = j;
                }
            }
            if (j + 1 >= until && until < v.size()) continue;
            if (folded < j && folded + 1 < v.size()) last = max(last, folded);
            if (last == k && x->op == Op::Phi && x->block == b && v.size() >= 3 && k + 2 < v.size()
                && is_compare(v[v.size() - 2]->op) && v.back()->op == Op::CondBr && v.back()->ops[0] == v[v.size() - 2]
                && contains(b->succs, b)) {
                bool free = true;
                for (usize j = k + 1; free && j + 2 < v.size(); ++j)
                    free = !contains(v[j]->ops, a);
                bool derived = false;
                for (usize j = k + 1; free && !derived && j + 1 < v.size(); ++j)
                    for (Inst* o : v[j]->ops)
                        derived |= o->block == b && contains(o->ops, x);
                if (free && derived) last = v.size() - 3;
            }
            if (last == k) continue;
            if (last + 2 == v.size() && is_compare(v[last]->op) && v.back()->ops.size() == 1
                && v.back()->ops[0] == v[last]) {
                Inst* c = v[last];
                if (a->op == Op::Add && a->ops[1]->imm == -1
                    && (c->op == Op::Ne || c->op == Op::Ugt || c->op == Op::Eq) && c->ops[0] == x
                    && c->ops[1]->is_const(0)) {
                    if (uses.empty()) count_operand_uses(f, uses, user);
                    if (usize(x->id) < uses.size() && uses[x->id] == 2) {
                        if (c->op == Op::Ugt) set_opcode(c, Op::Ne);
                        set_operands(c, {a, IRBuilder(f).at_index(b, last).constant(a->ty, -1)});
                        if (!total.empty()) ++total[a->id];
                    }
                }
                continue;
            }
            moved[a] = 1;
            b->edit_insts([&](Vec<Inst*>& s) {
                std::rotate(s.begin() + k, s.begin() + (k + 1), s.begin() + (last + 1));
            });
            --k;
        }
    }
    sink_to_successor(f);
}

void sink_single_uses(Function& f) {
    auto movable = [](Op op) {
        switch (op) {
            case Op::Add: case Op::Sub: case Op::Mul: case Op::And: case Op::Or: case Op::Xor: case Op::Shl:
            case Op::Sar: case Op::Shr: case Op::Rotl: case Op::Neg: case Op::Not: case Op::SExt: case Op::ZExt:
            case Op::Trunc: case Op::SExt8: case Op::ZExt8: case Op::SExt16: case Op::ZExt16: return true;
            default: return false;
        }
    };
    auto n = usize(f.next_id);
    Vec<u32> uses(n, 0);
    Vec<Inst*> user(n, nullptr);
    Vec<u8> outside(n, 0), pinned(n, 0);
    Vec<u64> key(n, 0);
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) {
                ++uses[o->id];
                user[o->id] = i;
                if (o->block != b || i->op == Op::Phi) outside[o->id] = 1;
            }
    for (Block* b : f.blocks) {
        const Vec<Inst*>& v = b->insts;
        bool moved = false;
        for (usize k = 0; k < v.size(); ++k) {
            key[v[k]->id] = u64(k + 1) << 32;
            Inst* prev = k ? v[k - 1] : nullptr;
            if (prev && (v[k]->op == Op::Ovf || v[k]->op == Op::CallHi || prev->op == Op::MulHU || prev->op == Op::MulHS))
                pinned[v[k]->id] = pinned[prev->id] = 1;
        }
        for (usize k = v.size(); k-- > 0;) {
            Inst* i = v[k];
            if (!movable(i->op) || uses[i->id] != 1 || outside[i->id] || pinned[i->id]) continue;
            Inst* u = user[i->id];
            if (pinned[u->id] || is_compare(u->op) || u->op == Op::Select || key[u->id] - 1 <= key[i->id]) continue;
            int alone = 0;
            for (Inst* o : i->ops) alone += !o->is_const() && !outside[o->id] && uses[o->id] == 1;
            if (alone > 1) continue;
            key[i->id] = key[u->id] - 1;
            moved = true;
        }
        if (moved)
            b->edit_insts([&](Vec<Inst*>& w) {
                stable_sort(w, [&](const Inst* x, const Inst* y) { return key[x->id] < key[y->id]; });
            });
    }
}

bool remainder_mask_candidate(const Inst* i) {
    return i->op == Op::SRem && i->ops[1]->is_const() && is_pow2(i->ops[1]->imm);
}
void test_remainders_by_mask(Function& f) {
    InstMap<u32> uses(f), zero_tests(f);
    for (Inst* i : insts_of(f))
        for (Inst* o : i->ops) {
            ++uses[o];
            if ((i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->is_const(0) && o == i->ops[0])
                ++zero_tests[o];
        }
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (remainder_mask_candidate(i) && uses[i] == zero_tests[i]) {
                i->set_op(Op::And);
                set_operand(i, 1, IRBuilder(f).at(b, k).constant(i->ty, i->ops[1]->imm - 1));
            }
        }
}

static Block* empty_arm_join(const Block* h) {
    const Inst* br = h->terminator();
    if (!br || br->op != Op::CondBr) return nullptr;
    Block* t = h->succs[0];
    Block* e = h->succs[1];
    auto empty = [&](const Block* a) {
        return a != h && a->insts.size() == 1 && a->preds.size() == 1 && a->succs.size() == 1;
    };
    if (t == e || !empty(t) || !empty(e)) return nullptr;
    Block* j = t->succs[0];
    if (j != e->succs[0] || j == h || j->preds.size() != 2) return nullptr;
    return j;
}

static bool same_condition(const Inst* c, const Inst* c1) {
    return c == c1
        || (c->op == c1->op && is_compare(c->op) && same_value(c->ops[0], c1->ops[0])
            && same_value(c->ops[1], c1->ops[1]));
}

bool merge_select_diamonds(Function& f) {
    bool merged = false;
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* h = f.blocks[bi];
        if (bi != 0 && h->preds.empty()) continue;
        while (Block* j1 = empty_arm_join(h)) {
            Block* j2 = empty_arm_join(j1);
            if (!j2 || j2 == h || j2 == j1) break;
            if (!same_condition(h->terminator()->ops[0], j1->terminator()->ops[0])) break;
            usize np = j1->count_leading(Op::Phi);
            bool ok = true;
            for (usize k = np; ok && k + 1 < j1->insts.size(); ++k)
                for (const Inst* o : j1->insts[k]->ops)
                    if (o->block == j1 && o->op == Op::Phi) ok = false;
            if (!ok) break;
            Block* t1 = h->succs[0];
            Block* e1 = h->succs[1];
            Block* t2 = j1->succs[0];
            Block* e2 = j1->succs[1];
            Inst* hbr = h->take_last();
            for (usize k = np; k + 1 < j1->insts.size(); ++k) h->append(j1->insts[k]);
            h->append(hbr);
            usize kt1 = pred_index(j1, t1), ke1 = pred_index(j1, e1);
            usize kt2 = pred_index(j2, t2), ke2 = pred_index(j2, e2);
            for (Inst* phi : j2->phis()) {
                for (usize k : {kt2, ke2})
                    if (Inst* o = phi->ops[k]; o->op == Op::Phi && o->block == j1)
                        set_operand(phi, k, o->ops[k == kt2 ? kt1 : ke1]);
            }
            Vec<Inst*> insts;
            for (usize k = 0; k < np; ++k) {
                Inst* phi = j1->insts[k];
                Inst* a = phi->ops[kt1];
                Inst* b = phi->ops[ke1];
                set_operand(phi, kt2, a);
                set_operand(phi, ke2, b);
                phi->block = j2;
                insts.push_back(phi);
            }
            for (Inst* i : j2->insts) insts.push_back(i);
            j2->set_insts(std::move(insts));
            j2->preds.set(kt2, t1);
            j2->preds.set(ke2, e1);
            t1->succs.set(0, j2);
            e1->succs.set(0, j2);
            j1->erase_range(0, j1->insts.size() - 1);
            j1->preds.clear();
            j1->succs.clear();
            t2->succs.clear();
            e2->succs.clear();
            merged = true;
        }
    }
    if (merged) remove_unreachable(f);
    Vec<u32> uses;
    bool sunk = false;
    for (Block* h : f.blocks) {
        Block* j = empty_arm_join(h);
        if (!j) continue;
        usize np = j->count_leading(Op::Phi);
        const Inst* c = h->terminator()->ops[0];
        for (usize k = np; k + 1 < j->insts.size(); ++k) {
            Inst* sel = j->insts[k];
            if (sel->op != Op::Select || !same_condition(sel->ops[0], c) || sel->ops[1]->block == j
                || sel->ops[2]->block == j)
                continue;
            Inst* tv = sel->ops[1];
            Inst* fv = sel->ops[2];
            sel->set_op(Op::Phi);
            bool flip = j->preds[0] != h->succs[0];
            set_operands(sel, {flip ? fv : tv, flip ? tv : fv});
            j->erase_at(k);
            j->insert_at(np++, sel);
            sunk = true;
        }
        if (np == 0) continue;
        Block* arm[2] = {h->succs[0], h->succs[1]};
        usize at[2] = {pred_index(j, arm[0]), pred_index(j, arm[1])};
        for (usize k = np; k + 1 < j->insts.size(); ++k) {
            Inst* u = j->insts[k];
            if ((u->op != Op::Add && u->op != Op::Sub) || u->ops[1]->op != Op::Phi || u->ops[1]->block != j
                || u->ops[0]->block == j || !u->ops[1]->ops[0]->is_const() || !u->ops[1]->ops[1]->is_const())
                continue;
            if (uses.empty()) count_operand_uses(f, uses);
            Inst* p = u->ops[1];
            Inst* x = u->ops[0];
            if (usize(p->id) >= uses.size() || uses[p->id] != 1) continue;
            OpList vals;
            vals.resize(2);
            for (int s2 = 0; s2 < 2; ++s2) {
                Inst* v = p->ops[at[s2]];
                if (v->imm == 0) {
                    vals[at[s2]] = x;
                    continue;
                }
                vals[at[s2]] = IRBuilder(f).before_terminator(arm[s2]).make(u->op, u->ty, {x, v});
            }
            if (usize(x->id) < uses.size()) ++uses[x->id];
            u->set_op(Op::Phi);
            set_operands(u, vals);
            j->erase_at(k);
            j->insert_at(np++, u);
            sunk = true;
        }
        bool from_h = false;
        for (usize k = 0; k < np && !from_h; ++k)
            for (const Inst* o : j->insts[k]->ops) from_h |= o->block == h && o->op != Op::Phi;
        if (!from_h) continue;
        if (uses.empty()) count_operand_uses(f, uses);
        bool writes = false;
        usize first = h->insts.size() > 65 ? h->insts.size() - 65 : 0;
        for (usize k = h->insts.size() - 1; k-- > first;) {
            Inst* i = h->insts[k];
            if (i->op == Op::Phi) break;
            if (has_side_effects(i->op)) writes = true;
            if (!(is_pure(i->op) && !i->is_const() && i->op != Op::VConst) && !(i->op == Op::Load && !writes))
                continue;
            if (usize(i->id) >= uses.size()) continue;
            for (int s = 0; s < 2; ++s) {
                usize n = uses_in(arm[s], i);
                for (const Inst* phi : j->phis()) n += phi->ops[at[s]] == i;
                if (n == 0 || n != uses[i->id]) continue;
                h->erase_at(k);
                arm[s]->insert_at(0, i);
                sunk = true;
                break;
            }
        }
    }
    for (Block* j : f.blocks) {
        if (j->preds.size() < 2) continue;
        for (usize k = 0; k + 1 < j->insts.size(); ++k) {
            Inst* u = j->insts[k];
            if (u->op != Op::Add || (u->ty != Ty::I32 && u->ty != Ty::I64) || u->ops[0]->block == j) continue;
            Inst* e = u->ops[1];
            Inst* p = (e->op == Op::ZExt || e->op == Op::SExt) && e->block == j ? e->ops[0] : e;
            if (p->op != Op::Phi || p->block != j || (p->ty != Ty::I32 && p->ty != u->ty)) continue;
            usize at = SIZE_MAX;
            bool ok = true;
            for (usize q = 0; q < p->ops.size() && ok; ++q) {
                if (!p->ops[q]->is_const()) ok = false;
                else if (p->ops[q]->imm != 0) ok = at == SIZE_MAX && j->preds[q]->succs.size() == 1, at = q;
            }
            if (!ok || at == SIZE_MAX) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            if (max(e->id, p->id) >= i32(uses.size()) || uses[p->id] != 1 || uses[e->id] != 1) continue;
            i64 c = p->ops[at]->imm;
            if (e->op == Op::ZExt) c = i64(u32(c));
            Inst* x = u->ops[0];
            IRBuilder b = IRBuilder(f).before_terminator(j->preds[at]);
            OpList vals;
            for (usize q = 0; q < p->ops.size(); ++q) vals.push_back(q == at ? b.make(Op::Add, u->ty, {x, b.constant(u->ty, c)}) : x);
            u->set_op(Op::Phi);
            set_operands(u, vals);
            j->erase_at(k);
            j->insert_at(0, u);
            sunk = true;
        }
    }
    if (merged || sunk) eliminate_dead_code(f);
    return merged || sunk;
}

namespace {
struct ThreeWay {
    static bool gt(const Inst* x, Inst*& a, Inst*& b, bool& sgn) {
        if (x->op == Op::Sgt || x->op == Op::Ugt) a = x->ops[0], b = x->ops[1];
        else if (x->op == Op::Slt || x->op == Op::Ult) a = x->ops[1], b = x->ops[0];
        else return false;
        sgn = x->op == Op::Sgt || x->op == Op::Slt;
        return true;
    }
    static bool of(const Inst* s, Inst*& g, Inst*& l) {
        if (s->op != Op::Sub || s->ty != Ty::I32) return false;
        Inst *a, *b, *c, *d;
        bool s1, s2;
        if (!gt(s->ops[0], a, b, s1) || !gt(s->ops[1], c, d, s2) || s1 != s2 || a != d || b != c) return false;
        g = s->ops[0], l = s->ops[1];
        return true;
    }
    static bool of_float(const Inst* s, Inst*& a, Inst*& b) {
        if (s->op != Op::Sub || s->ty != Ty::I32) return false;
        const Inst *d = s->ops[0], *m = s->ops[1];
        if (d->op != Op::Sub || m->op != Op::Mul || !m->ops[1]->is_const(3) || d->ops[0]->op != Op::Shl
            || !d->ops[0]->ops[1]->is_const(1) || d->ops[0]->ops[0]->op != Op::FNe)
            return false;
        const Inst* ne = d->ops[0]->ops[0];
        auto is = [](const Inst* c, Op o, Op swapped, const Inst* x, const Inst* y) {
            return (c->op == o && c->ops[0] == x && c->ops[1] == y) || (c->op == swapped && c->ops[0] == y && c->ops[1] == x);
        };
        for (int k = 0; k < 2; ++k) {
            a = ne->ops[k], b = ne->ops[1 - k];
            if (is(d->ops[1], Op::FGt, Op::FLt, a, b) && is(m->ops[0], Op::FLt, Op::FGt, a, b)) return true;
        }
        return false;
    }
    static Inst* fold_float(Function& f, Inst* s, Inst* a, Inst* b, Op op, i64 k) {
        int mask = 0;
        for (int v = -1; v <= 2; ++v) mask |= int(eval_compare(op, v, k, false)) << (v + 1);
        if (mask == 0 || mask == 15) return IRBuilder(f).entry_const(Ty::I32, mask == 15);
        static constexpr Pair<int, Op> sets[] = {{1, Op::FLt}, {2, Op::FEq}, {4, Op::FGt}, {3, Op::FLe}, {6, Op::FGe}, {13, Op::FNe}};
        IRBuilder ib = IRBuilder(f).at_index(s->block, s->block->index_of(s) + 1);
        for (auto [set, cmp] : sets) {
            if (mask == set) return ib.make(cmp, Ty::I32, {a, b});
            if (mask == (15 ^ set)) return ib.make(Op::Eq, Ty::I32, {ib.make(cmp, Ty::I32, {a, b}), ib.constant(Ty::I32, 0)});
        }
        return nullptr;
    }
    static Inst* fold(Function& f, Inst* s, Op op, i64 k) {
        Inst *g, *l;
        if (s->is_const()) return IRBuilder(f).entry_const(Ty::I32, eval_compare(op, s->imm, k, false));
        if (of_float(s, g, l)) return fold_float(f, s, g, l, op, k);
        if (!of(s, g, l)) return nullptr;
        int mask = 0;
        for (int v = -1; v <= 1; ++v) mask |= int(eval_compare(op, v, k, false)) << (v + 1);
        if (mask == 0 || mask == 7) return IRBuilder(f).entry_const(Ty::I32, mask == 7);
        if (mask == 4) return g;
        if (mask == 1) return l;
        Inst *a, *b;
        bool sgn;
        gt(g, a, b, sgn);
        Op r = mask == 2 ? Op::Eq : mask == 5 ? Op::Ne : mask == 6 ? (sgn ? Op::Sge : Op::Uge) : (sgn ? Op::Sle : Op::Ule);
        return IRBuilder(f).at_index(s->block, s->block->index_of(s) + 1).make(r, Ty::I32, {a, b});
    }
};
}

bool fold_three_way_compares(Function& f) {
    Vec<u32> uses, tests, joins;
    Replacer rep(f);
    bool changed = false;
    auto count = [&] {
        count_operand_uses(f, uses);
        tests.assign(usize(f.next_id), 0);
        joins.assign(usize(f.next_id), 0);
        for (Inst* i : insts_of(f))
            if (is_int_compare(i->op) && i->ops[1]->is_const()) ++tests[i->ops[0]->id];
            else if (i->op == Op::Phi && uses[i->id] == 1)
                for (Inst* o : i->ops) ++joins[o->id];
    };
    for (usize bi = 0; bi < f.blocks.size(); ++bi)
        for (usize k = 0; k < f.blocks[bi]->insts.size(); ++k) {
            Inst* c = f.blocks[bi]->insts[k];
            if (c->dead || !is_int_compare(c->op) || !c->ops[1]->is_const() || c->ops[0]->ty != Ty::I32) continue;
            Inst* x = c->ops[0];
            Inst *g, *l;
            Inst* r = nullptr;
            if (bool ints = ThreeWay::of(x, g, l); ints || ThreeWay::of_float(x, g, l)) {
                if (uses.empty()) count();
                if (usize(x->id) >= uses.size() || tests[x->id] + (ints ? joins[x->id] : 0) != uses[x->id]) continue;
                r = ThreeWay::fold(f, x, c->op, c->ops[1]->imm);
            } else if (x->op == Op::Phi) {
                bool all = true, some = false;
                for (Inst* o : x->ops) {
                    bool t = ThreeWay::of(o, g, l);
                    some |= t;
                    all &= t || (o->is_const() && o->imm >= -1 && o->imm <= 1);
                }
                if (!all || !some) continue;
                if (uses.empty()) count();
                if (usize(x->id) >= uses.size() || uses[x->id] != 1) continue;
                Inst* p = IRBuilder(f).at_index(x->block, 0).make(Op::Phi, Ty::I32);
                for (Inst* o : x->ops) add_operand(p, ThreeWay::fold(f, o, c->op, c->ops[1]->imm));
                k = f.blocks[bi]->index_of(c);
                r = p;
            }
            if (!r) continue;
            rep.set(c, r);
            kill(c);
            changed = true;
        }
    if (changed) rep.apply(f, true);
    return changed;
}
}
