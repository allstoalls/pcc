// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/device.h"

namespace Ftl::Ptx {

static bool high_products(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* t = b->insts[k];
            if (t->op != Op::Trunc || t->ty != Ty::I32) continue;
            const Inst* s = t->ops[0];
            if ((s->op != Op::Shr && s->op != Op::Sar) || s->ty != Ty::I64 || !s->ops[1]->is_const()) continue;
            const Inst* p = s->ops[0];
            const i64 n = s->ops[1]->imm;
            if (p->op != Op::Mul || n < 32 || n > 63 || !p->ops[1]->is_const()) continue;
            const Inst* x = p->ops[0];
            const i64 c = p->ops[1]->imm;
            if ((x->op != Op::ZExt && x->op != Op::SExt) || x->ops[0]->ty != Ty::I32) continue;
            const bool sign = x->op == Op::SExt;
            const bool fits = sign ? c == i32(c) && (s->op == Op::Sar || n == 32)
                : c >= 0 && c <= UINT32_MAX && (s->op == Op::Shr || n == 32 || c <= INT32_MAX);
            if (!fits) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            Inst* h = ib.make(sign ? Op::MulHS : Op::MulHU, Ty::I32, {x->ops[0], ib.constant(Ty::I32, c)});
            if (n == 32) set_form(t, Op::Copy, {h});
            else set_form(t, sign ? Op::Sar : Op::Shr, {h, ib.constant(Ty::I32, n - 32)});
            any = true;
        }
    return any;
}

struct LongStep {
    Inst* x = nullptr;
    u64 a = 0, c = 0;
    int reads = 0;
};

static LongStep long_step(Inst* v, int depth = 0) {
    if (v->is_const()) return {.c = u64(v->imm)};
    const bool sum = v->op == Op::Add || v->op == Op::Sub;
    const bool product = (v->op == Op::Mul || v->op == Op::Shl) && v->ops[1]->is_const();
    const LongStep whole = {v, 1, 0, 1};
    if (v->ty != Ty::I64 || depth >= 6 || (!sum && !product)) return whole;
    const LongStep s = long_step(v->ops[0], depth + 1);
    if (product) {
        const i64 k = v->ops[1]->imm;
        const u64 by = v->op == Op::Mul ? u64(k) : k < 64 ? u64{1} << k : 0;
        return {s.x, s.a * by, s.c * by, s.reads};
    }
    const LongStep t = long_step(v->ops[1], depth + 1);
    if (s.x && t.x && s.x != t.x) return whole;
    const u64 sign = v->op == Op::Add ? 1 : ~u64{0};
    return {s.x ? s.x : t.x, s.a + sign * t.a, s.c + sign * t.c, s.reads + t.reads};
}

static bool join_long_steps(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* i = b->insts[k];
            if (i->ty != Ty::I64 || (i->op != Op::Add && i->op != Op::Sub)) continue;
            const LongStep s = long_step(i);
            if (s.reads < 2 || s.c == 0 || s.a == 0 || s.a % 2 != 0) continue;
            IRBuilder ib = IRBuilder(f).at(b, k);
            Inst* product = ib.make(Op::Mul, Ty::I64, {s.x, ib.constant(Ty::I64, i64(s.a))});
            set_form(i, Op::Add, {product, ib.constant(Ty::I64, i64(s.c))});
            i->nsw = false;
            any = true;
        }
    return any;
}

static bool taken_from(const Inst* v, const UseLists& uses, int depth = 0) {
    const auto negative = [](const Inst* i) {
        return i->op == Op::Neg || (i->op == Op::Mul && i->ops[1]->is_const() && i->ops[1]->imm < 0);
    };
    return any_of(uses.of(v), [&](const Inst* u) {
        if (u->op == Op::Sub) return u->ops[0] == v;
        if (u->op != Op::Or && u->op != Op::Xor && u->op != Op::Add) return false;
        const Inst* other = u->ops[u->ops[0] == v];
        return (u->op == Op::Add && negative(other)) || (depth < 4 && taken_from(u, uses, depth + 1));
    });
}

