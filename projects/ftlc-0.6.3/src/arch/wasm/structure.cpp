// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "arch/wasm/structure.h"

#include <cstdarg>
#include <cstdlib>
#include <fcntl.h>
#include <unistd.h>

#include "backend/flowgraph.h"

namespace Ftl::Wasm {

using Backend::FlowGraph;

namespace {

[[nodiscard]] bool has_phis(const IR::Function& f, u32 b) {
    const Vec<IR::Inst*>& insts = f.blocks[b]->insts;
    return !insts.empty() && insts[0]->op == IR::Op::Phi;
}
[[nodiscard]] IR::Op term_op(const IR::Function& f, u32 b) {
    const IR::Inst* t = f.blocks[b]->terminator();
    if (!t || !IR::is_terminator(t->op))
        fatal("internal: wasm structure: {}: a block without a terminator", f.name);
    return t->op;
}

struct Emitter {
    static constexpr u32 none = ~0u;
    struct Label {
        Ev ev;
        u32 block;
    };
    Structured& s;
    Vec<Label> labels;
    bool drop_fallthroughs = false;
    u32 trailing_ends = 0;
    Vec<u32> block_at, loop_at;

    [[nodiscard]] Vec<u32>& positions(Ev ev) { return ev == Ev::Loop ? loop_at : block_at; }

    void event(Ev ev, u32 a = 0, u32 b = 0, bool negate = false) {
        s.events.push_back({ev, negate, a, b});
        trailing_ends = 0;
    }
    void open(Ev ev, u32 a, u32 label_block, bool negate = false) {
        event(ev, a, 0, negate);
        labels.push_back({ev, label_block});
        if (label_block != none) {
            Vec<u32>& at = positions(ev);
            if (at.size() <= label_block) at.resize(label_block + 1, none);
            at[label_block] = u32(labels.size() - 1);
        }
        s.max_depth = max(s.max_depth, u32(labels.size()));
    }
    void close() {
        Vec<Event>& ev = s.events;
        if (drop_fallthroughs && labels.back().ev != Ev::Loop && ev.size() > trailing_ends) {
            Event& last = ev[ev.size() - 1 - trailing_ends];
            if (last.ev == Ev::Br && last.a == trailing_ends) ev.erase(ev.end() - 1 - trailing_ends);
        }
        ev.push_back({Ev::End, false, 0, 0});
        ++trailing_ends;
        if (labels.back().block != none) positions(labels.back().ev)[labels.back().block] = none;
        labels.pop_back();
    }
    [[nodiscard]] u32 depth(Ev ev, u32 block) const {
        const Vec<u32>& at = ev == Ev::Loop ? loop_at : block_at;
        if (block < at.size() && at[block] != none) return u32(labels.size() - 1 - at[block]);
        fatal("internal: wasm structure: no enclosing label for block %u", block);
    }
};

void close_function(Structured& s) {
    if (!s.events.empty() && s.events.back().ev == Ev::End) s.events.push_back({Ev::Unreachable, false, ~0u, 0});
}

Structured dispatch_loop(const IR::Function& f, const FlowGraph& g, bool setjmp_segments = false) {
    Structured s;
    s.dispatch = true;
    Emitter e{s, {}};
    u32 n = u32(g.order.size()), head = g.order[0];
    auto cuts = [&](u32 b) {
        u32 c = 0;
        if (setjmp_segments)
            for (const IR::Inst* i : f.blocks[b]->insts) c += is_setjmp_call(i);
        return c;
    };
    Vec<u32> first(n);
    for (u32 k = 0; k < n; ++k) first[k] = s.states, s.states += 1 + cuts(g.order[k]);
    e.event(Ev::SetState, 0);
    e.open(Ev::Loop, head, head);
    for (u32 k = n; k-- > 0;) {
        for (u32 j = cuts(g.order[k]); j-- > 0;) e.open(Ev::Block, g.order[k], Emitter::none);
        e.open(Ev::Block, g.order[k], g.order[k]);
    }
    u32 base = u32(s.table.size());
    for (u32 k = 0; k < s.states; ++k) s.table.push_back(k);
    e.event(Ev::BrTable, state_local, base);
    auto edge = [&](u32 b, u32 k) {
        u32 t = g.succ_begin(b)[k];
        if (has_phis(f, t)) e.event(Ev::Copies, b, k);
        e.event(Ev::SetState, first[g.rpo[t]]);
        e.event(Ev::Br, e.depth(Ev::Loop, head));
    };
    for (u32 b : g.order) {
        e.close();
        if (u32 c = cuts(b)) {
            u32 j = 0;
            for (const IR::Inst* i : f.blocks[b]->insts)
                if (is_setjmp_call(i)) s.resume.push_back({i, first[g.rpo[b]] + 1 + j++});
            e.event(Ev::Code, b, 1);
            for (u32 k = 1; k <= c; ++k) {
                e.close();
                e.event(Ev::Code, b, k + 1);
            }
        } else
            e.event(Ev::Code, b);
        switch (term_op(f, b)) {
            case IR::Op::Br: edge(b, 0); break;
            case IR::Op::CondBr:
                e.open(Ev::If, b, Emitter::none);
                edge(b, 0);
                e.event(Ev::Else);
                edge(b, 1);
                e.close();
                break;
            case IR::Op::Switch: {
                u32 m = g.succ_count(b);
                for (u32 k = m; k-- > 0;) e.open(Ev::Block, Emitter::none, Emitter::none);
                u32 at = u32(s.table.size());
                for (u32 k = 0; k < m; ++k) s.table.push_back(k);
                e.event(Ev::BrTable, b, at);
                for (u32 k = 0; k < m; ++k) {
                    e.close();
                    edge(b, k);
                }
                break;
            }
            case IR::Op::Ret: e.event(Ev::Return, b); break;
            default: e.event(Ev::Unreachable, b); break;
        }
    }
    e.close();
    close_function(s);
    return s;
}

struct Dispatchers {
    u32 real = 0, states = 0;
    Vec<u32> state_of;
    Vec<Vec<u32>> node_states;
    FlowGraph v;

