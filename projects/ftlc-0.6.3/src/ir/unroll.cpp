// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {

static bool i32_range(const Inst* v) {
    return ((v->op == Op::SExt || v->op == Op::ZExt) && v->ops[0]->ty == Ty::I32)
        || (v->is_const() && fits_i32(v->imm));
}

bool entered_below(Block* from, const Inst* start, const Inst* bound, bool is_unsigned) {
    Op lt = is_unsigned ? Op::Ult : Op::Slt, gt = is_unsigned ? Op::Ugt : Op::Sgt;
    Op ge = is_unsigned ? Op::Uge : Op::Sge, le = is_unsigned ? Op::Ule : Op::Sle;
    return entry_decides(from, true, [&](const Inst* c, bool taken) -> int {
        return (taken && c->op == lt && c->ops[0] == start && c->ops[1] == bound)
            || (taken && c->op == gt && c->ops[0] == bound && c->ops[1] == start)
            || (!taken && c->op == ge && c->ops[0] == start && c->ops[1] == bound)
            || (!taken && c->op == le && c->ops[0] == bound && c->ops[1] == start);
    });
}

static bool entered_nonneg(Block* from, const Inst* v) {
    i64 k = 0;
    const Inst* x = v;
    if (v->op == Op::Add && v->ops[1]->is_const()) k = v->ops[1]->imm, x = v->ops[0];
    return entry_decides(from, true, [&](const Inst* c, bool taken) -> int {
        Op op = Op::Eq;
        const Inst* m = compare_with_const(c, x, taken, op);
        if (!m || (op != Op::Sgt && op != Op::Sge)) return 0;
        return (op == Op::Sgt ? __int128{m->imm} + 1 : m->imm) + k >= 0;
    });
}

Inst* guard_trip_wrap(Function& f, Block* g, Inst* ok, Inst* bound, Inst* start) {
    if ((i32_range(bound) && i32_range(start)) || (start->is_const() && start->imm <= 0)
        || (bound->is_const() && bound->imm >= -1) || entered_below(g, start, bound, false))
        return ok;
    IRBuilder ib(f, g);
    Inst* lt = ib.make(Op::Slt, Ty::I32, {start, bound});
    return ib.make(Op::And, Ty::I32, {ok, lt});
}

Inst* guard_walk_trip(Function& f, Block* g, Inst* d, i64 step, i64 count, Inst** elems) {
    int k = 0;
    while (!((step >> k) & 1)) ++k;
    u64 odd = u64(step >> k), inv = odd;
    for (int it = 0; it < 6; ++it) inv *= 2 - odd * inv;
    IRBuilder ib(f, g);
    Inst* x = k ? ib.make(Op::Rotl, Ty::I64, {d, ib.entry_const(Ty::I64, 64 - k)}) : d;
    if (odd > 1) x = ib.make(Op::Mul, Ty::I64, {x, ib.entry_const(Ty::I64, i64(inv))});
    if (elems) *elems = x;
    return ib.make(
        Op::Ult, Ty::I32,
        {ib.make(Op::Sub, Ty::I64, {x, ib.entry_const(Ty::I64, count)}),
         ib.entry_const(Ty::I64, INT64_MAX / step - count + 1)}
    );
}

namespace {

constexpr int base_unroll_factor = 4;
static bool unrollable(const Inst* i) {
    if (i->op == Op::Call || is_vec_ty(i->ty) || is_vec_ty(i->mem)) return false;
    return i->op != Op::Syscall || asm_kind(i) == AsmOp::AtomicLoad || asm_kind(i) == AsmOp::AtomicStore;
}
constexpr usize max_body_x8 = 5;
constexpr usize max_body_x4 = 8;
constexpr usize max_body = 24;

class Unroller {
   public:
    explicit Unroller(Function& f) : f_(f) {}

    bool run() {
        bool changed = false;
        usize nb = f_.blocks.size();
        in_rpo_ = f_.rpo_epoch == f_.cfg_epoch;
        for (at_ = 0; at_ < nb; ++at_) changed |= try_loop(f_.blocks[at_]);
        return changed;
    }

   private:
    Function& f_;
    IRBuilder ib_{f_};
    bool in_rpo_ = false;
    usize at_ = 0;
    UseLists uses_;
    Vec<u32> ord_;
    Vec<u32> block_at_;
    Vec<u8> mark_;
    Vec<u8> appended_use_;
    usize marked_ = 0;
    ValueMap map_;

    void snapshot() {
        uses_.build(f_);
        ord_.assign(usize(f_.next_id), 0);
        mark_.assign(ord_.size(), 0);
        appended_use_.assign(ord_.size(), 0);
        block_at_.clear();
        marked_ = f_.blocks.size();
        u32 k = 0;
        for (Block* x : f_.blocks) {
            block_at_.push_back(k);
            for (Inst* i : x->insts) ord_[i->id] = k++;
        }
    }

    bool try_loop(Block* b) {
        if (b->short_tail) return false;
        Inst* t = b->terminator();
        Inst* tc = t && t->op == Op::CondBr ? t->ops[0] : nullptr;
        Op old_op = tc ? tc->op : Op::Ne;
        Inst *old_x = nullptr, *old_k = nullptr;
        if (tc && tc->block == b && (tc->op == Op::Ugt || tc->op == Op::Ne) && tc->ops[0]->op == Op::Phi
            && tc->ops[0]->block == b && tc->ops[1]->is_const(0))
            for (Inst* x : tc->ops[0]->ops)
                if (x->op == Op::Add && x->block == b && x->ops[0] == tc->ops[0] && x->ops[1]->is_const()
                    && x->ops[1]->imm == -1) {
                    if (b->index_of(x) > b->index_of(tc)) {
                        if (x->ops[1]->block == b) set_operand(x, 1, ib_.entry_const(x->ty, -1));
                        b->erase_at(b->index_of(x));
                        b->insert_at(b->index_of(tc), x);
                    }
                    old_x = tc->ops[0], old_k = tc->ops[1];
                    set_form(tc, Op::Ne, {x, ib_.entry_const(x->ty, -1)});
                    break;
                }
        if (try_counted(b)) return true;
        if (old_x) set_opcode(tc, old_op), set_operands(tc, {old_x, old_k});
        return try_branchy(b);
    }

