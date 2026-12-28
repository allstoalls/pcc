// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

constexpr usize max_per_loop = 8;
constexpr usize max_with_syncs = 3;

class Promoter {
   public:
    Promoter(const Module& m, Function& f, bool early) : m_(m), f_(f), early_(early) {}

    bool run() {
        compute_rpo(f_);
        compute_dominators(f_);
        if (!any_single_entry_loop(f_) || (early_ && !invariant_store_in_loop())) return false;
        if (verify_memos()) [[unlikely]]
            eager_.emplace(m_, f_);
        struct Plan {
            Vec<Block*> body;
            Block* header;
            Inst* addr;
            Vec<Inst*> accesses;
            Vec<Inst*> syncs;
            int score;
            bool through;
        };
        Vec<Plan> plans;
        bool hoisted = false;
        Vec<u8> taken(usize(f_.next_id) + 1, 0);
        Vec<usize> tried(usize(f_.next_id) + 1, 0);
        usize nb = f_.blocks.size();
        Vec<Block*> latches, outside;
        for (usize hi = 0; hi < nb; ++hi) {
            Block* h = f_.blocks[hi];
            loop_entries(h, latches, outside);
            if (latches.empty() || outside.empty()) continue;
            bool one_entry = outside.size() == 1;
            if (one_entry && outside[0]->succs.size() != 1) ai();
            if (one_entry) outside[0] = dedicated_preheader(f_, h, outside[0]);
            in_loop_.assign(f_.blocks.size() + 1, 0);
            Vec<Block*> body;
            loop_body(h, latches, body, in_loop_);
            if (body.size() > 128) continue;
            Vec<Block*> exiting = exiting_blocks(body, [&](const Block* s) {
                return usize(s->id) < in_loop_.size() && in_loop_[s->id];
            });
            if (exiting.empty()) continue;
            Vec<u8> stops;
            Vec<Plan> loop_plans;
            ivs_.clear();
            if (one_entry) ivs(h, outside[0]);
            if (small_constant_trip(body)) continue;
            if (one_entry)
                for (Block* x : body) {
                    usize w = 0;
                    for (usize k = 0; k < x->insts.size(); ++k) {
                        Inst* i = x->insts[k];
                        if (i->op == Op::Add && i->ty == Ty::I64 && i->ops.size() == 2 && i->ops[1]->is_const()
                            && !inside(i->ops[0]) && x != outside[0]) {
                            Block* ph = outside[0];
                            ai();
                            if (i->ops[1]->block != f_.blocks[0]) {
                                Inst* c = i->ops[1];
                                set_operand(i, 1, IRBuilder(f_).entry_const(c->ty, c->imm));
                            }
                            ph->insert_before_terminator(i);
                            hoisted = true;
                            continue;
                        }
                        if (w != k) x->replace_at(w, i);
                        ++w;
                    }
                    if (w != x->insts.size()) x->truncate(w);
                }
            Vec<Inst*> mem;
            for (Block* x : body)
                for (Inst* i : x->insts)
                    if (i->op == Op::Load || i->op == Op::Store || i->op == Op::Call || i->op == Op::Syscall
                        || i->op == Op::MemCopy || i->op == Op::VMem)
                        mem.push_back(i);
            if (mem.size() > 200) continue;
            for (Inst* i : mem) {
                if (i->op != Op::Store && i->op != Op::Load) continue;
                Inst* a = i->ops[0];
                Ty vt = i->op == Op::Load ? i->ty : i->ops[1]->ty;
                bool f32 = i->mem == Ty::F32 && vt == Ty::F64;
                bool narrow = (i->mem == Ty::I8 || i->mem == Ty::I16) && (vt == Ty::I32 || vt == Ty::I64);
                bool full_width = f32 || narrow
                    || (i->mem == vt
                        && (vt == Ty::I32 || vt == Ty::I64 || vt == Ty::F32 || vt == Ty::F64 || vt == Ty::V2F64
                            || vt == Ty::V128 || vt == Ty::V256));
                if (inside(a) || !full_width || tried[a->id] == hi + 1) continue;
                bool nested = false;
                if (taken[a->id])
                    for (const Plan& p : plans)
                        nested |= p.addr == a && contains(p.body, h);
                if (nested) continue;
                tried[a->id] = hi + 1;
                Vec<Inst*> group, syncs;
                bool ok = true, stored = false, loaded = false, dom_access = false, dom_store = false;
                bool in_local_slot = is_local_slot(a, ty_size(i->mem));
                u8 tb = i->tbaa;
                bool sinks = false;
                bool through = false;
                auto same = [&](const Inst* x) { return (x->op == Op::Load || x->op == Op::Store) && x->ops[0] == a; };
                for (Inst* x : mem) {
                    if (same(x)) {
                        if (x->tbaa != tb) tb = TbaaAny;
                        sinks |= x->op == Op::Store;
                        Ty xt = x->op == Op::Load ? x->ty : x->ops[1]->ty;
                        bool rounded = x->op == Op::Load || x->ops[1]->op == Op::FRound32
                            || (x->ops[1]->op == Op::Load && x->ops[1]->mem == Ty::F32);
                        bool narrow_ok = narrow && (xt == Ty::I32 || xt == Ty::I64)
                            && (x->op != Op::Load || i->op != Op::Load || x->mem_signed == i->mem_signed);
                        if (x->mem != i->mem || (xt != vt && !narrow_ok) || (f32 && !rounded)) {
                            ok = false;
                            break;
                        }
                        group.push_back(x);
                        bool dom = dominates_all(x->block, exiting);
                        dom_access |= dom && runs_first(x, h, body, latches, exiting, stops);
                        if (x->op == Op::Store) stored = true, dom_store |= dom;
                        else loaded = true;
                    }
                }
                auto on_every_trip = [&](const Inst* x) { return dominates_all(x->block, latches); };
                bool hot = any_of(group, on_every_trip);
                if (!ok || (early_ && loaded) || (in_local_slot && (!one_entry || !loaded))
                    || (!hot && group.size() < 4)
                    || (group.size() < 2 && !(hot && !loaded) && !(hot && in_local_slot && !stored))
                    || (!in_local_slot && (!stored || (loaded && !dom_access) || !dom_store)))
                    continue;
                for (Inst* x : mem) {
                    if (!same(x) && may_clobber(x, a, ty_size(i->mem), tb, sinks)) {
                        if (x->op == Op::Load) {
                            through = true;
                            continue;
                        }
                        if (in_local_slot && x->op == Op::Call && !escapes(a)) {
                            syncs.push_back(x);
                            continue;
                        }
                        ok = false;
                        break;
                    }
                }
                if (ok && narrow) {
                    int sg = -1;
                    for (const Inst* x : group)
                        if (x->op == Op::Load) {
                            if (sg >= 0 && sg != x->mem_signed) ok = false;
                            sg = x->mem_signed;
                        }
                }
                if (!ok || syncs.size() > 8
                    || (through && (!loaded || !syncs.empty() || !in_local_slot || !hot)))
                    continue;
                if (early_ && !syncs.empty()) continue;
                bool hot_read = in_local_slot && hot && !stored && none_of(mem, [&](const Inst* x) {
                    return (x->op == Op::Call || x->op == Op::Syscall)
                        && !contains(syncs, x);
                });
                bool hot_store = !loaded && hot;
                if ((group.size() < 2 && !hot_read && !hot_store)
                    || any_of(syncs, on_every_trip))
                    continue;
                int score = (syncs.empty() ? 2000 : 0) + (hot ? 1000 : 0) + int(group.size());
                loop_plans.push_back({body, h, a, std::move(group), std::move(syncs), score, through});
            }
            stable_sort(loop_plans, [](const Plan& x, const Plan& y) {
                return x.score > y.score;
            });
            usize kept = 0;
            for (Plan& p : loop_plans) {
                if (kept >= (p.syncs.empty() ? max_per_loop : max_with_syncs)) continue;
                ++kept;
                taken[p.addr->id] = 1;
                plans.push_back(std::move(p));
            }
        }
        if (plans.empty()) return hoisted;
        for (Plan& p : plans) transform(p.body, p.header, p.addr, p.accesses, p.syncs, p.through);
        return true;
    }

