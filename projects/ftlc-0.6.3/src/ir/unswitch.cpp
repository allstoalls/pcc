// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/builder.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {

namespace {

constexpr usize max_loop_insts = 100;
constexpr usize max_growth = 160;
constexpr usize max_function_growth = 400;
constexpr int max_unswitches = 12;
#if FTLC_CUDA
constexpr usize max_guard_growth = 80;
#endif
constexpr int max_cond_depth = 4;

bool pure_op(Op op) { return is_compare(op) || op == Op::Const || is_int_alu(op); }
bool defined_before(const Inst* v, int d, i32 at);

void find_candidates(Function& f, Vec<Pair<i32, i32>>& loops, Vec<i32>& cands) {
    compute_rpo(f);
    usize nb = f.blocks.size();
    loops.clear();
    cands.clear();
    for (usize k = 0; k < nb; ++k) {
        i32 end = -1;
        for (const Block* p : f.blocks[k]->preds) end = max(end, p->rpo);
        if (end >= i32(k)) loops.push_back({static_cast<i32>(k), end});
    }
    if (loops.empty()) return;
    Scratch<Vec<i32>> inner;
    inner.assign(nb, -1);
    for (const auto& [h, end] : loops)
        for (i32 k = h; k <= end; ++k) inner[k] = h;
    for (usize k = usize(loops[0].first); k < nb; ++k) {
        const Block* b = f.blocks[k];
        if (inner[k] < 0 || b->succs.size() < 2 || b->terminator()->ops[0]->is_const()) continue;
        if (defined_before(b->terminator()->ops[0], max_cond_depth, inner[k])) cands.push_back(i32(k));
    }
}

#if FTLC_CUDA
#include "cuda/ir/rounds.h"
#endif
struct Unswitcher {
    Function& f;
    Vec<u8> in;
    Vec<Block*> body;
    Vec<Block*> latches, outside, work, order;
    Vec<u8> seen;
    Vec<Pair<i32, i32>> loops;
    Vec<i32> cands;
#if FTLC_CUDA
    usize scale;
#endif
    usize growth = 0;

#if FTLC_CUDA
    explicit Unswitcher(Function& fn, usize n = 1) : f(fn), scale(n) {}
#else
    explicit Unswitcher(Function& fn) : f(fn) {}
#endif

    [[nodiscard]] bool inside(const Block* b) const { return usize(b->id) < in.size() && in[b->id]; }

    bool invariant(const Inst* v, int depth) const {
        if (!inside(v->block) || v->op == Op::Const) return true;
        if (rounding_math && raises_fp_flag(v)) return false;
        if (depth == 0 || !pure_op(v->op) || is_vec_ty(v->ty)) return false;
        return std::all_of(v->ops.begin(), v->ops.end(), [&](const Inst* o) { return invariant(o, depth - 1); });
    }

    Inst* materialize(Inst* v, Block* pre, Vec<Pair<Inst*, Inst*>>& memo) {
        if (!inside(v->block)) return v;
        for (auto& [a, b] : memo)
            if (a == v) return b;
        Inst* c = clone_inst(f, v);
        c->drop_ub_flags();
        for (Inst* o : v->ops) c->ops.push_back(materialize(o, pre, memo));
        pre->insert_before_terminator(c);
        memo.push_back({v, c});
        return c;
    }

