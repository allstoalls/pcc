// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

using LpAddr = BaseOffset<Inst>;
u32 lp_width(Ty t) { return is_vec_ty(t) ? 0 : ty_size(t); }
#if FTLC_CUDA
Ty lp_value_ty(Ty mem) { return !machine.tuned_for_cpus ? mem : mem == Ty::I8 || mem == Ty::I16 ? Ty::I32 : mem; }
#else
Ty lp_value_ty(Ty mem) { return mem == Ty::I8 || mem == Ty::I16 ? Ty::I32 : mem; }
#endif

struct LpCand {
    Inst* addr;
    LpAddr at;
    Ty ty;
    u8 tbaa;
    bool ok = true;
    Vec<Inst*> loads{};
};

static AddrForm carried_form(Inst* a) {
    AddrForm fa = address_form(a);
    i64 o = 0;
#if FTLC_CUDA
    if (Inst* s = fa.base; machine.tuned_for_cpus && !fa.idx && s->op == Op::Add && s->ty == Ty::I64)
#else
    if (Inst* s = fa.base; !fa.idx && s->op == Op::Add && s->ty == Ty::I64)
#endif
        for (int k = 1; k >= 0 && !fa.idx; --k)
            if (s->ops[k]->op == Op::Phi || s->ops[k]->op == Op::ZExt) {
                auto [p, po] = base_offset(s->ops[1 - k]);
                fa = {p, s->ops[k], 1, fa.off + po};
            }
#if FTLC_CUDA
    bool narrow = machine.tuned_for_cpus && fa.idx && fa.idx->op == Op::ZExt && fa.idx->ops[0]->ty == Ty::I32 && !fa.off;
#else
    bool narrow = fa.idx && fa.idx->op == Op::ZExt && fa.idx->ops[0]->ty == Ty::I32 && !fa.off;
#endif
    if (narrow) fa.idx = fa.idx->ops[0];
    if (fa.idx && fa.idx->op == Op::Add && fa.idx->ops[1]->is_const() && (narrow || fa.idx->ty == Ty::I64)
        && !__builtin_mul_overflow(fa.scale, fa.idx->ops[1]->imm, &o) && !__builtin_add_overflow(fa.off, o, &o))
        fa.off = o, fa.idx = fa.idx->ops[0];
    return fa;
}

static i64 back_edge_step(const Block* h, const Inst* iv) {
    i64 step = 0;
    for (usize k = 0; k < h->preds.size(); ++k) {
        if (!is_back_edge(h, h->preds[k])) continue;
        const Inst* n = iv->ops[k];
        i64 c = n->op == Op::Add && n->ops[0] == iv && n->ops[1]->is_const() ? n->ops[1]->imm : 0;
        if (!c || (step && c != step)) return 0;
        step = c;
    }
    return step;
}

Inst* carried_phi(Function& f, Block* h, Block* pre, Inst* iv, const AddrForm& at, i64 off, Ty ty, u8 tbaa,
                  auto inside, auto carried) {
    IRBuilder b = IRBuilder(f).before_terminator(pre);
    Inst* start = iv->ops[pred_index(h, pre)];
    if (iv->ty == Ty::I32) {
        start = b.make(Op::ZExt, Ty::I64, {b.make(Op::Add, Ty::I32, {start, b.constant(Ty::I32, i32(off / at.scale))})});
        off = 0;
    }
    Inst* scaled = b.make(Op::Mul, Ty::I64, {start, b.constant(Ty::I64, at.scale)});
    Inst* first = b.load(lp_value_ty(ty), ty, b.offset(b.make(Op::Add, Ty::I64, {at.base, scaled}), off));
    first->tbaa = tbaa;
    touch(first);
    Inst* phi = IRBuilder(f).at_index(h, 0).make(Op::Phi, lp_value_ty(ty));
    for (Block* p : h->preds) add_operand(phi, inside(p) ? carried(p) : first);
    return phi;
}