   private:
    const Module& m_;
    Function& f_;
    bool early_;
    mutable Optional<AliasInfo> own_;
    Optional<AliasInfo> eager_;
    const AliasInfo& ai() const {
        if (!own_) own_.emplace(m_, f_, true);
        return *own_;
    }
    template <class Q>
    auto checked(Q q) const {
        auto r = q(ai());
        if (eager_ && q(*eager_) != r) [[unlikely]]
            fatal("internal: {}: an AliasInfo built at the first query answers differently", f_.name);
        return r;
    }
    bool escapes(Inst* a) const {
        return checked([&](const AliasInfo& ai) { return ai.escapes(ai.class_of(a)); });
    }
    bool may_clobber(Inst* x, Inst* a, u32 w, u8 tb, bool sinks) const {
        return checked([&](const AliasInfo& ai) { return may_clobber(ai, x, a, w, tb, sinks); });
    }
    Vec<u8> in_loop_;

    bool invariant_store_in_loop() const {
        struct Loop {
            const Block* h;
            i32 last;
        };
        Vec<Loop> loops;
        for (const Block* h : f_.blocks) {
            i32 last = -1;
            for (const Block* p : h->preds)
                if (is_back_edge(h, p)) last = max(last, p->rpo);
            if (last >= 0) loops.push_back({h, last});
        }
        auto is_mem = [](const Inst* i) {
            return i->op == Op::Store || i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy
                || i->op == Op::VMem;
        };
        auto in_loop_of = [](const Block* h, const Block* b) {
            while (b->rpo > h->rpo && b->idom && b->idom != b) b = b->idom;
            return b == h;
        };
        Vec<u8> touches(loops.empty() ? 0 : f_.blocks.size(), 0);
        for (const Loop& l : loops) {
            bool acc = false, calls = false;
            for (i32 k = l.h->rpo; k <= l.last && !calls; ++k) {
                const Block* b = f_.blocks[k];
                if (!touches[k]) touches[k] = std::ranges::any_of(b->insts, is_mem) ? 2 : 1;
                if (touches[k] == 1 || !in_loop_of(l.h, b)) continue;
                for (const Inst* i : b->insts) {
                    calls |= i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy || i->op == Op::VMem;
                    if (acc || i->op != Op::Store || (i->ops[0]->block && i->ops[0]->block->rpo >= l.h->rpo))
                        continue;
                    for (const Inst* phi : l.h->phis())
                        acc |= contains(phi->ops, i->ops[1]);
                }
            }
            if (acc && !calls) return true;
        }
        return false;
    }
    struct IV {
        Inst* phi;
        Inst* start;
        int step;
    };
    Vec<IV> ivs_;

