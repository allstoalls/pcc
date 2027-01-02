// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/alias.h"
#include "ir/cfg.h"
#include "ir/passes.h"

namespace Ftl::IR {
namespace {

constexpr usize max_inner = 24;
constexpr usize max_header = 16;

struct Jam {
    Function& f;
    const Module& m;
    Optional<AliasInfo> ai{}, eager{};
    Vec<u8> in_l;
    Vec<Inst*> checked{};
    Vec<Inst*> accs{};
    Block* P = nullptr;

    bool variant(const Inst* v, const Inst* k, const Inst* j) const {
        if (v == k || v == j) return true;
        if (!defined_in(v)) return false;
        for (const Inst* o : v->ops)
            if (variant(o, k, j)) return true;
        return false;
    }
    bool affine(const Inst* v, const Inst* k, const Inst* j, int depth = 0) const {
        if (v == k || v == j || !defined_in(v)) return true;
        if (depth > 12 || v->op == Op::Phi) return false;
        switch (v->op) {
            case Op::Add:
            case Op::Sub: break;
            case Op::Mul:
                if (variant(v->ops[0], k, j) && variant(v->ops[1], k, j)) return false;
                break;
            case Op::Shl:
                if (!v->ops[1]->is_const()) return false;
                break;
            case Op::SExt: {
                const Inst* o = v->ops[0];
                if (o != k && o != j && !(o->nsw && (o->op == Op::Add || o->op == Op::Sub || o->op == Op::Mul)))
                    return false;
                break;
            }
            default: return false;
        }
        if ((v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul) && v->ty == Ty::I32 && !v->nsw) return false;
        for (const Inst* o : v->ops)
            if (!affine(o, k, j, depth + 1)) return false;
        return true;
    }
    Inst* eval_at(Inst* v, Inst* k, Inst* kv, Inst* j, Inst* jv, Block* b, Vec<Pair<Inst*, Inst*>>& memo) {
        if (v == k) return kv;
        if (v == j) return jv;
        if (!defined_in(v)) return v;
        if (v->op == Op::Const) return IRBuilder(f).entry_const(v->ty, v->imm);
        for (auto& m : memo)
            if (m.first == v) return m.second;
        Inst* n = f.new_inst(v->op, v->ty);
        n->nsw = v->nsw, n->int_addr = v->int_addr;
        n->imm = v->imm;
        for (Inst* o : v->ops) n->ops.push_back(eval_at(o, k, kv, j, jv, b, memo));
        b->append(n);
        memo.push_back({v, n});
        return n;
    }
    void covered_bytes(
        Inst* a, u32 width, Inst* k, Inst* k0, Inst* kl, Inst* j, Inst* j0, Inst* jl, Block* b, Inst** lo, Inst** hi
    ) {
        Inst* c[4];
        int nc = 0;
        for (Inst* kv : {k0, kl})
            for (Inst* jv : {j0, jl}) {
                Vec<Pair<Inst*, Inst*>> memo;
                Inst* v = eval_at(a, k, kv, j, jv, b, memo);
                if (std::find(c, c + nc, v) == c + nc) c[nc++] = v;
            }
        Inst* mn = c[0];
        Inst* mx = c[0];
        IRBuilder bb(f, b);
        for (int q = 1; q < nc; ++q) {
            mn = bb.make(Op::Select, Ty::I64, {bb.make(Op::Ult, Ty::I32, {c[q], mn}), c[q], mn});
            mx = bb.make(Op::Select, Ty::I64, {bb.make(Op::Ugt, Ty::I32, {c[q], mx}), c[q], mx});
        }
        *lo = mn;
        *hi = bb.make(Op::Add, Ty::I64, {mx, bb.constant(Ty::I64, width)});
    }

    bool defined_in(const Inst* v) const { return usize(v->id) < in_l.size() && in_l[v->id]; }

