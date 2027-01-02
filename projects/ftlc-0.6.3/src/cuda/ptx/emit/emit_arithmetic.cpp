// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

void Emitter::sum(const Inst* i) {
    const Inst *x = i->ops[0], *y = i->ops[1];
    const bool wide = i->ty == Ty::I64, minus = i->op == Op::Sub;
    const Space s = space_[id(i)];
    String a = in_space(x, s), b = in_space(y, s);
    if (wide && minus && s == Space::Generic && !is_literal(x) && !is_literal(y) && space_[id(x)] > Space::Generic
        && space_[id(x)] == space_[id(y)])
        a = raw(x), b = raw(y);
    if (wide && minus && parts_of_rotation(x, y)) return line("mad.lo.s64 " + reg(i) + ", " + b + ", -1, " + a);
    if (!wide && s == Space::Generic && y->is_const() && i32(y->imm) == INT32_MIN)
        return line("xor.b32 " + reg(i) + ", " + a + ", " + b);
    line(String(minus ? "sub" : "add") + (wide ? ".s64 " : ".s32 ") + reg(i) + ", " + a + ", " + b);
}

void Emitter::multiply(const Inst* i) {
    const bool wide = i->ty == Ty::I64;
    if (multiply_specially(i)) return;
    if (wide && i->ops[1]->is_const(INT32_MIN)) {
        const String t = fresh(Ty::I64);
        line("shl.b64 " + t + ", " + use(i->ops[0]) + ", 31");
        return line("neg.s64 " + reg(i) + ", " + t);
    }
    binary(i, wide ? "mul.lo.s64" : "mul.lo.s32");
}

bool Emitter::multiply_specially(const Inst* i) {
    if (wide_multiply(i)) return true;
    if (has_hidden_scale(i)) return hidden_shift(i), true;
    return i->ty == Ty::I64 && multiply_halves(i);
}

void Emitter::high_product(const Inst* i) {
    const u32 d = divisor_of_high_product(i);
    if (!d) return binary(i, i->ty == Ty::I64 ? "mul.hi.u64" : "mul.hi.u32");
    const u32 up = u32(std::bit_width(d - 1));
    const u64 factor = u64(((static_cast<unsigned __int128>(1) << (32 + up)) + d - 1) / d);
    const String x = use(i->ops[0]->ops[0]), high = fresh(Ty::I32), r = fresh(Ty::I32);
    line("mul.hi.u32 " + high + ", " + x + ", " + std::to_string(i32(factor)));
    line("sub.s32 " + r + ", " + x + ", " + high);
    line("shr.u32 " + r + ", " + r + ", 1");
    line("add.s32 " + r + ", " + r + ", " + high);
    line("shr.u32 " + r + ", " + r + ", " + std::to_string(up - 1));
    line("cvt.u64.u32 " + reg(i) + ", " + r);
}

void Emitter::negate(const Inst* i) {
    if (const Inst* v = i->ops[0]; i->ty != Ty::I64 && v->op == Op::Call && v->callee && v->callee->ptx
        && StringView(v->callee->ptx) == "ptx:abs.s32 %0, %1;")
        return spell_negation(i, v);
    unary(i, i->ty == Ty::I64 ? "neg.s64" : "neg.s32");
}

void Emitter::logic(const Inst* i) {
    const Inst* mask = i->op == Op::And && i->ops[1]->is_const() ? i->ops[1] : nullptr;
    if (mask && mask->imm == 255 && middle_byte(i, false)) return;
    const String op = i->op == Op::And ? "and" : i->op == Op::Or ? "or" : "xor";
    if (boolean_[id(i)]) {
        if (!wants_predicate_[id(i)] && !wants_register_[id(i)]) return;
        const String a = as_predicate(i->ops[0]), b = as_predicate(i->ops[1]), p = predicate_register(i);
        line(op + ".pred " + p + ", " + a + ", " + b);
        return define_number(i, p);
    }
    if (mask && i->ty != Ty::I64 && (mask->imm == 255 || mask->imm == 65535)) return low_bits(i, mask->imm == 255);
    binary(i, op + (i->ty == Ty::I64 ? ".b64" : ".b32"));
}

void Emitter::shift_left(const Inst* i) {
    if (!multiply_specially(i)) shift(i, i->ty == Ty::I64 ? "shl.b64" : "shl.b32");
}

void Emitter::shift(const Inst* i, const char* op) {
    const String amount = shift_amount(i->ops[1]);
    instruction(i, op, {use(i->ops[0]), amount});
}

