// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {

struct CarryFormer {
    struct Sum {
        Inst *s, *d, *x, *y, *c;
        bool wide;
    };
    Function& f;
    UseLists uses;
    Vec<u32> pos;
    Vec<Inst*> seen;
    Replacer rp;
    Inst* zero[2] = {};
    bool changed = false;

    explicit CarryFormer(Function& fn) : f(fn), rp(fn) { index(); }
    void index() {
        uses.build(f);
        pos.assign(usize(f.next_id), 0);
        for (Block* b : f.blocks)
            for (usize k = 0; k < b->insts.size(); ++k) pos[b->insts[k]->id] = u32(k);
    }

    [[nodiscard]] bool known(const Inst* v) const { return usize(v->id) < pos.size(); }
    [[nodiscard]] bool once(const Inst* v) const { return known(v) && uses.of(v).end() - uses.of(v).begin() == 1; }
    [[nodiscard]] usize at(const Inst* v) const { return v->block->index_near(v, known(v) ? pos[v->id] : 0); }
    [[nodiscard]] static bool word(const Inst* v) { return v->ty == Ty::I64 || v->ty == Ty::I32; }
    [[nodiscard]] static bool same(const Inst* a, const Inst* b) {
        return a == b || (a->is_const() && b->is_const() && a->imm == b->imm);
    }
    [[nodiscard]] static bool widens(const Inst* v) {
        return v->op == Op::ZExt || (v->op == Op::Trunc && v->ops[0]->op == Op::ZExt);
    }
    [[nodiscard]] static Inst* strip(Inst* v) {
        while (widens(v)) v = v->ops[0];
        return v;
    }
    [[nodiscard]] static Inst* low_bit(Inst* v) {
        while (v->op == Op::ZExt || v->op == Op::Trunc) v = v->ops[0];
        return v;
    }
    [[nodiscard]] Inst* strip_once(Inst* v) const {
        while (widens(v) && once(v)) v = v->ops[0];
        return v;
    }
    [[nodiscard]] static bool arith(const Inst* i) { return i->op == Op::AddC || i->op == Op::SubB; }
    [[nodiscard]] static bool tests(const Inst* t) {
        return (t->op == Op::Ult || t->op == Op::Ugt || (t->op == Op::Ovf && t->imm >= ovf_unsigned && (t->imm & 3) != ovf_mul))
            && word(t->ops[0]);
    }
    [[nodiscard]] static bool carries(const Inst* t, const Inst* s) {
        bool sub = s->op == Op::Sub;
        const Inst *x = s->ops[0], *y = s->ops[1], *lo = t->ops[t->op == Op::Ugt], *hi = t->ops[t->op != Op::Ugt];
        if (t->op == Op::Ovf)
            return (t->imm & 3) == (sub ? ovf_sub : ovf_add)
                && ((same(lo, x) && same(hi, y)) || (!sub && same(lo, y) && same(hi, x)));
        return sub ? same(lo, x) && (hi == s || same(hi, y)) : lo == s && (same(hi, x) || same(hi, y));
    }
    [[nodiscard]] Inst* sum_of(const Inst* t, Op op) const {
        if (!known(t) || !tests(t)) return nullptr;
        auto fits = [&](const Inst* s) {
            return s->op == op && s->ty == t->ops[0]->ty && s->block == t->block && known(s) && carries(t, s);
        };
        Inst* k = t->ops[1];
        bool less = op == Op::Sub && k->is_const() && (t->op == Op::Ult || t->imm == (ovf_unsigned | ovf_sub));
        for (Inst* o : t->ops) {
            if (fits(o)) return o;
            if (o->is_const() || !known(o)) continue;
            usize left = 16;
            for (Inst* u : uses.of(o)) {
                if (!left--) break;
                if (less && u->op == Op::Add && u->block == t->block && u->ops[1]->is_const(const_imm(u->ty, i64(-u64(k->imm)))))
                    set_form(u, Op::Sub, {o, k});
                if (fits(u)) return u;
            }
        }
        return nullptr;
    }
    [[nodiscard]] Inst* sum_of(const Inst* t) const {
        if (t->op == Op::Carry) return t->ops[0];
        Inst* s = sum_of(t, Op::Add);
        return s ? s : sum_of(t, Op::Sub);
    }

