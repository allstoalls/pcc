// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

const Entry* Parser::hook_entry(HookId h) {
    if (!hook(h)) return nullptr;
    if (pending(hook(h))) declare_pending(hook(h), 2);
    const Entry* e = std_entry(hook(h));
    return e || !demand_hook(h) ? e : std_entry(hook(h));
}

TemplateDef* Parser::hook_template(HookId h) {
    u32 s = hook(h);
    if (!s) return nullptr;
    if (pending(s)) declare_pending(s, 2);
    if (TemplateDef* td = named_template(interner().name(s))) return td;
    if (s < table_.size())
        for (const Entry& e : table_[s])
            if (e.depth == 0 && e.kind == EntryKind::Template) return static_cast<TemplateDef*>(e.p);
    if (demand_hook(h)) return hook_template(h);
    return nullptr;
}

u32 Parser::layout_off(HookId layout, HookId field) {
    i32 o = hook_off_[usize(field)];
    return o >= 0 ? u32(o) : member_off(layout_type(layout), field);
}

u32 Parser::member_off(Type* cls, HookId field) {
    i32& o = hook_off_[usize(field)];
    if (o < 0) o = i32(find_member_off(cls, field));
    return u32(o);
}

u8 Parser::main_line(u32 line) const {
    if (line < tu_main_lines_->size()) return (*tu_main_lines_)[line];
    u32 f = line - diag_foreign_base;
    return line >= diag_foreign_base && tu_foreign_lines_ && f < tu_foreign_lines_->size() ? (*tu_foreign_lines_)[f] : 0;
}

bool Parser::header_static_again(const Entry* e, SrcLoc loc) const {
    if (!e || e->kind != EntryKind::Var || e->depth != 0 || e->ns != cur_ns_ || !tu_main_lines_ || !cxx()) return false;
    const Var* v = static_cast<const Var*>(e->p);
    u32 r = read_of_line(loc.line);
    return v->header_static && r && r != read_of_line(v->loc.line);
}

Var* Parser::header_static_pick(Var* v) const {
    auto read_in = [&](const Var* w) {
        u32 r = read_of_line(w->loc.line);
        return r && reads_have((*parse_setup.exact_reads)[tu_count_], r);
    };
    if (pos_ < tu_start_ || tu_count_ >= parse_setup.exact_reads->size() || !read_of_line(v->loc.line) || read_in(v))
        return v;
    const auto& st = table_[v->name];
    auto at = std::ranges::find(st, static_cast<void*>(v), &Entry::p);
    for (usize i = st.size(); at != st.end() && i--;)
        if (st[i].depth == 0 && st[i].ns == at->ns && st[i].kind == EntryKind::Var
            && static_cast<Var*>(st[i].p)->header_static == 2 && read_in(static_cast<Var*>(st[i].p)))
            return static_cast<Var*>(st[i].p);
    return v;
}

[[gnu::noinline]] Var* Parser::header_static_use(Var* v, SrcLoc loc) {
    if (v->header_static == 2) v = header_static_pick(v);
    if (fn_ && !in_tu_main(fn_ == global_init_ || fn_ == tls_lazy_ ? loc : fn_->loc)) v->header_code_use = true;
    return v;
}

Expr* Parser::str_lit_expr(Expr* e, i64* len) {
    const auto& text = lx_.strings[e->ival];
    usize nul = text.find('\0');
    *len = i64(nul == String::npos ? text.size() : nul);
    return decay(e);
}

Expr* Parser::as_string_operand(
    Expr* e, HookId raw_fn, HookId str_fn, HookId char_fn, HookId cstr_fn, Expr* dst,
    SrcLoc loc, bool copy_init
) {
    if (u32 off; sv_offset(e->ty, &off)) {
        Expr *d, *n, *pre;
        str_piece(e, &d, &n, &pre, loc);
        Expr* c = rt_call(raw_fn, {dst, d, n}, loc);
        return comma(pre, c);
    }
    if (e->kind == ExprKind::Str) {
        i64 n;
        Expr* p = str_lit_expr(e, &n);
        return rt_call(raw_fn, {dst, p, int_lit(n, long_type)}, loc);
    }
    if (e->ty->is_string()) return rt_call(str_fn, {dst, addr_of(materialize(e))}, loc);
    if (Type* lb = lib_base_type(e->ty); lb && lb->is_string())
        return as_string_operand(lib_subobject(e), raw_fn, str_fn, char_fn, cstr_fn, dst, loc, copy_init);
    if (is_init_list(e->ty) && e->ty->sd->bindings.at(0).second.ty->kind == TypeKind::Char) {
        Var* il = new_temp(e->ty, loc);
        Expr* set = bin(ExprKind::Assign, il->ty, var_ref(il, loc), e);
        Expr* d = member(var_ref(il, loc), 0, char_ptr_type);
        return comma(set, rt_call(raw_fn, {dst, d, member(var_ref(il, loc), 8, long_type)}, loc));
    }
    if (Expr* c = string_arg(e, copy_init, loc); c != e)
        return as_string_operand(c, raw_fn, str_fn, char_fn, cstr_fn, dst, loc);
    e = rvalue(e);
    if (e->ty->nullp) e = cast(e, char_ptr_type);
    if (e->ty->kind == TypeKind::Char) return rt_call(char_fn, {dst, e}, loc);
    if (e->ty->is_ptr() && e->ty->base->kind == TypeKind::Char) return rt_call(cstr_fn, {dst, e}, loc);
    if (e->ty->is_integer()) return rt_call(char_fn, {dst, e}, loc);
    if (e->ty->is_float()) return rt_call(char_fn, {dst, cast(e, char_type)}, loc);
    fatal(loc, "cannot use '{}' as a string", Types::display(e->ty));
}

bool Parser::sv_from_const(Func* m) {
    return is_str_view(unref(m->ty->base)) && !m->is_explicit && m->const_method && !m->vol_method
        && m->ref_qual != 2;
}

Func* Parser::sv_like_conversion(Expr* e, bool member) {
    Vec<Func*> convs, hiders;
    conversion_functions(e->ty, convs, hiders);
    auto it = find_if(convs, sv_from_const);
    if (it == convs.end()) return nullptr;
    bool amb;
    Expr* cl = lvalue_of(Types::qual(Types::unqual(e->ty), Type::cv_const));
    return member && best_conversion(cl, ptr(Types::qual(char_type, Type::cv_const)), false, &amb) && !amb ? nullptr : *it;
}

bool Parser::string_like_base(Type* t) {
    if (!t->is_struct() || !t->sd) return false;
    if (lib_base_type(t)) return true;
    return any_of(t->sd->bases, [&](const BaseSpec& b) { return is_str_view(b.ty) || string_like_base(b.ty); });
}

Expr* Parser::view_template_arg(Expr* e) {
    Func* m = cxx() && e->ty->is_class() && !e->ty->sd->str_view && !lib_base_type(e->ty) ? sv_like_conversion(e, true) : nullptr;
    return m ? conversion_call(m, e, e->loc) : e;
}

Expr* Parser::string_conversion(Expr* e, bool copy_init, SrcLoc loc, bool member) {
    if (!e->ty->is_struct() || e->ty->is_string() || is_str_view(e->ty)) return nullptr;
    if (member && cxx())
        if (Func* m = sv_like_conversion(e, true)) return conversion_call(m, e, loc);
    instantiate_conversion(e->ty, string_type);
    bool amb;
    if (Func* b = cxx() ? best_conversion(e, string_type, false, &amb) : nullptr; b && unref(b->ty->base)->is_string())
        return conversion_call(b, e, loc);
    if (cxx() && best_conversion(e, ptr(Types::qual(char_type, Type::cv_const)), false, &amb)) return nullptr;
    auto to_str = [&](Func* m) {
        return interner().name(m->method).starts_with("operator ") && !(m->is_explicit && (copy_init || is_str_view(m->ty->base)))
            && (unref(m->ty->base)->is_string() || (is_str_view(m->ty->base) && sv_from_const(m)));
    };
    for (Func* m : e->ty->sd->methods)
        if (to_str(m)) return conversion_call(m, e, loc);
    if (!cxx() || e->ty->sd->bases.empty()) return nullptr;
    Vec<Func*> convs, hiders;
    conversion_functions(e->ty, convs, hiders);
    for (Func* m : convs)
        if (m->cls && m->cls->sd != e->ty->sd && to_str(m)) return conversion_call(m, e, loc);
    return nullptr;
}

Expr* Parser::string_arg(Expr* e, bool copy_init, SrcLoc loc, StrArg kinds) {
    if (kinds == StrArg::Ptr || kinds == StrArg::PtrN) {
        if (!cxx() || !e->ty->is_class() || string_like_base(e->ty)) return e;
        bool amb, namb;
        Type* cp = ptr(Types::qual(char_type, Type::cv_const));
        Func* p = best_conversion(e, cp, false, &amb);
        if (!p || amb) return soft_error(loc, "no matching function: the argument has no conversion to a const char*");
        if (kinds == StrArg::PtrN && best_conversion(e, ulong_type, false, &namb) && !namb)
            return soft_error(loc, "ambiguous overload: the argument converts to a const char* and to a count");
        return cast(conversion_call(p, e, loc), cp);
    }
    bool member = kinds != StrArg::Init, view = kinds == StrArg::BothView;
    if (!member) kinds = StrArg::Any;
    Expr* s = kinds == StrArg::Char ? nullptr : string_conversion(e, copy_init, loc, member);
    if (kinds == StrArg::BothView && s && s->ty->is_string()) s = nullptr;
    if (kinds == StrArg::BothView) kinds = StrArg::Both;
    if (!cxx() || !e->ty->is_struct() || e->ty->is_string() || is_str_view(e->ty)) return s ? s : e;
    bool pamb = false;
    Type* cp = ptr(Types::qual(char_type, Type::cv_const));
    if (member && kinds != StrArg::Sub && s && unref(s->ty)->is_string() && best_conversion(e, cp, false, &pamb) && !pamb)
        return soft_error(loc, "ambiguous overload: the argument converts to a string and to a const char*");
    if (s && (kinds == StrArg::Any || kinds == StrArg::Str || kinds == StrArg::Sub)) return s;
    if (kinds == StrArg::Sub && !string_like_base(e->ty))
        return soft_error(loc, "no matching function: the argument converts to neither a string nor a string view");
    bool amb = false;
    Func* c = best_conversion(e, char_type, false, &amb);
    if (amb) c = nullptr;
    if (kinds == StrArg::Char && !c && (string_conversion(e, copy_init, loc) || best_conversion(e, cp, false, &pamb)))
        return soft_error(loc, "no matching function: the argument converts to a string, not to a char");
    if (kinds != StrArg::Char) {
        Func* p = s ? nullptr : best_conversion(e, cp, false, &pamb);
        if (kinds == StrArg::Both && c && (s || p))
            return soft_error(loc, "ambiguous overload: the argument converts to a char and to a string");
        if (s) return s;
        if (p && !pamb) return cast(conversion_call(p, e, loc), cp);
        if (kinds == StrArg::Str && c)
            return soft_error(loc, "no matching function: the argument converts to a char, not to a string");
    }
    if (member && !view && kinds != StrArg::Char && !c && e->ty->sd && !lib_base_type(e->ty)
        && any_of(e->ty->sd->methods, [&](Func* m) {
               return !m->is_ctor && ((m->is_explicit && unref(m->ty->base)->is_string()) || is_str_view(unref(m->ty->base)));
           }))
        return soft_error(loc, "no matching function: the argument has no implicit conversion to a string");
    return c ? cast(conversion_call(c, e, loc), char_type) : e;
}

Expr* Parser::once_lvalue(Expr* l, Expr** pre) {
    *pre = nullptr;
    if (l->is_lvalue() || !fn_) return bind_once(l, *pre, l->loc);
    *pre = pin_address(l, l->loc);
    return l;
}

bool Parser::char_list(const Expr* list) const {
    if (list->args().empty()) return false;
    for (const Expr* a : list->args())
        if (!a->ty->is_arith() || scoped_enum(Types::unqual(a->ty))) return false;
    return true;
}

Expr* Parser::string_from_list(Expr* list, SrcLoc loc, bool direct) {
    Var* tmp = owned_temp(string_type, loc);
    if (list->args().size() == 1 && !char_list(list))
        return assign(var_ref(tmp, loc), direct ? view_template_arg(list->args()[0]) : list->args()[0]);
    if (!char_list(list) && list->args().size() >= 2) {
        Vec<Expr*> args = list->args();
        return comma(string_ctor_n(var_ref(tmp, loc), args, loc), var_ref(tmp, loc));
    }
    Expr* seq = nullptr;
    for (Expr* a : list->args()) {
        brace_narrowing(a, char_type);
        Expr* add = string_append(var_ref(tmp, loc), cast(a, char_type), loc);
        seq = comma(seq, add);
    }
    return comma(seq, var_ref(tmp, loc));
}

Var* Parser::owned_temp(Type* ty, SrcLoc loc) {
    Var* t = prvalue_temp(ty, loc);
    temp_dtor(t);
    return t;
}

Expr* Parser::steal_temp(Expr* l, Expr* r) {
    Expr* rv = r->kind == ExprKind::Comma ? r->b : r->ty->is_vector() ? r : nullptr;
    if (!rv) return nullptr;
    if (!cxx() || rv->kind != ExprKind::Var || r->ty->kind != l->ty->kind) return nullptr;
    Var* t = rv->var;
    if (!t->prvalue || t->alias || t->in_return_slot || t->no_dtor || t->global || !same_type(t->ty, l->ty))
        return nullptr;
    if (std::find(temps_.rbegin(), temps_.rend(), t) == temps_.rend()) return nullptr;
    const Expr* pin = l->kind == ExprKind::Deref ? l->a : nullptr;
    bool bound = pin && pin->kind == ExprKind::Var && pin->var->is_temp;
    t->no_dtor = has_exc_ && (bound || !no_throw(l)) ? Var::stolen : 1;
    Expr* pre;
    l = once_lvalue(l, &pre);
    Expr* seq = comma(pre, r->kind == ExprKind::Comma ? r->a : nullptr);
    seq = comma(seq, destroy_any(l));
    seq = comma(seq, bin(ExprKind::Assign, l->ty, l, var_ref(t, r->loc)));
    for (u32 off = 0; off < t->ty->size; off += 8)
        seq = comma(seq, assign(member(var_ref(t, r->loc), off, long_type), int_lit(0, long_type)));
    return comma(seq, l);
}

Expr* Parser::as_const_source(Expr* x) {
    Type* t = x->ty;
    if (!cxx() || !t->is_class() || !t->sd || !t->sd->user_class || t->sd->member_templates.empty() || x->xvalue
        || !x->is_lvalue() || obj_const(x))
        return x;
    return un(ExprKind::Deref, Types::qual(t, Type::cv_const), addr_of(x));
}

Expr* Parser::as_xvalue(Expr* x) {
    if (x->ty->is_owning() && x->is_lvalue() && !obj_const(x)) {
        if (x->kind == ExprKind::Var || x->kind == ExprKind::Deref || x->kind == ExprKind::Member) {
            Expr* c = mk(x->kind, x->ty, x->loc);
            std::memcpy(static_cast<void*>(c), static_cast<const void*>(x), sizeof(Expr));
            x = c;
        }
        x->moved = true;
    }
    x->xvalue = true;
    return x;
}

Expr* Parser::moved_owning(Expr* r) {
    if (!cxx() || !r->xvalue || !r->moved) return r;
    r->moved = false;
    r->xvalue = false;
    return steal_owning(r, r->loc);
}

Expr* Parser::string_rhs_first(Expr* l, Expr*& r) {
    const Expr* base = l;
    while (base->kind == ExprKind::Member) base = base->a;
    if (base->kind == ExprKind::Deref && base->a->kind == ExprKind::Var && !base->a->var->global
        && !base->a->var->addr_taken)
        base = base->a;
    if (!cxx() || !fn_ || in_runtime() || unevaluated() || base->kind == ExprKind::Var) return nullptr;
    if (r->kind == ExprKind::InitList && l->ty->is_vector() && has_effects(r)) {
        Var* t = owned_temp(Types::unqual(l->ty), r->loc);
        Expr* first = assign(var_ref(t, r->loc), r);
        r = var_ref(t, r->loc);
        return first;
    }
    if (r->kind == ExprKind::Comma && (r->ty->is_vector() || r->ty->is_string())) {
        Expr* last = comma_last(r);
        if (last->is_lvalue() && !(last->kind == ExprKind::Var && last->var->is_temp)) {
            Expr* pre = nullptr;
            for (Expr* e = r; e->kind == ExprKind::Comma; e = e->b) pre = comma(pre, e->a);
            r = last;
            return pre;
        }
    }
    if (r->kind == ExprKind::InitList || r->kind <= ExprKind::Str || (!has_effects(l) && !has_effects(r)))
        return nullptr;
    if (const Expr* b = r->kind == ExprKind::Deref ? r->a : r; b->kind == ExprKind::Var && b->var->is_temp)
        return nullptr;
    if (bool str = r->ty->is_string(), vec = r->ty->is_vector();
        !lvalue_like(r) && (str || vec || (r->ty->is_class() && trivially_copyable(r->ty)))) {
        Var* t = str || vec ? owned_temp(Types::unqual(r->ty), r->loc) : new_temp(r->ty, r->loc);
        Expr* first = str ? string_assign(var_ref(t, r->loc), r) : assign(var_ref(t, r->loc), r);
        r = var_ref(t, r->loc);
        return first;
    }
    if (r->ty->is_scalar()) {
        Expr* v = rvalue(r);
        Var* t = new_temp(v->ty, r->loc);
        r = var_ref(t, r->loc);
        return assign(var_ref(t, r->loc), v);
    }
    if (!r->is_lvalue() || r->kind == ExprKind::Var) return nullptr;
    bool xv = r->xvalue, mv = r->moved;
    Expr* pre = pin_address(r, r->loc);
    r->xvalue = xv, r->moved = mv;
    return pre;
}

Expr* Parser::string_assign(Expr* l, Expr* r, bool copy_init) {
    if (r->kind == ExprKind::InitList && cxx()) r = string_from_list(r, r->loc);
    r = moved_owning(r);
    if (Expr* m = steal_temp(l, r)) return m;
    Expr* pre;
    l = once_lvalue(l, &pre);
    if (pre) return comma(pre, string_assign(l, r, copy_init));
    Expr* dst = addr_of(l);
    return comma(
        as_string_operand(
            r, HookId::rt_str_set, HookId::rt_str_copy, HookId::rt_str_set_char, HookId::rt_str_set_cstr, dst, r->loc,
            copy_init
        ),
        l
    );
}

static Expr* lvalue_comma(Expr* e) {
    if (e->kind == ExprKind::Comma) e->lv_comma = true;
    return e;
}

Expr* Parser::string_append(Expr* l, Expr* r, SrcLoc loc) {
    if (r->kind == ExprKind::InitList && cxx()) r = string_from_list(r, loc);
    if (Expr* first = string_rhs_first(l, r)) return lvalue_comma(comma(first, string_append(l, r, loc)));
    Expr* pre;
    l = once_lvalue(l, &pre);
    if (pre) return lvalue_comma(comma(pre, string_append(l, r, loc)));
    Expr* dst = addr_of(l);
    if (r->ty->is_string()) {
        Expr* rpre;
        Expr* rs = str_bind(r, &rpre);
        Expr* app = rt_call(HookId::rt_str_append_raw, {dst, str_data(rs), cast(str_size(rs), long_type)}, loc);
        return lvalue_comma(comma(comma(rpre, app), l));
    }
    return lvalue_comma(comma(
        as_string_operand(
            r, HookId::rt_str_append_raw, HookId::rt_str_append, HookId::rt_str_push, HookId::rt_str_append_cstr, dst, loc
        ),
        l
    ));
}

Expr* Parser::user_string_operator(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (!cxx() || in_runtime() || op == ExprKind::LogAnd || op == ExprKind::LogOr || op == ExprKind::Comma)
        return nullptr;
    for (Expr* o : {l, r})
        complete_lazy(o->ty->kind == TypeKind::Ref ? o->ty->base : o->ty);
    u32 sym = interner().intern(op_name(op));
    bool std_op = op == ExprKind::Add || (op >= ExprKind::Eq && op <= ExprKind::Ge);
    bool tmpl_ok = !std_op && op != ExprKind::Shl && op != ExprKind::Shr;
    if (sym >= string_funcs_.size() || !string_funcs_[sym]) {
        if (!tmpl_ok || !user_function_named(sym)) return nullptr;
    }
    Expr* u = user_operator(op_name(op), {l, r}, loc);
    auto find = [&](auto& self, const Expr* e, int depth) -> const Expr* {
        if (!e || depth > 4) return nullptr;
        if (e->kind == ExprKind::Call && e->fn && (e->fn->inst_of ? e->fn->inst_of->name : e->fn->name) == sym) return e;
        if (const Expr* x = self(self, e->a, depth + 1)) return x;
        if (e->kind != ExprKind::Call)
            if (const Expr* x = self(self, e->b, depth + 1)) return x;
        for (const Expr* x : e->args())
            if (const Expr* y = self(self, x, depth + 1)) return y;
        return nullptr;
    };
    const Expr* c = u ? find(find, u, 0) : nullptr;
    if (!c || c->kind != ExprKind::Call || !c->fn || c->fn->runtime || (c->fn->tmpl_inst && !tmpl_ok)
        || (c->fn->cls && !c->fn->is_static))
        return nullptr;
    Func* f = c->fn;
    Expr* ops[2] = {l, r};
    auto plain_char = [](Type* t) {
        t = Types::unqual(t);
        return t->kind == TypeKind::Char && !t->alt && !t->chr;
    };
    auto chars = [&](Type* t) { return (t->is_ptr() || t->kind == TypeKind::Array) && plain_char(t->base); };
    for (usize i = 0; i < 2; ++i) {
        if (f->hidden + i >= f->ty->params.size()) return nullptr;
        Type* p = f->ty->params[f->hidden + i];
        if (p->kind == TypeKind::Ref) p = p->base;
        Type* o = ops[i]->ty;
        if (o->is_string() ? !tmpl_ok && !p->is_string()
                           : std_op && ((op == ExprKind::Add && plain_char(o) && !plain_char(p)) || (chars(o) && !chars(p))))
            return nullptr;
    }
    return u;
}

Expr* Parser::string_binary(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    if (l->ty->nullp || r->ty->nullp) return soft_error(loc, "cannot use 'std::nullptr_t' as a string");
    if (op == ExprKind::Add) {
        if (l->moved && !is_pure(r) && (r->ty->is_string() || r->ty->is_scalar())) {
            Expr* rpre;
            Var* v = r->ty->is_string() ? nullptr : new_temp(r->ty, loc);
            r = v ? (rpre = assign(var_ref(v, loc), r), var_ref(v, loc)) : str_bind(r, &rpre);
            if (rpre) return comma(rpre, string_binary(op, l, r, loc));
        }
        if (l->moved && l->ty->is_string() && ((r->ty->is_string() && r->is_lvalue()) || r->ty->is_scalar())) {
            Var* p = new_temp(ptr(l->ty), loc);
            Expr* pre = assign(var_ref(p, loc), addr_of(l));
            Expr* app = string_append(deref(var_ref(p, loc), loc), r, loc);
            return comma(comma(pre, app), moved_owning(as_xvalue(deref(var_ref(p, loc), loc))));
        }
        if (l->moved) l = moved_owning(l);
        else if (r->moved && !(l->ty->is_string() && l->is_lvalue())) r = moved_owning(r);
        if (l->kind == ExprKind::Comma && l->b->kind == ExprKind::Var && concat_temps_.contains(l->b->var)) {
            Var* t = l->b->var;
            Expr* app = string_append(var_ref(t, loc), r, loc);
            return comma(comma(l, app), var_ref(t, loc));
        }
        Var* t = owned_temp(string_type, loc);
        concat_temps_.insert(t);
        Expr *ld, *ln, *lpre, *rd, *rn, *rpre;
        if (l->ty->is_string() && l->is_lvalue()
            && (r->ty->is_string() || r->kind == ExprKind::Str || is_str_view(r->ty))
            && str_piece(l, &ld, &ln, &lpre, loc) && str_piece(r, &rd, &rn, &rpre, loc)) {
            Expr* cat = rt_call(
                HookId::rt_str_cat, {addr_of(var_ref(t, loc)), ld, cast(ln, long_type), rd, cast(rn, long_type)}, loc
            );
            return comma(comma(lpre, comma(rpre, cat)), var_ref(t, loc));
        }
        Expr* init = string_assign(var_ref(t, loc), l);
        Expr* app = string_append(var_ref(t, loc), r, loc);
        return comma(comma(init, app), var_ref(t, loc));
    }
    if (op >= ExprKind::Eq && op <= ExprKind::Ge) {
        bool swapped = !l->ty->is_string();
        if (swapped) std::swap(l, r);
        Expr* cmp;
        Expr* a = addr_of(materialize(l));
        if (r->kind == ExprKind::Str) {
            i64 n;
            Expr* p = str_lit_expr(r, &n);
            if (op == ExprKind::Eq || op == ExprKind::Ne) {
                Expr* eq = rt_call(HookId::rt_str_eq_raw, {a, p, int_lit(n, long_type)}, loc);
                return bin(op == ExprKind::Eq ? ExprKind::Ne : ExprKind::Eq, cmp_type(), eq, int_lit(0, int_type));
            }
            cmp = rt_call(HookId::rt_str_cmp_lit, {a, p, int_lit(n, long_type)}, loc);
        } else if (r->ty->is_string()) {
            if (op == ExprKind::Eq || op == ExprKind::Ne) {
                Expr* eq = rt_call(HookId::rt_str_eq, {a, addr_of(materialize(r))}, loc);
                return bin(op == ExprKind::Eq ? ExprKind::Ne : ExprKind::Eq, cmp_type(), eq, int_lit(0, int_type));
            }
            Expr* b = addr_of(materialize(r));
            bool flip = op == ExprKind::Gt || op == ExprKind::Le;
            Expr* lt = rt_call(HookId::rt_str_lt, {flip ? b : a, flip ? a : b}, loc);
            bool neg = op == ExprKind::Le || op == ExprKind::Ge;
            return bin(neg ? ExprKind::Eq : ExprKind::Ne, cmp_type(), lt, int_lit(0, int_type));
        } else {
            Type* rt = r->ty;
            bool chars = (rt->kind == TypeKind::Ptr || rt->kind == TypeKind::Array) && rt->base
                && (rt->base->kind == TypeKind::Char || rt->base->kind == TypeKind::UChar);
            if (!chars && !(r->kind == ExprKind::Int && r->ival == 0 && in_runtime())) {
                diag_kind(DiagKind::InvalidOperands, {{DiagEntity::Type, string_type}, {DiagEntity::Type, rt}});
                fatal(
                    loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(string_type),
                    Types::display(rt), op_name(op));
            }
            cmp = rt_call(HookId::rt_str_cmp_cstr, {a, rvalue(r)}, loc);
        }
        if (swapped) cmp = un(ExprKind::Neg, int_type, cmp);
        return bin(op, cmp_type(), cmp, int_lit(0, int_type));
    }
    diag_kind(DiagKind::InvalidOperands, {{DiagEntity::Type, l->ty}, {DiagEntity::Type, r->ty}});
    fatal(loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(l->ty),
          Types::display(r->ty), op_name(op));
}

Expr* Parser::lib_call(HookId h, Vec<Expr*> args, SrcLoc loc) {
    if (!hook(h))
        fatal(
            loc, "'{}' needs a standard header that is not included",
            hook_name(usize(h)));
    return lib_call(interner().name(hook(h)), std::move(args), loc);
}

Expr* Parser::lib_call(StringView fn, Vec<Expr*> args, SrcLoc loc) {
    const Entry* e = lookup(interner().intern(fn));
    if (!e || (e->kind != EntryKind::Func && e->kind != EntryKind::Template))
        fatal(loc, "'{}' needs a standard header that is not included", fn);
    Override view(view_on_, false);
    return call_overload_set(e, args, nullptr, loc);
}

Expr* Parser::str_mask(Expr* s) { return bin(ExprKind::Shr, long_type, str_flag(s), int_lit(63, long_type)); }

Expr* Parser::str_data(Expr* s) {
    Expr* m = str_mask(s);
    Expr* heap_part = bin(ExprKind::BitAnd, long_type, cast(member(s, str_off(HookId::str_data), char_ptr_type), long_type), m);
    Expr* in_part =
        bin(ExprKind::BitAnd, long_type, cast(addr_of(s), long_type),
            un(ExprKind::BitNot, long_type, str_mask(s)));
    Type* pt = cxx() && obj_const(s) ? ptr(Types::qual(char_type, Type::cv_const)) : char_ptr_type;
    return cast(bin(ExprKind::BitOr, long_type, heap_part, in_part), pt);
}

Expr* Parser::str_size(Expr* s) {
    Expr* heap_part = bin(ExprKind::BitAnd, long_type, member(s, str_off(HookId::str_size), long_type), str_mask(s));
    Expr* in_part =
        bin(ExprKind::BitAnd, long_type, str_flag(s), un(ExprKind::BitNot, long_type, str_mask(s)));
    return cast(bin(ExprKind::BitOr, long_type, heap_part, in_part), ulong_type);
}

Expr* Parser::str_bind(Expr* s, Expr** pre) {
    *pre = nullptr;
    if (s->is_lvalue() && is_pure(s)) return s;
    Type* st = s->ty->is_string() ? string_type : s->ty;
    Var* p = new_temp(cxx() && obj_const(s) ? pointee_const_ptr(st) : ptr(st), s->loc);
    *pre = assign(var_ref(p, s->loc), addr_of(materialize(s)));
    return deref(var_ref(p, s->loc), s->loc);
}

Expr* Parser::class_array_init(Expr* arr, Expr* init, SrcLoc loc, bool dflt) {
    if (dflt)
        if (Expr* c = default_construct_elements(arr, false, loc)) return c;
    Type* at = arr->ty;
    Type* et = at->base;
    init = elide_elements(at, init);
    usize given = init ? init->args().size() : 0;
    Expr* seq = nullptr;
    usize mark = live_.size();
    auto track_prev = [&](i64 k, Expr* a) {
        track_constructed(seq, index(arr, int_lit(k - 1, long_type), loc), et, loc);
        if (a && live_.size() > mark)
            add_elem_cleanup(a, mark);
    };
    if (et->kind == TypeKind::Array) {
        for (i64 k = 0; k < at->count; ++k) {
            Expr* row = usize(k) < given ? init->args()[k] : nullptr;
            Expr* el = index(arr, int_lit(k, long_type), loc);
            if (k) track_prev(k, row);
            seq = comma(
                seq,
                row && row->kind != ExprKind::InitList ? bin(ExprKind::Assign, et, el, row)
                                                       : class_array_init(el, row, loc)
            );
        }
        live_.resize(mark);
        return seq ? seq : int_lit(0, int_type, loc);
    }
    for (usize k = 0; k < given; ++k) {
        Expr* el = index(arr, int_lit(i64(k), long_type), loc);
        Expr* a = init->args()[k];
        if (k) track_prev(i64(k), a);
        seq = comma(seq, construct_element(et, el, a, loc));
    }
    if (i64(given) < at->count && needs_construction(et)) {
        if (given) track_prev(i64(given), nullptr);
        if (init) no_explicit_default(et, loc);
        Expr* first = cast(addr_of(index(arr, int_lit(i64(given), long_type), loc)), ptr(et));
        seq = comma(seq, value_construct_elems(et, first, at->count - i64(given), loc));
    }
    live_.resize(mark);
    return seq ? seq : int_lit(0, int_type, loc);
}

bool Parser::is_ctor_class_array(Type* t, Expr* init) {
    if (!cxx() || t->kind != TypeKind::Array || !init || init->kind != ExprKind::InitList) return false;
    Type* e = t->base->elem();
    return e->is_class() && needs_construction(e);
}

Expr* Parser::default_class_array_init(Type* t, SrcLoc loc) {
    if (!cxx() || t->kind != TypeKind::Array || t->count <= 0) return nullptr;
    Type* e = t->base->elem();
    return e->is_class() && needs_construction(e) ? mk(ExprKind::InitList, void_type, loc) : nullptr;
}

