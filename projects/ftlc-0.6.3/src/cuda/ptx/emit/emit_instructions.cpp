// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

void Emitter::instruction(const Inst* destination, StringView opcode, std::initializer_list<StringView> operands) {
    out_ += '\t', out_ += opcode, out_ += ' ', out_ += reg(destination);
    for (StringView operand : operands) out_ += ", ", out_ += operand;
    out_ += ";\n";
}

void Emitter::float_binary(const Inst* i, const char* op, const char* round) {
    instruction(i, String(op) + round + float_type(i->ty), {use(i->ops[0]), use(i->ops[1])});
}

void Emitter::copy_memory(const Inst* dst, const Inst* src, u64 bytes, u32 align) {
    const u32 step = min(max(align, 1u), 8u);
    if (bytes > u64(max_copied_in_line)) return copy_in_loop(dst, src, bytes, step);
    Vec<Pair<String, String>> stores;
    for (u64 at = 0; at < bytes;) {
        u32 w = step;
        while (w > bytes - at) w >>= 1;
        const String v = fresh(w == 8 ? Ty::I64 : Ty::I32), type = ".u" + std::to_string(w * 8) + " ";
        const Address from = address(src, i64(at));
        line("ld" + String(space_suffix(from.space)) + type + v + ", " + from.text);
        const Address to = address(dst, i64(at), true);
        stores.push_back({"st" + String(space_suffix(to.space)) + type + to.text, v});
        at += w;
    }
    for (const auto& [st, v] : stores) line(st + ", " + v);
}

void Emitter::copy_in_loop(const Inst* dst, const Inst* src, u64 bytes, u32 step) {
    const String at = fresh(Ty::I64), d = as_register(dst), s = as_register(src);
    const String v = fresh(step == 8 ? Ty::I64 : Ty::I32), more = fresh_predicate(), address = fresh(Ty::I64);
    const String loop = "$L_copy" + std::to_string(++label_count_), bits = std::to_string(step * 8);
    line("mov.u64 " + at + ", 0");
    out_ += loop + ":\n";
    line("add.s64 " + address + ", " + s + ", " + at);
    line("ld.u" + bits + " " + v + ", [" + address + "]");
    line("add.s64 " + address + ", " + d + ", " + at);
    line("st.u" + bits + " [" + address + "], " + v);
    line("add.s64 " + at + ", " + at + ", " + std::to_string(step));
    const u64 whole = bytes / step * step;
    line("setp.lt.u64 " + more + ", " + at + ", " + std::to_string(whole));
    line("@" + more + " bra " + loop);
    for (u64 k = whole; k < bytes; ++k) {
        line("ld.u8 " + v + ", [" + s + "+" + std::to_string(k) + "]");
        line("st.u8 [" + d + "+" + std::to_string(k) + "], " + v);
    }
}

void Emitter::read_argument(const Inst* i) {
    const usize k = usize(i->imm);
    if (!f_.kernel) {
        line(String("ld.param.b") + bits_suffix(i->ty) + " " + reg(i) + ", [" + param(k) + "]");
        if (const auto own = names_.own_args.find(&f_); own != names_.own_args.end() && own->second[k])
            make_own(reg(i), i->ty);
        return;
    }
    const KernelParam& p = f_.kernel->params[k];
    if (p.by_ref) {
        if (space_[id(i)] == Space::Param) line("mov.b64 " + reg(i) + ", " + param(k));
        else instruction(i, "add.u64", {stack_base(), std::to_string(param_stack_offset_[k])});
        return;
    }
    if (p.pointer) {
        String generic = fresh(Ty::I64);
        line("ld.param.u64 " + generic + ", [" + param(k) + "]");
        return line("cvta.to.global.u64 " + reg(i) + ", " + generic);
    }
    line("ld.param." + String(memory_type(p.mem, p.sign && p.mem != Ty::I32)) + " " + reg(i) + ", [" + param(k) + "]");
}

