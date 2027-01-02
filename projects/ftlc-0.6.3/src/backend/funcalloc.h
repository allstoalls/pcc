// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "backend/liveness.h"
#include "backend/moves.h"
#include "backend/regalloc.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::Backend {

using namespace IR;

constexpr i32 num_regs = 64;

struct PMove {
    i32 dst;
    i32 src;
    Inst* val;
    bool reads(i32 l) const { return src == l; }
};
inline void place_call_hi_insts(Function& f) {
    if (!f.has_call_hi) return;
    for (Block* b : f.blocks)
        for (usize k = 1; k < b->insts.size(); ++k) {
            Inst* h = b->insts[k];
            if (h->op != Op::CallHi || b->insts[k - 1] == h->ops[0]) continue;
            usize c = k;
            while (c-- > 0 && b->insts[c] != h->ops[0]) {}
            if (c >= k) fatal("internal: a call's second result outside the call's block in {}", f.name);
            b->edit_insts([&](Vec<Inst*>& v) {
                std::rotate(v.begin() + (c + 1), v.begin() + k,
                            v.begin() + (k + 1));
            });
        }
}

template <class Target>
class FuncAlloc {
    friend Target;
    FuncAlloc(Function& f, bool opt) : f_(f), opt_(opt), measured_(opt && f.profiled && f.blocks[0]->count) {}

   protected:
    Target& t() { return static_cast<Target&>(*this); }
    const Target& t() const { return static_cast<const Target&>(*this); }
    bool spilled(Inst* v) const { return !t().folded(v->id) && loc_[v->id] < 0 && loc_[v->id] != no_loc; }
    bool spilled_at(Inst* v, Block* b) const { return spilled(v) && (!any_split_ || loc_at(v->id, b) == loc_[v->id]); }
    bool spilled_here(Inst* v, Block* b) const {
        if (spilled_at(v, b)) return true;
        if (!any_split_ || split_home_[v->id] == no_loc || loc_[v->id] < 0 || t().folded(v->id)
            || (usize(v->id) < remat_.size() && remat_[v->id]))
            return false;
        i32 l = loc_at(v->id, b);
        return l < 0 && l != no_loc;
    }

    Function& f_;
    bool opt_;
    bool measured_;
    bool any_split_ = false;
    bool loops_found_ = false;
    bool occ_built_ = false;
    RegMask promoted_ = 0;
    RegMask region_avoid_ = 0;
    Vec<i32> loc_;
    Vec<i32> pos_;
    Vec<i32> block_from_, block_to_;
    Vec<LiveInterval> intervals_;
    usize words_ = 0;
    Vec<i32> live_idx_, live_val_;
    Vec<i32> call_positions_;
    Vec<Inst*> call_insts_;
    Vec<RegMask> call_masks_;
    Vec<KeptArg> kept_args_;
    Vec<Inst*> fixed_insts_;
    Vec<Pair<i32, RegMask>> scratch_points_;
    Vec<FixedPoint> alloc_scratch_;
    const RegisterFile* rf_ = nullptr;
    RegMask used_mask_ = 0;
    i32 n_spills_ = 0;
    struct SegEvent {
        enum Kind : u8 {
            Load,
            Def,
            End,
        };
        i32 v;
        i8 reg;
        Kind kind;
    };
    Vec<Vec<SegEvent>> seg_at_;
    Vec<i32> slot_of_;
    Vec<Vec<Pair<i32, i8>>> block_segs_;
    Vec<Vec<Pair<i32, i8>>> pre_loads_;
    Vec<Vec<Pair<i32, i8>>> entry_loads_;
    Vec<i32> loop_slot_;
    Vec<i32> home_loc_;
    struct UseList {
        Inst* const* first;
        Inst* const* last;
        Inst* const* begin() const { return first; }
        Inst* const* end() const { return last; }
        usize size() const { return usize(last - first); }
        bool empty() const { return first == last; }
        Inst* operator[](usize k) const { return first[k]; }
    };
    struct Uses : UseLists {
        UseList operator[](usize id) const { return {list.data() + start[id], list.data() + start[id + 1]}; }
    };
    Uses uses_;
    Vec<LiveInterval> pre_split_;
    Vec<u8> remat_;
    Vec<Vec<LiveRange>> occ_;
    u32 split_stamp_gen_ = 0;

    bool dom(const Block* a, const Block* b) const { return a->dom_holds(b); }

