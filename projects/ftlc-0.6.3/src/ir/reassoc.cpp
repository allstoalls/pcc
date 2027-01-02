// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {

namespace {

constexpr usize max_leaves = 64;

bool assoc_vop(i64 enc) {
    if (enc & (vop_has_imm | vop_ext_form | vop_unary | vop_rev | vop_is4 | vop_xmm0 | vop_kmask | vop_kzero
               | vop_kdst | vop_ksrc | vop_dst_src | vop_er))
        return false;
    if (((enc >> vop_prefix_shift) & 3) != 0) return false;
    bool d256 = (enc & vop_d256) != 0, d512 = (enc & vop_d512) != 0;
    if (((enc & vop_x256) != 0) != d256 || ((enc & vop_y256) != 0) != d256) return false;
    if (((enc & vop_x512) != 0) != d512 || ((enc & vop_y512) != 0) != d512) return false;
    auto op = u8(enc);
    int map = int((enc >> vop_map_shift) & 3);
    if (map == 1) return op == 0x40;
    return map == 0
        && (op == 0xFC || op == 0xFD || op == 0xFE || op == 0xD4 || op == 0xD5 || op == 0xDB || op == 0xEB
            || op == 0xEF);
}

bool assoc_op(const Inst* i) {
    switch (i->op) {
        case Op::Add:
        case Op::Mul:
        case Op::And:
        case Op::Or:
        case Op::Xor: return i->ty == Ty::I32 || i->ty == Ty::I64;
        case Op::VOp: return i->ops.size() == 2 && assoc_vop(i->imm);
        default: return false;
    }
}

bool same_op(const Inst* a, const Inst* n) {
    return n->op == a->op && n->ty == a->ty && n->block == a->block && !n->dead && (n->op != Op::VOp || n->imm == a->imm);
}

struct Item {
    Inst* v;
    i32 key;
    i32 height;
};
static Inst* remade(Function& f, Block* b, Vec<Inst*>& seq, const Inst* v, Inst* x, Inst* y, Vec<u32>& uses,
                    Vec<Inst*>& user) {
    Inst* n = IRBuilder(f).collect(b, seq).make(v->op, v->ty, {x, y});
    n->imm = v->imm, n->mem = v->mem, n->mem_signed = v->mem_signed;
    n->int_addr = v->int_addr;
    user[x->id] = user[y->id] = n;
    uses[n->id] = 1;
    return n;
}
static void join_flags(Inst* v, const Vec<Inst*>& inner) {
    for (const Inst* n : inner) v->int_addr = v->int_addr || (n->int_addr && !n->ops[1]->is_const());
}
static void place_made(Block* b, Vec<Item>& made, Vec<Inst*>& seq) {
    stable_sort(made, [](const Item& x, const Item& y) { return x.key < y.key; });
    seq.clear();
    usize m = 0;
    for (; m < made.size() && made[m].key < 0; ++m) seq.push_back(made[m].v);
    for (usize at = 0; at < b->insts.size(); ++at) {
        if (!b->insts[at]->dead) seq.push_back(b->insts[at]);
        for (; m < made.size() && made[m].key == i32(at); ++m) seq.push_back(made[m].v);
    }
    b->edit_insts([&](Vec<Inst*>& v) { v.assign(seq.begin(), seq.end()); });
}

struct Tree {
    const Inst* root;
    const Vec<u32>& uses;
    const Inst* phi;
    Vec<Inst*>& leaves;
    Vec<Inst*>& inner;
    int phi_depth = 0;
    int phis = 0;
    bool too_big = false;