    bool injective_in(const Inst* a, const Inst* j, Block* I, u32 width) const {
        if (a->op != Op::Add || a->ty != Ty::I64) return false;
        for (int s = 0; s < 2; ++s) {
            const Inst* inv = a->ops[s];
            const Inst* x = a->ops[1 - s];
            if (defined_in(inv)) continue;
            i64 st = 0;
            if (x == j) st = 1;
            else if (x->block == I && x->op == Op::Shl && x->ops[0] == j && x->ops[1]->is_const()
                     && x->ops[1]->imm < 8)
                st = i64{1} << x->ops[1]->imm;
            else if (x->block == I && x->op == Op::Mul && x->ops[0] == j && x->ops[1]->is_const()) st = x->ops[1]->imm;
            if (st >= i64(width)) return true;
        }
        return false;
    }

    bool disjoint(const Inst* a, const Inst* b) {
        bool r = (ai ? *ai : ai.emplace(m, f, true)).disjoint(a, b);
        if (eager && eager->disjoint(a, b) != r) [[unlikely]]
            fatal("internal: {}: an AliasInfo built at the first query answers differently", f.name);
        return r;
    }

    bool try_loop(Block* I) {
        CountedLoop c;
        if (I->insts.size() > max_inner || !counted_loop(I, c) || c.cmp->op != Op::Slt) return false;
        int self = int(c.back_idx);
        Block *H = c.pre, *Lt = c.exit;
        P = nullptr;
        if (H->preds.size() == 1 && H->succs.size() == 1 && H->insts.size() <= max_header) {
            Block* g = H->preds[0];
            if (g->succs.size() == 2 && g->succs[0] == H && g->succs[1] == Lt && g->terminator()->op == Op::CondBr)
                P = H, H = g;
        }
        if (H->insts.size() > max_header || Lt->preds.size() != (P ? 2u : 1u) || Lt->succs.size() != 2
            || H->preds.size() != 2)
            return false;
        Inst* lbr = Lt->terminator();
        if (lbr->op != Op::CondBr || Lt->succs[0] != H) return false;
        Block* E = Lt->succs[1];
        int hl = H->preds[0] == Lt ? 0 : H->preds[1] == Lt ? 1 : -1;
        if (hl < 0) return false;
        Block* pre = H->preds[1 - hl];
        if (pre->succs.size() != 1 || pre == E || E == H || E == I) return false;
        Inst* k = nullptr;
        for (Inst* i : H->phis()) {
            if (k) return false;
            k = i;
        }
        if (!k || (k->ty != Ty::I32 && k->ty != Ty::I64)) return false;
        Inst* kn = k->ops[hl];
        Inst* kc = lbr->ops[0];
        if (kn->op != Op::Add || kn->ops[0] != k || !kn->ops[1]->is_const(1) || kn->block != Lt)
            return false;
        if (kc->op != Op::Slt || kc->ops[0] != kn || kc->block != Lt) return false;
        bool tail = any_of(Lt->insts, [&](const Inst* i) { return i != kn && i != kc && i != lbr && i->op != Op::Const; });
        if (tail && !target_has_neon) return false;
        Inst* K = kc->ops[1];
        Inst *j = c.iv, *jn = c.next, *jc = c.cmp;
        accs.clear();
        for (Inst* i : I->phis())
            if (i != j) accs.push_back(i);
        bool reduce = !accs.empty();
        if (tail && !reduce) return false;
        in_l.assign(usize(f.next_id), 0);
        for (Block* b : {H, I, Lt, P})
            if (b)
                for (Inst* i : b->insts) in_l[i->id] = 1;
        if (P) {
            if (defined_in(H->terminator()->ops[0])) return false;
            for (Inst* i : P->insts)
                if (i->op == Op::Phi) return false;
        }
        if (defined_in(jc->ops[1]) || defined_in(j->ops[1 - self]) || defined_in(K)) return false;
        for (Inst* a : accs)
            if (a->ops.size() != 2 || a->ops[self]->block != I) return false;
        Vec<Inst*> stores, loads;
        checked.clear();
        guarded.clear();
        for (Block* b : {H, I, P, tail ? Lt : nullptr})
            if (b)
                for (Inst* i : b->insts) {
                    if (i->op == Op::Phi || i->op == Op::Br || i->op == Op::CondBr || i->op == Op::Const || i == kn || i == kc) continue;
                    if (i->op == Op::Load) loads.push_back(i);
                    else if (i->op == Op::Store && (b == I || reduce)) stores.push_back(i);
                    else if (has_side_effects(i->op) || i->op == Op::Alloca || is_vec_ty(i->ty)) return false;
                }
        if (stores.empty()) return false;
        for (Inst* s1 : stores)
            for (Inst* s2 : stores)
                if (s1 != s2 && s1->ops[0] != s2->ops[0] && !disjoint(s1->ops[0], s2->ops[0])) return false;
        if (reduce) {
            for (Inst* s : stores)
                if (i64 n = 0; !injective_in(s->ops[0], k, s->block == Lt ? Lt : H, ty_size(s->mem))
                    && !(target_has_neon && tail && stores.size() == 1 && s->block == Lt && step_in(s->ops[0], k, n) && n == i64(ty_size(s->mem))))
                    return false;
            for (Inst* l : loads)
                for (Inst* s : stores)
                    if (!(s->ops[0] == l->ops[0] && s->mem == l->mem) && !disjoint(s->ops[0], l->ops[0])) {
                        if (!target_has_neon || stores.size() != 1 || s->block != Lt) return false;
                        if (i64 n = 0; l->block == Lt) {
                            if (feeds(l, s->ops[0])) guarded.push_back(l);
                        } else if (!step_in(l->ops[0], k, n) || (n != 0 && n != i64(ty_size(l->mem)))) return false;
                        else guarded.push_back(l);
                    }
        }
        for (Inst* s : stores) {
            if (reduce) break;
            Inst* a = s->ops[0];
            if (depends_on_header(a, H, I) || !injective_in(a, j, I, ty_size(s->mem))) return false;
        }
        bool rmw = reduce;
        for (Inst* l : loads) {
            if (reduce) break;
            Inst* a = l->ops[0];
            bool same = any_of(stores, [&](const Inst* s) {
                return s->ops[0] == a && s->mem == l->mem;
            });
            if (same && l->block == I) {
                for (Inst* s : stores)
                    if (s->ops[0] != a && !disjoint(s->ops[0], a)) return false;
                rmw = true;
                continue;
            }
            if (std::all_of(stores.begin(), stores.end(), [&](Inst* s) { return disjoint(s->ops[0], a); })) continue;
            if (!affine(a, k, j)) return false;
            checked.push_back(l);
        }
        if (!rmw) return false;
        if (!checked.empty()) {
            if (jn->ops[1]->imm != 1) return false;
            for (Inst* s : stores)
                if (!affine(s->ops[0], k, j)) return false;
        }
        for (Block* b : f.blocks) {
            if (b == H || b == I || b == Lt || b == P) continue;
            for (Inst* i : b->insts)
                for (Inst* o : i->ops)
                    if (defined_in(o) && !(b == E && i->op == Op::Phi && o == kn)) return false;
        }
        bool wide = target_has_neon && reduce && any_of(accs, [](const Inst* a) {
            return a->ty == Ty::F64 || a->ty == Ty::I32;
        }) && std::ranges::all_of(loads, [&](const Inst* l) {
            i64 w = ty_size(l->mem), n = 0;
            return l->block != I
                || (step_in(l->ops[0], k, n) && (n == 0 || (n == w && (l->mem == Ty::F64 || l->mem == Ty::F32 || l->mem == Ty::I32))));
        }) && std::ranges::all_of(stores, [&](const Inst* t) {
            i64 n = 0;
            return step_in(t->ops[0], k, n) && n == i64(ty_size(t->mem));
        });
        if (tail && !wide) return false;
        inner_ = I;
        auto across = [&](const Inst* l) { i64 n = 0; return l->block == I && step_in(l->ops[0], k, n) && n; };
        if (!guarded.empty() && c.start->is_const() && c.bound->is_const() && c.bound->imm - c.start->imm <= 16
            && any_of(loads, [&](const Inst* l) { return l->mem == Ty::I64 && stores[0]->mem != Ty::I64; })) return false;
        if (!guarded.empty()
            && (none_of(loads, across) || !wide || !tail || !known_before(stores[0]->ops[0], I)
                || any_of(guarded, [&](const Inst* l) { return l->block != I && !known_before(l->ops[0], I); })))
            return false;
        if (target_has_neon && reduce && !wide && none_of(accs, [](const Inst* a) { return a->ty == Ty::F64; })) return false;
        auto row = [&](const Inst* i) {
            i64 n = 0;
            return i->block != I || ((i->mem == Ty::F64 || i->mem == Ty::F32) && step_in(i->ops[0], j, n) && n == i64(ty_size(i->mem)));
        };
        bool deep = target_has_neon && !reduce && stores.size() == 1 && row(stores[0]) && I->insts.size() <= 14 && std::ranges::all_of(loads, row)
            && std::ranges::count(loads, I, &Inst::block) == 2;
        transform({pre, H, I, Lt, E, k, kn, K, j, jn, jc, self, hl, wide || deep ? 4 : 2, wide});
        return true;
    }