    static bool select_shaped(const Block* b) {
        auto arm = [&](const Block* a, const Block* join) {
            if (a == join) return true;
            if (a->preds.size() != 1 || a->succs.size() != 1 || a->succs[0] != join || a->insts.size() > 5) return false;
            for (const Inst* i : a->insts)
                if (i->op != Op::Br && !pure_op(i->op) && i->op != Op::Select && i->op != Op::FAdd && i->op != Op::FSub
                    && i->op != Op::FMul && i->op != Op::Mul)
                    return false;
            return true;
        };
        const Block* s0 = b->succs[0];
        const Block* s1 = b->succs[1];
        const Block* join = s0->succs.size() == 1 && s0->preds.size() == 1 ? s0->succs[0] : s0;
        return arm(s0, join) && arm(s1, join) && (s0 != join || s1->succs.size() == 1);
    }

#if FTLC_CUDA
    static Pair<const Inst*, bool> tested(const Inst* c) {
        bool zero = false;
        for (; (c->op == Op::Eq || c->op == Op::Ne) && c->ops[1]->is_const(0); c = c->ops[0]) zero ^= c->op == Op::Eq;
        return {c, zero};
    }

#endif
    i64 decided(const Inst* t, const Inst* term, const Inst* cond, u32 j) const {
#if FTLC_CUDA
        if (t->op != term->op) return -1;
        if (t->op == Op::CondBr) {
            const auto [a, zero] = tested(t->ops[0]);
            const auto [b, term_zero] = tested(cond);
            return a == b ? i64{j ^ u32{zero != term_zero}} : -1;
        }
        if (t->ops[0] != cond) return -1;
        if (t->imm == term->imm) return j;
#else
        if (t->op != term->op || t->ops[0] != cond) return -1;
        if (t->op != Op::Switch || t->imm == term->imm) return j;
#endif
        Vec<u64> at{0};
        u64 wmask = cond->ty == Ty::I64 ? ~0ull : 0xffffffffull;
        for (const Inst* x : {term, t})
            for (auto [c, end] = switch_cases(f, x); c != end; ++c) {
                at.push_back(c->lo);
                if (c->hi != wmask) at.push_back(c->hi + 1);
            }
        i64 r = -1;
        for (u64 v : at)
            if (switch_succ(f, term, i64(v)) == j) {
                i64 s = switch_succ(f, t, i64(v));
                if (r >= 0 && s != r) return -1;
                r = s;
            }
        return r;
    }
    usize copy_size(Block* h, const Inst* term, u32 succ) {
        work.clear();
        work.push_back(h);
        usize n = 0;
        for (Block* b : body) seen[b->id] = 0;
        seen[h->id] = 1;
        while (!work.empty()) {
            Block* b = take_back(work);
            n += b->insts.size();
            const Inst* t = b->terminator();
            i64 d = decided(t, term, term->ops[0], succ);
            for (usize k = 0; k < b->succs.size(); ++k) {
                Block* s = b->succs[k];
                if (d >= 0 && k != usize(d)) continue;
                if (!inside(s) || seen[s->id]) continue;
                seen[s->id] = 1;
                work.push_back(s);
            }
        }
        return n;
    }

    struct LiveOut {
        Inst* user;
        usize slot;
        Block* exit;
    };

    bool live_outs(Vec<LiveOut>& uses) {
        uses.clear();
        for (Block* b : f.blocks) {
            if (inside(b)) continue;
            for (Inst* i : b->insts)
                for (usize k = 0; k < i->ops.size(); ++k) {
                    Inst* o = i->ops[k];
                    if (!o->block || !inside(o->block)) continue;
                    Block* at = b;
                    if (i->op == Op::Phi) {
                        at = b->preds[k];
                        if (inside(at)) continue;
                    }
                    while (at->idom && !inside(at->idom)) {
                        if (at->idom == at) return false;
                        at = at->idom;
                    }
                    if (!at->idom) return false;
                    for (const Block* p : at->preds)
                        if (!inside(p)) return false;
                    uses.push_back({i, k, at});
                }
        }
        return true;
    }

