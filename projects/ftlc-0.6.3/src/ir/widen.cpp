// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

class Widener {
   public:
    explicit Widener(Function& f) : f_(f), n0_(usize(f.next_id)) {}

    bool run() {
        Vec<Inst*> sexts, cmps;
        for (Inst* i : insts_of(f_)) {
            if (i->op == Op::SExt && i->ty == Ty::I64 && i->ops[0]->ty == Ty::I32 && widenable(i->ops[0])
                && !(i->ops[0]->op != Op::Phi && on_product_recurrence(i->ops[0], 8)))
                sexts.push_back(i);
            if (sext_exact_compare(i->op) && i->ops[0]->ty == Ty::I32) cmps.push_back(i);
        }
        if (sexts.empty()) return false;
        Vec<Pair<Inst*, Block*>> terms, keep;
        Vec<Block*> scalar;
        for (Block* b : f_.blocks)
            for (Inst* p : b->phis())
                for (usize j = 0; p->ty == Ty::I64 && j < p->ops.size(); ++j)
                    if (Inst* i = p->ops[j]; (i->op == Op::Add || i->op == Op::Sub) && i->ty == Ty::I64)
                        for (usize k = 0; k < (i->op == Op::Add ? 2u : 1u); ++k)
                            if (i->ops[k] == p) terms.push_back({i->ops[1 - k], b});
        for (auto [t, h] : terms)
            if (int lt = lane_term(t, 6, h); lt > 0) keep.push_back({t, h});
            else if (lt < 0 && (t->op == Op::SExt || t->op == Op::ZExt)) scalar.push_back(h);
        for (auto [t, h] : keep)
            if (!contains(scalar, h) && vector_loop(h)) std::erase(sexts, t);
        if (sexts.empty()) return false;
        memo_.assign(n0_, nullptr);
        uses_.build(f_);
        Vec<Pair<Inst*, Inst*>> repl;
        for (Inst* s : sexts)
            if (!narrow_accumulator(s->ops[0], 6)) repl.push_back({s, wide(s->ops[0])});
        auto ok = [&](Inst* x) {
            return has_twin(x) || x->is_const() || x->op == Op::Arg || x->block == f_.blocks[0];
        };
        auto before_loop = [&](Inst* x, Block* h) {
            if (!h || x->block == h || x->op == Op::Arg || x->is_const()) return false;
            need_doms();
            if (!dominates(x->block, h)) return false;
            return all_users(x, [&](const Inst* u) {
                return u->op == Op::SExt || sext_exact_compare(u->op) || (u->op == Op::Phi && u->block != h);
            });
        };
        Vec<Pair<Inst*, Block*>> pending;
        Vec<Block*> narrow;
        auto ok_before = [&](Inst* x, Block* h) {
            if (ok(x)) return true;
            if (x->block == h || !x->block) return false;
            need_doms();
            return dominates(x->block, h);
        };
        for (Inst* c : cmps) {
            Inst* a = c->ops[0];
            Inst* b = c->ops[1];
            for (Inst* x : {a, b}) {
                Inst* o = x == a ? b : a;
                if (!has_twin(x) && !has_twin(o) && (x->op == Op::Add || x->op == Op::Sub) && widenable(x)
                    && x->ops[1]->is_const() && has_twin(x->ops[0]) && memo_[x->ops[0]->id]->op == Op::Phi
                    && !on_product_recurrence(x, 8)) {
                    Block* h = x->ops[0]->block;
                    auto leaf_ok = [&](Inst* y) { return ok_before(y, h); };
                    if (ok(o) || invariant_arith(o, leaf_ok, 3)) wide(x);
                }
            }
            if (!has_twin(a) && !has_twin(b)) continue;
            if (ok(a) && ok(b)) {
                set_operands(c, {wide(a), wide(b)});
                continue;
            }
            Inst* bound = ok(a) ? b : a;
            Block* h = twin_header(bound == a ? b : a, 4);
            if (!h) continue;
            auto leaf_ok = [&](Inst* y) { return ok_before(y, h); };
            if (invariant_arith(bound, leaf_ok, 3)) {
                set_operands(c, {wide(a), wide(b)});
                continue;
            }
            if (before_loop(bound, h)) pending.push_back({c, h});
            else narrow.push_back(h);
        }
        for (auto& [c, h] : pending)
            if (!contains(narrow, h)) set_operands(c, {wide(c->ops[0]), wide(c->ops[1])});
        InstMap<u8> stays_narrow(f_);
        {
            Vec<Inst*> work;
            for (Inst* i : insts_of(f_))
                if (is_int_compare(i->op) && i->ops[0]->ty == Ty::I32)
                    for (Inst* o : i->ops)
                        if (has_twin(o) && !stays_narrow[o]) stays_narrow[o] = 1, work.push_back(o);
            while (!work.empty()) {
                Inst* v = take_back(work);
                for (Inst* o : v->ops)
                    if (has_twin(o) && !o->is_const() && !stays_narrow[o]) stays_narrow[o] = 1, work.push_back(o);
            }
        }
        Vec<Pair<Inst*, Inst*>> truncs;
        InstMap<u8> replaced(f_);
        for (auto& [s, w] : repl) replaced[s] = 1;
        for (Inst* v : twinned_) {
            if (stays_narrow[v]) continue;
            if (v->op != Op::Phi && all_users(v, [&](const Inst* u) { return has_twin(u) || replaced[u]; }))
                continue;
            Inst* t = f_.new_inst(Op::Trunc, Ty::I32);
            set_operands(t, {memo_[v->id]});
            place(v, t);
            truncs.push_back({v, t});
        }
        Vec<Inst*> out, after_phis;
        auto anchor = [&](const Inst* i) { return usize(i->id) < after_.size() && !after_[i->id].empty(); };
        for (Block* b : f_.blocks) {
            if (b != f_.blocks[0] && none_of(b->insts, anchor)) continue;
            out.clear();
            if (b == f_.blocks[0]) out.insert(out.end(), entry_consts_.begin(), entry_consts_.end());
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi) {
                    out.push_back(i);
                    if (usize(i->id) < after_.size())
                        for (Inst* n : after_[i->id]) (n->op == Op::Phi ? out : after_phis).push_back(n);
                    continue;
                }
                if (!after_phis.empty()) {
                    out.insert(out.end(), after_phis.begin(), after_phis.end());
                    after_phis.clear();
                }
                out.push_back(i);
                if (usize(i->id) < after_.size())
                    for (Inst* n : after_[i->id]) out.push_back(n);
            }
            out.insert(out.end(), after_phis.begin(), after_phis.end());
            after_phis.clear();
            b->edit_insts([&](Vec<Inst*>& v) { swap(v, out); });
        }
        InstMap<Inst*> to(f_);
        for (auto& [s, w] : repl) to[s] = w;
        for (auto& [v, t] : truncs) to[v] = t;
        auto to_of = [&](Inst* o) { return to.has(o) && to[o] ? to[o] : o; };
        for (auto& [s, w] : repl)
            for (Inst* u : uses_.of(s)) map_operands(u, to_of);
        for (auto& [v, t] : truncs)
            for (Inst* u : uses_.of(v)) map_operands(u, to_of);
        for (const Vec<Inst*>& made : after_)
            for (Inst* i : made) map_operands(i, to_of);
        for (Inst* c : cmps)
            if (c->ops[0]->ty == Ty::I64) rebase_on_increment(c);
        return true;
    }

   private:
    Function& f_;
    bool invariant_before(Inst* v, Block* h, Inst* c, int depth) {
        if (v->is_const()) return true;
        if (!v->block) return false;
        if (v->block != h && dominates(v->block, h)) return true;
        if (depth == 0 || v->ops.size() != 2 || !(v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul)) return false;
        if (v->block == c->block) {
            if (c->block->index_of(v) >= c->block->index_of(c)) return false;
        } else if (!dominates(v->block, c->block)) {
            return false;
        }
        return invariant_before(v->ops[0], h, v, depth - 1) && invariant_before(v->ops[1], h, v, depth - 1);
    }
    void rebase_on_increment(Inst* c) {
        for (int side = 0; side < 2; ++side) {
            Inst* a = c->ops[side];
            Inst* bound = c->ops[1 - side];
            if (a->op != Op::Add || a->ty != Ty::I64 || !a->ops[1]->is_const() || a->ops[0]->op != Op::Phi) continue;
            Inst* p = a->ops[0];
            Inst* x = nullptr;
            for (Inst* o : p->ops)
                if (o != a && o->op == Op::Add && o->ty == Ty::I64 && o->ops[0] == p && o->ops[1]->is_const() && o->block)
                    x = o;
            if (!x) continue;
            if (x->block == c->block) {
                if (c->block->index_of(x) >= c->block->index_of(c)) continue;
            } else {
                need_doms();
                if (!dominates(x->block, c->block)) continue;
            }
            i64 d = x->ops[1]->imm - a->ops[1]->imm;
            Inst* nb;
            if (bound->is_const()) {
                nb = IRBuilder(f_).entry_const(Ty::I64, bound->imm + d);
            } else {
                need_doms();
                if (!invariant_before(bound, p->block, c, 3)) continue;
                Inst* k = IRBuilder(f_).entry_const(Ty::I64, d);
                nb = f_.new_inst(Op::Add, Ty::I64);
                set_operands(nb, {bound, k});
                nb->block = bound->block;
                const Vec<Inst*>& bi = bound->block->insts;
                auto at = find(bi, bound);
                while (at + 1 != bi.end() && (*(at + 1))->op == Op::Phi) ++at;
                if (at == bi.end()) continue;
                bound->block->insert_at(usize(at + 1 - bi.begin()), nb);
            }
            set_operand(c, side, x);
            set_operand(c, 1 - side, nb);
            return;
        }
    }
    bool doms_ = false;
    bool depths_ = false;
    void need_doms() {
        if (!doms_) compute_rpo(f_), compute_dominators(f_), doms_ = true;
    }
    Block* twin_header(const Inst* v, int depth) const {
        if (!has_twin(v) || depth == 0) return nullptr;
        Inst* w = memo_[v->id];
        if (w->op == Op::Phi) return v->block;
        if (w->op == Op::SExt || w->op == Op::Const || v->ops.size() != 2) return nullptr;
        if (Block* h = twin_header(v->ops[0], depth - 1)) return h;
        return twin_header(v->ops[1], depth - 1);
    }
    template <class Ok>
    bool invariant_arith(Inst* v, Ok& ok, int depth) {
        if (ok(v)) return true;
        return depth > 0 && (v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul) && widenable(v)
            && !on_product_recurrence(v, 8) && invariant_arith(v->ops[0], ok, depth - 1) && invariant_arith(v->ops[1], ok, depth - 1);
    }
    Vec<Inst*> memo_;
    usize n0_;
    Vec<Vec<Inst*>> after_;
    Vec<Inst*> entry_consts_;
    Vec<Inst*> twinned_;

    static bool sext_exact_compare(Op op) {
        return op >= Op::Eq && op <= Op::Sge;
    }
    bool vector_loop(Block* h) {
        need_doms();
        Vec<Block*> latches, outside, body;
        loop_entries(h, latches, outside);
        usize nb = 0;
        for (Block* b : f_.blocks) nb = max(nb, usize(b->id) + 1);
        Vec<u8> mark(nb, 0);
        mark[h->id] = 1;
        loop_body(latches, body, mark);
        if (latches.empty() || body.size() > 3) return false;
        for (Block* b : body)
            for (Inst* x : b->insts)
                if (x->op == Op::Call || (b != h && x->op == Op::Phi && any_of(b->preds,
                                                     [&](const Block* p) { return is_back_edge(b, p); })))
                    return false;
        return true;
    }
    int lane_term(const Inst* v, int depth, const Block* h) {
        if (v->op == Op::SExt) v = v->ops[0];
        if (v->op == Op::Load) return v->mem == Ty::I32 ? 1 : -1;
        if (v->op == Op::Mul && !v->ops[1]->is_const()) return -1;
        if (depth == 0 || (v->op == Op::Phi && v->block == h)) return 0;
        if (v->op == Op::Phi && (need_doms(), any_of(v->block->preds,
                                                        [&](const Block* p) { return is_back_edge(v->block, p); })))
            return -1;
        int r = 0;
        for (const Inst* o : v->ops)
            if (int t = o->is_const() ? 0 : lane_term(o, depth - 1, h); t < 0) return -1;
            else r |= t;
        return r;
    }
    static bool widenable(const Inst* v) {
        return v->ty == Ty::I32
            && (v->op == Op::Phi || ((v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul) && v->nsw)
                || (v->op == Op::Shl && v->nsw && v->ops[1]->is_const())
                || (v->op == Op::Sar && v->ops[1]->is_const()));
    }
    static bool reads_low_half(const Inst* u, const Inst* v) {
        if (u->op == Op::Store)
            return u->ops[1] == v && u->ops[0] != v && (u->mem == Ty::I8 || u->mem == Ty::I16 || u->mem == Ty::I32);
        return (u->op == Op::And || u->op == Op::Or || u->op == Op::Xor || u->op == Op::Shr || u->op == Op::Sar)
            && u->ops[0] == v && u->ops[1]->is_const();
    }
    UseLists uses_;
    template <class F>
    bool all_users(const Inst* v, F&& ok) const {
        for (u32 k = uses_.start[v->id]; k < uses_.start[v->id + 1]; ++k)
            if (!ok(uses_.list[k])) return false;
        return true;
    }
    Vec<u8> dies_[2];
    bool narrow_dies(Inst* u, const Inst* v, bool wider) {
        if (u->op == Op::SExt || u->op == Op::Phi || u->op == Op::Ret) return true;
        if (sext_exact_compare(u->op)) {
            const Inst* x = u->ops[0] == v ? u->ops[1] : u->ops[0];
            return !wider || x->is_const() || x->op == Op::Arg || x->block == f_.blocks[0] || widenable(x);
        }
        if (widenable(u) && usize(u->id) < n0_) {
            u8& m = dies_[wider][u->id];
            if (!m) {
                m = 1;
                bool ok = all_users(u, [&](Inst* x) { return narrow_dies(x, u, wider); });
                dies_[wider][u->id] = ok ? 1 : 2;
            }
            if (dies_[wider][u->id] == 1) return true;
        }
        return wider && reads_low_half(u, v);
    }
    bool phi_worth_widening(Inst* phi) {
        if (dies_[0].empty()) dies_[0].assign(n0_, 0), dies_[1].assign(n0_, 0);
        return (all_users(phi, [&](Inst* u) { return narrow_dies(u, phi, false); })
                   || all_users(phi, [&](Inst* u) { return narrow_dies(u, phi, true); }))
            && wide_use_in_loop(phi);
    }
    Vec<i8> acc_false_, acc_true_;
    bool narrow_accumulator(Inst* v, int depth) {
        if (usize(v->id) >= n0_ || depth == 0 || !widenable(v)) return false;
        if (acc_false_.empty()) acc_false_.assign(n0_, 0), acc_true_.assign(n0_, 127);
        if (depth <= acc_false_[v->id]) return false;
        if (depth >= acc_true_[v->id]) return true;
        bool r = narrow_accumulator_walk(v, depth);
        if (r) acc_true_[v->id] = i8(depth);
        else acc_false_[v->id] = i8(depth);
        return r;
    }
    bool narrow_accumulator_walk(Inst* v, int depth) {
        if (v->op == Op::Phi) {
            need_doms();
            for (Block* p : v->block->preds)
                if (is_back_edge(v->block, p)) return !product_recurrence(v) && !wide_use_in_loop(v);
        }
        if (v->op == Op::Sar) return narrow_accumulator(v->ops[0], depth - 1);
        for (Inst* o : v->ops)
            if (narrow_accumulator(o, depth - 1)) return true;
        return false;
    }
    Vec<u8> in_loop_use_;
    bool wide_use_in_loop(Inst* phi) {
        if (in_loop_use_.empty()) in_loop_use_.assign(n0_, 0);
        u8& m = in_loop_use_[phi->id];
        if (m) return m == 1;
        need_doms();
        Vec<Block*> latches, outside, body;
        loop_entries(phi->block, latches, outside);
        if (latches.empty()) return (m = 1) == 1;
        for (usize k = 0; k < phi->ops.size(); ++k) {
            const Inst* x = phi->ops[k];
            if ((x->op == Op::Add || x->op == Op::Sub) && x->ops[0] == phi && x->ops[1]->is_const())
                return (m = 1) == 1;
        }
        usize nb = 0;
        for (Block* b : f_.blocks) nb = max(nb, usize(b->id) + 1);
        Vec<u8> mark(nb, 0);
        mark[phi->block->id] = 1;
        loop_body(latches, body, mark);
        for (Block* b : body)
            for (Block* p : b->preds)
                if (is_back_edge(b, p)) return (m = 1) == 1;
        Vec<Inst*> work{phi}, seen{phi};
        bool found = false;
        while (!work.empty() && !found) {
            Inst* v = take_back(work);
            all_users(v, [&](Inst* u) {
                if (!u->block || usize(u->block->id) >= nb || !mark[u->block->id]) return true;
                if (u->op == Op::SExt || sext_exact_compare(u->op)) return !(found = true);
                if ((u->op == Op::Phi || widenable(u)) && usize(u->id) < n0_
                    && !contains(seen, u))
                    seen.push_back(u), work.push_back(u);
                return true;
            });
        }
        m = found ? 1 : 2;
        return found;
    }
    bool has_twin(const Inst* v) const { return usize(v->id) < n0_ && memo_[v->id]; }

    static bool scales(const Inst* v) { return v->op == Op::Mul || v->op == Op::Shl; }
    static bool reaches(const Inst* v, const Inst* phi, int depth) {
        if (v == phi) return true;
        if (v->op == Op::Phi || !(widenable(v) || scales(v)) || depth == 0) return false;
        return reaches(v->ops[0], phi, depth - 1) || reaches(v->ops[1], phi, depth - 1);
    }
    static bool product_feeds(const Inst* v, const Inst* phi, int depth) {
        if (v->op == Op::Phi || !(widenable(v) || scales(v)) || depth == 0) return false;
        if (scales(v)) return reaches(v, phi, 8);
        return product_feeds(v->ops[0], phi, depth - 1) || product_feeds(v->ops[1], phi, depth - 1);
    }
    Vec<u8> product_;
    bool product_recurrence(const Inst* phi) {
        if (product_.empty()) product_.assign(n0_, 0);
        u8& m = product_[phi->id];
        if (!m)
            m = any_of(phi->ops, [&](const Inst* o) { return product_feeds(o, phi, 8); })
                ? 1 : 2;
        return m == 1;
    }
    bool on_product_recurrence(const Inst* v, int depth, const Block* at = nullptr) {
        if (usize(v->id) >= n0_) return false;
        if (!at) at = v->block;
        if (v->op == Op::Phi) {
            if (v->ty != Ty::I32 || !product_recurrence(v)) return false;
            if constexpr (!target_has_neon) return true;
            if (!depths_) need_doms(), compute_loop_depth(f_), depths_ = true;
            return v->block->loop_depth >= at->loop_depth;
        }
        if (!(widenable(v) || scales(v)) || depth == 0) return false;
        return on_product_recurrence(v->ops[0], depth - 1, at) || on_product_recurrence(v->ops[1], depth - 1, at);
    }

    void place(Inst* anchor, Inst* n) {
        if (after_.size() <= usize(anchor->id)) after_.resize(usize(anchor->id) + 1);
        after_[anchor->id].push_back(n);
        n->block = anchor->block;
    }

    Inst* wide(Inst* v) {
        if (usize(v->id) < n0_ && memo_[v->id]) return memo_[v->id];
        Inst* w;
        if (v->op == Op::Const) {
            w = f_.new_inst(Op::Const, Ty::I64);
            w->imm = i32(v->imm);
            w->block = f_.blocks[0];
            entry_consts_.push_back(w);
        } else if (v->op == Op::Phi && v->ty == Ty::I32 && !product_recurrence(v) && phi_worth_widening(v)) {
            w = f_.new_inst(Op::Phi, Ty::I64);
            place(v, w);
            memo_[v->id] = w;
            twinned_.push_back(v);
            truncate_operands(w, v->ops.size());
            for (usize k = 0; k < v->ops.size(); ++k) set_operand(w, k, wide(v->ops[k]));
            return w;
        } else if (widenable(v) && v->op != Op::Phi && on_product_recurrence(v, 8)) {
            w = leaf(v);
        } else if (widenable(v) && v->op == Op::Sar && !real_twin(v->ops[0])) {
            w = leaf(v);
        } else if (widenable(v) && v->op == Op::Sar) {
            Inst* a = wide(v->ops[0]);
            w = f_.new_inst(Op::Sar, Ty::I64);
            set_operands(w, {a, v->ops[1]});
            place(v, w);
            twinned_.push_back(v);
        } else if (widenable(v) && v->op != Op::Phi) {
            Inst* a = wide(v->ops[0]);
            Inst* b = wide(v->ops[1]);
            w = f_.new_inst(v->op, Ty::I64);
            set_operands(w, {a, b});
            place(v, w);
            twinned_.push_back(v);
        } else {
            w = leaf(v);
        }
        if (usize(v->id) < n0_) memo_[v->id] = w;
        return w;
    }
    bool real_twin(Inst* v) {
        if (usize(v->id) >= n0_ || !widenable(v)) return false;
        if (Inst* w = memo_[v->id]) return !(w->op == Op::SExt && w->ops[0] == v);
        return v->op == Op::Phi ? !product_recurrence(v) && phi_worth_widening(v) : !on_product_recurrence(v, 8);
    }
    Inst* leaf(Inst* v) {
        Inst* w = f_.new_inst(Op::SExt, Ty::I64);
        set_operands(w, {v});
        Inst* anchor = v;
        if (v->op == Op::Phi)
            for (Inst* i : v->block->phis()) anchor = i;
        place(anchor, w);
        return w;
    }
};

}