    bool build(const FlowGraph& g) {
        real = u32(g.size());
        Vec<Vec<u32>> adj(real);
        for (u32 b : g.order) adj[b].assign(g.succ_begin(b), g.succ_begin(b) + g.succ_count(b));
        state_of.assign(real, Emitter::none);
        Vec<Vec<u32>> regions{g.order}, comps;
        while (!regions.empty()) {
            Vec<u32> region = std::move(regions.back());
            regions.pop_back();
            components(adj, region, comps);
            for (Vec<u32>& c : comps) {
                Vec<u8> inside(adj.size(), 0);
                for (u32 x : c) inside[x] = 1;
                Vec<u32> entries;
                for (u32 x : c)
                    if (x == 0) entries.push_back(x);
                for (u32 p = 0; p < adj.size(); ++p)
                    if (!inside[p])
                        for (u32 t : adj[p])
                            if (inside[t] && !contains(entries, t))
                                entries.push_back(t);
                if (entries.size() == 1) {
                    std::erase(c, entries[0]);
                    regions.push_back(std::move(c));
                    continue;
                }
                u32 node = u32(adj.size());
                Vec<u32> st;
                for (u32 e : entries) {
                    if (state_of[e] == Emitter::none) state_of[e] = states++;
                    st.push_back(state_of[e]);
                }
                for (Vec<u32>& out : adj)
                    for (u32& t : out)
                        if (t < real && contains(entries, t)) t = node;
                adj.push_back(std::move(entries));
                node_states.push_back(std::move(st));
                regions.push_back(std::move(c));
            }
        }
        if (node_states.empty()) return false;
        v.succ_start.assign(adj.size() + 1, 0);
        v.succ.clear();
        for (u32 k = 0; k < adj.size(); ++k) {
            v.succ.insert(v.succ.end(), adj[k].begin(), adj[k].end());
            v.succ_start[k + 1] = u32(v.succ.size());
        }
        v.analyze();
        return v.reducible;
    }

private:
    static void components(const Vec<Vec<u32>>& adj, const Vec<u32>& nodes, Vec<Vec<u32>>& out) {
        out.clear();
        constexpr u32 none = Emitter::none;
        Vec<u32> index(adj.size(), none), low(adj.size(), 0);
        Vec<u8> in(adj.size(), 0), on(adj.size(), 0);
        for (u32 x : nodes) in[x] = 1;
        Vec<u32> stack;
        Vec<Pair<u32, u32>> calls;
        u32 clock = 0;
        for (u32 root : nodes) {
            if (index[root] != none) continue;
            calls.push_back({root, 0});
            index[root] = low[root] = clock++;
            stack.push_back(root);
            on[root] = 1;
            while (!calls.empty()) {
                auto& [x, k] = calls.back();
                if (k < adj[x].size()) {
                    u32 t = adj[x][k++];
                    if (!in[t]) continue;
                    if (index[t] == none) {
                        index[t] = low[t] = clock++;
                        stack.push_back(t);
                        on[t] = 1;
                        calls.push_back({t, 0});
                    } else if (on[t]) {
                        low[x] = min(low[x], index[t]);
                    }
                    continue;
                }
                u32 done = x;
                calls.pop_back();
                if (!calls.empty()) low[calls.back().first] = min(low[calls.back().first], low[done]);
                if (low[done] != index[done]) continue;
                Vec<u32> comp;
                u32 y;
                do {
                    y = stack.back();
                    stack.pop_back();
                    on[y] = 0;
                    comp.push_back(y);
                } while (y != done);
                bool cycle = comp.size() > 1 || contains(adj[done], done);
                if (cycle) out.push_back(std::move(comp));
            }
        }
    }
};

class DominatorStructurer {
public:
    DominatorStructurer(const IR::Function& f, const FlowGraph& real, const Dispatchers* d, const Vec<u8>* early, Structured& s)
        : f_(f), real_(real), g_(d ? d->v : real), d_(d), early_(early), e_{s, {}} {
        e_.drop_fallthroughs = true;
        const FlowGraph& g = g_;
        u32 n = u32(g.size());
        forward_in_.assign(n, 0);
        header_.assign(n, 0);
        for (u32 b : g.order)
            for (u32 k = 0; k < g.succ_count(b); ++k) {
                u32 t = g.succ_begin(b)[k];
                if (g.retreating(b, t)) header_[t] = 1;
                else ++forward_in_[t];
            }
        merge_start_.assign(n + 1, 0);
        for (u32 x = 0; x < n; ++x) {
            for (u32 j = g.dom_child_start[x + 1]; j-- > g.dom_child_start[x];)
                if (merge(g.dom_child[j])) merge_children_.push_back(g.dom_child[j]);
            merge_start_[x + 1] = u32(merge_children_.size());
        }
    }
    void run() {
        if (d_) e_.s.states = d_->states;
        tasks_.push_back({g_.order[0], 0, Task::Tree});
        while (!tasks_.empty()) {
            Task t = tasks_.back();
            tasks_.pop_back();
            step(t);
        }
        close_function(e_.s);
    }

private:
    struct Task {
        enum Kind : u8 { Tree, Within, Close, Branch, BrIf, If, Copies };
        u32 x, k;
        Kind kind;
        bool negate = false;
    };
    const IR::Function& f_;
    const FlowGraph& real_;
    const FlowGraph& g_;
    const Dispatchers* d_;
    const Vec<u8>* early_;
    Emitter e_;
    Vec<u32> forward_in_;
    Vec<u8> header_;
    Vec<Task> tasks_;
    Vec<u32> merge_start_, merge_children_;
    Vec<u32> landing_, slot_;

