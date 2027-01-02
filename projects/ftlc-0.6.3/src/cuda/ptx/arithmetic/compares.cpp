// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static u32 compute_steps(const Vec<const Inst*>& steps, u32 x) {
    for (const Inst* i : std::views::reverse(steps)) {
        const u32 k = u32(i->ops[1]->imm);
        switch (i->op) {
            case Op::Shl: x <<= k & 31; break;
            case Op::Shr: x >>= k & 31; break;
            case Op::Mul: x *= k; break;
            case Op::Add: x += k; break;
            case Op::Sub: x -= k; break;
            case Op::Or: x |= k; break;
            default: x ^= k; break;
        }
    }
    return x;
}

static const Inst* before_steps(const Inst* v, Vec<const Inst*>& steps) {
    auto is_step = [](const Inst* i) {
        const bool known = i->op == Op::Shl || i->op == Op::Mul || i->op == Op::Add || i->op == Op::Sub
            || i->op == Op::Shr || i->op == Op::Or || i->op == Op::Xor;
        return known && i->ty == Ty::I32 && i->ops[1]->is_const();
    };
    while (steps.size() < 8 && is_step(v)) steps.push_back(v), v = v->ops[0];
    return v;
}

static bool compare_few_values(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* c = b->insts[at];
            if (!is_int_compare(c->op) || !c->ops[1]->is_const() || c->ops[0]->ty != Ty::I32) continue;
            Vec<const Inst*> steps;
            const Inst* v = before_steps(c->ops[0], steps);
            if (steps.empty() || v->op != Op::And || v->ty != Ty::I32 || !v->ops[1]->is_const()) continue;
            const u32 mask = u32(v->ops[1]->imm);
            if (!mask || std::popcount(mask) > 3) continue;
            auto holds = [&](u32 x) { return eval_compare(c->op, compute_steps(steps, x), c->ops[1]->imm, false); };
            const bool of_zero = holds(0);
            bool all_same = true;
            for (u32 x = mask; x; x = (x - 1) & mask) all_same &= holds(x) == of_zero;
            if (all_same) {
                become_const(c, of_zero), any = true;
            } else if (std::has_single_bit(mask)) {
                IRBuilder ib = IRBuilder(f).at(b, at);
                set_form(c, of_zero ? Op::Eq : Op::Ne, {const_cast<Inst*>(v), ib.constant(Ty::I32, 0)});
                at = b->index_near(c, at), any = true;
            }
        }
    return any;
}

class RangeMerger {
   public:
    explicit RangeMerger(Function& f) : f_(f) { count_operand_uses(f, uses_); }
    bool run() {
        bool any = false;
        for (Block* b : f_.blocks)
            for (usize at = 0; at < b->insts.size(); ++at) {
                Inst* root = b->insts[at];
                if ((root->op != Op::And && root->op != Op::Or) || root->ty != Ty::I32) continue;
                all_ = root->op == Op::And;
                collect(root);
                for (Test& low : tests_)
                    if (low.c && is_lower_limit(low.c)) any |= merge(low);
                at = b->index_near(root, at);
            }
        return any;
    }

   private:
    struct Test {
        Inst* user;
        usize operand;
        const Inst* c;
        bool same_place(const Test& o) const { return user == o.user && operand == o.operand; }
    };
    Function& f_;
    Vec<u32> uses_;
    Vec<Test> tests_;
    bool all_ = false;

    void collect(Inst* root) {
        tests_.clear();
        Vec<Inst*> joins{root};
        for (usize n = 0; n < joins.size() && joins.size() < 16; ++n)
            for (usize k = 0; k < 2; ++k) {
                Inst* c = joins[n]->ops[k];
                if (c->op == root->op && c->ty == Ty::I32 && uses_[usize(c->id)] == 1) joins.push_back(c);
                else if (is_int_compare(c->op) && c->ops[0]->ty != Ty::I16) tests_.push_back({joins[n], k, c});
            }
    }

