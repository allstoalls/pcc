// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

Expr* Parser::neon_part(Var* v, i64 at, SrcLoc loc) {
    Expr* a = addr_of(var_ref(v, loc));
    if (!at) return a;
    return cast(bin(ExprKind::Add, long_type, cast(a, long_type), int_lit(at, long_type, loc)), ptr(void_type));
}

Expr* Parser::neon_shuffle(Var* x, Var* y, const Vec<i64>& idx, i64 lane_bytes, SrcLoc loc) {
    using namespace IR;
    if (x->ty->size != 16 || !is_vec(x->ty) || !runtime_func("__builtin_ftl_vop")) return nullptr;
    int at[16];
    bool two = false, one = false;
    for (i64 k = 0; k < 16; ++k) {
        i64 i = idx[usize(k / lane_bytes)];
        at[k] = i < 0 ? -1 : int(i * lane_bytes + k % lane_bytes);
        two |= at[k] >= 16, one |= at[k] >= 0 && at[k] < 16;
    }
    Expr* seq = nullptr;
    Var* out = new_temp(x->ty, loc);
    auto op = [&](i64 enc, Var* d, Var* a, Var* b) {
        seq = comma(seq, rt_call("__builtin_ftl_vop", {int_lit(enc, long_type, loc), neon_part(d, 0, loc),
                                                       neon_part(a, 0, loc), neon_part(b, 0, loc)}, loc));
    };
    if (two && !one) {
        for (int& i : at) i = i < 0 ? i : i - 16;
        std::swap(x, y), two = false;
    }
    auto matches = [&](auto want) {
        for (int k = 0; k < 16; ++k)
            if (int w = want(k); at[k] >= 0 && at[k] != (two ? w : w & 15)) return false;
        return true;
    };
    auto found = [&](i64 enc, bool swapped = false) {
        op(enc, out, swapped ? y : x, two && !swapped ? y : x);
        return comma(seq, var_ref(out, loc));
    };
    for (int lane = 3; lane >= 0; --lane) {
        int w = 1 << lane, n = 16 >> lane;
        for (u32 opc : {1u, 2u, 3u, 5u, 6u, 7u}) {
            int hi = opc > 4, kind = int(opc & 3);
            auto pick = [&](int l) {
                if (kind == 1) return 2 * l + hi;
                if (kind == 2) return (l & ~1) + hi + (l & 1 ? n : 0);
                return l / 2 + (hi ? n / 2 : 0) + (l & 1 ? n : 0);
            };
            if (matches([&](int k) { return pick(k / w) * w + k % w; })) return found(neon_vop_permute(lane, opc));
        }
        if (two) continue;
        for (int l = 0; l < n; ++l)
            if (matches([&](int k) { return l * w + k % w; })) return found(neon_vop_dup_lane(lane, l) | vop_unary);
        for (int to : {8, 4})
            if (w < to && matches([&](int k) { return (k & -to) + (to - w - (k & (to - 1) & -w)) + k % w; }))
                return found(neon_vop_reverse(lane, to == 8) | vop_unary);
    }
    for (int n = 1; n < (two ? 32 : 16); ++n) {
        if (two && n == 16) continue;
        if (matches([&](int k) { return (k + n) & 31; })) {
            bool wrap = n > 16;
            op(0x0F | 2 << vop_map_shift | vop_has_imm | i64{n & 15} << vop_imm_shift, out, wrap ? x : two ? y : x, wrap ? y : x);
            return comma(seq, var_ref(out, loc));
        }
    }
    auto table = [&](int base) {
        Var* g = new_global("__ftl_vperm" + std::to_string(global_serial_++), x->ty);
        for (int k = 0; k < 16; ++k) g->data()[usize(k)] = u8(at[k] >= base && at[k] < base + 16 ? at[k] - base : at[k] < 0 && !base ? 0 : 0x80);
        g->has_init = g->is_const = true;
        return g;
    };
    constexpr i64 look_up = 1 << vop_map_shift;
    op(look_up, out, x, table(0));
    if (two) {
        Var* hi = new_temp(x->ty, loc);
        op(look_up, hi, y, table(16));
        op(0xEB, out, out, hi);
    }
    return comma(seq, var_ref(out, loc));
}

Expr* Parser::neon_convert(Var* x, Var* out, Type* from, Type* to, SrcLoc loc) {
    using namespace IR;
    i64 s = x->ty->size, r = out->ty->size, fs = from->size, ts = to->size;
    bool ffp = from->is_float(), tfp = to->is_float(), uns = from->is_unsigned();
    if (!is_vec(x->ty) || !is_vec(out->ty) || s % 16 || r % 16 || !runtime_func("__builtin_ftl_vop")) return nullptr;
    int li = std::countr_zero(u64(fs));
    Expr* seq = nullptr;
    auto op = [&](i64 enc, Expr* d, Expr* a, Expr* b) {
        seq = comma(seq, rt_call("__builtin_ftl_vop", {int_lit(enc, long_type, loc), d, a, b}, loc));
    };
    if (fs == ts) {
        i64 enc = !ffp && !tfp                             ? 0xEB
            : !ffp && tfp && fs == 4                       ? neon_vop_misc(uns, 2, 7) | vop_unary
            : !ffp && tfp && fs == 8                       ? neon_vop_misc(uns, 3, 7) | vop_unary
            : ffp && !tfp && fs == 4 && !to->is_unsigned() ? 0x5B | 2 << vop_prefix_shift | vop_unary
                                                           : -1;
        if (enc < 0) return nullptr;
        for (i64 k = 0; k < s; k += 16) op(enc, neon_part(out, k, loc), neon_part(x, k, loc), neon_part(x, k, loc));
        return seq;
    }
    if (ffp || tfp) return nullptr;
    if (ts == 2 * fs) {
        static constexpr int form[] = {0, 3, 5};
        for (i64 k = 0; k < s; k += 16) {
            op(x86_vop_pmovx_xmm(!uns, form[li]), neon_part(out, 2 * k, loc), neon_part(x, k, loc), neon_part(x, k, loc));
            op(neon_vop_extend_high(uns, li) | vop_unary, neon_part(out, 2 * k + 16, loc), neon_part(x, k, loc), neon_part(x, k, loc));
        }
        return seq;
    }
    if (fs != 2 * ts) return nullptr;
    for (i64 k = 0; k < s; k += 32) op(neon_vop_even_lanes(li - 1), neon_part(out, k / 2, loc), neon_part(x, k, loc), neon_part(x, k + 16, loc));
    return seq;
}

