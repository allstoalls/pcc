// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"

namespace Ftl::IR {

usize pred_index(const Block* b, const Block* p) {
    for (usize k = 0; k < b->preds.size(); ++k)
        if (b->preds[k] == p) return k;
    return SIZE_MAX;
}

void remove_pred(Block* b, Block* pred) {
    auto it = find(b->preds, pred);
    if (it == b->preds.end()) return;
    usize k = usize(it - b->preds.begin());
    b->preds.erase(it);
    for (Inst* i : b->phis()) erase_operand(i, k);
}

bool remove_unreachable(Function& f) {
    bool known = f.reach_epoch == f.cfg_epoch
        || (f.reach_cuts == f.succ_cuts && f.reach_blocks == u32(f.blocks.size()));
    if (known && !verify_enabled()) {
        number_blocks(f);
        f.reach_epoch = f.cfg_epoch;
        return false;
    }
    Marks<struct Reach> seen_t(f.blocks.size() + 1);
    thread_local Vec<Block*> stack;
    usize nb = f.blocks.size();
    if (stack.size() < nb + 1) stack.resize(nb + 1);
    u8* seen = seen_t.m;
    const u8 g = seen_t.g;
    Block** bottom = stack.data();
    Block** end = bottom;
    number_blocks(f);
    *end++ = f.blocks[0];
    seen[0] = g;
    for (Block** p = bottom; p != end; ++p)
        for (Block* s : (*p)->succs)
            if (seen[s->id] != g) {
                seen[s->id] = g;
                *end++ = s;
            }
    if (usize(end - bottom) == nb) {
        f.reach_epoch = f.cfg_epoch;
        f.reach_cuts = f.succ_cuts, f.reach_blocks = u32(f.blocks.size());
        return false;
    }
    if (known)
        fatal("ir verify: {}: unreachable blocks at a current reach epoch (a CFG edit did not bump it)",
              f.name);
    usize w = 0;
    for (Block* b : f.blocks)
        if (seen[b->id] == g)
            f.blocks[w++] = b;
        else
            for (Block* s : b->succs)
                if (seen[s->id] == g) remove_pred(s, b);
    f.blocks.resize(w);
    f.cfg_changed();
    f.reach_epoch = f.cfg_epoch;
    f.reach_cuts = f.succ_cuts, f.reach_blocks = u32(f.blocks.size());
    number_blocks(f);
    return true;
}

void count_operand_uses(const Function& f, Vec<u32>& uses, usize spare) {
    uses.assign(usize(f.next_id) + spare, 0);
    u32* cnt = uses.data();
    for (const Inst* i : insts_of(f)) {
        const Inst* const* p = i->ops.data();
        usize n = i->ops.size();
        if (n == 0) continue;
        ++cnt[p[0]->id];
        if (n == 1) continue;
        ++cnt[p[1]->id];
        for (usize k = 2; k < n; ++k) ++cnt[p[k]->id];
    }
}

void count_operand_uses(Function& f, Vec<u32>& uses, Vec<Inst*>& last_user) {
    uses.assign(usize(f.next_id), 0);
    last_user.assign(usize(f.next_id), nullptr);
    for (Inst* i : insts_of(f))
        for (const Inst* o : i->ops) ++uses[o->id], last_user[o->id] = i;
}

bool has_cycle(const Function& f, bool unreached_too) {
    usize nb = f.blocks.size(), seen = 1;
    Scratch<Vec<u8>> state;
    Scratch<Vec<Pair<const Block*, usize>>> st;
    state.assign(nb, 0);
    st.clear();
    st.push_back({f.blocks[0], 0});
    state[0] = 1;
    while (!st.empty()) {
        auto& [b, k] = st.back();
        if (k == b->succs.size()) {
            state[b->id] = 2;
            st.pop_back();
            continue;
        }
        const Block* s = b->succs[k++];
        if (state[s->id] == 1) return true;
        if (!state[s->id]) state[s->id] = 1, ++seen, st.push_back({s, 0});
    }
    return unreached_too && seen != nb;
}

void drop_dead(Function& f) {
    for (Block* b : f.blocks) b->erase_if([](Inst* i) { return i->dead; });
}

Inst* clone_inst(Function& f, const Inst* i) {
    Inst* c = f.new_inst(i->op, i->ty);
    usize head = usize(reinterpret_cast<const char*>(&i->id) - reinterpret_cast<const char*>(i));
    std::memcpy(static_cast<void*>(c), static_cast<const void*>(i), head);
    c->dead = false;
    c->imm = i->imm;
    return c;
}

Inst* clone_mapped(Function& f, const Inst* i, Block* to, ValueMap& vm) {
    Inst* c = clone_inst(f, i);
    for (Inst* o : i->ops) c->ops.push_back(vm.get(o));
    to->append(c);
    vm.set(i, c);
    return c;
}

void clone_region(Function& f, const Vec<Block*>& body, Vec<Block*>& bmap, ValueMap& vm, const Block* skip_phis) {
    for (const Block* x : body) bmap[x->id] = f.new_block();
    auto blk = [&](Block* b) {
        usize k = usize(b->id);
        return k < bmap.size() && bmap[k] ? bmap[k] : b;
    };
    for (const Block* x : body) {
        Block* nb = bmap[x->id];
        nb->insts.reserve(x->insts.size());
        nb->count = x->count;
        for (const Inst* i : x->insts) {
            if (x == skip_phis && i->op == Op::Phi) continue;
            Inst* c = clone_inst(f, i);
            c->ops = i->ops;
            nb->append(c);
            vm.set(i, c);
        }
    }
    for (const Block* x : body) {
        Block* nb = bmap[x->id];
        for (Inst* c : nb->insts)
            edit_ops(c, [&](OpList& ops) {
                for (Inst*& o : ops) o = vm.get(o);
            });
        BlockList preds, succs;
        for (Block* p : x->preds) preds.push_back(blk(p));
        for (Block* s : x->succs) succs.push_back(blk(s));
        nb->preds = preds;
        nb->succs = succs;
    }
}

void loop_body(const Vec<Block*>& from, Vec<Block*>& body, Vec<u8>& mark) {
    Scratch<Vec<Block*>> work;
    work.assign(from.begin(), from.end());
    while (!work.empty()) {
        Block* x = take_back(work);
        if (mark[x->id]) continue;
        mark[x->id] = 1;
        body.push_back(x);
        for (Block* p : x->preds)
            if (!mark[p->id]) work.push_back(p);
    }
}

void UseLists::build(const Function& f) {
    usize n = usize(f.next_id);
    count_operand_uses(f, start, 1);
    u32* st = start.data();
    for (usize k = 0; k < n; ++k) st[k + 1] += st[k];
    list.resize(st[n]);
    Inst** to = list.data();
    for (usize bi = f.blocks.size(); bi-- > 0;) {
        const Vec<Inst*>& insts = f.blocks[bi]->insts;
        for (usize ii = insts.size(); ii-- > 0;) {
            Inst* i = insts[ii];
            for (usize k = i->ops.size(); k-- > 0;) to[--st[i->ops[k]->id]] = i;
        }
    }
}

namespace {

struct AnalysisSnapshot {
    Vec<Block*> order, idom;
    Vec<i32> id, rpo, depth;
    Vec<BlockList> kids;
    explicit AnalysisSnapshot(const Function& f) : order(f.blocks) {
        for (const Block* b : f.blocks) {
            id.push_back(b->id);
            idom.push_back(b->idom);
            rpo.push_back(b->rpo);
            depth.push_back(b->loop_depth);
            kids.push_back(b->dom_children);
        }
    }
    [[nodiscard]] bool same(const AnalysisSnapshot& o) const {
        return order == o.order && id == o.id && idom == o.idom && rpo == o.rpo && depth == o.depth && kids == o.kids;
    }
};

void compute_rpo_now(Function& f);
void compute_dominators_now(Function& f);
void compute_loop_depth_now(Function& f);

bool analysis_is_current(Function& f, u32& stamp, void (*compute)(Function&), const char* what) {
    if (stamp != f.cfg_epoch) return false;
    if (verify_enabled()) {
        AnalysisSnapshot before(f);
        compute(f);
        if (!before.same(AnalysisSnapshot(f)))
            fatal("ir verify: {}: {} stale at a current cfg_epoch (a CFG edit did not bump it)", f.name, what);
    }
    return true;
}

}

void compute_rpo(Function& f) {
    if (analysis_is_current(f, f.rpo_epoch, compute_rpo_now, "the RPO")) return;
    compute_rpo_now(f);
    f.rpo_epoch = f.cfg_epoch;
}

void compute_dominators(Function& f) {
    if (analysis_is_current(f, f.dom_epoch, compute_dominators_now, "the dominator tree")) return;
    compute_dominators_now(f);
    f.dom_epoch = f.cfg_epoch;
}

void compute_loop_depth(Function& f) {
    if (analysis_is_current(f, f.loop_epoch, compute_loop_depth_now, "the loop depths")) return;
    if (f.dom_epoch != f.cfg_epoch || f.rpo_epoch != f.cfg_epoch)
        fatal("internal: ir: {}: loop depths asked for with a stale RPO / dominator tree (compute them first)",
              f.name);
    compute_loop_depth_now(f);
    f.loop_epoch = f.cfg_epoch;
}

namespace {

void compute_rpo_now(Function& f) {
    usize nb = f.blocks.size();
    number_blocks(f);
    Vec<Block*> order(nb, nullptr);
    Marks<struct Rpo> state_t(nb);
    thread_local Vec<Pair<Block*, usize>> stack;
    if (stack.size() < nb) stack.resize(nb);
    u8* state = state_t.m;
    const u8 g = state_t.g;
    Pair<Block*, usize>* top = stack.data();
    Pair<Block*, usize>* bottom = top;
    Block** out = order.data() + nb;
    *top = {f.blocks[0], 0};
    state[0] = g;
    for (;;) {
        Block* b = top->first;
        usize k = top->second;
        if (k < b->succs.size()) {
            Block* s = b->succs[k];
            if (f.profiled && b->succs.size() == 2 && measured_share(f, b, b->succs[0]) > 0.5f) s = b->succs[1 - k];
            top->second = k + 1;
            if (state[s->id] != g) {
                state[s->id] = g;
                *++top = {s, 0};
            }
        } else {
            *--out = b;
            if (top == bottom) break;
            --top;
        }
    }
    if (out != order.data()) {
        for (Block* b : f.blocks)
            if (state[b->id] != g) {
                b->rpo = -1;
                for (Block* s : b->succs) remove_pred(s, b);
            }
        order.erase(order.begin(), order.begin() + (out - order.data()));
    }
    if (!equal(order, f.blocks)) f.cfg_changed();
    f.blocks = std::move(order);
    for (usize i = 0; i < f.blocks.size(); ++i) {
        f.blocks[i]->id = i32(i);
        f.blocks[i]->rpo = i32(i);
    }
}

void compute_dominators_now(Function& f) {
    usize nb = f.blocks.size();
    Block* const* blocks = f.blocks.data();
    bool settled = true;
    for (usize i = 0; i < nb; ++i) {
        Block* b = blocks[i];
        b->idom = nullptr;
        b->dom_children.clear();
        settled &= b->rpo == i32(i);
    }
    Block* entry = blocks[0];
    entry->idom = entry;
    bool retreating = false;
    Vec<u32> walked;
    auto seen = [&](const Block* x, usize join) {
        return exchange(walked[x->rpo], u32(join)) == join;
    };
    for (usize i = 1; i < nb; ++i) {
        Block* b = blocks[i];
        Block* nd = nullptr;
        for (Block* p : b->preds) {
            if (!p->idom) {
                retreating = true;
                continue;
            }
            if (nd && settled && b->preds.size() > 8) {
                if (walked.empty()) walked.assign(nb, 0);
                while (p->rpo > nd->rpo && !seen(p, i)) p = p->idom;
                if (p->rpo > nd->rpo) continue;
            }
            nd = nd ? common_dominator(p, nd) : p;
        }
        b->idom = nd;
    }
    if (retreating && settled)
        for (usize i = 1; i < nb && settled; ++i) {
            Block* b = blocks[i];
            for (Block* p : b->preds)
                if (p->rpo >= b->rpo && !dominates(b, p)) {
                    settled = false;
                    break;
                }
        }
    for (bool changed = !settled; changed;) {
        changed = false;
        for (usize i = 1; i < nb; ++i) {
            Block* b = blocks[i];
            Block* nd = nullptr;
            for (Block* p : b->preds) {
                if (!p->idom) continue;
                nd = nd ? common_dominator(p, nd) : p;
            }
            if (nd != b->idom) {
                b->idom = nd;
                changed = true;
            }
        }
    }
    for (usize i = 1; i < nb; ++i) blocks[i]->idom->dom_children.push_back(blocks[i]);
    ++f.dom_trees;
}

}

void number_dominators(Function& f) {
    bool current = f.numbered_tree == f.dom_trees;
    if (current && !verify_memos()) return;
    Vec<Pair<i32, i32>> was;
    for (Block* b : f.blocks) {
        if (current) was.push_back({b->dom_pre, b->dom_post});
        b->dom_pre = b->dom_post = -1;
    }
    Scratch<Vec<Pair<Block*, usize>>> dfs;
    i32 t = 0;
    f.blocks[0]->dom_pre = t++;
    dfs.push_back({f.blocks[0], 0});
    while (!dfs.empty()) {
        auto& [x, k] = dfs.back();
        if (k < x->dom_children.size()) {
            Block* c = x->dom_children[k++];
            c->dom_pre = t++;
            dfs.push_back({c, 0});
        } else {
            x->dom_post = t++;
            dfs.pop_back();
        }
    }
    f.numbered_tree = f.dom_trees;
    for (usize k = 0; k < was.size(); ++k)
        if (was[k] != Pair<i32, i32>{f.blocks[k]->dom_pre, f.blocks[k]->dom_post})
            fatal("internal: {}: stale dominator numbers", f.name);
}

thread_local BodyFreeLists body_free_lists;

void release_body(Function& f) {
    BodyFreeLists& fl = body_free_lists;
    for (Block* b : f.blocks) {
        for (Inst* i : b->insts) {
            i->ops.release();
#ifdef FTLC_ASAN_ARENA
            std::free(i);
#else
            *reinterpret_cast<Inst**>(i) = fl.insts;
            fl.insts = i;
#endif
        }
        b->~Block();
#ifdef FTLC_ASAN_ARENA
        std::free(b);
#else
        *reinterpret_cast<Block**>(b) = fl.blocks;
        fl.blocks = b;
#endif
    }
    Vec<Block*>().swap(f.blocks);
}

bool runs_on_entry(const Block* x, const Block* h, const Vec<Block*>& body, const Vec<Block*>& latches,
                   const Vec<Block*>& exiting, Vec<u8>& stops) {
    if (!dominates_all(x, exiting) || !dominates_all(x, latches)) return false;
    if (stops.empty()) {
        i32 n = 0;
        for (const Block* b : body) n = max(n, b->id + 1);
        stops.assign(usize(n), 0);
        for (const Block* b : body) {
            for (const Inst* i : b->insts)
                stops[b->id] |= may_not_return(i);
            if (b != h)
                for (const Block* p : b->preds) stops[b->id] |= is_back_edge(b, p);
        }
    }
    for (const Block* y : body)
        if (y != x && stops[y->id] && !dominates(x, y)) return false;
    return true;
}

bool runs_first(const Inst* l, const Block* h, const Vec<Block*>& body, const Vec<Block*>& latches,
                const Vec<Block*>& exiting, Vec<u8>& stops) {
    const auto& v = l->block->insts;
    return std::none_of(v.begin(), find(v, l), may_not_return)
        && runs_on_entry(l->block, h, body, latches, exiting, stops);
}

bool dominates_all(const Block* a, const Vec<Block*>& bs) {
    return std::ranges::all_of(bs, [a](const Block* b) { return dominates(a, b); });
}

bool dominates(const Block* a, const Block* b) {
    while (b != a) {
        if (b->idom == b || !b->idom) return false;
        b = b->idom;
    }
    return true;
}

bool is_back_edge(const Block* h, const Block* p) { return (p == h || p->rpo > h->rpo) && dominates(h, p); }

void loop_entries(const Block* h, Vec<Block*>& latches, Vec<Block*>& outside) {
    latches.clear(), outside.clear();
    for (Block* p : h->preds) (is_back_edge(h, p) ? latches : outside).push_back(p);
}

bool any_single_entry_loop(const Function& f) {
    for (const Block* h : f.blocks) {
        usize latches = 0, outside = 0;
        for (const Block* p : h->preds) ++(is_back_edge(h, p) ? latches : outside);
        if (latches && outside == 1) return true;
    }
    return false;
}

bool self_loop(Block* b, CountedLoop& c, bool need_jump_pre) {
    if (b->preds.size() != 2 || b->succs.size() != 2 || b->succs[0] != b || b->succs[1] == b) return false;
    Inst* t = b->terminator();
    if (t->op != Op::CondBr) return false;
    c.body = b;
    c.exit = b->succs[1];
    c.back_idx = b->preds[0] == b ? 0 : 1;
    c.pre_idx = 1 - c.back_idx;
    c.pre = b->preds[c.pre_idx];
    return c.pre != b && (!need_jump_pre || c.pre->succs.size() == 1);
}

bool counted_self_loop(Block* b, CountedLoop& c, u64 cmps, bool need_jump_pre, bool const_bound) {
    if (!self_loop(b, c, need_jump_pre)) return false;
    Inst* t = b->terminator();
    c.cmp = t->ops[0];
    if (!(op_bit_lo(c.cmp->op) & cmps) || c.cmp->block != b) return false;
    c.next = c.cmp->ops[0];
    c.bound = c.cmp->ops[1];
    if (c.next->op != Op::Add || !c.next->ops[1]->is_const()
        || (c.bound->block == b && !(const_bound && c.bound->is_const())))
        return false;
    c.step = c.next->ops[1]->imm;
    c.iv = c.next->ops[0];
    if (c.iv->op != Op::Phi || c.iv->block != b || c.iv->ops[c.back_idx] != c.next) return false;
    c.start = c.iv->ops[c.pre_idx];
    return true;
}

void enter_guard(const CountedLoop& c, Block* g) {
    c.pre->succs.replace(c.body, g);
    g->preds = {c.pre};
}

Block* dedicated_preheader(Function& f, Block* h, Block* pre) {
    if (pre->succs.size() == 1) return pre;
    Block* ph = f.new_block();
    IRBuilder(f, ph).make(Op::Br, Ty::None);
    ph->count = min(pre->count, h->count);
    ph->preds = {pre};
    ph->succs = {h};
    pre->succs.replace(h, ph);
    h->preds.replace(pre, ph);
    ph->idom = pre;
    ph->rpo = pre->rpo;
    return ph;
}

Block* split_edge(Function& f, Block* b, usize k) {
    Block* s = b->succs[k];
    Block* mid = f.new_block();
    IRBuilder(f, mid).make(Op::Br, Ty::None);
    mid->count = min(b->count, s->count);
    mid->preds.push_back(b);
    mid->succs.push_back(s);
    s->preds.replace_first(b, mid);
    b->succs.set(k, mid);
    return mid;
}

void split_critical_edges(Function& f) {
    Vec<Block*> order;
    order.reserve(f.blocks.size() * 2);
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* b = f.blocks[bi];
        order.push_back(b);
        if (b->succs.size() < 2) continue;
        for (usize k = 0; k < b->succs.size(); ++k) {
            Block* s = b->succs[k];
            if (s->preds.size() < 2) continue;
            order.push_back(split_edge(f, b, k));
            f.blocks.pop_back();
        }
    }
    f.blocks = std::move(order);
    number_blocks(f);
}

