// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

String Emitter::float_literal(f32 number) { return std::format("0f{:08X}", std::bit_cast<u32>(number)); }
String Emitter::float_literal(f64 number) { return std::format("0d{:016X}", std::bit_cast<u64>(number)); }

String Emitter::literal(const Inst* i) {
    if (i->op == Op::FConst) return i->ty == Ty::F32 ? float_literal(f32_value(i->fimm)) : float_literal(i->fimm);
    if (i->ty == Ty::F32) return std::format("0f{:08X}", u32(i->imm));
    if (i->ty == Ty::F64) return std::format("0d{:016X}", u64(i->imm));
    if (i->ty == Ty::I32) return std::to_string(i32(i->imm));
    return i->imm == INT64_MIN ? "0x8000000000000000" : std::to_string(i->imm);
}

String Emitter::reg(const Inst* i) {
    i32& r = register_[id(i)];
    if (!r) r = i32(++register_count_[register_class(i->ty)]);
    return String(register_prefix(i->ty)) + std::to_string(r);
}

String Emitter::predicate_register(const Inst* i) {
    i32& r = predicate_[id(i)];
    if (!r) r = i32(++register_count_[predicates]);
    return "%p" + std::to_string(r);
}

String Emitter::generic(const Inst* v) {
    if (is_literal(v)) {
        const String p = pooled(v);
        return p.empty() ? literal(v) : p;
    }
    Space s = space_[id(v)];
    if (s > Space::Generic && v->ty == Ty::I64) {
        String r = fresh(Ty::I64);
        if (s == Space::Param) need_version(77);
        line("cvta" + String(space_name(s)) + ".u64 " + r + ", " + raw(v));
        return r;
    }
    if (boolean_[id(v)] && !wants_register_[id(v)])
        fatal("internal: ptx: a condition's value was not planned (%s)", f_.name.c_str());
    return reg(v);
}

String Emitter::raw(const Inst* v) { return is_literal(v) ? literal(v) : reg(v); }

String Emitter::in_space(const Inst* v, Space want) {
    return space_[id(v)] == want && want > Space::Generic ? raw(v) : use(v);
}

String Emitter::as_register(const Inst* v) {
    if (!is_literal(v)) return use(v);
    String r = fresh(v->ty);
    const char* type = v->ty == Ty::F32 ? "f32 " : v->ty == Ty::F64 ? "f64 " : v->ty == Ty::I64 ? "u64 " : "u32 ";
    line(String("mov.") + type + r + ", " + literal(v));
    return r;
}

String Emitter::as_predicate(const Inst* c) {
    if (!is_literal(c) && boolean_[id(c)]) return predicate_register(c);
    String p = fresh_predicate();
    if (is_literal(c)) line("setp.ne.b32 " + p + ", " + as_register(c) + ", 0");
    else if (c->ty == Ty::I64) line("setp.ne.b64 " + p + ", " + use(c) + ", 0");
    else against_zero(p, c, false);
    return p;
}

void Emitter::against_zero(const String& p, const Inst* v, bool zero) {
    String x = use(v);
    if (v->op == Op::And && v->ops[1]->is_const() && std::has_single_bit(u32(v->ops[1]->imm))) {
        const String turned = fresh(Ty::I32);
        line("xor.b32 " + turned + ", " + x + ", " + literal(v->ops[1]));
        x = turned, zero = !zero;
    }
    line(String(zero ? "setp.eq.b32 " : "setp.ne.b32 ") + p + ", " + x + ", 0");
}

String Emitter::pooled(const Inst* v) {
    constexpr usize most = 512;
    if (Cuda::arch.sm < 100 || v->ty != Ty::F64 || v->op != Op::FConst || pooled_doubles_.size() >= most) return "";
    const u64 bits = std::bit_cast<u64>(v->fimm);
    if (!u32(bits)) return "";
    if (const auto here = pooled_registers_.find(bits); here != pooled_registers_.end()) return here->second;
    if (!exchange(may_take_pooled_, false)) return "";
    const usize k = usize(find(pooled_doubles_, bits) - pooled_doubles_.begin());
    if (k == pooled_doubles_.size()) pooled_doubles_.push_back(bits);
    String r = fresh(Ty::F64);
    line("ld.const.f64 " + r + ", [" + pool_name(names_.funcs[&f_]) + plus_offset(i64(k) * 8) + "]");
    return pooled_registers_[bits] = r;
}