    bool try_branchy(Block* h) {
        if (h->preds.size() != 2) return false;
        Block* j = nullptr;
        usize back = 0;
        for (usize k = 0; k < 2; ++k)
            if (h->preds[k] != h && h->preds[k]->succs.size() == 2
                && (h->preds[k]->succs[0] == h || h->preds[k]->succs[1] == h))
                j = h->preds[k], back = k;
        if (!j || j == h) return false;
        usize pre_idx = 1 - back;
        Block* pre = h->preds[pre_idx];
        Inst* t = j->terminator();
        if (pre->succs.size() != 1 || pre == j || !t || t->op != Op::CondBr || j->succs[0] != h) return false;
        Block* exit = j->succs[1];
        Inst* cmp = t->ops[0];
        bool le = cmp->op == Op::Sle;
        if ((cmp->op != Op::Slt && !le) || cmp->block != j) return false;
        Inst *next = cmp->ops[0], *bound = cmp->ops[1];
        if (next->op != Op::Add || !next->ops[1]->is_const(1)) return false;
        Inst* iv = next->ops[0];
        if (iv->op != Op::Phi || iv->block != h || iv->ops[back] != next) return false;
        Ty ty = next->ty;
        if ((ty != Ty::I64 && ty != Ty::I32)
            || (le && bound->is_const() && bound->imm == (ty == Ty::I32 ? INT32_MAX : INT64_MAX)))
            return false;
        Vec<Block*> body;
        BlockMap<u8> mark(f_.blocks.size() + 1);
        loop_body(h, {j}, body, mark);
        if (body.size() < 2 || body.size() > 3 || mark[exit] || mark[pre]) return false;
        if (bound->block && mark.has(bound->block) && mark[bound->block]) return false;
        usize n = 0;
        for (Block* x : body) {
            if (x != h)
                for (Block* p : x->preds)
                    if (!mark[p]) return false;
            for (Block* s : x->succs)
                if (!(mark[s] || (x == j && s == exit)) || (s == h && x != j) || s == x) return false;
            for (Inst* i : x->insts) {
                if (!unrollable(i)) return false;
                n += i->op != Op::Phi && !is_terminator(i->op);
            }
        }
        if (n > max_body) return false;
        for (Block* x : body) {
            if (x == h) continue;
            Vec<Block*> work(x->succs.begin(), x->succs.end());
            for (usize steps = 0; !work.empty() && steps < 16; ++steps) {
                Block* y = take_back(work);
                if (y == x) return false;
                if (y != h && mark[y])
                    for (Block* s : y->succs) work.push_back(s);
            }
            if (!work.empty()) return false;
        }
        InstMap<u8> in(f_);
        for (Block* x : body)
            for (Inst* i : x->insts) in[i] = 1;
        for (Block* x : f_.blocks) {
            if (mark[x]) continue;
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    if (in[o] && !(x == exit && i->op == Op::Phi)) return false;
        }
        for (Block* x : body)
            for (Inst* i : x->insts)
                if (i != t && contains(i->ops, cmp)) return false;
        int factor = n <= 2 * max_body_x4 ? base_unroll_factor : 2;
        Block* g = f_.new_block();
        pre->succs.replace(h, g);
        g->preds = {pre};
        Block* m = f_.new_block();
        auto gb = ib_.at_end(g);
        Inst* start = iv->ops[pre_idx];
        Inst* b1 = le ? (bound->is_const() ? ib_.entry_const(ty, bound->imm + 1)
                                           : gb.make(Op::Add, ty, {bound, ib_.entry_const(ty, 1)}))
                      : bound;
        Inst* b64 = ty == Ty::I64 ? b1 : gb.make(Op::SExt, Ty::I64, {b1});
        Inst* s64 = ty == Ty::I64 ? start : gb.make(Op::SExt, Ty::I64, {start});
        Inst* trip = gb.make(Op::Sub, Ty::I64, {b64, s64});
        Inst* enough =
            guard_trip_wrap(f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, factor)}), b64, s64);
        Inst* last = gb.make(Op::Sub, ty, {b1, ib_.entry_const(ty, factor - 1)});
        Vec<Inst*> hphis(h->insts.begin(), h->insts.begin() + (h->count_leading(Op::Phi)));
        ValueMap vm(usize(f_.next_id));
        Vec<Inst*> carried, copy0_phis;
        for (Inst* p : hphis) copy0_phis.push_back(f_.new_inst(Op::Phi, p->ty)), vm.set(p, copy0_phis.back());
        Block *first_h = nullptr, *prev_j = nullptr;
        for (int u = 0; u < factor; ++u) {
            BlockMap<Block*> bmap(f_.blocks.size() + 1);
            if (u > 0)
                for (usize k = 0; k < hphis.size(); ++k) vm.set(hphis[k], carried[k]);
            clone_region(f_, body, bmap, vm, h);
            for (Block* x : body)
                bmap[x]->cold = x->cold, bmap[x]->loop_depth = x->loop_depth, bmap[x]->count = x->count / factor;
            Block* nh = bmap[h];
            Block* nj = bmap[j];
            if (u == 0) {
                first_h = nh;
                for (usize k = 0; k < copy0_phis.size(); ++k) nh->insert_at(k, copy0_phis[k]);
                nh->preds = {g};
            } else {
                nh->preds = {prev_j};
                Inst* br = prev_j->insts.back();
                set_form(br, Op::Br, {});
                prev_j->succs = {nh};
            }
            carried.clear();
            for (Inst* p : hphis) carried.push_back(vm.get(p->ops[back]));
            prev_j = nj;
        }
        Inst* j_end = vm.get(next);
        Inst* br = prev_j->insts.back();
        Inst* more = ib_.before_terminator(prev_j).make(Op::Slt, Ty::I32, {j_end, last});
        set_operands(br, {more});
        prev_j->succs = {first_h, m};
        first_h->preds.push_back(prev_j);
        for (usize k = 0; k < hphis.size(); ++k) set_operands(copy0_phis[k], {hphis[k]->ops[pre_idx], carried[k]});
        gb.end(enough, first_h, h);
        ib_.at_end(m).end(ib_.at_end(m).make(cmp->op, Ty::I32, {j_end, bound}), h, exit);
        m->preds = {prev_j};
        h->preds.set(pre_idx, g);
        h->preds.push_back(m);
        for (usize k = 0; k < hphis.size(); ++k) add_operand(hphis[k], carried[k]);
        if (f_.profiled) {
            const u64 all = h->count;
            split_loop_count(f_, g, first_h, m, h, factor);
            for (Block* x : body)
                if (x != h && all) x->count = to_count(f64(x->count) * (f64(h->count) / f64(all)));
        }
        usize ei = pred_index(exit, j);
        exit->preds.push_back(m);
        for (Inst* phi : exit->phis()) add_operand(phi, vm.get(phi->ops[ei]));
        g->loop_depth = m->loop_depth = pre->loop_depth;
        return true;
    }

    bool try_counted(Block* b) {
        CountedLoop c;
        if (!counted_loop(b, c)) return false;
        Inst* t = b->terminator();
        Block* exit = c.exit;
        usize back = c.back_idx, pre_idx = c.pre_idx;
        usize exit_idx = pred_index(exit, b);
        Inst *cmp = c.cmp, *next = c.next, *bound = c.bound, *iv = c.iv;
        bool ne_exit = cmp->op == Op::Ne;
        if (next->ty != Ty::I64 && next->ty != Ty::I32) return false;
        const i64 step = c.step;
        bool counts_down_by_one = ne_exit && step == -1;
        if (ne_exit ? !counts_down_by_one && (next->ty != Ty::I64 || step < 1 || step > 4) : step != 1) return false;
        Ty iv_ty = next->ty;
        usize n = 0;
        Vec<Inst*> phis;
        for (Inst* i : b->insts) {
            if (i->op == Op::Phi) {
                phis.push_back(i);
                continue;
            }
            if (!unrollable(i)) return false;
            n += !(i->op == Op::Select && recurrent_select(i));
        }
        usize rotated = 0;
        for (Inst* p : phis) rotated += p->ops.size() == 2 && p->ops[back]->op == Op::Phi && p->ops[back]->block == b;
        if (arch_info.arch == Arch::A64) {
            auto local = [](const Inst* v) {
                const Inst* base = base_offset(v, false).base;
                return base->op == Op::Alloca ? base : nullptr;
            };
            for (const Inst* i : b->insts)
                if (i->op == Op::Store && i->ops[1]->op == Op::Load && i->ops[1]->block == b)
                    if (const Inst* x = local(i->ops[0])) rotated += x == local(i->ops[1]->ops[0]);
        }
        bool rotation = rotated >= 3 && n <= 2 * max_body + 3;
        if (n > max_body + 3 && !rotation) return false;
        auto outer_counter = [&](const Inst* s) {
            if (s->op == Op::Add && s->ops[1]->is_const()) s = s->ops[0];
            return s->op == Op::Phi && s->block != b && any_of(s->ops, [&](const Inst* o) {
                return o->op == Op::Add && o->ops[0] == s && o->ops[1]->is_const() && o->ops[1]->imm > 0;
            });
        };
        if (cmp->op == Op::Ult && !iv->ops[pre_idx]->is_const() && !outer_counter(iv->ops[pre_idx])) return false;
        Inst* count = bound->op == Op::ZExt || bound->op == Op::SExt ? bound->ops[0] : bound;
        if ((count->op == Op::Shr || count->op == Op::Sar) && count->ops[1]->is_const() && count->ops[1]->imm >= 4)
            return false;
        if (uses_.empty() || any_of(b->insts, [&](const Inst* i) { return usize(i->id) >= ord_.size(); }))
            snapshot();
        Vec<Inst*> users;
        for (Inst* i : b->insts) {
            for (Inst* u : uses_.of(i))
                if (u->block != b && (u->op == Op::Phi || !in_rpo_ || ord_[u->id] >= block_at_[at_])) users.push_back(u);
        }
        std::ranges::sort(users, {}, [&](const Inst* u) { return ord_[u->id]; });
        users.erase(std::unique(users.begin(), users.end()), users.end());
        for (; marked_ < f_.blocks.size(); ++marked_)
            for (Inst* i : f_.blocks[marked_]->insts)
                for (Inst* o : i->ops)
                    if (usize(o->id) < ord_.size()) appended_use_[o->id] = 1;
        if (any_of(b->insts, [&](const Inst* i) { return appended_use_[i->id]; }))
            for (usize xi = block_at_.size(); xi < f_.blocks.size(); ++xi)
                users.insert(users.end(), f_.blocks[xi]->insts.begin(), f_.blocks[xi]->insts.end());
        for (Inst* i : b->insts) mark_[i->id] = 1;
        Vec<Inst*> live_out;
        for (Inst* u : users)
            for (Inst* o : u->ops)
                if (usize(o->id) < mark_.size() && mark_[o->id]) {
                    if (mark_[o->id] == 1) mark_[o->id] = 2, live_out.push_back(o);
                    if (u->block != exit || u->op != Op::Phi) mark_[o->id] |= 4;
                }
        Vec<u8> other_use;
        for (Inst* x : live_out) other_use.push_back(mark_[x->id] & 4);
        for (Inst* i : b->insts) mark_[i->id] = 0;
        bool cmp_only_branch = !contains(live_out, cmp);
        for (Inst* i : b->insts)
            if (i != t)
                for (Inst* o : i->ops) cmp_only_branch &= o != cmp;

        Block* g = f_.new_block();
        Block* v = f_.new_block();
        Block* m = f_.new_block();
        auto gb = ib_.at_end(g);
        auto vb = ib_.at_end(v);
        auto mb = ib_.at_end(m);
        enter_guard(c, g);
        Inst* start = iv->ops[pre_idx];
        bool uns = cmp->op == Op::Ult;
        Inst* b64 = iv_ty == Ty::I64 || uns || counts_down_by_one ? bound : gb.make(Op::SExt, Ty::I64, {bound});
        Inst* s64 = iv_ty == Ty::I64 || uns || counts_down_by_one ? start : gb.make(Op::SExt, Ty::I64, {start});
        Inst* trip = counts_down_by_one ? gb.make(Op::Sub, iv_ty, {start, bound})
                          : gb.make(Op::Sub, uns ? iv_ty : Ty::I64, {b64, s64});
        int factor = n <= max_body_x8 ? 2 * base_unroll_factor : n <= max_body_x4 || rotation ? base_unroll_factor : 2;
        Inst* enough;
        if (counts_down_by_one) {
            enough = gb.make(Op::Uge, Ty::I32, {trip, ib_.entry_const(iv_ty, factor)});
        } else if (ne_exit) {
            enough = guard_walk_trip(f_, g, trip, step, factor);
            enough = gb.make(Op::And, Ty::I32, {enough, gb.make(Op::Slt, Ty::I32, {start, bound})});
        } else if (uns) {
            enough = gb.make(Op::Uge, Ty::I32, {trip, ib_.entry_const(iv_ty, factor)});
            if (!start->is_const(0) && !entered_below(g, start, bound, true))
                enough = gb.make(Op::And, Ty::I32, {enough, gb.make(Op::Ult, Ty::I32, {start, bound})});
        } else {
            enough =
                guard_trip_wrap(f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, factor)}), b64, s64);
        }
        Inst* last = counts_down_by_one ? nullptr : gb.make(Op::Sub, iv_ty, {bound, ib_.entry_const(iv_ty, (factor - 1) * step)});
        Vec<Inst*> vphis;
        for (Inst* p : phis) vphis.push_back(ib_.at_end(v).make(Op::Phi, p->ty));
        ValueMap& map = map_;
        auto get = [&](Inst* x) { return map.get(x); };
        auto set = [&](Inst* x, Inst* y) { map.set(x, y); };
        for (usize k = 0; k < phis.size(); ++k) set(phis[k], vphis[k]);
        for (int u = 0; u < factor; ++u) {
            if (u > 0) {
                Vec<Inst*> carried;
                for (Inst* p : phis) carried.push_back(get(p->ops[back]));
                for (usize k = 0; k < phis.size(); ++k) set(phis[k], carried[k]);
            }
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi || i == t || (i == cmp && cmp_only_branch)) continue;
                clone_mapped(f_, i, v, map);
            }
        }
        Vec<Inst*> carried;
        for (Inst* p : phis) carried.push_back(get(p->ops[back]));
        for (usize k = 0; k < phis.size(); ++k) set_operands(vphis[k], {phis[k]->ops[pre_idx], carried[k]});
        Inst* j_end = carried[find(phis, iv) - phis.begin()];
        Vec<Inst*> final_val;
        for (Inst* x : live_out) final_val.push_back(get(x));
        for (Inst* i : b->insts) map.set(i, nullptr);
        Inst* more = counts_down_by_one ? vb.make(Op::Uge, Ty::I32,
                                    {vb.make(Op::Sub, iv_ty, {j_end, bound}), ib_.entry_const(iv_ty, factor)})
                          : vb.make(uns ? Op::Ult : Op::Slt, Ty::I32, {j_end, last});
        v->preds.clear();
        gb.branch(enough, v, b);
        b->preds.pop_back();
        vb.branch(more, v, m);
        Inst* rest = mb.make(ne_exit ? Op::Ne : uns ? Op::Ult : Op::Slt, Ty::I32, {j_end, bound});
        mb.branch(rest, b, exit);
        b->preds.set(pre_idx, g);
        m->succs = {b, exit};
        b->preds.set(b->preds.size() - 1, m);
        split_loop_count(f_, g, v, m, b, factor);
        for (usize k = 0; k < phis.size(); ++k) add_operand(phis[k], carried[k]);
        for (Inst* phi : exit->phis()) {
            Inst* x = phi->ops[exit_idx];
            auto it = find(live_out, x);
            add_operand(phi, it == live_out.end() ? x : final_val[it - live_out.begin()]);
        }
        Vec<Inst*> merges;
        Vec<Inst*> repl;
        for (usize k = 0; k < live_out.size(); ++k) {
            Inst* x = live_out[k];
            if (!other_use[k]) continue;
            Inst* phi = f_.new_inst(Op::Phi, x->ty);
            phi->block = exit;
            phi->ops.resize(exit->preds.size());
            for (usize p = 0; p < exit->preds.size(); ++p) phi->ops[p] = exit->preds[p] == m ? final_val[k] : x;
            repl.push_back(x);
            merges.push_back(phi);
        }
        if (!merges.empty())
            for (Inst* u : users)
                if (u->block != exit || u->op != Op::Phi)
                    for (usize k = 0; k < u->ops.size(); ++k)
                        if (auto r = find(repl, u->ops[k]); r != repl.end())
                            set_operand(u, k, merges[r - repl.begin()]);
        for (Inst* phi : merges) exit->insert_at(0, phi);
        return true;
    }
};

class FullUnroller {
   public:
    FullUnroller(Function& f, bool in_nest, i64 local_cap = 0, i64 nested_cap = 0)
        : f_(f), in_nest_(in_nest), local_cap_(local_cap), nested_cap_(nested_cap) {}

    int run() {
        compute_rpo(f_);
        compute_dominators(f_);
        if (nested_cap_) compute_loop_depth(f_);
        for (Block* h : Vec<Block*>(f_.blocks))
            if (int r = try_loop(h)) return r;
        return 0;
    }

    static bool local_addr(const Inst* a, int depth = 0) {
        if (a->op == Op::Alloca) return a->block && a->imm <= 64;
        return depth < 3 && a->op == Op::Add && a->ops[1]->is_const() && local_addr(a->ops[0], depth + 1);
    }
    static bool indexes_local(const Vec<Block*>& body) {
        for (Block* x : body)
            for (Inst* i : x->insts) {
                if ((i->op != Op::Load && i->op != Op::Store) || i->ops.empty()) continue;
                Inst* a = i->ops[0];
#if FTLC_CUDA
                if (machine.many_registers && a->op == Op::Add && !a->ops[1]->is_const() && local_addr(a->ops[0])) return true;
#endif
                if (a->op != Op::Phi && a->op != Op::Select) continue;
                bool all = true;
                for (usize k = a->op == Op::Select ? 1 : 0; all && k < a->ops.size(); ++k) all = local_addr(a->ops[k]);
                if (all) return true;
            }
        return false;
    }

   private:
    Function& f_;
    bool in_nest_;
    i64 local_cap_;
    i64 nested_cap_;

    static constexpr i64 max_trip = 16;
    static constexpr i64 max_budget_trip = 32;
    static constexpr usize max_kept_insts = 200;
    static constexpr usize max_shift_insts = 256;
    static constexpr usize max_inner_insts = 256;
    static constexpr usize max_nest_insts = 640;
    static constexpr usize max_raw_insts = 800;
    static constexpr usize max_asked_insts = 4096;
    static constexpr usize max_side_exit_insts = 96;
#if FTLC_CUDA
    static constexpr usize max_device_side_exit_insts = 640;
#endif

    struct Counted {
        Block *latch = nullptr, *pre = nullptr, *exit = nullptr;
        Inst* iv = nullptr;
        usize pre_idx = 0;
        i64 bound = 0, step = 0;
        i64 asked = 0;
        i64 offset = 0;
        bool is_unsigned = false;
        bool down = false;
        bool head_test = false;
        bool side_exits = false;
        bool at_most = false;
        bool by_size = false;
        i64 walk = 0;
        i64 fixed = 0;
        Vec<Block*> body;
        Vec<u8> in;

