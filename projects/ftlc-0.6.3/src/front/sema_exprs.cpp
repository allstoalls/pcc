// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"
#include "ir/neon_vops.h"
#include "ir/x86_vops.h"

namespace Ftl {
namespace {

Expr* Parser::mk(ExprKind k, Type* ty, SrcLoc loc) {
    static const Expr blank{};
    Expr* e = static_cast<Expr*>(ast_alloc(sizeof(Expr), alignof(Expr)));
    std::memcpy(static_cast<void*>(e), static_cast<const void*>(&blank), sizeof(Expr));
    e->kind = k;
    e->ty = ty;
    e->loc = loc;
    return e;
}

Expr* Parser::paren_args(Vec<Expr*> args, SrcLoc loc) {
    Expr* l = mk(ExprKind::InitList, void_type, loc);
    l->set_args(std::move(args));
    l->lv_comma = true;
    return l;
}

Expr* Parser::paren_list(Vec<Expr*> args, SrcLoc loc) {
    if (cxx() && args.size() == 1 && args[0]->kind == ExprKind::InitList && !args[0]->lv_comma) return args[0];
    return paren_args(std::move(args), loc);
}

Expr* Parser::select(Type* t, Expr* c, Expr* a, Expr* b, SrcLoc loc) {
    Expr* e = mk(ExprKind::Cond, t, loc);
    e->a = c, e->b = a, e->c = b;
    return e;
}

Expr* Parser::int_lit(i64 v, Type* ty, SrcLoc loc) {
    if constexpr (target_ptr_size == 4)
        if (ty && ty->kind == TypeKind::Ptr) v = u32(v);
    Expr* e = mk(ExprKind::Int, ty, loc);
    e->ival = v;
    return e;
}

Expr* Parser::enum_const_lit(const Entry& e, SrcLoc loc) {
    if (e.p == &vph_entry || e.p == &vph_dep_entry) return vph_lit(e.value, e.p == &vph_entry ? 1 : 2, loc);
    Type* t = e.p ? static_cast<Type*>(e.p) : e.value == i32(e.value) ? int_type : long_type;
    return int_lit(e.value, t == enum_open_ && enum_fixed_ ? enum_fixed_ : t, loc);
}

Expr* Parser::vph_lit(i64 v, u8 vph, SrcLoc loc) {
    Expr* x = mk(ExprKind::Int, int_type, loc);
    x->ival = v;
    x->bit_offset = u8(0xF0 | vph);
    return x;
}

Expr* Parser::folded_const(Var* v, SrcLoc loc) {
    Expr* e = int_lit(v->const_value, unref(v->ty), loc);
    e->var = v;
    return e;
}

Expr* Parser::at_operator(Expr* e, ExprKind op, SrcLoc loc) {
    if (sanitize.checks && e->kind == op) [[unlikely]]
        e->loc = loc;
    return e;
}

void Parser::ub_at_store(Expr* v, SrcLoc loc) {
    while (v && v->kind == ExprKind::Cast) v = v->a;
    if (!v) return;
    switch (v->kind) {
        case ExprKind::Add: case ExprKind::Sub: case ExprKind::Mul: case ExprKind::Div: case ExprKind::Rem:
        case ExprKind::Neg: v->loc = loc; break;
        case ExprKind::Deref: v->loc = loc; break;
        case ExprKind::Var: case ExprKind::Member:
            if (v->ty->kind == TypeKind::Bool) v->loc = loc;
            break;
        default: break;
    }
}

Expr* Parser::un(ExprKind k, Type* ty, Expr* a) {
    Expr* e = mk(k, ty, a->loc);
    e->a = a;
    return e;
}

Expr* Parser::bin(ExprKind k, Type* ty, Expr* a, Expr* b) {
#if FTLC_CUDA
    if (b->kind == ExprKind::InitList && ty->size > 4096 && !unevaluated()) [[unlikely]] big_zero_fill_ = true;
#else
    if (b->kind == ExprKind::InitList && ty->size > 4096 && !unevaluated()
        && ((fn_ && fn_->tmpl_inst) || !in_runtime())) [[unlikely]]
        big_zero_fill_ = true;
#endif
    Expr* e = mk(k, ty, a->loc);
    e->a = a;
    e->b = b;
    return e;
}

Expr* Parser::var_node(Var* v, Type* ty, SrcLoc loc) {
    Expr* e = mk(ExprKind::Var, ty, loc);
    e->var = v;
    return e;
}

Expr* Parser::var_ref(Var* v, SrcLoc loc) {
    if (v->header_static) [[unlikely]]
        v = header_static_use(v, loc);
    v->referenced |= !unevaluated() && !in_requires_;
    if (v->unused_cand) v->dflt_pos = u32(pos_ - 1);
    if (v->ty->kind == TypeKind::Ref) return ref_var_use(v, loc);
    if (u8 cv = cxx() && v->ty->kind != TypeKind::Func && !v->ty->vla()
            ? u8(((v->cv & Var::obj_const) ? Type::cv_const : 0) | ((v->cv & Var::obj_vol) ? Type::cv_volatile : 0))
            : 0)
        return var_node(v, Types::qual(v->ty, cv), loc);
    return var_node(v, v->ty, loc);
}

Expr* Parser::overflow_same_type(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc) {
    Type* t = rt->cv ? rt->unq : rt;
    if (!t->is_integer() || t->bitw || t->is_enum || t->kind == TypeKind::Bool || t->size > 8) return nullptr;
    auto in = [&](Type* s, Type* w) {
        if (!s->is_integer() || s->bitw || is_i128(s) || s->size > 8) return false;
        if (s->kind == TypeKind::Bool) return true;
        if (s->is_unsigned() == w->is_unsigned()) return s->size <= w->size;
        return s->is_unsigned() && s->size < w->size;
    };
    Type* w = t;
    if (t->size < 4 || !in(x->ty, t) || !in(y->ty, t)) {
        w = Types::long_type;
        if (!in(x->ty, w) || !in(y->ty, w) || !in(t, w)) w = Types::ulong_type;
        if (!in(x->ty, w) || !in(y->ty, w) || !in(t, w)) return nullptr;
    }
    bool uns = w->is_unsigned();
    Var* a = new_temp(w, loc);
    Var* b = new_temp(w, loc);
    Expr* seq = comma(assign(var_ref(a, loc), cast(x, w)), assign(var_ref(b, loc), cast(y, w)));
    Expr* o = bin(ExprKind::Ovf, Types::int_type, var_ref(a, loc), var_ref(b, loc));
    o->ival = op | (uns ? 4 : 0);
    Type* ut = w->size == 8 ? Types::ulong_type : Types::uint_type;
    ExprKind k = op == 0 ? ExprKind::Add : op == 1 ? ExprKind::Sub : ExprKind::Mul;
    Var* v = new_temp(w, loc);
    Var* f = new_temp(Types::int_type, loc);
    seq = comma(seq, assign(var_ref(v, loc), cast(bin(k, ut, cast(var_ref(a, loc), ut), cast(var_ref(b, loc), ut)), w)));
    seq = comma(seq, assign(var_ref(f, loc), o));
    if (w != t) {
        i64 bits = t->size * 8;
        i64 mx = t->is_unsigned() ? i64(bits == 64 ? ~0ull : (1ull << bits) - 1) : i64((1ull << (bits - 1)) - 1);
        i64 mn = t->is_unsigned() ? 0 : -mx - 1;
        Expr* out = bin(ExprKind::Gt, Types::int_type, var_ref(v, loc), int_lit(mx, w, loc));
        if (!uns)
            out = bin(ExprKind::BitOr, Types::int_type, cast(out, Types::int_type),
                      cast(bin(ExprKind::Lt, Types::int_type, var_ref(v, loc), int_lit(mn, w, loc)), Types::int_type));
        seq = comma(seq, assign(var_ref(f, loc), bin(ExprKind::BitOr, Types::int_type, var_ref(f, loc),
                                                     cast(out, Types::int_type))));
    }
    if (r) {
        Expr* d = un(ExprKind::Deref, rt, r);
        d->loc = loc;
        seq = comma(seq, assign(d, cast(var_ref(v, loc), t)));
    }
    return comma(seq, cast(var_ref(f, loc), Types::bool_type));
}

Expr* Parser::overflow_bigint(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc) {
    Type* t = rt->cv ? rt->unq : rt;
    auto wide = [&](Type* s) { return is_i128(s) && s->bitw; };
    if (!wide(x->ty) && !wide(y->ty) && !t->bitw) return nullptr;
    auto ok = [&](Type* s) { return is_i128(s) || (s->is_integer() && s->size <= 8 && !s->is_enum); };
    if (!ok(x->ty) || !ok(y->ty) || !ok(t)) return nullptr;
    Expr* seq = nullptr;
    Vec<Expr*> args{int_lit(op, int_type, loc)};
    for (Expr* e : {x, y}) {
        bool sg = !int_unsigned(e->ty) && e->ty->kind != TypeKind::Bool;
        Expr* p;
        i64 n;
        if (is_i128(e->ty)) {
            p = bi_ptr(e);
            n = bi_limbs(e->ty);
        } else {
            Var* v = new_temp(sg ? long_type : ulong_type, loc);
            seq = comma(seq, assign(var_ref(v, loc), cast(e, v->ty)));
            p = cast(addr_of(var_ref(v, loc)), ptr(ulong_type));
            n = 1;
        }
        args.push_back(p);
        args.push_back(int_lit(n, int_type, loc));
        args.push_back(int_lit(sg, int_type, loc));
    }
    args.push_back(cast(r ? r : addr_of(var_ref(new_temp(t, loc), loc)), ptr(void_type)));
    args.push_back(int_lit(t->size, int_type, loc));
    args.push_back(int_lit(t->kind == TypeKind::Bool ? 1 : int_width(t), int_type, loc));
    args.push_back(int_lit(!int_unsigned(t) && t->kind != TypeKind::Bool, int_type, loc));
    return comma(seq, cast(rt_call("__ftl_bi_ovf", args, loc), bool_type));
}

Expr* Parser::overflow_i128(int op, Expr* x, Expr* y, Type* rt, Expr* r, SrcLoc loc) {
    Type* t = rt->cv ? rt->unq : rt;
    if (!is_i128(x->ty) && !is_i128(y->ty) && !is_i128(t)) return nullptr;
    auto ok = [&](Type* s) { return !s->bitw && (is_i128(s) || (s->is_integer() && s->size <= 8)); };
    if (!ok(x->ty) || !ok(y->ty) || !ok(t)) return nullptr;
    Expr* seq = nullptr;
    auto operand = [&](Expr* e) {
        Type* w = int128_type(int_unsigned(e->ty));
        Var* v = new_temp(w, loc);
        seq = comma(seq, assign(var_ref(v, loc), to_i128(e, w)));
        return cast(addr_of(var_ref(v, loc)), ptr(void_type));
    };
    Expr* a = operand(x);
    Expr* b = operand(y);
    Expr* res = cast(r ? r : addr_of(var_ref(new_temp(t, loc), loc)), ptr(void_type));
    Expr* c = rt_call("__ftl_ovf128",
                      {int_lit(op, int_type), a, int_lit(int_unsigned(x->ty) ? 0 : 1, int_type), b,
                       int_lit(int_unsigned(y->ty) ? 0 : 1, int_type), res, int_lit(t->size, int_type),
                       int_lit(int_unsigned(t) ? 0 : 1, int_type)},
                      loc);
    return comma(seq, cast(c, bool_type));
}

Expr* Parser::comma(Expr* a, Expr* b) {
    if (!a) return b;
    if (!b) return a;
    return bin(ExprKind::Comma, b->ty, a, b);
}

bool Parser::c_const_result(const Func* f) {
    static const u32 syms[] = {interner().intern("strchr"),  interner().intern("strrchr"), interner().intern("strpbrk"),
                               interner().intern("strstr"),  interner().intern("memchr"),  interner().intern("wcschr"),
                               interner().intern("wcsrchr"), interner().intern("wcspbrk"), interner().intern("wcsstr"),
                               interner().intern("wmemchr")};
    return contains(syms, f->name);
}

Expr* Parser::call(Func* f, Vec<Expr*> args, SrcLoc loc) {
    use(f);
    Expr* e = mk(ExprKind::Call, f->ty->base, loc);
    e->fn = f;
#if FTLC_CUDA
    if (Cuda::on()) [[unlikely]] refuse_callbacks(f, loc), note_stream(f, e);
#endif
    if (f == fn_) [[unlikely]]
        self_called_.push_back(f);
    if (exc_active_ && fn_ && !no_exc_check_ && !(f->strict_noexcept && !f->nx_defer && !has_coro_)
        && !(decltype_depth_ && no_odr_use_fn_ == fn_))
        e->b = exc_cleanup();
    const auto& ps = f->ty->params;
    bool written = !f->runtime && !library_instance(f), user = written && !f->cls && f->loc.line && !args.empty();
    for (usize i = 0; f->runtime && cxx() && i < args.size() && i < ps.size(); ++i)
        if (args[i]->ty->is_class() && ps[i]->is_ptr() && ps[i]->base->kind == TypeKind::Int && !ps[i]->base->chr)
            if (Expr* w = user_conversion(args[i], ptr(Types::qual(wchar_type, ps[i]->pcv)), false)) args[i] = w;
    auto int_ptr = [](const Type* t) {
        return (t->is_ptr() || t->kind == TypeKind::Array) && t->base->kind == TypeKind::Int && !t->base->chr;
    };
    if (f->runtime && !f->ns && cxx() && !args.empty() && !ps.empty() && int_ptr(e->ty) && int_ptr(ps[0])
        && !int_ptr(args[0]->ty))
        e->ty = ptr(Types::qual(wchar_type, e->ty->pcv));
    if (f->runtime && cxx() && !args.empty() && e->ty->is_ptr() && !(e->ty->pcv & Type::cv_const) && !in_runtime()
        && c_const_result(f) && (decayed_type(args[0])->pcv & Type::cv_const))
        e->ty = ptr(Types::qual(e->ty->base, e->ty->pcv | Type::cv_const));
    for (usize i = 0; i < args.size(); ++i) {
        if (!written || i >= ps.size())
            ;
        else if (ps[i]->kind == TypeKind::Ptr && cxx() && user)
            check_qual_drop(args[i], ps[i]);
        else if (ps[i]->kind == TypeKind::Ptr && f->cls)
            warn_write_strings(args[i], ps[i]);
        else if (ps[i]->is_enum && cxx())
            check_enum_conv(args[i], ps[i]);
        else if (args[i]->ty->is_enum && (ps[i]->is_arith() || is_sf(unref(ps[i]))) && cxx())
            check_scoped_from(args[i], ps[i]);
        if (i < ps.size() && user && (knr_fns_.empty() || !knr_fns_.contains(f->name)))
            check_implicit_conv(args[i], ps[i]);
        if (!move_cands_.empty() && i < ps.size() && ps[i]->kind == TypeKind::Ref && !ps[i]->copy_in) [[unlikely]]
            for (usize k = move_cands_.size(); k-- > 0 && k + 8 >= move_cands_.size();)
                if (move_cands_[k].expr == args[i]) {
                    move_cands_[k].callee = f, move_cands_[k].param = u32(i);
                    break;
                }
        args[i] = i < ps.size() ? convert_arg(args[i], ps[i]) : promote_vararg(args[i]);
    }
    if (packs_varargs(f) && !unevaluated()) args = pack_varargs(std::move(args), ps.size(), loc);
    if (e->b && !temps_.empty()) {
        note_exc_first();
        usize outer = 0, from = 0;
        for (usize i = exc_boundary_; i < live_.size(); ++i)
            if (Var* t = live_[i].after_temp)
                for (usize j = temps_.size(); j-- > outer;)
                    if (temps_[j] == t) {
                        outer = j + 1, from = i;
                        break;
                    }
        Expr* slot = nullptr;
        if (outer) {
            slot = int_lit(0, int_type, loc);
            e->b = comma(comma(exc_destroys(from), slot), exc_destroys(exc_boundary_, from));
        }
        exc_calls_.push_back({e, fn_, temps_.size(), nullptr, outer, slot});
    }
    e->set_args(std::move(args));
    if (f->constexpr_kind == 3 && cxx()) return immediate_call(e);
    return e;
}

static bool never_escalates(const Func* f) {
    if (!f || f->constexpr_kind == 1) return true;
    if (f->tmpl_inst || f->runtime) return false;
    if (f->constexpr_kind == 0) return !f->cls;
    return f->constexpr_kind == 2 && f->def_loc.line && !f->implicit
        && (!f->cls || (f->cls->sd && !f->cls->sd->tmpl && !f->cls->sd->outer && !f->cls->sd->is_closure));
}

Expr* Parser::immediate_construct(Type* cls, Expr* obj, Expr* c, const Vec<Expr*>& args, SrcLoc loc) {
    if (in_pattern_ || soft_depth > 0 || consteval_depth_ || (fn_ && fn_->constexpr_kind == 3) || unevaluated()) return c;
    if (cls->sd->polymorphic || !cls->sd->vbases.empty()) return c;
    Var* v = obj->kind == ExprKind::Var && same_type(obj->var->ty, cls) ? obj->var : nullptr;
    Expr* init = c;
    if (!v) {
        v = new_temp(cls, loc);
        Vec<Expr*> full{var_ref(v, loc)};
        full.insert(full.end(), args.begin(), args.end());
        init = ctor_into(last_ctor_, std::move(full), loc);
    }
    Vec<u8> img;
    Vec<Var::Reloc> relocs;
    if (!const_eval_into(v, init, img, &relocs)) {
        escalate();
        if (ce_hard_ && never_escalates(fn_)) {
            explain_const_failure();
            fatal(
                loc, "call to consteval constructor '{}' is not a constant expression", Types::display(cls));
        }
        return c;
    }
    Var* g = constant_object(cls, std::move(img), std::move(relocs), loc);
    return cast(bin(ExprKind::Assign, cls, obj, var_ref(g, loc)), void_type);
}

Var* Parser::constant_object(Type* t, Vec<u8> img, Vec<Var::Reloc> relocs, SrcLoc loc) {
#if FTLC_CUDA
    Var* g = new_global("__ftl_cxl." + std::to_string(constexpr_images_++), t);
#else
    Var* g = new_global("__ftl_cxl" + std::to_string(constexpr_images_++), t);
#endif
    g->data() = std::move(img);
    g->relocs() = std::move(relocs);
    g->has_init = true;
    g->const_agg = g->is_const = true;
    g->ro_image = true;
    g->loc = loc;
    return g;
}

void Parser::escalate() {
    if (ce_hard_ && fn_ && ((fn_->constexpr_kind == 0 && fn_->cls && fn_->cls->sd && fn_->cls->sd->is_closure)
                            || (fn_->tmpl_inst && (fn_->constexpr_kind == 0 || fn_->constexpr_kind == 2))))
        fn_->constexpr_kind = 3, escalated_.insert(fn_);
}

Expr* Parser::immediate_call(Expr* e) {
    if (in_pattern_ || soft_depth > 0 || consteval_depth_ || unevaluated() || (fn_ && fn_->constexpr_kind == 3)) return e;
    Type* t = e->ty;
    bool strict = never_escalates(fn_);
    if (!escalated_.empty() && escalated_.contains(e->fn)) {
        if (i64 v; (t->is_integer() || t->kind == TypeKind::Bool) && const_eval(e, &v))
            return int_lit(v, t, e->loc);
        ce_hard_ = true;
        escalate();
        if (strict)
            fatal(e->loc, "call to consteval function '{}' is not a constant expression",
                  fn_display_name(e->fn));
        return e;
    }
    if (t->is_integer() || t->kind == TypeKind::Bool) {
        i64 v;
        if (const_eval(e, &v)) return int_lit(v, t, e->loc);
    } else if (t->is_float()) {
        f64 d;
        if (const_eval_float(e, &d)) {
            Expr* x = mk(ExprKind::Float, t, e->loc);
            x->fval = d;
            return x;
        }
    } else if (Vec<u8> img; t->is_class() && t->sd && t->is_aggregate() && !t->sd->polymorphic
               && t->sd->vbases.empty() && !e->args().empty()) {
        if (Vec<Var::Reloc> relocs; const_eval_data(e, t, img, &relocs)) {
            Var* g = constant_object(t, std::move(img), std::move(relocs), e->loc);
            Expr* res = un(ExprKind::Deref, t, e->args()[0]);
            return cast(bin(ExprKind::Assign, t, res, var_ref(g, e->loc)), void_type);
        }
    } else if (t->kind == TypeKind::Void && !contracts_.empty()) {
        if (i64 v; const_eval(comma(e, int_lit(0, int_type, e->loc)), &v) || !ce_hard_) return e;
    } else if (!strict || !t->is_aggregate() || const_eval_data(e, t, img)) {
        return e;
    }
    escalate();
    if (strict && ce_hard_) {
        explain_const_failure();
        fatal(e->loc, "call to consteval function '{}' is not a constant expression", fn_display_name(e->fn));
    }
    return e;
}

Vec<Expr*> Parser::pack_varargs(Vec<Expr*> args, usize fixed, SrcLoc loc) {
    usize extra = args.size() > fixed ? args.size() - fixed : 0;
    usize nslots = extra;
    for (usize j = 0; j < extra; ++j) {
        const Type* t = args[fixed + j]->ty;
        bool two = (is_sf(t) && t->size == 16) || is_i128(const_cast<Type*>(t));
        nslots += two;
#if FTLC_CUDA
        if (value_in_varargs(t) && !two && !is_sf(t) && !is_i128(const_cast<Type*>(t)))
            nslots += (t->size + 7) / 8 - (t->size != 0);
#else
        if (!cxx() && t->is_struct() && !two && !is_sf(t) && !is_i128(const_cast<Type*>(t))) nslots += (t->size + 7) / 8 - (t->size != 0);
#endif
        if (is_ld(t) || ((t->kind == TypeKind::Ptr || t->kind == TypeKind::Array) && t->base && is_ld(t->base)))
            ld_used_ = true;
    }
    Var* slots = new_temp(array(long_type, i64(nslots ? nslots : 1)), loc);
    bool effects = false;
    for (usize j = 0; j < extra; ++j) effects |= !is_pure(args[fixed + j]);
#if FTLC_CUDA
    bool reversed = args_right_to_left() && effects && !in_runtime();
#else
    bool reversed = target_args_right_to_left && effects && !in_runtime();
#endif
    Expr* all = nullptr;
    for (usize j = 0, at = 0; j < extra; ++j, ++at) {
        Expr *x = args[fixed + j], *seq = nullptr;
        Expr* slot = pun(index(var_ref(slots, loc), int_lit(i64(at), long_type), loc));
        if ((is_sf(x->ty) && x->ty->size == 16) || is_i128(x->ty)) {
            Expr* obj = materialize(rvalue(x));
            Expr* w = cast(addr_of(obj), ptr(long_type));
            Var* pw = new_temp(ptr(long_type), loc);
            seq = comma(seq, assign(var_ref(pw, loc), w));
            for (int h = 0; h < 2; ++h)
                seq = comma(
                    seq,
                    assign(
                        index(var_ref(slots, loc), int_lit(i64(at + h), long_type), loc),
                        index(var_ref(pw, loc), int_lit(h, long_type), loc)
                    )
                );
            ++at;
        } else if (x->ty->is_float()) {
            seq = comma(seq, assign(pun(deref(cast(addr_of(slot), ptr(double_type)), loc)), cast(x, double_type)));
        } else if (x->ty->is_scalar()) {
            seq = comma(seq, assign(slot, cast(x, long_type)));
#if FTLC_CUDA
        } else if (value_in_varargs(x->ty)) {
            Expr* place = deref(cast(addr_of(slot), ptr(x->ty)), loc);
            seq = comma(seq, cxx() ? copy_into(place, x, loc, true, InitKind::Copy) : assign(place, x));
#else
        } else if (x->ty->is_struct() && (x->ty->size <= 8 || !cxx())) {
            seq = comma(seq, assign(deref(cast(addr_of(slot), ptr(x->ty)), loc), x));
#endif
            if (x->ty->size > 8) at += (x->ty->size + 7) / 8 - 1;
        } else if (cxx() && x->ty->is_class()) {
            seq = comma(seq, assign(slot, cast(addr_of(materialize(x)), long_type)));
        } else {
            fatal(x->loc, "a variadic argument of type '{}' is not supported by FTLC yet",
                  Types::display(x->ty));
        }
        all = reversed ? comma(seq, all) : comma(all, seq);
    }
    args.resize(fixed);
    Expr* p = cast(decay(var_ref(slots, loc)), ptr(char_type));
    args.push_back(comma(all, p));
    return args;
}

Expr* Parser::ref_bind_addr(Expr* e, Type* rt) {
    if (comma_last(e)->bit_width) {
        if (rt && !rt->copy_in && !rt->rref && cxx() && !in_runtime()
            && ((rt->pcv | rt->base->cv) & (Type::cv_const | Type::cv_volatile)) != Type::cv_const)
            fatal(e->loc, "cannot bind bit-field to '{}'", Types::display(rt));
        Var* t = new_temp(e->ty, e->loc);
        e = comma(assign(var_ref(t, e->loc), e), var_ref(t, e->loc));
    }
    Type* bound = rt ? (rt->pcv ? Types::qual(rt->base, rt->pcv) : rt->base) : nullptr;
    if ((sanitize.checks & SanNull) && e->kind == ExprKind::Deref && e->a->ty->kind != TypeKind::Ref
        && e->a->kind != ExprKind::Call && cxx() && !in_runtime()) [[unlikely]] {
        Expr* p = mk(ExprKind::AddrOf, ptr(e->ty), e->loc);
        if (bound && same_type(Types::unqual(bound), Types::unqual(e->ty))) p->ty = ptr(bound);
        p->a = e;
        p->vec_elem = true;
        return p;
    }
    return addr_of(e);
}

Expr* Parser::partial_address(Expr* e) {
    Expr* r = mk(ExprKind::FuncRef, ptr(visible_func_type(e->fn)), e->loc);
    r->fn = e->fn;
    partial_refs_[r] = partial_refs_[e];
    return r;
}

Expr* Parser::addr_of(Expr* e) {
    if (!ld_used_ && is_ld(e->ty) && !in_runtime()) ld_used_ = true;
    if (e->kind == ExprKind::FuncRef)
#if FTLC_CUDA
        return template_refs_.contains(e->fn) || (cxx() && names_several(e))
#else
        return template_refs_.contains(e->fn) || overload_refs_.contains(e) || (cxx() && e->fn->next_overload)
#endif
                || mixed_refs_.contains(e)
            ? e
            : partial_refs_.contains(e) ? partial_address(e)
                                        : func_address(e->fn, e->loc);
    if (e->kind == ExprKind::Deref) {
        Expr* r = e->a;
        if (r->ty->kind == TypeKind::Ref || r->kind == ExprKind::Var) {
            r = mk(e->a->kind, e->a->ty, e->a->loc);
            *r = *e->a;
            if (r->ty->kind == TypeKind::Ref) r->ty = ptr(e->ty);
        }
        if (r->kind == ExprKind::Var) r->lv_comma = true;
        else if (r->is_lvalue()) r = un(ExprKind::Cast, r->ty, r);
        return r;
    }
    if (e->kind == ExprKind::Comma) return comma(e->a, addr_of(e->b));
    if (e->kind == ExprKind::Str) return un(ExprKind::AddrOf, ptr(e->ty), e);
    if (cxx() && e->kind == ExprKind::Cond && designates_lvalue(e->b) && designates_lvalue(e->c)
        && same_type(e->b->ty, e->c->ty) && e->ty->kind != TypeKind::Void && !comma_last(e->b)->bit_width
        && !comma_last(e->c)->bit_width) {
        Type* p = ptr(Types::qual(Types::unqual(e->b->ty), e->b->ty->cv | e->c->ty->cv));
        return select(p, e->a, cast(addr_of(e->b), p), cast(addr_of(e->c), p), e->loc);
    }
    if (cxx() && e->kind == ExprKind::PreInc && scalar_assign_lvalue(e))
        return comma(e, addr_of(e->a));
    if (cxx() && e->kind == ExprKind::PreInc && e->a && e->a->ty->is_scalar() && e->a->is_lvalue()
        && !(e->a->kind == ExprKind::Member && e->a->bit_width)) {
        Var* t = new_temp(ptr(e->a->ty), e->loc);
        Expr* at = bin(ExprKind::Assign, ptr(e->a->ty), var_ref(t, e->loc), addr_of(e->a));
        Expr* inc = un(ExprKind::PreInc, e->a->ty, un(ExprKind::Deref, e->a->ty, var_ref(t, e->loc)));
        inc->ival = e->ival;
        return comma(comma(at, inc), var_ref(t, e->loc));
    }
    if (cxx() && e->kind == ExprKind::Assign && (e->a->ty->is_scalar() || e->a->ty->is_class())
        && e->a->is_lvalue()
        && !(e->a->kind == ExprKind::Member && e->a->bit_width)) {
        Var* t = new_temp(ptr(e->a->ty), e->loc);
        Expr* at = bin(ExprKind::Assign, ptr(e->a->ty), var_ref(t, e->loc), addr_of(e->a));
        Expr* st = bin(ExprKind::Assign, e->a->ty, un(ExprKind::Deref, e->a->ty, var_ref(t, e->loc)), e->b);
        return comma(comma(at, st), var_ref(t, e->loc));
    }
    if (!cxx() && e->kind == ExprKind::Cast && e->moved) return e->a;
    if (Var* v = e->is_lvalue() ? nullptr : folded_object(e)) return addr_of(use_var(v, e->loc));
    if (!e->is_lvalue()) fatal(e->loc, "cannot take the address of an rvalue");
    mark_addr_taken(e);
    return un(ExprKind::AddrOf, !cxx() && c_const_obj(e) ? const_ptr(e->ty) : ptr(e->ty), e);
}

bool Parser::c_const_obj(const Expr* e) {
    auto clit = [](const Expr* x) { return x->kind == ExprKind::Comma && x->b->kind == ExprKind::Var && x->b->var->is_temp; };
    for (; e->kind == ExprKind::Member || clit(e); e = clit(e) ? e->b : e->a)
        if (e->kind == ExprKind::Member && e->a->ty->is_struct() && e->a->ty->sd)
            for (const Field& f : e->a->ty->sd->fields)
                if (f.is_const && f.offset == u32(e->ival) && f.ty == e->ty) return true;
    if (e->kind == ExprKind::Var) return e->var->is_const;
    return e->kind == ExprKind::Deref && e->a->ty->const_pointee;
}

static bool temp_var(const Expr* x) { return x->kind == ExprKind::Var && x->var && (x->var->prvalue || x->var->is_temp); }

bool Parser::is_lvalue_expr(Expr* e) const {
    const Var* dv = e->kind == ExprKind::Var || e->kind == ExprKind::Int ? e->var : nullptr;
    bool cond_gl = e->kind == ExprKind::Cond && lvalue_like(e->b) && lvalue_like(e->c) && same_type(e->b->ty, e->c->ty);
    u32 cond_xv = cond_gl ? comma_last(e->b)->xvalue + comma_last(e->c)->xvalue : 0;
    if (cond_xv == 1) return false;
    return lvalue_like(e) || (cond_gl && cond_xv == 0)
        || (!in_runtime() && designates_lvalue(e))
        || (!in_runtime() && (e->kind == ExprKind::Assign || e->kind == ExprKind::PreInc) && e->a
            && e->a->kind == ExprKind::Member && e->a->bit_width)
        || (e->kind == ExprKind::Int && dv && !in_runtime())
        || comma_last(e)->kind == ExprKind::Str;
}

bool Parser::designates_lvalue(Expr* e) const {
    if (e->is_lvalue()) return true;
    if (!cxx()) return false;
    switch (e->kind) {
        case ExprKind::Assign:
            if (e->a && e->a->ty->is_class() && e->a->is_lvalue()) return true;
            [[fallthrough]];
        case ExprKind::PreInc:
            return e->a && e->a->ty->is_scalar() && e->a->is_lvalue()
                && !(e->a->kind == ExprKind::Member && e->a->bit_width) && e->a->ty->kind != TypeKind::Ref;
        case ExprKind::Comma: return e->b && e->b->ty->kind != TypeKind::Void && designates_lvalue(e->b);
        case ExprKind::Cond:
            return e->ty->kind != TypeKind::Void && designates_lvalue(e->b) && designates_lvalue(e->c)
                && same_type(Types::unqual(e->b->ty), Types::unqual(e->c->ty)) && !comma_last(e->b)->bit_width
                && !comma_last(e->c)->bit_width && !comma_last(e->b)->xvalue && !comma_last(e->c)->xvalue
                && !temp_var(comma_last(e->b)) && !temp_var(comma_last(e->c));
        default: return false;
    }
}

Expr* Parser::lvalue_node(Expr* e) {
    if (e->is_lvalue() || !designates_lvalue(e)) return e;
    return un(ExprKind::Deref, e->ty, addr_of(e));
}

bool Parser::scalar_assign_lvalue(Expr* e) const {
    if (!cxx() || !e->a || !e->a->ty->is_scalar() || !e->a->is_lvalue()) return false;
    if (e->a->kind == ExprKind::Member && e->a->bit_width) return false;
    if (e->kind == ExprKind::Assign) return true;
    return e->kind == ExprKind::PreInc && is_simple_lvalue(e->a);
}

bool Parser::decltype_in_parens() const {
    for (usize k = pos_, d = 0; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::LParen) ++d;
        else if (t == Tok::RParen && d-- == 0) return false;
        else if (t == Tok::KwSizeof || (t == Tok::Ident && (toks_[k].sym == S_decltype || toks_[k].sym == S_alignof)))
            return true;
    }
    return false;
}

void Parser::mark_addr_taken(Expr* e) {
    while (e && e->kind == ExprKind::Member) e = e->a;
    if (e && e->kind == ExprKind::Var) e->var->addr_taken = true;
}

Expr* Parser::guarded_count(Expr* n, i64 esz, SrcLoc loc) {
    if (!new_may_throw() || in_runtime()) return n;
    if (n->kind == ExprKind::Int && n->ival >= 0 && n->ival <= (i64{1} << 30) / (esz > 0 ? esz : 1)) return n;
    Var* t = new_temp(long_type, loc);
    return comma(comma(assign(var_ref(t, loc), n), lib_call(HookId::lib_alloc_guard, {var_ref(t, loc), int_lit(esz, long_type)}, loc)),
                 var_ref(t, loc));
}

Expr* Parser::str_len_checked(Expr* n, Expr* cur, const char* what, SrcLoc loc) {
    if (n->kind == ExprKind::Int && n->ival >= 0 && n->ival <= (i64{1} << 30)
        && (!cur || (cur->kind == ExprKind::Int && cur->ival <= INT64_MAX - (i64{1} << 30))))
        return n;
    const Entry* e = lookup(interner().intern("__ftl_str_len_check"));
    if (!e || e->kind != EntryKind::Func) return n;
    return call_func(static_cast<Func*>(e->p), {cast(n, ulong_type), cur ? cast(cur, ulong_type) : int_lit(0, ulong_type, loc),
                     decay(str_literal(what, loc))}, loc);
}

Var* Parser::new_temp(Type* ty, SrcLoc loc) {
    static const u32 tmp_sym = interner().intern("__tmp");
    Var* v = new_var(tmp_sym, ty);
    v->is_temp = true;
    v->loc = loc;
    if (!fn_ && temp_fn_on_demand_) fn_ = global_init_func();
    if (temp_probe_ && fn_ == temp_probe_fn_) {
        temp_probed_ = true;
        return v;
    }
    if (!fn_ && decltype_depth_) return v;
    if (!fn_) fatal(loc, "global initializer is not a compile-time constant");
    fn_->locals.push_back(v);
    return v;
}

int Parser::narrows(Expr* x, const Type* to) {
    const Type* from = x->ty;
    if (to->kind == TypeKind::Bool && cxx() && (from->kind == TypeKind::Ptr || from->kind == TypeKind::Array) && !from->nullp)
        return 1;
    bool user = false;
    if (cxx() && from->is_struct() && !is_sf(from) && !is_i128(const_cast<Type*>(from)) && to->is_arith()
        && !to->is_enum && (!in_runtime() || sfinae_)) {
        if (has_member_templates_in(const_cast<Type*>(from))) return 0;
        const Type* r = nullptr;
        for (Func* m : method_index(from->sd)->conversions) {
            const Type* t = Types::unqual(unref(m->ty->base));
            if (same_type(const_cast<Type*>(t), const_cast<Type*>(to))) return 0;
            if (m->is_explicit || !t->is_arith()) continue;
            r = r && !same_type(const_cast<Type*>(r), const_cast<Type*>(t)) ? from : t;
        }
        if (!r || r == from) return 0;
        from = r, user = true;
    }
    auto num = [&](const Type* t, bool& fl, bool& uns) -> u32 {
        if (is_sf(t) || is_i128(const_cast<Type*>(t)))
            return fl = is_sf(t), uns = !fl && i128_unsigned(const_cast<Type*>(t)), t->size;
        return t->is_arith() && !t->is_enum ? (fl = t->is_float(), uns = t->is_unsigned(), t->size) : 0;
    };
    bool ffl = false, funs = false, tfl = false, tuns = false;
    u32 fsz = from->is_enum && from->is_arith() ? from->size : num(from, ffl, funs), tsz = num(to, tfl, tuns);
    if (from->is_enum) funs = from->is_unsigned();
    if (!fsz || !tsz || (from->is_enum && scoped_enum(Types::unqual(x->ty)))
        || (from->kind == TypeKind::Bool && !tfl))
        return 0;
    bool to_bool = to->kind == TypeKind::Bool;
    bool may = ffl ? !tfl || (is_sf(from) || is_sf(to) ? !same_sf(from, to) && float_rank(to) <= float_rank(from) : tsz < fsz)
                   : tfl || tsz < fsz || to_bool || (tsz == fsz && tuns != funs) || (tsz > fsz && tuns && !funs);
    if (!may || user) return may;
    if (ffl && tfl && (is_sf(from) || is_sf(to))) {
        Override inf_too(rt_folding_, true);
        Expr* v = cast(x, const_cast<Type*>(to));
        if (!is_sf(to)) {
            ConstVal c = const_value(v);
            return c.kind != ConstVal::Float ? 1 : std::isinf(c.f) ? 2 : 0;
        }
        Vec<u8> img;
        if (!const_eval_data(v, const_cast<Type*>(to), img)) return 1;
        img.resize(16);
        SfBits b, inf = sf_inf(sf_format(to));
        std::memcpy(&b, img.data(), 16);
        (tsz == 16 ? b.hi : b.lo) &= ~(u64{1} << (tsz == 16 && is_ld(to) ? 15 : tsz == 16 ? 63 : tsz * 8 - 1));
        return b.lo == inf.lo && b.hi == inf.hi ? 2 : 0;
    }
    if (fsz == 16 && (ffl || tsz == 16)) return may;
    f64 d = 0;
    i64 iv = 0;
    bool is_f = x->kind == ExprKind::Float, neg = false;
    u64 mhi = 0, mlo = 0;
    if (fsz == 16) {
        Vec<u64> l;
        if (Vec<u8> img; !bigint_const_limbs(x, const_cast<Type*>(from), &l)) {
            if (!const_eval_data(x, const_cast<Type*>(from), img) || img.size() != 16) return 1;
            l = {0, 0};
            std::memcpy(l.data(), img.data(), 16);
        }
        if (l.size() < 2) return 1;
        neg = !funs && (l[1] >> 63);
        mlo = neg ? 0 - l[0] : l[0];
        mhi = neg ? ~l[1] + (l[0] == 0) : l[1];
        if (!to->is_float() && (mhi || (neg && mlo > (u64{1} << 63)))) return 2;
        iv = neg ? i64(0 - mlo) : i64(mlo);
    } else {
        if (x->kind == ExprKind::Int) iv = x->ival;
        else if (is_f) d = x->fval;
        else if (ConstVal c = const_value(x); c.kind == ConstVal::Int) iv = c.i;
        else if (c.kind == ConstVal::Float) is_f = true, d = c.f;
        else return 1;
        if (is_f) return !to->is_float() || !(d != d || std::isfinite(f64(f32(d)))) ? 2 : 0;
        neg = !from->is_unsigned() && iv < 0;
        mlo = neg ? 0 - u64(iv) : u64(iv);
    }
    u64 u = u64(iv);
    bool fits;
    if (tfl) {
        int p = is_sf(to) ? sf_format(to).p : to->size == 4 ? 24 : 53;
        bool inf = p == 11 && (mhi || mlo >> 16);
        while ((mlo | mhi) && !(mlo & 1)) mlo = mlo >> 1 | mhi << 63, mhi >>= 1;
        fits = !inf && (p >= 64 || (!mhi && mlo >> p == 0));
    } else if (to_bool) {
        fits = !neg && u <= 1;
    } else if (u32 bits = to->size * 8; tuns) {
        fits = !neg && (bits >= 64 || u >> bits == 0);
    } else {
        fits = neg ? bits >= 64 || iv >= -(i64{1} << (bits - 1)) : bits > 64 || u >> (bits - 1) == 0;
    }
    return fits ? 0 : 2;
}

void Parser::paren_array_elems(Type* ty, Expr* list) {
    if (ty->kind != TypeKind::Array || !ty->base->is_arith() || ty->base->kind == TypeKind::Bool) return;
    for (Expr*& x : list->args())
        if (x->kind != ExprKind::InitList && x->ty->is_arith() && x->ty->kind != TypeKind::Bool && !is_dependent(x->ty))
            x = cast(rvalue(x), ty->base);
}

void Parser::ref_array_elems(Type* ty, Expr* init) {
    if (ty->kind == TypeKind::Ref && ty->base->kind == TypeKind::Array && init && init->kind == ExprKind::InitList
        && init->lv_comma)
        paren_array_elems(ty->base, init);
}

Type* Parser::bound_array(Type* at, Expr* init) {
    if (at->kind != TypeKind::Array || at->count >= 0 || !init || init->kind != ExprKind::InitList) return at;
    return complete_array(at, init);
}

void Parser::brace_narrowing(Expr* x, const Type* to) {
    if (x->ty == to) return;
    if (x->ty->is_enum) check_scoped_from(x, const_cast<Type*>(to));
    if (x->ty->kind == TypeKind::Ptr && x->ty->nullp && to->is_arith() && !to->mem_of && to->kind != TypeKind::Bool && cxx()
        && !in_runtime() && x->kind != ExprKind::InitList) {
        if (sfinae_fails()) return;
        fatal(x->loc, "cannot convert 'std::nullptr_t' to '{}' in initialization", Types::display(to));
    }
    if (u64 v = u64(x->ival); x->kind == ExprKind::Int && v < 256
        && (v < 2 || (to->kind != TypeKind::Bool && (v < 128 || to->size > 1 || to->kind == TypeKind::UChar))))
        return;
    if (cxx() && !in_pattern_ && x->kind != ExprKind::InitList) brace_narrowing_check(x, to);
}

__attribute__((noinline)) void Parser::brace_narrowing_check(Expr* x, const Type* to) {
    int n = ics_list_probe_ ? 0 : narrows(x, to);
    if (n && in_runtime() && !sfinae_) return;
    if (n == 2 && !sfinae_ && to->size == 1 && to->kind != TypeKind::Bool && x->kind == ExprKind::Int && x->ival >= 0
        && x->ival <= 255)
        n = 0;
#if FTLC_CUDA
    if (n == 2 && Cuda::on() && fn_ && !in_runtime()) [[unlikely]] {
        const u8 side = Cuda::side_of(fn_);
        if (side && !(side & Cuda::HostSide)) n = 1;
    }
#endif
    if (n && sfinae_) sfinae_fail_ = true;
#if FTLC_CUDA
    else if (n == 2 && warn_refused(Warn::Narrowing)) return;
#endif
    else if (n == 2)
        fatal(x->loc, "narrowing conversion of a constant from '{}' to '{}' in a braced initializer",
              Types::display(x->ty), Types::display(to));
    else if (n == 1 && warn_on(Warn::Narrowing) && !bit_field_fits(x, to))
        warning(Warn::Narrowing, x->loc, "narrowing conversion from '{}' to '{}' in a braced initializer",
                Types::display(x->ty), Types::display(to));
}

[[gnu::noinline]] Expr* Parser::decay_slow(Expr* e) {
#if FTLC_CUDA
    if (e->kind == ExprKind::FuncRef) {
        const bool open = template_refs_.contains(e->fn) || (overload_refs_.contains(e) && names_several(e));
        return open ? e : func_address(e->fn, e->loc);
    }
#else
    if (e->kind == ExprKind::FuncRef)
        return template_refs_.contains(e->fn) || overload_refs_.contains(e) ? e : func_address(e->fn, e->loc);
#endif
    if (e->kind == ExprKind::Deref && e->ty->kind == TypeKind::Func) return addr_of(e);
    if (e->ty->kind == TypeKind::Array) {
        mark_addr_taken(e);
        Type* et = e->ty->base;
        if (!cxx() && c_const_obj(e)) return un(ExprKind::AddrOf, const_ptr(et), e);
        u8 cv = cxx() && obj_vol(e) ? Type::cv_volatile : 0;
        if (cxx() && !in_runtime() && obj_const(e)) cv |= Type::cv_const;
        return un(ExprKind::AddrOf, ptr(cv ? Types::qual(et, et->cv | cv) : et), e);
    }
    return e;
}

bool Parser::distinct_pointees(Type* a, Type* b) {
    if (!cxx() || (in_template_code() && !(soft_depth > 0 && !in_pattern_))) return false;
    auto plain = [](Type* t) { return t->kind == TypeKind::Ptr && !t->nullp && !t->mem_of && t->base; };
    a = Types::unqual(a), b = Types::unqual(b);
    if (!plain(a) || !plain(b)) return false;
    do a = Types::unqual(a->base), b = Types::unqual(b->base);
    while (plain(a) && plain(b));
    while (a->kind == TypeKind::Array && b->kind == TypeKind::Array && a->count == b->count)
        a = Types::unqual(a->base), b = Types::unqual(b->base);
    if (a->kind == TypeKind::Void || b->kind == TypeKind::Void || a->kind == TypeKind::Func || b->kind == TypeKind::Func
        || is_dependent(a) || is_dependent(b))
        return false;
    return !same_type(a, b);
}

#if defined(__clang__)
template <class F>
u64 flag_mask(F set) {
    TypeFlags f{};
    f.kind = TypeKind{};
    set(f);
    u64 w;
    std::memcpy(&w, &f, sizeof w);
    return w;
}
const u64 enum_flag = flag_mask([](TypeFlags& f) { f.is_enum = true; });
const u64 same_type_flags = flag_mask([](TypeFlags& f) {
    f.kind = TypeKind{0xff}, f.pcv = 3, f.mref = 3, f.alt = 3, f.chr = 7, f.bitw = 0xffff;
});
#else
template <class F>
consteval u64 flag_mask(F set) {
    TypeFlags f{};
    f.kind = TypeKind{};
    set(f);
    return std::bit_cast<u64>(f);
}
constexpr u64 enum_flag = flag_mask([](TypeFlags& f) { f.is_enum = true; });
constexpr u64 same_type_flags = flag_mask([](TypeFlags& f) {
    f.kind = TypeKind{0xff}, f.pcv = 3, f.mref = 3, f.alt = 3, f.chr = 7, f.bitw = 0xffff;
});
#endif
bool Parser::same_type(Type* a, Type* b) {
    if (a == b) return true;
    a = Types::unqual(a), b = Types::unqual(b);
    if (a == b) return true;
    if (u64 x = a->word(), y = b->word(); ((x ^ y) & same_type_flags) | ((x | y) & enum_flag)) return false;
    if (a->mem_of != b->mem_of) {
        if (!a->mem_of || !b->mem_of || a->mem_of->sd != b->mem_of->sd) return false;
        if (a->kind != TypeKind::Ptr && !same_type_cv(a->base, b->base)) return false;
    } else if (a->mem_of && a->kind != TypeKind::Ptr && !same_type_cv(a->base, b->base)) {
        return false;
    }
    if (a->kind == TypeKind::Ptr) return a->nullp == b->nullp && same_type(a->base, b->base);
    if (a->kind == TypeKind::Struct)
        return a->sd == b->sd || (a->is_vector() && b->is_vector() && same_type(a->base, b->base))
            || (a->is_string() && b->is_string());
    if (a->kind == TypeKind::Func)
        return a->nx == b->nx && a->fn_const == b->fn_const && a->fn_vol == b->fn_vol && same_signature(a, b) && same_type(a->base, b->base);
    if (a->kind == TypeKind::Array) return a->count == b->count && same_type_cv(a->base, b->base);
    if (a->kind == TypeKind::Ref) return a->rref == b->rref && a->copy_in == b->copy_in && same_type(a->base, b->base);
    return a->is_arith();
}

bool Parser::same_type_exact(Type* a, Type* b) {
    if (!same_type_cv(a, b)) return false;
    while ((a->kind == TypeKind::Ptr || a->kind == TypeKind::Ref) && a->base && !a->mem_of) a = a->base, b = b->base;
    if (a->kind != TypeKind::Func) return true;
    auto referent_cv = [](const Type* p) { return (p->pcv | p->base->cv) & (Type::cv_const | Type::cv_volatile); };
    for (usize i = 0; i < a->params.size(); ++i)
        if (Type *x = a->params[i], *y = b->params[i]; x->kind == TypeKind::Ref && !x->copy_in && referent_cv(x) != referent_cv(y))
            return false;
    return true;
}

bool Parser::same_or_drops_nx(Type* from, Type* to) {
    if (same_type(from, to)) return true;
    if (from->kind == TypeKind::Ptr && to->kind == TypeKind::Ptr) {
        if (from->pcv != to->pcv || from->mref != to->mref || from->nullp || to->nullp || !from->mem_of != !to->mem_of)
            return false;
        from = from->base, to = to->base;
    }
    if (from->kind != TypeKind::Func || to->kind != TypeKind::Func || !from->nx || to->nx) return false;
    Type plain = *from;
    plain.nx = false;
    return same_type(&plain, to);
}

bool Parser::same_but_pcv(Type* a, Type* b) {
    if (!a->mem_of || !b->mem_of || a->pcv == b->pcv || a->kind != TypeKind::Ptr) return false;
    Type t = *a;
    t.pcv = b->pcv;
    return same_type(&t, b);
}

bool Parser::similar_ptr(Type* a, Type* b) {
    if (a->kind != TypeKind::Ptr || b->kind != TypeKind::Ptr) return false;
    while (a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr && !a->nullp && !b->nullp && !a->mem_of
           && !b->mem_of)
        a = a->base, b = b->base;
    if (a->kind == TypeKind::Array && b->kind == TypeKind::Array) {
        if (b->count == Type::unknown_count) a = a->base, b = b->base;
        while (a->kind == TypeKind::Array && b->kind == TypeKind::Array && a->count == b->count)
            a = a->base, b = b->base;
        a = Types::unqual(a), b = Types::unqual(b);
        return a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr ? similar_ptr(a, b) : same_type(a, b);
    }
    if (a->mem_of && b->mem_of && a->kind != TypeKind::Ptr && a->kind == b->kind && a->mem_of->sd == b->mem_of->sd)
        return same_type(Types::unqual(a->base), Types::unqual(b->base));
    return same_type(a, b);
}

const char* Parser::op_name(ExprKind op) {
    switch (op) {
        case ExprKind::Add:    return "operator+";  case ExprKind::Sub:    return "operator-";
        case ExprKind::Mul:    return "operator*";  case ExprKind::Div:    return "operator/";
        case ExprKind::Rem:    return "operator%";  case ExprKind::Shl:    return "operator<<";
        case ExprKind::Shr:    return "operator>>"; case ExprKind::BitAnd: return "operator&";
        case ExprKind::BitOr:  return "operator|";  case ExprKind::BitXor: return "operator^";
        case ExprKind::Eq:     return "operator=="; case ExprKind::Ne:     return "operator!=";
        case ExprKind::Lt:     return "operator<";  case ExprKind::Le:     return "operator<=";
        case ExprKind::Gt:     return "operator>";  case ExprKind::Ge:     return "operator>=";
        case ExprKind::LogAnd: return "operator&&"; case ExprKind::LogOr:  return "operator||";
        default: return "operator?";
    }
}

bool Parser::trivial_temp_type(Type* t) {
    if (!trivial_copy_type(t)) return false;
    if (!t->is_struct() || !t->sd) return true;
    return !(t->sd->sm.del(SmCopyCtor) && (t->sd->sm.del(SmMoveCtor) || !trivial_special_type(t, 2)))
        && !elem_needs_dtor(t);
}

Expr* Parser::construct_element(Type* et, Expr* el, Expr* a, SrcLoc loc) {
    if (a->kind == ExprKind::InitList) {
        Expr* c = has_user_ctor(et) || is_init_list(et) ? list_init(et, el, a, loc, InitKind::CopyList) : nullptr;
        return c ? c : aggregate_init(el, a);
    }
    if (Expr* m = elide_into(el, a)) return m;
    Vec<Expr*> one{a};
    Expr* c = construct(et, el, one, loc, InitKind::Copy);
    if (!c && a->ty->kind == TypeKind::Array && et->is_struct() && et->sd->user_class && cxx() && !in_runtime())
        fatal(a->loc, "cannot convert '{}' to '{}' in initialization", Types::display(a->ty), Types::display(et));
    return c ? c : copy_into(el, a, loc, true);
}

Expr* Parser::elide_into(Expr* dst, Expr* src) {
    if (!(src->kind == ExprKind::Comma && src->b->kind == ExprKind::Var && src->b->var->prvalue
          && src->b->ty->is_class() && dst->ty->is_class() && src->b->ty->sd == dst->ty->sd))
        return nullptr;
    src->b->var->no_dtor = true;
    if (cxx() && !src->b->var->alias && dst->is_lvalue() && !trivial_temp_type(dst->ty)) {
        Var* tv = src->b->var;
        Var* at = new_temp(ptr(dst->ty), dst->loc);
        tv->at_ptr = at;
        Expr* set = assign(var_ref(at, dst->loc), addr_of(dst));
        if (dst->ty->needs_zero_init())
            set = comma(
                set,
                rt_call(
                    "memset",
                    {cast(var_ref(at, dst->loc), ptr(void_type)), int_lit(0, int_type),
                     int_lit(dst->ty->size, long_type)},
                    dst->loc
                )
            );
        return comma(comma(set, src), un(ExprKind::Deref, dst->ty, var_ref(at, dst->loc)));
    }
    Expr* mv = comma(src, bin(ExprKind::Assign, dst->ty, dst, src->b));
    if (cxx() && dst->ty->needs_zero_init())
        mv = comma(comma(mv, zero_bytes(var_ref(src->b->var, dst->loc), dst->loc)), dst);
    return mv;
}

Expr* Parser::same_class_prvalue(Type* ty, const Vec<Expr*>& args, bool braced) {
    if (!cxx() || args.size() != 1 || !ty->is_class() || !ty->sd) return nullptr;
    Expr* a = args[0];
    if (a->xvalue || a->kind != ExprKind::Comma || a->b->kind != ExprKind::Var || a->b->xvalue
        || !a->b->var->prvalue || !a->b->ty->is_class() || a->b->ty->sd != ty->sd)
        return nullptr;
    if (braced)
        for (Func* m : ty->sd->methods)
            if (m->is_ctor && m->ty->params.size() > m->hidden) {
                Type* p = unref(m->ty->params[m->hidden]);
                if (is_init_list(p)) {
                    Type* et = p->sd->bindings.empty() ? nullptr : p->sd->bindings[0].second.ty;
                    if (!et || !et->is_scalar() || !method_index(ty->sd)->conversions.empty()) return nullptr;
                }
            }
    return a;
}

Expr* Parser::steal_owning(Expr* x, SrcLoc loc) {
    Type* ty = x->ty;
    Var* px = new_temp(ptr(ty), loc);
    Var* t = prvalue_temp(ty, loc);
    Expr* seq = assign(var_ref(px, loc), addr_of(x));
    for (u32 off = 0; off < ty->size; off += 8) {
        Expr* src = member(deref(var_ref(px, loc), loc), off, long_type);
        seq = comma(seq, assign(member(var_ref(t, loc), off, long_type), src));
        seq = comma(seq, assign(member(deref(var_ref(px, loc), loc), off, long_type), int_lit(0, long_type, loc)));
    }
    temp_dtor(t);
    Expr* r = comma(seq, var_ref(t, loc));
    r->xvalue = true;
    return r;
}

bool Parser::is_rvalue(Expr* e) const {
    if (e->xvalue) return true;
    Expr* last = comma_last(e);
    if (last->xvalue) return true;
    if (last->kind == ExprKind::Var && (last->var->prvalue || last->var->name == S_this)) return true;
    if (last->kind == ExprKind::Int && last->var) return false;
    if (last->kind == ExprKind::Cond && (is_rvalue(last->b) || is_rvalue(last->c))) return true;
    return !designates_lvalue(last);
}

bool Parser::vec_mask_to(Type* to, const Expr* e) const {
    return is_gnu_vector(to) && is_gnu_vector(e->ty) && to->sd != e->ty->sd && to->size == e->ty->size
        && vec_masks_.contains(e);
}

bool Parser::is_cxx_gvec(Type* t) const {
    t = t ? unqual(t) : t;
    return t && t->is_struct() && t->sd && t->sd->tmpl && t->sd->tmpl->name == S___ftl_gvec;
}

static void check_vector_shape(const Type* elem, i64 bytes, SrcLoc loc) {
#if FTLC_CUDA
    const u32 name = elem->is_struct() && elem->sd ? elem->sd->name : 0;
    const bool wide = name == S___ftl_i128 || name == S___ftl_u128 || name == S___ftl_ld;
#else
    bool wide = elem->is_struct() && elem->sd && (elem->sd->name == S___ftl_i128 || elem->sd->name == S___ftl_u128);
#endif
    if ((!elem->is_arith() && !wide) || elem->size == 0)
        fatal(loc, "invalid vector type: the element is not arithmetic");
    if (bytes <= 0 || bytes > UINT32_MAX) fatal(loc, "invalid vector size %lld", static_cast<long long>(bytes));
    if (bytes % elem->size) fatal(loc, "vector size %lld is not a multiple of the element size %lld",
                                  static_cast<long long>(bytes), static_cast<long long>(elem->size));
    if (bytes & (bytes - 1)) fatal(loc, "number of vector elements %lld is not a power of 2",
                                   static_cast<long long>(bytes / elem->size));
}

Type* Parser::cxx_gvec(Type* elem, i64 bytes, SrcLoc loc) {
    if (bytes == dependent_vector_bytes && in_pattern_) return dep_type();
    check_vector_shape(elem, bytes, loc);
    prog_.gnu_vectors = true;
    const Entry* e = lookup_q(qual_std, S___ftl_gvec);
    if (!e || e->kind != EntryKind::Template) return gnu_vector(elem, bytes, loc);
    Type* t = instantiate_class(static_cast<TemplateDef*>(e->p), {TArg{elem, 0}, TArg{nullptr, bytes}});
    complete_lazy(t);
    return t;
}

bool Parser::vec_shape(Type* t, Type*& elem, i64& n) {
    t = unqual(t);
    if (is_gnu_vector(t)) {
        elem = t->base;
        n = t->count;
        return true;
    }
    if (!is_cxx_gvec(t)) return false;
    complete_lazy(t);
    if (t->sd->fields.empty() || t->sd->fields[0].ty->kind != TypeKind::Array) return false;
    elem = t->sd->fields[0].ty->base;
    n = t->sd->fields[0].ty->count;
    return true;
}

Type* Parser::gnu_vector(Type* elem, i64 bytes, SrcLoc loc) {
    if (bytes == dependent_vector_bytes && in_pattern_) return dep_type();
    check_vector_shape(elem, bytes, loc);
    prog_.gnu_vectors = true;
    String key = Types::str(elem) + "," + std::to_string(bytes);
    Type*& t = gnu_vector_types_[key];
    if (t) return t;
    t = arena().make<Type>();
    t->kind = TypeKind::Struct;
    t->size = u32(bytes);
    t->align = u32(min<i64>(bytes, 64));
    t->base = elem;
    t->count = bytes / elem->size;
    t->sd = arena().make<StructDef>();
    t->sd->name = interner().intern("__vector(" + key + ")");
    t->sd->fields.push_back({interner().intern("__ftl_vlanes"), array(elem, t->count), 0, nullptr});
    mark_member_name(t->sd->fields.back().name);
    t->sd->complete = true;
    t->sd->dtor_checked = true;
    gnu_vectors_.insert(t->sd);
    return t;
}

bool Parser::vec_differs_in_sign(Type* a, Type* b) const {
    return is_gnu_vector(a) && is_gnu_vector(b) && a->sd != b->sd && a->count == b->count
        && a->base->is_integer() && b->base->is_integer() && a->base->size == b->base->size;
}

bool Parser::is_vector_like(Type* t) const {
    if (is_gnu_vector(t)) return true;
    return t->is_struct() && !t->sd->user_class && (t->size == 16 || t->size == 32 || t->size == 64)
        && interner().name(t->sd->name).starts_with("__m");
}

Expr* Parser::vec_shuffle(bool fixed, const Vec<Expr*>& a, SrcLoc loc) {
    Type* elem = nullptr;
    i64 n = 0;
    if (a.size() < 2 || a.size() > (fixed ? 66u : 3u) || !vec_shape(a[0]->ty, elem, n) || (fixed && a.size() < 3))
        fatal(loc, "invalid vector shuffle operands");
    Type* vt = unqual(a[0]->ty);
    Expr* seq = nullptr;
    auto temp = [&](Expr* x, Type*& lanes) {
        i64 k = 0;
        if (!vec_shape(x->ty, lanes, k)) fatal(loc, "invalid vector shuffle operands");
        if (k != n) {
            if (fixed) fatal_unsupported(loc, Unsupported::shufflevector_lengths);
            fatal(loc, "invalid vector shuffle operands");
        }
        Type* t = unqual(x->ty);
        Var* v = new_temp(t, loc);
        seq = comma(seq, bin(ExprKind::Assign, t, var_ref(v, loc), x));
        return v;
    };
    Type* lanes = nullptr;
    Var* x = temp(a[0], lanes);
    bool two = fixed || a.size() == 3;
    Var* y = two ? temp(a[1], lanes) : x;
    if (fixed) {
        i64 k = i64(a.size()) - 2;
        Type* rt = k == n ? vt : vec_like(vt, elem, k * elem->size, loc);
        if (k == n) {
            Vec<i64> idx;
            for (i64 i = 0; i < k; ++i) idx.push_back(const_int(a[usize(i) + 2]));
            if (std::ranges::all_of(idx, [&](i64 i) { return i < 2 * n; }))
                if (Expr* r = vec_shuffle_op(x, y, idx, elem, loc)) return comma(seq, r);
        }
        Var* out = new_temp(rt, loc);
        for (i64 i = 0; i < k; ++i) {
            i64 idx = const_int(a[usize(i) + 2]);
            if (idx >= 2 * n) fatal(loc, "vector shuffle index out of range");
            Expr* lane =
                idx < 0 ? cast(int_lit(0, int_type, loc), elem) : vec_lane(idx < n ? x : y, idx % n, loc);
            seq = comma(seq, assign(vec_lane(out, i, loc), lane));
        }
        return comma(seq, var_ref(out, loc));
    }
    Type* mlanes = nullptr;
    Var* m = temp(a.back(), mlanes);
    if (!mlanes->is_integer()) fatal(loc, "a vector shuffle mask must have integer elements");
    Var* out = new_temp(vt, loc);
    for (i64 i = 0; i < n; ++i) {
        auto idx = [&](i64 mask) {
            return binary(
                ExprKind::BitAnd, cast(rvalue(vec_lane(m, i, loc)), long_type), int_lit(mask, long_type, loc), loc
            );
        };
        Expr* lane = rvalue(index(vec_lanes(var_ref(x, loc)), idx(n - 1), loc));
        if (two) {
            lane = cond_of({elem, binary(ExprKind::Lt, idx(2 * n - 1), int_lit(n, long_type, loc), loc), lane,
                rvalue(index(vec_lanes(var_ref(y, loc)), idx(n - 1), loc))}, loc);
        }
        seq = comma(seq, assign(vec_lane(out, i, loc), lane));
    }
    return comma(seq, var_ref(out, loc));
}

static bool one_shuffle(const Vec<i64>& idx, i64 n, i64 es, bool fp, i64& enc, i64& ops) {
    using namespace IR;
    const i64 per = 16 / es, blocks = n / per;
    auto all = [&](auto want) {
        for (i64 k = 0; k < n; ++k)
            if (idx[k] >= 0 && idx[k] != want(k)) return false;
        return true;
    };
    const int li = es == 1 ? 0 : es == 2 ? 1 : es == 4 ? 2 : 3;
    for (ops = 0; ops < 4; ++ops) {
        const i64 a = ops & 1 ? n : 0, b = ops & 2 ? n : 0;
        for (int hi = 0; hi < 2; ++hi)
            if (all([&](i64 k) { return k / per * per + k % per / 2 + (hi ? per / 2 : 0) + (k & 1 ? b : a); })) {
                static const u8 lo[4] = {0x60, 0x61, 0x62, 0x6C}, up[4] = {0x68, 0x69, 0x6A, 0x6D};
                enc = fp && li >= 2 ? (hi ? 0x15 : 0x14) | (li == 2 ? 3 << vop_prefix_shift : 0) : (hi ? up : lo)[li];
                return true;
            }
        if (li >= 2) {
            i64 imm = 0;
            bool ok = true;
            for (i64 k = 0; k < n && ok; ++k) {
                if (idx[k] < 0) continue;
                const i64 j = k % per, i = idx[k] - (j < per / 2 ? a : b) - k / per * per;
                ok = i >= 0 && i < per;
                if (li == 3) imm |= (i & 1) << k;
                else if (k < per || idx[j] < 0) imm |= (i & 3) << 2 * j;
                else ok &= (imm >> 2 * j & 3) == i;
            }
            if (ok) {
                if (li == 2 && a == b && !fp) enc = 0x70 | vop_unary | vop_has_imm | imm << vop_imm_shift;
                else enc = 0xC6 | (li == 2 ? 3 << vop_prefix_shift : 0) | vop_has_imm | imm << vop_imm_shift;
                return true;
            }
        }
        for (i64 by = 1; by < per; ++by)
            if (all([&](i64 k) { return k % per + by < per ? k + by + b : k + by - per + a; })) {
                enc = 0x0F | 2 << vop_map_shift | vop_has_imm | by * es << vop_imm_shift;
                return true;
            }
    }
    ops = 2;
    if (es >= 4) {
        i64 imm = 0;
        bool ok = true;
        for (i64 k = 0; k < n; ++k) {
            ok &= idx[k] < 0 || idx[k] % n == k;
            if (idx[k] >= n) imm |= es == 4 ? i64{1} << k : i64{3} << 2 * k;
        }
        if (ok) {
            enc = 0x02 | 2 << vop_map_shift | vop_has_imm | imm << vop_imm_shift | vop_vex;
            return true;
        }
    }
    if (blocks == 2) {
        i64 from[2] = {-1, -1};
        bool ok = true;
        for (i64 k = 0; k < n && ok; ++k) {
            if (idx[k] < 0) continue;
            i64& f = from[k / per];
            ok = idx[k] % per == k % per && (f < 0 || f == idx[k] / per);
            f = idx[k] / per;
        }
        if (ok) {
            for (i64& f : from) f = max(f, i64{0});
            enc = 0x46 | 2 << vop_map_shift | vop_has_imm | (from[0] | from[1] << 4) << vop_imm_shift;
            return true;
        }
        if (es == 8 && std::ranges::all_of(idx, [&](i64 i) { return i < n; })) {
            i64 imm = 0;
            for (i64 k = 0; k < n; ++k) imm |= (idx[k] < 0 ? 0 : idx[k]) << 2 * k;
            enc = 0x00 | 2 << vop_map_shift | vop_w | vop_unary | vop_has_imm | imm << vop_imm_shift;
            ops = 0;
            return true;
        }
    }
    return false;
}

Expr* Parser::vec_shuffle_op(Var* x, Var* y, const Vec<i64>& idx, Type* elem, SrcLoc loc) {
    using namespace IR;
    if constexpr (target_has_neon) return neon_shuffle(x, y, idx, elem->size, loc);
    i64 s = x->ty->size, es = elem->size, n = s / es;
    u64 isa = vec_isa();
    bool z = (isa & Avx512) && es >= 2 && (s == 64 || (s == 32 && es == 2)), two = false;
    bool b16 = s == 16 && (isa & Ssse3), d32 = !z && s == 32 && es >= 4 && (isa & Avx2);
    bool p32 = !z && !d32 && s == 32 && es >= 4 && elem->is_float() && (isa & Avx);
    for (usize k = 0; p32 && k < idx.size(); ++k)
        p32 = idx[k] < 0 || idx[k] % n * es / 16 == i64(k) * es / 16;
    for (i64 i : idx) two |= i >= n;
    bool lanes32 = !z && s == 32 && es <= 2 && (isa & Avx2);
    if (!target_has_x86_vector_ops || !is_vec(x->ty) || (!z && !b16 && !d32 && !p32 && !lanes32)
        || !runtime_func("__builtin_ftl_vop"))
        return nullptr;
    i64 len = s == 64 ? vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512
        : s == 32     ? vop_l256 | vop_d256 | vop_x256 | vop_y256 | (z ? vop_evex : 0)
                      : 0;
    i64 bytes = z ? es : b16 || lanes32 ? 1 : 4, per = es / bytes;
    Expr* seq = nullptr;
    auto table = [&](auto lane) {
        Var* g = new_global("__ftl_vperm" + std::to_string(global_serial_++), x->ty);
        for (i64 k = 0; k < s / bytes; ++k) {
            i64 v = lane(k);
            std::memcpy(g->data().data() + k * bytes, &v, usize(bytes));
        }
        g->has_init = true;
        g->is_const = true;
        return g;
    };
    auto op = [&](i64 enc, Var* d, Var* a, Var* b) {
        seq = comma(seq, rt_call("__builtin_ftl_vop", {int_lit(enc | len, long_type, loc), addr_of(var_ref(d, loc)),
                                                       addr_of(var_ref(a, loc)), addr_of(var_ref(b, loc))}, loc));
    };
    auto at = [&](i64 k) { return idx[k] < 0 ? 0 : idx[k]; };
    if (i64 enc = 0, ops = 0; !z && s <= 32 && (isa & Avx2) && one_shuffle(idx, n, es, elem->is_float(), enc, ops)) {
        Var* out = new_temp(x->ty, loc);
        Var* a = ops & 1 ? y : x;
        Var* b = ops & 2 ? y : x;
        op(enc, out, a, b);
        return comma(seq, var_ref(out, loc));
    }
    if (lanes32) {
        Var* out = nullptr;
        for (int part = 0; part < 4; ++part) {
            const bool cross = part & 1, from = part & 2;
            auto lane = [&](i64 k) {
                const i64 i = idx[usize(k / es)], byte = i % n * es + k % es;
                const bool here = i >= 0 && (i >= n) == from && ((byte ^ k) & 16) == (cross ? 16 : 0);
                return here ? byte & 15 : i64{0x80};
            };
            bool any = false;
            for (i64 k = 0; k < s; ++k) any |= lane(k) != 0x80;
            if (!any) continue;
            Var* m = table(lane);
            Var *src = from ? y : x, *t = new_temp(x->ty, loc);
            if (cross) {
                Var* turned = new_temp(x->ty, loc);
                op(0x46 | 2 << vop_map_shift | vop_has_imm | 1 << vop_imm_shift, turned, src, src);
                src = turned;
            }
            op(1 << vop_map_shift, t, src, m);
            if (out) op(0xEB, out, out, t);
            else out = t;
        }
        if (!out) return nullptr;
        return comma(seq, var_ref(out, loc));
    }
    auto from_y = [&](i64 k) { return at(k / per) >= n; };
    auto pick = [&](bool want_y) {
        return table([&](i64 k) {
            if (b16 && from_y(k) != want_y) return i64{0x80};
            return at(k / per) % n * per + k % per;
        });
    };
    i64 perm = b16             ? 1 << vop_map_shift
        : p32                  ? 0x0C | 1 << vop_map_shift | vop_vex
        : z && es == 2         ? 0x8D | 1 << vop_map_shift | vop_w
                               : 0x36 | 1 << vop_map_shift | (z ? (es == 8 ? vop_w : 0) : vop_vex);
    auto permute = [&](Var* d, Var* src, Var* ix) { b16 || p32 ? op(perm, d, src, ix) : op(perm, d, ix, src); };
    auto side = [&](bool want_y) {
        Var* src = want_y ? y : x;
        if (d32 && two) {
            Vec<i64> part;
            bool in_place = true;
            for (i64 k = 0; k < n; ++k) {
                part.push_back(idx[k] >= 0 && (idx[k] >= n) == want_y ? idx[k] % n : -1);
                in_place &= part[k] < 0 || part[k] == k;
            }
            if (in_place) return src;
            if (i64 enc = 0, ops = 0; one_shuffle(part, n, es, elem->is_float(), enc, ops)) {
                Var* d = new_temp(x->ty, loc);
                op(enc, d, src, src);
                return d;
            }
        }
        Var* d = new_temp(x->ty, loc);
        permute(d, src, pick(want_y));
        return d;
    };
    Var* out = side(false);
    if (two) {
        Var* hi = side(true);
        if (d32) {
            Var* d = new_temp(x->ty, loc);
            i64 mask = 0;
            for (i64 k = 0; k < 8; ++k) mask |= i64{from_y(k)} << k;
            op(0x02 | 2 << vop_map_shift | vop_has_imm | mask << vop_imm_shift | vop_vex, d, out, hi);
            return comma(seq, var_ref(d, loc));
        }
        if (b16) {
            op(0xEB, out, out, hi);
        } else if (!z) {
            i64 mask = 0;
            for (i64 k = 0; k < 8; ++k) mask |= i64{from_y(k)} << k;
            op((p32 ? 0x0C : 0x02) | 2 << vop_map_shift | vop_has_imm | mask << vop_imm_shift | vop_vex, out, out, hi);
        } else {
            Var* m = table([&](i64 k) { return from_y(k) ? i64{-1} : 0; });
            op(0xDF, out, m, out);
            op(0xDB, hi, hi, m);
            op(0xEB, out, out, hi);
        }
    }
    return comma(seq, var_ref(out, loc));
}

Expr* Parser::vec_convert(Expr* v, Type* to, SrcLoc loc) {
    Type *from_lane = nullptr, *to_lane = nullptr;
    i64 fn = 0, tn = 0;
    to = unqual(to);
    if (!vec_shape(v->ty, from_lane, fn) || !vec_shape(to, to_lane, tn) || fn != tn)
        fatal(loc, "__builtin_convertvector needs vectors with the same number of elements");
    Type* ft = unqual(v->ty);
    Var* x = new_temp(ft, loc);
    Expr* seq = bin(ExprKind::Assign, ft, var_ref(x, loc), v);
    Var* out = new_temp(to, loc);
    if (Expr* r = vec_convert_op(x, out, from_lane, to_lane, loc)) return comma(comma(seq, r), var_ref(out, loc));
    for (i64 i = 0; i < tn; ++i)
        seq = comma(seq, assign(vec_lane(out, i, loc), cast(rvalue(vec_lane(x, i, loc)), to_lane)));
    return comma(seq, var_ref(out, loc));
}

Expr* Parser::vec_convert_op(Var* x, Var* out, Type* fl, Type* tl, SrcLoc loc) {
    using namespace IR;
    if constexpr (target_has_neon) return neon_convert(x, out, fl, tl, loc);
    i64 s = x->ty->size, r = out->ty->size, fs = fl->size, ts = tl->size, lo = min(s, r), w = max(s, r);
    u64 isa = vec_isa();
    bool ffp = fl->is_float(), tfp = tl->is_float();
    auto fits = [&](i64 bytes, bool fp) {
        return bytes == 16 || (bytes == 32 && (isa & (fp ? Avx : Avx2))) || (bytes == 64 && (isa & Avx512));
    };
    if (!target_has_x86_vector_ops || !is_vec(x->ty) || !is_vec(out->ty) || !fits(s, ffp)
        || !fits(r, tfp) || (s != r && lo != 16 && lo * 2 != w) || !runtime_func("__builtin_ftl_vop"))
        return nullptr;
    i64 enc = -1;
    if (!ffp && !tfp && ts > fs && (isa & Sse41)) {
        i64 form = fs == 1 ? (ts == 2 ? 0 : ts == 4 ? 1 : 2) : fs == 2 ? (ts == 4 ? 3 : 4) : 5;
        enc = ((fl->is_unsigned() ? 0x30 : 0x20) + form) | 1 << vop_map_shift | vop_unary;
    } else if (!ffp && !tfp && ts < fs && (isa & Avx512)) {
        i64 form = fs == 2 ? 0 : fs == 4 ? (ts == 1 ? 1 : 3) : (ts == 1 ? 2 : ts == 2 ? 4 : 5);
        enc = (0x30 + form) | 1 << vop_map_shift | 2 << vop_prefix_shift | vop_evex | vop_rev | vop_unary;
    } else if (!ffp && !tfp && ts == fs) {
        enc = 0xEB | (s == 64 ? vop_y512 : s == 32 ? vop_y256 : 0);
    } else if (!ffp && tfp && !fl->is_unsigned() && fs == 4) {
        enc = (ts == 4 ? 0x5B | 3 << vop_prefix_shift : 0xE6 | 2 << vop_prefix_shift) | vop_unary;
    } else if (ffp && !tfp && !tl->is_unsigned() && ts == 4) {
        enc = (fs == 4 ? 0x5B | 2 << vop_prefix_shift : 0xE6) | vop_unary;
    } else if (ffp && tfp && fs != ts) {
        enc = 0x5A | (fs == 4 ? 3 << vop_prefix_shift : 0) | vop_unary;
    }
    if (enc < 0) return nullptr;
    enc |= (w == 64 ? vop_evex | vop_l512 | (fs == 8 && ffp ? vop_w : 0) : w == 32 ? vop_l256 : 0)
        | (r == 64 ? vop_d512 : r == 32 ? vop_d256 : 0) | (s == 64 ? vop_x512 : s == 32 ? vop_x256 : 0);
    Expr* d = addr_of(var_ref(out, loc));
    Expr* a = addr_of(var_ref(x, loc));
    return rt_call("__builtin_ftl_vop", {int_lit(enc, long_type, loc), d, a, a}, loc);
}

Expr* Parser::vec_gvop(const Vec<Expr*>& a, SrcLoc loc) {
    using enum ExprKind;
    static constexpr ExprKind ops[] = {Add, Sub, Mul, Div, BitAnd, BitOr, BitXor, Rem,
                                       Shl, Shr, Eq,  Ne,  Lt,     Gt,    Le,     Ge};
    if (a.size() != 3) fatal(loc, "internal: __builtin_ftl_gvop takes 3 arguments");
    return vec_binary(ops[const_int(a[0]) & 15], a[1], a[2], loc);
}

Expr* Parser::vec_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    Type* vt = is_vec(l->ty) ? l->ty : r->ty;
    vt = unqual(vt);
    Type* et = nullptr;
    i64 vn = 0;
    vec_shape(vt, et, vn);
    if (is_vec(l->ty) && is_vec(r->ty) && l->ty->size != r->ty->size)
        fatal(loc, "vector operands of different sizes");
    if (is_gnu_vector(unqual(l->ty)) && is_gnu_vector(unqual(r->ty)) && unqual(l->ty)->sd != unqual(r->ty)->sd
        && !vec_differs_in_sign(unqual(l->ty), unqual(r->ty)))
        fatal(loc, op >= ExprKind::Eq && op <= ExprKind::Ge
                       ? "comparing vectors with different element types"
                       : "invalid operands: vectors with different element types");
    if (op == ExprKind::LogAnd || op == ExprKind::LogOr) fatal(loc, "logical operator on a vector");
    Expr* seq = nullptr;
    auto operand = [&](Expr* x) {
        bool vec = is_vec(x->ty);
        Type* xt = unqual(x->ty);
        Var* v = new_temp(vec ? xt : et, loc);
        seq = comma(seq, vec ? bin(ExprKind::Assign, xt, var_ref(v, loc), x) : assign(var_ref(v, loc), x));
        return v;
    };
    Var* a = operand(l);
    Var* b = operand(r);
    bool checked = (sanitize.checks & SanSignedOverflow) && !in_runtime() && et->is_integer()
        && !et->is_unsigned() && (op == ExprKind::Add || op == ExprKind::Sub || op == ExprKind::Mul);
    bool cmp = op >= ExprKind::Eq && op <= ExprKind::Ge;
    Type* mask = is_i128(et)   ? int128_type(false)
        : et->size == 1        ? schar_type
        : et->size == 2        ? short_type
        : et->size == 4        ? int_type
#if FTLC_CUDA
        : et->size == 8        ? long_type
                               : int128_type(false);
#else
                                     : long_type;
#endif
    Type* rt = cmp ? (is_cxx_gvec(vt) ? cxx_gvec(mask, vt->size, loc) : gnu_vector(mask, vt->size, loc)) : vt;
    if (!checked && !is_i128(et))
        if (Expr* v = vec_sse(op, vt, rt, a, b, seq, loc)) {
            if (cmp) vec_masks_.insert(v);
            return v;
        }
    Var* out = new_temp(rt, loc);
    for (i64 i = 0; i < vn; ++i) {
        Expr* x = is_vec(a->ty) ? vec_lane(a, i, loc) : var_ref(a, loc);
        Expr* y = is_vec(b->ty) ? vec_lane(b, i, loc) : var_ref(b, loc);
        Expr* e = binary(op, x, y, loc);
        if (e->kind == op && op != ExprKind::Add && op != ExprKind::Sub && op != ExprKind::Mul) e->vec_elem = true;
        if (cmp) e = un(ExprKind::Neg, int_type, cast(e, int_type));
        Expr* lane = cast(e, cmp ? mask : et);
        if ((sanitize.checks & SanSignedOverflow) && lane->kind == ExprKind::Cast && e->kind == op
            && (op == ExprKind::Add || op == ExprKind::Sub || op == ExprKind::Mul) && et->size < 4
            && !et->is_unsigned()) [[unlikely]]
            lane->vec_elem = true;
        seq = comma(seq, assign(vec_lane(out, i, loc), lane));
    }
    Expr* res = comma(seq, var_ref(out, loc));
    if (cmp) vec_masks_.insert(res);
    return res;
}

