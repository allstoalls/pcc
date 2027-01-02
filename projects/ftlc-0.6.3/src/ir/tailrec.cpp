// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/passes.h"
#include "ir/util.h"

namespace Ftl::IR {
namespace {

struct TailSite {
    Block* pred;
    Inst* call;
    Inst* combine;
    Inst* other;
};

bool is_forwarding(const Block* r) {
    for (const Inst* i : r->insts)
        if (i->op != Op::Phi && i->op != Op::Const && i != r->terminator()) return false;
    return r->terminator()->op == Op::Br || r->terminator()->op == Op::Ret;
}

constexpr int max_forwarding_hops = 8;
bool return_along(Block* p, Block* r, Inst** v) {
    Vec<Pair<Block*, Block*>> edges;
    Block* prev = p;
    for (int steps = 0; steps < max_forwarding_hops; ++steps) {
        if (!is_forwarding(r)) return false;
        edges.push_back({prev, r});
        Inst* rt = r->terminator();
        if (rt->op == Op::Ret) {
            Inst* x = rt->ops.empty() ? nullptr : rt->ops[0];
            for (usize k = edges.size(); k-- > 0 && x;) {
                auto [from, blk] = edges[k];
                if (x->op == Op::Phi && x->block == blk) x = x->ops[pred_index(blk, from)];
                else if (x->block == blk && x->op != Op::Const) return false;
            }
            *v = x;
            return true;
        }
        prev = r;
        r = r->succs[0];
    }
    return false;
}

bool return_path(Block* p, Inst** v) {
    Inst* t = p->terminator();
    if (t->op == Op::Ret) {
        *v = t->ops.empty() ? nullptr : t->ops[0];
        return true;
    }
    return t->op == Op::Br && return_along(p, p->succs[0], v);
}

void return_boolean_calls(Function& f) {
    if (f.ret_ty != Ty::I32) return;
    auto self = [&](const Inst* v) { return v->op == Op::Call && v->callee == &f; };
    auto yields_bool = [&](auto& me, const Inst* v, int depth) -> bool {
        if (self(v) || is_boolean(v)) return true;
        return v->op == Op::Phi && depth < 3 && v->ops.size() <= 16
            && std::ranges::all_of(v->ops, [&](const Inst* o) { return o == v || me(me, o, depth + 1); });
    };
    Vec<Block*> sites;
    for (Block* p : f.blocks) {
        const Inst* t = p->terminator();
        bool ret = t->op == Op::Ret && !t->ops.empty() && t->ops[0]->op == Op::Ne;
        if (!ret && (t->op != Op::CondBr || p->succs[0] == p->succs[1])) continue;
        const Inst* c = t->ops[0];
        if ((c->op == Op::Ne || c->op == Op::Eq) && c->ops[1]->is_const(0)) c = c->ops[0];
        if (!self(c) || c->block != p) continue;
        auto after = p->insts.begin() + p->index_of(c) + 1;
        if (std::any_of(after, p->insts.end() - 1, [](const Inst* i) { return has_side_effects(i->op); })) continue;
        if (ret) {
            sites.push_back(p);
            continue;
        }
        usize yes = t->ops[0]->op == Op::Eq ? 1 : 0;
        Inst *one = nullptr, *zero = nullptr;
        if (return_along(p, p->succs[yes], &one) && return_along(p, p->succs[1 - yes], &zero) && one && zero
            && one->is_const(1) && zero->is_const(0))
            sites.push_back(p);
    }
    if (sites.empty()) return;
    for (const Block* b : f.blocks) {
        const Inst* t = b->terminator();
        if (t->op == Op::Ret && (t->ops.empty() || !yields_bool(yields_bool, t->ops[0], 0))) return;
    }
    for (Block* p : sites) {
        Inst* t = p->terminator();
        Inst* c = t->ops[0]->op == Op::Call ? t->ops[0] : t->ops[0]->ops[0];
        BlockList succs = p->succs;
        for (Block* s : succs) remove_pred(s, p);
        set_form(t, Op::Ret, {c});
        p->succs.clear();
    }
    remove_unreachable(f);
    eliminate_dead_code(f);
    f.cfg_changed();
}

template <class Uses>
bool is_tail_position(Function& f, Inst* call, Block* p, Uses& uses) {
    if (call->op != Op::Call || call->callee != &f || call->block != p) return false;
    for (usize j = p->index_of(call) + 1; j + 1 < p->insts.size(); ++j)
        if (has_side_effects(p->insts[j]->op)) return false;
    return call->ty == Ty::None || uses(call) == 1;
}

void rotate_loop(Function& f, Block* h) {
    Inst* t = h->terminator();
    Vec<Block*> latches(h->preds.begin() + 1, h->preds.end());
    if (t->op != Op::CondBr) return;
    for (Block* p : latches)
        if (p->terminator()->op != Op::Br) return;
    Block* s[2] = {h->succs[0], h->succs[1]};
    for (Block* x : s)
        if (x == h || x->preds.size() != 1 || x->count_leading(Op::Phi)) return;
    Vec<Inst*> moved;
    usize work = 0;
    for (Inst* i : h->insts) {
        if (i == t || (i->ops.empty() && is_pure(i->op))) continue;
        bool copied = is_int_alu(i->op) || (arch_info.arch == Arch::A64 && !target_os_macos && i->op == Op::Load && latches.size() == 1);
        if (i->op != Op::Phi && (!copied || ++work > 4)) return;
        moved.push_back(i);
    }
    compute_rpo(f);
    compute_dominators(f);
    auto n = usize(f.next_id);
    auto below = [&](Inst* u, Block* b, usize k) {
        Block* at = u->op == Op::Phi ? b->preds[k] : b;
        return dominates(s[0], at) ? 0 : dominates(s[1], at) ? 1 : -1;
    };
    for (Block* p : latches)
        if (!dominates(s[0], p) && !dominates(s[1], p)) return;
    Vec<u8> in_h(n, 0);
    for (Inst* i : moved) in_h[i->id] = 1;
    auto from_h = [&](Inst* v) { return usize(v->id) < n && in_h[v->id]; };
    for (Block* b : f.blocks)
        for (Inst* u : b->insts)
            for (usize k = 0; k < u->ops.size() && b != h; ++k)
                if (from_h(u->ops[k]) && below(u, b, k) < 0) return;
    ValueMap vm(n);
    Vec<OpList> incoming(moved.size());
    for (usize j = 0; j < latches.size(); ++j) {
        Block* p = latches[j];
        p->take_last();
        for (Inst* i : moved) i->op == Op::Phi ? vm.set(i, i->ops[j + 1]) : (void)clone_mapped(f, i, p, vm);
        clone_mapped(f, t, p, vm);
        for (usize k = 0; k < moved.size(); ++k) incoming[k].push_back(vm.get(moved[k]));
        p->succs = {s[0], s[1]};
    }
    for (Block* p : latches) remove_pred(h, p);
    h->count = h->preds[0]->count;
    Vec<Inst*> phi[2] = {Vec<Inst*>(n, nullptr), Vec<Inst*>(n, nullptr)};
    for (int side = 0; side < 2; ++side) {
        for (Block* p : latches) s[side]->preds.push_back(p);
        Vec<Inst*> made;
        IRBuilder sb = IRBuilder(f).collect(s[side], made);
        for (usize k = 0; k < moved.size(); ++k) {
            Inst* i = moved[k];
            Inst* x = phi[side][i->id] = sb.make(Op::Phi, i->ty, {i});
            for (Inst* v : incoming[k]) x->ops.push_back(v);
        }
        s[side]->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), made.begin(), made.end()); });
    }
    for (Block* b : f.blocks)
        for (Inst* u : b->insts) {
            bool fresh = u->op == Op::Phi && usize(u->id) >= n;
            for (usize k = fresh ? 1 : 0; k < u->ops.size() && b != h; ++k)
                if (from_h(u->ops[k])) {
                    int side = below(u, b, k);
                    if (side < 0) fatal("internal: {}: a rotated header value used below neither successor", f.name);
                    set_operand(u, k, phi[side][u->ops[k]->id]);
                }
        }
    f.cfg_changed();
    number_blocks(f);
}

}

