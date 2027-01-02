// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/passes.h"

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/util.h"
#if FTLC_CUDA
#include "cuda/cuda.h"
#endif

namespace Ftl::IR {

#if FTLC_CUDA
#include "cuda/ir/other_paths.h"
#endif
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
    Scratch<Vec<i32>> slot_of;
    slot_of.assign(n, -1);
    struct Slot {
        Ty mem = Ty::None, val = Ty::None;
        u8 ok = 1, punned = 0, wide8 = 0, live_in = 0;
        i8 load_signed = -1;
        bool both_signs = false;
        i32 promo = -1, last_store = -1;
    };
    Scratch<Vec<Slot>> sl;
    sl.assign(allocas.size(), {});
    auto pun_int = [](Ty mem) { return mem == Ty::F32 ? Ty::I32 : mem == Ty::F64 ? Ty::I64 : mem; };
    auto punnable = [](Ty mem, Ty ty) {
        return ((mem == Ty::I32 || mem == Ty::I64) && ty == mem)
#if FTLC_CUDA
            || ((mem == Ty::F32 || mem == Ty::F64) && ty == Ty::F64) || (mem == Ty::F32 && ty == Ty::F32);
#else
            || ((mem == Ty::F32 || mem == Ty::F64) && ty == Ty::F64);
#endif
    };
    for (usize k = 0; k < allocas.size(); ++k) slot_of[allocas[k]->id] = i32(k);
    BlockMap<u8> accessed(f);
    Scratch<Vec<Pair<i32, Block*>>> stores;
    for (Inst* i : insts_of(f)) {
        Inst* const* iops = i->ops.data();
        for (usize k = 0, nk = i->ops.size(); k < nk; ++k) {
            if (iops[k]->op != Op::Alloca) continue;
            i32 s = slot_of[iops[k]->id];
            if (s < 0) continue;
            bool fine = false;
            if ((i->op == Op::Load || i->op == Op::Store) && k == 0) {
                accessed[i->block] = 1;
                if (i->op == Op::Store && sl[s].last_store != i->block->id) {
                    sl[s].last_store = i->block->id;
                    stores.push_back({s, i->block});
                }
                if (i->op == Op::Load && sl[s].last_store != i->block->id) sl[s].live_in = 1;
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
#if FTLC_CUDA
                if (sl[s].load_signed < 0) {
                    sl[s].load_signed = l->mem_signed;
                } else if (sl[s].load_signed != l->mem_signed) {
                    sl[s].ok = machine.tuned_for_cpus;
                    sl[s].load_signed = 1;
                    sl[s].both_signs = true;
                }
#else
                if (sl[s].load_signed < 0) sl[s].load_signed = l->mem_signed;
                else if (sl[s].load_signed != l->mem_signed) sl[s].load_signed = 1, sl[s].both_signs = true;
#endif
            } else if (pass == 1 && i->op == Op::Store && sl[s].load_signed >= 0
                && sl[s].load_signed != l->mem_signed) {
#if FTLC_CUDA
                sl[s].ok = machine.tuned_for_cpus, sl[s].both_signs = true;
#else
                sl[s].both_signs = true;
#endif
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
    Scratch<Vec<u32>> def_at;
    def_at.assign(usize(np) + 1, 0);
    Scratch<Vec<Block*>> def_blocks, work, phi_blocks;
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
    struct Placed {
        i32 phi = -1, work = -1;
    };
    Scratch<Vec<Placed>> placed;
    placed.assign(nb, {});
    for (usize k = 0; k < allocas.size(); ++k) {
        i32 p = sl[k].promo;
#if FTLC_CUDA
        if (p < 0 || (machine.tuned_for_cpus && !(sl[k].live_in || sl[k].punned & 2))) continue;
#else
        if (p < 0 || !(sl[k].live_in || sl[k].punned & 2)) continue;
#endif
        work.assign(def_blocks.begin() + def_at[p], def_blocks.begin() + def_at[p + 1]);
        for (Block* b : work) placed[b->id].work = p;
        while (!work.empty()) {
            Block* b = take_back(work);
            for (u32 e = df_at[b->id]; e < df_at[b->id + 1]; ++e) {
                Block* d = df[e];
                if (placed[d->id].phi == p) continue;
                placed[d->id].phi = p;
                Inst* phi = f.new_inst(Op::Phi, sl[k].val);
                phi->imm = p;
                phi->block = d;
                phi->ops.assign(d->preds.size(), nullptr);
                if (phi_at[d->id].empty()) phi_blocks.push_back(d);
                phi_at[d->id].push_back(phi);
                if (placed[d->id].work != p) {
                    placed[d->id].work = p;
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
    Scratch<Vec<Inst*>> undef, cur;
    undef.assign(usize(np), nullptr);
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
    cur.assign(undef.begin(), undef.end());
    Scratch<Vec<Pair<Inst*, Inst*>>> inserts;
    auto convert = [&](Inst* at, Op op, Ty ty, Inst* x, Inst* y = nullptr) {
        Inst* c = f.new_inst(op, ty);
        if (x) c->ops = {x};
        if (y) c->ops.push_back(y);
        c->block = at->block;
        inserts.push_back({at, c});
        return c;
    };
    Scratch<Vec<const Slot*>> slot_at;
    slot_at.assign(usize(np), nullptr);
    for (const Slot& a : sl)
        if (a.promo >= 0) slot_at[a.promo] = &a;
    auto extension = [](Ty mem, bool is_signed) {
        return mem == Ty::I16 ? (is_signed ? Op::SExt16 : Op::ZExt16) : is_signed ? Op::SExt8 : Op::ZExt8;
    };
    struct Frame {
        Block* b;
        usize child;
        usize pushed;
    };
    Scratch<Vec<Frame>> st;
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
#if FTLC_CUDA
                        if (i->mem == Ty::F32 && i->ty == Ty::F64) v = convert(i, Op::FExt, Ty::F64, v);
#else
                        if (i->mem == Ty::F32) v = convert(i, Op::FExt, Ty::F64, v);
#endif
                    }
                    if (const Slot& a = *slot_at[p]; a.both_signs && i->mem_signed != (a.load_signed > 0))
                        v = convert(i, extension(i->mem, i->mem_signed), v->ty, v);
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
#if FTLC_CUDA
                        if (i->mem == Ty::F32 && v->ty == Ty::F64) v = convert(i, Op::FTrunc, Ty::F32, v);
#else
                        if (i->mem == Ty::F32) v = convert(i, Op::FTrunc, Ty::F32, v);
#endif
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
#if FTLC_CUDA
                            if (machine.tuned_for_cpus && x->op == Op::Phi && usize(x->id) >= n) {
#else
                            if (x->op == Op::Phi && usize(x->id) >= n) {
#endif
                                const Slot& a = *slot_at[x->imm];
                                return a.load_signed < 0 || leaves(a.mem == Ty::I8, a.load_signed > 0);
                            }
                            bool narrow_mem = x->mem == Ty::I8 || x->mem == Ty::I16;
                            if (x->op == Op::Arg || x->op == Op::Call || x->op == Op::Load)
                                return !narrow_mem || leaves(x->mem == Ty::I8, x->mem_signed);
                            if (x->ty != Ty::I32 && x->ty != Ty::I64) return true;
                            if (is_compare(x->op)) return false;
                            auto at = [&](usize j) { return rep.resolve(x->ops[j]); };
                            bool two = x->ops.size() == 2 && x->ops[0] && x->ops[1];
                            i64 w = x->ty == Ty::I32 ? 32 : 64, k = two && at(1)->is_const() ? at(1)->imm : -1;
                            if (x->op == Op::Shr && k > 0 && k < w) return i64((u64{1} << (w - k)) - 1) > hi;
                            if (x->op == Op::Sar && k > 0 && k < w)
                                return -i64(u64{1} << (w - 1 - k)) < lo || i64((u64{1} << (w - 1 - k)) - 1) > hi;
                            if (x->op == Op::URem && k > 0) return k - 1 > hi;
                            if (x->op == Op::And && k >= 0 && k <= hi) return false;
                            if (depth == 0) return true;
                            if (two && x->op == Op::And && lo == 0)
                                return self(self, at(0), depth - 1) && self(self, at(1), depth - 1);
                            if (two && (x->op == Op::And || x->op == Op::Or || x->op == Op::Xor))
                                return self(self, at(0), depth - 1) || self(self, at(1), depth - 1);
                            if (!x->ops.empty() && x->ops[0]
                                && (x->op == Op::Trunc || x->op == Op::SExt || (x->op == Op::ZExt && lo == 0)
                                    || (x->op == Op::Not && lo < 0)))
                                return self(self, at(0), depth - 1);
                            if (x->op != Op::Phi && x->op != Op::Select) return true;
                            for (usize j = x->op == Op::Select ? 1 : 0; j < x->ops.size(); ++j)
                                if (x->ops[j] && self(self, rep.resolve(x->ops[j]), depth - 1)) return true;
                            return false;
                        };
                        if (other_way(other_way, v, 3)) v = convert(i, extension(i->mem, sg), v->ty, v);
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
        if (Block* c = fr.b->next_dom_child(fr.child)) {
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
#if FTLC_CUDA
    if (machine.threads_in_step && np)
        take_other_paths(phi_blocks, phi_at, undef[0]->id, undef[np - 1]->id, rep, kill);
#endif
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
