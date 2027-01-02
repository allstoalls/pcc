// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

bool Parser::float_literal(const Expr* e, f64* v) {
    if ((e->kind == ExprKind::Neg || e->kind == ExprKind::Cast) && e->a && e->a->ty && e->a->ty->is_float()) {
        if (!float_literal(e->a, v)) return false;
        if (e->kind == ExprKind::Neg) *v = -*v;
        return true;
    }
    if (e->kind != ExprKind::Float) return false;
    *v = e->fval;
    return true;
}

Type* Parser::typedef_type(Type* t) const {
    bool plain = t->kind != TypeKind::Func && t->kind != TypeKind::Ref;
    return cxx() && top_cv_ && plain ? Types::qual(t, top_cv_) : t;
}

bool Parser::in_template_code() const {
    if (in_pattern_ || class_inst_depth_ || (fn_ && (fn_->inst_depth || fn_ == trailing_fn_))) return true;
    for (Type* c = cur_class_ ? cur_class_ : body_class_; c; c = c->sd->outer)
        if (c->sd->tmpl) return true;
    return false;
}

String Parser::enum_name(const Type* t) const {
    if (const EnumDef* d = enum_def(t); d && !d->key.empty()) {
        if (d->anon) return "<unnamed enum>";
        String n = d->key.substr(0, d->key.find('#'));
        if (d->lib && !n.starts_with("std::") && !n.starts_with("__")) n.insert(0, "std::");
        return n;
    }
    return {};
}

void Parser::check_scoped_enum_compare(ExprKind op, Type* l, Type* r, SrcLoc loc) {
    l = Types::unqual(l), r = Types::unqual(r);
    if (l->is_struct() || r->is_struct()) return;
    if (l != r && (scoped_enum(l) || scoped_enum(r))
        && (!in_template_code() || soft_depth > 0))
        fatal(
            loc, "no match for '{}' (operand types are '{}' and '{}')", op_name(op), shown_type(l),
            shown_type(r));
}

void Parser::check_enum_conv(Expr* e, Type* to) {
    Type* t = Types::unqual(to);
    const EnumDef* d = cxx() && e->kind != ExprKind::InitList ? enum_def(t) : nullptr;
    if (!d || d->key.empty() || d->anon) return;
    if (in_template_code()
        && (in_pattern_ || class_inst_depth_ || !fn_ || !fn_->inst_depth || in_runtime() || soft_depth > 0
            || !((e->kind == ExprKind::Int && !e->var) || e->kind == ExprKind::Float)))
        return;
    Type* f = Types::unqual(e->ty);
    if (f == t || !(f->is_arith() || f->is_enum || is_rt_scalar(f))) return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, t}});
    fatal_printf(
        e->loc, d->scoped ? "cannot convert '%s' to '%s'" : "invalid conversion from '%s' to '%s'",
        shown_type(f).c_str(), shown_type(t).c_str()
    );
}

void Parser::enum_direct_list(Type* ty, Expr* init) {
    Type* t = Types::unqual(ty);
    if (!enum_is(t, &EnumDef::fixed) || init->kind != ExprKind::InitList || init->args().size() != 1) return;
    Expr*& v = init->args()[0];
    if (v->kind == ExprKind::InitList || !v->ty->is_integer() || scoped_enum(Types::unqual(v->ty))) return;
    Type under = *t;
    under.is_enum = false;
    brace_narrowing(v, &under);
    v = cast(v, t);
}

Expr* Parser::scalar_list_cast(Type* ty, Expr* list, SrcLoc loc) {
    if (list->args().size() > 1 && ty->is_scalar()) fatal(loc, "scalar initializer must have one element");
#if FTLC_CUDA
    if (Type* b = ty->kind == TypeKind::Ref ? Types::unqual(ty->base) : nullptr;
        b && (b->is_class() || list->args().empty()) && !is_dependent(b) && b->kind != TypeKind::Array) {
        Expr* one = list->args().size() == 1 ? list->args()[0] : nullptr;
        Type* f = one && one->kind != ExprKind::InitList && one->kind != ExprKind::Desig ? Types::unqual(unref(one->ty)) : nullptr;
        if (!f || (f != b && !same_type(f, b) && !(f->is_class() && b->is_class() && is_base_of(b, f, nullptr)))) {
            if (!ty->rref && !((ty->pcv | ty->base->cv) & Type::cv_const))
                fatal(loc, "cannot bind non-const lvalue reference of type '%s' to an rvalue of type '%s'", Types::display(ty).c_str(),
                      Types::display(b).c_str());
            Vec<Expr*> args = list->args();
            Expr* v = b->is_owning() ? nullptr : b->is_class() ? finish_class_cast(b, args, list, false, loc) : scalar_list_cast(b, list, loc);
            if (v) {
                v = materialize(v);
                if (ty->rref) v->xvalue = true;
                return v;
            }
        }
    }
#endif
    if (list->args().empty()) return explicit_cast(int_lit(0, int_type, loc), ty);
    Expr* x = list->args()[0];
    if (ty->kind == TypeKind::Ref && ty->base->is_scalar())
        check_ref_init(ty, x, (ty->pcv | ty->base->cv) & Type::cv_const, loc);
    if (ty->kind == TypeKind::Ref) check_ref_rvalue(ty, x, 0, false, loc);
    if (ty->kind == TypeKind::Ref && ty->base->is_arith() && x->ty->is_arith())
        brace_narrowing(x, Types::unqual(ty->base));
    if (ty->is_enum) enum_direct_list(ty, list), check_enum_conv(list->args()[0], ty);
    else if (ty->is_arith() || is_sf(ty) || is_i128(ty)) brace_narrowing(x, ty);
    if (!ty->is_enum && (!ty->is_arith() || (x->ty->is_ptr() && !x->ty->nullp) || x->ty->kind == TypeKind::Array)
        && cxx() && !in_runtime() && !x->ty->is_class() && !is_dependent(ty) && !converts(x, ty))
        fatal(x->loc, "invalid conversion from '{}' to '{}'", Types::display(x->ty), Types::display(ty));
    Type* xt = Types::unqual(unref(x->ty));
    if (ty->kind == TypeKind::Ref && cxx() && !in_runtime() && !is_dependent(ty) && x->kind != ExprKind::InitList
        && !same_type(xt, Types::unqual(ty->base)) && !(xt->is_class() && is_base_of(ty->base, xt, nullptr)))
        return deref(bind_reference(ty, ty->base->is_class() ? list : x), loc);
    return explicit_cast(list->args()[0], ty);
}

[[gnu::noinline]] void Parser::check_scoped_from(Expr* e, Type* to) {
    Type* f = Types::unqual(e->ty), *t = Types::unqual(to);
    if (!cxx() || f == t || t->is_enum || !enum_is(f, &EnumDef::user_scoped) || e->kind == ExprKind::InitList
        || in_runtime() || in_pattern_)
        return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, t}});
    fatal(e->loc, "cannot convert '{}' to '{}'", shown_type(f), shown_type(t));
}

void Parser::check_qual_drop(Expr* e, Type* to) {
    warn_write_strings(e, to);
    if (to->kind == TypeKind::Ptr && !to->nullp && !to->mem_of && !(to->pcv & Type::cv_const)
        && Types::unqual(to->base)->kind == TypeKind::Void && !in_runtime()
        && (e->kind == ExprKind::Str || (e->kind == ExprKind::AddrOf && e->a->kind == ExprKind::Str))) {
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, e->ty}, {DiagEntity::Type, to}});
        fatal(e->loc, "invalid conversion from 'const void*' to '{}'", Types::display(to));
    }
    if ((e->kind == ExprKind::AddrOf || (e->kind == ExprKind::Var && !e->var->global)) && to->kind == TypeKind::Ptr
        && !(Types::pointee_cv(to) & Type::cv_const)
        && (e->ty->kind == TypeKind::Ptr || e->ty->kind == TypeKind::Array)
        && !e->ty->pcv && same_type(e->ty->base, to->base) && !in_runtime() && points_to_const(e)
        && !(e->kind == ExprKind::AddrOf && e->a->kind == ExprKind::Str)) {
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, e->ty}, {DiagEntity::Type, to}});
        fatal(
            e->loc, "invalid conversion from 'const {}*' to '{}'", Types::display(Types::unqual(e->ty->base)),
            Types::display(to));
    }
    if (e->kind == ExprKind::AddrOf && to->kind == TypeKind::Ptr && e->ty->kind == TypeKind::Ptr
        && (e->ty->pcv & ~to->pcv & Type::cv_volatile) && same_type(e->ty->base, to->base) && !in_runtime())
        invalid_conversion(e->loc, e->ty, to);
    if (to->kind == TypeKind::Ptr && to->base->kind == TypeKind::Func && to->base->nx && !in_runtime()) {
#if FTLC_CUDA
        Type* f = e->kind == ExprKind::FuncRef && !names_several(e) && !template_refs_.contains(e->fn)
#else
        Type* f = e->kind == ExprKind::FuncRef && !e->fn->next_overload && !template_refs_.contains(e->fn)
#endif
                && !target_overload(e, to->base)
            ? ptr(visible_func_type(e->fn))
            : member_fn_overload_for(e, to) ? to : e->ty;
        if (f->kind == TypeKind::Ptr && !f->mem_of == !to->mem_of && f->base->kind == TypeKind::Func && !f->base->nx
            && same_or_drops_nx(to, f))
            invalid_conversion(e->loc, f, to);
    }
    if (cxx() && to->kind == TypeKind::Ptr && e->ty->kind == TypeKind::Ptr && !to->mem_of && !e->ty->mem_of
        && (e->ty->pcv & ~to->pcv) && to->base->is_class() && e->ty->base->is_class()
        && !same_type(Types::unqual(to->base), Types::unqual(e->ty->base)) && is_base_of(to->base, e->ty->base, nullptr)
        && (!in_runtime() || soft_depth > 0))
        invalid_conversion(e->loc, e->ty, to);
    if (cxx() && to->kind == TypeKind::Ptr && !to->mem_of && e->ty->kind == TypeKind::Ptr && !e->ty->mem_of
        && !e->ty->nullp && Types::unqual(e->ty->base)->kind == TypeKind::Void
        && Types::unqual(to->base)->kind != TypeKind::Void && e->kind != ExprKind::Int && (!in_runtime() || soft_depth > 0))
        invalid_conversion(e->loc, e->ty, to);
    Type* f = e->ty;
    if (f->kind != TypeKind::Ptr || f == to || in_runtime() || !similar_ptr(f, to) || same_type(f, to)
        || qual_converts(f, to))
        return;
    invalid_conversion(e->loc, f, to);
}

void Parser::invalid_conversion(SrcLoc loc, const Type* from, const Type* to) {
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, from}, {DiagEntity::Type, to}});
    fatal(loc, "invalid conversion from '{}' to '{}'", Types::display(from), Types::display(to));
}

const Type* Parser::string_literal_type(const Expr* e) const {
    if (e->kind == ExprKind::AddrOf) e = e->a;
    if (e->kind == ExprKind::Str) return unref(e->ty);
    const Expr* w = as_wide_string_var(const_cast<Expr*>(e));
    return w ? w->var->ty : nullptr;
}

bool Parser::string_to_mutable(const Expr* e, const Type* to) const {
    if (!cxx() || to->kind != TypeKind::Ptr || to->mem_of || to->nullp || (Types::pointee_cv(to) & Type::cv_const))
        return false;
    const Type* at = string_literal_type(e);
    return at && at->kind == TypeKind::Array && same_type(Types::unqual(at->base), Types::unqual(to->base));
}

void Parser::warn_write_strings(const Expr* e, const Type* to) {
    if (string_to_mutable(e, to) && !in_runtime() && warn_on(Warn::WriteStrings))
        warning(Warn::WriteStrings, e->loc, "ISO C++ forbids converting a string constant to '{}'", Types::display(to));
}

[[gnu::always_inline]] void Parser::check_implicit_conv(Expr* e, Type* to) {
    if (implicit_conv_candidate(e, to)) [[unlikely]]
        implicit_conv_test(e, to);
    if (to->mem_of && e->ty && e->ty->mem_of) [[unlikely]]
        mem_ptr_conv_check(e, to);
    if (!int_divs_.empty() && to->is_float()) [[unlikely]]
        check_int_division(e, to);
}

[[gnu::noinline]] void Parser::mem_ptr_conv_check(Expr* e, Type* to) {
    Type* f = e->ty;
    bool fn = f->kind == TypeKind::Ptr && to->kind == TypeKind::Ptr && f->base->kind == TypeKind::Func
        && to->base->kind == TypeKind::Func;
    if ((!fn && (f->kind == TypeKind::Ptr || to->kind == TypeKind::Ptr)) || (in_runtime() && soft_depth == 0) || !f->mem_of->is_class()
        || !to->mem_of->is_class() || (in_template_code() && f->mem_of->sd != to->mem_of->sd))
        return;
    if (fn && (f->pcv != to->pcv || f->mem_of->sd == to->mem_of->sd || !is_base_of(f->mem_of, to->mem_of, nullptr))) return;
    if ((f->mem_of->sd == to->mem_of->sd || is_base_of(f->mem_of, to->mem_of, nullptr))
        && (fn || (same_type(f->base, to->base) && !(f->base->cv & ~to->base->cv)))) {
        if (f->mem_of->sd == to->mem_of->sd) return;
        if (!nv_base_offset(f->mem_of, to->mem_of, nullptr) || base_subobjects(f->mem_of, to->mem_of) != 1) {
            if (sfinae_fails(true)) return;
            if (nv_base_offset(f->mem_of, to->mem_of, nullptr))
                fatal(e->loc, "'{}' is an ambiguous base of '{}'", Types::display(f->mem_of),
                      Types::display(to->mem_of));
            fatal(e->loc, "pointer to member conversion via virtual base '{}'", Types::display(f->mem_of));
        }
        check_base_access(f->mem_of, to->mem_of, e->loc);
        return;
    }
    if (!fn && f->mem_of->sd == to->mem_of->sd && qual_converts(f, to)) return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, to}});
    fatal(e->loc, "cannot convert '{}' to '{}'", Types::display(f), Types::display(to));
}

[[gnu::always_inline]] bool Parser::implicit_conv_candidate(const Expr* e, const Type* to) {
    const Type* f = e->ty;
    return f && (u8(u8(f->kind) - u8(TypeKind::Ptr)) <= 2
                 || to->kind == TypeKind::Ptr);
}

[[gnu::noinline]] void Parser::implicit_conv_test(Expr* e, Type* to) {
    Type* f = e->ty;
    if (f == to) return;
    if (to->kind == TypeKind::Ptr && !to->mem_of && to->base->kind == TypeKind::Func
        && (f->kind == TypeKind::Func || (f->kind == TypeKind::Ptr && !f->mem_of && f->base->kind == TypeKind::Func)))
        return fn_ptr_conv_check(e, to);
    bool from_ptr = f->kind == TypeKind::Ptr || f->kind == TypeKind::Array || f->kind == TypeKind::Func;
    if (!cxx() && from_ptr && to->kind == TypeKind::Ptr) return c_ptr_conv_check(e, to);
    if (from_ptr ? (to->kind == TypeKind::Ptr ? (f->base != to->base || to->nullp) && cxx()
                                              : to->is_integer() || to->is_float())
                 : to->kind == TypeKind::Ptr && (f->is_integer() || f->is_float() || (is_i128(f) && !f->bitw)))
        implicit_conv_check(e, to);
}