bool Parser::converts_to_vector(Type* cls, Type* vt) {
    instantiate_conversion(cls, vt);
    for (Func* m : method_index(cls->sd)->conversions)
        if (!m->is_explicit && same_type(Types::unqual(unref(m->ty->base)), Types::unqual(vt))) return true;
    for (const BaseSpec& b : cls->sd->bases)
        if (converts_to_vector(b.ty, vt)) return true;
    return false;
}

Expr* Parser::vector_conversion(Expr* x, Type* vt) {
    instantiate_conversion(x->ty, vt);
    Func* first = nullptr;
    for (Func* m : method_index(x->ty->sd)->conversions) {
        Type* r = m->ty->base && m->ty->base->kind == TypeKind::Ref ? m->ty->base->base : m->ty->base;
        if (!same_type(m->ty->base, vt) && !(r && same_type(Types::unqual(r), vt))) continue;
        if (m->ref_qual && ref_qual_viable({m}, x, nullptr).empty()) continue;
        if (m->const_method == obj_const(x)) return conversion_call(m, x, x->loc);
        if (!first) first = m;
    }
    if (first) return conversion_call(first, x, x->loc);
    for (const BaseSpec& b : x->ty->sd->bases)
        if (Expr* c = vector_conversion(base_subobject(x, b), vt)) return c;
    return nullptr;
}

bool Parser::sv_offset(Type* t, u32* off) {
    if (!t->is_struct()) return false;
    if (t->sd->str_view) {
        *off = 0;
        return true;
    }
    for (const BaseSpec& b : t->sd->bases) {
        u32 o;
        if (sv_offset(b.ty, &o)) {
            *off = b.offset + o;
            return true;
        }
    }
    return false;
}

bool Parser::str_piece(Expr* e, Expr** data, Expr** size, Expr** pre, SrcLoc loc) {
    *pre = nullptr;
    u32 off;
    if (sv_offset(e->ty, &off)) {
        Expr* b = e;
        if (!(e->is_lvalue() && is_pure(e))) {
            Var* p = new_temp(ptr(e->ty), loc);
            *pre = assign(var_ref(p, loc), addr_of(materialize(e)));
            b = deref(var_ref(p, loc), loc);
        }
        *data = member(b, off, char_ptr_type);
        *size = member(b, off + 8, long_type);
        return true;
    }
    if (e->kind == ExprKind::Str) {
        i64 n;
        *data = str_lit_expr(e, &n);
        *size = int_lit(n, long_type, loc);
        return true;
    }
    if (e->ty->is_string()) {
        Expr* b = str_bind(e, pre);
        *data = str_data(b);
        *size = cast(str_size(b), long_type);
        return true;
    }
    if ((e->ty->kind == TypeKind::Array || e->ty->is_ptr()) && e->ty->base->kind == TypeKind::Char) {
        Var* p = new_temp(char_ptr_type, loc);
        *pre = assign(var_ref(p, loc), cast(rvalue(e), char_ptr_type));
        *data = var_ref(p, loc);
        *size = rt_call("strlen", {var_ref(p, loc)}, loc);
        return true;
    }
    return false;
}

Expr* Parser::str_view_compare(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    Expr *ld, *ls, *lpre, *rd, *rs, *rpre;
    if (!str_piece(l, &ld, &ls, &lpre, loc) || !str_piece(r, &rd, &rs, &rpre, loc)) return nullptr;
    Expr* pre = lpre ? (rpre ? comma(lpre, rpre) : lpre) : rpre;
    Expr* res;
    if (op == ExprKind::Eq || op == ExprKind::Ne) {
        Expr* eq = lib_call(HookId::lib_sv_eq, {ld, ls, rd, rs}, loc);
        res = op == ExprKind::Eq ? cast(eq, cmp_type()) : bin(ExprKind::Eq, cmp_type(), eq, int_lit(0, int_type));
    } else {
        Expr* c = rt_call(HookId::rt_cmp_bytes, {ld, ls, rd, rs}, loc);
        if (op == ExprKind::Comma) {
            Var* t = new_temp(int_type, loc);
            Expr* set = assign(var_ref(t, loc), c);
            res = comma(
                set,
                cast(
                    bin(ExprKind::Sub, int_type,
                        cast(bin(ExprKind::Gt, cmp_type(), var_ref(t, loc), int_lit(0, int_type)), int_type),
                        cast(bin(ExprKind::Lt, cmp_type(), var_ref(t, loc), int_lit(0, int_type)), int_type)),
                    ordering_type(0)
                )
            );
        } else {
            res = bin(op, cmp_type(), c, int_lit(0, int_type));
        }
    }
    return comma(pre, res);
}

bool Parser::std_modifier(StringView name) {
    static constexpr StringView modifiers[] = {"push_back", "pop_back", "emplace_back", "emplace", "clear", "insert",
        "erase", "resize", "reserve", "assign", "swap", "shrink_to_fit", "append", "replace", "insert_range",
        "append_range", "assign_range", "resize_and_overwrite", "push_front", "pop_front", "emplace_front",
        "emplace_hint", "insert_or_assign", "try_emplace", "merge", "extract", "splice", "remove", "remove_if",
        "unique", "sort", "reverse", "push", "pop", "reset", "fill", "release"};
    return contains(modifiers, name);
}

[[noreturn]] void Parser::const_modifier_error(Type* obj, StringView name, SrcLoc loc) {
    diag_label("'{}' is not a const member function", name);
    fatal(loc, "cannot call non-const member function '{}' on a const '{}'", name,
          Types::display(Types::unqual(obj)));
}

[[gnu::noinline]] void Parser::check_const_modifier(Expr* obj, StringView name, SrcLoc loc) {
    if (in_runtime() || !cxx() || (in_template_code() && !soft_probe()) || !obj_const(obj) || !std_modifier(name)) return;
    const_modifier_error(obj->ty, name, loc);
}

[[gnu::noinline]] bool Parser::check_lib_const_call(Func* f, const Expr* x, SrcLoc loc, bool check) {
    if (in_runtime() || (in_template_code() && !soft_probe()) || !f->method) return false;
    bool ptr = x->ty->is_ptr();
    if (!(ptr ? points_to_const(x) : obj_const(x))) return false;
    StringView n = interner().name(f->method);
    if (n == "operator[]") {
        Vec<Func*> fs;
        collect_methods(f->cls, f->method, fs);
        if (any_of(fs, [](const Func* g) { return g->const_method; })) return false;
    } else if (!std_modifier(n)) {
        return false;
    }
    if (!check) return true;
    const_modifier_error(ptr ? x->ty->base : x->ty, n, loc);
}

[[gnu::noinline]] Parser::StrArg Parser::string_member_kind(StringView name, const Vec<Expr*>& args, usize i, usize nc,
                                                             bool search) {
    auto pos = [&](usize k) { return args[k]->ty->is_integer() && !args[k]->ty->is_ptr(); };
    const Type* p = i ? args[i - 1]->ty : nullptr;
    if (name == "push_back"
        || (p && i + 1 == args.size()
            && ((args.size() == nc && p->is_integer() && !p->is_ptr()) || (name == "insert" && i == 1 && p->is_ptr()))))
        return StrArg::Char;
    if ((args.size() == 3 && i == 0 && (name == "append" || name == "assign"))
        || (args.size() == 4 && i == 1 && name == "insert") || (args.size() == 5 && i == 2 && (name == "replace" || name == "compare")))
        return StrArg::Sub;
    bool find = name.find("find") != StringView::npos;
    if ((args.size() == 3 && i == 0 && find) || (args.size() == 4 && i == 2 && name == "replace" && !pos(0) && pos(3)))
        return search ? StrArg::Ptr : StrArg::PtrN;
    if (search && i == 0) return find ? StrArg::Both : StrArg::BothView;
    return args.size() == 1 && (name == "append" || name == "assign") ? StrArg::Str : StrArg::Any;
}

Expr* Parser::string_method(Expr* s0, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    if (name == "operator=" && args.size() == 1)
        return assign_expr(s0, args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0], loc);
    check_const_modifier(s0, name, loc);
    bool search = name.find("find") != StringView::npos || name.ends_with("with") || name == "contains";
    for (Expr*& a : args)
        if (a->kind == ExprKind::InitList && a->args().size() == 1 && a->args()[0]->ty->is_integer() && search)
            a = a->args()[0];
        else if (a->kind == ExprKind::InitList && (name.find("find") != StringView::npos || name == "compare"))
            a = string_from_list(a, loc);
    if (cxx() && name == "push_back" && args.size() == 1 && (args[0]->ty->is_ptr() || args[0]->ty->kind == TypeKind::Array))
        return soft_error(loc, "no matching member function for call to 'push_back' (it takes one character)");
    for (Expr*& a : args)
        if (a->ty->nullp) a = cast(rvalue(a), ptr(name == "copy" ? char_type : Types::qual(char_type, Type::cv_const)));
    usize nc = name == "append" || name == "assign" || name == "resize" ? 2 : name == "insert" ? 3 : name == "replace" ? 4 : 0;
    auto pos = [&](usize i) { return args[i]->ty->is_integer() && !args[i]->ty->is_ptr(); };
    if (Expr* x = args.empty() ? nullptr : args.back(); cxx() && x && x->ty->is_arith() && !x->ty->is_struct()
        && !(x->kind == ExprKind::Int && x->ival == 0 && x->ty->kind >= TypeKind::Int && x->ty->kind <= TypeKind::ULong)
        && ((args.size() == 1 && (name == "append" || name == "assign")) || (args.size() == 2 && name == "insert" && pos(0))
            || (args.size() == 3 && name == "replace" && pos(0) && pos(1))))
        return soft_error(loc, (String("no matching member function for call to '") + String(name) + "' with a lone '"
                                + Types::display(x->ty) + "' (it takes a count before a character)").c_str());
    for (usize i = 0; i < args.size(); ++i)
        if (Type* t = args[i]->ty; t->is_struct() && !t->is_string())
            args[i] = string_arg(args[i], true, loc, string_member_kind(name, args, i, nc, search));
    if (name == "at" || name == "operator[]" || (name == "compare" && args.size() == 1 && args[0]->ty->is_string()))
        ++not_noexcept_;
    Expr* pre;
    Expr* s = str_bind(s0, &pre);
    auto checked_pos = [&](Expr*& pos, Expr* str, StringView member, Expr* before = nullptr, Expr** evaluated = nullptr) {
        Var* pv = new_temp(ulong_type, loc);
        Expr* set = assign(var_ref(pv, loc), cast(rvalue(pos), ulong_type));
        pos = var_ref(pv, loc);
        Expr* what = str_literal(String(member), loc);
        Expr* chk = lib_call(HookId::lib_str_range, {var_ref(pv, loc), cast(str_size(str), ulong_type), what}, loc);
        if (evaluated) *evaluated = set, set = nullptr;
        return comma(comma(before, set), cast(chk, void_type));
    };
    usize pi = name == "copy" ? 2 : 0;
    Expr* late = nullptr;
    Expr* pre_pos = nullptr;
    if (args.size() > pi && args[pi]->ty->is_integer() && !args[pi]->ty->is_ptr()
        && (name == "substr" || name == "erase" || name == "replace" || (name == "insert" && args.size() >= 2)
            || (name == "compare" && args.size() >= 3) || name == "copy"))
        late = checked_pos(args[pi], s, name == "insert" && !(args.size() == 3 && args[1]->ty->is_integer()
                                                             && !args[1]->ty->is_ptr()) ? StringView("replace") : name,
                           nullptr, name == "insert" && args.size() == 4 && !target_args_right_to_left ? &pre_pos : nullptr);
    pre = comma(pre, pre_pos);
    if (!(name == "insert" && args.size() == 4)) pre = comma(pre, late), late = nullptr;
    usize si = name == "append" || name == "assign" ? 0
        : name == "insert"                          ? 1
        : name == "replace" || name == "compare"    ? 2
                                                    : 9;
    if (args.size() > si + 1 && args[si]->ty->is_string() && args[si + 1]->ty->is_integer()
        && !args[si + 1]->ty->is_ptr() && (si != 1 || args.size() >= 3)) {
        Expr* spre;
        args[si] = str_bind(args[si], &spre);
        pre = comma(pre, checked_pos(args[si + 1], args[si], name, spre));
    }
    pre = comma(pre, late);
    Expr* r = string_method_on(s, name, args, loc);
    if (pre && r->kind == ExprKind::Comma && r->b->kind == ExprKind::Var && r->b->var->prvalue)
        return comma(comma(pre, r->a), r->b);
    return comma(pre, r);
}

Expr* Parser::string_method_on(Expr* s, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    if (name == "size" || name == "length") return str_size(s);
    if (name == "empty") return bin(ExprKind::Eq, cmp_type(), str_size(s), int_lit(0, ulong_type));
    if (name == "c_str" || name == "data") {
        bool writable = name == "data" && !obj_const(s);
        Expr* p = rt_call(HookId::rt_str_cstr, {addr_of(materialize(s))}, loc);
        if (!writable) return p;
        Expr* w = un(ExprKind::Cast, char_ptr_type, p);
        w->lv_comma = true;
        return w;
    }
    if (name == "push_back") return rt_call(HookId::rt_str_push, {addr_of(s), arg_at(args, 0)}, loc);
    if (name == "pop_back")
        return cast(rt_call(
            HookId::rt_str_setlen,
            {addr_of(s), binary(ExprKind::Sub, cast(str_size(s), long_type), int_lit(1, long_type), loc)}, loc
        ), void_type);
    if (name == "clear") return cast(rt_call(HookId::rt_str_setlen, {addr_of(s), int_lit(0, long_type)}, loc), void_type);
    if (name == "back") return index(s, binary(ExprKind::Sub, str_size(s), int_lit(1, int_type), loc), loc);
    if (name == "front") return index(s, int_lit(0, int_type), loc);
    if (name == "at") {
        Expr* i = lib_call(
            "__ftl_check_index", {cast(arg_at(args, 0), long_type), cast(str_size(s), long_type), int_lit(1, int_type)},
            loc
        );
        return index(s, i, loc);
    }
    if ((name == "append" || name == "assign") && args.size() == 3
        && (args[0]->ty->is_class()
            || ((args[0]->ty->is_ptr() || args[0]->ty->kind == TypeKind::Array)
                && args[0]->ty->base->kind == TypeKind::Char))
        && args[1]->ty->is_arith()
        && args[2]->ty->is_arith()) {
        Var* t = owned_temp(string_type, loc);
        Expr* sub = string_ctor_n(var_ref(t, loc), args, loc);
        return comma(
            sub, name == "append" ? string_append(s, var_ref(t, loc), loc) : string_assign(s, var_ref(t, loc))
        );
    }
    if (name == "append"
        && (args.size() == 3
            || (args.size() == 2 && args[0]->ty->is_string() && args[1]->ty->is_integer()))) {
        Expr* pre;
        Expr* d = once_lvalue(s, &pre);
        Expr* src = args[0]->is_lvalue() ? args[0] : materialize(args[0]);
        Expr* app = lib_call(
            HookId::rt_str_append_sub,
            {addr_of(d), addr_of(src), cast(args[1], long_type),
             args.size() == 3 ? cast(args[2], long_type) : int_lit(-1, long_type)},
            loc
        );
        return comma(comma(pre, app), d);
    }
    if (name == "append" && args.size() == 2) {
        Type* at = args[0]->ty->kind == TypeKind::Array ? ptr(args[0]->ty->base) : args[0]->ty;
        if (at->is_ptr() && at->base->kind == TypeKind::Char && args[1]->ty->is_arith()) {
            Expr* pre;
            Expr* d = once_lvalue(s, &pre);
            Expr* p = cast(args[0]->ty->kind == TypeKind::Array ? decay(args[0]) : rvalue(args[0]), at);
            Expr* app = rt_call(HookId::rt_str_append_raw,
                                {addr_of(d), p, str_len_checked(cast(args[1], long_type), nullptr, "basic_string::append", loc)}, loc);
            return comma(comma(pre, app), d);
        }
        Type* lt = args[1]->ty->kind == TypeKind::Array ? ptr(args[1]->ty->base) : args[1]->ty;
        if (at->is_ptr() && lt->is_ptr() && at->base->kind == TypeKind::Char && lt->base->kind == TypeKind::Char) {
            Expr* pre;
            Expr* d = once_lvalue(s, &pre);
            Var* f = new_temp(at, loc);
            Expr* set = assign(var_ref(f, loc), args[0]->ty->kind == TypeKind::Array ? decay(args[0]) : rvalue(args[0]));
            Expr* l = cast(args[1]->ty->kind == TypeKind::Array ? decay(args[1]) : rvalue(args[1]), at);
            Expr* n = cast(binary(ExprKind::Sub, l, var_ref(f, loc), loc), long_type);
            Expr* app = rt_call(HookId::rt_str_append_raw, {addr_of(d), var_ref(f, loc), n}, loc);
            return comma(comma(pre, comma(set, app)), d);
        }
        if (i64 k; args[0]->ty->is_integer() && args[1]->ty->is_arith() && constant_int(args[0], &k) && k == 1) {
            Expr* pre;
            Expr* d = once_lvalue(s, &pre);
            Expr* app = rt_call(HookId::rt_str_push, {addr_of(d), cast(args[1], int_type)}, loc);
            return comma(comma(pre, app), d);
        }
        Var* t = owned_temp(string_type, loc);
        if (args[0]->ty->is_integer() && args[1]->ty->is_arith()) {
            Expr* pre;
            Expr* d = once_lvalue(s, &pre);
            Expr* n = str_len_checked(cast(args[0], long_type), str_size(d), "basic_string::_M_replace_aux", loc);
            Expr* app = comma(string_ctor2(var_ref(t, loc), n, args[1], loc), string_append(d, var_ref(t, loc), loc));
            return comma(pre, app);
        }
        return comma(string_ctor2(var_ref(t, loc), args[0], args[1], loc), string_append(s, var_ref(t, loc), loc));
    }
    if (name == "append") return string_append(s, arg_at(args, 0), loc);
    if (name == "begin" || name == "end") return name == "begin" ? str_data(s) : binary(ExprKind::Add, str_data(s), str_size(s), loc);
    if (name == "cbegin" || name == "cend") {
        Expr* p = name == "cbegin" ? str_data(s) : binary(ExprKind::Add, str_data(s), str_size(s), loc);
        return cxx() ? cast(p, ptr(Types::qual(char_type, Type::cv_const))) : p;
    }
    if (name == "capacity") return cast(rt_call(HookId::rt_str_capacity, {addr_of(s)}, loc), ulong_type);
    if (name == "reserve")
        return rt_call(HookId::rt_str_reserve,
                       {addr_of(s), guarded_count(str_len_checked(cast(arg_at(args, 0), long_type), nullptr, "basic_string::_M_create", loc), 1, loc)}, loc);
    if (name == "shrink_to_fit") return rt_call(HookId::rt_str_shrink, {addr_of(s)}, loc);
    if (name == "erase" || name == "insert" || name == "replace") {
        if (args.empty() && name == "erase") args.push_back(int_lit(0, ulong_type, loc));
        Var* ps = new_temp(ptr(string_type), loc);
        Expr* seq = assign(var_ref(ps, loc), addr_of(s));
        Expr* str = deref(var_ref(ps, loc), loc);
        Expr* pos;
        if (arg_at(args, 0)->ty->is_ptr())
            pos = binary(ExprKind::Sub, rvalue(args[0]), str_data(str), loc);
        else pos = cast(args[0], long_type);
        Var* p0 = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(p0, loc), pos));
        Expr* cut = int_lit(0, long_type);
        Expr* ins = nullptr;
        if (name == "erase") {
            if (args.size() == 1 && args[0]->ty->is_ptr()) cut = int_lit(1, long_type);
            else if (args.size() == 1) cut = int_lit(-1, long_type);
            else if (args[1]->ty->is_ptr())
                cut = binary(
                    ExprKind::Sub, binary(ExprKind::Sub, rvalue(args[1]), str_data(str), loc), var_ref(p0, loc),
                    loc
                );
            else cut = cast(args[1], long_type);
        } else if (name == "insert") {
            ins = arg_at(args, 1);
            if (args.size() >= 3) {
                Var* f = new_temp(string_type, loc);
                temp_dtor(f);
                Vec<Expr*> rest(args.begin() + 1, args.end());
                if (args.size() == 3 && args[1]->ty->is_integer() && args[2]->ty->is_arith())
                    rest[0] = str_len_checked(cast(args[1], long_type), str_size(str), "basic_string::_M_replace_aux", loc);
                seq = comma(seq, rest.size() == 2 && (rest[0]->ty->is_ptr() || rest[0]->ty->kind == TypeKind::Array)
                                     ? string_ctor2(var_ref(f, loc), rest[0], rest[1], loc, "basic_string::_M_replace")
                                     : string_ctor_n(var_ref(f, loc), rest, loc));
                ins = var_ref(f, loc);
            }
        } else {
            if (arg_at(args, 0)->ty->is_ptr())
                cut = binary(
                    ExprKind::Sub, binary(ExprKind::Sub, rvalue(arg_at(args, 1)), str_data(str), loc),
                    var_ref(p0, loc), loc
                );
            else cut = cast(arg_at(args, 1), long_type);
            ins = arg_at(args, 2);
            u32 sv_off;
            bool is_str = ins->ty->is_string() || sv_offset(ins->ty, &sv_off);
            if (args.size() == 5 || (args.size() == 4 && is_str && args[3]->ty->is_arith())) {
                Vec<Expr*> sub{args[3]};
                if (args.size() == 5) sub.push_back(args[4]);
                if (!ins->ty->is_string()) {
                    Var* t = owned_temp(string_type, loc);
                    ins = comma(assign(var_ref(t, loc), ins), var_ref(t, loc));
                }
                ins = string_method(ins, "substr", sub, loc);
            } else if (args.size() == 4) {
                Var* f = new_temp(string_type, loc);
                temp_dtor(f);
                Expr* cnt = args[2];
                if (args[2]->ty->is_integer() && args[3]->ty->is_arith() && !arg_at(args, 0)->ty->is_ptr()) {
                    Expr* sz = cast(str_size(str), long_type);
                    Var* l = new_temp(long_type, loc);
                    seq = comma(seq, assign(var_ref(l, loc), cast(args[1], long_type)));
                    Expr* keep = select(long_type, binary(ExprKind::Gt, var_ref(l, loc), sz, loc), int_lit(0, long_type),
                                        binary(ExprKind::Sub, cast(str_size(str), long_type), var_ref(l, loc), loc), loc);
                    cnt = str_len_checked(cast(args[2], long_type), keep, "basic_string::_M_replace_aux", loc);
                    cut = var_ref(l, loc);
                }
                seq = comma(seq, string_ctor2(var_ref(f, loc), cnt, args[3], loc, "basic_string::_M_replace"));
                ins = var_ref(f, loc);
            }
        }
        Var* n = new_temp(long_type, loc);
        seq = comma(seq, assign(var_ref(n, loc), cut));
        Expr* ip = int_lit(0, ptr(char_type));
        Expr* ik = int_lit(0, long_type);
        if (ins) {
            if (!ins->ty->is_string()) {
                Var* f = new_temp(string_type, loc);
                temp_dtor(f);
                seq = comma(seq, assign(var_ref(f, loc), ins));
                ins = var_ref(f, loc);
            }
            Expr* ipre;
            Expr* is = str_bind(ins, &ipre);
            seq = comma(seq, ipre);
            Var* ipv = new_temp(ptr(char_type), loc);
            Var* ikv = new_temp(long_type, loc);
            seq = comma(seq, assign(var_ref(ipv, loc), str_data(is)));
            seq = comma(seq, assign(var_ref(ikv, loc), cast(str_size(is), long_type)));
            ip = var_ref(ipv, loc);
            ik = var_ref(ikv, loc);
        }
        seq = comma(
            seq, rt_call(HookId::rt_str_splice, {var_ref(ps, loc), var_ref(p0, loc), var_ref(n, loc), ip, ik}, loc)
        );
        if (name != "replace" && arg_at(args, 0)->ty->is_ptr())
            return comma(seq, binary(ExprKind::Add, str_data(deref(var_ref(ps, loc), loc)), var_ref(p0, loc), loc));
        return comma(seq, deref(var_ref(ps, loc), loc));
    }
    if (name == "compare" && args.size() == 3) {
        Expr *od, *on, *pre;
        if (str_piece(args[2], &od, &on, &pre, loc)) {
            Expr* c = rt_call(
                HookId::rt_str_cmp_sub,
                {addr_of(materialize(s)), cast(args[0], long_type), cast(args[1], long_type), od,
                 cast(on, long_type)},
                loc
            );
            return comma(pre, c);
        }
    }
    if (name == "compare" && args.size() >= 3) {
        Vec<Expr*> sub{args[0], args[1]};
        Expr* lhs = string_method(s, "substr", sub, loc);
        Expr* o = args[2];
        Type* ot = o->ty;
        if (args.size() == 4 && ((ot->is_ptr() || ot->kind == TypeKind::Array) && ot->base->kind == TypeKind::Char)) {
            Var* t = owned_temp(string_type, loc);
            o = comma(string_ctor2(var_ref(t, loc), o, args[3], loc), var_ref(t, loc));
        } else if (args.size() >= 4) {
            if (!o->ty->is_string()) {
                Var* t = owned_temp(string_type, loc);
                o = comma(assign(var_ref(t, loc), o), var_ref(t, loc));
            }
            Vec<Expr*> sub2{args[3]};
            if (args.size() >= 5) sub2.push_back(args[4]);
            o = string_method(o, "substr", sub2, loc);
        }
        Vec<Expr*> one{o};
        return string_method(lhs, "compare", one, loc);
    }
    if (name == "compare") {
        Expr* a = addr_of(materialize(s));
        Expr* o = arg_at(args, 0);
        if (o->ty->is_string()) return rt_call(HookId::rt_str_cmp, {a, addr_of(materialize(o))}, loc);
        if (u32 off; sv_offset(o->ty, &off)) {
            Expr *od, *on, *pre;
            str_piece(o, &od, &on, &pre, loc);
            Expr* c = rt_call(HookId::rt_str_cmp_raw, {a, od, on}, loc);
            return comma(pre, c);
        }
        if (o->kind == ExprKind::Str) {
            i64 n;
            Expr* p = str_lit_expr(o, &n);
            return rt_call(HookId::rt_str_cmp_lit, {a, p, int_lit(n, long_type)}, loc);
        }
        return rt_call(HookId::rt_str_cmp_cstr, {a, rvalue(o)}, loc);
    }
    if (name == "substr") {
        Var* t = owned_temp(string_type, loc);
        Expr* pos = !args.empty() ? args[0] : int_lit(0, long_type);
        Expr* n = args.size() > 1 ? args[1] : int_lit(-1, long_type);
        Expr* c = rt_call(HookId::rt_str_substr, {addr_of(var_ref(t, loc)), addr_of(materialize(s)), pos, n}, loc);
        return comma(c, var_ref(t, loc));
    }
    if (name == "find") {
        u32 voff;
        Expr* a = addr_of(materialize(s));
        Expr* from = args.size() > 1 ? args[1] : int_lit(0, long_type);
        Expr* needle = arg_at(args, 0);
        if (needle->ty->is_integer())
            return cast(rt_call(HookId::rt_str_find_char, {a, cast(needle, char_type), from}, loc), ulong_type);
        if (args.size() == 3)
            return cast(
                rt_call(HookId::rt_str_find_raw, {a, decay(needle), cast(args[2], long_type), from}, loc),
                ulong_type
            );
        if (needle->kind == ExprKind::Str) {
            i64 n;
            Expr* p = str_lit_expr(needle, &n);
            return cast(rt_call(HookId::rt_str_find_raw, {a, p, int_lit(n, long_type), from}, loc), ulong_type);
        }
        if (needle->ty->is_string() || sv_offset(needle->ty, &voff)) {
            Expr *nd, *nn, *pre;
            str_piece(needle, &nd, &nn, &pre, loc);
            Expr* call = rt_call(HookId::rt_str_find_raw, {a, nd, nn, from}, loc);
            return cast(comma(pre, call), ulong_type);
        }
        return cast(rt_call(HookId::rt_str_find_cstr, {a, needle, from}, loc), ulong_type);
    }
    if (name == "starts_with" || name == "ends_with" || name == "contains")
        return lib_call(
            name == "starts_with" ? HookId::lib_str_starts_with
                : name == "ends_with" ? HookId::lib_str_ends_with
                                      : HookId::lib_str_contains,
            {s, arg_at(args, 0)}, loc
        );
    if (name == "rbegin" || name == "rend" || name == "crbegin" || name == "crend") {
        Expr* p = name.ends_with("begin") ? binary(ExprKind::Add, str_data(s), str_size(s), loc) : str_data(s);
        return lib_call(HookId::lib_make_rev, {name[0] == 'c' && cxx() ? cast(p, ptr(Types::qual(char_type, Type::cv_const))) : p}, loc);
    }
    if (name == "rfind") {
        Vec<Expr*> a{s, arg_at(args, 0), args.size() > 1 ? cast(args[1], long_type) : int_lit(-1, long_type)};
        if (args.size() == 3) a.push_back(cast(args[2], long_type));
        return lib_call(HookId::lib_str_rfind, a, loc);
    }
    if (name == "find_first_of" || name == "find_last_of" || name == "find_first_not_of"
        || name == "find_last_not_of") {
        bool fwd = name.starts_with("find_first"), in = name.find("not") == StringView::npos;
        Expr* pos = args.size() > 1 ? cast(args[1], long_type) : int_lit(fwd ? 0 : -1, long_type);
        if (args.size() == 3)
            return lib_call(
                HookId::lib_str_find_of_n,
                {s, arg_at(args, 0), cast(args[2], long_type), pos, int_lit(in, bool_type),
                 int_lit(fwd, bool_type)},
                loc
            );
        Expr* needle = arg_at(args, 0);
        if (in && needle->ty->is_integer())
            return fwd ? cast(
                             rt_call(HookId::rt_str_find_char, {addr_of(materialize(s)), cast(needle, char_type), pos}, loc),
                             ulong_type
                         )
                       : lib_call(HookId::lib_str_rfind, {s, needle, pos}, loc);
        return lib_call(
            HookId::lib_str_find_of, {s, arg_at(args, 0), pos, int_lit(in, bool_type), int_lit(fwd, bool_type)}, loc
        );
    }
    if (name == "remove_prefix" || name == "remove_suffix")
        return lib_call(
            name == "remove_prefix" ? HookId::lib_str_remove_prefix : HookId::lib_str_remove_suffix,
            {s, cast(arg_at(args, 0), long_type)}, loc
        );
    if (name == "resize") {
        Expr* c = args.size() > 1 ? cast(args[1], int_type) : int_lit(0, int_type);
        return lib_call(HookId::lib_str_resize, {s, cast(arg_at(args, 0), long_type), c}, loc);
    }
    if (name == "assign") {
        if (args.size() == 2 && args[0]->ty->is_integer()) {
            Var* t = owned_temp(string_type, loc);
            return comma(
                rt_call(
                    HookId::rt_str_fill,
                    {addr_of(var_ref(t, loc)), guarded_count(str_len_checked(cast(args[0], long_type), nullptr, "basic_string::_M_replace_aux", loc), 1, loc), cast(args[1], int_type)}, loc
                ),
                string_assign(s, var_ref(t, loc))
            );
        }
        if (args.size() == 3 && args[0]->ty->is_string()) {
            Var* t = owned_temp(string_type, loc);
            Expr* sub = rt_call(
                HookId::rt_str_substr,
                {addr_of(var_ref(t, loc)), addr_of(materialize(args[0])), cast(args[1], long_type),
                 cast(args[2], long_type)},
                loc
            );
            return comma(sub, string_assign(s, var_ref(t, loc)));
        }
        if (args.size() == 2) {
            Type* at = args[0]->ty->kind == TypeKind::Array ? ptr(args[0]->ty->base) : args[0]->ty;
            if (at->is_ptr() && at->base->kind == TypeKind::Char && args[1]->ty->is_arith() && s->is_lvalue()
                && is_pure(s))
                return comma(string_ctor2(s, args[0], args[1], loc, "basic_string::_M_replace"), s);
            Var* t = owned_temp(string_type, loc);
            return comma(string_ctor2(var_ref(t, loc), args[0], args[1], loc), string_assign(s, var_ref(t, loc)));
        }
        return string_assign(s, arg_at(args, 0));
    }
    if (name == "swap") return swap_bits(s, arg_at(args, 0), string_type, loc);
    if (name == "npos") return int_lit(-1, ulong_type, loc);
    if (Expr* r = vector_library_member(s, name, args, loc, HookId::lib_str_members)) return r;
    if (!diag_quiet()) {
        static const char* const string_members[] = {"size", "length", "empty", "push_back", "pop_back", "append",
            "substr", "find", "rfind", "c_str", "data", "clear", "insert", "erase", "replace", "begin", "end",
            "back", "front", "at", "compare", "reserve", "resize", "capacity", "find_first_of", "find_last_of",
            "find_first_not_of", "find_last_not_of", "starts_with", "ends_with", "contains", "assign", "swap",
            "rbegin", "rend", nullptr};
        suggest_from(name, string_members);
    }
    member_entities(string_type, name, loc);
    fatal(loc, "no member named '{}' in 'std::string'", name);
}

