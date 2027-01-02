// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool is_quotient(const Inst* i) { return i->op == Op::SDiv || i->op == Op::UDiv; }
static bool is_remainder(const Inst* i) { return i->op == Op::SRem || i->op == Op::URem; }
static bool is_signed_division(const Inst* i) { return i->op == Op::SDiv || i->op == Op::SRem; }
static bool same_number(const Inst* a, const Inst* b) {
    return a == b || (a->is_const() && b->is_const() && a->imm == b->imm);
}

class LongDivisions {
   public:
    explicit LongDivisions(Function& f) : f_(f) {}
    bool run() {
        bool any = false;
        UnorderedSet<const Block*> far;
        for (usize n = 0; n < f_.blocks.size() && f_.blocks.size() < most_blocks; ++n) {
            Block* b = f_.blocks[n];
            if (far.contains(b)) continue;
            for (usize k = 0; k < b->insts.size(); ++k) {
                if (!divides(b->insts[k])) continue;
                const Division d = division_at(b, k);
                if (surely_large(d.x) || surely_large(d.y)) continue;
                any = true;
                if (upper_zero(d.x) && upper_zero(d.y)) {
                    IRBuilder ib = IRBuilder(f_).at(b, k);
                    const Results r = divide_halves(ib, d);
                    if (d.quotient) set_form(d.quotient, Op::Copy, {r.quotient});
                    if (d.remainder) set_form(d.remainder, Op::Copy, {r.remainder});
                    continue;
                }
                far.insert(branch_by_size(b, k, d));
                break;
            }
        }
        if (any) number_blocks(f_);
        return any;
    }

   private:
    static constexpr usize most_blocks = 4000;
    struct Division {
        Inst *x, *y;
        Inst *quotient, *remainder;
        bool is_signed;
    };
    struct Results {
        Inst *quotient = nullptr, *remainder = nullptr;
    };
    Function& f_;

    static bool divides(const Inst* i) { return i->ty == Ty::I64 && is_div(i->op) && !i->ops[1]->is_const(); }
    static bool surely_large(const Inst* v) {
        const Inst* c = v->op == Op::Mul ? v->ops[1] : v;
        return c->is_const() && u64(c->imm) >> 32;
    }
    static Division division_at(const Block* b, usize k) {
        Inst* i = b->insts[k];
        Division d{i->ops[0], i->ops[1], nullptr, nullptr, is_signed_division(i)};
        (is_quotient(i) ? d.quotient : d.remainder) = i;
        for (usize j = k + 1; j < b->insts.size() && !(d.quotient && d.remainder); ++j) {
            Inst* o = b->insts[j];
            if (!divides(o) || o->ops[0] != d.x || o->ops[1] != d.y || is_signed_division(o) != d.is_signed) continue;
            if (Inst*& missing = is_quotient(o) ? d.quotient : d.remainder; !missing) missing = o;
        }
        return d;
    }

    static Results divide_halves(IRBuilder& ib, const Division& d) {
        Inst *x = ib.make(Op::Trunc, Ty::I32, {d.x}), *y = ib.make(Op::Trunc, Ty::I32, {d.y}), *q = nullptr;
        Results r;
        if (d.quotient) {
            q = ib.make(Op::UDiv, Ty::I32, {x, y});
            r.quotient = ib.make(Op::ZExt, Ty::I64, {q});
        }
        if (d.remainder) {
            Inst* rest = q ? ib.make(Op::Sub, Ty::I32, {x, ib.make(Op::Mul, Ty::I32, {q, y})})
                : ib.make(Op::URem, Ty::I32, {x, y});
            r.remainder = ib.make(Op::ZExt, Ty::I64, {rest});
        }
        return r;
    }
    static Results divide_whole(IRBuilder& ib, const Division& d) {
        Results r;
        if (d.quotient) r.quotient = ib.make(d.is_signed ? Op::SDiv : Op::UDiv, Ty::I64, {d.x, d.y});
        if (d.remainder && d.quotient)
            r.remainder = ib.make(Op::Sub, Ty::I64, {d.x, ib.make(Op::Mul, Ty::I64, {r.quotient, d.y})});
        else if (d.remainder) r.remainder = ib.make(d.is_signed ? Op::SRem : Op::URem, Ty::I64, {d.x, d.y});
        return r;
    }