[[gnu::noinline]] void Parser::fn_ptr_conv_check(Expr* e, Type* to) {
    if (in_runtime() || in_template_code() || e->kind == ExprKind::InitList) return;
    Type* ft;
    if (e->kind == ExprKind::FuncRef) {
#if FTLC_CUDA
        if (names_several(e) || template_refs_.contains(e->fn)
#else
        if (e->fn->next_overload || template_refs_.contains(e->fn) || overload_refs_.contains(e)
#endif
            || mixed_refs_.contains(e) || target_overload(e, to->base))
            return;
        ft = visible_func_type(e->fn);
    } else {
        ft = e->ty->kind == TypeKind::Func ? e->ty : e->ty->base;
    }
    Type* tt = to->base;
    if (ft == tt) return;
    auto int_differs = [&](this auto& self, Type* x, Type* y) -> bool {
        x = Types::unqual(x), y = Types::unqual(y);
        if (x->kind == TypeKind::Ptr && y->kind == TypeKind::Ptr) return self(x->base, y->base);
        return x != y && x->is_integer() && y->is_integer() && !x->is_enum && !y->is_enum && !same_type(x, y);
    };
    auto int_sign_differs = [&](Type* a, Type* b) {
        if (int_differs(a->base, b->base)) return true;
        for (usize i = 0; i < a->params.size() && i < b->params.size(); ++i)
            if (int_differs(a->params[i], b->params[i])) return true;
        return false;
    };
    bool ok = cxx() ? same_signature(ft, tt) && same_type(ft->base, tt->base) && (!tt->nx || ft->nx)
                    : c_compatible_fn(ft, tt)
            && (ft->noproto || tt->noproto || c_types_compatible(ft, tt) || !int_sign_differs(ft, tt));
    if (ok) return;
    Type* shown = ptr(ft);
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, shown}, {DiagEntity::Type, to}});
    fatal_printf(e->loc, cxx() ? "invalid conversion from '%s' to '%s'" : "incompatible function pointer types: '%s' to '%s'",
          Types::display(shown).c_str(), Types::display(to).c_str());
}

bool Parser::c_types_compatible(Type* a, Type* b) {
    a = Types::unqual(a), b = Types::unqual(b);
    if (a == b) return true;
    if (a->kind != b->kind || a->is_enum != b->is_enum) return false;
    if (a->is_integer() && c_enum(a) && c_enum(b)) return false;
    switch (a->kind) {
        case TypeKind::Ptr:
            return a->pcv == b->pcv && a->const_pointee == b->const_pointee && a->base->vol == b->base->vol && a->base->cv == b->base->cv
                && c_types_compatible(a->base, b->base);
        case TypeKind::Array:
            if (a->count != b->count && a->count != Type::unknown_count && b->count != Type::unknown_count
                && !a->vla() && !b->vla())
                return false;
            return a->base->cv == b->base->cv && a->base->vol == b->base->vol && c_types_compatible(a->base, b->base);
        case TypeKind::Func: {
            if (!c_types_compatible(a->base, b->base)) return false;
            if (c_before_c23 && (a->noproto || b->noproto)) {
                Type* p = a->noproto ? b : a;
                if (p->noproto) return true;
                if (p->variadic) return false;
                for (Type* t : p->params) {
                    Type* u = Types::unqual(t);
                    if (u->kind == TypeKind::Float || (u->is_integer() && u->size < 4)) return false;
                }
                return true;
            }
            if (a->params.size() != b->params.size() || a->variadic != b->variadic) return false;
            for (usize i = 0; i < a->params.size(); ++i)
                if (!c_types_compatible(a->params[i], b->params[i])) return false;
            return true;
        }
        default: return same_type(a, b);
    }
}

bool Parser::c_compatible_fn(const Type* a, const Type* b) {
    if (!c_compatible(a->base, b->base, 0)) return false;
    if (c_before_c23 && ((a->params.empty() && !a->variadic) || (b->params.empty() && !b->variadic)))
        return true;
    if (a->params.size() != b->params.size() || a->variadic != b->variadic) return false;
    for (usize i = 0; i < a->params.size(); ++i)
        if (!c_compatible(a->params[i], b->params[i], 0)) return false;
    return true;
}

bool Parser::c_compatible(const Type* a, const Type* b, int depth) {
    a = Types::unqual(const_cast<Type*>(a)), b = Types::unqual(const_cast<Type*>(b));
    if (a == b || depth > 8) return true;
    if (a->is_integer() && b->is_integer()) return a->size == b->size && (a->kind == TypeKind::Bool) == (b->kind == TypeKind::Bool);
    if (a->kind != b->kind) return false;
    switch (a->kind) {
        case TypeKind::Ptr:
        case TypeKind::Array: return c_compatible(a->base, b->base, depth + 1);
        case TypeKind::Func: return depth > 0 ? c_compatible_fn(a, b) : true;
        case TypeKind::Struct:
            return !a->sd || !b->sd || a->sd == b->sd
                || (a->sd->name && a->sd->name == b->sd->name && a->sd->def_unit != b->sd->def_unit);
        default: return a->size == b->size;
    }
}

[[gnu::noinline]] void Parser::implicit_conv_check(Expr* e, Type* to) {
    Type* f = e->ty;
    if (f->kind == TypeKind::Ptr && f->mem_of) return;
    const char* how = nullptr;
    if (f->kind == TypeKind::Ptr && f->nullp) {
        if (!to->is_arith() || to->mem_of || (!cxx() && to->kind == TypeKind::Bool)) return;
        how = "cannot convert '%s' to '%s'";
    } else if (f->is_float()) {
        how = "cannot convert '%s' to '%s'";
    } else if (f->is_integer() || is_i128(f)) {
        if (to->mem_of || (e->kind == ExprKind::Int && e->ival == 0)) return;
        if (i64 v; !cxx() && constant_int(e, &v) && v == 0) return;
        auto zero128 = [&](auto& self, Expr* x) -> bool {
            while (x->a && (x->kind == ExprKind::Deref || x->kind == ExprKind::Cast || x->kind == ExprKind::Comma
                            || x->kind == ExprKind::AddrOf || x->kind == ExprKind::Assign))
                x = x->kind == ExprKind::Assign ? x->b : x->a;
            if (x->kind == ExprKind::Cond) return self(self, x->b) && self(self, x->c);
            if (x->kind == ExprKind::InitList)
                return std::ranges::all_of(x->args(), [](const Expr* w) { return w->kind == ExprKind::Int && !w->ival; });
            if (i64 v; x->kind != ExprKind::Call) return x->ty->is_integer() && constant_int(x, &v) && !v;
            for (Expr* a : x->args())
                if (a->ty->kind != TypeKind::Ptr) return self(self, a);
            return false;
        };
        if (is_i128(f) && zero128(zero128, e)) return;
        if (to->nullp) {
            if (!cxx()) return;
            how = "cannot convert '%s' to '%s'";
        } else {
            how = cxx() ? "invalid conversion from '%s' to '%s'"
                        : "conversion from '%s' to '%s' makes a pointer from an integer without a cast";
        }
    } else if (to->is_float()) {
        how = "cannot convert '%s' to '%s'";
    } else if (to->is_integer() && to->kind != TypeKind::Bool) {
        how = cxx() ? "invalid conversion from '%s' to '%s'"
                    : "conversion from '%s' to '%s' makes an integer from a pointer without a cast";
    } else if (to->nullp && f->kind != TypeKind::Func) {
        if (e->kind == ExprKind::Int && e->ival == 0) return;
        how = "cannot convert '%s' to '%s'";
    } else if (to->kind == TypeKind::Ptr && !to->nullp && !to->mem_of && f->kind != TypeKind::Func) {
        Type* tb = Types::unqual(to->base);
        Type* fb = Types::unqual(f->base);
        if (tb->kind == TypeKind::Void || tb == fb || fb->kind == TypeKind::Void) return;
        if (tb->is_class() && fb->is_class() && tb->sd && fb->sd) {
            if (tb->sd != fb->sd) complete_lazy(fb);
            if (tb->sd != fb->sd && !is_base_of(tb, fb, nullptr)) how = "cannot convert '%s' to '%s'";
        } else if (cxx() && (tb->is_owning() || fb->is_owning()) && fb->kind != TypeKind::Array && !same_type(tb, fb)) {
            if (fb->is_class() && fb->sd) complete_lazy(fb);
            if (!lib_base_of(tb, fb) && !(fb->is_class() && is_base_of(tb, fb, nullptr))) how = "cannot convert '%s' to '%s'";
        } else if (tb->is_arith() && fb->is_arith() && !tb->is_enum && !fb->is_enum && !same_type(tb, fb)
                   && !(tb->mem_of && fb->mem_of && similar_ptr(ptr(f->base), to))) {
            how = "cannot convert '%s' to '%s'";
        } else if (cxx() && ((tb->is_class() && tb->sd && (fb->is_arith() || fb->kind == TypeKind::Ptr))
                             || (fb->is_class() && fb->sd && (tb->is_arith() || tb->kind == TypeKind::Ptr)))) {
            how = "cannot convert '%s' to '%s'";
        }
    }
    if (!how || (in_template_code() && (in_pattern_ || in_runtime()) && !(soft_depth > 0 && !in_pattern_))
        || e->kind == ExprKind::InitList)
        return;
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, f}, {DiagEntity::Type, to}});
    Type* shown = f->kind == TypeKind::Array || f->kind == TypeKind::Func
        ? ptr(f->kind == TypeKind::Func ? f : cxx() && e->kind == ExprKind::Str ? qual(f->base, Type::cv_const) : f->base)
        : f;
    if (conv_ctx_.e == e && cxx() && how[0] == 'c')
        conversion_error(e, to);
    fatal_printf(e->loc, how, !cxx() && shown->nullp ? "nullptr_t" : Types::display(shown).c_str(), Types::display(to).c_str());
}

[[gnu::noinline]] void Parser::c_ptr_conv_check(Expr* e, Type* to) {
    Type* f = e->ty;
    if (in_runtime() || (fn_ && (fn_->fp_thunk || fn_->dispatcher)) || f->kind == TypeKind::Func || to->nullp
        || e->kind == ExprKind::InitList)
        return;
    Type* fb = Types::unqual(f->base);
    Type* tb = Types::unqual(to->base);
    auto sign_only = [](const Type* a, const Type* b) {
        return a->is_integer() && b->is_integer() && a->kind != TypeKind::Bool && b->kind != TypeKind::Bool
            && a->size == b->size && a->bitw == b->bitw
            && (a->is_enum || b->is_enum || a->size == 1
                || (a->alt == b->alt && (u8(a->kind) - 2) / 2 == (u8(b->kind) - 2) / 2));
    };
    auto compatible = [&, parser = this](this auto& self, Type* a, Type* b, bool top = true) -> bool {
        a = Types::unqual(a), b = Types::unqual(b);
        if (a == b) return true;
        if (top && a->kind == TypeKind::Array && b->kind == TypeKind::Array
            && (a->count == b->count || a->count < 0 || b->count < 0))
            return self(a->base, b->base);
        if (a->kind == TypeKind::Struct && b->kind == TypeKind::Struct)
            return !a->sd || !b->sd || a->sd == b->sd
                || (a->sd->name && a->sd->name == b->sd->name && a->sd->def_unit != b->sd->def_unit);
        if (a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr && a->base->kind != TypeKind::Func)
            return a->pcv == b->pcv && a->const_pointee == b->const_pointee && a->base->vol == b->base->vol && self(a->base, b->base, false);
        return parser->c_types_compatible(a, b);
    };
    Type* shown = f->kind == TypeKind::Array ? ptr(f->base) : f;
    int level = warn_permerror(Warn::IncompatiblePointerTypes);
    if (level && fb != tb && fb->kind != TypeKind::Void && tb->kind != TypeKind::Void && !sign_only(fb, tb)
        && !compatible(fb, tb)) {
        const char* how = "incompatible pointer types: '%s' to '%s'";
        if (tu_main_lines_ || level == 1 || c_stdc_version < 199901) {
            if (warn_on(Warn::IncompatiblePointerTypes))
                warning_printf(Warn::IncompatiblePointerTypes, e->loc, how, Types::display(shown).c_str(),
                        Types::display(to).c_str());
            return;
        }
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, shown}, {DiagEntity::Type, to}});
        fatal_printf(e->loc, how, Types::display(shown).c_str(), Types::display(to).c_str());
    }
    const Expr* obj = e->kind == ExprKind::AddrOf ? e->a : f->kind == TypeKind::Array ? e : nullptr;
    bool drops_const = (f->const_pointee || (obj && obj->kind == ExprKind::Var && obj->var->is_const && !string_literal_type(e)))
        && !to->const_pointee;
    auto vol = [](const Type* p) {
        return p->base->elem()->vol || ((p->pcv | p->base->cv) & Type::cv_volatile);
    };
    bool drops_vol =
        (f->kind == TypeKind::Ptr ? vol(f) : f->base->elem()->vol) && !vol(to) && to->base->kind != TypeKind::Void;
    if ((drops_const || drops_vol) && warn_on(Warn::DiscardedQualifiers))
        warning(Warn::DiscardedQualifiers, e->loc, "conversion to '{}' discards the '{}' qualifier of the pointed-to type",
                Types::display(to), drops_const ? "const" : "volatile");
}

bool Parser::library_instance(const Func* f) {
    return f->inst_of && f->inst_of->runtime;
}

Func* Parser::cleanup_marker() {
    next();
    next();
    Token f = expect(Tok::Ident);
    expect(Tok::RParen);
    Func* cf = nullptr;
    if (cxx() && fn_ && fn_->cls && fn_->cls->is_struct() && fn_->cls->sd)
        for (Func* m : methods_named(fn_->cls->sd, f.sym))
            if (m->is_static && !cf) cf = m;
    const Entry* e = cf ? nullptr : lookup(f.sym);
    if (!cf && (!e || e->kind != EntryKind::Func))
        fatal(f.loc(), "'cleanup' argument '{}' is not a function", String(interner().name(f.sym)));
    return cf ? cf : static_cast<Func*>(e->p);
}

