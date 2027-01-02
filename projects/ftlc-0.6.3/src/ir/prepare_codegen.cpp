// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

bool fold_packed_bytes(Function& f) {
    Vec<u32> uses;
    Replacer repl(f);
    for (Inst* mask : insts_of(f)) {
        if (mask->op != Op::And || mask->ty != Ty::I32 || !mask->ops[1]->is_const(255)) continue;
        Inst* shift = mask->ops[0];
        if (shift->op != Op::Shr || shift->ty != Ty::I32) continue;
        Inst *load = shift->ops[0], *bits = shift->ops[1];
        if (load->op != Op::Load || load->mem != Ty::I32 || load->ty != Ty::I32 || load->mem_signed) continue;
        Inst* addr = load->ops[0];
        if (addr->op != Op::Add || addr->ty != Ty::I64 || addr->ops[0]->ty != Ty::I64) continue;
        if (bits->op == Op::Trunc && bits->ops[0]->ty == Ty::I64) bits = bits->ops[0];
        if (bits->op != Op::Shl || !bits->ops[1]->is_const(3)) continue;
        Inst* lane = bits->ops[0];
        if (lane->op != Op::And || !lane->ops[1]->is_const(3)) continue;
        Inst *index = lane->ops[0], *offset = addr->ops[1];
        if (uses.empty()) count_operand_uses(f, uses);
        if (uses[load->id] != 1 || uses[shift->id] != 1 || uses[addr->id] != 1) continue;
        if (index->ty == Ty::I32) {
            if (offset->op != Op::Shl || offset->ty != Ty::I64 || !offset->ops[1]->is_const(2) || uses[offset->id] != 1) continue;
            Inst* ext = offset->ops[0];
            if (ext->op != Op::ZExt || ext->ty != Ty::I64 || uses[ext->id] != 1) continue;
            Inst* word = ext->ops[0];
            if (word->op != Op::Shr || word->ty != Ty::I32 || word->ops[0] != index || !word->ops[1]->is_const(2)) continue;
            set_operand(ext, 0, index);
            index = ext;
        } else if (index->ty != Ty::I64 || offset->op != Op::And || offset->ty != Ty::I64
                   || offset->ops[0] != index || !offset->ops[1]->is_const(-4)) {
            continue;
        }
        set_operand(addr, 1, index);
        addr->drop_ub_flags();
        load->mem = Ty::I8;
        load->tbaa = 0;
        load->set_align(1);
        repl.set(mask, load);
    }
    return repl.apply(f);
}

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
            sub.clear();
            for (Block* c : b->dom_children()) sub.push_back(c);
            usize budget = 4096;
            while (!at && !sub.empty() && budget > 0) {
                Block* c = take_back(sub);
                budget -= min(budget, c->insts.size());
                for (usize x = 0; x < c->insts.size() && !at; ++x)
                    if (is_mate(c->insts[x])) at = c, j = x;
                for (Block* d : c->dom_children()) sub.push_back(d);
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
    Vec<Inst*> dead;
    Inst* minus_one[2] = {nullptr, nullptr};
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            if ((i->op != Op::Xor && i->op != Op::Sub) || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
            for (int s = i->op == Op::Sub; s < 2; ++s) {
                Inst* x = i->ops[s];
                Inst* y = i->ops[1 - s];
                if (x->op != Op::And || x->ty != i->ty || y->is_const() || x->ops[0] == x->ops[1]
                    || (x->ops[0] != y && x->ops[1] != y))
                    continue;
                if (uses.empty()) count_operand_uses(f, uses);
                if (usize(x->id) >= uses.size() || uses[x->id] != 1) continue;
                Inst* a = x->ops[x->ops[0] == y ? 1 : 0];
                bool neg = a->op == Op::Neg && a->ops[0] == y;
                bool dec = a->op == Op::Add && a->ops[0] == y && a->ops[1]->op == Op::Const && a->ops[1]->imm == -1;
                if (i->op == Op::Sub && !neg && !dec) continue;
                if ((neg || dec) && uses[a->id] == 1) dead.push_back(a);
                x->set_op(neg ? Op::Add : dec ? Op::Neg : Op::Not);
                if (neg) {
                    Inst*& m = minus_one[i->ty == Ty::I64];
                    if (!m) m = f.new_inst(Op::Const, i->ty), m->imm = -1;
                    set_operands(x, {y, m});
                } else {
                    set_operands(x, {dec ? y : a});
                }
                i->set_op(Op::And);
                i->nsw = false;
                set_operands(i, {y, x});
                break;
            }
        }
    for (Inst* d : dead) d->block->erase_at(d->block->index_near(d, 0));
    for (Inst* m : minus_one)
        if (m) f.blocks[0]->insert_at(0, m);
}

static void erase_before(Inst* d, Block* b, usize& k) {
    usize at = d->block->index_near(d, d->block == b ? k : 0);
    if (d->block == b && at < k) --k;
    d->block->erase_at(at);
}
void widen_scaled_int_indexes(Function& f) {
    Vec<u32> uses;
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
                if (shift_dead) erase_before(s, b, k);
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
            erase_before(e, b, k);
        }
}

void scale_fields_in_place(Function& f) {
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Shl || !i->ops[1]->is_const() || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
            Inst* z = i->ops[0]->op == Op::ZExt ? i->ops[0] : nullptr;
            Inst* a = z ? z->ops[0] : i->ops[0];
            if (a->op != Op::And || !a->ops[1]->is_const() || (a->ty != Ty::I32 && a->ty != Ty::I64)) continue;
            Inst* s = a->ops[0];
            if (s->op != Op::Shr || !s->ops[1]->is_const()) continue;
            i64 c = i->ops[1]->imm, r = s->ops[1]->imm, m = a->ops[1]->imm;
            if (c <= 0 || r < c || r > (s->ty == Ty::I64 ? 63 : 31) || (r > c && c <= 3) || c > 30 || m <= 0
                || m > INT32_MAX >> c)
                continue;
            if (uses.empty()) count_operand_uses(f, uses);
            auto single = [&](const Inst* v) { return usize(v->id) < uses.size() && uses[v->id] == 1; };
            if (!single(a) || !single(s) || (z && !single(z))) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            set_operand(a, 1, ib.entry_const(a->ty, m << c));
            if (r > c) set_operand(s, 1, ib.entry_const(s->ty, r - c)), s->nsw = false;
            else set_operand(a, 0, s->ops[0]), erase_before(s, b, k);
            i->set_op(z ? Op::ZExt : Op::And);
            if (z) set_operands(i, {a});
            else set_operands(i, {a->ops[0], a->ops[1]});
            erase_before(z ? z : a, b, k);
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