    bool small_constant_trip(const Vec<Block*>& body) const {
        for (const IV& v : ivs_) {
            if (!v.start->is_const()) continue;
            for (Block* x : body)
                for (Inst* i : x->insts) {
                    if (!is_compare(i->op) || i->ops.size() != 2 || !i->ops[1]->is_const()) continue;
                    Inst* o = i->ops[0];
                    bool on_iv = o == v.phi
                        || (o->ops.size() == 2 && o->ops[0] == v.phi && (o->op == Op::Add || o->op == Op::Sub));
                    if (!on_iv) continue;
                    i64 d = const_span(v.start, i->ops[1]);
                    if (d >= -9 && d <= 9) return true;
                }
        }
        return false;
    }
    bool is_local_slot(Inst* a, u32 w) const {
        AddrForm fa = address_form(a);
        return fa.base->op == Op::Alloca && !fa.idx && within(fa.off, w, 0, fa.base->imm);
    }
    bool inside(const Inst* v) const {
        return v->block && usize(v->block->id) < in_loop_.size()
            && in_loop_[v->block->id];
    }
    void ivs(Block* h, Block* pre) {
        usize pi = pred_index(h, pre);
        for (Inst* phi : h->phis()) {
            if (phi->ty != Ty::I64 && phi->ty != Ty::I32) continue;
            int step = 0;
            bool ok = true;
            for (usize k = 0; k < phi->ops.size() && ok; ++k) {
                if (k == pi) continue;
                Inst* u = phi->ops[k];
                int s = 0;
                if (u->op == Op::Add && u->ops[0] == phi && u->ops[1]->is_const()
                    && (u->ops[1]->imm == 1 || u->ops[1]->imm == -1))
                    s = int(u->ops[1]->imm);
                else if (u->op == Op::Sub && u->ops[0] == phi && u->ops[1]->is_const(1)) s = -1;
                if (!s || (step && s != step)) ok = false;
                step = s;
            }
            if (ok && step) ivs_.push_back({phi, phi->ops[pi], step});
        }
    }
    bool distinct_index(Inst* i, Inst* j) const {
        if (inside(i)) return false;
        for (const IV& v : ivs_) {
            if (v.phi != j) continue;
            Inst* s = v.start;
            if (s->op == Op::Add && s->ops[0] == i && s->ops[1]->is_const()) {
                i64 k = s->ops[1]->imm;
                return (k >= 1 && v.step == 1) || (k <= -1 && v.step == -1);
            }
            if (s->op == Op::Sub && s->ops[0] == i && s->ops[1]->is_const()) {
                i64 k = s->ops[1]->imm;
                return k >= 1 && v.step == -1;
            }
        }
        return false;
    }
    static bool bounded_range(Inst* addr, u32 w, Inst*& base, i64& lo, i64& hi) {
        AddrForm f = address_form(addr);
        if (!f.idx && f.base->op == Op::Add && f.base->ty == Ty::I64) {
            for (int s = 0; s < 2 && !f.idx; ++s) {
                Inst* q = f.base->ops[s];
                if (q->is_const() || known_umax(q) >= (u64{1} << 20)) continue;
                auto [p, off] = base_offset(f.base->ops[1 - s]);
                f.idx = q, f.scale = 1, f.base = p, f.off += off;
            }
        }
        if (!f.idx || f.scale <= 0 || f.scale >= (i64{1} << 20)) return false;
        u64 n = known_umax(f.idx);
        if (n >= (u64{1} << 20)) return false;
        base = f.base, lo = f.off, hi = f.off + i64(n) * f.scale + i64(w);
        return true;
    }

