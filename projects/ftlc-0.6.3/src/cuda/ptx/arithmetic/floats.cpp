// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool is_exact() { return !Cuda::function_rules.ftz && !Cuda::function_rules.fast_math; }

static Inst* make_float(IRBuilder& ib, Ty ty, f64 v) {
    Inst* c = ib.make(Op::FConst, ty);
    c->fimm = v;
    return c;
}

static bool constant_roots(Function& f) {
    if (!is_exact()) return false;
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::FSqrt || i->ops[0]->op != Op::FConst || !(i->ops[0]->fimm >= 0)) continue;
        const f64 x = i->ops[0]->fimm;
        become_fconst(i, i->ty == Ty::F32 ? f64(std::sqrt(f32(x))) : std::sqrt(x));
        any = true;
    }
    return any;
}

static bool no_differences(Function& f) {
    bool any = false;
    Signs signs(f);
    for (Inst* i : insts_of(f))
        if (i->op == Op::FSub && i->ops[0] == i->ops[1] && float_range(i->ops[0], i->block, signs).known)
            set_form(i, Op::FConst, {}), i->fimm = 0, any = true;
    return any;
}

static Vec<Inst*> safe_roots(Function& f) {
    Vec<Inst*> found, quotients;
    if (!is_exact()) return found;
    for (Inst* i : insts_of(f)) {
        if (i->op == Op::FSqrt && i->ty == Ty::F32) found.push_back(i);
        if (i->op == Op::FDiv && i->ops[1]->op == Op::FConst && i->ops[0]->op != Op::FConst) quotients.push_back(i);
    }
    if (found.empty() && quotients.empty()) return found;
    Signs signs(f);
    for (Inst* i : quotients) i->imm = float_range(i->ops[0], i->block, signs).tame();
    erase_if(found, [&](const Inst* i) {
        const FloatRange r = float_range(i->ops[0], i->block, signs);
        return !r.known || r.lo < 0x1p-90;
    });
    return found;
}

static bool spell_roots(Function& f, const Vec<Inst*>& found) {
    static Function* const estimate = pure_device_function("ptx root of a reciprocal",
        "ptx:rsqrt.approx.ftz.f32 %0, %1;", Ty::F32, {Ty::F32});
    for (Inst* i : found) {
        Inst* x = i->ops[0];
        IRBuilder ib = IRBuilder(f).before(i);
        Inst* y = ib.make(Op::Call, Ty::F32, {x});
        y->callee = estimate;
        Inst* half = make_float(ib, Ty::F32, 0.5);
        Inst *s = ib.make(Op::FMul, Ty::F32, {x, y}), *h = ib.make(Op::FMul, Ty::F32, {y, half});
        Inst* e = ib.make(Op::FFma, Ty::F32, {ib.make(Op::FNeg, Ty::F32, {s}), s, x});
        set_form(i, Op::FFma, {e, h, s});
    }
    return !found.empty();
}

static bool strides_by_grid(const Inst* v, int depth = 0) {
    if (v->op == Op::Call) return v->callee && v->callee->name.starts_with("%nct");
    const bool passes = v->op == Op::Mul || v->op == Op::Shl || v->op == Op::SExt || v->op == Op::ZExt
        || v->op == Op::Add;
    return passes && depth < 6 && any_of(v->ops, [&](const Inst* o) { return strides_by_grid(o, depth + 1); });
}

class ReciprocalSharer {
   public:
    explicit ReciprocalSharer(Function& f) : f_(f) {}
    bool run() {
        Vec<Inst*> all;
        for (Inst* i : insts_of(f_))
            if (is_wanted(i)) all.push_back(i);
        if (all.empty()) return false;
        number_blocks(f_);
        compute_rpo(f_);
        Signs signs(f_);
        signs_ = &signs;
        for (const Inst* i : all)
            facts_[i] = {float_range(i->ops[0], i->block, signs).tame(),
                float_range(i->ops[1], i->block, signs).apart()};
        find_loops();
        bool any = false;
        for (Block* b : Vec<Block*>(f_.blocks))
            if (b->rpo >= 0 && any_of(b->insts, is_wanted)) {
                any |= divide_straight(b);
                any |= divide_with_branches(b);
            }
        if (any) number_blocks(f_);
        return any;
    }

