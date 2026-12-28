// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/flowgraph.h"

namespace Ftl::Backend {

void FlowGraph::build(const IR::Function& f) {
    u32 n = u32(f.blocks.size());
    i32 max_id = 0;
    for (const IR::Block* b : f.blocks) max_id = max(max_id, b->id);
    Vec<u32> pos(usize(max_id) + 1, none);
    for (u32 k = 0; k < n; ++k) pos[f.blocks[k]->id] = k;
    succ_start.assign(n + 1, 0);
    succ.clear();
    for (u32 k = 0; k < n; ++k) {
        for (const IR::Block* s : f.blocks[k]->succs) succ.push_back(pos[s->id]);
        succ_start[k + 1] = u32(succ.size());
    }
    analyze();
}

void FlowGraph::analyze() {
    u32 n = u32(succ_start.size() - 1);
    rpo.assign(n, none);
    order.clear();
    Vec<u8> seen(n, 0);
    Vec<Pair<u32, u32>> stack;
    if (n) {
        stack.push_back({0, 0});
        seen[0] = 1;
    }
    while (!stack.empty()) {
        auto& [b, k] = stack.back();
        if (k < succ_count(b)) {
            u32 s = succ_begin(b)[k++];
            if (!seen[s]) seen[s] = 1, stack.push_back({s, 0});
        } else {
            order.push_back(b);
            stack.pop_back();
        }
    }
    reverse(order);
    for (u32 k = 0; k < order.size(); ++k) rpo[order[k]] = k;
    Vec<u32> pred_start(n + 1, 0), pred;
    for (u32 b : order)
        for (u32 k = 0; k < succ_count(b); ++k) ++pred_start[succ_begin(b)[k]];
    for (u32 k = 0; k < n; ++k) pred_start[k + 1] += pred_start[k];
    pred.resize(pred_start[n]);
    for (usize j = order.size(); j-- > 0;) {
        u32 b = order[j];
        for (u32 k = 0; k < succ_count(b); ++k) pred[--pred_start[succ_begin(b)[k]]] = b;
    }
    idom.assign(n, none);
    if (n) idom[0] = 0;
    auto intersect = [&](u32 a, u32 b) {
        while (a != b) {
            while (rpo[a] > rpo[b]) a = idom[a];
            while (rpo[b] > rpo[a]) b = idom[b];
        }
        return a;
    };
    for (bool changed = true; changed;) {
        changed = false;
        for (usize k = 1; k < order.size(); ++k) {
            u32 b = order[k], d = none;
            for (u32 j = pred_start[b]; j < pred_start[b + 1]; ++j)
                if (u32 p = pred[j]; idom[p] != none) d = d == none ? p : intersect(p, d);
            if (idom[b] != d) {
                idom[b] = d;
                changed = true;
            }
        }
    }
    dom_child_start.assign(n + 1, 0);
    for (usize k = 1; k < order.size(); ++k) ++dom_child_start[idom[order[k]]];
    for (u32 k = 0; k < n; ++k) dom_child_start[k + 1] += dom_child_start[k];
    dom_child.resize(dom_child_start[n]);
    for (usize k = order.size(); k-- > 1;) dom_child[--dom_child_start[idom[order[k]]]] = order[k];
    dom_pre.assign(n, none);
    dom_post.assign(n, none);
    u32 clock = 0;
    stack.clear();
    if (n) {
        stack.push_back({0, dom_child_start[0]});
        dom_pre[0] = clock++;
    }
    while (!stack.empty()) {
        auto& [b, k] = stack.back();
        if (k < dom_child_start[b + 1]) {
            u32 c = dom_child[k++];
            dom_pre[c] = clock++;
            stack.push_back({c, dom_child_start[c]});
        } else {
            dom_post[b] = clock++;
            stack.pop_back();
        }
    }
    reducible = true;
    for (u32 b : order)
        for (u32 k = 0; k < succ_count(b); ++k)
            if (u32 s = succ_begin(b)[k]; retreating(b, s) && !dominates(s, b)) reducible = false;
}

}