void replace_later(const Function& f, const Vec<Block*>& body, Vec<Inst*>& repl, const Vec<Inst*>& from, Inst* to) {
    if (repl.size() < usize(f.next_id)) repl.resize(usize(f.next_id) + 64, nullptr);
    for (Inst* l : from) repl[l->id] = to, kill(l);
    auto replaced = [&](const Inst* i) { return contains(from, i); };
    for (Block* x : body) {
        x->erase_if(replaced);
        for (Inst* i : x->insts) map_operands(i, [&](Inst* o) { return replaced(o) ? to : o; });
    }
}

template <class Inside, class Outside>
bool forward_carried_store(Function& f, Block* h, Block* pre, const Vec<Block*>& latches, const Vec<Block*>& body,
                           Vec<Inst*>& repl, Inside inside, Outside outside_def) {
    Inst* iv = nullptr;
    i64 step = 0;
    AddrForm at{};
    Ty ty = Ty::None;
    bool ok = true;
    for (Block* x : body)
        for (Inst* i : x->insts) {
            if (writes_unknown_memory(i)) ok = false;
            if (i->op != Op::Store || !ok) continue;
            AddrForm fa = carried_form(i->ops[0]);
#if FTLC_CUDA
            if (!iv && fa.idx && fa.idx->op == Op::Phi && fa.idx->block == h
                && (fa.idx->ty == Ty::I64 || machine.tuned_for_cpus) && outside_def(fa.base) && lp_width(i->mem)
                && i->ops[1]->ty == lp_value_ty(i->mem)) {
#else
            if (!iv && fa.idx && fa.idx->op == Op::Phi && fa.idx->block == h && outside_def(fa.base) && lp_width(i->mem) && i->ops[1]->ty == lp_value_ty(i->mem)) {
#endif
                iv = fa.idx, at = fa, ty = i->mem;
                step = back_edge_step(h, iv);
                if (!step) ok = false;
            }
        }
    if (!ok || !iv) return false;
    i64 dist = 0;
    u32 w = lp_width(ty);
    const Ty vty = lp_value_ty(ty);
    if (__builtin_mul_overflow(at.scale, step, &dist) || dist <= -64 || std::abs(dist) < i64(w) || dist >= 64)
        return false;
    auto same = [&](const AddrForm& fa) {
        return fa.base == at.base && fa.idx == iv && fa.scale == at.scale && fa.off == at.off;
    };
    Vec<Inst*> stores, loads;
    for (Block* x : body)
        for (Inst* i : x->insts)
            if (i->op == Op::Store) {
                if (same(carried_form(i->ops[0]))) {
                    ok = ok && i->mem == ty && i->ops[1]->ty == vty;
                    stores.push_back(i);
                }
            } else if (i->op == Op::Load && i->ty == vty && i->mem == ty) {
                AddrForm fa = carried_form(i->ops[0]);
                if (fa.base == at.base && fa.idx == iv && fa.scale == at.scale && fa.off == at.off - dist)
                    loads.push_back(i);
            }
    if (!ok || loads.empty()) return false;
    Vec<u8> stops;
    Vec<Block*> exiting = exiting_blocks(body, inside);
    if (none_of(loads, [&](const Inst* l) { return runs_first(l, h, body, latches, exiting, stops); }))
        return false;
    for (Block* x : body)
        for (Inst* i : x->insts)
            if (i->op == Op::Store && !contains(stores, i)) {
                for (Inst* s : stores) ok = ok && tbaa_disjoint(i, s);
                for (Inst* l : loads) ok = ok && tbaa_disjoint(i, l);
            }
    Inst* differ = pre->insts.back();
    UnorderedMap<Block*, Inst*> out;
    auto walk = [&](bool make) {
        out.clear();
        for (Block* x : body) {
            Inst* v = nullptr;
            if (x != h) {
                v = out[x->preds[0]];
                bool all = v != nullptr;
                for (Block* p : x->preds) all = all && out[p], v = out[p] == v ? v : differ;
                if (!all) v = nullptr;
                if (v == differ && make) {
                    v = IRBuilder(f).at_index(x, 0).make(Op::Phi, vty);
                    for (Block* p : x->preds) add_operand(v, out[p]);
                }
            }
            for (Inst* i : x->insts)
                if (i->op == Op::Store && contains(stores, i)) v = i->ops[1];
            out[x] = v;
            for (Block* s : x->succs) ok = ok && (inside(s) || v);
        }
        for (Block* l : latches) ok = ok && out[l];
    };
    walk(false);
    if (!ok) return false;
    walk(true);
    Inst* phi = carried_phi(f, h, pre, iv, at, at.off - dist, ty, loads[0]->tbaa, inside,
                            [&](Block* p) { return out[p]; });
    if (vty != ty) {
        for (Inst* l : loads) {
            l->set_op(ty == Ty::I8 ? l->mem_signed ? Op::SExt8 : Op::ZExt8 : l->mem_signed ? Op::SExt16 : Op::ZExt16);
            set_operands(l, {phi});
            l->mem = Ty::None, l->mem_signed = false, touch(l);
        }
        return true;
    }
    replace_later(f, body, repl, loads, phi);
    return true;
}

template <class Inside, class Outside>
bool reuse_carried_loads(Function& f, Block* h, Block* pre, const Vec<Block*>& latches, const Vec<Block*>& body,
                         Vec<Inst*>& repl, Inside inside, Outside outside_def) {
    Vec<Inst*> loads, stores;
    for (Block* x : body)
        for (Inst* i : x->insts) {
            if (writes_unknown_memory(i)) return false;
            if (i->op == Op::Store) stores.push_back(i);
            if (i->op == Op::Load && i->ty == i->mem && lp_width(i->ty)) loads.push_back(i);
        }
    if (loads.size() < 2) return false;
    auto carried_of = [&](const Inst* phi) {
        Inst* v = nullptr;
        for (usize k = 0; k < h->preds.size(); ++k) {
            if (!is_back_edge(h, h->preds[k])) continue;
            if (v && phi->ops[k] != v) return static_cast<Inst*>(nullptr);
            v = phi->ops[k];
        }
        return v;
    };
    auto header_phi = [&](const Inst* v) { return v && v->op == Op::Phi && v->block == h && v->ty == Ty::I64; };
    Vec<u8> stops;
    Vec<Block*> exiting = exiting_blocks(body, inside);
    bool changed = false;
    usize reused = 0;
    for (Inst* l2 : loads) {
        if (l2->dead || reused >= 6) continue;
        AddrForm f2 = carried_form(l2->ops[0]);
        if (!header_phi(f2.idx) || !f2.base || !outside_def(f2.base) || !f2.scale) continue;
        if (!runs_first(l2, h, body, latches, exiting, stops)) continue;
        Inst* x2 = f2.idx;
        Inst* prev = carried_of(x2);
        i64 step = back_edge_step(h, x2);
        Inst* l1 = nullptr;
        for (Inst* c : loads) {
            if (c == l2 || c->dead || c->ty != l2->ty || c->mem != l2->mem) continue;
            AddrForm f1 = carried_form(c->ops[0]);
            if (f1.base != f2.base || f1.scale != f2.scale) continue;
            bool shifted = header_phi(prev) && f1.idx == prev && f1.off == f2.off;
            i64 ahead_off = 0;
            bool ahead = step && f1.idx == x2 && !__builtin_mul_overflow(f2.scale, step, &ahead_off)
                && !__builtin_add_overflow(f2.off, ahead_off, &ahead_off) && f1.off == ahead_off;
            if ((shifted || ahead) && dominates_all(c->block, latches)) {
                l1 = c;
                break;
            }
        }
        if (!l1) continue;
        bool ok = true;
        for (Inst* s : stores) ok = ok && tbaa_disjoint(s, l1) && tbaa_disjoint(s, l2);
        if (!ok) continue;
        Inst* phi = carried_phi(f, h, pre, x2, f2, f2.off, l2->ty, l2->tbaa, inside, [&](Block*) { return l1; });
        replace_later(f, body, repl, {l2}, phi);
        ++reused;
        changed = true;
    }
    return changed;
}

}

