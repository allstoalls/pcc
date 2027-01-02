// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

Type* Parser::sf_type(u32 sym) {
    if (sym == S___ftl_ld && !ld_used_ && !in_runtime()) ld_used_ = true;
    if (sym != S___ftl_ld && !sf_used_ && !in_runtime()) sf_used_ = true;
    static const char* const tags[] = {"__ftl_ld", "__ftl_f128", "__ftl_f16", "__ftl_bf16"};
    Type*& t = sf_types_[sym - S___ftl_ld];
    if (t) return t;
    auto it = tags_.find(interner().intern(tags[sym - S___ftl_ld]));
    if (it == tags_.end()) fatal(peek().loc(), "internal: floating runtime type missing");
    return t = it->second;
}

Type* Parser::floatn_type(u32 sym) {
    switch (sym) {
        case S__Float32: return float32_type;
        case S__Float64: return float64_type;
        case S__Float32x: return float32x_type;
        case S__Float64x: return x87_ld() ? ld_type() : ldouble_type;
        case S__Float128: case S___float128: return sf_type(S___ftl_f128);
        case S__Float16: return sf_type(S___ftl_f16);
        case S___bf16: return sf_type(S___ftl_bf16);
        default: return nullptr;
    }
}

Expr* Parser::sf_call(const Type* t, StringView op, Vec<Expr*> args, SrcLoc loc) {
    return rt128(String(sf_prefix(t)) + String(op), std::move(args), loc);
}

void Parser::empty_if(Stmt* s) {
    s->expr = int_lit(0, int_type, s->loc);
    s->body = mk_stmt(StmtKind::Empty, s->loc);
}

void Parser::finish_gates() {
    for (;;) {
        bool more = false;
        for (usize i = 0; i < wr_gated_.size();)
            if (wr_open(wr_gated_[i].v)) {
                lazy_queue_.push_back(wr_gated_[i].f), wr_gated_[i].f->gated = false;
                wr_gated_[i] = wr_gated_.back();
                wr_gated_.pop_back();
                more = true;
            } else ++i;
        auto it = runtime_.find("__ftl_thread_create");
        bool threads = it != runtime_.end() && it->second->body;
        if (threads && !thr_gated_.empty()) {
            for (Func* f : thr_gated_) lazy_queue_.push_back(f), f->gated = false;
            thr_gated_.clear();
            more = true;
        }
        if (ld_used_ && !ld_gated_.empty()) {
            for (Func* f : ld_gated_) lazy_queue_.push_back(f), f->gated = false;
            ld_gated_.clear();
            more = true;
        }
        if (!more) {
            for (WrIf& w : wr_ifs_)
                if (!wr_open(w.v)) empty_if(w.s);
            if (!threads)
                for (Stmt* s : thr_used_ifs_) empty_if(s);
            for (Expr* e : thr_printfs_) *e = threads ? *e->b : *e->c;
            thr_printfs_.clear();
            thr_known_ = threads;
            if (!ld_used_)
                for (Stmt* s : ld_used_ifs_) empty_if(s);
            return;
        }
        drain_lazy();
    }
}

Expr* Parser::sf_const(Type* t, SfBits b, SrcLoc loc) {
    t = Types::unqual(t);
    Vec<Expr*> words{int_lit(i64(b.lo), ulong_type, loc)};
    if (t->sd->fields.size() == 2) words.push_back(int_lit(i64(b.hi), ulong_type, loc));
    if (fn_) {
        Override as_call(rt_folding_, true);
        return sf_call(t, "bits", std::move(words), loc);
    }
    Expr* l = mk(ExprKind::InitList, t, loc);
    l->args() = std::move(words);
    return l;
}

Expr* Parser::inf_nan_const(StringView name, Type* t, const Vec<Expr*>& args, SrcLoc loc) {
    bool nan = name.starts_with("nan");
    u64 p = 0;
    if (nan && !args.empty()) {
        Expr* a = args[0];
        while (a->kind == ExprKind::Cast) a = a->a;
        if (a->kind == ExprKind::Str) {
            StringView digits = lx_.strings[a->ival];
            usize i = 0;
            u64 base = 10;
            if (digits.size() >= 2 && digits[0] == '0' && (digits[1] | 32) == 'x') base = 16, i = 2;
            else if (!digits.empty() && digits[0] == '0') base = 8;
            for (; i < digits.size(); ++i) {
                char c = digits[i];
                u64 d = c >= '0' && c <= '9' ? u64(c - '0') : (c | 32) >= 'a' && (c | 32) <= 'f' ? u64((c | 32) - 'a' + 10) : 99;
                if (d >= base) break;
                p = p * base + d;
            }
        }
    }
    if (nan) return nan_const(t, name == "nans", p, loc);
    Expr* f = mk(ExprKind::Float, double_type, loc);
    f->fval = __builtin_huge_val();
    return cast(f, t);
}

Expr* Parser::nan_const(Type* t, bool signaling, u64 payload, SrcLoc loc) {
    int p = is_sf(t) ? sf_format(t).p : t->kind == TypeKind::Float ? 24 : 53, quiet = p - 2;
    u64 low = quiet < 64 ? payload & ((u64{1} << quiet) - 1) : payload, high = 0;
    int set = !signaling ? quiet : low ? -1 : quiet - 1;
    if (set >= 0) (set < 64 ? low : high) |= u64{1} << (set & 63);
    if (is_ld(t)) return sf_const(t, {low | u64{1} << 63, 0x7FFF}, loc);
    if (is_sf(t)) {
        SfBits b = sf_inf(sf_format(t));
        return sf_const(t, {b.lo | low, b.hi | high}, loc);
    }
    u64 bits = u64{0x7FF} << 52 | low << (53 - p);
    Expr* f = mk(ExprKind::Float, t, loc);
    std::memcpy(&f->fval, &bits, 8);
    return f;
}

bool Parser::sf_const_bits(Expr* e, SfBits* b) {
    if (!is_sf(e->ty)) return false;
    usize n = e->ty->sd->fields.size();
    if (e->kind == ExprKind::Comma && e->b->kind == ExprKind::Var) e = e->a;
    if (Var* v = e->kind == ExprKind::Var ? e->var : nullptr; v && (v->const_agg || (v->is_const && v->has_init && !v->ty->vol))
        && !cxx() && is_sf(v->ty) && v->cdata().size() >= v->ty->size) {
        *b = {};
        std::memcpy(b, v->cdata().data(), is_ld(v->ty) ? 10 : v->ty->size);
        return true;
    }
    bool call = e->kind == ExprKind::Call && e->fn && e->fn->runtime && !e->fn->cls
        && interner().name(e->fn->name).ends_with("_bits");
    if (!(call || e->kind == ExprKind::InitList) || e->args().size() < n) return false;
    usize at = e->args().size() - n;
    for (usize i = at; i < at + n; ++i)
        if (e->args()[i]->kind != ExprKind::Int) return false;
    b->lo = u64(e->args()[at]->ival);
    b->hi = n == 2 ? u64(e->args()[at + 1]->ival) : 0;
    return true;
}

Expr* Parser::rt_fold(Func* f, Vec<Expr*> args, SrcLoc loc) {
    SfBits b;
    for (Expr*& a : args)
        if (sf_const_bits(a, &b)) {
            Override list(fn_, nullptr);
            a = sf_const(a->ty, b, loc);
        } else if (a->ty->is_arith() && a->kind != ExprKind::Int && a->kind != ExprKind::Float) {
            ConstVal c = const_value(a);
            Expr* r = c.kind == ConstVal::Int ? int_lit(c.i, a->ty, loc) : c.kind == ConstVal::Float ? mk(ExprKind::Float, a->ty, loc) : a;
            if (c.kind == ConstVal::Float) r->fval = c.f;
            a = r;
        }
    auto constant = [&](auto& self, const Expr* a) -> bool {
        return a->kind == ExprKind::Int || a->kind == ExprKind::Float || a->kind == ExprKind::Str
            || sf_const_bits(const_cast<Expr*>(a), &b)
            || (a->kind == ExprKind::InitList && is_rt_scalar(a->ty)
                && std::ranges::all_of(a->args(), [&](const Expr* x) { return self(self, x); }));
    };
    for (Expr* a : args)
        if (!constant(constant, a)) return nullptr;
    StringView n = interner().name(f->name);
    if (!tgmath_generic(n)) n.remove_suffix(1);
    Type* res = f->ty->base;
    if (res == double_type && any_of(args, [](Expr* a) { return is_ld(a->ty); })) res = ld_type();
    if (Func* g = tgmath_generic(n) && (res->is_float() || is_ld(res)) && n != "fma" && n != "fdim" && !n.starts_with("next")
            ? runtime_func("__ftl_f128_" + String(n)) : nullptr) {
        Vec<Expr*> wide = args;
        for (Expr*& a : wide)
            if (a->ty->is_float() || is_sf(a->ty)) a = to_sf(a, sf_type(S___ftl_f128));
        Expr* r = rt_fold(g, wide, loc);
        return r ? cast(r, res) : r;
    }
    Func scratch;
    scratch.name = 0, scratch.ty = nullptr;
    Vec<u8> img;
    ConstVal v;
    Type* t;
    {
        Override folding(rt_folding_, true), c23(c_constexpr_, true), si(static_init_, false),
            cx(c_constexpr_init_, false), any(ce_strict_, false);
        Override fn(fn_, fn_ ? fn_ : &scratch);
        Expr* c = call_func(f, args, loc);
        t = Types::unqual(c->ty);
        if (is_rt_scalar(t)) const_eval_data(c, t, img);
        else if (t->is_arith()) v = const_value(c);
    }
    if (!img.empty() && is_cplx(t)) {
        Type* part = cplx_part(t);
        if (part == double_type || part == float_type) {
            f64 p[2];
            if (part == double_type) std::memcpy(p, img.data(), 16);
            else { f32 q[2]; std::memcpy(q, img.data(), 8); p[0] = q[0], p[1] = q[1]; }
            return cplx_lit(p[0], p[1], t, loc);
        }
        if (!is_sf(part)) return nullptr;
        Expr* l = mk(ExprKind::InitList, t, loc);
        for (u32 i = 0; i < 2; ++i) {
            b = {};
            std::memcpy(&b, img.data() + i * part->size, part->size);
            l->args().push_back(sf_const(part, b, loc));
        }
        return l;
    }
    if (!img.empty()) {
        b = {};
        std::memcpy(&b, img.data(), is_ld(t) ? 10 : img.size());
        Vec<u64> limbs{b.lo, b.hi};
        return is_sf(t) ? sf_const(t, b, loc) : limb_list(limbs, t, loc);
    }
    if (v.kind == ConstVal::Int) return int_lit(v.i, t, loc);
    if (v.kind != ConstVal::Float) return nullptr;
    Expr* r = mk(ExprKind::Float, t, loc);
    r->fval = v.f;
    return r;
}