static bool is_high_product(const Inst* i, bool& sign) {
    sign = i->op == Op::MulHS || has_text(i, "ptx:mul.hi.s32 %0, %1, %2;");
    return i->ty == Ty::I32 && (sign || i->op == Op::MulHU || has_text(i, "ptx:mul.hi.u32 %0, %1, %2;"));
}

static bool is_right_shift(const Inst* i) {
    return i->ty == Ty::I32 && (i->op == Op::Shr || i->op == Op::Sar) && i->ops[1]->is_const() && i->ops[1]->imm > 1
        && i->ops[1]->imm < 32;
}

static usize count_sums(const Inst* number, i32 depth, bool shifted, const UseLists& uses) {
    const auto chosen = [&](const Inst* sum) {
        return any_of(uses.of(sum), [](const Inst* u) { return u->op == Op::Select; });
    };
    const auto count = [&](const Inst* v) {
        usize n = 0;
        for (const Inst* u : uses.of(v))
            if ((u->op == Op::Add || u->op == Op::Sub) && (!shifted || chosen(u)))
                n += u->block->loop_depth > depth ? 2 : 1;
        return n;
    };
    usize n = count(number);
    for (const Inst* u : uses.of(number))
        if (u->op == Op::Neg || (u->op == Op::Mul && u->ops[1]->is_const(-1))) n += count(u);
    return n;
}

static bool keep_out_of_sums(Function& f) {
    static Function* const bit_field[] = {
        pure_device_function("ptx bit field", "ptx:bfe.u32 %0, %1, %2, 32;", Ty::I32, {}),
        pure_device_function("ptx bit field", "ptx:bfe.s32 %0, %1, %2, 32;", Ty::I32, {})};
    compute_rpo(f), compute_dominators(f), compute_loop_depth(f);
    UseLists uses;
    uses.build(f);
    const auto widened_minuend = [&](const Inst* h) {
        return any_of(uses.of(h), [&](const Inst* z) {
            return (z->op == Op::ZExt || z->op == Op::SExt) && z->ty == Ty::I64 && taken_from(z, uses);
        });
    };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize k = 0; k < b->insts.size(); ++k) {
            Inst* h = b->insts[k];
            bool sign = h->op == Op::Sar;
            const bool shifted = is_right_shift(h);
            if (!shifted && !is_high_product(h, sign)) continue;
            const bool loses_carry = !shifted && !sign && widened_minuend(h);
            if (!loses_carry && count_sums(h, b->loop_depth, shifted, uses) < 2) continue;
            any = true;
            if (shifted) {
                set_form(h, Op::Call, {h->ops[0], h->ops[1]}), h->callee = bit_field[sign];
                continue;
            }
            IRBuilder ib = IRBuilder(f).at(b, k);
            const Op widen = sign ? Op::SExt : Op::ZExt;
            Inst *x = ib.make(widen, Ty::I64, {h->ops[0]}), *y = ib.make(widen, Ty::I64, {h->ops[1]});
            Inst* p = ib.make(Op::Mul, Ty::I64, {x, y});
            set_form(h, Op::Trunc, {ib.make(Op::Shr, Ty::I64, {p, ib.constant(Ty::I64, 32)})});
            h->callee = nullptr;
        }
    return any;
}

static bool upper_zero(const Inst* v, int depth = 0) {
    if (v->is_const()) return u64(v->imm) >> 32 == 0;
    if (depth > 3) return false;
    auto operand = [&](usize k) { return upper_zero(v->ops[k], depth + 1); };
    switch (v->op) {
        case Op::ZExt: return true;
        case Op::Shr: return (v->ops[1]->is_const() && v->ops[1]->imm >= 32) || operand(0);
        case Op::And:
        case Op::URem: return operand(0) || operand(1);
        case Op::Or:
        case Op::Xor: return operand(0) && operand(1);
        case Op::UDiv: return operand(0);
        default: return false;
    }
}