void Emitter::rotate_left(const Inst* i) {
    const String n = shift_amount(i->ops[1]), x = as_register(i->ops[0]);
    if (i->ty != Ty::I64) return line("shf.l.wrap.b32 " + reg(i) + ", " + x + ", " + x + ", " + n);
    const String high = fresh(Ty::I64), low = fresh(Ty::I64);
    if (i->ops[1]->is_const()) {
        const i64 k = i->ops[1]->imm & 63;
        line("shl.b64 " + high + ", " + x + ", " + std::to_string(k));
        line("shr.u64 " + low + ", " + x + ", " + std::to_string(64 - k));
        return line("add.u64 " + reg(i) + ", " + high + ", " + low);
    }
    const String rest = fresh(Ty::I32), by = fresh(Ty::I32);
    line("and.b32 " + by + ", " + n + ", 63");
    line("sub.u32 " + rest + ", 64, " + by);
    line("shl.b64 " + high + ", " + x + ", " + by);
    line("shr.u64 " + low + ", " + x + ", " + rest);
    line("or.b64 " + reg(i) + ", " + high + ", " + low);
}

void Emitter::reverse_bytes(const Inst* i) {
    constexpr u32 reversed = 0x0123;
    const String x = as_register(i->ops[0]);
    if (i->ty != Ty::I64) return pick_bytes(reg(i), x, "0", reversed);
    const String lo = fresh(Ty::I32), hi = fresh(Ty::I32), upper = fresh(Ty::I64), a = fresh(Ty::I64),
        b = fresh(Ty::I64);
    line("cvt.u32.u64 " + lo + ", " + x);
    line("shr.u64 " + upper + ", " + x + ", 32");
    line("cvt.u32.u64 " + hi + ", " + upper);
    pick_bytes(lo, lo, "0", reversed);
    pick_bytes(hi, hi, "0", reversed);
    line("cvt.u64.u32 " + a + ", " + lo);
    line("shl.b64 " + a + ", " + a + ", 32");
    line("cvt.u64.u32 " + b + ", " + hi);
    line("or.b64 " + reg(i) + ", " + a + ", " + b);
}

void Emitter::count_bits(const Inst* i) {
    const Inst* v = i->ops[0];
    const bool wide = v->ty == Ty::I64;
    const String type = wide ? ".b64 " : ".b32 ";
    String x = as_register(v);
    const String r = i->ty == Ty::I64 ? fresh(Ty::I32) : reg(i);
    if (i->op == Op::Ctz) {
        const String turned = fresh(v->ty);
        line("brev" + type + turned + ", " + x), x = turned;
    }
    const bool not_zero = !wide && v->op == Op::Or && v->ops[1]->is_const() && i32(v->ops[1]->imm) != 0;
    line((i->op == Op::Popcnt ? "popc" + type : not_zero ? "bfind.shiftamt.u32 " : "clz" + type) + r + ", " + x);
    if (i->ty == Ty::I64) line("cvt.u64.u32 " + reg(i) + ", " + r);
}

void Emitter::float_extreme(const Inst* i) {
    const String p = fresh_predicate(), a = as_register(i->ops[0]), b = use(i->ops[1]);
    line((i->op == Op::FMin ? "setp.geu" : "setp.leu") + float_type(i->ty) + " " + p + ", " + a + ", " + b);
    line(String(i->ty == Ty::F32 ? "selp.f32 " : "selp.f64 ") + reg(i) + ", " + b + ", " + a + ", " + p);
}

void Emitter::divide(const Inst* i) {
    const bool approximate = Cuda::function_rules.fast_math && i->ty == Ty::F32;
    const Inst* d = i->ops[1];
    if (i->ops[0]->op != Op::FConst || i->ops[0]->fimm != 1) {
        if (!divide_by_constant(i)) float_binary(i, "div", approximate ? ".approx" : ".rn");
        return;
    }
    if (approximate) {
        if (const Inst* q = inverse_root(i)) return instruction(i, "rsqrt.approx.ftz.f32", {use(q->ops[0])});
        return instruction(i, "rcp.approx.ftz.f32", {as_register(d)});
    }
    if (i->ty == Ty::F32 && !Cuda::function_rules.ftz && !is_literal(d)) return reciprocal(i);
    instruction(i, "rcp.rn" + float_type(i->ty), {as_register(d)});
}

