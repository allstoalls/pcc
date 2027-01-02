// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

bool Parser::owning_may_allocate(const Expr* n) const {
    u32 name = n->fn->name;
    if (is_hook(name, HookId::rt_vec_resize))
        return n->args().size() < 2 || n->args()[1]->kind != ExprKind::Int || n->args()[1]->ival != 0;
    for (HookId id : {HookId::rt_str_append_raw, HookId::rt_str_fill, HookId::rt_str_from_f64, HookId::rt_str_push,
                      HookId::rt_str_set, HookId::rt_str_copy, HookId::rt_str_set_char, HookId::rt_str_set_cstr,
                      HookId::rt_str_append, HookId::rt_str_append_cstr, HookId::rt_str_cat, HookId::rt_str_from_ld,
                      HookId::rt_str_substr, HookId::rt_vec_copy, HookId::rt_vec_fill_copy, HookId::rt_vec_grow,
                      HookId::rt_vec_regrow, HookId::rt_vec_reserve, HookId::rt_vec_resize_uninit})
        if (is_hook(name, id)) return true;
    return false;
}

Type* Parser::owning_element(Type* t) { return t->is_string() ? char_type : t->base; }

Type* Parser::owning_common_host(Type* base) {
    TemplateDef* td = cxx() ? hook_template(HookId::lib_owning_ops) : nullptr;
    return td ? instantiate_class(td, {TArg{owning_element(base), 0}, TArg{Types::unqual(base), 0}}) : nullptr;
}

Type* Parser::lib_member_type(Type* base, u32 n) {
    if (!cxx()) return nullptr;
    StringView nm = interner().name(n);
    Type* elem = owning_element(base);
    if (base->is_string() && nm == "traits_type") {
        TemplateDef* td = hook_template(HookId::lib_char_traits);
        return td ? instantiate_class(td, {TArg{elem, 0}}) : nullptr;
    }
    bool rev = nm == "reverse_iterator" || nm == "const_reverse_iterator";
    TemplateDef* rd = rev ? hook_template(HookId::lib_owning_rev) : nullptr;
    Type* host = rd ? instantiate_class(rd, {TArg{elem, 0}}) : owning_common_host(base);
    if (!host || !host->is_struct() || !host->sd) return dep_type();
    complete_lazy(host);
    return host->sd->nested_named(n);
}

Expr* Parser::owning_data(Expr* obj) { return obj->ty->is_string() ? str_data(obj) : vec_data(obj); }

Expr* Parser::owning_size(Expr* obj) { return obj->ty->is_string() ? str_size(obj) : vec_size(obj); }

Expr* Parser::owning_index(Expr* base, Expr* idx, SrcLoc loc) {
    if (cxx() && idx->ty->is_class())
        if (Expr* c = user_conversion(idx, Types::ulong_type)) idx = c;
    if (cxx() && idx->ty->is_arith() && !idx->ty->is_integer())
        idx = cast(rvalue(idx), Types::ulong_type);
    auto at_check = [&](const Expr* x) {
        return x->kind == ExprKind::Call && x->fn && interner().name(x->fn->name) == "__ftl_check_index";
    };
    if (cxx() && has_effects(idx) && !at_check(idx)) {
        Expr* pre = nullptr;
        if (has_effects(base) || (!in_runtime() && index_moves(base, idx))) {
            Var* p = new_temp(ptr(base->ty), loc);
            pre = assign(var_ref(p, loc), addr_of(materialize(base)));
            base = deref(var_ref(p, loc), loc);
        }
        Expr* iv = rvalue(idx);
        Var* t = new_temp(Types::unqual(iv->ty), loc);
        pre = comma(pre, assign(var_ref(t, loc), iv));
        Expr* b = comma(pre, base);
        b->lv_comma = true;
        return index(b, var_ref(t, loc), loc);
    }
    if (lex_options.hardened && cxx() && !in_runtime() && !unevaluated()
        && !at_check(idx)) {
        Expr* pre;
        Expr* o = once_lvalue(base, &pre);
        bool str = base->ty->is_string();
        Expr* n = cast(owning_size(o), long_type);
        if (str) n = binary(ExprKind::Add, n, int_lit(1, long_type), loc);
        idx = call(runtime_func("__ftl_hard_index"), {cast(rvalue(idx), long_type), n}, loc);
        if (pre) {
            Expr* r = comma(pre, deref(binary(ExprKind::Add, owning_data(o), idx, loc), loc));
            r->lv_comma = true;
            return r;
        }
        base = o;
    }
    if (base->ty->is_vector()) return deref(binary(ExprKind::Add, vec_data(base), idx, loc), loc);
    Expr* pre;
    Expr* b = bind_owning(base, &pre);
    return comma(pre, deref(binary(ExprKind::Add, str_data(b), idx, loc), loc));
}