#if defined(FTL_ARCH_A64)
#include "arch/a64/sema_neon.h"
#endif

Expr* Parser::vec_sse(ExprKind op, Type* vt, Type* rt, Var* a, Var* b, Expr*& seq, SrcLoc loc) {
    using namespace IR;
#if FTLC_CUDA
#else
    if constexpr (target_has_neon) return vec_neon(op, vt, rt, a, b, seq, loc);
#endif
    Type* e = nullptr;
    i64 vn = 0;
    vec_shape(vt, e, vn);
#if FTLC_CUDA
    if (e->size > 8) return nullptr;
    if constexpr (target_has_neon) return vec_neon(op, vt, rt, a, b, seq, loc);
#endif
    bool fp = e->is_float(), va = is_vec(a->ty), vb = is_vec(b->ty);
    int li = e->size == 1 ? 0 : e->size == 2 ? 1 : e->size == 4 ? 2 : 3;
    if (!target_has_x86_vector_ops || vt->size % 16 || vt->size > 256
        || !runtime_func("__builtin_ftl_vop"))
        return nullptr;
    bool cmp = op >= ExprKind::Eq && op <= ExprKind::Ge, shift = op == ExprKind::Shl || op == ExprKind::Shr;
    bool count = shift && !vb, arith = op == ExprKind::Shr && !e->is_unsigned();
    u64 isa = vec_isa();
    i64 w = vt->size == 64 && (isa & Avx512) ? 64
        : vt->size >= 32 && (isa & (fp ? Avx : Avx2))                        ? 32
                                                                              : 16;
    if (count && li == 0 && !fp && !sanitize.checks) {
        auto as = [&](Var* v, Type* t) { return deref(cast(addr_of(var_ref(v, loc)), ptr(t)), loc); };
        auto like = [&](Type* t) {
            return is_cxx_gvec(vt) ? cxx_gvec(t, vt->size, loc) : gnu_vector(t, vt->size, loc);
        };
        auto by = [&] { return cast(var_ref(b, loc), int_type); };
        auto byte = [&](ExprKind k, i64 x) {
            return cast(bin(k, uint_type, int_lit(x, uint_type, loc), by()), uchar_type);
        };
        Type *words = like(ushort_type), *bytes = like(uchar_type);
        Var *wide = new_temp(words, loc), *out = new_temp(bytes, loc);
        auto set = [&](Var* v, Expr* x) { seq = comma(seq, bin(ExprKind::Assign, v->ty, var_ref(v, loc), x)); };
        set(wide, vec_binary(op, as(a, words), cast(by(), ushort_type), loc));
        set(out, vec_binary(ExprKind::BitAnd, as(wide, bytes), byte(op, 0xFF), loc));
        if (arith) {
            set(out, vec_binary(ExprKind::BitXor, var_ref(out, loc), byte(op, 0x80), loc));
            set(out, vec_binary(ExprKind::Sub, var_ref(out, loc), byte(op, 0x80), loc));
        }
        return comma(seq, as(out, vt));
    }
    i64 enc = -1;
    static const u8 add[4] = {0xFC, 0xFD, 0xFE, 0xD4}, sub[4] = {0xF8, 0xF9, 0xFA, 0xFB},
                    eq[4] = {0x74, 0x75, 0x76, 0}, gt[4] = {0x64, 0x65, 0x66, 0}, shl[4] = {0, 0xF1, 0xF2, 0xF3},
                    shr[4] = {0, 0xD1, 0xD2, 0xD3}, sar[4] = {0, 0xE1, 0xE2, 0xE2};
    i64 fpre = e->size == 4 ? 3 << vop_prefix_shift : 0;
    switch (op) {
        case ExprKind::Add: enc = fp ? 0x58 | fpre : add[li]; break;
        case ExprKind::Sub: enc = fp ? 0x5C | fpre : sub[li]; break;
        case ExprKind::Mul:
            enc = fp ? 0x59 | fpre
                : li == 1 ? 0xD5
                : li == 2               ? ((isa & Sse41) ? 0x40 | 1 << vop_map_shift : -1)
                : li == 3 && (isa & Avx512) ? 0x40 | 1 << vop_map_shift | vop_w | vop_evex
                          : -2;
            break;
        case ExprKind::Div: enc = fp ? 0x5E | fpre : -1; break;
        case ExprKind::BitAnd: enc = fp ? -1 : 0xDB; break;
        case ExprKind::BitOr: enc = fp ? -1 : 0xEB; break;
        case ExprKind::BitXor: enc = fp ? -1 : 0xEF; break;
        case ExprKind::Shl:
        case ExprKind::Shr:
            if (fp || li == 0 || (arith && li == 3 && w != 64)) break;
            if (count) enc = (arith ? sar : op == ExprKind::Shl ? shl : shr)[li];
            else if ((isa & Avx2) && li >= 2)
                enc = (op == ExprKind::Shl ? 0x47 : arith ? 0x46 : 0x45) | 1 << vop_map_shift | vop_vex
                    | (li == 3 ? vop_w : 0);
            break;
        case ExprKind::Eq:
        case ExprKind::Ne:
            enc = fp ? 0xC2 | fpre | vop_has_imm | (op == ExprKind::Ne ? 4 : 0) << vop_imm_shift
                     : eq[li]                       ? eq[li]
                     : li == 3 && (isa & Sse41) ? 0x29 | 1 << vop_map_shift
                                                    : -1;
            break;
        case ExprKind::Lt:
        case ExprKind::Gt:
        case ExprKind::Le:
        case ExprKind::Ge:
            if (fp) {
                bool lt = op == ExprKind::Lt || op == ExprKind::Gt;
                enc = 0xC2 | fpre | vop_has_imm | (lt ? 1 : 2) << vop_imm_shift;
            } else {
                enc = gt[li] ? gt[li] : li == 3 && (isa & Sse42) ? 0x37 | 1 << vop_map_shift : -1;
            }
            break;
        default: break;
    }
    if (enc == -1) return nullptr;
    i64 wide = w == 32 ? vop_l256 | vop_d256 | vop_x256 | vop_y256
        : w == 64      ? vop_evex | vop_l512 | vop_d512 | vop_x512 | vop_y512 | (li == 3 ? vop_w : 0)
                       : 0;
    if (count) wide &= ~(vop_y256 | vop_y512);
    i64 pieces = vt->size / w;
    auto ref = [&](Var* v, i64 k = 0) {
        Expr* a = addr_of(var_ref(v, loc));
        if (!k) return a;
        return cast(
            bin(ExprKind::Add, long_type, cast(a, long_type), int_lit(w * k, long_type, loc)), ptr(void_type)
        );
    };
    auto splat = [&](Expr* x, Type* t = nullptr, i64 bytes = 0) {
        t = t ? t : vt;
        bytes = bytes ? bytes : e->size;
        Var* tv = new_temp(t, loc);
        bool z = t == vt && w == 64;
        Var* sv = z ? new_temp(gnu_vector(long_type, 16, loc), loc) : tv;
        x = cast(x, bytes == 8 ? long_type : uint_type);
        if (bytes < 4) {
            u32 rep = bytes == 1 ? 0x01010101u : 0x00010001u;
            x = bin(
                ExprKind::Mul, uint_type,
                bin(ExprKind::BitAnd, uint_type, x, int_lit(bytes == 1 ? 0xFF : 0xFFFF, uint_type, loc)),
                int_lit(rep, uint_type, loc)
            );
        }
        Var* xv = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(xv, loc), cast(x, long_type)));
        i64 n = t == vt ? pieces : 1, lanes = (bytes == 8 ? 8 : 4) | (t == vt && w == 32 ? 256 : 0);
        for (i64 k = 0; k < n; ++k)
            seq = comma(seq, rt_call("__builtin_ftl_vsplat",
                                     {int_lit(lanes, long_type, loc), ref(sv, k), var_ref(xv, loc)}, loc));
        if (z) {
            i64 c = (bytes == 8 ? 0x59 | vop_w : 0x58) | 1 << vop_map_shift | vop_unary | vop_evex | vop_l512
                | vop_d512;
            seq = comma(seq,
                        rt_call("__builtin_ftl_vop", {int_lit(c, long_type, loc), ref(tv), ref(sv), ref(sv)}, loc));
        }
        return tv;
    };
    if (count) b = splat(var_ref(b, loc), gnu_vector(long_type, 16, loc), 8);
    auto bits = [&](Var* v) {
        Type* t = e->size == 8 ? long_type : uint_type;
        return fp ? deref(cast(addr_of(var_ref(v, loc)), ptr(t)), loc) : var_ref(v, loc);
    };
    if (!va) a = splat(bits(a));
    if (!vb && !count) b = splat(bits(b));
    auto vop = [&](i64 c, Var* d, Var* x, Var* y) {
        c = (c | wide) & ~(w == 64 ? vop_vex : 0);
        for (i64 k = 0; k < pieces; ++k) {
            Expr* yk = count ? ref(y) : ref(y, k);
            seq =
                comma(seq, rt_call("__builtin_ftl_vop", {int_lit(c, long_type, loc), ref(d, k), ref(x, k), yk}, loc));
        }
    };
    if (enc == -2) {
        auto shift = [&](i64 opc, i64 reg, i64 n, Var* d, Var* x) {
            vop(opc | vop_ext_form | reg << vop_ext_shift | vop_has_imm | n << vop_imm_shift, d, x, x);
        };
        Var *out = new_temp(rt, loc), *t1 = new_temp(vt, loc), *t2 = new_temp(vt, loc);
        if (li == 3) {
            shift(0x73, 2, 32, t1, a);
            shift(0x73, 2, 32, t2, b);
            vop(0xF4, t1, t1, b);
            vop(0xF4, t2, a, t2);
            vop(0xD4, t1, t1, t2);
            shift(0x73, 6, 32, t1, t1);
            vop(0xF4, out, a, b);
            vop(0xD4, out, out, t1);
        } else {
            Var* m = splat(int_lit(0xFF, long_type, loc), vt, 2);
            vop(0xD5, out, a, b);
            vop(0xDB, out, out, m);
            vop(0xDF, t1, m, a);
            shift(0x71, 2, 8, t2, b);
            vop(0xD5, t1, t1, t2);
            vop(0xEB, out, out, t1);
        }
        return comma(seq, var_ref(out, loc));
    }
    if (cmp && w == 64) {
        static const u8 ipred[6] = {0, 4, 1, 2, 6, 5}, fpred[6] = {0, 4, 1, 2, 0x0E, 0x0D};
        usize k = usize(op) - usize(ExprKind::Eq);
        i64 z = vop_evex | vop_l512 | (li & 1 ? vop_w : 0), m2 = (li < 2 ? 0x28 : 0x38) | 1 << vop_map_shift;
        i64 c = (fp ? 0xC2 | fpre : (li < 2 ? 0x3E : 0x1E) + !e->is_unsigned() | 2 << vop_map_shift) | vop_has_imm
            | i64{fp ? fpred[k] : ipred[k]} << vop_imm_shift;
        Var* mask = new_temp(long_type, loc);
        Var* out = new_temp(rt, loc);
        auto op2 = [&](i64 c, Var* d, Var* x, Var* y) {
            Expr* p[] = {addr_of(var_ref(d, loc)), addr_of(var_ref(x, loc)), addr_of(var_ref(y, loc))};
            seq = comma(seq, rt_call("__builtin_ftl_vop", {int_lit(c, long_type, loc), p[0], p[1], p[2]}, loc));
        };
        op2(c | z | vop_x512 | vop_y512 | vop_kdst, mask, a, b);
        op2(m2 | 2 << vop_prefix_shift | z | vop_d512 | vop_ksrc, out, mask, mask);
        return comma(seq, var_ref(out, loc));
    }
    if (cmp && !fp && op != ExprKind::Eq && op != ExprKind::Ne && e->is_unsigned()) {
        Var* sign = splat(int_lit(li == 3 ? i64(1) << 63 : i64(1) << (8 * e->size - 1), long_type, loc));
        Var* a2 = new_temp(vt, loc);
        Var* b2 = new_temp(vt, loc);
        vop(0xEF, a2, a, sign);
        vop(0xEF, b2, b, sign);
        a = a2, b = b2;
    }
    bool swap = op == ExprKind::Lt || op == ExprKind::Ge;
    bool invert = !fp && (op == ExprKind::Ne || op == ExprKind::Le || op == ExprKind::Ge);
    if (fp) swap = op == ExprKind::Gt || op == ExprKind::Ge;
    Var* out = new_temp(rt, loc);
    vop(enc, out, swap ? b : a, swap ? a : b);
    if (invert) {
        Var* ones = splat(int_lit(-1, long_type, loc));
        vop(0xEF, out, out, ones);
    }
    return comma(seq, var_ref(out, loc));
}

