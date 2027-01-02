// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

static int abi_kind(const Type* t) { return t->kind == TypeKind::Void ? 0 : t->is_float() ? 1 : t->is_scalar() ? 2 : 3; }

static bool into_ret_slot(Expr* e, Type* rt) {
    return e->kind == ExprKind::Comma && e->b->kind == ExprKind::Var && e->b->var->prvalue && rt->is_struct()
        && e->b->ty->is_struct() && e->b->ty->sd == rt->sd && (e->b->var->in_return_slot = true);
}

#if FTLC_CUDA
bool Parser::lone_math(const Func* f, bool templates) const {
    //@names-reported (a call's name compared)
    static constexpr StringView names[] = {
        "abs", "fabs", "fma", "floor", "ceil", "trunc", "round", "rint", "nearbyint", "fmax", "fmin", "copysign",
        "sqrt", "isnan", "isinf", "isfinite", "signbit", "isnormal", "fabsf", "sqrtf", "floorf", "ceilf", "fmaf",
        "fmaxf", "fminf", "roundf", "truncf"};
    //@end
    if (!std::ranges::contains(names, interner().name(f->name))) return false;
    bool own = false;
    for (; f; f = f->next_overload) {
        if (f->runtime) continue;
        if (templates && std::ranges::all_of(f->ty->params, [](const Type* t) { return t->is_arith(); })) return false;
        own = true;
    }
    return own;
}

#endif
bool Parser::is_cmath_name(StringView n) {
    //@names-reported (a call's name compared)
    static constexpr StringView names[] = {"abs", "sqrt", "exp", "log", "log10", "sin", "cos", "tan", "asin", "acos",
        "atan", "sinh", "cosh", "tanh", "pow", "atan2", "asinh", "acosh", "atanh", "proj"};
    //@end
    for (StringView x : names)
        if (n == x) return true;
    return false;
}

#if FTLC_CUDA
bool Parser::math_header() const { return (Cuda::on() && !host_file(reading_unit())) || library_header("math.h"); }

bool Parser::c_math_only(u32 sym, bool global) const {
    if (!cxx() || in_runtime()) return false;
    if (sym >= std_math_syms_.size()) std_math_syms_.resize(interner().size());
    u8& known = std_math_syms_[sym];
    if (!known) known = 1 + std_math_name(interner().name(sym));
    if (known == 1 || math_header() || global_lib_usings_.contains(sym)) return false;
    if (!global) {
        if (lib_using(sym) || lib_using(S_std)) return false;
        SmallVec<u32, 8> scopes;
        for (u32 ns = cur_ns_; ns; ns = nss_[ns].parent) scopes.push_back(ns);
        scopes.push_back(0);
        for (const auto& [depth, ns] : block_usings_) scopes.push_back(ns);
        for (usize i = 0; i < scopes.size(); ++i) {
            const u32 ns = scopes[i];
            if (using_std_ && (ns ? nss_[ns].using_std_pos != 0 : !using_std_top_.empty())) return false;
            if (ns_used_lib_at_.contains(u64(ns) << 32 | sym)) return false;
            for (usize k = 0; k < nss_[ns].usings.size(); ++k) {
                const u32 named = nss_[ns].usings[k];
                if (using_visible(nss_[ns].using_pos[k]) && !contains(scopes, named)) scopes.push_back(named);
            }
        }
    }
    return interner().name(sym) != "abs" || !library_header("stdlib.h");
}

bool Parser::c_math_at(u32 sym, usize at) const {
    const bool qualified = at && toks_[at - 1].kind == Tok::ColonColon;
    return !(qualified && at > 1 && toks_[at - 2].kind == Tok::Ident) && c_math_only(sym, qualified);
}

bool Parser::math_included() const {
    return std::ranges::any_of(library_headers(), [](const String& h) {
        return h == "math.h" || h == "cmath" || h == "complex" || h == "tgmath.h";
    });
}

#endif
namespace {

Type* Parser::own_fn_type(Func* f) {
    deduce_ret_now(f);
    settle_nx(f);
    ThinVec<Type*> vis(f->ty->params.begin() + f->hidden, f->ty->params.end());
    Type* t = func(f->ty->base, std::move(vis), f->ty->variadic);
    t->nx = f->is_noexcept;
    return t;
}

Type* Parser::wide_func_type(const Func* f, Type* t) const {
    StringView n = interner().name(f->name);
    auto has = [&](InitList<StringView> words) {
        return any_of(words, [&](StringView w) { return n.find(w) != StringView::npos; });
    };
    auto unit = [&](StringView u) { return cxx() && (n.starts_with(u) || n.ends_with(u)); };
    Type *from = int_type, *to = cxx() ? wchar_type : c_wchar_type();
    if (unit("c16")) from = ushort_type, to = char16_type;
    else if (unit("c32")) from = uint_type, to = char32_type;
    else if (unit("c8")) from = uchar_type, to = char8_type;
    else if (from == to || !(has({"wc", "ws", "wprintf"}) || n.starts_with("wmem")) || has({"wctrans"})) return t;
    auto as = [&](this auto& self, Type* x) -> Type* {
        if (Types::unqual(x) == from) return to;
        Type* b = x->kind == TypeKind::Ptr ? self(x->base) : x->base;
        return b == x->base ? x : ptr(Types::qual(b, x->pcv));
    };
    bool chars =
        from != int_type || has({"put", "chr", "memset", "tomb", "width"});
    ThinVec<Type*> ps = t->params;
    for (Type*& p : ps)
        if (chars || p->kind == TypeKind::Ptr) p = as(p);
    Type* w = func(t->base->kind == TypeKind::Ptr ? as(t->base) : t->base, std::move(ps), t->variadic);
    w->nx = t->nx;
    return w;
}

Type* Parser::visible_func_type(Func* f) {
#if FTLC_CUDA
    if (cxx() && !f->runtime && !in_pattern_) deduce_ret_now(f);
#endif
    settle_nx(f);
    bool c_library = f->runtime && !f->cls && !f->ns;
    if (f->hidden == 0) return c_library ? wide_func_type(f, f->ty) : f->ty;
    ThinVec<Type*> ps(f->ty->params.begin() + f->hidden, f->ty->params.end());
    Type* t = func(f->ty->base, std::move(ps), f->ty->variadic);
    t->nx = f->ty->nx;
    return c_library ? wide_func_type(f, t) : t;
}

Type* Parser::decayed_type(const Expr* e) {
    if (e->kind == ExprKind::FuncRef) return ptr(visible_func_type(e->fn));
    if (e->kind == ExprKind::Str && cxx()) return ptr(Types::qual(e->ty->base, Type::cv_const));
    return e->ty->kind == TypeKind::Array ? ptr(e->ty->base) : e->ty->kind == TypeKind::Func ? ptr(e->ty) : e->ty;
}

bool Parser::same_result_kind(const Type* from, const Type* to) {
    Type *a = from->base, *b = to->base;
    if (abi_kind(a) != abi_kind(b)) return false;
    return abi_kind(a) != 3 || (a->kind == TypeKind::Ref && b->kind == TypeKind::Ref) || same_type(a, b);
}

bool Parser::func_has_type(Func* f, Type* fty) {
    if (!same_signature(visible_func_type(f), fty) || (fty->nx && !f->is_noexcept)) return false;
    deduce_ret_now(f);
    return same_type(f->ty->base, fty->base);
}

String Parser::sig_key(Type* fty) {
    if (!fty->nx) return type_key(fty);
    Type plain = *fty;
    plain.nx = false;
    return type_key(&plain);
}

String Parser::wrap_key(Type* fty) {
    return sig_key(fty) + (fty->fn_const ? " const" : "") + (fty->mref == 2 ? "&&" : "") + (fty->nx ? " noexcept" : "");
}

i64 Parser::func_id(Func* f, Type* sig) {
    f = same_entity(f);
    if (!unevaluated()) f->address_used = true;
    if (!f->body && !f->runtime) {
        Vec<const Func*>& by = prog_.fn_takers[f];
        const Func* taker = fn_ == global_init_ || static_init_ ? nullptr : fn_;
        if (by.empty() || by.back() != taker) by.push_back(taker);
    }
    Func* view = f;
    if (!c_view_first_.empty())
        if (auto it = c_view_first_.find(f); it != c_view_first_.end()) f = it->second;
    i64& id = func_ids_[f];
    if (!id) {
#if FTLC_CUDA
        id = Cuda::device() && !Cuda::own_names.empty() ? program_number(f) : first_func_id + i64(func_by_id_.size());
#else
        id = first_func_id + i64(func_by_id_.size());
#endif
        func_by_id_.push_back(f);
        addr_taken_[sig_key(view != f ? visible_func_type(f) : sig)].push_back(f);
#if FTLC_CUDA
        if (Cuda::on() && launched_by_address(f)) use(f);
#endif
    }
    i64 r = id;
    if (view != f && func_ids_.try_emplace(view, r).second) addr_taken_[sig_key(sig)].push_back(view);
    return r;
}

Expr* Parser::func_address(Func* f, SrcLoc loc) {
    Type* vt = visible_func_type(f);
#if !FTLC_CUDA
    if (fn_ && !no_gt_ && (no_odr_use_fn_ == fn_ || requires_fn_ == fn_) && !func_ids_.contains(f))
        return int_lit(-1, ptr(vt), loc);
#endif
#if FTLC_CUDA
    if (fn_ && !no_gt_ && (no_odr_use_fn_ == fn_ || requires_fn_ == fn_) && !func_ids_.contains(f)) {
        const i64 next = INT64_MIN + i64(unevaluated_func_ids_.size());
        return int_lit(unevaluated_func_ids_.try_emplace(f, next).first->second, ptr(vt), loc);
    }
#endif
    if (f->runtime && !in_runtime())
        if (StringView n = interner().name(f->name); n == "setjmp" || n == "sigsetjmp")
            fatal(loc, "taking the address of '{}' (to call it through a pointer) is not supported by FTLC yet: call "
                       "it directly",
                  n);
    if (!f->body && !f->use_pos && !unevaluated()) {
        f->use_pos = u32(!in_runtime() ? user_tok_pos() : fn_ && fn_->use_pos ? fn_->use_pos : user_pos_);
        f->used_from = fn_;
    }
    i64 id = func_id(f, vt);
    {
        if ((f->attrs & FnAttr::Weak) && !f->runtime && !((!fn_ || static_init_) && f->body)) {
            Var* g = nullptr;
            for (auto& [wf, wg] : prog_.weak_addrs)
                if (wf == f) g = wg;
            if (!g) {
                g = new_global("__ftl_weak." + String(interner().name(f->name)) + "." + std::to_string(id), long_type);
                std::memcpy(g->data().data(), &id, 8);
                g->has_init = true;
                prog_.weak_addrs.push_back({f, g});
            }
            return cast(var_ref(g, loc), ptr(vt));
        }
    }
    return int_lit(id, ptr(vt), loc);
}

Func* Parser::overload_for(Func* head, Type* fty) {
    for (Func* f = head; f; f = f->next_overload)
        if (func_has_type(f, fty)) return f;
    return head;
}

Func* Parser::fn_ref_conversion(Type* ct, Type* fty) {
    instantiate_conversion(ct, fty);
    for (Func* m : method_index(ct->sd)->conversions)
        if (!m->is_explicit && m->ty->base && m->ty->base->kind == TypeKind::Ref
            && m->ty->base->base->kind == TypeKind::Func && same_or_drops_nx(m->ty->base->base, fty))
            return m;
    return nullptr;
}

Expr* Parser::bind_fn_ref(Expr* e, Type* to) {
    Type* fty = to->base;
    if (e->kind == ExprKind::Comma) return comma(e->a, bind_fn_ref(e->b, to));
    if (cxx() && e->ty->is_class())
        if (Func* m = fn_ref_conversion(e->ty, fty)) e = call_func(m, {e}, e->loc);
    Expr* p = nullptr;
    if (e->kind == ExprKind::FuncRef) {
        Func* f = target_overload(e, fty);
        p = func_address(f ? f : template_refs_.contains(e->fn) ? template_ref_for(e->fn, fty, e->loc) : e->fn, e->loc);
    } else if (e->kind == ExprKind::Deref && e->ty->kind == TypeKind::Func) {
        p = addr_of(e);
    }
    Type* from = p && p->ty->kind == TypeKind::Ptr && p->ty->base->kind == TypeKind::Func ? p->ty->base : nullptr;
    if (!from || !same_signature(from, fty) || !same_type(from->base, fty->base)) {
        Type* shown = from ? from : e->kind == ExprKind::FuncRef ? visible_func_type(e->fn) : e->ty;
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, shown}, {DiagEntity::Type, to}});
        fatal(e->loc, "invalid initialization of reference of type '{}' from expression of type '{}'",
              Types::display(to), Types::display(Types::unqual(shown)));
    }
    if (!from->nx && fty->nx)
        fatal(e->loc, "binding reference of type '{}' to '{}' discards qualifiers", Types::display(to),
              Types::display(from));
    if (p->ty->base != fty) p = un(ExprKind::Cast, ptr(fty), p);
    return un(ExprKind::Deref, fty, p);
}

Expr* Parser::template_ref(Vec<TemplateDef*> tds, SrcLoc loc) {
    Func* ph = arena().make<Func>();
    ph->name = tds[0]->name;
    ph->ty = func(void_type, {}, false);
    template_refs_[ph] = std::move(tds);
    return fn_ref(ph, loc);
}

Func* Parser::template_ref_for(Func* ph, Type* fty, SrcLoc loc, bool must) {
    if (auto it = lambda_refs_.find(ph); it != lambda_refs_.end()) {
        Func* f = nullptr;
        Vec<Type*> exact(fty->params.begin(), fty->params.end());
        Vec<Expr*> none;
        if (!fty->variadic && !exact.empty())
            softly([&] { return (f = instantiate_generic_lambda(it->second, none, loc, nullptr, nullptr, &exact)); });
        if (f) deduce_ret_now(f);
        if (f && func_has_type(f, fty)) return f;
        if (!must) return nullptr;
        fatal(loc, "no specialization of the lambda's call operator has type '{}'", Types::display(fty));
    }
    auto given = template_ref_args_.find(ph);
    if (Func* f = specialization_of_type(template_refs_[ph], fty, loc, given == template_ref_args_.end() ? nullptr : &given->second))
        return f;
    if (!must) return nullptr;
    fatal(loc, "no specialization of function template '{}' has type '{}'",
          String(interner().name(ph->name)), Types::display(fty));
}

Func* Parser::specialization_of_type(const Vec<TemplateDef*>& tds, Type* fty, SrcLoc loc, const Vec<TArg>* given) {
    Vec<Expr*> args;
    for (Type* p : fty->params) {
        Type* t = p->kind == TypeKind::Ref && p->pcv ? Types::qual(p->base, p->base->cv | p->pcv) : unref(p);
        args.push_back(un(ExprKind::Deref, t, cast(int_lit(0, long_type, loc), ptr(t))));
        args.back()->xvalue = p->kind == TypeKind::Ref && p->rref;
    }
    Vec<Func*> found;
    for (TemplateDef* td : tds) {
        Vec<TArg> bound;
        if (given) bound = *given;
        Vec<Expr*> a = args;
        Func* f = nullptr;
        if (softly([&] { return deduce(td, a, bound); })) f = instantiate_func(td, bound);
        if (!f || !func_has_type(f, fty)) {
            if (given) bound = *given;
            Type* pat = td->pattern;
            if (!pat || pat->kind != TypeKind::Func || !pat->base) continue;
            if (!deduce_funcaddr(td, fty, bound) || (td->constraints() && !check_constraints(td, bound))) continue;
            f = instantiate_func(td, bound);
        }
        if (f && func_has_type(f, fty) && !contains(found, f)) found.push_back(f);
    }
    Func* best = nullptr;
    for (Func* f : found)
        if (none_of(found, [&](Func* g) { return g != f && better_specialization(g, f); })) {
            bool equiv = false;
            if (best && best->inst_of && f->inst_of && same_pattern(best->inst_of, f->inst_of))
                subsumption_order(best->inst_of, f->inst_of, &equiv), equiv |= !best->inst_of->constraints() && !f->inst_of->constraints();
            if (best && !equiv) return nullptr;
            if (!best) best = f;
        }
    return best;
}