void Parser::close_angle() {
    if (is(Tok::Shr)) {
        gt_tok_ = toks_[pos_];
        gt_tok_.kind = Tok::Gt;
        split_pos_ = pos_;
        peek_lim_ = 0;
        return;
    }
    expect(Tok::Gt);
}

bool Parser::needs_elem_helper(Type* et) {
    if (et->is_string()) return false;
    if (et->is_vector())
        return et->base->needs_zero_init() || (et->base->is_class() && !trivial_copy_type(et->base));
    if (et->is_class()) return !trivial_copy_type(et);
    return false;
}

Type* Parser::deleted_copy_in(Type* t, bool construct, bool* via, int depth) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (t->kind != TypeKind::Struct || depth > 8) return nullptr;
    if (t->is_vector()) {
        Type* d = deleted_copy_in(t->base, construct, via, depth + 1);
        if (d) *via = true;
        return d;
    }
    complete_lazy(t);
    StructDef* sd = t->sd;
    if (!sd || t->is_string()) return nullptr;
    if (construct ? sd->sm.del(SmCopyCtor) : sd->sm.del(SmCopyAssign)) return t;
    if (!construct && sd->user_class && !has_user_copy_ops(t) && implicit_assign_deleted(t, false)) return t;
    if (lib_tuple_like(t)) {
        for (const Field& f : sd->fields)
            if (Type* d = f.ty->kind == TypeKind::Ref ? nullptr : deleted_copy_in(f.ty, construct, via, depth + 1)) {
                *via = true;
                return d;
            }
        return nullptr;
    }
    if (sd->tmpl && sd->tmpl->runtime) {
        static constexpr StringView elementwise[] = {"list", "forward_list", "deque", "map", "multimap", "set",
            "multiset", "unordered_map", "unordered_multimap", "unordered_set", "unordered_multiset", "optional",
            "variant"};
        StringView n = interner().name(sd->tmpl->name);
        if (!contains(elementwise, n)) return nullptr;
        bool c = construct || !(n == "list" || n == "deque" || n == "optional" || n == "variant");
        static const u32 sym_alloc = interner().intern("allocator_type");
        Type* alloc = nested_or_base(sd, sym_alloc);
        for (const auto& [sym, a] : sd->bindings)
            if (a.ty && !a.ty->pack && !(alloc && same_type(a.ty, alloc)))
                if (Type* d = deleted_copy_in(a.ty, c, via, depth + 1)) {
                    *via = true;
                    return d;
                }
        return nullptr;
    }
    if (!sd->user_class || has_user_copy_ops(t)) return nullptr;
    for (const BaseSpec& b : sd->bases)
        if (Type* d = deleted_copy_in(b.ty, construct, via, depth + 1)) return d;
    for (const Field& f : sd->fields)
        if (!f.variant && f.ty)
            if (Type* d = deleted_copy_in(f.ty, construct, via, depth + 1)) return d;
    return nullptr;
}

[[gnu::noinline]] void Parser::check_elem_copy(const Expr* src, bool construct) {
    if (in_runtime() || !src->ty->is_struct() || !lvalue_like(src) || src->xvalue || in_template_code()
        || is_move_source(src) || unevaluated())
        return;
    auto& memo = del_copy_memo_[construct];
    auto it = memo.find(src->ty);
    if (it == memo.end()) {
        bool via = false;
        Type* d = deleted_copy_in(src->ty, construct, &via);
        it = memo.emplace(src->ty, via ? d : nullptr).first;
    } else if (verify_memos()) [[unlikely]] {
        bool via = false;
        Type* d = deleted_copy_in(src->ty, construct, &via);
        if ((via ? d : nullptr) != it->second) fatal(src->loc, "internal: stale element copy memo");
    }
    Type* d = it->second;
    if (!d) return;
    elem_copy_use_ = {src->ty, src, construct, fn_};
    elem_copy_error(d);
}

int Parser::copy_kind(Type* elem) {
    if (elem->is_string()) return 1;
    if (elem->is_vector()) return 2 | int(elem->base->size << 8);
    return 0;
}

bool Parser::vector_bool_element(const Expr* e) {
    if (e->kind != ExprKind::Deref || e->ty->kind != TypeKind::Bool || !e->a || e->a->kind != ExprKind::Add)
        return false;
    const Expr* m = e->a->a;
    return m && m->kind == ExprKind::Member && m->a && m->a->ty->is_vector();
}

static bool literal_list(const Expr* e) {
    if (e->kind == ExprKind::InitList)
        return std::ranges::all_of(e->cargs(), [](const Expr* a) { return !a || literal_list(a); });
    return e->kind == ExprKind::Cast || e->kind == ExprKind::Neg ? literal_list(e->a) : e->kind <= ExprKind::Str;
}

Expr* Parser::vector_from_list(Expr* v, Expr* list) {
    Type* et = v->ty->base;
    bool reassign = vec_reassign_;
    vec_reassign_ = false;
    if (cxx() && list->args().size() == 1 && list->args()[0]->kind == ExprKind::InitList
        && list->args()[0]->args().size() > 1
        && (et->is_scalar()
            || ((et->is_class() || et->is_owning()) && !conv_seq(nullptr, et, list->args()[0], false).viable())))
        list = list->args()[0];
    if (cxx() && list->args().size() == 1 && list->args()[0]->kind != ExprKind::InitList
        && list->args()[0]->ty->is_vector() && same_type(list->args()[0]->ty, v->ty))
        return copy_owning(v, list->args()[0], list->loc, !reassign);
    if (cxx() && !reassign && list->args().size() == 1 && list->args()[0]->kind != ExprKind::InitList
        && is_init_list(Types::unqual(unref(list->args()[0]->ty))) && !converts(list->args()[0], et)) {
        Vec<Expr*> args = list->args();
        return vector_init_at([&] { return v; }, v->ty, args, nullptr, list->loc);
    }
    if (cxx() && !reassign && !list->args().empty())
        if (Expr* al = list->args().back(); al->kind != ExprKind::InitList
            && lib_tmpl(Types::unqual(unref(al->ty)), "allocator")
            && (list->args().size() == 1 || !converts(al, et))) {
            Vec<Expr*> args = list->args();
            if (args.size() == 2 && args[0]->kind == ExprKind::InitList) return vector_from_list(v, args[0]);
            return vector_init_at([&] { return v; }, v->ty, args, nullptr, list->loc);
        }
    if (cxx() && !reassign && (et->is_string() || et->is_vector() || et->is_class() || et->is_ptr() || et->is_enum)
        && !list->args().empty() && list->args().size() <= 2 && list->args()[0]->kind != ExprKind::InitList
        && list->args()[0]->ty->is_integer()
        && (et->is_class() ? !converts(list->args()[0], et)
                           : simple_elem_mismatch(list->args()[0], et) || scalar_elem_mismatch(list->args()[0], et))) {
        brace_narrowing(list->args()[0], ulong_type);
        Vec<Expr*> args = list->args();
        return vector_init_at([&] { return v; }, v->ty, args, nullptr, list->loc);
    }
    if (cxx() && list->args().size() == 2) {
        if (Expr*& l1 = list->args()[1]; l1->kind == ExprKind::InitList && l1->args().empty()
            && list->args()[0]->kind != ExprKind::InitList && list->args()[0]->ty->is_class()
            && !same_type(list->args()[0]->ty, et) && !converts(list->args()[0], et))
        {
            Type* it = Types::unqual(list->args()[0]->ty);
            Var* t = new_temp(it, l1->loc);
            if (Expr* c = value_construct(it, var_ref(t, l1->loc), l1->loc)) {
                temp_dtor(t);
                l1 = comma(c, var_ref(t, l1->loc));
            }
        }
        Type* a = decayed_type(list->args()[0]);
        Type* b = decayed_type(list->args()[1]);
        if (a->kind == TypeKind::Ptr && b->kind == TypeKind::Ptr && same_type(a->base, b->base)
            && a->base->kind != TypeKind::Func && !converts(list->args()[0], et)
            && probe_constructible(et, {Types::ref(a->base)}))
            return lib_call(HookId::lib_range_assign, {v, list->args()[0], list->args()[1]}, list->loc);
        auto conv = [&](Expr* x) { return probe_convertible(x->is_lvalue() ? Types::ref(x->ty) : x->ty, et); };
        if (a->is_class() && b->is_class() && a->sd == b->sd && et->is_class() && et->sd != a->sd
            && !(conv(list->args()[0]) && conv(list->args()[1])))
            return lib_call(HookId::lib_range_assign, {v, list->args()[0], list->args()[1]}, list->loc);
        if (a->is_class() && b->is_class() && a->sd == b->sd && (et->is_scalar() || et->is_string())
            && none_of(a->sd->methods, conversion_fn))
            return lib_call(HookId::lib_range_assign, {v, list->args()[0], list->args()[1]}, list->loc);
    }
    bool plain_et = trivial_copy_type(et) && !elem_needs_dtor(et);
    if (reassign && cxx() && !in_runtime()
        && (et->is_string() || et->is_vector()
            || (et->is_class() && !plain_et
                && (!std::ranges::all_of(list->args(), literal_list)
                    || none_of(list->args(), [](Expr* a) { return a->kind == ExprKind::InitList; })))))
        return lib_call(HookId::lib_vec_assign_il, {v, list}, list->loc);
    if (cxx() && et->is_arith())
        for (Expr* a : list->args())
            if (a->kind != ExprKind::InitList) brace_narrowing(a, et);
    if (cxx() && et->is_owning() && !in_runtime())
        for (Expr* a : list->args()) check_owning_init(et, a, OwnInit::Copy);
    Expr* seq = rt_call(
        HookId::rt_vec_resize,
        {addr_of(v), int_lit(i64(list->args().size()), long_type), int_lit(et->size, long_type)},
        list->loc
    );
    bool vec_et = et->is_vector();
    InitKind elk = in_runtime() ? InitKind::List : InitKind::CopyList;
    InitKind elck = in_runtime() ? InitKind::Direct : InitKind::Copy;
    auto converted = [&](Expr* a) {
        return cxx() && et->is_class() && a->kind != ExprKind::InitList && !trivial_copy_type(et)
            && !a->ty->is_class() && a->ty->kind != TypeKind::Void;
    };
    auto copied = [&](Expr* a) {
        if (cxx() && vec_et && a->kind == ExprKind::InitList) return observable_copy(et->base);
        if (!cxx() || !et->is_class()) return false;
        if (a->kind == ExprKind::InitList || observable_copy(et)) return observable_copy(et);
        if (converted(a)) return true;
        return a->ty->is_class() && a->ty->sd == et->sd && !trivial_copy_type(et);
    };
    bool staged = list->args().size() > 1 && std::all_of(list->args().begin(), list->args().end(), copied);
    Expr* pre = nullptr;
    usize live_mark = live_.size();
    Expr* built = nullptr;
    Vec<Expr*> staged_src;
    struct Untrack {
        Parser& p;
        usize mark;
        ~Untrack() { p.live_.resize(mark); }
    } untrack{*this, live_mark};
    Vec<usize> starts = staged && !vec_et && elem_needs_dtor(et) ? elem_temp_starts(list->args()) : Vec<usize>{};
    Vec<Var*> staged_tmps;
    Var* prev_tmp = nullptr;
    for (usize k = 0; k < list->args().size(); ++k) {
        Expr* slot = index(v, int_lit(i64(k), long_type), list->loc);
        Expr* a = list->args()[k];
        if (!copied(a)) {
            if (reassign && a->kind != ExprKind::Int && a->kind != ExprKind::Float
                && (et->is_scalar() || (et->is_class() && !literal_list(a)))) {
                Var* t = new_temp(et, list->loc);
                pre = comma(pre, assign(var_ref(t, list->loc), a));
                a = var_ref(t, list->loc);
            }
            Expr* init = nullptr;
            if (!reassign && cxx() && et->is_struct() && !et->is_owning()) {
                Vec<Expr*> one{a};
                init = a->kind == ExprKind::InitList                      ? list_init(et, slot, a, list->loc, elk)
                    : a->ty->is_struct() && a->ty->sd == et->sd ? copy_into(slot, a, list->loc, true)
                                                                : construct(et, slot, one, list->loc, elck);
            }
            seq = comma(seq, init ? init : copy_owning(slot, a, list->loc, !reassign));
            continue;
        }
        Expr* src = nullptr;
        bool same = a->ty->is_class() && a->ty->sd == et->sd;
        auto make_src = [&]() -> Expr* {
            if (a->kind != ExprKind::InitList && same && (!observable_copy(et) || !a->is_lvalue())) {
                src = un(ExprKind::Deref, a->ty, addr_of(materialize(a)));
                return nullptr;
            }
            Expr* c = nullptr;
            Var* tmp = new_temp(et, list->loc);
            if (a->kind != ExprKind::InitList) {
                Vec<Expr*> one{a};
                c = same ? copy_into(var_ref(tmp, list->loc), a, list->loc, true)
                         : construct(et, var_ref(tmp, list->loc), one, list->loc, elck);
                if (!c) c = assign(var_ref(tmp, list->loc), a);
            } else if (vec_et) {
                c = vector_from_list(var_ref(tmp, list->loc), a);
            } else {
                c = list_init(et, var_ref(tmp, list->loc), a, list->loc, elk);
                if (!c) c = aggregate_init(var_ref(tmp, list->loc), a);
            }
            if (starts.empty()) temp_dtor(tmp);
            else staged_tmps.push_back(tmp);
            src = var_ref(tmp, list->loc);
            return c;
        };
        if (prev_tmp) {
            track_constructed(pre, var_ref(prev_tmp, list->loc), et, list->loc);
            add_elem_cleanup(a, live_mark);
        }
        usize made = staged_tmps.size();
        Expr* c = starts.empty() ? make_src() : build_before_later_temps(starts[k + 1], starts, make_src);
        prev_tmp = staged_tmps.size() > made ? staged_tmps.back() : nullptr;
        if (staged) {
            Var* p = new_temp(ptr(et), list->loc);
            pre = comma(pre, comma(c, assign(var_ref(p, list->loc), addr_of(src))));
            staged_src.push_back(deref(var_ref(p, list->loc), list->loc));
            continue;
        }
        if (built && !reassign) track_constructed(seq, built, et, list->loc);
        seq = comma(seq, comma(c, vec_et ? copy_owning(slot, src, list->loc, !reassign) : copy_into(slot, src, list->loc, true)));
        built = vec_et ? nullptr : index(v, int_lit(i64(k), long_type), list->loc);
    }
    live_.resize(live_mark);
    for (Var* t : staged_tmps) temp_dtor(t);
    for (usize k = 0; k < staged_src.size(); ++k) {
        Expr* slot = index(v, int_lit(i64(k), long_type), list->loc);
        usize was = live_.size();
        if (built && !reassign) track_constructed(seq, built, et, list->loc);
        if (was == live_mark && live_.size() > was && !temps_.empty()) live_.back().after_temp = temps_.back();
        seq = comma(seq, vec_et ? copy_owning(slot, staged_src[k], list->loc, !reassign) : copy_into(slot, staged_src[k], list->loc, true));
        built = index(v, int_lit(i64(k), long_type), list->loc);
    }
    return comma(pre, seq);
}

bool Parser::observable_copy(Type* et) {
    return cxx() && et->is_class() && !trivial_copy_type(et)
        && (user_copy_deep(et) || (full_dtor(et) && et->sd->dtor_observable));
}

bool Parser::holds_virtual_base(Type* t) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (!t->is_class() || !t->sd) return false;
    if (!t->sd->vbases.empty()) return true;
    return any_of(t->sd->bases, [&](const BaseSpec& b) { return holds_virtual_base(b.ty); })
        || any_of(t->sd->fields, [&](const Field& f) { return holds_virtual_base(f.ty); });
}

bool Parser::reloc_runs_user_code(Type* t) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (!t->is_class()) return false;
    if (holds_virtual_base(t)) return true;
    bool lib = lib_relocatable(t);
    bool user_dtor = !lib && full_dtor(t) && !t->sd->dtor->implicit
        && (!t->sd->dtor->defaulted || t->sd->dtor->req_pos);
    if (!lib && template_moves(t)) return true;
    if (trivial_copy_type(t) && !user_dtor) return false;
    auto user_ops = [&] {
        bool written = false;
        for (Func* m : t->sd->methods) {
            if (m->inst_of || m->tmpl_inst) continue;
            bool copy = m->method == S_assign;
            if (m->is_ctor && m->ty->params.size() > m->hidden && m->defaults_from(1)) {
                Type* p = m->ty->params[m->hidden];
                copy = p->kind == TypeKind::Ref && p->base->is_struct() && p->base->sd == t->sd;
            }
            if (!copy) continue;
            if ((!m->defaulted && !m->default_assign) || m->req_pos) return true;
            written = true;
        }
        return written && !trait_value("is_move_constructible", {Types::unqual(t)});
    };
    if (!lib && (user_dtor || user_ops())) return true;
    for (const BaseSpec& b : t->sd->bases)
        if (reloc_runs_user_code(b.ty)) return true;
    for (const Field& f : t->sd->fields)
        if ((lib || !f.variant) && reloc_runs_user_code(f.ty)) return true;
    return false;
}

bool Parser::template_moves(Type* t) {
    if (none_of(t->sd->member_templates, [](TemplateDef* d) { return d->is_ctor; })) return false;
    auto deletes = [&](Type* p, bool variant) {
        while (p->kind == TypeKind::Array) p = p->base;
        return variant ? !trivial_copy_type(p) : p->is_struct() && !trait_value("is_move_constructible", {p});
    };
    return any_of(t->sd->bases, [&](const BaseSpec& b) {
               return special_part_hidden(t->sd, b.ty, true, true, 2) || special_deleted(b.ty, true, true);
           })
        || any_of(t->sd->fields, [&](const Field& f) { return deletes(f.ty, f.variant); });
}

bool Parser::lib_relocatable(const Type* t) {
    if (!sym_relocatable_) sym_relocatable_ = interner().intern("__ftl_relocatable");
    for (const auto& [sym, ty] : t->sd->nested)
        if (sym == sym_relocatable_) return ty == void_type;
    return false;
}

Stmt* Parser::count_loop(Var* i, Var* n, SrcLoc loc) {
    Stmt* loop = mk_stmt(StmtKind::For, loc);
    loop->init = expr_stmt(assign(var_ref(i, loc), int_lit(0, long_type)), loc);
    loop->expr = binary(ExprKind::Lt, var_ref(i, loc), var_ref(n, loc), loc);
    loop->step = incdec(var_ref(i, loc), true, false, loc);
    return loop;
}

Stmt* Parser::block_of(InitList<Stmt*> list, SrcLoc loc) {
    Stmt* b = mk_stmt(StmtKind::Block, loc);
    for (Stmt* s : list) b->list().push_back(s);
    return b;
}

Func* Parser::reloc_helper(Type* cls) {
    HelperFn h(*this, type_key(cls) + "::__relocate", void_type, {ptr(cls), ptr(cls), long_type}, {"d", "s", "n"});
    if (!h.made) return h.f;
    Var *d = h[0], *s = h[1], *n = h[2];
    SrcLoc loc{};
    bool use_move = move_if_noexcept(cls);
    Stmt* b = mk_stmt(StmtKind::Block, loc);
    for (int pass = 0; pass < (use_move ? 1 : 2); ++pass) {
        Var* i = new_temp(long_type, loc);
        Stmt* loop = count_loop(i, n, loc);
        Expr* src = index(var_ref(s, loc), var_ref(i, loc), loc);
        if (pass == 0) {
            if (use_move) src->xvalue = true;
            else src = index(cast(var_ref(s, loc), ptr(Types::qual(cls, Type::cv_const))), var_ref(i, loc), loc);
            Vec<Expr*> one{src};
            usize tm = temps_.size();
            Expr* c = construct(cls, index(var_ref(d, loc), var_ref(i, loc), loc), one, loc);
            if (use_move) c = comma(c, destroy(index(var_ref(s, loc), var_ref(i, loc), loc), false));
            loop->body = expr_stmt(with_temps(tm, c), loc);
        } else {
            loop->body = expr_stmt(destroy(src, false), loc);
        }
        b->list().push_back(loop);
    }
    h.f->body = b;
    return h.f;
}

Expr* Parser::vec_slot(Var* slot, SrcLoc loc) {
    Expr* e = un(ExprKind::Deref, slot->ty->base, var_ref(slot, loc));
    e->vec_elem = true;
    return e;
}

Expr* Parser::vec_append(Expr* v, const Function<Expr*(Expr*)>& make_elem, SrcLoc loc) {
    Type* et = v->ty->base;
    Var* slot = new_temp(ptr(et), loc);
    auto make = [&](Expr* obj) {
        Expr* c = make_elem(obj);
        if (!et->needs_zero_init()) return c;
        return comma(
            bin(ExprKind::Assign, et, vec_slot(slot, loc), mk(ExprKind::InitList, et, loc)), c
        );
    };
    if (!observable_reloc(et)) {
        Var* t = new_temp(et, loc);
        Expr* c = make_elem(var_ref(t, loc));
        if (et->needs_zero_init())
            c = comma(bin(ExprKind::Assign, et, var_ref(t, loc), mk(ExprKind::InitList, et, loc)), c);
        Expr* grow = assign(
            var_ref(slot, loc), rt_call(HookId::rt_vec_grow, {addr_of(v), int_lit(et->size, long_type)}, loc)
        );
        c = comma(comma(cast(c, void_type), grow), bin(ExprKind::Assign, et, vec_slot(slot, loc), var_ref(t, loc)));
        return comma(cast(c, void_type), vec_slot(slot, loc));
    }
    Var* pv = new_temp(ptr(v->ty), loc);
    Var* np = new_temp(ptr(et), loc);
    auto vv = [&]() { return deref(var_ref(pv, loc), loc); };
    Expr* seq = assign(var_ref(pv, loc), addr_of(v));
    seq = comma(
        seq,
        assign(
            var_ref(slot, loc),
            cast(
                rt_call(
                    HookId::rt_vecx_slot,
                    {cast(var_ref(pv, loc), ptr(void_type)), int_lit(et->size, long_type),
                     cast(addr_of(var_ref(np, loc)), ptr(void_type))},
                    loc
                ),
                ptr(et)
            )
        )
    );
    seq = comma(seq, cast(make(vec_slot(slot, loc)), void_type));
    Expr* reloc = mk(ExprKind::Cond, void_type, loc);
    reloc->a = bin(ExprKind::Ne, cmp_type(), cast(var_ref(np, loc), long_type), int_lit(0, long_type));
    if (has_exc_ && (!move_if_noexcept(et) || !nothrow_special(et, 2)) && hook(HookId::lib_vec_reloc_copy))
        reloc->b = lib_call(
            HookId::lib_vec_reloc_copy,
            {var_ref(np, loc), member(vv(), vec_off(HookId::vec_data), ptr(et)),
             member(vv(), vec_off(HookId::vec_size), long_type), var_ref(slot, loc)},
            loc
        );
    else
        reloc->b =
            call(reloc_helper(et), {var_ref(np, loc), member(vv(), vec_off(HookId::vec_data), ptr(et)), member(vv(), vec_off(HookId::vec_size), long_type)}, loc);
    reloc->c = cast(int_lit(0, int_type), void_type);
    seq = comma(seq, reloc);
    seq = comma(
        seq,
        rt_call(
            HookId::rt_vecx_finish, {cast(var_ref(pv, loc), ptr(void_type)), cast(var_ref(np, loc), ptr(void_type))},
            loc
        )
    );
    return comma(seq, vec_slot(slot, loc));
}

bool Parser::inert_push_arg(const Expr* e, const Var* self) {
    if (e->ty && e->ty->is_vector()) return false;
    if (e->kind <= ExprKind::FuncRef) return true;
    switch (e->kind) {
        case ExprKind::InitList: return e->args().empty();
        case ExprKind::Assign: {
            const Expr* l = e->a;
            while (l->kind == ExprKind::Member) l = l->a;
            return l->kind == ExprKind::Var && l->var == self && inert_push_arg(e->b, self);
        }
        case ExprKind::Neg:
        case ExprKind::BitNot:
        case ExprKind::LogNot:
        case ExprKind::Cast:
        case ExprKind::Member: return inert_push_arg(e->a, self);
        case ExprKind::Add:
        case ExprKind::Sub:
        case ExprKind::Mul:
        case ExprKind::Shl:
        case ExprKind::Shr:
        case ExprKind::BitAnd:
        case ExprKind::BitOr:
        case ExprKind::BitXor:
        case ExprKind::Comma: return inert_push_arg(e->a, self) && inert_push_arg(e->b, self);
        default: return e->kind >= ExprKind::Eq && e->kind <= ExprKind::Ge && inert_push_arg(e->a, self)
                     && inert_push_arg(e->b, self);
    }
}

static bool stable_vector(const Expr* v) {
    while (v->kind == ExprKind::Member) v = v->a;
    if (v->kind == ExprKind::Deref) v = v->a;
    return v->kind == ExprKind::Var;
}

Expr* Parser::vector_push(Expr* v, Expr* x, SrcLoc loc, bool ordered, InitKind k) {
    if (fn_ && !stable_vector(v)) {
        Expr* set = pin_address(v, loc);
        return cast(comma(set, vector_push(v, x, loc, ordered, k)), void_type);
    }
    Type* et = v->ty->base;
    int obs = -1;
    auto observable = [&] { return bool(obs < 0 ? obs = observable_reloc(et) : obs); };
    if (!ordered && cxx() && et->is_class() && x->kind != ExprKind::InitList
        && x->ty->is_scalar() && !inert_push_arg(x, nullptr)) {
        Expr* last = comma_last(x);
        if (last->is_lvalue()) {
            Var* p = new_temp(ptr(x->ty), loc);
            return cast(
                comma(assign(var_ref(p, loc), addr_of(x)), vector_push(v, deref(var_ref(p, loc), loc), loc, true, k)),
                void_type
            );
        }
        Var* t = new_temp(x->ty, loc);
        return cast(comma(assign(var_ref(t, loc), x), vector_push(v, var_ref(t, loc), loc, true, k)), void_type);
    }
    if (!ordered && cxx() && et->is_class() && x->kind != ExprKind::InitList
        && x->ty->kind == TypeKind::Struct && !x->xvalue) {
        Expr* last = comma_last(x);
        if (!last->is_lvalue() && !last->xvalue && !(last->kind == ExprKind::Var && last->var->prvalue)
            && !inert_push_arg(x, nullptr)) {
            Var* t = owned_temp(x->ty, loc);
            x = comma(bin(ExprKind::Assign, x->ty, var_ref(t, loc), x), var_ref(t, loc));
        }
    }
    if (!ordered && cxx() && et->is_class() && x->kind == ExprKind::Comma) {
        Expr* pre = nullptr;
        Expr* last = x;
        for (; last->kind == ExprKind::Comma; last = last->b) pre = comma(pre, last->a);
        Var* tv = last->kind == ExprKind::Var ? last->var : nullptr;
        if (tv && tv->prvalue && !tv->alias && !tv->at_ptr && !last->xvalue && last->ty->kind == TypeKind::Struct
            && !inert_push_arg(x, tv)) {
            if (observable() || has_exc_ || last->ty->sd != et->sd) {
                Expr* xv = var_ref(tv, loc);
                xv->xvalue = true;
                return cast(comma(pre, vector_push(v, xv, loc, true, k)), void_type);
            }
            tv->no_dtor = true;
            Var* slot = new_temp(ptr(et), loc);
            Expr* grow = assign(
                var_ref(slot, loc), rt_call(HookId::rt_vec_grow, {addr_of(v), int_lit(et->size, long_type)}, loc)
            );
            Expr* mv = bin(ExprKind::Assign, et, vec_slot(slot, loc), var_ref(tv, loc));
            if (et->needs_zero_init())
                mv = comma(mv, bin(ExprKind::Assign, et, var_ref(tv, loc), mk(ExprKind::InitList, et, loc)));
            return cast(comma(comma(pre, grow), mv), void_type);
        }
    }
    auto move_in = [&](Var* t, Expr* built) {
        temp_dtor(t);
        Expr* xv = var_ref(t, loc);
        xv->xvalue = true;
        auto make = [&](Expr* obj) {
            Vec<Expr*> mv{xv};
            Expr* c = construct(et, obj, mv, loc);
            return c ? c : assign(obj, xv);
        };
        return cast(comma(built, vec_append(v, make, loc)), void_type);
    };
    if (x->kind == ExprKind::InitList && observable() && et->is_class() && cxx()) {
        Var* t = new_temp(et, loc);
        return move_in(t, list_init(et, var_ref(t, loc), x, loc));
    }
    if ((observable() || (has_exc_ && et->is_class() && cxx())) && x->kind != ExprKind::InitList) {
        if (observable() && et->is_class() && !x->ty->is_class()) {
            Var* t = new_temp(et, loc);
            Vec<Expr*> one{x};
            if (Expr* built = construct(et, var_ref(t, loc), one, loc, k)) return move_in(t, built);
        }
        return cast(
            vec_append(
                v,
                [&](Expr* obj) {
                    Vec<Expr*> one{x};
                    Expr* c = construct(et, obj, one, loc, k);
                    return c ? c : assign(obj, x);
                },
                loc
            ),
            void_type
        );
    }
    Var* slot = new_temp(ptr(et), loc);
    Expr* grow =
        assign(var_ref(slot, loc), rt_call(HookId::rt_vec_grow, {addr_of(v), int_lit(et->size, long_type)}, loc));
    Expr* dst = vec_slot(slot, loc);
    Expr* last = comma_last(x);
    bool prvalue = last->kind == ExprKind::Var && last->var->prvalue;
    if (et->is_class() && cxx() && x->kind != ExprKind::InitList && prvalue && inert_push_arg(x, last->var)) {
        Vec<Expr*> one{x};
        Expr* c = construct(et, dst, one, loc, k);
        if (c) return comma(grow, cast(c, void_type));
    }
    if (et->is_scalar()) {
        Var* t = new_temp(et, loc);
        return comma(comma(assign(var_ref(t, loc), x), grow), cast(assign(dst, var_ref(t, loc)), void_type));
    }
    Var* t = new_temp(et, loc);
    Expr* zero =
        bin(ExprKind::Assign, et, var_ref(t, loc),
            mk(ExprKind::InitList, et, loc));
    Expr* build;
    if (et->is_class() && cxx()) {
        if (x->kind == ExprKind::InitList) {
            build = list_init(et, var_ref(t, loc), x, loc);
        } else {
            Vec<Expr*> one{x};
            build = construct(et, var_ref(t, loc), one, loc, k);
            if (!build) build = copy_into(var_ref(t, loc), x, loc, true);
        }
    } else {
        build = copy_owning(var_ref(t, loc), x, loc, true);
    }
    return comma(
        comma(comma(zero, cast(build, void_type)), grow),
        cast(bin(ExprKind::Assign, et, dst, var_ref(t, loc)), void_type)
    );
}

Expr* Parser::uninit_resize(Expr* r) {
    const Vec<Expr*>& a = r->args();
    return rt_call(HookId::rt_vec_resize_uninit, a, r->loc);
}