Type* Parser::declarator(DeclSpec& ds, u32* name, Vec<Var*>* params, bool direct_init) {
    if (ds.memptr_cleared) ds.is_const = ds.memptr_const, ds.const_kw = ds.memptr_const_kw, ds.memptr_cleared = false;
    memptr_cv_taken_ = false;
    spec_const_ = ds.is_const;
    spec_const_kw_ = ds.const_kw;
    spec_cv_ = ds.cv;
    last_contracts_ = 0;
#if FTLC_CUDA
    const usize from = pos_;
#endif
    Type* t = declarator(ds.ty, name, params, direct_init);
#if FTLC_CUDA
    if (OpenMP::threadprivate_used && name) [[unlikely]] {
        if (exchange(ds.threadprivate, false)) ds.is_tls = false;
        const auto marked = [&](const Token& x) {
            return x.kind == Tok::Ident && x.sym == *name && (x.suffix & OpenMP::SufThreadPrivate);
        };
        ds.threadprivate = !ds.is_tls && std::any_of(&toks_[from], &toks_[pos_], marked);
        ds.is_tls |= ds.threadprivate;
    }
#endif
    if (contract_words_) [[unlikely]]
        declarator_contracts(t, name, ds.is_typedef);
    if (exchange(memptr_cv_taken_, false) && ds.is_const) {
        ds.memptr_cleared = true, ds.memptr_const = ds.is_const, ds.memptr_const_kw = ds.const_kw;
        ds.is_const = ds.const_kw = false;
    }
    declarator_packed_ = ds.packed;
    if (is_ident(S___ftl_packed_field)) next(), declarator_packed_ = true;
    static const u32 sym_decl_align = interner().intern("__ftl_decl_align");
    if (ds.spec_align != ~0u) ds.align = exchange(ds.spec_align, ~0u);
    if (ds.own_cleanup) ds.cleanup = ds.spec_cleanup, ds.own_cleanup = false;
    for (; peek().kind == Tok::Ident && peek(1).kind == Tok::LParen && (peek().sym == S___ftl_cleanup || peek().sym == sym_decl_align);) {
        if (peek().sym == S___ftl_cleanup) {
            if (!ds.own_cleanup) ds.spec_cleanup = ds.cleanup, ds.own_cleanup = true;
            ds.cleanup = cleanup_marker();
            continue;
        }
        SrcLoc at = next().loc();
        next();
        i64 al = is_type_start(0) ? i64(type_name()->align) : const_int(conditional());
        expect(Tok::RParen);
        check_alignment(al, at);
        if (cxx()) {
            ds.spec_align = ds.align;
            ds.align = std::max(ds.align, u32(al));
        } else if (al > t->align && t->kind != TypeKind::Void && t->kind != TypeKind::Func) {
            t = aligned_type(t, u32(al));
        }
    }
    return t;
}

Vec<Expr*> Parser::unevaluated_args() {
    usize tmark = temps_.size();
    Override sv_fn(fn_, fn_);
    if (!fn_) fn_ = global_init_func();
    auto a = parse_args();
    if (temps_.size() > tmark) temps_.resize(tmark);
    return a;
}

Type* Parser::ref_cv(Type* base, u8 cv) {
    Type* r = Types::ref(base);
    r->pcv |= cv;
    return r;
}

Expr* Parser::unparenthesized_call(usize name_end, usize a, usize e) {
    Vec<Token> tk(toks_.begin() + (pos_ + 1), toks_.begin() + name_end);
    tk.insert(tk.end(), toks_.begin() + a, toks_.begin() + (e + 1));
    Expr* r = parse_synthetic(tk, false);
    pos_ = e + 1;
    return r;
}

bool Parser::paren_array_declarator(usize k) const {
    if (peek(k + 1).kind != Tok::LBrack || peek(k + 2).kind == Tok::LBrack) return false;
    k = closer(pos_ + k + 1) - pos_;
    return peek(k + 1).kind == Tok::RParen || peek(k + 1).kind == Tok::LBrack;
}

#if FTLC_CUDA
usize Parser::member_pointer_star(usize k) const {
    if (peek(k).kind == Tok::ColonColon) ++k;
    if (peek(k).kind != Tok::Ident) return 0;
    while (peek(k).kind == Tok::Ident) {
        ++k;
        if (peek(k).kind == Tok::Lt) {
            usize end = angle_end(pos_ + k);
            if (!end) return 0;
            k = end - pos_;
        }
        if (peek(k).kind != Tok::ColonColon) return 0;
        ++k;
    }
    return peek(k).kind == Tok::Star ? k : 0;
}

#endif
bool Parser::nested_declarator() const {
    Tok t1 = peek(1).kind;
#if FTLC_CUDA
    if (t1 == Tok::LParen) return peek(2).kind != Tok::RParen && (!is_type_start(2) || member_pointer_star(2));
#else
    if (t1 == Tok::LParen) return peek(2).kind != Tok::RParen && !is_type_start(2);
#endif
    if (t1 == Tok::LBrack) return paren_array_declarator(0);
    return t1 == Tok::Ident && (peek(2).kind == Tok::LBrack || (!cxx() && peek(2).kind == Tok::LParen))
        && !is_type_start(1);
}

bool Parser::lib_attr_ahead() const {
    const Token& t = toks_[pos_];
    return t.kind == Tok::Ident ? t.sym == S___attribute__ : t.kind == Tok::LBrack && toks_[pos_ + 1].kind == Tok::LBrack;
}

void Parser::lint_install() {
    w_self_assign_ = warn_on(Warn::SelfAssign);
    w_redundant_ = warn_on(Warn::RedundantExpr);
    w_dup_cond_ = warn_on(Warn::DuplicatedCond);
    w_dup_br_ = warn_on(Warn::DuplicatedBranches);
    w_catch_value_ = warn_on(Warn::CatchValue);
    w_virt_ctor_ = warn_on(Warn::VirtualInCtor);
    w_fallthrough_ = warn_on(Warn::ImplicitFallthrough);
    w_array_bounds_ = warn_on(Warn::ArrayBounds);
    w_container_call_ = cxx() && (warn_on(Warn::ContainerSizeEmpty) || warn_on(Warn::UseContains));
    bool fields = warn_on(Warn::UnusedField) && Plugin::whole_program;
    w_ufield_ = (fields || (cxx() && warn_on(Warn::UnusedPrivateField))) && !sym_support_mark_;
}

static bool lint_volatile(const Type* t) { return t && (t->vol || (t->cv & Type::cv_volatile)); }

bool Parser::lint_pure(const Expr* e) {
    if (!e) return true;
    switch (e->kind) {
        case ExprKind::Call:     case ExprKind::Assign:  case ExprKind::PreInc:
        case ExprKind::PostInc:  case ExprKind::Syscall: case ExprKind::StmtExpr:
        case ExprKind::InitList: case ExprKind::Desig:   case ExprKind::Comma:
        case ExprKind::Str: return false;
        default: break;
    }
    if (lint_volatile(e->ty)) return false;
    if (e->kind == ExprKind::Var && e->var && ((e->var->cv & Var::obj_vol) || lint_volatile(e->var->ty))) return false;
    if (e->kind == ExprKind::Member && e->a && e->a->ty && e->a->ty->sd)
        for (const Field& f : e->a->ty->sd->fields)
            if (f.offset == u32(e->ival) && f.is_volatile && f.ty == e->ty) return false;
    if (e->kind == ExprKind::Deref && e->a && e->a->ty && e->a->ty->is_ptr() && (e->a->ty->pcv & Type::cv_volatile))
        return false;
    return lint_pure(e->a) && lint_pure(e->b) && lint_pure(e->third());
}

bool Parser::lint_same(const Expr* a, const Expr* b) {
    if (!a || !b) return a == b;
    if (a->kind != b->kind || a->ty != b->ty || a->bit_width != b->bit_width || a->bit_offset != b->bit_offset)
        return false;
    switch (a->kind) {
        case ExprKind::Float:
            if (std::bit_cast<u64>(a->fval) != std::bit_cast<u64>(b->fval)) return false;
            break;
        case ExprKind::Var:
        case ExprKind::FuncRef:
            if (a->var != b->var) return false;
            break;
        case ExprKind::Int:
            if (a->var != b->var) return false;
            [[fallthrough]];
        default:
            if (a->ival != b->ival) return false;
    }
    if (Expr::has_args(a->kind) || a->kind == ExprKind::StmtExpr) return false;
    return lint_same(a->a, b->a) && lint_same(a->b, b->b) && lint_same(a->third(), b->third());
}

static Pair<u64, u8> lint_tok_value(const Token& x) {
    switch (x.kind) {
        case Tok::Ident: return {x.sym, 0};
        case Tok::IntLit:
        case Tok::CharLit: return {u64(x.ival), x.suffix};
        case Tok::FloatLit: return {std::bit_cast<u64>(x.fval), x.suffix};
        case Tok::StrLit:
        case Tok::PPNumber:
        case Tok::EmbedLit:
        case Tok::PluginLit:
        case Tok::LazyBody: return {x.str, 0};
        default: return {};
    }
}

bool Parser::lint_toks_equal(usize a0, usize a1, usize b0, usize b1) const {
    if (a1 - a0 != b1 - b0 || a1 <= a0) return false;
    for (usize i = 0; i < a1 - a0; ++i) {
        const Token &x = toks_[a0 + i], &y = toks_[b0 + i];
        if (x.kind != y.kind || lint_tok_value(x) != lint_tok_value(y)) return false;
    }
    return true;
}

u64 Parser::lint_toks_hash(usize a0, usize a1) const {
    u64 h = a1 - a0;
    auto mix = [&](u64 v) { h = (h ^ v) * 0x9e3779b97f4a7c15ULL; };
    for (usize k = a0; k < a1; ++k) {
        auto [v, sfx] = lint_tok_value(toks_[k]);
        mix(u64(toks_[k].kind)), mix(v), mix(sfx);
    }
    return h;
}

bool Parser::lint_macro_free(usize a0, usize a1) const {
    if (a1 <= a0 || a1 > toks_.size()) return false;
    for (usize k = a0; k < a1; ++k) {
        const Token& t = toks_[k];
        if (!t.line) return false;
        if (k > a0) {
            const Token& p = toks_[k - 1];
            if (t.line < p.line || (t.line == p.line && t.col <= p.col)) return false;
        }
        if (macro_start_at(t.loc())) return false;
    }
    return true;
}

static bool lint_has_var(const Expr* e) {
    if (!e) return false;
    if (e->kind == ExprKind::Var) return true;
    if (e->kind == ExprKind::Int || e->kind == ExprKind::Float) return false;
    return lint_has_var(e->a) || lint_has_var(e->b) || lint_has_var(e->third());
}

static bool lint_in_instance(const Func* f) {
    for (int n = 0; f && n < 16; ++n) {
        if (f->inst_depth || f->tmpl_inst || interner().name(f->name).find('<') != StringView::npos) return true;
        if (!f->cls || !f->cls->sd) return false;
        if (interner().name(f->cls->sd->name).find('<') != StringView::npos) return true;
        if (!f->cls->sd->is_closure) return false;
        f = f->cls->sd->closure_of;
    }
    return false;
}

static String lint_text(const Vec<Token>& toks, usize a, usize b, usize max = 40) {
    if (b <= a) return {};
    String s = diag_source_text(toks[a].loc(), toks[b - 1].loc());
    return s.size() > max ? String() : s;
}

static bool lint_similar_name(StringView m, StringView p) {
    if (m == p || m.empty() || p.empty()) return false;
    auto core = [](StringView s) {
        while (!s.empty() && s.front() == '_') s.remove_prefix(1);
        while (!s.empty() && s.back() == '_') s.remove_suffix(1);
        for (StringView pre : {StringView("m_"), StringView("new_"), StringView("the_"), StringView("in_")})
            if (s.size() > pre.size() && s.starts_with(pre)) s.remove_prefix(pre.size());
        return s;
    };
    StringView a = core(m), b = core(p);
    if (a.empty() || b.empty()) return false;
    if (a.size() != b.size()) return false;
    for (usize i = 0; i < a.size(); ++i)
        if ((a[i] | 0x20) != (b[i] | 0x20)) return false;
    return true;
}

void Parser::warn_self_assign(const Expr* l, const Expr* r, usize l0, usize op_at) {
    if (!l->ty || l->ty->is_struct() || l->ty->kind == TypeKind::Array) return;
    while (r->kind == ExprKind::Cast && r->ty == l->ty && r->a) r = r->a;
    if (!lint_same(l, r) || !lint_pure(l) || l->kind == ExprKind::Int || in_runtime()) return;
    if (!l->is_lvalue()) return;
    auto skip_this = [&](usize k) {
        return toks_[k].kind == Tok::Ident && toks_[k].sym == S_this && toks_[k + 1].kind == Tok::Arrow ? k + 2 : k;
    };
    usize a0 = skip_this(l0), b0 = skip_this(op_at + 1);
    if (!lint_toks_equal(a0, op_at, b0, pos_)) return;
    if (!lint_macro_free(l0, pos_)) return;
    String lt = lint_text(toks_, l0, op_at, 60);
    if (lt.empty() || diag_quiet()) {
        if (!lt.empty()) warning(Warn::SelfAssign, toks_[l0].loc(), "'{}' is assigned to itself", lt);
        return;
    }
    if (u32 n = diag_span_len(toks_[l0].loc(), toks_[pos_ - 1].loc())) diag_span(toks_[l0].loc(), n);
    if (l->kind == ExprKind::Member && fn_ && fn_->cls && toks_[op_at - 1].kind == Tok::Ident) {
        StringView mn = interner().name(toks_[op_at - 1].sym);
        for (const Var* p : fn_->params) {
            if (!p || !p->name) continue;
            StringView pn = interner().name(p->name);
            if (!lint_similar_name(mn, pn)) continue;
            diag_help("did you mean 'this->{} = {}'? the parameter is named '{}'", mn,
                      pn, pn);
            break;
        }
    }
    warning(Warn::SelfAssign, toks_[l0].loc(), "'{}' is assigned to itself", lt);
}

void Parser::warn_redundant_expr(ExprKind op, const Expr* l, const Expr* r, usize l0, usize op_at) {
    usize r0 = op_at + 1, r1 = pos_;
    if (r1 <= r0 || op_at <= l0 || in_runtime()) return;
    if (!l->ty || !r->ty || l->ty->is_struct() || r->ty->is_struct()) return;
    const char* ops = op == ExprKind::LogAnd ? "&&" : op == ExprKind::LogOr ? "||" : op == ExprKind::Eq ? "=="
                    : op == ExprKind::Ne ? "!=" : op == ExprKind::Sub ? "-" : op == ExprKind::BitXor ? "^" : "&";
    enum { Same, Negated, Zero } kind;
    auto whole_operand = [&](usize b, usize e) {
        for (usize k = b; k < e; k = top_next(k)) {
            Tok t = toks_[k].kind;
            if (opens(t) || closes(t) || t == Tok::Ident || t == Tok::IntLit || t == Tok::FloatLit || t == Tok::CharLit
                || t == Tok::StrLit || t == Tok::Dot || t == Tok::Arrow || t == Tok::ColonColon || t == Tok::Bang
                || t == Tok::Tilde || keyword_text(t))
                continue;
            return false;
        }
        return true;
    };
    if (op == ExprKind::BitAnd) {
        if (r1 != r0 + 1 || toks_[r0].kind != Tok::IntLit || toks_[r0].ival != 0 || !l->ty->is_integer()) return;
        if (!diag_source_at(toks_[r0].loc(), "0")) return;
        kind = Zero;
    } else if (lint_toks_equal(l0, op_at, r0, r1)) {
        kind = Same;
    } else if ((op == ExprKind::LogAnd || op == ExprKind::LogOr)
               && ((toks_[r0].kind == Tok::Bang && whole_operand(r0 + 1, r1) && lint_toks_equal(l0, op_at, r0 + 1, r1))
                   || (toks_[l0].kind == Tok::Bang && whole_operand(l0 + 1, op_at)
                       && lint_toks_equal(l0 + 1, op_at, r0, r1)))) {
        kind = Negated;
    } else {
        return;
    }
    if (kind == Same) {
        if ((op == ExprKind::Eq || op == ExprKind::Ne || op == ExprKind::Sub) && (l->ty->is_float() || is_sf(l->ty)))
            return;
        if ((op == ExprKind::Sub || op == ExprKind::BitXor) && !l->ty->is_integer()) return;
        if ((op == ExprKind::Eq || op == ExprKind::Ne) && toks_[l0].kind == Tok::Amp) return;
        if ((op == ExprKind::Eq || op == ExprKind::Ne) && (class_inst_depth_ || lint_in_instance(fn_))) return;
    }
    if (!lint_pure(l) || !lint_pure(r) || !lint_has_var(l) || !lint_macro_free(l0, r1)) return;
    String a = kind == Negated && toks_[l0].kind == Tok::Bang ? lint_text(toks_, l0 + 1, op_at)
                                                                 : lint_text(toks_, l0, op_at);
    String whole = lint_text(toks_, l0, r1, 80);
    if (a.empty() || whole.empty()) return;
    if (!diag_quiet()) {
        if (u32 n = diag_span_len(toks_[l0].loc(), toks_[r1 - 1].loc())) diag_span(toks_[l0].loc(), n);
        if (kind == Same && (op == ExprKind::LogAnd || op == ExprKind::LogOr))
            diag_label("did you mean another variable on one side?");
    }
    switch (kind) {
        case Same:
            if (op == ExprKind::LogAnd || op == ExprKind::LogOr)
                warning(Warn::RedundantExpr, toks_[l0].loc(), "both sides of '{}' are '{}'", ops, a);
            else
                warning(Warn::RedundantExpr, toks_[l0].loc(), "both sides of '{}' are '{}': it is always {}", ops,
                        a, op == ExprKind::Eq ? "true" : op == ExprKind::Ne ? "false" : "0");
            break;
        case Negated:
            warning(Warn::RedundantExpr, toks_[l0].loc(), "'{}' is always {}", whole,
                    op == ExprKind::LogOr ? "true" : "false");
            break;
        case Zero: warning(Warn::RedundantExpr, toks_[l0].loc(), "'{}' is always 0", whole); break;
    }
}