class SameNumbers {
   public:
    explicit SameNumbers(const Function& f) : root_(usize(f.next_id)) { std::iota(root_.begin(), root_.end(), 0); }
    i32 find(const Inst* i) {
        i32 r = i->id;
        while (root_[r] != r) r = root_[r] = root_[root_[r]];
        return r;
    }
    void join(const Inst* a, const Inst* b) { root_[find(a)] = find(b); }

   private:
    Vec<i32> root_;
};

static void add_halves(Function& f) {
    const auto changed = [](const Inst* v) {
        return v->ty == Ty::I64 && (v->op == Op::Or || v->op == Op::Xor || v->op == Op::And);
    };
    SameNumbers numbers(f);
    for (const Inst* i : insts_of(f)) {
        const bool same = i->op == Op::Phi || i->op == Op::Copy || (i->op == Op::ZExt && i->ty == Ty::I64)
            || (i->op == Op::Trunc && i->ty == Ty::I32);
        if (!same && !changed(i) && i->op != Op::Select) continue;
        for (usize k = i->op == Op::Select ? 1 : 0; k < i->ops.size(); ++k) {
            const Inst* o = i->ops[k];
            if (!o->is_const() && (!changed(i) || changed(o) || o->op == Op::Phi)) numbers.join(o, i);
        }
    }
    const auto raised = [](const Inst* v) { return v->op == Op::Shl && v->ops[1]->is_const(32); };
    const auto lower_part = [&](const Inst* v) {
        while (v->op == Op::Or || v->op == Op::Xor || v->op == Op::Add) {
            if (raised(v->ops[0])) v = v->ops[1];
            else if (raised(v->ops[1])) v = v->ops[0];
            else break;
        }
        return v;
    };
    for (Inst* i : insts_of(f)) {
        if (i->ty != Ty::I64 || (i->op != Op::Or && i->op != Op::Xor)) continue;
        const Inst *a = i->ops[0], *b = i->ops[1];
        if (!raised(a)) swap(a, b);
        if (!raised(a) || !upper_zero(b)) continue;
        const Inst* low = b->op == Op::Shr && b->ops[1]->is_const(32) ? b->ops[0] : b;
        const i32 number = numbers.find(i);
        for (const Inst* half : {static_cast<const Inst*>(a->ops[0]), lower_part(a->ops[0]), low})
            if (numbers.find(half) == number) {
                i->set_op(Op::Add);
                break;
            }
    }
}

static bool made_of_halves(const Inst* v, int depth = 0) {
    if (v->is_const() || (v->op == Op::ZExt && v->ops[0]->ty == Ty::I32)) return true;
    if (depth > 8) return false;
    if (v->op == Op::Or) return made_of_halves(v->ops[0], depth + 1) && made_of_halves(v->ops[1], depth + 1);
    if (v->op != Op::Shl || !v->ops[1]->is_const()) return false;
    const i64 by = v->ops[1]->imm;
    if (by <= 0 || by > 63 || !made_of_halves(v->ops[0], depth + 1)) return false;
    return by >= 32 ? upper_zero(v->ops[0]) : known_umax(v->ops[0]) >> (32 - by) == 0;
}

static Inst* half_of(IRBuilder& ib, Inst* v, bool high) {
    if (v->is_const()) return ib.constant(Ty::I32, i32(v->imm >> (high ? 32 : 0)));
    if (v->op == Op::ZExt) return high ? ib.constant(Ty::I32, 0) : v->ops[0];
    if (v->op == Op::Shl) {
        const i64 by = v->ops[1]->imm;
        if (high != by >= 32) return ib.constant(Ty::I32, 0);
        Inst* low = half_of(ib, v->ops[0], false);
        return by % 32 ? ib.make(Op::Shl, Ty::I32, {low, ib.constant(Ty::I32, by % 32)}) : low;
    }
    Inst *a = half_of(ib, v->ops[0], high), *b = half_of(ib, v->ops[1], high);
    return a->is_const(0) ? b : b->is_const(0) ? a : ib.make(Op::Or, Ty::I32, {a, b});
}

