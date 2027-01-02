// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

bool Emitter::makes_boolean(const Inst* i, const Vec<u8>& known) {
    if (is_compare(i->op)) return true;
    auto b = [&](const Inst* x) {
        return (x->op == Op::Const && (x->imm == 0 || x->imm == 1)) || (!is_literal(x) && known[id(x)]);
    };
    if (i->ty != Ty::I32) return false;
    if (i->op == Op::And || i->op == Op::Or || i->op == Op::Xor)
        return b(i->ops[0]) && b(i->ops[1]) && !is_literal(i->ops[0]);
    return false;
}

bool Emitter::compares_booleans(const Inst* i, const Vec<u8>& known) {
    return (i->op == Op::Eq || i->op == Op::Ne) && !is_literal(i->ops[0]) && !is_literal(i->ops[1])
        && known[id(i->ops[0])] && known[id(i->ops[1])];
}

bool Emitter::tests_boolean(const Inst* i, const Vec<u8>& known) {
    return (i->op == Op::Eq || i->op == Op::Ne) && i->ops[1]->is_const(0) && !is_literal(i->ops[0])
        && known[id(i->ops[0])];
}

void Emitter::plan_booleans() {
    for (Block* b : order_)
        for (Inst* i : b->insts) {
            const bool on_predicates = tests_boolean(i, boolean_) || compares_booleans(i, boolean_)
                || (boolean_[id(i)] && !is_compare(i->op));
            for (usize k = 0; k < i->ops.size(); ++k) {
                const Inst* o = i->ops[k];
                if (is_literal(o) || !boolean_[id(o)]) continue;
                const bool decides = k == 0 && (i->op == Op::CondBr || i->op == Op::Select);
                (on_predicates || decides ? wants_predicate_ : wants_register_)[id(o)] = 1;
            }
        }
}

void Emitter::count_switch_tests() {
    switch_tests_.assign(usize(f_.next_id), 0);
    for (const Block* b : order_) {
        const Inst* t = b->terminator();
        if (!t || t->op != Op::CondBr || !is_compare(t->ops[0]->op)) continue;
        const Inst *x = t->ops[0]->ops[0], *y = t->ops[0]->ops[1];
        if (y->is_const() && !is_literal(x)) ++switch_tests_[id(x)];
    }
}

void Emitter::flip_twins() {
    tested_as_signed_.assign(usize(f_.next_id), 0);
    Vec<const Inst*> with_sign, without;
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            const bool sign = i->op == Op::Slt || i->op == Op::Sle || i->op == Op::Sgt || i->op == Op::Sge;
            const bool none = i->op == Op::Ult || i->op == Op::Ule || i->op == Op::Ugt || i->op == Op::Uge;
            if (!sign && !none) continue;
            const Inst *x = i->ops[0], *y = i->ops[1];
            if (x->ty == Ty::I32 && y->ty == Ty::I32 && !(x->is_const() && y->is_const()))
                (sign ? with_sign : without).push_back(i);
        }
    if (with_sign.empty() || without.empty()) return;
    Vec<u32> copy_of(usize(f_.next_id));
    std::iota(copy_of.begin(), copy_of.end(), 0u);
    auto first = [&](const Inst* v) {
        u32 k = u32(id(v));
        while (copy_of[k] != k) k = copy_of[k] = copy_of[copy_of[k]];
        return k;
    };
    for (const Inst* i : insts_of(f_))
        if (i->ty == Ty::I32 && (i->op == Op::Phi || i->op == Op::Select || i->op == Op::Copy))
            for (usize k = i->op == Op::Select; k < i->ops.size(); ++k)
                if (!i->ops[k]->is_const()) copy_of[first(i->ops[k])] = first(i);
    using Border = std::tuple<u32, u32, bool>;
    auto border = [&](const Inst* i) -> Border {
        const Inst *x = i->ops[0], *y = i->ops[1];
        bool after = i->op == Op::Sle || i->op == Op::Sgt || i->op == Op::Ule || i->op == Op::Ugt;
        if (x->is_const()) swap(x, y), after = !after;
        if (y->is_const()) return {first(x), u32(y->imm) + after, true};
        return {min(first(x), first(y)), max(first(x), first(y)), false};
    };
    std::set<Border> signed_borders;
    for (const Inst* i : with_sign) signed_borders.insert(border(i));
    for (const Inst* i : without) tested_as_signed_[id(i)] = signed_borders.contains(border(i));
}

