// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

bool Emitter::writes_early(const Inst* i) {
    if (i->op != Op::Call || !i->callee || !i->callee->ptx) return i->op == Op::FDiv;
    const StringView text = i->callee->ptx;
    return text.find(';') < text.size() - 1;
}

Vec<Emitter::LoopPhi> Emitter::loop_phis(Vec<i32>& phi_of) const {
    Vec<LoopPhi> found;
    phi_of.assign(usize(f_.next_id), -1);
    for (Block* h : order_) {
        if (!has_phis(h) || h->preds.size() < 2) continue;
        const i32 loop = loop_of_[usize(h->id)];
        for (usize k = 0; k < h->preds.size(); ++k) {
            Block* latch = h->preds[k];
            if (latch->rpo < h->rpo || !dominates(h, latch)) continue;
            if (any_of(latch->succs, [&](const Block* t) { return t != h && in_loop(t, loop); })) continue;
            for (Inst* p : h->phis()) {
                Inst* next = p->ops[k];
                if (is_literal(next) || next->block != latch || vector_index(next) >= 0 || next->op == Op::Phi
                    || !needed_[id(p)] || boolean_[id(next)] || space_[id(next)] != space_[id(p)])
                    continue;
                if (phi_of[id(p)] >= 0 || phi_of[id(next)] >= 0) continue;
                phi_of[id(p)] = phi_of[id(next)] = i32(found.size());
                found.push_back({p, next, latch, loop, latch->index_of(next)});
            }
        }
    }
    return found;
}

void Emitter::share_loop_registers() {
    Vec<i32> phi_of;
    const Vec<LoopPhi> phis = loop_phis(phi_of);
    if (phis.empty()) return;
    Vec<u8> apart(phis.size(), 0);
    for (Block* b : order_)
        for (usize at = 0; at < b->insts.size(); ++at) {
            const Inst* i = b->insts[at];
            const i32 vector = vector_index(i);
            const usize when = vector >= 0 ? vectors_[usize(vector)].pos : at;
            each_read(i, [&](const Inst* o, usize k) {
                const Inst* sum = nullptr;
                for (; !is_literal(o); o = o->ops[0]) {
                    if (const i32 n = i->op == Op::Phi ? -1 : phi_of[id(o)]; n >= 0)
                        if (const LoopPhi& p = phis[usize(n)]; o == p.next && b == p.latch && when < p.at)
                            apart[usize(n)] = 1;
                    const bool folded = o->op == Op::SExt || o->op == Op::ZExt
                        || ((o->op == Op::Add || o->op == Op::Shr || o->op == Op::Sar || o->op == Op::And)
                            && o->ops[1]->is_const());
                    if (!folded) break;
                    if (o->op == Op::Add) sum = o;
                }
                if (is_literal(o) || phi_of[id(o)] < 0) return;
                const LoopPhi& p = phis[usize(phi_of[id(o)])];
                if (o != p.phi || sum == p.next) return;
                const Block* reader = i->op == Op::Phi ? b->preds[k] : b;
                const bool after = i->op == Op::Phi || when > p.at || (i == p.next && writes_early(i));
                if (!in_loop(reader, p.loop) || (reader == p.latch && after)) apart[usize(phi_of[id(o)])] = 1;
            });
        }
    for (usize k = 0; k < phis.size(); ++k) {
        if (apart[k]) continue;
        const auto& [phi, next, latch, loop, at] = phis[k];
        (void)reg(phi);
        register_[id(next)] = register_[id(phi)];
        mark(shares_loop_register_, next);
    }
}

struct Emitter::PhiValues {
    struct Read {
        const Block* block;
        usize at;
    };
    Vec<const Inst*> value;
    Vec<i32> index;
    Vec<usize> place;
    Vec<SmallVec<Read, 4>> reads;
    usize words = 0;
    Vec<u64> in, out, use;

    void enter(const Inst* v) {
        if (index[usize(v->id)] < 0) index[usize(v->id)] = i32(value.size()), value.push_back(v);
    }
    i32 of(const Inst* v) const { return is_literal(v) ? -1 : index[usize(v->id)]; }
    u64* row(Vec<u64>& sets, const Block* b) const { return sets.data() + usize(b->id) * words; }
    static void set(u64* row, i32 k) { row[k / 64] |= u64{1} << (k % 64); }
    bool has(const Vec<u64>& sets, const Block* b, i32 k) const {
        return (sets[usize(b->id) * words + usize(k / 64)] >> (k % 64) & 1) != 0;
    }
    void find_live(const Vec<Block*>& order);
    bool alive_after(i32 a, i32 b) const;
};

void Emitter::PhiValues::find_live(const Vec<Block*>& order) {
    for (bool more = true; more;) {
        more = false;
        for (const Block* b : std::views::reverse(order)) {
            u64 *at_start = row(in, b), *at_end = row(out, b);
            const u64* read = row(use, b);
            for (const Block* s : b->succs) {
                const u64* after = row(in, s);
                for (usize w = 0; w < words; ++w) at_end[w] |= after[w];
            }
            for (usize w = 0; w < words; ++w)
                for (u64 m = (read[w] | at_end[w]) & ~at_start[w]; m; m &= m - 1) {
                    const Inst* v = value[w * 64 + usize(std::countr_zero(m))];
                    if (v->block != b) at_start[w] |= m & -m, more = true;
                }
        }
    }
}