static bool split_into_halves(Function& f) {
    UseLists uses;
    uses.build(f);
    auto is_upper = [](const Inst* i) { return i->op == Op::Shr && i->ty == Ty::I64 && i->ops[1]->is_const(32); };
    auto reads_half = [&](const Inst* u) {
        return u->op == Op::Or || (u->op == Op::Trunc && u->ty == Ty::I32) || is_upper(u);
    };
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Trunc || i->ty != Ty::I32) continue;
        const bool high = is_upper(i->ops[0]);
        Inst* v = high ? i->ops[0]->ops[0] : i->ops[0];
        if (v->op != Op::Or || v->ty != Ty::I64 || !made_of_halves(v)) continue;
        if (!std::ranges::all_of(uses.of(v), reads_half)) continue;
        IRBuilder ib = IRBuilder(f).before(i);
        set_form(i, Op::Copy, {half_of(ib, v, high)}), any = true;
    }
    return any;
}

static bool join_constant_factors(Function& f) {
    bool any = false;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Mul || !i->ops[1]->is_const()) continue;
        const Inst* inner = i->ops[0];
        if (inner->op != Op::Mul || !inner->ops[1]->is_const()) continue;
        const i64 c = wrap_to(i->ty, i64(u64(i->ops[1]->imm) * u64(inner->ops[1]->imm)));
        set_form(i, Op::Mul, {inner->ops[0], IRBuilder(f).entry_const(i->ty, c)});
        i->nsw = i->whole = i->step = false;
        any = true;
    }
    return any;
}

static bool find_added_constant(Inst* x, const Vec<u32>& uses, Vec<Inst*>& path, bool& minus, bool negative = false,
    int depth = 0) {
    if ((x->op != Op::Add && x->op != Op::Sub) || x->ty != Ty::I32) return false;
    if (usize(x->id) >= uses.size() || uses[usize(x->id)] != 1) return false;
    path.push_back(x);
    if (x->op == Op::Add && x->ops[1]->is_const()) return minus = negative, true;
    for (usize k = 0; k < 2 && depth < 3; ++k) {
        const bool turned = x->op == Op::Sub && k == 1;
        if (find_added_constant(x->ops[k], uses, path, minus, negative != turned, depth + 1)) return true;
    }
    path.pop_back();
    return false;
}

static bool one_constant(Function& f) {
    bool any = join_constant_factors(f);
    Vec<u32> uses;
    count_operand_uses(f, uses);
    Vec<u8> widened(usize(f.next_id), 0);
    for (const Inst* i : insts_of(f))
        if (i->op == Op::SExt || i->op == Op::ZExt) widened[usize(i->ops[0]->id)] = 1;
    for (Inst* i : listed_insts_of(f)) {
        if (i->op != Op::Add || i->ty != Ty::I32 || !i->ops[1]->is_const() || i->ops[0]->is_const()) continue;
        if (widened[usize(i->id)]) continue;
        Inst* v = i->ops[0];
        Vec<Inst*> path;
        bool minus = false;
        if (!find_added_constant(v, uses, path, minus) || path.size() < 2) continue;
        Inst* inner = path.back();
        const u32 c = u32(inner->ops[1]->imm);
        const i64 sum = i32(u32(i->ops[1]->imm) + (minus ? 0u - c : c));
        set_form(inner, Op::Copy, {inner->ops[0]});
        for (Inst* p : path) p->nsw = p->whole = p->step = false;
        i->nsw = i->whole = i->step = false;
        if (sum) set_operand(i, 1, IRBuilder(f).entry_const(Ty::I32, sum));
        else set_form(i, Op::Copy, {v});
        any = true;
    }
    return any;
}