Expr* Parser::owning_observer(Expr* obj, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    bool str = obj->ty->is_string();
    if (name == "size" || (str && name == "length"))
        return str ? str_size(obj) : un(ExprKind::Cast, ulong_type, vec_size(obj));
    if (name == "empty") return bin(ExprKind::Eq, cmp_type(), owning_size(obj), int_lit(0, ulong_type));
    if (name == "front") return index(obj, int_lit(0, int_type), loc);
    if (name == "back" || name == "at") {
        Expr* pre = nullptr;
        if (!str) obj = once_lvalue(obj, &pre);
        Expr* n = owning_size(obj);
        Expr* i;
        if (name == "at") {
            ++not_noexcept_;
            int kind = str ? 1 : obj->ty->base->kind == TypeKind::Bool ? 2 : 0;
            i = lib_call("__ftl_check_index", {cast(arg_at(args, 0), long_type), cast(n, long_type),
                         int_lit(kind, int_type)}, loc);
        } else i = binary(ExprKind::Sub, n, int_lit(1, int_type), loc);
        return comma(pre, index(obj, i, loc));
    }
    return nullptr;
}

static constexpr const char* owning_nullary[] = {
    "size", "empty", "capacity", "data", "front", "back", "clear", "pop_back"};

Type* Parser::owning_member_host(Type* base, u32 name) {
    Type* host = owning_host(base);
    if (host && class_member_named(host, name)) return host;
    host = owning_common_host(base);
    return host && class_member_named(host, name) ? host : nullptr;
}

bool Parser::lib_base_method(Type* cls, u32 name) {
    Type* base = cls && cls->is_class() ? lib_base_type(cls) : nullptr;
    return base && !interner().name(name).starts_with("__") && owning_member_host(base, name);
}

void Parser::suggest_owning_member(Type* t, StringView name) {
    if (diag_quiet()) return;
    span_name(name);
    Suggester sg(name.data(), name.size());
    auto consider = [&](u32 sym) {
        StringView n = interner().name(sym);
        if (!n.starts_with("__")) sg.consider(n.data(), n.size());
    };
    for (Type* h : {owning_host(t), owning_common_host(t)}) {
        if (!h || !h->sd) continue;
        if (auto* lz = h->sd->lazy_members)
            for (const auto& d : lz->decls) consider(d.name);
        for (Func* m : h->sd->methods) consider(m->method);
        for (const auto* m : h->sd->member_templates) consider(m->name);
    }
    if (sg.found()) diag_label("did you mean '%.*s'?", sg.best_len(), sg.best());
    diag_fix_typo(sg);
}

Type* Parser::owning_host(Type* base) {
    TemplateDef* td = cxx() ? hook_template(base->is_string() ? HookId::lib_str_members : HookId::lib_vec_members) : nullptr;
    return td ? instantiate_class(td, {TArg{owning_element(base), 0}}) : nullptr;
}