Expr* Parser::partial_order_test(Expr* o, bool ge) {
    Expr* v = cast(rvalue(o), int_type);
    if (!ge) return bin(ExprKind::Eq, cmp_type(), v, int_lit(1, int_type, o->loc));
    return bin(ExprKind::Le, cmp_type(), cast(v, uint_type), int_lit(1, uint_type, o->loc));
}

bool Parser::effect_free(const Expr* e) {
    for (;;) switch (e->kind) {
            case ExprKind::Cast:
            case ExprKind::Member:
            case ExprKind::Deref:
            case ExprKind::AddrOf: e = e->a; continue;
            default: return e->kind <= ExprKind::FuncRef;
        }
}

Expr* Parser::binary_class_operands(ExprKind op, Expr*& l, Expr*& r, SrcLoc loc) {
    if (is_gnu_vector(l->ty) || is_gnu_vector(r->ty)) return vec_binary(op, l, r, loc);
    if (Type* v = l->ty->is_struct() && (op <= ExprKind::Div || op >= ExprKind::BitAnd) && op <= ExprKind::BitXor
            && same_type(l->ty, r->ty) ? intrinsic_vector(l->ty, loc) : nullptr) {
        if (cxx())
            if (Expr* u = user_operator(op_name(op), {l, r}, loc)) return u;
        return cast(vec_binary(op, cast(l, v), cast(r, v), loc), l->ty);
    }
    if (l->ty->bf_of() || r->ty->bf_of()) [[unlikely]] {
        if (l->ty->bf_of()) l = cast(l, l->ty->bf_of());
        if (r->ty->bf_of()) r = cast(r, r->ty->bf_of());
    }
    if ((is_i128(l->ty) || is_i128(r->ty)) && !is_cplx(l->ty) && !is_cplx(r->ty)) {
        auto addr = [](const Type* t) { return t->is_ptr() || t->kind == TypeKind::Array; };
        if ((op == ExprKind::Add || op == ExprKind::Sub) && (addr(l->ty) || addr(r->ty))) {
            if (is_i128(l->ty)) l = cast(l, long_type);
            if (is_i128(r->ty)) r = cast(r, long_type);
        } else {
#if FTLC_CUDA
            if (Expr*& o = is_i128(l->ty) ? r : l; cxx() && (o->ty->is_class() || o->ty->is_enum) && !is_i128(o->ty)) {
#else
            if (Type* o = (is_i128(l->ty) ? r : l)->ty; cxx() && (o->is_class() || o->is_enum) && !is_i128(o))
#endif
                if (Expr* u = user_operator(op_name(op), {l, r}, loc)) return u;
#if FTLC_CUDA
                if (op != ExprKind::LogAnd && op != ExprKind::LogOr)
                    o = builtin_operand(o, op >= ExprKind::Rem && op <= ExprKind::BitXor, loc);
            }
#endif
            return i128_binary(op, l, r, loc);
        }
    }
    if (is_cplx(l->ty) || is_cplx(r->ty)) return cplx_binary(op, l, r, loc);
    if ((l->ty->is_struct() || r->ty->is_struct()) && (is_sf(l->ty) || is_sf(r->ty))
        && (!cxx() || ((is_sf(l->ty) || !unref(l->ty)->is_struct()) && (is_sf(r->ty) || !unref(r->ty)->is_struct()))))
        return sf_binary(op, l, r, loc);
    if (Expr *w = is_function_wrapper(l->ty) ? l : r, *o = w == l ? r : l; cxx() && (op == ExprKind::Eq || op == ExprKind::Ne)
        && is_function_wrapper(w->ty) && (o->ty->nullp || (o->kind == ExprKind::Int && !o->ival))) {
        return bin(op, cmp_type(), member(materialize(w), member_off(w->ty, HookId::fn_id), long_type), int_lit(0, long_type));
    }
    if (cxx() && (op == ExprKind::Shl || op == ExprKind::Shr)
        && l->ty->is_class() && !effect_free(l) && !effect_free(r)) {
        Expr* pre = lvalue_first(l, loc);
        if (!pre) {
            Expr* m = materialize(l);
            if (m->kind != ExprKind::Comma) return binary(op, m, r, loc);
            pre = m->a;
            l = m->b;
        }
        Expr* x = binary(op, l, r, loc);
        if (x->kind == ExprKind::Comma && x->b->kind == ExprKind::Var && x->b->var->prvalue)
            return comma(comma(pre, x->a), x->b);
        Expr* c = comma(pre, x);
        c->lv_comma = lvalue_like(c->b);
        return c;
    }
    if (cxx() && op >= ExprKind::Eq && op <= ExprKind::Ge && (is_str_view(l->ty) || is_str_view(r->ty)))
        if (Expr* c = str_view_compare(op, l, r, loc)) return c;
    if (int lk = ordering_kind(Types::unqual(unref(l->ty))), rk = ordering_kind(Types::unqual(unref(r->ty)));
        cxx() && op >= ExprKind::Eq && op <= ExprKind::Ge
        && (lk >= 0 || rk >= 0) && !(in_runtime() && soft_depth == 0)) {
        Expr* o = lk >= 0 ? r : l;
        if ((lk < 0 || rk < 0) ? !is_class_like(o->ty) && !(o->kind == ExprKind::Int && o->ival == 0)
                               : op != ExprKind::Eq && op != ExprKind::Ne) {
            if (sfinae_fails()) return int_lit(0, bool_type, loc);
            fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", shown_type(l->ty), shown_type(r->ty), op_name(op));
        }
    }
    if (cxx() && (ordering_kind(l->ty) == 2 || ordering_kind(r->ty) == 2)) {
        bool left = ordering_kind(l->ty) == 2;
        bool gt = left ? op == ExprKind::Gt : op == ExprKind::Lt;
        bool ge = left ? op == ExprKind::Ge : op == ExprKind::Le;
        if (gt || ge) return partial_order_test(left ? l : r, ge);
    }
    if (cxx() && op >= ExprKind::Eq && op <= ExprKind::Ge && l->ty->is_struct() && r->ty->is_struct()
        && l->ty->sd == r->ty->sd && lib_base_type(l->ty)) {
        Expr* u = user_operator(op_name(op), {l, r}, loc, true);
        return u ? u : binary(op, lib_subobject(l), lib_subobject(r), loc);
    }
    if (cxx()
        && (is_class_like(l->ty) || is_class_like(r->ty) || l->ty->is_enum || r->ty->is_enum)) {
        if ((op == ExprKind::Eq || op == ExprKind::Ne) && l->ty->is_struct() && r->ty->is_struct()
            && l->ty->sd != r->ty->sd && is_base_of(l->ty, r->ty, nullptr)
            && !methods_named(r->ty->sd, interner().intern("operator==")).empty()) {
            Expr* rv = user_operator("operator==", {r, l}, loc, true);
            if (rv && rv->ty->kind == TypeKind::Bool)
                return op == ExprKind::Eq ? rv
                                          : bin(ExprKind::Eq, cmp_type(), condition(rv), int_lit(0, int_type));
        }
        bool plain = exchange(no_rewrite_, false);
        auto rewritten_from_three_way = [&](Expr* c) {
            Override once(no_rewrite_, ordering_kind(c->ty) < 0);
            if (ordering_kind(c->ty) == 2 && (op == ExprKind::Gt || op == ExprKind::Ge))
                return partial_order_test(c, op == ExprKind::Ge);
            if (ordering_kind(c->ty) < 0) return binary(op, c, int_lit(0, int_type, loc), loc);
            return bin(op, cmp_type(), cast(c, int_type), int_lit(0, int_type));
        };
        auto reversed_three_way = [&](Expr* c) {
            Override once(no_rewrite_, ordering_kind(c->ty) < 0);
            if (ordering_kind(c->ty) == 2 && (op == ExprKind::Lt || op == ExprKind::Le)) return partial_order_test(c, op == ExprKind::Le);
            return ordering_kind(c->ty) < 0 ? binary(op, int_lit(0, int_type), c, loc)
                                                                  : bin(op, cmp_type(), int_lit(0, int_type), cast(c, int_type));
        };
#if FTLC_CUDA
        auto arith_like = [&](Expr* e) {
            Type* t = Types::unqual(unref(e->ty));
            Vec<Func*> fs, hiders;
            if (t->is_struct() && t->sd) conversion_functions(t, fs, hiders);
            auto to_number = [](Func* c) { return !c->is_explicit && Types::unqual(unref(c->ty->base))->is_arith(); };
            return t->is_arith() || any_of(fs, to_number);
        };
#endif
        bool rel = op == ExprKind::Lt || op == ExprKind::Gt || op == ExprKind::Le || op == ExprKind::Ge;
        auto dflt = [](const Type* t) { return t->is_struct() && t->sd->default_cmp; };
#if FTLC_CUDA
        auto simple = [&](Type* t) {
            t = Types::unqual(t);
            return t->is_struct() && t->sd->user_class && t->sd->bases.empty() && !dflt(t);
        };
        if (chosen_standard() < 2020 && !in_runtime())
            plain |= (!rel && arith_like(l) && arith_like(r)) || (sfinae_ && simple(l->ty) && simple(r->ty));
#endif
        auto user = [](const Type* t) { return t->is_struct() && t->sd->user_class; };
        Expr* built = nullptr;
        auto alone = [&] {
            Type *t = Types::unqual(unref(l->ty)), *u = Types::unqual(unref(r->ty));
            auto lib = [&](const Type* x) { return x->is_struct() && !user(x); };
            if (dflt(u) && user(u) && lib(t)) std::swap(t, u);
            if (!(dflt(t) && user(t) && lib(u)) && (!dflt(t) || !same_type(t, u) || !t->sd->bases.empty())) return false;
            for (StringView n : {StringView(op_name(op)), StringView("operator=="), StringView("operator<=>")}) {
                u32 s = interner().intern(n);
                auto del = deleted_fns_.find(s);
                if (any_of(methods_named(t->sd, s), [](Func* m) { return !m->default_cmp_fn; })
                    || !member_templates_named(t->sd, s).empty() || contains(befrienders_[s], t->sd)
                    || user_function_named(s)
                    || (del != deleted_fns_.end()
                        && any_of(del->second, [&](Func* g) { return g->cls && g->cls->sd == t->sd; })))
                    return false;
            }
            return true;
        };
        auto rewritable = [&] {
            u32 s = interner().intern(rel ? "operator<=>" : "operator==");
            auto has = [&](Type* t) {
                t = Types::unqual(unref(t));
                return t->is_struct() && (!t->sd->bases.empty() || t->sd->default_cmp || !methods_named(t->sd, s).empty()
                                          || !member_templates_named(t->sd, s).empty());
            };
            return user_function_named(s) || has(l->ty) || has(r->ty);
        };
        if (op >= ExprKind::Eq && op <= ExprKind::Ge && !plain
            && (!in_runtime() || (!sfinae_ && rewritable()) || dflt(l->ty) || dflt(r->ty))
            && (user(l->ty) || user(r->ty)) && !alone())
            if (int k = comparison_pick(op, l, r, loc, &built); k >= 0)
                if (Expr* c = built ? built : user_operator(k == 0 ? StringView(op_name(op)) : rel ? "operator<=>" : "operator==",
                                            k == 2 ? Vec<Expr*>{r, l} : Vec<Expr*>{l, r}, loc)) {
                    if (k == 0) return c;
                    if (rel) return k == 1 ? rewritten_from_three_way(c) : reversed_three_way(c);
                    if (Types::unqual(c->ty)->kind != TypeKind::Bool)
                        fatal(loc, "'operator==' used as a rewritten candidate returns '{}', not 'bool'", Types::display(c->ty));
                    return op == ExprKind::Eq ? c : bin(ExprKind::Eq, cmp_type(), condition(c), int_lit(0, int_type));
                }
        if (rel && !plain && (is_class_like(l->ty) || is_class_like(r->ty))) {
            Expr* u = user_operator(op_name(op), {l, r}, loc, true);
            Expr* c = u ? nullptr : user_operator("operator<=>", {l, r}, loc, true);
            if (u) return u;
            if (c) return rewritten_from_three_way(c);
            if (l->ty->is_struct() && same_type(l->ty, r->ty) && l->ty->sd->default_cmp == 2)
                if (Expr* dc = defaulted_compare(op, l, r, loc)) return dc;
            if (Expr* c2 = user_operator("operator<=>", {l, r}, loc)) return rewritten_from_three_way(c2);
        }
        if ((op == ExprKind::Eq || op == ExprKind::Ne) && dflt(l->ty) && l->ty->sd->default_eq
            && same_type(Types::unqual(l->ty), Types::unqual(r->ty)) && sole_defaulted_eq(l->ty))
            if (Expr* dc = defaulted_compare(op, l, r, loc)) return dc;
        if (Expr* u = user_operator(op_name(op), {l, r}, loc)) {
            Expr* eq = nullptr;
#if FTLC_CUDA
            if (op == ExprKind::Ne && !plain && u->kind == ExprKind::Call && u->fn && !u->fn->runtime
#else
            if (op == ExprKind::Ne && u->kind == ExprKind::Call && u->fn && !u->fn->runtime
#endif
                && softly([&] { return (eq = user_operator("operator==", {l, r}, loc)) != nullptr; })
                && eq->kind == ExprKind::Call && eq->fn && Types::unqual(eq->ty)->kind == TypeKind::Bool
                && operands_better(eq->fn, u->fn, l, r))
                return bin(ExprKind::Eq, cmp_type(), condition(user_operator("operator==", {l, r}, loc)), int_lit(0, int_type));
            return u;
        }
        bool cls = is_class_like(l->ty) || is_class_like(r->ty);
        auto lib_class = [&](Type* t) { return t->is_struct() && !t->sd->user_class && !declares_operator(t, op_name(op)); };
        bool lib = !sfinae_ || lib_class(Types::unqual(l->ty)) || lib_class(Types::unqual(r->ty));
#if FTLC_CUDA
#else
        auto arith_like = [&](Expr* e) {
            Type* t = Types::unqual(unref(e->ty));
            Vec<Func*> fs, hiders;
            if (t->is_struct() && t->sd) conversion_functions(t, fs, hiders);
            return t->is_arith() || any_of(fs, [](Func* c) { return !c->is_explicit && Types::unqual(unref(c->ty->base))->is_arith(); });
        };
#endif
        lib = lib && cls && op >= ExprKind::Le && op <= ExprKind::Ge && !(arith_like(l) && arith_like(r));
        Expr* d = nullptr;
        auto rewritten_eq = [&](Expr* x) {
            if (x && cxx() && Types::unqual(x->ty)->kind != TypeKind::Bool)
                fatal(loc, "'operator==' used as a rewritten candidate returns '{}', not 'bool'", Types::display(x->ty));
            return x;
        };
#if FTLC_CUDA
        if (op == ExprKind::Ne && !plain) d = rewritten_eq(user_operator("operator==", {l, r}, loc));
#else
        if (op == ExprKind::Ne) d = rewritten_eq(user_operator("operator==", {l, r}, loc));
#endif
        else if ((op == ExprKind::Gt || op == ExprKind::Le) && cls && lib) d = user_operator("operator<", {r, l}, loc);
        else if (op == ExprKind::Ge && cls && lib) d = user_operator("operator<", {l, r}, loc);
        if (op == ExprKind::Ne && d && d->kind == ExprKind::Call && d->fn && has_matching_ne(d->fn, l, r, loc))
            d = nullptr;
        if (d) {
            if (op == ExprKind::Gt) return cast(d, cmp_type());
            return bin(ExprKind::Eq, cmp_type(), condition(d), int_lit(0, int_type));
        }
#if FTLC_CUDA
        if ((op == ExprKind::Eq || op == ExprKind::Ne) && !plain) {
#else
        if (op == ExprKind::Eq || op == ExprKind::Ne) {
#endif
            if (Expr* rv = rewritten_eq(user_operator("operator==", {r, l}, loc));
                rv && !(rv->kind == ExprKind::Call && rv->fn && has_matching_ne(rv->fn, r, l, loc)))
                return op == ExprKind::Eq ? rv
                                          : bin(ExprKind::Eq, cmp_type(), condition(rv), int_lit(0, int_type));
        }
        static const u32 sym_cmp3 = interner().intern("operator<=>");
        bool enums = (l->ty->is_enum || r->ty->is_enum) && !same_type(Types::unqual(l->ty), Types::unqual(r->ty))
            && user_function_named(sym_cmp3);
        if ((cls || enums) && rel && !plain) {
            if (Expr* c = user_operator("operator<=>", {l, r}, loc)) return rewritten_from_three_way(c);
            if (Expr* c = user_operator("operator<=>", {r, l}, loc)) return reversed_three_way(c);
        }
        if (Expr* dc = defaulted_compare(op, l, r, loc)) return dc;
        bool sub_const = in_template_code() && (l->kind == ExprKind::Int || r->kind == ExprKind::Int);
        if ((l->ty->is_enum || r->ty->is_enum) && op >= ExprKind::Eq && op <= ExprKind::Ge && !sub_const)
            check_scoped_enum_compare(op, l->ty, r->ty, loc);
        if ((l->ty->is_enum || r->ty->is_enum) && op >= ExprKind::Add && op <= ExprKind::BitXor
            && (scoped_enum(Types::unqual(l->ty)) || scoped_enum(Types::unqual(r->ty)))
            && (!in_template_code() || (soft_depth > 0 && !sub_const))) [[unlikely]]
            fatal(loc, "no match for '{}' (operand types are '{}' and '{}')", op_name(op),
                  shown_type(Types::unqual(l->ty)), shown_type(Types::unqual(r->ty)));
    }
    if (cxx() && op != ExprKind::LogAnd && op != ExprKind::LogOr && (l->ty->is_struct() || r->ty->is_struct())) {
        if (Expr* lb = lib_subobject(l)) return binary(op, lb, r, loc);
        if (Expr* rb = lib_subobject(r)) return binary(op, l, rb, loc);
    }
    if (l->ty->is_string() || r->ty->is_string()) {
        Type* o = Types::unqual(l->ty->is_string() ? r->ty : l->ty);
        if (Expr* u = user_string_operator(op, l, r, loc)) return u;
        if (op == ExprKind::Add
            && ((o->is_arith() && o->kind != TypeKind::Char) || (o->is_struct() && o->sd->user_class && !lib_base_type(o)))) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            if (!in_runtime())
                fatal(loc, "no match for 'operator+' (operand types are '{}' and '{}')", shown_type(l->ty),
                      shown_type(r->ty));
        }
        return string_binary(op, l, r, loc);
    }
    return nullptr;
}

Expr* Parser::binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (view_on_) [[unlikely]]
        note_operator(op, l, r, loc);
    auto builtin_scalar = [](const Type* t) { return (t->is_arith() || t->kind == TypeKind::Ptr) && !t->is_enum && !t->bf_of(); };
    if (!builtin_scalar(l->ty) || !builtin_scalar(r->ty))
        if (Expr* x = binary_class_operands(op, l, r, loc)) return x;
    if (op == ExprKind::LogAnd || op == ExprKind::LogOr) return bin(op, cmp_type(), condition(l), condition(r));
    if (op >= ExprKind::Lt && op <= ExprKind::Ge && cxx()
        && (l->ty->mem_of || r->ty->mem_of || Types::unqual(l->ty) == nullptr_type || Types::unqual(r->ty) == nullptr_type))
        [[unlikely]] {
        if (sfinae_) sfinae_fail_ = true;
        fatal(loc, "invalid operands '{}' and '{}' to binary '{}': {} are not ordered", Types::display(l->ty),
              Types::display(r->ty), op_name(op),
              l->ty->mem_of || r->ty->mem_of ? "pointers to members" : "null pointers");
    }
    if (cxx() && (l->ty->is_struct() || r->ty->is_struct())) {
        auto conv = [&](Expr* x, Expr* other) {
            if (!x->ty->is_struct()) return x;
            bool obj_ptr = op == ExprKind::Add || op == ExprKind::Sub;
            auto scalar = [&](Type* r) {
                return scalar_or_ref_to_scalar(r) && !unref(r)->is_arith()
                    && !(obj_ptr && unref(r)->is_ptr() && unref(r)->base->kind == TypeKind::Void);
            };
            auto to_other = [&](Type* r) {
                Type *a = Types::unqual(unref(r)), *b = Types::unqual(other->ty);
                if (!a->is_ptr() || a->mem_of) return false;
                Type *ap = Types::unqual(a->base), *bp = Types::unqual(b->base);
                return same_type(ap, bp) || ap->kind == TypeKind::Void || bp->kind == TypeKind::Void;
            };
            if (other->ty->is_ptr() && !other->ty->mem_of) instantiate_conversion(x->ty, other->ty);
            Func* m = other->ty->is_ptr() ? operand_conversion(x, to_other) : nullptr;
            if (!m) m = arith_conversion(x, op >= ExprKind::Rem && op <= ExprKind::BitXor);
            if (!m) m = operand_conversion(x, scalar);
            if (!m && obj_ptr)
                m = operand_conversion(x, [](Type* r) { return r->kind == TypeKind::Ref && r->base->kind == TypeKind::Array; });
            return m ? conversion_call(m, x, loc) : x;
        };
        auto both = [&](Expr* x) {
            return x->ty->is_struct() && arith_conversion(x, false)
                && operand_conversion(x, [&](Type* t) { return unref(t)->is_ptr() && !unref(t)->mem_of; });
        };
        if (((op >= ExprKind::Lt && op <= ExprKind::Ge) || op == ExprKind::Sub) && both(l)
            && both(r)) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "call to '{}' with operands '{}' and '{}' is ambiguous", op_name(op),
                  Types::display(l->ty), Types::display(r->ty));
        }
        Expr *l0 = l, *r0 = r;
        l = conv(l, r);
        r = conv(r, l0);
