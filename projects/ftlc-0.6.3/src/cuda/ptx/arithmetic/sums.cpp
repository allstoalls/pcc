// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static void first_bits(Function& f) {
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Call || !i->callee || !i->callee->ptx || i->ty != Ty::I32 || i->ops.size() != 1
            || StringView(i->callee->ptx) != "ptx:clz.b32 %0, %1;")
            continue;
        const Inst* v = i->ops[0];
        if (v->op != Op::Or || !v->ops[1]->is_const() || !i32(v->ops[1]->imm)) continue;
        static Function* const first_bit = [&] {
            Function* g = arena().make<Function>(*i->callee);
            g->name = "__ftl_first_bit", g->ptx = "ptx:bfind.shiftamt.u32 %0, %1;";
            return g;
        }();
        i->callee = first_bit;
    }
}

static bool test_sign(Function& f, Inst* i) {
    if ((i->op != Op::Ugt && i->op != Op::Ule) || i->ops[0]->ty != Ty::I64 || !i->ops[1]->is_const(INT64_MAX))
        return false;
    Inst* zero = IRBuilder(f).before(i).constant(Ty::I64, 0);
    i->op = i->op == Op::Ugt ? Op::Slt : Op::Sge;
    set_operand(i, 1, zero);
    return true;
}

static bool test_bits_in_place(Function& f, Inst* i) {
    const bool takes_truth = i->op == Op::CondBr || i->op == Op::Select;
    if (!takes_truth && ((i->op != Op::Ne && i->op != Op::Eq) || !i->ops[1]->is_const(0))) return false;
    const Inst* masked = i->ops[0];
    if (masked->op == Op::Trunc && masked->ops[0]->op == Op::And) masked = masked->ops[0];
    if (masked->op != Op::And || !masked->ops[1]->is_const() || (masked->ty != Ty::I32 && masked->ty != Ty::I64))
        return false;
    const u64 mask = u64(masked->ops[1]->imm);
    if (!mask || mask >> 31) return false;
    const Inst* shifted = masked->ops[0];
    if (masked->ty == Ty::I32 && shifted->op == Op::Trunc && shifted->ops[0]->ty == Ty::I64) shifted = shifted->ops[0];
    if ((shifted->op != Op::Shr && shifted->op != Op::Sar) || !shifted->ops[1]->is_const()) return false;
    const bool wide = shifted->ty == Ty::I64;
    const i64 by = shifted->ops[1]->imm;
    const i64 low = by + std::countr_zero(mask), high = by + 63 - std::countl_zero(mask);
    if (by <= 0 || high >= (wide ? 64 : 32) || low / 32 != high / 32) return false;
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* half = shifted->ops[0];
    if (low >= 32) half = ib.make(Op::Shr, Ty::I64, {half, ib.constant(Ty::I64, 32)});
    if (wide) half = ib.make(Op::Trunc, Ty::I32, {half});
    const u32 mask_in_half = u32(mask << (by % 64) >> (low >= 32 ? 32 : 0));
    Inst* bits = ib.make(Op::And, Ty::I32, {half, ib.constant(Ty::I32, i32(mask_in_half))});
    if (takes_truth) bits = ib.cmp(Op::Ne, bits, ib.constant(Ty::I32, 0));
    else if (i->ops[1]->ty == Ty::I64) set_operand(i, 1, ib.constant(Ty::I32, 0));
    set_operand(i, 0, bits);
    return true;
}

static bool double_difference(Function& f, Inst* i) {
    if (i->op != Op::Sub || (i->ty != Ty::I64 && i->ty != Ty::I32) || !i->ops[0]->is_const()) return false;
    const Inst* shift = i->ops[1];
    if (shift->op != Op::Shl || !shift->ops[1]->is_const()) return false;
    const i64 by = shift->ops[1]->imm;
    const Inst* difference = shift->ops[0];
    if (by <= 0 || by >= 31 || difference->op != Op::Sub || !difference->ops[0]->is_const()
        || difference->ops[1]->is_const())
        return false;
    const u64 c = u64(i->ops[0]->imm) - (u64(difference->ops[0]->imm) << by);
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* shifted = ib.make(Op::Shl, i->ty, {difference->ops[1], ib.constant(shift->ops[1]->ty, by)});
    set_form(i, Op::Add, {shifted, ib.constant(i->ty, i->ty == Ty::I32 ? i64(i32(c)) : i64(c))});
    i->nsw = i->whole = i->step = false;
    return true;
}