        i64 trip(i64 start) const {
            if (fixed) return fixed;
            if (walk) return walk / step <= max(max_trip, asked) ? walk / step : 0;
            if (is_unsigned && (start < 0 || bound < 0)) return 0;
            if (head_test) {
                for (i64 u = 0; u <= max(max_trip, asked); ++u) {
                    __int128 iv = __int128(start) + __int128(u) * step, v = iv + offset;
                    if (iv < INT32_MIN || iv > INT32_MAX || v < INT32_MIN || v > INT32_MAX || (is_unsigned && v < 0))
                        return 0;
                    if (down ? v <= bound : v >= bound) return u + 1;
                }
                return 0;
            }
            __int128 d = down ? __int128(start) - bound : __int128(bound) - start, s = down ? -__int128(step) : step;
            __int128 n = d > 0 ? (d + s - 1) / s : 0;
            n = max<__int128>(n, 1);
            __int128 top = iv->ty == Ty::I32 ? INT32_MAX : INT64_MAX, low = is_unsigned ? 0 : -top - 1;
            __int128 first = __int128(start) + step + offset, last = __int128(start) + n * step;
            if (last > top || last < low || first > top || first < low || last + offset > top || last + offset < low)
                return 0;
            return n <= max(max_budget_trip, asked) ? i64(n) : 0;
        }
    };

    struct SideExits {
        Vec<Block*> exits;
        Vec<Inst*> wanted;
        Vec<usize> slot;
        Vec<Inst*> vals;
        struct Use {
            Inst* user;
            usize op, exit;
        };
        Vec<Use> uses;

        void want(Inst* v) {
            if (usize(v->id) >= slot.size()) slot.resize(usize(v->id) + 1, 0);
            if (!slot[v->id]) wanted.push_back(v), slot[v->id] = wanted.size();
        }

        bool analyze(Function& f, const Counted& c) {
            for (Block* x : c.body)
                for (Block* s : x->succs)
                    if (!c.in[s->id] && !contains(exits, s)) exits.push_back(s);
            InstMap<u8> in_body(f);
            for (Block* x : c.body)
                for (Inst* i : x->insts) in_body[i] = 1;
            for (Block* e : exits)
                for (usize k = 0; k < e->preds.size(); ++k) {
                    if (!c.in[e->preds[k]->id]) continue;
                    for (usize j = k + 1; j < e->preds.size(); ++j)
                        if (e->preds[j] == e->preds[k]) return false;
                    for (Inst* phi : e->phis()) want(phi->ops[k]);
                }
            i32 hr = c.body[0]->rpo;
            for (Block* x : c.body) hr = std::min(hr, x->rpo);
            for (Block* y : f.blocks) {
                if (c.in[y->id] || y->rpo < 0) continue;
                bool is_exit = contains(exits, y);
                for (Inst* i : y->insts)
                    for (usize k = 0; k < i->ops.size() && (y->rpo >= hr || i->op == Op::Phi); ++k) {
                        Inst* o = i->ops[k];
                        if (!in_body.has(o) || !in_body[o]) continue;
                        Block* ub = y;
                        if (i->op == Op::Phi) {
                            if (is_exit) {
                                if (c.in[y->preds[k]->id]) continue;
                                return false;
                            }
                            ub = y->preds[k];
                        }
                        usize e = 0;
                        while (e < exits.size() && !dominates(exits[e], ub)) ++e;
                        if (e == exits.size()) return false;
                        for (Block* p : exits[e]->preds)
                            if (!c.in[p->id] || !dominates(o->block, p)) return false;
                        want(o);
                        uses.push_back({i, k, e});
                    }
            }
            return true;
        }

        static bool const_value(const Inst* v, i64& out, int depth = 0) {
            if (v->is_const()) return out = v->imm, true;
            i64 a = 0, b = 0;
            if (depth > 4 || v->ty != Ty::I64 || v->ops.empty() || !const_value(v->ops[0], a, depth + 1)) return false;
            if (v->op == Op::SExt) return out = i32(a), true;
            if (v->op == Op::ZExt) return out = u32(a), true;
            if (v->ops.size() != 2 || !const_value(v->ops[1], b, depth + 1)) return false;
            u64 ua = u64(a), ub = u64(b);
            switch (v->op) {
                case Op::Add: return out = i64(ua + ub), true;
                case Op::Sub: return out = i64(ua - ub), true;
                case Op::Mul: return out = i64(ua * ub), true;
                case Op::Shl: return b >= 0 && b < 64 && (out = i64(ua << b), true);
                default: return false;
            }
        }
        static void split_base(Function& f, Block* x, Inst* phi) {
            if (phi->ty != Ty::I64 || phi->ops.size() < 2) return;
            Inst* base = nullptr;
            Vec<i64> offs;
            for (Inst* o : phi->ops) {
                i64 c = 0;
                Inst* b = o->op == Op::Add && const_value(o->ops[1], c) ? o->ops[0] : o;
                if (base && b != base) return;
                base = b;
                offs.push_back(o == b ? 0 : c);
            }
            if (base->op != Op::GlobalAddr && base->op != Op::Arg) return;
            IRBuilder ib(f);
            Inst* pc = f.new_inst(Op::Phi, Ty::I64);
            for (i64 c : offs) pc->ops.push_back(ib.entry_const(Ty::I64, c));
            x->erase_at(usize(find(x->insts, phi) - x->insts.begin()));
            x->insert_at(0, pc);
            usize k = x->count_leading(Op::Phi);
            phi->set_op(Op::Add);
            set_operands(phi, {base, pc});
            x->insert_at(k, phi);
        }

        void rewrite(Function& f, const Counted& c, const Vec<Vec<Block*>>& bmaps) {
            usize nw = wanted.size(), last = bmaps.size() - 1, outside = ~usize(0);
            auto val = [&](usize u, Inst* v) { return vals[u * nw + slot[v->id] - 1]; };
            Vec<Pair<Inst*, Inst*>> made;
            for (usize e = 0; e < exits.size(); ++e) {
                Block* x = exits[e];
                BlockList preds;
                Vec<Pair<usize, usize>> src;
                for (usize k = 0; k < x->preds.size(); ++k) {
                    Block* p = x->preds[k];
                    if (!c.in[p->id]) preds.push_back(p), src.push_back({k, outside});
                    else if (p == c.latch && !c.at_most) preds.push_back(bmaps[last][p->id]), src.push_back({k, last});
                    else
                        for (usize u = 0; u < bmaps.size(); ++u) preds.push_back(bmaps[u][p->id]), src.push_back({k, u});
                }
                Vec<Inst*> phis;
                for (Inst* phi : x->phis()) {
                    OpList ops;
                    for (auto [k, u] : src) ops.push_back(u == outside ? phi->ops[k] : val(u, phi->ops[k]));
                    set_operands(phi, ops);
                    phis.push_back(phi);
                }
                made.clear();
                for (const Use& use : uses) {
                    if (use.exit != e) continue;
                    Inst* v = use.user->ops[use.op];
                    Inst* phi = nullptr;
                    for (auto [mv, mp] : made)
                        if (mv == v) phi = mp;
                    if (!phi) {
                        phi = f.new_inst(Op::Phi, v->ty);
                        for (auto [k, u] : src) add_operand(phi, val(u, v));
                        x->insert_at(0, phi);
                        made.push_back({v, phi});
                    }
                    set_operand(use.user, use.op, phi);
                }
                for (auto [mv, mp] : made) phis.push_back(mp);
                for (Inst* phi : phis) split_base(f, x, phi);
                x->preds = preds;
            }
        }
    };

    static bool max_bound(const Inst* v, i64& m, int depth = 0) {
        i64 sum = 0;
        for (const Inst* x = v; sum > -(i64(1) << 30) && sum < (i64(1) << 30); x = x->ops[0]) {
            if (x->is_const()) return m = x->imm + sum, x->ty != Ty::I32 || (m >= INT32_MIN && m <= INT32_MAX);
            if (x->op != Op::Add || !x->ops[1]->is_const()) break;
            sum += x->ops[1]->imm;
        }
        if (v->op == Op::Select && depth <= 1) {
            m = INT64_MIN;
            for (usize k = 1; k < 3; ++k) {
                i64 x = 0;
                if (!max_bound(v->ops[k], x, depth + 1) && !below(v->ops[0], v->ops[k], k == 1, x)) return false;
                m = max(m, x);
            }
            return true;
        }
        if (v->op != Op::Phi || depth > 1 || !v->block || v->ops.size() != v->block->preds.size()) return false;
        m = INT64_MIN;
        for (usize k = 0; k < v->ops.size(); ++k) {
            i64 x = 0;
            if (!max_bound(v->ops[k], x, depth + 1) && !guarded_below(v->block->preds[k], v->ops[k], x)) return false;
            m = max(m, x);
        }
        return true;
    }
    static u64 bound_umax(const Inst* v, int depth = 0) {
        u64 all = v->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
        if (depth < 4 && v->op == Op::Add && v->ops[1]->is_const() && v->ops[1]->imm >= 0) {
            u64 m = bound_umax(v->ops[0], depth + 1), k = u64(v->ops[1]->imm) & all;
            return m <= all - k ? m + k : all;
        }
        if (depth < 4 && v->op == Op::Select) {
            u64 a = bound_umax(v->ops[1], depth + 1), b = bound_umax(v->ops[2], depth + 1);
            const Inst* c = v->ops[0];
            bool min = c->ops.size() == 2
                && (((c->op == Op::Ult || c->op == Op::Ule) && c->ops[0] == v->ops[1] && c->ops[1] == v->ops[2])
                    || ((c->op == Op::Ugt || c->op == Op::Uge) && c->ops[0] == v->ops[2] && c->ops[1] == v->ops[1]));
            return min ? std::min(a, b) : max(a, b);
        }
        return known_umax(v);
    }
    static bool below(const Inst* c, const Inst* x, bool taken, i64& m) {
        if (c->ops.size() != 2 || c->ops[0] != x || !c->ops[1]->is_const()) return false;
        i64 k = c->ops[1]->imm;
        if (taken && c->op == Op::Slt && k > INT64_MIN) return m = k - 1, true;
        if (taken && c->op == Op::Sle) return m = k, true;
        if (!taken && c->op == Op::Sge && k > INT64_MIN) return m = k - 1, true;
        if (!taken && c->op == Op::Sgt) return m = k, true;
        return false;
    }
    static bool guarded_below(const Block* b, const Inst* x, i64& m) {
        return entry_decides(b, false, [&](const Inst* c, bool taken) { return below(c, x, taken, m) ? 1 : -1; });
    }

    static bool bound_cmp(const Inst* cmp, bool invert, Op& op, i64& k) {
        if (cmp->ops.size() != 2 || !cmp->ops[1]->is_const() || !is_int_compare(cmp->op)) return false;
        op = invert ? inverted_compare(cmp->op) : cmp->op, k = cmp->ops[1]->imm;
        bool is_unsigned = op == Op::Ult || op == Op::Ule || op == Op::Ugt || op == Op::Uge;
        bool adjust = op == Op::Sle || op == Op::Ule || op == Op::Sge || op == Op::Uge;
        if (adjust && (k < (is_unsigned ? 0 : INT32_MIN + 1) || k >= INT32_MAX)) return false;
        switch (op) {
            case Op::Slt: case Op::Ult: case Op::Sgt: case Op::Ugt: return true;
            case Op::Sle: op = Op::Slt, ++k; return true;
            case Op::Ule: op = Op::Ult, ++k; return true;
            case Op::Sge: op = Op::Sgt, --k; return true;
            case Op::Uge: op = Op::Ugt, --k; return k >= 0;
            default: return false;
        }
    }
    static bool set_bound(Counted& c, Op op, i64 k) {
        c.bound = k;
        c.is_unsigned = op == Op::Ult || op == Op::Ugt;
        c.down = op == Op::Sgt || op == Op::Ugt;
        if (c.down != (c.step < 0)) return false;
        return !(c.is_unsigned && c.down && k < -c.step - 1);
    }

    static bool finish_body(Counted& c, Block* exiting, bool allow_side_exits) {
        for (usize k = 0; k < c.body.size(); ++k)
            for (Block* sx : c.body[k]->succs) {
                Inst* st = sx->terminator();
                if (sx == c.exit || c.in[sx->id] || !st || st->op != Op::Unreachable) continue;
                bool inside = true;
                for (Block* p : sx->preds) inside &= c.in[p->id] != 0;
                if (!inside) continue;
                c.in[sx->id] = 1;
                c.body.push_back(sx);
            }
        for (Block* x : c.body)
            for (Block* sx : x->succs)
                if (!c.in[sx->id] && x != exiting) {
                    if (!allow_side_exits) return false;
                    c.side_exits = true;
                }
        return true;
    }

