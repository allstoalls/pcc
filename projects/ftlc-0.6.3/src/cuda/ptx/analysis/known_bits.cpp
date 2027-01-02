// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool integer(Ty t) { return t == Ty::I32 || t == Ty::I64; }

static bool used_once(const Vec<u32>& uses, const Inst* v) { return usize(v->id) < uses.size() && uses[v->id] == 1; }

static bool is_signed_order(Op op) { return op == Op::Slt || op == Op::Sle || op == Op::Sgt || op == Op::Sge; }

static i64 constant_factor(const Inst* v, i64 largest_shift) {
    if ((v->op != Op::Shl && v->op != Op::Mul) || !v->ops[1]->is_const()) return 0;
    const i64 c = v->ops[1]->imm;
    if (v->op == Op::Shl) return c >= 0 && c <= largest_shift ? i64{1} << c : 0;
    return c > 0 && c <= 4096 ? c : 0;
}

class KnownBits {
   public:
    struct Bits {
        u64 zero = 0, one = 0;
        [[nodiscard]] u64 known() const { return zero | one; }
    };
    explicit KnownBits(Function& f) : bits_(usize(f.next_id)), seen_(usize(f.next_id), 0) {
        constexpr int most_rounds = 12;
        compute_rpo(f);
        Vec<Block*> order = f.blocks;
        stable_sort(order, {}, &Block::rpo);
        for (int round = 0; round < most_rounds && !settled_; ++round) settled_ = !improve(order, round);
    }

    static u64 mask(Ty t) { return t == Ty::I64 ? ~u64{0} : 0xFFFFFFFFu; }
    [[nodiscard]] Bits of(const Inst* v) const {
        if (v->is_const()) return of_constant(v);
        const usize k = usize(v->id);
        return settled_ && k < seen_.size() && seen_[k] ? bits_[k] : Bits{};
    }
    [[nodiscard]] u64 least(const Inst* v) const { return of(v).one; }
    [[nodiscard]] u64 most(const Inst* v) const { return ~of(v).zero & mask(v->ty); }

    [[nodiscard]] int decide(const Inst* i) const {
        const Inst *x = i->ops[0], *y = i->ops[1];
        if (!integer(x->ty)) return -1;
        if ((i->op == Op::Ule || i->op == Op::Ugt) && element_of(y, x)) return i->op == Op::Ule;
        if ((i->op == Op::Uge || i->op == Op::Ult) && element_of(x, y)) return i->op == Op::Uge;
        const Bits a = of(x), b = of(y);
        if (!a.known() && !b.known()) return -1;
        if (i->op == Op::Eq || i->op == Op::Ne) {
            const bool differ = (a.one & b.zero) | (a.zero & b.one);
            return differ ? i->op == Op::Ne : -1;
        }
        return decide_order(i->op, a, b, mask(x->ty));
    }

   private:
    Vec<Bits> bits_;
    Vec<u8> seen_;
    bool settled_ = false;

    static Bits of_constant(const Inst* v) { return {~u64(v->imm) & mask(v->ty), u64(v->imm) & mask(v->ty)}; }

    [[nodiscard]] bool element_of(const Inst* q, const Inst* p) const {
        return q->op == Op::Add && q->inbounds && q->ops[0] == p && (of(q->ops[1]).zero & ~(mask(q->ty) >> 1));
    }

    static int decide_order(Op op, Bits a, Bits b, u64 all) {
        const u64 sign = all ^ (all >> 1);
        u64 a_least = a.one, a_most = ~a.zero & all, b_least = b.one, b_most = ~b.zero & all;
        if (is_signed_order(op)) {
            if (!(a.known() & sign) || !(b.known() & sign)) return -1;
            a_least ^= sign, a_most ^= sign, b_least ^= sign, b_most ^= sign;
            op = op == Op::Slt ? Op::Ult : op == Op::Sle ? Op::Ule : op == Op::Sgt ? Op::Ugt : Op::Uge;
        }
        if (op == Op::Ugt || op == Op::Ule)
            return a_most <= b_least ? op == Op::Ule : a_least > b_most ? op == Op::Ugt : -1;
        return a_most < b_least ? op == Op::Ult : a_least >= b_most ? op == Op::Uge : -1;
    }

    bool improve(const Vec<Block*>& order, int round) {
        bool changed = false;
        for (const Block* b : order) {
            if (b->rpo < 0) continue;
            for (const Inst* i : b->insts) {
                if (!integer(i->ty) || i->is_const()) continue;
                bool ready = true;
                Bits n = find_bits(i, ready);
                if (ready) changed |= update(i, n, round);
            }
        }
        return changed;
    }
    bool update(const Inst* i, Bits n, int round) {
        Bits& before = bits_[i->id];
        if (seen_[i->id]) {
            n.zero &= before.zero, n.one &= before.one;
            if (n.zero == before.zero && n.one == before.one) return false;
            if (round > 2 && i->op == Op::Phi) {
                const u64 lost = before.known() & ~n.known(), low = (lost & (0 - lost)) - 1;
                n.zero &= low, n.one &= low;
            }
        }
        before = n, seen_[i->id] = 1;
        return true;
    }

    Bits get(const Inst* v, bool& ready) const {
        if (v->is_const()) return of_constant(v);
        if (!v->block || usize(v->id) >= seen_.size() || !integer(v->ty)) return {};
        if (!seen_[v->id]) ready = false;
        return bits_[v->id];
    }

    static Bits at_most(u64 m, u64 all) { return {all & ~(m ? ~u64{0} >> std::countl_zero(m) : 0), 0}; }
    static u64 low_bits(int n) { return n >= 64 ? ~u64{0} : (u64{1} << n) - 1; }

