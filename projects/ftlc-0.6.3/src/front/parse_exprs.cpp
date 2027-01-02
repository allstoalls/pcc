// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

Expr* Parser::expression() {
    Expr* e = assignment();
    while (accept(Tok::Comma)) {
        Expr* r = assignment();
        if (!cxx() && (r->ty->kind == TypeKind::Func || r->ty->kind == TypeKind::Array)) r = rvalue(r);
        if (cxx() && fn_ && folded_var(r) && !r->var->nttp && !in_runtime())
            r = use_var(r->var, r->loc);
        if (comma_op_ && !in_runtime()
            && (e->ty->is_struct() || e->ty->is_enum || r->ty->is_struct() || r->ty->is_enum)
            && e->ty->kind != TypeKind::Void && r->ty->kind != TypeKind::Void) {
            Expr* l = e;
            Expr* pre = effect_free(e) || effect_free(r) ? nullptr : lvalue_first(l, r->loc);
            if (Expr* u = user_operator("operator,", {l, r}, r->loc)) {
                e = comma(pre, u);
                continue;
            }
        }
        if (cxx() && r->kind == ExprKind::Comma && r->b->kind == ExprKind::Var && r->b->var->prvalue
            && r->b->ty->is_class())
            e = comma(comma(e, r->a), r->b);
        else e = comma(e, r);
        if (cxx() && e->kind == ExprKind::Comma && lvalue_like(r) && r->ty->kind != TypeKind::Void)
            e->lv_comma = true;
    }
    return e;
}

void Parser::c_check_read_only(const Expr* l, const char* what) {
    if (l->kind == ExprKind::Deref && !in_runtime()) {
        const Expr* q = l->a->kind == ExprKind::Add || l->a->kind == ExprKind::Sub ? l->a->a : l->a;
        if (q->ty->is_ptr() && q->ty->const_pointee) fatal(l->loc, "{} of read-only location", what);
    }
    if (l->kind == ExprKind::Member && l->a->ty->sd && !in_runtime()) {
        const Expr* b = l;
        while (b->kind == ExprKind::Member) b = b->a;
        if ((b->kind == ExprKind::Var && b->var->is_const) || (b->kind == ExprKind::Deref && b->a->ty->is_ptr() && b->a->ty->const_pointee))
            for (const Field& f : l->a->ty->sd->fields)
                if (f.offset == u32(l->ival) && f.ty == l->ty)
                    fatal(l->loc, "{} of member '{}' in read-only object", what, String(interner().name(f.name)));
    }
    if (in_runtime() || !c_const_obj(l)) return;
    if (!l->ty->is_ptr() && !is_sf(l->ty)) {
        if (l->kind == ExprKind::Var)
            warning(Warn::ReadOnlyAssignment, l->loc, "{} of read-only variable '{}'", what,
                    String(interner().name(l->var->name)));
        else if (l->kind == ExprKind::Member && l->a->ty->is_struct() && l->a->ty->sd)
            for (const Field& f : l->a->ty->sd->fields)
                if (f.is_const && f.offset == u32(l->ival) && f.ty == l->ty) {
                    warning(Warn::ReadOnlyAssignment, l->loc, "{} of read-only member '{}'", what,
                            String(interner().name(f.name)));
                    break;
                }
        return;
    }
    if (l->kind == ExprKind::Var)
        fatal(l->loc, "{} of read-only variable '{}'", what, String(interner().name(l->var->name)));
    if (l->kind == ExprKind::Member && l->a->ty->is_struct() && l->a->ty->sd)
        for (const Field& f : l->a->ty->sd->fields)
            if (f.is_const && f.offset == u32(l->ival) && f.ty == l->ty)
                fatal(l->loc, "{} of read-only member '{}'", what, String(interner().name(f.name)));
    fatal(l->loc, "{} of read-only location", what);
}

#if FTLC_CUDA
void Parser::check_read_only(const Expr* l, const char* what, Tok op) {
#else
void Parser::check_read_only(const Expr* l, const char* what) {
#endif
    if (in_contract() && obj_const(l)) [[unlikely]]
        fatal(l->loc, "{} of read-only location: a contract assertion sees its variables as const", what);
    if (l->kind == ExprKind::Int && l->var && !in_runtime()) [[unlikely]]
        fatal(l->loc, "{} of read-only variable '{}'", what, String(interner().name(l->var->name)));
    auto field_at = [](const Field& f, const Expr* m) {
        return f.offset == m->ival && f.bit_offset == m->bit_offset && f.bit_width == m->bit_width && same_type(f.ty, m->ty);
    };
    if (l->ty->is_owning()) {
        if (obj_const(l)) {
            if (sfinae_fails()) return;
#if !FTLC_CUDA
            Tok op = peek().kind;
#endif
            if (op != Tok::Assign && (op < Tok::PlusEq || op > Tok::ShrEq)) op = Tok::Assign;
            fatal(l->loc, "cannot call non-const member function 'operator{}' on a const '{}'", token_name(op),
                  Types::display(Types::unqual(l->ty)));
        }
        return;
    }
    if (!l->ty->is_scalar() && !is_sf(l->ty)) {
#if FTLC_CUDA
        if (sfinae_ && op == Tok::Assign && l->ty->is_struct() && obj_const(l)) {
#else
        if (sfinae_ && l->ty->is_struct() && obj_const(l)) {
#endif
            bool const_assign = has_member_template_named(l->ty, S_assign);
            for (const Func* m : methods_named(l->ty->sd, S_assign)) const_assign |= m->ty->fn_const;
            if (!const_assign) sfinae_fail_ = true;
        }
        return;
    }
    if (obj_const(l) && sfinae_fails()) return;
    if (l->kind == ExprKind::Member && l->a->ty->is_class() && !in_runtime()
        && (l->a->ty->sd->const_fields || l->a->ty->sd->is_closure)) {
        bool any = false, all_const = true;
        for (const Field& f : l->a->ty->sd->fields)
            if (field_at(f, l) && (!l->lv_comma || f.is_const))
                any = true, all_const &= f.is_const;
        if (any && all_const)
            for (const Field& f : l->a->ty->sd->fields)
                if (field_at(f, l) && f.is_const)
                    fatal(l->loc, "{} of read-only member '{}'", what, String(interner().name(f.name)));
    }
#ifdef FTL_CHECKED
    else if (l->kind == ExprKind::Member && l->a->ty->is_class() && !in_runtime()
             && any_of(l->a->ty->sd->fields, [](const Field& f) { return f.is_const; }))
        fatal(l->loc, "internal: a const member in a class without const_fields");
#endif
    const Expr* b = l;
    while (b->kind == ExprKind::Member && b->a->ty->is_class()) b = b->a;
    auto tmp = [](const Var* v) { return v->is_temp; };
    const Var* v = nullptr;
    if (b->kind == ExprKind::Var && b->var->ty->kind != TypeKind::Ref
        && (b->var->global ? b->ty->cv & Type::cv_const : b->var->cv & Var::obj_const))
        v = b->var;
    else if (const Expr* pa = b->kind == ExprKind::Deref ? b->a : nullptr; pa && [&] {
                 while (pa->kind == ExprKind::Cast && (b->ty->cv & Type::cv_const)) pa = pa->a;
                 return pa->kind == ExprKind::Var && !pa->var->global
                     && (pa->var->ty->kind == TypeKind::Ptr || pa->var->ty->kind == TypeKind::Ref)
                     && (pa->var->ty->pcv & Type::cv_const);
             }())
        v = pa->var;
    else if (b->kind == ExprKind::Deref && b->a->kind == ExprKind::Add && (b->ty->cv & Type::cv_const)) {
        const Expr* x = b->a->a;
        while (x->kind == ExprKind::Cast || x->kind == ExprKind::AddrOf) x = x->a;
        if (x->kind == ExprKind::Var && !x->var->global && x->var->ty->kind == TypeKind::Array) v = x->var;
    }
    bool typed = !v && b->kind == ExprKind::Deref && (b->ty->cv & Type::cv_const) && !in_runtime();
    if (typed && b == l) {
        const Expr* x = b->a->kind == ExprKind::Add ? b->a->a : b->a;
        while (x->kind == ExprKind::Cast || x->kind == ExprKind::AddrOf) x = x->a;
        if (x->kind == ExprKind::Deref && x->ty->kind == TypeKind::Array && x->a->kind == ExprKind::Member
            && x->a->a->ty->is_class() && x->a->a->ty->sd->is_closure)
            fatal(l->loc, "{} of read-only location", what);
    }
    if (!v && l->kind == ExprKind::Deref && !in_runtime() && !in_template_code()) {
        auto literal = [](const Expr* e) {
            while (e->kind == ExprKind::Cast && !e->lv_comma) e = e->a;
            return (e->kind == ExprKind::AddrOf ? e->a : e)->kind == ExprKind::Str;
        };
        const Expr* q = l->a->kind == ExprKind::Add || l->a->kind == ExprKind::Sub ? l->a->a : l->a;
        if (cxx() && (literal(q) || (l->a->kind == ExprKind::Add && literal(l->a->b))))
            fatal(l->loc, "{} of read-only location: a string literal", what);
        if (q->kind == ExprKind::Member && q->ival == 0 && q->a->ty->is_owning() && obj_const(q->a))
            fatal(l->loc, "{} of read-only location", what);
    }
    if (v ? tmp(v) || in_runtime() : !typed) return;
    String mname;
    for (const Expr* m = l; m != b; m = m->a) {
        bool found = false;
        for (const Field& f : m->a->ty->sd->fields)
            if (field_at(f, m)) {
                if (f.is_mutable) return;
                if (mname.empty()) mname = Types::display(Types::unqual(m->a->ty)) + "::" + String(interner().name(f.name));
                found = true;
            }
        if (!found) return;
    }
    if (!mname.empty()) fatal(l->loc, "{} of member '{}' in read-only object", what, mname);
    if (!v) fatal(l->loc, "{} of read-only location", what);
    String name(interner().name(v->name));
    if (b->kind == ExprKind::Var) fatal(l->loc, "{} of read-only variable '{}'", what, name);
    if (v->ty->kind == TypeKind::Ref) fatal(l->loc, "{} of read-only reference '{}'", what, name);
    fatal(l->loc, "{} of read-only location '*{}'", what, name);
}

static bool names_var(const Expr* e, const Var* v) {
    if (!e) return false;
    if (e->kind == ExprKind::Var && e->var == v) return true;
    if (Expr::has_args(e->kind))
        for (const Expr* x : e->cargs())
            if (names_var(x, v)) return true;
    return names_var(e->a, v) || (e->kind != ExprKind::Call && names_var(e->b, v))
        || (e->kind == ExprKind::Cond && names_var(e->c, v));
}

Expr* Parser::assignment() {
    usize l0 = pos_, lt = temps_.size(), le = exc_calls_.size();
    Expr* l = conditional();
    if (Tok k = peek().kind; k != Tok::Assign && (k < Tok::PlusEq || k > Tok::ShrEq)) return l;
    return assignment_op(l, l0, lt, le);
}

[[gnu::noinline]] Expr* Parser::assignment_op(Expr* l, usize l0, usize lt, usize le) {
    SrcLoc loc = peek().loc();
    bool rhs_before = cxx() && has_exc_ && fn_ && temps_.size() >= lt && l->is_lvalue();
    Vec<Expr*> left;
    if (rhs_before) calls_in(l, left);
    auto arm_left = [&](usize temps, usize n) {
        for (usize i = 0, end = exc_calls_.size(); n && i < left.size(); ++i) {
            if (std::any_of(exc_calls_.begin() + min(le, end), exc_calls_.begin() + end,
                            [&](const ExcCall& c) { return c.call == left[i]; }))
                continue;
            note_exc_first();
            exc_calls_.push_back({left[i], fn_, temps});
        }
    };
    auto rhs_late = [&](usize own, usize t2, usize e2) {
        usize n = temps_.size() - t2, at = t2 - own;
        if (!rhs_before || temps_.size() <= t2 || t2 < own) return;
        for (usize k = le; k < exc_calls_.size(); ++k) {
            ExcCall& c = exc_calls_[k];
            if (c.fn != fn_) continue;
            if (k >= e2) c.temps -= c.temps >= t2 && c.temps < t2 + n ? own : 0;
            else if (contains(left, c.call)) c.temps += n, c.outer += c.outer > at ? n : 0;
        }
        arm_left(at + n, n);
        std::rotate(temps_.begin() + at, temps_.begin() + t2, temps_.end());
    };
    auto rhs_first = [&](usize t1, usize e1) {
        if (rhs_before) {
            if (temps_.size() < t1 || t1 < lt) return;
            usize n = temps_.size() - t1, own = t1 - lt;
            if (!n && !own) return;
            for (usize k = le; k < exc_calls_.size(); ++k) {
                ExcCall& c = exc_calls_[k];
                if (c.fn != fn_) continue;
                if (k < e1) c.temps += n, c.outer += c.outer > lt ? n : 0;
                else c.temps -= min(own, c.temps - min(c.temps, lt)), c.outer -= c.outer > t1 ? own : 0;
            }
            arm_left(lt + n, n);
            std::rotate(temps_.begin() + lt, temps_.begin() + t1, temps_.end());
            return;
        }
        usize t0 = t1;
        if ((exc_calls_.size() > e1 || temps_.size() > t1) && t1 && cxx() && (!l->ty->is_class() || l->is_lvalue()))
            while (t0 > 0 && names_var(l, temps_[t0 - 1])) --t0;
        if (t1 == t0) return;
        usize n = temps_.size() - t1;
        for (usize k = fn_exc_from(e1); k < exc_calls_.size(); ++k)
            if (ExcCall& c = exc_calls_[k]; c.fn == fn_ && c.temps > t0)
                c.temps = k < e1 ? c.temps + n : c.temps - (t1 - t0);
        std::rotate(temps_.begin() + t0, temps_.begin() + t1, temps_.end());
    };
    ExprKind op;
    if (Tok k = peek().kind; k == Tok::Assign || (k >= Tok::PlusEq && k <= Tok::ShrEq)) {
        if (l->kind == ExprKind::Var) l->var->written = true;
#if FTLC_CUDA
        if (cxx()) check_read_only(l, "assignment", k);
#else
        if (cxx()) check_read_only(l);
#endif
        else c_check_read_only(l, "assignment");
    }
    switch (peek().kind) {
        case Tok::Assign:
            next();
            if (is(Tok::LBrace) && cxx()) {
                if (l->ty->kind == TypeKind::Array) fatal(l->loc, "array type is not assignable");
                usize t1 = temps_.size(), e1 = exc_calls_.size();
                Expr* r = initializer();
                if (rhs_before) rhs_first(t1, e1);
                usize t2 = temps_.size(), e2 = exc_calls_.size();
                vec_reassign_ = l->ty->is_vector();
                Expr* e = assign(l, r);
                vec_reassign_ = false;
                rhs_late(t1 - lt, t2, e2);
                return e;
            }
            {
                usize op_at = pos_ - 1, t1 = temps_.size(), e1 = exc_calls_.size();
                Expr* r = assignment();
                rhs_first(t1, e1);
                if (sanitize.checks) [[unlikely]]
                    ub_at_store(r, loc);
                if (w_self_assign_ && pos_ > user_start_ && l->kind == r->kind && l->is_lvalue()) [[unlikely]]
                    warn_self_assign(l, r, l0, op_at);
                usize t2 = temps_.size(), e2 = exc_calls_.size();
                Expr* e = assign_expr(l, r, loc);
                rhs_late(t1 - lt, t2, e2);
                return e;
            }
        case Tok::PlusEq: op = ExprKind::Add; break;
        case Tok::MinusEq: op = ExprKind::Sub; break;
        case Tok::StarEq: op = ExprKind::Mul; break;
        case Tok::SlashEq: op = ExprKind::Div; break;
        case Tok::PercentEq: op = ExprKind::Rem; break;
        case Tok::AmpEq: op = ExprKind::BitAnd; break;
        case Tok::PipeEq: op = ExprKind::BitOr; break;
        case Tok::CaretEq: op = ExprKind::BitXor; break;
        case Tok::ShlEq: op = ExprKind::Shl; break;
        case Tok::ShrEq: op = ExprKind::Shr; break;
        default: return l;
    }
    next();
    if (cxx() && op == ExprKind::Add && is(Tok::LBrace)
        && l->ty->is_string()) {
        Expr* list = initializer();
        if (any_of(list->args(), [](Expr* a) { return !a->ty->is_arith() && !a->ty->is_enum; }))
            return string_append(l, string_from_list(list, loc, false), loc);
        Expr* pre;
        l = once_lvalue(l, &pre);
        Expr* seq = pre;
        for (Expr* a : list->args()) seq = comma(seq, string_append(l, a, loc));
        return comma(seq, l);
    }
    if (cxx() && is(Tok::LBrace) && is_class_like(l->ty)) {
        Expr* list = initializer();
        if (Expr* u = user_operator(String(op_name(op)) + "=", {l, list}, loc)) return u;
        fatal(loc, "no match for '{}=' with a braced-init-list operand", op_name(op));
    }
    usize t1 = temps_.size(), e1 = exc_calls_.size();
    Expr* r = assignment();
    rhs_first(t1, e1);
    if (cxx() && op == ExprKind::Add && l->ty->is_string()) {
        if (r->kind != ExprKind::InitList && !lib_base_type(r->ty)
            && (is_class_like(r->ty) || (!in_runtime() && (r->ty->is_scalar() || r->ty->is_enum))))
            if (Expr* u = user_operator("operator+=", {l, r}, loc)) return u;
        r = string_operand(l, r, loc, "operator+=");
    }
    usize t2 = temps_.size(), e2 = exc_calls_.size();
    Expr* e = compound_assign(op, l, r, loc);
    rhs_late(t1 - lt, t2, e2);
    return e;
}

Expr* Parser::assign_expr(Expr* l, Expr* r, SrcLoc loc) {
    if (sfinae_ && fp_down(unref(r->ty), unref(l->ty))) return sfinae_fails(), l;
    if (cxx() && l->ty->is_string()) r = string_operand(l, r, loc, "operator=");
    if (l->ty->is_struct() && cxx() && !obj_const(l)
        && !(r->ty->is_struct() && r->ty->sd != l->ty->sd && !is_base_of(l->ty, r->ty, nullptr)))
        check_elem_copy(r, false);
    bool implicit_check = l->ty->is_struct() && cxx() && (!in_runtime() || soft_depth > 0);
    if (implicit_check && soft_depth > 0) check_implicit_assign(l, r, loc);
    if (l->ty->is_struct() && cxx())
        if (Expr* t = assign_through_refs(l, r)) return t;
    Expr* e = assign(l, r, l->ty->is_struct());
    if (implicit_check && soft_depth == 0 && !(fn_ && fn_->inst_of)) check_implicit_assign(l, r, loc);
#if FTLC_CUDA
    if (const Expr* call = implicit_check ? comma_last(e) : nullptr) {
        while (call->kind == ExprKind::Deref || call->kind == ExprKind::Cast) call = comma_last(call->a);
        if (call->kind == ExprKind::Call && call->fn->defaulted && call->fn->method == S_assign
            && call->fn->cls->sd == l->ty->sd
            && !(r->ty->is_struct() && r->ty->sd == l->ty->sd) && implicit_assign_deleted(unqual(l->ty), true))
            fatal(loc, "call to deleted assignment operator of '{}'", Types::display(unqual(l->ty)));
    }
#endif
    return at_operator(e, ExprKind::Assign, loc);
}

void Parser::check_implicit_assign(Expr* l, Expr* r, SrcLoc loc) {
    Type* t = unqual(l->ty);
    if (!r->ty->is_struct() || unqual(r->ty)->sd != t->sd || (l->ty->cv & Type::cv_const)) return;
    complete_lazy(t);
    Vec<Func*> own;
    collect_methods(t, S_assign, own);
    if ((!t->sd->user_class && !t->sd->is_closure) || !own.empty()) {
        if (soft_depth == 0 || !t->sd->const_fields) return;
        Type* from = ref(r->ty);
        from->rref = is_rvalue(r);
        bool user = any_of(own, [](const Func* m) { return !m->defaulted; });
        if (fn_ && fn_ == trait_fn_ ? user || !implicit_assign_deleted(t, is_rvalue(r)) : probe_assignable(ref(t), from))
            return;
    } else if (!implicit_assign_deleted(t, is_rvalue(r))) return;
    else if (!obj_const(r) && any_of(t->sd->member_templates, [](TemplateDef* d) { return d->name == S_assign; })
             && member_template_takes(t, false, l, r, is_rvalue(r), false))
        return;
    fatal(loc, "call to deleted {} assignment operator of '{}'{}", is_rvalue(r) ? "move" : "copy", Types::display(t),
          deleted_special_reason(t, is_rvalue(r) ? SmMoveAssign : SmCopyAssign));
}

bool Parser::user_copy_deep(Type* t) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (!t->is_struct()) return false;
    if (has_user_copy_ops(t)) return true;
    for (const BaseSpec& b : t->sd->bases)
        if (user_copy_deep(b.ty)) return true;
    return any_of(t->sd->fields, [&](const Field& f) { return !f.variant && user_copy_deep(f.ty); });
}

bool Parser::has_user_copy_ops(Type* t, bool instances) {
    for (Func* m : t->sd->methods) {
        if (m->inst_of || (m->tmpl_inst && !instances)) continue;
        if (m->is_ctor && m->ty->params.size() > m->hidden && m->defaults_from(1)) {
            Type* p = m->ty->params[m->hidden];
            if (p->kind == TypeKind::Ref && p->base->is_struct() && p->base->sd == t->sd) return true;
        }
        if (m->method == S_assign) return true;
    }
    return false;
}

Type* Parser::ordering_type(int k) {
    if (!ordering_types_[k]) {
        Type* t = arena().make<Type>();
        *t = *int_type;
        t->ptr_cache = nullptr;
        t->unq = t->quals = nullptr;
        t->is_enum = true;
        ordering_types_[k] = t;
    }
    return ordering_types_[k];
}

bool Parser::is_ordering_name(const Token& t, int q) const {
    if (t.kind != Tok::Ident) return false;
    if (!spec_name(t.sym)) {
        need_decl(t.sym);
        return false;
    }
    const Entry* e = q == qual_std ? nullptr : q >= 0 ? lookup_in(u32(q), t.sym) : lookup(t.sym);
    return !e && (t.sym == S_strong_ordering || t.sym == S_weak_ordering || t.sym == S_partial_ordering);
}

bool Parser::lvalue_behind_comma(const Expr* e) {
    if (lvalue_like(e)) return true;
    if (e->kind != ExprKind::Comma) return false;
    e = comma_last(e);
    while (e->kind == ExprKind::Member) e = e->a;
    if (e->kind == ExprKind::Var && e->var->global && !e->var->prvalue && !e->var->is_temp) return true;
    return e->kind == ExprKind::Deref && e->a->kind != ExprKind::AddrOf;
}

bool Parser::arm_converts_to_class(Expr* x, Type* ct) {
    if (x->ty->kind == TypeKind::Void) return false;
    if (x->ty->is_class() && (x->ty->sd == ct->sd || is_base_of(ct, x->ty, nullptr))) return true;
    if (x->ty->is_class() && is_base_of(x->ty, ct, nullptr)) return false;
    if (x->ty->is_class() && has_conversion_to(x, ct)) return true;
    if (is_function_wrapper(ct)) return true;
    if (ct->sd->str_view) return !x->ty->is_class() || x->ty->sd->std_string || string_like_base(x->ty);
    Vec<Func*> ctors;
    for (Func* m : ct->sd->methods)
        if (m->is_ctor) ctors.push_back(m);
    Vec<Expr*> one{x};
    if (!ct->sd->member_templates.empty()) add_member_templates(ct, ct->sd->name, one, ctors, false);
    erase_if(ctors, [](Func* f) { return f->is_explicit; });
    Vec<Expr*> full{pointee_obj(ct, int_lit(0, ptr(ct), x->loc)), x};
    if (!ctors.empty() && pick_overload(ctors, full, x->loc, nullptr, ct->sd->name)) return true;
    Type* ib = ct->sd->inherit_ctors;
    return ib && ib->is_struct() && ib->sd != ct->sd
        && !(x->ty->is_class() && (x->ty->sd == ib->sd || is_base_of(ib, x->ty, nullptr)))
        && arm_converts_to_class(x, ib);
}

Expr* Parser::conditional() {
    Expr* c = binary_expr(0);
    if (!is(Tok::Question)) return c;
    return conditional_rest(c);
}

[[gnu::noinline]] Expr* Parser::conditional_rest(Expr* c) {
    Override sv(cond_dt_, nullptr);
    Override sv_prv(cond_dt_prv_, false);
    if (++nest_depth_ > max_nest_depth) [[unlikely]]
        nesting_exceeded();
    Expr* r = conditional_parse(c);
    --nest_depth_;
    if (cond_dt_ || cond_dt_prv_) [[unlikely]]
        decltype_types_[r] = cond_dt_ ? cond_dt_ : r->ty->is_class() ? r->ty : Types::unqual(r->ty);
    return r;
}

Type* Parser::qual_combined_ptr(Type* a, Type* b) {
    Vec<u8> cv;
    usize last_diff = 0;
    Type *x = a, *y = b;
    for (;;) {
        if (!x->is_ptr() || !y->is_ptr() || x->mem_of || y->mem_of || x->nullp || y->nullp) return nullptr;
        if (x->pcv != y->pcv) last_diff = cv.size();
        cv.push_back(x->pcv | y->pcv);
        x = x->base, y = y->base;
        if (!x->is_ptr() || !y->is_ptr()) break;
    }
    if (!same_type(x, y)) return nullptr;
    for (usize k = 0; k < last_diff; ++k) cv[k] |= Type::cv_const;
    Type* t = x;
    for (usize j = cv.size(); j-- > 0;) t = ptr(qual(t, cv[j]));
    return t;
}

#if FTLC_CUDA
bool Parser::same_but_cv(Type* a, Type* b) {
    for (; a->kind == TypeKind::Array && b->kind == TypeKind::Array && a->count == b->count; a = a->base) b = b->base;
    return same_type(Types::unqual(a), Types::unqual(b));
}

#endif
void Parser::cond_decltype(Expr* a, Expr* b) {
    auto cat = [&](const Expr* x) {
        if (auto it = decltype_types_.find(x); it != decltype_types_.end())
            return it->second->kind != TypeKind::Ref ? 0 : it->second->rref ? 2 : 1;
        const Expr* l = comma_last(x);
        if (x->xvalue || l->xvalue) return 2;
        if (l->kind == ExprKind::Var && (l->var->prvalue || l->var->is_temp)) return 0;
        if (l->kind == ExprKind::Int) return l->var && !l->var->nttp && l->var->ty->kind != TypeKind::Ref ? 1 : 0;
        return lvalue_like(x) || l->kind == ExprKind::Str || l->kind == ExprKind::FuncRef ? 1 : 0;
    };
    auto type = [&](const Expr* x) {
        if (auto it = decltype_types_.find(x); it != decltype_types_.end())
            return it->second->kind == TypeKind::Ref ? qual(it->second->base, it->second->pcv) : it->second;
        const Expr* l = comma_last(x);
        u8 cv = (obj_const(x) || (l->kind == ExprKind::Int && l->var && l->var->is_const) ? Type::cv_const : 0)
            | (obj_vol(x) ? Type::cv_volatile : 0);
        return qual(l->kind == ExprKind::FuncRef ? visible_func_type(l->fn) : x->ty, cv);
    };
    auto glvalue = [&](Type* t, int c) {
        Type* r = ref(t);
        r->rref = c == 2;
        return r;
    };
    auto decayed = [&](Type* t) {
        if (t->kind == TypeKind::Array) return ptr(t->base);
        if (t->kind == TypeKind::Func) return ptr(t);
        return t->is_class() ? t : Types::unqual(t);
    };
    Type *ta = type(a), *tb = type(b);
    int ca = cat(a), cb = cat(b);
    bool va = ta->kind == TypeKind::Void, vb = tb->kind == TypeKind::Void;
    if (va || vb) {
        if (va && vb) cond_dt_ = void_type;
        else if (int k = va ? cb : ca) cond_dt_ = glvalue(va ? tb : ta, k);
        else cond_dt_ = decayed(va ? tb : ta);
        return;
    }
    Type *ua = Types::unqual(ta), *ub = Types::unqual(tb);
    u8 cva = ta->kind == TypeKind::Array ? 0 : ta->cv, cvb = tb->kind == TypeKind::Array ? 0 : tb->cv;
    u8 cv = cva | cvb;
    if (ca && ca == cb && same_type(ua, ub)) {
        if (cv == cva || cv == cvb) cond_dt_ = glvalue(qual(ua, cv), ca);
        else if (!ua->is_class()) cond_dt_prv_ = true;
        return;
    }
#if FTLC_CUDA
    if (ca && ca == cb && ta->kind == TypeKind::Array && tb->kind == TypeKind::Array) {
        const u8 x = ta->elem()->cv, y = tb->elem()->cv, both = x | y;
        if (same_but_cv(ta, tb) && (both == x || both == y)) {
            cond_dt_ = glvalue(both == x ? ta : tb, ca);
            return;
        }
    }
#endif
    if (ua->is_struct() || ub->is_struct()) {
        if (!ua->is_struct() || !ub->is_struct()) {
            bool sa = ua->is_struct();
            if ((sa ? cva : cvb) && !is_i128(sa ? ua : ub) && conv_seq(nullptr, sa ? ua : ub, sa ? b : a, false).viable())
                cond_dt_ = qual(sa ? ua : ub, sa ? cva : cvb);
            return;
        }
        bool ab = base_or_lib_base(ua, ub), ba = !ab && base_or_lib_base(ub, ua);
        if (!same_type(ua, ub) && !ab && !ba) return;
        Type* base = ab || same_type(ua, ub) ? ua : ub;
        u8 bcv = base == ua ? cva : cvb, dcv = base == ua ? cvb : cva;
        if (ca && ca == cb && (bcv | dcv) == bcv) cond_dt_ = glvalue(qual(base, bcv), ca);
        else cond_dt_ = qual(base, bcv | dcv);
        return;
    }
    Type *pa = decayed(ta), *pb = decayed(tb);
    if (pa->is_arith() && pb->is_arith() && !pa->mem_of && !pb->mem_of) {
        cond_dt_prv_ = true;
        return;
    }
    if (!(pa->is_ptr() || pa->mem_of) || !(pb->is_ptr() || pb->mem_of)) return;
    if (pa->nullp || pb->nullp) cond_dt_ = pa->nullp ? pb : pa;
    else if (same_type(pa, pb)) cond_dt_ = pa;
    else if (Type* q = qual_combined_ptr(pa, pb)) cond_dt_ = q;
    else if (Type* q = composite_ptr(pa, pb)) cond_dt_ = q;
}

static bool string_lit_behind(const Expr* x, bool user) {
    while (x->kind == ExprKind::Cast || x->kind == ExprKind::AddrOf) {
        if (user && x->kind == ExprKind::AddrOf && x->a->kind == ExprKind::Str && x->ty->is_ptr()
            && !(Types::pointee_cv(x->ty) & Type::cv_const))
            return false;
        x = x->a;
    }
    return x->kind == ExprKind::Str;
}

Expr* Parser::conditional_parse(Expr* c) {
    usize q0 = pos_;
    if (!accept(Tok::Question)) return c;
    usize t0 = temps_.size();
    Expr* a;
    Type* promoted = is(Tok::Colon) && c->ty->is_integer() ? operand_type(c) : nullptr;
    if (is(Tok::Colon)) a = omitted_middle_arm(c);
    else {
        int known = bounds_cond(c);
        bounds_quiet_ += known == 0;
        a = expression();
        bounds_quiet_ -= known == 0;
    }
    usize a1 = pos_;
    usize t1 = temps_.size();
    expect(Tok::Colon);
    int known_b = toks_[q0 + 1].kind != Tok::Colon ? bounds_cond(c) : -1;
    bounds_quiet_ += known_b == 1;
    Expr* b = assignment();
    bounds_quiet_ -= known_b == 1;
    if (promoted && !same_type(promoted, operand_type(a)) && !(cxx() && same_type(a->ty, b->ty))) a = cast(a, promoted);
    return finish_cond(c, a, b, {q0, a1, pos_, t0, t1, is_assign_or_incdec(peek(is(Tok::RParen) ? 1 : 0).kind)});
}

[[noreturn]] static void cond_types_differ(const Expr* c, const Expr* a, const Expr* b) {
    fatal(c->loc, "operands to '?:' have different types '{}' and '{}'", Types::display(a->ty),
          Types::display(b->ty));
}

Expr* Parser::omitted_middle_arm(Expr*& c) {
    i64 cval;
    if (!fn_ || (c->ty->is_integer() && constant_int(c, &cval))) {
        return c;
    }
    bool cls = cxx() && c->ty->is_class() && !value_temp(c->ty);
    if (cls && !c->is_lvalue()) {
        c = materialize(c);
        const Expr* obj = comma_last(c);
        if (obj->kind == ExprKind::Var && (obj->var->prvalue || obj->var->is_temp))
            return as_xvalue(var_ref(obj->var, c->loc));
    }
    if (cxx() && (c->is_lvalue() || cls) && !c->bit_width && c->ty->kind != TypeKind::Array && c->ty->kind != TypeKind::Func) {
        bool xv = c->xvalue || comma_last(c)->xvalue;
        Var* t = new_temp(ptr(c->ty), c->loc);
        Expr* set = assign(var_ref(t, c->loc), addr_of(c));
        c = comma(set, deref(var_ref(t, c->loc), c->loc));
        Expr* a = deref(var_ref(t, c->loc), c->loc);
        return xv ? as_xvalue(a) : a;
    }
    Expr* cv = rvalue(c);
    Var* t = new_temp(cv->ty, c->loc);
    c = comma(assign(var_ref(t, c->loc), cv), var_ref(t, c->loc));
    return var_ref(t, c->loc);
}

bool Parser::reachable_local(const Var* v) const { return fn_ && contains(fn_->locals, v); }

Expr* Parser::finish_cond(Expr* c, Expr* a, Expr* b, const CondSyntax& syntax) {
    auto [q0, a1, b_end, t0, t1, assign_after] = syntax;
    auto folded_const_beside_lvalue = [&](const Expr* x, Expr* y) {
        return folded_var(x) && !y->xvalue
            && (designates_lvalue(y) || (folded_var(y) && !y->var->nttp && !x->var->nttp && !in_runtime()))
            && same_type(Types::unqual(x->ty), Types::unqual(y->ty));
    };
    if (cxx() && fn_ && folded_const_beside_lvalue(a, b)) {
        if (folded_var(b)) b = use_var(b->var, b->loc);
        a = use_var(a->var, a->loc);
    } else if (cxx() && fn_ && folded_const_beside_lvalue(b, a)) b = use_var(b->var, b->loc);
    auto ref_conv = [&](Expr*& x, Expr*& y) {
        bool folded = fn_ && y->kind == ExprKind::Int && y->var && !y->var->nttp && y->var->ty->kind != TypeKind::Ref;
#if FTLC_CUDA
        const bool expiring = y->xvalue || comma_last(y)->xvalue;
        if (!x->ty->is_class() || (!folded && !expiring && !lvalue_like(y)) || y->bit_width
#else
        if (!x->ty->is_class() || (!folded && !lvalue_like(y)) || y->xvalue || comma_last(y)->xvalue || y->bit_width
#endif
            || y->ty->kind == TypeKind::Array || y->ty->kind == TypeKind::Func || y->ty->kind == TypeKind::Void
            || (y->ty->is_class() && (x->ty->sd == y->ty->sd || is_base_of(x->ty, y->ty, nullptr) || is_base_of(y->ty, x->ty, nullptr))))
            return;
        u8 ycv = (obj_const(y) ? Type::cv_const : 0) | (obj_vol(y) ? Type::cv_volatile : 0);
        Func* m = operand_conversion(x, [&](Type* r) {
#if FTLC_CUDA
            return r->kind == TypeKind::Ref && r->rref == expiring
                && same_type(Types::unqual(r->base), Types::unqual(y->ty))
#else
            return r->kind == TypeKind::Ref && !r->rref && same_type(Types::unqual(r->base), Types::unqual(y->ty))
#endif
                && !((r->pcv | r->base->cv) & ~ycv & (Type::cv_const | Type::cv_volatile));
        });
        if (!m) return;
        x = conversion_call(m, x, x->loc);
        if (folded) y = use_var(y->var, y->loc);
    };
    if (cxx() && (a->ty->is_class() || b->ty->is_class()) && !same_type(a->ty, b->ty)) {
        ref_conv(a, b);
        if (b->ty->is_class() && !same_type(a->ty, b->ty)) ref_conv(b, a);
    }
    if (cxx() && is_cxx_gvec(c->ty)) {
        bool va = is_cxx_gvec(a->ty), vb = is_cxx_gvec(b->ty);
        return lib_call(va && vb ? "__ftl_gvsel" : va ? "__ftl_gvsel_vs" : vb ? "__ftl_gvsel_sv" : "__ftl_gvsel_ss",
                        {c, a, b}, c->loc);
    }
    if (decltype_depth_ && cxx()) [[unlikely]]
        cond_decltype(a, b);
    if (cxx() && (a->ty->kind == TypeKind::Void) != (b->ty->kind == TypeKind::Void) && (!in_runtime() || soft_depth)) {
        usize k = a->ty->kind == TypeKind::Void ? q0 + 1 : a1 + 1;
        while (toks_[k].kind == Tok::LParen) ++k;
        if (!(toks_[k].kind == Tok::Ident && toks_[k].sym == S_throw))
            fatal(c->loc, "an operand of the conditional operator is of type 'void', the other is neither a "
                          "throw-expression nor of type 'void'");
    }
    if (w_dup_br_) [[unlikely]]
        if (toks_[a1].kind == Tok::Colon && a1 > q0 + 1 && c->kind != ExprKind::Int)
            warn_dup_branches(q0 + 1, a1, a1 + 1, b_end, true);
    if (cxx() && (is_cplx(a->ty) || is_cplx(b->ty)) && a->ty != b->ty && (is_cplx(a->ty) || a->ty->is_arith())
        && (is_cplx(b->ty) || b->ty->is_arith())) {
        Type* ct = cplx_common(a->ty, b->ty);
        a = to_cplx(a, ct), b = to_cplx(b, ct);
    }
    Expr* e = mk(ExprKind::Cond, nullptr, c->loc);
    e->a = arm_flags(condition(c), t0, t1, t1, temps_.size());
    if (cxx() && lvalue_like(a) && lvalue_like(b) && same_type(a->ty, b->ty) && !comma_last(a)->bit_width
        && !comma_last(b)->bit_width && assign_after) {
        e->b = addr_of(a);
        e->c = addr_of(b);
        e->ty = e->b->ty;
        return un(ExprKind::Deref, a->ty, e);
    }
    auto assigned = [&] {
        usize k = b_end;
        for (; toks_[k].kind == Tok::RParen; ++k) {
            usize o = opener(k);
            if (o == 0 || o >= b_end) return false;
            Tok p = toks_[o - 1].kind;
            if (p == Tok::PlusPlus || p == Tok::MinusMinus) return true;
            if (p == Tok::Ident || p == Tok::RParen || p == Tok::RBrack || p == Tok::Gt || p == Tok::Shr) return false;
        }
        return k > b_end && is_assign_or_incdec(toks_[k].kind);
    };
    if (cxx() && a->ty->is_scalar() && lvalue_like(a) && lvalue_like(b) && same_type(a->ty, b->ty)
        && (comma_last(a)->bit_width || comma_last(b)->bit_width) && assigned()) {
        e->b = a, e->c = b, e->ty = a->ty;
        return e;
    }
    if (cxx() && both_xvalues(a, b) && same_type(a->ty, b->ty) && a->ty->kind != TypeKind::Array
        && a->ty->kind != TypeKind::Void && !comma_last(a)->bit_width && !comma_last(b)->bit_width) {
        e->ty = ptr(a->ty);
        e->b = addr_of(a);
        e->c = addr_of(b);
        return as_xvalue(un(ExprKind::Deref, a->ty, e));
    }
    if (cxx() && lvalue_behind_comma(a) && lvalue_behind_comma(b) && a->ty->is_struct() && b->ty->is_struct()
        && (a->xvalue || comma_last(a)->xvalue) == (b->xvalue || comma_last(b)->xvalue)
        && a->ty->sd != b->ty->sd && (base_or_lib_base(a->ty, b->ty) || base_or_lib_base(b->ty, a->ty))) {
        bool xv = both_xvalues(a, b);
        Type* bt = base_or_lib_base(a->ty, b->ty) ? a->ty : b->ty;
        bool b_is_a = bt == a->ty, bc = obj_const(b_is_a ? a : b), dc = obj_const(b_is_a ? b : a);
        if (!check_base_access(bt, b_is_a ? b->ty : a->ty, c->loc)) return int_lit(0, int_type, c->loc);
        if (dc && !bc && soft_depth > 0)
            cond_types_differ(c, a, b);
        if (bc) bt = qual(bt, Type::cv_const);
        e->b = upcast(addr_of(a), bt, true);
        e->c = upcast(addr_of(b), bt, true);
        e->ty = ptr(bt);
        return xv ? as_xvalue(un(ExprKind::Deref, bt, e)) : un(ExprKind::Deref, bt, e);
    }
    if (cxx() && lvalue_behind_comma(a) && lvalue_behind_comma(b) && same_type(a->ty, b->ty)
        && (a->xvalue || comma_last(a)->xvalue) == (b->xvalue || comma_last(b)->xvalue)
        && (a->ty->kind == TypeKind::Struct
            || (ref_return_ctx_ && !comma_last(a)->bit_width && !comma_last(b)->bit_width))) {
        Type* rt = !(a->ty->cv & Type::cv_const) && (obj_const(a) || obj_const(b))
            ? qual(a->ty, Type::cv_const) : a->ty;
        e->ty = ptr(rt);
        bool xv = both_xvalues(a, b);
        e->b = addr_of(a);
        e->c = addr_of(b);
        return xv ? as_xvalue(un(ExprKind::Deref, rt, e)) : un(ExprKind::Deref, rt, e);
    }
    auto array_lvalue = [](const Expr* x) { return x->kind == ExprKind::Str || lvalue_behind_comma(x); };
    auto same_elems = [](const Type* x, const Type* y) {
        return x->count == y->count && same_type(Types::unqual(x->base), Types::unqual(y->base));
    };
    if (cxx() && a->ty->kind == TypeKind::Array && b->ty->kind == TypeKind::Array && same_elems(a->ty, b->ty)
        && array_lvalue(a) && array_lvalue(b)) {
        Type* rt = a->ty;
        if (!(a->ty->base->cv & Type::cv_const) && (obj_const(a) || obj_const(b)))
            rt = array(Types::qual(a->ty->base, a->ty->base->cv | Type::cv_const), a->ty->count);
        e->ty = ptr(rt);
        e->b = addr_of(a);
        e->c = addr_of(b);
        return un(ExprKind::Deref, rt, e);
    }
    auto fn_lvalue = [](const Expr* x) {
        x = comma_last(x);
        return x->ty->kind == TypeKind::Func && (x->kind == ExprKind::FuncRef || x->kind == ExprKind::Deref);
    };
    auto visible_fn_type = [&](const Expr* x) { return x->kind == ExprKind::FuncRef ? visible_func_type(x->fn) : x->ty; };
    if (cxx() && fn_lvalue(a) && fn_lvalue(b) && same_type(visible_fn_type(comma_last(a)), visible_fn_type(comma_last(b)))) {
        Type* ft = visible_fn_type(comma_last(a));
        e->b = decay(a);
        e->c = decay(b);
        e->ty = e->b->ty;
        return un(ExprKind::Deref, ft, e);
    }
    auto arms_into = [&](Var* tv, Expr* xb, Expr* xc) {
        e->b = comma(xb, int_lit(0, int_type));
        e->c = comma(xc, int_lit(0, int_type));
        e->ty = int_type;
        return comma(e, var_ref(tv, c->loc));
    };
    auto owned_result = [&](Type* rt) {
        Var* t = owned_temp(rt, c->loc);
        return arms_into(t, assign(var_ref(t, c->loc), a), assign(var_ref(t, c->loc), b));
    };
    if (cxx() && a->ty->is_vector() && same_type(a->ty, b->ty)) return owned_result(a->ty);
    if (Type* vt = a->ty->is_vector() ? a->ty : b->ty->is_vector() ? b->ty : nullptr;
        cxx() && vt && !same_type(a->ty, b->ty) && probe_convertible((vt == a->ty ? b : a)->ty, Types::unqual(vt))) {
        Expr* r = owned_result(Types::unqual(vt));
        if (vt->cv) (r = arena().make<Expr>(*r))->ty = vt;
        return r;
    }
    if (cxx() && (a->ty->kind == TypeKind::Void) != (b->ty->kind == TypeKind::Void)) {
        Expr*& x = a->ty->kind == TypeKind::Void ? b : a;
        Expr*& t = a->ty->kind == TypeKind::Void ? a : b;
        TypeKind k = x->ty->kind;
        const Expr* xl = comma_last(x);
        bool prv = (xl->kind == ExprKind::Var && (xl->var->prvalue || xl->var->is_temp)) || !lvalue_like(xl);
        if (k == TypeKind::Struct && prv && !x->xvalue && !xl->xvalue) {
            Type* xt = x->ty;
            Var* tv = prvalue_temp(xt, c->loc);
            Expr* init = elide_into(var_ref(tv, c->loc), x);
            if (!init) {
                Vec<Expr*> xa{x};
                init = construct(xt, var_ref(tv, c->loc), xa, c->loc);
            }
            if (init) {
                x = init;
                temp_dtor(tv);
                return arms_into(tv, a, b);
            }
        }
        if (k == TypeKind::Struct || (x->ty->is_scalar() && x->is_lvalue() && !xl->bit_width)) {
            Type* xt = x->ty;
            bool xv = x->xvalue || xl->xvalue;
            x = addr_of(k == TypeKind::Struct ? materialize(x) : x);
            t = comma(t, cast(int_lit(0, int_type), x->ty));
            e->b = a;
            e->c = b;
            e->ty = x->ty;
            return xv ? as_xvalue(un(ExprKind::Deref, xt, e)) : un(ExprKind::Deref, xt, e);
        }
    }
    auto string_result = [&] { return owned_result(string_type); };
    bool any_string = (a->ty->is_string() || b->ty->is_string())
        && probe_convertible((a->ty->is_string() ? b : a)->ty, string_type);
    if (any_string && !a->ty->is_class() && !b->ty->is_class()) return string_result();
    if (cxx() && a->ty->is_class() && same_type(a->ty, b->ty)
        && (full_dtor(a->ty) || !trivial_temp_type(a->ty) || deleted_ctor_classes_.contains(a->ty->sd))) {
        Type* ct = a->ty;
        Var* tv = prvalue_temp(ct, c->loc);
        auto into = [&](Expr* x) -> Expr* {
            if (Expr* m = elide_into(var_ref(tv, c->loc), x)) return m;
            Vec<Expr*> xa{x};
            return construct(ct, var_ref(tv, c->loc), xa, c->loc);
        };
        Expr* cb = into(a);
        Expr* cc = cb ? into(b) : nullptr;
        if (cb && cc) {
            temp_dtor(tv);
            return arms_into(tv, cb, cc);
        }
    }
    if (cxx() && (a->ty->is_class() || b->ty->is_class()) && !same_type(a->ty, b->ty) &&
        a->ty->kind != TypeKind::Void && b->ty->kind != TypeKind::Void) {
        auto scalar_conv = [&](Expr*& x, Expr* y) {
            Type *to = y->ty, *cls = x->ty;
            bool to_ptr = to->kind == TypeKind::Ptr;
            if (!x->ty->is_class() || !(to->is_arith() || is_sf(to) || to_ptr) || is_i128(x->ty) || is_sf(x->ty))
                return false;
            instantiate_conversion(x->ty, to);
            Func* m = operand_conversion(x, [&](Type* r) { return same_type(Types::unqual(unref(r)), Types::unqual(to)); });
            bool exact = m;
            if (!m && !to_ptr && !(Types::unqual(to)->is_enum && arm_converts_to_class(y, cls)))
                m = operand_conversion(x, [&](Type* r) { return unref(r)->is_arith() || is_sf(unref(r)); });
            if (!m) return false;
            if (!exact && m->inst_of && arm_converts_to_class(y, cls)) return false;
            if (!exact && m->inst_of && (soft_depth > 0 || !in_runtime())) {
                int n = 0;
                for (Type* t : {Types::int_type, Types::uint_type, Types::long_type, Types::ulong_type, Types::llong_type,
                                Types::ullong_type, Types::float_type, Types::double_type, Types::ldouble_type}) {
                    instantiate_conversion(x->ty, t);
                    n += operand_conversion(x, [&](Type* r) { return same_type(Types::unqual(unref(r)), t); }) != nullptr;
                }
                if (n > 1)
                    cond_types_differ(c, a, b);
            }
            if ((soft_depth > 0 || !in_runtime()) && arm_converts_to_class(y, cls))
                fatal(c->loc, "operands to '?:' convert to each other's types '{}' and '{}'",
                      Types::display(a->ty), Types::display(b->ty));
            x = conversion_call(m, x, x->loc);
            if ((to->is_arith() || is_sf(to)) && !arm_converts_to_class(y, cls)) x = cast(x, Types::unqual(to));
            return true;
        };
        if (!scalar_conv(a, b)) scalar_conv(b, a);
        auto closure_fp = [&](Expr* x) -> Expr* {
            if (!is_captureless(x->ty) || generic_lambdas_.contains(x->ty->sd)) return nullptr;
            for (Func* m : x->ty->sd->methods)
                if (m->method == S_operator_call && m->ty->base != auto_ret_ && m->ty->base != decltype_auto_ret_)
                    return comma(cast(x, void_type), closure_to_fn_ptr(x->ty, visible_func_type(m), x->loc));
            return nullptr;
        };
        Expr* fa = a->ty->is_class() ? closure_fp(a) : nullptr;
        Expr* fb = b->ty->is_class() ? closure_fp(b) : nullptr;
        if (fa && (fb || b->ty->is_ptr()) && same_type(fa->ty, fb ? fb->ty : b->ty)) a = fa;
        if (fb && (a->ty->is_ptr()) && same_type(fb->ty, a->ty)) b = fb;
    }
    if (cxx() && (a->ty->is_class() || b->ty->is_class()) && !same_type(a->ty, b->ty)
        && a->ty->kind != TypeKind::Void && b->ty->kind != TypeKind::Void) {
        if (a->ty->is_class() && b->ty->is_class())
            instantiate_conversion(a->ty, b->ty), instantiate_conversion(b->ty, a->ty);
        if ((soft_depth > 0 || !in_runtime()) && a->ty->is_class() && b->ty->is_class() && arm_converts_to_class(a, b->ty)
            && arm_converts_to_class(b, a->ty))
            fatal(c->loc, "operands to '?:' convert to each other's types '{}' and '{}'", Types::display(a->ty),
                  Types::display(b->ty));
        for (Type* ct : {a->ty, b->ty}) {
            if (!ct->is_class() || !arm_converts_to_class(ct == a->ty ? b : a, ct)) continue;
            Var* tv = prvalue_temp(ct, c->loc);
            Vec<Expr*> aa{a}, ba{b};
            Expr* ca = a->ty->sd == ct->sd ? elide_into(var_ref(tv, c->loc), a) : nullptr;
            Expr* cb = b->ty->sd == ct->sd ? elide_into(var_ref(tv, c->loc), b) : nullptr;
            if (!ca) ca = construct(ct, var_ref(tv, c->loc), aa, c->loc);
            if (ca && !cb) cb = construct(ct, var_ref(tv, c->loc), ba, c->loc);
            if (!ca || !cb) continue;
            temp_dtor(tv);
            return arms_into(tv, ca, cb);
        }
    }
    if (Expr *xa, *xb; cxx() && a->ty->is_class() && b->ty->is_class() && !same_type(a->ty, b->ty)
        && (xa = builtin_operand(a, false, c->loc)) != a && (xb = builtin_operand(b, false, c->loc)) != b)
        a = cast(xa, promote(Types::unqual(xa->ty))), b = cast(xb, promote(Types::unqual(xb->ty)));
    else if (cxx() && a->ty->is_class() && b->ty->is_class() && !same_type(a->ty, b->ty) && !any_string) {
        auto to_ptr = [&](Expr* x) -> Expr* {
            Vec<Func*> fs, hiders;
            Func* one = nullptr;
            if (x->ty->is_struct() && x->ty->sd) conversion_functions(x->ty, fs, hiders);
            for (Func* f : fs)
                if (!f->is_explicit && Types::unqual(unref(f->ty->base))->is_ptr()) {
                    if (one) return nullptr;
                    one = f;
                }
            return one ? conversion_call(one, x, x->loc) : nullptr;
        };
        if (Expr *pa = to_ptr(a), *pb = pa ? to_ptr(b) : nullptr; pb) {
            Type *ta = Types::unqual(pa->ty), *tb = Types::unqual(pb->ty);
            if (same_type(ta, tb) || qual_combined_ptr(ta, tb) || composite_ptr(ta, tb)) a = pa, b = pb;
        }
    }
    if (any_string) return string_result();
    a = rvalue(a);
    b = rvalue(b);
    if (cxx() && (a->ty->kind == TypeKind::Void) != (b->ty->kind == TypeKind::Void)) {
        bool av = a->ty->kind == TypeKind::Void;
        Type* t = av ? b->ty : a->ty;
        if (t->is_scalar()) {
            e->ty = t;
            e->b = av ? comma(a, cast(int_lit(0, int_type), t)) : a;
            e->c = av ? b : comma(b, cast(int_lit(0, int_type), t));
            return e;
        }
    }
    if (!cxx() && (a->ty->kind == TypeKind::Void) != (b->ty->kind == TypeKind::Void)) {
        e->ty = void_type;
        e->b = a;
        e->c = b;
        return e;
    }
    Type* t;
    auto bigint_or_arith = [&](Type* x) { return is_i128(x) || x->is_arith(); };
    Type* cmp = cxx() && a->ty->mem_of && b->ty->mem_of && !same_type(a->ty, b->ty) && a->ty->kind == b->ty->kind
        ? composite_member_ptr(a->ty, b->ty) : nullptr;
    if (cxx() && (soft_depth > 0 || (a->ty->mem_of && b->ty->mem_of && !in_runtime() && !in_template_code())) && !cmp
        && (a->ty->mem_of || b->ty->mem_of) && !same_type(a->ty, b->ty)
        && !null_ptr_const(a) && !null_ptr_const(b) && Types::unqual(a->ty) != nullptr_type
        && Types::unqual(b->ty) != nullptr_type)
        cond_types_differ(c, a, b);
    if (sf_unordered(a->ty, b->ty))
        fatal(c->loc, "operands to '?:' have different types '{}' and '{}'", shown_type(a->ty), shown_type(b->ty));
    auto number = [&](Type* x) { return x->is_arith() || is_rt_scalar(x); };
    if (cmp)
        t = cmp;
    else if ((is_cplx(a->ty) || is_cplx(b->ty)) && number(a->ty) && number(b->ty))
        t = cplx_common(a->ty, b->ty);
    else if ((is_sf(a->ty) || is_sf(b->ty)) && number(a->ty) && number(b->ty))
        t = arith_conv(a->ty, b->ty);
    else if ((is_i128(a->ty) || is_i128(b->ty)) && bigint_or_arith(a->ty) && bigint_or_arith(b->ty)) {
        if (a->ty->is_float() || b->ty->is_float()) t = a->ty->is_float() ? a->ty : b->ty;
        else t = Types::unqual(bitint_common(promote(Types::unqual(a->ty)), promote(Types::unqual(b->ty))));
    } else if (a->ty->is_arith() && b->ty->is_arith() && Types::unqual(a->ty) != Types::unqual(b->ty)
               && (scoped_enum_operand(a) || scoped_enum_operand(b))) {
        fatal(c->loc, "operands to '?:' have different types '{}' and '{}'", shown_type(a->ty), shown_type(b->ty));
    } else if (int ka = cxx() ? ordering_kind(a->ty) : -1, kb = ka >= 0 ? ordering_kind(b->ty) : -1; kb >= 0 && ka != kb)
        t = ka > kb ? a->ty : b->ty;
    else if (a->ty->is_arith() && b->ty->is_arith())
        t = cxx() && same_type(a->ty, b->ty) ? a->ty : arith_conv(operand_type(a), operand_type(b));
    else if (cxx() && (a->ty->mem_of || b->ty->mem_of) && Types::unqual((a->ty->mem_of ? b : a)->ty) == nullptr_type)
        t = a->ty->mem_of ? a->ty : b->ty;
    else if (cxx() && Types::unqual(b->ty) == nullptr_type && a->ty->is_ptr())
        t = a->ty;
    else if (cxx() && ((a->kind == ExprKind::Int && a->ival == 0) || Types::unqual(a->ty) == nullptr_type) && b->ty->is_ptr())
        t = b->ty;
    else if (!cxx() && a->ty->is_ptr() && b->ty->is_ptr()) {
        auto is_void = [](const Type* p) { return p->base && p->base->kind == TypeKind::Void; };
        auto null_const = [&](const Expr* x) {
            return x->kind == ExprKind::Int && x->ival == 0 && is_void(x->ty) && !x->ty->const_pointee && !x->ty->base->vol;
        };
        t = null_const(a) ? b->ty : null_const(b) ? a->ty : is_void(b->ty) ? b->ty : a->ty;
        auto vaguer = [](const Type* x, const Type* y) {
            return x->kind == y->kind
                && ((x->kind == TypeKind::Func && x->noproto && !y->noproto)
                    || (x->kind == TypeKind::Array && (x->count < 0 || x->vla()) && y->count >= 0 && !y->vla()));
        };
        if (t == a->ty && !null_const(b) && vaguer(a->ty->base, b->ty->base)) t = b->ty;
        if (!null_const(a) && !null_const(b) && (a->ty->const_pointee || b->ty->const_pointee) && !t->const_pointee) t = const_ptr(t->base);
        if ((a->ty->base->vol || b->ty->base->vol) && !t->base->vol)
            t = t->const_pointee ? const_ptr(qualified_type(t->base, false)) : ptr(qualified_type(t->base, false));
    } else if (Type *fa = fn_ptr_type(a), *fb = fn_ptr_type(b); cxx() && fa && fb && !same_type(fa, fb)
               && (same_or_drops_nx(fa, fb) || same_or_drops_nx(fb, fa)))
        t = same_or_drops_nx(fa, fb) ? fb : fa;
    else if (Type* qp = cxx() && a->ty->is_ptr() && b->ty->is_ptr() && !same_type(a->ty, b->ty) ? qual_combined_ptr(a->ty, b->ty) : nullptr)
        t = qp;
    else if (Type* cp = cxx() && !null_ptr_const(a) && !null_ptr_const(b) ? composite_ptr(a->ty, b->ty) : nullptr)
        t = cp;
    else if (cxx() && soft_depth > 0 && cond_no_common(a, b))
        cond_types_differ(c, a, b);
    else if (a->ty->is_ptr())
        t = a->ty;
    else if (b->ty->is_ptr())
        t = b->ty;
    else
        t = a->ty;
    if (cxx() && t->is_ptr() && !t->mem_of && !t->nullp && !(t->pcv & Type::cv_const)
        && (string_lit_behind(a, !in_runtime()) || string_lit_behind(b, !in_runtime())))
        t = ptr(qual(t->base, t->pcv | Type::cv_const));
    if (cxx() && t->is_class() && !(t->cv & Type::cv_const) && same_type(Types::unqual(a->ty), Types::unqual(b->ty))
        && (obj_const(a) || obj_const(b)))
        t = qual(t, Type::cv_const);
    if (cxx() && !t->is_class()) t = Types::unqual(t);
    if (cxx() && sfinae_ && t->is_class() && a->is_lvalue() != b->is_lvalue()) {
        Expr* gl = a->is_lvalue() ? a : b;
        if (!gl->xvalue && !probe_convertible(Types::ref(gl->ty), Types::unqual(t)) && sfinae_fails()) return int_lit(0, int_type, c->loc);
    }
    if (ConstVal k; fold_wide() && (is_i128(t) || is_sf(t) || is_cplx(t))
        && (k = const_value(condition(c), ConstVal::Ice)).kind == ConstVal::Int)
        return cast(k.i ? a : b, t);
    if (decltype_depth_ && is_i128(t) && !(same_type(a->ty, b->ty) && lvalue_like(a) && lvalue_like(b)))
        decltype_types_[e] = t;
    e->ty = t;
    e->b = t->kind == TypeKind::Void ? a : cast(a, t);
    e->c = t->kind == TypeKind::Void ? b : cast(b, t);
    return e;
}

bool Parser::cond_no_common(const Expr* a, const Expr* b) {
    auto nullish = [&](const Expr* x) { return null_ptr_const(x) || x->ty->nullp || Types::unqual(x->ty) == nullptr_type; };
    if (!(a->ty->is_ptr() || b->ty->is_ptr()) || same_type(a->ty, b->ty) || nullish(a) || nullish(b)) return false;
    if (!a->ty->is_ptr() || !b->ty->is_ptr()) return a->ty->is_arith() || b->ty->is_arith();
    Type* x = a->ty;
    Type* y = b->ty;
    int levels = 0;
    for (; x->is_ptr() && y->is_ptr() && !x->mem_of && !y->mem_of; ++levels) x = Types::unqual(x->base), y = Types::unqual(y->base);
    if ((x->kind == TypeKind::Void || y->kind == TypeKind::Void) && levels == 1) return false;
    if (x->is_class() && y->is_class())
        return x->sd != y->sd && (levels > 1 || (!is_base_of(x, y, nullptr) && !is_base_of(y, x, nullptr)));
    return !same_type(x, y);
}

bool Parser::null_ptr_const(const Expr* e) {
    while (e->kind == ExprKind::Cast) e = e->a;
    return e->kind == ExprKind::Int && e->ival == 0;
}

Type* Parser::composite_ptr(Type* a, Type* b) {
    if (!a->is_ptr() || !b->is_ptr() || a->mem_of || b->mem_of || a->nullp || b->nullp) return nullptr;
    Type* ua = unqual(a->base);
    Type* ub = unqual(b->base);
    if (ua->kind == TypeKind::Func || ub->kind == TypeKind::Func) return nullptr;
    u8 cv = a->pcv | b->pcv;
    Type* base = nullptr;
    if (same_type(ua, ub)) {
        if (a->pcv == b->pcv) return nullptr;
        base = ua;
    } else if (ua->kind == TypeKind::Void || ub->kind == TypeKind::Void)
        base = void_type;
    else if (ua->is_class() && ub->is_class())
        base = is_base_of(ua, ub, nullptr) ? ua : is_base_of(ub, ua, nullptr) ? ub : nullptr;
    return base ? ptr(cv ? qual(base, cv) : base) : nullptr;
}

Type* Parser::composite_member_ptr(Type* a, Type* b) {
    if (a->mem_of->sd != b->mem_of->sd) {
        if (is_base_of(a->mem_of, b->mem_of, nullptr)) swap(a, b);
        else if (!is_base_of(b->mem_of, a->mem_of, nullptr)) return nullptr;
        u32 vo = 0;
        if (vbase_path(b->mem_of, a->mem_of, &vo) || base_subobjects(b->mem_of, a->mem_of) != 1) return nullptr;
    }
    if (a->kind == TypeKind::Ptr) {
        if (a->mem_of->sd == b->mem_of->sd) return same_or_drops_nx(a, b) ? b : same_or_drops_nx(b, a) ? a : nullptr;
        Type *fa = a->base, *fb = b->base;
        bool same = a->pcv == b->pcv && a->mref == b->mref && fa->params.size() == fb->params.size()
            && fa->variadic == fb->variadic && fa->nx == fb->nx && same_type(fa->base, fb->base);
        for (usize i = 1; same && i < fa->params.size(); ++i) same = same_type(fa->params[i], fb->params[i]);
        return same ? a : nullptr;
    }
    if (!same_type(Types::unqual(a->base), Types::unqual(b->base))) return nullptr;
    u8 cv = a->base->cv | b->base->cv;
    return cv == a->base->cv ? a : cv == b->base->cv && a->mem_of->sd == b->mem_of->sd ? b : member_ptr_type(a->mem_of, qual(a->base, cv));
}

Type* Parser::fn_ptr_type(const Expr* x) {
    if (x->kind == ExprKind::FuncRef) return ptr(visible_func_type(x->fn));
    if (x->ty->kind == TypeKind::Func) return ptr(x->ty);
    return x->ty->kind == TypeKind::Ptr && !x->ty->mem_of && x->ty->base->kind == TypeKind::Func ? x->ty : nullptr;
}

int Parser::precedence(Tok k, ExprKind& op) { return binary_precedence(k, op); }

bool Parser::bad_three_way(Expr* l, Expr* r, SrcLoc loc) {
    if ((in_runtime() && soft_depth == 0) || (in_template_code() && !(soft_depth > 0 && !in_pattern_))) return false;
    Type* a = Types::unqual(unref(l->ty));
    Type* b = Types::unqual(unref(r->ty));
    auto user_class = [&](Type* t) {
        auto program_only = [](auto& self, Type* c) -> bool {
            return c->is_struct() && c->sd && c->sd->user_class
                && std::ranges::all_of(c->sd->bases, [&](const BaseSpec& b) { return self(self, b.ty); });
        };
        return program_only(program_only, t) && !has_conversions(t) && !lib_base_type(t);
    };
    auto ptr_int = [](Type* p, Type* i) { return p->is_ptr() && !p->mem_of && i->is_integer(); };
    const char* why = nullptr;
    auto fn_ptr = [](Type* p) { return p->is_ptr() && !p->mem_of && p->base->kind == TypeKind::Func; };
    if (a->is_arith() && b->is_arith() && (a->kind == TypeKind::Bool) != (b->kind == TypeKind::Bool)) why = "invalid";
    else if (fn_ptr(a) || fn_ptr(b) || a->mem_of || b->mem_of || a == nullptr_type || b == nullptr_type || l->ty->kind == TypeKind::Func
             || r->ty->kind == TypeKind::Func)
        why = "invalid";
    else if (ptr_int(a, b) || ptr_int(b, a))
        why = (ptr_int(a, b) ? r : l)->kind == ExprKind::Int && (ptr_int(a, b) ? r : l)->ival == 0 ? "zero" : "pointer";
    else if ((a->is_enum || b->is_enum) && !same_type(a, b)
             && ((a->is_enum && b->is_enum) || scoped_enum(a) || scoped_enum(b)))
        why = "invalid";
    else if ((user_class(a) && user_class(b)) || declares_operator(a, "operator<=>") || declares_operator(b, "operator<=>")) why = "class";
    else if (a->is_integer() && b->is_integer() && !a->is_enum && !b->is_enum) {
        Type* ct = arith_conv(a, b);
        auto narrows = [&](Type* t, Expr* e) {
            return !t->is_unsigned() && !(e->kind == ExprKind::Int && e->ival >= 0);
        };
        if (ct->is_unsigned() && (narrows(a, l) || narrows(b, r)) && (sfinae_ || soft_depth > 0)) why = "narrowing";
    }
    if (!why) return false;
    if (sfinae_fails()) return true;
    if (*why == 'z')
        fatal(loc, "ordered comparison of pointer with integer zero ('{}' and '{}')", shown_type(a), shown_type(b));
    if (*why == 'p') fatal(loc, "comparison between pointer and integer ('{}' and '{}')", shown_type(a), shown_type(b));
    if (*why == 'n')
        fatal(loc, "narrowing conversion in 'operator<=>' of '{}' and '{}' (a signed operand to unsigned)", shown_type(a),
              shown_type(b));
    fatal(loc, "invalid operands '{}' and '{}' to binary 'operator<=>'",
          shown_type(a), shown_type(b));
}

bool Parser::declares_operator(Type* t, StringView op) {
    t = Types::unqual(unref(t));
    if (!t->is_struct() || !t->sd) return false;
    u32 sym = interner().intern(op);
    Vec<Func*> ms;
    collect_methods(t, sym, ms);
    if (!ms.empty() || !member_templates_named(t->sd, sym).empty()) return true;
    if (t->sd->lazy_members)
        for (const auto& d : t->sd->lazy_members->decls)
            if (d.name == sym) return true;
    for (const auto& [sd, n] : unsat_ops_)
        if (n == sym && sd == t->sd) return true;
    if (sym >= table_.size()) return false;
    for (const Entry& x : table_[sym])
        if (x.kind == EntryKind::Func) {
            for (Func* f = static_cast<Func*>(x.p); f; f = f->next_overload)
                if (f->hidden_in && f->hidden_in->is_struct() && f->hidden_in->sd == t->sd) return true;
        } else if (x.kind == EntryKind::Template && t->sd->tmpl) {
            for (TemplateDef* td = static_cast<TemplateDef*>(x.p); td; td = td->next)
                if (td->pattern && td->pattern->kind == TypeKind::Func)
                    for (Type* p : td->pattern->params)
                        if (Type* q = Types::unqual(unref(p)); q->kind == TypeKind::Dep && q->tmpl == t->sd->tmpl)
                            return true;
        }
    return false;
}

Expr* Parser::default_cmp_operand(Expr* e, u8 cmp, SrcLoc loc, Vec<Var*>& copies) {
    if (cmp_param_operands_) {
        --cmp_param_operands_;
        return materialize(e);
    }
    auto prvalue = [&] { return is_rvalue(e) && !e->xvalue && !comma_last(e)->xvalue; };
    if (!(e->ty->sd->default_cmp_by_value & cmp) || prvalue()) return materialize(e);
    Var* t = new_temp(e->ty, loc);
    Expr* c = copy_into(var_ref(t, loc), e, loc, true);
    if (elem_needs_dtor(e->ty)) copies.push_back(t);
    return comma(c, var_ref(t, loc));
}

Expr* Parser::default_cmp_end(Expr* res, ListRef<Var*> copies, SrcLoc loc) {
    if (copies.empty()) return res;
    Var* v = new_temp(res->ty, loc);
    Expr* seq = assign(var_ref(v, loc), res);
    for (usize i = copies.size(); i-- > 0;) seq = comma(seq, temp_destroy(copies[i]));
    return comma(seq, var_ref(v, loc));
}

Expr* Parser::three_way(Expr* l, Expr* r, SrcLoc loc, bool written) {
    Expr* res;
    static const u32 sym_cmp3 = interner().intern("operator<=>");
    auto first_operand_ok = [&](Expr* x) {
        if (Type* t = Types::unqual(unref(x->ty)); t->is_struct() && t->sd
            && (!methods_named(t->sd, sym_cmp3).empty() || !member_templates_named(t->sd, sym_cmp3).empty()))
            return true;
        return user_function_named(sym_cmp3);
    };
    auto reversed_best = [&] {
        auto user = [](Type* t) { t = Types::unqual(unref(t)); return t->is_struct() && t->sd && t->sd->user_class; };
        return cxx() && !in_runtime() && (user(l->ty) || user(r->ty)) && !same_type(Types::unqual(l->ty), Types::unqual(r->ty))
            && first_operand_ok(r) && first_operand_ok(l) && comparison_pick(ExprKind::Comma, l, r, loc, nullptr) == 2;
    };
    auto virtual_cmp = [&](Type* t) {
        return written && any_of(methods_named(t->sd, sym_cmp3), [](const Func* f) { return f->is_virtual; });
    };
    auto ptr_operand = [&](Expr* x) {
        auto obj_ptr = [](Type* t) { return unref(t)->is_ptr() && !unref(t)->mem_of; };
        Func* m = cxx() && x->ty->is_struct() ? operand_conversion(x, obj_ptr) : nullptr;
        return m ? conversion_call(m, x, loc) : x;
    };
    if (l->ty->is_struct() && same_type(l->ty, r->ty) && l->ty->sd->default_cmp == 2 && !virtual_cmp(l->ty)) {
        Type* cls = l->ty;
        check_default_cmp_access(cls, sym_cmp3, loc);
        Var* pl = new_temp(ptr(cls), loc);
        Vec<Var*> copies;
        Var* pr = new_temp(ptr(cls), loc);
        Expr* pre = comma(
            assign(var_ref(pl, loc), addr_of(default_cmp_operand(l, 2, loc, copies))),
            assign(var_ref(pr, loc), addr_of(default_cmp_operand(r, 2, loc, copies)))
        );
        Vec<Expr*> parts;
        int cat = 0;
        int decl_cat = cls->sd->default_cmp_cat;
        auto deleted = [&] { fatal(loc, "defaulted 'operator<=>' of '{}' is deleted", Types::display(cls)); };
        auto compare_subobject = [&](auto& self, u32 off, Type* t, const Field* bf = nullptr, const VBase* vb = nullptr) -> void {
            Type* flat = loop_compared_array(t);
            if (flat || (t->kind == TypeKind::Array && t->count > 8 && t->base->size && t->base->kind != TypeKind::Array)) {
                if (flat) t = flat;
                int k = 0;
                Func* h = three_way_array_helper(t->base, &k);
                auto first = [&](Var* p) {
                    return un(ExprKind::Cast, ptr(t->base), addr_of(member(deref(var_ref(p, loc), loc), off, t)));
                };
                if (k > cat) cat = k;
                parts.push_back(call(h, {first(pl), first(pr), int_lit(t->count, long_type)}, loc));
                return;
            }
            if (t->kind == TypeKind::Array && t->count > 0 && t->base->size) {
                for (i64 k = 0; k < t->count; ++k) self(self, off + u32(k) * t->base->size, t->base);
                return;
            }
            auto side = [&](Var* p) {
                Expr* o = deref(var_ref(p, loc), loc);
                return vb ? vbase_lvalue(o, *vb) : bf ? member(o, *bf) : member(o, off, t);
            };
            Expr* c = nullptr;
            if (t->is_class() && t->sd->default_cmp < 2
                && (decl_cat >= 0 || (t->sd->user_class && !has_conversions(t)))
                && !softly([&] { return user_operator("operator<=>", {side(pl), side(pr)}, loc) != nullptr; })) {
                if (decl_cat < 0) deleted();
                Expr* tail = decl_cat == 2 ? cond_of({int_type, cast(binary(ExprKind::Lt, side(pr), side(pl), loc), bool_type),
                                                      int_lit(1, int_type, loc), int_lit(2, int_type, loc)}, loc)
                                           : int_lit(1, int_type, loc);
                Expr* lt = cond_of({int_type, cast(binary(ExprKind::Lt, side(pl), side(pr), loc), bool_type),
                                    int_lit(-1, int_type, loc), tail}, loc);
                c = cast(cond_of({int_type, cast(binary(ExprKind::Eq, side(pl), side(pr), loc), bool_type),
                                  int_lit(0, int_type, loc), lt}, loc), ordering_type(decl_cat));
            }
            if (!c) c = three_way(side(pl), side(pr), loc, true);
            if (decl_cat >= 0 && c->ty->is_class()) c = cast(c, ordering_type(decl_cat));
            int k = ordering_kind(c->ty);
            if (k < 0 && decl_cat < 0 && t->is_class() && t->sd->user_class) deleted();
            if (k > cat) cat = k;
            parts.push_back(cast(c, int_type));
        };
        for (const BaseSpec& b : cls->sd->bases) {
            const VBase* vb = nullptr;
            for (const VBase& v : cls->sd->vbases)
                if (b.is_virtual && v.ty->sd == b.ty->sd) vb = &v;
            if (!(b.ty->sd->fields.empty() && b.ty->sd->bases.empty() && !declares_operator(b.ty, "operator<=>")))
                compare_subobject(compare_subobject, b.offset, b.ty, nullptr, vb);
        }
        for (const Field& f : cls->sd->fields)
            if (f.name) compare_subobject(compare_subobject, f.offset, f.ty, f.bit_width ? &f : nullptr);
        Expr* v = int_lit(0, int_type, loc);
        for (usize i = parts.size(); i-- > 0;) {
            Var* t = new_temp(int_type, loc);
            Expr* nonzero = bin(ExprKind::Ne, cmp_type(), comma(assign(var_ref(t, loc), parts[i]), var_ref(t, loc)),
                                int_lit(0, int_type));
            v = select(int_type, nonzero, var_ref(t, loc), v, loc);
        }
        if (decl_cat >= 0 && cat > decl_cat) deleted();
        return cast(comma(pre, default_cmp_end(v, copies, loc)), ordering_type(decl_cat >= 0 ? decl_cat : cat));
    }
    auto reversed = [&](Expr* u) {
        Var* t = new_temp(int_type, loc);
        Expr* c = cond_of({int_type, bin(ExprKind::Eq, cmp_type(), var_ref(t, loc), int_lit(2, int_type, loc)),
            int_lit(2, int_type, loc), un(ExprKind::Neg, int_type, var_ref(t, loc))}, loc);
        Expr* v = comma(assign(var_ref(t, loc), cast(u, int_type)), c);
        return ordering_kind(u->ty) >= 0 ? cast(v, u->ty) : v;
    };
    if (l->ty->is_enum || r->ty->is_enum) {
        if (Expr* u = user_operator("operator<=>", {l, r}, loc)) return ordering_kind(u->ty) >= 0 ? u : cast(u, int_type);
        if (Expr* u = cxx() && (scoped_enum(Types::unqual(l->ty)) || scoped_enum(Types::unqual(r->ty)))
                          ? user_operator("operator<=>", {r, l}, loc) : nullptr)
            return reversed(u);
    }
    if (written && cxx() && (l->ty->is_arith() && r->ty->is_arith()) && bad_three_way(l, r, loc))
        return int_lit(0, int_type, loc);
    if (ordering_kind(l->ty) >= 0 && ordering_kind(r->ty) < 0) return l;
    bool nums = is_number(l->ty) && is_number(r->ty);
    if (l->ty->is_arith() && r->ty->is_arith() && ordering_kind(r->ty) < 0) {
        Type* ct = arith_conv(rvalue(l)->ty, rvalue(r)->ty);
        Var* a = new_temp(ct, loc);
        Var* b = new_temp(ct, loc);
        Expr* pre = comma(
            assign(var_ref(a, loc), cast(rvalue(l), ct)), assign(var_ref(b, loc), cast(rvalue(r), ct))
        );
        Expr* gt = cast(bin(ExprKind::Gt, cmp_type(), var_ref(a, loc), var_ref(b, loc)), int_type);
        Expr* lt = cast(bin(ExprKind::Lt, cmp_type(), var_ref(a, loc), var_ref(b, loc)), int_type);
        Expr* v = bin(ExprKind::Sub, int_type, gt, lt);
        if (ct->is_float()) {
            Expr* ne = cast(bin(ExprKind::Ne, cmp_type(), var_ref(a, loc), var_ref(b, loc)), int_type);
            Expr* ne2 = bin(ExprKind::Mul, int_type, ne, int_lit(2, int_type, loc));
            Expr* lt3 = bin(ExprKind::Mul, int_type, lt, int_lit(3, int_type, loc));
            v = bin(ExprKind::Sub, int_type, bin(ExprKind::Sub, int_type, ne2, gt), lt3);
        }
        res = cast(comma(pre, v), ordering_type(ct->is_float() ? 2 : 0));
    } else if (Expr* sv = is_str_view(l->ty) || is_str_view(r->ty)
                   ? str_view_compare(ExprKind::Comma, l, r, loc)
                   : nullptr) {
        res = sv;
    } else if (Expr* u = !nums && (is_class_like(l->ty) || is_class_like(r->ty)) && !reversed_best()
                   ? user_operator("operator<=>", {l, r}, loc)
                   : nullptr) {
        res = ordering_kind(u->ty) >= 0 || written ? u : cast(u, int_type);
    } else if (Expr* u = ordering_kind(r->ty) >= 0                      ? r
                         : cxx() && !nums && (is_class_like(r->ty) || is_class_like(l->ty)) ? user_operator("operator<=>", {r, l}, loc)
                                                         : nullptr) {
        res = reversed(u);
    } else if (bool lb = cxx() && lib_base_type(l->ty); lb || (cxx() && lib_base_type(r->ty))) {
        res = three_way(lb ? lib_subobject(l) : l, lib_base_type(r->ty) ? lib_subobject(r) : r, loc, written);
    } else if ((l->ty->is_string() || r->ty->is_string()) && !l->ty->is_arith() && !r->ty->is_arith()
               && [&] {
                      Type* o = l->ty->is_string() ? r->ty : l->ty;
                      return !o->is_struct() || o->is_string() || lib_base_type(o);
                  }()) {
        if (Expr* sv = str_view_compare(ExprKind::Comma, l, r, loc)) {
            res = sv;
        } else {
            bool sw = !l->ty->is_string();
            Vec<Expr*> one{sw ? l : r};
            u32 nn = not_noexcept_;
            Expr* c = string_method(sw ? r : l, "compare", one, loc);
            not_noexcept_ = nn;
            if (sw) c = un(ExprKind::Neg, int_type, c);
            Var* t = new_temp(int_type, loc);
            Expr* gt = cast(bin(ExprKind::Gt, cmp_type(), var_ref(t, loc), int_lit(0, int_type)), int_type);
            Expr* lt = cast(bin(ExprKind::Lt, cmp_type(), var_ref(t, loc), int_lit(0, int_type)), int_type);
            res = cast(comma(assign(var_ref(t, loc), c), bin(ExprKind::Sub, int_type, gt, lt)), ordering_type(0));
        }
    } else if (Expr *cl = l, *cr = r; cxx() && converted_to_defaulted_cmp(cl, cr, loc, 2)) {
        res = three_way(cl, cr, loc, written);
    } else if (Expr *bl = builtin_operand(l, false, loc), *br = builtin_operand(r, false, loc); bl != l || br != r) {
        res = three_way(bl, br, loc, written);
    } else if (Expr *pl = ptr_operand(l), *pr = ptr_operand(r); (pl != l || pr != r) && pl->ty->is_ptr() && pr->ty->is_ptr()) {
        res = three_way(pl, pr, loc, written);
    } else if (written && cxx() && bad_three_way(l, r, loc)) {
        return int_lit(0, int_type, loc);
#if FTLC_CUDA
    } else if (Expr* c = sequence_three_way(l, r, loc)) {
        res = c;
#endif
    } else {
        Expr* pre = nullptr;
        l = bind_once(l, pre, loc);
        r = bind_once(r, pre, loc);
        res = cond_of({int_type, cast(binary(ExprKind::Lt, l, r, loc), bool_type), int_lit(-1, int_type, loc),
                       cast(binary(ExprKind::Lt, r, l, loc), int_type)}, loc);
        bool ld = is_sf(unref(l->ty)) || is_sf(unref(r->ty));
        if (r->ty->is_ptr() || (r->ty->kind == TypeKind::Array && l->ty->is_ptr())) res = cast(res, ordering_type(0));
        else if (ld || (cxx() && is_class_like(unref(l->ty)) && is_class_like(unref(r->ty)))) {
            int cat = ld ? 2 : synth_class_cat(unref(l->ty), loc, synth_depth_);
            if (cat == 2) {
                Var* g = new_temp(int_type, loc);
                Var* t = new_temp(int_type, loc);
                Expr* gt = assign(var_ref(g, loc), cast(binary(ExprKind::Lt, r, l, loc), int_type));
                Expr* gl = comma(gt, assign(var_ref(t, loc), cast(binary(ExprKind::Lt, l, r, loc), int_type)));
                Expr* d = bin(ExprKind::Sub, int_type, var_ref(g, loc), var_ref(t, loc));
                Expr* any = bin(ExprKind::LogOr, int_type, var_ref(g, loc), var_ref(t, loc));
                Expr* ne = bin(ExprKind::Mul, int_type, cast(binary(ExprKind::Ne, l, r, loc), int_type), int_lit(2, int_type, loc));
                res = comma(gl, select(int_type, any, d, ne, loc));
            }
            res = cast(res, ordering_type(cat));
        }
        if (pre) res = comma(pre, res);
    }
    return res;
}

#if FTLC_CUDA
Expr* Parser::sequence_three_way(Expr* l, Expr* r, SrcLoc loc) {
    Type *t = Types::unqual(unref(l->ty)), *o = Types::unqual(unref(r->ty));
    if (!cxx() || !same_type(t, o)) return nullptr;
    Type* e = nullptr;
    if (t->is_vector()) {
        e = t->base;
    } else if (const TemplateDef* c = t->is_class() ? instance_template(t) : nullptr; c && c->runtime) {
        static const UnorderedSet<StringView> ordered = {
            "map", "multimap", "set", "multiset", "list", "forward_list", "deque"};
        static const u32 vt = interner().intern("value_type");
        if (ordered.contains(interner().name(c->name))) e = nested_or_base(t->sd, vt);
    }
    if (e) e = Types::unqual(e);
    if (!e || !(e->is_class() || e->is_vector()) || e->is_string() || is_str_view(e)) return nullptr;
    TemplateDef* td = named_template("__ftl_seq_cmp3");
    Func* f = nullptr;
    Vec<Expr*> args{l, r};
    Vec<TArg> bound;
    if (!td || !softly([&] { return deduce(td, args, bound) && (f = instantiate_func(td, bound)); })) return nullptr;
    return cast(call_func(f, args, loc), ordering_type(synth_class_cat(t, loc, synth_depth_)));
}

#endif
int Parser::synth_class_cat(Type* t, SrcLoc loc, int depth) {
    if (is_i128(t)) return 0;
    if (t->is_vector()) return synth_cat(t->base, loc, depth + 1);
    if (!t->is_class()) return 1;
    static const u32 vt = interner().intern("value_type"), et = interner().intern("element_type");
    if (t->sd->user_class) return 1;
    if (Type* v = nested_or_base(t->sd, vt)) return synth_cat(v, loc, depth + 1);
    return nested_or_base(t->sd, et) ? 0 : 1;
}

int Parser::synth_cat(Type* e, SrcLoc loc, int depth) {
    e = Types::unqual(unref(e));
    if (e->is_float()) return 2;
    if (e->is_arith() || e->is_ptr() || e->is_string() || is_str_view(e)) return 0;
    if (depth > 16 || !is_class_like(e)) return 1;
    if (e->is_vector()) return synth_class_cat(e, loc, depth);
    StructDef* sd = e->is_struct() ? e->sd : nullptr;
    if (sd && sd->default_cmp == 2 && sd->default_cmp_cat >= 0) return sd->default_cmp_cat;
    if (sd && sd->in_synth_cat) return 1;
    bool none = false;
    Override in(sd ? sd->in_synth_cat : none, true);
    Override at(synth_depth_, depth);
    Expr* x = deref(cast(int_lit(0, long_type, loc), ptr(e)), loc);
    int k = ordering_kind(three_way(x, x, loc)->ty);
    return k >= 0 ? k : 1;
}

[[gnu::always_inline]] inline Expr* Parser::pm_expr() { return pm_tail(unary()); }

[[gnu::always_inline]] inline Expr* Parser::pm_tail(Expr* e) {
    while (cxx() && (is(Tok::Dot) || is(Tok::Arrow)) && peek(1).kind == Tok::Star) {
        bool via_ptr = is(Tok::Arrow);
        SrcLoc loc = peek().loc();
        pos_ += 2;
        e = finish_member_ptr(e, unary(), via_ptr, loc);
    }
    return e;
}

Expr* Parser::binary_expr(int min_prec, bool spaceship_rhs, int fold) {
    usize l_start = pos_;
    Expr* l = unary();
    if (Tok k = peek().kind; (k < Tok::Plus || k > Tok::Shr) && k != Tok::Dot && k != Tok::Arrow) return l;
    l = pm_tail(l);
    for (;;) {
        ExprKind op;
        int p = precedence(peek().kind, op);
        if (peek().kind == Tok::Le && peek(1).kind == Tok::Gt && cxx()) {
            if (min_prec > 8 || (min_prec == 8 && spaceship_rhs)) return l;
            SrcLoc loc = next().loc();
            next();
            Expr* r = binary_expr(8, true);
            l = three_way(l, r, loc, true);
            continue;
        }
        if (p < 0 || p < min_prec) return l;
        if (no_gt_ && (peek().kind == Tok::Gt || peek().kind == Tok::Shr)) return l;
        usize op_at = pos_;
#if FTLC_CUDA
        if (fold && (fold_at_ >= fold_ops_->size() || (*fold_ops_)[fold_at_++] != op_at))
#else
        if (fold && (fold_at_ >= fold_ops_.size() || fold_ops_[fold_at_++] != op_at))
#endif
            fatal(peek().loc(), "binary expression in operand of fold-expression");
        SrcLoc loc = next().loc();
        usize r0 = temps_.size();
        Expr* r = fold == 2 ? binary_expr(p, false, 2) : fold ? pm_expr() : binary_expr(p + 1);
        l = finish_binary(op, l, r, {loc, l_start, op_at, r0, temps_.size()});
    }
}

[[gnu::always_inline]] inline void Parser::operand_warnings(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at) {
    if (w_sign_ && op >= ExprKind::Eq && op <= ExprKind::Ge) check_sign_compare(l, r, l_start, op_at);
    if ((r->kind == ExprKind::Int || l->kind == ExprKind::Int) && w_tlim_ && op >= ExprKind::Eq
        && op <= ExprKind::Ge) [[unlikely]]
        check_type_limits(op, l, r, l_start, op_at);
    if (w_intdiv_ && op == ExprKind::Div) [[unlikely]]
        note_int_division(l, r, l_start, op_at);
}

[[gnu::always_inline]] inline void Parser::redundant_warning(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at) {
    if (w_redundant_) [[unlikely]]
        if (op == ExprKind::LogAnd || op == ExprKind::LogOr || op == ExprKind::Eq || op == ExprKind::Ne
            || op == ExprKind::Sub || op == ExprKind::BitXor || op == ExprKind::BitAnd)
            warn_redundant_expr(op, l, r, l_start, op_at);
}

Expr* Parser::finish_binary(ExprKind op, Expr* l, Expr* r, const BinarySyntax& syntax) {
    auto [loc, l_start, op_at, r0, r1] = syntax;
    operand_warnings(op, l, r, l_start, op_at);
    if ((op == ExprKind::LogAnd || op == ExprKind::LogOr) && r1 > r0 && cxx() && fn_
        && (l->ty->is_class() || r->ty->is_class())) {
        if (Expr* u = user_operator(op_name(op), {l, r}, loc)) {
            if (view_on_) [[unlikely]]
                note_operator(op, l, r, loc);
            return u;
        }
        l = condition(l);
        r = condition(r);
    }
    if ((op == ExprKind::LogAnd || op == ExprKind::LogOr) && r1 > r0 && cxx() && fn_ && !l->ty->is_class()
        && !r->ty->is_class()) {
        Expr* c = condition(l);
        if (op == ExprKind::LogOr) c = bin(ExprKind::Eq, cmp_type(), c, int_lit(0, int_type));
        c = arm_flags(c, r0, r1, 0, 0);
        if (op == ExprKind::LogOr) c = bin(ExprKind::Eq, cmp_type(), c, int_lit(0, int_type));
        l = c;
    }
    redundant_warning(op, l, r, l_start, op_at);
    return binary(op, l, r, loc);
}

Expr* Parser::unary() {
    if (++nest_depth_ > max_nest_depth) [[unlikely]]
        nesting_exceeded();
    if (stack_low()) stack_overflow(nesting_loc());
    Expr* e = unary_operand();
    --nest_depth_;
    return e;
}

Expr* Parser::unary_operand() {
    const Token& t0 = peek();
    if (t0.kind == Tok::Ident && t0.sym >= S_known_end && !has_coro_) return postfix(primary());
    Tok k = t0.kind;
    if (k == Tok::Ident && (peek().sym == S___real__ || peek().sym == S___imag__)) return real_imag();
    if (k == Tok::IntLit || k == Tok::FloatLit || k == Tok::CharLit || k == Tok::StrLit
        || (k == Tok::Ident
            && !(has_coro_
                 && (peek().sym == sym_co_await_kw_ || peek().sym == sym_co_yield_kw_ || peek().sym == sym_co_ret_kw_
                     || peek().sym == sym_co_ret_val_))
            && (!expr_name_at0()
                || (!is_ident(S_throw) && !(cxx() && (is_ident(S_new) || is_ident(S_delete) || is_ident(S_operator)))))))
        return postfix(primary());
    return unary_full();
}

bool Parser::member_ptr_declarator_ahead(usize k) {
    if (peek(k).kind == Tok::ColonColon) ++k;
    while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) {
        if (peek(k + 2).kind == Tok::Star) return true;
        k += 2;
    }
    return false;
}

Expr* Parser::builtin_operand(Expr* a, bool integral, SrcLoc loc) {
    if (!cxx() || !unref(a->ty)->is_struct()) return a;
    Func* m = arith_conversion(a, integral);
    return m ? conversion_call(m, a, loc) : a;
}

Func* Parser::arith_conversion(Expr* x, bool integral) {
    Vec<Func*> fs, hiders;
    conversion_functions(unref(x->ty), fs, hiders);
    auto res = [&](Type* r) { return Types::unqual(unref(r)); };
#if FTLC_CUDA
    auto arith = [&](Type* r) { return integral ? res(r)->is_integer() || is_i128(res(r)) : is_number(res(r)); };
#else
    auto arith = [&](Type* r) { return integral ? res(r)->is_integer() : res(r)->is_arith() || is_sf(res(r)); };
#endif
    Func* only = nullptr;
    for (Func* f : fs) {
        if (f->is_explicit || !arith(f->ty->base)) continue;
        Type* l = promote(res(f->ty->base));
        Func* best = operand_conversion(x, [&](Type* r) { return arith(r) && same_type(res(r), l); });
        if (!best) {
            auto to_l = [&](Type* r) { return arith(r) && same_type(promote(res(r)), l); };
            best = operand_conversion(x, to_l);
            if (best && operand_conversion(x, [&](Type* r) { return to_l(r) && !same_type(res(r), res(best->ty->base)); }))
                best = nullptr;
        }
        if (best && only && best != only) return nullptr;
        if (best) only = best;
    }
    return only;
}

Expr* Parser::real_imag() {
    SrcLoc loc = peek().loc();
    bool im = peek().sym == S___imag__;
    next();
    Expr* a = unary();
    if (is_cplx(a->ty)) {
        if (a->kind == ExprKind::InitList) return a->args()[im];
        f64 cr, ci;
        if (!a->is_lvalue() && cplx_const(a, &cr, &ci)) {
            Expr* f = mk(ExprKind::Float, cplx_part(a->ty), loc);
            f->fval = im ? ci : cr;
            return f;
        }
        return member(fn_ ? materialize(a) : a, a->ty->sd->fields[im ? 1 : 0]);
    }
    if (!a->ty->is_arith() && !is_sf(a->ty))
        fatal(loc, "invalid argument type '{}' to {}", Types::display(a->ty), im ? "__imag__" : "__real__");
    if (!im) return a;
    Type* t = rvalue(a)->ty;
    Expr* zero = cast(int_lit(0, int_type, loc), t);
    return a->is_lvalue() && !has_effects(a) ? zero : comma(rvalue(a), zero);
}

Expr* Parser::dependent_size(SrcLoc loc) {
    Var* dv = arena().make<Var>();
    dv->ty = ulong_type;
    dv->name = interner().intern("__ftl_dependent_size");
    return var_ref(dv, loc);
}

Expr* Parser::unary_full() {
    SrcLoc loc = peek().loc();
    usize clit_sc = 0;
    bool clit_static = false;
    bool ts1 = false;
    switch (peek().kind) {
        case Tok::Minus:
        case Tok::Bang:
        case Tok::Tilde:
        case Tok::Star:
        case Tok::PlusPlus:
        case Tok::MinusMinus: {
            Tok op = next().kind;
            return finish_unary(op, unary(), {loc});
        }
        case Tok::Plus: {
            next();
            bool lambda_expr = is(Tok::LBrack);
            Expr* a = unary();
            lambda_expr &= toks_[pos_ - 1].kind == Tok::RBrace;
            return finish_unary(Tok::Plus, a, {loc, lambda_expr});
        }
        case Tok::AmpAmp:
            if (label_fn_ && peek(1).kind == Tok::Ident) {
                next();
                u32 sym = label_sym(next().sym);
                if (label_fn_ == fn_) body_label_uses_.push_back({sym, loc});
                auto& ls = label_fn_->rare.own().label_addrs;
                auto it = find(ls, sym);
                if (it == ls.end()) it = ls.insert(ls.end(), sym);
                return int_lit(it - ls.begin() + 1, ptr(void_type), loc);
            }
            break;
        case Tok::Amp: {
#if FTLC_CUDA
            const bool own_operator = !(next().suffix & OpenMP::SufAddress);
#else
            next();
#endif
            if (cxx())
                if (Expr* pm = member_pointer(loc)) return pm;
            usize sv_amp = amp_pos_;
            amp_pos_ = pos_;
            Expr* a = unary();
            amp_pos_ = sv_amp;
#if FTLC_CUDA
            return finish_unary(Tok::Amp, a, {loc, false, own_operator});
#else
            return finish_unary(Tok::Amp, a, {loc});
#endif
        }
        case Tok::KwNoexcept:
            if (cxx() && peek(1).kind == Tok::LParen) {
                next();
                next();
                usize mark = temps_.size();
                Override unevaluated(no_exc_check_, true);
                u32 nn = not_noexcept_;
                Override no_capture(no_capture_fn_, fn_);
                Override no_odr_use(no_odr_use_fn_, fn_);
                ++decltype_depth_;
                Expr* x = expression();
                --decltype_depth_;
                expect(Tok::RParen);
                return finish_noexcept(x, {loc, mark, nn});
            }
            break;
        case Tok::KwSizeof: {
            next();
            bool dep_operand = false;
            auto unevaluated = [&] {
                Override sv_uneval(no_capture_fn_, fn_);
                Override sv_nn(not_noexcept_, not_noexcept_);
                Override sv_fn(fn_, fn_);
                if (!fn_ && cxx()) fn_ = global_init_func();
                Override sv_op(no_odr_use_fn_, fn_);
                Expr* x = unary();
                dep_operand = x->kind == ExprKind::Var && x->var == dependent_var_ && dependent_var_;
                return x;
            };
            if (accept(Tok::Ellipsis)) {
                expect(Tok::LParen);
                usize k = pos_;
                while (!is(Tok::RParen)) next();
                int n = pack_size(k, pos_);
                if (n < 0 && pattern_packs_ && pos_ == k + 1)
                    for (auto& [sy, pk] : *pattern_packs_)
                        if (sy == toks_[k].sym) n = int(pk->params.size());
                expect(Tok::RParen);
                if (in_pattern_ && pos_ == k + 2)
                    if (const Entry* pe = lookup(toks_[k].sym); pe && pe->kind == EntryKind::Type
                        && is_pack_param(static_cast<Type*>(pe->p))) {
                        return dependent_size(loc);
                    }
                if (n < 0) fatal(loc, "sizeof... of a non-pack");
                return int_lit(n, ulong_type, loc);
            }
            if (is(Tok::LParen) && is_type_start(1)
                && !(peek(3).kind == Tok::Star && starts_with_functional_cast(1))) {
                usize open = pos_;
                next();
                Type* t = type_name();
                u32 off = 0;
                if (cxx() && t->is_class() && is(Tok::ColonColon) && peek(1).kind == Tok::Ident) {
                    const Field* f = peek(2).kind == Tok::RParen ? find_field(t, peek(1).sym, &off) : nullptr;
                    if (f) {
                        pos_ += 3;
                        return int_lit(f->ty->size, ulong_type, loc);
                    }
                    pos_ = open;
                    usize tmark = temps_.size();
                    Expr* e = unevaluated();
                    if (dep_operand) return e;
                    if (temps_.size() > tmark) temps_.resize(tmark);
                    return int_lit(e->ty->size, ulong_type, loc);
                }
                if ((cxx() && !is(Tok::RParen)) || peek(1).kind == Tok::LBrace) {
                    pos_ = open;
                } else {
                    expect(Tok::RParen);
                    return finish_sizeof(t, loc);
                }
            }
            usize tmark = temps_.size();
            usize sz_from = pos_;
            return finish_sizeof(unevaluated(), {loc, tmark, sz_from});
        }
        case Tok::LParen: {
            usize q = 1;
            ts1 = cxx() && is_type_start(1);
            if (ts1) {
                usize i = peek(1).kind == Tok::ColonColon ? 2 : 1;
                while (peek(i).kind == Tok::Ident && peek(i + 1).kind == Tok::ColonColon && peek(i + 2).kind == Tok::Ident) i += 2;
                if (peek(i).kind == Tok::Ident && peek(i + 1).kind == Tok::LParen) q = i;
                if (peek(i).kind == Tok::Ident && peek(i + 1).kind == Tok::Lt && peek(i + 2).kind != Tok::Lt) {
                    usize j = i + 1;
                    for (int d = 0; peek(j).kind != Tok::Eof && peek(j).kind != Tok::Semi && peek(j).kind != Tok::LBrace; ++j) {
                        Tok a = peek(j).kind;
                        d += a == Tok::Lt ? 1 : a == Tok::Gt ? -1 : a == Tok::Shr ? -2 : 0;
                        if (d <= 0) break;
                    }
                    if (peek(j).kind == Tok::Gt && peek(j + 1).kind == Tok::LParen) q = j;
                }
            }
            if (ts1 && peek(q + 1).kind == Tok::LParen && !vector_size_marker(q)
                && (peek(q + 2).kind != Tok::Star
                    || (peek(q + 3).kind != Tok::RParen && peek(q + 3).kind != Tok::KwConst && peek(q + 3).kind != Tok::Star
                        && peek(q + 3).kind != Tok::LParen
                        && !member_ptr_declarator_ahead(q + 3)))
                && ((peek(q + 2).kind != Tok::Amp && peek(q + 2).kind != Tok::AmpAmp)
                    || (peek(q + 2).kind == Tok::Amp && peek(q + 3).kind == Tok::Ident && !is_type_start(q + 3)
                        && peek(q + 4).kind != Tok::ColonColon))
                && peek(q + 2).kind != Tok::Caret
                && !is_ident(S_decltype, 1) && !is_ident(S___typeof__, 1) && !is_ident(S___typeof, 1)
                && !is_ident(S_typeof, 1) && !member_ptr_declarator_ahead(q + 2))
                break;
        }
            if (cxx() && pack_types_ && (peek(1).kind == Tok::ColonColon || peek(1).kind == Tok::Ident)
                && (peek(2).kind == Tok::Lt || peek(2).kind == Tok::ColonColon) && fold_ahead())
                break;
            if (!cxx())
                for (;; ++clit_sc) {
                    const Token& sc = peek(1 + clit_sc);
                    bool st = sc.kind == Tok::KwStatic || sc.kind == Tok::KwConstexpr;
                    if (!st && sc.kind != Tok::KwRegister
                        && !(sc.kind == Tok::Ident && (is_ident(S_thread_local, 1 + clit_sc) || is_ident(S__Thread_local, 1 + clit_sc))))
                        break;
                    clit_static |= st;
                }
            if (cxx() ? ts1 : is_type_start(1 + clit_sc)) {
                usize save = pos_;
                next();
                pos_ += clit_sc;
                Type* t = nullptr;
                bool amp_paren = false;
                if (cxx())
                    for (usize k = 0, d = 0; peek(k).kind != Tok::Eof; ++k) {
                        Tok tk = peek(k).kind, nx = peek(k + 1).kind;
                        if ((tk == Tok::LParen && d == 0 && k > 0 && (nx == Tok::Star || nx == Tok::Amp))
                            || ((tk == Tok::AmpAmp || tk == Tok::Amp) && d == 0 && nx == Tok::LParen)) {
                            amp_paren = true;
                            break;
                        }
                        if (tk == Tok::LParen) ++d;
                        else if (tk == Tok::RParen && d-- == 0) break;
                    }
                if (amp_paren && !softly([&] { return type_name() != nullptr; }, true)) {
                    pos_ = save;
                    break;
                }
                t = type_name();
                if (cxx() && (!is(Tok::RParen) || t->kind == TypeKind::Func)) {
                    pos_ = save;
                    break;
                }
                expect(Tok::RParen);
                if (cxx() && is_dependent(t)
                    && (is(Tok::Comma) || is(Tok::RParen) || is(Tok::Gt) || is(Tok::Shr) || is(Tok::RBrack)
                        || is(Tok::Semi) || is(Tok::RBrace) || is(Tok::Question) || is(Tok::Colon)
                        || is(Tok::AmpAmp) || is(Tok::PipePipe) || is(Tok::EqEq) || is(Tok::Ne) || is(Tok::Le)
                        || is(Tok::Ge) || is(Tok::Lt) || is(Tok::Pipe) || is(Tok::Caret) || is(Tok::Slash)
                        || is(Tok::Percent) || is(Tok::Shl))) {
                    pos_ = save;
                    break;
                }
                if (is(Tok::LBrace)) {
                    if (Type* el = t->kind == TypeKind::Array ? t->base->elem() : nullptr;
                        cxx() && el && (needs_construction(el) || el->is_owning()))
                        return postfix(array_prvalue(t, initializer(), loc));
                    if (cxx() && t->is_class() && needs_construction(t)) {
                        Expr* list = initializer();
                        return postfix(finish_class_cast(t, list->args(), list, false, loc));
                    }
                    bool clit_const = type_name_const_ && !cxx();
                    return postfix(finish_compound_literal(t, initializer(), {loc, clit_const, clit_static}));
                }
                if (!cxx() && fn_ && t->is_ptr() && has_vla(t->base)) [[unlikely]] {
                    bool effects = false;
                    for (Type* a = t->base; a->kind == TypeKind::Array; a = a->base) effects |= has_effects(a->vla());
                    if (Expr* pre = effects ? freeze_vla_bounds(t, loc) : nullptr)
                        return comma(pre, finish_cast(t, unary(), loc));
                }
                return finish_cast(t, unary(), loc);
            }
            break;
        case Tok::Ident:
            if (has_coro_ && peek().sym == sym_co_await_kw_) return co_await_expr(loc);
            if (has_coro_ && peek().sym == sym_co_yield_kw_) return co_await_expr(loc, true);
            if (has_coro_ && peek().sym == sym_co_ret_kw_) return co_return_expr(loc);
            if (has_coro_ && peek().sym == sym_co_ret_val_ && co_ret_val_) {
                next();
                return exchange(co_ret_val_, nullptr);
            }
            if (exc_active_ && is_ident(S_throw)) {
                next();
                return throw_expr(loc);
            }
            if (in_runtime() && is_ident(S_throw)) {
                next();
                if (is(Tok::Semi)) return call(rt(HookId::rt_uncaught), {}, loc);
                return throw_to_terminate(assignment(), loc);
            }
            if (cxx() && is_ident(S_new) && !lookup(peek().sym)) {
                next();
                return postfix(new_expr(loc));
            }
            if (cxx() && is_ident(S_delete) && !lookup(peek().sym)) {
                next();
                return delete_expr(loc);
            }
            if (cxx() && is_ident(S_operator) && peek(2).kind != Tok::LParen && peek(2).kind != Tok::LBrack
                && (is_ident(S_new, 1) || is_ident(S_delete, 1))) {
                bool is_new = is_ident(S_new, 1);
                pos_ += 2;
                static const u32 set_new = interner().intern("__ftl_opnew"), set_delete = interner().intern("__ftl_opdel");
                if (const Entry* e = in_runtime() || is(Tok::LParen) ? nullptr : lookup(is_new ? set_new : set_delete);
                    e && e->kind == EntryKind::Func)
                    return postfix(fn_ref(static_cast<Func*>(e->p), loc));
                Func* f = rt(is_new ? "__ftl_operator_new" : "__ftl_operator_delete");
                if (!is_new) f->is_noexcept = f->ty->nx = true;
                return postfix(fn_ref(f, loc));
            }
            if (cxx() && is_ident(S_operator)
                && (peek(2).kind == Tok::LParen
                    || (peek(2).kind == Tok::LBrack && peek(3).kind == Tok::RBrack && peek(4).kind == Tok::LParen))
                && (is_ident(S_new, 1) || is_ident(S_delete, 1))) {
                bool is_new = is_ident(S_new, 1);
                bool global_q = pos_ > 0 && toks_[pos_ - 1].kind == Tok::ColonColon;
                pos_ += 2;
                bool arr_op = accept(Tok::LBrack);
                if (arr_op) expect(Tok::RBrack);
                return postfix(finish_alloc_call(parse_args(), {loc, is_new, arr_op, global_q}));
            }
            break;
        case Tok::ColonColon:
            if (cxx()
                && (is_ident(S_new, 1) || is_ident(S_delete, 1)
                    || (is_ident(S_operator, 1) && (is_ident(S_new, 2) || is_ident(S_delete, 2))))) {
                next();
                global_alloc_ = !is_ident(S_operator);
                return unary();
            }
            break;
        default: break;
    }
    return postfix(primary());
}

Expr* Parser::finish_unary(Tok op, Expr* a, const UnarySyntax& syntax) {
    SrcLoc loc = syntax.loc;
    switch (op) {
        case Tok::Minus: {
            if (a->ty->bf_of()) [[unlikely]]
                a = cast(a, a->ty->bf_of());
            if (fold_wide() && is_i128(a->ty))
                if (Expr* c = bigint_relit(a, a->ty, true, loc)) return c;
            if (is_sf(a->ty)) {
                SfBits b;
                if (Expr* f = sf_excess(a)) return sf_from_f32(a->ty, un(ExprKind::Neg, float_type, f), loc);
                if (!sf_const_bits(a, &b)) return sf_call(a->ty, "neg", {rvalue(a)}, loc);
                (a->ty->size == 2 ? b.lo : b.hi) ^= a->ty->size == 2 || is_ld(a->ty) ? 0x8000 : u64{1} << 63;
                return sf_const(a->ty, b, loc);
            }
            if (is_i128(a->ty)) {
                Expr* c = rt128("__ftl_u128_neg", {reinterpret128(a, int128_type(true))}, loc);
                if (cxx() && !a->ty->bitw && !i128_unsigned(a->ty)) mark_call(c, rt("__ftl_u128_neg"));
                return wrap128(reinterpret128(c, Types::unqual(a->ty)));
            }
            if (is_cplx(a->ty)) {
                f64 cr, ci;
                if (fold_wide() && !is_sf(cplx_part(a->ty)) && cplx_const(a, &cr, &ci)) return cplx_lit(-cr, -ci, a->ty, loc);
                return cplx_unary("neg", a, loc);
            }
            Type* back = nullptr;
            if (Type* v = intrinsic_vector(a->ty, loc)) {
                if (cxx())
                    if (Expr* u = user_operator("operator-", {a}, loc)) return u;
                back = Types::unqual(a->ty), a = cast(a, v);
            }
            if (is_gnu_vector(a->ty) && (a->ty->base->is_integer() || is_i128(a->ty->base)))
                return cast(vec_binary(ExprKind::Sub, int_lit(0, int_type, loc), a, loc), back ? back : a->ty);
            if (is_gnu_vector(a->ty)) {
                i64 w = a->ty->base->size;
                Type* it = w == 2 ? short_type : w == 4 ? int_type : long_type;
                Expr* sign = int_lit(w == 8 ? INT64_MIN : -(i64{1} << (w * 8 - 1)), it, loc);
                return cast(vec_binary(ExprKind::BitXor, cast(a, gnu_vector(it, a->ty->size, loc)), sign, loc),
                            back ? back : a->ty);
            }
            if (cxx() && (a->ty->is_struct() || a->ty->is_enum))
                if (Expr* u = user_operator("operator-", {a}, loc)) return u;
            if (cxx() && a->ty->mem_of) unary_operand_error(a, '-', loc);
            a = rvalue(builtin_operand(a, false, loc));
#if FTLC_CUDA
            if (is_i128(a->ty)) return finish_unary(op, a, syntax);
#endif
            if (is_sf(a->ty)) return sf_call(a->ty, "neg", {a}, loc);
            if ((!a->ty->is_arith() && !is_gnu_vector(a->ty)) || scoped_enum_operand(a)) unary_operand_error(a, '-', loc);
            Type* pt = promote(a->ty);
            if (a->kind == ExprKind::Int && (int_unsigned(pt) || a->ival != (pt->size == 8 ? INT64_MIN : -(i64{1} << (pt->size * 8 - 1)))))
                return int_lit(wrap_int(i64(0 - u64(a->ival)), pt), pt, loc);
            if (a->kind == ExprKind::Float) {
                a->fval = -a->fval;
                return a;
            }
            Type* t = promote(operand_type(a));
            return at_operator(un(ExprKind::Neg, t, cast(a, t)), ExprKind::Neg, loc);
        }
        case Tok::Plus: {
            if (cxx() && is_captureless(a->ty) && !generic_lambdas_.contains(a->ty->sd))
                for (Func* m : a->ty->sd->methods)
                    if (m->method == S_operator_call && m->ty->base != auto_ret_
                        && m->ty->base != decltype_auto_ret_) {
                        Expr* fp = closure_to_fn_ptr(a->ty, visible_func_type(m), loc);
                        return syntax.lambda_expr ? fp : comma(cast(a, void_type), fp);
                    }
            if (cxx() && ((a->ty->is_struct() && !is_rt_scalar(a->ty)) || a->ty->is_enum))
                if (Expr* u = user_operator("operator+", {a}, loc)) return u;
            if (cxx() && a->ty->mem_of) unary_operand_error(a, '+', loc);
            a = rvalue(builtin_operand(a, false, loc));
            if (cxx() && a->ty->is_struct())
                if (Func* m = operand_conversion(a, [&](Type* r) { return unref(r)->is_ptr(); }))
                    a = rvalue(conversion_call(m, a, loc));
            if (!in_runtime() && !a->ty->is_arith() && !is_rt_scalar(a->ty) && !is_gnu_vector(a->ty)
                && !(cxx() && a->ty->is_ptr()))
                unary_operand_error(a, '+', loc);
            if (scoped_enum_operand(a)) unary_operand_error(a, '+', loc);
            Expr* r = cast(a, promote(operand_type(a)));
            return r == a && r->ty->is_scalar() ? un(ExprKind::Cast, Types::unqual(r->ty), r) : scalar_prvalue(r);
        }
        case Tok::Bang: {
            if (cxx() && ((a->ty->is_struct() && !is_rt_scalar(a->ty)) || a->ty->is_enum))
                if (Expr* u = user_operator("operator!", {a}, loc)) return u;
            return fold(bin(ExprKind::Eq, cmp_type(), condition(a), int_lit(0, int_type)));
        }
        case Tok::Tilde: {
            if (a->ty->bf_of()) [[unlikely]]
                a = cast(a, a->ty->bf_of());
            if (fold_wide() && is_i128(a->ty))
                if (Expr* c = bigint_fold(ExprKind::BitXor, a, int_lit(-1, int_type, loc), loc)) return c;
            if (is_i128(a->ty))
                return wrap128(
                    reinterpret128(rt128("__ftl_u128_not", {reinterpret128(a, int128_type(true))}, loc), Types::unqual(a->ty))
                );
            if (is_gnu_vector(a->ty)) return vec_binary(ExprKind::BitXor, a, int_lit(-1, int_type, loc), loc);
            if (Type* v = intrinsic_vector(a->ty, loc); v && v->base->is_integer()) {
                if (cxx())
                    if (Expr* u = user_operator("operator~", {a}, loc)) return u;
                Type* t = Types::unqual(a->ty);
                return cast(vec_binary(ExprKind::BitXor, cast(a, v), int_lit(-1, int_type, loc), loc), t);
            }
            if (f64 cr, ci; is_cplx(a->ty) && fold_wide() && !is_sf(cplx_part(a->ty)) && cplx_const(a, &cr, &ci))
                return cplx_lit(cr, -ci, a->ty, loc);
            if (is_cplx(a->ty)) return cplx_unary("conj", a, loc);
            if (cxx() && (a->ty->is_struct() || a->ty->is_enum))
                if (Expr* u = user_operator("operator~", {a}, loc)) return u;
            if (cxx() && a->ty->mem_of) unary_operand_error(a, '~', loc);
            a = rvalue(builtin_operand(a, true, loc));
#if FTLC_CUDA
            if (is_i128(a->ty)) return finish_unary(op, a, syntax);
#endif
            if ((!a->ty->is_integer() && !is_gnu_vector(a->ty)) || scoped_enum_operand(a)) unary_operand_error(a, '~', loc);
            Type* t = promote(operand_type(a));
            if (a->kind == ExprKind::Int) return int_lit(wrap_int(~a->ival, t), t, loc);
            return un(ExprKind::BitNot, t, cast(a, t));
        }
        case Tok::Star: return deref(a, loc);
        case Tok::Amp: {
            if (a->kind == ExprKind::Int && a->ty->mem_of && unevaluated() && is_function_wrapper(a->ty->mem_of)) return a;
            if (a->kind == ExprKind::Member && a->bit_width && !sfinae_fails())
                fatal(loc, "cannot take the address of a bit-field");
            if ((cxx() && a->xvalue && !in_runtime()) || (a->kind == ExprKind::Deref && a->lv_comma))
                fatal(loc, "cannot take the address of an rvalue");
            if (a == vtmpl_const_expr_ && cxx() && !a->is_lvalue() && a->ty->is_scalar() && !vtmpl_const_key_.empty())
                if (Expr* o = vtmpl_object(a, loc)) a = o;
            if (sanitize.checks) [[unlikely]] {
                if (a == ub_index_result_ && ub_index_bound_) ++ub_index_bound_->ival;
                if (a->kind == ExprKind::Member) a->loc = loc;
            }
#if !FTLC_CUDA
            if (a->kind == ExprKind::Var && !vla_types_.empty())
                if (auto it = vla_types_.find(a->var); it != vla_types_.end()) return cast(a, ptr(it->second));
#endif
#if FTLC_CUDA
            if (Type* vla = vla_type_of(a)) return cast(a, ptr(vla));
            if (amp_op_ && syntax.own_operator && (a->ty->is_class() || a->ty->is_enum) && !in_runtime())
#else
            if (amp_op_ && (a->ty->is_class() || a->ty->is_enum) && !in_runtime())
#endif
                if (Expr* u = user_operator("operator&", {a}, loc)) return u;
            if (const Expr* l = a->kind == ExprKind::Comma ? a->b : a;
                cxx() && a->ty->is_class() && !is_rt_scalar(a->ty)
                && l->kind == ExprKind::Var && l->var->prvalue && !in_runtime())
                fatal(loc, "cannot take the address of an rvalue");
            if (u8 ocv = cxx() && a->ty->kind != TypeKind::Func
                    && a->kind != ExprKind::FuncRef && a->is_lvalue()
                    ? u8((obj_const(a) ? Type::cv_const : 0) | (obj_vol(a) ? Type::cv_volatile : 0))
                    : 0) {
                Expr* p = addr_of(a);
                if (p->ty->is_ptr() && (p->ty->pcv | ocv) != p->ty->pcv && p->ty->base->kind != TypeKind::Func)
                    p->ty = ptr(Types::qual(p->ty->base, p->ty->pcv | ocv));
                return p;
            }
            return addr_of(a);
        }
        case Tok::PlusPlus:
        case Tok::MinusMinus: return finish_incdec(a, op == Tok::PlusPlus, false, loc);
        default: break;
    }
    return a;
}

Expr* Parser::finish_noexcept(Expr* x, const NoexceptSyntax& syntax) {
    auto [loc, mark, nn] = syntax;
    bool nx = no_throw(x) && nn == not_noexcept_;
    not_noexcept_ = nn;
    for (usize k = mark; k < temps_.size() && nx; ++k)
        if (Type* t = temps_[k]->ty; t->is_struct() && t->sd->dtor && !t->sd->dtor->runtime
            && !t->sd->dtor->is_noexcept)
            nx = false;
    temps_.resize(mark);
    return int_lit(nx ? 1 : 0, bool_type, loc);
}

Expr* Parser::finish_sizeof(Type* t, SrcLoc loc) {
    if (in_pattern_ && is_dependent(t)) {
        return dependent_size(loc);
    }
    if (cxx() && t->kind == TypeKind::Ref) t = t->base;
    complete_lazy(t);
    if (has_vla(t)) return size_expr(t);
    bool void_fails = t->kind == TypeKind::Void
        && !(fn_ && (fn_->inst_of || (fn_->cls && fn_->cls->sd && fn_->cls->sd->is_closure)));
    if (sfinae_ && cxx() && (t->kind == TypeKind::Func || void_fails
                             || (t->is_struct() && t->sd && !t->sd->complete && !t->sd->lazy))) {
        sfinae_fail_ = true;
        return int_lit(0, ulong_type, loc);
    }
    if (t->kind == TypeKind::Void || (!cxx() && t->kind == TypeKind::Func)) return int_lit(1, ulong_type, loc);
    if (!in_runtime() && ((t->kind == TypeKind::Array && t->count == Type::unknown_count)
                          || (cxx() && t->kind == TypeKind::Func)
                          || (t->is_struct() && t->sd && !t->sd->complete && !t->sd->lazy))) {
        if (sfinae_fails()) return int_lit(0, ulong_type, loc);
        fatal(loc, "invalid application of 'sizeof' to incomplete type '{}'", Types::display(t));
    }
    return int_lit(cxx() && !t->size && t->is_struct() ? 1 : t->size, ulong_type, loc);
}

Expr* Parser::finish_sizeof(Expr* e, const SizeofSyntax& syntax) {
    auto [loc, tmark, sz_from] = syntax;
    if (e->kind == ExprKind::Var && e->var == dependent_var_ && dependent_var_) return e;
    if (e->kind == ExprKind::Member && e->bit_width && !sfinae_fails())
        fatal(loc, "invalid application of 'sizeof' to a bit-field");
    if (cxx() && !in_runtime() && program_overload_set(e))
        return soft_error(loc, "invalid application of 'sizeof' to an overloaded function");
    if (temps_.size() > tmark) temps_.resize(tmark);
    if (Type* vt = vla_type_of(e)) return size_expr(vt);
    if (has_vla(e->ty))
        return !cxx() && has_effects(e) ? comma(e, size_expr(e->ty)) : size_expr(e->ty);
    if (e->kind == ExprKind::Var && e->ty->kind == TypeKind::Ptr && fn_ && !in_runtime()) [[unlikely]]
        check_sizeof_pointer(e->var, sz_from - 1);
    complete_grown(e->ty);
    return finish_sizeof(e->ty, loc);
}

Expr* Parser::finish_compound_literal(Type* t, Expr* list, const CompoundLiteralSyntax& syntax) {
    SrcLoc loc = syntax.loc;
    t = complete_array(t, list);
    if ((!fn_ || syntax.is_static || static_init_) && !cxx()) {
        Var* g = new_global("__ftl_clit" + std::to_string(global_serial_++), t);
        write_const(g, t, check_init(t, list), 0);
        g->has_init = true;
        g->is_const = syntax.is_const;
        return var_ref(g, loc);
    }
    Var* tmp = new_temp(t, loc);
    Expr* c = check_init(t, list);
    if (c->kind == ExprKind::Str && t->kind == TypeKind::Array && t->base->size == 1) {
        const String& text = lx_.strings[c->ival];
        Expr* l = mk(ExprKind::InitList, t, loc);
        for (i64 k = 0; k < t->count; ++k)
            l->args().push_back(int_lit(usize(k) < text.size() ? text[k] : 0, t->base, loc));
        c = l;
    }
    Expr* init = c->kind == ExprKind::InitList ? bin(ExprKind::Assign, t, var_ref(tmp, loc), c)
                                               : assign(var_ref(tmp, loc), c);
    tmp->is_const = syntax.is_const;
    return comma(init, var_ref(tmp, loc));
}

bool Parser::scalar_prvalue_to_lref(Type* t, Expr* v) {
    if (!cxx() || in_runtime() || in_template_code() || t->kind != TypeKind::Ref || t->rref || t->copy_in
        || ((t->pcv | t->base->cv) & Type::cv_const) || !t->base->is_scalar() || !v->ty->is_scalar())
        return false;
    Expr* last = comma_last(v);
    return !v->xvalue && !last->xvalue && is_rvalue(v);
}

bool Parser::string_ref_from_value(Type* t, Expr* v) {
    return t->kind == TypeKind::Ref && (t->rref || ((t->pcv | t->base->cv) & Type::cv_const)) && t->base->is_string()
        && !v->ty->is_string() && !v->ty->is_struct() && !in_runtime() && probe_convertible(v->ty, string_type);
}

Expr* Parser::finish_cast(Type* t, Expr* v, SrcLoc loc) {
    if (cxx() && t->kind == TypeKind::Ref && t->rref && v->is_lvalue() && same_type(Types::unqual(t->base), Types::unqual(v->ty))) {
        u8 vcv = (obj_const(v) ? Type::cv_const : 0) | (obj_vol(v) ? Type::cv_volatile : 0);
        return finish_named_cast(vcv & ~(t->pcv | t->base->cv) ? "const_cast" : "static_cast", t, v, loc);
    }
    if (cxx() && !in_runtime() && v->ty->mem_of && !t->mem_of && t->is_arith() && t->kind != TypeKind::Bool) {
        if (sfinae_fails()) return int_lit(0, t, loc);
        fatal(v->loc, "invalid cast from type '{}' to type '{}'", Types::display(v->ty),
              Types::display(t));
    }
    if (scalar_prvalue_to_lref(t, v)) {
        if (sfinae_fails()) return int_lit(0, unref(t), loc);
        fatal(v->loc, "invalid cast of a prvalue expression of type '{}' to type '{}'", Types::display(v->ty),
              Types::display(t));
    }
    if (t->kind == TypeKind::Ptr && t->base && t->base->kind == TypeKind::Func && !t->mem_of && !in_runtime()) {
        Type* from = v->kind == ExprKind::FuncRef ? ptr(visible_func_type(v->fn))
            : v->ty->kind == TypeKind::Func   ? ptr(v->ty)
                                              : v->ty;
        if (!(from->kind == TypeKind::Ptr && from->base && from->base->kind == TypeKind::Func
              && sig_key(from->base) == sig_key(t->base))
            && !from->nullp && !null_ptr_const(v))
            fp_open_.insert(sig_key(t->base));
    }
    if (cxx() && t->is_vector() && v->ty->is_class()) return finish_named_cast("static_cast", t, v, loc);
    if (cxx() && string_ref_from_value(t, v)) return finish_named_cast("static_cast", t, v, loc);
    if (cxx() && t->is_class() && !is_i128(t)
        && (!(v->ty->is_class() && v->ty->sd == t->sd) || (v->is_lvalue() && !in_runtime() && !is_rt_scalar(t)))) {
        Var* tmp = prvalue_temp(t, loc);
        Vec<Expr*> args{v};
        if (Expr* c = construct(t, var_ref(tmp, loc), args, loc)) {
            temp_dtor(tmp);
            return comma(c, var_ref(tmp, loc));
        }
    }
    if (cxx() && t->kind == TypeKind::Ref
        && (comma_last(v)->bit_width
            || ((t->rref || (t->pcv & Type::cv_const)) && !(t->pcv & Type::cv_volatile) && t->base->is_arith()
                && v->ty->is_arith() && !same_type(Types::unqual(t->base), Types::unqual(v->ty))))) {
        Expr* r = finish_named_cast("static_cast", t, v, loc);
        r->xvalue = t->rref;
        return r;
    }
    if (cxx() && t->kind == TypeKind::Ref && t->base->is_struct() && v->ty->is_class() && v->ty->sd != t->base->sd
        && !is_base_of(t->base, v->ty, nullptr) && !is_base_of(v->ty, t->base, nullptr) && !lib_base_of(t->base, v->ty))
        if (Expr* c = ref_conversion(v, t->base, t, true)) return c;
    Override cstyle(cstyle_cast_, true);
    Expr* r = cxx() ? downcast(v, t, loc) : nullptr;
    return r ? r : explicit_cast(v, t);
}

Expr* Parser::finish_alloc_call(Vec<Expr*> args, const AllocCallSyntax& syntax) {
    auto [loc, is_new, arr_op, global_q] = syntax;
    const char* op = is_new ? (arr_op ? "operator new[]" : "operator new")
                            : (arr_op ? "operator delete[]" : "operator delete");
    if (args.empty()) fatal(loc, "no matching function for call to '{}()'", op);
    if (args.size() >= 2 && args.back()->ty->is_enum && args.back()->ty->size == 8)
        if (Expr* u = user_alloc(nullptr, op, args, loc)) return u;
    if (alloc_ops_) {
        Type* cls = !global_q && fn_ && fn_->cls && fn_->cls->is_struct() ? fn_->cls : nullptr;
        Expr* u = user_alloc(cls, op, args, loc, !cls);
        if (!u && arr_op) u = user_alloc(nullptr, is_new ? "operator new" : "operator delete", args, loc, true);
        if (u) return u;
        bool nt = args.size() == 2 && class_named(args[1]->ty, "nothrow_t");
        if (args.size() == 2 && (nt || (!is_new && args[1]->ty->is_integer() && !args[1]->ty->is_enum))) {
            Vec<Expr*> one{args[0]};
            last_user_alloc_ = nullptr;
            u = user_alloc(nullptr, op, one, loc, true);
            if (!u && arr_op) u = user_alloc(nullptr, is_new ? "operator new" : "operator delete", one, loc, true);
            if (u && is_new)
                if (Expr* v = nothrow_via(u, cast(rvalue(args[0]), ulong_type), loc)) u = v;
            if (u) return comma(cast(args[1], void_type), u);
        }
    }
    if (is_new && !args[0]->ty->is_ptr() && args.size() > 1 && args.size() <= 3) {
        static const u32 sym_handled = interner().intern("__ftl_new_handled");
        Expr *align = nullptr, *side_nt = nullptr;
        bool nothrow = false, ok = true;
        for (usize i = 1; i < args.size(); ++i) {
            Type* at = args[i]->ty;
            if (i == 1 && at->is_enum && at->size == 8) align = cast(rvalue(args[i]), ulong_type);
            else if (class_named(at, "nothrow_t") && !nothrow)
                nothrow = true, side_nt = cast(args[i], void_type);
            else ok = false;
        }
        if (const Entry* he = ok ? lookup(sym_handled) : nullptr; he && he->kind == EntryKind::Func) {
            Expr* r = call(static_cast<Func*>(he->p), {cast(rvalue(args[0]), ulong_type),
                           align ? align : int_lit(0, ulong_type, loc), int_lit(nothrow, bool_type, loc)}, loc);
            return comma(side_nt, r);
        }
    }
    if (is_new && args.size() == 2 && args[1]->ty->is_enum && args[1]->ty->size == 8
        && !args[0]->ty->is_ptr())
        return rt_call("aligned_alloc", {cast(rvalue(args[1]), ulong_type), cast(rvalue(args[0]), ulong_type)}, loc);
    if (Expr* p = args.size() == 2 ? rvalue(args[1]) : nullptr; p && p->ty->is_ptr()) {
        p = cast(p, ptr(void_type));
        return comma(cast(args[0], void_type), is_new ? p : cast(p, void_type));
    }
    Expr* side = nullptr;
    for (usize i = 1; i < args.size(); ++i) side = comma(side, cast(args[i], void_type));
    if (is_new && args.size() == 2 && class_named(args[1]->ty, "nothrow_t")) {
        Var* n = new_temp(ulong_type, loc);
        Expr* one = binary(ExprKind::Add, var_ref(n, loc),
                           cast(binary(ExprKind::Eq, var_ref(n, loc), int_lit(0, ulong_type, loc), loc), ulong_type), loc);
        return comma(comma(assign(var_ref(n, loc), cast(rvalue(args[0]), ulong_type)), side),
                     cast(rt_call("malloc", {one}, loc), ptr(void_type)));
    }
    static const u32 sym_checked = interner().intern("__ftl_new_or_throw");
    const Entry* ce = is_new ? lookup(sym_checked) : nullptr;
    Expr* r = is_new && ce && ce->kind == EntryKind::Func
        ? call(static_cast<Func*>(ce->p), {cast(rvalue(args[0]), ulong_type)}, loc)
        : is_new
        ? cast(rt_call(HookId::rt_alloc, {cast(rvalue(args[0]), long_type)}, loc), ptr(void_type))
        : cast(rt_call("free", {cast(rvalue(args[0]), ptr(void_type))}, loc), void_type);
    return comma(side, r);
}

Expr* Parser::array_prvalue(Type* ty, Expr* list, SrcLoc loc) {
    ty = complete_array(ty, list);
    if (ty->base->kind == TypeKind::Array && ty->elem()->is_scalar())
        list = check_init(ty, list, InitKind::List);
    Var* t = prvalue_temp(ty, loc);
    Expr* init = init_member(var_ref(t, loc), list, loc);
    Type* et = ty->elem();
    if (elem_needs_dtor(et)) temps_.push_back(t);
    return comma(init, var_ref(t, loc));
}

Expr* Parser::postfix(Expr* e) {
    Tok k = peek().kind;
    if (k != Tok::LBrack && k != Tok::LParen && k != Tok::Dot && k != Tok::Arrow && k != Tok::PlusPlus
        && k != Tok::MinusMinus)
        return e;
    if ((k == Tok::Dot || k == Tok::Arrow) && peek(1).kind == Tok::Ident)
        if (Expr* r = postfix_field(e, k == Tok::Arrow)) return r;
    return postfix_full(e);
}

Expr* Parser::postfix_field(Expr* e, bool arrow) {
    Type* s = !arrow ? e->ty : e->ty->kind == TypeKind::Ptr ? e->ty->base : nullptr;
    if (!s || !s->is_class() || !s->sd->complete || s->sd->lazy) return nullptr;
    Tok after = peek(2).kind;
    if (after == Tok::LParen || after == Tok::Lt || after == Tok::ColonColon) return nullptr;
    u32 name = peek(1).sym;
    if ((name_class(name) & NameExpr) || lib_base_type(s)) return nullptr;
    u32 off;
    const VBase* via = nullptr;
    const Field* fd = find_field(s, name, &off, &via);
    if (!fd || via) return nullptr;
    if (!s->sd->bases.empty() && field_needs_lookup(s, fd, name)) return nullptr;
    SrcLoc loc = peek().loc(), name_loc = peek(1).loc();
    next();
    if (arrow) e = deref(e, loc);
    next();
    qualified_call_ = false;
    check_member_access(e->ty, name, loc);
    bool xv = e->xvalue || (!arrow && cxx() && is_rvalue(e));
    return postfix(field_of(e, off, fd, xv, sanitize.checks && cxx() ? &name_loc : nullptr));
}

Expr* Parser::field_of(Expr* e, u32 off, const Field* fd, bool xv, const SrcLoc* at) {
    if (e->kind == ExprKind::Cond && !cxx() && !fd->ty->is_scalar()) [[unlikely]]
        e = materialize(e);
    e = member(e, *fd, off);
    if (at) e->loc = *at;
    e->lv_comma = fd->is_const && fd->ty->kind != TypeKind::Ref;
    if (fd->ty->kind == TypeKind::Ref) return un(ExprKind::Deref, Types::pointee(fd->ty), e);
    bool moves = member_moves(e) || e->ty->is_scalar() || e->ty->kind == TypeKind::Array;
    return xv && moves ? as_xvalue(e) : e;
}

Expr* Parser::postfix_full(Expr* e) {
    for (;;) {
        SrcLoc loc = peek().loc();
        if (accept(Tok::LBrack)) {
            Override gt(no_gt_, false);
            if (cxx() && e->ty->is_class()) {
                Vec<Expr*> ops{e};
                if (!is(Tok::RBrack)) {
                    do
                        if (!expand_pack(ops)) ops.push_back(is(Tok::LBrace) ? initializer() : assignment());
                    while (accept(Tok::Comma));
                }
                expect(Tok::RBrack);
                e = finish_subscript(ops, loc);
                continue;
            }
            Expr* i;
            if (Vec<Expr*> one; cxx() && pack_types_ && expand_pack(one)) {
                if (one.size() != 1) fatal(loc, "a built-in subscript takes one index");
                i = one[0];
            } else {
                i = is(Tok::LBrace) && cxx() ? initializer() : expression();
            }
            expect(Tok::RBrack);
            e = finish_subscript(e, i, loc);
        } else if (is(Tok::LParen)) {
#if FTLC_CUDA
            CallSyntax syntax{loc, adl_sym_, e == adl_ref_, e == ns_fn_ref_, e == block_ref_};
#else
            CallSyntax syntax{loc, adl_sym_, e == adl_ref_};
#endif
            Vec<Expr*> args = parse_args();
#if !FTLC_CUDA
            syntax.ns_ref = e == ns_fn_ref_;
            syntax.block_ref = e == block_ref_;
#endif
            e = finish_call(e, std::move(args), syntax);
        } else if ((is(Tok::Dot) || is(Tok::Arrow)) && !(cxx() && peek(1).kind == Tok::Star)) {
            bool arrow = next().kind == Tok::Arrow;
            bool of_prvalue = !arrow && cxx() && e->ty->is_struct() && is_rvalue(e);
            if (arrow) e = finish_arrow(e, loc);
            bool global_q = cxx() && is(Tok::ColonColon) && peek(1).kind == Tok::Ident;
            if (global_q) next();
            if (cxx() && is(Tok::Ident)) {
                usize k = pos_;
                while (toks_[k].kind == Tok::Ident && (toks_[k + 1].kind == Tok::ColonColon || toks_[k + 1].kind == Tok::Lt)) {
                    if (toks_[k + 1].kind == Tok::Lt) {
                        k = angle_end(k + 1);
                        if (!k || toks_[k].kind != Tok::ColonColon) break;
                    } else {
                        ++k;
                    }
                    ++k;
                }
                if (k > pos_ && toks_[k].kind == Tok::Tilde && toks_[k - 1].kind == Tok::ColonColon) pos_ = k;
                else if (e->ty->is_owning() && k > pos_ && toks_[k - 1].kind == Tok::ColonColon) {
                    usize at = pos_;
                    StringView own = e->ty->is_vector() ? "vector" : "basic_string";
                    toks_[k - 1].kind = Tok::Semi;
                    bool same = (at + 2 == k && interner().name(peek().sym) == own)
                        || softly([&] { return same_type(Types::unqual(decl_spec().ty), Types::unqual(e->ty)) && pos_ == k - 1; });
                    toks_[k - 1].kind = Tok::ColonColon;
                    pos_ = same ? k : at;
                }
            }
            if (accept(Tok::Tilde)) {
                bool qualified = toks_[pos_ - 2].kind == Tok::ColonColon;
                if (Type* b = qualified && e->ty->is_class() && e->is_lvalue() ? typedef_named(peek().sym) : nullptr;
                    b && b->is_class() && b->sd != e->ty->sd)
                    e = deref(upcast(addr_of(e), b, true), loc);
                next();
                if (is(Tok::Lt)) skip_angles();
                parse_args();
                e = finish_pseudo_dtor(e, !qualified);
                continue;
            }
            u32 name = expect(Tok::Ident).sym;
            if (w_container_call_ && is(Tok::LParen)) [[unlikely]]
                note_container_call(pos_ - 2, e->ty, name);
            if (cxx() && name == S_operator && !is_type_start(0) && !is(Tok::Ident)
                && !is(Tok::KwBool))
                name = operator_name();
            else if (cxx() && name == S_operator && e->ty->is_class()
                     && (is_type_start(0) || is(Tok::KwBool))) {
                Type* to = conversion_type_id();
                conv_ref_ = 1;
                conv_alias_ = to->kind == TypeKind::Ref ? to : nullptr;
                if ((is(Tok::Amp) || is(Tok::AmpAmp)) && peek(1).kind == Tok::LParen) conv_ref_ = next().kind == Tok::Amp ? 2 : 3;
#if FTLC_CUDA
                else if (to->kind == TypeKind::Ref) conv_ref_ = to->rref ? 3 : 2;
#endif
                if (is_function_wrapper(e->ty) && to->kind == TypeKind::Bool && is(Tok::LParen)) {
                    parse_args();
                    e = cast(
                        bin(ExprKind::Ne, cmp_type(), member(materialize(e), member_off(e->ty, HookId::fn_id), long_type),
                            int_lit(0, long_type)),
                        bool_type
                    );
                    continue;
                }
                name = conversion_name(to);
                if (is(Tok::LParen)) instantiate_conversion(e->ty, Types::qual(to, conv_cv_), true);
            }
            usize ae = 0;
            i64 qns = global_q ? 0 : qual_none;
            Type* outer_q = nullptr;
            bool had_qual = false;
            while (e->ty->is_class()
                   && (peek().kind == Tok::ColonColon
                       || (peek().kind == Tok::Lt && (ae = angle_end(pos_)) && toks_[ae].kind == Tok::ColonColon))) {
                const Entry* qe = qns >= 0 ? lookup_in(u32(qns), name) : lookup(name);
                qns = qual_none;
                if (qe && qe->kind == EntryKind::Namespace && is(Tok::ColonColon)) {
                    qns = qe->value;
                    next();
                    name = expect(Tok::Ident).sym;
                    continue;
                }
                Type* q = qe && qe->kind == EntryKind::Type ? static_cast<Type*>(qe->p) : nullptr;
                if (outer_q && outer_q->is_struct() && is(Tok::ColonColon)) {
                    complete_lazy(outer_q);
                    Type* n = outer_q->sd->nested_named(name);
                    if (!n) n = base_member_type(outer_q, name, 0);
                    if (!n) n = named_base(outer_q, name);
                    if (n) q = n;
                }
                if (is(Tok::Lt)) {
                    TemplateDef* td = qe && qe->kind == EntryKind::Template ? static_cast<TemplateDef*>(qe->p) : nullptr;
                    if (!td && q && q->is_struct() && q->sd->tmpl && q->sd->tmpl->name == name)
                        td = q->sd->tmpl;
                    if (!td) {
                        for (const BaseSpec& b : e->ty->sd->bases)
                            if (b.ty->sd->tmpl && b.ty->sd->tmpl->name == name) td = b.ty->sd->tmpl;
                    }
                    if (!td || !td->is_class) fatal(loc, "no member named '{}' in '{}'", String(interner().name(name)), Types::display(Types::unqual(e->ty)));
                    Vec<TArg> targs = parse_template_arg_list(td);
                    q = instantiate_class(td, targs);
                } else if (!q && !global_q) {
                    q = named_base(e->ty, name);
                    if (Type* lb = q ? nullptr : lib_base_type(e->ty);
                        lb && interner().name(name) == (lb->is_vector() ? "vector" : "basic_string"))
                        q = lb;
                }
                if (global_q && (!q || (q->is_class() && q->sd != e->ty->sd && !is_base_of(q, e->ty, nullptr))))
                    fatal(loc, "'{}' is not a base of '{}'", String(interner().name(name)),
                          Types::display(Types::unqual(e->ty)));
                global_q = false;
                next();
                name = expect(Tok::Ident).sym;
                if (name == S_operator && !is_type_start(0) && !is(Tok::Ident) && !is(Tok::KwBool))
                    name = operator_name();
                else if (name == S_operator && (is_type_start(0) || is(Tok::KwBool))) {
                    Type* to = conversion_type_id();
                    name = conversion_name(to);
                    if (is(Tok::LParen))
                        instantiate_conversion(q && q->is_class() ? q : e->ty, Types::qual(to, conv_cv_), true);
                }
                outer_q = q;
                had_qual = true;
            }
            if (Type* q = outer_q; had_qual) {
                if (Type* lb = q && q->is_owning() && e->ty->is_struct() ? lib_base_type(e->ty) : nullptr;
                    lb && same_type(lb, q))
                    e = lib_subobject(e);
                else
                    e = finish_member_qualifier(e, q);
            }
            StringView nm = interner().name(name);
            if (e->ty->is_struct() && e->ty->sd->complete && lib_base_type(e->ty) && !class_declares(e->ty, name))
                e = lib_subobject(e);
            bool flip = cxx() && !arrow && e->ty->kind == TypeKind::Bool && nm == "flip" && is(Tok::LParen)
                && e->is_lvalue() && e->kind == ExprKind::Deref;
            if (!flip && !e->ty->is_struct()) {
                if (is_dependent(e->ty)) {
                    if (is(Tok::LParen)) skip_parens();
                    return dependent_value_ref(loc);
                }
                if (in_pattern_ && (e->vph() || (e->kind == ExprKind::Var && e->var && e->var == dependent_var_))) {
                    if (is(Tok::LParen)) skip_parens();
                    e = dependent_value_ref(loc);
                    continue;
                }
                if (sfinae_) {
                    sfinae_fail_ = true;
                    if (is(Tok::LParen)) skip_parens();
                    return int_lit(0, int_type, loc);
                }
                if (!arrow && e->ty->kind == TypeKind::Ptr && !diag_quiet()) member_access_hint(e, loc, false);
                if (e->kind == ExprKind::FuncRef) {
                    if (!diag_quiet())
                        diag_secondary(
                            e->fn->loc, 0, "this declares a function (use 'T x{U(n)}' or 'T x((U(n)))' for an object)"
                        );
                    StringView fname = interner().name(e->fn->name);
                    fatal(loc, "member access on '{}', which is a function", fname);
                }
                fatal(loc, "request for member '{}' in an expression of non-{} type '{}'", nm,
                      cxx() ? "class" : "struct", Types::display(Types::unqual(e->ty)));
            }
            if (is(Tok::Lt) && name == S_operator_call && e->ty->sd->is_closure) {
                auto g = generic_lambdas_.find(e->ty->sd);
                TemplateDef* lt = g == generic_lambdas_.end() ? nullptr
                    : g->second->tmpl                         ? g->second->tmpl
                                                              : lambda_sig_of(g->second);
                if (!lt) fatal(loc, "this lambda cannot take template arguments");
                Vec<TArg> given = parse_template_arg_list(lt);
                e = finish_lambda_template_call(e, given, parse_args(), loc);
                continue;
            }
            if (is(Tok::Lt) && name == S_operator_call && !e->ty->sd->bases.empty()) {
                Expr* obj = materialize(e);
                usize at = pos_;
                Type* with = nullptr;
                TemplateDef* with_lt = nullptr;
                Expr* c = nullptr;
                auto call = [&](Type* b, TemplateDef* lt) {
                    pos_ = at;
                    Vec<TArg> given = parse_template_arg_list(lt);
                    Expr* base = deref(upcast(addr_of(obj), b, true), loc);
                    return (c = finish_lambda_template_call(base, given, parse_args(), loc)) != nullptr;
                };
                auto each = [&](auto& self, Type* t) -> void {
                    for (const BaseSpec& b : t->sd->bases) {
                        if (b.is_virtual) continue;
                        if (!b.ty->sd->is_closure) self(self, b.ty);
                        auto g = b.ty->sd->is_closure ? generic_lambdas_.find(b.ty->sd) : generic_lambdas_.end();
                        TemplateDef* lt = g == generic_lambdas_.end() ? nullptr
                                          : g->second->tmpl           ? g->second->tmpl
                                                                      : lambda_sig_of(g->second);
                        if (lt && softly([&] { return call(b.ty, lt); })) {
                            if (with) fatal(loc, "call to 'operator()' is ambiguous");
                            with = b.ty, with_lt = lt;
                        }
                    }
                };
                each(each, e->ty);
                pos_ = at;
                if (with && call(with, with_lt)) {
                    e = c;
                    continue;
                }
            }
            TemplateDef* vt = nullptr;
            if (is(Tok::Lt) && e->ty->is_struct() && e->ty->sd && class_or_base(e->ty, [&](Type* c) {
                    return any_of(c->sd->nested_templates, [&](const auto& p) { return p.first == name && p.second->is_var; });
                })) {
                Pair<Type*, Type*> amb{};
                Type* at = member_class(e->ty, name, &amb);
                if (amb.first)
                    fatal(loc, "member '{}' is ambiguous: found in base classes '{}' and '{}' of '{}'", nm,
                          Types::display(amb.first), Types::display(amb.second), Types::display(e->ty));
                if (at)
                    for (auto& [n, td] : at->sd->nested_templates)
                        if (n == name && td->is_var) vt = td;
            }
            if (vt) {
                check_member_access(e->ty, name, loc);
                Expr* v = var_template_ref(vt, loc);
                e = is_pure(e) ? v : comma(e, v);
                continue;
            }
            if (Type* host = nullptr; is(Tok::Lt) && cxx() && e->ty->is_owning() && !nm.starts_with("__")
                && nm != "emplace_back" && nm != "emplace" && (host = owning_member_host(e->ty, name))
                && !member_templates_named(host->sd, name).empty()) {
                Vec<TemplateDef*> tds = member_templates_named(host->sd, name);
                Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
                Expr* obj = e->is_lvalue() ? e : materialize(e);
                Expr* self = deref(cast(addr_of(obj), ptr(Types::qual(host, e->ty->cv))), loc);
                e = finish_member_template_call(self, tds, bound, parse_args(), loc);
                continue;
            }
            if (is(Tok::Lt) && e->ty->is_class()) {
                Vec<TemplateDef*> tds;
                Expr* obj = e;
                if (TemplateDef* td = member_templates_of(obj, name, tds, loc)) {
                    Vec<TArg> bound = parse_template_arg_list(td, &tds);
                    bool xobj = std::ranges::all_of(tds, [](const TemplateDef* t) { return t->xobj; });
                    if (!is(Tok::LParen) && tds.size() == 1 && !xobj) {
                        Vec<TArg> targs = bound;
                        Expr* r = fn_template_value(td, targs, true, loc);
                        if (r->kind == ExprKind::FuncRef && r->fn && r->fn->is_static) {
                            e = is_pure(obj) ? r : comma(obj, r);
                            continue;
                        }
                    }
                    e = finish_member_template_call(xobj ? e : obj, tds, bound, parse_args(), loc);
                    continue;
                }
            }
            Vec<Type*> explicit_ts;
            if (e->ty->is_vector() && cxx() && is(Tok::Lt) && (nm == "emplace_back" || nm == "emplace")) {
                next();
                while (!is(Tok::Gt) && !is(Tok::Shr)) {
                    explicit_ts.push_back(type_name());
                    if (!is(Tok::Comma)) break;
                    next();
                }
                close_angle();
            }
            MemberSyntax syntax{loc, &explicit_ts, of_prvalue, is(Tok::LParen)};
            MemberNext then;
            Expr* r = finish_member(e, name, syntax, then);
            if (then == MemberNext::Call) {
                Vec<Expr*> args = parse_args();
                e = finish_member_call(e, name, std::move(args), syntax);
                continue;
            }
            if (then == MemberNext::Ends) return r;
            if (then == MemberNext::StaticFn) {
                --pos_;
                Expr* f = qualified_member(e->ty, loc);
                if (!f || f->kind != ExprKind::FuncRef)
                    fatal(loc, "invalid use of member function '{}'", nm);
                check_member_access(e->ty, name, loc);
                r = is_pure(e) ? f : comma(e, f);
            }
            e = r;
        } else if (is(Tok::PlusPlus) || is(Tok::MinusMinus)) {
            e = finish_incdec(e, next().kind == Tok::PlusPlus, true, loc);
        } else {
            return e;
        }
    }
}

Expr* Parser::finish_subscript(Vec<Expr*>& ops, SrcLoc loc) {
    Expr* e = ops[0];
    if (ops.size() == 2) {
        if (w_array_bounds_) [[unlikely]]
            warn_array_bounds(e, ops[1]);
        return index(e, ops[1], loc);
    }
    Expr* u = user_operator("operator[]", ops, loc);
    if (!u) fatal(loc, "no operator[] for '{}'", Types::display(e->ty));
    return u;
}

Expr* Parser::finish_subscript(Expr* e, Expr* i, SrcLoc loc) {
    if (view_on_) [[unlikely]]
        if (Type* t = unref(e->ty);
            t->is_owning())
            note_call(nullptr, "operator[]", e->ty, {i}, loc);
    if (Type* t = unref(e->ty); t->is_string()) ++not_noexcept_;
    if (w_array_bounds_) [[unlikely]]
        warn_array_bounds(e, i);
    bool xv = cxx() && e->kind == ExprKind::Member && e->ty->kind == TypeKind::Array && e->a->ty->is_struct()
        && is_rvalue(e->a);
    const Expr* last = cxx() && e->ty->kind == TypeKind::Array ? comma_last(e) : nullptr;
    bool arr_rv = last && (e->xvalue || (last->kind == ExprKind::Var && last->var->prvalue));
    e = index(e, i, loc);
    if ((xv && (member_moves(e) || e->ty->is_scalar() || e->ty->kind == TypeKind::Array)) || arr_rv) e = as_xvalue(e);
    return e;
}

Expr* Parser::finish_member_ptr(Expr* e, Expr* pm, bool via_ptr, SrcLoc loc) {
    pm = rvalue(pm);
    if (Type* ct = unref(e->ty); via_ptr && (ct->is_class() || (cxx() && pm->ty->is_class()))) {
        if (Expr* u = user_operator("operator->*", {e, pm}, loc)) return u;
    }
    if (Type* ct = via_ptr && e->ty->is_ptr() ? e->ty->base : e->ty;
        pm->kind == ExprKind::Int && !pm->ty->mem_of && pm->ty->is_integer() && ct->is_class()) {
        const Field* at = nullptr;
        for (const Field& f : ct->sd->fields)
            if (f.offset + 1 == u64(pm->ival) && !f.bit_width && !at) at = &f;
        if (at) pm = int_lit(pm->ival, member_ptr_type(ct, at->ty), loc);
    }
    return apply_member_ptr(e, via_ptr, pm, loc);
}

Expr* Parser::finish_call(Expr* e, Vec<Expr*> args, const CallSyntax& syntax) {
    SrcLoc loc = syntax.loc;
    if (e->ty->kind == TypeKind::Void && e->ty->mem_of && e->kind == ExprKind::Comma) {
        Expr *obj = e->a, *pmf = e->b, *pre = nullptr;
        bool fx_obj = has_effects(obj), fx_pmf = has_effects(pmf);
        if (cxx() && (fx_obj || fx_pmf)
            && ((fx_obj && fx_pmf) || any_of(args, [&](Expr* x) { return has_effects(x); }))) {
            Var* to = new_temp(obj->ty, loc);
            Var* tp = new_temp(pmf->ty, loc);
            pre = comma(assign(var_ref(to, loc), obj), assign(var_ref(tp, loc), pmf));
            obj = var_ref(to, loc), pmf = var_ref(tp, loc);
        }
        Vec<Expr*> full{obj};
        full.insert(full.end(), args.begin(), args.end());
        e = call_through_pointer(pmf, e->ty->base, full, loc);
        if (pre) {
            bool lv = e->is_lvalue();
            e = comma(pre, e);
            e->lv_comma = lv;
        }
        return e;
    }
    if (is_function_wrapper(e->ty)) return call_function(e, args, loc);
#if FTLC_CUDA
    if (e->ty->mem_of && !in_runtime())
        fatal(loc, "a pointer to a member is not called by itself: write '(object.*pointer)(...)' or use std::invoke");
#endif
    bool fp = e->ty->kind == TypeKind::Ptr && e->ty->base->kind == TypeKind::Func;
    if (fp || (e->kind == ExprKind::Deref && e->ty->kind == TypeKind::Func)) {
        Type* fty = fp ? e->ty->base : e->ty;
        for (usize i = 0; cxx() && !in_runtime() && i < min(args.size(), fty->params.size()); ++i) {
            if (fty->params[i]->is_ptr()) check_qual_drop(args[i], fty->params[i]);
            check_implicit_conv(args[i], fty->params[i]);
        }
        return call_through_pointer(fp ? e : addr_of(e), fty, args, loc);
    }
    if (e->ty->is_class()) return method_call(e, S_operator_call, args, loc, true);
    if (e->kind != ExprKind::FuncRef && sfinae_fails()) return int_lit(0, int_type, loc);
    if (e->kind != ExprKind::FuncRef && in_pattern_ && is_dependent(e->ty)) return dependent_value_ref(loc);
    if (e->kind != ExprKind::FuncRef) fatal(loc, "called object is not a function");
    Entry fake{EntryKind::Func, syntax.ns_ref ? 0u : 1u, e->fn, syntax.block_ref};
    bool outer = !syntax.block_ref && !block_defaults_.empty();
    if (outer) for (usize i = block_defaults_.size(); i-- > 0;) swap(block_defaults_[i].f->defaults, block_defaults_[i].outer);
    Override sv_out(block_defaults_out_, outer);
    adl_ = syntax.adl;
    adl_sym_ = syntax.adl_sym;
    callee_loc_ = syntax.ns_ref ? e->loc : SrcLoc{};
    const auto& ps = e->fn->ty->params;
    bool c_lib = !cxx() && e->fn->runtime && !in_runtime() && c_stdc_version >= 199901 && !int_conversion_off;
    for (usize i = 0, h = e->fn->hidden; c_lib && i < args.size() && i + h < ps.size(); ++i)
        if (ps[i + h]->kind == TypeKind::Ptr && args[i]->ty->is_arith()) check_implicit_conv(args[i], ps[i + h]);
    e = call_overload_set(&fake, args, nullptr, loc);
    if (outer) for (BlockDefaults& b : block_defaults_) swap(b.f->defaults, b.outer);
    return e;
}

Expr* Parser::finish_arrow(Expr* e, SrcLoc loc) {
    for (int n = 0; e->ty->is_class(); ++n) {
        Expr* p = user_operator("operator->", {e}, loc);
        if (!p && n == 0 && !diag_quiet()) member_access_hint(e, loc, true);
        if (!p) fatal(loc, "no operator-> for '{}'", Types::display(e->ty));
        if (n > 32) fatal(loc, "circular pointer delegation through operator-> of '{}'", Types::display(e->ty));
        e = p;
    }
    return deref(e, loc);
}

Expr* Parser::finish_incdec(Expr* e, bool inc, bool post, SrcLoc loc) {
#if FTLC_CUDA
    if (cxx()) check_read_only(e, inc ? "increment" : "decrement", inc ? Tok::PlusPlus : Tok::MinusMinus);
#else
    if (cxx()) check_read_only(e, inc ? "increment" : "decrement");
#endif
    else c_check_read_only(e, inc ? "increment" : "decrement");
    if (cxx() && !in_runtime() && e->xvalue && e->ty->is_scalar())
        fatal(loc, "lvalue required as {} operand", inc ? "increment" : "decrement");
    if (cxx() && !in_runtime() && Types::unqual(unref(e->ty))->kind == TypeKind::Bool) {
        if (sfinae_fails()) return e;
        fatal(loc, "use of an operand of type 'bool' in 'operator{}' is forbidden{}", inc ? "++" : "--",
              inc ? " in C++17" : "");
    }
    return incdec(e, inc, post, loc);
}

Expr* Parser::finish_pseudo_dtor(Expr* e, bool is_virtual) {
    Expr* d = e->ty->is_class() ? destroy(e, is_virtual) : destroy_any(e);
    return d ? d : cast(e->is_lvalue() ? addr_of(e) : e, void_type);
}

TemplateDef* Parser::member_templates_of(Expr*& obj, u32 name, Vec<TemplateDef*>& tds, SrcLoc loc) {
    TemplateDef* td = nullptr;
    auto own = [&](Type* c) {
        complete_lazy(c);
        lazy_named(c->sd, name);
#if FTLC_CUDA
        return any_of(c->sd->member_templates, [&](TemplateDef* m) {
            return m->name == name && !friend_tmpls_.contains(m);
        });
#else
        return contains(c->sd->member_templates, name, &TemplateDef::name);
#endif
    };
    Function<bool(Type*)> declares = [&](Type* c) {
        if (own(c)) return true;
        for (const BaseSpec& b : c->sd->bases)
            if (b.ty->is_class() && declares(b.ty)) return true;
        return false;
    };
    while (!own(obj->ty)) {
        if (declares_member(obj->ty->sd, name) && !contains(obj->ty->sd->using_members, name)) break;
        const BaseSpec* via = nullptr;
        for (const BaseSpec& b : obj->ty->sd->bases)
            if (!via && b.ty->is_class() && declares(b.ty) && via_using(obj->ty->sd, name, b.ty)) via = &b;
        if (!via) break;
        obj = via->is_virtual ? deref(upcast(addr_of(obj->is_lvalue() ? obj : materialize(obj)), via->ty, true), loc)
                              : base_subobject(obj, *via);
    }
    for (TemplateDef* m : obj->ty->sd->member_templates)
#if FTLC_CUDA
        if (m->name == name && !friend_tmpls_.contains(m)) td = m, tds.push_back(m);
#else
        if (m->name == name) td = m, tds.push_back(m);
#endif
    if (td) using_member_templates(obj->ty, name, tds);
    return td;
}

Expr* Parser::finish_member_template_call(Expr* e, const Vec<TemplateDef*>& tds, const Vec<TArg>& bound,
                                          Vec<Expr*> args, SrcLoc loc) {
    Vec<Expr*> a = args;
    Func* f = member_template_for(tds, a, bound, e, loc);
    if (!f) fatal(loc, "no matching member template");
    if (f->cls && e->ty->is_class() && f->cls->sd != e->ty->sd && !f->is_static)
        e = deref(upcast(addr_of(e), f->cls, true), loc);
    Vec<Expr*> full{e};
    full.insert(full.end(), args.begin(), args.end());
    return call_func(f, full, loc, true);
}

Expr* Parser::finish_member_qualifier(Expr* e, Type* q) {
    qualified_call_ = true;
#if FTLC_CUDA
    if (e->ty->is_struct()) complete_lazy(e->ty);
#endif
    if (q && q->is_class() && q->sd != e->ty->sd && e->ty->is_struct() && is_base_of(q, e->ty, nullptr)) {
        bool prvalue = !e->is_lvalue();
        if (prvalue) e = materialize(e);
        qual_obj_ = e->ty;
        Expr* whole = e;
        e = un(ExprKind::Deref, obj_const(e) ? Types::qual(q, Type::cv_const) : q, upcast(addr_of(e), q, true));
        e->xvalue = prvalue || whole->xvalue || comma_last(whole)->xvalue;
        if (prvalue) qual_prvalue_.insert(e);
        qual_self_ = {e, whole};
    }
    return e;
}

Expr* Parser::finish_lambda_template_call(Expr* e, const Vec<TArg>& given, Vec<Expr*> args, SrcLoc loc) {
    Vec<Expr*> full{e};
    Func* f = instantiate_generic_lambda(e->ty, args, loc, &given, e);
    full.insert(full.end(), args.begin(), args.end());
    return call_func(f, std::move(full), loc);
}

Expr* Parser::finish_member(Expr* e, u32 name, const MemberSyntax& syntax, MemberNext& then) {
    SrcLoc loc = syntax.loc;
    StringView nm = interner().name(name);
    then = MemberNext::Value;
    if (syntax.call && !e->ty->has_declared_members()) {
        then = MemberNext::Call;
        return e;
    }
    if (e->ty->is_owning()) {
        if (name == S_npos)
            if (Expr* m = static_member(e->ty, name, loc)) return has_effects(e) ? comma(e, m) : m;
        if (cxx() && ((nm.starts_with("__") && !in_runtime()) || !owning_member_host(e->ty, name))) {
            suggest_owning_member(e->ty, nm);
            fatal(loc, "no member named '{}' in 'std::{}'", nm, e->ty->is_string() ? "string" : "vector");
        }
        if (cxx()) return soft_error(loc, "non-static member function must be called");
        Vec<Expr*> none;
        return method_call(e, name, none, loc, true);
    }
    bool failed = false;
    bool fields = !e->ty->is_struct() || !branches(e->ty->sd) || !lookup_hides_fields(e->ty, name, loc, &failed, false);
    if (failed) {
        then = MemberNext::Ends;
        return int_lit(0, int_type, loc);
    }
    u32 field_off;
    if (syntax.call && (!fields || !find_field(e->ty, name, &field_off))) {
        if (Expr* sm = static_callable(e->ty, name, loc)) {
            check_member_access(e->ty, name, loc);
            return has_effects(e) ? comma(e, sm) : sm;
        }
        then = MemberNext::Call;
        return e;
    }
    qualified_call_ = false;
    conv_ref_ = 0;
    conv_alias_ = nullptr;
    u32 off;
    const VBase* via = nullptr;
    const Field* fd = fields ? find_field(e->ty, name, &off, &via) : nullptr;
    if (e->ty->is_class() && !e->ty->sd->bases.empty() && lib_base_type(e->ty)
        && lib_lookup(e->ty, name) == LibLookup::Ambiguous
        && ambiguous_member(e->ty, name, {lib_base_type(e->ty), e->ty}, loc)) {
        then = MemberNext::Ends;
        return int_lit(0, int_type, loc);
    }
    if (fd) check_member_access(e->ty, name, loc);
    if (fd && e->ty->sd->bases.size() > 1)
        if (auto amb = ambiguous_field(e->ty, name); amb.first && ambiguous_member(e->ty, name, amb, loc)) {
            then = MemberNext::Ends;
            return int_lit(0, int_type, loc);
        }
    if (fd && via) {
        if (!is_pure(e)) {
            Var* p = new_temp(ptr(e->ty), loc);
            Type* et = e->ty;
            e = un(ExprKind::Deref, et, comma(assign(var_ref(p, loc), addr_of(e)), var_ref(p, loc)));
        }
        e = vbase_lvalue(e, *via);
        off -= via->offset;
    }
    if (!fd) {
        Override as_declared(contract_, nullptr);
        if (Expr* sm = static_member(e->ty, name, loc)) {
            check_member_access(e->ty, name, loc);
            return has_effects(e) ? comma(e, sm) : sm;
        }
        if (cxx() && !syntax.call && e->ty->is_class()) {
            Vec<Func*> ms;
            collect_methods(e->ty, name, ms);
            if (any_of(ms, [](Func* m) { return m->is_static; })) {
                then = MemberNext::StaticFn;
                return e;
            }
        }
        if (sfinae_fails()) {
            then = MemberNext::Ends;
            return int_lit(0, int_type, loc);
        }
        if (!diag_quiet()) suggest_member(e->ty, nm);
        member_entities(e->ty, nm, loc);
        fatal(loc, "no member named '{}' in '{}'", nm, Types::display(Types::unqual(e->ty)));
    }
    return field_of(e, off, fd, e->xvalue || syntax.of_prvalue);
}

Expr* Parser::finish_member_call(Expr* e, u32 name, Vec<Expr*> args, const MemberSyntax& syntax) {
    SrcLoc loc = syntax.loc;
    StringView nm = interner().name(name);
    if (!syntax.explicit_ts->empty()) {
        const auto& explicit_ts = *syntax.explicit_ts;
        for (usize i = 0, k = nm == "emplace" ? 1 : 0; i < explicit_ts.size() && i + k < args.size(); ++i)
            if (Type* t = explicit_ts[i]; t->kind != TypeKind::Ref && !same_type(unref(args[i + k]->ty), t)) {
                Var* tmp = prvalue_temp(t, loc);
                Vec<Expr*> one{args[i + k]};
                Expr* c = t->is_class() ? construct(t, var_ref(tmp, loc), one, loc) : nullptr;
                if (c) temp_dtor(tmp);
                args[i + k] = c ? comma(c, var_ref(tmp, loc)) : convert_arg(args[i + k], t);
            }
    }
    if (!e->ty->is_struct()) {
        Var* p = new_temp(ptr(e->ty), loc);
        Expr* set = assign(var_ref(p, loc), addr_of(e));
        return cast(
            comma(set, assign(deref(var_ref(p, loc), loc), un(ExprKind::LogNot, bool_type, deref(var_ref(p, loc), loc)))),
            void_type
        );
    }
    Expr* r = method_call(e, name, args, loc, true);
    qualified_call_ = false;
    if (cxx() && nm.starts_with("operator")) {
        Expr* c = r;
        while ((c->kind == ExprKind::Deref || c->kind == ExprKind::Comma) && (c->kind == ExprKind::Deref ? c->a : c->b))
            c = c->kind == ExprKind::Deref ? c->a : c->a->kind == ExprKind::Call ? c->a : c->b;
        if (c->kind == ExprKind::Call) c->op_by_name = true;
    }
    return r;
}

bool Parser::rt_plain(const Entry* e) {
#if FTLC_CUDA
    if (e->kind != EntryKind::Template) return false;
#endif
    for (Func* f = static_cast<TemplateDef*>(e->p)->plain; f; f = f->next_overload)
        if (f->runtime) return true;
    return false;
}

const Entry* Parser::udl_set_entry(u32 sym, const Entry* e, Expr* lit, bool char_lit, i64 wide_len, Entry& mate) {
    auto forms = [&](const Entry& x) {
        int m = x.kind == EntryKind::Template ? 8 : 0;
        Func* f0 = x.kind == EntryKind::Func ? static_cast<Func*>(x.p)
            : m                                ? static_cast<TemplateDef*>(x.p)->plain
                                               : nullptr;
        for (Func* f = f0; f; f = f->next_overload) {
            usize np = f->ty->params.size() - f->hidden;
            Type* p0 = np ? unref(f->ty->params[f->hidden]) : nullptr;
            if (!p0) continue;
            m |= np == 2 ? 16 * (p0->kind == TypeKind::Ptr) : p0->kind == TypeKind::Ptr ? 4
                : char_lit && same_type(p0, lit->ty) ? 32 : p0->is_integer() ? (p0->size == 8) : 2;
        }
        return m;
    };
    bool str = lit->kind == ExprKind::Str || wide_len >= 0;
    int first = str ? 16 : char_lit ? 32 : lit->kind == ExprKind::Int ? 1 : 2, then = str ? 8 : char_lit ? 0 : 4 | 8;
    Vec<Entry> set = directive_mates(sym, e);
    if (set.empty() || forms(*e) & first) return e;
    set.insert(set.begin(), *e);
    for (int w : {first, then})
        for (const Entry& x : set)
            if (forms(x) & w) return &x == set.data() ? e : &(mate = Entry(x.kind, 1, x.p, 0));
    return e;
}

Expr* Parser::udl_suffix_slow(Expr* lit, SrcLoc loc, i64 wide_len) {
    if (!cxx() || !is(Tok::Ident)) return lit;
    StringView n = interner().name(peek().sym);
    if (!n.starts_with("operator\"\"")) return lit;
    u32 sym = peek().sym;
    const Token& lt = toks_[pos_ - 1];
    const Entry* e = lookup(next().sym);
    if ((!e || (e->kind != EntryKind::Func && e->kind != EntryKind::Template)
#if FTLC_CUDA
         || !library_header("complex"))
#else
         || !contains(lx_.includes, StringView("complex")))
#endif
        && (lit->kind == ExprKind::Int || lit->kind == ExprKind::Float)) {
        StringView sfx = n.substr(10);
        usize imag = 0, f = 0, other = 0;
        for (char c : sfx) {
            char lc = char(c | 32);
            if (lc == 'i' || lc == 'j') ++imag;
            else if (lc == 'f' && lit->kind == ExprKind::Float) ++f;
            else if (lc == 'l' || (lc == 'u' && lit->kind == ExprKind::Int)) ++other;
            else imag = 2;
        }
        if (imag == 1 && f + other <= 2) {
            f64 im = lit->kind == ExprKind::Int ? f64(lit->ival) : lit->fval;
            return cplx_const(0, f ? f64(f32(im)) : im, f != 0, loc);
        }
    }
    if (!e || (e->kind != EntryKind::Func && e->kind != EntryKind::Template))
        fatal(loc, "unable to find {} literal operator '{}'",
              lt.kind == Tok::StrLit ? "string" : lt.kind == Tok::CharLit ? "character" : "numeric",
              n);
    Vec<Expr*> args;
    bool char_lit = lit->ty->kind == TypeKind::Char || lit->ty->chr;
    Entry mate;
    if (sym < table_.size() && table_[sym].size() > 1 && !e->rt) e = udl_set_entry(sym, e, lit, char_lit, wide_len, mate);
    if ((lit->kind == ExprKind::Int && !char_lit) || lit->kind == ExprKind::Float) {
        bool cooked = false, raw = false;
        Vec<Func*> plains;
        if (e->kind == EntryKind::Func) plains.push_back(static_cast<Func*>(e->p));
        else
            for (TemplateDef* td = static_cast<TemplateDef*>(e->p); td; td = td->next)
                if (td->plain && !contains(plains, td->plain)) plains.push_back(td->plain);
        for (Func* plain : plains)
        for (Func* f = plain; f; f = f->next_overload) {
            Type* p0 = f->ty->params.size() > f->hidden ? f->ty->params[f->hidden] : nullptr;
            if (!p0 || fn_hidden(f)) continue;
            if (p0->kind == TypeKind::Ref && p0->copy_in) p0 = p0->base;
            if (p0->kind == TypeKind::Ptr) raw = true;
            else if (lit->kind == ExprKind::Int ? p0->is_integer() && p0->size == 8 && p0->is_unsigned()
                                                : p0->is_float() || is_sf(p0))
                cooked = true;
        }
        if (!cooked && (e->kind == EntryKind::Template || raw)) {
            char buf[64];
            if (lit->kind == ExprKind::Int)
                std::snprintf(buf, sizeof buf, "%llu", static_cast<unsigned long long>(lit->ival));
            else std::snprintf(buf, sizeof buf, "%.17g", lit->fval);
            String spelling = buf;
            if ((lt.kind == Tok::IntLit || lt.kind == Tok::FloatLit) && lt.spelling) {
                spelling = lx_.strings[lt.spelling - 1];
                StringView sfx = n.substr(10);
                if (spelling.ends_with(sfx)) spelling.resize(spelling.size() - sfx.size());
            }
            if (e->kind == EntryKind::Func) {
                Vec<Expr*> a{str_literal(spelling, loc)};
                return call_overload_set(e, a, nullptr, loc);
            }
            Vec<TArg> chars;
            for (char c : spelling) chars.push_back({nullptr, c}), chars.back().vty = char_type;
            return call_overload_set(e, args, &chars, loc);
        }
        if (!cooked && !in_runtime())
            fatal(loc, "unable to find numeric literal operator '{}'", String(n));
    }
    if ((lit->kind == ExprKind::Str || wide_len >= 0) && e->kind == EntryKind::Template)
        for (TemplateDef* td = static_cast<TemplateDef*>(e->p); td; td = td->next)
            if (Type* ct = td->params.size() == 1 ? nttp_class_type(td, 0) : nullptr) {
                Vec<TArg> targs{{nullptr, 0, nttp_object(ct, lit, loc)}};
                return call_overload_set(e, args, &targs, loc);
            }
    if (wide_len >= 0) args = {decay(lit), int_lit(wide_len, ulong_type, loc)};
    else if (lit->kind == ExprKind::Str)
        args = {lit, int_lit(i64(lx_.strings[lit->ival].size()), ulong_type, loc)};
    else if (lit->kind == ExprKind::Float) {
        SfBits b;
        String sp = lt.kind == Tok::FloatLit && lt.spelling ? lx_.strings[lt.spelling - 1] : String();
        if (sp.ends_with(n.substr(10))) sp.resize(sp.size() - (n.size() - 10));
        if (x87_ld() && !sp.empty() && sf_from_text(sp, sf_formats[0], &b)) args = {sf_const(ld_type(), b, loc)};
        else args = {cast(lit, x87_ld() ? ld_type() : ldouble_type)};
    }
    else if (char_lit)
        args = {lit};
    else
        args = {cast(lit, ullong_type)};
    return call_overload_set(e, args, nullptr, loc);
}

Expr* Parser::number_literal() {
    const Token& t = next();
    SrcLoc loc = t.loc();
    if (t.kind == Tok::IntLit) {
        u64 v = u64(t.ival);
        if ((!t.suffix && v <= 0x7fffffff) || t.suffix == SufNegChar) {
            Expr* e = int_lit(i64(v), int_type, loc);
            return cxx() && is(Tok::Ident) ? udl_suffix(e, loc) : e;
        }
        bool u = t.suffix & SufUnsigned, l = t.suffix & SufLong;
        Type* ty;
        if (!l && !u && v <= 0x7fffffff) ty = int_type;
        else if (!l && (u || (t.suffix & SufRadix)) && v <= 0xffffffff)
            ty = uint_type;
        else if (!u && v <= 0x7fffffffffffffffULL) ty = long_type;
        else ty = ulong_type;
        if (t.suffix & SufLongLong) ty = ty == long_type ? llong_type : ullong_type;
        if ((t.suffix & SufImag) && !cxx() && !(t.suffix & (SufChar16 | SufChar32)))
            return cplx_const(0, f64(v), false, loc);
        if ((t.suffix & SufBitInt) && !cxx() && t.spelling) {
            const String& sp = lx_.strings[t.spelling - 1];
            usize at = 0;
            u64 base = 10;
            if (sp.size() > 1 && sp[0] == '0') {
                char p1 = char(sp[1] | 32);
                base = p1 == 'x' ? 16 : p1 == 'b' ? 2 : 8;
                at = base == 8 ? 1 : 2;
            }
            Vec<u64> limbs{0};
            for (; at < sp.size(); ++at) {
                char ch = sp[at];
                if (ch == '\'') continue;
                u64 carry = u64(ch <= '9' ? ch - '0' : (ch | 32) - 'a' + 10);
                for (u64& l : limbs) {
                    unsigned __int128 w = u128(l) * base + carry;
                    l = u64(w);
                    carry = u64(w >> 64);
                }
                if (carry) limbs.push_back(carry);
            }
            if (limbs.size() > 1) {
                u32 n = u32(limbs.size() * 64) - u32(__builtin_clzll(limbs.back()));
                if (!u) ++n;
                Type* bt = bitint_type(n, u);
                if (fold_wide() && bt->sd && bt->sd->fields.size() >= limbs.size()) {
                    Expr* l = mk(ExprKind::InitList, bt, loc);
                    for (usize i = 0; i < bt->sd->fields.size(); ++i)
                        l->args().push_back(int_lit(i64(i < limbs.size() ? limbs[i] : 0), bt->sd->fields[i].ty, loc));
                    return l;
                }
                Expr* acc = to_i128(int_lit(i64(limbs.back()), ulong_type, loc), bt);
                for (usize i = limbs.size() - 1; i-- > 0;)
                    acc = binary(ExprKind::BitOr, binary(ExprKind::Shl, acc, int_lit(64, int_type, loc), loc),
                                 to_i128(int_lit(i64(limbs[i]), ulong_type, loc), bt), loc);
                return acc;
            }
        }
        if ((t.suffix & SufBitInt) && !cxx()) {
            u32 n = v ? 64 - u32(__builtin_clzll(v)) : 0;
            n = u ? max(n, 1u) : max(n + 1, 2u);
            ty = bitint_type(n, u);
            Expr* x = int_lit(i64(v), n > 64 ? ulong_type : ty, loc);
            return n > 64 ? to_i128(x, ty) : x;
        }
        if ((t.suffix & (SufChar16 | SufChar32)) == (SufChar16 | SufChar32))
            ty = cxx() ? wchar_type : c_wchar_type();
        else if (t.suffix & (SufChar16 | SufChar32))
            ty = t.suffix & SufChar16 ? (cxx() ? char16_type : ushort_type) : (cxx() ? char32_type : uint_type);
        return udl_suffix(int_lit(wrap_int(i64(v), ty), ty, loc), loc);
    }
    bool imag = (t.suffix & SufImag) && !cxx();
    if (t.kind == Tok::FloatLit && ((t.suffix & SufSoft) || ((t.suffix & SufLong) && x87_ld() && !imag))) {
        Type* ty = !(t.suffix & SufSoft) ? ld_type()
            : floatn_type(t.suffix & SufLong ? S__Float128 : t.suffix & SufFloat ? S__Float16 : S___bf16);
        SfBits b;
        if (!t.spelling || !sf_from_text(lx_.strings[t.spelling - 1], sf_format(ty), &b))
            b = sf_from_double(t.fval, sf_format(ty));
        return imag ? cplx_make(cplx_type(ty), sf_const(ty, {}, loc), sf_const(ty, b, loc), loc) : sf_const(ty, b, loc);
    }
    if (t.kind == Tok::FloatLit) {
        Expr* e =
            mk(ExprKind::Float,
               (t.suffix & SufFloat)                ? float_type
                   : (t.suffix & SufLong)           ? ldouble_type
                                                    : double_type,
               loc);
        if (t.suffix & SufFloatN)
            e->ty = (t.suffix & SufFloat) ? float32_type : (t.suffix & SufUnsigned) ? float32x_type : float64_type;
        e->fval = (t.suffix & SufFloat) ? f64(f32(t.fval)) : t.fval;
        if (imag) return cplx_const(0, e->fval, t.suffix & SufFloat, loc);
        return udl_suffix(e, loc);
    }
    if (t.suffix & SufChar8) return udl_suffix(int_lit(t.ival & 255, cxx() ? char8_type : uchar_type, loc), loc);
    return udl_suffix(int_lit(t.ival, cxx() ? char_type : int_type, loc), loc);
}

int Parser::lib_noexcept(const Expr* n) const {
    const Func* f = n->fn;
    if (f->is_noexcept || f->is_ctor || f->method == S_dtor) return -1;
    StringView api = interner().name(f->method ? f->method : f->name);
    api = last_name(api);
    if (api.empty() || api.starts_with("__")) return -1;
    if (usize lt = api.find('<'); lt != StringView::npos) api = api.substr(0, lt);
    StringView cls = f->cls && f->cls->sd ? interner().name(f->cls->sd->name) : StringView();
    auto in = [&](InitList<StringView> names) { return contains(names, api); };
    if (api == "at") return 0;
    if (StringView qn = interner().name(f->name); qn.substr(0, qn.find('<')).contains("filesystem::")
        && (!f->method || in({"operator++", "increment"})))
        return 0;
    if (!f->method) {
        if (in({"max", "min", "minmax", "make_pair", "make_tuple", "stoi", "stol", "stoll", "stoul", "stoull", "stof",
                "stod", "stold", "operator\"\"s"}))
            return 0;
        const Type* a0 = n->args().empty() ? nullptr : n->args()[0]->ty;
        if (a0 && (a0->kind == TypeKind::Ref || a0->kind == TypeKind::Ptr)) a0 = a0->base;
        bool of_class = a0 && a0->is_struct();
        if (in({"begin", "end", "cbegin", "cend", "rbegin", "rend", "crbegin", "crend"}) && of_class) return 0;
        if (api == "get" && !n->args().empty()) {
            const Type* t = n->args()[0]->ty;
            if (t->kind == TypeKind::Ref || t->kind == TypeKind::Ptr) t = t->base;
            if (t && t->is_struct() && t->sd && interner().name(t->sd->name).starts_with("variant<")) return 0;
        }
        return -1;
    }
    if (api == "operator[]"
        && (cls.starts_with("map<") || cls.starts_with("unordered_map<") || cls.starts_with("bitset<")))
        return 0;
    if (api == "operator=") return 0;
    if (api.starts_with("operator")) return -1;
    bool strv = cls.starts_with("basic_string_view") || cls.starts_with("string_view");
    if (in({"find", "rfind", "find_first_of", "find_last_of", "find_first_not_of", "find_last_not_of", "contains",
            "compare", "copy", "substr"}))
        return strv && api != "substr" && api != "copy" && api != "compare" ? 1 : 0;
    if (api == "emplace" && cls.starts_with("optional<")) return -1;
    if (api == "reset" && cls.starts_with("shared_ptr<")) return n->args().size() <= 1 ? 1 : 0;
    if (cls.starts_with("bitset<")) {
        if (in({"set", "reset", "flip"})) return n->args().size() <= 1 ? 1 : 0;
        return in({"count", "size", "none", "any", "all"}) ? 1 : 0;
    }
    return in({"size", "empty", "max_size", "capacity", "length", "begin", "end", "cbegin", "cend", "rbegin",
               "rend", "crbegin", "crend", "data", "c_str", "clear", "swap", "get", "release", "reset",
               "use_count", "unique", "has_value", "index", "valueless_by_exception", "front", "back",
               "bucket_count", "max_bucket_count", "load_factor", "remove_prefix", "remove_suffix", "splice",
               "owner_before", "key_comp", "value_comp", "hash_function", "key_eq", "get_allocator",
               "starts_with", "ends_with", "expired", "lock", "test", "pop_back"})
        ? 1
        : 0;
}

bool Parser::no_throw(Expr* n, bool nothrow_new) {
    if (!n) return true;
    if (n->kind == ExprKind::Call && n->fn) settle_nx(n->fn);
    usize fpi = n->kind == ExprKind::Call && n->fn && n->fn->dispatcher ? n->fn->fp_id : 0;
    const Expr* fp = n->kind == ExprKind::Call && n->fn && n->fn->dispatcher && n->args().size() > fpi
            && n->args()[fpi]->kind == ExprKind::Cast
        ? n->args()[fpi]->a
        : nullptr;
    if (fp && fp->ty->kind == TypeKind::Ptr && fp->ty->base->kind == TypeKind::Func && fp->ty->base->nx) {
    } else if (n->kind == ExprKind::Call && n->fn && n->fn->is_ctor) {
        const Func* c = n->fn;
        if (!c->is_noexcept && (!c->defaulted || c->noexcept_false)) return false;
        if (c->defaulted && !c->is_noexcept && c->cls && c->ty && c->ty->params.size() == c->hidden
            && !nothrow_special(c->cls, 0, true))
            return false;
        if (!c->runtime && c->cls && c->cls->is_struct() && c->cls->sd->dtor && !c->cls->sd->dtor->is_noexcept)
            return false;
        if (c->defaulted && !c->is_noexcept && c->cls && c->ty && c->ty->params.size() == c->hidden + 1u) {
            Type* p = c->ty->params[c->hidden];
            if (p->kind == TypeKind::Ref && unref(p)->is_struct() && unref(p)->sd == c->cls->sd
                && !nothrow_special(c->cls, p->rref ? 2 : 1, true))
                return false;
        }
    } else if (n->kind == ExprKind::Call && n->fn && !n->fn->is_noexcept && (n->fn->defaulted || n->fn->implicit) && n->fn->cls
               && n->fn->method == S_assign && n->fn->ty->params.size() == n->fn->hidden + 1u) {
        Type* p = n->fn->ty->params[n->fn->hidden];
        if (!nothrow_assign(n->fn->cls, p->kind == TypeKind::Ref && p->rref)) return false;
    } else if (n->kind == ExprKind::Call && n->fn && !n->fn->is_noexcept) {
        bool dealloc = interner().name(n->fn->method ? n->fn->method : n->fn->name).starts_with("operator delete");
        if ((!n->fn->runtime && !dealloc) || n->fn->noexcept_false) return false;
        StringView fname = interner().name(n->fn->name);
        if (cxx() && lib_noexcept(n) == 0) return false;
        if (cxx() && fname.starts_with("__ftl_")
            && (fname.contains("bad_") || fname.contains("throw") || fname.ends_with("_range")))
            return false;
        if (fname == "__ftl_str_resize" || fname.starts_with("__ftl_vec_copy_assign")
            || fname.starts_with("__ftl_range_assign"))
            return false;
        const Expr* src = fname == "__ftl_str_copy" && n->args().size() == 2 ? n->args()[1] : nullptr;
        if (src && src->kind == ExprKind::Cast) src = src->a;
        if (src && src->kind == ExprKind::AddrOf && src->a->kind == ExprKind::Var && src->a->var->prvalue)
            return no_throw(src->a, nothrow_new);
        if (owning_may_allocate(n)) return false;
        if (!nothrow_new && (fname == "__ftl_alloc" || fname == "__ftl_alloc_raw" || fname == "aligned_alloc"))
            return false;
    }
    if (n->kind == ExprKind::Cond && n->a && n->a->kind == ExprKind::Call && n->a->fn
        && interner().name(n->a->fn->name) == "__ftl_new_probe")
        return no_throw(n->b, true);
    if (!no_throw(n->a, nothrow_new) || !no_throw(n->b, nothrow_new) || !no_throw(n->third(), nothrow_new)
        || (n->body_stmt() && !no_throw(n->body_stmt())))
        return false;
    for (Expr* k : n->cargs())
        if (!no_throw(k, nothrow_new)) return false;
    return true;
}

bool Parser::no_throw(const Stmt* s) {
    if (!s) return true;
    if (!no_throw(s->expr) || !no_throw(s->step_expr()) || !no_throw(s->init) || !no_throw(s->body)
        || !no_throw(s->else_stmt()))
        return false;
    return std::ranges::all_of(s->clist(), [&](const Stmt* c) { return no_throw(c); });
}

void Parser::warn_deprecated_class(Type* ty, SrcLoc loc) {
    if (!ty->is_struct() || !ty->sd->deprecated || in_runtime() || !warn_on(Warn::Deprecated)
        || diag_in_expansion(loc))
        return;
    StringView n = interner().name(ty->sd->name);
    auto it = class_msg_.find(ty->sd);
    if (it != class_msg_.end())
        warning(Warn::Deprecated, loc, "'{}' is deprecated: {}", n, it->second->c_str());
    else warning(Warn::Deprecated, loc, "'{}' is deprecated", n);
}

Expr* Parser::primary() {
    Tok k = peek().kind;
    if (k == Tok::IntLit || k == Tok::FloatLit || k == Tok::CharLit) return number_literal();
    if (k == Tok::Ident && !cxx() && peek(1).kind != Tok::ColonColon)
        if (Expr* r = primary_c_ident()) return r;
    if (k == Tok::Ident && cxx())
        if (Expr* r = primary_cxx_local()) return r;
    return primary_full();
}

#if FTLC_CUDA
Expr* Parser::indexed_pack() {
    usize at = pos_;
    u32 name = peek().sym;
    int n = param_pack_size(name);
    Type* pack = n < 0 ? value_pack(name) : nullptr;
    if (n < 0 && !(pack && pack->count == Type::unknown_count)) return nullptr;
    next();
    int i = pack_index(pack ? pack->params.size() : usize(n));
    Vec<Token> tk;
    pack_tokens(at, at + 1, i, tk, {{at, pack}});
    return parse_synthetic(tk, false);
}

#endif
Expr* Parser::primary_cxx_local() {
    Tok after = peek(1).kind;
#if FTLC_CUDA
    if (after == Tok::Ellipsis && lex_options.cxx26 && peek(2).kind == Tok::LBrack) [[unlikely]]
        if (Expr* e = indexed_pack()) return e;
#else
    if (lex_options.cxx26 && after == Tok::Ellipsis && peek(2).kind == Tok::LBrack) {
        usize at = pos_;
        u32 name = peek().sym;
        int n = param_pack_size(name);
        Type* pack = n < 0 ? value_pack(name) : nullptr;
        if (n >= 0 || (pack && pack->count == Type::unknown_count)) {
            next();
            int i = pack_index(pack ? pack->params.size() : usize(n));
            Vec<Token> tk;
            pack_tokens(at, at + 1, i, tk, {{at, pack}});
            return parse_synthetic(tk, false);
        }
    }
#endif
    if (after == Tok::ColonColon || after == Tok::Lt || after == Tok::LBrace) return nullptr;
    const Token& id = peek();
    u32 sym = id.sym;
    if (pending(sym)) return nullptr;
    const Entry* e = lookup(sym);
    if (!e) return after == Tok::LParen ? primary_cxx_method_call(sym) : primary_cxx_field(sym);
    if (after == Tok::LParen) return nullptr;
    if (e->kind == EntryKind::EnumConst || (e->kind == EntryKind::Var && e->depth == 0)) {
        auto member_rules = [&] {
            return e->rt
                || (e->depth == 0 ? member_name(sym) || !class_context_settled()
                                  : e->depth < field_init_depth_ || outside_member_fn(e, sym) || enum_hidden(e, sym));
        };
        if (((cur_class_ || friend_class_ || init_class_ || body_class_) && member_rules()) || (name_class(sym) & NameExpr)
            || !range_usings_.empty() || !range_names_.empty()
            || (!range_aliases_.empty() && range_aliases_.contains(sym)) || is_ident(S_bind))
            return nullptr;
        if (verify_memos() && e->depth == 0) [[unlikely]] {
            straight_tok_ = &id;
            return nullptr;
        }
        primary_parens_ = false;
        SrcLoc loc = id.loc();
        Entry ec = *e;
        if (ec.kind == EntryKind::Var) check_declared(sym, &ec, loc);
        next();
        return ec.kind == EntryKind::EnumConst ? enum_const_lit(ec, loc) : var_value(static_cast<Var*>(ec.p), loc);
    }
    if (e->kind != EntryKind::Var || e->depth == 0 || outside_member_fn(e, sym)) return nullptr;
    if (e->rt && (cur_class_ || friend_class_ || init_class_)) return nullptr;
    if (u32 o; e->depth < field_init_depth_ && cur_class_ && this_var_ && find_field(cur_class_, sym, &o))
        return primary_cxx_field(sym);
    SrcLoc loc = id.loc();
    next();
    return var_value(static_cast<Var*>(e->p), loc, e->value);
}

Expr* Parser::primary_c_ident() {
    if (cur_class_ || friend_class_ || init_class_ || body_class_) return nullptr;
    const Token& id = peek();
    u32 sym = id.sym;
    need_decl(sym);
    const Entry* e = lookup_here(sym);
    if (!e) return nullptr;
    SrcLoc loc = id.loc();
    if (e->kind == EntryKind::Func && lib_usings_.empty()) {
        Tok after = peek(1).kind;
        if (after == Tok::Lt) return nullptr;
        if (e->rt && !in_runtime() && rename_pos_ != pos_) [[unlikely]]
            c_undeclared_library_function(static_cast<Func*>(e->p), loc);
        if (after == Tok::LParen && builtin_name(sym)) {
            builtin_std_ = false;
            Expr* b = builtin_call(interner().name(sym), loc);
            builtin_std_ = false;
            if (b) return b;
        }
        return named_fn_ref(static_cast<Func*>(e->p), sym, loc);
    }
    if (e->kind != EntryKind::Var && e->kind != EntryKind::EnumConst) return nullptr;
    next();
    if (e->kind == EntryKind::EnumConst) return enum_const_lit(*e, loc);
    return var_value(static_cast<Var*>(e->p), loc);
}

Expr* Parser::primary_cxx_field(u32 sym) {
    if (!cur_class_ || !this_var_ || (name_class(sym) & NameExpr) || lib_using(sym)) return nullptr;
    if (interner().name(sym).starts_with("__builtin_")) return nullptr;
    u32 off;
    const VBase* via = nullptr;
    if (!find_field(cur_class_, sym, &off, &via)) return nullptr;
    Expr* m = member_of_this(sym, peek().loc());
    next();
    return m;
}

#if FTLC_CUDA
Expr* Parser::field_without_object(Type* cls, const Field& f, u32 off, SrcLoc loc) {
    Expr* e = member(deref(cast(int_lit(0, long_type), ptr(cls)), loc), f, off);
    return f.ty->kind == TypeKind::Ref ? un(ExprKind::Deref, Types::pointee(f.ty), e) : e;
}

#endif
Expr* Parser::unevaluated_field(u32 sym, SrcLoc loc) {
    if (!cxx() || (this_var_ && !unevaluated())) return nullptr;
    for (Type* in : {body_class_ ? body_class_ : cur_class_, fn_ && fn_->cls && unevaluated() ? cur_class_ : nullptr})
        for (Type* bc = in; bc && bc->is_struct() && bc->sd; bc = unevaluated() ? bc->sd->outer : nullptr) {
            u32 off;
            const VBase* via = nullptr;
            const Field* f = find_field(bc, sym, &off, &via);
            if (f && !f->bit_width && !via) {
                if (fn_ && !unevaluated() && !no_exc_check_ && !sfinae_ && !in_template_code()
                    && !in_runtime()) [[unlikely]]
                    fatal(loc, "invalid use of non-static data member '{}::{}'", Types::display(bc),
                          String(interner().name(sym)));
#if FTLC_CUDA
                return field_without_object(bc, *f, off, loc);
#else
                return member(deref(cast(int_lit(0, long_type), ptr(bc)), loc), *f, off);
#endif
            }
        }
    return nullptr;
}

Expr* Parser::primary_cxx_method_call(u32 sym) {
    if (!cur_class_ || !this_var_ || init_class_ || (name_class(sym) & NameExpr) || lib_using(sym)) return nullptr;
    if (interner().name(sym).starts_with("__builtin_")) return nullptr;
    SrcLoc loc = peek().loc();
    if (Expr* m = member_of_this(sym, loc)) {
        next();
        return m;
    }
    if (cur_class_->is_class()) {
        complete_lazy(cur_class_);
        if (any_of(methods_named(cur_class_->sd, sym), [](const Func* m) { return !m->is_ctor && (!m->is_static || m->xobj); })) {
            auto args = call_args();
            return method_call(this_object(loc), sym, args, loc, true);
        }
    }
    Scratch<Func*> cand_buf(func_scratch_);
    Vec<Func*>& cands = cand_buf.v;
    collect_methods(cur_class_, sym, cands);
    bool found = any_of(cands, [](Func* m) { return !m->is_ctor; });
#if FTLC_CUDA
    bool statics = std::ranges::all_of(cands, [](Func* m) { return m->is_ctor || (m->is_static && !m->xobj); });
#else
    bool statics = found && std::ranges::all_of(cands, [](Func* m) { return m->is_static && !m->xobj; });
#endif
    bool member_tmpl = false;
    if (!found || statics) {
        Vec<Type*> todo{cur_class_};
        for (usize i = 0; i < todo.size() && !(member_tmpl && !statics) && i < 256; ++i) {
            Type* c = todo[i];
            for (TemplateDef* td : member_templates_named(c->sd, sym))
                if (!td->is_ctor) member_tmpl = true, statics &= td->is_static && !friend_tmpls_.contains(td);
            for (const BaseSpec& b : c->sd->bases)
                if (b.ty && b.ty->is_struct()) todo.push_back(b.ty);
        }
        if (!found && !member_tmpl && !lib_base_method(cur_class_, sym)) return nullptr;
#if FTLC_CUDA
        statics &= found || member_tmpl;
        if (statics) std::erase_if(cands, [](Func* m) { return m->is_ctor; });
#endif
    }
    auto args = call_args();
    if (statics) {
        if (member_tmpl) add_member_templates(cur_class_, sym, args, cands, false);
        Func* f = pick_overload(cands, args, loc, "member function", sym);
        check_func_access(cur_class_, f, loc);
        return call_func(f, std::move(args), loc);
    }
    return method_call(this_object(loc), sym, args, loc, true);
}

void Parser::static_member_templates(Type* c, u32 name, Vec<TemplateDef*>& tds) {
    for (TemplateDef* m : c->sd->member_templates)
        if (m->name == name && !m->is_class && !m->is_ctor && m->is_static) tds.push_back(m);
}

Expr* Parser::static_fn_ref(Vec<Func*>& cands, Vec<TemplateDef*>& tds, SrcLoc loc) {
    erase_if(cands, [&](Func* f) {
        if (!f->is_static) return true;
        for (TemplateDef* td : tds)
            for (const auto& [k, inst] : td->func_inst)
                if (inst == f) return true;
        return false;
    });
    if (cands.empty()) {
        if (tds.empty() || peek(1).kind == Tok::LParen || peek(1).kind == Tok::Lt) return nullptr;
        next();
        return template_ref(std::move(tds), loc);
    }
    next();
    if (!is(Tok::LParen)) deduce_ret_now(cands[0]);
    Expr* r = fn_ref(cands[0], loc);
    if (cands.size() > 1) overload_refs_[r] = cands;
    if (!tds.empty()) mixed_refs_[r] = std::move(tds);
    return r;
}

#if FTLC_CUDA
void Parser::member_templates_of(Type* c, u32 name, bool static_only, Vec<TemplateDef*>& tds, int depth) {
    lazy_named(c->sd, name);
    for (TemplateDef* m : c->sd->member_templates)
        if (m->name == name && !m->is_class && !m->is_ctor && (m->is_static || !static_only)
            && !friend_tmpls_.contains(m))
            tds.push_back(m);
    if (depth == 16) return;
    for (auto& [n, from] : c->sd->using_from)
        if (n == name && from && from->is_struct()) member_templates_of(from, name, static_only, tds, depth + 1);
    for (usize i = 0; i < c->sd->bases.size() && tds.empty(); ++i)
        if (c->sd->bases[i].ty->is_struct()) member_templates_of(c->sd->bases[i].ty, name, static_only, tds, depth + 1);
}

#endif
Vec<TemplateDef*> Parser::first_base_member_templates(u32 name, bool static_only) {
    Vec<TemplateDef*> tds;
#if FTLC_CUDA
#else
    auto in = [&](auto& self, Type* c, int depth) -> void {
        lazy_named(c->sd, name);
        for (TemplateDef* m : c->sd->member_templates)
            if (m->name == name && !m->is_class && !m->is_ctor && (m->is_static || !static_only)
                && !friend_tmpls_.contains(m))
                tds.push_back(m);
        for (auto& [n, from] : c->sd->using_from)
            if (n == name && from && from->is_struct() && depth < 16) self(self, from, depth + 1);
        for (usize i = 0; i < c->sd->bases.size() && tds.empty() && depth < 16; ++i)
            if (c->sd->bases[i].ty->is_struct()) self(self, c->sd->bases[i].ty, depth + 1);
    };
#endif
    for (Type* c = cur_class_; c && c->is_struct() && tds.empty(); c = static_only ? c->sd->outer : nullptr)
#if FTLC_CUDA
        member_templates_of(c, name, static_only, tds);
#else
        in(in, c, 0);
#endif
    return tds;
}

Expr* Parser::static_member_call(Type* c, u32 name, Vec<Func*>& cands, bool tmpl, Vec<Expr*>& args, SrcLoc loc) {
    if (tmpl) {
        add_member_templates(c, name, args, cands, false);
        keep_static_non_friends(cands);
    }
    return call_func(pick_overload(cands, args, loc, "function", name), args, loc);
}

Expr* Parser::nominated_call(u32 ns, u32 sym, SrcLoc loc) {
    auto fn_entry = [&](const Entry& o, u32 n) {
        return o.depth == 0 && !o.rt && ns_effective(o.ns) == n
            && (o.kind == EntryKind::Func || (o.kind == EntryKind::Template && !static_cast<TemplateDef*>(o.p)->is_class));
    };
    Vec<u32> todo{ns_effective(ns)}, found;
    for (usize i = 0; i < todo.size(); ++i) {
        if (i && any_of(table_[sym], [&](const Entry& o) { return fn_entry(o, todo[i]); })) {
            found.push_back(todo[i]);
            continue;
        }
        for (usize k = 0; k < nss_[todo[i]].usings.size(); ++k)
            if (u32 u = ns_effective(nss_[todo[i]].usings[k]);
                !contains(todo, u) && using_visible(nss_[todo[i]].using_pos[k]))
                todo.push_back(u);
    }
    if (found.size() < 2) return nullptr;
    Vec<Func*> fs;
    Vec<TemplateDef*> tds;
    for (const Entry& o : table_[sym])
        if (any_of(found, [&](u32 n) { return fn_entry(o, n); })) {
            TemplateDef* td = o.kind == EntryKind::Template ? static_cast<TemplateDef*>(o.p) : nullptr;
            if (td) tds.push_back(td);
            for (Func* f = td ? td->plain : static_cast<Func*>(o.p); f; f = f->next_overload)
                if (!contains(fs, f)) fs.push_back(f);
        }
    bool tid = peek(1).kind == Tok::Lt;
    if (tid ? tds.empty() : peek(1).kind != Tok::LParen && fs.empty()) return nullptr;
    if (!tid && peek(1).kind != Tok::LParen) {
        Expr* r = named_fn_ref(fs[0], 0, loc);
        overload_refs_[r] = std::move(fs);
        if (!tds.empty()) mixed_refs_[r] = std::move(tds);
        return r;
    }
    usize at = pos_;
    next();
    Vec<TArg> targs;
    if (tid) targs = parse_template_arg_list(tds[0]), fs.clear();
    if (!is(Tok::LParen)) return pos_ = at, nullptr;
    auto args = parse_args();
    for (TemplateDef* td : tds) add_template_cands(td, args, tid ? &targs : nullptr, fs);
    return call_func(pick_overload(fs, args, loc, "function", sym), args, loc);
}

Expr* Parser::primary_member_paths(const Token& id, const Entry* e, bool qualified, SrcLoc loc) {
    auto call_static = [&](Type* c, Vec<Func*>& cands, bool tmpl) {
        auto args = call_args();
        return static_member_call(c, id.sym, cands, tmpl, args, loc);
    };
    auto static_here = [&](Type* c) {
        Expr* sm = static_member(c, id.sym, loc);
        if (sm) next();
        return sm;
    };
    bool outer_name = !e || outside_member_fn(e, id.sym);
    if (init_class_ && cur_class_ && !qualified && outer_name && peek(1).kind == Tok::LParen) {
        Vec<Func*> cands;
        for (Type* c = init_class_; c && cands.empty(); c = c->sd->outer) collect_methods(c, id.sym, cands);
        keep_static_non_friends(cands);
        if (!cands.empty()) return call_static(nullptr, cands, false);
    }
    ExprKind bin_kind;
    if (cxx() && id.sym == S_operator && !qualified && !(cur_class_ && this_var_) && peek(2).kind == Tok::LParen
        && precedence(peek(1).kind, bin_kind) >= 0 && bin_kind != ExprKind::LogAnd && bin_kind != ExprKind::LogOr
        && bin_kind != ExprKind::Comma) {
        usize at = pos_;
        next();
        operator_name();
        auto args = parse_args();
        if (args.size() == 2) return binary(bin_kind, args[0], args[1], loc);
        pos_ = at;
    }
    if (cxx() && cur_class_ && this_var_ && !qualified && id.sym == S_operator
        && (is_type_start(1) || peek(1).kind == Tok::KwBool)) {
        usize at = pos_;
        next();
        Type* to = conversion_type_id();
        if (is(Tok::LParen)) {
            u32 name = conversion_name(to);
            instantiate_conversion(cur_class_, Types::qual(to, conv_cv_), true);
            auto args = parse_args();
            return method_call(this_object(loc), name, args, loc);
        }
        pos_ = at;
    }
    if (cxx() && cur_class_ && !this_var_ && !qualified && id.sym == S_operator && !is_type_start(1)
        && peek(1).kind != Tok::Ident && peek(1).kind != Tok::StrLit) {
        usize at = pos_;
        next();
        u32 op = operator_name();
        Vec<Func*> cands;
        collect_methods(cur_class_, op, cands);
        erase_if(cands, [](Func* f) { return !f->is_static; });
        bool tmpl = has_member_template_named(cur_class_, op);
        if (is(Tok::LParen) && (!cands.empty() || tmpl)) {
            auto args = parse_args();
            return static_member_call(cur_class_, op, cands, tmpl, args, loc);
        }
        pos_ = at;
    }
    if (cxx() && cur_class_ && this_var_ && !qualified && id.sym == S_operator && !is_type_start(1)
        && peek(1).kind != Tok::Ident) {
        usize at = pos_;
        next();
        u32 op = operator_name();
        if (is(Tok::LParen)) {
            auto args = parse_args();
            return method_call(this_object(loc), op, args, loc);
        }
        Vec<TemplateDef*> tds = is(Tok::Lt) ? first_base_member_templates(op, false) : Vec<TemplateDef*>{};
        if (!tds.empty()) {
            Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
            return call_member_template(tds, bound, this_object(loc), loc);
        }
        pos_ = at;
    }
    bool dep_base_only = e
        && (e->kind == EntryKind::Template
            || (!e->rt && (e->kind == EntryKind::Var || e->kind == EntryKind::Func || e->kind == EntryKind::EnumConst)))
        && cur_class_ && cur_class_->is_struct() && !in_runtime()
        && any_of(cur_class_->sd->bases, [](const BaseSpec& b) { return b.dependent; })
        && (!e->rt || interner().name(id.sym).starts_with("operator"))
        && outside_member_fn(e, id.sym) && only_in_dependent_base(cur_class_, id.sym);
    bool fn_hides_type = e && e->kind == EntryKind::Type && peek(1).kind != Tok::ColonColon && cur_class_
        && cur_class_->is_struct() && cur_class_->sd->nested_named(id.sym) == e->p
        && (any_of(cur_class_->sd->methods, [&](Func* m) { return m->method == id.sym && !m->is_ctor; })
            || (this_var_ && any_of(cur_class_->sd->fields, [&](const Field& f) {
                   return f.name == id.sym;
               })));
    if (cur_class_ && !qualified
        && (outer_name || member_hides_base_type(e, id.sym) || fn_hides_type || enum_hidden(e, id.sym))
        && !lib_using(id.sym) && !dep_base_only) {
        if (Expr* m = member_of_this(id.sym, loc)) {
            next();
            return m;
        }
        if (Expr* m = unevaluated() && peek(1).kind != Tok::LParen ? unevaluated_field(id.sym, loc) : nullptr) {
            next();
            return m;
        }
        if (peek(1).kind == Tok::Lt && this_var_) {
            Vec<TemplateDef*> tds = first_base_member_templates(id.sym, false);
            if (TemplateDef* td = tds.empty() ? nullptr : tds.back()) {
                next();
                Vec<TArg> bound = parse_template_arg_list(td, &tds);
                if (!is(Tok::LParen))
                    if (Expr* r = static_member_template_ref(tds, bound, loc)) return r;
#if FTLC_CUDA
                bool statics = std::ranges::all_of(tds, [](TemplateDef* t) { return t->is_static && !t->xobj; });
#else
                bool statics = !in_runtime() && std::ranges::all_of(tds, [](TemplateDef* t) { return t->is_static; });
#endif
                return call_member_template(tds, bound, statics ? nullptr : this_object(loc), loc);
            }
        }
        if (peek(1).kind == Tok::Lt) {
            Vec<TemplateDef*> tds = first_base_member_templates(id.sym, true);
            if (!tds.empty()) {
                usize at = pos_;
                next();
                Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
                if (is(Tok::LParen)) return call_member_template(tds, bound, nullptr, loc);
                if (Expr* r = static_member_template_ref(tds, bound, loc)) return r;
                pos_ = at;
            }
        }
        if (peek(1).kind == Tok::LParen) {
            Scratch<Func*> cand_buf(func_scratch_);
            Vec<Func*>& cands = cand_buf.v;
            collect_methods(cur_class_, id.sym, cands);
            erase_if(cands, [&](Func* m) { return m->is_ctor || hidden_friend(m); });
            auto named_tmpl = [&](TemplateDef* td) {
                return td->name == id.sym && !td->is_ctor && !friend_tmpls_.contains(td);
            };
#if FTLC_CUDA
            bool member_tmpl = false;
            auto has = [&](Type* c) { return any_of(c->sd->member_templates, named_tmpl); };
#else
            bool member_tmpl = false, static_tmpl = !in_runtime();
            auto has = [&](Type* c) {
                for (TemplateDef* td : c->sd->member_templates) static_tmpl &= !named_tmpl(td) || td->is_static;
                return any_of(c->sd->member_templates, named_tmpl);
            };
#endif
            member_tmpl = class_or_base(cur_class_, has, &member_tmpl) || member_tmpl;
#if FTLC_CUDA
            bool needs_this = this_var_ != nullptr;
            auto is_static = [](const auto* f) { return f->is_static && !f->xobj; };
            if (needs_this && member_tmpl && !in_runtime() && std::ranges::all_of(cands, is_static)) {
                Vec<TemplateDef*> tds = first_base_member_templates(id.sym, false);
                needs_this = tds.empty() || !std::ranges::all_of(tds, is_static);
            }
            if (cands.empty() && member_tmpl && needs_this) {
#else
            if (cands.empty() && member_tmpl && this_var_ && !static_tmpl) {
#endif
                auto args = call_args();
                return method_call(this_object(loc), id.sym, args, loc);
            }
#if FTLC_CUDA
            if (member_tmpl && !needs_this) {
#else
            if (member_tmpl && (!this_var_ || (cands.empty() && static_tmpl))) {
#endif
                auto args = call_args();
                add_member_templates(cur_class_, id.sym, args, cands, false);
                keep_static_non_friends(cands);
                if (cands.empty())
                    fatal(loc, "no matching static member template '{}::{}'", Types::display(cur_class_),
                          String(interner().name(id.sym)));
                Func* f = pick_overload(cands, args, loc, "member function", id.sym);
                return call_func(f, std::move(args), loc);
            }
            if (!cands.empty()
                || (this_var_ && !member_tmpl
                    && lib_base_method(cur_class_, id.sym))) {
                auto args = call_args();
                auto no_object = [](Func* m) { return m->is_static && !m->xobj; };
                bool statics = !member_tmpl && !cands.empty() && std::ranges::all_of(cands, no_object);
                if (this_var_ && !statics) return method_call(this_object(loc), id.sym, args, loc, true);
                Func* f = pick_overload(cands, args, loc, "member function", id.sym);
                check_func_access(cur_class_, f, loc);
                return call_func(f, std::move(args), loc);
            }
        } else if (peek(1).kind != Tok::Lt) {
            Scratch<Func*> cand_buf(func_scratch_);
            Vec<Func*>& cands = cand_buf.v;
            collect_methods(cur_class_, id.sym, cands);
            Vec<TemplateDef*> tds;
            static_member_templates(cur_class_, id.sym, tds);
            if (Expr* r = static_fn_ref(cands, tds, loc)) return r;
        }
    }
    if (friend_class_ && !cur_class_ && !qualified && outer_name
        && !(e && only_in_dependent_base(friend_class_, id.sym))) {
        Vec<Func*> cands;
        collect_methods(friend_class_, id.sym, cands);
        keep_static_non_friends(cands);
        Vec<TemplateDef*> tds;
        if (peek(1).kind == Tok::LParen) static_member_templates(friend_class_, id.sym, tds);
        erase_if(tds, [&](TemplateDef* td) { return friend_tmpls_.contains(td); });
        if ((!cands.empty() || !tds.empty()) && peek(1).kind == Tok::LParen)
            return call_static(friend_class_, cands, !tds.empty());
        if (peek(1).kind == Tok::Lt) {
            Vec<TemplateDef*> mt;
            {
                Override sv(cur_class_, friend_class_);
                mt = first_base_member_templates(id.sym, true);
            }
            if (usize at = pos_; !mt.empty()) {
                next();
                Vec<TArg> bound = parse_template_arg_list(mt[0], &mt);
                if (is(Tok::LParen)) return call_member_template(mt, bound, nullptr, loc);
#if FTLC_CUDA
                if (Expr* r = static_member_template_ref(mt, bound, loc)) return r;
#endif
                pos_ = at;
            }
        }
        if (peek(1).kind != Tok::LParen)
            if (Expr* r = static_fn_ref(cands, tds, loc)) return r;
        if (Expr* sm = static_here(friend_class_)) return sm;
    }
    auto via_local = [&](Type* c) {
        for (Type* t = cur_class_ ? cur_class_ : friend_class_; t && t != c; t = enclosing_class(t))
            if (!t->sd->outer && t->sd->local_in) return true;
        return false;
    };
    if ((cur_class_ || friend_class_ || init_class_) && !qualified && outer_name)
        for (Type* c = init_class_ ? init_class_ : enclosing_class(cur_class_ ? cur_class_ : friend_class_); c;
             c = enclosing_class(c)) {
            Vec<TemplateDef*> tds;
            static_member_templates(c, id.sym, tds);
            if (!tds.empty() && peek(1).kind == Tok::Lt) {
                usize at = pos_;
                next();
                Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
                if (is(Tok::LParen)) return call_member_template(tds, bound, nullptr, loc);
#if FTLC_CUDA
                if (Expr* r = static_member_template_ref(tds, bound, loc)) return r;
#endif
                pos_ = at;
            }
            if (peek(1).kind == Tok::LParen) {
                Vec<Func*> cands;
                collect_methods(c, id.sym, cands);
                keep_static_non_friends(cands);
                if (!cands.empty() || !tds.empty()) return call_static(c, cands, !tds.empty());
            } else if (!e || (e->depth == 0 && via_local(c))) {
                Vec<Func*> cands;
                collect_methods(c, id.sym, cands);
                if (Expr* r = static_fn_ref(cands, tds, loc)) return r;
                if (Expr* sm = static_here(c)) return sm;
            }
        }
    if (body_class_ && !cur_class_ && !qualified && outer_name && peek(1).kind == Tok::Lt)
        for (Type* c = body_class_; c; c = c->sd->outer) {
            Vec<TemplateDef*> tds;
            static_member_templates(c, id.sym, tds);
            if (tds.empty()) continue;
            usize at = pos_;
            next();
            Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
            if (is(Tok::LParen)) {
                auto args = parse_args();
                Vec<Func*> cands;
                for (TemplateDef* td : tds) {
                    Vec<TArg> b = bound;
                    Vec<Expr*> a = args;
                    if (deduce(td, a, b))
                        if (Func* f = instantiate_func(td, b)) cands.push_back(f);
                }
                if (!cands.empty()) return call_func(pick_overload(cands, args, loc, "function", id.sym), args, loc);
                return soft_error(loc, (String("no matching static member template '") + Types::display(c) + "::"
                                        + String(interner().name(id.sym)) + "'").c_str());
            }
            pos_ = at;
            break;
        }
    if (body_class_ && !cur_class_ && !qualified && outer_name && peek(1).kind == Tok::LParen)
        for (Type* c = body_class_; c; c = c->sd->outer) {
            Vec<Func*> cands;
            collect_methods(c, id.sym, cands);
            bool tmpl = false;
            for (TemplateDef* m : c->sd->member_templates)
                tmpl |= m->name == id.sym && !m->is_class && !m->is_ctor && m->is_static;
            keep_static_non_friends(cands);
            if (cands.empty() && !tmpl) continue;
            return call_static(c, cands, tmpl);
        }
    if (body_class_ && !cur_class_ && !qualified && outer_name)
        for (Type* c = body_class_; c; c = c->sd->outer) {
            if (Expr* sm = static_here(c)) return sm;
            Vec<Func*> cands;
            Vec<TemplateDef*> tds;
            if (!e && peek(1).kind != Tok::LParen && peek(1).kind != Tok::Lt) collect_methods(c, id.sym, cands);
            if (Expr* r = cands.empty() ? nullptr : static_fn_ref(cands, tds, loc)) return r;
        }
    return nullptr;
}

Expr* Parser::string_literal(const Token& t, SrcLoc loc) {
    next();
    if (t.suffix & SufWide) {
        const String& u = lx_.strings[t.str];
        prog_.large_strings |= u.size() >= Program::large_string;
        Vec<i64> cps;
        for (const char *p = u.data(), *end = p + u.size(); p < end;) cps.push_back(decode_utf8(p, end));
        if (t.suffix & SufChar16) {
            Vec<i64> units;
            for (i64 cp : cps)
                if (cp >= 0x10000)
                    units.push_back(0xD800 + ((cp - 0x10000) >> 10)), units.push_back(0xDC00 + (cp & 0x3FF));
                else
                    units.push_back(cp);
            cps = std::move(units);
        }
        int w = t.suffix & SufChar16 ? 2 : 4;
        Type* elem = w == 2                     ? (cxx() ? char16_type : ushort_type)
                     : t.suffix & SufChar32 ? (cxx() ? char32_type : uint_type)
                                            : (cxx() ? wchar_type : c_wchar_type());
        Var* g = new_global(
            "__ftl_wstr" + std::to_string(global_serial_++), array(elem, i64(cps.size()) + 1)
        );
        for (usize k = 0; k < cps.size(); ++k)
            for (int b = 0; b < w; ++b) g->data()[k * w + b] = char((cps[k] >> (8 * b)) & 255);
        g->has_init = g->is_const = true;
        g->cv = Var::obj_const;
        return udl_suffix(var_ref(g, loc), loc, i64(cps.size()));
    }
    Type* elem = !(t.suffix & SufStr8) ? char_type : cxx() ? char8_type : c_stdc_version > 201710 ? uchar_type : char_type;
    usize n = lx_.strings[t.str].size();
    prog_.large_strings |= n >= Program::large_string;
    Expr* e = mk(ExprKind::Str, array(elem, i64(n) + 1), loc);
    e->ival = t.str;
    return udl_suffix(e, loc);
}

Expr* Parser::paren_primary(SrcLoc loc) {
    if (peek(1).kind == Tok::LBrace && fn_) {
        next();
        Override self(self_decl_, nullptr);
        Override self_fn(self_decl_fn_, nullptr);
        Override self_depth(self_decl_depth_, 0);
        Stmt* b = mk_stmt(StmtKind::Block, peek().loc());
        expect(Tok::LBrace);
        push_scope();
        int saved_level = stmt_expr_level_;
        Expr* saved_value = stmt_expr_value_;
        usize saved_outer = stmt_expr_outer_mark_;
        Func* saved_fn = stmt_expr_fn_;
        if (saved_level < 0 || saved_fn != fn_)
            stmt_expr_outer_mark_ = stmt_temp_mark_, stmt_expr_fn_ = fn_, stmt_expr_depth_ = depth() - 1;
        stmt_expr_level_ = int(nest_depth_) + 1;
        stmt_expr_value_ = nullptr;
        while (!accept(Tok::RBrace)) {
            if (is(Tok::Eof)) fatal(b->loc, "unterminated statement expression");
            b->list().push_back(statement());
        }
        Expr* tail_value = stmt_expr_value_;
        stmt_expr_level_ = saved_level;
        stmt_expr_outer_mark_ = saved_outer, stmt_expr_fn_ = saved_fn;
        stmt_expr_value_ = saved_value;
        Vec<Stmt*> cleanups;
        emit_destroys(depth() - 1, true, cleanups);
        pop_scope();
        expect(Tok::RParen);
        Expr* r = mk(ExprKind::StmtExpr, void_type, loc);
        r->stmt = b;
        if (tail_value && tail_value->ty->is_struct()) {
            if (!cleanups.empty()) b->list().insert(b->list().end(), cleanups.begin(), cleanups.end());
            return postfix(comma(r, tail_value));
        }
        if (tail_value) {
            r->a = tail_value;
            r->ty = tail_value->ty;
        } else if (!b->list().empty() && b->list().back()->kind == StmtKind::Expr
            && b->list().back()->expr->ty->kind != TypeKind::Void) {
            r->a = rvalue(b->list().back()->expr);
            r->ty = r->a->ty;
            b->list().pop_back();
        }
        if (!cleanups.empty()) {
            if (r->a && !tail_value) {
                Var* t = new_temp(r->a->ty, loc);
                b->list().push_back(expr_stmt(assign(var_ref(t, loc), r->a), loc));
                r->a = var_ref(t, loc);
            }
            b->list().insert(b->list().end(), cleanups.begin(), cleanups.end());
        }
        return postfix(r);
    }
    if (cxx() && (pack_types_ || !pack_names_.empty()) && !no_fold_at_.has(pos_)) {
        int d = 0, angles = 0, targs = 0;
        bool closed_angle = false;
        bool dots = false;
        usize k = pos_ + 1;
        for (; toks_[k].kind != Tok::Eof; ++k) {
            Tok t = toks_[k].kind;
            bool closes_angle = false;
            if (usize e = lambda_tparams_end(k)) k = e - 1;
            else if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) ++d;
            else if (t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) {
                if (d-- == 0) break;
            } else if (t == Tok::Lt && toks_[k - 1].kind == Tok::Ident) {
                ++angles;
#if FTLC_CUDA
                if (d == 0 && names_template(toks_[k - 1].sym)) ++targs;
#else
                if (d == 0 && (names_template(toks_[k - 1].sym) || is_concept_sym(toks_[k - 1].sym))) ++targs;
#endif
            } else if ((t == Tok::Gt || t == Tok::Shr) && angles > 0) {
                angles = max(0, angles - (t == Tok::Shr ? 2 : 1));
                targs = min(targs, angles);
                closes_angle = true;
            } else if (t == Tok::Ellipsis) {
                dots = true;
                Tok p = toks_[k - 1].kind, after = toks_[k + 1].kind;
                if ((p == Tok::Amp || p == Tok::AmpAmp || p == Tok::Star) && after != p && (after == Tok::Gt || after == Tok::Shr || after == Tok::Comma)) continue;
                if (d == 0 && !targs && p != Tok::KwSizeof && p != Tok::Ident && p != Tok::RParen && p != Tok::RBrack
                    && p != Tok::RBrace && p != Tok::KwTypename && p != Tok::KwClass && p != Tok::KwAuto && !closed_angle)
                    return fold_expr(loc);
            }
            closed_angle = closes_angle;
        }
        if (!dots && toks_[k].kind != Tok::Eof) no_fold_at_.mark(pos_, k);
    }
    if (cxx()) {
        usize k = pos_ + 1;
#if FTLC_CUDA
        k += toks_[k].kind == Tok::KwTypename;
        k += toks_[k].kind == Tok::ColonColon;
        if (toks_[k].kind == Tok::Ident) ++k;
#else
        u32 s = toks_[k].sym;
        if (toks_[k].kind == Tok::Ident && toks_[k + 1].kind == Tok::Lt
            && (s == S_static_cast || s == S_dynamic_cast || s == S_const_cast || s == S_reinterpret_cast))
            k = angle_end(k + 1);
        else if (toks_[k].kind == Tok::Ident) ++k;
#endif
        bool member = false;
        while (k)
#if FTLC_CUDA
            if (toks_[k].kind == Tok::Lt && toks_[k - 1].kind == Tok::Ident) {
                k = angle_end(k);
            } else if (toks_[k].kind == Tok::LParen || toks_[k].kind == Tok::LBrack || toks_[k].kind == Tok::LBrace) {
#else
            if (toks_[k].kind == Tok::LParen || toks_[k].kind == Tok::LBrack) {
#endif
                if (usize c = closer(k); toks_[c].kind != Tok::Eof) k = c + 1;
                else break;
#if FTLC_CUDA
            } else if (toks_[k].kind == Tok::ColonColon && toks_[k + 1].kind == Tok::KwTemplate) {
                k += 3;
#endif
            } else if ((toks_[k].kind == Tok::Dot || toks_[k].kind == Tok::Arrow || toks_[k].kind == Tok::ColonColon)
#if FTLC_CUDA
                     && toks_[k + 1].kind == Tok::Ident) {
#else
                     && toks_[k + 1].kind == Tok::Ident)
#endif
                member |= toks_[k].kind != Tok::ColonColon, k += 2;
#if FTLC_CUDA
            } else break;
#else
            else break;
#endif
        if (member && toks_[k].kind == Tok::RParen && toks_[k - 1].kind == Tok::Ident
            && toks_[k + 1].kind == Tok::LParen && k == closer(pos_))
            if (usize e = closer(k + 1); toks_[e].kind == Tok::RParen) return unparenthesized_call(k, k + 1, e);
    }
    if (cxx()) {
        usize k = past_qualifier_ids(pos_ + 1 + (toks_[pos_ + 1].kind == Tok::ColonColon));
        usize n = k;
        if (toks_[k].kind == Tok::Ident && toks_[k + 1].kind == Tok::Lt) {
#if FTLC_CUDA
            usize qe;
            const int q = qual_chain(1, &qe);
            const Entry* te = pos_ + qe == k && q != qual_none ? lookup_q(q, toks_[k].sym) : lookup(toks_[k].sym);
#else
            const Entry* te = lookup(toks_[k].sym);
#endif
            if (te && te->kind == EntryKind::Template && !static_cast<TemplateDef*>(te->p)->is_class)
                if (usize ae = angle_end(k + 1)) n = ae - 1;
        }
        if (toks_[k].kind == Tok::Ident && toks_[n + 1].kind == Tok::RParen
#if FTLC_CUDA
            && toks_[n + 2].kind == Tok::LParen && (!is_type_start(1) || method_of_qualifier(k))) {
#else
            && toks_[n + 2].kind == Tok::LParen && !is_type_start(1)) {
#endif
            if (usize e = closer(n + 2); toks_[e].kind == Tok::RParen) {
                primary_parens_ = true;
                Expr* r = unparenthesized_call(n + 1, n + 2, e);
                return primary_parens_ = false, r;
            }
        }
    }
    next();
    Override gt(no_gt_, false);
    Expr* e = expression();
    expect(Tok::RParen);
    return e;
}

Expr* Parser::adl_call(u32 name, Vec<Expr*>& args, Vec<TArg>* targs, SrcLoc loc) {
    Vec<Func*> cands;
    adl_cands(name, args, nullptr, targs, cands);
    drop_unassociated_friends(cands, args);
    if (cands.empty()) return nullptr;
    Func* f = pick_overload(cands, args, loc, "function", name);
    return call_func(f, std::move(args), loc);
}

#if FTLC_CUDA
Expr* Parser::fn_template_value(TemplateDef* td, Vec<TArg>& targs, bool has_explicit, SrcLoc loc,
                                const Vec<Entry>& beside) {
    Vec<TemplateDef*> tds;
    Vec<Func*> plain;
    auto add = [&](TemplateDef* first, Func* functions) {
        for (TemplateDef* t = first; t && !contains(tds, t); t = t->next) tds.push_back(t);
        for (Func* f = functions; f; f = f->next_overload)
            if (!contains(plain, f) && !fn_hidden(f)) plain.push_back(f);
    };
    add(td, td->plain);
    for (const Entry& o : beside) {
        if (declared_later(o.seq)) continue;
        if (o.kind == EntryKind::Func) add(nullptr, static_cast<Func*>(o.p));
        if (o.kind != EntryKind::Template) continue;
        if (auto* t = static_cast<TemplateDef*>(o.p); !t->is_class && !t->is_var) add(t, t->plain);
    }
    if (view_filter_ && tds.size() > 1) {
        auto of_one_header = [&](const TemplateDef* a, const TemplateDef* b) {
            return a != b && diag_text_line(toks_[a->pos].line) == diag_text_line(toks_[b->pos].line)
                && a->params.size() == b->params.size() && a->sig_params == b->sig_params
                && a->sig_shape == b->sig_shape;
        };
        auto hidden = [&, all = tds](const TemplateDef* t) {
            auto visible = [&](const TemplateDef* o) { return of_one_header(o, t) && !fn_hidden(o, false); };
            if (fn_hidden(t, false)) return fn_hidden(t) || none_of(all, visible);
            const u32 unit = u32(tu_count_);
            return any_of(all, [&](const TemplateDef* o) {
                return of_one_header(o, t) && !fn_hidden(o) && version_seen(o, unit) > version_seen(t, unit);
            });
        };
        if (!std::ranges::all_of(tds, hidden)) erase_if(tds, hidden);
    }
#else
Expr* Parser::fn_template_value(TemplateDef* td, Vec<TArg>& targs, bool has_explicit, SrcLoc loc) {
    while (td->next && template_hidden(td)) td = td->next;
#endif
    if (has_explicit) {
#if FTLC_CUDA
        auto unfit = [&](TemplateDef* t) { return !given_args_fit(t, targs); };
        if (tds.size() > 1 && !std::ranges::all_of(tds, unfit)) erase_if(tds, unfit);
        td = tds[0];
#endif
        Vec<Func*> alts;
#if FTLC_CUDA
        for (TemplateDef* o : Span(tds).subspan(1)) {
            if (o->is_class || o->is_var || targs.size() > o->params.size() || !pointer_args_fit(o, targs)) continue;
#else
        for (TemplateDef* o = td->next; o; o = o->next) {
            if (o->is_class || o->is_var || template_hidden(o) || targs.size() > o->params.size() || !pointer_args_fit(o, targs))
                continue;
#endif
            Func* of = nullptr;
            softly([&] {
                Vec<TArg> oa = targs.size() < o->params.size() || (!o->params.empty() && o->params.back().is_pack)
                    ? template_args(o, targs)
                    : targs;
                return (!o->constraints() || check_constraints(o, oa)) && (of = instantiate_func(o, oa)) != nullptr;
            });
            if (of) alts.push_back(of);
        }
        Func* fi = nullptr;
        Vec<TArg> given = targs;
        bool partial = targs.size() < td->params.size() || (!td->params.empty() && td->params.back().is_pack);
        auto first = [&] {
            if (partial) targs = template_args(td, targs);
            return pointer_args_fit(td, targs) && (!td->constraints() || check_constraints(td, targs))
                && (fi = instantiate_func(td, targs)) != nullptr;
        };
        if (alts.empty() && targs.size() < td->params.size() && !td->params[targs.size()].dflt_pos
            && !td->params[targs.size()].is_pack) {
            Expr* r = template_ref({td}, loc);
            template_ref_args_[r->fn] = targs;
            return r;
        }
        if (alts.empty() ? !first() : !softly(first)) fi = nullptr;
        if (!fi && alts.empty())
            fatal(loc, "no matching specialization of function template '{}'",
                  String(interner().name(td->name)));
        if (fi) alts.insert(alts.begin(), fi);
#if FTLC_CUDA
        if (view_filter_ && alts.size() > 1)
            erase_if(alts, [&, all = alts](Func* f) {
                return any_of(all, [&](Func* g) { return nearer_version(g, f) > 0; });
            });
#endif
        if (alts.size() == 1 && !partial) deduce_ret_now(alts[0]);
        Expr* r = fn_ref(alts[0], loc);
        if (alts.size() > 1) overload_refs_[r] = std::move(alts);
        else if (partial) partial_refs_[r] = std::move(given);
        return r;
    }
#if FTLC_CUDA
    if (plain.empty()) return template_ref(tds, loc);
    Expr* r = fn_ref(td->plain ? td->plain : plain[0], loc);
    if (!beside.empty()) overload_refs_[r] = std::move(plain);
#else
    Vec<TemplateDef*> tds;
    for (TemplateDef* t = td; t; t = t->next)
        if (t == td || !template_hidden(t)) tds.push_back(t);
    if (!td->plain) return template_ref(tds, loc);
    Expr* r = fn_ref(td->plain, loc);
#endif
    mixed_refs_[r] = std::move(tds);
    return r;
}

#if FTLC_CUDA
Expr* Parser::fn_ref_in_view(Func* f, SrcLoc loc) {
    Vec<Func*> all, seen;
    for (Func* g = f; g; g = g->next_overload) all.push_back(g);
    std::ranges::copy_if(all, std::back_inserter(seen), [&](Func* g) { return !fn_hidden(g); });
    if (view_filter_ && seen.size() > 1)
        erase_if(seen, [&, all = seen](Func* g) {
            return any_of(all, [&](Func* o) {
                return o != g && same_signature(o->ty, g->ty) && nearer_version(o, g) > 0;
            });
        });
    const bool part = !seen.empty() && seen.size() < all.size();
    Expr* r = mk(ExprKind::FuncRef, part ? seen[0]->ty : f->ty, loc);
    r->fn = part ? seen[0] : f;
    if (part) overload_refs_[r] = std::move(seen);
    return r;
}

Expr* Parser::c_math_ref(Func* first, SrcLoc loc) {
    Func* found = nullptr;
    for (Func* f = first; f; f = f->next_overload)
        if (!f->runtime) return nullptr;
        else if (!found && in_c_math(interner().name(f->name), f)) found = f;
    if (!found) return nullptr;
    Expr* r = fn_ref(found, loc);
    overload_refs_[r] = {found};
    return r;
}

#endif
Expr* Parser::named_fn_ref(Func* f, u32 adl_sym, SrcLoc loc) {
    next();
    if (!is(Tok::LParen)) deduce_ret_now(f);
    Expr* r = fn_ref(f, loc);
#if FTLC_CUDA
    named_fn(r->fn);
#else
    named_fn(f);
#endif
    if (adl_sym) adl_ref_ = r, adl_sym_ = adl_sym;
    return r;
}

Expr* Parser::var_value(Var* v, SrcLoc loc, i64 entry_value) {
    auto address_of = [&] {
        usize b = pos_ - 1;
        while (b > 0 && toks_[b - 1].kind == Tok::LParen) --b;
        return b > 0 && b == amp_pos_ && toks_[b - 1].kind == Tok::Amp;
    };
    if (v->header_static == 2 || v->name == sym_placeholder_) [[unlikely]]
        v = var_value_rare(v, loc);
    if (v->const_init) {
        if (!address_of()) return folded_const(v, loc);
        if (lambdas_.empty() && !v->global && !v->nttp && fn_ && fn_->cls && fn_->cls->is_struct()
            && fn_->cls->sd->is_closure && !unevaluated() && !in_runtime() && !contains(fn_->locals, v)) [[unlikely]]
            fatal(loc, "'{}' is not captured", String(interner().name(v->name)));
    }
    if (in_contract()) [[unlikely]] return contract_var(v, loc);
    Expr* r = use_var(v, loc);
    if (entry_value == ref_nttp_const && r->kind == ExprKind::Var) r->ty = Types::qual(r->ty, r->ty->cv | Type::cv_const);
    return r;
}

Var* Parser::var_value_rare(Var* v, SrcLoc loc) {
    if (v->header_static == 2) v = header_static_pick(v);
    if (v->name != sym_placeholder_ || !cxx()) return v;
    if (const auto& st = table_[v->name]; st.size() > 1 && st.back().kind == EntryKind::Var
        && st[st.size() - 2].kind == EntryKind::Var && st[st.size() - 2].depth == st.back().depth && st.back().depth > 0)
        fatal(loc, "reference to '_' is ambiguous");
    return v;
}

Type* Parser::name_angle_type() {
    next(), next();
    Type* t = type_name();
    close_angle();
    return t;
}

i64 Parser::template_int_arg() {
    Override sv(no_gt_, true);
    return const_int(conditional());
}

Expr* Parser::concept_id_expr(SrcLoc loc) {
    tree_lossy_ = true;
    u32 sym = next().sym;
    ConceptDef* cd = concept_named(sym, pos_ - 1);
    Vec<TArg> args = parse_template_arg_list(cd->td);
#if FTLC_CUDA
    if (args.size() < cd->td->params.size() && !any_dependent(args)) args = template_args(cd->td, args);
#endif
    return int_lit(any_dependent(args) ? 1 : eval_concept(cd, std::move(args)), bool_type, loc);
}

#if FTLC_CUDA
static bool std_algorithm(u32 name) {
    static const StringView names[] = {
        "sort", "stable_sort", "partial_sort", "nth_element", "lower_bound", "upper_bound", "equal_range",
        "binary_search", "unique", "unique_copy", "find", "find_if", "find_if_not", "find_end", "adjacent_find",
        "search", "mismatch", "equal", "is_permutation", "lexicographical_compare", "includes", "partition",
        "stable_partition", "partition_point", "max_element", "min_element", "minmax_element", "is_sorted",
        "is_sorted_until", "is_heap", "is_heap_until", "make_heap", "push_heap", "pop_heap", "sort_heap", "merge",
        "inplace_merge", "copy_n", "copy_if", "copy_backward", "move_backward", "fill_n", "generate_n", "transform",
        "for_each", "count_if", "any_of", "all_of", "none_of", "remove", "remove_if", "replace_if", "reverse",
        "rotate", "swap_ranges", "accumulate", "reduce", "transform_reduce", "inner_product", "partial_sum",
        "distance", "advance"};
    static const UnorderedSet<u32> syms = [] {
        UnorderedSet<u32> r;
        for (StringView n : names) r.insert(interner().intern(n));
        return r;
    }();
    return syms.contains(name);
}

#endif
Expr* Parser::primary_full() {
    usize memo_at = SIZE_MAX;
    u32 memo_sym = 0;
    const Entry* memo_e = nullptr;
    auto memo_lookup = [&](u32 sym) {
        if (memo_at != pos_ || memo_sym != sym || type_lookup_) {
            memo_e = lookup_q(qual_none, sym);
            memo_at = type_lookup_ ? SIZE_MAX : pos_;
            memo_sym = sym;
        }
        return memo_e;
    };
    bool std_temp = false;
    bool pre_qualified = false;
    int pre_ns = qual_none;
    usize q0_start = pos_;
    const Token& t = peek();
    SrcLoc loc = t.loc();
    const bool plain = cxx() && t.kind == Tok::Ident && t.sym >= S_known_end && peek(1).kind != Tok::ColonColon;
    if (cxx() && (plain ? peek(1).kind == Tok::Lt
                        : t.kind == Tok::Ident || (t.kind == Tok::ColonColon && peek(1).kind == Tok::Ident))
        && !concept_defs_.empty()) {
        if (is_ident(S_requires) && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace))
            return requires_expr(loc);
        usize g = t.kind == Tok::ColonColon, k = g;
        while (peek(k).kind == Tok::Ident && peek(k + 1).kind == Tok::ColonColon) k += 2;
        if (peek(k + 1).kind == Tok::Lt && peek(k).kind == Tok::Ident && is_concept_sym(peek(k).sym)
            && concept_id_at(g)) {
            pos_ += k;
            return concept_id_expr(loc);
        }
    }
    switch (t.kind) {
        case Tok::StrLit: return string_literal(t, loc);
        case Tok::EmbedLit: {
            next();
            usize n = lx_.strings[t.str].size();
            prog_.large_strings |= n >= Program::large_string;
            Expr* e = mk(ExprKind::Str, array(char_type, i64(n)), loc);
            e->ival = t.str;
            return e;
        }
        case Tok::KwTrue: next(); return int_lit(1, bool_type, loc);
        case Tok::KwFalse: next(); return int_lit(0, bool_type, loc);
        case Tok::KwNullptr: next(); return int_lit(0, nullptr_type, loc);
        case Tok::LBrack:
#if FTLC_CUDA
            if (cxx() || lx_.openmp) return lambda(loc);
#else
            if (cxx()) return lambda(loc);
#endif
            break;
        case Tok::LParen: return paren_primary(loc);
        case Tok::ColonColon: break;
        case Tok::Ident:
            if (cxx() && !plain && is_ident(S_decltype) && peek(1).kind == Tok::LParen) {
                if (toks_[closer(pos_ + 1) + 1].kind == Tok::ColonColon) {
                    usize save = pos_;
                    next();
                    next();
                    ++decltype_depth_;
                    usize tmark = temps_.size();
                    Type* ct = expression()->ty;
                    if (temps_.size() > tmark) temps_.resize(tmark);
                    --decltype_depth_;
                    expect(Tok::RParen);
                    expect(Tok::ColonColon);
                    ct = Types::unqual(ct->kind == TypeKind::Ref ? ct->base : ct);
                    if (ct->is_struct() || ct->is_enum)
                        if (Expr* q = qualified_member(ct, loc)) return q;
                    pos_ = save;
                }
            }
            if (cxx() && !plain) {
                usize q0 = pos_;
                pre_ns = skip_qualifiers();
                pre_qualified = pos_ != q0;
                q0_start = q0;
            }
            std_temp = cxx() && !plain && expr_name_at0()
                && (((is_int128_name(interner().name(peek().sym)) || is_floatn_sym(peek().sym))
                        && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace))
                    || (is_function_wrapper_name(interner().name(peek().sym)) && peek(1).kind == Tok::Lt)
                    || (pre_ns == qual_std && interner().name(peek().sym) == "function"
                        && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)))
                && !lookup_q(pre_ns, peek().sym)
                && !(cur_class_ && pre_ns != -2 && class_member_named(cur_class_, peek().sym));
            if (!std_temp) {
                const Entry* te = cxx() && pre_ns == -1
                        && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)
                    ? memo_lookup(peek().sym)
                    : nullptr;
                if (!te || te->kind != EntryKind::Type
                    || !static_cast<Type*>(te->p)->is_owning()
                    || (cur_class_ && class_member_named(cur_class_, peek().sym)))
                    break;
            }
            [[fallthrough]];
        default:
            if (cxx() && t.kind == Tok::KwAuto && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)) {
                next();
                Tok close = is(Tok::LParen) ? Tok::RParen : Tok::RBrace;
                next();
                Vec<Expr*> es;
                if (!is(close) && !expand_pack(es)) es.push_back(assignment());
                expect(close);
                if (es.size() != 1) return soft_error(loc, "auto(x) / auto{x} takes exactly one expression");
                return finish_decay_copy(es[0], loc);
            }
            if (std_temp || is_type_start(0)) {
                SrcLoc name_at = peek().loc();
#if FTLC_CUDA
                DeclSpec spec = decl_spec();
                Type* ty = spec.ty;
#else
                Type* ty = decl_spec().ty;
#endif
                if (is(Tok::LParen)) warn_deprecated_class(ty, name_at);
                if (ty->is_owning() && is(Tok::ColonColon) && cxx() && cur_class_ && this_var_) {
                    usize at = pos_;
                    next();
                    if (Expr* q = qualified_member(ty, loc)) return q;
                    pos_ = at;
                }
                if (Expr* sw = vector_static_swap(ty, loc)) return sw;
                if (ty->is_owning() || is_ctad_placeholder(ty))
                    return lib_functional_cast(ty, loc);
                if (is_fn_ctad(ty)) {
                    Vec<Expr*> args;
                    Expr* list = is(Tok::LBrace) ? initializer() : nullptr;
                    if (!list) args = parse_args();
                    ty = fn_ctad(list, args, loc);
                    Var* tmp = owned_temp(ty, loc);
                    return comma(init_function(var_ref(tmp, loc), list ? list->args()[0] : args[0], loc), var_ref(tmp, loc));
                }
                if (cxx() && ty->is_class() && (is(Tok::LParen) || is(Tok::LBrace))) {
                    Vec<Expr*> args;
                    Expr* list = nullptr;
                    if (is(Tok::LBrace)) {
                        list = initializer();
                        args = list->args();
                    } else {
                        args = parse_args();
                    }
#if FTLC_CUDA
                    return finish_class_cast(ty, args, list, spec.is_const, loc);
#else
                    if (Expr* p = same_class_prvalue(ty, args, list != nullptr)) return p;
                    Var* tmp = prvalue_temp(ty, loc);
                    last_ctor_ = nullptr;
                    Expr* c = list ? list_init(ty, var_ref(tmp, loc), list, loc)
                                   : construct(ty, var_ref(tmp, loc), args, loc);
                    temp_ctor_access(ty, loc);
                    if (!c) c = aggregate_init(var_ref(tmp, loc), list ? list : paren_list(args, loc));
                    temp_dtor(tmp);
                    return comma(c, var_ref(tmp, loc));
#endif
                }
#if FTLC_CUDA
                if (cxx() && is(Tok::LBrace) && (ty->is_scalar() || ty->kind == TypeKind::Ref)) {
#else
                if (cxx() && is(Tok::LBrace) && ty->is_scalar()) {
#endif
                    return scalar_list_cast(ty, initializer(), loc);
                }
                if (in_pattern_ && ty->kind == TypeKind::Dep
                    && (is(Tok::LBrace)
                        || (is(Tok::LParen) && peek(1).kind != Tok::RParen
                            && !(is_type_start(1) && !starts_with_functional_cast(1))))) {
                    is(Tok::LParen) ? skip_parens() : skip_braces();
                    return dependent_value_ref(loc);
                }
                return scalar_functional_cast(ty, parse_args(), loc);
            }
            fatal(loc, "expected an expression but found '{}'", token_name(t.kind));
    }
    usize qual_start = pos_;
    int qns = plain ? qual_none : skip_qualifiers(pre_qualified ? pre_ns : qual_none);
    if (!plain && pos_ == qual_start && is(Tok::ColonColon)) next();
    if (cxx() && !plain && peek(1).kind == Tok::LParen && is_ordering_name(peek(), qns)) {
        Type* ot = ordering_named(interner().name(peek().sym));
        next();
        next();
        Expr* x = assignment();
        expect(Tok::RParen);
        return cast(rvalue(x), ot);
    }
    if (cxx() && !plain && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident) {
        Type* ot = is_ordering_name(peek(), qns) ? ordering_named(interner().name(peek().sym)) : nullptr;
        if (!ot && peek().kind == Tok::Ident)
            if (Type* a = typedef_named(peek().sym); a && ordering_kind(a) >= 0) ot = a;
        if (ot) {
            StringView m = interner().name(peek(2).sym);
            pos_ += 3;
            i64 v = m == "less" ? -1 : m == "greater" ? 1 : m == "unordered" ? 2 : 0;
            return int_lit(v, ot, loc);
        }
    }
    if (qns == qual_none) qns = pre_ns;
    if ((!range_usings_.empty() || !range_names_.empty()) && pos_ == qual_start) {
        range_using_rename();
        if (rename_pos_ == pos_ && is_concept_sym(peek().sym) && peek(1).kind == Tok::Lt) {
            return concept_id_expr(loc);
        }
    }
    if (cxx() && !plain && peek().kind == Tok::Ident
        && (is_ident(S_views) || is_ident(S_ranges)
            || (!range_aliases_.empty() && range_aliases_.contains(peek().sym)))
        && (!lookup(peek().sym) || lookup(peek().sym)->kind == EntryKind::Var
            || (lookup(peek().sym)->kind == EntryKind::Namespace
                && std_child_ns(u32(lookup(peek().sym)->value)))
            || (qns == qual_std && !range_aliases_.contains(peek().sym)))
        && peek(1).kind == Tok::ColonColon) {
        String prefix = range_aliases_.contains(peek().sym) ? range_aliases_[peek().sym]
            : is_ident(S_views)                             ? "__views_"
                                                            : "__ranges_";
        usize k = 2;
        if (prefix == "__ranges_" && is_ident(S_views, 2)
            && peek(3).kind == Tok::ColonColon) {
            prefix = "__views_";
            k = 4;
        }
        if (prefix == "__ranges_" && is_ident(S_to, k) && peek(k + 1).kind == Tok::Lt) {
            usize j = k + 2;
            if (is_ident(S_std, j) && peek(j + 1).kind == Tok::ColonColon) j += 2;
            if (peek(j).kind == Tok::Ident && peek(j + 1).kind == Tok::Gt) {
                u32 tt = interner().intern("__ranges_to_" + String(interner().name(peek(j).sym)));
                if (lookup(tt)) {
                    Token t = peek(k);
                    pos_ += j + 1;
                    rename_here(t, tt);
                    k = 0;
                }
            }
        }
        if (k) ranges_rename();
        if (qns != qual_none) qns = qual_std;
        if (rename_pos_ == pos_ && is_concept_sym(peek().sym) && peek(1).kind == Tok::Lt) {
            return concept_id_expr(loc);
        }
    }
    if (peek().kind == Tok::Ident && !memo_lookup(peek().sym)) {
        StringView n = interner().name(peek().sym);
        if (Expr* r = floatn_call(n, loc)) return r;
        if (n.starts_with("__builtin_") && n.size() > 10) {
            StringView m = n.substr(10);
            if (m == "memcpy_inline" || m == "memset_inline") m = m.substr(0, 6);
            u32 mapped = interner().intern(String(m));
            const Entry* me = lookup(mapped);
            Vec<Func*> mine;
            bool global = cxx() && !in_runtime()
                && ((me && !me->rt
                     && (me->ns || me->depth || (me->kind == EntryKind::Func && static_cast<const Func*>(me->p)->ns)))
                    || (cur_class_ && cur_class_->is_struct()
                        && (collect_methods(cur_class_, mapped, mine), !mine.empty())));
            if (global) me = lookup_q(qual_std, mapped);
            bool skip = m == "syscall" || m == "setjmp" || m == "longjmp" || is_inf_nan_name(m);
            bool own = false, lib = false;
            if (me && !me->rt && me->kind == EntryKind::Func)
                for (const Func* f = static_cast<const Func*>(me->p); f; f = f->next_overload)
                    own = own || f->body || f->def_loc.line || f == fn_, lib = lib || f->runtime;
            if (m == "isinf" && !cxx() && peek(1).kind == Tok::LParen && !in_runtime())
                if (Expr* r = own_fp_class_builtin(m, loc)) return r;
            if ((m == "isinf" || m == "isnan" || m == "isfinite" || m == "signbit") && peek(1).kind == Tok::LParen && me
                && me->kind == EntryKind::Func && fn_ && !in_runtime())
                for (const Func* f = static_cast<const Func*>(me->p); f; f = f->next_overload)
                    if (f->body || f->def_loc.line || f == fn_) {
                        if (Expr* r = own_fp_class_builtin(m, loc)) return r;
                        break;
                    }
            if (!me && cxx() && peek(1).kind == Tok::LParen)
                if (Expr* r = complex_builtin(m, loc)) return r;
#if FTLC_CUDA
            if (Cuda::on() && (own || global) && (m == "fmax" || m == "fmin") && peek(1).kind == Tok::LParen) {
                rename_here(peek(), mapped);
                builtin_std_ = true;
                if (Expr* r = builtin_call(m, loc)) return r;
            }
#endif
            bool mm = global && (m == "fmin" || m == "fmax");
            if ((own || global) && !mm && !skip && peek(1).kind == Tok::LParen)
                if (Func* rf = runtime_func(m)) {
                    ++pos_;
                    return fn_ref(rf, loc);
                }
            bool by_name = m == "abs" || m == "fabs" || m == "labs" || m == "llabs" || m == "sqrt" || m == "fmax"
                        || m == "fmin" || m == "printf" || m == "fabsf" || m == "sqrtf";
            if (skip || (own && !lib && !by_name)) {
#if FTLC_CUDA
            } else if ((me && (me->kind == EntryKind::Func || (cxx() && me->depth == 0 && rt_plain(me))))
#else
            } else if ((me && (me->kind == EntryKind::Func || (cxx() && me->kind == EntryKind::Template && me->depth == 0 && rt_plain(me))))
#endif
                       || own || by_name) {
                rename_here(peek(), mapped);
                if (global && me && !mm) qns = qual_std;
                else if (global && peek(1).kind == Tok::LParen && builtin_name(mapped)) {
                    builtin_std_ = true;
                    if (Expr* b = builtin_call(m, loc)) return b;
                    if (mm) qns = qual_std;
                }
            }
        }
    }
    bool qualified = pos_ != qual_start || pre_qualified;
    bool adl = !qualified && !exchange(primary_parens_, false);
#if FTLC_CUDA
    if (adl && peek(1).kind == Tok::LParen && in_runtime() && !cur_ns_ && std_algorithm(peek().sym)) adl = false;
#endif
    auto no_member_op = [&] {
        usize at = pos_;
        next();
        u32 op = operator_name();
        pos_ = at;
        Vec<Func*> cands;
        collect_methods(cur_class_, op, cands);
        if (cur_class_->is_struct() && op != S_assign && only_in_dependent_base(cur_class_, op)) return true;
        return cur_class_->is_struct() && op != S_assign && cands.empty() && !has_member_template_named(cur_class_, op)
            && !lib_base_method(cur_class_, op)
            && none_of(cur_class_->sd->bases, [](const BaseSpec& b) { return b.dependent; });
    };
    if (cxx() && is_ident(S_operator) && peek(1).kind == Tok::LBrack && peek(2).kind == Tok::RBrack && peek(3).kind == Tok::LParen
        && !qualified && cur_class_ && this_var_ && cur_class_->is_struct() && lib_base_type(cur_class_)
        && !class_declares(cur_class_, interner().intern("operator[]")))
        if (Expr* base = lib_subobject(this_object(loc))) {
            pos_ += 4;
            Expr* at = expression();
            expect(Tok::RParen);
            return index(base, at, loc);
        }
    if (cxx() && !plain && is_ident(S_operator) && !is_type_start(1) && peek(1).kind != Tok::Ident
        && peek(1).kind != Tok::StrLit && (qualified || !cur_class_ || !this_var_ || no_member_op()))
        if (Expr* r = operator_by_name(qns, loc)) return r;
    if (cxx() && !plain && is_ident(S_operator) && peek(1).kind == Tok::StrLit
        && (peek(2).kind == Tok::Ident || peek(2).kind == Tok::KwIf))
        operator_by_name(qns, loc);
    if (cxx() && !plain && is_ident(S_operator)) memo_at = SIZE_MAX;
    const Token& id = peek();
    if (qualified && id.kind != Tok::Ident)
        fatal(id.loc(), "expected a name after '::' but found '{}'", token_name(id.kind));
    if (cxx() && !plain && is_ident(S_bind) && (qns == qual_std || !qualified))
        std_bind_rename(qns), memo_at = SIZE_MAX;
#if FTLC_CUDA
    if (qns == qual_std && peek(1).kind == Tok::LParen && Cuda::device() && interner().name(id.sym) == "printf")
        toks_[pos_].sym = interner().intern("__ftl_device_printf"), memo_at = SIZE_MAX;
#endif
    StringView name = interner().name(id.sym);
#if FTLC_CUDA
    bool late = false;
#endif
    const Entry* e = qns == qual_none ? memo_lookup(id.sym) : lookup_q(qns, id.sym);
    if (!e && qns >= 0 && ns_lib_funcs_.contains(u64(qns) << 32 | id.sym)) qns = qual_std, e = lookup_q(qns, id.sym);
#if !FTLC_CUDA
    if (cxx() && adl && e && e->kind == EntryKind::Var && peek(1).kind == Tok::LParen && declared_late(id.sym, e, true))
        e = nullptr, memo_at = SIZE_MAX;
#endif
#if FTLC_CUDA
    const bool can_be_function = e && (e->kind == EntryKind::Var || e->kind == EntryKind::Func
                                       || (e->kind == EntryKind::Template && !in_pattern_
                                           && !static_cast<TemplateDef*>(e->p)->is_class));
    if (cxx() && adl && can_be_function && peek(1).kind == Tok::LParen && declared_late(id.sym, e, true))
        e = nullptr, late = true, memo_at = SIZE_MAX;
#endif
    if (cxx() && !qualified && e && e->depth == 0 && body_class_ && !this_var_ && body_class_->is_struct()
        && id.kind == Tok::Ident && peek(1).kind != Tok::LParen && peek(1).kind != Tok::ColonColon)
        for (const Field& f : body_class_->sd->fields)
            if (f.name == id.sym && !f.bit_width) {
                next();
#if FTLC_CUDA
                return field_without_object(body_class_, f, f.offset, loc);
#else
                return member(deref(cast(int_lit(0, long_type), ptr(body_class_)), loc), f);
#endif
            }
    if (qualified && e && e->depth > 0) {
        e = nullptr;
        if (id.sym < table_.size())
            for (const Entry& x : table_[id.sym])
                if (x.depth == 0) e = &x;
    }
    if (cxx() && e && peek(1).kind == Tok::ColonColon
        && (e->kind == EntryKind::Var || e->kind == EntryKind::Func || e->kind == EntryKind::EnumConst)) {
        type_lookup_ = true;
        const Entry* t = lookup_q(qns, id.sym);
        type_lookup_ = false;
        if (t && (t->kind == EntryKind::Type || t->kind == EntryKind::Template)) e = t;
    }
    Entry e_copy{};
    if (e) {
        e_copy = *e;
        e = &e_copy;
        if (qns == qual_std && e->kind == EntryKind::Func && static_cast<Func*>(e->p)->hides_rt) [[unlikely]] {
            Func* f = static_cast<Func*>(e->p);
            while (f && !f->runtime) f = f->next_overload;
            if (f) e_copy.p = f, e_copy.rt = true;
        }
    }

    bool type_qual = cxx() && peek(1).kind == Tok::ColonColon && e
        && (e->kind == EntryKind::Type || e->kind == EntryKind::Template) && cur_class_ && cur_class_->is_struct()
        && !cur_class_->sd->nested_named(id.sym);
    bool in_class = cur_class_ || friend_class_ || init_class_ || body_class_;
    bool no_member = in_class && e && !member_name(id.sym) && peek(1).kind != Tok::LParen && id.sym != S_operator
        && class_context_settled();
    if ((in_class || id.sym == S_operator) && !type_qual
        && (!no_member || verify_memos()))
        if (Expr* r = primary_member_paths(id, e, qualified, loc)) {
            if (no_member || &id == straight_tok_) [[unlikely]]
                fatal(loc, "internal: '{}' is a member but has no member-name bit", name);
            return r;
        }
    if (e && (e->kind == EntryKind::Var || e->kind == EntryKind::EnumConst)) {
        if (!qualified && e->kind == EntryKind::Var) check_declared(id.sym, e, loc);
        next();
        if (e->kind == EntryKind::EnumConst) return enum_const_lit(*e, loc);
        return var_value(static_cast<Var*>(e->p), loc, e->value);
    }
    if (e && e->kind == EntryKind::Template && (e->rt || static_cast<TemplateDef*>(e->p)->runtime)
        && (!(is_hook(id.sym, HookId::lib_min) || is_hook(id.sym, HookId::lib_max))
            || !ns_effective(static_cast<TemplateDef*>(e->p)->ns)))
#if FTLC_CUDA
        if (Expr* r = hooked_call(id.sym, qualified && qns == qual_std, adl, loc)) return r;
#else
        if (Expr* r = hooked_call(id.sym, qualified, adl, loc)) return r;
#endif
    if (!e && peek(1).kind == Tok::LParen
        && name.starts_with("__builtin_") && is_inf_nan_name(name.substr(10))) {
        next();
        StringView m = name.substr(10);
        char c = m.back() == 'f' && m != "inf" ? 'f' : m.back() == 'l' && !m.ends_with("val") ? 'l' : 0;
        if (c) m.remove_suffix(1);
        Type* t = c == 'f' ? float_type : !c ? double_type : x87_ld() ? ld_type() : ldouble_type;
        return inf_nan_const(m, t, parse_args(), loc);
    }
    if (!e && peek(1).kind == Tok::LParen && cxx() && name == "typeid") {
        next();
        next();
        usize open = pos_;
        if (is_type_start(0)) {
            Type* t = type_name();
            if (accept(Tok::RParen)) return typeid_object(t, loc);
            pos_ = open;
        }
        usize at = pos_, tmark = temps_.size();
        u32 nn = not_noexcept_;
        Func* sv_op = exchange(no_odr_use_fn_, fn_);
        Expr* x = expression();
        no_odr_use_fn_ = sv_op;
        Type* t = x->ty;
        while (t->kind == TypeKind::Ref) t = t->base;
        if (t->is_class() && t->sd->polymorphic && x->is_lvalue()) {
            pos_ = at;
            if (temps_.size() > tmark) temps_.resize(tmark);
            x = expression();
        }
        expect(Tok::RParen);

        if (t->is_class() && t->sd->polymorphic) {
            if (x->kind == ExprKind::Deref && x->a->ty->kind == TypeKind::Ptr
                && !(x->a->kind == ExprKind::Var && x->a->var->ty->kind == TypeKind::Ref))
                ++not_noexcept_;
            return typeid_dynamic(x, loc);
        }
        not_noexcept_ = nn;
        if (temps_.size() > tmark) temps_.resize(tmark);
        return typeid_object(t, loc);
    }
    if (!e && (name == "alignof" || name == "__alignof__" || name == "__alignof" || (!cxx() && name == "_Alignof"))) {
        bool std_cxx = cxx() && name == "alignof";
        next();
        Func* sv_op = exchange(no_odr_use_fn_, fn_);
        Override sv_nn(not_noexcept_, not_noexcept_);
        if (!is(Tok::LParen)) {
            Expr* x = unary();
            no_odr_use_fn_ = sv_op;
            return finish_alignof(x, x->ty, loc);
        }
        next();
        usize at = pos_;
        Expr* x = std_cxx || is_type_start(0) ? nullptr : expression();
        Type* t = x ? x->ty : type_name();
        if (!x && cxx() && !is(Tok::RParen)) pos_ = at, t = (x = expression())->ty;
        no_odr_use_fn_ = sv_op;
        expect(Tok::RParen);
        return finish_alignof(x, t, loc);
    }
    bool lib_hides = false;
    Vec<Expr*> trial_args;
    bool trial_done = false;
    auto args_at = [&] {
        usize k = peek(1).kind == Tok::Lt ? angle_end(pos_ + 1) : pos_ + 1;
        return k && toks_[k].kind == Tok::LParen ? k : 0;
    };
    auto trial = [&]() -> const Vec<Expr*>& {
        if (trial_done) return trial_args;
        trial_done = true;
        usize at = pos_, lp = args_at();
        if (at < trial_span_.first || at >= trial_span_.second) {
            trial_memo_.clear();
            trial_span_ = {at, closer(lp)};
        }
        if (auto it = trial_memo_.find(at); it != trial_memo_.end() && it->second.first == fn_) {
            trial_args = it->second.second;
            return trial_args;
        }
        softly([&] {
            pos_ = lp;
            trial_args = parse_args();
            return true;
        });
        pos_ = at;
        trial_memo_[at] = {fn_, trial_args};
        return trial_args;
    };
    auto adl_finds = [&](u32 ns) {
        if (!args_at()) return false;
        bool found = false;
        for (Expr* x : trial()) {
            Type* t = x->ty && x->ty->kind == TypeKind::Ref ? x->ty->base : x->ty;
            found |= t && t->is_class() && t->sd && t->sd->user_class && t->sd->ns == ns;
        }
        return found;
    };
    auto by_directive = [&](const Entry* x) {
        if (x->depth || x->kind != EntryKind::Template || static_cast<TemplateDef*>(x->p)->owner) return false;
        u32 ns = static_cast<TemplateDef*>(x->p)->ns;
        if (x->ns != ns) return false;
        for (u32 k = ns; k && !nss_[k].sym; k = nss_[k].parent)
            if (nss_[nss_[k].parent].sym) return false;
        if (encloses(ns, cur_ns_)) return false;
#if FTLC_CUDA
        if (std_visible(id.sym)) return true;
#else
        if (using_std_) return true;
#endif
        const Entry* l = lookup_q(qual_std, id.sym);
        return l && l->rt
            && (l->kind == EntryKind::Func ? static_cast<Func*>(l->p)->c_runtime : rt_plain(l) || name == "abs");
    };
    auto hidden_friends = [&](const Entry* x) {
        if (x->kind != EntryKind::Func || !using_std_) return false;
        for (Func* f = static_cast<Func*>(x->p); f; f = f->next_overload)
            if (!f->hidden_in || !f->hidden_in->is_class()) return false;
        return true;
    };
    auto directive_fn_hidden = [&](const Entry* x) {
        if (x->depth || x->kind != EntryKind::Func || peek(1).kind != Tok::LParen) return false;
        Func* f0 = static_cast<Func*>(x->p);
        if (f0->cls || encloses(f0->ns, cur_ns_)) return false;
        const Entry* l = lookup_q(qual_std, id.sym);
        if (!l || !l->rt) return false;
#if FTLC_CUDA
        const bool beside = l->kind == EntryKind::Func ? static_cast<Func*>(l->p)->c_runtime || name == "abs"
            : l->kind == EntryKind::Template && (std_visible(id.sym) || rt_plain(l) || name == "abs");
        if (!beside) return false;
        Vec<Expr*> args = trial();
        return library_chosen(id.sym, l, args, nullptr);
    };
    if (qualified && qns == 0 && e && cxx() && !in_runtime() && peek(1).kind == Tok::LParen && c_library_function(*e)) {
        const Entry* own = nullptr;
        for (const Entry& x : table_[id.sym])
            if (!x.rt && !x.depth && !x.member && (x.kind == EntryKind::Func || x.kind == EntryKind::Template)
                && !ns_effective(x.ns) && !(view_filter_ && (anon_ns_hides(x.ns) || entry_hidden(id.sym, x))))
                own = &x;
        Vec<Func*> lib;
        Func* first = e->kind == EntryKind::Func ? static_cast<Func*>(e->p) : static_cast<TemplateDef*>(e->p)->plain;
        for (Func* f = first; f; f = f->next_overload)
            if (f->runtime) lib.push_back(f);
        Vec<Expr*> args = own ? trial() : Vec<Expr*>{};
        const bool library = !own || softly([&] {
            if (e->kind == EntryKind::Template && math_header())
                add_template_cands(static_cast<TemplateDef*>(e->p), args, nullptr, lib);
            if (!own->ns) add_own_cands(id.sym, args, nullptr, lib);
            const Func* f = pick_overload(lib, args, SrcLoc{}, nullptr, id.sym);
            return f && f->runtime;
        });
        if (!library) e_copy = *own;
    }
    auto beside_std = [&](const Entry* x) {
        if (x->depth || x->ns || x->in_std || !args_at() || in_runtime() || !std_visible(id.sym)) return false;
        const Entry* l = lookup_q(qual_std, id.sym);
        if (!l || !l->rt || l->kind != EntryKind::Template || c_library_function(*l)) return false;
        if (x->kind == EntryKind::Template) return true;
        Vec<Expr*> args = trial();
        return peek(1).kind == Tok::LParen && library_chosen(id.sym, l, args, nullptr);
#else
        if (l->kind == EntryKind::Template) {
            if (!using_std_) return false;
            Vec<Func*> own;
            for (Func* f = f0; f; f = f->next_overload) own.push_back(f);
            Vec<Expr*> args = trial();
            return !softly([&] { return pick_overload(own, args, SrcLoc{}, nullptr, id.sym) != nullptr; });
        }
        if (l->kind != EntryKind::Func || !static_cast<Func*>(l->p)->c_runtime) return false;
        usize n = trial().size();
        for (Func* f = f0; f; f = f->next_overload) {
            usize total = f->ty->params.size() - f->hidden, req = 0;
            for (usize i = 0; i < total && i < f->defaults.size(); ++i) req += f->defaults[i] == 0;
            if (f->defaults.size() < total) req += total - f->defaults.size();
            if (n >= req && (n <= total || f->ty->variadic)) return false;
        }
        return true;
#endif
    };
    if (!qualified && e && !e->rt && cxx()
        && (e->kind == EntryKind::Func
            || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class))
#if FTLC_CUDA
        && (lib_using(id.sym) || by_directive(e) || hidden_friends(e) || directive_fn_hidden(e) || beside_std(e))) {
#else
        && (lib_using(id.sym) || by_directive(e) || hidden_friends(e) || directive_fn_hidden(e))) {
#endif
        const Entry* l = lookup_q(qual_std, id.sym);
        if (l && l->rt
            && (l->kind == EntryKind::Func
                || (l->kind == EntryKind::Template && !static_cast<TemplateDef*>(l->p)->is_class))) {
            if (peek(1).kind == Tok::RParen && toks_[pos_ - 1].kind == Tok::LParen && peek(2).kind == Tok::LParen)
                e_copy = *l;
            else if (e->kind == EntryKind::Template) {
#if FTLC_CUDA
                if (args_at() && !adl_finds(static_cast<TemplateDef*>(e->p)->ns)) {
                    Vec<TArg> targs;
                    const bool has_explicit = peek(1).kind == Tok::Lt;
                    const usize at = pos_;
                    if (has_explicit) softly([&] { return next(), targs = parse_template_arg_list(nullptr), true; });
                    pos_ = at;
#else
                bool keep = false;
                if (peek(1).kind == Tok::LParen && l->kind == EntryKind::Func) {
#endif
                    Vec<Expr*> args = trial();
#if FTLC_CUDA
                    if (library_chosen(id.sym, l, args, has_explicit ? &targs : nullptr)) e_copy = *l;
#else
                    keep = true;
                    for (Func* f = static_cast<Func*>(l->p); f && keep; f = f->next_overload)
                        keep = !f->ty->variadic && f->ty->params.size() != f->hidden + args.size();
                    if (keep) {
                        keep = false;
                        for (TemplateDef* t = static_cast<TemplateDef*>(e->p); t && !keep; t = t->next) {
                            Vec<TArg> out;
                            keep = softly([&] { return deduce(t, args, out); });
                        }
                    }
#endif
                }
#if !FTLC_CUDA
                if (!keep && !adl_finds(static_cast<TemplateDef*>(e->p)->ns)) e_copy = *l;
#endif
            } else lib_hides = true;
        }
    }
#if FTLC_CUDA
    if (qualified && qns == 0 && e && !e->rt && e->ns && !e->depth && cxx() && !in_runtime()
        && peek(1).kind == Tok::LParen && std_visible(id.sym)
        && (e->kind == EntryKind::Func
            || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class)))
        if (const Entry* l = lookup_q(qual_std, id.sym);
            l && l->rt && l->kind == EntryKind::Template && !static_cast<TemplateDef*>(l->p)->is_class) {
            Vec<Expr*> args = trial();
            if (library_chosen(id.sym, l, args, nullptr)) e_copy = *l;
        }
#endif
    bool ns_lib = e && !e->rt
        && (e->kind == EntryKind::Func ? !ns_used_lib_.empty() && ns_used_lib_.contains(static_cast<Func*>(e->p)->name)
                                       : e->kind == EntryKind::Template && e->ns && !ns_used_lib_at_.empty()
                                             && ns_used_lib_at_.contains(u64(e->ns) << 32 | id.sym));
#if FTLC_CUDA
    bool global_math = cxx() && e && e->kind == EntryKind::Func && !e->rt && !static_cast<Func*>(e->p)->ns
        && (!qualified || qns == 0) && peek(1).kind == Tok::LParen && !in_runtime() && builtin_name(id.sym)
        && math_included() && lone_math(static_cast<Func*>(e->p));
    const bool own_abs_templates = cxx() && name == "abs" && e && e->kind == EntryKind::Template && !e->rt && !e->ns
        && !e->depth && !static_cast<TemplateDef*>(e->p)->is_class && !lib_using(id.sym) && !in_runtime();
    const bool in_part_of_std = e && e->rt && e->ns && nss_[e->ns].sym != S_std;
    bool user_qualified = qualified && qns != qual_std && e && !ns_lib && !global_math && !own_abs_templates
        && ((e->kind == EntryKind::Template && !(e->rt && is_cmath_name(name) && !in_part_of_std)) || e->kind == EntryKind::Type
#else
    bool user_qualified = qualified && qns != qual_std && e && !ns_lib
        && (e->kind == EntryKind::Template || e->kind == EntryKind::Type
#endif
            || (e->kind == EntryKind::Func && !static_cast<Func*>(e->p)->runtime
                && !(static_cast<Func*>(e->p)->extern_c && !static_cast<Func*>(e->p)->body)));
#if !FTLC_CUDA
    if (!user_qualified && peek(1).kind == Tok::LParen) {
#endif
#if FTLC_CUDA
    bool own_named = false;
    if (cxx() && !in_runtime() && e && peek(1).kind == Tok::LParen && qns != qual_std) {
        if (program_first(id.sym, {})) {
            Vec<Expr*> args = trial();
            own_named = !library_chosen(id.sym, e, args, nullptr);
        } else if (!e->rt) {
            const bool is_class = e->kind == EntryKind::Type
                || (e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_class);
            const bool c_function = !e->ns && math_included() && math_function(name);
            own_named = is_class && !c_function;
        } else if (qualified && qns == 0 && e->kind == EntryKind::Template
                   && !global_lib_usings_.contains(id.sym) && !c_library_function(*e)) {
            Vec<Func*> own;
            for (Func* f = static_cast<TemplateDef*>(e->p)->plain; f; f = f->next_overload)
                if (!f->runtime && !f->ns) own.push_back(f);
            if (!own.empty()) {
                Vec<Expr*> args = trial();
                own_named = softly([&] { return pick_overload(own, args, SrcLoc{}, nullptr, id.sym) != nullptr; });
            }
        }
    }
    if (!user_qualified && !own_named && peek(1).kind == Tok::LParen) {
#endif
        builtin_std_ = qualified && (qns == qual_std ? !(e && e->rt) || e->kind == EntryKind::Func : qns == 0 && !e);
        bool std_directive = !lib_using(id.sym) && using_std_;
        if (!qualified && e && e->kind == EntryKind::Template && !e->rt
            && (lib_using(id.sym)
                || (std_directive && static_cast<TemplateDef*>(e->p)->ns == 0 && lookup_q(qual_std, id.sym)
                    && lookup_q(qual_std, id.sym)->rt))) {
            bool none = !std_directive && !adl_finds(static_cast<TemplateDef*>(e->p)->ns);
            if (!none && peek(1).kind == Tok::LParen) {
                bool viable = false;
                Vec<Expr*> args = trial();
                for (TemplateDef* t = static_cast<TemplateDef*>(e->p); t && !viable; t = t->next) {
                    Vec<TArg> out;
                    viable = softly([&] { return deduce(t, args, out); });
                }
                none = !viable;
            }
            builtin_std_ = none;
            lib_hides |= none;
        }
#if FTLC_CUDA
        bool lib = lib_using(id.sym), c_abs = own_abs_templates
            || (e && e->kind == EntryKind::Func && !static_cast<Func*>(e->p)->ns && (name == "abs" || global_math));
        const Entry* own = e;
        if (own_abs_templates) {
            own = nullptr;
            for (const Entry& x : table_[id.sym])
                if (x.kind == EntryKind::Func && !x.rt && !x.ns && !x.depth) own = &x;
        }
        if ((!qualified || ns_lib || global_math || (c_abs && qns == 0)) && e && !e->rt
            && (e->kind == EntryKind::Func || own_abs_templates) && (lib || c_abs || ns_lib)
#else
        bool lib = lib_using(id.sym), c_abs = name == "abs" && e && e->kind == EntryKind::Func && !static_cast<Func*>(e->p)->ns;
        if ((!qualified || ns_lib) && e && e->kind == EntryKind::Func && !e->rt && (lib || c_abs || ns_lib)
#endif
            && peek(1).kind == Tok::LParen) {
            Vec<Type*> tys;
            bool arith = true;
            for (Expr* x : trial()) tys.push_back(x->ty), arith &= x->ty->is_arith() && !x->ty->is_enum;
            bool exact = false;
#if FTLC_CUDA
            for (Func* f = own ? static_cast<Func*>(own->p) : nullptr; f && !exact; f = f->next_overload) {
                if (f->ty->params.size() != f->hidden + tys.size() || (f->runtime && c_abs && !lib)) continue;
#else
            for (Func* f = static_cast<Func*>(e->p); f && !exact; f = f->next_overload) {
                if (f->ty->params.size() != f->hidden + tys.size()) continue;
#endif
                bool same = true;
                for (usize i = 0; i < tys.size() && same; ++i) {
                    Type* pt = f->ty->params[f->hidden + i];
                    same = same_type(unref(pt), tys[i]);
                }
                exact = same;
            }
#if FTLC_CUDA
            TemplateDef* own_abs = own_abs_templates && arith ? static_cast<TemplateDef*>(e->p) : nullptr;
            for (TemplateDef* t = own_abs; t && !exact; t = t->next) {
                Vec<TArg> out;
                Vec<Expr*> args = trial();
                exact = softly([&] { return deduce(t, args, out) && check_constraints(t, out); });
            }
#endif
            builtin_std_ = !exact && (lib || arith) && (name != "abs" || tys.size() == 1);
            lib_hides &= !exact;
        }
        if ((!qualified || ns_lib) && name == "abs" && e && e->kind == EntryKind::Template && !e->rt
            && (by_directive(e) || ns_lib) && peek(1).kind == Tok::LParen) {
#if FTLC_CUDA
            bool arith = trial().size() == 1;
#else
            bool arith = !ns_lib || trial().size() == 1;
#endif
            for (Expr* x : trial()) arith &= x->ty->is_arith() && !x->ty->is_enum;
            builtin_std_ = arith;
        }
        if (sf_used_ && (!e || e->rt || ns_lib) && peek(1).kind == Tok::LParen
            && (fp_class_name(name) || tgmath_generic(name) || name == "modf"))
            if (Type* t = sf_math_type(name, trial())) {
                usize at = pos_;
                next();
                if (Expr* r = sf_math(t, name, parse_args(), loc)) return r;
                pos_ = at;
            }
        if (e && e->rt && (e->kind == EntryKind::Template || (qualified && qns == qual_std))
            && peek(1).kind == Tok::LParen && is_cmath_name(name)) {

            bool scalar = true;
            for (Expr* x : trial()) scalar &= !x->ty->is_class() || is_sf(x->ty);
            builtin_std_ = scalar;
        }
#if FTLC_CUDA
        if (!qualified && cxx() && e && e->rt && e->kind == EntryKind::Template && !in_runtime()
            && static_cast<TemplateDef*>(e->p)->plain && peek(1).kind == Tok::LParen && builtin_name(id.sym)
            && math_included() && lone_math(static_cast<TemplateDef*>(e->p)->plain, true))
            builtin_std_ = std::ranges::all_of(trial(), [](const Expr* x) {
                return x->ty->is_arith() && !x->ty->is_enum;
            });
#endif
        auto adl_own = [&] {
#if FTLC_CUDA
            const bool of_c = adl && (name == "fabs" || name == "labs" || name == "llabs")
                && any_of(table_[id.sym], [](const Entry& x) { return x.ns && !x.rt; });
            return !qualified && (is_cmath_name(name) || of_c) && any_of(trial(), [&](const Expr* x) {
#else
            return !qualified && is_cmath_name(name) && any_of(trial(), [&](const Expr* x) {
#endif
                Type* t = unref(x->ty);
#if FTLC_CUDA
                const EnumDef* en = t->is_enum ? enum_def(Types::unqual(t)) : nullptr;
                u32 ns = en ? en->ns : t->is_class() && t->sd ? t->sd->ns : 0;
                const Entry* f = ns ? lookup_in(ns, id.sym) : nullptr;
                if (f && f->kind == EntryKind::Template && !static_cast<TemplateDef*>(f->p)->is_class) {
                    for (TemplateDef* own = static_cast<TemplateDef*>(f->p); own; own = own->next) {
                        Vec<TArg> out;
                        Vec<Expr*> args = trial();
                        auto takes_args = [&] { return deduce(own, args, out) && check_constraints(own, out); };
                        if (!of_c || own->plain || softly(takes_args)) return true;
                    }
                    return false;
                }
#else
                const Entry* f = t->is_class() && t->sd && t->sd->ns ? lookup_in(t->sd->ns, id.sym) : nullptr;
                if (f && f->kind == EntryKind::Template && !static_cast<TemplateDef*>(f->p)->is_class) return true;
#endif
                Func* g0 = f && f->kind == EntryKind::Func ? static_cast<Func*>(f->p) : nullptr;
                for (Func* g = g0; g; g = g->next_overload)
#if FTLC_CUDA
                    for (usize i = g->hidden;
                         i < g->ty->params.size() && (!of_c || g->defaults_from(trial().size())); ++i) {
                        Type* pt = Types::unqual(unref(g->ty->params[i]));
                        if (en ? same_type(pt, Types::unqual(t)) : pt->sd == t->sd) return true;
                    }
#else
                    for (usize i = g->hidden; i < g->ty->params.size(); ++i)
                        if (Types::unqual(unref(g->ty->params[i]))->sd == t->sd) return true;
#endif
                return false;
            });
        };
        Expr* b = builtin_name(id.sym) && (!ns_lib || builtin_std_) && !(peek(1).kind == Tok::LParen && adl_own())
            ? builtin_call(name, loc)
            : nullptr;
        builtin_std_ = false;
        if (b && view_on_) [[unlikely]]
            note_call(nullptr, (qualified ? "std::" : "") + String(name), nullptr,
                      view_args_end_ == pos_ ? view_args_ : b->kind == ExprKind::Call ? b->args() : Vec<Expr*>{},
                      loc);
        if (b) return b;
        if (lib_hides) e_copy = *lookup_q(qual_std, id.sym);
        if (lib_hides && e->kind == EntryKind::Template)
#if FTLC_CUDA
            if (Expr* r = hooked_call(id.sym, qualified && qns == qual_std, adl, loc)) return r;
#else
            if (Expr* r = hooked_call(id.sym, qualified, adl, loc)) return r;
#endif
    }
    if (cxx() && !e && peek(1).kind != Tok::LParen && (name == "printf" || name == "scanf"))
        if (Func* f = runtime_func(name == "printf" ? HookId::rt_printf : HookId::rt_scanf)) {
            next();
            return fn_ref(f, loc);
        }
    if (cxx() && !qualified && (!e || e->kind == EntryKind::Func) && peek(1).kind == Tok::Lt
        && (nss_.size() > 1 || !friend_tmpls_.empty() || tmpl_friends_) && !in_pattern_ && !named_cast(id.sym)) {
        if (e && e->depth == 0 && !in_runtime()) {
            auto rank = [&](const Entry& x) { return x.rt && !ns_effective(x.ns) ? lib_rank(id.sym) : ns_rank(x.ns); };
            for (const Entry& x : table_[id.sym])
                if (x.depth == 0 && x.kind == EntryKind::Template && !static_cast<TemplateDef*>(x.p)->is_class
                    && rank(x) == rank(*e)) {
                    e = &x;
                    break;
                }
        }
        if (usize ae = e && e->kind == EntryKind::Template ? 0 : angle_end(pos_ + 1);
            ae && toks_[ae].kind == Tok::LParen) {
            usize save = pos_;
            next();
            Vec<TArg> targs;
            Vec<Expr*> args;
            Vec<Func*> cands;
            bool found = softly([&] {
                targs = parse_template_arg_list(nullptr);
                if (pos_ != ae) return false;
                args = parse_args();
                adl_cands(id.sym, args, nullptr, &targs, cands);
                return !cands.empty();
            });
            if (found) {
                pos_ = save;
                next();
                targs = parse_template_arg_list(nullptr);
                args = parse_args();
                if (Expr* r = adl_call(id.sym, args, &targs, loc)) return r;
            }
            pos_ = save;
        }
    }
#if FTLC_CUDA
    if (!e && !qualified && (late || nss_.size() > 1 || !friend_tmpls_.empty() || tmpl_friends_ || lazy_unquiet())
#else
    if (!e && !qualified && (nss_.size() > 1 || !friend_tmpls_.empty() || tmpl_friends_ || lazy_unquiet())
#endif
        && peek(1).kind == Tok::LParen && id.sym != S_decltype) {
        usize save = pos_, n_temps = temps_.size();
        auto caps = capture_marks();
        auto args = call_args();
        if (Expr* r = adl_call(id.sym, args, nullptr, loc)) return r;
        pos_ = save;
        temps_.resize(n_temps);
        undo_captures(caps);
    }
    if (qualified && qns >= 0 && e && !e->rt && cxx()
        && (e->kind == EntryKind::Func || (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class))
        && ns_effective(e->ns) != ns_effective(u32(qns)))
        if (Expr* r = nominated_call(u32(qns), id.sym, loc)) return r;
#if FTLC_CUDA
    const bool of_c = e && e->rt && (!qualified || qns == 0) && c_math_only(id.sym, qualified);
#endif
    if (e && e->kind == EntryKind::Func) {
#if FTLC_CUDA
#endif
        if ((e->value & fn_nttp_throws) && peek(1).kind == Tok::LParen) ++not_noexcept_;
#if FTLC_CUDA
        const bool by_using = e->ns != static_cast<Func*>(e->p)->ns;
        const bool behind_directives = cxx() && !qualified && !e->rt && !e->depth && any_using_directive();
        const u32 found_in = behind_directives && table_[id.sym].size() > 1 ? shown_in(e->ns) : UINT32_MAX;
        auto sibling = [&](const Entry& o) {
#else
        auto sibling = [e](const Entry& o) {
#endif
            return (o.kind == EntryKind::Func || (o.kind == EntryKind::Template && !static_cast<TemplateDef*>(o.p)->is_class))
#if FTLC_CUDA
                && o.depth == e->depth
                && (o.ns == e->ns
                    || (found_in != UINT32_MAX && !o.rt && !declared_later(o.seq) && shown_in(o.ns) == found_in));
#else
                && o.ns == e->ns && o.depth == e->depth;
#endif
        };
#if FTLC_CUDA
        bool usings = cxx() && !e->rt && (by_using || (found_in != UINT32_MAX && peek(1).kind != Tok::LParen))
#else
        bool usings = cxx() && e->ns != static_cast<Func*>(e->p)->ns && !e->rt
#endif
            && any_of(table_[id.sym], [&](const Entry& o) { return sibling(o) && o.p != e->p; });
        if (usings && peek(1).kind == Tok::LParen) [[unlikely]] {
            auto args = call_args();
            adl_ = adl;
            adl_sym_ = id.sym;
            using_call_ = true;
            return call_overload_set(e, args, nullptr, loc);
        }
        if (!qualified && cxx() && peek(1).kind != Tok::LParen) check_declared(id.sym, e, loc);
        if (!cxx() && e->rt && !in_runtime() && rename_pos_ != pos_) [[unlikely]]
            c_undeclared_library_function(static_cast<Func*>(e->p), loc);
        Expr* r = named_fn_ref(static_cast<Func*>(e->p), adl && !e->value ? id.sym : 0, loc);
#if FTLC_CUDA
        if (of_c && !is(Tok::LParen))
            if (Expr* c = c_math_ref(static_cast<Func*>(e->p), loc)) return c;
#endif
        if (usings) [[unlikely]] {
            Vec<Func*> fs;
            Vec<TemplateDef*> tds;
            for (const Entry& o : table_[id.sym]) {
                if (!sibling(o)) continue;
                TemplateDef* td = o.kind == EntryKind::Template ? static_cast<TemplateDef*>(o.p) : nullptr;
#if FTLC_CUDA
                for (TemplateDef* t = td; t; t = t->next) tds.push_back(t);
#else
                if (td) tds.push_back(td);
#endif
                for (Func* f = td ? td->plain : static_cast<Func*>(o.p); f; f = f->next_overload) fs.push_back(f);
            }
            overload_refs_[r] = std::move(fs);
            if (!tds.empty()) mixed_refs_[r] = std::move(tds);
        }
        i64 nv = e->value & ~fn_nttp_throws;
        if (nv == fn_nttp_ptr) {
            Expr* p = func_address(static_cast<Func*>(e->p), loc);
            if (nv == e->value) return p;
            return cast(p, ptr(Types::func(p->ty->base->base, p->ty->base->params, p->ty->base->variadic)));
        }
        if (nv && nv != fn_nttp_ref) block_ref_ = r;
        else if (e->depth == 0) ns_fn_ref_ = r;
        return r;
    }
    if (e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->is_var
        && peek(1).kind == Tok::Lt) {
        if (e->rt && (name == "__ftl_zero_default_v" || name == "__ftl_conv_xref_v"))
            return type_trait(name, loc);
        next();
        return var_template_ref(static_cast<TemplateDef*>(e->p), loc);
    }
    if (e && e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->is_class) {
        next();
        Vec<TArg> targs;
        bool has_explicit = is(Tok::Lt);
        if (has_explicit) {
            auto* named = static_cast<TemplateDef*>(e->p);
            const TParamDef* head = named->params.empty() ? nullptr : named->params.data();
            if (adl && !in_runtime() && head && !head->is_template && peek(1).kind != Tok::Gt && head->is_type != is_type_start(1)) {
                usize args_at = pos_, end = angle_end(pos_);
                if (end && toks_[end].kind == Tok::LParen && !softly([&] { return parse_template_arg_list(named), true; })
                    && softly([&] { return parse_template_arg_list(nullptr), true; }))
                    named = nullptr;
                pos_ = args_at;
            }
            targs = parse_template_arg_list(named);
        }
        if (has_explicit && in_pattern_ && is(Tok::LParen)
            && any_of(targs, [](const TArg& a) { return a.vph || (a.ty && is_dependent(a.ty)); })) {
            usize call_at = pos_;
            skip_parens();
            Tok n = peek().kind;
            if (n == Tok::Comma || n == Tok::Gt || n == Tok::Shr) return dependent_value_ref(loc);
            pos_ = call_at;
        }
#if FTLC_CUDA
        if (!is(Tok::LParen)) {
            if (of_c && !has_explicit)
                if (Expr* r = c_math_ref(static_cast<TemplateDef*>(e->p)->plain, loc)) return r;
            return fn_template_value(static_cast<TemplateDef*>(e->p), targs, has_explicit, loc,
                                     qualified ? Vec<Entry>() : directive_mates(id.sym, e));
        }
#else
        if (!is(Tok::LParen)) return fn_template_value(static_cast<TemplateDef*>(e->p), targs, has_explicit, loc);
#endif
        auto args = parse_args();
        if (in_pattern_ && (is(Tok::Comma) || is(Tok::Gt) || is(Tok::Shr)) && dependent_var_
            && any_of(args, [&](const Expr* a) { return a->kind == ExprKind::Var && a->var == dependent_var_; }))
            return dependent_value_ref(loc);
        adl_ = adl;
        adl_sym_ = id.sym;
#if FTLC_CUDA
        std_only_ = qualified && qns == qual_std && e->rt && !in_runtime();
        global_only_ = qualified && qns == 0 && e->rt && !in_runtime() && !global_lib_usings_.contains(id.sym)
            && !(math_header() && c_library_function(*e));
#endif
        return call_overload_set(e, args, has_explicit ? &targs : nullptr, loc);
    }
    Type* decl_ty = nullptr;
    if (cxx() && !e && name == "decltype" && peek(1).kind == Tok::LParen) {
        Override at(pos_, pos_);
        decl_ty = decl_spec().ty;
        if (!is(Tok::LParen) && !is(Tok::LBrace)) decl_ty = nullptr;
    }
    bool decl_class = decl_ty && decl_ty->kind == TypeKind::Struct;
    bool class_template = e && e->kind == EntryKind::Template;
    auto from_qualifiers = [&](bool global_ns) {
        usize at = pos_;
        if (!(qns > 0 || (global_ns && qns == 0) || (qns == qual_std && std_name_hidden(e)))) return;
        if (at != qual_start) pos_ = qual_start;
        else if (q0_start < at) pos_ = q0_start;
    };
    if (class_template && e->rt && !static_cast<TemplateDef*>(e->p)->program_spec && peek(1).kind == Tok::Lt
        && (qns == qual_none || qns == qual_std) && (name.starts_with("is_") || name.starts_with("has_"))) {
        usize ae = angle_end(pos_ + 1);
        if (ae && toks_[ae].kind == Tok::ColonColon && toks_[ae + 1].kind == Tok::Ident && toks_[ae + 1].sym == S_value
            && toks_[ae + 2].kind != Tok::ColonColon)
            if (Expr* tr = type_trait(name, loc, true)) return tr;
    }
    if (e && (e->kind == EntryKind::Type || class_template)) {
        Type* cls = nullptr;
        usize save = pos_;
        bool renamed = rename_pos_ == save;
        if (peek(1).kind == Tok::ColonColon && !class_template) {
            cls = static_cast<Type*>(e->p);
            pos_ += 2;
            while (cls->is_struct() && is(Tok::Ident) && peek().sym == cls->sd->name && peek(1).kind == Tok::ColonColon
                   && !cls->sd->nested_named(peek().sym))
                pos_ += 2;
        } else if (class_template || (static_cast<Type*>(e->p)->is_class() && peek(1).kind == Tok::Lt)) {
            from_qualifiers(false);
            Type* t = decl_spec().ty;
            if (t->kind == TypeKind::Dep && !t->tmpl && toks_[pos_ - 2].kind == Tok::ColonColon && !is(Tok::LParen)
                && !is(Tok::LBrace))
                return in_pattern_ ? dependent_value_ref(loc) : int_lit(1, bool_type, loc);
            if (accept(Tok::ColonColon)) cls = t;
            else {
                pos_ = save;
                if (renamed) rename_pos_ = save;
                peek_lim_ = 0;
            }
        }
        if (cls) {
            if (Expr* q = qualified_member(cls, loc)) return q;
            if (Expr* m = no_qualified_member(cls, loc)) return m;
            pos_ = save;
        }
    }
    if (decl_class
        || (e
            && (class_template
                || (e->kind == EntryKind::Type
                    && (static_cast<Type*>(e->p)->is_class()
                        || static_cast<Type*>(e->p)->is_string()))))) {
        from_qualifiers(true);
        SrcLoc name_at = peek().loc();
        DeclSpec fds = decl_spec();
        Type* ty = fds.ty;
        if (is(Tok::LParen)) warn_deprecated_class(ty, name_at);
        if (Expr* sw = vector_static_swap(ty, loc)) return sw;
        if (ty->is_owning()
            || (is_ctad_placeholder(ty)
                && ty->tmpl && (is_vector_template(ty->tmpl)
                    || (ty->tmpl->runtime && interner().name(ty->tmpl->name) == "basic_string"))))
            return lib_functional_cast(ty, loc);
        if (ty->kind == TypeKind::Dep && !is_ctad_placeholder(ty) && (is(Tok::LBrace) || is(Tok::LParen))) {
            is(Tok::LBrace) ? skip_braces() : skip_parens();
            return dependent_value_ref(loc);
        }
        if (!ty->is_class() && !is_ctad_placeholder(ty)) {
            if (cxx() && is(Tok::LBrace) && ty->kind == TypeKind::Array)
                return array_prvalue(ty, initializer(), loc);
            if (cxx() && is(Tok::LBrace)) return scalar_list_cast(ty, initializer(), loc);
            return scalar_functional_cast(ty, parse_args(), loc);
        }
        Vec<Expr*> args;
        Expr* list = nullptr;
        if (is(Tok::LBrace)) {
            list = initializer();
            args = list->args();
        } else {
            args = parse_args();
        }
        return finish_class_cast(ty, args, list, fds.is_const, loc);
    }
    if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam
        && !static_cast<Type*>(e->p)->tmpl && peek(1).kind == Tok::ColonColon && !(peek(1).suffix & SufTemplateNext)
        && peek(2).kind == Tok::Ident
        && peek(3).kind == Tok::Lt) {
        pos_ += 3;
        return dependent_value_ref(loc);
    }
    if (e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->kind == TypeKind::TParam
        && !static_cast<Type*>(e->p)->tmpl && peek(1).kind == Tok::ColonColon && peek(2).kind == Tok::Ident
        && peek(2).sym == S_operator) {
        pos_ += 3;
        operator_name();
        return dependent_value_ref(loc);
    }
    if ((e && e->kind == EntryKind::Type) || decl_ty) {
        from_qualifiers(true);
        Type* ty = decl_spec().ty;
        if (cxx() && ty->is_owning() && (is(Tok::LParen) || is(Tok::LBrace))) return lib_functional_cast(ty, loc);
        if (cxx() && is(Tok::LBrace) && ty->kind == TypeKind::Array)
            return array_prvalue(ty, initializer(), loc);
        if (ty->kind == TypeKind::TParam && (is(Tok::LParen) || is(Tok::LBrace))) {
            is(Tok::LParen) ? skip_parens() : skip_braces();
            return dependent_value_ref(loc);
        }
        if (cxx() && is(Tok::LBrace)) return scalar_list_cast(ty, initializer(), loc);
        if ((in_pattern_ || ty->kind == TypeKind::Dep) && !is(Tok::LParen) && is_dependent(ty)) return dependent_value_ref(loc);
        return scalar_functional_cast(ty, parse_args(), loc);
    }
    if (cxx() && (name == "uncaught_exceptions" || name == "uncaught_exception") && peek(1).kind == Tok::LParen
        && !(e && !e->rt)) {
        init_exceptions();
        next();
        parse_args();
        Expr* v = bin(ExprKind::Add, int_type, var_ref(exc_active_, loc), var_ref(exc_parked_, loc));
        static const u32 sym_cancel = interner().intern("__ftl_co_cancel_t");
        if (const Entry* ce = lookup_in(0, sym_cancel); ce && ce->kind == EntryKind::Type) {
            Expr* cancel = bin(ExprKind::Eq, int_type, var_ref(exc_type_, loc),
                               int_lit(exc_type_id(static_cast<Type*>(ce->p)), int_type, loc));
            Expr* any = bin(ExprKind::Add, int_type, var_ref(exc_active_, loc), var_ref(exc_parked_, loc));
            v = bin(ExprKind::Sub, int_type, v, bin(ExprKind::LogAnd, int_type, cancel, any));
        }
        return name == "uncaught_exceptions" ? v : bin(ExprKind::Ne, bool_type, v, int_lit(0, int_type, loc));
    }
    if (cxx() && (name == "current_exception" || name == "rethrow_exception" || name == "make_exception_ptr")
        && (peek(1).kind == Tok::LParen || (name == "make_exception_ptr" && peek(1).kind == Tok::Lt)) && !(e && !e->rt)) {
        const Entry* pe = std_entry(interner().intern("exception_ptr"));
        if (!pe || pe->kind != EntryKind::Type)
            fatal(loc, "'std::exception_ptr' needs <exception>, which is not included");
        Type* pt = static_cast<Type*>(pe->p);
        init_exceptions();
        next();
        Type* et = nullptr;
        if (is(Tok::Lt)) {
            next();
            et = type_name();
            close_angle();
        }
        auto a = parse_args();
        return exception_ptr_call(name, pt, et, a, loc);
    }
    if ((name.starts_with("is_") || name.starts_with("has_")) && cxx() && peek(1).kind == Tok::Lt && !(e && !e->rt))
        if (Expr* tr = type_trait(name, loc)) return tr;
    if (name == "__ftl_alt" && cxx() && peek(1).kind == Tok::Lt) {
        next();
        next();
        i64 idx = template_int_arg();
        close_angle();
        auto args = parse_args();
        Expr* x = arg_at(args, 0);
        if (!is_variant(x->ty) || idx < 0 || idx + 1 >= i64(x->ty->sd->fields.size()))
            fatal(loc, "__ftl_alt<%lld> of a non-variant", static_cast<long long>(idx));
        return variant_field(x, int(idx));
    }
    if (cxx() && name == "__builtin_ftl_user_class" && peek(1).kind == Tok::LParen) {
        next();
        auto a = unevaluated_args();
        if (a.size() != 1) fatal(loc, "__builtin_ftl_user_class takes one argument");
        Type* t = arg_at(a, 0)->ty;
        if (in_pattern_ && is_dependent(t)) return dependent_value_ref(loc);
        t = Types::unqual(t->kind == TypeKind::Ref ? Types::pointee(t) : t);
        return int_lit(t->is_class() && t->sd->user_class, bool_type, loc);
    }
    if (cxx() && name.starts_with("__builtin_ftl_") && (peek(1).kind == Tok::Lt || peek(1).kind == Tok::LParen)
        && (name == "__builtin_ftl_field" || name == "__builtin_ftl_fields" || name == "__builtin_ftl_field_name"
            || name == "__builtin_ftl_field_default"
            || name == "__builtin_ftl_bases" || name == "__builtin_ftl_base" || name == "__builtin_ftl_type_name"
            || name == "__builtin_ftl_enum_name"))
        return reflect_builtin(name, loc);
    if ((name == "tuple_size" || name == "tuple_size_v" || name == "__ftl_tuple_size") && cxx()
        && peek(1).kind == Tok::Lt) {
        Type* t = name_angle_type();
        if (name == "tuple_size") {
            expect(Tok::ColonColon);
            expect(Tok::Ident);
        }
        if (in_pattern_ && is_dependent(t)) return dependent_value_ref(loc);
        if (name != "__ftl_tuple_size" && !lib_tuple_like(t)) {
            Type* inst = tuple_like(t) ? instantiate_class(named_template("tuple_size"), {TArg{t, 0}}) : nullptr;
            if (Expr* v = inst ? static_member(inst, S_value, loc) : nullptr) return v;
            fatal(loc, "incomplete type 'std::tuple_size<{}>'", Types::display(t));
        }
        i64 n = 0;
        if (t->is_class() && t->sd->tmpl && is_hook(t->sd->tmpl->name, HookId::lib_array)) {
            u32 off;
            const Field* f = find_field(t, hook(HookId::array_elems), &off);
            n = f && f->ty->kind == TypeKind::Array ? f->ty->count : 0;
        } else if (t->is_class()) {
            n = i64(t->sd->fields.size());
        }
        return int_lit(n, name == "__ftl_tuple_size" ? ulong_type : qual(ulong_type, Type::cv_const), loc);
    }
    bool limits_class = false;
    if (name == "numeric_limits" && cxx() && peek(1).kind == Tok::Lt) {
        Override at(pos_, pos_);
        Type* t = name_angle_type();
        limits_class = (t->is_class() && !is_i128(t) && !is_sf(t)) || !is(Tok::ColonColon);
    }
    if ((name == "numeric_limits" || name == "__ftl_numeric_limits") && !limits_class && cxx()
        && peek(1).kind == Tok::Lt) {
        Type* t = name_angle_type();
        expect(Tok::ColonColon);
        StringView m = interner().name(expect(Tok::Ident).sym);
        if (is(Tok::RParen) && peek(1).kind == Tok::LParen && peek(2).kind == Tok::RParen && m != "digits"
            && !m.starts_with("is_")
            && !m.starts_with("has_")) {
            toks_[pos_].kind = Tok::LParen;
            toks_[pos_ + 1].kind = Tok::RParen;
        }
        bool call = is(Tok::LParen);
        if (call) {
            expect(Tok::LParen);
            expect(Tok::RParen);
        }
        return limits_member(t, m, call, loc);
    }
    if ((name == "dynamic_cast" && cxx()) || name == "static_cast" || name == "reinterpret_cast" || name == "const_cast") {
        next();
        expect(Tok::Lt);
        Type* ty = type_name();
        close_angle();
        expect(Tok::LParen);
        bool sv_gt = exchange(no_gt_, false);
        Expr* v = expression();
        no_gt_ = sv_gt;
        expect(Tok::RParen);
        Expr* r = finish_named_cast(name, ty, v, loc);
        if (ty->kind == TypeKind::Ref && ty->rref && ty->base->kind != TypeKind::Func) r->xvalue = true;
        return r;
    }
    next();
    if ((name == "__func__" || name == "__FUNCTION__") && fn_) return str_literal(func_name(), loc);
    if ((name == "__null" || name == "NULL") && cxx()) return int_lit(0, long_type, loc);
    if (name == "__PRETTY_FUNCTION__") {
        if (!fn_ || func_name().empty()) return str_literal("top level", loc);
        return str_literal(cxx() ? pretty_name(fn_) : func_name(), loc);
    }
    if (name == "NULL" || name == "RTLD_DEFAULT") return int_lit(0, ptr(void_type), loc);
    if (name == "MB_CUR_MAX") return rt_call(HookId::rt_mb_cur_max, {}, loc);
    if (name == "MAP_FAILED" || name == "RTLD_NEXT" || name == "PTHREAD_CANCELED") return int_lit(-1, ptr(void_type), loc);
    if (name == "SEM_FAILED") return cxx() ? int_lit(0, long_type, loc) : int_lit(0, ptr(void_type), loc);
    if (!cxx() && (name == "I" || name == "_Complex_I" || name == "_Imaginary_I")) return cplx_const(0, 1, true, loc);
    if (name == "SIG_DFL" || name == "SIG_IGN" || name == "SIG_ERR")
        return int_lit(
            name == "SIG_DFL"       ? 0
                : name == "SIG_IGN" ? -2
                                    : -1,
            ptr(func(void_type, {int_type}, false)), loc
        );
    if (x87_ld() && name.starts_with("LDBL_")) {
        //@names-reported
        static const Pair<StringView, StringView> lims[] = {{"LDBL_MAX", "1.18973149535723176502126385303e+4932"},
            {"LDBL_NORM_MAX", "1.18973149535723176502126385303e+4932"},
            {"LDBL_MIN", "3.36210314311209350626267781732e-4932"},
            {"LDBL_EPSILON", "1.08420217248550443400745280087e-19"},
            {"LDBL_TRUE_MIN", "3.64519953188247460252840593361e-4951"}};
        //@end
        for (auto& [ln, digits] : lims)
            if (name == ln) {
                SfBits b;
                if (sf_from_text(digits, sf_formats[0], &b)) return sf_const(ld_type(), b, loc);
            }
    }
    if (!x87_ld() && name.starts_with("LDBL_")) {
        //@names-reported
        static const Pair<StringView, double> lims[] = {{"LDBL_MAX", 1.7976931348623157e308},
            {"LDBL_NORM_MAX", 1.7976931348623157e308}, {"LDBL_MIN", 2.2250738585072014e-308},
            {"LDBL_EPSILON", 2.2204460492503131e-16}, {"LDBL_TRUE_MIN", 4.9406564584124654e-324}};
        //@end
        for (auto& [ln, v] : lims)
            if (name == ln) {
                Expr* f = mk(ExprKind::Float, ldouble_type, loc);
                f->fval = v;
                return f;
            }
    }
    if (name == "HUGE_VALL") {
        Expr* f = mk(ExprKind::Float, cxx() || x87_ld() ? double_type : ldouble_type, loc);
        f->fval = __builtin_huge_val();
        return x87_ld() ? cast(f, ld_type()) : f;
    }
    if (name == "FE_DFL_ENV") {
        if (!cxx()) return int_lit(-1, ptr(void_type), loc);
        static const u32 sym_fenv = interner().intern("fenv_t");
        if (const Entry* fe = std_entry(sym_fenv); fe && fe->kind == EntryKind::Type)
            return int_lit(-1, ptr(qual(static_cast<Type*>(fe->p), Type::cv_const)), loc);
    }
    if (Expr* c = header_constant(name, loc)) return c;
    if (name.size() == 13 && name.starts_with("_MM_PERM_")) {
        static const u32 sym_perm = interner().intern("_MM_PERM_ENUM");
        int v = 0;
        for (char c : name.substr(9)) v = c >= 'A' && c <= 'D' ? v << 2 | (c - 'A') : -1 << 12;
        const Entry* pe = v >= 0 ? lookup(sym_perm) : nullptr;
        if (pe && pe->kind == EntryKind::Type) return int_lit(v, cxx() ? static_cast<Type*>(pe->p) : int_type, loc);
    }
    if (Expr* m = unevaluated_field(interner().intern(name), loc)) return m;
    if (name == "__load" || name == "__load_lax")
        fatal(loc, "'{}' can only initialize a variable (as the whole initializer)", name);
    if (name == "__ftlimp") fatal(loc, "'__import' can only appear at namespace scope");
    if (name == "__collect") {
        for (const auto& [at, msg] : lx_.collect_errors)
            if (at.line == loc.line && at.col == loc.col) fatal(loc, "{}", msg);
        if (!lx_.collect_errors.empty())
            fatal(loc, "{}", lx_.collect_errors[0].second);
        fatal(loc, "'__collect' takes one plugin attribute, written in place: "
                   "'__collect(plugin::attr)'");
    }
    if (name == "__import_type")
        fatal(loc, "'__import_type' is C++ only and takes one string literal: the file's path");
    if (cxx() && this_var_ && name == "this")
        return rvalue(use_var(this_var_, loc));
    if (cxx() && cur_class_ && this_var_) {
        Vec<Func*> methods;
        collect_methods(cur_class_, interner().intern(name), methods);
        if (!methods.empty())
            fatal(loc, "invalid use of non-static member function '{}'", Types::signature(methods[0]));
    }
    if (const UnsupportedFeature* np = diag_quiet() ? nullptr : unsupported_name(name)) fatal_unsupported(loc, *np);
    if (const AbsentFacility* what = diag_quiet() ? nullptr : absent_facility(name)) fatal_absent(loc, name, *what, nullptr);
    if (!diag_quiet()) suggest_identifier(name);
    sure_fail_ = true;
    fatal(loc, "use of undeclared identifier '{}'", name);
}

Expr* Parser::limits_member(Type* t, StringView m, bool call, SrcLoc loc) {
    bool i128 = is_i128(t);
    bool u = i128 ? i128_unsigned(t) : t->is_unsigned();
    u32 bits = i128 ? int_width(t) : t->size * 8;
    bool ld = is_sf(t);
    if (ld && call) {
        if (m == "quiet_NaN") return nan_const(t, false, 0, loc);
        if (m == "signaling_NaN") return nan_const(t, true, 0, loc);
        const SfFormat& f = sf_format(t);
        auto pow2 = [&](i64 e) { return sf_round(false, u64{1} << 63, 0, e - 127, false, f); };
        SfBits b;
        if (m == "max" || m == "lowest")
            b = sf_round(m == "lowest", ~u64{0} << (f.p < 64 ? 64 - f.p : 0), f.p > 64 ? ~u64{0} << (128 - f.p) : 0,
                         f.emax - 127, false, f);
        else if (m == "min") b = pow2(1 - f.emax);
        else if (m == "epsilon") b = pow2(1 - f.p);
        else if (m == "infinity") b = pow2(f.emax + 1);
        else if (m == "denorm_min") b = pow2(2 - f.emax - f.p);
        else if (m == "round_error") b = pow2(-1);
        else fatal(loc, "no member named '{}' in 'std::numeric_limits'", m);
        return sf_const(t, b, loc);
    }
    if (!call) {
        bool fl = t->is_float() || ld;
        int digits = t->kind == TypeKind::Bool ? 1 : int(bits) - (u ? 0 : 1);
        static const struct { StringView m; i16 v[6]; } float_members[] = {{"digits", {64, 113, 11, 8, 53, 24}},
            {"digits10", {18, 33, 3, 2, 15, 6}}, {"max_digits10", {21, 36, 5, 4, 17, 9}},
            {"min_exponent", {-16381, -16381, -13, -125, -1021, -125}},
            {"max_exponent", {16384, 16384, 16, 128, 1024, 128}},
            {"min_exponent10", {-4931, -4931, -4, -37, -307, -37}},
            {"max_exponent10", {4932, 4932, 4, 38, 308, 38}}};
        const auto* row = find_if(float_members, [&](const auto& r) { return r.m == m; });
        i64 v = 0;
#if FTLC_CUDA
        auto column = [&]() -> u32 {
            if (ld) return sf_index(t);
            return t->kind == TypeKind::Float ? 5 : Cuda::device() && t->size == 16 ? 0 : 4;
        };
#endif
        if (row != std::end(float_members))
#if FTLC_CUDA
            v = fl                          ? row->v[column()]
#else
            v = fl                          ? row->v[ld ? sf_index(t) : t->kind == TypeKind::Float ? 5 : 4]
#endif
                : m == "digits"             ? digits
                : m != "digits10"           ? 0
                : t->kind == TypeKind::Bool ? 0
                                            : i64(digits * 0.30102999566398120);
        else if (m == "is_signed") v = fl || (!u && t->kind != TypeKind::Bool);
        else if (m == "is_integer" || m == "is_exact") v = !fl;
        else if (m == "is_specialized" || m == "is_bounded") v = 1;
        else if (m == "has_infinity" || m == "has_quiet_NaN" || m == "has_signaling_NaN" || m == "is_iec559")
            v = fl;
        else if (m == "is_modulo") v = !fl && u && t->kind != TypeKind::Bool;
        else if (m == "radix") v = 2;
        else if (m == "round_style" || m == "has_denorm")
            v = fl ? 1 : 0;
        else if (m == "tinyness_before" || m == "has_denorm_loss") v = 0;
        else if (m == "traps")
            v = !fl && t->kind != TypeKind::Bool;
        else fatal(loc, "no member named '{}' in 'std::numeric_limits'", m);
        bool is_bool = m.starts_with("is_") || m.starts_with("has_");
        if ((!t->is_arith() && !i128 && !ld) || t->is_enum || t->mem_of) v = 0;
        return int_lit(v, is_bool ? bool_type : int_type, loc);
    }
    if (cxx() && Types::unqual(t)->kind == TypeKind::Struct && !i128) {
        Type* ct = Types::unqual(t);
        Vec<Expr*> none;
        Var* tmp = prvalue_temp(ct, loc);
        Expr* c = construct(ct, var_ref(tmp, loc), none, loc);
        if (!c) c = aggregate_init(var_ref(tmp, loc), paren_list(none, loc));
        temp_dtor(tmp);
        return comma(c, var_ref(tmp, loc));
    }
    if (cxx() && (t->is_ptr() || t->mem_of)) return cast(int_lit(0, int_type, loc), Types::unqual(t));
    if (!t->is_arith() && !i128)
        fatal(loc, "numeric_limits<{}> is not specialized", Types::display(t));
    if (t->is_enum) return int_lit(0, t, loc);
    if (t->is_float()) {
        bool f32 = t->kind == TypeKind::Float;
        static const struct { StringView m; f64 flt, dbl; } values[] = {
            {"max", 3.4028234663852886e38, 1.7976931348623157e308},
            {"min", 1.1754943508222875e-38, 2.2250738585072014e-308},
            {"lowest", -3.4028234663852886e38, -1.7976931348623157e308},
            {"epsilon", 1.1920928955078125e-07, 2.220446049250313e-16},
            {"infinity", __builtin_huge_val(), __builtin_huge_val()},
            {"denorm_min", 1.401298464324817e-45, 4.9406564584124654e-324},
            {"round_error", 0.5, 0.5},
            {"signaling_NaN", snan_bits(), snan_bits()},
            {"quiet_NaN", __builtin_nan(""), __builtin_nan("")}};
        Expr* f = mk(ExprKind::Float, f32 ? t : double_type, loc);
        const auto* row = find_if(values, [&](const auto& r) { return r.m == m; });
        f->fval = row == std::end(values) ? 0.0 : f32 ? row->flt : row->dbl;
        return f;
    }
    if (i128) {
        u64 hi = m == "max" ? (u ? ~0ULL : ~0ULL >> 1) : m == "min" || m == "lowest" ? (u ? 0 : 1ULL << 63) : 0;
        Vec<u64> limbs{m == "max" ? ~0ULL : 0, hi};
        return limb_list(limbs, t, loc);
    }
    i64 mx = u ? (bits == 64 ? -1 : i64((1ULL << bits) - 1))
               : i64((1ULL << (bits - 1)) - 1);
    i64 mn =
        u ? 0 : (bits == 64 ? i64(0x8000000000000000ULL) : -(i64(1) << (bits - 1)));
    if (t->kind == TypeKind::Bool) mx = 1, mn = 0;
    return int_lit(m == "max" ? mx : m == "min" || m == "lowest" ? mn : 0, t, loc);
}

Expr* Parser::finish_named_cast(StringView name, Type* ty, Expr* v, SrcLoc loc) {
    if (cxx() && (ty->kind == TypeKind::Ref || ty->kind == TypeKind::Ptr) && ty->base->is_struct())
        complete_lazy(ty->base);
    if (name == "dynamic_cast") return dynamic_cast_to(v, ty, loc);
    if (cxx() && !in_runtime()) {
        bool ptrs = ty->kind == TypeKind::Ptr && v->ty->kind == TypeKind::Ptr && !ty->mem_of && !v->ty->mem_of;
        const char* bad = nullptr;
        auto pointee_cv = [](const Type* p) {
            u8 cv = p->pcv;
            for (const Type* b = p->base; b && b->kind == TypeKind::Array; b = b->base) cv |= b->base ? b->base->cv : 0;
            return cv;
        };
        if (name != "const_cast" && ptrs && (pointee_cv(v->ty) & ~pointee_cv(ty)))
            bad = name == "static_cast" ? "invalid 'static_cast' from type '%s' to type '%s'"
                                        : "'reinterpret_cast' from type '%s' to type '%s' casts away qualifiers";
        else if (name == "static_cast" && !ty->mem_of && !v->ty->mem_of
                 && (ty->kind == TypeKind::Ptr
                         ? (v->ty->is_arith() || (ty->nullp && !v->ty->nullp)) && !null_ptr_const(v)
                                               : v->ty->kind == TypeKind::Ptr && ty->is_arith() && ty->kind != TypeKind::Bool))
            bad = "invalid 'static_cast' from type '%s' to type '%s'";
        else if (name == "reinterpret_cast" && (ty->is_arith() || is_sf(ty)) && (v->ty->is_float() || ty->is_float() || is_sf(v->ty) || is_sf(ty))
                 && !same_type(Types::unqual(ty), Types::unqual(v->ty)))
            bad = "invalid cast from type '%s' to type '%s'";
        else if (name == "reinterpret_cast"
                 && (ty->nullp
                     || (v->ty->mem_of && !ty->mem_of && ty->kind != TypeKind::Ref
                         && (v->ty->base->kind != TypeKind::Func || ty->is_arith()))
                     || (v->ty->kind == TypeKind::Ptr && !v->ty->mem_of
                         && (ty->mem_of
                             || (ty->is_arith() ? ty->kind == TypeKind::Bool || ty->is_enum || ty->size < v->ty->size
                                                : v->ty->nullp && ty->kind == TypeKind::Ptr)))))
            bad = "invalid cast from type '%s' to type '%s'";
        auto similar = [&](auto& self, Type* a, Type* b) -> bool {
            a = Types::unqual(a);
            b = Types::unqual(b);
            if (a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr && !a->mem_of && !b->mem_of)
                return self(self, a->base, b->base);
            if (a->kind == TypeKind::Array && b->kind == TypeKind::Array)
                return a->count == b->count && self(self, a->base, b->base);
            return same_type(a, b);
        };
        if (!bad && name == "const_cast" && ptrs && !v->ty->nullp && !similar(similar, ty->base, v->ty->base))
            bad = "invalid 'const_cast' from type '%s' to type '%s'";
        if (!bad && name == "const_cast" && !ty->mem_of && (ty->is_arith() || ty->is_class()))
            bad = "invalid use of 'const_cast' from type '%s' to type '%s'";
        if (!bad && name == "const_cast" && ty->mem_of && v->ty->mem_of && !v->ty->nullp
            && (ty->kind != v->ty->kind || !same_type(Types::unqual(ty->mem_of), Types::unqual(v->ty->mem_of))
                || !similar(similar, ty->base, v->ty->base)))
            bad = "invalid 'const_cast' from type '%s' to type '%s'";
        if (!bad && name == "static_cast" && !static_cast_classes_ok(v, ty)) {
            Type* to = ty->kind == TypeKind::Ref || ty->kind == TypeKind::Ptr ? ty->base : nullptr;
            Type* from = ty->kind == TypeKind::Ref ? v->ty : v->ty->kind == TypeKind::Ptr ? v->ty->base : nullptr;
            u32 off = 0;
            bool via_vbase = to && from && !ty->mem_of && to->is_struct() && from->is_struct() && to->sd != from->sd
                && is_base_of(from, to, nullptr) && vbase_path(from, to, &off);
            bad = via_vbase ? "invalid 'static_cast' from type '%s' to type '%s': the base is virtual"
                            : "invalid 'static_cast' from type '%s' to type '%s'";
        }
        if (!bad && name == "static_cast" && ptrs && !v->ty->nullp
            && ((ty->base->kind == TypeKind::Func) != (v->ty->base->kind == TypeKind::Func)
                || (ty->base->kind == TypeKind::Func && !same_or_drops_nx(v->ty->base, ty->base))))
            bad = "invalid 'static_cast' from type '%s' to type '%s'";
#if !FTLC_CUDA
        if (!bad && name == "static_cast" && ty->kind == TypeKind::Ref && !ty->rref
            && !((ty->pcv | ty->base->cv) & Type::cv_const) && same_type(Types::unqual(ty->base), Types::unqual(v->ty))
            && obj_const(v) && (!fn_ || (!fn_->inst_of && !(fn_->cls && fn_->cls->is_struct() && fn_->cls->sd->tmpl)))) {
#endif
#if FTLC_CUDA
        if (!bad && name == "static_cast" && ty->kind == TypeKind::Ref && !((ty->pcv | ty->base->cv) & Type::cv_const)
            && same_type(Types::unqual(ty->base), Types::unqual(v->ty)) && (obj_const(v) || (!ty->rref && v->xvalue))
            && (!fn_ || (!fn_->inst_of && !(fn_->cls && fn_->cls->is_struct() && fn_->cls->sd->tmpl)))) {
#endif
            if (sfinae_fails()) return int_lit(0, unref(ty), loc);
#if FTLC_CUDA
            fatal(v->loc, "invalid 'static_cast' from {}type '{}{}' to type '{}'", v->xvalue ? "an rvalue of " : "",
                  obj_const(v) ? "const " : "", Types::display(Types::unqual(v->ty)), Types::display(ty));
#else
            fatal(v->loc, "invalid 'static_cast' from type 'const {}' to type '{}'",
                  Types::display(Types::unqual(v->ty)), Types::display(ty));
#endif
        }
        if (!bad && scalar_prvalue_to_lref(ty, v))
            bad = "invalid cast of a prvalue expression of type '%s' to type '%s'";
        u8 rcv = ty->kind == TypeKind::Ref ? (ty->pcv | ty->base->cv) & (Type::cv_const | Type::cv_volatile) : 0;
        if (!bad && ty->kind == TypeKind::Ref && comma_last(v)->bit_width
            && (name != "static_cast" || (!ty->rref && rcv != Type::cv_const)))
            bad = "cannot bind bit-field of type '%s' to '%s'";
        if (bad && sfinae_fails()) return int_lit(0, unref(ty), loc);
        if (bad) fatal_printf(v->loc, bad, Types::display(v->ty).c_str(), Types::display(ty).c_str());
    }
    if (ty->kind == TypeKind::Ref && comma_last(v)->bit_width) {
        Var* t = new_temp(v->ty, v->loc);
        v = comma(assign(var_ref(t, v->loc), v), var_ref(t, v->loc));
    }
    if (name == "static_cast" && ty->kind == TypeKind::Ref && ty->rref && v->kind == ExprKind::Int && v->var
        && !v->var->global && same_type(Types::unqual(ty->base), Types::unqual(v->ty)))
        v = var_ref(v->var, v->loc);
    if (name == "static_cast" && ty->kind == TypeKind::Ref && ty->rref && v->is_lvalue()
        && same_type(Types::unqual(ty->base), Types::unqual(v->ty))) {
#if FTLC_CUDA
        u8 has = (obj_const(v) ? Type::cv_const : 0) | (obj_vol(v) ? Type::cv_volatile : 0);
        if (u8 all = has | ty->pcv; all != has && !v->bit_width)
            v = pointee_obj(v->ty, un(ExprKind::Cast, ptr(Types::qual(v->ty, all)), addr_of(v)));
#else
        if ((ty->pcv & Type::cv_const) && !v->bit_width && !obj_const(v))
            v = pointee_obj(v->ty, un(ExprKind::Cast, ptr(Types::qual(v->ty, Type::cv_const)), addr_of(v)));
#endif
        return as_xvalue(v);
    }
    if (name == "static_cast" && ty->kind == TypeKind::Ref && ty->rref && v->is_lvalue()
        && ty->base->is_struct() && v->ty->is_struct() && v->ty->sd != ty->base->sd
        && is_base_of(ty->base, v->ty, nullptr))
#if FTLC_CUDA
        return as_xvalue(cast(v, ref(pointee(ty))));
#else
        return as_xvalue(cast(v, ref(ty->base)));
#endif
    if (name == "static_cast" && cxx())
        if (Expr* r = downcast(v, ty, loc)) return r;
    bool same_cls = v->ty->is_class() && v->ty->sd == ty->sd;
    if (name == "static_cast" && cxx() && same_cls && ty->cv && !v->is_lvalue() && !in_runtime()) {
        Expr* r = arena().make<Expr>(*v);
        r->ty = ty;
        return r;
    }
    if (name == "static_cast" && cxx() && ty->is_class() && (!same_cls || (v->is_lvalue() && !in_runtime()))) {
        Var* tmp = prvalue_temp(ty, loc);
        Vec<Expr*> args{v};
        if (Expr* c = construct(ty, var_ref(tmp, loc), args, loc)) {
            temp_dtor(tmp);
            return comma(c, var_ref(tmp, loc));
        }
        if (ty->is_struct()) {
            Expr* list = paren_list(args, loc);
            if (Expr* c = aggregate_init(var_ref(tmp, loc), list)) {
                temp_dtor(tmp);
                return comma(c, var_ref(tmp, loc));
            }
        }
    }
    if (name == "static_cast" && cxx() && ty->is_vector() && v->ty->is_class()) {
        Var* tmp = owned_temp(ty, loc);
        Vec<Expr*> args{v};
        Expr* init = vector_init(tmp, args, nullptr, loc);
        return comma(init, var_ref(tmp, loc));
    }
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Array) {
        Expr* list = mk(ExprKind::InitList, void_type, loc);
        list->args().push_back(v);
        list->lv_comma = true;
        paren_array_elems(ty, list);
        Type* at = complete_array(ty, list);
        Var* tmp = prvalue_temp(at, loc);
        temp_dtor(tmp);
        Expr* init = class_array_init(var_ref(tmp, loc), list, loc);
        if (at->count > 1 && !needs_construction(at->base->elem()))
            init = comma(zero_bytes(var_ref(tmp, loc), loc), init);
        return comma(init, var_ref(tmp, loc));
    }
    if (name == "static_cast" && cxx() && string_ref_from_value(ty, v)) v = cast(v, string_type);
    bool lib_up = ty->kind == TypeKind::Ref && lib_base_of(ty->base, v->ty);
    if (Expr* b = lib_up && ty->rref && name == "static_cast" && !obj_const(v) ? lib_subobject(v) : nullptr) return as_xvalue(b);
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Ref && !ty->rref && ty->base->is_struct() && !lib_up
        && v->ty->is_class() && v->ty->sd != ty->base->sd && !is_base_of(ty->base, v->ty, nullptr)
        && !is_base_of(v->ty, ty->base, nullptr)) {
        if (Expr* c = ref_conversion(v, ty->base, ty, true)) return deref(upcast(addr_of(c), ty->base, true), loc);
    }
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Ref && (ty->rref || (ty->pcv & Type::cv_const))
        && (((ty->base->is_class() || (ty->base->is_struct() && v->ty->is_class() && !lib_up)) && ty->base->sd && v->ty->kind != TypeKind::Void
             && (!v->ty->is_class()
                 || (v->ty->sd != ty->base->sd && !is_base_of(ty->base, v->ty, nullptr) && !is_base_of(v->ty, ty->base, nullptr))))
            || (ty->base->is_arith() && v->ty->is_arith() && !same_type(Types::unqual(ty->base), Types::unqual(v->ty))))) {
        if (v->ty->is_class() && ty->base->is_struct())
            if (Expr* c = ref_conversion(v, ty->base, ty, true)) {
                Expr* r = deref(upcast(addr_of(c), ty->base, true), loc);
                return ty->rref ? as_xvalue(r) : r;
            }
        Type* ct = Types::unqual(ty->base);
        Var* tmp = new_temp(ct, loc);
        Vec<Expr*> args{v};
        if (Expr* c = ct->is_class() ? construct(ct, var_ref(tmp, loc), args, loc)
                                     : assign(var_ref(tmp, loc), cast(rvalue(v), ct))) {
            temp_dtor(tmp);
            Expr* r = !ty->rref
                ? comma(c, deref(cast(addr_of(var_ref(tmp, loc)), ptr(qual(ct, ty->pcv))), loc))
                : comma(c, as_xvalue(ty->pcv ? deref(cast(addr_of(var_ref(tmp, loc)), ptr(qual(ct, ty->pcv))), loc)
                                             : var_ref(tmp, loc)));
            if (decltype_depth_) decltype_types_[r] = ty;
            return r;
        }
    }
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Ref && v->ty->is_class() && !ty->base->is_class())
        if (Expr* p = ref_user_conversion(v, ty, true)) return deref(p, loc);
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Ref && ty->base->is_struct() && v->ty->is_struct()
        && (sfinae_ || soft_depth > 0 || !in_runtime()) && v->ty->sd != ty->base->sd && !is_base_of(ty->base, v->ty, nullptr)
        && !is_base_of(v->ty, ty->base, nullptr) && !lib_base_type(v->ty) && !is_dependent(v->ty) && !is_dependent(ty->base)) {
        if (Expr* p = ref_user_conversion(v, ty, true)) return deref(p, loc);
        if (Expr* c = ref_conversion(v, ty->base, ty, true)) return c;
        if (Func* m = conv_op_to(v, ty->base, true); m && m->ty->base->kind == TypeKind::Ref
            && (!m->is_explicit || unref(m->ty->base)->sd == ty->base->sd)) {
            Expr* c = call_func(m, {v}, loc);
            return deref(upcast(addr_of(c), ty->base, true), loc);
        }
        if (sfinae_fails()) return int_lit(0, unref(ty), loc);
        fatal(v->loc, "invalid 'static_cast' from type '{}' to type '{}'", Types::display(v->ty), Types::display(ty));
    }
    if (name == "static_cast" && cxx() && ty->kind == TypeKind::Ref && !ty->rref && !((ty->pcv | ty->base->cv) & Type::cv_const)
        && !v->ty->is_class() && v->ty->kind != TypeKind::Func && v->kind != ExprKind::FuncRef && !in_runtime()
#if FTLC_CUDA
        && !is_dependent(v->ty) && !is_dependent(ty->base) && !same_but_cv(ty->base, v->ty)) {
#else
        && !is_dependent(v->ty) && !is_dependent(ty->base) && !same_type(Types::unqual(ty->base), Types::unqual(v->ty))) {
#endif
        if (sfinae_fails()) return int_lit(0, unref(ty), loc);
        fatal(v->loc, "invalid 'static_cast' from type '{}' to type '{}'", Types::display(v->ty), Types::display(ty));
    }
    if (name == "const_cast" && cxx()) {
        if (ty->kind == TypeKind::Ref)
            if (Var* o = folded_object(v)) v = use_var(o, loc);
        Expr* p = ty->kind == TypeKind::Ref && v->is_lvalue() ? cast(addr_of(v), ptr(qual(ty->base, ty->pcv)))
            : ty->is_ptr()                                    ? cast(v, ty)
                                                              : nullptr;
        if (p) {
            Var* t = new_temp(p->ty, loc);
            Expr* r = var_ref(t, loc);
            if (ty->kind == TypeKind::Ref && ty->rref)
                return comma(assign(var_ref(t, loc), p), as_xvalue(deref(r, loc)));
            Expr* c = comma(assign(var_ref(t, loc), p), ty->is_ptr() ? r : deref(r, loc));
            c->lv_comma = ty->kind == TypeKind::Ref;
            return c;
        }
    }
    if (name == "reinterpret_cast" && cxx() && ty->kind == TypeKind::Ref && ty->rref && v->is_lvalue()
        && !v->bit_width)
        return as_xvalue(deref(reinterpreted(cast(addr_of(v), ptr(qual(ty->base, ty->pcv))), v), loc));
    if (name == "reinterpret_cast" && cxx() && ty->kind == TypeKind::Ref && v->is_lvalue()
        && (v->ty->is_class() || ty->base->is_class()) && !v->bit_width)
        return deref(reinterpreted(cast(cast(addr_of(v), ptr(void_type)), ptr(qual(ty->base, ty->pcv))), v), loc);
    if (name == "reinterpret_cast" && cxx() && ty->is_ptr() && v->ty->is_ptr() && !ty->mem_of && ty->base->is_struct())
        return reinterpreted(cast(cast(rvalue(v), ptr(void_type)), ty), v);
    if (name == "reinterpret_cast" && !in_runtime() && ty->kind == TypeKind::Ptr && ty->base && ty->base->kind == TypeKind::Func
        && !ty->mem_of && v->kind == ExprKind::FuncRef && sig_key(visible_func_type(v->fn)) != sig_key(ty->base))
        fp_open_.insert(sig_key(ty->base));
    Expr* made = explicit_cast(v, ty);
    return name == "reinterpret_cast" && cxx() ? reinterpreted(made, v) : made;
}

Expr* Parser::reinterpreted(Expr* e, const Expr* from) {
    Expr* c = e;
    while (c != from && c->kind == ExprKind::Deref) c = c->a;
    const Type* t = from->ty->is_ptr() ? from->ty->base : from->ty;
    if (c != from && c->kind == ExprKind::Cast && c->ty->is_ptr() && c->a->ty->is_ptr()
        && !same_type(Types::unqual(c->ty->base), Types::unqual(const_cast<Type*>(t))))
        c->bit_offset = Expr::reinterpreting;
    return e;
}

Expr* Parser::exception_ptr_call(StringView name, Type* pt, Type* et, Vec<Expr*>& a, SrcLoc loc) {
    if (name == "rethrow_exception") {
        Var* p = new_temp(ptr(pt), loc);
        Expr* x = arg_at(a, 0);
        Expr* seq = assign(var_ref(p, loc), addr_of(x->is_lvalue() ? x : materialize(x)));
        Expr* px = deref(var_ref(p, loc), loc);
        seq = comma(seq, assign(var_ref(exc_obj_, loc), member(px, member_off(pt, HookId::exc_obj), ptr(void_type))));
        px = deref(var_ref(p, loc), loc);
        seq = comma(seq, assign(var_ref(exc_type_, loc), member(px, member_off(pt, HookId::exc_type), int_type)));
        seq = comma(seq, exc_pin(var_ref(exc_obj_, loc), loc));
        seq = comma(seq, assign(var_ref(exc_active_, loc), int_lit(1, int_type, loc)));
        return comma(seq, call(throw_point_, {}, loc));
    }
    if (name == "make_exception_ptr" && !et && !decltype_depth_ && arg_at(a, 0)->ty->is_class()
        && !nothrow_special(arg_at(a, 0)->ty, 1))
        return lib_call("__ftl_make_eptr_copy", {arg_at(a, 0)}, loc);
    Var* r = prvalue_temp(pt, loc);
    Expr* seq;
    if (name == "current_exception") {
        seq = comma(
            assign(member(var_ref(r, loc), member_off(pt, HookId::exc_obj), ptr(void_type)), var_ref(exc_hobj_, loc)),
            assign(member(var_ref(r, loc), member_off(pt, HookId::exc_type), int_type), var_ref(exc_htype_, loc))
        );
        seq = comma(seq, exc_pin(var_ref(exc_hobj_, loc), loc));
    } else {
        Expr* x = arg_at(a, 0);
        if (!et && (x->ty->kind == TypeKind::Array || x->ty->kind == TypeKind::Func)) x = rvalue(x);
        Type* t = Types::unqual(et ? et : x->ty);
        Var* p = new_temp(ptr(t), loc);
        seq = decltype_depth_ ? int_lit(0, int_type, loc) : exc_alloc(p, t, loc);
        Expr* obj = un(ExprKind::Deref, t, var_ref(p, loc));
        seq = comma(seq, !t->is_class() ? assign(obj, et ? cast(rvalue(x), t) : x)
                             : decltype_depth_ && !x->is_lvalue() ? x : copy_into(obj, x, loc, true));
        seq = comma(
            seq, assign(member(var_ref(r, loc), member_off(pt, HookId::exc_obj), ptr(void_type)), cast(var_ref(p, loc), ptr(void_type)))
        );
        seq = comma(seq, assign(member(var_ref(r, loc), member_off(pt, HookId::exc_type), int_type), int_lit(exc_type_id(t), int_type, loc)));
    }
    temp_dtor(r);
    return comma(seq, var_ref(r, loc));
}

Expr* Parser::finish_alignof(Expr* x, Type* t, SrcLoc loc) {
    if (t->kind == TypeKind::Ref) t = t->base;
    if (x && x->kind == ExprKind::FuncRef && x->fn) {
        u32 a = target_function_align;
        if (auto it = prog_.fn_align.find(x->fn); it != prog_.fn_align.end()) a = max(a, it->second);
        return int_lit(a, ulong_type, loc);
    }
    u32 al = t->align;
    if (x && x->kind == ExprKind::Var) al = max<u32>(al, x->var->align);
    if (x && x->kind == ExprKind::Member && x->a->ty->is_struct()) {
        auto el = [](Type* t) { while (t->kind == TypeKind::Array) t = t->base; return Types::unqual(t); };
        for (const Field& f : x->a->ty->sd->fields)
            if (f.offset == x->ival && !f.bit_width && f.ty->size == x->ty->size && same_type(el(f.ty), el(x->ty)))
                if (f.packed_align) return int_lit(f.packed_align, ulong_type, loc);
                else al = max(al, f.align);
    }
    while (t->kind == TypeKind::Array) t = t->base, al = max(al, t->align);
    return int_lit(al, ulong_type, loc);
}

Expr* Parser::finish_decay_copy(Expr* e, SrcLoc loc) {
    Type* ty = unref(e->ty);
    if (ty->kind == TypeKind::Array) ty = decay(e)->ty;
    if (ty->kind == TypeKind::Func) ty = ptr(ty);
    ty = Types::unqual(ty);
    if (ty->is_scalar()) {
        Expr* r = cast(rvalue(e), ty);
        if (r->kind == ExprKind::Int) return int_lit(r->ival, ty, loc);
        return r->kind == ExprKind::Float ? r : un(ExprKind::Cast, ty, r);
    }
    if (ty->is_owning()) {
        Var* tmp = owned_temp(ty, loc);
        Vec<Expr*> args{e};
        Expr* init = ty->is_string() ? assign(var_ref(tmp, loc), e) : vector_init(tmp, args, nullptr, loc);
        return comma(init, var_ref(tmp, loc));
    }
    Var* tmp = prvalue_temp(ty, loc);
    Vec<Expr*> args{e};
    Expr* c = e->is_lvalue() ? construct(ty, var_ref(tmp, loc), args, loc) : nullptr;
    if (!c) c = init_object(tmp, e, loc);
    temp_dtor(tmp);
    return comma(c, var_ref(tmp, loc));
}

Expr* Parser::scalar_functional_cast(Type* ty, const Vec<Expr*>& args, SrcLoc loc) {
#if FTLC_CUDA
    if (ty->kind == TypeKind::Dep) return dependent_value_ref(loc);
#else
    if (in_pattern_ && ty->kind == TypeKind::Dep && args.empty()) return dependent_value_ref(loc);
#endif
    if (args.size() > 1) fatal(loc, "too many arguments for a functional cast to a scalar");
    if (args.empty() && ty->kind == TypeKind::Ref && cxx())
        fatal(loc, "invalid value-initialization of reference type '{}'", Types::display(ty));
    if (args.empty() || (ty->is_arith() && args[0]->ty->is_arith()))
        return explicit_cast(args.empty() ? int_lit(0, int_type, loc) : args[0], ty);
    return finish_cast(ty, args[0], loc);
}

Expr* Parser::finish_class_cast(Type* ty, Vec<Expr*>& args, Expr* list, bool is_const, SrcLoc loc) {
    complete_lazy(ty);
    if (cxx()) check_abstract(ty, 0, loc, nullptr, true);
    if (!list) {
        if (args.empty() && ty->is_class() && ty->sd && deleted_default_ctors_.contains(ty->sd)) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, ty}});
            fatal(loc, "call to deleted default constructor of '{}'{}", Types::display(ty), deleted_special_reason(ty, SmCtor));
        }
        if (args.empty() && ty->is_class() && ty->sd && !ty->sd->polymorphic && !has_user_ctor(ty)
            && none_of(ty->sd->fields, [](const Field& f) { return f.init_pos != 0; })) {
            list = mk(ExprKind::InitList, void_type, loc);
            list->lv_comma = true;
        }
    }
    if (is_ctad_placeholder(ty)) ty = ctad_deduce(ty, args, loc, !list);
    if (Type* a = args.size() == 1 && !list ? Types::unqual(unref(args[0]->ty)) : nullptr;
        a && a->is_struct() && a->sd != ty->sd
        && (is_vector_like(ty) || is_cxx_gvec(ty)) && (is_vector_like(a) || is_cxx_gvec(a)))
        return explicit_cast(args[0], ty);
    if (!list && args.size() == 1 && args[0]->kind == ExprKind::InitList && is_init_list(ty))
        return make_init_list(ty, args[0], loc);
    if (!ty->is_class() || !ty->sd)
        fatal(loc, "class template argument deduction does not yield a class type");
#if FTLC_CUDA
    if (cxx() && !ty->sd->complete && !is_dependent(ty)) {
        complete_lazy(ty);
        if (!ty->sd->complete) fatal(loc, "invalid use of incomplete type '{}'", Types::display(ty));
    }
#endif
    if (sfinae_ && ty->sd->polymorphic && first_pure(ty)) sfinae_fail_ = true;
    if (Expr* p = same_class_prvalue(ty, args, list != nullptr)) return p;
    Var* tmp = prvalue_temp(ty, loc);
    last_ctor_ = nullptr;
    Expr* c = list   ? list_init(ty, var_ref(tmp, loc), list, loc)
        : args.empty() ? value_construct(ty, var_ref(tmp, loc), loc)
                       : construct(ty, var_ref(tmp, loc), args, loc);
    temp_ctor_access(ty, loc);
    if (c && !list && args.empty() && ty->sd->polymorphic && ty->sd->vbases.empty() && !has_user_ctor(ty))
        c = comma(bin(ExprKind::Assign, ty, var_ref(tmp, loc), mk(ExprKind::InitList, ty, loc)), c);
    if (c && list && list->lv_comma && list->args().empty() && args.empty()
        && (any_of(ty->sd->bases, [&](const BaseSpec& b) { return has_user_ctor(b.ty); })
            || any_of(ty->sd->fields, [&](const Field& f) { return has_user_ctor(f.ty->elem()); })))
        c = comma(bin(ExprKind::Assign, ty, var_ref(tmp, loc), mk(ExprKind::InitList, ty, loc)), c);
    if (!c) c = aggregate_init(var_ref(tmp, loc), list ? list : paren_list(args, loc));
    temp_dtor(tmp);
    Expr* r = comma(c, var_ref(tmp, loc));
    if (is_const && cxx()) {
        tmp->cv |= Var::obj_const;
        r->ty = r->b->ty = Types::qual(ty, Type::cv_const);
    }
    return r;
}

Expr* Parser::own_fp_class_builtin(StringView m, SrcLoc loc) {
    if (fold_wide()) return nullptr;
    usize at = pos_++;
    Vec<Expr*> a = parse_args();
    Type* t = a.size() == 1 ? unqualified_type(Types::unqual(a[0]->ty), false) : nullptr;
    bool ld_inf = m == "isinf" && t && (is_sf(t) || (t->is_float() && t != double_type && t != float_type));
    if (t != double_type && t != float_type && !ld_inf) return pos_ = at, nullptr;
    bool dbl = t == double_type;
    Var* v = new_temp(t, loc);
    Expr* set = assign(var_ref(v, loc), rvalue(a[0]));
    if (ld_inf) {
        auto inf = [&](f64 x) {
            Expr* f = mk(ExprKind::Float, double_type, loc);
            f->fval = x;
            return binary(ExprKind::Eq, var_ref(v, loc), cast(f, t), loc);
        };
        return comma(set, binary(ExprKind::BitOr, inf(__builtin_inf()), inf(-__builtin_inf()), loc));
    }
    if (m == "isnan") return comma(set, binary(ExprKind::Ne, var_ref(v, loc), var_ref(v, loc), loc));
    Type* bt = dbl ? long_type : int_type;
    Type* ut = dbl ? ulong_type : uint_type;
    Expr* bits = deref(cast(addr_of(var_ref(v, loc)), ptr(bt)), loc);
    if (m == "signbit") return comma(set, binary(ExprKind::Lt, bits, int_lit(0, bt, loc), loc));
    Expr* mag = binary(ExprKind::Shl, cast(bits, ut), int_lit(1, int_type, loc), loc);
    Expr* inf = int_lit(dbl ? i64(0xffe0000000000000UL) : 0xff000000, ut, loc);
    return comma(set, binary(m == "isinf" ? ExprKind::Eq : ExprKind::Lt, mag, inf, loc));
}

Vec<Expr*> Parser::builtin_args(StringView name, usize n, SrcLoc loc) {
    next();
    Vec<Expr*> a = parse_args();
    if (a.size() != n) fatal(loc, "%.*s expects %zu argument%s", int(name.size()), name.data(), n, n == 1 ? "" : "s");
    return a;
}

bool Parser::static_cast_classes_ok(Expr* v, Type* ty) {
    if (v->kind == ExprKind::FuncRef || (!mfp_overloads_.empty() && mfp_overloads_.contains(v)))
        return true;
    if (ty->kind == TypeKind::Ref && !ty->rref && !(ty->pcv & Type::cv_const) && v->ty->is_scalar()
        && ty->base->is_scalar() && !same_type(Types::unqual(ty->base), Types::unqual(v->ty)))
        return false;
    Type *to = nullptr, *from = nullptr;
    bool mp = ty->mem_of && v->ty->mem_of && !v->ty->nullp;
    if (v->ty->mem_of && !v->ty->nullp && !ty->mem_of && ty->kind != TypeKind::Bool && ty->kind != TypeKind::Void
        && ty->kind != TypeKind::Ref)
        return false;
    if (mp && ty->kind != TypeKind::Ptr && v->ty->kind != TypeKind::Ptr
        && (!same_type(Types::unqual(ty->base), Types::unqual(v->ty->base)) || (v->ty->base->cv & ~ty->base->cv)))
        return false;
    if (mp && ty->kind == TypeKind::Ptr && v->ty->kind == TypeKind::Ptr && ty->pcv != v->ty->pcv)
        return false;
    if (mp) to = ty->mem_of, from = v->ty->mem_of;
    else if (ty->kind == TypeKind::Ref && v->is_lvalue()) to = ty->base, from = v->ty;
    else if (ty->kind == TypeKind::Ptr && v->ty->kind == TypeKind::Ptr && !ty->mem_of && !v->ty->mem_of && !v->ty->nullp)
        to = ty->base, from = v->ty->base;
    if (!mp && to && from && ty->kind == TypeKind::Ptr && to->kind != TypeKind::Void && from->kind != TypeKind::Void
        && to->kind != TypeKind::Func && !(to->is_struct() && from->is_struct()))
        return qual_converts(v->ty, ty);
    if (!to || !from || !to->is_struct() || !from->is_struct() || !to->sd->complete || !from->sd->complete)
        return true;
    u8 fcv = (obj_const(v) ? Type::cv_const : 0) | (obj_vol(v) ? Type::cv_volatile : 0);
    if (ty->kind == TypeKind::Ref && (fcv & ~ty->pcv) && (to->sd == from->sd || is_base_of(to, from, nullptr)
                                                          || is_base_of(from, to, nullptr)))
        return false;
    if (!to->sd->user_class || !from->sd->user_class) return true;
    if (to->sd == from->sd) return true;
    u32 off;
    if (is_base_of(from, to, nullptr)) return mp ? mem_ptr_base(from, to) : base_subobjects(from, to) == 1 && !vbase_path(from, to, &off);
    if (is_base_of(to, from, nullptr)) return !mp || mem_ptr_base(to, from);
    return !mp && ty->kind != TypeKind::Ptr;
}

Expr* Parser::downcast(Expr* v, Type* ty, SrcLoc loc) {
    u32 off = 0;
    Type* d = ty->kind == TypeKind::Ref || ty->kind == TypeKind::Ptr ? ty->base : nullptr;
    Type* b = ty->kind == TypeKind::Ref ? v->ty : (v->ty->kind == TypeKind::Ptr ? v->ty->base : nullptr);
    if (!d || !b || !d->is_struct() || !b->is_struct() || d->sd == b->sd
        || !(is_base_of(b, d, &off) || lib_base_of(b, d, &off)))
        return nullptr;
    if (b->is_class()) check_base_access(b, d, v->loc);
    if (off || ty->rref) {
        if (ty->kind == TypeKind::Ref && designates_lvalue(v)) {
            Expr* p = cast(
                bin(ExprKind::Sub, ptr(char_type), cast(addr_of(v), ptr(char_type)),
                    int_lit(off, long_type)),
                ptr(Types::qual(d, ty->pcv & (Type::cv_const | Type::cv_volatile)))
            );
            return ty->rref ? as_xvalue(pointee_obj(d, p)) : pointee_obj(d, p);
        }
        if (ty->kind == TypeKind::Ptr) {
            Var* t = new_temp(v->ty, loc);
            Expr* c = mk(ExprKind::Cond, ty, loc);
            c->a = bin(ExprKind::Ne, cmp_type(), var_ref(t, loc), int_lit(0, v->ty));
            c->b = cast(
                bin(ExprKind::Sub, ptr(char_type), cast(var_ref(t, loc), ptr(char_type)),
                    int_lit(off, long_type)),
                ty
            );
            c->c = cast(int_lit(0, long_type), ty);
            return comma(assign(var_ref(t, loc), v), c);
        }
    }
    return nullptr;
}

Expr* Parser::bitg_ll_call(StringView name, Expr* x, Expr* fb, SrcLoc loc) {
    Expr* r = call(rt(String(name.substr(0, name.size() - 1)) + "ll"), {cast(x, ulong_type)}, loc);
    if (!fb) return r;
    if (name[11] == 'l') r = bin(ExprKind::Sub, int_type, r, int_lit(64 - int_width(x->ty), int_type, loc));
    return select(int_type, bin(ExprKind::Ne, cmp_type(), x, int_lit(0, x->ty, loc)), r, fb, loc);
}

Expr* Parser::gcc_builtin(StringView name, SrcLoc loc) {
    auto bit_operand = [&](Expr* x) {
        x = rvalue(x);
        if (!(x->ty->is_integer() || is_i128(x->ty)) || !int_unsigned(x->ty) || x->ty->kind == TypeKind::Bool)
            fatal(loc, "argument 1 of '{}' must be an unsigned integer", name);
        return x;
    };
    if (name == "__builtin_object_size" || name == "__builtin_dynamic_object_size") {
        auto a = builtin_args(name, 2, loc);
        i64 type = const_int(a[1]);
        struct Extent {
            i64 whole = -1, off = 0, sub_end = -1;
        } x;
        auto complete = [](const Type* t) { return t->size && !(t->kind == TypeKind::Array && t->count < 0); };
        Function<bool(Expr*)> pointer;
        Function<bool(Expr*)> object = [&](Expr* e) {
            if (e->kind == ExprKind::Var) {
                const Type* t = e->ty;
                while (t->is_struct() && t->sd && !t->sd->is_union && !t->sd->fields.empty()) t = t->sd->fields.back().ty;
                if (!complete(e->ty) || (t->kind == TypeKind::Array && !t->size)) return false;
                x.whole = x.sub_end = i64(e->ty->size);
                return true;
            }
            if (e->kind == ExprKind::Member && !e->bit_width && object(e->a)) {
                x.off += e->ival;
                x.sub_end = x.off + i64(e->ty->size);
                return true;
            }
            return e->kind == ExprKind::Deref && pointer(e->a);
        };
        pointer = [&](Expr* p) {
            while (p->kind == ExprKind::Cast && p->a->ty->kind != TypeKind::Array) p = p->a;
            if (p->ty->kind == TypeKind::Array) return object(p);
            if (p->kind == ExprKind::Cast || p->kind == ExprKind::AddrOf) return object(p->a);
            if ((p->kind == ExprKind::Add || p->kind == ExprKind::Sub) && p->ty->is_ptr() && p->b->kind == ExprKind::Int
                && pointer(p->a)) {
                i64 k = p->b->ival;
                x.off += p->kind == ExprKind::Add ? k : -k;
                return true;
            }
            return false;
        };
        if (pointer(a[0]) && x.off >= 0) {
            i64 end = type & 1 ? x.sub_end : x.whole;
            return int_lit(end > x.off ? end - x.off : 0, ulong_type, loc);
        }
        return int_lit(type & 2 ? 0 : -1, ulong_type, loc);
    }
    if (name == "alloca" || name == "__builtin_alloca" || name == "__builtin_alloca_with_align") {
        auto a = builtin_args(name, name.ends_with("align") ? 2 : 1, loc);
        i64 al = a.size() == 2 ? max<i64>(const_int(a[1]) / 8, 16) : 16;
#if FTLC_CUDA
        if (Cuda::device()) [[unlikely]] return device_alloca(a[0], al, loc);
#endif
        if (fn_) fn_->uses_alloca = true;
        prog_.alloca_mark = rt(HookId::rt_alloca_mark);
        prog_.alloca_release = rt(HookId::rt_alloca_release);
        return cast(
            rt_call(HookId::rt_alloca, {cast(rvalue(a[0]), ulong_type), int_lit(al, ulong_type)}, loc),
            ptr(void_type)
        );
    }
    if (name == "__builtin_frame_address" || name == "__builtin_return_address") {
        auto a = call_args();
        if (a.size() != 1 || const_int(a[0]) != 0)
            fatal(loc, "{}: only level 0 is supported", name);
        return cast(asm_expr(name.ends_with("frame_address") ? AsmOp::FrameAddr : AsmOp::ReturnAddr, 0, {}, loc),
                    ptr(void_type));
    }
    if (name == "__builtin_setjmp" || name == "__builtin_longjmp") fatal_unsupported(loc, Unsupported::builtin_setjmp);
    if (name == "__builtin_extract_return_addr" || name == "__builtin_frob_return_addr") {
        auto a = builtin_args(name, 1, loc);
        Expr* x = rvalue(a[0]);
        if (!x->ty->is_ptr() && !x->ty->is_integer())
            fatal(loc, "argument 1 of '{}' must be a pointer", name);
        return cast(x, ptr(void_type));
    }
    if (name == "__builtin___clear_cache") {
        auto a = builtin_args(name, 2, loc);
        if constexpr (!target_clear_cache_is_noop)
            fatal(loc, "{} is not supported by FTLC yet on this target", name);
        for (Expr*& x : a) {
            x = rvalue(x);
            if (!x->ty->is_ptr() && !x->ty->is_integer())
                fatal(loc, "arguments of '{}' must be pointers", name);
        }
        return comma(cast(a[0], void_type), cast(a[1], void_type));
    }
    auto limbs_bitg = [&](int op, Expr* x, Expr* fb) {
        Expr* w = int_lit(int_width(x->ty), int_type, loc);
        Expr* p = bi_ptr(is_i128(x->ty) ? x : to_i128(x, int128_type(int_unsigned(x->ty))));
        return cast(rt_call("__ftl_bi_bitg", {int_lit(op, int_type, loc), p, w, fb}, loc), int_type);
    };
    if (name == "__builtin_clzg" || name == "__builtin_ctzg") {
        auto a = call_args();
        if (a.empty() || a.size() > 2) fatal(loc, "{} expects 1 or 2 arguments", name);
        Expr* x = bit_operand(a[0]);
        i64 bits = int_width(x->ty);
        Expr* fb = a.size() == 2 ? cast(rvalue(a[1]), int_type) : int_lit(bits, int_type, loc);
        if (bits > 64) return limbs_bitg(name == "__builtin_ctzg", x, fb);
        if (is_pure(x) && is_pure(fb)) return bitg_ll_call(name, x, fb, loc);
        return rt_call(
            HookId::rt_bitg,
            {int_lit(name == "__builtin_ctzg", int_type, loc), cast(x, ulong_type), int_lit(bits, int_type, loc),
             fb},
            loc
        );
    }
    if (name == "__builtin_popcountg" || name == "__builtin_parityg" || name == "__builtin_ffsg") {
        auto a = builtin_args(name, 1, loc);
        Expr* x = name == "__builtin_ffsg" ? rvalue(a[0]) : bit_operand(a[0]);
        if (!x->ty->is_integer() && !is_i128(x->ty))
            fatal(loc, "argument 1 of '{}' must be an integer", name);
        if (int_width(x->ty) > 64)
            return limbs_bitg(name == "__builtin_popcountg" ? 2 : name == "__builtin_parityg" ? 3 : 4, x,
                              int_lit(0, int_type, loc));
        i64 bits = int_width(x->ty);
        Type* ut = bits == 8 ? uchar_type : bits == 16 ? ushort_type : bits == 32 ? uint_type : ulong_type;
        if (name == "__builtin_popcountg") return bitg_ll_call(name, cast(x, ut), nullptr, loc);
        Expr* r = rt_call(
            HookId::rt_stdc,
            {int_lit(name == "__builtin_ffsg" ? 7 : 9, int_type, loc), cast(cast(x, ut), ulong_type),
             int_lit(bits, int_type, loc)},
            loc
        );
        r = cast(r, int_type);
        return name == "__builtin_parityg" ? bin(ExprKind::BitAnd, int_type, r, int_lit(1, int_type, loc)) : r;
    }
    if (name == "__builtin_clrsbg") {
        auto a = builtin_args(name, 1, loc);
        Expr* x = rvalue(a[0]);
        if ((!x->ty->is_integer() && !is_i128(x->ty)) || int_unsigned(x->ty) || x->ty->kind == TypeKind::Bool)
            fatal(loc, "argument 1 of '{}' must be a signed integer", name);
        return limbs_bitg(5, x, int_lit(0, int_type, loc));
    }
    if (name.starts_with("__builtin_stdc_")) return c_stdbit(name.substr(10), loc);
    if (name.ends_with("_overflow_p")
        && (name == "__builtin_add_overflow_p" || name == "__builtin_sub_overflow_p"
            || name == "__builtin_mul_overflow_p")) {
        auto a = builtin_args(name, 3, loc);
        Type* rt = rvalue(a[2])->ty;
        int op = name[10] == 'a' ? 0 : name[10] == 's' ? 1 : 2;
        auto wide = [&](Expr* e) { return cast(cast(e, e->ty->is_unsigned() ? ulong_type : long_type), ulong_type); };
        auto sgn = [&](Expr* e) { return int_lit(e->ty->is_unsigned() ? 0 : 1, int_type, loc); };
        Expr *x = rvalue(a[0]), *y = rvalue(a[1]);
        if (a[2]->kind == ExprKind::Member && a[2]->bit_width && a[2]->bit_width < int_width(rt)
            && int_width(rt) <= 64) {
            u32 w = a[2]->bit_width;
            bool sg = !rt->is_unsigned() && rt->kind != TypeKind::Bool;
            Type* wt = sg ? long_type : ulong_type;
            Var* tmp = new_temp(wt, loc);
            Var* o = new_temp(int_type, loc);
            Expr* at = addr_of(var_ref(tmp, loc));
            Expr* ovf = overflow_bigint(op, x, y, wt, at, loc);
            if (!ovf) ovf = overflow_i128(op, x, y, wt, at, loc);
            if (!ovf)
                ovf = rt_call(HookId::rt_ovf,
                              {int_lit(op, int_type), wide(x), sgn(x), wide(y), sgn(y), cast(at, ptr(void_type)),
                               int_lit(8, int_type), int_lit(sg, int_type)},
                              loc);
            Expr* r = var_ref(tmp, loc);
            Expr* fits = sg ? bin(ExprKind::Eq, int_type,
                                  bin(ExprKind::Shr, wt,
                                      bin(ExprKind::Shl, wt, r, int_lit(64 - w, int_type, loc)),
                                      int_lit(64 - w, int_type, loc)),
                                  var_ref(tmp, loc))
                            : bin(ExprKind::Eq, int_type, bin(ExprKind::Shr, wt, r, int_lit(w, int_type, loc)),
                                  int_lit(0, wt, loc));
            Expr* bad = bin(ExprKind::LogOr, int_type, var_ref(o, loc),
                            bin(ExprKind::Eq, int_type, fits, int_lit(0, int_type, loc)));
            return comma(assign(var_ref(o, loc), cast(ovf, int_type)), cast(bad, bool_type));
        }
        if (Expr* e = overflow_bigint(op, x, y, rt, nullptr, loc)) return e;
        if (Expr* e = overflow_i128(op, x, y, rt, nullptr, loc)) return e;
        if (!rt->is_integer()) fatal(loc, "{}: argument 3 must be an integer", name);
        if (Expr* e = overflow_same_type(op, x, y, rt, nullptr, loc)) return e;
        Var* tmp = new_temp(rt, loc);
        return cast(
            rt_call(
                HookId::rt_ovf,
                {int_lit(op, int_type), wide(x), sgn(x), wide(y), sgn(y),
                 cast(addr_of(var_ref(tmp, loc)), ptr(void_type)), int_lit(rt->size, int_type),
                 int_lit(rt->is_unsigned() ? 0 : 1, int_type)},
                loc
            ),
            bool_type
        );
    }
    if (name == "__builtin_prefetch") {
        auto a = call_args();
        if (a.empty() || a.size() > 3) fatal(loc, "__builtin_prefetch expects 1 to 3 arguments");
        i64 rw = a.size() > 1 ? const_int(a[1]) : 0, lc = a.size() > 2 ? const_int(a[2]) : 3;
        if (rw < 0 || rw > 1 || lc < 0 || lc > 3) fatal(loc, "__builtin_prefetch: invalid rw or locality argument");
        return cast(rt_call("__builtin_ftl_vprefetch", {cast(rvalue(a[0]), ptr(void_type)),
                                                        int_lit(rw << 2 | lc, long_type, loc)}, loc),
                    void_type);
    }
    if (name == "__builtin_assume") {
        next();
        usize tmark = temps_.size();
        parse_args();
        temps_.resize(tmark);
        return cast(int_lit(0, int_type, loc), void_type);
    }
    if (name == "__builtin_speculation_safe_value") {
        auto a = call_args();
        if (a.empty()) fatal(loc, "__builtin_speculation_safe_value expects an argument");
        return rvalue(a[0]);
    }
    if (name == "__builtin_classify_type") {
        auto a = builtin_args(name, 1, loc);
        Type* t = rvalue(a[0])->ty;
        int c = t->kind == TypeKind::Void ? 0
            : t->mem_of                   ? (t->is_ptr() ? 12 : 7)
            : t->nullp                    ? -1
            : t->kind == TypeKind::Bool   ? (cxx() ? 4 : 1)
            : t->is_enum && cxx()         ? 3
            : t->is_integer()             ? 1
            : t->is_float()               ? 8
            : t->is_ptr()                 ? 5
            : is_sf(t)                    ? 8
            : is_cplx(t)                  ? 9
            : t->is_class()               ? (t->sd->is_union ? 13 : 12)
                                          : -1;
        return int_lit(c, int_type, loc);
    }
    return nullptr;
}

Expr* Parser::c_stdbit(StringView name, SrcLoc loc) {
    static const char* const ops[] = {"leading_zeros", "leading_ones", "trailing_zeros", "trailing_ones",
        "first_leading_zero", "first_leading_one", "first_trailing_zero", "first_trailing_one", "count_zeros",
        "count_ones", "has_single_bit", "bit_width", "bit_floor", "bit_ceil"};
    StringView core = name.substr(5);
    int bits = 0;
    bool longlong = false;
    static const struct { const char* s; int bits; } sufs[] = {{"_uc", 8}, {"_us", 16}, {"_ui", 32}, {"_ull", 64},
        {"_ul", 64}};
    for (auto& sf : sufs)
        if (core.ends_with(sf.s)) {
            core = core.substr(0, core.size() - StringView(sf.s).size());
            bits = sf.bits;
            longlong = StringView(sf.s) == "_ull";
            break;
        }
    int op = -1;
    for (int i = 0; i < 14; ++i)
        if (core == ops[i]) op = i;
    if (op < 0) return nullptr;
    auto a = builtin_args(name, 1, loc);
    Expr* x = rvalue(a[0]);
    if (!x->ty->is_integer()) fatal(loc, "{} expects an unsigned integer", name);
    if (!bits && (!x->ty->is_unsigned() || x->ty->kind == TypeKind::Bool) && !in_runtime())
        fatal(loc, "{} expects an unsigned integer", name);
    Type* xt = bits == 8 ? uchar_type
        : bits == 16     ? ushort_type
        : bits == 32     ? uint_type
        : longlong       ? ullong_type
        : bits == 64     ? ulong_type
                         : x->ty;
    if (!bits) bits = int(int_width(x->ty));
    Expr* r = rt_call(
        "__ftl_stdc", {int_lit(op, int_type), cast(cast(x, xt), ulong_type), int_lit(bits, int_type)}, loc
    );
    return cast(r, op == 10 ? bool_type : op >= 12 ? xt : uint_type);
}

f64 Parser::snan_bits() {
    u64 b = 0x7ff4000000000000ULL;
    f64 d;
    std::memcpy(&d, &b, 8);
    return d;
}

Expr* Parser::header_constant(StringView name, SrcLoc loc) {
    if (const HeaderInt* c = find_header_int(name))
        return int_lit(
            c->v,
            c->t == 'i'       ? int_type
                : c->t == 'u' ? uint_type
                : c->t == 'l' ? long_type
                : c->t == 'x' ? llong_type
                : c->t == 'y' ? ullong_type
                              : ulong_type,
            loc
        );
    struct FC { const char* n; f64 v; bool f32; };
    static const FC floats[] = {{"DBL_EPSILON", 2.2204460492503131e-16, false},
        {"DBL_MAX", 1.7976931348623157e308, false}, {"DBL_MIN", 2.2250738585072014e-308, false},
        {"DBL_TRUE_MIN", 4.9406564584124654e-324, false}, {"DBL_NORM_MAX", 1.7976931348623157e308, false},
        {"FLT_NORM_MAX", 3.4028234663852886e+38, true}, {"DBL_SNAN", snan_bits(), false},
        {"FLT_SNAN", snan_bits(), true}, {"FLT_EPSILON", 1.1920928955078125e-07, true},
        {"FLT_MAX", 3.4028234663852886e+38, true}, {"FLT_MIN", 1.1754943508222875e-38, true},
        {"FLT_TRUE_MIN", 1.4012984643248171e-45, true}, {"HUGE_VAL", __builtin_huge_val(), false},
        {"HUGE_VALF", __builtin_huge_val(), true}, {"INFINITY", __builtin_huge_val(), true},
        {"NAN", __builtin_nan(""), true}};
    for (const FC& c : floats)
        if (name == c.n) {
            Expr* f = mk(ExprKind::Float, c.f32 ? float_type : double_type, loc);
            f->fval = c.v;
            return f;
        }
    //@names-reported
    static const Pair<StringView, const char*> digits[] = {
        {"M_PI", "3.141592653589793238462643383279502884197"}, {"M_PI_2", "1.570796326794896619231321691639751442099"},
        {"M_PI_4", "0.7853981633974483096156608458198757210493"}, {"M_1_PI", "0.3183098861837906715377675267450287240689"},
        {"M_2_PI", "0.6366197723675813430755350534900574481378"}, {"M_E", "2.718281828459045235360287471352662497757"},
        {"M_LN2", "0.6931471805599453094172321214581765680755"}, {"M_LN10", "2.302585092994045684017991454684364207601"},
        {"M_LOG2E", "1.442695040888963407359924681001892137427"}, {"M_LOG10E", "0.4342944819032518276511289189166050822944"},
        {"M_SQRT2", "1.414213562373095048801688724209698078570"}, {"M_SQRT1_2", "0.7071067811865475244008443621048490392848"},
        {"M_2_SQRTPI", "1.128379167095512573896158903121545171688"}};
    //@end
    if (name.starts_with("HUGE_VAL_F")) {
        String lower = "huge_valf";
        for (char c : name.substr(10)) lower += char(c | 32);
        StringView base = lower;
        Type* t = floatn_suffix(base);
        return t ? inf_nan_const(base, t, {}, loc) : nullptr;
    }
    if (!name.starts_with("M_")) return nullptr;
    Type* t = double_type;
    for (int typed = 0; typed < 2; ++typed) {
        for (auto& [n, text] : digits)
            if (name == n) {
                Expr* f = mk(ExprKind::Float, double_type, loc);
                f->fval = std::strtod(text, nullptr);
                SfBits b;
                return !is_sf(t) ? cast(f, t) : sf_from_text(text, sf_format(t), &b) ? sf_const(t, b, loc) : nullptr;
            }
        if (name.ends_with('l')) t = floatn_type(S__Float64x), name.remove_suffix(1);
        else if (!(t = floatn_suffix(name))) return nullptr;
    }
    return nullptr;
}

}
}