    bool head_counted(Block* h, Counted& c) const {
        c = Counted{};
        Inst* t = h->terminator();
        if (!t || t->op != Op::CondBr || t->block != h || h->succs.size() != 2 || h->succs[0] == h->succs[1]) return false;
        for (Block* p : h->preds) (is_back_edge(h, p) ? c.latch : c.pre) = p;
        if (!c.latch || !c.pre || c.latch == h) return false;
        c.in.assign(f_.blocks.size() + 1, 0);
        loop_body(h, {c.latch}, c.body, c.in);
        bool on_true = c.in[h->succs[0]->id] != 0;
        if (on_true == (c.in[h->succs[1]->id] != 0)) return false;
        c.exit = h->succs[on_true ? 1 : 0];
        Op op{};
        i64 k = 0;
        Inst* cmp = t->ops[0];
        if (!bound_cmp(cmp, !on_true, op, k)) return false;
        Inst* x = cmp->ops[0];
        i64 off = 0;
        for (int d = 0; d < 4 && x->op != Op::Phi; ++d) {
            if (x->op == Op::Add && x->ops[1]->is_const() && x->ops[1]->imm > -(i64(1) << 30)
                && x->ops[1]->imm < (i64(1) << 30))
                off += x->ops[1]->imm, x = x->ops[0];
            else if (x->op == Op::SExt && x->ops[0]->ty == Ty::I32)
                x = x->ops[0];
            else
                return false;
        }
        if (x->op != Op::Phi || x->block != h) return false;
        c.pre_idx = h->preds[0] == c.pre ? 0 : 1;
        c.iv = x;
        Inst* next = x->ops[1 - c.pre_idx];
        if (next->op != Op::Add || next->ops[0] != c.iv || !next->ops[1]->is_const() || next->ops[1]->imm == 0
            || next->ops[1]->imm <= -(i64(1) << 30) || next->ops[1]->imm >= (i64(1) << 30))
            return false;
        c.step = next->ops[1]->imm;
        c.offset = off;
        if (!set_bound(c, op, k)) return false;
        c.head_test = c.at_most = c.side_exits = true;
        return finish_body(c, h, true);
    }

    bool counted(Block* h, Counted& c, bool allow_side_exits = false) const {
        if (h->preds.size() != 2) return false;
        if (latch_counted(h, c, allow_side_exits)) return true;
        return allow_side_exits && (head_counted(h, c) || rec_counted(h, c));
    }

#if !FTLC_CUDA
    static bool eval_at(const Inst* v, const Inst* iv, i64 at, i64& out, int depth = 0) {
        if (v == iv) return out = at, true;
        if (v->is_const()) return out = v->imm, true;
        i64 x = 0, y = 0;
        if (depth > 8 || v->ops.empty() || v->ops.size() > 2 || !eval_at(v->ops[0], iv, at, x, depth + 1)) return false;
        if (v->ops.size() == 1) {
            if (v->op != Op::SExt && v->op != Op::ZExt && v->op != Op::Trunc && v->op != Op::Neg && v->op != Op::Not)
                return false;
            return out = wrap_to(v->ty, fold_int_unary(v->op, x)), true;
        }
        if (!eval_at(v->ops[1], iv, at, y, depth + 1) || !fold_int_binary(v->op, x, y, v->ops[0]->ty == Ty::I64, out))
            return false;
        return out = wrap_to(v->ty, out), true;
    }
#endif
    static bool chain_of(const Inst* v, const Inst* iv, int depth = 0) {
        if (v == iv) return true;
        if (depth > 8 || v->ops.empty() || v->ops.size() > 2) return false;
        usize k = v->ops.size() == 2 && v->ops[0]->is_const();
        return (v->ops.size() == 1 || v->ops[1 - k]->is_const()) && chain_of(v->ops[k], iv, depth + 1);
    }
    bool rec_counted(Block* h, Counted& c) const {
        c = Counted{};
        for (Block* p : h->preds) (is_back_edge(h, p) ? c.latch : c.pre) = p;
        Inst* t = c.latch && c.pre ? c.latch->terminator() : nullptr;
        if (!t || t->op != Op::CondBr || t->block != c.latch || c.latch->succs[0] == c.latch->succs[1]) return false;
        bool stay = c.latch->succs[0] == h;
        if (!stay && c.latch->succs[1] != h) return false;
        c.exit = c.latch->succs[stay ? 1 : 0];
        c.pre_idx = h->preds[0] == c.pre ? 0 : 1;
        i64 v = 0, k = 0;
        for (Inst* p : h->phis())
            if (!c.iv && p->ops[c.pre_idx]->is_const() && eval_at(t->ops[0], p, p->ops[c.pre_idx]->imm, k)) c.iv = p;
        if (!c.iv || !chain_of(c.iv->ops[1 - c.pre_idx], c.iv)) return false;
        v = c.iv->ops[c.pre_idx]->imm;
        for (i64 n = 1; n <= max_budget_trip && !c.fixed; ++n) {
            if (!eval_at(t->ops[0], c.iv, v, k)) return false;
            if ((k != 0) != stay) c.fixed = n;
            else if (!eval_at(c.iv->ops[1 - c.pre_idx], c.iv, v, v)) return false;
        }
        c.in.assign(f_.blocks.size() + 1, 0);
        loop_body(h, {c.latch}, c.body, c.in);
        return c.fixed > 1 && !c.in[c.exit->id] && finish_body(c, c.latch, false);
    }

