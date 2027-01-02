// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "ir/cfg.h"
#include "ir/facts.h"
#include "ir/loop_driver.h"
#include "ir/neon_vops.h"
#include "ir/passes.h"
#include "ir/util.h"
#include "ir/x86_vops.h"

namespace Ftl::IR {
namespace {

constexpr int unroll = 2;

struct RestLoop {
    Block *body, *trip, *apart, *full;
};
static bool shares_checks(const Function& f, const CountedLoop& c, const RestLoop* r) {
    if (!r || c.pre->succs.size() != 1 || !contains(c.pre->preds, r->trip) || !contains(c.pre->preds, r->full)
        || (r->apart && !contains(c.pre->preds, r->apart)))
        return false;
    for (const Block* b : f.blocks)
        for (const Inst* i : b->insts)
            for (const Inst* o : i->ops)
                if (o->op == Op::Phi && o->block == c.pre && (i->op != Op::Phi || b != c.body)) return false;
    return true;
}
static void add_scalar_entry(Block* b, Block* from, usize like) {
    b->preds.push_back(from);
    for (Inst* phi : b->phis()) add_operand(phi, phi->ops[like]);
}
static void skip_rest(const CountedLoop& c, Block* from) {
    usize k = pred_index(c.pre, from);
    c.body->preds.push_back(from);
    for (Inst* phi : c.body->phis()) {
        Inst* o = phi->ops[c.pre_idx];
        add_operand(phi, o->op == Op::Phi && o->block == c.pre ? o->ops[k] : o);
    }
    remove_pred(c.pre, from);
    from->succs.replace(c.pre, c.body);
}

static void enter_rest(Function& f, const CountedLoop& c, Block* full, Block* g, Block* v, Block* m, i64 least) {
    Block *h = c.pre, *b = c.body;
    usize from = pred_index(h, full), like = pred_index(b, g);
    Inst* t = h->terminator();
    IRBuilder hb = IRBuilder(f).before_terminator(h);
    Inst* left = hb.make(Op::Sub, Ty::I64, {c.bound, c.start});
    Inst* enough = hb.make(Op::Sge, Ty::I32, {left, hb.entry_const(Ty::I64, least)});
    set_form(t, Op::CondBr, {enough});
    h->succs = {g, b};
    add_scalar_entry(b, h, like);
    remove_pred(b, g);
    set_form(g->terminator(), Op::Br, {});
    g->succs = {v};
    Vec<Pair<Inst*, Inst*>> at;
    for (Inst* p : h->phis()) {
        Inst* x = f.new_inst(Op::Phi, p->ty);
        x->mem = p->mem;
        x->ops.push_back(p), x->ops.push_back(p->ops[from]);
        at.push_back({p, x});
    }
    for (Block* k : {g, v, m})
        for (Inst* i : k->insts)
            for (usize n = 0; n < i->ops.size(); ++n)
                for (auto [p, x] : at)
                    if (i->ops[n] == p) {
                        set_operand(i, n, x);
                        break;
                    }
    for (usize n = 0; n < at.size(); ++n) g->insert_at(n, at[n].second);
    g->preds.push_back(full);
    full->succs.replace(h, g);
    remove_pred(h, full);
}

static void pair_vector_accesses(Block* v) {
    auto place = [](const Inst* i) -> Pair<const Inst*, i64> {
        const Inst* a = i->ops[0];
        return a->op == Op::Add && a->ops[1]->is_const() ? Pair<const Inst*, i64>{a->ops[0], a->ops[1]->imm} : Pair<const Inst*, i64>{a, 0};
    };
    auto same = [](const Inst* a, const Inst* b) {
        return a == b || (a->op == b->op && (a->op == Op::Add || a->op == Op::Sub) && a->ops[0] == b->ops[0] && a->ops[1] == b->ops[1]);
    };
    auto quad = [](const Inst* i) { return (i->op == Op::Load || i->op == Op::Store) && ty_size(i->mem) == 16; };
    Vec<Inst*> in = v->insts, out;
    Vec<Pair<Inst*, Inst*>> pairs;
    Vec<const Inst*> taken, placed;
    for (usize k = 0; k < in.size(); ++k) {
        if (!quad(in[k]) || contains(taken, in[k])) continue;
        auto [base, off] = place(in[k]);
        for (usize j = k + 1; j < in.size(); ++j)
            if (quad(in[j]) && in[j]->op == in[k]->op && !contains(taken, in[j])) {
                auto [p, at] = place(in[j]);
                if (!same(p, base) || (at != off + 16 && at != off - 16)) continue;
                pairs.push_back({in[k], in[j]}), taken.push_back(in[k]), taken.push_back(in[j]);
                break;
            }
    }
    auto push = [&](Inst* i) {
        if (contains(placed, i)) return;
        placed.push_back(i), out.push_back(i);
    };
    for (Inst* i : in) {
        const Pair<Inst*, Inst*>* p = nullptr;
        for (const auto& q : pairs)
            if (q.first == i || q.second == i) p = &q;
        if (p && i->op == Op::Load) {
            if (i != p->first) continue;
            Inst* a = p->second->ops[0];
            if (a->block == v && (a->op == Op::Add || a->op == Op::Sub)) {
                if (Inst* b = a->ops[0]; b->block == v && (b->op == Op::Add || b->op == Op::Sub)) push(b);
                push(a);
            }
            push(i), push(p->second);
        } else if (p) {
            if (i == p->second) push(p->first), push(i);
        } else {
            push(i);
        }
    }
    v->set_insts(std::move(out));
}

static Inst* guard_walk(Function& f, Block* g, const CountedLoop& c, Inst* ok) {
    const bool address = any_of(c.body->insts, [&](const Inst* i) {
        return (i->op == Op::Load || i->op == Op::Store) && base_offset(i->ops[0]).base == c.iv;
    });
    return address ? ok : guard_trip_wrap(f, g, ok, c.bound, c.start);
}

i64 extension_bytes(const Inst* i) { return i->op == Op::ZExt8 || i->op == Op::SExt8 ? 1 : i->op == Op::ZExt16 || i->op == Op::SExt16 ? 2 : 0; }

class FloatVectorizer : public LoopDriver<FloatVectorizer> {
    friend LoopDriver<FloatVectorizer>;
    static constexpr const char* facts_name = "float lanes";

   public:
    FloatVectorizer(Function& f, bool wide, bool zmm, bool fma, Vec<RestLoop>* rest = nullptr, const RestLoop* whole = nullptr)
        : f_(f), wide_(wide), zmm_(zmm), fma_(fma), single_(whole), rest_(rest), whole_(whole) {}

   private:
    static i64 cmppd_pred(Op op, bool negated) {
        switch (op) {
            case Op::FEq: return negated ? 0x04 : 0x00;
            case Op::FNe: return negated ? 0x00 : 0x04;
            case Op::FLt: return negated ? 0x05 : 0x01;
            case Op::FLe: return negated ? 0x06 : 0x02;
            case Op::FGt: return negated ? 0x0A : 0x0E;
            default: return negated ? 0x09 : 0x0D;
        }
    }
    Function& f_;
    IRBuilder ib_{f_};
    i64 lanes_ = 0;
    i64 steps_ = 0;
    int unroll_ = unroll;
    i64 shift_ = 3;
    bool wide_, zmm_, fma_, single_;
    Vec<RestLoop>* rest_;
    const RestLoop* whole_;
    Ty vt_ = Ty::None;
    bool f32_ = false, mixed_ = false;
    bool unsigned_ = false;
    bool walk_ = false;
    bool rev_ = false;
    Vec<Inst*> stores_;
    static constexpr usize max_uni_bases = 4;
    Vec<Inst*> uni_loads_, uni_bases_;
    bool is_uni(const Inst* i) const { return contains(uni_loads_, i); }
    struct Count {
        Inst* phi;
        Inst* upd;
        Inst* z;
        Inst* cmp;
    };
    Vec<Count> counts_;
    bool count_part(const Inst* i) const {
        for (const Count& k : counts_)
            if (i == k.phi || i == k.upd || i == k.z || i == k.cmp) return true;
        return false;
    }
    struct Sum {
        Inst* phi;
        Inst* add;
        Inst* upd;
        Inst* x;
    };
    Vec<Sum> sums_;
    bool sum_part(const Inst* i) const {
        for (const Sum& s : sums_)
            if (i == s.phi || i == s.add || i == s.upd) return true;
        return false;
    }
    static bool int_lane_op(const Inst* i) {
        if (!target_has_neon || i->ty != Ty::I32) return false;
        bool shift = i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar;
        return i->op == Op::Add || i->op == Op::Sub || i->op == Op::Mul || i->op == Op::And || i->op == Op::Or || i->op == Op::Xor
            || (shift && i->ops[1]->is_const() && i->ops[1]->imm >= 0 && i->ops[1]->imm < 32);
    }
    static bool is_small(const Inst* i) {
        return target_has_neon && i->op == Op::Load && i->ty == Ty::I32 && (i->mem == Ty::I8 || i->mem == Ty::I16);
    }
    static bool unsigned_source(const Inst* i) {
        return target_has_neon && i->op == Op::ZExt && i->ty == Ty::I64 && i->ops[0]->op == Op::Load && i->ops[0]->mem == Ty::I32;
    }
    static bool small_source(const Inst* i) {
        bool ext = (i->op == Op::ZExt || i->op == Op::SExt) && i->ty == Ty::I64;
        return ext ? is_small(i->ops[0]) && (i->op == Op::SExt || !i->ops[0]->mem_signed) : is_small(i);
    }
    bool small_address(Inst* a, Inst* iv, Block* body, i64 shift, Inst** base) const {
        IndexAddr d = decompose(a, iv, body);
        return target_has_neon && f32_ && !walk_ && !rev_ && d.take(d.fwd(shift), base);
    }
    static bool is_choice(Op op) { return op == Op::FMin || op == Op::FMax || op == Op::FMinNum || op == Op::FMaxNum; }
    struct ShortStore {
        const Inst *store, *ext, *conv;
        Inst* x;
        bool cut, uns;
        const Inst *low = nullptr, *high = nullptr;
    };
    Vec<ShortStore> shorts_;
    void find_short_stores(const Block* b) {
        shorts_.clear();
        if constexpr (!target_has_neon) return;
        for (const Inst* i : b->insts) {
            if (i->op != Op::Store || (i->mem != Ty::I8 && i->mem != Ty::I16)) continue;
            const Inst *v = i->ops[1], *e = nullptr;
            if (extension_bytes(v) >= i64(ty_size(i->mem))) e = v, v = v->ops[0];
            if (v->op != Op::FToSI || v->ty != Ty::I32 || v->block != b || uses_in(b, v) != 1 || (e && (e->block != b || uses_in(b, e) != 1))) continue;
            ShortStore n{i, e, v, v->ops[0], false, false};
            const Inst *p = n.x, *q = p->ops.size() == 2 ? p->ops[1] : nullptr;
            if (q && ((p->op == Op::FMax && q->op == Op::FMin) || (p->op == Op::FMin && q->op == Op::FMax)) && p->ops[0]->op == Op::FConst
                && q->ops[0]->op == Op::FConst && p->block == b && q->block == b && uses_in(b, p) == 1 && uses_in(b, q) == 1) {
                f64 lo = p->ops[0]->fimm, hi = q->ops[0]->fimm, half = f64(i64{1} << (8 * ty_size(i->mem) - 1));
                if (p->op == Op::FMin) std::swap(lo, hi);
                n.uns = lo == 0 && hi == 2 * half - 1;
                if (n.uns || (lo == -half && hi == half - 1)) n.cut = true, n.low = p, n.high = q, n.x = q->ops[1];
            }
            shorts_.push_back(n);
        }
    }
    const ShortStore* short_part(const Inst* i) const {
        for (const ShortStore& n : shorts_)
            if (i == n.ext || i == n.conv || i == n.low || i == n.high) return &n;
        return nullptr;
    }
    const ShortStore* short_store(const Inst* i) const {
        for (const ShortStore& n : shorts_)
            if (i == n.store) return &n;
        return nullptr;
    }
    bool int_lanes() const { return target_has_neon && !f32_ && !walk_ && !rev_; }
    static bool extreme(Op op) { return target_has_neon && (op == Op::FMinNum || op == Op::FMaxNum); }
    bool is_ramp(const Inst* i, const Inst* iv) const {
        if (i->op == Op::Add && i->ops[1]->is_const()) i = i->ops[0];
        return i->op == Op::Trunc && i->ty == Ty::I32 && i->ops[0] == iv && vt_ == Ty::V256 && !walk_ && !rev_ && !arms_.arm
            && any_of(iv->block->insts, [](const Inst* x) { return x->ty == Ty::F32 || x->ty == Ty::F64; });
    }
    bool match_sum(Inst* phi, Block* b, const CountedLoop& c) {
        Inst* u = phi->ops[c.back_idx];
        Inst* a = f32_ && u->op == Op::FRound32 ? u->ops[0] : u;
        if (arms_.arm || zmm_ || phi->ty != Ty::F64 || u->block != b || a->block != b || (a->op != Op::FAdd && !extreme(a->op))
            || ((a != u) != f32_ && !extreme(a->op)) || (extreme(a->op) && unroll_ != unroll) || (a->ops[0] == phi) == (a->ops[1] == phi))
            return false;
        sums_.push_back({phi, a, u, a->ops[a->ops[0] == phi ? 1 : 0]});
        return true;
    }
    bool match_counts(Block* b, const CountedLoop& c) {
        counts_.clear();
        sums_.clear();
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv || match_sum(i, b, c)) continue;
            if (arms_.arm || f32_ || !wide_ || zmm_ || i->ty != Ty::I64) return false;
            Inst* u = i->ops[c.back_idx];
            Inst *z, *cm;
            if (u->block == b && u->op == Op::Select && u->ops[2] == i) {
                z = u->ops[1];
                cm = u->ops[0];
                if (z->op != Op::Add || z->block != b || z->ty != Ty::I64 || z->ops[0] != i || !z->ops[1]->is_const(1))
                    return false;
            } else {
                if (u->block != b || u->op != Op::Add || u->ty != Ty::I64 || (u->ops[0] == i) == (u->ops[1] == i))
                    return false;
                z = u->ops[u->ops[0] == i ? 1 : 0];
                if (z->op != Op::ZExt || z->block != b) return false;
                cm = z->ops[0];
            }
            if (cm->block != b || cm->op < Op::FEq || cm->op > Op::FGe || cm->ops[0]->ty != Ty::F64) return false;
            counts_.push_back({i, u, z, cm});
        }
        for (const Sum& k : sums_)
            if (used_outside_block(k.phi) || (k.add != k.upd && used_outside_block(k.add))) return false;
        for (const Count& k : counts_)
            if (used_outside_block(k.phi) || used_outside_block(k.z) || used_outside_block(k.cmp)) return false;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) {
                for (const Sum& k : sums_)
                    if ((o == k.phi && i != k.add) || (o == k.add && i != k.upd && k.add != k.upd)
                        || (o == k.upd && i != k.phi))
                        return false;
                for (const Count& k : counts_)
                    if ((o == k.phi && i != k.upd && i != k.z) || (o == k.z && i != k.upd)
                        || (o == k.cmp && i != k.z && i != k.upd) || (o == k.upd && i != k.phi))
                        return false;
            }
        return true;
    }

    void set_lanes(bool f32) {
        f32_ = f32;
        shift_ = f32 ? 2 : 3;
        vt_ = f32 ? (wide_ || zmm_ ? Ty::V256 : Ty::V128) : zmm_ ? Ty::V512 : wide_ ? Ty::V256 : Ty::V2F64;
        lanes_ = (f32 ? 4 : 2) * (zmm_ ? (f32 ? 2 : 4) : wide_ ? 2 : 1);
        steps_ = lanes_ * unroll_;
    }

   public:
    static Inst* abs_source(Inst* i, bool f32, Inst* pieces[5]) {
        int n = 0;
        if (f32) {
            if (i->op != Op::FExt || i->ty != Ty::F64) return nullptr;
            i = i->ops[0];
            pieces[n++] = i;
        }
        Ty ft = f32 ? Ty::F32 : Ty::F64, it = f32 ? Ty::I32 : Ty::I64;
        if (i->op != Op::Bitcast || i->ty != ft || i->ops[0]->op != Op::And || i->ops[0]->ty != it) return nullptr;
        Inst* a = i->ops[0];
        Inst* x = a->ops[0];
        Inst* m = a->ops[1];
        if (x->op == Op::Const) std::swap(x, m);
        if (m->op != Op::Const || m->imm != (f32 ? INT32_MAX : INT64_MAX) || x->op != Op::Bitcast || x->ty != it
            || x->ops[0]->ty != ft)
            return nullptr;
        pieces[n++] = a;
        pieces[n++] = x;
        x = x->ops[0];
        if (f32) {
            if (x->op != Op::FTrunc || x->ops[0]->ty != Ty::F64) return nullptr;
            pieces[n++] = x;
            x = x->ops[0];
        }
        pieces[n] = nullptr;
        return x;
    }

   private:
    bool match(Block* b, CountedLoop& c) {
        clear_offsets();
        mixed_ = false;
        bool ok = match_offsets(b, c);
        if (!ok) undo_offsets(b);
        if (!ok && target_has_neon && !arms_.arm && !single_
            && any_of(b->insts, [](const Inst* i) { return (i->op == Op::Load || i->op == Op::Store) && i->mem == Ty::F32; })) {
            const char* why = refused_;
            const Inst* at = refused_at_;
            mixed_ = true;
            if (!(ok = match_offsets(b, c))) undo_offsets(b), refused_ = why, refused_at_ = at;
        }
        return ok;
    }
    bool match_offsets(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c)) return false;
        refused_ = counter_refusal;
        Inst* t = b->terminator();
        Inst* cmp = c.cmp;
        unsigned_ = cmp->op == Op::Ult;
        walk_ = cmp->op == Op::Ne;
        if (c.next->ty != Ty::I64 || (walk_ ? c.step != 4 && c.step != 8 : c.step != 1)) return false;
        if (c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound)) return false;
        bool floats = false, f32 = false;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && (i->mem == Ty::F32 || i->mem == Ty::F64)) {
                floats = true, f32 = i->mem == Ty::F32 && !mixed_;
                break;
            }
        if (!arms_.arm && floats) offset_addresses(b, c);
        stores_.clear();
        uni_loads_.clear(), uni_bases_.clear();
        InstMap<u8> vec(f_), local(f_);
        for (Inst* i : b->insts) local[i] = 1;
        unroll_ = single_ ? 1 : unroll;
        bool carried = false, rmw = false;
        for (Inst* i : b->insts) {
            carried |= i->op == Op::Phi && i != c.iv;
            if (i->op == Op::Store)
                for (Inst* l : b->insts) rmw |= l->op == Op::Load && l->ops[0] == i->ops[0];
        }
        if (rmw && !carried && !target_has_neon) unroll_ = 1;
        if (target_has_neon && std::ranges::count(b->insts, Op::Load, &Inst::op) > 12) unroll_ = 1;
        set_lanes(f32);
        bool short_trip = c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < steps_;
        if (short_trip && unroll_ > 1) unroll_ = 1, set_lanes(f32);
        if (short_trip && const_span(c.start, c.bound) < steps_) return false;
        if (walk_ && c.next->ops[1]->imm != 1 << shift_) return false;
        rev_ = false;
        if (!walk_)
            for (Inst* i : b->insts)
                if ((i->op == Op::Load || i->op == Op::Store) && decompose(i->ops[0], c.iv, b).rev) {
                    rev_ = true;
                    break;
                }
        refused_ = "a value carried across iterations (float lanes take match counts and in-order sums: not reordered)";
        if (!match_counts(b, c) || (rev_ && (!sums_.empty() || arms_.arm))) return false;
        refused_ = "an operation or access without a float lane form (accesses: a[i] of the lane type)";
        Ty mem = f32 ? Ty::F32 : Ty::F64;
        auto indexed = [&](Inst* a, Inst** base) { return address(a, c.iv, b, base); };
        find_short_stores(b);
        if (!shorts_.empty() && (!f32 || walk_ || rev_ || unroll_ != unroll || arms_.arm)) return false;
        InstMap<u8> rounded_to_float(f_);
        InstMap<u8> int32_lane(f_), int64_lane(f_), narrowed(f_);
        InstMap<u8> abs_piece(f_), uses(f_);
        bool any_abs = false;
        for (Inst* i : b->insts) {
            Inst* ps[5];
            if (abs_source(i, f32, ps)) {
                for (Inst** p = ps; *p; ++p) abs_piece[(*p)->id] = 1;
                any_abs = true;
            }
        }
        if (any_abs) {
            for (Inst* i : b->insts)
                for (Inst* o : i->ops)
                    if (o->id < i32(uses.size()) && uses[o] < 2) ++uses[o];
            for (Inst* i : b->insts)
                if (abs_piece[i] && uses[i] != 1) return false;
        }
        if constexpr (!target_has_x86_vector_ops)
            if ((!target_has_neon && (rev_ || any_abs)) || (arms_.arm && (!target_has_neon || arms_.both)) || !counts_.empty()
                || (!target_has_neon && !sums_.empty()))
                return false;
        auto vec_or_invariant = [&](Inst* v) {
            return vec[v] || ((!local[v] || is_uni(v)) && v->ty == Ty::F64 && (!f32 || is_float_exact(v)));
        };
        for (Inst* i : b->insts) {
            if (i == c.iv || i == c.next || i == cmp || i == t || arm_of(i) == 4) continue;
            refused_at_ = i;
            if (short_part(i)) continue;
            if (const ShortStore* n = short_store(i)) {
                Inst *base, *from;
                if (!vec[n->x] || !small_address(i->ops[0], c.iv, b, i->mem == Ty::I16, &base)) return false;
                for (usize k = b->index_of(i); k < b->insts.size(); ++k)
                    if (Inst* l = b->insts[k]; l->op == Op::Load
                        && (is_small(l) ? small_address(l->ops[0], c.iv, b, l->mem == Ty::I16, &from) : indexed(l->ops[0], &from)) && from == base)
                        return false;
                stores_.push_back(i);
                continue;
            }
            if (target_has_neon && arm_of(i) && (i->op == Op::Load || i->op == Op::Store)) return false;
            if constexpr (!target_has_x86_vector_ops)
                if ((i->op != Op::Shl && i->op != Op::Add && i->op != Op::Sub && !(f32 && i->op == Op::FRound32) && !sum_part(i)
                        && !(int_lanes() && (int_lane_op(i) || i->op == Op::Trunc || i->op == Op::SIToF || (mixed_ && i->op == Op::FRound32)))
                        && !(f32 && target_has_neon && i->op == Op::Trunc) && !(arms_.arm && (is_fcompare(i->op) || i->op == Op::Select))
                        && !abs_piece[i] && !(any_abs && (i->op == Op::Bitcast || i->op == Op::FExt))
                        && !(f32 && target_has_neon
                            && (i->op == Op::FExt || i->op == Op::FTrunc || i->op == Op::SIToF || i->op == Op::FToSI || small_source(i)
                                || unsigned_source(i)))
                        && !target_vector_op(i->op, f32 ? Ty::V128 : Ty::V2F64, mem))
                    || (i->op == Op::Load && (i->ty != Ty::F64 || i->mem != mem)
                        && !(
                            target_has_neon && (i->mem == Ty::I32 || i->mem == Ty::I64 || (mixed_ && i->mem == Ty::F32) || (f32 && small_source(i)))))
                    || (i->op == Op::Store && i->mem != mem && !(target_has_neon && ((f32 && i->mem == Ty::I32) || (mixed_ && i->mem == Ty::F32)))))
                    return false;
            if (count_part(i)) {
                if (i->op >= Op::FEq && i->op <= Op::FGe
                    && (!vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])
                        || (!vec[i->ops[0]] && !vec[i->ops[1]])))
                    return false;
                continue;
            }
            if (sum_part(i)) continue;
            Inst* base;
            if (any_abs) {
                if (abs_piece[i]) continue;
                Inst* ps[5];
                if (Inst* x = abs_source(i, f32, ps)) {
                    if (!vec[x] || !(wide_ || zmm_ || target_has_neon)) return false;
                    vec[i] = 1;
                    continue;
                }
            }
            if (is_fcompare(i->op)) {
                if ((i != arms_.cond && i != arms_.cond2) || i->ops[0]->ty != Ty::F64 || !vec_or_invariant(i->ops[0])
                    || !vec_or_invariant(i->ops[1]) || (!vec[i->ops[0]] && !vec[i->ops[1]]))
                    return false;
                continue;
            }
            if (is_ramp(i, c.iv) || (int_lanes() && (int_lane_op(i) || (i->op == Op::Trunc && i->ops[0] == c.iv && i->ty == Ty::I32)))) {
                if (int_lanes() && i->op != Op::Trunc) {
                    bool any = false;
                    for (usize k = 0; k < 2; ++k) {
                        const Inst* o = i->ops[k];
                        any |= int32_lane[o] != 0;
                        if (!int32_lane[o] && (local[o] || o->ty != Ty::I32)) return false;
                    }
                    if (!any) return false;
                }
                int32_lane[i] = 1;
                continue;
            }
            switch (i->op) {
                case Op::Phi:
                    refused_ = "a value carried across iterations (float lanes take no other reduction: not reordered)";
                    return false;
                case Op::Shl:
                    if (walk_ || i->ops[0] != c.iv || !i->ops[1]->is_const()
                        || (i->ops[1]->imm != shift_ && !(i->ops[1]->imm == 2 && half_ok()) && !(target_has_neon && f32 && i->ops[1]->imm == 1)))
                        return false;
                    continue;
                case Op::Add:
                    if (!indexed(i, &base) && !half_address(i, c.iv, b, &base) && !small_address(i, c.iv, b, 0, &base)
                        && !small_address(i, c.iv, b, 1, &base))
                        return false;
                    continue;
                case Op::Sub:
                    if (!rev_ || !indexed(i, &base)) return false;
                    continue;
                case Op::Select:
                    if (!arms_.arm || i->ty != Ty::F64 || i->ops[0] != (arms_.both ? arms_.both : arms_.cond)
                        || !vec_or_invariant(i->ops[1])
                        || !vec_or_invariant(i->ops[2]))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::ZExt:
                case Op::SExt:
                    if (!f32 || !(small_source(i) || unsigned_source(i)) || !int32_lane[i->ops[0]]) return false;
                    int32_lane[i] = 1;
                    continue;
                case Op::SIToF:
                    if (int_lanes() && int64_lane[i->ops[0]] && i->ty == Ty::F64) {
                        vec[i] = 1;
                        continue;
                    }
                    if (int_lanes() && i->ops[0] == c.iv && i->ty == Ty::F64) {
                        vec[i] = 1;
                        continue;
                    }
                    if (!f32 && i->ty == Ty::F64 && int32_lane[i->ops[0]]) {
                        vec[i] = 1;
                        continue;
                    }
                    if (!f32 || (i->ty != Ty::F64 && i->ty != Ty::F32) || !int32_lane[i->ops[0]]) return false;
                    (small_source(i->ops[0]) ? vec : rounded_to_float)[i] = 1;
                    continue;
                case Op::Trunc:
                    if (f32 && target_has_neon && !walk_ && !rev_ && i->ops[0] == c.iv && i->ty == Ty::I32) {
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (i->ty != Ty::I32 || i->ops[0]->op != Op::FToSI || !int32_lane[i->ops[0]]) return false;
                    int32_lane[i] = 1;
                    continue;
                case Op::FToSI:
                    if (f32 && wide_ && !zmm_ && i->ty == Ty::I64 && i->nsw && vec[i->ops[0]] && uses_in(b, i) == 1
                        && any_of(b->insts, [&](const Inst* x) { return x->ops.size() && x->ops[0] == i && x->op == Op::Trunc; })) {
                        int32_lane[i] = 1;
                        continue;
                    }
                    if ((!f32 && (!half_ok() || target_has_neon)) || i->ty != Ty::I32 || !vec[i->ops[0]]) return false;
                    int32_lane[i] = 1;
                    continue;
                case Op::FExt:
                    if (!f32 || !(i->ops[0]->op == Op::FFma ? vec[i->ops[0]]
                                  : i->ops[0]->op == Op::SIToF && (rounded_to_float[i->ops[0]] || (target_has_neon && vec[i->ops[0]]))))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::FTrunc:
                    if (!f32 || !(vec[i->ops[0]] || !local[i->ops[0]])) return false;
                    vec[i] = 1;
                    continue;
                case Op::FFma:
                    if (i->ty != (f32 ? Ty::F32 : Ty::F64) || !(vt_ == Ty::V512 || (vt_ == Ty::V256 && fma_) || target_has_neon))
                        return false;
                    for (Inst* o : i->ops)
                        if (!vec[o] && (local[o] || o->ty != i->ty)) return false;
                    vec[i] = 1;
                    continue;
                case Op::Load:
                    if (int_lanes() && i->ty == Ty::I64 && i->mem == Ty::I64 && indexed(i->ops[0], &base)) {
                        int64_lane[i] = 1;
                        continue;
                    }
                    if (mixed_ && i->mem == Ty::F32) {
                        if (unroll_ != unroll || i->ty != Ty::F64 || !half_address(i->ops[0], c.iv, b, &base)) return false;
                        vec[i] = 1;
                        continue;
                    }
                    if (f32 && i->ty == Ty::I32 && i->mem == Ty::I32 && !arm_of(i) && indexed(i->ops[0], &base)) {
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (is_small(i) && f32) {
                        if (arm_of(i) || !small_address(i->ops[0], c.iv, b, i->mem == Ty::I16, &base)) return false;
                        for (Inst* st : b->insts)
                            if (Inst* sb; st->op == Op::Store && indexed(st->ops[0], &sb) && sb == base) return false;
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (target_has_neon && !f32 && i->ty == Ty::I32 && unroll_ != unroll) return false;
                    if (i->ty == Ty::I32 && i->mem == Ty::I32 && !arm_of(i) && half_address(i->ops[0], c.iv, b, &base)) {
                        for (Inst* st : b->insts)
                            if (Inst* sb; st->op == Op::Store && indexed(st->ops[0], &sb) && sb == base) return false;
                        int32_lane[i] = 1;
                        continue;
                    }
                    if (i->ty == Ty::F64 && i->mem == mem && !local[i->ops[0]] && !arm_of(i) && !walk_ && !rev_) {
                        uni_loads_.push_back(i);
                        add_once(uni_bases_, base_offset(i->ops[0]).base);
                        if (uni_bases_.size() > max_uni_bases) return false;
                        continue;
                    }
                    if (i->ty != Ty::F64 || i->mem != mem || !indexed(i->ops[0], &base))
                        return false;
                    vec[i] = 1;
                    continue;
                case Op::Store:
                    if (mixed_ && i->mem == Ty::F32) {
                        Inst *x = i->ops[1], *from;
                        if (unroll_ != unroll || !half_address(i->ops[0], c.iv, b, &base)
                            || !(narrowed[x] || (x->block == b && x->op == Op::Load && x->mem == Ty::F32)))
                            return false;
                        for (usize k = b->index_of(i); k < b->insts.size(); ++k)
                            if (Inst* l = b->insts[k]; l->op == Op::Load && half_address(l->ops[0], c.iv, b, &from) && from == base) return false;
                        stores_.push_back(i);
                        continue;
                    }
                    if (f32 && i->mem == Ty::I32 && int32_lane[i->ops[1]] && !arm_of(i) && indexed(i->ops[0], &base)) {
                        stores_.push_back(i);
                        continue;
                    }
                    if (!f32 && i->mem == Ty::I32 && int32_lane[i->ops[1]] && !arm_of(i)
                        && half_address(i->ops[0], c.iv, b, &base)) {
                        stores_.push_back(i);
                        continue;
                    }
                    if (i->mem != mem || !indexed(i->ops[0], &base) || !vec_or_invariant(i->ops[1])
                        || (i->ops[1]->ty != Ty::F64 && !(f32 && vec[i->ops[1]])))
                        return false;
                    stores_.push_back(i);
                    continue;
                case Op::FSqrt:
                    if (i->ty != Ty::F64 || !vec_or_invariant(i->ops[0])) return false;
                    if (f32) {
                        rounded_to_float[i] = 1;
                        continue;
                    }
                    vec[i] = 1;
                    continue;
                case Op::FRound:
                    if (!target_has_neon || i->ty != Ty::F64 || !vec[i->ops[0]]) return false;
                    vec[i] = 1;
                    continue;
                case Op::FNeg:
                    if (!(wide_ || zmm_ || target_has_neon) || i->ty != Ty::F64 || !vec[i->ops[0]]) return false;
                    vec[i] = 1;
                    continue;
                case Op::FAdd:
                case Op::FSub:
                case Op::FMul:
                case Op::FDiv:
                case Op::FMin:
                case Op::FMax:
                case Op::FMinNum:
                case Op::FMaxNum:
                    if (i->ty != Ty::F64 || !vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])) return false;
                    if (f32 && !is_choice(i->op)) {
                        rounded_to_float[i] = 1;
                        continue;
                    }
                    vec[i] = 1;
                    continue;
                case Op::FRound32:
                    if (mixed_) {
                        if (!vec[i->ops[0]] || any_of(b->insts, [&](const Inst* u) { return contains(u->ops, i) && u->op != Op::Store; })) return false;
                        narrowed[i] = 1;
                        continue;
                    }
                    if (!f32 || !(rounded_to_float[i->ops[0]] || vec[i->ops[0]])) return false;
                    vec[i] = 1;
                    continue;
                default: return false;
            }
        }
        refused_ = "a sum of a value without lanes or of plain loads";
        bool heavy = !target_has_neon || (any_abs && target_has_neon)
            || (mixed_ && any_of(b->insts, [](const Inst* i) { return i->op == Op::FMul || i->op == Op::FSub; }));
        usize work = 0;
        for (const Inst* i : b->insts) {
            heavy |= i->op == Op::FDiv || i->op == Op::FSqrt || i->op == Op::SIToF;
            work += i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul;
        }
        heavy |= work >= 2 * sums_.size();
        for (const Sum& k : sums_)
            if (!vec[k.x] || (!extreme(k.add->op) && (!heavy || k.x->op == Op::Load))) return false;
        refused_ = "nothing stored, counted or summed", refused_at_ = nullptr;
        if (stores_.empty() && counts_.empty() && sums_.empty()) return false;
        refused_ = "a float operation's unrounded value or a mask used where lanes cannot take it";
        for (Inst* i : b->insts)
            for (usize k = 0; k < i->ops.size(); ++k)
                if ((rounded_to_float[i->ops[k]] && i->op != Op::FRound32 && i->op != Op::FExt)
                    || (arm_of(i) != 4
                        && ((i->ops[k] == arms_.cond && (i->op != Op::Select || k != 0)) || i->ops[k] == arms_.cond2)))
                    return false;
        refused_ = live_out_refusal;
        for (Block* x : f_.blocks) {
            if (x == b) continue;
            for (Inst* i : x->insts)
                for (Inst* o : i->ops) {
                    bool upd = false;
                    for (const Count& k : counts_) upd |= o == k.upd;
                    for (const Sum& k : sums_) upd |= o == k.upd;
                    if (o->id < i32(local.size()) && local[o] && !upd) return false;
                }
        }
        refused_ = "its counter used as a value, not only in addresses";
        Inst* base;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops)
                if (o == c.iv && i != c.next
                    && !(walk_ ? ((i->op == Op::Load || (i->op == Op::Store && i->ops[1] != o)) && i->ops[0] == o)
                                || (i->op == Op::Add && indexed(i, &base))
                               : i->op == Op::Shl || (i->op == Op::Add && small_address(i, c.iv, b, 0, &base))
                                || (i->op == Op::Trunc && int32_lane[i]) || (int_lanes() && i->op == Op::SIToF) || (f32 && i->op == Op::Trunc)))
                    return false;
        if (rest_ && !single_ && unroll_ == unroll && widens_unroll(b, c)) unroll_ = 4, set_lanes(f32);
        return true;
    }
    bool widens_unroll(const Block* b, const CountedLoop& c) {
        if (!sums_.empty() || !counts_.empty() || !shorts_.empty() || b->insts.size() > 18 || mixed_
            || any_of(b->insts, [](const Inst* i) { return i->op == Op::Load && i->mem == Ty::I64; }))
            return false;
        if (c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 8 * lanes_) return false;
        return stores_once(c)
            && (f32_ || (std::ranges::all_of(b->insts, [&](const Inst* i) { return i->ty != Ty::I32 || i == c.cmp; })
                         && std::ranges::all_of(stores_, [&](const Inst* i) { return i->mem != Ty::I32; })));
    }
    bool stores_once(const CountedLoop& c) {
        Vec<const Inst*> stored;
        for (Inst* i : c.body->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base = nullptr;
            if (is_small(i)) {
                if (i->op == Op::Load && !stored.empty()) return false;
                continue;
            }
            if (!address(i->ops[0], c.iv, c.body, &base) || contains(stored, base)) return false;
            if (i->op == Op::Store) stored.push_back(base);
            else if (any_of(stored, [&](const Inst* s) { return walk_ || !distinct_objects(f_, base, s); })) return false;
        }
        return true;
    }

    bool half_ok() const { return !f32_ && !walk_ && !rev_ && !zmm_ && (wide_ || target_has_neon); }
    bool half_address(Inst* a, Inst* iv, Block* body, Inst** base) const {
        IndexAddr d = decompose(a, iv, body);
        return half_ok() && d.take(d.fwd(2), base);
    }
    bool address(Inst* a, Inst* iv, Block* body, Inst** base) {
        IndexAddr d = decompose(a, iv, body);
        if (!walk_) return d.take(rev_ ? d.rev && d.shift == shift_ : d.fwd(shift_), base);
        *base = a == iv ? ib_.entry_const(Ty::I64, 0) : walk_offset(a, iv, body);
        return *base != nullptr;
    }

    Inst* vec(Block* at, Op op, InitList<Inst*> ops) {
        Inst* x = ib_.before_terminator(at).make(op, vt_, ops);
        if (vt_ != Ty::V2F64) x->mem = f32_ ? Ty::F32 : Ty::F64;
        return x;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        const bool shared = shares_checks(f_, c, whole_), split = unroll_ == 4 && rest_;
        const bool counted = target_has_neon
            && any_of(b->insts, [&](const Inst* i) { return i != c.next && (i->op == Op::SIToF || i->op == Op::Trunc) && i->ops[0] == c.iv; });
        const bool early = !split && !shared && target_has_neon
            && (mixed_ || arms_.arm || counted || any_of(b->insts, [](const Inst* i) { return i->op == Op::FToSI || (i->op == Op::Load && i->mem == Ty::I64); })
                || (rest_ && usize(std::ranges::count(b->insts, Op::Load, &Inst::op)) * stores_.size() > 3));
        Block* tg = split || early ? f_.new_block() : g;
        auto tgb = ib_.before_terminator(tg);
        enter_guard(c, tg);
        Inst* trip = tgb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok;
        const i64 least = split && !counted ? lanes_ : split ? 2 * lanes_ : steps_;
        if (shared) {
            ok = gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, walk_ ? steps_ << shift_ : steps_)});
        } else if (walk_) {
            ok = guard_walk(f_, tg, c, guard_walk_trip(f_, tg, trip, i64{1} << shift_, least, &trip));
        } else {
            ok = guard_trip_wrap(
                f_, tg, tgb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, least)}), c.bound, c.start
            );
        }
        if (unsigned_ && !shared) ok = and_nonnegative(f_, tg, ok, c);
        if (split || early) {
            tgb.end(ok, g, b);
            g->preds = {tg};
            ok = nullptr;
        }
        auto require = [&](Inst* x) { ok = ok ? gb.make(Op::And, Ty::I32, {ok, x}) : x; };
        Vec<Inst*> bases, store_bases, half_bases, half_store_bases;
        Vec<Pair<Inst*, u32>> small_bases, short_bases;
        auto is_half = [&](const Inst* i) { return !f32_ && i->op == Op::Load && (i->ty == Ty::I32 || i->mem == Ty::F32); };
        auto is_half_store = [&](const Inst* i) { return !f32_ && i->op == Op::Store && (i->mem == Ty::I32 || i->mem == Ty::F32); };
        for (Inst* i : b->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base = nullptr;
            if (is_half(i) || is_half_store(i)) {
                half_address(i->ops[0], c.iv, b, &base);
                add_once(is_half(i) ? half_bases : half_store_bases, base);
                continue;
            }
            if (is_small(i) || short_store(i)) {
                small_address(i->ops[0], c.iv, b, i->mem == Ty::I16, &base);
                (i->op == Op::Store ? short_bases : small_bases).push_back({base, ty_size(i->mem)});
                continue;
            }
            address(i->ops[0], c.iv, b, &base);
            add_once(bases, base);
            if (i->op == Op::Store) add_once(store_bases, base);
        }
        if (shared) store_bases.clear(), half_store_bases.clear(), uni_bases_.clear();
        SpanPairs pairs;
        for (auto [s, bytes] : short_bases) {
            for (auto [x, size] : small_bases) ok = and_disjoint(f_, g, ok, x, size, s, bytes, c);
            for (Inst* x : bases) ok = and_disjoint(f_, g, ok, x, 4, s, bytes, c);
            for (auto [x, size] : short_bases)
                if (x != s) ok = and_disjoint(f_, g, ok, x, size, s, bytes, c);
        }
        for (Inst* s : store_bases) {
            for (auto [x, size] : small_bases) ok = and_disjoint(f_, g, ok, x, size, s, 4, c);
            for (Inst* x : bases) {
                if (x == s || (!walk_ && distinct_objects(f_, x, s))) continue;
                bool ahead = !walk_ && (!rev_ || target_has_neon) && !arms_.arm && loads_ahead(b, x, s, [&](const Inst* i) -> const Inst* {
                    Inst* base = nullptr;
                    if (is_half(i) || is_half_store(i)) return nullptr;
                    address(i->ops[0], c.iv, b, &base);
                    return base;
                });
                if (Inst* d = rev_ && ahead ? pairs.check(f_, g, s, x, steps_ << shift_, true)
                                            : pairs.check(f_, g, x, s, steps_ << shift_, ahead))
                    require(d);
            }
            for (Inst* x : half_bases)
                ok = and_disjoint(f_, g, ok, x, 4, s, 8, c);
        }
        for (Inst* s : half_store_bases) {
            for (Inst* x : bases)
                ok = and_disjoint(f_, g, ok, x, 8, s, 4, c);
            for (Inst* x : half_bases)
                if (x != s) ok = and_disjoint(f_, g, ok, x, 4, s, 4, c);
            for (Inst* x : half_store_bases)
                if (x != s) ok = and_disjoint(f_, g, ok, x, 4, s, 4, c);
        }
        for (Inst* ub : uni_bases_) {
            i64 lo = INT64_MAX, hi = INT64_MIN;
            for (Inst* l : uni_loads_)
                if (auto [lb, off] = base_offset(l->ops[0]); lb == ub)
                    lo = std::min(lo, off), hi = max(hi, off + i64(ty_size(l->mem)));
            Inst *p = nullptr, *end = nullptr;
            auto check = [&](Inst* sb, i64 size) {
                if (distinct_objects(f_, ub, sb)) return;
                if (!p) {
                    p = gb.make(Op::Add, Ty::I64, {ub, ib_.entry_const(Ty::I64, lo)});
                    end = gb.make(Op::Add, Ty::I64, {ub, ib_.entry_const(Ty::I64, hi)});
                }
                Inst* ss = ib_.entry_const(Ty::I64, size);
                auto at = [&](Inst* j) { return gb.make(Op::Add, Ty::I64, {sb, gb.make(Op::Mul, Ty::I64, {j, ss})}); };
                Inst* ap = ranges_apart(
                    gb, [&] { return p; }, [&] { return end; }, [&] { return at(c.start); }, [&] { return at(c.bound); }
                );
                require(ap);
            };
            for (Inst* s : store_bases) check(s, i64{1} << shift_);
            for (Inst* s : half_store_bases) check(s, 4);
            for (auto [s, bytes] : short_bases) check(s, bytes);
        }
        Block* full = split && ok ? f_.new_block() : g;
        if (full != g) gb.end(ok, full, b), full->preds = {g};
        if (split) ok = ib_.before_terminator(full).make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, steps_)});
        ib_.before_terminator(full).end(ok ? ok : ib_.entry_const(Ty::I32, 1), v, b);
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {full, v};
        Vec<Vec<Inst*>> cacc(counts_.size());
        Inst* zero = counts_.empty() ? nullptr : gb.make(Op::Splat, Ty::V256, {ib_.entry_const(Ty::I64, 0)});
        if (zero) zero->mem = Ty::I64;
        for (usize k = 0; k < counts_.size(); ++k)
            for (int u = 0; u < unroll_; ++u) {
                Inst* p = ib_.at_end(v).make(Op::Phi, Ty::V256, {zero});
                p->mem = Ty::I64;
                cacc[k].push_back(p);
            }
        Vec<Inst*> sacc, scur;
        Vec<Vec<Inst*>> peaks(sums_.size());
        for (const Sum& k : sums_) sacc.push_back(extreme(k.add->op) ? nullptr : ib_.at_end(v).make(Op::Phi, Ty::F64, {k.phi->ops[c.pre_idx]}));
        scur = sacc;
        ValueMap splats;
        auto vec_of = [&](Inst* x) -> Inst* {
            if (Inst* sp = splats.find(x)) return sp;
            Inst* s = x;
            if (is_uni(x)) {
                s = gb.make(Op::Load, x->ty, {x->ops[0]});
                s->mem = x->mem, s->tbaa = x->tbaa;
            }
            if (f32_ && x->op == Op::FConst) {
                s = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F32);
                s->fimm = x->fimm;
            } else if (f32_ && x->ty != Ty::F32) {
                s = gb.make(Op::FTrunc, Ty::F32, {s});
            }
            Inst* sp = vec(g, Op::Splat, {s});
            splats.set(x, sp);
            return sp;
        };
        Inst* off = walk_ ? nullptr : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift_)});
        Inst *neg_zero = nullptr, *two31 = nullptr;
        auto negative_zero = [&] {
            if (!neg_zero) {
                neg_zero = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F64);
                neg_zero->fimm = -0.0;
            }
            return neg_zero;
        };
        Inst *int32_offset = nullptr, *counter = nullptr, *limit = nullptr, *least_int = nullptr;
        UnorderedMap<const Inst*, Inst*> ramps;
        ValueMap ints;
        auto on = [](IRBuilder& at, Ty lane, Op op, InitList<Inst*> ops, i64 enc = 0) {
            Inst* x = at.make(op, Ty::V128, ops);
            x->mem = lane, x->imm = enc;
            return x;
        };
        auto counted_lanes = [&](Ty lane, int u) {
            if (!counter) {
                const i32 narrow[4] = {0, 1, 2, 3};
                const i64 wide[2] = {0, 1};
                bool w = lane == Ty::I64;
                Inst* start = on(gb, lane, Op::Splat, {w ? c.start : gb.make(Op::Trunc, Ty::I32, {c.start})});
                Inst* steps = local_vconst(f_, g, w ? reinterpret_cast<const u8*>(wide) : reinterpret_cast<const u8*>(narrow), 16, Ty::V128, lane);
                auto top = ib_.at_index(v, 1);
                counter = on(top, lane, Op::Phi, {on(gb, lane, Op::Add, {start, steps})});
            }
            return u ? on(vb, lane, Op::Add, {counter, on(gb, lane, Op::Splat, {ib_.entry_const(lane, lanes_ * u)})}) : counter;
        };
        auto to_ints = [&](Inst* x) {
            if (!limit) {
                Inst* k = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F32);
                k->fimm = 0x1p31;
                limit = on(gb, Ty::F32, Op::Splat, {k}), least_int = on(gb, Ty::I32, Op::Splat, {ib_.entry_const(Ty::I32, INT32_MIN)});
            }
            Inst* in = on(vb, Ty::F32, Op::VOp, {limit, x}, neon_vop_float_compare(2, false, false));
            return on(vb, Ty::I32, Op::VOp, {least_int, on(vb, Ty::I32, Op::VOp, {x}, neon_vop_f32_to_i32), in}, x86_vop_blendv_xmm(false));
        };
        for (int u = 0; u < unroll_; ++u) {
            auto addr_of = [&](Inst* a) {
                Inst* base = nullptr;
                address(a, c.iv, b, &base);
                if (rev_) {
                    Inst* p = vb.make(Op::Sub, Ty::I64, {base, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(((lanes_ * (u + 1)) - 1) << shift_))});
                }
                Inst* p = walk_ && base->is_const(0) ? jv : vb.make(Op::Add, Ty::I64, {base, walk_ ? jv : off});
                return u ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, (lanes_ * u) << shift_)}) : p;
            };
            ValueMap copy;
            auto get = [&](Inst* x) -> Inst* { Inst* l = copy.find(x); return l ? l : vec_of(x); };
            auto put = [&](Inst* x, Inst* n) { copy.set(x, n); };
            constexpr i64 ymm3 = vop_l256 | vop_d256 | vop_x256 | vop_y256;
            auto cmp_mask = [&](Inst* cd, bool negated) {
                Inst* mk = vec(v, Op::VOp, {get(cd->ops[0]), get(cd->ops[1])});
                mk->imm = 0xC2 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_has_imm
                    | cmppd_pred(cd->op, negated) << vop_imm_shift | ymm3;
                return mk;
            };
            Inst* arm_masks[3] = {nullptr, nullptr, nullptr};
            auto arm_mask = [&](int side) {
                Inst*& mk = arm_masks[side - 1];
                if (!mk && arms_.both) {
                    mk = vec(v, Op::VOp, {cmp_mask(arms_.cond, side == 2), cmp_mask(arms_.cond2, side == 2)});
                    bool all = (arms_.both->op == Op::And) != (side == 2);
                    mk->imm = (all ? 0x54 : 0x56) | (f32_ ? 3 << vop_prefix_shift : 0) | ymm3;
                }
                if (!mk) mk = cmp_mask(arms_.cond, side == 2);
                return mk;
            };
            for (Inst* i : b->insts) {
                bool arm_mem = (i->op == Op::Load || i->op == Op::Store) && arm_of(i);
                if (arms_.arm && (i == arms_.cond || i == arms_.cond2 || arm_of(i) == 4 || i->op == Op::Select || arm_mem)) {
                    if (i == arms_.cond || i == arms_.cond2 || arm_of(i) == 4) continue;
                    Inst* a = i->op == Op::Select ? nullptr : addr_of(i->ops[0]);
                    if (i->op == Op::Select) {
                        Inst* x = get(i->ops[2]);
                        Inst* y = get(i->ops[1]);
                        if (target_has_neon) {
                            Op o = arms_.cond->op;
                            Inst *p = get(arms_.cond->ops[0]), *q = get(arms_.cond->ops[1]);
                            if (o == Op::FLt || o == Op::FLe) std::swap(p, q);
                            if (o == Op::FNe) std::swap(x, y);
                            if (!arm_masks[0])
                                arm_masks[0] = vec(v, Op::VOp, {p, q}),
                                arm_masks[0]->imm = neon_vop_float_compare(f32_ ? 2 : 3, o == Op::FLe || o == Op::FGe, o == Op::FEq || o == Op::FNe);
                            Inst* bl = vec(v, Op::VOp, {x, y, arm_masks[0]});
                            bl->imm = x86_vop_blendv_xmm(!f32_);
                            put(i, bl);
                            continue;
                        }
                        Inst* bl = vec(v, Op::VOp, {x, y, arm_mask(1)});
                        bl->imm = (f32_ ? 0x4A : 0x4B) | 2 << vop_map_shift | vop_is4 | ymm3;
                        put(i, bl);
                    } else if (i->op == Op::Load) {
                        Inst* l = vb.make(Op::VMem, vt_, {a, arm_mask(arm_of(i))});
                        l->imm = x86_vop_maskmov(true, !f32_);
                        put(i, l);
                    } else {
                        Inst* mk = arm_mask(arm_of(i));
                        Inst* st = vb.make(Op::VMem, Ty::None, {a, mk, get(i->ops[1])});
                        st->imm = x86_vop_maskmov(true, !f32_);
                    }
                    continue;
                }
                if (short_part(i)) continue;
                if (const ShortStore* n = short_store(i)) {
                    Inst *x = get(n->x), *w = n->cut ? on(vb, Ty::I32, Op::VOp, {x}, neon_vop_f32_to_i32) : to_ints(x);
                    if (!u) {
                        ints.set(i, w);
                        continue;
                    }
                    bool bytes = i->mem == Ty::I8;
                    i64 narrow = !n->cut ? neon_vop_even_lanes(1) : n->uns && !bytes ? 0x2B | 1 << vop_map_shift : 0x6B;
                    w = on(vb, Ty::I16, Op::VOp, {ints.find(i), w}, narrow);
                    Inst* base = nullptr;
                    small_address(i->ops[0], c.iv, b, !bytes, &base);
                    Inst* p = vb.make(Op::Add, Ty::I64, {base, bytes ? jv : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 1)})});
                    if (!bytes) {
                        vb.store(Ty::V128, p, w);
                        continue;
                    }
                    w = n->cut ? on(vb, Ty::I8, Op::VOp, {w, w}, n->uns ? 0x67 : 0x63) : on(vb, Ty::I8, Op::VOp, {w}, x86_vop_narrow(1, 0));
                    Inst* q = vb.make(Op::VToInt, Ty::F64, {w});
                    q->imm = i64(VToIntKind::LowF64);
                    vb.store(Ty::F64, p, q);
                    continue;
                }
                if (int_lanes() && i->ty == Ty::I32 && (int_lane_op(i) || i->op == Op::Trunc || i->op == Op::Load)) {
                    if (u) continue;
                    auto lane = [&](Inst* x) -> Inst* {
                        if (Inst* l = ints.find(x)) return l;
                        Inst* s = gb.make(Op::Splat, Ty::V128, {x});
                        s->mem = Ty::I32;
                        ints.set(x, s);
                        return s;
                    };
                    Inst* r;
                    if (i->op == Op::Trunc) {
                        const i32 steps[4] = {0, 1, 2, 3};
                        Inst* first = on(gb, Ty::I32, Op::Add, {lane(gb.make(Op::Trunc, Ty::I32, {c.start})),
                                                       local_vconst(f_, g, reinterpret_cast<const u8*>(steps), 16, Ty::V128, Ty::I32)});
                        r = ib_.at_index(v, 1).make(Op::Phi, Ty::V128, {first});
                        r->mem = Ty::I32;
                        add_operand(r, on(vb, Ty::I32, Op::Add, {r, lane(ib_.entry_const(Ty::I32, steps_))}));
                    } else if (i->op == Op::Load) {
                        Inst* base = nullptr;
                        half_address(i->ops[0], c.iv, b, &base);
                        r = vb.load(Ty::V128, Ty::V128, vb.make(Op::Add, Ty::I64, {base, vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 2)})}));
                    } else if (i->op == Op::Mul) {
                        r = on(vb, Ty::I32, Op::VOp, {lane(i->ops[0]), lane(i->ops[1])}, x86_vop_pmull(false, false));
                    } else {
                        bool shift = i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar;
                        r = on(vb, Ty::I32, i->op, {lane(i->ops[0]), shift ? i->ops[1] : lane(i->ops[1])});
                    }
                    ints.set(i, r);
                    continue;
                }
                if (mixed_ && i->mem == Ty::F32 && (i->op == Op::Load || i->op == Op::Store)) {
                    Inst* base = nullptr;
                    half_address(i->ops[0], c.iv, b, &base);
                    auto at = [&] { return vb.make(Op::Add, Ty::I64, {base, vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 2)})}); };
                    if (i->op == Op::Load) {
                        if (!u) ints.set(i, vb.load(Ty::V128, Ty::V128, at()));
                        Inst* w = vb.make(Op::VOp, vt_, {ints.find(i)});
                        w->imm = neon_vop_widen_float(u);
                        put(i, w);
                        continue;
                    }
                    Inst* x = i->ops[1]->op == Op::FRound32 ? i->ops[1]->ops[0] : i->ops[1];
                    if (!u) {
                        ints.set(i, get(x));
                        continue;
                    }
                    Inst* n = vb.make(Op::VOp, Ty::V128, {ints.find(i), get(x)});
                    n->mem = Ty::F32, n->imm = neon_vop_narrow_floats;
                    vb.store(Ty::V128, at(), n);
                    continue;
                }
                if (mixed_ && i->op == Op::FRound32) continue;
                if (int_lanes() && i->op == Op::Load && i->ty == Ty::I64) {
                    put(i, vb.load(Ty::V128, Ty::V128, addr_of(i->ops[0])));
                    continue;
                }
                if (int_lanes() && i->op == Op::SIToF && copy.find(i->ops[0])) {
                    Inst* cv = vb.make(Op::VOp, vt_, {get(i->ops[0])});
                    cv->imm = neon_vop_from_i64;
                    put(i, cv);
                    continue;
                }
                if (f32_ && target_has_neon && i->op == Op::Trunc && i->ops[0] == c.iv) {
                    put(i, counted_lanes(Ty::I32, u));
                    continue;
                }
                if (unsigned_source(i)) {
                    put(i, get(i->ops[0]));
                    continue;
                }
                if (int_lanes() && i->op == Op::SIToF && i->ops[0] == c.iv) {
                    Inst* cv = vb.make(Op::VOp, vt_, {counted_lanes(Ty::I64, u)});
                    cv->imm = neon_vop_from_i64;
                    put(i, cv);
                    continue;
                }
                if (int_lanes() && i->op == Op::SIToF) {
                    Inst* w = vb.make(Op::VOp, Ty::V128, {ints.find(i->ops[0])});
                    w->mem = Ty::I64, w->imm = u ? neon_vop_extend_high(false, 2) : x86_vop_pmovx_xmm(true, 5);
                    Inst* cv = vb.make(Op::VOp, vt_, {w});
                    cv->imm = neon_vop_from_i64;
                    put(i, cv);
                    continue;
                }
                if (is_ramp(i, c.iv)) {
                    const Ty rt = f32_ ? Ty::V256 : Ty::V128;
                    const i32 lane[8] = {0, 1, 2, 3, 4, 5, 6, 7};
                    auto add = [&](IRBuilder& at, Inst* x, Inst* n) {
                        Inst* all = gb.make(Op::Splat, rt, {n});
                        Inst* sum = at.make(Op::Add, rt, {x, all});
                        return all->mem = sum->mem = Ty::I32, sum;
                    };
                    Inst*& phi = ramps[i];
                    if (!u) {
                        Inst* from = gb.make(Op::Trunc, Ty::I32, {c.start});
                        if (i->op == Op::Add) from = gb.make(Op::Add, Ty::I32, {from, i->ops[1]});
                        Inst* first = add(gb, local_vconst(f_, g, reinterpret_cast<const u8*>(lane), 4 * lanes_, rt, Ty::I32), from);
                        phi = ib_.at_index(v, 1).make(Op::Phi, rt, {first});
                        phi->mem = Ty::I32;
                        add_operand(phi, add(vb, phi, ib_.entry_const(Ty::I32, steps_)));
                    }
                    put(i, u ? add(vb, phi, ib_.entry_const(Ty::I32, lanes_ * u)) : phi);
                    continue;
                }
                if (is_half(i) || is_half_store(i)) {
                    Inst* base = nullptr;
                    half_address(i->ops[0], c.iv, b, &base);
                    if (!int32_offset) int32_offset = vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 2)});
                    Inst* p = vb.make(Op::Add, Ty::I64, {base, int32_offset});
                    if (u) p = vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, (lanes_ * u) << 2)});
                    if (is_half_store(i)) {
                        vb.store(Ty::V128, p, get(i->ops[1]));
                        continue;
                    }
                    Inst* src = vb.load(Ty::V128, Ty::V128, p);
                    put(i, src);
                } else if (i->op == Op::SIToF && !(target_has_neon && f32_)) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0])});
                    cv->imm = 0xE6 | 2 << vop_prefix_shift | vop_unary | vop_l256 | vop_d256;
                    put(i, cv);
                } else if (small_source(i) && i->op != Op::Load) {
                    put(i, get(i->ops[0]));
                } else if (is_small(i)) {
                    Inst* base = nullptr;
                    bool b8 = i->mem == Ty::I8;
                    small_address(i->ops[0], c.iv, b, !b8, &base);
                    Inst* p = vb.make(Op::Add, Ty::I64, {base, b8 ? jv : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, 1)})});
                    if (u) p = vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, u * (b8 ? 4 : 8))});
                    Inst* s = vb.make(Op::Splat, Ty::V128, {vb.load(b8 ? Ty::F32 : Ty::F64, b8 ? Ty::F32 : Ty::F64, p)});
                    s->mem = b8 ? Ty::F32 : Ty::F64, s->imm = splat_low_any;
                    Inst* w = vb.make(Op::VOp, Ty::V128, {s});
                    w->mem = Ty::I32, w->imm = x86_vop_pmovx_xmm(i->mem_signed, b8 ? 1 : 3);
                    put(i, w);
                } else if (i->op == Op::Load && !is_uni(i) && (i->ty == Ty::F64 || i->ty == Ty::I32)) {
                    Inst* l = vb.load(vt_, vt_, addr_of(i->ops[0]));
                    put(i, l);
                } else if (i->op == Op::SIToF && f32_ && small_source(i->ops[0])) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0])});
                    cv->imm = 0x5B | 3 << vop_prefix_shift | vop_unary;
                    put(i, cv);
                } else if ((i->op == Op::FRound32 || i->op == Op::FExt) && i->ops[0]->op == Op::SIToF) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0]->ops[0])});
                    cv->imm = unsigned_source(i->ops[0]->ops[0]) ? neon_vop_from_int(true, 2)
                                                                 : 0x5B | 3 << vop_prefix_shift | vop_unary | (vt_ == Ty::V256 ? ymm3 : 0);
                    put(i, cv);
                } else if (i->op == Op::Trunc && i->ops[0]->op == Op::FToSI) {
                    put(i, get(i->ops[0]));
                } else if (i->op == Op::FToSI && !f32_) {
                    Inst* cv = vb.make(Op::VOp, Ty::V128, {get(i->ops[0])});
                    cv->mem = Ty::I32;
                    cv->imm = 0xE6 | vop_unary | vop_l256 | vop_x256;
                    put(i, cv);
                } else if (i->op == Op::FToSI && target_has_neon) {
                    put(i, to_ints(get(i->ops[0])));
                } else if (i->op == Op::FToSI) {
                    Inst* cv = vec(v, Op::VOp, {get(i->ops[0])});
                    cv->imm = 0x5B | 2 << vop_prefix_shift | vop_unary | (vt_ == Ty::V256 ? ymm3 : 0);
                    if (i->ty == Ty::I64) {
                        if (!two31) {
                            two31 = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F64);
                            two31->fimm = 2147483648.0;
                        }
                        Inst* up = vec(v, Op::VOp, {vec(v, Op::FSub, {get(i->ops[0]), vec_of(two31)})});
                        up->imm = cv->imm;
                        Inst* bl = vec(v, Op::VOp, {cv, up, cv});
                        bl->imm = 0x4A | 2 << vop_map_shift | vop_is4 | ymm3;
                        Inst* both = vec(v, Op::VOp, {cv, bl});
                        both->imm = 0x56 | 3 << vop_prefix_shift | ymm3;
                        cv = both;
                    }
                    put(i, cv);
                } else if (i->op == Op::FRound) {
                    Inst* r = vec(v, Op::FRound, {get(i->ops[0])});
                    r->imm = i->imm;
                    put(i, r);
                } else if (i->op == Op::FRound32) {
                    Inst* x = i->ops[0];
                    if (x->op == Op::FSqrt) put(i, vec(v, Op::FSqrt, {get(x->ops[0])}));
                    else if (x->ops.size() == 2 && x->block == b && !is_choice(x->op))
                        put(i, vec(v, x->op, {get(x->ops[0]), get(x->ops[1])}));
                    else put(i, get(x));
                } else if (f32_
                           && (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv)) {
                    continue;
                } else if (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv
                           || is_choice(i->op)) {
                    Inst* a = get(i->ops[0]);
                    Inst* bb = get(i->ops[1]);
                    put(i, vec(v, i->op, {a, bb}));
                } else if (i->op == Op::FFma && vt_ == Ty::V512) {
                    Inst* x = vec(v, Op::VOp, {get(i->ops[2]), get(i->ops[0]), get(i->ops[1])});
                    x->imm = 0xB8 | 1 << vop_map_shift | vop_dst_src | vop_w | vop_evex | vop_l512 | vop_d512
                        | vop_x512 | vop_y512;
                    put(i, x);
                } else if (target_has_neon && i->op == Op::FFma) {
                    put(i, vec(v, Op::FFma, {get(i->ops[0]), get(i->ops[1]), get(i->ops[2])}));
                } else if (i->op == Op::FFma) {
                    Inst* x = vec(v, Op::VOp, {get(i->ops[0]), get(i->ops[1]), get(i->ops[2])});
                    x->imm = 0xA8 | 1 << vop_map_shift | vop_dst_src | vop_vex | ymm3 | (f32_ ? 0 : vop_w);
                    put(i, x);
                } else if (i->op == Op::FTrunc || (i->op == Op::FExt && i->ops[0]->op == Op::FFma)) {
                    put(i, get(i->ops[0]));
                } else if (i->op == Op::FSqrt && !f32_) {
                    put(i, vec(v, Op::FSqrt, {get(i->ops[0])}));
                } else if (Inst* ps[5]; target_has_neon && (i->op == Op::Bitcast || i->op == Op::FExt) && abs_source(i, f32_, ps)) {
                    put(i, vec(v, Op::FAbs, {get(abs_source(i, f32_, ps))}));
                } else if (target_has_neon && i->op == Op::FNeg) {
                    put(i, vec(v, Op::FNeg, {get(i->ops[0])}));
                } else if (Inst* ps[5]; (i->op == Op::Bitcast || i->op == Op::FExt) && abs_source(i, f32_, ps)) {
                    Inst* x = vec(v, Op::VOp, {vec_of(negative_zero()), get(abs_source(i, f32_, ps))});
                    x->imm = vt_ == Ty::V512
                        ? 0xDF | vop_w | vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512
                        : 0x55 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, x);
                } else if (i->op == Op::FNeg) {
                    Inst* nz = negative_zero();
                    Inst* x = vec(v, Op::VOp, {get(i->ops[0]), vec_of(nz)});
                    x->imm = vt_ == Ty::V512
                        ? 0xEF | vop_w | vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512
                        : 0x57 | (f32_ ? 3 << vop_prefix_shift : 0) | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, x);
                } else if (i->op == Op::Store) {
                    Inst* val = get(i->ops[1]);
                    vb.store(vt_, addr_of(i->ops[0]), val);
                }
            }
            for (usize k = 0; k < counts_.size(); ++k) {
                Inst* acc = cacc[k][u];
                Inst* sub = vb.make(Op::VOp, Ty::V256, {acc, cmp_mask(counts_[k].cmp, false)});
                sub->imm = 0xFB | ymm3;
                add_operand(acc, sub);
            }
            for (usize k = 0; k < sums_.size(); ++k) {
                Inst* x = get(sums_[k].x);
                if (Op op = sums_[k].add->op; extreme(op)) {
                    Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {vec_of(sums_[k].phi->ops[c.pre_idx])});
                    p->mem = f32_ ? Ty::F32 : Ty::F64;
                    peaks[k].push_back(vec(v, op, {p, x})), add_operand(p, peaks[k].back());
                    continue;
                }
#if FTLC_CUDA
                scur[k] = ordered_sum(vb, scur[k], x, f32_);
#else
                Inst* halves[2] = {x, nullptr};
                if (vt_ == Ty::V256) {
                    halves[1] = vb.make(Op::VOp, Ty::V128, {x});
                    halves[1]->imm = x86_vop_high128;
                }
                for (Inst* h : halves) {
                    if (!h) continue;
                    int n = f32_ ? 4 : 2;
                    Inst* l[4];
                    for (int j = n; j-- > 0;) {
                        Inst* e = h;
                        if (target_has_neon && !f32_) {
                            l[j] = vb.make(Op::VLane, Ty::F64, {h});
                            l[j]->imm = j;
                            continue;
                        }
                        if (j) {
                            e = vb.make(Op::VOp, Ty::V128, {h, h});
                            e->imm = x86_vop_shufps(!f32_ ? 0xE : target_has_neon ? j * 0x55 : j);
                        }
                        l[j] = vb.make(Op::VToInt, f32_ ? Ty::F32 : Ty::F64, {e});
                        l[j]->imm = i64(f32_ ? VToIntKind::LowF32 : VToIntKind::LowF64);
                    }
                    for (int j = 0; j < n; ++j) {
                        scur[k] = vb.make(Op::FAdd, Ty::F64, {scur[k], f32_ ? vb.make(Op::FExt, Ty::F64, {l[j]}) : l[j]});
                        if (f32_) scur[k] = vb.make(Op::FRound32, Ty::F64, {scur[k]});
                    }
                }
#endif
            }
        }
        if (counter) {
            Inst* by = on(gb, counter->mem, Op::Splat, {ib_.entry_const(counter->mem, steps_)});
            add_operand(counter, on(vb, counter->mem, Op::Add, {counter, by}));
        }
        if (split) rest_->push_back({b, tg, full == g ? nullptr : g, full}), pair_vector_accesses(v);
        for (usize k = 0; k < sums_.size(); ++k)
            if (sacc[k]) add_operand(sacc[k], scur[k]);
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, walk_ ? steps_ << shift_ : steps_, c.bound, steps_ - 1, walk_);
        Vec<Inst*> upd, folded;
        if (!counts_.empty()) {
            for (usize k = 0; k < counts_.size(); ++k) {
                Inst* sum = cacc[k][0]->ops[1];
                for (int u = 1; u < unroll_; ++u) {
                    sum = mb.make(Op::VOp, Ty::V256, {sum, cacc[k][u]->ops[1]});
                    sum->imm = 0xD4 | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                }
                Inst* r = mb.make(Op::Add, Ty::I64, {counts_[k].phi->ops[c.pre_idx], sum_i64_lanes(f_, m, sum)});
                upd.push_back(counts_[k].upd);
                folded.push_back(r);
            }
        }
        for (usize k = 0; k < sums_.size(); ++k) {
            if (peaks[k].empty()) continue;
            Op op = sums_[k].add->op;
            Inst* p = peaks[k][0];
            for (usize u = 1; u < peaks[k].size(); ++u) p = vec(m, op, {p, peaks[k][u]});
            if (f32_) {
                for (i64 how : {0x4E, 0x55}) {
                    Inst* q = vec(m, Op::VOp, {p, p});
                    q->imm = x86_vop_shufps(how), p = vec(m, op, {p, q});
                }
                Inst* e = mb.make(Op::VToInt, Ty::F32, {p});
                e->imm = i64(VToIntKind::LowF32), scur[k] = mb.make(Op::FExt, Ty::F64, {e});
                continue;
            }
            Inst* l[2];
            for (int j : {0, 1}) l[j] = mb.make(Op::VLane, Ty::F64, {p}), l[j]->imm = j;
            scur[k] = mb.make(op, Ty::F64, {l[0], l[1]});
        }
        for (usize k = 0; k < sums_.size(); ++k) upd.push_back(sums_[k].upd), folded.push_back(scur[k]);
        continue_scalar(f_, c, full, m, jv2, walk_ ? Op::Ne : Op::Slt, c.bound);
        for (usize k = 0; k < counts_.size(); ++k) add_operand(counts_[k].phi, folded[k]);
        for (usize k = 0; k < sums_.size(); ++k) add_operand(sums_[k].phi, scur[k]);
        if (split || early) add_scalar_entry(b, tg, c.pre_idx);
        if (full != g) add_scalar_entry(b, g, c.pre_idx);
        if (shared) {
            skip_rest(c, whole_->trip);
            if (whole_->apart) skip_rest(c, whole_->apart);
            enter_rest(f_, c, whole_->full, g, v, m, walk_ ? steps_ << shift_ : steps_);
            b->short_tail = true;
        }
        join_exit(f_, c, m, upd, folded);
    }
};

static int abs_sign_of(const Inst* x, const Inst* d, Vec<const Inst*>& parts) {
    auto zsub = [&](const Inst* y, const Inst* p, const Inst* q) {
        return y->op == Op::Sub && y->ty == Ty::I64 && y->ops[0]->op == Op::ZExt && y->ops[1]->op == Op::ZExt
            && y->ops[0]->ops[0] == p && y->ops[1]->ops[0] == q;
    };
    auto neg = [&](const Inst* n, const Inst* v) {
        return (n->op == Op::Neg && n->ops[0] == v)
            || (n->op == Op::Sub && n->ops[0]->is_const(0) && n->ops[1] == v);
    };
    if (x == d) return 1;
    if (neg(x, d)) return parts.push_back(x), -1;
    if (x->ty != Ty::I64 || d->ops.size() != 2) return 0;
    const Inst* a = d->ops[0];
    const Inst* b = d->ops[1];
    if (zsub(x, a, b) || zsub(x, b, a)) {
        parts.insert(parts.end(), {x, x->ops[0], x->ops[1]});
        return zsub(x, a, b) ? 1 : -1;
    }
    if (x->op == Op::SExt) {
        parts.push_back(x);
        if (int k = abs_sign_of(x->ops[0], d, parts); k && x->ops[0]->ty == Ty::I32) return k;
    }
    return 0;
}
static bool is_abs(const Inst* w, const Inst* d, Vec<const Inst*>& parts) {
    if (w->op != Op::Select) return false;
    const Inst* c = w->ops[0];
    int st = abs_sign_of(w->ops[1], d, parts), sf = abs_sign_of(w->ops[2], d, parts);
    bool t_neg = st < 0 && sf > 0, f_neg = st > 0 && sf < 0;
    if ((!t_neg && !f_neg) || c->ops.size() != 2 || c->ops[0] != d || !c->ops[1]->is_const()) return false;
    if (c->op < Op::Slt || c->op > Op::Sge) return false;
    for (i64 x = -2; x <= 2; ++x) {
        i64 v = eval_compare(c->op, x, c->ops[1]->imm, true) == t_neg ? -x : x;
        if (v != (x < 0 ? -x : x)) return false;
    }
    return true;
}

bool caps(const Inst* i, const Inst*& of, i64& at, bool& top) {
    if (i->op != Op::Select || i->ops[0]->ops.size() != 2) return false;
    const Inst* c = i->ops[0];
    if ((c->op != Op::Sgt && c->op != Op::Slt) || !c->ops[1]->is_const() || !i->ops[1]->is_const(c->ops[1]->imm)) return false;
    return of = c->ops[0], at = i32(c->ops[1]->imm), top = c->op == Op::Sgt, true;
}
bool limits(const Inst* i, const Inst*& x, i64& lo, i64& hi) {
    const Inst* y;
    bool top, low;
    if (!caps(i, x, hi, top) || !caps(i->ops[2], y, lo, low) || x != y || low == top || i->ops[2]->ops[2] != x) return false;
    if (!top) std::swap(lo, hi);
    return lo <= hi;
}

class IntVectorizer : public LoopDriver<IntVectorizer> {
    friend class ByteReducer;
    Vec<RestLoop>* rest_;
    const RestLoop* whole_;
    bool single_, native64_;
    static constexpr const char* facts_name = "integer lanes";
    friend LoopDriver<IntVectorizer>;

   public:
    IntVectorizer(Function& f, int wide, bool size = false, Vec<RestLoop>* rest = nullptr, const RestLoop* whole = nullptr)
        : rest_(rest), whole_(whole), single_(whole), native64_(wide > 1), f_(f), vector_bytes_(wide ? 32 : 16), vt_(wide ? Ty::V256 : Ty::V128), full_(wide || target_has_neon), size_(size) {}

    bool* put_off = nullptr;

   private:
    struct Reduction {
        Inst* phi;
        Inst* upd;
        Inst* val;
        Op op;
        bool count;
        bool when_true = true;
        bool positive = false;
        int minmax = 0;
        Inst* cmp = nullptr;
        Inst* zext = nullptr;
        Inst* wide = nullptr;
        Inst* cond = nullptr;
        Inst* inner = nullptr;
        Inst* ext = nullptr;
        i64 most = 0;
        struct Term {
            Inst* x;
            Inst* y;
            bool minus;
        };
        Vec<Term> terms = {};
        enum Narrow { No, Lanes, Dwords, WideDwords, Halves, Qwords, Sad } narrow = No;
        Inst* low = nullptr;
    };
    Function& f_;
    IRBuilder ib_{f_};
    i64 vector_bytes_;
    Ty vt_;
    bool full_;
    bool size_;
    bool walk_ = false;
    bool live_out_ = false;
    int walk_load_shift_ = 0;
    bool rev_ = false;
    bool mix_ = false;
    Inst* rkey_of(const Inst* base) const {
        for (auto [rb, k] : rkey_)
            if (rb == base) return k;
        return nullptr;
    }
    bool is_radr(const Inst* i) const { return usize(i->id) < radr_.size() && radr_[i->id]; }
    bool word_ = false;
    bool paired_ = false;
    bool half_step_ = false;
    bool single_step_ = false;
    Ty narrow_reduce_ = Ty::None;
    bool wide_sums_only_ = false;
    bool dword_ = false;
    Vec<const Inst*> tri_;
    static constexpr i64 tri_room = 3;
   public:
    static bool wide_sum_block(const Block* b) {
        if (b->preds.size() != 2 || b->succs.size() != 2 || !contains(b->succs, b) || b->insts.size() > 64) return false;
        bool sum = false, loads = false;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Store) return false;
            if (i->op == Op::Load) {
                if ((i->mem != Ty::I8 && i->mem != Ty::I16) || (i->ty != Ty::I32 && i->ty != Ty::I64)) return false;
                loads = true;
            }
            sum |= i->op == Op::Phi && i->ty == Ty::I64 && any_of(i->ops, [&](const Inst* o) {
                return o->block == b && (o->op == Op::Add || o->op == Op::Sub) && contains(o->ops, i) && !o->ops[1]->is_const();
            });
        }
        return sum && loads;
    }
    static bool any_wide_sum(const Function& f) {
        return any_of(f.blocks, [](const Block* b) { return wide_sum_block(b); });
    }
    bool run_wide_sums() {
        wide_sums_only_ = true;
        bool changed = false;
        for (usize bi = 0, nb = f_.blocks.size(); bi < nb; ++bi)
            if (Block* b = f_.blocks[bi]; wide_sum_block(b)) changed |= run_block(b);
        wide_sums_only_ = false;
        return changed;
    }
    bool run_reduction_rests() {
        bool changed = false;
        for (usize bi = 0, nb = f_.blocks.size(); bi < nb; ++bi) {
            Block* b = f_.blocks[bi];
            if (b->preds.size() < 3 || b->succs.size() != 2 || b->insts.size() > 64 || std::ranges::count(b->preds, b) != 1) continue;
            bool rest = false, narrow = true, loads = false;
            for (usize k = 0; k < b->preds.size(); ++k) {
                const Block* m = b->preds[k];
                if (m == b || m->preds.size() != 1 || !m->preds[0]->vector_loop) continue;
                for (const Inst* phi : b->phis()) {
                    const Inst* j = phi->ops[k];
                    rest |= j->op == Op::Add && j->ty == Ty::I64 && j->ops[1]->is_const() && j->ops[1]->imm >= 32;
                }
            }
            if (!rest) continue;
            const Inst* cmp = b->terminator()->ops[0];
            const bool known = cmp->ops.size() == 2 && cmp->ops[1]->is_const();
            for (const Inst* i : b->insts) {
                narrow &= i->op != Op::Store && i->op != Op::Call;
                if (i->op != Op::Load) continue;
                narrow &= i->mem == Ty::I8 || i->mem == Ty::I16;
                loads = true;
            }
            if (narrow && loads && !known) half_step(b, false), changed = true;
        }
        return changed;
    }
    bool run_tri_block(Block* b, const Vec<const Inst*>& tri) {
        tri_ = tri;
        bool ok = run_block(b);
        tri_.clear();
        return ok;
    }
   private:
    bool is_tri(const Inst* i) const { return contains(tri_, i); }
    static Inst* tri_base(Inst* a, const Inst* iv, const Block* b) {
        if (a->op != Op::Add || a->ty != Ty::I64) return nullptr;
        for (int s = 0; s < 2; ++s) {
            Inst* m = a->ops[1 - s];
            if (m->op == Op::Mul && m->ops[0] == iv && m->ops[1]->is_const(3)
                && a->ops[s]->block != b)
                return a->ops[s];
        }
        return nullptr;
    }
    Vec<u8> mask_;
    Vec<u8> radr_;
    Vec<Pair<Inst*, Inst*>> rkey_;
    Pair<Block*, Inst*> rev_perm_{};
    Vec<i32> wlo_, whi_;
    bool is_mask(const Inst* i) const { return usize(i->id) < mask_.size() && mask_[i->id]; }
    static bool inverse_mask(Op o) {
        if constexpr (target_has_neon) return o == Op::Ne;
        return o == Op::Sge || o == Op::Sle || o == Op::Ne || o == Op::Uge || o == Op::Ule;
    }
    Inst* neon_compare(Block* at, Op o, Inst* l, Inst* r) {
        bool eq = o == Op::Eq || o == Op::Ne, swap = o == Op::Slt || o == Op::Sle || o == Op::Ult || o == Op::Ule;
        bool strict = o == Op::Sgt || o == Op::Slt || o == Op::Ugt || o == Op::Ult;
        Inst* mk = vmake(at, Op::VOp, {swap ? r : l, swap ? l : r});
        mk->imm = neon_vop(eq || o >= Op::Ult, shift_, eq ? neon_eq : strict ? neon_gt : neon_ge);
        return mk;
    }
    Vec<u8> bool_value_;
    bool is_bval(const Inst* i) const { return usize(i->id) < bool_value_.size() && bool_value_[i->id]; }
    Vec<u8> uniform_load_;
    bool is_uni(const Inst* i) const { return usize(i->id) < uniform_load_.size() && uniform_load_[i->id]; }
    Ty lane_ = Ty::None;
    Ty vty_ = Ty::None;
    bool narrow_ = false;
    bool in_range(const Inst* x, i64 lo, i64 hi) const {
        if (x->is_const()) return x->imm >= lo && x->imm <= hi;
        return usize(x->id) < wlo_.size() && wlo_[x->id] <= whi_[x->id] && wlo_[x->id] >= lo
            && whi_[x->id] <= hi;
    }
    int word_shift(const Inst* i) const {
        if ((i->op != Op::Shr && i->op != Op::Sar) || lane_ != Ty::I16 || !i->ops[1]->is_const()) return 0;
        i64 k = i->ops[1]->imm;
        const Inst* x = i->ops[0];
        if (k >= 0 && k <= 15 && in_range(x, 0, 65535)) return 1;
        if (k >= 0 && k <= 15 && in_range(x, -32768, 32767)) return 2;
        if (x->op != Op::Mul || k < 16 || k > 31) return 0;
        if (in_range(x->ops[0], 0, 65535) && in_range(x->ops[1], 0, 65535) && (i->op == Op::Shr || k == 16)) return 3;
        if (in_range(x->ops[0], -32768, 32767) && in_range(x->ops[1], -32768, 32767) && (i->op == Op::Sar || k == 16))
            return 4;
        return 0;
    }
    bool low_shift(const Inst* i) const {
        if (!target_has_neon || !word_ || in_range(i->ops[0], i->op == Op::Shr ? 0 : -32768, 32767) || i->ops[1]->imm > 8) return false;
        for (const Inst* u : insts_of(f_))
            if (contains(u->ops, i)
                && !((u->op == Op::Store && u->mem == Ty::I8 && u->ops[0] != i) || u->op == Op::ZExt8 || u->op == Op::SExt8
                     || (u->op == Op::And && u->ops[1]->is_const(0xFF))))
                return false;
        return true;
    }
    bool is_byte(const Inst* x) const {
        if (x->is_const()) return x->imm >= 0 && x->imm <= 255;
        return !is_mask(x) && usize(x->id) < wlo_.size() && wlo_[x->id] <= whi_[x->id] && wlo_[x->id] >= 0
            && whi_[x->id] <= 255;
    }
    void word_ranges(Block* b) {
        usize n = usize(f_.next_id);
        wlo_.assign(n, 1);
        whi_.assign(n, 0);
        constexpr i64 lim = 1 << 24;
        auto rng = [&](const Inst* x, i64& lo, i64& hi) {
            if (x->is_const()) return lo = hi = x->imm, true;
            if (usize(x->id) >= n || wlo_[x->id] > whi_[x->id]) return false;
            lo = wlo_[x->id], hi = whi_[x->id];
            return true;
        };
        for (Inst* i : b->insts) {
            if (i->ty != Ty::I32 && (i->ty != Ty::I64 || narrow_reduce_ == Ty::None)) continue;
            i64 lo = 0, hi = -1, a0, a1, b0, b1;
            bool ra = !i->ops.empty() && rng(i->ops[0], a0, a1), rb = i->ops.size() > 1 && rng(i->ops[1], b0, b1);
            switch (i->op) {
                case Op::Load:
                    if (i->mem == Ty::I8) lo = i->mem_signed ? -128 : 0, hi = i->mem_signed ? 127 : 255;
                    if (i->mem == Ty::I16) lo = i->mem_signed ? -32768 : 0, hi = i->mem_signed ? 32767 : 65535;
                    break;
                case Op::SExt: if (ra) lo = a0, hi = a1; break;
                case Op::ZExt: if (ra && a0 >= 0) lo = a0, hi = a1; break;
                case Op::ZExt8: lo = 0, hi = 255; break;
                case Op::SExt8: lo = -128, hi = 127; break;
                case Op::ZExt16: lo = 0, hi = 65535; break;
                case Op::SExt16: lo = -32768, hi = 32767; break;
                case Op::Add: if (ra && rb) lo = a0 + b0, hi = a1 + b1; break;
                case Op::Sub: if (ra && rb) lo = a0 - b1, hi = a1 - b0; break;
                case Op::Neg: if (ra) lo = -a1, hi = -a0; break;
                case Op::Mul:
                    if (ra && rb) {
                        i64 p[4] = {a0 * b0, a0 * b1, a1 * b0, a1 * b1};
                        lo = *std::min_element(p, p + 4), hi = *std::max_element(p, p + 4);
                    }
                    break;
                case Op::Select: {
                    i64 c0, c1;
                    if (rng(i->ops[1], a0, a1) && rng(i->ops[2], c0, c1)) lo = std::min(a0, c0), hi = max(a1, c1);
                    break;
                }
                case Op::Eq: case Op::Ne: case Op::Slt: case Op::Sle: case Op::Sgt: case Op::Sge:
                case Op::Ult: case Op::Ule: case Op::Ugt: case Op::Uge: lo = 0, hi = 1; break;
                case Op::Shr:
                case Op::Sar:
                    if (ra && rb && (a0 >= 0 || i->op == Op::Sar) && b0 == b1 && b0 >= 0 && b0 < 31)
                        lo = a0 >> b0, hi = a1 >> b0;
                    break;
                case Op::Shl:
                    if (ra && rb && b0 == b1 && b0 >= 0 && b0 < 24) lo = a0 * (i64{1} << b0), hi = a1 * (i64{1} << b0);
                    break;
                case Op::Or:
                case Op::Xor:
                    if (ra && rb && a0 >= 0 && b0 >= 0) lo = 0, hi = i64(std::bit_ceil(u64(max(a1, b1)) + 1)) - 1;
                    break;
                case Op::And:
                    if (rb && b0 == b1 && b0 >= 0) lo = 0, hi = b0;
                    else if (ra && rb && a0 >= 0 && b0 >= 0) lo = 0, hi = std::min(a1, b1);
                    break;
                default: break;
            }
            if (lo <= hi && lo > -lim && hi < lim) wlo_[i->id] = i32(lo), whi_[i->id] = i32(hi);
        }
    }
    bool word_mask_uses(const Inst* i, Block* b, int depth) const {
        if (depth == 0) return false;
        for (Block* x : f_.blocks)
            for (Inst* u : x->insts)
                for (usize k = 0; k < u->ops.size(); ++k) {
                    if (u->ops[k] != i) continue;
                    if (x != b) return false;
                    if (u->op == Op::Select && k == 0) continue;
                    if ((u->op == Op::And || u->op == Op::Or) && word_mask_like(u->ops[1 - k], b, depth - 1)
                        && word_mask_uses(u, b, depth - 1))
                        continue;
                    return false;
                }
        return true;
    }
    bool word_mask_like(const Inst* x, Block* b, int depth) const {
        if (x->block != b || depth == 0) return false;
        if (x->op >= Op::Eq && x->op <= Op::Sge) return true;
        return (x->op == Op::And || x->op == Op::Or) && word_mask_like(x->ops[0], b, depth - 1)
            && word_mask_like(x->ops[1], b, depth - 1);
    }
    bool unsigned_ = false;
    int shift_ = 0;
    struct Induction {
        Inst* val;
        i64 k;
    };
    Vec<Induction> inds_;
    Vec<u8> is_ind_;
    bool is_ind(const Inst* i) const { return usize(i->id) < is_ind_.size() && is_ind_[i->id]; }
    Inst* lane_steps(Block* at, i64 k) {
        u8 bytes[32] = {};
        usize sz = ty_size(lane_);
        for (i64 l = 0; l < vector_bytes_ / i64(sz); ++l) {
            auto x = i64(u64(l) * u64(k));
            std::memcpy(bytes + usize(l) * sz, &x, sz);
        }
        return local_vconst(f_, at, bytes, usize(vector_bytes_), vt_, lane_);
    }
    Vec<Reduction> reds_;

    static int shift_of(Ty mem) { return mem == Ty::I8 ? 0 : mem == Ty::I16 ? 1 : mem == Ty::I32 ? 2 : 3; }
    bool is_lane_address(Inst* a, Inst* iv, Block* body, Inst** base, int shift = -1) const {
        if (shift < 0) shift = shift_;
        if (walk_) {
            *base = a == iv ? IRBuilder(f_).entry_const(Ty::I64, 0) : walk_offset(a, iv, body);
            return *base && shift == walk_load_shift_;
        }
        IndexAddr d = decompose(a, iv, body);
        if (rev_) return d.take(d.rev && d.shift == shift, base);
        return d.take(d.fwd(shift) || (mix_ && d.key && d.shift == shift && shift == shift_ && shift >= 2), base);
    }

    bool narrowing_store(const Inst* i) const {
        return i->op == Op::Store && (i->mem == Ty::I8 || i->mem == Ty::I16) && lane_ == Ty::I32 && full_
            && !narrow_ && !word_ && !walk_ && !rev_ && !arms_.arm;
    }
    Vec<u8> sat_;
    static bool is_ubyte(const Inst* x) {
        return (x->op == Op::Load && x->mem == Ty::I8 && !x->mem_signed) || x->op == Op::ZExt8;
    }
    bool byte_average(const Inst* i, const Vec<u8>& vec) const {
        if (lane_ != Ty::I8 || (i->op != Op::Shr && i->op != Op::Sar) || !i->ops[1]->is_const(1))
            return false;
        const Inst* a = i->ops[0];
        return a->op == Op::Add && a->ty == Ty::I32 && is_ubyte(a->ops[0]) && is_ubyte(a->ops[1]) && vec[a->ops[0]->id]
            && vec[a->ops[1]->id];
    }
    i64 lane_max() const { return lane_ == Ty::I8 ? 255 : 65535; }
    bool lane_unsigned(const Inst* x) const { return narrow_ && in_range(x, 0, lane_max()); }
    int sat_op(const Inst* i, Inst** x, Inst** y) const {
        int k = saturating_op(i, x, y);
        if (k || !target_has_neon || !narrow_ || word_ || i->op != Op::Select || i->ops[0]->ops.size() != 2) return k;
        i64 h = lane_max() / 2;
        auto fits = [&](const Inst* v) { return in_range(v, -h - 1, h); };
        if (int m = select_minmax(i)) {
            *x = i->ops[1], *y = i->ops[2];
            return (lane_unsigned(*x) && lane_unsigned(*y)) || ((m == 1 || m == -1) && fits(*x) && fits(*y)) ? minmax_form : 0;
        }
        Vec<const Inst*> parts;
        *x = *y = i->ops[0]->ops[0];
        return is_abs(i, *x, parts) && fits(*x) ? abs_form : 0;
    }
    static constexpr int minmax_form = 5, abs_form = 6;
    int saturating_op(const Inst* i, Inst** x, Inst** y) const {
        if (i->op != Op::Select) return 0;
        const Inst* c = i->ops[0];
        if (int m = narrow_ ? select_minmax(i) : 0; m == -1 || m == -2) {
            Inst* s = i->ops[1]->is_const(lane_max()) ? i->ops[2] : i->ops[2]->is_const(lane_max()) ? i->ops[1] : nullptr;
            if (!s || s->op != Op::Add || !lane_unsigned(s->ops[0]) || !lane_unsigned(s->ops[1])) return 0;
            *x = s->ops[0], *y = s->ops[1];
            return 2;
        }
        bool sg = c->op == Op::Sgt || c->op == Op::Sge, sl = c->op == Op::Slt || c->op == Op::Sle;
        bool ge = c->op == Op::Uge || c->op == Op::Ugt || sg, lt = c->op == Op::Ult || c->op == Op::Ule || sl;
        if (!ge && !lt) return 0;
        auto low = [&](const Inst* a) {
            bool e8 = a->op == Op::ZExt8 || a->op == Op::SExt8, e16 = a->op == Op::ZExt16 || a->op == Op::SExt16;
            return narrow_ && ((e8 && lane_ == Ty::I8) || (e16 && lane_ == Ty::I16)) ? a->ops[0] : a;
        };
        const Inst* d = low(ge ? i->ops[1] : i->ops[2]);
        const Inst* z = low(ge ? i->ops[2] : i->ops[1]);
        if (narrow_ && d->op == Op::Sub && z->op == Op::Sub && d->ops[0] == c->ops[0] && d->ops[1] == c->ops[1]
            && z->ops[0] == d->ops[1] && z->ops[1] == d->ops[0]) {
            *x = d->ops[0], *y = d->ops[1];
            if (lane_unsigned(*x) && lane_unsigned(*y)) return 3;
            i64 h = lane_max() / 2;
            return (sg || sl) && in_range(*x, -h - 1, h) && in_range(*y, -h - 1, h) && (lane_ == Ty::I16 || full_)
                ? 4 : 0;
        }
        bool flip = d->is_const(0);
        if (flip) std::swap(d, z);
        if (!z->is_const(0) || d->op != Op::Sub || d->ops[0] != c->ops[flip] || d->ops[1] != c->ops[!flip]) return 0;
        *x = d->ops[0];
        *y = d->ops[1];
        return (sg || sl) && (!lane_unsigned(*x) || !lane_unsigned(*y)) ? 0 : 1;
    }
    bool lane_signed(const Inst* x) const {
        const i64 h = lane_max() / 2;
        return narrow_ && in_range(x, -h - 1, h);
    }
    bool round_average(const Inst* i, const Vec<u8>* vec, Inst** x, Inst** y) const {
        if (!narrow_ || (i->op != Op::Shr && i->op != Op::Sar) || i->ty != Ty::I32 || !i->ops[1]->is_const(1)) return false;
        const Inst* a = i->ops[0];
        if (a->op != Op::Add) return false;
        Inst* t[2];
        if (a->ops[1]->is_const(1) && a->ops[0]->op == Op::Add) {
            t[0] = a->ops[0]->ops[0], t[1] = a->ops[0]->ops[1];
        } else {
            int s = a->ops[0]->op == Op::Add && a->ops[0]->ops[1]->is_const(1) ? 0 : 1;
            if (a->ops[s]->op != Op::Add || !a->ops[s]->ops[1]->is_const(1)) return false;
            t[0] = a->ops[s]->ops[0], t[1] = a->ops[1 - s];
        }
        *x = t[0], *y = t[1];
        return lane_unsigned(t[0]) && lane_unsigned(t[1]) && (!vec || ((*vec)[t[0]->id] && (*vec)[t[1]->id]));
    }
    bool byte_shift(const Inst* i) const {
        return lane_ == Ty::I8 && i->ty == Ty::I32 && i->ops[1]->is_const() && i->ops[1]->imm >= 0 && i->ops[1]->imm <= 7
            && (i->op == Op::Shl || lane_unsigned(i->ops[0]));
    }
    struct NarrowCompare {
        enum Kind { None, Equal, Greater, AtMost, AtLeast };
        Inst* a = nullptr;
        Inst* b = nullptr;
        i64 bias = 0;
        Kind kind = None;
        bool inverse = false;
    };
    NarrowCompare narrow_compare(const Inst* i) const {
        using K = NarrowCompare::Kind;
        Inst *a = i->ops[0], *b = i->ops[1];
        const bool uns = i->op >= Op::Ult;
        bool sl = lane_signed(a) && lane_signed(b), ul = lane_unsigned(a) && lane_unsigned(b);
        if (a->ty != Ty::I32 || !(sl || ul) || (uns && !(in_range(a, 0, lane_max()) && in_range(b, 0, lane_max())))) return {};
        if (i->op == Op::Eq || i->op == Op::Ne) return {a, b, 0, K::Equal, i->op == Op::Ne};
        const bool gt = i->op == Op::Sgt || i->op == Op::Ugt, ge = i->op == Op::Sge || i->op == Op::Uge;
        const bool lt = i->op == Op::Slt || i->op == Op::Ult, strict = gt || lt;
        const i64 h = lane_max() / 2;
        if (sl) {
            if (strict) return gt ? NarrowCompare{a, b, 0, K::Greater} : NarrowCompare{b, a, 0, K::Greater};
            if (b->is_const() && b->imm > -h && b->imm < h)
                return ge ? NarrowCompare{a, b, -1, K::Greater} : NarrowCompare{b, a, 1, K::Greater};
            return ge ? NarrowCompare{b, a, 0, K::Greater, true} : NarrowCompare{a, b, 0, K::Greater, true};
        }
        if (!strict) return {a, b, 0, ge ? K::AtLeast : K::AtMost};
        if (b->is_const() && b->imm > 0 && b->imm < lane_max()) return {a, b, gt ? 1 : -1, gt ? K::AtLeast : K::AtMost};
        return {a, b, 0, gt ? K::AtMost : K::AtLeast, true};
    }
    static bool clean_u16(const Inst* x) {
        return (x->op == Op::Load && x->mem == Ty::I16 && !x->mem_signed) || x->op == Op::ZExt16;
    }

    static bool reversed_address(Inst* a, Inst* iv, Block* body, Inst** base, int shift) {
        IndexAddr d = decompose(a, iv, body);
        return d.take(d.rev && d.shift == shift, base);
    }

    bool rev_index_address(Inst* a, Inst* iv, Block* body, Inst** base, Inst** k, int shift) const {
        IndexAddr d = decompose(a, iv, body);
        if (!d.key || d.shift != shift || shift != shift_ || shift < 2) return false;
        if (k) *k = d.key;
        return d.take(true, base);
    }
    bool is_rev_access(Inst* a, Inst* iv, Block* body) const {
        Inst* base;
        return mix_ && rev_index_address(a, iv, body, &base, nullptr, shift_);
    }
    Inst* lane_reverse(Block* g, Block* v, Inst* x) {
        bool y = vt_ == Ty::V256, q = lane_ == Ty::I64;
        if (y && q) {
            Inst* r = vmake(v, Op::VOp, {x});
            r->imm = 0x00 | 2 << vop_map_shift | vop_w | vop_unary | vop_has_imm | 0x1B << vop_imm_shift | vop_l256
                | vop_d256 | vop_x256 | vop_vex;
            return r;
        }
        if (y) {
            if (rev_perm_.first != g) {
                u8 w[32];
                for (int l = 0; l < 32; ++l) w[l] = l % 4 ? 0 : u8(7 - l / 4);
                rev_perm_ = {g, local_vconst(f_, g, w, 32, Ty::V256, Ty::I32)};
            }
            Inst* r = vmake(v, Op::VOp, {rev_perm_.second, x});
            r->imm = 0x36 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
            return r;
        }
        Inst* r = vmake(v, Op::VOp, {x});
        r->imm = 0x70 | vop_unary | vop_has_imm | i64{q ? 0x4E : 0x1B} << vop_imm_shift;
        return r;
    }
    bool match_mixed(Block* b, const CountedLoop& c) {
        mix_ = false;
        radr_.clear();
        rkey_.clear();
        if (walk_ || rev_ || arms_.arm || narrow_ || word_ || (lane_ != Ty::I32 && lane_ != Ty::I64)) return false;
        mix_ = true;
        usize n = usize(f_.next_id);
        radr_.assign(n, 0);
        Vec<Inst*> addrs;
        for (Inst* i : b->insts) {
            Inst *base, *k;
            if (i->op != Op::Load && i->op != Op::Store) continue;
            if (i->mem != lane_) return mix_ = false;
            if (!rev_index_address(i->ops[0], c.iv, b, &base, &k, shift_)) continue;
            for (auto [rb, rk] : rkey_)
                if (rb == base && rk != k) return mix_ = false;
            rkey_.push_back({base, k});
            Inst* sh = i->ops[0]->ops[0]->block == b ? i->ops[0]->ops[0] : i->ops[0]->ops[1];
            radr_[sh->id] = radr_[sh->ops[0]->id] = 1;
            addrs.push_back(i->ops[0]);
        }
        if (rkey_.empty()) return mix_ = false;
        for (Inst* u : insts_of(f_))
            for (Inst* o : u->ops)
                if (is_radr(o) && !is_radr(u) && !contains(addrs, u))
                    return mix_ = false;
        for (Inst* st : b->insts) {
            if (st->op != Op::Store) continue;
            Inst* sb;
            bool srev = rev_index_address(st->ops[0], c.iv, b, &sb, nullptr, shift_);
            if (!srev && !is_lane_address(st->ops[0], c.iv, b, &sb, shift_of(st->mem))) continue;
            for (Inst* o : b->insts) {
                if ((o->op != Op::Load && o->op != Op::Store) || o == st) continue;
                Inst* ob;
                bool orev = rev_index_address(o->ops[0], c.iv, b, &ob, nullptr, shift_);
                if (!orev && !is_lane_address(o->ops[0], c.iv, b, &ob, shift_of(o->mem))) continue;
                if (ob == sb && (srev || orev)) return mix_ = false;
            }
        }
        return true;
    }

    static Inst* ext_user(const Inst* ld, const Block* b) {
        if (ld->op != Op::Load || ld->ty != Ty::I32 || ty_size(ld->mem) > 4) return nullptr;
        Inst* e = nullptr;
        for (Inst* i : b->insts)
            for (Inst* o : i->ops)
                if (o == ld) {
                    if (e || (i->op != Op::SExt && i->op != Op::ZExt) || i->ty != Ty::I64) return nullptr;
                    e = i;
                }
        if (e && e->op == Op::ZExt && ty_size(ld->mem) < 4 && ld->mem_signed) return nullptr;
        return e;
    }
    struct Widened {
        Inst* wide_op;
        Inst* narrow_op;
        Op ext;
        Inst* next;
    };
    Vec<Widened> widened_;
    void undo_widened_and_offsets(Block* b) {
        undo_offsets(b);
        unwiden_compares(b);
        for (usize k = widened_.size(); k-- > 0;) {
            const Widened& w = widened_[k];
            b->erase_inst(w.wide_op->ops[0]);
            b->erase_inst(w.wide_op->ops[1]);
            w.wide_op->op = w.ext;
            set_operands(w.wide_op, {w.narrow_op});
            b->insert_at(b->index_of(w.next), w.narrow_op);
        }
        widened_.clear();
    }
    void widen_bitwise_of_loads(Block* b) {
        widened_.clear();
        auto only_use = [&](const Inst* d) {
            if (used_outside_block(d)) return false;
            return uses_in(b, d) == 1;
        };
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* e = b->insts[k];
            if ((e->op != Op::SExt && e->op != Op::ZExt) || e->ty != Ty::I64) continue;
            Inst* x = e->ops[0];
            bool zext = e->op == Op::ZExt;
            if ((x->op == Op::And || x->op == Op::Or || x->op == Op::Xor || (x->op == Op::Shr && zext)) && x->block == b
                && x->ops[1]->is_const() && x->ops[0]->op == Op::Load && x->ops[0]->ty == Ty::I32
                && x->ops[0]->mem == Ty::I32 && x->ops[0]->block == b && only_use(x) && only_use(x->ops[0])) {
                i64 v = x->ops[1]->imm;
                Inst* e0 = f_.new_inst(e->op, Ty::I64);
                set_operands(e0, {x->ops[0]});
                widened_.push_back({e, x, e->op, b->insts[b->index_of(x) + 1]});
                e->op = x->op;
                set_operands(e, {e0, ib_.entry_const(Ty::I64, zext ? i64(u32(v)) : v)});
                b->replace_at(b->index_of(x), e0);
                continue;
            }
            if ((x->op != Op::And && x->op != Op::Or && x->op != Op::Xor) || x->ty != Ty::I32 || x->block != b) continue;
            Inst* l0 = x->ops[0];
            Inst* l1 = x->ops[1];
            bool ok = l0 != l1 && only_use(x);
            for (Inst* l : {l0, l1})
                ok = ok && l->op == Op::Load && l->ty == Ty::I32 && l->mem == Ty::I32 && l->block == b && only_use(l);
            if (!ok) continue;
            Inst* e0 = f_.new_inst(e->op, Ty::I64);
            Inst* e1 = f_.new_inst(e->op, Ty::I64);
            set_operands(e0, {l0});
            set_operands(e1, {l1});
            widened_.push_back({e, x, e->op, b->insts[b->index_of(x) + 1]});
            e->op = x->op;
            set_operands(e, {e0, e1});
            b->erase_inst(x);
            usize at = b->index_of(e);
            Inst* pair[] = {e0, e1};
            b->insert_range(at, pair, pair + 2);
            k = at + 2;
        }
    }
    struct WideCmp {
        Inst* cmp;
        Inst* ld;
        Inst* k;
    };
    Vec<WideCmp> wide_cmps_;
    Vec<Pair<Inst*, Inst*>> moved_exts_;
    void widen_compares_of_loads(Block* b) {
        wide_cmps_.clear();
        moved_exts_.clear();
        for (Inst* ld : b->insts) {
            if (ld->op != Op::Load || ld->ty != Ty::I32 || ld->mem != Ty::I32) continue;
            Inst* e = nullptr;
            usize ne = 0;
            Vec<Inst*> cmps;
            bool ok = true;
            for (Inst* u : b->insts)
                for (usize k = 0; k < u->ops.size(); ++k) {
                    if (u->ops[k] != ld) continue;
                    if ((u->op == Op::ZExt || u->op == Op::SExt) && u->ty == Ty::I64) e = u, ++ne;
                    else if (u->op >= Op::Eq && u->op <= Op::Uge && u->ops.size() == 2 && u->ops[1 - k]->is_const()
                             && u->ops[0] != u->ops[1])
                        cmps.push_back(u);
                    else ok = false;
                }
            if (!ok || ne != 1 || cmps.empty() || used_outside_block(ld)) continue;
            bool zext = e->op == Op::ZExt;
            for (Inst* c : cmps)
                ok = ok && (c->op <= Op::Ne || (zext ? c->op >= Op::Ult : c->op < Op::Ult));
            if (!ok) continue;
            moved_exts_.push_back({e, b->insts[b->index_of(e) + 1]});
            b->erase_inst(e);
            b->insert_at(b->index_of(ld) + 1, e);
            for (Inst* c : cmps) {
                usize kc = c->ops[0] == ld ? 1 : 0;
                Inst* k = c->ops[kc];
                i64 v = zext ? i64(u32(k->imm)) : i64(i32(k->imm));
                set_operand(c, 1 - kc, e);
                set_operand(c, kc, ib_.entry_const(Ty::I64, v));
                wide_cmps_.push_back({c, ld, k});
            }
        }
    }
    void unwiden_compares(Block* b) {
        for (usize k = moved_exts_.size(); k-- > 0;) {
            auto [e, next] = moved_exts_[k];
            b->erase_inst(e);
            b->insert_at(b->index_of(next), e);
        }
        moved_exts_.clear();
        for (const WideCmp& w : wide_cmps_) {
            usize kc = w.cmp->ops[1]->is_const() ? 1 : 0;
            set_operand(w.cmp, 1 - kc, w.ld);
            set_operand(w.cmp, kc, w.k);
        }
        wide_cmps_.clear();
    }
    struct HighProduct {
        const Inst *low, *shift, *mul, *ext;
        Inst* x;
        i64 factor, count;
        bool uns, more = false;
    };
    Vec<HighProduct> highs_;
    const HighProduct* high_of(const Inst* t) const {
        for (const HighProduct& h : highs_)
            if (h.low == t) return &h;
        return nullptr;
    }
    bool high_part(const Inst* i) const {
        return any_of(highs_, [i](const HighProduct& h) { return i == h.shift || i == h.mul || i == h.ext; });
    }
    void find_high_products(const Block* b) {
        highs_.clear();
        if constexpr (!target_has_neon) return;
        for (const Inst* t : b->insts) {
            if (t->op != Op::Trunc || t->ty != Ty::I32) continue;
            const Inst* s = t->ops[0];
            if (s->op == Op::MulHU && s->block == b && s->ops[1]->is_const() && s->ops[0]->op == Op::ZExt && s->ops[0]->block == b
                && s->ops[0]->ops[0]->ty == Ty::I32 && uses_in(f_, s) == 1 && uses_in(f_, s->ops[0]) == 1 && s->ops[1]->imm) {
                u64 m = u64(s->ops[1]->imm), d = ~u64{0} / m;
                for (int k = 0; k < 2; ++k, ++d) {
                    if (d < 3 || d > u64{1} << 31 || !(d & (d - 1)) || ~u64{0} / d + 1 != m) continue;
                    int l = 64 - __builtin_clzll(d - 1);
                    highs_.push_back({t, s, s, s->ops[0], s->ops[0]->ops[0], i64((((u64{1} << l) - d) << 32) / d + 1), l - 1, true, true});
                    break;
                }
                continue;
            }
            if ((s->op != Op::Shr && s->op != Op::Sar) || s->block != b || !s->ops[1]->is_const() || s->ops[1]->imm < 32 || s->ops[1]->imm > 63) continue;
            const Inst* m = s->ops[0];
            if (m->op != Op::Mul || m->ty != Ty::I64 || m->block != b || !m->ops[1]->is_const()) continue;
            const Inst* e = m->ops[0];
            i64 c = m->ops[1]->imm;
            bool uns = e->op == Op::ZExt;
            if ((!uns && e->op != Op::SExt) || e->block != b || e->ops[0]->ty != Ty::I32 || uns != (s->op == Op::Shr)
                || (uns ? c < 0 || c > i64{0xFFFFFFFF} : c != i32(c) && c != i64(u32(c))))
                continue;
            if (uses_in(f_, s) == 1 && uses_in(f_, m) == 1 && uses_in(f_, e) == 1)
                highs_.push_back({t, s, m, e, e->ops[0], c, s->ops[1]->imm - 32, uns, !uns && c != i32(c)});
        }
    }
    static bool sums_wide(const Inst* ld, const Block* b) {
        if (!target_has_neon || ld->mem != Ty::I32) return false;
        const Inst* e = ext_user(ld, b);
        for (const Inst* u : b->insts)
            for (const Inst* o : u->ops)
                if (o == e && ((u->op != Op::Add && u->op != Op::Sub) || (u->ops[0]->op != Op::Phi && u->ops[1]->op != Op::Phi)))
                    return false;
        return true;
    }
    static bool wide_mul(const Inst* m, const Block* b) {
        const Inst* x = m->ops[0];
        const Inst* y = m->ops[1];
        if (x->op != y->op || (x->op != Op::SExt && x->op != Op::ZExt)) return false;
        for (const Inst* e : {x, y})
            if (e->block != b || ty_size(e->ops[0]->mem) != 4 || ext_user(e->ops[0], b) != e) return false;
        return true;
    }
    static bool count_tree(const Inst* x, const Block* b, int depth) {
        if (x->block != b || depth == 0 || x->ty != Ty::I32) return false;
        if (x->op >= Op::Eq && x->op <= Op::Uge) return x->ops[0]->ty == Ty::I32 || x->ops[0]->ty == Ty::I64;
        return (x->op == Op::And || x->op == Op::Or) && count_tree(x->ops[0], b, depth - 1)
            && count_tree(x->ops[1], b, depth - 1);
    }
    Vec<u8> cnt_;
    bool in_count(const Inst* i) const { return usize(i->id) < cnt_.size() && cnt_[i->id]; }
    void mark_count(const Inst* x) {
        cnt_[x->id] = 1;
        if (x->op == Op::And || x->op == Op::Or) mark_count(x->ops[0]), mark_count(x->ops[1]);
    }
    static bool ext_signed(const Inst* ld, const Inst* e) {
        return e && ty_size(ld->mem) == 4 ? e->op == Op::SExt : ld->mem_signed;
    }

    bool is_element_address(Inst* a, Inst* iv, Block* body, Inst** base) const {
        for (int s = shift_; s >= 0; --s)
            if (is_lane_address(a, iv, body, base, s)) return true;
        return false;
    }

    bool match_narrow_reduction(Block* b, CountedLoop& c) {
        narrow_reduce_ = Ty::None;
        if (vector_bytes_ != 32 || size_ || arms_.arm || !tri_.empty()) return false;
        bool bytes = true, loads = false, reduces = false;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Store) return false;
            reduces |= i->op == Op::Phi && i != c.iv;
            if (i->op != Op::Load) continue;
            if ((i->mem != Ty::I8 && i->mem != Ty::I16) || (i->ty != Ty::I32 && i->ty != Ty::I64)) return false;
            bytes &= i->mem == Ty::I8;
            loads = true;
        }
        if (!loads || !reduces) return false;
        for (Ty lane : {Ty::I8, Ty::I16}) {
            if (lane == Ty::I8 && (!bytes || half_step_)) continue;
            narrow_reduce_ = lane;
            word_ = bytes && lane == Ty::I16;
            if (match_lanes(b, c)) return true;
        }
        narrow_reduce_ = Ty::None;
        return word_ = false;
    }
    i64 magnitude(const Inst* x) const {
        if (x->is_const()) return x->imm < 0 ? -x->imm : x->imm;
        return max(i64(whi_[x->id]), -i64(wlo_[x->id]));
    }
    bool sum_terms(Reduction& r, Inst* x, bool minus, const Block* b, int depth) const {
        if (x->block == b && (x->op == Op::SExt || x->op == Op::ZExt) && x->ops[0]->ty == Ty::I32 && lane_ == Ty::I16) {
            Inst* y = x->ops[0];
            const bool product = y->op == Op::Mul && lane_signed(y->ops[0]) && lane_signed(y->ops[1]);
            if (in_range(y, x->op == Op::ZExt ? 0 : INT32_MIN, INT32_MAX) || (product && (x->op == Op::SExt || y->ops[0] == y->ops[1])))
                x = y;
        }
        const bool open = x->block == b && (x->ty == Ty::I32 || x->ty == Ty::I64);
        if (open && depth && (x->op == Op::Add || x->op == Op::Sub || x->op == Op::Neg) && !lane_signed(x)) {
            bool ok = sum_terms(r, x->ops[0], minus != (x->op == Op::Neg), b, depth - 1);
            return ok && (x->op == Op::Neg || sum_terms(r, x->ops[1], minus != (x->op == Op::Sub), b, depth - 1));
        }
        if (lane_ == Ty::I8) return r.terms.push_back({x, nullptr, minus}), lane_unsigned(x) && r.terms.size() == 1;
        if (open && x->op == Op::Mul && lane_signed(x->ops[0]) && lane_signed(x->ops[1]))
            return r.terms.push_back({x->ops[0], x->ops[1], minus}), true;
        return r.terms.push_back({x, nullptr, minus}), lane_signed(x);
    }
    bool narrow_reduction(Reduction& r, const Block* b) {
        Inst *i = r.phi, *u = r.upd;
        const bool byte = lane_ == Ty::I8;
        if (i->ty == Ty::I32 && u->op == Op::Select) {
            r.minmax = select_minmax(u);
            r.val = u->ops[u->ops[1] == i ? 2 : 1];
            r.cmp = u->ops[0];
            if (!r.minmax || r.val == i || r.cmp->block != b) return false;
            const i64 top = r.minmax == 2 || r.minmax == -2 ? 0 : -lane_max() / 2 - 1;
            r.narrow = Reduction::Lanes;
            return in_range(r.val, max(top, i64{0}), lane_max()) || (top && lane_signed(r.val));
        }
        if (i->ty == Ty::I32 && (u->op == Op::ZExt8 || u->op == Op::SExt8 || u->op == Op::ZExt16 || u->op == Op::SExt16)) {
            r.ext = u, r.inner = u->ops[0];
            if (r.inner->block != b || uses_in(f_, r.inner) != 1) return false;
            u = r.inner;
        }
        r.op = u->op;
        if (u->ops.size() != 2 || (u->ops[0] == i) == (u->ops[1] == i) || (u->op == Op::Sub && u->ops[0] != i)) return false;
        r.val = u->ops[u->ops[0] == i ? 1 : 0];
        if (u->op == Op::And || u->op == Op::Or || u->op == Op::Xor) {
            r.narrow = Reduction::Lanes;
            return i->ty == Ty::I32 && (lane_unsigned(r.val) || lane_signed(r.val));
        }
        if ((u->op != Op::Add && u->op != Op::Sub) || r.val->block != b) return false;
        if (i->ty == Ty::I64 && (r.val->op == Op::SExt || r.val->op == Op::ZExt)) r.wide = r.val, r.val = r.val->ops[0];
        r.narrow = byte ? Reduction::Sad : i->ty == Ty::I64 ? Reduction::Qwords : Reduction::Dwords;
        if (count_tree(r.val, b, 6)) {
            if (r.wide) r.zext = r.wide, r.wide = nullptr, r.narrow = Reduction::Sad;
            return r.count = true;
        }
        const bool square = r.val->op == Op::Mul && r.val->ops[0] == r.val->ops[1];
        if (r.wide && r.wide->op == Op::ZExt && (r.val->ty != Ty::I32 || (!square && !in_range(r.val, 0, INT32_MAX)))) return false;
        if (!sum_terms(r, r.val, false, b, 4)) return false;
        r.most = 0, r.positive = true;
        for (const auto& t : r.terms) {
            r.most += 2 * magnitude(t.x) * (t.y ? magnitude(t.y) : 1);
            r.positive &= !t.minus && (t.x == t.y || (in_range(t.x, 0, INT32_MAX) && (!t.y || in_range(t.y, 0, INT32_MAX))));
        }
        return r.narrow != Reduction::Qwords || r.most <= INT32_MAX || (r.terms.size() == 1 && r.most <= i64{1} << 31);
    }

    bool match(Block* b, CountedLoop& c) {
        word_ = false;
        if (!counted_loop(b, c)) return false;
        if (match_narrow_reduction(b, c)) return true;
        if (wide_sums_only_) return false;
        if (!half_step_ && match_lanes(b, c)) return true;
        if (!full_ || arms_.arm) return false;
        bool bytes = false, words = false;
        for (Inst* i : b->insts)
            if (i->op == Op::Load || i->op == Op::Store) {
                if (target_has_neon && i->mem == Ty::I16 && (i->op == Op::Store || i->ty == Ty::I32)) {
                    words = true, bytes |= i->op == Op::Store;
                    continue;
                }
                if (i->mem != Ty::I8 || (i->op == Op::Load && i->ty != Ty::I32)) return false;
                bytes |= i->op == Op::Store;
            }
        if (!bytes) return false;
        Vec<Inst*> moved, body = b->insts;
        Vec<Pair<Inst*, OpList>> was;
        for (Inst* a : b->insts) {
            if (a->op != Op::Add || a->ty != Ty::I64) continue;
            for (int s = 0; s < 2; ++s) {
                Inst* x = a->ops[s];
                Inst* d = a->ops[1 - s];
                if (x->block == b || d->block != b || (d->op != Op::Sub && d->op != Op::Add) || d->ty != Ty::I64
                    || d->ops[0] != c.iv || d->ops[1]->block == b)
                    continue;
                was.push_back({a, a->ops});
                Inst* nb = ib_.before_terminator(c.pre).make(d->op, Ty::I64, {x, d->ops[1]});
                set_operands(a, {nb, c.iv});
                add_once(moved, d);
                break;
            }
        }
        uses_.invalidate();
        if (!moved.empty())
            b->erase_if([&](Inst* d) {
                return contains(moved, d) && d != c.next
                    && uses_.uses(f_, d) == 0;
            });
        if (!words) {
            word_ = true;
            word_ranges(b);
            if (match_lanes(b, c)) return true;
        }
        word_ = false;
        dword_ = true;
        bool ok = !half_step_ && !(put_off && (*put_off = true)) && match_lanes(b, c);
        dword_ = false;
        if (ok || was.empty()) return ok;
        for (auto& [a, ops] : was) c.pre->erase_inst(a->ops[0]), set_operands(a, ops);
        b->set_insts(body);
        uses_.invalidate();
        return false;
    }

    bool match_lanes(Block* b, CountedLoop& c) {
        widened_.clear();
        wide_cmps_.clear();
        moved_exts_.clear();
        clear_offsets();
        bool ok = match_lanes_widened(b, c);
        if (!ok) undo_widened_and_offsets(b);
        return ok;
    }
    bool fills_small_local(const Block* b, const CountedLoop& c) const {
        if (!c.start->is_const() || !c.bound->is_const() || const_span(c.start, c.bound) > 16) return false;
        return any_of(b->insts, [&](const Inst* i) {
            if (i->op != Op::Load && i->op != Op::Store) return false;
            const Inst* r = object_root(f_, i->ops[0]);
            return r && r->op == Op::Alloca && r->imm <= 128;
        });
    }
    bool match_lanes_widened(Block* b, CountedLoop& c) {
        mix_ = false;
        if (b->preds.size() != 2 || b->succs.size() != 2) return false;
        mask_.clear();
        bool_value_.clear();
        if (!counted_loop(b, c)) return false;
        refused_ = counter_refusal;
        Inst* t = b->terminator();
        Inst* cmp = c.cmp;
        unsigned_ = cmp->op == Op::Ult;
        walk_ = cmp->op == Op::Ne;
        const i64 wstep = c.step;
        if (c.next->ty != Ty::I64 || (walk_ ? wstep != 1 && wstep != 2 && wstep != 4 && wstep != 8 : wstep != 1))
            return false;
        if (c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound)) return false;
        if (target_has_neon && fills_small_local(b, c)) return false;
        if (!arms_.arm) {
            widen_bitwise_of_loads(b);
            widen_compares_of_loads(b);
            offset_addresses(b, c);
        }
        find_high_products(b);
        lane_ = Ty::None;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load && (i->ty == Ty::I32 || i->ty == Ty::I64))
                || (i->op == Op::Store && i->mem != Ty::None)) {
                lane_ = i->mem;
                bool ext = i->op == Op::Load && ext_user(i, b);
                if (i->op == Op::Load && full_ && (ty_size(i->mem) < ty_size(i->ty) || (ext && !sums_wide(i, b) && !high_part(ext_user(i, b))))) {
                    lane_ = ext ? Ty::I64 : i->ty;
                    for (Inst* st : b->insts)
                        if (st->op == Op::Store) {
                            if (!dword_) lane_ = st->mem;
                            break;
                        }
                }
                break;
            }
        bool counter_lanes = false;
        if (lane_ == Ty::None && !word_ && !walk_)
            for (Inst* i : b->insts)
                if ((i->op == Op::Trunc && i->ops[0] == c.iv && i->ty == Ty::I32)
                    || (i->op == Op::Phi && i != c.iv && i->ty == Ty::I32)) {
                    lane_ = Ty::I32, counter_lanes = true;
                    break;
                }
        if (narrow_reduce_ != Ty::None) {
            lane_ = narrow_reduce_;
        } else if (word_) {
            if (lane_ != Ty::I8 || walk_) return false;
            lane_ = Ty::I16;
        }
        narrow_ = lane_ == Ty::I8 || lane_ == Ty::I16;
        if (narrow_ && (!word_ || narrow_reduce_ != Ty::None)) word_ranges(b);
        rev_ = false;
        if (!walk_)
            for (Inst* i : b->insts) {
                Inst* rb;
                if ((i->op == Op::Load || i->op == Op::Store)
                    && reversed_address(i->ops[0], c.iv, b, &rb, shift_of(i->mem))) {
                    rev_ = true;
                    break;
                }
            }
        refused_ = "no integer lane type (32/64-bit accesses; 8/16-bit ones under AVX2, elementwise)";
        if (lane_ != Ty::I32 && lane_ != Ty::I64 && !narrow_) return false;
        bool reduces = false, stores = false, fills = false;
        for (Inst* i : b->insts) {
            reduces |= i->op == Op::Phi && i != c.iv, stores |= i->op == Op::Store;
            if (Inst* v = i->op == Op::Store ? i->ops[1] : nullptr; v && v->op == Op::Phi && v != c.iv && v->block == b) {
                Inst* u = v->ops[c.back_idx];
                fills |= u->op == Op::Add && (u->ops[0] == v) != (u->ops[1] == v) && u->ops[u->ops[0] == v ? 1 : 0]->is_const();
            }
        }
        if (walk_ && (wstep > i64(ty_size(lane_)) || (wstep > 4 && ((stores && !fills) || !reduces))))
            return false;
        vty_ = narrow_ ? Ty::I32 : lane_;
        shift_ = shift_of(lane_);
        walk_load_shift_ = walk_ ? std::countr_zero(u64(wstep)) : shift_;
        match_mixed(b, c);
        reds_.clear();
        inds_.clear();
        usize n = usize(f_.next_id);
        is_ind_.assign(n, 0);
        Vec<u8> vec(n, 0), local(n, 0), is_red_phi(n, 0), is_red_upd(n, 0);
        for (Inst* i : b->insts) local[i->id] = 1;
        refused_ = "a value carried across iterations that is not a reduction or induction it takes";
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv) continue;
            refused_at_ = i;
            if (narrow_ && narrow_reduce_ == Ty::None) return false;
            Inst* u = i->ops[c.back_idx];
            if (u->block != b || u->ty != i->ty) return false;
            if (narrow_) {
                Reduction r{i, u, nullptr, u->op, false};
                if (!narrow_reduction(r, b)) return false;
                reds_.push_back(r);
                is_red_phi[i->id] = 1;
                is_red_upd[u->id] = 1;
                continue;
            }
            if (u->op == Op::Add && i->ty == vty_ && !rev_ && !arms_.arm && (u->ops[0] == i) != (u->ops[1] == i)
                && u->ops[u->ops[0] == i ? 1 : 0]->is_const()) {
                inds_.push_back({i, u->ops[u->ops[0] == i ? 1 : 0]->imm});
                is_ind_[i->id] = 1;
                vec[i->id] = 1;
                continue;
            }
            Reduction r{i, u, nullptr, u->op, false};
            if (u->op == Op::Select) {
                if (i->ty != lane_ || (lane_ != Ty::I32 && (lane_ != Ty::I64 || !full_))) return false;
                Inst* cm = u->ops[0];
                Inst* A = u->ops[1];
                Inst* B = u->ops[2];
                if (cm->block != b || cm->ops.size() != 2 || !((A == i) != (B == i))) return false;
                Inst* v = A == i ? B : A;
                if (v->block == b && (v->op == Op::Add || v->op == Op::Xor || v->op == Op::Or || v->op == Op::And || v->op == Op::Sub)
                    && (v->ops[0] == i) != (v->op != Op::Sub && v->ops[1] == i) && cm->ops[0] != i && cm->ops[1] != i) {
                    if (uses_in(f_, v) != 1) return false;
                    r.op = v->op;
                    r.val = v->ops[0] == i ? v->ops[1] : v->ops[0];
                    r.cond = cm;
                    r.inner = v;
                    r.when_true = B == i;
                    reds_.push_back(r);
                    is_red_phi[i->id] = 1;
                    is_red_upd[u->id] = 1;
                    continue;
                }
                r.minmax = select_minmax(u);
                if (!r.minmax || ((r.minmax == 2 || r.minmax == -2) && !full_)) return false;
                r.cmp = cm;
                r.val = v;
                reds_.push_back(r);
                is_red_phi[i->id] = 1;
                is_red_upd[u->id] = 1;
                continue;
            }
            if ((u->op == Op::SExt8 || u->op == Op::ZExt8 || u->op == Op::SExt16 || u->op == Op::ZExt16)
                && i->ty == Ty::I32 && lane_ == Ty::I32) {
                Inst* x = u->ops[0];
                if (x->block != b || (x->op != Op::Add && x->op != Op::Xor && x->op != Op::Or && x->op != Op::And && !(x->op == Op::Mul && full_))
                    || (x->ops[0] == i) == (x->ops[1] == i))
                    return false;
                if (uses_in(f_, x) != 1) return false;
                r.op = x->op;
                r.val = x->ops[0] == i ? x->ops[1] : x->ops[0];
                r.inner = x;
                r.ext = u;
                reds_.push_back(r);
                is_red_phi[i->id] = 1;
                is_red_upd[u->id] = 1;
                continue;
            }
            if (u->op != Op::Add && u->op != Op::Sub && u->op != Op::Xor && u->op != Op::Or && u->op != Op::And
                && !(u->op == Op::Mul && full_ && lane_ == Ty::I32))
                return false;
            if (u->ops[0] == i) r.val = u->ops[1];
            else if (u->ops[1] == i && u->op != Op::Sub) r.val = u->ops[0];
            else return false;
            if (r.val == i) return false;
            if (i->ty == Ty::I64 && (lane_ == Ty::I32 || (lane_ == Ty::I64 && full_)) && u->op == Op::Add
                && r.val->op == Op::ZExt && r.val->block == b && count_tree(r.val->ops[0], b, 6)) {
                r.zext = r.val;
                r.val = r.val->ops[0];
            } else if (!(size_ && vector_bytes_ == 16) && i->ty == Ty::I64 && lane_ == Ty::I32 && !word_
                       && r.val->block == b && (u->op == Op::Add || u->op == Op::Sub)
                       && (r.val->op == Op::SExt || r.val->op == Op::ZExt)) {
                r.wide = r.val;
                r.val = r.val->ops[0];
            } else if (full_ && lane_ == Ty::I64 && i->ty == Ty::I32 && u->op == Op::Add && r.val->block == b && count_tree(r.val, b, 6)) {
                r.low = r.val;
            } else if (target_has_neon && lane_ == Ty::I64 && i->ty == Ty::I32 && u->op == Op::Add && r.val->op == Op::Trunc
                       && r.val->block == b && r.val->ops[0]->block == b && uses_in(f_, r.val) == 1) {
                r.low = r.val;
                r.val = r.val->ops[0];
            } else if (i->ty != lane_) {
                return false;
            }
            if (u->op == Op::Add && !r.wide && (lane_ == Ty::I32 || r.zext || r.low == r.val) && count_tree(r.val, b, 6)) r.count = true;
            if (r.zext && !r.count) return false;
            reds_.push_back(r);
            is_red_phi[i->id] = 1;
            is_red_upd[u->id] = 1;
        }
        uniform_load_.assign(n, 0);
        auto vec_or_invariant = [&](Inst* v) {
            return vec[v->id] || (!local[v->id] && (v->ty == vty_ || (narrow_reduce_ != Ty::None && v->is_const()))) || is_uni(v);
        };
        auto lane_typed = [&](const Inst* i) { return i->ty == vty_ || (narrow_reduce_ != Ty::None && i->ty == Ty::I64); };
        sat_.assign(usize(f_.next_id), 0);
        for (Inst* i : b->insts) {
            Inst *x, *y;
            if (!sat_op(i, &x, &y)) continue;
            if (uses_in(f_, i->ops[0]) != 1) continue;
            sat_[i->id] = 1;
            sat_[i->ops[0]->id] = 2;
        }
        bool saw_mem = false;
        cnt_.assign(usize(f_.next_id), 0);
        bool any_count = false;
        for (const Reduction& r : reds_)
            if (r.count) mark_count(r.val), any_count = true;
        refused_ = "an operation or access without an integer lane form (accesses: a[i] of the lane type)";
        for (Inst* i : b->insts) {
            if (i == c.iv || i == c.next || i == cmp || i == t || is_red_phi[i->id] || is_ind_[i->id] || arm_of(i) == 4
                || sat_[i->id] == 2 || is_radr(i))
                continue;
            refused_at_ = i;
            Inst* base;
            if (is_red_upd[i->id] || in_count(i)) continue;
            if (high_part(i)) continue;
            if (const HighProduct* h = high_of(i)) {
                if (lane_ != Ty::I32 || !vec[h->x->id]) return false;
                vec[i->id] = 1;
                continue;
            }
            bool is_reduction_part = false;
            for (const Reduction& r : reds_)
                is_reduction_part |= r.zext == i || r.wide == i || r.low == i || (r.minmax && r.cmp == i) || r.inner == i;
            if (is_reduction_part) continue;
            if (is_int_compare(i->op)) {
                bool counted = false;
                for (const Reduction& r : reds_) counted |= r.count && r.val == i;
                if (!counted && narrow_ && vector_bytes_ == 32 && !arms_.arm) {
                    if (!vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])
                        || (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]) || !narrow_compare(i).kind
                        || !word_mask_uses(i, b, 4))
                        return false;
                    if (mask_.size() <= usize(i->id)) mask_.resize(usize(f_.next_id), 0);
                    mask_[i->id] = 1;
                    continue;
                }
                if (!counted) {
                    bool q = lane_ == Ty::I64 && full_ && i->ops[0]->ty == Ty::I64;
                    if (narrow_ || (lane_ != Ty::I32 && !q) || (i->ops[0]->ty != Ty::I32 && !q) || !vec_or_invariant(i->ops[0])
                        || !vec_or_invariant(i->ops[1]) || (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]))
                        return false;
                    bool as_mask = false, as_value = false;
                    for (Block* x : f_.blocks)
                        for (Inst* u : x->insts)
                            for (usize k = 0; k < u->ops.size(); ++k)
                                if (u->ops[k] == i) {
                                    if ((x == b && u->op == Op::Select && k == 0) || arm_of(u) == 4) as_mask = true;
                                    else if (x == b && !q && i->ty == vty_ && !arms_.arm) as_value = true;
                                    else return false;
                                }
                    if (as_mask && as_value) return false;
                    auto& set = as_value ? bool_value_ : mask_;
                    if (set.size() <= usize(i->id)) set.resize(usize(f_.next_id), 0);
                    set[i->id] = 1;
                    if (as_value) vec[i->id] = 1;
                    continue;
                }
                return false;
            }
            switch (i->op) {
                case Op::Trunc:
                    if (i->ops[0] != c.iv || i->ty != Ty::I32 || (lane_ != Ty::I32 && !narrow_) || word_ || walk_ || rev_
                        || arms_.arm)
                        return false;
                    inds_.push_back({i, 1});
                    is_ind_[i->id] = 1;
                    vec[i->id] = 1;
                    continue;
                case Op::Shl:
                    if (i->ops[0] == c.iv) {
                        if (walk_ || !i->ops[1]->is_const() || i->ops[1]->imm < 0 || i->ops[1]->imm > shift_) return false;
                        continue;
                    }
                    [[fallthrough]];
                case Op::Shr:
                case Op::Sar:
                    if (word_ && i->op != Op::Shl && i->ops[1]->is_const() && i->ops[1]->imm >= 0 && i->ops[1]->imm <= 15
                        && vec[i->ops[0]->id] && low_shift(i)) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && word_shift(i) && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (Inst *ax, *ay; round_average(i, &vec, &ax, &ay) || (byte_shift(i) && vec[i->ops[0]->id])) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && byte_average(i, vec)) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (narrow_ && (i->op != Op::Shl || lane_ != Ty::I16 || !i->ops[1]->is_const())) return false;
                    if (i->ty != vty_ || (i->op == Op::Sar && lane_ == Ty::I64)
                        || (!vec[i->ops[0]->id] && !(target_has_neon && vec_or_invariant(i->ops[0]) && lane_count(i, vec))))
                        return false;
                    if (i->ops[1]->is_const()
                            ? (i->ops[1]->imm < 0 || i->ops[1]->imm >= i64(ty_size(lane_)) * 8)
                            : local[i->ops[1]->id] != 0 && !lane_count(i, vec))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Bswap:
                case Op::Popcnt:
                    if (!target_has_neon || narrow_ || i->ty != vty_ || !vec[i->ops[0]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Rotl:
                    if (!target_has_neon || narrow_ || i->ty != vty_ || !vec[i->ops[0]->id] || !i->ops[1]->is_const()) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Not:
                case Op::Neg:
                    if (!lane_typed(i) || !vec[i->ops[0]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::SExt:
                case Op::ZExt:
                    if (narrow_reduce_ != Ty::None && i->ty == Ty::I64 && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (lane_ != Ty::I64 || ext_user(i->ops[0], b) != i || !vec[i->ops[0]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::SExt8:
                case Op::ZExt8:
                case Op::SExt16:
                case Op::ZExt16:
                    if (word_ && (i->op == Op::SExt8 || i->op == Op::ZExt8) && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (lane_ == Ty::I32 && !narrow_ && !word_ && i->ty == Ty::I32 && vec[i->ops[0]->id]) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (!narrow_ || !vec[i->ops[0]->id]
                        || ((i->op == Op::SExt8 || i->op == Op::ZExt8) && lane_ != Ty::I8))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Mul:
                    if (!tri_.empty() && i->ty == Ty::I64 && i->ops[0] == c.iv && i->ops[1]->is_const()
                        && i->ops[1]->imm == 3)
                        continue;
                    if (lane_ == Ty::I64 && full_ && i->ty == Ty::I64 && wide_mul(i, b)) {
                        vec[i->id] = 1;
                        continue;
                    }
                    if (!narrow_ && (lane_ != Ty::I32 || !full_) && (lane_ != Ty::I64 || vector_bytes_ != 32)
                        && !two_bit_mul(i))
                        return false;
                    [[fallthrough]];
                case Op::Add:
                    if (i->op == Op::Add && i->ty == Ty::I64
                        && (is_element_address(i, c.iv, b, &base) || (!tri_.empty() && tri_base(i, c.iv, b))))
                        continue;
                    [[fallthrough]];
                case Op::Sub:
                    if (rev_ && i->op == Op::Sub && i->ty == Ty::I64 && is_element_address(i, c.iv, b, &base)) continue;
                    [[fallthrough]];
                case Op::And:
                case Op::Or:
                case Op::Xor:
                    if (narrow_ && (i->op == Op::And || i->op == Op::Or) && is_mask(i->ops[0]) && is_mask(i->ops[1])) {
                        if (!word_mask_uses(i, b, 4)) return false;
                        mask_[i->id] = 1;
                        continue;
                    }
                    if (!lane_typed(i) || !vec_or_invariant(i->ops[0]) || !vec_or_invariant(i->ops[1])) return false;
                    if (!vec[i->ops[0]->id] && !vec[i->ops[1]->id]) return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Select:
                    if (sat_[i->id]) {
                        Inst *x, *y;
                        int k = sat_op(i, &x, &y);
                        bool lanes = (k >= 4 || (lane_unsigned(x) && lane_unsigned(y))) && (vec[x->id] || vec[y->id])
                            && (vec[x->id] || x->is_const()) && (vec[y->id] || y->is_const());
                        bool ok = lanes || k > 1 ? lanes
                            : lane_ == Ty::I16 ? vec[x->id] && !local[y->id] && y->ty == Ty::I32 && clean_u16(x)
                            : lane_ == Ty::I32 && full_ && vec[x->id] && vec_or_invariant(y);
                        if (!ok || i->ty != vty_) return false;
                        vec[i->id] = 1;
                        continue;
                    }
                    if (i->ty != vty_ || !(is_mask(i->ops[0]) || (arms_.both && i->ops[0] == arms_.both))
                        || !vec_or_invariant(i->ops[1])
                        || !vec_or_invariant(i->ops[2]))
                        return false;
                    vec[i->id] = 1;
                    continue;
                case Op::Load:
                    if (is_tri(i)) {
                        if (lane_ != Ty::I32 || !full_ || narrow_ || walk_ || rev_ || mix_ || arms_.arm
                            || !tri_base(i->ops[0], c.iv, b))
                            return false;
                        vec[i->id] = 1;
                        saw_mem = true;
                        continue;
                    }
                    if (i->ops[0]->block != b && !arm_of(i) && i->mem == lane_ && i->ty == vty_ && !narrow_ && !walk_
                        && !rev_ && !mix_) {
                        uniform_load_[i->id] = 1;
                        continue;
                    }
                    if (arm_of(i) && (vector_bytes_ != 32 || (lane_ != Ty::I32 && lane_ != Ty::I64) || i->mem != lane_ || i->ty != lane_))
                        return false;
                    if (i->mem != lane_) {
                        int by = shift_ - shift_of(i->mem);
                        if ((narrow_ && !word_ && narrow_reduce_ == Ty::None && !(target_has_neon && lane_ == Ty::I16 && i->mem == Ty::I8)) || (walk_ && shift_of(i->mem) != walk_load_shift_) || rev_ || !full_ || (i->mem != Ty::I8 && i->mem != Ty::I16 && i->mem != Ty::I32)
                            || (by != 1 && by != 2 && (by != 3 || i->mem != Ty::I8 || vector_bytes_ != 32)))
                            return false;
                    }
                    if ((!lane_typed(i) && !(lane_ == Ty::I64 && ext_user(i, b)))
                        || !is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem)))
                        return false;
                    vec[i->id] = 1;
                    saw_mem = true;
                    continue;
                case Op::Store:
                    if (narrowing_store(i) && is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem))
                        && vec[i->ops[1]->id]) {
                        saw_mem = true;
                        continue;
                    }
                    if ((word_ ? i->mem != Ty::I8 : i->mem != lane_)
                        || !is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem)) || !vec_or_invariant(i->ops[1]))
                        return false;
                    if (arm_of(i) && (vector_bytes_ != 32 || lane_ != Ty::I32)) return false;
                    saw_mem = true;
                    continue;
                default: return false;
            }
        }
        refused_ = "nothing stored or reduced, or a branch condition that is not a lane mask", refused_at_ = nullptr;
        if ((!saw_mem && !counter_lanes) || (arms_.arm && (!is_mask(arms_.cond) || (arms_.cond2 && !is_mask(arms_.cond2))))) return false;
        refused_ = "an access of another width at a store's base (the distance between them changes)";
        for (Inst* i : b->insts)
            if (i->op == Op::Store && narrowing_store(i)) {
                Inst *nb = nullptr, *ob = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &nb, shift_of(i->mem));
                for (Inst* o : b->insts)
                    if ((o->op == Op::Load || o->op == Op::Store) && o->mem != i->mem
                        && is_lane_address(o->ops[0], c.iv, b, &ob, shift_of(o->mem)) && ob == nb)
                        return false;
            }
        for (Inst* i : b->insts)
            if (i->op == Op::Load && i->mem != lane_ && !word_) {
                Inst *lb = nullptr, *sb = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &lb, shift_of(i->mem));
                for (Inst* st : b->insts)
                    if (st->op == Op::Store && is_lane_address(st->ops[0], c.iv, b, &sb) && sb == lb) return false;
            }
        auto count_tree_ok = [&](auto&& self, const Inst* x) -> bool {
            if (x->op == Op::And || x->op == Op::Or) return self(self, x->ops[0]) && self(self, x->ops[1]);
            Inst* a = x->ops[0];
            Inst* y = x->ops[1];
            if (narrow_ && !narrow_compare(x).kind) return false;
            return a->ty == vty_ && vec_or_invariant(a) && vec_or_invariant(y) && (vec[a->id] || vec[y->id]);
        };
        for (const Reduction& r : reds_)
            for (const auto& t : r.terms)
                if (!vec_or_invariant(t.x) || (t.y && !vec_or_invariant(t.y))) return false;
        for (const Reduction& r : reds_)
            if (r.count ? !count_tree_ok(count_tree_ok, r.val) : !vec[r.val->id] || (r.cond && !is_mask(r.cond)))
                return false;
        refused_ = "a reduction's value used other than by its update";
        for (Inst* i : b->insts)
            for (Inst* o : i->ops) {
                bool mm_use = false;
                for (const Reduction& r : reds_)
                    if (r.minmax)
                        mm_use |=
                            (o == r.phi && i == r.cmp) || (o == r.cmp && i == r.upd) || (o == r.val && i == r.cmp);
                    else if (r.cond)
                        mm_use |= (o == r.phi && (i == r.inner || i == r.upd)) || (o == r.inner && i == r.upd);
                    else if (r.ext)
                        mm_use |= (o == r.phi && i == r.inner) || (o == r.inner && i == r.upd);
                if (mm_use) continue;
                if (is_red_phi[o->id] && !(is_red_upd[i->id] && i->ops[0] != i->ops[1])) return false;
                if (is_red_upd[o->id] && !is_red_phi[i->id]) return false;
                if (is_red_phi[o->id]) {
                    bool own = false;
                    for (const Reduction& r : reds_) own |= r.phi == o && r.upd == i;
                    if (!own) return false;
                }
                Inst* ab;
                if (o == c.iv && i != c.next
                    && (walk_ ? !((i->op == Op::Load || i->op == Op::Store) && i->ops[0] == o
                                  && (i->op == Op::Load || i->ops[1] != o))
                                  && !walk_offset(i, c.iv, b)
                              : !(i->op == Op::Shl && i->ops[0] == c.iv) && !(i->op == Op::Mul && !tri_.empty())
                                  && !is_lane_address(i, c.iv, b, &ab, 0)
                                  && !is_ind_[i->id] && !is_radr(i)))
                    return false;
            }
        for (const Reduction& r : reds_) {
            int uses = 0, zuses = 0;
            for (Inst* i : b->insts)
                for (Inst* o : i->ops) uses += o == r.val, zuses += o == (r.zext ? r.zext : r.wide);
            if (r.count && uses != 1) return false;
            if ((r.zext || r.wide) && zuses != 1) return false;
        }
        if (any_count) {
            InstMap<u8> used(f_);
            for (Inst* i : insts_of(f_))
                for (Inst* o : i->ops)
                    if (in_count(o) && used[o]++) return false;
        }
        live_out_ = false;
        bool red_out = false;
        refused_ = live_out_refusal;
        for (Block* x : f_.blocks) {
            if (x == b) continue;
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    if (usize(o->id) >= n) continue;
                    else if (is_red_upd[o->id]) red_out |= !(x == c.exit && i->op == Op::Phi);
                    else live_out_ |= local[o->id] != 0;
        }
        if (live_out_ && (arms_.arm || walk_)) return false;
        return live_out_ || !red_out || reds_.empty() || c.exit->preds.size() == 1;
    }

    bool lane_count(const Inst* i, const Vec<u8>& vec) const {
        const Inst* n = i->ops[1];
        i64 bits = i64(ty_size(lane_)) * 8;
        return full_ && !narrow_ && !word_ && (lane_ == Ty::I32 || (lane_ == Ty::I64 && i->op != Op::Sar))
            && n->ty == vty_ && vec[n->id] && n->op == Op::And && n->ops[1]->is_const() && n->ops[1]->imm >= 0
            && n->ops[1]->imm < bits;
    }
    Inst* vmake(Block* at, Op op, InitList<Inst*> ops, Ty t = Ty::None) {
        Inst* x = ib_.before_terminator(at).make(op == Op::Mul ? Op::VOp : op, t == Ty::None ? vt_ : t, ops);
        if (op == Op::Mul) x->imm = x86_vop_pmull(false, x->ty == Ty::V256);
        x->mem = lane_;
        return x;
    }
    Inst* qop(Block* at, i64 enc, Inst* x, Inst* y) {
        Inst* q = vmake(at, Op::VOp, {x, y});
        q->imm = enc | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
        return q;
    }

    Inst* splat32(Block* at, u32 bits) {
        Inst* s = vmake(at, Op::Splat, {ib_.entry_const(Ty::I32, i32(bits))});
        s->mem = Ty::I32;
        return s;
    }
    bool narrow_inverse(const Inst* x) const {
        return is_int_compare(x->op) && narrow_compare(x).inverse;
    }
    Inst* narrow_minmax(Block* at, bool max, bool sign, Inst* x, Inst* y) {
        const bool w = lane_ == Ty::I16;
        const Ty vt = x->ty;
        i64 enc = sign == w ? (sign ? 0xEA : 0xDA) | (max ? 4 : 0) : (w ? 0x3A : 0x38) | (max ? 4 : 0) | 1 << vop_map_shift | vop_vex;
        Inst* r = vmake(at, Op::VOp, {x, y}, vt);
        r->imm = enc | (vt == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
        return r;
    }
    Inst* byte_lanes_shift(Block* g, Block* v, Inst* x, i64 k, bool left) {
        if (!k) return x;
        Inst* s = vmake(v, left ? Op::Shl : Op::Shr, {x, ib_.entry_const(Ty::I32, k)});
        s->mem = Ty::I16;
        return vmake(v, Op::And, {s, splat32(g, 0x01010101u * ((left ? 0xFFu << k : 0xFFu >> k) & 0xFF))});
    }

   public:
    static int select_minmax(const Inst* i) {
        if (i->op != Op::Select) return 0;
        const Inst* c = i->ops[0];
        bool same = c->ops.size() == 2 && c->ops[0] == i->ops[1] && c->ops[1] == i->ops[2];
        bool swapped = c->ops.size() == 2 && c->ops[0] == i->ops[2] && c->ops[1] == i->ops[1];
        if (!same && !swapped) return 0;
        int d = 0;
        switch (c->op) {
            case Op::Sgt: case Op::Sge: d = 1; break;
            case Op::Slt: case Op::Sle: d = -1; break;
            case Op::Ugt: case Op::Uge: d = 2; break;
            case Op::Ult: case Op::Ule: d = -2; break;
            default: return 0;
        }
        return same ? d : -d;
    }

   private:
    Inst* sign64_ = nullptr;
    Inst* flip64(Block* at, Inst* x) { return qop(at, 0xEF, x, sign64_); }
    bool flipped64(const Reduction& r) const { return lane_ == Ty::I64 && !native64_ && (r.minmax == 2 || r.minmax == -2); }
    i64 lane_enc(i64 enc) const { return lane_ == Ty::I64 ? (enc & ~vop_vex) | vop_evex | vop_w : enc; }
    Inst* minmax(Block* at, int dir, Inst* a, Inst* x, Ty t = Ty::None) {
        bool l = (t == Ty::None ? vt_ : t) == Ty::V256;
        if (lane_ == Ty::I64 && !native64_) {
            auto ab = ib_.before_terminator(at);
            Inst* mask = dir > 0 ? ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {x, a})
                                 : ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {a, x});
            mask->imm = x86_vop_pcmpgtq(l);
            Inst* r = ab.make(Op::VOp, l ? Ty::V256 : Ty::V128, {a, x, mask});
            r->imm = l ? x86_vop_pblendvb_ymm : x86_vop_pblendvb_xmm;
            return r;
        }
        if (full_) {
            Inst* r = ib_.before_terminator(at).make(Op::VOp, l ? Ty::V256 : Ty::V128, {a, x});
            r->imm = lane_enc(dir == 2 || dir == -2 ? x86_vop_pmaxminud(dir > 0, l) : x86_vop_pmaxminsd(dir > 0, l));
            return r;
        }
        Inst* mask = dir > 0 ? vmake(at, Op::Sgt, {x, a}, t) : vmake(at, Op::Sgt, {a, x}, t);
        return vmake(at, Op::Xor, {a, vmake(at, Op::And, {vmake(at, Op::Xor, {a, x}, t), mask}, t)}, t);
    }

    bool two_bit_mul(const Inst* i) const {
        return !size_ && i->op == Op::Mul && lane_ == Ty::I32 && i->ty == Ty::I32 && !word_ && !narrow_
            && i->ops[1]->is_const() && i->ops[1]->imm > 0 && i->ops[1]->imm <= INT32_MAX
            && std::popcount(u64(i->ops[1]->imm)) <= 2;
    }

    i64 bounded_sums(const CountedLoop& c, bool known) {
        if (narrow_reduce_ != Ty::I16 || walk_ || live_out_) return 0;
        i64 pairs = i64{1} << 40;
        for (const Reduction& r : reds_)
            if (r.narrow == Reduction::Qwords) pairs = std::min(pairs, r.most <= INT32_MAX / 1024 ? INT32_MAX / max(r.most, i64{1}) : i64{65535});
        const i64 most = pairs * 16 / 64 * 64;
        if (pairs == i64{1} << 40 || (known && (const_span(c.start, c.bound) > most || const_span(c.start, c.bound) < 64))) return 0;
        for (Reduction& r : reds_) {
            if (r.narrow != Reduction::Qwords) continue;
            if (r.most <= INT32_MAX / 1024) r.narrow = Reduction::WideDwords;
            else if (r.terms.size() == 1) r.narrow = Reduction::Halves;
        }
        return most;
    }
    Vec<Vec<Inst*>> upper_, upper_next_;
    Inst* sum_u32_lanes(Block* m, Inst* x) {
        Inst* lo = vmake(m, Op::And, {x, splat64(m, 0xFFFFFFFF)});
        Inst* hi = vmake(m, Op::Shr, {x, ib_.entry_const(Ty::I32, 32)});
        hi->mem = Ty::I64;
        return sum_i64_lanes(f_, m, qop(m, 0xD4, lo, hi));
    }
    Inst* splat64(Block* at, u64 bits) {
        Inst* s = vmake(at, Op::Splat, {ib_.entry_const(Ty::I64, i64(bits))});
        s->mem = Ty::I64;
        return s;
    }
    Inst* fold_wide(Block* m, const Reduction& r, const Vec<Inst*>& accs, const Vec<Inst*>& upper, Inst* count) {
        auto mb = ib_.before_terminator(m);
        auto add = [&](const Vec<Inst*>& v) {
            Inst* x = v[0];
            for (usize k = 1; k < v.size(); ++k) x = mb.make(Op::Add, Ty::V256, {x, v[k]}), x->mem = Ty::I32;
            return x;
        };
        Inst* x = add(accs);
        Inst* sum;
        if (r.narrow == Reduction::WideDwords) {
            auto half = [&](i64 enc) {
                Inst* h = vmake(m, Op::VOp, {x}, Ty::V128);
                h->imm = enc;
                Inst* w = vmake(m, Op::VOp, {h});
                w->imm = x86_vop_pmovx_ymm(true, 5);
                return w;
            };
            sum = sum_i64_lanes(f_, m, qop(m, 0xD4, half(x86_vop_low128), half(x86_vop_high128)));
        } else {
            Inst* h = add(upper);
            Inst* top = mb.make(Op::Shl, Ty::V256, {h, ib_.entry_const(Ty::I32, 16)});
            top->mem = Ty::I32;
            Inst* low = mb.make(Op::Sub, Ty::V256, {x, top});
            low->mem = Ty::I32;
            sum = mb.make(Op::Add, Ty::I64, {mb.make(Op::Shl, Ty::I64, {sum_u32_lanes(m, h), ib_.entry_const(Ty::I64, 16)}), sum_u32_lanes(m, low)});
            if (!r.positive) sum = mb.make(Op::Sub, Ty::I64, {mb.make(Op::Shl, Ty::I64, {count, ib_.entry_const(Ty::I64, 30)}), sum});
            if ((r.op == Op::Sub) != r.terms[0].minus) sum = mb.make(Op::Neg, Ty::I64, {sum});
        }
        return sum;
    }
    u32 narrow_identity(const Reduction& r) const {
        if (r.narrow != Reduction::Lanes) return 0;
        if (!r.minmax) return r.op == Op::And ? ~0u : 0;
        const bool w = lane_ == Ty::I16, max = r.minmax > 0;
        if (lane_unsigned(r.val)) return max ? 0 : ~0u;
        return max ? (w ? 0x80008000u : 0x80808080u) : (w ? 0x7FFF7FFFu : 0x7F7F7F7Fu);
    }
    Ty narrow_acc(const Reduction& r) const {
        return r.narrow >= Reduction::Dwords && r.narrow <= Reduction::Halves ? Ty::I32 : r.narrow >= Reduction::Qwords ? Ty::I64 : lane_;
    }
    Inst* fold_narrow(Block* m, const Reduction& r, const Vec<Inst*>& accs, Inst* init) {
        const Ty at = narrow_acc(r);
        auto mb = ib_.before_terminator(m);
        auto join = [&](Inst* x, Inst* y) {
            if (r.minmax) return narrow_minmax(m, r.minmax > 0, !lane_unsigned(r.val), x, y);
            Inst* s = mb.make(r.narrow == Reduction::Lanes ? r.op : Op::Add, x->ty, {x, y});
            s->mem = at;
            return s;
        };
        auto un = [&](Inst* x, i64 enc) {
            Inst* h = mb.make(Op::VOp, Ty::V128, {x});
            h->imm = enc;
            return h;
        };
        auto pshufd = [&](Inst* x, i64 imm) { return un(x, 0x70 | vop_unary | vop_has_imm | imm << vop_imm_shift); };
        Inst* x = accs[0];
        for (usize k = 1; k < accs.size(); ++k) x = join(x, accs[k]);
        x = join(un(x, x86_vop_low128), un(x, x86_vop_high128));
        x = join(x, pshufd(x, 0x4E));
        const i64 size = i64(ty_size(at));
        if (size <= 4) x = join(x, pshufd(x, 0xB1));
        for (i64 bits = 16; bits >= size * 8; bits /= 2) {
            Inst* h = mb.make(Op::Shr, Ty::V128, {x, ib_.entry_const(Ty::I32, bits)});
            h->mem = Ty::I32;
            x = join(x, h);
        }
        Inst* e = mb.make(Op::VToInt, Ty::I64, {x});
        e->imm = i64(VToIntKind::Low64);
        if (r.phi->ty == Ty::I32) e = mb.make(Op::Trunc, Ty::I32, {e});
        auto extended = [&](Inst* x) { return r.ext ? mb.make(r.ext->op, Ty::I32, {x}) : x; };
        if (r.narrow != Reduction::Lanes) return extended(mb.make(Op::Add, r.phi->ty, {init, e}));
        const bool uns = lane_unsigned(r.val), w = lane_ == Ty::I16;
        e = mb.make(uns ? (w ? Op::ZExt16 : Op::ZExt8) : (w ? Op::SExt16 : Op::SExt8), Ty::I32, {e});
        if (r.minmax) {
            const bool u = r.minmax == 2 || r.minmax == -2;
            Inst* pick = mb.make(r.minmax > 0 ? (u ? Op::Ugt : Op::Sgt) : (u ? Op::Ult : Op::Slt), Ty::I32, {e, init});
            return mb.make(Op::Select, Ty::I32, {pick, e, init});
        }
        return extended(mb.make(r.op, Ty::I32, {init, e}));
    }

    bool paired_dwords(const Block* b) const {
        if (lane_ != Ty::I64 || vector_bytes_ != 32 || walk_ || rev_ || mix_ || arms_.arm || reds_.empty() || !inds_.empty()) return false;
        bool any = false;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Store || is_uni(i)) return false;
            if (i->op != Op::Load) continue;
            const Inst* e = i->mem == Ty::I32 ? ext_user(i, b) : nullptr;
            if (!e) return false;
            for (const Inst* u : b->insts)
                if (contains(u->ops, e) && !(u->op == Op::Mul && wide_mul(u, b))) return false;
            any = true;
        }
        return any;
    }

    void half_step(Block* b, bool single) {
        CountedLoop c;
        Block* p = f_.new_block();
        IRBuilder pb = IRBuilder(f_).at_end(p);
        BlockList from;
        usize back = pred_index(b, b);
        for (Inst* phi : b->phis()) {
            Inst* in = pb.make(Op::Phi, phi->ty);
            for (usize k = 0; k < b->preds.size(); ++k)
                if (k != back) add_operand(in, phi->ops[k]);
            set_operands(phi, {in, phi->ops[back]});
        }
        for (Block* q : b->preds)
            if (q != b) from.push_back(q);
        for (Block* q : from) q->succs.replace(b, p);
        pb.end(nullptr, b);
        p->preds = from;
        b->preds = {p, b};
        uses_.invalidate();
        (single ? single_step_ : half_step_) = true;
        if (match(b, c)) transform(c);
        half_step_ = single_step_ = false;
    }

    bool groups_copies(const Block* b, const CountedLoop& c) const {
        Vec<Inst*> stored;
        for (Inst* i : b->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base = nullptr;
            if (!is_lane_address(i->ops[0], c.iv, c.body, &base, shift_of(i->mem))) return false;
            if (contains(stored, base)) return false;
            if (i->op == Op::Store) stored.push_back(base);
            else if (any_of(stored, [&](const Inst* s) { return walk_ || !distinct_objects(f_, base, s); })) return false;
        }
        return true;
    }
    static Inst* truncated_source(Inst* x, u64 mask) {
        while (true) {
            if (x->op == Op::And && x->ops[1]->op == Op::Splat && !x->ops[1]->imm && x->ops[1]->ops[0]->is_const()
                && (u64(x->ops[1]->ops[0]->imm) & mask) == mask)
                x = x->ops[0];
            else if (Inst* y = x->ops.empty() ? nullptr : x->ops[0]; y && target_has_neon && (x->op == Op::Sar || x->op == Op::Shr) && y->op == Op::Shl && x->mem == Ty::I32
                     && y->mem == Ty::I32 && x->ops[1]->is_const() && y->ops[1]->is_const(x->ops[1]->imm) && x->ops[1]->imm >= 0 && x->ops[1]->imm < 32
                     && mask <= u64{0xFFFFFFFF} >> x->ops[1]->imm)
                x = y->ops[0];
            else
                return x;
        }
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        const i64 lanes = vector_bytes_ / i64(ty_size(lane_));
        bool unsigned_i64_minmax = false;
        for (const Reduction& r : reds_) unsigned_i64_minmax |= flipped64(r);
        sign64_ = unsigned_i64_minmax ? vmake(g, Op::Splat, {ib_.entry_const(Ty::I64, INT64_MIN)}) : nullptr;
        bool long_chain = false;
        for (const Reduction& r : reds_) long_chain |= r.minmax && lane_ == Ty::I64;
        bool reduce_only = !reds_.empty() && vector_bytes_ == 32;
        for (Inst* i : b->insts) reduce_only &= i->op != Op::Store;
        paired_ = paired_dwords(b);
        bool known = c.start->is_const() && c.bound->is_const();
        bool rest = known && const_span(c.start, c.bound) % (unroll * lanes) >= lanes;
        int copies = (vector_bytes_ == 16 && !(rest && reds_.empty() && !word_)) || long_chain || reduce_only
                || (known && const_span(c.start, c.bound) >= 8 * lanes && !rest)
            ? unroll
            : 1;
        if (long_chain) copies = 4;
        if (single_step_) copies = 1;
        if (paired_) copies = 2;
        const bool two_dwords = paired_;
        paired_ = word_ && vt_ == Ty::V256 && !half_step_ && !(known && const_span(c.start, c.bound) % 32 >= 16 && const_span(c.start, c.bound) < 64);
        for (bool stored = false; const Inst* i : b->insts) {
            stored |= i->op == Op::Store;
            if (stored && i->op == Op::Load) paired_ = false;
        }
        const bool two_words = paired_;
        if (narrow_reduce_ != Ty::None && none_of(b->insts, [](const Inst* i) { return i->op == Op::Load && !i->mem_signed; }))
            paired_ = false;
        paired_ |= two_dwords;
        if (narrow_reduce_ != Ty::None && !(known && const_span(c.start, c.bound) >= 8 * lanes)) copies = 1;
        if (two_words) copies = 2;
        usize narrow = ty_size(lane_);
        for (Inst* i : b->insts)
            if (i->op == Op::Load && !is_uni(i)) narrow = std::min(narrow, usize(ty_size(i->mem)));
        if (reduce_only && !long_chain && narrow * 4 <= ty_size(lane_) && c.start->is_const() && c.bound->is_const()
            && const_span(c.start, c.bound) >= 32 * lanes && const_span(c.start, c.bound) % (4 * lanes) < lanes)
            copies = 4;
        const i64 limit = half_step_ ? 0 : bounded_sums(c, known);
        for (const Reduction& r : reds_)
            if (limit && r.narrow == Reduction::Halves && !two_words) copies = 4;
        bool grouped = target_has_neon && !single_ && copies == unroll && groups_copies(b, c);
        for (Inst* i : b->insts)
            if (grouped && (i->op == Op::Load || i->op == Op::Store) && !is_uni(i) && shift_ - shift_of(i->mem) == 2
                && (!known || const_span(c.start, c.bound) >= 4 * lanes))
                copies = 4;
        for (const Reduction& r : reds_)
            if (grouped && r.op == Op::Add && !r.count && !r.minmax && r.val->op == Op::Load && r.val->mem != lane_
                && (!known || const_span(c.start, c.bound) >= 8 * lanes))
                copies = 4;
        bool apart = target_has_neon && !size_ && groups_copies(b, c);
        bool computes = !reds_.empty() || any_of(b->insts, [&](const Inst* i) { return i->op == Op::Store && i->ops[1]->block == b && i->ops[1]->op != Op::Load; });
        if (apart && computes && !single_ && copies == unroll && !word_ && b->insts.size() <= 16 && (!known || const_span(c.start, c.bound) >= 8 * lanes)
            && std::ranges::all_of(b->insts, [&](const Inst* i) { return (i->op != Op::Load && i->op != Op::Store) || i->mem == lane_; }))
            copies = 4;
        if (single_) copies = 1;
        const i64 step = lanes * copies;
        const bool shared = shares_checks(f_, c, whole_);
        const bool split = rest_ && !size_ && !live_out_ && tri_.empty() && copies > 1 && (lanes >= 8 || copies == 4)
            && (!known || const_span(c.start, c.bound) % step >= lanes);
        const i64 least = split ? lanes : step;
        Vec<Inst*> bases, store_bases;
        Vec<Pair<Inst*, Ty>> widened;
        Vec<Inst*> tri_bases;
        for (Inst* i : b->insts) {
            if ((i->op != Op::Load && i->op != Op::Store) || is_uni(i)) continue;
            Inst* base;
            if (is_tri(i)) base = tri_base(i->ops[0], c.iv, b), tri_bases.push_back(base);
            else is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem));
            if (i->op == Op::Load && i->mem != lane_ && !word_) widened.push_back({base, i->mem});
            add_once(bases, base);
            if (i->op == Op::Store) add_once(store_bases, base);
        }
        bool overlap_checks = false;
        for (Inst* s : store_bases) {
            for (Inst* x : bases) overlap_checks |= x != s && (walk_ || !distinct_objects(f_, x, s));
            for (Inst* i : b->insts) overlap_checks |= is_uni(i) && !distinct_objects(f_, i->ops[0], s);
        }
        if (shared) store_bases.clear(), overlap_checks = false;
        Block* tg = overlap_checks || split ? f_.new_block() : g;
        auto tgb = ib_.before_terminator(tg);
        enter_guard(c, tg);
        Inst* trip = tgb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok;
        const i64 esize = i64(ty_size(lane_));
        const i64 walk_elem_size = i64{1} << walk_load_shift_;
        if (shared) {
            ok = tgb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, walk_ ? step * walk_elem_size : step)});
        } else if (walk_) {
            ok = guard_walk(f_, tg, c, guard_walk_trip(f_, tg, trip, walk_elem_size, least, &trip));
        } else {
            ok = guard_trip_wrap(
                f_, tg, tgb.make(live_out_ ? Op::Sgt : Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, least + (tri_.empty() ? 0 : tri_room))}),
                c.bound, c.start
            );
        }
        if (unsigned_ && !shared) ok = and_nonnegative(f_, tg, ok, c);
        bool count32_in_64 = false;
        for (const Reduction& r : reds_) count32_in_64 |= r.zext != nullptr && lane_ == Ty::I32;
        if (count32_in_64 && !shared)
            ok = tgb.make(
                Op::And, Ty::I32, {ok, tgb.make(Op::Slt, Ty::I32, {trip, ib_.entry_const(Ty::I64, 1LL << 33)})}
            );
        if (tg != g) {
            tgb.end(ok, g, b);
            g->preds = {tg};
            ok = nullptr;
        }
        const i64 span = step * (word_ ? 1 : i64(ty_size(lane_)));
        SpanPairs pairs;
        auto narrowing_store_size = [&](Inst* bs) -> u32 {
            for (Inst* i : b->insts)
                if (Inst* nb;
                    narrowing_store(i) && is_lane_address(i->ops[0], c.iv, b, &nb, shift_of(i->mem)) && nb == bs)
                    return ty_size(i->mem);
            return 0;
        };
        auto pair_check = [&](Inst* x, Inst* s) -> Inst* {
            if (x == s || (!walk_ && distinct_objects(f_, x, s))) return nullptr;
            u32 ns = narrowing_store_size(s), ss = ns ? ns : ty_size(lane_);
            if (contains(tri_bases, x))
                return disjoint(f_, g, x, 3, s, ss, c);
            if (u32 nx = narrowing_store_size(x); ns || nx) {
                u32 xs = nx ? nx : ty_size(lane_);
                for (auto [w, mem] : widened)
                    if (w == x) xs = ty_size(mem);
                return disjoint(f_, g, x, xs, s, ss, c);
            }
            Inst* ap = nullptr;
            for (auto [w, mem] : widened)
                if (w == x) {
                    Inst* d = disjoint(f_, g, x, ty_size(mem), s, ty_size(lane_), c);
                    ap = ap ? gb.make(Op::And, Ty::I32, {ap, d}) : d;
                }
            if (mix_ && (rkey_of(x) || rkey_of(s))) {
                auto range = [&](Inst* bs, Inst* k, Inst** lo, Inst** hi) {
                    auto at = [&](Inst* j) {
                        return gb.make(Op::Add, Ty::I64, {bs, gb.make(Op::Mul, Ty::I64, {j, ib_.entry_const(Ty::I64, esize)})});
                    };
                    if (k) {
                        Inst* k1 = gb.make(Op::Add, Ty::I64, {k, ib_.entry_const(Ty::I64, 1)});
                        *lo = at(gb.make(Op::Sub, Ty::I64, {k1, c.bound}));
                        *hi = at(gb.make(Op::Sub, Ty::I64, {k1, c.start}));
                    } else {
                        *lo = at(c.start);
                        *hi = at(c.bound);
                    }
                };
                auto runs = [&](Inst* bs, bool rev) {
                    return rev ? rkey_of(bs) != nullptr : !rkey_of(bs) || any_of(b->insts, [&](const Inst* i) {
                        Inst* base = nullptr;
                        return (i->op == Op::Load || i->op == Op::Store) && !is_uni(i) && !is_rev_access(i->ops[0], c.iv, b)
                            && is_lane_address(i->ops[0], c.iv, b, &base, shift_of(i->mem)) && base == bs;
                    });
                };
                for (bool xr : {false, true})
                    for (bool sr : {false, true}) {
                        if (!runs(x, xr) || !runs(s, sr)) continue;
                        Inst *xl, *xh, *sl, *sh;
                        range(x, xr ? rkey_of(x) : nullptr, &xl, &xh);
                        range(s, sr ? rkey_of(s) : nullptr, &sl, &sh);
                        Inst* clear = ranges_apart(
                            gb, [&] { return xl; }, [&] { return xh; }, [&] { return sl; }, [&] { return sh; }
                        );
                        ap = ap ? gb.make(Op::And, Ty::I32, {ap, clear}) : clear;
                    }
            }
            if (ap) return ap;
            bool ahead = !walk_ && !mix_ && !arms_.arm && loads_ahead(b, x, s, [&](const Inst* i) {
                Inst* base = nullptr;
                int sh = shift_of(i->mem);
                if (reversed_address(i->ops[0], c.iv, b, &base, sh))
                    return static_cast<const Inst*>(target_has_neon && rev_ ? base : nullptr);
                base = nullptr;
                is_lane_address(i->ops[0], c.iv, b, &base, sh);
                return static_cast<const Inst*>(base);
            });
            if (rev_ && ahead) return pairs.check(f_, g, s, x, span, true);
            return pairs.check(f_, g, x, s, span, ahead);
        };
        for (Inst* s : store_bases)
            for (Inst* x : bases)
                if (Inst* ap = pair_check(x, s)) ok = ok ? gb.make(Op::And, Ty::I32, {ok, ap}) : ap;
        for (Inst* s : store_bases)
            for (Inst* i : b->insts) {
                if (!is_uni(i) || distinct_objects(f_, i->ops[0], s)) continue;
                const u32 ns = narrowing_store_size(s);
                const i64 store_size = ns ? ns : esize;
                auto at = [&](Inst* j) {
                    return gb.make(Op::Add, Ty::I64, {s, gb.make(Op::Mul, Ty::I64, {j, ib_.entry_const(Ty::I64, store_size)})});
                };
                Inst* p = i->ops[0];
                Inst* end = gb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, esize)});
                Inst* ap = ranges_apart(
                    gb, [&] { return p; }, [&] { return end; }, [&] { return at(c.start); }, [&] { return at(c.bound); }
                );
                ok = ok ? gb.make(Op::And, Ty::I32, {ok, ap}) : ap;
            }
        Vec<Pair<Inst*, Inst*>> kbases;
        for (auto [rb, k] : rkey_)
            kbases.push_back({rb, gb.make(Op::Add, Ty::I64, {rb, gb.make(Op::Shl, Ty::I64, {k, ib_.entry_const(Ty::I64, shift_)})})});
        Block* full = split && ok ? f_.new_block() : g;
        if (full != g) gb.end(ok, full, b), full->preds = {g};
        if (split) ok = ib_.before_terminator(full).make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, step)});
        ib_.before_terminator(full).end(ok, v, b);
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {full, v};
        if (split) rest_->push_back({b, tg, full == g ? nullptr : g, full});
        Vec<Vec<Inst*>> acc(reds_.size());
        for (usize r = 0; r < reds_.size(); ++r) {
            i64 ident = reds_[r].op == Op::And ? -1 : reds_[r].op == Op::Mul ? 1 : 0;
            Inst* init = reds_[r].narrow ? splat32(g, narrow_identity(reds_[r])) : flipped64(reds_[r])
                    ? vmake(g, Op::Splat, {gb.make(Op::Xor, Ty::I64, {reds_[r].phi->ops[c.pre_idx], ib_.entry_const(Ty::I64, INT64_MIN)})})
                : reds_[r].minmax ? vmake(g, Op::Splat, {reds_[r].phi->ops[c.pre_idx]})
                                         : vmake(g, Op::Splat, {ib_.entry_const(lane_, ident)});
            for (int u = 0; u < copies; ++u) {
                Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {init});
                p->mem = narrow_acc(reds_[r]);
                acc[r].push_back(p);
            }
        }
        upper_.assign(reds_.size(), {}), upper_next_.assign(reds_.size(), {});
        for (usize r = 0; r < reds_.size(); ++r)
            for (int u = 0; u < copies && reds_[r].narrow == Reduction::Halves; ++u) {
                Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {splat32(g, 0)});
                p->mem = Ty::I32;
                upper_[r].push_back(p);
            }
        ValueMap splats;
        auto vec_of = [&](Inst* x) -> Inst* {
            if (Inst* hit = splats.find(x)) return hit;
            Inst* sp;
            if (is_uni(x)) {
                Inst* l = gb.make(Op::Load, x->ty, {x->ops[0]});
                l->mem = x->mem, l->tbaa = x->tbaa, l->mem_signed = x->mem_signed;
                sp = vmake(g, Op::Splat, {l});
            } else if (narrow_ && !target_has_neon) {
                bool b8 = lane_ == Ty::I8;
                if (x->is_const()) x = ib_.entry_const(Ty::I32, x->imm);
                Inst* lo = gb.make(Op::And, Ty::I32, {x, ib_.entry_const(Ty::I32, b8 ? 0xFF : 0xFFFF)});
                Inst* rep32 = gb.make(Op::Mul, Ty::I32, {lo, ib_.entry_const(Ty::I32, b8 ? 0x01010101 : 0x00010001)});
                sp = gb.make(Op::Splat, vt_, {rep32});
                sp->mem = Ty::I32;
            } else {
                sp = vmake(g, Op::Splat, {x});
            }
            splats.set(x, sp);
            return sp;
        };
        Vec<Inst*> ind_v, ind_s;
        for (const Induction& d : inds_) {
            Inst* x0 = d.val->op == Op::Phi ? d.val->ops[c.pre_idx] : gb.make(Op::Trunc, Ty::I32, {c.start});
            Inst* sx = narrow_ ? vec_of(x0) : vmake(g, Op::Splat, {x0});
            Inst* p = ib_.at_index(v, 1).make(Op::Phi, vt_, {vmake(g, Op::Add, {sx, lane_steps(g, d.k)})});
            p->mem = lane_;
            ind_v.push_back(p);
            ind_s.push_back(d.val->op == Op::Phi ? ib_.at_index(v, 1).make(Op::Phi, d.val->ty, {x0}) : nullptr);
        }
        Inst* off = walk_ ? nullptr : vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift_)});
        Inst* base0 = nullptr;
        InstMap<Inst*> halves(f_);
        Vec<Pair<Inst*, Inst*>> sat_y;
        Vec<Vec<Inst*>> acc_next(reds_.size());
        UnorderedMap<const Inst*, Vec<Inst*>> parts;
        for (int copy_at = 0; copy_at < copies; ++copy_at) {
            int u = copy_at;
            auto addr_of = [&](Inst* a, int shift = -1) {
                Inst* base = nullptr;
                is_lane_address(a, c.iv, b, &base, shift);
                if (walk_) {
                    Inst* p = base->is_const(0) ? jv : vb.make(Op::Add, Ty::I64, {base, jv});
                    return u ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, lanes * walk_elem_size * u)}) : p;
                }
                bool own = shift < 0 || shift == shift_;
                if (mix_ && is_rev_access(a, c.iv, b)) {
                    Inst* kb = nullptr;
                    for (auto [rb, kbase] : kbases)
                        if (rb == base) kb = kbase;
                    Inst* p = vb.make(Op::Sub, Ty::I64, {kb, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(vector_bytes_ * (u + 1) - esize))});
                }
                if (rev_) {
                    Inst* p = vb.make(Op::Sub, Ty::I64, {base, off});
                    return vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, -(vector_bytes_ * (u + 1) - esize))});
                }
                Inst* p = vb.make(
                    Op::Add, Ty::I64,
                    {base,
                     own         ? off
                         : shift ? vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, shift)})
                                 : jv}
                );
                i64 bytes = own ? vector_bytes_ : lanes << shift;
                return u && !paired_ ? vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, bytes * u)}) : p;
            };
            ValueMap copy;
            auto get = [&](Inst* x) -> Inst* { Inst* l = copy.find(x); return l ? l : vec_of(x); };
            auto put = [&](Inst* x, Inst* n_i) { copy.set(x, n_i); };
            for (usize k = 0; k < inds_.size(); ++k)
                put(inds_[k].val,
                    u ? vmake(v, Op::Add, {ind_v[k], vec_of(ib_.entry_const(lane_, i64(u64(lanes * u) * u64(inds_[k].k))))}) : ind_v[k]);
            Inst* arm_masks[3] = {nullptr, nullptr, nullptr};
            auto cond_mask = [&](Inst* cd, bool negated) {
                bool inverse = inverse_mask(cd->op);
                Inst* mk = get(cd);
                return negated != inverse ? vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))}) : mk;
            };
            auto side_mask = [&](int side) {
                Inst*& mk = arm_masks[side - 1];
                if (!mk && arms_.both) {
                    mk = vmake(v, arms_.both->op, {cond_mask(arms_.cond, false), cond_mask(arms_.cond2, false)});
                    if (side == 2) mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))});
                }
                if (!mk) mk = cond_mask(arms_.cond, side == 2);
                return mk;
            };
            auto arm_mask = [&](const Inst* x) { return side_mask(arm_of(x)); };
            auto as_signed = [&](const Inst* x, Op& o, Inst*& l, Inst*& r) {
                bool q = lane_ == Ty::I64;
                Inst* sc = ib_.entry_const(lane_, q ? INT64_MIN : INT32_MIN);
                auto flip = [&](Inst* o, Inst* vo) {
                    if (o->is_const())
                        return get(ib_.entry_const(lane_, q ? o->imm ^ INT64_MIN : i32(o->imm ^ INT32_MIN)));
                    return o->block == b ? vmake(v, Op::Xor, {vo, get(sc)})
                                         : get(ib_.before_terminator(g).make(Op::Xor, lane_, {o, sc}));
                };
                l = flip(x->ops[0], l);
                r = flip(x->ops[1], r);
                o = o == Op::Ult ? Op::Slt : o == Op::Ule ? Op::Sle : o == Op::Ugt ? Op::Sgt : Op::Sge;
            };
            auto count_mask = [&](auto&& self, Inst* x) -> Inst* {
                if (x->op == Op::And || x->op == Op::Or)
                    return vmake(v, x->op, {self(self, x->ops[0]), self(self, x->ops[1])});
                Op o = x->op;
                bool uns = o == Op::Ult || o == Op::Ule || o == Op::Ugt || o == Op::Uge;
                Inst* l = get(x->ops[0]);
                Inst* r = get(x->ops[1]);
                if constexpr (target_has_neon) {
                    Inst* mk = neon_compare(v, o, l, r);
                    return o == Op::Ne ? vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))}) : mk;
                }
                if (uns) as_signed(x, o, l, r);
                bool eq = o == Op::Eq || o == Op::Ne, swap = o == Op::Slt || o == Op::Sge;
                Inst* mk = vmake(v, eq ? Op::Eq : Op::Sgt, {swap ? r : l, swap ? l : r});
                if (o == Op::Ne || o == Op::Sge || o == Op::Sle)
                    mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(lane_, -1))});
                return mk;
            };
            auto true_mask = [&](Inst* x) {
                Inst* mk = get(x);
                return narrow_inverse(x) ? vmake(v, Op::Xor, {mk, get(ib_.entry_const(Ty::I32, -1))}) : mk;
            };
            auto narrow_mask = [&](const Inst* i) {
                NarrowCompare nc = narrow_compare(i);
                auto biased = [&](Inst* x) { return nc.bias && x->is_const() ? get(ib_.entry_const(Ty::I32, x->imm + nc.bias)) : get(x); };
                Inst *p = biased(nc.a), *q = biased(nc.b);
                if (nc.kind == NarrowCompare::AtMost || nc.kind == NarrowCompare::AtLeast)
                    q = narrow_minmax(v, nc.kind == NarrowCompare::AtLeast, false, p, q);
                return vmake(v, nc.kind == NarrowCompare::Greater ? Op::Sgt : Op::Eq, {p, q});
            };
            auto narrow_count = [&](auto&& self, const Inst* x) -> Inst* {
                if (x->op == Op::And || x->op == Op::Or) return vmake(v, x->op, {self(self, x->ops[0]), self(self, x->ops[1])});
                Inst* mk = narrow_mask(x);
                return narrow_inverse(x) ? vmake(v, Op::Xor, {mk, splat32(g, ~0u)}) : mk;
            };
            auto dword = [&](Op o, Inst* p, Inst* q) {
                Inst* r = vmake(v, o, {p, q});
                r->mem = Ty::I32;
                return r;
            };
            auto narrow_update = [&](const Reduction& r, Inst* a) -> Inst* {
                const bool minus = r.op == Op::Sub;
                if (r.narrow == Reduction::Lanes) {
                    if (!r.minmax) return vmake(v, r.op, {a, get(r.val)});
                    return narrow_minmax(v, r.minmax > 0, !lane_unsigned(r.val), a, get(r.val));
                }
                if (r.narrow == Reduction::Sad) {
                    Inst* zero = splat32(g, 0);
                    Inst* x = r.count ? vmake(v, Op::Sub, {zero, narrow_count(narrow_count, r.val)}) : get(r.terms[0].x);
                    return qop(v, minus != (!r.count && r.terms[0].minus) ? 0xFB : 0xD4, a, qop(v, 0xF6, x, zero));
                }
                Inst* sum = nullptr;
                if (r.count) {
                    Inst* mk = narrow_count(narrow_count, r.val);
                    sum = qop(v, 0xF5, mk, mk);
                }
                auto madd = [&](const Reduction::Term& t) { return qop(v, 0xF5, get(t.x), t.y ? get(t.y) : splat32(g, 0x00010001)); };
                if (r.narrow == Reduction::Halves) {
                    const usize k = usize(&r - reds_.data());
                    Inst* p = madd(r.terms[0]);
                    if (!r.positive) p = dword(Op::Sub, splat32(g, 0x80000000u), p);
                    upper_next_[k].push_back(dword(Op::Add, upper_[k][usize(u)], dword(Op::Shr, p, ib_.entry_const(Ty::I32, 16))));
                    return dword(Op::Add, a, p);
                }
                if ((r.narrow == Reduction::Dwords || r.narrow == Reduction::WideDwords) && !r.count) {
                    for (const auto& t : r.terms) a = dword(minus != t.minus ? Op::Sub : Op::Add, a, madd(t));
                    return a;
                }
                if (r.narrow == Reduction::Dwords) return dword(minus ? Op::Sub : Op::Add, a, sum);
                for (const auto& t : r.terms) {
                    Inst* p = madd(t);
                    if (r.terms.size() == 1) {
                        sum = p;
                        break;
                    }
                    sum = !sum ? t.minus ? dword(Op::Sub, splat32(g, 0), p) : p : dword(t.minus ? Op::Sub : Op::Add, sum, p);
                }
                const bool less = minus != (r.terms.size() == 1 && r.terms[0].minus);
                if (r.positive) {
                    Inst* lo = vmake(v, Op::And, {sum, splat64(g, 0xFFFFFFFF)});
                    Inst* hi = vmake(v, Op::Shr, {sum, ib_.entry_const(Ty::I32, 32)});
                    hi->mem = Ty::I64;
                    return qop(v, less ? 0xFB : 0xD4, a, qop(v, 0xD4, lo, hi));
                }
                Inst* h = r.most > INT32_MAX ? qop(v, 0x66, dword(Op::Xor, sum, splat32(g, 0x80000000u)), splat32(g, 0))
                                             : dword(Op::Sar, sum, ib_.entry_const(Ty::I32, 31));
                return qop(v, less ? 0xFB : 0xD4, a, qop(v, 0xD4, qop(v, 0x62, sum, h), qop(v, 0x6A, sum, h)));
            };
            for (Inst* i : b->insts) {
                if (i->op == Op::Phi || i == c.next || is_terminator(i->op) || i == b->terminator()->ops[0]
                    || arm_of(i) == 4 || is_ind(i) || in_count(i) || is_radr(i) || is_uni(i) || high_part(i))
                    continue;
                if (const HighProduct* h = high_of(i)) {
                    Inst* p = vmake(v, Op::VOp, {get(h->x), get(ib_.entry_const(Ty::I32, i32(h->factor)))});
                    p->imm = neon_vop_misc(h->uns, 2, 13);
                    if (h->more) {
                        Inst* x = get(h->x);
                        if (h->uns) x = vmake(v, Op::Shr, {vmake(v, Op::Sub, {x, p}), ib_.entry_const(Ty::I32, 1)});
                        p = vmake(v, Op::Add, {p, x});
                    }
                    put(i, h->count ? vmake(v, h->uns ? Op::Shr : Op::Sar, {p, ib_.entry_const(Ty::I32, h->count)}) : p);
                    continue;
                }
                bool folded_elsewhere = false;
                for (const Reduction& r : reds_)
                    folded_elsewhere |= r.zext == i || r.wide == i || r.low == i || (r.minmax && r.cmp == i) || r.inner == i;
                if (folded_elsewhere) continue;
                usize ri = reds_.size();
                for (usize r = 0; r < reds_.size(); ++r)
                    if (reds_[r].upd == i) ri = r;
                if (ri < reds_.size()) {
                    const Reduction& r = reds_[ri];
                    Inst* a = acc[ri][u];
                    if (r.narrow) {
                        acc_next[ri].push_back(narrow_update(r, a));
                        continue;
                    }
                    if (r.cond) {
                        Op co = r.cond->op;
                        bool inverse = inverse_mask(co) == r.when_true;
                        Inst* x = get(r.val);
                        if (r.op == Op::And) {
                            acc_next[ri].push_back(vmake(v, Op::And, {a, vmake(v, Op::Or, {x, cond_mask(r.cond, r.when_true)})}));
                            continue;
                        }
                        Inst* kept = vmake(v, Op::And, {x, get(r.cond)});
                        acc_next[ri].push_back(vmake(v, r.op, {a, inverse ? vmake(v, Op::Xor, {kept, x}) : kept}));
                        continue;
                    }
                    if (r.wide) {
                        Inst* x = get(r.val);
                        if constexpr (target_has_neon) {
                            Inst* n = vmake(v, Op::VOp, {a, x});
                            n->imm = neon_vop_add_pairs(r.wide->op == Op::ZExt, 2);
                            acc_next[ri].push_back(n);
                            continue;
                        }
                        Inst* h = r.wide->op == Op::SExt ? vmake(v, Op::Sar, {x, ib_.entry_const(Ty::I32, 31)})
                                                         : get(ib_.entry_const(Ty::I32, 0));
                        acc_next[ri].push_back(qop(v, 0xD4, a, qop(v, 0xD4, qop(v, 0x62, x, h), qop(v, 0x6A, x, h))));
                        continue;
                    }
                    if (grouped && r.op == Op::Add && !r.count && !r.minmax && r.val->op == Op::Load && r.val->mem != lane_
                        && shift_ - shift_of(r.val->mem) <= 2 && uses_in(b, r.val) == 1) {
                        if (u % 2 == 0) {
                            acc_next[ri].push_back(a);
                            continue;
                        }
                        Inst* n = vmake(v, Op::VOp, {a, parts[r.val][shift_ - shift_of(r.val->mem) - 1]});
                        n->imm = neon_vop_add_pairs(!ext_signed(r.val, ext_user(r.val, b)), shift_ - 1);
                        acc_next[ri].push_back(n);
                        continue;
                    }
                    Inst* nv = r.minmax ? minmax(v, r.minmax, a, flipped64(r) ? flip64(v, get(r.val)) : get(r.val))
                        : r.count       ? vmake(v, Op::Sub, {a, count_mask(count_mask, r.val)})
                                        : vmake(v, r.op, {a, get(r.val)});
                    acc_next[ri].push_back(nv);
                    continue;
                }
                i64 lo = 0, hi = 0;
                if (grouped && i->op == Op::Load && i->mem != lane_) {
                    int ls = shift_of(i->mem), by = shift_ - ls, group = by == 2 && copies == 4 ? 4 : 2;
                    bool uns = !ext_signed(i, ext_user(i, b));
                    auto extend = [&](Inst* x, int from, bool high) {
                        Inst* w = vmake(v, Op::VOp, {x});
                        w->imm = high ? neon_vop_extend_high(uns, from)
                                      : x86_vop_pmovx_xmm(!uns, from == 0 ? 0 : from == 1 ? 3 : 5);
                        return w;
                    };
                    Vec<Inst*>& p = parts[i];
                    if (u % group == 0) {
                        p.clear();
                        Inst* a = addr_of(i->ops[0], ls);
                        if (group == by * 2) {
                            p.push_back(vb.load(Ty::V128, Ty::V128, a));
                        } else {
                            Inst* s = vb.make(Op::Splat, Ty::V128, {vb.load(Ty::F64, Ty::F64, a)});
                            s->mem = Ty::F64, s->imm = splat_low_any;
                            p.push_back(s);
                        }
                    }
                    Inst* src = p[0];
                    if (by == 2) {
                        if (u % 2 == 0) p.resize(1), p.push_back(extend(src, ls, u % group == 2));
                        src = p[1];
                    }
                    put(i, extend(src, shift_ - 1, u % 2 != 0));
                    continue;
                }
                if (grouped && i->op == Op::Store && i->mem != lane_) {
                    int to = shift_of(i->mem), by = shift_ - to, group = by == 2 && copies == 4 ? 4 : 2;
                    Vec<Inst*>& p = parts[i];
                    const Inst* x = nullptr;
                    i64 half = i64{1} << (8 * ty_size(i->mem) - 1), pack = 0;
                    const Inst* kept = i->ops[1];
                    if (i64 size = target_has_neon ? extension_bytes(kept) : 0; size >= i64(ty_size(i->mem))) kept = kept->ops[0];
                    if (lane_ == Ty::I32 && group == by * 2 && !arms_.both && limits(kept, x, lo, hi))
                        pack = lo == -half && hi == half - 1 ? to ? 0x6B : 0x63 : lo == 0 && hi == 2 * half - 1 ? to ? 0x2B | 1 << vop_map_shift : 0x67 : 0;
                    p.push_back(pack ? get(const_cast<Inst*>(x)) : truncated_source(get(i->ops[1]), (u64{1} << (8 * ty_size(i->mem))) - 1));
                    if (int(p.size()) < group) continue;
                    auto evens = [&](Inst* x, Inst* y, int lane) {
                        bool shift = (x->op == Op::Shr || x->op == Op::Sar) && (y->op == Op::Shr || y->op == Op::Sar) && x->ops[1]->is_const()
                            && y->ops[1]->is_const(x->ops[1]->imm);
                        i64 k = shift ? x->ops[1]->imm : 0;
                        shift = k > 0 && k <= 8 << lane;
                        Inst* n = vmake(v, Op::VOp, {shift ? x->ops[0] : x, shift ? y->ops[0] : y});
                        n->imm = shift ? neon_vop_shift_narrow(lane, k) : neon_vop_even_lanes(lane);
                        return n;
                    };
                    auto swapped = [&](const Inst* x) {
                        return x->op == Op::Shr && x->ops[1]->is_const(16) && x->ops[0]->op == Op::VOp && x->ops[0]->imm == neon_vop_swap_bytes(2)
                            ? x->ops[0]->ops[0]
                            : nullptr;
                    };
                    Inst *w, *l = swapped(p[0]), *h = swapped(p[1]);
                    if (pack) {
                        w = qop(v, group == 4 ? 0x6B : pack, p[0], p[1]);
                        if (group == 4) w = qop(v, pack, w, qop(v, 0x6B, p[2], p[3]));
                    } else if (to == 1 && l && h && l->op == Op::VOp && h->op == Op::VOp && l->ops[0] == h->ops[0]
                        && l->imm == x86_vop_pmovx_xmm(false, 3) && h->imm == neon_vop_extend_high(true, 1)) {
                        w = vmake(v, Op::VOp, {l->ops[0]}), w->imm = neon_vop_swap_bytes(1);
                    } else {
                        w = evens(p[0], p[1], shift_ - 1);
                    }
                    if (group == 4 && !pack) w = evens(w, evens(p[2], p[3], shift_ - 1), to);
                    p.clear();
                    u -= group - 1;
                    Inst* a = addr_of(i->ops[0], to);
                    u += group - 1;
                    if (group == by * 2) {
                        vb.store(Ty::V128, a, w);
                        continue;
                    }
                    Inst* n = vmake(v, Op::VOp, {w});
                    n->imm = x86_vop_narrow(to + 1, to);
                    Inst* q = vb.make(Op::VToInt, Ty::F64, {n});
                    q->imm = i64(VToIntKind::LowF64);
                    vb.store(Ty::F64, a, q);
                    continue;
                }
                if (i->op == Op::Load && paired_ && lane_ == Ty::I64) {
                    Inst*& all = halves[i];
                    if (!u) all = vb.load(vt_, vt_, addr_of(i->ops[0], 2));
                    Inst* odd = u ? vmake(v, Op::VOp, {all}) : all;
                    if (u) odd->imm = 0x16 | 2 << vop_prefix_shift | vop_unary | vop_l256 | vop_d256 | vop_x256;
                    put(i, odd);
                } else if (i->op == Op::Load && paired_) {
                    Inst*& all = halves[i];
                    if (!u) all = vb.load(vt_, vt_, addr_of(i->ops[0], 0));
                    Inst* k8 = ib_.entry_const(Ty::I32, 8);
                    if (u) put(i, vmake(v, i->mem_signed ? Op::Sar : Op::Shr, {all, k8}));
                    else if (i->mem_signed) put(i, vmake(v, Op::Sar, {vmake(v, Op::Shl, {all, k8}), k8}));
                    else put(i, vmake(v, Op::And, {all, splat32(g, 0x00FF00FF)}));
                } else if (i->op == Op::Store && paired_) {
                    Inst* x = get(i->ops[1]);
                    Inst*& even = halves[i];
                    if (!u) {
                        even = is_byte(i->ops[1]) ? x : vmake(v, Op::And, {x, splat32(g, 0x00FF00FF)});
                        continue;
                    }
                    bool high = (x->op == Op::Shr || x->op == Op::Sar) && x->mem == Ty::I16 && x->ops[1]->is_const(8);
                    Inst* odd = high ? vmake(v, Op::And, {x->ops[0], splat32(g, 0xFF00FF00)})
                                     : vmake(v, Op::Shl, {x, ib_.entry_const(Ty::I32, 8)});
                    vb.store(vt_, addr_of(i->ops[0], 0), vmake(v, Op::Or, {even, odd}));
                } else if (i->op == Op::Load && i->mem != lane_) {
                    int ls = shift_of(i->mem);
                    Inst* src;
                    if (lanes << ls == 16) {
                        src = vb.load(Ty::V128, Ty::V128, addr_of(i->ops[0], ls));
                    } else if constexpr (target_has_neon) {
                        Ty part = lanes << ls == 4 ? Ty::F32 : Ty::F64;
                        src = vb.make(Op::Splat, Ty::V128, {vb.load(part, part, addr_of(i->ops[0], ls))});
                        src->mem = part;
                        src->imm = splat_low_any;
                    } else if (lanes << ls == 4) {
                        Inst* q = vb.load(Ty::I32, Ty::I32, addr_of(i->ops[0], ls));
                        src = vb.make(Op::Splat, Ty::V128, {q});
                        src->mem = Ty::I32;
                        src->imm = splat_low_zero;
                    } else {
                        Inst* q = vb.load(Ty::I64, Ty::I64, addr_of(i->ops[0], ls));
                        src = vb.make(Op::Splat, Ty::V128, {q});
                        src->mem = Ty::I64;
                        src->imm = splat_low_zero;
                    }
                    int form = ls == 0 ? shift_ - 1 : ls == 1 ? shift_ + 1 : 5;
                    Inst* w = vmake(v, Op::VOp, {src});
                    w->imm = vt_ == Ty::V256 ? x86_vop_pmovx_ymm(ext_signed(i, ext_user(i, b)), form)
                                            : x86_vop_pmovx_xmm(ext_signed(i, ext_user(i, b)), form);
                    put(i, w);
                } else if (i->op == Op::Load && arm_of(i)) {
                    Inst* a = addr_of(i->ops[0]);
                    Inst* l = vb.make(Op::VMem, vt_, {a, arm_mask(i)});
                    l->imm = x86_vop_maskmov(false, lane_ == Ty::I64);
                    put(i, l);
                } else if (i->op == Op::Store && arm_of(i)) {
                    Inst* a = addr_of(i->ops[0]);
                    Inst* mk = arm_mask(i);
                    Inst* st = vb.make(Op::VMem, Ty::None, {a, mk, get(i->ops[1])});
                    st->imm = x86_vop_maskmov(false, false);
                } else if (is_tri(i)) {
                    Inst* p = vb.make(Op::Add, Ty::I64, {tri_base(i->ops[0], c.iv, b),
                                                         vb.make(Op::Mul, Ty::I64, {jv, ib_.entry_const(Ty::I64, 3)})});
                    if (u) p = vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, 3 * lanes * u)});
                    if (vt_ == Ty::V128) {
                        u8 sel[16];
                        for (int k = 0; k < 16; ++k) sel[k] = u8(k / 4 * 3 + (k & 3));
                        Inst* sh = vmake(v, Op::VOp, {vb.load(Ty::V128, Ty::V128, p), local_vconst(f_, g, sel, 16, Ty::V128, Ty::I8)});
                        sh->imm = 1 << vop_map_shift;
                        put(i, sh);
                        continue;
                    }
                    Inst* lo = vb.load(Ty::V256, Ty::V256, p);
                    Inst* hi = vb.load(Ty::V128, Ty::V128, vb.make(Op::Add, Ty::I64, {p, ib_.entry_const(Ty::I64, 12)}));
                    Inst* both = vmake(v, Op::VOp, {lo, hi});
                    both->imm = x86_vop_inserti128_hi;
                    u8 sel[32];
                    for (int k = 0; k < 32; ++k) sel[k] = u8((k & 15) / 4 * 3 + (k & 3));
                    Inst* sh = vmake(v, Op::VOp, {both, local_vconst(f_, g, sel, 32, Ty::V256, Ty::I8)});
                    sh->imm = 0x00 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    put(i, sh);
                } else if (i->op == Op::Load) {
                    Inst* l = vb.load(vt_, vt_, addr_of(i->ops[0]));
                    put(i, is_rev_access(i->ops[0], c.iv, b) ? lane_reverse(g, v, l) : l);
                } else if (i->op == Op::Store && vt_ == Ty::V128 && (word_ || narrowing_store(i))) {
                    int to = shift_of(i->mem);
                    Inst* n = vmake(v, Op::VOp, {truncated_source(get(i->ops[1]), (u64{1} << (8 * ty_size(i->mem))) - 1)});
                    n->imm = x86_vop_narrow(shift_, to);
                    Ty part = lanes << to == 4 ? Ty::F32 : Ty::F64;
                    Inst* q = vb.make(Op::VToInt, part, {n});
                    q->imm = i64(part == Ty::F32 ? VToIntKind::LowF32 : VToIntKind::LowF64);
                    vb.store(part, addr_of(i->ops[0], to), q);
                } else if (i->op == Op::Store && word_) {
                    Inst* lo8 = is_byte(i->ops[1])
                        ? get(i->ops[1]) : vmake(v, Op::And, {get(i->ops[1]), get(ib_.entry_const(Ty::I32, 0xFF))});
                    Inst* l = vmake(v, Op::VOp, {lo8}, Ty::V128);
                    l->imm = x86_vop_low128;
                    Inst* h = vmake(v, Op::VOp, {lo8}, Ty::V128);
                    h->imm = x86_vop_high128;
                    Inst* pk = vmake(v, Op::VOp, {l, h}, Ty::V128);
                    pk->imm = 0x67;
                    vb.store(Ty::V128, addr_of(i->ops[0], 0), pk);
                } else if (i->op == Op::Store && narrowing_store(i)) {
                    bool b8 = i->mem == Ty::I8;
                    u8 sel[32];
                    for (int k = 0; k < 32; ++k) {
                        int at = k & 15, n = b8 ? 4 : 8;
                        sel[k] = at < n ? u8(b8 ? at * 4 : (at >> 1) * 4 + (at & 1)) : 0x80;
                    }
                    Inst* mk = local_vconst(f_, g, sel, 32, Ty::V256, Ty::I8);
                    Inst* sh = vmake(v, Op::VOp, {get(i->ops[1]), mk});
                    sh->imm = 0x00 | 1 << vop_map_shift | vop_l256 | vop_d256 | vop_x256 | vop_y256;
                    Inst* lo = vmake(v, Op::VOp, {sh}, Ty::V128);
                    lo->imm = x86_vop_low128;
                    Inst* hi = vmake(v, Op::VOp, {sh}, Ty::V128);
                    hi->imm = x86_vop_high128;
                    Inst* both = vmake(v, Op::VOp, {lo, hi}, Ty::V128);
                    both->imm = b8 ? 0x62 : 0x6C;
                    Inst* a = addr_of(i->ops[0], shift_of(i->mem));
                    if (b8) {
                        Inst* q = vb.make(Op::VToInt, Ty::I64, {both});
                        q->imm = i64(VToIntKind::Low64);
                        vb.store(Ty::I64, a, q);
                    } else {
                        vb.store(Ty::V128, a, both);
                    }
                } else if (i->op == Op::Store) {
                    Inst* x = get(i->ops[1]);
                    if (is_rev_access(i->ops[0], c.iv, b)) x = lane_reverse(g, v, x);
                    vb.store(vt_, addr_of(i->ops[0]), x);
                } else if ((i->op == Op::Shl || (i->op == Op::Mul && !tri_.empty())) && i->ops[0] == c.iv) {
                    continue;
                } else if (word_ && (i->op == Op::ZExt8 || (i->op == Op::And && i->ops[1]->is_const(0xFF)))
                           && is_byte(i->ops[0])) {
                    put(i, get(i->ops[0]));
                } else if (word_ && i->op == Op::ZExt8) {
                    put(i, vmake(v, Op::And, {get(i->ops[0]), get(ib_.entry_const(Ty::I32, 0xFF))}));
                } else if (word_ && i->op == Op::SExt8) {
                    Inst* k = ib_.entry_const(Ty::I32, 8);
                    put(i, vmake(v, Op::Sar, {vmake(v, Op::Shl, {get(i->ops[0]), k}), k}));
                } else if (lane_ == Ty::I32 && !narrow_
                           && (i->op == Op::SExt8 || i->op == Op::ZExt8 || i->op == Op::SExt16 || i->op == Op::ZExt16)) {
                    bool b8 = i->op == Op::SExt8 || i->op == Op::ZExt8;
                    if (i->op == Op::ZExt8 || i->op == Op::ZExt16) {
                        put(i, vmake(v, Op::And, {get(i->ops[0]), get(ib_.entry_const(Ty::I32, b8 ? 0xFF : 0xFFFF))}));
                    } else {
                        Inst* k = ib_.entry_const(Ty::I32, b8 ? 24 : 16);
                        put(i, vmake(v, Op::Sar, {vmake(v, Op::Shl, {get(i->ops[0]), k}), k}));
                    }
                } else if (i->op == Op::SExt8 || i->op == Op::ZExt8 || i->op == Op::SExt16 || i->op == Op::ZExt16
                           || i->op == Op::SExt || i->op == Op::ZExt) {
                    put(i, get(i->ops[0]));
                } else if ((i->op == Op::Add || (rev_ && i->op == Op::Sub)) && i->ty == Ty::I64 && lane_ != Ty::I64
                           && (narrow_reduce_ == Ty::None || !copy.find(i->ops[0]) || is_element_address(i, c.iv, b, &base0))) {
                    continue;
                } else if (rev_ && i->op == Op::Sub && i->ty == Ty::I64 && is_element_address(i, c.iv, b, &base0)) {
                    continue;
                } else if (i->op == Op::Add && i->ty == Ty::I64) {
                    Inst* base;
                    if (is_element_address(i, c.iv, b, &base)) continue;
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                } else if (Inst *ax, *ay; round_average(i, nullptr, &ax, &ay)) {
                    put(i, qop(v, lane_ == Ty::I8 ? 0xE0 : 0xE3, get(ax), get(ay)));
                } else if (narrow_ && lane_ == Ty::I8 && (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && byte_shift(i)) {
                    put(i, byte_lanes_shift(g, v, get(i->ops[0]), i->ops[1]->imm, i->op == Op::Shl));
                } else if (i->op == Op::Mul && lane_ == Ty::I8) {
                    Inst *x = get(i->ops[0]), *z = get(i->ops[1]);
                    auto word = [&](Op o, Inst* p, Inst* q) {
                        Inst* r = vmake(v, o, {p, q});
                        r->mem = Ty::I16;
                        return r;
                    };
                    Inst* k8 = ib_.entry_const(Ty::I32, 8);
                    Inst* low = splat32(g, 0x00FF00FF);
                    Inst* odd = qop(v, 0xD5, word(Op::Shr, x, k8), qop(v, 0xDF, low, z));
                    put(i, vmake(v, Op::Or, {vmake(v, Op::And, {qop(v, 0xD5, x, z), low}), odd}));
                } else if (narrow_ && (i->op == Op::Shr || i->op == Op::Sar) && lane_ == Ty::I8 && i->ops[1]->is_const()
                           && i->ops[1]->imm == 1 && i->ops[0]->op == Op::Add && is_ubyte(i->ops[0]->ops[0])
                           && is_ubyte(i->ops[0]->ops[1])) {
                    Inst* x = get(i->ops[0]->ops[0]);
                    Inst* y = get(i->ops[0]->ops[1]);
                    if constexpr (target_has_neon) {
                        Inst* h = vmake(v, Op::VOp, {x, y});
                        h->imm = neon_vop(true, 0, neon_halving_add);
                        put(i, h);
                        continue;
                    }
                    Inst* avg = vmake(v, Op::VOp, {x, y});
                    avg->imm = 0xE0 | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                    Inst* odd = vmake(v, Op::And, {vmake(v, Op::Xor, {x, y}), get(ib_.entry_const(Ty::I32, 1))});
                    put(i, vmake(v, Op::Sub, {avg, odd}));
                } else if (i->op == Op::Mul && lane_ == Ty::I64 && !wide_mul(i, b)) {
                    Inst *x = get(i->ops[0]), *z = get(i->ops[1]);
                    if (native64_) {
                        Inst* r = vmake(v, Op::VOp, {x, z});
                        r->imm = lane_enc(x86_vop_pmull(false, true));
                        put(i, r);
                        continue;
                    }
                    Inst* k32 = ib_.entry_const(Ty::I64, 32);
                    auto pmul = [&](Inst* p, Inst* q) {
                        Inst* m = vmake(v, Op::VOp, {p, q});
                        m->imm = x86_vop_pmuldq(false);
                        return m;
                    };
                    Inst* mid = nullptr;
                    for (int k = 0; k < 2; ++k) {
                        Inst* o = i->ops[k];
                        if (o->is_const() && u64(o->imm) >> 32 == 0) continue;
                        Inst* hi = o->is_const()
                            ? vec_of(ib_.entry_const(Ty::I64, i64(u64(o->imm) >> 32)))
                            : o->block != b ? vec_of(gb.make(Op::Shr, Ty::I64, {o, k32}))
                            : is_uni(o)     ? vmake(g, Op::Shr, {k ? z : x, k32})
                                            : vmake(v, Op::Shr, {k ? z : x, k32});
                        Inst* t = pmul(hi, k ? x : z);
                        mid = mid ? vmake(v, Op::Add, {mid, t}) : t;
                    }
                    Inst* lo = pmul(x, z);
                    put(i, mid ? vmake(v, Op::Add, {lo, vmake(v, Op::Shl, {mid, k32})}) : lo);
                } else if (two_bit_mul(i) && !full_) {
                    u64 c = u64(i->ops[1]->imm);
                    Inst* x = get(i->ops[0]);
                    auto sh = [&](int k) { return k ? vmake(v, Op::Shl, {x, ib_.entry_const(Ty::I32, k)}) : x; };
                    Inst* r = sh(std::countr_zero(c));
                    c &= c - 1;
                    put(i, c ? vmake(v, Op::Add, {r, sh(std::countr_zero(c))}) : r);
                } else if (i->op == Op::Mul) {
                    Inst* mul = vmake(v, Op::VOp, {get(i->ops[0]), get(i->ops[1])});
                    mul->imm = lane_ == Ty::I64 ? x86_vop_pmuldq(i->ops[0]->op == Op::SExt)
                                                      & ~(vt_ == Ty::V256 ? 0 : vop_l256 | vop_d256 | vop_x256 | vop_y256)
                                                : x86_vop_pmull(lane_ == Ty::I16, vt_ == Ty::V256);
                    put(i, mul);
                } else if (!target_has_neon && is_mask(i) && narrow_ && (i->op == Op::And || i->op == Op::Or)) {
                    put(i, vmake(v, i->op, {true_mask(i->ops[0]), true_mask(i->ops[1])}));
                } else if (target_has_neon && is_mask(i) && word_ && (i->op == Op::And || i->op == Op::Or)) {
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                } else if (target_has_neon && (is_mask(i) || is_bval(i))) {
                    Inst* mk = neon_compare(v, i->op, get(i->ops[0]), get(i->ops[1]));
                    if (is_bval(i))
                        mk = i->op == Op::Ne ? vmake(v, Op::Add, {mk, get(ib_.entry_const(lane_, 1))})
                                             : vmake(v, Op::And, {mk, get(ib_.entry_const(lane_, 1))});
                    else if (word_ && i->op == Op::Ne)
                        mk = vmake(v, Op::Xor, {mk, get(ib_.entry_const(Ty::I32, -1))});
                    put(i, mk);
                } else if (is_mask(i) && narrow_) {
                    put(i, narrow_mask(i));
                } else if (is_mask(i) || is_bval(i)) {
                    Op o = i->op;
                    Inst* l = get(i->ops[0]);
                    Inst* r = get(i->ops[1]);
                    if (o >= Op::Ult) as_signed(i, o, l, r);
                    bool swap = o == Op::Slt || o == Op::Sge;
                    Inst* mk = vmake(v, Op::VOp, {swap ? r : l, swap ? l : r});
                    bool eq = o == Op::Eq || o == Op::Ne;
                    mk->imm = lane_ == Ty::I64 ? (eq ? x86_vop_pcmpeqq_ymm : x86_vop_pcmpgtq(true))
                                               : x86_vop_pcmpd(eq, vt_ == Ty::V256);
                    if (is_bval(i))
                        mk = o == Op::Sge || o == Op::Sle || o == Op::Ne
                            ? vmake(v, Op::Add, {mk, get(ib_.entry_const(lane_, 1))})
                            : vmake(v, Op::Sub, {get(ib_.entry_const(lane_, 0)), mk});
                    put(i, mk);
                } else if (sat_[i->id] == 2) {
                    continue;
                } else if (sat_[i->id] == 1) {
                    Inst *x, *y;
                    int k = sat_op(i, &x, &y);
                    i64 ymm = vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0;
                    auto op2 = [&](i64 imm, Inst* p, Inst* q) {
                        Inst* r = vmake(v, Op::VOp, {get(p), get(q)});
                        r->imm = imm | ymm;
                        return r;
                    };
                    bool w = lane_ == Ty::I16;
                    if (k == minmax_form) {
                        bool uns = lane_unsigned(x) && lane_unsigned(y), most = select_minmax(i) > 0;
                        put(i, op2(neon_vop(uns, shift_, most ? 12 : 13), x, y));
                    } else if (k == abs_form) {
                        Inst* r = vmake(v, Op::VOp, {get(x)});
                        r->imm = (w ? 0x1D : 0x1C) | 1 << vop_map_shift | vop_unary;
                        put(i, r);
                    } else if (k == 4) {
                        i64 mx = w ? 0xEE : 0x3C | 1 << vop_map_shift | vop_vex, mn = w ? 0xEA : 0x38 | 1 << vop_map_shift | vop_vex;
                        put(i, vmake(v, Op::Sub, {op2(mx, x, y), op2(mn, x, y)}));
                    } else if (k == 3) {
                        put(i, vmake(v, Op::Or, {op2(0xD8 + w, x, y), op2(0xD8 + w, y, x)}));
                    } else if (lane_unsigned(x) && lane_unsigned(y)) {
                        put(i, op2((k == 2 ? 0xDC : 0xD8) + w, x, y));
                    } else if (lane_ == Ty::I16) {
                        Inst* y16 = nullptr;
                        for (auto [from, to] : sat_y)
                            if (from == y) y16 = to;
                        if (!y16) {
                            auto gb2 = ib_.before_terminator(g);
                            Inst* big = gb2.make(Op::Ugt, Ty::I32, {y, ib_.entry_const(Ty::I32, 0xFFFF)});
                            y16 = gb2.make(Op::Select, Ty::I32, {big, ib_.entry_const(Ty::I32, 0xFFFF), y});
                            sat_y.push_back({y, y16});
                        }
                        Inst* r = vmake(v, Op::VOp, {get(x), get(y16)});
                        r->imm = 0xD9 | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                        put(i, r);
                    } else {
                        Inst* m = vmake(v, Op::VOp, {get(x), get(y)});
                        m->imm = x86_vop_pmaxminud(true, vt_ == Ty::V256);
                        put(i, vmake(v, Op::Sub, {m, get(y)}));
                    }
                } else if (Vec<const Inst*> parts; i->op == Op::Select && !arms_.both
                           && (lane_ == Ty::I32 || (full_ && (lane_ == Ty::I16 || lane_ == Ty::I8)) || (native64_ && lane_ == Ty::I64))
                           && i->ty == i->ops[1]->ty && !i->ops[0]->ops.empty()
                           && is_abs(i, i->ops[0]->ops[0], parts)) {
                    Inst* x = get(i->ops[0]->ops[0]);
                    if (lane_unsigned(i->ops[0]->ops[0])) {
                        put(i, x);
                        continue;
                    }
                    Inst* s = !full_ ? vmake(v, Op::Sar, {x, ib_.entry_const(Ty::I32, 31)}) : nullptr;
                    Inst* r = s ? vmake(v, Op::Sub, {vmake(v, Op::Xor, {x, s}), s}) : vmake(v, Op::VOp, {x});
                    if (!s)
                        r->imm = lane_enc((lane_ == Ty::I64 ? 0x1F : lane_ == Ty::I32 ? 0x1E : lane_ == Ty::I16 ? 0x1D : 0x1C) | 1 << vop_map_shift
                                          | vop_unary | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 : 0));
                    put(i, r);
                } else if (int d = full_ && (lane_ == Ty::I32 || (native64_ && lane_ == Ty::I64)) && !(arms_.both && i->ops[0] == arms_.both)
                                       ? select_minmax(i)
                                       : 0) {
                    Inst* r = vmake(v, Op::VOp, {get(i->ops[1]), get(i->ops[2])});
                    r->imm = lane_enc(d == 2 || d == -2 ? x86_vop_pmaxminud(d > 0, vt_ == Ty::V256) : x86_vop_pmaxminsd(d > 0, vt_ == Ty::V256));
                    put(i, r);
                } else if (const Inst* x; target_has_neon && full_ && lane_ == Ty::I32 && !arms_.both && limits(i, x, lo, hi)) {
                    Inst* r = vmake(v, Op::VOp, {get(i->ops[2]), get(i->ops[1])});
                    r->imm = x86_vop_pmaxminsd(i->ops[1]->is_const(lo), false);
                    put(i, r);
                } else if (Inst *a = i->op == Op::Select ? i->ops[1] : nullptr, *z = a ? i->ops[2] : nullptr;
                           a && narrow_ && vector_bytes_ == 32 && select_minmax(i)
                           && ((lane_unsigned(a) && lane_unsigned(z)) || (lane_signed(a) && lane_signed(z)))) {
                    put(i, narrow_minmax(v, select_minmax(i) > 0, !(lane_unsigned(a) && lane_unsigned(z)), get(a), get(z)));
                } else if (i->op == Op::Select) {
                    Op co = i->ops[0]->op;
                    bool both = arms_.both && i->ops[0] == arms_.both;
                    bool inverse = !both && (narrow_ ? narrow_inverse(i->ops[0]) : inverse_mask(co));
                    Inst* x = get(i->ops[inverse ? 2 : 1]);
                    Inst* y = get(i->ops[inverse ? 1 : 2]);
                    Inst* sel_mask = both ? side_mask(1) : get(i->ops[0]);
                    Inst* ys = i->ops[inverse ? 1 : 2];
                    if (ys->is_const(0)) {
                        put(i, vmake(v, Op::And, {x, sel_mask}));
                    } else if (!target_has_neon && narrow_ && i->ops[inverse ? 2 : 1]->is_const(0)) {
                        put(i, qop(v, 0xDF, sel_mask, y));
                    } else if (full_) {
                        Inst* bl = vmake(v, Op::VOp, {y, x, sel_mask});
                        bl->imm = vt_ == Ty::V256 ? x86_vop_pblendvb_ymm : x86_vop_pblendvb_xmm;
                        put(i, bl);
                    } else {
                        put(i, vmake(v, Op::Xor, {y, vmake(v, Op::And, {vmake(v, Op::Xor, {x, y}), sel_mask})}));
                    }
                } else if (i->op == Op::Bswap || i->op == Op::Popcnt) {
                    Inst* r = vmake(v, Op::VOp, {get(i->ops[0])});
                    r->imm = i->op == Op::Bswap ? neon_vop_swap_bytes(shift_) : neon_vop_count_bits(shift_);
                    put(i, r);
                } else if (i->op == Op::Rotl) {
                    i64 bits = i64(ty_size(lane_)) * 8, k = i->ops[1]->imm & (bits - 1);
                    Inst* x = get(i->ops[0]);
                    put(i, !k ? x : vmake(v, Op::Or, {vmake(v, Op::Shl, {x, ib_.entry_const(Ty::I32, k)}),
                                                     vmake(v, Op::Shr, {x, ib_.entry_const(Ty::I32, bits - k)})}));
                } else if (i->op == Op::Not) {
                    put(i, vmake(v, Op::Xor, {get(i->ops[0]), get(ib_.entry_const(lane_, -1))}));
                } else if (i->op == Op::Neg) {
                    put(i, vmake(v, Op::Sub, {get(ib_.entry_const(lane_, 0)), get(i->ops[0])}));
                } else if (int w = narrow_ ? word_shift(i) : 0) {
                    Inst* x = get(i->ops[0]);
                    i64 k = i->ops[1]->imm;
                    if (w >= 3) {
                        x = vmake(v, Op::VOp, {get(i->ops[0]->ops[0]), get(i->ops[0]->ops[1])});
                        x->imm = (w == 3 ? 0xE4 : 0xE5) | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                        k -= 16;
                    }
                    put(i, k ? vmake(v, w & 1 ? Op::Shr : Op::Sar, {x, ib_.entry_const(i->ops[1]->ty, k)}) : x);
                } else if ((i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) && !i->ops[1]->is_const()
                           && i->ops[1]->block == b) {
                    Inst* sh = vmake(v, Op::VOp, {get(i->ops[0]), get(i->ops[1])});
                    sh->imm = (i->op == Op::Shl ? 0x47 : i->op == Op::Shr ? 0x45 : 0x46) | 1 << vop_map_shift
                        | (lane_ == Ty::I64 ? vop_w : 0) | (vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                    put(i, sh);
                } else if (i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar) {
                    Inst* n = i->ops[1]->is_const() ? ib_.entry_const(i->ops[1]->ty, i->ops[1]->imm) : i->ops[1];
                    put(i, vmake(v, i->op == Op::Sar && low_shift(i) ? Op::Shr : i->op, {get(i->ops[0]), n}));
                } else {
                    put(i, vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])}));
                }
            }
        }
        if (apart) pair_vector_accesses(v);
        for (usize r = 0; r < reds_.size(); ++r)
            for (int u = 0; u < copies; ++u)
                add_operand(acc[r][u], acc_next[r][u]);
        for (usize r = 0; r < upper_.size(); ++r)
            for (usize u = 0; u < upper_[r].size(); ++u) add_operand(upper_[r][u], upper_next_[r][u]);
        Vec<Inst*> ind_next;
        for (usize k = 0; k < inds_.size(); ++k) {
            auto by = i64(u64(step) * u64(inds_[k].k));
            add_operand(ind_v[k], vmake(v, Op::Add, {ind_v[k], vec_of(ib_.entry_const(lane_, by))}));
            if (Inst* sp = ind_s[k]) {
                ind_next.push_back(vb.make(Op::Add, sp->ty, {sp, ib_.entry_const(sp->ty, by)}));
                add_operand(sp, ind_next.back());
            }
        }
        Inst* bound = c.bound;
        if (limit && !known) {
            Inst* most = ib_.entry_const(Ty::I64, limit);
            bound = gb.make(Op::Select, Ty::I64, {gb.make(Op::Sgt, Ty::I32, {gb.make(Op::Sub, Ty::I64, {bound, c.start}), most}),
                                                  gb.make(Op::Add, Ty::I64, {c.start, most}), bound});
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, walk_ ? step * walk_elem_size : step, bound,
                                 (live_out_ ? step : step - 1) + (tri_.empty() ? 0 : tri_room), walk_);
        Vec<Inst*> folded;
        Inst* slot = nullptr;
        if (!reds_.empty() && narrow_reduce_ == Ty::None) {
            slot = lane_slot(f_, vector_bytes_);
        }
        for (usize r = 0; r < reds_.size(); ++r) {
            Op op = reds_[r].count || (reds_[r].op == Op::Sub && !reds_[r].wide) ? Op::Add : reds_[r].op;
            if (reds_[r].narrow == Reduction::WideDwords || reds_[r].narrow == Reduction::Halves) {
                Inst* sum = fold_wide(m, reds_[r], acc_next[r], upper_next_[r], mb.make(Op::Sub, Ty::I64, {jv2, c.start}));
                folded.push_back(mb.make(Op::Add, Ty::I64, {reds_[r].phi->ops[c.pre_idx], sum}));
                continue;
            }
            if (reds_[r].narrow) {
                folded.push_back(fold_narrow(m, reds_[r], acc_next[r], reds_[r].phi->ops[c.pre_idx]));
                continue;
            }
            auto fold_lane = [&](Inst* e, Inst* s) {
                if (int d = reds_[r].minmax) {
                    bool u = d == 2 || d == -2;
                    Inst* pick = mb.make(d > 0 ? (u ? Op::Ugt : Op::Sgt) : (u ? Op::Ult : Op::Slt), Ty::I32, {e, s});
                    return mb.make(Op::Select, lane_, {pick, e, s});
                }
                return mb.make(op, reds_[r].phi->ty, {s, e});
            };
            Inst* vsum = acc_next[r][0];
            for (int u = 1; u < copies; ++u)
                vsum = reds_[r].minmax
                    ? minmax(m, reds_[r].minmax, vsum, acc_next[r][u])
                    : reds_[r].wide ? qop(m, 0xD4, vsum, acc_next[r][u])
                    : vmake(m, reds_[r].count ? Op::Add : op, {vsum, acc_next[r][u]});
            i64 n_lanes = lanes;
            if (reds_[r].wide || (reds_[r].zext && lane_ == Ty::I32 && vt_ == Ty::V256)) {
                auto un = [&](Inst* x, Ty t, i64 enc) {
                    Inst* h = mb.make(Op::VOp, t, {x});
                    h->imm = enc;
                    return h;
                };
                auto addq = [&](Inst* x, Inst* y, Ty t) {
                    Inst* a = mb.make(Op::VOp, t, {x, y});
                    a->imm = 0xD4 | (t == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0);
                    return a;
                };
                Inst* q = reds_[r].wide ? vsum
                    : addq(un(un(vsum, Ty::V128, x86_vop_low128), Ty::V256, x86_vop_pmovx_ymm(false, 5)),
                           un(un(vsum, Ty::V128, x86_vop_high128), Ty::V256, x86_vop_pmovx_ymm(false, 5)), Ty::V256);
                if (q->ty == Ty::V256)
                    q = addq(un(q, Ty::V128, x86_vop_low128), un(q, Ty::V128, x86_vop_high128), Ty::V128);
                q = addq(q, un(q, Ty::V128, 0x70 | vop_unary | vop_has_imm | i64{0x4E} << vop_imm_shift), Ty::V128);
                Inst* e = mb.make(Op::VToInt, Ty::I64, {q});
                e->imm = i64(VToIntKind::Low64);
                folded.push_back(mb.make(op, Ty::I64, {reds_[r].phi->ops[c.pre_idx], e}));
                continue;
            }
            const bool shuffle = !(reds_[r].zext && lane_ == Ty::I32);
            if (vt_ == Ty::V256 && shuffle) {
                auto half = [&](i64 enc) {
                    Inst* h = mb.make(Op::VOp, Ty::V128, {vsum});
                    h->imm = enc;
                    return h;
                };
                Inst* lo = half(x86_vop_low128);
                Inst* hi = half(x86_vop_high128);
                vsum =
                    reds_[r].minmax ? minmax(m, reds_[r].minmax, lo, hi, Ty::V128) : vmake(m, op, {lo, hi}, Ty::V128);
                n_lanes = lanes / 2;
            }
            if (target_has_neon && op == Op::Add && !reds_[r].minmax && lane_ == Ty::I32 && vt_ == Ty::V128) {
                bool wide = !shuffle;
                Inst* e = mb.make(Op::VToInt, wide ? Ty::I64 : Ty::I32, {vsum});
                e->imm = i64(wide ? VToIntKind::SumLanes32To64 : VToIntKind::SumLanes32);
                Inst* s = fold_lane(e, reds_[r].phi->ops[c.pre_idx]);
                if (Inst* x = reds_[r].ext) s = mb.make(x->op, Ty::I32, {s});
                folded.push_back(s);
                continue;
            }
            if (shuffle) {
                for (i64 sh : {i64{0x4E}, i64{0xB1}}) {
                    if (sh == 0xB1 && lane_ != Ty::I32) break;
                    Inst* t = mb.make(Op::VOp, Ty::V128, {vsum});
                    t->imm = 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift;
                    vsum = reds_[r].minmax ? minmax(m, reds_[r].minmax, vsum, t, Ty::V128)
                                           : vmake(m, op, {vsum, t}, Ty::V128);
                }
                Inst* e = mb.make(Op::VToInt, lane_, {vsum});
                e->imm = i64(lane_ == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32);
                if (flipped64(reds_[r])) e = mb.make(Op::Xor, Ty::I64, {e, ib_.entry_const(Ty::I64, INT64_MIN)});
                if (reds_[r].low) e = mb.make(Op::Trunc, Ty::I32, {e});
                Inst* s = fold_lane(e, reds_[r].phi->ops[c.pre_idx]);
                if (Inst* x = reds_[r].ext) s = mb.make(x->op, Ty::I32, {s});
                folded.push_back(s);
                continue;
            }
            mb.store(vsum->ty, slot, vsum);
            Inst* s = reds_[r].phi->ops[c.pre_idx];
            for (i64 l = 0; l < n_lanes; ++l) {
                Inst* addr = l
                    ? mb.make(Op::Add, Ty::I64, {slot, ib_.entry_const(Ty::I64, l * i64(ty_size(lane_)))})
                    : slot;
                Inst* ld = mb.load(lane_, lane_, addr);
                if (reds_[r].zext && lane_ == Ty::I32) ld = mb.make(Op::ZExt, Ty::I64, {ld});
                s = fold_lane(ld, s);
            }
            if (Inst* x = reds_[r].ext) s = mb.make(x->op, Ty::I32, {s});
            folded.push_back(s);
        }
        continue_scalar(f_, c, full, m, jv2, walk_ ? Op::Ne : Op::Slt, c.bound, live_out_);
        for (usize r = 0; r < reds_.size(); ++r) add_operand(reds_[r].phi, folded[r]);
        for (usize k = 0, s = 0; k < inds_.size(); ++k)
            if (ind_s[k]) add_operand(inds_[k].val, ind_next[s++]);
        if (tg != g) add_scalar_entry(b, tg, c.pre_idx);
        if (full != g) add_scalar_entry(b, g, c.pre_idx);
        if (shared) {
            skip_rest(c, whole_->trip);
            if (whole_->apart) skip_rest(c, whole_->apart);
            enter_rest(f_, c, whole_->full, g, v, m, walk_ ? step * walk_elem_size : step);
            b->short_tail = lanes <= 4;
        }
        if (live_out_) return;
        Vec<Inst*> upd;
        for (const auto& red : reds_) upd.push_back(red.upd);
        join_exit(f_, c, m, upd, folded);
        if (narrow_ && !size_ && (two_words || (lane_ == Ty::I8 && step >= 32)) && !walk_ && !rev_ && !arms_.arm && tri_.empty()
            && !(known && const_span(c.start, c.bound) % 32 < 16))
            half_step(b, false);
        else if (limit && !(known && const_span(c.start, c.bound) % step < 16))
            half_step(b, false);
        else if (long_chain && !single_step_ && !size_ && !known && !walk_ && !arms_.arm && tri_.empty())
            half_step(b, true);
    }
};

}

bool collapse_nests(Function& f) {
    bool changed = false;
    auto users = [&](const Inst* v, Vec<Inst*>& out) {
        out.clear();
        for (Block* b : f.blocks) {
            if (b->preds.empty() && b != f.blocks[0]) continue;
            for (Inst* u : b->insts)
                for (Inst* o : u->ops)
                    if (o == v) out.push_back(u);
        }
    };
    auto const_of = [](const Inst* i, i64& v) { return i->is_const() && (v = i->imm, true); };
    for (usize bi = 0; bi < f.blocks.size(); ++bi) {
        Block* in = f.blocks[bi];
        CountedLoop ci;
        if (!counted_loop(in, ci) || ci.step != 1 || ci.cmp->op == Op::Ne || ci.iv->ty != Ty::I64) continue;
        i64 t = 0, z = -1;
        if (!const_of(ci.bound, t) || !const_of(ci.start, z) || z != 0 || t < 1 || (t & (t - 1)) != 0) continue;
        Block* o = ci.pre;
        Block* l = ci.exit;
        if (o->preds.size() != 2 || l->preds.size() != 1 || l->succs.size() != 2 || l->succs[0] != o || l->insts.size() != 3)
            continue;
        usize lo = o->preds[0] == l ? 0 : 1;
        if (o->preds[lo] != l || o->preds[1 - lo] == l) continue;
        Block* p = o->preds[1 - lo];
        Block* e = l->succs[1];
        Inst* lt = l->terminator();
        Inst* lc = lt->ops[0];
        Inst* onext = l->insts[0];
        i64 n = 0, one = 0;
        if (lt->op != Op::CondBr || lc != l->insts[1] || (lc->op != Op::Slt && lc->op != Op::Ult) || lc->ops[0] != onext
            || !const_of(lc->ops[1], n) || n < 1 || n > (i64{1} << 31) || t > (i64{1} << 31) || onext->op != Op::Add
            || !const_of(onext->ops[1], one) || one != 1 || p->succs.size() != 1 || e == o || e == in)
            continue;
        Inst* ov = onext->ops[0];
        i64 ov0 = -1;
        if (ov->op != Op::Phi || ov->block != o || ov->ty != Ty::I64 || ov->ops[lo] != onext || !const_of(ov->ops[1 - lo], ov0)
            || ov0 != 0)
            continue;
        usize np = o->count_leading(Op::Phi);
        if (o->insts.size() != np + 3) continue;
        Inst* sh = o->insts[np];
        Inst* a = o->insts[np + 1];
        i64 k = -1;
        if (sh->op != Op::Shl || sh->ops[0] != ov || !const_of(sh->ops[1], k) || k < 0 || k > 62 || a->op != Op::Add
            || a->ty != Ty::I64 || a->ops[1] != sh || a->ops[0]->block == o || a->ops[0]->block == in
            || a->ops[0]->block == l)
            continue;
        Vec<Inst*> us;
        bool ok = true;
        users(a, us);
        for (Inst* u : us) {
            i64 s = -1;
            Inst* r = u->ops.size() == 2 ? u->ops[1] : nullptr;
            if (r == ci.iv) s = 0;
            else if (!r || r->op != Op::Shl || r->ops[0] != ci.iv || !const_of(r->ops[1], s)) s = -1;
            ok = ok && u->block == in && u->op == Op::Add && u->ops[0] == a && s >= 0 && s < 8 && (t << s) == (i64{1} << k);
        }
        Vec<Inst*> xs;
        users(ci.iv, xs);
        for (Inst* u : xs) {
            if (u == ci.next) continue;
            if (u->op == Op::Add && u->ops[0] == a && u->ops[1] == ci.iv) continue;
            ok = ok && u->op == Op::Shl && u->ops[0] == ci.iv;
            users(u, us);
            for (Inst* w : us) ok = ok && w->op == Op::Add && w->ops[0] == a && w->ops[1] == u;
        }
        users(ci.next, us);
        ok = ok && us.size() == 2;
        users(ci.cmp, us);
        ok = ok && us.size() == 1;
        users(sh, us);
        ok = ok && us.size() == 1;
        users(ov, us);
        ok = ok && us.size() == 2;
        users(onext, us);
        ok = ok && us.size() == 2;
        for (usize q = 0; ok && q < np; ++q) {
            Inst* op = o->insts[q];
            if (op == ov) continue;
            users(op, us);
            ok = us.size() == 1 && us[0]->op == Op::Phi && us[0]->block == in && us[0]->ops[ci.pre_idx] == op
                 && op->ops[lo] == us[0]->ops[ci.back_idx];
        }
        for (Inst* ip : in->phis())
            ok = ok && (ip == ci.iv || (ip->ops[ci.pre_idx]->op == Op::Phi && ip->ops[ci.pre_idx]->block == o));
        if (!ok) continue;
        for (Inst* ip : in->phis())
            if (ip != ci.iv) set_operand(ip, ci.pre_idx, ip->ops[ci.pre_idx]->ops[1 - lo]);
        users(a, us);
        for (Inst* u : us) set_operand(u, 0, a->ops[0]);
        set_operand(ci.cmp, 1, IRBuilder(f).entry_const(Ty::I64, t * n));
        in->preds.replace(o, p);
        p->succs.replace(o, in);
        in->succs.replace(l, e);
        e->preds.replace(l, in);
        o->preds.clear();
        l->succs = {o};
        o->succs.clear();
        changed = true;
        --bi;
    }
    if (changed) {
        remove_unreachable(f);
        eliminate_dead_code(f);
        compute_rpo(f);
        compute_dominators(f);
    }
    return changed;
}

static bool offset_latch_tests(Function& f) {
    bool any = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!self_loop(b, c)) continue;
        Inst* t = b->terminator();
        Inst* cmp = t->ops[0];
        Op op = cmp->op;
        if (op != Op::Ult && op != Op::Ule && op != Op::Slt && op != Op::Sle) continue;
        Inst *x = cmp->ops[0], *n = cmp->ops[1];
        if (x->op != Op::Add || !x->ops[1]->is_const() || n->block == b || (x->ty != Ty::I32 && x->ty != Ty::I64)
            || n->ty != x->ty)
            continue;
        usize back = c.back_idx;
        Block* pre = c.pre;
        Inst* iv = x->ops[0];
        i64 d = x->ops[1]->imm;
        if (iv->op == Op::Add && iv->ops[1]->is_const(1)) d += 1, iv = iv->ops[0];
        if (iv->op != Op::Phi || iv->block != b || iv->ops.size() != 2) continue;
        Inst *next = iv->ops[back], *s = iv->ops[1 - back];
        bool plus_one_le = x == next && (op == Op::Ule || op == Op::Sle) && s->block != b;
        if (next->op != Op::Add || next->ops[0] != iv || !next->ops[1]->is_const(1)
            || (!plus_one_le && (!s->is_const() || s->imm < 0 || s->imm >= (i64(1) << 30))) || d < 1
            || d >= (i64(1) << 30))
            continue;
        if (d == 1 && (op == Op::Slt || op == Op::Ult)) continue;
        bool sgn = op == Op::Slt || op == Op::Sle;
        if (op == Op::Ule || op == Op::Sle) {
            if (x->ty == Ty::I32 && !(sgn && x->nsw)) continue;
            d -= 1;
        }
        d -= 1;
        auto exits = [](const Inst* i) { return i->op == Op::Call || i->op == Op::Syscall; };
        if (d < 0 && any_of(b->insts, exits)) continue;
        Inst* bound = n;
        if (d < 0) {
            auto pb = IRBuilder(f).before_terminator(pre);
            bound = pb.make(Op::Add, x->ty, {n, pb.constant(x->ty, 1)});
        } else if (d > 0) {
            auto pb = IRBuilder(f).before_terminator(pre);
            Inst* dc = pb.constant(x->ty, d);
            Inst* ge = pb.make(sgn ? Op::Sge : Op::Uge, Ty::I32, {n, dc});
            Inst* sub = pb.make(Op::Sub, x->ty, {n, dc});
            bound = pb.make(Op::Select, x->ty, {ge, sub, pb.constant(x->ty, 0)});
        }
        set_operand(t, 0, IRBuilder(f).before(t).make(sgn ? Op::Slt : Op::Ult, Ty::I32, {next, bound}));
        any = true;
    }
    return any;
}

static Vec<Pair<Inst*, Inst*>> pointer_latch_tests(Function& f) {
    Vec<Pair<Inst*, Inst*>> was;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c, op_bit_lo(Op::Ult)) || c.next->ty != Ty::I64 || (c.step != 2 && c.step != 4 && c.step != 8)
            || uses_in(f, c.cmp) != 1 || none_of(b->insts, [&](const Inst* i) {
                   return (i->op == Op::Load || i->op == Op::Store) && i->ops[0] == c.iv && ty_size(i->mem) == c.step;
               }))
            continue;
        auto pb = IRBuilder(f).before_terminator(c.pre);
        auto k = [&](i64 v) { return pb.constant(Ty::I64, v); };
        Inst* up = pb.make(Op::Add, Ty::I64, {pb.make(Op::Sub, Ty::I64, {c.bound, c.start}), k(c.step - 1)});
        Inst* span = pb.select(pb.cmp(Op::Ugt, c.bound, c.start), pb.make(Op::And, Ty::I64, {up, k(-c.step)}), k(c.step));
        was.push_back({c.cmp, c.bound});
        c.cmp->op = Op::Ne;
        set_operand(c.cmp, 1, pb.make(Op::Add, Ty::I64, {c.start, span}));
    }
    return was;
}

static bool select_index_loads(Function& f) {
    struct Addr {
        Inst *base = nullptr, *x = nullptr;
        i64 shift = 0, off = 0;
    };
    auto split = [](Inst* a, Block* b, Addr& r) {
        r = {};
        if (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const()) r.off = a->ops[1]->imm, a = a->ops[0];
        if (a->op != Op::Add || a->ty != Ty::I64 || a->ops[0]->block == b) return false;
        r.base = a->ops[0];
        Inst* t = a->ops[1];
        if (t->op == Op::Shl && t->ops[1]->is_const() && t->ops[1]->imm >= 0 && t->ops[1]->imm < 8)
            r.x = t->ops[0], r.shift = t->ops[1]->imm;
        else r.x = t;
        return true;
    };
    bool any = false;
    for (Block* b : f.blocks) {
        if (b->preds.size() != 2 || (b->preds[0] != b && b->preds[1] != b) || b->preds[0] == b->preds[1]) continue;
        usize back = b->preds[0] == b ? 0 : 1;
        Block* pre = b->preds[1 - back];
        if (pre->succs.size() != 1) continue;
        bool writes = false;
        for (Inst* i : b->insts) writes |= has_side_effects(i->op) && !is_terminator(i->op);
        if (writes) continue;
        Vec<Inst*> loads;
        for (Inst* i : b->insts)
            if (i->op == Op::Load) loads.push_back(i);
        for (Inst* l : loads) {
            Addr al, aq;
            if ((l->ty != Ty::I32 && l->ty != Ty::I64) || !split(l->ops[0], b, al)) continue;
            Inst* p = al.x;
            if (p->op != Op::Phi || p->block != b || p->ty != Ty::I64) continue;
            Inst* u = p->ops[back];
            Inst *q = u, *c = nullptr;
            bool q_true = true;
            if (u->op == Op::Select && u->block == b && (u->ops[1] == p) != (u->ops[2] == p))
                c = u->ops[0], q_true = u->ops[2] == p, q = q_true ? u->ops[1] : u->ops[2];
            Inst* lq = nullptr;
            for (Inst* j : b->insts)
                if (j != l && j->op == Op::Load && j->mem == l->mem && j->ty == l->ty && j->mem_signed == l->mem_signed
                    && split(j->ops[0], b, aq) && aq.x == q && aq.base == al.base && aq.shift == al.shift
                    && aq.off == al.off) {
                    lq = j;
                    break;
                }
            if (!lq) continue;
            auto pb = IRBuilder(f).before_terminator(pre);
            Inst* m0 = p->ops[1 - back];
            Inst* ix = al.shift ? pb.make(Op::Shl, Ty::I64, {m0, pb.constant(Ty::I64, al.shift)}) : m0;
            Inst* a0 = pb.make(Op::Add, Ty::I64, {al.base, ix});
            if (al.off) a0 = pb.make(Op::Add, Ty::I64, {a0, pb.constant(Ty::I64, al.off)});
            Inst* l0 = pb.load(l->ty, l->mem, a0, l->mem_signed);
            Inst* v = IRBuilder(f).at_index(b, 0).make(Op::Phi, l->ty);
            Inst* next = lq;
            if (c) {
                auto bb = IRBuilder(f).before_terminator(b);
                next = q_true ? bb.make(Op::Select, l->ty, {c, lq, v}) : bb.make(Op::Select, l->ty, {c, v, lq});
            }
            set_operands(v, back == 0 ? OpList{next, l0} : OpList{l0, next});
            for (Inst* i : insts_of(f)) replace_operand(i, l, v);
            any = true;
        }
    }
    return any;
}

static bool choose_addends(Function& f) {
    bool any = false;
    UseTable ut;
    for (Block* b : f.blocks) {
        if (b->preds.size() != 2 || (b->preds[0] == b) == (b->preds[1] == b)) continue;
        usize back = b->preds[0] == b ? 0 : 1;
        for (usize k = 0; k < b->insts.size() && b->insts[k]->op == Op::Phi; ++k) {
            Inst* p = b->insts[k];
            Inst* u = p->ops[back];
            if (p->ty != Ty::I64 && p->ty != Ty::I32) continue;
            auto adds = [](const Inst* o) { return o->op == Op::Add || o->op == Op::Sub; };
            Inst *v = u, *sum[2] = {};
            Vec<Pair<Inst*, bool>> terms;
            while (adds(v) && v->block == b && (v == u || ut.uses(f, v) == 1)) {
                const Inst* o = v->ops[0];
                usize side = v->op == Op::Add && o != p && !(adds(o) && ut.uses(f, o) == 1);
                terms.push_back({v->ops[1 - side], v->op == Op::Sub});
                v = v->ops[side];
            }
            if (v == p && ut.uses(f, p) == 1 && terms.size() > 1 && any_of(terms, [](const auto& t) { return t.second; })) {
                auto ib = IRBuilder(f).before(u);
                for (auto [x, minus] : terms) sum[minus] = sum[minus] ? ib.make(Op::Add, p->ty, {sum[minus], x}) : x;
                u->drop_ub_flags(), u->set_op(sum[0] ? Op::Add : Op::Sub);
                set_operands(u, {p, sum[0] ? ib.make(Op::Sub, p->ty, {sum[0], sum[1]}) : sum[1]});
                any = true;
            }
            if (u->op != Op::Select || u->block != b || u->ops[1] == u->ops[2]) continue;
            if (u->ops[0]->op == Op::And && u->ops[0]->block == b) {
                auto ib = IRBuilder(f).before(u);
                set_operand(u, 0, ib.make(Op::Ne, Ty::I32, {u->ops[0], ib.entry_const(u->ops[0]->ty, 0)}));
                any = true;
            }
            Inst* c = u->ops[0];
            bool on_true = u->ops[2] == p, sets = on_true && u->ops[1]->is_const(1);
            if (c->block != b || !is_int_compare(c->op) || ut.uses(f, p) != 2 - sets) continue;
            if (sets && p->ty == Ty::I32 && (p->ops[1 - back]->is_const(0) || p->ops[1 - back]->is_const(1))) {
                u->set_op(Op::Or);
                set_operands(u, {p, c});
                any = true;
                continue;
            }
            auto ib = IRBuilder(f).before(u);
            auto step = [&](Inst* o) -> Inst* {
                if (o == p) return ib.entry_const(Ty::I32, 0);
                bool steps = o->op == Op::Add && o->block == b && (o->ops[0] == p) != (o->ops[1] == p) && ut.uses(f, o) == 1;
                return steps ? o->ops[o->ops[0] == p] : nullptr;
            };
            v = step(u->ops[1]);
            Inst *w = step(u->ops[2]), *s = c;
            if (!v || !w) continue;
            if (v->is_const() && w->is_const()) {
                if (!fits_i32(v->imm) || !fits_i32(w->imm)) continue;
                bool one = v->imm == 1 && w->imm == 0;
                if (!one) s = ib.select(c, ib.entry_const(Ty::I32, v->imm), ib.entry_const(Ty::I32, w->imm));
                if (p->ty == Ty::I64) s = ib.make(one ? Op::ZExt : Op::SExt, Ty::I64, {s});
            } else {
                Inst* x = on_true ? v : w;
                if (x->block != b || p->ty != Ty::I64 || (u->ops[1] != p && !on_true)) continue;
                bool ext = (x->op == Op::SExt || x->op == Op::ZExt) && x->ops[0]->ty == Ty::I32;
                Inst* y = ext ? x->ops[0] : x;
                Inst* zero = ib.entry_const(y->ty, 0);
                s = ib.select(c, on_true ? y : zero, on_true ? zero : y);
                if (ext) s = ib.make(x->op, Ty::I64, {s});
            }
            u->set_op(Op::Add);
            set_operands(u, {p, s});
            any = true;
        }
    }
    return any;
}

static bool merge_second_counters(Function& f) {
    Replacer rp(f);
    bool any = false;
    for (Block* b : f.blocks) {
        CountedLoop c;
        if (!counted_loop(b, c)) continue;
        bool walk = c.cmp->op == Op::Ne;
        if (c.next->ty != Ty::I64 || (walk ? c.step <= 0 : c.step != 1)) continue;
        Inst *next = c.next, *iv = c.iv, *i0 = c.start;
        Block* pre = c.pre;
        usize back = c.back_idx;
        usize first = b->count_leading(Op::Phi);
        for (usize k = 0; k < first; ++k) {
            Inst* j = b->insts[k];
            Inst* jn = j->ops[back];
            if (j == iv || j->ty != Ty::I64 || jn->op != Op::Add || jn->block != b || jn->ops[0] != j
                || !jn->ops[1]->is_const())
                continue;
            i64 s = jn->ops[1]->imm;
            int sh = s == 1 ? 0 : s == 2 ? 1 : s == 4 ? 2 : s == 8 ? 3 : -1;
            if (walk) sh = s == next->ops[1]->imm ? 0 : -1;
            if (sh < 0) continue;
            Inst* d = j->ops[1 - back];
            auto pb = IRBuilder(f).before_terminator(pre);
            if (walk) {
                d = pb.make(Op::Sub, Ty::I64, {d, i0});
            } else if (!i0->is_const(0)) {
                Inst* scaled = sh ? pb.make(Op::Shl, Ty::I64, {i0, pb.entry_const(Ty::I64, sh)}) : i0;
                d = pb.make(Op::Sub, Ty::I64, {d, scaled});
            }
            auto bb = IRBuilder(f).at(b, first);
            Inst* jr =
                bb.make(Op::Add, Ty::I64, {d, sh ? bb.make(Op::Shl, Ty::I64, {iv, bb.entry_const(Ty::I64, sh)}) : iv});
            rp.set(j, jr), any = true;
            b->erase_at(k--);
            --first;
        }
    }
    if (any) rp.apply(f);
    return any;
}

struct FlatLoop {
    Block *h = nullptr, *t = nullptr, *e = nullptr, *j = nullptr;
    Inst *br = nullptr, *cond = nullptr, *cond2 = nullptr, *bits = nullptr;
    Vec<Inst*> tins, eins, jphis, jrest;
    Inst *tbr = nullptr, *ebr = nullptr;
    Vec<OpList> phi_ops;
    BlockList hsuccs;
};

static bool mask_compare(const Inst* c) {
    return ((c->op >= Op::Eq && c->op <= Op::Uge) || is_fcompare(c->op)) && c->ty == Ty::I32;
}

static bool flatten_loop(Function& f, Block* h, FlatLoop& fl, Vec<u8>& arm) {
    if (h->preds.size() != 2 || h->succs.size() != 2) return false;
    Inst* br = h->terminator();
    if (!br || br->op != Op::CondBr) return false;
    Inst* c = br->ops[0];
    Inst* c2 = nullptr;
    if ((c->op == Op::And || c->op == Op::Or) && c->block == h && mask_compare(c->ops[0]) && mask_compare(c->ops[1])
        && c->ops[0]->block == h && c->ops[1]->block == h && (c->ops[0]->op >= Op::FEq) == (c->ops[1]->op >= Op::FEq)) {
        c2 = c->ops[1];
        c = c->ops[0];
    }
    const bool bit_test = c->op == Op::And && c->ty == Ty::I32 && c->ops[1]->is_const();
    if ((!mask_compare(c) && !bit_test) || c->block != h) return false;
    Block* s0 = h->succs[0];
    Block* s1 = h->succs[1];
    if (s0 == s1 || s0 == h || s1 == h) return false;
    usize mem = 0;
    auto is_arm = [&](Block* x) {
        if (x->preds.size() != 1 || x->succs.size() != 1 || x->succs[0] == h || x->insts.size() > 16) return false;
        for (Inst* i : x->insts) {
            if (i == x->insts.back()) return i->op == Op::Br;
            if (i->op == Op::Phi || (has_side_effects(i->op) && i->op != Op::Store) || (rounding_math && raises_fp_flag(i)))
                return false;
            mem += i->op == Op::Load || i->op == Op::Store;
        }
        return false;
    };
    Block *t = nullptr, *e = nullptr, *j = nullptr;
    bool a0 = is_arm(s0), a1 = is_arm(s1);
    if (a0 && a1 && s0->succs[0] == s1->succs[0]) t = s0, e = s1, j = s0->succs[0];
    else if (a0 && s0->succs[0] == s1) t = s0, j = s1;
    else if (a1 && s1->succs[0] == s0) e = s1, j = s0;
    else return false;
    bool f64_phi = false;
    for (Inst* phi : j->phis()) f64_phi |= phi->ty == Ty::F64;
    if ((!mem && !f64_phi) || j == h || j->preds.size() != 2
        || j->succs.size() != 2 || j->succs[0] != h
        || j->succs[1] == h || (h->preds[0] == j) == (h->preds[1] == j))
        return false;
    Inst* jt = j->terminator();
    if (!jt || jt->op != Op::CondBr) return false;
    Inst* cmp = jt->ops[0];
    if ((cmp->op != Op::Slt && cmp->op != Op::Ult && cmp->op != Op::Ne) || cmp->block != j
        || cmp->ops[0]->op != Op::Add || cmp->ops[0]->ops[0]->op != Op::Phi || cmp->ops[0]->ops[0]->block != h)
        return false;
    bool fp = !bit_test && c->op >= Op::FEq, small = false;
    Ty lane = Ty::None;
    for (Block* x : {h, t, e, j}) {
        if (!x) continue;
        for (Inst* i : x->insts) {
            if (c2 && i != br && contains(i->ops, br->ops[0])) return false;
            if (i->op != Op::Load && i->op != Op::Store) {
                if (has_side_effects(i->op) && !is_terminator(i->op)) return false;
                continue;
            }
            if (!fp && i->op == Op::Load && i->ty == Ty::I32 && (i->mem == Ty::I8 || i->mem == Ty::I16) && (x == h || x == j)) {
                small = true;
                continue;
            }
            if (lane == Ty::None) lane = i->mem;
            if (i->mem != lane || (fp ? lane != Ty::F64 && lane != Ty::F32 : lane != Ty::I32 && lane != Ty::I64)) return false;
        }
    }
    if (small && lane != Ty::I32) return false;
    usize kt = pred_index(j, t ? t : h), ke = pred_index(j, e ? e : h);
    if (kt == SIZE_MAX || ke == SIZE_MAX || kt == ke) return false;
    fl = FlatLoop{};
    if (bit_test) {
        IRBuilder ib(f);
        fl.bits = c;
        c = ib.before(br).cmp(Op::Ne, c, ib.entry_const(Ty::I32, 0));
        set_operand(br, 0, c);
    }
    fl.h = h, fl.t = t, fl.e = e, fl.j = j, fl.br = br, fl.cond = c, fl.cond2 = c2;
    if (arm.size() < usize(f.next_id)) arm.resize(usize(f.next_id), 0);
    h->take_last();
    auto take = [&](Inst* i, u8 side) {
        i->block = h;
        h->append(i);
        arm[i->id] = side;
    };
    if (c2) arm[br->ops[0]->id] = 4;
    if (t) {
        fl.tbr = t->take_last();
        fl.tins = t->insts;
        t->truncate(0);
        for (Inst* i : fl.tins) take(i, 1);
    }
    if (e) {
        fl.ebr = e->take_last();
        fl.eins = e->insts;
        e->truncate(0);
        for (Inst* i : fl.eins) take(i, 2);
    }
    for (Inst* i : j->insts) (i->op == Op::Phi ? fl.jphis : fl.jrest).push_back(i);
    j->truncate(0);
    for (Inst* phi : fl.jphis) {
        fl.phi_ops.push_back(phi->ops);
        set_operands(phi, {br->ops[0], phi->ops[kt], phi->ops[ke]});
        phi->op = Op::Select;
        take(phi, 0);
    }
    for (Inst* i : fl.jrest) take(i, 0);
    fl.hsuccs = h->succs.list();
    h->succs = j->succs.list();
    j->succs[1]->preds.replace(j, h);
    h->preds.replace(j, h);
    return true;
}

static void unflatten_loop(FlatLoop& fl, Vec<u8>& arm) {
    Block* h = fl.h;
    Block* j = fl.j;
    usize tail = fl.tins.size() + fl.eins.size() + fl.jphis.size() + fl.jrest.size();
    h->erase_range(h->insts.size() - tail, tail);
    h->append(fl.br);
    if (fl.bits) set_operand(fl.br, 0, fl.bits), h->erase_inst(fl.cond);
    if (fl.cond2) arm[fl.br->ops[0]->id] = 0;
    auto give = [&](Block* b, const Vec<Inst*>& from, Inst* br) {
        for (Inst* i : from) {
            i->block = b;
            b->append(i);
            arm[i->id] = 0;
        }
        if (br) b->append(br);
    };
    if (fl.t) give(fl.t, fl.tins, fl.tbr);
    if (fl.e) give(fl.e, fl.eins, fl.ebr);
    for (usize k = 0; k < fl.jphis.size(); ++k) {
        fl.jphis[k]->op = Op::Phi;
        set_operands(fl.jphis[k], fl.phi_ops[k]);
    }
    give(j, fl.jphis, nullptr);
    give(j, fl.jrest, nullptr);
    Block* x = h->succs[1];
    h->succs = fl.hsuccs;
    x->preds.replace(h, j);
    h->preds.replace(h, j);
}

struct ValueChain {
    Block *h = nullptr, *t = nullptr, *y = nullptr, *z = nullptr, *j = nullptr;
    Inst* tbr = nullptr;
    usize hy = 0, iy = 0, iz = 0;
    Vec<Inst*> phis;
    Vec<Inst*> zops;
    Vec<Inst*> sels;
    BlockList ypreds, tsuccs;
    OpList tops;
    Inst *wide = nullptr, *wide_phi = nullptr;
    Op wide_op = Op::ZExt;
    Vec<Inst*> wide_consts;
};

static bool unchain_value_test(Function& f, Block* h, ValueChain& vc) {
    if (h->preds.size() != 2 || h->succs.size() != 2) return false;
    Inst* br = h->terminator();
    if (!br || br->op != Op::CondBr || !mask_compare(br->ops[0])) return false;
    auto empty_to = [](Block* x) -> Block* {
        return x->insts.size() == 1 && x->insts[0]->op == Op::Br && x->succs.size() == 1 ? x->succs[0] : nullptr;
    };
    for (usize k = 0; k < 2; ++k) {
        Block* t = h->succs[k];
        Block* y = h->succs[1 - k];
        if (t == y || t == h || y == h || t->preds.size() != 1 || t->succs.size() != 2 || y->preds.size() != 2) continue;
        Inst* tbr = t->terminator();
        if (!tbr || tbr->op != Op::CondBr || !mask_compare(tbr->ops[0]) || tbr->ops[0]->block != t) continue;
        usize ty = t->succs[0] == y ? 0 : t->succs[1] == y ? 1 : SIZE_MAX;
        if (ty == SIZE_MAX) continue;
        Block* z = t->succs[1 - ty];
        Block* j = empty_to(y);
        if (!j || z == y || z->preds.size() != 1 || empty_to(z) != j || j == h || j->preds.size() != 2) continue;
        if (t->insts.size() > 16) continue;
        bool ok = true;
        for (Inst* i : t->insts)
            if (i != tbr && (i->op == Op::Phi || (has_side_effects(i->op) && i->op != Op::Load))) ok = false;
        usize iy = pred_index(j, y), iz = pred_index(j, z);
        if (!ok || iy == SIZE_MAX || iz == SIZE_MAX) continue;
        vc = ValueChain{};
        for (Inst* phi : j->phis()) {
            Inst* vy = phi->ops[iy];
            Inst* vz = phi->ops[iz];
            if (phi->ty != Ty::I32 || vy->op != Op::Const || vz->op != Op::Const) {
                ok = false;
                break;
            }
            vc.phis.push_back(phi);
        }
        if (!ok || vc.phis.empty()) continue;
        vc.h = h, vc.t = t, vc.y = y, vc.z = z, vc.j = j, vc.tbr = tbr, vc.hy = 1 - k, vc.iy = iy, vc.iz = iz;
        IRBuilder ib(f);
        Inst* c2 = tbr->ops[0];
        if (c2->ops[0]->ty == Ty::I64 && vc.phis.size() == 1 && j->insts.size() > 1) {
            Inst* p = vc.phis[0];
            Inst* e = j->insts[1];
            if (uses_in(f, p) != 1 || j->insts[0] != p || (e->op != Op::ZExt && e->op != Op::SExt) || e->ops[0] != p || e->ty != Ty::I64) continue;
            auto k64 = [&](Inst* c) {
                Inst* r = ib.entry_const(Ty::I64, e->op == Op::ZExt ? i64(u32(c->imm))
                                                                    : i64(i32(c->imm)));
                vc.wide_consts.push_back(r);
                return r;
            };
            Inst* vy = k64(p->ops[iy]);
            Inst* vz = k64(p->ops[iz]);
            Inst* sel = ib.before(tbr).select(c2, ty ? vz : vy, ty ? vy : vz);
            vc.sels.push_back(sel);
            vc.wide = e, vc.wide_phi = p, vc.wide_op = e->op;
            e->op = Op::Phi;
            set_operands(e, p->ops);
            set_operand(e, iy, vy);
            set_operand(e, iz, sel);
            j->erase_at(0);
            vc.phis.clear();
        }
        for (Inst* phi : vc.phis) {
            Inst* vy = phi->ops[iy];
            Inst* vz = phi->ops[iz];
            Inst* sel = ib.before(tbr).select(tbr->ops[0], ty ? vz : vy, ty ? vy : vz);
            vc.zops.push_back(vz);
            vc.sels.push_back(sel);
            set_operand(phi, iz, sel);
        }
        vc.ypreds = y->preds.list();
        vc.tsuccs = t->succs.list();
        vc.tops = tbr->ops;
        h->succs.set(vc.hy, j);
        tbr->op = Op::Br;
        truncate_operands(tbr, 0);
        t->succs = BlockList{j};
        j->preds.set(iy, h);
        j->preds.set(iz, t);
        y->preds = BlockList{};
        y->succs = BlockList{};
        z->preds = BlockList{};
        z->succs = BlockList{};
        return true;
    }
    return false;
}

static void rechain_value_test(Function& f, ValueChain& vc) {
    for (usize k = 0; k < vc.phis.size(); ++k) set_operand(vc.phis[k], vc.iz, vc.zops[k]);
    vc.t->erase_if([&](Inst* i) { return contains(vc.sels, i); });
    if (vc.wide) {
        vc.wide->op = vc.wide_op;
        set_operands(vc.wide, {vc.wide_phi});
        vc.j->insert_at(0, vc.wide_phi);
        Block* entry = f.blocks[0];
        entry->erase_if([&](Inst* i) {
            return contains(vc.wide_consts, i);
        });
    }
    vc.h->succs.set(vc.hy, vc.y);
    vc.tbr->op = Op::CondBr;
    set_operands(vc.tbr, vc.tops);
    vc.t->succs = vc.tsuccs;
    vc.j->preds.set(vc.iy, vc.y);
    vc.j->preds.set(vc.iz, vc.z);
    vc.y->preds = vc.ypreds;
    vc.y->succs = BlockList{vc.j};
    vc.z->preds = BlockList{vc.t};
    vc.z->succs = BlockList{vc.j};
}

struct LoopRewriteUndo {
    Block *b = nullptr, *pre = nullptr;
    Vec<Inst*> insts, pre_insts;
    struct Operand {
        Inst* inst;
        usize k;
        Inst* old;
    };
    Vec<Operand> ops;
    Inst *br = nullptr, *old_cond = nullptr;
    void reset(Block* blk, Block* pre, Inst* t, Inst* cmp) {
        b = blk, this->pre = pre, insts = blk->insts, pre_insts = pre->insts, br = t, old_cond = cmp;
        ops.clear();
    }
};

struct SelfCounter {
    Inst *t, *cmp, *i, *i1;
    Block* pre;
    usize back, pre_idx;
    i64 step;
};
static bool self_counted_loop(Block* b, SelfCounter& sc) {
    CountedLoop c;
    if (!self_loop(b, c)) return false;
    Inst* t = b->terminator();
    Inst* cmp = t->ops[0];
    if (!is_compare(cmp->op) || cmp->block != b || cmp->ops[1]->block == b) return false;
    Inst* i1 = cmp->ops[0];
    if (i1->op != Op::Add || i1->ty != Ty::I32 || !i1->ops[1]->is_const()) return false;
    Inst* i = i1->ops[0];
    if (i->op != Op::Phi || i->block != b || i->ops[c.back_idx] != i1) return false;
    sc = {t, cmp, i, i1, c.pre, c.back_idx, c.pre_idx, i1->ops[1]->imm};
    return true;
}

static bool down_counted_loop(Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl) {
    if (sc.step != -1 || sc.cmp->op != Op::Ne || !sc.cmp->ops[1]->is_const() || sc.cmp->ops[1]->imm != 0) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *n = sc.i, *n1 = sc.i1;
    Block* pre = sc.pre;
    usize back = sc.back, pre_idx = sc.pre_idx;
    struct Ptr {
        Inst *p, *p1;
        i64 size;
    };
    Vec<Ptr> ptrs;
    usize mem = 0;
    for (Inst* i : b->insts) {
        if (i->op != Op::Phi || i == n) continue;
        Inst* p1 = i->ops[back];
        if (i->ty != Ty::I64 || p1->op != Op::Add || p1->block != b || p1->ops[0] != i || !p1->ops[1]->is_const())
            continue;
        i64 sz = p1->ops[1]->imm;
        if (sz != -1 && sz != -2 && sz != -4 && sz != -8) return false;
        ptrs.push_back({i, p1, -sz});
    }
    if (ptrs.empty()) return false;
    for (Block* x : f.blocks)
        for (Inst* i : x->insts)
            for (usize k = 0; k < i->ops.size(); ++k) {
                Inst* o = i->ops[k];
                if (o == n || o == n1 || o == cmp) {
                    if (!(x == b && (i == n || i == n1 || i == cmp || i == t))) return false;
                    continue;
                }
                for (const Ptr& q : ptrs)
                    if (o == q.p || o == q.p1) {
                        bool own = x == b && (i == q.p || i == q.p1);
                        bool access = x == b && k == 0 && (i->op == Op::Load || i->op == Op::Store)
                            && i64(ty_size(i->mem)) == q.size
                            && !(i->op == Op::Store && (i->ops[1] == q.p || i->ops[1] == q.p1));
                        if (!own && !access) return false;
                        mem += access;
                    }
            }
    if (!mem) return false;
    dl.reset(b, pre, t, cmp);
    auto pb = IRBuilder(f).before_terminator(pre);
    Inst* trip = pb.make(
        Op::Add, Ty::I64,
        {pb.make(Op::ZExt, Ty::I64, {pb.make(Op::Add, Ty::I32, {n->ops[pre_idx], pb.entry_const(Ty::I32, -1)})}),
         pb.entry_const(Ty::I64, 1)}
    );
    Vec<Inst*> keep;
    for (Inst* i : b->insts) {
        bool old = i == n || i == n1 || i == cmp;
        for (const Ptr& q : ptrs) old |= i == q.p || i == q.p1;
        if (!old) keep.push_back(i);
    }
    b->set_insts(keep);
    usize first = b->count_leading(Op::Phi);
    Inst* iv = IRBuilder(f).at_index(b, 0).make(Op::Phi, Ty::I64);
    ++first;
    auto bb = IRBuilder(f).at_index(b, first);
    Vec<Pair<i64, Inst*>> shifted;
    auto offset = [&](i64 sz) {
        for (auto [z, sh] : shifted)
            if (z == sz) return sh;
        int lg = sz == 1 ? 0 : sz == 2 ? 1 : sz == 4 ? 2 : 3;
        Inst* sh = lg ? bb.make(Op::Shl, Ty::I64, {iv, bb.entry_const(Ty::I64, lg)}) : iv;
        shifted.push_back({sz, sh});
        return sh;
    };
    for (const Ptr& q : ptrs) {
        Inst* p0 = q.p->ops[pre_idx];
        Inst* pm = pb.make(Op::Add, Ty::I64, {p0, pb.entry_const(Ty::I64, -q.size)});
        Inst* a0 = nullptr;
        Inst* a1 = nullptr;
        Vec<Inst*> accesses;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && (i->ops[0] == q.p || i->ops[0] == q.p1))
                accesses.push_back(i);
        for (Inst* i : accesses) {
            Inst*& a = i->ops[0] == q.p ? a0 : a1;
            if (!a) a = bb.make(Op::Sub, Ty::I64, {i->ops[0] == q.p ? p0 : pm, offset(q.size)});
            dl.ops.push_back({i, 0, i->ops[0]});
            set_operand(i, 0, a);
        }
    }
    Inst* i1 = IRBuilder(f).before_terminator(b).make(Op::Add, Ty::I64, {iv, IRBuilder(f).entry_const(Ty::I64, 1)});
    Inst* c = IRBuilder(f).before_terminator(b).make(Op::Slt, Ty::I32, {i1, trip});
    set_operands(iv, back == 0 ? OpList{i1, IRBuilder(f).entry_const(Ty::I64, 0)} : OpList{IRBuilder(f).entry_const(Ty::I64, 0), i1});
    set_operand(t, 0, c);
    return true;
}

static void undo_loop_rewrite(const LoopRewriteUndo& dl) {
    dl.b->set_insts(dl.insts);
    dl.pre->set_insts(dl.pre_insts);
    for (const LoopRewriteUndo::Operand& o : dl.ops) set_operand(o.inst, o.k, o.old);
    set_operand(dl.br, 0, dl.old_cond);
}

static bool capped_short(const Inst* n, const Inst* s0, bool sgn) {
    if (!s0->is_const()) return false;
    auto low = [&](const Inst* k) {
        return k->is_const() && (sgn ? k->imm - s0->imm : i64{u32(k->imm)} - u32(s0->imm)) < 32;
    };
    if (n->op != Op::Select) return low(n);
    const Inst* g = n->ops[0];
    Op lt = sgn ? Op::Slt : Op::Ult, le = sgn ? Op::Sle : Op::Ule, gt = sgn ? Op::Sgt : Op::Ugt, ge = sgn ? Op::Sge : Op::Uge;
    bool min = g->ops.size() == 2
        && (((g->op == lt || g->op == le) && g->ops[0] == n->ops[1] && g->ops[1] == n->ops[2])
            || ((g->op == gt || g->op == ge) && g->ops[0] == n->ops[2] && g->ops[1] == n->ops[1]));
    return min && (low(n->ops[1]) || low(n->ops[2]));
}

static bool widen_constant_counter(
    Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl
) {
    if (sc.step != 1 || (sc.cmp->op != Op::Ult && sc.cmp->op != Op::Slt)) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *i = sc.i, *i1 = sc.i1;
    usize back = sc.back;
    Inst* s0 = i->ops[sc.pre_idx];
    bool var = !cmp->ops[1]->is_const();
    if (var && (cmp->op != Op::Ult || !s0->is_const() || s0->imm < 0 || s0->imm >= 0xFFFFFFFFLL || capped_short(cmp->ops[1], s0, false)))
        return false;
    i64 n = var ? 0 : cmp->ops[1]->imm;
    if (!var && (!s0->is_const() || s0->imm < 0 || s0->imm >= n || n >= (i64{1} << 31) || n - s0->imm < 32))
        return false;
    Vec<Inst*> exts, vals;
    for (Block* x : f.blocks)
        for (Inst* u : x->insts)
            for (Inst* o : u->ops) {
                if (o == i1 && !(x == b && (u == cmp || u == i))) return false;
                if (o != i || u == i1) continue;
                if (x != b) return false;
                if ((u->op != Op::ZExt && (u->op != Op::SExt || var)) || u->ty != Ty::I64) vals.push_back(u);
                else exts.push_back(u);
            }
    if (exts.empty()) return false;
    for (Block* x : f.blocks)
        for (Inst* u : x->insts)
            for (Inst* o : u->ops)
                if ((o == cmp && u != t) || (x != b && contains(exts, o)))
                    return false;
    dl.reset(b, sc.pre, t, cmp);
    Vec<Inst*> keep;
    for (Inst* x : b->insts)
        if (x != i && x != i1 && x != cmp && !contains(exts, x)) keep.push_back(x);
    b->set_insts(keep);
    IRBuilder ib(f);
    Inst* j = ib.at_index(b, 0).make(Op::Phi, Ty::I64);
    Inst* j1 = ib.before_terminator(b).make(Op::Add, Ty::I64, {j, ib.entry_const(Ty::I64, 1)});
    Inst* bound = var ? ib.before_terminator(sc.pre).make(Op::ZExt, Ty::I64, {cmp->ops[1]}) : ib.entry_const(Ty::I64, n);
    Inst* c = ib.before_terminator(b).make(Op::Slt, Ty::I32, {j1, bound});
    set_operands(j, back == 0 ? OpList{j1, ib.entry_const(Ty::I64, s0->imm)} : OpList{ib.entry_const(Ty::I64, s0->imm), j1});
    for (Inst* u : b->insts)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (contains(exts, u->ops[k])) {
                dl.ops.push_back({u, k, u->ops[k]});
                set_operand(u, k, j);
            }
    Inst* tr = vals.empty() ? nullptr : ib.at_index(b, b->count_leading(Op::Phi)).make(Op::Trunc, Ty::I32, {j});
    for (Inst* u : vals)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (u->ops[k] == i) dl.ops.push_back({u, k, i}), set_operand(u, k, tr);
    set_operand(t, 0, c);
    return true;
}

static bool index_counted_loop(
    Function& f, Block* b, const SelfCounter& sc, LoopRewriteUndo& dl, UseTable& ut
) {
    if (sc.step != 1 || (sc.cmp->op != Op::Ult && sc.cmp->op != Op::Slt)) return false;
    Inst *t = sc.t, *cmp = sc.cmp, *i = sc.i, *i1 = sc.i1;
    Inst *s0 = i->ops[sc.pre_idx], *n = cmp->ops[1];
    bool sgn = cmp->op == Op::Slt;
    if (n->ty != Ty::I32 || (sgn && !i1->nsw)) return false;
    if (!sgn && !entry_decides(sc.pre, false, [&](const Inst* g, bool taken) {
            return taken && g->op == Op::Ult && g->ops[0] == s0 && g->ops[1] == n ? 1 : -1;
        }))
        return false;
    if (capped_short(n, s0, sgn)) return false;
    if (ut.uses(f, i1) != 2 || ut.outside(f, i1) || ut.uses(f, cmp) != 1 || ut.outside(f, i)) return false;
    bool valued = ut.uses(f, i) >= 2;
    if (!valued) return false;
    dl.reset(b, sc.pre, t, cmp);
    b->erase_inst(cmp);
    IRBuilder ib(f);
    Inst* j = ib.at_index(b, 0).make(Op::Phi, Ty::I64);
    Inst* j1 = ib.before_terminator(b).make(Op::Add, Ty::I64, {j, ib.entry_const(Ty::I64, 1)});
    Op ext = sgn ? Op::SExt : Op::ZExt;
    IRBuilder pb = ib.before_terminator(sc.pre);
    bool own = s0->is_const();
    Inst* bound = pb.make(ext, Ty::I64, {n});
    if (!own) bound = pb.make(Op::Sub, Ty::I64, {bound, pb.make(ext, Ty::I64, {s0})});
    Inst* c = ib.before_terminator(b).make(Op::Slt, Ty::I32, {j1, bound});
    Inst* j0 = ib.entry_const(Ty::I64, own ? (sgn ? s0->imm : i64(u32(s0->imm))) : 0);
    set_operands(j, sc.back == 0 ? OpList{j1, j0} : OpList{j0, j1});
    set_operand(t, 0, c);
    if (!own) return true;
    auto is_ext = [&](const Inst* x) { return x->op == ext && x->ty == Ty::I64 && x->ops[0] == i; };
    Vec<Inst*> live;
    if (any_of(b->insts, is_ext))
        for (Block* x : f.blocks)
            for (Inst* u : x->insts)
                for (usize k = 0; k < u->ops.size(); ++k)
                    if (is_ext(u->ops[k])) {
                        if (x != b) live.push_back(u->ops[k]);
                        else dl.ops.push_back({u, k, u->ops[k]}), set_operand(u, k, j);
                    }
    Vec<Inst*> keep;
    for (Inst* x : b->insts)
        if (x != i && x != i1 && (!is_ext(x) || contains(live, x))) keep.push_back(x);
    b->set_insts(keep);
    Inst* tr = nullptr;
    for (Inst* u : keep)
        for (usize k = 0; k < u->ops.size(); ++k)
            if (u->ops[k] == i) {
                if (!tr) tr = ib.at_index(b, b->count_leading(Op::Phi)).make(Op::Trunc, Ty::I32, {j});
                dl.ops.push_back({u, k, i}), set_operand(u, k, tr);
            }
    return true;
}

#if defined(FTL_ARCH_A64)
#include "arch/a64/vectorize_bytes.h"
#endif

class SadVectorizer {
   public:
    SadVectorizer(Function& f, bool wide) : f_(f), wide_(wide) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) { return run_block(b); });
    }
    bool run_block(Block* b) {
        CountedLoop c;
        if (!match(b, c)) return false;
        if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "sum of absolute differences");
        return transform(c), true;
    }

   private:
    Function& f_;
    IRBuilder ib_{f_};
    i64 vb_ = 16;
    Inst *r_ = nullptr, *r1_ = nullptr, *xa_ = nullptr, *xb_ = nullptr, *m_ = nullptr, *m1_ = nullptr;
    Inst* rn_ = nullptr;
    Inst* tr_ = nullptr;
    bool wide_, max_ = false;
    Ty vt_ = Ty::V128;

    static Pair<Inst*, Inst*> base_of(Inst* a, const CountedLoop& c) {
        if (Inst* x = walk_offset(a, c.iv, c.body)) return {x, nullptr};
        for (usize s = 0; s < 2 && a->op == Op::Add; ++s)
            if (Inst* t = a->ops[1 - s]; a->ops[s]->block != c.body && t->block == c.body)
                if (Inst* r = walk_offset(t, c.iv, c.body)) return {a->ops[s], r};
        return {};
    }
    bool byte_at(const Inst* x, const CountedLoop& c) const {
        if (x->op != Op::Load || x->mem != Ty::I8 || x->mem_signed || x->ty != Ty::I32 || x->block != c.body) return false;
        return x->ops[0]->block == c.body && base_of(x->ops[0], c).first;
    }

    bool match(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c) || (c.cmp->op != Op::Slt && c.cmp->op != Op::Ult) || c.next->ty != Ty::I64
            || c.step != 1 || c.bound->ty != Ty::I64 || tiny_trip(c.start, c.bound))
            return false;
        i64 n = c.start->is_const() && c.bound->is_const() ? c.bound->imm - c.start->imm : INT64_MAX;
        vb_ = n < 16 ? 8 : wide_ && n >= 32 ? 32 : 16;
        vt_ = vb_ == 32 ? Ty::V256 : Ty::V128;
        r_ = m_ = rn_ = nullptr;
        Inst* w = nullptr;
        for (Inst* i : b->insts) {
            if (i->op != Op::Phi || i == c.iv) continue;
            Inst* u = i->ops[c.back_idx];
            if ((i->ty != Ty::I32 && i->ty != Ty::I64) || u->block != b) return false;
            Inst* a = u;
            if ((u->op == Op::ZExt8 || u->op == Op::SExt8 || u->op == Op::ZExt16 || u->op == Op::SExt16) && u->ty == i->ty
                && u->ops[0]->op == Op::Add && u->ops[0]->ty == i->ty && u->ops[0]->block == b)
                a = u->ops[0];
            Inst* v = nullptr;
            if (a->op == Op::Add && !r_ && (a->ops[0] == i) != (a->ops[1] == i)) {
                r_ = i, r1_ = u, rn_ = a == u ? nullptr : a, v = a->ops[a->ops[0] == i ? 1 : 0];
            } else if (u->op == Op::Select && !m_ && (u->ops[1] == i) != (u->ops[2] == i)) {
                Inst* cm = u->ops[0];
                v = u->ops[u->ops[1] == i ? 2 : 1];
                if (cm->block != b || cm->ops.size() != 2 || !((cm->ops[0] == u->ops[1] && cm->ops[1] == u->ops[2])
                                                               || (cm->ops[0] == u->ops[2] && cm->ops[1] == u->ops[1])))
                    return false;
                int dir = cm->op == Op::Sgt || cm->op == Op::Sge || cm->op == Op::Ugt || cm->op == Op::Uge ? 1
                        : cm->op == Op::Slt || cm->op == Op::Sle || cm->op == Op::Ult || cm->op == Op::Ule ? -1
                                                                                                           : 0;
                if (!dir) return false;
                m_ = i, m1_ = u, max_ = (cm->ops[0] == u->ops[1]) == (dir > 0);
            } else {
                return false;
            }
            if (w && v != w) return false;
            w = v;
        }
        if (!w || (m_ && vb_ == 8)) return false;
        Inst* ext = nullptr;
        if (w->ty == Ty::I64 && w->op != Op::Select) {
            if ((w->op != Op::SExt && w->op != Op::ZExt) || w->block != b) return false;
            ext = w;
            w = w->ops[0];
        }
        Vec<const Inst*> ok = {c.iv, c.next, c.cmp, b->terminator(), r_, r1_, rn_, m_, m1_, m1_ ? m1_->ops[0] : nullptr, ext, w};
        auto address = [&](Inst* a) {
            ok.push_back(a);
            if (base_of(a, c).second) ok.push_back(a->ops[a->ops[0]->block == b ? 0 : 1]);
        };
        if (!m_ && byte_at(w, c)) {
            xa_ = w, xb_ = nullptr;
            address(w->ops[0]);
        } else {
            if (w->block != b || w->op != Op::Select) return false;
            Inst* d = w->ops[0]->ops.empty() ? nullptr : w->ops[0]->ops[0];
            ok.insert(ok.end(), {w->ops[0], d});
            if (!d || d->op != Op::Sub || d->ty != Ty::I32 || d->block != b || !is_abs(w, d, ok)) return false;
            xa_ = d->ops[0], xb_ = d->ops[1];
            if (!byte_at(xa_, c) || !byte_at(xb_, c)) return false;
            ok.insert(ok.end(), {xa_, xb_});
            address(xa_->ops[0]), address(xb_->ops[0]);
        }
        tr_ = nullptr;
        for (Inst* i : b->insts)
            if (!contains(ok, i)) {
                if (tr_ || i->op != Op::Trunc || (i->ops[0] != r1_ && i->ops[0] != m1_)) return false;
                tr_ = i;
            }
        bool guarded = c.exit->preds.size() != 1;
        for (Block* x : f_.blocks)
            for (Inst* i : x->insts)
                for (Inst* o : i->ops)
                    if (x != b && o->block == b) {
                        bool sum = o == r1_ || o == m1_ || o == tr_;
                        if (!sum || (guarded && !(x == c.exit && i->op == Op::Phi))) return false;
                    }
        return true;
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        Inst* trip = gb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        Inst* ok = guard_trip_wrap(
            f_, g, gb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, vb_)}), c.bound, c.start
        );
        if (c.cmp->op == Op::Ult) ok = and_nonnegative(f_, g, ok, c);
        gb.end(ok, v, b);
        auto splat = [&](i64 k) {
            Inst* z = gb.make(Op::Splat, vt_, {ib_.entry_const(Ty::I64, k)});
            z->mem = Ty::I64;
            return z;
        };
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        Inst* acc = r_ ? ib_.at_end(v).make(Op::Phi, vt_) : nullptr;
        Inst* macc = m_ ? ib_.at_end(v).make(Op::Phi, vt_) : nullptr;
        v->preds = {g, v};
        auto load = [&](Inst* x) {
            auto [base, row] = base_of(x->ops[0], c);
            Inst* a = vb.make(Op::Add, Ty::I64, {row ? gb.make(Op::Add, Ty::I64, {base, row}) : base, jv});
            if (vb_ != 8) return vb.load(vt_, vt_, a);
            Inst* l = vb.make(Op::Splat, vt_, {vb.load(Ty::I64, Ty::I64, a)});
            l->mem = Ty::I64, l->imm = splat_low_zero;
            return l;
        };
        i64 wide = vt_ == Ty::V256 ? vop_l256 | vop_d256 | vop_x256 | vop_y256 : 0;
        auto vop = [&](IRBuilder& at, Ty t, InitList<Inst*> ops, i64 enc) {
            Inst* h = at.make(Op::VOp, t, ops);
            h->imm = enc;
            return h;
        };
        Inst* la = load(xa_);
        Inst* lb = xb_ ? load(xb_) : splat(0);
        Vec<Inst*> outs, folded;
        Inst *acc1 = nullptr, *macc1 = nullptr;
        if (r_) {
            acc->mem = Ty::I64;
            Inst* sad = vb.make(Op::VSad, vt_, {la, lb});
            sad->mem = Ty::I8;
            acc1 = vb_ == 8 ? sad : vb.make(Op::Add, vt_, {acc, sad});
            if (vb_ != 8) acc1->mem = Ty::I64;
            set_operands(acc, {splat(0), acc1});
        }
        if (m_) {
            macc->mem = Ty::I8;
            Inst* ad = vop(vb, vt_, {vop(vb, vt_, {la, lb}, 0xD8 | wide), vop(vb, vt_, {lb, la}, 0xD8 | wide)}, 0xEB | wide);
            macc1 = vop(vb, vt_, {macc, ad}, (max_ ? 0xDE : 0xDA) | wide);
            set_operands(macc, {splat(max_ ? 0 : -1), macc1});
        }
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, vb_, c.bound, vb_ - 1);
        if (vb_ == 8) set_operand(v->terminator(), 0, ib_.entry_const(Ty::I32, 0));
        if (r_) {
            Inst* sum = vb_ == 8 ? mb.make(Op::VToInt, Ty::I64, {acc1}) : sum_i64_lanes(f_, m, acc1);
            if (vb_ == 8) sum->imm = i64(VToIntKind::Low64);
            if (r_->ty == Ty::I32) sum = mb.make(Op::Trunc, Ty::I32, {sum});
            Inst* r = mb.make(Op::Add, r_->ty, {r_->ops[c.pre_idx], sum});
            outs.push_back(r1_), folded.push_back(rn_ ? mb.make(r1_->op, r_->ty, {r}) : r);
        }
        if (m_) {
            Inst* h = macc1;
            i64 op = max_ ? 0xDE : 0xDA;
            if (vt_ == Ty::V256)
                h = vop(mb, Ty::V128, {vop(mb, Ty::V128, {h}, x86_vop_low128), vop(mb, Ty::V128, {h}, x86_vop_high128)}, op);
            for (i64 sh : {8, 4, 2, 1})
                h = vop(mb, Ty::V128, {h, vop(mb, Ty::V128, {h}, 0x73 | vop_ext_form | 3 << vop_ext_shift | vop_has_imm | sh << vop_imm_shift)}, op);
            Inst* e = mb.make(Op::VToInt, Ty::I32, {h});
            e->imm = i64(VToIntKind::Low32);
            e = mb.make(Op::And, Ty::I32, {e, ib_.entry_const(Ty::I32, 255)});
            if (m_->ty == Ty::I64) e = mb.make(Op::ZExt, Ty::I64, {e});
            Inst* m0 = m_->ops[c.pre_idx];
            auto as = [&](Inst* x) { return x == m_ ? m0 : e; };
            Inst* cm = m1_->ops[0];
            Inst* pick = mb.make(cm->op, Ty::I32, {as(cm->ops[0]), as(cm->ops[1])});
            outs.push_back(m1_), folded.push_back(mb.make(Op::Select, m_->ty, {pick, as(m1_->ops[1]), as(m1_->ops[2])}));
        }
        Vec<Inst*> phis_in = folded;
        if (tr_) {
            usize k = tr_->ops[0] == r1_ ? 0 : outs.size() - 1;
            outs.push_back(tr_), folded.push_back(mb.make(Op::Trunc, tr_->ty, {folded[k]}));
        }
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        if (r_) add_operand(r_, phis_in[0]);
        if (m_) add_operand(m_, phis_in.back());
        join_exit(f_, c, m, outs, folded);
    }
};

class SearchVectorizer {
   public:
    SearchVectorizer(Function& f, bool wide) : f_(f), vb_(wide ? 32 : 16), vt_(wide ? Ty::V256 : Ty::V128) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            if (!match(b)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "search");
            return transform(), true;
        });
    }

   private:
    Function& f_;
    IRBuilder ib_{f_};
    i64 vb_;
    Block *h_ = nullptr, *latch_ = nullptr, *pre_ = nullptr;
    Inst *iv_ = nullptr, *base_ = nullptr, *load_ = nullptr, *key_ = nullptr, *bound_ = nullptr;
    usize pre_idx_ = 0;
    int shift_ = 0;
    Ty vt_;
    bool stop_eq_ = false;
    static constexpr int min_shift = 1;
    static constexpr i64 prologue_bytes = 64;
    static constexpr i64 max_elements = i64{1} << 56;
    Inst *lcmp_ = nullptr;
    Block* exit_ = nullptr;

    int address(Inst* a, Inst* v, Block* body, Inst** base) const {
        if (a->op != Op::Add || a->ty != Ty::I64) return -1;
        for (int k = 0; k < 2; ++k) {
            Inst* x = a->ops[1 - k];
            if (a->ops[k]->block == body) continue;
            if (x == v) return *base = a->ops[k], 0;
            if (x->op == Op::Shl && x->ops[0] == v && x->ops[1]->is_const() && x->ops[1]->imm >= 1 && x->ops[1]->imm <= 2)
                return *base = a->ops[k], int(x->ops[1]->imm);
        }
        return -1;
    }

    bool key_compare(Inst* c, bool* true_is_eq) {
        if ((c->op != Op::Eq && c->op != Op::Ne) || c->ops[0] != load_) return false;
        Inst* k = c->ops[1];
        if (k->block == h_ || (latch_ && k->block == latch_) || k->ty != Ty::I32) return false;
        if (shift_ < 2) {
            if (!k->is_const()) return false;
            i64 lo = load_->mem_signed ? -(i64{1} << (8 << shift_) >> 1) : 0;
            i64 hi = load_->mem_signed ? (i64{1} << (8 << shift_) >> 1) - 1 : (i64{1} << (8 << shift_)) - 1;
            if (k->imm < lo || k->imm > hi) return false;
        }
        key_ = k;
        *true_is_eq = c->op == Op::Eq;
        return true;
    }
    bool loaded(Inst* x, Inst* v, Block* body) {
        if (x->op != Op::Load || x->ty != Ty::I32 || (x->mem != Ty::I8 && x->mem != Ty::I16 && x->mem != Ty::I32))
            return false;
        int s = address(x->ops[0], v, body, &base_);
        if (s < 0 || s != shift_of(x->mem)) return false;
        shift_ = s;
        load_ = x;
        return true;
    }
    static int shift_of(Ty m) { return m == Ty::I8 ? 0 : m == Ty::I16 ? 1 : 2; }
    static bool only(Block* b, InitList<const Inst*> ok, const Inst* addr) {
        for (Inst* i : b->insts) {
            bool in = i == addr || (addr && i == addr->ops[0]) || (addr && i == addr->ops[1]);
            for (const Inst* o : ok) in |= i == o;
            if (!in) return false;
        }
        return true;
    }

    bool match(Block* b) {
        latch_ = nullptr;
        if (b->preds.size() != 2) return false;
        Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || b->succs.size() != 2) return false;
        if (b->preds[0] == b || b->preds[1] == b) return false;
        Block* l = nullptr;
        for (usize k = 0; k < 2; ++k)
            if (b->preds[k]->preds.size() == 1 && b->preds[k]->preds[0] == b) l = b->preds[k], pre_idx_ = 1 - k;
        if (!l || l->succs.size() != 2 || l->succs[0] != b) return false;
        pre_ = b->preds[pre_idx_];
        if (pre_ == b || pre_ == l || pre_->succs.size() != 1) return false;
        if (b->succs[0] != l && b->succs[1] != l) return false;
        Inst* i = nullptr;
        for (Inst* x : b->insts)
            if (x->op == Op::Phi) {
                if (i) return false;
                i = x;
            }
        if (!i || i->ty != Ty::I64) return false;
        usize li = pred_index(b, l);
        Inst* i1 = i->ops[li];
        Inst* lt = l->terminator();
        if (!lt || lt->op != Op::CondBr || i1->op != Op::Add || i1->block != l || i1->ops[0] != i
            || !i1->ops[1]->is_const(1))
            return false;
        Inst* lc = lt->ops[0];
        if ((lc->op != Op::Slt && lc->op != Op::Ult) || lc->block != l || lc->ops[0] != i1 || lc->ops[1]->block == l || lc->ops[1]->block == b
            || lc->ops[1]->ty != Ty::I64)
            return false;
        if (l->insts.size() != 3) return false;
        latch_ = l;
        lcmp_ = lc;
        exit_ = l->succs[1];
        if (exit_ == b || exit_ == l) return false;
        Inst* c = t->ops[0];
        if (c->block != b) return false;
        h_ = b;
        if (!loaded(c->ops[0], i, b) || shift_ < min_shift) return false;
        bool eq;
        if (!key_compare(c, &eq)) return false;
        bool to_latch_true = b->succs[0] == l;
        stop_eq_ = to_latch_true ? !eq : eq;
        iv_ = i;
        bound_ = lc->ops[1];
        auto low = find_if(b->insts, [&](const Inst* x) { return x->op == Op::Trunc && x->ops[0] == i; });
        return only(b, {i, load_, c, t, low != b->insts.end() ? *low : i}, load_->ops[0]);
    }

    void transform() {
        Block* g = f_.new_block();
        Block* v = f_.new_block();
        Block* fnd = f_.new_block();
        Block* nx = f_.new_block();
        Block* none = f_.new_block();
        const i64 es = i64{1} << shift_;
        auto c64 = [&](i64 x) { return ib_.entry_const(Ty::I64, x); };
        auto c32 = [&](i64 x) { return ib_.entry_const(Ty::I32, x); };
        Inst* S = iv_->ops[pre_idx_];
        auto pb = ib_.before_terminator(pre_);
        i64 P = prologue_bytes / es;
        Inst* room = pb.make(Op::Slt, Ty::I32, {pb.make(Op::Add, Ty::I64, {S, c64(P + vb_ / es - 1)}), bound_});
        if (lcmp_->op == Op::Ult) room = pb.make(Op::And, Ty::I32, {room, pb.make(Op::Ult, Ty::I32, {S, c64(max_elements)})});
        Inst* stop_at = pb.make(Op::Select, Ty::I64, {room, pb.make(Op::Add, Ty::I64, {S, c64(P)}), bound_});
        usize top = 0;
        Inst* limit = ib_.at(h_, top).make(Op::Phi, Ty::I64);
        set_operands(limit, {limit, limit});
        set_operand(limit, pre_idx_, stop_at);
        set_operand(lcmp_, 1, limit);
        auto enter = [&](Block* from, Inst* at) {
            h_->preds.push_back(from);
            add_operand(iv_, at);
            add_operand(limit, bound_);
        };
        Block* l2 = f_.new_block();
        Block* l3 = f_.new_block();
        latch_->succs.replace(exit_, l2);
        exit_->preds.replace(latch_, l2);
        l2->preds = {latch_};
        IRBuilder lb(f_, l2);
        S = lcmp_->ops[0];
        lb.end(lb.make(lcmp_->op, Ty::I32, {S, bound_}), l3, exit_);
        l3->preds = {l2};
        IRBuilder cb(f_, l3);
        Inst* rest = cb.make(Op::Sub, Ty::I64, {cb.make(Op::Sub, Ty::I64, {bound_, S}), c64(vb_ / es)});
        Inst* ok = cb.make(Op::Ult, Ty::I32, {rest, c64(max_elements)});
        Inst* aligned = cb.make(Op::Eq, Ty::I32, {cb.make(Op::And, Ty::I64, {base_, c64(es - 1)}), c64(0)});
        cb.end(cb.make(Op::And, Ty::I32, {ok, aligned}), g, h_);
        enter(l3, S);
        g->preds = {l3};
        auto gb = ib_.before_terminator(g);
        Inst* a0 = gb.make(Op::Add, Ty::I64, {base_, shift_ ? gb.make(Op::Shl, Ty::I64, {S, c64(shift_)}) : S});
        Inst* end = gb.make(Op::Add, Ty::I64, {base_, shift_ ? gb.make(Op::Shl, Ty::I64, {bound_, c64(shift_)}) : bound_});
        Inst* last = gb.make(Op::Add, Ty::I64, {bound_, c64(-1)});
        Inst* blk0 = gb.make(Op::And, Ty::I64, {a0, c64(-vb_)});
        Inst* first = gb.make(
            Op::Shl, Ty::I32, {c32(-1), gb.make(Op::Trunc, Ty::I32, {gb.make(Op::And, Ty::I64, {a0, c64(vb_ - 1)})})}
        );
        i64 lane_bits = 8 << shift_;
        Inst* k32 = key_;
        if (shift_ < 2) {
            i64 m = (i64{1} << lane_bits) - 1;
            i64 rep = shift_ == 0 ? 0x01010101 : 0x00010001;
            k32 = c32((key_->imm & m) * rep);
        }
        Inst* ksplat = gb.make(Op::Splat, vt_, {k32});
        ksplat->mem = Ty::I32;
        gb.end(nullptr, v);
        auto vb = ib_.at_end(v);
        Inst* blk = vb.make(Op::Phi, Ty::I64);
        Inst* fm = vb.make(Op::Phi, Ty::I32);
        Inst* x = vb.load(vt_, vt_, blk);
        Ty lane = shift_ == 0 ? Ty::I8 : shift_ == 1 ? Ty::I16 : Ty::I32;
        Inst* eq = vb.make(Op::Eq, vt_, {x, ksplat});
        eq->mem = lane;
        Inst* bits = vb.make(Op::VToInt, Ty::I32, {eq});
        bits->imm = i64(VToIntKind::MoveMaskB);
        if (!stop_eq_) bits = vb.make(Op::Xor, Ty::I32, {bits, c32(vb_ == 32 ? -1 : 0xFFFF)});
        Inst* stop = vb.make(Op::And, Ty::I32, {bits, fm});
        Inst* blk1 = vb.make(Op::Add, Ty::I64, {blk, c64(vb_)});
        vb.end(vb.make(Op::Ne, Ty::I32, {stop, c32(0)}), fnd, nx);
        set_operands(blk, {blk0, blk1});
        set_operands(fm, {first, c32(-1)});
        v->preds = {g, nx};
        IRBuilder nb(f_, nx);
        nb.end(nb.make(Op::Ult, Ty::I32, {blk1, end}), v, none);
        nx->preds = {v};
        none->preds = {nx};
        IRBuilder(f_, none).end(nullptr, h_);
        IRBuilder fb(f_, fnd);
        fnd->preds = {v};
        Inst* hit = fb.make(Op::Add, Ty::I64, {blk, fb.make(Op::ZExt, Ty::I64, {fb.make(Op::Ctz, Ty::I32, {stop})})});
        Inst* e = fb.make(Op::Sub, Ty::I64, {hit, base_});
        if (shift_) e = fb.make(Op::Sar, Ty::I64, {e, c64(shift_)});
        e = fb.make(Op::Select, Ty::I64, {fb.make(Op::Slt, Ty::I32, {e, bound_}), e, last});
        fb.end(nullptr, h_);
        enter(fnd, e);
        enter(none, last);
    }
};

namespace {
class InterleaveVectorizer {
   public:
    explicit InterleaveVectorizer(Function& f) : f_(f) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            CountedLoop c;
            if (!match(b, c)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "interleaved groups");
            return transform(c), uses_.invalidate(), true;
        });
    }

   private:
    UseTable uses_;
    static constexpr i64 dwords = 8;
    Function& f_;
    IRBuilder ib_{f_};
    i64 s_ = 0, m_ = 0, d_ = 0;
    i64 w_ = 4, lanes_ = 8;
    static constexpr i64 vector_bytes = target_has_neon ? 16 : 32;
    struct Group {
        Inst* base;
        Inst* fields[4];
    };
    Vec<Group> more_;
    Vec<Pair<Inst*, Inst*>> again_;
    Inst *r_ = nullptr, *r1_ = nullptr, *base_ = nullptr, *store_ = nullptr, *gsbase_ = nullptr;
    i64 gsf_ = 0;
    Ty vt_ = Ty::V256;
    Ty lt_ = Ty::I32;
    bool f32_ = false;
    Ty lane_ty(const Inst* o) const { return f32_ && o->ty == Ty::F64 ? Ty::F32 : o->ty; }
    Op op_ = Op::Add;
    Inst* fields_[4] = {};
    Inst* outs_[4] = {};
    Vec<Inst*> leaves_;

    bool match(Block* b, CountedLoop& c) {
        if (!self_loop(b, c)) return false;
        Inst* t = b->terminator();
        c.cmp = t->ops[0];
        if (c.cmp->op != Op::Slt || c.cmp->block != b) return false;
        c.bound = c.cmp->ops[1];
        Inst* lhs = c.cmp->ops[0];
        if (c.bound->block == b || c.bound->ty != Ty::I64 || lhs->op != Op::Add || lhs->block != b
            || !lhs->ops[1]->is_const() || lhs->ops[0]->op != Op::Phi || lhs->ops[0]->block != b)
            return false;
        c.iv = lhs->ops[0];
        c.next = c.iv->ops[c.back_idx];
        if (c.iv->ty != Ty::I64 || c.next->op != Op::Add || c.next->ops[0] != c.iv || !c.next->ops[1]->is_const()
            || c.next->block != b)
            return false;
        c.step = c.next->ops[1]->imm;
        c.start = c.iv->ops[c.pre_idx];
        d_ = lhs->ops[1]->imm - c.step;
        if (c.step < 1 || c.step > 4 || d_ < 0 || d_ > 64) return false;
        r_ = nullptr;
        for (Inst* i : b->insts)
            if (i->op == Op::Phi && i != c.iv) {
                if (r_) return false;
                r_ = i;
            }
        r1_ = r_ ? r_->ops[c.back_idx] : nullptr;
        op_ = r1_ ? r1_->op : Op::Add;
        if (r_ && ((r_->ty != Ty::I32 && r_->ty != Ty::I64) || r1_->block != b || (op_ != Op::Add && op_ != Op::Xor && op_ != Op::Or && op_ != Op::And)))
            return false;
        usize n = usize(f_.next_id);
        auto uses = [&](const Inst* i) { return uses_.uses(f_, i); };
        auto outside = [&](const Inst* i) { return uses_.outside(f_, i); };
        Vec<u8> role(n, 0);
        role[c.iv->id] = role[c.next->id] = role[lhs->id] = role[c.cmp->id] = role[t->id] = 1;
        if (r_) role[r_->id] = 1;
        leaves_.clear();
        int self = 0;
        Vec<Inst*> work;
        if (r1_) work.push_back(r1_);
        while (!work.empty()) {
            Inst* x = take_back(work);
            if (x == r_) {
                ++self;
                continue;
            }
            if (x->op == op_ && x->block == b && (x == r1_ || (uses(x) == 1 && !outside(x)))) {
                role[x->id] = 2;
                for (Inst* o : x->ops) work.push_back(o);
                continue;
            }
            leaves_.push_back(x);
        }
        if (r_ && (self != 1 || leaves_.empty())) return false;
        store_ = gsbase_ = nullptr;
        gsf_ = 0;
        for (Inst*& x : outs_) x = nullptr;
        s_ = 0;
        base_ = nullptr;
        for (Inst*& x : fields_) x = nullptr;
        more_.clear(), again_.clear();
        auto scale = [&](Inst* sh) -> i64 {
            i64 f = 1;
            for (Inst* x = sh; x != c.iv; x = x->ops[0]) {
                if (x->block != b || x->ty != Ty::I64 || (x->op != Op::Shl && x->op != Op::Mul)
                    || !x->ops[1]->is_const() || x->ops[1]->imm < 0 || x->ops[1]->imm > 32 || f > 64)
                    return -1;
                f = x->op == Op::Shl ? f << x->ops[1]->imm : f * x->ops[1]->imm;
                role[x->id] = 1;
            }
            return f;
        };
        for (Inst* i : b->insts) {
            if (i->op == Op::Call) return false;
            auto contiguous = [&](const Inst* x) {
                const Inst* o = x->ops[1];
                return c.step == 1 && o->op == Op::Shl && o->ops[0] == c.iv && o->ops[1]->is_const()
                    && i64{1} << (o->ops[1]->imm & 31) == i64(ty_size(i->mem));
            };
            if (Inst* a = i->op == Op::Store ? i->ops[0] : nullptr; a && a->op == Op::Add && a->block == b
                && !contiguous(a)) {
                i64 k = 0;
                if (a->ops[1]->is_const()) k = a->ops[1]->imm, a = a->ops[0];
                Inst* sh = a->op == Op::Add && a->block == b ? a->ops[1] : nullptr;
                if (!sh || a->ops[0]->block == b || sh->block != b || k < 0 || k >= 32) return false;
                i64 f = scale(sh), sz = i64(ty_size(i->mem));
                if (f < 0 || k % sz || k / sz >= 4 || (gsbase_ && (gsbase_ != a->ops[0] || f != gsf_)) || outs_[k / sz])
                    return false;
                gsbase_ = a->ops[0], gsf_ = f;
                outs_[k / sz] = i;
                role[i->id] = role[a->id] = role[i->ops[0]->id] = 1;
                continue;
            }
            if (i->op == Op::Store) {
                Inst* a = i->ops[0];
                Inst* sh = a->op == Op::Add && a->block == b ? a->ops[1] : nullptr;
                if (store_ || c.step != 1 || (i->mem != Ty::I32 && i->mem != Ty::I64 && i->mem != Ty::F32 && i->mem != Ty::F64) || !sh || a->ops[0]->block == b
                    || sh->op != Op::Shl || sh->ops[0] != c.iv || !sh->ops[1]->is_const()
                    || sh->ops[1]->imm != (ty_size(i->mem) == 4 ? 2 : 3))
                    return false;
                store_ = i;
                role[i->id] = role[a->id] = role[sh->id] = 1;
                continue;
            }
            if (i->op != Op::Load) continue;
            bool narrow = i->ty == Ty::F64 && i->mem == Ty::F32;
            if ((i->ty != Ty::I32 && i->ty != Ty::I64 && i->ty != Ty::F64) || (i->mem != i->ty && !narrow)
                || (base_ && (narrow ? Ty::F32 : i->ty) != lt_))
                return false;
            lt_ = narrow ? Ty::F32 : i->ty, w_ = i64(ty_size(lt_)), f32_ = narrow;
            Inst* a = i->ops[0];
            i64 k = 0;
            if (a->op == Op::Add && a->ops[1]->is_const() && a->ops[0]->block == b) k = a->ops[1]->imm, a = a->ops[0];
            Inst* sh = a->op == Op::Add && a->ty == Ty::I64 && a->block == b ? a->ops[1] : nullptr;
            if (!sh || a->ops[0]->block == b || sh->block != b) return false;
            i64 f = scale(sh), m = f / w_;
            if (f < 0 || f % w_ || m < 1 || m > 4) return false;
            if ((base_ && ((base_ != a->ops[0] && !target_has_neon) || m != m_)) || k % w_ || k < 0 || k >= 4 * w_) return false;
            Inst** fields = fields_;
            if (base_ && base_ != a->ops[0]) {
                auto g = std::ranges::find(more_, a->ops[0], &Group::base);
                if (g == more_.end()) {
                    if (more_.size() == 2) return false;
                    more_.push_back({a->ops[0], {}}), g = more_.end() - 1;
                }
                fields = g->fields;
            } else {
                base_ = a->ops[0], m_ = m;
            }
            if (fields[k / w_] && !target_has_neon) return false;
            if (fields[k / w_]) again_.push_back({i, fields[k / w_]});
            else fields[k / w_] = i;
            role[i->id] = 3;
            role[a->id] = 1;
            if (i->ops[0] != a) role[i->ops[0]->id] = 1;
        }
        if (!base_) return false;
        s_ = m_ * c.step;
        if (s_ < 2 || s_ > 4 || (target_has_neon && s_ == 3)) return false;
        lanes_ = vector_bytes / w_;
        vt_ = !target_has_neon ? Ty::V256 : lt_ == Ty::F64 ? Ty::V2F64 : Ty::V128;
        for (i64 k = 0; k < 4; ++k) {
            if ((k < s_) != (fields_[k] != nullptr)) return false;
            for (const Group& g : more_)
                if ((k < s_) != (g.fields[k] != nullptr)) return false;
        }
        for (Inst* i : b->insts) {
            if (role[i->id] == 1 || role[i->id] == 3) {
                if (outside(i)) return false;
                continue;
            }
            if (role[i->id] == 2) {
                if (i != r1_ && outside(i)) return false;
                continue;
            }
            auto lane_or_inv = [&](Inst* o) {
                return lane_ty(o) == lt_ && (o->block != b ? !f32_ || is_float_exact(o) : role[o->id] == 3);
            };
            if (f32_ && i->op == Op::FRound32 && !outside(i) && i->ty == Ty::F64
                && (role[i->ops[0]->id] == 4 || (i->ops[0]->block == b && role[i->ops[0]->id] == 3))) {
                role[i->id] = 3;
                continue;
            }
            if (lane_ty(i) != lt_ || outside(i) || i->ops.size() != 2) return false;
            if ((lt_ == Ty::F64 || lt_ == Ty::F32) != (i->op == Op::FAdd || i->op == Op::FSub || i->op == Op::FMul || i->op == Op::FDiv))
                return false;
            switch (i->op) {
                case Op::FAdd: case Op::FSub: case Op::FMul: case Op::FDiv:
                    if (!lane_or_inv(i->ops[0]) || !lane_or_inv(i->ops[1])) return false;
                    if (f32_) {
                        if (uses(i) != 1) return false;
                        role[i->id] = 4;
                        continue;
                    }
                    break;
                case Op::Add: case Op::Sub: case Op::Mul:
                    if (target_has_neon && i->op == Op::Mul && lt_ == Ty::I64) return false;
                    [[fallthrough]];
                case Op::And: case Op::Or: case Op::Xor:
                    if (!lane_or_inv(i->ops[0]) || !lane_or_inv(i->ops[1])) return false;
                    break;
                case Op::Shl: case Op::Shr: case Op::Sar:
                    if (!lane_or_inv(i->ops[0]) || !i->ops[1]->is_const() || i->ops[1]->imm < 0
                        || i->ops[1]->imm >= 8 * w_ || (i->op == Op::Sar && lt_ == Ty::I64))
                        return false;
                    break;
                default: return false;
            }
            role[i->id] = 3;
        }
        for (Inst* x : leaves_)
            if (lane_ty(x) != lt_ || (x->block == b && role[x->id] != 3)) return false;
        if (gsbase_) {
            if (store_ || gsf_ != m_ * w_) return false;
            for (i64 k = 0; k < 4; ++k) {
                if ((k < s_) != (outs_[k] != nullptr)) return false;
                if (!outs_[k]) continue;
                Inst* x = outs_[k]->ops[1];
                if (outs_[k]->mem != lt_ || lane_ty(x) != lt_ || (x->block == b ? role[x->id] != 3 : f32_ && !is_float_exact(x)))
                    return false;
            }
        }
        if ((!r_ && !store_ && !gsbase_) || (r_ && (r_->ty != lt_ || lt_ == Ty::F64 || lt_ == Ty::F32))) return false;
        if (store_) {
            Inst* x = store_->ops[1];
            if (store_->mem != lt_ || lane_ty(x) != lt_ || (x->block == b ? role[x->id] != 3 : f32_ && !is_float_exact(x)))
                return false;
        }
        if (target_has_neon) {
            auto computes = [&](const Inst* i) { return role[i->id] == 3 && i->ops.size() == 2; };
            if ((s_ == 4 && (w_ == 8 || gsbase_)) || (w_ == 8 && gsbase_ && std::ranges::count_if(b->insts, computes) < 4)) return false;
        }
        if (r_ && c.exit->preds.size() != 1)
            for (Block* x : f_.blocks)
                for (Inst* i : x->insts)
                    for (Inst* o : i->ops)
                        if (x != b && (o == r1_ || o == r_) && !(x == c.exit && i->op == Op::Phi && o == r1_)) return false;
        return true;
    }

    Inst* vconst(Block* at, const i32 (&w)[dwords]) {
        u8 bytes[32];
        std::memcpy(bytes, w, 32);
        return local_vconst(f_, at, bytes, 32, Ty::V256, Ty::I32);
    }

    void transform(const CountedLoop& c) {
        Block* b = c.body;
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        enter_guard(c, g);
        Inst* nb = d_ ? gb.make(Op::Sub, Ty::I64, {c.bound, ib_.entry_const(Ty::I64, d_)}) : c.bound;
        Inst* trip = gb.make(Op::Sub, Ty::I64, {nb, c.start});
        Inst* ok = gb.make(Op::Sgt, Ty::I32, {trip, ib_.entry_const(Ty::I64, c.step * (lanes_ - 1))});
        if (d_) ok = gb.make(Op::And, Ty::I32, {ok, gb.make(Op::Slt, Ty::I32, {nb, c.bound})});
        ok = guard_trip_wrap(f_, g, ok, nb, c.start);
        Inst* sbase = store_ ? store_->ops[0]->ops[0] : nullptr;
        if (sbase) {
            ok = and_disjoint(f_, g, ok, base_, u32(w_ * m_), sbase, u32(w_), c);
            for (const Group& x : more_) ok = and_disjoint(f_, g, ok, x.base, u32(w_ * m_), sbase, u32(w_), c);
        }
        if (gsbase_) {
            CountedLoop cs = c;
            if (c.step > 1) cs.bound = gb.make(Op::Add, Ty::I64, {c.bound, ib_.entry_const(Ty::I64, c.step - 1)});
            ok = and_disjoint(f_, g, ok, base_, u32(gsf_), gsbase_, u32(gsf_), cs);
            for (const Group& x : more_) ok = and_disjoint(f_, g, ok, x.base, u32(gsf_), gsbase_, u32(gsf_), cs);
        }
        gb.end(ok, v, b);
        auto vop = [&](Block* at, InitList<Inst*> ops, i64 enc) {
            Inst* x = ib_.before_terminator(at).make(Op::VOp, vt_, ops);
            x->imm = enc;
            x->mem = lt_;
            return x;
        };
        auto vmake = [&](Block* at, Op op, InitList<Inst*> ops) {
            Inst* x = ib_.before_terminator(at).make(op, vt_, ops);
            x->mem = lt_;
            return x;
        };
        constexpr i64 y = vop_l256 | vop_d256 | vop_x256 | vop_y256 | vop_vex;
        constexpr i64 permd = 0x36 | 1 << vop_map_shift | y;
        auto blendd = [](i64 imm) { return 0x02 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
        const bool transpose = !target_has_neon && s_ == 4 && w_ == 8;
        const bool pair = !target_has_neon && s_ == 2 && w_ == 8;
        auto permute = [&](u32 opc, Inst* x, Inst* z) { return vop(v, {x, z}, neon_vop_misc(false, w_ == 8 ? 3 : 2, 16 + opc)); };
        auto rows = [&](u32 lo, u32 hi, Inst* (&x)[4]) {
            if (s_ == 4) {
                Inst* t[4] = {permute(lo, x[0], x[lo == 1 ? 1 : 2]), permute(hi, x[0], x[lo == 1 ? 1 : 2]), permute(lo, x[lo == 1 ? 2 : 1], x[3]), permute(hi, x[lo == 1 ? 2 : 1], x[3])};
                if (lo == 1) {
                    for (int k = 0; k < 4; ++k) x[k] = permute(k < 2 ? lo : hi, t[k & 1], t[2 + (k & 1)]);
                } else {
                    for (int k = 0; k < 4; ++k) x[k] = permute(k & 1 ? hi : lo, t[k >> 1], t[2 + (k >> 1)]);
                }
            } else {
                Inst* t = permute(lo, x[0], x[1]);
                x[1] = permute(hi, x[0], x[1]), x[0] = t;
            }
        };
        const i64 wd = w_ / 4;
        Inst* idx[4][4] = {};
        i64 msk[4][4] = {};
        for (i64 k = 0; k < s_ && !transpose && !pair && !target_has_neon; ++k)
            for (i64 q = 0; q < s_; ++q) {
                i32 w[dwords] = {};
                bool any = false;
                for (i64 l = 0; l < lanes_; ++l)
                    if (i64 e = s_ * l + k; e / lanes_ == q) {
                        for (i64 d = 0; d < wd; ++d)
                            w[l * wd + d] = i32(e % lanes_ * wd + d), msk[k][q] |= i64{1} << (l * wd + d);
                        any = true;
                    }
                if (any) idx[k][q] = vconst(g, w);
            }
        Inst* ident = r_ ? vmake(g, Op::Splat, {ib_.entry_const(lt_, op_ == Op::And ? -1 : 0)}) : nullptr;
        Inst* jv = ib_.at_end(v).make(Op::Phi, Ty::I64);
        Inst* acc = r_ ? ib_.at_end(v).make(Op::Phi, vt_) : nullptr;
        if (acc) acc->mem = lt_;
        v->preds = {g, v};
        const i64 f = m_ * w_;
        Inst* off = std::has_single_bit(u64(f))
            ? vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, std::countr_zero(u64(f)))})
            : vb.make(Op::Mul, Ty::I64, {jv, ib_.entry_const(Ty::I64, f)});
        Inst* at = vb.make(Op::Add, Ty::I64, {base_, off});
        Inst* in[4] = {};
        for (i64 q = 0; q < s_; ++q) {
            Inst* a = q ? vb.make(Op::Add, Ty::I64, {at, ib_.entry_const(Ty::I64, vector_bytes * q)}) : at;
            in[q] = vb.load(vt_, vt_, a);
        }
        usize n = usize(f_.next_id);
        Vec<Inst*> map(n, nullptr);
        Vec<Inst*> splats(n, nullptr);
        if (transpose) {
            constexpr i64 lo = 0x6C | y, hi = 0x6D | y;
            auto perm = [](i64 imm) { return 0x46 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
            Inst* t[4] = {vop(v, {in[0], in[1]}, lo), vop(v, {in[0], in[1]}, hi), vop(v, {in[2], in[3]}, lo),
                          vop(v, {in[2], in[3]}, hi)};
            for (i64 k = 0; k < 4; ++k)
                map[fields_[k]->id] = vop(v, {t[k & 1], t[2 + (k & 1)]}, perm(k < 2 ? 0x20 : 0x31));
        }
        if (pair) {
            map[fields_[0]->id] = vop(v, {in[0], in[1]}, 0x6C | y);
            map[fields_[1]->id] = vop(v, {in[0], in[1]}, 0x6D | y);
        }
        if (target_has_neon) {
            auto spread = [&](Inst* const* fields, Inst* (&x)[4]) {
                rows(1, 5, x);
                for (i64 k = 0; k < s_; ++k) map[fields[k]->id] = x[k];
            };
            spread(fields_, in);
            for (const Group& more : more_) {
                Inst* from = vb.make(Op::Add, Ty::I64, {more.base, off});
                Inst* x[4] = {};
                for (i64 q = 0; q < s_; ++q)
                    x[q] = vb.load(vt_, vt_, q ? vb.make(Op::Add, Ty::I64, {from, ib_.entry_const(Ty::I64, vector_bytes * q)}) : from);
                spread(more.fields, x);
            }
            for (auto [i, first] : again_) map[i->id] = map[first->id];
        }
        for (i64 k = 0; k < s_ && !transpose && !pair && !target_has_neon; ++k) {
            Inst* x = nullptr;
            for (i64 q = 0; q < s_; ++q) {
                if (!idx[k][q]) continue;
                Inst* p = vop(v, {idx[k][q], in[q]}, permd);
                x = x ? vop(v, {x, p}, blendd(msk[k][q])) : p;
            }
            map[fields_[k]->id] = x;
        }
        auto get = [&](Inst* o) -> Inst* {
            if (o->block == b) return map[o->id];
            if (usize(o->id) < n && splats[o->id]) return splats[o->id];
            Inst* e = o->is_const() ? ib_.entry_const(lt_, o->imm) : o;
            if (f32_)
                e = o->op == Op::FExt ? o->ops[0] : ib_.before_terminator(g).make(Op::FTrunc, Ty::F32, {o});
            Inst* sp = vmake(g, Op::Splat, {e});
            if (usize(o->id) < n) splats[o->id] = sp;
            return sp;
        };
        for (Inst* i : b->insts) {
            if (usize(i->id) >= n || map[i->id] || i->op == Op::Load || i->op == Op::Phi) continue;
            auto known = [&](Inst* o) { return o->block != b || map[o->id] != nullptr; };
            if (f32_ && i->op == Op::FRound32) {
                if (i->ops[0]->block == b) map[i->id] = map[i->ops[0]->id];
                continue;
            }
            if (lane_ty(i) != lt_ || i->ops.size() != 2 || i == c.cmp) continue;
            if (!known(i->ops[0])) continue;
            bool shift = i->op == Op::Shl || i->op == Op::Shr || i->op == Op::Sar;
            if (shift) {
                if (!i->ops[1]->is_const()) continue;
                map[i->id] = vmake(v, i->op, {get(i->ops[0]), ib_.entry_const(i->ops[1]->ty, i->ops[1]->imm)});
                continue;
            }
            if (!known(i->ops[1]) || i->ops[0] == r_ || i->ops[1] == r_) continue;
            bool tree = false;
            for (Inst* o : i->ops) tree |= o->block == b && !map[o->id];
            if (tree) continue;
            if (i->op == Op::Mul && lt_ == Ty::I64) {
                Inst *x = get(i->ops[0]), *z = get(i->ops[1]);
                Inst* k32 = ib_.entry_const(Ty::I64, 32);
                Inst* mid = nullptr;
                for (int k = 0; k < 2; ++k) {
                    Inst* o = i->ops[k];
                    if (o->is_const() && u64(o->imm) >> 32 == 0) continue;
                    Inst* hi = o->is_const() ? get(ib_.entry_const(Ty::I64, i64(u64(o->imm) >> 32)))
                                             : vmake(v, Op::Shr, {k ? z : x, k32});
                    Inst* t = k ? vop(v, {x, hi}, x86_vop_pmuldq(false)) : vop(v, {hi, z}, x86_vop_pmuldq(false));
                    mid = mid ? vmake(v, Op::Add, {mid, t}) : t;
                }
                Inst* lo = vop(v, {x, z}, x86_vop_pmuldq(false));
                map[i->id] = mid ? vmake(v, Op::Add, {lo, vmake(v, Op::Shl, {mid, k32})}) : lo;
                continue;
            }
            map[i->id] = i->op == Op::Mul ? vop(v, {get(i->ops[0]), get(i->ops[1])}, x86_vop_pmull(false, !target_has_neon))
                                          : vmake(v, i->op, {get(i->ops[0]), get(i->ops[1])});
        }
        if (store_) {
            Inst* a = vb.make(Op::Add, Ty::I64,
                              {sbase, vb.make(Op::Shl, Ty::I64, {jv, ib_.entry_const(Ty::I64, w_ == 8 ? 3 : 2)})});
            Inst* x = get(store_->ops[1]);
            if (pair)
                x = vop(v, {x}, 0x00 | 2 << vop_map_shift | vop_w | vop_vex | vop_unary | vop_has_imm | 0xD8 << vop_imm_shift
                                   | vop_l256 | vop_d256 | vop_x256);
            vb.store(vt_, a, x);
        }
        if (gsbase_ && target_has_neon) {
            Inst* x[4] = {};
            for (i64 k = 0; k < s_; ++k) x[k] = get(outs_[k]->ops[1]);
            rows(3, 7, x);
            Inst* to = vb.make(Op::Add, Ty::I64, {gsbase_, off});
            for (i64 q = 0; q < s_; ++q)
                vb.store(vt_, q ? vb.make(Op::Add, Ty::I64, {to, ib_.entry_const(Ty::I64, vector_bytes * q)}) : to, x[q]);
        } else if (gsbase_) {
            i64 sigma[4] = {-1, -1, -1, -1};
            bool swizzle = true;
            for (i64 k = 0; k < s_; ++k) {
                for (i64 t = 0; t < s_; ++t)
                    if (outs_[k]->ops[1] == fields_[t]) sigma[k] = t;
                swizzle &= sigma[k] >= 0;
            }
            const bool direct = swizzle || !(transpose || pair);
            Inst* fv[4] = {};
            for (i64 k = 0; k < s_; ++k) fv[k] = sigma[k] >= 0 && direct ? nullptr : get(outs_[k]->ops[1]);
            Inst* outv[4] = {};
            if (pair && !direct) {
                outv[0] = vop(v, {fv[0], fv[1]}, 0x6C | y);
                outv[1] = vop(v, {fv[0], fv[1]}, 0x6D | y);
            } else if (transpose && !direct) {
                constexpr i64 lo = 0x6C | y, hi = 0x6D | y;
                auto perm = [](i64 imm) { return 0x46 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | y; };
                Inst* t[4] = {vop(v, {fv[0], fv[1]}, lo), vop(v, {fv[0], fv[1]}, hi), vop(v, {fv[2], fv[3]}, lo),
                              vop(v, {fv[2], fv[3]}, hi)};
                for (i64 q = 0; q < 4; ++q) outv[q] = vop(v, {t[q & 1], t[2 + (q & 1)]}, perm(q < 2 ? 0x20 : 0x31));
            } else {
                for (i64 q = 0; q < s_; ++q)
                    for (i64 src = 0; src < 2 * s_; ++src) {
                        i32 w[dwords] = {};
                        i64 mk = 0;
                        bool moved = false;
                        for (i64 p = 0; p < lanes_; ++p) {
                            i64 e = lanes_ * q + p, k = e % s_, from = -1;
                            if (!fv[k]) {
                                if (i64 se = s_ * (e / s_) + sigma[k]; se / lanes_ == src) from = se % lanes_;
                            } else if (src == s_ + k)
                                from = e / s_;
                            if (from < 0) continue;
                            moved |= from != p;
                            for (i64 d = 0; d < wd; ++d)
                                w[p * wd + d] = i32(from * wd + d), mk |= i64{1} << (p * wd + d);
                        }
                        if (!mk) continue;
                        Inst* sv = src < s_ ? in[src] : fv[src - s_];
                        Inst* pv = moved ? vop(v, {vconst(g, w), sv}, permd) : sv;
                        outv[q] = outv[q] ? vop(v, {outv[q], pv}, blendd(mk)) : pv;
                    }
            }
            Inst* sat = vb.make(Op::Add, Ty::I64, {gsbase_, off});
            for (i64 q = 0; q < s_; ++q) {
                Inst* a = q ? vb.make(Op::Add, Ty::I64, {sat, ib_.entry_const(Ty::I64, 32 * q)}) : sat;
                vb.store(Ty::V256, a, outv[q]);
            }
        }
        Inst* sum = nullptr;
        for (Inst* x : leaves_) sum = sum ? vmake(v, op_, {sum, get(x)}) : get(x);
        Inst* acc1 = r_ ? vmake(v, op_, {acc, sum}) : nullptr;
        if (r_) set_operands(acc, {ident, acc1});
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv, c.step * lanes_, nb, c.step * (lanes_ - 1));
        auto half = [&](Inst* x, i64 enc) {
            Inst* h = mb.make(Op::VOp, Ty::V128, {x});
            h->imm = enc;
            return h;
        };
        auto op128 = [&](Inst* x, Inst* z) {
            Inst* r = mb.make(op_, Ty::V128, {x, z});
            r->mem = lt_;
            return r;
        };
        if (!r_) {
            continue_scalar(f_, c, g, m, jv2, Op::Slt, nb);
            join_exit(f_, c, m, {}, {});
            return;
        }
        Inst* h = target_has_neon ? acc1 : op128(half(acc1, x86_vop_low128), half(acc1, x86_vop_high128));
        for (i64 sh : {i64{0x4E}, i64{0xB1}})
            if (sh == 0x4E || lt_ == Ty::I32) h = op128(h, half(h, 0x70 | vop_unary | vop_has_imm | sh << vop_imm_shift));
        Inst* e = mb.make(Op::VToInt, lt_, {h});
        e->imm = i64(lt_ == Ty::I64 ? VToIntKind::Low64 : VToIntKind::Low32);
        Inst* folded = mb.make(op_, lt_, {r_->ops[c.pre_idx], e});
        continue_scalar(f_, c, g, m, jv2, Op::Slt, nb);
        add_operand(r_, folded);
        join_exit(f_, c, m, {r1_}, {folded});
    }
};
}

namespace {
class RecordVectorizer {
   public:
    explicit RecordVectorizer(Function& f) : f_(f) {}
    bool run() {
        return each_loop_block(f_, [&](Block* b) {
            CountedLoop c;
            if (!match(b, c)) return false;
            if (Facts::on) [[unlikely]] Facts::vectorized(f_, b, "records");
            return transform(c), uses_.invalidate(), true;
        });
    }

   private:
    struct Place {
        Vec<Pair<Inst*, i64>> terms;
        Inst* by = nullptr;
        i64 scale = 0, stride = 0, off = 0;
        bool like(const Place& o) const { return terms == o.terms && by == o.by && scale == o.scale && stride == o.stride; }
    };
    struct Access {
        Inst* i;
        Place at;
        usize pos;
    };
    struct Group {
        Place at;
        Inst* addr;
        i64 size = 0, end = 0;
        Vec<Pair<Inst*, i64>> in;
        Inst* out[4] = {};
        usize last_load = 0, first_store = ~usize{0};
        usize read[4] = {}, written[4] = {};
        bool stored() const { return out[0]; }
        bool fixed() const { return !at.by && !at.stride; }
        Inst *base = nullptr, *step = nullptr, *lo = nullptr, *hi = nullptr;
        i64 width() const { return ty_size(in.empty() ? out[0]->mem : in[0].first->mem); }
    };
    UseTable uses_;
    Function& f_;
    IRBuilder ib_{f_};
    Vec<Group> groups_;
    const Block* b_ = nullptr;

    bool place(Inst* x, i64 k, const CountedLoop& c, Place& p, int depth) const {
        if (x->is_const()) return p.off = i64(u64(p.off) + u64(x->imm) * u64(k)), true;
        if (x == c.iv) return p.stride += k, true;
        if (depth == 0 || x->ty != Ty::I64) return false;
        if (x->block != b_) {
            if (x->op == Op::Add && x->ops[1]->is_const()) return place(x->ops[1], k, c, p, 0) && place(x->ops[0], k, c, p, depth - 1);
            return p.terms.push_back({x, k}), true;
        }
        if (x->op == Op::Add) return place(x->ops[0], k, c, p, depth - 1) && place(x->ops[1], k, c, p, depth - 1);
        if (x->op == Op::Sub) return place(x->ops[0], k, c, p, depth - 1) && place(x->ops[1], -k, c, p, depth - 1);
        if (k > 1 << 20 || k < -(1 << 20) || (x->op != Op::Shl && x->op != Op::Mul)) return false;
        if (Inst* y = x->ops[1]; y->is_const())
            return y->imm >= 0 && y->imm <= (x->op == Op::Shl ? 20 : 1 << 20) && place(x->ops[0], x->op == Op::Shl ? k << y->imm : k * y->imm, c, p, depth - 1);
        if (x->op == Op::Shl || p.by) return false;
        int s = x->ops[1]->block == b_;
        Place q;
        if (x->ops[s ? 0 : 1]->block == b_ || !place(x->ops[s], 1, c, q, depth - 1) || !q.terms.empty() || q.by || !q.stride) return false;
        p.by = x->ops[s ? 0 : 1], p.scale = k * q.stride;
        if (q.off) p.terms.push_back({p.by, k * q.off});
        return true;
    }
    static void settle(Place& p) {
        std::ranges::sort(p.terms, [](const auto& a, const auto& b) { return a.first->id < b.first->id; });
        usize n = 0;
        for (auto t : p.terms) {
            if (n && p.terms[n - 1].first == t.first) p.terms[n - 1].second += t.second;
            else p.terms[n++] = t;
        }
        p.terms.resize(n);
    }
    static bool contiguous(const Group& g) { return !g.at.by && g.at.stride > 0 && g.end <= g.at.stride; }
    bool checked(usize k, usize s) const {
        const Group &a = groups_[k], &d = groups_[s];
        return k != s && d.stored() && !(a.stored() && k < s) && !a.at.like(d.at) && !distinct_objects(f_, a.addr, d.addr);
    }
    void bounds(Block* at_, Group& g, const CountedLoop& c) {
        if (g.lo) return;
        auto gb = ib_.before_terminator(at_);
        auto at = [&](Inst* j) { return gb.make(Op::Add, Ty::I64, {g.base, gb.make(Op::Mul, Ty::I64, {j, g.step})}); };
        g.lo = at(c.start), g.hi = at(gb.make(Op::Sub, Ty::I64, {c.bound, ib_.entry_const(Ty::I64, 1)}));
        if (g.at.by || g.at.stride < 0) {
            Inst* down = gb.make(Op::Slt, Ty::I32, {g.step, ib_.entry_const(Ty::I64, 0)});
            Inst* lo = gb.select(down, g.hi, g.lo);
            g.hi = gb.select(down, g.lo, g.hi), g.lo = lo;
        }
        g.hi = gb.make(Op::Add, Ty::I64, {g.hi, ib_.entry_const(Ty::I64, g.end)});
    }

    Inst* guard(Block* g, const CountedLoop& c, i64 turn) {
        auto gb = ib_.before_terminator(g);
        Inst* ok = nullptr;
        for (Group& x : groups_) {
            for (auto [o, k] : x.at.terms) {
                Inst* y = k == 1 ? o : gb.make(Op::Mul, Ty::I64, {o, ib_.entry_const(Ty::I64, k)});
                x.base = x.base ? gb.make(Op::Add, Ty::I64, {x.base, y}) : y;
            }
            x.base = gb.offset(x.base ? x.base : ib_.entry_const(Ty::I64, 0), x.at.off);
            x.step = !x.at.by ? ib_.entry_const(Ty::I64, x.at.stride) : gb.make(Op::Mul, Ty::I64, {x.at.by, ib_.entry_const(Ty::I64, x.at.scale)});
        }
        for (usize s = 0; s < groups_.size(); ++s)
            for (usize k = 0; k < groups_.size(); ++k) {
                Group &a = groups_[k], &d = groups_[s];
                if (!checked(k, s)) continue;
                Inst* apart;
                if (contiguous(a) && a.at.stride == d.at.stride) {
                    bool each = a.width() == d.width() && std::ranges::equal(a.read, d.written, std::less_equal{});
                    bool first = !a.stored() && (each || a.last_load < d.first_store);
                    apart = same_or_span_apart(f_, g, a.base, d.base, turn * a.at.stride);
                    if (!first) apart = gb.make(Op::And, Ty::I32, {apart, gb.make(Op::Ne, Ty::I32, {a.base, d.base})});
                } else {
                    bounds(g, a, c), bounds(g, d, c);
                    apart = ranges_apart(gb, [&] { return a.lo; }, [&] { return a.hi; }, [&] { return d.lo; }, [&] { return d.hi; });
                }
                ok = ok ? gb.make(Op::And, Ty::I32, {ok, apart}) : apart;
            }
        return ok;
    }
    using Parts = Vec<Inst*>;
    struct Range {
        i64 lo = INT32_MIN, hi = INT32_MAX;
        bool in(Range o) const { return lo >= o.lo && hi <= o.hi; }
    };
    static Range numbers(i64 w, bool sign) { return sign ? Range{-(i64{1} << (8 * w - 1)), (i64{1} << (8 * w - 1)) - 1} : Range{0, (i64{1} << (8 * w)) - 1}; }
    Vec<Range> range_;
    Vec<Parts> parts_;
    Vec<Pair<Group*, i64>> field_;
    i64 vf_ = 16, w_ = 1, cost_ = 0;
    bool dry_ = true, over_ = false, fp_ = false, f32_ = false;
    Inst *jv_ = nullptr, *none_ = nullptr;
    Block *g_ = nullptr, *v_ = nullptr;

    Range range_of(const Inst* x) const {
        if (x->is_const()) return {i64(i32(x->imm)), i64(i32(x->imm))};
        return x->block == b_ ? range_[x->id] : Range{};
    }
    struct Sum {
        Inst *phi, *upd;
        Vec<Inst*> of;
        Inst *start, *total = nullptr;
    };
    Vec<Sum> sums_;
    bool find_sums(Block* b, const CountedLoop& c, Vec<u8>& part) {
        sums_.clear();
        for (Inst* p : b->phis()) {
            if (p == c.iv) continue;
            Inst* u = p->ops[c.back_idx];
            bool fp = p->ty == Ty::F64;
            if ((p->ty != Ty::I32 && p->ty != Ty::I64 && !fp) || u->block != b || uses_in(b, p) != 1 || uses_.outside(f_, p) || sums_.size() == 4) return false;
            Sum n{p, u, {}, p->ops[c.pre_idx]};
            if (fp) {
                Inst* a = u->op == Op::FRound32 ? u->ops[0] : nullptr;
                if (!a || a->block != b || a->op != Op::FAdd || uses_.uses(f_, a) != 1 || uses_in(b, u) != 1 || (a->ops[0] != p && a->ops[1] != p))
                    return false;
                part[u->id] = part[a->id] = part[p->id] = 1, n.of.push_back(a->ops[a->ops[0] == p]);
                sums_.push_back(std::move(n));
                continue;
            }
            auto reaches = [&](auto&& self, const Inst* x, int depth) -> bool {
                return x == p
                    || (depth && x->block == b && x->op == Op::Add && uses_in(b, x) == 1
                        && (self(self, x->ops[0], depth - 1) || self(self, x->ops[1], depth - 1)));
            };
            for (Inst* x = u; x != p;) {
                if (!reaches(reaches, x, 4) || (x != u && uses_.outside(f_, x))) return false;
                usize k = reaches(reaches, x->ops[0], 3) ? 0 : 1;
                part[x->id] = 1, n.of.push_back(x->ops[1 - k]), x = x->ops[k];
            }
            for (usize k = 0; k < n.of.size() && p->ty == Ty::I64;) {
                Inst* x = n.of[k];
                if (x->block != b || x->op != Op::Add || uses_.uses(f_, x) != 1) ++k;
                else part[x->id] = 1, n.of[k] = x->ops[0], n.of.push_back(x->ops[1]);
            }
            part[p->id] = 1;
            sums_.push_back(std::move(n));
        }
        return true;
    }
    static bool fits(Range r, i64 w) { return r.in(numbers(w, r.lo < 0)); }
    static bool widens(const Inst* x) { return x->ty == Ty::I64 && (x->op == Op::SExt || x->op == Op::ZExt); }
    static int log2_of(i64 w) { return std::countr_zero(u64(w)); }
    Ty lane_of(i64 w) const { return fp_ ? w == 4 ? Ty::F32 : Ty::F64 : w == 1 ? Ty::I8 : w == 2 ? Ty::I16 : Ty::I32; }

    struct Saturated {
        const Inst* sum = nullptr;
        i64 size = 0;
        bool uns = false;
    };
    Saturated saturated(const Inst* i) const {
        const Inst* x;
        i64 a = 0, b = 0;
        bool top;
        if (!caps(i, x, a, top) || (x->op != Op::Add && x->op != Op::Sub) || x->ty != Ty::I32 || x->block != b_) return {};
        Range p = range_of(x->ops[0]), q = range_of(x->ops[1]);
        auto within = [&](Range r) { return p.in(r) && q.in(r); };
        if (i->ops[2] == x) {
            for (i64 w : {1, 2})
                if (Range all = numbers(w, false); within(all) && (x->op == Op::Add ? top && a == all.hi : !top && a == 0 && (w == 2 || !within({0, 0}))))
                    return {x, w, true};
            return {};
        }
        if (!limits(i, x, b, a)) return {};
        for (i64 w : {1, 2})
            if (Range all = numbers(w, true); a == all.hi && b == all.lo && within(all)) return {x, w, false};
        return {};
    }
    struct Gap {
        const Inst* of = nullptr;
        i64 w = 0;
        bool uns = false;
    };
    Gap gap(const Inst* i) const {
        if (i->op != Op::Select || i->ty != Ty::I32 || i->ops[0]->block != b_) return {};
        const Inst *c = i->ops[0], *d = i->ops[1], *e = i->ops[2], *of = c->ops[0];
        Vec<const Inst*> ok;
        if (d->op == Op::Sub && e->op == Op::Sub && d->ops[0] == e->ops[1] && d->ops[1] == e->ops[0]) {
            const Inst* more = c->op == Op::Sgt || c->op == Op::Sge ? d : c->op == Op::Slt || c->op == Op::Sle ? e : nullptr;
            if (!more || more->ops[0] != of || more->ops[1] != c->ops[1]) return {};
            of = d;
        } else if (of->op != Op::Sub || !is_abs(i, of, ok)) {
            return {};
        }
        if (of->block != b_) return {};
        for (i64 w : {1, 2})
            for (bool uns : {true, false})
                if (range_of(of->ops[0]).in(numbers(w, !uns)) && range_of(of->ops[1]).in(numbers(w, !uns))) return {of, w, uns};
        return {};
    }
    struct Test {
        i64 w = 0;
        bool uns = false;
    };
    Test test(const Inst* c) const {
        if (c->block != b_ || !is_int_compare(c->op) || c->ops[0]->ty != Ty::I32) return {};
        Range a = range_of(c->ops[0]), b = range_of(c->ops[1]);
        for (i64 w : {1, 2, 4}) {
            i64 all = i64{1} << (8 * w);
            bool plain = a.in(numbers(w, false)) && b.in(numbers(w, false)), sign = a.in(numbers(w, true)) && b.in(numbers(w, true));
            if (c->op == Op::Eq || c->op == Op::Ne) {
                if (max(a.hi, b.hi) - min(a.lo, b.lo) < all) return {w, true};
            } else if (c->op >= Op::Ult) {
                bool below = c->op == Op::Ult || c->op == Op::Uge;
                if (plain || w == 4 || (b.lo == b.hi && b.lo >= 0 && b.hi + !below < all && a.lo >= b.hi + !below - all && a.hi < all)) return {w, true};
            } else if (plain || sign || w == 4) {
                return {w, !sign};
            }
        }
        return {};
    }
    const Inst* clamped(const Inst* i, i64 to) const {
        const Inst* x;
        i64 a, b;
        if (i->block != b_ || i->op != Op::Select || i->ops[2]->block != b_ || !limits(i, x, b, a)) return nullptr;
        Range all = numbers(to, true);
        return (a == all.hi && b == all.lo) || (to == 1 && a == 255 && b == 0) ? x : nullptr;
    }
    const Group* joined(const Inst* x, bool& swap) const {
        if (w_ != 2 || (x->op != Op::Or && x->op != Op::Add && x->op != Op::Xor) || x->block != b_) return nullptr;
        for (int k : {0, 1}) {
            const Inst *h = x->ops[k], *l = x->ops[1 - k];
            if (h->op != Op::Shl || h->block != b_ || !h->ops[1]->is_const(8)) continue;
            h = h->ops[0];
            if (h->op != Op::Load || l->op != Op::Load || h->block != b_ || l->block != b_ || h->mem != Ty::I8 || l->mem != Ty::I8 || l->mem_signed) continue;
            auto [g, at] = field_[h->id];
            auto [g2, at2] = field_[l->id];
            if (!g || g != g2 || g->size != 2 || at == at2) continue;
            return swap = at < at2, g;
        }
        return nullptr;
    }
    bool chosen(const Inst* i) const { return i->op == Op::Select && i->ty == Ty::I32 && test(i->ops[0]).w && !saturated(i).sum; }
    static i64 extends(const Inst* i) { return i->ty == Ty::I32 ? extension_bytes(i) : 0; }
    bool measure(Inst* i) {
        Range a = range_of(i->ops[0]), b = i->ops.size() > 1 ? range_of(i->ops[1]) : Range{}, r;
        const Inst* y = i->ops.size() > 1 ? i->ops[1] : nullptr;
        switch (i->op) {
            case Op::Add: r = {a.lo + b.lo, a.hi + b.hi}; break;
            case Op::Sub: r = {a.lo - b.hi, a.hi - b.lo}; break;
            case Op::Mul: {
                i64 p[4] = {a.lo * b.lo, a.lo * b.hi, a.hi * b.lo, a.hi * b.hi};
                r = {*std::min_element(p, p + 4), *std::max_element(p, p + 4)};
                break;
            }
            case Op::And: r = b.lo >= 0 ? Range{0, b.hi} : a.lo >= 0 ? Range{0, a.hi} : Range{}; break;
            case Op::Or:
            case Op::Xor: r = a.lo >= 0 && b.lo >= 0 ? Range{0, i64(std::bit_ceil(u64(max(a.hi, b.hi)) + 1)) - 1} : Range{}; break;
            case Op::Shl:
                if (!y->is_const() || y->imm < 0 || y->imm > 31) return false;
                r = {a.lo * (i64{1} << y->imm), a.hi * (i64{1} << y->imm)};
                break;
            case Op::Shr:
            case Op::Sar: {
                if (!y->is_const() || y->imm < 1 || y->imm > 31) return false;
                if (i->op == Op::Shr && a.lo < 0) return false;
                r = {a.lo >> y->imm, a.hi >> y->imm};
                i64 w = 1;
                while (w < 4 && !(fits(a, w) && y->imm < 8 * w)) w *= 2;
                w_ = max(w_, w);
                break;
            }
            default: return false;
        }
        if (r.lo < INT32_MIN || r.hi > INT32_MAX) r = {};
        range_[i->id] = r;
        return true;
    }

    bool match(Block* b, CountedLoop& c) {
        if (!counted_loop(b, c) || c.cmp->op != Op::Slt || c.step != 1 || c.iv->ty != Ty::I64 || c.bound->ty != Ty::I64 || b->insts.size() > 160
            || tiny_trip(c.start, c.bound) || (c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 8))
            return false;
        b_ = b;
        usize ids = usize(f_.next_id);
        range_.assign(ids, {}), field_.assign(ids, {nullptr, 0});
        Vec<u8> known(ids, 0);
        Vec<Access> all;
        i64 work = 0, least = 8;
        Vec<i64> sats;
        bool narrow = false, cut = false;
        Vec<const Inst*> picks;
        w_ = 1, fp_ = f32_ = false;
        Vec<u8> part(ids, 0);
        if (!find_sums(b, c, part)) return false;
        for (const Inst* i : b->insts)
            if (i->op == Op::Load || i->op == Op::Store) fp_ |= i->mem == Ty::F32 || i->mem == Ty::F64, f32_ |= i->mem == Ty::F32;
        if (!fp_ && c.start->is_const() && c.bound->is_const() && const_span(c.start, c.bound) < 32) return false;
        if (!sums_.empty()) w_ = 4;
        for (const Sum& k : sums_) {
            work += i64(k.of.size());
            for (const Inst* x : k.of) narrow |= x->ty == Ty::I64 && (!widens(x) || x->ops[0]->op == Op::Mul);
        }
        cut = narrow;
        auto value = [&](const Inst* x) {
            if (fp_) return x->block == b ? known[x->id] == 1 : x->ty == Ty::F64 && (!f32_ || is_float_exact(x));
            return x->ty == Ty::I32 && !(x->block == b && part[x->id]) && (x->block != b || x->is_const() || known[x->id]);
        };
        auto narrow_value = [&](const Inst* x) { return x->is_const() ? x->imm == i32(x->imm) : x->block == b && known[x->id]; };
        for (usize n = 0; n < b->insts.size(); ++n) {
            Inst* i = b->insts[n];
            if (part[i->id]) continue;
            if (uses_.outside(f_, i)) return false;
            if (i == c.iv || i == c.next || i == c.cmp || i == b->terminator() || i->is_const()) continue;
            if (i->op == Op::Load || i->op == Op::Store) {
                if (fp_ ? i->mem != (f32_ ? Ty::F32 : Ty::F64) : i->mem != Ty::I8 && i->mem != Ty::I16 && i->mem != Ty::I32) return false;
                if (i->op == Op::Load ? i->ty != (fp_ ? Ty::F64 : Ty::I32) : !value(i->ops[1])) return false;
                i64 size = ty_size(i->mem);
                Access a{i, {}, n};
                if (!place(i->ops[0], 1, c, a.at, 8) || (a.at.by ? a.at.stride : !a.at.stride && i->op == Op::Store)) return false;
                settle(a.at), all.push_back(std::move(a));
                least = min(least, size), w_ = max(w_, size), ++work;
                if (fp_) {
                    known[i->id] = i->op == Op::Load;
                } else if (i->op == Op::Load) {
                    known[i->id] = 1;
                    if (size < 4) range_[i->id] = numbers(size, i->mem_signed);
                }
            } else if (fp_ && i->ty == Ty::F64) {
                bool cut = i->op == Op::FRound32;
                if (cut ? !f32_ || i->ops[0]->block != b || !known[i->ops[0]->id]
                        : !computes(i->op) || (f32_ && uses_.uses(f_, i) != 1) || !std::ranges::all_of(i->ops, value))
                    return false;
                known[i->id] = f32_ && !cut && i->op != Op::FNeg ? 2 : 1, work += !cut;
            } else if (is_int_compare(i->op) && i->ops[0]->ty == Ty::I32 && (i->op == Op::Sgt || i->op == Op::Slt || (value(i->ops[0]) && value(i->ops[1])))) {
                if (any_of(b->insts, [&](const Inst* u) { return contains(u->ops, i) && (u->op != Op::Select || u->ops[1] == i || u->ops[2] == i); }))
                    return false;
                ++work;
            } else if (i->op == Op::Select) {
                const Inst* of;
                i64 at;
                bool top;
                ++work;
                if (Gap t = gap(i); t.of && value(t.of->ops[0]) && value(t.of->ops[1])) {
                    w_ = max(w_, t.w), range_[i->id] = numbers(t.w, false), known[i->id] = 1, narrow = cut = true;
                } else if (Saturated t = saturated(i); t.sum) {
                    sats.push_back(t.size), narrow |= !t.uns;
                    range_[i->id] = numbers(t.size, !t.uns), known[i->id] = 1;
                } else if (chosen(i) && value(i->ops[0]->ops[0]) && value(i->ops[0]->ops[1]) && value(i->ops[1]) && value(i->ops[2])) {
                    Range x = range_of(i->ops[1]), y = range_of(i->ops[2]);
                    range_[i->id] = {min(x.lo, y.lo), max(x.hi, y.hi)}, known[i->id] = 1;
                    picks.push_back(i);
                } else if (!caps(i, of, at, top)) {
                    return false;
                }
            } else if (i64 size = extends(i)) {
                if (!value(i->ops[0])) return false;
                Range x = range_of(i->ops[0]);
                if (!x.in(numbers(size, i->op == Op::SExt8 || i->op == Op::SExt16))
                    && any_of(b->insts, [&](const Inst* u) { return contains(u->ops, i) && (u->op != Op::Store || i64(ty_size(u->mem)) > size); }))
                    return false;
                range_[i->id] = x, known[i->id] = 1;
            } else if (i->ty == Ty::I32) {
                if (fp_ || i->ops.empty() || !std::ranges::all_of(i->ops, [&](const Inst* o) { return value(o); }) || !measure(i)) return false;
                known[i->id] = 1, ++work;
            } else if (widens(i)) {
                if (!value(i->ops[0])) return false;
                range_[i->id] = range_of(i->ops[0]), known[i->id] = i->op == Op::SExt || range_[i->id].lo >= 0;
            } else if (i->ty != Ty::I64 || (i->op != Op::Add && i->op != Op::Sub && i->op != Op::Shl && i->op != Op::Mul)) {
                return false;
            } else if (std::ranges::all_of(i->ops, narrow_value) && measure(i)) {
                known[i->id] = range_[i->id].lo != INT32_MIN || range_[i->id].hi != INT32_MAX, ++work;
            }
        }
        bool other = false;
        for (const Inst* p : picks) {
            if (any_of(b->insts, [&](const Inst* u) { return contains(u->ops, p) && u->op == Op::Select && saturated(u).sum; })) continue;
            auto saves = [&](const Inst* v) {
                return std::ranges::all_of(b->insts,
                    [&](const Inst* u) { return !contains(u->ops, v) || (u->op == Op::Store && u->mem != Ty::I32 && clamped(v, ty_size(u->mem))); });
            };
            if (saves(p)) {
                const Inst* v = p->ops[2]->ops[2];
                w_ = max(w_, fits(range_of(v), 2) && range_of(v).hi < 32768 ? i64{2} : i64{4}), narrow = cut = true;
                continue;
            }
            if (any_of(picks, [&](const Inst* u) { return contains(u->ops, p) && u->ops[2] == p && saves(u); })) continue;
            const Inst* q = p->ops[0];
            w_ = max(w_, test(q).w), narrow = true;
            other |= !((q->ops[0] == p->ops[1] && q->ops[1] == p->ops[2]) || (q->ops[0] == p->ops[2] && q->ops[1] == p->ops[1]));
        }
        auto moves = [&](Op op, Ty t) { return any_of(all, [&](const Access& x) { return x.i->op == op && x.i->mem == t; }); };
        if (w_ == 2 && moves(Op::Store, Ty::I8)) {
            for (const Access& a : all) {
                if (a.i->op != Op::Store || a.i->mem != Ty::I8) continue;
                const Inst* x = a.i->ops[1];
                while (x->block == b_ && extends(x) && uses_.uses(f_, x) == 1) x = x->ops[0];
                if (const Inst* v = clamped(x, 1); v && !range_of(v).in(numbers(2, true))) return false;
            }
        }
        if (w_ == 2 && moves(Op::Load, Ty::I16) && moves(Op::Store, Ty::I8)) narrow = cut = true;
        if (narrow && !cut && sats.empty() && (!other || w_ > 2)) return false;
        if (fp_ && !f32_ && !sums_.empty()) return false;
        vf_ = 16 / least;
        auto term = [&](const Inst* x) { return x->block == b && (known[x->id] == 1 || (widens(x) && known[x->ops[0]->id])); };
        for (const Sum& k : sums_)
            if (!std::ranges::all_of(k.of, term)) return false;
        if (all.empty() || !group(all, narrow) || any_of(sats, [&](i64 size) { return size != w_; })) return false;
        dry_ = true, cost_ = 0, none_ = c.iv, g_ = nullptr, v_ = b;
        build();
        return (cost_ + 4) * 10 < 8 * (work * vf_ + 4);
    }
    static bool computes(Op op) { return op == Op::FAdd || op == Op::FSub || op == Op::FMul || op == Op::FDiv || op == Op::FNeg || op == Op::FSqrt; }
    bool group(Vec<Access>& all, bool wide) {
        groups_.clear(), over_ = false;
        std::ranges::stable_sort(all, [](const Access& a, const Access& b) { return a.at.off < b.at.off; });
        for (const Access& a : all) {
            Group* g = nullptr;
            i64 w = ty_size(a.i->mem), span = a.at.by ? 4 * w : a.at.stride ? std::abs(a.at.stride) : 128;
            for (Group& x : groups_)
                if (x.at.like(a.at) && a.at.off - x.at.off < span && x.width() == w) g = &x;
            if (!g) g = &groups_.emplace_back(Group{a.at, a.i->ops[0]});
            i64 at = a.at.off - g->at.off, n = at / w;
            if (at % w || (n >= 4 && a.i->op == Op::Store)) return false;
            g->end = max(g->end, at + w);
            if (a.i->op == Op::Load) {
                g->in.push_back({a.i, at}), g->last_load = max(g->last_load, a.pos);
                if (n < 4) g->read[n] = max(g->read[n], a.pos);
                continue;
            }
            if (g->out[n]) return false;
            g->out[n] = a.i, g->written[n] = a.pos, g->first_store = min(g->first_store, a.pos);
        }
        bool stores = false;
        usize fixed = 0;
        for (Group& g : groups_) {
            i64 w = g.width();
            for (auto [i, at] : g.in) field_[i->id] = {&g, at / w};
            if (g.fixed()) {
                if ((fixed += g.in.size()) > 16) return false;
                continue;
            }
            if (contiguous(g) && g.at.stride % w == 0 && g.at.stride <= 4 * w) g.size = g.at.stride / w;
            bool any = g.out[0] || g.out[1] || g.out[2] || g.out[3];
            if (!g.size && (any || !fp_ || f32_)) return false;
            wide |= g.size != 1, stores |= any;
            over_ |= !g.in.empty() && g.size && g.end < g.at.stride;
            for (i64 k = 0; k < g.size && any; ++k)
                if (!g.out[k] || (!g.in.empty() && g.read[k] > g.written[k])) return false;
        }
        for (const Group& s : groups_)
            for (const Group& x : groups_)
                if (s.stored() && &x != &s && x.at.like(s.at))
                    if (i64 d = x.at.off - s.at.off; d < vf_ * s.at.stride && -d < vf_ * s.at.stride) return false;
        return wide && (stores || !sums_.empty());
    }

    Inst* vector(Block* at, i64 w, Op op, InitList<Inst*> ops, i64 enc = 0) {
        if (dry_) return cost_ += at == v_, none_;
        Inst* x = ib_.before_terminator(at).make(op, lane_of(w) == Ty::F64 ? Ty::V2F64 : Ty::V128, ops);
        x->mem = lane_of(w), x->imm = enc;
        return x;
    }
    Inst* permute(i64 w, u32 opc, Inst* x, Inst* y) { return vector(v_, w, Op::VOp, {x, y}, neon_vop_permute(log2_of(w), opc)); }
    Inst* address(const Group& g, i64 off, bool next = false) {
        auto vb = ib_.before_terminator(v_);
        Inst* a = vb.make(Op::Add, Ty::I64, {g.base, vb.make(Op::Mul, Ty::I64, {jv_, g.step})});
        if (next && g.at.by) a = vb.make(Op::Add, Ty::I64, {a, g.step});
        else if (next) off += g.at.stride;
        return off ? vb.make(Op::Add, Ty::I64, {a, ib_.entry_const(Ty::I64, off)}) : a;
    }
    Inst* fetch(const Group& g, i64 off, Ty t = Ty::V128, bool next = false) {
        if (fp_ && t == Ty::V128 && !f32_) t = Ty::V2F64;
        return dry_ ? none_ : ib_.before_terminator(v_).load(t, t, address(g, off, next));
    }
    Inst* structure(Ty t, InitList<Inst*> ops, i64 w, i64 n, i64 k = 0) {
        Inst* x = ib_.before_terminator(v_).make(Op::VMem, t, ops);
        x->mem = w == 1 ? Ty::I8 : w == 2 ? Ty::I16 : w == 4 ? Ty::I32 : Ty::I64, x->imm = neon_vmem_fields(n, log2_of(w), k);
        return x;
    }
    Parts widened(Inst* x, i64 from, bool sign) {
        Parts r{x};
        for (i64 w = from; w < w_; w *= 2) {
            Parts next;
            for (Inst* y : r) {
                next.push_back(vector(v_, 2 * w, Op::VOp, {y}, x86_vop_pmovx_xmm(sign, w == 1 ? 0 : 3)));
                next.push_back(vector(v_, 2 * w, Op::VOp, {y}, neon_vop_extend_high(!sign, log2_of(w))));
            }
            r = std::move(next);
        }
        return r;
    }
    void load(const Group& g) {
        i64 w = g.width(), n = g.size;
        auto used = [&](i64 k) { return any_of(g.in, [&](const auto& p) { return p.second == k * w; }); };
        auto give = [&](i64 k, Inst* x) {
            for (auto [i, at] : g.in)
                if (at == k * w)
                    for (Inst* y : widened(x, w, i->mem_signed)) parts_[i->id].push_back(y);
        };
        for (i64 k = 0; !n && k * w < g.end; ++k) {
            if (!used(k)) continue;
            cost_ += 2;
            if (used(k + 1)) {
                Inst *x = fetch(g, k * w), *y = fetch(g, k * w, Ty::V128, true);
                give(k, permute(w, 3, x, y)), give(k + 1, permute(w, 7, x, y)), ++k;
            } else {
                give(k, vector(v_, w, Op::VPack, {fetch(g, k * w, Ty::F64), fetch(g, k * w, Ty::F64, true)}));
            }
        }
        bool whole = n == 3 || (n > 1 && used(0) && used(1) && (n == 2 || (used(2) && used(3))));
        for (i64 off = 0; off < vf_ * w * n; off += 16 * n) {
            cost_ += n;
            Inst *x[4], *at = dry_ || !whole ? none_ : address(g, off);
            for (i64 k = 0; k < n; ++k) {
                if (!whole) x[k] = fetch(g, off + 16 * k);
                else x[k] = dry_ ? none_ : structure(lane_of(w) == Ty::F64 ? Ty::V2F64 : Ty::V128, {at, at}, w, n, k);
            }
            for (i64 k = 0; k < n && (whole || n == 1); ++k) give(k, x[k]);
            for (i64 k = 0; k < 2 && n > 1 && !whole; ++k) {
                u32 half = k ? 5 : 1;
                if (n == 2) {
                    if (used(k)) give(k, permute(w, half, x[0], x[1]));
                } else if (used(k) || used(k + 2)) {
                    Inst *l = permute(w, half, x[0], x[1]), *h = permute(w, half, x[2], x[3]);
                    if (used(k)) give(k, permute(w, 1, l, h));
                    if (used(k + 2)) give(k + 2, permute(w, 5, l, h));
                }
            }
        }
    }
    Inst* scalar(Inst* x) {
        if (x->is_const()) return ib_.entry_const(Ty::I32, x->imm);
        if (!f32_) return x;
        if (x->op != Op::FConst) return ib_.before_terminator(g_).make(Op::FTrunc, Ty::F32, {x});
        Inst* s = IRBuilder(f_).at_index(f_.blocks[0], 0).make(Op::FConst, Ty::F32);
        return s->fimm = x->fimm, s;
    }
    const Parts& parts(Inst* x) {
        Parts& r = parts_[x->id];
        if (!r.empty()) return r;
        i64 n = vf_ * w_ / 16;
        const Group* from = x->block == b_ && x->op == Op::Load ? field_[x->id].first : nullptr;
        if (x->block != b_ || x->is_const()) {
            r.assign(usize(n), dry_ ? none_ : vector(g_, w_, Op::Splat, {scalar(x)}));
        } else if (from && from->fixed()) {
            if (dry_) return r.assign(usize(n), none_), r;
            auto gb = ib_.before_terminator(g_);
            Inst* y = gb.load(fp_ ? x->mem : x->ty, x->mem, gb.offset(from->base, field_[x->id].second * from->width()));
            y->mem_signed = x->mem_signed, r.assign(usize(n), vector(g_, w_, Op::Splat, {y}));
        } else if (from) {
            load(*field_[x->id].first);
        } else if (fp_) {
            Parts a = parts(x->ops[0]);
            if (x->op == Op::FRound32) r = std::move(a);
            else r = {x->ops.size() == 1 ? vector(v_, w_, x->op, {a[0]}) : vector(v_, w_, x->op, {a[0], parts(x->ops[1])[0]})};
        } else if (bool swap = false; const Group* g = joined(x, swap)) {
            cost_ += (n + 1) / 2;
            for (i64 k = 0; k < n; ++k) {
                Inst* y = fetch(*g, 16 * k);
                parts_[x->id].push_back(swap ? vector(v_, 2, Op::VOp, {y}, neon_vop_swap_bytes(1)) : y);
            }
        } else if (Gap t = gap(x); t.of) {
            Parts a = parts(t.of->ops[0]), y = parts(t.of->ops[1]);
            for (i64 k = 0; k < n; ++k) parts_[x->id].push_back(vector(v_, w_, Op::VOp, {a[k], y[k]}, neon_vop(t.uns, log2_of(w_), neon_abs_diff)));
        } else if (x->op == Op::Select && !saturated(x).sum) {
            const Inst* c = x->ops[0];
            bool uns = test(c).uns, equal = c->op == Op::Eq || c->op == Op::Ne,
                 back = c->op == Op::Slt || c->op == Op::Sle || c->op == Op::Ult || c->op == Op::Ule;
            bool least = c->op == Op::Sge || c->op == Op::Sle || c->op == Op::Uge || c->op == Op::Ule;
            Parts a = parts(c->ops[back]), y = parts(c->ops[!back]), yes = parts(x->ops[1]), no = parts(x->ops[2]), z;
            if (c->op == Op::Ne) std::swap(yes, no);
            for (i64 k = 0; k < n; ++k) {
                Inst* mask = vector(v_, w_, Op::VOp, {a[k], y[k]}, neon_vop(uns || equal, log2_of(w_), equal ? 17 : least ? 7 : 6));
                z.push_back(vector(v_, w_, Op::VOp, {no[k], yes[k], mask}, x86_vop_blendv_xmm(false)));
            }
            parts_[x->id] = std::move(z);
        } else if (x->op == Op::Select) {
            Saturated t = saturated(x);
            Parts a = parts(t.sum->ops[0]), y = parts(t.sum->ops[1]);
            for (i64 k = 0; k < n; ++k)
                parts_[x->id].push_back(vector(v_, w_, Op::VOp, {a[k], y[k]}, neon_vop(t.uns, log2_of(w_), t.sum->op == Op::Add ? 1 : 5)));
        } else if (extends(x) || widens(x)) {
            Parts a = parts(x->ops[0]);
            parts_[x->id] = std::move(a);
        } else {
            bool shift = x->op == Op::Shl || x->op == Op::Shr || x->op == Op::Sar;
            Parts a = parts(x->ops[0]), y;
            if (!shift) y = parts(x->ops[1]);
            Op op = shift && x->op != Op::Shl ? range_of(x->ops[0]).lo >= 0 ? Op::Shr : Op::Sar : x->op;
            for (i64 k = 0; k < n; ++k) {
                Inst* z;
                if (shift && x->op == Op::Shl && x->ops[1]->imm >= 8 * w_) z = vector(g_, w_, Op::Splat, {ib_.entry_const(Ty::I32, 0)});
                else if (shift) z = vector(v_, w_, op, {a[k], x->ops[1]});
                else if (op == Op::Mul) z = vector(v_, w_, Op::VOp, {a[k], y[k]}, w_ == 1 ? neon_vop(false, 0, 19) : x86_vop_pmull(w_ == 2, false));
                else z = vector(v_, w_, op, {a[k], y[k]});
                parts_[x->id].push_back(z);
            }
        }
        return parts_[x->id];
    }
    Parts narrowed(Inst* x, i64 to) {
        bool high = false;
        while (x->block == b_ && extends(x) && uses_.uses(f_, x) == 1) x = x->ops[0];
        if (const Inst* v = to < w_ ? clamped(x, to) : nullptr) {
            Parts r = parts(const_cast<Inst*>(v));
            for (i64 w = w_; w > to; w /= 2) {
                Parts next;
                i64 pack = w == 4 ? 0x6B : x->ops[1]->imm == 0 || x->ops[2]->ops[1]->imm == 0 ? 0x67 : 0x63;
                for (usize k = 0; k < r.size(); k += 2) next.push_back(vector(v_, w / 2, Op::VOp, {r[k], r[k + 1]}, pack));
                r = std::move(next);
            }
            return r;
        }
        if (x->block == b_ && (x->op == Op::Shr || x->op == Op::Sar) && x->ops[1]->imm == 8 * to && w_ == 2 * to && uses_.uses(f_, x) == 1)
            x = x->ops[0], high = true;
        Parts r = parts(x);
        for (i64 w = w_; w > to; w /= 2) {
            Parts next;
            for (usize k = 0; k < r.size(); k += 2) next.push_back(permute(w / 2, high ? 5 : 1, r[k], r[k + 1]));
            r = std::move(next);
        }
        return r;
    }
    void build() {
        parts_.assign(usize(f_.next_id), {});
        Vec<Parts> values;
        for (const Group& g : groups_)
            for (i64 k = 0; k < g.size && g.stored(); ++k) values.push_back(narrowed(g.out[k]->ops[1], g.width()));
        for (Sum& k : sums_) {
            Inst *acc = none_, *next = none_;
            if (fp_) {
                Inst *x = parts(k.of[0])[0], *l[4];
                cost_ += 7;
                if (dry_) continue;
                acc = ib_.at_index(v_, 1).make(Op::Phi, Ty::F64, {k.start}), k.total = acc;
                auto vb = ib_.before_terminator(v_);
                for (int j = 0; j < 4; ++j) {
                    l[j] = vb.make(Op::VToInt, Ty::F32, {j ? vector(v_, 4, Op::VOp, {x, x}, x86_vop_shufps(j * 0x55)) : x});
                    l[j]->imm = i64(VToIntKind::LowF32);
                }
                for (Inst* y : l) k.total = vb.make(Op::FRound32, Ty::F64, {vb.make(Op::FAdd, Ty::F64, {k.total, vb.make(Op::FExt, Ty::F64, {y})})});
                add_operand(acc, k.total);
                continue;
            }
            if (!dry_) {
                Inst* zero = ib_.before_terminator(g_).make(Op::Splat, Ty::V128, {ib_.entry_const(Ty::I32, 0)});
                acc = ib_.at_index(v_, 1).make(Op::Phi, Ty::V128, {zero});
                zero->mem = acc->mem = k.phi->ty, next = acc;
            }
            for (Inst* x : k.of)
                for (Inst* y : parts(x))
                    next = x->ty == Ty::I64 ? vector(v_, 4, Op::VOp, {next, y}, neon_vop_add_pairs(x->op == Op::ZExt, 2)) : vector(v_, 4, Op::Add, {next, y});
            if (!dry_) add_operand(acc, next), k.total = next;
        }
        const Parts* x = values.data();
        for (const Group& g : groups_) {
            i64 w = g.width(), n = g.size;
            if (!g.stored()) continue;
            for (usize q = 0; q < x[0].size(); ++q) {
                i64 off = 16 * n * i64(q);
                cost_ += n;
                if (dry_) continue;
                if (n == 1) {
                    ib_.before_terminator(v_).store(x[0][q]->ty, address(g, off), x[0][q]);
                    continue;
                }
                Inst* st = structure(Ty::None, {address(g, off), x[0][q], x[1][q]}, w, n);
                for (i64 k = 2; k < n; ++k) add_operand(st, x[k][q]);
            }
            x += n;
        }
    }

    void transform(const CountedLoop& c) {
        auto [g, v, m, gb, vb, mb] = VectorFrame(f_);
        g_ = g, v_ = v, dry_ = false;
        i64 room = vf_ + over_;
        Block* t = f_.new_block();
        auto tb = ib_.before_terminator(t);
        enter_guard(c, t);
        Inst* trip = tb.make(Op::Sub, Ty::I64, {c.bound, c.start});
        tb.end(guard_trip_wrap(f_, t, tb.make(Op::Sge, Ty::I32, {trip, ib_.entry_const(Ty::I64, max(room, i64{4}))}), c.bound, c.start), g, c.body);
        g->preds = {t};
        Inst* ok = guard(g, c, vf_);
        gb.end(ok ? ok : ib_.entry_const(Ty::I32, 1), v, c.body);
        jv_ = ib_.at_end(v).make(Op::Phi, Ty::I64);
        v->preds = {g, v};
        build();
        Inst* jv2 = vector_latch(f_, c, g, v, m, jv_, vf_, c.bound, room - 1);
        Vec<Inst*> upd, folded;
        for (const Sum& k : sums_) {
            upd.push_back(k.upd), folded.push_back(k.total);
            if (fp_) continue;
            Inst*& sum = folded.back();
            if (k.phi->ty == Ty::I64) {
                Inst* high = vector(m, 4, Op::VOp, {sum}, 0x70 | vop_unary | vop_has_imm | i64{0x4E} << vop_imm_shift);
                sum = vector(m, 4, Op::Add, {sum, high}), sum->mem = Ty::I64;
            }
            sum = mb.make(Op::VToInt, k.phi->ty, {sum}), sum->imm = i64(k.phi->ty == Ty::I64 ? VToIntKind::Low64 : VToIntKind::SumLanes32);
            sum = mb.make(Op::Add, k.phi->ty, {k.start, sum});
        }
        continue_scalar(f_, c, g, m, jv2, Op::Slt, c.bound);
        for (usize k = 0; k < sums_.size(); ++k) add_operand(sums_[k].phi, folded[k]);
        add_scalar_entry(c.body, t, c.pre_idx);
        join_exit(f_, c, m, upd, folded);
        pair_vector_accesses(v);
    }
};
}

struct Narrowed {
    Block* b;
    usize preds;
    Inst* t;
    Inst* o;
    Inst* x[2];
};
static void narrow_truncated_arith(Function& f, Vec<Narrowed>& done) {
    auto slot = [](Inst* i) -> Inst** {
        bool narrow_store = i->op == Op::Store && (i->mem == Ty::I8 || i->mem == Ty::I16 || i->mem == Ty::I32);
        Inst** at = i->op == Op::Trunc && i->ty == Ty::I32 ? i->ops.data() : narrow_store ? i->ops.data() + 1 : nullptr;
        if (!at) return nullptr;
        const Inst* o = *at;
        bool op = o->op == Op::Add || o->op == Op::Sub || o->op == Op::Mul || o->op == Op::And || o->op == Op::Or
            || o->op == Op::Xor;
        if (!op || o->ty != Ty::I64 || o->block != i->block || o->ops.size() != 2) return nullptr;
        for (const Inst* x : o->ops)
            if (x->is_const() || ((x->op == Op::ZExt || x->op == Op::SExt) && x->ops[0]->ty == Ty::I32)) return at;
        for (int k = 0; k < 2; ++k)
            if (o->ops[k]->op == Op::Phi && o->ops[k]->block == i->block && o->ops[1 - k]->block != i->block
                && o->ops[1 - k]->block->terminator())
                return at;
        return nullptr;
    };
    auto has_self_edge = [](const Block* b) { return contains(b->succs, b); };
    bool any = false;
    for (const Block* b : f.blocks)
        if (has_self_edge(b))
            for (Inst* i : b->insts) any |= slot(i) != nullptr;
    if (!any) return;
    Vec<u32> uses;
    count_operand_uses(f, uses);
    for (Block* b : f.blocks) {
        if (!has_self_edge(b)) continue;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* t = b->insts[k];
            Inst** at = slot(t);
            if (!at || uses[(*at)->id] != 1) continue;
            Inst* o = *at;
            usize before = b->insts.size();
            IRBuilder ib = IRBuilder(f).at_index(b, k);
            Inst* x[2];
            for (int j = 0; j < 2; ++j) {
                Inst* v = o->ops[j];
                x[j] = v->is_const() ? ib.constant(Ty::I32, v->imm)
                     : (v->op == Op::ZExt || v->op == Op::SExt) && v->ops[0]->ty == Ty::I32 ? v->ops[0]
                     : v->block != b && v->block->terminator()
                         ? IRBuilder(f).before_terminator(v->block).make(Op::Trunc, Ty::I32, {v})
                         : ib.make(Op::Trunc, Ty::I32, {v});
            }
            if (t->op == Op::Trunc) {
                t->op = o->op;
                set_operands(t, {x[0], x[1]});
            } else {
                set_operand(t, usize(at - t->ops.data()), ib.make(o->op, Ty::I32, {x[0], x[1]}));
            }
            k += b->insts.size() - before;
            done.push_back({b, b->preds.size(), t, o, {x[0], x[1]}});
        }
    }
    for (const Narrowed& n : done) n.b->erase_inst(n.o);
}
static void undo_narrowing(const Vec<Narrowed>& done) {
    for (const Narrowed& n : done) {
        if (n.b->preds.size() != n.preds) continue;
        bool live = true;
        for (const Inst* x : n.o->ops)
            live &= contains(x->block->insts, x);
        const Inst* w = n.t->op == Op::Store ? n.t->ops[1] : n.t;
        for (usize j = 0; j < 2; ++j)
            live &= w->ops.size() == 2 && w->ops[j] == n.x[j]
                 && (n.x[j]->op != Op::Trunc || n.x[j]->ops[0] == n.o->ops[j]);
        if (!live) continue;
        n.b->insert_at(n.b->index_of(n.t), n.o);
        if (n.t->op == Op::Store) {
            set_operand(n.t, 1, n.o);
        } else {
            n.t->op = Op::Trunc;
            set_operands(n.t, {n.o});
        }
    }
}

struct RecordRewrite {
    Vec<Pair<Inst*, Inst>> saved;
    Vec<Inst*> orig, added, pre_made;
    Vec<const Inst*> tri;
};
static Inst* record_root(Inst* a, const CountedLoop& c, i64* k, i64* stride, Inst** row = nullptr) {
    i64 off = 0;
    while (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const()) off += a->ops[1]->imm, a = a->ops[0];
    if (a->op != Op::Add || a->ty != Ty::I64) return nullptr;
    Inst* rx = nullptr;
    auto step = [&](const Inst* x) -> i64 {
        if (x->ops.size() != 2 || !x->ops[1]->is_const()) return 0;
        if (x->op == Op::Shl && x->ops[0] == c.iv && x->ops[1]->imm == 2) return 4;
        if (x->op != Op::Mul || x->ops[1]->imm != 3) return 0;
        const Inst* y = x->ops[0];
        if (y == c.iv) return 3;
        if (y->op != Op::Add || y->ty != Ty::I64 || y->block != c.body) return 0;
        for (int s = 0; s < 2; ++s)
            if (y->ops[s] == c.iv && y->ops[1 - s]->block != c.body)
                return rx = y->ops[1 - s], 3;
        return 0;
    };
    i64 s0 = step(a->ops[0]), s1 = step(a->ops[1]);
    Inst* root = s0 ? a->ops[1] : s1 ? a->ops[0] : nullptr;
    if (!root || root->block == c.body) return nullptr;
    while (root->op == Op::Add && root->ops[1]->is_const()) off += root->ops[1]->imm, root = root->ops[0];
    *k = off, *stride = s0 ? s0 : s1;
    if (row) *row = rx;
    return off >= 0 && off < *stride ? root : nullptr;
}
static bool rewrite_byte_records(Function& f, const CountedLoop& c, RecordRewrite& rw) {
    Block* b = c.body;
    struct Group {
        Inst* root;
        i64 stride;
        Inst* row = nullptr;
        Inst* load = nullptr;
        Inst* last_load = nullptr;
        Inst* stores[4] = {};
        u8 loaded = 0;
    };
    Vec<Group> gs;
    u8 stored_offsets = 0;
    bool other = false;
    auto group = [&](Inst* r, i64 stride) -> Group* {
        for (Group& g : gs)
            if (g.root == r) return g.stride == stride ? &g : nullptr;
        return gs.push_back({r, stride}), &gs.back();
    };
    for (Inst* i : b->insts) {
        if (i->op == Op::Call || i->op == Op::Syscall || i->op == Op::MemCopy || i->op == Op::VMem) return false;
        if (i->op != Op::Load && i->op != Op::Store) continue;
        i64 k, stride;
        Inst* row;
        Inst* r = record_root(i->ops[0], c, &k, &stride, &row);
        if (!r || i->mem != Ty::I8 || (i->op == Op::Load && (i->mem_signed || i->ty != Ty::I32))) {
            other = true;
            continue;
        }
        Group* g = group(r, stride);
        if (!g || (g->load && g->row != row)) return false;
        g->row = row;
        if (i->op == Op::Load) {
            if (stored_offsets >> k & 1) return false;
            if (!g->load) g->load = i;
            g->last_load = i;
            g->loaded |= u8(1 << k);
        } else {
            if (g->stores[k] || stride == 3) return false;
            g->stores[k] = i, stored_offsets |= u8(1 << k);
        }
    }
    bool any_store = false, any_tri = false;
    for (const Group& g : gs) {
        bool st = g.stores[0] || g.stores[1] || g.stores[2] || g.stores[3];
        if (g.stride == 3) {
            if (g.loaded != 7) return false;
            for (auto it = find(b->insts, g.load); *it != g.last_load; ++it)
                if ((*it)->op == Op::Store) return false;
            any_tri = true;
            continue;
        }
        if (other || (st && !(g.stores[0] && g.stores[1] && g.stores[2] && g.stores[3]))) return false;
        if (!st && g.loaded != 15) return false;
        any_store |= st;
    }
    if (!any_store && !any_tri) return false;
    rw.orig = b->insts;
    IRBuilder ib(f);
    auto add = [&](const Inst* at, Op op, Ty t, InitList<Inst*> ops) {
        Inst* x = ib.before(at).make(op, t, ops);
        rw.added.push_back(x);
        return x;
    };
    auto record_addr = [&](const Inst* at, Inst* root, i64 stride) {
        Inst* j = stride == 4 ? add(at, Op::Shl, Ty::I64, {c.iv, ib.entry_const(Ty::I64, 2)})
                              : add(at, Op::Mul, Ty::I64, {c.iv, ib.entry_const(Ty::I64, 3)});
        return add(at, Op::Add, Ty::I64, {root, j});
    };
    for (Group& g : gs) {
        if (g.load) {
            Inst* root = g.root;
            if (g.row) {
                IRBuilder pb = IRBuilder(f).before_terminator(c.pre);
                rw.pre_made.push_back(pb.make(Op::Mul, Ty::I64, {g.row, ib.entry_const(Ty::I64, 3)}));
                root = pb.make(Op::Add, Ty::I64, {root, rw.pre_made.back()});
                rw.pre_made.push_back(root);
            }
            Inst* w = add(g.load, Op::Load, Ty::I32, {record_addr(g.load, root, g.stride)});
            w->mem = Ty::I32;
            if (g.stride == 3) rw.tri.push_back(w);
            for (Inst* i : rw.orig) {
                i64 k, stride;
                if (i->op != Op::Load || i->mem != Ty::I8 || i->mem_signed || i->ty != Ty::I32
                    || record_root(i->ops[0], c, &k, &stride) != g.root)
                    continue;
                rw.saved.push_back({i, *i});
                Inst* x = k == 1 || k == 2 ? add(i, Op::Shr, Ty::I32, {w, ib.entry_const(Ty::I32, 8 * k)}) : w;
                i->mem = Ty::None, i->tbaa = 0, i->boolean = false;
                i->op = k == 3 ? Op::Shr : Op::And;
                set_operands(i, {x, ib.entry_const(Ty::I32, k == 3 ? 24 : 255)});
            }
        }
        if (!g.stores[0]) continue;
        Inst* last = g.stores[0];
        for (Inst* x : g.stores)
            if (b->index_of(x) > b->index_of(last)) last = x;
        const Inst* at = last;
        i64 bits = 0;
        Inst* v = nullptr;
        for (i64 k = 0; k < 4; ++k) {
            Inst* x = g.stores[k]->ops[1];
            if (x->is_const()) {
                bits |= (x->imm & 255) << (8 * k);
                continue;
            }
            if (k < 3) x = add(at, Op::And, Ty::I32, {x, ib.entry_const(Ty::I32, 255)});
            if (k) x = add(at, Op::Shl, Ty::I32, {x, ib.entry_const(Ty::I32, 8 * k)});
            v = v ? add(at, Op::Or, Ty::I32, {v, x}) : x;
        }
        if (bits) v = v ? add(at, Op::Or, Ty::I32, {v, ib.entry_const(Ty::I32, bits)}) : ib.entry_const(Ty::I32, bits);
        Inst* a = record_addr(at, g.root, 4);
        for (Inst* x : g.stores)
            if (x != last) b->erase_inst(x);
        rw.saved.push_back({last, *last});
        set_operands(last, {a, v ? v : ib.entry_const(Ty::I32, 0)});
        last->mem = Ty::I32, last->tbaa = 0;
    }
    for (bool more = true; more;) {
        more = false;
        for (usize k = b->insts.size(); k-- > 0;) {
            Inst* x = b->insts[k];
            if (x->op != Op::Add && x->op != Op::Mul && x->op != Op::Shl) continue;
            if (!any_inst(f, [x](const Inst* u) { return contains(u->ops, x); }))
                b->erase_at(k), more = true;
        }
    }
    return true;
}
static void undo_byte_records(Block* b, RecordRewrite& rw, bool vectorized) {
    for (auto& [x, old] : rw.saved) *x = old, touch(x);
    for (usize k = rw.pre_made.size(); !vectorized && k-- > 0;) rw.pre_made[k]->block->erase_inst(rw.pre_made[k]);
    auto in = [](const Vec<Inst*>& v, const Inst* x) { return contains(v, x); };
    Vec<Inst*> now = b->insts;
    b->set_insts(rw.orig);
    usize phis = b->count_leading(Op::Phi);
    for (Inst* x : now) {
        if (in(rw.orig, x) || in(rw.added, x)) continue;
        usize at = x->op == Op::Phi ? phis++ : b->insts.size() - 1;
        for (usize k = phis; k < at; ++k)
            if (contains(b->insts[k]->ops, x)) at = k;
        b->insert_at(at, x);
    }
    rw = {};
}

bool vectorize_byte_row(Function& f, Block* b) { return SadVectorizer(f, false).run_block(b); }
Inst* abs_source(Inst* i, bool f32) {
    Inst* pieces[5];
    return FloatVectorizer::abs_source(i, f32, pieces);
}
int select_minmax(const Inst* i) { return IntVectorizer::select_minmax(i); }
bool vectorize_records(Function& f) { return RecordVectorizer(f).run(); }

[[gnu::noinline]] static bool vectorize_wide_sums(Function& f) {
    return IntVectorizer::any_wide_sum(f) && IntVectorizer(f, true).run_wide_sums();
}

static bool copy_floats_as_ints(Function& f) {
    auto fp = [](Ty t) { return t == Ty::F32 || t == Ty::F64; };
    UseTable uses;
    bool changed = false;
    for (Block* b : f.blocks) {
        if (!contains(b->succs, b)) continue;
        bool any = false, only = true;
        for (const Inst* i : b->insts) {
            if (i->op == Op::Load && fp(i->mem))
                any = true, only &= !uses.outside(f, i) && none_of(b->insts, [&](const Inst* u) {
                    return contains(u->ops, i) && !(u->op == Op::Store && u->mem == i->mem && u->ops[1] == i && u->ops[0] != i);
                });
            else if (i->op == Op::Store && fp(i->mem)) only &= i->ops[1]->op == Op::Load && i->ops[1]->block == b && i->ops[1]->mem == i->mem;
            else only &= !fp(i->ty);
        }
        CountedLoop c;
        if (!any || !only || !counted_loop(b, c) || none_of(b->insts, [&](const Inst* i) {
                return (i->op == Op::Load || i->op == Op::Store) && !decompose(i->ops[0], c.iv, b).fwd(i->mem == Ty::F32 ? 2 : 3);
            }))
            continue;
        changed = true;
        for (Inst* i : b->insts)
            if ((i->op == Op::Load || i->op == Op::Store) && fp(i->mem)) {
                i->mem = i->mem == Ty::F32 ? Ty::I32 : Ty::I64;
                if (i->op == Op::Load) i->ty = i->mem;
                touch(i);
            }
    }
    return changed;
}

bool vectorize_loops(Function& f, bool avx2, bool zmm, bool fma, bool size, const Module* m) {
    if (f.rpo_epoch == f.cfg_epoch) {
        auto near = [](const Block* h, const Block* l) {
            return any_of(h->succs, [&](const Block* x) {
                return x == l || contains(x->succs, l);
            });
        };
        if (none_of(f.blocks, [&](const Block* b) {
                return any_of(b->succs, [&](const Block* s) {
                    return s->rpo <= b->rpo && (s == b || (s->preds.size() == 2 && near(s, b)));
                });
            }))
            return false;
    }
    if constexpr (!target_has_vec128_int) return FloatVectorizer(f, false, false, false).run();
    if (target_has_neon && f.c_runtime) return FloatVectorizer(f, false, false, false).run();
    i32 id0 = f.next_id;
    Vec<Narrowed> narrowed;
    narrow_truncated_arith(f, narrowed);
    if (avx2 && !zmm) {
        usize calls = 0;
        bool ymm = false;
        for (const Inst* i : insts_of(f)) calls += i->op == Op::Call, ymm |= i->ty == Ty::V256;
#if FTLC_CUDA
        if (!ymm && calls > 64) {
            compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
            usize repeated = 0;
            for (const Block* b : f.blocks)
                if (b->loop_depth) repeated += usize(std::ranges::count(b->insts, Op::Call, &Inst::op));
            avx2 = repeated <= 64;
        }
#else
        if (!ymm && calls > 64) avx2 = false;
#endif
    }

    bool retyped = target_has_neon && copy_floats_as_ints(f);
    bool merged = merge_duplicate_phis(f);
    const Vec<Pair<Inst*, Inst*>> pointer_tests = pointer_latch_tests(f);
    merged |= !pointer_tests.empty();
    merged |= merge_second_counters(f);
    merged |= offset_latch_tests(f);
    merged |= select_index_loads(f);
    if (avx2) merged |= choose_addends(f);
    if (merged) eliminate_dead_code(f);
    Vec<Block*> byte_rest;
    Vec<RestLoop> rest, float_rest;
    bool float_changed = FloatVectorizer(f, avx2, zmm, fma, target_has_neon && !size ? &float_rest : nullptr).run();
    bool pattern_changed = SadVectorizer(f, avx2).run();
    if (avx2 && !size) pattern_changed |= vectorize_permutations(f);
    if (target_has_neon && !size) pattern_changed |= RecordVectorizer(f).run();
    if (avx2) pattern_changed |= InterleaveVectorizer(f).run();
    if (avx2 && !size) pattern_changed |= vectorize_wide_sums(f);
    const int lanes = avx2 && !size ? lane_candidates(f) : 0;
    if (lanes & 1) pattern_changed |= vectorize_lanes(f, m, true);
    if (avx2 && !size && pattern_changed) IntVectorizer(f, true).run_reduction_rests();
    Vec<RestLoop>* rests = target_has_neon && !size ? &rest : nullptr;
#if defined(FTL_ARCH_A64)
    pattern_changed |= ByteReducer(f, size ? nullptr : &byte_rest).run();
#endif
    const int wide = avx2 ? 1 + (m && (isa_of(m->isa, f) & Avx512)) : 0;
    IntVectorizer ints(f, wide, size, rests);
    bool put_off = false;
    if (lanes) ints.put_off = &put_off;
    bool int_changed = ints.run();
    if (target_has_x86_vector_ops) int_changed |= SearchVectorizer(f, avx2).run();
    if (lanes && vectorize_lanes(f, m, false)) int_changed = true, IntVectorizer(f, true).run_reduction_rests();
    if (put_off) int_changed |= IntVectorizer(f, wide).run();
    {
        Optional<IntVectorizer> iv;
        UseTable ut;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            Block* x = f.blocks[bi];
            SelfCounter sc;
            if (!self_counted_loop(x, sc)
                || any_of(x->insts, [](const Inst* i) { return i->op == Op::Call; }))
                continue;
            LoopRewriteUndo dl;
            Inst* ahead = nullptr;
            Vec<Pair<Inst*, usize>> read;
            for (Inst* u : x->insts)
                for (usize k = 0; target_has_neon && k < u->ops.size(); ++k)
                    if (u->ops[k] == sc.i1 && u != sc.cmp && u != sc.i) read.push_back({u, k});
            if (!read.empty()) {
                ahead = IRBuilder(f).before(sc.i1).make(Op::Add, Ty::I32, {sc.i, sc.i1->ops[1]});
                for (auto [u, k] : read) set_operand(u, k, ahead);
                ut.invalidate();
            }
            auto restore = [&] {
                if (!ahead) return;
                for (auto [u, k] : read) set_operand(u, k, sc.i1);
                x->erase_inst(ahead);
                ut.invalidate();
            };
            if (!down_counted_loop(f, x, sc, dl) && !widen_constant_counter(f, x, sc, dl)
                && !index_counted_loop(f, x, sc, dl, ut)) {
                restore();
                continue;
            }
            if (!iv) iv.emplace(f, wide, size, rests);
            if (iv->run_block(x) || (avx2 && !size && vectorize_lanes(f, m, x))
                || FloatVectorizer(f, avx2, zmm, fma, target_has_neon && !size ? &float_rest : nullptr).run_block(x))
                int_changed = true, ut.invalidate();
            else undo_loop_rewrite(dl), restore();
        }
    }
    {
        Optional<IntVectorizer> iv;
        RecordRewrite rw;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            CountedLoop c;
            if (!counted_loop(f.blocks[bi], c) || c.step != 1 || c.iv->ty != Ty::I64 || !rewrite_byte_records(f, c, rw))
                continue;
            if (!iv) iv.emplace(f, wide, size, rests);
            bool vectorized = iv->run_tri_block(c.body, rw.tri);
            int_changed |= vectorized;
            undo_byte_records(c.body, rw, vectorized);
        }
    }
    if (target_has_neon && !size) {
        Vec<u8> arm;
        FlatLoop fl;
        Optional<FloatVectorizer> fv;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            Block* h = f.blocks[bi];
            if (h->preds.size() != 2 || h->succs.size() != 2 || !is_fcompare(h->terminator()->ops[0]->op)
                || !flatten_loop(f, h, fl, arm))
                continue;
            bool vectorized = false;
            if (fl.tins.size() + fl.eins.size() <= 8) {
                if (!fv) fv.emplace(f, false, false, false);
                vectorized = fv->run_flat(fl.h, {&arm, fl.cond, nullptr, nullptr});
            }
            unflatten_loop(fl, arm);
            float_changed |= vectorized;
        }
    }
    if (avx2) {
        Vec<u8> arm;
        FlatLoop fl;
        ValueChain vc;
        bool unchained = false;
        Optional<IntVectorizer> iv;
        Optional<FloatVectorizer> fv;
        for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
            if (f.blocks[bi]->preds.size() != 2 || f.blocks[bi]->succs.size() != 2) continue;
            bool chained = unchain_value_test(f, f.blocks[bi], vc);
            if (!flatten_loop(f, f.blocks[bi], fl, arm)) {
                if (chained) rechain_value_test(f, vc);
                continue;
            }
            bool vectorized = false;
            FlatArms arms{&arm, fl.cond, fl.cond2, fl.cond2 ? fl.br->ops[0] : nullptr};
            if (fl.cond->op < Op::FEq || fl.cond->op > Op::FGe) {
                if (!iv) iv.emplace(f, wide, size);
                vectorized = iv->run_flat(fl.h, arms);
            } else if (!zmm) {
                if (!fv) fv.emplace(f, true, false, fma);
                vectorized = fv->run_flat(fl.h, arms);
            }
            unflatten_loop(fl, arm);
            int_changed |= vectorized;
            if (chained && !vectorized) rechain_value_test(f, vc);
            unchained |= chained && vectorized;
        }
        if (unchained) remove_unreachable(f);
    }
    if (!rest.empty() || !byte_rest.empty() || !float_rest.empty()) {
        merge_loop_entries(f);
        for (const RestLoop& r : float_rest) FloatVectorizer(f, false, false, false, nullptr, &r).run_block(r.body);
#if defined(FTL_ARCH_A64)
        for (Block* b : byte_rest) ByteReducer(f, nullptr, 1).run_block(b);
        if (!byte_rest.empty()) merge_loop_entries(f);
        const RestLoop last{};
        for (Block* b : byte_rest) IntVectorizer(f, false, false, nullptr, &last).run_block(b);
#endif
        for (const RestLoop& r : rest) IntVectorizer(f, false, size, nullptr, &r).run_block(r.body);
    }
    for (auto [cmp, bound] : pointer_tests)
        if (cmp->block->preds.size() == 2) cmp->op = Op::Ult, set_operand(cmp, 1, bound);
    if (!narrowed.empty()) {
        undo_narrowing(narrowed);
        eliminate_dead_code(f);
    }
    bool changed = float_changed || int_changed || pattern_changed || merged || retyped || !narrowed.empty();
    for (Block* e = f.blocks[0]; !changed && !e->insts.empty() && e->insts[0]->op == Op::Const && e->insts[0]->id >= id0;)
        e->erase_at(0);
    return changed;
}

}

namespace Ftl::IR {

bool align_fill_loops(Function& f) {
    bool changed = false;
    for (usize bi = 0, nb = f.blocks.size(); bi < nb; ++bi) {
        Block* b = f.blocks[bi];
        CountedLoop c;
        if (!b->vector_loop || !self_loop(b, c, false) || b->insts.size() > 10) continue;
        Inst* cmp = b->terminator()->ops[0];
        if ((cmp->op != Op::Slt && cmp->op != Op::Ult) || cmp->block != b
            || (!cmp->ops[1]->is_const() && cmp->ops[1]->block == b))
            continue;
        Inst* next = cmp->ops[0];
        if (next->op != Op::Add || next->block != b || !next->ops[1]->is_const()) continue;
        Inst* j = next->ops[0];
        if (j->op != Op::Phi || j->block != b || j->ops[c.back_idx] != next || j->ty != Ty::I64) continue;
        Inst* store = nullptr;
        i64 copies = 0;
        bool ok = true;
        for (Inst* i : b->insts)
            if (i->op == Op::Store) ++copies, store = store ? store : i;
            else if (i != b->terminator()) ok &= i->op == Op::Phi ? i == j : is_pure(i->op);
        if (!ok || !store || !is_vec_ty(store->mem) || store->ops[1]->block == b) continue;
        i64 bytes = ty_size(store->mem), step = next->ops[1]->imm;
        Inst* a = store->ops[0];
        auto is_a = [&](const Inst* x) {
            return x == a || (x->op == Op::Add && x->ops[0] == a->ops[0] && x->ops[1] == a->ops[1]);
        };
        i64 copy = 0;
        for (Inst* i : b->insts) {
            if (i->op != Op::Store) continue;
            Inst* x = i->ops[0];
            ok &= i->mem == store->mem && i->ops[1] == store->ops[1]
                && (copy == 0 ? x == a
                              : x->op == Op::Add && is_a(x->ops[0]) && x->ops[1]->is_const()
                                    && x->ops[1]->imm == copy * bytes);
            ++copy;
        }
        if (!ok) continue;
        if (a->op != Op::Add || a->block != b || a->ops[0]->block == b) continue;
        Inst* idx = a->ops[1];
        i64 k = 0;
        if (idx->op == Op::Shl && idx->block == b && idx->ops[0] == j && idx->ops[1]->is_const()) k = idx->ops[1]->imm;
        else if (idx != j) continue;
        if (k < 0 || k > 3 || step << k != copies * bytes) continue;
        Inst* rest = b->succs[1]->terminator();
        if (!rest || rest->op != Op::CondBr || rest->ops[0]->op != cmp->op || rest->ops[0]->ops[0] != next) continue;
        Inst *n = rest->ops[0]->ops[1], *l = cmp->ops[1];
        bool in_range = n->is_const() && l->is_const() ? l->imm <= n->imm - (step - 1)
                                                         : l->op == Op::Add && l->ops[0] == n && l->ops[1]->is_const()
                                                               && l->ops[1]->imm <= -(step - 1);
        Inst* start = j->ops[c.pre_idx];
        if (!in_range || !start->is_const() || !n->is_const() || const_span(start, n) < (64 * bytes) >> k) continue;
        if (a->ops[0]->op == Op::Alloca && a->ops[0]->align() >= bytes && ((start->imm << k) & (bytes - 1)) == 0)
            continue;
        IRBuilder ib = IRBuilder(f).before_terminator(dedicated_preheader(f, b, c.pre));
        auto c64 = [&](i64 v) { return ib.constant(Ty::I64, v); };
        Inst* first = ib.make(Op::Add, Ty::I64, {a->ops[0], k ? ib.make(Op::Shl, Ty::I64, {start, c64(k)}) : start});
        ib.store(store->mem, first, store->ops[1]);
        Inst* skip = ib.make(Op::Sub, Ty::I64, {c64(bytes), ib.make(Op::And, Ty::I64, {first, c64(bytes - 1)})});
        Inst* j0 = ib.make(Op::Add, Ty::I64, {start, k ? ib.make(Op::Shr, Ty::I64, {skip, c64(k)}) : skip});
        set_operand(j, c.pre_idx, ib.select(ib.cmp(cmp->op, j0, cmp->ops[1]), j0, start));
        changed = true;
    }
    return changed;
}

}