bool Parser::better_specialization(Func* x, Func* y) {
    if (int o = more_specialized(x, y)) return o > 0;
    TemplateDef *tx = x->inst_of, *ty = y->inst_of;
    return tx && ty && (tx->constraints() || ty->constraints()) && subsumption_order(tx, ty) == 1;
}

Func* Parser::target_overload(const Expr* e, Type* fty) {
    if (template_refs_.contains(e->fn)) return template_ref_for(e->fn, fty, e->loc, false);
    if (auto it = overload_refs_.find(e); it != overload_refs_.end()) {
        Func* best = nullptr;
        for (Func* f : it->second)
            if (func_has_type(f, fty) && (!best || better_specialization(f, best))) best = f;
        if (best) return best;
    }
    for (Func* f = e->fn; f; f = f->next_overload)
        if (func_has_type(f, fty)) return f;
    if (auto p = partial_refs_.find(e); p != partial_refs_.end())
        return specialization_of_type({e->fn->inst_of}, fty, e->loc, &p->second);
    auto it = mixed_refs_.find(e);
    return it == mixed_refs_.end() ? nullptr : specialization_of_type(it->second, fty, e->loc);
}

Func* Parser::dispatcher_for(Type* fty, bool wrapper, bool noproto) {
    String key = (wrapper ? "F:" : noproto ? "N:" : "P:") + (wrapper ? wrap_key(fty) : sig_key(fty));
    auto it = fp_dispatchers_.find(key);
    if (it != fp_dispatchers_.end()) {
        it->second.user_call |= !in_runtime();
        return it->second.fn;
    }
    u32 name = interner().intern((wrapper ? "__ftl_function_call<" : "__ftl_fnptr_call<") + sig_key(fty) + ">");
    Vec<Type*> ps;
    bool sret = fty->base->is_aggregate();
    if (sret) ps.push_back(ptr(fty->base));
    bool id_last = !wrapper && !fty->variadic && fty->params.size() < 120;
    if (!id_last) ps.push_back(long_type);
    if (wrapper) ps.push_back(ptr(void_type));
    for (Type* p : fty->params) ps.push_back(p);
    if (id_last) ps.push_back(long_type);
    Func* d = internal_func(name, fty->base, ps);
    d->ty->variadic = fty->variadic && !wrapper;
    d->hidden = sret ? 1 : 0;
    d->fp_id = u8(id_last ? ps.size() - 1 : d->hidden);
    d->dispatcher = true;
    d->wrapper_dispatch = wrapper;
    d->is_noexcept = wrapper && fty->nx;
    if (sret) d->params[0]->name = sym_ret_;
    if (d->ty->variadic) d->params.push_back(d->va = new_var(0, ptr(char_type))), d->locals.push_back(d->va);
    fp_dispatchers_[key] = {.fn = d, .fty = fty, .built_fns = SIZE_MAX, .built_cls = SIZE_MAX, .wrapper = wrapper, .noproto = noproto,
                            .user_call = !in_runtime()};
    return d;
}

Type* Parser::member_ptr_type(Type* cls, Type* member, bool const_fn) {
    Type* t = arena().make<Type>();
    if (member->kind == TypeKind::Func) {
        ThinVec<Type*> ps{ptr(cls)};
        ps.insert(ps.end(), member->params.begin(), member->params.end());
        *t = *ptr(func(member->base, std::move(ps), member->variadic));
        t->base->nx = member->nx;
        t->base->count = member->count;
    } else {
        *t = *long_type;
        t->base = member;
    }
    t->ptr_cache = nullptr;
    t->unq = t->quals = nullptr;
    t->mem_of = cls;
    if ((const_fn || member->fn_const) && cxx() && member->kind == TypeKind::Func)
        t->pcv = Type::cv_const;
    if (member->fn_vol && cxx() && member->kind == TypeKind::Func) t->pcv |= Type::cv_volatile;
    if (cxx() && member->kind == TypeKind::Func) t->mref = member->mref;
    return t;
}

Expr* Parser::builtin_member_pointer() {
    usize k = pos_;
    if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_std && toks_[k + 1].kind == Tok::ColonColon) k += 2;
    if (toks_[k].kind != Tok::Ident) return nullptr;
    const Entry* ent = lookup(toks_[k].sym);
    bool vtpl = ent && ent->kind == EntryKind::Template && is_vector_template(static_cast<TemplateDef*>(ent->p));
    bool own = ent && ent->kind == EntryKind::Type && static_cast<Type*>(ent->p)->is_owning();
    return own || vtpl ? builtin_member_pointer_of(k + 1, ent, vtpl) : nullptr;
}
Expr* Parser::builtin_member_pointer_of(usize k, const Entry* ent, bool vtpl) {
    usize lt = k;
    if (vtpl && (toks_[k].kind != Tok::Lt || !(k = angle_end(k)))) return nullptr;
    if (toks_[k].kind != Tok::ColonColon || toks_[k + 1].kind != Tok::Ident) return nullptr;
    if (toks_[k + 2].kind == Tok::LParen || toks_[k + 2].kind == Tok::ColonColon) return nullptr;
    Type* t = static_cast<Type*>(ent->p);
    if (vtpl) {
        auto* td = static_cast<TemplateDef*>(ent->p);
        Override o(pos_, lt);
        t = instantiate_class(td, template_args(td, parse_template_arg_list(td)));
    }
    u32 name = toks_[k + 1].sym;
    SrcLoc at = toks_[k + 1].loc();
    if (name == S_npos && t->is_string()) {
        pos_ = k + 2;
        Type* host = owning_host(string_type);
        i64 i = host ? static_slot(host->sd, name, false) : -1;
        Expr* v = i >= 0 ? var_ref(host->sd->statics[i].second, at) : static_member(t, name, at);
        return cast(addr_of(v), ptr(Types::qual(ulong_type, Type::cv_const)));
    }
    StringView nm = interner().name(name);
    if (nm.starts_with("__") || !owning_member_host(t, name)
        || (nm == "flip" && (!t->is_vector() || t->base->kind != TypeKind::Bool))) {
        pos_ = k + 2;
        if (sfinae_fails()) return int_lit(0, int_type, at);
        fatal(at, "no member named '{}' in '{}'", nm, Types::display(t));
    }
    Token base = toks_[k + 1];
    auto tok = [&](Tok kind) {
        Token t = base;
        t.kind = kind;
        return t;
    };
    auto ident = [&](StringView s) {
        Token t = base;
        t.kind = Tok::Ident;
        t.sym = interner().intern(s);
        return t;
    };
    Vec<Token> tk{tok(Tok::LBrack), tok(Tok::RBrack), tok(Tok::LParen), tok(Tok::KwAuto), tok(Tok::AmpAmp),
                  ident("__pm_o"), tok(Tok::Comma), tok(Tok::KwAuto), tok(Tok::AmpAmp), tok(Tok::Ellipsis),
                  ident("__pm_a"), tok(Tok::RParen), tok(Tok::LBrace), tok(Tok::KwReturn), ident("__pm_o"),
                  tok(Tok::Dot), base, tok(Tok::LParen), ident("__pm_a"), tok(Tok::Ellipsis), tok(Tok::RParen),
                  tok(Tok::Semi), tok(Tok::RBrace)};
    Expr* e = parse_synthetic(tk, false);
    pos_ = k + 2;
    return e;
}

Expr* Parser::member_pointer(SrcLoc loc) {
    usize start = pos_;
    Expr* r = member_pointer_at(loc);
    if (!r) pos_ = start;
    return r;
}
Expr* Parser::member_pointer_at(SrcLoc loc) {
    if (is(Tok::ColonColon) && peek(1).kind == Tok::Ident && peek(2).kind == Tok::ColonColon) next();
    if (!is(Tok::Ident)) return nullptr;
    usize start = pos_;
    Type* dcls = nullptr;
    if (is_ident(S_decltype) && peek(1).kind == Tok::LParen) {
        usize j = closer(pos_ + 1);
        if (toks_[j].kind == Tok::Eof || toks_[j + 1].kind != Tok::ColonColon || toks_[j + 2].kind != Tok::Ident
            || toks_[j + 3].kind == Tok::ColonColon)
            return nullptr;
        Type* t;
        {
            Override semi(toks_[j + 1].kind, Tok::Semi);
            t = decl_spec().ty;
        }
        if (pos_ != j + 1 || !t || !t->is_class()) return rewound(start);
        dcls = t;
        pos_ = j;
    }
    if (Expr* b = dcls ? nullptr : builtin_member_pointer()) return b;
    usize k = pos_ + 1;
    usize targs_at = 0;
    for (;;) {
        if (toks_[k].kind == Tok::Lt && !(k = angle_end(k))) return nullptr;
        if (toks_[k].kind != Tok::ColonColon || toks_[k + 1].kind != Tok::Ident) return nullptr;
        if (cxx() && toks_[k + 1].sym == S_operator) break;
        if (cxx() && toks_[k + 2].kind == Tok::Lt)
            if (usize e = angle_end(k + 2, true, true); e && toks_[e].kind != Tok::ColonColon) {
                targs_at = k + 2;
                break;
            }
        if (toks_[k + 2].kind != Tok::ColonColon && toks_[k + 2].kind != Tok::Lt) break;
        k += 2;
    }
    usize w = 1;
    u32 m = toks_[k + 1].sym;
    if (cxx() && m == S_operator) {
        Override at(pos_, k + 2);
        if (is_type_start(0) || is(Tok::KwBool)) {
            Type* to = conversion_type_id();
            m = conversion_name(to);
        } else if (toks_[k + 2].kind >= Tok::LParen && toks_[k + 2].kind <= Tok::Ellipsis) {
            m = operator_name();
        }
        w = pos_ - (k + 1);
        if (toks_[k + 1 + w].kind == Tok::Lt)
            if (usize e = angle_end(k + 1 + w); e && toks_[e].kind != Tok::LParen) targs_at = k + 1 + w;
    }
    if (Tok after = toks_[k + 1 + w].kind;
        after == Tok::LParen || after == Tok::LBrack || after == Tok::Dot
        || (after == Tok::Arrow && toks_[k + 2 + w].kind != Tok::Star))
        return rewound(start);
    const Entry* ce = dcls ? nullptr : lookup(peek().sym);
    if (!dcls && !ce && peek().sym != S_std) return nullptr;
    Type* cls = dcls;
    if (dcls) {
    } else if (k == pos_ + 1) {
        if (!ce || ce->kind != EntryKind::Type || !static_cast<Type*>(ce->p)->is_class()) return nullptr;
        cls = static_cast<Type*>(ce->p);
    } else {
        usize qend;
        if (int ns = qual_chain(0, &qend); ns != -1) {
            if (pos_ + qend >= k || toks_[pos_ + qend].kind != Tok::Ident) return nullptr;
            u32 cs = toks_[pos_ + qend].sym;
            ce = ns >= 0 ? lookup_in(u32(ns), cs) : lookup(cs);
            if (!ce) return nullptr;
        }
        bool named_class = ce->kind == EntryKind::Type && static_cast<Type*>(ce->p)->is_struct();
        if (!named_class && !(ce->kind == EntryKind::Template && !static_cast<TemplateDef*>(ce->p)->is_var))
            return nullptr;
        cls = type_name_before(k);
        if (pos_ != k || !cls || !cls->is_class()) return rewound(start);
        pos_ = k - 1;
    }
    if (targs_at) {
        Vec<TemplateDef*> tds;
        Vec<Type*> todo{cls};
        for (usize i = 0; i < todo.size() && tds.empty(); ++i) {
            lazy_named(todo[i]->sd, m);
            for (TemplateDef* t : todo[i]->sd->member_templates)
                if (t->name == m && !t->is_class && !t->is_ctor && !t->is_var) tds.push_back(t);
            for (const BaseSpec& b : todo[i]->sd->bases)
                if (b.ty->is_struct()) todo.push_back(b.ty);
        }
        auto gl = tds.empty() && m == S_operator_call && cls->sd->is_closure ? generic_lambdas_.find(cls->sd)
                                                                                 : generic_lambdas_.end();
        if (gl != generic_lambdas_.end()) {
            if (TemplateDef* lt = gl->second->tmpl ? gl->second->tmpl : lambda_sig_of(gl->second)) {
                pos_ = targs_at;
                Vec<TArg> given = parse_template_arg_list(lt);
                if (is(Tok::LParen)) return rewound(start);
                Vec<Expr*> none;
                Func* f = instantiate_generic_lambda(cls, none, loc, &given);
                if (auto st = lambda_self_tys_.find(f); st != lambda_self_tys_.end() && is_captureless(cls)) {
                    Vec<Type*> exact{st->second};
                    for (Type* p : own_fn_type(f)->params) exact.push_back(p);
                    Func* g = instantiate_generic_lambda(cls, none, loc, nullptr, nullptr, &exact);
                    deduce_ret_now(g);
                    use(g);
                    return func_address(g, loc);
                }
                if (!f->static_lambda && !gl->second->is_static) return member_fn_pointer(f, cls, loc);
                Type* fty = own_fn_type(f);
                return closure_to_fn_ptr(cls, fty, loc);
            }
        }
        if (tds.empty()) return rewound(start);
        pos_ = targs_at;
        Vec<TArg> bound = parse_template_arg_list(tds[0], &tds);
        if (is(Tok::LParen)) return rewound(start);
        Vec<Func*> insts;
        for (TemplateDef* td : tds) {
            bool pack = !td->params.empty() && td->params.back().is_pack;
#if FTLC_CUDA
            if ((bound.size() > td->params.size() && !pack) || !given_args_fit(td, bound)) continue;
#else
            if (bound.size() > td->params.size() && !pack) continue;
#endif
            Func* fi = nullptr;
            if (!softly([&] {
                    Vec<TArg> targs = bound.size() < td->params.size() || pack ? template_args(td, bound) : bound;
#if FTLC_CUDA
                    if (td->constraints() && !check_constraints(td, targs)) return false;
#endif
                    return (fi = instantiate_func(td, targs)) != nullptr;
                }))
                continue;
            if (fi->is_static) {
                deduce_ret_now(fi);
                use(fi);
                return func_address(fi, loc);
            }
            insts.push_back(fi);
        }
        if (!insts.empty()) {
            Expr* r = member_fn_pointer(insts[0], cls, loc);
            if (insts.size() > 1) mfp_overloads_[r] = {cls, std::move(insts)};
            return r;
        }
        StringView mn = interner().name(m);
        fatal(loc, "no member function template '{}' matches these template arguments", mn);
    }
    u32 off;
    const VBase* via = nullptr;
    if (const Field* fd = find_field(cls, m, &off, &via)) {
        if (cls->sd->bases.size() > 1)
            if (auto amb = ambiguous_field(cls, m); amb.first && ambiguous_member(cls, m, amb, loc)) {
                pos_ += 2 + w;
                return int_lit(0, int_type, loc);
            }
        pos_ += 2 + w;
        check_member_access(cls, m, loc);
        if (via) {
            find_field_nv(via->ty, m, &off);
            cls = via->ty;
        }
        for (bool down = true; down;) {
            down = false;
            for (const BaseSpec& b : cls->sd->bases) {
                u32 o;
                if (b.is_virtual || !b.ty->is_struct() || b.offset > off) continue;
                const VBase* bv = nullptr;
                if (const Field* bf = find_field(b.ty, m, &o, &bv); bf && !bv && b.offset + o == off && bf->ty == fd->ty) {
                    cls = b.ty, off = o, down = true;
                    break;
                }
            }
        }
        if (fd->bit_width && !sfinae_fails()) fatal(loc, "cannot take the address of a bit-field");
        u8 cv = u8((fd->is_const ? Type::cv_const : 0) | (fd->is_volatile ? Type::cv_volatile : 0));
        Type* mty = cv && cxx() ? Types::qual(fd->ty, cv) : fd->ty;
        return int_lit(off + 1, member_ptr_type(cls, mty), loc);
    }
    if (m == S_operator_call && cls->sd && cls->sd->is_closure) {
        auto g = generic_lambdas_.find(cls->sd);
        if (g != generic_lambdas_.end() && !g->second->tmpl && toks_[g->second->param_pos + 1].kind == Tok::Ident
            && toks_[g->second->param_pos + 1].sym == S_this) {
            pos_ += 2 + w;
            Func* ph = arena().make<Func>();
            ph->name = S_operator_call;
            ph->ty = func(void_type, {}, false);
            template_refs_[ph] = {};
            lambda_refs_[ph] = cls;
            return fn_ref(ph, loc);
        }
        if (g != generic_lambdas_.end() && !g->second->is_static) {
            pos_ += 2 + w;
            Expr* r = int_lit(0, member_ptr_type(cls, func(void_type, {}, false), false), loc);
            mfp_overloads_[r] = {cls, {}, m};
            return r;
        }
    }
    Vec<Func*> cands;
    collect_methods(cls, m, cands);
    if (cands.size() > 1 && !cls->sd->bases.empty())
        if (auto amb = ambiguous_method(cls, m, cands); amb.first && ambiguous_member(cls, m, amb, loc))
            return pos_ += 2 + w, int_lit(0, int_type, loc);
    if (!cands.empty() && cands[0]->cls && cls->sd->bases.size() > 1 && cls->sd != cands[0]->cls->sd
        && !contains(cls->sd->using_members, m))
        for (const BaseSpec& b : cls->sd->bases)
            if (b.ty->is_struct() && b.ty->sd != cands[0]->cls->sd && !is_base_of(cands[0]->cls, b.ty, nullptr)
                && ((m == S_operator_call && generic_lambdas_.contains(b.ty->sd))
                    || !member_templates_named(b.ty->sd, m).empty())
                && ambiguous_member(cls, m, {cands[0]->cls, b.ty}, loc))
                return pos_ += 2 + w, int_lit(0, int_type, loc);
    if ((dcls || w > 1) && cands.size() == 1 && cands[0]->is_static && member_templates_named(cls->sd, m).empty()) {
        pos_ += 2 + w;
        check_func_access(cls, cands[0], loc);
        deduce_ret_now(cands[0]);
        use(cands[0]);
        return func_address(cands[0], loc);
    }
    if (cands.size() == 1 && cands[0]->static_lambda) {
        pos_ += 2 + w;
        return closure_to_fn_ptr(cands[0]->cls, own_fn_type(cands[0]), loc);
    }
    erase_if(cands, [](Func* c) { return c->is_ctor; });
    Vec<Func*> all = cands;
    erase_if(cands, [](Func* c) { return c->is_static; });
    if (cands.empty() && std::ranges::all_of(all, [](const Func* f) { return f->inst_of || f->is_static; }) && cls->is_struct()) {
        auto declared_static = [&](const TemplateDef* td) {
            for (usize k = td->pos; toks_[k].kind != Tok::LParen && toks_[k].kind != Tok::Eof; ++k)
                if (toks_[k].kind == Tok::KwStatic) return true;
            return false;
        };
        Vec<TemplateDef*> tds = member_templates_named(cls->sd, m);
        if (!tds.empty() && none_of(tds, declared_static)) {
            pos_ += 2 + w;
            Expr* r = int_lit(0, member_ptr_type(cls, func(void_type, {}, false), false), loc);
            mfp_overloads_[r] = {cls, all, m};
            return r;
        }
    }
    if (cands.empty()) return rewound(start);
    pos_ += 2 + w;
    if (all.size() == 1) check_func_access(cls, cands[0], loc, cls);
    Expr* r = member_fn_pointer(cands[0], cls, loc);
    if (all.size() > 1 || !member_templates_named(cls->sd, m).empty()) {
        mfp_overloads_[r] = {cls, std::move(all)};
    } else check_func_access(cls, cands[0], loc);
    return r;
}

