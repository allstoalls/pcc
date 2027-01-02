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
    Vec<Vec<Block*>> kids;
    explicit AnalysisSnapshot(const Function& f) : order(f.blocks) {
        for (const Block* b : f.blocks) {
            id.push_back(b->id);
            idom.push_back(b->idom);
            rpo.push_back(b->rpo);
            depth.push_back(b->loop_depth);
            for (kids.emplace_back(); Block* c : b->dom_children()) kids.back().push_back(c);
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
    Scratch<Vec<Block*>> order;
    order.assign(nb, nullptr);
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
    if (!equal(order, f.blocks)) f.cfg_changed(), f.blocks.swap(order);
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
        b->last_kid = 0;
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
    f.dom_kids.resize(nb);
    DomKid* kids = f.dom_kids.data();
    for (u32 i = 1; i < nb; ++i) {
        u32& last = blocks[i]->idom->last_kid;
        kids[i] = {blocks[i], last ? exchange(kids[last].next, i) : i};
        last = i;
    }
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
        if (Block* c = x->next_dom_child(k)) {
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

bool musttail_marked = false;
static UnorderedMap<const Function*, Unique<ThinVec<MustTail>>>* musttail_lists = nullptr;
static Mutex musttail_mu;
ThinVec<MustTail>* musttail_of(const Function& f, bool make) {
    std::lock_guard<Mutex> lock(musttail_mu);
    if (!musttail_lists) {
        if (!make) return nullptr;
        musttail_lists = new UnorderedMap<const Function*, Unique<ThinVec<MustTail>>>;
    }
    auto it = musttail_lists->find(&f);
    if (it != musttail_lists->end()) return it->second.get();
    if (!make) return nullptr;
    std::atomic_ref<bool>(musttail_marked).store(true, std::memory_order_relaxed);
    return ((*musttail_lists)[&f] = std::make_unique<ThinVec<MustTail>>()).get();
}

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
    Vec<DomKid>().swap(f.dom_kids);
    Vec<BlockFreq>().swap(f.block_freq);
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

u64 edge_count(const Function& f, const Block* p, const Block* s) {
    if (p->succs.size() == 1) return p->count;
    f32 m = measured_share(f, p, s);
    return m >= 0 ? to_count(f64(m) * f64(p->count)) : min(p->count, s->count) / 2;
}

void profile_leave_count(const Function& f, const Block* p, Block* b, int side) {
    if (!f.profiled || !b->count) return;
    f64 n = f64(edge_count(f, p, b)), left = max(f64(b->count) - n, 1.0);
    Inst* t = b->terminator();
    if (side >= 0 && t->op == Op::CondBr)
        if (f32 e = taken_share(t); e >= 0) set_taken_share(t, f32(max(f64(e) * f64(b->count) - (side == 0 ? n : 0), 0.0) / left));
    b->count = to_count(left);
}

void move_count(Block* from, Block* to, u64 part, u64 whole) {
    if (!whole || !from->count) return;
    to->count = max<u64>(to_count(f64(from->count) * min(f64(part) / f64(whole), 1.0)), 1);
    from->count = max<u64>(from->count - min(from->count, to->count), 1);
}

void profile_split_loop_count(const Function& f, Block* guard, Block* wide, Block* after, Block* rest, i64 factor) {
    if (!f.profiled || !rest->count || factor < 2) return;
    const Block* to = guard;
    while (to->preds.size() == 1 && !to->preds[0]->count) to = to->preds[0];
    u64 entries = 0;
    for (const Block* p : to->preds) entries += min(edge_count(f, p, to), ~entries);
    entries = std::clamp<u64>(entries, 1, rest->count);
    f64 left = min(f64(entries) * f64(factor - 1) / 2, f64(rest->count) * 0.75);
    guard->count = entries;
    wide->count = max<u64>(to_count((f64(rest->count) - left) / f64(factor)), 1);
    after->count = min(entries, wide->count);
    rest->count = max<u64>(to_count(left), 1);
    for (Block* h : {wide, rest})
        for (Block* l : h->preds) {
            Inst* t = l->terminator();
            if (l == guard || l == after || !t || t->op != Op::CondBr || l->succs.size() != 2) continue;
            f32 again = f32(1 - min(f64(h == wide ? after->count : entries) / f64(h->count), 1.0));
            set_taken_share(t, l->succs[0] == h ? again : 1 - again);
        }
}

Block* split_edge(Function& f, Block* b, usize k) {
    Block* s = b->succs[k];
    Block* mid = f.new_block();
    IRBuilder(f, mid).make(Op::Br, Ty::None);
    mid->count = min(b->count, s->count);
    if (f32 e = measured_share(f, b, s); e >= 0 && b->count) {
        mid->count = to_count(f64(b->count) * e);
        if (mid->count == 0 && e == 0) mid->cold = true;
    }
    mid->preds.push_back(b);
    mid->succs.push_back(s);
    s->preds.replace_first(b, mid);
    b->succs.set(k, mid);
    return mid;
}

#if FTLC_CUDA
Block* split_edge(Function& f, Block* from, Block* to) {
    return split_edge(f, from, static_cast<usize>(find(from->succs, to) - from->succs.begin()));
}

#endif
namespace {
Vec<f64> solve_edge_counts(Function& f, Vec<u32>& at) {
    usize nb = f.blocks.size();
    at.assign(nb + 1, 0);
    for (usize k = 0; k < nb; ++k) at[k + 1] = at[k] + u32(f.blocks[k]->succs.size());
    Vec<f64> e(at[nb], 1.0), x(nb, 0.0), in(nb, 0.0);
    Vec<u8> known(nb, 0);
    for (Block* b : f.blocks)
        if (b->preds.size() == 1 && b->preds[0]->succs.size() == 1 && b->preds[0] != b) {
            const Block* p = b->preds[0];
            if (p->count || p->cold) b->count = p->count, b->cold |= p->cold && !p->count;
        }
    for (usize k = 0; k < nb; ++k) {
        const Block* b = f.blocks[k];
        known[k] = b->count > 0 || b->cold || k == 0, x[k] = f64(b->count);
        if (const Inst* t = b->terminator(); t && t->op == Op::CondBr && b->succs.size() == 2)
            if (f32 s = taken_share(t); s >= 0) e[at[k]] = s, e[at[k] + 1] = 1 - s;
    }
    for (int round = 0; round < 16; ++round) {
        in.assign(nb, 0.0);
        for (usize k = 0; k < nb; ++k) {
            f64 sum = 0;
            for (u32 j = at[k]; j < at[k + 1]; ++j) sum += e[j];
            if (!round && !known[k]) x[k] = in[k] > 0 ? in[k] : sum;
            f64 scale = sum > 0 ? x[k] / sum : 0;
            for (u32 j = at[k]; j < at[k + 1]; ++j) in[f.blocks[k]->succs[j - at[k]]->id] += e[j] = max(e[j] * scale, 1e-6);
        }
        f64 off = 0, all = 0;
        for (usize k = 1; k < nb; ++k) {
            if (!known[k]) x[k] = in[k];
            off += std::abs(in[k] - x[k]), all += x[k];
        }
        if (off <= all * 1e-4) break;
        for (usize k = 0; k < nb; ++k)
            for (u32 j = at[k]; j < at[k + 1]; ++j)
                if (usize s = usize(f.blocks[k]->succs[j - at[k]]->id); s && in[s] > 0) e[j] *= x[s] / in[s];
    }
    for (usize k = 0; k < nb; ++k)
        if (!known[k]) f.blocks[k]->count = to_count(x[k] + 0.5);
    return e;
}
}

void repair_counts(Function& f) {
    if (!f.profiled || !f.blocks[0]->count) return;
    number_blocks(f);
    Vec<u32> at;
    solve_edge_counts(f, at);
}

void split_critical_edges(Function& f) {
    Vec<f64> edges;
    Vec<u32> edges_at;
    if (f.profiled && f.blocks[0]->count) number_blocks(f), edges = solve_edge_counts(f, edges_at);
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
            if (!edges.empty()) order.back()->count = to_count(edges[edges_at[bi] + k] + 0.5);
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
        f.lines = lines;
        next = 0;
    }
#ifdef FTL_CHECKED
    auto renumber = [&](auto& by) {
        usize to = 0;
        for (usize k = 0; k < min(by.size(), n); ++k)
            if (by_id[k]) by[to++] = by[k];
        by.resize(to);
    };
    renumber(f.inst_stamps);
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
        for (Block* x : body) x->loop_depth += x->loop_depth < INT16_MAX, mark[x->id] = 0;
    }
}
}