void Emitter::reciprocal(const Inst* i) {
    const String x = as_register(i->ops[1]), bits = fresh(Ty::I32), normal = fresh_predicate(), y = fresh(Ty::F32),
        error = fresh(Ty::F32), done = "$L_div" + std::to_string(++label_count_);
    line("shl.b32 " + bits + ", " + x + ", 1");
    line("add.s32 " + bits + ", " + bits + ", -16777216");
    line("setp.lt.u32 " + normal + ", " + bits + ", -67108864");
    line("rcp.approx.ftz.f32 " + y + ", " + x);
    line("fma.rn.f32 " + error + ", " + x + ", " + y + ", 0fBF800000");
    line("neg.f32 " + error + ", " + error);
    line("fma.rn.f32 " + reg(i) + ", " + y + ", " + error + ", " + y);
    line("@" + normal + " bra " + done);
    line("rcp.rn.f32 " + reg(i) + ", " + x);
    out_ += done + ":\n";
}

void Emitter::sum_of_product(const Inst* i, const Inst* m, usize k) {
    const Inst* c = i->ops[1 - k];
    if (step_in_halves(m, i)) {
        Inst by = constant_factor(m);
        if (i->op == Op::Sub) by.imm = i64(-u64(by.imm));
        return product_in_halves(reg(i), m->ops[0], &by, c);
    }
    if (i->op != Op::Add) return fused_multiply_add(i, m, k);
    if (i->ty == Ty::I32) return instruction(i, "mad.lo.s32", {use(m->ops[0]), use(m->ops[1]), use(c)});
    const Inst *x = m->ops[0], *second = nullptr;
    is_wide_multiply(m, &second);
    const String by = second ? use(second) : std::to_string(constant_factor(m).imm);
    const String product = fresh(Ty::I64);
    const Inst* index = x->ops[0];
    String value;
    if (repeat_index(index, m->block)) {
        const String first = use(index->ops[0]);
        value = fresh(Ty::I32);
        line("add.s32 " + value + ", " + first + ", " + use(index->ops[1]));
    } else value = use(index);
    line(String(x->op == Op::SExt ? "mul.wide.s32 " : "mul.wide.u32 ") + product + ", " + value + ", " + by);
    instruction(i, "add.s64", {in_space(c, space_[id(i)]), product});
}

void Emitter::fused_multiply_add(const Inst* i, const Inst* m, usize k) {
    const Inst* c = i->ops[1 - k];
    const String type = float_type(i->ty);
    String a = as_register(m->ops[0]), added;
    const String b = use(m->ops[1]);
    if (i->op == Op::FSub && k == 0 && c->op == Op::FConst) {
        Inst negative = *c;
        negative.fimm = -negative.fimm;
        added = literal(&negative);
    } else if (i->op == Op::FSub) {
        const String negative = fresh(i->ty);
        line("neg" + type + " " + negative + ", " + (k == 0 ? use(c) : a));
        (k == 0 ? added : a) = negative;
    }
    instruction(i, "fma.rn" + type, {a, b, added.empty() ? use(c) : added});
}

bool Emitter::is_wide_multiply(const Inst* i, const Inst** second) {
    const Inst *a = i->ops[0], *c = i->ops[1];
    *second = nullptr;
    if (i->ty != Ty::I64 || (a->op != Op::SExt && a->op != Op::ZExt) || a->ops[0]->ty != Ty::I32
        || is_literal(a->ops[0]))
        return false;
    if (i->op == Op::Shl) return c->is_const() && c->imm >= 0 && c->imm <= 30;
    if (c->is_const()) return c->imm <= INT32_MAX && c->imm >= (a->op == Op::SExt ? -INT32_MAX : 0);
    if (c->op != a->op || c->ops[0]->ty != Ty::I32 || is_literal(c->ops[0])) return false;
    *second = c->ops[0];
    return true;
}

bool Emitter::wide_multiply(const Inst* i) {
    const Inst* second = nullptr;
    if (!is_wide_multiply(i, &second)) return false;
    const String by = second ? use(second) : std::to_string(constant_factor(i).imm);
    instruction(i, i->ops[0]->op == Op::SExt ? "mul.wide.s32" : "mul.wide.u32", {use(i->ops[0]->ops[0]), by});
    return true;
}

Inst Emitter::constant_factor(const Inst* m) {
    Inst c = *m->ops[1];
    if (m->op == Op::Shl) c.imm = i64(u64{1} << c.imm);
    return c;
}

bool Emitter::may_be_split(const Inst* x, const Inst* y) const {
    return !is_literal(x) && x->op != Op::ZExt && y->op != Op::ZExt && known_space(x) <= Space::Generic
        && known_space(y) <= Space::Generic;
}