void Parser::dup_cond_add(const Expr* c, usize from, usize to) {
    dup_chain_.push_back({c, from, to});
    constexpr usize hashed_from = 16;
    usize nc = dup_chain_.size() - dup_base_;
    if (nc == hashed_from)
        for (usize i = dup_base_; i < dup_chain_.size(); ++i)
            dup_chain_[i].hash = lint_toks_hash(dup_chain_[i].from, dup_chain_[i].to);
    else if (nc > hashed_from) dup_chain_.back().hash = lint_toks_hash(from, to);
    if (nc < 2 || in_runtime()) return;
    u64 h = dup_chain_.back().hash;
    auto pure = [&](DupCond& d) { return d.pure < 0 ? (d.pure = lint_pure(d.e)) : d.pure == 1; };
    for (usize i = dup_base_; i + 1 < dup_chain_.size(); ++i) {
        const DupCond& d = dup_chain_[i];
        if (d.hash != h || !lint_same(d.e, c) || !lint_toks_equal(d.from, d.to, from, to)
            || !std::all_of(dup_chain_.begin() + i, dup_chain_.end(), pure))
            continue;
        if (!lint_macro_free(from, to) || !lint_macro_free(d.from, d.to)) break;
        const char* file = nullptr;
        u32 fl = 0;
        u32 first_line = toks_[d.from].line;
        if (diag_line_file(first_line, &file, &fl)) first_line = fl;
        if (!diag_quiet()) {
            if (u32 n = diag_span_len(toks_[from].loc(), toks_[to - 1].loc())) diag_span(toks_[from].loc(), n);
            u32 n0 = diag_span_len(toks_[d.from].loc(), toks_[d.to - 1].loc());
            diag_secondary(toks_[d.from].loc(), n0, "first tested here");
        }
        warning(Warn::DuplicatedCond, toks_[from].loc(), "line %u tests the same condition, so this branch never runs",
                first_line);
        break;
    }
}

void Parser::warn_dup_branches(usize t0, usize t1, usize e0, usize e1, bool cond_op) {
    if (t1 <= t0 || e1 <= e0 || in_runtime()) return;
    if (std::all_of(toks_.begin() + t0, toks_.begin() + t1, [](const Token& k) {
            return k.kind == Tok::Semi || k.kind == Tok::LBrace || k.kind == Tok::RBrace;
        }))
        return;
    if (!lint_toks_equal(t0, t1, e0, e1) || !lint_macro_free(t0, t1) || !lint_macro_free(e0, e1))
        return;
    if (std::any_of(toks_.begin() + t0, toks_.begin() + t1, [](const Token& k) {
            return k.kind == Tok::KwStatic || (k.kind == Tok::Ident && k.sym == u32(S_thread_local));
        }))
        return;
    if (!diag_quiet()) {
        if (u32 n = diag_span_len(toks_[e0].loc(), toks_[e1 - 1].loc())) diag_span(toks_[e0].loc(), n);
        u32 n0 = diag_span_len(toks_[t0].loc(), toks_[t1 - 1].loc());
        diag_secondary(toks_[t0].loc(), n0, "the same as this");
        diag_help(cond_op ? "the condition makes no difference: use one operand" :
                            "the condition makes no difference: keep one branch");
    }
    if (cond_op) warning(Warn::DuplicatedBranches, toks_[e0].loc(), "both branches of '?:' are the same");
    else warning(Warn::DuplicatedBranches, toks_[e0].loc(), "both branches of this 'if' do the same thing");
}

static void lint_find_method(const StructDef* sd, u32 name, bool* all_const, bool* found) {
    for (const Func* m : sd->methods)
        if (m->method == name) {
            *found = true;
            if (!m->const_method) *all_const = false;
        }
    for (const BaseSpec& b : sd->bases)
        if (b.ty && b.ty->sd) lint_find_method(b.ty->sd, name, all_const, found);
}

void Parser::warn_catch_value(Type* base, bool is_const, usize from, usize name_at) {
    if (in_runtime() || !base->sd || !lint_macro_free(from, pos_)) return;
    if ((!base->sd->polymorphic && !warn_explicit(Warn::CatchValue)) || is_sf(base) || base->sd->is_closure) return;
    String shown = shown_type(base);
    usize b0 = pos_ + 1, b1 = b0;
    if (b0 >= toks_.size() || toks_[pos_].kind != Tok::RParen || toks_[b0].kind != Tok::LBrace) return;
    b1 = closer(b0);
    enum : int { ReadsOnly, Changes, PassedOn };
    int use = ReadsOnly;
    bool rethrows = false, member_escapes = false;
    u32 nm = name_at ? toks_[name_at].sym : 0;
    for (usize k = b0 + 1; k < b1; ++k) {
        const Token& t = toks_[k];
        if (t.kind == Tok::Ident && t.sym == S_throw && toks_[k + 1].kind == Tok::Semi) rethrows = true;
        if (!nm || t.kind != Tok::Ident || t.sym != nm) continue;
        Tok prev = toks_[k - 1].kind, nx = toks_[k + 1].kind;
        if (prev == Tok::Dot || prev == Tok::Arrow || prev == Tok::ColonColon) continue;
        if (prev == Tok::PlusPlus || prev == Tok::MinusMinus) {
            use = std::max<int>(use, Changes);
            continue;
        }
        if (is_assign_or_incdec(nx)) {
            use = std::max<int>(use, Changes);
            continue;
        }
        if (prev == Tok::Ident && toks_[k - 1].sym == S_throw && nx == Tok::Semi) continue;
        if (nx == Tok::Dot && toks_[k + 2].kind == Tok::Ident) {
            Tok after = toks_[k + 3].kind;
            if (after == Tok::LParen) {
                bool all_const = true, found = false;
                lint_find_method(base->sd, toks_[k + 2].sym, &all_const, &found);
                if (!found) use = PassedOn;
                else if (!all_const) use = std::max<int>(use, Changes);
                continue;
            }
            if (is_assign_or_incdec(after))
                use = std::max<int>(use, Changes);
            else if (after == Tok::Dot || after == Tok::LBrack)
                use = PassedOn;
            else if (prev != Tok::KwReturn && prev != Tok::Shl)
                member_escapes = true;
            continue;
        }
        use = PassedOn;
    }
    if (use == Changes && rethrows) return;
    String decl = lint_text(toks_, from, pos_, 80);
    if (decl.empty()) return;
    String tname = lint_text(toks_, from, name_at ? name_at : pos_, 80);
    StringView nmv = nm ? interner().name(nm) : StringView();
    if (!diag_quiet()) {
        if (u32 n = diag_span_len(toks_[from].loc(), toks_[pos_ - 1].loc())) diag_span(toks_[from].loc(), n);
        bool ref_only = use == Changes || is_const;
        String fixed = (ref_only ? String() : String("const ")) + tname + "&" + (nm ? " " + String(nmv) : String());
        if (!ref_only) diag_fix_replace(toks_[from].loc(), 0, "const ");
        diag_fix_insert_after(toks_[(name_at ? name_at : pos_) - 1].loc(), "&");
        bool observable = base->sd->polymorphic || (base->sd->dtor && !base->sd->dtor->implicit);
        for (const Func* m : base->sd->methods)
            if (m->is_ctor && !m->implicit && !m->defaulted && m->ty->params.size() == m->hidden + 1u) {
                const Type* p0 = m->ty->params[m->hidden];
                observable |= p0->kind == TypeKind::Ref && p0->base->is_struct() && p0->base->sd == base->sd;
            }
        if (use == PassedOn || (member_escapes && use == ReadsOnly) || observable) diag_fix_suggest_only();
        if (use == Changes)
            diag_help("the handler changes '{}': catch by reference: '{}'", nmv,
                      fixed);
        else diag_help("catch by const reference: '{}'", fixed);
        diag_fix_no_preview();
    }
    if (base->sd->polymorphic)
        warning(Warn::CatchValue, toks_[from].loc(), "catching '{}' by value slices derived exceptions and copies it",
                shown);
    else warning(Warn::CatchValue, toks_[from].loc(), "catching '{}' by value copies it", shown);
}

static bool lint_similar_param(Type* a, Type* b) {
    auto strip = [](Type* t) {
        if (t->kind == TypeKind::Ref) t = t->base;
        return Types::unqual(t);
    };
    Type *x = strip(a), *y = strip(b);
    if (x == y) return true;
    if (x->is_arith() && y->is_arith()) return true;
    if (x->is_ptr() && y->is_ptr() && x->base && y->base && Types::unqual(x->base) == Types::unqual(y->base)) return true;
    return false;
}

static usize lint_name_tok(const Vec<Token>& toks, usize lo, usize hi, const Func* f) {
    if (!f->loc.line || hi <= lo) return 0;
    auto before = [](const Token& t, SrcLoc l) { return t.line < l.line || (t.line == l.line && t.col < l.col); };
    usize a = lo, b = hi;
    while (a < b) {
        usize m = a + (b - a) / 2;
        if (before(toks[m], f->loc)) a = m + 1;
        else b = m;
    }
    for (usize k = min(a, hi - 1), n = 0; k > lo && n < 64; --k, ++n)
        if (toks[k].kind == Tok::Ident && toks[k].sym == f->method && toks[k + 1].kind == Tok::LParen) return k;
    return 0;
}

Parser::DeclToks Parser::decl_toks(const Func* f) {
    DeclToks d;
    usize nt = lint_name_tok(toks_, user_start_, min(prog_end_, toks_.size()), f);
    if (!nt) return d;
    usize e = d.rparen = closer(nt + 1);
    for (Tok x; (x = toks_[e + 1].kind) == Tok::KwConst || x == Tok::KwVolatile || x == Tok::Amp || x == Tok::AmpAmp
                || x == Tok::KwNoexcept;)
        e = x == Tok::KwNoexcept && toks_[e + 2].kind == Tok::LParen ? closer(e + 2) : e + 1;
    d.name = nt, d.last = e;
    return d;
}

void Parser::lint_overrides(Type* st) {
    StructDef* sd = st->sd;
    bool want_missing = warn_on(Warn::MissingOverride);
    if (!want_missing || sd->bases.empty() || !sd->polymorphic) return;
    Vec<Func*> base_virtuals;
    auto collect = [&](auto& self, const StructDef* c) -> void {
        for (const BaseSpec& b : c->bases) {
            if (!b.ty || !b.ty->sd) continue;
            for (Func* v : b.ty->sd->methods)
                if (v->is_virtual && v->method && v->method != S_dtor && !v->is_ctor) base_virtuals.push_back(v);
            self(self, b.ty->sd);
        }
    };
    collect(collect, sd);
    if (base_virtuals.empty()) return;
    bool uses_override = any_of(sd->methods, [](const Func* m) { return m->is_override; });
    for (Func* m : sd->methods) {
        if (m->is_ctor || m->is_static || m->implicit || m->method == S_dtor || !m->method || m->runtime
            || m->tmpl_inst || !m->loc.line)
            continue;
        Func* over = nullptr;
        for (Func* v : base_virtuals)
            if (overrides(m, v)) over = v;
        StringView n = interner().name(m->method);
        if (over) {
            if (m->is_override || m->is_final || !uses_override) continue;
            String bn = shown_type(over->cls);
            DeclToks dt = decl_toks(m);
            usize nt = dt.name, e = dt.last;
            if (!nt || !lint_macro_free(nt, nt + 2)) continue;
            SrcLoc at = toks_[nt].loc();
            if (!diag_quiet()) {
                Tok nx = toks_[e + 1].kind;
                diag_span(at, u32(n.size()));
                String decl = lint_text(toks_, nt, e + 1, 100);
                if (!decl.empty() && (nx == Tok::Semi || nx == Tok::LBrace || nx == Tok::Assign)
                    && lint_macro_free(nt, e + 2)) {
                    diag_fix_insert_after(toks_[e].loc(), " override");
                    diag_help("'{} override'", decl);
                } else {
                    diag_help("mark it 'override'");
                }
                diag_fix_no_preview();
            }
            warning(Warn::MissingOverride, at, "'{}' overrides '{}::{}' but is not marked 'override'",
                    n, bn, n);
            continue;
        }
        if (n.starts_with("operator") || contains(sd->using_members, m->method)) continue;
        bool some_override = false;
        for (Func* o : sd->methods)
            if (o->method == m->method)
                for (Func* v : base_virtuals)
                    if (overrides(o, v)) some_override = true;
        if (some_override) continue;
        for (Func* v : base_virtuals) {
            if (v->method != m->method || !v->ty || !m->ty) continue;
            usize np = m->ty->params.size() - m->hidden, vp = v->ty->params.size() - v->hidden;
            if (np != vp) continue;
            String why;
            bool params_same = true;
            for (usize i = 0; i < np && why.empty(); ++i) {
                Type *a = m->ty->params[m->hidden + i], *b = v->ty->params[v->hidden + i];
                if (same_type(a, b)) continue;
                params_same = false;
                if (!lint_similar_param(a, b)) goto next_virtual;
                why = "parameter " + std::to_string(i + 1) + " is '" + Types::display(b) + "' there, '"
                      + Types::display(a) + "' here";
            }
            if (params_same) {
                if (v->const_method != m->const_method)
                    why = v->const_method ? "'" + shown_type(v->cls) + "::" + String(n) + "' is const"
                                          : "'" + shown_type(v->cls) + "::" + String(n) + "' is not const";
                else if (v->ref_qual != m->ref_qual)
                    why = "the ref-qualifiers differ";
                else
                    continue;
            }
            {
                String bn = shown_type(v->cls);
                usize nt = decl_toks(m).name;
                if (!nt || !lint_macro_free(nt, nt + 2)) break;
                usize vt = v->runtime ? 0 : decl_toks(v).name;
                if (!diag_quiet()) {
                    diag_span(toks_[nt].loc(), u32(n.size()));
                    if (vt)
                        diag_note_line(DiagNote::Labeled, toks_[vt].loc(), "the virtual function",
                                       "the virtual function '" + bn + "::" + String(n) + "'");
                }
                warning(Warn::MissingOverride, toks_[nt].loc(), "'{}' hides '{}::{}' instead of overriding it: {}",
                        n, bn, n, why);
                break;
            }
        next_virtual:;
        }
    }
}

