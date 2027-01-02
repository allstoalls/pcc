// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "backend/regalloc.h"

namespace Ftl::Backend {

void LiveInterval::set_from(i32 from) {
    if (ranges.empty()) ranges.push_back({from, from + 1});
    else ranges.back().from = from;
}

void LiveInterval::finish() { reverse(ranges); }

static i32 group_root(Vec<LiveInterval>& ivs, i32 v) {
    while (ivs[v].group >= 0) {
        i32 p = ivs[v].group;
        if (ivs[p].group >= 0) ivs[v].group = ivs[p].group;
        v = p;
    }
    return v;
}

void join_groups(Vec<LiveInterval>& ivs, i32 a, i32 b) {
    a = group_root(ivs, a);
    b = group_root(ivs, b);
    if (a != b) ivs[b].group = a;
}

void split_ranges(const LiveRanges& r, const LiveRanges& lr, LiveRanges& keep, LiveRanges& cut) {
#ifdef FTL_CHECKED
    for (const LiveRange& x : r)
        if (x.from >= x.to) fatal("internal: split_ranges: an empty live range [%d, %d)", x.from, x.to);
#endif
    usize j = 0;
    auto at = lr.empty() ? r.end() : std::ranges::upper_bound(r, lr[0].from, {}, &LiveRange::to);
    keep.append(r.begin(), at);
    for (; at != r.end(); ++at) {
        const LiveRange& x = *at;
        i32 from = x.from;
        while (j < lr.size() && lr[j].to <= from) ++j;
        if (j == lr.size()) break;
        for (usize jj = j; from < x.to; ++jj) {
            if (jj >= lr.size() || lr[jj].from >= x.to) {
                keep.push_back({from, x.to});
                break;
            }
            if (lr[jj].from > from) keep.push_back({from, lr[jj].from});
            i32 cf = max(from, lr[jj].from), ct = min(x.to, lr[jj].to);
            if (cf < ct) cut.push_back({cf, ct});
            from = max(from, lr[jj].to);
        }
    }
    keep.append(at, r.end());
}

namespace {

f32 weight_per_length(f32 weight, i32 len) { return weight / (f32(len) * 0.5f + 25.0f); }

template <class List, class A, class B> List merge_ranges(const A& a, const B& b) {
    List out;
    out.reserve(a.size() + b.size());
    usize i = 0, j = 0;
    while (i < a.size() || j < b.size()) {
        const LiveRange& r = j == b.size() || (i < a.size() && a[i].from < b[j].from) ? a[i++] : b[j++];
        if (!out.empty() && out.back().to >= r.from) out.back().to = max(out.back().to, r.to);
        else out.push_back(r);
    }
    return out;
}

template <class A, class B> bool overlap(const A& a, const B& b, usize i = 0, usize j = 0) {
    while (i < a.size() && j < b.size()) {
        if (a[i].to <= b[j].from) ++i;
        else if (b[j].to <= a[i].from) ++j;
        else return true;
    }
    return false;
}

static i32 find_root(Vec<i32>& up, i32 v) {
    while (up[v] != v) v = up[v] = up[up[v]];
    return v;
}
static RegMask clobbers_in(const RegAllocConfig& cfg, i32 v, const LiveRanges& ranges) {
    RegMask m = 0;
    const auto& c = *cfg.clobbers;
    const auto& kept = *cfg.kept_args;
    auto it = c.begin();
    for (const LiveRange& r : ranges)
        for (it = std::lower_bound(it, c.end(), r.from); it != c.end() && *it < r.to; ++it) {
            u32 k = u32(it - c.begin());
            RegMask lost = (*cfg.clobbers_of)[k];
            if (lost & ~m)
                for (auto a = std::ranges::lower_bound(kept, k, {}, &KeptArg::call); a != kept.end() && a->call == k; ++a)
                    if (a->v == v) lost &= ~a->reg;
            m |= lost;
        }
    return m;
}
struct SlotPool {
    template <class T> using Lowest = std::priority_queue<T, Vec<T>, std::greater<T>>;
    Lowest<Pair<i32, i32>> busy;
    Lowest<i32> free;
    i32 n = 0;
    i32 take(i32 from, i32 to) {
        for (; !busy.empty() && busy.top().first <= from; busy.pop()) free.push(busy.top().second);
        if (free.empty()) free.push(n++);
        i32 slot = free.top();
        free.pop(), busy.push({to, slot});
    return slot;
}
};

class LinearScan {
   public:
    LinearScan(Vec<LiveInterval>& ivs, const RegAllocConfig& cfg, Vec<i32>& loc)
        : ivs_(ivs), cfg_(cfg), loc_(loc), base_n_(ivs.size()) {
        spares([](auto&... c) { borrow_bundle(c...); });
        cursor_.assign(ivs.size(), 0);
        next_change_.assign(ivs.size(), no_edge);
        order_mask_ = cfg.order_mask;
        if (cfg.spill_at) cfg.spill_at->assign(ivs.size(), -1);
        reg_.assign(ivs.size(), -1);
        clobber_known_.assign(ivs.size(), 0), clobber_masks_.assign(ivs.size(), 0);
        fixed_known_.assign(ivs.size(), 0);
        if (cfg.fixed_points)
            for (const FixedPoint& e : *cfg.fixed_points) fixed_all_ |= e.regs;
    }

    i32 run() {
        Vec<i32> order;
        weight_per_len_.assign(ivs_.size(), 0);
        has_child_.assign(ivs_.size(), 0);
        Vec<i32> parent_len;
        auto length = [&](i32 v) {
            i32 len = 0;
            for (const LiveRange& r : ivs_[v].ranges) len += r.to - r.from;
            return len;
        };
        for (usize v = 0; v < ivs_.size(); ++v) {
            const LiveInterval& iv = ivs_[v];
            if (iv.parent >= 0) has_child_[iv.parent] |= 1;
            if (!iv.allowed || iv.empty()) continue;
            i32 len = iv.dormant ? 0 : length(i32(v));
            if (iv.parent >= 0 && (iv.dormant || !iv.carries_uses)) {
                if (parent_len.empty()) parent_len.assign(ivs_.size(), -1);
                i32& pl = parent_len[iv.parent];
                if (pl < 0) pl = length(iv.parent);
                len += iv.dormant ? pl : pl / 50;
            }
            weight_per_len_[v] = weight_per_length(iv.weight, len);
            if (!iv.dormant) {
                order.push_back(i32(v));
                continue;
            }
            if (first_dormant_.empty()) first_dormant_.assign(ivs_.size(), -1), next_dormant_.assign(ivs_.size(), -1);
            usize p = usize(iv.parent);
            next_dormant_[v] = first_dormant_[p];
            first_dormant_[p] = i32(v);
        }
        {
            Vec<u64> keys;
            keys.reserve(order.size());
            for (i32 v : order)
                keys.push_back(u64(u32(ivs_[v].start())) << 33
                               | u64(ivs_[v].parent < 0) << 32 | u32(v));
            sort(keys);
            for (usize k = 0; k < keys.size(); ++k) order[k] = i32(u32(keys[k]));
        }
        {
            const Vec<i32>* cl = cfg_.clobbers && !cfg_.clobbers->empty() ? cfg_.clobbers : nullptr;
            const Vec<FixedPoint>* sc = cfg_.fixed_points && !cfg_.fixed_points->empty() ? cfg_.fixed_points : nullptr;
            usize ci = 0, si = 0;
            prefer_saved_.assign(ivs_.size(), 0);
            for (i32 v : order) {
                const LiveRanges& rs = ivs_[v].ranges;
                if (rs.size() != 1) {
                    if (covers_clobber(v)) prefer_saved_[group_root(ivs_, v)] |= clobbers(v);
                    continue;
                }
                i32 from = rs[0].from, to = rs[0].to;
                bool c = false;
                if (cl) {
                    while (ci < cl->size() && (*cl)[ci] < from) ++ci;
                    c = ci < cl->size() && (*cl)[ci] < to;
                }
                clobber_known_[v] = u8(1 | (c ? 2 : 0));
                if (c) prefer_saved_[group_root(ivs_, v)] |= clobbers(v);
                RegMask m = 0;
                if (sc) {
                    while (si < sc->size() && (*sc)[si].pos < from) ++si;
                    for (usize k = si; k < sc->size() && (*sc)[k].pos <= to && m != fixed_all_; ++k) m |= (*sc)[k].regs_for(v);
                }
                fixed_known_[v] = m + 1;
            }
        }
        saving_ = false;
        allocate_all(order);
        if (mark_savable(order)) {
            f32 first = cost(order);
            Vec<i32> loc1 = loc_, reg1 = reg_, spilled1 = spilled_, web1, from_def1 = from_def_;
            Sparse<WebRanges> web_ranges1;
            Vec<LiveInterval> kids1(ivs_.begin() + base_n_, ivs_.end());
            Vec<i32> saved1;
            for (i32 v : order)
                if (ivs_[v].saved) saved1.push_back(v);
            swap(web1, web_), swap(web_ranges1, web_ranges_);
            saving_ = true;
            reset();
            allocate_all(order);
            if (cost(order) >= first) {
                undo();
                for (LiveInterval& c : kids1) cut(std::move(c));
                loc_ = std::move(loc1), reg_ = std::move(reg1), spilled_ = std::move(spilled1);
                web_ = std::move(web1), web_ranges_ = std::move(web_ranges1), from_def_ = std::move(from_def1);
                for (i32 v : order) ivs_[v].saved = false;
                for (i32 v : saved1) ivs_[v].saved = true;
            }
        }
        recolor_copies();
        join_spilled_copies();
        if (cfg_.from_def) *cfg_.from_def = from_def_;
        return assign_slots();
    }

    ~LinearScan() { spares([](auto&... c) { give_back_bundle(c...); }); }
    template <class F>
    void spares(F&& f) {
        f(cursor_, reg_, spilled_, active_, inactive_, prefer_saved_, weight_per_len_, moved_, first_dormant_,
          next_dormant_, woken_, force_, want_save_, web_, web_ranges_, children_, clobber_known_,
          clobber_masks_, fixed_known_, has_child_, next_change_);
    }