    Block* branch_by_size(Block* b, usize k, const Division& d) {
        for (const Inst* i : {d.quotient, d.remainder})
            if (i) b->erase_inst(i);
        Block *rest = split_block(f_, b, k), *near = f_.new_block(), *far = f_.new_block();
        near->count = far->count = b->count, near->loop_depth = far->loop_depth = b->loop_depth;
        IRBuilder ib = IRBuilder(f_).at_end(b);
        Inst* both = upper_zero(d.x) ? d.y : upper_zero(d.y) ? d.x : ib.make(Op::Or, Ty::I64, {d.x, d.y});
        Inst* high = ib.make(Op::Shr, Ty::I64, {both, ib.constant(Ty::I64, 32)});
        high = ib.make(Op::Trunc, Ty::I32, {high});
        ib.branch(ib.cmp(Op::Eq, high, ib.constant(Ty::I32, 0)), near, far);
        IRBuilder in_near = IRBuilder(f_).at_end(near), in_far = IRBuilder(f_).at_end(far);
        const Results small = divide_halves(in_near, d);
        in_near.branch(nullptr, rest);
        const Results large = divide_whole(in_far, d);
        in_far.branch(nullptr, rest);
        usize at = 0;
        auto join = [&](Inst* i, Inst* s, Inst* l) {
            if (!i) return;
            set_form(i, Op::Phi, {s, l});
            rest->insert_at(at++, i);
        };
        join(d.quotient, small.quotient, large.quotient);
        join(d.remainder, small.remainder, large.remainder);
        return far;
    }
};

static bool short_divisions(Function& f) { return LongDivisions(f).run(); }

static Inst* rejoined_dividend(const Inst* product, const Inst* remainder) {
    if (product->op != Op::Mul || !is_remainder(remainder)) return nullptr;
    for (usize k = 0; k < 2; ++k) {
        const Inst *q = product->ops[k], *y = product->ops[1 - k];
        if (q->op != (remainder->op == Op::SRem ? Op::SDiv : Op::UDiv) || q->ops[0] != remainder->ops[0]) continue;
        if (same_number(q->ops[1], y) && same_number(remainder->ops[1], y)) return q->ops[0];
    }
    return nullptr;
}

static bool rejoined(Function& f) {
    bool any = false;
    for (Inst* i : insts_of(f)) {
        if (i->op != Op::Add || (i->ty != Ty::I32 && i->ty != Ty::I64)) continue;
        Inst* x = rejoined_dividend(i->ops[0], i->ops[1]);
        if (!x) x = rejoined_dividend(i->ops[1], i->ops[0]);
        if (!x) continue;
        set_form(i, Op::Copy, {x});
        i->nsw = i->whole = i->step = false;
        any = true;
    }
    return any;
}

static bool remainders_of_quotients(Function& f) {
    Vec<Inst*> quotients;
    for (Inst* i : insts_of(f))
        if (is_quotient(i) && !i->ops[1]->is_const()) quotients.push_back(i);
    if (quotients.empty()) return false;
    compute_dominators(f);
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* r = b->insts[k];
            if (!is_remainder(r) || r->ops[1]->is_const()) continue;
            for (Inst* q : quotients) {
                if (q->op != (r->op == Op::SRem ? Op::SDiv : Op::UDiv) || q->ty != r->ty) continue;
                if (q->ops[0] != r->ops[0] || q->ops[1] != r->ops[1]) continue;
                if (q->block == b) {
                    const usize at = b->index_of(q);
                    if (at > k) b->erase_at(at), b->insert_at(k++, q);
                } else if (!dominates(q->block, b)) {
                    continue;
                }
                Inst* product = IRBuilder(f).at(b, k).make(Op::Mul, r->ty, {q, r->ops[1]});
                set_form(r, Op::Sub, {r->ops[0], product});
                any = true;
                break;
            }
        }
    return any;
}

static bool precedes(const Inst* x, const Inst* y) {
    if (x->block != y->block) return dominates(x->block, y->block);
    return x->block->index_of(x) < y->block->index_of(y);
}