void Parser::scan_virtual_in_ctor(Func* f, usize from, usize to) {
    if (!f->cls || !f->cls->sd || !f->cls->sd->polymorphic || in_runtime()) return;
    StructDef* sd = f->cls->sd;
    for (usize k = from + 1; k + 1 < to; ++k) {
        const Token& t = toks_[k];
        if (t.kind == Tok::LBrack && toks_[k + 1].kind != Tok::LBrack && toks_[k - 1].kind != Tok::LBrack
            && toks_[k - 1].kind != Tok::Ident && toks_[k - 1].kind != Tok::RParen && toks_[k - 1].kind != Tok::RBrack) {
            usize e = top_next(k);
            for (Tok x; e < to && (x = toks_[e].kind) != Tok::LBrace && x != Tok::Semi && x != Tok::Comma && !closes(x);)
                e = top_next(e);
            if (e < to && toks_[e].kind == Tok::LBrace) k = e = min(closer(e), to);
            continue;
        }
        if (t.kind != Tok::Ident || toks_[k + 1].kind != Tok::LParen) continue;
        Tok prev = toks_[k - 1].kind;
        if (prev == Tok::Dot || prev == Tok::ColonColon || prev == Tok::Tilde || prev == Tok::Amp) continue;
        if (prev == Tok::Arrow && !(toks_[k - 2].kind == Tok::Ident && toks_[k - 2].sym == S_this)) continue;
        const Func* v = nullptr;
        bool other = false;
        usize nargs = 0;
        for (usize j = k + 2; j < to && toks_[j].kind != Tok::RParen; j = top_next(j))
            nargs += toks_[j].kind == Tok::Comma || !nargs;
        if (toks_[k + 2].kind == Tok::RParen) nargs = 0;
        for (const Func* m : sd->vtable) {
            if (m->method != t.sym) continue;
            usize lead = sret_count(m) + (m->cls && !m->is_static ? 1 : 0);
            usize want = m->ty->params.size() > lead ? m->ty->params.size() - lead : 0, req = want;
            while (req > 0 && req - 1 < m->defaults.size() && m->defaults[req - 1]) --req;
            if (nargs < req || (nargs > want && !m->ty->variadic)) continue;
            if (!v || (v->is_pure && !m->is_pure)) v = m;
        }
        if (!v) continue;
        auto nonvirt = [&](auto& self, const StructDef* c) -> void {
            for (const Func* m : c->methods)
                if (m->method == t.sym && !m->is_virtual) other = true;
            for (const BaseSpec& b : c->bases)
                if (b.ty && b.ty->sd) self(self, b.ty->sd);
        };
        nonvirt(nonvirt, sd);
        if (other || !lint_macro_free(k, k + 2)) continue;
        virt_ctor_calls_.push_back({f, v, k});
    }
}

namespace {
struct CmpHit {
    usize ret = 0, op = 0, end = 0;
    bool negated = false;
};
}

void Parser::lint_bad_comparators() {
    if (!warn_on(Warn::BadComparator) || user_start_ >= toks_.size() || !(prog_.cxx || unit_langs_)) return;
    usize end = min(prog_end_, toks_.size());
    auto params_of = [&](usize lp, usize* rp) {
        Vec<u32> names;
        int d = 0;
        usize k = lp;
        for (; k < end; ++k) {
            Tok x = toks_[k].kind;
            if (opens(x)) ++d;
            else if (closes(x) && --d == 0) break;
            if (d == 1 && (toks_[k + 1].kind == Tok::Comma || toks_[k + 1].kind == Tok::RParen))
                names.push_back(x == Tok::Ident ? toks_[k].sym : 0);
        }
        *rp = k;
        return names;
    };
    auto operand = [&](usize k, const Vec<u32>& ps, bool member, int* who, usize* chain) -> usize {
        *who = -2;
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_this && toks_[k + 1].kind == Tok::Arrow) {
            if (!member) return 0;
            *who = -1;
            k += 2;
            *chain = k;
        } else if (toks_[k].kind == Tok::Ident) {
            for (usize i = 0; i < ps.size(); ++i)
                if (ps[i] && ps[i] == toks_[k].sym) *who = int(i);
            if (*who == -2) {
                if (!member) return 0;
                *who = -1;
                *chain = k;
            } else {
                ++k;
                *chain = k;
                if (toks_[k].kind != Tok::Dot && toks_[k].kind != Tok::Arrow) return k;
                *chain = ++k;
            }
        } else {
            return 0;
        }
        for (;;) {
            if (toks_[k].kind != Tok::Ident) return 0;
            ++k;
            if (toks_[k].kind != Tok::Dot && toks_[k].kind != Tok::Arrow) return k;
            ++k;
        }
    };
    auto body = [&](usize lb, const Vec<u32>& ps, bool member, CmpHit* h) -> bool {
        if (toks_[lb].kind != Tok::LBrace || toks_[lb + 1].kind != Tok::KwReturn) return false;
        usize k = lb + 2;
        h->ret = lb + 1;
        bool neg = false;
        if (toks_[k].kind == Tok::Bang && toks_[k + 1].kind == Tok::LParen) neg = true, h->op = k, k += 2;
        int w1, w2;
        usize c1 = 0, c2 = 0;
        usize e1 = operand(k, ps, member, &w1, &c1);
        if (!e1) return false;
        Tok op = toks_[e1].kind;
        if (neg ? op != Tok::Lt && op != Tok::Gt : op != Tok::Le && op != Tok::Ge) return false;
        if (!neg) h->op = e1;
        usize e2 = operand(e1 + 1, ps, member, &w2, &c2);
        if (!e2 || w1 == w2) return false;
        if (member ? !(w1 == -1 || w2 == -1) : (w1 < 0 || w2 < 0)) return false;
        if (e1 - c1 != e2 - c2) return false;
        if (!lint_toks_equal(c1, e1, c2, e2) && !(c1 == e1 && c2 == e2)) return false;
        if (neg) {
            if (toks_[e2].kind != Tok::RParen) return false;
            ++e2;
        }
        if (toks_[e2].kind != Tok::Semi || toks_[e2 + 1].kind != Tok::RBrace) return false;
        h->end = e2;
        h->negated = neg;
        return lint_macro_free(lb, e2 + 2);
    };
    auto explain = [&](const CmpHit& h, bool op_def) {
        SrcLoc at = toks_[h.op].loc();
        if (h.negated) {
            u32 n = diag_span_len(at, toks_[h.end - 1].loc());
            if (n) diag_span(at, n);
            if (n || !op_def) diag_label("true when the elements are equal");
            return;
        }
        bool le = toks_[h.op].kind == Tok::Le;
        diag_span(at, 2);
        diag_label(le ? "use '<'" : "use '>'");
        diag_fix_replace(at, 2, le ? "<" : ">");
        String r = lint_text(toks_, h.ret, h.end + 1, 120);
        usize p = r.find(le ? "<=" : ">=");
        if (p != String::npos) r.replace(p, 2, le ? "<" : ">");
        if (!r.empty() && (p != String::npos || !op_def)) diag_help("'{}'", r);
        if (p != String::npos || !op_def) diag_fix_no_preview();
    };
    auto report = [&](const CmpHit& h, const String& user, usize call_at) {
        if (!diag_quiet()) {
            explain(h, false);
            if (call_at || !user.ends_with("sort")) diag_fix_suggest_only();
            if (call_at) diag_note_at(toks_[call_at].loc(), "passed to '{}' here", user);
        }
        warning(Warn::BadComparator, toks_[h.op].loc(),
                "this comparator returns true for equal elements, so '{}' has undefined behavior", user);
    };
    static const char* const algos[] = {"sort", "stable_sort", "partial_sort", "partial_sort_copy", "nth_element",
        "is_sorted", "is_sorted_until", "merge",
        "inplace_merge", "min_element", "max_element", "minmax_element", "make_heap", "push_heap", "pop_heap",
        "sort_heap", "is_heap", "set_union", "set_intersection", "set_difference", "set_symmetric_difference",
        "includes"};
    UnorderedMap<u32, Pair<CmpHit, usize>> named;
    u32 algo_syms[std::size(algos)];
    bool algo_interned = false;
    const Token* tp = toks_.data();
    bool next_ok[256] = {};
    for (Tok q : {Tok::Assign, Tok::LParen, Tok::Lt, Tok::Gt}) next_ok[u8(q)] = true;
    for (const Token *p = tp + user_start_ + 2, *pe = tp + (end > 4 ? end - 4 : 0); p < pe; ++p) {
        if (!next_ok[u8(p[1].kind)] || p->kind != Tok::Ident) continue;
        const Token& t = *p;
        usize k = usize(p - tp);
        if (toks_[k + 1].kind == Tok::Assign && toks_[k + 2].kind == Tok::LBrack) {
            usize j = min(closer(k + 2), end);
            if (j + 1 >= end || toks_[j + 1].kind != Tok::LParen) continue;
            usize rp;
            Vec<u32> ps = params_of(j + 1, &rp);
            usize lb = rp + 1;
            while (lb < end && toks_[lb].kind != Tok::LBrace && toks_[lb].kind != Tok::Semi && lb < rp + 8) ++lb;
            CmpHit h;
            if (ps.size() != 2 || !body(lb, ps, false, &h)) {
                named.erase(t.sym);
                continue;
            }
            usize se = k;
            for (int d = 0; se < end && !(toks_[se].kind == Tok::RBrace && d-- == 0); ++se)
                d += toks_[se].kind == Tok::LBrace;
            named[t.sym] = {h, se};
            continue;
        }
        if (t.sym == S_operator && (toks_[k + 1].kind == Tok::Lt || toks_[k + 1].kind == Tok::Gt)
            && toks_[k + 2].kind == Tok::LParen) {
            usize rp;
            Vec<u32> ps = params_of(k + 2, &rp);
            usize lb = rp + 1;
            while (lb < end && (toks_[lb].kind == Tok::KwConst || toks_[lb].kind == Tok::KwNoexcept)) ++lb;
            CmpHit h;
            if ((ps.size() == 2 && body(lb, ps, false, &h)) || (ps.size() == 1 && body(lb, ps, true, &h))) {
                String what = toks_[k + 1].kind == Tok::Lt ? "operator<" : "operator>";
                const char* users = toks_[k + 1].kind == Tok::Lt
                    ? "std::sort, std::set and std::map using it"
                    : "std::greater, and std::sort, std::set and std::map ordered by it,";
                if (!diag_quiet()) explain(h, true), diag_fix_suggest_only();
                warning(Warn::BadComparator, toks_[h.op].loc(),
                        "this '{}' returns true for equal elements, so {} have undefined behavior", what, users);
            }
            continue;
        }
        if (toks_[k + 1].kind != Tok::LParen || toks_[k - 1].kind != Tok::ColonColon) continue;
        if (toks_[k - 2].kind != Tok::Ident || (toks_[k - 2].sym != S_std && toks_[k - 2].sym != S_ranges)) continue;
        if (!algo_interned) {
            for (usize i = 0; i < std::size(algos); ++i) algo_syms[i] = interner().intern(algos[i]);
            algo_interned = true;
        }
        if (none_of(algo_syms, [&](u32 a) { return t.sym == a; })) continue;
        String user = "std::" + String(interner().name(t.sym));
        usize rp = min(closer(k + 1), end);
        Vec<usize> arg_starts{k + 2};
        for (usize j = k + 2; j < rp; j = top_next(j))
            if (toks_[j].kind == Tok::Comma) arg_starts.push_back(j + 1);
        if (arg_starts.size() < 2) continue;
        usize a = arg_starts.back();
        if (toks_[a].kind == Tok::LBrack) {
            usize j = min(closer(a), rp);
            if (toks_[j + 1].kind != Tok::LParen) continue;
            usize lrp;
            Vec<u32> ps = params_of(j + 1, &lrp);
            usize lb = lrp + 1;
            while (lb < rp && toks_[lb].kind != Tok::LBrace && lb < lrp + 8) ++lb;
            CmpHit h;
            if (ps.size() == 2 && body(lb, ps, false, &h)) report(h, user, 0);
        } else if (toks_[a].kind == Tok::Ident && a + 1 == rp) {
            if (auto it = named.find(toks_[a].sym); it != named.end() && a < it->second.second)
                report(it->second.first, user, a);
        }
    }
}

namespace {
struct FallItem {
    const Stmt* label;
    const Stmt* st;
};
}

static bool fall_case_block(const Stmt* s) {
    return s && s->kind == StmtKind::Block && !s->list().empty() && s->list()[0]
           && s->list()[0]->kind == StmtKind::Case;
}

static void fall_flatten(const Stmt* s, Vec<FallItem>& out) {
    if (!fall_case_block(s)) {
        if (s && s->kind == StmtKind::Case) out.push_back({s, nullptr});
        else out.push_back({nullptr, s});
        return;
    }
    for (const Stmt* x : s->list()) fall_flatten(x, out);
}

bool Parser::fall_reaches(const Stmt* s) const {
    if (!s) return true;
    switch (s->kind) {
        case StmtKind::Block:
            for (usize i = s->list().size(); i-- > 0;) {
                const Stmt* x = s->list()[i];
                if (!x || x->kind == StmtKind::Label || x->kind == StmtKind::Case || !fall_reaches(x)) return false;
            }
            return true;
        case StmtKind::If:
            if (!s->els || s->init || may_not_return(s->expr) || (s->expr && s->expr->kind == ExprKind::Int))
                return falls_through(s);
            return fall_reaches(s->body) || fall_reaches(s->els);
        case StmtKind::DoWhile: return s->expr && bounds_known(s->expr) != 1 && !may_not_return(s->expr) && fall_reaches(s->body);
        case StmtKind::Try: return fall_reaches(s->body);
        default: return falls_through(s);
    }
}

bool Parser::lint_fallthrough_marked(usize prev, usize label) const {
    const Token &a = toks_[prev], &b = toks_[label];
    for (usize k = prev + 1; k < label; ++k)
        if (toks_[k].kind == Tok::Semi && (toks_[k].suffix & SufFallthrough)) return true;
    if (!a.line || !b.line || b.line < a.line || b.line - a.line > 40) return true;
    for (u32 ln = a.line; ln <= b.line; ++ln) {
        StringView sv;
        if (!diag_source_line(ln, &sv)) return true;
        usize lo = ln == a.line ? min<usize>(a.col ? a.col - 1 : 0, sv.size()) : 0;
        usize hi = ln == b.line ? min<usize>(b.col ? b.col - 1 : 0, sv.size()) : sv.size();
        for (usize i = lo; i + 7 <= hi; ++i) {
            if ((i > 0 && is_ident_char(sv[i - 1])) || (sv[i] | 0x20) != 'f' || (sv[i + 1] | 0x20) != 'a'
                || (sv[i + 2] | 0x20) != 'l' || (sv[i + 3] | 0x20) != 'l')
                continue;
            usize j = i + 4;
            if (j < hi && (sv[j] | 0x20) == 's') ++j;
            if (j < hi && (sv[j] == ' ' || sv[j] == '-' || sv[j] == '_')) ++j;
            if (j + 3 <= hi && (sv[j] | 0x20) == 't' && (sv[j + 1] | 0x20) == 'h' && (sv[j + 2] | 0x20) == 'r')
                return true;
        }
    }
    return false;
}