   private:
    void reset() {
        undo();
        if (cfg_.spill_at) std::fill(cfg_.spill_at->begin(), cfg_.spill_at->end(), -1);
        std::fill(cursor_.begin(), cursor_.end(), 0);
        std::fill(next_change_.begin(), next_change_.end(), no_edge);
        std::fill(reg_.begin(), reg_.end(), -1);
        std::fill(loc_.begin(), loc_.end(), no_loc);
        spilled_.clear(), active_.clear(), inactive_.clear(), moved_.clear(), woken_.clear();
        inactive_from_ = INT32_MAX;
    }
    bool before(i32 a, i32 b) const {
        if (ivs_[a].start() != ivs_[b].start()) return ivs_[a].start() < ivs_[b].start();
        bool ca = ivs_[a].parent >= 0, cb = ivs_[b].parent >= 0;
        if (ca != cb) return ca;
        return a < b;
    }
    void scan(const Vec<i32>& order) {
        auto later = [&](i32 a, i32 b) { return before(b, a); };
        usize k = 0;
        while (k < order.size() || !woken_.empty()) {
            i32 cur;
            if (!woken_.empty() && (k == order.size() || before(woken_.front(), order[k]))) {
                std::pop_heap(woken_.begin(), woken_.end(), later);
                cur = take_back(woken_);
            } else {
                cur = order[k++];
            }
            scan_order_ = &order, scan_k_ = k;
            allocate(cur);
        }
    }
    void spill(i32 v, i32 pos) {
        if (cfg_.spill_at) (*cfg_.spill_at)[v] = pos;
        reg_[v] = -1;
        ivs_[v].saved = false;
        i32 p = ivs_[v].parent;
        if (p >= 0 && ivs_[v].carries_uses && reg_[p] < 0 && !ivs_[p].ranges.empty() && !ivs_[v].ranges.empty()
            && ivs_[p].ranges.front().from < ivs_[v].ranges.front().from)
            loc_[v] = no_loc;
        else spilled_.push_back(v);
        wake(v, pos);
    }
    void push_woken(i32 c) {
        woken_.push_back(c);
        std::push_heap(woken_.begin(), woken_.end(), [this](i32 a, i32 b) { return before(b, a); });
    }
    void wake(i32 v, i32 pos) {
        for (i32 c = first_dormant(v); c >= 0; c = next_dormant_[c])
            if (ivs_[c].start() >= pos) {
                push_woken(c);
            } else {
                wake(c, pos);
            }
    }
    void allocate_all(const Vec<i32>& order) {
        force_.clear();
        scan(order);
        recolor();
        coalesce(order);
        if (!moved_.empty()) {
            force_.assign(ivs_.size(), 0);
            for (i32 q : moved_) force_[web_root(q)] = 1;
            for (i32 v : spilled_) force_[v] = force_[web_root(v)];
            reset();
            scan(order);
            recolor();
            coalesce(order);
        }
    }
    f32 cost(const Vec<i32>& order) const {
        f32 c = 0;
        RegMask used = 0;
        for (i32 v : order) {
            if (reg_[v] < 0) c += ivs_[v].weight;
            else if (ivs_[v].saved) c += ivs_[v].save_cost;
            else used |= RegMask{1} << reg_[v];
            for (auto [h, w, edge] : ivs_[v].copies)
                if (reg_[h] != reg_[v] || reg_[v] < 0) c += w * 0.5f;
        }
        return c + preserved_cost * f32(__builtin_popcountll(used & ~cfg_.clobber_mask));
    }
    bool mark_savable(const Vec<i32>& order) {
        if (!cfg_.clobbers || cfg_.clobbers->empty()) return false;
        f32 reg_cost[64] = {};
        RegMask crossing = 0;
        for (i32 v : order) {
            i32 r = reg_[v];
            if (r < 0 || (cfg_.clobber_mask >> r & 1)) continue;
            const LiveInterval& iv = ivs_[v];
            if (!covers_clobber(v)) continue;
            bool can = iv.save_cost >= 0 && iv.parent < 0;
            reg_cost[r] += can ? iv.save_cost : preserved_cost;
            crossing |= RegMask{1} << r;
        }

        f32 gain = 0;
        for (i32 v : spilled_) {
            const LiveInterval& iv = ivs_[v];
            f32 limit = save_limit(iv);
            bool no_preserved = !(iv.allowed & ~cfg_.clobber_mask);
            if (iv.save_cost > 0 && iv.save_cost < limit && (no_preserved || iv.copies.empty()) && iv.parent < 0
                && (no_preserved || limit - iv.save_cost >= 16))
                gain += limit - iv.save_cost;
        }
        for (i32 r = 0; r < 64; ++r)
            if ((crossing >> r & 1) && reg_cost[r] < preserved_cost) gain += preserved_cost - reg_cost[r];
        if (gain < 1) return false;
        want_save_.assign(ivs_.size(), 0);
        for (i32 v : order) {
            i32 r = reg_[v];
            if (r >= 0 && (crossing >> r & 1) && reg_cost[r] < preserved_cost) want_save_[v] = 1;
        }
        return true;
    }
    f32 save_limit(const LiveInterval& iv) const {
        return iv.allowed & ~cfg_.clobber_mask ? iv.weight * 0.25f : iv.weight;
    }
    Vec<LiveInterval>& ivs_;
    const RegAllocConfig& cfg_;
    Vec<i32>& loc_;
    usize base_n_;

