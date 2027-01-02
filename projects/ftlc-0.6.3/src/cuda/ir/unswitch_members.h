// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

    bool of_arguments(const Inst* v, int depth = max_cond_depth) const {
        if (v->op == Op::Const || (v->op == Op::Arg && f.kernel)) return true;
        return depth && pure_op(v->op)
            && std::ranges::all_of(v->ops, [&](const Inst* o) { return of_arguments(o, depth - 1); });
    }
    static bool blocks_copies(const Inst* i) {
        if (i->op != Op::Call) return i->op == Op::Alloca || i->op == Op::Syscall;
        const Function* g = i->callee;
        if (!g) return true;
        if ((g->attrs & FnAttr::Cold) || g->grows) return false;
        const bool repeatable = g->attrs & (FnAttr::Const | FnAttr::Pure);
        return !(g->ptx && (repeatable || StringView(g->ptx).contains("atom.")));
    }
    bool leaves_to_one_place() {
        Vec<Block*> to;
        for (usize ways = 0;; ways = 0) {
            to.clear();
            for (const Block* b : body)
                for (Block* s : b->succs)
                    if (!inside(s) && ++ways && std::ranges::find(to, s) == to.end()) to.push_back(s);
            if (ways <= 1 || to.size() == 1) return true;
            auto prevents_copy = [](const Inst* i) {
                return i->op == Op::Call || i->op == Op::Alloca || i->op == Op::Syscall;
            };
            auto own = std::ranges::find_if(to, [&](const Block* s) {
                return s->succs.size() == 1 && s->insts.size() <= 16
                    && std::ranges::all_of(s->preds, [&](const Block* p) { return inside(p); })
                    && std::ranges::none_of(s->insts, prevents_copy);
            });
            if (own == to.end()) return false;
            in[(*own)->id] = 1, body.push_back(*own);
        }
    }
    static int first_only(const Inst* c, const Block* h, usize back) {
        if (!is_int_compare(c->op)) return -1;
        const Inst *p = c->ops[0], *x = c->ops[1];
        if (p->op != Op::Phi || p->block != h || p->ty != Ty::I32) return -1;
        const Inst *from = p->ops[1 - back], *n = p->ops[back];
        if (n->op != Op::Add || !n->nsw || n->ops[0] != p || !n->ops[1]->is_const() || n->ops[1]->imm == 0) return -1;
        const i64 by = static_cast<i32>(n->ops[1]->imm);
        const bool both = from->is_const() && x->is_const();
        const i64 off = both ? i64{static_cast<i32>(x->imm)} - static_cast<i32>(from->imm) : 0;
        if (!both && from != x) return -1;
        switch (c->op) {
            case Op::Eq: return off == 0 ? 1 : -1;
            case Op::Ne: return off == 0 ? 0 : -1;
            case Op::Sgt: return by > 0 && off >= 0 && off < by ? 0 : -1;
            case Op::Sge: return by > 0 && off > 0 && off <= by ? 0 : -1;
            case Op::Slt: return by > 0 && off > 0 && off <= by ? 1 : -1;
            case Op::Sle: return by > 0 && off >= 0 && off < by ? 1 : -1;
            default: return -1;
        }
    }
    bool peel() {
        compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
        const usize nb = f.blocks.size();
        in.assign(nb, 0), seen.assign(nb, 0);
        Vec<LiveOut> uses;
        for (Block* h : Vec<Block*>(f.blocks)) {
            if (h->rpo <= 0 || h->preds.size() != 2) continue;
            loop_entries(h, latches, outside);
            if (latches.size() != 1 || outside.size() != 1) continue;
            Block* latch = latches[0];
            const usize back = pred_index(h, latch);
            usize size = 0;
            Vec<Pair<Inst*, int>> tests;
            const bool small = collect_small_body(h, size) && size <= 60;
            if (small)
                for (Block* b : body)
                    for (Inst* i : b->insts)
                        if (const int r = first_only(i, h, back); r >= 0) tests.push_back({i, r});
            const bool waits = std::ranges::any_of(body, [](const Block* b) {
                return std::ranges::any_of(b->insts, reads_shared);
            });
            const bool inner = std::ranges::all_of(body, [&](const Block* b) {
                return b == latch || std::ranges::none_of(b->succs, [&](const Block* s) { return is_back_edge(s, b); });
            });
            if (tests.empty() || waits || !inner || growth + size > max_function_growth || !live_outs(uses)) {
                for (Block* b : body) in[b->id] = 0;
                continue;
            }
            growth += size;
            Block* pre = dedicated_preheader(f, h, outside[0]);
            Vec<Block*> bmap(nb, nullptr);
            ValueMap vmap(static_cast<usize>(f.next_id));
            clone_region(f, body, bmap, vmap);
            for (Block* b : body) {
                Block* c = bmap[static_cast<usize>(b->id)];
                c->cold = b->cold, c->hint_cold = b->hint_cold, c->in_handler = b->in_handler;
                for (Block* s : b->succs) {
                    if (inside(s)) continue;
                    const usize k = pred_index(s, b);
                    s->preds.push_back(c);
                    for (Inst* i : s->phis()) add_operand(i, vmap.get(i->ops[k]));
                }
            }
            Vec<Pair<Pair<Inst*, Block*>, Inst*>> phis;
            for (const LiveOut& u : uses) {
                Inst* v = u.user->ops[u.slot];
                auto same = [&](const auto& x) { return x.first.first == v && x.first.second == u.exit; };
                auto it = std::ranges::find_if(phis, same);
                Inst* phi = it != phis.end() ? it->second : nullptr;
                if (!phi) {
                    phi = f.new_inst(Op::Phi, v->ty);
                    for (Block* p : u.exit->preds) phi->ops.push_back(inside(p) ? v : vmap.get(v));
                    u.exit->insert_at(0, phi);
                    phis.push_back({{v, u.exit}, phi});
                }
                set_operand(u.user, u.slot, phi);
            }
            Block *first = bmap[static_cast<usize>(h->id)], *last = bmap[static_cast<usize>(latch->id)];
            for (Inst* phi : h->phis()) set_operand(phi, 1 - back, vmap.get(phi->ops[back]));
            for (Inst* phi : first->phis()) { Inst* v = phi->ops[1 - back]; set_operands(phi, {v}); }
            first->preds = {pre};
            h->preds.set(1 - back, last);
            last->succs.replace(first, h);
            pre->succs = {first};
            for (const auto& [c, r] : tests) become_const(vmap.get(c), r), become_const(c, !r);
            f.cfg_changed();
            return true;
        }
        return false;
    }