static bool nested_divisions(Function& f) {
    Vec<Inst*> all;
    for (Inst* i : insts_of(f))
        if (i->ty == Ty::I32 && is_signed_division(i) && !i->ops[1]->is_const()) all.push_back(i);
    if (all.size() < 3) return false;
    compute_dominators(f);
    auto nest = [&](Inst* z, Inst* a, Inst* b) {
        for (Inst* q : all) {
            if (q == z || q->op != Op::SDiv || q->ops[0] != z->ops[0] || q->ops[1] != a) continue;
            if (none_of(all, [&](const Inst* o) { return o != z && o->ops[0] == q && o->ops[1] == b; })) continue;
            if (!precedes(q, z)) {
                if (!precedes(z, q)) continue;
                q->block->erase_at(q->block->index_of(q));
                z->block->insert_at(z->block->index_of(z), q);
            }
            set_operands(z, {q, b});
            return true;
        }
        return false;
    };
    bool any = false;
    for (Inst* z : all) {
        const Inst* p = z->ops[1];
        if (z->op != Op::SDiv || p->op != Op::Mul || !p->nsw) continue;
        any |= nest(z, p->ops[0], p->ops[1]) || nest(z, p->ops[1], p->ops[0]);
    }
    return any;
}

static bool is_rest_of(const Inst* v, const Inst* n, Signs& signs) {
    if (v->op == Op::SRem && v->ops[1] == n) return signs.positive(v->ops[0], v->block);
    if (v->op != Op::Sub || v->ops[1]->op != Op::Mul) return false;
    const Inst* product = v->ops[1];
    for (usize k = 0; k < 2; ++k) {
        const Inst* q = product->ops[k];
        if (product->ops[1 - k] == n && q->op == Op::SDiv && q->ops[0] == v->ops[0] && q->ops[1] == n)
            return signs.positive(v->ops[0], v->block);
    }
    return false;
}

struct WrappedSum {
    const Inst* n;
    Inst* x = nullptr;
    i64 c = 0;
    bool with_n = false;

    bool add(Inst* v, int depth = 0) {
        if (v->is_const()) return c += i32(v->imm), true;
        if (v == n) return !exchange(with_n, true);
        if (v->op == Op::Add && (v->nsw || v->whole || v->step) && depth < 4)
            return add(v->ops[0], depth + 1) && add(v->ops[1], depth + 1);
        if (v->op == Op::Sub && v->nsw && v->ops[1]->is_const() && depth < 4)
            return c -= i32(v->ops[1]->imm), add(v->ops[0], depth + 1);
        return !exchange(x, v);
    }
};

static Inst* make_size(IRBuilder& ib, Inst* v, Inst* below_zero) {
    return ib.select(below_zero, ib.make(Op::Neg, Ty::I32, {v}), v);
}

static bool wrap_around(Function& f) {
    Vec<Inst*> found;
    for (Inst* i : insts_of(f))
        if (i->ty == Ty::I32 && i->op == Op::SRem && !i->ops[1]->is_const()
            && (i->ops[0]->op == Op::Add || i->ops[0]->op == Op::Sub))
            found.push_back(i);
    if (found.empty()) return false;
    Signs signs(f);
    bool any = false;
    for (Inst* r : found) {
        Inst *sum = r->ops[0], *n = r->ops[1];
        WrappedSum s{n};
        if ((!sum->nsw && !sum->whole) || !s.add(sum) || !s.x) continue;
        if (s.c < -1 || s.c > 1 || (s.c == 0 && !s.with_n) || !is_rest_of(s.x, n, signs)) continue;
        const bool twice = s.with_n && (s.c > 0 || (s.c < 0 && !signs.positive(n, r->block)));
        IRBuilder ib = IRBuilder(f).before(r);
        Inst *zero = ib.constant(Ty::I32, 0), *negative = ib.cmp(Op::Slt, sum, zero);
        Inst *rest = make_size(ib, sum, negative), *size = make_size(ib, n, ib.cmp(Op::Slt, n, zero));
        for (int times = 0; times < 1 + twice; ++times) {
            Inst* reaches = ib.cmp(Op::Uge, rest, size);
            rest = ib.select(reaches, ib.make(Op::Sub, Ty::I32, {rest, size}), rest);
        }
        set_form(r, Op::Select, {negative, ib.make(Op::Neg, Ty::I32, {rest}), rest});
        r->nsw = false;
        any = true;
    }
    return any;
}