class ReadBits {
   public:
    explicit ReadBits(const Function& f) : bits_(usize(f.next_id), 0) {
        for (Inst* i : insts_of(f))
            if (has_side_effects(i->op) || is_terminator(i->op) || i->op == Op::Call || i->op == Op::Load)
                read_operands(i, all);
        while (!work_.empty()) {
            Inst* i = take_back(work_);
            read_operands(i, of(i));
        }
    }
    u32 of(const Inst* i) const { return bits_[usize(i->id)]; }

   private:
    static constexpr u32 all = 64;
    Vec<u8> bits_;
    Vec<Inst*> work_;

    void read(Inst* o, u32 n) {
        n = min(n, o->ty == Ty::I32 ? 32u : 64u);
        if (n > of(o)) bits_[usize(o->id)] = u8(n), work_.push_back(o);
    }
    static u32 mask_width(const Inst* mask) {
        if (!mask->is_const()) return all;
        return u32(std::bit_width(mask->ty == Ty::I32 ? u64(u32(mask->imm)) : u64(mask->imm)));
    }
    void read_operands(Inst* i, u32 n) {
        switch (i->op) {
            case Op::Store:
                read(i->ops[0], all), read(i->ops[1], i->mem == Ty::I8 ? 8 : i->mem == Ty::I16 ? 16 : all);
                return;
            case Op::Add: case Op::Sub: case Op::Mul: case Op::Neg: case Op::Not: case Op::Or: case Op::Xor:
            case Op::Phi: case Op::Copy: case Op::Trunc:
                if (i->ty != Ty::I32 && i->ty != Ty::I64) break;
                for (Inst* o : i->ops) read(o, n);
                return;
            case Op::And: read(i->ops[0], min(n, mask_width(i->ops[1]))), read(i->ops[1], n); return;
            case Op::Shl:
                if (!i->ops[1]->is_const()) break;
                if (const u32 by = u32(i->ops[1]->imm & 63); n > by) read(i->ops[0], n - by);
                return;
            case Op::Select: read(i->ops[0], all), read(i->ops[1], n), read(i->ops[2], n); return;
            case Op::SExt8:
            case Op::ZExt8: read(i->ops[0], min(n, 8u)); return;
            case Op::SExt16:
            case Op::ZExt16: read(i->ops[0], min(n, 16u)); return;
            case Op::SExt:
            case Op::ZExt: read(i->ops[0], min(n, 32u)); return;
            default: break;
        }
        for (Inst* o : i->ops) read(o, all);
    }
};

static u32 extended_bits(const Inst* i) {
    switch (i->op) {
        case Op::SExt8:
        case Op::ZExt8: return 8;
        case Op::SExt16:
        case Op::ZExt16: return 16;
        case Op::And: return i->ty != Ty::I32 ? 0 : i->ops[1]->is_const(255) ? 8 : i->ops[1]->is_const(65535) ? 16 : 0;
        default: return 0;
    }
}

static bool drop_unread_extensions(Function& f) {
    auto narrow_signed = [](const Inst* i) { return i->op == Op::Load && i->mem_signed && ty_size(i->mem) < 4; };
    if (!any_inst(f, [&](const Inst* i) { return extended_bits(i) || narrow_signed(i); })) return false;
    compact_ids(f);
    const ReadBits read(f);
    bool any = false;
    for (Inst* i : insts_of(f)) {
        const u32 kept = extended_bits(i), n = read.of(i);
        if (kept && n && n <= kept && i->ops[0]->ty == i->ty) set_form(i, Op::Copy, {i->ops[0]}), any = true;
        else if (narrow_signed(i) && i->ty == Ty::I32 && n && n <= 8 * ty_size(i->mem))
            i->mem_signed = false, any = true;
    }
    if (any)
        for (Inst* i : insts_of(f))
            if (i->ty == Ty::I32 && read.of(i) < 32) i->nsw = i->whole = i->step = false;
    return any;
}