    void cut(LiveInterval&& c, LiveRanges* kept = nullptr) {
        LiveInterval& p = ivs_[c.parent];
        LiveRanges keep, in;
        if (kept)
            keep = std::move(*kept);
        else split_ranges(p.ranges, c.ranges, keep, in);
        p.ranges = std::move(keep);
        clobber_known_[c.parent] = 0, clobber_masks_[c.parent] = 0, fixed_known_[c.parent] = 0, cursor_[c.parent] = 0, next_change_[c.parent] = no_edge;
        inactive_from_ = no_edge;
        i32 parent = c.parent;
        ivs_.push_back(std::move(c));
        resize_state(ivs_.size());
        has_child_[parent] |= 2;
    }
    void resize_state(usize n) {
        cursor_.resize(n, 0), next_change_.resize(n, no_edge), reg_.resize(n, -1), loc_.resize(n, no_loc);
        clobber_known_.resize(n, 0), clobber_masks_.resize(n, 0), fixed_known_.resize(n, 0), has_child_.resize(n, 0), prefer_saved_.resize(n, 0);
        weight_per_len_.resize(n, 0);
        if (cfg_.spill_at) cfg_.spill_at->resize(n, -1);
        if (!first_dormant_.empty()) first_dormant_.resize(n, -1), next_dormant_.resize(n, -1);
        if (!force_.empty()) force_.resize(n, 0);
        if (!want_save_.empty()) want_save_.resize(n, 0);
    }
    void undo() {
        if (ivs_.size() == base_n_) return;
        for (usize c = base_n_; c < ivs_.size(); ++c) {
            i32 p = ivs_[c].parent;
            clobber_known_[p] = 0, clobber_masks_[p] = 0, fixed_known_[p] = 0, next_change_[p] = no_edge;
            inactive_from_ = no_edge;
            has_child_[p] &= 1;
        }
        undo_splits(ivs_, base_n_);
        resize_state(base_n_);
    }
    bool live_at(i32 v, i32 pos) const { return ranges_cover(ivs_[v].ranges, pos); }
    const SplitInfo& split_info(u8 stage = 2) const {
        SplitInfo& si = *cfg_.split;
        while (si.built < stage) si.build(si.ctx, si.built + 1), ++si.built;
        return si;
    }
    void overlap_blocks(i32 v, const LiveRanges& with, Vec<i32>& bl, usize cap) const {
        const SplitInfo& si = split_info();
        const auto& a = ivs_[v].ranges;
        for (usize i = cursor_[v], j = 0; i < a.size() && j < with.size() && bl.size() <= cap;) {
            i32 lo = max(a[i].from, with[j].from), hi = min(a[i].to, with[j].to);
            for (i32 k = lo < hi ? si.block_at(lo) : i32(si.from.size());
                 k < i32(si.from.size()) && si.from[k] < hi; ++k)
                if (bl.empty() || bl.back() != k) bl.push_back(k);
            if (a[i].to <= with[j].to) ++i;
            else ++j;
        }
    }
    static constexpr f32 split_fac = 0.5f;
    static constexpr f32 min_split_gain = 1.0f;
    bool saving_ = false;
    RegMask cur_clobbers_ = 0;
    RegMask cur_fixed_blocked_ = 0;
    i32 split_says_evict_ = -1;
    Vec<u8> no_split_;
    Vec<i32> call_blocks_;
    Vec<RegMask> call_masks_;
    Vec<i32> conflict_[64];
    static constexpr usize max_split_blocks = 20;
    static constexpr usize max_victim_blocks = 80;
    i32 try_split(i32 cur, RegMask held) {
        const LiveInterval& iv = ivs_[cur];
        RegMask cand = iv.allowed & ~held & order_mask_;
        if (!cand || (!no_split_.empty() && no_split_[cur])) return -1;
        if (split_fac * uses_of(cur)[-1].second < min_split_gain) return -1;
        const SplitInfo& si = split_info();
        if (meets_inactive(cur))
            for (i32 v : inactive_)
                if (i32 r = reg_[v]; cand >> r & 1) overlap_blocks(v, iv.ranges, conflict_[r], 4 * max_split_blocks);
        if (cfg_.clobbers && (cand & cfg_.clobber_mask) && covers_clobber(cur)) {
            RegMask clobbered = cand & clobbers(cur);
            cand &= ~clobbered;
            usize calls = 0;
            const auto& c = *cfg_.clobbers;
            for (const LiveRange& x : iv.ranges)
                calls += usize(std::lower_bound(c.begin(), c.end(), x.to)
                                            - std::lower_bound(c.begin(), c.end(), x.from));
            if (calls <= max_split_blocks) {
                cand |= clobbered;
                Vec<i32>& cb = call_blocks_;
                cb.clear();
                Vec<RegMask>& cm = call_masks_;
                cm.clear();
                for (const LiveRange& x : iv.ranges)
                    for (auto it = std::lower_bound(c.begin(), c.end(), x.from); it != c.end() && *it < x.to; ++it)
                        cb.push_back(si.block_at(*it)), cm.push_back(clobbers_at(usize(it - c.begin())));
                for (RegMask m = clobbered; m; m &= m - 1) {
                    i32 r = __builtin_ctzll(m);
                    Vec<i32>& bl = conflict_[r];
                    for (usize q = 0; q < cb.size(); ++q) {
                        i32 k = cb[q];
                        if (!(cm[q] >> r & 1)) continue;
                        if (bl.size() > 4 * max_split_blocks) break;
                        if (bl.empty() || bl.back() != k) bl.push_back(k);
                    }
                }
            }
        }
        if (cfg_.fixed_points && fixed_mask(cur)) {
            const auto& sc = *cfg_.fixed_points;
            i32 k = -1, next = INT32_MIN;
            for (const LiveRange& x : iv.ranges) {
                auto it = std::lower_bound(sc.begin(), sc.end(), x.from, [](const FixedPoint& e, i32 p) {
                    return e.pos < p;
                });
                for (; it != sc.end() && it->pos <= x.to; ++it) {
                    RegMask m = cand & it->regs_for(cur);
                    if (!m) continue;
                    if (it->pos >= next) {
                        k = si.block_at(it->pos);
                        next = k + 1 < i32(si.from.size()) ? si.from[usize(k) + 1] : INT32_MAX;
                    }
                    for (; m; m &= m - 1) {
                        Vec<i32>& bl = conflict_[__builtin_ctzll(m)];
                        if (bl.size() <= 4 * max_split_blocks && (bl.empty() || bl.back() != k)) bl.push_back(k);
                    }
                }
            }
        }
        RegMask partner = partner_regs(cur);
        i32 best = -1;
        for (i8 r : cfg_.order) {
            Vec<i32>& bl = conflict_[r];
            if (!(cand >> r & 1) || bl.empty()) continue;
            sort_unique(bl);
            if (bl.size() > max_split_blocks) continue;
            bool p = partner >> r & 1, pb = best >= 0 && (partner >> best & 1);
            if (best < 0 || p > pb || (p == pb && bl.size() < conflict_[best].size())) best = r;
        }
        Vec<i32> chosen;
        if (best >= 0) swap(chosen, conflict_[best]);
        for (Vec<i32>& bl : conflict_) bl.clear();
        f32 best_in = 0;
        f32 gain = best < 0 ? 0 : split_gain(cur, chosen, best_in);
        if (best < 0 || gain <= min_split_gain / 2) {
            if (no_split_.empty()) no_split_.assign(base_n_, 0);
            no_split_[cur] = 1;
            return -1;
        }
        {
            f32 loss[64], wcost[64];
            evict_losses(cur, loss, wcost);
            f32 split_loss = split_fac * uses_of(cur)[-1].second - gain;
            i32 er = -1;
            for (i8 r : cfg_.order) {
                if (!(iv.allowed >> r & 1) || (cur_fixed_blocked_ >> r & 1)) continue;
                if (cur_clobbers_ >> r & 1) continue;
                if (wcost[r] < weight_per_len_[cur] && loss[r] < split_loss && (er < 0 || loss[r] < loss[er])) er = r;
            }
            if (er >= 0) {
                split_says_evict_ = er;
                return -1;
            }
        }
        push_woken(split_off(cur, chosen, best_in));
        return best;
    }
    i32 split_for_partner(i32 cur, i32 chosen, RegMask fixed) {
        const LiveInterval& iv = ivs_[cur];
        if (!cfg_.edge_freq) return -1;
        i32 r = -1;
        f32 best_w = 0, chosen_w = 0;
        for (const LiveCopy& copy : iv.copies) {
            i32 pr = reg_[copy.partner];
            if (pr < 0 || copy.weight < 8.0f) continue;
            f32 w = cfg_.edge_freq(cfg_.edge_ctx, copy.edge.first, copy.edge.second);
            if (pr == chosen) chosen_w += w;
            else if (w > best_w && (iv.allowed >> pr & 1) && !(fixed >> pr & 1) && (order_mask_ >> pr & 1))
                r = pr, best_w = w;
        }
        if (r < 0 || best_w <= chosen_w) return -1;
        const SplitInfo& si = split_info();
        Vec<i32>& bl = conflict_[r];
        bl.clear();
        for (i32 v : active_)
            if (reg_[v] == r) overlap_blocks(v, iv.ranges, bl, max_split_blocks);
        if (meets_inactive(cur))
            for (i32 v : inactive_)
                if (reg_[v] == r) overlap_blocks(v, iv.ranges, bl, max_split_blocks);
        Vec<i32> chosen_bl;
        swap(chosen_bl, bl);
        if (chosen_bl.empty() || chosen_bl.size() > max_split_blocks) return -1;
        for (i32 k : chosen_bl)
            if (si.freq[k] < 0 || 4 * si.freq[k] > best_w) return -1;
        sort_unique(chosen_bl);
        f32 w_in = 0;
        f32 gain = split_gain(cur, chosen_bl, w_in);
        if (gain <= 0 || best_w - chosen_w <= 2 * split_moves_ + w_in) return -1;
        push_woken(split_off(cur, chosen_bl, w_in));
        return r;
    }
    Vec<u32> in_stamp_, live_stamp_;
    u32 in_gen_ = 0;
    f32 split_moves_ = 0;
    Vec<Pair<i32, f32>> part_uses_;
    Vec<i32> part_at_;
    const Pair<i32, f32>* part_uses_of(i32 v) {
        const SplitInfo& si = split_info();
        if (part_at_.size() < base_n_) part_at_.resize(base_n_, -1);
        if (part_at_[v] < 0) {
            i32 root = v;
            while (root >= si.n_values) root = ivs_[root].parent;
            const Pair<i32, f32>* ub = uses_of(root);
            usize at = part_uses_.size();
            part_uses_.push_back({0, 0});
            f32 t = 0;
            const LiveRanges& rs = ivs_[v].ranges;
            usize j = 0;
            for (const Pair<i32, f32>* e = ub; e != ub + ub[-1].first; ++e) {
                i32 bf = si.from[e->first], bt = si.to[e->first];
                while (j < rs.size() && rs[j].to <= bf) ++j;
                if (j < rs.size() && rs[j].from < bt) part_uses_.push_back(*e), t += e->second;
            }
            part_uses_[at] = {i32(part_uses_.size() - at - 1), t};
            part_at_[v] = i32(at);
        }
        return part_uses_.data() + part_at_[v] + 1;
    }
    const Pair<i32, f32>* uses_of(i32 v) {
        split_info(1);
        SplitInfo& si = *cfg_.split;
        if (v >= si.n_values) return part_uses_of(v);
        if (si.use_at.size() < base_n_) si.use_at.resize(base_n_, -1);
        if (si.use_at[v] < 0) {
            Vec<Pair<i32, f32>>& ub = si.uses;
            usize at = ub.size();
            ub.push_back({-1, 0});
            si.use_blocks(si.ctx, v, ub);
            std::sort(ub.begin() + (at + 1), ub.end(),
                      [](const Pair<i32, f32>& x, const Pair<i32, f32>& y) { return x.first < y.first; });
            f32 t = 0;
            for (usize q = at + 1; q < ub.size(); ++q) t += ub[q].second;
            ub[at] = {i32(ub.size() - at - 1), t};
            si.use_at[v] = i32(at);
        }
        return si.uses.data() + si.use_at[v] + 1;
    }
    f32 split_gain(i32 v, Vec<i32>& bl, f32& w_in, bool victim = false) {
        SplitInfo& si = *cfg_.split;
        usize nb = si.from.size();
        if (in_stamp_.size() != nb) in_stamp_.assign(nb, 0), live_stamp_.assign(nb, 0), in_gen_ = 0;
        u32 gen = ++in_gen_;
        auto live_start = [&](i32 k) {
            u32& st = live_stamp_[k];
            if ((st >> 1) != gen) st = gen << 1 | (live_at(v, si.from[k]) ? 1u : 0u);
            return (st & 1) != 0;
        };
        for (i32 k : bl) in_stamp_[k] = gen;
        auto in = [&](i32 k) { return in_stamp_[k] == gen; };
        i32 home = si.block_at(ivs_[v].start());
        if (in(home)) return 0;
        const Pair<i32, f32>* ub = uses_of(v);
        const Pair<i32, f32>* ub_end = ub + ub[-1].first;
        f32 total = ub[-1].second;
        auto uses_in = [&](i32 k) {
            const Pair<i32, f32>* it =
                std::lower_bound(ub, ub_end, k, [](const Pair<i32, f32>& x, i32 b) { return x.first < b; });
            f32 w = 0;
            for (; it != ub_end && it->first == k; ++it) w += it->second;
            return w;
        };
        auto live_into = [&](i32 s) {
            return live_start(s) && !(s == home && ivs_[v].start() == si.from[s] && v < si.n_values);
        };
        constexpr f32 no_moves = 1e30f;
        auto cost = [](f32 c) { return c < 0 ? no_moves : c; };
        auto edges = [&](i32 k, f32& to_in, f32& to_out) {
            to_in = to_out = 0;
            bool live_in = live_into(k);
            u32 e, end;
            si.edge_range(k, false, e, end);
            for (; live_in && e < end; ++e) {
                i32 p = si.edges[e].block;
                if (p != k) (in(p) ? to_in : to_out) += cost(si.edges[e].cost);
            }
            si.edge_range(k, true, e, end);
            for (; e < end; ++e) {
                i32 x = si.edges[e].block;
                if (x != k && live_into(x)) (in(x) ? to_in : to_out) += cost(si.edges[e].cost);
            }
        };
        constexpr f32 fac = split_fac;
        if (victim) {
            f32 w0 = 0;
            for (i32 k : bl) w0 += uses_in(k);
            if (4 * w0 >= fac * (total - w0)) return 0;
        }
        for (int step = 0; step < 2 && bl.size() <= max_split_blocks; ++step) {
            i32 best = -1;
            f32 best_delta = 0;
            for (usize q = 0; q < bl.size(); ++q) {
                i32 k = bl[q];
                auto consider = [&](i32 y) {
                    if (in(y) || y == home || si.freq[y] < 0 || !live_start(y)) return;
                    f32 to_in, to_out;
                    edges(y, to_in, to_out);
                    f32 d = to_in - to_out - fac * uses_in(y);
                    if (best < 0 || d > best_delta) best = y, best_delta = d;
                };
                for (int dir = 0; dir < 2; ++dir) {
                    u32 e, end;
                    si.edge_range(k, dir == 1, e, end);
                    for (; e < end; ++e) consider(si.edges[e].block);
                }
            }
            if (best < 0 || best_delta < 0) break;
            bl.push_back(best);
            in_stamp_[best] = gen;
        }
        sort(bl);
        f32 moves = 0;
        w_in = 0;
        for (i32 k : bl) {
            if (si.freq[k] < 0) return 0;
            f32 to_in, to_out;
            edges(k, to_in, to_out);
            moves += to_out;
            w_in += uses_in(k);
            if (victim && 3 * moves + 4 * w_in >= fac * (total - w_in)) return 0;
        }
        if (moves >= no_moves) return 0;
        split_moves_ = moves;
        return fac * (total - w_in) - moves;
    }
    i32 split_off(i32 v, const Vec<i32>& bl, f32 w_in) {
        const SplitInfo& si = *cfg_.split;
        LiveInterval c;
        for (i32 k : bl) {
            if (!c.ranges.empty() && c.ranges.back().to == si.from[k]) c.ranges.back().to = si.to[k];
            else c.ranges.push_back({si.from[k], si.to[k]});
        }
        LiveRanges keep, part;
        split_ranges(ivs_[v].ranges, c.ranges, keep, part);
        c.ranges = std::move(part);
        c.weight = w_in;
        c.allowed = ivs_[v].allowed;
        c.parent = v;
        c.hints[0] = v;
        c.carries_uses = true;
        i32 len = 0;
        for (const LiveRange& x : c.ranges) len += x.to - x.from;
        f32 cw = weight_per_length(c.weight, len);
        cut(std::move(c), &keep);
        i32 id = i32(ivs_.size()) - 1;
        weight_per_len_[id] = cw;
        return id;
    }
    bool split_victim(i32 v, i32 cur) {
        if (!cfg_.split || usize(v) >= base_n_ || ivs_[v].parent >= 0 || ivs_[v].saved
            || ivs_[v].ranges.size() > 4 * max_victim_blocks)
            return false;
        if (split_fac * uses_of(v)[-1].second < min_split_gain) return false;
        Vec<i32>& bl = conflict_[0];
        overlap_blocks(v, ivs_[cur].ranges, bl, max_victim_blocks);
        f32 w_in = 0, gain = bl.empty() || bl.size() > max_victim_blocks ? 0 : split_gain(v, bl, w_in, true);
        f32 copies = ivs_[v].phi_ring >= 0 ? split_fac * ivs_[v].copy_weight : 0;
        bool ok = gain > 0 && (split_moves_ + w_in) * 4 < gain + split_moves_ + copies;
        if (ok) {
            i32 c = split_off(v, bl, w_in);
            spill(c, ivs_[cur].start());
        }
        bl.clear();
        return ok;
    }
    Vec<i32> next_change_;
    static constexpr i32 no_edge = -1;
    i32 inactive_from_ = INT32_MAX;
    bool meets_inactive(i32 cur) const { return inactive_from_ < ivs_[cur].end(); }
    RegMask order_mask_ = 0;
    Vec<u32> cursor_;
    Vec<i32> reg_;
    Vec<i32> spilled_;
    Vec<i32> active_, inactive_;
    Vec<RegMask> prefer_saved_;
    Vec<f32> weight_per_len_;
    Vec<i32> moved_;
    Vec<i32> first_dormant_, next_dormant_;
    i32 first_dormant(i32 v) const { return first_dormant_.empty() ? -1 : first_dormant_[v]; }
    Vec<i32> woken_;
    Vec<u8> has_child_;
    Vec<u8> force_;
    Vec<u8> want_save_;