#if FTLC_CUDA
        auto wide = [&](Expr* x) { return is_sf(x->ty) || is_i128(x->ty); };
        if ((l != l0 && wide(l)) || (r != r0 && wide(r))) {
            if ((!l->ty->is_class() || wide(l)) && (!r->ty->is_class() || wide(r))) return binary(op, l, r, loc);
#else
        if ((l != l0 && is_sf(l->ty)) || (r != r0 && is_sf(r->ty))) {
            if ((!l->ty->is_class() || is_sf(l->ty)) && (!r->ty->is_class() || is_sf(r->ty))) return binary(op, l, r, loc);
#endif
            l = l0, r = r0;
        }
        if (Type *ul = Types::unqual(l->ty), *ur = Types::unqual(r->ty);
            (scoped_enum(ul) || scoped_enum(ur))
            && (op < ExprKind::Eq || op > ExprKind::Ge || ul != ur)) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "no match for '{}' (operand types are '{}' and '{}')", op_name(op), shown_type(ul),
                  shown_type(ur));
        }
        if ((l->ty->mem_of || r->ty->mem_of) && op != ExprKind::Eq && op != ExprKind::Ne) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(l->ty),
                  Types::display(r->ty), op_name(op));
        }
    }
    if (op >= ExprKind::Eq && op <= ExprKind::Ge && l->ty->kind == TypeKind::Array && r->ty->kind == TypeKind::Array
        && warn_on(Warn::ArrayCompare))
        warning(Warn::ArrayCompare, loc, "comparison between two arrays compares their addresses{}",
                cxx() ? " (deprecated in C++20, ill-formed in C++26)" : "");
    l = rvalue(l);
    r = rvalue(r);
    Type* lt = operand_type(l);
    Type* rt = operand_type(r);
    if (cxx() && op >= ExprKind::Add && op <= ExprKind::BitXor && op != ExprKind::Shl && op != ExprKind::Shr
        && (lt->is_enum || rt->is_enum) && lt != enum_open_ && rt != enum_open_) {
        bool ee = lt->is_enum && rt->is_enum && !same_type(Types::unqual(lt), Types::unqual(rt));
        bool ef = (lt->is_enum && rt->is_float()) || (rt->is_enum && lt->is_float());
        Warn w = ee ? Warn::DeprecatedEnumEnum : Warn::DeprecatedEnumFloat;
        if ((ee || ef) && warn_on(w))
            warning(w, loc, "arithmetic between {} '{}' and {} '{}' is deprecated in C++20, ill-formed in C++26",
                    lt->is_enum ? "enumeration type" : "floating-point type", Types::display(lt),
                    rt->is_enum ? "enumeration type" : "floating-point type", Types::display(rt));
    }
    if ((lt->mem_of || rt->mem_of) && op >= ExprKind::Add && op <= ExprKind::BitXor && cxx()) [[unlikely]]
        return soft_bad_operands(op, l, r, loc);
    if (op == ExprKind::Add || op == ExprKind::Sub) {
        if (lt->is_ptr() && rt->is_integer()) return at_operator(ptr_offset(op, l, r), op, loc);
        if (op == ExprKind::Add && lt->is_integer() && rt->is_ptr()) return at_operator(ptr_offset(op, r, l), op, loc);
        if (op == ExprKind::Sub && lt->is_ptr() && rt->is_ptr()) {
            if (distinct_pointees(lt, rt)) return soft_bad_operands(op, l, r, loc, long_type);
            if (Type *pa = Types::unqual(lt->base), *pb = Types::unqual(rt->base);
                pa != pb && !lt->nullp && !rt->nullp && pa->kind != TypeKind::Func && pb->kind != TypeKind::Func
                && (cxx() ? (pa->kind == TypeKind::Void) != (pb->kind == TypeKind::Void)
                                && !(in_template_code() && !(soft_depth > 0 && !in_pattern_))
                          : !c_types_compatible(pa, pb))) {
                u32 sa = pa->kind == TypeKind::Void || has_vla(pa) ? 1 : pa->size;
                u32 sb = pb->kind == TypeKind::Void || has_vla(pb) ? 1 : pb->size;
                if (sa != sb || has_vla(pa) || has_vla(pb) || !sa) {
                    if (sfinae_fails()) return int_lit(0, long_type, loc);
                    fatal(loc, "invalid operands '{}' and '{}' to binary '-': pointers to different types",
                          Types::display(lt), Types::display(rt));
                }
                if (!pa->is_enum && !pb->is_enum && warn_on(Warn::IncompatiblePointerTypes))
                    warning(Warn::IncompatiblePointerTypes, loc,
                            "subtraction of pointers to different types '{}' and '{}'", Types::display(lt),
                            Types::display(rt));
            }
            Expr* diff = unchecked(bin(ExprKind::Sub, long_type, cast(l, long_type), cast(r, long_type)));
            if (has_vla(lt->base))
                return bin(ExprKind::Div, long_type, diff, cast(size_expr(lt->base), long_type));
            check_ptr_arith(lt, l->loc);
            u32 sz = lt->base->size ? lt->base->size : 1;
            if (sz == 1) return diff;
            Expr* q = bin(ExprKind::Div, long_type, diff, int_lit(sz, long_type));
            q->lv_comma = true;
            return q;
        }
    }
    if (op >= ExprKind::Eq && op <= ExprKind::Ge) {
        if (!lt->is_scalar() || !rt->is_scalar()) {
            auto fn_ptr = [](const Expr* x) { return x->ty->is_ptr() && !x->ty->mem_of && x->ty->base->kind == TypeKind::Func; };
            Expr* lp = fn_ptr(l) ? l : closure_as_fn_ptr(l, loc);
            Expr* rp = !lp || (op != ExprKind::Eq && op != ExprKind::Ne) ? nullptr : fn_ptr(r) ? r : closure_as_fn_ptr(r, loc);
            if (lp && rp && (lp != l || rp != r)) return binary(op, lp, rp, loc);
            return soft_bad_operands(op, l, r, loc);
        }
        if (const Expr* o = Types::unqual(lt) == nullptr_type ? r : l;
            cxx() && (Types::unqual(lt) == nullptr_type) != (Types::unqual(rt) == nullptr_type) && !o->ty->is_ptr()
            && !o->ty->mem_of && !(o->kind == ExprKind::Int && (o->ival == 0 || o->vph()))
            && (!in_template_code() || (soft_depth > 0 && !in_pattern_)))
            return soft_bad_operands(op, l, r, loc);
        if (const Expr* o = lt->is_ptr() ? r : l;
            cxx() && lt->is_ptr() != rt->is_ptr() && o->ty->is_integer() && !lt->mem_of && !rt->mem_of
            && Types::unqual(lt) != nullptr_type && Types::unqual(rt) != nullptr_type
            && !(o->kind == ExprKind::Int && ((o->ival == 0 && op <= ExprKind::Ne) || o->vph()))
            && (!in_template_code() || (soft_depth > 0 && !in_pattern_)))
            return soft_bad_operands(op, l, r, loc);
        if (lt->is_ptr() != rt->is_ptr() && (lt->is_ptr() ? rt : lt)->is_float()
            && (!in_template_code() || (soft_depth > 0 && !in_pattern_)))
            return soft_bad_operands(op, l, r, loc);
        if (cxx() && lt->is_ptr() && rt->is_ptr() && lt->base->is_struct() && rt->base->is_struct()
            && lt->base->sd != rt->base->sd && !lt->mem_of && !rt->mem_of) {
            if (is_base_of(rt->base, lt->base, nullptr)) l = upcast(l, rt->base);
            else if (is_base_of(lt->base, rt->base, nullptr)) r = upcast(r, lt->base);
            u32 off;
            if (lib_base_of(rt->base, lt->base, &off)) l = upcast(l, rt->base);
            else if (lib_base_of(lt->base, rt->base, &off)) r = upcast(r, lt->base);
        }
        if (lt->is_ptr() && rt->is_ptr() && distinct_pointees(operand_type(l), operand_type(r))) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "comparison between distinct pointer types '{}' and '{}' lacks a cast",
                  Types::display(lt), Types::display(rt));
        }
        if ((lt->is_ptr() || rt->is_ptr()) && l->kind == ExprKind::Int && r->kind == ExprKind::Int)
            return fold(bin(op, cmp_type(), int_lit(l->ival, ulong_type, l->loc), int_lit(r->ival, ulong_type, r->loc)));
        if (lt->is_ptr() || rt->is_ptr())
            return fold(bin(op, cmp_type(), cast(l, ulong_type), cast(r, ulong_type)));
        if (lt->is_enum && rt->is_enum && cxx() && !same_type(lt, rt) && lt != enum_open_ && rt != enum_open_
            && warn_on(Warn::EnumCompare)) {
            auto name = [&](const Type* t) {
                const EnumDef* d = enum_def(t);
                String k = d ? d->key.substr(0, d->key.find('#')) : String();
                return k.empty() || k.ends_with("::") ? k + "<unnamed>" : k;
            };
            warning(Warn::EnumCompare, loc, "comparison between 'enum {}' and 'enum {}'", name(lt),
                    name(rt));
        }
        Type* t = arith_conv(lt, rt);
        return fold(bin(op, cmp_type(), cast(l, t), cast(r, t)));
    }
    if (in_pattern_ && (!lt->is_arith() || !rt->is_arith()) && (is_dependent(lt) || is_dependent(rt)))
        return dependent_value_ref(loc);
    if (!lt->is_arith() || !rt->is_arith()) bad_operands(op, l, r, loc);
    if (op == ExprKind::Shl || op == ExprKind::Shr) {
        if (lt->is_float() || rt->is_float()) bad_operands(op, l, r, loc);
        Type* t = promote(lt);
        if (bool neg = r->ival < 0 && !rt->is_unsigned(); r->kind == ExprKind::Int && rt->is_integer()
            && (neg ? warn_on(Warn::ShiftCountNegative)
                    : u64(r->ival) >= int_width(t) && warn_on(Warn::ShiftCountOverflow))
            && !bounds_quiet_ && !sfinae_ && !soft_depth && !in_runtime())
            warning(neg ? Warn::ShiftCountNegative : Warn::ShiftCountOverflow, loc, "{} shift count {}",
                    op == ExprKind::Shl ? "left" : "right", neg ? "is negative" : ">= width of type");
        Expr* c = r->kind == ExprKind::Int && rt->is_integer() && rt->size > 4 && r->ival != i32(r->ival)
            ? un(ExprKind::Cast, int_type, r)
            : cast(r, int_type);
        if (c != r && c->kind == ExprKind::Cast) c->in_union = true;
        return at_operator(fold(bin(op, t, cast(l, t), c)), op, loc);
    }
    Type* t = arith_conv(lt, rt);
    if (t->is_float()
        && (op == ExprKind::Rem || op == ExprKind::BitAnd || op == ExprKind::BitOr || op == ExprKind::BitXor))
        fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(lt),
              Types::display(rt), op_name(op));
    return at_operator(fold(bin(op, t, cast(l, t), cast(r, t))), op, loc);
}