void Emitter::load(const Inst* i) {
    const char* type = memory_type(i->mem, i->mem_signed);
    if (!type) unsupported(i, "internal: ptx: a vector load");
    const Address a = address(i->ops[0]);
    const String ld = "ld" + load_suffixes(i, a.space);
    if (i->ty == Ty::F64 && i->mem == Ty::F32) {
        String narrow = fresh(Ty::F32);
        line(ld + ".f32 " + narrow + ", " + a.text);
        return line("cvt.f64.f32 " + reg(i) + ", " + narrow);
    }
    if (space_[id(i)] == Space::Global) {
        String generic = fresh(Ty::I64);
        line(ld + ".u64 " + generic + ", " + a.text);
        return line("cvta.to.global.u64 " + reg(i) + ", " + generic);
    }
    if (is_float(i->ty) != is_float(i->mem)) type = ty_size(i->mem) == 8 ? "b64" : "b32";
    if (i->mem == Ty::I32 && i->ty != Ty::I64) type = "u32";
    line(ld + "." + type + " " + reg(i) + ", " + a.text);
}

void Emitter::store(const Inst* i) {
    if (i->lifetime) return;
    const char* type = memory_type(i->mem, false);
    if (!type) unsupported(i, "internal: ptx: a vector store");
    const Inst* v = i->ops[1];
    const bool wide = i->mem == Ty::I64;
    String value;
    if (wide && v->ty == Ty::I32 && !is_literal(v)) {
        value = fresh(Ty::I64);
        line("cvt.u64.u32 " + value + ", " + use(v));
    } else if (v->op == Op::Const && wide != (v->ty == Ty::I64)) {
        value = fresh(wide ? Ty::I64 : Ty::I32);
        line((wide ? "mov.u64 " : "mov.u32 ") + value + ", " + std::to_string(wide ? v->imm : i32(v->imm)));
    } else if (i->mem == Ty::F32 && v->ty == Ty::F64) {
        value = fresh(Ty::F32);
        if (v->op == Op::FConst) {
            Inst narrow = *v;
            narrow.ty = Ty::F32;
            line("mov.f32 " + value + ", " + literal(&narrow));
        } else line("cvt.rn.f32.f64 " + value + ", " + as_register(v));
        const Address a = address(i->ops[0], 0, true);
        return line("st" + String(space_suffix(a.space)) + ".f32 " + a.text + ", " + value);
    } else value = as_register(v);
    const Address a = address(i->ops[0], 0, true);
    if (is_float(v->ty) != is_float(i->mem)) type = ty_size(i->mem) == 8 ? "b64" : "b32";
    const String opcode = "st" + String(space_suffix(a.space)) + streaming_suffix(i, a.space) + "." + type;
    line(opcode + " " + a.text + ", " + value);
}

void Emitter::copy_value(const Inst* i) {
    const Inst* v = i->ops[0];
    if (i->ty != Ty::I32 || v->ty != Ty::I64) return instruction(i, move_opcode(i->ty), {raw(v)});
    if (v->op == Op::Call) return instruction(i, "cvt.u32.u64", {raw(v)});
    line("mov.u32 " + reg(i) + ", " + (v->op == Op::GlobalAddr ? names_.globals[usize(v->imm)]
        : "__local_depot" + plus_offset(stack_offset_[id(v)])));
}

void Emitter::select(const Inst* i) {
    const Space s = space_[id(i)];
    auto arm = [&](const Inst* v) { return s > Space::Generic ? in_space(v, s) : use(v); };
    const String p = as_predicate(i->ops[0]), a = arm(i->ops[1]), b = arm(i->ops[2]);
    const bool minus_zero = any_of(i->ops, [&](const Inst* o) {
        return o->op == Op::FConst && o->fimm == 0 && (std::signbit(o->fimm) || read_by_negation(i));
    });
    const char* type = i->ty == Ty::I64 ? "b64 " : i->ty == Ty::F64 ? "f64 "
        : i->ty == Ty::F32 && !minus_zero ? "f32 " : "b32 ";
    line(String("selp.") + type + reg(i) + ", " + a + ", " + b + ", " + p);
}