    bool covers(i32 v, i32 pos) {
        const auto& r = ivs_[v].ranges;
        u32& c = cursor_[v];
        while (c < r.size() && r[c].to <= pos) ++c;
        return c < r.size() && r[c].from <= pos;
    }
    bool intersects(i32 v, i32 cur) const {
        const auto& a = ivs_[v].ranges;
        const auto& b = ivs_[cur].ranges;
        usize i = cursor_[v];
        if (i >= a.size() || b.empty() || a[i].from >= b.back().to) return false;
        auto j = b.size() < 8 ? b.begin() : std::partition_point(b.begin(), b.end(), [&](const LiveRange& x) { return x.to <= a[i].from; });
        return overlap(a, b, i, usize(j - b.begin()));
    }
    mutable Vec<u8> clobber_known_;
    mutable Vec<RegMask> clobber_masks_;
    mutable Vec<u64> fixed_known_;
    RegMask clobbers_at(usize k) const { return cfg_.clobbers_of ? (*cfg_.clobbers_of)[k] : cfg_.clobber_mask; }
    RegMask clobbers(i32 cur) const {
        if (!covers_clobber(cur)) return 0;
        if (!cfg_.clobbers_of) return cfg_.clobber_mask;
        RegMask& m = clobber_masks_[cur];
        i32 root = cur;
        while (ivs_[root].parent >= 0) root = ivs_[root].parent;
        if (!m) m = clobbers_in(cfg_, root, ivs_[cur].ranges);
        return m;
    }
    RegMask fixed_all_ = 0;
    [[gnu::always_inline]] bool covers_clobber(i32 cur) const {
        u8& k = clobber_known_[cur];
        if (!k) k = u8(1 | (covers_clobber_uncached(cur) ? 2 : 0));
        return k & 2;
    }
    RegMask fixed_mask(i32 cur) const {
        u64& k = fixed_known_[cur];
        if (!k) k = fixed_mask_uncached(cur) + 1;
        return k - 1;
    }
    bool covers_clobber_uncached(i32 cur) const {
        if (!cfg_.clobbers || cfg_.clobbers->empty()) return false;
        const auto& c = *cfg_.clobbers;
        auto it = c.begin();
        for (const LiveRange& r : ivs_[cur].ranges) {
            it = std::lower_bound(it, c.end(), r.from);
            if (it == c.end()) return false;
            if (*it < r.to) return true;
        }
        return false;
    }

    RegMask fixed_mask_uncached(i32 cur) const {
        if (!cfg_.fixed_points || cfg_.fixed_points->empty()) return 0;
        const auto& sc = *cfg_.fixed_points;
        RegMask m = 0;
        auto it = sc.begin();
        for (const LiveRange& r : ivs_[cur].ranges) {
            it = lower_bound_from(it, sc.end(), r.from, [](const FixedPoint& x, i32 p) { return x.pos < p; });
            for (; it != sc.end() && it->pos <= r.to && m != fixed_all_; ++it) m |= it->regs_for(cur);
        }
        return m;
    }

    bool outer_part_in_reg(i32 cur) const {
        if (!cfg_.outer) return false;
        auto outer = [&](i32 c) { return usize(c) < cfg_.outer->size() ? (*cfg_.outer)[c] : -1; };
        for (i32 o = outer(cur); o >= 0; o = outer(o))
            if (reg_[o] >= 0) return true;
        return false;
    }
    void allocate(i32 cur) {
        const LiveInterval& iv = ivs_[cur];
        i32 pos = iv.start(), cur_end = iv.end();
        RegMask held = 0;
        for (usize k = 0; k < active_.size();) {
            i32 v = active_[k];
            if (pos < next_change_[v]) {
                held |= RegMask{1} << reg_[v];
                ++k;
            } else if (ivs_[v].end() <= pos) {
                active_[k] = active_.back();
                active_.pop_back();
            } else if (!covers(v, pos)) {
                next_change_[v] = ivs_[v].ranges[cursor_[v]].from;
                inactive_.push_back(v), inactive_from_ = min(inactive_from_, next_change_[v]);
                active_[k] = active_.back();
                active_.pop_back();
            } else {
                next_change_[v] = ivs_[v].ranges[cursor_[v]].to;
                held |= RegMask{1} << reg_[v];
                ++k;
            }
        }
        RegMask blocked = ~iv.allowed | held;
        auto block_inactive = [&](i32 v) {
            if (next_change_[v] < cur_end && !(blocked >> reg_[v] & 1) && intersects(v, cur))
                blocked |= RegMask{1} << reg_[v];
        };
        i32 from = INT32_MAX;
        for (usize k = 0; inactive_from_ < cur_end && k < inactive_.size();) {
            i32 v = inactive_[k];
            if (pos < next_change_[v]) {
                block_inactive(v);
                from = min(from, next_change_[v]), ++k;
            } else if (ivs_[v].end() <= pos) {
                inactive_[k] = inactive_.back();
                inactive_.pop_back();
            } else if (covers(v, pos)) {
                next_change_[v] = ivs_[v].ranges[cursor_[v]].to;
                held |= RegMask{1} << reg_[v];
                blocked |= RegMask{1} << reg_[v];
                active_.push_back(v);
                inactive_[k] = inactive_.back();
                inactive_.pop_back();
            } else {
                next_change_[v] = ivs_[v].ranges[cursor_[v]].from;
                block_inactive(v);
                from = min(from, next_change_[v]), ++k;
            }
        }
        if (inactive_from_ < cur_end) inactive_from_ = from;
        ivs_[cur].saved = false;
        if (iv.parent >= 0 && reg_[iv.parent] < 0 && !iv.carries_uses && ivs_[iv.parent].start() < iv.start()
            && !outer_part_in_reg(cur))
            return;
        if (iv.parent >= 0 && !iv.carries_uses && usize(cur) < base_n_ && (has_child_[iv.parent] & 2)) {
            i32 at = iv.start();
            for (usize p = base_n_; p < ivs_.size(); ++p)
                if (ivs_[p].parent == iv.parent && reg_[p] < 0 && !ivs_[p].ranges.empty() && ivs_[p].start() < at
                    && (live_at(i32(p), at - 1) || live_at(i32(p), at))) {
                    spill(cur, at);
                    return;
                }
        }
        if (!force_.empty() && force_[cur]) {
            spill(cur, iv.start());
            return;
        }
        RegMask fixed_blocked = fixed_mask(cur);
        blocked |= fixed_blocked;
        RegMask wanted = usize(cur) >= base_n_ ? wanted_later(cur) : 0;
        blocked |= wanted;
        bool clobbered = covers_clobber(cur);
        RegMask lost = clobbers(cur);
        i32 chosen = iv.frameless && !lost ? pick(cur, blocked | ~cfg_.clobber_mask) : -1;
        if (chosen < 0) chosen = pick(cur, blocked | lost);
        if (chosen >= 0 && cfg_.split && !wanted && usize(cur) < base_n_ && iv.parent < 0
            && !iv.copies.empty() && first_dormant(cur) < 0)
            if (i32 r = split_for_partner(cur, chosen, fixed_blocked | lost | (iv.frameless ? ~cfg_.clobber_mask : 0));
                r >= 0)
                chosen = r;
        if (cfg_.clobbers_of && lost && iv.start() == 0 && iv.parent < 0 && iv.save_cost >= 0 && iv.save_cost <= 1.25f
            && iv.fixed_hint >= 0 && chosen != iv.fixed_hint && !(blocked >> iv.fixed_hint & 1))
            chosen = iv.fixed_hint, ivs_[cur].saved = true;
        if (const LiveInterval& c = ivs_[cur]; saving_ && clobbered && c.save_cost >= 0 && c.parent < 0) {
            bool no_preserved = !(c.allowed & ~cfg_.clobber_mask);
            if (chosen < 0 ? c.save_cost < save_limit(c) && (no_preserved || c.copies.empty())
                           : want_save_[cur] != 0) {
                i32 r = pick(cur, blocked | ~cfg_.clobber_mask);
                if (r >= 0) chosen = r, ivs_[cur].saved = true;
            }
        }
        if (chosen < 0 && cfg_.split
            && (ivs_[cur].parent < 0 || (usize(cur) < base_n_ && ivs_[cur].dormant && clobbered))
            && first_dormant(cur) < 0 && !ivs_[cur].saved && ivs_[cur].ranges.size() <= 4 * max_split_blocks) {
            cur_clobbers_ = lost, cur_fixed_blocked_ = fixed_blocked, split_says_evict_ = -1;
            chosen = try_split(cur, held);
        }
        if (chosen < 0 && !wanted) chosen = evict(cur, lost, fixed_blocked, split_says_evict_);
        split_says_evict_ = -1;
        if (chosen < 0) {
            spill(cur, ivs_[cur].start());
            return;
        }
        reg_[cur] = chosen;
        loc_[cur] = chosen;
        const auto& ranges = ivs_[cur].ranges;
        next_change_[cur] = !ranges.empty() && ranges[0].from == pos ? ranges[0].to : no_edge;
        active_.push_back(cur);
    }