static bool half_signed_divisions(Function& f) {
    Vec<Inst*> found;
    for (Inst* i : insts_of(f))
        if (i->ty == Ty::I32 && is_signed_division(i) && !i->ops[1]->is_const()) found.push_back(i);
    if (found.empty()) return false;
    Signs signs(f);
    bool any = false;
    for (Inst* i : found) {
        Inst *x = i->ops[0], *y = i->ops[1];
        const bool positive_x = signs.positive(x, i->block), quotient = i->op == Op::SDiv;
        if (positive_x == signs.positive(y, i->block)) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        Inst *other = positive_x ? y : x, *negative = ib.cmp(Op::Slt, other, ib.constant(Ty::I32, 0));
        (positive_x ? y : x) = make_size(ib, other, negative);
        if (!quotient && positive_x) {
            set_form(i, Op::URem, {x, y});
        } else {
            Inst* size = ib.make(quotient ? Op::UDiv : Op::URem, Ty::I32, {x, y});
            set_form(i, Op::Select, {negative, ib.make(Op::Neg, Ty::I32, {size}), size});
        }
        i->nsw = false;
        any = true;
    }
    return any;
}

static void mask_rests(Function& f) {
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Sub || i->ty != Ty::I32) continue;
        const Inst* rounded = i->ops[1];
        if (rounded->op != Op::And || rounded->ops[0] != i->ops[0] || !rounded->ops[1]->is_const()) continue;
        const i32 mask = i32(~u32(rounded->ops[1]->imm));
        set_form(i, Op::And, {i->ops[0], IRBuilder(f).entry_const(Ty::I32, mask)});
    }
}

static bool unsigned_divisions(Function& f) {
    auto may_be_unsigned = [](const Inst* i) {
        if (is_signed_division(i)) return !i->ops[1]->is_const() || i->ops[1]->imm > 0;
        if (i->ty != Ty::I32) return false;
        return (i->op == Op::Sar && i->ops[1]->is_const() && i->ops[1]->imm > 0)
            || (i->op == Op::Shr && i->ops[1]->is_const(31));
    };
    Vec<Inst*> found;
    for (Inst* i : insts_of(f))
        if (may_be_unsigned(i)) found.push_back(i);
    if (found.empty()) return false;
    Signs signs(f);
    bool any = false, corrected = false;
    for (Inst* i : found) {
        if (!signs.positive(i->ops[1], i->block) || !signs.positive(i->ops[0], i->block)) continue;
        any = true;
        if ((i->op == Op::Sar || i->op == Op::Shr) && i->ops[1]->is_const(31))
            set_form(i, Op::Copy, {IRBuilder(f).entry_const(Ty::I32, 0)}), corrected = true;
        else i->set_op(i->op == Op::SDiv ? Op::UDiv : i->op == Op::Sar ? Op::Shr : Op::URem);
    }
    if (corrected) {
        drop_copies(f), simplify(f), eliminate_dead_code(f);
        mask_rests(f);
    }
    return any;
}

static bool power_of_two(const Inst* v, int depth = 0, const Inst* self = nullptr) {
    if (v == self) return true;
    if (v->is_const()) return std::has_single_bit(v->ty == Ty::I32 ? u64(u32(v->imm)) : u64(v->imm));
    if (depth > 6) return false;
    auto operand = [&](usize k) { return power_of_two(v->ops[k], depth + 1, self); };
    switch (v->op) {
        case Op::Shl:
        case Op::ZExt:
        case Op::Copy: return operand(0);
        case Op::Mul: return operand(0) && operand(1);
        case Op::Select: return operand(1) && operand(2);
        case Op::Phi:
            return !self
                && std::ranges::all_of(v->ops, [&](const Inst* o) { return power_of_two(o, depth + 1, v); });
        default: return false;
    }
}

