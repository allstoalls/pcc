// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

void rebase_on_increment(Function& f) {
    Vec<Inst*> new_consts;
    UnorderedMap<Inst*, Vec<Inst*>> adds;
    for (Inst* u : insts_of(f))
        if (u->op == Op::Add && u->ty == Ty::I64 && u->ops[0]->op == Op::Phi && u->ops[1]->op == Op::Const
            && u->ops[0]->block->loop_depth > 0)
            adds[u->ops[0]].push_back(u);
    auto rebase = [&](Inst* u, Inst* next) {
        Inst* c = f.new_inst(Op::Const, u->ty);
        c->imm = i64(u64(u->ops[1]->imm) - u64(next->ops[1]->imm));
        c->block = f.blocks[0];
        new_consts.push_back(c);
        set_operand(u, 0, next);
        set_operand(u, 1, c);
        u->drop_ub_flags();
    };
    for (Block* b : f.blocks) {
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* next = b->insts[k];
            if (next->op != Op::Add || next->ty != Ty::I64 || next->ops[1]->op != Op::Const) continue;
            Inst* i = next->ops[0];
            if (i->op != Op::Phi || i->block->loop_depth == 0) continue;
            if (!contains(i->ops, next)) continue;
            for (usize j = k + 1; j < b->insts.size(); ++j) {
                Inst* u = b->insts[j];
                if (u->op == Op::Add && u->ty == next->ty && u->ops[0] == i && u->ops[1]->op == Op::Const)
                    rebase(u, next);
            }
            auto it = adds.find(i);
            if (it != adds.end())
                for (Inst* u : it->second)
                    if (u->ops[0] == i && u->block != b && dominates(b, u->block)) rebase(u, next);
        }
    }
    if (new_consts.empty()) return;
    usize at = f.blocks[0]->count_leading(Op::Arg);
    f.blocks[0]->edit_insts(
        [&](Vec<Inst*>& e) { e.insert(e.begin() + at, new_consts.begin(), new_consts.end()); });
}

void count_from_start(Function& f) {
    Vec<Inst*> subs;
    for (Block* b : f.blocks)
        if (b->loop_depth > 0)
            for (Inst* i : b->insts)
                if (i->op == Op::Sub && i->ty == Ty::I64 && !i->ops[1]->is_const()
                    && (i->ops[0]->op == Op::Phi || i->ops[0]->op == Op::Add))
                    subs.push_back(i);
    if (subs.empty()) return;
    Inst* zero = nullptr;
    Vec<Pair<Inst*, Inst*>> rep;
    for (Block* b : f.blocks) {
        if (b->loop_depth == 0) continue;
        for (usize k = 0; k < b->insts.size() && b->insts[k]->op == Op::Phi; ++k) {
            Inst* p = b->insts[k];
            if (p->ty != Ty::I64 || p->ops.size() != b->preds.size()) continue;
            Inst *start = nullptr, *next = nullptr;
            bool ok = true;
            for (Inst* o : p->ops)
                if (o->op == Op::Add && o->ops[0] == p && o->ops[1]->is_const() && (!next || next == o)) next = o;
                else if (!o->is_const() && (!start || start == o)) start = o;
                else ok = false;
            if (!ok || !start || !next || !start->block || start->block == b || !dominates(start->block, b)) continue;
            Inst *q = nullptr, *qn = nullptr;
            for (Inst* u : subs)
                if (u->ops[1] == start && (u->ops[0] == p || u->ops[0] == next)) {
                    if (!q) {
                        if (!zero) zero = IRBuilder(f).at(b, k).entry_const(Ty::I64, 0);
                        q = f.new_inst(Op::Phi, Ty::I64);
                        b->insert_at(0, q);
                        ++k;
                        qn = f.new_inst(Op::Add, Ty::I64);
                        qn->ops = {q, next->ops[1]};
                        next->block->insert_at(next->block->index_of(next) + 1, qn);
                        for (Inst* o : p->ops) add_operand(q, o == next ? qn : zero);
                    }
                    rep.push_back({u, u->ops[0] == p ? q : qn});
                }
        }
    }
    if (rep.empty()) return;
    Replacer rp(f);
    for (auto [from, to] : rep) rp.set(from, to);
    rp.apply(f);
    for (auto [from, to] : rep) from->block->erase_at(from->block->index_of(from));
}

void remove_trivial_phis(Function& f) {
    Replacer rp(f);
    for (Block* b : f.blocks) {
        if (b->preds.size() != 1) continue;
        usize n = b->count_leading(Op::Phi);
        for (usize k = 0; k < n; ++k) rp.set(b->insts[k], b->insts[k]->ops[0]);
        if (n) b->erase_range(0, n), f.cross_valid = false;
    }
    rp.apply(f);
}

