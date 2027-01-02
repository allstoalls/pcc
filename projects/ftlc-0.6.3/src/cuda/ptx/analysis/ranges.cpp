// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool never_negative(const Inst* v);

static i64 signed_value(const Inst* c) { return c->ty == Ty::I32 ? i32(c->imm) : c->imm; }

static const Inst* deciding_branch(const Block* b) {
    const Inst* br = b->terminator();
    return br && br->op == Op::CondBr && b->succs.size() == 2 && b->succs[0] != b->succs[1] ? br : nullptr;
}

class Signs {
   public:
    explicit Signs(Function& f) { compute_dominators(f); }
    bool positive(const Inst* v, const Block* b) {
        seen_.clear();
        steps_ = 0;
        return positive(v, b, 0) || never_negative(v);
    }

    bool nonzero(const Inst* v, const Block* b) {
        if (v->is_const()) return signed_value(v) != 0;
        if (v->op == Op::Or && v->ops[1]->is_const() && signed_value(v->ops[1])) return true;
        const bool sum = v->op == Op::Add && v->nsw && v->ops[1]->is_const() && signed_value(v->ops[1]) > 0;
        if (sum && positive(v->ops[0], b)) return true;
        int steps = 0;
        for (const Block* d = b; d && d->idom && d->idom != d && steps < branches_looked_at; d = d->idom, ++steps) {
            if (d->preds.size() != 1) continue;
            const Block* from = d->preds[0];
            const Inst* br = deciding_branch(from);
            if (br && says_nonzero(br->ops[0], from->succs[0] == d, v, from)) return true;
        }
        return false;
    }

   private:
    static constexpr u32 most_steps = 1500;
    static constexpr int branches_looked_at = 12;
    u32 steps_ = 0;
    Vec<const Inst*> seen_;

    static bool is_truth(const Inst* c) {
        if (is_int_compare(c->op)) return true;
        return (c->op == Op::And || c->op == Op::Or) && is_truth(c->ops[0]) && is_truth(c->ops[1]);
    }
    static bool both_parts(const Inst* c, bool yes) {
        return c->op == (yes ? Op::And : Op::Or) && is_truth(c->ops[0]) && is_truth(c->ops[1]);
    }

    bool says_nonzero(const Inst* c, bool yes, const Inst* v, const Block* from, int depth = 0) {
        if (c->ops.size() != 2 || depth > 3) return false;
        if (both_parts(c, yes))
            return says_nonzero(c->ops[0], yes, v, from, depth + 1) || says_nonzero(c->ops[1], yes, v, from, depth + 1);
        const Inst *x = c->ops[0], *y = c->ops[1];
        if ((x != v && y != v) || !is_int_compare(c->op)) return false;
        Op op = yes ? c->op : inverted_compare(c->op);
        if (y == v) op = mirrored_compare(op), swap(x, y);
        switch (op) {
            case Op::Ugt: return true;
            case Op::Ne: return y->is_const(0);
            case Op::Eq:
            case Op::Uge: return y->is_const() && y->imm != 0;
            case Op::Sgt: return positive(y, from);
            case Op::Sge: return y->is_const() && signed_value(y) > 0;
            case Op::Slt: return y->is_const() && signed_value(y) <= 0;
            case Op::Sle: return y->is_const() && signed_value(y) < 0;
            default: return false;
        }
    }