    bool step_in(const Inst* v, const Inst* k, i64& n, i64 scale = 1, int depth = 0, const Block* in = nullptr) const {
        if (v == k) return n += scale, true;
        if (in ? v->block != in : !defined_in(v)) return true;
        if (depth > 8 || scale > 1 << 20) return false;
        switch (v->op) {
            case Op::Phi: return !in && !contains(accs, v);
            case Op::Add: return step_in(v->ops[0], k, n, scale, depth + 1, in) && step_in(v->ops[1], k, n, scale, depth + 1, in);
            case Op::Shl: return v->ops[1]->is_const() && v->ops[1]->imm < 20 && step_in(v->ops[0], k, n, scale << v->ops[1]->imm, depth + 1, in);
            case Op::Mul:
                return v->ops[1]->is_const() && v->ops[1]->imm > 0 && v->ops[1]->imm < 1 << 20
                    && step_in(v->ops[0], k, n, scale * v->ops[1]->imm, depth + 1, in);
            case Op::SExt: return v->ops[0] == k ? step_in(k, k, n, scale, depth + 1, in) : v->ops[0]->nsw && step_in(v->ops[0], k, n, scale, depth + 1, in);
            case Op::Const: return true;
            case Op::Load: {
                i64 moves = 0;
                return target_has_neon && !in && step_in(v->ops[0], k, moves, 1, depth + 1) && moves == 0;
            }
            default: return false;
        }
    }
    static bool feeds(const Inst* l, const Inst* v, int depth = 0) {
        return v == l || (depth < 8 && v->op != Op::Phi && any_of(v->ops, [&](const Inst* o) { return feeds(l, o, depth + 1); }));
    }

