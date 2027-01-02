// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "cuda/ptx/emit/emitter.h"

namespace Ftl::Ptx {

Space Emitter::fixed_space(const Inst* i) const {
    switch (i->op) {
        case Op::GlobalAddr: return global_space(m_.globals[usize(i->imm)]);
        case Op::StrAddr: return Space::Global;
        case Op::Alloca: return Space::Local;
        case Op::Arg:
            if (f_.kernel) {
                const KernelParam& p = f_.kernel->params[usize(i->imm)];
                if (p.by_ref) return param_read_in_place_[usize(i->imm)] ? Space::Param : Space::Local;
                if (p.pointer) return Space::Global;
            }
            return Space::Generic;
        case Op::Load: return global_pointer(i) ? Space::Global : Space::Generic;
        case Op::Call: return from_shared(i) ? Space::Shared : Space::Generic;
        default: return Space::Generic;
    }
}

bool Emitter::global_pointer(const Inst* i) const {
    if (!f_.kernel || i->ty != Ty::I64 || i->mem != Ty::I64) return false;
    i64 from = 0;
    const Inst* a = i->ops[0];
    bool element = false;
    auto strip = [&](const Inst*& b, i64& at) {
        for (; b->op == Op::Add; b = b->ops[0]) {
            const Inst* o = b->ops[1];
            if (o->is_const()) at += o->imm;
            else if ((o->op == Op::Shl && o->ops[1]->is_const(3)) || (o->op == Op::Mul && o->ops[1]->is_const(8)))
                element = true;
            else return false;
        }
        return true;
    };
    if (!strip(a, from)) return false;
    SmallVec<const Inst*, 8> phis;
    SmallVec<Pair<const Inst*, i64>, 8> starts;
    if (a->op == Op::Phi) phis.push_back(a), element = true;
    else starts.push_back({a, from});
    for (usize k = 0; k < phis.size(); ++k)
        for (const Inst* b : phis[k]->ops) {
            i64 at = 0;
            if (!strip(b, at) || at % 8 || phis.size() > 8) return false;
            if (b->op != Op::Phi) starts.push_back({b, at + from});
            else if (find(phis, b) == phis.end()) phis.push_back(b);
        }
    return std::ranges::all_of(starts, [&](const auto& start) {
        const auto [b, at] = start;
        if (b->op != Op::Arg) return false;
        const usize k = usize(b->imm);
        const KernelParam& p = f_.kernel->params[k];
        auto pointer = [&](i64 x) { return x >= 0 && contains(p.pointers, u32(x)); };
        return p.by_ref && param_read_in_place_[k] && pointer(at)
            && (!element || pointer(at + 8) || pointer(at - 8));
    });
}

bool Emitter::stores_near_addresses() const {
    Vec<u8> near(space_.size(), 0);
    auto is_near = [&](const Inst* v) { return !is_literal(v) && near[id(v)]; };
    for (bool change = true; change;) {
        change = false;
        for (const Block* b : order_)
            for (const Inst* i : b->insts) {
                if (near[id(i)] || i->op == Op::Load || is_compare(i->op) || (i->ty != Ty::I64 && i->ty != Ty::I32))
                    continue;
                const bool from_text = i->op == Op::Call && i->ty == Ty::I64;
                if (from_text || fixed_space(i) > Space::Const || fixed_space(i) == Space::Shared
                    || any_of(i->ops, is_near))
                    near[id(i)] = 1, change = true;
            }
    }
    for (const Block* b : order_)
        for (const Inst* i : b->insts) {
            if (i->op == Op::Store && is_near(i->ops[1])) return true;
            if (i->op == Op::Syscall)
                for (usize k = 0; k < i->ops.size(); ++k)
                    if (k != 1 && is_near(i->ops[k])) return true;
            if (i->op != Op::Call) continue;
            const Function* c = i->callee;
            if (!c || (!c->ptx && c->name != "__ftl_vprintf" && !c->name.contains("assertfail")
                && (c->writes_other || c->written_params)))
                return true;
            if (c->ptx && !(c->attrs & (FnAttr::Const | FnAttr::Pure)) && any_of(i->ops, is_near)) return true;
        }
    return false;
}

bool Emitter::only_high_bits(const Inst* v) {
    if (v->is_const()) return v->imm != i32(v->imm) && !u32(v->imm);
    return v->op == Op::Shl && v->ops[1]->is_const() && v->ops[1]->imm >= 32;
}

bool Emitter::holds_address(const Inst* v) const {
    UnorderedSet<const Inst*> joins;
    return holds_address(v, joins);
}

bool Emitter::holds_address(const Inst* v, UnorderedSet<const Inst*>& joins) const {
    AddressCounts n{};
    count_addresses(v, 1, n, 0, joins);
    return any_of(n, [](int k) { return k != 0; });
}

void Emitter::count_addresses(const Inst* v, int sign, AddressCounts& n, int depth,
    UnorderedSet<const Inst*>& joins) const {
    if (is_literal(v) || v->ty != Ty::I64 || depth > 8) return;
    if (space_[id(v)] > Space::Generic) n[u8(space_[id(v)])] += sign;
    else if (v->op == Op::And && v->ops[1]->is_const() && v->ops[1]->imm < 0)
        count_addresses(v->ops[0], sign, n, depth + 1, joins);
    else if (v->op == Op::Copy) count_addresses(v->ops[0], sign, n, depth + 1, joins);
    else if (v->op == Op::Neg) count_addresses(v->ops[0], -sign, n, depth + 1, joins);
    else if (v->op == Op::Add || v->op == Op::Sub) {
        count_addresses(v->ops[0], sign, n, depth + 1, joins);
        count_addresses(v->ops[1], v->op == Op::Sub ? -sign : sign, n, depth + 1, joins);
    } else if ((v->op == Op::Phi || v->op == Op::Select) && joins.insert(v).second)
        for (usize k = v->op == Op::Select; k < v->ops.size(); ++k)
            if (holds_address(v->ops[k], joins)) return void(n[0] += 1);
}

Space Emitter::sum_space(const Inst* i) const {
    const Inst *a = i->ops[0], *b = i->ops[1];
    const Space x = known_space(a), y = known_space(b);
    if (x == Space::Unknown || y == Space::Unknown) return Space::Unknown;
    if (i->op != Op::Sub && i->ty == Ty::I64 && (i->op == Op::Or || only_high_bits(a) || only_high_bits(b))
        && !widened(a) && !widened(b))
        return Space::Generic;
    const bool first = x > Space::Generic && y == Space::Generic;
    const bool second = i->op != Op::Sub && y > Space::Generic && x == Space::Generic;
    if (!first && !second) return Space::Generic;
    if (i->ty == Ty::I64 && holds_address(first ? b : a)) return Space::Generic;
    return first ? x : y;
}

Space Emitter::joined_space(const Inst* i) const {
    Space s = Space::Unknown;
    bool null = false;
    bool number = i->ty == Ty::I32;
    for (usize k = i->op == Op::Select; k < i->ops.size(); ++k) {
        if (i->ops[k]->is_const(0)) { null = true; continue; }
        const Space x = known_space(i->ops[k]);
        s = s == Space::Unknown ? x : x == Space::Unknown || x == s ? s : Space::Generic;
        number |= widened(i->ops[k]);
    }
    return null && !number && s != Space::Unknown && s != Space::Global ? Space::Generic : s;
}

static bool loads_pointer(const Inst* i) {
    return i->op == Op::Load && i->pointer && i->ty == Ty::I64 && i->mem == Ty::I64;
}

Space Emitter::space_of(const Inst* i, bool far_pointers) const {
    const bool sum = i->op == Op::Add || i->op == Op::Or || i->op == Op::Sub;
    const bool join = i->op == Op::Phi || i->op == Op::Select;
    const bool low_half = i->op == Op::Copy && i->ty == Ty::I32 && i->ops[0]->ty == Ty::I64;
    if (i->ty != Ty::I64 && !low_half && !(i->ty == Ty::I32 && (sum || join))) return Space::Generic;
    if (sum) return sum_space(i);
    if (join) return joined_space(i);
    if (i->op == Op::Copy || (i->op == Op::ZExt && i->ops[0]->ty == Ty::I32)) return known_space(i->ops[0]);
    if (!f_.kernel || !loads_pointer(i)) return fixed_space(i);
    const Space from = known_space(i->ops[0]);
    if (from == Space::Unknown) return Space::Unknown;
    const bool to_global = from == Space::Param || from == Space::Const || (far_pointers && from == Space::Global);
    return to_global ? Space::Global : fixed_space(i);
}

void Emitter::infer_spaces() {
    const bool far_pointers = f_.kernel
        && any_of(order_, [](const Block* b) { return any_of(b->insts, loads_pointer); }) && !stores_near_addresses();
    for (bool change = true; change;) {
        change = false;
        for (Block* b : order_)
            for (Inst* i : b->insts) {
                const Space s = space_of(i, far_pointers);
                Space& known = space_[id(i)];
                if (s != known && s != Space::Unknown && known != Space::Generic) known = s, change = true;
                if (s > Space::Generic && i->ty == Ty::I64 && !widened_[id(i)] && widens(i))
                    widened_[id(i)] = 1, change = true;
            }
        if (change) continue;
        for (const Block* b : order_)
            for (const Inst* i : b->insts)
                if ((i->op == Op::Phi || i->op == Op::Select) && space_[id(i)] == Space::Unknown)
                    space_[id(i)] = Space::Generic, change = true;
    }
    for (Space& s : space_)
        if (s == Space::Unknown) s = Space::Generic;
}

bool Emitter::widens(const Inst* i) const {
    if (i->op == Op::ZExt) return true;
    if (i->op != Op::Add && i->op != Op::Sub && i->op != Op::Or && i->op != Op::Copy && i->op != Op::Phi
        && i->op != Op::Select)
        return false;
    return any_of(i->ops, [&](const Inst* o) { return widened(o); });
}

const Inst* Emitter::without_offset(const Inst* a, i64& offset) const {
    constexpr i64 limit = 1 << 30;
    while (a->op == Op::Add && a->ty == Ty::I64 && a->ops[1]->is_const() && !shared(a)
        && std::abs(offset + a->ops[1]->imm) < limit)
        offset += a->ops[1]->imm, a = a->ops[0];
    return a;
}

const Inst* Emitter::address_base(const Inst* a) const {
    i64 off = 0;
    const Inst* b = without_offset(a, off);
    if (is_literal(b)) return nullptr;
    if (space_[id(a)] != space_[id(b)]) return a;
    Space s = space_[id(b)];
    bool symbol = b->op == Op::GlobalAddr || b->op == Op::Alloca
        || (b->op == Op::Arg && (s == Space::Param || s == Space::Local));
    return symbol ? nullptr : short_base(b);
}

const Inst* Emitter::short_base(const Inst* b) const {
    const Space s = space_[id(b)];
    const bool widened = b->op == Op::ZExt && b->ty == Ty::I64 && b->ops[0]->ty == Ty::I32 && !is_literal(b->ops[0]);
    return widened && (s == Space::Shared || s == Space::Local) && !shared(b) ? b->ops[0] : b;
}

Emitter::Address Emitter::address(const Inst* a, i64 extra, bool written) {
    i64 off = extra;
    const Inst* b = without_offset(a, off);
    if (is_literal(b)) return {Space::Generic, "[" + as_register(b) + plus_offset(off) + "]"};
    Space s = space_[id(b)];
    if (space_[id(a)] != s) b = a, s = space_[id(a)], off = extra;
    if (b->op == Op::GlobalAddr) return {s, "[" + names_.globals[usize(b->imm)] + plus_offset(off) + "]"};
    if (b->op == Op::Alloca) return {s, "[__local_depot" + plus_offset(off + stack_offset_[id(b)]) + "]"};
    if (written && s == Space::Param) {
        need_version(77);
        String r = fresh(Ty::I64), from = b->op == Op::Arg ? param(usize(b->imm)) : raw(short_base(b));
        line("mov.b64 " + r + ", " + from);
        line("cvta.param.u64 " + r + ", " + r);
        return {Space::Generic, "[" + r + plus_offset(off) + "]"};
    }
    if (b->op == Op::Arg && s == Space::Param) return {s, "[" + param(usize(b->imm)) + plus_offset(off) + "]"};
    if (b->op == Op::Arg && s == Space::Local)
        return {s, "[__local_depot" + plus_offset(off + param_stack_offset_[usize(b->imm)]) + "]"};
    return {s, "[" + raw(short_base(b)) + plus_offset(off) + "]"};
}

String Emitter::plus_offset(i64 off) {
    return off ? "+" + std::to_string(off) : "";
}

const char* Emitter::volatile_suffix(Space s) {
    return s == Space::Generic || s == Space::Global || s == Space::Shared ? ".volatile" : "";
}

const char* Emitter::streaming_suffix(const Inst* i, Space s) {
    return i->streamed && (s == Space::Global || s == Space::Generic) ? ".cs" : "";
}

const char* Emitter::constant_suffix(const Inst* i, Space s) {
    if (s != Space::Global) return "";
    auto variable = [](const Inst* v) { return v->op == Op::GlobalAddr || v->op == Op::StrAddr; };
    const Inst* base = i->ops[0];
    for (int k = 0; k < 8 && base->op == Op::Add; ++k) base = base->ops[variable(base->ops[1])];
    if (variable(base) && (base->op == Op::StrAddr || m_.globals[usize(base->imm)].readonly)) return ".nc";
    if (f_.restrict_params.empty() || !f_.kernel) return "";
    if (any_of(f_.kernel->params, &KernelParam::by_call)) {
        const Inst* pointer = i->ops[0];
        for (int k = 0; k < 8 && pointer->op == Op::Add; ++k) pointer = pointer->ops[0];
        if (pointer->op != Op::Arg || f_.kernel->params[usize(pointer->imm)].by_call) return "";
    }
    if (!alias_) alias_.emplace(m_, f_);
    return alias_->frozen(alias_->class_of(i->ops[0])) ? ".nc" : "";
}

String Emitter::load_suffixes(const Inst* i, Space s) {
    return space_suffix(s) + String(streaming_suffix(i, s)) + constant_suffix(i, s);
}

const char* Emitter::memory_type(Ty m, bool sign) {
    switch (m) {
        case Ty::I8: return sign ? "s8" : "u8";
        case Ty::I16: return sign ? "s16" : "u16";
        case Ty::I32: return sign ? "s32" : "u32";
        case Ty::I64: return "u64";
        case Ty::F32: return "f32";
        case Ty::F64: return "f64";
        default: return nullptr;
    }
}

}