    bool may_clobber(const AliasInfo& ai, Inst* x, Inst* a, u32 w, u8 tb, bool sinks) const {
        i32 ca = ai.class_of(a);
        if (x->op == Op::VMem) return !is_prefetch(x);
        if ((x->op == Op::Load || (x->op == Op::Store && !sinks)) && tbaa_disjoint_classes(tb, x->tbaa)) {
            AddrForm fa = address_form(a), fb = address_form(x->ops[0]);
            i64 wb = i64(ty_size(x->mem));
            return fa.base == fb.base
                && (fa.idx || fb.idx || (fa.off < fb.off + wb && fb.off < fa.off + i64(w)));
        }
        if (x->op == Op::Call || x->op == Op::Syscall || x->op == Op::MemCopy) {
            if (x->op == Op::MemCopy) {
                for (int k = 0; k < 2; ++k) {
                    Inst* o = x->ops[k];
                    if (!ai.disjoint(a, o)) return true;
                }
                return false;
            }
            bool passed = false;
            ai.for_each_passed_class(x, [&](i32 c) { passed |= c == ca; });
            if (grows_call(x) && !sinks && !passed && tb != TbaaAny && tb != TbaaHdr) return false;
            if (grows_call(x) && !passed && tb == TbaaHdr && !x->ops.empty()) {
                auto [pa, oa] = base_offset(a);
                auto [px, ox] = base_offset(x->ops[0]);
                if (pa == px && (oa + i64(w) <= ox || ox + 24 <= oa)) return false;
            }
            if (ai.escapes(ca)) return true;
            return passed;
        }
        Inst* b = x->ops[0];
        u32 wb = ty_size(x->mem);
        i32 cb = ai.class_of(b);
        if (ca != AliasInfo::unknown_class && cb != AliasInfo::unknown_class && ca != cb) return false;
        if (ai.disjoint_roots(a, b) || ai.owner_disjoint(a, b)) return false;
        auto hidden = [&](i32 c, Inst* other) {
            return c != AliasInfo::unknown_class
                && (!ai.escapes(c) || (!ai.addressable(c) && !(ai.roots_of(other) & AliasInfo::class_bit(c))));
        };
        if (ca == AliasInfo::unknown_class && hidden(cb, a)) return false;
        if (cb == AliasInfo::unknown_class && hidden(ca, b)) return false;
        if (ca == cb && ca != AliasInfo::unknown_class) {
            i64 oa = ai.offset_of(a), ob = ai.offset_of(b);
            if (oa != AliasInfo::unknown_offset && ob != AliasInfo::unknown_offset)
                return oa < ob + i64(wb) && ob < oa + i64(w);
            i64 c1, c2;
            i64 s1 = ai.stride_of(a, &c1), s2 = ai.stride_of(b, &c2);
            if (s1 && s1 == s2) {
                i64 l1 = ((c1 % s1) + s1) % s1, l2 = ((c2 % s1) + s1) % s1;
                if (l1 + i64(w) <= s1 && l2 + i64(wb) <= s1
                    && !(l1 < l2 + i64(wb) && l2 < l1 + i64(w)))
                    return false;
            }
        }
        AddrForm fa = address_form(a), fb = address_form(b);
        if (!fa.idx) {
            Inst* base;
            i64 lo, hi;
            if (bounded_range(b, wb, base, lo, hi) && base == fa.base)
                return fa.off < hi && lo < fa.off + i64(w);
        }
        if (fa.base != fb.base) return true;
        if (!fa.idx && !fb.idx) return fa.off < fb.off + i64(wb) && fb.off < fa.off + i64(w);
        if (fa.idx && fb.idx && fa.scale == fb.scale) {
            i64 S = fa.scale;
            bool in_elem =
                within(fa.off, i64(w), 0, S) && within(fb.off, i64(wb), 0, S);
            if (in_elem && (distinct_index(fa.idx, fb.idx) || distinct_index(fb.idx, fa.idx))) return false;
            if (fa.idx == fb.idx && !(fa.off < fb.off + i64(wb) && fb.off < fa.off + i64(w)))
                return false;
        }
        return true;
    }