    Vec<Inst*> guarded;
    const Block* inner_ = nullptr;
    bool known_before(const Inst* v, const Block* I, int depth = 0) const {
        if (!defined_in(v) || (v->block != I && v->op == Op::Phi)) return true;
        return depth < 8 && !(v->block == I && (v->op == Op::Phi || v->op == Op::Load))
            && none_of(v->ops, [&](const Inst* o) { return !known_before(o, I, depth + 1); });
    }
    Inst* early(Inst* v, const Block* late, IRBuilder& b, ValueMap& m) {
        if (!defined_in(v) || (v->block != late && v->block != inner_) || v->op == Op::Phi) return m.get(v);
        OpList ops;
        for (Inst* o : v->ops) ops.push_back(early(o, late, b, m));
        Inst* n = b.make(v->op, v->ty);
        n->nsw = v->nsw, n->int_addr = v->int_addr, n->mem = v->mem, n->mem_signed = v->mem_signed;
        n->imm = v->imm;
        for (Inst* o : ops) add_operand(n, o);
        return n;
    }
    i64 lanes_span(const Inst* l, const Inst* k) const {
        i64 n = 0;
        step_in(l->ops[0], k, n);
        return i64(ty_size(l->mem)) * (n ? 4 : 1);
    }
    bool depends_on_header(const Inst* a, Block* H, Block* I) const {
        if (a->block == H || (P && a->block == P)) return true;
        if (a->block != I || a->op == Op::Phi) return false;
        for (const Inst* o : a->ops)
            if (depends_on_header(o, H, I)) return true;
        return false;
    }