    bool latch_counted(Block* h, Counted& c, bool allow_side_exits) const {
        auto latch_test = [h](Block* p) {
            Inst* t = p->terminator();
            return t && t->op == Op::CondBr && t->block == p && (p->succs[0] == h || p->succs[1] == h);
        };
        if (none_of(h->preds, latch_test)) return false;
        for (Block* p : h->preds) (is_back_edge(h, p) ? c.latch : c.pre) = p;
        if (!c.latch || !c.pre) return false;
        Inst* t = c.latch->terminator();
        if (t->op != Op::CondBr || t->block != c.latch || c.latch->succs[0] == c.latch->succs[1]) return false;
        bool exits_on_true = c.latch->succs[1] == h;
        c.exit = c.latch->succs[exits_on_true ? 0 : 1];
        c.asked = i32(t->imm);
        Inst* cmp = t->ops[0];
#if FTLC_CUDA
        auto const_bound = [&](const Inst* x) {
            const bool ends = exits_on_true ? x->op == Op::Sge || x->op == Op::Uge
                                            : x->op == Op::Slt || x->op == Op::Ult;
            return ends && x->ops[1]->is_const();
#else
        auto const_bound = [](const Inst* x) {
            return (x->op == Op::Slt || x->op == Op::Ult) && x->ops[1]->is_const();
#endif
        };
#if FTLC_CUDA
        if (cmp->op == (exits_on_true ? Op::Or : Op::And) && allow_side_exits) {
#else
        if (cmp->op == Op::And && allow_side_exits && !exits_on_true) {
#endif
            Inst* a = const_bound(cmp->ops[0]) ? cmp->ops[0] : const_bound(cmp->ops[1]) ? cmp->ops[1] : nullptr;
            if (!a) return false;
            cmp = a;
            c.at_most = c.side_exits = true;
        }
        Inst* next = cmp->ops[0];
        Inst* walk_begin = nullptr;
        i64 walk_w = 0;
        Inst* var_bound = nullptr;
        i64 var_max = 0;
        bool by_size = false;
        Op bop = cmp->op;
        i64 bk = 0;
        int ne = 0;
        i64 ne_k = 0;
        if (exits_on_true) {
            if (!bound_cmp(cmp, true, bop, bk)) return false;
        } else if (cmp->op == Op::Ne && cmp->ops[1]->is_const() && cmp->ops[0]->op == Op::Phi && cmp->ops[0]->block == h
            && cmp->ops[0]->ops.size() == 2) {
            ne = 2, ne_k = cmp->ops[1]->imm;
            next = cmp->ops[0]->ops[h->preds[0] == c.pre ? 1 : 0];
        } else if (cmp->op == Op::Ne && cmp->ops[1]->is_const() && cmp->ops[0]->op == Op::Add) {
            ne = 1, ne_k = cmp->ops[1]->imm;
        } else if (cmp->op == Op::Ne && allow_side_exits) {
            auto offset = [](const Inst* x) { return x->op == Op::Add && x->ops[1]->is_const(); };
            for (usize k = 0; k < 2 && !walk_begin; ++k)
                if (offset(cmp->ops[k]) && offset(cmp->ops[1 - k]))
                    next = cmp->ops[k], walk_begin = cmp->ops[1 - k]->ops[0], walk_w = cmp->ops[1 - k]->ops[1]->imm;
            if (!walk_begin) return false;
        } else if (cmp->op == Op::Slt && allow_side_exits && cmp->ops[1]->op == Op::Add
                   && cmp->ops[1]->ops[1]->is_const() && cmp->ops[0]->op == Op::Add
                   && cmp->ops[0]->nsw && cmp->ops[1]->nsw
                   && cmp->ops[0]->ops[1]->is_const() && cmp->ops[0]->ops[1]->imm > 0
                   && cmp->ops[0]->ops[0]->op == Op::Phi && cmp->ops[0]->ops[0]->block == h
                   && cmp->ops[0]->ops[0]->ops[h->preds[0] == c.pre ? 0 : 1] == cmp->ops[1]->ops[0]) {
            next = cmp->ops[0], walk_begin = cmp->ops[1]->ops[0];
            walk_w = cmp->ops[1]->ops[1]->imm + next->ops[1]->imm - 1;
        } else if (cmp->op == Op::Slt && allow_side_exits && !cmp->ops[1]->is_const()) {
            if (max_bound(cmp->ops[1], var_max)) var_bound = cmp->ops[1];
            else if (twin_counter(h, cmp->ops[1])) by_size = true;
            else return false;
            c.at_most = c.side_exits = true;
        } else if (cmp->op == Op::Ult && allow_side_exits && !cmp->ops[1]->is_const()
                   && bound_umax(cmp->ops[1]) <= u64(max_trip)) {
            var_bound = cmp->ops[1], var_max = i64(bound_umax(cmp->ops[1]));
            c.at_most = c.side_exits = c.is_unsigned = true;
        } else if (c.at_most ? !const_bound(cmp) : !bound_cmp(cmp, false, bop, bk))
            return false;
        if (next->op != Op::Add || !next->ops[1]->is_const() || next->ops[1]->imm == 0) return false;
        if (next->ops[1]->imm < 0 && (walk_begin || var_bound || c.at_most || by_size)) return false;
        c.iv = next->ops[0];
        if (c.iv->op != Op::Phi || c.iv->block != h) return false;
        if (ne == 2 && c.iv != cmp->ops[0]) return false;
        c.pre_idx = h->preds[0] == c.pre ? 0 : 1;
        c.step = next->ops[1]->imm;
        i64 shift = 0;
        if (Inst* bv = c.iv->ops[1 - c.pre_idx]; bv != next) {
            if (walk_begin || var_bound || c.at_most || bv->op != Op::Add || bv->ops[0] != c.iv
                || !bv->ops[1]->is_const() || bv->ops[1]->imm == 0 || (bv->ops[1]->imm < 0) != (c.step < 0))
                return false;
            shift = c.step - bv->ops[1]->imm, c.step = bv->ops[1]->imm;
            if (shift < -(i64(1) << 20) || shift > (i64(1) << 20)) return false;
        }
        if (ne) {
            if (shift) return false;
            const Inst* s0 = c.iv->ops[c.pre_idx];
            if ((c.step != 1 && c.step != -1) || !s0->is_const() || ne_k < INT32_MIN + 1 || ne_k > INT32_MAX - 1)
                return false;
            bk = ne == 2 ? ne_k + c.step : ne_k;
            i64 first = s0->imm + c.step;
            if (c.step > 0 ? first > bk : first < bk) return false;
            bop = c.step > 0 ? Op::Slt : Op::Sgt;
        }
        if (walk_begin) {
            c.walk = walk_w;
            if (c.iv->ops[c.pre_idx] != walk_begin || c.walk <= 0 || c.walk % c.step) return false;
        } else if (var_bound)
            c.bound = var_max;
        else if (c.at_most)
#if FTLC_CUDA
            c.bound = cmp->ops[1]->imm, c.is_unsigned = cmp->op == Op::Ult || cmp->op == Op::Uge;
#else
            c.bound = cmp->ops[1]->imm, c.is_unsigned = cmp->op == Op::Ult;
#endif
        else if (!set_bound(c, bop, bk)
                 || (shift && c.is_unsigned && (c.bound - shift < 0 || (c.down && shift < 0))))
            return false;
        c.bound -= shift, c.offset = shift;
        c.in.assign(f_.blocks.size() + 1, 0);
        loop_body(h, {c.latch}, c.body, c.in);
        if (var_bound && (!var_bound->block || c.in[var_bound->block->id])) return false;
        if (c.in[c.exit->id]) return false;
        if (by_size && !size_bound(c)) return false;
        c.by_size = by_size;
        return finish_body(c, c.latch, allow_side_exits);
    }

    static bool twin_counter(const Block* h, const Inst* v) {
        const Inst* p = v->op == Op::Add && v->ops[1]->is_const() ? v->ops[0] : v;
        if (p->op != Op::Phi || p->block != h || p->ops.size() != 2) return false;
        for (const Inst* o : p->ops)
            if (o->op == Op::Add && o->ops[0] == p && o->ops[1]->is_const()) return true;
        return false;
    }
    static bool affine(const Inst* v, const Inst* iv, i64& coef, i64& cst, const Inst*& base, int depth = 0) {
        if (v == iv) return coef = 1, cst = 0, true;
        if (v->is_const()) return coef = 0, cst = v->imm, true;
        if (v->op == Op::Alloca && v->block) {
            if (base) return false;
            base = v;
            return coef = 0, cst = 0, true;
        }
        if (depth > 6 || v->ops.empty() || (v->ty == Ty::I32 && !v->nsw)) return false;
        i64 c0 = 0, k0 = 0, c1 = 0, k1 = 0;
        if (v->op == Op::SExt) return affine(v->ops[0], iv, coef, cst, base, depth + 1);
        if (v->ops.size() != 2 || !affine(v->ops[0], iv, c0, k0, base, depth + 1)) return false;
        const Inst* b1 = base;
        bool r = affine(v->ops[1], iv, c1, k1, base, depth + 1);
        if (!r || (v->op != Op::Add && base != b1)) return false;
        auto small = [](i64 x) { return x > -(i64(1) << 31) && x < (i64(1) << 31); };
        if (!small(c0) || !small(k0) || !small(c1) || !small(k1)) return false;
        switch (v->op) {
            case Op::Add: return coef = c0 + c1, cst = k0 + k1, true;
            case Op::Sub: return coef = c0 - c1, cst = k0 - k1, true;
            case Op::Mul:
                if (c0 && c1) return false;
                return c1 == 0 ? (coef = c0 * k1, cst = k0 * k1, true) : (coef = c1 * k0, cst = k1 * k0, true);
            case Op::Shl:
                if (c1 || k1 < 0 || k1 > 16) return false;
                return coef = c0 << k1, cst = k0 << k1, true;
            default: return false;
        }
    }
    bool size_bound(Counted& c) const {
        const Inst* s0 = c.iv->ops[c.pre_idx];
        if (!s0->is_const() || s0->imm < -(i64(1) << 30) || s0->imm > (i64(1) << 30) || c.step <= 0
            || c.step > (i64(1) << 20))
            return false;
        for (Block* x : c.body)
            for (Block* sx : x->succs)
                if (!c.in[sx->id] && x != c.latch) return false;
        for (Block* x : c.body)
            for (Inst* i : x->insts)
                if (i->op == Op::Call || i->op == Op::Syscall) return false;
        i64 most = 0;
        for (Block* x : c.body) {
            if (!dominates(x, c.latch)) continue;
            for (Inst* i : x->insts) {
                if ((i->op != Op::Load && i->op != Op::Store) || i->ops.empty() || !ty_size(i->mem)) continue;
                i64 coef = 0, cst = 0;
                const Inst* base = nullptr;
                if (!affine(i->ops[0], c.iv, coef, cst, base) || !base || !coef) continue;
                i64 n = 0, size = base->imm, width = i64(ty_size(i->mem));
                if (size <= 0) continue;
                for (; n <= max_trip; ++n) {
                    i64 at = coef * (s0->imm + n * c.step) + cst;
                    if (!within(at, width, 0, size)) break;
                }
                if (n == 0) return false;
                if (n <= max_trip && (!most || n < most)) most = n;
            }
        }
        c.bound = s0->imm + most * c.step;
        return most != 0;
    }

    static bool above_min(const Inst* v, int depth = 0) {
        if (v->is_const()) return v->imm >= -(i64(1) << 30);
        if (depth > 5) return false;
        if (v->op == Op::Add && v->ops[1]->is_const() && v->ops[1]->imm > -64 && v->ops[1]->imm < 64)
            return above_min(v->ops[0], depth + 1);
        if ((v->op != Op::Select && v->op != Op::Phi) || depth > 1) return false;
        for (usize k = v->op == Op::Select ? 1 : 0; k < v->ops.size(); ++k)
            if (!above_min(v->ops[k], depth + 1)) return false;
        return true;
    }

    bool skip_entry(const Counted& c, i64& top) const {
        if (!c.down || c.step != -1 || c.at_most || c.head_test || c.is_unsigned || in_nest_ || local_cap_
            || nested_cap_)
            return false;
        const Inst* s = c.iv->ops[c.pre_idx];
        const Inst* x = s;
        i64 k = 0, lo = 0;
        if (s->op == Op::Add && s->ops[1]->is_const() && s->ops[1]->imm > -64 && s->ops[1]->imm < 64)
            k = s->ops[1]->imm, x = s->ops[0];
        if (!max_bound(x, top)) return false;
        top += k;
        bool no_wrap = k >= 0 || s->nsw || above_min(x);
        if (top - c.bound > 8 || top <= c.bound || !((no_wrap && entered_above(c.pre, c.iv->block, s, 0, lo))
            || (x != s && entered_above(c.pre, c.iv->block, x, k, lo))) || lo <= c.bound)
            return false;
        for (Block* b : c.body)
            for (Inst* i : b->insts) {
                i64 coef = 0, cst = 0;
                const Inst* base = nullptr;
                if ((i->op == Op::Load || i->op == Op::Store) && affine(i->ops[0], c.iv, coef, cst, base) && base && coef)
                    return true;
            }
        return false;
    }
    static bool entered_above(const Block* pre, const Block* h, const Inst* v, i64 k, i64& lo) {
        return chain_decides(pre, h, false, [&](const Inst* cmp, bool taken) -> int {
            if (cmp->ops.size() != 2 || cmp->ops[0] != v || !cmp->ops[1]->is_const()) return -1;
            i64 kc = cmp->ops[1]->imm;
            if ((taken && cmp->op == Op::Sgt) || (!taken && cmp->op == Op::Sle)) return lo = kc + 1 + k, kc < INT32_MAX;
            if ((taken && cmp->op == Op::Sge) || (!taken && cmp->op == Op::Slt)) return lo = kc + k, 1;
            return -1;
        });
    }

    static bool value_at(const Inst* v, const Inst* iv, i64 at, i64& out, int depth = 0) {
        if (v == iv) return out = at, true;
        if (v->is_const()) return out = v->imm, true;
        i64 a = 0, b = 0;
        if (depth > 4 || (v->op != Op::Add && v->op != Op::Sub) || !value_at(v->ops[0], iv, at, a, depth + 1)
            || !value_at(v->ops[1], iv, at, b, depth + 1))
            return false;
        out = v->op == Op::Add ? a + b : a - b;
        return out >= 0 && out <= INT32_MAX;
    }

    int try_loop(Block* h) {
        if (h->preds.size() != 2) return 0;
        if (h->preds[0]->rpo < h->rpo && h->preds[1]->rpo < h->rpo) return 0;
        Counted c;
        if (nested_cap_ && h->loop_depth < 2) return 0;
#if FTLC_CUDA
        if (!counted(h, c, !in_nest_ && !nested_cap_ && (!local_cap_ || machine.many_registers))) return 0;
#else
        if (!counted(h, c, !in_nest_ && !local_cap_ && !nested_cap_)) return 0;
#endif
        i64 top = 0;
        bool skip = !c.walk && !c.iv->ops[c.pre_idx]->is_const();
        if (skip && !skip_entry(c, top)) return 0;
        Block *latch = c.latch, *exit = c.exit;
        Inst* iv = c.iv;
        Vec<Block*>& body = c.body;
        Vec<u8>& in = c.in;
        usize pre_idx = c.pre_idx, back_idx = 1 - pre_idx;
        i64 start = c.walk ? 0 : skip ? top : iv->ops[pre_idx]->imm;
        i64 trip = c.trip(start);
        if (!trip) return 0;
        if (local_cap_ && (trip > local_cap_ || !indexes_local(body))) return 0;
        if (nested_cap_) {
            bool one_block = false;
            for (Block* s : exit->succs) one_block |= s == c.pre || (c.pre->preds.size() == 1 && c.pre->preds[0] == s);
            if (trip > nested_cap_) return 0;
            if (target_has_vec128_int && trip >= 8 && body.size() == 1 && !skip && !c.walk
                && vectorize_byte_row(f_, h))
                return 1;
            if (trip > 8 && !one_block) return 0;
            auto field = [&](const Inst* t) {
                return t->op == Op::Add && ((t->ops[1] == iv && t->ops[0]->op == Op::Shl) || (t->ops[0] == iv && t->ops[1]->op == Op::Shl))
                    && t->ops[t->ops[0] == iv]->ops[1]->is_const() && t->ops[t->ops[0] == iv]->ops[1]->imm == 2;
            };
            for (Block* x : body)
                for (Inst* i : x->insts)
                    if ((i->op == Op::Store && !(trip <= 4 && i->mem == Ty::I8 && i->ops[0]->op == Op::Add
                                                 && (field(i->ops[0]->ops[0]) || field(i->ops[0]->ops[1]))))
                        || i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy || i->op == Op::VMem)
                        return 0;
        }
        sort(body, [](Block* a, Block* b) { return a->rpo < b->rpo; });
        InstMap<u8> const_per_copy(f_);
        const_per_copy[iv] = !c.walk;
        for (Inst* p : h->phis()) {
            Inst* nx = p->ops[back_idx];
            if (p->ops[pre_idx]->is_const() && nx->op == Op::Add && nx->ops[0] == p && nx->ops[1]->is_const())
                const_per_copy[p] = 1;
        }
        BlockMap<usize> copies(f_.blocks.size() + 1, usize(trip));
        struct Inner {
            Vec<Block*> body;
            i64 max_trip;
        };
        Vec<Inner> inner;
        bool kept_inner = false;
        auto keep_inner = [&] {
            if (trip > 4 || in_nest_ || local_cap_ || nested_cap_ || c.side_exits || c.walk || !inner.empty())
                return false;
            return kept_inner = true;
        };
        for (Block* x : body)
            for (Block* ih : x->succs) {
                if (ih == h || !in[ih->id] || !dominates(ih, x)) continue;
                Counted c2;
                if (local_cap_ || nested_cap_ || c.side_exits || c.walk || c.fixed || skip) return 0;
                if (!counted(ih, c2)) {
                    if (keep_inner()) continue;
                    return 0;
                }
                for (Block* y : c2.body)
                    for (Block* sy : y->succs)
                        if (sy != ih && c2.in[sy->id] && dominates(sy, y)) return 0;
                usize total = 0;
                i64 longest = 0;
                bool consts = true, trips = true;
                for (i64 u = 0; u < trip && consts; ++u) {
                    i64 s = 0;
                    consts = value_at(c2.iv->ops[c2.pre_idx], iv, start + u * c.step, s);
                    i64 t2 = consts ? c2.trip(s) : 0;
                    trips &= t2 != 0 && t2 <= max_trip;
                    total += usize(t2);
                    longest = max(longest, t2);
                }
                if (!consts) {
                    if (keep_inner()) continue;
                    return 0;
                }
                if (kept_inner || !trips) return 0;
                for (Block* y : c2.body) copies[y] = total;
                const_per_copy[c2.iv] = 1;
                inner.push_back({std::move(c2.body), longest});
            }
        usize n = 0, raw = 0, sroa = 0;
        bool calls = false, weights = false;
        BlockMap<usize> kept(f_.blocks.size() + 1);
        auto folding_op = [](Op op) {
            return (op >= Op::Add && op <= Op::Uge) || op == Op::SExt || op == Op::ZExt || op == Op::Trunc
                || op == Op::SExt8 || op == Op::ZExt8 || op == Op::SExt16 || op == Op::ZExt16 || op == Op::Select
                || (op >= Op::FAdd && op <= Op::FNeg) || op == Op::SIToF || op == Op::UIToF || op == Op::FRound32
                || op == Op::FExt || op == Op::FTrunc;
        };
        bool down = c.down && c.head_test;
        for (Block* x : body)
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    down |= c.down && (o == iv || o == iv->ops[back_idx]) && i != iv && i != iv->ops[back_idx]
                        && i != latch->terminator()->ops[0];
        auto local_at = [&](const Inst* a) {
            while (a->op == Op::Add && (a->ops[1]->is_const() || const_per_copy[a->ops[1]])) a = a->ops[0];
            return a->op == Op::Alloca && a->imm <= 64;
        };
        for (Block* x : body)
            for (Inst* i : x->insts) {
                if (i->op == Op::Phi || is_terminator(i->op)) continue;
#if FTLC_CUDA
                const bool device_asm = machine.never_traps && i->op == Op::Call && i->callee && i->callee->ptx;
                if ((c.side_exits || down) && ((i->op == Op::Call && !device_asm) || i->op == Op::Syscall)
#else
                if ((c.side_exits || down) && (i->op == Op::Call || i->op == Op::Syscall)
#endif
                    && x->terminator()->op != Op::Unreachable)
                    return 0;
                raw += copies[x];
                calls |= i->op == Op::Call;
                bool fold = folding_op(i->op);
                for (usize k = 0; fold && k < i->ops.size(); ++k)
                    fold = i->ops[k]->is_const() || i->ops[k]->op == Op::FConst || const_per_copy[i->ops[k]];
                const_per_copy[i] = fold;
                weights |= !fold && ((i->op >= Op::Mul && i->op <= Op::Shr) || i->op == Op::FMul)
                    && (const_per_copy[i->ops[0]] || const_per_copy[i->ops[1]]);
                if ((i->op == Op::Load || i->op == Op::Store) && local_at(i->ops[0])) sroa += copies[x];
                else if (!fold && i->op != Op::FRound32) ++kept[x], n += copies[x];
            }
        usize limit = !inner.empty() ? max_nest_insts : in_nest_ ? max_inner_insts : 0;
        bool shifts = false;
        for (Block* x : body)
            for (Inst* i : x->insts)
                shifts |= (i->op == Op::Shr || i->op == Op::Sar || i->op == Op::Shl) && !i->ops[1]->is_const()
                    && const_per_copy[i->ops[1]];
        if (shifts && inner.empty() && !in_nest_ && n * n >= max_kept_insts * raw) limit = max_shift_insts;
        if (kept_inner && (!shifts || !inner.empty())) return 0;
#if FTLC_CUDA
        if (c.side_exits && !c.by_size)
            limit = machine.many_registers && local_cap_ ? max_device_side_exit_insts : max_side_exit_insts;
#else
        if (c.side_exits && !c.by_size) limit = max_side_exit_insts;
#endif
        if (c.asked) limit = max_asked_insts;
        if (nested_cap_) limit = max_side_exit_insts;
        if (calls) n += sroa, sroa = 0;
        bool over = limit ? n + sroa > limit || trip > max(max_trip, c.asked)
                          : n * n >= max_kept_insts * raw || (n > max_kept_insts && (calls || trip > 10))
                || (trip > max_trip && (!weights || n > max_kept_insts * 3 / 4));
        if (over || raw > max(limit, max_raw_insts)) return 0;
        for (const Inner& l : inner) {
            usize size = 0;
            for (Block* y : l.body) size += kept[y];
            if (size * usize(l.max_trip) > max_inner_insts) return 0;
        }
        SideExits sx;
        if (c.side_exits && !sx.analyze(f_, c)) return 0;
        Block* pre = c.pre->succs.size() == 1 ? c.pre : dedicated_preheader(f_, h, c.pre);
        ValueMap vmap(usize(f_.next_id));
        auto get = [&](Inst* v) { return vmap.get(v); };
        Block* prev_latch = nullptr;
        Vec<Inst*> carried;
        Vec<Inst*> hphis(h->insts.begin(), h->insts.begin() + (h->count_leading(Op::Phi)));
        for (Inst* p : hphis) carried.push_back(p->ops[pre_idx]);
        Block* entry_of_copy0 = nullptr;
        Vec<Vec<Block*>> bmaps;
        Vec<Block*> joins, guards;
        if (skip) {
            IRBuilder ib(f_);
            for (i64 u = 0; u < trip; ++u) joins.push_back(f_.new_block());
            for (i64 u = 0; u + 1 < trip; ++u) guards.push_back(f_.new_block());
            for (usize u = 0; u < guards.size(); ++u) {
                IRBuilder gb(f_, guards[u]);
                Inst* ge = gb.cmp(Op::Sge, iv->ops[pre_idx], ib.entry_const(iv->ty, top - i64(u)));
                gb.branch(ge, joins[u], u + 1 < guards.size() ? guards[u + 1] : joins.back());
            }
            entry_of_copy0 = guards.empty() ? joins[0] : guards[0];
            entry_of_copy0->preds = {pre};
        }
        for (i64 u = 0; u < trip; ++u) {
            BlockMap<Block*> bmap(f_.blocks.size() + 1);
            for (usize k = 0; k < hphis.size(); ++k) vmap.set(hphis[k], carried[k]);
            Block* join = skip ? joins[u] : nullptr;
            if (skip) {
                if (u > 0) join->preds.push_back(prev_latch);
                for (usize k = 0; k < hphis.size(); ++k) {
                    if (hphis[k] == iv) {
                        vmap.set(iv, IRBuilder(f_).entry_const(iv->ty, top - u));
                    } else if (u > 0) {
                        Inst* phi = f_.new_inst(Op::Phi, hphis[k]->ty);
                        for (Block* p : join->preds)
                            phi->ops.push_back(p == prev_latch ? carried[k] : hphis[k]->ops[pre_idx]);
                        join->append(phi);
                        vmap.set(hphis[k], phi);
                    }
                }
            }
            clone_region(f_, body, bmap, vmap, h);
            if (f_.profiled)
                for (Block* x : body)
                    if (x->count) bmap[x]->count = max<u64>(x->count / u64(trip), 1);
            for (Block* x : body)
                for (usize k = 0; k < x->succs.size(); ++k)
                    if (x->succs[k] == h) bmap[x]->succs.set(k, nullptr);
            Block* nh = bmap[h];
            nh->preds = {skip ? join : u == 0 ? pre : prev_latch};
            if (skip) IRBuilder(f_, join).end(nullptr, nh);
            Block* to = skip ? join : nh;
            if (u == 0) entry_of_copy0 = skip ? entry_of_copy0 : nh;
            else if (c.at_most) prev_latch->succs.replace(nullptr, to);
            else {
                Inst* br = prev_latch->insts.back();
                set_form(br, Op::Br, {});
                prev_latch->succs = {to};
            }
            for (usize k = 0; k < hphis.size(); ++k) carried[k] = get(hphis[k]->ops[back_idx]);
            prev_latch = bmap[latch];
            if (c.side_exits) {
                for (Inst* w : sx.wanted) sx.vals.push_back(get(w));
                bmaps.push_back(std::move(bmap));
            }
        }
        if (c.head_test) {
            Block* never = f_.new_block();
            IRBuilder(f_, never).make(Op::Unreachable, Ty::None);
            never->preds = {prev_latch};
            prev_latch->succs.replace(nullptr, never);
        } else {
            Inst* br = prev_latch->insts.back();
            set_form(br, Op::Br, {});
            prev_latch->succs = {exit};
        }
        pre->succs.replace(h, entry_of_copy0);
        if (c.side_exits) {
            sx.rewrite(f_, c, bmaps);
        } else {
            exit->preds.replace(latch, prev_latch);
            InstMap<u8> in_body(f_);
            for (Block* x : body)
                for (Inst* i : x->insts) in_body[i] = 1;
            for (Block* y : f_.blocks) {
                if (y->rpo < 0
                    || (y->id < i32(in.size()) && in[y->id] && contains(body, y)))
                    continue;
                for (Inst* i : y->insts) {
                    if (y->rpo < h->rpo && i->op != Op::Phi) break;
                    for (Inst* const& o : i->ops)
                        if (in_body.has(o) && in_body[o])
                            set_operand(i, usize(&o - i->ops.data()), get(o));
                }
            }
        }
        for (Block* x : body) {
            x->preds.clear();
            x->succs.clear();
            x->truncate(0);
        }
        remove_unreachable(f_);
        return inner.empty() ? 1 : 2;
    }
};

}

static bool has_back_edge(const Function& f) {
    for (const Block* b : f.blocks)
        for (const Block* p : b->preds)
            if (p->id >= b->id) return true;
    return false;
}

int unroll_local_loops(Function& f, i64 max_trip) {
    if (!has_back_edge(f) || !FullUnroller::indexes_local(f.blocks)) return 0;
    int n = 0;
    while (n < 8 && FullUnroller(f, false, max_trip).run()) ++n;
    return n;
}

int unroll_nested_constant_loops(Function& f) {
    if (!has_back_edge(f)) return 0;
    int n = 0;
    while (n < 8 && FullUnroller(f, false, 0, 16).run()) ++n;
    return n;
}

bool merge_loop_entries(Function& f, usize max_insts) {
    Replacer rep(f);
    bool changed = false, doms = false;
    Vec<Block*> latches, outs, body;
    Vec<u8> mark;
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* h = f.blocks[bi];
        if (h->preds.size() < 3) continue;
        if (!doms) compute_rpo(f), compute_dominators(f), doms = true;
        loop_entries(h, latches, outs);
        if (latches.empty() || outs.size() < 2) continue;
        if (max_insts) {
            usize ids = 0;
            for (const Block* b : f.blocks) ids = max(ids, usize(b->id) + 1);
            mark.assign(ids, 0);
            loop_body(h, latches, body, mark);
            usize n = 0;
            for (const Block* b : body) n += b->insts.size();
            if (n > max_insts) continue;
        }
        auto is_latch = [&](usize k) {
            return contains(latches, h->preds[k]);
        };
        BlockList outside;
        for (Block* p : outs) outside.push_back(p);
        Block* ph = f.new_block();
        Vec<Inst*> gone;
        for (Inst* phi : h->phis()) {
            Inst* v = nullptr;
            bool same = true;
            for (usize k = 0; k < phi->ops.size(); ++k)
                if (!is_latch(k)) {
                    if (v && phi->ops[k] != v) same = false;
                    if (!v) v = phi->ops[k];
                }
            if (!same) {
                Inst* m = f.new_inst(Op::Phi, phi->ty);
                for (usize k = 0; k < phi->ops.size(); ++k)
                    if (!is_latch(k)) m->ops.push_back(phi->ops[k]);
                ph->append(m);
                v = m;
            }
            OpList ops{v};
            bool carried = true;
            for (usize k = 0; k < phi->ops.size(); ++k)
                if (is_latch(k)) ops.push_back(phi->ops[k]), carried &= phi->ops[k] == phi;
            set_operands(phi, ops);
            if (carried) rep.set(phi, v), gone.push_back(phi);
        }
        IRBuilder(f, ph).make(Op::Br, Ty::None);
        ph->preds = outside;
        ph->succs = {h};
        BlockList hp{ph};
        for (Block* l : latches) hp.push_back(l);
        h->preds = hp;
        ph->idom = h->idom, ph->rpo = h->rpo, h->idom = ph;
        for (Block* p : outside) p->succs.replace(h, ph);
        for (Inst* g : gone) h->erase_at(usize(find(h->insts, g) - h->insts.begin()));
        changed = true;
    }
    rep.apply(f);
    return changed;
}

static i64 counter_scale(const Inst* m) {
    if (m->ty != Ty::I64 || m->ops.size() != 2 || !m->ops[1]->is_const()) return 0;
    i64 c = m->ops[1]->imm;
    if (m->op == Op::Mul) return c;
    return m->op == Op::Shl && c >= 4 && c < 63 ? i64{1} << c : 0;
}
static Inst* scaled_phi(Inst* m, i64& k) {
    Inst* x = m->ops[0];
    k = 0;
    if (x->op == Op::Add && x->ops[1]->is_const()) k = x->ops[1]->imm, x = x->ops[0];
    if (x->op == Op::SExt) x = x->ops[0];
    return x->op == Op::Phi ? x : nullptr;
}
struct CounterProduct {
    Inst* mul;
    i64 k;
};
static bool addressed_every_trip(Function& f, const Vec<u8>& in, Block* latch, const Vec<CounterProduct>& products) {
    for (Block* b : f.blocks)
        if (in[b->id]) {
            for (Block* s : b->succs)
                if (!in[s->id] && b != latch) return false;
            for (const Inst* i : b->insts)
                if (i->op == Op::Call || i->op == Op::Syscall) return false;
        }
    for (const CounterProduct& q : products)
        if (!q.k)
            for (Inst* a : q.mul->block->insts)
                if (a->op == Op::Add && (a->ops[0] == q.mul || a->ops[1] == q.mul))
                    for (Inst* u : a->block->insts)
                        if ((u->op == Op::Load || u->op == Op::Store) && u->ops[0] == a && dominates(a->block, latch))
                            return true;
    return false;
}
static Inst* exit_test(Function& f, const Vec<u8>& in, Inst* iv, Inst* next, Block* latch, Block* h, i64 c,
                       const Vec<CounterProduct>& products, Vec<Pair<Inst*, usize>>& outside) {
    Inst* t = latch->insts.back();
    i64 step = next->ops[1]->imm;
    if (iv->ty != Ty::I64 || step < 1 || step > (1 << 16) || c <= 0 || t->op != Op::CondBr || latch->succs[0] != h)
        return nullptr;
    Inst* cmp = t->ops[0];
    Inst* start = iv->ops[iv->ops[0] == next ? 1 : 0];
    if ((cmp->op != Op::Slt && cmp->op != Op::Ult && cmp->op != Op::Ne) || cmp->ops[0] != next || !start->is_const()
        || start->imm < 0)
        return nullptr;
    i64 s0 = start->imm;
    Block* pre = h->preds[0] == latch ? h->preds[1] : h->preds[0];
    if (const Inst* b = cmp->ops[1]; !b->is_const() && b->ty == Ty::I64 && !in[b->block->id] && cmp->op != Op::Ne
                                     && c <= (i64{1} << 16) && addressed_every_trip(f, in, latch, products)
                                     && (cmp->op == Op::Ult || entered_nonneg(pre, b))) {
    } else if (!b->is_const()) {
        i64 k = 0;
        if (b->op == Op::Add && b->ops[1]->is_const()) k = b->ops[1]->imm, b = b->ops[0];
        bool zext = b->op == Op::ZExt;
        if (in[cmp->ops[1]->block->id] || cmp->op == Op::Ne || !(zext || b->op == Op::SExt) || b->ops[0]->ty != Ty::I32
            || (cmp->op == Op::Ult && (!zext || k < 0)) || k < -(1 << 16) || k > (1 << 16) || s0 > INT32_MAX
            || c > (i64{1} << 28))
            return nullptr;
    } else if (i64 n = b->imm; n < 0 || (cmp->op == Op::Ne && (s0 >= n || (n - s0) % step))
                               || max(s0, n - 1) > (INT64_MAX / 4) / c - step)
        return nullptr;
    outside.clear();
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            for (usize j = 0; j < i->ops.size(); ++j) {
                const Inst* o = i->ops[j];
                if (o != iv && o != next) continue;
                if (!in[b->id]) {
                    outside.push_back({i, j});
                    continue;
                }
                bool product = false;
                for (const CounterProduct& q : products) product |= q.mul == i || q.mul->ops[0] == i;
                if (!product && i != (o == iv ? next : cmp) && i != iv) return nullptr;
            }
    return cmp;
}
bool reduce_counter_products(Function& f) {
    Vec<u8> wanted;
    i64 k = 0;
    for (Inst* m : insts_of(f))
        if ((m->op == Op::Mul || m->op == Op::Shl) && counter_scale(m))
            if (const Inst* x = scaled_phi(m, k); x && x->ops.size() == 2)
                for (const Inst* o : x->ops)
                    if (o->op == Op::Add && o->ops[0] == x && o->ops[1]->is_const()) {
                        if (wanted.empty()) wanted.assign(usize(f.next_id), 0);
                        wanted[x->id] = 1;
                    }
    if (wanted.empty()) return false;
    compute_rpo(f);
    compute_dominators(f);
    Vec<Inst*> repl;
    Vec<Block*> body;
    Vec<u8> in;
    Vec<CounterProduct> products;
    Vec<Pair<Inst*, usize>> outside;
    IRBuilder B(f);
    for (Block* h : f.blocks) {
        bool some = false;
        for (Inst* p : h->phis()) some |= usize(p->id) < wanted.size() && wanted[p->id];
        if (!some || h->preds.size() != 2) continue;
        usize back = is_back_edge(h, h->preds[0]) ? 0 : 1;
        Block* latch = h->preds[back];
        Block* pre = h->preds[1 - back];
        if (!dominates(h, latch) || is_back_edge(h, pre) || pre->succs.size() != 1) continue;
        in.assign(f.blocks.size() + 1, 0);
        loop_body(h, {latch}, body, in);
        bool innermost = body.size() <= 16;
        for (Block* x : body)
            for (Block* sx : x->succs) innermost &= sx == h || !in[sx->id] || !dominates(sx, x);
        for (usize hk = 0; hk < h->insts.size() && h->insts[hk]->op == Op::Phi; ++hk) {
            Inst* iv = h->insts[hk];
            Inst* next = iv->ops[back];
            if (usize(iv->id) >= wanted.size() || !wanted[iv->id] || (iv->ty != Ty::I64 && (iv->ty != Ty::I32 || !next->nsw)) || next->op != Op::Add || next->ops[0] != iv
                || !next->ops[1]->is_const())
                continue;
            i64 step = next->ops[1]->imm;
            for (int round = 0; round < 2; ++round) {
                products.clear();
                i64 c = 0;
                for (Block* x : body) {
                    if (!dominates(x, latch)) continue;
                    for (Inst* m : x->insts) {
                        i64 mc = counter_scale(m), mk = 0;
                        if (!mc || (c && mc != c) || scaled_phi(m, mk) != iv
                            || (usize(m->id) < repl.size() && repl[m->id]))
                            continue;
                        c = mc;
                        products.push_back({m, mk});
                    }
                }
                if (products.empty()) break;
                auto times_c = [&](i64 v) { return i64(u64(v) * u64(c)); };
                Inst* start = iv->ops[1 - back];
                Inst* test = round == 0 ? exit_test(f, in, iv, next, latch, h, c, products, outside) : nullptr;
                if (c & (c - 1) && products.size() < 2 && !test) break;
                if (!test && !innermost) break;
                Inst* init = nullptr;
                if (start->is_const()) init = B.entry_const(Ty::I64, times_c(start->imm));
                else {
                    IRBuilder P = B.before_terminator(pre);
                    if (iv->ty == Ty::I32) start = P.make(Op::SExt, Ty::I64, {start});
                    init = P.make(Op::Mul, Ty::I64, {start, B.entry_const(Ty::I64, c)});
                }
                Inst* p = f.new_inst(Op::Phi, Ty::I64);
                p->ops = {init, init};
                h->insert_at(0, p);
                ++hk;
                Inst* d = B.entry_const(Ty::I64, times_c(step));
                Inst* pn = B.at_index(next->block, next->block->index_of(next) + 1).make(Op::Add, Ty::I64, {p, d});
                set_operand(p, back, pn);
                for (const CounterProduct& q : products) {
                    if (q.k) {
                        q.mul->set_op(Op::Add);
                        set_operands(q.mul, {p, B.entry_const(Ty::I64, times_c(q.k))});
                    } else {
                        if (repl.size() <= usize(q.mul->id)) repl.resize(usize(f.next_id), nullptr);
                        repl[q.mul->id] = p;
                    }
                }
                if (test) {
                    Inst* n = test->ops[1];
                    set_operands(test, {pn, n->is_const() ? B.entry_const(Ty::I64, times_c(n->imm))
                                                          : B.before_terminator(pre).make(Op::Mul, Ty::I64, {n, B.entry_const(Ty::I64, c)})});
                    Vec<Inst*> made;
                    for (auto [u, j] : outside) {
                        Inst* v = u->ops[j] == iv ? p : pn;
                        bool phi = u->op == Op::Phi;
                        Block* x = phi ? u->block->preds[j] : u->block;
                        Inst* q = nullptr;
                        for (Inst* d : made)
                            if (d->block == x && d->ops[0] == v
                                && (phi || x->index_of(d) < x->index_of(u)))
                                q = d;
                        if (!q) {
                            IRBuilder at = phi ? B.before_terminator(x) : B.before(u);
                            q = c & (c - 1) ? at.make(Op::UDiv, Ty::I64, {v, B.entry_const(Ty::I64, c)})
                                            : at.make(Op::Shr, Ty::I64, {v, B.entry_const(Ty::I64, std::countr_zero(u64(c)))});
                            made.push_back(q);
                        }
                        set_operand(u, j, q);
                    }
                }
                if (repl.empty()) repl.resize(1, nullptr);
            }
        }
    }
    if (repl.empty()) return false;
    for (Inst* i : insts_of(f))
        for (Inst* const& o : i->ops)
            if (usize(o->id) < repl.size() && repl[o->id])
                set_operand(i, usize(&o - i->ops.data()), repl[o->id]);
    return true;
}

bool rebase_latch_counters(Function& f) {
    auto counter_of = [](const Inst* x) -> const Inst* {
        if (x->op != Op::Add || (x->ty != Ty::I64 && x->ty != Ty::I32) || !x->ops[1]->is_const()) return nullptr;
        const Inst* p = x->ops[0];
        if (p->op == Op::Add && p->ops[1]->is_const()) p = p->ops[0];
        return p->op == Op::Phi && !contains(p->ops, x) ? p : nullptr;
    };
    bool any = false;
    for (Block* b : f.blocks) {
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || !is_int_compare(t->ops[0]->op)) continue;
        for (const Inst* x : t->ops[0]->ops)
            if (const Inst* p = counter_of(x))
                any |= contains(b->succs, p->block);
    }
    if (!any) return false;
    UseLists ul;
    ul.build(f);
    auto uses = [&](const Inst* v) { return ul.of(v); };
    auto addresses = [&](auto& self, const Inst* v, int depth) -> bool {
        for (const Inst* u : uses(v)) {
            bool ok = (u->op == Op::Load && u->ops[0] == v) || (u->op == Op::Store && u->ops[0] == v && u->ops[1] != v)
                || (depth > 0 && u->op == Op::Add && u->ops[1]->is_const() && u->ops[0] == v && self(self, u, depth - 1));
            if (!ok) return false;
        }
        return true;
    };
    auto tested = [&](Inst* v, const Inst* other, const Vec<u8>& in) -> Inst* {
        for (Inst* c : uses(v)) {
            if (c->op != Op::Add || c == other || c->ops[0] != v || !c->ops[1]->is_const() || !in[c->block->id]
                || uses(c).empty())
                continue;
            bool ok = true;
            for (const Inst* u : uses(c)) ok &= is_int_compare(u->op) && in[u->block->id];
            if (ok) return c;
        }
        return nullptr;
    };
    compute_rpo(f);
    compute_dominators(f);
    IRBuilder B(f);
    Ty ty = Ty::I64;
    Vec<Inst*> consts;
    auto cst = [&](i64 v) {
        v = const_imm(ty, v);
        for (Inst* c : consts)
            if (c->ty == ty && c->imm == v) return c;
        consts.push_back(B.entry_const(ty, v));
        return consts.back();
    };
    Vec<Block*> body;
    Vec<u8> in;
    bool changed = false;
    for (Block* h : Vec<Block*>(f.blocks)) {
        if (h->preds.size() != 2 || h->insts.empty() || h->insts[0]->op != Op::Phi) continue;
        usize back = is_back_edge(h, h->preds[0]) ? 0 : 1;
        Block* latch = h->preds[back];
        Block* pre = h->preds[1 - back];
        if (!dominates(h, latch) || is_back_edge(h, pre) || pre->succs.size() != 1) continue;
        body.clear();
        for (Inst* iv : h->phis()) {
            Inst* next = iv->ops[back];
            if ((iv->ty != Ty::I64 && iv->ty != Ty::I32) || next->op != Op::Add || next->ops[0] != iv || !next->ops[1]->is_const()) continue;
            if (body.empty()) {
                in.assign(f.blocks.size() + 1, 0);
                loop_body(h, {latch}, body, in);
            }
            if (!in[next->block->id]) continue;
            ty = iv->ty;
            i64 s = next->ops[1]->imm;
            i64 k = 0;
            Inst* x = tested(iv, next, in);
            if (x) k = x->ops[1]->imm;
            else if ((x = tested(next, nullptr, in)))
                k = i64(u64(s) + u64(x->ops[1]->imm));
            if (!x || const_imm(ty, k) == 0 || const_imm(ty, k) == const_imm(ty, s)) continue;
            auto based = [&](const Inst* u, const Inst* v) {
                if (u->op != Op::Add || u->ops[0]->is_const() || u->ops[1]->is_const()) return false;
                const Inst* a = u->ops[u->ops[0] == v];
                return a != iv && a != next && a != v && addresses(addresses, u, 2);
            };
            auto index_of = [](const Inst* i) { return i->block->index_of(i); };
            auto after_next = [&](const Inst* u) {
                return u->block == next->block ? index_of(u) > index_of(next) : dominates(next->block, u->block);
            };
            enum class Fold : u8 { None, Add, Address, Scaled, Based, Late };
            auto fold_of = [&](const Inst* u, const Inst* v) {
                if (u->op == Op::Add && u->ops[0] == v && u->ops[1]->is_const()) return Fold::Add;
                if ((u->op == Op::Load && u->ops[0] == v) || (u->op == Op::Store && u->ops[0] == v && u->ops[1] != v))
                    return Fold::Address;
                if (u->op == Op::Shl && u->ops[0] == v && u->ops[1]->is_const() && u->ops[1]->imm >= 1
                    && u->ops[1]->imm <= 3 && !uses(u).empty()
                    && std::all_of(uses(u).begin(), uses(u).end(), [&](const Inst* z) { return based(z, u); }))
                    return Fold::Scaled;
                if (based(u, v)) return Fold::Based;
                if (v == next && u->op != Op::Phi && after_next(u)) return Fold::Late;
                return Fold::None;
            };
            auto folds = [&](const Inst* v) {
                for (const Inst* u : uses(v))
                    if (u != x && u != iv && u != next && in[u->block->id] && fold_of(u, v) == Fold::None) return false;
                return true;
            };
            if (!folds(iv) || !folds(next)) continue;
            auto plus = [](i64 a, i64 b) { return i64(u64(a) + u64(b)); };
            bool after = true;
            for (const Inst* u : uses(x))
                after &= u->block == next->block ? index_of(u) > index_of(next)
                                                 : dominates(next->block, u->block);
            if (after) k = plus(k, -s);
            Inst* start = iv->ops[1 - back];
            Inst* init = start->is_const() ? cst(plus(start->imm, k))
                                           : B.before_terminator(pre).make(Op::Add, ty, {start, cst(k)});
            Inst* y = f.new_inst(Op::Phi, ty);
            set_operands(y, {init, init});
            h->insert_at(0, y);
            Inst* yn = B.at_index(next->block, index_of(next) + 1).make(Op::Add, ty, {y, cst(s)});
            set_operand(y, back, yn);
            Inst* t = B.after_phis(h).make(Op::Add, ty, {y, cst(-k)});
            Vec<Pair<Block*, Inst*>> made;
            auto after_loop = [&](Inst* u, usize j, Inst* base, i64 off) {
                if ((u->op == Op::Eq || u->op == Op::Ne) && u->ops[1 - j]->is_const()) {
                    set_operand(u, j, base);
                    set_operand(u, 1 - j, cst(plus(u->ops[1 - j]->imm, -off)));
                    return;
                }
                Block* x_at = u->block;
                if (u->op == Op::Phi) {
                    Block* p = u->block->preds[j];
                    if (usize(p->id) < in.size() && in[p->id]) {
                        Block* mid = nullptr;
                        for (auto [bb, v] : made)
                            if (bb->preds.size() == 1 && bb->preds[0] == p && bb->succs[0] == u->block) mid = bb;
                        if (!mid) {
                            usize sk = 0;
                            while (p->succs[sk] != u->block) ++sk;
                            mid = split_edge(f, p, sk);
                            f.blocks.pop_back();
                            f.blocks.insert(find(f.blocks, p) + 1, mid);
                        }
                        p = mid;
                    }
                    x_at = p;
                }
                Inst* v = nullptr;
                for (auto [bb, m] : made)
                    if (bb == x_at && m->ops[0] == base && (u->op == Op::Phi || index_of(m) < index_of(u))) v = m;
                if (!v) {
                    IRBuilder at = u->op == Op::Phi ? B.before_terminator(x_at) : B.after_phis(x_at);
                    v = at.make(Op::Add, ty, {base, cst(off)});
                    made.push_back({x_at, v});
                }
                set_operand(u, j, v);
            };
            Inst* zero = cst(0);
            auto offset_add = [&](Inst* u, Inst* base, i64 c) {
                u->drop_ub_flags();
                if (c) {
                    set_operands(u, {base, cst(c)});
                    return;
                }
                set_operands(u, {base, zero});
                kill(u);
                for (Inst* z : uses(u))
                    replace_operand(z, u, base);
            };
            auto rebase_base = [&](Inst* u, const Inst* v, Inst* to, i64 off) {
                Inst* w = B.before(u).make(Op::Add, ty, {u->ops[0] == v ? u->ops[1] : u->ops[0], to});
                for (Inst* z : uses(u))
                    if (z->op == Op::Add && z->ops[0] == u && z->ops[1]->is_const())
                        offset_add(z, w, plus(z->ops[1]->imm, off));
                offset_add(u, w, off);
            };
            Vec<Inst*> late;
            auto rebase_use = [&](Inst* u, Inst* v, Inst* addr, i64 off) {
                switch (fold_of(u, v)) {
                    case Fold::Add: offset_add(u, y, plus(u->ops[1]->imm, off)); break;
                    case Fold::Address:
                        set_operand(u, 0, off ? addr : y);
                        if (off) revive(addr);
                        break;
                    case Fold::Scaled:
                        set_operand(u, 0, y);
                        for (Inst* z : uses(u)) rebase_base(z, u, u, i64(u64(off) << u->ops[1]->imm));
                        break;
                    case Fold::Based: rebase_base(u, v, y, off); break;
                    case Fold::Late: {
                        Inst* m = nullptr;
                        for (Inst* l : late)
                            if (l->block == u->block) m = l;
                        if (!m) late.push_back(m = B.before(u).make(Op::Add, ty, {yn, cst(-k)}));
                        replace_operand(u, v, m);
                        break;
                    }
                    case Fold::None: break;
                }
            };
            for (Inst* u : uses(x))
                replace_operand(u, x, after ? yn : y);
            set_operands(x, {y, zero});
            kill(x), kill(iv), kill(t), kill(next);
            set_operands(next, {y, cst(plus(s, -k))});
            next->drop_ub_flags();
            for (Inst* u : uses(iv)) {
                if (u == iv || u == x || u == next) continue;
                if (!in[u->block->id]) {
                    for (usize j = 0; j < u->ops.size(); ++j)
                        if (u->ops[j] == iv) after_loop(u, j, y, plus(0, -k));
                } else {
                    rebase_use(u, iv, t, plus(0, -k));
                }
            }
            for (Inst* u : uses(next)) {
                if (u == iv || u == x) continue;
                if (!in[u->block->id]) {
                    for (usize j = 0; j < u->ops.size(); ++j)
                        if (u->ops[j] == next) after_loop(u, j, yn, plus(0, -k));
                } else {
                    rebase_use(u, next, next, plus(s, -k));
                }
            }
            changed = true;
            break;
        }
    }
    if (changed) drop_dead(f);
    return changed;
}