Expr* Parser::member_fn_pointer(Func* f, Type* cls, SrcLoc loc) {
    use(f);
    Func* target = f->is_virtual ? dispatcher_of(f) : f;
    Type* mt = member_fn_type(f, cls);
    return int_lit(func_id(target, mt->base), mt, loc);
}
Type* Parser::member_fn_type(Func* f, Type* cls) {
    Type* mft = own_fn_type(f);
    mft->fn_vol = f->vol_method;
    bool lam_const = f->cls && f->cls->sd && f->cls->sd->is_closure && !f->mutable_lambda && !f->is_static;
    Type* mt = member_ptr_type(f->cls ? f->cls : cls, mft, f->const_method || lam_const);
    mt->mref = f->ref_qual;
    return mt;
}

Expr* Parser::resolve_member_fn_pointer(Expr* e, Type* to) {
    if (mfp_overloads_.empty()) return e;
    auto it = mfp_overloads_.find(e);
    if (it == mfp_overloads_.end()) return e;
    if (!to->mem_of) {
        for (Func* s : it->second.all)
            if (s->is_static && !s->inst_of && (deduce_ret_now(s), same_or_drops_nx(s->ty, to->base))) return use(s), func_address(s, e->loc);
            else if (s->static_lambda && func_has_type(s, to->base)) return closure_to_fn_ptr(s->cls, own_fn_type(s), e->loc);
        Type* cls = it->second.cls;
        u32 name = it->second.all.empty() ? it->second.name : it->second.all[0]->method;
        Func* best = nullptr;
        for (TemplateDef* td : name && cls && cls->is_struct() ? member_templates_named(cls->sd, name) : Vec<TemplateDef*>{}) {
            Func* f = nullptr;
            softly([&] { return (f = specialization_of_type({td}, to->base, e->loc)) != nullptr; });
            if (f && (f->is_static || f->xobj) && (!best || better_specialization(f, best))) best = f;
        }
        if (best) return deduce_ret_now(best), use(best), func_address(best, e->loc);
        return e;
    }
    Func* f = member_fn_overload_for(e, to);
    return f ? member_fn_pointer(f, it->second.cls, e->loc) : e;
}

Func* Parser::member_fn_overload_for(Expr* e, Type* to) {
    if (mfp_overloads_.empty() || e->kind != ExprKind::Int || !to->mem_of || to->kind != TypeKind::Ptr
        || to->base->kind != TypeKind::Func)
        return nullptr;
    auto it = mfp_overloads_.find(e);
    if (it == mfp_overloads_.end()) return nullptr;
    Type* want = to->base;
    for (Func* f : it->second.all) {
        usize vis = f->ty->params.size() - f->hidden;
        if (f->is_static || vis + 1 != want->params.size() || f->ty->variadic != want->variadic
            || (want->nx && (settle_nx(f), !f->is_noexcept)))
            continue;
        if (((to->pcv & Type::cv_const) != 0) != f->const_method || ((to->pcv & Type::cv_volatile) != 0) != f->vol_method || to->mref != f->ref_qual)
            continue;
        bool ok = true;
        for (usize i = 0; i < vis && ok; ++i) ok = same_type_cv(f->ty->params[f->hidden + i], want->params[i + 1]);
        if (!ok) continue;
        deduce_ret_now(f);
        if (same_type(f->ty->base, want->base)) return f;
    }
    Type* cls = it->second.cls;
    u32 name = it->second.all.empty() ? it->second.name : it->second.all[0]->method;
    if (!name || !cls || !cls->is_struct()) return nullptr;
    Type* fty = func(want->base, ThinVec<Type*>(want->params.begin() + 1, want->params.end()), want->variadic);
    fty->nx = want->nx;
    Func* best = nullptr;
    for (TemplateDef* td : member_templates_named(cls->sd, name)) {
        Func* f = nullptr;
        softly([&] { return (f = specialization_of_type({td}, fty, e->loc)) != nullptr; });
        if (!f || f->is_static || ((to->pcv & Type::cv_const) != 0) != f->const_method
            || ((to->pcv & Type::cv_volatile) != 0) != f->vol_method || to->mref != f->ref_qual)
            continue;
        deduce_ret_now(f);
        if (!best || better_specialization(f, best)) best = f;
    }
    if (auto gl = cls->sd->is_closure ? generic_lambdas_.find(cls->sd) : generic_lambdas_.end();
        !best && gl != generic_lambdas_.end() && !gl->second->tmpl) {
        Vec<usize> autos;
        if (lambda_auto_params(gl->second->param_pos, autos) + 1 != want->params.size()) return nullptr;
        Vec<TArg> given;
        for (usize j : autos) given.push_back({unref(want->params[j + 1]), 0});
        Vec<Expr*> none;
        Func* f = nullptr;
        softly([&] { return (f = instantiate_generic_lambda(cls, none, e->loc, &given)) != nullptr; });
        if (!f) return nullptr;
        deduce_ret_now(f);
        ThinVec<Type*> vis(f->ty->params.begin() + f->hidden, f->ty->params.end());
        Type* ft = func(f->ty->base, std::move(vis), f->ty->variadic);
        bool cq = (to->pcv & Type::cv_const) != 0;
        if (same_type(ft, fty) && same_type(ft->base, fty->base) && cq == !f->mutable_lambda) best = f;
    }
    return best;
}

Expr* Parser::apply_member_ptr(Expr* obj, bool via_ptr, Expr* pm, SrcLoc loc) {
    Type* mt = pm->ty;
    if (!mt->mem_of && via_ptr && cxx() && mt->is_class())
        if (Func* m = operand_conversion(pm, [](Type* r) { return unref(r)->mem_of != nullptr; }))
            pm = rvalue(conversion_call(m, pm, pm->loc)), mt = pm->ty;
    if (!mt->mem_of) fatal(loc, "right operand of .* / ->* is not a pointer to member");
    Expr* op = via_ptr ? rvalue(obj) : addr_of(obj->is_lvalue() ? obj : materialize(obj));
    if (op->ty->is_class()) {
        Expr* c = user_conversion(op, ptr(mt->mem_of));
        if (!c) c = user_conversion(op, ptr(qual(mt->mem_of, Type::cv_const)));
        if (!c) fatal(loc, "->* on a class object is not supported by FTLC yet");
        op = rvalue(c);
    }
    if (op->ty->kind != TypeKind::Ptr || !op->ty->base->is_class())
        fatal(loc, "left operand of .* / ->* is not a class object or a pointer to one");
    if (op->ty->base->sd != mt->mem_of->sd) {
        if (!is_base_of(mt->mem_of, op->ty->base, nullptr))
            return soft_error(loc, "pointer to member of a class that is not the object's class or a base of it");
        if (!check_base_access(mt->mem_of, op->ty->base, loc)) return int_lit(0, int_type, loc);
        op = upcast(op, mt->mem_of);
    }
    if (mt->kind == TypeKind::Ptr) {
        bool rv = false;
        if (mt->mref && !via_ptr) ref_qual_viable({}, obj, &rv);
        bool cobj = cxx() && !(mt->pcv & Type::cv_const) && (via_ptr ? points_to_const(obj) : obj_const(obj));
        bool vobj = cxx() && !(mt->pcv & Type::cv_volatile) && (via_ptr ? points_to_vol(obj) : obj_vol(obj));
        if (vobj && !sfinae_)
            fatal(loc, "cannot call a non-volatile member function through a pointer on a volatile '{}'",
                  Types::display(mt->mem_of));
        if ((mt->mref == 2 && !rv) || (mt->mref == 1 && rv && (mt->pcv & (Type::cv_const | Type::cv_volatile)) != Type::cv_const)
            || cobj || vobj) {
            if (sfinae_) sfinae_fail_ = true;
            else if (cobj)
                fatal(loc, "cannot call a non-const member function through a pointer on a const '{}'",
                      Types::display(mt->mem_of));
            else fatal(loc, "pointer to {}-qualified member function called on an {}", mt->mref == 1 ? "&" : "&&", rv ? "rvalue" : "lvalue");
        }
        Type* bt = arena().make<Type>();
        bt->kind = TypeKind::Void;
        bt->mem_of = mt->mem_of;
        bt->base = mt->base;
        Expr* b = mk(ExprKind::Comma, bt, loc);
        b->a = cast(op, ptr(mt->mem_of));
        b->b = pm;
        return b;
    }
    Type* et = mt->base;
    if (cxx() && et->kind != TypeKind::Ref) {
        u8 q = ((via_ptr ? points_to_const(obj) : obj_const(obj)) ? Type::cv_const : 0)
            | ((via_ptr ? points_to_vol(obj) : obj_vol(obj)) ? Type::cv_volatile : 0);
        if (q) et = Types::qual(et, q);
    }
    Expr* addr = cast(bin(ExprKind::Add, ptr(char_type), cast(op, ptr(char_type)),
                          binary(ExprKind::Sub, cast(pm, long_type), int_lit(1, long_type, loc), loc)),
                      ptr(et));
    Expr* d = deref(addr, loc);
    if (cxx() && !via_ptr && et->kind != TypeKind::Ref && (obj->xvalue || is_rvalue(obj))) d->xvalue = true;
    return d;
}

Expr* Parser::member_ptr_conversion(Expr* e, Type* to) {
    Type* from_cls = e->ty->mem_of;
    Type* to_cls = to->mem_of;
    if ((e->ty->kind == TypeKind::Ptr) != (to->kind == TypeKind::Ptr)) return nullptr;
    u32 off = 0, vo = 0;
    i64 delta;
    if (is_base_of(from_cls, to_cls, &off) && !vbase_path(from_cls, to_cls, &vo)) delta = off;
    else if (is_base_of(to_cls, from_cls, &off) && !vbase_path(to_cls, from_cls, &vo)) delta = -i64(off);
    else return nullptr;
    if (to->kind == TypeKind::Ptr) {
        auto& v = mfp_bases_[sig_key(to->base)];
        String bs = sig_key(e->ty->base);
        if (none_of(v, [&](const MfpBase& b) { return b.base_sig == bs; }))
            v.push_back({bs, to_cls, from_cls});
    } else if (delta) {
        if (e->kind == ExprKind::Int) return int_lit(e->ival ? e->ival + delta : 0, to, e->loc);
        Expr* v = e;
        Expr* set = nullptr;
        if (!is_pure(e)) {
            Var* t = new_temp(to, e->loc);
            set = assign(var_ref(t, e->loc), un(ExprKind::Cast, to, e));
            v = var_ref(t, e->loc);
        }
        Expr* c = cond_of({to, bin(ExprKind::Ne, int_type, un(ExprKind::Cast, long_type, v), int_lit(0, long_type)),
            bin(ExprKind::Add, to, un(ExprKind::Cast, to, v), int_lit(delta, long_type)),
            int_lit(0, to, e->loc)}, e->loc);
        return set ? bin(ExprKind::Comma, to, set, c) : c;
    }
    if (e->kind != ExprKind::Int) return un(ExprKind::Cast, to, e);
    Expr* c = new (ast_alloc(sizeof(Expr), alignof(Expr))) Expr();
    *c = *e;
    c->ty = to;
    return c;
}

bool Parser::is_captureless(Type* t) const { return t->is_struct() && t->sd->fields.empty() && t->sd->is_closure; }

Expr* Parser::closure_as_fn_ptr(Expr* e, SrcLoc loc) {
    Type* t = unref(e->ty);
    if (!is_captureless(t) || generic_lambdas_.contains(t->sd)) return nullptr;
    Vec<Func*> ops;
    collect_methods(t, S_operator_call, ops);
    if (ops.size() != 1) return nullptr;
    Func* f = ops[0];
    Type* fty = own_fn_type(f);
    return comma(cast(e, void_type), closure_to_fn_ptr(t, fty, loc));
}

Type* Parser::closure_base_to(Type* t, Type* fty) {
    Type* found = nullptr;
    int n = 0;
    auto walk = [&](auto& self, Type* c) -> void {
        for (const BaseSpec& b : c->sd->bases) {
            if (!b.ty->is_struct() || !b.ty->sd) continue;
            if (!is_captureless(b.ty) || generic_lambdas_.contains(b.ty->sd)) {
                self(self, b.ty);
                continue;
            }
            Vec<Func*> ops;
            collect_methods(b.ty, S_operator_call, ops);
            if (ops.size() == 1 && func_has_type(ops[0], fty))
                found = b.ty, ++n;
        }
    };
    if (t->is_struct() && t->sd) walk(walk, t);
    return n == 1 ? found : nullptr;
}