    bool is_lower_limit(const Inst* c) const {
        if (c->ops[1]->is_const(0)) return c->op == (all_ ? Op::Sge : Op::Slt);
        return c->ops[1]->is_const(-1) && c->op == (all_ ? Op::Sgt : Op::Sle);
    }
    Inst* upper_limit(IRBuilder& ib, const Inst* c, const Inst* x) const {
        Inst *y = c->ops[0], *n = c->ops[1];
        Op op = c->op;
        if (n == x) swap(y, n), op = mirrored_compare(op);
        i64 added = 0;
        if (y != x && y->op == Op::Add && y->nsw && y->ops[0] == x && y->ops[1]->is_const())
            added = y->ops[1]->imm, y = y->ops[0];
        if (y != x || (added && !n->is_const())) return nullptr;
        const bool excluded = op == (all_ ? Op::Slt : Op::Sge), included = op == (all_ ? Op::Sle : Op::Sgt);
        if (!excluded && !included) return nullptr;
        if (n->is_const()) {
            const i64 end = n->imm - added + included;
            return end > 0 && end <= INT32_MAX ? ib.constant(x->ty, end) : nullptr;
        }
        const u64 largest = x->ty == Ty::I64 ? u64(INT64_MAX) : u64(INT32_MAX);
        return excluded && known_umax(n) <= largest ? n : nullptr;
    }
    bool merge(Test& low) {
        Inst* x = low.c->ops[0];
        for (Test& high : tests_) {
            if (!high.c || high.c == low.c || high.same_place(low)) continue;
            IRBuilder ib = IRBuilder(f_).before(high.user);
            Inst* n = upper_limit(ib, high.c, x);
            if (!n) continue;
            set_operand(high.user, high.operand, ib.cmp(all_ ? Op::Ult : Op::Uge, x, n));
            set_operand(low.user, low.operand, ib.constant(Ty::I32, all_));
            uses_.resize(max(uses_.size(), usize(f_.next_id)), 2);
            low.c = high.c = nullptr;
            return true;
        }
        return false;
    }
};

static bool merge_ranges(Function& f) { return RangeMerger(f).run(); }

static bool classify_floats(Function& f) {
    constexpr i64 twice_infinity = i64(0xffe0000000000000ull);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* c = b->insts[k];
            if (!is_int_compare(c->op) || !c->ops[1]->is_const() || c->ops[0]->ty != Ty::I64) continue;
            const Inst* bits = c->ops[0];
            const bool sign = (c->op == Op::Slt || c->op == Op::Sge) && c->ops[1]->is_const(0);
            Op op = Op::FEq;
            if (!sign) {
                if (!c->ops[1]->is_const(twice_infinity) || bits->op != Op::Shl || !bits->ops[1]->is_const(1)) continue;
                if (c->op == Op::Ult) op = Op::FLt;
                else if (c->op == Op::Eq) op = Op::FEq;
                else if (c->op == Op::Ne) op = Op::FNe;
                else continue;
                bits = bits->ops[0];
            }
            if (bits->op != Op::Bitcast || bits->ops[0]->ty != Ty::F64) continue;
            Inst* x = bits->ops[0];
            if (x->op == Op::FExt && x->ops[0]->ty == Ty::F32) x = x->ops[0];
            else if (sign) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            if (sign) {
                set_operands(c, {ib.make(Op::Bitcast, Ty::I32, {x}), ib.constant(Ty::I32, 0)});
            } else {
                Inst* infinity = ib.make(Op::FConst, x->ty);
                infinity->fimm = std::numeric_limits<f64>::infinity();
                set_form(c, op, {ib.make(Op::FAbs, x->ty, {x}), infinity});
            }
            k = b->index_near(c, k);
            any = true;
        }
    return any;
}

struct UnsignedRange {
    Inst* x = nullptr;
    u32 from = 0, size = 0;
};