    [[nodiscard]] bool merge(u32 b) const { return forward_in_[b] >= 2; }
    [[nodiscard]] u32 target(u32 x, u32 k) const { return g_.succ_begin(x)[k]; }
    [[nodiscard]] bool real(u32 x) const { return x < real_.size(); }
    [[nodiscard]] bool copies(u32 x, u32 k) const { return real(x) && has_phis(f_, real_.succ_begin(x)[k]); }
    [[nodiscard]] bool sets_state(u32 x, u32 k) const { return real(x) && target(x, k) != real_.succ_begin(x)[k]; }
    [[nodiscard]] bool labeled(u32 x, u32 t) const { return g_.retreating(x, t) || merge(t); }
    [[nodiscard]] bool plain_jump(u32 x, u32 k) const {
        return !copies(x, k) && !sets_state(x, k) && labeled(x, target(x, k));
    }
    [[nodiscard]] bool early_jump(u32 x, u32 k) const {
        return early_ && real(x) && ((*early_)[x] >> k & 1) && copies(x, k) && !sets_state(x, k)
            && labeled(x, target(x, k));
    }
    [[nodiscard]] u32 jump_depth(u32 x, u32 t) const {
        return g_.retreating(x, t) ? e_.depth(Ev::Loop, t) : e_.depth(Ev::Block, t);
    }
    [[nodiscard]] u32 merge_child(u32 x, u32 k) const {
        return merge_start_[x] + k < merge_start_[x + 1] ? merge_children_[merge_start_[x] + k] : Emitter::none;
    }
    void push(Task::Kind kind, u32 x, u32 k = 0, bool negate = false) { tasks_.push_back({x, k, kind, negate}); }