void Emitter::pick_bytes(const String& to, const String& a, const String& b, u32 pick) {
    String& r = byte_pick_registers_[pick];
    if (r.empty()) {
        r = fresh(Ty::I32);
        line("ld.const.b32 " + r + ", [" + pick_name(pick) + "]");
        byte_picks_.push_back(pick);
    }
    line("prmt.b32 " + to + ", " + a + ", " + b + ", " + r);
}

void Emitter::low_bits(const Inst* i, bool byte) {
    const bool index = std::ranges::all_of(users().of(i), [&](const Inst* u) {
        return u->op == Op::ZExt && only_added(u);
    });
    const String x = use(i->ops[0]);
    if (index) instruction(i, "and.b32", {x, byte ? "255" : "65535"});
    else instruction(i, "bfe.u32", {x, "0", byte ? "8" : "16"});
}

bool Emitter::read_as_unsigned_float(const Inst* i) {
    return any_of(users().of(i), [&](const Inst* u) {
        return u->op == Op::UIToF || (u->op == Op::SIToF && i->op == Op::ZExt)
            || (u->op == Op::ZExt && read_as_unsigned_float(u));
    });
}

bool Emitter::widened_from_less(const Inst* v, i64 n) {
    Vec<const Inst*> ways{v};
    for (usize k = 0; k < ways.size(); ++k) {
        const Inst* w = ways[k];
        if (w->op == Op::Load && ty_size(w->mem) * 8 < n) return true;
        if (w->op == Op::Arg && f_.kernel && ty_size(f_.kernel->params[usize(w->imm)].mem) * 8 < n) return true;
        if (w->op != Op::Phi && w->op != Op::Select) continue;
        for (const Inst* x : w->ops)
            if (x->ty == v->ty && std::ranges::find(ways, x) == ways.end()) ways.push_back(x);
    }
    return false;
}

bool Emitter::middle_byte(const Inst* i, bool sign) {
    const Inst* x = i->ops[0];
    if (i->ty != Ty::I32 || x->ty != Ty::I32 || (x->op != Op::Shr && x->op != Op::Sar) || is_literal(x->ops[0]))
        return false;
    if (!x->ops[1]->is_const(8) && !x->ops[1]->is_const(16)) return false;
    if (widened_from_less(x->ops[0], x->ops[1]->imm + 8)) return false;
    if (sign && read_as_unsigned_float(i)) return false;
    instruction(i, sign ? "bfe.s32" : "bfe.u32", {use(x->ops[0]), std::to_string(x->ops[1]->imm), "8"});
    return true;
}

String Emitter::shift_amount(const Inst* n) {
    if (n->is_const()) return std::to_string(u32(n->imm));
    if (n->ty == Ty::I32) return use(n);
    const String r = fresh(Ty::I32);
    line("cvt.u32.u64 " + r + ", " + use(n));
    return r;
}

String Emitter::stack_base() {
    String r = fresh(Ty::I64);
    line("mov.u64 " + r + ", __local_depot");
    return r;
}

String Emitter::hidden_zero() {
    const String at = fresh(Ty::I32), below = fresh(Ty::I32), none = fresh(Ty::I32);
    line("mov.u32 " + at + ", %lanemask_eq");
    line("mov.u32 " + below + ", %lanemask_lt");
    line("and.b32 " + none + ", " + at + ", " + below);
    return none;
}

void Emitter::make_own(const String& r, Ty ty) {
    const String none = hidden_zero();
    const bool wide = ty_size(ty) == 8;
    const String zero = wide ? fresh(Ty::I64) : none;
    if (wide) line("mov.b64 " + zero + ", {" + none + ", " + none + "}");
    line(String("xor.b") + bits_suffix(ty) + " " + r + ", " + r + ", " + zero);
}

}