Expr* Parser::to_sf(Expr* e, Type* t) {
    t = Types::unqual(t);
    if (e->kind == ExprKind::InitList && !is_sf(e->ty) && cxx() && e->args().size() <= 1) {
        if (e->args().empty()) return sf_const(t, {}, e->loc);
        brace_narrowing(e->args()[0], t);
        return to_sf(e->args()[0], t);
    }
    e = rvalue(e);
    if (same_sf(e->ty, t)) return e;
    if (is_cplx(e->ty)) return to_sf(cplx_part(e, 0), t);
    if (e->ty->is_enum) check_scoped_from(e, t);
    SrcLoc loc = e->loc;
    auto from_f64 = [&](f64 v) { return sf_const(t, sf_from_double(v, sf_format(t)), loc); };
    if (e->kind == ExprKind::Float) return from_f64(e->fval);
    if (fold_wide() && e->ty->kind == TypeKind::Double) {
        if (ConstVal c = const_value(e); c.kind == ConstVal::Float) return from_f64(c.f);
    }
    if (e->ty->is_float()) return sf_call(t, "from_f64", {cast(e, double_type)}, loc);
    if (ConstVal c; (e->ty->is_integer() || e->ty->kind == TypeKind::Bool)
        && (e->kind == ExprKind::Int || fold_wide()) && (c = const_value(e, ConstVal::Ice)).kind == ConstVal::Int) {
        bool neg = !e->ty->is_unsigned() && c.i < 0;
        return sf_const(t, sf_round(neg, neg ? 0 - u64(c.i) : u64(c.i), 0, -64, false,
                                    sf_format(t)), loc);
    }
    if (e->ty->is_integer() || e->ty->kind == TypeKind::Bool) {
        bool u64s = e->ty->is_unsigned() && e->ty->size == 8;
        return sf_call(t, u64s ? "from_u64" : "from_i64", {cast(e, u64s ? ulong_type : long_type)}, loc);
    }
    if (Vec<u64> l; is_i128(e->ty) && fold_wide() && bigint_const_limbs(e, e->ty, &l)) {
        bool neg = magnitude128(e->ty, l);
        return sf_const(t, sf_round(neg, l[1], l[0], 0, false, sf_format(t)), loc);
    }
    if (is_i128(e->ty)) {
        static const char* const fns[] = {"__ftl_u128_to_ld", "__ftl_u128_to_f128", "__ftl_u128_to_f16", "__ftl_u128_to_bf16"};
        return rt128(fns[sf_index(t)],
                     {reinterpret128(e, int128_type(true)), int_lit(!i128_unsigned(e->ty), int_type)}, loc);
    }
    if (is_sf(e->ty)) {
        if (e->ty->size == 2) return to_sf(from_sf(e, double_type), t);
        Type* q = sf_type(S___ftl_f128);
        if (is_ld(e->ty)) e = sf_call(q, "from_ld", {e}, loc);
        static const char* const fns[] = {"to_ld", nullptr, "to_f16", "to_bf16"};
        return same_sf(t, q) ? e : sf_call(q, fns[sf_index(t)], {e}, loc);
    }
    if (cxx() && e->ty->is_class()) {
        if (Expr* c = class_conversion(e, t)) return c;
        instantiate_conversion(e->ty, t);
        Func* pick = nullptr;
        Type* pr = nullptr;
        bool ambiguous = class_or_base(e->ty, [&](Type* c) {
            for (Func* m : method_index(c->sd)->conversions) {
                Type* r = m->ty->base && m->ty->base->kind == TypeKind::Ref ? m->ty->base->base : m->ty->base;
                if (!r || m->is_explicit || !(r->is_arith() || is_i128(r) || is_sf(r))) continue;
                if (pick && !same_type(Types::unqual(r), pr) && !in_runtime()) return true;
                if (!pick) pick = m, pr = Types::unqual(r);
            }
            return false;
        });
        if (ambiguous) {
            if (sfinae_fails()) return sf_const(t, {}, loc);
            fatal(loc, "conversion from '{}' to '{}' is ambiguous", Types::display(e->ty), Types::display(t));
        }
        if (pick) return to_sf(conversion_call(pick, e, loc), t);
    }
    fatal(loc, "cannot convert '{}' to '{}'", Types::display(e->ty), Types::display(t));
}

Expr* Parser::sf_excess(const Expr* e) {
    return !e->vec_elem ? nullptr : e->kind == ExprKind::Comma ? e->a->args()[1] : e->kind == ExprKind::InitList ? e->a : nullptr;
}
Expr* Parser::sf_from_f32(Type* t, Expr* x, SrcLoc loc) {
    Expr* e = sf_call(t, "from_f32", {x}, loc);
    e->vec_elem = true;
    if (e->kind == ExprKind::InitList) e->a = x;
    return e;
}
Expr* Parser::from_sf(Expr* e, Type* to) {
    SrcLoc loc = e->loc;
    if (to->kind == TypeKind::Void) return un(ExprKind::Cast, void_type, e);
    if (to->kind == TypeKind::Bool) return cast(condition(e), to);
    if (to->kind == TypeKind::Float) return cast(sf_call(e->ty, "to_f32", {e}, loc), to);
    if (to->is_float()) return cast(sf_call(e->ty, "to_f64", {e}, loc), to);
    if (to->is_integer())
        return cast(sf_call(e->ty, to->is_unsigned() && to->size == 8 ? "to_u64" : "to_i64", {e}, loc), to);
    if (is_i128(to) && e->ty->size == 2) return cast(from_sf(e, double_type), to);
    if (is_i128(to)) {
        Expr* r = sf_call(e->ty, "to_u128", {e}, loc);
        if (r->kind == ExprKind::InitList) return r->ty = Types::unqual(to), r;
        return wrap128(reinterpret128(r, to));
    }
    fatal(loc, "cannot convert '{}' to '{}'", Types::display(e->ty), Types::display(to));
}

Expr* Parser::sf_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (op == ExprKind::LogAnd || op == ExprKind::LogOr) return bin(op, cmp_type(), condition(l), condition(r));
    if (op == ExprKind::Comma) return bin(op, r->ty, l, r);
    Type* t = arith_conv(l->ty, r->ty);
    if (((op < ExprKind::Add || op > ExprKind::Div) && (op < ExprKind::Eq || op > ExprKind::Ge)) || sf_unordered(l->ty, r->ty)) {
        if (sfinae_fails()) return int_lit(0, int_type, loc);
        fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(l->ty),
              Types::display(r->ty), op_name(op));
    }
    if (!is_sf(t)) return binary(op, cast(l, t), cast(r, t), loc);
    Expr* a = to_sf(l, t);
    Expr* b = to_sf(r, t);
    if (op >= ExprKind::Eq && op <= ExprKind::Ge) {
        Expr* c = sf_call(t, op == ExprKind::Eq || op == ExprKind::Ne ? "cmp" : "cmps", {a, b}, loc);
        if (i64 v; !cxx() && !is_ld(t) && !in_runtime() && c->kind == ExprKind::Call && rt_const(c, &v))
            c = int_lit(v, int_type, loc);
        auto is = [&](ExprKind k, Expr* x, i64 v) { return bin(k, cmp_type(), x, int_lit(v, int_type)); };
        switch (op) {
            case ExprKind::Eq:
            case ExprKind::Ne: return is(op, c, 0);
            case ExprKind::Gt: return is(ExprKind::Eq, c, 1);
            case ExprKind::Lt: return is(ExprKind::Eq, c, 2);
            case ExprKind::Ge: return is(ExprKind::Le, c, 1);
            default: return is(ExprKind::Eq, bin(ExprKind::BitOr, int_type, c, int_lit(2, int_type)), 2);
        }
    }
    if (t->size == 2) {
        auto wide = [&](Expr* x) {
            Expr* f = sf_excess(x);
            return f ? f : sf_call(t, "to_f32", {x}, loc);
        };
        a = wide(a);
        return sf_from_f32(t, bin(op, float_type, a, wide(b)), loc);
    }
    static const char* const fns[] = {"add", "sub", "mul", "div"};
    return sf_call(t, fns[int(op) - int(ExprKind::Add)], {a, b}, loc);
}

Type* Parser::int128_type(bool uns) {
    auto it = tags_.find(interner().intern(uns ? "__ftl_u128" : "__ftl_i128"));
    if (it == tags_.end()) fatal(peek().loc(), "internal: __int128 runtime types missing");
    return it->second;
}

Type* Parser::bitint_field_type(Type* decl, u32 w) {
    Type* own = bitint_type(w, int_unsigned(decl));
    Type* t = arena().make<Type>();
    *t = *own;
    t->ptr_cache = nullptr;
    t->unq = t->quals = nullptr;
    t->set_bf_of(decl);
    return t;
}

Type* Parser::bitint_type(u32 n, bool uns) {
    Type*& t = bitint_types_[n * 2 + uns];
    if (!t && n > 128)
        fatal(peek().loc(), "this literal needs %u bits, and FTLC does not support that: the widest _BitInt is "
              "128 bits (BITINT_MAXWIDTH)", n);
    if (!t) {
        Type* c = n > 64 ? int128_type(uns)
            : n <= 8     ? (uns ? uchar_type : plain_char_signed ? char_type : schar_type)
            : n <= 16    ? (uns ? ushort_type : short_type)
            : n <= 32    ? (uns ? uint_type : int_type)
                         : (uns ? ulong_type : long_type);
        t = arena().make<Type>();
        *t = *c;
        t->ptr_cache = nullptr;
        t->unq = t->quals = nullptr;
        t->bitw = u16(n);
    }
    return t;
}

static void negate_limbs(Vec<u64>& v) {
    u64 carry = 1;
    for (u64& x : v) {
        x = ~x + carry;
        carry = carry && x == 0;
    }
}

Expr* Parser::bigint_relit(Expr* e, Type* t, bool negate, SrcLoc loc) {
    if (Var* v = e->kind == ExprKind::Var ? e->var : nullptr; v && v->const_agg && !cxx()
        && (is_i128(v->ty) || v->ty->bitw > 64) && v->cdata().size() == v->ty->size) {
        Vec<u64> l(bi_limbs(v->ty));
        std::memcpy(l.data(), v->cdata().data(), v->cdata().size());
        e = limb_list(l, Types::unqual(v->ty), e->loc);
    }
    if (e->kind != ExprKind::InitList || !e->ty->sd || !t->sd) return nullptr;
    Vec<u64> src;
    for (Expr* a : e->args()) {
        if (a->kind != ExprKind::Int) return nullptr;
        src.push_back(u64(a->ival));
    }
    if (src.empty()) return nullptr;
    u32 n = bi_limbs(t);
    bool neg = !int_unsigned(e->ty) && i64(src.back()) < 0;
    Vec<u64> limbs(n, neg ? ~0ULL : 0);
    for (u32 i = 0; i < n && i < src.size(); ++i) limbs[i] = src[i];
    if (negate) negate_limbs(limbs);
    return limb_list(limbs, t, loc);
}

Expr* Parser::bigint_lit(i64 v, bool vsgn, Type* t, SrcLoc loc) {
    Vec<u64> limbs(bi_limbs(t), vsgn && v < 0 ? ~0ULL : 0);
    limbs[0] = u64(v);
    return limb_list(limbs, t, loc);
}

Expr* Parser::limb_list(Vec<u64>& limbs, Type* t, SrcLoc loc) {
    u32 n = bi_limbs(t);
    if (t->bitw && t->bitw < 64 * n) {
        u32 sh = 64 * n - t->bitw;
        limbs[n - 1] = int_unsigned(t) ? limbs[n - 1] << sh >> sh
                                       : u64(i64(limbs[n - 1] << sh) >> sh);
    }
    Expr* l = mk(ExprKind::InitList, t, loc);
    for (u32 i = 0; i < n; ++i) l->args().push_back(int_lit(i64(limbs[i]), t->sd->fields[i].ty, loc));
    return l;
}

Expr* Parser::float_with_wide(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    Type* lt = rvalue(l)->ty;
    Type* rt = rvalue(r)->ty;
    Type* ft = !lt->is_float() ? rt : !rt->is_float() ? lt : arith_conv(lt, rt);
    return binary(op, cast(l, ft), cast(r, ft), loc);
}