    const Vec<i32>* scan_order_ = nullptr;
    usize scan_k_ = 0;
    RegMask wanted_later(i32 cur) const {
        RegMask m = 0;
        const Vec<i32>& order = *scan_order_;
        i32 end = ivs_[cur].end();
        for (usize k = scan_k_; k < order.size() && ivs_[order[k]].start() < end; ++k) m |= partner_regs(order[k]);
        return m;
    }
    RegMask partner_regs(i32 x) const {
        RegMask m = 0;
        for (i32 h : ivs_[x].hints) {
            if (h < 0) continue;
            if (reg_[h] >= 0) {
                m |= RegMask{1} << reg_[h];
                continue;
            }
            for (i32 h2 : ivs_[h].hints)
                if (h2 >= 0 && h2 != x && reg_[h2] >= 0) m |= RegMask{1} << reg_[h2];
        }
        return m;
    }
    i32 pick(i32 cur, RegMask blocked) {
        if (blocked == ~RegMask{0}) return -1;
        const LiveInterval& iv = ivs_[cur];
        i32 chosen = iv.fixed_first && iv.fixed_hint >= 0 && !(blocked >> iv.fixed_hint & 1) ? iv.fixed_hint : -1;
        bool hinted = iv.hints[0] >= 0;
        if (hinted && chosen < 0 && iv.fixed_hint >= 0 && !(blocked >> iv.fixed_hint & 1))
            for (i32 h : iv.hints)
                if (h >= 0 && reg_[h] == iv.fixed_hint) {
                    chosen = iv.fixed_hint;
                    break;
                }
        if (hinted && chosen < 0)
            for (i32 h : iv.hints)
                if (h >= 0 && reg_[h] >= 0 && !(blocked >> reg_[h] & 1)) {
                    chosen = iv.copies.empty() ? reg_[h] : break_copy_cycle(cur, reg_[h], blocked);
                    break;
                }
        if (chosen >= 0 && iv.copies.size() > 1) {
            RegMask regs = 0;
            for (const auto& [p, w, edge] : iv.copies)
                if (i32 r = reg_[p]; r >= 0 && !(blocked >> r & 1)) regs |= RegMask{1} << r;
            if (!(regs & ~(RegMask{1} << chosen))) return chosen;
            bool by_freq = regs & (regs - 1) && cfg_.edge_freq;
            f32 score[64] = {};
            for (const LiveCopy& copy : iv.copies)
                if (i32 r = reg_[copy.partner]; r >= 0 && !(blocked >> r & 1))
                    score[r] += by_freq ? cfg_.edge_freq(cfg_.edge_ctx, copy.edge.first, copy.edge.second)
                                        : copy.weight;
            bool leaf = !cfg_.clobbers || cfg_.clobbers->empty();
            i32 best = chosen;
            for (const auto& [p, w, edge] : iv.copies)
                if (i32 r = reg_[p]; r >= 0 && !(blocked >> r & 1)
                    && (score[r] > score[best]
                        || (leaf && score[r] == score[best] && (cfg_.clobber_mask >> r & 1)
                            && !(cfg_.clobber_mask >> best & 1))))
                    best = r;
            if (best != chosen) chosen = break_copy_cycle(cur, best, blocked);
        }
        if (hinted)
            for (i32 h : iv.hints) {
                if (chosen >= 0 || h < 0) break;
                if (reg_[h] >= 0) continue;
                for (i32 h2 : ivs_[h].hints)
                    if (h2 >= 0 && h2 != cur && reg_[h2] >= 0 && !(blocked >> reg_[h2] & 1)) {
                        chosen = reg_[h2];
                        break;
                    }
            }
        if (chosen < 0 && iv.fixed_hint >= 0 && !(blocked >> iv.fixed_hint & 1)) chosen = iv.fixed_hint;
        if (chosen >= 0) return chosen;
        RegMask avoid_mask = 0;
        if (iv.avoid >= 0 && reg_[iv.avoid] >= 0) avoid_mask = RegMask{1} << reg_[iv.avoid];
        if (iv.avoid2 >= 0 && reg_[iv.avoid2] >= 0) avoid_mask |= RegMask{1} << reg_[iv.avoid2];
        RegMask free = ~blocked & order_mask_;
        int passes = !free ? 0 : free & avoid_mask ? 2 : 1;
        for (int pass = 0; pass < passes && chosen < 0; ++pass) {
            RegMask ok = ~blocked & (pass ? ~RegMask{0} : ~avoid_mask);
            if (RegMask kept = ok & ~prefer_saved_[group_root(ivs_, cur)]; kept & order_mask_) chosen = first_free(kept);
            if (chosen < 0) chosen = first_free(ok);
        }
        if (iv.avoid_soft && passes == 2 && chosen >= 0) chosen = soft_avoid(cur, blocked, chosen);
        if (chosen >= 0) {
            RegMask cycle = iv.copies.empty() ? 0 : phi_cycle_regs(cur);
            if (cycle >> chosen & 1) {
                RegMask same_kind = (cfg_.clobber_mask >> chosen & 1) ? cfg_.clobber_mask : ~cfg_.clobber_mask;
                if (i32 r = first_free(~blocked & same_kind & ~cycle & ~avoid_mask); r >= 0) chosen = r;
            }
        }
        return chosen;
    }

    [[gnu::noinline]] i32 soft_avoid(i32 cur, RegMask blocked, i32 chosen) {
        i32 plain = first_free(~blocked & ~prefer_saved_[group_root(ivs_, cur)]);
        if (plain < 0) plain = first_free(~blocked);
        return plain >= 0 && (cfg_.clobber_mask >> plain & 1) != (cfg_.clobber_mask >> chosen & 1) ? plain : chosen;
    }
    i32 break_copy_cycle(i32 cur, i32 chosen, RegMask blocked) const {
        if (!phi_cycle_regs(cur, cfg_.is_vector(chosen), chosen)) return chosen;
        RegMask cycle = phi_cycle_regs(cur, cfg_.is_vector(chosen));
        RegMask same_kind = (cfg_.clobber_mask >> chosen & 1) ? cfg_.clobber_mask : ~cfg_.clobber_mask;
        i32 r = first_free(~blocked & same_kind & ~cycle);
        return r >= 0 ? r : chosen;
    }
    i32 first_free(RegMask ok) const {
        for (i8 r : cfg_.order)
            if (ok >> r & 1) return r;
        return -1;
    }

    RegMask phi_cycle_regs(i32 cur, bool swaps = true, i32 only = -1) const {
        RegMask cycle = 0;
        const LiveInterval& iv = ivs_[cur];
        for (const LiveCopy& copy : iv.copies) {
            i32 p = copy.partner;
            if (reg_[p] < 0 || ivs_[p].phi_ring < 0) continue;
            int steps = 0;
            for (i32 q = ivs_[p].phi_ring; q != p && q >= 0 && steps < 32; q = ivs_[q].phi_ring, ++steps) {
                i32 r = reg_[q];
                if (r < 0 || (cycle >> r & 1) || (only >= 0 && r != only)) continue;
                const LiveInterval& qv = ivs_[q];
                for (const LiveCopy& c2 : qv.copies)
                    if (c2.partner != cur && reg_[c2.partner] != r
                        && (swaps || reg_[c2.partner] != reg_[p]) && c2.edge == copy.edge
                        && overlap(ivs_[c2.partner].ranges, iv.ranges)) {
                        cycle |= RegMask{1} << r;
                        if (only >= 0) return cycle;
                        break;
                    }
            }
        }
        return cycle;
    }

