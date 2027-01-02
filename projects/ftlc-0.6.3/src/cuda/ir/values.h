// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
namespace Ftl::IR {

constexpr i64 device_split_max = 2048;

void propagate_on_device(Function& f, bool wide_constants);
bool peel_first_rounds(Function& f);
void find_only_read_params(Module& m);
Vec<u8> read_only_params(const Function& f);
bool read_params_not_copies(Function& f);

inline Vec<Inst*> listed_insts_of(const Function& f) {
    Vec<Inst*> all;
    for (Inst* i : insts_of(f)) all.push_back(i);
    return all;
}

inline bool is_count(const Inst* v) {
    return v->is_const() || v->op == Op::SExt || v->op == Op::ZExt || v->op == Op::Mul || v->op == Op::Shl;
}

inline bool eval_at(const Inst* v, const Inst* iv, i64 at, i64& out, int depth = 0) {
    if (v == iv) return out = at, true;
    if (v->is_const()) return out = v->imm, true;
    i64 x = 0, y = 0;
    if (depth > 8 || v->ops.empty() || v->ops.size() > 2 || !eval_at(v->ops[0], iv, at, x, depth + 1)) return false;
    if (v->ops.size() == 1) {
        if (v->op != Op::SExt && v->op != Op::ZExt && v->op != Op::Trunc && v->op != Op::Neg && v->op != Op::Not)
            return false;
        return out = wrap_to(v->ty, fold_int_unary(v->op, x)), true;
    }
    if (!eval_at(v->ops[1], iv, at, y, depth + 1) || !fold_int_binary(v->op, x, y, v->ops[0]->ty == Ty::I64, out))
        return false;
    return out = wrap_to(v->ty, out), true;
}

inline i64 device_width(const Inst* p, i64 off, i64 w) {
    if (!Cuda::device()) return w;
    auto [base, at] = base_offset(p);
    if (base->op != Op::Alloca || base->imm < 8) return 1;
    while ((at + off) % w) w >>= 1;
    return w;
}

inline bool splits_on_device(const Inst* p, i64 len) {
    if (!Cuda::device() || len > device_split_max) return false;
    const Inst* base = base_offset(p).base;
    return base->op == Op::Alloca && base->imm <= device_split_max;
}

inline bool narrow_extension(Op op) {
    return Cuda::device() && (op == Op::ZExt8 || op == Op::SExt8 || op == Op::ZExt16 || op == Op::SExt16);
}
inline i64 narrow_extended(Op op, i64 x) {
    return op == Op::ZExt8 ? static_cast<u8>(x) : op == Op::SExt8 ? static_cast<i8>(x)
        : op == Op::ZExt16                                        ? static_cast<u16>(x)
                                                                  : static_cast<i16>(x);
}

inline bool in_an_object(const Inst* v, int depth = 0) {
    switch (v->op) {
        case Op::Alloca: case Op::GlobalAddr: return true;
        case Op::Sub: return depth < 8 && in_an_object(v->ops[0], depth + 1);
        case Op::Add: case Op::Copy: case Op::Phi: case Op::Select:
            return depth < 8
                && std::ranges::any_of(v->ops, [&](const Inst* o) { return in_an_object(o, depth + 1); });
        default: return false;
    }
}

inline bool mixes_spaces(const Inst* base, const Inst* d) {
    if (!Cuda::device() || d->ty != Ty::I64 || d->op != Op::Sub) return false;
    const Inst* q = d->ops[1];
    return in_an_object(q) || (!is_count(q) && in_an_object(base));
}

inline bool exact_sum(const Inst* v, const Vec<Inst*>& inner) {
    return v->op == Op::Add && v->ty == Ty::I32 && (v->nsw || v->whole)
        && std::ranges::all_of(inner, [](const Inst* n) { return n->nsw || n->whole || n->step; });
}

inline u64 ptx_umax(StringView text, u64 all) {
    if (text.starts_with("ptx:{ .reg ") && text.find_first_of(":/", 4) == StringView::npos && !text.contains("%{")) {
        if (text.ends_with("; selp.b32 %0, 1, 0, p; }") || text.ends_with("; selp.b32 %0, 1, 0, q; }")) return 1;
        if (text.ends_with("; cvt.u32.u16 %0, a; }") || text.ends_with("; mov.b32 %0, {a, 0}; }")
            || text.ends_with("; mov.b32 %0, {h, 0}; }") || text.ends_with("; mov.b32 %0, {r, 0}; }")) return 0xFFFF;
    }
    const auto take = [&](StringView word) {
        if (!text.starts_with(word)) return false;
        text.remove_prefix(word.size());
        text.remove_prefix(min(text.size(), text.find_first_not_of(" \t\r\n")));
        return true;
    };
    if (!take("ptx:") || !(take("mov.u32") || take("mov.b32") || take("cvt.u32.u32"))
        || !(take("%0") || take("%{0}")) || !take(",")) return all;
    const StringView name = text.substr(0, text.find('.'));
    text.remove_prefix(name.size());
    const bool x_axis = take(".x");
    if ((!x_axis && !take(".y") && !take(".z")) || !take(";") || !text.empty()) return all;
    if (name == "%tid") return 1023;
    if (name == "%ntid") return 1024;
    if (name == "%ctaid") return x_axis ? 0x7FFFFFFF : 0xFFFF;
    if (name == "%nctaid") return x_axis ? 0x7FFFFFFF : 0x10000;
    return all;
}

}