Type* Parser::bitint_common(Type* a, Type* b) {
    if (same_type(a, b)) return a;
    auto rank = [](const Type* t) { return int_width(t) * 2 + (t->bitw ? 0 : 1); };
    bool ua = int_unsigned(a), ub = int_unsigned(b);
    if (ua == ub) return rank(a) >= rank(b) ? a : b;
    Type* u = ua ? a : b;
    Type* s = ua ? b : a;
    if (rank(u) >= rank(s)) return u;
    if (int_width(s) > int_width(u)) return s;
    if (s->bitw) return bitint_type(s->bitw, true);
    return is_i128(s) ? int128_type(true) : s->size == 8 ? (s->alt ? ullong_type : ulong_type) : uint_type;
}

Expr* Parser::reinterpret128(Expr* e, Type* t) {
    if (Types::unqual(e->ty) == t) return e;
    Expr* obj = e->is_lvalue() ? e : materialize(e);
    Expr* r = un(ExprKind::Deref, t, un(ExprKind::Cast, ptr(t), addr_of(obj)));
    r->in_union = !(is_i128(Types::unqual(e->ty)) && is_i128(t));
    return r;
}

Expr* Parser::to_i128(Expr* e, Type* t) {
    if (e->kind == ExprKind::InitList && !is_i128(e->ty) && cxx() && e->args().size() <= 1) {
        if (e->args().empty()) return to_i128(int_lit(0, int_type, e->loc), t);
        brace_narrowing(e->args()[0], t);
        return to_i128(e->args()[0], t);
    }
    SrcLoc loc = e->loc;
    if (fold_wide() && e->ty != t)
        if (Expr* c = bigint_relit(e, t, false, loc)) return c;
    if (is_i128(e->ty)) return e->ty == t ? e : wrap128(reinterpret128(e, t));
#if FTLC_CUDA
    if (cxx() && e->ty->is_class() && !is_rt_scalar(e->ty)) {
        Expr* c = user_conversion(e, t, false);
        if (!c) c = builtin_operand(e, false, loc);
        if (c != e) return to_i128(c, t);
    }
#endif
    e = rvalue(e);
    if (ConstVal c; fold_wide() && e->ty->is_integer() && (c = const_value(e, ConstVal::Ice)).kind == ConstVal::Int)
        return bigint_lit(c.i, !e->ty->is_unsigned(), t, loc);
    if (ConstVal c; fold_wide() && e->ty->is_float() && !is_sf(e->ty) && bi_limbs(t) == 2
        && (c = const_value(e)).kind == ConstVal::Float
        && (i128_unsigned(t) ? c.f > -1 && c.f < 0x1p128 : std::fabs(c.f) < 0x1p127)) {
        f64 m = std::trunc(std::fabs(c.f));
        Vec<u64> limbs{u64(std::fmod(m, 0x1p64)), u64(m / 0x1p64)};
        if (c.f < 0) negate_limbs(limbs);
        return limb_list(limbs, t, loc);
    }
    Expr* r;
    if (is_sf(e->ty) && e->ty->size == 16) r = sf_call(e->ty, "to_u128", {e}, loc);
    else if (e->ty->is_float() || is_sf(e->ty))
        r = rt128("__ftl_u128_from_f64", {cast(e, double_type), int_lit(!i128_unsigned(t), int_type)}, loc);
    else r = rt128("__ftl_u128_from", {cast(e, long_type), int_lit(e->ty->is_unsigned() ? 0 : 1, int_type)}, loc);
    return wrap128(reinterpret128(r, t));
}

Expr* Parser::wrap128(Expr* e) {
    Type* t = e->ty;
    if (!t->bitw || t->bitw >= 128) return e;
    Vec<Expr*> args{
        reinterpret128(e, int128_type(true)), int_lit(t->bitw, int_type, e->loc),
        int_lit(!i128_unsigned(t), int_type, e->loc)
    };
    return reinterpret128(rt128("__ftl_u128_wrap", args, e->loc), t);
}

bool Parser::bigint_const_limbs(Expr* e, Type* t, Vec<u64>* out) {
    Expr* c = nullptr;
    if (e->kind == ExprKind::Var || e->kind == ExprKind::InitList) c = bigint_relit(e, t, false, e->loc);
    else if (!is_i128(e->ty) && e->ty->is_integer()) {
        ConstVal v = const_value(e, ConstVal::Ice);
        if (v.kind != ConstVal::Int) return false;
        c = bigint_lit(v.i, !e->ty->is_unsigned(), t, e->loc);
    }
    if (!c) return false;
    out->clear();
    for (Expr* a : c->args()) out->push_back(u64(a->ival));
    return true;
}

Expr* Parser::bigint_fold(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    auto floating = [](const Expr* e) { return e->ty->is_float() || is_sf(e->ty); };
    if (floating(l) || floating(r) || op == ExprKind::LogAnd || op == ExprKind::LogOr) return nullptr;
    bool shift = op == ExprKind::Shl || op == ExprKind::Shr;
    if (shift && !is_i128(l->ty)) return nullptr;
    Type* t = shift ? l->ty : bitint_common(promote(l->ty), promote(r->ty));
    if (!is_i128(t)) {
        if (!t->bitw) return nullptr;
        t = int128_type(t->is_unsigned());
    }
    Vec<u64> a, b;
    if (!bigint_const_limbs(l, t, &a)) return nullptr;
    u32 n = u32(a.size());
    bool uns = int_unsigned(t);
    if (shift) {
        ConstVal cs = const_value(r, ConstVal::Ice);
        i64 sh = cs.i;
        if (cs.kind != ConstVal::Int) return nullptr;
        if (sh < 0 || sh >= (t->bitw ? i64{t->bitw} : 64 * i64(n))) {
            if (cxx() || c_constexpr_init_ || n != 2) return nullptr;
            sh &= 127;
        }
        bool neg = !uns && i64(a[n - 1]) < 0;
        Vec<u64> res(n, op == ExprKind::Shr && neg ? ~0ULL : 0);
        for (u32 bit = 0; bit < 64 * n; ++bit) {
            i64 from = op == ExprKind::Shl ? i64(bit) - sh : i64(bit) + sh;
            if (from < 0 || from >= 64 * i64(n)) continue;
            u64 v = a[u32(from) / 64] >> (from % 64) & 1;
            res[bit / 64] = (res[bit / 64] & ~(1ULL << bit % 64)) | v << bit % 64;
        }
        return limb_list(res, t, loc);
    }
    if (!bigint_const_limbs(r, t, &b)) return nullptr;
    auto is_neg = [&](const Vec<u64>& v) { return !uns && i64(v.back()) < 0; };
    auto ucmp = [n](const Vec<u64>& x, const Vec<u64>& y) {
        for (u32 i = n; i-- > 0;)
            if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
        return 0;
    };
    bool ovf = false;
    u32 width = t->bitw ? t->bitw : 64 * n;
    auto fits = [width](const Vec<u64>& x) {
        u64 fill = i64(x.back()) < 0 ? ~0ULL : 0;
        u32 lo = width - 1, li = lo / 64, sh = lo % 64;
        if ((x[li] >> sh) != (fill >> sh)) return false;
        for (usize i = li + 1; i < x.size(); ++i)
            if (x[i] != fill) return false;
        return true;
    };
    Vec<u64> res(n, 0);
    switch (op) {
        case ExprKind::Add:
        case ExprKind::Sub:
        case ExprKind::Mul: {
            auto ext = [&](const Vec<u64>& v) {
                Vec<u64> x(v);
                x.resize(2 * n, is_neg(v) ? ~0ULL : 0);
                return x;
            };
            Vec<u64> x = ext(a), y = ext(b), z(2 * n, 0);
            if (op == ExprKind::Sub) negate_limbs(y);
            for (u32 i = 0; i < 2 * n; ++i) {
                unsigned __int128 carry = 0;
                if (op != ExprKind::Mul) {
                    for (u32 k = 0; k < 2 * n; ++k) {
                        unsigned __int128 s = u128(x[k]) + y[k] + carry;
                        z[k] = u64(s);
                        carry = s >> 64;
                    }
                    break;
                }
                for (u32 j = 0; i + j < 2 * n; ++j) {
                    unsigned __int128 pr = u128(x[i]) * y[j] + z[i + j] + carry;
                    z[i + j] = u64(pr);
                    carry = pr >> 64;
                }
            }
            if ((cxx() || c_constexpr_init_) && !uns && !fits(z)) {
                if (cxx()) return nullptr;
                ovf = true;
            }
            for (u32 i = 0; i < n; ++i) res[i] = z[i];
            break;
        }
        case ExprKind::BitAnd:
        case ExprKind::BitOr:
        case ExprKind::BitXor:
            for (u32 i = 0; i < n; ++i)
                res[i] = op == ExprKind::BitAnd ? a[i] & b[i] : op == ExprKind::BitOr ? a[i] | b[i] : a[i] ^ b[i];
            break;
        case ExprKind::Div:
        case ExprKind::Rem: {
            bool na = is_neg(a), nb = is_neg(b);
            if (na) negate_limbs(a);
            if (nb) negate_limbs(b);
            if (std::ranges::all_of(b, [](u64 x) { return x == 0; })) return nullptr;
            Vec<u64> rem(n, 0);
            for (u32 bit = 64 * n; bit-- > 0;) {
                for (u32 i = n; i-- > 0;) rem[i] = rem[i] << 1 | (i ? rem[i - 1] >> 63 : 0);
                rem[0] |= a[bit / 64] >> bit % 64 & 1;
                if (ucmp(rem, b) >= 0) {
                    u64 borrow = 0;
                    for (u32 i = 0; i < n; ++i) {
                        u64 x = rem[i] - b[i] - borrow;
                        borrow = rem[i] < b[i] || (rem[i] == b[i] && borrow);
                        rem[i] = x;
                    }
                    res[bit / 64] |= 1ULL << bit % 64;
                }
            }
            if ((cxx() || c_constexpr_init_) && !uns && na == nb && (res[(width - 1) / 64] >> (width - 1) % 64 & 1)) {
                if (cxx()) return nullptr;
                ovf = true;
            }
            if (op == ExprKind::Rem) {
                res = rem;
                if (na) negate_limbs(res);
            } else if (na != nb) negate_limbs(res);
            break;
        }
        default: {
            if (op < ExprKind::Eq || op > ExprKind::Ge) return nullptr;
            int c;
            if (is_neg(a) != is_neg(b)) c = is_neg(a) ? -1 : 1;
            else c = ucmp(a, b);
            bool v = op == ExprKind::Eq ? c == 0 : op == ExprKind::Ne ? c != 0 : op == ExprKind::Lt ? c < 0
                   : op == ExprKind::Le ? c <= 0 : op == ExprKind::Gt ? c > 0 : c >= 0;
            return int_lit(v, int_type, loc);
        }
    }
    Expr* lit = limb_list(res, t, loc);
    if (ovf) c_constexpr_overflows_.push_back(lit);
    return lit;
}

void Parser::c_constexpr_overflow_check(Expr* init) {
    if (c_constexpr_overflows_.empty()) return;
    auto find = [&](auto& self, Expr* e) -> Expr* {
        if (!e) return nullptr;
        if (contains(c_constexpr_overflows_, e)) return e;
        bool const_cond = e->a && e->a->kind == ExprKind::Int;
        if (const_cond && e->kind == ExprKind::Cond) return self(self, e->a->ival ? e->b : e->c);
        if (const_cond && (e->kind == ExprKind::LogAnd || e->kind == ExprKind::LogOr) && (e->a->ival != 0) != (e->kind == ExprKind::LogAnd))
            return nullptr;
        for (Expr* x : {e->a, e->b, e->third()})
            if (Expr* f = self(self, x)) return f;
        for (Expr* x : e->cargs())
            if (Expr* f = self(self, x)) return f;
        return nullptr;
    };
    Expr* f = find(find, init);
    c_constexpr_overflows_.clear();
    if (f) fatal(f->loc, "overflow in constant expression");
}