static bool divide_by_powers(Function& f) {
    Vec<Inst*> found;
    for (Inst* i : insts_of(f))
        if (is_remainder(i) && !i->ops[1]->is_const() && power_of_two(i->ops[1])) found.push_back(i);
    if (found.empty()) return false;
    Vec<u8> sign_read(usize(f.next_id), 0);
    for (const Inst* i : insts_of(f)) {
        const bool zero_test = (i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->is_const(0);
        for (const Inst* o : i->ops)
            if (o->op == Op::SRem && !zero_test) sign_read[usize(o->id)] = 1;
    }
    bool any = false;
    for (Inst* i : found) {
        const u64 largest = i->ty == Ty::I32 ? INT32_MAX : INT64_MAX;
        if (i->op == Op::SRem && sign_read[usize(i->id)] && known_umax(i->ops[0]) > largest) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        set_form(i, Op::And, {i->ops[0], ib.make(Op::Add, i->ty, {i->ops[1], ib.constant(i->ty, -1)})});
        any = true;
    }
    return any;
}

static bool small_quotients(Function& f) {
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Sar || i->ty != Ty::I32 || !i->ops[1]->is_const()) continue;
        const i64 shift = i->ops[1]->imm;
        if (shift <= 0 || shift > 30) continue;
        const Inst *sum = i->ops[0], *product = sum->op == Op::MulHS ? sum : nullptr;
        if (sum->op == Op::Add)
            for (usize k = 0; k < 2; ++k)
                if (sum->ops[k]->op == Op::MulHS && sum->ops[k]->ops[0] == sum->ops[1 - k]) product = sum->ops[k];
        if (!product || product->ty != Ty::I32 || !product->ops[1]->is_const()) continue;
        const bool with_x = product != sum;
        Inst* x = product->ops[0];
        const Bounds n = bounds(x);
        const i64 m = i32(product->ops[1]->imm), factor = with_x ? m + (i64{1} << 32) : m;
        if (n.lo < 0 || factor <= 0 || with_x == (m > 0)) continue;
        const i64 power = i64{1} << (32 + shift), divisor = (power + factor - 1) / factor;
        auto exact = [&](i64 by, i64 of) {
            return by * divisor >= of && (static_cast<__int128>(by) * divisor - of) * n.hi < of;
        };
        if (divisor < 3 || !exact(factor, power)) continue;
        for (i64 k = 0; k < shift + with_x; ++k) {
            const i64 of = i64{1} << (32 + k), by = (of + divisor - 1) / divisor;
            if (by >> 32 || !exact(by, of)) continue;
            IRBuilder ib = IRBuilder(f).before(i);
            Inst* q = ib.make(Op::MulHU, Ty::I32, {x, ib.constant(Ty::I32, i32(by))});
            i->nsw = false;
            if (k) set_form(i, Op::Shr, {q, ib.constant(Ty::I32, k)});
            else set_form(i, Op::Copy, {q});
            any = true;
            break;
        }
    }
    return any;
}

class DivisionExpander {
   public:
    explicit DivisionExpander(Function& f) : f_(f), signs_(f) {}
    bool run() {
        for (Inst* i : insts_of(f_)) {
            restore_remainder(i);
            if (is_wanted(i)) found_.push_back(i);
        }
        if (found_.empty()) return false;
        find_zero_tests();
        for (Inst* i : found_) expand(i);
        return true;
    }

   private:
    Function& f_;
    Signs signs_;
    Vec<Inst*> found_;
    UnorderedMap<const Inst*, Vec<Inst*>> zero_tests_;
    UnorderedSet<const Inst*> read_;