bool widen_sign_extensions(Function& f) {
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c, op_bit_lo(Op::Ne), false, true) || c.step != 1 || !c.next->nsw) continue;
        if (none_of(b->insts, [](const Inst* i) { return i->op == Op::Call || i->op == Op::Syscall; })) c.cmp->set_op(Op::Slt);
    }
    bool folded = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c, counted_cmps, false, true) || c.next->ty != Ty::I32 || !c.start->is_const() || !c.bound->is_const()) continue;
        for (usize k = 0; k < b->insts.size() && b->insts[k]->op == Op::Phi; ++k) {
            Inst *q = b->insts[k], *n = q->ops[c.back_idx], *s = q->ops[c.pre_idx];
            if (q == c.iv || q->ty != Ty::I32 || !s->is_const() || n->op != Op::Add || n->ops[0] != q || n->nsw
                || !n->ops[1]->is_const(c.step))
                continue;
            IRBuilder ib = IRBuilder(f).at_index(b, b->count_leading(Op::Phi));
            Inst* j = ib.make(Op::Add, q->ty, {c.iv, ib.entry_const(q->ty, i32(s->imm - c.start->imm))});
            for (Inst* u : insts_of(f)) replace_operand(u, q, j);
            folded = true;
        }
    }
    return Widener(f).run() || folded;
}