   private:
    struct Reciprocal {
        Inst* r = nullptr;
        Inst* good = nullptr;
        Inst* zero = nullptr;
    };
    struct Made {
        const Inst* d;
        const Block* pre;
        Reciprocal r;
    };
    struct Fact {
        bool tame = false;
        bool apart = false;
    };
    Function& f_;
    Signs* signs_ = nullptr;
    Vec<SimpleLoop> loops_;
    UnorderedMap<const Inst*, Fact> facts_;
    Vec<Made> before_, straight_;
    UnorderedMap<const Inst*, Reciprocal> here_;

    static bool is_wanted(const Inst* i) {
        return i->op == Op::FDiv && (i->ty == Ty::F64 || (i->ty == Ty::F32 && is_exact()))
            && i->ops[1]->op != Op::FConst;
    }

    static bool has_long_steps(const SimpleLoop& l) {
        for (const Inst* p : l.h->phis()) {
            const Inst* n = l.next(p);
            if (n->op != Op::Add) continue;
            const Inst *a = n->ops[0], *b = n->ops[1];
            if (a == p && (strides_by_grid(b) || (b->is_const() && std::abs(b->imm) >= 32))) return true;
            if (b == p && strides_by_grid(a)) return true;
        }
        return false;
    }
    void find_loops() {
        for (Block* h : f_.blocks) {
            SimpleLoop l;
            if (!l.find(h) || has_long_steps(l)) continue;
            l.find_body(f_);
            loops_.push_back(std::move(l));
        }
        stable_sort(loops_, {}, [](const SimpleLoop& l) { return l.body.size(); });
    }
    static bool within(const SimpleLoop& l, const Block* b) {
        return usize(b->id) < l.in.size() && l.in[usize(b->id)];
    }
    Block* outside(const Block* at, const Inst* d) const {
        Block* to = nullptr;
        for (const SimpleLoop& l : loops_) {
            if (!within(l, at)) continue;
            if (!d->block || within(l, d->block)) break;
            to = l.pre;
        }
        return to;
    }
    void replace_in_loops(const Block* b, Block* tail, const Block* slow) {
        for (SimpleLoop& l : loops_) {
            if (l.pre == b) l.pre = tail;
            if (!within(l, b)) continue;
            l.in.resize(usize(max(tail->id, slow->id)) + 1, 0);
            l.in[usize(tail->id)] = l.in[usize(slow->id)] = 1;
        }
    }

    bool is_tame(const Inst* division) const {
        const auto p = facts_.find(division);
        return was_int(division->ops[0]) || (p != facts_.end() && p->second.tame);
    }
    bool is_apart(const Inst* division) const {
        const auto p = facts_.find(division);
        return p != facts_.end() && p->second.apart;
    }
    static bool was_int(const Inst* a, bool scaled = false) {
        if (a->op == Op::FConst) return std::abs(a->fimm) >= 0x1p-60 && std::abs(a->fimm) <= 0x1p60;
        if (a->op == Op::SIToF || a->op == Op::UIToF) return a->ops[0]->ty == Ty::I32;
        if (a->op != Op::FMul || scaled) return false;
        for (usize s = 0; s < 2; ++s) {
            const Inst *c = a->ops[s], *x = a->ops[1 - s];
            if (c->op != Op::FConst || !(c->fimm >= 0x1p-25 && c->fimm <= 0x1p25)) continue;
            if (x->op != Op::FConst && was_int(x, true)) return true;
        }
        return false;
    }
    static const Inst* int_of(const Inst* d) {
        if (d->op == Op::FConst || !was_int(d)) return nullptr;
        if (d->op == Op::FMul) d = d->ops[d->ops[0]->op == Op::FConst];
        return d->ops[0];
    }
    static bool is_positive(const Inst* v, int depth = 0) {
        if (depth > 6) return false;
        const auto operand = [&](usize k) { return is_positive(v->ops[k], depth + 1); };
        const auto product = [&] { return v->ops[0] == v->ops[1] || (operand(0) && operand(1)); };
        switch (v->op) {
            case Op::FConst: return v->fimm >= 0;
            case Op::FSqrt:
            case Op::FAbs:
            case Op::UIToF: return true;
            case Op::FExt:
            case Op::FTrunc: return operand(0);
            case Op::FMul: return product();
            case Op::FAdd: return operand(0) && operand(1);
            case Op::FFma: return product() && operand(2);
            case Op::FMax: return operand(0) || operand(1);
            default: return false;
        }
    }