static bool double_differences(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (test_sign(f, i) || test_bits_in_place(f, i) || double_difference(f, i)) any = true, k = b->index_of(i);
        }
    return any;
}

static void select_numbers(Function& f) {
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* i = b->insts[at];
            if ((i->op != Op::SIToF && i->op != Op::UIToF) || !is_compare(i->ops[0]->op) || i->ops[0]->ty != Ty::I32)
                continue;
            IRBuilder ib = IRBuilder(f).at(b, at);
            Inst *one = ib.make(Op::FConst, i->ty), *zero = ib.make(Op::FConst, i->ty);
            one->fimm = 1;
            set_form(i, Op::Select, {i->ops[0], one, zero});
        }
}

static bool add_negated_product(Function& f, Inst* i) {
    if (i->op != Op::Sub || i->ty != Ty::I64 || i->ops[0]->is_const()) return false;
    const Inst *p = i->ops[1], *x = p;
    i64 factor = 1;
    if ((p->op == Op::Mul || p->op == Op::Shl) && p->ops[1]->is_const()) {
        const i64 c = p->ops[1]->imm;
        x = p->ops[0], factor = p->op == Op::Mul ? c : c < 31 ? i64{1} << c : 0;
    }
    if (x->op != Op::SExt || x->ops[0]->ty != Ty::I32 || x->ops[0]->is_const() || factor <= 0 || factor > INT32_MAX)
        return false;
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* wide = ib.make(Op::SExt, Ty::I64, {x->ops[0]});
    set_form(i, Op::Add, {i->ops[0], ib.make(Op::Mul, Ty::I64, {wide, ib.constant(Ty::I64, -factor)})});
    return true;
}

static void turn_bits(Inst* i) {
    const i64 c = i->ops[0]->imm;
    if (c <= 0 || (c & (c + 1)) || known_umax(i->ops[1]) > u64(c)) return;
    set_form(i, Op::Xor, {i->ops[1], i->ops[0]});
    i->nsw = false;
}

static void negate_factors(Function& f) {
    Vec<u32> uses;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (add_negated_product(f, i)) k = b->index_near(i, k);
            if (i->op != Op::Sub || i->ty != Ty::I32) continue;
            if (i->ops[0]->is_const()) {
                turn_bits(i);
                continue;
            }
            const Inst* p = i->ops[1];
            if ((p->op != Op::Mul && p->op != Op::Shl) || !p->ops[1]->is_const() || p->block != b) continue;
            const i64 c = p->ops[1]->imm;
            if (p->op == Op::Shl && (c < 1 || c > 30)) continue;
            if (uses.empty()) count_operand_uses(f, uses);
            if (usize(p->id) >= uses.size() || uses[usize(p->id)] != 1) continue;
            Inst* minus = IRBuilder(f).entry_const(Ty::I32, wrap_to(Ty::I32, -(p->op == Op::Shl ? i64{1} << c : c)));
            k = b->index_near(i, k);
            Inst* product = IRBuilder(f).at(b, k).make(Op::Mul, Ty::I32, {p->ops[0], minus});
            set_form(i, Op::Add, {product, i->ops[0]});
            i->nsw = false;
        }
}

static bool add_small_first(Function& f) {
    auto small = [](const Inst* v) {
        return (v->op == Op::ZExt && v->ops[0]->ty == Ty::I32)
            || (v->op == Op::Shr && v->ops[1]->is_const() && v->ops[1]->imm >= 32);
    };
    auto product = [](const Inst* v) {
        return v->op == Op::Mul && v->ops[0]->op == Op::ZExt
            && (v->ops[1]->op == Op::ZExt
                || (v->ops[1]->is_const() && v->ops[1]->imm >= 0 && v->ops[1]->imm <= UINT32_MAX));
    };
    Vec<u32> uses;
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->op != Op::Add || i->ty != Ty::I64) continue;
            for (usize s = 0; s < 2; ++s) {
                Inst *sum = i->ops[s], *c = i->ops[1 - s];
                if (sum->op != Op::Add || sum->block != b || !small(c)) continue;
                const usize p = product(sum->ops[0]) ? 0 : 1;
                if (!product(sum->ops[p]) || !small(sum->ops[1 - p])) continue;
                if (uses.empty()) count_operand_uses(f, uses);
                if (uses[usize(sum->id)] != 1) continue;
                Inst* first = IRBuilder(f).at_index(b, k).make(Op::Add, Ty::I64, {sum->ops[1 - p], c});
                uses.resize(usize(f.next_id), 1);
                set_operands(i, {sum->ops[p], first});
                i->nsw = false;
                ++k, any = true;
                break;
            }
        }
    return any;
}