    [[nodiscard]] static bool half(const Inst* v) {
        return known_umax(v) <= UINT32_MAX || (v->op == Op::Load && v->mem == Ty::I32 && !v->mem_signed);
    }
    bool is_bit(Inst* v) {
        v = low_bit(v);
        if (is_boolean(v) || contains(seen, v)) return true;
        if (seen.size() == 64) return false;
        seen.push_back(v);
        if (v->op == Op::Phi) return std::ranges::all_of(v->ops, [&](Inst* o) { return is_bit(o); });
        if (v->op == Op::Shr && v->ty == Ty::I64
            && (v->ops[1]->is_const(63)
                || (v->ops[1]->is_const(32) && v->ops[0]->op == Op::Add && half(v->ops[0]->ops[0]) && half(v->ops[0]->ops[1]))))
            return true;
        Sum m;
        return find_sum(v, m);
    }
    bool take_bit(Sum& m) {
        usize n = seen.size();
        for (Inst** p : {&m.c, &m.y, &m.x}) {
            if (p == &m.x && m.d->op == Op::Sub) break;
            seen.resize(n);
            swap(*p, m.c);
            if (!m.c->is_const() && (!m.wide || (half(m.x) && half(m.y))) && is_bit(m.c)) return true;
            swap(*p, m.c);
        }
        return false;
    }
    bool find_wide(const Inst* j, Sum& m) {
        const Inst* high = j->op == Op::And ? j->ops[0] : j;
        if (high->op != Op::Shr || high->ty != Ty::I64 || (high != j && !once(high))) return false;
        Inst* d = high->ops[0];
        bool sub = d->op == Op::Sub;
        if ((!sub && d->op != Op::Add) || d->block != j->block || !known(d)
            || !(high->ops[1]->is_const(32) ? !sub || high != j : sub && high->ops[1]->is_const(63)))
            return false;
        for (const Inst* u : uses.of(d))
            if (u != high && u->op != Op::Trunc && !(u->op == Op::Store && u->ops[0] != d && ty_size(u->mem) <= 4)) return false;
        for (int k = 0; k < 2 - sub; ++k)
            if (Inst* s = d->ops[k]; s->op == d->op && s->block == d->block && once(s)) {
                m = {s, d, s->ops[0], s->ops[1], d->ops[1 - k], true};
                return take_bit(m);
            }
        return false;
    }
    bool find_sum(Inst* j, Sum& m) {
        if (!word(j) || j->ops.size() != 2) return false;
        Inst *a = j->ops[0], *b = j->ops[1];
        if (j->op == Op::Shr || j->op == Op::And) {
            if (j->op == Op::And && !b->is_const(1)) return false;
            if (a->op != Op::Sub || j->op == Op::Shr) return find_wide(j, m);
            Inst* n = a->ops[0];
            if (!once(a) || !once(n) || !(n->op == Op::Neg || (n->op == Op::Sub && n->ops[0]->is_const(0)))) return false;
            b = a->ops[1], a = n->ops.back();
        } else if (j->op != Op::Add && j->op != Op::Or && j->op != Op::Xor) {
            return false;
        }
        a = strip_once(a), b = strip_once(b);
        if (a == b || !tests(a) || !tests(b) || a->block != j->block || b->block != j->block || !once(a) || !once(b)) return false;
        for (Op op : {Op::Add, Op::Sub})
            for (int k = 0; k < 2; ++k, swap(a, b)) {
                Inst *s = sum_of(a, op), *d = s ? sum_of(b, op) : nullptr;
                if (!d || d->ops[0] == d->ops[1] || (d->ops[0] != s && (op == Op::Sub || d->ops[1] != s))) continue;
                if (any_of(uses.of(s), [&](const Inst* u) { return u != d && u != a && u != b; })) continue;
                m = {s, d, s->ops[0], s->ops[1], d->ops[d->ops[0] == s], false};
                return take_bit(m);
            }
        return false;
    }