    Block* merged_preheader(Block* h, const Vec<Block*>& outside) {
        Block* ph = f_.new_block();
        IRBuilder b(f_, ph);
        auto entry = [&](usize k) { return contains(outside, h->preds[k]); };
        for (Inst* phi : h->phis()) {
            Inst* v = nullptr;
            bool same = true;
            for (usize k = 0; k < h->preds.size(); ++k) {
                if (!entry(k)) continue;
                if (v && phi->ops[k] != v) same = false;
                if (!v) v = phi->ops[k];
            }
            if (!same) {
                Inst* m = b.make(Op::Phi, phi->ty);
                for (usize k = 0; k < h->preds.size(); ++k)
                    if (entry(k)) add_operand(m, phi->ops[k]);
                v = m;
            }
            OpList ops;
            for (usize k = 0; k < h->preds.size(); ++k)
                if (!entry(k)) ops.push_back(phi->ops[k]);
            ops.push_back(v);
            set_operands(phi, ops);
        }
        b.make(Op::Br, Ty::None);
        BlockList in, rest;
        for (usize k = 0; k < h->preds.size(); ++k) (entry(k) ? in : rest).push_back(h->preds[k]);
        rest.push_back(ph);
        ph->preds = in;
        ph->succs = {h};
        h->preds = rest;
        for (Block* p : outside) p->succs.replace(h, ph);
        ph->idom = h->idom;
        h->idom = ph;
        ph->rpo = h->rpo;
        return ph;
    }