void compact_ids(Function& f) {
    usize n = usize(f.next_id), live = 0;
    usize in_blocks = 0;
    for (Block* b : f.blocks) in_blocks += b->insts.size();
    if (in_blocks * 4 > n * 3) return;
    Vec<Inst*> by_id(n, nullptr);
    Inst** ids = by_id.data();
    auto add = [&](Inst* i) {
        if (i->id < 0 || usize(i->id) >= n) return false;
        Inst*& slot = ids[i->id];
        if (slot == i) return true;
        if (slot) return false;
        slot = i;
        ++live;
        return true;
    };
    for (Inst* i : insts_of(f)) {
        if (!add(i)) return;
        for (Inst* o : i->ops)
            if (!add(o)) return;
    }
    if (live * 4 > n * 3) return;
    i32 next = 0;
    if (!f.lines.empty()) [[unlikely]] {
        Vec<u32> lines(n, 0);
        for (usize k = 0; k < n; ++k)
            if (by_id[k]) lines[next++] = k < f.lines.size() ? f.lines[k] : 0;
        lines.resize(usize(next));
        if (lines.empty()) lines.push_back(0);
        f.lines = std::move(lines);
        next = 0;
    }
    auto renumber = [&](auto& by) {
        usize to = 0;
        for (usize k = 0; k < min(by.size(), n); ++k)
            if (by_id[k]) by[to++] = by[k];
        by.resize(to);
    };
    if constexpr (edit_stamps) renumber(f.inst_stamps);
#ifdef FTL_CHECKED
    renumber(f.inst_hashes);
    renumber(f.op_hashes);
    f.edits_checked_ids = 0;
#endif
    for (Inst* i : by_id)
        if (i) i->id = next++;
    f.next_id = next;
}