    void make_carry(Inst* d, Inst* k) {
        Block* b = d->block;
        usize dk = at(d), kk = at(k);
        if (dk < kk) b->erase_at(kk), b->insert_at(dk + 1, k);
        else b->erase_at(dk), b->insert_at(kk, d);
        set_form(k, Op::Carry, {d});
        set_imm(k, 0);
    }
    void open(Inst* s, Inst* t) {
        if (t->op == Op::Carry) return;
        s->set_op(s->op == Op::Sub ? Op::SubB : Op::AddC);
        make_carry(s, t);
    }
    void narrow(Sum& m) {
        IRBuilder ib = IRBuilder(f).before(m.d);
        for (Inst** v : {&m.x, &m.y}) {
            if ((*v)->is_const()) *v = ib.constant(Ty::I32, (*v)->imm);
            else if ((*v)->op == Op::ZExt) *v = (*v)->ops[0];
            else if ((*v)->op == Op::Load && (*v)->mem == Ty::I32 && once(*v)) set_ty(*v, Ty::I32);
            else *v = ib.make(Op::Trunc, Ty::I32, {*v});
        }
        Inst* n = ib.make(m.d->op, Ty::I32, {m.x, m.y});
        for (Inst* u : uses.of(m.d))
            if (u->op == Op::Store) set_operand(u, 1, n);
            else if (u->op == Op::Trunc && u->ty == Ty::I32) rp.set(u, n);
        set_form(m.d, Op::ZExt, {n});
        m.d = n;
    }
    void full(Inst* j) {
        for (int k = 0; k < 2 && j->op == Op::Add; ++k)
            if (Inst *t = strip(j->ops[k]), *o = j->ops[1 - k]; t->op == Op::Ult && t->ops[0] == t->ops[1] && o->op == Op::ZExt)
                return changed = true, set_form(j, Op::ZExt, {o->ops[0]});
        Sum m;
        seen.clear();
        if (!find_sum(j, m)) return;
        Op op = m.d->op == Op::Sub ? Op::SubB : Op::AddC;
        if (m.wide) narrow(m);
        Inst* c = low_bit(m.c);
        m.d->set_op(op);
        set_operands(m.d, {m.x, m.y, c});
        make_carry(m.d, j);
        if (Inst* s = once(c) ? sum_of(c) : nullptr) open(s, c);
        changed = true;
    }

    [[nodiscard]] bool address(const Inst* i) const {
        if (i->ty != Ty::I64 || !known(i) || !(i->op == Op::Add || (i->op == Op::Shl && i->ops[1]->is_const() && u64(i->ops[1]->imm) <= 3)))
            return false;
        return !any_of(uses.of(i), [&](const Inst* u) {
            return u->op != Op::Load && !(u->op == Op::Store && u->ops[1] != i) && !address(u);
        });
    }
    [[nodiscard]] static bool plain(const Inst* i) {
        const Inst* v = low_bit(i->ops[i->op == Op::Store]);
        return v->block != i->block || v->is_const() || arith(v) || v->op == Op::Load || v->op == Op::Phi || v->op == Op::Carry
            || (v->op == Op::Add && i->op != Op::Store);
    }
    [[nodiscard]] bool keeps_flags(const Inst* i) const {
        switch (i->op) {
            case Op::SExt: case Op::ZExt: case Op::Trunc: case Op::Store:
                if (!plain(i)) return false;
                [[fallthrough]];
            case Op::Const: case Op::GlobalAddr: case Op::Carry: case Op::Load:
                return !is_vec_ty(i->ty) && !is_vec_ty(i->mem);
            case Op::Add: return (word(i) && i->ops[1]->is_const() && fits_i32(i->ops[1]->imm)) || address(i);
            default: return address(i);
        }
    }
    void top(Inst* i) {
        bool sub = i->op == Op::Sub;
        Block* b = i->block;
        for (int k = sub; k < 2; ++k) {
            Inst *t = strip_once(i->ops[k]), *x = i->ops[1 - k], *y = nullptr, *u = x;
            if (t->block != b || !once(t) || x->is_const()) continue;
            Inst* s = sum_of(t);
            if (!s) continue;
            usize from = min(at(s), at(t));
            auto ready = [&](const Inst* v) { return v->is_const() || v->block != b || v == s || at(v) < from; };
            bool sum = once(u) && u->op == i->op && u->ty == i->ty && u->block == b && u != s;
            bool clear = std::all_of(b->insts.begin() + from, b->insts.begin() + at(i), [&](const Inst* m) {
                return m == s || m == t || (m == u && sum) || keeps_flags(m);
            });
            if (sum && (clear || (ready(u->ops[0]) && ready(u->ops[1])))) x = u->ops[0], y = u->ops[1];
            else if (!clear && !ready(u)) continue;
            if (!y) {
                Inst*& z = zero[i->ty == Ty::I64];
                if (!z) z = IRBuilder(f).entry_const(i->ty, 0);
                y = z;
            }
            open(s, t);
            i->set_op(sub ? Op::SubB : Op::AddC);
            set_operands(i, {x, y, t});
            if (!clear) b->erase_at(at(i)), b->insert_at(at(t) + 1, i);
            changed = true;
            return;
        }
    }

