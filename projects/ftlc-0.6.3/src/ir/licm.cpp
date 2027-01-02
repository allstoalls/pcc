// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"

namespace Ftl::IR {

static void reassociate_for_licm(Function& f, const Vec<Block*>& body, Vec<u8>& inside, Vec<u32>& uses,
                                 Vec<Inst*>& touched) {
    auto in = [&](const Inst* v) { return usize(v->id) < inside.size() && inside[v->id]; };
    auto mark = [&](Inst* n) {
        if (inside.size() <= usize(n->id)) inside.resize(usize(n->id) + 64, 0);
        if (uses.size() <= usize(n->id)) uses.resize(usize(n->id) + 64, 0);
        inside[n->id] = 1;
    };
    Ty ty = Ty::I64;
    auto split = [&](Inst* a, Inst** inv, Inst** var, Block* x, usize& at) {
        if ((a->op != Op::Add && a->op != Op::Sub) || a->ty != ty || !in(a) || uses[a->id] != 1) return false;
        if (a->op == Op::Sub) {
            if (!in(a->ops[0]) || in(a->ops[1])) return false;
            Inst* n = IRBuilder(f).at(x, at).make(Op::Neg, ty, {a->ops[1]});
            mark(n);
            inside[n->id] = 0;
            uses[n->id] = 1;
            *inv = n;
            *var = a->ops[0];
            return true;
        }
        for (int s = 0; s < 2; ++s)
            if (!in(a->ops[s]) && in(a->ops[1 - s])) {
                *inv = a->ops[s];
                *var = a->ops[1 - s];
                return true;
            }
        return false;
    };
    auto offset = [&](const Inst* a) { return a->op == Op::Add && in(a) && a->ops[1]->is_const(); };
    auto base = [&](const Inst* p) {
        return !in(p) && !p->is_const() && p->op != Op::GlobalAddr && p->op != Op::StrAddr;
    };
    Vec<const Inst*> bases;
    bool scanned = false;
    auto plus_const = [&](const Inst* p, const Inst* a) {
        if (!target_has_base_index_disp || ty != Ty::I64 || !base(p) || !offset(a)) return false;
        for (usize n = scanned ? body.size() : 0; n < body.size(); ++n)
            for (const Inst* i : body[n]->insts)
                for (int s = 0; i->op == Op::Add && i->ty == Ty::I64 && s < 2; ++s)
                    if (base(i->ops[s]) && offset(i->ops[1 - s])) bases.push_back(i->ops[s]);
        scanned = true;
        return std::ranges::count(bases, p) > 1;
    };
    for (Block* x : body)
        for (usize k = 0; k < x->insts.size(); ++k) {
            Inst* i = x->insts[k];
            if (!(i->ty == Ty::I64 || (i->ty == Ty::I32 && i->op == Op::Add)) || !in(i) || !uses[i->id]) continue;
            ty = i->ty;
            auto before = [&](Op op, Inst* a, Inst* b) {
                auto ua = u64(a->is_const() ? a->imm : 0), ub = u64(b->imm);
                if (a->is_const() && b->is_const())
                    return IRBuilder(f).at(x, k).entry_const(ty, i64(op == Op::Shl ? ua << (ub & 63) : ua + ub));
                Inst* n = IRBuilder(f).at(x, k).make(op, ty, {a, b});
                mark(n);
                inside[n->id] = in(a) || in(b);
                uses[n->id] = 1;
                touched.push_back(n);
                return n;
            };
            Inst* inv;
            Inst* var;
            if (i->op == Op::Shl && i->ops[1]->is_const() && split(i->ops[0], &inv, &var, x, k)) {
                Inst* c = i->ops[1];
                uses[i->ops[0]->id] = 0;
                i->set_op(Op::Add);
                set_operands(i, {before(Op::Shl, inv, c), before(Op::Shl, var, c)});
                touched.push_back(i);
                continue;
            }
            if (i->op == Op::Add)
                for (int s = 0; s < 2; ++s)
                    if (!in(i->ops[s]) && !plus_const(i->ops[s], i->ops[1 - s])
#if FTLC_CUDA
                        && !mixes_spaces(i->ops[s], i->ops[1 - s]) && split(i->ops[1 - s], &inv, &var, x, k)) {
                        if (machine.int_offsets && ty == Ty::I32 && (inv->is_const() || i->ops[s]->is_const()) && i->nsw
                            && i->ops[1 - s]->nsw)
                            break;
#else
                        && split(i->ops[1 - s], &inv, &var, x, k)) {
#endif
                        Inst* p = i->ops[s];
#if FTLC_CUDA
                        const Inst* o = i->ops[1 - s];
                        const bool exact = ty == Ty::I32 && (i->nsw || i->whole) && o->op == Op::Add
                            && (o->nsw || o->whole || o->step);
                        uses[o->id] = 0;
#else
                        uses[i->ops[1 - s]->id] = 0;
#endif
                        Inst* pi = before(Op::Add, p, inv);
#if FTLC_CUDA
                        if (!pi->is_const()) pi->step = exact;
#endif
                        if (!pi->is_const()) pi->int_addr = i->int_addr;
                        set_operands(i, {pi, var});
#if FTLC_CUDA
                        i->drop_ub_flags(), i->whole = exact;
#else
                        i->drop_ub_flags();
#endif
                        touched.push_back(i);
                        break;
                    }
        }
}

static bool dereferenceable_at(
    const Function& f, const Inst* a, i64 w, Block* pre, bool allow_ref_params, bool allow_below, Vec<Block*>& stack,
    Vec<Block*>& seen, int depth = 0
) {
    auto [root, off] = base_offset(a, false, 1);
    auto same = [&](const Inst* i) {
        const Inst* x = i->ops[0];
        if (x == a) return ty_size(i->mem) >= w;
        auto [r, o] = base_offset(x, false, 1);
        if (r != root) return false;
        if (within(off, w, o, ty_size(i->mem))) return true;
        return allow_below && (root->op == Op::Load || root->op == Op::Arg) && off >= 0 && !is_vec_ty(i->mem)
            && o > off && w - ty_size(i->mem) <= o - off;
    };
    int grows = 0;
    bool ref_obj = root->op == Op::Arg && usize(root->imm) < f.deref_params.size()
        && within(off, w, 0, f.deref_params[root->imm]);
    bool in_ref = allow_ref_params && ref_obj, past_growth = false;
    auto vec_call = [](const Inst* c) {
        return c->callee && (c->callee->vec_alloc || (c->callee->is_runtime && c->callee->name == "__ftl_vec_free"));
    };
    auto own_growth = [&](const Inst* i) {
        if (!ref_obj || !vec_call(i) || i->ops.empty()) return false;
        const Inst* h = i->ops[0];
        if (h->op != Op::Alloca && !(h->op == Op::Arg && h->imm == 0 && f.sret_size)) return false;
        auto constant = [](const Inst* v) {
            return v->is_const() || v->op == Op::FConst || v->op == Op::VConst
                || (v->op == Op::Splat && v->ops[0]->is_const());
        };
        const Inst* parts[16] = {h};
        i64 at[16] = {0};
        usize n = 1;
        for (const Inst* u : insts_of(f))
            for (usize k = 0; k < u->ops.size(); ++k) {
                const Inst* const* p = std::find(parts, parts + n, u->ops[k]);
                if (p == parts + n) continue;
                i64 o = at[p - parts];
                if (u->op == Op::Add && k == 0 && u->ops[1]->is_const()) {
                    if (n == 16) return false;
                    at[n] = o + u->ops[1]->imm, parts[n++] = u;
                } else if (!(u->op == Op::Load
                             || (u->op == Op::Store && k == 0 && (constant(u->ops[1]) || o >= 8))
                             || (u->op == Op::Call && k == 0 && vec_call(u)))) {
                    return false;
                }
            }
        return true;
    };
    auto barrier = [&](const Inst* i) {
        if (i->op == Op::Syscall) return true;
        if (i->op != Op::Call || pure_call(i)) return false;
        const Function* g = i->callee;
        if (g && g->is_runtime && !g->user_body && (g->name == "memset" || g->name == "memcpy" || g->name == "memmove"))
            return false;
        if (own_growth(i)) {
            past_growth = true;
            return grows > 0;
        }
        if (grows_call(i)) return ++grows > 1 || past_growth;
        return true;
    };
    Block* b = pre;
    usize end = b->insts.size() - 1;
    for (int steps = 0; steps < 8; ++steps) {
        for (usize k = end; k-- > 0;) {
            const Inst* i = b->insts[k];
            if ((i->op == Op::Load || i->op == Op::Store) && same(i) && (!past_growth || ref_obj)) return true;
            if (barrier(i)) return false;
        }
        if (a->op == Op::Phi && a->block == b && depth < 2 && !grows && !past_growth && b->preds.size() <= 4
            && b->preds.size() == a->ops.size()) {
            for (usize k = 0; k < b->preds.size(); ++k)
                if (b->preds[k] == b
                    || !dereferenceable_at(f, a->ops[k], w, b->preds[k], allow_ref_params, allow_below, stack, seen,
                                           depth + 1))
                    return false;
            return true;
        }
        if (in_ref && b->preds.empty()) return true;
        Block* d = b->preds.size() == 1 ? b->preds[0] : b->idom;
        if (!d || d == b) return false;
        if (b->preds.size() > 1) {
            stack.assign(b->preds.begin(), b->preds.end());
            seen.clear();
            while (!stack.empty()) {
                Block* x = take_back(stack);
                if (x == d || contains(seen, x)) continue;
                if (seen.size() >= 16) return false;
                seen.push_back(x);
                for (const Inst* i : x->insts)
                    if (barrier(i)) return false;
                for (Block* p : x->preds) stack.push_back(p);
            }
        }
        b = d;
        end = b->insts.size() - 1;
    }
    return false;
}

static bool in_object(const Module& m, const Inst* load) {
    auto [root, off] = base_offset(load->ops[0], false);
    i64 size = root->op == Op::Alloca ? root->imm
        : root->op == Op::GlobalAddr && root->imm >= 0 && usize(root->imm) < m.globals.size()
        ? m.globals[root->imm].size
        : 0;
    return within(off, ty_size(load->mem), 0, size);
}

static bool may_write_memory(const Inst* i) {
    return i->op == Op::Store || i->op == Op::MemCopy || i->op == Op::Syscall
        || (i->op == Op::Call && !pure_call(i) && !readonly_call(i)) || (i->op == Op::VMem && !is_prefetch(i));
}

static bool hoist_into_guard(Block* pre) {
    if (pre->preds.size() != 1) return false;
    Block* d = pre->preds[0];
    if (d->succs.size() != 2 || d->succs[0] == d->succs[1]) return false;
    Block* other = d->succs[0] == pre ? d->succs[1] : d->succs[0];
    if (other == d) return false;
    Inst* firsts[16];
    usize n = 0;
    for (Inst* i : other->insts) {
        if (i->op == Op::Phi) continue;
        if (may_write_memory(i) || is_terminator(i->op) || n == 16) break;
        if (i->op == Op::Load) firsts[n++] = i;
    }
    if (!n) return false;
    bool moved = false;
    const auto& v = pre->insts;
    for (usize k = 0; k + 1 < v.size();) {
        Inst* l = v[k];
        if (may_write_memory(l)) break;
        if (l->op != Op::Load) {
            ++k;
            continue;
        }
        BaseOffset<const Inst> at = base_offset(static_cast<const Inst*>(l->ops[0]), false, 1);
        const Inst* root = at.base;
        bool read = false;
        for (usize j = 0; j < n && !read; ++j) {
            const Inst* o = firsts[j];
            BaseOffset<const Inst> oat = base_offset(static_cast<const Inst*>(o->ops[0]), false, 1);
            read = o->mem == l->mem && o->ty == l->ty && o->mem_signed == l->mem_signed && oat.base == root
                && oat.off == at.off;
        }
        Inst* a = l->ops[0];
        if (!read || (a->block == pre && (a == root || root->block == pre))) {
            ++k;
            continue;
        }
        for (Inst* x : {a, l}) {
            if (x->block != pre) continue;
            pre->erase_at(pre->index_of(x));
            d->insert_before_terminator(x);
        }
        moved = true;
        k = 0;
    }
    return moved;
}

static bool reads_unwritten(const AliasInfo& ai, const MemoryWrites& w, const Inst* call) {
    if (w.unknown || w.typed_unknown || w.root_writes) return false;
    for (usize c = 1; c < w.written.size(); ++c) {
        if (!w.written[c]) continue;
        if (ai.escapes(i32(c))) return false;
        for (const Inst* o : call->ops)
            if (ai.class_of(o) == i32(c)) return false;
    }
    return true;
}

static bool reuse_guard_call(Function& f, Block* pre, Inst* i) {
    Inst* same = nullptr;
    for (Block* b = pre; b && !same;) {
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* x = b->insts[k];
            if (x->op == Op::Call && x->callee == i->callee && x->ops == i->ops && x->ty == i->ty) {
                same = x;
                break;
            }
            if (may_write_memory(x)) return false;
        }
        b = b == pre && pre->preds.size() == 1 && pre->preds[0] != pre ? pre->preds[0] : nullptr;
    }
    if (!same) return false;
    for (Inst* x : insts_of(f))
        replace_operand(x, i, same);
    kill(i);
    return true;
}