void Parser::lint_fallthrough(const Stmt* sw, usize labels_from) {
    if (labels_from >= fall_labels_.size()) return;
    if (in_runtime() || !sw->body) {
        fall_labels_.resize(labels_from);
        return;
    }
    Vec<FallItem> items;
    if (fall_case_block(sw->body) || sw->body->kind != StmtKind::Block) fall_flatten(sw->body, items);
    else
        for (const Stmt* x : sw->body->list()) fall_flatten(x, items);
    auto find = [&](const Stmt* c) -> const FallLabel* {
        for (usize i = labels_from; i < fall_labels_.size(); ++i)
            if (fall_labels_[i].s == c) return &fall_labels_[i];
        return nullptr;
    };
    const Stmt* prev = nullptr;
    bool any = false, falls = true;
    for (usize ii = 0; ii < items.size(); ++ii) {
        const FallItem& it = items[ii];
        if (!it.label) {
            if (!it.st || it.st->kind == StmtKind::Empty) continue;
            any = true;
            if (falls && !fall_reaches(it.st)) falls = false;
            continue;
        }
        const Stmt* from = prev;
        bool reach = any && falls;
        prev = it.label, any = false, falls = true;
        if (!from || !reach) continue;
        if (std::none_of(items.begin() + ii, items.end(),
                         [](const FallItem& x) { return x.st && x.st->kind != StmtKind::Empty; }))
            continue;
        if (auto nx = std::find_if(items.begin() + ii + 1, items.end(),
                                   [](const FallItem& x) { return !x.label && x.st && x.st->kind != StmtKind::Empty; });
            nx != items.end() && nx->st->kind == StmtKind::Break)
            continue;
        const FallLabel* p = find(from);
        const FallLabel* c = find(it.label);
        if (!p || !c || p->colon >= c->at) continue;
        if (!lint_macro_free(p->at, p->colon + 1) || !lint_macro_free(c->at, c->colon + 1)) continue;
        usize last = c->at - 1;
        while (last > p->colon + 1 && (toks_[last].kind == Tok::Semi || toks_[last].kind == Tok::RBrace)) --last;
        if (lint_fallthrough_marked(last, c->at)) continue;
        String pn = lint_text(toks_, p->at, p->colon, 60), cn = lint_text(toks_, c->at, c->colon, 60);
        if (pn.empty() || cn.empty()) continue;
        SrcLoc at = toks_[c->at].loc();
        if (!diag_quiet()) {
            if (u32 n = diag_span_len(at, toks_[c->colon - 1].loc())) diag_span(at, n);
            diag_label("reached from the case above, which has no 'break'");
            if (SrcLoc pl = toks_[p->at].loc(); u32 n = diag_span_len(pl, toks_[p->colon - 1].loc()))
                diag_secondary(pl, n, "{}", at.line - pl.line > 4 ? "the case that falls through" : "");
            diag_help(cxx() ? "add 'break;' if unintended, or '[[fallthrough]];' if intended"
                            : "add 'break;' if unintended, or a '/* fallthrough */' comment if intended");
        }
        warning(Warn::ImplicitFallthrough, at, "'{}' falls through to '{}'", pn, cn);
    }
    fall_labels_.resize(labels_from);
}

static const Expr* bounds_strip(const Expr* e) {
    while (e && e->kind == ExprKind::Cast && e->a && e->ty && e->ty->is_integer()) e = e->a;
    return e;
}

int Parser::bounds_known(const Expr* c) {
    c = bounds_strip(c);
    if (!c) return -1;
    if (c->kind == ExprKind::Cast && c->a) c = bounds_strip(c->a);
    if (c->kind == ExprKind::Int) return c->ival != 0;
    if (c->kind == ExprKind::LogAnd && bounds_known(c->a) == 0) return 0;
    if (c->kind == ExprKind::LogOr && bounds_known(c->a) == 1) return 1;
    if (c->kind == ExprKind::LogNot) {
        int k = bounds_known(c->a);
        return k < 0 ? -1 : !k;
    }
    return -1;
}

void Parser::bounds_report(usize from, usize lb, usize rb, i64 v, i64 n, const Var* arr, const char* label) {
    String name = lint_text(toks_, from, lb, 60);
    if (name.empty()) return;
    if (!diag_quiet()) {
        if (u32 len = diag_span_len(toks_[from].loc(), toks_[rb].loc())) diag_span(toks_[from].loc(), len);
        if (label) diag_label("{}", label);
        if (arr && arr->loc.line && arr->name) {
            StringView an = interner().name(arr->name);
            if (diag_source_at(arr->loc, an)) {
                if (n == 1) diag_secondary(arr->loc, u32(an.size()), "1 element: the only valid index is 0");
                else
                    diag_secondary(arr->loc, u32(an.size()), "%lld elements: valid indices 0..%lld",
                                   static_cast<long long>(n), static_cast<long long>(n - 1));
            }
        }
    }
    if (v < 0)
        warning(Warn::ArrayBounds, toks_[from].loc(), "index %lld is before the start of '%s'", static_cast<long long>(v),
                name.c_str());
    else
        warning(Warn::ArrayBounds, toks_[from].loc(), "index %lld is past the end of '%s', which has %lld element%s",
                static_cast<long long>(v), name.c_str(), static_cast<long long>(n), n == 1 ? "" : "s");
}

void Parser::warn_array_bounds(const Expr* base, const Expr* idx) {
    if (!base || !idx || !base->ty || !idx->ty) return;
    const Expr* x = bounds_strip(idx);
    usize loop = 0;
    if (x->kind == ExprKind::Var) {
        for (usize i = bounds_loops_.size(); i-- > 0 && !loop;)
            if (bounds_loops_[i].iv == x->var) loop = i + 1;
        if (!loop) return;
    } else if (x->kind != ExprKind::Int) {
        return;
    }
    Type* t = unref(base->ty);
    i64 n = 0;
    if (t->kind == TypeKind::Array) {
        if (t->vla() || t->count <= 0) return;
        n = t->count;
    } else if (t->is_class() && t->sd && t->sd->tmpl && t->sd->tmpl->runtime
               && is_hook(t->sd->tmpl->name, HookId::lib_array)) {
        if (t->sd->fields.empty() || t->sd->fields[0].ty->kind != TypeKind::Array) return;
        n = t->sd->fields[0].ty->count;
        if (n <= 0) return;
    } else {
        return;
    }
    i64 v;
    if (loop) {
        const BoundsLoop& L = bounds_loops_[loop - 1];
        if (L.last < n || L.first < 0 || L.first > L.last) return;
        v = L.last;
    } else {
        v = x->ival;
        if (v >= 0 && v < n) return;
        if (!idx->ty->is_integer() && !idx->ty->is_enum) return;
        if (v < 0 && idx->ty->is_unsigned()) return;
    }
    if (bounds_quiet_ || in_runtime() || decltype_depth_ || no_capture_fn_ || sfinae_ || class_inst_depth_
        || lint_in_instance(fn_))
        return;
    const Var* arr = nullptr;
    if (base->kind == ExprKind::Var) {
        arr = base->var;
    } else if (base->kind == ExprKind::Member && base->a && base->a->ty && base->a->ty->sd) {
        if (base->in_union) return;
        const StructDef* sd = base->a->ty->sd;
        const Field* f = nullptr;
        bool later = false;
        for (const Field& g : sd->fields) {
            if (g.offset == u32(base->ival) && g.ty == base->ty && !f) f = &g;
            else if (f) later = true;
        }
        if (!f || !later || f->in_union) return;
    } else {
        return;
    }
    usize rb = pos_ - 1;
    if (rb <= user_start_ || toks_[rb].kind != Tok::RBrack) return;
    usize lb = opener(rb, user_start_);
    if (lb == SIZE_MAX || lb < user_start_) return;
    if (toks_[lb].kind != Tok::LBrack || toks_[lb - 1].kind != Tok::Ident) return;
    usize from = lb - 1;
    while (from >= user_start_ + 2
           && (toks_[from - 1].kind == Tok::Dot || toks_[from - 1].kind == Tok::Arrow
               || toks_[from - 1].kind == Tok::ColonColon)
           && toks_[from - 2].kind == Tok::Ident)
        from -= 2;
    if (v == n) {
        Tok p = toks_[from - 1].kind;
        if (p == Tok::Amp) {
            Tok pp = toks_[from - 2].kind;
            if (pp != Tok::Ident && pp != Tok::RParen && pp != Tok::RBrack && pp != Tok::IntLit && pp != Tok::CharLit)
                return;
        }
    }
    if (!lint_macro_free(from, lb + 1)) return;
    if (loop) bounds_hits_.push_back({loop - 1, from, lb, rb, n, arr});
    else bounds_report(from, lb, rb, v, n, arr, nullptr);
}

void Parser::bounds_loop_begin(const Stmt* s) {
    BoundsLoop L{nullptr, 0, -1, pos_};
    const Var* iv = nullptr;
    const Expr* init = nullptr;
    const Stmt* in = s->init;
    if (in->kind == StmtKind::Block && in->list().size() == 1 && in->list()[0]) in = in->list()[0];
    if (in->kind == StmtKind::Decl && in->var) {
        iv = in->var;
        init = in->expr;
        if (init && init->kind == ExprKind::Assign && init->a && init->a->kind == ExprKind::Var && init->a->var == iv)
            init = init->b;
    } else if (in->kind == StmtKind::Expr && in->expr && in->expr->kind == ExprKind::Assign) {
        const Expr* a = in->expr;
        if (a->a && a->a->kind == ExprKind::Var) iv = a->a->var, init = a->b;
    }
    init = bounds_strip(init);
    const Expr* c = bounds_strip(s->expr);
    const Expr* st = bounds_strip(s->step);
    if (iv && iv->ty && iv->ty->is_integer() && init && init->kind == ExprKind::Int && c
        && (c->kind == ExprKind::Lt || c->kind == ExprKind::Le)) {
        const Expr *l = bounds_strip(c->a), *r = bounds_strip(c->b);
        bool step_ok = st && (st->kind == ExprKind::PreInc || st->kind == ExprKind::PostInc) && st->ival == 1 && st->a
                       && st->a->kind == ExprKind::Var && st->a->var == iv;
        if (l && r && l->kind == ExprKind::Var && l->var == iv && r->kind == ExprKind::Int && step_ok) {
            L.iv = iv;
            L.first = init->ival;
            L.last = c->kind == ExprKind::Lt ? i64(u64(r->ival) - 1) : r->ival;
        }
    }
    bounds_loops_.push_back(L);
}

void Parser::bounds_loop_end() {
    usize li = bounds_loops_.size() - 1;
    BoundsLoop L = take_back(bounds_loops_);
    usize h0 = bounds_hits_.size();
    while (h0 > 0 && bounds_hits_[h0 - 1].loop == li) --h0;
    if (h0 == bounds_hits_.size()) return;
    Vec<BoundsHit> hits(bounds_hits_.begin() + h0, bounds_hits_.end());
    bounds_hits_.resize(h0);
    if (!L.iv) return;
    usize end = min(pos_, toks_.size());
    for (usize k = L.body_from; k < end; ++k) {
        const Token& t = toks_[k];
        Tok tk = t.kind;
        if (tk == Tok::KwBreak || tk == Tok::KwReturn || tk == Tok::KwGoto) return;
        if (tk != Tok::Ident) continue;
        if (t.sym == L.iv->name) {
            Tok p = toks_[k - 1].kind, nx = toks_[k + 1].kind;
            if (p == Tok::PlusPlus || p == Tok::MinusMinus || p == Tok::Amp || is_assign_or_incdec(nx)) return;
            if ((p == Tok::LParen || p == Tok::Comma) && (nx == Tok::Comma || nx == Tok::RParen) && !call_arg_read(k, true)) return;
            continue;
        }
        StringView w = interner().name(t.sym);
        if (w == "throw" || w == "longjmp" || w == "exit" || w == "abort" || w == "co_return") return;
    }
    for (const BoundsHit& h : hits) {
        bool plain = true;
        for (usize k = L.body_from; k < h.from && plain; ++k) {
            Tok tk = toks_[k].kind;
            if (tk == Tok::KwIf || tk == Tok::KwSwitch || tk == Tok::KwWhile || tk == Tok::KwFor || tk == Tok::KwDo
                || tk == Tok::KwCase || tk == Tok::KwDefault || tk == Tok::KwContinue || tk == Tok::Question
                || tk == Tok::AmpAmp || tk == Tok::PipePipe
                || (tk == Tok::Ident && toks_[k + 1].kind == Tok::Colon))
                plain = false;
        }
        if (!plain) continue;
        String lab = "reaches index " + std::to_string(L.last) + " on the last iteration";
        bounds_report(h.from, h.lb, h.rb, L.last, h.n, h.arr, lab.c_str());
    }
}

void Parser::lint_end() {
    for (const VirtCtorCall& c : virt_ctor_calls_) {
        const Func* v = c.callee;
        const StructDef* sd = c.in->cls->sd;
        bool pure = v->is_pure;
        bool overridden = false;
        if (!pure && v->vslot >= 0)
            for (Type* pc : poly_classes_) {
                if (!pc->sd || pc->sd == sd || !is_base_of(c.in->cls, pc, nullptr)) continue;
                for (const Func* m : pc->sd->vtable)
                    if (m != v && overrides(const_cast<Func*>(m), const_cast<Func*>(v)) && !m->runtime)
                        overridden = true;
            }
        if (!pure && !overridden) continue;
        String cls = shown_type(c.in->cls), owner = shown_type(v->cls);
        StringView n = interner().name(v->method);
        bool dtor = c.in->method == S_dtor;
        usize close = closer(c.at + 1);
        SrcLoc at = toks_[c.at].loc();
        if (!diag_quiet()) {
            if (u32 len = diag_span_len(at, toks_[close].loc())) diag_span(at, len);
            if (!pure)
                diag_help("call it after construction, or qualify it as '{}::{}()' if that is intended", owner,
                          n);
        }
        if (pure)
            warning(Warn::VirtualInCtor, at,
                    "'{}' is pure virtual: calling it from '{}'s {} is undefined behavior", n,
                    cls, dtor ? "destructor" : "constructor");
        else
            warning(Warn::VirtualInCtor, at, "'{}' is virtual, but in '{}'s {} it calls '{}::{}', never an override",
                    n, cls, dtor ? "destructor" : "constructor", owner,
                    n);
    }
    virt_ctor_calls_.clear();
    lint_bad_comparators();
    if (!container_calls_.empty()) check_container_calls();
    if (w_ufield_ && !uf_classes_.empty()) lint_unused_fields();
}

void Parser::note_container_call(usize dot, Type* recv, u32 name) {
    if (dot < user_start_ || dot >= toks_.size() || in_runtime() || soft_depth > 0 || !fn_ || fn_->runtime || !recv)
        return;
    StringView n = interner().name(name);
    if (n != "size" && n != "length" && n != "find" && n != "count") return;
    if (toks_[dot].kind != Tok::Dot && toks_[dot].kind != Tok::Arrow) return;
    container_calls_.push_back({static_cast<u32>(dot), recv, fn_});
}