Expr* Parser::swap_bits(Expr* a, Expr* b, Type* ty, SrcLoc loc) {
    Var* t = new_temp(ty, loc);
    Var* pa = new_temp(ptr(ty), loc);
    Var* pb = new_temp(ptr(ty), loc);
    Expr* seq = comma(assign(var_ref(pa, loc), addr_of(a)), assign(var_ref(pb, loc), addr_of(b)));
    seq = comma(seq, bin(ExprKind::Assign, ty, var_ref(t, loc), deref(var_ref(pa, loc), loc)));
    seq = comma(seq, bin(ExprKind::Assign, ty, deref(var_ref(pa, loc), loc), deref(var_ref(pb, loc), loc)));
    return comma(seq, cast(bin(ExprKind::Assign, ty, deref(var_ref(pb, loc), loc), var_ref(t, loc)), void_type));
}

Expr* Parser::vector_static_swap(Type* ty, SrcLoc loc) {
    if (!ty->is_vector() || ty->base->kind != TypeKind::Bool || !is(Tok::ColonColon) || peek(1).kind != Tok::Ident
        || interner().name(peek(1).sym) != "swap" || peek(2).kind != Tok::LParen)
        return nullptr;
    next();
    auto a = call_args();
    if (a.size() != 2) fatal(loc, "vector<bool>::swap takes two elements");
    return bool_elem_swap(a[0], a[1], a[0]->ty, loc);
}

Expr* Parser::bool_elem_swap(Expr* a, Expr* b, Type* elem, SrcLoc loc) {
    if (!a->is_lvalue() || !b->is_lvalue()) fatal(loc, "vector<bool>::swap takes two elements");
    Var* pa = new_temp(ptr(a->ty), loc);
    Var* pb = new_temp(ptr(b->ty), loc);
    Var* t = new_temp(elem, loc);
    Expr* seq = comma(assign(var_ref(pa, loc), addr_of(a)), assign(var_ref(pb, loc), addr_of(b)));
    seq = comma(seq, assign(var_ref(t, loc), deref(var_ref(pa, loc), loc)));
    seq = comma(seq, assign(deref(var_ref(pa, loc), loc), deref(var_ref(pb, loc), loc)));
    return cast(comma(seq, assign(deref(var_ref(pb, loc), loc), var_ref(t, loc))), void_type);
}

Expr* Parser::vector_library_member(Expr* v, StringView name, Vec<Expr*>& args, SrcLoc loc, HookId hid) {
    bool vec = hid == HookId::lib_vec_members;
    TemplateDef* td = cxx() ? hook_template(hid) : nullptr;
    if (!td) return nullptr;
    Type* host = instantiate_class(td, {TArg{vec ? v->ty->base : char_type, 0}});
    u32 sym = interner().intern(name);
    if (vec) declare_lazy_members(host, sym);
    if (!class_member_named(host, sym)
        && none_of(host->sd->member_templates, [&](const TemplateDef* m) { return m->name == sym; }))
        return nullptr;
    Expr* pre = nullptr;
    Expr* obj = v;
    for (; obj->kind == ExprKind::Comma; obj = obj->b) pre = comma(pre, obj->a);
    if (!obj->is_lvalue()) return nullptr;
    Expr* self = deref(cast(addr_of(obj), ptr(Types::qual(host, v->ty->cv))), loc);
    return comma(pre, method_call(self, sym, args, loc));
}

static bool writes_in(const Expr* e, int d = 0) {
    if (!e || d > 16) return false;
    if (e->kind == ExprKind::Assign || e->kind == ExprKind::PreInc || e->kind == ExprKind::PostInc
        || e->kind == ExprKind::Call)
        return true;
    return writes_in(e->a, d + 1) || writes_in(e->b, d + 1);
}

Expr* Parser::vector_method(Expr* v, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    if (name == "operator=" && args.size() == 1)
        return assign_expr(v, args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0], loc);
    if (cxx() && fn_ && !unevaluated() && v->is_lvalue() && writes_in(v) && name != "emplace_back") {
        Var* p = new_temp(obj_const(v) ? pointee_const_ptr(v->ty) : ptr(v->ty), loc);
        Expr* pre = assign(var_ref(p, loc), addr_of(v));
        return comma(pre, vector_method(un(ExprKind::Deref, v->ty, var_ref(p, loc)), name, args, loc));
    }
    if (!emplacing_) check_const_modifier(v, name, loc);
    if (name == "at") ++not_noexcept_;
    Type* et = v->ty->base;
    if (name == "emplace_back" && cxx()
        && (args.size() != 1 || (et->is_class() && !(args[0]->ty->is_class() && args[0]->ty->sd == et->sd)))
        && none_of(args, [](const Expr* a) { return a->kind == ExprKind::InitList; }))
        if (Expr* r = vector_library_member(v, name, args, loc)) return r;
    auto last_elem = [&](Var* pv) {
        return index(
            deref(var_ref(pv, loc), loc),
            binary(ExprKind::Sub, vec_size(deref(var_ref(pv, loc), loc)), int_lit(1, int_type), loc), loc
        );
    };
    if (name == "emplace_back" && cxx() && !emplacing_ && fn_) {
        Var* pv = new_temp(ptr(v->ty), loc);
        Expr* set = assign(var_ref(pv, loc), addr_of(v));
        Expr* r;
        {
            Override emplacing(emplacing_, true);
            r = vector_method(deref(var_ref(pv, loc), loc), name, args, loc);
        }
        return comma(comma(set, cast(r, void_type)), last_elem(pv));
    }
    if (name == "size") return un(ExprKind::Cast, ulong_type, vec_size(v));
    if (name == "empty") return bin(ExprKind::Eq, cmp_type(), vec_size(v), int_lit(0, ulong_type));
    if (name == "emplace_back" && et->is_class() && cxx()
        && !(args.size() == 1 && args[0]->ty->is_class() && args[0]->ty->sd == et->sd)) {
        return vec_append(
            v,
            [&](Expr* obj) {
                Expr* c = construct(et, obj, args, loc);
                if (!c) {
                    Expr* list = paren_list(args, loc);
                    c = aggregate_init(obj, list);
                }
                if (!args.empty()) return c;
                Expr* zero = rt_call(
                    "memset",
                    {cast(addr_of(obj), ptr(void_type)), int_lit(0, int_type), int_lit(et->size, long_type)}, loc
                );
                return comma(zero, c);
            },
            loc
        );
    }
    if (name == "emplace_back") {
        Var* pv = new_temp(ptr(v->ty), loc);
        Expr* set = assign(var_ref(pv, loc), addr_of(v));
        Expr* x = arg_at(args, 0);
        if (cxx() && et->is_scalar() && x->ty->is_class()) x = explicit_cast(x, et);
        if (cxx() && et->is_vector() && x->kind != ExprKind::InitList && !Types::unqual(unref(x->ty))->is_vector()) {
            Var* tmp = owned_temp(et, loc);
            Vec<Expr*> one{x};
            if (Expr* init = vector_init(tmp, one, nullptr, loc)) x = comma(init, var_ref(tmp, loc));
        }
        Expr* push = vector_push(deref(var_ref(pv, loc), loc), x, loc);
        return comma(comma(set, push), last_elem(pv));
    }
    if (name == "push_back") {
        Expr* x = as_const_source(arg_at(args, 0));
        if (Expr* e = cxx() && x->kind == ExprKind::InitList ? list_ref_elem(ref(et), x) : nullptr)
            x = e;
        if (cxx() && et->is_class() && has_user_ctor(et)
            && (x->kind == ExprKind::InitList || !same_type(Types::unqual(et), Types::unqual(unref(x->ty))))
            && !probe_list(x, [&] {
                   Vec<Expr*> one{x};
                   Expr* t = var_ref(new_temp(et, loc), loc);
                   Expr* c = x->kind == ExprKind::InitList ? list_init(et, t, x, loc, InitKind::CopyList) : construct(et, t, one, loc, InitKind::Copy);
                   return c != nullptr;
               }))
            return soft_error(loc, "no matching function for call to 'push_back' (the element's constructor is explicit)");
        if (cxx() && et->is_owning()) check_owning_init(et, x, OwnInit::Param);
        return vector_push(v, x, loc, false, InitKind::Copy);
    }
    if (name == "pop_back" && cxx() && et->is_struct() && dtor_may_throw(et, true))
        if (Expr* r = vector_library_member(v, name, args, loc)) return r;
    if (name == "pop_back" && cxx() && elem_needs_dtor(et)) {
        Var* pv = new_temp(ptr(v->ty), loc);
        Expr* seq = assign(var_ref(pv, loc), addr_of(v));
        seq = comma(seq, compound_assign(ExprKind::Sub, vec_size(deref(var_ref(pv, loc), loc)), int_lit(1, int_type), loc));
        Expr* last = index(deref(var_ref(pv, loc), loc), vec_size(deref(var_ref(pv, loc), loc)), loc);
        return cast(comma(seq, destroy_any(last)), void_type);
    }
    if (name == "clear" && cxx() && elem_needs_dtor(et))
        if (Expr* r = vector_library_member(v, name, args, loc)) return r;
    if (name == "pop_back")
        return cast(compound_assign(ExprKind::Sub, vec_size(v), int_lit(1, int_type), loc), void_type);
    if (name == "clear") return cast(assign(vec_size(v), int_lit(0, ulong_type)), void_type);
    if (name == "back") {
        Expr* pre;
        Expr* o = once_lvalue(v, &pre);
        Expr* r = index(o, binary(ExprKind::Sub, vec_size(o), int_lit(1, int_type), loc), loc);
        return comma(pre, r);
    }
    if (name == "front") return index(v, int_lit(0, int_type), loc);
    if (name == "at") {
        Expr* pre;
        Expr* d = once_lvalue(v, &pre);
        Expr* i = lib_call(
            "__ftl_check_index",
            {cast(arg_at(args, 0), long_type), cast(vec_size(d), long_type),
             int_lit(et->kind == TypeKind::Bool ? 2 : 0, int_type)}, loc
        );
        Expr* r = index(d, i, loc);
        return comma(pre, r);
    }
    auto iter_data = [&] { return vec_data(v); };
    if (name == "begin")
        return binary(ExprKind::Add, iter_data(), int_lit(0, long_type, loc), loc);
    if (name == "end") return binary(ExprKind::Add, iter_data(), vec_size(v), loc);
    if (Expr* d = name == "data" ? vec_data(v) : nullptr) return un(ExprKind::Cast, d->ty, d);
    if (name == "capacity") return un(ExprKind::Cast, ulong_type, vec_word(v, HookId::vec_cap));
    if (name == "swap" && args.size() == 2 && et->kind == TypeKind::Bool)
        return bool_elem_swap(args[0], args[1], et, loc);
    if (name == "swap") return swap_bits(v, arg_at(args, 0), v->ty, loc);
    auto const_data = [&](Expr* p) { return cxx() ? cast(p, ptr(Types::qual(v->ty->base, Type::cv_const))) : p; };
    if (name == "rbegin" || name == "rend" || name == "crbegin" || name == "crend") {
        Expr* p = name.ends_with("begin") ? binary(ExprKind::Add, iter_data(), vec_size(v), loc) : iter_data();
        return lib_call(HookId::lib_make_rev, {name[0] == 'c' ? const_data(p) : p}, loc);
    }
    if (name == "cbegin" || name == "cend")
        return const_data(
            binary(ExprKind::Add, iter_data(), name == "cbegin" ? int_lit(0, long_type, loc) : vec_size(v), loc));
    if (Expr* r = vector_library_member(v, name, args, loc)) return r;
    if (!diag_quiet()) {
        static const char* const vector_members[] = {"size", "empty", "push_back", "pop_back", "emplace_back",
            "clear", "insert", "erase", "begin", "end", "back", "front", "at", "reserve", "resize", "capacity",
            "data", "assign", "swap", "rbegin", "rend", "emplace", "shrink_to_fit", nullptr};
        suggest_from(name, vector_members);
    }
    member_entities(v->ty, name, loc);
    fatal(loc, "no member named '{}' in 'std::vector'", name);
}

Expr* Parser::vec_construct_from(Expr* ve, Expr* src, SrcLoc loc) {
    Type* vt = ve->ty;
    if (is_rvalue(src) && !obj_const(src)) {
        Expr* m = materialize(src);
        Var* ps = new_temp(ptr(vt), loc);
        Expr* seq = assign(var_ref(ps, loc), addr_of(m));
        for (u32 off = 0; off < vt->size; off += 8) {
            Expr* from = member(deref(var_ref(ps, loc), loc), off, long_type);
            seq = comma(seq, assign(member(ve, off, long_type), from));
            seq = comma(
                seq, assign(member(deref(var_ref(ps, loc), loc), off, long_type), int_lit(0, long_type, loc))
            );
        }
        return seq;
    }
    Var* ps = new_temp(ptr(vt), loc);
    Expr* seq = assign(var_ref(ps, loc), addr_of(materialize(src)));
    Expr* sv = un(ExprKind::Deref, vt, var_ref(ps, loc));
    seq = comma(
        seq,
        rt_call(
            HookId::rt_vec_resize, {addr_of(ve), cast(vec_size(sv), long_type), int_lit(vt->base->size, long_type)},
            loc
        )
    );
    if (unevaluated()) return seq;
    return comma(
        seq,
        call(
            elem_copy_helper(vt->base, true, vt, src),
            {vec_data(ve), vec_data(sv), cast(vec_size(sv), long_type), int_lit(1, long_type)}, loc
        )
    );
}

bool Parser::own_swap(Type* t) {
    if (!cxx() || !t->is_class() || !t->sd) return false;
    Vec<Expr*> a{lvalue_of(t), lvalue_of(t)};
    Vec<Func*> cands;
    adl_cands(interner().intern("swap"), a, nullptr, nullptr, cands);
    for (Func* f : cands) {
        if (f->runtime || (f->inst_of != nullptr) || f->ty->params.size() != f->hidden + 2u) continue;
        bool same = true;
        for (usize i = 0; i < 2; ++i) {
            Type* pt = f->ty->params[f->hidden + i];
            same &= pt->kind == TypeKind::Ref && same_type(pt->base, t);
        }
        if (same) return true;
    }
    return false;
}

Expr* Parser::algorithm_call(StringView name, Vec<Expr*>& args, SrcLoc loc) {
    Expr* first = rvalue(arg_at(args, 0));
    Expr* last = rvalue(arg_at(args, 1));
    Type* fe = first->ty->base;
    if (!first->ty->is_ptr() || (name == "reverse" && (own_swap(fe) || (fe->is_class() && !trivial_copy_type(fe))))) {
        Vec<Expr*> a{first, last};
        if (args.size() > 2) a.push_back(args[2]);
        return lib_call(name == "reverse" ? "__ftl_reverse_any" : "__ftl_sort_any", std::move(a), loc);
    }
    Type* et = first->ty->base;
    bool descending = false;
    bool comparator_is_less = false;
    const StructDef* cd = args.size() > 2 && args[2]->ty->is_struct() ? args[2]->ty->sd : nullptr;
    Type* ft = cd && !cd->bindings.empty() ? cd->bindings[0].second.ty : nullptr;
    if (const TemplateDef* ct = cd ? (cd->tmpl ? cd->tmpl : cd->spec_of) : nullptr; ct && ct->runtime && (et->is_arith()
        || et->is_string()) && (!ft || ft->kind == TypeKind::Void || same_type(Types::unqual(ft), et))) {
        descending = is_hook(ct->name, HookId::lib_greater);
        comparator_is_less = is_hook(ct->name, HookId::lib_less);
    }
    bool fast = !et->is_enum
        && (et->kind == TypeKind::Int || et->kind == TypeKind::Long || et->kind == TypeKind::UInt || et->kind == TypeKind::ULong
            || (et->kind == TypeKind::Double && !lex_options.strict_std) || et->is_string());
    bool stable = name == "stable_sort";
    if (stable) name = "sort";
    if (name == "sort" && ((args.size() > 2 && !descending && !comparator_is_less) || !fast)) {
        Vec<Expr*> a{first, last};
        if (args.size() > 2) a.push_back(args[2]);
        const char* fn = stable ? (args.size() > 2 ? "__ftl_stable_sort_cmp" : "__ftl_stable_sort_lt")
                                : (args.size() > 2 ? "__ftl_sort_cmp" : "__ftl_sort_lt");
        const Entry* e = lookup(interner().intern(fn));
        if (!e) fatal(loc, "sorting '{}' elements is not supported by FTLC yet", Types::display(et));
        return call_overload_set(e, a, nullptr, loc);
    }
    const char* fn;
    if (name == "reverse") fn = "__ftl_reverse";
    else if (et->kind == TypeKind::Int) fn = "__ftl_sort_i32";
    else if (et->kind == TypeKind::Long) fn = "__ftl_sort_i64";
    else if (et->kind == TypeKind::UInt) fn = "__ftl_sort_u32";
    else if (et->kind == TypeKind::ULong) fn = "__ftl_sort_u64";
    else if (et->kind == TypeKind::Double) fn = "__ftl_sort_f64";
    else if (et->is_string()) fn = "__ftl_sort_str";
    else fn = nullptr;
    if (!fn) fatal(loc, "sorting '{}' elements is not supported by FTLC yet", Types::display(et));
    Var* p = new_temp(ptr(et), loc);
    Var* cnt = new_temp(long_type, loc);
    Expr* pre = comma(
        assign(var_ref(p, loc), first), assign(var_ref(cnt, loc), binary(ExprKind::Sub, last, var_ref(p, loc), loc))
    );
    Expr* c = name == "reverse"
        ? rt_call(fn, {var_ref(p, loc), var_ref(cnt, loc), int_lit(et->size, long_type)}, loc)
        : rt_call(fn, {var_ref(p, loc), var_ref(cnt, loc)}, loc);
    Expr* out = comma(pre, c);
    if (name == "sort" && descending)
        out = comma(
            out,
            rt_call(HookId::rt_reverse, {var_ref(p, loc), var_ref(cnt, loc), int_lit(et->size, long_type)}, loc)
        );
    return out;
}

bool Parser::exec_policy_arg(const Vec<Expr*>& args, usize callee) {
    if (!args[0]->ty->sd) return false;
    StringView n = interner().name(args[0]->ty->sd->name);
    if (!(n == "sequenced_policy" || n == "parallel_policy" || n == "parallel_unsequenced_policy"
          || n == "unsequenced_policy")
        || Types::display(Types::unqual(args[0]->ty)) != "std::execution::" + String(n))
        return false;
    if (callee > 0 && (toks_[callee - 1].kind == Tok::Dot || toks_[callee - 1].kind == Tok::Arrow)) return false;
    u32 sym = toks_[callee].sym;
    bool qualified = callee > 1 && toks_[callee - 1].kind == Tok::ColonColon && toks_[callee - 2].kind == Tok::Ident
        && toks_[callee - 2].sym != S_std;
    const Entry* e = qualified ? lookup_in(qualifier_ns(callee, cur_ns_), sym) : lookup(sym);
    if (!e) return !qualified;
    if (qualified && !e->rt && !(e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->runtime)
        && !(e->kind == EntryKind::Func && static_cast<Func*>(e->p)->runtime))
        return false;
    if (!qualified && !e->rt) return false;
    for (const BaseSpec& b : args[0]->ty->sd->bases) {
        String w = String(interner().name(b.ty->sd->name)) + " ";
        for (const Entry& o : table_[sym])
            for (TemplateDef* t = o.kind == EntryKind::Template && o.rt ? static_cast<TemplateDef*>(o.p) : nullptr; t;
                 t = t->next)
                if (StringView sh = t->sig_shape; sh.substr(0, sh.find(',', 1)).find("," + w) != StringView::npos)
                    return false;
    }
    return true;
}

Vec<Expr*> Parser::parse_args() {
    Vec<Expr*> args;
    usize callee = pos_ > 0 && toks_[pos_ - 1].kind == Tok::Ident ? pos_ - 1 : SIZE_MAX;
    expect(Tok::LParen);
    bool sv_gt = exchange(no_gt_, false), sv_q = exchange(qualified_call_, false);
    if (!accept(Tok::RParen)) {
        const Token *t = toks_.data(), *e = t + min(closer(pos_ - 1), toks_.size());
        bool ell = cxx() && std::any_of(t + pos_, e, [](const Token& x) { return x.kind == Tok::Ellipsis; });
        do {
            if (!(ell && expand_pack(args))) args.push_back(is(Tok::LBrace) && cxx() ? initializer() : assignment());
        } while (accept(Tok::Comma));
        expect(Tok::RParen);
    }
    no_gt_ = sv_gt;
    qualified_call_ = sv_q;
    if (callee != SIZE_MAX && !args.empty() && args[0]->ty->is_struct() && cxx() && exec_policy_arg(args, callee))
        args.erase(args.begin());
    if (view_on_) [[unlikely]]
        view_args_ = args, view_args_end_ = pos_;
    return args;
}

bool Parser::parse_spec(const String& f, usize& i, FmtSpec& s) {
    FmtDirective d;
    parse_fmt_directive(f, i, d);
    if (d.extended || d.width_star != SIZE_MAX || d.width_digits > 6 || d.prec_digits > 6
        || (d.prec_star != SIZE_MAX && d.prec_digits))
        return false;
    static constexpr char lengths[] = {0, 'H', 'h', 'l', 'L', 'L', 'L', 'L', 'L'};
    s = {d.flags, int(d.width), int(d.prec), lengths[d.len], f[i++], d.prec_star != SIZE_MAX};
    return true;
}

void Parser::check_wide_format(StringView name, Vec<Expr*>& args, SrcLoc loc) {
    const Expr* lit = as_wide_string_var(args[0]);
    if (!lit || lit->var->ty->base->chr != 4) return;
    String s;
    for (usize i = 0; i + 4 < lit->var->data.size(); i += 4) {
        u32 cp;
        std::memcpy(&cp, &lit->var->data[i], 4);
        put_utf8(s, cp);
    }
    format_call(name, args, loc, nullptr, nullptr, &s);
}

Expr* Parser::format_call(StringView name, Vec<Expr*>& args, SrcLoc loc, Expr* sink_open, Expr* sink_end,
                          const String* wide) {
    const String fmt = [&] {
        String s = wide ? *wide : lx_.strings[arg_at(args, 0)->ival];
        if (usize z = s.find('\0'); z != String::npos) s.resize(z);
        return s;
    }();
    bool nested = false;
    usize fields = 0, specs = 0;
    for (usize i = 0, depth = 0; i < fmt.size() && !nested; ++i) {
        if (!depth && (fmt[i] == '{' || fmt[i] == '}') && i + 1 < fmt.size() && fmt[i + 1] == fmt[i]) ++i;
        else if (fmt[i] == '{') nested = depth++ > 0, ++fields;
        else if (fmt[i] == '}' && depth) --depth;
        else if (fmt[i] == ':' && depth && i + 1 < fmt.size() && fmt[i + 1] != '}') ++specs;
    }
    bool dyn = fields + 1 < args.size() || specs > 0;
    auto with_context = [&]() -> Expr* {
        if (sink_open) return nullptr;
        if (name == "format") return lib_call(HookId::lib_format_rt, args, loc);
        return lib_call(name, std::move(args), loc);
    };
    bool needs_context = false;
    for (usize j = 1; j < args.size() && (!wide || nested || dyn); ++j) {
        Type* t = unref(args[j]->ty);
        bool own =
            (t->is_enum || (t->is_struct() && t->sd->user_class)) && user_formatter(t, wide ? wchar_type : char_type);
        if (!own && !(nested && !wide && (t->is_class() || t->is_vector()) && !t->is_string() && !is_str_view(t)))
            continue;
        if (!hook_entry(HookId::lib_format_rt)) break;
        if (wide) return nullptr;
        if (nested || dyn) return with_context();
        needs_context = true;
        break;
    }
    Expr* seq = nullptr;
    for (usize j = 1; j < args.size() && !wide && !needs_context; ++j) {
        usize k = target_args_right_to_left ? args.size() - j : j;
        Expr* a = args[k];
        if (is_pure(a)) continue;
        if (a->ty->is_scalar()) {
            a = rvalue(a);
            Var* t = new_temp(a->ty, loc);
            seq = comma(seq, assign(var_ref(t, loc), a));
            args[k] = var_ref(t, loc);
            continue;
        }
        Expr* m = materialize(a);
        if (m->kind == ExprKind::Comma && m->b->kind == ExprKind::Var) {
            seq = comma(seq, m->a);
            args[k] = m->b;
        } else if (m->is_lvalue()) {
            Var* t = new_temp(ptr(m->ty), loc);
            seq = comma(seq, assign(var_ref(t, loc), addr_of(m)));
            args[k] = un(ExprKind::Deref, m->ty, var_ref(t, loc));
        }
    }
    Var* out = name == "format" && !wide && !needs_context ? owned_temp(string_type, loc) : nullptr;
    Expr* pre = seq;
    Expr* checks = nullptr;
    seq = nullptr;
    if (out) seq = comma(seq, rt_call(HookId::rt_fmt_capture_begin, {addr_of(var_ref(out, loc))}, loc));
    String lit;
    auto flush = [&]() {
        if (lit.empty()) return;
        seq = comma(seq, put_text(lit, loc));
        lit.clear();
    };
    usize next = 1;
    int indexing = 0;
    for (usize i = 0; i < fmt.size(); ++i) {
        char c = fmt[i];
        if (c == '{' && i + 1 < fmt.size() && fmt[i + 1] == '{') {
            lit += '{';
            ++i;
            continue;
        }
        if (c == '}' && i + 1 < fmt.size() && fmt[i + 1] == '}') {
            lit += '}';
            ++i;
            continue;
        }
        if (c == '}') fatal(loc, "format: unmatched '}' in the format string");
        if (c != '{') {
            lit += c;
            continue;
        }
        usize close = i + 1;
        for (int depth = 1; close < fmt.size(); ++close) {
            if (fmt[close] == '{') ++depth;
            else if (fmt[close] == '}' && --depth == 0) break;
        }
        if (close >= fmt.size()) fatal(loc, "format: unmatched '{'");
        String field = fmt.substr(i + 1, close - i - 1);
        i = close;
        usize colon = field.find(':');
        String idx = field.substr(0, colon);
        String spec = colon == String::npos ? "" : field.substr(colon + 1);
        auto arg_index = [&](const String& id) -> usize {
            if (indexing != (id.empty() ? 1 : 2) && indexing)
                fatal(loc, "format: cannot switch between manual and automatic argument indexing");
            indexing = id.empty() ? 1 : 2;
            if (id.empty()) return next++;
            if (id.size() > 9 || !std::all_of(id.begin(), id.end(), [](char d) { return d >= '0' && d <= '9'; }))
                fatal(loc, "format: invalid argument index '{}'", id);
            return usize(std::stoul(id)) + 1;
        };
        usize argi = arg_index(idx);
        if (argi >= args.size()) fatal(loc, "format: argument index out of range");
        int fill = ' ', align = 0, sign = 0, alt = 0, zero = 0, width = 0, prec = -1, type = 0;
        Expr* width_arg = nullptr;
        Expr* prec_arg = nullptr;
        auto nested_arg = [&](usize& k) -> Expr* {
            usize e = spec.find('}', k);
            if (e == String::npos) fatal(loc, "format: unmatched '{' in a format spec");
            String id = spec.substr(k + 1, e - k - 1);
            k = e + 1;
            usize ai = arg_index(id);
            if (ai >= args.size()) fatal(loc, "format: argument index out of range");
            Expr* w = args[ai];
            bool literal = w->kind == ExprKind::Int && w->ival >= 0 && w->ty->kind != TypeKind::Char
                        && w->ty->kind != TypeKind::Bool;
            if (wide) return nullptr;
            if (!literal && hook_entry(HookId::lib_fmt_check))
                checks = comma(checks, lib_call(HookId::lib_fmt_check, {w, int_lit(0, int_type, loc)}, loc));
            return cast(rvalue(w), int_type);
        };
        usize k = 0;
        usize ulen = spec.empty() || u8(spec[0]) < 0xc0 ? 1
            : u8(spec[0]) < 0xe0                        ? 2
            : u8(spec[0]) < 0xf0                        ? 3
                                                                     : 4;
        if (spec.size() > ulen && strchr("<>^", spec[ulen])) {
            fill = ulen == 1 ? u8(spec[0]) : u8(spec[0]) & (0x7f >> ulen);
            for (usize j = 1; j < ulen; ++j) fill = fill << 6 | (spec[j] & 0x3f);
            align = spec[ulen];
            k = ulen + 1;
        } else if (!spec.empty() && strchr("<>^", spec[0])) {
            align = spec[0];
            k = 1;
        }
        bool minus = false;
        if (k < spec.size() && strchr("+- ", spec[k])) {
            sign = spec[k] == '-' ? 0 : spec[k];
            minus = !sign;
            ++k;
        }
        if (k < spec.size() && spec[k] == '#') {
            alt = 1;
            ++k;
        }
        if (k < spec.size() && spec[k] == '0') {
            zero = 1;
            ++k;
        }
        bool bad = k < spec.size() && spec[k] == '0';
        auto number = [&](int& v, const char* what) {
            while (k < spec.size() && isdigit(u8(spec[k]))) {
                if (v > 99999999) fatal(loc, "format: {} out of range", what);
                v = v * 10 + (spec[k++] - '0');
            }
        };
        auto digit = [&]() { return k < spec.size() && isdigit(u8(spec[k])); };
        if (k < spec.size() && spec[k] == '{') width_arg = nested_arg(k), bad |= digit();
        number(width, "width");
        if (k < spec.size() && spec[k] == '.') {
            ++k;
            prec = 0;
            bad |= !digit() && (k == spec.size() || spec[k] != '{');
            if (k < spec.size() && spec[k] == '{') prec_arg = nested_arg(k), bad |= digit();
            number(prec, "precision");
        }
        bool lform = k < spec.size() && spec[k] == 'L';
        if (lform) ++k;
        if (k < spec.size()) type = spec[k];
        bad |= k + (type != 0) < spec.size();
        Expr* a = args[argi];
        Type* t = a->ty;
        if (is_sf(t) && t->size == 2) a = cast(a, t = float_type);
        {
            bool chr = (t->kind == TypeKind::Char && !t->alt) || (wide && t->chr == 4),
                 boo = t->kind == TypeKind::Bool;
            bool fl = t->is_float() || is_sf(t);
            bool str = wide ? lib_tmpl(t, "basic_string") || lib_tmpl(t, "__ftl_ustring_view")
                    || ((t->kind == TypeKind::Array || t->is_ptr()) && t->base->chr == 4)
                    : t->is_string() || is_str_view(t)
                    || ((t->kind == TypeKind::Array || t->is_ptr()) && t->base->kind == TypeKind::Char);
            const char* ok = str ? "s?" : chr ? "?cbBdoxX" : boo ? "sbBdoxX" : fl ? "aAeEfFgG"
                : t->is_integer() || is_i128(t) ? "cbBdoxX" : t->is_ptr() ? "pP" : nullptr;
            bool text = str || ((chr || boo) && (!type || strchr("cs?", type)));
            if (ok && !t->is_enum && cxx() && !in_runtime() && !unevaluated() && !in_requires_
                && (bad || (type && !strchr(ok, type)) || (prec >= 0 && !str && !fl)
                    || ((text || t->is_ptr()) && (sign || minus || alt)) || (text && zero)
                    || ((str || t->is_ptr()) && lform)))
                fatal(arg_at(args, 0)->loc, "format: invalid format spec '{%s}' for argument %zu", field.c_str(),
                      argi);
        }
        if (wide || needs_context) continue;
        flush();
        auto I = [&](i64 v) { return int_lit(v, int_type, loc); };
        auto W = [&](i64 v) { return width_arg ? width_arg : I(v); };
        auto P = [&](i64 v) { return prec_arg ? prec_arg : I(v); };
        Expr* call;
        if (type == '?'
            && (t->is_string() || is_str_view(t) || (t->kind == TypeKind::Char && !t->alt)
                || ((t->kind == TypeKind::Array || t->is_ptr()) && t->base->kind == TypeKind::Char))
            && hook_entry(HookId::rt_fmt_user)) {
            call = user_format(a, spec, loc, checks);
        } else if (t->is_string() || is_str_view(t)) {
            Expr *d, *n, *spre;
            str_piece(t->is_string() ? materialize(a) : a, &d, &n, &spre, loc);
            call = comma(spre, rt_call(HookId::rt_fmt_str, {d, n, I(fill), I(align), W(width), P(prec)}, loc));
        } else if ((t->kind == TypeKind::Array && t->base->kind == TypeKind::Char)
                   || (t->is_ptr() && t->base->kind == TypeKind::Char)) {
            Var* p = new_temp(char_ptr_type, loc);
            Expr* set = assign(var_ref(p, loc), cast(rvalue(a), char_ptr_type));
            call = comma(
                set,
                rt_call(
                    "__ftl_fmt_str",
                    {var_ref(p, loc), rt_call("strlen", {var_ref(p, loc)}, loc), I(fill), I(align), W(width),
                     P(prec)},
                    loc
                )
            );
        } else if (t->kind == TypeKind::Bool && (type == 0 || type == 's')) {
            Expr* c2 = cond_of({char_ptr_type, condition(a), decay(str_literal("true", loc)),
                decay(str_literal("false", loc))}, loc);
            Var* p = new_temp(char_ptr_type, loc);
            call = comma(
                assign(var_ref(p, loc), c2),
                rt_call(
                    "__ftl_fmt_str",
                    {var_ref(p, loc), rt_call("strlen", {var_ref(p, loc)}, loc), I(fill), I(align), W(width),
                     I(-1)},
                    loc
                )
            );
        } else if (is_sf(t) && t->size == 16) {
            call = rt_call(
                is_ld(t) ? "__ftl_fmt_ld" : "__ftl_fmt_f128", {a, I(fill), I(align), I(sign), I(alt), I(zero), W(width), P(prec), I(type)}, loc
            );
        } else if (t->is_float() && t->size == 8 && spec.empty()) {
            call = rt_call("__ftl_fmt_f64_plain", {cast(a, double_type)}, loc);
        } else if (t->is_float()) {
            call = rt_call(
                t->size == 4 ? "__ftl_fmt_f32" : "__ftl_fmt_f64",
                {cast(a, double_type), I(fill), I(align), I(sign), I(alt), I(zero), W(width), P(prec), I(type)},
                loc
            );
        } else if (t->is_enum && user_formatter(t, char_type)) {
            call = user_format(a, spec, loc, checks);
        } else if (t->is_integer() || t->is_enum) {
            int ty = type;
            if (t->kind == TypeKind::Char && !t->alt && type == 0) ty = 'c';
            if (ty == 'c' && !(t->kind == TypeKind::Char && !t->alt) && t->kind != TypeKind::Bool && !t->is_enum
                && hook_entry(HookId::lib_fmt_check))
                checks = comma(checks, lib_call(HookId::lib_fmt_check, {a, int_lit(1, int_type, loc)}, loc));
            bool uch = t->kind == TypeKind::Char && !t->alt && ty != 'c';
            if (uch) a = cast(a, uchar_type);
            call = rt_call(
                "__ftl_fmt_int",
                {cast(a, long_type), I(uch || (t->is_unsigned() && t->kind != TypeKind::Bool)), I(fill), I(align), I(sign),
                 I(alt), I(zero), W(width), I(ty)},
                loc
            );
        } else if (t->is_ptr()) {
            if (cxx() && !in_runtime() && !t->nullp && t->base->kind != TypeKind::Void)
                fatal(loc, "format: no formatter for '{}' (cast the pointer to 'const void*')", Types::display(t));
            call = rt_call(
                "__ftl_fmt_int",
                {cast(a, long_type), I(1), I(fill), I(align), I(0), I(1), I(zero), W(width), I(type == 'P' ? 'X' : 'x')}, loc
            );
        } else if ((t->is_class() || t->is_vector()) && hook_entry(HookId::rt_fmt_user)) {
            call = user_format(a, spec, loc, checks);
        } else {
            fatal(loc, "format: an argument of type '{}' is not supported by FTLC yet", Types::display(t));
        }
        seq = comma(seq, call);
    }
    if (wide) return nullptr;
    if (needs_context) return with_context();
    if (name == "println") lit += '\n';
    flush();
    if (sink_open) return comma(comma(comma(pre, checks), comma(sink_open, seq)), sink_end);
    Expr* before = comma(pre, checks);
    if (out) return comma(comma(comma(before, seq), rt_call(HookId::rt_fmt_end, {}, loc)), var_ref(out, loc));
    if (args.size() < 2 || in_runtime() || pos_ < user_start_ || thr_known_ == 0) {
        seq = comma(before, seq);
        return cast(seq ? seq : int_lit(0, int_type, loc), void_type);
    }
    Expr* zero = int_lit(0, int_type, loc);
    Expr* whole = comma(comma(rt_call("__ftl_out_begin", {}, loc), seq), comma(rt_call("__ftl_out_end", {}, loc), zero));
    if (thr_known_ < 0) {
        whole = select(int_type, int_lit(1, int_type, loc), whole, comma(seq, zero), loc);
        thr_printfs_.push_back(whole);
    }
    return cast(comma(before, whole), void_type);
}