    static bool is_wanted(const Inst* i) { return i->ty == Ty::I32 && is_div(i->op) && !i->ops[1]->is_const(); }
    static void restore_remainder(Inst* i) {
        if (i->op != Op::Sub || i->ty != Ty::I32 || i->ops[1]->op != Op::Mul) return;
        const Inst* product = i->ops[1];
        for (usize k = 0; k < 2; ++k) {
            const Inst* q = product->ops[k];
            if (!is_quotient(q) || !is_wanted(q) || q->ops[0] != i->ops[0] || q->ops[1] != product->ops[1 - k])
                continue;
            set_form(i, q->op == Op::SDiv ? Op::SRem : Op::URem, {q->ops[0], q->ops[1]});
            i->nsw = i->whole = i->step = false;
            return;
        }
    }
    void find_zero_tests() {
        for (const Inst* i : found_)
            if (is_remainder(i)) zero_tests_[i];
        for (Inst* i : insts_of(f_))
            for (const Inst* o : i->ops) {
                const auto tests = zero_tests_.find(o);
                if (tests == zero_tests_.end()) continue;
                const bool zero_test = (i->op == Op::Eq || i->op == Op::Ne) && i->ops[0] == o && i->ops[1]->is_const(0);
                if (zero_test) tests->second.push_back(i);
                else read_.insert(o);
            }
    }
    static Function* reciprocal() {
        static Function* const made = pure_device_function("__ftl_reciprocal",
            "ptx:{ .reg .f32 a; .reg .b32 b; cvt.rp.f32.u32 a, %1; rcp.approx.ftz.f32 a, a; mov.b32 b, a;"
            " add.s32 b, b, 268435454; mov.b32 a, b; cvt.rzi.ftz.u32.f32 %0, a; }", Ty::I32, {Ty::I32});
        return made;
    }

    void expand(Inst* i) {
        const bool is_signed = is_signed_division(i), quotient = is_quotient(i);
        Inst *x = i->ops[0], *y = i->ops[1], *a = x, *b = y;
        IRBuilder ib = IRBuilder(f_).before(i);
        Inst* zero = ib.constant(Ty::I32, 0);
        auto size = [&](Inst* v) {
            return signs_.positive(v, i->block) ? v : make_size(ib, v, ib.cmp(Op::Slt, v, zero));
        };
        if (is_signed) b = size(y), a = size(x);
        const bool one_correction = is_signed || known_umax(x) <= 1ull << 31 || chosen_size(x)
            || signs_.positive(x, i->block);
        Inst *minus_b = ib.make(Op::Neg, Ty::I32, {b}), *z = ib.make(Op::Call, Ty::I32, {b});
        z->callee = reciprocal();
        Inst* error = ib.make(Op::Mul, Ty::I32, {z, minus_b});
        z = ib.make(Op::Add, Ty::I32, {ib.make(Op::MulHU, Ty::I32, {z, error}), z});
        Inst* q = ib.make(Op::MulHU, Ty::I32, {z, a});
        Inst* r = ib.make(Op::Add, Ty::I32, {ib.make(Op::Mul, Ty::I32, {q, minus_b}), a});
        if (!quotient && one_correction && !read_.contains(i)) {
            for (Inst* test : zero_tests_[i]) test_uncorrected(test, r, b);
            set_form(i, Op::Copy, {r});
            return;
        }
        for (int left = one_correction ? 1 : 2; left > 0; --left) {
            Inst* small = ib.cmp(Op::Uge, r, b);
            if (quotient) q = ib.select(small, ib.make(Op::Add, Ty::I32, {q, ib.constant(Ty::I32, 1)}), q);
            if (!quotient || left > 1) r = ib.select(small, ib.make(Op::Add, Ty::I32, {r, minus_b}), r);
        }
        Inst* v = quotient ? q : r;
        const bool sign_x = a != x, sign_y = quotient && b != y;
        if (sign_x || sign_y) {
            Inst* sign = !sign_y ? x : !sign_x ? y : ib.make(Op::Xor, Ty::I32, {x, y});
            Inst* negative = ib.cmp(Op::Slt, sign, zero);
            set_form(i, Op::Select, {negative, ib.make(Op::Neg, Ty::I32, {v}), v});
        } else set_form(i, Op::Copy, {v});
        i->nsw = i->whole = i->step = false;
    }
    void test_uncorrected(Inst* test, Inst* r, Inst* b) {
        IRBuilder ib = IRBuilder(f_).before(test);
        Inst *is_zero = ib.cmp(test->op, r, ib.constant(Ty::I32, 0)), *is_divisor = ib.cmp(test->op, r, b);
        set_form(test, test->op == Op::Eq ? Op::Or : Op::And, {is_zero, is_divisor});
    }
};

static bool expand_divisions(Function& f) { return DivisionExpander(f).run(); }

}