namespace {
void compute_loop_depth_now(Function& f) {
    for (Block* b : f.blocks) b->loop_depth = 0;
    auto retreating = [](const Block* h, const Block* p) { return p->rpo >= h->rpo; };
    auto first = find_if(f.blocks, [&](const Block* h) {
        return any_of(h->preds, [&](const Block* p) { return retreating(h, p); });
    });
    if (first == f.blocks.end()) return;
    number_dominators(f);
    if (verify_memos()) [[unlikely]]
        for (const Block* h : f.blocks)
            for (const Block* p : h->preds)
                if (h->dom_holds(p) != dominates(h, p) || (p->rpo < h->rpo && h->dom_holds(p)))
                    fatal("internal: {}: dominator intervals disagree with the idoms", f.name);
    Scratch<Vec<u8>> mark;
    Scratch<Vec<Block*>> latches, body;
    mark.assign(f.blocks.size(), 0);
    for (auto it = first; it != f.blocks.end(); ++it) {
        Block* h = *it;
        latches.clear();
        for (Block* p : h->preds)
            if (retreating(h, p) && h->dom_holds(p)) latches.push_back(p);
        if (latches.empty()) continue;
        loop_body(h, latches, body, mark);
        for (Block* x : body) ++x->loop_depth, mark[x->id] = 0;
    }
}
}