Expr* Parser::user_format(Expr* a, const String& spec, SrcLoc loc, Expr*& before) {
    Expr* us = lib_call(
        "__ftl_fmt_user",
        {a, str_literal(spec + "}", loc), int_lit(i64(spec.size()), long_type, loc)}, loc
    );
    Expr* spre;
    Expr* so = str_bind(materialize(us), &spre);
    Expr* call = rt_call(HookId::rt_put_str, {str_data(so), cast(str_size(so), long_type)}, loc);
    before = comma(before, spre);
    return call;
}

bool Parser::user_formatter(Type* t, Type* ch) {
    t = Types::unqual(t);
    const Entry* e = std_entry(interner().intern("formatter"));
    if (!e || e->kind != EntryKind::Template) return false;
    TemplateDef* td = static_cast<TemplateDef*>(e->p);
    for (auto& kv : td->class_inst) {
        Type* st = kv.second;
        if (st && st->is_struct() && st->sd && st->sd->spec_of == td && !st->sd->primary_args.empty()
            && st->sd->primary_args[0].second.ty == t
            && (st->sd->primary_args.size() < 2 || st->sd->primary_args[1].second.ty == ch))
            return true;
    }
    for (TemplateDef* ps : td->partials) {
        Vec<TArg> out;
        if (match_partial(td, ps, {{t, 0}, {ch, 0}}, out)) return true;
    }
    return false;
}

Expr* Parser::str_literal(const String& s, SrcLoc loc) {
    u32 idx = u32(lx_.strings.size());
    lx_.strings.push_back(s);
    Expr* e = mk(ExprKind::Str, array(char_type, i64(s.size()) + 1), loc);
    e->ival = idx;
    return e;
}

Expr* Parser::put_text(const String& s, SrcLoc loc) {
    if (s.size() == 1) return rt_call(HookId::rt_put_char, {int_lit(s[0], int_type)}, loc);
    return rt_call(
        HookId::rt_put_str, {decay(str_literal(s, loc)), int_lit(i64(s.size()), long_type)}, loc
    );
}

bool Parser::static_format(const String& fmt, usize nargs) {
    usize used = 0;
    for (usize i = 0; i < fmt.size();) {
        if (fmt[i++] != '%') continue;
        if (fmt[i] == '%') {
            ++i;
            continue;
        }
        FmtSpec sp;
        if (!parse_spec(fmt, i, sp)) return false;
        if (!strchr("diuxXopcsfFeEgG", sp.conv) || sp.conv == 0) return false;
        if (sp.length == 'l' && (sp.conv == 'c' || sp.conv == 's')) return false;
        if (sp.conv == 'p' && (sp.prec >= 0 || sp.prec_arg)) return false;
        used += sp.prec_arg ? 2 : 1;
    }
    return used == nargs;
}

Expr* Parser::sprintf_call(Vec<Expr*>& args, SrcLoc loc, StringView name) {
    usize fmt_at = name == "snprintf" ? 2 : 1;
    if (args.size() <= fmt_at || args[fmt_at]->kind != ExprKind::Str) return nullptr;
    const String& fmt = lx_.strings[args[fmt_at]->ival];
    bool file = name == "fprintf", nul = fmt.find('\0') != String::npos;
    Type* s = args.size() == 3 ? args[2]->ty : void_type;
    if (file && (fmt == "%s" || fmt == "%s\n") && (s->is_ptr() || s->kind == TypeKind::Array))
        return rt_call("__ftl_fprint_s", {args[0], args[2], int_lit(fmt.size() == 3, int_type)}, loc);
    if (file && args.size() == 2 && !nul && static_format(fmt, 0)) {
        String text;
        for (usize i = 0; i < fmt.size(); i += fmt[i] == '%' ? 2 : 1) text += fmt[i];
        auto n = i64(text.size());
        Expr* w = rt_call("__ftl_fd_write", {args[0], decay(str_literal(text, loc)), int_lit(n, long_type)}, loc);
        Expr* failed = binary(ExprKind::Lt, w, int_lit(n, long_type), loc);
        return cond_of({int_type, failed, int_lit(-1, int_type, loc), int_lit(n, int_type, loc)}, loc);
    }
    bool copy = args.size() == fmt_at + 1 || (name != "snprintf" && (fmt == "%s" || (file && fmt == "%s\n")));
    if (copy || nul || !static_format(fmt, args.size() - fmt_at - 1)) return nullptr;
    return printf_call(args, loc, fmt_at, name == "fprintf");
}

Expr* Parser::printf_call(Vec<Expr*>& args, SrcLoc loc, usize fmt_at, bool to_file) {
    bool sink = fmt_at > 0;
    if (args.empty()) fatal(loc, "printf requires a format");
    if (!sink && warn_on(Warn::Format) && !in_runtime() && !in_template_code()) {
        warn_format_security(args, 0, 1, loc);
        check_format(args, 0, 1, false);
    }
    if (args[0]->kind != ExprKind::Str && !sink) return rt_call(HookId::rt_printf, args, loc);
    if (!sink) {
        const String& f0 = lx_.strings[args[0]->ival];
        String probe;
        if (x87_ld()) {
            probe = f0;
            for (usize at = 0; at + 1 < probe.size(); ++at)
                if (probe[at] == 'L' && (probe[at + 1] == 'a' || probe[at + 1] == 'A')) probe[at + 1] = 'f';
        }
        if (f0.find('\0') != String::npos || !static_format(x87_ld() ? probe : f0, args.size() - 1))
            return rt_call(HookId::rt_printf, args, loc);
    }
    const String fmt = lx_.strings[args[fmt_at]->ival];
    for (usize i = 0, argi = fmt_at + 1; i < fmt.size();) {
        if (fmt[i++] != '%') continue;
        if (fmt[i] == '%') {
            ++i;
            continue;
        }
        FmtSpec s;
        parse_spec(fmt, i, s);
        argi += s.prec_arg;
        Type* t = Types::unqual(args[argi++]->ty);
        bool fp = strchr("fFeEgGaA", s.conv);
        bool ok = t->is_scalar() || t->kind == TypeKind::Array || t->kind == TypeKind::Func;
        if (!ok && !(is_ld(t) && fp) && !(is_i128(t) && !fp && !strchr("spnc", s.conv)))
            return sink ? nullptr : rt_call(HookId::rt_printf, args, loc);
    }
    Expr* seq = nullptr;
    usize last_effect = 0, first_effect = SIZE_MAX;
    for (usize k = 0; k < args.size(); ++k)
        if (!is_pure(args[k])) {
            last_effect = k;
            if (first_effect == SIZE_MAX) first_effect = k;
        }
    for (usize j = 0; j < args.size(); ++j) {
        usize k = target_args_right_to_left ? args.size() - 1 - j : j;
        if (k == fmt_at) continue;
        Expr* a = rvalue(args[k]);
        bool constant = a->kind == ExprKind::Int || a->kind == ExprKind::Float || a->kind == ExprKind::Str;
        bool late = target_args_right_to_left ? k < first_effect : k >= last_effect;
        if ((is_pure(a) && (constant || (late && (!sink || k < fmt_at)))) || !value_temp(a->ty)) continue;
        Var* t = new_temp(a->ty, loc);
        seq = comma(seq, assign(var_ref(t, loc), a));
        args[k] = var_ref(t, loc);
    }
    Expr* pre = exchange(seq, nullptr);
    usize argi = fmt_at + 1;
    String pending;
    auto flush_lit = [&]() {
        if (pending.empty()) return;
        seq = comma(seq, put_text(pending, loc));
        pending.clear();
    };
    for (usize i = 0; i < fmt.size();) {
        if (fmt[i] != '%') {
            pending += fmt[i++];
            continue;
        }
        ++i;
        if (fmt[i] == '%') {
            pending += '%';
            ++i;
            continue;
        }
        FmtSpec s;
        parse_spec(fmt, i, s);
        flush_lit();
        Expr* prec = int_lit(s.prec, int_type);
        if (s.prec_arg) {
            Var* p = new_temp(int_type, loc);
            seq = comma(seq, assign(var_ref(p, loc), cast(rvalue(args[argi++]), int_type)));
            Expr* neg = condition(binary(ExprKind::Lt, var_ref(p, loc), int_lit(0, int_type), loc));
            prec = cond_of({int_type, neg, int_lit(-1, int_type, loc), var_ref(p, loc)}, loc);
        }
        Expr* a = rvalue(args[argi++]);
        Expr* c;
        bool plain = s.flags == 0 && s.width == 0 && s.prec < 0 && !s.prec_arg;
        switch (s.conv) {
            case 'd':
            case 'i': {
                Type* t = s.length == 'l' || s.length == 'L' ? long_type
                    : s.length == 'h'                        ? short_type
                    : s.length == 'H'                        ? schar_type
                                                             : int_type;
                bool i32 = t == int_type;
                Expr* v = i32 ? cast(a, t) : cast(cast(a, t), long_type);
                c = plain ? (i32 ? rt_call("__ftl_put_i32", {v}, loc) : rt_call(HookId::rt_put_i64, {v}, loc))
                          : rt_call(
                                i32 ? "__ftl_put_fmt_i32" : "__ftl_put_fmt_int",
                                {v, int_lit(s.width, int_type), int_lit(s.flags, int_type), prec},
                                loc
                            );
                break;
            }
            case 'u':
            case 'x':
            case 'X':
            case 'o': {
                Type* t = s.length == 'l' || s.length == 'L' ? ulong_type
                    : s.length == 'h'                        ? ushort_type
                    : s.length == 'H'                        ? uchar_type
                                                             : uint_type;
                Expr* v = cast(cast(a, t), long_type);
                int fl = (s.flags & ~(FmtPlus | FmtSpace)) | FmtUnsigned
                    | (s.conv == 'x'       ? FmtHex
                           : s.conv == 'X' ? FmtHex | FmtUpper
                           : s.conv == 'o' ? FmtOctal
                                           : 0);
                c = (plain && s.conv == 'u')
                    ? rt_call(HookId::rt_put_u64, {v}, loc)
                    : rt_call(
                          "__ftl_put_fmt_int",
                          {v, int_lit(s.width, int_type), int_lit(fl, int_type), prec}, loc
                      );
                break;
            }
            case 'p':
                c = rt_call(
                    "__ftl_put_fmt_ptr",
                    {cast(a, long_type), int_lit(s.width, int_type), int_lit(s.flags, int_type)}, loc
                );
                break;
            case 'c':
                c = plain ? rt_call(HookId::rt_put_char, {cast(a, int_type)}, loc)
                          : rt_call(
                                "__ftl_put_fmt_char",
                                {cast(a, int_type), int_lit(s.width, int_type), int_lit(s.flags, int_type)}, loc
                            );
                break;
            case 's':
                if (a->ty->is_string()) fatal(loc, "printf %%s given std::string (use .c_str())");
                c = plain
                    ? rt_call(HookId::rt_put_fmt_cstr, {a}, loc)
                    : rt_call(
                          "__ftl_put_fmt_str",
                          {a, int_lit(s.width, int_type), int_lit(s.flags, int_type), prec},
                          loc
                      );
                break;
            case 'f':
            case 'F':
            case 'e':
            case 'E':
            case 'g':
            case 'G': {
                int mode = s.conv | 32;
                int fl = s.flags | ((s.conv >= 'A' && s.conv <= 'Z') ? FmtUpper : 0);
                if (is_ld(a->ty)) {
                    c = rt128(
                        "__ftl_put_fmt_ld",
                        {a, int_lit(s.width, int_type), int_lit(fl, int_type), prec,
                         int_lit(mode, int_type)},
                        loc
                    );
                    break;
                }
                c = rt_call(
                    "__ftl_put_fmt_f64",
                    {cast(a, double_type), int_lit(s.width, int_type), int_lit(fl, int_type),
                     prec, int_lit(mode, int_type)},
                    loc
                );
                break;
            }
            case 'a':
            case 'A':
                if (is_ld(a->ty)) {
                    c = rt128(
                        "__ftl_put_fmt_lda",
                        {a, int_lit(s.width, int_type), int_lit(s.flags, int_type), prec,
                         int_lit(s.conv == 'A', int_type)},
                        loc
                    );
                    break;
                }
                [[fallthrough]];
            default: fatal(loc, "printf: conversion '%%%c' is not supported by FTLC yet", s.conv);
        }
        seq = comma(seq, c);
    }
    flush_lit();
    if (to_file) {
        Var* save = new_temp(array(long_type, 4), loc);
        Expr* open = rt_call("__ftl_fprint_open", {decay(var_ref(save, loc))}, loc);
        Expr* close = rt_call("__ftl_fprint_close", {decay(var_ref(save, loc)), rvalue(args[0])}, loc);
        return comma(comma(comma(pre, open), seq), close);
    }
    if (sink) {
        Var* save = new_temp(array(long_type, 9), loc);
        Expr* n = fmt_at == 2 ? cast(rvalue(args[1]), ulong_type) : int_lit(0x7fffffff, ulong_type, loc);
        Expr* buf = cast(rvalue(args[0]), ptr(char_type));
        Expr* open = rt_call("__ftl_sink_open", {decay(var_ref(save, loc)), buf, n}, loc);
        return comma(comma(comma(pre, open), seq), rt_call("__ftl_sink_close", {decay(var_ref(save, loc))}, loc));
    }
    static const u32 sym_flushed = interner().intern("__ftl_oflushed"), sym_olen = interner().intern("__ftl_olen");
    const Entry* fe = lookup(sym_flushed);
    const Entry* le = lookup(sym_olen);
    if (!fe || !le || fe->kind != EntryKind::Var || le->kind != EntryKind::Var)
        return comma(comma(pre, seq), int_lit(0, int_type, loc));
    auto position = [&] {
        return bin(
            ExprKind::Add, long_type, cast(var_ref(static_cast<Var*>(fe->p), loc), long_type),
            cast(var_ref(static_cast<Var*>(le->p), loc), long_type)
        );
    };
    Var* start = new_temp(long_type, loc);
    Expr* n = bin(ExprKind::Sub, long_type, position(), var_ref(start, loc));
    Expr* from = assign(var_ref(start, loc), position());
    if (cxx() && !in_runtime()) from = comma(rt_call("__ftl_osb_take", {}, loc), from);
    Expr* pieces = comma(comma(from, seq), cast(n, int_type));
    if (in_runtime() || pos_ < user_start_ || thr_known_ == 0 || !seq) return comma(pre, pieces);
    Var* r = new_temp(int_type, loc);
    Expr* whole = comma(comma(rt_call("__ftl_out_begin", {}, loc), assign(var_ref(r, loc), pieces)),
                        comma(rt_call("__ftl_out_end", {}, loc), var_ref(r, loc)));
    if (thr_known_ == 1) return comma(pre, whole);
    Expr* pick = select(int_type, int_lit(1, int_type, loc), whole, pieces, loc);
    thr_printfs_.push_back(pick);
    return comma(pre, pick);
}

Expr* Parser::scanf_call(Vec<Expr*>& args, SrcLoc loc) {
    if (warn_on(Warn::Format) && !in_runtime() && !in_template_code()) {
        warn_format_security(args, 0, 1, loc);
        check_format(args, 0, 1, true);
    }
    bool simple = !args.empty() && args[0]->kind == ExprKind::Str;
    if (simple) {
        const String& f = lx_.strings[args[0]->ival];
        for (usize i = 0; simple && i < f.size(); ++i) {
            if (f[i] != '%') continue;
            if (f[i + 1] == '%') {
                ++i;
                continue;
            }
            if (x87_ld() && f[i + 1] == 'L' && i + 2 < f.size() && strchr("feg", f[i + 2]))
                continue;
            bool l = f[i + 1] == 'l';
            char c = f[i + 1 + l];
            simple = c && strchr(l ? "dfeg" : "dcs", c);
        }
    }
    if (!simple) return rt_call(HookId::rt_scanf, args, loc);
    const String fmt = lx_.strings[args[0]->ival];
    Expr* seq = nullptr;
    for (usize k = 1; k < args.size(); ++k) {
        Expr* a = rvalue(args[k]);
        if (a->kind == ExprKind::AddrOf && a->a->kind == ExprKind::Var) {
            args[k] = a;
            continue;
        }
        Var* t = new_temp(a->ty, loc);
        Expr* set = assign(var_ref(t, loc), a);
        seq = comma(seq, set);
        args[k] = var_ref(t, loc);
    }
    Var* lock = new_temp(long_type, loc);
    Expr* begin = assign(var_ref(lock, loc), rt_call(HookId::rt_scan_begin, {}, loc));
    seq = comma(seq, begin);
    usize argi = 1;
    for (usize i = 0; i < fmt.size();) {
        char ch = fmt[i];
        if (ch == ' ' || (ch >= '\t' && ch <= '\r')) {
            seq = comma(seq, rt_call(HookId::rt_scan_ws, {}, loc));
            ++i;
            continue;
        }
        if (ch != '%' || fmt[i + 1] == '%') {
            if (ch == '%') seq = comma(seq, rt_call(HookId::rt_scan_ws, {}, loc));
            seq = comma(seq, rt_call(HookId::rt_scan_lit, {int_lit(u8(ch), int_type)}, loc));
            i += ch == '%' ? 2 : 1;
            continue;
        }
        ++i;
        FmtSpec s;
        if (!parse_spec(fmt, i, s)) fatal(loc, "scanf: '*' is not supported by FTLC yet");
        if (argi >= args.size()) fatal(loc, "scanf: too few arguments for format");
        Expr* a = rvalue(args[argi++]);
        if (!a->ty->is_ptr()) fatal(a->loc, "scanf argument must be a pointer");
        const char* fn = nullptr;
        switch (s.conv) {
            case 'd': fn = s.length == 'l' || s.length == 'L' ? "__ftl_scan_i64" : "__ftl_scan_i32"; break;
            case 'f':
            case 'e':
            case 'g': fn = is_ld(a->ty->base) ? "__ftl_scan_ld" : "__ftl_scan_f64"; break;
            case 'c': fn = "__ftl_scan_char"; break;
            case 's': fn = "__ftl_scan_word"; break;
            default: fatal(loc, "scanf: conversion '%%%c' is not supported by FTLC yet", s.conv);
        }
        seq = comma(seq, rt_call(fn, {a}, loc));
    }
    return comma(seq, rt_call(HookId::rt_scan_end, {var_ref(lock, loc)}, loc));
}

Expr* Parser::lib_functional_cast(Type* ty, SrcLoc loc) {
    if (ty->is_vector() || is_ctad_placeholder(ty)) {
        Vec<Expr*> args;
        Expr* list = nullptr;
        if (is(Tok::LBrace)) list = initializer();
        else args = parse_args();
        if (is_ctad_placeholder(ty)) ty = ctad_deduce(ty, list ? list->args() : args, loc, !list);
        drop_string_allocator(ty, args);
        Var* tmp = ty->is_vector() ? prvalue_temp(ty, loc) : owned_temp(ty, loc);
        if (ty->is_string()) {
            if (list) return string_from_list(list, loc, true);
            if (args.size() >= 2) return comma(string_ctor_n(var_ref(tmp, loc), args, loc), var_ref(tmp, loc));
            if (args.empty()) return var_ref(tmp, loc);
            check_owning_init(ty, args[0], OwnInit::Direct);
            args[0] = direct_string_arg(ty, args[0]);
            return assign(var_ref(tmp, loc), args[0]);
        }
        if (!ty->is_vector())
            return comma(list ? list_init(ty, var_ref(tmp, loc), list, loc)
                              : args.empty() ? value_construct(ty, var_ref(tmp, loc), loc) : construct(ty, var_ref(tmp, loc), args, loc),
                         var_ref(tmp, loc));
        Expr* init = vector_init(tmp, args, list, loc);
        temp_dtor(tmp);
        return comma(init, var_ref(tmp, loc));
    }
    Var* tmp = owned_temp(string_type, loc);
    if (is(Tok::LBrace) && peek(1).kind == Tok::RBrace) {
        pos_ += 2;
        return var_ref(tmp, loc);
    }
    if (is(Tok::LBrace)) return string_from_list(initializer(), loc, true);
    Vec<Expr*> args = parse_args();
    drop_string_allocator(string_type, args);
    if (args.empty()) return var_ref(tmp, loc);
    if (args.size() >= 2) return comma(string_ctor_n(var_ref(tmp, loc), args, loc), var_ref(tmp, loc));
    if (Type* at = Types::unqual(unref(args[0]->ty));
        at->is_arith() || at->is_enum) {
        if (sfinae_fails()) return var_ref(tmp, loc);
        fatal(loc, "no std::string constructor takes a single arithmetic value");
    }
    check_owning_init(string_type, args[0], OwnInit::Direct);
    args[0] = direct_string_arg(string_type, args[0]);
    return assign(var_ref(tmp, loc), args[0]);
}