    bool positive(const Inst* v, const Block* b, int depth) {
        if (v->is_const()) return signed_value(v) >= 0;
        if (depth > 18 || ++steps_ > most_steps) return false;
        if (contains(seen_, v) || positive_form(v, b, depth)) return true;
        int steps = 0;
        for (const Block* d = b; d && d->idom && d->idom != d && steps < branches_looked_at; d = d->idom, ++steps)
            if (d->preds.size() == 1 && branch_says_positive(v, d->preds[0], d, depth)) return true;
        return false;
    }
    bool positive_form(const Inst* v, const Block* b, int depth) {
        auto operand = [&](usize k) { return positive(v->ops[k], b, depth + 1); };
        auto by_constant = [&] { return v->ops[1]->is_const() && signed_value(v->ops[1]) > 0; };
        switch (v->op) {
            case Op::ZExt:
            case Op::ZExt8:
            case Op::ZExt16: return true;
            case Op::Load: return ty_size(v->mem) < 4 && !v->mem_signed;
            case Op::Shr: return v->ops[1]->is_const() && v->ops[1]->imm > 0;
            case Op::And: return operand(0) || operand(1);
            case Op::Add: return (plus_sign_bit(v) && operand(0)) || (v->nsw && operand(0) && operand(1));
            case Op::Mul: return v->nsw && operand(0) && operand(1);
            case Op::Sub: return v->nsw && not_less(v->ops[0], v->ops[1], b, depth);
            case Op::Shl: return v->nsw && operand(0);
            case Op::Or:
            case Op::Xor:
            case Op::SDiv: return operand(0) && operand(1);
            case Op::SRem:
            case Op::Sar:
            case Op::SExt:
            case Op::UDiv: return operand(0);
            case Op::URem: return (operand(0) && operand(1)) || by_constant();
            case Op::Select: return keep_seen_if([&] { return operand(1) && operand(2); });
            case Op::Call:
                return v->callee && v->callee->ptx && v->callee->name.starts_with("%");
            case Op::Phi: return keep_seen_if([&] { return positive_phi(v, depth); });
            default: return false;
        }
    }
    static bool plus_sign_bit(const Inst* sum) {
        const Inst* c = sum->ops[1];
        return c->op == Op::Shr && c->ty == Ty::I32 && c->ops[0] == sum->ops[0] && c->ops[1]->is_const(31);
    }
    bool positive_phi(const Inst* v, int depth) {
        if (!v->block || v->block->preds.size() != v->ops.size()) return false;
        seen_.push_back(v);
        for (usize k = 0; k < v->ops.size(); ++k) {
            const Block* from = v->block->preds[k];
            if (!positive(v->ops[k], from, depth + 1) && !branch_says_positive(v->ops[k], from, v->block, depth))
                return false;
        }
        return true;
    }
    template <class Question>
    bool keep_seen_if(Question question) {
        const usize n = seen_.size();
        if (question()) return true;
        seen_.resize(n);
        return false;
    }

    static bool branch_says_not_less(const Block* from, const Block* to, const Inst* x, const Inst* y) {
        const Inst* br = deciding_branch(from);
        if (!br || br->ops[0]->ops.size() != 2) return false;
        const Inst* c = br->ops[0];
        const bool yes = from->succs[0] == to;
        const bool same = c->ops[0] == x && c->ops[1] == y, turned = c->ops[0] == y && c->ops[1] == x;
        switch (c->op) {
            case Op::Sge:
            case Op::Sgt: return yes ? same : turned;
            case Op::Slt:
            case Op::Sle: return yes ? turned : same;
            case Op::Eq: return yes && (same || turned);
            default: return false;
        }
    }
    bool not_less(const Inst* x, const Inst* y, const Block* b, int depth) {
        if (depth > 14 || ++steps_ > most_steps) return false;
        if (y->is_const() && signed_value(y) == 0) return positive(x, b, depth + 1);
        if (x->is_const() && y->is_const()) return signed_value(x) >= signed_value(y);
        int steps = 0;
        for (const Block* d = b; d && steps < 8; d = d->idom, ++steps) {
            if (d->preds.size() == 1 && branch_says_not_less(d->preds[0], d, x, y)) return true;
            const bool phi_x = x->op == Op::Phi && x->block == d, phi_y = y->op == Op::Phi && y->block == d;
            if (phi_x || phi_y) {
                for (usize k = 0; k < d->preds.size(); ++k) {
                    const Block* from = d->preds[k];
                    const Inst *p = phi_x ? x->ops[k] : x, *q = phi_y ? y->ops[k] : y;
                    if (branch_says_not_less(from, d, p, q)) continue;
                    if ((p == x && q == y) || is_back_edge(d, from) || !not_less(p, q, from, depth + 1)) return false;
                }
                return true;
            }
            if (d->idom == d) break;
        }
        return false;
    }