void Parser::owning_candidates(Expr* obj, u32 name, Vec<Expr*>& args, Vec<Func*>& cands) {
    Type* cls = Types::unqual(obj->ty);
    Type* base = cls->is_owning() ? cls : lib_base_type(cls);
    Vec<Func*> methods;
    auto collect = [&](Type* host) {
        if (!host) return;
        collect_methods(host, name, methods);
        if (!member_templates_named(host->sd, name).empty()) {
            Vec<Expr*> full{obj};
            full.insert(full.end(), args.begin(), args.end());
            add_member_templates(host, name, full, methods, true);
        }
    };
    collect(owning_host(base));
    if (methods.empty() || interner().name(name) == "swap") collect(owning_common_host(base));
    usize users = cands.size();
    for (Func* m : methods) {
        auto hides = [&](const Func* f) {
            if (f->inst_of) return false;
            if (!f->xobj)
                return f->const_method == m->const_method && f->vol_method == m->vol_method
                    && same_signature_from(f->ty, f->hidden, m->ty, m->hidden);
            if (f->ty->params.size() <= f->hidden) return false;
            Type* o = unref(f->ty->params[f->hidden]);
            u8 cv = Types::obj_cv(f->ty->params[f->hidden]);
            return same_type(Types::unqual(o), cls) && bool(cv & Type::cv_const) == m->const_method
                && bool(cv & Type::cv_volatile) == m->vol_method && same_signature_from(f->ty, f->hidden + 1, m->ty, m->hidden);
        };
        if (users && !m->inst_of && std::any_of(cands.begin(), cands.begin() + users, hides)) continue;
        Func*& f = owning_decls_[{cls, m}];
        if (!f) {
            ThinVec<Type*> ps = m->ty->params;
            if (!m->is_static) ps[m->hidden - 1] = ptr(cls);
            f = arena().make<Func>();
            f->intrinsic_member = true;
            f->cls = cls;
            f->name = name;
            f->method = name;
            f->loc = m->loc;
            f->hidden = m->hidden;
            f->const_method = m->const_method;
            f->is_static = m->is_static;
            f->ref_qual = m->ref_qual;
            f->inst_of = m->inst_of;
            f->defaults = m->defaults;
            f->ty = func(m->ty->base, std::move(ps), m->ty->variadic);
        }
        cands.push_back(f);
    }
}

Func* Parser::cached_owning(Type* base, u32 sym, Vec<Expr*>& full, String& key) {
    Type* elem = owning_element(base);
    if (view_on_ || sfinae_ || in_template_code() || !elem->is_arith() || elem->is_enum) return nullptr;
    for (usize i = 1; i < full.size(); ++i) {
        Type* t = unref(full[i]->ty);
        if (t->is_ptr()) t = t->base;
        if (!t->is_arith() || t->is_enum) return nullptr;
    }
    if (!pick_memo_key({}, full, "member function", true, false, key)) {
        key.clear();
        return nullptr;
    }
    key.append(reinterpret_cast<const char*>(&sym), sizeof sym);
    if (!verify_memos())
        if (auto it = owning_picks_.find(key); it != owning_picks_.end()) return it->second;
    return nullptr;
}

void Parser::remember_owning(String key, Func* best, SrcLoc loc, u64 mark) {
    if (key.empty() || !best || owning_mark() != mark) return;
    Func*& slot = owning_picks_[std::move(key)];
    if (slot && slot != best) fatal(loc, "internal: stale container member selection");
    slot = best;
}

Func* Parser::pick_owning(Expr* obj, u32 sym, Vec<Expr*>& args, SrcLoc loc, u32 shown) {
#if FTLC_CUDA
    const bool ctor = interner().name(sym) == "__ftl_construct";
    if (ctor && (arg_obj_cv(obj) & Type::cv_const)) obj = lvalue_of(Types::unqual(obj->ty));
#endif
    Vec<Expr*> full{obj};
    full.insert(full.end(), args.begin(), args.end());
    String key;
    if (Func* f = cached_owning(obj->ty, sym, full, key)) return f;
    Vec<Func*> cands;
    owning_candidates(obj, sym, args, cands);
    if (cands.empty()) return nullptr;
#if !FTLC_CUDA
    bool ctor = interner().name(sym) == "__ftl_construct";
#endif
    u64 mark = owning_mark();
    u32 saved = owning_shown_;
    owning_shown_ = shown;
    Func* best = pick_overload(cands, full, loc, ctor ? "constructor" : "member function",
                               ctor ? interner().intern("basic_string") : shown ? shown : sym, true);
    owning_shown_ = saved;
    remember_owning(std::move(key), best, loc, mark);
    return best;
}

static void named_in(Expr* e, Vec<const Var*>& vars, Vec<const Expr*>& calls) {
    if (!e) return;
    if (e->kind == ExprKind::Var && e->var) vars.push_back(e->var);
    if (e->kind == ExprKind::Call && e->b) calls.push_back(e);
    named_in(e->a, vars, calls);
    if (e->kind != ExprKind::Call) named_in(e->b, vars, calls);
    named_in(e->third(), vars, calls);
    for (Expr* x : e->cargs()) named_in(x, vars, calls);
}