    f32 spill_cost_of(i32 v) const {
        SplitInfo& si = *cfg_.split;
        if (si.reload.size() < base_n_) si.reload.resize(base_n_, -1);
        f32& c = si.reload[v];
        if (c < 0) c = si.spill_cost(si.ctx, v);
        return c;
    }
    void evict_losses(i32 cur, f32* loss, f32* wcost) {
        for (int r = 0; r < 64; ++r) loss[r] = 0, wcost[r] = 0;
        Vec<i32>& hs = holders_;
        hs.clear();
        for (i32 v : active_) hs.push_back(v);
        RegMask can = ivs_[cur].allowed & ~cur_fixed_blocked_ & ~cur_clobbers_;
        if (meets_inactive(cur))
            for (i32 v : inactive_)
                if ((can >> reg_[v] & 1) && intersects(v, cur)) hs.push_back(v);
        for (i32 v : hs) wcost[reg_[v]] += weight_per_len_[v];
        for (i32 v : hs) {
            f32& l = loss[reg_[v]];
            if (wcost[reg_[v]] >= weight_per_len_[cur]) l = 1e30f;
            else if (usize(v) >= base_n_) l += split_fac * ivs_[v].weight;
            else if (ivs_[v].parent < 0) l += spill_cost_of(v);
            else l = 1e30f;
        }
    }
    Vec<i32> holders_;
    i32 evict(i32 cur, RegMask lost, RegMask fixed_blocked, i32 forced = -1) {
        f32 cost[64];
        for (f32& c : cost) c = 0;
        for (i32 v : active_) cost[reg_[v]] += weight_per_len_[v];
        RegMask can = ivs_[cur].allowed & ~fixed_blocked & ~lost;
        if (meets_inactive(cur))
            for (i32 v : inactive_)
                if ((can >> reg_[v] & 1) && intersects(v, cur)) cost[reg_[v]] += weight_per_len_[v];
        i32 best = forced;
        if (best < 0)
            for (i8 r : cfg_.order)
                if ((can >> r & 1) && (best < 0 || cost[r] < cost[best])) best = r;
        if (best < 0 || cost[best] >= weight_per_len_[cur]) return -1;
        Vec<i32> kept;
        auto drop = [&](Vec<i32>& set, bool need_intersect) {
            for (usize k = 0; k < set.size();) {
                i32 v = set[k];
                if (reg_[v] == best && (!need_intersect || intersects(v, cur))) {
                    if (split_victim(v, cur)) kept.push_back(v);
                    else spill(v, ivs_[cur].start());
                    set[k] = set.back();
                    set.pop_back();
                } else {
                    ++k;
                }
            }
        };
        drop(active_, false);
        if (meets_inactive(cur)) drop(inactive_, true);
        for (i32 v : kept) inactive_.push_back(v), inactive_from_ = min(inactive_from_, next_change_[v]);
        return best;
    }

    using Occupancy = Vec<Vec<Pair<LiveRange, i32>>>;
    Occupancy occupancy(RegMask wanted) const {
        Occupancy occ(64);
        auto add = [&](i32 v) {
            if (reg_[v] >= 0 && (wanted >> reg_[v] & 1))
                for (const LiveRange& x : ivs_[v].ranges) occ[reg_[v]].push_back({x, v});
        };
        for (i32 v : *scan_order_) add(v);
        if (!first_dormant_.empty())
            for (usize v = 0; v < base_n_; ++v)
                if (ivs_[v].dormant) add(i32(v));
        for (usize v = base_n_; v < ivs_.size(); ++v) add(i32(v));
        auto before = [](const auto& x, const auto& y) {
            return x.first.from != y.first.from ? x.first.from < y.first.from : x.second < y.second;
        };
        for (RegMask m = wanted; m; m &= m - 1) {
            auto& o = occ[__builtin_ctzll(m)];
            if (!std::is_sorted(o.begin(), o.end(), before)) sort(o, before);
        }
        return occ;
    }
    bool reg_free(const Occupancy& occ, i32 r, i32 v) const {
        const auto& o = occ[r];
        for (const LiveRange& x : ivs_[v].ranges) {
            auto it = std::lower_bound(o.begin(), o.end(), x.from, [](const auto& y, i32 p) { return y.first.to <= p; });
            if (it != o.end() && it->first.from < x.to) return false;
        }
        return true;
    }
    void occupy(Occupancy& occ, i32 r, i32 v) const {
        auto& o = occ[r];
        for (const LiveRange& x : ivs_[v].ranges)
            o.insert(std::upper_bound(o.begin(), o.end(), x.from, [](i32 p, const auto& y) { return p < y.first.from; }),
                     {x, v});
    }
    void recolor() {
        if (spilled_.empty()) return;
        struct Cand {
            f32 w;
            i32 v;
        };
        Vec<Cand> cands;
        for (i32 v : spilled_) {
            const LiveInterval& iv = ivs_[v];
            if (iv.copies.empty() || iv.parent >= 0 || has_child_[v]) continue;
            f32 w = 0;
            for (auto [h, hw, edge] : iv.copies)
                if (reg_[h] >= 0) w += hw;
            if (w > 0) cands.push_back({w, v});
        }
        if (cands.empty()) return;
        stable_sort(cands, [](const Cand& a, const Cand& b) { return a.w > b.w; });
        RegMask wanted = 0;
        for (const Cand& c : cands)
            for (auto [h, hw, edge] : ivs_[c.v].copies)
                if (reg_[h] >= 0) wanted |= RegMask{1} << reg_[h];
        Occupancy occ = occupancy(wanted);
        bool any = false;
        for (const Cand& c : cands) {
            i32 v = c.v;
            const LiveInterval& iv = ivs_[v];
            RegMask bad = ~iv.allowed | fixed_mask(v) | clobbers(v);
            i32 chosen = -1;
            f32 best = 0;
            for (auto [h, hw, edge] : iv.copies) {
                i32 r = reg_[h];
                if (r < 0 || (bad >> r & 1) || !reg_free(occ, r, v)) continue;
                f32 w = 0;
                for (auto [h2, w2, edge] : iv.copies)
                    if (reg_[h2] == r) w += w2;
                if (w > best) best = w, chosen = r;
            }
            if (chosen < 0) continue;
            reg_[v] = chosen;
            loc_[v] = chosen;
            occupy(occ, chosen, v);
            any = true;
        }
        if (!any) return;
        erase_if(spilled_, [&](i32 v) { return reg_[v] >= 0; });
    }

    void vacate(Occupancy& occ, i32 r, i32 v) const {
        auto& o = occ[r];
        for (const LiveRange& x : ivs_[v].ranges) {
            auto it = std::lower_bound(o.begin(), o.end(), x.from, [](const auto& y, i32 p) { return y.first.from < p; });
            while (it->second != v) ++it;
            o.erase(it);
        }
    }

    void recolor_copies() {
        usize n = ivs_.size();
        auto pinned = [&](i32 x) {
            const LiveInterval& iv = ivs_[x];
            return (has_child_[x] & 2) || iv.parent >= 0 || iv.saved || iv.fixed_hint == reg_[x] || covers_clobber(x);
        };
        Vec<i32> cands;
        for (usize v = 0; v < base_n_; ++v) {
            const LiveInterval& iv = ivs_[v];
            i32 r = reg_[v];
            if (r < 0 || iv.copies.empty() || pinned(i32(v))) continue;
            for (auto [h, w, edge] : iv.copies)
                if (reg_[h] >= 0 && reg_[h] != r && (iv.allowed >> reg_[h] & 1)) {
                    cands.push_back(i32(v));
                    break;
                }
        }
        if (cands.empty()) return;
        Vec<i32> unit(n);
        std::iota(unit.begin(), unit.end(), 0);
        auto root = [&](i32 v) { return find_root(unit, v); };
        Vec<i32> copy_of(n, -1);
        for (usize x = 0; x < n; ++x) {
            if (reg_[x] < 0) continue;
            for (auto [p, w, edge] : ivs_[x].copies) copy_of[p] = i32(x);
            for (i32 h : ivs_[x].hints) {
                if (h < 0 || reg_[h] != reg_[x] || copy_of[h] == i32(x)) continue;
                i32 a = root(i32(x)), b = root(h);
                if (a != b) unit[max(a, b)] = min(a, b);
            }
        }
        Vec<i32> seen_root(n, -1);
        Vec<Vec<i32>> units;
        for (i32 v : cands) {
            i32 r0 = root(v);
            if (seen_root[r0] >= 0) continue;
            seen_root[r0] = i32(units.size());
            units.push_back({});
        }
        for (usize x = 0; x < n; ++x)
            if (reg_[x] >= 0)
                if (i32 k = seen_root[root(i32(x))]; k >= 0) units[k].push_back(i32(x));
        erase_if(units, [&](const Vec<i32>& u) {
            return u.size() > 4 || std::ranges::any_of(u, pinned);
        });
        if (units.empty()) return;
        RegMask wanted = 0;
        for (const Vec<i32>& u : units)
            for (i32 x : u)
                for (auto [h, w, edge] : ivs_[x].copies)
                    if (reg_[h] >= 0) wanted |= RegMask{1} << reg_[h];
        Occupancy occ = occupancy(wanted);
        for (const Vec<i32>& u : units) {
            i32 cur = reg_[u[0]];
            RegMask bad = RegMask{1} << cur, free = 0;
            for (i32 x : u) bad |= ~ivs_[x].allowed | fixed_mask(x) | (ivs_[x].frameless && (cfg_.clobber_mask >> cur & 1) ? ~cfg_.clobber_mask : 0);
            auto member = [&](i32 h) { return contains(u, h); };
            for (i32 x : u)
                for (auto [h, w, edge] : ivs_[x].copies)
                    if (i32 r = reg_[h]; r >= 0 && !((bad | free) >> r & 1) && !member(h)) {
                        bool ok = true;
                        for (i32 y : u) ok = ok && reg_free(occ, r, y);
                        (ok ? free : bad) |= RegMask{1} << r;
                    }
            if (!free) continue;
            f32 w_reg[64] = {};
            for (i32 x : u) {
                const LiveInterval& iv = ivs_[x];
                bool by_freq = cfg_.edge_freq;
                for (const LiveCopy& copy : iv.copies)
                    if (i32 r = reg_[copy.partner]; r >= 0 && ((free >> r & 1) || r == cur) && !member(copy.partner))
                        w_reg[r] += by_freq ? cfg_.edge_freq(cfg_.edge_ctx, copy.edge.first, copy.edge.second)
                                            : copy.weight;
            }
            i32 best = cur;
            for (RegMask m = free; m; m &= m - 1)
                if (i32 r = __builtin_ctzll(m); w_reg[r] > w_reg[best]) best = r;
            if (best == cur) continue;
            for (i32 x : u) {
                reg_[x] = best;
                loc_[x] = best;
                if (wanted >> cur & 1) vacate(occ, cur, x);
                occupy(occ, best, x);
            }
        }
    }