    bool branch_says_positive(const Inst* v, const Block* from, const Block* to, int depth) {
        const Inst* br = deciding_branch(from);
        return br && says_positive(br->ops[0], from->succs[0] == to, v, from, depth);
    }
    bool says_positive(const Inst* c, bool yes, const Inst* v, const Block* from, int depth, int level = 0) {
        if (c->ops.size() != 2) return false;
        if (level < 4 && both_parts(c, yes))
            return says_positive(c->ops[0], yes, v, from, depth, level + 1)
                || says_positive(c->ops[1], yes, v, from, depth, level + 1);
        if (!is_int_compare(c->op)) return false;
        Op op = yes ? c->op : inverted_compare(c->op);
        const Inst *x = c->ops[0], *y = c->ops[1];
        if (y == v) op = mirrored_compare(op), swap(x, y);
        if (x != v || (op != Op::Sgt && op != Op::Sge && op != Op::Eq)) return false;
        if (y->is_const()) return signed_value(y) >= (op == Op::Sgt ? -1 : 0);
        return depth < 17 && positive(y, from, depth + 2);
    }
};

struct Bounds {
    i64 lo = INT32_MIN, hi = INT32_MAX;
    bool within(i64 a, i64 b) const { return lo >= a && hi <= b; }
};

static Bounds bounds(const Inst* v, int depth = 0) {
    const Bounds all;
    if (v->ty != Ty::I32) return all;
    if (v->is_const()) return {i32(v->imm), i32(v->imm)};
    if (const u64 m = known_umax(v); m <= INT32_MAX) return {0, i64(m)};
    if (depth > 5) return all;
    auto of = [&](usize k) { return bounds(v->ops[k], depth + 1); };
    auto fits = [&](i64 lo, i64 hi) { return lo >= INT32_MIN && hi <= INT32_MAX ? Bounds{lo, hi} : all; };
    switch (v->op) {
        case Op::SExt8: return {INT8_MIN, INT8_MAX};
        case Op::SExt16: {
            const Bounds x = of(0);
            return x.within(INT16_MIN, INT16_MAX) ? x : Bounds{INT16_MIN, INT16_MAX};
        }
        case Op::Load:
            if (v->mem_signed && v->mem == Ty::I8) return {INT8_MIN, INT8_MAX};
            if (v->mem_signed && v->mem == Ty::I16) return {INT16_MIN, INT16_MAX};
            return all;
        case Op::Copy: return of(0);
        case Op::Xor:
        case Op::Or: {
            const Bounds x = of(0), y = of(1);
            if (x.lo < 0 || y.lo < 0) return all;
            return {0, i64(std::bit_ceil(u64(max(x.hi, y.hi)) + 1)) - 1};
        }
        case Op::Neg: {
            const Bounds x = of(0);
            return fits(-x.hi, -x.lo);
        }
        case Op::Add: {
            const Bounds x = of(0), y = of(1);
            return fits(x.lo + y.lo, x.hi + y.hi);
        }
        case Op::Sub: {
            const Bounds x = of(0), y = of(1);
            return fits(x.lo - y.hi, x.hi - y.lo);
        }
        case Op::Mul: {
            const Bounds x = of(0), y = of(1);
            const i64 p[] = {x.lo * y.lo, x.lo * y.hi, x.hi * y.lo, x.hi * y.hi};
            return fits(std::ranges::min(p), std::ranges::max(p));
        }
        case Op::Select: {
            const Bounds x = of(1), y = of(2);
            return {min(x.lo, y.lo), max(x.hi, y.hi)};
        }
        case Op::Sar: {
            if (!v->ops[1]->is_const()) return all;
            const Bounds x = of(0);
            return {x.lo >> (v->ops[1]->imm & 31), x.hi >> (v->ops[1]->imm & 31)};
        }
        default: return all;
    }
}