void mark_call(Expr* e, Func* f) {
    if (!e) return;
    if (e->kind == ExprKind::Call && e->fn == f) e->lv_comma = true;
    else if (e->kind == ExprKind::Comma || e->kind == ExprKind::Assign || e->kind == ExprKind::Cast)
        mark_call(e->a, f), mark_call(e->b, f);
}

Expr* Parser::i128_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (fold_wide())
        if (Expr* c = bigint_fold(op, l, r, loc)) return c;
    if (op == ExprKind::LogAnd || op == ExprKind::LogOr) return bin(op, cmp_type(), condition(l), condition(r));
    if ((is_sf(l->ty) || is_sf(r->ty)) && op != ExprKind::Shl && op != ExprKind::Shr)
        return sf_binary(op, l, r, loc);
    Type* U = int128_type(true);
    if (op == ExprKind::Shl || op == ExprKind::Shr) {
        if (!is_i128(l->ty)) return binary(op, l, cast(r, int_type), loc);
        bool uns = i128_unsigned(l->ty);
        Expr* c = rt128(
            op == ExprKind::Shl ? "__ftl_u128_shl"
                : uns           ? "__ftl_u128_lshr"
                                : "__ftl_u128_ashr",
            {reinterpret128(l, U), cast(r, int_type)}, loc
        );
        if (cxx() && !l->ty->bitw)
            mark_call(c, rt(op == ExprKind::Shl ? "__ftl_u128_shl" : uns ? "__ftl_u128_lshr" : "__ftl_u128_ashr"));
        return wrap128(reinterpret128(c, Types::unqual(l->ty)));
    }
    bool uns = (is_i128(l->ty) && i128_unsigned(l->ty)) || (is_i128(r->ty) && i128_unsigned(r->ty));
    Type* wide = int128_type(uns);
    if (l->ty->is_float() || r->ty->is_float()) return float_with_wide(op, l, r, loc);
    if (l->ty->bitw || r->ty->bitw) {
        wide = bitint_common(promote(l->ty), promote(r->ty));
        if (!is_i128(wide)) wide = int128_type(wide->is_unsigned());
        uns = i128_unsigned(wide);
    }
    Expr* a = reinterpret128(to_i128(l, wide), U);
    Expr* b = reinterpret128(to_i128(r, wide), U);
    if (op >= ExprKind::Eq && op <= ExprKind::Ge)
        return bin(
            op, cmp_type(), rt_call(uns ? "__ftl_u128_ucmp" : "__ftl_u128_scmp", {a, b}, loc), int_lit(0, int_type)
        );
    if (op < ExprKind::Add || op > ExprKind::BitXor) fatal(loc, "this __int128 operator is not supported by FTLC yet");
    static const char* const fns[] = {"__ftl_u128_add", "__ftl_u128_sub", "__ftl_u128_mul", "__ftl_u128_sdiv",
        "__ftl_u128_srem", nullptr, nullptr, "__ftl_u128_and", "__ftl_u128_or", "__ftl_u128_xor"};
    const char* fn = uns && op == ExprKind::Div ? "__ftl_u128_udiv"
        : uns && op == ExprKind::Rem             ? "__ftl_u128_urem"
                                                 : fns[int(op) - int(ExprKind::Add)];
    Expr* c = rt128(fn, {a, b}, loc);
    if (cxx() && !uns && !wide->bitw && op <= ExprKind::Rem)
        mark_call(c, rt(fn));
    return wrap128(reinterpret128(c, wide));
}

Expr* Parser::i128_to_scalar(Expr* e, Type* to) {
    SrcLoc loc = e->loc;
    if (is_sf(to)) return to_sf(e, to);
    if (Vec<u64> l; to->is_float() && fold_wide() && bigint_const_limbs(e, Types::unqual(e->ty), &l)) {
        bool neg = magnitude128(e->ty, l), f32 = to->kind == TypeKind::Float;
        u64 v = sf_round(false, l[1], l[0], 0, false, f32 ? SfFormat{24, 127} : SfFormat{53, 1023}).lo;
        Expr* f = mk(ExprKind::Float, to, loc);
        f->fval = f32 ? std::bit_cast<float>(u32(v)) : std::bit_cast<f64>(v);
        if (neg) f->fval = -f->fval;
        return f;
    }
    if (to->is_float())
        return cast(
            rt_call(
                to->kind == TypeKind::Float ? "__ftl_u128_to_f32" : "__ftl_u128_to_f64",
                {reinterpret128(e, int128_type(true)), int_lit(!i128_unsigned(e->ty), int_type)}, loc
            ),
            to
        );
    if (to->kind == TypeKind::Bool) return cast(condition(e), to);
    if (Vec<u64> l; fold_wide() && to->is_integer() && bigint_const_limbs(e, Types::unqual(e->ty), &l))
        return cast(int_lit(i64(l[0]), ulong_type, loc), to);
    Expr* obj = e->is_lvalue() ? e : materialize(e);
    return cast(member(obj, 0, ulong_type), to);
}

Type* Parser::cplx_type(Type* part) {
    static const char* const sf[] = {"__ftl_cplx", "__ftl_cplxf128", "__ftl_cplxf16", "__ftl_cplxbf16"};
    const char* name = is_sf(part) ? sf[sf_index(part)] : part->kind == TypeKind::Float ? "__ftl_cplxf" : sf[0];
    auto it = tags_.find(interner().intern(name));
    if (it == tags_.end()) fatal(peek().loc(), "internal: complex runtime types missing");
    return it->second;
}

Type* Parser::cplx_common(Type* a, Type* b) {
    auto part = [&](Type* t) { return is_cplx(t) ? cplx_part(t) : t->is_integer() || is_i128(t) ? nullptr : t; };
    Type *x = part(a), *y = part(b);
    return cplx_type(!x || !y ? (x ? x : y) : arith_conv(x, y));
}

Expr* Parser::cplx_make(Type* t, Expr* re, Expr* im, SrcLoc loc) {
    Type* part = cplx_part(t);
    if (is_sf(part)) re = to_sf(re, part), im = to_sf(im, part);
    SfBits b;
    if (is_sf(part) && fold_wide() && sf_const_bits(re, &b) && sf_const_bits(im, &b)) {
        Expr* l = mk(ExprKind::InitList, t, loc);
        l->args() = {re, im};
        return l;
    }
    if (!is_sf(part)) re = cast(re, double_type), im = cast(im, double_type);
    static const char* const fns[] = {"__ftl_cmk", "__ftl_cmkf", "__ftl_cf128_mk", "__ftl_cf16_mk", "__ftl_cbf16_mk"};
    return rt128(fns[t->sd->name - S___ftl_cplx], {re, im}, loc);
}

Expr* Parser::cplx_part(Expr* e, u32 i) {
    if (e->kind == ExprKind::InitList) return e->args()[i];
    return rvalue(member(fn_ ? materialize(e) : e, e->ty->sd->fields[i]));
}

Expr* Parser::cplx_unary(const char* op, Expr* a, SrcLoc loc) {
    Type *t = Types::unqual(a->ty), *part = cplx_part(t);
    if (is_sf(part) && part->size == 16) return rt128(String("__ftl_cf128_") + op, {a}, loc);
    return to_cplx(rt128(op[0] == 'n' ? "__ftl_cneg" : "__ftl_cconj", {to_cplx(a, cplx_type(double_type))}, loc), t);
}

Expr* Parser::cplx_lit(f64 re, f64 im, Type* t, SrcLoc loc) {
    Expr* l = mk(ExprKind::InitList, t, loc);
    Type* ft = cplx_part(t);
    for (f64 v : {re, im}) {
        Expr* f = mk(ExprKind::Float, is_sf(ft) ? double_type : ft, loc);
        f->fval = ft->kind == TypeKind::Float ? f64(f32(v)) : v;
        if (is_sf(ft)) f = to_sf(f, ft);
        l->args().push_back(f);
    }
    return l;
}
Expr* Parser::cplx_const(f64 re, f64 im, bool f, SrcLoc loc) {
    if (fold_wide()) return cplx_lit(re, im, cplx_type(f ? float_type : double_type), loc);
    Expr *r = mk(ExprKind::Float, double_type, loc), *i = mk(ExprKind::Float, double_type, loc);
    r->fval = re;
    i->fval = im;
    return rt128(f ? "__ftl_cmkf" : "__ftl_cmk", {r, i}, loc);
}

bool Parser::cplx_const(Expr* e, f64* re, f64* im) {
    if (e->kind == ExprKind::InitList && is_cplx(e->ty) && e->args().size() == 2
        && e->args()[0]->kind == ExprKind::Float && e->args()[1]->kind == ExprKind::Float) {
        *re = e->args()[0]->fval;
        *im = e->args()[1]->fval;
        return true;
    }
    if (f64 zero; e->kind == ExprKind::InitList && is_cplx(e->ty) && is_sf(cplx_part(e->ty)))
        return cplx_const(e->args()[0], re, &zero) && cplx_const(e->args()[1], im, &zero);
    if (Var* v = e->kind == ExprKind::Var ? e->var : nullptr; v && v->const_agg && !cxx() && is_cplx(v->ty)
        && v->cdata().size() == v->ty->size) {
        f32 p[2];
        if (is_cplx_f(v->ty)) std::memcpy(p, v->cdata().data(), 8), *re = p[0], *im = p[1];
        else std::memcpy(re, v->cdata().data(), 8), std::memcpy(im, v->cdata().data() + 8, 8);
        return true;
    }
    if (SfBits b; is_sf(e->ty) && sf_const_bits(e, &b)) return cplx_const(from_sf(e, double_type), re, im);
    if (is_cplx(e->ty) || !e->ty->is_arith()) return false;
    ConstVal c = const_value(e, ConstVal::Ice);
    if (c.kind == ConstVal::Int) *re = f64(c.i);
    else if (c.kind == ConstVal::Float) *re = c.f;
    else return false;
    *im = 0;
    return true;
}

Expr* Parser::complex_builtin(StringView m, SrcLoc loc) {
    StringView s = m;
    if (s != "creal" && (s.ends_with('f') || s.ends_with('l'))) s.remove_suffix(1);
    int k = s == "creal" ? 0 : s == "cimag" ? 1 : s == "conj" ? 2 : s == "cproj" ? 3 : -1;
    if (k < 0) return nullptr;
    next();
    expect(Tok::LParen);
    Expr* a = to_cplx(rvalue(assignment()), cplx_type(double_type));
    expect(Tok::RParen);
    bool f32 = m.ends_with('f');
    Type* part = f32 ? float_type : s == m || !m.ends_with('l') ? double_type : x87_ld() ? ld_type() : ldouble_type;
    if (f64 cr, ci; k < 3 && fold_wide() && cplx_const(a, &cr, &ci)) {
        if (k == 2) return cplx_lit(cr, -ci, cplx_type(f32 ? float_type : double_type), loc);
        Expr* f = mk(ExprKind::Float, double_type, loc);
        f->fval = k ? ci : cr;
        return cast(f, part);
    }
    if (k < 2) return cast(member(materialize(a), a->ty->sd->fields[k]), part);
    Expr* r = rt128(k == 2 ? "__ftl_cconj" : "__ftl_cproj", {a}, loc);
    return f32 ? to_cplx(r, cplx_type(float_type)) : r;
}