void Emitter::widen(const Inst* i, bool sign) {
    const Inst* v = i->ops[0];
    if (v->ty == Ty::I64) return unary(i, "mov.b64");
    if (i->ty != Ty::I64) return unary(i, "mov.b32");
    if (!is_literal(v) && only_added(i)) return instruction(i, sign ? "mul.wide.s32" : "mul.wide.u32", {use(v), "1"});
    unary(i, sign ? "cvt.s64.s32" : "cvt.u64.u32");
}

void Emitter::widen_low_bits(const Inst* i, bool byte) {
    if (byte && middle_byte(i, false)) return;
    const bool wide = i->ty == Ty::I64, from_wide = i->ops[0]->ty == Ty::I64;
    if (from_wide && wide) return instruction(i, "and.b64", {use(i->ops[0]), byte ? "255" : "65535"});
    if (!from_wide && !wide) return low_bits(i, byte);
    unary(i, String(wide ? "cvt.u64" : "cvt.u32") + (byte ? ".u8" : ".u16"));
}

void Emitter::integer_to_float(const Inst* i, bool sign) {
    const Inst* x = i->ops[0];
    const String cvt = i->ty == Ty::F32 ? "cvt.rn.f32." : "cvt.rn.f64.";
    if (x->ty == Ty::I64 && x->op == Op::ZExt && x->ops[0]->ty == Ty::I32 && !is_literal(x->ops[0]))
        return instruction(i, cvt + "u32", {use(x->ops[0])});
    instruction(i, cvt + (sign ? "s" : "u") + bits_suffix(x->ty), {as_register(x)});
}

void Emitter::float_to_integer(const Inst* i) {
    const bool wide = i->ty == Ty::I64, widened_later = wide && i->imm == fp_to_u32_saturated;
    const String r = widened_later ? fresh(Ty::I32) : reg(i);
    line(String("cvt.rzi.") + (i->imm ? "u" : "s") + (wide && !widened_later ? "64" : "32")
        + (i->ops[0]->ty == Ty::F32 ? ".f32 " : ".f64 ") + r + ", " + as_register(i->ops[0]));
    if (widened_later) line("cvt.u64.u32 " + reg(i) + ", " + r);
}

const char* Emitter::float_conversion(Ty from, Ty to) {
    if (from == to) return to == Ty::F32 ? "mov.f32" : "mov.f64";
    if (to == Ty::F64) return Cuda::function_rules.ftz ? "cvt.ftz.f64.f32" : "cvt.f64.f32";
    return Cuda::function_rules.ftz ? "cvt.rn.ftz.f32.f64" : "cvt.rn.f32.f64";
}