static bool never_negative(const Inst* v) { return v->ty == Ty::I32 && bounds(v).lo >= 0; }

struct FloatRange {
    f64 lo = 0, hi = 0;
    f64 least = 0;
    f64 grid = 0;
    bool known = false;
    bool minus = false;

    [[nodiscard]] bool tame() const {
        return known && !minus && least >= 0x1p-60 && lo >= -0x1p60 && hi <= 0x1p60;
    }
    [[nodiscard]] bool apart() const {
        return known && ((lo >= 0x1p-60 && hi <= 0x1p60) || (hi <= -0x1p-60 && lo >= -0x1p60));
    }

    FloatRange operator-() const { return {-hi, -lo, least, grid, known, -hi <= 0 && -lo >= 0}; }
    friend FloatRange operator+(const FloatRange& x, const FloatRange& y) {
        const f64 g = min(x.grid, y.grid);
        return {x.lo + y.lo, x.hi + y.hi, g, g, true, x.minus && y.minus};
    }
    friend FloatRange operator*(const FloatRange& x, const FloatRange& y) {
        const f64 p[] = {x.lo * y.lo, x.lo * y.hi, x.hi * y.lo, x.hi * y.hi};
        const bool zero = (x.lo <= 0 && x.hi >= 0) || (y.lo <= 0 && y.hi >= 0);
        const bool minus = zero && (x.lo < 0 || y.lo < 0 || x.minus || y.minus);
        return {std::ranges::min(p), std::ranges::max(p), x.least * y.least, x.grid * y.grid, true, minus};
    }
    [[nodiscard]] FloatRange rounded(Ty ty) const {
        FloatRange r = *this;
        const f64 e = ty == Ty::F32 ? 0x1p-23 : 0x1p-51;
        r.lo -= std::abs(r.lo) * e, r.hi += std::abs(r.hi) * e, r.least *= 1 - e;
        r.known = r.lo >= -0x1p100 && r.hi <= 0x1p100;
        if (r.lo > 0) r.least = max(r.least, r.lo * (1 - e));
        if (r.hi < 0) r.least = max(r.least, -r.hi * (1 - e));
        if (r.least > 0) {
            const f64 last_bit = std::ldexp(1.0, std::ilogb(r.least) - (ty == Ty::F32 ? 23 : 52));
            r.grid = max(r.grid, last_bit);
        }
        return r;
    }

    static FloatRange constant(f64 c) {
        constexpr f64 any_grid = 0x1p100;
        if (c == 0) return {c, c, any_grid, any_grid, true, std::signbit(c)};
        const f64 size = std::abs(c);
        if (!(size <= 0x1p100) || size < 0x1p-100) return {};
        int e = 0;
        const u64 w = u64(std::ldexp(std::frexp(size, &e), 53));
        return {c, c, size, std::ldexp(f64(w & (0 - w)), e - 53), true, false};
    }
};

static FloatRange int_range(const Inst* conversion, const Block* b, Signs& signs) {
    const Inst* x = conversion->ops[0];
    const bool is_unsigned = conversion->op == Op::UIToF || x->op == Op::ZExt;
    if (x->op == Op::ZExt || (x->op == Op::SExt && conversion->op == Op::SIToF)) x = x->ops[0];
    if (x->ty != Ty::I32) return {};
    const Bounds n = bounds(x);
    f64 lo = f64(n.lo), hi = f64(n.hi);
    if (is_unsigned && n.lo < 0) lo = 0, hi = 0x1p32;
    else if (!is_unsigned && signs.positive(x, b)) lo = max(lo, 0.0);
    if (lo == 0 && signs.nonzero(x, b)) lo = 1;
    return FloatRange{lo, hi, 1, 1, true, false}.rounded(conversion->ty);
}