static bool constants_last(Function& f) {
    Vec<u32> uses;
    count_operand_uses(f, uses);
    auto once = [&](const Inst* v) { return usize(v->id) < uses.size() && uses[usize(v->id)] == 1; };
    bool any = false;
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* m = b->insts[at];
            if (m->op != Op::Mul || (m->ty != Ty::I32 && m->ty != Ty::I64) || m->ops[1]->is_const()) continue;
            for (usize k = 0; k < 2; ++k) {
                Inst *scaled = m->ops[k], *y = m->ops[1 - k];
                if ((scaled->op != Op::Mul && scaled->op != Op::Shl) || !scaled->ops[1]->is_const()) continue;
                if (scaled->ty != m->ty || !once(scaled) || y->is_const()) continue;
                const bool exact = m->nsw && scaled->nsw && scaled->ops[1]->imm != 0;
                Inst* p = IRBuilder(f).at(b, at).make(Op::Mul, m->ty, {scaled->ops[0], y});
                p->nsw = exact;
                set_form(m, scaled->op, {p, scaled->ops[1]});
                m->nsw = exact;
                uses.resize(max(uses.size(), usize(f.next_id)), 1);
                at = b->index_near(m, at), any = true;
                break;
            }
        }
    return any;
}

static int trailing_zeros(const Inst* v, int depth = 0) {
    if (v->is_const()) return v->imm ? std::countr_zero(u64(v->imm)) : 32;
    if (depth > 6 || v->ops.size() != 2) return 0;
    auto operand = [&](usize k) { return trailing_zeros(v->ops[k], depth + 1); };
    switch (v->op) {
        case Op::Shl: return v->ops[1]->is_const() ? min(32, int(v->ops[1]->imm & 31) + operand(0)) : 0;
        case Op::Mul: return min(32, operand(0) + operand(1));
        case Op::Add:
        case Op::Sub:
        case Op::Or: return min(operand(0), operand(1));
        case Op::And: return max(operand(0), operand(1));
        default: return 0;
    }
}

static bool split_masks(Function& f) {
    bool any = false;
    for (Block* b : f.blocks)
        for (usize at = 0; at < b->insts.size(); ++at) {
            Inst* i = b->insts[at];
            if (i->op != Op::And || i->ty != Ty::I32 || !i->ops[1]->is_const()) continue;
            const Inst* sum = i->ops[0];
            if (sum->op != Op::Add || !sum->ops[1]->is_const()) continue;
            const u32 mask = u32(i->ops[1]->imm), k = u32(sum->ops[1]->imm);
            Inst* x = sum->ops[0];
            const int zeros = trailing_zeros(x);
            if (zeros <= 0 || zeros >= 31 || mask > INT32_MAX) continue;
            const u32 low = k & ((1u << zeros) - 1);
            if (!low || (low & mask) != low) continue;
            IRBuilder ib = IRBuilder(f).before(i);
            Inst* rest = k == low ? x : ib.make(Op::Add, Ty::I32, {x, ib.constant(Ty::I32, i32(k - low))});
            Inst* masked = ib.make(Op::And, Ty::I32, {rest, ib.constant(Ty::I32, i32(mask))});
            set_form(i, Op::Add, {masked, ib.constant(Ty::I32, i32(low))});
            i->nsw = true;
            at = b->index_near(i, at), any = true;
        }
    return any;
}

static Inst* negated(const Inst* v) {
    if (v->op == Op::Neg || (v->op == Op::Mul && v->ops[1]->is_const(-1))) return v->ops[0];
    return v->op == Op::Sub && v->ops[0]->is_const(0) ? v->ops[1] : nullptr;
}

static bool signed_maximum(const Inst* v) {
    return has_text(v, v->ty == Ty::I64 ? "ptx:max.s64 %0, %1, %2;" : "ptx:max.s32 %0, %1, %2;");
}