    static Function* estimate(bool wide) {
        static Function* const made[] = {
            pure_device_function("ptx reciprocal of a float", "ptx:rcp.approx.ftz.f32 %0, %1;", Ty::F32, {Ty::F32}),
            pure_device_function("ptx reciprocal of a double", "ptx:rcp.approx.ftz.f64 %0, %1;", Ty::F64, {Ty::F64})};
        return made[wide];
    }
    static Function* remainder(bool wide) {
        static Function* const made[] = {
            pure_device_function("ptx remainder of a float", "ptx:fma.rm.f32 %0, %1, %2, %3;", Ty::F32,
                {Ty::F32, Ty::F32, Ty::F32}),
            pure_device_function("ptx remainder of a double", "ptx:fma.rm.f64 %0, %1, %2, %3;", Ty::F64,
                {Ty::F64, Ty::F64, Ty::F64})};
        return made[wide];
    }
    static Inst* upper_bits(IRBuilder& ib, Inst* v) {
        Inst* bits = ib.make(Op::Bitcast, Ty::I64, {v});
        Inst* high = ib.make(Op::Shr, Ty::I64, {bits, ib.constant(Ty::I64, 32)});
        return ib.make(Op::Trunc, Ty::I32, {high});
    }
    static Inst* near_one(IRBuilder& ib, Inst* v, Inst* zero) {
        if (v->ty == Ty::F32) {
            Inst* size = ib.make(Op::FAbs, Ty::F32, {v});
            Inst* least = ib.cmp(Op::FGe, size, make_float(ib, Ty::F32, 0x1p-62));
            if (zero) least = ib.make(Op::Or, Ty::I32, {least, ib.cmp(Op::FEq, v, zero)});
            return ib.make(Op::And, Ty::I32, {least, ib.cmp(Op::FLe, size, make_float(ib, Ty::F32, 0x1p62))});
        }
        const auto bound = [&](i32 exponent) {
            return make_float(ib, Ty::F32, f64(std::bit_cast<f32>(u32(1023 + exponent) << 20)));
        };
        Inst* high = upper_bits(ib, v);
        Inst* size = ib.make(Op::FAbs, Ty::F32, {ib.make(Op::Bitcast, Ty::F32, {high})});
        Inst* least = ib.cmp(Op::FGe, size, bound(-450));
        if (zero) {
            Inst* high_size = ib.make(Op::And, Ty::I32, {high, ib.constant(Ty::I32, INT32_MAX)});
            Inst* low = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::Bitcast, Ty::I64, {v})});
            Inst* bits = ib.make(Op::Or, Ty::I32, {high_size, low});
            if (!zero->is_const()) bits = ib.make(Op::Or, Ty::I32, {bits, zero});
            least = ib.make(Op::Or, Ty::I32, {least, ib.cmp(Op::Eq, bits, ib.constant(Ty::I32, 0))});
        }
        return ib.make(Op::And, Ty::I32, {least, ib.cmp(Op::FLe, size, bound(450))});
    }
    static Pair<Inst*, Inst*> make_reciprocal(IRBuilder& ib, Inst* d) {
        const Ty ty = d->ty;
        Inst *minus = ib.make(Op::FNeg, ty, {d}), *one = make_float(ib, ty, 1), *first = ib.make(Op::Call, ty, {d});
        first->callee = estimate(ty == Ty::F64);
        Inst* r = first;
        if (ty == Ty::F64) {
            Inst* e = ib.make(Op::FFma, ty, {minus, r, one});
            r = ib.make(Op::FFma, ty, {r, ib.make(Op::FFma, ty, {e, e, e}), r});
        }
        return {first, ib.make(Op::FFma, ty, {r, ib.make(Op::FFma, ty, {minus, r, one}), r})};
    }

    static Reciprocal straight_reciprocal(IRBuilder ib, Inst* d, bool nonzero) {
        const auto [first, r] = make_reciprocal(ib, d);
        if (nonzero) return {r};
        Inst* good = ib.cmp(Op::FNe, d, make_float(ib, d->ty, 0));
        return {ib.select(good, r, first), good};
    }
    static Reciprocal checked_reciprocal(IRBuilder ib, Inst* d, bool apart) {
        const bool wide = d->ty == Ty::F64;
        Inst* r = make_reciprocal(ib, d).second;
        Inst *good = apart && !wide ? nullptr : near_one(ib, d, nullptr), *zero = nullptr;
        if (is_positive(d)) zero = wide ? ib.constant(Ty::I32, 0) : make_float(ib, Ty::F32, 0);
        else if (wide) zero = ib.make(Op::And, Ty::I32, {upper_bits(ib, d), ib.constant(Ty::I32, INT32_MIN)});
        if (!wide) return {r, good, zero};
        Inst *ones = ib.constant(Ty::I32, 0xfffff), *high = upper_bits(ib, d);
        Inst* mantissa = ib.make(Op::And, Ty::I32, {high, ones});
        good = ib.make(Op::And, Ty::I32, {good, ib.cmp(Op::Ne, mantissa, ones)});
        return {r, good, zero};
    }

    bool divide_straight(Block* b) {
        bool any = false;
        here_.clear();
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (!is_wanted(i) || !is_tame(i)) continue;
            Inst *d = i->ops[1], *x = i->ops[0];
            const Inst* divisor = int_of(d);
            if (!is_apart(i) && !divisor) continue;
            const bool nonzero = is_apart(i) || signs_->nonzero(divisor, b);
            Block* pre = outside(b, d);
            const auto same = count_if(b->insts, [&](const Inst* o) {
                return is_wanted(o) && o->ops[1] == d && is_tame(o);
            });
            if (!nonzero && !pre && !here_.contains(d) && same < 2) continue;
            const Reciprocal r = find_straight(i, pre, nonzero);
            const Ty ty = d->ty;
            IRBuilder ib = IRBuilder(f_).before(i);
            Inst *q = ib.make(Op::FMul, ty, {x, r.r}), *minus = ib.make(Op::FNeg, ty, {d});
            Inst* rest = ib.make(Op::FFma, ty, {minus, q, x});
            if (r.good) set_form(i, Op::Select, {r.good, ib.make(Op::FFma, ty, {r.r, rest, q}), q});
            else set_form(i, Op::FFma, {r.r, rest, q});
            k = b->index_of(i), any = true;
        }
        return any;
    }
    Reciprocal find_straight(Inst* i, Block* pre, bool nonzero) {
        Inst* d = i->ops[1];
        if (!pre) {
            Reciprocal& r = here_[d];
            if (!r.r) r = straight_reciprocal(IRBuilder(f_).before(i), d, nonzero);
            return r;
        }
        for (const Made& m : straight_)
            if (m.d == d && m.pre == pre && (nonzero || m.r.good)) return m.r;
        straight_.push_back({d, pre, straight_reciprocal(IRBuilder(f_).before_terminator(pre), d, nonzero)});
        return straight_.back().r;
    }

    bool divide_with_branches(Block* b) {
        bool any = false;
        here_.clear();
        UnorderedSet<const Inst*> tried;
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (!is_wanted(i) || !tried.insert(i).second) continue;
            Inst* d = i->ops[1];
            Block* pre = outside(b, d);
            usize at = 0;
            const Vec<Inst*> group = find_group(b, k, pre, at);
            if (group.empty()) {
                k = b->index_of(i);
                continue;
            }
            Reciprocal r;
            if (pre) r = find_checked(d, pre);
            for (const Inst* o : group) {
                if (b->index_of(o) < at) --at;
                b->erase_inst(o);
            }
            Block *tail = split_block(f_, b, at), *slow = f_.new_block();
            slow->loop_depth = b->loop_depth, slow->cold = true;
            IRBuilder ib = IRBuilder(f_).at_end(b);
            if (!pre) {
                Reciprocal& h = here_[d];
                if (!h.r) h = checked_reciprocal(ib, d, is_apart(i));
                r = h;
            }
            divide_group(ib, group, d, r, tail, slow);
            replace_in_loops(b, tail, slow);
            any = true;
            b = tail, k = group.size() - 1;
        }
        return any;
    }
    Reciprocal find_checked(Inst* d, Block* pre) {
        for (const Made& m : before_)
            if (m.d == d && m.pre == pre) return m.r;
        before_.push_back({d, pre, checked_reciprocal(IRBuilder(f_).before_terminator(pre), d, false)});
        return before_.back().r;
    }

    bool gains(const Vec<Inst*>& group, const Block* pre) const {
        const Inst *i = group[0], *d = i->ops[1];
        const bool wide = i->ty == Ty::F64;
        usize cost = pre || here_.contains(d) ? 0 : wide ? 12 : 5;
        if (!is_apart(i) || wide || pre) cost += 3;
        for (const Inst* o : group) {
            cost += 3;
            if (!is_tame(o)) cost += is_positive(d) || wide ? 4 : 3;
        }
        return cost < (wide ? 17 : 10) * group.size();
    }
    Vec<Inst*> find_group(Block* b, usize k, const Block* pre, usize& at) {
        Vec<Inst*> all, group;
        const Inst* d = b->insts[k]->ops[1];
        for (usize j = k; j < b->insts.size(); ++j)
            if (Inst* o = b->insts[j]; is_wanted(o) && o->ops[1] == d) all.push_back(o);
        if (!gains(all, pre)) return {};
        const auto reads_result = [&](const Inst* i) {
            return any_of(i->ops, [&](const Inst* o) { return contains(all, o); });
        };
        for (at = k + 1; at < b->insts.size() - 1 && !reads_result(b->insts[at]);) ++at;
        for (Inst* o : all)
            if (raise(o->ops[0], b, at, all, 0)) group.push_back(o);
        if (!gains(group, pre)) return {};
        usize last = 0;
        for (const Inst* o : group) last = max(last, b->index_of(o) + 1);
        at = min(at, last);
        return group;
    }
    static bool raise(Inst* v, Block* b, usize& at, const Vec<Inst*>& results, int depth) {
        if (contains(results, v)) return false;
        if (v->block != b || b->index_of(v) < at) return true;
        if (depth > 4) return false;
        switch (v->op) {
            case Op::Const: case Op::FConst: case Op::FAdd: case Op::FSub: case Op::FMul: case Op::FFma: case Op::FNeg:
            case Op::FAbs: case Op::SIToF: case Op::UIToF: case Op::FExt: case Op::FTrunc: case Op::Add: case Op::Sub:
            case Op::Mul: case Op::SExt: case Op::ZExt: case Op::Trunc: break;
            default: return false;
        }
        for (Inst* o : v->ops)
            if (!raise(o, b, at, results, depth + 1)) return false;
        b->erase_inst(v);
        b->insert_at(at++, v);
        return true;
    }
    void divide_group(IRBuilder& ib, const Vec<Inst*>& group, Inst* d, const Reciprocal& r, Block* tail, Block* slow) {
        const Ty ty = d->ty;
        Inst *good = r.good, *minus = ib.make(Op::FNeg, ty, {d});
        Vec<Inst*> fast, whole;
        UnorderedSet<const Inst*> tested;
        for (const Inst* o : group) {
            const bool tame = is_tame(o);
            Inst *x = o->ops[0], *q = ib.make(Op::FMul, ty, {x, r.r});
            Inst* rest = ib.make(tame ? Op::FFma : Op::Call, ty, {minus, q, x});
            if (!tame) rest->callee = remainder(ty == Ty::F64);
            fast.push_back(ib.make(Op::FFma, ty, {r.r, rest, q}));
            if (tame || !tested.insert(x).second) continue;
            Inst* t = near_one(ib, x, r.zero);
            good = good ? ib.make(Op::And, Ty::I32, {good, t}) : t;
        }
        IRBuilder in_slow = IRBuilder(f_).at_end(slow);
        for (const Inst* o : group) whole.push_back(in_slow.make(Op::FDiv, ty, {o->ops[0], d}));
        ib.branch(good, tail, slow);
        IRBuilder(f_).at_end(slow).branch(nullptr, tail);
        for (usize j = 0; j < group.size(); ++j) {
            set_form(group[j], Op::Phi, {fast[j], whole[j]});
            tail->insert_at(j, group[j]);
        }
    }
};