    void compute_positions() {
        usize n = usize(f_.next_id);
        pos_.assign(n, 0);
        fixed_insts_.clear(), call_positions_.clear(), call_insts_.clear(), call_masks_.clear(), kept_args_.clear();
        block_from_.assign(f_.blocks.size(), 0);
        block_to_.assign(f_.blocks.size(), 0);
        i32 p = 0;
        for (Block* b : f_.blocks) {
            block_from_[b->id] = p;
            p += 2;
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi) {
                    pos_[i->id] = block_from_[b->id];
                    continue;
                }
                pos_[i->id] = p;
                if (t().fixed_reg_op(i->op)) {
                    fixed_insts_.push_back(i);
                    if (t().calls(i)) {
                        call_positions_.push_back(p), call_insts_.push_back(i);
                        if constexpr (requires { t().call_clobbers(i); }) call_masks_.push_back(t().call_clobbers(i));
                    }
                }
                p += 2;
            }
            block_to_[b->id] = p;
        }
    }

    void uses_by_walk(Vec<Pair<u32, i32>>& uses, Vec<Pair<u32, i32>>& phi_uses) {
        cross_block_uses(
            f_, [&](i32 id) { return t().folded(id); },
            [&](Inst* i, auto&& fn) { t().for_each_use(i, fn); }, uses, phi_uses);
    }
    void uses_across(Vec<Pair<u32, i32>>& uses, Vec<Pair<u32, i32>>& phi_uses, Vec<Inst*>& used) {
        usize nb = f_.blocks.size();
        for (Inst* i : f_.cross_users) {
            Block* b = i->block;
            if (!b || i->dead || usize(b->id) >= nb || f_.blocks[b->id] != b) continue;
            if (i->op == Op::Phi) {
                for (usize k = 0; k < i->ops.size(); ++k)
                    if (Inst* o = i->ops[k]; !t().folded(o->id))
                        phi_uses.push_back({u32(b->preds[k]->id), o->id}), used.push_back(o);
                continue;
            }
            if (t().folded(i->id)) continue;
            t().for_each_use(i, [&](Inst* o) {
                if (o->block != b) uses.push_back({u32(b->id), o->id}), used.push_back(o);
            });
        }
    }

    Vec<u64> compute_live_out() {
        usize n = usize(f_.next_id);
        usize nb = f_.blocks.size();
        if (nb == 1 && f_.blocks[0]->succs.empty()) {
            live_idx_.assign(n, -1);
            live_val_.clear();
            words_ = 0;
            live_in_.clear();
            return {};
        }
        Vec<Pair<u32, i32>> uses, phi_uses;
        Vec<Inst*> used;
        bool listed = !opt_ && f_.cross_valid;
        if (listed) {
            uses_across(uses, phi_uses, used);
#ifdef FTL_CHECKED
            Vec<Pair<u32, i32>> u2, p2;
            uses_by_walk(u2, p2);
            auto norm = [](Vec<Pair<u32, i32>> v) {
                sort_unique(v);
                return v;
            };
            if (norm(u2) != norm(uses) || norm(p2) != norm(phi_uses))
                fatal("liveness: {}: the cross-users list misses a use across blocks", f_.name);
#endif
        } else {
            uses_by_walk(uses, phi_uses);
        }
        auto defines = [&](const Inst* i) { return i->op == Op::Phi || (!t().folded(i->id) && defines_value(i)); };
        return solve_liveness(f_, uses, phi_uses, listed ? &used : nullptr, defines,
                              LivenessSets{live_idx_, live_val_, words_, live_in_});
    }

    void build_intervals(const Vec<u64>& live_out) {
        usize n = usize(f_.next_id), words = words_;
        if (intervals_.empty()) swap(intervals_, spare_intervals());
        if (intervals_.size() > n) intervals_.resize(n);
        for (LiveInterval& iv : intervals_) iv.reset();
        if (opt_) intervals_.reserve(n + n / 4 + 16);
        intervals_.resize(n);
        RegMask cls[RegisterFile::NumClasses];
        for (u8 c = 0; c < RegisterFile::NumClasses; ++c) cls[c] = rf_->mask(static_cast<RegisterFile::Class>(c));
        for (usize bi = f_.blocks.size(); bi-- > 0;) {
            Block* b = f_.blocks[bi];
            i32 from = block_from_[b->id], to = block_to_[b->id];
            f32 w = weight_of(b);
            for (usize wd = 0; wd < words; ++wd)
                for (u64 m = live_out[bi * words + wd]; m; m &= m - 1)
                    intervals_[live_val_[wd * 64 + __builtin_ctzll(m)]].add_range(from, to);
            for (usize k = b->insts.size(); k-- > 0;) {
                Inst* i = b->insts[k];
                if (t().folded(i->id)) continue;
                LiveInterval& iv = intervals_[i->id];
                if (defines_value(i) && !uses_[i->id].empty()) {
                    i32 at = i->op == Op::Arg ? 0
                        : i->op == Op::Phi    ? from
                        : t().calls(i)        ? pos_[i->id] + 1
                                              : pos_[i->id];
                    iv.set_from(at);
                    iv.weight += i->op == Op::Const || i->op == Op::FConst ? w * 0.25f : w;
                    iv.allowed = t().allowed_regs(i->ty, cls);
                    t().def_hints(i, iv, b, k);
                }
                t().operand_hints(i);
                if (i->op == Op::Phi) {
                    for (usize j = 0; j < i->ops.size(); ++j) {
                        Inst* o = i->ops[j];
                        if (t().folded(o->id)) continue;
                        f32 ew = weight_of(b->preds[j]);
                        LiveInterval& oi = intervals_[o->id];
                        oi.weight += t().cheap_remat(o) ? ew * 0.25f : ew;
                        oi.copy_weight += ew;
                        iv.weight += ew;
                        iv.copy_weight += ew;
                        if (o != i) {
                            Pair<i32, i32> edge{};
                            if (opt_) edge = {b->preds[j]->id, b->id};
                            iv.copies.push_back({o->id, ew, edge});
                            oi.copies.push_back({i->id, ew, edge});
                            iv.add_hint(o->id, true);
                            oi.add_hint(i->id, true);
                            join_groups(intervals_, i->id, o->id);
                        }
                    }
                    if (!uses_[i->id].empty()) iv.copy_weight += w;
                    continue;
                }
                i32 at = pos_[i->id];
                t().for_each_use(i, [&](Inst* o) {
                    intervals_[o->id].add_range(from, at);
                    intervals_[o->id].weight += t().cheap_remat(o) && t().takes_imm(i, o) ? w * 0.25f : w;
                });
            }
        }
        for (Block* b : f_.blocks) {
            i32 first = -1, prev = -1;
            for (Inst* i : b->phis()) {
                if (t().folded(i->id) || uses_[i->id].empty()) continue;
                if (prev >= 0) intervals_[prev].phi_ring = i->id;
                else first = i->id;
                prev = i->id;
            }
            if (prev >= 0 && prev != first) intervals_[prev].phi_ring = first;
        }
        t().arg_hints();
        for (const FixedPoint& e : alloc_scratch_)
            if (e.exempt >= 0)
                intervals_[e.exempt].fixed_hint = i8(__builtin_ctzll(e.exempt_regs)),
                intervals_[e.exempt].fixed_first = true;
        for (i32 v : live_val_) {
            LiveInterval& iv = intervals_[v];
            if (iv.ranges.size() > 1) iv.finish();
        }
#ifdef FTL_CHECKED
        Vec<u8> crosses(n, 0);
        for (i32 v : live_val_) crosses[v] = 1;
        for (usize v = 0; v < n; ++v)
            if (intervals_[v].ranges.size() > 1 && !crosses[v])
                fatal("intervals: %s %%%d has ranges in several blocks but is not in the liveness sets",
                      f_.name.c_str(), int(v));
#endif
    }
    static Vec<LiveInterval>& spare_intervals() {
        thread_local Vec<LiveInterval> pool;
        return pool;
    }

    Vec<u64> live_in_;
    Vec<Vec<Pair<i32, i32>>> region_children_;
    Vec<Vec<i32>> block_regions_;
    Vec<i32> child_at_p_, child_at_s_;
    Vec<i32> split_home_;
    Vec<i32> def_slot_;
    bool any_def_slot_ = false;
    Vec<i32> from_def_list_;
    Vec<Inst*> inst_of_;
    Vec<u32> split_stamp_;

    void find_loops(Vec<Block*>& headers, Vec<Vec<Block*>>& bodies) {
        usize nb = f_.blocks.size();
        Vec<i32> header_idx(nb, -1);
        Vec<u8> seen(nb, 0);
        for (Block* b : f_.blocks)
            for (Block* h : b->succs) {
                if (h->loop_depth == 0 || !dom(h, b)) continue;
                if (header_idx[h->id] < 0) {
                    header_idx[h->id] = i32(headers.size());
                    headers.push_back(h);
                    bodies.push_back({h});
                }
                Vec<Block*>& body = bodies[header_idx[h->id]];
                for (Block* x : body) seen[x->id] = 1;
                loop_body({b}, body, seen);
                for (Block* x : body) seen[x->id] = 0;
            }
    }

    Vec<i32> outer_of_;
    void init_splits() {
        outer_of_.clear();
        block_regions_.assign(f_.blocks.size(), {});
        region_children_.clear();
        if (!split_info_.built) build_inst_of();
    }
    void build_inst_of() {
        inst_of_.assign(usize(f_.next_id), nullptr);
        for (Inst* i : insts_of(f_)) inst_of_[i->id] = i;
    }
    template <class F>
    void for_each_live_in(const Block* b, F&& fn) {
        for (usize wd = 0; wd < words_; ++wd)
            for (u64 bits = live_in_[usize(b->id) * words_ + wd]; bits; bits &= bits - 1)
                fn(usize(live_val_[wd * 64 + usize(__builtin_ctzll(bits))]));
    }
    void add_region(const Vec<Block*>& body, Vec<Pair<i32, i32>>& children) {
        if (children.empty()) return;
        for (Block* x : body) block_regions_[x->id].push_back(i32(region_children_.size()));
        region_children_.push_back(std::move(children));
    }
    template <class In>
    bool movable_exits(const Vec<Block*>& body, In&& in) const {
        for (Block* x : body) {
            if (t().table_touch(x)) return false;
            for (Block* y : x->succs)
                if (!in(y) && ((x->succs.size() != 1 && y->preds.size() != 1) || t().table_touch(y))) return false;
        }
        return true;
    }
    LiveRanges region_ranges(const Vec<Block*>& body) {
        LiveRanges lr;
        lr.reserve(body.size());
        for (Block* x : body) lr.push_back({block_from_[x->id], block_to_[x->id]});
        normalize_ranges(lr);
        return lr;
    }
    static LiveRanges subtract(const LiveRanges& r, const LiveRanges& lr) {
        LiveRanges keep;
        keep.reserve(r.size() + lr.size());
        Scratch<LiveRanges> cut;
        split_ranges(r, lr, keep, cut);
        return keep;
    }
    LiveRanges keep_, cut_;
    i32 cut_child(usize v, const LiveRanges& lr, f32 w, bool dormant = false) {
        LiveRanges& keep = keep_;
        LiveRanges& cut = cut_;
        keep.clear(), cut.clear();
        split_ranges(intervals_[v].ranges, lr, keep, cut);
        if (cut.empty() || keep.empty()) return -1;
        i32 c = i32(intervals_.size());
        LiveInterval child;
        child.ranges = cut;
        child.weight = w;
        child.allowed = intervals_[v].allowed;
        child.parent = i32(v);
        child.hints[0] = i32(v);
        child.carries_uses = child.dormant = dormant;
        if (!dormant) intervals_[v].ranges = keep;
        intervals_.push_back(std::move(child));
        any_split_ = true;
        return c;
    }

    Vec<Block*> loop_headers_;
    Vec<Vec<Block*>> loop_bodies_;
    bool split_at_loops() {
        Vec<Block*>& headers = loop_headers_;
        Vec<Vec<Block*>>& bodies = loop_bodies_;
        headers.clear(), bodies.clear();
        find_loops(headers, bodies);
        loops_found_ = true;
        if (headers.empty()) return false;
        usize first_child = intervals_.size();
        usize nb = f_.blocks.size(), n = usize(f_.next_id);
        Vec<usize> order(headers.size());
        for (usize k = 0; k < order.size(); ++k) order[k] = k;
        stable_sort(order, [&](usize a, usize b) {
            return bodies[a].size() > bodies[b].size();
        });
        Vec<u32> used_stamp(n, 0), cover_stamp(n, 0);
        Vec<i32> enclosing(n, -1);
        Vec<f32> use_w(n, 0);
        Vec<u32> in_stamp(nb, 0);
        u32 gen = 0;
        for (usize li : order) {
            Block* h = headers[li];
            const Vec<Block*>& body = bodies[li];
            if (h == f_.blocks[0]) continue;
            ++gen;
            for (Block* x : body) in_stamp[x->id] = gen;
            bool ok = movable_exits(body, [&](const Block* y) { return in_stamp[y->id] == gen; });
            for (Block* p : h->preds)
                ok = ok && !t().table_touch(p)
                    && (in_stamp[p->id] == gen || p->succs.size() == 1 || h->preds.size() == 1);
            if (!ok) continue;
            auto use = [&](Inst* o, f32 bw) {
                if (used_stamp[o->id] != gen) used_stamp[o->id] = gen, use_w[o->id] = 0;
                use_w[o->id] += bw;
            };
            for (Block* x : body) {
                f32 bw = weight_of(x);
                for (Inst* i : x->insts) {
                    if (i->op == Op::Phi) {
                        for (usize k = 0; k < i->ops.size(); ++k)
                            if (in_stamp[x->preds[k]->id] == gen)
                                use(i->ops[k], weight_of(x->preds[k]));
                            else use(i->ops[k], 0);
                    } else if (!t().folded(i->id)) {
                        t().for_each_use(i, [&](Inst* o) { use(o, bw); });
                    }
                    use(i, 0);
                }
            }
            for (i32 sl : block_regions_[h->id])
                for (auto& [v, c] : region_children_[sl]) {
                    cover_stamp[v] = gen;
                    enclosing[v] = intervals_[c].dormant ? c : -1;
                }
            Vec<Pair<i32, i32>> children;
            LiveRanges lr = region_ranges(body);
            int depth_out = max(h->loop_depth - 1, 0);
            f32 w = 2.0f * depth_weight(depth_out);
            if (measured_ || Target::freq_weights) {
                w = 0;
                for (Block* p : h->preds)
                    if (in_stamp[p->id] != gen) w += 2.0f * weight_of(p);
            }
            for_each_live_in(h, [&](usize v) {
                if (v >= n || (cover_stamp[v] == gen && enclosing[v] < 0)) return;
                if (!intervals_[v].allowed || intervals_[v].empty() || !inst_of_[v]) return;
                if (inst_of_[v]->block && in_stamp[inst_of_[v]->block->id] == gen) return;
                if (cover_stamp[v] == gen && used_stamp[v] == gen) {
                    usize e = usize(enclosing[v]);
                    if (use_w[v] <= w) return;
                    i32 c = cut_child(e, lr, use_w[v] - w, true);
                    if (c < 0) return;
                    outer_of_.resize(intervals_.size(), -1);
                    outer_of_[c] = i32(e);
                    children.push_back({static_cast<i32>(v), c});
                    return;
                }
                if (cover_stamp[v] == gen) {
                    i32 c = cut_child(v, lr, w);
                    if (c < 0) return;
                    outer_of_.resize(intervals_.size(), -1);
                    for (i32 o = enclosing[v]; o >= 0 && intervals_[o].dormant;
                         o = outer_of_[o]) {
                        LiveRanges& outer = intervals_[o].ranges;
                        outer = subtract(outer, lr);
                    }
                    outer_of_[c] = enclosing[v];
                    if (Target::follow_outer_part) intervals_[c].add_hint(enclosing[v]);
                    children.push_back({static_cast<i32>(v), c});
                    return;
                }
                if (used_stamp[v] == gen) {
                    if (use_w[v] <= (Target::freq_weights ? w : 0)) return;
                    i32 c = cut_child(v, lr, use_w[v], true);
                    if (c < 0) return;
                    children.push_back({static_cast<i32>(v), c});
                    return;
                }
                i32 c = cut_child(v, lr, w);
                if (c < 0) return;
                join_groups(intervals_, i32(v), c);
                children.push_back({static_cast<i32>(v), c});
            });
            add_region(body, children);
        }
        return intervals_.size() > first_child;
    }

    Vec<i32> spill_at_;
    bool split_cold_regions() {
        usize nb = f_.blocks.size(), n = usize(f_.next_id);
        need_block_freq();
        Vec<u8> seed(nb, 0);
        bool any = false;
        for (i32 b : call_block_)
                if (f_.blocks[b]->loop_depth > 0 && freq_of(f_, f_.blocks[b]).loop_freq <= 0.2f)
                    seed[b] = 1, any = true;
        for (usize v = 0; v < n && v < spill_at_.size(); ++v) {
            i32 p = spill_at_[v];
            if (p < 0 || intervals_[v].parent >= 0) continue;
            usize k = usize(std::upper_bound(block_from_.begin(), block_from_.end(), p) - block_from_.begin());
            Block* b = f_.blocks[k ? k - 1 : 0];
            if (b->loop_depth > 0 && !seed[b->id]) seed[b->id] = 2, any = true;
        }
        if (!any) return false;
        Vec<Block*>& headers = loop_headers_;
        Vec<Vec<Block*>>& bodies = loop_bodies_;
        if (!loops_found_) headers.clear(), bodies.clear(), find_loops(headers, bodies), loops_found_ = true;
        if (headers.empty()) return false;
        Vec<u8> in_body(nb, 0), in_region(nb, 0);
        auto cold = [&](Block* b) { return loop_freq(b) <= 0.2f; };
        usize first_child = intervals_.size();
        Vec<u32> covered(n, 0), used(n, 0);
        Vec<f32> use_w(n, 0);
        u32 gen = 0;
        for (usize li = 0; li < headers.size(); ++li) {
            Block* h = headers[li];
            if (h == f_.blocks[0]) continue;
            for (Block* x : bodies[li]) in_body[x->id] = 1;
            for (Block* c : bodies[li]) {
                if (!seed[c->id] || c->loop_depth != h->loop_depth || in_region[c->id]) continue;
                Block* d = c;
                if (seed[c->id] == 1)
                    while (d->idom && d->idom != h && in_body[d->idom->id] && d->idom->loop_depth == h->loop_depth
                           && cold(d->idom))
                        d = d->idom;
                else
                    while (d->preds.size() != 1 && d->idom && d->idom != h && in_body[d->idom->id]
                           && d->idom->loop_depth == h->loop_depth)
                        d = d->idom;
                if (d == h || d->preds.size() != 1 || in_region[d->id] || t().table_touch(d->preds[0])) continue;
                if (seed[c->id] == 2 && loop_freq(d) > 0.5f) continue;
                Vec<Block*> region;
                for (Block* x : bodies[li])
                    if (dom(d, x)) region.push_back(x);
                for (Block* x : region) in_region[x->id] = 2;
                bool ok = movable_exits(region, [&](const Block* y) { return in_region[y->id] == 2; });
                for (Block* x : region) in_region[x->id] = 1;
                if (!ok) continue;
                ++gen;
                for (Block* x : region)
                    for (i32 sl : block_regions_[x->id])
                        for (auto& [v, ch] : region_children_[sl]) covered[v] = gen;
                auto use = [&](Inst* o, f32 bw) {
                    if (used[o->id] != gen) used[o->id] = gen, use_w[o->id] = 0;
                    use_w[o->id] += bw;
                };
                for (Block* x : region) {
                    f32 bw = measured_ ? block_freq(x) : depth_weight(x->loop_depth) * max(loop_freq(x), 0.0625f);
                    for (Inst* i : x->insts)
                        if (i->op == Op::Phi) {
                            for (usize k = 0; k < i->ops.size(); ++k)
                                if (in_region[x->preds[k]->id]) use(i->ops[k], bw);
                        } else if (!t().folded(i->id)) {
                            t().for_each_use(i, [&](Inst* o) { use(o, bw); });
                        }
                }
                LiveRanges lr = region_ranges(region);
                Vec<Pair<i32, i32>> children;
                for_each_live_in(d, [&](usize v) {
                    if (v >= n || covered[v] == gen || !intervals_[v].allowed || intervals_[v].empty()
                        || !inst_of_[v])
                        return;
                    if (inst_of_[v]->block && in_region[inst_of_[v]->block->id]) return;
                    if (loc_[v] >= 0 || loc_[v] == no_loc) return;
                    i32 ch = cut_child(v, lr, (used[v] == gen ? use_w[v] : 0.0f) + 1.0f);
                    if (ch < 0) return;
                    intervals_[ch].carries_uses = used[v] == gen;
                    children.push_back({static_cast<i32>(v), ch});
                });
                add_region(region, children);
            }
            for (Block* x : bodies[li]) in_body[x->id] = 0, in_region[x->id] = 0;
        }
        return intervals_.size() > first_child;
    }

    bool split_for_frame() {
        if (!t().frame_can_move()) return false;
        Vec<u8> in;
        Vec<Block*> roots;
        if (!wrap_regions(t().blocks_needing_frame(false), in, roots)) return false;
        bool multi = roots.size() > 1, any = false;
        usize n = usize(f_.next_id);
        for (Block* w : roots) {
            Vec<u8> rin = in;
            if (multi)
                for (Block* x : f_.blocks) rin[x->id] = in[x->id] && dom(w, x);
            while (w->preds.size() == 1 && w->preds[0]->succs.size() == 1 && w->preds[0] != f_.blocks[0]
                   && !frame_join(w->preds[0]) && !t().table_target(w->preds[0]->id) && !(multi && in[w->preds[0]->id]))
                w = w->preds[0], rin[w->id] = 1;
            if (w->preds.size() != 1 || (w->preds[0]->succs.size() < 2 && !frame_join(w->preds[0]))) break;
            if (!multi) {
                Vec<u8> in_now;
                if (wrap_region(t().blocks_needing_frame(true), in_now) == w && !(freq_of(f_, w).freq < frame_share && params_moved())) return false;
            }
            Vec<Block*> body;
            for (Block* x : f_.blocks)
                if (rin[x->id]) body.push_back(x);
            LiveRanges lr = region_ranges(body);
            Vec<Pair<i32, i32>> children;
            if (n_spills_ == 0 && !any)
                pre_split_ = intervals_;
            for_each_live_in(w, [&](usize v) {
                if (v >= n || !intervals_[v].allowed || intervals_[v].empty() || !inst_of_[v]) return;
                if (inst_of_[v]->block && rin[inst_of_[v]->block->id]) return;
                i32 c = cut_child(v, lr, intervals_[v].weight);
                if (c < 0) return;
                intervals_[c].carries_uses = true;
                children.push_back({static_cast<i32>(v), c});
            });
            if (children.empty()) continue;
            add_region(body, children);
            any = true;
            if (Target::frameless_outside && freq_of(f_, w).freq < frame_share)
                for (usize v = 0; v < n; ++v)
                    if (const Inst* d = inst_of_[v]; d && !(d->block && rin[d->block->id])) intervals_[v].frameless = true;
        }
        if (!any) pre_split_.clear();
        return any;
    }
    static constexpr f32 frame_share = 0.9f;
    bool params_moved() const {
        return Target::frameless_outside && any_of(f_.blocks[0]->insts, [&](const Inst* i) {
            const LiveInterval& iv = intervals_[i->id];
            return i->op == Op::Arg && loc_[i->id] >= 0 && iv.fixed_hint >= 0 && loc_[i->id] != iv.fixed_hint && iv.save_cost > 0;
        });
    }
    Vec<const Block*> frame_joins_;
    bool frame_join(const Block* b) const { return !frame_joins_.empty() && contains(frame_joins_, b); }
    Vec<Pair<Block*, Block*>> exits_;
    Block* wrap_region(const Vec<u8>& need, Vec<u8>& in) {
        if (need[0]) return nullptr;
        if (t().stack_params()) return nullptr;
        Block* w = nullptr;
        for (Block* b : f_.blocks)
            if (need[b->id]) w = w ? nca(w, b) : b;
        for (int tries = 0; w && w != f_.blocks[0] && tries < 8; ++tries, w = w->idom)
            if (!no_frame_root(w) && region_of(need, &w, 1, in)) return w;
        return nullptr;
    }
    Block* nca(Block* a, const Block* b) const {
        while (!dom(a, b)) a = a->idom;
        return a;
    }
    bool no_frame_root(const Block* b) const {
        return b->loop_depth > 0 || t().table_target(b->id);
    }
    Vec<Block*> region_work_;
    bool region_of(const Vec<u8>& need, Block* const* roots, usize n_roots, Vec<u8>& in) {
        in.assign(f_.blocks.size(), 0);
        Vec<Block*>& work = region_work_;
        for (usize k = 0; k < n_roots; ++k) {
            work.assign(1, roots[k]);
            while (!work.empty()) {
                Block* x = take_back(work);
                in[x->id] = 2;
                for (Block* c : x->dom_children()) work.push_back(c);
            }
        }
        for (Block* x : f_.blocks)
            if (need[x->id]) in[x->id] = 1, work.push_back(x);
        while (!work.empty()) {
            Block* x = take_back(work);
            for (Block* p : x->preds)
                if (in[p->id] == 2) in[p->id] = 1, work.push_back(p);
        }
        exits_.clear();
        for (Block* x : f_.blocks)
            if (in[x->id] == 1)
                for (Block* y : x->succs) {
                    if (in[y->id] == 1) continue;
                    if (t().table_touch(x) || t().table_touch(y) || (x->succs.size() != 1 && y->preds.size() != 1))
                        return false;
                    exits_.push_back({x, y});
                }
        for (u8& k : in) k = k == 1;
        return true;
    }

    bool wrap_regions(const Vec<u8>& need, Vec<u8>& in, Vec<Block*>& roots) {
        roots.clear();
        if (Block* w = wrap_region(need, in)) {
            if (freq_ready_ && loop_freq(w) > 0.05f) {
                Vec<u8> in2;
                if (several_regions(need, in2, roots, loop_freq(w) - 0.05f)) {
                    in = std::move(in2);
                    return true;
                }
                region_of(need, &w, 1, in);
            }
            roots.assign(1, w);
            return true;
        }
        return several_regions(need, in, roots, 0.95f);
    }
    bool several_regions(const Vec<u8>& need, Vec<u8>& in, Vec<Block*>& roots, f32 limit) {
        roots.clear();
        if (need[0] || !freq_ready_ || t().stack_params()) return false;
        Block* entry = f_.blocks[0];
        for (Block* b : f_.blocks) {
            if (!need[b->id]) continue;
            Block* r = b;
            while (r != entry && no_frame_root(r)) r = r->idom;
            if (r == entry) return false;
            bool covered = false, nulled = false;
            for (Block*& q : roots) {
                if (dom(q, r)) covered = true;
                else if (dom(r, q)) q = nullptr, nulled = true;
            }
            if (nulled) roots.erase(std::remove(roots.begin(), roots.end(), nullptr), roots.end());
            if (!covered) roots.push_back(r);
            if (roots.size() > 256) return false;
        }
        for (bool merged = true; merged;) {
            merged = false;
            for (usize i = 0; i < roots.size() && !merged; ++i)
                for (usize j = i + 1; j < roots.size() && !merged; ++j) {
                    Block* d = nca(roots[i], roots[j]);
                    while (d != entry && no_frame_root(d)) d = d->idom;
                    if (d == entry || loop_freq(d) > loop_freq(roots[i]) + loop_freq(roots[j]) + 0.01f)
                        continue;
                    roots[i] = d;
                    roots.erase(roots.begin() + j);
                    for (Block*& q : roots)
                        if (q != d && dom(d, q)) q = nullptr;
                    roots.erase(std::remove(roots.begin(), roots.end(), nullptr), roots.end());
                    merged = true;
                }
        }
        if (roots.size() < 2) return false;
        f32 q = 0;
        for (Block* r : roots) q += loop_freq(r);
        if (q > limit) return false;
        if (!region_of(need, roots.data(), roots.size(), in)) return false;
        for (Block* r : roots)
            for (Block* p : r->preds)
                if (in[p->id] || t().table_touch(p)) return false;
        return true;
    }
    bool frame_wraps() {
        Vec<u8> in;
        Vec<Block*> roots;
        return wrap_regions(t().blocks_needing_frame(true), in, roots);
    }

    i32 loc_at(i32 v, Block* b) const {
        if (any_split_)
            for (usize k = block_regions_[b->id].size(); k-- > 0;)
                for (auto& [pv, c] : region_children_[block_regions_[b->id][k]])
                    if (pv == v) return loc_[c];
        return any_split_ && split_home_[v] != no_loc ? split_home_[v]
                                                                          : loc_[v];
    }
    bool live_in_at(i32 v, Block* s) const {
        i32 g = live_idx_[v];
        return g >= 0 && (live_in_[usize(s->id) * words_ + usize(g) / 64] >> (g & 63)) & 1;
    }
    void split_moves(Block* p, Block* s, Vec<PMove>& moves) {
        if (!any_split_ || block_regions_[p->id] == block_regions_[s->id]) return;
        split_stamp_gen_ += 3;
        u32 g = split_stamp_gen_;
        for (i32 sl : block_regions_[p->id])
            for (auto& [v, c] : region_children_[sl])
                split_stamp_[v] = g, child_at_p_[v] = c;
        for (i32 sl : block_regions_[s->id])
            for (auto& [v, c] : region_children_[sl]) {
                u32& st = split_stamp_[v];
                st = st == g || st == g + 2 ? g + 2 : g + 1;
                child_at_s_[v] = c;
            }
        auto consider = [&](i32 v) {
            u32& st = split_stamp_[v];
            if (st < g) return;
            bool in_p = st == g || st == g + 2, in_s = st == g + 1 || st == g + 2;
            st = 0;
            if (!live_in_at(v, s)) return;
            i32 home = split_home_[v];
            i32 src = in_p ? loc_[child_at_p_[v]] : home;
            i32 dst = in_s ? loc_[child_at_s_[v]] : home;
            if (usize(v) < remat_.size() && remat_[v]) {
                if (dst < 0) return;
                if (src < 0) src = no_loc;
            }
            if (any_def_slot_ && dst < 0 && dst == def_slot_[v]) return;
            if (src == dst) return;
            Inst* d = inst_of_[v];
            if (dst == home && home < 0 && (!d || !d->block || loc_at(v, d->block) == home)) return;
            moves.push_back({dst, src, d});
        };
        for (i32 sl : block_regions_[p->id])
            for (auto& [v, c] : region_children_[sl]) consider(v);
        for (i32 sl : block_regions_[s->id])
            for (auto& [v, c] : region_children_[sl]) consider(v);
    }
    void finish_splits() {
        if (!any_split_) return;
        usize n = usize(f_.next_id);
        split_home_.assign(n, no_loc);
        split_stamp_.assign(n, 0);
        child_at_p_.assign(n, 0);
        child_at_s_.assign(n, 0);
        for (usize c = n; c < intervals_.size(); ++c) {
            usize v = usize(intervals_[c].parent);
            bool follows = Target::follow_outer_part && c < outer_of_.size() && outer_of_[c] >= 0 && loc_[c] >= 0
                && (intervals_[c].carries_uses || loc_[outer_of_[c]] >= 0);
            if (loc_[c] == no_loc || (loc_[v] < 0 && !follows && (!intervals_[c].carries_uses || loc_[c] < 0))) loc_[c] = loc_[v];
            if (intervals_[c].dormant && loc_[c] == loc_[v]) intervals_[c].ranges.clear();
        }
        bool any = false;
        for (auto& list : region_children_) {
            usize k = 0;
            for (auto& e : list) {
                usize c = usize(e.second);
                i32 outer = c < outer_of_.size() && outer_of_[c] >= 0 ? outer_of_[c] : e.first;
                if (loc_[c] != loc_[outer]) list[k++] = e;
            }
            list.resize(k);
            for (auto& [v, c] : list) split_home_[v] = loc_[v], any = true;
        }
        any_split_ = any;
    }

    void allocate() {
        RegAllocConfig cfg(*rf_);
        cfg.clobbers = &call_positions_;
        cfg.clobbers_of = call_masks_.empty() || target_os_macos ? nullptr : &call_masks_;
        cfg.kept_args = &kept_args_;
        cfg.fixed_points = &alloc_scratch_;
        cfg.spill_at = opt_ ? &spill_at_ : nullptr;
        cfg.own_slots = f_.calls_setjmp;
        if (opt_) {
            compute_call_freq();
            split_info_.built = 0;
            split_info_.build = [](void* ctx, int stage) { static_cast<FuncAlloc*>(ctx)->build_split_info(stage); };
            split_info_.ctx = this;
            cfg.split = &split_info_;
            cfg.from_def = &from_def_list_;
            cfg.edge_freq = [](void* ctx, i32 p, i32 s) {
                FuncAlloc& g = *static_cast<FuncAlloc*>(ctx);
                const Block* pb = g.f_.blocks[p];
                const Block* sb = g.f_.blocks[s];
                bool jump = pb->insts.size() == 1 && pb->preds.size() == 1 && pb->preds[0]->succs.size() > 1
                    && !g.dom(sb, pb) && (sb->insts.size() < 2 || sb->insts[1]->op != Op::Phi);
                return g.edge_freq(pb, sb) * (jump ? 2.0f : 1.0f);
            };
            cfg.edge_ctx = this;
        }
        loc_.assign(intervals_.size(), no_loc);
        remat_.clear();
        from_def_list_.clear(), any_def_slot_ = false;
        set_save_costs(0);
        if (!opt_ && (n_spills_ = local_scan(intervals_, cfg, loc_)) >= 0) return t().finish_allocation();
        usize n0 = intervals_.size();
        n_spills_ = linear_scan(intervals_, cfg, loc_);
        if (!opt_) return t().finish_allocation();
        Vec<LiveInterval> kids(intervals_.begin() + n0, intervals_.end());
        undo_splits(intervals_, n0);
        init_splits();
        loops_found_ = false;
        bool split = split_for_frame();
        if (n_spills_ > 0) split |= split_at_loops();
        if (n_spills_ > 0) split |= split_cold_regions();
        if (split) {
            Vec<i32> first_loc = pre_split_.empty() ? Vec<i32>{} : loc_;
            loc_.assign(intervals_.size(), no_loc);
            set_save_costs(n0);
            usize n1 = intervals_.size();
            if (Target::follow_outer_part) cfg.outer = &outer_of_;
            n_spills_ = linear_scan(intervals_, cfg, loc_);
            add_alloc_splits(n1);
            finish_splits();
            if (!pre_split_.empty() && !frame_wraps()) {
                intervals_ = std::move(pre_split_);
                loc_ = std::move(first_loc);
                n_spills_ = 0;
                from_def_list_.clear();
                init_splits();
                any_split_ = false;
                redo_alloc_splits(kids);
            }
            pre_split_.clear();
        } else {
            redo_alloc_splits(kids);
        }
        t().finish_allocation();
    }
    SplitInfo split_info_;
    f32 block_freq(const Block* b) const { return max(freq_of(f_, b).freq, 1.0f / 64); }
    f32 loop_freq(const Block* b) const { return freq_of(f_, b).loop_freq; }
    f32 weight_of(const Block* b) {
        f32 w = depth_weight(b->loop_depth);
        if (!opt_) return w;
        need_block_freq();
        if (measured_) return block_freq(b);
        return Target::freq_weights ? w * max(loop_freq(b), 0.0625f) : std::clamp(freq_of(f_, b).freq, w * 0.25f, w);
    }
    f32 edge_freq(const Block* p, const Block* s) {
        need_block_freq();
        f32 f = block_freq(p);
        if (measured_) {
            if (p->succs.size() < 2) return f;
            if (f32 m = measured_share(f_, p, s); m >= 0) return f * max(m, 1.0f / 64);
            return min(f, block_freq(s));
        }
        if (s->loop_depth >= p->loop_depth) return f * succ_share(f_, p, s);
        return f / depth_weight(min(p->loop_depth - s->loop_depth, 6));
    }

    void build_split_info(int stage) {
        usize nb = f_.blocks.size();
        SplitInfo& si = split_info_;
        if (stage == 1) {
            need_block_freq();
            build_inst_of();
            si.use_blocks = [](void* ctx, i32 v, Vec<Pair<i32, f32>>& out) {
                FuncAlloc& g = *static_cast<FuncAlloc*>(ctx);
                auto add = [&](const Block* b) { out.push_back({b->id, g.block_freq(b)}); };
                Inst* d = g.inst_of_[v];
                if (d && d->block && d->op != Op::Phi) add(d->block);
                if constexpr (requires { g.t().split_uses(v, add); }) return g.t().split_uses(v, add);
                for (Inst* u : g.uses_[v]) {
                    if (!u->block) continue;
                    if (u->op != Op::Phi) add(u->block);
                }
            };
            si.spill_cost = [](void* ctx, i32 v) { return static_cast<FuncAlloc*>(ctx)->t().spill_cost(v); };
            si.ctx = this;
            si.n_values = f_.next_id;
            si.uses.clear(), si.use_at.clear(), si.reload.clear();
            return;
        }
        si.from = block_from_, si.to = block_to_;
        si.freq.clear(), si.edges.clear(), si.freq.reserve(nb);
        si.edges_at.assign(nb, UINT32_MAX), si.n_succ.assign(nb, 0), si.n_pred.assign(nb, 0);
        for (Block* b : f_.blocks) si.freq.push_back(t().is_table_root(b) ? -1.0f : block_freq(b));
        si.add_edges = [](void* ctx, i32 k) {
            FuncAlloc& g = *static_cast<FuncAlloc*>(ctx);
            SplitInfo& si = g.split_info_;
            Block* b = g.f_.blocks[k];
            auto edge_cost = [&](Block* p, Block* s) {
                if (g.t().is_table_root(p)) return s->preds.size() == 1 ? g.block_freq(s) : -1.0f;
                if (p->succs.size() == 1) return g.block_freq(p);
                return s->preds.size() == 1 && !g.t().table_touch(s) ? g.block_freq(s) : -1.0f;
            };
            si.edges_at[k] = u32(si.edges.size());
            si.n_succ[k] = u32(b->succs.size()), si.n_pred[k] = u32(b->preds.size());
            for (Block* x : b->succs) si.edges.push_back({x->id, edge_cost(b, x)});
            for (Block* x : b->preds) si.edges.push_back({x->id, edge_cost(x, b)});
        };
    }

    void add_alloc_splits(usize from) {
        for (usize c = from; c < intervals_.size(); ++c) {
            usize sl = region_children_.size();
            i32 v = intervals_[c].parent;
            while (v >= f_.next_id) v = intervals_[v].parent;
            region_children_.push_back({{v, i32(c)}});
            if (intervals_[c].parent >= f_.next_id) {
                outer_of_.resize(intervals_.size(), -1);
                outer_of_[c] = intervals_[c].parent;
            }
            for (const LiveRange& r : intervals_[c].ranges)
                for (i32 k = split_info_.block_at(r.from);
                     k < i32(f_.blocks.size()) && split_info_.from[k] < r.to; ++k) {
                    Vec<i32>& bl = block_regions_[k];
                    if (bl.empty() || bl.back() != i32(sl)) bl.push_back(i32(sl));
                }
            any_split_ = true;
        }
    }
    void redo_alloc_splits(Vec<LiveInterval>& kids) {
        if (kids.empty()) return;
        usize from = intervals_.size();
        for (LiveInterval& c : kids) {
            LiveRanges& p = intervals_[c.parent].ranges;
            p = subtract(p, c.ranges);
            intervals_.push_back(std::move(c));
        }
        add_alloc_splits(from);
        finish_splits();
    }

    void find_def_slots() {
        if (!any_split_ || from_def_list_.empty()) return;
        constexpr i32 wanted = no_loc + 1;
        def_slot_.assign(usize(f_.next_id), no_loc);
        for (i32 r : from_def_list_) {
            usize u = usize(r);
            if (loc_[u] >= 0 && inst_of_[u] && !t().folded(u) && !remat_[u]) def_slot_[u] = wanted;
        }
        for (const auto& list : region_children_)
            for (auto& [v, c] : list) {
                i32& d = def_slot_[v];
                i32 l = loc_[c];
                if (d == wanted && l < 0 && l != no_loc) d = l, any_def_slot_ = true;
            }
        for (i32 r : from_def_list_)
            if (def_slot_[r] == wanted) def_slot_[r] = no_loc;
    }

    Vec<f32> call_freq_;
    Vec<i32> call_block_;
    struct CallSave {
        Inst* konst;
        i32 slot;
        i8 reg;
        bool no_reload = false;
        bool dom_saved = false;
    };
    Vec<Vec<CallSave>> call_saves_;
    Vec<u32> save_stamp_;
    i32 first_save_slot_ = 0;
    u32 block_stamp_ = 0;

    void compute_call_freq() {
        call_freq_.assign(call_positions_.size(), 1.0f);
        call_block_.assign(call_positions_.size(), 0);
        if (call_positions_.empty()) return;
        need_block_freq();
        usize k = 0;
        for (Block* b : f_.blocks) {
            f32 f = measured_ ? block_freq(b) : max(loop_freq(b), 0.0625f) * depth_weight(b->loop_depth);
            while (k < call_positions_.size() && call_positions_[k] < block_from_[b->id]) ++k;
            for (; k < call_positions_.size() && call_positions_[k] < block_to_[b->id]; ++k) {
                call_freq_[k] = f;
                call_block_[k] = b->id;
            }
        }
        for (usize k = 0; k < call_insts_.size(); ++k)
            if (call_insts_[k]->op == Op::Call && call_insts_[k]->callee == &f_)
                call_freq_[k] = max(call_freq_[k], 1.0f);
            else if (call_insts_[k]->op == Op::Call && call_insts_[k]->callee->is_runtime
                     && call_insts_[k]->callee->name == "__ftl_ubsan") [[unlikely]]
                call_freq_[k] = 1.0f / 1024;
    }
    bool freq_ready_ = false;
    void need_block_freq() {
        if (!freq_ready_) compute_block_freq(f_), freq_ready_ = true;
    }

    Vec<u32> calls_before_;
    usize calls_upto(i32 x) const { return calls_before_[usize(x + 1) / 2]; }
    void set_save_costs(usize from) {
        if (!opt_ || call_positions_.empty()) return;
        if (calls_before_.empty()) {
            calls_before_.assign(usize(block_to_[f_.blocks.back()->id]) / 2 + 2, 0);
            for (i32 p : call_positions_) ++calls_before_[usize(p) / 2 + 1];
            for (usize q = 1; q < calls_before_.size(); ++q) calls_before_[q] += calls_before_[q - 1];
        }
        for (usize v = from; v < intervals_.size(); ++v) {
            LiveInterval& iv = intervals_[v];
            iv.save_cost = -1;
            if (!iv.allowed) continue;
            f32 cost = 0, enough = max(iv.weight, preserved_cost);
            i32 last_block = -1;
            for (const LiveRange& r : iv.ranges)
                for (usize k = calls_upto(r.from), e = calls_upto(r.to); k < e && cost < enough; ++k) {
                    cost += call_freq_[k];
                    if (call_block_[k] != last_block) cost += call_freq_[k], last_block = call_block_[k];
                }
            iv.save_cost = cost;
        }
    }

    void promote_in_loops() {
        usize nb = f_.blocks.size(), n = usize(f_.next_id);
        block_segs_.clear();
        block_segs_.resize(nb);
        pre_loads_.clear();
        pre_loads_.resize(nb);
        loop_slot_.assign(n, no_loc);
        Vec<Block*>& headers = loop_headers_;
        Vec<Vec<Block*>>& bodies = loop_bodies_;
        if (!loops_found_) headers.clear(), bodies.clear(), find_loops(headers, bodies), loops_found_ = true;
        struct LCand {
            f32 benefit;
            i32 v;
            usize loop;
        };
        Vec<LCand> cands;
        Vec<Block*> pre(headers.size(), nullptr);
        Vec<RegMask> loop_lost(headers.size(), 0);
        Vec<Vec<u8>> in_loop(headers.size());
        Vec<f32> w(n, 0);
        Vec<i32> touched;
        for (usize li = 0; li < headers.size(); ++li) {
            Vec<u8>& in = in_loop[li];
            in.assign(nb, 0);
            for (Block* x : bodies[li]) in[x->id] = 1;
            Block* P = nullptr;
            int outside = 0;
            for (Block* p : headers[li]->preds)
                if (!in[p->id]) P = p, ++outside;
            if (outside != 1 || P->succs.size() != 1 || !P->terminator() || P->terminator()->op != Op::Br) continue;
            if (t().table_target(headers[li]->id)) continue;
            pre[li] = P;
            for (Block* x : bodies[li]) {
                f32 bw = weight_of(x);
                for (Inst* i : x->insts) {
                    if (t().folded(i->id) || i->op == Op::Phi || i->op == Op::Arg) continue;
                    t().for_each_use(i, [&](Inst* o) {
                        if (spilled_at(o, x) && o->block && !in[o->block->id]) {
                            if (w[o->id] == 0) touched.push_back(o->id);
                            w[o->id] += bw;
                        }
                    });
                }
            }
            sort(touched);
            for (i32 v : touched) {
                cands.push_back({w[v], v, li});
                w[v] = 0;
            }
            touched.clear();
        }
        stable_sort(cands, [](const LCand& a, const LCand& b) {
            return a.benefit > b.benefit;
        });
        if (cands.empty()) return;
        Vec<Vec<usize>> promoted_in(n);
        Vec<RegMask> loop_fixed(headers.size(), 0);
        Vec<u8> loop_fixed_done(headers.size(), 0);
        Vec<u8> fit_state(headers.size() * num_regs, 0);
        Vec<Ty> ty_of(n, Ty::None);
        for (Inst* i : insts_of(f_)) ty_of[i->id] = i->ty;
        for (const LCand& c : cands) {
            usize li = c.loop;
            Block* P = pre[li];
            bool overlap = false;
            for (usize other : promoted_in[c.v])
                for (Block* x : bodies[li]) overlap |= in_loop[other][x->id] != 0;
            if (overlap) continue;
            i32 pbr = pos_[P->terminator()->id], pend = block_to_[P->id];
            if (!loop_fixed_done[li]) {
                loop_fixed_done[li] = 1;
                RegMask fx = scratch_in(pbr, pend);
                RegMask lost = 0;
                for (Block* x : bodies[li]) {
                    fx |= scratch_in(block_from_[x->id], block_to_[x->id]);
                    lost |= lost_in(block_from_[x->id], block_to_[x->id]);
                }
                loop_fixed[li] = fx;
                loop_lost[li] = lost;
            }
            RegMask fixed = loop_fixed[li];
            RegMask lost = loop_lost[li];
            auto fits = [&](i32 r) {
                if (fixed >> r & 1) return false;
                u8& st = fit_state[li * num_regs + usize(r)];
                if (st) return st == 1;
                bool ok = reg_free_in(r, pbr, pend);
                for (usize k = 0; ok && k < bodies[li].size(); ++k)
                    ok = reg_free_in(r, block_from_[bodies[li][k]->id], block_to_[bodies[li][k]->id]);
                st = ok ? 1 : 2;
                return ok;
            };
            i32 chosen = -1;
            for (i8 r :
                 rf_->order[t().is_xmm_ty(ty_of[c.v]) ? RegisterFile::Float : RegisterFile::Int])
                if (chosen < 0 && (rf_->preserved(r) ? kept_whole(c.v, r) : !(lost >> r & 1)) && fits(r)) chosen = r;
            if (chosen < 0) continue;
            promoted_ |= RegMask{1} << chosen;
            for (usize l = 0; l < headers.size(); ++l)
                if (fit_state[l * num_regs + usize(chosen)] == 1)
                    fit_state[l * num_regs + usize(chosen)] = 0;
            promoted_in[c.v].push_back(li);
            pre_loads_[P->id].push_back({c.v, i8(chosen)});
            occupy(chosen, pbr, pend);
            for (Block* x : bodies[li]) {
                block_segs_[x->id].push_back({c.v, i8(chosen)});
                occupy(chosen, block_from_[x->id], block_to_[x->id]);
            }
        }
    }

    bool kept_whole(i32 v, i32 r) const {
        return (used_mask_ >> r & 1) != 0 && (!is_vec_ty(inst_of_[v]->ty) || (intervals_[v].allowed >> r & 1));
    }
    void promote_in_regions() {
        usize nb = f_.blocks.size(), n = usize(f_.next_id);
        entry_loads_.clear();
        if (nb < 2) return;
        Vec<i32> region(nb, -1);
        Vec<i32> in_count(nb, 0);
        Vec<u8> ok(nb, 0);
        for (Block* b : f_.blocks) {
            usize id = usize(b->id);
            Inst* term = b->terminator();
            ok[id] = term && (term->op == Op::Br || term->op == Op::CondBr) && !t().table_target(id)
                && !call_in(block_from_[id], block_to_[id]);
        }
        Vec<Vec<Block*>> regions;
        Scratch<Vec<Block*>> work, blocks;
        for (Block* e : f_.blocks) {
            if (!ok[e->id] || region[e->id] != -1) continue;
            i32 rid = i32(regions.size());
            blocks.clear();
            blocks.push_back(e);
            region[e->id] = rid;
            work.push_back(e);
            while (!work.empty()) {
                Block* x = take_back(work);
                for (Block* s : x->succs) {
                    if (!ok[s->id] || region[s->id] != -1) continue;
                    if (++in_count[s->id] < i32(s->preds.size())) continue;
                    region[s->id] = rid;
                    blocks.push_back(s);
                    work.push_back(s);
                }
            }
            for (Block* x : blocks)
                for (Block* s : x->succs) in_count[s->id] = 0;
            if (blocks.size() >= 2) regions.push_back(std::move(blocks));
            else region[e->id] = -2;
        }
        if (regions.empty()) return;
        struct RCand {
            f32 benefit;
            Inst* v;
        };
        Vec<RCand> cands;
        Vec<f32> w(n, 0);
        Vec<i32> last_blk(n, -1), nblk(n, 0);
        Vec<Inst*> touched;
        Vec<u8> need(nb, 0), used(nb, 0);
        Vec<Block*> need_list;
        for (usize rid = 0; rid < regions.size(); ++rid) {
            const Vec<Block*>& R = regions[rid];
            Block* E = R[0];
            auto in_r = [&](const Block* x) { return region[x->id] == i32(rid); };
            for (Block* x : R) {
                f32 bf = block_freq(x);
                auto visit = [&](Inst* i, Inst* o) {
                    usize ov = usize(o->id);
                    if (last_blk[ov] == x->id || t().is_xmm_ty(o->ty) || !o->block || in_r(o->block)
                        || !spilled_at(o, x) || t().reads_slot_operand(i, o))
                        return;
                    if (any_of(block_segs_[x->id], [&](const auto& seg) {
                            return seg.first == o->id;
                        }))
                        return;
                    if (last_blk[ov] == -1) touched.push_back(o);
                    last_blk[ov] = x->id;
                    w[ov] += bf;
                    nblk[ov]++;
                };
                for (Inst* i : x->insts)
                    if (!t().folded(i->id) && i->op != Op::Phi && i->op != Op::Arg) t().for_each_use_by(i, visit);
            }
            cands.clear();
            for (Inst* v : touched) {
                usize uv = usize(v->id);
                f32 gain = w[uv] - block_freq(E);
                if (nblk[uv] >= 2 && gain > 0) cands.push_back({gain, v});
                w[uv] = 0, nblk[uv] = 0, last_blk[uv] = -1;
            }
            touched.clear();
            stable_sort(cands, [](const RCand& a, const RCand& b) {
                return a.benefit > b.benefit;
            });
            for (const RCand& c : cands) {
                Inst* v = c.v;
                for (Block* x : R) used[x->id] = 0;
                for (Block* x : R) {
                    for (Inst* i : x->insts) {
                        if (t().folded(i->id) || i->op == Op::Phi || i->op == Op::Arg || used[x->id]) continue;
                        t().for_each_use(i, [&](Inst* o) { used[x->id] |= o == v; });
                    }
                }
                need_list.clear();
                for (Block* x : R)
                    if (used[x->id]) need[x->id] = 1, need_list.push_back(x);
                for (usize k = 0; k < need_list.size(); ++k)
                    for (Block* p : need_list[k]->preds)
                        if (in_r(p) && !need[p->id] && need_list[k] != E) need[p->id] = 1, need_list.push_back(p);
                bool fine = true;
                RegMask fixed = 0;
                for (Block* x : need_list) {
                    fine = fine && spilled_at(v, x);
                    if (v->op == Op::Phi)
                        for (Block* s : x->succs) fine = fine && s != v->block;
                    for (auto& [lv, lr] : block_segs_[x->id]) fine = fine && lv != v->id;
                    fixed |= scratch_in(block_from_[x->id], block_to_[x->id]);
                }
                i32 chosen = -1;
                if (fine)
                    for (i8 r : rf_->order[RegisterFile::Int]) {
                        if (chosen >= 0 || rf_->preserved(r) || (region_avoid_ >> r & 1) || (fixed >> r & 1)) continue;
                        bool free = true;
                        for (usize k = 0; free && k < need_list.size(); ++k)
                            free = reg_free_in(r, block_from_[need_list[k]->id], block_to_[need_list[k]->id]);
                        if (free) chosen = r;
                    }
                if (chosen >= 0) {
                    if (entry_loads_.empty()) entry_loads_.resize(nb);
                    entry_loads_[E->id].push_back({v->id, i8(chosen)});
                    for (Block* x : need_list) {
                        block_segs_[x->id].push_back({v->id, i8(chosen)});
                        occupy(chosen, block_from_[x->id], block_to_[x->id]);
                    }
                }
                for (Block* x : need_list) need[x->id] = 0;
            }
        }
    }

    void promote_spilled_uses() {
        usize n = usize(f_.next_id);
        home_loc_ = loc_;
        if (first_save_slot_ == 0) return;
        bool any = false;
        for (usize v = 0; v < n && !any; ++v) any = loc_[v] < 0 && loc_[v] != no_loc;
        if (!any) return;
        build_occupancy();
        promote_in_loops();
        promote_in_regions();
        struct Cand {
            i32 v, first, last, count;
            bool def;
            Ty ty;
            i32 idx;
        };
        Vec<i32> cand_of(n, -1);
        Vec<i32> last_user(n, -1);
        seg_at_.clear();
        seg_at_.resize(n);
        slot_of_.assign(n, no_loc);
        for (Block* b : f_.blocks) {
            Vec<Cand> cands;
            Vec<Vec<Inst*>> cuses;
            Vec<Inst*> cvals;
            usize since = 0;
            for (Inst* i : b->insts) {
                if (t().folded(i->id) || i->op == Op::Phi || i->op == Op::Arg) continue;
                t().for_each_use(i, [&](Inst* o) {
                    if (!spilled_here(o, b) || last_user[o->id] == i->id) return;
                    for (auto& [lv, lr] : block_segs_[b->id])
                        if (lv == o->id) return;
                    last_user[o->id] = i->id;
                    i32& c = cand_of[o->id];
                    if (c < 0 || cands[c].v != o->id) {
                        c = i32(cands.size());
                        cands.push_back({o->id, i->id, i->id, 0, false, o->ty, i32(cuses.size())});
                        cuses.emplace_back(), cvals.push_back(o);
                    }
                    cuses[cands[c].idx].push_back(i);
                    cands[c].last = i->id;
                    cands[c].count += spilled_at(o, b) || !t().reads_slot_operand(i, o);
                });
                if (t().calls(i)) {
                    for (usize k = since; k < cands.size(); ++k) cand_of[cands[k].v] = -1, last_user[cands[k].v] = -1;
                    since = cands.size();
                } else if (spilled_at(i, b) && defines_value(i)) {
                    cand_of[i->id] = i32(cands.size());
                    cands.push_back({i->id, i->id, i->id, 0, true, i->ty, i32(cuses.size())});
                    cuses.emplace_back(1, i), cvals.push_back(i);
                }
            }
            for (Cand& c : cands) cand_of[c.v] = -1, last_user[c.v] = -1;
            stable_sort(cands, [](const Cand& a, const Cand& b) {
                return a.count > b.count;
            });
            auto try_segment = [&](const Cand& c) {
                if (c.count < (c.def ? 1 : 2)) return false;
                i32 lo = c.def ? pos_[c.first] : pos_[c.first] - 1, hi = pos_[c.last];
                RegMask lost = lost_in(lo, hi);
                bool vec = t().is_xmm_ty(c.ty);
                i32 chosen = -1;
                RegMask fixed_blocked = scratch_in(lo, hi);
                auto try_reg = [&](i32 r) {
                    if (chosen >= 0 || (fixed_blocked >> r & 1) || !reg_free_in(r, lo, hi)) return;
                    chosen = r;
                };
                for (i8 r : rf_->order[vec ? RegisterFile::Float : RegisterFile::Int])
                    if (rf_->preserved(r) ? kept_whole(c.v, r) : !(lost >> r & 1)) try_reg(r);
                if (chosen < 0) return false;
                promoted_ |= RegMask{1} << chosen;
                occupy(chosen, lo, hi);
                seg_at_[c.first].push_back(
                    {c.v, i8(chosen), c.def ? SegEvent::Def : SegEvent::Load}
                );
                seg_at_[c.last].push_back({c.v, i8(chosen), SegEvent::End});
                return true;
            };
            for (const Cand& c : cands) {
                if (try_segment(c)) continue;
                const Vec<Inst*>& us = cuses[c.idx];
                if (us.size() < 3) continue;
                Inst* v = cvals[c.idx];
                auto reg_use = [&](const Inst* u) { return t().reads_slot_operand(u, v) ? 0 : 1; };
                Cand r{c.v, us[0]->id, us[0]->id, c.def ? 0 : reg_use(us[0]), c.def, c.ty, c.idx};
                bool split = false;
                for (usize j = 1; j <= us.size(); ++j) {
                    if (j < us.size() && pos_[us[j]->id] - pos_[r.last] <= 16) {
                        r.last = us[j]->id, r.count += reg_use(us[j]);
                        continue;
                    }
                    if (j == us.size() && !split) break;
                    try_segment(r);
                    split = true;
                    if (j < us.size()) r = {c.v, us[j]->id, us[j]->id, reg_use(us[j]), false, c.ty, c.idx};
                }
            }
        }
    }

    void build_occupancy() {
        if (occ_built_) return;
        occ_built_ = true;
        occ_.assign(num_regs, {});
        const Vec<i32>& locs = home_loc_.empty() ? loc_ : home_loc_;
        usize count[num_regs] = {};
        for (usize v = 0; v < intervals_.size(); ++v)
            if (i32 l = locs[v]; l >= 0) count[l] += intervals_[v].ranges.size();
        for (usize r = 0; r < num_regs; ++r)
            if (count[r]) occ_[r].reserve(count[r]);
        for (usize v = 0; v < intervals_.size(); ++v)
            if (i32 l = locs[v]; l >= 0)
                for (const LiveRange& r : intervals_[v].ranges) occ_[l].push_back(r);
        for (auto& o : occ_)
            sort(o, range_starts_before);
    }
    RegMask scratch_in(i32 lo, i32 hi) const {
        RegMask m = 0;
        auto it = std::lower_bound(
            scratch_points_.begin(), scratch_points_.end(), lo,
            [](const Pair<i32, RegMask>& x, i32 p) { return x.first < p; }
        );
        for (; it != scratch_points_.end() && it->first <= hi; ++it) m |= it->second;
        return m;
    }
    bool call_in(i32 lo, i32 hi) const { return !call_positions_.empty() && calls_upto(lo) < calls_upto(hi); }
    RegMask lost_in(i32 lo, i32 hi) const {
        if (!call_in(lo, hi)) return 0;
        if (call_masks_.empty()) return rf_->caller_saved;
        RegMask m = 0;
        for (usize k = calls_upto(lo), e = calls_upto(hi); k < e; ++k) m |= call_masks_[k];
        return m;
    }
    bool reg_free_in(i32 r, i32 lo, i32 hi) const {
        const auto& o = occ_[r];
        auto it = std::lower_bound(o.begin(), o.end(), lo, [](const LiveRange& x, i32 p) { return x.to <= p; });
        return it == o.end() || it->from >= hi;
    }
    void occupy(i32 r, i32 lo, i32 hi) {
        auto& o = occ_[r];
        LiveRange lr{lo, hi};
        o.insert(std::lower_bound(o.begin(), o.end(), lr, range_starts_before), lr);
    }
};

}
