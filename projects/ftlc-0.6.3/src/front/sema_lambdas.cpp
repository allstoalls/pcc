// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

#if FTLC_CUDA
#include "cuda/front/cuda.h"

#endif
namespace Ftl {
#if FTLC_CUDA

#endif
namespace {

static bool owns_var(Func* f, Var* v) { return contains(f->locals, v); }
static u8 lambda_ret_cv(const Type* r, bool trailing, u8 decl) {
    if (!trailing) return decl & (Var::obj_const | Var::pointee_const);
    if (!r) return 0;
    if (r->kind == TypeKind::Ref) return (r->pcv & Type::cv_const) ? Var::obj_const : 0;
    if (r->kind == TypeKind::Ptr) return r->base && (r->base->cv & Type::cv_const) ? Var::pointee_const : 0;
    return r->is_struct() && (r->cv & Type::cv_const) ? Var::obj_const : 0;
}

bool Parser::in_body_of(const Func* f) const {
    usize b = f->lazy->pos;
    if (!b || pos_ < b) return false;
    auto body = [&](usize k) {
        return toks_[k].kind == Tok::LBrace && (toks_[k - 1].kind == Tok::RParen || toks_[k - 1].kind == Tok::RBrace);
    };
    if (toks_[b].kind == Tok::Colon)
        for (++b; toks_[b].kind != Tok::Eof && !body(b); b = top_next(b)) {}
    return toks_[b].kind == Tok::LBrace && pos_ < closer(b);
}

Func* Parser::tls_lazy_func(SrcLoc loc) {
    if (tls_lazy_) return tls_lazy_;
    tls_flag_ = new_var(interner().intern("__ftl_tls_inited"), int_type);
    tls_flag_->global = true;
    tls_flag_->tls = true;
    tls_flag_->lazy_guard = true;
    tls_flag_->data().assign(int_type->size, 0);
    prog_.globals.push_back(tls_flag_);
    Func* f = internal_func(interner().intern("__ftl_tls_lazy"), void_type, {});
    f->loc = loc;
    f->body = mk_stmt(StmtKind::Block, loc);
    f->body->list().push_back(expr_stmt(assign(var_ref(tls_flag_, loc), int_lit(1, int_type, loc)), loc));
    return tls_lazy_ = f;
}

void Parser::outer_auto_use(Var* v, SrcLoc loc) {
    Func* g = fn_;
    while (g && !owns_var(g, v) && !(v->bf_obj() && owns_var(g, v->bf_obj())))
        g = g->cls && g->cls->is_struct() && g->cls->sd->is_closure ? g->cls->sd->closure_of : nullptr;
    for (Type* c = cur_class_; g && c && c->is_struct() && !c->sd->is_closure; c = c->sd->outer)
        if (any_of(c->sd->local_names, [&](const StructDef::LocalName& l) { return l.p == v; })) g = nullptr;
    StringView n = interner().name(v->name);
    if (!g) fatal(loc, "use of '{}', an automatic variable of the enclosing function", n);
}

Expr* Parser::use_var(Var* v, SrcLoc loc) {
    if (!asm_end_labels_.empty() && contains(asm_end_labels_, v))
        fatal(loc, "file-scope asm: label '{}' marks the end of the data before it: not supported by FTLC yet",
              String(interner().name(v->name)));
    if (v->tls_dyn || v->tls_undef) {
        Func* lazy = tls_lazy_func(loc);
        Expr* first = bin(ExprKind::Eq, int_type, var_ref(tls_flag_, loc), int_lit(0, int_type, loc));
        Expr* e = comma(when(first, call(lazy, {}, loc), loc), var_ref(v, loc));
        e->lv_comma = true;
        return e;
    }
    if (v->outer_auto && !unevaluated() && fn_ != requires_fn_) [[unlikely]] outer_auto_use(v, loc);
    if (v->bf() && !captures_bitfield(v)) return member(use_var(v->bf_obj(), loc), *v->bf());
    if (!constexpr_image_of_.empty() && (v->const_agg || (ref_images_ && v->ty->kind == TypeKind::Ref)) && !v->global && fn_)
        if (auto it = constexpr_image_of_.find(v); it != constexpr_image_of_.end() && !owns_var(fn_, v))
            return var_ref(it->second, loc);
    if (lambdas_.empty() ||v->global || fn_ != lambdas_.back()->fn || owns_var(fn_, v)) return var_ref(v, loc);
    if (no_capture_fn_ == fn_ && !(v->name == S_this && lambdas_.back()->star_this)
        && !(!vla_types_.empty() && vla_types_.contains(v) && can_capture(v, lambdas_.size() - 1))) {
        if (none_of(lambdas_.back()->caps, [v](const auto& c) { return c.var == v; }))
            return var_ref(v, loc);
    }
    if (decltype_depth_ && v->name != S_this && !can_capture(v, lambdas_.size() - 1)) return var_ref(v, loc);
    if (!can_capture(v, lambdas_.size() - 1) && v->name != S_this && v != this_var_ && !v->const_init
        && !v->is_const && !(v->cv & Var::obj_const) && !has_coro_ && !in_runtime()) [[unlikely]] {
        StringView n = interner().name(v->name);
        fatal(loc, "'{}' is not captured", n);
    }
    return captured_ref(v, lambdas_.size() - 1, loc);
}

bool Parser::captures_bitfield(Var* v) {
    return v->bf()->bit_width && !v->bf_obj()->global && !lambdas_.empty() && fn_ == lambdas_.back()->fn
        && !owns_var(fn_, v->bf_obj());
}

bool Parser::can_capture(Var* v, usize level) const {
    const LambdaCtx* L = lambdas_[level];
    bool named = L->default_ref || L->default_val;
    for (auto& c : L->caps) named |= c.var == v;
    for (auto& [ev, r] : L->explicit_caps) named |= ev == v;
    for (auto& [iv, ie] : L->init_exprs) named |= iv == v;
    return named && (level == 0 || owns_var(lambdas_[level - 1]->fn, v) || can_capture(v, level - 1));
}

bool Parser::captured_const(const Var* v, const Type* vt) const {
    if (!cxx() || v->name == S_this || vt->kind == TypeKind::Array || vt->kind == TypeKind::Func) return false;
    if (v->cv & Var::obj_const) return true;
    if (v->ty->kind == TypeKind::Ref) return (v->ty->pcv & Type::cv_const) || (v->ty->base->cv & Type::cv_const);
    return vt->cv & Type::cv_const;
}

Type* Parser::ref_capture_elems(const Var* v, Type* vt, Expr* e) {
    if (!cxx() || vt->kind != TypeKind::Array || (vt->base->cv & Type::cv_const)) return vt;
    bool c = (v->cv & Var::obj_const) || (vt->cv & Type::cv_const) || obj_const(e)
        || (v->ty->kind == TypeKind::Ref && (v->ty->pcv & Type::cv_const));
    return c ? Types::array(Types::qual(vt->base, vt->base->cv | Type::cv_const), vt->count) : vt;
}

#if FTLC_CUDA
bool Parser::shared_by_team(Var* v, usize level) const {
    for (; level > 0 && !owns_var(lambdas_[level - 1]->fn, v); --level) {
        const LambdaCtx* around = lambdas_[level - 1];
        if (around->task) continue;
        const auto named = std::ranges::find(around->explicit_caps, v, &Pair<Var*, bool>::first);
        return around->team || (named != around->explicit_caps.end() ? !named->second : around->default_val);
    }
    return false;
}

#endif
Expr* Parser::captured_ref(Var* v, usize level, SrcLoc loc) {
    LambdaCtx* L = lambdas_[level];
    LambdaCtx::Cap* cap = nullptr;
    for (auto& c : L->caps)
        if (c.var == v) cap = &c;
    if (!cap) {
        bool by_ref = L->default_ref;
        for (auto& [ev, r] : L->explicit_caps)
            if (ev == v) by_ref = r;
        bool is_this = v->name == S_this || v == this_var_;
#if FTLC_CUDA
        if (L->task) by_ref |= shared_by_team(v, level);
#endif
        if (is_this) by_ref = false;
        Expr* init = nullptr;
        for (auto& [iv, ie] : L->init_exprs)
            if (iv == v) init = ie;
        bool init_cap = init;
        if (!init)
            init = level > 0 && !owns_var(lambdas_[level - 1]->fn, v) ? captured_ref(v, level - 1, loc)
                : v->bf() ? member(var_ref(v->bf_obj(), loc), *v->bf()) : var_ref(v, loc);
        if (v->bf() && by_ref)
            fatal(loc, "cannot bind bit-field '{}' to a reference", String(interner().name(v->name)));
        if (L->coro_body && !init_cap && !is_this) by_ref = true;
        Type* vt = unref(v->ty);
        if (vt->kind == TypeKind::Func) by_ref = true;
        bool copy_this = L->star_this && v->name == S_this && vt->kind == TypeKind::Ptr;
        const bool made_const = copy_this && in_contract() && !contract_->const_object;
        if (made_const) vt = ptr(Types::unqual(vt->base));
        if (copy_this) vt = vt->base, init = un(ExprKind::Deref, vt, init);
        bool cref = captured_const(v, vt) || (!init_cap && vt->kind != TypeKind::Array && obj_const(init));
        bool vol = (!init_cap && vt->kind != TypeKind::Array && obj_vol(init)) || (by_ref && (v->cv & Var::obj_vol));
        u8 rcv = (cref ? Type::cv_const : 0) | (vol ? Type::cv_volatile : 0);
        bool fc = (!by_ref && vt->kind != TypeKind::Ptr && !(v->cv & Var::closure_const) && ((v->cv & Var::obj_const) || captured_const(v, vt)))
            || (copy_this && !made_const && (v->cv & Var::pointee_const));
        Type* et = by_ref ? ref_capture_elems(v, vt, init) : vt;
#if FTLC_CUDA
        Type* object = rcv ? Types::qual(et, et->cv | rcv) : et;
        Type* ft = !by_ref ? vt : !cxx() && c_const_obj(init) ? const_ptr(et) : ptr(object);
#else
        Type* ft = by_ref ? ptr(rcv ? Types::qual(et, et->cv | rcv) : et) : vt;
#endif
        closure_field(L, v->name, ft, fc, vol && !by_ref);
        L->caps.push_back({v, u32(L->cls->sd->fields.size() - 1), by_ref, init, {}});
        cap = &L->caps.back();
        if (in_contract() && contract_->fn == L->fn && !init_cap) cap->contract = loc;
    } else if (cap->contract.line && !(in_contract() && contract_->fn == L->fn)) {
        cap->contract = {};
    }
    const Field& fd = L->cls->sd->fields[cap->field];
    Expr* self = var_node(L->self, L->self->ty, loc);
    Expr* m = member(pointee_obj(L->cls, self), fd);
    if (v->name == S_this && fd.ty->is_class()) {
        bool c = fd.is_const || (cxx() && L->fn && !L->fn->mutable_lambda);
        return un(ExprKind::Cast, ptr(c ? Types::qual(fd.ty, Type::cv_const) : fd.ty), addr_of(m));
    }
    Expr* r = cap->by_ref ? pointee_obj(fd.ty->base, m) : m;
    if (!vla_types_.empty())
#if FTLC_CUDA
        if (auto it = vla_types_.find(v); it != vla_types_.end()) vla_exprs_[r] = it->second;
#else
        if (auto it = vla_types_.find(v); it != vla_types_.end()) vla_exprs_[r] = vla_in_lambda(it->second, level, loc);
#endif
    return r;
}

#if FTLC_CUDA
Expr* Parser::vla_bound(const Type* t) {
    Expr* n = t->vla();
    if (n->kind != ExprKind::Var || n->var->global || lambdas_.empty()) return n;
    if (fn_ != lambdas_.back()->fn || owns_var(fn_, n->var)) return n;
    return captured_ref(n->var, lambdas_.size() - 1, n->loc);
#else
Type* Parser::vla_in_lambda(Type* t, usize level, SrcLoc loc) {
    if (t->kind != TypeKind::Array) return t;
    Type* c = arena().make<Type>();
    *c = *t;
    c->base = vla_in_lambda(t->base, level, loc);
    if (t->vla() && t->vla()->kind == ExprKind::Var && !t->vla()->var->global) c->set_vla(captured_ref(t->vla()->var, level, loc));
    return c;
#endif
}

void Parser::lambda_specifiers(bool* nx, bool* mut, u8* flags, bool* strict, Type* fty, ListRef<Var*> params) {
    while (is_ident(S_mutable) || is(Tok::KwConstexpr) || is(Tok::KwNoexcept) || is(Tok::KwStatic) || is_ident(S_consteval)) {
        *mut |= is_ident(S_mutable);
        *flags |= (is(Tok::KwStatic) ? 1 : 0) | (is_ident(S_consteval) ? 2 : 0);
        if (!accept(Tok::KwNoexcept)) {
            next();
            continue;
        }
        *nx = *strict = true;
        if (!is(Tok::LParen)) continue;
        usize close = pos_;
        skip_parens();
        swap(close, pos_);
        lambda_param_scope(fty, params);
        softly([&] {
            next();
            i64 v = 0;
            Expr* e = conditional();
            *strict = false;
            if (is(Tok::RParen) && (const_eval(e, &v) || (e->kind == ExprKind::Int && ((v = e->ival), true))))
                *nx = *strict = v != 0;
            return true;
        });
        pop_scope();
        pos_ = close;
    }
}

Expr* Parser::lambda(SrcLoc loc) {
    Override body_decltype(decltype_depth_, 0);
    Override body_check(no_exc_check_, false);
    Override body_gt(no_gt_, false);
    Override self(self_decl_, nullptr);
    Override self_fn(self_decl_fn_, nullptr);
    Override self_depth(self_decl_depth_, 0);
    const void* owner = default_arg_fn_;
    if (!owner && pos_ >= field_init_at_.lo && pos_ < field_init_at_.hi && !unevaluated()
        && !(fn_ && fn_->cls && fn_->cls->is_struct() && fn_->cls->sd->is_closure))
        owner = field_init_at_.f;
    if (!owner || peek(1).kind != Tok::RBrack) return lambda_expr(loc);
    for (const DefaultLambda& d : default_lambdas_)
        if (d.owner == owner && d.pos == pos_) {
            pos_ = d.end;
            Var* tmp = prvalue_temp(d.cls, loc);
            return comma(int_lit(0, int_type, loc), var_ref(tmp, loc));
        }
    usize at = pos_;
    Expr* e = lambda_expr(loc);
    default_lambdas_.push_back({owner, at, pos_, comma_last(e)->ty});
    return e;
}

Expr* Parser::lambda_expr(SrcLoc loc) {
    bool coro_body = pos_ == coro_lambda_pos_;
#if FTLC_CUDA
    const u8 suffix = expect(Tok::LBrack).suffix;
#else
    expect(Tok::LBrack);
#endif
    LambdaCtx* L = arena().make<LambdaCtx>();
#if FTLC_CUDA
    L->team = suffix & OpenMP::SufTeam;
    L->task = suffix & OpenMP::SufTask;
#endif
    Type* st = arena().make<Type>();
    st->kind = TypeKind::Struct;
    st->sd = arena().make<StructDef>();
#if FTLC_CUDA
    const bool by_place = Cuda::on() && !in_runtime();
    st->sd->name = interner().intern("__lambda" + (by_place ? cuda_lambda_id(loc) : std::to_string(lambda_counter_++)));
#else
    st->sd->name = interner().intern("__lambda" + std::to_string(lambda_counter_++));
#endif
    st->sd->is_closure = true;
    if (tu_main_lines_ && !in_runtime()) st->sd->def_pos = u32(pos_), st->sd->def_unit = u32(tu_count_);
    if (!is(Tok::RBrack)) st->sd->sm.deleted |= SmMoveAssign | SmCtor;
    st->sd->closure_of = fn_;
#if FTLC_CUDA
    if (Cuda::on() && !in_runtime() && fn_) [[unlikely]]
        if (auto& all = Cuda::closures[fn_]; !std::ranges::contains(all, st->sd->name, &StructDef::name))
            all.push_back(st->sd);
#endif
    st->sd->ns = cur_ns_;
    if (fn_ && cxx()) {
        usize k = closer(pos_ - 1) + 1;
        while (toks_[k].kind != Tok::LParen && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Eof) ++k;
        bool defaults = false;
        for (usize q = k + 1, end = toks_[k].kind == Tok::LParen ? closer(k) : k; q < end && !defaults; ++q)
            defaults = toks_[q].kind == Tok::Assign;
        for (u32 d = max<u32>(floor_, 1); defaults && d <= depth(); ++d)
            for (u32 sym : scopes_[d]) {
                const Entry* e = lookup(sym);
                if (!e || e->depth != d || e->kind == EntryKind::Func || e->kind == EntryKind::Namespace) continue;
                void* p = e->p;
                if (Var* v = e->kind == EntryKind::Var ? static_cast<Var*>(p) : nullptr) {
                    if (auto it = constexpr_image_of_.find(v); it != constexpr_image_of_.end()) p = it->second;
                    else if (!v->const_init && !v->global) continue;
                }
                st->sd->local_names.push_back({sym, u8(e->kind), p, e->value});
            }
    }
    L->cls = st;
    L->coro_body = coro_body;
    if (has_coro_) {
        usize k = closer(pos_ - 1);
        for (int d = 0; toks_[k].kind != Tok::Eof && !(d == 0 && toks_[k].kind == Tok::LBrace); ++k)
            d += toks_[k].kind == Tok::LParen ? 1 : toks_[k].kind == Tok::RParen ? -1 : 0;
        for (usize end = toks_[k].kind == Tok::Eof ? k : closer(k); ++k < end && !st->sd->coro_closure;) {
            const Token& t = toks_[k];
            if (usize lb = t.kind == Tok::LBrack ? lambda_brace_at(k) : 0) k = closer(lb);
            else if (t.kind == Tok::Ident && (t.sym == sym_co_await_ || t.sym == sym_co_yield_ || t.sym == sym_co_return_))
                st->sd->coro_closure = true;
        }
    }
    Vec<Pair<u32, Expr*>> init_caps;
    Vec<bool> init_refs;
    Vec<usize> init_at;
    while (!accept(Tok::RBrack)) {
        if (accept(Tok::Assign)) {
            L->default_ref = false;
            L->default_val = true;
        } else if (is(Tok::Amp) && (peek(1).kind == Tok::Comma || peek(1).kind == Tok::RBrack)) {
            next();
            L->default_ref = true;
        } else {
            bool by_ref = accept(Tok::Amp);
            if (accept(Tok::Star)) L->star_this = true;
            bool pack = accept(Tok::Ellipsis);
            const Token& id = expect(Tok::Ident);
            if (pack && accept(Tok::Assign)) {
                bool ell = false;
                usize end = expr_end(pos_, &ell);
                int n = pack_size(pos_, end);
                if (n < 0) fatal(id.loc(), "init-capture pack without a parameter pack");
                PackSlots slots;
                pack_slots(pos_, end, slots);
                for (int i = 0; i < n; ++i) {
                    Vec<Token> tk;
                    pack_tokens(pos_, end, i, tk, slots);
                    init_caps.push_back({pack_elem_sym(id.sym, i), parse_synthetic(tk, false)});
                    init_refs.push_back(by_ref);
                    init_at.push_back(L->explicit_caps.size());
                }
                declare_pack(id.sym, false);
                pos_ = end;
            } else if (!pack && is(Tok::Ellipsis) && is_param_pack(id.sym)) {
                next();
                for (int i = 0, n = param_pack_size(id.sym); i < n; ++i)
                    if (const Entry* e = lookup(pack_elem_sym(id.sym, i)); e && e->kind == EntryKind::Var)
                        L->explicit_caps.push_back({static_cast<Var*>(e->p), by_ref});
            } else if (!pack && (is(Tok::LParen) || is(Tok::LBrace))) {
                Tok close = is(Tok::LParen) ? Tok::RParen : Tok::RBrace;
                next();
                Vec<Expr*> one;
                if (!expand_pack(one)) one.push_back(assignment());
                if (one.size() != 1) fatal(id.loc(), "an init-capture needs exactly one initializer");
                init_caps.push_back({id.sym, one[0]});
                expect(close);
                init_refs.push_back(by_ref);
                init_at.push_back(L->explicit_caps.size());
            } else if (accept(Tok::Assign)) {
                Expr* ie = nullptr;
                if (is(Tok::LBrace)) {
                    Expr* list = initializer();
                    const Entry* il = list->kind == ExprKind::InitList && !list->args().empty() && list->args()[0]->ty
                        ? lookup_q(qual_std, interner().intern("initializer_list")) : nullptr;
                    if (!il || il->kind != EntryKind::Template) fatal(id.loc(), "cannot deduce the init-capture's type");
                    Type* et = decayed_type(list->args()[0]);
                    ie = make_init_list(instantiate_class(static_cast<TemplateDef*>(il->p), {{Types::unqual(et), 0}}), list,
                                        id.loc());
                } else if (by_ref && is(Tok::Ident) && (toks_[pos_ + 1].kind == Tok::Comma || toks_[pos_ + 1].kind == Tok::RBrack)) {
                    if (const Entry* e = lookup(peek().sym); e && e->kind == EntryKind::Var && !static_cast<Var*>(e->p)->bf())
                        ie = use_var(static_cast<Var*>(e->p), peek().loc()), next();
                }
                init_caps.push_back({id.sym, ie ? ie : assignment()});
                if (Expr* x = init_caps.back().second; by_ref && !x->is_lvalue() && x->kind != ExprKind::Str
                    && x->kind != ExprKind::FuncRef && !x->ty->is_class()
                    && x->ty->kind != TypeKind::Ref && !in_runtime() && !in_template_code())
                    fatal(id.loc(), "cannot bind non-const lvalue reference of type '{}&' to an rvalue of type '{}'",
                          Types::display(x->ty), Types::display(x->ty));
                init_refs.push_back(by_ref);
                init_at.push_back(L->explicit_caps.size());
            } else {
                const Entry* e = lookup(id.sym);
                if (e && e->kind == EntryKind::Var) L->explicit_caps.push_back({static_cast<Var*>(e->p), by_ref});
                else if (id.sym != S_this && !in_runtime() && !in_template_code()) {
                    StringView n = interner().name(id.sym);
                    fatal_printf(id.loc(), e ? "capture of non-variable '%.*s'" : "use of undeclared identifier '%.*s'",
                          int(n.size()), n.data());
                }
            }
        }
        if (!accept(Tok::Comma)) {
            expect(Tok::RBrack);
            break;
        }
    }
    Vec<Pair<u32, Var*>> init_vars;
    for (usize ci = 0; ci < init_caps.size(); ++ci) {
        auto& [sym, e] = init_caps[ci];
        if (init_refs[ci] && (e->is_lvalue() || e->kind == ExprKind::Str || e->kind == ExprKind::FuncRef)) {
            Var* tv = new_temp(Types::ref(e->kind == ExprKind::FuncRef ? visible_func_type(e->fn) : unref(e->ty)), loc);
            if (obj_const(e)) tv->cv |= Var::obj_const;
            if (obj_vol(e)) tv->cv |= Var::obj_vol;
            L->init_exprs.push_back({tv, e});
            init_vars.push_back({sym, tv});
            L->explicit_caps.insert(L->explicit_caps.begin() + (init_at[ci] + ci), {tv, true});
            continue;
        }
        Type* t = e->ty->kind == TypeKind::Array ? ptr(e->ty->base) : Types::unqual(e->ty);
        if (e->kind == ExprKind::Str && cxx() && t->is_ptr()) t = ptr(Types::qual(e->ty->base, Type::cv_const));
        if (e->kind == ExprKind::FuncRef) t = ptr(visible_func_type(e->fn));
        else if (t->kind == TypeKind::Func) t = ptr(t);
        if (t->kind == TypeKind::Ref) t = t->base;
        Var* tv = new_temp(t, loc);
        if (coro_body && obj_const(e)) tv->cv |= Var::obj_const;
        L->init_exprs.push_back({tv, e});
        init_vars.push_back({sym, tv});
        L->explicit_caps.insert(L->explicit_caps.begin() + (init_at[ci] + ci), {tv, false});
    }
#if FTLC_CUDA
    if (Cuda::on() && !in_runtime()) [[unlikely]] note_lambda_side(st->sd);
#endif
    if (is(Tok::Lt)) {
        --pos_;
        TemplateDef* td = parse_template_header();
        td->lambda_sig = true;
        td->is_ctor = true;
        return generic_lambda(L, init_vars, loc, td);
    }
    if (is(Tok::LParen)) {
        usize k = pos_ + 1;
        int d = 1;
        bool generic = false;
        for (; d > 0 && toks_[k].kind != Tok::Eof; ++k) {
            if (toks_[k].kind == Tok::LParen) ++d;
            else if (toks_[k].kind == Tok::RParen) --d;
            else if (toks_[k].kind == Tok::KwAuto && d == 1 && !auto_trailing_return(k + 1)) generic = true;
        }
        if (toks_[pos_ + 1].kind == Tok::Ident && toks_[pos_ + 1].sym == S_this) generic = true;
        if (generic) return generic_lambda(L, init_vars, loc);
    }
    Vec<Var*> params;
    Type* fty;
    trailing_ret_ = false;
    bool lam_noexcept = false, lam_strict = false;
    u8 decl_cv = 0;
    last_requires_ = 0;
    usize decl_from = pos_;
    if (is(Tok::LParen)) {
        last_ret_cv_ = decl_cv_ = spec_cv_ = 0, spec_const_ = spec_const_kw_ = false;
        fty = declarator(void_type, nullptr, &params);
        decl_cv = fty->base == auto_ref_ret_ || fty->base == auto_ret_ ? last_ret_cv_ : 0;
        lam_noexcept = fty->kind == TypeKind::Func && fty->nx;
        lam_strict = lam_noexcept && last_noexcept_strict_;
    } else {
        fty = func(void_type, {}, false);
    }
    bool lam_mutable = false;
    u8 lam_flags = 0;
    lambda_specifiers(&lam_noexcept, &lam_mutable, &lam_flags, &lam_strict, fty, params);
    bool lam_static = lam_flags & 1, lam_consteval = lam_flags & 2;
    lambda_trailing_ret(fty, &decl_cv, params);
    if (cxx() && is_ident(S_requires)) {
        last_requires_ = pos_ + 1;
        skip_requires_clause();
    }
    if (contract_at(0)) contract_specs();
    usize req_at = exchange(last_requires_, 0), contracts_at = exchange(last_contracts_, 0);
    bool deduce = !trailing_ret_;
    if (deduce && fty->base != decltype_auto_ret_ && fty->base != auto_ref_ret_) fty->base = auto_ret_;
    for (Var* p : params)
        if (p->ty == auto_ret_ || p->ty->kind == TypeKind::Void)
            fatal(p->loc.line ? p->loc : loc, "parameter '{}' of this generic lambda is not supported by FTLC yet",
                  String(interner().name(p->name)));
    last_ret_cv_ = lambda_ret_cv(fty->base, trailing_ret_, decl_cv);
    Func* f = make_method(st, S_operator_call, fty, params, false);
    if (contracts_at) declare_contracts(f, contracts_at, params, false);
    if (req_at && !in_pattern_ && !trailing_constraint_holds(req_at, params, {})) {
        st->sd->methods.vec.erase_value(f);
        st->sd->unsat_names.push_back(S_operator_call);
    }
    lambda_isa(f, fn_, decl_from, pos_);
    f->mutable_lambda = lam_mutable;
    f->in_class = true;
    f->static_lambda = lam_static;
    if (lam_consteval) f->constexpr_kind = 3;
    f->ref_qual = 0;
    f->is_noexcept = f->ty->nx = lam_noexcept;
    f->strict_noexcept = lam_strict && !in_runtime();
    for (Var* p : params)
        if (p->name == S_this) p->name = sym_closure_;
    L->fn = f;
    L->self = params[fty->base->is_aggregate() ? 1 : 0];
    if (!lam_mutable && !lam_static && cxx() && L->self->ty->kind == TypeKind::Ptr) {
        L->self->cv |= Var::pointee_const;
        L->self->ty = pointee_const_ptr(L->self->ty->base);
    }
    SavedState s = save();
    fn_ = f;
    if (!f->used_from) f->used_from = s.fn_;
    add_va_param(f, params);
    f->params = params;
    f->locals.clear();
    push_scope();
    declare_params(f, params, L->self);
    for (auto& [sym, tv] : init_vars) declare(sym, EntryKind::Var, tv, 0, loc);
    usize enclosing = lambdas_.size();
    lambdas_.push_back(L);
    for (auto& [ev, r] : L->explicit_caps)
        if (!ev->global && (!ev->bf() || captures_bitfield(ev))) captured_ref(ev, lambdas_.size() - 1, loc);
    Stmt* body = function_block(depth());
    if (lambdas_.size() > enclosing) lambdas_.resize(enclosing);
    for (auto& c : L->caps)
        if (c.contract.line)
            fatal(c.contract, "'{}' is captured only by a contract assertion: capture it explicitly",
                  c.var->name == S_this ? "this" : String(interner().name(c.var->name)));
    f->body = body;
    if (f->ty->base == auto_ret_) f->ty->base = void_type;
    pop_scope();
    usize end = pos_;
    restore(s);
    pos_ = end;
    close_closure(L);
    Var* tmp = prvalue_temp(st, loc);
    Expr* init = nullptr;
#if FTLC_CUDA
    if (L->task && !vla_types_.empty())
        for (auto& c : L->caps) {
            const auto array = vla_types_.find(c.var);
            if (c.by_ref || array == vla_types_.end()) continue;
            Type* const type = array->second;
            Var* own = new_temp(c.init->ty, loc);
            vla_types_[own] = type;
            Var* built = own->rare.own().dtor_flag = new_temp(int_type, loc);
            auto set_built = [&](int value) { return assign(var_ref(built, loc), int_lit(value, int_type, loc)); };
            init = comma(init, comma(set_built(0), assign(var_ref(own, loc), vla_storage(type, 0, loc))));
            live_.push_back({own, depth(), false, true});
            init = comma(init, comma(vla_copy(own, c.init, loc), set_built(1)));
            c.init = var_ref(own, loc);
        }
#endif
    usize cap_mark = live_.size();
    Expr* prev = nullptr;
    for (auto& c : L->caps) {
        const Field& fd = st->sd->fields[c.field];
        if (prev) track_constructed(init, prev, prev->ty, loc);
        Expr* m = member(var_ref(tmp, loc), fd);
        if (live_.size() > cap_mark)
            add_elem_cleanup(c.init, cap_mark);
#if FTLC_CUDA
        const bool src_const = L->task && copy_takes_const(c.init->ty);
        init = comma(init, capture_init(m, c.init, c.by_ref, loc, {.src_const = src_const}));
#else
        init = comma(init, capture_init(m, c.init, c.by_ref, loc));
#endif
        prev = c.by_ref ? nullptr : m;
    }
    live_.resize(cap_mark);
    if (!init) init = int_lit(0, int_type, loc);
    if (!coro_body) temp_dtor(tmp);
    return comma(init, var_ref(tmp, loc));
}

#if FTLC_CUDA
Expr* Parser::capture_init(Expr* m, Expr* src, bool by_ref, SrcLoc loc, CopyPart part) {
#else
Expr* Parser::capture_init(Expr* m, Expr* src, bool by_ref, SrcLoc loc) {
#endif
    if (by_ref) return assign(m, addr_of(src));
    if (m->ty->is_class()) {
        Expr* el = elide_into(m, src);
#if FTLC_CUDA
        if (el) return el;
        if (part.src_const) src->ty = Types::qual(src->ty, Type::cv_const);
        return copy_into(m, src, loc, true);
#else
        return el ? el : copy_into(m, src, loc, true);
#endif
    }
#if FTLC_CUDA
    if (m->ty->kind == TypeKind::Array) return copy_array(m, src, loc, true, false, part);
#else
    if (m->ty->kind == TypeKind::Array) return copy_array(m, src, loc, true);
#endif
    return copy_owning(m, src, loc, true);
}

const Field& Parser::closure_field(LambdaCtx* L, u32 name, Type* ft, bool is_const, bool vol) {
    StructDef* sd = L->cls->sd;
    complete_lazy(ft);
    L->off = (L->off + ft->align - 1) & ~(ft->align - 1);
    sd->fields.push_back({name, ft, L->off, nullptr});
    mark_member_name(name);
    sd->fields.back().is_const = is_const;
    sd->fields.back().is_volatile = vol;
    sd->has_volatile |= vol;
    L->off += ft->size;
    L->align = max(L->align, ft->align);
    return sd->fields.back();
}

void Parser::close_closure(LambdaCtx* L) {
    Type* st = L->cls;
    st->size = (L->off + L->align - 1) & ~(L->align - 1);
    st->align = L->align;
    st->sd->complete = true;
    if (st->quals) Types::sync_quals(st);
}

void Parser::lambda_isa(Func* f, const Func* outer, usize from, usize to) {
    if (outer) f->attrs |= outer->attrs & (FnAttr::Avx512 | FnAttr::NoPopcnt | FnAttr::RaisesIsa);
    if (outer && !prog_.fn_isa.empty())
        if (auto it = prog_.fn_isa.find(outer); it != prog_.fn_isa.end()) prog_.fn_isa[f] |= it->second;
    if (outer && !prog_.fn_low_isa.empty())
        if (auto it = prog_.fn_low_isa.find(outer); it != prog_.fn_low_isa.end()) prog_.fn_low_isa[f] = it->second;
    if (lx_.attrs.empty() || in_runtime()) return;
    LexResult::AttrRec a = attrs_in(from, to);
    f->always_inline |= (a.fn & FnAttr::AlwaysInline) != 0;
    f->attrs |= a.fn & FnAttr::NoInline;
    if (auto it = std::ranges::upper_bound(lx_.attrs, from, {}, &LexResult::AttrRec::at);
        it != lx_.attrs.begin() && (std::prev(it)->fn & FnAttr::RaisesIsa) && !std::prev(it)->cls) {
        int d = 0;
        usize k = std::prev(it)->at;
        for (; k < from && !(d == 0 && toks_[k].kind == Tok::Semi); ++k)
            if ((d += toks_[k].kind == Tok::LBrace ? 1 : toks_[k].kind == Tok::RBrace ? -1 : 0) <= 0
                && toks_[k].kind == Tok::RBrace)
                break;
        if (k == from) a.fn |= std::prev(it)->fn, a.isa |= std::prev(it)->isa;
    }
    f->attrs |= u16(a.fn & (FnAttr::Avx512 | FnAttr::NoPopcnt | FnAttr::RaisesIsa));
    if (a.isa & isa_lowered) prog_.fn_low_isa[f] = a.isa & ~isa_lowered;
    else if (a.isa) prog_.fn_isa[f] |= a.isa;
}

Expr* Parser::generic_lambda(LambdaCtx* L, Vec<Pair<u32, Var*>>& init_vars, SrcLoc loc, TemplateDef* td) {
    Type* st = L->cls;
    GenericLambda* g = arena().make<GenericLambda>();
    g->outer_fn = fn_;
#if FTLC_CUDA
    g->member_fn = member_fn_;
#endif
    g->param_pos = pos_;
    bool no_params = td && !is(Tok::LParen);
    if (no_params) {
        usize k = pos_;
        for (; toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Eof; ++k) {}
        Token t = toks_[pos_];
        Vec<Token> tk(2, t);
        tk[0].kind = Tok::LParen, tk[1].kind = Tok::RParen;
        tk.insert(tk.end(), toks_.begin() + pos_, toks_.begin() + k);
        tk.push_back(toks_[k]);
        g->param_pos = append_tokens(tk, t);
    }
    g->tmpl = td;
    lambda_lists_.insert(g->param_pos);
    if (td) td->pos = g->param_pos;
    if (td)
        if (TemplateDef* ab = abbreviated_template(g->param_pos))
            for (const TParamDef& p : ab->params) td->params.push_back(p);
    g->outer_cls = cur_class_;
    g->ns = cur_ns_;
    if (fn_ && fn_->lazy && in_body_of(fn_)) g->outer_bindings = fn_->lazy->bindings;
    for (u32 d = max<u32>(floor_, 1); d <= depth(); ++d)
        for (u32 sym : scopes_[d])
            if (const Entry* e = lookup(sym);
                e && e->depth == d
                && (e->kind != EntryKind::Var || static_cast<Var*>(e->p)->global
                    || static_cast<Var*>(e->p)->const_init))
                g->outer_names.push_back({sym, *e});
            else if (e && e->depth == d && !constexpr_image_of_.empty())
                if (auto it = constexpr_image_of_.find(static_cast<Var*>(e->p)); it != constexpr_image_of_.end()) {
                    Entry x = *e;
                    x.p = it->second;
                    g->outer_names.push_back({sym, x});
                }
    for (auto& [d, u] : block_usings_)
        if (d >= floor_) g->outer_usings.push_back(u);
    for (auto& [d, u] : lib_usings_)
        if (d >= floor_) g->outer_lib_usings.push_back(u);
    if (!no_params) skip_parens();
    usize tail = pos_;
    while (!is(Tok::LBrace)) {
        if (is(Tok::Eof)) fatal(loc, "unterminated lambda");
        g->is_static |= is(Tok::KwStatic);
        g->is_mutable |= is_ident(S_mutable);
        if (is_ident(S_requires)) skip_requires_clause();
        else if (contract_at(0)) contract_specs();
        else if (is(Tok::LParen) && (toks_[pos_ - 1].kind == Tok::KwNoexcept
                                || (toks_[pos_ - 1].kind == Tok::Ident && toks_[pos_ - 1].sym == S_decltype)))
            skip_parens();
        else next();
    }
    g->body_pos = pos_;
    skip_braces();
    Vec<Pair<Var*, bool>> caps = L->explicit_caps;
    auto captured = [&](Var* v) { return any_of(caps, [v](const auto& c) { return c.first == v; }); };
    if (this_var_ && this_var_->name != S_this && captured(this_var_)) g->renames.push_back({this_var_, S_this});
    auto pack_of = [&](u32 sym) {
        StringView n = interner().name(sym);
        usize h = n.rfind('#');
        return h != StringView::npos && h > 0 ? interner().intern(n.substr(0, h)) : sym;
    };
    UnorderedSet<u32> named, params, unevaluated;
    for (auto& [sym, tv] : init_vars)
        params.insert(sym), params.insert(pack_of(sym));
    for (usize k = g->param_pos + 1, d = 1; k < g->body_pos && d > 0; ++k) {
        Tok tk = toks_[k].kind;
        d += nesting(tk);
        if (tk == Tok::Ident && d == 1) {
            Tok n = toks_[k + 1].kind;
            if (n == Tok::Comma || n == Tok::RParen || n == Tok::Assign || n == Tok::LBrack) params.insert(toks_[k].sym);
        }
    }
    for (usize k = tail; k < g->body_pos; ++k)
        if (toks_[k].kind == Tok::Ident && none_of(init_vars, [&](const auto& iv) { return iv.first == toks_[k].sym; }))
            unevaluated.insert(toks_[k].sym);
    static const u32 s_alignof2 = interner().intern("__alignof__"), s_alignof3 = interner().intern("_Alignof");
    struct Shadow {
        u32 sym;
        usize level;
        bool header;
        bool body = false;
    };
    Vec<Shadow> shadows;
    struct InitCap {
        usize at, close;
        u32 sym;
    };
    Vec<InitCap> inits;
    Vec<Tok> open;
    usize bd = 0;
    usize unbraced = SIZE_MAX;
    auto is_type_kw = [](Tok t) { return (t >= Tok::KwInt && t <= Tok::KwFloat && t != Tok::KwVoid) || t == Tok::KwAuto; };
    auto declares = [&](usize k, bool header) {
        Tok nx = toks_[k + 1].kind, pv = toks_[k - 1].kind;
        bool kw = (is_type_kw(pv) && pv != Tok::KwBool2)
               || ((pv == Tok::Amp || pv == Tok::AmpAmp || pv == Tok::Star) && is_type_kw(toks_[k - 2].kind));
        if (kw && (nx == Tok::LParen || nx == Tok::LBrack || nx == Tok::Comma)) return true;
        bool init = nx == Tok::LParen || nx == Tok::Comma;
        if (nx != Tok::Assign && nx != Tok::Semi && nx != Tok::LBrace && !init
            && !(header && (nx == Tok::Comma || nx == Tok::RParen || nx == Tok::Colon)))
            return false;
        if (is_type_kw(pv) && pv != Tok::KwBool2) return true;
        usize j = k - 1;
        bool indirect = pv == Tok::Amp || pv == Tok::AmpAmp || pv == Tok::Star;
        if (indirect) {
            if (is_type_kw(toks_[k - 2].kind)) return true;
            --j;
        }
        if (toks_[j].kind == Tok::Gt || toks_[j].kind == Tok::Shr) {
            for (int d = 0; j > g->body_pos; --j) {
                Tok t = toks_[j].kind;
                d += t == Tok::Gt ? 1 : t == Tok::Shr ? 2 : t == Tok::Lt ? -1 : 0;
                if (d <= 0 || t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace
                    || t == Tok::AmpAmp || t == Tok::PipePipe || t == Tok::Question || t == Tok::LParen || t == Tok::RParen)
                    break;
            }
            if (toks_[j].kind != Tok::Lt || toks_[j - 1].kind != Tok::Ident) return false;
            --j;
            if (const Entry* te = lookup(toks_[j].sym);
                toks_[j - 1].kind != Tok::ColonColon && !(te && te->kind == EntryKind::Template))
                return false;
        }
        if (toks_[j].kind != Tok::Ident) return false;
        u32 ps = toks_[j].sym;
        if ((indirect || init) && toks_[j - 1].kind != Tok::ColonColon) {
            const Entry* te = lookup(ps);
            if (!te || (te->kind != EntryKind::Type && te->kind != EntryKind::Template)) return false;
        }
        if (ps == S_throw || ps == S_new || ps == S_delete || ps == S_requires || interner().name(ps).starts_with("co_"))
            return false;
        while (toks_[j - 1].kind == Tok::ColonColon && toks_[j - 2].kind == Tok::Ident) j -= 2;
        while ((toks_[j - 1].kind >= Tok::KwConst && toks_[j - 1].kind <= Tok::KwConstexpr)
               || (toks_[j - 1].kind == Tok::Ident && (toks_[j - 1].sym == S_thread_local || toks_[j - 1].sym == S_constinit)))
            --j;
        Tok pp = toks_[j - 1].kind;
        if (header) return pp == Tok::LParen || pp == Tok::Comma || pp == Tok::KwConst;
        return pp == Tok::Semi || pp == Tok::LBrace || pp == Tok::RBrace || pp == Tok::Colon;
    };
    auto shadowed = [&](u32 sym) { return any_of(shadows, [sym](const Shadow& s) { return s.sym == sym; }); };
    for (usize k = g->body_pos; k < pos_; ++k) {
        Tok tk = toks_[k].kind;
        if (tk == Tok::KwSizeof || tk == Tok::KwNoexcept
            || (tk == Tok::Ident
                && (toks_[k].sym == S_decltype || toks_[k].sym == S_alignof || toks_[k].sym == s_alignof2
                    || toks_[k].sym == s_alignof3 || (toks_[k].sym == S_contract_assert && contracts())))) {
            usize j = k + 1;
            if (toks_[j].kind == Tok::Ellipsis) ++j;
            usize from = j;
            if (toks_[j].kind == Tok::LParen) {
                k = min(closer(j), pos_);
            } else if (tk == Tok::KwSizeof && toks_[j].kind == Tok::Ident && toks_[j + 1].kind != Tok::ColonColon
                       && toks_[j + 1].kind != Tok::Dot && toks_[j + 1].kind != Tok::Arrow
                       && toks_[j + 1].kind != Tok::LBrack) {
                k = j;
            }
            for (usize i = from; i <= k && i < pos_; ++i)
                if (toks_[i].kind == Tok::Ident) unevaluated.insert(toks_[i].sym);
            continue;
        }
        if (tk == Tok::LBrack && lambda_brace_at(k))
            for (usize i = k + 1, e = closer(k); i < e; ++i) {
                Tok p = toks_[i - 1].kind, n = toks_[i + 1].kind;
                if (toks_[i].kind == Tok::Ident && (p == Tok::LBrack || p == Tok::Comma || p == Tok::Amp || p == Tok::Ellipsis)
                    && (n == Tok::Assign || n == Tok::LBrace || n == Tok::LParen))
                    inits.push_back({i, e, toks_[i].sym});
                else if (opens(toks_[i].kind)) i = closer(i);
            }
        if (opens(tk)) open.push_back(tk), ++bd;
        else if (closes(tk)) {
            open.pop_back(), --bd;
            for (const InitCap& c : inits)
                if (c.close == k) shadows.push_back({c.sym, bd, true});
            bool more = toks_[k + 1].kind == Tok::KwElse;
            if (tk == Tok::RBrace) {
                erase_if(shadows, [&](const Shadow& s) { return s.header ? bd <= s.level && !more : bd < s.level; });
                if (bd <= unbraced) unbraced = SIZE_MAX;
            } else if (tk == Tok::RParen && toks_[k + 1].kind != Tok::LBrace) {
                usize o = bracket_open(toks_.data(), k, g->body_pos);
                Tok c = o == SIZE_MAX ? Tok::Eof : toks_[o - 1 - (toks_[o - 1].kind == Tok::KwConstexpr)].kind;
                if (c == Tok::KwIf || c == Tok::KwWhile || c == Tok::KwFor || c == Tok::KwSwitch) unbraced = bd;
            }
        } else if (tk == Tok::Semi) {
            bool more = toks_[k + 1].kind == Tok::KwElse;
            erase_if(shadows, [&](const Shadow& s) { return bd == s.level && (s.header ? !more : s.body); });
            if (bd == unbraced) unbraced = SIZE_MAX;
        } else if ((tk == Tok::KwElse || tk == Tok::KwDo) && toks_[k + 1].kind != Tok::LBrace) {
            unbraced = bd;
        }
        if (tk != Tok::Ident || toks_[k - 1].kind == Tok::Dot || toks_[k - 1].kind == Tok::Arrow
            || toks_[k - 1].kind == Tok::ColonColon || toks_[k - 1].kind == Tok::KwGoto)
            continue;
        u32 sym = toks_[k].sym;
        if (any_of(inits, [k](const InitCap& c) { return c.at == k; })) continue;
        Tok pv = toks_[k - 1].kind;
        if (toks_[k + 1].kind == Tok::Colon && (pv == Tok::Semi || pv == Tok::LBrace || pv == Tok::RBrace)) continue;
        bool header = !open.empty() && open.back() == Tok::LParen;
        usize j = k - 1;
        while (toks_[j].kind == Tok::Comma && toks_[j - 1].kind == Tok::Ident) j -= 2;
        if (!open.empty() && open.back() == Tok::LBrack && toks_[j].kind == Tok::LBrack
            && (toks_[k + 1].kind == Tok::Comma || toks_[k + 1].kind == Tok::RBrack)
            && toks_[j - 1 - (toks_[j - 1].kind == Tok::Amp || toks_[j - 1].kind == Tok::AmpAmp)].kind == Tok::KwAuto) {
            bool in_header = open.size() >= 2 && open[open.size() - 2] == Tok::LParen;
            shadows.push_back({sym, bd - 1 - in_header, in_header, !in_header && bd - 1 == unbraced});
        } else if (declares(k, header)) shadows.push_back({sym, header ? bd - 1 : bd, header, !header && bd == unbraced});
        else if (!params.contains(sym) && !shadowed(sym)) named.insert(sym);
    }
    auto see_unevaluated = [&](Var* v) {
        if (unevaluated.empty()) return;
        if ((unevaluated.contains(v->name) || unevaluated.contains(pack_of(v->name))) && !params.contains(v->name))
            if (const Entry* e = lookup(v->name); e && e->kind == EntryKind::Var && e->p == v
                && none_of(g->outer_names, [&](const auto& o) { return o.first == v->name; }))
                g->outer_names.push_back({v->name, *e});
    };
    bool explicit_only = !L->default_ref && !L->default_val && fn_ && !unevaluated.empty();
    if (explicit_only)
        for (Var* v : fn_->locals)
            if (v->name && v->name != sym_ret_ && v != this_var_ && !captured(v)) see_unevaluated(v);
    if (explicit_only)
        for (u32 d = max<u32>(floor_, 1); d <= depth(); ++d)
            for (u32 sym : scopes_[d])
                if (const Entry* e = lookup(sym); e && e->depth == d && e->kind == EntryKind::Var)
                    if (Var* v = static_cast<Var*>(e->p); !v->global && !owns_var(fn_, v) && !captured(v))
                        see_unevaluated(v);
    if (L->default_ref || L->default_val) {
        auto mentioned = [&](u32 sym) { return named.contains(sym) || named.contains(pack_of(sym)); };
        for (Var* v : fn_->locals) {
            if (!v->name || v->name == sym_ret_) continue;
            if (v != this_var_ && v->name != S_this && !mentioned(v->name)) {
                see_unevaluated(v);
                continue;
            }
#if !FTLC_CUDA
            StringView n = interner().name(v->name);
            if (n.starts_with("__") && v != this_var_) continue;
#endif
            const Entry* e = lookup(v == this_var_ ? S_this : v->name);
            if (!e || e->kind != EntryKind::Var || e->p != v) continue;
            if (captured(v) || constexpr_image_of_.contains(v)) continue;
            if (v == this_var_ && v->name != S_this) g->renames.push_back({v, S_this});
            caps.push_back({v, L->default_ref && v != this_var_ && v->name != S_this});
        }
        bool in_lambda = !lambdas_.empty() && fn_ == lambdas_.back()->fn;
        for (u32 d = max<u32>(floor_, 1); d <= depth(); ++d)
            for (u32 sym : scopes_[d]) {
                const Entry* e = lookup(sym);
                if (!e || e->depth != d || e->kind != EntryKind::Var) continue;
                Var* v = static_cast<Var*>(e->p);
#if !FTLC_CUDA
                if (v->global || interner().name(sym).starts_with("__")) continue;
#endif
#if FTLC_CUDA
                if (v->global) continue;
#endif
                if (!v->bf() && !owns_var(fn_, v) && !mentioned(sym)) see_unevaluated(v);
                if (v->bf() ? !v->bf()->bit_width || v->bf_obj()->global : !in_lambda || owns_var(fn_, v)) continue;
                const bool self = v->name == S_this || sym == S_this;
                if ((!self && !mentioned(sym)) || constexpr_image_of_.contains(v)) continue;
                if (in_lambda && !self && !can_capture(v, lambdas_.size() - 1)) continue;
                if (v->bf() && L->default_ref)
                    fatal(loc, "cannot bind bit-field '{}' to a reference", String(interner().name(sym)));
                if (captured(v)) continue;
                if (self && v->name != S_this) g->renames.push_back({v, S_this});
                caps.push_back({v, L->default_ref && !self});
            }
    }
    for (auto& [sym, tv] : init_vars)
        for (auto& c : caps)
            if (c.first == tv) g->renames.push_back({tv, sym});
    for (auto& c : caps)
        if (c.first->is_temp && none_of(g->renames, [&](const auto& r) { return r.first == c.first; }))
            for (u32 d = max<u32>(floor_, 1); d <= depth(); ++d)
                for (u32 sym : scopes_[d])
                    if (const Entry* e = lookup(sym); e && e->depth == d && e->kind == EntryKind::Var && e->p == c.first)
                        g->renames.push_back({c.first, sym});
    Var* tmp = prvalue_temp(st, loc);
    Expr* init = nullptr;
    usize cap_mark = live_.size();
    Expr* prev = nullptr;
    for (auto& [v, by_ref] : caps) {
        Type* vt = unref(v->ty);
        if (vt->kind == TypeKind::Func) by_ref = true;
        bool copy_this = L->star_this && v->name == S_this && vt->kind == TypeKind::Ptr;
        if (copy_this) vt = vt->base;
        Expr* ve = var_node(v, v->ty, loc);
        bool vol = !copy_this && vt->kind != TypeKind::Array && (v->ty->kind == TypeKind::Ref ? points_to_vol(ve) : obj_vol(ve));
        u8 rcv = (captured_const(v, vt) ? Type::cv_const : 0) | (vol ? Type::cv_volatile : 0);
        u32 name = v->name;
        for (auto& [rv, rs] : g->renames)
            if (rv == v) name = rs;
        Type* et = by_ref ? ref_capture_elems(v, vt, ve) : vt;
        Type* ft = by_ref ? ptr(rcv ? Types::qual(et, et->cv | rcv) : et) : vt;
        const Field& fd = closure_field(L, name, ft,
            !by_ref && vt->kind != TypeKind::Ptr && !(v->cv & Var::closure_const) && ((v->cv & Var::obj_const) || captured_const(v, vt)),
            vol && !by_ref);
        Expr* src = nullptr;
        for (auto& [iv, ie] : L->init_exprs)
            if (iv == v) src = ie;
        if (!src) src = use_var(v, loc);
        if (copy_this) src = un(ExprKind::Deref, vt, src);
        if (prev) track_constructed(init, prev, prev->ty, loc);
        Expr* m = member(var_ref(tmp, loc), fd);
        if (live_.size() > cap_mark) add_elem_cleanup(src, cap_mark);
        init = comma(init, capture_init(m, src, by_ref, loc));
        prev = by_ref ? nullptr : m;
        g->caps.push_back({name, u32(st->sd->fields.size() - 1), by_ref, v});
    }
    live_.resize(cap_mark);
    close_closure(L);
    generic_lambdas_[st->sd] = g;
    if (!init) init = int_lit(0, int_type, loc);
    temp_dtor(tmp);
    return comma(init, var_ref(tmp, loc));
}

usize Parser::lambda_auto_params(usize open, Vec<usize>& autos) {
    usize n = 0;
    bool any = false, is_auto = false, dflt = false;
    for (usize k = open + 1, d = 0; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if ((t == Tok::Comma || t == Tok::RParen) && d == 0) {
            if (any && is_auto) autos.push_back(n);
            if (any) ++n;
            if (t == Tok::RParen) break;
            any = is_auto = dflt = false;
            continue;
        }
        any = true;
        if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace || (t == Tok::Lt && !dflt)) ++d;
        else if ((t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace || (t == Tok::Gt && !dflt)) && d > 0) --d;
        else if (t == Tok::Shr && !dflt) d = d > 2 ? d - 2 : 0;
        else if (t == Tok::Assign && d == 0) dflt = true;
        else if (t == Tok::KwAuto && d == 0 && !dflt) is_auto = !auto_trailing_return(k + 1);
    }
    return n;
}

Func* Parser::instantiate_generic_lambda(Type* cls, Vec<Expr*>& args, SrcLoc loc, const Vec<TArg>* given, Expr* obj,
                                        const Vec<Type*>* exact) {
    GenericLambda* g = generic_lambdas_.at(cls->sd);
    bool self_param = toks_[g->param_pos + 1].kind == Tok::Ident && toks_[g->param_pos + 1].sym == S_this;

    bool by_type = exact && self_param && !g->tmpl;
    u32 self_off = 0;
    Type* self_cls = cls;
    Type* obj_cls = obj ? Types::unqual(obj->ty) : nullptr;
    u8 self_lv = !obj || (obj->is_lvalue() && !obj->xvalue) ? 1 : 0;
    if (obj && obj_const(obj)) self_lv |= 2;
    bool self_prv = obj && !obj->xvalue && !comma_last(obj)->xvalue && is_rvalue(obj);
    if (self_param && obj_cls && obj_cls->is_struct() && obj_cls->sd != cls->sd && is_base_of(cls, obj_cls, &self_off)
        && !vbase_path(cls, obj_cls, &self_off))
        self_cls = obj_cls;
    Vec<Type*> tys;
    Vec<u8> lvalues;
    Vec<Type*> arrays;
    String key;
    for (Expr* a : args) {
        Type* t = a->ty->kind == TypeKind::Array ? a->ty : Types::unqual(a->ty);
        bool str = t->kind == TypeKind::Array && obj_const(a);
        if (str) t = array(Types::qual(t->base, Type::cv_const), t->count);
        bool lv = !is_rvalue(a) && t->kind != TypeKind::Array && a->kind != ExprKind::FuncRef;
        bool array_temp = t->kind == TypeKind::Array && !a->is_lvalue() && !str && a->kind != ExprKind::InitList;
        arrays.push_back(t->kind == TypeKind::Array && (a->is_lvalue() || str || array_temp) ? t : nullptr);
        if (arrays.back()) key += type_key(t) + "[],";
        if (t->kind == TypeKind::Array) t = ptr(t->base);
        if (a->kind == ExprKind::FuncRef) t = ptr(visible_func_type(a->fn));
        else if (t->kind == TypeKind::Func) t = ptr(t);
        if (a->kind == ExprKind::FuncRef || a->ty->kind == TypeKind::Func) {
            arrays.back() = t->base;
            lv = true;
            key += "fn,";
        }
        bool cst = (lv || a->xvalue || t->is_class()) && t->kind != TypeKind::Array && ((a->ty->cv & Type::cv_const) || obj_const(a));
        bool vol = (lv || a->xvalue || t->is_class()) && t->kind != TypeKind::Array && (a->ty->cv & Type::cv_volatile);
        tys.push_back(t);
        lvalues.push_back(u8((lv ? 1 : 0) | (cst ? 2 : 0) | (vol ? 4 : 0) | (a->kind == ExprKind::InitList ? 8 : 0)
                                          | (arrays.back() && (a->xvalue || array_temp) ? 16 : 0)));
        key += type_key(t) + (lv ? "&" : "") + (lvalues.back() & 16 ? "x" : "") + (cst ? "K" : "") + (vol ? "V," : ",");
        if (a->kind == ExprKind::InitList)
            for (Expr* x : a->args()) key += "{" + type_key(x->ty);
    }
    Vec<usize> autos;
    usize nparams = given ? lambda_auto_params(g->param_pos, autos) : 0;
    usize skip = g->tmpl ? g->tmpl->params.size() - min(autos.size(), g->tmpl->params.size()) : 0;
    if (self_param && !autos.empty() && autos[0] == 0) autos.erase(autos.begin()), ++skip;
    if (self_param && nparams) {
        --nparams;
        for (usize& a : autos) --a;
    }
    if (given && given->size() > skip
        && (!g->tmpl || none_of(g->tmpl->params, [](const TParamDef& q) { return q.is_pack; }))) {
        usize c = closer(g->param_pos), last = autos.empty() ? 0 : autos.size() - 1;
        bool pack = !autos.empty() && autos[last] + 1 == nparams
            && (toks_[c - 1].kind == Tok::Ellipsis || (toks_[c - 1].kind == Tok::Ident && toks_[c - 2].kind == Tok::Ellipsis));
        if (given->size() - skip > autos.size() && !pack) fatal(loc, "too many template arguments for the lambda's call operator");
        if (args.empty()) {
            if (given->size() - skip != autos.size()) fatal(loc, "cannot deduce the lambda's template arguments");
            tys.assign(nparams, nullptr), lvalues.assign(nparams, 0), arrays.assign(nparams, nullptr);
        }
        key = "given:";
        for (usize k = skip; k < given->size(); ++k) {
            usize i = k - skip, a = pack && i > last ? autos[last] + (i - last) : autos[i];
            if (!(*given)[k].ty || a >= tys.size()) fatal(loc, "no matching call to the lambda");
            tys[a] = (*given)[k].ty, lvalues[a] = 0, arrays[a] = nullptr;
        }
        for (usize j = 0; j < tys.size(); ++j)
            key += tys[j] ? type_key(tys[j]) + std::to_string(lvalues[j]) + (arrays[j] ? "[]," : ",") : String("-,");
    }
    if (by_type) {
        tys = *exact;
        lvalues.assign(tys.size(), 0);
        arrays.assign(tys.size(), nullptr);
        key = "fnaddr:";
        for (Type* t : tys)
            key += t->kind == TypeKind::Ref
                ? type_key(t->base) + ((t->pcv | t->base->cv) & Type::cv_const ? " const" : "")
                    + ((t->pcv | t->base->cv) & Type::cv_volatile ? " volatile" : "") + (t->rref ? "&&," : "&,")
                : type_key(t) + ",";
    }
    if (given) key += "<" + targ_key(*given) + ">";
    if (self_cls != cls) key += "this=" + type_key(self_cls);
    if (self_param && !by_type) key += "self" + std::to_string(self_lv) + (self_prv ? "p" : "");
    auto it = g->inst.find(key);
    if (it != g->inst.end()) return it->second;
    ThinVec<PlainPair<u32, TArg>> tb;
    if (g->tmpl) {
        Vec<TArg> bound;
        if (given) bound = *given;
        GenericLambda* sv_pl = exchange(pattern_lambda_, g);
        Vec<Expr*> dargs = args;
        if (self_param && obj && !by_type) dargs.insert(dargs.begin(), obj);
        bool all_given = given && args.empty() && !self_param && bound.size() == g->tmpl->params.size()
            && none_of(g->tmpl->params, [](const TParamDef& q) { return q.is_pack; });
        if (g->outer_cls || !g->outer_bindings.empty()) {
            SavedState s0 = save();
            push_scope();
            if (g->outer_cls && g->outer_cls->is_struct()) enter_class_scope(g->outer_cls);
            bind_template_params(g->outer_bindings);
            bool ok = all_given || deduce(g->tmpl, dargs, bound);
            pop_scope();
            restore(s0);
            pattern_lambda_ = sv_pl;
            if (!ok) fatal(loc, "no matching call to the lambda");
        } else {
            bool ok = all_given || deduce(g->tmpl, dargs, bound);
            pattern_lambda_ = sv_pl;
            if (!ok) fatal(loc, "no matching call to the lambda");
        }
        if (!check_constraints(g->tmpl, bound))
            fatal(loc, "no matching call to the lambda: its constraints are not satisfied");
        pair_params(g->tmpl->params, bound, tb);
    }
    SavedState s = save();
    Vec<LambdaCtx*> saved_lambdas = exchange(lambdas_, {});
    pos_ = g->param_pos;
    cur_ns_ = g->ns;
    push_floor_scope();
    bind_lambda_outer(g, tb);
    Vec<Type*> atys = tys;
    if (self_param && !by_type) {
        atys.insert(atys.begin(), self_cls);
        lvalues.insert(lvalues.begin(), self_lv);
        arrays.insert(arrays.begin(), nullptr);
    }
    lambda_auto_types_ = &atys;
    lambda_auto_lvalues_ = &lvalues;
    lambda_auto_arrays_ = &arrays;
    lambda_auto_index_ = 0;
    Vec<Var*> params;
    trailing_ret_ = false;
    explicit_this_ = nullptr;
    {
        usize close = closer(g->param_pos);
        auto in_decltype = [&](u32 name) {
            usize k = close + 1;
            while (k < toks_.size() && (toks_[k].kind == Tok::KwConstexpr || toks_[k].kind == Tok::KwStatic
                                        || (toks_[k].kind == Tok::Ident && toks_[k].sym == S_mutable)))
                ++k;
            if (k + 1 < toks_.size() && toks_[k].kind == Tok::KwNoexcept && toks_[k + 1].kind == Tok::LParen)
                for (int d = 0; ++k < toks_.size();) {
                    if (toks_[k].kind == Tok::LParen) ++d;
                    else if (toks_[k].kind == Tok::RParen && --d == 0) break;
                    else if (toks_[k].kind == Tok::Ident && toks_[k].sym == name) return true;
                }
            for (usize k = g->param_pos; k + 2 < close; ++k)
                if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype
                    && toks_[k + 1].kind == Tok::LParen && toks_[k + 2].kind == Tok::Ident && toks_[k + 2].sym == name)
                    return true;
            return false;
        };
        bool arrow = false, req = false;
        int d = 0;
        for (usize k = close + 1; k < g->body_pos && !req; ++k) {
            d += nesting(toks_[k].kind);
            arrow |= d == 0 && toks_[k].kind == Tok::Arrow;
            req = toks_[k].kind == Tok::Ident && toks_[k].sym == S_requires;
        }
        for (auto& c : g->caps) {
            if (!arrow && !req && !in_decltype(c.name)) continue;
            bool shadowed = c.name == S_this;
            for (usize k = g->param_pos; k < close && !shadowed; ++k)
                shadowed = toks_[k].kind == Tok::Ident && toks_[k].sym == c.name
                    && !(k >= 2 && toks_[k - 1].kind == Tok::LParen && toks_[k - 2].kind == Tok::Ident
                         && toks_[k - 2].sym == S_decltype);
            if (shadowed) continue;
            if (c.name < table_.size() && !table_[c.name].empty() && table_[c.name].back().depth == depth())
                continue;
            const Field& fd = cls->sd->fields[c.field];
            Var* v = new_var(c.name, c.by_ref ? fd.ty->base : fd.ty);
            v->loc = loc;
            declare(c.name, EntryKind::Var, v, 0, loc);
        }
    }
    last_ret_cv_ = decl_cv_ = spec_cv_ = 0, spec_const_ = spec_const_kw_ = false;
    Type* fty = declarator(void_type, nullptr, &params);
    u8 decl_cv = fty->base == auto_ref_ret_ || fty->base == auto_ret_ ? last_ret_cv_ : 0;
    bool lam_strict = fty->kind == TypeKind::Func && fty->nx && last_noexcept_strict_;
    bool decl_nx = last_noexcept_, decl_nx_spec = last_noexcept_spec_;
    lambda_auto_types_ = nullptr;
    lambda_auto_lvalues_ = nullptr;
    lambda_auto_arrays_ = nullptr;
    u32 self_name = 0;
    Type* self_ty = nullptr;
    Var* self_var = nullptr;
    bool self_mut = false;
    u8 self_from = 0;
    if (self_param && !by_type && !params.empty() && (params[0] == explicit_this_ || !explicit_this_)) {
        self_name = params[0]->name;
        self_var = params[0];
        self_ty = params[0]->ty;
        bool self_copy = self_ty->kind != TypeKind::Ref || self_ty->copy_in;
        if (self_copy && self_lv == 0) self_from = self_prv && !cls->sd->coro_closure ? 2 : 1;
        self_mut = !self_copy && !((unref(params[0]->ty)->cv | ref_cv(params[0]->ty)) & Type::cv_const);
        Type* st = unref(params[0]->ty);
        if (self_copy && st->is_struct() && st->sd != cls->sd && !is_base_of(cls, st, nullptr)
            && !is_base_of(st, cls, nullptr))
            self_cls = Types::unqual(st);
        params.erase(params.begin());
        fty->params.erase(fty->params.begin());
    }
    explicit_this_ = nullptr;
    bool lam_mutable = false, lam_noexcept = false;
    u8 lam_flags = 0;
    lambda_specifiers(&lam_noexcept, &lam_mutable, &lam_flags, &lam_strict, fty, params);
    lambda_trailing_ret(fty, &decl_cv, params);
    if (cxx() && is_ident(S_requires)) skip_requires_clause();
    usize req_at = 0;
    int d = 0;
    for (usize k = g->param_pos; k < pos_; ++k) {
        Tok tk = toks_[k].kind;
        d += nesting(tk);
        if (d == 0 && tk == Tok::Ident && toks_[k].sym == S_requires) {
            req_at = k + 1;
            break;
        }
    }
    last_requires_ = 0;
    if (contract_at(0)) contract_specs();
    usize contracts_at = exchange(last_contracts_, 0);
    if (req_at) {
        usize resume = pos_;
        pos_ = req_at;
        push_scope();
        for (Var* p : params)
            if (p->name) declare(p->name, EntryKind::Var, p, 0, {});
        if (self_var && self_name) declare(self_name, EntryKind::Var, self_var, 0, {});
        declare_packs(packs_of(fty));
        no_gt_ = false;
        bool sv_trailing = trailing_ret_;
        Expr* e = binary_expr(0);
        i64 v = 0;
        bool ok = (const_eval(e, &v) || (e->kind == ExprKind::Int && ((v = e->ival), true))) && v != 0;
        trailing_ret_ = sv_trailing;
        pop_scope();
        pos_ = resume;
        if (!ok) fatal(loc, "no matching call to the lambda: its requires-clause is not satisfied");
    }
    for (usize i = 0; soft_depth > 0 && !by_type && !given && i < args.size() && i < fty->params.size(); ++i)
        if (conv_seq(nullptr, fty->params[i], args[i], false).kind == ConvSeq::Bad)
            fatal(loc, "no matching call to the lambda");
    if (sfinae_fail_ && soft_depth > 0) fatal(loc, "no matching call to the lambda");
    if (!trailing_ret_ && fty->base != decltype_auto_ret_ && fty->base != auto_ref_ret_) fty->base = auto_ret_;
    last_ret_cv_ = lambda_ret_cv(fty->base, trailing_ret_, decl_cv);
    String sig = "sig:" + type_key(fty) + (self_cls != cls ? "this=" + type_key(self_cls) : "")
        + (self_ty ? type_key(self_ty) : "") + (self_from ? "&&" + std::to_string(self_from) : "");
    for (auto& [sym, a] : tb) sig += targ_key({a});
    if (auto it = g->inst.find(sig); it != g->inst.end() && !by_type) {
        leave_closure_body(s, saved_lambdas);
        return it->second;
    }
    last_noexcept_ = decl_nx, last_noexcept_spec_ = decl_nx_spec;
    Func* f = make_method(cls, S_operator_call, fty, params, by_type);
    if (contracts_at) declare_contracts(f, contracts_at, params, false);
    if (by_type || self_from)
        f->name = interner().intern(String(interner().name(f->name)) + "<" + key + ">");
    f->mutable_lambda = lam_mutable || self_mut;
    if (lam_noexcept) f->is_noexcept = true;
    f->strict_noexcept = f->is_noexcept && lam_strict && !in_runtime();
    f->in_class = true;
    f->ref_qual = 0;
    lambda_isa(f, g->outer_fn, g->param_pos, g->body_pos);
    if (!g->cons) g->cons = lambda_constraints(g, req_at);
    g->inst[key] = f;
    if (self_ty) lambda_self_tys_[f] = self_ty;
    if (!by_type) g->inst[sig] = f;
    if (!tb.empty() || !g->outer_bindings.empty())
        if (any_of(params, [](const Var* p) { return p->dflt_pos != 0; })) {
            ThinVec<PlainPair<u32, TArg>> b = g->outer_bindings;
            b.insert(b.end(), tb.begin(), tb.end());
            lambda_dflt_bindings_[f] = std::move(b);
        }
    leave_closure_body(s, saved_lambdas);
    auto parse_body = [this, g, cls, f, params, self_name, self_ty, tb, loc, self_cls, self_from]() mutable {
        Override keep_nn(not_noexcept_, not_noexcept_);
        Override body_decltype(decltype_depth_, 0);
        Override body_check(no_exc_check_, false);
        Override body_sfinae(sfinae_, false);
        lambda_body(g, cls, f, params, self_name, self_ty, tb, loc, self_cls, self_from);
    };
    auto placeholder = [&](const Type* r) { return r == auto_ret_ || r == auto_ref_ret_ || r == decltype_auto_ret_; };
    if (trailing_ret_ && (soft_depth > 0 ? !placeholder(fty->base) : fn_ && placeholder(fn_->ty->base))) {
        late_lambdas_[f] = std::move(parse_body);
        if (soft_depth > 0) f->lazy = arena().make<LazyBody>(0, params);
        else lazy_queue_.push_back(f);
    } else {
        usize n_queue = lazy_queue_.size();
        int sv_body_soft = exchange(body_soft_, soft_depth);
        lazy_busy_.push_back({f, nullptr, g});
        parse_body();
        if (sfinae_fail_ && soft_depth > 0) bail();
        lazy_busy_.pop_back();
        for (usize i = n_queue; i < lazy_queue_.size(); ++i) lazy_queue_[i]->body_use = true;
        body_soft_ = sv_body_soft;
    }
    return f;
}

TemplateDef* Parser::lambda_sig_of(GenericLambda* g) {
    if (g->sig_done) return g->sig;
    g->sig_done = true;
    bool self = toks_[g->param_pos + 1].kind == Tok::Ident && toks_[g->param_pos + 1].sym == S_this;
    TemplateDef* ab = abbreviated_template(g->param_pos);
    if (g->tmpl && g->tmpl->pattern && !self) return g->sig = g->tmpl;
    TemplateDef* td = g->tmpl ? g->tmpl : ab;
    if (!td) return nullptr;
    for (const TParamDef& p : td->params)
        if (!p.is_type || p.is_template) return nullptr;
    TemplateDef* sig = arena().make<TemplateDef>();
    sig->params = td->params;
    sig->ns = g->ns;
    sig->lambda_sig = true;
    sig->pos = g->param_pos;
    Vec<Var*> params;
    Type* pat = lambda_sig_type(g, sig, params);
    if (!pat || pat->kind != TypeKind::Func) return nullptr;
    if (self && !params.empty()) {
        pat = arena().make<Type>(*pat);
        pat->params.erase(pat->params.begin());
        params.erase(params.begin());
    }
    sig->pattern = pat;
    for (Var* p : params) sig->pattern_defaults.push_back(p->dflt_pos != 0);
    return g->sig = sig;
}

Type* Parser::lambda_sig_type(GenericLambda* g, TemplateDef* sig, Vec<Var*>& params) {
    SavedState s = save();
    Vec<LambdaCtx*> saved_lambdas = exchange(lambdas_, {});
    pos_ = g->param_pos;
    cur_ns_ = g->ns;
    push_scope();
    bind_lambda_outer(g, {});
    push_scope();
    for (usize i = 0; i < sig->params.size(); ++i) {
        Type* ph = arena().make<Type>();
        ph->kind = TypeKind::TParam;
        ph->count = i64(i);
        ph->pack = sig->params[i].is_pack;
        declare(sig->params[i].sym, EntryKind::Type, ph, 0, {});
    }
    lambda_auto_types_ = nullptr;
    lambda_auto_lvalues_ = nullptr;
    lambda_auto_arrays_ = nullptr;
    Type* pat = nullptr;
    {
        Override pattern(in_pattern_, true);
        softly([&] { return (pat = declarator(void_type, nullptr, &params)) != nullptr; });
    }
    pop_scope();
    leave_closure_body(s, saved_lambdas);
    return pat;
}

TemplateDef* Parser::lambda_constraints(GenericLambda* g, usize req_at) {
    TemplateDef* td = arena().make<TemplateDef>();
    if (g->tmpl) td->params = g->tmpl->params, td->head_req_pos = g->tmpl->head_req_pos;
    if (TemplateDef* ab = abbreviated_template(g->param_pos))
        td->params.insert(td->params.end(), ab->params.begin(), ab->params.end());
    td->trailing_req_pos = req_at;
    return td;
}

void Parser::bind_lambda_outer(GenericLambda* g, const ThinVec<PlainPair<u32, TArg>>& tb) {
    if (g->outer_cls && g->outer_cls->is_struct()) enter_class_scope(g->outer_cls);
    bind_template_params(g->outer_bindings);
    bind_template_params(tb);
    for (auto& [sym, e] : g->outer_names) {
        if (const Entry* x = lookup(sym); x && x->depth == depth() && x->p == e.p) continue;
        if (any_of(tb, [sym](const auto& b) { return b.first == sym; })) continue;
        declare(sym, e.kind, e.p, e.value, {});
    }
    for (u32 u : g->outer_usings) block_usings_.push_back({depth(), u});
    for (u32 u : g->outer_lib_usings) lib_usings_.push_back({depth(), u});
    if (!g->outer_usings.empty() || !g->outer_lib_usings.empty()) note_lookup_change();
}

void Parser::lambda_body(GenericLambda* g, Type* cls, Func* f, Vec<Var*>& params, u32 self_name, Type* self_ty,
                         ThinVec<PlainPair<u32, TArg>>& tb,
                         SrcLoc loc, Type* self_cls, u8 self_from) {
    bool self_copy = self_ty && (self_ty->kind != TypeKind::Ref || self_ty->copy_in);
    bool coro_copy = self_copy && cls->sd->coro_closure;
    SavedState s = save();
    Vec<LambdaCtx*> saved_lambdas = exchange(lambdas_, {});
    cur_ns_ = g->ns;
    pos_ = g->body_pos;
    push_scope();
    bind_lambda_outer(g, tb);
    Var* self = nullptr;
    for (Var* p : params)
        if (p->name == S_this) {
            p->name = sym_closure_;
            self = p;
        }
    if (!f->used_from) f->used_from = fn_;
    fn_ = f;
    add_va_param(f, params);
    f->params = params;
    f->locals.clear();
    push_floor_scope();
    bind_lambda_outer(g, tb);
    Override mf_depth(member_fn_depth_, g->outer_cls ? depth() : member_fn_depth_);
    Override mf_class(member_fn_class_, g->outer_cls ? g->outer_cls : member_fn_class_);
#if FTLC_CUDA
    Override mf(member_fn_, g->outer_cls ? g->member_fn : member_fn_);
#endif
    push_scope();
    bool caps_this = any_of(g->caps, [&](const auto& c) { return c.name == S_this; });
    cur_class_ = !caps_this && g->outer_cls && g->outer_cls->is_struct() ? g->outer_cls : nullptr;
    this_var_ = nullptr;
    declare_params(f, params, self);
    Stmt* outer = mk_stmt(StmtKind::Block, loc);
    if (!self && !g->caps.empty() && !params.empty() && unref(params[0]->ty)->is_struct()
        && unref(params[0]->ty)->sd == cls->sd) {
        Var* sp = add_local(interner().intern("__self_ptr"), ptr(cls), loc);
        Stmt* d = decl_stmt(sp, loc);
        d->expr = assign(var_ref(sp, loc), cast(addr_of(var_ref(params[0], loc)), ptr(cls)));
        outer->list().push_back(d);
        self = sp;
    }
    if (!self && !g->caps.empty()) fatal(loc, "a lambda with captures used where its closure object is not given");
    u32 self_off = 0;
    if (self_cls != cls) is_base_of(cls, self_cls, &self_off);
    auto object_ptr = [&](Expr* closure_ptr) {
        return self_cls == cls ? closure_ptr
                               : bin(ExprKind::Add, ptr(self_cls), cast(closure_ptr, ptr(char_type)),
                                     int_lit(-i64(self_off), long_type));
    };
    Var* obj_copy = nullptr;
    if (self_name && self_copy && self && self_cls != cls && !is_base_of(cls, self_cls, nullptr)) {
        Var* r = add_local(self_name, self_cls, loc);
        Vec<Expr*> one{deref(cast(var_ref(self, loc), ptr(cls)), loc)};
        Expr* c = construct(self_cls, var_ref(r, loc), one, loc);
        if (!c) fatal(loc, "cannot convert the closure to '{}'", Types::display(self_cls));
        Stmt* d = decl_stmt(r, loc);
        d->expr = c;
        outer->list().push_back(d);
        self_name = 0;
    }
    if ((self_name || coro_copy) && self_copy && self_from != 2 && self && self->ty->kind == TypeKind::Ptr) {
        obj_copy = add_local(interner().intern("__self_copy"), self_cls, loc);
        Stmt* d = decl_stmt(obj_copy, loc);
        Expr* orig = un(ExprKind::Deref, self_cls, object_ptr(var_ref(self, loc)));
        if (trivial_copy_type(self_cls) && trivially_destructible(self_cls)) {
            d->expr = assign(var_ref(obj_copy, loc), orig);
        } else {
            orig->xvalue = self_from == 1;
            Vec<Expr*> one{orig};
            d->expr = construct(self_cls, var_ref(obj_copy, loc), one, loc);
            if (elem_needs_dtor(self_cls)) live_.push_back({obj_copy, depth() + 1});
        }
        outer->list().push_back(d);
        if (coro_copy) {
            coro_self_copy_ = g, coro_self_name_ = self_name;
        } else {
            Var* sp = add_local(interner().intern("__self_ptr"), self->ty, loc);
            Stmt* d2 = decl_stmt(sp, loc);
            d2->expr = assign(var_ref(sp, loc), upcast(addr_of(var_ref(obj_copy, loc)), cls, true));
            outer->list().push_back(d2);
            self = sp;
        }
    }
    if (self_name) {
        Type* st = self_ty;
        if (obj_copy || self_copy) st = ref(self_cls), st->copy_in = true;
        Var* r = add_local(self_name, st, loc);
        Expr* self_e = obj_copy ? addr_of(var_ref(obj_copy, loc)) : object_ptr(var_ref(self, loc));
        Stmt* d = decl_stmt(r, loc);
        Expr* ve = var_node(r, r->ty, loc);
        d->expr = bin(ExprKind::Assign, r->ty, ve, self_e);
        outer->list().push_back(d);
    }
    for (auto& c : g->caps) {
        if (any_of(params, [&](Var* p) { return p->name == c.name; }))
            continue;
        const Field& fd = cls->sd->fields[c.field];
        Type* vt = c.by_ref ? fd.ty->base : fd.ty;
        bool copy = vt->is_class();
        if (c.name == S_this && !c.by_ref && (copy || (vt->kind == TypeKind::Ptr && vt->base->is_class()))) {
            Type* ct = copy && (fd.is_const || !f->mutable_lambda) ? Types::qual(vt, vt->cv | Type::cv_const) : vt;
            Var* r = add_local(interner().intern("__this"), copy ? ptr(ct) : vt, loc);
            Expr* self_e = var_node(self, self->ty, loc);
            Stmt* d = decl_stmt(r, loc);
            Expr* m = member(pointee_obj(cls, self_e), fd);
            d->expr = assign(var_ref(r, loc), copy ? cast(addr_of(m), r->ty) : m);
            outer->list().push_back(d);
            this_var_ = r;
            declare(S_this, EntryKind::Var, r, 0, loc);
            cur_class_ = copy ? vt : vt->base;
            continue;
        }
        Var* r = add_local(c.name, Types::ref(vt), loc);
        r->cap_ref = c.var && !c.var->is_temp;

        bool own = f->mutable_lambda || ((obj_copy || self_from == 2) && !(unref(self_ty)->cv & Type::cv_const));
        if (c.by_ref ? (fd.ty->pcv & Type::cv_const) != 0 : fd.is_const || !own) r->cv |= Var::obj_const;
        if (!c.by_ref && !fd.is_const && !own) r->cv |= Var::closure_const;
        if (c.by_ref ? (Types::pointee_cv(fd.ty) & Type::cv_volatile) != 0 : fd.is_volatile) r->cv |= Var::obj_vol;
        if (c.var && c.var->const_init) r->const_init = true, r->const_value = c.var->const_value;
        if (c.var && !c.var->is_temp && (c.var->sb_decl_ty() || (c.var->ty->kind == TypeKind::Ref && !c.var->ty->copy_in)))
            r->rare.own().sb_decl_ty = c.var->sb_decl_ty() ? c.var->sb_decl_ty() : c.var->ty;
        else if (c.var && !c.var->is_temp && !c.var->bf())
            r->rare.own().sb_decl_ty = Types::qual(c.var->ty->copy_in ? c.var->ty->base : c.var->ty, (c.var->is_const || (c.var->cv & Var::obj_const) ? Type::cv_const : 0)
                                                       | (c.var->cv & Var::obj_vol ? Type::cv_volatile : 0));
        else if (!c.by_ref && (!c.var || c.var->is_temp))
            r->rare.own().sb_decl_ty = Types::unqual(vt);
        Expr* self_e = var_node(self, self->ty, loc);
        Expr* m = member(pointee_obj(cls, self_e), fd);
        Stmt* d = decl_stmt(r, loc);
        Expr* ve = var_node(r, r->ty, loc);
        d->expr = bin(ExprKind::Assign, r->ty, ve, c.by_ref ? m : addr_of(m));
        outer->list().push_back(d);
    }
    pos_ = g->body_pos;
    outer->list().push_back(function_block(depth()));
    coro_self_copy_ = nullptr;
    f->body = outer;
    if (f->ty->base == auto_ret_) f->ty->base = void_type;
    pop_scope();
    pop_scope();
    leave_closure_body(s, saved_lambdas);
}

void Parser::skip_parens() {
    usize e = is(Tok::LParen) ? closer(pos_) : pos_;
    if (toks_[e].kind == Tok::Eof) fatal(toks_[e].loc(), "unbalanced parentheses");
    skip_to(e);
}

void Parser::deduce_return(Expr* e, bool parens, Var* id_var) {
    Type* t = e ? e->ty : void_type;
    Func* f = fn_;
    u8 rcv = e && e->kind != ExprKind::InitList && obj_const(e) ? Type::cv_const : 0;
    if (rcv && (f->ty->base == auto_ref_ret_ || f->ty->base == decltype_auto_ret_)) f->ret_cv |= Var::obj_const;
    u8 dcv = rcv | (f->ty->base == decltype_auto_ret_ && e && e->kind != ExprKind::InitList && obj_vol(e) ? Type::cv_volatile : 0);
    auto movable = [&] {
        return cxx() && e
            && (move_source(e).kind != MoveSource::None
                || (e->kind == ExprKind::Var && !e->var->global && owns_var(f, e->var) && !(e->var->cv & Var::obj_vol)
                    && !(e->ty->cv & Type::cv_volatile)));
    };
    if (f->ty->base == auto_ref_ret_) {
        if (cxx() && (f->ret_cv & Var::obj_const)) rcv |= Type::cv_const;
        bool xv = false;
        if (f->ty->rref && cxx() && e && t->kind != TypeKind::Ref) {
            const Expr* r = comma_last(e);
            xv = r->xvalue || (id_var && movable()) || !is_lvalue_expr(e);
            while (!xv && r->kind == ExprKind::Member) r = comma_last(r->a), xv = r->xvalue;
            xv |= move_source(e).kind != MoveSource::None;
        }
        f->ty->base = ref_cv(t, rcv);
        f->ty->base->rref = xv;
        return;
    }
    if (f->ty->base != decltype_auto_ret_) id_var = nullptr;
    Type* dt = id_var ? (id_var->sb_decl_ty() ? id_var->sb_decl_ty() : id_var->ty) : nullptr;
    if (dt && dt->kind == TypeKind::Ref && !dt->copy_in) {
        f->ty->base = dt;
        return;
    }
    if (dt && dt->kind != TypeKind::Ref) t = dt->is_class() ? dt : Types::unqual(dt);
    if (f->ty->base == decltype_auto_ret_ && parens && movable()) e->xvalue = true;
    const Expr* xl = e ? comma_last(e) : nullptr;
    bool xv = e && (e->xvalue || xl->xvalue);
    if (f->ty->base == decltype_auto_ret_ && e && !id_var && !xv && t->kind != TypeKind::Ref && t->kind != TypeKind::Void
        && (e->kind == ExprKind::Deref || (xl->kind == ExprKind::Deref && xl->is_lvalue())
            || (parens && e->is_lvalue() && !(e->kind == ExprKind::Var && e->var->prvalue)))) {
        f->ty->base = ref_cv(t, dcv);
        return;
    }
    if (f->ty->base == decltype_auto_ret_ && xv && t->kind != TypeKind::Ref && t->kind != TypeKind::Void
        && (xl->kind == ExprKind::Var || xl->kind == ExprKind::Deref || xl->kind == ExprKind::Member) && xl->is_lvalue()
        && !(xl->kind == ExprKind::Var && xl->var->prvalue)) {
        f->ty->base = dcv ? ref_cv(t, dcv) : Types::ref(t);
        f->ty->base->rref = true;
        return;
    }
    if (t->kind == TypeKind::Array)
        t = ptr(rcv && cxx() ? Types::qual(t->base, t->base->cv | Type::cv_const) : t->base);
    if (t->kind == TypeKind::Ref) t = t->base;
    if (t->kind == TypeKind::Func) t = ptr(e && e->kind == ExprKind::FuncRef ? visible_func_type(e->fn) : t);
    if ((f->ret_cv & Var::pointee_const) && cxx() && t->kind == TypeKind::Ptr && !t->mem_of && !t->nullp
        && !(t->pcv & Type::cv_const) && t->base->kind != TypeKind::Func)
        t = ptr(Types::qual(t->base, t->pcv | Type::cv_const));
    f->ty->base = Types::unqual(t);
    f->ret_cv &= u8(~Var::obj_const);
    if (t->is_aggregate()) {
        Var* r = new_var(sym_ret_, ptr(t));
        f->params.insert(f->params.begin(), r);
        f->locals.insert(f->locals.begin(), r);
        f->ty->params.insert(f->ty->params.begin(), r->ty);
        f->hidden++;
        ret_slot_ = r;
    }
}

void Parser::std_bind_rename(int qns) {
    u32 lib = interner().intern("__ftl_std_bind");
    if (!lookup(lib)) return;
    const Entry* e = lookup_q(qns, peek().sym);
    bool hidden = e && e->kind == EntryKind::Func && static_cast<Func*>(e->p)->hidden_in;
    if (e && !e->rt && !hidden && qns != qual_std) return;
    for (Type* c = qns != qual_std ? cur_class_ : nullptr; c && c->is_struct(); c = c->sd->outer)
        if (class_member_named(c, peek().sym)) return;
    if (qns != qual_std && peek(1).kind == Tok::LParen && peek(2).kind != Tok::LBrack && !bind_placeholder_ahead()
        && adl_finds_own(peek().sym))
        return;
    Tok k = peek(1).kind;
    if (k == Tok::Lt || (k == Tok::LParen && (qns == qual_std || !e || bind_placeholder_ahead() || std_bind_ahead())))
        toks_[pos_].sym = lib;
}
usize Parser::constrained_auto_at(usize k) const {
    usize s = k;
    if (toks_[k].kind == Tok::ColonColon && toks_[k + 1].kind == Tok::Ident) ++k;
    k = past_qualifier_ids(k);
    if (toks_[k].kind != Tok::Ident) return 0;
    ++k;
#if FTLC_CUDA
    if (toks_[k].kind == Tok::Lt && !(k = concept_args_end(k))) return 0;
#else
    if (toks_[k].kind == Tok::Lt)
        for (int d = 0; toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::LBrace && toks_[k].kind != Tok::Semi; ++k) {
            Tok t = toks_[k].kind;
            d += t == Tok::Lt || t == Tok::LParen ? 1 : t == Tok::Gt || t == Tok::RParen ? -1 : t == Tok::Shr ? -2 : 0;
            if (d <= 0 && (t == Tok::Gt || t == Tok::Shr)) {
                ++k;
                break;
            }
        }
#endif
    if (k > s && toks_[k].kind == Tok::Ident && toks_[k].sym == S_decltype && toks_[k + 1].kind == Tok::LParen
        && toks_[k + 2].kind == Tok::KwAuto && toks_[k + 3].kind == Tok::RParen)
        return k + 3;
    return k > s && toks_[k].kind == Tok::KwAuto ? k : 0;
}

void Parser::lambda_param_scope(Type* fty, ListRef<Var*> params) {
    push_scope();
    for (Var* p : params)
        if (p->name) declare(p->name, EntryKind::Var, p, 0, p->loc);
    declare_packs(packs_of(fty));
}

void Parser::lambda_trailing_ret(Type* fty, u8* cv, ListRef<Var*> params) {
    if (!accept(Tok::Arrow)) return;
    if (is_ident(S_decltype) && peek(1).kind == Tok::LParen && peek(2).kind == Tok::KwAuto && peek(3).kind == Tok::RParen) {
        pos_ += 4;
        fty->base = decltype_auto_ret_;
        return;
    }
    bool c = is(Tok::KwConst);
    usize k = toks_[pos_ + c].kind == Tok::KwAuto ? pos_ + c : constrained_auto_at(pos_ + c);
    usize a = k + 1 + (k && toks_[k + 1].kind == Tok::KwConst && toks_[k].kind == Tok::KwAuto);
    c |= a > k + 1;
    Tok m = k ? toks_[a].kind : Tok::Eof;
    usize b = a + (m == Tok::Amp || m == Tok::AmpAmp || m == Tok::Star);
    if (m == Tok::Star && toks_[b].kind == Tok::KwConst) ++b;
    if (k && (b == k + 1 || toks_[k].kind == Tok::KwAuto)
        && (toks_[b].kind == Tok::LBrace || (toks_[b].kind == Tok::Ident && toks_[b].sym == S_requires))) {
        pos_ = b;
        fty->base = toks_[k].kind == Tok::RParen ? decltype_auto_ret_ : b > a && m != Tok::Star ? auto_ref_ret_ : auto_ret_;
        if (m == Tok::AmpAmp) fty->rref = true;
        if (c) *cv |= m == Tok::Star ? Var::pointee_const : b > a ? Var::obj_const : 0;
        return;
    }
    lambda_param_scope(fty, params);
    fty->base = type_name();
    pop_scope();
    trailing_ret_ = true;
}
bool Parser::adl_finds_own(u32 name) {
    SavedState st = save();
    Expr* a = nullptr;
    ++decltype_depth_;
    softly([&] {
        pos_ += 2;
        return (a = assignment()) != nullptr;
    });
    --decltype_depth_;
    restore(st);
    Type* t = a && a->ty ? Types::unqual(unref(a->ty)) : nullptr;
    if (!t || !((t->is_struct() && t->sd && t->sd->user_class) || t->is_enum)) return false;
    Vec<Expr*> args{a};
    const AdlSet& as = adl_set(args);
    for (Type* c : as.classes)
        for (TemplateDef* td : c->sd ? member_templates_named(c->sd, name) : Vec<TemplateDef*>{})
            if (friend_tmpls_.contains(td) || (toks_[td->pos].kind == Tok::Ident && toks_[td->pos].sym == S_friend))
                return true;
    for (u32 ns : as.nss)
        if (const Entry* e = ns ? lookup_in(ns, name, false) : nullptr; e && !e->rt && e->kind == EntryKind::Template)
            return true;
    Vec<Func*> cands;
    adl_cands(name, args, nullptr, nullptr, cands);
    return any_of(cands, [&](const Func* f) {
        return (!f->runtime || (f->hidden_in && contains(as.classes, f->hidden_in->sd, &Type::sd)))
            && f->ty->params.size() > f->hidden && converts(a, f->ty->params[f->hidden]);
    });
}
}
}