    Vec<i32> web_;
    template <class List> struct Sparse {
        Vec<List> lists;
        Vec<i32> used;
        void clear() {
            for (i32 v : used) lists[v].clear();
            used.clear();
        }
        void start(usize n) {
            clear();
            if (lists.size() < n) lists.resize(n);
        }
        List& at(i32 v) { return used.push_back(v), lists[v]; }
        const List& operator[](i32 v) const { return lists[v]; }
    };
    using WebRanges = Vec<LiveRange>;
    Sparse<WebRanges> web_ranges_;
    Sparse<Vec<i32>> children_;

    i32 web_root(i32 v) { return find_root(web_, v); }
    WebRanges slot_ranges(i32 v) {
        const Vec<i32>& cs = children_[v];
        if (cs.empty()) return WebRanges(ivs_[v].ranges.begin(), ivs_[v].ranges.end());
        if (cs.size() == 1) return merge_ranges<WebRanges>(ivs_[v].ranges, ivs_[cs[0]].ranges);
        usize n = ivs_[v].ranges.size();
        for (i32 c : cs) n += ivs_[c].ranges.size();
        WebRanges all;
        all.reserve(n);
        for (const LiveRange& x : ivs_[v].ranges) all.push_back(x);
        for (i32 c : cs)
            for (const LiveRange& x : ivs_[c].ranges) all.push_back(x);
        normalize_ranges(all);
        return all;
    }
    void join_webs(i32 a, i32 b) {
        a = web_root(a), b = web_root(b);
        web_ranges_.at(a) = merge_ranges<WebRanges>(web_ranges_[a], web_ranges_[b]);
        web_ranges_.at(b) = {};
        web_[b] = a;
    }

    void coalesce(const Vec<i32>& order) {
        from_def_.clear();
        if (spilled_.empty()) return;
        usize n = ivs_.size();
        web_.resize(n);
        for (usize v = 0; v < n; ++v) web_[v] = i32(v);
        web_ranges_.start(n), children_.start(n);
        auto add_child = [&](i32 p, i32 c) { children_.at(p).push_back(c); };
        for (i32 c : order)
            if (ivs_[c].parent >= 0) add_child(ivs_[c].parent, c);
        for (usize c = base_n_; c < n; ++c) add_child(ivs_[c].parent, i32(c));
        Vec<u8> sp(n, 0);
        for (i32 v : spilled_) sp[v] = 1, web_ranges_.at(v) = slot_ranges(v);
        Vec<i32> part_web, part_roots;
        for (i32 c : spilled_) {
            if (ivs_[c].parent < 0) continue;
            i32 r = c;
            while (ivs_[r].parent >= 0) r = ivs_[r].parent;
            if (part_web.empty()) part_web.assign(n, -1);
            i32& w = part_web[r];
            if (w < 0) {
                w = sp[r] ? r : c;
                if (!sp[r] && reg_[r] >= 0) part_roots.push_back(r);
            }
            if (w != c) join_webs(w, c);
        }
        if (!part_roots.empty() && cfg_.from_def && cfg_.split) store_at_definitions(part_roots, part_web);
        for (i32 v : spilled_) {
            i32 s = ivs_[v].alias;
            if (s >= 0 && sp[s] && web_root(v) != web_root(s)) join_webs(s, v);
        }
        if (cfg_.own_slots) return;
        join_copies(sp);
        Vec<i32> work;
        Vec<Pair<i32, f32>> by_web;
        for (i32 v : order)
            if (reg_[v] >= 0 && !ivs_[v].copies.empty()) work.push_back(v);
        while (!work.empty()) {
            i32 q = take_back(work);
            const LiveInterval& iv = ivs_[q];
            if (reg_[q] < 0 || iv.parent >= 0) continue;
            f32 own = iv.weight - iv.copy_weight;
            by_web.clear();
            f32 to_spilled = 0;
            for (auto [h, w, edge] : iv.copies) {
                if (!sp[h]) continue;
                if (ivs_[h].in_place == q) own = max(own - w, 0.0f);
                to_spilled += w;
                i32 r = web_root(h);
                usize k = 0;
                while (k < by_web.size() && by_web[k].first != r) ++k;
                if (k == by_web.size()) by_web.push_back({r, 0});
                by_web[k].second += w;
            }
            i32 best = -1;
            f32 best_w = 0;
            for (auto [r, w] : by_web)
                if (w > best_w) best = r, best_w = w;
            if (best < 0 || best_w - (to_spilled - best_w) <= own) continue;
            WebRanges rq = slot_ranges(q);
            if (overlap(rq, web_ranges_[best])) continue;
            reg_[q] = -1;
            ivs_[q].saved = false;
            sp[q] = 1;
            spilled_.push_back(q);
            web_ranges_.at(q) = std::move(rq);
            join_webs(best, q);
            moved_.push_back(q);
            for (auto [h, w, edge] : iv.copies)
                if (reg_[h] >= 0) work.push_back(h);
        }
    }
    void join_spilled_copies() {
        if (spilled_.empty() || web_.size() != ivs_.size() || cfg_.own_slots) return;
        Vec<u8> sp(ivs_.size(), 0);
        for (i32 v : spilled_) sp[v] = 1;
        join_copies(sp);
    }
    void join_copies(const Vec<u8>& sp) {
        struct Copy {
            f32 w;
            i32 a, b;
        };
        Vec<Copy> copies;
        for (i32 v : spilled_)
            for (auto [h, w, edge] : ivs_[v].copies)
                if (h > v && sp[h] && web_root(h) != web_root(v)) copies.push_back({w, v, h});
        stable_sort(copies, [](const Copy& x, const Copy& y) { return x.w > y.w; });
        for (const Copy& c : copies) {
            i32 a = web_root(c.a), b = web_root(c.b);
            if (a != b && !overlap(web_ranges_[a], web_ranges_[b])) join_webs(a, b);
        }
    }
    Vec<i32> from_def_;
    i32 last_part_end(i32 v) {
        i32 e = INT32_MIN;
        for (i32 c : children_[v]) {
            if (!ivs_[c].empty()) e = max(e, ivs_[c].end());
            if (!children_[c].empty()) e = max(e, last_part_end(c));
        }
        return e;
    }
    i32 first_part_start(i32 v) {
        i32 s = INT32_MAX;
        for (i32 c : children_[v]) {
            if (!ivs_[c].empty()) s = min(s, ivs_[c].start());
            if (!children_[c].empty()) s = min(s, first_part_start(c));
        }
        return s;
    }
    void store_at_definitions(const Vec<i32>& roots, const Vec<i32>& part_web) {
        SplitInfo& si = *cfg_.split;
        for (i32 r : roots) {
            i32 w = part_web[r];
            if (r >= si.n_values) continue;
            split_info();
            WebRanges& parts = web_ranges_.at(web_root(w));
            i32 start = ivs_[r].start();
            if (parts.front().from <= start) continue;
            f32 def = si.freq[si.block_at(start)];
            if (def < 0) continue;
            f32 entries = 0;
            for (const LiveRange& x : parts) {
                i32 k = si.block_at(x.from);
                if (si.from[k] != x.from) {
                    entries += max(si.freq[k], 0.0f);
                    continue;
                }
                u32 e, end;
                si.edge_range(k, false, e, end);
                for (; e < end; ++e) {
                    i32 p = si.edges[e].block;
                    if (!ranges_cover(parts, si.to[p] - 1)) entries += max(si.edges[e].cost, 0.0f);
                }
                if (entries > def) break;
            }
            if (entries <= def) continue;
            LiveRange all{min(start, first_part_start(r)), max({parts.back().to, ivs_[r].end(), last_part_end(r)})};
            parts.assign(1, all);
            from_def_.push_back(r);
        }
    }