static UnsignedRange unsigned_range(const Inst* c) {
    if ((c->op != Op::Ule && c->op != Op::Ult) || c->ops[0]->ty != Ty::I32 || !c->ops[1]->is_const()) return {};
    if (c->op == Op::Ult && !c->ops[1]->imm) return {};
    UnsignedRange r{c->ops[0], 0, u32(c->ops[1]->imm) - (c->op == Op::Ult)};
    if ((r.x->op == Op::Add || r.x->op == Op::Sub) && r.x->ops[1]->is_const()) {
        const u32 k = u32(r.x->ops[1]->imm);
        r.from = r.x->op == Op::Add ? 0u - k : k, r.x = r.x->ops[0];
    }
    return r;
}

static bool join_ranges(Function& f, Inst* i, const Inst* p, const Inst* q) {
    UnsignedRange a = unsigned_range(p), b = unsigned_range(q);
    if (!a.x || a.x != b.x || a.size != b.size) return false;
    if (a.from > b.from) swap(a, b);
    const u32 bit = a.from ^ b.from, last = a.from + a.size;
    if (!std::has_single_bit(bit) || last < a.from || (last & ~(bit - 1)) != (a.from & ~(bit - 1))) return false;
    IRBuilder ib = IRBuilder(f).before(i);
    Inst* v = ib.make(Op::And, Ty::I32, {a.x, ib.constant(Ty::I32, i32(~bit))});
    if (a.from) v = ib.make(Op::Add, Ty::I32, {v, ib.constant(Ty::I32, i32(0u - a.from))});
    set_form(i, Op::Ule, {v, ib.constant(Ty::I32, i32(a.size))});
    return true;
}

class TestJoiner {
   public:
    explicit TestJoiner(Function& f) : f_(f), known_(usize(f.next_id)) { uses_.build(f); }
    bool run() {
        bool any = false;
        for (const Block* b : f_.blocks)
            for (Inst* i : Vec<Inst*>(b->insts.begin(), b->insts.end())) {
                if ((i->op != Op::And && i->op != Op::Or) || i->ty != Ty::I32) continue;
                if (read_once(i) && (*uses_.of(i).begin())->op == i->op) continue;
                tests_.clear();
                collect(i, i->op == Op::And, 0);
                any |= join_alike(i);
            }
        return any;
    }

   private:
    struct Test {
        Inst *user, *t;
        usize operand;
        u32 zeros;
    };
    Function& f_;
    UseLists uses_;
    usize known_;
    Vec<Test> tests_;

    bool read_once(const Inst* i) const {
        const auto r = uses_.of(i);
        return r.end() - r.begin() == 1;
    }
    static bool tests_zeros(const Inst* t, bool all, u32& zeros) {
        if (!is_int_compare(t->op) || t->ops[0]->ty != Ty::I32) return false;
        if (!t->ops[1]->is_const() || t->ops[0]->is_const()) return false;
        const u32 c = u32(t->ops[1]->imm);
        switch (all ? t->op : inverted_compare(t->op)) {
            case Op::Ult: zeros = 0u - c; return std::has_single_bit(c);
            case Op::Ule: zeros = 0u - (c + 1); return std::has_single_bit(c + 1);
            case Op::Eq: zeros = ~0u; return c == 0;
            case Op::Sge: zeros = 1u << 31; return c == 0;
            case Op::Sgt: zeros = 1u << 31; return c == ~0u;
            default: return false;
        }
    }
    void collect(Inst* join, bool all, int depth) {
        for (usize k = 0; k < 2; ++k) {
            Inst* x = join->ops[k];
            if (usize(x->id) >= known_ || x->is_const() || !read_once(x)) continue;
            u32 zeros = 0;
            if (x->op == join->op && depth < 8) collect(x, all, depth + 1);
            else if (tests_zeros(x, all, zeros)) tests_.push_back({join, x, k, zeros});
        }
    }
    bool join_alike(Inst* i) {
        const bool all = i->op == Op::And;
        for (usize first = 0; first < tests_.size(); ++first) {
            Vec<const Test*> alike;
            for (usize k = first; k < tests_.size(); ++k)
                if (tests_[k].zeros == tests_[first].zeros) alike.push_back(&tests_[k]);
            if (alike.size() < 2) continue;
            IRBuilder ib = IRBuilder(f_).before(i);
            Inst* u = alike[0]->t->ops[0];
            for (usize k = 1; k < alike.size(); ++k) u = ib.make(Op::Or, Ty::I32, {u, alike[k]->t->ops[0]});
            const u32 zeros = tests_[first].zeros;
            if (zeros != ~0u) u = ib.make(Op::And, Ty::I32, {u, ib.constant(Ty::I32, i32(zeros))});
            Inst* t = ib.make(all ? Op::Eq : Op::Ne, Ty::I32, {u, ib.constant(Ty::I32, 0)});
            for (const Test* s : alike)
                set_operand(s->user, s->operand, IRBuilder(f_).entry_const(Ty::I32, all));
            Inst* rest = ib.make(i->op, Ty::I32, {i->ops[0], i->ops[1]});
            set_operands(i, {rest, t});
            return true;
        }
        return false;
    }
};