void Emitter::hide_shared_scales() {
    Vec<ScaledIndex> all, of_address;
    i32 variable = -1;
    auto split = [&](auto& self, const Inst* v, const Inst* shift, i64 scale, int depth) -> void {
        v = without_extension(v);
        if (v->is_const()) return;
        if (v->op == Op::GlobalAddr) return void(variable = i32(v->imm));
        if ((v->op == Op::Add || v->op == Op::Sub) && depth < 12) {
            for (const Inst* o : v->ops) self(self, o, shift, scale, depth + 1);
        } else if (const i64 by = power_of_two(v); by && depth < 12)
            self(self, v->ops[0], shift ? shift : v, scale * by, depth + 1);
        else if (scale == 1 || scale == 4 || scale == 8 || scale == 16)
            of_address.push_back({v, shift, scale, -1, false});
    };
    auto access = [&](const Inst* a, bool written) {
        if (is_literal(a) || space_[id(a)] != Space::Shared) return;
        variable = -1, of_address.clear();
        split(split, a, nullptr, 1, 0);
        if (variable >= 0 && m_.globals[usize(variable)].space != Cuda::Space::Shared) variable = -1;
        for (ScaledIndex x : of_address) {
            x.variable = variable, x.written = written;
            if (!contains(all, x)) all.push_back(x);
        }
    };
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            if (i->op == Op::Load) access(i->ops[0], false);
            else if (has_side_effects(i->op))
                for (const Inst* o : i->ops) access(o, true);
        }
    for (const ScaledIndex& a : all)
        for (const ScaledIndex& b : all) {
            const bool apart = a.variable != b.variable && a.variable >= 0 && b.variable >= 0;
            if (a.scale <= b.scale || !(a.written || b.written) || apart) continue;
            if (has_hidden_scale(a.shift) || !alike(a.index, b.index)) continue;
            mark(hidden_scale_, a.shift);
        }
}

const Inst* Emitter::without_extension(const Inst* v) {
    while (v->op == Op::Copy || v->op == Op::ZExt || v->op == Op::SExt || v->op == Op::Trunc) v = v->ops[0];
    return v;
}

i64 Emitter::power_of_two(const Inst* i) {
    const Inst* c = i->ops.size() == 2 ? i->ops[1] : nullptr;
    if (!c || !c->is_const()) return 0;
    if (i->op == Op::Shl) return c->imm > 0 && c->imm < 31 ? i64{1} << c->imm : 0;
    return i->op == Op::Mul && c->imm > 1 && std::has_single_bit(u64(c->imm)) ? c->imm : 0;
}

bool Emitter::alike(const Inst* a, const Inst* b, int depth) {
    a = without_extension(a), b = without_extension(b);
    if (a == b || depth > 8) return true;
    if (a->op != b->op || a->imm != b->imm || a->ops.size() != b->ops.size() || a->op == Op::Phi
        || a->op == Op::Alloca || a->op == Op::FConst)
        return false;
    if (a->op == Op::Call && a->callee != b->callee) return false;
    for (usize k = 0; k < a->ops.size(); ++k)
        if (!alike(a->ops[k], b->ops[k], depth + 1)) return false;
    return true;
}

void Emitter::spell_negations() {
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            if (i->op != Op::Add || i->ty != Ty::I32) continue;
            for (const Inst* v : i->ops) {
                v = original(v);
                if (v->op != Op::Sar || !v->ops[1]->is_const()) continue;
                v = original(v->ops[0]);
                if (negated(v) && !is_literal(negated(v))) mark(spelled_negation_, v);
            }
        }
}