void pair_divisions(Function& f) {
    auto mate = [](Op op) {
        return op == Op::UDiv ? Op::URem : op == Op::URem ? Op::UDiv : op == Op::SDiv ? Op::SRem
             : op == Op::SRem ? Op::SDiv : Op::Const;
    };
    Vec<Block*> sub;
    for (Block* b : f.blocks) {
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            Op m = mate(i->op);
            if (m == Op::Const || i->ops[1]->is_const()) continue;
            auto is_mate = [&](const Inst* d) {
                return d->op == m && d->ty == i->ty && d->ops[0] == i->ops[0] && d->ops[1] == i->ops[1];
            };
            Block* at = nullptr;
            usize j = 0;
            for (usize x = k + 1; x < b->insts.size() && !at; ++x)
                if (is_mate(b->insts[x])) at = b, j = x;
            sub.assign(b->dom_children.begin(), b->dom_children.end());
            usize budget = 4096;
            while (!at && !sub.empty() && budget > 0) {
                Block* c = take_back(sub);
                budget -= min(budget, c->insts.size());
                for (usize x = 0; x < c->insts.size() && !at; ++x)
                    if (is_mate(c->insts[x])) at = c, j = x;
                sub.insert(sub.end(), c->dom_children.begin(), c->dom_children.end());
            }
            if (!at) continue;
            Inst* d = at->insts[j];
            at->erase_at(j);
            b->insert_at(k + 1, d);
            ++k;
        }
    }
}

static u64 packed_umax(const Inst* v, int depth = 0) {
    u64 all = v->ty == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu;
    if (depth > 4 || (v->op != Op::Or && v->op != Op::Add && v->op != Op::Shl)) return known_umax(v);
    if (v->op == Op::Shl) {
        if (!v->ops[1]->is_const()) return all;
        int k = int(v->ops[1]->imm & (v->ty == Ty::I32 ? 31 : 63));
        u64 x = packed_umax(v->ops[0], depth + 1);
        return x <= all >> k ? x << k : all;
    }
    u64 x = packed_umax(v->ops[0], depth + 1), y = packed_umax(v->ops[1], depth + 1);
    if (v->op == Op::Add) return x <= all - y ? x + y : all;
    u64 m = max(x, y);
    return m ? ~u64{0} >> __builtin_clzll(m) & all : 0;
}
void disjoint_ors_as_adds(Function& f) {
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            if (i->op != Op::Or || (i->ty != Ty::I32 && i->ty != Ty::I64) || i->ops[0] == i->ops[1]) continue;
            for (int s = 0; s < 2; ++s) {
                const Inst* y = i->ops[s];
                if (y->op != Op::Shl || !y->ops[1]->is_const() || y->ops[1]->imm < 1 || y->ops[1]->imm > 3) continue;
                if (packed_umax(i->ops[1 - s]) < (u64{1} << y->ops[1]->imm)) {
                    set_opcode(i, Op::Add);
                    break;
                }
            }
        }
}

void xors_of_ands_as_andn(Function& f) {
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            if (i->op != Op::Xor || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
            for (int s = 0; s < 2; ++s) {
                Inst* x = i->ops[s];
                Inst* y = i->ops[1 - s];
                if (x->op != Op::And || x->ty != i->ty || y->is_const() || x->ops[0] == x->ops[1]
                    || (x->ops[0] != y && x->ops[1] != y))
                    continue;
                if (uses.empty()) count_operand_uses(f, uses);
                if (usize(x->id) >= uses.size() || uses[x->id] != 1) continue;
                Inst* a = x->ops[x->ops[0] == y ? 1 : 0];
                x->set_op(Op::Not);
                set_operands(x, {a});
                i->set_op(Op::And);
                set_operands(i, {y, x});
                break;
            }
        }
}