class Horner {
   public:
    explicit Horner(Function& f) : f_(f) {}
    bool run() {
        const auto products = count_if(listed_insts_of(f_), is_product);
        if (products < 2) return false;
        count_operand_uses(f_, uses_);
        Vec<u8> inner(uses_.size(), 0);
        for (const Inst* i : insts_of(f_)) {
            const bool shift = i->op == Op::Shl && i->ops[1]->is_const();
            if (i->ty != Ty::I64 || (i->op != Op::Add && i->op != Op::Sub && !shift)) continue;
            for (const Inst* o : i->ops)
                if (used_once(uses_, o)) inner[o->id] = 1;
        }
        bool any = false;
        for (Inst* i : listed_insts_of(f_)) {
            if ((i->op != Op::Add && i->op != Op::Sub) || i->ty != Ty::I64) continue;
            if (usize(i->id) >= inner.size() || inner[i->id]) continue;
            if (!saves(i, true) && !saves(i, false)) continue;
            IRBuilder ib = IRBuilder(f_).before(i);
            ib_ = &ib;
            Inst* v = build(terms_);
            i->nsw = i->inbounds = false, set_form(i, Op::Copy, {v}), any = true;
        }
        return any;
    }

   private:
    struct Term {
        u64 by = 1;
        Vec<Inst*> of;
        bool has(const Inst* x) const { return contains(of, x); }
    };
    Function& f_;
    IRBuilder* ib_ = nullptr;
    Vec<u32> uses_;
    Vec<Term> terms_;
    u32 dead_ = 0;
    bool ok_ = true, split_shared_ = true;

    static bool is_narrow(const Inst* i) {
        const Op a = i->ops[0]->op;
        return (a == Op::SExt || a == Op::ZExt) && a == i->ops[1]->op;
    }
    static bool is_product(const Inst* i) {
        return i->op == Op::Mul && i->ty == Ty::I64 && !i->ops[0]->is_const() && !i->ops[1]->is_const()
            && !is_narrow(i);
    }

    bool saves(Inst* i, bool split_shared) {
        constexpr usize most_terms = 12;
        split_shared_ = split_shared;
        terms_.clear(), dead_ = 0, ok_ = true;
        add_sum(i, 1, true, 0);
        return ok_ && dead_ >= 2 && terms_.size() >= 2 && terms_.size() <= most_terms && cost(terms_) < dead_;
    }
    void add_sum(Inst* v, u64 by, bool whole, int depth) {
        if (depth > 24) {
            ok_ = false;
            return;
        }
        if (whole && (v->op == Op::Add || v->op == Op::Sub)) {
            add_sum(v->ops[0], by, used_once(uses_, v->ops[0]), depth + 1);
            add_sum(v->ops[1], v->op == Op::Sub ? 0 - by : by, used_once(uses_, v->ops[1]), depth + 1);
            return;
        }
        if (whole && v->op == Op::Shl && v->ops[1]->is_const())
            return add_sum(v->ops[0], by << (v->ops[1]->imm & 63), used_once(uses_, v->ops[0]), depth + 1);
        Term t{by, {}};
        add_factors(v, t, whole, 0);
        terms_.push_back(std::move(t));
    }
    void add_factors(Inst* v, Term& t, bool whole, int depth) {
        if (depth > 12) {
            ok_ = false;
        } else if (v->is_const()) {
            t.by *= u64(v->imm);
        } else if (v->op == Op::Shl && v->ops[1]->is_const()) {
            t.by <<= v->ops[1]->imm & 63;
            add_factors(v->ops[0], t, whole && used_once(uses_, v->ops[0]), depth + 1);
        } else if (v->op != Op::Mul || is_narrow(v) || (!whole && !split_shared_)) {
            t.of.push_back(v);
        } else {
            dead_ += whole && is_product(v);
            for (Inst* o : v->ops) add_factors(o, t, whole && used_once(uses_, o), depth + 1);
        }
    }