static bool join_tests(Function& f) { return TestJoiner(f).run(); }

static bool slow_doubles() {
    const int sm = Cuda::arch.sm;
    return sm == 75 || sm == 86 || sm == 89 || sm == 103 || sm == 120;
}

class DoublesAsIntegers {
   public:
    explicit DoublesAsIntegers(Function& f) : f_(f) {}
    bool run() {
        bool any = false;
        work_ = listed_insts_of(f_);
        for (usize at = 0; at < work_.size(); ++at) {
            Inst* i = work_[at];
            IRBuilder ib = IRBuilder(f_).before(i);
            ib_ = &ib;
            if ((i->op == Op::FMax || i->op == Op::FMin) && i->ty == Ty::F64) any |= choose_extreme(i);
            else if (is_fcompare(i->op) && i->ops[0]->ty == Ty::F64) any |= replace(i, compare(i));
        }
        return any;
    }

   private:
    static constexpr i64 infinity = 0x7ff0000000000000, lowest = INT64_MIN;
    static constexpr i64 minus_infinity = lowest | infinity;
    Function& f_;
    IRBuilder* ib_ = nullptr;
    Vec<Inst*> work_;

    static bool is_number(const Inst* v) {
        const auto literal_number = [](const Inst* c) { return c->op == Op::FConst && c->fimm == c->fimm; };
        return literal_number(v) || v->op == Op::SIToF || v->op == Op::UIToF
            || ((v->op == Op::FMax || v->op == Op::FMin) && literal_number(v->ops[1]));
    }

    Inst* bits(Inst* v) { return ib_->make(Op::Bitcast, Ty::I64, {v}); }
    Inst* constant(i64 k) { return ib_->constant(Ty::I64, k); }
    Inst* test(Op op, Inst* x, i64 k) { return ib_->make(op, Ty::I32, {x, constant(k)}); }
    Inst* both(Inst* x, Inst* y) { return ib_->make(Op::And, Ty::I32, {x, y}); }
    Inst* either(Inst* x, Inst* y) { return ib_->make(Op::Or, Ty::I32, {x, y}); }
    Inst* without_sign(Inst* x) { return ib_->make(Op::And, Ty::I64, {x, constant(INT64_MAX)}); }
    Inst* test_number(Inst* x) { return test(Op::Ule, without_sign(x), infinity); }
    Inst* test_zeros(Op op, Inst* x, Inst* y) {
        return test(op, without_sign(ib_->make(Op::Or, Ty::I64, {x, y})), 0);
    }
    Inst* ordered(Inst* x) {
        Inst* sign = ib_->make(Op::Sar, Ty::I64, {x, constant(63)});
        return ib_->make(Op::Xor, Ty::I64, {x, without_sign(sign)});
    }

    Inst* after(Inst* a, Inst* b, bool or_same) {
        Inst *x = bits(a), *y = bits(b);
        Inst* zeros = test_zeros(or_same ? Op::Eq : Op::Ne, x, y);
        Inst *first = ordered(x), *second = ordered(y);
        Inst* r = ib_->make(or_same ? Op::Sge : Op::Sgt, Ty::I32, {first, second});
        r = or_same ? either(r, zeros) : both(r, zeros);
        if (!is_number(a)) r = both(r, test_number(x));
        if (!is_number(b)) r = both(r, test_number(y));
        return r;
    }