bool promote_loop_loads(Function& f, bool reuse_only) {
    compute_rpo(f);
    compute_dominators(f);
    Scratch<Vec<u8>> in_loop;
    Scratch<Vec<Block*>> body, work;
    in_loop.assign(f.blocks.size(), 0);
    bool changed = false;
    Vec<Inst*> repl;
    usize nb = f.blocks.size();
    Vec<Block*> latches;
    Vec<u8> stops;
    Vec<Pair<Block*, Inst*>> new_phis;
    Vec<Pair<Inst*, Block*>> edge_loads;
    for (usize hi = 0; hi < nb; ++hi) {
        Block* h = f.blocks[hi];
        latches.clear();
        Block* pre = nullptr;
        usize outside = 0;
        for (Block* p : h->preds)
            if (is_back_edge(h, p)) latches.push_back(p);
            else pre = p, ++outside;
        if (latches.empty() || outside != 1 || pre->succs.size() != 1) continue;
        constexpr usize limit = 40, forward_limit = 160;
        for (Block* x : body) in_loop[x->id] = 0;
        body.assign(1, h);
        work.assign(latches.begin(), latches.end());
        in_loop[h->id] = 1;
        usize size = h->insts.size();
        while (!work.empty() && size <= forward_limit) {
            Block* x = take_back(work);
            if (in_loop[x->id]) continue;
            in_loop[x->id] = 1;
            body.push_back(x);
            size += x->insts.size();
            for (Block* p : x->preds) work.push_back(p);
        }
        auto inside = [&](const Block* b) { return in_loop[b->id] != 0; };
        auto outside_def = [&](const Inst* v) { return !v->block || !inside(v->block); };
        if (reuse_only) {
            if (size <= forward_limit) changed |= reuse_carried_loads(f, h, pre, latches, body, repl, inside, outside_def);
            continue;
        }
        if (size > forward_limit) continue;
        sort(body, [](Block* a, Block* b) { return a->rpo < b->rpo; });
        changed |= forward_carried_store(f, h, pre, latches, body, repl, inside, outside_def);
        if (size > limit) continue;
        Vec<Block*> exiting = exiting_blocks(body, inside);
        bool inner_loop = false;
        for (Block* x : body)
            for (Block* p : x->preds) inner_loop |= x != h && is_back_edge(x, p);
        Vec<LpCand> cands;
        bool any_store = false, any_clobber = false, hot_clobber = false;
        for (Block* x : body)
            for (Inst* i : x->insts) {
                if (i->op == Op::Store) any_store = true;
                if (writes_unknown_memory(i)) {
                    any_clobber = true;
                    bool rare = x->cold;
                    for (Inst* k : x->insts)
                        rare = rare || (k->op == Op::Call && ((k->callee->attrs & FnAttr::Cold) || k->callee->grows));
                    hot_clobber |= !rare;
                }
                if (i->op != Op::Load || i->ty != i->mem || !lp_width(i->ty)) continue;
                Inst* a = i->ops[0];
                LpAddr at = base_offset(a, false, 1);
                if (!outside_def(at.base)) continue;
                LpCand* c = nullptr;
                for (LpCand& k : cands)
                    if (k.at.base == at.base && k.at.off == at.off) c = &k;
                if (!c) {
                    cands.push_back({a, at, i->ty, i->tbaa});
                    c = &cands.back();
                }
                if (c->ty != i->ty) c->ok = false;
                if (c->tbaa != i->tbaa) c->tbaa = TbaaAny;
                if (outside_def(a)) c->addr = a;
                c->loads.push_back(i);
            }
        if (cands.empty() || (!any_store && !any_clobber) || hot_clobber || (any_clobber && inner_loop)) continue;
        for (Block* x : body)
            for (Inst* s : x->insts) {
                if (s->op != Op::Store) continue;
                LpAddr at = base_offset(s->ops[0], false, 1);
                u32 sw = lp_width(s->mem);
                for (LpCand& c : cands) {
                    if (!c.ok) continue;
                    u32 cw = lp_width(c.ty);
                    if (at.base == c.at.base && at.off == c.at.off) {
                        if (s->mem != c.ty || s->ops[1]->ty != c.ty) c.ok = false;
                        continue;
                    }
                    if (at.base == c.at.base && sw && (at.off + i64(sw) <= c.at.off
                                                      || c.at.off + i64(cw) <= at.off))
                        continue;
                    if (tbaa_disjoint_classes(s->tbaa, c.tbaa)) continue;
                    c.ok = false;
                }
            }
        stops.clear();
        for (LpCand& c : cands)
            c.ok = c.ok
                && any_of(c.loads, [&](const Inst* l) { return runs_first(l, h, body, latches, exiting, stops); });
        usize promoted = 0;
        for (LpCand& c : cands) {
            if (promoted >= 8) break;
            if (!c.ok) continue;
            ++promoted;
            changed = true;
            Inst* addr = c.addr;
            if (!outside_def(addr)) {
                Inst* k = c.addr->ops[1];
                if (k->is_const() && !outside_def(k)) k = IRBuilder(f).entry_const(Ty::I64, k->imm);
                addr = IRBuilder(f).before_terminator(pre).make(Op::Add, Ty::I64, {c.at.base, k});
            }
            auto make_load = [&](Block* b, usize pos) {
                Inst* l = IRBuilder(f).at_index(b, pos).load(c.ty, c.ty, addr);
                l->tbaa = c.tbaa;
                touch(l);
                return l;
            };
            Inst* init = make_load(pre, pre->insts.size() - 1);
            Vec<Pair<Block*, Inst*>> phis;
            UnorderedMap<Block*, Inst*> out;
            for (Block* b : body) {
                Inst* cur = nullptr;
                if (b == h || (b->preds.size() > 1 && std::ranges::all_of(b->preds, [&](Block* p) { return out[p]; }))) {
                    cur = IRBuilder(f).at_index(b, 0).make(Op::Phi, c.ty);
                    phis.push_back({b, cur});
                } else if (b->preds.size() == 1) {
                    cur = out[b->preds[0]];
                }
                for (usize k = 0; k < b->insts.size(); ++k) {
                    Inst* i = b->insts[k];
                    if (i->op == Op::Load && contains(c.loads, i)) {
                        if (!cur) {
                            cur = i;
                            continue;
                        }
                        if (repl.size() <= usize(i->id))
                            repl.resize(usize(f.next_id) + 64, nullptr);
                        repl[i->id] = cur;
                        kill(i);
                    } else if (i->op == Op::Store) {
                        LpAddr at = base_offset(i->ops[0], false, 1);
                        if (at.base == c.at.base && at.off == c.at.off) cur = i->ops[1];
                    } else if (writes_unknown_memory(i)) {
                        cur = nullptr;
                    }
                }
                out[b] = cur;
            }
            for (Block* l : latches)
                if (!out[l]) {
                    out[l] = make_load(l, l->insts.size() - 1);
                    if (l->succs.size() > 1) edge_loads.push_back({out[l], h});
                }
            for (auto& [b, phi] : phis)
                for (Block* p : b->preds) add_operand(phi, inside(p) ? out[p] : init);
            new_phis.insert(new_phis.end(), phis.begin(), phis.end());
        }
    }
    if (!changed) return false;
    Vec<Block*> mids;
    for (auto [l, h] : edge_loads) {
        Block* b = l->block;
        auto k = usize(find(b->succs, h) - b->succs.begin());
        Block* mid = nullptr;
        if (k == b->succs.size()) {
            for (Block* m : mids)
                if (m->preds[0] == b && m->succs[0] == h) mid = m;
        } else {
            mid = split_edge(f, b, k);
            mids.push_back(mid);
            mid->idom = b;
            mid->rpo = b->rpo;
        }
        b->erase_if([&](const Inst* i) { return i == l; });
        mid->insert_at(0, l);
    }
    repl.resize(usize(f.next_id) + 64, nullptr);
    auto resolve = [&](Inst* v) {
        while (v && usize(v->id) < repl.size() && repl[v->id])
            v = repl[v->id];
        return v;
    };
    for (bool again = true; again;) {
        again = false;
        for (auto& [b, phi] : new_phis) {
            if (phi->dead) continue;
            Inst* same = nullptr;
            bool one = true;
            for (Inst* o : phi->ops) {
                o = resolve(o);
                if (o == phi || o == same) continue;
                if (same) one = false;
                same = o;
            }
            if (!one || !same) continue;
            repl[phi->id] = same;
            kill(phi);
            again = true;
        }
    }
    for (Block* b : f.blocks) {
        b->erase_if([&](Inst* i) {
            return i->dead && (i->op == Op::Load || i->op == Op::Phi) && usize(i->id) < repl.size()
                && repl[i->id];
        });
        for (Inst* i : b->insts)
            map_operands(i, resolve);
    }
    return true;
}

}