Expr* Parser::call_member_template(const Vec<TemplateDef*>& tds, const Vec<TArg>& bound, Expr* obj, SrcLoc loc) {
    auto args = parse_args();
    Vec<Expr*> a = args;
    Func* f = member_template_for(tds, obj ? a : args, bound, obj, loc);
    if (!f) fatal(loc, obj ? "no matching member template" : "no matching static member template");
    if (obj) args.insert(args.begin(), obj);
    return call_func(f, std::move(args), loc, obj != nullptr);
}

Expr* Parser::static_member_template_ref(const Vec<TemplateDef*>& tds, const Vec<TArg>& bound, SrcLoc loc) {
    Vec<Func*> alts;
    for (TemplateDef* td : tds) {
        bool pack = !td->params.empty() && td->params.back().is_pack;
#if FTLC_CUDA
        if (!td->is_static || (bound.size() > td->params.size() && !pack) || !given_args_fit(td, bound)) continue;
#else
        if (!td->is_static || (bound.size() > td->params.size() && !pack)) continue;
#endif
        Vec<TArg> targs = bound;
        Func* fi = nullptr;
        auto inst = [&] {
            if (targs.size() < td->params.size() || pack) targs = template_args(td, targs);
            return pointer_args_fit(td, targs) && (!td->constraints() || check_constraints(td, targs))
                && (fi = instantiate_func(td, targs)) != nullptr;
        };
        if (tds.size() > 1 ? softly(inst) : inst()) alts.push_back(fi);
    }
    if (alts.empty()) return nullptr;
    if (alts.size() == 1 && !is(Tok::LParen)) deduce_ret_now(alts[0]);
    Expr* r = fn_ref(alts[0], loc);
    if (alts.size() > 1) overload_refs_[r] = std::move(alts);
    return r;
}