Expr* Parser::vec_neon(ExprKind op, Type* vt, Type* rt, Var* a, Var* b, Expr*& seq, SrcLoc loc) {
    using namespace IR;
    Type* e = nullptr;
    i64 vn = 0;
    vec_shape(vt, e, vn);
    if (vt->size % 16 || vt->size > 64 || (e->is_float() && e->size != 4 && e->size != 8) || !runtime_func("__builtin_ftl_vop"))
        return nullptr;
    bool fp = e->is_float(), uns = e->is_unsigned();
    int lane = std::countr_zero(u64(e->size));
    static constexpr u8 add[] = {0xFC, 0xFD, 0xFE, 0xD4}, sub[] = {0xF8, 0xF9, 0xFA, 0xFB};
    constexpr u32 f_arith = 26, f_mul = 27, f_div = 31, f_compare = 28;
    int wide = lane == 3;
    bool swap = op == ExprKind::Lt || op == ExprKind::Le;
    i64 enc = -1;
    switch (op) {
        case ExprKind::Add: enc = fp ? neon_vop(false, wide, f_arith) : add[lane]; break;
        case ExprKind::Sub: enc = fp ? neon_vop(false, 2 + wide, f_arith) : sub[lane]; break;
        case ExprKind::Mul:
            enc = fp ? neon_vop(true, wide, f_mul) : lane == 3 ? -1 : lane == 0 ? neon_vop(false, 0, 19) : x86_vop_pmull(lane == 1, false);
            break;
        case ExprKind::Div: enc = fp ? neon_vop(true, wide, f_div) : -1; break;
        case ExprKind::BitAnd: enc = fp ? -1 : 0xDB; break;
        case ExprKind::BitOr: enc = fp ? -1 : 0xEB; break;
        case ExprKind::BitXor: enc = fp ? -1 : 0xEF; break;
        case ExprKind::Shl:
        case ExprKind::Shr: enc = fp ? -1 : neon_vop_shift(op == ExprKind::Shl, uns, lane); break;
        case ExprKind::Eq:
        case ExprKind::Ne: enc = fp ? neon_vop(false, wide, f_compare) : neon_vop(true, lane, neon_eq); break;
        case ExprKind::Lt:
        case ExprKind::Gt: enc = fp ? neon_vop(true, 2 + wide, f_compare) : neon_vop(uns, lane, neon_gt); break;
        case ExprKind::Le:
        case ExprKind::Ge: enc = fp ? neon_vop(true, wide, f_compare) : neon_vop(uns, lane, neon_ge); break;
        default: break;
    }
    if (enc < 0) return nullptr;
    auto call = [&](const char* fn, InitList<Expr*> args) { seq = comma(seq, rt_call(fn, args, loc)); };
    auto splat = [&](Expr* x) {
        Var* v = new_temp(vt, loc);
        x = cast(x, e->size == 8 ? long_type : uint_type);
        if (e->size < 4)
            x = bin(ExprKind::Mul, uint_type, bin(ExprKind::BitAnd, uint_type, x, int_lit(e->size == 1 ? 0xFF : 0xFFFF, uint_type, loc)),
                    int_lit(e->size == 1 ? 0x01010101u : 0x00010001u, uint_type, loc));
        Var* once = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(once, loc), cast(x, long_type)));
        for (i64 k = 0; k < vt->size; k += 16)
            call("__builtin_ftl_vsplat", {int_lit(e->size == 8 ? 8 : 4, long_type, loc), neon_part(v, k, loc), var_ref(once, loc)});
        return v;
    };
    auto spread = [&](Var* v) {
        if (is_vec(v->ty)) return v;
        if (!fp) return splat(var_ref(v, loc));
        Var* d = new_temp(vt, loc);
        for (i64 k = 0; k < vt->size; k += 16)
            call("__builtin_ftl_vsplatf", {int_lit(e->size, long_type, loc), neon_part(d, k, loc), cast(var_ref(v, loc), double_type)});
        return d;
    };
    a = spread(a), b = spread(b);
    if (swap) std::swap(a, b);
    Var* out = new_temp(rt, loc);
    Var* ones = op == ExprKind::Ne ? new_temp(gnu_vector(long_type, 16, loc), loc) : nullptr;
    if (ones) call("__builtin_ftl_vsplat", {int_lit(8, long_type, loc), neon_part(ones, 0, loc), int_lit(-1, long_type, loc)});
    for (i64 k = 0; k < vt->size; k += 16) {
        call("__builtin_ftl_vop", {int_lit(enc, long_type, loc), neon_part(out, k, loc), neon_part(a, k, loc), neon_part(b, k, loc)});
        if (ones) call("__builtin_ftl_vop", {int_lit(0xEF, long_type, loc), neon_part(out, k, loc), neon_part(out, k, loc), neon_part(ones, 0, loc)});
    }
    return comma(seq, var_ref(out, loc));
}