namespace {
usize container_chain_start(const Vec<Token>& t, usize lo, usize last) {
    usize k = last;
    for (int n = 0; n < 64; ++n) {
        Tok q = t[k].kind;
        if (q == Tok::RParen || q == Tok::RBrack) {
            usize j = bracket_open(t.data(), k, lo);
            if (j == SIZE_MAX || j <= lo) return SIZE_MAX;
            Tok b = t[j - 1].kind;
            if (b == Tok::Ident || b == Tok::RParen || b == Tok::RBrack) {
                k = j - 1;
                continue;
            }
            return q == Tok::RParen ? j : SIZE_MAX;
        }
        if (q != Tok::Ident) return SIZE_MAX;
        if (k > lo + 1 && (t[k - 1].kind == Tok::Dot || t[k - 1].kind == Tok::Arrow || t[k - 1].kind == Tok::ColonColon)) {
            k -= 2;
            continue;
        }
        return k;
    }
    return SIZE_MAX;
}
bool container_plain(const Vec<Token>& t, usize a, usize b) {
    for (usize k = a; k < b; ++k)
        if (t[k].kind != Tok::Ident && t[k].kind != Tok::Dot && t[k].kind != Tok::Arrow && t[k].kind != Tok::ColonColon)
            return false;
    return true;
}
bool container_low_before(Tok q) {
    return q == Tok::LParen || q == Tok::Comma || q == Tok::Semi || q == Tok::LBrace || q == Tok::RBrace
        || q == Tok::Assign || q == Tok::KwReturn || q == Tok::AmpAmp || q == Tok::PipePipe || q == Tok::Question
        || q == Tok::Colon || q == Tok::LBrack;
}
bool container_low_after(Tok q) {
    return q == Tok::RParen || q == Tok::Semi || q == Tok::Comma || q == Tok::AmpAmp || q == Tok::PipePipe
        || q == Tok::Question || q == Tok::Colon || q == Tok::RBrack || q == Tok::RBrace;
}
bool npos_scope(StringView w) {
    return w == "std" || w == "string" || w == "string_view" || w == "wstring" || w == "wstring_view";
}
usize container_npos_at(const Vec<Token>& t, usize a) {
    usize k = a;
    for (int n = 0; n < 4; ++n, k += 2) {
        if (t[k].kind != Tok::Ident) return 0;
        if (t[k].sym == S_npos) return n ? k + 1 : 0;
        if (!npos_scope(interner().name(t[k].sym)) || t[k + 1].kind != Tok::ColonColon) return 0;
    }
    return 0;
}
usize container_npos_before(const Vec<Token>& t, usize lo, usize last) {
    if (last <= lo || t[last].kind != Tok::Ident || t[last].sym != S_npos) return SIZE_MAX;
    usize k = last;
    while (k >= lo + 2 && t[k - 1].kind == Tok::ColonColon && t[k - 2].kind == Tok::Ident
           && npos_scope(interner().name(t[k - 2].sym)))
        k -= 2;
    return k < last ? k : SIZE_MAX;
}
}

void Parser::check_container_calls() {
    const Vec<Token>& t = toks_;
    stable_sort(container_calls_, [](const ContainerCall& a, const ContainerCall& b) { return a.dot < b.dot; });
    bool want_empty = warn_on(Warn::ContainerSizeEmpty), want_contains = warn_on(Warn::UseContains);
    int std_year = diag_cxx_std();
    u32 sym_empty = interner().intern("empty");
    auto offer = [&](usize e0, usize e1, const String& fixed, bool sure = true) {
        if (diag_quiet()) return;
        if (!sure) diag_fix_suggest_only();
        if (u32 len = diag_span_len(t[e0].loc(), t[e1].loc())) {
            diag_span(t[e0].loc(), len);
            diag_fix_replace(t[e0].loc(), len, fixed.c_str());
        }
        diag_help("use '{}'", fixed);
    };
    for (usize i = 0; i < container_calls_.size();) {
        usize j = i;
        bool ok = true;
        Type* rt0 = unref(container_calls_[i].recv);
        for (; j < container_calls_.size() && container_calls_[j].dot == container_calls_[i].dot; ++j) {
            Type* r = unref(container_calls_[j].recv);
            ok &= Types::unqual(r) == Types::unqual(rt0) && !lint_in_instance(container_calls_[j].in);
            const Func* f = container_calls_[j].in;
            if (f->cls && f->cls->is_struct() && f->cls->sd && (f->cls->sd->tmpl || f->cls->sd->spec_of)) ok = false;
        }
        const ContainerCall c = container_calls_[i];
        i = j;
        usize d = c.dot;
        if (!ok || d + 3 >= t.size() || t[d + 2].kind != Tok::LParen) continue;
        usize rp = closing(t, d + 2, SIZE_MAX);
        if (rp == SIZE_MAX || rp + 3 >= t.size()) continue;
        usize s = container_chain_start(t, user_start_, d - 1);
        if (s == SIZE_MAX || s < user_start_ + 3) continue;
        Type* rt = Types::unqual(rt0);
        if (!rt->is_struct()) continue;
        String tn = Types::display(rt);
        auto pre = [&](InitList<const char*> l) {
            return any_of(l, [&](const char* p) { return StringView(tn).starts_with(p); });
        };
        bool is_str = rt->is_string() || is_str_view(rt) || pre({"std::basic_string", "std::string", "std::wstring",
                                                                   "std::u8string", "std::u16string", "std::u32string"});
        bool assoc = pre({"std::map<", "std::set<", "std::multimap<", "std::multiset<", "std::unordered_map<",
                          "std::unordered_set<", "std::unordered_multimap<", "std::unordered_multiset<"});
        StringView name = interner().name(t[d + 1].sym);
        Tok before = t[s - 1].kind, after = t[rp + 1].kind;
        enum : int { Compared, UnderNot, Condition };
        usize e0 = SIZE_MAX, e1 = 0;
        bool neg = false;
        int how = Compared;
        auto cmp_lit = [&](Tok op, i64 v, bool yoda, bool* negp) {
            if (yoda) op = op == Tok::Lt ? Tok::Gt : op == Tok::Gt ? Tok::Lt : op == Tok::Le ? Tok::Ge : op == Tok::Ge ? Tok::Le : op;
            if (v == 0 && op == Tok::EqEq) return *negp = false, true;
            if (v == 0 && (op == Tok::Ne || op == Tok::Gt)) return *negp = true, true;
            if (v == 1 && op == Tok::Ge) return *negp = true, true;
            if (v == 1 && op == Tok::Lt) return *negp = false, true;
            return false;
        };
        auto is_cmp = [](Tok q) { return q == Tok::EqEq || q == Tok::Ne || q == Tok::Lt || q == Tok::Gt || q == Tok::Le || q == Tok::Ge; };
        auto number_form = [&]() {
            if (is_cmp(after) && t[rp + 2].kind == Tok::IntLit && container_low_after(t[rp + 3].kind) && container_low_before(before)
                && cmp_lit(after, t[rp + 2].ival, false, &neg))
                e0 = s, e1 = rp + 2;
            else if (is_cmp(before) && t[s - 2].kind == Tok::IntLit && container_low_before(t[s - 3].kind) && container_low_after(after)
                     && cmp_lit(before, t[s - 2].ival, true, &neg))
                e0 = s - 2, e1 = rp;
            else if (before == Tok::Bang)
                e0 = s - 1, e1 = rp, neg = false, how = UnderNot;
            else if (((before == Tok::AmpAmp || before == Tok::PipePipe) && container_low_after(after))
                     || ((after == Tok::AmpAmp || after == Tok::PipePipe
                          || (after == Tok::Question && t[rp + 2].kind != Tok::Colon))
                         && container_low_before(before))
                     || (before == Tok::LParen && (t[s - 2].kind == Tok::KwIf || t[s - 2].kind == Tok::KwWhile)
                         && after == Tok::RParen))
                e0 = s, e1 = rp, neg = true, how = Condition;
        };
        auto one_arg = [&]() {
            if (rp == d + 3) return false;
            for (usize k = d + 3; k < rp; k = top_next(k))
                if (t[k].kind == Tok::Comma) return false;
            return true;
        };
        String recv;
        if (name == "size" || name == "length") {
            if (!want_empty || rp != d + 3) continue;
            bool cont = is_str
                || (name == "size"
                    && (rt->is_vector() || is_str_view(rt)
                        || pre({"std::vector<", "std::deque<", "std::list<", "std::array<", "std::span<", "std::queue<",
                                "std::stack<", "std::priority_queue<", "std::flat_map<", "std::flat_set<"})
                        || assoc));
            bool own = !cont && name == "size" && rt->sd && rt->sd->def_pos >= user_start_;
            if (own)
                for (const Func* m : rt->sd->methods)
                    cont |= m->method == sym_empty && m->const_method && m->ty && m->ty->params.size() <= 1
                        && m->ty->base->kind == TypeKind::Bool;
            if (!cont) continue;
            if (c.in->cls && Types::unqual(c.in->cls) == rt) {
                StringView fm = interner().name(c.in->method);
                if (fm == "empty" || fm == "size" || fm == "length") continue;
            }
            number_form();
            if (e0 == SIZE_MAX || !lint_macro_free(e0, e1 + 1) || (recv = lint_text(t, s, d + 1, 60)).empty()) continue;
            String text = lint_text(t, e0, e1 + 1, 80);
            if (text.empty()) continue;
            offer(e0, e1, (neg ? "!" : "") + recv + "empty()", !own);
            warning_printf(Warn::ContainerSizeEmpty, t[e0].loc(),
                    how == Condition ? "'%s' used as a condition tests emptiness" : "'%s' tests emptiness",
                    text.c_str());
            continue;
        }
        if (!want_contains || !one_arg()) continue;
        bool count = name == "count";
        if (count ? !assoc || std_year < 2020 : is_str ? std_year < 2023 : !assoc || std_year < 2020) continue;
        usize klen = d - s;
        if (count) {
            number_form();
            neg = how == Compared ? !neg : how == UnderNot;
        } else if (is_str) {
            usize ne;
            if ((after == Tok::EqEq || after == Tok::Ne) && (ne = container_npos_at(t, rp + 2)) && container_low_after(t[ne].kind)
                && container_low_before(before))
                e0 = s, e1 = ne - 1, neg = after == Tok::EqEq;
            else if ((after == Tok::EqEq || after == Tok::Ne) && t[rp + 2].kind == Tok::Ident && container_plain(t, s, d)
                     && lint_toks_equal(s, d + 1, rp + 2, rp + 3 + klen) && tok_ident(t[rp + 3 + klen], "npos")
                     && container_low_after(t[rp + 4 + klen].kind) && container_low_before(before))
                e0 = s, e1 = rp + 3 + klen, neg = after == Tok::EqEq;
            else if ((before == Tok::EqEq || before == Tok::Ne) && container_low_after(after)) {
                usize ns = container_npos_before(t, user_start_, s - 2);
                if (ns != SIZE_MAX && ns > user_start_ && container_low_before(t[ns - 1].kind))
                    e0 = ns, e1 = rp, neg = before == Tok::EqEq;
            }
        } else if (container_plain(t, s, d)) {
            auto end_at = [&](usize a) {
                return lint_toks_equal(s, d + 1, a, a + klen + 1) && t[a + klen + 1].kind == Tok::Ident
                    && (tok_ident(t[a + klen + 1], "end") || tok_ident(t[a + klen + 1], "cend"))
                    && t[a + klen + 2].kind == Tok::LParen && t[a + klen + 3].kind == Tok::RParen;
            };
            if ((after == Tok::EqEq || after == Tok::Ne) && rp + klen + 6 < t.size() && end_at(rp + 2)
                && container_low_after(t[rp + klen + 6].kind) && container_low_before(before))
                e0 = s, e1 = rp + klen + 5, neg = after == Tok::EqEq;
            else if ((before == Tok::EqEq || before == Tok::Ne) && s >= user_start_ + klen + 6 && container_low_after(after)
                     && end_at(s - klen - 5) && container_low_before(t[s - klen - 6].kind))
                e0 = s - klen - 5, e1 = rp, neg = before == Tok::EqEq;
        }
        if (e0 == SIZE_MAX || !lint_macro_free(e0, e1 + 1) || (recv = lint_text(t, s, d + 1, 60)).empty()) continue;
        if (assoc) {
            usize k = e1 + 1;
            for (Tok q; k < t.size() && (q = t[k].kind) != Tok::Eof && !closes(q) && q != Tok::Semi && q != Tok::Comma;)
                k = top_next(k);
            usize stop = k;
            if (k < t.size() && t[k].kind == Tok::RParen) {
                usize b = k + 1;
                for (int arms = 0; arms < 2 && b < t.size(); ++arms) {
                    if (t[b].kind == Tok::LBrace) b = closing(t, b, SIZE_MAX);
                    else
                        while (b < t.size() && t[b].kind != Tok::Eof && t[b].kind != Tok::Semi && !closes(t[b].kind))
                            b = top_next(b);
                    if (b == SIZE_MAX || b >= t.size()) break;
                    stop = b;
                    if (b + 1 < t.size() && t[b + 1].kind == Tok::KwElse) b += 2;
                    else break;
                }
            }
            bool used = false;
            for (usize q = e1 + 1; !used && q + klen + 2 < t.size() && q < stop; ++q)
                if (lint_toks_equal(s, d, q, q + klen))
                    used = t[q + klen].kind == Tok::LBrack
                        || ((t[q + klen].kind == Tok::Dot || t[q + klen].kind == Tok::Arrow)
                            && tok_ident(t[q + klen + 1], "at"));
            if (used) continue;
        }
        String text = lint_text(t, e0, e1 + 1, 80), arg = diag_source_between(t[d + 3].loc(), t[rp].loc());
        if (arg.size() > 40 || text.empty() || arg.empty()) continue;
        String who = lint_text(t, s, d, 40);
        offer(e0, e1, (neg ? "!" : "") + recv + "contains(" + arg + ")");
        bool lit = t[d + 3].kind == Tok::StrLit || t[d + 3].kind == Tok::CharLit;
        if (count)
            warning_printf(Warn::UseContains, t[e0].loc(), how == Condition ? "'%s' used as a condition tests membership"
                                                             : "'%s' tests membership", text.c_str());
        else if (lit && rp == d + 4)
            warning(Warn::UseContains, t[e0].loc(), "'{}' tests whether '{}' contains {}", text, who,
                    arg);
        else
            warning(Warn::UseContains, t[e0].loc(), "'{}' tests whether '{}' contains '{}'", text, who,
                    arg);
    }
    container_calls_.clear();
}