    i32 assign_slots() {
        Vec<i32> roots;
        for (i32 v : spilled_)
            if (web_root(v) == v) roots.push_back(v);
        stable_sort(roots, [&](i32 a, i32 b) {
            return web_ranges_[a].front().from < web_ranges_[b].front().from;
        });
        Vec<i32> slot_of(ivs_.size(), -1);
        SlotPool slots;
        for (i32 v : roots)
            slot_of[v] = slots.take(cfg_.own_slots ? INT32_MIN : web_ranges_[v].front().from, web_ranges_[v].back().to);
        for (i32 v : spilled_) loc_[v] = -1 - slot_of[web_root(v)];
#ifdef FTL_CHECKED
        if (!cfg_.own_slots && !from_def_.empty()) {
            usize n = ivs_.size();
            auto top = [&](i32 c) {
                while (ivs_[c].parent >= 0) c = ivs_[c].parent;
                return c;
            };
            Vec<i32> lo(n, INT32_MAX), hi(n, INT32_MIN), from(n, INT32_MAX), to(n, INT32_MIN);
            for (i32 r : from_def_) from[r] = INT32_MAX - 1;
            for (usize c = 0; c < n; ++c)
                if (i32 r = top(i32(c)); from[r] != INT32_MAX && !ivs_[c].empty())
                    from[r] = min(from[r], ivs_[c].start()), to[r] = max(to[r], ivs_[c].end());
            for (i32 v : roots) lo[v] = web_ranges_[v].front().from, hi[v] = web_ranges_[v].back().to;
            for (i32 c : spilled_)
                if (i32 r = top(c), w = web_root(c); r != c && from[r] != INT32_MAX)
                    lo[w] = min(lo[w], from[r]), hi[w] = max(hi[w], to[r]);
            Vec<std::tuple<i32, i32, i32>> held;
            for (i32 v : roots) held.push_back({slot_of[v], lo[v], hi[v]});
            std::ranges::sort(held);
            i32 slot = -1, last = INT32_MIN;
            for (auto [s, at, end] : held) {
                if (s != slot) slot = s, last = INT32_MIN;
                if (at < last) fatal("internal: assign_slots: two values live at once share slot %d (at %d)", s, at);
                last = max(last, end);
            }
        }
#endif
        return slots.n;
    }
};

}

i32 linear_scan(Vec<LiveInterval>& ivs, const RegAllocConfig& cfg, Vec<i32>& loc) {
    return LinearScan(ivs, cfg, loc).run();
}

i32 local_scan(Vec<LiveInterval>& ivs, const RegAllocConfig& cfg, Vec<i32>& loc) {
    if (cfg.split || cfg.spill_at || cfg.from_def) return -1;
    usize n = ivs.size();
    thread_local Vec<u64> keys;
    thread_local Vec<i32> reg, spilled, web, ext_from, ext_to, roots, slot_of, multi;
    thread_local Vec<f32> w;
    keys.clear();
    for (usize v = 0; v < n; ++v) {
        const LiveInterval& iv = ivs[v];
        if (!iv.allowed || iv.ranges.empty()) continue;
        if (!iv.copies.empty() || iv.group >= 0 || iv.parent >= 0 || iv.dormant || iv.save_cost >= 0)
            return -1;
        keys.push_back(u64(u32(iv.ranges[0].from)) << 32 | u32(v));
    }
    if (!std::is_sorted(keys.begin(), keys.end())) sort(keys);
    reg.assign(n, -1);
    w.resize(n);
    spilled.clear(), multi.clear();
    RegMask order_mask = cfg.order_mask;
    auto first_free = [&](RegMask ok) -> i32 {
        for (i8 r : cfg.order)
            if (ok >> r & 1) return r;
        return -1;
    };
    auto reg_of = [&](i32 v) { return reg[v]; };
    i32 occ[64];
    i32 occ_end[64];
    for (i32& o : occ) o = -1;
    RegMask held = 0;
    i32 next_end = INT32_MAX;
    static const Vec<i32> no_clobbers;
    static const Vec<FixedPoint> no_scratch;
    const Vec<i32>& clob = cfg.clobbers ? *cfg.clobbers : no_clobbers;
    const Vec<FixedPoint>& sc = cfg.fixed_points ? *cfg.fixed_points : no_scratch;
    usize ci = 0, si = 0;
    RegMask fixed_all = 0;
    for (const FixedPoint& e : sc) fixed_all |= e.regs;
    for (u64 key : keys) {
        i32 cur = i32(u32(key));
        const LiveInterval& iv = ivs[cur];
        i32 from = iv.ranges.front().from, to = iv.ranges.back().to;
        bool holes = iv.ranges.size() > 1;
        if (from >= next_end) {
            next_end = INT32_MAX;
            for (RegMask m = held; m; m &= m - 1) {
                i32 r = __builtin_ctzll(m);
                if (occ_end[r] <= from) held &= ~(RegMask{1} << r), occ[r] = -1;
                else next_end = min(next_end, occ_end[r]);
            }
        }
        while (si < sc.size() && sc[si].pos < from) ++si;
        while (ci < clob.size() && clob[ci] < from) ++ci;
        RegMask fixed_blocked = 0;
        RegMask lost = 0;
        auto lose = [&](usize c, i32 end) {
            if (c < clob.size() && clob[c] < end) lost = cfg.clobbers_of ? clobbers_in(cfg, cur, iv.ranges) : cfg.clobber_mask;
        };
        if (!holes) {
            w[cur] = weight_per_length(iv.weight, to - from);
            for (usize k = si; k < sc.size() && sc[k].pos <= to && fixed_blocked != fixed_all; ++k)
                fixed_blocked |= sc[k].regs_for(cur);
            lose(ci, to);
        } else {
            i32 len = 0;
            usize k = si, c = ci;
            for (const LiveRange& r : iv.ranges) {
                len += r.to - r.from;
                while (k < sc.size() && sc[k].pos < r.from) ++k;
                for (; k < sc.size() && sc[k].pos <= r.to; ++k)
                    fixed_blocked |= sc[k].regs_for(cur);
                while (c < clob.size() && clob[c] < r.from) ++c;
                lose(c, r.to);
            }
            w[cur] = weight_per_length(iv.weight, len);
        }
        RegMask blocked = ~iv.allowed | held | fixed_blocked | lost;
        auto intersects = [&](i32 v) {
            const auto& a = ivs[v].ranges;
            auto i = std::partition_point(a.begin(), a.end(), [&](const LiveRange& x) { return x.to <= from; });
            return overlap(a, iv.ranges, usize(i - a.begin()));
        };
        RegMask multi_blocked = 0;
        for (usize k = 0; k < multi.size();) {
            i32 v = multi[k];
            if (ivs[v].ranges.back().to <= from) {
                multi[k] = multi.back();
                multi.pop_back();
                continue;
            }
            if (reg_of(v) >= 0 && intersects(v)) multi_blocked |= RegMask{1} << reg_of(v);
            ++k;
        }
        blocked |= multi_blocked;
        auto is_blocked = [&](i32 r) { return (blocked >> r & 1) != 0; };
        i32 fh = iv.fixed_hint;
        i32 chosen = iv.fixed_first && fh >= 0 && !is_blocked(fh) ? fh : -1;
        bool hinted = iv.hints[0] >= 0;
        if (hinted && chosen < 0 && fh >= 0 && !is_blocked(fh))
            for (i32 h : iv.hints)
                if (h >= 0 && reg_of(h) == fh) {
                    chosen = fh;
                    break;
                }
        if (hinted && chosen < 0)
            for (i32 h : iv.hints)
                if (h >= 0 && reg_of(h) >= 0 && !is_blocked(reg_of(h))) {
                    chosen = reg_of(h);
                    break;
                }
        if (hinted)
            for (i32 h : iv.hints) {
                if (chosen >= 0 || h < 0) break;
                if (reg_of(h) >= 0) continue;
                for (i32 h2 : ivs[h].hints)
                    if (h2 >= 0 && h2 != cur && reg_of(h2) >= 0 && !is_blocked(reg_of(h2))) {
                        chosen = reg_of(h2);
                        break;
                    }
            }
        if (chosen < 0 && fh >= 0 && !is_blocked(fh)) chosen = fh;
        bool free_choice = chosen < 0;
        RegMask avoid_mask = 0;
        if (iv.avoid >= 0 && reg_of(iv.avoid) >= 0) avoid_mask = RegMask{1} << reg_of(iv.avoid);
        if (iv.avoid2 >= 0 && reg_of(iv.avoid2) >= 0) avoid_mask |= RegMask{1} << reg_of(iv.avoid2);
        RegMask free = ~blocked & order_mask;
        int passes = !free ? 0 : free & avoid_mask ? 2 : 1;
        for (int pass = 0; pass < passes && chosen < 0; ++pass)
            chosen = first_free(~blocked & (pass ? ~RegMask{0} : ~avoid_mask));
        if (iv.avoid_soft && passes == 2 && chosen >= 0 && free_choice) {
            i32 plain = first_free(~blocked);
            if (plain >= 0 && (cfg.clobber_mask >> plain & 1) != (cfg.clobber_mask >> chosen & 1)) chosen = plain;
        }
        if (chosen < 0) {
            f32 cost[64];
            for (i8 r : cfg.order) cost[r] = held >> r & 1 ? w[occ[r]] : 0;
            if (multi_blocked)
                for (i32 v : multi)
                    if (reg_of(v) >= 0 && (multi_blocked >> reg_of(v) & 1) && intersects(v))
                        cost[reg_of(v)] += w[v];
            i32 best = -1;
            for (i8 r : cfg.order) {
                if (!(iv.allowed >> r & 1) || (lost >> r & 1) || (fixed_blocked >> r & 1))
                    continue;
                if (best < 0 || cost[r] < cost[best]) best = r;
            }
            if (best >= 0 && cost[best] < w[cur]) {
                chosen = best;
                if (held >> best & 1) {
                    i32 v = occ[best];
                    reg[v] = -1;
                    spilled.push_back(v);
                    held &= ~(RegMask{1} << best), occ[best] = -1;
                }
                if (multi_blocked >> best & 1)
                    for (i32 v : multi)
                        if (reg_of(v) == best && intersects(v)) reg[v] = -1, spilled.push_back(v);
            }
        }
        if (chosen < 0) {
            spilled.push_back(cur);
            continue;
        }
        reg[cur] = chosen;
        loc[cur] = chosen;
        if (holes) {
            multi.push_back(cur);
            continue;
        }
        occ[chosen] = cur, occ_end[chosen] = to;
        next_end = min(next_end, to);
        held |= RegMask{1} << chosen;
    }
    if (spilled.empty()) return 0;
    web.assign(n, -1);
    ext_from.resize(n), ext_to.resize(n), slot_of.resize(n);
    for (i32 v : spilled) {
        usize u = usize(v);
        web[u] = v, ext_from[u] = ivs[u].ranges.front().from, ext_to[u] = ivs[u].ranges.back().to;
    }
    auto root = [&](i32 v) { return find_root(web, v); };
    for (i32 v : spilled) {
        i32 s = ivs[v].alias;
        if (s < 0 || web[s] < 0) continue;
        usize a = usize(root(s)), b = usize(root(v));
        if (a == b) continue;
        ext_from[a] = min(ext_from[a], ext_from[b]);
        ext_to[a] = max(ext_to[a], ext_to[b]);
        web[b] = i32(a);
    }
    roots.clear();
    for (i32 v : spilled)
        if (root(v) == v) roots.push_back(v);
    stable_sort(roots, [&](i32 a, i32 b) { return ext_from[a] < ext_from[b]; });
    SlotPool slots;
    for (i32 v : roots) slot_of[v] = slots.take(cfg.own_slots ? INT32_MIN : ext_from[v], ext_to[v]);
    for (i32 v : spilled) loc[v] = -1 - slot_of[root(v)];
    return slots.n;
}

void undo_splits(Vec<LiveInterval>& ivs, usize n) {
    for (usize c = ivs.size(); c-- > n;) {
        LiveInterval& p = ivs[ivs[c].parent];
        p.ranges = merge_ranges<LiveRanges>(p.ranges, ivs[c].ranges);
    }
    ivs.resize(n);
}

}