static bool hoistable_call(const Inst* i, bool calls_only) {
    return pure_call(i) || (readonly_call(i) && (!calls_only || i->callee->loops));
}

static bool matched_elsewhere(Function& f, const Vec<Inst*>& moved) {
    number_dominators(f);
    Scratch<Vec<u8>> mark;
    mark.assign(usize(f.next_id), 0);
    auto object = [](const Inst* a) { return base_offset(a, false).base; };
    auto keyless = [](const Inst* i) {
        return std::ranges::all_of(i->ops, [](const Inst* o) { return o->is_const(); });
    };
    auto key = [](const Inst* i) {
        u64 k = u64(i->op);
        for (const Inst* o : i->ops) k += (o->is_const() ? ~u64(o->imm) : u64(o->id)) * 0x9E3779B97F4A7C15ull;
        return k;
    };
    Vec<Pair<u64, const Inst*>> keyed;
    bool any_keyless = false;
    for (const Inst* i : moved) {
        keyed.push_back({key(i), i});
        for (const Inst* o : i->ops) mark[o->id] |= 1;
        any_keyless |= keyless(i);
        if (i->op == Op::Load) mark[object(i->ops[0])->id] |= 2;
    }
    auto in_scope = [](const Inst* a, const Inst* b) {
        return a != b && (a->block->dom_holds(b->block) || b->block->dom_holds(a->block));
    };
    auto same = [&](const Inst* a, const Inst* b) {
        if (a->op != b->op || a->ty != b->ty || a->imm != b->imm || a->ops.size() != b->ops.size()) return false;
        return (equal(a->ops, b->ops, same_value)
                || (a->ops.size() == 2 && is_commutative(a->op) && same_value(a->ops[0], b->ops[1])
                    && same_value(a->ops[1], b->ops[0])))
            && in_scope(a, b);
    };
    std::ranges::sort(keyed, {}, &Pair<u64, const Inst*>::first);
    for (const Inst* x : insts_of(f)) {
        bool cand = !x->is_const() && any_keyless && keyless(x);
        for (usize k = 0; k < x->ops.size(); ++k) {
            const Inst* o = x->ops[k];
            cand |= mark[o->id] & 1 && !o->is_const();
            bool addr = (k == 0 && (x->op == Op::Load || x->op == Op::Store)) || x->op == Op::MemCopy;
            const Inst* ob = addr && k < 2 ? object(o) : nullptr;
            if (ob && mark[ob->id] & 2)
                for (const Inst* i : moved)
                    if (i->op == Op::Load && object(i->ops[0]) == ob && in_scope(i, x)) return true;
        }
        if (cand)
            for (auto [_, i] : std::ranges::equal_range(keyed, key(x), {}, &Pair<u64, const Inst*>::first))
                if (same(i, x)) return true;
    }
    return false;
}