bool eliminate_tail_recursion(Function& f) {
    Block* h = f.blocks[0];
    if (!h->preds.empty()) return false;
    for (Inst* i : h->insts)
        if (i->op == Op::Alloca) return false;
    return_boolean_calls(f);
    Vec<u32> use_count;
    auto uses = [&](const Inst* i) {
        if (use_count.empty()) count_operand_uses(f, use_count);
        return use_count[i->id];
    };
    bool int_ret = f.ret_ty == Ty::I32 || f.ret_ty == Ty::I64;
    Vec<TailSite> sites;
    Op acc_op = Op::Add;
    bool acc_set = false;
    for (Block* p : f.blocks) {
        Inst* v = nullptr;
        if (!return_path(p, &v)) continue;
        if (f.ret_ty == Ty::None) {
            if (v) continue;
            for (usize j = p->insts.size() - 1; j-- > 0;) {
                Inst* i = p->insts[j];
                if (!has_side_effects(i->op)) continue;
                if (is_tail_position(f, i, p, uses)) sites.push_back({p, i, nullptr, nullptr});
                break;
            }
            continue;
        }
        if (!v) continue;
        if (is_tail_position(f, v, p, uses)) {
            sites.push_back({p, v, nullptr, nullptr});
            continue;
        }
        bool ac = v->op == Op::Add || v->op == Op::Mul || v->op == Op::And || v->op == Op::Or || v->op == Op::Xor;
        if (!int_ret || !ac || v->block != p || (acc_set && v->op != acc_op)) continue;
        for (int side = 0; side < 2; ++side) {
            Inst* c = v->ops[side];
            Inst* y = v->ops[1 - side];
            if (c == y || !is_tail_position(f, c, p, uses) || uses(v) != 1) continue;
            if (y->block == p && p->index_of(y) > p->index_of(c)) continue;
            sites.push_back({p, c, v, y});
            acc_op = v->op;
            acc_set = true;
            break;
        }
    }
    if (sites.empty()) return false;
    bool need_acc = false;
    for (auto& s : sites) need_acc |= s.combine != nullptr;

    Block* e = f.new_block();
    if (h->count) {
        e->count = h->count;
        for (auto& s : sites) e->count -= min(e->count, s.pred->count);
        e->count = max<u64>(e->count, 1);
    }
    Vec<Inst*> args(f.params.size(), nullptr);
    for (usize k = 0; k < h->insts.size();) {
        Inst* i = h->insts[k];
        if (i->op == Op::Arg) {
            args[i->imm] = i;
            e->append(i);
            h->erase_at(k);
        } else {
            ++k;
        }
    }
    IRBuilder(f, e).branch(nullptr, h);
    Vec<Inst*> phis(args.size(), nullptr);
    Replacer rp(f);
    Vec<Inst*> new_phis;
    IRBuilder hb = IRBuilder(f).collect(h, new_phis);
    for (usize k = 0; k < args.size(); ++k)
        if (args[k]) rp.set(args[k], phis[k] = hb.make(Op::Phi, args[k]->ty, {args[k]}));
    Inst* acc = nullptr;
    if (need_acc) {
        i64 identity = acc_op == Op::Mul ? 1 : acc_op == Op::And ? -1 : 0;
        acc = hb.make(Op::Phi, f.ret_ty, {IRBuilder(f).at_index(e, 0).constant(f.ret_ty, identity)});
    }
    rp.apply(f);
    h->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), new_phis.begin(), new_phis.end()); });
    for (auto& s : sites) {
        Block* p = s.pred;
        Inst* t = p->terminator();
        if (t->op == Op::Br) remove_pred(p->succs[0], p);
        set_form(t, Op::Br, {});
        p->succs = {h};
        h->preds.push_back(p);
        for (usize k = 0; k < phis.size(); ++k)
            if (phis[k]) add_operand(phis[k], s.call->ops[k]);
        if (acc) {
            Inst* next = acc;
            if (s.combine) {
                Inst* y = s.other;
                y = rp.resolve(y);
                next = IRBuilder(f).before_terminator(p).make(acc_op, f.ret_ty, {acc, y});
            }
            add_operand(acc, next);
        }
        p->erase_at(usize(find(p->insts, s.call) - p->insts.begin()));
        if (s.combine) p->erase_at(usize(find(p->insts, s.combine) - p->insts.begin()));
    }
    if (acc)
        for (Block* b : f.blocks) {
            Inst* t = b->terminator();
            if (t->op != Op::Ret || t->ops.empty()) continue;
            set_operand(t, 0, IRBuilder(f).before_terminator(b).make(acc_op, f.ret_ty, {acc, t->ops[0]}));
        }
    f.blocks.pop_back();
    f.blocks.insert(f.blocks.begin(), e);
    f.cfg_changed();
    number_blocks(f);
    rotate_loop(f, h);
    return true;
}

}
