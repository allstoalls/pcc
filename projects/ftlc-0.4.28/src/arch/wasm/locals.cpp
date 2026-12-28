// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "arch/wasm/locals.h"
#include "backend/liveness.h"

namespace Ftl::Wasm {

using namespace IR;

Vec<i32> share_locals(
    const Function& f, const Vec<i32>& cls, const Vec<u8>& folded, i32 first, Vec<i32>& classes, Vec<u8>* early
) {
    usize n = usize(f.next_id), nb = f.blocks.size();
    auto has_local = [&](const Inst* v) { return cls[v->id] >= 0; };
    auto is_folded = [&](i32 id) { return !folded.empty() && folded[id]; };
    auto reads = [&](this auto& self, const Inst* i, auto&& fn) -> void {
        for (Inst* o : i->ops)
            if (is_folded(o->id)) self(o, fn);
            else if (has_local(o)) fn(o);
    };
    Vec<Pair<u32, i32>> uses, phi_uses;
    Backend::cross_block_uses(f, is_folded, reads, uses, phi_uses);
    Vec<i32> idx, val;
    usize words = 0;
    Vec<u64> live_in;
    auto defines = [](const Inst* i) { return i->op == Op::Phi || Backend::defines_value(i); };
    Vec<u64> live_out = Backend::solve_liveness(f, uses, phi_uses, nullptr, defines,
                                                Backend::LivenessSets{idx, val, words, live_in});
    if (early) {
        early->assign(nb, 0);
        Backend::LivenessSets sets{idx, val, words, live_in};
        for (usize b = 0; b < nb; ++b) {
            const Block* x = f.blocks[b];
            const Inst* t = x->terminator();
            if (!t || t->op != Op::CondBr || x->succs.size() != 2 || x->succs[0] == x->succs[1]) continue;
            for (u32 k = 0; k < 2; ++k) {
                const Block *to = x->succs[k], *other = x->succs[1 - k];
                const Inst* c = t->ops[0];
                bool ok = c->op != Op::Phi || c->block != to;
                for (const Inst* q : other->phis()) {
                    const Inst* v = q->ops[pred_index(other, x)];
                    ok = ok && !(v->op == Op::Phi && v->block == to);
                }
                for (const Inst* p : to->phis())
                    ok = ok && (p->dead || (has_local(p) && !sets.live_in_at(p->id, other)));
                if (ok) (*early)[b] |= u8(1u << k);
            }
        }
    }
    Vec<i32> lo(n, INT32_MAX), hi(n, -1);
    auto at = [&](i32 v, i32 p) {
        usize k = usize(v);
        if (cls[k] < 0) return;
        lo[k] = min(lo[k], p), hi[k] = max(hi[k], p);
    };
    auto each_bit = [&](const Vec<u64>& sets, usize b, auto&& fn) {
        for (usize w = 0; w < words; ++w)
            for (u64 m = sets[b * words + w]; m; m &= m - 1) fn(val[w * 64 + usize(__builtin_ctzll(m))]);
    };
    Vec<i32> block_end(nb);
    i32 p = 0;
    for (usize b = 0; b < nb; ++b) {
        i32 from = p++;
        if (words) each_bit(live_in, b, [&](i32 v) { at(v, from); });
        for (Inst* i : f.blocks[b]->insts) {
            if (i->op == Op::Phi) {
                at(i->id, from);
                continue;
            }
            if (is_folded(i->id)) continue;
            i32 q = p++;
            reads(i, [&](const Inst* o) { at(o->id, q); });
            if (Backend::defines_value(i)) at(i->id, q);
        }
        block_end[b] = p++;
        if (words) each_bit(live_out, b, [&](i32 v) { at(v, block_end[b]); });
    }
    for (Block* b : f.blocks)
        for (Inst* phi : b->phis())
            for (Block* pred : b->preds) {
                i32 end = block_end[pred->id];
                at(phi->id, end - 1), at(phi->id, end);
            }
    Vec<i32> order;
    for (usize k = 0; k < n; ++k)
        if (cls[k] >= 0 && hi[k] >= 0) order.push_back(i32(k));
    sort(order, [&](i32 a, i32 b) {
        usize x = usize(a), y = usize(b);
        return lo[x] != lo[y] ? lo[x] < lo[y] : a < b;
    });
    Vec<i32> local(n, -1);
    Vec<Pair<i32, i32>> active;
    Vec<Vec<i32>> free_by_cls;
    auto later = [](const Pair<i32, i32>& a, const Pair<i32, i32>& b) {
        return a.first != b.first ? a.first > b.first : a.second > b.second;
    };
    Vec<i32> cls_of_local;
    for (i32 v : order) {
        usize k = usize(v);
        while (!active.empty() && active.front().first < lo[k]) {
            std::pop_heap(active.begin(), active.end(), later);
            i32 l = active.back().second;
            active.pop_back();
            free_by_cls[cls_of_local[l]].push_back(l);
        }
        usize c = usize(cls[k]);
        if (free_by_cls.size() <= c) free_by_cls.resize(c + 1);
        i32 l;
        if (!free_by_cls[c].empty()) {
            l = take_back(free_by_cls[c]);
        } else {
            l = i32(cls_of_local.size());
            cls_of_local.push_back(cls[k]);
        }
        local[k] = first + l;
        active.push_back({hi[k], l});
        std::push_heap(active.begin(), active.end(), later);
    }
    classes.insert(classes.end(), cls_of_local.begin(), cls_of_local.end());
    return local;
}

}