bool Emitter::read_as_given(const Inst* i) const {
    if (!f_.kernel || i->ty != Ty::I64) return false;
    if (i->op == Op::Arg) return true;
    if (i->op != Op::Load || i->mem != Ty::I64) return false;
    const Inst* b = base_offset(i->ops[0], false).base;
    return b->op == Op::Arg && f_.kernel->params[usize(b->imm)].by_ref && param_read_in_place_[usize(b->imm)];
}

bool Emitter::step_in_halves(const Inst* m, const Inst* sum) const {
    if ((sum->op != Op::Add && sum->op != Op::Sub) || sum->ty != Ty::I64 || space_[id(sum)] > Space::Generic)
        return false;
    const Inst *x = m->ops[0], *by = m->ops[1], *second;
    const bool factor = m->op == Op::Mul || (m->op == Op::Shl && u64(by->imm) < 64 && by->imm != 32);
    if (!by->is_const() || !factor || is_wide_multiply(m, &second) || !may_be_split(x, by)) return false;
    return !read_as_given(x) || u64(constant_factor(m).imm) >= 65536;
}

bool Emitter::multiply_halves(const Inst* i) {
    const Inst *x = i->ops[0], *y = i->ops[1];
    if (is_literal(x)) swap(x, y);
    if (!may_be_split(x, y)) return false;
    bool halves = i->op == Op::Mul;
    for (const Inst* u : users().of(i)) {
        if (step_in_halves(i, u)) {
            const Inst by = constant_factor(i);
            return product_in_halves(reg(i), x, &by, nullptr), true;
        }
        halves &= (u->op != Op::Add && u->op != Op::Sub) || u->ty != Ty::I64;
    }
    if (halves) product_in_halves(reg(i), x, y, nullptr);
    return halves;
}

void Emitter::product_in_halves(const String& r, const Inst* x, const Inst* y, const Inst* added) {
    const String a = fresh(Ty::I32), b = fresh(Ty::I32), lo = fresh(Ty::I32), hi = fresh(Ty::I32);
    const String p = fresh(Ty::I64);
    String c, d;
    bool upper = true;
    line("mov.b64 {" + a + ", " + b + "}, " + use(x));
    if (y->is_const()) {
        const u64 k = u64(y->imm);
        c = std::to_string(u32(k)), d = std::to_string(i32(k >> 32));
        upper = k >> 32 != 0;
    } else {
        c = fresh(Ty::I32), d = fresh(Ty::I32);
        line("mov.b64 {" + c + ", " + d + "}, " + use(y));
    }
    line("mul.wide.u32 " + p + ", " + a + ", " + c);
    if (added) line("add.s64 " + p + ", " + p + ", " + use(added));
    line("mov.b64 {" + lo + ", " + hi + "}, " + p);
    if (upper) line("mad.lo.s32 " + hi + ", " + a + ", " + d + ", " + hi);
    line("mad.lo.s32 " + hi + ", " + b + ", " + c + ", " + hi);
    line("mov.b64 " + r + ", {" + lo + ", " + hi + "}");
}

void Emitter::hidden_shift(const Inst* i) {
    const int by = std::countr_zero(u64(power_of_two(i)));
    if (i->ty == Ty::I32) instruction(i, "shf.l.clamp.b32", {"0", as_register(i->ops[0]), std::to_string(by)});
    else {
        instruction(i, "shl.b64", {as_register(i->ops[0]), std::to_string(by - 1)});
        line("add.s64 " + reg(i) + ", " + reg(i) + ", " + reg(i));
    }
}

bool Emitter::parts_of_rotation(const Inst* a, const Inst* b) {
    const bool opposite = (a->op == Op::Shl && b->op == Op::Shr) || (a->op == Op::Shr && b->op == Op::Shl);
    return opposite && a->ops[0] == b->ops[0] && a->ops[1]->is_const() && b->ops[1]->is_const()
        && a->ops[1]->imm + b->ops[1]->imm == 64;
}

void Emitter::spell_negation(const Inst* i, const Inst* x) {
    instruction(i, "xor.b32", {use(x), "-1"});
    line("add.s32 " + reg(i) + ", " + reg(i) + ", 1");
}

void Emitter::part_extreme(const Inst* i) {
    String zero = parting_zero_;
    if (i->ty == Ty::I64) zero = fresh(Ty::I64), line("cvt.u64.u32 " + zero + ", " + parting_zero_);
    line((i->ty == Ty::I64 ? "xor.b64 " : "xor.b32 ") + reg(i) + ", " + reg(i) + ", " + zero);
}