Expr* Parser::closure_to_fn_ptr(Type* cls, Type* fty, SrcLoc loc) {
    String key = type_key(cls) + "|" + type_key(fty);
    Func*& t = thunks_[key];
    if (!t) {
        u32 name = interner().intern("__thunk<" + key + ">");
        bool sret = fty->base->is_aggregate();
        Vec<Type*> ps;
        if (sret) ps.push_back(ptr(fty->base));
        for (Type* p : fty->params) ps.push_back(p);
        t = internal_func(name, fty->base, ps);
        t->loc = loc;
        t->ty->nx = fty->nx;
        t->hidden = sret ? 1 : 0;
        for (usize i = 0; i < ps.size(); ++i) {
            t->params[i]->name = i == 0 && sret ? sym_ret_ : interner().intern("__a" + std::to_string(i));
            t->params[i]->loc = loc;
        }
        SavedState st = save();
        InFunc in_t(*this, t);
        ret_slot_ = sret ? t->params[0] : nullptr;
        Vec<Func*> ops;
        collect_methods(cls, S_operator_call, ops);
        if (any_of(ops, [&](Func* o) { return o->constexpr_kind == 3 && func_has_type(o, fty); })) t->constexpr_kind = 3;
#if FTLC_CUDA
        if (Cuda::device() && !ops.empty() && Cuda::runs_on_device(ops[0])) [[unlikely]]
            t->cuda_side = Cuda::DeviceSide;
#endif

        push_scope();
        Var* obj = new_temp(cls, loc);
        Vec<Expr*> args;
        for (usize i = sret ? 1 : 0; i < t->params.size(); ++i) {
            Expr* v = var_ref(t->params[i], loc);
            Type* pt = v->ty->kind == TypeKind::Ref ? v->ty : t->params[i]->ty;
            v = v->ty->kind == TypeKind::Ref ? deref(v, loc) : v;
            if (cxx() && (pt->kind == TypeKind::Ref ? pt->copy_in || pt->rref : pt->is_class())) v = as_xvalue(v);
            if (cxx() && pt->copy_in && v->kind == ExprKind::Deref) t->params[i]->prvalue = true;
            args.push_back(v);
        }
        usize tm = temps_.size();
        Expr* call = method_call(var_ref(obj, loc), S_operator_call, args, loc);
        Stmt* body = mk_stmt(StmtKind::Block, loc);
        Stmt* r = mk_stmt(StmtKind::Return, loc);
        if (sret) {
            Expr* slot = un(ExprKind::Deref, fty->base, var_ref(t->params[0], loc));
            Expr* c = is_sf(fty->base)       ? assign(slot, to_sf(call, fty->base))
                : into_ret_slot(call, fty->base) ? call
                : fty->base->is_class() ? copy_into(slot, call, loc, true)
                                        : assign(slot, call);
            body->list().push_back(expr_stmt(with_temps(tm, cast(c, void_type)), loc));
        } else if (fty->base->kind == TypeKind::Void) {
            body->list().push_back(expr_stmt(with_temps(tm, call), loc));
        } else if (fty->base->kind == TypeKind::Ref) {
            r->expr = with_temps(tm, cast(bind_reference(fty->base, call), ptr(fty->base->base)));
        } else if (temps_.size() > tm) {
            Var* rv = new_temp(fty->base, loc);
            body->list().push_back(expr_stmt(with_temps(tm, assign(var_ref(rv, loc), cast(call, fty->base))), loc));
            r->expr = var_ref(rv, loc);
        } else {
            r->expr = cast(call, fty->base);
        }
        body->list().push_back(r);
        t->body = body;
        pop_scope();
        restore(st);
    }
    return func_address(t, loc);
}

bool Parser::alias_retyped(Type* a, Type* t) {
    if (a->kind != TypeKind::Func || t->kind != TypeKind::Func) return false;
    if (!same_type(a->base, t->base)) return true;
    if (a->noproto || t->noproto) return false;
    return !same_type(a, t);
}
#if FTLC_CUDA

bool Parser::same_registers(const Type* a, const Type* b) {
    enum Class { None, Integer, Float, Memory };
    auto class_of = [](const Type* t) {
        if (t->kind == TypeKind::Void) return None;
        if (t->kind == TypeKind::Ptr || t->is_enum || t->is_integer()) return Integer;
        return t->is_float() ? Float : Memory;
    };
    auto same = [&](const Type* x, const Type* y) {
        return class_of(x) == class_of(y) && class_of(x) != Memory && x->size == y->size;
    };
    if (a->kind != TypeKind::Func || b->kind != TypeKind::Func || a->variadic != b->variadic) return false;
    if (!std::ranges::equal(a->params, b->params, same)) return false;
    const Class result = class_of(a->base), other = class_of(b->base);
    if (result == Memory || other == Memory) return false;
    if (result == None || other == None) return true;
    return result == other && (result == Integer || a->base->size == b->base->size);
}

#endif
bool Parser::scalar_signature(const Type* f) {
    auto scalar = [](Type* x) { return x->is_arith() || x->is_enum || x->kind == TypeKind::Ptr; };
    return (f->base->kind == TypeKind::Void || scalar(f->base)) && std::ranges::all_of(f->params, scalar);
}
bool Parser::alias_thunk(Func* af, Func* tf, bool any_type) {
    Type* at = af->ty;
    Type* tt = tf->ty;
    if ((!any_type && !alias_retyped(at, tt)) || af->cls || tf->cls) return false;
    if (!scalar_signature(at) || !scalar_signature(tt)) return false;
    SrcLoc loc = af->loc;
    af->params.clear();
    af->locals.clear();
    for (usize i = 0; i < at->params.size(); ++i) {
        Var* v = new_var(interner().intern("__a" + std::to_string(i)), at->params[i]);
        v->loc = loc;
        af->params.push_back(v);
        af->locals.push_back(v);
    }
    SavedState st = save();
    InFunc in_af(*this, af);
    ret_slot_ = nullptr;
    push_scope();
    Vec<Expr*> given;
    for (Var* v : af->params) given.push_back(var_ref(v, loc));
    Vec<Expr*> args = abi_args(tt->params, 0, given, loc);
    Expr* c = call(tf, args, loc);
    if (at->base->kind == TypeKind::Void) af->body = block_of({expr_stmt(c, loc), return_of(nullptr, loc)}, loc);
    else af->body = block_of({return_of(abi_result(c, at->base, loc), loc)}, loc);
    pop_scope();
    restore(st);
    return true;
}

Expr* Parser::abi_value(Expr* e, Type* to) {
    return cast((to->kind == TypeKind::Ptr) != (e->ty->kind == TypeKind::Ptr) ? cast(e, long_type) : e, to);
}
Vec<Expr*> Parser::abi_args(ListRef<Type*> ps, usize from, const Vec<Expr*>& args, SrcLoc loc) {
    Vec<Expr*> out;
    usize next[4] = {};
    for (usize i = from; i < ps.size(); ++i) {
        int c = abi_kind(ps[i]);
        usize& k = next[c];
        while (k < args.size() && abi_kind(args[k]->ty) != c) ++k;
        out.push_back(k < args.size() ? c == 3 ? cast(args[k], ps[i]) : abi_value(args[k], ps[i])
                                      : cast(int_lit(0, int_type, loc), ps[i]));
        k += k < args.size();
    }
    return out;
}
Expr* Parser::abi_result(Expr* c, Type* want, SrcLoc loc) {
    if (want->kind == TypeKind::Void) return c;
    if (abi_kind(c->ty) != abi_kind(want)) return comma(c, cast(int_lit(0, int_type, loc), want));
    return abi_kind(want) == 3 ? c : abi_value(c, want);
}

Expr* Parser::call_callable(Expr* e, Vec<Expr*>& args, SrcLoc loc) {
    if (e->ty->kind == TypeKind::Ref) e = deref(e, loc);
    if (is_function_wrapper(e->ty)) return call_function(e, args, loc);
#if FTLC_CUDA
    if (e->ty->mem_of && !in_runtime())
        return soft_error(loc, "a pointer to a member is not called by itself: write '(object.*pointer)(...)' or use "
                               "std::invoke");
#endif
    if (e->ty->kind == TypeKind::Ptr && e->ty->base->kind == TypeKind::Func)
        return call_through_pointer(rvalue(e), e->ty->base, args, loc);
    if (e->ty->is_class()) return method_call(e, S_operator_call, args, loc);
    if (e->kind == ExprKind::Deref && e->ty->kind == TypeKind::Func)
        return call_through_pointer(addr_of(e), e->ty, args, loc);
    if (e->kind == ExprKind::FuncRef) {
        Entry fake{EntryKind::Func, 1, e->fn, 0};
        return call_overload_set(&fake, args, nullptr, loc);
    }
    return soft_error(loc, "called object is not a function");
}

