// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

Vec<i64> ck_resolved_;
Vec<Pair<i32, i64>> ck_state_;
i64 ck_parked_[2] = {};
Vec<PMove> ck_want_, ck_plan_;
bool ck_on_ = false;

static i64 ck_val(const Inst* v) { return (i64{1} << 40) + (v ? v->id : 0); }
static i64 ck_edge_key(const Block* p, const Block* s) { return i64{p->id} << 32 | s->id; }
void ck_edge(Block* p, Block* s, const Vec<PMove>& moves) {
    ck_resolved_.push_back(ck_edge_key(p, s));
    usize n = planned_edge_moves(p, s, ck_plan_, false);
    for (usize k = 0; k < ck_plan_.size(); ++k)
        if (const PMove& m = ck_plan_[k];
            !(k >= n && !skip_[m.val->id] && loc_[m.val->id] == m.dst)
            && none_of(moves, [&](const PMove& e) { return e.dst == m.dst; }))
            fatal("internal: %s: edge %d -> %d: no move writes location %d (%%%d)", f_.name.c_str(), p->id, s->id, m.dst,
                  m.val->id);
}
void ck_forwarder(Block* b) {
    auto none = [&](Block* p, Block* s) {
        ck_plan_.clear(), split_moves(p, s, ck_plan_);
        if (!ck_plan_.empty())
            fatal("internal: %s: block %d is skipped but edge %d -> %d has moves", f_.name.c_str(), b->id, p->id, s->id);
    };
    none(b, b->succs[0]);
    if (moves_at_entry(b)) none(b->preds[0], b);
}
void ck_edges() {
    sort(ck_resolved_);
    if (auto t = std::adjacent_find(ck_resolved_.begin(), ck_resolved_.end()); t != ck_resolved_.end())
        fatal("internal: %s: the moves of edge %d -> %d are emitted twice", f_.name.c_str(), int(*t >> 32),
              int(*t & 0xffffffff));
    auto has = [](const Vec<Pair<i32, i8>>& list, Pair<i32, i8> seg) {
        return contains(list, seg);
    };
    for (Block* p : f_.blocks)
        for (Block* s : p->succs) {
            if (!std::binary_search(ck_resolved_.begin(), ck_resolved_.end(), ck_edge_key(p, s))
                && (planned_edge_moves(p, s, ck_plan_, false), !ck_plan_.empty()))
                fatal("internal: %s: the moves of edge %d -> %d are never emitted", f_.name.c_str(), p->id, s->id);
            if (!block_segs_.empty())
                for (auto seg : block_segs_[s->id])
                    if (!has(block_segs_[p->id], seg) && !has(pre_loads_[p->id], seg)
                        && (entry_loads_.empty() || !has(entry_loads_[s->id], seg)))
                        fatal("internal: %s: %%%d, promoted to register %d in block %d, enters it from %d unloaded",
                              f_.name.c_str(), seg.first, seg.second, s->id, p->id);
        }
    ck_resolved_.clear();
}

i64& ck_at(i32 l) {
    for (auto& [k, t] : ck_state_)
        if (k == l) return t;
    ck_state_.push_back({l, l});
    return ck_state_.back().second;
}
void ck_move(i32 d, i32 s) {
    if (!ck_on_) return;
    i64 t = ck_at(s);
    ck_at(d) = t;
}
void ck_swap(i32 a, i32 b) {
    if (!ck_on_) return;
    i64 t = ck_at(a), u = ck_at(b);
    ck_at(a) = u, ck_at(b) = t;
}
void ck_load(i32 d, Inst* v) {
    if (!ck_on_) return;
    if (Fold::reads_operands(skip_[v->id]))
        for_each_use(v, [&](Inst* o) {
            if (in_reg(o) && ck_at(reg_of(o)) != reg_of(o))
                fatal("internal: %s: a parallel move reads %%%d through register %d after another move wrote it",
                      f_.name.c_str(), v->id, reg_of(o));
        });
    ck_at(d) = ck_val(v);
}
void ck_pmove(const PMove& m) { m.src == no_loc ? ck_load(m.dst, m.val) : ck_move(m.dst, m.src); }
void ck_begin() { ck_on_ = true, ck_state_.clear(); }
void ck_end(const char* what, usize k, i32 dst, i64 want) {
    i64 got = ck_at(dst);
    if (got == want) return;
    char g[32], w[32];
    for (auto [b, t] : {Pair<char*, i64>{g, got}, Pair<char*, i64>{w, want}})
        t >= ck_val(nullptr) ? snprintf(b, 32, "%%%lld", static_cast<long long>(t - ck_val(nullptr)))
                             : snprintf(b, 32, "location %lld", static_cast<long long>(t));
    fatal("internal: %s: %s: move %zu (to location %d) ends holding %s, not %s", f_.name.c_str(), what, k, dst, g, w);
}
void ck_end_edge() {
    char what[48];
    snprintf(what, sizeof what, "the moves of edge %d -> %d", edge_from_->id, edge_to_->id);
    for (usize k = 0; k < ck_want_.size(); ++k)
        ck_end(what, k, ck_want_[k].dst, ck_want_[k].src == no_loc ? ck_val(ck_want_[k].val) : ck_want_[k].src);
    ck_on_ = false;
}
template <class M>
void ck_end_moves(const Vec<M>& moves) {
    char what[48];
    snprintf(what, sizeof what, "the parallel move at %%%d", cur_inst_ ? cur_inst_->id : -1);
    for (usize k = 0; k < moves.size(); ++k)
        ck_end(what, k, moves[k].dst, in_reg(moves[k].src) ? reg_of(moves[k].src) : ck_val(moves[k].src));
    ck_on_ = false;
}

void ck_setjmp_slots() {
    if (!f_.calls_setjmp) return;
    usize n = intervals_.size();
    Vec<i32> up(n), owner;
    auto root = [&](i32 v) {
        while (up[v] != v) v = up[v];
        return v;
    };
    for (usize v = 0; v < n; ++v) up[v] = intervals_[v].parent >= 0 ? intervals_[v].parent : i32(v);
    for (usize v = 0; v < n; ++v)
        if (i32 a = intervals_[v].alias; a >= 0 && loc_[v] < 0 && loc_[v] == loc_[a])
            up[root(i32(v))] = root(a);
    for (usize v = 0; v < n; ++v) {
        if (intervals_[v].empty() || loc_[v] >= 0 || loc_[v] == no_loc) continue;
        usize s = usize(-1 - loc_[v]);
        if (owner.size() <= s) owner.resize(s + 1, -1);
        if (owner[s] < 0) owner[s] = root(i32(v));
        else if (owner[s] != root(i32(v)))
            fatal("internal: %s calls setjmp and %%%d shares spill slot %zu with %%%d", f_.name.c_str(),
                  int(v), s, owner[s]);
    }
}