    void walk(Inst* n, int depth) {
        if (too_big) return;
        if (depth > 0 && !(same_op(root, n) && uses[n->id] == 1)) {
            if (n == phi) ++phis, phi_depth = depth;
            leaves.push_back(n);
            if (leaves.size() > max_leaves) too_big = true;
            return;
        }
        if (depth > 0) inner.push_back(n);
        walk(n->ops[0], depth + 1);
        walk(n->ops[1], depth + 1);
    }
};

bool long_recurrence(const Inst* q) {
    if (!loop_header(q->block)) return false;
    for (usize k = 0; k < q->ops.size(); ++k) {
        const Inst* v = q->ops[k];
        if (q->block->preds[k]->rpo < q->block->rpo) continue;
        if (v == q) continue;
        if (!((v->op == Op::Add || v->op == Op::Sub) && v->ops[0] == q && v->ops[1]->block != v->block)
            && !(v->op == Op::Add && v->ops[1] == q && v->ops[0]->block != v->block))
            return true;
    }
    return false;
}

bool carried(const Inst* v, const Block* b, const Inst* p, int& budget, Vec<u32>& seen, u32 stamp) {
    if (v->block != b) return false;
    if (seen[v->id] == stamp) return false;
    seen[v->id] = stamp;
    if (--budget < 0) return true;
    if (v->op == Op::Phi) return v == p || long_recurrence(v);
    if (v->op == Op::Load || v->op == Op::Call) return false;
    for (const Inst* o : v->ops)
        if (carried(o, b, p, budget, seen, stamp)) return true;
    return false;
}

bool reaches(const Inst* x, const Inst* target, int& budget, Vec<u32>& seen, u32 stamp) {
    if (x == target) return true;
    if (x->op == Op::Phi || x->op == Op::Load || seen[x->id] == stamp || --budget < 0) return false;
    seen[x->id] = stamp;
    for (const Inst* o : x->ops)
        if (reaches(o, target, budget, seen, stamp)) return true;
    return false;
}

}