Expr* Parser::call_dispatcher(Func* d, Expr* fp, Vec<Expr*> a, SrcLoc loc) {
    Expr* pre = nullptr;
#if FTLC_CUDA
    if (d->fp_id > d->hidden && fn_ && !Cuda::arguments_first(a)
        && (has_effects(fp) || any_of(a, &Parser::has_effects))) {
#else
    if (d->fp_id > d->hidden && fn_ && (has_effects(fp) || any_of(a, &Parser::has_effects))) {
#endif
        Var* t = new_temp(Types::unqual(fp->ty), loc);
        pre = assign(var_ref(t, loc), fp);
        fp = var_ref(t, loc);
    }
#if FTLC_CUDA
    Expr* id = fp->kind == ExprKind::Int ? int_lit(fp->ival, long_type, loc) : cast(fp, long_type);
    a.insert(a.begin() + (d->fp_id - d->hidden), id);
#else
    a.insert(a.begin() + (d->fp_id - d->hidden), cast(fp, long_type));
#endif
    Expr* c = call_func(d, std::move(a), loc);
    if (!pre) return c;
    if (c->kind != ExprKind::Comma) {
        Expr* r = comma(pre, c);
        r->xvalue = c->xvalue;
        return r;
    }
    c->a = comma(pre, c->a);
    return c;
}

Expr* Parser::call_variadic_pointer(Expr* fp, Type* fty, const Vec<Expr*>& args, SrcLoc loc) {
    if (!fn_ || unevaluated() || !(glibc_bridge || target_loads_libraries)) return nullptr;
    auto word = [](const Type* t) { return t->is_scalar() && t->kind != TypeKind::Ref && t->size <= 8; };
    if (fty->base->kind != TypeKind::Void && !word(fty->base)) return nullptr;
    usize fixed = fty->params.size(), ints = 0;
    Vec<Expr*> given = args;
    Vec<Type*> types;
    for (usize i = 0; i < args.size(); ++i) {
        if (i >= fixed) given[i] = promote_vararg(decay(given[i]));
        types.push_back(Types::unqual(i < fixed ? fty->params[i] : given[i]->ty));
        if (!word(types[i])) return nullptr;
        if (i < fixed) {
            if (types[i]->is_ptr()) check_qual_drop(given[i], types[i]);
            check_implicit_conv(given[i], types[i]);
            ints += !types[i]->is_float();
        }
    }
    Expr* pre = nullptr;
    auto once = [&](Expr* e, Type* t) {
        Var* v = new_temp(t, loc);
        Expr* set = assign(var_ref(v, loc), cast(e, t));
        pre = pre ? comma(pre, set) : set;
        return v;
    };
    Var* f = once(fp, Types::unqual(fp->ty));
    Vec<Var*> vars;
    for (usize i = 0; i < given.size(); ++i) vars.push_back(once(given[i], types[i]));
    Vec<Expr*> here, away;
    Vec<Type*> as;
    for (usize i = 0; i <= vars.size(); ++i) {
        if (i == fixed && target_os_macos)
            for (; ints < 8; ++ints) as.push_back(long_type), away.push_back(int_lit(0, long_type, loc));
        if (i == vars.size()) break;
        Expr* v = var_ref(vars[i], loc);
        here.push_back(var_ref(vars[i], loc));
        Type* t = types[i];
        if (i >= fixed && target_os_macos && t->is_float())
            v = un(ExprKind::Deref, long_type, cast(addr_of(v), ptr(long_type))), t = long_type;
        else if (i >= fixed && target_os_macos && t->size < 8) v = cast(v, long_type), t = long_type;
        as.push_back(t), away.push_back(v);
    }
    Type* outside = func(fty->base, ThinVec<Type*>(as.begin(), as.end()), false);
    Expr* far = call_dispatcher(dispatcher_for(outside, false), var_ref(f, loc), std::move(away), loc);
    Expr* near = call_dispatcher(dispatcher_for(fty, false), var_ref(f, loc), std::move(here), loc);
    Expr* test = bin(ExprKind::Ge, int_type, cast(cast(var_ref(f, loc), long_type), ulong_type), int_lit(0x10000, ulong_type, loc));
    return comma(pre, cond_of({fty->base, test, far, near}, loc));
}

Expr* Parser::call_through_pointer(Expr* fp, Type* fty, Vec<Expr*>& args, SrcLoc loc) {
    if (!cxx() && fty->params.empty() && !fty->variadic && !args.empty() && !fty->noproto && !in_runtime())
        fatal(loc, "too many arguments to function");
    if (!cxx() && fty->params.empty() && !fty->variadic && !args.empty() && !fty->base->is_aggregate()) {
        Vec<Type*> ps;
        Vec<Expr*> a;
        for (Expr* x : args) {
            x = promote_vararg(decay(x));
            if (!x->ty->is_scalar())
                fatal(x->loc, "FTLC does not support a struct, union, long double, complex or __int128 argument through a "
                              "pointer to a function without a prototype");
            ps.push_back(x->ty->is_float() ? double_type : x->ty->is_ptr() ? ptr(void_type) : x->ty->size > 4 ? long_type : int_type);
            a.push_back(cast(x, ps.back()));
        }
        return call_dispatcher(dispatcher_for(func(fty->base, ps, false), false, true), fp, std::move(a), loc);
    }
    if (sfinae_ && cxx()) {
        bool ok = fty->variadic ? args.size() >= fty->params.size() : args.size() == fty->params.size();
        for (usize i = 0; ok && i < args.size() && i < fty->params.size(); ++i) {
            Type* p = fty->params[i];
            ok = converts(args[i], p);
            Type *ua = Types::unqual(unref(args[i]->ty)), *up = Types::unqual(unref(p));
            if (ua != up && ua->is_class() && !(up->is_class() && is_base_of(up, ua, nullptr))) {
                if (ok && p->kind == TypeKind::Ref && !p->rref && !p->copy_in
                    && !((p->base->cv | p->pcv) & Type::cv_const)) {
                    bool cobj = obj_const(args[i]);
                    static const u32 conv = interner().intern("operator ");
                    auto conv_tmpl = [&](auto& self, Type* c) -> bool {
                        if ((c->sd->lazy_members && c->sd->lazy_members->has_tmpl)
                            || (!c->sd->member_templates.empty() && !member_templates_named(c->sd, conv).empty()))
                            return true;
                        return any_of(c->sd->bases, [&](const BaseSpec& b) {
                            return b.ty && b.ty->is_class() && self(self, b.ty);
                        });
                    };
                    ok = conv_tmpl(conv_tmpl, ua);
                    auto lref_conv = [&](auto& self, Type* c) -> void {
                        for (Func* m : method_index(c->sd)->conversions) {
                            Type* r = m->ty->base;
                            ok |= !m->is_explicit && (!cobj || m->const_method) && r && r->kind == TypeKind::Ref && !r->rref
                                && !((r->base->cv | r->pcv) & Type::cv_const)
                                && (same_type(Types::unqual(r->base), up)
                                    || (up->is_class() && r->base->is_class() && is_base_of(up, r->base, nullptr)));
                        }
                        for (const BaseSpec& b : c->sd->bases)
                            if (b.ty && b.ty->is_class()) self(self, b.ty);
                    };
                    lref_conv(lref_conv, ua);
                }
                continue;
            }
            if (ok && p->kind == TypeKind::Ref && !p->rref && !p->copy_in && !(p->base->cv & Type::cv_const)
                && !(p->pcv & Type::cv_const)) {
                Type* at = unref(args[i]->ty);
#if FTLC_CUDA
                bool other = ua->is_scalar() && up->is_scalar() && !same_type(ua, up);
#endif
                ok = at->kind == TypeKind::Func
#if FTLC_CUDA
                    || (!other && (args[i]->is_lvalue() || args[i]->ty->kind == TypeKind::Ref) && !is_rvalue(args[i])
#else
                    || ((args[i]->is_lvalue() || args[i]->ty->kind == TypeKind::Ref) && !is_rvalue(args[i])
#endif
                        && !(at->cv & Type::cv_const) && !obj_const(args[i]) && !args[i]->bit_width);
            }
            if (ok && p->kind == TypeKind::Ref && !p->copy_in && !((p->base->cv | p->pcv) & Type::cv_volatile)
                && obj_vol(args[i]) && same_type(Types::unqual(unref(args[i]->ty)), Types::unqual(p->base)))
                ok = false;
        }
        if (!ok) {
            sfinae_fail_ = true;
            return int_lit(0, int_type, loc);
        }
    }
    if (args.size() < fty->params.size() || (args.size() > fty->params.size() && !fty->variadic))
        fatal(loc, "too {} arguments to function of type '{}'", args.size() < fty->params.size() ? "few" : "many",
              Types::display(fty));
    if (fty->variadic && !in_runtime())
        if (Expr* r = call_variadic_pointer(fp, fty, args, loc)) return r;
    Expr* r = call_dispatcher(dispatcher_for(fty, false), fp, args, loc);
    if (!cxx() && r->ty != fty->base && r->ty->is_ptr() && fty->base->is_ptr()) r->ty = fty->base;
    return r;
}

Type* Parser::undefined_function_wrapper(Type* arg, StringView name) {
    String key = String(name) + "<" + Types::display(arg) + ">";
    Type*& t = undefined_wrappers_[key];
    if (t) return t;
    t = arena().make<Type>();
    t->kind = TypeKind::Struct;
    t->align = 1;
    t->sd = arena().make<StructDef>();
    t->sd->name = interner().intern(key);
    return t;
}

Type* Parser::function_wrapper(Type* fty, bool move_only) {
    String key = (move_only ? "M:" : "") + wrap_key(fty);
    Type*& t = fn_wrappers_[key];
    if (t) return t;
    t = arena().make<Type>();
    t->kind = TypeKind::Struct;
    t->align = 1;
    t->sd = arena().make<StructDef>();
    t->sd->name = interner().intern((move_only ? "move_only_function<" : "function<") + wrap_key(fty) + ">");
    t->base = fty;
    fn_wrapper_types_.insert(t->sd);
    t->sd->fn_wrapper = true;
    if (move_only) {
        move_only_wrappers_.insert(t->sd);
        t->sd->sm.deleted |= SmCopyCtor | SmCopyAssign;
    }
    if (TemplateDef* base = hook_template(HookId::fn_base)) {
        Type* sig = fty;
        if (fty->fn_const || fty->mref || fty->nx) sig = func(fty->base, fty->params, fty->variadic);
        Type* bt = instantiate_class(base, {{sig, 0}});
        t->sd->bases.push_back({bt, 0});
        const Type* lay =
            bt->sd && bt->sd->complete ? bt : instantiate_class(base, {{Types::func(void_type, {}, false), 0}});
        if (!lay->sd || !lay->sd->complete) fatal("internal: std::function's library base has no layout");
        t->size = lay->size, t->align = lay->align;
    } else {
        for (auto [h, ft] :
             {Pair<HookId, Type*>{HookId::fn_id, long_type},
              {HookId::fn_obj, ptr(void_type)},
              {HookId::fn_x, ptr(void_type)}}) {
            t->sd->fields.push_back({hook(h), ft, t->size, nullptr});
            mark_member_name(t->sd->fields.back().name);
            t->size += ft->size, t->align = max(t->align, ft->align);
        }
        t->sd->dtor_checked = true;
    }
    t->sd->complete = true;
    return t;
}

bool Parser::inline_callable_now(Type* cls) {
    if (cls->is_struct() && cls->sd && cls->sd->coro_closure) return false;
    if (cls->size > 2 * target_ptr_size || cls->align > 8 || !trivial_copy_type(cls) || !trivially_destructible(cls))
        return false;
    return trait_value("is_move_constructible", {cls});
}

void Parser::check_wrapper_target(Type* wt, Expr* c, SrcLoc loc) {
    if (!cxx() || c->kind == ExprKind::FuncRef || c->kind == ExprKind::InitList
        || (c->kind == ExprKind::Int && !c->ival) || (c->ty->is_struct() && c->ty->sd == wt->sd))
        return;
    Type* a = c->is_lvalue() && !c->xvalue ? ref_cv(Types::unqual(c->ty), obj_const(c) ? Type::cv_const : 0) : c->ty;
    if (!wrapper_accepts(wt, a)) fatal(loc, "cannot convert '{}' to '{}'", Types::display(c->ty), Types::display(wt));
}

Expr* Parser::assign_function(Expr* obj, Expr* c, SrcLoc loc, Expr* made) {
    Type* wt = obj->ty;
    Type* fty = wt->base;
    if (c->kind == ExprKind::InitList && c->args().size() == 1) c = c->args()[0];
    if (c->kind == ExprKind::InitList && c->args().empty()) c = int_lit(0, long_type, loc);
    if (c->kind == ExprKind::Comma && c->ty->kind == TypeKind::Func)
        return comma(c->a, assign_function(obj, c->b, loc, made));
    if (c->kind == ExprKind::Deref && c->ty->kind == TypeKind::Func) c = addr_of(c);
    if (c->ty->is_struct() && c->ty->sd == wt->sd) return copy_into(obj, c, loc, false);
    auto ret_cv_differs = [&](Type* ft) { return ft->base->is_class() && ft->base->cv != fty->base->cv; };
#if FTLC_CUDA
    if (c->kind == ExprKind::FuncRef && !names_several(c)
#else
    if (c->kind == ExprKind::FuncRef && !c->fn->next_overload
#endif
        && (!func_has_type(overload_for(c->fn, fty), fty) || (c->fn->is_noexcept && !fty->nx)
            || ret_cv_differs(visible_func_type(overload_for(c->fn, fty)))))
        c = lib_call("__ftl_fp_wrap", {func_address(c->fn, loc)}, loc);
    else if (c->kind != ExprKind::InitList
             && ((c->kind != ExprKind::FuncRef && c->ty->kind == TypeKind::Ptr && c->ty->base->kind == TypeKind::Func
                  && !(same_signature(c->ty->base, fty) && same_type(c->ty->base->base, fty->base)
                       && c->ty->base->nx == fty->nx && !ret_cv_differs(c->ty->base)))
                 || c->ty->mem_of)) {
        if (!fn_) {
            c = lib_call("__ftl_fp_wrap", {c}, loc);
        } else {
            Expr* pre = nullptr;
            obj = bind_once(obj, pre, loc);
            Var* q = new_temp(c->ty, loc);
            Expr* k = cond_of({void_type, condition(var_ref(q, loc)),
                cast(assign_function(obj, lib_call("__ftl_fp_wrap", {var_ref(q, loc)}, loc), loc), void_type),
                cast(assign_function(obj, int_lit(0, long_type, loc), loc), void_type)}, loc);
            Expr* r = comma(assign(var_ref(q, loc), c), k);
            return comma(comma(pre, r), obj);
        }
    }
    if (static bool inner = false; !inner && fn_ && is_function_wrapper(c->ty) && c->ty->sd != wt->sd
        && move_only_wrappers_.contains(c->ty->sd) == move_only_wrappers_.contains(wt->sd)) {
        Expr* pre = nullptr;
        obj = bind_once(obj, pre, loc);
        c = bind_once(c, pre, loc);
        Expr* k = mk(ExprKind::Cond, void_type, loc);
        k->a = condition(c);
        inner = true;
        k->b = cast(assign_function(obj, c, loc), void_type);
        inner = false;
        k->c = cast(assign_function(obj, int_lit(0, long_type, loc), loc), void_type);
        return comma(comma(pre, k), obj);
    }
    Expr* id;
    Expr* ob = int_lit(0, ptr(void_type), loc);
    Expr* ox = int_lit(0, ptr(void_type), loc);
    if (c->kind == ExprKind::FuncRef) {
        Func* f = overload_for(c->fn, fty);
#if FTLC_CUDA
        if (names_several(c) && !func_has_type(f, fty))
#else
        if (c->fn->next_overload && !func_has_type(f, fty))
#endif
            fatal(loc, "no matches converting function '{}' to type '{}'", String(interner().name(c->fn->name)),
                  Types::display(wt));
        id = cast(func_address(f, loc), long_type);
    } else if (c->ty->kind == TypeKind::Ptr && c->ty->base->kind == TypeKind::Func) {
        id = cast(c, long_type);
    } else if (c->ty->is_class()) {
        Type* cls = Types::unqual(c->ty);
        bool inline_bits = inline_callable(cls);
        i64& cid = callable_ids_[cls->sd];
        if (!cid) {
            cid = 2 * i64(callable_ids_.size()) + !inline_bits;
            callables_.push_back(cls);
        }
        if (is_rvalue(c)) c->xvalue = true;
        id = int_lit(-cid, long_type, loc);
        if (inline_bits) {
            Var* tmp = new_temp(array(long_type, 2), loc);
            Expr* make = copy_into(un(ExprKind::Deref, cls, cast(addr_of(var_ref(tmp, loc)), ptr(cls))), c, loc, true);
            ob = comma(make, pun(member(var_ref(tmp, loc), 0, ptr(void_type))));
            ox = pun(member(var_ref(tmp, loc), target_ptr_size, ptr(void_type)));
        } else {
            ob = made ? comma(made, cast(addr_of(c), ptr(void_type))) : heap_copy(cls, c, loc);
        }
        auto& users = wrapper_users_[wrap_key(fty)];
        if (!contains(users, cls)) users.push_back(cls);
    } else if ((c->kind == ExprKind::Int && c->ival == 0)
               || (c->ty->is_ptr() && c->ty->base->kind == TypeKind::Void)) {
        if (has_effects(c)) return comma(c, assign_function(obj, int_lit(0, long_type, loc), loc));
        id = int_lit(0, long_type, loc);
    } else {
        fatal(loc, "cannot assign '{}' to a std::function", Types::display(c->ty));
    }
    dispatcher_for(fty, true);
    Expr* o = materialize(obj);
    Var* p = new_temp(ptr(wt), loc);
    Expr* setp = assign(var_ref(p, loc), addr_of(o));
    auto self = [&] { return un(ExprKind::Deref, wt, var_ref(p, loc)); };
    auto slot = [&](HookId h, Type* t) { return pun(member(self(), member_off(wt, h), t)); };
    Expr* seq = setp;
    Expr* drop = nullptr;
    if (!wt->sd->bases.empty()) {
        Var* nv = new_temp(ptr(void_type), loc);
        seq = comma(seq, assign(var_ref(nv, loc), ob));
        ob = var_ref(nv, loc);
        Var* old_id = new_temp(long_type, loc);
        Var* old_obj = new_temp(ptr(void_type), loc);
        seq = comma(seq, assign(var_ref(old_id, loc), slot(HookId::fn_id, long_type)));
        seq = comma(seq, assign(var_ref(old_obj, loc), slot(HookId::fn_obj, ptr(void_type))));
        Expr* id_heap_bits = bin(ExprKind::BitAnd, long_type, var_ref(old_id, loc), int_lit(INT64_MIN | 1, long_type));
        Expr* heap = bin(ExprKind::Eq, cmp_type(), id_heap_bits, int_lit(INT64_MIN | 1, long_type));
        Expr* manage =
            lib_call("__ftl_callable_manage", {var_ref(old_id, loc), var_ref(old_obj, loc), int_lit(1, int_type)}, loc);
        drop = when(heap, manage, loc);
    }
    seq = comma(seq, assign(slot(HookId::fn_obj, ptr(void_type)), ob));
    seq = comma(seq, assign(slot(HookId::fn_x, ptr(void_type)), ox));
    seq = comma(seq, assign(slot(HookId::fn_id, long_type), id));
    return comma(drop ? comma(seq, drop) : seq, self());
}

Expr* Parser::alloc_zeroed(Var* p, Type* t, SrcLoc loc) {
    if (t->align <= 16)
        return assign(
            var_ref(p, loc), cast(rt_call(HookId::rt_alloc, {int_lit(t->size ? t->size : 1, long_type)}, loc), ptr(t))
        );
    Expr* a = rt_call("aligned_alloc", {int_lit(t->align, ulong_type, loc), int_lit(t->size, ulong_type, loc)}, loc);
    return comma(
        assign(var_ref(p, loc), cast(a, ptr(t))),
        rt_call("memset", {cast(var_ref(p, loc), ptr(void_type)), int_lit(0, int_type), int_lit(t->size, long_type)}, loc)
    );
}

Expr* Parser::heap_copy(Type* cls, Expr* src, SrcLoc loc) {
    Var* p = new_temp(ptr(cls), loc);
    return comma(
        comma(alloc_zeroed(p, cls, loc), copy_into(un(ExprKind::Deref, cls, var_ref(p, loc)), src, loc, true)),
        cast(var_ref(p, loc), ptr(void_type))
    );
}

Expr* Parser::wrapper_copy_source(Type* cls, Expr* c, SrcLoc loc) {
    bool amb = false;
    Func* conv = c->ty->is_struct() && !is_function_wrapper(c->ty) && cxx() && !in_runtime()
        ? best_conversion(c, cls, false, &amb) : nullptr;
    if (!conv || amb) return c;
    bool lv = lvalue_like(c) && !c->xvalue;
    if (!wrapper_accepts(cls, lv ? ref_cv(Types::unqual(c->ty), obj_const(c) ? Type::cv_const : 0) : c->ty))
        return conversion_call(conv, c, loc);
    if (conv->const_method != obj_const(c) || conv->ref_qual == (lv ? 2 : 1)) return c;
    if (conv->inst_of)
        fatal(loc, "conversion from '{}' to '{}' is ambiguous", Types::display(c->ty), Types::display(cls));
    return conversion_call(conv, c, loc);
}

Expr* Parser::init_function(Expr* obj, Expr* c, SrcLoc loc, Expr* made) {
    if (c->ty->is_struct() && c->ty->sd == obj->ty->sd) return copy_into(obj, c, loc, true);
    check_wrapper_target(obj->ty, c, loc);
#if FTLC_CUDA
    if (trait_fn_ && fn_ == trait_fn_ && decltype_depth_ && c->ty->is_class()) {
        Func* made_by = arena().make<Func>();
        static const u32 sym = interner().intern("__ftl_trait_function");
        made_by->name = sym, made_by->ty = func(void_type, {}, false);
        return comma(call(made_by, {}, loc), obj);
    }
#endif
    Expr* o = materialize(obj);
    Var* p = new_temp(ptr(obj->ty), loc);
    Expr* setp = assign(var_ref(p, loc), addr_of(o));
    Expr* self = un(ExprKind::Deref, obj->ty, var_ref(p, loc));
    return comma(
        comma(setp, assign(pun(member(self, member_off(obj->ty, HookId::fn_id), long_type)), int_lit(0, long_type, loc))),
        assign_function(un(ExprKind::Deref, obj->ty, var_ref(p, loc)), c, loc, made)
    );
}

Expr* Parser::call_function(Expr* w, Vec<Expr*>& args, SrcLoc loc) {
    Type* fty = w->ty->base;
    if (move_only_wrappers_.contains(w->ty->sd)) {
        bool rv = false;
        ref_qual_viable({}, w, &rv);
        if ((fty->mref == 2 && !rv) || (fty->mref == 1 && rv && !fty->fn_const) || (!fty->fn_const && obj_const(w))) {
            if (sfinae_) sfinae_fail_ = true;
            else fatal(loc, "std::move_only_function called on {}", fty->mref && rv != (fty->mref == 2) ? "an object whose value category does not match its signature" : "a const object (its signature is not const)");
        }
    }
    if (sfinae_) {
        bool ok = args.size() == fty->params.size();
        for (usize i = 0; ok && i < args.size(); ++i)
            ok = softly([&] { return probe_copy_init(fty->params[i], args[i]) != nullptr; }, true);
        if (!ok) return sfinae_fail_ = true, int_lit(0, int_type, loc);
    }
    for (usize i = 0; !in_runtime() && i < args.size() && i < fty->params.size(); ++i) {
        if (fty->params[i]->is_ptr()) check_qual_drop(args[i], fty->params[i]);
        check_implicit_conv(args[i], fty->params[i]);
    }
    if (args.size() < fty->params.size() || (args.size() > fty->params.size() && !fty->variadic))
        fatal(loc, "too {} arguments to function of type '{}'", args.size() < fty->params.size() ? "few" : "many",
              Types::display(fty));
    Func* d = dispatcher_for(fty, true);
    Expr* o = materialize(w);
    Var* p = new_temp(ptr(w->ty), loc);
    Expr* setp = assign(var_ref(p, loc), addr_of(o));
    Expr* self = un(ExprKind::Deref, w->ty, var_ref(p, loc));
    Vec<Expr*> a{
        pun(member(self, member_off(w->ty, HookId::fn_id), long_type)),
        cast(addr_of(member(un(ExprKind::Deref, w->ty, var_ref(p, loc)), member_off(w->ty, HookId::fn_obj),
                            ptr(void_type))),
             ptr(void_type))
    };
    a.insert(a.end(), args.begin(), args.end());
    Expr* c = call_func(d, std::move(a), loc);
    if (c->kind != ExprKind::Comma) return comma(setp, c);
    c->a = comma(setp, c->a);
    return c;
}

bool Parser::copyable_class(Type* t) {
    while (t->kind == TypeKind::Array || t->is_vector()) t = t->base;
    if (!t->is_struct()) return true;
    if (t->sd->sm.deleted & SmCopyCtor) return false;
    bool self_ctor = false, copy_ctor = false, default_copy = false;
    for (Func* m : t->sd->methods) {
        if (!m->is_ctor || m->ty->params.size() != usize(m->hidden) + 1) continue;
        Type* p = m->ty->params[m->hidden];
        if (p->kind == TypeKind::Ref && p->base->is_struct() && p->base->sd == t->sd) {
            self_ctor = true;
            (m->defaulted ? default_copy : copy_ctor) |= !p->rref;
        }
    }
    if (self_ctor && !default_copy) return copy_ctor;
    static thread_local Vec<StructDef*> visiting;
    if (contains(visiting, t->sd)) return true;
    visiting.push_back(t->sd);
    bool ok = true;
    for (const BaseSpec& b : t->sd->bases) ok = ok && copyable_class(b.ty);
    for (const Field& f : t->sd->fields) ok = ok && (f.variant || f.ty->kind == TypeKind::Ref || copyable_class(f.ty));
    visiting.pop_back();
    return ok;
}

bool Parser::build_callable_manager() {
    if (built_callables_ == callables_.size() && callable_mgr_) return false;
    const Entry* e = hook_entry(HookId::rt_callable_manage);
    if (!e || e->kind != EntryKind::Func) return false;
    Func* d = static_cast<Func*>(e->p);
    callable_mgr_ = d;
    built_callables_ = callables_.size();
    if (d->params.size() != d->ty->params.size()) {
        d->params.clear();
        for (Type* t : d->ty->params) d->params.push_back(new_var(interner().intern("__p"), t));
    }
    SrcLoc loc{};
    Override in_d(fn_, d);
    d->locals = d->params;
    Stmt* sw = mk_stmt(StmtKind::Switch, loc);
    sw->expr = var_ref(d->params[0], loc);
    Stmt* body = mk_stmt(StmtKind::Block, loc);
    for (Type* c : callables_) {
        Stmt* cs = mk_stmt(StmtKind::Case, loc);
        cs->case_value = -callable_ids_[c->sd];
        sw->list().push_back(cs);
        body->list().push_back(cs);
        auto obj = [&] { return un(ExprKind::Deref, c, cast(var_ref(d->params[1], loc), ptr(c))); };
        auto op_is = [&](int k) {
            return bin(ExprKind::Eq, cmp_type(), var_ref(d->params[2], loc), int_lit(k, int_type, loc));
        };
        bool inl = inline_callable(c);
        Expr* clone = int_lit(0, ptr(void_type), loc);
        if (inl) {
            clone = var_ref(d->params[1], loc);
        } else if (copyable_class(c)) {
            clone = heap_copy(c, obj(), loc);
        }
        Expr* kill = int_lit(0, ptr(void_type), loc);
        if (!inl)
            kill = comma(
                comma(destroy(obj(), false), rt_call("free", {var_ref(d->params[1], loc)}, loc)),
                int_lit(0, ptr(void_type), loc)
            );
        Expr* addr = var_ref(d->params[1], loc);
        if (!inl) addr = un(ExprKind::Deref, ptr(void_type), cast(addr, ptr(ptr(void_type))));
        Expr* type = int_lit(0, ptr(void_type), loc);
        const Entry* ti = std_entry(interner().intern("type_info"));
        if (ti && ti->kind == EntryKind::Type && static_cast<Type*>(ti->p)->sd->complete) {
            Type* shown = c;
            if (c->sd->fields.size() == 1 && interner().name(c->sd->fields[0].name) == "__ftl_target")
                shown = c->sd->fields[0].ty;
            type = cast(addr_of(typeid_object(shown, loc)), ptr(void_type));
        }
        Expr* third = cond_of({ptr(void_type), op_is(3), addr, type}, loc);
        Expr* inner = cond_of({ptr(void_type), op_is(1), kill, third}, loc);
        Expr* outer = cond_of({ptr(void_type), op_is(0), clone, inner}, loc);
        body->list().push_back(return_of(outer, loc));
    }
    sw->body = body;
    Stmt* top = block_of({sw}, loc);
    top->list().push_back(return_of(int_lit(0, ptr(void_type), loc), loc));
    d->body = top;
    return true;
}

bool Parser::fp_words(const Type* t) {
    auto word = [](const Type* p) { return p->is_scalar() && p->kind != TypeKind::Ref; };
    usize ints = 0, sses = 0;
    for (const Type* p : t->params) {
        if (!word(p)) return false;
        ++(p->is_float() ? sses : ints);
    }
    return (t->base->kind == TypeKind::Void || word(t->base)) && ints <= fp_wide_ints && sses <= fp_wide_sses;
}
Expr* Parser::fp_wide_call(Expr* id, const Vec<Expr*>& args, bool sse, SrcLoc loc) {
    Func*& w = fp_wide_[sse];
    if (!w) {
        Vec<Type*> ps{long_type};
        for (usize i = 0; i < fp_wide_ints; ++i) ps.push_back(long_type);
        for (usize i = 0; i < fp_wide_sses; ++i) ps.push_back(double_type);
        w = internal_func(interner().intern(sse ? "__ftl_fnptr_wide_f" : "__ftl_fnptr_wide"),
                          sse ? double_type : long_type, ps);
        w->attrs = FnAttr::Cold;
        w->fp_wide = true;
        fp_wide_built_ = SIZE_MAX;
    }
    Expr* c = mk(ExprKind::Call, w->ty->base, loc);
    c->fn = w;
    use(w);
    c->args().push_back(id);
    usize next[2] = {0, 0};
    Vec<Expr*> ints(fp_wide_ints, nullptr), sses(fp_wide_sses, nullptr);
    for (Expr* a : args) {
        bool f = a->ty->is_float();
        (f ? sses : ints)[next[f]++] = f ? cast(a, double_type) : abi_value(a, long_type);
    }
    for (Expr*& a : ints) c->args().push_back(a ? a : int_lit(0, long_type, loc));
    for (Expr*& a : sses) c->args().push_back(a ? a : cast(int_lit(0, int_type, loc), double_type));
    return c;
}
bool Parser::loads_libraries() const {
    if (glibc_bridge || !target_loads_libraries) return glibc_bridge;
    auto f = runtime_.find("dlsym");
    return f != runtime_.end() && f->second->referenced;
}
Func* Parser::foreign_call(const Type* fty) {
    auto real = [](const Type* t) { return t->kind != TypeKind::Ref && t->is_float(); };
    if constexpr (target_os_windows) {
        String key(1, fty->base->kind == TypeKind::Void ? 'v' : !real(fty->base) ? 'i' : fty->base->size == 4 ? 'f' : 'd');
        Vec<Type*> ps{long_type};
        for (Type* p : fty->params) {
            ps.push_back(real(p) ? p : long_type);
            key += !real(p) ? 'i' : p->size == 4 ? 'f' : 'd';
        }
        Func*& f = foreign_calls_[key];
        if (!f) {
            f = internal_func(interner().intern("__ftl_foreign_call." + key), key[0] == 'i' ? long_type : fty->base, ps);
            prog_.host_names[f] = {interner().intern("*") + 1, f->name + 1, 0};
        }
        return f;
    }
    usize ints = 0, floats = 0, packed = 0;
    for (Type* p : fty->params) {
        if (real(p)) {
            ++floats;
            continue;
        }
        if (usize size = p->kind == TypeKind::Ref ? 8 : p->size; ++ints > 8 && target_os_macos) {
            packed = (packed + size - 1) / size * size;
            if (packed != 8 * (ints - 9)) return nullptr;
            packed += size;
        }
    }
    bool wide = ints > 5;
    if (floats > 8 || (wide && (ints > 15 || !(loads_libraries() || new_code_)))) return nullptr;
    return runtime_func(wide ? "__ftl_fnptr_raw_wide" : "__ftl_fnptr_raw");
}
static Type* foreign_word(Type* t) {
    return t->kind == TypeKind::Void || (t->kind != TypeKind::Ref && t->is_float()) ? t : long_type;
}
Expr* Parser::callback_address(Expr* fp, SrcLoc loc) {
    return cast(call_func(callback_converter(fp->ty->base), {cast(fp, long_type)}, loc), fp->ty);
}
Func* Parser::callback_converter(Type* fty) {
    Callbacks& c = callbacks_[sig_key(fty)];
    if (c.fn) return c.fn;
    c.fty = fty;
    c.fn = internal_func(interner().intern("__ftl_callback<" + sig_key(fty) + ">"), long_type, {long_type});
    c.fn->attrs = FnAttr::NoInline;
    if constexpr (target_has_threads) use(runtime_func("__ftl_thread_create"));
    return c.fn;
}
Func* Parser::callback_entry(Func* f) {
    Func*& address = callback_entries_[f];
    if (address) return address;
    Type* vt = visible_func_type(f);
    auto word = [](const Type* t) { return t->kind == TypeKind::Ref ? !t->copy_in : t->is_scalar() && t->size <= 8; };
    usize ints = 0;
    bool ok = !vt->variadic && !(f->cls && !f->is_static) && (f->body || !f->ty->noproto)
        && (vt->base->kind == TypeKind::Void || (vt->base->kind != TypeKind::Ref && word(vt->base)));
    for (Type* p : vt->params) {
        ok = ok && word(p);
        if (p->kind == TypeKind::Ref || !p->is_float()) ok = ok && (!target_os_macos || ++ints <= 8 || p->size == 8);
    }
    if (!ok) return nullptr;
    if (static const u32 end = interner().intern("__ftl_visitor_end"); f->runtime && f->name == end) {
        prog_.roots.push_back(f), use(f);
        address = internal_func(interner().intern("__ftl_callback_address.end"), long_type, {});
        prog_.callbacks.push_back({address, f});
        return address;
    }
    SrcLoc loc{};
    Vec<Type*> ps;
    for (Type* p : vt->params) ps.push_back(foreign_word(p));
    String n = std::to_string(callback_entries_.size());
    Func* entry = internal_func(interner().intern("__ftl_callback_entry." + n), foreign_word(vt->base), ps);
    entry->attrs = FnAttr::NoInline;
    entry->is_noexcept = entry->strict_noexcept = true;
    Override in_entry(fn_, entry);
    Vec<Expr*> a;
    for (usize i = 0; i < ps.size(); ++i) {
        Type* p = vt->params[i];
        Expr* v = var_node(entry->params[i], ps[i], loc);
        if (p->kind == TypeKind::Ref) v = un(ExprKind::Deref, p->base, cast(v, ptr(p->base)));
        else if (ps[i] == long_type) v = cast(p->size == 8 ? v : cast(v, p->size == 1 ? uchar_type : p->size == 2 ? ushort_type : uint_type), p);
        a.push_back(v);
    }
    Expr* call = call_func(f, std::move(a), loc);
    Stmt* body = block_of({expr_stmt(cast(call_func(runtime_func("__ftl_callback_enter"), {}, loc), void_type), loc)}, loc);
    if (vt->base->kind == TypeKind::Void) body->list().push_back(expr_stmt(call, loc));
    else if (Type* r = Types::unqual(vt->base); r->kind == TypeKind::Ptr && r->base->kind == TypeKind::Func && !r->mem_of)
        body->list().push_back(return_of(cast(callback_address(call, loc), long_type), loc));
    else body->list().push_back(return_of(cast(call, entry->ty->base), loc));
    entry->body = body;
    prog_.roots.push_back(entry), use(entry);
    Func* get = internal_func(interner().intern("__ftl_callback_address." + n), long_type, {});
    prog_.callbacks.push_back({get, entry});
    return callback_entries_[f] = get;
}
bool Parser::build_callbacks() {
    bool changed = false;
    for (usize k = 0; k < callbacks_.size(); ++k) {
        auto at = callbacks_.begin();
        std::advance(at, k);
        const String sk = at->first;
        Vec<Func*> fns;
        if (auto a = addr_taken_.find(sk); a != addr_taken_.end()) fns = a->second;
        for (auto& [f, ts] : fp_cast_fns_)
            if (ts.contains(sk) && func_ids_.contains(f) && !contains(fns, f)) fns.push_back(f);
        if (at->second.built == fns.size()) continue;
        at->second.built = fns.size();
        changed = true;
        sort(fns, [&](Func* a, Func* b) { return func_ids_[a] < func_ids_[b]; });
        Func* c = at->second.fn;
        SrcLoc loc{};
        Override in_c(fn_, c);
        Stmt* sw = mk_stmt(StmtKind::Switch, loc);
        sw->expr = var_node(c->params[0], long_type, loc);
        sw->body = mk_stmt(StmtKind::Block, loc);
        for (Func* f : fns) {
            Func* get = callback_entry(f);
            if (!get) continue;
            Stmt* cs = mk_stmt(StmtKind::Case, loc);
            cs->case_value = func_ids_[f];
            sw->list().push_back(cs);
            sw->body->list().push_back(cs);
            sw->body->list().push_back(return_of(call_func(get, {}, loc), loc));
        }
        c->body = block_of({expr_stmt(cast(call_func(runtime_func("__ftl_callback_prepare"),
                                {var_node(c->params[0], long_type, loc)}, loc), void_type), loc), sw,
                            return_of(call_func(runtime_func("__ftl_callback_other"),
                                {var_node(c->params[0], long_type, loc)}, loc), loc)}, loc);
    }
    return changed;
}
Expr* Parser::fp_raw_call(Func* raw, Func* in, Type* rt, SrcLoc loc, const Var* skip) {
    bool narrow = rt->is_scalar() && rt->kind != TypeKind::Ref && !rt->is_float() && rt->size <= 4;
    bool typed = !raw->runtime;
    Expr* c = mk(ExprKind::Call, narrow ? long_type : typed ? raw->ty->base : rt, loc);
    c->fn = raw;
    use(raw);
    Var* id = in->params[in->fp_id];
    c->args().push_back(var_node(id, id->ty, loc));
    for (Var* p : in->params)
        if (p != id && p != skip) {
            Expr* a = var_node(p, p->ty, loc);
            if (Type* t = Types::unqual(p->ty);
                loads_libraries() && t->kind == TypeKind::Ptr && !t->mem_of && t->base && t->base->kind == TypeKind::Func)
                a = callback_address(a, loc);
            if (typed && p->ty->kind == TypeKind::Ref) a = var_node(p, long_type, loc);
            else if (typed && !p->ty->is_float()) a = cast(a, long_type);
            c->args().push_back(a);
        }
    if (narrow) c = cast(cast(c, rt->size == 1 ? uchar_type : rt->size == 2 ? ushort_type : uint_type), rt);
    else if (typed && rt->kind != TypeKind::Void && !rt->is_float()) c = cast(c, rt);
    return c;
}
Stmt* Parser::fp_raw_test(Func* raw, Func* in, Type* rt, SrcLoc loc, const Var* skip) {
    Stmt* s = mk_stmt(StmtKind::If, loc);
    s->expr = bin(ExprKind::Ge, int_type, cast(var_node(in->params[in->fp_id], long_type, loc), ulong_type),
                  int_lit(0x10000, ulong_type, loc));
    Expr* c = fp_raw_call(raw, in, rt, loc, skip);
    Stmt* r = mk_stmt(StmtKind::Return, loc);
    if (rt->kind == TypeKind::Void) s->body = block_of({expr_stmt(c, loc), r}, loc);
    else r->expr = c, s->body = r;
    return s;
}
bool Parser::build_fp_wide() {
    if (fp_cast_fns_.empty() && fp_cast_from_.empty()) return false;
    u64 in = fp_cast_fns_.size() * 31 + fp_cast_from_.size();
    auto mix = [&](u64 v) { in = (in ^ v) * 0x100000001b3; };
    auto mix_fn = [&](Func* f) {
        mix(reinterpret_cast<uptr>(f)), mix(reinterpret_cast<uptr>(f->ty)), mix(f->ty->nx);
        mix(u64{f->body != nullptr} << 1 | func_ids_.contains(f));
    };
    for (auto& [f, ts] : fp_cast_fns_) mix_fn(f), mix(ts.size());
    for (auto& [k, ts] : fp_cast_from_) {
        mix(ts.size());
        if (auto at = addr_taken_.find(k); at != addr_taken_.end())
            for (Func* f : at->second) mix_fn(f);
    }
    if (in == fp_wide_inputs_ && fp_wide_built_ != SIZE_MAX) return false;
    fp_wide_inputs_ = in;
    auto reaches_other = [&](const String& own, const StringSet* also, const String* taken) {
        Vec<const String*> work{&own};
        UnorderedSet<StringView> seen{own};
        if (also)
            for (const String& t : *also) work.push_back(&t);
        if (taken) work.push_back(taken);
        for (usize i = 0; i < work.size(); ++i) {
            const String& k = *work[i];
            if (i > 0 && !seen.insert(k).second) continue;
            if (!k.empty() && k != own) return true;
            if (auto e = fp_cast_from_.find(k); e != fp_cast_from_.end())
                for (const String& t : e->second) work.push_back(&t);
        }
        return false;
    };
    UnorderedSet<Func*> picked;
    Vec<Func*> fns;
    usize shape = 0;
    auto consider = [&](Func* f, const String* taken) {
#if !FTLC_CUDA
        if (picked.contains(f) || !func_ids_.contains(f)) return;
#endif
#if FTLC_CUDA
        if (picked.contains(f) || !func_ids_.contains(f) || Cuda::absent_on_host(f)) return;
#endif
        if (auto at = fp_wide_reach_.find(f); at == fp_wide_reach_.end() || at->second != f->ty) {
            Type* vt = visible_func_type(f);
            if (vt->variadic || (f->cls && !f->is_static) || (f->ty->noproto && !f->body) || !fp_words(vt)) return;
            auto cf = fp_cast_fns_.find(f);
            if (!reaches_other(sig_key(vt), cf != fp_cast_fns_.end() ? &cf->second : nullptr, taken)) return;
            fp_wide_reach_[f] = f->ty;
        }
        picked.insert(f);
        fns.push_back(f);
    };
    for (auto& [f, ts] : fp_cast_fns_) consider(f, nullptr);
    for (auto& [k, ts] : fp_cast_from_)
        if (auto at = addr_taken_.find(k); at != addr_taken_.end())
            for (Func* f : at->second) consider(f, &k);
    sort(fns, [&](Func* a, Func* b) { return func_ids_[a] < func_ids_[b]; });
    fp_data_fns_.clear();
    for (Func* f : fns) {
        auto cf = fp_cast_fns_.find(f);
        bool data = (cf != fp_cast_fns_.end() && cf->second.contains(String()))
            || fp_vals_to_data_.contains(sig_key(visible_func_type(f)));
        if (data) fp_data_fns_.push_back(f);
        shape = shape * 31 + func_ids_[f] * 16 + (f->ty->params.size() << 1 | data);
    }
    bool more = fns.size() != fp_wide_fns_.size();
    fp_wide_fns_ = std::move(fns);
    if (fp_wide_built_ == shape) return more;
    fp_wide_built_ = shape;
    SrcLoc loc{};
    for (int sse = 0; sse < 2; ++sse) {
        Func* w = fp_wide_[sse];
        if (!w) continue;
        Override in_w(fn_, w);
        Stmt* sw = mk_stmt(StmtKind::Switch, loc);
        sw->expr = var_node(w->params[0], long_type, loc);
        Stmt* body = mk_stmt(StmtKind::Block, loc);
        for (Func* f : fp_wide_fns_) {
            Stmt* cs = mk_stmt(StmtKind::Case, loc);
            cs->case_value = func_ids_[f];
            sw->list().push_back(cs);
            body->list().push_back(cs);
            Vec<Expr*> a;
            usize hidden = f->hidden, nint = 0, nsse = 0;
            for (usize i = hidden; i < f->ty->params.size(); ++i) {
                bool fl = f->ty->params[i]->is_float();
                usize k = fl ? nsse++ : nint++;
                Type* p = f->ty->params[i];
                a.push_back(k < (fl ? fp_wide_sses : fp_wide_ints)
                                ? abi_value(var_ref(w->params[1 + (fl ? fp_wide_ints : 0) + k], loc), p)
                                : cast(int_lit(0, int_type, loc), p));
            }
            body->list().push_back(return_of(abi_result(call_func(f, a, loc), w->ty->base, loc), loc));
        }
        sw->body = body;
        Stmt* outer = block_of({sw}, loc);
        outer->list().push_back(return_of(cast(int_lit(0, int_type, loc), w->ty->base), loc));
        w->body = outer;
    }
    return true;
}

bool Parser::fp_served(Type* from, Type* to) {
    if (from->variadic || to->variadic) return false;
    bool ok = from->params.size() == to->params.size() && same_result_kind(from, to);
    for (usize i = 0; ok && i < from->params.size(); ++i)
        ok = abi_kind(from->params[i]) != 3 && abi_kind(from->params[i]) == abi_kind(to->params[i]);
    return ok || (fp_words(from) && fp_words(to));
}

void Parser::warn_fp_casts() {
    for (FpCastSite& s : fp_cast_sites_) {
        String tk = sig_key(s.to);
        auto d = fp_dispatchers_.find("P:" + tk);
        if (s.from) {
            String fk = sig_key(s.from);
            auto at = addr_taken_.find(fk);
            if (d == fp_dispatchers_.end() || !d->second.user_call || at == addr_taken_.end()) continue;
            if (any_of(fp_cast_fns_, [&](const auto& c) { return c.second.contains(fk); })) continue;
            auto g = find_if(at->second, [&](Func* f) {
                Type* vt = visible_func_type(f);
                return func_ids_.contains(f) && (!f->cls || f->is_static) && sig_key(vt) != tk && !fp_served(vt, s.to);
            });
            if (g == at->second.end()) continue;
            diag_note("FTLC calls through a pointer of another function type only when both signatures are scalar: "
                      "at most six integer and eight floating-point arguments, not variadic");
            warning(Warn::FunctionPointerCast, s.loc,
                    "a call through this pointer does not reach '{}' (or another function of type '{}') in FTLC and "
                    "returns 0",
                    String(interner().name((*g)->name)), Types::display(s.from));
            continue;
        }
        if (!s.fn) s.fn = func_of_id(s.id);
        if (d == fp_dispatchers_.end() || !d->second.user_call || !s.fn || !func_ids_.contains(s.fn)
            || any_of(func_ids_, [&](const auto& g) {
                   return g.first->name == s.fn->name && sig_key(visible_func_type(g.first)) == tk;
               }))
            continue;
        diag_note("FTLC calls through a pointer of another function type only when both signatures are scalar: "
                  "at most six integer and eight floating-point arguments, not variadic");
        warning(Warn::FunctionPointerCast, s.loc,
                "a call through this pointer does not reach '{}' in FTLC and returns 0",
                String(interner().name(s.fn->name)));
    }
}

bool Parser::build_fn_dispatchers() {
    bool changed = build_callable_manager();
#if FTLC_CUDA
#else
    auto bare = [&](Type* t) {
#endif
#if FTLC_CUDA
    auto without_cv = [](String k) {
#else
        Override c_enums(c_enum_keys_, true);
        String k = sig_key(t);
#endif
        for (const char* cv : {"~kv", "~k", "~v"})
            for (usize a; (a = k.find(cv)) != String::npos;) k.erase(a, std::strlen(cv));
        for (usize a = 0; (a = k.find("__anon_struct@", a)) != String::npos; ++a)
            if (usize b = k.find_first_not_of("0123456789", a + 14); b != String::npos && k[b] == '*') k.erase(a + 13, b - a - 13);
        return k;
    };
#if FTLC_CUDA
    auto bare = [&](Type* t) {
        Override c_enums(c_enum_keys_, true);
        return without_cv(sig_key(t));
    };
#endif
    UnorderedMap<String, Vec<String>> by_bare;
    UnorderedMap<Type*, String> vt_keys;
    auto vt_key = [&](Type* vt) -> const String& {
        auto [it, fresh] = vt_keys.try_emplace(vt);
        if (fresh) it->second = sig_key(vt);
        return it->second;
    };
    if (unit_langs_)
        for (auto& [k, fs] : addr_taken_)
            if (auto f = find_if(fs, [](Func* f) { return !f->cls || f->is_static; }); f != fs.end())
                by_bare[bare(visible_func_type(*f))].push_back(k);
    if (peek().kind == Tok::Eof) changed |= build_fp_wide();
    changed |= build_callbacks();
    bool cands_checked = false;
#if FTLC_CUDA
    auto of_both_languages = [&](StringSet keys) {
        if (unit_langs_)
            for (const String& k : Vec<String>(keys.begin(), keys.end())) keys.insert(without_cv(k));
        return keys;
    };
#endif
    auto data_sigs = fp_to_data_ ? fp_cast_from_.find(String()) : fp_cast_from_.end();
#if FTLC_CUDA
    const StringSet open_keys = of_both_languages(fp_open_), raw_keys = of_both_languages(fp_raw_),
                    data_keys = data_sigs != fp_cast_from_.end() ? of_both_languages(data_sigs->second) : StringSet();
#endif
    for (auto& [key, info] : fp_dispatchers_) {
        auto plain = [&] {
            Type t = *info.fty;
            if (info.wrapper) t.fn_const = false, t.mref = 0;
            return t;
        };
        if (info.sk.empty()) {
            Type t = plain();
            info.sk = sig_key(&t);
        }
#if FTLC_CUDA
        if (unit_langs_ && info.c_key.empty()) {
            Type c_view = plain();
            info.c_key = bare(&c_view);
        }
#endif
        const String& sk = info.sk;
#if !FTLC_CUDA
        bool open = info.noproto || (!info.wrapper && !info.fty->variadic && fp_open_.contains(sk));
#endif
#if FTLC_CUDA
        auto among = [&](const StringSet& keys) {
            return keys.contains(sk) || (unit_langs_ && keys.contains(info.c_key));
        };
        bool open = info.noproto || (!info.wrapper && !info.fty->variadic && among(open_keys));
        bool data_in = !info.wrapper && among(data_keys);
#else
        bool data_in = !info.wrapper && data_sigs != fp_cast_from_.end() && data_sigs->second.contains(sk);
#endif
        if (open) {
            if (fp_cands_.size() != func_by_id_.size()) {
                usize from = fp_cands_.size();
                fp_cands_.resize(func_by_id_.size(), {});
                for (usize k = from; k < fp_cands_.size(); ++k) fp_cands_[k].f = func_by_id_[k];
                cands_checked = false;
            }
            if (!cands_checked)
                for (FpCand& c : fp_cands_)
                    if (c.ty != c.f->ty) fp_cands_epoch_ += c.ty != nullptr, c.vt = visible_func_type(c.f), c.ty = c.f->ty;
            cands_checked = true;
            if (info.open_epoch != fp_cands_epoch_) info.open_fns.clear(), info.open_scanned = 0, info.open_epoch = fp_cands_epoch_;
            for (; info.open_scanned < fp_cands_.size(); ++info.open_scanned) {
                Func* f = fp_cands_[info.open_scanned].f;
                Type* vt = fp_cands_[info.open_scanned].vt;
                if (vt->variadic || (f->cls && !f->is_static)) continue;
                usize n = vt->params.size(), m = info.fty->params.size();
                bool ok = (info.noproto ? f->ty->params.size() == n : n == m)
                    && same_result_kind(vt, info.fty);
                for (usize i = 0; ok && i < n; ++i)
                    ok = abi_kind(vt->params[i]) != 3 && (i >= m || abi_kind(vt->params[i]) == abi_kind(info.fty->params[i]));
                if (!ok && !info.noproto) ok = vt_key(vt) == sk;
                if (ok) info.open_fns.push_back(f);
            }
            if (auto at = addr_taken_.find(sk); at != addr_taken_.end())
                for (Func* f : at->second) {
                    auto first = c_view_first_.find(f);
                    if (first != c_view_first_.end() ? !contains(info.open_fns, first->second) : f->cls && !f->is_static)
                        if (!contains(info.open_fns, f)) info.open_fns.push_back(f);
                }
        }
        Vec<Func*> with_bases;
        UnorderedMap<Func*, Vec<Type*>> via_base;
        if (auto mb = mfp_bases_.find(sk); !open && mb != mfp_bases_.end()) {
            with_bases = addr_taken_[sk];
            Vec<Pair<const MfpBase*, Vec<Type*>>> steps;
            for (const MfpBase& b : mb->second) steps.push_back({&b, {b.base}});
            for (usize w = 0; w < steps.size(); ++w) {
                const MfpBase& b = *steps[w].first;
                for (Func* f : addr_taken_[b.base_sig])
                    if (!via_base.contains(f)) {
                        via_base[f] = steps[w].second;
                        with_bases.push_back(f);
                    }
                if (auto nb = mfp_bases_.find(b.base_sig); nb != mfp_bases_.end())
                    for (const MfpBase& c : nb->second)
                        if (c.base_sig != sk && none_of(steps, [&](const auto& s) { return s.first->base_sig == c.base_sig; })) {
                            Vec<Type*> path = steps[w].second;
                            path.push_back(c.base);
                            steps.push_back({&c, std::move(path)});
                        }
            }
        }
        Vec<Func*> merged;
        if (unit_langs_ && !open && via_base.empty()) {
#if !FTLC_CUDA
            if (info.c_key.empty()) {
                Type c_view = plain();
                info.c_key = bare(&c_view);
            }
#endif
            if (auto it = by_bare.find(info.c_key); it != by_bare.end())
                for (const String& k : it->second)
                    if (k != sk)
                        for (Func* f : addr_taken_[k])
                            if (!contains(merged, f)) merged.push_back(f);
            if (!merged.empty())
                for (Func* f : addr_taken_[sk])
                    if (!contains(merged, f)) merged.push_back(f);
        }
        auto& fns = !merged.empty() ? merged : open ? info.open_fns : !via_base.empty() ? with_bases : addr_taken_[sk];
        auto this_to = [&](Expr* v, Type* cls) {
            u32 off = 0;
            if (Type* b = v->ty->base; b->is_class() && b->sd != cls->sd && is_base_of(b, cls, &off))
                return cast(bin(ExprKind::Sub, ptr(char_type), cast(v, ptr(char_type)), int_lit(off, long_type)), ptr(cls));
            return upcast(v, cls);
        };
        auto& cls = wrapper_users_[info.wrapper ? wrap_key(info.fty) : sk];
#if !FTLC_CUDA
        bool from_data = asm_code_addrs_ || loads_libraries() || fp_raw_.contains(sk);
#endif
#if FTLC_CUDA
        bool from_data = asm_code_addrs_ || loads_libraries() || among(raw_keys);
#endif
        bool data_other = data_in && any_of(fp_data_fns_, [&](Func* f) { return vt_key(visible_func_type(f)) != sk; });
        usize to_wide = open ? !fp_wide_fns_.empty() : data_other ? 2 + fp_data_fns_.size() : 0;
        if (info.built_fns == fns.size() && info.built_cls == cls.size() && info.built_raw == from_data
            && info.built_wide == to_wide)
            continue;
        bool data_arms = data_other && !info.fty->variadic && !info.wrapper && fp_words(info.fty);
        Vec<Func*> ext;
        const Vec<Func*>* all = &fns;
        if (data_arms) {
            ext = fns;
            for (Func* f : fp_data_fns_)
                if (Type* vt = visible_func_type(f); vt_key(vt) != sk && vt->params.size() == info.fty->params.size())
                    ext.push_back(f);
            all = &ext;
        }
#if FTLC_CUDA
        if (Cuda::on()) [[unlikely]] {
            if (all != &ext) ext = *all, all = &ext;
            erase_if(ext, [&](Func* f) { return not_in_this_pass(f); });
        }
#endif
        info.built_wide = to_wide;
        info.built_fns = fns.size();
        info.built_cls = cls.size();
        info.built_raw = from_data;
        changed = true;
        Func* d = info.fn;
        SrcLoc loc{};
        Override in_d(fn_, d);
        Override keep_ret(ret_slot_, ret_slot_);
        d->locals.resize(d->params.size());
        bool sret = info.fty->base->is_aggregate();
        bool id_last = d->fp_id > d->hidden;
        usize first = (sret ? 1 : 0) + (info.wrapper ? 2 : !id_last);
        usize args_end = id_last ? d->fp_id : d->params.size();
        Var* idv = d->params[d->fp_id];
        Stmt* sw = mk_stmt(StmtKind::Switch, loc);
        Expr* id_e = var_node(idv, long_type, loc);
        sw->expr = id_e;
        Stmt* body = mk_stmt(StmtKind::Block, loc);
        auto add_case = [&](i64 v) {
            Stmt* cs = mk_stmt(StmtKind::Case, loc);
            cs->case_value = v;
            sw->list().push_back(cs);
            body->list().push_back(cs);
        };
        usize tm0 = temps_.size();
        auto finish = [&](Expr* c, i64 case_value) {
            add_case(case_value);
            Stmt* r = mk_stmt(StmtKind::Return, loc);
            if (temps_.size() > tm0) {
                if (sret || info.fty->base->kind == TypeKind::Void) {
                } else {
                    Type* vt = info.fty->base->kind == TypeKind::Ref ? ptr(info.fty->base->base) : info.fty->base;
                    Var* rv = new_temp(vt, loc);
                    body->list().push_back(expr_stmt(
                        assign(var_ref(rv, loc), info.fty->base->kind == TypeKind::Ref ? addr_of(c) : cast(c, vt)), loc));
                    if (Expr* t = flush_temps(tm0)) body->list().push_back(expr_stmt(t, loc));
                    temps_.resize(tm0);
                    r->expr = var_ref(rv, loc);
                    body->list().push_back(r);
                    return;
                }
            }
            if (sret) {
                Expr* slot = un(ExprKind::Deref, info.fty->base, var_node(d->params[0], d->params[0]->ty, loc));
                Vec<Expr*> from{c};
                if (Type* rt = info.fty->base;
                    rt->is_class() && !is_rt_scalar(rt) && !(c->ty->is_class() && c->ty->sd == rt->sd))
                    c = construct(info.fty->base, slot, from, loc, InitKind::Copy), slot = nullptr;
                else if (into_ret_slot(c, info.fty->base)) slot = nullptr;
                if (!slot) body->list().push_back(expr_stmt(c, loc));
                else body->list().push_back(expr_stmt(
                    cast(is_sf(info.fty->base)       ? assign(slot, to_sf(c, info.fty->base))
                         : info.fty->base->is_class() ? copy_into(slot, c, loc, true)
                                                      : assign(slot, c),
                         void_type),
                    loc
                ));
            } else if (info.fty->base->kind == TypeKind::Void) {
                body->list().push_back(expr_stmt(c, loc));
            } else if (info.fty->base->kind == TypeKind::Ref) {
                r->expr = addr_of(c);
            } else {
                r->expr = cast(c, info.fty->base);
            }
            if (temps_.size() > tm0) {
                if (Expr* t = flush_temps(tm0)) body->list().push_back(expr_stmt(t, loc));
                temps_.resize(tm0);
            }
            body->list().push_back(r);
        };
        auto make_args = [&] {
            Vec<Expr*> args;
            for (usize i = first; i < args_end; ++i) {
                Expr* a = var_ref(d->params[i], loc);
                Type* pt = d->params[i]->ty;
                args.push_back(pt->kind != TypeKind::Ref || pt->copy_in || pt->rref ? as_xvalue(a) : a);
            }
            return args;
        };
        constexpr usize fp_table_min = 5;
        Func* raw_fn = nullptr;
        bool table = false;
        if ((!info.wrapper || loads_libraries()) && !sret && !info.fty->variadic && info.fty->base->kind != TypeKind::Ref) {
            auto word = [](Type* t) { return t->kind == TypeKind::Ref ? !t->copy_in : t->is_scalar() && t->size <= 8; };
            bool raw = info.fty->base->kind == TypeKind::Void || word(info.fty->base);
            int ints = 0, floats = 0;
            for (Type* p : info.fty->params) {
                raw &= word(p);
                ++(p->kind != TypeKind::Ref && p->is_float() ? floats : ints);
            }
            if (raw && from_data) raw_fn = foreign_call(info.fty);
            raw &= ints <= 5 && floats <= 8;
            i64 span = 0;
            for (Func* f : *all) span = max(span, func_ids_[f]);
            table = raw && !info.wrapper && all->size() >= fp_table_min && usize(span) <= 32 * all->size() + 256;
        }
        d->rare.own().fp_table.clear();
        auto unknown = [](const Func* f) { return !f->body && f->ty->noproto; };
#if FTLC_CUDA
        auto other_type = [&](Func* f) {
            if (info.fty->variadic || (f->cls && !f->is_static)) return false;
            if (!open && !data_arms && merged.empty()) return false;
            return info.noproto || vt_key(visible_func_type(f)) != sk;
#else
        auto other_type = [&](Func* f) {
            return (open || data_arms) && !(f->cls && !f->is_static) && (info.noproto || vt_key(visible_func_type(f)) != sk);
#endif
        };
        auto fitted = [&](Func* f, Vec<Expr*> a) {
            Expr* c = call_func(f, unknown(f) ? std::move(a) : abi_args(f->ty->params, f->hidden, a, loc), loc);
            Type* want = info.fty->base;
            if (want->kind == TypeKind::Ref && f->ty->base->kind == TypeKind::Ref)
                return un(ExprKind::Deref, want->base, cast(addr_of(c), ptr(want->base)));
            return abi_result(c, want, loc);
        };
        auto target_call = [&](Func* f, Func* in, bool convert) {
            if (convert) {
                Vec<Expr*> a;
                for (usize i = first; i < args_end; ++i) a.push_back(var_ref(in->params[i], loc));
                return fitted(f, std::move(a));
            }
            Expr* c = mk(ExprKind::Call, f->ty->base, loc);
            c->fn = f;
            use(f);
            for (usize i = first; i < args_end; ++i) {
                Expr* v = var_node(in->params[i], in->params[i]->ty, loc);
                if (i == first && !via_base.empty())
                    if (auto vb = via_base.find(f); vb != via_base.end())
                        for (Type* b : vb->second) v = this_to(v, b);
                c->args().push_back(v);
            }
            return c;
        };
        auto returned = [&](Stmt* to, Expr* c) {
            Stmt* r = mk_stmt(StmtKind::Return, loc);
            if (info.fty->base->kind == TypeKind::Void) to->list().push_back(expr_stmt(c, loc));
            else r->expr = c;
            to->list().push_back(r);
        };
        bool wide = (open || (data_other && info.fty->variadic)) && !info.noproto && !info.wrapper && !(open ? fp_wide_fns_ : fp_data_fns_).empty()
            && fp_words(info.fty);
        auto real_address = [&](Stmt* to) {
            if (raw_fn) to->list().push_back(fp_raw_test(raw_fn, fn_, info.fty->base, loc,
                                                         info.wrapper ? fn_->params[first - 1] : nullptr));
            else if (loads_libraries())
                to->list().push_back(expr_stmt(cast(call_func(runtime_func("__ftl_foreign_bad_call"),
                    {var_node(fn_->params[d->fp_id], long_type, loc)}, loc), void_type), loc));
        };
        auto no_function = [&](Stmt* to) {
#if FTLC_CUDA
            if (!info.wrapper && !Cuda::device()) {
#else
            if (!info.wrapper) {
#endif
                Stmt* null = mk_stmt(StmtKind::If, loc);
                null->expr = bin(ExprKind::Eq, int_type, cast(var_node(fn_->params[d->fp_id], long_type, loc), long_type),
                                 int_lit(0, long_type, loc));
                null->body = expr_stmt(call_func(runtime_func("__ftl_null_call"), {}, loc), loc);
                to->list().push_back(null);
            }
            if (raw_fn && !wide && !info.wrapper && !target_os_windows)
                return returned(to, fp_raw_call(raw_fn, fn_, info.fty->base, loc));
            if (!info.wrapper) real_address(to);
            if (wide) {
                Vec<Expr*> a;
                for (usize i = first; i < args_end; ++i) a.push_back(var_ref(fn_->params[i], loc));
                if (open)
                    return returned(to, abi_result(fp_wide_call(var_node(fn_->params[d->fp_id], long_type, loc), a,
                                                                info.fty->base->is_float(), loc),
                                                   info.fty->base, loc));
                Stmt* sw = mk_stmt(StmtKind::Switch, loc);
                sw->expr = var_node(fn_->params[d->fp_id], long_type, loc);
                sw->body = mk_stmt(StmtKind::Block, loc);
                for (Func* f : fp_data_fns_) {
                    if (vt_key(visible_func_type(f)) == sk) continue;
                    Stmt* cs = mk_stmt(StmtKind::Case, loc);
                    cs->case_value = func_ids_[f];
                    sw->list().push_back(cs);
                    sw->body->list().push_back(cs);
                    Vec<Expr*> fa;
                    usize end = fn_->params.size() - d->ty->variadic;
                    for (usize i = first; i < end; ++i) fa.push_back(var_ref(fn_->params[i], loc));
                    for (usize k = end - first; d->ty->variadic && k + f->hidden < f->ty->params.size(); ++k) {
                        Type* lt = f->ty->params[f->hidden + k]->is_float() ? double_type : long_type;
                        Expr* at = bin(ExprKind::Add, ptr(char_type), var_ref(fn_->params.back(), loc),
                                       int_lit(i64(8 * (k - (end - first))), long_type, loc));
                        fa.push_back(un(ExprKind::Deref, lt, cast(at, ptr(lt))));
                    }
                    returned(sw->body, fitted(f, std::move(fa)));
                }
                to->list().push_back(sw);
            }
            if (info.fty->base->kind == TypeKind::Void || sret) return;
            Expr* zero = info.fty->base->kind == TypeKind::Ref ? int_lit(0, ptr(info.fty->base->base), loc)
                                                               : cast(int_lit(0, int_type, loc), info.fty->base);
            to->list().push_back(return_of(zero, loc));
        };
        auto arm_of = [&](Func* f) {
            Func*& t = info.thunks[f];
            u8 mode = u8(1 + wide + 2 * (raw_fn != nullptr));
            if (t && (f || info.null_arm_mode == mode)) return t;
            if (!f) info.null_arm_mode = mode;
            bool convert = f && (unknown(f) || other_type(f));
            t = arena().make<Func>();
            t->name = interner().intern(String(interner().name(f ? f->name : d->name)) + ".fnptr."
                                        + std::to_string(info.thunks.size()));
            t->ty = d->ty;
            t->fp_thunk = true;
            t->fp_id = d->fp_id;
            for (Var* p : d->params) {
                t->params.push_back(new_var(0, p->ty));
                t->locals.push_back(t->params.back());
            }
            fn_ = t;
            Stmt* b = mk_stmt(StmtKind::Block, loc);
            if (f) returned(b, target_call(f, t, convert));
            else no_function(b);
            t->body = b;
            fn_ = d;
            prog_.funcs.push_back(t);
            return t;
        };
        if (table) d->rare.own().fp_table.push_back({0, arm_of(nullptr)});
        for (Func* f : *all) {
            if (table && (open || data_arms || cxx() || f->ty->params.size() - f->hidden == args_end - first)) {
                Func* t = arm_of(f);
                Expr* c = mk(ExprKind::Call, info.fty->base, loc);
                c->fn = t;
                for (Var* p : d->params) c->args().push_back(var_node(p, p->ty, loc));
                add_case(func_ids_[f]);
                returned(body, c);
                d->rare.own().fp_table.push_back({func_ids_[f], t});
                continue;
            }
            if (unknown(f) || other_type(f)) {
                finish(fitted(f, make_args()), func_ids_[f]);
                continue;
            }
            if (!cxx() && !info.wrapper && !info.fty->variadic
                && f->ty->params.size() - f->hidden != args_end - first)
                continue;
            if (!info.wrapper) {
                Expr* c = mk(ExprKind::Call, sret ? void_type : f->ty->base, loc);
                c->fn = f;
                use(f);
                if (sret) c->args().push_back(var_node(d->params[0], d->params[0]->ty, loc));
                for (usize i = first; i < args_end; ++i) {
                    Expr* v = var_node(d->params[i], d->params[i]->ty, loc);
                    if (i == first && !via_base.empty())
                        if (auto vb = via_base.find(f); vb != via_base.end())
                            for (Type* b : vb->second) v = this_to(v, b);
                    c->args().push_back(v);
                }
                add_case(func_ids_[f]);
                Stmt* r = mk_stmt(StmtKind::Return, loc);
                if (sret || f->ty->base->kind == TypeKind::Void) body->list().push_back(expr_stmt(c, loc));
                else r->expr = c;
                body->list().push_back(r);
                continue;
            }
            Vec<Expr*> a = make_args();
            finish(call_func(f, std::move(a), loc), func_ids_[f]);
        }
        if (info.wrapper) {
            for (Type* c : cls) {
                Expr* obj_e = var_ref(d->params[first - 1], loc);
                if (!inline_callable(c)) obj_e = un(ExprKind::Deref, ptr(void_type), cast(obj_e, ptr(ptr(void_type))));
                Vec<Expr*> a = make_args();
                Type* oc = info.fty->fn_const ? Types::qual(c, c->cv | Type::cv_const) : c;
                Expr* obj = un(ExprKind::Deref, oc, cast(obj_e, ptr(oc)));
                if (info.fty->mref == 2) obj = as_xvalue(obj);
                finish(
                    is_function_wrapper(c) ? call_function(obj, a, loc)
                                           : method_call(obj, S_operator_call, a, loc),
                    -callable_ids_[c->sd]
                );
            }
        }
        sw->body = body;
        Stmt* outer = block_of({sw}, loc);
        if (info.wrapper) real_address(outer);
        if (info.wrapper)
            outer->list().push_back(
                expr_stmt(cast(lib_call(HookId::lib_throw_bad_function_call, {}, loc), void_type), loc)
            );
        no_function(outer);
        d->body = outer;
    }
    return changed;
}

}
}