    void around(Block* h) {
        if (h->loop_depth == 0 || h->preds.size() != 2 || h->succs.size() != 2) return;
        Block *e = h->succs[0], *out = h->succs[1];
        if (e->insts.size() != 1 || e->preds.size() != 1 || e->succs.size() != 1 || e->succs[0] != h || out->preds.size() != 1
            || (out->succs.size() == 1 && out->succs[0] == h))
            return;
        usize pe = pred_index(h, e);
        Block* p = h->preds[1 - pe];
        if (p->succs.size() != 1 || p->loop_depth >= h->loop_depth) return;
        Vec<Inst*>& v = h->insts;
        usize first = h->count_leading(Op::Phi), last = v.size() - 1;
        while (first < last && keeps_flags(v[first])) ++first;
        Inst *in = v[first], *cmp = v[last]->ops[0];
        if (!arith(in) || in->ops.size() != 3 || (cmp->op != Op::Slt && cmp->op != Op::Ult) || !once(cmp) || cmp->block != h) return;
        while (--last > first && (keeps_flags(v[last]) || v[last] == cmp)) {}
        Inst *c = in->ops[2], *limit = cmp->ops[1], *next = cmp->ops[0], *i = next->op == Op::Add ? next->ops[0] : next;
        if (!arith(v[last]) || c->op != Op::Phi || c->block != h || !once(c) || i->op != Op::Phi || i->block != h
            || i->ops[pe] != next || next == i || next->ty != Ty::I64 || limit->block == h)
            return;
        Vec<Inst*> moved;
        for (Inst *k = c->ops[pe], *user = c;; user = k, k = k->ops[0]) {
            if (k->block != h || (k->op != Op::ZExt && k->op != Op::Trunc && k->op != Op::Carry)) return;
            for (const Inst* u : uses.of(k))
                if (u != user && (u->block == h || (u->block == out && u->op == Op::Phi))) return;
            moved.push_back(k);
            if (k->op == Op::Carry) break;
        }
        const Inst *start = i->ops[1 - pe], *step = next->ops[1];
        if (moved.back()->ops[0] != v[last] || !step->is_const() || !is_pow2(step->imm) || !start->is_const() || start->imm < 0) return;
        IRBuilder ib = IRBuilder(f).before_terminator(p);
        auto num = [&](i64 n) { return ib.constant(Ty::I64, n); };
        Inst* n = ib.make(Op::Add, Ty::I64, {limit, num(step->imm - 1 - start->imm)});
        n = ib.make(Op::Shr, Ty::I64, {n, num(std::countr_zero(u64(step->imm)))});
        n = ib.select(ib.cmp(cmp->op == Op::Slt ? Op::Sgt : Op::Ugt, limit, i->ops[1 - pe]), n, num(1));
        set_imm(ib.make(Op::AddC, Ty::I64, {c->ops[1 - pe]}), carry_seed);
        Inst *left = f.new_inst(Op::Phi, Ty::I64), *less = f.new_inst(Op::Add, Ty::I64);
        less->ops = {left, ib.entry_const(Ty::I64, -1)};
        left->ops.resize(2);
        left->ops[pe] = less, left->ops[1 - pe] = n;
        h->insert_at(0, left);
        h->erase_inst(cmp);
        h->insert_before_terminator(less);
        set_form(cmp, Op::Ne, {less, ib.entry_const(Ty::I64, 0)});
        h->insert_before_terminator(cmp);
        truncate_operands(in, 2);
        set_imm(in, carry_looped);
        h->erase_inst(c);
        bool used = false;
        for (Inst* k : moved) {
            used |= any_of(uses.of(k), [&](const Inst* u) { return u->block != h; });
            h->erase_inst(k);
            if (used) out->insert_at(out->count_leading(Op::Phi), k);
        }
    }

    [[nodiscard]] static bool candidate(const Inst* i) {
        if (i->op == Op::Shr) return i->ty == Ty::I64 && (i->ops[1]->is_const(32) || i->ops[1]->is_const(63));
        if (i->op == Op::And) return i->ops[1]->is_const(1) && (i->ops[0]->op == Op::Sub || candidate(i->ops[0]));
        auto carry = [](Inst* v) { return v = strip(v), v->op == Op::Carry || tests(v); };
        return (i->op == Op::Add || i->op == Op::Sub || i->op == Op::Or || i->op == Op::Xor) && word(i)
            && (carry(i->ops[1]) || carry(i->ops[0]));
    }
};

void form_carries(Function& f) {
    Vec<Inst*> work;
    auto collect = [&] {
        work.clear();
        for (Block* b : f.blocks)
            for (Inst* i : b->insts)
                if (CarryFormer::candidate(i)) work.push_back(i);
    };
    collect();
    if (work.empty()) return;
    CarryFormer c(f);
    for (Inst* i : work) c.full(i);
    if (c.changed) c.rp.apply(f), eliminate_dead_code(f), c.index(), collect();
    for (Inst* i : work)
        if (i->op == Op::Add || i->op == Op::Sub) c.top(i);
    if (!c.changed) return;
    eliminate_dead_code(f);
    c.uses.build(f);
    for (Block* b : f.blocks)
        if (any_of(b->insts, CarryFormer::arith)) c.around(b);
}

}