bool hoist_loop_invariants(const Module& m, Function& f, bool calls_only, bool* renumber) {
    compute_rpo(f);
    compute_dominators(f);
    if (!any_single_entry_loop(f)) return false;
    Scratch<Vec<u8>> block_in_loop, inst_in_loop;
    Vec<Block*> latches, outside;
    auto pure_call_loop = [&](Block* h, Vec<Block*>& body) {
        loop_entries(h, latches, outside);
        if (latches.empty() || outside.size() != 1) return false;
        block_in_loop.resize(f.blocks.size() + 1, 0);
        loop_body(h, latches, body, block_in_loop);
        bool any = false;
        for (usize bi = 0; bi < body.size() && !any; ++bi)
            for (const Inst* i : body[bi]->insts)
                if (hoistable_call(i, true) && none_of(i->ops, [&](const Inst* o) {
                        return o->block && block_in_loop[o->block->id];
                    })) {
                    any = true;
                    break;
                }
        for (Block* x : body) block_in_loop[x->id] = 0;
        return any;
    };
    if (calls_only) {
        Vec<Block*> body;
        bool any = false;
        for (usize hi = 0; hi < f.blocks.size() && !any; ++hi) any = pure_call_loop(f.blocks[hi], body);
        if (!any) return false;
    }
    AliasInfo ai(m, f);
    bool big = function_size(f) > 1000;
    Scratch<Vec<u32>> uses;
    if (calls_only) uses.assign(usize(f.next_id) + 64, 0);
    else count_operand_uses(f, uses, 64);
    bool changed = false;
    Vec<Block*> new_preheaders;
    bool order_updated = false;
    usize nb = f.blocks.size();
    bool new_blocks = false;
    Vec<Block*> body, exiting, walk_stack, walk_seen;
    Vec<u8> stops;
    Vec<Inst*> moved;
    bool rewritten = false;
    for (usize hi = 0; hi < nb; ++hi) {
        Block* h = f.blocks[hi];
        loop_entries(h, latches, outside);
        if (latches.empty() || outside.size() != 1) continue;
        if (calls_only && !pure_call_loop(h, body)) continue;
        Block* pre = dedicated_preheader(f, h, outside[0]);
        if (pre != outside[0]) new_preheaders.push_back(pre), new_blocks = true;
        block_in_loop.resize(f.blocks.size() + 1, 0);
        loop_body(h, latches, body, block_in_loop);
        sort(body, [](Block* a, Block* b) { return a->rpo < b->rpo; });
        inst_in_loop.resize(usize(f.next_id) + 1, 0);
        MemoryWrites writes(ai);
        exiting.clear();
        for (Block* x : body)
            for (Block* sx : x->succs)
                if (sx->id >= i32(block_in_loop.size()) || !block_in_loop[sx->id]) {
                    exiting.push_back(x);
                    break;
                }
        for (Block* x : body)
            for (Inst* i : x->insts) {
                inst_in_loop[i->id] = 1;
                writes.add(ai, i);
            }
        int loop_calls = -1;
        auto has_calls = [&] {
            if (loop_calls < 0) {
                loop_calls = 0;
                for (Block* y : body)
                    for (Inst* c : y->insts) loop_calls |= c->op == Op::Call || c->op == Op::Syscall;
            }
            return loop_calls != 0;
        };
        stops.clear();
        auto hoist_all = [&] {
            bool any = false;
            for (Block* x : body) {
                const auto& v = x->insts;
                int entry = -1;
                bool call_before = false;
                auto on_entry = [&] {
                    if (entry < 0) entry = runs_on_entry(x, h, body, latches, exiting, stops);
                    return entry && !call_before;
                };
                for (usize k = 0; k < v.size();) {
                    Inst* i = v[k];
                    bool stops_here = may_not_return(i);
                    bool inv = none_of(i->ops, [&](const Inst* o) {
                        return usize(o->id) < inst_in_loop.size() && inst_in_loop[o->id];
                    });
                    if (!inv) {
                        call_before |= stops_here;
                        ++k;
                        continue;
                    }
                    bool ok = !calls_only
                        && ((is_pure(i->op) && i->op != Op::Const && i->op != Op::FConst)
                            || (is_div(i->op) && !div_may_trap(i)));
                    if (ok && rounds_by_mode(i)) ok = !has_calls();
                    if (ok && rounding_math && raises_fp_flag(i)) ok = on_entry();
                    if (!calls_only && i->op == Op::Load && !writes.clobbers_load(ai, i)
#if FTLC_CUDA
                        && ((in_object(m, i)
                             && (dominates_all(x, exiting)
                                 || (!x->cold && base_offset(i->ops[0], false).base->op == Op::Alloca)))
                            || on_entry()
#else
                        && ((dominates_all(x, exiting) && in_object(m, i)) || on_entry()
#endif
                            || dereferenceable_at(f, i->ops[0], ty_size(i->mem), pre, body.size() <= 8 && !x->cold,
                                                  !x->cold && !big && !has_calls(), walk_stack, walk_seen)))
                        ok = true;
#if FTLC_CUDA
                    if (hoistable_call(i, calls_only) && (on_entry() || (i->callee->ptx && machine.never_traps && !x->cold))
#else
                    if (hoistable_call(i, calls_only) && on_entry()
#endif
                        && ((pure_call(i) && (i->callee->attrs & FnAttr::Const)) || reads_unwritten(ai, writes, i)))
                        ok = true;
                    if (!calls_only && !ok && is_div(i->op) && on_entry()) ok = true;
                    if (ok && needs_cpu_check(i, m, f)) ok = on_entry();
                    call_before |= stops_here;
                    if (!ok) {
                        ++k;
                        continue;
                    }
                    x->erase_at(k);
                    changed = any = true;
                    if (i->op == Op::Call && reuse_guard_call(f, pre, i)) {
                        rewritten = true;
                        inst_in_loop[i->id] = 0;
                        continue;
                    }
#if FTLC_CUDA
                    if ((i->nsw || i->inbounds) && !on_entry()) i->leave_branch(machine.never_traps);
#else
                    if ((i->nsw || i->inbounds) && !on_entry()) i->drop_ub_flags();
#endif
                    pre->insert_before_terminator(i);
                    moved.push_back(i);
                    inst_in_loop[i->id] = 0;
                }
            }
            return any;
        };
        bool hoisted = hoist_all();
        if (!calls_only) {
            usize rewrites = moved.size();
            reassociate_for_licm(f, body, inst_in_loop, uses, moved);
            changed |= moved.size() != rewrites;
            if (hoisted || moved.size() != rewrites) hoist_all();
            else if (verify_memos() && hoist_all()) [[unlikely]]
                fatal("internal: hoist_loop_invariants: a second walk of an unchanged loop hoisted");
            if (pre != outside[0] && hoist_into_guard(pre)) changed = rewritten = true;
        }
        for (Block* x : body) {
            block_in_loop[x->id] = 0;
            for (Inst* i : x->insts) inst_in_loop[i->id] = 0;
        }
        if (changed && !new_preheaders.empty()) {
            usize old = f.blocks.size() - new_preheaders.size();
            sort(new_preheaders,
                      [](const Block* a, const Block* b) { return a->succs[0]->id < b->succs[0]->id; });
            usize w = f.blocks.size(), r = old;
            for (usize j = new_preheaders.size(); j-- > 0;) {
                Block* ph = new_preheaders[j];
                usize at = usize(ph->succs[0]->id);
                while (r > at) f.blocks[--w] = f.blocks[--r];
                f.blocks[w]->idom = ph;
                f.blocks[--w] = ph;
            }
            for (usize k = w; k < f.blocks.size(); ++k) {
                f.blocks[k]->id = i32(k);
                f.blocks[k]->rpo = i32(k);
            }
            new_preheaders.clear();
            order_updated = true;
            nb = f.blocks.size();
        }
    }
    if (order_updated) {
        compute_dominators(f);
        f.rpo_epoch = f.cfg_epoch;
    }
    if (renumber) *renumber |= changed && (rewritten || matched_elsewhere(f, moved));
    return changed || (calls_only && new_blocks);
}

}