    static Inst* shared_factor(const Vec<Term>& terms) {
        Inst* best = nullptr;
        isize most = 1;
        for (const Term& t : terms)
            for (Inst* x : t.of) {
                const isize n = count_if(terms, [&](const Term& o) { return o.has(x); });
                if (n > most) most = n, best = x;
            }
        return best;
    }
    static Pair<Vec<Term>, Vec<Term>> part(const Vec<Term>& terms, const Inst* x) {
        Pair<Vec<Term>, Vec<Term>> r;
        for (Term t : terms) {
            const auto p = find(t.of, x);
            const bool with = p != t.of.end();
            if (with) t.of.erase(p);
            (with ? r.first : r.second).push_back(std::move(t));
        }
        return r;
    }
    static void rejoin(Vec<Term>& terms) {
        for (Term& t : terms) {
            if (t.of.size() != 1) continue;
            const Inst *r = t.of[0], *c = nullptr, *q = nullptr;
            const bool remainder = r->op == Op::URem || r->op == Op::SRem;
            if (remainder) c = r->ops[1];
            else if (r->op == Op::Sub && r->ops[1]->op == Op::Mul) q = r->ops[1]->ops[0], c = r->ops[1]->ops[1];
            else continue;
            const auto quotient = [&](const Inst* v) {
                if (!remainder) return v == q;
                return v->op == (r->op == Op::URem ? Op::UDiv : Op::SDiv) && v->ops[0] == r->ops[0] && v->ops[1] == c;
            };
            const auto rest = find_if(terms, [&](const Term& o) {
                if (o.by != t.by || o.of.size() != 2) return false;
                return (o.of[1] == c && quotient(o.of[0])) || (o.of[0] == c && quotient(o.of[1]));
            });
            if (rest == terms.end()) continue;
            t.of[0] = r->ops[0];
            terms.erase(rest);
            return;
        }
    }
    static u32 cost(Vec<Term> terms) {
        rejoin(terms);
        if (const Inst* x = shared_factor(terms)) {
            const auto [with, others] = part(terms, x);
            return 1 + cost(with) + cost(others);
        }
        u32 n = 0;
        for (const Term& t : terms) n += t.of.size() > 1 ? u32(t.of.size()) - 1 : 0;
        return n;
    }

    Inst* times(Inst* v, u64 by) {
        if (by == 1) return v;
        if (std::has_single_bit(by))
            return ib_->make(Op::Shl, Ty::I64, {v, ib_->constant(Ty::I32, std::countr_zero(by))});
        return ib_->make(Op::Mul, Ty::I64, {v, ib_->constant(Ty::I64, i64(by))});
    }
    struct Part {
        u64 by;
        Inst* v;
    };
    Vec<Part> build_parts(Vec<Term> terms, u64& add) {
        Vec<Part> parts;
        rejoin(terms);
        while (Inst* x = shared_factor(terms)) {
            auto [with, others] = part(terms, x);
            int low = 63;
            for (const Term& t : with) low = min(low, std::countr_zero(t.by));
            for (Term& t : with) t.by >>= low;
            parts.push_back({u64{1} << low, ib_->make(Op::Mul, Ty::I64, {build(with), x})});
            terms = std::move(others);
        }
        for (const Term& t : terms) {
            if (t.of.empty()) {
                add += t.by;
                continue;
            }
            Inst* v = t.of[0];
            for (usize k = 1; k < t.of.size(); ++k) v = ib_->make(Op::Mul, Ty::I64, {v, t.of[k]});
            parts.push_back({t.by, v});
        }
        return parts;
    }
    Inst* build(const Vec<Term>& terms) {
        u64 add = 0;
        Vec<Part> parts = build_parts(terms, add);
        stable_sort(parts, std::ranges::greater{}, [](const Part& p) { return std::countr_zero(p.by); });
        if (parts.empty()) return ib_->constant(Ty::I64, i64(add));
        Inst* v = parts[0].v;
        u64 by = parts[0].by;
        for (usize k = 1; k < parts.size(); ++k) {
            const Part& p = parts[k];
            const u64 step = u64{1} << min(std::countr_zero(p.by), std::countr_zero(by));
            v = times(v, by / step);
            Inst* w = times(p.v, p.by / step);
            const bool leads = p.by == 1;
            v = ib_->make(Op::Add, Ty::I64, {leads ? w : v, leads ? v : w}), by = step;
        }
        v = times(v, by);
        return add ? ib_->make(Op::Add, Ty::I64, {v, ib_->constant(Ty::I64, i64(add))}) : v;
    }
};