Expr* Parser::to_cplx(Expr* e, Type* t) {
    SrcLoc loc = e->loc;
    if (Types::unqual(e->ty) == t) return e;
    f64 cr, ci;
    if (fold_wide() && !is_sf(cplx_part(t)) && cplx_const(e, &cr, &ci)) return cplx_lit(cr, ci, t, loc);
    if (is_cplx(e->ty) && e->ty->sd == t->sd) return reinterpret128(e, t);
    Type* part = cplx_part(t);
    if (is_cplx(e->ty) && (is_sf(part) || is_sf(cplx_part(e->ty)))) {
        if (e->kind == ExprKind::InitList) return cplx_make(t, e->args()[0], e->args()[1], loc);
        Var* v = new_temp(Types::unqual(e->ty), loc);
        auto of = [&](u32 i) { return rvalue(member(var_ref(v, loc), e->ty->sd->fields[i])); };
        return comma(assign(var_ref(v, loc), e), cplx_make(t, of(0), of(1), loc));
    }
    if (is_cplx(e->ty)) return rt128(is_cplx_f(t) ? "__ftl_cc2f" : "__ftl_cf2c", {e}, loc);
    e = rvalue(e);
    if (is_sf(part)) return cplx_make(t, e, int_lit(0, int_type, loc), loc);
    if (is_sf(e->ty) || is_i128(e->ty)) e = cast(e, double_type);
    if (!e->ty->is_arith()) fatal(loc, "cannot convert '{}' to a complex type", Types::display(e->ty));
    Expr* zero = mk(ExprKind::Float, double_type, loc);
    zero->fval = 0;
    return rt128(is_cplx_f(t) ? "__ftl_cmkf" : "__ftl_cmk", {cast(e, double_type), zero}, loc);
}

Expr* Parser::cplx_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (op == ExprKind::LogAnd || op == ExprKind::LogOr) return bin(op, cmp_type(), condition(l), condition(r));
    Type* R = cplx_common(l->ty, r->ty);
    bool f32 = is_cplx_f(R), quad = is_sf(cplx_part(R)) && cplx_part(R)->size == 16;
    Type* W = quad ? cplx_part(R) : double_type;
    Type* D = cplx_type(W);
    Expr* a = to_cplx(l, D);
    Expr* b = to_cplx(r, D);
    f64 ar, ai, br, bi;
    bool consts = fold_wide() && !quad && cplx_const(a, &ar, &ai) && cplx_const(b, &br, &bi);
    if ((op == ExprKind::Eq || op == ExprKind::Ne) && consts)
        return int_lit((ar == br && ai == bi) == (op == ExprKind::Eq), cmp_type(), loc);
    if (op == ExprKind::Eq || op == ExprKind::Ne)
        return bin(
            op == ExprKind::Eq ? ExprKind::Ne : ExprKind::Eq, cmp_type(), rt128(quad ? "__ftl_cf128_eq" : "__ftl_ceq", {a, b}, loc),
            int_lit(0, int_type)
        );
    static const char* const fns[][4] = {{"__ftl_cadd", "__ftl_csub", "__ftl_cmul", "__ftl_cdiv"},
                                         {"__ftl_cf128_add", "__ftl_cf128_sub", "__ftl_cmulf128", "__ftl_cdivf128"}};
    const char* fn = op >= ExprKind::Add && op <= ExprKind::Div ? fns[quad][int(op) - int(ExprKind::Add)] : nullptr;
    if (!fn)
        fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(l->ty),
              Types::display(r->ty), op_name(op));
    bool lre = !is_cplx(l->ty), rre = !is_cplx(r->ty);
    if (lre != rre && (op != ExprKind::Div || rre)) {
        if (consts) {
            f64 x, y;
            if (op == ExprKind::Add) x = ar + br, y = lre ? bi : ai;
            else if (op == ExprKind::Sub) x = ar - br, y = lre ? -bi : ai;
            else if (op == ExprKind::Mul) x = ar * br, y = lre ? ar * bi : ai * br;
            else x = ar / br, y = ai / br;
            return cplx_lit(x, y, R, loc);
        }
        if (fn_ || quad) {
            Expr* re = rvalue(lre ? l : r);
            if (re->ty != W) re = cast(re, W);
            Expr *z = lre ? b : a, *init = nullptr;
            if (z->kind != ExprKind::InitList) {
                Var *tc = new_temp(D, loc), *tr = new_temp(W, loc);
                init = comma(assign(var_ref(tc, loc), z), assign(var_ref(tr, loc), re));
                z = var_ref(tc, loc), re = var_ref(tr, loc);
            }
            auto calc = [&](Expr* x, Expr* y) { return quad ? sf_binary(op, x, y, loc) : bin(op, double_type, x, y); };
            Expr *p0 = cplx_part(z, 0), *p1 = cplx_part(z, 1);
            Expr* rp = lre ? calc(re, p0) : calc(p0, re);
            Expr* ip = op == ExprKind::Add || (op == ExprKind::Sub && !lre) ? p1
                : op != ExprKind::Sub                                       ? calc(p1, re)
                : quad                                                      ? sf_call(W, "neg", {p1}, loc)
                                                                            : un(ExprKind::Neg, double_type, p1);
            return comma(init, cplx_make(R, rp, ip, loc));
        }
    }
    if (consts) {
        f64 x = ar + br, y = ai + bi;
        Type* F = f32 && op == ExprKind::Mul ? cplx_type(float_type) : D;
        Expr* v = nullptr;
        if (op == ExprKind::Sub) x = ar - br, y = ai - bi;
        else if (op != ExprKind::Add && !((v = rt_fold(runtime_func(F == D ? fn : "__ftl_cmulf"),
                                                       {cplx_lit(ar, ai, F, loc), cplx_lit(br, bi, F, loc)}, loc))
                                         && cplx_const(v, &x, &y)))
            consts = false;
        if (consts) return cplx_lit(x, y, R, loc);
    }
    if (f32 && op == ExprKind::Mul)
        return rt128("__ftl_cmulf", {to_cplx(l, cplx_type(float_type)), to_cplx(r, cplx_type(float_type))}, loc);
    return to_cplx(rt128(fn, {a, b}, loc), R);
}

Expr* Parser::explicit_cast(Expr* e, Type* to) {
    if (sf_excess(e)) e->vec_elem = false;
    if (is_sf(to) && e->ty->is_enum) e = cast(e, promote(e->ty));
    if (!e->ty->is_class()) {
        Expr* r = to->kind == TypeKind::Ref ? cast(e, to) : scalar_prvalue(cast(e, to));
        if (cxx() && to->is_ptr() && !(to->pcv & Type::cv_const) && r->ty->is_ptr() && r->kind != ExprKind::Int
            && (points_to_const(r) || string_literal_type(r))) {
            r = un(ExprKind::Cast, to, r);
            r->lv_comma = true;
        }
        if (cxx() && r->kind == ExprKind::Int && !to->is_ptr()) {
            if (r == e) r = mk(ExprKind::Int, r->ty, r->loc), *r = *e;
            r->in_union = true;
            r->var = nullptr;
        }
        return r;
    }
    return cast(e, to, true);
}

Expr* Parser::cast(Expr* e, Type* to, bool expl) {
    if (e->ty == to && to->is_scalar() && e->kind != ExprKind::FuncRef) {
        return operand_type(e) == to ? e : un(ExprKind::Cast, to, e);
    }
    return cast_full(e, to, expl);
}

void Parser::open_punned_fields(const StructDef* a, const StructDef* b) {
    auto fp = [](const Field& f) {
        return f.ty && f.ty->kind == TypeKind::Ptr && f.ty->base->kind == TypeKind::Func && !f.ty->mem_of;
    };
    usize k = 0;
    for (const Field& x : a->fields) {
        while (k < b->fields.size() && b->fields[k].offset < x.offset) ++k;
        if (k == b->fields.size()) return;
        if (const Field& y = b->fields[k]; x.offset == y.offset && fp(x) && fp(y) && !same_type(x.ty, y.ty))
            fp_open_.insert(sig_key(x.ty->base)), fp_open_.insert(sig_key(y.ty->base));
    }
}