static constexpr i64 fill_call_min = 8, copy_call_min = 4;
bool fill_loops_as_memset(Function& f, Function* memset_fn, Function* memmove_fn) {
    if (&f == memset_fn || &f == memmove_fn) return false;
    bool changed = false;
    CountedLoop c;
    constexpr bool narrow = target_fills_any_counter_loop;
    i64 shift = 0;
    auto is_index = [&](const Inst* x, const Block* b) {
        return x == c.iv || (narrow && x->op == Op::ZExt && x->ops[0] == c.iv && x->block == b);
    };
    auto element = [&](const Inst* x, const Block* b) {
        return shift ? x->op == Op::Shl && x->block == b && x->ops[1]->is_const(shift) && is_index(x->ops[0], b)
                     : is_index(x, b);
    };
    auto indexed = [&](Inst* addr, Block* b, i64& k, Inst*& a) -> Inst* {
        k = 0;
        a = addr;
        if (a->op == Op::Add && a->ops[1]->is_const() && a->block == b) k = a->ops[1]->imm, a = a->ops[0];
        if (a->op != Op::Add || a->block != b || (!element(a->ops[0], b) && !element(a->ops[1], b))) return nullptr;
        Inst* base = a->ops[element(a->ops[0], b)];
        return base->block == b ? nullptr : base;
    };
    for (usize bk = 0, nb = f.blocks.size(); bk < nb; ++bk) {
        Block* b = f.blocks[bk];
        if (!counted_loop(b, c, counted_cmps | (narrow ? op_bit_lo(Op::Ule) : 0)) || c.step != 1
            || b->count_leading(Op::Phi) != 1)
            continue;
        bool wide = c.iv->ty == Ty::I64, le = c.cmp->op == Op::Ule;
        if (wide ? c.cmp->op != Op::Ult && c.cmp->op != Op::Slt
                 : !narrow || c.iv->ty != Ty::I32
                    || !(c.cmp->op == Op::Ult || (le && c.bound->is_const() && u32(c.bound->imm) != ~0u)))
            continue;
        Inst* st = nullptr;
        for (Inst* i : b->insts)
            if (i->op == Op::Store) st = i;
        if (!st || st->mem == Ty::None || is_vec_ty(st->mem) || (st->mem != Ty::I8 && !narrow)) continue;
        shift = std::countr_zero(ty_size(st->mem));
        i64 k = 0, ks = 0;
        Inst *a = nullptr, *as = nullptr, *src = nullptr;
        Inst* base = indexed(st->ops[0], b, k, a);
        if (!base) continue;
        Inst* v = st->ops[1];
        usize want = 6 + (a != st->ops[0]);
        if (!wide)
            want += usize(count_if(b->insts, [&](const Inst* i) {
                return i != c.iv && (is_index(i, b) || (shift && element(i, b)));
            }));
        if (v->op == Op::Load && v->block == b && v->mem == st->mem) {
            src = indexed(v->ops[0], b, ks, as);
            if (!src) continue;
            want += 2 + (as != v->ops[0]);
        } else if ((v->block == b && !v->is_const()) || (shift && !(v->is_const(0) || v->is_const(-1)))) {
            continue;
        }
        usize consts = 0;
        for (const Inst* i : b->insts) consts += i->is_const();
        if (b->insts.size() - consts != want) continue;
        bool used_after = false;
        for (Block* x : f.blocks)
            if (x != b)
                for (const Inst* i : x->insts)
                    for (const Inst* o : i->ops) used_after |= o->block == b;
        if (used_after) continue;
        f.byte_loop = true;
        if (!memset_fn || (src && !memmove_fn)) continue;
        IRBuilder pb = IRBuilder(f).before_terminator(c.pre);
        Inst* one = pb.constant(Ty::I64, 1);
        Inst* start = wide ? c.start : pb.make(Op::ZExt, Ty::I64, {c.start});
        Inst* bound = wide        ? c.bound
            : c.bound->is_const() ? pb.constant(Ty::I64, i64(u32(c.bound->imm)) + le)
                                  : pb.make(Op::ZExt, Ty::I64, {c.bound});
        Inst* more = pb.make(le ? Op::Ult : c.cmp->op, Ty::I32, {pb.make(Op::Add, Ty::I64, {start, one}), bound});
        Inst* n = pb.make(Op::Select, Ty::I64, {more, pb.make(Op::Sub, Ty::I64, {bound, start}), one});
        if (shift) {
            Inst* by = pb.constant(Ty::I64, shift);
            n = pb.make(Op::Shl, Ty::I64, {n, by}), start = pb.make(Op::Shl, Ty::I64, {start, by});
        }
        Inst* t = c.pre->terminator();
        t->set_op(Op::CondBr);
        set_operands(t, {pb.make(Op::Uge, Ty::I32, {n, pb.constant(Ty::I64, src ? copy_call_min : fill_call_min)})});
        Block* m = f.new_block();
        Block* from = c.pre;
        if (src) {
            Block* g = f.new_block();
            IRBuilder gb(f, g);
            Inst* d0 = gb.offset(gb.make(Op::Add, Ty::I64, {base, start}), k);
            Inst* s0 = gb.offset(gb.make(Op::Add, Ty::I64, {src, start}), ks);
            gb.make(Op::CondBr, Ty::None, {gb.make(Op::Uge, Ty::I32, {gb.make(Op::Sub, Ty::I64, {d0, s0}), n})});
            g->preds = {c.pre};
            g->succs = {m, b};
            b->preds.push_back(g);
            add_operand(c.iv, c.start);
            c.pre->succs = {g, b};
            from = g;
            IRBuilder mb(f, m);
            Inst* call = mb.make(Op::Call, Ty::I64, {d0, s0, n});
            call->callee = memmove_fn, touch(call);
            mb.make(Op::Br, Ty::None);
        } else {
            IRBuilder mb(f, m);
            Inst* p0 = mb.offset(mb.make(Op::Add, Ty::I64, {base, start}), k);
            Inst* c32 = v->is_const() ? mb.constant(Ty::I32, v->imm) : v;
            if (c32->ty != Ty::I32) c32 = mb.make(Op::Trunc, Ty::I32, {c32});
            Inst* call = mb.make(Op::Call, Ty::I64, {p0, c32, n});
            call->callee = memset_fn, touch(call);
            mb.make(Op::Br, Ty::None);
            c.pre->succs = {m, b};
        }
        m->preds = {from};
        m->succs = {c.exit};
        usize at = usize(find(c.exit->preds, b) - c.exit->preds.begin());
        for (Inst* p : c.exit->phis()) add_operand(p, p->ops[at]);
        c.exit->preds.push_back(m);
        changed = true;
    }
    return changed;
}

int unroll_loops(Function& f, void (*fold_copies)(Function&)) {
    if (!has_back_edge(f)) return 0;
    bool merged = merge_loop_entries(f);
    bool full = false;
    bool in_nest = false;
#if FTLC_CUDA
    for (int rounds = 256; rounds > 0; --rounds) {
#else
    for (int k = 0, rounds = 24; k < rounds; ++k) {
        if (k == 23)
            for (Inst* i : insts_of(f))
                if ((i->op == Op::Load || i->op == Op::Store) && is_ivec_ty(i->mem)) {
                    rounds = 64;
                    break;
                }
#endif
        int r = FullUnroller(f, in_nest).run();
        if (!r) break;
        if (r == 2) fold_copies(f), in_nest = true;
        full = true;
    }
    bool changed = merged;
    changed |= Unroller(f).run();
    return full ? 2 : changed;
}

}