void Emitter::emit(const Inst* i) {
    const bool w = i->ty == Ty::I64;
    if (usize k = 0; const Inst* m = fused_product(i, &k)) return sum_of_product(i, m, k);
    if (!spelled_negation_.empty() && spelled_negation_[id(i)]) return spell_negation(i, negated(i));
    switch (i->op) {
        case Op::Const: case Op::FConst: return;
        case Op::Arg: return read_argument(i);
        case Op::Alloca: return instruction(i, "add.u64", {stack_base(), std::to_string(stack_offset_[id(i)])});
        case Op::GlobalAddr: return line("mov.u64 " + reg(i) + ", " + names_.globals[usize(i->imm)]);
        case Op::StrAddr: return line("mov.u64 " + reg(i) + ", " + names_.strings[usize(i->imm)]);
        case Op::Load: return load(i);
        case Op::Store: return store(i);
        case Op::MemCopy: return copy_memory(i->ops[0], i->ops[1], u64(i->imm), i->align());
        case Op::Copy: return copy_value(i);
        case Op::Select: return select(i);

        case Op::Add: case Op::Sub: return sum(i);
        case Op::Mul: return multiply(i);
        case Op::MulHS: return binary(i, w ? "mul.hi.s64" : "mul.hi.s32");
        case Op::MulHU: return high_product(i);
        case Op::SDiv: return binary(i, w ? "div.s64" : "div.s32");
        case Op::UDiv: return binary(i, w ? "div.u64" : "div.u32");
        case Op::SRem: return binary(i, w ? "rem.s64" : "rem.s32");
        case Op::URem: return binary(i, w ? "rem.u64" : "rem.u32");
        case Op::Neg: return negate(i);
        case Op::Ovf: return overflow_test(i);

        case Op::And: case Op::Or: case Op::Xor: return logic(i);
        case Op::Not: return unary(i, w ? "not.b64" : "not.b32");
        case Op::Shl: return shift_left(i);
        case Op::Sar: return shift(i, w ? "shr.s64" : "shr.s32");
        case Op::Shr: return shift(i, w ? "shr.u64" : "shr.u32");
        case Op::Rotl: return rotate_left(i);
        case Op::Bswap: return reverse_bytes(i);
        case Op::Clz: case Op::Ctz: case Op::Popcnt: return count_bits(i);

        case Op::FAdd: return float_binary(i, "add", rounding_suffix());
        case Op::FSub: return float_binary(i, "sub", rounding_suffix());
        case Op::FMul: return float_binary(i, "mul", bits_read(i) ? ".rn" : rounding_suffix());
        case Op::FDiv: return divide(i);
        case Op::FNeg: return unary(i, "neg" + float_type(i->ty));
        case Op::FAbs: return unary(i, "abs" + float_type(i->ty));
        case Op::FSqrt:
            return unary(i, String("sqrt") + (Cuda::function_rules.fast_math && i->ty == Ty::F32 ? ".approx.ftz.f32"
                : ".rn" + float_type(i->ty)));
        case Op::FFma:
            return instruction(i, "fma.rn" + float_type(i->ty), {use(i->ops[0]), use(i->ops[1]), use(i->ops[2])});
        case Op::FMin: case Op::FMax: return float_extreme(i);
        case Op::FRound: {
            static constexpr const char* modes[] = {".rni", ".rmi", ".rpi", ".rzi"};
            return instruction(i, "cvt" + String(i->imm & 4 ? ".rni" : modes[i->imm & 3]) + float_type(i->ty)
                + (i->ty == Ty::F32 ? ".f32" : ".f64"), {as_register(i->ops[0])});
        }
        case Op::FCopySign:
            return instruction(i, i->ty == Ty::F32 ? "copysign.f32" : "copysign.f64",
                {use(i->ops[1]), use(i->ops[0])});

        case Op::SExt: case Op::ZExt: return widen(i, i->op == Op::SExt);
        case Op::Trunc: return unary(i, i->ops[0]->ty == Ty::I32 ? "mov.b32" : "cvt.u32.u64");
        case Op::SExt8:
            if (middle_byte(i, true)) return;
            return unary(i, w ? "cvt.s64.s8" : "cvt.s32.s8");
        case Op::SExt16: return unary(i, w ? "cvt.s64.s16" : "cvt.s32.s16");
        case Op::ZExt8: case Op::ZExt16: return widen_low_bits(i, i->op == Op::ZExt8);
        case Op::SIToF: case Op::UIToF: return integer_to_float(i, i->op == Op::SIToF);
        case Op::FToSI: return float_to_integer(i);
        case Op::FRound32: {
            if (i->ty == Ty::F32) return unary(i, float_conversion(i->ops[0]->ty, Ty::F32));
            const String narrow = fresh(Ty::F32);
            line("cvt.rn.f32.f64 " + narrow + ", " + as_register(i->ops[0]));
            return line("cvt.f64.f32 " + reg(i) + ", " + narrow);
        }
        case Op::FExt: return unary(i, float_conversion(i->ops[0]->ty, Ty::F64));
        case Op::FTrunc: return unary(i, float_conversion(i->ops[0]->ty, Ty::F32));
        case Op::Bitcast: return unary(i, ty_size(i->ty) == 8 ? "mov.b64" : "mov.b32");

        case Op::Call: return emit_call(i);
        case Op::Syscall: return emit_atomic(i);
        default:
            if (is_compare(i->op)) return emit_compare(i);
            unsupported(i, (String("internal: ptx: cannot generate code for '") + op_name(i->op) + "'").c_str());
    }
}

}