void Parser::args_in_target_order(Vec<Expr*>& args, Expr** obj, Expr** pre, bool scalar, SrcLoc loc) {
    Vec<usize> eff;
    for (usize i = args.size(); i-- > 0;)
        if (has_effects(args[i])) eff.push_back(i);
    if (eff.size() < 2 || !fn_ || sfinae_ || unevaluated()) return;
    for (usize i = 0; i < args.size() && scalar; ++i)
        scalar = args[i]->ty->is_scalar() && scalar_temporaries_only(args[i]);
    if (scalar) return;
    usize left = eff.back();
    for (usize i : eff)
        if (i != left && args[i]->kind == ExprKind::InitList)
            for (Expr* x : args[i]->args())
                if (!x->ty->is_scalar() && has_effects(x)) return;
    Vec<Vec<const Var*>> vars(args.size());
    Vec<Vec<const Expr*>> calls(args.size());
    for (usize i : eff) named_in(args[i], vars[i], calls[i]);
    auto owner = [&](const Var* v) {
        usize o = args.size();
        for (usize i : eff)
            if (contains(vars[i], v)) {
                if (o != args.size()) return args.size();
                o = i;
            }
        return o;
    };
    usize t0 = temps_.size();
    Vec<usize> own;
    while (t0 > 0) {
        usize o = owner(temps_[t0 - 1]);
        if (o == args.size() || (!own.empty() && o > own.back())) break;
        own.push_back(o), --t0;
    }
    std::reverse(own.begin(), own.end());
    for (const IlElem& x : il_elems_)
        if (std::find(temps_.begin() + t0, temps_.end(), x.temp) != temps_.end()
            || std::find(temps_.begin() + t0, temps_.end(), x.arr) != temps_.end())
            return;
    Vec<Pair<usize, usize>> checks;
    for (usize k = fn_exc_from(exc_calls_.size()); k < exc_calls_.size(); ++k) {
        ExcCall& r = exc_calls_[k];
        usize o = args.size();
        for (usize i : eff)
            if (auto c = std::find(calls[i].begin(), calls[i].end(), r.call); c != calls[i].end()) {
                o = i, *c = nullptr;
                break;
            }
        if (r.fn != fn_) continue;
        if (o == args.size() ? r.temps > t0 : r.temps < t0 || r.outer > t0 || r.slot) return;
        if (o != args.size()) checks.push_back({k, o});
    }
    if (t0)
        for (usize i : eff)
            if (std::any_of(calls[i].begin(), calls[i].end(), [](const Expr* c) { return c; })) return;
    if (has_effects(*obj)) {
        Expr* set;
        *obj = bind_owning(*obj, &set);
        *pre = comma(*pre, set);
    }
    for (usize i : eff) {
        if (i == left) break;
        usize t1 = temps_.size();
        Expr*& a = args[i];
        if (a->kind == ExprKind::InitList) {
            for (Expr*& x : a->args()) x = evaluate_first(x, pre, loc);
        } else if (a->kind == ExprKind::Comma && a->b->kind == ExprKind::Var && a->b->var->prvalue) {
            *pre = comma(*pre, a->a);
            a = a->b;
        } else {
            bool xv = a->xvalue || comma_last(a)->xvalue;
            Expr* r = evaluate_first(a, pre, loc);
            a = xv && r != a ? as_xvalue(r) : r;
        }
        own.resize(own.size() + temps_.size() - t1, i);
    }
    Vec<Var*> order(temps_.begin(), temps_.begin() + t0);
    Vec<usize> start(args.size());
    for (usize g : eff) {
        start[g] = order.size();
        for (usize k = 0; k < own.size(); ++k)
            if (own[k] == g) order.push_back(temps_[t0 + k]);
    }
    for (auto [k, g] : checks) {
        ExcCall& r = exc_calls_[k];
        usize built = 0;
        for (usize j = 0; j + t0 < r.temps; ++j) built += own[j] == g;
        r.temps = start[g] + built;
    }
    for (usize g : eff)
        for (const Expr* c : calls[g])
            if (c && start[g]) {
                note_exc_first();
                exc_calls_.push_back({const_cast<Expr*>(c), fn_, start[g]});
            }
    std::copy(order.begin(), order.end(), temps_.begin());
}