bool widen_counted_extensions(Function& f) {
    struct Range {
        i64 lo, hi;
    };
    constexpr i64 top = (i64{1} << 31) - 1;
    bool changed = false;
    Vec<Inst*> counters;
    Vec<Range> ranges;
    for (Block* h : f.blocks) {
        if (h->preds.size() != 2) continue;
        for (Inst* p : h->phis()) {
            if (p->ty != Ty::I32) continue;
            for (usize back = 0; back < 2; ++back) {
                Inst* s = p->ops[1 - back];
                Inst* p1 = p->ops[back];
                Block* l = h->preds[back];
                Inst* t = l->terminator();
                if (!s->is_const() || s->imm < 0 || s->imm >= top || p1->op != Op::Add || p1->ops[0] != p
                    || !p1->ops[1]->is_const(1) || !t || t->op != Op::CondBr || l->succs[0] != h || l->succs[1] == h)
                    continue;
                Inst* c = t->ops[0];
                if ((c->op != Op::Ult && c->op != Op::Slt) || c->ops[0] != p1 || !c->ops[1]->is_const()) continue;
                i64 n = c->ops[1]->imm;
                if (n <= 0 || n > top) continue;
                counters.push_back(p);
                ranges.push_back({s->imm, max(s->imm, n - 1)});
                break;
            }
        }
    }
    if (counters.empty()) return false;
    InstMap<Inst*> twin(f);
    Vec<Inst*> replaced;
    Vec<Vec<Inst*>> tree;
    auto range_of = [&](auto&& self, Inst* e, int depth, Range& r) -> bool {
        if (depth > 8 || e->ty != Ty::I32) return false;
        if (e->is_const()) return e->imm >= 0 && e->imm <= top && (r = {e->imm, e->imm}, true);
        for (usize k = 0; k < counters.size(); ++k)
            if (e == counters[k]) return r = ranges[k], true;
        if (e->ops.size() != 2 || !e->ops[1]->is_const()) return false;
        Range a;
        if (!self(self, e->ops[0], depth + 1, a)) return false;
        i64 c = e->ops[1]->imm;
        switch (e->op) {
            case Op::Add: r = {a.lo + c, a.hi + c}; break;
            case Op::Shl:
                if (c < 0 || c > 30) return false;
                r = {a.lo << c, a.hi << c};
                break;
            case Op::Mul:
                if (c < 0 || c > top) return false;
                r = {a.lo * c, a.hi * c};
                break;
            case Op::And:
                if (c < 0) return false;
                r = {0, min(a.hi, c)};
                break;
            default: return false;
        }
        return r.lo >= 0 && r.hi <= top;
    };
    UseLists users;
    auto back_of = [](const Inst* p) -> usize { return p->ops[0]->op == Op::Add && p->ops[0]->ops[0] == p ? 0 : 1; };
    {
        users.build(f);
        Vec<Inst*> keep;
        Vec<Range> keep_r;
        Vec<Vec<Inst*>> keep_t;
        for (usize k = 0; k < counters.size(); ++k) {
            Inst* p = counters[k];
            usize back = back_of(p);
            Inst* p1 = p->ops[back];
            bool ok = true, any = false;
            Vec<Inst*> work = {p}, exts;
            for (usize w = 0; w < work.size() && ok && w < 64; ++w)
                for (Inst* u : users.of(work[w])) {
                    if (u == p1 || u == p) continue;
                    if ((u->op == Op::ZExt || u->op == Op::SExt) && u->ty == Ty::I64) {
                        any = true;
                        exts.push_back(u);
                        continue;
                    }
                    if ((u->op == Op::Add || u->op == Op::Shl || u->op == Op::Mul || u->op == Op::And)
                        && u->ty == Ty::I32 && u->ops[1]->is_const() && u->ops[0] == work[w]) {
                        work.push_back(u);
                        continue;
                    }
                    ok = false;
                    break;
                }
            if (ok && any) {
                keep.push_back(p), keep_r.push_back(ranges[k]);
                work.erase(work.begin());
                work.insert(work.end(), exts.begin(), exts.end());
                keep_t.push_back(std::move(work));
            }
        }
        counters = std::move(keep);
        ranges = std::move(keep_r);
        tree = std::move(keep_t);
        if (counters.empty()) return false;
    }
    for (Block* b : f.blocks)
        for (usize x = 0; x < b->insts.size(); ++x) {
            Inst* z = b->insts[x];
            if ((z->op != Op::ZExt && z->op != Op::SExt) || z->ty != Ty::I64 || z->ops[0]->ty != Ty::I32) continue;
            Inst* e = z->ops[0];
            if (e->is_const()) continue;
            Range r;
            if (!range_of(range_of, e, 0, r)) continue;
            bool counter_only = contains(counters, e);
            auto twin_of = [&](Inst* p) {
                Inst*& t = twin[p];
                if (!t) {
                    usize back = back_of(p);
                    Inst* p1 = p->ops[back];
                    IRBuilder ib(f);
                    t = ib.at_index(p->block, 0).make(Op::Phi, Ty::I64);
                    usize at = p1->block->index_of(p1);
                    Inst* one = ib.entry_const(Ty::I64, 1);
                    Inst* t1 = IRBuilder(f).at_index(p1->block, at + 1).make(Op::Add, Ty::I64, {t, one});
                    Inst* s64 = ib.entry_const(Ty::I64, p->ops[1 - back]->imm);
                    set_operands(t, back == 0 ? OpList{t1, s64} : OpList{s64, t1});
                    if (twin.size() < usize(f.next_id)) twin.resize(usize(f.next_id), nullptr);
                }
                return twin[p];
            };
            auto rebuild = [&](auto&& self, Inst* v, IRBuilder& ib) -> Inst* {
                if (v->is_const()) return ib.entry_const(Ty::I64, v->imm);
                for (Inst* c : counters)
                    if (v == c) return twin_of(c);
                return ib.make(v->op, Ty::I64, {self(self, v->ops[0], ib), ib.entry_const(Ty::I64, v->ops[1]->imm)});
            };
            Inst* w;
            if (counter_only) {
                w = twin_of(e);
            } else {
                IRBuilder ib = IRBuilder(f).before(z);
                w = rebuild(rebuild, e, ib);
            }
            for (Inst* u : users.of(z)) replace_operand(u, z, w);
            replaced.push_back(z);
            changed = true;
            x = b->index_of(z);
        }
    for (usize k = 0; k < counters.size(); ++k) {
        Inst* p = counters[k];
        Inst* t = twin.has(p) ? twin[p] : nullptr;
        if (!t) continue;
        usize back = back_of(p);
        Inst* p1 = p->ops[back];
        Inst* c = p->block->preds[back]->terminator()->ops[0];
        Inst* t1 = t->ops[back];
        auto gone = [&](const Inst* u) { return contains(replaced, u); };
        bool alone = true;
        for (Inst* u : tree[k])
            alone &= u->op == Op::ZExt || u->op == Op::SExt ? gone(u) : true;
        for (Inst* u : users.of(p))
            alone &= u == p1 || gone(u) || contains(tree[k], u);
        for (Inst* u : users.of(p1))
            alone &= u == p || u == c || contains(replaced, u);
        if (!alone) continue;
        c->op = Op::Slt;
        set_operands(c, {t1, IRBuilder(f).entry_const(Ty::I64, c->ops[1]->imm)});
    }
    return changed;
}