const Inst* Emitter::original(const Inst* v) {
    while (v->op == Op::Copy) v = v->ops[0];
    return v;
}

bool Emitter::extreme(const Inst* i) {
    if (i->op != Op::Call || !i->callee || !i->callee->ptx) return false;
    const StringView t = i->callee->ptx;
    return t == "ptx:min.s32 %0, %1, %2;" || t == "ptx:max.s32 %0, %1, %2;" || t == "ptx:min.s64 %0, %1, %2;"
        || t == "ptx:max.s64 %0, %1, %2;";
}

bool Emitter::may_be_negation(const Inst* v, int depth, bool in_phi) {
    if (depth > 8) return true;
    auto any = [&] {
        return any_of(v->ops, [&](const Inst* o) { return may_be_negation(o, depth + 1, in_phi || v->op == Op::Phi); });
    };
    switch (v->op) {
        case Op::Const: case Op::Arg: case Op::Load:
        case Op::SExt8: case Op::SExt16: case Op::ZExt8: case Op::ZExt16: return false;
        case Op::And: return !v->ops[1]->is_const() || v->ops[1]->imm < 0;
        case Op::Mul: return (v->ops[1]->is_const() && v->ops[1]->imm < 0) || any();
        case Op::Phi: return !in_phi && any();
        case Op::Select:
            return may_be_negation(v->ops[1], depth + 1, in_phi) || may_be_negation(v->ops[2], depth + 1, in_phi);
        case Op::Add: case Op::Copy: case Op::Trunc: case Op::SExt: case Op::ZExt:
        case Op::Shl: case Op::Shr: case Op::Sar: return any();
        case Op::Call: return v->callee && v->callee->ptx && !extreme(v);
        default: return true;
    }
}

void Emitter::part_extremes() {
    auto negation_in = [](const Inst* i) {
        return any_of(i->ops, [](const Inst* o) { return may_be_negation(o); });
    };
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            if (!extreme(i)) continue;
            const bool below_zero = i->ty == Ty::I64 && any_of(i->ops, [](const Inst* o) {
                return o->is_const() && o->imm < 0;
            });
            for (const Inst* v : i->ops) {
                v = original(v);
                const bool joined = extreme(v) && v->callee == i->callee;
                if (joined ? negation_in(i) || negation_in(v) : below_zero && may_be_negation(v)) mark(parted_, v);
            }
        }
}

bool Emitter::fuses_with_sum(const Inst* m, const Inst* i, usize k) const {
    if (boolean_[id(m)] || (i->ty == Ty::I32 && has_hidden_scale(m))) return false;
    if (step_in_halves(m, i)) return i->op == Op::Add || k == 1;
    const Inst* second;
    return i->op == Op::Add && !is_literal(i->ops[1 - k]) && (i->ty == Ty::I32 || is_wide_multiply(m, &second));
}

void Emitter::plan_fusion() {
    for (Block* b : order_)
        for (const Inst* i : b->insts) {
            const bool floats = i->op == Op::FAdd || i->op == Op::FSub;
            const bool numbers = i->op == Op::Add || (i->op == Op::Sub && i->ty == Ty::I64);
            if (!numbers && !(floats && Cuda::function_rules.contract)) continue;
            if (i->ops[0] == i->ops[1]) continue;
            for (usize k = 0; k < 2; ++k) {
                const Inst* m = i->ops[k];
                const bool product = floats ? m->op == Op::FMul : m->op == Op::Mul
                    || (m->op == Op::Shl && i->ty == Ty::I64);
                if (!product || m->block != b || (numbers && !fuses_with_sum(m, i, k)) || operand_uses(m) != 1)
                    continue;
                mark(fused_, m);
                break;
            }
        }
}

u32 Emitter::operand_uses(const Inst* v) {
    if (operand_uses_.empty()) count_operand_uses(f_, operand_uses_);
    return operand_uses_[id(v)];
}