    struct Nest {
        Block *pre, *header, *inner, *latch, *exit;
        Inst *k, *kn, *k_bound, *j, *jn, *jc;
        int self, hl, factor;
        bool wide;
    };
    void transform(const Nest& nest) {
        auto [pre, H, I, Lt, E, k, kn, K, j, jn, jc, self, hl, factor, wide] = nest;
        Ty kt = k->ty;
        Inst* k0 = k->ops[1 - hl];
        Block* H2 = f.new_block();
        Block* I2 = f.new_block();
        Block* L2 = f.new_block();
        Block* R = f.new_block();
        Block* C2 = guarded.empty() ? H2 : f.new_block();
        Block* V2 = guarded.empty() ? I2 : f.new_block();
        Inst *store_at = nullptr, *met = nullptr, *stored_to = nullptr;
        i64 stored = 0;
        Inst* pbr = pre->take_last();
        IRBuilder pb(f, pre);
        Inst* c0;
        if (factor == 2) {
            Inst* k01 = pb.make(Op::Add, kt, {k0, pb.constant(kt, 1)});
            k01->nsw = kn->nsw;
            touch(k01);
            c0 = pb.make(Op::Slt, Ty::I32, {k01, K});
        } else {
            Inst* some = pb.make(Op::Slt, Ty::I32, {k0, K});
            c0 = pb.make(Op::And, Ty::I32, {some, pb.make(Op::Uge, Ty::I32, {pb.make(Op::Sub, kt, {K, k0}), pb.constant(kt, factor)})});
        }
        Inst* kl = pb.make(Op::Sub, kt, {K, pb.constant(kt, factor - 1)});
        if (!checked.empty()) {
            Inst* j0 = j->ops[1 - self];
            Inst* N = jc->ops[1];
            Inst* nl = pb.make(Op::Sub, j->ty, {N, pb.constant(j->ty, 1)});
            Inst* jl = pb.make(Op::Select, j->ty, {pb.make(Op::Slt, Ty::I32, {nl, j0}), j0, nl});
            Inst* last = factor == 2 ? kl : pb.make(Op::Sub, kt, {K, pb.constant(kt, 1)});
            Vec<Inst*> stl, sth;
            for (Inst* i : I->insts)
                if (i->op == Op::Store) {
                    Inst *lo, *hi;
                    covered_bytes(i->ops[0], ty_size(i->mem), k, k0, last, j, j0, jl, pre, &lo, &hi);
                    stl.push_back(lo);
                    sth.push_back(hi);
                }
            for (Inst* l : checked) {
                Inst *lo, *hi;
                covered_bytes(l->ops[0], ty_size(l->mem), k, k0, last, j, j0, jl, pre, &lo, &hi);
                for (usize q = 0; q < stl.size(); ++q) {
                    Inst* sep = pb.make(
                        Op::Or, Ty::I32,
                        {pb.make(Op::Ule, Ty::I32, {hi, stl[q]}), pb.make(Op::Ule, Ty::I32, {sth[q], lo})}
                    );
                    c0 = pb.make(Op::And, Ty::I32, {c0, sep});
                }
            }
        }
        set_form(pbr, Op::CondBr, {c0});
        pre->append(pbr);
        pre->succs = {H2, H};
        H2->preds = {pre, L2};
        IRBuilder h2b(f, H2);
        Inst* k2 = h2b.make(Op::Phi, kt);
        Vec<ValueMap> at;
        for (int u = 0; u < factor; ++u) at.emplace_back(usize(f.next_id));
        ValueMap& m1 = at[0];
        m1.set(k, k2);
        for (int u = 1; u < factor; ++u) {
            Inst* kp = h2b.make(Op::Add, kt, {k2, h2b.constant(kt, u)});
            kp->nsw = kn->nsw;
            touch(kp);
            at[u].set(k, kp);
        }
        for (ValueMap& m : at)
            for (Inst* i : H->insts)
                if (i->op != Op::Phi && i != H->terminator()) clone_mapped(f, i, H2, m);
        Block* P2 = P ? f.new_block() : nullptr;
            auto conflict = [&](IRBuilder& b, bool inner) {
                Inst *hit = nullptr, *j0 = j->ops[1 - self], *last = nullptr;
                auto overlap = [&](Inst* lo, Inst* hi, i64 bytes) {
                    Inst* a = b.make(Op::Ult, Ty::I32, {lo, b.make(Op::Add, Ty::I64, {store_at, b.constant(Ty::I64, stored)})});
                    Inst* z = b.make(Op::Ult, Ty::I32, {store_at, b.make(Op::Add, Ty::I64, {hi, b.constant(Ty::I64, bytes)})});
                    a = b.make(Op::And, Ty::I32, {a, z});
                    hit = hit ? b.make(Op::Or, Ty::I32, {hit, a}) : a;
                };
                Vec<Inst*> left;
                for (Inst* l : guarded) {
                    i64 n = 0, bytes = lanes_span(l, k);
                    if (P && inner != (l->block == I || l->block == P)) left.push_back(l);
                    else if (l->block != I) {
                        Inst* a = early(l->ops[0], Lt, b, m1);
                        overlap(a, a, bytes);
                    } else if (step_in(l->ops[0], j, n, 1, 0, I)) {
                        if (!last) {
                            Inst* nl = b.make(Op::Sub, j->ty, {jc->ops[1], b.constant(j->ty, 1)});
                            last = b.make(Op::Select, j->ty, {b.make(Op::Slt, Ty::I32, {nl, j0}), j0, nl});
                        }
                        m1.set(j, j0);
                        Inst* lo = early(l->ops[0], Lt, b, m1);
                        m1.set(j, last), overlap(lo, early(l->ops[0], Lt, b, m1), bytes);
                    } else left.push_back(l);
                }
                guarded = std::move(left);
                return hit ? hit : b.constant(Ty::I32, 0);
            };
        if (!guarded.empty()) {
            const Inst* s = *std::ranges::find(Lt->insts, Op::Store, &Inst::op);
            stored_to = s->ops[0], store_at = early(stored_to, Lt, h2b, m1), stored = 4 * i64(ty_size(s->mem));
            h2b.end(P ? conflict(h2b, false) : conflict(h2b, true), H, C2);
            C2->preds = {H2};
        }
        IRBuilder c2b(f, C2);
        if (P2) {
            c2b.end(H->terminator()->ops[0], P2, L2);
            for (ValueMap& m : at)
                for (Inst* i : P->insts)
                    if (i != P->terminator()) clone_mapped(f, i, P2, m);
            IRBuilder pb2(f, P2);
            C2 == H2 ? pb2.end(nullptr, I2) : pb2.end(conflict(pb2, true), H, I2);
            P2->preds = {C2};
        } else {
            c2b.end(nullptr, I2);
        }
        I2->preds = {P2 ? P2 : C2, I2};
        Inst* j2 = IRBuilder(f, I2).make(Op::Phi, j->ty);
        for (ValueMap& m : at) m.set(j, j2);
        for (Inst* a : accs)
            for (ValueMap& m : at) m.set(a, IRBuilder(f, I2).make(Op::Phi, a->ty));
        if (!guarded.empty()) met = IRBuilder(f, I2).make(Op::Phi, Ty::I32);
        for (ValueMap& m : at) {
            if (&m != &m1) m.set(jn, m1.get(jn)), m.set(jc, m1.get(jc));
            for (Inst* i : I->insts)
                if (i->op != Op::Phi && i->op != Op::CondBr && (&m == &m1 || (i != jn && i != jc))) {
                    Inst* c = clone_mapped(f, i, I2, m);
                    i64 n = 0, u = &m - &m1;
                    if (wide && u && i->op == Op::Load && step_in(i->ops[0], k, n) && n)
                        set_operand(c, 0, IRBuilder(f).before(c).make(Op::Add, Ty::I64, {m1.get(i->ops[0]), IRBuilder(f).entry_const(Ty::I64, n * u)}));
                }
        }
        set_operands(j2, {j->ops[1 - self], m1.get(jn)});
        for (Inst* a : accs)
            for (ValueMap& m : at) set_operands(m.get(a), {m.get(a->ops[1 - self]), m.get(a->ops[self])});
        if (V2 != I2) {
            Inst* hits = met;
            i64 bytes = 0;
            for (const Inst* l : guarded) bytes = max(bytes, lanes_span(l, k));
            IRBuilder ib(f, I2);
            for (const Inst* l : guarded) {
                Inst* gap = ib.make(Op::Sub, Ty::I64,
                    {m1.get(l->ops[0]),
                        IRBuilder(f).before_terminator(C2).make(Op::Sub, Ty::I64, {store_at, IRBuilder(f).entry_const(Ty::I64, bytes - 1)})});
                hits = ib.make(Op::Or, Ty::I32, {hits, ib.make(Op::Ult, Ty::I32, {gap, IRBuilder(f).entry_const(Ty::I64, bytes - 1 + stored)})});
            }
            if (met) set_operands(met, {IRBuilder(f).entry_const(Ty::I32, 0), hits});
            IRBuilder vb(f, V2);
            Inst* hit = met ? hits : vb.constant(Ty::I32, 0);
            vb.end(hit, H, L2);
            V2->preds = {I2};
        }
        IRBuilder(f, I2).make(Op::CondBr, Ty::None, {m1.get(jc)});
        I2->succs = {I2, V2 == I2 ? L2 : V2};
        L2->preds = P2 ? BlockList{V2, C2} : BlockList{V2};
        IRBuilder l2b(f, L2);
        usize from_i = pred_index(Lt, I);
        for (Inst* p : Lt->phis())
            for (ValueMap& m : at) {
                if (store_at && !P2) {
                    m.set(p, m.get(p->ops[from_i]));
                    continue;
                }
                Inst* q = l2b.make(Op::Phi, p->ty, {m.get(p->ops[from_i])});
                if (P2) add_operand(q, m.get(p->ops[1 - from_i]));
                m.set(p, q);
            }
        for (ValueMap& m : at)
            for (Inst* i : Lt->insts)
                if (i->op != Op::Phi && i != kn && i != Lt->terminator() && i != Lt->terminator()->ops[0]) {
                    Inst* c = clone_mapped(f, i, L2, m);
                    if (store_at && (i->op == Op::Store || (i->op == Op::Load && i->ops[0] == stored_to)))
                        set_operand(c, 0,
                            IRBuilder(f).before(c).make(Op::Add, Ty::I64, {store_at, IRBuilder(f).entry_const(Ty::I64, stored / 4 * (&m - &m1))}));
                }
        Inst* k22 = l2b.make(Op::Add, kt, {k2, l2b.constant(kt, factor)});
        k22->nsw = kn->nsw;
        touch(k22);
        Inst* c2 = l2b.make(Op::Slt, Ty::I32, {k22, kl});
        l2b.make(Op::CondBr, Ty::None, {c2});
        L2->succs = {H2, R};
        set_operands(k2, {k0, k22});
        R->preds = {L2};
        IRBuilder rb(f, R);
        Inst* c3 = rb.make(Op::Slt, Ty::I32, {k22, K});
        rb.make(Op::CondBr, Ty::None, {c3});
        R->succs = {H, E};
        H->preds.push_back(R);
        add_operand(k, k22);
        if (C2 != H2)
            for (Block* b : {H2, P2, V2})
                if (b) H->preds.push_back(b), add_operand(k, k2);
        E->preds.push_back(R);
        usize el = pred_index(E, Lt);
        for (Inst* phi : E->phis()) {
            Inst* v = phi->ops[el];
            add_operand(phi, v == kn ? k22 : v);
        }
    }
};

}

bool unroll_and_jam(const Module& m, Function& f) {
    if (none_of(f.blocks, [](const Block* b) {
            return contains(b->succs, b) && any_of(b->insts, [](const Inst* i) {
                return i->op == Op::Store || (target_has_neon && i->op == Op::Phi && (i->ty == Ty::F64 || i->ty == Ty::I32));
            });
        }))
        return false;
    compute_rpo(f);
    Jam jam{f, m, {}};
    if (verify_memos()) [[unlikely]]
        jam.eager.emplace(m, f);
    usize n = f.blocks.size();
    Vec<Block*> blocks(f.blocks.begin(), f.blocks.begin() + n);
    bool changed = false;
    for (Block* b : blocks)
        if (jam.try_loop(b)) {
            changed = true;
            if (!target_has_neon) break;
            jam.ai.reset(), jam.eager.reset();
            compute_rpo(f);
            if (verify_memos()) [[unlikely]]
                jam.eager.emplace(m, f);
        }
    return changed;
}

}
