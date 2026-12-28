// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"

namespace Ftl::IR {

static bool promote_allocas_impl(Function& f, bool& lifetime_seen, const Vec<Inst*>* only);
bool promote_allocas(Function& f, const Vec<Inst*>* only) {
    bool lifetime_seen = false;
    bool changed = promote_allocas_impl(f, lifetime_seen, only);
    if (!lifetime_seen) return changed;
    for (Block* b : f.blocks) changed |= b->erase_if([](Inst* i) { return i->op == Op::Store && i->lifetime; }) != 0;
    return changed;
}
static bool promote_allocas_impl(Function& f, bool& lifetime_seen, const Vec<Inst*>* only) {
    Scratch<Vec<Inst*>> allocas, narrow;
    for (Inst* i : f.blocks[0]->insts)
        if (i->op == Op::Alloca && (!only || contains(*only, i))) allocas.push_back(i);
    if (allocas.empty()) return false;
    compute_rpo(f);
    usize n = usize(f.next_id);
    Vec<i32> slot_of(n, -1);
    struct Slot {
        Ty mem = Ty::None, val = Ty::None;
        u8 ok = 1, punned = 0, wide8 = 0;
        i8 load_signed = -1;
        i32 promo = -1;
    };
    Vec<Slot> sl(allocas.size());
    auto pun_int = [](Ty mem) { return mem == Ty::F32 ? Ty::I32 : mem == Ty::F64 ? Ty::I64 : mem; };
    auto punnable = [](Ty mem, Ty ty) {
        return ((mem == Ty::I32 || mem == Ty::I64) && ty == mem)
            || ((mem == Ty::F32 || mem == Ty::F64) && ty == Ty::F64);
    };
    for (usize k = 0; k < allocas.size(); ++k) slot_of[allocas[k]->id] = i32(k);
    BlockMap<u8> accessed(f);
    Scratch<Vec<Pair<i32, Block*>>> stores;
    Vec<i32> last_store(allocas.size(), -1);
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            if (iops[k]->op != Op::Alloca) continue;
            i32 s = slot_of[iops[k]->id];
            if (s < 0) continue;
            bool fine = false;
            if ((i->op == Op::Load || i->op == Op::Store) && k == 0) {
                accessed[i->block] = 1;
                if (i->op == Op::Store && last_store[s] != i->block->id) {
                    last_store[s] = i->block->id;
                    stores.push_back({s, i->block});
                }
                lifetime_seen |= i->lifetime;
                if (i->mem == Ty::I8 || i->mem == Ty::I16) narrow.push_back(i);
                Ty vt = i->op == Op::Load ? i->ty : i->ops[1]->ty;
                fine =
                    (sl[s].mem == Ty::None || sl[s].mem == i->mem) && (sl[s].val == Ty::None || sl[s].val == vt);
                if (!fine && punnable(i->mem, vt) && punnable(sl[s].mem, sl[s].val)) {
                    fine = true;
                    sl[s].punned |= pun_int(sl[s].mem) == pun_int(i->mem) ? 1 : 2;
                }
                if (ty_size(i->mem) == 8) sl[s].wide8 = 1;
                sl[s].mem = i->mem;
                sl[s].val = vt;
            }
            if (!fine) sl[s].ok = 0;
        }
    }
    for (usize k = 0; k < allocas.size(); ++k)
        if (Slot& a = sl[k]; a.punned) a.val = a.mem = a.punned & 2 ? (a.wide8 ? Ty::I64 : Ty::I32) : pun_int(a.mem);
    for (int pass = 0; pass < 2 && !narrow.empty(); ++pass)
        for (Inst* i : narrow) {
            i32 s = slot_of[i->ops[0]->id];
            if (s < 0 || !sl[s].ok) continue;
            Inst* l = i->op == Op::Load ? i : i->ops[1];
            if (l->op != Op::Load || (i->op == Op::Store && l->mem != i->mem)) continue;
            if (pass == 0 && i->op == Op::Load) {
                if (sl[s].load_signed < 0) sl[s].load_signed = l->mem_signed;
                else if (sl[s].load_signed != l->mem_signed) sl[s].ok = 0;
            } else if (pass == 1 && i->op == Op::Store && sl[s].load_signed >= 0
                && sl[s].load_signed != l->mem_signed) {
                sl[s].ok = 0;
            }
        }
    i32 np = 0;
    for (usize k = 0; k < allocas.size(); ++k)
        if (sl[k].ok && sl[k].val != Ty::None) sl[k].promo = np++;
    if (!np) return false;
    compute_dominators(f);
    usize nb = f.blocks.size();
    Scratch<Vec<u32>> df_at, df_last;
    Scratch<Vec<Block*>> df;
    df_at.assign(nb + 1, 0);
    df_last.assign(nb, 0);
    auto frontier_walk = [&](auto&& add) {
        for (usize k = nb; k-- > 0;) {
            Block* b = f.blocks[k];
            if (b->preds.size() < 2) continue;
            for (Block* p : b->preds) {
                Block* r = p;
                while (r != b->idom) {
                    if (df_last[r->id] == u32(b->id) + 1) break;
                    df_last[r->id] = u32(b->id) + 1;
                    add(r, b);
                    if (r->idom == r) break;
                    r = r->idom;
                }
            }
        }
    };
    frontier_walk([&](Block* r, Block*) { ++df_at[r->id]; });
    for (usize k = 0; k < nb; ++k) df_at[k + 1] += df_at[k];
    df.assign(df_at[nb], nullptr);
    std::fill(df_last.begin(), df_last.end(), 0);
    frontier_walk([&](Block* r, Block* b) { df[--df_at[r->id]] = b; });
    Vec<Vec<Inst*>> phi_at(nb);
    Vec<Block*> phi_blocks;
    Vec<u32> def_at(usize(np) + 1, 0);
    Scratch<Vec<Block*>> def_blocks, work;
    {
        for (auto [s, b] : stores)
            if (sl[s].promo >= 0) ++def_at[usize(sl[s].promo)];
        for (usize k = 0; k < usize(np); ++k) def_at[k + 1] += def_at[k];
        def_blocks.assign(def_at[np], nullptr);
        for (usize k = stores.size(); k-- > 0;) {
            auto [s, b] = stores[k];
            if (sl[s].promo >= 0) def_blocks[--def_at[usize(sl[s].promo)]] = b;
        }
    }
    Vec<i32> has_phi(nb, -1);
    Vec<i32> in_work(nb, -1);
    for (usize k = 0; k < allocas.size(); ++k) {
        i32 p = sl[k].promo;
        if (p < 0) continue;
        work.assign(def_blocks.begin() + def_at[p], def_blocks.begin() + def_at[p + 1]);
        for (Block* b : work) in_work[b->id] = p;
        while (!work.empty()) {
            Block* b = take_back(work);
            for (u32 e = df_at[b->id]; e < df_at[b->id + 1]; ++e) {
                Block* d = df[e];
                if (has_phi[d->id] == p) continue;
                has_phi[d->id] = p;
                Inst* phi = f.new_inst(Op::Phi, sl[k].val);
                phi->imm = p;
                phi->block = d;
                phi->ops.assign(d->preds.size(), nullptr);
                if (phi_at[d->id].empty()) phi_blocks.push_back(d);
                phi_at[d->id].push_back(phi);
                if (in_work[d->id] != p) {
                    in_work[d->id] = p;
                    work.push_back(d);
                }
            }
        }
    }
    for (Block* b : phi_blocks) {
        const Vec<Inst*>& phis = phi_at[b->id];
        b->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), phis.begin(), phis.end()); });
    }
    Replacer rep(f);
    Vec<Inst*> undef(usize(np), nullptr);
    auto promo_of = [&](const Inst* a) { return slot_of[a->id] < 0 ? -1 : sl[slot_of[a->id]].promo; };
    Block* entry = f.blocks[0];
    {
        for (usize k = 0; k < allocas.size(); ++k)
            if (sl[k].promo >= 0) {
                Inst* c = f.new_inst(Op::Const, sl[k].val);
                c->block = entry;
                undef[sl[k].promo] = c;
            }
        entry->edit_insts([&](Vec<Inst*>& v) { v.insert(v.begin(), undef.begin(), undef.end()); });
    }
    Vec<Inst*> cur = undef;
    Vec<Pair<Inst*, Inst*>> inserts;
    auto convert = [&](Inst* at, Op op, Ty ty, Inst* x, Inst* y = nullptr) {
        Inst* c = f.new_inst(op, ty);
        if (x) c->ops = {x};
        if (y) c->ops.push_back(y);
        c->block = at->block;
        inserts.push_back({at, c});
        return c;
    };
    struct Frame {
        Block* b;
        usize child;
        usize pushed;
    };
    Vec<Frame> st;
    st.reserve(f.blocks.size());
    Scratch<Vec<Pair<i32, Inst*>>> pushed;
    auto define = [&](i32 p, Inst* v) {
        pushed.push_back({p, cur[p]});
        cur[p] = v;
    };
    auto enter = [&](Block* b) {
        Frame fr{b, 0, pushed.size()};
        usize ni = accessed[b] || !phi_at[b->id].empty() ? b->insts.size() : 0;
        for (usize ii = 0; ii < ni; ++ii) {
            Inst* i = b->insts[ii];
            if (i->op == Op::Phi && i->ops.size() == b->preds.size() && i->imm >= 0 && i->imm < np
                && usize(i->id) >= n) {
                define(i32(i->imm), i);
                continue;
            }
            if (i->op == Op::Load) {
                i32 p = promo_of(i->ops[0]);
                if (p >= 0) {
                    Inst* v = cur[p];
                    bool mixed = sl[slot_of[i->ops[0]->id]].punned & 2;
                    if (mixed && ty_size(i->mem) < ty_size(v->ty)) v = convert(i, Op::Trunc, Ty::I32, v);
                    if (i->ty != v->ty) {
                        v = convert(i, Op::Bitcast, i->mem, v);
                        if (i->mem == Ty::F32) v = convert(i, Op::FExt, Ty::F64, v);
                    }
                    rep.set(i, v);
                    kill(i);
                }
            } else if (i->op == Op::Store) {
                i32 p = promo_of(i->ops[0]);
                if (p >= 0) {
                    i32 slot = slot_of[i->ops[0]->id];
                    Inst* v = rep.resolve(i->ops[1]);
                    Ty st = sl[slot].val;
                    if (!i->lifetime && v->ty != st) {
                        if (i->mem == Ty::F32) v = convert(i, Op::FTrunc, Ty::F32, v);
                        if (v->ty != pun_int(i->mem)) v = convert(i, Op::Bitcast, pun_int(i->mem), v);
                        if ((sl[slot].punned & 2) && ty_size(i->mem) < ty_size(st)) {
                            Inst* old = cur[p];
                            Inst* mask = convert(i, Op::Const, Ty::I64, nullptr);
                            mask->imm = i64(0xffffffff00000000ULL);
                            Inst* hi = convert(i, Op::And, Ty::I64, old, mask);
                            Inst* lo = convert(i, Op::ZExt, Ty::I64, v);
                            v = convert(i, Op::Or, Ty::I64, hi, lo);
                        }
                    }
                    if (i8 sg = sl[slot].load_signed; sg >= 0 && !i->lifetime) {
                        bool wide = i->mem == Ty::I16;
                        Op same = sg ? (wide ? Op::SExt16 : Op::SExt8) : (wide ? Op::ZExt16 : Op::ZExt8);
                        i64 lo = sg ? (wide ? -32768 : -128) : 0,
                            hi = sg ? (wide ? 32767 : 127) : (wide ? 65535 : 255);
                        auto leaves = [&](bool byte, bool s) {
                            i64 m = byte ? 0xff : 0xffff;
                            return s ? -(m >> 1) - 1 < lo || (m >> 1) > hi : m > hi;
                        };
                        auto other_way = [&](auto& self, const Inst* x, int depth) -> bool {
                            if (x->is_const()) return x->imm < lo || x->imm > hi;
                            if (x->op >= Op::SExt8 && x->op <= Op::ZExt16)
                                return leaves(x->op <= Op::ZExt8, x->op == Op::SExt8 || x->op == Op::SExt16);
                            bool narrow_mem = x->mem == Ty::I8 || x->mem == Ty::I16;
                            if (x->op == Op::Arg || x->op == Op::Call)
                                return !narrow_mem || leaves(x->mem == Ty::I8, x->mem_signed);
                            if (x->op == Op::Load) return narrow_mem && leaves(x->mem == Ty::I8, x->mem_signed);
                            if (x->op == Op::Mul) return true;
                            if (x->op != Op::Phi && x->op != Op::Select) return false;
                            if (depth == 0) return true;
                            for (usize k = x->op == Op::Select ? 1 : 0; k < x->ops.size(); ++k)
                                if (x->ops[k] && self(self, rep.resolve(x->ops[k]), depth - 1)) return true;
                            return false;
                        };
                        if (other_way(other_way, v, 3)) v = convert(i, same, v->ty, v);
                    }
                    define(p, i->lifetime ? undef[p] : v);
                    kill(i);
                }
            }
        }
        for (Block* s : b->succs) {
            if (phi_at[s->id].empty()) continue;
            usize pred_idx = 0;
            for (; pred_idx < s->preds.size(); ++pred_idx)
                if (s->preds[pred_idx] == b && phi_at[s->id][0]->ops[pred_idx] == nullptr)
                    break;
            for (Inst* phi : phi_at[s->id]) {
                i32 p = i32(phi->imm);
                set_operand(phi, pred_idx, cur[p]);
            }
        }
        st.push_back(fr);
    };
    enter(entry);
    while (!st.empty()) {
        Frame& fr = st.back();
        if (fr.child < fr.b->dom_children.size()) {
            Block* c = fr.b->dom_children[fr.child++];
            enter(c);
            continue;
        }
        while (pushed.size() > fr.pushed) {
            cur[pushed.back().first] = pushed.back().second;
            pushed.pop_back();
        }
        st.pop_back();
    }
    for (Block* b : phi_blocks)
        for (Inst* phi : phi_at[b->id]) {
            set_imm(phi, 0);
            rep.resolve_ops(phi);
        }
    if (!inserts.empty()) {
        InstMap<u32> first(f, ~0u);
        for (usize k = inserts.size(); k-- > 0;) first[inserts[k].first] = u32(k);
        Vec<Inst*> out;
        for (Block* b : f.blocks) {
            out.clear();
            for (Inst* i : b->insts) {
                for (usize k = first[i]; k < inserts.size() && inserts[k].first == i; ++k)
                    out.push_back(inserts[k].second);
                out.push_back(i);
            }
            b->edit_insts([&](Vec<Inst*>& v) { swap(v, out); });
        }
    }
    for (usize k = 0; k < allocas.size(); ++k)
        if (sl[k].promo >= 0) kill(allocas[k]);
    rep.apply(f, true);
    return true;
}

}