const Inst* Emitter::fused_product(const Inst* i, usize* at) const {
    if (fused_.empty() || (i->op != Op::FAdd && i->op != Op::FSub && i->op != Op::Add && i->op != Op::Sub))
        return nullptr;
    for (usize k = 0; k < 2; ++k)
        if (!is_literal(i->ops[k]) && fused(i->ops[k])) {
            if (at) *at = k;
            return i->ops[k];
        }
    return nullptr;
}

bool Emitter::repeat_index(const Inst* x, const Block* block) const {
    if (x->op != Op::Add || fused_product(x) || x->block == block
        || loop_of_[usize(x->block->id)] != loop_of_[usize(block->id)])
        return false;
    const Inst *a = x->ops[0], *b = x->ops[1];
    if (is_literal(a) || is_literal(b) || a->op == Op::Phi || b->op == Op::Phi) return false;
    const u32 left = operand_uses_[id(a)], right = operand_uses_[id(b)];
    return min(left, right) >= 2 && max(left, right) >= 8;
}

void Emitter::mark_needed() {
    needed_.assign(usize(f_.next_id), 0);
    Vec<const Inst*> work;
    auto need = [&](const Inst* v) {
        if (v && !is_literal(v) && !needed_[id(v)]) needed_[id(v)] = 1, work.push_back(v);
    };
    auto need_index = [&](const Inst* product) {
        const Inst* index = product->ops[0]->ops[0];
        if (repeat_index(index, product->block)) need(index->ops[0]), need(index->ops[1]);
        else need(index);
    };
    auto widened_number = [](const Inst* v) {
        return v->op == Op::ZExt && v->ty == Ty::I64 && v->ops[0]->ty == Ty::I32 && !is_literal(v->ops[0]);
    };
    for (Block* b : order_)
        for (const Inst* i : b->insts)
            if (has_side_effects(i->op) && !pure_text(i)) need(i);
    while (!work.empty()) {
        const Inst* i = take_back(work);
        const Inst *second = nullptr, *product = nullptr;
        usize k = 0;
        if (i->op == Op::Load) need(address_base(i->ops[0]));
        else if (i->op == Op::Store) need(address_base(i->ops[0])), need(i->ops[1]);
        else if (i->op == Op::MemCopy && i->imm <= max_copied_in_line)
            need(address_base(i->ops[0])), need(address_base(i->ops[1]));
        else if ((i->op == Op::Mul || i->op == Op::Shl) && is_wide_multiply(i, &second))
            need(i->ops[0]->ops[0]), need(second);
        else if (const Inst* root = inverse_root(i)) need(root->ops[0]);
        else if ((product = fused_product(i, &k))) {
            need(i->ops[1 - k]);
            if (i->ty == Ty::I64 && is_wide_multiply(product, &second)) need_index(product), need(second);
            else need(product->ops[0]), need(product->ops[1]);
        } else if ((i->op == Op::SIToF || i->op == Op::UIToF) && widened_number(i->ops[0])) need(i->ops[0]->ops[0]);
        else if (divisor_of_high_product(i)) need(i->ops[0]->ops[0]);
        else if (i->op == Op::Copy && i->ty == Ty::I32 && i->ops[0]->ty == Ty::I64)
            need(i->ops[0]->op == Op::Call ? i->ops[0] : nullptr);
        else for (const Inst* o : i->ops) need(o);
    }
}

u32 Emitter::divisor_of_high_product(const Inst* i) {
    if (i->op != Op::MulHU || i->ty != Ty::I64 || !i->ops[1]->is_const()) return 0;
    const Inst* x = i->ops[0];
    const u64 k = u64(i->ops[1]->imm);
    if (x->op != Op::ZExt || x->ops[0]->ty != Ty::I32 || is_literal(x->ops[0]) || k < 2) return 0;
    auto inverse = [](u32 bits, u64 of) { return ((static_cast<unsigned __int128>(1) << bits) + of - 1) / of; };
    const u64 d = u64(inverse(64, k));
    if (d < 3 || d > UINT32_MAX || std::has_single_bit(d) || u64(inverse(64, d)) != k) return 0;
    const u32 up = u32(std::bit_width(u32(d - 1)));
    return inverse(32 + up, d) >> 32 == 1 ? u32(d) : 0;
}