static FloatRange float_range(const Inst* v, const Block* b, Signs& signs, int depth = 0) {
    const FloatRange none;
    if (depth > 12) return none;
    if (v->op == Op::FConst) return FloatRange::constant(v->fimm);
    if (v->op == Op::SIToF || v->op == Op::UIToF) return int_range(v, b, signs);
    auto of = [&](usize k) { return float_range(v->ops[k], b, signs, depth + 1); };
    switch (v->op) {
        case Op::FExt: return of(0);
        case Op::FTrunc: {
            const FloatRange x = of(0);
            return x.known && x.least >= 0x1p-100 ? x.rounded(v->ty) : none;
        }
        case Op::FNeg: {
            const FloatRange x = of(0);
            return x.known ? -x : none;
        }
        case Op::FAbs: {
            FloatRange x = of(0);
            if (!x.known) return none;
            if (x.hi <= 0) x = -x;
            else if (x.lo < 0) x.hi = max(-x.lo, x.hi), x.lo = 0;
            x.minus = false;
            return x;
        }
        case Op::FAdd:
        case Op::FSub: {
            const FloatRange x = of(0), y = x.known ? of(1) : none;
            if (!x.known || !y.known) return none;
            return (x + (v->op == Op::FSub ? -y : y)).rounded(v->ty);
        }
        case Op::FMul:
        case Op::FFma: {
            const bool square = v->ops[0] == v->ops[1], sum = v->op == Op::FFma;
            const FloatRange x = of(0), y = !x.known ? none : square ? x : of(1), z = sum && y.known ? of(2) : none;
            if (!x.known || !y.known || (sum && !z.known)) return none;
            FloatRange p = x * y;
            if (square) p.lo = x.lo > 0 || x.hi < 0 ? min(x.lo * x.lo, x.hi * x.hi) : 0, p.minus = false;
            if (sum) return (p + z).rounded(v->ty);
            if (p.least < 0x1p-100) p.least = p.grid = 0;
            return p.rounded(v->ty);
        }
        case Op::FDiv: {
            const FloatRange x = of(0), y = x.known ? of(1) : none;
            if (!x.known || !y.apart()) return none;
            const f64 a = 1 / y.lo, c = 1 / y.hi, least = 1 / max(std::abs(y.lo), std::abs(y.hi));
            return (x * FloatRange{min(a, c), max(a, c), least, 0, true, false}).rounded(v->ty);
        }
        case Op::FSqrt: {
            const FloatRange x = of(0);
            if (!x.known || x.lo < 0 || x.minus) return none;
            return FloatRange{std::sqrt(x.lo), std::sqrt(x.hi), std::sqrt(x.least), 0, true, false}.rounded(v->ty);
        }
        case Op::FMin:
        case Op::FMax:
        case Op::Select: {
            const usize first = v->op == Op::Select;
            const FloatRange x = of(first), y = x.known ? of(first + 1) : none;
            if (!x.known || !y.known) return none;
            const f64 lo = v->op == Op::FMax ? max(x.lo, y.lo) : min(x.lo, y.lo);
            const f64 hi = v->op == Op::FMin ? min(x.hi, y.hi) : max(x.hi, y.hi);
            return {lo, hi, min(x.least, y.least), min(x.grid, y.grid), true, x.minus || y.minus};
        }
        default: return none;
    }
}

