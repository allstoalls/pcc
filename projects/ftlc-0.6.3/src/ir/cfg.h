// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/builder.h"
#include "ir/ir.h"

namespace Ftl::IR {

[[nodiscard]] usize pred_index(const Block* b, const Block* p);
void remove_pred(Block* b, Block* pred);
template <class Keep>
void keep_preds(Block* b, Keep keep) {
    auto compact = [&](auto& v) {
        usize w = 0;
        for (usize k = 0; k < v.size(); ++k)
            if (keep(k)) v[w++] = v[k];
        v.resize(w);
    };
    BlockList preds = b->preds.list();
    compact(preds);
    b->preds = preds;
    for (Inst* i : b->phis()) compact(i->ops), touch(i);
}
bool remove_unreachable(Function& f);
void count_operand_uses(const Function& f, Vec<u32>& uses, usize spare = 0);
void count_operand_uses(Function& f, Vec<u32>& uses, Vec<Inst*>& last_user);
void loop_body(const Vec<Block*>& from, Vec<Block*>& body, Vec<u8>& mark);
inline void loop_body(Block* h, const Vec<Block*>& latches, Vec<Block*>& body, Vec<u8>& mark) {
    body.assign(1, h), mark[h->id] = 1, loop_body(latches, body, mark);
}
template <class Inside>
Vec<Block*> exiting_blocks(const Vec<Block*>& body, Inside inside) {
    Vec<Block*> exiting;
    for (Block* x : body)
        for (Block* s : x->succs)
            if (!inside(s)) {
                exiting.push_back(x);
                break;
            }
    return exiting;
}
[[nodiscard]] Inst* clone_inst(Function& f, const Inst* i);
struct ValueMap {
    Vec<Inst*> m;
    explicit ValueMap(usize n = 0) : m(n, nullptr) {}
    [[nodiscard]] Inst* get(Inst* v) const {
        usize k = usize(v->id);
        return k < m.size() && m[k] ? m[k] : v;
    }
    [[nodiscard]] Inst* find(const Inst* v) const {
        usize k = usize(v->id);
        return k < m.size() ? m[k] : nullptr;
    }
    void set(const Inst* v, Inst* c) {
        usize k = usize(v->id);
        if (m.size() <= k) m.resize(k + 1, nullptr);
        m[k] = c;
    }
};
Inst* clone_mapped(Function& f, const Inst* i, Block* to, ValueMap& vm);
void clone_region(Function& f, const Vec<Block*>& body, Vec<Block*>& bmap, ValueMap& vm, const Block* skip_phis = nullptr);
void drop_dead(Function& f);
struct UseLists {
    Vec<u32> start;
    Vec<Inst*> list;
    struct Range {
        Inst* const* b;
        Inst* const* e;
        [[nodiscard]] Inst* const* begin() const { return b; }
        [[nodiscard]] Inst* const* end() const { return e; }
        [[nodiscard]] bool empty() const { return b == e; }
    };
    void build(const Function& f);
    [[nodiscard]] bool empty() const { return start.empty(); }
    [[nodiscard]] Range of(const Inst* v) const {
        auto id = usize(v->id);
        return {list.data() + start[id], list.data() + start[id + 1]};
    }
};
#if FTLC_CUDA
bool needs_address(const Function& f, const UseLists& uses, const Inst* object);
#endif
[[nodiscard]] bool has_cycle(const Function& f, bool unreached_too = false);
void compute_rpo(Function& f);
void compute_dominators(Function& f);
void number_dominators(Function& f);
[[nodiscard]] bool dominates(const Block* a, const Block* b);
[[nodiscard]] inline Block* common_dominator(Block* a, Block* b) {
    while (a != b) {
        while (a->rpo > b->rpo) a = a->idom;
        while (b->rpo > a->rpo) b = b->idom;
    }
    return a;
}
[[nodiscard]] bool dominates_all(const Block* a, const Vec<Block*>& bs);
template <class I>
struct BaseOffset {
    I* base;
    i64 off;
};
template <class I>
[[nodiscard]] BaseOffset<I> base_offset(I* a, bool i64_only = true, int levels = 1 << 30) {
    i64 off = 0, o = 0;
    for (; levels > 0 && a->op == Op::Add && (!i64_only || a->ty == Ty::I64) && a->ops[1]->is_const()
           && !__builtin_add_overflow(off, a->ops[1]->imm, &o);
         --levels) {
        off = o;
        a = a->ops[0];
    }
    return {a, off};
}
[[nodiscard]] inline bool ends_by(i64 off, i64 w, i64 end) { return end >= INT64_MIN + w && off <= end - w; }
[[nodiscard]] inline bool within(i64 off, i64 w, i64 lo, i64 n) {
    return off >= lo && w <= n && u64(off) - u64(lo) <= u64(n - w);
}
[[nodiscard]] inline i64 last_cell(i64 off, i64 w) { return (off >> 2) + (((off & 3) + w - 1) >> 2); }
struct AddrForm {
    Inst* base = nullptr;
    Inst* idx = nullptr;
    i64 scale = 0;
    i64 off = 0;
};
[[nodiscard]] inline AddrForm address_form(Inst* a) {
    AddrForm f;
    auto [root, off] = base_offset(a);
    a = root;
    f.off = off;
    if (a->op == Op::Add && a->ty == Ty::I64) {
        for (int s = 0; s < 2; ++s) {
            Inst* m = a->ops[s];
            if ((m->op != Op::Mul && m->op != Op::Shl) || !m->ops[1]->is_const()) continue;
            i64 c = m->ops[1]->imm;
            i64 sc = m->op == Op::Mul ? max<i64>(c, 0) : c > 0 && c < 32 ? i64{1} << c : 0;
            if (sc) {
                auto [p, po] = base_offset(a->ops[1 - s]);
                f.base = p, f.off += po;
                f.idx = m->ops[0];
                f.scale = sc;
                return f;
            }
        }
    }
    f.base = a;
    return f;
}
inline u64 to_count(f64 n) { return n < 0x1p64 ? n > 0 ? u64(n) : 0 : ~u64{0}; }
inline f32 taken_share(const Inst* t) { return f32(i64(u64(t->imm) >> 32) - 1) / f32(1u << 30); }
inline void set_taken_share(Inst* t, f32 s) {
    set_imm(t, i64(u64(u32(t->imm)) | (s < 0 ? 0 : u64(std::clamp(s, 0.0f, 1.0f) * f32(1u << 30)) + 1) << 32));
}
inline void number_blocks(Function& f) {
    for (usize i = 0, n = f.blocks.size(); i < n; ++i) f.blocks[i]->id = i32(i);
}
[[nodiscard]] inline bool loop_header(const Block* h) {
    return any_of(h->preds, [h](const Block* p) { return p->rpo >= h->rpo; });
}
[[nodiscard]] bool is_back_edge(const Block* h, const Block* p);
void loop_entries(const Block* h, Vec<Block*>& latches, Vec<Block*>& outside);
[[nodiscard]] inline bool may_not_return(const Inst* i) {
    return i->op == Op::Call && (!i->callee || i->callee->may_hang || i->callee->writes_other || i->callee->written_params != 0);
}
[[nodiscard]] inline bool writes_unknown_memory(const Inst* i) {
    switch (i->op) {
        case Op::Call: return i->callee->writes_other || i->callee->written_params != 0;
        case Op::MemCopy:
        case Op::Syscall: return true;
        case Op::VMem: return !is_prefetch(i);
        default: return false;
    }
}
[[nodiscard]] bool runs_on_entry(const Block* x, const Block* h, const Vec<Block*>& body, const Vec<Block*>& latches,
                                 const Vec<Block*>& exiting, Vec<u8>& stops);
[[nodiscard]] bool runs_first(const Inst* l, const Block* h, const Vec<Block*>& body, const Vec<Block*>& latches,
                              const Vec<Block*>& exiting, Vec<u8>& stops);
[[nodiscard]] bool any_single_entry_loop(const Function& f);
struct CountedLoop {
    Block* body;
    Block* pre;
    Block* exit;
    Inst* cmp;
    Inst* iv;
    Inst* next;
    Inst* start;
    Inst* bound;
    i64 step;
    usize pre_idx, back_idx;
};
[[nodiscard]] inline i64 const_span(const Inst* start, const Inst* bound) {
    i64 r = 0;
    return __builtin_sub_overflow(bound->imm, start->imm, &r) ? (bound->imm < 0 ? INT64_MIN : INT64_MAX) : r;
}
[[nodiscard]] bool self_loop(Block* b, CountedLoop& c, bool need_jump_pre = true);
constexpr u64 counted_cmps = op_bit_lo(Op::Slt) | op_bit_lo(Op::Ult) | op_bit_lo(Op::Ne);
[[nodiscard]] bool counted_self_loop(Block* b, CountedLoop& c, u64 cmps, bool need_jump_pre, bool const_bound);
[[nodiscard]] inline bool counted_loop(Block* b, CountedLoop& c, u64 cmps = counted_cmps, bool need_jump_pre = true,
                                       bool const_bound = false) {
    return b->succs.size() == 2 && b->succs[0] == b && counted_self_loop(b, c, cmps, need_jump_pre, const_bound);
}
void enter_guard(const CountedLoop& c, Block* g);
template <class Decide>
inline bool chain_decides(const Block* q, const Block* b, bool jumps_between, Decide decide) {
    for (int n = 0; n < 4; ++n) {
        const Inst* t = q->terminator();
        if (t && t->op == Op::CondBr && q->succs.size() == 2 && q->succs[0] != q->succs[1]) {
            if (int r = decide(t->ops[0], q->succs[0] == b); r >= 0) return r;
        } else if (jumps_between && q->succs.size() != 1) {
            return false;
        }
        if (q->preds.size() != 1) return false;
        b = q, q = q->preds[0];
    }
    return false;
}
template <class Decide>
inline bool entry_decides(const Block* b, bool jumps_between, Decide decide) {
    return b->preds.size() == 1 && chain_decides(b->preds[0], b, jumps_between, decide);
}
Block* dedicated_preheader(Function& f, Block* h, Block* pre);
[[nodiscard]] u64 edge_count(const Function& f, const Block* p, const Block* s);
void profile_leave_count(const Function& f, const Block* p, Block* b, int side);
inline void leave_count(const Function& f, const Block* p, Block* b, int side) {
    if (f.profiled) profile_leave_count(f, p, b, side);
}
void move_count(Block* from, Block* to, u64 part, u64 whole);
void profile_split_loop_count(const Function& f, Block* guard, Block* wide, Block* after, Block* rest, i64 factor);
inline void split_loop_count(const Function& f, Block* guard, Block* wide, Block* after, Block* rest, i64 factor) {
    if (f.profiled) profile_split_loop_count(f, guard, wide, after, rest, factor);
}
Block* split_edge(Function& f, Block* b, usize k);
#if FTLC_CUDA
Block* split_edge(Function& f, Block* from, Block* to);
#endif
void split_critical_edges(Function& f);
void repair_counts(Function& f);
void compact_ids(Function& f);
void release_body(Function& f);
void compute_loop_depth(Function& f);

void compute_block_freq(Function& f);
[[nodiscard]] inline f32 depth_weight(i32 depth) { return f32(1u << (3 * min(depth, 6))); }
[[nodiscard]] f32 succ_share(const Function& f, const Block* b, const Block* s);
[[nodiscard]] f32 profile_share(const Function& f, const Block* b, const Block* s);
[[nodiscard]] inline f32 measured_share(const Function& f, const Block* b, const Block* s) {
    return f.profiled ? profile_share(f, b, s) : -1;
}

}