namespace {
[[maybe_unused]] bool unlikely_block(const Block* b) { return b->cold || (!b->insts.empty() && b->insts.back()->op == Op::Unreachable); }
[[maybe_unused]] f32 branch_weight(const Block* s) {
    if (unlikely_block(s)) return 1.0f / 16;
    if (s->hint_cold) return 0.625f;
    const Inst* t = s->terminator();
    return t && t->op == Op::Ret && s->preds.size() == 1 ? 0.25f : 1.0f;
}
f32 opcode_weight(const Block* b, usize j) {
    const Inst* t = b->terminator();
    if (!t || t->op != Op::CondBr || b->succs.size() != 2 || t->ops.empty()) return 1.0f;
    const Inst* c = t->ops[0];
    if (c->ops.size() != 2 || !c->ops[1]->is_const() || c->ops[0]->is_const() || c->ops[1]->imm != 0) return 1.0f;
    bool null = c->ops[0]->op == Op::Load && c->ops[0]->ty == Ty::I64;
    bool rare_true = c->op == Op::Slt || c->op == Op::Sle || (null && c->op == Op::Eq);
    bool rare_false = c->op == Op::Sgt || c->op == Op::Sge || (null && c->op == Op::Ne);
    return (j == 0 && rare_true) || (j == 1 && rare_false) ? 0.5f : 1.0f;
}
f32 succ_weight(const Block* b, usize j) { return b->succs[j]->branch_w * opcode_weight(b, j); }
bool measured_weights(const Function& f, const Block* b, f32 (&w)[2]) {
    if (b->succs.size() != 2 || b->succs[0]->loop_depth < b->loop_depth || b->succs[1]->loop_depth < b->loop_depth)
        return false;
    f32 m = measured_share(f, b, b->succs[0]);
    if (m < 0) return false;
    w[0] = max(m, 1.0f / 16), w[1] = max(1 - m, 1.0f / 16);
    return true;
}
}