const Inst* Emitter::inverse_root(const Inst* i) {
    if (!Cuda::function_rules.fast_math || i->op != Op::FDiv || i->ty != Ty::F32 || i->ops[0]->op != Op::FConst
        || i->ops[0]->fimm != 1)
        return nullptr;
    const Inst* q = i->ops[1];
    const bool usable = q->op == Op::FSqrt && q->block == i->block && !is_literal(q->ops[0])
        && q->ops[0]->op != Op::Phi;
    return usable ? q : nullptr;
}

void Emitter::find_hidden_tests() {
    UnorderedMap<const Function*, UnorderedSet<const Block*>> calls;
    for (const Block* b : order_)
        for (const Inst* i : b->insts)
            if (i->op == Op::Call && names_.leads(i->callee)) calls[i->callee].insert(b);
    for (const auto& [callee, in] : calls) {
        UnorderedSet<const Block*> before = in, past;
        for (bool more = true; more;) {
            more = false;
            for (const Block* b : std::views::reverse(order_)) {
                const auto goes_to = [&](const UnorderedSet<const Block*>& to) {
                    return any_of(b->succs, [&](const Block* s) { return to.contains(s); });
                };
                if (goes_to(before)) more |= before.insert(b).second;
                if (!in.contains(b) && (b->succs.empty() || goes_to(past))) more |= past.insert(b).second;
            }
        }
        for (const Block* b : past)
            if (before.contains(b)) hidden_tests_.insert(b);
    }
}

bool Emitter::bits_read(const Inst* number) {
    if (bits_read_.empty()) {
        bits_read_.assign(usize(f_.next_id), 0);
        Vec<const Inst*> reached;
        auto read = [&](const Inst* v) {
            if (!bits_read_[id(v)]) bits_read_[id(v)] = 1, reached.push_back(v);
        };
        auto shared_load = [&](const Inst* i) {
            return i->op == Op::Load && space_[id(i->ops[0])] == Space::Shared;
        };
        bool shared_words = false;
        for (const Inst* i : insts_of(f_))
            shared_words |= i->op == Op::Bitcast ? shared_load(i->ops[0]) : shared_load(i) && !is_float(i->ty);
        for (const Inst* i : insts_of(f_)) {
            if (i->op == Op::Bitcast) read(i->ops[0]);
            if (i->op != Op::Store) continue;
            const Space to = space_[id(i->ops[0])];
            if (to == Space::Local || (shared_words && to == Space::Shared)) read(i->ops[1]);
        }
        for (usize at = 0; at < reached.size(); ++at) {
            const Inst* v = reached[at];
            switch (v->op) {
                case Op::Phi: case Op::Select: case Op::FNeg: case Op::FAbs: case Op::FCopySign:
                case Op::FMin: case Op::FMax:
                    for (const Inst* o : v->ops) read(o);
                    break;
                default: break;
            }
        }
    }
    return bits_read_[id(number)];
}

bool Emitter::read_by_negation(const Inst* i) {
    const auto magnitude = [](const Inst* u) {
        if (u->op != Op::Call) return u->op == Op::FAbs;
        return u->callee && u->callee->ptx && StringView(u->callee->ptx).starts_with("ptx:abs");
    };
    return any_of(users().of(i), [&](const Inst* u) {
        return u->op == Op::FNeg || (magnitude(u) && read_by_negation(u));
    });
}

bool Emitter::only_added(const Inst* i) {
    bool any = false;
    for (const Inst* u : users().of(i)) {
        if (u->op != Op::Add || u->ty != Ty::I64) return false;
        const auto of_address = [&](const Inst* a) {
            return ((a->op == Op::Load || a->op == Op::Store) && a->ops[0] == u)
                || (a->op == Op::Add && a->ops[1]->is_const()) || a->op == Op::Phi;
        };
        if (i->op == Op::ZExt && Cuda::arch.sm < 120 && !std::ranges::all_of(users().of(u), of_address)) return false;
        any = true;
    }
    return any;
}

}
