// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"

namespace Ftl::Backend {

struct FlowGraph {
    static constexpr u32 none = ~0u;
    Vec<u32> succ_start, succ;
    Vec<u32> order;
    Vec<u32> rpo;
    Vec<u32> idom;
    Vec<u32> dom_child_start, dom_child;
    Vec<u32> dom_pre, dom_post;
    bool reducible = true;

    void build(const IR::Function& f);
    void analyze();
    [[nodiscard]] usize size() const { return rpo.size(); }
    [[nodiscard]] bool reached(u32 b) const { return rpo[b] != none; }
    [[nodiscard]] bool dominates(u32 a, u32 b) const { return dom_pre[a] <= dom_pre[b] && dom_post[b] <= dom_post[a]; }
    [[nodiscard]] bool retreating(u32 from, u32 to) const { return rpo[to] <= rpo[from]; }
    [[nodiscard]] const u32* succ_begin(u32 b) const { return succ.data() + succ_start[b]; }
    [[nodiscard]] u32 succ_count(u32 b) const { return succ_start[b + 1] - succ_start[b]; }
};

}