Expr* Parser::c_atomic(StringView name, SrcLoc loc) {
    StringView op = name;
    if (op.ends_with("_explicit")) op = op.substr(0, op.size() - 9);
    enum { Load, Store, Exchange, FetchOp, OpFetch, CasBool, CasOld, TestAndSet, Clear, ThreadFence, SignalFence,
           LockFree, Identity };
    int kind = -1, k = 0;
    bool by_ptr = false, gcc = op.starts_with("__"), seq_default = true;
    //@names-reported (the library image's name filter: the name is matched below, nothing is looked up)
    static const char* const ops[] = {"add", "sub", "and", "or", "xor", "nand"};
    static const ExprKind ek[] = {ExprKind::Add, ExprKind::Sub, ExprKind::BitAnd, ExprKind::BitOr, ExprKind::BitXor,
                                  ExprKind::BitAnd};
    auto fetch_name = [&](StringView rest, const char* pre, const char* post) {
        for (int i = 0; i < 6; ++i)
            if (rest == String(pre) + ops[i] + post) return i;
        return -1;
    };
    if (op == "atomic_load" || op == "__atomic_load_n") kind = Load;
    else if (op == "__atomic_load") kind = Load, by_ptr = true;
    else if (op == "atomic_store" || op == "__atomic_store_n") kind = Store;
    else if (op == "atomic_init") kind = Store, seq_default = false;
    else if (op == "__atomic_store") kind = Store, by_ptr = true;
    else if (op == "__sync_lock_release") kind = Store, seq_default = false;
    else if (op == "atomic_exchange" || op == "__atomic_exchange_n" || op == "__sync_lock_test_and_set")
        kind = Exchange;
    else if (op == "__atomic_exchange") kind = Exchange, by_ptr = true;
    else if (op == "atomic_compare_exchange_strong" || op == "atomic_compare_exchange_weak"
             || op == "__atomic_compare_exchange_n")
        kind = CasBool;
    else if (op == "__atomic_compare_exchange") kind = CasBool, by_ptr = true;
    else if (op == "__sync_bool_compare_and_swap") kind = CasBool;
    else if (op == "__sync_val_compare_and_swap") kind = CasOld;
    else if (op == "atomic_flag_test_and_set" || op == "__atomic_test_and_set") kind = TestAndSet;
    else if (op == "atomic_flag_clear" || op == "__atomic_clear") kind = Clear;
    else if (op == "atomic_thread_fence" || op == "__atomic_thread_fence" || op == "__sync_synchronize")
        kind = ThreadFence;
    else if (op == "atomic_signal_fence" || op == "__atomic_signal_fence") kind = SignalFence;
    else if (op == "atomic_is_lock_free" || op == "__atomic_is_lock_free" || op == "__atomic_always_lock_free")
        kind = LockFree;
    else if (op == "kill_dependency" || op == "ATOMIC_VAR_INIT") kind = Identity;
    else if ((k = fetch_name(op, "atomic_fetch_", "")) >= 0 || (k = fetch_name(op, "__atomic_fetch_", "")) >= 0
             || (k = fetch_name(op, "__sync_fetch_and_", "")) >= 0)
        kind = FetchOp;
    else if ((k = fetch_name(op, "__atomic_", "_fetch")) >= 0
             || (k = fetch_name(op, "__sync_", "_and_fetch")) >= 0)
        kind = OpFetch;
    //@end
    if (kind < 0) return nullptr;
    auto a = call_args();
    auto asm_op = [&](AsmOp o, i64 width, const Vec<Expr*>& args) { return asm_expr(o, width, args, loc); };
    auto seq_cst = [&](usize at) {
        i64 o = 5;
        if (a.size() > at && !constant_int(cast(rvalue(a[at]), long_type), &o)) o = 5;
        return o == 5;
    };
    if (kind == ThreadFence || kind == SignalFence) {
        bool full = kind == ThreadFence && (a.empty() || seq_cst(0));
        Expr* seq = a.empty() ? nullptr : cast(a[0], void_type);
        return cast(comma(seq, asm_op(full ? AsmOp::Mfence : AsmOp::Barrier, 0, {})), void_type);
    }
    if (kind == Identity) return arg_at(a, 0);
    if (kind == LockFree) {
        i64 n = 1;
        if (!a.empty()) {
            Expr* size = rvalue(a[0]);
            if (size->ty->is_ptr()) n = size->ty->base->size;
            else if (size->kind == ExprKind::Int) n = size->ival;
            else if (!const_eval(cast(size, long_type), &n)) n = 1;
        }
        bool yes = op == "__atomic_always_lock_free" ? n == 1 || n == 2 || n == 4 || n == 8 : n <= 8;
        Expr* seq = nullptr;
        for (Expr* x : a) seq = comma(seq, cast(x, void_type));
        return comma(seq, int_lit(yes, bool_type, loc));
    }
    Expr* p = rvalue(arg_at(a, 0));
    if (!p->ty->is_ptr()) fatal(loc, "{}: expected a pointer", name);
    Var* pv = new_temp(p->ty, loc);
    Expr* seq = assign(var_ref(pv, loc), p);
    auto obj = [&]() { return deref(var_ref(pv, loc), loc); };
    Type* t = p->ty->base;
    for (Type* u = nullptr; u != t;) u = t, t = Types::unqual(unqualified_type(unqualified_type(t, true), false));
    if (kind == TestAndSet || kind == Clear) t = char_type;
    Type* vt = t;
    if (t->is_float() && kind != FetchOp && kind != OpFetch) t = t->size == 4 ? int_type : long_type;
    if (vt != t && op.ends_with("_n"))
        fatal(loc, "{}: operand type '{}' is not an integer or a pointer", name,
              Types::display(vt));
    auto bits = [&](Expr* e, Type* to) {
        Var* v = new_temp(e->ty, loc);
        return comma(assign(var_ref(v, loc), e), pun(deref(cast(addr_of(var_ref(v, loc)), ptr(to)), loc)));
    };
    u32 w = t->size;
    bool lock_free = (t->is_integer() || t->is_ptr()) && (w == 1 || w == 2 || w == 4 || w == 8);
    Expr* addr = cast(var_ref(pv, loc), long_type);
    auto val = [&](usize i) {
        Expr* v = by_ptr ? deref(rvalue(arg_at(a, i)), loc) : arg_at(a, i);
        return vt == t ? cast(rvalue(v), t) : bits(cast(rvalue(v), vt), t);
    };
    auto as_t = [&](Expr* e) { return vt == t ? cast(e, t) : bits(cast(e, t), vt); };
    if (w == 16) {
        Type* vp = ptr(void_type);
        Expr* at = cast(var_ref(pv, loc), vp);
        auto tmp = [&](Expr* e) {
            Var* v = new_temp(t, loc);
            if (e) seq = comma(seq, assign(var_ref(v, loc), e));
            return v;
        };
        auto at_var = [&](Var* v) { return cast(addr_of(var_ref(v, loc)), vp); };
        auto arg_ptr = [&](usize i) { return cast(rvalue(arg_at(a, i)), vp); };
        auto rmw = [&](Var* v, Var* o, int o_op) {
            Expr* r = o ? at_var(o) : cast(int_lit(0, long_type, loc), vp);
            seq = comma(
                seq, rt_call(HookId::rt_atomic_rmw16, {at, at_var(v), r, int_lit(o_op, int_type, loc)}, loc)
            );
        };
        if (kind == Load && by_ptr)
            return cast(comma(seq, rt_call(HookId::rt_atomic_load16, {at, arg_ptr(1)}, loc)), void_type);
        if (kind == Load) {
            Var* o = tmp(nullptr);
            return comma(comma(seq, rt_call(HookId::rt_atomic_load16, {at, at_var(o)}, loc)), var_ref(o, loc));
        }
        if (kind == Store) {
            rmw(tmp(op == "__sync_lock_release" ? cast(int_lit(0, int_type, loc), t) : val(1)), nullptr, 6);
            return cast(seq, void_type);
        }
        if (kind == Exchange) {
            Var* o = tmp(nullptr);
            rmw(tmp(val(1)), o, 6);
            if (by_ptr)
                return cast(comma(seq, assign(deref(rvalue(arg_at(a, 2)), loc), var_ref(o, loc))), void_type);
            return comma(seq, var_ref(o, loc));
        }
        if (kind == FetchOp || kind == OpFetch) {
            if (!is_i128(t)) fatal(loc, "{}: this atomic operand type is not supported by FTLC yet",
                                   name);
            Var* v = tmp(val(1));
            Var* o = tmp(nullptr);
            rmw(v, o, k);
            if (kind == FetchOp) return comma(seq, var_ref(o, loc));
            Expr* nv = cast(binary(ek[k], var_ref(o, loc), var_ref(v, loc), loc), t);
            if (k == 5)
                nv = cast(binary(ExprKind::BitXor, nv, cast(int_lit(-1, long_type, loc), t), loc), t);
            return comma(seq, nv);
        }
        if (kind == CasBool || kind == CasOld) {
            bool sync = op.starts_with("__sync_");
            Var* ev = sync ? tmp(cast(rvalue(arg_at(a, 1)), t)) : nullptr;
            Expr* e = sync ? at_var(ev) : arg_ptr(1);
            if (!sync) {
                Var* ep = new_temp(vp, loc);
                seq = comma(seq, assign(var_ref(ep, loc), e));
                e = var_ref(ep, loc);
            }
            Expr* d = by_ptr ? arg_ptr(2) : at_var(tmp(cast(rvalue(arg_at(a, 2)), t)));
            Expr* ok = rt_call(HookId::rt_atomic_cas16, {at, e, d}, loc);
            if (kind == CasOld) return comma(comma(seq, cast(ok, void_type)), var_ref(ev, loc));
            return comma(seq, ok);
        }
    }
    if (!lock_free) {
        Expr* at = cast(var_ref(pv, loc), ptr(void_type));
        auto first = [&](Expr* e) {
            Var* v = new_temp(e->ty, loc);
            seq = comma(seq, assign(var_ref(v, loc), e));
            return var_ref(v, loc);
        };
        auto locked = [&](Expr* body, Expr* result) {
            Expr* e = comma(seq, rt_call(HookId::rt_atomic_lock, {at}, loc));
            e = comma(e, cast(body, void_type));
            e = comma(e, rt_call(HookId::rt_atomic_unlock, {cast(var_ref(pv, loc), ptr(void_type))}, loc));
            return result ? comma(e, result) : cast(e, void_type);
        };
        auto plain = [&] { return deref(cast(var_ref(pv, loc), ptr(t)), loc); };
        Override no_relock(atomic_copy_off_, true);
        if (kind == Load && by_ptr) {
            Expr* to = first(rvalue(arg_at(a, 1)));
            return locked(assign(deref(to, loc), plain()), nullptr);
        }
        if (kind == Load) {
            Var* o = new_temp(t, loc);
            return locked(assign(var_ref(o, loc), plain()), var_ref(o, loc));
        }
        if (kind == Store) {
            Expr* v = first(val(1));
            return locked(assign(plain(), v), nullptr);
        }
        if (kind == Exchange) {
            Expr* v = first(val(1));
            Expr* to = by_ptr ? first(rvalue(arg_at(a, 2))) : nullptr;
            Var* o = new_temp(t, loc);
            Expr* b = comma(assign(var_ref(o, loc), plain()), assign(plain(), v));
            if (!by_ptr) return locked(b, var_ref(o, loc));
            b = comma(b, assign(deref(to, loc), var_ref(o, loc)));
            return locked(b, nullptr);
        }
        if (kind == CasBool) {
            Expr* e = rvalue(arg_at(a, 1));
            Var* ep = new_temp(e->ty, loc);
            seq = comma(seq, assign(var_ref(ep, loc), e));
            Expr* dp = by_ptr ? rvalue(arg_at(a, 2)) : nullptr;
            if (!by_ptr) {
                Var* d = new_temp(t, loc);
                seq = comma(seq, assign(var_ref(d, loc), val(2)));
                dp = addr_of(var_ref(d, loc));
            }
            Var* dv = new_temp(dp->ty, loc);
            seq = comma(seq, assign(var_ref(dv, loc), dp));
            Var* ok = new_temp(bool_type, loc);
            auto vp = [&](Var* v) { return cast(var_ref(v, loc), ptr(void_type)); };
            auto copy = [&](Var* d, Var* s) {
                return cast(rt_call("memcpy", {vp(d), vp(s), int_lit(w, long_type, loc)}, loc), void_type);
            };
            Expr* same = rt_call("memcmp", {vp(pv), vp(ep), int_lit(w, long_type, loc)}, loc);
            Expr* b = assign(var_ref(ok, loc), binary(ExprKind::Eq, same, int_lit(0, int_type, loc), loc));
            Expr* c = cond_of({void_type, condition(var_ref(ok, loc)), copy(pv, dv), copy(ep, pv)}, loc);
            return locked(comma(b, c), var_ref(ok, loc));
        }
        fatal(loc, "{}: this atomic operand type is not supported by FTLC yet", name);
    }
    if (kind == Load) {
        Expr* r = as_t(asm_op(AsmOp::AtomicLoad, w, {int_lit(0, long_type, loc), addr}));
        if (by_ptr) return cast(comma(seq, assign(deref(rvalue(arg_at(a, 1)), loc), r)), void_type);
        return comma(seq, r);
    }
    if (kind == Store) {
        bool sc = seq_default && seq_cst(2);
        Expr* v = op == "__sync_lock_release" ? cast(int_lit(0, int_type, loc), t) : val(1);
        Expr* st = asm_op(sc ? AsmOp::AtomicXchg : AsmOp::AtomicStore, w, {int_lit(0, long_type, loc), addr, v});
        return cast(comma(seq, st), void_type);
    }
    if (kind == TestAndSet) {
        Expr* old = asm_op(AsmOp::AtomicXchg, 1, {int_lit(0, long_type, loc), addr, int_lit(1, long_type, loc)});
        return comma(seq, cast(as_t(old), bool_type));
    }
    if (kind == Clear) {
        bool sc = seq_cst(1);
        Expr* st = asm_op(
            sc ? AsmOp::AtomicXchg : AsmOp::AtomicStore, 1,
            {int_lit(0, long_type, loc), addr, int_lit(0, long_type, loc)}
        );
        return cast(comma(seq, st), void_type);
    }
    if (kind == Exchange) {
        Expr* r = as_t(asm_op(AsmOp::AtomicXchg, w, {int_lit(0, long_type, loc), addr, val(1)}));
        if (op == "__atomic_exchange")
            return cast(comma(seq, assign(deref(rvalue(arg_at(a, 2)), loc), r)), void_type);
        return comma(seq, r);
    }
    if (kind == FetchOp || kind == OpFetch) {
        if (t->bitw && t->bitw < 8 * w) {
            ExprKind e = k == 5 ? ExprKind::BitNot : ek[k];
            return comma(seq, atomic_cas_loop(e, deref(cast(var_ref(pv, loc), ptr(t)), loc), val(1), kind == FetchOp, loc));
        }
        Var* v = new_temp(t, loc);
        seq = comma(seq, assign(var_ref(v, loc), val(1)));
        Expr* x = cast(var_ref(v, loc), long_type);
        if (t->is_ptr() && !gcc && k <= 1)
            x = bin(ExprKind::Mul, long_type, x, int_lit(t->base->size ? t->base->size : 1, long_type, loc));
        if (k == 1) x = bin(ExprKind::Sub, long_type, int_lit(0, long_type, loc), x);
        static const AsmOp kinds[] = {AsmOp::AtomicXadd, AsmOp::AtomicXadd, AsmOp::AtomicAnd, AsmOp::AtomicOr,
            AsmOp::AtomicXor, AsmOp::AtomicNand};
        Expr* old = as_t(asm_op(kinds[k], w, {int_lit(0, long_type, loc), addr, x}));
        if (kind == FetchOp) return comma(seq, old);
        Expr* nv = t->is_ptr() || k <= 1
            ? cast(bin(ek[k], ulong_type, cast(old, ulong_type), cast(var_ref(v, loc), ulong_type)), t)
            : cast(binary(ek[k], old, var_ref(v, loc), loc), t);
        if (k == 5) nv = cast(binary(ExprKind::BitXor, nv, cast(int_lit(-1, long_type, loc), t), loc), t);
        return comma(seq, nv);
    }
    Var* ev = new_temp(t, loc);
    Var* ep = nullptr;
    auto expected = [&] {
        return vt == t ? deref(var_ref(ep, loc), loc) : pun(deref(cast(var_ref(ep, loc), ptr(t)), loc));
    };
    if (kind == CasBool && (gcc ? op != "__sync_bool_compare_and_swap" : true)) {
        Expr* e = rvalue(arg_at(a, 1));
        if (!e->ty->is_ptr() || e->ty->base->kind == TypeKind::Void || e->ty->base->size != vt->size)
            fatal(loc, "{}: the expected value's type '{}' is not of the atomic object's size", name, Types::display(e->ty));
        ep = new_temp(e->ty, loc);
        seq = comma(seq, assign(var_ref(ep, loc), e));
        seq = comma(seq, assign(var_ref(ev, loc), cast(expected(), t)));
    } else {
        seq = comma(seq, assign(var_ref(ev, loc), val(1)));
    }
    Var* old = new_temp(t, loc);
    Expr* cas = asm_op(AsmOp::AtomicCas, w, {var_ref(ev, loc), addr, val(2)});
    seq = comma(seq, assign(var_ref(old, loc), cast(cas, t)));
    if (kind == CasOld) return comma(seq, as_t(var_ref(old, loc)));
    Var* ok = new_temp(bool_type, loc);
    seq = comma(seq, assign(var_ref(ok, loc), binary(ExprKind::Eq, var_ref(old, loc), var_ref(ev, loc), loc)));
    if (ep) {
        Expr* c = cond_of({void_type, condition(var_ref(ok, loc)), cast(int_lit(0, int_type, loc), void_type),
            cast(assign(expected(), var_ref(old, loc)), void_type)}, loc);
        seq = comma(seq, c);
    }
    return comma(seq, var_ref(ok, loc));
}

Expr* Parser::minmax_call(StringView name, bool adl, SrcLoc loc) {
    usize at = pos_, n_temps = temps_.size();
    u32 sym = peek().sym;
    Type* explicit_t = nullptr;
    next();
    if (cxx() && is(Tok::Lt)) {
        next();
        explicit_t = type_name();
        close_angle();
    }
    if (!is(Tok::LParen) || (cxx() && name[0] == 'm' && unevaluated())) return rewound(at);
    auto a = parse_args();
    auto std_own = [&] {
        const Entry* e = lookup_q(qual_std, sym);
        Vec<Func*> own;
        if (e && e->kind == EntryKind::Template)
            for (Func* f = static_cast<TemplateDef*>(e->p)->plain; f; f = f->next_overload)
                if (!f->runtime) own.push_back(f);
        Func* f = nullptr;
        if (own.empty() || !softly([&] { return (f = pick_overload(own, a, SrcLoc{}, nullptr, sym)) != nullptr; }))
            return false;
        if (a.size() < 2 || a[0]->kind == ExprKind::InitList
            || !same_type(Types::unqual(unref(a[0]->ty)), Types::unqual(unref(a[1]->ty))))
            return true;
        for (usize i = 0; i < a.size(); ++i)
            if (f->hidden + i >= f->ty->params.size()
                || !same_type(Types::unqual(unref(f->ty->params[f->hidden + i])), Types::unqual(unref(a[i]->ty))))
                return false;
        return true;
    };
    const Entry* ue = nullptr;
    for (usize i = sym < table_.size() && !explicit_t && !in_runtime() ? table_[sym].size() : 0; i-- > 0 && !ue;)
        if (const Entry& u = table_[sym][i]; u.in_std && !u.rt && u.depth == 0 && u.kind == EntryKind::Template
            && static_cast<TemplateDef*>(u.p)->next)
            ue = &u;
    if (ue) {
        Vec<Func*> own;
        bool deduces = false;
        for (TemplateDef* t = static_cast<TemplateDef*>(ue->p); t && !t->runtime && !deduces; t = t->next)
            deduces = softly([&] { Vec<TArg> out; return deduce(t, a, out); });
        for (Func* f = static_cast<TemplateDef*>(ue->p)->plain; f; f = f->next_overload)
            if (!f->runtime) own.push_back(f);
        if (deduces || (!own.empty() && softly([&] { return pick_overload(own, a, SrcLoc{}, nullptr, sym) != nullptr; }))) {
            Entry e = *ue;
            return call_overload_set(&e, a, nullptr, loc);
        }
    }
    if ((a.size() == 1 && a[0]->kind != ExprKind::InitList) || a.empty() || a.size() > 3 || (adl && adl_adds_own(sym, a))
        || (!explicit_t && !in_runtime() && std_own())) return back_out(at, n_temps);
    bool fast = name[0] != 'm';
    if (!fast && a.size() == 2 && a[0]->kind != ExprKind::InitList && a[1]->kind != ExprKind::InitList) {
        if (!explicit_t) check_minmax_deduction(name, a, loc);
        auto decl = [](const Expr* e) { return Types::unqual(e->ty->bf_of ? e->ty->bf_of : e->ty); };
        fast = a[0]->ty->is_arith() && a[1]->ty->is_arith()
            && (explicit_t ? explicit_t->is_arith() : same_type(decl(a[0]), decl(a[1])));
        if (fast && !explicit_t) explicit_t = decl(a[0]);
    }
    if (!fast && !explicit_t && a[0]->kind == ExprKind::InitList && !a[0]->args().empty() && !in_template_code()) {
        auto decl = [&](Expr* e) { return Types::unqual(e->ty->bf_of ? e->ty->bf_of : decayed_type(e)); };
        Expr* first = a[0]->args()[0];
        for (Expr* x : a[0]->args())
            if (first->kind != ExprKind::InitList && x->kind != ExprKind::InitList && !same_type(decl(x), decl(first)))
                fatal(x->loc, "no matching function for call to '%.*s': the list's elements are '%s' and '%s'",
                      int(name.size()), name.data(), Types::display(decl(first)).c_str(),
                      Types::display(decl(x)).c_str());
    }
    if (!fast) {
        const Entry* e = explicit_t ? nullptr : lookup_q(qual_std, sym);
        if (!e || e->kind != EntryKind::Template) return back_out(at, n_temps);
        Entry copy = *e;
        return call_overload_set(&copy, a, nullptr, loc);
    }
    bool lvalue = false;
    for (Expr*& x : a)
        if (name[0] == 'm' && (x->bit_width || !same_type(Types::unqual(x->ty), Types::unqual(explicit_t))))
            x = cast(rvalue(x), Types::unqual(explicit_t));
        else lvalue |= name[0] == 'm' && x->is_lvalue();
    if (name[0] == 'm') explicit_t = nullptr;
    bool addr = amp_pos_ && amp_pos_ <= at && at - amp_pos_ < 8;
    for (usize k = amp_pos_; addr && k < at; ++k)
        addr = toks_[k].kind == Tok::LParen || toks_[k].kind == Tok::ColonColon || toks_[k].sym == S_std;
    if (ref_return_ctx_ && !addr && name[0] == 'm') {
        usize s = at;
        while (s >= 2 && toks_[s - 1].kind == Tok::ColonColon && toks_[s - 2].kind == Tok::Ident) s -= 2;
        if (s >= 1 && toks_[s - 1].kind == Tok::ColonColon) --s;
        usize arm[2] = {SIZE_MAX, SIZE_MAX};
        for (usize k = ret_at_, n = 0; s > ret_at_ && k < s; k = opens(toks_[k].kind) ? closer(k) + 1 : k + 1)
            if (toks_[k].kind == Tok::Question) {
                if (n++ == 0) arm[0] = k + 1;
            } else if (toks_[k].kind == Tok::Colon && n && --n == 0) {
                arm[1] = k + 1;
                break;
            }
        Tok after = peek().kind;
        addr = (s == ret_at_ || s == arm[0] || s == arm[1]) && (after == Tok::Semi || after == Tok::Colon);
    }
    return finish_minmax(name, explicit_t, a, loc, addr || lvalue);
}

Expr* Parser::finish_minmax(StringView name, Type* explicit_t, Vec<Expr*>& a, SrcLoc loc, bool addr) {
    if (cxx() && name[0] == 'm') ++not_noexcept_;
    if (explicit_t && a[0]->kind != ExprKind::InitList)
        for (usize k = 0; k < min<usize>(a.size(), 2); ++k) {
            Expr*& x = a[k];
            Vec<Expr*> one{x};
            Var* t = explicit_t->is_class() && unref(x->ty) != explicit_t ? owned_temp(explicit_t, loc) : nullptr;
            Expr* c = t ? construct(explicit_t, var_ref(t, loc), one, loc) : nullptr;
            x = c ? comma(c, var_ref(t, loc)) : cast(x, explicit_t);
        }
    if (cxx() && !explicit_t && name[0] == 'm' && a.size() >= 2
        && a[0]->kind != ExprKind::InitList)
        check_minmax_deduction(name, a, loc);
    bool is_max = name[name.size() - 1] == 'x';
    if (!a.empty() && a[0]->kind == ExprKind::InitList) {
        Expr* list = a[0];
        if (list->args().empty()) fatal(loc, "empty initializer list");
        Type* t = explicit_t ? Types::unqual(explicit_t) : decayed_type(list->args()[0]);
        auto decl = [&](Expr* e) { return Types::unqual(e->ty->bf_of ? e->ty->bf_of : decayed_type(e)); };
        for (Expr* x : list->args())
            if (!explicit_t && !in_template_code() && !same_type(decl(x), decl(list->args()[0])))
                fatal(x->loc, "no matching function for call to '{}': the list's elements are '{}' and '{}'",
                      name, Types::display(decl(list->args()[0])),
                      Types::display(decl(x)));
            else if (!explicit_t && t->is_arith() && x->ty->is_arith() && Types::unqual(t) != Types::unqual(x->ty))
                t = arith_conv(t, x->ty);
        Var* best = t->is_class() ? owned_temp(t, loc) : new_temp(t, loc);
        Expr* seq = t->is_class() ? copy_into(var_ref(best, loc), list->args()[0], loc, true)
                                  : assign(var_ref(best, loc), list->args()[0]);
        for (usize i = 1; i < list->args().size(); ++i) {
            Var* cur = new_temp(t, loc);
            if (t->is_class()) temp_dtor(cur);
            seq = comma(
                seq,
                t->is_class() ? copy_into(var_ref(cur, loc), list->args()[i], loc, true)
                              : assign(var_ref(cur, loc), list->args()[i])
            );
            Expr* better;
            if (a.size() > 1) {
                Vec<Expr*> ca = is_max ? Vec<Expr*>{var_ref(best, loc), var_ref(cur, loc)}
                                       : Vec<Expr*>{var_ref(cur, loc), var_ref(best, loc)};
                better = call_callable(a[1], ca, loc);
            } else {
                better = is_max ? binary(ExprKind::Lt, var_ref(best, loc), var_ref(cur, loc), loc)
                                : binary(ExprKind::Lt, var_ref(cur, loc), var_ref(best, loc), loc);
            }
            Expr* c = condition(better);
            seq = comma(seq, when(c, t->is_class() ? copy_into(var_ref(best, loc), var_ref(cur, loc), loc)
                                                   : assign(var_ref(best, loc), var_ref(cur, loc)), loc));
        }
        return comma(seq, var_ref(best, loc));
    }
    if (Type* t = name[0] == 'f' ? sf_math_type(name, a) : nullptr)
        if (Expr* r = sf_math(t, name, a, loc)) return r;
    if (name[0] == 'f' && a.size() == 2 && (cxx() || tgmath())) {
        Expr* x = rvalue(a[0]);
        Expr* y = rvalue(a[1]);
        if (is_ld(x->ty) != is_ld(y->ty) && (is_ld(x->ty) || x->ty->is_arith()) && (is_ld(y->ty) || y->ty->is_arith()))
            a[0] = cast(x, ld_type()), a[1] = cast(y, ld_type());
    }
    if (name[0] == 'f' && a.size() == 2 && !cxx() && !tgmath())
        for (Expr*& e : a)
            if (is_sf(rvalue(e)->ty)) e = cast(rvalue(e), double_type);
    bool ref = cxx() && name[0] == 'm' && a.size() == 2 && addr;
    if (ref)
        for (Expr*& x : a) x = x->bit_width ? rvalue(x) : x;
    if (ref || a.size() != 2 || !a[0]->ty->is_arith() || !a[1]->ty->is_arith()) {
        Expr* x = arg_at(a, 0);
        Expr* y = arg_at(a, 1);
        Type* t = cxx() && name[0] == 'm' ? Types::qual(Types::unqual(x->ty), Type::cv_const) : x->ty;
        if (ref && a.size() == 2 && x->ty->is_arith() && y->ty->is_arith()) {
            Expr* pre = nullptr;
            for (Expr** e : {&x, &y})
                if ((*e)->is_lvalue() && is_pure(*e)) continue;
                else if (!(*e)->is_lvalue()) {
                    Var* v = new_temp(Types::unqual(t), loc);
                    pre = comma(pre, assign(var_ref(v, loc), *e));
                    *e = var_ref(v, loc);
                } else {
                    Var* p = new_temp(ptr(t), loc);
                    pre = comma(pre, assign(var_ref(p, loc), addr_of(*e)));
                    *e = deref(var_ref(p, loc), loc);
                }
            Expr* lt = binary(ExprKind::Lt, is_max ? x : y, is_max ? y : x, loc);
            Expr* c = select(ptr(t), condition(lt), cast(addr_of(y), ptr(t)), cast(addr_of(x), ptr(t)), loc);
            return comma(pre, deref(c, loc));
        }
        Var* px = new_temp(ptr(t), loc);
        Var* py = new_temp(ptr(t), loc);
        Expr* pre = comma(
            assign(var_ref(px, loc), addr_of(materialize(x))),
            assign(var_ref(py, loc), addr_of(materialize(y)))
        );
        Expr* lt;
        if (a.size() > 2) {
            Vec<Expr*> ca = is_max ? Vec<Expr*>{deref(var_ref(px, loc), loc), deref(var_ref(py, loc), loc)}
                                   : Vec<Expr*>{deref(var_ref(py, loc), loc), deref(var_ref(px, loc), loc)};
            lt = call_callable(a[2], ca, loc);
        } else {
            lt = is_max
                ? binary(ExprKind::Lt, deref(var_ref(px, loc), loc), deref(var_ref(py, loc), loc), loc)
                : binary(ExprKind::Lt, deref(var_ref(py, loc), loc), deref(var_ref(px, loc), loc), loc);
            if (name[0] == 'f')
                lt = binary(ExprKind::LogOr, lt,
                            binary(ExprKind::Ne, deref(var_ref(px, loc), loc), deref(var_ref(px, loc), loc), loc), loc);
        }
        Expr* c = select(ptr(t), condition(lt), var_ref(py, loc), var_ref(px, loc), loc);
        return comma(pre, deref(c, loc));
    }
    Expr* x = rvalue(arg_at(a, 0));
    Expr* y = rvalue(arg_at(a, 1));
    bool f32 = (cxx() || tgmath()) && x->ty->kind == TypeKind::Float && y->ty->kind == TypeKind::Float;
    Type* t = name[0] == 'f'                                                      ? (f32 ? float_type : double_type)
        : cxx() && same_type(Types::unqual(x->ty), Types::unqual(y->ty)) ? Types::unqual(x->ty)
                                                                          : arith_conv(x->ty, y->ty);
    if (f64 cx, cy; name[0] == 'f' && float_literal(x, &cx) && float_literal(y, &cy)) {
        f64 r = cx != cx ? cy : (is_max ? cy > cx : cy < cx) ? cy : cx;
        Expr* k = mk(ExprKind::Float, t, loc);
        k->fval = r;
        return k;
    }
    Expr* pre = nullptr;
    for (Expr** e : {&x, &y})
        if (!is_pure(*e)) {
            Var* v = new_temp(t, loc);
            pre = comma(pre, assign(var_ref(v, loc), *e));
            *e = var_ref(v, loc);
        }
    if (name[0] == 'f') {
        x = cast(x, t);
        y = cast(y, t);
        Expr* pick = select(t, binary(is_max ? ExprKind::Gt : ExprKind::Lt, y, x, loc), y, x, loc);
        Expr* c = select(t, binary(ExprKind::Ne, x, x, loc), y, pick, loc);
        return comma(pre, c);
    }
    Expr* cmp = binary(ExprKind::Lt, is_max ? x : y, is_max ? y : x, loc);
    Expr* c = select(t, cmp, cast(y, t), cast(x, t), loc);
    return comma(pre, c);
}

bool Parser::adl_adds_own(u32 sym, Vec<Expr*>& a) {
    bool own = false;
    for (Expr* x : a) {
        Type* t = unref(x->ty);
        while (t->kind == TypeKind::Ptr || t->kind == TypeKind::Array) t = t->base;
        own |= (t->is_class() && t->sd && t->sd->user_class && t->sd->ns) || t->kind == TypeKind::Func || t->is_enum;
    }
    if (!own) return false;
    Vec<Func*> cands;
    adl_cands(sym, a, nullptr, nullptr, cands);
    erase_if(cands, [](Func* f) { return f->runtime; });
    return !cands.empty() && softly([&] { return pick_overload(cands, a, SrcLoc{}, nullptr, sym) != nullptr; });
}

bool Parser::own_beats_hook(u32 sym, Vec<Expr*>& a, bool lib_viable) {
    const Entry* e = in_runtime() ? nullptr : lookup_q(qual_std, sym);
    if (!e || e->kind != EntryKind::Template) return false;
    Vec<Func*> own;
    for (Func* f = static_cast<TemplateDef*>(e->p)->plain; f; f = f->next_overload)
        if (!f->runtime && !f->ns) own.push_back(f);
    Func* f = nullptr;
    if (own.empty() || !softly([&] { return (f = pick_overload(own, a, SrcLoc{}, nullptr, sym)) != nullptr; }))
        return false;
    if (!lib_viable) return true;
    for (usize i = 0; i < a.size(); ++i) {
        if (f->hidden + i >= f->ty->params.size()) return false;
        Type* p = f->ty->params[f->hidden + i];
        if (!same_type(Types::unqual(unref(p)), Types::unqual(unref(a[i]->ty)))) return false;
        if (p->kind != TypeKind::Ref) continue;
        u8 cv = (p->pcv | unref(p)->cv) & (Type::cv_const | Type::cv_volatile);
        if ((cv & ~arg_obj_cv(a[i])) || (!p->rref && is_rvalue(a[i]))) return false;
    }
    return true;
}

Expr* Parser::hooked_call(u32 sym, bool qualified, bool adl, SrcLoc loc) {
    Tok after = peek(1).kind;
    if (is_hook(sym, HookId::lib_move) || is_hook(sym, HookId::lib_forward))
        return std_move_call(sym != hook(HookId::lib_move), adl, loc);
    if (is_hook(sym, HookId::lib_max) || is_hook(sym, HookId::lib_min)) return minmax_call(interner().name(sym), adl, loc);
    if (is_hook(sym, HookId::lib_visit) && (after == Tok::LParen || after == Tok::Lt)) return visit_call(adl, loc);
    if ((is_hook(sym, HookId::lib_holds_alternative) || is_hook(sym, HookId::lib_get_if)) && after == Tok::Lt)
        return variant_access_call(sym == hook(HookId::lib_get_if), adl, loc);
    if (is_hook(sym, HookId::lib_get) && after == Tok::Lt) return get_call(adl, loc);
    bool sort = is_hook(sym, HookId::lib_sort) || is_hook(sym, HookId::lib_reverse);
    bool swap = is_hook(sym, HookId::lib_swap), invoke = is_hook(sym, HookId::lib_invoke);
    bool to_str = is_hook(sym, HookId::lib_to_string);
    if (!(sort || swap || invoke || to_str) || after != Tok::LParen) return nullptr;
    usize at = pos_, n_temps = temps_.size();
    auto a = call_args();
    if (Expr* r = finish_hooked_call(sym, a, qualified, adl, loc)) return r;
    return back_out(at, n_temps);
}

Expr* Parser::finish_hooked_call(u32 sym, Vec<Expr*>& a, bool qualified, bool adl, SrcLoc loc) {
    bool sort = is_hook(sym, HookId::lib_sort) || is_hook(sym, HookId::lib_reverse);
    bool swap = is_hook(sym, HookId::lib_swap), invoke = is_hook(sym, HookId::lib_invoke);
    bool to_str = is_hook(sym, HookId::lib_to_string);
    if (!qualified && (swap || to_str)) {
        auto lvalue = [&](Expr* x) { return !is_rvalue(x) && !(arg_obj_cv(x) & Type::cv_const); };
        Type* t = a.empty() ? nullptr : unref(a[0]->ty);
        bool lib = swap ? a.size() == 2 && lvalue(a[0]) && lvalue(a[1])
                && same_type(Types::unqual(t), Types::unqual(unref(a[1]->ty)))
                        : a.size() == 1 && (t->is_arith() || t->is_enum || is_sf(t)) && !scoped_enum(Types::unqual(t))
                && !t->is_class();
        if (own_beats_hook(sym, a, lib)) return nullptr;
    }
    if (swap) return swap_expand(a, false, qualified, loc);
    if (invoke && !a.empty() && in_runtime()) return invoke_expand(a, loc);
    if (!(adl && adl_adds_own(sym, a))) {
        if (sort && a.size() >= 2 && a.size() <= (is_hook(sym, HookId::lib_reverse) ? 2u : 3u)
            && same_type(Types::unqual(rvalue(a[0])->ty), Types::unqual(rvalue(a[1])->ty)))
            return algorithm_call(interner().name(sym), a, loc);
        if (invoke && !a.empty()) return invoke_expand(a, loc);
        if (Expr* x = to_str && a.size() == 1 ? rvalue(a[0]) : nullptr;
            x && (x->ty->is_arith() || x->ty->is_enum || is_sf(x->ty)) && !scoped_enum(Types::unqual(x->ty))
            && !x->ty->is_class()) {
            if (x->ty->is_enum) x = cast(x, promote(x->ty));
            Var* t = owned_temp(string_type, loc);
            Expr* r = addr_of(var_ref(t, loc));
            Expr* c = is_sf(x->ty)        ? call_func(rt(HookId::rt_str_from_ld), {r, cast(x, ld_type())}, loc)
                : x->ty->is_float()    ? rt_call(HookId::rt_str_from_f64, {r, cast(x, double_type)}, loc)
                : x->ty->is_unsigned() ? rt_call(HookId::rt_str_from_u64, {r, x}, loc)
                                       : rt_call(HookId::rt_str_from_i64, {r, x}, loc);
            return comma(c, var_ref(t, loc));
        }
    }
    return nullptr;
}