bool reassociate_loop_chains(Function& f, bool self_loops) {
    constexpr u64 lo = op_bit_lo(Op::Add) | op_bit_lo(Op::Mul) | op_bit_lo(Op::And) | op_bit_lo(Op::Or)
        | op_bit_lo(Op::Xor) | op_bit_lo(Op::VOp);
    constexpr u64 hi = op_bit_hi(Op::Add) | op_bit_hi(Op::Mul) | op_bit_hi(Op::And) | op_bit_hi(Op::Or)
        | op_bit_hi(Op::Xor) | op_bit_hi(Op::VOp);
    auto phi_term = [](const Inst* i) {
        const Inst* x = i->ops[0];
        const Inst* y = i->ops[1];
        return (x->op == Op::Phi && !y->is_const()) || (y->op == Op::Phi && !x->is_const());
    };
    bool any = false;
    for (const Block* b : f.blocks) {
        if (self_loops && !contains(b->succs, b)) continue;
        for (const Inst* j : b->insts) {
            if (!op_in(j->op, lo, hi) || j->ops.size() != 2) continue;
            for (const Inst* i : j->ops)
                if (i->op == j->op && i->ops.size() == 2 && phi_term(i) && same_op(j, i)) any = true;
        }
        if (any) break;
    }
    if (!any) return false;
    compute_rpo(f);
    Scratch<Vec<u32>> uses;
    Scratch<Vec<Inst*>> user, cand;
    uses.assign(usize(f.next_id), 0);
    user.assign(usize(f.next_id), nullptr);
    cand.clear();
    for (Block* b : f.blocks)
        for (Inst* i : b->insts) {
            for (Inst* o : i->ops) ++uses[o->id], user[o->id] = i;
            if (!op_in(i->op, lo, hi) || i->ops.size() != 2 || !assoc_op(i)) continue;
            if (self_loops && !contains(b->succs, b)) continue;
            for (int k = 0; k < 2; ++k) {
                Inst* x = i->ops[k];
                if (x->op == Op::Phi && x->ty == i->ty && !i->ops[1 - k]->is_const() && loop_header(x->block))
                    cand.push_back(x), cand.push_back(i);
            }
        }
    if (cand.empty()) return false;
    Scratch<Vec<Inst*>> leaves, inner, seq;
    Scratch<Vec<i32>> pos;
    Scratch<Vec<Item>> items, made, stack;
    Scratch<Vec<u32>> seen;
    seen.assign(usize(f.next_id), 0);
    u32 stamp = 0;
    bool changed = false;
    for (usize k = 0; k < cand.size(); k += 2) {
        Inst* p = cand[k];
        Inst* v = cand[k + 1];
        if (v->dead || !assoc_op(v)) continue;
        while (uses[v->id] == 1 && same_op(v, user[v->id])) v = user[v->id];
        leaves.clear();
        inner.clear();
        Tree t{v, uses, p, leaves, inner};
        t.walk(v, 0);
        if (t.too_big || t.phis != 1 || t.phi_depth < 2) continue;
        seen.resize(max(seen.size(), usize(f.next_id)), 0);
        bool cycle = false;
        for (usize e = 0; e < p->ops.size() && !cycle; ++e) {
            if (p->block->preds[e]->rpo < p->block->rpo) continue;
            int steps = 512;
            cycle = reaches(p->ops[e], v, steps, seen, ++stamp);
        }
        if (!cycle) continue;
        int budget = 512;
        ++stamp;
        if (any_of(leaves,
                        [&](const Inst* l) { return l != p && carried(l, v->block, p, budget, seen, stamp); }))
            continue;
        Block* b = v->block;
        pos.resize(max(pos.size(), usize(f.next_id)));
        for (usize at = 0; at < b->insts.size(); ++at) pos[b->insts[at]->id] = i32(at);
        i32 first = pos[v->id];
        for (const Inst* n : inner) first = min(first, pos[n->id]);
        auto key = [&](const Inst* l) { return max(l->block == b ? pos[l->id] : -1, first - 1); };
        bool add = v->op == Op::Add;
        Inst* konst = nullptr;
        bool consts = false;
        items.clear();
        for (Inst* l : leaves) {
            if (l == p) continue;
            if (add && (is_compare(l->op) || (l->op == Op::ZExt && is_compare(l->ops[0]->op)))) consts = true;
            if (add && l->is_const()) {
                consts |= konst != nullptr;
                konst = l;
                continue;
            }
            items.push_back({l, key(l), 0});
        }
        if (consts || items.size() < (konst ? 2U : 1U)) continue;
        join_flags(v, inner);
#if FTLC_CUDA
        const bool exact = exact_sum(v, inner);
#endif
        stable_sort(items, [](const Item& x, const Item& y) { return x.key < y.key; });
        uses.resize(max(uses.size(), usize(f.next_id) + items.size()), 0);
        user.resize(uses.size(), nullptr);
        made.clear();
        stack.clear();
        auto merge = [&] {
            Item y = take_back(stack);
            Item x = stack.back();
            Inst* n = remade(f, b, seq, v, x.v, y.v, uses, user);
#if FTLC_CUDA
            n->step = exact;
#endif
            stack.back() = {n, max(x.key, y.key), x.height + 1};
            made.push_back(stack.back());
        };
        for (const Item& it : items) {
            stack.push_back(it);
            while (stack.size() >= 2 && stack[stack.size() - 2].height == stack.back().height) merge();
        }
        while (stack.size() >= 2) merge();
        Inst* rest = stack.back().v;
        user[rest->id] = v;
        if (konst) {
            stack.push_back({p, stack.back().key, 0});
            merge();
            swap(stack.back().v->ops[0], stack.back().v->ops[1]);
            p = stack.back().v;
            user[p->id] = v;
            rest = konst;
        }
        for (Inst* n : inner) truncate_operands(n, 0), kill(n);
        set_operands(v, {p, rest});
#if FTLC_CUDA
        v->drop_ub_flags(), v->whole = exact;
#else
        v->drop_ub_flags();
#endif
        changed = true;
        place_made(b, made, seq);
    }
    return changed;
}

