// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "backend/backend.h"

namespace Ftl::Backend {

struct LiveRange {
    i32 from, to;
};
using LiveRanges = SmallVec<LiveRange, 1>;
template <class List> bool ranges_cover(const List& r, i32 pos) {
    auto it = std::upper_bound(r.begin(), r.end(), pos, [](i32 p, const LiveRange& x) { return p < x.to; });
    return it != r.end() && it->from <= pos;
}
template <class... C>
std::tuple<C...>& spare_bundle() {
    thread_local std::tuple<C...> b;
    return b;
}
template <class... C>
void borrow_bundle(C&... c) {
    std::apply([&](auto&... b) { (swap(c, b), ...); }, spare_bundle<C...>());
}
template <class... C>
void give_back_bundle(C&... c) {
    std::apply([&](auto&... b) { ((c.clear(), swap(c, b)), ...); }, spare_bundle<C...>());
}
inline constexpr auto range_starts_before = [](const LiveRange& a, const LiveRange& b) { return a.from < b.from; };
template <class List> void normalize_ranges(List& all) {
    sort(all, range_starts_before);
    usize w = 0;
    for (usize k = 0; k < all.size(); ++k) {
        if (w > 0 && all[w - 1].to >= all[k].from) all[w - 1].to = max(all[w - 1].to, all[k].to);
        else all[w++] = all[k];
    }
    all.resize(w);
}

struct LiveIntervalFields {
    RegMask allowed = 0;
    i32 parent = -1;
    i32 group = -1;
    i8 fixed_hint = -1;
    bool fixed_first : 1 = false;
    bool avoid_soft : 1 = false;
    bool carries_uses : 1 = false;
    bool dormant : 1 = false;
    bool saved : 1 = false;
    bool frameless : 1 = false;
    f32 weight = 0;
    f32 copy_weight = 0;
    f32 save_cost = -1;
    i32 hints[3] = {-1, -1, -1};
    i32 avoid = -1;
    i32 avoid2 = -1;
    i32 in_place = -1;
    i32 alias = -1;
    i32 phi_ring = -1;
};
static_assert(sizeof(LiveIntervalFields) <= 64);
inline constexpr LiveIntervalFields fresh_interval_fields{};

struct LiveIntervalRanges {
    LiveRanges ranges;
};
struct LiveCopy {
    i32 partner;
    f32 weight;
    Pair<i32, i32> edge;
};
struct LiveIntervalLists {
    Vec<LiveCopy> copies;
};

struct LiveInterval : LiveIntervalRanges, LiveIntervalFields, LiveIntervalLists {
    [[nodiscard]] bool empty() const { return ranges.empty(); }
    void reset() {
        ranges.clear(), copies.clear();
        static_cast<LiveIntervalFields&>(*this) = fresh_interval_fields;
    }
    [[nodiscard]] i32 start() const { return ranges.front().from; }
    [[nodiscard]] i32 end() const { return ranges.back().to; }

    void add_range(i32 from, i32 to) {
        if (from >= to) return;
        if (!ranges.empty() && ranges.back().from <= to) {
            LiveRange& r = ranges.back();
            r.from = min(r.from, from);
            r.to = max(r.to, to);
            return;
        }
        ranges.push_back({from, to});
    }
    void set_from(i32 from);
    void finish();
    void add_hint(i32 id, bool first = false) {
        for (i32 h : hints)
            if (h == id) return;
        if (first) {
            hints[2] = hints[1];
            hints[1] = hints[0];
            hints[0] = id;
            return;
        }
        for (i32& h : hints)
            if (h < 0) {
                h = id;
                return;
            }
    }
};
static_assert(sizeof(void*) != 8 || sizeof(LiveInterval) == 112, "LiveInterval: the first range inline");

struct SplitInfo {
    Vec<i32> from, to;
    Vec<f32> freq;
    struct Edge {
        i32 block;
        f32 cost;
    };
    Vec<Edge> edges;
    Vec<u32> edges_at, n_succ, n_pred;
    void (*add_edges)(void* ctx, i32 k) = nullptr;
    void edge_range(i32 k, bool succ, u32& first, u32& end) {
        if (edges_at[k] == UINT32_MAX) add_edges(ctx, k);
        first = edges_at[k] + (succ ? 0 : n_succ[k]);
        end = first + (succ ? n_succ[k] : n_pred[k]);
    }
    void (*use_blocks)(void* ctx, i32 v, Vec<Pair<i32, f32>>& out) = nullptr;
    void* ctx = nullptr;
    void (*build)(void* ctx, int stage) = nullptr;
    i32 n_values = 0;
    u8 built = 0;
    Vec<Pair<i32, f32>> uses;
    Vec<i32> use_at;
    f32 (*spill_cost)(void* ctx, i32 v) = nullptr;
    Vec<f32> reload;
    i32 block_at(i32 pos) const {
        return i32(std::upper_bound(from.begin(), from.end(), pos) - from.begin()) - 1;
    }
};

struct FixedPoint {
    i32 pos;
    i32 exempt;
    RegMask regs;
    RegMask exempt_regs;
    RegMask regs_for(i32 v) const { return v == exempt ? regs & ~exempt_regs : regs; }
};

struct KeptArg {
    u32 call;
    i32 v;
    RegMask reg;
};

struct RegAllocConfig {
    const Vec<i8>& order;
    RegMask order_mask;
    RegMask clobber_mask;
    RegMask vector = 0;
    bool own_slots = false;
    const Vec<i32>* clobbers = nullptr;
    const Vec<RegMask>* clobbers_of = nullptr;
    const Vec<KeptArg>* kept_args = nullptr;
    const Vec<FixedPoint>* fixed_points = nullptr;
    Vec<i32>* spill_at = nullptr;
    SplitInfo* split = nullptr;
    Vec<i32>* from_def = nullptr;
    const Vec<i32>* outer = nullptr;
    f32 (*edge_freq)(void* ctx, i32 pred, i32 succ) = nullptr;
    void* edge_ctx = nullptr;

    [[nodiscard]] bool is_vector(i32 r) const { return vector >> r & 1; }

    explicit RegAllocConfig(const RegisterFile& rf)
        : order(rf.all), order_mask(rf.all_mask), clobber_mask(rf.caller_saved & rf.all_mask), vector(rf.vector) {}
};

void join_groups(Vec<LiveInterval>& ivs, i32 a, i32 b);

inline constexpr f32 preserved_cost = 4;

inline constexpr i32 no_loc = i32(0x80808080u);

i32 linear_scan(Vec<LiveInterval>& ivs, const RegAllocConfig& cfg, Vec<i32>& loc);

i32 local_scan(Vec<LiveInterval>& ivs, const RegAllocConfig& cfg, Vec<i32>& loc);

void undo_splits(Vec<LiveInterval>& ivs, usize n);

void split_ranges(const LiveRanges& r, const LiveRanges& lr, LiveRanges& keep, LiveRanges& cut);

}