class ShortForms {
   public:
    explicit ShortForms(Function& f) : f_(f) { count_operand_uses(f, uses_); }
    bool run() {
        bool any = false;
        for (Inst* i : listed_insts_of(f_)) any |= shorten(i);
        return any;
    }

   private:
    Function& f_;
    Vec<u32> uses_;

    bool once(const Inst* v) const { return used_once(uses_, v); }
    IRBuilder before(const Inst* i) const { return IRBuilder(f_).before(i); }
    static bool is_text(const Inst* v, StringView text) {
        return v->op == Op::Call && v->callee && v->callee->ptx && StringView(v->callee->ptx) == text;
    }
    static bool minus_one(const Inst* v) { return v->is_const() && i32(v->imm) == -1; }

    bool shorten(Inst* i) {
        if (i->op == Op::Call && i->ty == Ty::F64) return choose_double(i);
        if (i->op == Op::Select && i->ty == Ty::I64) return choose_distance(i);
        if (i->ty != Ty::I32) return false;
        switch (i->op) {
            case Op::Add: return complement_mask(i);
            case Op::Select: return choose_by_sign(i);
            case Op::Call: return limit_last(i);
            case Op::And: return count_one_bit(i);
            case Op::Rotl: return drop_rotation_mask(i);
            default: return is_int_compare(i->op) && (test_one_bit(i) || test_upper_half(i));
        }
    }

    bool choose_double(Inst* i) {
        const bool largest = is_text(i, "ptx:max.f64 %0, %1, %2;"), smallest = is_text(i, "ptx:min.f64 %0, %1, %2;");
        if (!largest && !smallest) return false;
        const bool constant_first = i->ops[0]->op == Op::FConst;
        if (constant_first == (i->ops[1]->op == Op::FConst)) return false;
        Inst *x = i->ops[constant_first], *k = i->ops[!constant_first];
        if (k->fimm != k->fimm || k->fimm == 0) return false;
        Inst* c = before(i).make(largest ? Op::FGt : Op::FLt, Ty::I32, {x, k});
        set_form(i, Op::Select, {c, x, k});
        return true;
    }

    bool choose_distance(Inst* i) {
        const auto [x, k] = base_offset(i->ops[1], true, 1);
        const auto [y, n] = base_offset(i->ops[2], true, 1);
        if (x != y || x->is_const() || k == n || !fits_i32(k) || !fits_i32(n)) return false;
        if (k && n && !once(i->ops[1]) && !once(i->ops[2])) return false;
        IRBuilder ib = before(i);
        Inst* d = ib.make(Op::Select, Ty::I32, {i->ops[0], ib.constant(Ty::I32, k), ib.constant(Ty::I32, n)});
        set_form(i, Op::Add, {x, ib.make(k < 0 || n < 0 ? Op::SExt : Op::ZExt, Ty::I64, {d})});
        return true;
    }

    bool test_one_bit(Inst* i) {
        const Inst *masked = i->ops[0], *c = i->ops[1];
        if ((i->op != Op::Eq && i->op != Op::Ne) || !c->is_const()) return false;
        if (masked->op != Op::And || !masked->ops[1]->is_const()) return false;
        const u64 all = KnownBits::mask(masked->ty), bit = u64(c->imm) & all;
        if (!std::has_single_bit(bit) || (u64(masked->ops[1]->imm) & all) != bit) return false;
        Inst* zero = before(i).constant(masked->ty, 0);
        i->set_op(i->op == Op::Eq ? Op::Ne : Op::Eq), set_operand(i, 1, zero);
        return true;
    }