Expr* Parser::invoke_expand(Vec<Expr*>& a, SrcLoc loc) {
    Expr* f = a[0];
    Vec<Expr*> rest(a.begin() + 1, a.end());
    if (f->ty->mem_of) {
        if (rest.empty()) fatal(loc, "invoke of a member pointer needs an object");
        Expr* obj = rest[0];
        rest.erase(rest.begin());
        Type* mc = f->ty->mem_of;
        if (obj->ty->is_class() && obj->ty->sd->tmpl && obj->ty->sd->tmpl->runtime
            && interner().name(obj->ty->sd->tmpl->name) == "reference_wrapper") {
            Vec<Expr*> none;
            obj = method_call(obj, S_get, none, loc);
        }
        if (obj->ty->is_class() && mc->is_class() && obj->ty->sd != mc->sd
            && !is_base_of(mc, obj->ty, nullptr)) {
            if (Expr* r = ref_conversion(obj, mc)) obj = r;
            else if (Expr* d = user_operator("operator*", {obj}, loc)) obj = d;
        }
        Expr* b = apply_member_ptr(obj, obj->ty->kind == TypeKind::Ptr, rvalue(f), loc);
        if (b->ty->kind != TypeKind::Void || !b->ty->mem_of) {
            if (rest.empty()) return b;
            return soft_error(loc, "invoke of a pointer to data member with arguments");
        }
        Vec<Expr*> full{b->a};
        full.insert(full.end(), rest.begin(), rest.end());
        return call_through_pointer(b->b, b->ty->base, full, loc);
    }
    return call_callable(f, rest, loc);
}

Expr* Parser::visit_call(bool adl, SrcLoc loc) {
    usize at = pos_, n_temps = temps_.size();
    u32 sym = peek().sym;
    next();
    Type* rt = nullptr;
    if (is(Tok::Lt)) {
        next();
        rt = type_name();
        close_angle();
    }
    auto args = parse_args();
    if (Expr* r = finish_visit(rt, args, adl, sym, loc)) return r;
    return back_out(at, n_temps);
}

Expr* Parser::finish_visit(Type* rt, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc) {
    if (adl && adl_adds_own(sym, args)) return nullptr;
    for (usize i = 1; i < args.size(); ++i)
        if (Type* b = variant_base(args[i]->ty)) {
            bool xv = !lvalue_like(args[i]) || args[i]->xvalue;
            if (obj_const(args[i])) b = Types::qual(b, Type::cv_const);
            args[i] = deref(upcast(addr_of(xv ? materialize(args[i]) : args[i]), b, true), loc);
            if (xv) args[i] = as_xvalue(args[i]);
        }
    Type* ft = args.empty() ? nullptr : args[0]->ty;
    if (rt || (ft && args[0]->kind != ExprKind::FuncRef && !(ft->is_struct() && !is_function_wrapper(ft))))
        return nullptr;
    bool all_variants = args.size() >= 3 || args.size() == 1;
    for (usize i = 1; i < args.size(); ++i) all_variants &= is_variant(args[i]->ty);
    if (all_variants) return lib_call(HookId::lib_visitn, args, loc);
    if (args.size() == 2 && is_variant(args[1]->ty)) return variant_visit(args[0], args[1], loc);
    return soft_error(loc, "no matching function for call to 'visit'");
}

Expr* Parser::variant_access_call(bool get_if, bool adl, SrcLoc loc) {
    usize at = pos_, n_temps = temps_.size();
    u32 sym = peek().sym;
    next();
    next();
    Type* t = nullptr;
    i64 idx = 0;
    usize targ = pos_;
    if (!get_if || (is_type_start(0) && softly([&] { return type_name(), is(Tok::Gt) || is(Tok::Shr); }))) {
        pos_ = targ;
        t = type_name();
    } else {
        pos_ = targ;
        idx = template_int_arg();
    }
    close_angle();
    auto args = parse_args();
    if (Expr* r = finish_variant_access(get_if, t, idx, args, adl, sym, loc)) return r;
    return back_out(at, n_temps);
}

Expr* Parser::finish_variant_access(bool get_if, Type* t, i64 idx, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc) {
    Expr* x = args.size() == 1 ? args[0] : nullptr;
    if (!x || !is_variant(get_if && x->ty->is_ptr() ? x->ty->base : x->ty) || (get_if && !x->ty->is_ptr())
        || (adl && adl_adds_own(sym, args)))
        return nullptr;
    if (get_if) {
        Var* p = new_temp(x->ty, loc);
        int k = t ? variant_index_of(x->ty->base, t, loc) : int(idx);
        if (!t) t = variant_field(deref(var_ref(p, loc), loc), k)->ty;
        bool pc = points_to_const(x) || (t->cv & Type::cv_const);
        Type* rt = pc ? pointee_const_ptr(t) : ptr(t);
        Expr* c = mk(ExprKind::Cond, rt, loc);
        c->a = bin(ExprKind::LogAnd, cmp_type(),
                   bin(ExprKind::Ne, cmp_type(), var_ref(p, loc), cast(int_lit(0, long_type, loc), x->ty)),
                   bin(ExprKind::Eq, cmp_type(), variant_field(deref(var_ref(p, loc), loc), -1), int_lit(k, int_type)));
        c->b = addr_of(variant_field(deref(var_ref(p, loc), loc), k));
        c->c = cast(int_lit(0, long_type, loc), rt);
        return comma(assign(var_ref(p, loc), rvalue(x)), c);
    }
    int k = variant_index_of(x->ty, t, loc);
    return bin(ExprKind::Eq, cmp_type(), variant_field(x, -1), int_lit(k, int_type));
}

Expr* Parser::get_call(bool adl, SrcLoc loc) {
    usize at = pos_, n_temps = temps_.size();
    u32 sym = peek().sym;
    next();
    next();
    Type* by_type = nullptr;
    i64 idx = 0;
    bool spelled_type = is_type_start(0);
    if (spelled_type && is(Tok::Ident) && peek(1).kind == Tok::ColonColon) {
        usize p = pos_;
        spelled_type = softly([&] {
            type_name();
            return is(Tok::Gt) || is(Tok::Shr);
        });
        pos_ = p;
    }
    if (spelled_type) {
        by_type = type_name();
    } else {
        idx = template_int_arg();
    }
    if (!is(Tok::Gt) && !is(Tok::Shr)) return rewound(at);
    close_angle();
    if (!is(Tok::LParen)) return rewound(at);
    auto args = parse_args();
    if (Expr* r = finish_get(by_type, idx, args, adl, sym, loc)) return r;
    return back_out(at, n_temps);
}

Expr* Parser::finish_get(Type* by_type, i64 idx, Vec<Expr*>& args, bool adl, u32 sym, SrcLoc loc) {
    Expr* x = args.size() == 1 ? args[0] : nullptr;
    StructDef* sd = x && x->ty->is_struct() ? x->ty->sd : nullptr;
    bool arr = sd && sd->tmpl && is_hook(sd->tmpl->name, HookId::lib_array);
    if (!sd || !sd->tmpl || !sd->tmpl->runtime || in_pattern_
        || !(is_variant(x->ty) || arr || sd->field_pack || is_hook(sd->tmpl->name, HookId::lib_pair))
        || (by_type && arr) || (adl && adl_adds_own(sym, args)))
        return nullptr;
    bool rv = is_rvalue(x);
    if (is_variant(x->ty)) {
        int k = by_type ? variant_index_of(x->ty, by_type, loc) : int(idx);
        Var* p = new_temp(obj_const(x) ? pointee_const_ptr(x->ty) : ptr(x->ty), loc);
        Expr* v = deref(var_ref(p, loc), loc);
        Expr* c = cond_of({void_type, bin(ExprKind::Eq, cmp_type(), variant_field(v, -1), int_lit(k, int_type)),
            cast(int_lit(0, int_type, loc), void_type),
            cast(lib_call(HookId::lib_bad_variant, {}, loc), void_type)}, loc);
        Expr* alt = variant_field(deref(var_ref(p, loc), loc), k);
        bool xv = x->xvalue || rv;
        Expr* r = deref(comma(comma(assign(var_ref(p, loc), addr_of(materialize(x))), c), addr_of(alt)), loc);
        return xv ? as_xvalue(r) : r;
    }
    if (by_type) {
        idx = -1;
        for (usize i = 0, n = 0; i < sd->fields.size(); ++i) {
            const Field& f = sd->fields[i];
            Type* ft = f.is_const && f.ty->kind != TypeKind::Ref ? Types::qual(f.ty, Type::cv_const) : f.ty;
            if (same_type_cv(ft, by_type)) idx = n++ ? -1 : i64(i);
        }
    }
    if (arr) {
        u32 off;
        const Field* ef = find_field(x->ty, hook(HookId::array_elems), &off);
        if (!ef || ef->ty->kind != TypeKind::Array || idx < 0 || u64(idx) >= u64(ef->ty->count))
            return nullptr;
    } else if (idx < 0 || idx >= i64(sd->fields.size())) {
        return nullptr;
    }
    return lib_elem(x, idx, loc);
}

Expr* Parser::lib_elem(Expr* x, i64 idx, SrcLoc loc) {
    if (!x->ty->is_struct() || !x->ty->sd->tmpl || !x->ty->sd->tmpl->runtime) fatal(loc, "__builtin_ftl_field of a non-library class");
    StructDef* sd = x->ty->sd;
    bool rv = is_rvalue(x);
    if (is_hook(sd->tmpl->name, HookId::lib_array)) {
        u32 off;
        const Field* f = find_field(x->ty, hook(HookId::array_elems), &off);
        Expr* el = index(member(x, off, f->ty), int_lit(idx, long_type), loc);
        return rv ? as_xvalue(el) : el;
    }
    if (idx < 0 || idx >= i64(sd->fields.size())) fatal(loc, "__builtin_ftl_field index out of range");
    const Field& f = sd->fields[idx];
    Expr* m = member(x, f);
    if (f.ty->kind == TypeKind::Ref && f.ty->rref) {
        Type* pt = (f.ty->pcv | f.ty->base->cv) & Type::cv_const ? pointee_const_ptr(f.ty->base) : ptr(f.ty->base);
        Expr* d = un(ExprKind::Deref, Types::pointee(f.ty), un(ExprKind::Cast, pt, m));
        return x->xvalue || !lvalue_like(x) ? as_xvalue(d) : d;
    }
    if (f.ty->kind == TypeKind::Ref) return un(ExprKind::Deref, Types::pointee(f.ty), m);
    if (rv) return as_xvalue(m);
    if (!x->xvalue && m->is_lvalue()) return un(ExprKind::Deref, m->ty, addr_of(m));
    return m;
}

Expr* Parser::reflect_builtin(StringView name, SrcLoc loc) {
    next();
    i64 idx = -1;
    if (accept(Tok::Lt)) {
        idx = template_int_arg();
        close_angle();
    }
    bool evaluated = name == "__builtin_ftl_field" || name == "__builtin_ftl_base" || name == "__builtin_ftl_enum_name";
    auto args = evaluated ? parse_args() : unevaluated_args();
    Expr* x = arg_at(args, 0);
    bool count = name == "__builtin_ftl_fields" || name == "__builtin_ftl_bases";
    if (in_pattern_ && is_dependent(x->ty))
        return count || evaluated ? dependent_value_ref(loc) : str_literal("", loc);
    Type* t = Types::unqual(x->ty->kind == TypeKind::Ref ? Types::pointee(x->ty) : x->ty);
    if (name == "__builtin_ftl_enum_name") {
        x = rvalue(x);
        Type* cp = pointee_const_ptr(char_type);
        Expr* r = cast(int_lit(0, long_type, loc), cp);
        auto* sc = enum_scope(t);
        if (!sc) return comma(cast(x, void_type), r);
        Var* v = new_temp(long_type, loc);
        for (usize i = sc->size(); i-- > 0;)
            r = select(cp, bin(ExprKind::Eq, int_type, var_ref(v, loc), int_lit((*sc)[i].second, long_type, loc)),
                       cast(str_literal(String(interner().name((*sc)[i].first)), loc), cp), r, loc);
        return comma(assign(var_ref(v, loc), cast(x, long_type)), r);
    }
    StructDef* sd = t->is_class() ? t->sd : nullptr;
    if (sd) complete_lazy(t);
    if (name == "__builtin_ftl_type_name") {
        String n = Types::display(t);
        if (usize lt = n.find('<'); lt != String::npos) n.resize(lt);
        return str_literal(n.substr(n.rfind(':') + 1), loc);
    }
    if (name == "__builtin_ftl_bases") return int_lit(sd ? i64(sd->bases.size()) : -1, int_type, loc);
    if (name == "__builtin_ftl_base") {
        if (!sd || idx < 0 || idx >= i64(sd->bases.size())) fatal(loc, "__builtin_ftl_base index out of range");
        return deref(upcast(addr_of(x), sd->bases[idx].ty, true), loc);
    }
    if (name == "__builtin_ftl_field" && sd && sd->tmpl && sd->tmpl->runtime) return lib_elem(x, idx, loc);
    Vec<const Field*> fs;
    for (usize i = 0; sd && i < sd->fields.size(); ++i)
        if (!sd->fields[i].in_union && sd->fields[i].name) fs.push_back(&sd->fields[i]);
    if (name == "__builtin_ftl_fields") {
        if (sd && w_ufield_) uf_all_read_.push_back(sd);
        return int_lit(sd ? i64(fs.size()) : -1, int_type, loc);
    }
    if (idx < 0 || idx >= i64(fs.size())) fatal(loc, "{} index out of range", String(name));
    const Field& f = *fs[idx];
    if (name == "__builtin_ftl_field_name") return str_literal(String(interner().name(f.name)), loc);
    Expr* m = member(x, f);
    return f.ty->kind == TypeKind::Ref ? un(ExprKind::Deref, Types::pointee(f.ty), m) : m;
}

Expr* Parser::swap_expand(Vec<Expr*>& a, bool own_only, bool std_named, SrcLoc loc) {
    u32 sym = interner().intern("swap");
    Expr* x = arg_at(a, 0);
    Expr* y = arg_at(a, 1);
    Type* ty = x->ty;
    bool std_const = std_named && obj_const(x) && ty->is_class() && ty->sd && ty->sd->tmpl && ty->sd->tmpl->runtime;
    if (std_named && cxx() && ty->is_class() && a.size() == 2 && sym < table_.size() && !in_runtime())
        for (const Entry& u : table_[sym]) {
            if (u.rt || !u.in_std || u.depth || u.kind != EntryKind::Template) continue;
            for (TemplateDef* td = static_cast<TemplateDef*>(u.p); td; td = td->next) {
                Vec<TArg> bound;
                Func* fi = nullptr;
                if (td->is_class || !softly([&] { return !ruled_out(td, a) && deduce(td, a, bound) && (fi = instantiate_func(td, bound)); }))
                    continue;
                Type* pat = td->pattern;
                bool ok = pat && pat->kind == TypeKind::Func && pat->params.size() == 2 && fi->ty->params.size() == fi->hidden + 2u;
                for (usize i = 0; ok && i < 2; ++i) {
                    Type *pp = pat->params[i], *pt = fi->ty->params[fi->hidden + i];
                    ok = pp->kind == TypeKind::Ref && !pp->rref && pp->base->kind != TypeKind::TParam && pt->kind == TypeKind::Ref
                        && same_type(Types::unqual(pt->base), Types::unqual(a[i]->ty)) && a[i]->is_lvalue() && !a[i]->xvalue
                        && ((pt->base->cv & Type::cv_const) || !obj_const(a[i]));
                }
                if (ok) return call_func(fi, std::move(a), loc);
            }
        }
    if (cxx() && (!std_named || std_const) && ty->is_class() && a.size() == 2) {
        Vec<Func*> cands;
        adl_cands(sym, a, nullptr, nullptr, cands);
        auto specialized = [&](Func* f) {
            TemplateDef* td = f->inst_of;
            Type* pat = td ? td->pattern : nullptr;
            if (!pat || pat->kind != TypeKind::Func || pat->params.size() < 2) return false;
            bool constrained = !td->runtime && (td->head_req_pos || td->trailing_req_pos);
            for (const TParamDef& p : td->params) constrained |= p.constraint_pos != 0;
            auto lv = [](Expr* e) { return e->is_lvalue() && !e->xvalue; };
            if (!constrained && !unevaluated() && soft_depth == 0 && !obj_const(x) && lv(x) && lv(y)) return false;
            for (usize i = pat->params.size() - 2; i < pat->params.size(); ++i) {
                Type* pt = pat->params[i];
                if (pt->kind != TypeKind::Ref || !pt->base || (pt->base->kind == TypeKind::TParam && !constrained)) return false;
            }
            return true;
        };
        for (Func* f : cands) {
            if ((f->runtime && !((own_only || unevaluated() || obj_const(x)) && f->hidden_in)) || (std_const && !f->runtime) || (f->inst_of != nullptr && !specialized(f))
                || f->ty->params.size() != f->hidden + 2u
                || deleted_specs_.contains(f))
                continue;
            bool same = true;
            for (usize i = 0; i < 2; ++i) {
                Type* pt = f->ty->params[f->hidden + i];
                same &= ((pt->kind != TypeKind::Ref || pt->copy_in) && same_type(Types::unqual(unref(pt)), Types::unqual(a[i]->ty)))
                    || (pt->kind == TypeKind::Ref
                    && (same_type(Types::unqual(pt->base), Types::unqual(a[i]->ty))
                        || (own_only && pt->base->is_class() && a[i]->ty->is_class() && is_base_of(pt->base, a[i]->ty, nullptr)))
                    && (!pt->rref || !a[i]->is_lvalue() || a[i]->xvalue)
                    && (pt->rref || (pointee(pt)->cv & Type::cv_const) || (a[i]->is_lvalue() && !a[i]->xvalue))
                    && ((pointee(pt)->cv & Type::cv_const) || !((a[i]->ty->cv & Type::cv_const) || obj_const(a[i]))));
            }
            if (same) return call_func(f, std::move(a), loc);
        }
        if (auto it = deleted_fns_.find(sym); it != deleted_fns_.end()) {
            Type* ot = ty;
            while (ot->sd && ot->sd->outer) ot = ot->sd->outer;
            u32 cns = ot->sd ? ns_effective(ot->sd->ns) : 0;
            for (Func* d : it->second) {
                if (d->cls || ns_effective(d->ns) != cns || d->ty->params.size() != 2) continue;
                bool same = true;
                for (usize i = 0; i < 2; ++i) {
                    Type* pt = d->ty->params[i];
                    same &= pt->kind == TypeKind::Ref && same_type(pt->base, a[i]->ty);
                }
                if (same) {
                    diag_kind(DiagKind::DeletedFunction);
                    fatal(loc, "call to deleted function 'swap'");
                }
            }
        }
    }
    if (own_only) fatal(loc, "no swap function of the arguments' namespaces takes these types");
    if (Type* et = unref(ty)->elem(); cxx() && a.size() == 2) {
        bool user = et->is_struct() && et->sd && et->sd->user_class;
        bool refs = et->is_struct() && et->sd && lib_tuple_like(et) && !et->sd->fields.empty()
                 && std::ranges::all_of(et->sd->fields, [](const Field& fl) { return fl.ty->kind == TypeKind::Ref; });
        if ((!refs && ((et->cv & Type::cv_const) || obj_const(x) || (unref(y->ty)->elem()->cv & Type::cv_const)
                       || obj_const(y)))
            || ((!ty->is_class() || user) && (x->xvalue || y->xvalue))
            || (ty->kind == TypeKind::Array && !same_type(ty, unref(y->ty)))
            || (!is_dependent(et) && !is_dependent(unref(y->ty))
                && !same_type(Types::unqual(unref(ty)), Types::unqual(unref(y->ty))))
            || (user && !(ty->kind == TypeKind::Array && own_swap(et))
                && (!trait_value("is_move_constructible", {et}) || !trait_value("is_move_assignable", {et}))))
            fatal(loc, "no matching function for call to 'swap'");
    }
    if (cxx() && ty->is_class() && ty->sd && ty->sd->tmpl && ty->sd->tmpl->runtime && a.size() == 2
        && same_type(ty, a[1]->ty)) {
        if (is_vector_template(ty->sd->tmpl) || is_hook(ty->sd->tmpl->name, HookId::lib_astring)) {
            Vec<Expr*> other{y};
            return method_call(x, sym, other, loc);
        }
        bool member = false;
        if (!sym_member_swap_) sym_member_swap_ = interner().intern("__ftl_member_swap");
        for (const auto& [nsym, nty] : ty->sd->nested) member |= nsym == sym_member_swap_ && nty == void_type;
        auto holds_own_swap = [&](auto& self, Type* t, int depth) -> bool {
            if (own_swap(t)) return true;
            if (depth > 8 || !t->is_struct() || !t->sd->tmpl || !t->sd->tmpl->runtime) return false;
            for (const Field& f : t->sd->fields)
                if (self(self, f.ty->elem(), depth + 1)) return true;
            for (const BaseSpec& b : t->sd->bases)
                if (self(self, b.ty, depth + 1)) return true;
            return false;
        };
        for (const Field& f : ty->sd->fields) member |= f.ty->kind == TypeKind::Ref;
        if (!member && lib_relocatable(ty) && (user_copy_deep(ty) || holds_own_swap(holds_own_swap, ty, 0))) {
            Var* px = new_temp(ptr(ty), loc);
            Var* py = new_temp(ptr(ty), loc);
            Expr* seq = comma(assign(var_ref(px, loc), addr_of(x)), assign(var_ref(py, loc), addr_of(y)));
            for (const Field& f : ty->sd->fields) {
                bool bits = trivial_copy_type(f.ty) && !own_swap(f.ty);
                if (bits && f.ty->is_class() && empty_class(f.ty)) continue;
                Expr* fx = this->member(deref(var_ref(px, loc), loc), f);
                Expr* fy = this->member(deref(var_ref(py, loc), loc), f);
                Vec<Expr*> two{fx, fy};
                seq = comma(seq, bits ? swap_bits(fx, fy, f.ty, loc) : swap_expand(two, false, true, loc));
            }
            return cast(seq, void_type);
        }
        member |= holds_own_swap(holds_own_swap, ty, 0);
        member |= unevaluated() && !methods_named(ty->sd, sym).empty();
        if (member) {
            Vec<Expr*> other{y};
            return method_call(x, sym, other, loc);
        }
    }
    if (cxx() && ty->kind == TypeKind::Array && a.size() == 2 && same_type(ty, y->ty)) {
        Type* et = ty->elem();
        if (et->is_struct() && (!trivial_copy_type(et) || own_swap(et) || special_templates(et) || unevaluated()
                               || holds_virtual_base(et)))
            return lib_call("__ftl_swap_arr", std::move(a), loc);
    }
    Var* px = new_temp(ptr(ty), loc);
    Var* py = new_temp(ptr(ty), loc);
    Var* t = new_temp(ty, loc);
    Expr* seq = comma(assign(var_ref(px, loc), addr_of(x)), assign(var_ref(py, loc), addr_of(y)));
    if (cxx() && ty->is_struct()
        && (((!trivial_copy_type(ty) || special_templates(ty)) && user_copy_deep(ty))
            || (ty->sd->user_class && full_dtor(ty) && ty->sd->dtor_observable) || holds_virtual_base(ty)
            || (unevaluated() && ty->sd->user_class && !(nothrow_special(ty, 2) && nothrow_assign(ty, true))))) {
        auto xv = [&](Expr* e) {
            e->xvalue = true;
            return e;
        };
        Vec<Expr*> one{xv(deref(var_ref(px, loc), loc))};
        Expr* c = construct(ty, var_ref(t, loc), one, loc);
        temp_dtor(t);
        seq = comma(seq, c);
        seq = comma(seq, assign(deref(var_ref(px, loc), loc), xv(deref(var_ref(py, loc), loc))));
        seq = comma(seq, assign(deref(var_ref(py, loc), loc), xv(var_ref(t, loc))));
        return cast(seq, void_type);
    }
    auto mv = [&](Expr* d, Expr* s2) {
        return ty->is_scalar() ? assign(d, s2) : bin(ExprKind::Assign, ty, d, s2);
    };
    seq = comma(seq, mv(var_ref(t, loc), deref(var_ref(px, loc), loc)));
    seq = comma(seq, mv(deref(var_ref(px, loc), loc), deref(var_ref(py, loc), loc)));
    return cast(comma(seq, mv(deref(var_ref(py, loc), loc), var_ref(t, loc))), void_type);
}

Expr* Parser::std_move_call(bool fwd, bool adl, SrcLoc loc) {
    usize move_at = pos_, n_temps = temps_.size();
    u32 sym = peek().sym;
    next();
    bool lvalue_fwd = false;
    Type* fwd_to = nullptr;
    u8 fwd_cv = 0;
    if (is(Tok::Lt)) {
        next();
        Type* ft = type_name();
        lvalue_fwd = fwd && ft->kind == TypeKind::Ref && !ft->rref;
        fwd_cv = (ft->kind == TypeKind::Ref ? ft->pcv | ft->base->cv : ft->cv) & Type::cv_const;
        fwd_to = unref(ft);
        close_angle();
    }
    if (!is(Tok::LParen) || (fwd && !fwd_to)) {
        return rewound(move_at);
    }
    auto a = parse_args();
    if (a.size() != 1
        || (adl && !fwd && !in_runtime() && (adl_adds_own(sym, a) || (!fwd_to && own_beats_hook(sym, a, true)))))
        return back_out(move_at, n_temps);
    if (view_on_) [[unlikely]]
        note_call(nullptr, fwd ? "std::forward" : "std::move", nullptr, a, loc);
    return finish_move(a[0], {fwd, lvalue_fwd, fwd_cv, fwd_to, move_at}, loc);
}

Expr* Parser::finish_move(Expr* x, const MoveSyntax& syntax, SrcLoc loc) {
    auto [fwd, lvalue_fwd, fwd_cv, fwd_to, move_at] = syntax;
    usize n_moves = move_cands_.size();
    if (wall_ && !fwd && warn_on(Warn::UseAfterMove)) note_move(x);
    if (w_pmove_ && !fwd && !fwd_to) check_pointless_move(move_at);
    bool bf_rv = false;
    if (comma_last(x)->bit_width) ref_qual_viable({}, x, &bf_rv);
    if (comma_last(x)->bit_width && bf_rv) {
        Var* t = new_temp(x->ty, loc);
        x = comma(assign(var_ref(t, loc), x), var_ref(t, loc));
    } else if (comma_last(x)->bit_width && !(fwd ? fwd_cv : obj_const(x)) && !sfinae_fails()) {
        fatal(loc, "cannot bind bit-field to a non-const reference");
    }
    if (fwd_to && fwd_to->is_struct() && x->ty->is_struct() && x->ty->sd != fwd_to->sd
        && is_base_of(fwd_to, x->ty, nullptr))
        x = deref(upcast(addr_of(materialize(x)), fwd_to, true), loc);
    else if (fwd_to && x->ty->is_class() && !same_type(Types::unqual(x->ty), Types::unqual(fwd_to))
             && !is_dependent(fwd_to) && !is_dependent(x->ty) && !(fwd_to->is_class() && is_base_of(fwd_to, x->ty, nullptr)))
        x = deref(bind_reference(ref(fwd_cv ? Types::qual(fwd_to, fwd_cv) : fwd_to), x), loc);
    if (x->kind == ExprKind::FuncRef && !x->fn->next_overload && !template_refs_.contains(x->fn)
        && !overload_refs_.contains(x) && !mixed_refs_.contains(x)) {
        Expr* p = decay(x);
        return un(ExprKind::Deref, p->ty->base, p);
    }
    if (lvalue_fwd) {
        if (((unevaluated() && (x->kind == ExprKind::Var || x->kind == ExprKind::Member))
             || (fwd_cv && x->is_lvalue() && !obj_const(x) && !comma_last(x)->bit_width))
            && x->ty->kind != TypeKind::Func && fwd_to->kind != TypeKind::Func)
            return un(ExprKind::Deref, Types::qual(x->ty, fwd_cv), addr_of(x));
        return x;
    }
    if (x->ty->kind == TypeKind::Func) return x;
    Expr* r = x->ty->is_class() && !x->xvalue && is_rvalue(x) ? nullptr : temp_root(x, temps_.size());
    if (!r || (r != x && r->kind == ExprKind::Var && r->var->is_temp)) {
        Var* p = new_temp(ptr(obj_const(x) ? Types::qual(x->ty, Type::cv_const) : x->ty), loc);
        x = deref(comma(assign(var_ref(p, loc), addr_of(materialize(x))), var_ref(p, loc)), loc);
    }
    if (fwd_cv && unevaluated() && !(x->ty->cv & Type::cv_const) && !is_rvalue(x))
        x = un(ExprKind::Deref, Types::qual(x->ty, fwd_cv), addr_of(x));
    x = as_xvalue(x);
    if (move_cands_.size() > n_moves) move_cands_.back().expr = x;
    return x;
}

bool Parser::builtin_call_name(StringView name) {
    static constexpr StringView exact[] = {
        "ATOMIC_VAR_INIT", "CMPLX", "CMPLXF", "CMPLXF128", "CMPLXL", "_Generic", "__ftl_assert_off", "__ftl_own_swap", "abs", "alloca", "assert",
        "cimag", "cimagf", "cimagl", "conj", "conjf", "conjl", "creal", "crealf", "creall", "fabs", "fmax", "fmin", "format", "format_to", "format_to_n", "formatted_size", "kill_dependency", "labs",
        "llabs", "offsetof", "print", "printf", "println", "scanf", "sqrt", "stable_sort", "unreachable", "va_arg",
        "va_copy", "va_end", "va_start"
    };
    for (StringView p : {"__builtin_", "__atomic_", "__sync_", "__is_", "__has_", "atomic_", "ckd_", "stdc_"})
        if (name.starts_with(p)) return true;
    return std::binary_search(std::begin(exact), std::end(exact), name);
}