Expr* Parser::cast_full(Expr* e, Type* to, bool expl) {
#if FTLC_CUDA
    if (FTLC_CUDA && !func_of_number_.empty()) [[unlikely]] note_folded_number(e, to);
#endif
    if (to->kind == TypeKind::Void && (e->ty == to || (e->ty->is_scalar() && e->kind != ExprKind::FuncRef)))
        return e->ty == to ? e : un(ExprKind::Cast, to, e);
    if (e->ty->bf_of() && e->ty != to && same_type(e->ty, to)) [[unlikely]]
        return to->is_scalar() ? un(ExprKind::Cast, to, e) : reinterpret128(e, to);
    if (e->ty->is_arith() && to->is_arith() && !e->ty->mem_of && !to->mem_of) [[likely]]
        return !same_type(e->ty, to) ? scalar_cast(e, to) : same_type(operand_type(e), to) ? e : un(ExprKind::Cast, to, e);
    if (comma_func_ref(e)) [[unlikely]]
        return comma(e->a, cast_full(e->b, to, expl));
    if (expl && cxx() && to->is_string() && e->ty->is_class() && is_str_view((e = view_template_arg(e))->ty)) {
        Var* t = owned_temp(string_type, e->loc);
        return assign(var_ref(t, e->loc), e);
    }

    if (to->kind == TypeKind::Ptr && to->base && to->base->kind == TypeKind::Func && !to->mem_of && !in_runtime()
        && e->ty->kind == TypeKind::Ptr && e->ty->base && e->ty->base->kind == TypeKind::Func && e->ty->base != to->base)
        [[unlikely]] {
        if (!e->ty->mem_of) {
            if (sig_key(e->ty->base) != sig_key(to->base)) fp_open_.insert(sig_key(to->base));
        } else if (cxx() && !expl && !cstyle_cast_ && !mfp_overloads_.contains(e)) {
            if (sfinae_fails()) return int_lit(0, to, e->loc);
            fatal(e->loc, "cannot convert '{}' to '{}'", Types::display(e->ty), Types::display(to));
        }
    }
    if (Type* ft = e->kind == ExprKind::FuncRef && e->fn ? visible_func_type(e->fn)
            : e->ty->kind == TypeKind::Func                 ? e->ty
            : e->ty->kind == TypeKind::Ptr && e->ty->base && e->ty->base->kind == TypeKind::Func && !e->ty->mem_of
            ? e->ty->base
            : nullptr;
        ft && !in_runtime() && !to->mem_of && (to->kind == TypeKind::Ptr || (to->is_arith() && to->kind != TypeKind::Bool))
        && !(to->kind == TypeKind::Ptr && to->base == ft)) [[unlikely]]
        if (String k = sig_key(ft), t = to->kind == TypeKind::Ptr && to->base && to->base->kind == TypeKind::Func
                                            ? sig_key(to->base) : String();
            t != k) {
            Func* fn = e->kind == ExprKind::FuncRef ? e->fn : nullptr;
            Func* named = fn ? fn
                : e->kind == ExprKind::Int ? func_of_id(e->ival) : nullptr;
            fp_to_data_ |= t.empty() && named;
            bool value = !named && e->kind != ExprKind::Int && e->ty->kind == TypeKind::Ptr;
            if ((fn || (e->kind == ExprKind::Int && e->ival > 0) || value) && !t.empty() && !ft->noproto
                && !to->base->noproto
                && !(fn && (fn->next_overload || (fn->cls && !fn->is_static))) && warn_on(Warn::FunctionPointerCast)
                && !fp_served(ft, to->base)
                && !(to->base->base == void_type && to->base->params.empty() && !to->base->variadic))
                fp_cast_sites_.push_back({e->loc, fn, to->base, value ? 0 : e->ival, value ? ft : nullptr});
            if (named) fp_cast_fns_[named].insert(std::move(t));
            else {
                if (t.empty() && to->kind == TypeKind::Ptr) fp_vals_to_data_.insert(k);
                fp_cast_from_[std::move(k)].insert(std::move(t));
            }
        }
    if (to->kind == TypeKind::Ptr && to->base && to->base->kind == TypeKind::Func && !to->mem_of && !in_runtime()
        && e->ty->kind != TypeKind::Func && !(e->ty->kind == TypeKind::Ptr && e->ty->base
                                               && e->ty->base->kind == TypeKind::Func)
        && !null_ptr_const(e)) [[unlikely]] {
        fp_raw_.insert(sig_key(to->base));
        const Expr* v = e;
        while (v->kind == ExprKind::Cast) v = v->a;
        if (v->kind != ExprKind::Int || v->var || (v->ival > 0 && v->ty->kind == TypeKind::Ptr))
            fp_cast_from_[String()].insert(sig_key(to->base));
    }
#if FTLC_CUDA
    auto may_hold_address = [&](const Type* t) {
        if (t->kind == TypeKind::Ptr) return t->base && t->base->kind != TypeKind::Func;
        return t->kind == TypeKind::Void || (t->is_integer() && t->size == to->size);
    };
#endif
    if (to->kind == TypeKind::Ptr && e->ty->kind == TypeKind::Ptr && e->ty->base && e->ty->base->kind == TypeKind::Ptr
        && e->ty->base->base && e->ty->base->base->kind == TypeKind::Func && !e->ty->base->mem_of && !in_runtime()
#if FTLC_CUDA
        && to->base && may_hold_address(to->base))
        [[unlikely]] {
#else
        && to->base && to->base->kind == TypeKind::Ptr && to->base->base && to->base->base->kind != TypeKind::Func)
        [[unlikely]] {
#endif
        String s = sig_key(e->ty->base->base);
        fp_cast_from_[String()].insert(s);
#if FTLC_CUDA
        if (Cuda::on()) fp_raw_.insert(std::move(s));
#endif
    }
    if (to->kind == TypeKind::Ptr && to->base && to->base->is_struct() && to->base->sd && e->ty != to && !in_runtime()) {
        const Expr* v = e;
        while (v->kind == ExprKind::Cast && v->a->ty->kind == TypeKind::Ptr) v = v->a;
        if (const Type* f = v->ty->kind == TypeKind::Ptr ? v->ty->base : nullptr;
            f && f->is_struct() && f->sd && f->sd != to->base->sd)
            open_punned_fields(f->sd, to->base->sd);
    }
    if (!mfp_overloads_.empty() && to->kind == TypeKind::Ptr && to->base && to->base->kind == TypeKind::Func) [[unlikely]] {
        e = resolve_member_fn_pointer(e, to);
        if (!to->mem_of && cxx() && !in_runtime() && !expl && !cstyle_cast_)
            if (auto it = mfp_overloads_.find(e); it != mfp_overloads_.end()) {
                if (sfinae_fails()) return int_lit(0, to, e->loc);
                u32 name = it->second.all.empty() ? it->second.name : it->second.all[0]->method;
                fatal(e->loc, "no matches converting function '{}' to type '{}'", String(interner().name(name)),
                      Types::display(to));
            }
    }
    if (w_ufield_ && to->kind == TypeKind::Ptr && e->ty->kind == TypeKind::Ptr && to->base != e->ty->base)
        [[unlikely]] uf_note_cast(e, to);
    if (to->is_struct() || e->ty->is_struct()) {
        if ((e->ty != to && (is_gnu_vector(to) || is_gnu_vector(e->ty) || cstyle_cast_ || expl) && is_vector_like(to)
             && is_vector_like(e->ty) && to->size == e->ty->size)
            || (cxx() && e->ty != to && to->is_struct() && e->ty->is_struct() && to->size == e->ty->size
                && (is_cxx_gvec(to) || is_vector_like(to)) && (is_cxx_gvec(e->ty) || is_vector_like(e->ty))
                && !(is_cxx_gvec(to) && is_cxx_gvec(e->ty))
                && (cstyle_cast_ || expl || is_cxx_gvec(to) || is_cxx_gvec(e->ty)))) {
            Expr* r = reinterpret128(e, to);
            if (r != e && !in_runtime()) r->lv_comma = true;
            return r;
        }
        if ((cstyle_cast_ || expl) && e->ty != to && is_gnu_vector(to) != is_gnu_vector(e->ty)) {
            Type* s = is_gnu_vector(to) ? e->ty : to;
            Type* v = is_gnu_vector(to) ? to : e->ty;
            if (s->is_integer() && !is_i128(s) && s->kind != TypeKind::Bool && s->size == v->size)
                return is_gnu_vector(to) ? reinterpret128(cast(rvalue(e), s), to) : rvalue(reinterpret128(e, to));
        }
        if ((is_sf(to) || is_sf(e->ty)) && !same_sf(to, e->ty)) {
            if (is_sf(to) && is_number(e->ty)) return to_sf(e, to);
            if (is_sf(e->ty) && (is_number(to) || to->kind == TypeKind::Void)) return from_sf(rvalue(e), to);
        }
        if (!(e->ty == to) && to->kind != TypeKind::Ref && (is_cplx(to) || is_cplx(e->ty))) {
            if (is_cplx(to) && (e->ty->is_arith() || is_rt_scalar(e->ty))) return to_cplx(e, to);
            if (f64 cr, ci; is_cplx(e->ty) && to->kind == TypeKind::Bool && fold_wide() && cplx_const(e, &cr, &ci))
                return int_lit(cr != 0 || ci != 0, bool_type, e->loc);
            if (is_cplx(e->ty) && to->kind == TypeKind::Bool) return cast(condition(e), bool_type);
            if (is_cplx(e->ty) && (to->is_arith() || is_rt_scalar(to))) return cast(cplx_part(e, 0), to);
        }
        if (!(e->ty == to) && to->kind != TypeKind::Ref) {
            if (is_i128(to) && (e->ty->is_arith() || is_i128(e->ty))) return to_i128(e, to);
            if (is_i128(e->ty) && to->is_scalar()) return i128_to_scalar(e, to);
        }
    }
    if (to->kind == TypeKind::Ref && to->base->is_owning() && e->ty->is_struct())
        if (Type* lb = lib_base_type(e->ty); lb && same_type(lb, to->base)) e = lib_subobject(e);
    if (to->kind == TypeKind::Ref && to->base->kind == TypeKind::Func) return bind_fn_ref(e, to);
    if (to->kind == TypeKind::Ref && cxx() && e->ty->is_class() && !to->base->is_class() && to->base->is_scalar()) {
        bool amb;
        if (best_conversion(e, to, expl, &amb) || amb) return deref(ref_user_conversion(e, to, expl), e->loc);
        if (is_rvalue(e) && !in_runtime() && plain_rvalue(e))
            fatal(e->loc, "invalid cast of a prvalue expression of type '{}' to type '{}'",
                  Types::display(e->ty), Types::display(to));
    }
    if (to->kind == TypeKind::Ref) {
        Expr* p =
            addr_of(e->is_lvalue() || e->kind == ExprKind::Comma || designates_lvalue(e) ? e : materialize(e));
        if (to->base->is_struct() && p->ty->base->is_struct() && is_base_of(to->base, p->ty->base, nullptr)) {
            check_base_access(to->base, p->ty->base, e->loc);
            p = upcast(p, to->base);
        }
        Expr* d = pointee_obj(to->base, un(ExprKind::Cast, ptr(qual(to->base, to->pcv)), p));
        d->xvalue = to->rref && cxx();
        return d;
    }
    if (e->kind == ExprKind::FuncRef && to->kind == TypeKind::Ptr && to->base->kind == TypeKind::Func) {
        Func* f = target_overload(e, to->base);
        if (!f && template_refs_.contains(e->fn)) f = template_ref_for(e->fn, to->base, e->loc);
#if FTLC_CUDA
        if (!f && cxx() && names_several(e)) {
#else
        if (!f && cxx() && (e->fn->next_overload || (e->fn->cls && overload_refs_.contains(e)))) {
#endif
            if (sfinae_fails()) return int_lit(0, to, e->loc);
            fatal(e->loc, "no matches converting function '{}' to type '{}'", String(interner().name(e->fn->name)),
                  Types::display(to));
        }
        if (!f) f = e->fn;
        if (auto it = cxx() && !deleted_fns_.empty() ? deleted_fns_.find(e->fn->name) : deleted_fns_.end(); it != deleted_fns_.end())
            for (Func* d : it->second)
                if (!d->cls && d->ns == e->fn->ns && !func_has_type(f, to->base) && func_has_type(d, to->base)) {
                    if (sfinae_fails()) return int_lit(0, to, e->loc);
                    deleted_call(d, e->loc);
                }
        Expr* a = func_address(f, e->loc);
        if (a->kind == ExprKind::Int && a->ty != to) a->ty = to;
        return a;
    }
    if (cxx() && e->ty->is_class() && to->is_class() && e->ty->sd != to->sd
        && !is_base_of(to, e->ty, nullptr))
        if (Expr* c = class_conversion(e, to)) return c;
#if FTLC_CUDA
    if ((cxx() || lx_.openmp) && is_captureless(e->ty) && to->kind == TypeKind::Ptr && to->base->kind == TypeKind::Func
#else
    if (cxx() && is_captureless(e->ty) && to->kind == TypeKind::Ptr && to->base->kind == TypeKind::Func
#endif
        && !to->mem_of) {
        if (!generic_lambdas_.contains(e->ty->sd) && !in_runtime()
            && none_of(methods_named(e->ty->sd, S_operator_call), [&](Func* m) { return func_has_type(m, to->base); })) {
            if (sfinae_fails()) return int_lit(0, to, e->loc);
            fatal(e->loc, "cannot convert '{}' to '{}'", Types::display(e->ty), Types::display(to));
        }
        return comma(cast(e, void_type), closure_to_fn_ptr(e->ty, to->base, e->loc));
    }
    if (cxx() && e->ty->is_struct() && !e->ty->sd->is_closure && to->kind == TypeKind::Ptr
        && to->base->kind == TypeKind::Func && !to->mem_of)
        if (Type* b = closure_base_to(e->ty, to->base)) return comma(cast(e, void_type), closure_to_fn_ptr(b, to->base, e->loc));
    if (cxx() && to->kind == TypeKind::Bool && is_captureless(e->ty) && !generic_lambdas_.contains(e->ty->sd))
        return comma(cast(e, void_type), int_lit(1, to, e->loc));
    e = decay(e);
    if (cxx() && e->ty->mem_of && to->mem_of && e->ty->mem_of->sd != to->mem_of->sd)
        if (Expr* c = member_ptr_conversion(e, to)) return c;
    if (same_type(e->ty, to)) {
        if (!cxx() && to->kind == TypeKind::Ptr && e->ty->kind == TypeKind::Ptr && to != e->ty
            && (to->const_pointee != e->ty->const_pointee || to->base->vol != e->ty->base->vol || cstyle_cast_))
            return un(ExprKind::Cast, to, e);
        return e;
    }
    if (cxx() && (similar_ptr(e->ty, to) || same_but_pcv(e->ty, to))) {
        Expr* c = new (ast_alloc(sizeof(Expr), alignof(Expr))) Expr();
        *c = *e;
        c->ty = to;
        return c;
    }
    if (cxx() && to->is_string() && e->ty->kind == TypeKind::Ptr
        && e->ty->base->kind == TypeKind::Char)
        return assign(var_ref(owned_temp(string_type, e->loc), e->loc), e);
    if (u32 lib_off = 0; e->ty->kind == TypeKind::Ptr && to->kind == TypeKind::Ptr && e->ty->base->is_struct()
        && (to->base->is_class() ? is_base_of(to->base, e->ty->base, nullptr)
                                 : lib_base_of(to->base, e->ty->base, &lib_off))) {
        if (to->base->is_class()) check_base_access(to->base, e->ty->base, e->loc);
        Expr* r = upcast(e, to->base);
        return same_type(r->ty, to) ? r : un(ExprKind::Cast, to, r);
    }
    if (e->ty->is_class()
        && (to->is_scalar() || to->is_string())) {
        if (to->is_string() && converts_to_number_only(e->ty)) cannot_convert(e->loc, e->ty, to);
        if (expl && to->kind == TypeKind::Bool && is_function_wrapper(e->ty))
            return bin(ExprKind::Ne, bool_type, member(materialize(e), member_off(e->ty, HookId::fn_id), long_type), int_lit(0, long_type));
        if (Expr* c = user_conversion(e, to, expl)) return c;
        if (expl && to->kind == TypeKind::Bool && e->ty->is_struct())
            for (const BaseSpec& b : e->ty->sd->bases)
                if (is_function_wrapper(b.ty)) return cast_full(base_subobject(materialize(e), b), to, expl);
    }
    if (to->kind == TypeKind::Void) return un(ExprKind::Cast, to, e);
    if (Expr* c = class_conversion(e, to)) return c;
    if (is_sf(to) && e->ty->is_class() && !is_sf(e->ty)) return to_sf(e, to);
    if (!e->ty->is_scalar() || !to->is_scalar()) cannot_convert(e->loc, e->ty, to);
    return scalar_cast(e, to);
}

Expr* Parser::scalar_cast(Expr* e, Type* to) {
#if FTLC_CUDA
    if (in_pattern_ && e->vph() && to->is_integer()) return un(ExprKind::Cast, to, e);
#endif
    if (e->kind == ExprKind::Int && to->is_integer() && !(e->ty->is_ptr() && e->ty->base->kind == TypeKind::Func))
        return int_lit(wrap_int(e->ival, to), to, e->loc);
    if (e->kind == ExprKind::Int && to->kind == TypeKind::Ptr) return int_lit(e->ival, to, e->loc);
    if (rounding_math && fn_ && !static_init_ && to->is_float()
        && ((e->kind == ExprKind::Int && !int_to_fp_exact(e->ival, e->ty->is_unsigned(), to->kind == TypeKind::Float))
            || (e->kind == ExprKind::Float && to->kind == TypeKind::Float && !std::isnan(e->fval)
                && f64(f32(e->fval)) != e->fval)))
        return un(ExprKind::Cast, to, e);
    if (e->kind == ExprKind::Int && to->is_float()) {
        Expr* f = mk(ExprKind::Float, to, e->loc);
        f->fval = int_to_fp(e->ival, e->ty->is_unsigned(), to->kind == TypeKind::Float);
        return f;
    }
    if (e->kind == ExprKind::Float && to->is_float()) {
        Expr* f = mk(ExprKind::Float, to, e->loc);
        f->fval = to->kind == TypeKind::Float && e->ty->kind != TypeKind::Float
            ? f64(f32(e->fval))
            : e->fval;
        return f;
    }
    if (e->kind == ExprKind::Float && to->is_integer() && to->kind != TypeKind::Bool) {
        if ((cxx() || c_constexpr_init_)
            && !fp_fits_int(e->fval, to->bitw ? to->bitw : to->size * 8, to->is_unsigned()))
            return un(ExprKind::Cast, to, e);
        return int_lit(wrap_int(fp_to_int(e->fval, to->size, to->is_unsigned()), to), to, e->loc);
    }
    return un(ExprKind::Cast, to, e);
}

i64 Parser::wrap_int(i64 v, Type* t) {
    if (t->bitw && t->bitw < 64) {
        u32 sh = 64 - t->bitw;
        return t->is_unsigned() ? i64(u64(v) << sh >> sh)
                                : i64(u64(v) << sh) >> sh;
    }
    switch (t->kind) {
        case TypeKind::Bool: return v != 0;
        case TypeKind::Char: return t->is_unsigned() ? i64(u8(v)) : i8(v);
        case TypeKind::UChar: return u8(v);
        case TypeKind::Short: return i16(v);
        case TypeKind::UShort: return u16(v);
        case TypeKind::Int: return i32(v);
        case TypeKind::UInt: return u32(v);
        default: return v;
    }
}

Type* Parser::promote(Type* t) {
    if (t->bitw) return t;
    if (t->is_integer() && t->size < 4) return int_type;
    if (t->chr) return t->kind == TypeKind::UInt ? uint_type : int_type;
    if (t->is_enum)
        for (Type* c : {int_type, uint_type, long_type, ulong_type, llong_type, ullong_type})
            if (c->kind == t->kind && c->alt == t->alt) return c;
    return t;
}

Type* Parser::operand_type(Expr* e) {
    Type* t = e->ty->cv && !e->ty->is_class() ? Types::unqual(e->ty) : e->ty;
    if (t->bf_of()) [[unlikely]]
        return t->bf_of();
    const Expr* m = comma_last(e);
    if ((m->kind == ExprKind::Assign || m->kind == ExprKind::PreInc || (m->kind == ExprKind::PostInc && !cxx())) && m->a)
        m = m->a;
    if (m->kind != ExprKind::Member || !m->bit_width || !t->is_integer() || t->kind == TypeKind::Bool) return t;
    if (cxx() && t->is_enum) return t;
    if (t->bitw && !cxx()) return t;
    if (m->bit_width < 32) return int_type;
    if (m->bit_width == 32 && t->size > 4) return t->is_unsigned() ? uint_type : int_type;
    return t;
}

Type* Parser::arith_conv(Type* a, Type* b) {
    if (is_sf(a) || is_sf(b)) return Types::unqual(float_rank(a) >= float_rank(b) ? a : b);
    if (a->kind == TypeKind::Double || b->kind == TypeKind::Double)
        return a == ldouble_type || b == ldouble_type ? ldouble_type : float_rank(a) >= float_rank(b) ? a : b;
    if (a->kind == TypeKind::Float || b->kind == TypeKind::Float) return float_rank(a) >= float_rank(b) ? a : b;
    a = promote(a);
    b = promote(b);
    if (a->bitw || b->bitw) return bitint_common(a, b);
    if (a == b) return a;
    if (a->size != b->size) return a->size > b->size ? a : b;
    if (a->alt != b->alt && a->size == 8)
        return a->is_unsigned() || b->is_unsigned() ? ullong_type : llong_type;
    return a->is_unsigned() ? a : b;
}

Expr* Parser::rvalue(Expr* e) {
    e = decay(e);
    if (e->ty->kind == TypeKind::Func) fatal(e->loc, "function used as a value");
    return e;
}

bool Parser::lvalue_operand(const Expr* e) {
    if (e->kind == ExprKind::Deref && e->a->kind == ExprKind::Var && e->a->var->prvalue) return false;
    if (e->kind != ExprKind::Comma) return e->is_lvalue();
    while (e->kind == ExprKind::Comma && e->b) e = e->b;
    return e->is_lvalue() && !(e->kind == ExprKind::Var && e->var && e->var->prvalue);
}

Expr* Parser::convert_arg(Expr* e, Type* to) {
    if (e->ty == to && to->is_integer() && !to->mem_of && e->kind != ExprKind::InitList) return cast(e, to);
    if (comma_func_ref(e)) [[unlikely]]
        return comma(e->a, convert_arg(e->b, to));
    if (e->ty->atomic && e->ty->is_struct() && !cxx() && fn_) [[unlikely]] {
        Var* v = new_temp(unqualified_type(e->ty, true), e->loc);
        if (Expr* c = atomic_struct_copy(var_ref(v, e->loc), e)) e = comma(c, var_ref(v, e->loc));
    }
    if (sfinae_ && fp_down(e->ty, unref(to))) return sfinae_fails(), e;
    if (Type* pt = unref(to); (is_sf(pt) || is_sf(e->ty)) && !same_sf(pt, e->ty)) {
        bool by_value = to->kind != TypeKind::Ref || to->copy_in;
        bool const_ref = !by_value && ((to->pcv & Type::cv_const) || to->rref);
        if (is_sf(pt) && (by_value || (const_ref && (e->ty->is_arith() || e->ty->is_enum || is_sf(e->ty)))))
            e = to_sf(e, pt);
        else if (is_sf(e->ty) && to->kind != TypeKind::Ref) return cast(e, to);
        else if (is_sf(e->ty) && const_ref && pt->is_arith()) e = cast(e, pt);
    }
    if (to->kind == TypeKind::Ref && is_i128(e->ty) && to->base->is_arith() && ((to->pcv & Type::cv_const) || to->rref))
        e = cast(e, to->base);
    if (Type* pt = unref(to); e->kind == ExprKind::FuncRef && pt->kind == TypeKind::Ptr && pt->base->kind == TypeKind::Func) {
        if (Func* f = target_overload(e, pt->base)) e = func_address(f, e->loc);
        else if (template_refs_.contains(e->fn)) template_ref_for(e->fn, pt->base, e->loc);
    }
    if (to->kind == TypeKind::Ref && to->base->kind == TypeKind::Func) return addr_of(bind_fn_ref(e, to));
    if (e->kind == ExprKind::InitList) {
        if (to->kind == TypeKind::Ref && to->base->is_owning() && !to->copy_in && !to->rref && cxx() && !in_runtime()
            && ((to->pcv | to->base->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const && !list_ref_elem(to, e)) {
            if (sfinae_fails()) return e;
            fatal(e->loc, "cannot bind non-const lvalue reference of type '{}' to the temporary of a braced list",
                  Types::display(to));
        }
        if (cxx() && to->kind == TypeKind::Ref && to->base->kind == TypeKind::Array && to->base->count < 0) {
            Type* r = Types::ref(bound_array(to->base, e));
            r->pcv = to->pcv;
            r->rref = to->rref;
            to = r;
        }
        if (cxx() && to->kind == TypeKind::Ref && to->base->kind == TypeKind::Array) {
            if (elide_elements(to->base, e) != e)
                fatal(e->loc, "invalid initialization of reference of type '{}' from a braced list whose elements' braces are left out",
                      Types::display(to));
            Var* t = new_temp(to->base, e->loc);
            Expr* init = init_array(var_ref(t, e->loc), to->base, e, e->loc, !in_runtime());
            if (elem_needs_dtor(to->base->elem())) temps_.push_back(t);
            return comma(init, var_ref(t, e->loc));
        }
        if (Type* tb = unref(to); tb->is_string() && char_list(e)) {
            e = string_from_list(e, e->loc);
        } else if (tb->is_string() && e->args().size() <= 2) {
            if (e->args().size() == 1 && is_str_view(unref(e->args()[0]->ty)))
                cannot_convert(e->loc, e->args()[0]->ty, string_type);
            Var* t = owned_temp(string_type, e->loc);
            Expr* init = e->args().empty() ? nullptr
                : e->args().size() == 1    ? assign(var_ref(t, e->loc), e->args()[0])
                                           : string_ctor2(var_ref(t, e->loc), e->args()[0], e->args()[1], e->loc);
            e = comma(init, var_ref(t, e->loc));
        } else if (cxx() && e->args().size() <= 1) {
            Type* t = unref(to);
            if (Expr* x = t->is_scalar() && !e->args().empty() ? e->args()[0] : nullptr)
                t->is_enum ? check_enum_conv(x, t) : brace_narrowing(x, Types::unqual(t));
            if (t->is_scalar()) e = e->args().empty() ? cast(int_lit(0, int_type, e->loc), t) : e->args()[0];
        }
    }
    if (to->kind != TypeKind::Ref && !to->is_owning()) return cast(e, to);
    if (Type* tb = unref(to); tb->is_owning() && e->ty->is_struct())
        if (Type* lb = lib_base_type(e->ty); lb && same_type(lb, tb)) e = lib_subobject(e);
    if (to->kind == TypeKind::Ref && to->copy_in && is_i128(to->base) && e->ty != to->base)
        e = to_i128(e, to->base);
    if (to->kind == TypeKind::Ref && to->copy_in && is_cplx(to->base) && e->ty != to->base
        && e->kind != ExprKind::InitList)
        e = to_cplx(e, to->base);
    if (to->kind == TypeKind::Ref && is_function_wrapper(to->base)
        && !(e->ty->is_struct() && (e->ty->sd == to->base->sd || (!to->copy_in && public_base(to->base, e->ty))))) {
        Var* t = new_temp(to->base, e->loc);
        Expr* init = init_function(var_ref(t, e->loc), e, e->loc);
        temp_dtor(t);
        return comma(init, addr_of(var_ref(t, e->loc)));
    }
    if (to->kind == TypeKind::Ref && !to->copy_in && e->ty->is_class() && cxx())
        if (Expr* p = ref_user_conversion(e, to, false)) return p;
    if (to->kind == TypeKind::Ref && !to->copy_in && e->ty->is_struct() && cxx() && !to->base->is_class()
        && !lib_base_of(to->base, e->ty))
        if (Expr* c = ref_conversion(e, to->base, to)) return addr_of(c);
    if (to->kind == TypeKind::Ref) {
        Type* base = to->base;
        if (base->is_class()) {
            bool same = e->ty->is_class() && (e->ty->sd == base->sd || is_base_of(base, e->ty, nullptr));
            if (same && e->ty->sd != base->sd) check_base_access(base, e->ty, e->loc);
            if (!same && !to->copy_in && e->ty->is_class() && cxx())
                if (Expr* p = class_ref_conversion(e, to, true)) return p;
            if (!same && is_i128(base) && e->kind != ExprKind::InitList && (e->ty->is_arith() || e->ty->is_enum || is_i128(e->ty)))
                return addr_of(materialize(cast(e, base)));
            if (!same && e->kind != ExprKind::InitList
                && (vec_differs_in_sign(base, e->ty) || vec_mask_to(Types::unqual(base), e)))
                e = reinterpret128(e, Types::unqual(base)), same = true;
            if (!same && !to->copy_in && !to->rref && cxx() && !in_runtime()
                && ((to->pcv | base->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const
                && (e->kind == ExprKind::InitList ? !list_ref_elem(to, e) : !e->ty->is_class())) {
                if (sfinae_fails()) return e;
                fatal(e->loc, "cannot bind non-const lvalue reference of type '{}' to {}", Types::display(to),
                      e->kind == ExprKind::InitList ? "the temporary of a braced list"
                                                    : ("a value of type '" + Types::display(e->ty) + "'"));
            }
            if (!same || (to->copy_in && (lvalue_operand(e) || e->ty->sd != base->sd))) {
                Var* t = new_temp(base, e->loc);
                Expr* init;
                if (!same && e->kind == ExprKind::InitList && is_init_list(base)) {
                    return addr_of(materialize(make_init_list(base, e, e->loc)));
                }
                if (!same && e->kind == ExprKind::InitList) {
                    init = list_init(base, var_ref(t, e->loc), e, e->loc, InitKind::CopyList);
                } else if (!same || (e->ty->sd != base->sd && has_user_ctor(base))) {
                    Vec<Expr*> a{e};
                    init = construct(base, var_ref(t, e->loc), a, e->loc, InitKind::Copy);
                    if (!init && !same) cannot_convert(e->loc, e->ty, base);
                    if (!init) init = copy_into(var_ref(t, e->loc), e, e->loc, true, InitKind::Copy);
                } else {
                    init = copy_into(var_ref(t, e->loc), e, e->loc, true, InitKind::Copy);
                    if (to->copy_in && (!cxx() || (trivially_copyable(base) && !elem_needs_dtor(base))))
                        t->is_temp = Var::call_copy;
                }
                temp_dtor(t);
                return comma(init, addr_of(var_ref(t, e->loc)));
            }
            if (!e->is_lvalue() && (to->copy_in || !designates_lvalue(e)))
                return upcast(addr_of(materialize(e)), base, true);
            return upcast(to->copy_in ? addr_of(e) : ref_bind_addr(e, to), base, true);
        }
        if (base->is_owning()) check_owning_init(base, e, to->copy_in ? OwnInit::Param : OwnInit::Ref, to);
        if (to->copy_in && cxx()) check_elem_copy(e, true);
        else if (cxx() && !to->copy_in && base->is_arith()) check_scalar_ref(e, to);
        if ((to->copy_in && lvalue_operand(e)) || (base->is_owning() && (base->is_vector() ? !e->ty->is_vector() : !e->ty->is_string()))) {
            Var* t = new_temp(base, e->loc);
            Expr* init = copy_owning(var_ref(t, e->loc), e, e->loc, true);
            temp_dtor(t);
            return comma(init, addr_of(var_ref(t, e->loc)));
        }
        if (base->is_aggregate() && !e->is_lvalue()) return addr_of(materialize(e));
        if (cxx() && !to->copy_in && !e->is_lvalue() && base->is_scalar() && same_type(e->ty, base)
            && designates_lvalue(e))
            return addr_of(e);
        bool arith = [](Type* t) {
            return t->is_integer() || t->kind == TypeKind::Float || t->kind == TypeKind::Double;
        }(base);
        bool convert = ((e->ty->kind == TypeKind::Array || e->ty->kind == TypeKind::Func) && base->kind == TypeKind::Ptr)
            || (cxx() && e->ty->kind == TypeKind::Ptr && base->kind == TypeKind::Ptr && !same_type(e->ty, base)
                && !(similar_ptr(e->ty, base) && qual_converts(e->ty, base)))
            || (cxx() && base->kind == TypeKind::Bool
                && (e->ty->is_ptr() || e->ty->kind == TypeKind::Array || e->ty->kind == TypeKind::Func))
            || (arith && (e->ty->is_integer() || e->ty->kind == TypeKind::Float || e->ty->kind == TypeKind::Double)
                && (e->ty->size != base->size || e->ty->is_integer() != base->is_integer()
                    || (cxx() && !to->copy_in && (to->rref || ((to->pcv | base->cv) & Type::cv_const)) && !same_type(e->ty, base))))
            || (cxx() && arith && e->ty->is_scalar() && e->ty->kind != base->kind
                && !(e->ty->is_integer() || e->ty->kind == TypeKind::Float || e->ty->kind == TypeKind::Double));
        if (Var* v = convert ? nullptr : folded_object(e); v && same_type(Types::unqual(base), Types::unqual(v->ty)))
            return addr_of(use_var(v, e->loc));
        if (!e->is_lvalue() || convert) {
            Var* t = new_temp(base, e->loc);
            return comma(assign(var_ref(t, e->loc), e), addr_of(var_ref(t, e->loc)));
        }
        return to->copy_in ? addr_of(e) : ref_bind_addr(e, to);
    }
    return cast(e, to);
}

Expr* Parser::promote_vararg(Expr* e) {
    const Expr* last = comma_last(e);
    if (cxx() && !unevaluated() && e->ty->is_class() && e->is_lvalue() && !(last->kind == ExprKind::Var && last->var->is_temp)) {
        Var* t = new_temp(Types::unqual(e->ty), e->loc);
        Expr* init = copy_into(var_ref(t, e->loc), e, e->loc, true);
        temp_dtor(t);
        e = comma(init, var_ref(t, e->loc));
    }
    e = rvalue(e);
    if (w_ufield_ && e->ty->kind == TypeKind::Ptr) [[unlikely]]
        uf_note_cast(e, nullptr);
    if (e->ty->is_integer() && e->ty->size < 4) return cast(e, int_type);
    if (e->ty->kind == TypeKind::Float) return cast(e, double_type);
    return e;
}

Var* Parser::folded_object(Expr* e) {
    Var* v = e->kind == ExprKind::Int ? e->var : nullptr;
    if (!cxx() || !v || !v->const_init || v->is_temp || !same_type(Types::unqual(e->ty), Types::unqual(v->ty)))
        return nullptr;
    if (v->global) return v->has_init ? v : nullptr;
    if (fn_ && contains(fn_->locals, v)) return v;
    return fn_ && !lambdas_.empty() && fn_ == lambdas_.back()->fn && can_capture(v, lambdas_.size() - 1) ? v : nullptr;
}

Expr* Parser::materialize(Expr* e) {
    Expr* last = comma_last(e);
    if (last->is_lvalue() || (last->kind == ExprKind::Str && cxx()))
        return e;
    if (cxx() && e->kind == ExprKind::Cond && lvalue_like(e->b) && lvalue_like(e->c)
        && same_type(e->b->ty, e->c->ty)
        && e->ty->kind != TypeKind::Void) {
        Expr* c = select(ptr(e->b->ty), e->a, addr_of(e->b), addr_of(e->c), e->loc);
        return un(ExprKind::Deref, e->b->ty, c);
    }
    if (Var* v = folded_object(e)) return use_var(v, e->loc);
    Var* t = new_temp(e->ty, e->loc);
    if (e->ty->is_class() && cxx()) {
        temp_dtor(t);
        return comma(bin(ExprKind::Assign, e->ty, var_ref(t, e->loc), e), var_ref(t, e->loc));
    }
    if (cxx() && e->ty->is_owning() && !last->is_lvalue()) temp_dtor(t);
    return comma(assign(var_ref(t, e->loc), e), var_ref(t, e->loc));
}

Expr* Parser::condition(Expr* e) {
    if (is_cplx(e->ty))
        return cplx_binary(ExprKind::Ne, e, int_lit(0, int_type, e->loc), e->loc);
    if (is_sf(e->ty)) return sf_binary(ExprKind::Ne, e, sf_const(e->ty, {}, e->loc), e->loc);
    if (Vec<u64> l; is_i128(e->ty) && fold_wide() && bigint_const_limbs(e, Types::unqual(e->ty), &l))
        return int_lit(any_of(l, [](u64 x) { return x != 0; }), cmp_type(), e->loc);
    if (is_i128(e->ty))
        return bin(
            ExprKind::Ne, cmp_type(),
            rt_call(
                "__ftl_u128_ucmp",
                {reinterpret128(e, int128_type(true)), to_i128(int_lit(0, int_type), int128_type(true))}, e->loc
            ),
            int_lit(0, int_type)
        );
    if (e->ty->is_class() && cxx()) {
        if (is_function_wrapper(e->ty))
            return bin(ExprKind::Ne, cmp_type(), member(materialize(e), member_off(e->ty, HookId::fn_id), long_type), int_lit(0, long_type));
        if (Expr* c = user_conversion(e, bool_type, true)) return c;
        if (e->ty->is_struct())
            for (const BaseSpec& b : e->ty->sd->bases)
                if (is_function_wrapper(b.ty)) return condition(base_subobject(materialize(e), b));
        if (is_captureless(e->ty)) return comma(e, int_lit(1, int_type, e->loc));
    }
    if (scoped_enum_operand(e))
        fatal(e->loc, "could not convert '{}' to 'bool'", shown_type(e->ty));
    e = rvalue(e);
    if (!e->ty->is_scalar())
        fatal(e->loc, "used type '{}' where a scalar is required", Types::display(e->ty));
    return e;
}

}
}