    bool collect_small_body(Block* h, usize& size) {
        size = 0;
        auto take = [&](Block* b) {
            in[b->id] = 1;
            body.push_back(b);
            size += b->insts.size();
#if FTLC_CUDA
            if (size > max_loop_insts * scale) return false;
            if (std::ranges::any_of(b->insts, blocks_copies)) return false;
#else
            if (size > max_loop_insts) return false;
            for (const Inst* i : b->insts)
                if (i->op == Op::Alloca || i->op == Op::Syscall
                    || (i->op == Op::Call && !(i->callee->attrs & FnAttr::Cold)))
                    return false;
#endif
            return true;
        };
        body.clear();
        bool ok = take(h);
        work.assign(latches.begin(), latches.end());
        while (ok && !work.empty()) {
            Block* x = take_back(work);
            if (in[x->id]) continue;
            ok = take(x);
            for (Block* p : x->preds) work.push_back(p);
        }
        return ok;
    }

#if FTLC_CUDA
#include "cuda/ir/unswitch_members.h"
#endif
    bool once() {
        if (cands.empty()) return false;
        compute_dominators(f);
        usize nb = f.blocks.size();
        in.assign(nb, 0);
        seen.assign(nb, 0);
        Vec<LiveOut> uses;
        for (const auto& [hi, end] : loops) {
            auto c = std::lower_bound(cands.begin(), cands.end(), hi);
            if (c == cands.end() || *c > end || hi == 0) continue;
            Block* h = f.blocks[hi];
            loop_entries(h, latches, outside);
            if (latches.empty() || outside.size() != 1) continue;
#if FTLC_CUDA
            usize size = 0, g = 0, all = 0;
#else
            usize size = 0, g = 0;
#endif
            Inst* cond = nullptr;
            Inst* term = nullptr;
            if (collect_small_body(h, size)) {
                order.assign(body.begin(), body.end());
                sort(order, [](const Block* x, const Block* y) { return x->id < y->id; });
                i32 deepest = -1;
#if FTLC_CUDA
                const bool once = waits_before_loop(h);
#endif
                for (Block* b : order) {
                    Inst* t = b->terminator();
                    bool sw = t->op == Op::Switch;
                    if ((t->op != Op::CondBr && !sw) || t->ops[0]->is_const() || b->succs[0] == b->succs[1]
                        || !std::ranges::all_of(b->succs, [&](const Block* s) { return inside(s); })
                        || !invariant(t->ops[0], max_cond_depth) || (!sw && select_shaped(b)))
                        continue;
                    if (deepest < 0) {
                        compute_loop_depth(f);
                        for (const Block* x : body) deepest = max<i32>(deepest, x->loop_depth);
                    }
#if FTLC_CUDA
                    const bool deep = b->loop_depth == deepest;
                    if (once ? deep || !of_arguments(t->ops[0]) : !deep) continue;
#else
                    if (b->loop_depth != deepest) continue;
#endif
                    usize copies = 0;
                    for (u32 k = 0; k < b->succs.size(); ++k) copies += copy_size(h, t, k);
#if FTLC_CUDA
                    const usize more = copies > size ? copies - size : 0;
                    all += more;
                    const bool too_large = more > (once ? max_guard_growth : max_growth * scale);
                    if (too_large || growth + (once ? all : more) > max_function_growth * scale) {
                        if (!once) continue;
                        cond = nullptr;
                        break;
                    }
                    if (!cond) cond = t->ops[0], term = t, g = more;
                    if (!once) break;
#else
                    g = copies > size ? copies - size : 0;
                    if (g > max_growth || growth + g > max_function_growth) continue;
                    cond = t->ops[0], term = t;
                    break;
#endif
                }
            }
#if FTLC_CUDA
            if (cond && ((machine.threads_in_step && !leaves_to_one_place()) || !live_outs(uses))) cond = nullptr;
#else
            if (cond && !live_outs(uses)) cond = nullptr;
#endif
            if (cond) {
                growth += g;
                unswitch(h, outside[0], term, uses);
                return true;
            }
            for (Block* b : body) in[b->id] = 0;
        }
        return false;
    }