static Inst* chosen_size(const Inst* v) {
    if (v->op != Op::Select) return nullptr;
    Inst* x = v->ops[2];
    const Inst *test = v->ops[0], *minus = v->ops[1];
    const bool below_zero = test->op == Op::Slt && test->ops[0] == x && test->ops[1]->is_const(0);
    return below_zero && minus->op == Op::Neg && minus->ops[0] == x ? x : nullptr;
}

static Inst* integer_size(const Inst* v) {
    if (v->ty != Ty::I32 && v->ty != Ty::I64) return nullptr;
    if (!signed_maximum(v)) return chosen_size(v);
    Inst *x = v->ops[0], *y = v->ops[1];
    return negated(y) == x ? x : negated(x) == y ? y : nullptr;
}

static Inst* float_size(const Inst* v) {
    if (v->op != Op::Bitcast || (v->ty != Ty::F32 && v->ty != Ty::F64)) return nullptr;
    const Inst* a = v->ops[0];
    if (a->op != Op::And || !a->ops[1]->is_const()) return nullptr;
    const Inst* bits = a->ops[0];
    if (bits->op != Op::Bitcast || bits->ops[0]->ty != v->ty) return nullptr;
    const bool all_but_sign = v->ty == Ty::F64 ? a->ops[1]->imm == INT64_MAX : u32(a->ops[1]->imm) == INT32_MAX;
    return all_but_sign ? bits->ops[0] : nullptr;
}

static bool absolute_values(Function& f) {
    auto make = [](const char* text, Ty ty) { return pure_device_function("ptx absolute value", text, ty, {ty}); };
    static Function* const of_integer[] = {make("ptx:abs.s32 %0, %1;", Ty::I32), make("ptx:abs.s64 %0, %1;", Ty::I64)};
    static Function* const of_float[] = {make("ptx:abs.f32 %0, %1;", Ty::F32), make("ptx:abs.f64 %0, %1;", Ty::F64)};
    bool any = false;
    for (Inst* i : insts_of(f)) {
        Function* function = nullptr;
        Inst* x = integer_size(i);
        if (x) function = of_integer[i->ty == Ty::I64];
        else if ((x = float_size(i))) function = of_float[i->ty == Ty::F64];
        else continue;
        set_form(i, Op::Call, {x});
        i->callee = function, any = true;
    }
    return any;
}

class IntegerExtremes {
   public:
    explicit IntegerExtremes(Function& f) : f_(f) {}
    bool run() {
        bool any = false;
        for (Inst* s : insts_of(f_)) {
            if (s->op != Op::Select || (s->ty != Ty::I32 && s->ty != Ty::I64)) continue;
            const Inst* c = s->ops[0];
            if (!is_int_compare(c->op) || c->op == Op::Eq || c->op == Op::Ne || c->ops[0]->ty != s->ty) continue;
            const Optional<bool> smaller = takes_smaller(s);
            if (!smaller) continue;
            set_form(s, Op::Call, {s->ops[1], s->ops[2]});
            s->callee = extreme(*smaller, is_signed(c), s->ty);
            any = true;
        }
        return any;
    }

   private:
    Function& f_;
    Vec<u32> uses_;

    static bool is_signed(const Inst* c) { return c->op >= Op::Slt && c->op <= Op::Sge; }
    static bool is_less(const Inst* c) {
        return c->op == Op::Slt || c->op == Op::Sle || c->op == Op::Ult || c->op == Op::Ule;
    }
    static const char* extreme_text(bool smaller, bool sign, Ty ty) {
        static constexpr const char* texts[4][2] = {
            {"ptx:max.u32 %0, %1, %2;", "ptx:min.u32 %0, %1, %2;"},
            {"ptx:max.s32 %0, %1, %2;", "ptx:min.s32 %0, %1, %2;"},
            {"ptx:max.u64 %0, %1, %2;", "ptx:min.u64 %0, %1, %2;"},
            {"ptx:max.s64 %0, %1, %2;", "ptx:min.s64 %0, %1, %2;"}};
        return texts[2 * (ty == Ty::I64) + sign][smaller];
    }
    static Function* extreme(bool smaller, bool sign, Ty ty) {
        static Function* made[2][2][2] = {};
        static Mutex lock;
        Guard guard(lock);
        Function*& g = made[ty == Ty::I64][sign][smaller];
        if (!g) g = pure_device_function("ptx integer extreme", extreme_text(smaller, sign, ty), ty, {ty, ty});
        return g;
    }