void Parser::uf_note_cast(const Expr* e, const Type* to) {
    if (pos_ < user_start_ || in_runtime()) return;
    auto cls = [](const Type* t) -> const StructDef* {
        t = t->base;
        while (t && t->kind == TypeKind::Array) t = t->base;
        return t && t->is_struct() && t->sd ? t->sd : nullptr;
    };
    const StructDef *a = cls(e->ty), *b = to ? cls(to) : nullptr;
    if (to && a == b) return;
    if (a && b && (is_base_of(e->ty->base, to->base, nullptr) || is_base_of(to->base, e->ty->base, nullptr))) return;
    if (b && !a) {
        const Expr* c = e;
        while (c->kind == ExprKind::Cast && c->a) c = c->a;
        if (c->kind == ExprKind::Call && c->fn) {
            StringView n = interner().name(c->fn->name);
            if (n == "malloc" || n == "calloc" || n == "realloc" || n == "aligned_alloc" || n.starts_with("operator new"))
                return;
        }
    }
    if (a && !b && to && pos_ > 2 && pos_ <= toks_.size()) {
        usize lo = pos_ > 65 ? pos_ - 65 : 1;
        usize k = toks_[pos_ - 1].kind == Tok::RParen ? opener(pos_ - 1, lo) : enclosing_open(pos_, lo);
        if (k != SIZE_MAX && k > lo && toks_[k].kind == Tok::LParen && toks_[k - 1].kind == Tok::Ident) {
            StringView n = interner().name(toks_[k - 1].sym);
            if (n == "free" || n == "realloc") return;
        }
    }
    if (a) uf_bytes_.push_back(a);
    if (b) uf_bytes_.push_back(b);
}

void Parser::uf_note_decl(const StructDef* sd, u32 name, usize from, usize end) {
    for (usize j = end; j-- > from;) {
        if (toks_[j].kind != Tok::Ident || toks_[j].sym != name) continue;
        Tok q = toks_[j + 1].kind;
        if (q == Tok::Semi || q == Tok::Comma || q == Tok::Assign || q == Tok::LBrace || q == Tok::LBrack)
            uf_decls_.push_back({sd, name, u32(j)});
        return;
    }
}

void Parser::lint_unused_fields() {
    const Vec<Token>& t = toks_;
    Vec<const StructDef*> work(uf_bytes_.begin(), uf_bytes_.end());
    UnorderedMap<u32, Vec<const StructDef*>> by_cls_name;
    UnorderedSet<const StructDef*> whole(uf_all_read_.begin(), uf_all_read_.end());
    struct Cand {
        usize at;
        const StructDef* sd;
        Vec<usize> writes;
        bool read = false, priv = false;
        u32 toks = 0;
    };
    Vec<Cand> cands;
    UnorderedMap<u32, Vec<u32>> by_name;
    UnorderedMap<const StructDef*, Vec<UfDecl>> decls_of;
    for (const UfDecl& d : uf_decls_)
        decls_of[d.sd].push_back(d);
    for (const UfClass& uc : uf_classes_) {
        const StructDef* sd = uc.st->sd;
        by_cls_name[sd->name].push_back(sd);
        bool root = sd->is_union, skip = false;
        u32 max_align = 1;
        for (const Field& f : sd->fields) {
            root |= f.is_volatile;
            skip |= f.bit_width || f.in_union || f.anon_of || f.variant;
            if (f.ty) max_align = std::max(max_align, f.ty->align);
        }
        const Field* last = sd->fields.empty() ? nullptr : &sd->fields.back();
        root |= uc.st->align < max_align || (last && last->ty && last->ty->kind == TypeKind::Array && last->ty->size == 0);
        if (root) work.push_back(sd);
        if (root || skip || whole.contains(sd) || sd->tmpl || sd->spec_of || sd->is_closure || sd->fields.empty()
            || uc.to >= t.size() || interner().name(sd->name).find('<') != StringView::npos)
            continue;
        if (sd->default_cmp) continue;
        auto decls = decls_of.find(sd);
        if (decls == decls_of.end()) continue;
        const Vec<UfDecl>& decl_list = decls->second;
        NameSlots by_field;
        UnorderedSet<u32> priv_names;
        bool index_priv = sd->nonpub.size() >= 32 && sd->fields.size() >= 32;
        if (index_priv)
            for (auto [name, access] : sd->nonpub)
                if (access == 2) priv_names.insert(name);
        for (const Field& f : sd->fields) {
            bool priv = index_priv ? priv_names.contains(f.name) : contains(sd->nonpub, PlainPair<u32, u8>{f.name, 2});
            if (!f.name || f.zero_size || !f.ty || (sd->fields.size() < 2 && !priv)) continue;
            const Type* ft = f.ty;
            while (ft->kind == TypeKind::Array && ft->base) ft = ft->base;
            if (!(ft->is_arith() || ft->is_enum || ft->kind == TypeKind::Bool || ft->is_ptr())) continue;
            StringView n = interner().name(f.name);
            String low;
            for (char ch : n) low += char(ch | 0x20);
            if (n[0] == '_' || low.starts_with("pad") || low.starts_with("reserved") || low.starts_with("unused")
                || low.starts_with("dummy") || low.starts_with("spare") || low.starts_with("fill"))
                continue;
            i64 j = first_named(by_field, decl_list, f.name, [](const UfDecl& d) { return d.name; });
            if (j < 0) continue;
            usize at = decl_list[j].at;
            if (at == SIZE_MAX || !lint_macro_free(at, at + 1) || diag_source_line_has(t[at].line, "unused")) continue;
            if (t[at + 1].kind == Tok::Assign || t[at + 1].kind == Tok::LBrace) {
                bool call = false;
                int dd = 0;
                for (usize k = at + 1; k < uc.to && !call; ++k) {
                    dd += nesting(t[k].kind);
                    if (dd < 0 || (dd == 0 && (t[k].kind == Tok::Semi || t[k].kind == Tok::Comma))) break;
                    call = t[k].kind == Tok::LParen && t[k - 1].kind == Tok::Ident;
                }
                if (call) continue;
            }
            by_name[f.name].push_back(u32(cands.size()));
            cands.push_back({at, sd, {}, false, priv});
        }
    }
    if (cands.empty()) return;
    auto mem_init = [&](usize k) {
        if (t[k + 1].kind != Tok::LParen && t[k + 1].kind != Tok::LBrace) return false;
        usize e = closing(t, k + 1, SIZE_MAX);
        if (e == SIZE_MAX || (t[e + 1].kind != Tok::Comma && t[e + 1].kind != Tok::LBrace)) return false;
        usize j = k - 1;
        for (int n = 0; n < 64 && j > user_start_; ++n) {
            if (t[j].kind == Tok::Colon) return t[j - 1].kind == Tok::RParen || tok_ident(t[j - 1], "noexcept");
            if (t[j].kind != Tok::Comma || (t[j - 1].kind != Tok::RParen && t[j - 1].kind != Tok::RBrace)) return false;
            usize o = opener(j - 1, user_start_);
            if (o == SIZE_MAX || o <= user_start_ + 1 || t[o - 1].kind != Tok::Ident) return false;
            j = o - 2;
        }
        return false;
    };
    const usize nsyms = interner().size();
    constexpr u8 not_layout_name = 2, layout_name = 4, looked_up = 8;
    Vec<u8> sym_cls(nsyms, 0);
    Vec<const Vec<u32>*> live(nsyms, nullptr);
    for (auto& [sym, list] : by_name) live[sym] = &list;
    Vec<usize> decl_pos;
    decl_pos.reserve(cands.size() + 1);
    for (const Cand& c : cands) decl_pos.push_back(c.at);
    sort(decl_pos);
    decl_pos.push_back(SIZE_MAX);
    usize next_decl = 0;
    auto is_trigger = [&](u32 sym) {
        if (!(sym_cls[sym] & (not_layout_name | layout_name))) {
            StringView n = interner().name(sym);
            bool y = n == "alignof" || n == "_Alignof" || n == "__alignof__" || n.ends_with("offsetof") || n == "decltype"
                || n.starts_with("__is_") || n.starts_with("__has_") || n.starts_with("__builtin_") || n.starts_with("is_")
                || n.starts_with("has_") || n == "alignment_of" || n == "bit_cast" || n == "tuple_size"
                || n == "aligned_storage_t" || n == "aligned_union_t";
            sym_cls[sym] |= y ? layout_name : not_layout_name;
        }
        return (sym_cls[sym] & layout_name) != 0;
    };
    u8 pick[256] = {};
    pick[u8(Tok::Ident)] = pick[u8(Tok::KwTemplate)] = pick[u8(Tok::KwSizeof)] = 1;
    pick[u8(Tok::Eof)] = 2;
    const Token* tp = t.data();
    const usize nt = t.size();
    for (usize k = user_start_; k + 1 < nt; ++k) {
        Tok q0 = tp[k].kind;
        if (u8 pk = pick[u8(q0)]; pk != 1) {
            if (pk) break;
            continue;
        }
        Tok q1 = tp[k + 1].kind;
        if (q0 == Tok::Ident) {
            u32 sym = tp[k].sym;
            if (sym >= nsyms) continue;
            if (const Vec<u32>* list = live[sym]) {
                while (decl_pos[next_decl] < k) ++next_decl;
                if (decl_pos[next_decl] != k) {
                    Tok p = t[k - 1].kind;
                    auto own_statement = [&] {
                        usize j = k - 1;
                        while (j >= 2 && (t[j].kind == Tok::Dot || t[j].kind == Tok::Arrow)) {
                            --j;
                            if (t[j].kind == Tok::RBrack && (j = opener(j)) == SIZE_MAX) return true;
                            if (t[j].kind == Tok::LBrack) --j;
                            if (t[j].kind != Tok::Ident) return true;
                            --j;
                        }
                        Tok b = t[j].kind;
                        return b == Tok::Semi || b == Tok::LBrace || b == Tok::RBrace || b == Tok::RParen
                            || b == Tok::Colon || b == Tok::Comma || b == Tok::KwElse || b == Tok::KwDo;
                    };
                    bool write = (q1 == Tok::Assign && (p == Tok::Dot || p == Tok::Arrow) && own_statement()) || mem_init(k)
                        || (q1 == Tok::Assign && (p == Tok::Semi || p == Tok::LBrace || p == Tok::RBrace));
                    bool all_read = !write;
                    for (u32 ci : *list) {
                        ++cands[ci].toks;
                        if (write) cands[ci].writes.push_back(k);
                        else cands[ci].read = true;
                        all_read &= cands[ci].read;
                    }
                    if (all_read) live[sym] = nullptr;
                }
            }
            if ((q1 != Tok::LParen && q1 != Tok::Lt) || (sym_cls[sym] & not_layout_name) || !is_trigger(sym)) continue;
        } else if (q0 == Tok::KwTemplate ? q1 != Tok::Lt : q1 != Tok::LParen) {
            continue;
        }
        bool so = q0 == Tok::KwSizeof;
        if (so) {
            usize j = enclosing_open(k, std::max(user_start_, k > 16 ? k - 16 : 0));
            if (j != SIZE_MAX && t[j].kind == Tok::LParen && t[j - 1].kind == Tok::Ident) {
                StringView c = interner().name(t[j - 1].sym);
                if (c.ends_with("malloc") || c.ends_with("calloc") || c.ends_with("realloc") || c == "aligned_alloc")
                    continue;
            }
        }
        int d = 0;
        for (usize j = k + 1; j < t.size() && j < k + 64; ++j) {
            Tok q = t[j].kind;
            if (q == Tok::LParen || q == Tok::Lt || q == Tok::LBrack) ++d;
            else if ((q == Tok::RParen || q == Tok::Gt || q == Tok::RBrack) && --d == 0) break;
            else if (q == Tok::Shr && (d -= 2) <= 0) break;
            else if (q == Tok::Semi || q == Tok::LBrace) break;
            if (q != Tok::Ident || t[j].sym >= nsyms || (sym_cls[t[j].sym] & looked_up)) continue;
            sym_cls[t[j].sym] |= looked_up;
            if (auto it = by_cls_name.find(t[j].sym); it != by_cls_name.end())
                work.insert(work.end(), it->second.begin(), it->second.end());
            else if (const Entry* e = lookup(t[j].sym); e && e->kind == EntryKind::Type && e->p) {
                const Type* ty = static_cast<const Type*>(e->p);
                if (ty->is_struct() && ty->sd) work.push_back(ty->sd);
            }
        }
    }
    UnorderedSet<const StructDef*> bytes(work.begin(), work.end());
    work.assign(bytes.begin(), bytes.end());
    while (!work.empty()) {
        const StructDef* sd = work.back();
        work.pop_back();
        auto hold = [&](const Type* ft) {
            while (ft && ft->kind == TypeKind::Array) ft = ft->base;
            if (ft && ft->is_struct() && ft->sd && bytes.insert(ft->sd).second) work.push_back(ft->sd);
        };
        for (const Field& f : sd->fields) {
            hold(f.ty);
            hold(f.top_anon);
            if (f.anon_of && bytes.insert(f.anon_of).second) work.push_back(f.anon_of);
        }
        for (const BaseSpec& bs : sd->bases) hold(bs.ty);
    }
    for (Cand& c : cands)
        if (bytes.contains(c.sd)) c.read = true;
    auto warns_as = [&](const Cand& c) {
        bool header = diag_line_in_header(t[c.at].line);
        Warn w = c.priv && warn_on(Warn::UnusedPrivateField) ? Warn::UnusedPrivateField : Warn::UnusedField;
        return (c.writes.empty() && header) || !warn_on(w) || (!Plugin::whole_program && (!c.priv || header)) ? Warn::Count : w;
    };
    if (none_of(cands, [&](const Cand& c) { return !c.read && warns_as(c) != Warn::Count; })) return;
    Vec<u32> text;
    for (const Cand& c : cands)
        if (!c.read) {
            if (text.empty()) text.assign(nsyms, 0);
            text[t[c.at].sym] = 1;
        }
    if (!text.empty())
        for (usize k = 0; k < lx_.user_raw_n; ++k)
            if (const Token& r = lx_.user_raw[k]; r.kind == Tok::Ident && r.sym < nsyms && text[r.sym]) ++text[r.sym];
    for (Cand& c : cands)
        if (!c.read && text[t[c.at].sym] > c.toks + 2) c.read = true;
    UnorderedSet<const StructDef*> touched;
    for (const Cand& c : cands)
        if (c.read || !c.writes.empty()) touched.insert(c.sd);
    for (const Cand& c : cands) {
        Warn w = warns_as(c);
        if ((!touched.contains(c.sd) && !c.priv) || c.read || w == Warn::Count) continue;
        StringView n = interner().name(t[c.at].sym);
        String cls(interner().name(c.sd->name));
        if (!diag_quiet()) {
            diag_span(t[c.at].loc(), u32(n.size()));
            if (!c.writes.empty()) {
                String where;
                for (usize i = 0; i < c.writes.size() && i < 3; ++i) {
                    String w = diag_where(t[c.writes[i]].loc());
                    if (usize sl = w.rfind('/'); sl != String::npos) w = w.substr(sl + 1);
                    where += (i ? ", " : "") + w;
                }
                if (c.writes.size() > 3) where += ", ...";
                if (c.writes.size() == 1) diag_label("written in 1 place ({})", where);
                else diag_label("written in %zu places (%s)", c.writes.size(), where.c_str());
            }
            diag_help("remove it, or use it");
        }
        if (w == Warn::UnusedPrivateField)
            warning(w, t[c.at].loc(), "private field '{}' is never {}", n,
                    c.writes.empty() ? "used" : "read");
        else if (c.writes.empty())
            warning(w, t[c.at].loc(), "field '{}' of '{}' is never used in the program", n, cls);
        else
            warning(w, t[c.at].loc(), "field '{}' of '{}' is written but never read in the program",
                    n, cls);
    }
}

}