    void unswitch(Block* h, Block* entry, Inst* term, const Vec<LiveOut>& uses) {
        Inst* cond = term->ops[0];
        usize nb = f.blocks.size(), n = term->block->succs.size();
        Block* pre = dedicated_preheader(f, h, entry);
        Vec<Vec<Block*>> bmaps(n);
        Vec<ValueMap> vmaps(n);
        UnorderedMap<const Block*, usize> copy_of;
        Vec<f64> part(n, 1.0 / f64(n));
        if (f32 s = measured_share(f, term->block, term->block->succs[0]); n == 2 && s >= 0)
            part[0] = std::clamp(f64(s), 0.01, 0.99), part[1] = 1 - part[0];
        for (usize j = 1; j < n; ++j) {
            bmaps[j].assign(nb, nullptr);
            vmaps[j] = ValueMap(usize(f.next_id));
            clone_region(f, body, bmaps[j], vmaps[j]);
            for (Block* b : body) {
                Block* c = bmaps[j][b->id];
                copy_of[c] = j;
                c->cold = b->cold, c->hint_cold = b->hint_cold, c->in_handler = b->in_handler;
                if (b->count) c->count = max<u64>(to_count(f64(b->count) * part[j]), 1);
                for (Block* s : b->succs) {
                    if (inside(s)) continue;
                    usize k = pred_index(s, b);
                    s->preds.push_back(c);
                    for (Inst* i : s->phis()) add_operand(i, vmaps[j].get(i->ops[k]));
                }
            }
        }
        for (Block* b : body)
            if (b->count) b->count = max<u64>(to_count(f64(b->count) * part[0]), 1);
        Vec<Pair<Pair<Inst*, Block*>, Inst*>> phis;
        for (const LiveOut& u : uses) {
            Inst* v = u.user->ops[u.slot];
            Inst* phi = nullptr;
            for (auto& [key, p] : phis)
                if (key.first == v && key.second == u.exit) {
                    phi = p;
                    break;
                }
            if (!phi) {
                phi = f.new_inst(Op::Phi, v->ty);
                for (Block* p : u.exit->preds) phi->ops.push_back(inside(p) ? v : vmaps[copy_of.at(p)].get(v));
                u.exit->insert_at(0, phi);
                phis.push_back({{v, u.exit}, phi});
            }
            set_operand(u.user, u.slot, phi);
        }
        Vec<Pair<Inst*, Inst*>> memo;
        Inst* c = materialize(cond, pre, memo);
        Inst* br = pre->terminator();
        set_form(br, term->op, {c});
        if (term->op == Op::Switch) set_imm(br, term->imm);
        pre->succs = {h};
        for (usize j = 1; j < n; ++j) pre->succs.push_back(bmaps[j][h->id]);
        for (u32 j = u32(n); j-- > 0;) {
            Inst* k = IRBuilder(f).entry_const(cond->ty, term->op == Op::Switch ? switch_value(f, term, j) : j == 0);
            for (Block* b : body) {
                Inst* t = b->terminator();
#if FTLC_CUDA
                const i64 d = decided(t, term, cond, j);
                if (d < 0) continue;
                Inst* v = term->op == Op::Switch || d == j ? k : IRBuilder(f).entry_const(t->ops[0]->ty, d == 0);
                set_operand(j ? bmaps[j][b->id]->terminator() : t, 0, v);
#else
                if (decided(t, term, cond, j) >= 0) set_operand(j ? bmaps[j][b->id]->terminator() : t, 0, k);
#endif
            }
        }
        for (Block* c : BlockList(pre->succs)) dedicated_preheader(f, c, pre);
        f.cfg_changed();
    }
#if FTLC_CUDA

#endif
};

bool defined_before(const Inst* v, int d, i32 at) {
    if (v->op == Op::Const) return true;
    if (d == 0 || !pure_op(v->op)) return v->block->rpo < at;
    return std::ranges::all_of(v->ops, [&](const Inst* o) { return defined_before(o, d - 1, at); });
}

}

#if FTLC_CUDA
#include "cuda/ir/peel.h"
bool unswitch_loops(Function& f, usize scale) {
    Unswitcher u(f, scale);
#else
bool unswitch_loops(Function& f) {
    Unswitcher u(f);
#endif
    find_candidates(f, u.loops, u.cands);
    bool changed = false;
    for (int n = 0; n < max_unswitches && u.once(); ++n) {
        changed = true;
        fold_constant_branches(f);
        if (n + 1 < max_unswitches) find_candidates(f, u.loops, u.cands);
    }
    if (changed) {
        for (int k = 0; k < 3 && simplify_cfg(f); ++k) {
        }
        compute_rpo(f);
    }
    return changed;
}

}