bool Parser::restrict_param(const Type* pt, u32 name, u32 dflt) const {
    if ((!pt->is_ptr() && pt->kind != TypeKind::Ref) || (pt->kind == TypeKind::Ref && pt->copy_in)
        || pt->base->kind == TypeKind::Func)
        return false;
    usize end = dflt ? dflt - 1 : pos_;
    while (end > 0 && toks_[end - 1].kind == Tok::RBrack)
        for (int d = 0; end-- > 0;)
            if (toks_[end].kind == Tok::RBrack) ++d;
            else if (toks_[end].kind == Tok::LBrack && --d == 0) break;
    return end > 0 && toks_[end - 1].kind == Tok::Ident && toks_[end - 1].sym == name
        && (toks_[end - 1].suffix & SufRestrictName);
}

void Parser::rare_param(Var* v, const Type* pt, u32 name, u32 dflt) {
    if ((param_rare_ & param_restrict_forms) && name) v->restrict_ptr = restrict_param(pt, name, dflt);
    if (u32 extent = param_rare_ & ~param_restrict_forms) prog_.param_extents[v] = extent;
    param_rare_ &= param_restrict_forms;
}

bool Parser::static_extent(usize end, u32 name) const {
    usize at = end;
    while (end > 0 && toks_[end - 1].kind == Tok::RBrack)
        for (int d = 0; end-- > 0;)
            if (toks_[end].kind == Tok::RBrack) ++d;
            else if (toks_[end].kind == Tok::LBrack && --d == 0) break;
    if (end == at || end == 0 || toks_[end - 1].kind != Tok::Ident || toks_[end - 1].sym != name) return false;
    for (++end; toks_[end].kind == Tok::KwConst || toks_[end].kind == Tok::KwVolatile;) ++end;
    return toks_[end].kind == Tok::KwStatic;
}

bool Parser::c_declares_const(usize k, bool spec_const) const {
    bool stars = false, pc = false;
    for (; toks_[k].kind == Tok::Star || toks_[k].kind == Tok::LParen; ) {
        if (toks_[k].kind == Tok::LParen) {
            ++k;
            continue;
        }
        stars = true;
        pc = false;
        for (++k; toks_[k].kind == Tok::KwConst || toks_[k].kind == Tok::KwVolatile; ++k)
            pc |= toks_[k].kind == Tok::KwConst;
    }
    return stars ? pc : spec_const;
}

Type* Parser::const_ptr_of(Type* base, bool pointee) {
    Type*& t = (pointee ? pointee_const_ptrs_ : const_ptrs_)[base];
    if (!t) {
        t = arena().make<Type>();
        *t = *ptr(base);
        t->ptr_cache = t->unq = t->quals = nullptr;
        if (pointee) t->pcv |= Type::cv_const;
        else t->const_pointee = true;
    }
    return t;
}

Type* Parser::qualified_type(Type* base, bool atomic) {
    if (atomic ? base->atomic : base->vol) return base;
    if (!atomic && base->kind == TypeKind::Array) {
        Type* e = qualified_type(base->base, false);
        Type*& a = volatile_types_[base];
        return a ? a : (a = array(e, base->count));
    }
    Type*& t = (atomic ? atomic_types_ : volatile_types_)[base];
    if (!t) {
        t = arena().make<Type>();
        *t = *base;
        t->ptr_cache = nullptr;
        t->quals = nullptr;
        if (!t->cv) t->unq = nullptr;
        if (atomic) t->atomic = true;
        else t->vol = true;
    } else if (t->size != base->size) {
        t->size = base->size, t->align = base->align;
    }
    return t;
}

Type* Parser::c_atomic_type(Type* base) {
    bool atomic_struct = base->is_struct() && base->size <= 16 && std::has_single_bit(base->size);
    if (!base->is_scalar() && !base->is_struct()) return base;
    base = qualified_type(base, true);
    if (atomic_struct) base->align = max(base->align, base->size);
    return base;
}

Expr* Parser::atomic_struct_copy(Expr* l, Expr* r) {
    auto locked = [&](const Type* t) {
        return t->atomic && t->is_struct() && !(t->size <= 8 && std::has_single_bit(t->size)) && t->size;
    };
    bool from = locked(r->ty) && lvalue_operand(r), to = locked(l->ty) && l->is_lvalue();
    if ((!from && !to) || !fn_ || in_runtime() || atomic_copy_off_) return nullptr;
    SrcLoc loc = r->loc;
    Type* vp = ptr(void_type);
    Expr* seq = nullptr;
    auto at = [&](Expr* e, Var*& pv) {
        Type* plain = unqualified_type(e->ty, true);
        pv = new_temp(ptr(plain), loc);
        seq = comma(seq, assign(var_ref(pv, loc), cast(addr_of(e), ptr(plain))));
        return plain;
    };
    auto addr = [&](Var* v) { return cast(var_ref(v, loc), vp); };
    auto lock = [&](Var* pv, Expr* body) {
        Expr* e = comma(rt_call(HookId::rt_atomic_lock, {addr(pv)}, loc), cast(body, void_type));
        return comma(e, rt_call(HookId::rt_atomic_unlock, {addr(pv)}, loc));
    };
    Var* src = nullptr;
    if (from) {
        Var* pv = nullptr;
        Type* plain = at(r, pv);
        Var* v = new_temp(plain, loc);
        Expr* ld = plain->size == 16
#if FTLC_CUDA
            ? rt_call(HookId::rt_atomic_load16,
                      {addr(pv), cast(addr_of(var_ref(v, loc)), vp), int_lit(5, int_type, loc)}, loc)
#else
            ? rt_call(HookId::rt_atomic_load16, {addr(pv), cast(addr_of(var_ref(v, loc)), vp)}, loc)
#endif
            : lock(pv, assign(var_ref(v, loc), deref(var_ref(pv, loc), loc)));
        seq = comma(seq, cast(ld, void_type));
        r = var_ref(v, loc);
        src = v;
    }
    if (!to) return comma(seq, assign(l, r));
    Var* pv = nullptr;
    Type* plain = at(l, pv);
    if (!src) {
        src = new_temp(plain, loc);
        seq = comma(seq, assign(var_ref(src, loc), r));
    }
    Expr* st = plain->size == 16
        ? rt_call(HookId::rt_atomic_rmw16,
                  {addr(pv), cast(addr_of(var_ref(src, loc)), vp), cast(int_lit(0, long_type, loc), vp),
#if FTLC_CUDA
                   int_lit(6, int_type, loc), int_lit(5, int_type, loc)},
#else
                   int_lit(6, int_type, loc)},
#endif
                  loc)
        : lock(pv, assign(deref(var_ref(pv, loc), loc), var_ref(src, loc)));
    return comma(comma(seq, cast(st, void_type)), var_ref(src, loc));
}

Type* Parser::unqualified_type(Type* t, bool atomic) {
    if (!(atomic ? t->atomic : t->vol)) return t;
    if (atomic && t->vol)
        if (Type* u = unqualified_type(t, false); u != t) return unqualified_type(u, true);
    for (const auto& kv : atomic ? atomic_types_ : volatile_types_)
        if (kv.second == t) return kv.first;
    return t;
}

Expr* Parser::asm_expr(AsmOp o, i64 width, const Vec<Expr*>& args, SrcLoc loc) {
    Expr* e = mk(ExprKind::Syscall, long_type, loc);
    e->ival = asm_imm(o, width);
    for (Expr* x : args) e->args().push_back(cast(rvalue(x), long_type));
    return e;
}

Expr* Parser::atomic_rmw(ExprKind op, Expr* l, Expr* r, bool old, SrcLoc loc) {
    Type* t = l->ty;
    u32 w = t->size;
    int k = op == ExprKind::Add  ? 0
        : op == ExprKind::Sub    ? 1
        : op == ExprKind::BitAnd ? 2
        : op == ExprKind::BitOr  ? 3
        : op == ExprKind::BitXor ? 4
                                 : -1;
    if (k >= 0 && is_i128(t)) {
        Type* vp = ptr(void_type);
        Var* p = new_temp(vp, loc);
        Expr* seq = assign(var_ref(p, loc), cast(addr_of(l), vp));
        Var* v = new_temp(int128_type(i128_unsigned(t)), loc);
        seq = comma(seq, assign(var_ref(v, loc), cast(rvalue(r), v->ty)));
        Var* o = new_temp(v->ty, loc);
        Expr* vo = cast(addr_of(var_ref(o, loc)), vp);
        Expr* va = cast(addr_of(var_ref(v, loc)), vp);
        seq = comma(
#if FTLC_CUDA
            seq, rt_call(HookId::rt_atomic_rmw16,
                         {var_ref(p, loc), va, vo, int_lit(k, int_type, loc), int_lit(5, int_type, loc)}, loc)
#else
            seq, rt_call(HookId::rt_atomic_rmw16, {var_ref(p, loc), va, vo, int_lit(k, int_type, loc)}, loc)
#endif
        );
        return comma(seq, old ? var_ref(o, loc) : binary(op, var_ref(o, loc), var_ref(v, loc), loc));
    }
    bool one_insn = k >= 0 && (t->is_ptr() ? k <= 1 : t->is_integer() && t->kind != TypeKind::Bool)
        && rvalue(r)->ty->is_integer() && (w == 1 || w == 2 || w == 4 || w == 8) && (!t->bitw || t->bitw == 8 * w);
    if (!one_insn) return atomic_cas_loop(op, l, r, old, loc);
    Var* p = new_temp(ptr(t), loc);
    Expr* seq = assign(var_ref(p, loc), addr_of(l));
    Var* v = new_temp(t->is_ptr() ? long_type : unqualified_type(t, true), loc);
    seq = comma(seq, assign(var_ref(v, loc), cast(rvalue(r), v->ty)));
    Expr* x = cast(var_ref(v, loc), long_type);
    if (t->is_ptr())
        x = bin(ExprKind::Mul, long_type, x, int_lit(t->base->size ? t->base->size : 1, long_type, loc));
    Var* xv = new_temp(long_type, loc);
    if (k == 1) x = bin(ExprKind::Sub, long_type, int_lit(0, long_type, loc), x);
    seq = comma(seq, assign(var_ref(xv, loc), x));
    static const AsmOp kinds[] = {AsmOp::AtomicXadd, AsmOp::AtomicXadd, AsmOp::AtomicAnd, AsmOp::AtomicOr,
        AsmOp::AtomicXor};
    Expr* o = asm_expr(kinds[k], w, {int_lit(0, long_type, loc), var_ref(p, loc), var_ref(xv, loc)}, loc);
    if (old) return comma(seq, cast(o, t));
    Expr* nv = t->is_ptr() || k <= 1 ? cast(bin(ExprKind::Add, long_type, o, var_ref(xv, loc)), t)
                                     : cast(binary(op, cast(o, t), var_ref(v, loc), loc), t);
    return comma(seq, nv);
}

Expr* Parser::atomic_cas_loop(ExprKind op, Expr* l, Expr* r, bool old, SrcLoc loc) {
    Type* t = l->ty;
    u32 w = t->size;
    if (!t->is_scalar() || !(w == 1 || w == 2 || w == 4 || w == 8)) return nullptr;
    Type* vt = unqualified_type(t, true);
    Type* it = w == 1 ? uchar_type : w == 2 ? ushort_type : w == 4 ? uint_type : ulong_type;
    Var* p = new_temp(ptr(t), loc);
    Expr* seq = assign(var_ref(p, loc), addr_of(l));
    Expr* rv = rvalue(r);
    Var* v = new_temp(rv->ty, loc);
    seq = comma(seq, assign(var_ref(v, loc), rv));
    Var* o = new_temp(vt, loc);
    Var* n = new_temp(vt, loc);
    Var* seen = new_temp(it, loc);
    auto bits = [&](Var* x) { return deref(cast(addr_of(var_ref(x, loc)), ptr(it)), loc); };
    seq = comma(seq, assign(var_ref(o, loc), cast(rvalue(deref(var_ref(p, loc), loc)), vt)));
    Expr* cas = asm_expr(AsmOp::AtomicCas, w, {rvalue(bits(o)), var_ref(p, loc), rvalue(bits(n))}, loc);
    Var* done = new_temp(int_type, loc);
    Expr* nv = binary(op == ExprKind::BitNot ? ExprKind::BitAnd : op, var_ref(o, loc), var_ref(v, loc), loc);
    if (op == ExprKind::BitNot) nv = un(ExprKind::BitNot, nv->ty, nv);
    Expr* body = comma(assign(var_ref(n, loc), cast(nv, vt)),
                       assign(var_ref(seen, loc), cast(cas, it)));
    body = comma(body, assign(var_ref(done, loc), cast(bin(ExprKind::Eq, cmp_type(), rvalue(bits(o)), var_ref(seen, loc)), int_type)));
    body = comma(body, assign(bits(o), var_ref(seen, loc)));
    Stmt* loop = mk_stmt(StmtKind::DoWhile, loc);
    loop->body = expr_stmt(body, loc);
    loop->expr = bin(ExprKind::Eq, cmp_type(), var_ref(done, loc), int_lit(0, int_type, loc));
    Stmt* b = block_of({expr_stmt(seq, loc), loop}, loc);
    Expr* e = mk(ExprKind::StmtExpr, vt, loc);
    e->stmt = b;
    e->a = var_ref(old ? o : n, loc);
    return e;
}

Type* Parser::vla_type_of(Expr* e) {
    if (e->kind == ExprKind::Var && !vla_types_.empty())
        if (auto it = vla_types_.find(e->var); it != vla_types_.end()) return it->second;
    if (!vla_exprs_.empty())
        if (auto it = vla_exprs_.find(e); it != vla_exprs_.end()) return it->second;
    return nullptr;
}