    void transform(
        const Vec<Block*>& body, Block* h, Inst* a, const Vec<Inst*>& acc, const Vec<Inst*>& syncs, bool through
    ) {
        BlockMap<u8> in(f_.blocks.size() + 64);
        for (Block* x : body) in[x] = 1;
        auto is_in = [&](Block* x) { return in.has(x) && in[x]; };
        Block* pre = nullptr;
        Vec<Block*> outside;
        for (Block* p : h->preds)
            if (!is_in(p)) pre = p, outside.push_back(p);
        if (outside.size() > 1) pre = merged_preheader(h, outside);
        Ty mem = acc[0]->mem;
        Ty ty = acc[0]->op == Op::Load ? acc[0]->ty : acc[0]->ops[1]->ty;
        bool sgn = false, stored = false;
        for (Inst* x : acc)
            if (x->op == Op::Load) sgn = x->mem_signed;
            else stored = true;
        bool narrow = mem == Ty::I8 || mem == Ty::I16;
        if (narrow) ty = Ty::I32;
        Op ext = mem == Ty::I8 ? (sgn ? Op::SExt8 : Op::ZExt8) : (sgn ? Op::SExt16 : Op::ZExt16);
        auto extended = [&](IRBuilder& xb, Inst* v) {
            if (v->ty == Ty::I64) v = xb.make(Op::Trunc, Ty::I32, {v});
            return v->op == ext ? v : xb.make(ext, Ty::I32, {v});
        };
        Inst* slot = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::Alloca, ptr_ty);
        set_imm(slot, max<i64>(8, ty_size(mem)));
        slot->set_align(u32(slot->imm));
        bool loaded = any_of(acc, [](const Inst* x) { return x->op == Op::Load; });
        IRBuilder pb = IRBuilder(f_).before_terminator(pre);
        if (loaded) pb.store(ty, slot, pb.load(ty, mem, a, sgn));
        for (Inst* x : acc) {
            if (through && x->op == Op::Store) {
                IRBuilder xb = IRBuilder(f_).at_index(x->block, x->block->index_of(x) + 1);
                xb.store(ty, slot, narrow ? extended(xb, x->ops[1]) : x->ops[1]);
                continue;
            }
            if (narrow && x->op == Op::Store) {
                IRBuilder xb = IRBuilder(f_).before(x);
                set_operand(x, 1, extended(xb, x->ops[1]));
            } else if (narrow && x->ty == Ty::I64) {
                IRBuilder xb = IRBuilder(f_).before(x);
                Inst* l = xb.load(ty, ty, slot);
                x->set_op(sgn ? Op::SExt : Op::ZExt);
                x->mem = Ty::None;
                x->mem_signed = false;
                x->tbaa = 0;
                set_operands(x, {l});
                continue;
            }
            x->mem = ty;
            x->mem_signed = false;
            set_operand(x, 0, slot);
        }
        for (Inst* c : syncs) {
            Block* cb = c->block;
            usize k = cb->index_of(c);
            Vec<Inst*> seq;
            IRBuilder sb = IRBuilder(f_).collect(cb, seq);
            sb.store(mem, a, sb.load(ty, ty, slot));
            seq.push_back(c);
            sb.store(ty, slot, sb.load(ty, mem, a, sgn));
            if (!stored) seq.erase(seq.begin(), seq.begin() + 2);
            cb->erase_at(k);
            for (usize j = 0; j < seq.size(); ++j) cb->insert_at(k + j, seq[j]);
        }
        if (!stored || through) return;
        for (Block* x : body) {
            for (usize si = 0; si < x->succs.size(); ++si) {
                Block* e = x->succs[si];
                if (is_in(e)) continue;
                Block* nbk = f_.new_block();
                nbk->preds = {x};
                nbk->succs = {e};
                x->succs.set(si, nbk);
                e->preds.replace_first(x, nbk);
                IRBuilder eb(f_, nbk);
                eb.store(mem, a, eb.load(ty, ty, slot));
                eb.make(Op::Br, Ty::None);
            }
        }
    }
};

}

bool promote_loop_memory(const Module& m, Function& f, bool early) {
    if (!Promoter(m, f, early).run()) return false;
    promote_allocas(f);
    return true;
}

}