static bool fuse_doubles(Function& f) {
    if (!Cuda::function_rules.contract) return false;
    Vec<Inst*> twice;
    for (Inst* i : insts_of(f))
        if (i->op == Op::FAdd && i->ops[0] == i->ops[1] && is_float(i->ty)) twice.push_back(i);
    if (twice.empty()) return false;
    UseLists uses;
    uses.build(f);
    bool any = false;
    for (Inst* t : twice) {
        const auto is_sum = [&](const Inst* u) {
            return (u->op == Op::FAdd || u->op == Op::FSub) && u->ty == t->ty && u->ops[0] != u->ops[1];
        };
        if (uses.of(t).empty() || !std::ranges::all_of(uses.of(t), is_sum)) continue;
        for (Inst* u : uses.of(t)) {
            const usize k = u->ops[0] == t ? 0 : 1;
            IRBuilder ib = IRBuilder(f).before(u);
            Inst *two = make_float(ib, t->ty, u->op == Op::FSub && k == 1 ? -2.0 : 2.0), *other = u->ops[1 - k];
            if (u->op == Op::FSub && k == 0) other = ib.make(Op::FNeg, t->ty, {other});
            set_form(u, Op::FFma, {t->ops[0], two, other});
        }
        any = true;
    }
    return any;
}

}