Expr* Parser::ub_check_expr(Expr* bad, u32 kind, u32 check, SrcLoc loc, const String& type, Expr* v, bool is_unsigned) {
    i64 how = kind | (is_unsigned ? 0x200 : 0) | ((sanitize.abort & check) ? 0x100 : 0) | (sanitize.trap ? 0x400 : 0);
    String site = diag_where(loc) + ":" + std::to_string(loc.col) + '\x1f' + type.substr(0, 400);
    Expr* diag = rt_call(HookId::rt_ubsan, {int_lit(how, long_type, loc), cast(str_literal(site, loc), ptr(char_type)),
                                            v, int_lit(0, long_type, loc)}, loc);
    return when(bad, diag, loc);
}

Expr* Parser::fold_max0(Expr* v, SrcLoc loc) {
    return select(
        long_type, bin(ExprKind::Lt, cmp_type(), v, int_lit(0, long_type, loc)), int_lit(0, long_type, loc), v, loc
    );
}

Expr* Parser::ub_index(Expr* base, Expr* idx, SrcLoc loc) {
    Type* at = base->ty;
    if (at->kind != TypeKind::Array || at->count <= 0 || at->vla() || !fn_ || fn_->constexpr_kind >= 2 || in_runtime()
        || !idx->ty->is_integer() || idx->kind == ExprKind::Int)
        return idx;
    if (base->kind == ExprKind::Member && base->a->ty->is_struct() && base->a->ty->sd) {
        u32 last = 0;
        for (const Field& f : base->a->ty->sd->fields) last = max(last, f.offset);
        if (u32(base->ival) >= last && at->count <= 1) return idx;
    }
    idx = rvalue(idx);
    bool u = idx->ty->is_unsigned();
    Var* t = new_temp(u ? ulong_type : long_type, loc);
    Expr* n = int_lit(at->count, ulong_type, loc);
    Expr* bad = bin(ExprKind::Ge, cmp_type(), cast(var_ref(t, loc), ulong_type), n);
    Expr* check = ub_check_expr(bad, 12, SanBounds, loc, ubsan_type_name(at, cxx()), cast(var_ref(t, loc), long_type), u);
    ub_index_bound_ = n;
    return comma(comma(assign(var_ref(t, loc), cast(idx, t->ty)), check), var_ref(t, loc));
}

Expr* Parser::size_expr(Type* t) {
    if (!has_vla(t)) return int_lit(t->size, ulong_type);
#if FTLC_CUDA
    Expr* n = t->vla() ? cast(vla_bound(t), ulong_type) : int_lit(t->count, ulong_type);
#else
    Expr* n = t->vla() ? cast(t->vla(), ulong_type) : int_lit(t->count, ulong_type);
#endif
    return bin(ExprKind::Mul, ulong_type, n, size_expr(t->base));
}

Expr* Parser::unchecked(Expr* e) {
    if (sanitize.checks) e->vec_elem = true;
    return e;
}

void Parser::check_ptr_arith(Type* p, SrcLoc loc) {
    Type* t = p->base;
    if (cxx() && (t->kind == TypeKind::Void || t->kind == TypeKind::Func) && sfinae_fails()) return;
    if (!t->is_class() || !t->sd || t->sd->complete) return;
    complete_lazy(t);
    if (t->sd->complete || t->sd->lazy || t->sd->tmpl) return;
    if (sfinae_fails()) return;
    fatal(loc, "arithmetic on a pointer to an incomplete type '{}'", Types::display(t));
}

Expr* Parser::ptr_offset(ExprKind op, Expr* p, Expr* idx) {
    check_ptr_arith(p->ty, p->loc);
    Type* pt = Types::unqual(p->ty);
    if (has_vla(p->ty->base))
        return bin(
            op, pt, p,
            unchecked(bin(ExprKind::Mul, long_type, cast(idx, long_type), cast(size_expr(p->ty->base), long_type)))
        );
    u32 sz = p->ty->base->size ? p->ty->base->size : 1;
    Expr* off = cast(idx, long_type);
    if (sz != 1) {
        off = fold(bin(ExprKind::Mul, long_type, off, int_lit(sz, long_type)));
        if (off->kind == ExprKind::Mul) unchecked(off);
    }
    return bin(op, pt, p, off);
}

Expr* Parser::fold(Expr* e) {
#if FTLC_CUDA
    auto placeholder = [](const Expr* x) { return x && x->vph(); };
#else
    auto placeholder = [](const Expr* x) { return x && x->is_vph(); };
#endif
    if (in_pattern_ && (placeholder(e->a) || placeholder(e->b))) return e;
    if ((e->kind == ExprKind::LogAnd || e->kind == ExprKind::LogOr) && e->a && e->b && e->ty->is_integer()) {
        Expr* a = fold(e->a);
        Expr* b = a->kind == ExprKind::Int ? fold(e->b) : e->b;
        bool is_and = e->kind == ExprKind::LogAnd;
        if (a->kind == ExprKind::Int && (a->ival != 0) != is_and) return int_lit(is_and ? 0 : 1, e->ty, e->loc);
        if (a->kind == ExprKind::Int && b->kind == ExprKind::Int) return int_lit(b->ival != 0, e->ty, e->loc);
        return e;
    }
    if (e->kind == ExprKind::LogNot && e->a && e->a->kind == ExprKind::Int && e->ty->is_integer())
        return int_lit(e->a->ival == 0, e->ty, e->loc);
    if (!e->a || !e->b || e->a->kind != ExprKind::Int || e->b->kind != ExprKind::Int || !e->ty->is_integer())
        return e;
    i64 v;
    if (!int_binop(e, &v)) return e;
    Expr* r = int_lit(wrap_int(v, e->ty), e->ty, e->loc);
    r->in_union = true;
    return r;
}

[[gnu::noinline]] Expr* Parser::assign_value_first(Expr* l, Expr* r) {
    if (l->ty->is_string() || (l->ty->is_vector() && (r->ty->is_vector() || r->kind == ExprKind::InitList))
        || (l->kind == ExprKind::Comma && l->ty->is_class()))
        if (Expr* first = object_rhs_first(l, r)) return comma(first, assign(l, r));
    if (l->kind == ExprKind::Comma && l->ty->is_scalar() && has_effects(l->a) && r->kind != ExprKind::Int
        && r->kind != ExprKind::Float && !(r->kind == ExprKind::Var && r->var->is_temp)) {
        Var* t = new_temp(l->ty, l->loc);
        Expr* set = assign(var_ref(t, l->loc), r);
        return comma(set, assign(l, var_ref(t, l->loc)));
    }
    if (l->kind == ExprKind::Comma && l->ty->is_class() && r->ty == l->ty && trivially_copyable(l->ty)
        && has_effects(l->a) && has_effects(r) && !in_runtime()) {
        Var* t = new_temp(r->ty, r->loc);
#if FTLC_CUDA
        Expr* set = bin(ExprKind::Assign, r->ty, var_ref(t, r->loc), r);
#else
        Expr* set = assign(var_ref(t, r->loc), r);
#endif
        return comma(set, assign(l, var_ref(t, r->loc)));
    }
#if FTLC_CUDA
    if (l->kind == ExprKind::Comma && l->ty->is_class() && r->ty->is_class() && r->kind != ExprKind::InitList
        && has_effects(l->a) && has_effects(r) && !in_runtime())
        if (Expr* made = materialize(r); made->kind == ExprKind::Comma && made->b->kind == ExprKind::Var) {
            Expr* object = arena().make<Expr>(*made->b);
            object->xvalue |= is_rvalue(r);
            return comma(made->a, assign(l, object));
        }
#endif
    if (fn_ && l->ty->is_scalar() && r->ty->is_scalar() && l->kind != ExprKind::Comma
        && r->kind != ExprKind::InitList && has_effects(l) && has_effects(r) && !in_runtime()) {
        Var* t = new_temp(r->ty, r->loc);
        Expr* set = bin(ExprKind::Assign, r->ty, var_ref(t, r->loc), r);
        return comma(set, assign(l, var_ref(t, r->loc)));
    }
    return nullptr;
}

Expr* Parser::assign(Expr* l, Expr* r, bool user) {
    if (is_i128(l->ty) && r->ty != l->ty && (r->kind != ExprKind::InitList || is_i128(r->ty))) r = to_i128(r, l->ty);
#if FTLC_CUDA
    if (r->ty != l->ty && r->kind != ExprKind::InitList && (is_cplx(l->ty) || (is_cplx(r->ty) && !l->ty->is_struct())))
#else
    if (r->ty != l->ty && r->kind != ExprKind::InitList && (is_cplx(l->ty) || is_cplx(r->ty)))
#endif
        r = cast(r, l->ty);
    if (cxx() && l->kind != ExprKind::Var)
        if (Expr* x = assign_value_first(l, r)) return x;
    if (l->kind == ExprKind::Comma) return comma(l->a, assign(l->b, r, user));
    if ((l->ty->atomic || r->ty->atomic) && l->ty->is_struct() && !cxx()) [[unlikely]]
        if (Expr* x = atomic_struct_copy(l, r)) return x;
    if (cxx() && l->kind == ExprKind::Assign && (l->ty->is_scalar() || l->ty->is_class()) && is_simple_lvalue(l->a)) {
        bool scalar = l->ty->is_scalar() || is_i128(l->ty) || is_sf(l->ty) || is_cplx(l->ty);
        if (!scalar || r->kind == ExprKind::Int || r->kind == ExprKind::Float || r->kind == ExprKind::InitList)
            return comma(l, assign(l->a, r));
        Var* t = new_temp(r->ty, r->loc);
        return comma(assign(var_ref(t, r->loc), r), comma(l, assign(l->a, var_ref(t, r->loc))));
    }
    if (cxx() && l->kind == ExprKind::Cond && lvalue_like(l->b) && lvalue_like(l->c) && l->ty->is_scalar()) {
        Var* t = new_temp(l->ty, l->loc);
        Expr* set = assign(var_ref(t, l->loc), r);
        Expr* to_b = assign(l->b, var_ref(t, l->loc));
        Expr* to_c = assign(l->c, var_ref(t, l->loc));
        return comma(set, select(l->ty, l->a, to_b, to_c, l->loc));
    }
    if (cxx() && l->ty->is_scalar()) l = lvalue_node(l);
    if (!l->is_lvalue() || (cxx() && l->xvalue && l->ty->is_scalar())) fatal(l->loc, "expression is not assignable");
    if (l->ty->is_owning()) return assign_owning(l, r, user);
    if (l->ty->is_struct()) {
        if (is_function_wrapper(l->ty)) {
            check_wrapper_target(l->ty, r, l->loc);
            return assign_function(l, r, l->loc);
        }
        if (cxx()) {
            Vec<Func*> cands;
            collect_methods(l->ty, S_assign, cands);
            if (methods_named(l->ty->sd, S_assign).empty()) drop_base_copy_assigns(l->ty, cands);
            if (has_member_templates(l->ty)) {
                Vec<Expr*> a2{l, r};
                add_member_templates(l->ty, S_assign, a2, cands, true);
                if (methods_named(l->ty->sd, S_assign).empty() && member_templates_named(l->ty->sd, S_assign).empty()
                    && l->ty->sd->user_class)
                    drop_base_copy_assigns(l->ty, cands);
            }
            if (!in_runtime()) {
                bool declared = declares_copy_assign(cands, l->ty);
                cands = ref_qual_viable(cands, l, nullptr);
                if (declared && cands.empty()) {
                    if (sfinae_fails()) return l;
                    fatal(l->loc, "cannot call '&'-qualified member function 'operator=' on an rvalue '{}'",
                          Types::display(l->ty));
                }
            }
            auto direct = [&](Func* f) {
                return f->ty->params.size() == f->hidden + 1u && list_ref_elem(f->ty->params[f->hidden], r);
            };
            if (Expr* x = r->kind == ExprKind::InitList ? list_ref_elem(ref(l->ty), r) : nullptr)
                if (none_of(cands, [&](Func* f) {
                        return f->ty->params.size() == f->hidden + 1u && is_init_list(unref(f->ty->params[f->hidden]));
                    }))
                    r = x;
            if (r->kind == ExprKind::InitList && !r->args().empty() && none_of(cands, direct)
                && !probe_list(r, [&] {
                    Var* t = new_temp(l->ty, r->loc);
                    return list_init(l->ty, var_ref(t, r->loc), r, r->loc, InitKind::CopyList) != nullptr;
                }))
                for (int pass = 0; pass < 2; ++pass)
                    for (Func* f : cands) {
                        if (f->ty->params.size() != f->hidden + 1u) continue;
                        Type* x = f->ty->params[f->hidden];
                        if (pass == 0 && !(x->kind == TypeKind::Ref && x->rref)) continue;
                        x = unref(x);
                        if (!x->is_class() || x->sd == l->ty->sd) continue;
                        if (!probe_list(r, [&] {
                                Var* t = new_temp(x, r->loc);
                                return list_init(x, var_ref(t, r->loc), r, r->loc, InitKind::CopyList) != nullptr;
                            }))
                            continue;
                        Var* t = new_temp(x, r->loc);
                        Expr* built = comma(list_init(x, var_ref(t, r->loc), r, r->loc, InitKind::CopyList), var_ref(t, r->loc));
                        temp_dtor(t);
                        return call_func(f, {l, built}, l->loc);
                    }
            bool own_copy = declares_copy_assign(cands, l->ty);
            bool same_class = r->kind != ExprKind::InitList && r->ty->is_struct()
                && (r->ty->sd == l->ty->sd || is_base_of(l->ty, r->ty, nullptr));
            bool closer = same_class && r->ty->sd != l->ty->sd && any_of(cands, [&](Func* f) {
                if (f->ty->params.size() != f->hidden + 1u) return false;
                Type* x = f->ty->params[f->hidden];
                x = unref(x);
                return x->is_struct() && x->sd != l->ty->sd && (x->sd == r->ty->sd || is_base_of(x, r->ty, nullptr));
            });
            if (!deleted_fns_.empty() && r->kind != ExprKind::InitList) {
                Type* from = ref(r->ty);
                from->rref = is_rvalue(r);
                if (obj_const(r)) from->pcv |= Type::cv_const;
                Type* to = ref(l->ty);
                if (obj_const(l)) to->pcv |= Type::cv_const;
                if (Func* d = deleted_assign_chosen(to, from)) {
                    if (sfinae_) sfinae_fail_ = true;
                    deleted_call(d, l->loc);
                }
            }
            bool vol = !in_runtime() && (obj_vol(l) || (r->kind != ExprKind::InitList && obj_vol(r)));
            bool tmpl = same_class && !own_copy && l->ty->sd->user_class && !obj_const(l) && !vol
                && any_of(cands, [&](const Func* f) {
                       if (!f->tmpl_inst || f->ty->params.size() != f->hidden + 1u) return false;
                       Type* p = f->ty->params[f->hidden];
                       bool c = ((p->pcv | unref(p)->cv) & Type::cv_const) != 0;
                       return p->kind == TypeKind::Ref && !p->copy_in && unref(p)->is_struct() && unref(p)->sd == l->ty->sd
                           && (c == p->rref || (p->rref && !has_implicit_move_ctor(l->ty->sd)));
                   });
            if (!cands.empty() && (!(same_class && !own_copy) || closer || obj_const(l) || vol || tmpl)) {
                Vec<Expr*> args{l, r};
                Func* f = pick_overload(cands, args, l->loc, op_what, S_assign);
                if (f && vol && r->ty->is_struct() && r->ty->sd == l->ty->sd && !(f->ty->params.size() == f->hidden + 1u && unref(f->ty->params[f->hidden])->is_struct()
                         && unref(f->ty->params[f->hidden])->sd == l->ty->sd)
                    && deleted_copy_member(l->ty->sd, false, r->xvalue && !obj_const(r))) {
                    if (sfinae_fails()) return l;
                    fatal(l->loc, "call to deleted copy assignment operator of '{}'", Types::display(Types::unqual(l->ty)));
                }
                if (f) f = check_assign_choice(l->ty, f, l, l->loc, r);
                if (f && user && !f->const_method && !f->xobj && !f->is_static && obj_const(l)) {
                    if (sfinae_fails()) return l;
                    fatal(l->loc, "no viable overloaded '=': the object of type '{}' is const", Types::display(Types::unqual(l->ty)));
                }
                if (f && !(f->implicit && f->default_assign))
                    return f->is_virtual && !in_runtime() ? virtual_call(f, args, l->loc) : call_func(f, args, l->loc);
            }
        }
        if (user && cxx() && !is_sf(l->ty) && !is_i128(l->ty)
            && !is_cplx(l->ty) && (obj_const(l) || (l->ty->is_class() && !is_intrinsic(l->ty)
                                                     && (obj_vol(l) || (r->kind != ExprKind::InitList && obj_vol(r)))))) {
            if (sfinae_fails()) return l;
            fatal(l->loc, "no viable overloaded '=': the object of type '{}' is {}", Types::display(Types::unqual(l->ty)),
                  obj_const(l) ? "const" : "volatile");
        }
        if (is_sf(l->ty) && r->kind != ExprKind::InitList && !same_sf(r->ty, l->ty)) return copy_into(l, to_sf(r, l->ty), l->loc);
        if (r->kind == ExprKind::InitList) {
            Var* t = new_temp(l->ty, r->loc);
            Expr* init = list_init(l->ty, var_ref(t, r->loc), r, r->loc, InitKind::CopyList);
            temp_dtor(t);
            return comma(init, copy_into(l, as_xvalue(var_ref(t, r->loc)), r->loc));
        }
        if (vec_differs_in_sign(l->ty, r->ty) || vec_mask_to(l->ty, r))
            return copy_into(l, reinterpret128(r, unqual(l->ty)), l->loc);
        if (cxx() && r->ty->is_struct() && r->ty->sd != l->ty->sd && !is_base_of(l->ty, r->ty, nullptr))
            for (const auto& u : l->ty->sd->using_from)
                if (u.first == S_assign && u.second->is_struct()
                    && (u.second->sd == r->ty->sd || is_base_of(u.second, r->ty, nullptr)))
                    return assign(deref(cast(addr_of(l), ptr(u.second)), l->loc), r);
        if (!r->ty->is_struct() || (r->ty->sd != l->ty->sd && !is_base_of(l->ty, r->ty, nullptr))) {
            Vec<Expr*> a{r};
            Var* t = new_temp(l->ty, r->loc);
            Expr* init = cxx() ? construct(l->ty, var_ref(t, r->loc), a, r->loc, in_runtime() ? InitKind::Direct : InitKind::Copy) : nullptr;
            if (!init && cxx())
                fatal(r->loc, "no match for 'operator=' (operand types are '{}' and '{}')", shown_type(l->ty),
                      shown_type(r->ty));
            if (!init)
                fatal(r->loc, "incompatible types when assigning to type '{}' from type '{}'", shown_type(l->ty),
                      shown_type(r->ty));
            temp_dtor(t);
            return comma(init, copy_into(l, as_xvalue(var_ref(t, r->loc)), r->loc));
        }
        return copy_into(l, r, l->loc);
    }
    if (l->ty->kind == TypeKind::Array && r->kind == ExprKind::InitList && l->ty->base->needs_zero_init()) {
        Expr* seq = nullptr;
        for (usize k = 0; k < r->args().size(); ++k)
            seq = comma(seq, assign(index(l, int_lit(i64(k), long_type), l->loc), r->args()[k]));
        return seq ? seq : cast(int_lit(0, int_type, l->loc), void_type);
    }
    if (l->ty->kind == TypeKind::Array) fatal(l->loc, "array type is not assignable");
    if (cxx() && r->kind == ExprKind::InitList && r->ty->kind == TypeKind::Void && l->ty->is_scalar()
        && r->args().size() <= 1) {
        if (!r->args().empty()) brace_narrowing(r->args()[0], Types::unqual(l->ty));
        r = r->args().empty() ? scalar_zero(l->ty, r->loc) : r->args()[0];
    }
    if (l->ty->kind == TypeKind::Ptr && cxx()
        && ((l->kind == ExprKind::Var && !l->var->is_temp)
            || (l->kind == ExprKind::Deref && !(l->a->kind == ExprKind::Var && l->a->var->is_temp))))
        check_qual_drop(r, l->ty);
    Expr* lv = l->kind == ExprKind::Deref ? l->a : l;
    if (l->ty->kind == TypeKind::Ptr && cxx() && soft_depth > 0 && lv->kind == ExprKind::Var && !lv->var->is_temp
             && r->ty->kind == TypeKind::Ptr && !r->ty->nullp && !l->ty->mem_of && !r->ty->mem_of
             && ((similar_ptr(r->ty, l->ty) && !same_type(r->ty, l->ty) && !qual_converts(r->ty, l->ty))
                 || (l->ty->base->is_class() && r->ty->base->is_class() && l->ty->base->sd != r->ty->base->sd
                     && !is_base_of(l->ty->base, r->ty->base, nullptr))
                 || (Types::unqual(l->ty->base)->kind == TypeKind::Void
                     && (Types::pointee_cv(r->ty) & ~Types::pointee_cv(l->ty)))))
        fatal(r->loc, "invalid conversion from '{}' to '{}'", Types::display(r->ty), Types::display(l->ty));
    if (l->ty->is_enum) check_enum_conv(r, l->ty);
    else if (r->ty->is_enum && l->ty->is_arith()) check_scoped_from(r, l->ty);
    check_implicit_conv(r, l->ty);
    return bin(ExprKind::Assign, l->ty, l, cast(r, l->ty));
}

Expr* Parser::compound_rhs_first(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    bool fixed = r->kind == ExprKind::Int || r->kind == ExprKind::Float || (r->kind == ExprKind::Var && r->var->is_temp);
    if (!fn_ || !(has_effects(r) || (cxx() && !fixed && !in_runtime() && has_effects(l)))) return nullptr;
    Expr* v = rvalue(r);
    if (cxx() && v->ty->is_class() && l->ty->is_scalar())
        if (Func* f = arith_conversion(v, op >= ExprKind::Rem && op <= ExprKind::BitXor)) v = conversion_call(f, v, loc);
    if (Type* t = operand_type(v); t != Types::unqual(v->ty)) v = cast(v, t);
    if (!value_temp(v->ty) && !v->ty->is_vector()) return nullptr;
    Var* t = new_temp(v->ty, loc);
    return comma(assign(var_ref(t, loc), v), compound_assign(op, l, var_ref(t, loc), loc));
}