    bool test_upper_half(Inst* i) {
        Inst* x = i->ops[0];
        if (i->op == Op::Eq || i->op == Op::Ne || x->ty != Ty::I64 || !i->ops[1]->is_const()) return false;
        if (x->is_const() || x->op == Op::ZExt || x->op == Op::SExt) return false;
        const u64 k = u64(i->ops[1]->imm);
        const bool below = i->op == Op::Ult || i->op == Op::Uge || i->op == Op::Slt || i->op == Op::Sge;
        if (k == 0 || i64(k) == -1 || u32(k) != (below ? 0 : UINT32_MAX)) return false;
        IRBuilder ib = before(i);
        Inst* high = ib.make(Op::Trunc, Ty::I32, {ib.make(Op::Shr, Ty::I64, {x, ib.constant(Ty::I64, 32)})});
        set_operands(i, {high, ib.constant(Ty::I32, i32(k >> 32))});
        return true;
    }

    bool complement_mask(Inst* i) {
        const Inst* bit = i->ops[0];
        if (!minus_one(i->ops[1]) || bit->op != Op::Shl || !bit->ops[0]->is_const(1) || bit->ops[1]->is_const())
            return false;
        if (!once(bit)) return false;
        IRBuilder ib = before(i);
        set_form(i, Op::Not, {ib.make(Op::Shl, Ty::I32, {ib.constant(Ty::I32, -1), bit->ops[1]})}), i->nsw = false;
        return true;
    }

    static bool drop_rotation_mask(Inst* i) {
        const Inst* by = i->ops[1];
        if (by->op != Op::And || !by->ops[1]->is_const() || (by->ops[1]->imm & 31) != 31) return false;
        set_operand(i, 1, by->ops[0]);
        return true;
    }

    bool choose_by_sign(Inst* i) {
        const Inst* c = i->ops[0];
        if ((c->op != Op::Slt && c->op != Op::Sge) || c->ops[0]->ty != Ty::I32 || !c->ops[1]->is_const(0)) return false;
        if (c->ops[0]->is_const() || !once(c)) return false;
        const bool less = c->op == Op::Slt;
        Inst *x = c->ops[0], *below = i->ops[less ? 1 : 2], *above = i->ops[less ? 2 : 1];
        const bool sign_alone = minus_one(below) && above->is_const(0);
        const bool one_more = below->op == Op::Add && below->ops[1]->is_const(1) && below->ops[0] == above
            && once(below) && !above->is_const();
        if (!sign_alone && !one_more) return false;
        IRBuilder ib = before(i);
        if (sign_alone) {
            set_form(i, Op::Sar, {x, ib.constant(Ty::I32, 31)});
            return true;
        }
        Inst* sign = ib.make(Op::Shr, Ty::I32, {x, ib.constant(Ty::I32, 31)});
        set_form(i, Op::Add, {above, sign}), i->nsw = false;
        return true;
    }

    bool limit_last(Inst* i) {
        if (!is_text(i, "ptx:min.s32 %0, %1, %2;")) return false;
        const Inst* m = i->ops[0];
        if (!is_text(m, "ptx:max.s32 %0, %1, %2;") || !once(m) || !m->ops[1]->is_const(0)) return false;
        if (!i->ops[1]->is_const() || i32(i->ops[1]->imm) < 0) return false;
        Inst* v = before(i).make(Op::Call, Ty::I32, {m->ops[0], i->ops[1]});
        v->callee = i->callee;
        set_form(i, Op::Call, {v, m->ops[1]}), i->callee = m->callee;
        return true;
    }

    bool count_one_bit(Inst* i) {
        for (usize k = 0; k < 2; ++k) {
            const Inst *n = i->ops[k], *z = i->ops[1 - k];
            if (n->op != Op::Ne || !n->ops[1]->is_const(0) || z->op != Op::Eq || !z->ops[1]->is_const(0)) continue;
            Inst* x = n->ops[0];
            const Inst* masked = z->ops[0];
            if (!once(n) || !once(z) || x->ty != Ty::I32 || masked->op != Op::And || !once(masked)) continue;
            if (masked->ops[0] != x && masked->ops[1] != x) continue;
            const Inst* less = masked->ops[masked->ops[0] == x];
            if (less->op != Op::Add || less->ops[0] != x || !minus_one(less->ops[1])) continue;
            IRBuilder ib = before(i);
            set_form(i, Op::Eq, {ib.make(Op::Popcnt, Ty::I32, {x}), ib.constant(Ty::I32, 1)});
            return true;
        }
        return false;
    }
};

static bool short_forms(Function& f) { return ShortForms(f).run(); }

}