bool Emitter::divide_by_constant(const Inst* i) {
    const Inst *x = i->ops[0], *d = i->ops[1];
    const bool wide = i->ty == Ty::F64;
    if (d->op != Op::FConst || is_literal(x)
        || (!wide && (Cuda::function_rules.fast_math || Cuda::function_rules.ftz)))
        return false;
    const f64 c = wide ? d->fimm : f64(f32_value(d->fimm));
    int e = 0;
    if (!std::isfinite(c) || c == 0 || std::abs(std::frexp(c, &e)) == 0.5 || std::abs(e) > (wide ? 200 : 20))
        return false;
    auto text = [&](f64 v) { return wide ? float_literal(v) : float_literal(f32(v)); };
    const String t = wide ? ".f64 " : ".f32 ", y = text(wide ? 1 / c : f64(1 / f32(c))), a = as_register(x);
    const String q = fresh(i->ty), r = fresh(i->ty), high = fresh(Ty::I32), usual = fresh_predicate();
    const String done = "$L_div" + std::to_string(++label_count_);
    line("mul.rn" + t + q + ", " + a + ", " + y);
    line("fma.rn" + t + r + ", " + q + ", " + text(-c) + ", " + a);
    line("fma.rn" + t + reg(i) + ", " + r + ", " + y + ", " + q);
    if (i->imm) return true;
    if (wide) line("mov.b64 {" + fresh(Ty::I32) + ", " + high + "}, " + a);
    else line("mov.b32 " + high + ", " + a);
    const int shift = wide ? 20 : 23, from = wide ? 1023 - 700 : 127 - 60, count = wide ? 1400 : 160;
    line("shl.b32 " + high + ", " + high + ", 1");
    line("sub.s32 " + high + ", " + high + ", " + std::to_string(i64(from) << (shift + 1)));
    line("setp.lt.u32 " + usual + ", " + high + ", " + std::to_string(i64(count) << (shift + 1)));
    line("@" + usual + " bra " + done);
    line("div.rn" + t + reg(i) + ", " + a + ", " + text(c));
    out_ += done + ":\n";
    return true;
}

void Emitter::overflow_test(const Inst* i) {
    const Inst *x = i->ops[0], *y = i->ops[1];
    const bool wide = x->ty == Ty::I64 || y->ty == Ty::I64, without_sign = i->imm & ovf_unsigned;
    const i64 kind = i->imm & 3;
    const String p = fresh_predicate(), a = as_register(x), b = as_register(y);
    if (!wide) {
        const String extend = without_sign ? "cvt.u64.u32 " : "cvt.s64.s32 ";
        const String op = kind == ovf_add ? "add.s64 " : kind == ovf_sub ? "sub.s64 " : "mul.lo.s64 ";
        const String wide_a = fresh(Ty::I64), wide_b = fresh(Ty::I64), r = fresh(Ty::I64);
        const String low = fresh(Ty::I32), back = fresh(Ty::I64);
        line(extend + wide_a + ", " + a);
        line(extend + wide_b + ", " + b);
        line(op + r + ", " + wide_a + ", " + wide_b);
        line("cvt.u32.u64 " + low + ", " + r);
        line(extend + back + ", " + low);
        line("setp.ne.b64 " + p + ", " + r + ", " + back);
    } else if (kind == ovf_mul) {
        const String low = fresh(Ty::I64), high = fresh(Ty::I64);
        line(String(without_sign ? "mul.hi.u64 " : "mul.hi.s64 ") + high + ", " + a + ", " + b);
        if (without_sign) line("setp.ne.b64 " + p + ", " + high + ", 0");
        else {
            line("mul.lo.s64 " + low + ", " + a + ", " + b);
            line("shr.s64 " + low + ", " + low + ", 63");
            line("setp.ne.b64 " + p + ", " + high + ", " + low);
        }
    } else if (without_sign) {
        const String r = fresh(Ty::I64);
        if (kind == ovf_sub) line("setp.lt.u64 " + p + ", " + a + ", " + b);
        else {
            line("add.u64 " + r + ", " + a + ", " + b);
            line("setp.lt.u64 " + p + ", " + r + ", " + a);
        }
    } else {
        const String r = fresh(Ty::I64), q = fresh(Ty::I64), z = fresh(Ty::I64);
        line(String(kind == ovf_add ? "add.s64 " : "sub.s64 ") + r + ", " + a + ", " + b);
        line("xor.b64 " + q + ", " + a + ", " + (kind == ovf_add ? r : b));
        line("xor.b64 " + z + ", " + (kind == ovf_add ? b : a) + ", " + r);
        line("and.b64 " + q + ", " + q + ", " + z);
        line("setp.lt.s64 " + p + ", " + q + ", 0");
    }
    line("selp.u32 " + reg(i) + ", 1, 0, " + p);
}

}