bool reassociate_by_height(Function& f) {
    auto scalar_assoc = [](const Inst* i) { return i->op != Op::VOp && i->ops.size() == 2 && assoc_op(i); };
    auto candidate = [&](const Block* b) {
        for (const Inst* j : b->insts) {
            if (!scalar_assoc(j) || j->ops[0]->is_const() || j->ops[1]->is_const()) continue;
            for (const Inst* i : j->ops)
                if (same_op(j, i) && !i->ops[0]->is_const() && !i->ops[1]->is_const()) return true;
        }
        return false;
    };
    usize first = 0, nb = f.blocks.size();
    while (first < nb && !candidate(f.blocks[first])) ++first;
    if (first == nb) return false;
    if (f.rpo_epoch != f.cfg_epoch) first = nb;
    compute_rpo(f);
    Scratch<Vec<u32>> uses;
    Scratch<Vec<Inst*>> user;
    count_operand_uses(f, uses, user);
    Scratch<Vec<i32>> height, pos;
    height.assign(usize(f.next_id), 0);
    pos.assign(usize(f.next_id), 0);
    Scratch<Vec<Inst*>> leaves, inner, seq;
    Scratch<Vec<Item>> items, made;
    auto latency = [](const Inst* i) {
        switch (i->op) {
            case Op::Phi:
            case Op::Const: return 0;
            case Op::Load: return 4;
            case Op::Mul: return 3;
            case Op::Call: return 5;
            default: return 1;
        }
    };
    bool changed = false;
    for (usize bi = first < nb ? first : 0; bi < f.blocks.size(); ++bi) {
        Block* b = f.blocks[bi];
        if (bi != first && !candidate(b)) continue;
        made.clear();
        bool block_changed = false;
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* v = b->insts[at];
            pos[v->id] = i32(at);
            if (v->dead) continue;
            i32 h = 0;
            for (const Inst* o : v->ops)
                if (o->block == b && usize(o->id) < height.size()) h = max(h, height[o->id]);
            height[v->id] = v->op == Op::Phi ? 0 : h + latency(v);
            if (!scalar_assoc(v) || (uses[v->id] == 1 && user[v->id] && same_op(v, user[v->id]))) continue;
            if (!same_op(v, v->ops[0]) && !same_op(v, v->ops[1])) continue;
            leaves.clear();
            inner.clear();
            Tree t{v, uses, nullptr, leaves, inner};
            t.walk(v, 0);
            if (t.too_big || inner.empty()) continue;
            bool add = v->op == Op::Add, skip = false;
            Inst* konst = nullptr;
            items.clear();
            i32 first_pos = pos[v->id];
            for (const Inst* n : inner) first_pos = min(first_pos, pos[n->id]);
            for (Inst* l : leaves) {
                if (l->op == Op::Phi && loop_header(l->block)) skip = true;
                if (add && (is_compare(l->op) || (l->op == Op::ZExt && is_compare(l->ops[0]->op)))) skip = true;
                if (l->is_const()) {
                    skip |= konst != nullptr;
                    konst = l;
                    if (add) continue;
                }
                i32 lh = l->block == b ? height[l->id] : 0;
                items.push_back({l, max(l->block == b ? pos[l->id] : -1, first_pos - 1), lh});
            }
            if (skip || items.size() < 3) continue;
            stable_sort(items, [](const Item& x, const Item& y) { return x.key < y.key; });
            {
                usize late = 0;
                for (usize k = 1; k < items.size(); ++k)
                    if (items[k].height >= items[late].height) late = k;
                Item l = items[late];
                items.erase(items.begin() + late);
                items.push_back(l);
            }
            i32 lat = latency(v);
            {
                i32 nh = items[0].height;
                for (usize k = 1; k < items.size(); ++k) nh = max(nh, items[k].height) + lat;
                if (add && konst) nh += lat;
                if (nh >= height[v->id]) continue;
                height[v->id] = nh;
            }
            uses.resize(max(uses.size(), usize(f.next_id) + items.size() + 1), 0);
            user.resize(uses.size(), nullptr);
            height.resize(uses.size(), 0);
            pos.resize(uses.size(), 0);
            join_flags(v, inner);
#if FTLC_CUDA
            const bool exact = exact_sum(v, inner);
#endif
            auto make = [&](Item x, Item y) {
                Inst* n = remade(f, b, seq, v, x.v, y.v, uses, user);
#if FTLC_CUDA
                n->step = exact;
#endif
                height[n->id] = max(x.height, y.height) + lat;
                Item r{n, max(x.key, y.key), height[n->id]};
                made.push_back(r);
                return r;
            };
            seq.clear();
            Item x = items[0];
            for (usize k = 1; k + 1 < items.size(); ++k) x = make(x, items[k]);
            Item y = items.back();
            for (Inst* n : inner) truncate_operands(n, 0), kill(n);
            if (add && konst) {
                Item r = make(x, y);
                set_operands(v, {r.v, konst});
                user[r.v->id] = v;
            } else {
                set_operands(v, {x.v, y.v});
                user[x.v->id] = user[y.v->id] = v;
            }
#if FTLC_CUDA
            v->drop_ub_flags(), v->whole = exact;
#else
            v->drop_ub_flags();
#endif
            block_changed = true;
        }
        if (!block_changed) continue;
        changed = true;
        place_made(b, made, seq);
    }
    return changed;
}

}