    static Bits sum(Bits a, Bits b, bool carry, u64 all) {
        const u64 low = a.one + b.one + carry, high = (~a.zero & all) + (~b.zero & all) + carry;
        const u64 low_carry = low ^ a.one ^ b.one, high_carry = high ^ (~a.zero & all) ^ (~b.zero & all);
        const u64 sure = a.known() & b.known() & ~(low_carry ^ high_carry);
        return {~low & sure & all, low & sure & all};
    }
    static Bits product(Bits a, Bits b, u64 all) {
        const int low = min(std::countr_one(a.known()), std::countr_one(b.known()));
        const int zeros = std::countr_one(a.zero) + std::countr_one(b.zero);
        Bits r;
        r.one = a.one * b.one & low_bits(low) & all;
        r.zero = ~r.one & low_bits(low) & all;
        r.zero |= low_bits(zeros) & all & ~r.one;
        const u64 x = ~a.zero & all, y = ~b.zero & all;
        if (!x || !y || x <= all / y) r.zero |= at_most(x * y, all).zero;
        return r;
    }
    Bits shifted(const Inst* i, u64 all, bool& ready) const {
        const Inst* by = i->ops[1];
        const bool constant = by->is_const() && u64(by->imm) < (i->ty == Ty::I64 ? 64u : 32u);
        if (!constant && i->op != Op::Shr) return {};
        const Bits a = get(i->ops[0], ready);
        if (!constant) return at_most(~a.zero & all, all);
        const int s = int(by->imm);
        if (i->op == Op::Shl) return {(a.zero << s | low_bits(s)) & all, a.one << s & all};
        const u64 top = all ^ (all >> s), sign = all ^ (all >> 1);
        if (i->op == Op::Shr) return {((a.zero >> s) | top) & all, a.one >> s};
        return {a.zero >> s | (a.zero & sign ? top : 0), a.one >> s | (a.one & sign ? top : 0)};
    }
    Bits meet(const Inst* phi, u64 all, bool& ready) const {
        Bits r{all, all};
        ready = false;
        for (const Inst* o : phi->ops) {
            bool here = true;
            const Bits b = get(o, here);
            if (here) r.zero &= b.zero, r.one &= b.one, ready = true;
        }
        return ready ? r : Bits{};
    }
    static Bits special_register(const Inst* i, u64 all) {
        if (!i->callee || !i->callee->ptx || i->ty != Ty::I32) return {};
        const StringView name = i->callee->name;
        const bool is_z = name.ends_with('z');
        if (name.starts_with("%tid.")) return at_most(is_z ? 63 : 1023, all);
        return name.starts_with("%ntid.") ? at_most(is_z ? 64 : 1024, all) : Bits{};
    }

    Bits find_bits(const Inst* i, bool& ready) const {
        const u64 all = mask(i->ty);
        const auto operand = [&](usize k) { return get(i->ops[k], ready); };
        const auto low_part = [&](u64 kept) {
            const Bits a = operand(0);
            return Bits{(a.zero | ~kept) & all, a.one & kept & all};
        };
        switch (i->op) {
            case Op::Phi: return meet(i, all, ready);
            case Op::Call: return special_register(i, all);
            case Op::Select: {
                const Bits a = operand(1), b = operand(2);
                return {a.zero & b.zero, a.one & b.one};
            }
            case Op::And: {
                const Bits a = operand(0), b = operand(1);
                return {a.zero | b.zero, a.one & b.one};
            }
            case Op::Or: {
                const Bits a = operand(0), b = operand(1);
                return {a.zero & b.zero, a.one | b.one};
            }
            case Op::Xor: {
                const Bits a = operand(0), b = operand(1);
                const u64 known = a.known() & b.known();
                return {known & ~(a.one ^ b.one), known & (a.one ^ b.one)};
            }
            case Op::Not: {
                const Bits a = operand(0);
                return {a.one, a.zero};
            }
            case Op::Add: {
                const Bits a = operand(0), b = operand(1);
                return sum(a, b, false, all);
            }
            case Op::Sub: {
                const Bits a = operand(0), b = operand(1);
                return sum(a, {b.one, b.zero}, true, all);
            }
            case Op::Mul: {
                const Bits a = operand(0), b = operand(1);
                return product(a, b, all);
            }
            case Op::Shl:
            case Op::Shr:
            case Op::Sar: return shifted(i, all, ready);
            case Op::Trunc:
            case Op::ZExt: return low_part(mask(i->ops[0]->ty));
            case Op::ZExt8: return low_part(0xFF);
            case Op::ZExt16: return low_part(0xFFFF);
            case Op::SExt: {
                const Bits a = operand(0);
                const u64 from = mask(i->ops[0]->ty), top = all & ~from, sign = (from >> 1) + 1;
                return {a.zero | (a.zero & sign ? top : 0), a.one | (a.one & sign ? top : 0)};
            }
            case Op::URem: {
                const Bits a = operand(0), b = operand(1);
                const u64 divisor = ~b.zero & all;
                return at_most(min(~a.zero & all, divisor ? divisor - 1 : 0), all);
            }
            case Op::UDiv: {
                const Bits a = operand(0), b = operand(1);
                return at_most((~a.zero & all) / max<u64>(b.one, 1), all);
            }
            case Op::Load:
                if (i->mem_signed || ty_size(i->mem) >= ty_size(i->ty)) return {};
                return {all & ~low_bits(8 * int(ty_size(i->mem))), 0};
            case Op::Popcnt:
            case Op::Clz:
            case Op::Ctz: return {all & ~u64{127}, 0};
            default: return is_compare(i->op) ? Bits{all & ~u64{1}, 0} : Bits{};
        }
    }
};
}