static bool widen_with_zeros(Function& f) {
    Vec<Inst*> found;
    for (Inst* i : insts_of(f))
        if (i->op == Op::SExt && i->ty == Ty::I64 && i->ops[0]->ty == Ty::I32 && !i->ops[0]->is_const())
            found.push_back(i);
    if (found.empty()) return false;
    number_blocks(f), compute_rpo(f);
    Signs signs(f);
    erase_if(found, [&](const Inst* i) { return !signs.positive(i->ops[0], i->block); });
    auto takes_signed = [](const Inst* i) {
        const bool scaled = (i->op == Op::Mul || i->op == Op::Shl) && i->ops[1]->is_const();
        return i->ty == Ty::I64 && (i->op == Op::Add || scaled);
    };
    Vec<u8> read(f.next_id, 0);
    for (const Inst* i : insts_of(f))
        for (const Inst* o : i->ops)
            if (o->op == Op::SExt && !takes_signed(i)) read[usize(o->id)] = 1;
    erase_if(found, [&](const Inst* i) { return !read[usize(i->id)]; });
    for (bool again = true; again;) {
        again = false;
        for (const Inst* i : insts_of(f)) {
            if (i->op != Op::Mul || i->ty != Ty::I64 || i->ops[0]->op != Op::SExt || i->ops[1]->op != Op::SExt)
                continue;
            for (usize k = 0; k < 2; ++k)
                if (!contains(found, i->ops[k])) again |= std::erase(found, i->ops[1 - k]) > 0;
        }
    }
    for (Inst* i : found) i->set_op(Op::ZExt);
    return !found.empty();
}

class IntRanges {
   public:
    struct Range {
        i64 lo = INT32_MIN, hi = INT32_MAX;
        bool known = false;
    };
    explicit IntRanges(const Function& f) : memo_(usize(f.next_id)) {}
    Range of(Inst* v, int depth = 0) {
        if (v->is_const()) return {i32(v->imm), i32(v->imm), true};
        Range r{INT32_MIN, INT32_MAX, true};
        if (v->ty != Ty::I32 || usize(v->id) >= memo_.size()) return r;
        if (memo_[v->id].known) return memo_[v->id];
        if (depth > 12) return r;
        const bool shift = v->op == Op::Shl && v->ops[1]->is_const() && v->ops[1]->imm >= 0 && v->ops[1]->imm < 31;
        if (v->op == Op::Add || v->op == Op::Sub || v->op == Op::Mul || shift) {
            const Range a = of(v->ops[0], depth + 1);
            Range x = exact(v->op, a, shift ? Range{v->ops[1]->imm, v->ops[1]->imm} : of(v->ops[1], depth + 1));
            if (x.hi > INT32_MAX && v->op == Op::Mul && first_thread(v)) x.lo = 0, x.hi = INT32_MAX - (1 << 20);
            if (x.lo >= INT32_MIN && x.hi <= INT32_MAX) v->nsw = true;
            if (v->nsw) r.lo = max(x.lo, r.lo), r.hi = min(x.hi, r.hi);
        } else if (const u64 most = known_umax(v); most <= INT32_MAX) {
            r.lo = 0, r.hi = i64(most);
        }
        return memo_[v->id] = r;
    }
    static Range exact(Op op, const Range& a, const Range& b) {
        if (op == Op::Add) return {a.lo + b.lo, a.hi + b.hi};
        if (op == Op::Sub) return {a.lo - b.hi, a.hi - b.lo};
        if (op == Op::Shl) return {a.lo * (i64{1} << b.lo), a.hi * (i64{1} << b.lo)};
        const i64 p[] = {a.lo * b.lo, a.lo * b.hi, a.hi * b.lo, a.hi * b.hi};
        return {std::ranges::min(p), std::ranges::max(p)};
    }

   private:
    Vec<Range> memo_;

    static bool first_thread(const Inst* v) {
        const Inst *a = v->ops[0], *b = v->ops[1];
        if (a->op != Op::Call || b->op != Op::Call || !a->callee || !b->callee) return false;
        const StringView x = a->callee->name, y = b->callee->name;
        const bool both = (x.starts_with("%ctaid.") && y.starts_with("%ntid."))
            || (y.starts_with("%ctaid.") && x.starts_with("%ntid."));
        return both && x.back() == y.back();
    }
};

}