    bool choose_extreme(Inst* i) {
        Inst *a = i->ops[0], *b = i->ops[1], *c = nullptr;
        if (a == b || a->op == Op::FConst || (b->op == Op::FConst && !std::isfinite(b->fimm))) return false;
        const bool largest = i->op == Op::FMax;
        if (b->op == Op::FConst) {
            c = ib_->make(largest ? Op::FGt : Op::FLt, Ty::I32, {a, b});
            work_.push_back(c);
        } else {
            c = largest ? after(a, b, false) : after(b, a, false);
        }
        set_form(i, Op::Select, {c, a, b});
        return true;
    }

    Inst* compare(const Inst* i) {
        Inst *a = i->ops[0], *b = i->ops[1];
        if (a == b) {
            if (i->op == Op::FNe) return test(Op::Ugt, without_sign(bits(a)), infinity);
            return i->op == Op::FEq ? test_number(bits(a)) : nullptr;
        }
        if (a->op == Op::FConst && b->op == Op::FConst) return nullptr;
        if (b->op == Op::FConst) return compare_with(i->op, a, b->fimm);
        if (a->op == Op::FConst) return compare_with(turned_around(i->op), b, a->fimm);
        switch (i->op) {
            case Op::FEq:
            case Op::FNe: return equal(i->op, a, b);
            case Op::FGt:
            case Op::FGe: return after(a, b, i->op == Op::FGe);
            default: return after(b, a, i->op == Op::FLe);
        }
    }
    static Op turned_around(Op op) {
        switch (op) {
            case Op::FLt: return Op::FGt;
            case Op::FGt: return Op::FLt;
            case Op::FLe: return Op::FGe;
            case Op::FGe: return Op::FLe;
            default: return op;
        }
    }
    Inst* equal(Op op, Inst* a, Inst* b) {
        Inst *x = bits(a), *y = bits(b);
        Inst* zeros = test_zeros(Op::Eq, x, y);
        Inst* same = ib_->make(Op::Eq, Ty::I32, {x, y});
        if (!is_number(a)) same = both(same, test_number(x));
        Inst* r = either(same, zeros);
        return op == Op::FEq ? r : ib_->make(Op::Eq, Ty::I32, {r, ib_->constant(Ty::I32, 0)});
    }
    Inst* compare_with(Op op, Inst* a, f64 c) {
        if (!std::isfinite(c)) return nullptr;
        const i64 k = std::bit_cast<i64>(c);
        Inst* x = bits(a);
        if (op == Op::FEq || op == Op::FNe) {
            const Op same = op == Op::FEq ? Op::Eq : Op::Ne;
            return c == 0 ? test(same, without_sign(x), 0) : test(same, x, k);
        }
        if (op == Op::FLt || op == Op::FLe) {
            const bool less = op == Op::FLt;
            Inst* below = nullptr;
            if (c > 0) below = test(less ? Op::Slt : Op::Sle, x, k);
            else if (c < 0) below = test(less ? Op::Ugt : Op::Uge, x, k);
            else below = less ? test(Op::Ugt, x, lowest) : test(Op::Sle, x, 0);
            return both(below, test(Op::Ule, x, minus_infinity));
        }
        const bool more = op == Op::FGt;
        Inst* above = nullptr;
        if (c > 0) above = test(more ? Op::Sgt : Op::Sge, x, k);
        else if (c < 0) above = test(more ? Op::Ult : Op::Ule, x, k);
        else above = more ? test(Op::Sgt, x, 0) : test(Op::Ule, x, lowest);
        return both(above, test(Op::Sle, x, infinity));
    }

    static bool replace(Inst* i, const Inst* by) {
        if (!by) return false;
        i->set_op(by->op);
        set_operands(i, by->ops);
        return true;
    }
};

static bool doubles_as_integers(Function& f) { return slow_doubles() && DoublesAsIntegers(f).run(); }

}