f32 measured_share(const Function& f, const Block* b, const Block* s) {
    if (!f.profiled || b->count == 0 || b->succs.size() != 2 || b->succs[0] == b->succs[1]) return -1;
    auto edge = [&](const Block* x) {
        return x->preds.size() == 1 && (x->count > 0 || x->cold)
            ? min(f32(x->count) / f32(b->count), 1.0f)
            : -1.0f;
    };
    const Block* o = b->succs[0] == s ? b->succs[1] : b->succs[0];
    if (f32 e = edge(s); e >= 0) return e;
    if (f32 e = edge(o); e >= 0) return 1 - e;
    return -1;
}

f32 succ_share(const Function& f, const Block* b, const Block* s) {
    if (f32 w[2]; measured_weights(f, b, w)) return b->succs[0] == s ? w[0] : w[1];
    f32 sum = 0, mine = 0;
    for (usize j = 0; j < b->succs.size(); ++j)
        if (b->succs[j]->loop_depth >= b->loop_depth) {
            f32 w = succ_weight(b, j);
            sum += w;
            if (b->succs[j] == s) mine += w;
        }
    return sum > 0 ? mine / sum : 1.0f;
}

void compute_block_freq(Function& f) {
    usize nb = f.blocks.size();
    Vec<u32> succ_at(nb + 1, 0);
    for (Block* b : f.blocks) succ_at[b->id + 1] = u32(b->succs.size());
    for (usize k = 0; k < nb; ++k) succ_at[k + 1] += succ_at[k];
    Vec<u8> back(succ_at[nb], 0), header(nb, 0), done(nb, 0);
    Vec<i32> fwd_preds(nb, 0);
    for (Block* b : f.blocks) {
        b->freq = b->loop_freq = 0, b->branch_w = branch_weight(b);
        for (usize j = 0; j < b->succs.size(); ++j) {
            Block* s = b->succs[j];
            if (s->loop_depth > 0 && is_back_edge(s, b)) back[succ_at[b->id] + j] = 1, header[s->id] = 1;
            else ++fwd_preds[s->id];
        }
    }
    Vec<Block*> work{f.blocks[0]};
    f.blocks[0]->freq = f.blocks[0]->loop_freq = 1;
    while (!work.empty()) {
        Block* b = take_back(work);
        done[b->id] = 1;
        f32 qb = b->loop_freq = header[b->id] ? 1.0f : min(b->loop_freq, 1.0f);
        f32 fb = b->freq = min(b->freq, depth_weight(b->loop_depth));
        usize ns = b->succs.size();
        f32 w2[2] = {1, 1};
        if (ns == 2)
            for (usize j = 0; j < 2; ++j) w2[j] = succ_weight(b, j);
        const Inst* t = b->insts.empty() ? nullptr : b->insts.back();
        const f32* sw = t && t->op == Op::Switch && f.switches[t->imm].weights != ~0u
            ? f.switch_weights.data() + f.switches[t->imm].weights
            : nullptr;
        if (sw && ns == 2) w2[0] *= sw[0], w2[1] *= sw[1];
        if (ns == 2) (void)measured_weights(f, b, w2);
        auto weight = [&](usize j) {
            return ns == 2 ? w2[j] : ns == 1 ? 1.0f : succ_weight(b, j) * (sw ? sw[j] : 1.0f);
        };
        f32 sum = 0;
        for (usize j = 0; j < ns; ++j)
            if (b->succs[j]->loop_depth >= b->loop_depth) sum += weight(j);
        for (usize j = 0; j < ns; ++j) {
            Block* s = b->succs[j];
            if (back[succ_at[b->id] + j]) continue;
            f32 share = s->loop_depth >= b->loop_depth && sum > 0 ? weight(j) / sum : 1.0f;
            s->loop_freq += qb * share;
            int dd = std::clamp(s->loop_depth - b->loop_depth, -6, 6);
            s->freq += fb * share * (dd >= 0 ? depth_weight(dd) : 1.0f / depth_weight(-dd));
            if (--fwd_preds[s->id] == 0) work.push_back(s);
        }
    }
    for (Block* b : f.blocks)
        if (!done[b->id]) b->loop_freq = 1, b->freq = depth_weight(b->loop_depth);
}

}