void widen_scaled_int_indexes(Function& f) {
    Vec<u32> uses;
    auto erase = [](Inst* d, Block* b, usize& k) {
        usize at = d->block->index_near(d, d->block == b ? k : 0);
        if (d->block == b && at < k) --k;
        d->block->erase_at(at);
    };
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->ty != Ty::I64 || i->ops.empty()) continue;
            if (Inst* s = i->ops[0]; i->op == Op::SExt && s->op == Op::Shl && s->nsw && s->ty == Ty::I32
                && s->ops[1]->is_const() && (s->ops[1]->imm & 31) <= 3 && (s->ops[1]->imm & 31) > 0) {
                if (uses.empty()) count_operand_uses(f, uses);
                bool shift_dead = usize(s->id) < uses.size() && uses[s->id] == 1;
                Inst* w = f.new_inst(Op::SExt, Ty::I64);
                w->ops = {s->ops[0]};
                b->insert_at(k, w);
                ++k;
                i->set_op(Op::Shl);
                set_operands(i, {w, IRBuilder(f).at(b, k).entry_const(Ty::I64, s->ops[1]->imm & 31)});
                if (shift_dead) erase(s, b, k);
                continue;
            }
            if ((i->op != Op::Shl && i->op != Op::Mul) || !i->ops[1]->is_const()) continue;
            i64 c = i->ops[1]->imm;
            i64 t = i->op == Op::Shl ? c : c > 0 && (c & (c - 1)) == 0 ? __builtin_ctzll(u64(c)) : -1;
            Inst* e = i->ops[0];
            if (t < 0 || e->op != Op::Shl || e->ty != Ty::I64 || e->ops[0]->op != Op::SExt || !e->ops[1]->is_const()
                || e->ops[1]->imm < 0 || t + e->ops[1]->imm > 3)
                continue;
            if (uses.empty()) count_operand_uses(f, uses);
            if (usize(e->id) >= uses.size() || uses[e->id] != 1) continue;
            i->set_op(Op::Shl);
            set_operands(i, {e->ops[0], IRBuilder(f).at(b, k).entry_const(Ty::I64, t + e->ops[1]->imm)});
            erase(e, b, k);
        }
}

void realign_locals(Function& f) {
    Block* e = f.blocks[0];
    Vec<Inst*> over;
    for (Inst* a : e->insts)
        if (a->op == Op::Alloca && a->align() > 16) over.push_back(a);
    if (over.empty()) return;
    compute_rpo(f);
    compute_dominators(f);
    compute_loop_depth(f);
    InstMap<Block*> at_block(f);
    for (Block* b : f.blocks)
        for (Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k)
                if (Inst* a = i->ops[k]; a->op == Op::Alloca && a->align() > 16) {
                    Block* u = i->op == Op::Phi ? b->preds[k] : b;
                    at_block[a] = at_block[a] ? common_dominator(at_block[a], u) : u;
                }
    InstMap<Inst*> to(f);
    struct Slot {
        Block* b;
        Inst* base;
        i64 size, align;
        Vec<Pair<Inst*, i64>> locals;
    };
    Vec<Slot> slots;
    stable_sort(over, [](const Inst* x, const Inst* y) { return x->align() > y->align(); });
    for (Inst* a : over) {
        Block* b = at_block[a];
        if (!b) continue;
        while (b->loop_depth > 0 && b->idom) b = b->idom;
        auto s = find_if(slots, [&](const Slot& x) { return x.b == b; });
        if (s == slots.end()) s = slots.insert(s, Slot{b, f.new_inst(Op::And, ptr_ty), 0, a->align(), {}});
        s->size = (s->size + a->align() - 1) & -i64(a->align());
        to[a] = s->size ? f.new_inst(Op::Add, ptr_ty) : s->base;
        s->locals.push_back({a, s->size});
        s->size += a->imm;
    }
    for (Inst* i : insts_of(f))
        map_operands(i, [&](Inst* o) { return to.has(o) && to[o] ? to[o] : o; });
    for (const Slot& s : slots)
        for (auto [a, off] : s.locals)
            for (DebugVar& v : f.debug_vars)
                if (v.slot == a)
                    v.slot = s.locals[0].first, v.round = i32(s.align), v.at = i32(off);
    e->erase_if([&](const Inst* i) {
        return contains(over, i) && !any_of(slots, [&](const Slot& s) {
            return s.locals[0].first == i;
        });
    });
    for (Slot& s : slots) {
        Inst* area = s.locals[0].first;
        set_imm(area, s.size + s.align - 16);
        area->set_align(16);
        usize at = s.b->count_leading(Op::Phi);
        if (s.b == e) {
            e->erase_if([&](const Inst* i) { return i == area; });
            e->insert_at(0, area);
            auto lead = [](const Inst* i) { return i->op == Op::Alloca || i->op == Op::Arg || i->op == Op::Const; };
            while (at < e->insts.size() && lead(e->insts[at])) ++at;
        }
        IRBuilder ib = IRBuilder(f).at_index(s.b, at);
        Inst* up = ib.make(Op::Add, ptr_ty, {area, ib.entry_const(ptr_ty, s.align - 1)});
        set_operands(s.base, {up, ib.entry_const(ptr_ty, -s.align)});
        ib.put(s.base);
        for (auto [a, off] : s.locals)
            if (off) set_operands(to[a], {s.base, ib.entry_const(ptr_ty, off)}), ib.put(to[a]);
    }
}

}
