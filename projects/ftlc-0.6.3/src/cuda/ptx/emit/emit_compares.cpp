// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

void Emitter::define_number(const Inst* i, const String& p) {
    if (wants_register_[id(i)]) line("selp.u32 " + reg(i) + ", 1, 0, " + p);
}

bool Emitter::compare_magnitude(const Inst* i, const String& p) {
    const Inst *a = i->ops[0], *b = i->ops[1];
    if (a->ty != Ty::I32 || a->op != Op::And || !b->is_const() || !a->ops[1]->is_const()
        || a->ops[1]->imm != INT32_MAX || is_literal(a->ops[0]) || boolean_[id(a->ops[0])])
        return false;
    i64 c = b->imm;
    bool below = false;
    switch (i->op) {
        case Op::Slt: case Op::Ult: below = true; break;
        case Op::Sle: case Op::Ule: below = true, ++c; break;
        case Op::Sge: case Op::Uge: break;
        case Op::Sgt: case Op::Ugt: ++c; break;
        default: return false;
    }
    constexpr i64 smallest_normal = 0x00800000, infinity = 0x7f800000;
    if (c <= smallest_normal || c > infinity) return false;
    const String x = fresh(Ty::F32);
    line("mov.b32 " + x + ", " + use(a->ops[0]));
    line("abs.ftz.f32 " + x + ", " + x);
    line(std::format("setp.{}.ftz.f32 {}, {}, 0f{:08X}", below ? "lt" : "geu", p, x, u32(c)));
    return true;
}

bool Emitter::compare_booleans(const Inst* i, const String& p) {
    const Inst *a = i->ops[0], *b = i->ops[1];
    if (tests_boolean(i, boolean_)) {
        line(String(i->op == Op::Eq ? "not.pred " : "mov.pred ") + p + ", " + predicate_register(a));
        return true;
    }
    if (!compares_booleans(i, boolean_)) return false;
    const String first = predicate_register(a);
    line("xor.pred " + p + ", " + first + ", " + predicate_register(b));
    if (i->op == Op::Eq) line("not.pred " + p + ", " + p);
    return true;
}

bool Emitter::compare_with_constant(const Inst* i, const String& p) {
    const Inst *a = i->ops[0], *c = i->ops[1];
    if ((i->op != Op::Eq && i->op != Op::Ne) || !c->is_const() || is_literal(a)) return false;
    const char* against = i->op == Op::Eq ? "setp.eq.b32 " : "setp.ne.b32 ";
    if (a->ty == Ty::I64) {
        if (c->imm || a->op == Op::ZExt || a->op == Op::SExt || space_[id(a)] > Space::Generic) return false;
        const String lo = fresh(Ty::I32), hi = fresh(Ty::I32);
        line("mov.b64 {" + lo + ", " + hi + "}, " + use(a));
        line("or.b32 " + lo + ", " + lo + ", " + hi);
        line(against + p + ", " + lo + ", 0");
        return true;
    }
    if (!c->imm) return against_zero(p, a, i->op == Op::Eq), true;
    if (switch_tests_[id(a)] <= 2) return false;
    const String difference = fresh(Ty::I32), x = use(a);
    line("xor.b32 " + difference + ", " + x + ", " + use(c));
    line(against + p + ", " + difference + ", 0");
    return true;
}

void Emitter::compare_as_signed(const Inst* i, const String& p) {
    auto flip = [&](const Inst* v) {
        if (v->is_const()) return std::to_string(i32(u32(v->imm) ^ 0x80000000u));
        const String r = fresh(Ty::I32);
        line("xor.b32 " + r + ", " + use(v) + ", -2147483648");
        return r;
    };
    const bool swapped = i->ops[0]->is_const();
    const bool less = i->op == Op::Ult || i->op == Op::Ule, or_equal = i->op == Op::Ule || i->op == Op::Uge;
    const String x = flip(i->ops[swapped]), y = flip(i->ops[!swapped]);
    line(String("setp.") + (less != swapped ? "l" : "g") + (or_equal ? "e" : "t") + ".s32 " + p + ", " + x + ", " + y);
}

String Emitter::comparison(Op op, Ty ty) {
    const String bits = bits_suffix(ty);
    const String either = ty == Ty::I64 ? ".s64 " : ".b32 ", with_sign = ".s" + bits + " ", without = ".u" + bits + " ";
    switch (op) {
        case Op::Eq: return "eq" + either;
        case Op::Ne: return "ne" + either;
        case Op::Slt: return "lt" + with_sign;
        case Op::Sle: return "le" + with_sign;
        case Op::Sgt: return "gt" + with_sign;
        case Op::Sge: return "ge" + with_sign;
        case Op::Ult: return "lt" + without;
        case Op::Ule: return "le" + without;
        case Op::Ugt: return "gt" + without;
        case Op::Uge: return "ge" + without;
        case Op::FEq: return "eq" + float_type(ty) + " ";
        case Op::FNe: return "neu" + float_type(ty) + " ";
        case Op::FLt: return "lt" + float_type(ty) + " ";
        case Op::FLe: return "le" + float_type(ty) + " ";
        case Op::FGt: return "gt" + float_type(ty) + " ";
        default: return "ge" + float_type(ty) + " ";
    }
}

const char* Emitter::unordered_opposite(Op op) {
    switch (op) {
        case Op::FLt: return "geu";
        case Op::FLe: return "gtu";
        case Op::FGt: return "leu";
        case Op::FGe: return "ltu";
        default: return nullptr;
    }
}

void Emitter::emit_compare(const Inst* i) {
    if (!wants_predicate_[id(i)] && !wants_register_[id(i)]) return;
    const Inst *a = i->ops[0], *b = i->ops[1];
    if (i->op == Op::Slt && !wants_predicate_[id(i)] && b->is_const(0) && a->ty == Ty::I32 && !is_literal(a))
        return instruction(i, "shr.u32", {use(a), "31"});
    const String p = predicate_register(i);
    if (compare_booleans(i, p) || compare_magnitude(i, p) || compare_with_constant(i, p)) return define_number(i, p);
    if (tested_as_signed_[id(i)]) {
        compare_as_signed(i, p);
        return define_number(i, p);
    }
    const Ty ty = is_literal(a) ? b->ty : a->ty;
    const bool addresses = !is_literal(a) && !is_literal(b) && space_[id(a)] > Space::Generic
        && space_[id(b)] == space_[id(a)];
    const String x = is_literal(a) ? as_register(a) : addresses ? raw(a) : use(a);
    const char* opposite = ty == Ty::F32 ? unordered_opposite(i->op) : nullptr;
    const String truth = opposite ? fresh_predicate() : p;
    line("setp." + (opposite ? opposite + float_type(ty) + " " : comparison(i->op, ty)) + truth + ", " + x + ", "
        + (addresses ? raw(b) : use(b)));
    if (opposite) line("not.pred " + p + ", " + truth);
    define_number(i, p);
}

}