Expr* Parser::owning_library_member(Expr* v, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    if (name.starts_with("__") && !in_runtime()) return nullptr;
    u32 sym = interner().intern(name);
    Type* host = owning_member_host(v->ty, sym);
    if (!host) return nullptr;
    Expr* pre = nullptr;
    Expr* obj = v;
    for (; obj->kind == ExprKind::Comma; obj = obj->b) pre = comma(pre, obj->a);
    if (!obj->is_lvalue()) return nullptr;
#if FTLC_CUDA
    if (args_right_to_left() && !in_runtime() && args.size() >= 2) {
#else
    if (target_args_right_to_left && !in_runtime() && args.size() >= 2) {
#endif
        Type* elem = owning_element(v->ty);
        args_in_target_order(args, &obj, &pre, elem->is_arith() && !elem->is_enum, loc);
    }
    Expr* self = deref(cast(addr_of(obj), ptr(Types::qual(host, v->ty->cv))), loc);
    Vec<Expr*> full{self};
    full.insert(full.end(), args.begin(), args.end());
    String key;
    if (Func* f = cached_owning(v->ty, sym, full, key))
        return comma(pre, call_func(f, std::move(full), loc, true));
    if (key.empty()) return comma(pre, method_call(self, sym, args, loc));
    Func* best = nullptr;
    u64 mark = owning_mark();
    Expr* result = method_call_impl(self, sym, args, loc, false, &best);
    remember_owning(std::move(key), best, loc, mark);
    return comma(pre, result);
}

Expr* Parser::require_owning_member(Expr* obj, StringView name, Vec<Expr*>& args, SrcLoc loc) {
    if (Expr* r = owning_library_member(obj, name, args, loc)) return r;
    suggest_owning_member(obj->ty, name);
    member_entities(obj->ty, name, loc);
    fatal(loc, "no member named '{}' in 'std::{}'", name, obj->ty->is_string() ? "string" : "vector");
}

Expr* Parser::owning_member_call(Expr* obj, u32 sym, Vec<Expr*>& args, SrcLoc loc, Func* selected) {
    StringView name = interner().name(sym);
    if (name == "operator[]") {
        if (args.size() != 1) return soft_error(loc, "operator[] takes one argument");
        return index(obj, args[0], loc);
    }
    if (name == "operator=" || name == "operator+=") check_const_modifier(obj, name, loc);
    if (name == "operator=" && args.size() == 1)
        return assign_expr(obj, args[0]->ty->kind == TypeKind::Ref ? deref(args[0], loc) : args[0], loc);
    bool str = obj->ty->is_string();
    if (str && name == "operator+=" && args.size() == 1)
        return compound_assign(ExprKind::Add, obj, string_operand(obj, args[0], loc, "operator+="), loc);
    if (cxx() && !str && name == "data" && obj->ty->base->kind == TypeKind::Bool && !in_runtime())
        return soft_error(loc, "call to deleted function: std::vector<bool>::data");
    if (cxx() && !selected) {
        bool unary = name == "push_back" || name == "at";
        if (unary ? args.size() != 1
                  : !args.empty() && (name == "length" || name == "c_str" || contains(owning_nullary, name)))
            return soft_error(loc, (String("wrong number of arguments to '") + String(name) + "'").c_str());
        bool rank = name == "swap";
        if (unary) {
            Type* param = name == "at" ? ulong_type : owning_element(obj->ty);
            rank = args[0]->kind == ExprKind::InitList || !same_type(Types::unqual(unref(args[0]->ty)), param);
        }
        if (rank) selected = pick_owning(obj, sym, args, loc);
    }
    if (selected)
        for (usize i = 0; i < args.size() && selected->hidden + i < selected->ty->params.size(); ++i)
            if (Type* p = selected->ty->params[selected->hidden + i]; p->kind == TypeKind::Ref && p->base->is_owning()
                && args[i]->ty->is_class() && !args[i]->ty->is_owning() && !lib_base_type(args[i]->ty))
                if (Func* c = unambiguous_conversion(args[i], Types::unqual(p->base), false);
                    c && (p->rref || ((p->pcv | p->base->cv) & Type::cv_const)
                          || (c->ty->base->kind == TypeKind::Ref && !c->ty->base->rref
                              && !((c->ty->base->pcv | c->ty->base->base->cv) & Type::cv_const))))
                    args[i] = conversion_call(c, args[i], loc);
    if (cxx() && name == "at") args[0] = convert_arg(args[0], ulong_type);
    if (str && name == "push_back" && selected) args[0] = convert_arg(args[0], char_type);
    return str ? string_method(obj, name, args, loc) : vector_method(obj, name, args, loc);
}

Expr* Parser::string_operand(Expr* obj, Expr* arg, SrcLoc loc, StringView op) {
    if (arg->ty->nullp || arg->kind == ExprKind::InitList || is_str_view(arg->ty)) return arg;
    if (!arg->ty->is_class() && !zero_literal(arg) && !scoped_enum(Types::unqual(arg->ty))) return arg;
    Vec<Expr*> args{arg};
    u32 sym = interner().intern("__ftl_operand");
    Func* f = pick_owning(obj, sym, args, loc, interner().intern(op));
    bind_string_args(args, f, loc);
    return args[0];
}

void Parser::bind_string_args(Vec<Expr*>& args, Func* selected, SrcLoc loc) {
    for (usize i = 0; i < args.size(); ++i) {
        Expr*& a = args[i];
        Type* p = selected ? selected->ty->params[selected->hidden + i] : nullptr;
        if (p == ulong_type || p == char_type || (p && p->is_ptr() && (a->ty->is_class() || a->ty->nullp)))
            a = convert_arg(a, p);
        else if (a->ty->is_class() && !is_str_view(a->ty)) {
            Type* pt = p ? Types::unqual(unref(p)) : nullptr;
            Func* sv = pt && same_type(pt, Types::unqual(a->ty)) ? sv_like_conversion(a, false) : nullptr;
            if (sv) a = conversion_call(sv, a, loc);
            else if (Expr* c = string_conversion(a, true, loc, !(pt && pt->is_string()))) a = c;
            else if (lib_base_type(a->ty) == string_type) a = lib_subobject(a);
        }
    }
}

Expr* Parser::string_range_check(Expr* pos, Expr* str, StringView name, SrcLoc loc) {
    return cast(lib_call(HookId::lib_str_range, {pos, str_size(str), str_literal(String(name), loc)}, loc), void_type);
}

Expr* Parser::string_ctor2(Expr* target, Expr* a, Expr* b, SrcLoc loc) {
    return string_ctor_n(target, {a, b}, loc);
}

Expr* Parser::string_ctor_n(Expr* target, Vec<Expr*> args, SrcLoc loc) {
    drop_string_allocator(string_type, args);
    if (args.size() < 2 || args.size() > 3) return soft_error(loc, "no matching constructor of 'std::string'");
#if FTLC_CUDA
    if (arg_obj_cv(target) & Type::cv_const) target = un(ExprKind::Deref, string_type, cast(addr_of(target), ptr(string_type)));
#endif
    Expr *&a = args[0], *&b = args[1];
    if (cxx() && (a->ty->is_class() || !b->ty->is_arith() || b->ty->is_ptr()
            || (args.size() == 3 && !args[2]->ty->is_arith())
            || std::any_of(args.begin(), args.end(), [&](const Expr* x) { return scoped_enum(Types::unqual(x->ty)); }))) {
        Func* f = pick_owning(target, interner().intern("__ftl_construct"), args, loc);
        bind_string_args(args, f, loc);
    }
    if (a->ty->is_string()) {
        Expr* pre;
        a = bind_owning(a, &pre);
        b = convert_arg(b, ulong_type);
        for (usize i = 1; i < args.size(); ++i) args[i] = evaluate_first(args[i], &pre, loc);
        pre = comma(pre, string_range_check(b, a, "basic_string", loc));
        Expr* n = args.size() == 3 ? cast(rvalue(args[2]), long_type) : int_lit(-1, long_type);
        return comma(pre, rt_call(HookId::rt_str_substr, {addr_of(target), addr_of(a), cast(rvalue(b), long_type), n}, loc));
    }
    if (args.size() == 3) {
        if (a->ty->is_class() || a->ty->is_ptr() || a->ty->kind == TypeKind::Array)
            return lib_call(HookId::lib_range_assign, {target, a, b, args[2]}, loc);
        return soft_error(loc, "no matching constructor of 'std::string' for these arguments");
    }
    Type* at = a->ty->kind == TypeKind::Array ? ptr(a->ty->base) : a->ty->nullp ? char_ptr_type : a->ty;
    if (at->is_ptr() && at->base->kind == TypeKind::Char && b->ty->is_arith())
        return rt_call(
            HookId::rt_str_set,
            {addr_of(target), cast(a->ty->kind == TypeKind::Array ? decay(a) : rvalue(a), at),
             str_len_checked(cast(b, long_type), nullptr, "basic_string::_M_create", loc)},
            loc
        );
    if (!a->ty->is_arith()) {
        Type *pa = rvalue(a)->ty, *pb = rvalue(b)->ty;
        if (pa->is_ptr() && pb->is_ptr() && !same_type(pa, pb) && same_type(Types::unqual(pa->base), Types::unqual(pb->base))) {
            Type* cp = ptr(Types::qual(Types::unqual(pa->base), Type::cv_const));
            a = cast(rvalue(a), cp), b = cast(rvalue(b), cp);
        }
        return lib_call(HookId::lib_range_assign, {target, a, b}, loc);
    }
    Expr* n = str_len_checked(cast(a, long_type), nullptr, "basic_string::_M_create", loc);
    return rt_call(HookId::rt_str_fill, {addr_of(target), guarded_count(n, 1, loc), cast(b, int_type)}, loc);
}

Expr* Parser::assign_owning(Expr* l, Expr* r, bool user) {
    if (l->ty->is_string()) {
        if (cxx() && r->kind == ExprKind::InitList && r->args().size() != 1)
            r = r->args().empty() ? str_literal("", r->loc) : check_init(string_type, r);
        if (r->ty->nullp)
            return soft_error(r->loc, "call to deleted function: std::string from std::nullptr_t");
        return string_assign(l, r, user);
    }
    return vector_assign(l, r);
}

Expr* Parser::contig_iter_operator(StringView op, Vec<Expr*>& operands, SrcLoc loc) {
    if (pick_only_ || operands.empty() || operands.size() > 2) return nullptr;
    struct It {
        const Field* fd = nullptr;
        u32 off = 0;
    };
    u32 tmpl = interner().intern("__ftl_contig_iter");
    auto iter = [&](Expr* x) {
        It it;
        Type* t = x->ty->kind == TypeKind::Ref ? x->ty->base : x->ty;
        if (!t->is_struct() || !t->sd || !t->sd->tmpl || t->sd->tmpl->name != tmpl || (t->cv & Type::cv_volatile))
            return it;
        const Field* fd = find_field(t, interner().intern("p"), &it.off);
        if (fd && fd->ty->is_ptr()) it.fd = fd;
        return it;
    };
    It a = iter(operands[0]);
    if (!a.fd) return nullptr;
    auto pointer = [&](Expr* x, const It& i) { return field_of(x, i.off, i.fd, false, nullptr); };
    bool cmp = op == "operator==" || op == "operator!=" || op == "operator<" || op == "operator>" || op == "operator<="
        || op == "operator>=";
    auto program = [](const Entry* e) {
        auto funcs = [](const Func* f) {
            for (; f; f = f->next_overload)
                if (!f->runtime) return true;
            return false;
        };
        if (e && e->kind == EntryKind::Func) return funcs(static_cast<const Func*>(e->p));
        if (e && e->kind == EntryKind::Template)
            for (const TemplateDef* td = static_cast<const TemplateDef*>(e->p); td; td = td->next)
                if (!td->runtime || funcs(td->plain)) return true;
        return e && !e->rt;
    };
    for (StringView n : {op, cmp ? "operator==" : op, cmp ? "operator<=>" : op}) {
        u32 sym = interner().intern(n);
        const Entry* e = lookup(sym);
        if (program(e)) return nullptr;
        for (const Entry& o : directive_mates(sym, e))
            if (program(&o)) return nullptr;
    }
    auto element = [](Expr* x) {
        Type* t = Types::unqual(unref(x->ty));
        if (t->is_struct() && !t->sd->fields.empty() && t->sd->fields[0].ty->is_ptr())
            t = Types::unqual(t->sd->fields[0].ty->base);
        while (t->is_ptr()) t = Types::unqual(t->base);
        return t;
    };
    Type* el = element(operands[0]);
    if (!el->is_arith() || el->is_enum
        || (operands.size() == 2 && unref(operands[1]->ty)->is_struct() && !same_type(el, element(operands[1]))))
        for (StringView n : {op, cmp ? "operator==" : op, cmp ? "operator<=>" : op}) {
            u32 sym = interner().intern(n);
            if (auto f = befrienders_.find(plain_name(sym)); f != befrienders_.end() && el->is_struct())
                for (const StructDef* sd : f->second)
                    if (sd == el->sd || any_of(el->sd->bases, [&](const auto& b) { return b.ty->sd == sd; }))
                        return nullptr;
            if (sym < table_.size())
                for (const Entry& x : table_[sym])
                    if (program(&x)) return nullptr;
        }
    auto in_place = [&](auto step, Expr** n = nullptr) -> Expr* {
        if (!operands[0]->is_lvalue() || (unref(operands[0]->ty)->cv & Type::cv_const)) return nullptr;
        Expr *first = nullptr, *pre;
        if (n && (*n)->kind != ExprKind::Int && (has_effects(*n) || has_effects(operands[0]))) {
            Var* t = new_temp(long_type, loc);
            first = assign(var_ref(t, loc), cast(rvalue(*n), long_type));
            *n = var_ref(t, loc);
        }
        Expr* o = once_lvalue(operands[0], &pre);
        if (first) pre = comma(first, pre);
        Expr* r = step(pointer(o, a));
        if (o->xvalue) {
            Expr* c = mk(o->kind, o->ty, o->loc);
            std::memcpy(static_cast<void*>(c), static_cast<const void*>(o), sizeof(Expr));
            (o = c)->xvalue = false;
        }
        r = comma(r, o);
        r->lv_comma = true;
        if (pre) (r = comma(pre, r))->lv_comma = true;
        return r;
    };
    if (operands.size() == 1) {
        if (op == "operator*") return deref(rvalue(pointer(operands[0], a)), loc);
        if (op == "operator++" || op == "operator--")
            return in_place([&](Expr* p) { return incdec(p, op == "operator++", false, loc); });
        return nullptr;
    }
    Expr* b = operands[1];
    It i = iter(b);
    ExprKind k = ExprKind::Add;
    if (i.fd) {
        if (!same_type(Types::unqual(a.fd->ty->base), Types::unqual(i.fd->ty->base))) return nullptr;
        if (op != "operator-" && !cmp) return nullptr;
        k = op == "operator-" ? ExprKind::Sub : op == "operator==" ? ExprKind::Eq : op == "operator!=" ? ExprKind::Ne
          : op == "operator<" ? ExprKind::Lt : op == "operator>" ? ExprKind::Gt : op == "operator<=" ? ExprKind::Le
          : ExprKind::Ge;
    } else {
        Type* n = Types::unqual(unref(b->ty));
        if (!n->is_integer() || n->is_enum || n->kind == TypeKind::Bool) return nullptr;
        if (op == "operator+=" || op == "operator-=")
            return in_place([&](Expr* p) {
                return compound_assign(op == "operator+=" ? ExprKind::Add : ExprKind::Sub, p, cast(rvalue(b), long_type), loc);
            }, &b);
        if (op != "operator[]") return nullptr;
    }
    Expr *x = operands[0], *pre = nullptr;
    if (has_effects(b))
        for (Expr** e : {&x, &b}) {
            if (e == &x && !has_effects(x)) continue;
            if ((*e)->is_lvalue()) {
                Expr* p;
                *e = once_lvalue(*e, &p);
                pre = comma(pre, p);
            } else
                *e = evaluate_first(*e, &pre, loc);
        }
    Expr* pa = rvalue(pointer(x, a));
    Expr* r = i.fd ? binary(k, pa, rvalue(pointer(b, i)), loc) : deref(binary(k, pa, rvalue(b), loc), loc);
    if (pre) (r = comma(pre, r))->lv_comma = !i.fd;
    return r;
}

}
}