Expr* Parser::builtin_call(StringView name, SrcLoc loc) {
    auto user_defined = [&](u32 sym) {
        const Entry* e = lookup(sym);
        if (e && e->kind == EntryKind::Template) return !in_runtime() || static_cast<TemplateDef*>(e->p)->runtime;
        if (!e || e->kind != EntryKind::Func || in_runtime()) return false;
        const Func* f = static_cast<Func*>(e->p);
        if (f->extern_c && !f->body && !f->next_overload) return false;
        return !f->runtime;
    };
    u32 sym = peek().sym;
    auto lib_format = [&]() {
        if (name != "format" && name != "print" && name != "println" && name != "format_to"
            && name != "format_to_n" && name != "formatted_size")
            return false;
        const Entry* e = lookup(sym);
        return e && e->kind == EntryKind::Template && static_cast<TemplateDef*>(e->p)->runtime;
    };
    if (!builtin_std_ && user_defined(sym) && !lib_format()) return nullptr;
    bool std_call = exchange(builtin_std_, false);
    if (!cxx() && fold_wide() && peek(1).kind == Tok::LParen)
        if (Expr* e = complex_builtin(name, loc)) return e;
    auto nullary = [&](StringView n) {
        if (name != n || peek(1).kind != Tok::LParen || peek(2).kind != Tok::RParen) return false;
        next(), next(), next();
        return true;
    };
    if (peek(1).kind == Tok::LParen && (name.starts_with("__builtin_") || name == "alloca"))
        if (Expr* e = gcc_builtin(name, loc)) return e;
    if (name == "__builtin_syscall") {
        auto a = call_args();
        Expr* e = mk(ExprKind::Syscall, long_type, loc);
        for (Expr* x : a) e->args().push_back(cast(x, long_type));
        return e;
    }
    if ((name == "__builtin_ftl_exc_ref" || name == "__builtin_ftl_exc_unref") && cxx()) {
        auto a = call_args();
        init_exceptions();
        Expr* x = rvalue(arg_at(a, 0));
        if (name == "__builtin_ftl_exc_unref") return exc_unref(x, rvalue(arg_at(a, 1)), loc);
        return exc_pin(x, loc);
    }
    if (name == "__builtin_ftl_asm") {
        auto a = call_args();
        Expr* e = mk(ExprKind::Syscall, long_type, loc);
        e->ival = const_int(arg_at(a, 0));
        for (usize k = 1; k < a.size(); ++k) e->args().push_back(cast(rvalue(a[k]), long_type));
        return e;
    }
    if (name == "__builtin_ftl_fma") {
        auto a = call_args();
        if (!target_ops().fma)
            if (Func* soft = runtime_func("__ftl_fma_soft")) {
                for (Expr*& x : a) x = cast(x, double_type);
                return call(soft, std::move(a), loc);
            }
        Expr* e = mk(ExprKind::Fma, double_type, loc);
        for (Expr* x : a) e->args().push_back(cast(x, double_type));
        if (e->args().size() != 3) fatal(loc, "__builtin_ftl_fma expects 3 arguments");
        return e;
    }
    if (name == "__builtin_ftl_round") {
        auto a = call_args();
        if (a.size() != 2 || a[1]->kind != ExprKind::Int) fatal(loc, "__builtin_ftl_round expects (x, constant mode)");
        Expr* e = un(ExprKind::FRound, double_type, cast(rvalue(a[0]), double_type));
        e->ival = a[1]->ival;
        return e;
    }
    if (nullary("__builtin_ftl_x87_ld_used")) {
        ld_used_seen_ = x87_long_double;
        return int_lit(x87_long_double ? 1 : 0, int_type, loc);
    }
    if (name == "__builtin_ftl_written" && peek(1).kind == Tok::LParen) {
        next(), next();
        Expr* v = assignment();
        expect(Tok::RParen);
        if (v->kind != ExprKind::Var || !v->var->global) fatal(loc, "__builtin_ftl_written expects a global variable");
        wr_seen_ = v->var;
        return int_lit(1, int_type, loc);
    }
    if (nullary("__builtin_ftl_threads_used")) {
        thr_used_seen_ = true;
        return int_lit(1, int_type, loc);
    }
    if (nullary("__builtin_ftl_exceptions")) return int_lit(exc_active_ ? 1 : 0, int_type, loc);
    if (nullary("__builtin_ftl_exc_park")) {
        if (!exc_active_) return int_lit(0, int_type, loc);
        Expr* p = assign(var_ref(exc_parked_, loc), bin(ExprKind::Add, int_type, var_ref(exc_parked_, loc), var_ref(exc_active_, loc)));
        Expr* none = bin(ExprKind::Eq, int_type, cast(var_ref(exc_hobj_, loc), long_type), int_lit(0, long_type, loc));
        Expr* h = when(bin(ExprKind::LogOr, int_type,
                           bin(ExprKind::Ne, int_type, var_ref(exc_active_, loc), int_lit(0, int_type, loc)), none),
                       comma(assign(var_ref(exc_hobj_, loc), var_ref(exc_obj_, loc)),
                             assign(var_ref(exc_htype_, loc), var_ref(exc_type_, loc))), loc);
        return comma(comma(h, p), assign(var_ref(exc_active_, loc), int_lit(0, int_type, loc)));
    }
    if (nullary("__builtin_ftl_x87_ld")) return int_lit(x87_long_double ? 1 : 0, int_type, loc);
    if (nullary("__builtin_ftl_isa")) return int_lit(i64(target_isa_bits), long_type, loc);
    if (name == "va_start" || name == "__builtin_va_start") {
        next();
        expect(Tok::LParen);
        Expr* ap = assignment();
        if (is(Tok::Comma) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::RParen) {
            next();
            assignment();
        }
        for (int depth = 0; !(depth == 0 && is(Tok::RParen)) && !is(Tok::Eof); next())
            depth += is(Tok::LParen) || is(Tok::LBrack) || is(Tok::LBrace) ? 1
                : is(Tok::RParen) || is(Tok::RBrack) || is(Tok::RBrace)    ? -1
                                                                           : 0;
        expect(Tok::RParen);
        if (!fn_ || !fn_->va) fatal(loc, "va_start used outside a variadic function");
        return cast(assign(ap, var_ref(fn_->va, loc)), void_type);
    }
    if (name == "va_copy" || name == "__builtin_va_copy") {
        auto a = call_args();
        return cast(assign(arg_at(a, 0), arg_at(a, 1)), void_type);
    }
    if (name == "va_end" || name == "__builtin_va_end") {
        auto a = call_args();
        return cast(arg_at(a, 0), void_type);
    }
    if (name == "va_arg" || name == "__builtin_va_arg") {
        next();
        expect(Tok::LParen);
        Expr* ap = assignment();
        expect(Tok::Comma);
        Type* t = type_name();
        expect(Tok::RParen);
        if (t->kind == TypeKind::Void) fatal(loc, "second argument to 'va_arg' is of incomplete type 'void'");
        bool two = (is_sf(t) && t->size == 16) || is_i128(t);
        i64 step = two ? 16 : 8;
        if (!cxx() && t->is_struct() && t->size > 8) step = (t->size + 7) / 8 * 8;
        Expr* bumped = compound_assign(ExprKind::Add, ap, int_lit(step, long_type), loc);
        Expr* p = binary(ExprKind::Sub, bumped, int_lit(step, long_type), loc);
        if (t->is_float() && t->size == 4) return cast(pun(deref(cast(p, ptr(double_type)), loc)), t);
        if (two) {
            Var* tmp = new_temp(t, loc);
            Var* pw = new_temp(ptr(long_type), loc);
            Expr* seq = assign(var_ref(pw, loc), cast(p, ptr(long_type)));
            Expr* dst = cast(addr_of(var_ref(tmp, loc)), ptr(long_type));
            for (int h = 0; h < 2; ++h)
                seq = comma(seq, assign(index(dst, int_lit(h, long_type), loc),
                                        index(var_ref(pw, loc), int_lit(h, long_type), loc)));
            return comma(seq, var_ref(tmp, loc));
        }
        if (cxx() && t->is_class() && !(t->is_struct() && t->size <= 8))
            return deref(deref(cast(p, ptr(ptr(t))), loc), loc);
        return pun(deref(cast(p, ptr(t)), loc));
    }
    if (name == "__builtin_bit_cast" && peek(1).kind == Tok::LParen) {
        next();
        expect(Tok::LParen);
        Type* t = type_name();
        expect(Tok::Comma);
        Expr* x = assignment();
        expect(Tok::RParen);
        if (!is_dependent(t) && !is_dependent(x->ty) && t->size != x->ty->size)
            fatal(loc, "__builtin_bit_cast: source type '%s' (%u bytes) and destination type '%s' (%u bytes) differ "
                       "in size",
                  Types::display(x->ty).c_str(), x->ty->size, Types::display(t).c_str(), t->size);
        if (x->ty->kind == TypeKind::Array) return pun(deref(cast(addr_of(x), ptr(t)), loc));
        x = rvalue(x);
        Var* tmp = new_temp(x->ty, loc);
        return comma(assign(var_ref(tmp, loc), x), pun(deref(cast(addr_of(var_ref(tmp, loc)), ptr(t)), loc)));
    }
    if (in_pattern_ && peek(1).kind == Tok::LParen && name.starts_with("__builtin_ftl_")
        && (name.ends_with("value") || name.ends_with("_obj"))) {
        next();
        skip_parens();
        return int_lit(0, bool_type, loc);
    }
    if ((name == "__builtin_ftl_lvalue" || name == "__builtin_ftl_xvalue") && peek(1).kind == Tok::LParen) {
        next();
        Override as_decltype(decltype_depth_, decltype_depth_ + 1);
        auto a = unevaluated_args();
        Expr* e = arg_at(a, 0);
        bool xv = false;
        for (const Expr* x = e; x; x = x->kind == ExprKind::Comma ? x->b : x->kind == ExprKind::Member ? x->a : nullptr)
            xv |= x->xvalue;
        if (e->ty->kind == TypeKind::Func) xv = false;
        while (e->kind == ExprKind::Member || e->kind == ExprKind::Comma) e = e->kind == ExprKind::Comma ? e->b : e->a;
        bool lv = e->kind == ExprKind::Deref || (e->kind == ExprKind::Var && !e->var->is_temp && !e->var->prvalue);
        return int_lit(lv && (xv == (name == "__builtin_ftl_xvalue")), bool_type, loc);
    }
    if ((name == "__builtin_ftl_const_obj" || name == "__builtin_ftl_vol_obj") && peek(1).kind == Tok::LParen) {
        next();
        Override as_decltype(decltype_depth_, decltype_depth_ + 1);
        auto a = unevaluated_args();
        return int_lit(name == "__builtin_ftl_vol_obj" ? obj_vol(arg_at(a, 0)) : obj_const(arg_at(a, 0)), bool_type, loc);
    }
    if (name.size() == 18 && name[14] == 'g' && name == "__builtin_ftl_gvop" && peek(1).kind == Tok::LParen) {
        auto a = call_args();
        return vec_gvop(a, loc);
    }
    if ((name == "__builtin_shuffle" || name == "__builtin_shufflevector") && peek(1).kind == Tok::LParen) {
        auto a = call_args();
        return vec_shuffle(name == "__builtin_shufflevector", a, loc);
    }
    if (name == "__builtin_convertvector" && peek(1).kind == Tok::LParen) {
        next(), next();
        Expr* v = assignment();
        expect(Tok::Comma);
        Type* to = type_name();
        expect(Tok::RParen);
        return vec_convert(v, to, loc);
    }
    if (nullary("__builtin_ftl_optimizing")) return int_lit(lex_options.optimize ? 1 : 0, bool_type, loc);
    if (nullary("__builtin_ftl_cxx26")) return int_lit(lex_options.cxx26 ? 1 : 0, bool_type, loc);
    if (nullary("__builtin_ftl_stack_protector")) return int_lit(stack_protector, int_type, loc);
    if (nullary("__builtin_ftl_hardened")) {
        hard_off_seen_ = !lex_options.hardened;
        return int_lit(lex_options.hardened ? 1 : 0, bool_type, loc);
    }
    if (nullary("__builtin_ftl_vector_bytes")) return int_lit(target_vector_bytes, int_type, loc);
    if (name.size() >= 14 && name[10] <= 'Z' && name.starts_with("__builtin_") && peek(1).kind == Tok::LParen
        && peek(2).kind == Tok::RParen) {
        int which = name == "__builtin_LINE" ? 0
            : name == "__builtin_COLUMN"     ? 1
            : name == "__builtin_FILE"       ? 2
            : name == "__builtin_FUNCTION"   ? 3
            : name == "__builtin_PRETTY_FUNCTION" ? 4
                                             : -1;
        if (which >= 0) {
            next(), next(), next();
            site_used_ = true;
            SrcLoc at = use_site(loc);
            if (which == 1) return int_lit(at.col, int_type, loc);
            if (which == 3) return str_literal(func_name(), loc);
            if (which == 4) return str_literal(pretty_name(fn_), loc);
            String shown;
            u32 line = presumed_line_file(at, &shown);
            return which == 0 ? int_lit(line, int_type, loc) : str_literal(shown, loc);
        }
    }
    if (cxx() && name == "__builtin_source_location" && peek(1).kind == Tok::LParen && peek(2).kind == Tok::RParen)
        return source_location_builtin(loc);
    if (name == "offsetof" || name == "__builtin_offsetof") {
        next();
        expect(Tok::LParen);
        Type* t = type_name();
        expect(Tok::Comma);
        u64 off = 0;
        Expr* scaled = nullptr;
        for (;;) {
            if (accept(Tok::LBrack)) {
                if (t->kind != TypeKind::Array) fatal(loc, "offsetof: subscript of a non-array");
                t = t->base;
                Expr* index = conditional();
                if (i64 v; cxx() || constant_int(index, &v)) {
                    off += u64(const_int(index)) * t->size;
                } else {
                    index = binary(ExprKind::Mul, cast(index, ulong_type), int_lit(i64(t->size), ulong_type, loc), loc);
                    scaled = scaled ? binary(ExprKind::Add, scaled, index, loc) : index;
                }
                expect(Tok::RBrack);
            } else {
                u32 fo;
                if (t->kind != TypeKind::Struct || !t->sd) fatal(loc, "offsetof: its type is not a complete class type");
                const Field* f = find_field(t, expect(Tok::Ident).sym, &fo);
                if (!f) fatal(loc, "offsetof: no such member");
                if (f->bit_width) fatal(loc, "offsetof: the member is a bit-field");
                off += fo;
                t = f->ty;
            }
            if (!accept(Tok::Dot) && !is(Tok::LBrack)) break;
        }
        expect(Tok::RParen);
        Expr* fixed = int_lit(i64(off), ulong_type, loc);
        return scaled ? binary(ExprKind::Add, scaled, fixed, loc) : fixed;
    }
    if (cxx() && name == "println" && peek(1).kind == Tok::LParen && peek(2).kind == Tok::RParen) {
        next();
        next();
        next();
        return rt_call(HookId::rt_put_char, {int_lit('\n', int_type)}, loc);
    }
    if (cxx() && (name == "print" || name == "println") && peek(2).kind == Tok::Ident && peek(3).kind == Tok::Comma
        && peek(4).kind == Tok::StrLit) {
        auto a = call_args();
        Expr* fp = a[0];
        Vec<Expr*> rest(a.begin() + 1, a.end());
        if (arg_at(rest, 0)->kind != ExprKind::Str) return lib_call(name, std::move(a), loc);
        Expr* str = format_call("format", rest, loc);
        bool os = fp->ty->is_class();
        return lib_call(os ? HookId::lib_print_os : HookId::lib_print_to, {fp, str, int_lit(name == "println", int_type)}, loc);
    }
    auto drop_locale = [&](Vec<Expr*>& r) -> Expr* {
        if (r.size() < 2 || !class_named(unref(r[0]->ty), "locale")) return nullptr;
        Expr* l = r[0];
        r.erase(r.begin());
        return is_pure(l) ? nullptr : l;
    };
    if (cxx() && name == "format_to" && peek(1).kind == Tok::LParen
        && hook_entry(HookId::rt_fmt_put)) {
        auto a = call_args();
        if (a.size() < 2) fatal(loc, "format_to: expected an output iterator and a format");
        Vec<Expr*> rest(a.begin() + 1, a.end());
        Expr* loc_arg = drop_locale(rest);
        check_wide_format(name, rest, loc);
        Expr* str = rest[0]->kind == ExprKind::Str ? format_call("format", rest, loc)
                                                   : lib_call(HookId::lib_format_rt, rest, loc);
        return comma(loc_arg, lib_call(HookId::rt_fmt_put, {a[0], str}, loc));
    }
    auto sink_format = [&](Vec<Expr*>& f, Expr* buf, Expr* n) -> Expr* {
        Var* save = new_temp(array(long_type, 9), loc);
        Expr* open = rt_call("__ftl_sink_open_n", {decay(var_ref(save, loc)), buf, n}, loc);
        return format_call("sink", f, loc, open, rt_call("__ftl_sink_end", {decay(var_ref(save, loc))}, loc));
    };
    if (cxx() && name == "format_to_n" && peek(1).kind == Tok::LParen
        && hook_entry(HookId::rt_fmt_put_n)) {
        auto a = call_args();
        if (a.size() < 3) fatal(loc, "format_to_n: expected an output iterator, a size and a format");
        Vec<Expr*> rest(a.begin() + 2, a.end());
        Expr* loc_arg = drop_locale(rest);
        check_wide_format(name, rest, loc);
        Expr* out = rvalue(a[0]);
        Type* ot = out->ty;
        if (rest[0]->kind == ExprKind::Str && ot->is_ptr() && ot->base->kind == TypeKind::Char && !ot->base->alt
            && !(ot->pcv & Type::cv_const)) {
            Var* o = new_temp(ot, loc);
            Var* n = new_temp(long_type, loc);
            Expr* init = comma(assign(var_ref(o, loc), out), assign(var_ref(n, loc), cast(rvalue(a[1]), long_type)));
            Vec<Expr*> f = rest;
            if (Expr* size = sink_format(f, var_ref(o, loc), var_ref(n, loc)))
                return comma(comma(loc_arg, init),
                             lib_call("__ftl_fmt_n_result", {var_ref(o, loc), var_ref(n, loc), size}, loc));
        }
        Expr* str = rest[0]->kind == ExprKind::Str ? format_call("format", rest, loc)
                                                   : lib_call(HookId::lib_format_rt, rest, loc);
        return comma(loc_arg, lib_call(HookId::rt_fmt_put_n, {a[0], cast(a[1], long_type), str}, loc));
    }
    if (cxx() && (name == "format" || name == "formatted_size") && peek(1).kind == Tok::LParen
        && peek(2).kind == Tok::StrLit && (peek(2).suffix & SufWide)) {
        auto a = call_args();
        check_wide_format(name, a, loc);
        return lib_call(name, std::move(a), loc);
    }
    if (cxx() && name == "formatted_size" && peek(1).kind == Tok::LParen && peek(2).kind == Tok::StrLit
        && !(peek(2).suffix & SufWide)) {
        auto a = call_args();
        if (arg_at(a, 0)->kind != ExprKind::Str) return lib_call(name, std::move(a), loc);
        Vec<Expr*> f = a;
        if (Expr* size = sink_format(f, cast(int_lit(0, long_type, loc), ptr(char_type)), int_lit(0, long_type, loc)))
            return cast(size, ulong_type);
        return lib_call(name, std::move(a), loc);
    }
    if (cxx() && (name == "format" || name == "print" || name == "println") && peek(2).kind == Tok::StrLit
        && !(peek(2).suffix & SufWide)) {
        auto a = call_args();
        if (arg_at(a, 0)->kind != ExprKind::Str) return lib_call(name, std::move(a), loc);
        return format_call(name, a, loc);
    }
    if ((name.starts_with("__builtin_") || (!cxx() && name.starts_with("ckd_")))
        && (name.ends_with("_overflow") || name == "ckd_add" || name == "ckd_sub" || name == "ckd_mul")) {
        StringView core = name.substr(name.starts_with("ckd_") ? 4 : 10);
        int op = core.contains("add") ? 0 : core.contains("sub") ? 1 : core.contains("mul") ? 2 : -1;
        if (op >= 0 && !core.ends_with("_p")) {
            auto a = builtin_args(name, 3, loc);
            Expr *x = rvalue(a[0]), *y = rvalue(a[1]), *r = rvalue(a[2]);
            if (name.starts_with("ckd_")) std::swap(x, r), std::swap(x, y);
            if ((core[0] == 's' || core[0] == 'u') && core.size() > 4
                && (core.substr(1, 3) == "add" || core.substr(1, 3) == "sub" || core.substr(1, 3) == "mul")
                && r->ty->is_ptr()
                && r->ty->base->is_integer())
                x = cast(x, r->ty->base), y = cast(y, r->ty->base);
            if (Type* rt = r->ty->is_ptr() ? r->ty->base : nullptr; rt && (rt->kind == TypeKind::Bool || rt->is_enum))
                fatal(loc, "argument %d in call to function '%.*s' has pointer to %s type", name[0] == 'c' ? 1 : 3,
                      int(name.size()), name.data(), rt->kind == TypeKind::Bool ? "boolean" : "enumerated");
            if (r->ty->is_ptr())
                if (Expr* e = overflow_bigint(op, x, y, r->ty->base, r, loc)) return e;
            if (r->ty->is_ptr())
                if (Expr* e = overflow_i128(op, x, y, r->ty->base, r, loc)) return e;
            if (!r->ty->is_ptr() || !r->ty->base->is_integer())
                fatal(loc, "overflow builtin: result must be a pointer to integer");
            Type* rt = r->ty->base;
            if (Expr* e = overflow_same_type(op, x, y, rt, r, loc)) return e;
            auto sgn = [&](Expr* e) {
                return int_lit(e->ty->is_unsigned() && e->ty->kind != TypeKind::Bool ? 0 : 1, int_type);
            };
            auto wide = [&](Expr* e) {
                return cast(e->ty->is_unsigned() ? cast(e, ulong_type) : cast(e, long_type), ulong_type);
            };
            return cast(
                rt_call(
                    "__ftl_ovf",
                    {int_lit(op, int_type), wide(x), sgn(x), wide(y), sgn(y), cast(r, ptr(void_type)),
                     int_lit(rt->size, int_type), int_lit(rt->is_unsigned() ? 0 : 1, int_type)},
                    loc
                ),
                bool_type
            );
        }
    }
    if (!cxx() && name.starts_with("stdc_") && peek(1).kind == Tok::LParen)
        if (Expr* e = c_stdbit(name, loc)) return e;
    if ((!cxx()
         && (name.starts_with("atomic_") || name.starts_with("__atomic_") || name.starts_with("__sync_")
             || name == "kill_dependency"))
        || name == "ATOMIC_VAR_INIT")
        if (Expr* e = c_atomic(name, loc)) return e;
    if ((!cxx() && (name == "CMPLX" || name == "CMPLXF" || name == "CMPLXL" || name == "CMPLXF128"))
        || name == "__builtin_complex") {
        auto a = call_args();
        if (a.size() != 2) fatal(loc, "CMPLX expects 2 arguments");
        bool quad = name == "CMPLXF128";
        if (Type* t = quad ? sf_type(S___ftl_f128) : rvalue(a[0])->ty;
            quad || (name == "__builtin_complex" && is_sf(t) && !is_ld(t)))
            return cplx_make(cplx_type(t), a[0], a[1], loc);
        bool f32 = name == "CMPLXF"
            || (name == "__builtin_complex" && rvalue(a[0])->ty->kind == TypeKind::Float
                && rvalue(a[1])->ty->kind == TypeKind::Float);
        f64 re, im, zero;
        if ((!fn_ || static_init_) && !is_cplx(a[0]->ty) && !is_cplx(a[1]->ty) && cplx_const(a[0], &re, &zero)
            && cplx_const(a[1], &im, &zero))
            return cplx_lit(re, im, cplx_type(f32 ? float_type : double_type), loc);
        return rt128(f32 ? "__ftl_cmkf" : "__ftl_cmk", {cast(a[0], double_type), cast(a[1], double_type)}, loc);
    }
    if (cxx() && peek(1).kind == Tok::LParen && (name.starts_with("__is_") || name.starts_with("__has_")))
        if (Expr* tr = gnu_type_trait(name, loc)) return trait_in_context_ = false, tr;
    if (cxx() && peek(1).kind == Tok::LParen
        && (name == "__builtin_is_corresponding_member" || name == "__builtin_is_pointer_interconvertible_with_class"))
        return member_pointer_trait(name, loc);
    if (!cxx() && name == "__builtin_types_compatible_p") {
        next();
        expect(Tok::LParen);
        Type* a = type_name();
        expect(Tok::Comma);
        Type* b = type_name();
        expect(Tok::RParen);
        return int_lit(c_types_compatible(a, b), int_type, loc);
    }
    if (name == "__builtin_constant_p") {
        bcp_fn_ = fn_;
        usize tmark = temps_.size();
        auto a = call_args();
        Expr* x = arg_at(a, 0);
        Expr* lit = x;
        while (x->ty->is_ptr()
               && (lit->kind == ExprKind::Cast || lit->kind == ExprKind::AddrOf || lit->kind == ExprKind::Deref
                   || ((lit->kind == ExprKind::Add || lit->kind == ExprKind::Sub) && lit->b->kind == ExprKind::Int)))
            lit = lit->a;
        if (x->kind == ExprKind::Int || x->kind == ExprKind::Float || lit->kind == ExprKind::Str
            || (x->ty->is_arith() && const_value(x, ConstVal::Ice).kind != ConstVal::None))
            return temps_.resize(tmark), int_lit(1, int_type, loc);
        if (!lex_options.optimize || !fn_ || cxx() || !x->ty->is_scalar() || has_effects(x))
            return temps_.resize(tmark), int_lit(0, int_type, loc);
        Expr* cp = mk(ExprKind::Syscall, long_type, loc);
        cp->ival = asm_imm(AsmOp::ConstantP);
        cp->args().push_back(cast(x, long_type));
        return cast(cp, int_type);
    }
    if ((!cxx() || in_runtime()) && name == "__builtin_choose_expr") {
        next();
        expect(Tok::LParen);
        i64 c = const_int(assignment());
        expect(Tok::Comma);
        auto skip_arm = [&]() -> Expr* {
            for (int depth = 0; !(depth == 0 && (is(Tok::Comma) || is(Tok::RParen))) && !is(Tok::Eof); next())
                depth += is(Tok::LParen) || is(Tok::LBrack) || is(Tok::LBrace) ? 1
                    : is(Tok::RParen) || is(Tok::RBrack) || is(Tok::RBrace)    ? -1
                                                                               : 0;
            return nullptr;
        };
        bool skip = in_runtime();
        Expr* a = skip && !c ? skip_arm() : assignment();
        expect(Tok::Comma);
        Expr* b = skip && c ? skip_arm() : assignment();
        expect(Tok::RParen);
        return c ? a : b;
    }
    if (!cxx() && nullary("unreachable")) return cast(int_lit(0, int_type, loc), void_type);
    if (name == "_Generic") {
        next();
        expect(Tok::LParen);
        Func* sv_op = exchange(no_odr_use_fn_, fn_);
        Expr* ce = rvalue(assignment());
        no_odr_use_fn_ = sv_op;
        Type* ct = ce->ty;
        const Expr* obj = comma_last(ce);
        obj = obj->kind == ExprKind::AddrOf ? obj->a : nullptr;
        while (obj && obj->kind == ExprKind::Comma) obj = obj->b;
        bool ccq = ct->const_pointee || (obj && obj->kind == ExprKind::Var && obj->var->is_const && obj->ty->kind != TypeKind::Array);
        Parser* me = this;
        auto c_match = [&](this auto& self, Type* a, Type* b, bool top) -> bool {
            if (a->kind != TypeKind::Ptr && a->kind != TypeKind::Array) {
                Type *ua = Types::unqual(a), *ub = Types::unqual(b);
                return (!top || same_type(a, b)) && (ua == ub || !me->c_enum(ua) || !me->c_enum(ub));
            }
            if (a->kind != b->kind || a->nullp != b->nullp
                || (a->kind == TypeKind::Ptr && a->const_pointee != (top ? ccq : b->const_pointee)) || a->base->vol != b->base->vol
                || a->base->atomic != b->base->atomic)
                return false;
            return self(a->base, b->base, false) && (same_type(a, b) || me->c_types_compatible(a, b));
        };
        Expr* chosen = nullptr;
        Expr* dflt = nullptr;
        while (accept(Tok::Comma)) {
            if (accept(Tok::KwDefault)) {
                expect(Tok::Colon);
                dflt = assignment();
                continue;
            }
            Type* t = type_name();
            bool tq = !cxx() && (type_name_const_ || t->atomic || t->vol);
            expect(Tok::Colon);
            Expr* e = assignment();
            if (!chosen && (cxx() ? same_type(t, ct) : !tq && c_match(t, ct, true))) chosen = e;
        }
        expect(Tok::RParen);
        if (!chosen) chosen = dflt;
        if (!chosen) fatal(loc, "_Generic: no association matches the controlling expression");
        return chosen;
    }
    if (name == "__ftl_assert_off") {
        next();
        expect(Tok::LParen);
        for (int d = 1; d > 0 && !is(Tok::Eof); next()) d += is(Tok::LParen) ? 1 : is(Tok::RParen) ? -1 : 0;
        return cast(int_lit(0, int_type, loc), void_type);
    }
    if (name == "assert") {
        auto a = call_args();
        Expr* text = a.size() == 2 && a[0]->kind == ExprKind::Str ? a[0] : nullptr;
        Expr* c = mk(ExprKind::Cond, int_type, loc);
        c->a = condition(arg_at(a, text ? 1 : 0));
        c->b = int_lit(0, int_type, loc);
        String shown;
        u32 line = presumed_line_file(loc, &shown);
        String expr = text ? String(lx_.strings[text->ival]) : String();
        shown += '\0';
        shown += assert_func_name();
        c->c = rt_call(HookId::rt_assert_fail,
                       {decay(str_literal(expr, loc)), decay(str_literal(shown, loc)), int_lit(line, int_type, loc)},
                       loc);
        return cast(c, void_type);
    }
    if (name == "printf") {
        auto a = call_args();
        return printf_call(a, loc);
    }
    if (name == "scanf") {
        auto a = call_args();
        return scanf_call(a, loc);
    }
    if (name == "fmax" || name == "fmin") return minmax_call(name, false, loc);
    if (name == "__ftl_own_swap") {
        auto a = call_args();
        return swap_expand(a, true, false, loc);
    }
    if (name == "abs" || name == "fabs" || name == "labs" || name == "llabs") {
        bool std_named = std_call && pos_ >= 2 && toks_[pos_ - 1].kind == Tok::ColonColon
            && toks_[pos_ - 2].kind == Tok::Ident;
        auto a = call_args();
        Expr* x = rvalue(builtin_operand(arg_at(a, 0), false, loc));
        auto has = [&](const char* h) { return contains(lx_.includes, StringView(h)); };
        bool cpp = cxx()
            && (std_named || using_std_ || lib_using(sym) || in_runtime()
                || global_lib_usings_.contains(sym) || ns_used_lib_at_.contains(u64(cur_ns_) << 32 | sym)
                || !(x->ty->is_arith() || is_sf(x->ty)) || has("math.h") || (name == "abs" && has("stdlib.h")));
        if (is_ld(x->ty) && (name == "abs" || name == "fabs") && cpp == cxx())
            return call_func(rt(HookId::rt_x87_fabsl), {x}, loc);
        if (is_sf(x->ty) && !is_ld(x->ty) && (cpp || (name == "fabs" && tgmath()))) return sf_call(x->ty, "fabs", {x}, loc);
        if (cpp && name == "abs" && x->ty->is_integer() && !x->ty->is_enum && promote(x->ty)->is_unsigned()) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "call to 'abs({})' is ambiguous", Types::str(Types::unqual(x->ty)));
        }
        bool tg = name == "fabs" && tgmath();
        if (tg && is_cplx(x->ty)) return call_func(rt(StringView(is_cplx_f(x->ty) ? " cabsf" : " cabs").substr(1)), {x}, loc);
        Type* t = name == "labs"                           ? long_type
            : name == "llabs"                              ? llong_type
            : name == "abs" && !cpp                        ? int_type
            : x->ty->kind == TypeKind::Float && (cpp || tg) ? float_type
            : name == "fabs" || x->ty->is_float()                                         ? double_type
                                                                                          : promote(x->ty);
        Type* rt_ty = x->ty->kind == TypeKind::Double && x->ty->alt == 1 && (cpp || tg) ? ldouble_type : t;
        x = cast(x, t);
        if (t->is_float() && x->kind == ExprKind::Float) {
            if (std::signbit(x->fval)) x->fval = -x->fval;
            return rt_ty == t ? x : cast(x, rt_ty);
        }
        if (t->is_float()) {
            bool f32 = t->kind == TypeKind::Float;
            Type* it = f32 ? uint_type : ulong_type;
            auto bits_as = [&](Type* from, Type* to, Expr* v) {
                Var* tmp = new_temp(from, loc);
                return comma(assign(var_ref(tmp, loc), v), deref(cast(addr_of(var_ref(tmp, loc)), ptr(to)), loc));
            };
            Expr* mask = int_lit(f32 ? 0x7fffffffLL : 0x7fffffffffffffffLL, it, loc);
            Expr* r = un(ExprKind::Cast, t, bits_as(it, t, binary(ExprKind::BitAnd, bits_as(t, it, x), mask, loc)));
            return rt_ty == t ? r : cast(r, rt_ty);
        }
        Expr* pre = nullptr;
        if (!is_pure(x)) {
            Var* v = new_temp(t, loc);
            pre = assign(var_ref(v, loc), x);
            x = var_ref(v, loc);
        }
        Expr* neg = binary(ExprKind::Lt, x, int_lit(0, int_type), loc);
        Type* ut = t->kind == TypeKind::Int ? uint_type : t->kind == TypeKind::Long ? ulong_type : nullptr;
        Expr* minus = ut ? binary(ExprKind::Sub, int_lit(0, ut), cast(x, ut), loc)
                         : binary(ExprKind::Sub, int_lit(0, int_type), x, loc);
        return comma(pre, cond_of({t, neg, cast(minus, t), x}, loc));
    }
    if (name == "stable_sort" && cxx()) {
        auto a = call_args();
        return algorithm_call(name, a, loc);
    }
    if (name == "sqrt") {
        auto a = call_args();
        Expr* x = rvalue(arg_at(a, 0));
        if (is_ld(x->ty)) return call_func(rt(HookId::rt_x87_sqrtl), {x}, loc);
        if (Type* t = sf_math_type(name, {x})) return sf_math(t, name, {x}, loc);
        if (!cxx() && is_cplx(x->ty) && tgmath())
            return call_func(rt(StringView(is_cplx_f(x->ty) ? " csqrtf" : " csqrt").substr(1)), {x}, loc);
        if ((cxx() || tgmath()) && x->ty->kind == TypeKind::Float)
            return cast(un(ExprKind::Sqrt, double_type, cast(x, double_type)), float_type);
        return un(ExprKind::Sqrt, double_type, cast(x, double_type));
    }
    return nullptr;
}

}
}