Expr* Parser::compound_assign(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (!cxx() && l->ty->atomic && is_i128(l->ty) && l->is_lvalue())
        if (Expr* a = atomic_rmw(op, l, r, false, loc)) return a;
    if (l->ty->is_string() && op == ExprKind::Add) return string_append(l, r, loc);
    if (sfinae_ && fp_down(unref(r->ty), unref(l->ty))) return sfinae_fails(), l;
    if (cxx() && (is_class_like(l->ty) || l->ty->is_enum || is_class_like(r->ty)))
        if (Expr* u = user_operator(String(op_name(op)) + "=", {l, r}, loc)) return u;
    if (cxx() && is_class_like(l->ty)) {
        if (Expr* lb = lib_subobject(l)) return comma(compound_assign(op, lb, r, loc), l);
        if (Func* one = lvalue_scalar_conversion(l->ty, true)) return compound_assign(op, conversion_call(one, l, loc), r, loc);
        if (sfinae_ && l->ty->is_class() && !is_rt_scalar(l->ty)) return sfinae_fails(), l;
        if (!in_runtime() && l->ty->is_class() && (unref(l->ty)->cv & Type::cv_const))
            fatal(loc, "no viable overloaded '{}=': the object of type '{}' is const", op_name(op),
                  Types::display(Types::unqual(unref(l->ty))));
        if (!in_runtime() && l->ty->is_class() && l->ty->sd->user_class)
            fatal(loc, "no match for '{}=' (operand types are '{}' and '{}')", op_name(op), shown_type(l->ty),
                  shown_type(r->ty));
        if (Expr* s = compound_rhs_first(op, l, r, loc)) return s;
        Expr* pre = nullptr;
        Expr* lv = bind_once(lvalue_node(l), pre, loc);
        Expr* a = assign(lv, binary(op, lv, r, loc));
        return comma(pre, a);
    }
    if (Expr* s = compound_rhs_first(op, l, r, loc)) return s;
    if (cxx() && l->kind == ExprKind::Assign && l->ty->is_scalar() && is_simple_lvalue(l->a))
        return comma(l, compound_assign(op, l->a, r, loc));
    if (cxx() && l->kind == ExprKind::Comma && !l->lv_comma && comma_last(l)->kind == ExprKind::Assign && l->ty->is_scalar())
        return comma(l->a, compound_assign(op, l->b, r, loc));
    if (cxx() && l->kind == ExprKind::Assign && l->ty->is_scalar() && l->a->kind == ExprKind::Member
        && l->a->bit_width) {
        Expr* pre = nullptr;
        Expr* m = bind_once(l->a, pre, loc);
        return comma(comma(pre, bin(ExprKind::Assign, m->ty, m, l->b)), compound_assign(op, m, r, loc));
    }
    auto branch_lvalue = [](const Expr* e) {
        return lvalue_like(e) || (comma_last(e)->kind == ExprKind::Assign && e->ty->is_scalar());
    };
    if (cxx() && l->kind == ExprKind::Cond && l->ty->is_scalar() && !has_effects(r) && branch_lvalue(l->b)
        && branch_lvalue(l->c)) {
        Expr* b = compound_assign(op, l->b, r, loc);
        Expr* c = compound_assign(op, l->c, r, loc);
        if (b->ty != l->ty) b = cast(b, l->ty);
        if (c->ty != l->ty) c = cast(c, l->ty);
        return select(l->ty, l->a, b, c, loc);
    }
    if (cxx() ? l->kind == ExprKind::Comma && l->lv_comma : c_literal_comma(l))
        return comma(l->a, compound_assign(op, l->b, r, loc));
    if (cxx()) l = lvalue_node(l);
    if (!l->is_lvalue() || (cxx() && l->xvalue && l->ty->is_scalar())) fatal(loc, "expression is not assignable");
    if (l->ty->atomic && !cxx())
        if (Expr* a = atomic_rmw(op, l, r, false, loc)) return a;
    Expr* pre = nullptr;
    Expr* lv = bind_once(l, pre, loc);
    Expr* a = assign(lv, binary(op, lv, r, loc));
    return comma(pre, a);
}

bool Parser::has_effects(Expr* e) {
    if (!e || e->kind <= ExprKind::FuncRef) return false;
    if (e->kind >= ExprKind::Add && e->kind <= ExprKind::LogOr) return has_effects(e->a) || has_effects(e->b);
    if (e->kind >= ExprKind::Neg && e->kind <= ExprKind::AddrOf) return has_effects(e->a);
    switch (e->kind) {
        case ExprKind::Cond: return has_effects(e->a) || has_effects(e->b) || has_effects(e->c);
        case ExprKind::Cast:
        case ExprKind::Member:
        case ExprKind::Sqrt:
        case ExprKind::FRound: return has_effects(e->a);
        case ExprKind::Comma:
        case ExprKind::Ovf: return has_effects(e->a) || has_effects(e->b);
        default: return true;
    }
}

Expr* Parser::bind_once(Expr* e, Expr*& pre, SrcLoc loc) {
    auto then = [&](Expr* x) { pre = comma(pre, x); };
    if (!fn_) return e;
    if (e->is_lvalue()) {
        if (is_simple_lvalue(e)) return e;
        if (e->kind == ExprKind::Member && e->bit_width) {
            Expr* obj = e->a;
            if (!obj->is_lvalue() && (obj->kind == ExprKind::Comma || designates_lvalue(obj))) then(pin_address(obj, loc));
            else obj = bind_once(obj, pre, loc);
            Expr* m = member(obj, u32(e->ival), e->ty);
            m->in_union = e->in_union;
            m->bit_width = e->bit_width;
            m->bit_offset = e->bit_offset;
            return m;
        }
        then(pin_address(e, loc));
        return e;
    }
    if (is_pure(e) || !value_temp(e->ty)) return e;
    Var* t = new_temp(e->ty, loc);
    then(assign(var_ref(t, loc), e));
    return var_ref(t, loc);
}

bool Parser::is_simple_lvalue(Expr* e) {
    if (e->kind == ExprKind::Var) return true;
    if (e->kind == ExprKind::Member) return is_simple_lvalue(e->a);
    if (e->kind == ExprKind::Deref) return is_pure(e->a);
    return false;
}

bool Parser::is_pure(Expr* e) {
    switch (e->kind) {
        case ExprKind::Int:
        case ExprKind::Float:
        case ExprKind::Str: return true;
        case ExprKind::Var: return !e->ty->atomic && !e->ty->vol && !(e->ty->cv & Type::cv_volatile) && !obj_vol(e);
        case ExprKind::Add:
        case ExprKind::Sub:
        case ExprKind::Mul:
        case ExprKind::Shl:
        case ExprKind::BitAnd: return is_pure(e->a) && is_pure(e->b);
        case ExprKind::Deref:
        case ExprKind::Member:
            if (e->ty->atomic || e->ty->vol || (e->ty->cv & Type::cv_volatile) || obj_vol(e)) return false;
            return is_pure(e->a);
        case ExprKind::Cast:
        case ExprKind::AddrOf: return is_pure(e->a);
        default: return false;
    }
}

Func* Parser::lvalue_scalar_conversion(Type* t, bool bool_ok) {
    if (!t->is_struct() || !t->sd) return nullptr;
    Vec<Func*> cs, hid;
    conversion_functions(t, cs, hid);
    Func* one = nullptr;
    usize n = 0;
    for (Func* m : cs)
        if (Type* r = m->ty->base; !m->inst_of && !m->is_explicit && r->kind == TypeKind::Ref && !r->rref && !(r->pcv & Type::cv_const)
            && !(r->base->cv & Type::cv_const) && (r->base->is_arith() || r->base->is_ptr())
            && (bool_ok || r->base->kind != TypeKind::Bool))
            one = m, ++n;
    return n == 1 ? one : nullptr;
}

Expr* Parser::incdec(Expr* l, bool inc, bool post, SrcLoc loc) {
    if (l->kind == ExprKind::Var) l->var->written = true;
    if (!cxx() && l->ty->atomic && is_i128(l->ty) && l->is_lvalue())
        return atomic_rmw(inc ? ExprKind::Add : ExprKind::Sub, l, int_lit(1, int_type, loc), post, loc);
    if (is_i128(l->ty) || is_sf(l->ty)) {
        Expr* one = int_lit(1, int_type, loc);
        Expr* pre = nullptr;
        l = bind_once(lvalue_node(l), pre, loc);
        Expr* step = compound_assign(inc ? ExprKind::Add : ExprKind::Sub, l, one, loc);
        Expr* e;
        if (!post) e = comma(step, l);
        else {
            Var* t = new_temp(l->ty, loc);
            e = comma(comma(assign(var_ref(t, loc), l), step), var_ref(t, loc));
        }
        return comma(pre, e);
    }
    if (cxx() && (l->ty->is_struct() || l->ty->is_enum)) {
        Vec<Expr*> ops{l};
        if (post) ops.push_back(int_lit(0, int_type));
        if (Expr* u = user_operator(inc ? "operator++" : "operator--", ops, loc)) return u;
        if (Func* one = lvalue_scalar_conversion(l->ty, false)) return incdec(conversion_call(one, l, loc), inc, post, loc);
        const char* op = inc ? "++" : "--";
        if (post) fatal(loc, "no 'operator{}(int)' for postfix '{}' on '{}'", op, op, Types::display(l->ty));
        fatal(loc, "no 'operator{}' for '{}'", op, Types::display(l->ty));
    }
    if (cxx() && l->ty->kind == TypeKind::Bool && sfinae_fails()) return int_lit(0, int_type, loc);
    if (cxx() && l->kind == ExprKind::Cond && lvalue_like(l->b) && lvalue_like(l->c))
        return cond_of({l->ty, l->a, incdec(l->b, inc, post, loc), incdec(l->c, inc, post, loc)}, loc);
    if (cxx() ? l->kind == ExprKind::Comma && l->lv_comma : c_literal_comma(l))
        return comma(l->a, incdec(l->b, inc, post, loc));
    if (cxx() && !post && l->kind == ExprKind::Assign && l->a->kind == ExprKind::Member && l->a->bit_width)
        return compound_assign(inc ? ExprKind::Add : ExprKind::Sub, l, int_lit(1, int_type, loc), loc);
    if (cxx() && !post && l->kind == ExprKind::Member && l->bit_width && is_simple_lvalue(l)) {
        Expr* c = comma(compound_assign(inc ? ExprKind::Add : ExprKind::Sub, l, int_lit(1, int_type, loc), loc), l);
        c->lv_comma = true;
        return c;
    }
    if (cxx()) l = lvalue_node(l);
    if (const Expr* c = comma_last(l);
        cxx() && !in_runtime() && (c->kind == ExprKind::AddrOf || (c->kind == ExprKind::Var && c->lv_comma)))
        fatal(loc, "lvalue required as {} operand", inc ? "increment" : "decrement");
    if (const Expr* c = comma_last(l);
        cxx() && !l->is_lvalue() && l->ty->is_ptr()
        && !(c->kind == ExprKind::Call && c->fn && !c->fn->runtime && !iter_member(c->fn))) {
        Var* t = new_temp(l->ty, loc);
        return comma(assign(var_ref(t, loc), l), incdec(var_ref(t, loc), inc, post, loc));
    }
    if (!l->is_lvalue()) fatal(loc, "lvalue required as {} operand", inc ? "increment" : "decrement");
    if (is_cplx(l->ty) && !l->ty->mem_of) {
        Expr* one = int_lit(inc ? 1 : -1, int_type, loc);
        if (!post) return compound_assign(ExprKind::Add, l, one, loc);
        Var *at = new_temp(ptr(l->ty), loc), *old = new_temp(Types::unqual(l->ty), loc);
        Expr* set = assign(var_ref(at, loc), addr_of(l));
        Expr* keep = assign(var_ref(old, loc), rvalue(deref(var_ref(at, loc), loc)));
        return comma(comma(comma(set, keep), compound_assign(ExprKind::Add, deref(var_ref(at, loc), loc), one, loc)), var_ref(old, loc));
    }
    if (!l->ty->is_scalar() || l->ty->mem_of)
        fatal(loc, "cannot {} a value of type '{}'", inc ? "increment" : "decrement", Types::display(l->ty));
    if (l->ty->atomic && !cxx())
        if (Expr* a = atomic_rmw(inc ? ExprKind::Add : ExprKind::Sub, l, int_lit(1, int_type, loc), post, loc))
            return a;
    if (l->ty->is_ptr() && has_vla(l->ty->base)) {
        Var* at = new_temp(ptr(l->ty), loc);
        Expr* obj = deref(var_ref(at, loc), loc);
        Expr* set = assign(var_ref(at, loc), addr_of(l));
        Expr* step = ptr_offset(inc ? ExprKind::Add : ExprKind::Sub, rvalue(obj), int_lit(1, long_type, loc));
        if (!post) return comma(set, assign(obj, step));
        Var* old = new_temp(l->ty, loc);
        return comma(
            comma(comma(set, assign(var_ref(old, loc), rvalue(obj))), assign(obj, step)), var_ref(old, loc)
        );
    }
    if (l->ty->is_ptr()) check_ptr_arith(l->ty, loc);
    i64 d = l->ty->is_ptr() ? (l->ty->base->size ? l->ty->base->size : 1) : 1;
    Expr* e = at_operator(un(post ? ExprKind::PostInc : ExprKind::PreInc, l->ty, l), post ? ExprKind::PostInc : ExprKind::PreInc, loc);
    e->ival = inc ? d : -d;
    if (l->ty->is_float()) e->fval = inc ? 1.0 : -1.0;
    return e;
}

Expr* Parser::pointer_conversion(Expr* e, SrcLoc loc) {
    instantiate_conversion(e->ty, ptr(void_type));
    if (!e->ty->is_struct()) return e;
    Func* m = operand_conversion(e, [](Type* r) {
        r = unref(r);
        return (r->is_ptr() && r->base->kind != TypeKind::Void) || r->kind == TypeKind::Array;
    });
    return m ? conversion_call(m, e, loc) : e;
}

#if FTLC_CUDA
static bool through_union(const Expr* e) {
    for (;;) {
        if (e->kind == ExprKind::Member) {
            if (e->in_union) return true;
            e = e->a;
        } else if (e->kind == ExprKind::Deref) {
            if (e->in_union) return true;
            if (e->a->kind != ExprKind::Add && e->a->kind != ExprKind::Sub) return false;
            const Expr* p = e->a->a->kind == ExprKind::AddrOf ? e->a->a : e->a->b;
            if (p->kind != ExprKind::AddrOf || p->a->ty->kind != TypeKind::Array) return false;
            e = p->a;
        } else {
            return false;
        }
    }
}

#endif
Expr* Parser::pin_address(Expr*& e, SrcLoc loc) {
#if FTLC_CUDA
    const bool in_union = through_union(e);
#endif
    Var* p = new_temp(ptr(e->ty), loc);
    Expr* set = assign(var_ref(p, loc), addr_of(e));
    e = un(ExprKind::Deref, e->ty, var_ref(p, loc));
#if FTLC_CUDA
    e->in_union = in_union;
#endif
    return set;
}

Expr* Parser::deref(Expr* e, SrcLoc loc) {
    if (in_pattern_ && (reads_dependent(e) || unref(e->ty)->kind == TypeKind::Dep || unref(e->ty)->kind == TypeKind::TParam))
        return dependent_value_ref(loc);
    if (cxx() && (e->ty->is_struct() || e->ty->is_enum))
        if (Expr* u = user_operator("operator*", {e}, loc)) return u;
    if (cxx() && e->ty->is_struct()) e = pointer_conversion(e, loc);
    e = rvalue(e);
    if (e->ty->mem_of) fatal(loc, "indirection requires a pointer operand ('{}' invalid)", Types::display(e->ty));
    if (e->ty->is_ptr() && e->ty->base->kind == TypeKind::Func) {
        if (e->kind == ExprKind::AddrOf && e->a->ty->kind == TypeKind::Func) return e->a;
        return un(ExprKind::Deref, e->ty->base, e);
    }
    if (!e->ty->is_ptr())
        fatal(loc, "indirection requires a pointer operand ('{}' invalid)", Types::display(e->ty));
    if (e->ty->base->kind == TypeKind::Void) {
        if (!cxx()) {
            Expr* c = un(ExprKind::Cast, void_type, e);
            c->moved = true;
            return c;
        }
        fatal(loc, "dereferencing 'void*'");
    }
    if (e->kind == ExprKind::AddrOf && same_type(e->a->ty, e->ty->base)
        && !(cxx() && ((e->ty->pcv | e->ty->base->cv) & ~e->a->ty->cv & (Type::cv_const | Type::cv_volatile))))
        return e->a;
    return at_operator(pointee_obj(e->ty->base, e), ExprKind::Deref, loc);
}

Expr* Parser::pointee_obj(Type* t, Expr* p) {
    u8 cv = cxx() && p->ty->is_ptr() ? (Types::pointee_cv(p->ty) | p->ty->base->cv) & (Type::cv_const | Type::cv_volatile) : 0;
    return un(ExprKind::Deref, Types::qual(t, cv), p);
}

Expr* Parser::this_base_obj(Type* base, SrcLoc loc) {
    Expr* p = use_var(this_var_, loc);
    u8 cv = (Types::pointee_cv(p->ty) | p->ty->base->cv) & (Type::cv_const | Type::cv_volatile);
    return un(ExprKind::Deref, Types::qual(base, cv), upcast(p, base));
}

bool Parser::iter_member(const Func* f) {
    if (!f->cls || !f->method) return false;
    StringView n = interner().name(f->method);
    return n == "begin" || n == "end" || n == "cbegin" || n == "cend" || n == "rbegin" || n == "rend";
}

static bool names_without(const Expr* e, const Var* n) {
    switch (e->kind) {
        case ExprKind::Int: return true;
        case ExprKind::Var: return e->var != n;
        case ExprKind::Add:
        case ExprKind::Sub:
        case ExprKind::Mul: return names_without(e->a, n) && names_without(e->b, n);
        case ExprKind::Deref:
            if (e->ty->is_scalar() && !e->ty->is_ptr()) return false;
            [[fallthrough]];
        case ExprKind::Member:
        case ExprKind::Cast:
        case ExprKind::AddrOf: return names_without(e->a, n);
        default: return false;
    }
}

bool Parser::index_moves(const Expr* base, const Expr* idx) {
    while (base->kind == ExprKind::Member) base = base->a;
    if (base->kind == ExprKind::Var) return false;
    if (const Var* p = base->kind == ExprKind::Deref && base->a->kind == ExprKind::Var ? base->a->var : nullptr;
        p && (p->ty->kind == TypeKind::Ref || p->is_temp || p->name == S_this))
        return false;
    while (idx->kind == ExprKind::Cast) idx = idx->a;
    bool step = idx->kind == ExprKind::PostInc || idx->kind == ExprKind::PreInc;
    return !step || idx->a->kind != ExprKind::Var || !names_without(base, idx->a->var);
}

Expr* Parser::index(Expr* base, Expr* idx, SrcLoc loc) {
    if (in_pattern_ && (reads_dependent(base) || unref(base->ty)->kind == TypeKind::Dep || unref(base->ty)->kind == TypeKind::TParam))
        return dependent_value_ref(loc);
    if (is_gnu_vector(base->ty)
        || (is_vector_like(base->ty) && !base->ty->sd->fields.empty() && base->ty->sd->fields[0].ty->kind == TypeKind::Array))
        return index(vec_lanes(base), idx, loc);
    if (cxx() && base->ty->is_class()) {
        if (Expr* u = user_operator("operator[]", {base, idx}, loc)) return u;
        if (Expr* lb = lib_subobject(base)) return index(lb, idx, loc);
        if (Expr* pc = pointer_conversion(base, loc); !pc->ty->is_class())
            return index(pc, idx, loc);
        if (idx->ty->is_class())
            if (Expr* pi = pointer_conversion(idx, loc); !pi->ty->is_class())
                if (Func* m = operand_conversion(base, [](Type* r) { return r->is_integer() || r->is_enum; }))
                    return index(call_func(m, {base}, loc), pi, loc);
        if (idx->ty->is_ptr() || idx->ty->kind == TypeKind::Array)
            if (Func* m = operand_conversion(base, [](Type* r) { return r->is_integer() || r->is_enum; }))
                return index(call_func(m, {base}, loc), idx, loc);
        if (obj_const(base) && class_declares(base->ty, interner().intern("operator[]")))
            const_modifier_error(base->ty, "operator[]", loc);
        fatal(loc, "no operator[] for '{}'", Types::display(base->ty));
    }
    if (cxx() && ((base->ty->is_enum && !idx->ty->is_ptr() && idx->ty->kind != TypeKind::Array)
                  || (idx->ty->is_enum && base->ty->is_arith())))
        fatal(loc, "subscripted value is not an array or pointer ('{}')", Types::display(base->ty));
    if (cxx() && idx->ty->is_class() && (base->ty->is_ptr() || base->ty->kind == TypeKind::Array)) {
#if FTLC_CUDA
        if (Func* m = operand_conversion(idx, [&](Type* r) { return r->is_integer() || is_i128(r) || r->is_enum; }))
#else
        if (Func* m = operand_conversion(idx, [](Type* r) { return r->is_integer() || r->is_enum; }))
#endif
            idx = call_func(m, {idx}, loc);
    }
    if (base->ty->is_owning()) return owning_index(base, idx, loc);
    if (idx->ty->is_ptr() || idx->ty->kind == TypeKind::Array) {
        if (cxx() && has_effects(base) && has_effects(idx)) {
            Var* t = new_temp(base->ty, loc);
            Expr* first = assign(var_ref(t, loc), base);
            Expr* r = comma(first, index(idx, var_ref(t, loc), loc));
            r->lv_comma = true;
            return r;
        }
        std::swap(base, idx);
    }
    if (sanitize.checks) [[unlikely]] {
        ub_index_bound_ = nullptr;
        if (sanitize.checks & SanBounds) idx = ub_index(base, idx, loc);
        Expr* sum = binary(ExprKind::Add, base, idx, loc);
        if (base->ty->kind == TypeKind::Array && sum->kind == ExprKind::Add) unchecked(sum);
        Expr* r = deref(sum, loc);
        ub_index_result_ = ub_index_bound_ ? r : nullptr;
        return r;
    }
    Expr* r = deref(binary(ExprKind::Add, base, idx, loc), loc);
    r->xvalue = cxx() && base->ty->kind == TypeKind::Array && base->xvalue;
    return r;
}

Expr* Parser::member(Expr* base, const Field& f, u32 off) {
    Expr* e = member(base, off, f.ty);
    if (cxx()) {
        u8 cv = u8((base->ty->cv & (f.is_mutable ? Type::cv_volatile : Type::cv_const | Type::cv_volatile))
                                | (f.is_const ? Type::cv_const : 0) | (f.is_volatile ? Type::cv_volatile : 0));
        e->ty = Types::qual(f.ty, cv);
    }
    e->in_union |= f.in_union;
    e->bit_width = f.bit_width;
    e->bit_offset = f.bit_offset;
    if (e->in_union && f.ty->kind == TypeKind::Ptr && f.ty->base && f.ty->base->kind == TypeKind::Func && !f.ty->mem_of)
        [[unlikely]] union_fn_member(base->ty, f);
    return e;
}

[[gnu::noinline]] void Parser::union_fn_member(const Type* u, const Field& f) {
    if (in_runtime() || !u->is_struct() || !u->sd) return;
    for (const Field& o : u->sd->fields)
        if (&o != &f && (u->sd->is_union || o.in_union) && !o.bit_width && o.ty
            && ((o.ty->kind == TypeKind::Ptr && !o.ty->mem_of && !(o.ty->base && o.ty->base->kind == TypeKind::Func))
                || (o.ty->is_integer() && o.ty->size == f.ty->size))) {
            String k = sig_key(f.ty->base);
            fp_cast_from_[String()].insert(k);
            fp_raw_.insert(std::move(k));
            return;
        }
}

Expr* Parser::pun(Expr* e) {
    e->in_union = true;
    return e;
}

Expr* Parser::member(Expr* base, u32 offset, Type* ty) {
    if (!cxx() && base->ty->vol && (ty->elem()->is_scalar() || ty->elem()->is_struct())) ty = qualified_type(ty, false);
    if (u8 cv = cxx() ? base->ty->cv & (Type::cv_const | Type::cv_volatile) : 0) ty = Types::qual(ty, cv);
    Expr* e = un(ExprKind::Member, ty, base);
    e->ival = offset;
    e->in_union = base->ty->is_struct() && base->ty->sd && base->ty->sd->is_union;
    return e;
}

Expr* Parser::lvalue_first(Expr*& l, SrcLoc loc) {
    if (!designates_lvalue(l)) return nullptr;
    bool xv = is_rvalue(l);
    Var* p = new_temp(ptr(l->ty), loc);
    Expr* pre = assign(var_ref(p, loc), addr_of(l));
    l = deref(var_ref(p, loc), loc);
    l->xvalue = xv;
    return pre;
}

}

bool scalar_temporaries_only(const Expr* e) {
    if (!e) return true;
    switch (e->kind) {
        case ExprKind::StmtExpr:
        case ExprKind::InitList: return false;
        case ExprKind::Call:
            if (e->ty->is_aggregate() || (e->fn && (e->fn->is_ctor || e->fn->ty->base->is_aggregate()))) return false;
            break;
        case ExprKind::Assign:
        case ExprKind::Cond:
            if (e->ty->is_aggregate()) return false;
            break;
        default: break;
    }
    for (const Expr* x : e->cargs())
        if (!scalar_temporaries_only(x)) return false;
    return scalar_temporaries_only(e->a) && (e->kind == ExprKind::Call || scalar_temporaries_only(e->b))
        && scalar_temporaries_only(e->third());
}
}