bool retire_narrow_counters(Function& f) {
    Vec<Inst*> twins;
    for (Block* h : f.blocks) {
        if (h->preds.size() != 2) continue;
        for (Inst* p : h->phis()) {
            if (p->ty != Ty::I32) continue;
            for (usize back = 0; back < 2; ++back) {
                Inst *s = p->ops[1 - back], *p1 = p->ops[back];
                if (!s->is_const() || p1->op != Op::Add || !p1->nsw || p1->ops[0] != p || !p1->ops[1]->is_const()) continue;
                for (Inst* q : h->phis()) {
                    Inst *t = q->ops[1 - back], *q1 = q->ops[back];
                    if (q->ty == Ty::I64 && t->is_const() && t->imm == s->imm && q1->op == Op::Add && q1->ops[0] == q
                        && q1->ops[1]->is_const() && q1->ops[1]->imm == p1->ops[1]->imm) {
                        twins.push_back(p), twins.push_back(q);
                        break;
                    }
                }
                break;
            }
        }
    }
    if (twins.empty()) return false;
    UseLists uses;
    uses.build(f);
    compute_rpo(f);
    compute_dominators(f);
    bool changed = false;
    for (usize k = 0; k < twins.size(); k += 2) {
        Inst *p = twins[k], *q = twins[k + 1];
        Block* h = p->block;
        usize back = p->ops[0]->op == Op::Add && p->ops[0]->ops[0] == p ? 0 : 1;
        Inst *p1 = p->ops[back], *q1 = q->ops[back];
        auto before = [&](const Inst* x) {
            return x->is_const() || x->op == Op::Arg || (x->block && x->block != h && dominates(x->block, h));
        };
        auto signed_cmp = [](Op op) { return op == Op::Slt || op == Op::Sle || op == Op::Sgt || op == Op::Sge; };
        Vec<Inst*> cmps;
        bool ok = true;
        for (Inst* v : {p, p1})
            for (Inst* u : uses.of(v)) {
                if (u == p || u == p1) continue;
                if (signed_cmp(u->op) && u->ops[0]->ty == Ty::I32 && before(u->ops[u->ops[0] == v ? 1 : 0])
                    && u->ops[0] != u->ops[1])
                    cmps.push_back(u);
                else
                    ok = false;
            }
        if (!ok || cmps.empty()) continue;
        Inst* q2 = nullptr;
        auto reaches = [](const Inst* d, const Inst* u) {
            if (d->block != u->block) return dominates(d->block, u->block);
            for (const Inst* x : d->block->insts) {
                if (x == d) return true;
                if (x == u) return false;
            }
            return false;
        };
        for (Inst* c : cmps) {
            usize side = c->ops[0] == p || c->ops[0] == p1 ? 0 : 1;
            Inst* x = c->ops[1 - side];
            Inst* wx;
            if (x->is_const()) {
                wx = IRBuilder(f).entry_const(Ty::I64, x->imm);
            } else {
                Block* xb = x->op == Op::Arg ? f.blocks[0] : x->block;
                usize at = 0;
                if (x->op != Op::Arg) {
                    at = xb->index_of(x) + 1;
                    while (at < xb->insts.size() && xb->insts[at]->op == Op::Phi) ++at;
                } else {
                    for (usize j = 0; j < xb->insts.size(); ++j)
                        if (xb->insts[j]->op == Op::Arg) at = j + 1;
                }
                wx = IRBuilder(f).at_index(xb, at).make(Op::SExt, Ty::I64, {x});
            }
            if (c->ops[side] == p1 && !reaches(q1, c)) {
                if (!q2) q2 = IRBuilder(f).before(p1).make(Op::Add, Ty::I64, {q, IRBuilder(f).entry_const(Ty::I64, q1->ops[1]->imm)});
                set_operand(c, side, q2);
            } else {
                set_operand(c, side, c->ops[side] == p ? q : q1);
            }
            set_operand(c, 1 - side, wx);
            changed = true;
        }
    }
    return changed;
}

}