bool Emitter::PhiValues::alive_after(i32 a, i32 b) const {
    const Block *home = value[usize(a)]->block, *other = value[usize(b)]->block;
    const usize at = place[usize(a)], other_at = place[usize(b)];
    if (other == home ? other_at > at : !has(in, home, b)) return false;
    if (other == home && at == 0 && other_at == 0) return true;
    if (has(out, home, b)) return true;
    return any_of(reads[usize(b)], [&](const Read& r) { return r.block == home && (at == 0 || r.at > at); });
}

bool Emitter::writes_last(const Inst* v) const {
    switch (v->op) {
        case Op::Phi: case Op::FAdd: case Op::FSub: case Op::FMul: case Op::FFma:
        case Op::FNeg: case Op::FMin: case Op::FMax: case Op::Select:
        case Op::Load: return vector_index(v) < 0 && !fused(v) && needed_[id(v)];
        default: return false;
    }
}

bool Emitter::find_phi_values(PhiValues& values) const {
    values.index.assign(usize(f_.next_id), -1);
    for (Block* b : order_)
        for (Inst* p : b->phis()) {
            if (!is_float(p->ty) || !needed_[id(p)]) continue;
            values.enter(p);
            for (const Inst* v : p->ops)
                if (!is_literal(v) && (writes_last(v) || shared(v))) values.enter(v);
        }
    const usize n = values.value.size(), words = (n + 63) / 64, size = words * f_.blocks.size();
    if (n < 2 || n > 6000 || size > (usize{1} << 21)) return false;
    values.words = words;
    values.in.assign(size, 0), values.out.assign(size, 0), values.use.assign(size, 0);
    values.reads.resize(n), values.place.assign(n, 0);
    for (Block* b : order_)
        for (usize at = 0; at < b->insts.size(); ++at) {
            const Inst* i = b->insts[at];
            if (i32 k = values.of(i); k >= 0)
                values.place[usize(k)] = i->op == Op::Phi ? 0 : writes_last(i) ? at + 1 : at;
            const i32 vector = vector_index(i);
            const usize when = (vector >= 0 ? max(vectors_[usize(vector)].pos, at) : at) + 1;
            auto read = [&](const Inst* o, usize k) {
                const i32 x = values.of(o);
                if (x < 0) return;
                if (i->op == Op::Phi) return PhiValues::set(values.row(values.out, b->preds[k]), x);
                values.reads[usize(x)].push_back({b, when});
                if (o->block != b || o->op == Op::Phi) PhiValues::set(values.row(values.use, b), x);
            };
            each_read(i, read);
            if (const Inst* root = inverse_root(i)) read(root->ops[0], 0);
        }
    values.find_live(order_);
    return true;
}

void Emitter::join_phi_registers() {
    PhiValues values;
    if (!find_phi_values(values)) return;
    const usize n = values.value.size();
    Vec<i32> group(n);
    Vec<Vec<i32>> members(n);
    for (usize k = 0; k < n; ++k) group[k] = i32(k), members[k].push_back(i32(k));
    auto join = [&](i32 a, i32 b, bool sure) {
        a = group[usize(a)], b = group[usize(b)];
        if (a == b) return;
        Vec<i32>&x = members[usize(a)], &y = members[usize(b)];
        if (!sure) {
            if (x.size() * y.size() > 1024) return;
            for (i32 p : x)
                for (i32 q : y)
                    if (values.alive_after(p, q) || values.alive_after(q, p)) return;
        }
        for (i32 q : y) group[usize(q)] = a, x.push_back(q);
        y.clear();
    };
    UnorderedMap<i64, i32> known;
    for (usize k = 0; k < n; ++k)
        if (i32 r = register_[id(values.value[k])]) {
            auto [it, fresh] = known.try_emplace(i64{r} * 2 + (values.value[k]->ty == Ty::F64), i32(k));
            if (!fresh) join(it->second, i32(k), true);
        }
    for (Block* b : order_)
        for (Inst* p : b->phis())
            if (const i32 at = values.of(p); at >= 0)
                for (const Inst* v : p->ops)
                    if (v != p && values.of(v) >= 0) join(at, values.of(v), false);
    for (const Vec<i32>& group : members) {
        if (group.size() < 2) continue;
        i32 r = 0;
        for (i32 k : group)
            if (!r) r = register_[id(values.value[usize(k)])];
        const Inst* first = values.value[usize(group[0])];
        if (!r) (void)reg(first), r = register_[id(first)];
        for (i32 k : group) register_[id(values.value[usize(k)])] = r;
    }
}

std::span<const Inst* const> Emitter::sharers(const Inst* v) {
    auto key = [&](const Inst* x) { return i64{register_[id(x)]} * 16 + i64(register_class(x->ty)); };
    if (!sharers_known_) {
        sharers_known_ = true;
        for (const Block* b : order_)
            for (const Inst* i : b->insts)
                if (register_[id(i)]) sharers_[key(i)].push_back(i);
    }
    if (!register_[id(v)]) return {};
    return sharers_[key(v)];
}

}