namespace {
bool calls_slow_path(const Block* b) {
    return any_of(b->insts, [](const Inst* i) {
        return i->op == Op::Call && i->callee && i->callee->is_runtime && i->callee->name.ends_with("_slow");
    });
}
[[maybe_unused]] bool unlikely_block(const Block* b) {
    return b->cold || (!b->insts.empty() && b->insts.back()->op == Op::Unreachable)
        || (arch_info.arch == Arch::A64 && !target_os_macos && calls_slow_path(b));
}
[[maybe_unused]] f32 branch_weight(const Block* s) {
    if (unlikely_block(s)) return 1.0f / 16;
    if (s->hint_cold) return 0.625f;
    if (arch_info.arch == Arch::A64 && !target_os_macos && s->preds.size() == 1
        && any_of(s->insts, [](const Inst* i) { return i->op == Op::Call; }))
        return 0.5f;
    const Inst* t = s->terminator();
    if (t && t->op == Op::Ret && s->preds.size() == 1) return 0.25f;
    return s->preds.size() == 1 && any_of(s->insts, [](const Inst* i) { return i->op == Op::Call; }) ? 0.5f : 1.0f;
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
f32 succ_weight(const Function& f, const Block* b, usize j) {
    return freq_of(f, b->succs[j]).branch_w * opcode_weight(b, j);
}
bool measured_weights(const Function& f, const Block* b, f32 (&w)[2]) {
    if (b->succs.size() != 2 || b->succs[0]->loop_depth < b->loop_depth || b->succs[1]->loop_depth < b->loop_depth)
        return false;
    f32 m = measured_share(f, b, b->succs[0]);
    if (m < 0) return false;
    w[0] = max(m, 1.0f / 16), w[1] = max(1 - m, 1.0f / 16);
    return true;
}
}

f32 profile_share(const Function& f, const Block* b, const Block* s) {
    if (!f.profiled || b->succs.size() != 2 || b->succs[0] == b->succs[1]) return -1;
    if (const Inst* t = b->terminator(); t && t->op == Op::CondBr)
        if (f32 e = taken_share(t); e >= 0) return b->succs[0] == s ? e : 1 - e;
    if (b->count == 0) return -1;
    auto known = [](const Block* x) { return x->count > 0 || x->cold; };
    auto edge = [&](const Block* x) {
        if (!known(x)) return -1.0f;
        if (x->preds.size() == 1) return min(f32(x->count) / f32(b->count), 1.0f);
        if (x->preds.size() > 16) return -1.0f;
        u64 others = 0;
        for (const Block* p : x->preds) {
            if (p == b) continue;
            if (!known(p) || p->succs.size() > 2) return -1.0f;
            if (p->succs.size() == 1) {
                others += p->count;
                continue;
            }
            const Block* q = p->succs[p->succs[0] == x];
            if (q == x || q->preds.size() != 1 || !known(q)) return -1.0f;
            others += p->count - min(p->count, q->count);
        }
        return min(f32(x->count - min(x->count, others)) / f32(b->count), 1.0f);
    };
    const Block* o = b->succs[0] == s ? b->succs[1] : b->succs[0];
    if (s->preds.size() != 1 && o->preds.size() == 1)
        if (f32 e = edge(o); e >= 0) return 1 - e;
    if (f32 e = edge(s); e >= 0) return e;
    if (f32 e = edge(o); e >= 0) return 1 - e;
    return -1;
}

f32 succ_share(const Function& f, const Block* b, const Block* s) {
    if (f32 w[2]; measured_weights(f, b, w)) return b->succs[0] == s ? w[0] : w[1];
    f32 sum = 0, mine = 0;
    for (usize j = 0; j < b->succs.size(); ++j)
        if (b->succs[j]->loop_depth >= b->loop_depth) {
            f32 w = succ_weight(f, b, j);
            sum += w;
            if (b->succs[j] == s) mine += w;
        }
    return sum > 0 ? mine / sum : 1.0f;
}

void compute_block_freq(Function& f) {
    usize nb = f.blocks.size();
    Scratch<Vec<u32>> succ_at;
    succ_at.assign(nb + 1, 0);
    for (Block* b : f.blocks) succ_at[b->id + 1] = u32(b->succs.size());
    for (usize k = 0; k < nb; ++k) succ_at[k + 1] += succ_at[k];
    Scratch<Vec<u8>> back, header, done;
    Scratch<Vec<i32>> fwd_preds;
    back.assign(succ_at[nb], 0), header.assign(nb, 0), done.assign(nb, 0), fwd_preds.assign(nb, 0);
    Vec<BlockFreq>& fr = f.block_freq;
    fr.resize(nb);
    for (Block* b : f.blocks) {
        fr[b->id] = {0, 0, branch_weight(b)};
        for (usize j = 0; j < b->succs.size(); ++j) {
            Block* s = b->succs[j];
            if (s->loop_depth > 0 && is_back_edge(s, b)) back[succ_at[b->id] + j] = 1, header[s->id] = 1;
            else ++fwd_preds[s->id];
        }
    }
    Scratch<Vec<Block*>> work;
    work.push_back(f.blocks[0]);
    fr[f.blocks[0]->id].freq = fr[f.blocks[0]->id].loop_freq = 1;
    while (!work.empty()) {
        Block* b = take_back(work);
        done[b->id] = 1;
        f32 qb = fr[b->id].loop_freq = header[b->id] ? 1.0f : min(fr[b->id].loop_freq, 1.0f);
        f32 fb = fr[b->id].freq = min(fr[b->id].freq, depth_weight(b->loop_depth));
        usize ns = b->succs.size();
        f32 w2[2] = {1, 1};
        if (ns == 2)
            for (usize j = 0; j < 2; ++j) w2[j] = succ_weight(f, b, j);
        const Inst* t = b->insts.empty() ? nullptr : b->insts.back();
        const f32* sw = t && t->op == Op::Switch && f.switches[t->imm].weights != ~0u
            ? f.switch_weights.data() + f.switches[t->imm].weights
            : nullptr;
        if (sw && ns == 2) w2[0] *= sw[0], w2[1] *= sw[1];
        if (ns == 2) (void)measured_weights(f, b, w2);
        auto weight = [&](usize j) {
            return ns == 2 ? w2[j] : ns == 1 ? 1.0f : succ_weight(f, b, j) * (sw ? sw[j] : 1.0f);
        };
        f32 sum = 0;
        for (usize j = 0; j < ns; ++j)
            if (b->succs[j]->loop_depth >= b->loop_depth) sum += weight(j);
        for (usize j = 0; j < ns; ++j) {
            Block* s = b->succs[j];
            if (back[succ_at[b->id] + j]) continue;
            f32 share = s->loop_depth >= b->loop_depth && sum > 0 ? weight(j) / sum : 1.0f;
            fr[s->id].loop_freq += qb * share;
            int dd = std::clamp(s->loop_depth - b->loop_depth, -6, 6);
            fr[s->id].freq += fb * share * (dd >= 0 ? depth_weight(dd) : 1.0f / depth_weight(-dd));
            if (--fwd_preds[s->id] == 0) work.push_back(s);
        }
    }
    for (Block* b : f.blocks)
        if (!done[b->id]) fr[b->id].loop_freq = 1, fr[b->id].freq = depth_weight(b->loop_depth);
    if (!f.profiled || !f.blocks[0]->count) return;
    f64 entry = f64(f.blocks[0]->count);
    for (Block* b : f.blocks) fr[b->id].freq = f32(f64(b->count) / entry);
    for (Block* b : f.blocks) {
        const Block* h = b;
        while (h && h->loop_depth && !(header[h->id] && h->loop_depth == b->loop_depth)) h = h->idom != h ? h->idom : nullptr;
        if (h && fr[h->id].freq > 0) fr[b->id].loop_freq = min(fr[b->id].freq / fr[h->id].freq, 1.0f);
    }
}

}