    static bool one_below(const Inst* p, const Inst* n) {
        if (p->op != Op::Add || !p->nsw) return false;
        return (same_value(p->ops[0], n) && p->ops[1]->is_const(-1))
            || (same_value(p->ops[1], n) && p->ops[0]->is_const(-1));
    }
    static bool is_difference(const Inst* d, const Inst* r, const Inst* n) {
        auto minus_n = [&](const Inst* v) {
            if (v->op == Op::Neg) return same_value(v->ops[0], n);
            return v->is_const() && n->is_const() && n->imm && u32(v->imm) == 0u - u32(n->imm);
        };
        if (d->op == Op::Sub) return same_value(d->ops[0], r) && same_value(d->ops[1], n);
        return d->op == Op::Add && ((same_value(d->ops[0], r) && minus_n(d->ops[1]))
            || (same_value(d->ops[1], r) && minus_n(d->ops[0])));
    }

    Optional<bool> takes_smaller(const Inst* s) {
        const Inst *c = s->ops[0], *a = c->ops[0], *n = c->ops[1], *x = s->ops[1], *y = s->ops[2];
        if (c->op == Op::Sge && same_value(y, a) && one_below(x, n)) return true;
        if (c->op == Op::Slt && same_value(x, a) && one_below(y, n)) return true;
        if (c->op == Op::Sle && same_value(y, n) && one_below(x, a)) return true;
        if (c->op == Op::Sgt && same_value(x, n) && one_below(y, a)) return true;
        const bool straight = same_value(x, a) && same_value(y, n), crossed = same_value(x, n) && same_value(y, a);
        if (straight != crossed) return is_less(c) == straight;
        if (s->ty == Ty::I32 && wraps_down(c, x, y)) return true;
        return clamps_smaller(s);
    }
    bool wraps_down(const Inst* c, const Inst* x, const Inst* y) {
        if (c->op != Op::Uge && c->op != Op::Ult) return false;
        const Inst *difference = c->op == Op::Uge ? x : y, *r = c->op == Op::Uge ? y : x;
        if (!same_value(r, c->ops[0]) || !is_difference(difference, r, c->ops[1])) return false;
        if (uses_.empty()) count_operand_uses(f_, uses_);
        return uses_[usize(c->id)] == 1;
    }
    static Optional<bool> clamps_smaller(const Inst* s) {
        const Inst *c = s->ops[0], *v = c->ops[0], *limit = c->ops[1];
        const bool first = same_value(s->ops[1], limit), sign = is_signed(c);
        if (!limit->is_const() || first == same_value(s->ops[2], limit)) return {};
        const Inst* inner = s->ops[first ? 2 : 1];
        const bool smaller = is_less(c) != first;
        if (inner->ops.size() != 2 || !has_text(inner, extreme_text(!smaller, sign, s->ty))) return {};
        const bool left = same_value(inner->ops[0], v);
        const Inst* end = inner->ops[left];
        if ((!left && !same_value(inner->ops[1], v)) || !end->is_const()) return {};
        const i64 lo = smaller ? end->imm : limit->imm, hi = smaller ? limit->imm : end->imm;
        if (!eval_compare(sign ? Op::Sle : Op::Ule, lo, hi, s->ty == Ty::I64)) return {};
        return smaller;
    }
};

static bool integer_extremes(Function& f) { return IntegerExtremes(f).run(); }

}