    void step(const Task& t) {
        switch (t.kind) {
            case Task::Tree:
                if (header_[t.x]) {
                    e_.open(Ev::Loop, t.x, t.x);
                    push(Task::Close, 0);
                }
                push(Task::Within, t.x, 0);
                break;
            case Task::Within:
                if (u32 y = merge_child(t.x, t.k); y != Emitter::none) {
                    e_.open(Ev::Block, y, y);
                    push(Task::Tree, y);
                    push(Task::Close, 0);
                    push(Task::Within, t.x, t.k + 1);
                } else if (real(t.x)) {
                    e_.event(Ev::Code, t.x);
                    terminator(t.x);
                } else {
                    dispatch(t.x);
                }
                break;
            case Task::Close: e_.close(); break;
            case Task::If: e_.open(Ev::If, t.x, Emitter::none, t.negate); break;
            case Task::BrIf: e_.event(Ev::BrIf, jump_depth(t.x, target(t.x, t.k)), t.x, t.negate); break;
            case Task::Copies: e_.event(Ev::Copies, t.x, t.k, true); break;
            case Task::Branch: {
                u32 to = target(t.x, t.k);
                if (copies(t.x, t.k)) e_.event(Ev::Copies, t.x, t.k);
                if (sets_state(t.x, t.k)) e_.event(Ev::SetState, d_->state_of[real_.succ_begin(t.x)[t.k]]);
                if (labeled(t.x, to)) e_.event(Ev::Br, jump_depth(t.x, to));
                else push(Task::Tree, to);
                break;
            }
        }
    }
    void terminator(u32 x) {
        switch (term_op(f_, x)) {
            case IR::Op::Br: push(Task::Branch, x, 0); break;
            case IR::Op::CondBr: {
                auto back = [&](u32 k) { return early_jump(x, k) && g_.retreating(x, target(x, k)); };
                u32 k = back(0)        ? 0
                    : back(1)          ? 1
                    : plain_jump(x, 0) ? 0
                    : plain_jump(x, 1) ? 1
                    : early_jump(x, 0) ? 0
                    : early_jump(x, 1) ? 1
                                       : 2;
                if (k < 2) {
                    push(Task::Branch, x, 1 - k);
                    push(Task::BrIf, x, k, k == 1);
                    if (copies(x, k)) push(Task::Copies, x, k);
                } else {
                    u32 in = !labeled(x, target(x, 0)) && labeled(x, target(x, 1)) ? 1 : 0;
                    push(Task::Branch, x, 1 - in);
                    push(Task::Close, 0);
                    push(Task::Branch, x, in);
                    push(Task::If, x, 0, in == 1);
                }
                break;
            }
            case IR::Op::Switch: {
                u32 m = g_.succ_count(x);
                slot_.resize(m);
                for (u32 k = 0; k < m; ++k) slot_[k] = k;
                table(x, x);
                break;
            }
            case IR::Op::Ret: e_.event(Ev::Return, x); break;
            default: e_.event(Ev::Unreachable, x); break;
        }
    }
    void dispatch(u32 x) {
        const Vec<u32>& st = d_->node_states[x - real_.size()];
        slot_.assign(d_->states, 0);
        for (u32 k = 0; k < st.size(); ++k) slot_[st[k]] = k;
        table(x, state_local);
    }
    void table(u32 x, u32 on) {
        u32 m = g_.succ_count(x);
        Vec<u32>& landing = landing_;
        landing.assign(m, Emitter::none);
        u32 count = 0;
        for (u32 k = 0; k < m; ++k)
            if (!plain_jump(x, k)) landing[k] = count++;
        for (u32 j = 0; j < count; ++j) e_.open(Ev::Block, Emitter::none, Emitter::none);
        Structured& s = e_.s;
        u32 at = u32(s.table.size());
        for (u32 k : slot_) {
            s.table.push_back(landing[k] != Emitter::none ? landing[k] : jump_depth(x, target(x, k)));
        }
        e_.event(Ev::BrTable, on, at);
        for (u32 k = m; k-- > 0;)
            if (landing[k] != Emitter::none) {
                push(Task::Branch, x, k);
                push(Task::Close, 0);
            }
    }
};

}

Structured structure_setjmp(const IR::Function& f) {
    FlowGraph g;
    g.build(f);
    return dispatch_loop(f, g, true);
}

Structured structure(const IR::Function& f, const Vec<u8>* early) {
    Structured s;
    if (IR::Op t = term_op(f, 0); f.blocks.size() == 1 && (t == IR::Op::Ret || t == IR::Op::Unreachable)) {
        s.events = {{Ev::Code, false, 0, 0}, {t == IR::Op::Ret ? Ev::Return : Ev::Unreachable, false, 0, 0}};
        return s;
    }
    thread_local FlowGraph g;
    g.build(f);
    if (g.reducible) {
        DominatorStructurer(f, g, nullptr, early, s).run();
        return s;
    }
    Dispatchers d;
    if (!d.build(g)) return dispatch_loop(f, g);
    DominatorStructurer(f, g, &d, early, s).run();
    return s;
}

}
