// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"

namespace Ftl::Backend {

using namespace IR;

inline bool defines_value(const Inst* i) { return i->ty != Ty::None && i->op != Op::Store && !is_terminator(i->op); }

struct LivenessSets {
    Vec<i32>& idx;
    Vec<i32>& val;
    usize& words;
    Vec<u64>& live_in;
    [[nodiscard]] bool live_in_at(i32 v, const Block* b) const {
        i32 g = idx[v];
        return g >= 0 && (live_in[usize(b->id) * words + usize(g) / 64] >> (g & 63)) & 1;
    }
};

template <class Skip, class ForEachUse>
[[gnu::always_inline]] inline void cross_block_uses(const Function& f, Skip&& skip, ForEachUse&& for_each_use,
                                                    Vec<Pair<u32, i32>>& uses, Vec<Pair<u32, i32>>& phi_uses) {
    Vec<u32> def_stamp(usize(f.next_id), 0);
    for (Block* b : f.blocks) {
        u32 stamp = u32(b->id) + 1;
        for (Inst* i : b->insts) {
            if (i->op == Op::Phi) {
                def_stamp[i->id] = stamp;
                for (usize k = 0; k < i->ops.size(); ++k)
                    if (!skip(i->ops[k]->id)) phi_uses.push_back({u32(b->preds[k]->id), i->ops[k]->id});
                continue;
            }
            if (skip(i->id)) continue;
            for_each_use(i, [&](Inst* o) {
                if (def_stamp[o->id] != stamp) uses.push_back({u32(b->id), o->id});
            });
            if (defines_value(i)) def_stamp[i->id] = stamp;
        }
    }
}

template <class Defines>
[[gnu::always_inline]] inline Vec<u64> solve_liveness(const Function& f, const Vec<Pair<u32, i32>>& uses,
                                                     const Vec<Pair<u32, i32>>& phi_uses, const Vec<Inst*>* used,
                                                     Defines&& defines, LivenessSets s) {
    usize n = usize(f.next_id), nb = f.blocks.size();
    s.idx.assign(n, -1);
    s.val.clear();
    auto mark = [&](i32 v) {
        if (s.idx[v] < 0) s.idx[v] = 0, s.val.push_back(v);
    };
    for (auto& [blk, v] : uses) mark(v);
    for (auto& [blk, v] : phi_uses) mark(v);
    sort(s.val);
    for (usize k = 0; k < s.val.size(); ++k) s.idx[s.val[k]] = i32(k);
    s.words = (s.val.size() + 63) / 64;
    usize words = s.words;
    if (!words) {
        s.live_in.clear();
        return {};
    }
    Vec<u64> live_in(nb * words, 0), live_out(nb * words, 0), use(nb * words, 0), def(nb * words, 0);
    auto bit = [&](Vec<u64>& v, usize blk, i32 id) {
        i32 g = s.idx[id];
        v[blk * words + usize(g) / 64] |= 1ull << (g & 63);
    };
    for (auto& [blk, v] : uses) bit(use, blk, v);
    for (auto& [blk, v] : phi_uses) bit(live_out, blk, v);
    if (used) {
        for (const Inst* i : *used)
            if (defines(i)) bit(def, i->block->id, i->id);
    } else {
        for (Block* b : f.blocks)
            for (Inst* i : b->insts)
                if (s.idx[i->id] >= 0 && defines(i)) bit(def, b->id, i->id);
    }
    Vec<u32> work(nb);
    for (usize bi = 0; bi < nb; ++bi) work[bi] = u32(bi);
    Vec<u8> queued(nb, 1);
    while (!work.empty()) {
        usize bi = take_back(work);
        queued[bi] = 0;
        Block* b = f.blocks[bi];
        u64* out = live_out.data() + bi * words;
        for (Block* x : b->succs) {
            const u64* in = live_in.data() + x->id * words;
            for (usize w = 0; w < words; ++w) out[w] |= in[w];
        }
        u64* in = live_in.data() + bi * words;
        bool grew = false;
        for (usize w = 0; w < words; ++w) {
            u64 nv = use[bi * words + w] | (out[w] & ~def[bi * words + w]);
            if (nv != in[w]) {
                in[w] = nv;
                grew = true;
            }
        }
        if (grew)
            for (Block* p : b->preds)
                if (!queued[p->id]) {
                    queued[p->id] = 1;
                    work.push_back(u32(p->id));
                }
    }
    s.live_in = std::move(live_in);
    return live_out;
}

}
