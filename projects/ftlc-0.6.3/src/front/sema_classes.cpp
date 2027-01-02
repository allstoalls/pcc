// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if FTLC_CUDA

#include "cuda/front/cuda.h"
#endif
#include "front/parser_impl.h"

namespace Ftl {

const Entry* Parser::frame_entry_in(const ClassSnap& cs, u32 sym) {
    if (!((cs.bloom[(sym >> 6) & 3] >> (sym & 63)) & 1)) return nullptr;
    auto it = std::lower_bound(cs.names.begin(), cs.names.end(), sym, [](const Pair<u32, Entry>& a, u32 b) {
        return a.first < b;
    });
    return it != cs.names.end() && it->first == sym ? &it->second : nullptr;
}

const Entry* Parser::frame_entry(u32 sym, bool visible_only) const {
    if (sym >= snap_syms_.size() || !snap_syms_[sym]) return nullptr;
    for (usize i = class_frames_.size(); i-- > 0;) {
        const ClassFrame& f = class_frames_[i];
        if (visible_only && f.depth < floor_) break;
        if (const Entry* e = frame_entry_in(*f.snap, sym)) return e;
    }
    return nullptr;
}

usize Parser::template_args_end(usize k) {
    if (toks_[k].kind != Tok::Lt || k < 2 || toks_[k - 1].kind != Tok::Ident) return 0;
    usize ae = targs_end(k);
    if (!ae) return 0;
    const Entry* en = lookup(toks_[k - 1].sym);
    Tok pre = toks_[k - 2].kind, post = toks_[ae].kind;
    auto trait_v = [&] {
        StringView nm = interner().name(toks_[k - 1].sym);
        return nm.ends_with("_v") && type_trait_name(nm.substr(0, nm.size() - 2));
    };
    if (pre == Tok::ColonColon && k >= 4 && toks_[k - 3].kind == Tok::Ident) {
        bool std_q = toks_[k - 3].sym == S_std && toks_[k - 4].kind != Tok::ColonColon;
        u32 qn = std_q ? 0 : qualifier_ns(k - 1, cur_ns_);
        const Entry* qe = toks_[k - 4].kind != Tok::ColonColon ? lookup(toks_[k - 3].sym) : nullptr;
        if (std_q || qn != cur_ns_ || (qe && qe->kind == EntryKind::Namespace)) {
            const Entry* m = lookup_in(qn, toks_[k - 1].sym);
#if FTLC_CUDA
            if (m ? m->kind == EntryKind::Template : trait_v()) return ae;
#else
            if (m ? m->kind == EntryKind::Template : std_q && trait_v()) return ae;
#endif
        }
    }
    if (!en && pre != Tok::ColonColon && trait_v()) return ae;
#if FTLC_CUDA
    return (en && (en->kind == EntryKind::Template || en->kind == EntryKind::Type)) || pre == Tok::KwTemplate
#else
    return (en && en->kind == EntryKind::Template) || pre == Tok::KwTemplate
#endif
            || (pre == Tok::ColonColon && (post == Tok::LParen || post == Tok::LBrace || post == Tok::ColonColon)
                && (k < 4 || !lt_compares(k, nullptr)))
        ? ae
        : 0;
}

usize Parser::initializer_end(usize k) {
    for (int d = 0;; ++k) {
        Tok tk = toks_[k].kind;
        if (tk == Tok::Eof || (d == 0 && (tk == Tok::Semi || tk == Tok::Comma))) return k;
        if (usize ae = template_args_end(k)) {
            k = ae - 1;
            continue;
        }
        d += nesting(tk);
    }
}

enum class SpecialMember : u8 { None, CopyCtor, MoveCtor, CopyAssign, MoveAssign };
static SpecialMember special_member_kind(const StructDef* sd, const Func* m) {
    usize h = m->hidden + (m->xobj ? 1 : 0);
    if (m->tmpl_inst || !m->ty || (!m->is_ctor && m->method != S_assign) || m->ty->params.size() <= h)
        return SpecialMember::None;
    usize n = m->ty->params.size() - h;
    for (usize i = 1; i < n; ++i)
        if (m->is_ctor ? i >= m->defaults.size() || !m->defaults[i] : true) return SpecialMember::None;
    Type* p = m->ty->params[h];
    bool ref = p->kind == TypeKind::Ref && !p->copy_in;
    Type* c = p->kind == TypeKind::Ref ? p->base : p;
    if (!c->is_struct() || c->sd != sd || (m->is_ctor && !ref)) return SpecialMember::None;
    bool rv = ref && p->rref;
    return m->is_ctor ? (rv ? SpecialMember::MoveCtor : SpecialMember::CopyCtor)
                      : (rv ? SpecialMember::MoveAssign : SpecialMember::CopyAssign);
}
static bool same_self_param(Type* a, Type* b) {
    if (a == b) return true;
    if (a->kind != b->kind) return false;
    if (a->kind != TypeKind::Ref) return true;
    return a->rref == b->rref && a->base->cv == b->base->cv;
}
static u8 sm_bit(SpecialMember k) {
    return k == SpecialMember::CopyCtor ? SmCopyCtor : k == SpecialMember::CopyAssign ? SmCopyAssign
         : k == SpecialMember::MoveCtor ? SmMoveCtor : 0;
}
static u8 special_kinds(const StructDef* sd, bool user_only) {
    u8 r = 0;
    for (Func* m : sd->methods)
        if (!(user_only && m->implicit)) r |= u8(1u << u8(special_member_kind(sd, m)));
    return r & u8(~1u);
}
static bool has_kind(u8 kinds, SpecialMember k) { return (kinds >> u8(k)) & 1; }
static bool no_implicit_move(const StructDef* sd) {
    return (sd->dtor && !sd->dtor->implicit) || special_kinds(sd, true) || sd->sm.declared;
}
static bool is_assign(SpecialMember k) { return k == SpecialMember::CopyAssign || k == SpecialMember::MoveAssign; }

void Parser::drop_base_copy_assigns(Type* cls, Vec<Func*>& cands) const {
    if (std::ranges::contains(cls->sd->using_members, S_assign)) return;
    erase_if(cands, [&](Func* m) { return m->cls && m->cls->is_struct() && m->cls->sd != cls->sd; });
}

Expr* Parser::noted_call(usize rec, Expr* call) {
    if (rec < view_calls_.size() && call && call->kind == ExprKind::Call && call->fn
        && !(view_calls_[rec].object && !call->fn->cls))
        view_calls_[rec].callee = call->fn;
    return call;
}

Type* Parser::array_minus_cv(Type* a, u8 cv) {
    Type* b = a->base;
    if (b->kind == TypeKind::Array && !b->cv) {
        Type* nb = array_minus_cv(b, cv);
        return nb ? Types::array(nb, a->count) : nullptr;
    }
    if ((b->cv & cv) != cv) return nullptr;
    u8 rest = b->cv & ~cv;
    return Types::array(rest ? Types::qual(Types::unqual(b), rest) : Types::unqual(b), a->count);
}

TemplateDef* Parser::member_var_template_ooc(TemplateDef* td, usize* init) {
    Type* owner = td->owner;
    TemplateDef* ct = owner && owner->is_struct() && owner->sd ? owner->sd->tmpl : nullptr;
    if (!ct) return nullptr;
    for (TemplateDef* m : ct->members) {
        if (!m->static_data || !m->outer || m->name != td->name || m->params.size() != td->params.size()
            || m->outer->params.size() != owner->sd->bindings.size())
            continue;
        usize q = decl_qual_at(m->pos, ct->name), e = q ? angle_end(q + 1) : 0;
        if (!e || toks_[e + 1].kind != Tok::Ident || toks_[e + 1].sym != td->name
            || (toks_[e + 2].kind != Tok::Assign && toks_[e + 2].kind != Tok::LBrace)
            || !written_for_instance(m, m->outer, owner))
            continue;
        *init = e + 3;
        return m;
    }
    return nullptr;
}

void Parser::define_pending_var_templates() {
    Vec<PendingVarTmpl> pending = std::move(vtmpl_pending_);
    for (PendingVarTmpl& pv : pending) {
        TemplateDef* td = pv.td;
        usize var_init = td->var_init;
        Vec<TArg> spec_args;
        TemplateDef* spec = td->partials.empty() ? nullptr : pick_partial(td, pv.args, spec_args);
        if (spec) var_init = spec->var_init;
        TemplateDef* ooc = var_init || spec ? nullptr : member_var_template_ooc(td, &var_init);
        if (!var_init)
            fatal(pv.loc, "static member variable template '{}' is used but never defined",
                  String(interner().name(td->name)));
        ThinVec<PlainPair<u32, TArg>> b;
        pair_params((spec ? spec : ooc ? ooc : td)->params, spec ? spec_args : pv.args, b);
        if (ooc)
            pair_params(ooc->outer->params, td->owner->sd->bindings, b);
        SavedState st = save();
        push_floor_scope();
        cur_ns_ = td->ns;
        enter_class_scope(td->owner);
        cur_class_ = td->owner;
        bind_template_params(b);
        fn_ = global_init_func();
        this_var_ = nullptr;
        pos_ = var_init;
        usize tmark = temps_.size();
        bool brace = toks_[pos_ - 1].kind == Tok::LBrace || is(Tok::LBrace);
        if (toks_[pos_ - 1].kind == Tok::LBrace) --pos_;
        Expr* init = brace ? initializer() : assignment();
        Var* g = pv.g;
        if (brace && init->args().empty() && !g->ty->is_class()) init->args().push_back(cast(int_lit(0, int_type, pv.loc), g->ty));
        Expr* c = g->ty->is_class() ? init_object(g, init, pv.loc)
            : g->ty->is_scalar()    ? assign(var_ref(g, pv.loc), cast(rvalue(brace ? init->args()[0] : init), g->ty))
                                    : assign(var_ref(g, pv.loc), brace ? init->args()[0] : init);
        global_init_->body->list().push_back(expr_stmt(c, pv.loc));
        global_temps(tmark, pv.loc);
        pop_scope();
        restore(st);
    }
}

#if FTLC_CUDA
static String instance_spelling(StringView name, const Vec<TArg>& args) {
    String s(name);
    for (const TArg& a : args) s += (&a == &args[0] ? "<" : ",") + (a.ty ? Types::str(a.ty) : std::to_string(a.value));
    return s + ">";
}

#endif
Expr* Parser::var_template_ref(TemplateDef* td, SrcLoc loc) {
    tree_lossy_ = true;
    usize var_init = td->var_init;
    TemplateDef* ooc = var_init ? nullptr : member_var_template_ooc(td, &var_init);
    Vec<TArg> targs = template_args(td, parse_template_arg_list(td));
#if FTLC_CUDA
    if (sfinae_fail_ && soft_depth > 0) bail();
#endif
    if (!var_init && (in_runtime() || !td->owner || !td->owner->is_struct() || any_dependent(targs)))
        fatal(loc, "static member variable template '{}' is used before its definition",
              String(interner().name(td->name)));
    Vec<TArg> spec_args;
    bool skip_spec = td->partials.empty() || (var_init && (!td->owner || any_dependent(targs)));
    TemplateDef* spec = skip_spec ? nullptr : pick_partial(td, targs, spec_args);
    if (spec) var_init = spec->var_init, ooc = nullptr;
    auto tkey = [&](const char* kind) { return kind + std::to_string(reinterpret_cast<uptr>(td)) + ":" + targ_key(targs); };
    u32 obj_align = 0;
    auto new_object = [&](Type* t) {
        Var* g = new_global("__vtmpl" + std::to_string(var_tmpl_objects_.size()), t);
        g->loc = loc;
#if FTLC_CUDA
        if (Cuda::on() && !td->runtime) [[unlikely]] place_device_instance(td, g, targs);
#endif
        g->align = u16(max<u32>(g->align, obj_align));
        String shown(interner().name(td->name));
        for (usize i = 0; i < targs.size(); ++i)
            shown += (i ? ", " : "<") + (targs[i].ty ? Types::gxx_display(targs[i].ty)
                                         : targ_value_text(targs[i], targs[i].vty ? Types::unqual(targs[i].vty) : nullptr, 0, nullptr));
        vtmpl_names_[g] = shown + ">";
        return g;
    };
    if (vtmpl_any_pending_ && var_init && !any_dependent(targs))
        if (auto it = var_tmpl_objects_.find(tkey("pending:")); it != var_tmpl_objects_.end())
            return var_ref(it->second, loc);
    if (!var_init) {
        vtmpl_any_pending_ = true;
        Var*& g = var_tmpl_objects_[tkey("pending:")];
        if (!g) {
            SavedState st = save();
            push_floor_scope();
            cur_ns_ = td->ns;
            enter_class_scope(td->owner);
            cur_class_ = td->owner;
            ThinVec<PlainPair<u32, TArg>> b;
            pair_params((spec ? spec : td)->params, spec ? spec_args : targs, b);
            bind_template_params(b);
            pos_ = (spec ? spec : td)->pos;
            auto vds = decl_spec();
            Type* vt = vds.ty;
            obj_align = vds.align;
            while (accept(Tok::Star)) {
                vt = ptr(vt);
                while (accept(Tok::KwConst) || accept(Tok::KwVolatile)) {}
            }
            pop_scope();
            restore(st);
            if (vt->kind == TypeKind::Array || vds.is_auto)
                fatal(loc, "static member variable template '{}' is used before its definition",
                      String(interner().name(td->name)));
            g = new_object(Types::unqual(vt));
        }
        if (!(cxx() && unevaluated()) && vtmpl_used_.insert(g).second) vtmpl_pending_.push_back({td, targs, g, loc});
        return var_ref(g, loc);
    }
    ThinVec<PlainPair<u32, TArg>> b;
    pair_params((ooc ? ooc : td)->params, targs, b);
    usize decl_pos = td->pos;
    if (ooc) {
        decl_pos = ooc->pos;
        pair_params(ooc->outer->params, td->owner->sd->bindings, b);
    }
    bool any_dep = any_dependent(targs);
    bool placeholder = any_of(targs, [](const TArg& a) { return !a.ty && !a.tt() && a.vph; });
    if (!any_dep && !placeholder && td->constraints() && !check_constraints(td, targs)) {
        if (sfinae_) return sfinae_fail_ = true, int_lit(0, int_type, loc);
        fatal(loc, "template constraint failure for '{}'", String(interner().name(td->name)));
    }
    TemplateDef* primary = td;
    Vec<TArg> out;
    if (TemplateDef* ps = any_dep ? nullptr : pick_partial(primary, targs, out)) {
        td = ps;
        b.clear();
        pair_params(ps->params, out, b);
    }
    SavedState st = save();
    auto done = [&](Var* g) {
        if (g->is_const && g->ty->is_class() && !(g->ty->cv & Type::cv_const))
            g->ty = Types::qual(g->ty, Type::cv_const);
        pop_scope();
        restore(st);
        if (vtmpl_any_extern_ && !g->undefined)
            if (auto it = var_tmpl_objects_.find(tkey("extern:")); it != var_tmpl_objects_.end() && it->second->undefined) {
                Var* ev = it->second;
                ev->alias = g, ev->undefined = false;
                std::erase(prog_.globals, ev);
                prog_.global_aliases.push_back(ev);
            }
        return g->tls_dyn ? use_var(g, loc) : var_ref(g, loc);
    };
    push_floor_scope();
    no_gt_ = false;
    cur_ns_ = td->ns;
    cur_class_ = body_class_ = nullptr, this_var_ = nullptr;
    if (primary->owner && primary->owner->is_struct()) {
        enter_class_scope(primary->owner);
        cur_class_ = primary->owner;
    }
    bind_template_params(b);
    pos_ = td == primary ? decl_pos : td->pos;
    auto vds = decl_spec();
    Type* vt = vds.ty;
    obj_align = vds.align;
    bool deduced = vds.is_auto && !is(Tok::Star);
    u8 vcv = spec_cv_;
    bool is_ptr_decl = is(Tok::Star);
    usize mp = past_qualifier_ids(pos_ + is(Tok::ColonColon));
    if (is(Tok::LParen) || (mp > pos_ && toks_[mp].kind == Tok::Star && td == primary)) {
        u32 nm = 0;
        vt = declarator(Types::qual(vt, vcv), &nm, nullptr);
        vcv = 0;
    }
    while (accept(Tok::Star)) {
        vt = ptr(Types::qual(vt, vcv));
        for (vcv = 0; is(Tok::KwConst) || is(Tok::KwVolatile);)
            vcv |= next().kind == Tok::KwConst ? Type::cv_const : Type::cv_volatile;
    }
#if FTLC_CUDA
    if (vt->kind == TypeKind::Func && !is(Tok::Amp) && !is(Tok::AmpAmp) && !any_dep) {
        Func*& f = var_tmpl_funcs_[tkey("fn:")];
        if (!f) {
            f = arena().make<Func>();
            f->name = interner().intern(instance_spelling(interner().name(primary->name), targs));
            f->loc = loc, f->ty = vt, f->is_noexcept = vt->nx, f->ns = primary->ns;
        }
        pop_scope();
        restore(st);
        Expr* r = mk(ExprKind::FuncRef, vt, loc);
        r->fn = f;
        return r;
    }
#endif
    usize e = !is(Tok::Ident)    ? 0
        : peek(1).kind == Tok::LBrack ? pos_ + 1
        : td != primary && peek(1).kind == Tok::Lt ? angle_end(pos_ + 1)
                                                   : 0;
    if (e && toks_[e].kind == Tok::LBrack) {
        pos_ = e;
        vt = array_suffix(Types::qual(vt, vcv));
        vcv = 0;
    }
#if FTLC_CUDA
    if (any_dep && in_pattern_ && !deduced && vt->is_integer()) {
        pop_scope();
        restore(st);
        return dependent_value_ref(loc);
    }
#endif
    bool ref_decl = is(Tok::Amp) || is(Tok::AmpAmp);
#if FTLC_CUDA
    const bool bound_once = cxx() && !any_dep && (ref_decl || vt->kind == TypeKind::Ref || vds.decltype_auto);
    u32 own_name = 0;
    Type* declared = bound_once && ref_decl ? declarator(Types::qual(vt, vcv), &own_name, nullptr) : vt;
    if (!any_dep && !deduced && vt->is_scalar() && !sfinae_ && soft_depth <= 0)
        for (u32 i = 0; i < vtmpl_open_n_; ++i)
            if (vtmpl_open_[i].first == primary && same_targs(vtmpl_open_[i].second, targs)) {
                pop_scope();
                restore(st);
                return cast(int_lit(0, int_type, loc), Types::unqual(vt));
            }
    vtmpl_open_.resize(vtmpl_open_n_++);
    vtmpl_open_.push_back({primary, targs});
    struct Close {
        u32& n;
        ~Close() { --n; }
    } close_open{vtmpl_open_n_};
#else
    bool rref_decl = is(Tok::AmpAmp);
#endif
    pos_ = td == primary ? var_init : td->var_init;
    if (vds.is_extern && is(Tok::Semi) && !any_dep) {
        Var*& g = var_tmpl_objects_[tkey("extern:")];
        if (!g) {
            g = new_object(Types::unqual(vt)), g->name = primary->name, g->undefined = vtmpl_any_extern_ = true;
#if FTLC_CUDA
            g->is_const = (vcv & Type::cv_const) != 0;
#else
            g->is_const = vds.is_const;
#endif
            for (usize k = pos_; k-- > td->pos;)
                if (toks_[k].kind == Tok::Ident && toks_[k].sym == primary->name) {
                    g->loc = toks_[k].loc();
                    break;
                }
        }
        return done(g);
    }
#if FTLC_CUDA
#else
    bool paren_ref = vds.decltype_auto && is(Tok::LParen) && toks_[closer(pos_) + 1].kind == Tok::Semi;
    if (cxx() && ((ref_decl && !deduced) || paren_ref) && !any_dep && !is(Tok::LBrace)) {
        Expr* init = assignment();
        if (paren_ref && init->kind == ExprKind::Int && init->var) init = var_ref(init->var, loc);
        if (init->is_lvalue() && !has_effects(init) && !(paren_ref && (init->xvalue || comma_last(init)->xvalue))) {
            pop_scope();
            restore(st);
            if (decltype_depth_) {
                Type* rt = paren_ref ? Types::qual(init->ty, obj_const(init) ? Type::cv_const : 0)
                                     : Types::qual(vt, vcv);
                vtmpl_ref_ = {init, ref(rt)};
                vtmpl_ref_.second->rref = rref_decl;
            }
            return init;
        }
        pos_ = td == primary ? var_init : td->var_init;
    }
#endif
    struct InitRedirect {
        Func*& slot;
        Func* saved;
        bool& vt;
        bool sv_vt;
        ~InitRedirect() { slot = saved, vt = sv_vt; }
    } redirect{global_init_, global_init_, in_vtmpl_, exchange(in_vtmpl_, true)};
    if (vds.is_tls && cxx() && !in_runtime()) global_init_ = tls_lazy_func(loc);
    if (is(Tok::Ident) && (peek().sym == sym_load_ || peek().sym == sym_load_lax_) && !any_dep) {
        --pos_;
        Var*& g = var_tmpl_objects_[tkey("load:")];
        if (!g) g = load_variable(td->name, vt, deduced, true, loc);
        return done(g);
    }
#if FTLC_CUDA
    if (const String key = bound_once ? tkey("ref:") : String(); bound_once && !vtmpl_values_.contains(key)) {
        if (auto it = var_tmpl_objects_.find(key); it != var_tmpl_objects_.end()) return done(it->second);
        Override in_start(fn_, global_init_func());
        Override evaluated(decltype_depth_, 0);
        Override no_this(this_var_, nullptr);
        const usize from = pos_, mark = temps_.size();
        const bool braces = toks_[pos_ - 1].kind == Tok::LBrace;
        pos_ -= braces;
        const bool parens = !braces && paren_init(vds.decltype_auto);
        Expr* init = initializer();
        Vec<Expr*> none;
        Type* first = nullptr;
        u8 pointee = 0;
        bool paren = false;
        if (vds.is_auto)
            declared_type(vds, declared, pointee, init, none, paren, first, primary->name, loc, !braces, parens);
        if (declared->kind == TypeKind::Ref) {
            ref_array_elems(declared, init);
            Var* g = new_object(declared);
            g->tls = vds.is_tls;
            var_tmpl_objects_[key] = g;
            if (vds.is_constinit) constinit_vars_.insert(g);
            if (Expr* c = static_ref_init(g, init, loc)) {
                push_static_init(g, c, loc, !g->tls, false);
                g->tls_dyn = g->tls;
            }
            global_temps(mark, loc);
            return done(g);
        }
        vtmpl_values_.insert(key);
        temps_.resize(mark);
        pos_ = from;
    }
#endif
    bool declared_constexpr = false;
    for (usize k = td == primary ? decl_pos : td->pos; k-- > 0 && (toks_[k].kind == Tok::KwConstexpr || toks_[k].kind == Tok::KwInline
                                      || toks_[k].kind == Tok::KwStatic
                                      || (toks_[k].kind == Tok::Ident && toks_[k].sym == S_constinit));)
        declared_constexpr |= toks_[k].kind == Tok::KwConstexpr;
    bool mutable_var = cxx() && !any_dep && !in_runtime() && !declared_constexpr && !vds.is_const && !deduced
        && (vt->is_scalar() || vt->is_string());
    bool once = cxx() && !any_dep && !in_runtime()
#if FTLC_CUDA
        && (vt->is_struct() || (deduced && is(Tok::LBrack) && !vtmpl_values_.contains(tkey(""))) || mutable_var);
#else
        && (vt->is_struct() || (deduced && toks_[pos_].kind == Tok::LBrack) || mutable_var);
#endif
    String once_key;
#if FTLC_CUDA
    if (once || (cxx() && deduced && !any_dep && !in_runtime())) {
#else
    if (once) {
#endif
        once_key = tkey("");
        if (auto it = var_tmpl_objects_.find(once_key); it != var_tmpl_objects_.end()) return done(it->second);
#if FTLC_CUDA
    }
    if (once) {
#endif
        fn_ = global_init_func(), decltype_depth_ = 0;
        this_var_ = nullptr;
    }
    Var* early = nullptr;
    if (once && !deduced && vt->is_struct()) {
        early = new_object(vt);
        var_tmpl_objects_[once_key] = early;
    }
    bool memo = cxx() && !once && !any_dep && !in_pattern_ && (declared_constexpr || vds.is_constexpr) && !deduced
        && vt->is_integer() && !vt->is_enum;
    bool lib = in_runtime();
    String memo_key;
    bool memo_hit = false;
    i64 memo_was = 0;
    if (memo) {
        memo_key = tkey("");
        if (auto it = var_tmpl_values_.find(memo_key); it != var_tmpl_values_.end() && lib && verify_memos()) [[unlikely]]
            memo_hit = true, memo_was = it->second;
        else if (it != var_tmpl_values_.end()) {
            pop_scope();
            restore(st);
            vtmpl_const_key_ = memo_key;
            return vtmpl_const_expr_ = int_lit(it->second, vt, loc);
        }
    }
#if FTLC_CUDA
    struct Busy {
        Vec<String>& all;
        bool in = false;
        ~Busy() { if (in) all.pop_back(); }
    } busy{vtmpl_busy_};
    if (memo && !memo_hit) {
        if (soft_depth > 0 && std::ranges::contains(vtmpl_busy_, memo_key)) {
            pop_scope();
            restore(st);
            ++access_asked_, ++circular_;
            sfinae_fail_ = true;
            return int_lit(0, vt, loc);
        }
        vtmpl_busy_.push_back(memo_key), busy.in = true;
    }
#endif
    bool const_dyn = cxx() && !once && !any_dep && !in_runtime() && !in_pattern_ && !declared_constexpr
        && !vds.is_constexpr && !deduced && vt->is_scalar();
    if (const_dyn) {
        once_key = tkey("dyn:");
        if (auto it = var_tmpl_objects_.find(once_key); it != var_tmpl_objects_.end()) return done(it->second);
    }
    usize init_at = pos_, tmark = temps_.size();
    bool no_init = is(Tok::Semi);
    if (vt->kind == TypeKind::Array && !any_dep
        && (toks_[pos_ - 1].kind == Tok::LBrace || is(Tok::LBrace) || no_init || is(Tok::StrLit))) {
        Var*& g = var_tmpl_objects_[tkey("arr:")];
        if (!g) {
            if (toks_[pos_ - 1].kind == Tok::LBrace) pos_ -= 1;
            Expr* list = nullptr;
            {
                bool at_startup = cxx() && vt->elem()->is_class() && !declared_constexpr && !vds.is_constexpr;
                Override in_init(fn_, at_startup ? global_init_func() : fn_);
                list = no_init ? mk(ExprKind::InitList, void_type, loc) : initializer();
            }
            vt = complete_array(vt, list);
            g = new_object(vt);
            bool dyn = false;
            if (is_ctor_class_array(vt, list)) {
                Override sv_fn(fn_, global_init_func());
                Expr* c = class_array_init(var_ref(g, loc), list, loc, list->args().empty());
                if ((dyn = !const_eval_into(g, c, g->data())))
                    global_init_->body->list().push_back(
                        expr_stmt(register_static_dtor(g, constinit_dynamic(g, c, loc), loc), loc));
            } else if (Expr* chk = check_init(vt, list); constant_init(chk)) {
                write_const(g, vt, chk, 0);
            } else if (Expr* seq = elementwise_init(var_ref(g, loc), chk, loc); !seq || !const_eval_into(g, seq, g->data()))
                fatal(loc, "a variable template array's initializer must be constant");
            g->has_init = true;
            g->is_const = declared_constexpr || vds.is_constexpr || vds.is_const;
            g->ro_image = g->is_const && !dyn;
        }
        return done(g);
    }
    const bool memo_auto = deduced && !ref_decl && cxx() && !any_dep && !lib && !in_pattern_ && (declared_constexpr || vds.is_constexpr);
    if (memo_auto) {
        const String key = tkey("");
        if (auto it = var_tmpl_autos_.find(key); it != var_tmpl_autos_.end()) {
            pop_scope();
            restore(st);
            vtmpl_const_key_ = key;
            return vtmpl_const_expr_ = int_lit(it->second.second, it->second.first, loc);
        }
    }
parse_init:
    Expr* init;
    if (toks_[pos_ - 1].kind == Tok::LBrace || is(Tok::LBrace) || no_init) {
        if (toks_[pos_ - 1].kind == Tok::LBrace) pos_ -= 1;
        Expr* list = no_init ? mk(ExprKind::InitList, void_type, loc) : initializer();
        if (vt->is_vector()) {
            Var* tmp = owned_temp(vt, loc);
            Vec<Expr*> none;
            Expr* vi = vector_init(tmp, none, list, loc);
            init = comma(vi, var_ref(tmp, loc));
        } else if (vt->is_class()) {
            Var* tmp = prvalue_temp(vt, loc);
            init = comma(list_init(vt, var_ref(tmp, loc), list, loc), var_ref(tmp, loc));
        } else if (vt->is_string() && list->args().empty()) {
            init = str_literal("", loc);
        } else {
            init = list->args().empty() ? cast(int_lit(0, int_type, loc), vt) : list->args()[0];
        }
    } else {
        init = assignment();
    }
#if FTLC_CUDA
    if (once && deduced && !mutable_var && !init->ty->is_struct()) {
        once = false;
        vtmpl_values_.insert(once_key);
        if (temps_.size() > tmark) temps_.resize(tmark);
        fn_ = st.fn_, decltype_depth_ = st.decltype_depth_, this_var_ = nullptr;
        pos_ = init_at;
        goto parse_init;
    }
#endif
    bool deduced_once = !once && deduced && cxx() && !any_dep && !in_runtime() && !in_pattern_ && !const_dyn && init->ty;
    bool constexpr_class = deduced_once && (declared_constexpr || vds.is_constexpr) && init->ty->is_struct()
        && !init->ty->is_owning();
    bool dynamic_auto = deduced_once && !declared_constexpr && !vds.is_constexpr && !ref_decl && init->ty->kind != TypeKind::Array
        && init->ty->kind != TypeKind::Ref && (init->ty->is_scalar() || init->ty->is_struct());
    if (constexpr_class || dynamic_auto) {
        once = true;
        if (dynamic_auto) mutable_var = !init->ty->is_struct();
        once_key = tkey("");
        if (temps_.size() > tmark) temps_.resize(tmark);
        if (auto it = var_tmpl_objects_.find(once_key); it != var_tmpl_objects_.end()) return done(it->second);
        fn_ = global_init_func(), decltype_depth_ = 0;
        this_var_ = nullptr;
        pos_ = init_at;
        goto parse_init;
    }
    if (once && ((deduced ? init->ty : vt)->is_struct() || mutable_var)) {
        Var* g = early ? early : new_object(deduced ? init->ty : vt);
        g->tls = vds.is_tls && !in_runtime();
        if (vds.is_constinit) constinit_vars_.insert(g);
        Expr* c = g->ty->is_class() ? init_object(g, init, loc)
            : g->ty->is_scalar()    ? assign(var_ref(g, loc), cast(rvalue(init), g->ty))
                                    : assign(var_ref(g, loc), init);
        if (deduced && (vds.is_const || (vcv & Type::cv_const))) {
            g->ty = Types::qual(g->ty, Type::cv_const);
            g->is_const = true;
        }
        if (!g->ty->is_owning() && const_eval_into(g, c, g->data())) {
            g->has_init = true;
            g->const_agg = g->is_const = !mutable_var
                && (declared_constexpr || (vds.is_constexpr && !vds.is_constinit) || vds.is_const
                    || ((vcv | g->ty->cv) & Type::cv_const));
            g->ro_image = g->is_const && (declared_constexpr || vds.is_constexpr);
            static_dtor_only(g, static_objs_.size(), loc, false, false);
        } else {
#if FTLC_CUDA
            push_static_init(g, register_static_dtor(g, constinit_dynamic(g, c, loc), loc), loc, !g->tls, false);
#else
            global_init_->body->list().push_back(expr_stmt(register_static_dtor(g, constinit_dynamic(g, c, loc), loc), loc));
#endif
            g->tls_dyn = g->tls;
            if (vds.is_const && g->ty->is_class()) g->ty = Types::qual(g->ty, Type::cv_const);
        }
        global_temps(tmark, loc);
        var_tmpl_objects_[once_key] = g;
        return done(g);
    }
    if (const_dyn) {
        Expr* r = cast(rvalue(init), vt);
        ConstVal c = once ? ConstVal{} : const_value(r);
        bool k = c.kind == ConstVal::Int || c.kind == ConstVal::Float;
        i64 iv = c.i;
        if (k && vt->is_integer() && !vt->is_enum) {
            Var* g = new_object(vt);
            iv = wrap_int(iv, vt);
            write_const(g, vt, int_lit(iv, vt, loc), 0);
            g->has_init = g->is_const = g->const_init = g->ro_image = true;
            g->const_value = iv;
            var_tmpl_objects_[once_key] = g;
            return done(g);
        }
        if (!k) {
            if (!once) {
                once = true;
                fn_ = global_init_func(), decltype_depth_ = 0;
                this_var_ = nullptr;
                pos_ = init_at;
                if (temps_.size() > tmark) temps_.resize(tmark);
                goto parse_init;
            }
            Var* g = new_object(vt);
            g->is_const = true;
#if FTLC_CUDA
            push_static_init(g, assign(var_ref(g, loc), r), loc, true, false);
#else
            global_init_->body->list().push_back(expr_stmt(assign(var_ref(g, loc), r), loc));
#endif
            global_temps(tmark, loc);
            var_tmpl_objects_[once_key] = g;
            return done(g);
        }
    }
    pop_scope();
    restore(st);
    bool is_const = declared_constexpr || vds.is_constexpr || (vcv & Type::cv_const) || (!is_ptr_decl && vds.is_const);
    if (vt->is_struct()) {
        if (is_const) vtmpl_const_expr_ = init;
        return init;
    }
    if (deduced && ref_decl && init->is_lvalue()) return init;
    Expr* r = deduced ? rvalue(init) : cast(rvalue(init), vt);
    i64 v = 0;
    bool known = (memo || (deduced && is_const && !any_dep && !in_pattern_ && r->ty->is_integer() && !r->ty->is_enum))
        && const_eval(r, &v);
    if (memo_hit && (!known || v != memo_was)) fatal(loc, "internal: variable template memo disagrees");
    if (known && memo) var_tmpl_values_[memo_key] = v;
    else if (known && memo_auto) var_tmpl_autos_[tkey("")] = {r->ty, v};
    else if (memo && !lib && !unevaluated()) constexpr_failed(primary->name, loc);
    if (known && is_const && r->ty->is_integer() && r->kind != ExprKind::Int) r = int_lit(v, r->ty, loc);
    if (is_const) {
        vtmpl_const_expr_ = r;
        if (!any_dep) vtmpl_const_key_ = memo ? memo_key : tkey("");
    }
    return r;
}

Expr* Parser::vtmpl_object(Expr* e, SrcLoc loc) {
    Var*& g = var_tmpl_objects_["addr:" + vtmpl_const_key_];
    if (!g) {
        Var* v = new_global("__vtmpl" + std::to_string(var_tmpl_objects_.size()), Types::qual(e->ty, Type::cv_const));
        v->loc = loc;
        if (!const_eval_into(v, assign(var_ref(v, loc), e), v->data())) {
            if (x87_ld() || !e->ty->is_float() || const_value(e).kind != ConstVal::Float) return nullptr;
            v->data().assign(e->ty->size, 0);
            write_const(v, e->ty, e, 0);
        }
        v->has_init = v->is_const = v->const_agg = v->ro_image = true;
        g = v;
    }
    return var_ref(g, loc);
}

Expr* Parser::construct(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind k) {
    if (view_on_) [[unlikely]]
        return construct_noted(cls, obj, args, loc, k);
    if (args.size() == 1 && obj && is_sf(cls) && args[0]->kind != ExprKind::InitList && !same_sf(args[0]->ty, cls)
        && (!args[0]->ty->is_struct() || is_sf(args[0]->ty)))
        return copy_into(obj, explicit_cast(args[0], cls), loc, true);
    if (args.size() == 1 && cxx() && obj && k == InitKind::Direct && args[0]->kind == ExprKind::InitList
        && !args[0]->args().empty() && cls->is_struct() && cls->sd && cls->sd->user_class && !cls->sd->is_union
        && !has_user_ctor(cls) && !cls->sd->polymorphic && cls->sd->vbases.empty() && !cls->sd->inherit_ctors
        && cls->sd->member_templates.empty() && !probe_list(args[0], [&] {
               Var* t = new_temp(Types::unqual(cls), loc);
               return list_init(Types::unqual(cls), var_ref(t, loc), args[0], loc, InitKind::List) != nullptr;
           }))
        return aggregate_init(obj, paren_args(args, loc));
    if (sfinae_ && obj && obj->kind == ExprKind::Var && obj->var->prvalue && cls->is_struct() && cls->sd->polymorphic
        && first_pure(cls) && sfinae_fails(true))
        return obj;
    Func* sv = last_ctor_;
    last_ctor_ = nullptr;
    Expr* r = nullptr;
    Expr* a = args.size() == 1 && cxx() && obj && k == InitKind::Direct ? args[0] : nullptr;
    bool from_cls = a && a->ty->is_class() && a->ty->sd != cls->sd && !is_base_of(cls, a->ty, nullptr);
    bool cf = from_cls && has_conversion_to(a, cls);
    auto exact = [&](Func* m) {
        return m->is_ctor && m->ty->params.size() > m->hidden
            && conv_seq(m, m->ty->params[m->hidden], a, false).kind == ConvSeq::Standard;
    };
    Func* del = nullptr;
    if (from_cls && !in_runtime() && cls->is_struct() && cls->sd->member_templates.empty()
        && deleted_ctor_classes_.contains(cls->sd))
        if (auto it = deleted_fns_.find(cls->sd->name); it != deleted_fns_.end())
            for (Func* d : it->second)
                if (d->cls->sd == cls->sd && exact(d) && d->defaults_from(1)) del = d;
    if (del && any_of(cls->sd->methods, exact)) del = nullptr;
    if (cf && !del && !in_runtime() && cls->is_struct() && cls->sd->member_templates.empty()
        && none_of(cls->sd->methods, exact)) {
        if (Expr* conv = class_conversion(a, cls)) {
            Expr* el = conv->ty->is_struct() && conv->ty->sd == cls->sd ? elide_into(obj, conv) : nullptr;
            r = el ? el : copy_into(obj, conv, loc, true);
        } else {
            r = construct_impl(cls, obj, args, loc, k);
        }
    } else if (del) {
        if (sfinae_fails()) return obj;
        deleted_call(del, loc, "constructor");
    } else if (cf && obj_const(a)) {
        if (!softly([&] { return (r = construct_impl(cls, obj, args, loc, k)) != nullptr; }, true))
            if (Expr* conv = class_conversion(a, cls)) r = copy_into(obj, conv, loc, true);
    } else {
        r = construct_impl(cls, obj, args, loc, k);
    }
    if (r && last_ctor_ && last_ctor_->constexpr_kind == 3 && cxx() && obj && last_ctor_->cls
        && last_ctor_->cls->sd == cls->sd) [[unlikely]]
        r = immediate_construct(cls, obj, r, args, loc);
    if (!last_ctor_) last_ctor_ = sv;
    return r;
}

[[gnu::noinline]] static bool earlier_list(const Vec<Token>& toks, usize at, usize to) {
    Tok x = toks[at].kind;
    int e = 0;
    for (usize j = at; (x == Tok::Assign || x == Tok::LBrace) && j < to && j < toks.size() && e >= 0; ++j) {
        Tok y = toks[j].kind;
        if (e == 0 && (y == Tok::Comma || y == Tok::Semi || (x == Tok::LBrace && j > at))) return y == Tok::Comma;
        e += y == Tok::LParen || y == Tok::LBrack || y == Tok::LBrace ? 1
            : y == Tok::RParen || y == Tok::RBrack || y == Tok::RBrace ? -1 : 0;
    }
    return x == Tok::Comma;
}
LexResult::AttrRec Parser::attrs_in(usize from, usize to) const {
    LexResult::AttrRec r;
    const auto& recs = lx_.attrs;
    if (!from) return r;
    auto it = std::ranges::lower_bound(recs, from, {}, &LexResult::AttrRec::at);
    if (it == recs.end() || it->at > to) return r;
    int d = 0;
    usize k = from;
    for (; it != recs.end() && it->at <= to; ++it) {
        for (; k < it->at && k < toks_.size(); ++k) {
            Tok x = toks_[k].kind;
            if (d == 0 && (x == Tok::Semi || x == Tok::LazyBody || (x == Tok::LBrace && to == SIZE_MAX))) return r;
            d += x == Tok::LParen || x == Tok::LBrack || x == Tok::LBrace ? 1
                : x == Tok::RParen || x == Tok::RBrack || x == Tok::RBrace ? -1 : 0;
        }
        if (it->cls || d != 0 || (it->at != to && toks_[it->at].kind != Tok::Ident && earlier_list(toks_, it->at, to)))
            continue;
        r.at = it->at;
        r.fn |= it->fn;
        r.align = max(r.align, it->align);
        r.nonnull |= it->nonnull;
        r.isa |= it->isa;
        auto take = [](u32& to, u32 v) { to = v ? v : to; };
        take(r.init_prio, it->init_prio), take(r.alias, it->alias), take(r.format, it->format), take(r.msg, it->msg);
        take(r.section, it->section);
        take(r.init_fn[0], it->init_fn[0]), take(r.init_fn[1], it->init_fn[1]);
    }
    return r;
}

u16 Parser::declaration_attrs(Func* f, usize from, usize to) {
    if (pragma_weak(f->name) && !in_runtime()) f->attrs |= FnAttr::Weak, made_weak(f);
    if (lx_.attrs.empty() || in_runtime()) return 0;
    LexResult::AttrRec a = attrs_in(from, to);
    if (!a.at) return 0;
    if (a.fn & FnAttr::AlwaysInline) f->always_inline = true;
    f->attrs |= u16(a.fn & ~FnAttr::AlwaysInline);
    if (a.format) format_attr_[f] = a.format;
    if (a.msg && (a.fn & (FnAttr::NoDiscard | FnAttr::Deprecated))) attr_msg_[f] = &lx_.attr_texts[a.msg - 1];
    if (a.align) prog_.fn_align[f] = max(prog_.fn_align[f], a.align);
    if (a.nonnull) prog_.fn_nonnull[f] |= a.nonnull;
    if (tu_main_lines_ && !f->cls && ((a.fn & TuFacts::mask) || a.nonnull))
        tu_facts_.push_back({f, tu_count_, parse_setup.line_reads ? read_of_line(toks_[from].loc().line) : 0,
            u16(a.fn & TuFacts::mask), a.nonnull});
    if (a.isa & isa_lowered) prog_.fn_low_isa[f] = a.isa & ~isa_lowered;
    else if (a.isa) prog_.fn_isa[f] |= a.isa;
    for (int k = 0; k < 2; ++k)
        if (a.init_fn[k] && none_of(init_fns_, [&](const InitFn& x) { return x.f == f && x.dtor == (k == 1); })) {
            init_fns_.push_back({f, k == 1, a.init_fn[k]});
            if (!cxx()) use(f);
        }
    if (a.alias) alias_of_.push_back({f, a.alias - 1});
    if constexpr (target_has_host_names)
        for (const LexResult::HostAttr& h : lx_.host_attrs) {
            if (h.at < from || h.at > a.at) continue;
            Array<u32, 3>& names = prog_.host_names[f];
            for (int k = 0; k < 3; ++k) names[k] = h.names[k] ? h.names[k] : names[k];
            if (names[2] && std::ranges::find(prog_.roots, f) == prog_.roots.end()) {
                prog_.roots.push_back(f), use(f);
                if (target_os_windows)
                    use(runtime_func("__ftl_thread_create"));
            }
        }
    if (a.fn & FnAttr::Weak) made_weak(f);
    return a.fn;
}

void Parser::made_weak(const void* e) {
    if (!tu_main_lines_) return;
    weak_unit_[e] = {tu_count_, toks_[pos_ ? pos_ - 1 : 0].loc().line};
    if (auto it = tu_defs_.find(const_cast<void*>(e)); it != tu_defs_.end() && it->second.unit == tu_count_) it->second.weak = true;
}

Type* Parser::aligned_type(Type* base, u32 align) {
    Type* t = arena().make<Type>();
    *t = *base;
    t->ptr_cache = nullptr;
    t->quals = nullptr;
    if (!t->cv) t->unq = nullptr;
    t->align = align;
    return t;
}

Type* Parser::base_named(Type* b, u32 name) {
    if (!b->is_struct()) return nullptr;
    if (b->sd->name == name || (b->sd->tmpl && b->sd->tmpl->name == name)) return b;
    for (const BaseSpec& x : b->sd->bases)
        if (Type* r = base_named(x.ty, name)) return r;
    return nullptr;
}

Expr* Parser::conversion_call(Func* f, Expr* obj, SrcLoc loc) {
    Vec<Expr*> a{obj};
    return f->is_virtual && !in_runtime() ? virtual_call(f, a, loc) : call_func(f, std::move(a), loc);
}

namespace {

bool Parser::scan_for_virtual() {
    auto [it, fresh] = virtual_scans_.try_emplace(pos_, false);
    if (!fresh) return it->second;
    usize k = pos_;
    int depth = 0;
    for (;; ++k) {
        if (depth > 1) k = closer(k - 1);
        const Token& t = toks_[k];
        if (t.kind == Tok::Eof) return false;
        if (t.kind == Tok::LBrace) ++depth;
        else if (t.kind == Tok::RBrace && --depth == 0) return false;
        else if (depth == 1 && t.kind == Tok::Ident && t.sym == S_virtual) {
            auto access = [&](usize j) {
                return toks_[j].kind == Tok::Ident
                    && (toks_[j].sym == S_public || toks_[j].sym == S_private || toks_[j].sym == S_protected);
            };
            usize j = access(k - 1) ? k - 2 : k - 1;
            bool label = j == k - 1 && toks_[j].kind == Tok::Colon && access(j - 1);
            if (label || (toks_[j].kind != Tok::Colon && toks_[j].kind != Tok::Comma)) return it->second = true;
        }
    }
}

static bool same_param_spelling(Type* a, Type* b) {
    for (usize i = 0; i < a->params.size() && i < b->params.size(); ++i)
        if (Types::str(Types::unqual(a->params[i])) != Types::str(Types::unqual(b->params[i]))) return false;
    return a->params.size() == b->params.size();
}

void Parser::incomplete_params(Func* f, SrcLoc loc) {
    for (usize i = f->hidden; i < f->ty->params.size(); ++i) {
        Type* p = f->ty->params[i];
        Type* t = p->kind == TypeKind::Ref && p->copy_in ? Types::unqual(p->base) : nullptr;
        if (t && t->is_struct() && t->sd && !t->sd->complete && !t->sd->lazy && !t->sd->tmpl && !is_dependent(t)) {
            warning(Warn::IncompleteParameter, loc, "parameter {} of '{}' has incomplete type '{}'", i - f->hidden + 1,
                    interner().name(f->cls ? f->method : f->name), Types::display(t));
            return;
        }
    }
}

void Parser::push_bit_field(StructDef* sd, Field& fl, bool is_const, bool is_vol, bool is_mutable) {
    fl.is_const = cxx() && is_const;
    fl.is_volatile = is_vol;
    sd->has_volatile |= is_vol;
    if (is_vol && !in_runtime()) prog_.has_volatile = true;
    fl.is_mutable = is_mutable;
    sd->const_fields |= fl.is_const;
    sd->fields.push_back(fl);
    mark_member_name(fl.name);
}

Func* Parser::make_method(Type* cls, u32 name, Type* fty, Vec<Var*>& params, bool is_static) {
    if (fty->kind != TypeKind::Func || !fty->base) fatal(peek().loc(), "expected a function declarator");
    if (fty->params.empty() && !is_static && interner().name(name) == "operator&") amp_op_ = true;
    if (is_static && (fty->fn_const || fty->fn_vol || fty->mref) && !in_runtime())
        fatal(peek().loc(), "static member function '{}' cannot have {}", String(interner().name(name)),
              fty->mref ? "ref-qualifier" : "cv-qualifier");
    if (!is_static) {
        Var* self = new_var(S_this, ptr(cls));
        params.insert(params.begin(), self);
        fty->params.insert(fty->params.begin(), self->ty);
    }
    add_sret_param(fty, params);
    Func* f = arena().make<Func>();
    f->set_pack_syms(packs_of(fty));
    MethodPrefix& mp = method_prefixes_[cls->sd];
    if (!mp.set || mp.name != cls->sd->name || mp.ns != cls->sd->ns) {
        mp.text.clear();
        ns_prefix_to(cls->sd->ns, mp.text);
        mp.text += interner().name(cls->sd->name);
        mp.text += "::";
        mp.name = cls->sd->name, mp.ns = cls->sd->ns, mp.set = true;
    }
    String& full = method_name_scratch_;
    full.assign(mp.text);
    if (name == S_dtor) full += '~', full += interner().name(cls->sd->name);
    else full += interner().name(name);
    f->name = interner().intern(full);
    f->ty = fty;
    f->loc = peek().loc();
    f->runtime = in_runtime();
    f->cls = cls;
    f->ns = cls->sd->ns;
    f->method = name;
    f->is_static = is_static;
    f->const_method = fty->fn_const;
    f->vol_method = fty->fn_vol;
    f->is_noexcept = last_noexcept_;
    f->noexcept_false = last_noexcept_spec_ && !last_noexcept_;
    if (const StructDef* sd = cls->sd; nx_late_at_ && !sd->complete) {
        late_nx_.push_back({f, nx_late_at_, params, sd->methods.size(),
                            {u32(sd->fields.size()), u32(sd->nested.size()), u32(sd->statics.size()),
                             u32(sd->enumerators.size())},
                            nx_late_always_, nx_late_methods_});
    }
    nx_late_at_ = 0;
    f->ref_qual = fty->mref;
    f->ret_cv = last_ret_cv_;
    f->hidden = u8((is_static ? 0 : 1) + (fty->base->is_aggregate() ? 1 : 0));
    f->param_cv = param_cv(fty, params);
    cls->sd->methods.push_back(f);
    mark_member_name(f->method);
    prog_.funcs.push_back(f);
    set_defaults(f, params);
    return f;
}

StructDef* Parser::defining_argument(const StructDef* sd) const {
    for (const auto& [sym, a] : sd->bindings) {
        const Type* t = a.ty;
        while (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref)) t = t->base;
        if (t && t->is_struct() && t->sd && !t->sd->complete)
            for (const Vec<StructDef*>* v : {&defining_, &basing_})
                if (std::ranges::contains(*v, t->sd)) return t->sd;
    }
    return nullptr;
}

void Parser::flush_static_inits(StructDef* owner) {
    for (DeferredStaticInit& d : deferred_static_inits_)
        if (d.owner == owner) d.owner = nullptr;
}

bool Parser::run_static_inits() {
    bool any = false;
    static thread_local u32 nesting = 0;
    ++nesting;
    for (usize i = 0; i < deferred_static_inits_.size(); ++i) {
        const DeferredStaticInit& e = deferred_static_inits_[i];
        if (!e.g || e.owner || !e.g->referenced) continue;
        DeferredStaticInit d = e;
        deferred_static_inits_[i].g = nullptr;
        any = true;
        if (d.def) {
            define_static_members(d.cls, d.def);
            continue;
        }
        SavedState s = enter_template(d.cls->sd->tmpl ? d.cls->sd->tmpl->ns : 0);
        enter_class_scope(d.cls);
        cur_class_ = d.cls;
        this_var_ = nullptr;
        fn_ = global_init_func();
        usize mark = temps_.size();
        pos_ = d.pos;
#if FTLC_CUDA
        if (d.g->ty->kind == TypeKind::Array) {
            write_const(d.g, d.g->ty, check_init(d.g->ty, initializer()), 0);
            d.g->has_init = true;
        } else {
#endif
        Expr* init = cast(rvalue(assignment()), d.g->ty);
        push_static_init(d.g, assign(var_ref(d.g, d.loc), init), d.loc, true, true);
#if FTLC_CUDA
        }
#endif
        global_temps(mark, d.loc);
        pop_scope();
        restore(s);
    }
    if (--nesting == 0 && any) erase_if(deferred_static_inits_, [](const DeferredStaticInit& d) { return !d.g; });
    return any;
}

bool Parser::use_crtp_members() {
    usize n = lazy_queue_.size();
    for (usize i = 0; i < deferred_static_inits_.size(); ++i)
        if (const DeferredStaticInit& d = deferred_static_inits_[i]; d.g && !d.owner && !d.g->referenced && !d.def)
            for (const auto& [sym, a] : d.cls->sd->bindings)
                if (a.ty && a.ty->is_struct() && a.ty->sd && a.ty->sd->user_class && is_base_of(d.cls, a.ty, nullptr))
                    for (Func* f : a.ty->sd->methods.vec)
                        if (f->in_class && !f->body) use(f);
    return lazy_queue_.size() > n;
}

void Parser::enter_class_scope(Type* cls, bool as_base) {
    complete_lazy(cls);
    StructDef* sd = cls->sd;
    ++class_body_depth_;
    struct Undo {
        int& d;
        ~Undo() { --d; }
    } undo{class_body_depth_};
    if (sd->outer && !as_base) enter_class_scope(sd->outer, as_base);
    auto declared_here = [&](u32 sym, const void* p) {
        return sym < table_.size() && !table_[sym].empty() && table_[sym].back().depth == depth()
            && table_[sym].back().p == p;
    };
    for (auto& [sym, v] : sd->local_statics)
        if (!declared_here(sym, v)) declare(sym, EntryKind::Var, v, 0, {});
    for (const StructDef::LocalName& n : sd->local_names)
        if (!declared_here(n.sym, n.p)) declare(n.sym, EntryKind(n.kind), n.p, n.value, {});
    for (u32 u : sd->local_usings) block_usings_.push_back({depth(), u});
    for (u32 u : sd->local_lib_usings) lib_usings_.push_back({depth(), u});
    if (!sd->local_usings.empty() || !sd->local_lib_usings.empty()) note_lookup_change();
    if (!as_base) bind_template_params(sd->bindings);
    for (const BaseSpec& b : sd->bases)
        if (as_base || !unsearched_base(sd, b)) enter_class_scope(b.ty, true);
    declare_all(sd->nested, [](const auto& n) { return NamedEntry{n.first, EntryKind::Type, n.second, 0}; });
    declare_all(sd->nested_templates, [](const auto& n) { return NamedEntry{n.first, EntryKind::Template, n.second, 0}; });
    {
        Override base_enums(base_scope_, as_base);
        declare_all(sd->enumerators, [](const auto& n) { return NamedEntry{n.sym, EntryKind::EnumConst, n.ty, n.v}; });
    }
    if (sd->tmpl || (sd->spec_of && as_base)) declare(sd->tmpl ? sd->tmpl->name : sd->spec_of->name, EntryKind::Type, cls, 0, {});
    else if (sd->name && sd->user_class) {
        const Entry* e = lookup(sd->name);
        if (!e || e->kind != EntryKind::Type || static_cast<Type*>(e->p)->sd != sd) declare(sd->name, EntryKind::Type, cls, 0, {});
    }
}

void Parser::class_scope_complete(Type* cls) {
    complete_lazy(cls);
    if (cls->sd->outer) class_scope_complete(cls->sd->outer);
    for (const BaseSpec& b : cls->sd->bases) class_scope_complete(b.ty);
}

void Parser::class_scope_sig(Type* cls, Vec<uptr>& sig) const {
    const StructDef* sd = cls->sd;
    sig.push_back(reinterpret_cast<uptr>(sd));
    sig.push_back(reinterpret_cast<uptr>(sd->tmpl));
    sig.push_back(sd->local_statics.size());
    sig.push_back(sd->local_names.size());
    sig.push_back(sd->local_usings.size() + sd->local_lib_usings.size());
    sig.push_back(sd->bindings.size());
    sig.push_back(sd->nested.size());
    sig.push_back(sd->nested_templates.size());
    sig.push_back(sd->enumerators.size());
    sig.push_back(sd->bases.size());
    if (sd->outer) class_scope_sig(sd->outer, sig);
    for (const BaseSpec& b : sd->bases) class_scope_sig(b.ty, sig);
}

bool Parser::class_scope_names(Type* cls, Vec<Pair<u32, Entry>>& out, bool as_base) const {
    const StructDef* sd = cls->sd;
    if (sd->outer && !as_base && !class_scope_names(sd->outer, out)) return false;
    if (!sd->local_statics.empty() || !sd->local_usings.empty() || !sd->local_lib_usings.empty()) return false;
    for (const StructDef::LocalName& n : sd->local_names) out.push_back({n.sym, {EntryKind(n.kind), 0, n.p, n.value}});
    for (const BaseSpec& b : sd->bases)
        if ((as_base || !unsearched_base(sd, b)) && !class_scope_names(b.ty, out, true)) return false;
    for (auto& [sym, a] : sd->bindings) {
        if (a.obj() || (!a.ty && a.fn())) return false;
        if (a.ty) out.push_back({sym, {EntryKind::Type, 0, a.ty, 0}});
        else if (a.tt()) out.push_back({sym, {EntryKind::Template, 0, a.tt(), 0}});
        else out.push_back({sym, {EntryKind::EnumConst, 0, vph_entry_p(a.vph, nullptr), a.value}});
    }
    for (auto& [sym, t] : sd->nested) out.push_back({sym, {EntryKind::Type, 0, t, 0}});
    for (auto& [sym, td] : sd->nested_templates) out.push_back({sym, {EntryKind::Template, 0, td, 0}});
    for (auto& [sym, v, ety] : sd->enumerators) out.push_back({sym, {EntryKind::EnumConst, 0, ety, v}});
    if (sd->tmpl) out.push_back({sd->tmpl->name, {EntryKind::Type, 0, cls, 0}});
    return true;
}

void Parser::enter_class_scope_cached(Type* cls, TemplateDef* td) {
    class_scope_complete(cls);
    sig_scratch_.clear();
    class_scope_sig(cls, sig_scratch_);
    ClassSnap& cs = class_snaps_[cls->sd];
    bool rt = in_runtime();
    if (cs.ok && cs.sig == sig_scratch_ && cs.rt == rt && cs.ns == cur_ns_ && cs.in_std == in_user_std_
        && (!cs.users || cs.names.empty() || cs.names[0].second.depth == depth())) {
        bool usable = true;
        if (cs.unpending_at != pending_marks_) {
            for (auto& [sym, e] : cs.names)
                if (member_loads_pending(sym)) usable = false;
            if (usable) cs.unpending_at = pending_marks_;
        }
        for (const TParamDef& p : td->params)
            if (usable && frame_entry_in(cs, p.sym)) usable = false;
        if (usable) {
            if (!cs.names.empty() && cs.names[0].second.depth != depth())
                for (auto& [sym, e] : cs.names) e.depth = depth();
            ++cs.users;
            class_frames_.push_back({depth(), &cs});
            return;
        }
    }
    enter_class_scope(cls);
    if (cs.users || !cs.seen) {
        cs.seen = true;
        return;
    }
    cs.sig = sig_scratch_;
    cs.rt = rt;
    cs.ns = cur_ns_;
    cs.in_std = in_user_std_;
    cs.names.clear();
    for (u64& b : cs.bloom) b = 0;
    cs.unpending_at = UINT32_MAX;
    cs.ok = class_scope_names(cls, cs.names);
    if (!cs.ok) return;
    for (auto& [sym, e] : cs.names) {
        e.depth = depth();
        e.rt = rt;
        e.ns = cur_ns_;
        e.member = e.kind == EntryKind::Type || e.kind == EntryKind::EnumConst;
        e.in_std = in_user_std_;
    }
    stable_sort(cs.names, [](const Pair<u32, Entry>& a, const Pair<u32, Entry>& b) {
        return a.first < b.first;
    });
    usize n = 0;
    for (usize i = 0; i < cs.names.size(); ++i) {
        if (n && cs.names[n - 1].first == cs.names[i].first) cs.names[n - 1] = cs.names[i];
        else cs.names[n++] = cs.names[i];
    }
    cs.names.resize(n);
    for (auto& [sym, e] : cs.names) {
        cs.bloom[(sym >> 6) & 3] |= u64{1} << (sym & 63);
        if (sym >= snap_syms_.size()) snap_syms_.resize(sym + 256, 0);
        snap_syms_[sym] = 1;
    }
}

bool Parser::hides_base_fields(const StructDef* sd, u32 name) {
    return has_method_named(sd, name) || std::ranges::contains(sd->fields, name, &Field::name)
        || any_of(sd->statics, [name](const auto& s) { return s.first == name; })
        || any_of(sd->enumerators, [name](const auto& e) { return e.sym == name; })
        || any_of(sd->member_templates, [name](const TemplateDef* t) { return t->name == name; });
}

int Parser::hide_path(const StructDef* sd, const StructDef* to, u32 name) {
    if (sd == to) return 1;
    for (const auto& [n, t] : sd->using_from)
        if (n == name)
            return hide_path(t->sd, to, name) == 1 || (to != t->sd && hide_path(to, t->sd, name) == 1) ? 1 : 2;
    int r = 0;
    for (const BaseSpec& b : sd->bases) r = max(r, hide_path(b.ty->sd, to, name));
    return r == 1 && hides_base_fields(sd, name) ? 2 : r;
}

const Field* Parser::own_field(StructDef* sd, u32 name) {
    const ThinVec<Field>& fs = sd->fields;
    if (fs.size() < 8) {
        for (const Field& f : fs)
            if (f.name == name) return &f;
        return nullptr;
    }
    if (sd->field_index_n != fs.size()) {
        usize cap = sd->field_index.size();
        if (!sd->field_index_n || sd->field_index_n > fs.size() || cap < fs.size() * 2) {
            cap = 16;
            while (cap < fs.size() * 2) cap *= 2;
            sd->field_index.assign(cap, 0);
            sd->field_index_n = 0;
        }
        for (usize i = sd->field_index_n; i < fs.size(); ++i) {
            usize h = (fs[i].name * 0x9E3779B1u) & (cap - 1);
            while (sd->field_index[h] && fs[sd->field_index[h] - 1].name != fs[i].name) h = (h + 1) & (cap - 1);
            if (!sd->field_index[h]) sd->field_index[h] = u32(i + 1);
        }
        sd->field_index_n = u32(fs.size());
    }
    usize mask = sd->field_index.size() - 1;
    for (usize h = (name * 0x9E3779B1u) & mask; sd->field_index[h]; h = (h + 1) & mask)
        if (const Field& f = fs[sd->field_index[h] - 1]; f.name == name) return &f;
    return nullptr;
}

const Field* Parser::find_field_nv(Type* cls, u32 name, u32* offset) {
    complete_lazy(cls);
    StructDef* sd = cls->sd;
    if (const Field* f = own_field(sd, name)) {
        *offset = f->offset;
        return f;
    }
    for (const BaseSpec& b : sd->bases) {
        u32 o;
        if (b.is_virtual) continue;
        if (const Field* f = find_field_nv(b.ty, name, &o)) {
            for (const auto& [n, t] : sd->using_from)
                if (n == name) {
                    u32 to, ao;
                    const Field* af = nv_base_offset(t, cls, &to) ? find_field_nv(t, name, &ao) : nullptr;
                    if (af) *offset = to + ao;
                    return af;
                }
            if (hides_base_fields(sd, name)) return nullptr;
            *offset = b.offset + o;
            return f;
        }
    }
    return nullptr;
}

const Field* Parser::find_field(Type* cls, u32 name, u32* offset, const VBase** via) {
    if (const Field* f = find_field_nv(cls, name, offset)) return f;
    for (const VBase& v : cls->sd->vbases) {
        u32 o;
        if (hide_path(cls->sd, v.ty->sd, name) == 2) continue;
        if (const Field* f = find_field_nv(v.ty, name, &o)) {
            *offset = v.offset + o;
            if (via) *via = &v;
            return f;
        }
    }
    return nullptr;
}

Pair<Type*, Type*> Parser::ambiguous_field(Type* cls, u32 name) {
    if (std::ranges::contains(cls->sd->fields, name, &Field::name)) return {};
    if (std::ranges::contains(cls->sd->using_from, name, &PlainPair<u32, Type*>::first)) return {};
    Type *first = nullptr, *shared = nullptr;
    const Field* ff = nullptr;
    for (const BaseSpec& b : cls->sd->bases) {
        u32 o;
        const VBase* via = nullptr;
        const Field* f = b.ty->is_struct() ? find_field(b.ty, name, &o, &via) : nullptr;
        if (!f) continue;
        Type* sub = via ? via->ty : b.is_virtual ? b.ty : nullptr;
        if (!first) {
            if (Pair<Type*, Type*> in = ambiguous_field(b.ty, name); in.first) return in;
            first = b.ty, shared = sub, ff = f;
        } else if (!sub || sub != shared) {
            if (sub && f != ff && is_base_of(sub, first, nullptr)) continue;
            if (shared && f != ff && is_base_of(shared, b.ty, nullptr)) {
                first = b.ty, shared = sub, ff = f;
                continue;
            }
            return {first, b.ty};
        }
    }
    return {};
}

bool Parser::branches_now(StructDef* sd) {
    bool r = sd->user_class
        && (sd->bases.size() > 1
            || any_of(sd->bases, [](const BaseSpec& b) { return b.ty->is_struct() && branches(b.ty->sd); }));
    if (sd->complete) sd->mi_memo = r ? 2 : 1;
    return r;
}

bool Parser::declares_member(StructDef* sd, u32 name) {
#if FTLC_CUDA
    if (name != sd->name && any_of(methods_named(sd, name), [&](Func* m) { return !hidden_friend(m); })) return true;
#else
    if (name != sd->name && !methods_named(sd, name).empty()) return true;
#endif
    return std::ranges::contains(sd->fields, name, &Field::name) || static_slot(sd, name, false) >= 0
        || static_slot(sd, name, true) >= 0 || std::ranges::contains(sd->nested, name, &PlainPair<u32, Type*>::first)
        || std::ranges::contains(sd->nested_templates, name, &PlainPair<u32, TemplateDef*>::first)
        || any_of(member_templates_named(sd, name),
                               [&](const TemplateDef* m) { return !m->is_ctor && !friend_tmpls_.contains(m); })
        || std::ranges::contains(sd->using_members, name) || std::ranges::contains(sd->unsat_names, name);
}

[[gnu::noinline, gnu::cold]] Type* Parser::member_class(Type* cls, u32 name, Pair<Type*, Type*>* amb, int depth, bool unqual) {
    if (!cls->is_struct() || depth > 32) return nullptr;
    complete_lazy(cls);
    StructDef* sd = cls->sd;
    if (depth == 0) {
        LookupMemo& m = lookup_memo_[(reinterpret_cast<uptr>(sd) >> 4 ^ name * 0x9E3779B1u ^ unqual) & 2047];
        if (m.sd == sd && m.name == name && m.unqual == unqual) {
            *amb = m.amb;
            return m.d;
        }
        Type* d = member_class(cls, name, amb, 1, unqual);
        if (sd->complete && members_settled(cls)) m = {sd, name, unqual, d, *amb};
        return d;
    }
    for (const auto& [n, t] : sd->using_from)
        if (n == name && t->is_struct()) return member_class(t, name, amb, depth + 1);
    if (declares_member(sd, name)) return cls;
    SmallVec<Type*, 4> found;
    auto add = [&](Type* t) {
        if (!t || any_of(found, [&](Type* f) { return t->sd == f->sd || is_base_of(t, f, nullptr); })) return;
        usize n = 0;
        for (Type* f : found)
            if (!is_base_of(f, t, nullptr)) found[n++] = f;
        while (found.size() > n) found.pop_back();
        found.push_back(t);
    };
    for (const BaseSpec& b : sd->bases) {
        if (unqual && unsearched_base(sd, b)) continue;
        Type* t = member_class(b.ty, name, amb, depth + 1);
        if (auto both = exchange(*amb, {}); both.first) add(both.first), add(both.second);
        else add(t);
    }
    if (found.size() > 1) {
        *amb = {found[0], found[1]};
        return nullptr;
    }
    return found.empty() ? nullptr : found[0];
}

[[gnu::noinline, gnu::cold]] bool Parser::enum_hidden_slow(const Entry* e, u32 sym) {
    if (!cur_class_ || !cur_class_->is_struct()
        || cur_class_->sd->bases.empty() || (cur_class_ == member_fn_class_ && e->depth > member_fn_depth_)
#if FTLC_CUDA
        || static_slot(cur_class_->sd, sym, true) >= 0 || own_template_param(sym))
#else
        || static_slot(cur_class_->sd, sym, true) >= 0)
#endif
        return false;
    Pair<Type*, Type*> amb{};
    Type* d = member_class(cur_class_, sym, &amb, 0, true);
    return amb.first || (d && static_slot(d->sd, sym, true) < 0);
}

[[gnu::noinline, gnu::cold]] bool Parser::lookup_hides_fields(Type* cls, u32 name, SrcLoc loc, bool* failed, bool unqual) {
    if (!member_name(name) && cls->sd->complete && members_settled(cls)) return false;
    Pair<Type*, Type*> amb{};
    Type* d = member_class(cls, name, &amb, 0, unqual);
    if (amb.first) *failed = ambiguous_member(cls, name, amb, loc);
    return d && none_of(d->sd->fields, [name](const Field& f) { return f.name == name; });
}

[[gnu::noinline, gnu::cold]] Expr* Parser::static_member_branched(Type* cls, u32 name, SrcLoc loc) {
    if (!member_name(name) && cls->sd->complete && members_settled(cls)) return nullptr;
    Pair<Type*, Type*> amb{};
    Type* d = member_class(cls, name, &amb, 0);
    if (amb.first && ambiguous_member(cls, name, amb, loc)) return nullptr;
    bool own = d && d->sd != cls->sd && (static_slot(d->sd, name, false) >= 0 || static_slot(d->sd, name, true) >= 0);
    return own ? static_member(d, name, loc) : nullptr;
}

[[gnu::noinline, gnu::cold]] int Parser::type_hidden_branched(Type* c, u32 sym, const Type* t) {
    if (!c->is_struct() || !branches(c->sd)) return t ? 0 : -1;
    Pair<Type*, Type*> amb{};
    Type* d = member_class(c, sym, &amb, 0, true);
    if (amb.first) return 1;
    if (!d) return -1;
    if (t) return none_of(d->sd->nested, [&](const auto& n) { return n.second == t; });
    return !d->sd->nested_named(sym) && !any_of(d->sd->nested_templates, [&](const auto& n) { return n.first == sym; });
}

[[gnu::noinline, gnu::cold]] bool Parser::field_needs_lookup(Type* s, const Field* fd, u32 name) {
    if (branches(s->sd)) return fd < s->sd->fields.data() || fd >= s->sd->fields.data() + s->sd->fields.size();
    return s->sd->bases.size() > 1 && ambiguous_field(s, name).first;
}

[[gnu::noinline, gnu::cold]] bool Parser::ambiguous_member(Type* cls, u32 name, Pair<Type*, Type*> amb, SrcLoc loc) {
    if (sfinae_fails(true)) return true;
    StringView nm = interner().name(name);
    fatal(loc, "member '{}' is ambiguous: found in base classes '{}' and '{}' of '{}'", nm,
          Types::display(amb.first), Types::display(amb.second), Types::display(cls));
}

i64 Parser::static_slot(StructDef* sd, u32 name, bool enumerators) {
    MethodIndex* ix = (enumerators ? sd->enumerators.size() : sd->statics.size()) <= 16 ? nullptr
        : sd->method_index                                                             ? sd->method_index
                                                                                       : (sd->method_index = arena().make<MethodIndex>());
    if (enumerators)
        return first_named(ix ? ix->enumerators : no_slots_, sd->enumerators, name, [](const auto& e) { return e.sym; });
    return first_named(ix ? ix->statics : no_slots_, sd->statics, name, [](const auto& e) { return e.first; });
}

const i64* Parser::enumerator_value(const EnumDef& d, u32 name) {
    i64 i = first_named(d.scope.size() > 16 ? d.slots : no_slots_, d.scope, name, [](const auto& e) { return e.first; });
    return i < 0 ? nullptr : &d.scope[i].second;
}

Expr* Parser::static_member(Type* cls, u32 name, SrcLoc loc) {
    complete_lazy(cls);
    if (i64 i = static_slot(cls->sd, name, false); i >= 0) {
        Var* v = cls->sd->statics[i].second;
        if (v->const_init) {
            bool addr = amp_pos_ && amp_pos_ < pos_ && pos_ - amp_pos_ < 64;
            for (usize k = amp_pos_; addr && k < pos_; ++k)
                addr = toks_[k].kind != Tok::LParen && toks_[k].kind != Tok::LBrack && toks_[k].kind != Tok::LBrace;
            if (!addr) return folded_const(v, loc);
        }
        Expr* e = v->tls_dyn || v->tls_undef ? use_var(v, loc) : var_ref(v, loc);
        if (in_contract()) contract_const(e);
        return e;
    }
    if (i64 i = static_slot(cls->sd, name, true); i >= 0) {
        const StructDef::Enumerator& e = cls->sd->enumerators[i];
        return enum_const_lit({EntryKind::EnumConst, 0, e.ty ? e.ty : int_type, e.v}, loc);
    }
    if (name == S_npos && (cls->is_string() || (cls->sd->lib_base && cls->sd->lib_base->is_string())))
        if (Type* host = owning_host(string_type)) return static_member(host, name, loc);
    if (branches(cls->sd)) return static_member_branched(cls, name, loc);
    if (cls->sd->bases.empty() || cls->sd->nested_named(name) || !methods_named(cls->sd, name).empty())
        return nullptr;
    for (const BaseSpec& b : cls->sd->bases)
        if (Expr* e = static_member(b.ty, name, loc)) return e;
    return nullptr;
}

Expr* Parser::static_callable(Type* cls, u32 name, SrcLoc loc) {
    auto find = [&](auto& self, Type* c, int depth) -> int {
        if (!c->is_class() || depth > 32) return 0;
        complete_lazy(c);
        if (static_slot(c->sd, name, false) >= 0) return 1;
        if (!methods_named(c->sd, name).empty() || !member_templates_named(c->sd, name).empty()) return 2;
        int r = 0;
        for (const BaseSpec& b : c->sd->bases)
            if (!r) r = self(self, b.ty, depth + 1);
        return r;
    };
    return find(find, cls, 0) == 1 ? static_member(cls, name, loc) : nullptr;
}

void Parser::add_friend(StructDef* sd, u32 name) {
    Vec<StructDef*>& v = befrienders_[plain_name(name)];
    if (v.empty() || v.back() != sd) v.push_back(sd);
}

#if FTLC_CUDA
void Parser::drop_friends(Type* st) {
    if (!dropped_class_) {
        dropped_class_ = arena().make<Type>();
        dropped_class_->kind = TypeKind::Struct;
        dropped_class_->sd = arena().make<StructDef>();
    }
    for (auto& [name, classes] : befrienders_) {
        if (!contains(classes, st->sd) || name >= table_.size()) continue;
        for (const Entry& e : table_[name])
            if (e.kind == EntryKind::Func && !e.depth)
                for (Func* f = static_cast<Func*>(e.p); f; f = f->next_overload)
                    if (f->hidden_in == st) f->hidden_in = dropped_class_, f->lazy = nullptr;
    }
}

#endif
void Parser::add_friend_class(Type* cls, usize from, usize to) {
    StructDef* sd = cls->sd;
    u32 name = 0;
    usize at = 0;
    int d = 0;
    for (usize k = from; k < to; ++k) {
        Tok tk = toks_[k].kind;
        d += tk == Tok::Lt ? 1 : tk == Tok::Gt ? -1 : tk == Tok::Shr ? -2 : 0;
        if (d == 0 && tk == Tok::Ident && toks_[k].sym != S_friend) name = toks_[k].sym, at = k;
    }
    if (!name) {
        sd->friends_unknown = true;
        return;
    }
    add_friend(sd, name);
    u32 pn = plain_name(name);
    auto& specs = friend_specs_[sd];
    bool spec = at + 1 < to && toks_[at + 1].kind == Tok::Lt && !(from > 0 && toks_[from - 1].kind == Tok::Gt);
    auto it = find_if(specs, [&](const FriendSpecs& f) { return f.name == pn; });
    if (it == specs.end()) specs.push_back({{}, pn, !spec, cls}), it = specs.end() - 1;
    if (spec) it->at.push_back(from);
    else it->any = true;
}

bool Parser::friend_spec_ok(StructDef* sd, Type* c) {
    auto fs = friend_specs_.find(sd);
    if (fs == friend_specs_.end() || !c->sd->tmpl || sd->tmpl) return true;
    for (const FriendSpecs& f : fs->second) {
        if (f.name != plain_name(c->sd->name)) continue;
        if (f.any) return true;
        for (usize from : f.at) {
            SavedState st = save();
            push_floor_scope();
            cur_ns_ = sd->ns;
            enter_class_scope(f.cls);
            Override in_class(cur_class_, f.cls);
            pos_ = from;
            while (is(Tok::KwClass) || is(Tok::KwStruct) || is_ident(S_union) || is_ident(S_friend)) next();
            Type* t = nullptr;
            softly([&] { return (t = type_name()) != nullptr; });
            pop_scope();
            restore(st);
            if (!t || (t->is_struct() && t->sd == c->sd)) return true;
        }
        return false;
    }
    return true;
}

u32 Parser::plain_name(u32 sym) {
    if (sym >= plain_names_.size()) plain_names_.resize(max<usize>(sym + 64, interner().size()), UINT32_MAX);
    if (u32 p = plain_names_[sym]; p != UINT32_MAX) return p;
    u32 p = plain_name_of(sym);
    return plain_names_[sym] = p;
}

u32 Parser::plain_name_of(u32 sym) {
    StringView n = interner().name(sym);
    usize op = StringView::npos;
    for (usize at = n.find("operator"); at != StringView::npos && op == StringView::npos; at = n.find("operator", at + 1)) {
        char after = at + 8 < n.size() ? n[at + 8] : ' ';
        if ((at == 0 || n[at - 1] == ':') && !(std::isalnum(u8(after)) || after == '_')) op = at;
    }
    usize lt = op == StringView::npos ? n.find('<') : StringView::npos;
    StringView head = n.substr(0, op != StringView::npos ? op : lt);
    usize q = head.rfind("::");
    StringView p = n.substr(q == StringView::npos ? 0 : q + 2);
    if (lt != StringView::npos) p = p.substr(0, lt - (q == StringView::npos ? 0 : q + 2));
    return p.size() == n.size() ? sym : interner().intern(p);
}

Func* Parser::access_context() {
    if (!cxx() || soft_probe() || sfinae_ || in_pattern_ || in_runtime()) return nullptr;
    if (default_arg_fn_)
        return default_arg_fn_->runtime || default_arg_fn_->lazy ? nullptr : default_arg_fn_;
    if (!fn_ || fn_ == global_init_) return nullptr;
    auto templated = [&](const Type* c) {
        for (; c && c->is_struct() && c->sd; c = c->sd->outer)
            if (c->sd->local_class || (c->sd->is_closure && generic_lambdas_.contains(c->sd)))
                return true;
        return false;
    };
    Func* f = fn_;
    for (int n = 0; f && f->cls && f->cls->is_struct() && f->cls->sd->is_closure; ++n) {
        if (n > 64 || generic_lambdas_.contains(f->cls->sd)) return nullptr;
        f = f->used_from;
    }
    if (!f || f == global_init_ || f->runtime) return nullptr;
    if (templated(f->cls) || templated(f->friend_of()) || templated(cur_class_) || templated(body_class_)
        || templated(friend_class_))
        return nullptr;
    return f;
}

bool Parser::ns_scope_access() {
    return fn_ && fn_ == global_init_ && cxx() && soft_depth == 0 && !in_pattern_ && !in_runtime()
        && !default_arg_fn_ && !explicit_inst_;
}

static u8 through_base(u8 a, u8 ba) { return a >= 2 ? 3 : ba == 2 ? 2 : max(a, ba); }

u8 Parser::own_access(const StructDef* sd, const AccessQuery& q) {
    if (q.target) return sd == q.target ? 0 : 4;
    if (q.f && sd == q.f->cls->sd) return q.f->access;
    AccessMemo* m = !q.f && sd->complete && !sd->lazy
        ? &access_memo_[(reinterpret_cast<uptr>(sd) >> 4 ^ q.name * 0x9E3779B1u) & 1023] : nullptr;
    if (m && m->sd == sd && m->name == q.name) {
#ifdef FTL_CHECKED
        if (m->a != own_access_scan(sd, q)) fatal("internal: access memo differs from a fresh scan");
#endif
        return m->a;
    }
    u8 a = own_access_scan(sd, q);
    if (m) *m = {sd, q.name, a};
    return a;
}

u8 Parser::own_access_scan(const StructDef* sd, const AccessQuery& q) {
    for (auto& [n, a] : sd->nonpub)
        if (n == q.name) {
            if (!q.f && std::ranges::contains(sd->using_members, n))
                if (any_of(sd->methods, [&](const Func* m) { return m->method == n && !m->access; })) return 0;
            return a;
        }
    if (std::ranges::contains(sd->using_members, q.name)) return 0;
    if (!q.f) {
        if (std::ranges::contains(sd->fields, q.name, &Field::name)) return 0;
        if (std::ranges::contains(sd->statics, q.name, &PlainPair<u32, Var*>::first)) return 0;
        if (std::ranges::contains(sd->enumerators, q.name, &StructDef::Enumerator::sym)) return 0;
        if (std::ranges::contains(sd->nested, q.name, &PlainPair<u32, Type*>::first)) return 0;
    }
    return 4;
}

u8 Parser::member_access(const StructDef* sd, const AccessQuery& q) {
    if (u8 a = own_access(sd, q); a != 4) return a;
    u8 best = 4;
    for (const BaseSpec& b : sd->bases) {
        if (!b.ty->is_struct() || !b.ty->sd) continue;
        u8 x = member_access(b.ty->sd, q);
        if (x != 4) best = min(best, through_base(x, b.access));
    }
    return best;
}

bool Parser::derives_from(const StructDef* d, const StructDef* b) {
    for (const BaseSpec& s : d->bases)
        if (s.ty->is_struct() && s.ty->sd && (s.ty->sd == b || derives_from(s.ty->sd, b))) return true;
    return false;
}

u8 Parser::hierarchy_access(StructDef* sd) {
    if (sd->acc_paths) return sd->acc_paths;
    u8 r = 1 | (sd->nonpub.empty() ? 0 : 2) | (sd->friends_unknown ? 4 : 0);
    for (const BaseSpec& b : sd->bases)
        if (b.ty->is_struct() && b.ty->sd) r |= (b.access ? 2 : 0) | (hierarchy_access(b.ty->sd) & 6);
    for (Func* m : sd->methods) r |= m->access ? 2 : 0;
    for (const TemplateDef* td : sd->member_templates) r |= td->access ? 2 : 0;
    if (sd->complete) sd->acc_paths = r;
    return r;
}

void Parser::access_classes(Func* ctx, AccessClasses& out) {
    ++access_asked_;
    auto add = [&](StructDef* d) {
        if (!std::ranges::contains(out, d)) out.push_back(d);
    };
    auto befriended = [&](u32 name, Type* cls = nullptr) {
        auto it = befrienders_.find(plain_name(name));
        if (it != befrienders_.end())
            for (StructDef* d : it->second)
                if (!cls) out.push_back(d);
                else if (friend_spec_ok(d, cls)) add(d);
    };
    bool own = !default_arg_fn_;
    Type *cur = cur_class_, *body = body_class_, *fr = friend_class_;
    if (ctx && ctx == trait_fn_ && init_class_) ctx = nullptr, cur = init_class_, body = fr = nullptr;
    else if (ctx && ctx == trait_fn_)
        ctx = probe_ctx_.fn, cur = probe_ctx_.cur, body = probe_ctx_.body, fr = probe_ctx_.fr;
    if (ctx && ctx == requires_fn_) ctx = requires_ctx_;
    for (Type* c : {own ? cur : nullptr, own ? body : nullptr, ctx ? ctx->cls : nullptr, ctx ? ctx->friend_of() : nullptr,
                    own ? fr : nullptr})
        for (; c && c->is_struct() && c->sd; c = c->sd->outer) {
            add(c->sd);
            befriended(c->sd->name, c);
        }
    if (!ctx) return;
    u32 fname = ctx->cls ? ctx->method : ctx->name;
    befriended(fname);
    StringView n = interner().name(plain_name(fname));
    if (ctx->tmpl_inst && n.starts_with("operator") && n.ends_with(">")) {
        int d = 0;
        for (usize k = n.size(); k-- > 8;) {
            d += n[k] == '>' ? 1 : n[k] == '<' ? -1 : 0;
            if (d == 0) {
                befriended(interner().intern(n.substr(0, k)));
                break;
            }
        }
    }
}

bool Parser::in_access_scope(const StructDef* x, const AccessClasses& cl) {
    if (std::ranges::contains(cl, x)) return true;
    if (fn_ && fn_ == trait_fn_ && !probe_ctx_.own) return false;
    if (pos_ >= x->body_begin && pos_ < x->body_end) return true;
    for (const DeriveAccess& d : derive_access_)
        if (d.cls == x && pos_ >= d.begin && pos_ < d.end) return true;
    return false;
}

bool Parser::accessible_in(StructDef* n, const AccessQuery& q, const StructDef* obj, bool nonstatic,
                           const AccessClasses& cl) {
    u8 a = member_access(n, q);
    if (a == 0 || a == 4) return true;
    if (a <= 2 && in_access_scope(n, cl)) return true;
    if (a == 1)
        for (StructDef* p : cl)
            if (p != n && derives_from(p, n) && (!nonstatic || !obj || obj == p || derives_from(obj, p))) return true;
    if (own_access(n, q) != 4) return false;
    for (const BaseSpec& b : n->bases)
        if (b.ty->is_struct() && b.ty->sd && member_access(b.ty->sd, q) != 4
            && base_accessible(n, b.ty->sd, cl, nonstatic ? obj : nullptr)
            && accessible_in(b.ty->sd, q, obj, nonstatic, cl))
            return true;
    return false;
}

bool Parser::base_accessible(StructDef* n, const StructDef* b, const AccessClasses& cl, const StructDef* obj) {
    if (n == b) return true;
    AccessQuery q{0, nullptr, b};
    u8 a = member_access(n, q);
    if (a == 0 || a == 4) return true;
    if (a <= 2 && in_access_scope(n, cl)) return true;
    for (StructDef* p : cl)
        if (a == 1 && p != n && derives_from(p, n) && (!obj || obj == p || derives_from(obj, p))) return true;
    for (const BaseSpec& s : n->bases)
        if (s.ty->is_struct() && s.ty->sd && s.ty->sd != b && derives_from(s.ty->sd, b)
            && base_accessible(n, s.ty->sd, cl, obj) && base_accessible(s.ty->sd, b, cl, obj))
            return true;
    return false;
}

bool Parser::access_denied(StructDef* n, const AccessQuery& q, const StructDef* obj, bool nonstatic) {
    if (!cxx()) return false;
    ++access_asked_;
    if ((!obj || obj == n) && ((cur_class_ && cur_class_->sd == n) || (fn_ && fn_->cls && fn_->cls->sd == n))
        && member_access(n, q) <= 2)
        return false;
    Func* ctx = nullptr;
    if (sfinae_) {
        ctx = fn_ == global_init_ ? nullptr : fn_;
    } else if (!(ctx = access_context()) && !ns_scope_access()) {
        return false;
    }
    AccessClasses cl;
    access_classes(ctx, cl);
    if (obj && obj != n && !derives_from(obj, n)) obj = n;
    bool denied = nonstatic && obj && obj != n && !base_accessible(const_cast<StructDef*>(obj), n, cl);
    if (!denied) denied = !accessible_in(n, q, obj, nonstatic, cl);
    if (denied && sfinae_) {
        sfinae_fail_ = sure_fail_ = true;
        return false;
    }
    return denied;
}

void Parser::check_member_access(Type* naming, u32 name, SrcLoc loc, Type* obj) {
    if (Type* qo = exchange(qual_obj_, nullptr); qo && !obj) obj = qo;
    if (!naming || !naming->is_struct() || !naming->sd) return;
    StructDef* n = naming->sd;
    StructDef* os = obj && obj->is_struct() && obj->sd != n ? obj->sd : nullptr;
    u8 h = hierarchy_access(os ? os : n);
    if (!(h & 2) || (h & 4)) return;
    AccessQuery q{name, nullptr, nullptr};
    u8 a = member_access(n, q);
    if (a == 4 || (a == 0 && !os)) return;
    const StructDef* m = access_decl_class(n, q);
    if (!m->user_class) return;
    u32 off;
    const VBase* via = nullptr;
    bool nonstatic = find_field(naming, name, &off, &via) != nullptr;
    if (a == 0 && !nonstatic) return;
    if (!access_denied(n, q, obj && obj->is_struct() ? obj->sd : n, nonstatic)) return;
    if (a == 0)
        fatal(loc, "'{}' is an inaccessible base of '{}'", Types::display(naming), Types::display(obj));
    StringView s = interner().name(name), c = interner().name(m->name);
    fatal(loc, "'{}' is a {} member of '{}'", s, a == 1 ? "protected" : "private",
          c);
}

const StructDef* Parser::access_decl_class(const StructDef* n, const AccessQuery& q) {
    while (own_access(n, q) == 4) {
        const StructDef* next = nullptr;
        for (const BaseSpec& b : n->bases)
            if (!next && b.ty->is_struct() && b.ty->sd && member_access(b.ty->sd, q) != 4) next = b.ty->sd;
        if (!next) break;
        n = next;
    }
    return n;
}

void Parser::check_default_cmp_access(Type* cls, u32 op_sym, SrcLoc loc) {
    if (cls->sd->user_class)
        for (Func* m : methods_named(cls->sd, op_sym))
            if (m->default_cmp_fn && m->access == 2) check_func_access(cls, m, loc);
}

void Parser::check_func_access(Type* naming, Func* f, SrcLoc loc, Type* obj) {
    if (Type* qo = exchange(qual_obj_, nullptr); qo && !obj) obj = qo;
    if (!f || !f->cls || !f->cls->is_struct() || !f->cls->sd->user_class) return;
    StructDef* n = naming && naming->is_struct() && naming->sd ? naming->sd : f->cls->sd;
    StructDef* os = obj && obj->is_struct() && obj->sd != n && !f->is_static ? obj->sd : nullptr;
    if (!f->access && n == f->cls->sd && !os) return;
    u8 h = hierarchy_access(os ? os : n);
    if (!(h & 2) || (h & 4)) return;
    AccessQuery q{f->method, f, nullptr};
    u8 a = member_access(n, q);
    if (a == 0 && !os) return;
    StructDef* built = inheriting_cls_ && derives_from(inheriting_cls_->sd, n) ? inheriting_cls_->sd : n;
    if (a == 4) {
        n = f->cls->sd;
        if (!(a = f->access)) return;
    }
    if (!access_denied(n, q, obj && obj->is_struct() ? obj->sd : f->is_ctor ? built : n, !f->is_static)) return;
    if (a == 0)
        fatal(loc, "'{}' is an inaccessible base of '{}'", Types::display(naming), Types::display(obj));
    const char* acc = a == 1 ? "protected" : "private";
    if (f->is_ctor) fatal(loc, "calling a {} constructor of class '{}'", acc, Types::display(f->cls));
    StringView s = interner().name(f->method);
    const StructDef* d = access_decl_class(n, q);
    if (d == f->cls->sd)
        fatal(loc, "'{}' is a {} member of '{}'", s, acc, Types::display(f->cls));
    StringView c = interner().name(d->name);
    fatal(loc, "'{}' is a {} member of '{}'", s, acc, c);
}

void Parser::check_using_access(Type* base, u32 name, SrcLoc loc) {
    if (!base->is_struct() || !base->sd || sfinae_) return;
    StructDef* n = base->sd;
    u8 h = hierarchy_access(n);
    if (!(h & 2) || (h & 4)) return;
    AccessClasses cl;
    access_classes(nullptr, cl);
    auto deny = [&](const AccessQuery& q, const StructDef* decl, u8 a) {
        if (!decl->user_class || accessible_in(n, q, nullptr, false, cl)) return;
        StringView s = interner().name(name), c = interner().name(decl->name);
        fatal(loc, "'{}' is a {} member of '{}'", s, a == 1 ? "protected" : "private",
              c);
    };
    AccessQuery q{name, nullptr, nullptr};
    if (u8 a = member_access(n, q); a != 0 && a != 4) {
        const StructDef* d = n;
        for (bool more = true; more;) {
            more = false;
            for (auto& [s, x] : d->nonpub)
                if (s == name) goto found;
            for (const BaseSpec& b : d->bases)
                if (b.ty->is_struct() && b.ty->sd && member_access(b.ty->sd, q) != 4) {
                    d = b.ty->sd, more = true;
                    break;
                }
        }
    found:
        deny(q, d, a);
    }
    auto funcs = [&](auto& self, StructDef* c) -> void {
        bool own = false;
        for (Func* m : c->methods)
            if (m->method == name && !m->is_ctor) {
                own = true;
                AccessQuery fq{name, m, nullptr};
                if (u8 a = member_access(n, fq); a != 0 && a != 4) deny(fq, c, a);
            }
        if (!own)
            for (const BaseSpec& b : c->bases)
                if (b.ty->is_struct() && b.ty->sd) self(self, b.ty->sd);
    };
    funcs(funcs, n);
}

bool Parser::check_base_access(Type* base, Type* derived, SrcLoc loc) {
    if (cstyle_cast_ || !base->is_struct() || !derived->is_struct() || !base->sd || !derived->sd
        || base->sd == derived->sd)
        return true;
    u8 h = hierarchy_access(derived->sd);
    if (!(h & 2) || (h & 4) || !derived->sd->user_class) return true;
    if (!cxx()) return true;
    Func* ctx = nullptr;
    if (!sfinae_ && !(ctx = access_context())) return true;
    if (sfinae_) ctx = fn_ == global_init_ ? nullptr : fn_;
    AccessClasses cl;
    access_classes(ctx, cl);
    if (base_accessible(derived->sd, base->sd, cl)) return true;
    if (sfinae_fails(true)) return false;
    fatal(loc, "'{}' is an inaccessible base of '{}'", Types::display(base), Types::display(derived));
}

Expr* Parser::member_of_this(u32 name, SrcLoc loc) {
    if (!cur_class_) return nullptr;
    bool failed = false;
    bool no_fields =
        member_name(name) && branches(cur_class_->sd) && lookup_hides_fields(cur_class_, name, loc, &failed, true);
    if (failed) return int_lit(0, int_type, loc);
    if (this_var_ && !no_fields) {
        u32 off;
        const VBase* via = nullptr;
        if (const Field* fd = find_field(cur_class_, name, &off, &via)) {
            const ThinVec<Field>& own = cur_class_->sd->fields;
            if (fd < own.data() || fd >= own.data() + own.size())
                check_member_access(cur_class_, name, loc);
            if (cur_class_->sd->bases.size() > 1)
                if (auto amb = ambiguous_field(cur_class_, name); amb.first && ambiguous_member(cur_class_, name, amb, loc))
                    return int_lit(0, int_type, loc);
            if (contract_) check_contract_this(loc);
            Expr* self = use_var(this_var_, loc);
            Expr* obj = pointee_obj(cur_class_, self);
            if (via) {
                obj = vbase_lvalue(obj, *via);
                off -= via->offset;
            }
            Expr* e = member(obj, *fd, off);
            return fd->ty->kind == TypeKind::Ref ? un(ExprKind::Deref, Types::pointee(fd->ty), e) : e;
        }
    }
    for (Type* c = cur_class_; c && c->is_struct(); c = c->sd->outer)
        if (Expr* e = static_member(c, name, loc)) {
            check_member_access(c, name, loc);
            return e;
        }
    return nullptr;
}

Expr* Parser::this_object(SrcLoc loc) {
    if (contract_) check_contract_this(loc);
    return pointee_obj(cur_class_, use_var(this_var_, loc));
}

bool Parser::laid_out_early(const StructDef* sd, const Type* t) {
    const Type* e = t->elem();
    return e->is_struct() && e->sd != sd && (!e->sd->complete || provisional_.contains(e->sd));
}

void Parser::relayout_users(StructDef* done) {
    auto it = laid_out_with_.find(done);
    if (it == laid_out_with_.end()) return;
    Vec<Type*> users = std::move(it->second);
    laid_out_with_.erase(it);
    for (Type* u : users) {
        StructDef* sd = u->sd;
        if (!sd->complete || !provisional_.contains(sd)) continue;
        bool pending = false;
        for (const Field& f : sd->fields) pending |= f.ty->elem()->sd != done && laid_out_early(sd, f.ty);
        for (const BaseSpec& b : sd->bases)
            if (b.ty->sd != done && provisional_.contains(b.ty->sd)) pending = true;
        if (pending) continue;
        provisional_.erase(sd);
        bool own_vptr = sd->polymorphic;
        for (const BaseSpec& b : sd->bases) own_vptr &= !(b.ty->is_struct() && b.ty->sd->polymorphic);
        u32 cap = sd->pragma_pack;
        bool redo = sd->vbases.empty() && !sd->lib_base && (!sd->packed_layout || cap);
        for (const Field& f : sd->fields) {
            redo &= !(cap && (f.anon_of || f.bit_width));
            if (f.anon_of)
                for (const Field& g : f.anon_of->fields) redo &= !g.anon_of && g.bit_width == 0 && !sd->is_union;
        }
        auto cannot = [&] {
            fatal(SrcLoc{}, "internal: class '{}' cannot be laid out again now that '{}' is complete",
                  Types::display(u), String(interner().name(done->name)));
        };
        if (!redo) [[unlikely]]
            cannot();
        auto refresh = [](auto& self, Type* t) -> void {
            if (t->kind != TypeKind::Array) return;
            self(self, t->base);
            t->size = u32(t->base->size * (t->count < 0 ? 0 : t->count)), t->align = t->base->align;
        };
        auto round = [](u32 o, u32 a) { return (o + a - 1) & ~(a - 1); };
        auto capped = [&](u32 a) { return cap ? min(cap, a) : a; };
        u32 off = own_vptr ? 8 : 0, align = own_vptr ? capped(8) : 1, nua_end = 0;
        bool moved = false;
        u64 bits = 0;
        for (BaseSpec& b : sd->bases) {
            align = max(align, capped(b.ty->align));
            if (empty_class(b.ty)) continue;
            b.offset = off = round(off, capped(b.ty->align));
            off += base_extent(b.ty);
        }
        for (usize i = 0; i < sd->fields.size();) {
            Field& f = sd->fields[i];
            refresh(refresh, f.ty);
            if (f.bit_width) {
                if (moved) {
                    u32 unit = f.ty->size * 8;
                    if (!sd->unnamed_bits.empty() || f.bit_width >= unit) [[unlikely]]
                        cannot();
                    if (sd->is_union || !i || !sd->fields[i - 1].bit_width) bits = sd->is_union ? 0 : u64{off} * 8;
                    if (bits / unit != (bits + f.bit_width - 1) / unit) bits = (bits + unit - 1) / unit * unit;
                    f.offset = u32(bits / unit * f.ty->size), f.bit_offset = u8(bits % unit);
                    bits += f.bit_width;
                }
                align = max(align, f.ty->align);
                off = max(off, f.offset + (f.bit_offset + f.bit_width + 7) / 8u);
                ++i;
                continue;
            }
            if (!f.anon_of) {
                u32 fal = capped(max(f.ty->align, f.align)), was = f.offset;
                align = max(align, fal);
                f.zero_size &= empty_class(f.ty);
                if (f.zero_size) nua_end = max(nua_end, f.offset + f.ty->size);
                else if (sd->is_union) f.offset = 0, off = max(off, f.ty->size);
                else f.offset = off = round(off, fal), off += f.no_unique ? base_extent(f.ty) : f.ty->size;
                moved |= f.offset != was || f.ty->elem()->is_struct();
                ++i;
                continue;
            }
            StructDef* g = f.anon_of;
            usize j = i;
            u32 galign = 1;
            for (; j < sd->fields.size() && sd->fields[j].anon_of == g; ++j) {
                refresh(refresh, sd->fields[j].ty);
                galign = max(galign, sd->fields[j].ty->align);
            }
            off = round(off, galign);
            u32 gsize = 0;
            for (usize k = i; k < j; ++k) {
                Field& m = sd->fields[k];
                if (g->is_union) {
                    m.offset = off;
                    gsize = max(gsize, m.ty->size);
                } else {
                    gsize = round(gsize, m.ty->align);
                    m.offset = off + gsize;
                    gsize += m.ty->size;
                }
            }
            off += round(gsize, galign);
            align = max(align, galign);
            i = j;
        }
        sd->dsize = off;
        off = max({off, nua_end, 1u});
        align = max(align, u->align);
        u->size = round(off, align);
        u->align = align;
        if (u->quals) Types::sync_quals(u);
        sd->zp_memo = 0, sd->ob_memo = UINT32_MAX;
        relayout_users(sd);
    }
}

u32 Parser::base_extent(Type* b) {
    if (empty_class(b)) return 0;
    if (!b->sd->vbases.empty()) return b->sd->nvsize;
    return cxx() && !b->sd->pod_layout && b->sd->dsize ? b->sd->dsize : b->size;
}

bool Parser::base_pack_pattern(Vec<Type*>& bases) {
    usize start = pos_, k = pos_;
    for (int depth = 0;; ++k) {
        Tok kd = toks_[k].kind;
        if (kd == Tok::Eof || kd == Tok::Semi) return false;
        if (depth == 0 && (kd == Tok::LBrace || kd == Tok::Comma)) break;
        if (kd == Tok::Lt || kd == Tok::LParen || kd == Tok::LBrack) ++depth;
        else if (kd == Tok::Gt || kd == Tok::RParen || kd == Tok::RBrack) --depth;
        else if (kd == Tok::Shr) depth -= 2;
    }
    if (k < start + 3 || toks_[k - 1].kind != Tok::Ellipsis) return false;
    PatternPacks pp;
    int n = pattern_packs(start, k - 1, pp, true);
    if (n == -1) return false;
    for (auto& [sy, pk] : pp.packs)
        if (n < 0 && pk->params.size() != pp.packs[0].second->params.size())
            fatal(toks_[start].loc(), "packs expanded together have different lengths (%d and %d)",
                  int(pp.packs[0].second->params.size()), int(pk->params.size()));
    if (n < 0) fatal(toks_[start].loc(), "packs expanded together have different lengths");
    Override packs(pattern_packs_, &pp.packs);
    for (int i = 0; i < n; ++i) {
        usize rmark = renamed_toks_.size();
        pos_ = start;
        push_scope();
        bind_pattern_elem(pp, usize(i));
        Type* b = decl_spec().ty;
        pop_scope();
        undo_renames(rmark);
        complete_lazy(b);
        bases.push_back(b);
    }
    pos_ = k;
    return true;
}

bool Parser::dtor_may_throw(Type* t, bool own) {
    t = t->elem();
    if (!t->is_struct()) return false;
    StructDef* sd = t->sd;
    if (own && sd->dtor && !sd->dtor->implicit) return !sd->dtor->is_noexcept;
    if (sd->dmt_memo) return sd->dmt_memo == 2;
    bool r = any_of(sd->bases, [&](const BaseSpec& b) { return dtor_may_throw(b.ty, true); })
        || any_of(sd->fields, [&](const Field& f) { return !f.variant && dtor_may_throw(f.ty, true); });
    if (sd->complete) sd->dmt_memo = r ? 2 : 1;
    return r;
}

bool Parser::empty_subobject_at(Type* in, u32 at, Type* t, u32 o) {
    if (in->kind == TypeKind::Array) {
        if (!in->base->is_struct() || in->count <= 0 || o < at || !in->base->size) return false;
        u64 i = (o - at) / in->base->size;
        return i < u64(in->count)
            && empty_subobject_at(in->base, at + u32(i * in->base->size), t, o);
    }
    if (!in->is_struct() || !in->sd || at > o || at + in->size <= o) return false;
    if (at == o && same_type(in, t)) return true;
    for (const BaseSpec& b : in->sd->bases)
        if (!b.is_virtual && empty_subobject_at(b.ty, at + b.offset, t, o)) return true;
    for (const Field& f : in->sd->fields)
        if (!f.bit_width && empty_subobject_at(f.ty, at + f.offset, t, o)) return true;
    return false;
}

Type* Parser::packed_bit_unit(Type* t, u64 bit_pos, u32 w) {
    if (w == 0 || w > t->size * 8) return nullptr;
    u64 first = bit_pos / 8, end = (bit_pos + w + 7) / 8;
    u64 u = 1;
    while (u < end - first) u *= 2;
    if (u > 8) return nullptr;
    if (u == t->size) return t;
    if (t->is_enum || t->bitw || t->kind == TypeKind::Bool || !t->is_integer()) return nullptr;
    bool uns = t->is_unsigned();
    return u == 1 ? (uns ? uchar_type : schar_type) : u == 2 ? (uns ? ushort_type : short_type)
         : u == 4 ? (uns ? uint_type : int_type) : (uns ? ulong_type : long_type);
}

static void empty_types_at_zero(Type* t, Vec<Type*>& out, int depth = 0) {
    while (t->kind == TypeKind::Array) {
        if (t->count <= 0) return;
        t = t->base;
    }
    if (!t->is_struct() || !t->sd || depth > 32) return;
    if (t->empty_class()) out.push_back(t);
    for (const BaseSpec& b : t->sd->bases)
        if (!b.is_virtual && b.offset == 0) empty_types_at_zero(b.ty, out, depth + 1);
    for (const Field& f : t->sd->fields)
        if (!f.bit_width && f.offset == 0 && !f.zero_size) empty_types_at_zero(f.ty, out, depth + 1);
}

bool Parser::empty_conflict(StructDef* sd, Type* t, u32 o) {
    Type* e = t->elem();
    if (!e->is_struct() || (sd->bases.empty() && sd->fields.empty())) return false;
    Vec<Type*> ts;
    empty_types_at_zero(t, ts);
    for (Type* et : ts) {
        for (const BaseSpec& b : sd->bases)
            if (!b.is_virtual && empty_subobject_at(b.ty, b.offset, et, o)) return true;
        for (const Field& f : sd->fields)
            if (!f.bit_width && empty_subobject_at(f.ty, f.offset, et, o)) return true;
    }
    return false;
}

static Tok class_key_before(const Vec<Token>& toks, usize k) {
    int d = 0;
    for (usize steps = 0; k-- > 0 && steps < 4096; ++steps) {
        Tok tk = toks[k].kind;
        if (tk == Tok::Gt || tk == Tok::RParen || tk == Tok::RBrack) ++d;
        else if (tk == Tok::Shr) d += 2;
        else if ((tk == Tok::Lt || tk == Tok::LParen || tk == Tok::LBrack) && d > 0) --d;
        else if (tk == Tok::Semi || tk == Tok::RBrace || tk == Tok::LBrace) break;
        else if (d > 0) continue;
        else if (tk == Tok::Ident && toks[k].sym == S_union) return Tok::Ident;
        else if (tk == Tok::KwClass || tk == Tok::KwStruct)
            return tk == Tok::KwClass && k > 0 && toks[k - 1].kind == Tok::KwEnum ? Tok::KwStruct : tk;
    }
    return Tok::Eof;
}

static bool binds_incomplete(const StructDef* sd, bool lazy_too = false) {
    auto incomplete = [=](const Type* t) {
        return t && t->is_struct() && t->sd && !t->sd->complete && (lazy_too || !t->sd->lazy);
    };
    for (auto& [sym, a] : sd->bindings)
        if (incomplete(a.ty) || (a.ty && a.ty->pack && any_of(a.ty->params, incomplete))) return true;
    return false;
}

#if FTLC_CUDA
bool Parser::enumerator_at(usize k) const {
    const Tok before = toks_[k - 1].kind, after = toks_[k + 1].kind;
    return toks_[k].kind == Tok::Ident && (before == Tok::LBrace || before == Tok::Comma)
        && (after == Tok::Comma || after == Tok::Assign || after == Tok::RBrace);
}

u64 Parser::text_key(u64 key, usize from, usize to) const {
    constexpr u64 prime = 1099511628211ULL;
    for (usize k = from; k < to; ++k) {
        const Token& t = toks_[k];
        u64 value = 0;
        if (t.kind == Tok::StrLit || t.kind == Tok::PPNumber) value = fnv1a(lx_.strings[t.str]);
        else if (t.kind == Tok::Ident || t.kind == Tok::IntLit || t.kind == Tok::FloatLit || t.kind == Tok::CharLit)
            value = u64(t.ival);
        key = (((key ^ u64(t.kind)) * prime) ^ value) * prime;
    }
    return key;
}

usize Parser::past_next(usize k, Tok what) const {
    while (toks_[k].kind != what && toks_[k].kind != Tok::Eof) k = past_group(k);
    return k + (toks_[k].kind == what);
}

bool Parser::type_member_text(MemberText& m, usize k) const {
    const Tok first = toks_[k].kind;
    const bool is_friend = word_at(k, S_friend), is_enum = first == Tok::KwEnum;
    const bool check = word_at(k, S_static_assert) || word_at(k, S__Static_assert);
    if (first == Tok::KwUsing || first == Tok::KwTypedef || check || is_friend) {
        for (m.to = k; toks_[m.to].kind != Tok::Semi && toks_[m.to].kind != Tok::Eof;)
            if (is_friend && toks_[m.to].kind == Tok::LBrace) break;
            else m.to = past_group(m.to);
        m.key = text_key(m.key, k, m.to);
        if (toks_[m.to].kind == Tok::LBrace) m.to = closer(m.to);
        if (first == Tok::KwUsing && toks_[k + 2].kind == Tok::Assign) m.name = toks_[k + 1].sym;
        else if (first == Tok::KwTypedef && toks_[m.to - 1].kind == Tok::Ident) m.name = toks_[m.to - 1].sym;
        m.kind = check ? MemberText::Check : MemberText::Name;
        ++m.to;
        return true;
    }
    if (!is_enum && first != Tok::KwStruct && first != Tok::KwClass && !word_at(k, S_union)) return false;
    auto body_or_end = [&](usize at) {
        while (toks_[at].kind != Tok::LBrace && toks_[at].kind != Tok::Semi && toks_[at].kind != Tok::Eof) ++at;
        return at;
    };
    usize name = k + 1;
    if (is_enum && (toks_[name].kind == Tok::KwClass || toks_[name].kind == Tok::KwStruct)) ++name;
    usize end = name + 1 + word_at(name + 1, S_final);
    if (is_enum && toks_[name].kind != Tok::Ident) {
        name = body_or_end(name);
        if (toks_[name].kind == Tok::LBrace && toks_[closer(name) + 1].kind == Tok::Semi) {
            m.to = closer(name) + 2, m.kind = MemberText::Name, m.name = toks_[name + 1].sym;
            m.key = text_key(m.key, k, m.to);
            return true;
        }
    }
    const Tok after = toks_[end].kind;
    if (toks_[name].kind != Tok::Ident || (after != Tok::LBrace && after != Tok::Colon && after != Tok::Semi))
        return false;
    end = body_or_end(end);
    if (toks_[end].kind == Tok::LBrace) end = closer(end) + 1;
    if (toks_[end].kind == Tok::Semi) m.kind = MemberText::Name, m.name = toks_[name].sym;
    m.to = past_next(end, Tok::Semi);
    if (!is_enum) m.key = text_key(m.key, k, m.to);
    for (usize from = k; is_enum && from < m.to;) {
        usize e = from;
        while (e < m.to && !enumerator_at(e)) e = toks_[e].kind == Tok::LParen ? closer(e) + 1 : e + 1;
        m.key = text_key(m.key, from, e), from = e + 1;
    }
    return true;
}

void Parser::data_member_text(MemberText& m, usize end, bool is_static) const {
    m.to = past_next(end, Tok::Semi);
    if (is_static) {
        for (usize k = m.from; k < end; ++k) {
            const Tok next = toks_[k + 1].kind;
            if (toks_[k].kind == Tok::Ident
                && (next == Tok::Semi || next == Tok::Assign || next == Tok::LBrace || next == Tok::LBrack))
                m.name = toks_[k].sym;
        }
        m.kind = MemberText::Name;
        m.key = text_key(m.key, m.from, m.to);
        return;
    }
    for (usize from = m.from; from < m.to;) {
        usize k = from;
        while (k < m.to && toks_[k].kind != Tok::Assign && toks_[k].kind != Tok::LBrace) k = past_group(k);
        m.key = text_key(m.key, from, k);
        while (k < m.to && toks_[k].kind != Tok::Comma && toks_[k].kind != Tok::Semi) k = past_group(k);
        from = k;
    }
}

Parser::MemberText Parser::member_text(usize at, u32 cls) const {
    MemberText m{at, at, fnv_seed, 0, MemberText::Layout, 0};
    usize k = at;
    const bool tmpl = toks_[k].kind == Tok::KwTemplate;
    while (toks_[k].kind == Tok::KwTemplate && toks_[k + 1].kind == Tok::Lt) k = angle_end(k + 1);
    if (tmpl) m.key = text_key(m.key, at, k);
    if (type_member_text(m, k)) return m;
    usize name = 0, params = 0;
    bool is_static = false, is_virtual = false;
    for (;; ++k) {
        const Token &t = toks_[k], &next = toks_[k + 1];
        if (t.kind == Tok::Semi || t.kind == Tok::Assign || t.kind == Tok::LBrace || t.kind == Tok::Eof) break;
        if (t.kind == Tok::KwStatic) is_static = true;
        if (word_at(k, S_virtual)) is_virtual = true;
        if (word_at(k, S_operator)) {
            for (name = k++; toks_[k].kind != Tok::LParen && toks_[k].kind != Tok::Eof; ++k) {}
            params = toks_[k + 1].kind == Tok::RParen && toks_[k + 2].kind == Tok::LParen ? k + 2 : k;
            break;
        }
        if (t.kind == Tok::Ident && next.kind == Tok::LParen) {
            const bool specifier = t.sym == S_decltype || t.sym == S_explicit || t.sym == S_requires
                || t.sym == S_alignas || t.sym == S__Alignas;
            const Tok in = toks_[k + 2].kind;
            if (!specifier && in != Tok::Star && in != Tok::Amp) {
                name = k, params = k + 1;
                break;
            }
            k = closer(k + 1);
        }
    }
    if (!name) {
        data_member_text(m, k, is_static);
        return m;
    }
    k = closer(params) + 1;
    usize end = 0;
    for (bool inits = false; !m.to || m.to == at;) {
        const Tok t = toks_[k].kind, before = toks_[k - 1].kind;
        if (t == Tok::LBrace && !(inits && (before == Tok::Ident || before == Tok::Gt || before == Tok::Shr))) {
            if (!end) end = k;
            m.to = closer(k) + 1, m.body = !tmpl;
        } else if (t == Tok::Semi || t == Tok::Eof) {
            if (!end) end = k;
            m.to = k + 1;
        } else {
            if (t == Tok::Colon && !inits) inits = true, end = k;
            if (word_at(k, S_override)) is_virtual = true;
            k = past_group(k);
        }
    }
    m.key = text_key(m.key, name, end);
    m.name = toks_[name].sym;
    usize p = params + 1 + (toks_[params + 1].kind == Tok::KwConst);
    bool special = name > at && toks_[name - 1].kind == Tok::Tilde;
    if (!tmpl && (m.name == cls || m.name == S_operator) && toks_[p].kind == Tok::Ident && toks_[p].sym == cls) {
        if (toks_[++p].kind == Tok::Lt) p = angle_end(p);
        p += toks_[p].kind == Tok::KwConst;
        special |= toks_[p].kind == Tok::Amp || toks_[p].kind == Tok::AmpAmp;
        special &= m.name == cls || toks_[name + 1].kind == Tok::Assign;
    }
    m.kind = special || is_virtual ? MemberText::Layout : MemberText::Function;
    return m;
}

Vec<Parser::MemberText> Parser::member_texts(usize open, u32 cls) const {
    Vec<MemberText> v;
    u8 access = class_key_before(toks_, open) == Tok::KwClass ? 2 : 0;
    for (usize k = open + 1, e = closer(open); k < e;) {
        const Token& t = toks_[k];
        const bool label = t.kind == Tok::Ident && toks_[k + 1].kind == Tok::Colon
            && (t.sym == S_public || t.sym == S_protected || t.sym == S_private);
        if (label) access = t.sym == S_public ? 0 : t.sym == S_protected ? 1 : 2, k += 2;
        else if (t.kind == Tok::Semi) ++k;
        else v.push_back(member_text(k, cls)), v.back().access = access, k = v.back().to;
    }
    return v;
}

bool Parser::members_of_other_text(usize first, usize again, u32 cls, Vec<MemberText>& added) {
    if (!one_place(first, again)) return false;
    auto same_word = [](const Token& x, const Token& y) { return x.kind != Tok::Ident || x.sym == y.sym; };
    for (; toks_[first].kind != Tok::LBrace; ++first, ++again)
        if (toks_[first].kind != toks_[again].kind || !same_word(toks_[first], toks_[again])) return false;
    if (toks_[again].kind != Tok::LBrace) return false;
    Vec<MemberText> known = member_texts(first, cls), here = member_texts(again, cls);
    auto layout = [](const Vec<MemberText>& v) {
        Vec<u64> keys;
        for (const MemberText& m : v)
            if (m.kind == MemberText::Layout) keys.push_back(m.key);
        return keys;
    };
    if (layout(known) != layout(here)) return false;
    Vec<MemberText>& before = added_members_[first];
    known.insert(known.end(), before.begin(), before.end());
    for (const MemberText& m : here) {
        if (m.kind == MemberText::Check) continue;
        if (auto same = std::ranges::find(known, m.key, &MemberText::key); same != known.end()) {
            const bool renamed = toks_[m.from].kind == Tok::KwEnum
                && !std::equal(&toks_[m.from], &toks_[m.to], &toks_[same->from], same_word);
            if (renamed) added.push_back(m), added.back().part = MemberText::Enumerators;
            if (m.body && none_of(known, [&](const MemberText& k) { return k.key == m.key && k.body; }))
                added.push_back(m), added.back().part = MemberText::Body;
            continue;
        }
        auto of_same_name = [&](const MemberText& k) { return k.kind == MemberText::Name && k.name == m.name; };
        if (m.kind == MemberText::Name && m.name && any_of(known, of_same_name)) return false;
        added.push_back(m);
    }
    before.insert(before.end(), added.begin(), added.end());
    return true;
}

void Parser::give_body_to_declaration(StructDef* sd) {
    Func* f = sd->methods.vec.back();
    for (Func* m : sd->methods) {
        if (m == f || m->method != f->method || m->is_static != f->is_static || m->const_method != f->const_method
            || m->vol_method != f->vol_method || m->ref_qual != f->ref_qual || !same_signature(m->ty, f->ty))
            continue;
        if (sd->dtor == f) sd->dtor = m;
        if (!m->body && !m->lazy) {
            m->lazy = f->lazy, m->in_class = true;
            if (m->referenced) m->queued = true, lazy_queue_.push_back(m);
        }
        sd->methods.vec.pop_back();
        return;
    }
}

void Parser::add_members(Type* st, const Vec<MemberText>& added) {
    Override at(pos_, pos_);
    push_scope();
    enter_class_scope(st);
    for (const MemberText& m : added)
        if (m.part == MemberText::Enumerators) add_enumerators(st->sd, m);
        else class_body(st, st->sd->name, &m);
    pop_scope();
}

void Parser::add_enumerators(StructDef* sd, const MemberText& m) {
    Type* t = sd->nested_named(m.name);
    auto& scope = enums_[t].scope;
    for (usize k = m.from, n = 0; k < m.to; ++k) {
        if (toks_[k].kind == Tok::LParen) k = closer(k);
        if (!enumerator_at(k)) continue;
        const u32 name = toks_[k].sym;
        const i64 value = scope[n++].second;
        if (std::ranges::contains(scope, name, &std::remove_cvref_t<decltype(scope[0])>::first)) continue;
        scope.push_back({name, value});
        if (!enums_[t].scoped) sd->enumerators.push_back({name, value, t}), mark_member_name(name);
    }
}

Type* Parser::class_body(Type* st, u32 name, const MemberText* added) {
#else
Type* Parser::class_body(Type* st, u32 name) {
#endif
    StructDef* sd = st->sd;
    NameSlots fields;
    auto has_field = [&](u32 sym) {
        return member_name(sym) && first_named(fields, sd->fields, sym, [](const Field& f) { return f.name; }) >= 0;
    };
    auto dup_member = [&](u32 sym, SrcLoc loc) {
        if (has_field(sym) && !(cxx() && sym == sym_placeholder_))
            error(loc, "redeclaration of member '{}'", interner().name(sym));
    };
#if FTLC_CUDA
#endif
    u32 incomplete_at = incomplete_param_decls_;
#if !FTLC_CUDA
    bool in_inst = false;
    for (const Type* o = sd->outer; o && o->is_struct() && !in_inst; o = o->sd->outer)
        in_inst = o->sd->tmpl || o->sd->spec_of;
#endif
    bool implicit_nx_dtor = false;
    u32 empty_subobjects_end = 0;
    if (fn_) {
        auto around = [&](const Func* f) {
            for (const Func* g = fn_; g; g = g->cls && g->cls->is_struct() && g->cls->sd->is_closure ? g->cls->sd->closure_of : nullptr)
                if (g == f) return true;
            return false;
        };
        for (const FnStatic& s : fn_statics_)
            if (const Entry* e = around(s.fn) ? lookup(s.name) : nullptr; e && e->kind == EntryKind::Var && e->p == s.var)
                sd->local_statics.push_back({s.name, s.var});
#if FTLC_CUDA
        auto creator = [](const Func* g) -> const Func* {
            return g->cls && g->cls->is_struct() && g->cls->sd->is_closure ? g->cls->sd->closure_of : nullptr;
        };
        auto argument = [&](u32 sym, const Entry* e) {
            for (const Func* g = fn_; g; g = creator(g))
                if (g->lazy)
                    for (const auto& [s, a] : g->lazy->bindings)
                        if (s == sym && (a.obj() ? a.obj() == e->p : a.fn() && a.fn() == e->p)) return true;
            return e->kind == EntryKind::Var && static_cast<Var*>(e->p)->global && static_cast<Var*>(e->p)->nttp;
        };
#endif
        for (u32 d = max<u32>(floor_, 1); cxx() && d <= depth(); ++d)
            for (u32 sym : scopes_[d]) {
                const Entry* e = lookup(sym);
                if (!e || e->depth != d) continue;
#if FTLC_CUDA
                if ((e->kind == EntryKind::Var || e->kind == EntryKind::Func) && argument(sym, e)) {
                    sd->local_names.push_back({sym, static_cast<u8>(e->kind), e->p, e->value});
                    continue;
                }
#endif
                if ((e->kind != EntryKind::Var
                     || (static_cast<Var*>(e->p)->const_init && !static_cast<Var*>(e->p)->global))
                    && e->kind != EntryKind::Func) {
                    sd->local_names.push_back({sym, u8(e->kind), e->p, e->value});
                } else if (e->kind == EntryKind::Var) {
                    Var* v = static_cast<Var*>(e->p);
                    if (auto it = constexpr_image_of_.find(v); it != constexpr_image_of_.end()) v = it->second;
                    else if ((v->global && !interner().name(v->name).starts_with("__nttp")) || sym == S_this) continue;
                    else if (!v->global) v->outer_auto = true;
                    sd->local_names.push_back({sym, u8(EntryKind::Var), v, 0});
                }
            }
        for (auto& [d, u] : block_usings_)
            if (d >= floor_) sd->local_usings.push_back(u);
        for (auto& [d, u] : lib_usings_)
            if (d >= floor_) sd->local_lib_usings.push_back(u);
    }
    Type* sv_body = body_class_;
    body_class_ = st;
    if (cxx()) defining_.push_back(sd);
    bool sv_lazy_types = exchange(decl_types_lazy_, false);
    ++class_body_depth_;
    usize shadow_mark = member_shadows_.size();
    u32 local_depth = cxx() && (fn_ || (sd->outer && depth() > 0 && depth() == floor_)) ? depth() : 0;
    usize local_mark = scopes_.back().size();
    Vec<Type*> bases;
    struct BaseFlags {
        bool is_virtual = false;
        u8 access = 0;
        bool dependent = false;
    };
    Vec<BaseFlags> flags;
    if (is_ident(S_final) && (peek(1).kind == Tok::LBrace || peek(1).kind == Tok::Colon)) next(), final_pending_ = true;
    if (final_pending_) st->sd->is_final = true, final_pending_ = false;
    struct Basing {
        Vec<StructDef*>& v;
        ~Basing() { v.pop_back(); }
    } basing{basing_};
    basing_.push_back(sd);
#if FTLC_CUDA
#else
    bool hidden = class_key_before(toks_, pos_) == Tok::KwClass;
#endif
#if FTLC_CUDA
    if (added) pos_ = added->from, sd->complete = false;
    bool hidden = added ? added->access != 0 : class_key_before(toks_, pos_) == Tok::KwClass;
#endif
    auto dependent_name = [&](u32 s) {
        for (Type* c = st; c && c->is_struct(); c = c->sd->outer ? c->sd->outer : c->sd->local_in) {
            if (c->sd->tmpl && c->sd->tmpl->name == s) return true;
            if (std::ranges::contains(c->sd->bindings, s, &PlainPair<u32, TArg>::first)) return true;
            if (Func* f = c->sd->local_fn;
                f && f->inst_of && std::ranges::contains(f->inst_of->params, s, &TParamDef::sym))
                return true;
        }
        return false;
    };
    auto dependent_spec = [&](usize from, usize to) {
        if (!cxx() || in_runtime()) return false;
        for (usize q = from; q < to; ++q)
            if (toks_[q].kind == Tok::Ident && !(q > from && toks_[q - 1].kind == Tok::ColonColon)
                && dependent_name(toks_[q].sym))
                return true;
        return false;
    };
    auto need_class = [&](Type* b) {
        if (!b->is_class() || !b->sd->complete)
            fatal(peek().loc(), "base class '{}' is {}", Types::display(b),
                  b->is_class() ? "incomplete" : "not a class");
    };
    auto pack_bases = [&](usize n0, BaseFlags f) {
        for (usize i = n0; i < bases.size(); ++i)
            if (!bases[i]->is_owning() || sd->lib_base) need_class(bases[i]);
            else sd->lib_base = bases[i], bases.erase(bases.begin() + (i--));
        flags.resize(bases.size(), f);
    };
#if FTLC_CUDA
    if (!added && accept(Tok::Colon)) {
#else
    if (accept(Tok::Colon)) {
#endif
        do {
            bool is_virt = false;
            u8 hide = hidden ? 2 : 0;
            while (is_ident(S_public) || is_ident(S_private) || is_ident(S_protected) || is_ident(S_virtual)) {
                is_virt |= is_ident(S_virtual);
                if (!is_ident(S_virtual)) hide = is_ident(S_public) ? 0 : is_ident(S_protected) ? 1 : 2;
                next();
            }
            flags.resize(bases.size());
            if (usize at = pos_, n0 = bases.size(); base_pack_pattern(bases)) {
                pack_bases(n0, {is_virt, hide, dependent_spec(at, pos_)});
                continue;
            }
            usize spec_at = pos_;
            Type* b = nullptr;
            auto type_named = [&](usize at, auto find) -> Type* {
                if (peek(at).kind != Tok::Ident || (peek(at + 1).kind != Tok::LBrace && peek(at + 1).kind != Tok::Comma))
                    return nullptr;
                const Entry* e = find(peek(at).sym);
                if (!e || (e->kind != EntryKind::Var && e->kind != EntryKind::Func && e->kind != EntryKind::EnumConst))
                    return nullptr;
                type_lookup_ = true;
                const Entry* te = find(peek(at).sym);
                type_lookup_ = false;
                if (!te || te->kind != EntryKind::Type) return nullptr;
                pos_ += at + 1;
                return static_cast<Type*>(te->p);
            };
            if (cxx()) b = type_named(0, [&](u32 s) { return lookup(s); });
            if (!b && cxx() && (is(Tok::Ident) || is(Tok::ColonColon))) {
                usize qe;
                if (int q = qual_chain(0, &qe); q >= 0) b = type_named(qe, [&](u32 s) { return lookup_in(u32(q), s); });
            }
            if (!b) {
                in_base_clause_ = true;
                b = decl_spec().ty;
                in_base_clause_ = false;
            }
            complete_lazy(b);
            bool dep = dependent_spec(spec_at, pos_);
            if (usize n0 = bases.size(); is_arg_pack(b) && accept(Tok::Ellipsis)) {
                for (Type* el : b->params) complete_lazy(el), bases.push_back(el);
                pack_bases(n0, {is_virt, hide, dep});
                continue;
            }
            if (b->is_owning() && cxx() && !sd->lib_base) {
                sd->lib_base = b;
                if (hide)
                    sd->nonpub.push_back({interner().intern("__ftl_lib_base_access"), hide});
                continue;
            }
            need_class(b);
            if (b->sd->is_final && cxx()) [[unlikely]]
                fatal(toks_[spec_at].loc(), "cannot derive from 'final' base '{}' in derived type '{}'",
                      Types::display(b), Types::display(st));
            bases.push_back(b);
            flags.push_back({is_virt, hide, dep});
        } while (accept(Tok::Comma));
    }
    flags.resize(bases.size());
    for (usize i = 0; i < bases.size(); ++i) {
        auto add = [&](Type* v) {
            for (const VBase& x : sd->vbases)
                if (x.ty->sd == v->sd) return;
            sd->vbases.push_back({v, 0, 0});
        };
        for (const VBase& x : bases[i]->sd->vbases) add(x.ty);
        if (flags[i].is_virtual) add(bases[i]);
    }
#if !FTLC_CUDA
    if (!is(Tok::LBrace)) fatal(peek().loc(), "expected class body");
#endif
#if FTLC_CUDA
    if (!added && !is(Tok::LBrace)) fatal(peek().loc(), "expected class body");
#endif
    bool base_virtual = any_of(bases, [](Type* b) { return b->sd->virtual_fns; });
#if !FTLC_CUDA
    bool declares_virtual = cxx() && !base_virtual && scan_for_virtual();
    sd->virtual_fns = declares_virtual || base_virtual;
    next();
#endif
#if FTLC_CUDA
    bool declares_virtual = !added && cxx() && !base_virtual && scan_for_virtual();
    if (!added) sd->virtual_fns = declares_virtual || base_virtual, next();
#endif
    usize poly_base = bases.size();
    for (usize i = 0; i < bases.size() && poly_base == bases.size(); ++i)
        if (bases[i]->sd->polymorphic && !flags[i].is_virtual) poly_base = i;
    bool base_poly = poly_base < bases.size();
    if (base_poly && sd->lazy_members) sd->lazy_members = nullptr;
#if FTLC_CUDA
    if (!added && !sd->vbases.empty()) declares_virtual = true;
#else
    if (!sd->vbases.empty()) declares_virtual = true;
#endif
    u32 off = 0, align = 1, union_size = 0;
    u64 bit_pos = 0;
    auto layout_add = [&](u32 o, u64 n) -> u32 {
        if (u64{o} + n > u64{0xFFFFFFFF}) [[unlikely]]
            fatal(peek().loc(), "'{}' is too large (FTLC objects must be smaller than 4 GiB)",
                  Types::display(st));
        return u32(o + n);
    };
    auto layout_round = [&](u32 o, u64 a) -> u32 { return u32(layout_add(o, a - 1) & ~(a - 1)); };
    bool in_bits = false;
    u8 bit_group = 0;
    auto end_bits = [&] {
        if (!in_bits) return;
        off = layout_add(0, (bit_pos + 7) / 8);
        in_bits = false;
        ++bit_group;
    };
    u32 packed = packed_body_ & 0xff;
    bool packed_by_attr = packed_body_ & 0x100;
    packed_body_ = 0;
#if !FTLC_CUDA
    sd->packed_layout = packed != 0;
    sd->pragma_pack = packed_by_attr ? 0 : u8(packed);
    u32 align_as = 0;
#endif
#if FTLC_CUDA
    if (!added) sd->packed_layout = packed != 0, sd->pragma_pack = packed_by_attr ? 0 : u8(packed);
    u32 align_as = 0;
#endif
    auto al = [&](Type* t) {
        bool kept = packed_by_attr && cxx() && !packable(t);
        sd->unpacked_member |= kept;
        return packed && !kept ? min(packed, t->align) : t->align;
    };
    if (declares_virtual && !base_poly) {
        sd->polymorphic = true;
        sd->cid_offset = 0;
        off = 8;
    }
    for (usize i = 0; i < bases.size(); ++i) {
        Type* b = bases[i];
        const BaseFlags& f = flags[i];
        u32 ba = sd->pragma_pack ? min<u32>(sd->pragma_pack, b->align) : b->align;
        if (f.is_virtual) {
            sd->bases.push_back({b, 0, true, f.access == 0, f.dependent, f.access});
            continue;
        }
        if (cxx() && empty_class(b)) {
            u32 at = 0;
            if (empty_conflict(sd, b, at))
                for (at = layout_round(off, ba); empty_conflict(sd, b, at); at = layout_add(at, ba)) {
                }
            sd->bases.push_back({b, at, false, f.access == 0, f.dependent, f.access});
            empty_subobjects_end = max(empty_subobjects_end, layout_add(at, b->size));
            align = max(align, ba);
            continue;
        }
        off = layout_round(off, ba);
        while (cxx() && empty_conflict(sd, b, off)) off = layout_add(off, ba);
        sd->bases.push_back({b, off, false, f.access == 0, f.dependent, f.access});
        off = layout_add(off, base_extent(b));
        align = max(align, ba);
        if (cxx() && provisional_.contains(b->sd))
            laid_out_with_[b->sd].push_back(st);
    }
    for (auto& [sym, a] : sd->bindings)
        if (a.ty && may_name_nested_type(sym) && sym < table_.size() && !table_[sym].empty() && table_[sym].back().p == a.ty)
            for (const BaseSpec& b : sd->bases) {
                Type* t = !b.dependent && b.ty->is_struct() ? b.ty->sd->nested_named(sym) : nullptr;
                if (!t && !b.dependent && b.ty->is_struct()) t = base_member_type(b.ty, sym, 0, true);
                if (t) {
                    table_[sym].back().p = t, forget_lookup(sym);
                    break;
                }
            }
#if FTLC_CUDA
    if (!added && sd->lib_base) {
#else
    if (sd->lib_base) {
#endif
        off = layout_round(off, 8);
        sd->fields.push_back({S___base, sd->lib_base, off});
        sd->fields.back().intrinsic_base = true;
        mark_member_name(S___base);
        off = layout_add(off, sd->lib_base->size);
        align = max(align, 8u);
    }
    if (base_poly) {
        sd->polymorphic = true;
        sd->cid_offset = bases[poly_base]->sd->cid_offset + sd->bases[poly_base].offset;
    }
#if FTLC_CUDA
    if (!added)
        for (VBase& v : sd->vbases) {
            off = layout_round(off, target_ptr_size);
            v.ptr_offset = off;
            off = layout_add(off, target_ptr_size);
            align = max(align, target_ptr_size);
        }
    else
        for (const BaseSpec& b : sd->bases) bases.push_back(b.ty);
#else
    for (VBase& v : sd->vbases) {
        off = layout_round(off, target_ptr_size);
        v.ptr_offset = off;
        off = layout_add(off, target_ptr_size);
        align = max(align, target_ptr_size);
    }
#endif
    u32 ctor_name = sd->tmpl ? sd->tmpl->name : sd->ctor_name ? sd->ctor_name : name;
    struct Friend {
        Func* f;
        Vec<Var*> params;
        usize at;
    };
    Vec<Friend> friends;
    struct SelfInit {
        Var* g;
        usize pos;
        bool is_const;
    };
    Vec<SelfInit> self_inits;
    Type* pre_ty = nullptr;
#if FTLC_CUDA
    if (!added) sd->declared_as_class = hidden;
#else
    sd->declared_as_class = hidden;
#endif
    usize body_begin = pos_;
#if FTLC_CUDA
    u8 acc = added ? added->access : hidden ? 2 : 0;
#else
    u8 acc = hidden ? 2 : 0;
#endif
    usize mark_fields = sd->fields.size(), mark_statics = sd->statics.size(), mark_nested = sd->nested.size(),
          mark_enums = sd->enumerators.size(), mark_methods = sd->methods.size(),
          mark_using = sd->using_members.size(), mark_tmpls = sd->member_templates.size(),
          mark_ntmpls = sd->nested_templates.size();
    sd->user_class = cxx() && !in_runtime();
    sd->local_class = fn_ != nullptr;
    auto flush_access = [&] {
        if (acc && sd->user_class) {
            for (usize i = mark_fields; i < sd->fields.size(); ++i) sd->nonpub.push_back({sd->fields[i].name, acc});
            for (usize i = mark_statics; i < sd->statics.size(); ++i) sd->nonpub.push_back({sd->statics[i].first, acc});
            for (usize i = mark_nested; i < sd->nested.size(); ++i) sd->nonpub.push_back({sd->nested[i].first, acc});
            for (usize i = mark_enums; i < sd->enumerators.size(); ++i) sd->nonpub.push_back({sd->enumerators[i].sym, acc});
            for (usize i = mark_using; i < sd->using_members.size(); ++i)
                sd->nonpub.push_back({sd->using_members[i], acc});
            for (usize i = mark_methods; i < sd->methods.size(); ++i)
                if (!sd->methods[i]->inst_depth) sd->methods[i]->access = acc;
            for (usize i = mark_tmpls; i < sd->member_templates.size(); ++i)
                if (!friend_tmpls_.contains(sd->member_templates[i])) sd->member_templates[i]->access = acc;
            for (usize i = mark_ntmpls; i < sd->nested_templates.size(); ++i)
                sd->nonpub.push_back({sd->nested_templates[i].first, acc});
        }
        mark_fields = sd->fields.size(), mark_statics = sd->statics.size(), mark_nested = sd->nested.size();
        mark_enums = sd->enumerators.size(), mark_methods = sd->methods.size();
        mark_using = sd->using_members.size(), mark_tmpls = sd->member_templates.size();
        mark_ntmpls = sd->nested_templates.size();
    };
    bool nx_deferrable = cxx() && !sd->polymorphic && implicit_instance(sd) && !in_pattern_;
    usize nx_first = nx_defer_.size();
#if FTLC_CUDA
    auto leave = [&] {
        usize resume = pos_;
        for (auto& fr : friends) {
            if (fr.f->body) continue;
            fr.f->in_class = true;
            if (sd->tmpl || sd->outer || class_body_depth_ > 1) {
                fr.f->lazy = arena().make<LazyBody>(fr.at, fr.params);
                fr.f->set_friend_of(st);
                continue;
            }
            SavedState s = save();
            pos_ = fr.at;
            friend_class_ = st;
            function_body(fr.f, fr.params);
            friend_class_ = nullptr;
            restore(s);
        }
        pos_ = resume;
        body_class_ = sv_body;
        decl_types_lazy_ = sv_lazy_types;
        --class_body_depth_;
        for (usize i = shadow_mark; i < member_shadows_.size(); ++i) {
            auto& stack = table_[member_shadows_[i].first];
            forget_lookup(member_shadows_[i].first);
            for (usize j = stack.size(); j-- > 0;)
                if (stack[j].member && stack[j].p == member_shadows_[i].second) {
                    stack.erase(stack.begin() + j);
                    break;
                }
        }
        member_shadows_.resize(shadow_mark);
        if (local_depth && local_depth == depth()) {
            Vec<u32>& sc = scopes_.back();
            for (usize i = sc.size(); i-- > local_mark;)
                if (Vec<Entry>& es = table_[sc[i]];
                    es.back().member && class_scoped(sc[i], es.back().kind, es.back().p)) {
                    es.pop_back();
                    forget_lookup(sc[i]);
                    sc.erase(sc.begin() + i);
                }
        }
    };
    while (added ? pos_ < added->to : !accept(Tok::RBrace)) {
#else
    while (!accept(Tok::RBrace)) {
#endif
        decl_types_lazy_ = false;
        if (peek().kind == Tok::Ident && peek(1).kind == Tok::Colon) {
            u32 a = peek().sym;
            if (a == S_public || a == S_private || a == S_protected) {
                flush_access();
                hidden = a != S_public;
                acc = a == S_public ? 0 : a == S_protected ? 1 : 2;
                pos_ += 2;
                continue;
            }
        }
        if (accept(Tok::Semi)) continue;
        if (pos_ < user_start_ && lib_attr_ahead()) {
            lib_fn_attributes();
            continue;
        }
        if (is_ident(S___ftl_packed)) {
            next();
            packed = 1, packed_by_attr = true;
            sd->packed_layout = true, sd->pragma_pack = 0;
            continue;
        }
        if (is_ident(sym_ftl_alignas_)) {
            next();
            expect(Tok::LParen);
            SrcLoc aloc = peek().loc();
            i64 a = alignas_operand();
            expect(Tok::RParen);
            check_alignment(a, aloc);
            align_as = max(align_as, u32(a));
            if (cxx()) st->align = max(st->align, align_as);
            continue;
        }
        if (is_ident(S_static_assert) || is_ident(S__Static_assert)) {
            static_assertion();
            continue;
        }
        if (is(Tok::Ident) && guide_decl(nullptr)) continue;
        if (sd->lazy_members && lazy_member_skip(sd)) continue;
        if (is(Tok::KwTemplate)) {
            note_template_at(st);
            member_template(st);
            continue;
        }
        if (cxx() && !is(Tok::KwUsing) && !is(Tok::KwTypedef) && !is(Tok::KwEnum))
            if (TemplateDef* ab = abbreviated_template()) {
                member_template(st, ab);
                continue;
            }
        if (is(Tok::KwUsing) && peek(1).kind == Tok::KwEnum) {
            pos_ += 2;
            Type* et;
            if (auto* sc = using_enum_scope(et))
                for (auto& [sym, v] : *sc) {
                    sd->enumerators.push_back({sym, v, et});
                    mark_member_name(sym);
                    declare(sym, EntryKind::EnumConst, et, v, {});
                }
            expect(Tok::Semi);
            continue;
        }
        if (is(Tok::KwUsing)) {
            next();
            if (using_enumerator(sd)) continue;
            if (!(peek().kind == Tok::Ident && peek(1).kind == Tok::Assign)) {
                for (;;) {
                    bool tn = accept(Tok::KwTypename);
                    if (tn) {
                        usize e = pos_;
                        int d = 0;
                        while (toks_[e].kind != Tok::Eof
                               && !(d == 0 && (toks_[e].kind == Tok::Comma || toks_[e].kind == Tok::Semi))) {
                            d += angle_nesting(toks_[e].kind);
                            ++e;
                        }
                        u32 mn = toks_[e - 1].sym;
                        Type* t = type_name();
                        sd->add_nested(mn, t);
                        declare(mn, EntryKind::Type, t, 0, {});
                        pos_ = e;
                        if (!accept(Tok::Comma)) break;
                        continue;
                    }
#if FTLC_CUDA
                    usize named_at = 0;
                    const int named_ns = qual_chain(0, &named_at);
                    if (accept(Tok::ColonColon)) --named_at;
                    auto in_named_ns = [&](const Type* b) {
                        return named_ns >= 0 && b && ns_effective(b->sd->ns) == ns_effective(u32(named_ns));
                    };
#endif
                    usize k = 0, last = 0;
                    bool dt = false;
                    if (is_ident(S_decltype) && peek(1).kind == Tok::LParen) {
                        usize j = closer(pos_ + 1) - pos_;
                        if (peek(j + 1).kind == Tok::ColonColon && peek(j + 2).kind == Tok::Ident) {
                            dt = true;
                            k = j + 2;
                        }
                    }
                    while (!dt && peek(k).kind == Tok::Ident) {
                        usize j = k + 1;
                        if (peek(j).kind == Tok::Lt) {
                            int depth = 0;
                            for (; peek(j).kind != Tok::Eof && peek(j).kind != Tok::Semi; ++j) {
                                if (peek(j).kind == Tok::Lt) ++depth;
                                if (peek(j).kind == Tok::Gt && --depth == 0) break;
                                if (peek(j).kind == Tok::Shr && (depth -= 2) <= 0) break;
                            }
                            if (peek(j).kind != Tok::Gt && peek(j).kind != Tok::Shr) break;
                            ++j;
                        }
                        if (peek(j).kind != Tok::ColonColon) break;
                        last = k;
                        k = j + 1;
                    }
                    if (k == 0 || peek(k).kind != Tok::Ident) break;
                    Type* alias = nullptr;
#if FTLC_CUDA
                    auto class_entry = [&] {
                        const u32 sym = peek(last).sym;
                        return last == named_at && named_ns >= 0 ? lookup_in(u32(named_ns), sym) : lookup(sym);
                    };
#endif
                    if (!dt)
#if FTLC_CUDA
                        if (const Entry* ae = class_entry(); ae && ae->kind == EntryKind::Type)
#else
                        if (const Entry* ae = lookup(peek(last).sym); ae && ae->kind == EntryKind::Type)
#endif
                            alias = static_cast<Type*>(ae->p);
                    if (!dt && last >= 2 && peek(last - 1).kind == Tok::ColonColon) {
                        usize qe = 0;
                        int q = qual_chain(0, &qe);
                        const Entry* ae = qe == last && q != qual_none ? lookup_q(q, peek(last).sym) : nullptr;
                        if (ae && ae->kind == EntryKind::Type) alias = static_cast<Type*>(ae->p);
                    }
                    u32 bn = peek(last).sym;
                    if (const Entry* ae = dt ? nullptr : lookup(bn); ae && ae->kind == EntryKind::Template
                        && static_cast<TemplateDef*>(ae->p)->is_alias) {
                        usize at = past_qualifier_ids(static_cast<TemplateDef*>(ae->p)->pos);
                        if (toks_[at].kind == Tok::Ident) bn = toks_[at].sym;
                    }
                    bool ctor = !dt && (peek(k).sym == peek(last).sym || peek(k).sym == bn
                                        || (alias && alias->is_struct()
                                            && (alias->sd->name == peek(k).sym
                                                || (alias->sd->tmpl && alias->sd->tmpl->name == peek(k).sym))));
                    if (ctor) {
                        bool pack = alias && is_arg_pack(alias) && peek(k + 1).kind == Tok::Ellipsis;
                        auto by_name = [&](const Type* b) {
                            return b->is_struct() && (b->sd->name == bn || (b->sd->tmpl && b->sd->tmpl->name == bn));
                        };
                        if (!alias && !in_pattern_ && peek(last + 1).kind == Tok::Lt && none_of(bases, by_name))
                            softly([&] {
                                Override at(pos_, pos_);
                                usize qe = 0;
                                int q = qual_chain(0, &qe);
                                if (qe != last) return false;
                                const Entry* te = q == qual_none ? lookup(peek(last).sym) : lookup_q(q, peek(last).sym);
                                if (!te || te->kind != EntryKind::Template || !static_cast<TemplateDef*>(te->p)->is_alias) return false;
                                pos_ += last + 1;
                                auto* at_def = static_cast<TemplateDef*>(te->p);
                                alias = instantiate_class(at_def, parse_template_arg_list(at_def));
                                return true;
                            });
#if FTLC_CUDA
                        const bool choose = last == named_at
                            && any_of(bases, [&](const Type* b) { return by_name(b) && in_named_ns(b); });
                        const Type* exact = nullptr;
                        if (!choose && !in_pattern_ && last > named_at && std::ranges::count_if(bases, by_name) > 1)
                            softly([&] {
                                Override at(pos_, pos_);
                                const usize end = pos_ + last + 1;
                                exact = type_name();
                                auto same = [&](const Type* b) { return b->is_struct() && b->sd == exact->sd; };
                                if (pos_ != end || none_of(bases, same)) exact = nullptr;
                                return exact != nullptr;
                            });
#endif
                        for (Type* b : bases)
#if FTLC_CUDA
                            if (b->is_struct() && (exact ? b->sd == exact->sd : !choose || in_named_ns(b))
#else
                            if (b->is_struct()
#endif
                                && (b->sd->name == bn || (b->sd->tmpl && b->sd->tmpl->name == bn)
                                    || (b->sd->spec_of && b->sd->spec_of->name == bn)
                                    || (alias && alias->is_struct() && alias->sd == b->sd)
                                    || (is_function_wrapper(b) && is_function_wrapper_name(interner().name(bn)))
                                    || (pack && any_of(alias->params, [&](const Type* el) {
                                            return el->is_struct() && el->sd == b->sd;
                                        })))) {
                                if (!sd->inherit_ctors) sd->inherit_ctors = b;
                                else if (sd->inherit_ctors->sd != b->sd && !std::ranges::contains(sd->inherit_more, b))
                                    sd->inherit_more.push_back(b);
                            }
                        if (Type* lb = sd->lib_base; lb && !sd->inherit_ctors
                            && ((alias && alias->is_struct() && alias->sd == lb->sd)
                                || interner().name(bn) == (lb->is_vector() ? "vector" : "basic_string")))
                            sd->inherit_ctors = lb;
                    }
                    auto alias_base = [&](auto& self, Type* b) -> Type* {
                        if (!b->is_struct()) return nullptr;
                        if (b->sd == alias->sd) return b;
                        for (const BaseSpec& x : b->sd->bases)
                            if (Type* r = self(self, x.ty)) return r;
                        return nullptr;
                    };
#if FTLC_CUDA
                    const bool choose_named = last == named_at
                        && any_of(bases, [&](Type* b) { return in_named_ns(base_named(b, peek(last).sym)); });
                    auto named = [&](Type* b) {
                        Type* nb = base_named(b, peek(last).sym);
                        return choose_named && !in_named_ns(nb) ? nullptr : nb;
                    };
#endif
                    auto instance_base = [&]() -> Type* {
                        if (!sd->user_class || in_runtime() || peek(k + 1).kind == Tok::Ellipsis
                            || peek(last + 1).kind != Tok::Lt)
                            return nullptr;
#if FTLC_CUDA
                        const Entry* te = class_entry();
                        const bool found = te && te->kind == EntryKind::Template;
                        TemplateDef* ct = found ? static_cast<TemplateDef*>(te->p) : nullptr;
                        if (alias && alias->is_struct()) ct = alias->sd->tmpl;
                        if (!ct || !ct->is_class) return nullptr;
#else
                        const Entry* te = lookup(peek(last).sym);
                        if (!te || te->kind != EntryKind::Template || !static_cast<TemplateDef*>(te->p)->is_class)
                            return nullptr;
                        auto* ct = static_cast<TemplateDef*>(te->p);
#endif
                        Vec<TArg> want;
                        usize sv = pos_;
                        pos_ += last + 1;
                        bool ok = softly([&] { return want = template_args(ct, parse_template_arg_list(ct)), true; });
                        pos_ = sv;
                        if (!ok) return nullptr;
                        String key = targ_key(want);
                        auto find = [&](auto& self, Type* b) -> Type* {
                            if (!b->is_struct()) return nullptr;
#if FTLC_CUDA
                            if (b->sd->tmpl == ct || b->sd->spec_of == ct) {
#else
                            if (b->sd->tmpl == ct) {
#endif
                                const auto& pa = b->sd->primary_args.empty() ? b->sd->bindings : b->sd->primary_args;
                                Vec<TArg> have;
                                for (usize i = 0; i < pa.size() && i < want.size(); ++i) have.push_back(pa[i].second);
                                if (targ_key(have) == key) return b;
                            }
                            for (const BaseSpec& x : b->sd->bases)
                                if (Type* r = self(self, x.ty)) return r;
                            return nullptr;
                        };
                        for (Type* b : bases)
                            if (Type* r = find(find, b)) return r;
                        return nullptr;
                    };
                    if (ctor) {
                    } else if (peek(k).sym == S_operator) {
#if FTLC_CUDA
                        Type* nb = dt ? nullptr : instance_base();
#else
                        Type* nb = dt || alias ? nullptr : instance_base();
#endif
                        if (!nb && !dt && peek(last + 1).kind == Tok::ColonColon)
                            for (Type* b : bases)
#if FTLC_CUDA
                                if ((nb = alias && alias->is_struct() ? alias_base(alias_base, b) : named(b)))
#else
                                if ((nb = alias && alias->is_struct() ? alias_base(alias_base, b) : base_named(b, peek(last).sym)))
#endif
                                    break;
                        pos_ += k + 1;
                        DeclSpec cds;
                        u32 on = is_type_start(0) || is(Tok::KwBool)
                            ? conversion_name(conversion_type_id(&cds))
                            : operator_name();
                        sd->using_members.push_back(on);
                        mark_member_name(on);
                        if (nb) sd->using_from.push_back({on, nb});
                        if (!accept(Tok::Comma)) break;
                        continue;
                    } else {
                        sd->using_members.push_back(peek(k).sym);
                        mark_member_name(peek(k).sym);
#if FTLC_CUDA
                        Type* inst = dt ? nullptr : instance_base();
#else
                        Type* inst = dt || alias ? nullptr : instance_base();
#endif
                        if (!dt && (peek(last + 1).kind == Tok::ColonColon || inst))
                            for (Type* b : bases)
                                if (Type* nb = inst ? inst
#if FTLC_CUDA
                                        : alias && alias->is_struct() ? alias_base(alias_base, b) : named(b)) {
#else
                                        : alias && alias->is_struct() ? alias_base(alias_base, b) : base_named(b, peek(last).sym)) {
#endif
                                    sd->using_from.push_back({peek(k).sym, nb});
                                    u32 off;
                                    bool fn = false;
                                    for (Func* m : sd->methods.all()) fn |= m->method == peek(k).sym;
                                    if (fn && sd->user_class && !in_runtime() && find_field(nb, peek(k).sym, &off)) {
                                        StringView bn = interner().name(peek(last).sym), mn = interner().name(peek(k).sym);
                                        fatal(peek(k).loc(), "'using {}::{}' conflicts with a previous declaration",
                                              bn, mn);
                                    }
                                    break;
                                }
                        if (k == 2 && sd->user_class && !(sd->tmpl && sd->tmpl->runtime) && !in_runtime())
                            if (const Entry* be = lookup(peek().sym); be && be->kind == EntryKind::Type)
                                check_using_access(static_cast<Type*>(be->p), peek(k).sym, peek(k).loc());
                    }
                    if (dt || ctor) {
                    } else if (k == 2 || peek(last + 1).kind == Tok::Lt) {
                        usize save = pos_;
                        Type* q = nullptr;
                        if (k != 2) {
                            for (Type* b : bases)
                                if (b->is_struct() && b->sd->tmpl && b->sd->tmpl->name == peek(last).sym) q = b;
                        } else if (const Entry* be = lookup(peek().sym); be && be->kind == EntryKind::Type)
                            q = static_cast<Type*>(be->p);
                        if (q && q->is_struct()) {
                            u32 mn = peek(k).sym;
                            Type* found = nullptr;
                            for (StructDef* c = q->sd; c && !found;) {
                                for (auto& [nm, nt] : c->nested)
                                    if (nm == mn) found = nt;
                                if (found || c->bases.empty()) break;
                                c = c->bases[0].ty->sd;
                            }
                            if (found) {
                                sd->add_nested(mn, found);
                                declare(mn, EntryKind::Type, found, 0, {});
                            }
                        }
                        pos_ = save;
                    }
                    pos_ += k + 1;
                    if (!accept(Tok::Comma)) break;
                }
            }
            if (peek().kind == Tok::Ident && peek(1).kind == Tok::Assign) {
                u32 n = next().sym;
                next();
#if FTLC_CUDA
                decl_types_lazy_ = !in_runtime();
#else
                decl_types_lazy_ = sd->tmpl || sd->spec_of || in_inst;
#endif
                Type* t = alias_type();
                decl_types_lazy_ = false;
                sd->add_nested(n, t);
                declare(n, EntryKind::Type, t, 0, {});
            }
            while (!accept(Tok::Semi)) next();
            continue;
        }
        usize ek = 1;
        if (is(Tok::KwEnum) && (peek(1).kind == Tok::KwClass || peek(1).kind == Tok::KwStruct)) ek = 2;
        if (is(Tok::KwEnum) && peek(ek).kind == Tok::Ident) ++ek;
        bool enum_declares_member = false;
        usize eb = ek;
        if (is(Tok::KwEnum) && peek(ek).kind == Tok::Colon && (cxx() || is_type_start(ek + 1)))
            while (peek(eb).kind != Tok::LBrace && peek(eb).kind != Tok::Semi && peek(eb).kind != Tok::Eof) ++eb;
        if (is(Tok::KwEnum) && peek(eb).kind == Tok::LBrace) {
            usize k = closer(pos_ + eb) - pos_ + 1;
            enum_declares_member = peek(k).kind != Tok::Semi;
            if (enum_declares_member) enum_owner_ = sd;
        }
        if (cxx() && is_ident(S___ftl_mode) && peek(1).kind == Tok::LParen && peek(3).kind == Tok::RParen
            && peek(4).kind == Tok::KwEnum)
            enum_owner_ = sd;
        if (is(Tok::KwEnum) && !enum_declares_member
            && (peek(ek).kind == Tok::LBrace || (peek(ek).kind == Tok::Colon && (cxx() || is_type_start(ek + 1)))
                || (cxx() && peek(ek).kind == Tok::Semi && peek(ek - 1).kind == Tok::Ident))) {
            enum_spec(sd);
            accept(Tok::Semi);
            continue;
        }
        if ((is(Tok::KwStruct) || is(Tok::KwClass) || is_ident(S_union)) && peek(1).kind == Tok::Ident
            && peek(1).sym != S___ftl_packed && (peek(2).kind == Tok::LBrace || peek(2).kind == Tok::Colon
                || (cxx() && peek(2).kind == Tok::Semi)
                || (peek(2).kind == Tok::Ident && peek(2).sym == S_final
                    && (peek(3).kind == Tok::LBrace || peek(3).kind == Tok::Colon)))) {
            u32 n = peek(1).sym;
            nested_outer_ = st;
            Type* t = struct_spec();
            nested_outer_ = nullptr;
            for (Type* c = st; c; c = c->sd->outer)
                if (c == t)
                    fatal(peek().loc(), "nested class '{}' names an enclosing class", Types::display(t));
            t->sd->outer = st;
            if (sd->nested_named(n) != t) sd->add_nested(n, t);
            if (!accept(Tok::Semi)) pre_ty = t;
            else continue;
        } else if (usize open = 1; cxx() && (is(Tok::KwStruct) || is(Tok::KwClass) || is_ident(S_union))
                   && (peek(1).kind == Tok::LBrace || (peek(1).kind == Tok::Colon && (open = unnamed_class_body())))) {
            usize k = closer(pos_ + open) - pos_;
            if (peek(k + 1).kind == Tok::Ident || peek(k + 1).kind == Tok::Star || peek(k + 1).kind == Tok::Semi) {
                nested_outer_ = st;
                Type* t = struct_spec();
                nested_outer_ = nullptr;
                t->sd->outer = st;
                pre_ty = t;
            }
        }
        usize member_from = pos_;
        bool is_virtual = false, is_inline = false, is_explicit = false, is_friend = false, is_static = false, is_constexpr = false;
        bool is_consteval = false, is_constinit = false;
        bool is_mutable = false, no_unique = false;
        if (is_ident(S_friend, 1) && !is_ident(S_friend) && is_type_start(0))
            std::swap(toks_[pos_], toks_[pos_ + 1]);
        for (usize k = pos_; toks_[k].kind == Tok::Ident && toks_[k].sym == S_alignas && toks_[k + 1].kind == Tok::LParen;)
            if (k = closer(k + 1) + 1; toks_[k].kind == Tok::Ident && toks_[k].sym == S___ftl_no_unique_address)
                std::rotate(&toks_[pos_], &toks_[k], &toks_[k] + 1);
        for (;;) {
            if (is_ident(S___ftl_no_unique_address)) no_unique = true;
            else if (is_ident(S_virtual)) is_virtual = true;
            else if (is_ident(S_explicit)) {
                is_explicit = explicit_spec();
                continue;
            } else if (is_ident(S_friend)) is_friend = true;
            else if (is(Tok::KwStatic)) is_static = true;
            else if (is(Tok::KwConstexpr)) is_constexpr = true;
            else if (is_ident(S_mutable)) is_mutable = true;
            else if (is_ident(S_consteval)) is_consteval = true;
            else if (is(Tok::KwInline)) is_inline = true;
            else if (is_ident(S_constinit)) is_constinit = true;
            else if (cxx() && is_ident(S_thread_local)
                     && (peek(1).kind == Tok::KwStatic || peek(1).kind == Tok::KwInline || peek(1).kind == Tok::KwConstexpr
                         || is_ident(S_constinit, 1))) {
                std::swap(toks_[pos_], toks_[pos_ + 1]);
                continue;
            } else break;
            next();
        }
        u32 typedef_align = 0;
        if ((is_ident(S_alignas) || is_ident(S__Alignas)) && peek(1).kind == Tok::LParen
            && toks_[closer(pos_ + 1) + 1].kind == Tok::KwTypedef) {
            pos_ += 2;
            SrcLoc aloc = peek().loc();
            i64 a = alignas_operand();
            check_alignment(a, aloc);
            typedef_align = u32(a);
            expect(Tok::RParen);
        }
        if (is(Tok::KwTypedef)) {
            next();
#if FTLC_CUDA
            decl_types_lazy_ = !in_runtime();
#else
            decl_types_lazy_ = sd->tmpl || sd->spec_of || in_inst;
#endif
            if (cxx() && is(Tok::KwEnum)) enum_owner_ = sd;
            usize k = is(Tok::KwConst) || is(Tok::KwVolatile);
            usize c = k + 2 + is_ident(S_final, k + 2);
            bool nested = cxx() && (peek(k).kind == Tok::KwStruct || peek(k).kind == Tok::KwClass || is_ident(S_union, k))
                && peek(k + 1).kind == Tok::Ident
                && (peek(c).kind == Tok::LBrace || (peek(c).kind == Tok::Colon && peek(c + 1).kind != Tok::Colon));
            if (nested) nested_outer_ = st;
            DeclSpec tds = decl_spec();
            if (nested) {
                nested_outer_ = nullptr;
                if (tds.ty->is_struct()) tds.ty->sd->outer = st;
            }
            tds.align = max(tds.align, typedef_align);
            Type* base = tds.ty;
            enum_owner_ = nullptr;
            for (;;) {
                u32 n;
                Type* t = declarator(base, &n, nullptr);
                if (cxx() && tds.align && tds.align != t->align && t->kind != TypeKind::Void && t->kind != TypeKind::Func)
                    t = aligned_type(t, tds.align);
                t = typedef_type(t);
                sd->add_nested(n, t);
                declare(n, EntryKind::Type, t, 0, {});
                if (!accept(Tok::Comma)) break;
            }
            decl_types_lazy_ = false;
            expect(Tok::Semi);
            continue;
        }
        bool is_dtor = is(Tok::Tilde);
        usize ck = 1;
        if (cxx() && peek().kind == Tok::Ident && peek().sym == ctor_name && peek(1).kind == Tok::Lt && sd->tmpl) {
            usize sv = pos_;
            next();
            skip_angles();
            ck = pos_ - sv;
            pos_ = sv;
        }
        if (cxx()
            && (is_dtor || (peek().kind == Tok::Ident && peek().sym == ctor_name && peek(ck).kind == Tok::LParen
                            && peek(past_name_qualifiers(ck + 1)).kind != Tok::Star
                            && peek(ck + 1).kind != Tok::Amp
#if FTLC_CUDA
                            && peek(ck + 1).kind != Tok::AmpAmp && !is_friend
                            && toks_[closer(pos_ + ck) + 1].kind != Tok::LParen))) {
#else
                            && peek(ck + 1).kind != Tok::AmpAmp && !is_friend))) {
#endif
            if (is_dtor) next();
            next();
            if (is(Tok::Lt) && sd->tmpl) skip_angles();
            Vec<Var*> params;
            SrcLoc at = peek().loc();
#if FTLC_CUDA
            decl_types_lazy_ = !in_runtime();
#else
            decl_types_lazy_ = (sd->tmpl || in_inst) && !in_runtime();
#endif
            Type* fty = declarator(void_type, nullptr, &params);
            decl_types_lazy_ = false;
            if (fty->kind != TypeKind::Func)
                fatal(at, "expected a parameter list for the {}", is_dtor ? "destructor" : "constructor");
            Type* p0 = fty->params.size() == 1 ? fty->params[0] : nullptr;
            if (p0 && p0->kind == TypeKind::Ref && p0->copy_in) p0 = p0->base;
            if (!is_dtor && p0 && p0->is_struct()
                && p0->sd == sd)
                fatal(at, "invalid constructor: a copy constructor takes its argument by reference ('const {}&')",
                      Types::display(st));
            bool ne = last_noexcept_, strict = last_noexcept_strict_;
            if (is_dtor && !last_noexcept_spec_) ne = strict = implicit_nx_dtor = true;
            Func* f = make_method(st, is_dtor ? S_dtor : name, fty, params, false);
            declaration_attrs(f, member_from);
            f->is_noexcept = ne;
            f->strict_noexcept = strict;
            f->is_ctor = !is_dtor;
            if (!is_dtor && is_consteval && !in_runtime()) f->constexpr_kind = 3;
            else if (!in_runtime()) f->constexpr_kind = is_constexpr ? 2 : is_dtor ? 0 : 1;
            f->is_explicit = is_explicit;
            f->is_virtual = is_virtual;
            Func* prev_dtor = is_dtor ? sd->dtor : nullptr;
            if (is_dtor) sd->dtor = f, sd->dtor_hidden = hidden;
            member_tail(f, params);
#if !FTLC_CUDA
            if (!is_dtor && !f->defaulted) sd->pod_layout = false;
#endif
#if FTLC_CUDA
            if (!is_dtor && !f->defaulted) sd->pod_layout = false;
            if (!in_runtime() && !sd->tmpl && !f->req_pos && !(added && added->part == MemberText::Body))
#else
            if (!in_runtime() && !sd->tmpl && !f->req_pos)
#endif
                for (Func* m : sd->methods)
                    if (m != f && m->is_ctor == f->is_ctor && (f->is_ctor || m == prev_dtor) && m->cls == st
                        && !m->req_pos && same_signature(m->ty, f->ty) && same_param_spelling(m->ty, f->ty))
                        fatal(at, "{} cannot be redeclared", is_dtor ? "destructor" : "constructor");
            if (prev_dtor && sd->dtor == f && std::ranges::contains(sd->methods, prev_dtor)
                && constraint_cmp(prev_dtor, f) > 0)
                sd->dtor = prev_dtor;
            continue;
        }
        auto declares_function = [&] {
            int angle = 0;
            for (usize k = 1; peek(k).kind != Tok::Semi && peek(k).kind != Tok::Eof; ++k) {
                if (peek(k).kind == Tok::LParen && angle <= 0) return true;
                angle += angle_nesting(peek(k).kind);
            }
            return false;
        };
        if (is_friend && (is(Tok::KwClass) || is(Tok::KwStruct)) && !declares_function()) {
            usize from = pos_;
            while (!accept(Tok::Semi)) next();
            add_friend_class(st, from, pos_ - 1);
            continue;
        }
        if (is_friend && is(Tok::Ident) && peek(1).kind == Tok::ColonColon
            && ((peek(2).kind == Tok::Ident && peek(2).sym == peek().sym) || peek(2).kind == Tok::Tilde
                || (is_ident(S_operator, 2) && is_type_start(3)))) {
            const Entry* fe = lookup(peek().sym);
            if (fe && fe->kind == EntryKind::Type && static_cast<Type*>(fe->p)->is_class())
                add_friend(sd, static_cast<Type*>(fe->p)->sd->name);
            else sd->friends_unknown = true;
            while (!is(Tok::Semi) && !is(Tok::Eof)) {
                if (is(Tok::LParen)) skip_parens();
                else next();
            }
            expect(Tok::Semi);
            continue;
        }
        if (is_friend) {
            usize k = 0;
            while (peek(k).kind != Tok::Semi && peek(k).kind != Tok::LParen && peek(k).kind != Tok::LBrace
                   && peek(k).kind != Tok::Eof)
                ++k;
            if (peek(k).kind == Tok::LParen && k >= 3 && peek(k - 1).kind == Tok::Gt) {
                u32 fname = 0;
                for (usize j = 0; j + 1 < k && !fname; ++j) {
                    usize lt = peek(j + 1).kind == Tok::Lt ? j + 1 : 0;
                    if (is_ident(S_operator, j) && peek(j + 2).kind == Tok::Lt) lt = j + 2;
                    if (!lt || angle_end(pos_ + lt) != pos_ + k) continue;
                    if (lt == j + 2) {
                        fname = interner().intern(String("operator") + token_name(peek(j + 1).kind));
                    } else if (peek(j).kind == Tok::Ident) {
                        const Entry* te = lookup(peek(j).sym);
                        const Entry* ne = nullptr;
                        if (j >= 2 && peek(j - 1).kind == Tok::ColonColon && peek(j - 2).kind == Tok::Ident)
                            if (ne = lookup(peek(j - 2).sym); ne && ne->kind == EntryKind::Namespace)
                                te = lookup_in(u32(ne->value), peek(j).sym);
                        if (te && te->kind == EntryKind::Template && !static_cast<TemplateDef*>(te->p)->is_class)
                            fname = peek(j).sym;
                        if (!fname && ne && ne->kind == EntryKind::Type && static_cast<Type*>(ne->p)->is_struct())
                            for (TemplateDef* m : static_cast<Type*>(ne->p)->sd->member_templates)
                                if (m->name == peek(j).sym && !m->is_class) fname = m->name;
                    }
                }
                if (fname) {
                    add_friend(sd, fname);
                    while (!is(Tok::Semi) && !is(Tok::Eof)) {
                        if (is(Tok::LParen)) skip_parens();
                        else next();
                    }
                    expect(Tok::Semi);
                    continue;
                }
            }
            if (peek(k).kind == Tok::Semi) {
                const Entry* fe = k == 1 && is(Tok::Ident) ? lookup(peek().sym) : nullptr;
                Type* ft = fe && fe->kind == EntryKind::Type ? static_cast<Type*>(fe->p) : nullptr;
                bool qualified = k > 1;
                for (usize j = 0; j < k; ++j)
                    qualified &= peek(j).kind == Tok::ColonColon || (peek(j).kind == Tok::Ident && peek(j + 1).kind != Tok::Ident);
                if (ft && ft->is_class()) {
                    add_friend(sd, ft->sd->name);
                    if (ft->sd->tmpl) add_friend(sd, ft->sd->tmpl->name);
                } else if (qualified && peek(k - 1).kind == Tok::Ident) {
                    add_friend_class(st, pos_, pos_ + k);
                } else {
                    sd->friends_unknown = true;
                }
                pos_ += k + 1;
                continue;
            }
        }
        if (is_ident(S_operator) && (is_type_start(1) || peek(1).kind == Tok::KwBool || decltype_auto_at(1))) {
            next();
            DeclSpec cds;
            Type* to = conversion_type_id(&cds);
            u32 n = conversion_name(to, cds);
            Vec<Var*> params;
            explicit_this_ = nullptr;
            Type* fty = declarator(to, nullptr, &params);
            deduced_return(cds, fty);
            bool xobj = explicit_this_ && !params.empty() && params[0] == explicit_this_;
            explicit_this_ = nullptr;
            Func* f = make_method(st, n, fty, params, xobj);
            declaration_attrs(f, member_from);
            f->strict_noexcept = last_noexcept_strict_ && !in_runtime();
            if (!in_runtime()) f->constexpr_kind = is_consteval ? 3 : is_constexpr ? 2 : 1;
            f->xobj = xobj;
            f->is_explicit = is_explicit;
            if (xobj) {
                Type* pt = params[0]->ty;
                bool by_value = pt->kind != TypeKind::Ref || pt->copy_in;
                f->const_method = by_value || (!pt->rref && ((ref_cv(pt) | pt->base->cv) & Type::cv_const));
            }
            f->is_virtual = is_virtual;
            member_tail(f, params);
            continue;
        }
        DeclSpec ds;
#if FTLC_CUDA
        decl_types_lazy_ = !in_runtime();
#else
        decl_types_lazy_ = (sd->tmpl || in_inst) && !in_runtime();
#endif
        if (pre_ty) ds.ty = pre_ty, pre_ty = nullptr;
        else {
            Tok kw = cxx() && !is_friend && pos_ != member_from ? peek().kind : Tok::Eof;
            usize tls = 0;
            if (kw == Tok::Ident && peek().sym == S_thread_local) [[unlikely]]
                tls = 1, kw = peek(1).kind;
            if (kw == Tok::KwStruct || kw == Tok::KwClass || kw == Tok::KwEnum) [[unlikely]] {
                usize k = tls + 1;
                if (kw != Tok::KwEnum && peek(k).kind == Tok::Ident
                    && (peek(k + 1).kind == Tok::LBrace
                        || (peek(k + 1).kind == Tok::Colon && peek(k + 2).kind != Tok::ColonColon)))
                    nested_outer_ = st;
                if (kw == Tok::KwEnum) {
                    while (peek(k).kind != Tok::LBrace && peek(k).kind != Tok::Semi && peek(k).kind != Tok::Assign
                           && peek(k).kind != Tok::LParen && peek(k).kind != Tok::Eof)
                        ++k;
                    if (peek(k).kind == Tok::LBrace) enum_owner_ = sd;
                }
                ds = decl_spec();
                nested_outer_ = nullptr, enum_owner_ = nullptr;
            } else
                ds = decl_spec();
        }
        if (ds.is_constinit && !ds.const_kw) ds.is_constexpr = false;
        is_friend |= ds.is_friend;
        if (is(Tok::Semi) && ds.ty && ds.ty->is_struct() && interner().name(ds.ty->sd->name) == "__anon_struct") {
            next();
            end_bits();
            if (sd->is_union) off = 0;
            off = layout_round(off, al(ds.ty));
            for (const Field& f : ds.ty->sd->fields) {
                Field g = f;
                g.offset += off;
                if (!g.anon_of) g.anon_of = ds.ty->sd;
                g.top_anon = ds.ty;
                Type* vt = g.ty->elem();
                if (ds.ty->sd->is_union && vt->is_struct()) g.variant = true;
                g.in_union |= ds.ty->sd->is_union;
                if (cxx() && laid_out_early(sd, g.ty))
                    laid_out_with_[g.ty->elem()->sd].push_back(st);
                sd->fields.push_back(g);
                sd->const_fields |= g.is_const;
#if FTLC_CUDA
                sd->has_volatile |= g.is_volatile;
#endif
                mark_member_name(g.name);
            }
            off = layout_add(off, ds.ty->size);
            if (sd->is_union) union_size = max(union_size, off);
            align = max(align, al(ds.ty));
            continue;
        }
        if (accept(Tok::Semi)) continue;
        if (cxx() && in_runtime() && is_arg_pack(ds.ty) && is(Tok::Ellipsis) && peek(1).kind == Tok::Ident
            && peek(2).kind == Tok::Semi) {
            next();
            String base(interner().name(peek().sym));
            next();
            next();
            end_bits();
            const auto& els = ds.ty->params;
            sd->field_pack = interner().intern(base);
            sd->field_pack_n = u32(els.size());
            Vec<u32> offs(els.size());
            u32 empty_end = 0;
            for (usize i = els.size(); i-- > 0;) {
                Type* ft = els[i];
                complete_lazy(ft);
                if (laid_out_early(sd, ft)) laid_out_with_[ft->elem()->sd].push_back(st);
                if (!sd->is_union && ft->is_struct() && empty_class(ft) && !ft->sd->is_final) {
                    auto taken = [&](u32 o) {
                        for (usize j = i + 1; j < els.size(); ++j)
                            if (empty_subobject_at(els[j], offs[j], ft, o)) return true;
                        return false;
                    };
                    u32 at = 0;
                    if (taken(at))
                        for (at = off; taken(at); ++at) {
                        }
                    offs[i] = at;
                    empty_end = max(empty_end, at + 1);
                    sd->pod_layout = false;
                    continue;
                }
                if (sd->is_union) off = 0;
                off = layout_round(off, al(ft));
                for (usize j = i + 1; !sd->is_union && j < els.size(); ++j)
                    if (empty_class(els[j]) && empty_subobject_at(ft, off, els[j], offs[j]))
                        off = layout_round(off + 1, al(ft)), j = i;
                offs[i] = off;
                off = layout_add(off, ft->size);
                if (sd->is_union) union_size = max(union_size, off);
                align = max(align, al(ft));
            }
            for (usize i = 0; i < els.size(); ++i) {
                Expr* zero = sd->is_union ? nullptr
                    : els[i]->is_scalar() ? scalar_zero(els[i], peek().loc())
                    : els[i]->is_struct() && !needs_construction(els[i]) ? mk(ExprKind::InitList, els[i], peek().loc())
                                                                         : nullptr;
                sd->fields.push_back({interner().intern(base + std::to_string(i)), els[i], offs[i], zero});
                mark_member_name(sd->fields.back().name);
                if (!pod_layout_type(els[i])) sd->pod_layout = false;
                if (sd->is_union) sd->fields.back().variant = els[i]->is_struct();
                if (cxx() && els[i]->kind != TypeKind::Ref && (els[i]->elem()->cv & Type::cv_const))
                    sd->const_fields = sd->fields.back().is_const = true;
            }
            off = max(off, empty_end);
            continue;
        }
        trailing_ret_ = false;
        bool method = false;
        do {
            u32 fname;
            Vec<Var*> params;
            SrcLoc dloc = peek().loc();
            usize decl_from = pos_;
            explicit_this_ = nullptr;
            int sv_decl_ns = decl_ns_;
            if (is_friend) decl_ns_ = -1;
            nx_defer_ok_ = nx_deferrable && !is_virtual;
            Type* sv_qual = qual_class_;
            Type* ft = declarator(ds, &fname, &params);
            if (is_friend) qual_class_ = sv_qual;
            if (ft == ds.ty && ft->kind == TypeKind::Func) ft = arena().make<Type>(*ft);
            nx_defer_ok_ = false;
            usize nx_at = nx_defer_at_ ? settle_member_nx(ft, params) : 0;
            usize decl_end = pos_;
            decl_types_lazy_ = false;
            u8 dcv = decl_cv_;
            bool fvol = dcv & Var::obj_vol;
            int friend_ns = !is_friend ? -1 : decl_ns_ < 0 && toks_[decl_from - 1].kind == Tok::ColonColon
                    && toks_[decl_from - 2].kind != Tok::Ident ? 0 : decl_ns_;
            if (is_friend) decl_ns_ = sv_decl_ns;
            bool xobj = explicit_this_ && !params.empty() && params[0] == explicit_this_;
            explicit_this_ = nullptr;
            complete_lazy(ft);
            if (ft->kind == TypeKind::Func) {
                if (is_friend && is(Tok::LBrace)) deduced_return(ds, ft);
                usize deferred_rp = 0;
                if (is_friend && last_requires_ && !in_pattern_) {
                    usize rp = last_requires_;
                    last_requires_ = 0;
                    bool complete = !binds_incomplete(sd, true);
                    if (!complete) deferred_rp = rp;
                    if (complete && !trailing_constraint_holds(rp, params, packs_of(ft))) {
                        if (interner().name(fname).starts_with("operator")) unsat_ops_.push_back({sd, plain_name(fname)});
                        if (is(Tok::LBrace)) skip_braces();
                        else if (is(Tok::Assign)) pos_ += 2, expect(Tok::Semi);
                        else expect(Tok::Semi);
                        method = true;
                        break;
                    }
                }
                if (is_friend && is(Tok::Assign)
                    && peek(1).kind == Tok::KwDefault) {
                    defaulted_cmp(ft, nullptr, sd, interner().name(fname));
                    add_friend(sd, fname);
                    pos_ += 2;
                    expect(Tok::Semi);
                    method = true;
                    break;
                }
                if (is_friend && is(Tok::Assign) && is_ident(S_delete, 1)) {
                    pos_ += 2;
                    u32 reason = delete_reason();
                    if (!in_runtime()) {
                        Func* d = arena().make<Func>();
                        d->name = fname;
                        d->ns = friend_ns >= 0 ? u32(friend_ns) : cur_ns_;
                        d->ty = ft;
                        if (reason) delete_reasons_[d] = reason, d->loc = dloc;
                        deleted_fns_[fname].push_back(d);
                    }
                    expect(Tok::Semi);
                    method = true;
                    break;
                }
                if (is_friend) {
                    bool qualified = false;
                    for (usize k = decl_from; k < decl_end && toks_[k].kind != Tok::LParen && !qualified; ++k)
                        qualified = toks_[k].kind == Tok::ColonColon;
                    if (!qualified && (ft->fn_const || last_vol_qual_ || ft->mref) && !in_runtime())
                        fatal(dloc, "non-member function '{}' cannot have {}", String(interner().name(fname)),
                              ft->mref ? "ref-qualifier" : "cv-qualifier");
                    add_sret_param(ft, params);
                    bool sv = force_global_;
                    u32 sv_ns = cur_ns_;
                    force_global_ = true;
                    if (friend_ns >= 0) cur_ns_ = u32(friend_ns);
                    usize known = prog_.funcs.size();
                    Func* f = declare_func(fname, ft, dloc, params);
                    if (last_contracts_) [[unlikely]] declare_contracts(f, last_contracts_, params, redeclares(f, dloc));
                    if (deferred_rp && f) f->req_pos = u32(deferred_rp), deferred_constraints_[f] = {deferred_rp, params, 0, st};
                    declaration_attrs(f, member_from);
#if FTLC_CUDA
                    if (!in_runtime()) {
                        const u8 kind = is_consteval || ds.is_consteval ? 3 : is_constexpr || ds.is_constexpr ? 2 : 1;
                        f->constexpr_kind = max(f->constexpr_kind, kind);
                    }
#endif
                    if (is_inline || ds.is_inline) f->declared_inline = f->inline_friend = true;
                    add_friend(sd, fname);
                    if (prog_.funcs.size() > known) f->hidden_in = st;
#if FTLC_CUDA
                    else if (f && f->hidden_in && f->hidden_in != st)
                        f->hidden_in = f->hidden_in == dropped_class_ ? st : nullptr;
#else
                    else if (f && f->hidden_in && f->hidden_in != st) f->hidden_in = nullptr;
#endif
                    if (nx_at && prog_.funcs.size() > known) defer_nx(f, st, nx_at, params);
                    cur_ns_ = sv_ns;
                    force_global_ = sv;
                    if (is(Tok::LBrace)) {
                        friends.push_back({f, params, pos_});
                        if (sd->tmpl && !f->body) {
                            f->lazy = arena().make<LazyBody>(pos_, params);
                            f->set_friend_of(st);
                        }
                        skip_braces();
                    } else {
                        expect(Tok::Semi);
                    }
                    method = true;
                    break;
                }
                if (fname == ctor_name && cxx() && !in_runtime())
                    fatal(dloc, "return type specification for constructor invalid");
                deduced_return(ds, ft);
                bool alloc_op = alloc_ops_ && (interner().name(fname).starts_with("operator new")
                                               || interner().name(fname).starts_with("operator delete"));
                Func* f = make_method(st, fname, ft, params, is_static || ds.is_static || xobj || alloc_op);
                f->strict_noexcept = last_noexcept_strict_ && !in_runtime();
                if (nx_at) defer_nx(f, st, nx_at, params);
                declaration_attrs(f, member_from);
#if FTLC_CUDA
                if (Cuda::on() && !in_runtime()) [[unlikely]] f->cuda_side = side_said(member_from);
#endif
                if (ds.is_inline) f->declared_inline = true;
                if (!in_runtime())
                    f->constexpr_kind = max<u8>(
                        f->constexpr_kind, is_consteval || ds.is_consteval ? 3 : is_constexpr || ds.is_constexpr ? 2 : 1
                    );
                f->xobj = xobj;
                f->is_virtual = is_virtual || ds.is_virtual;
                if (xobj && f->is_virtual) fatal(peek().loc(), "an explicit object member function cannot be virtual");
                member_tail(f, params, true);
#if FTLC_CUDA
                if (!in_runtime() && !class_inst_depth_ && !in_template_code()
                    && !(added && added->part == MemberText::Body))
#else
                if (!in_runtime() && !class_inst_depth_ && !in_template_code())
#endif
                    for (Func* m : methods_named(sd, fname))
                        if (m != f && m->cls == st && !m->req_pos && !f->req_pos && m->xobj == xobj
                            && m->is_static == f->is_static && m->const_method == f->const_method
                            && m->vol_method == f->vol_method && m->ref_qual == f->ref_qual && same_signature(m->ty, f->ty))
                            fatal(dloc, "class member '{}' cannot be redeclared", String(interner().name(fname)));
                if (!f->in_class && is(Tok::Comma)) continue;
                method = true;
                break;
            }
            if (is_static || ds.is_static) {
                Var* g = arena().make<Var>();
                String full = String(interner().name(sd->name)) + "::" + String(interner().name(fname));
                g->name = interner().intern(full);
                g->global = true;
                g->tls = ds.is_tls;
                if (is_constinit || ds.is_constinit) constinit_vars_.insert(g);
                g->align = u16(ds.align);
                g->is_const = decl_const(ft, ds) || is_constexpr;
                if (cxx() && !in_runtime() && ft->kind != TypeKind::Ref)
                    g->cv = dcv | (ds.is_constexpr || is_constexpr ? Var::obj_const : 0);
                g->loc = dloc;
                g->undefined = cxx() && !in_runtime() && !is_inline && !ds.is_inline && !is_constexpr && !ds.is_constexpr
                    && !is(Tok::Assign) && !is(Tok::LBrace) && !at_load();
                struct InitRedirect {
                    Func*& slot;
                    Func* saved;
                    ~InitRedirect() { slot = saved; }
                } redirect{global_init_, global_init_};
                if (g->tls && cxx() && !in_runtime() && !fn_) {
                    Func* ti = tls_lazy_func(dloc);
                    g->tls_dyn = true;
                    redirect.saved = global_init_;
                    global_init_ = ti;
                }
                Expr* init = nullptr;
                Func* sv_fn = fn_;
                bool named = false;
                bool lazy_inst = implicit_instance(sd);
                auto name_static = [&] {
                    if (!exchange(named, true)) sd->statics.push_back({fname, g}), mark_member_name(fname);
                };
                auto add_static = [&] {
#if FTLC_CUDA
                    if (g->has_init && (is_constexpr || ds.is_constexpr || (ds.is_const && g->const_init)))
                        g->ro_image = const_object(Types::qual(ft, Type::cv_const), ds);
#endif
                    prog_.globals.push_back(g);
                    name_static();
                    note_section(g, member_from, decl_end);
                    if (init || is_inline || ds.is_inline)
                        static_dtor_only(g, static_objs_.size(), dloc, lazy_inst, false);
                };
                if ((is(Tok::Assign) || is(Tok::LBrace)) && cxx() && !in_runtime() && ft->is_struct() && ft->sd
                    && !ft->sd->complete && !ft->sd->lazy && ft->sd != sd) [[unlikely]]
                    diag_kind(DiagKind::IncompleteType, {{DiagEntity::Type, ft}}),
                        fatal(dloc, "variable has incomplete type '{}'", Types::display(ft));
                bool dyn = cxx() && !fn_ && !in_runtime() && (is(Tok::Assign) || is(Tok::LBrace));
                struct TempFlush {
                    Parser* p;
                    usize mark;
                    bool on;
                    SrcLoc loc;
                    void (Parser::*flush)(usize, SrcLoc) = &Parser::global_temps;
                    ~TempFlush() {
                        if (on) (p->*flush)(mark, loc);
                    }
                } temp_flush{this, temps_.size(), dyn, dloc};
                Type* sv_cls = cur_class_;
                Var* sv_this = this_var_;
                auto restore_scope = [&] {
                    fn_ = sv_fn;
                    cur_class_ = sv_cls;
                    this_var_ = sv_this;
                };
                auto skip_deferred_init = [&] {
                    pos_ = initializer_end(pos_);
                    restore_scope();
                    g->ty = ft;
                    g->data().assign(ft->size, 0);
                    add_static();
                };
                if (dyn) {
                    fn_ = global_init_func();
                    cur_class_ = st;
                    this_var_ = nullptr;
                }
                if (at_load()) {
                    restore_scope();
                    if (load_variable(fname, ft, ds.is_auto, g->is_const, dloc, g)) add_static();
                    continue;
                }
                StructDef* owner = dyn && lazy_inst && is(Tok::Assign) && ft->is_scalar() && !ds.is_auto
                        && !is_constexpr && !ds.is_constexpr ? defining_argument(sd) : nullptr;
                if (owner && softly([&] {
                        next();
                        initializer();
                        return true;
                    }))
                    owner = nullptr;
                if (owner) {
                    next();
                    deferred_static_inits_.push_back({g, st, pos_, owner, dloc});
                    skip_deferred_init();
                    continue;
                }
                if (sd->tmpl && dyn && is(Tok::Assign) && ft->is_scalar() && !ds.is_auto && [&] {
                        for (usize j = pos_ + 1, d = 0; toks_[j].kind != Tok::Eof; ++j) {
                            Tok tk = toks_[j].kind;
                            if (d == 0 && (tk == Tok::Semi || tk == Tok::Comma)) break;
                            if (tk == Tok::LParen || tk == Tok::LBrace || tk == Tok::LBrack) ++d;
                            if ((tk == Tok::RParen || tk == Tok::RBrace || tk == Tok::RBrack) && d-- == 0) break;
                            if ((tk == Tok::KwSizeof || (tk == Tok::Ident && toks_[j].sym == S_alignof))
                                && toks_[j + 1].kind == Tok::LParen && toks_[j + 2].kind == Tok::Ident
                                && toks_[j + 2].sym == ctor_name)
                                return true;
                        }
                        return false;
                    }()) {
                    next();
                    self_inits.push_back({g, pos_, g->is_const});
                    skip_deferred_init();
                    continue;
                }
                if (!ds.is_auto && !is_ctad_placeholder(ft) && ft->size && (!ft->is_struct() || ft->sd->complete)) {
                    g->ty = ft;
                    g->data().assign(ft->size, 0);
                    name_static();
                }
                bool init_last = accept(Tok::Assign), init_parens = init_last && paren_init(ds.decltype_auto);
#if FTLC_CUDA
                const usize init_from = pos_;
                if (init_last && dyn && lazy_inst && ft->is_scalar() && !ds.is_auto && g->is_const) {
                    const usize from = pos_;
                    usize end = 0;
                    auto value = [&] {
                        i64 v;
                        sfinae_ = false, init = initializer(), end = pos_;
                        if (init->kind != ExprKind::InitList && ft->is_integer()) const_eval(init, &v);
                        return true;
                    };
                    if (!softly(value, true)) {
                        deferred_static_inits_.push_back({g, st, from, nullptr, dloc});
                        skip_deferred_init();
                        continue;
                    }
                    pos_ = end;
                } else if (init_last) init = initializer();
#else
                if (init_last) init = initializer();
#endif
                else if (is(Tok::LBrace)) init = initializer(), enum_direct_list(ft, init);
                auto reads_self = [&](auto& self, Expr* e, bool deref) -> bool {
                    if (!e || (e->kind == ExprKind::AddrOf && !deref)) return false;
                    if (e->kind == ExprKind::Var) return e->var == g;
                    bool through = e->kind == ExprKind::Deref || (deref && e->kind != ExprKind::AddrOf);
                    i64 c;
                    if (e->kind == ExprKind::Cond && const_eval(e->a, &c)) return self(self, c ? e->b : e->c, deref);
                    return self(self, e->a, through) || self(self, e->b, deref) || self(self, e->third(), deref)
                        || any_of(e->args(), [&](Expr* x) { return self(self, x, false); });
                };
                restore_scope();
                bool constant = is_constexpr || ds.is_constexpr || (g->is_const && !is_inline && !ds.is_inline);
                if (init && constant && named && reads_self(reads_self, init, false))
                    fatal(dloc, "the value of '{}' is used in its own initializer", String(interner().name(g->name)));
                if (init) placeholder_declarator(ft, dloc);
                if ((ds.is_auto || ft->kind == TypeKind::Dep) && init) {
                    Vec<Expr*> none;
                    bool np = false;
                    u8 dcv = 0;
                    declared_type(ds, ft, dcv, init, none, np, ds.auto_first, fname, dloc, init_last, init_parens);
                }
                ft = complete_array(ft, init);
                g->ty = ft;
                g->data().assign(ft->size, 0);
                i64 dv;
                if (init && ft->kind == TypeKind::Ref) {
                    fn_ = dyn ? global_init_func() : fn_;
                    if (Expr* c = static_ref_init(g, init, dloc)) {
                        if (!dyn) fatal(dloc, "static reference member needs dynamic initialization");
                        global_init_->body->list().push_back(expr_stmt(c, dloc));
                    }
                    fn_ = sv_fn;
                    add_static();
                    continue;
                }
                if (init && dyn && is_ctor_class_array(ft, init)) {
                    fn_ = global_init_func();
                    Expr* c = class_array_init(var_ref(g, dloc), init, dloc);
                    fn_ = sv_fn;
                    Type* et = ft->elem();
                    if ((is_constexpr || ds.is_constexpr)
                        && const_eval_into(g, c, g->data())) {
                        g->has_init = true;
                        g->const_agg = true;
#if FTLC_CUDA
                    } else if (constinit_dynamic(g, c, dloc); !constant_initialization(g, c)) {
                        push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy_inst, false);
#else
                    } else {
                        push_static_init(g, register_static_dtor(g, constinit_dynamic(g, c, dloc), dloc), dloc, lazy_inst, false);
#endif
                    }
                    add_static();
                    continue;
                }
                if (init && dyn && ft->kind == TypeKind::Array && init->kind == ExprKind::InitList
                    && ft->base->needs_zero_init()) {
                    fn_ = global_init_func();
                    Expr* c = int_lit(0, int_type, dloc);
                    for (usize k = 0; k < init->args().size(); ++k)
                        c = comma(c, assign(index(var_ref(g, dloc), int_lit(i64(k), long_type), dloc), init->args()[k]));
                    push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy_inst, false);
                    fn_ = sv_fn;
                    add_static();
                    continue;
                }
                if (init && dyn
                    && (ft->is_owning()
                        || (ft->is_struct()
                            && (needs_construction(ft) || !constant_init(init) || ft->needs_zero_init()
                                || (init->kind == ExprKind::InitList && !ft->sd->bases.empty()))))) {
                    fn_ = global_init_func();
                    Expr* c = ft->is_class() ? init_object(g, init, dloc) : assign(var_ref(g, dloc), init);
                    fn_ = sv_fn;
                    if (!c) fatal(dloc, "cannot initialize the static member '{}'", String(interner().name(g->name)));
                    if ((is_constexpr || ds.is_constexpr) && ft->is_class() && const_copy_into(g, init, c)) {
                        g->has_init = true;
                        g->const_agg = true;
                        add_static();
                        continue;
                    }
                    if (constinit_dynamic(g, c, dloc); !constant_initialization(g, c))
                        push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy_inst, false);
                    add_static();
                    continue;
                }
                if (init && dyn && ft->is_scalar() && init->kind != ExprKind::InitList) {
                    init = cast(rvalue(init), ft);
                    bool lit = !constant_init(init) && ft->is_integer() && const_eval(init, &dv);
                    if (lit) init = int_lit(wrap_int(dv, ft), ft, init->loc);
                    f64 fv;
                    if (!lit && (is_constexpr || ds.is_constexpr) && ft->is_float() && !is_sf(ft)
                        && !constant_init(init) && const_eval_float(init, &fv)) {
                        init = mk(ExprKind::Float, ft, init->loc);
                        init->fval = fv;
                    }
                    if (!lit && !constant_init(init)) {
                        if ((ft->is_integer() || (ft->is_float() && !is_sf(ft))) && (is_constexpr || ds.is_constexpr))
                            constexpr_dyn_.push_back({init, g, dloc, fname, lazy_inst});
                        if (ft->is_ptr() && !ft->mem_of && (is_constexpr || ds.is_constexpr)
                            && const_eval_into(g, assign(var_ref(g, dloc), init), g->data())) {
                            g->has_init = g->const_agg = true;
                            add_static();
                            continue;
                        }
                        Expr* a = constinit_dynamic(g, assign(var_ref(g, dloc), init), dloc);
                        push_static_init(g, a, dloc, lazy_inst, false);
                        add_static();
                        continue;
                    }
                }
                Expr* dflt = !init ? default_class_array_init(ft, dloc) : nullptr;
                if (!init && (is_inline || ds.is_inline) && cxx() && !fn_ && !in_runtime()
                    && ((ft->is_class() && needs_construction(ft)) || dflt)) {
                    fn_ = global_init_func();
                    Vec<Expr*> none;
                    Expr* c = dflt ? class_array_init(var_ref(g, dloc), dflt, dloc, true) : construct(ft, var_ref(g, dloc), none, dloc);
                    fn_ = sv_fn;
                    if (!c) fatal(dloc, "cannot initialize the static member '{}'", String(interner().name(g->name)));
                    if (constinit_dynamic(g, c, dloc); !constant_initialization(g, c))
                        push_static_init(g, register_static_dtor(g, c, dloc), dloc, lazy_inst, false);
                    add_static();
                    continue;
                }
#if FTLC_CUDA
                Expr* checked = init && dyn && !is_constexpr && !ds.is_constexpr
                        && (!constant_init(init) || ft->elem()->is_owning())
#else
                Expr* checked = init && dyn && !is_constexpr && !ds.is_constexpr && !constant_init(init)
#endif
                        && (ft->kind == TypeKind::Array
                            || (ft->is_scalar() && init->kind == ExprKind::InitList && !g->is_const))
                    ? check_init(ft, init)
                    : nullptr;
#if !FTLC_CUDA
                if (checked && !constant_init(checked)) {
#endif
#if FTLC_CUDA
                if (checked && (!constant_init(checked) || ft->elem()->is_owning())) {
#endif
                    Expr* c = checked;
                    Vec<u8> img;
                    if (Type* et = ft->elem(); et->is_arith() && !is_sf(et) && !is_i128(et) && [&] {
                                   Override no_ptr_int(ce_no_ptr_int_, true);
                                   return const_eval_data(c, ft, img);
                               }()) {
                        g->data() = std::move(img);
                        g->has_init = true;
                    } else {
                        fn_ = global_init_func();
                        Expr* code = elementwise_init(var_ref(g, dloc), c, dloc);
                        fn_ = sv_fn;
                        if (!code) fatal(dloc, "cannot initialize the static member '{}'", String(interner().name(g->name)));
                        push_static_init(g, code, dloc, lazy_inst, false);
                    }
                    add_static();
                    continue;
                }
                if (init) {
                    Expr* c = checked ? checked : check_init(ft, init);
#if FTLC_CUDA
                    const bool computed_array = ft->kind == TypeKind::Array && !constant_init(c);
                    const bool wide = cxx() && computed_array && is_i128(ft->elem()) && c->kind == ExprKind::InitList;
                    fn_ = dyn ? global_init_func() : fn_;
                    Expr* seq = wide || (dyn && computed_array && ft->elem()->is_class())
                        ? elementwise_init(var_ref(g, dloc), c, dloc)
                        : nullptr;
                    fn_ = sv_fn;
                    if (!seq || !const_eval_into(g, seq, g->data())) {
                        if (!(dyn && lazy_inst && init_last && !init_parens && g->is_const && ft->kind == TypeKind::Array)) write_const(g, ft, c, 0);
                        else if (!softly([&] { return write_const(g, ft, c, 0), true; }, true)) {
                            deferred_static_inits_.push_back({g, st, init_from, nullptr, dloc});
                            pos_ = init_from, init = nullptr;
                            skip_deferred_init();
                            continue;
                        }
                    } else if (!wide) g->const_agg = true;
#else
                    bool wide = cxx() && ft->kind == TypeKind::Array && is_i128(ft->elem()) && c->kind == ExprKind::InitList && !constant_init(c);
                    Expr* seq = wide ? elementwise_init(var_ref(g, dloc), c, dloc) : nullptr;
                    if (!seq || !const_eval_into(g, seq, g->data())) write_const(g, ft, c, 0);
#endif
                    g->has_init = true;
                    i64 cv;
                    if ((ds.is_const || is_constexpr) && ft->is_integer()
                        && (c->kind == ExprKind::Int || const_eval(c, &cv))) {
                        g->const_init = true;
                        g->const_value = c->kind == ExprKind::Int ? c->ival : wrap_int(cv, ft);
                    }
                }
                add_static();
                continue;
            }
            auto bad_width = [&](SrcLoc wloc, const char* what) {
                StringView n = interner().name(fname);
                fatal_printf(wloc, what, int(n.size()), n.data());
            };
            if (is(Tok::Colon) && ft->bitw > 64 && is_i128(ft)) {
                usize at = pos_;
                next();
                SrcLoc wloc = peek().loc();
                i64 wv = const_int(conditional());
                if (wv < 0) bad_width(wloc, "negative width in bit-field '%.*s'");
                if (wv == 0 && fname) bad_width(wloc, "zero width for bit-field '%.*s'");
                if (wv > ft->bitw) bad_width(wloc, "width of '%.*s' exceeds its type");
                if (wv == 0) continue;
                ft = bitint_field_type(ft, u32(wv));
                if (wv <= 64) {
                    pos_ = at;
                } else if (!fname) {
                    end_bits();
                    if (sd->is_union) off = 0;
                    off = layout_add(layout_round(off, al(ft)), ft->size);
                    if (sd->is_union) union_size = max(union_size, ft->size);
                    align = max(align, al(ft));
                    continue;
                }
            }
            if (is(Tok::Colon) && is_i128(ft) && !ft->bitw)
                fatal(peek().loc(), "FTLC does not support __int128 bit-fields");
            if (is(Tok::Colon) && ft->is_integer()) {
                if (fname && decl_from >= user_start_ && !in_runtime()) dup_member(fname, dloc);
                next();
                SrcLoc wloc = peek().loc();
                i64 wv;
                Func* sv_fn = fn_;
                if (!fn_ && cxx()) fn_ = global_init_func();
                {
                    DropTemps drop(fn_);
                    wv = const_int(conditional());
                }
                fn_ = sv_fn;
                if (wv < 0) bad_width(wloc, "negative width in bit-field '%.*s'");
                if (wv == 0 && fname) bad_width(wloc, "zero width for bit-field '%.*s'");
                if (wv > (ft->kind == TypeKind::Bool ? 1 : ft->size * 8) && !cxx())
                    bad_width(wloc, "width of '%.*s' exceeds its type");
                if (wv > i64{0xFFFFFFFF}) bad_width(wloc, "width of '%.*s' is too large");
                u32 w = u32(wv);
                if (is_ident(S___ftl_packed_field))
                    next(), declarator_packed_ = true;
                bool fpacked = packed || declarator_packed_;
                Expr* bdflt = nullptr;
                u32 bpos = 0;
                if (cxx() && (accept(Tok::Assign) || is(Tok::LBrace))) {
                    usize k0 = pos_, k1 = initializer_end(pos_);
                    for (usize j = k0; j < k1 && !bpos; ++j)
                        if (toks_[j].kind == Tok::Ident && (j == k0 || (toks_[j - 1].kind != Tok::ColonColon
                                                         && toks_[j - 1].kind != Tok::Dot && toks_[j - 1].kind != Tok::Arrow)))
                            bpos = u32(k0);
                    if (bpos) {
                        pos_ = k1;
                    } else {
                        Expr* d = initializer();
                        if (d->kind == ExprKind::InitList)
                            d = d->args().empty() ? int_lit(0, int_type, d->loc) : d->args()[0];
                        bdflt = cast(rvalue(d), ft);
                    }
                }
                if (alignas_tok_ >= ds.from && alignas_tok_ < pos_ && !in_runtime())
                    fatal(toks_[alignas_tok_].loc(), "'alignas' cannot be applied to a bit-field");
                u32 unit = ft->size * 8;
                if (!fname && cxx()) sd->unnamed_bits.push_back({u32(sd->fields.size()), w});
                if (!in_bits) bit_pos = u64{off} * 8;
                in_bits = true;
                if (sd->is_union) bit_pos = 0;
                if (w && ds.align > 1) {
                    u64 a8 = u64{ds.align} * 8;
                    bit_pos = (bit_pos + a8 - 1) / a8 * a8;
                    align = max(align, ds.align);
                }
                if (w == 0) {
                    ++bit_group;
                    bit_pos = (bit_pos + unit - 1) / unit * unit;
                    if constexpr (target_bitfields_aapcs) align = max(align, ft->align);
                } else if (Type* ut = fpacked ? packed_bit_unit(ft, bit_pos, w) : nullptr) {
                    u64 end = (bit_pos + w + 7) / 8, at = end >= ut->size ? end - ut->size : 0;
                    Field fl{fname, ut, layout_add(0, at), bdflt};
                    fl.bit_width = u8(w);
                    fl.bit_offset = u8(bit_pos - at * 8);
                    if (fname) push_bit_field(sd, fl, ds.is_const, fvol, is_mutable || ds.is_mutable);
                    bit_pos += w;
                    if (fname) align = max(align, packed ? al(ft) : 1u);
                    if (sd->is_union) union_size = max(union_size, layout_add(0, end));
                } else if (w > unit) {
                    u32 ta = w >= 128 ? 16 : w >= 64 ? 8 : w >= 32 ? 4 : w >= 16 ? 2 : 1;
                    bit_pos = (bit_pos + ta * 8 - 1) / (ta * 8) * (ta * 8);
                    Field fl{fname, ft, layout_add(0, bit_pos / 8), bdflt};
                    fl.bit_width = u8(unit);
                    if (fname) push_bit_field(sd, fl, ds.is_const, fvol, is_mutable || ds.is_mutable);
                    bit_pos += w;
                    align = max(align, max(ft->align, ta));
                    if (sd->is_union) union_size = max(union_size, layout_add(0, (u64{w} + 7) / 8));
                } else {
                    bool moved = bit_pos / unit != (bit_pos + w - 1) / unit;
                    if (fpacked && w && fname && decl_from >= user_start_ && !in_runtime() && !diag_quiet()
                        && ((cxx() && ft->is_enum) || (bit_pos + w + 7) / 8 - bit_pos / 8 > 8)
                        && (moved || ft->align > max(align, packed ? al(ft) : 1u)))
                        warning(Warn::PackedBitfieldLayout, dloc,
                                "the layout of packed bit-field '{}' differs from GCC and Clang (FTLC does not pack it)",
                                String(interner().name(fname)));
                    if (moved) bit_pos = (bit_pos + unit - 1) / unit * unit;
                    Field fl{fname, ft, layout_add(0, bit_pos / unit * ft->size), bdflt};
                    fl.bit_width = u8(w);
                    fl.bit_offset = u8(bit_pos % unit);
                    if (fname) push_bit_field(sd, fl, ds.is_const, fvol, is_mutable || ds.is_mutable);
                    bit_pos += w;
                    if (fname || target_bitfields_aapcs) align = max(align, ft->align);
                    if (sd->is_union)
                        union_size = max(union_size, fname || target_bitfields_aapcs ? ft->size : layout_add(0, (u64{w} + 7) / 8));
                }
                if (fname && w) sd->fields.back().bit_group = bit_group;
                if (fname && bpos) sd->fields.back().init_pos = bpos, sd->fields.back().uses_this = true;
                off = layout_add(0, (bit_pos + 7) / 8);
                continue;
            }
            end_bits();
            if (sd->is_union) off = 0;
            if (!fname) fatal(dloc, "expected a member name but found '{}'", token_name(peek().kind));
            {
                Type* et = ft->elem();
                if (et->is_struct()
                    && (et->sd == sd
                        || (!et->sd->complete && !et->sd->lazy && !et->sd->tmpl && !class_inst_depth_
                            && !provisional_.contains(et->sd)))) {
                    diag_kind(DiagKind::IncompleteType, {{DiagEntity::Type, et}});
                    fatal(dloc, "field '{}' has incomplete type '{}'", String(interner().name(fname)),
                          Types::display(et));
                }
                if ((pure_seen_ || sd->user_class) && cxx()) check_abstract_class(ft, fname, dloc, st, false);
            }
            u32 fal = declarator_packed_ ? 1 : al(ft);
            sd->packed_layout |= declarator_packed_;
            if (declarator_packed_) sd->pragma_pack = 0;
            fal = max(fal, packed && !packed_by_attr ? min(ds.align, packed) : ds.align);
            off = layout_round(off, fal);
            if (cxx() && !sd->is_union && !(no_unique && empty_class(ft)))
                while (empty_conflict(sd, ft, off)) off = layout_add(off, fal);
            Expr* dflt = nullptr;
            u32 dflt_pos = 0;
            bool uses_member = false;
            if (cxx() && (is(Tok::Assign) || is(Tok::LBrace))) {
                usize k = pos_ + (is(Tok::Assign) ? 1 : 0);
                bool complex = false;
                for (usize j = k, e = initializer_end(k); j < e; ++j) {
                    Tok tk = toks_[j].kind;
                    if (opens(tk)) complex = true;
                    else if (tk == Tok::Ident
                             && (j == k
                                 || (toks_[j - 1].kind != Tok::ColonColon && toks_[j - 1].kind != Tok::Dot
                                     && toks_[j - 1].kind != Tok::Arrow)))
                        uses_member = true;
                    else if (tk == Tok::Ident && (toks_[j].sym == S_this || has_field(toks_[j].sym)))
                        uses_member = true;
                    else if (tk == Tok::ColonColon && j > k && toks_[j - 1].kind == Tok::Ident && toks_[j + 1].kind == Tok::Ident) {
                        Type* q = typedef_named(toks_[j - 1].sym);
                        auto reaches = [&](auto& self, StructDef* d, int depth) -> bool {
                            if (!d || depth > 32) return false;
                            if (d == q->sd) return true;
                            for (const BaseSpec& b : d->bases)
                                if (b.ty->is_struct() && self(self, b.ty->sd, depth + 1)) return true;
                            return false;
                        };
                        if (q && q->is_struct() && q->sd && reaches(reaches, sd, 0)) uses_member = true;
                    }
                }
                Type* elem = ft->elem();
                if ((ft->kind != TypeKind::Array && !ft->is_scalar() && (complex || ft->is_class()))
                    || (ft->kind == TypeKind::Array && complex && !elem->is_scalar() && elem->kind != TypeKind::Ptr)
                    || uses_member) {
                    accept(Tok::Assign);
                    dflt_pos = u32(pos_);
                    pos_ = initializer_end(pos_);
                }
            }
            if (dflt_pos) {
            } else if (accept(Tok::Assign)) {
                usize at = pos_;
                site_used_ = false;
                bool sv_probe = temp_probe_;
                Func* sv_probe_fn = temp_probe_fn_;
                temp_probe_ = cxx();
                temp_probe_fn_ = fn_;
                temp_probed_ = false;
                usize temps_mark = temps_.size();
                dflt = initializer();
                temp_probe_ = sv_probe;
                temp_probe_fn_ = sv_probe_fn;
                if (temp_probed_) temps_.resize(temps_mark), site_used_ = true;
                temp_probed_ = false;
                if (site_used_) dflt = nullptr, dflt_pos = u32(at);
            } else if (cxx() && is(Tok::LBrace)) dflt = initializer();
            if (dflt && dflt->kind != ExprKind::InitList) dflt = ft->is_scalar() ? cast(rvalue(dflt), ft) : dflt;
            else if (dflt && ft->is_scalar())
                dflt = dflt->args().empty() ? cast(int_lit(0, int_type, dflt->loc), ft)
                                          : cast(rvalue(dflt->args().at(0)), ft);
            if (cxx() && laid_out_early(sd, ft))
                laid_out_with_[ft->elem()->sd].push_back(st);
            if (decl_from >= user_start_ && !in_runtime()) dup_member(fname, dloc);
            if (sd->is_union && cxx() && (dflt || dflt_pos) && !in_runtime()
                && any_of(sd->fields, [](const Field& f) { return f.init || f.init_pos; }))
                fatal(dloc, "initializations for multiple members of '{}'", Types::display(st));
            if (const Field* p = sd->fields.empty() ? nullptr : &sd->fields.back(); p && !sd->is_union && !p->top_anon
                && p->ty->kind == TypeKind::Array && p->ty->count < 0 && decl_from >= user_start_ && !in_runtime())
                error(dloc, "flexible array member not at end of struct");
            if (fn_ && has_vla(ft)) [[unlikely]]
                error(dloc, "FTLC does not support a variable-length array in a struct");
            sd->fields.push_back({fname, ft, off, dflt});
            if (fal < max(ft->align, ds.align)) sd->fields.back().packed_align = u16(fal);
            mark_member_name(fname);
            if (w_ufield_ && decl_from >= user_start_ && !in_runtime()) [[unlikely]]
                uf_note_decl(sd, fname, decl_from, decl_end);
            if (cxx() && (hidden || dflt || dflt_pos || !pod_layout_type(ft))) sd->pod_layout = false;
            if (hidden) sd->hidden_fields = true;
            if (cxx()) {
                Type* e = ft->elem();
                bool c = e->kind == TypeKind::Ptr
                    ? c_declares_const(decl_from, ds.is_const && ds.ty && same_type(ds.ty, e))
                    : ds.is_const && e->kind != TypeKind::Ref;
                sd->const_fields |= c;
                sd->fields.back().is_const = c;
            }
            if (!cxx() && c_declares_const(decl_from, ds.is_const)) sd->fields.back().is_const = true;
            sd->fields.back().init_pos = dflt_pos;
            sd->fields.back().no_unique = no_unique;
            sd->fields.back().uses_this = uses_member;
            sd->fields.back().is_mutable = is_mutable || ds.is_mutable;
            sd->fields.back().is_volatile = fvol;
            sd->has_volatile |= fvol;
            if (fvol && !in_runtime()) prog_.has_volatile = true;
            if (sd->is_union && cxx()) {
                Type* vt = ft->elem();
                sd->fields.back().variant = vt->is_struct();
            }
            if (!(no_unique && empty_class(ft) && !sd->is_union)) {
                u32 ext = no_unique && cxx() && !sd->is_union && ft->is_struct() ? base_extent(ft) : ft->size;
                empty_subobjects_end = max(empty_subobjects_end, layout_add(off, ft->size));
                off = layout_add(off, ext);
            } else {
                Field& f = sd->fields.back();
                f.zero_size = true;
                Vec<Type*> ets;
                empty_types_at_zero(ft, ets);
                auto taken = [&](u32 o) {
                    for (Type* et : ets) {
                        for (const BaseSpec& b : sd->bases)
                            if (!b.is_virtual && empty_subobject_at(b.ty, b.offset, et, o)) return true;
                        for (usize j = 0; j + 1 < sd->fields.size(); ++j)
                            if (!sd->fields[j].bit_width
                                && empty_subobject_at(sd->fields[j].ty, sd->fields[j].offset, et, o))
                                return true;
                    }
                    return false;
                };
                u32 at = 0;
                if (taken(at))
                    for (at = off; taken(at); at += fal) {
                    }
                f.offset = at;
                empty_subobjects_end = max(empty_subobjects_end, at + ft->size);
            }
            if (sd->is_union) union_size = max(union_size, off);
            align = max(align, fal);
            if (ds.align) sd->fields.back().align = ds.align;
        } while (accept(Tok::Comma));
        if (!method) expect(Tok::Semi);
    }
    flush_access();
#if FTLC_CUDA
    if (added) {
        if (added->part == MemberText::Body) give_body_to_declaration(sd);
        sd->complete = true;
        ++overload_revision_;
        std::erase(defining_, sd);
        flush_lazy(sd);
        flush_static_inits(sd);
        leave();
        return st;
    }
#endif
    sd->body_begin = u32(body_begin), sd->body_end = u32(pos_);
    if (sd->is_union) off = union_size;
    if (implicit_nx_dtor && sd->dtor && dtor_may_throw(st, false))
        sd->dtor->is_noexcept = sd->dtor->strict_noexcept = false;
    if (cxx()) {
        if (!sd->bases.empty() || sd->polymorphic || sd->lib_base) sd->pod_layout = false;
        if (sd->dtor && !sd->dtor->defaulted) sd->pod_layout = false;
        for (Func* m : sd->methods)
            if (!m->is_static && !m->defaulted && m->method == S_assign)
                sd->pod_layout = false;
        sd->dsize = off;
        off = max(off, empty_subobjects_end);
    }
    if (declares_virtual && !base_poly)
        align = max(align, packed && !sd->unpacked_member ? min(packed, 8u) : 8u);
    if (!sd->vbases.empty()) {
        off = layout_round(off, align);
        sd->nvsize = off;
        for (VBase& v : sd->vbases) {
            off = layout_round(off, v.ty->align);
            v.offset = off;
            off = layout_add(off, v.ty->sd->vbases.empty() ? v.ty->size : v.ty->sd->nvsize);
            align = max(align, v.ty->align);
        }
        for (BaseSpec& b : sd->bases)
            if (b.is_virtual)
                for (const VBase& v : sd->vbases)
                    if (v.ty->sd == b.ty->sd) b.offset = v.offset;
    }
    if (cxx() && off == 0 && !sd->is_union) off = 1;
    align = max(align, align_as);
    st->size = layout_round(off, align);
    st->align = align;
    sd->complete = true;
    ++overload_revision_;
    if (cxx() && (!sd->dtor || sd->dtor->defaulted)) {
        for (const Field& f : sd->fields) {
            Type* x = f.ty->elem();
            sd->dtor_hidden |= f.ty->kind != TypeKind::Ref && x->is_struct() && x->sd != sd && x->sd->dtor_hidden;
            sd->dtor_hidden |= (sd->is_union || f.variant) && !trivially_destructible(f.ty);
        }
        for (const BaseSpec& b : sd->bases) {
            StructDef* bs = b.ty->sd;
            if (in_runtime() || !bs || !bs->dtor_hidden || bs->friends_unknown || (bs->dtor && bs->dtor->access != 2))
                continue;
            auto it = befrienders_.find(plain_name(sd->name));
            sd->dtor_hidden |= it == befrienders_.end() || !std::ranges::contains(it->second, bs);
        }
    }
    if (sd->is_union && !in_runtime()) {
        Vec<String> sigs;
        for (const Field& f : sd->fields)
            if (f.ty->kind == TypeKind::Ptr && f.ty->base->kind == TypeKind::Func && !f.ty->mem_of)
                if (String k = sig_key(f.ty->base); !std::ranges::contains(sigs, k)) sigs.push_back(k);
        if (sigs.size() > 1) fp_open_.insert(sigs.begin(), sigs.end());
    }
    if (cxx()) {
        u8 user = special_kinds(sd, true);
        bool moves = has_kind(user, SpecialMember::MoveCtor) || has_kind(user, SpecialMember::MoveAssign);
        bool copy_ctor = has_kind(user, SpecialMember::CopyCtor), copy_assign = has_kind(user, SpecialMember::CopyAssign);
        moves |= sd->sm.del(SmMoveCtor | SmMoveAssign);
        if (moves && !copy_ctor) sd->sm.deleted |= SmCopyCtor;
        if (moves && !copy_assign) sd->sm.deleted |= SmCopyAssign;
        erase_if(deleted_sms_, [&](Func* f) {
            if (f->cls->sd != sd) return false;
            SpecialMember k = special_member_kind(sd, f);
            if (has_kind(user, k))
                sd->sm.deleted &= u8(~(k == SpecialMember::MoveAssign ? u8{SmMoveAssign} : sm_bit(k)));
            if (has_kind(user, k) || (k == SpecialMember::MoveAssign && has_kind(user, SpecialMember::CopyAssign))
                || (k == SpecialMember::MoveCtor && has_kind(user, SpecialMember::CopyCtor)))
                deleted_fns_[f->method].push_back(f);
            return true;
        });
    }
    bool user_class = body_begin >= user_start_ && !in_runtime() && !sd->tmpl && !sd->spec_of;
    bool user_plain_class = user_class && !fn_ && !sd->is_union;
    if (user_plain_class && sd->fields.size() > 1 && warn_on(Warn::Padding))
        pad_classes_.push_back({st, u32(body_begin), u32(pos_ - 1)});
    if (w_ufield_ && user_class && !sd->is_closure && !sd->fields.empty()) [[unlikely]]
        uf_classes_.push_back({st, u32(body_begin), u32(pos_ - 1)});
    if (cxx() && user_plain_class) {
        if (sd->dtor && warn_on(Warn::TrivialDtor)) check_trivial_dtor(st, body_begin, pos_ - 1);
        if (warn_on(Warn::NoexceptMove))
            nx_classes_.push_back({st, {static_cast<u32>(body_begin), u32(pos_ - 1)}});
    }
    if (cxx()) {
        Vec<const StructDef*> seen;
        auto contains = [&](auto& self, const Type* t) -> bool {
            t = t->elem();
            if (!t->is_struct() || !t->sd) return false;
            if (t->sd == sd) return true;
            if (!laid_out_early(sd, t) || std::ranges::contains(seen, t->sd)) return false;
            seen.push_back(t->sd);
            for (const BaseSpec& b : t->sd->bases)
                if (self(self, b.ty)) return true;
            for (const Field& f : t->sd->fields)
                if (self(self, f.ty)) return true;
            return false;
        };
        for (Field& f : sd->fields)
            if (f.ty->is_struct() && f.ty->sd != sd && contains(contains, f.ty)) {
                Type* ft = f.ty;
                f.ty = char_type;
                fatal(peek().loc(), "class '{}' contains itself through its member of type '{}' (an incomplete type)",
                      Types::display(st), Types::display(ft));
            }
    }
    if (st->quals) Types::sync_quals(st);
    if (Type* big = Types::complete_arrays())
        fatal(peek().loc(), "array of %lld elements of %u bytes is too large (FTLC objects must be smaller than 4 GiB)",
              static_cast<long long>(big->count), big->base->size);
    if (cxx()) {
        bool provisional = false;
        for (const Field& f : sd->fields) provisional |= laid_out_early(sd, f.ty);
        for (const BaseSpec& b : sd->bases) provisional |= provisional_.contains(b.ty->sd);
        if (provisional) provisional_.insert(sd);
        else relayout_users(sd);
    }
    for (usize i = defining_.size(); i-- > 0;)
        if (defining_[i] == sd) defining_.resize(i);
    flush_lazy(sd);
    if (cxx()) finish_class(st);
    flush_static_inits(sd);
#if FTLC_CUDA
    if (!waiting_insts_.empty()) [[unlikely]] make_waiting(false);
#endif
    for (const SelfInit& si : self_inits) {
        SavedState s = save();
        push_scope();
        enter_class_scope(st);
        cur_class_ = st;
        this_var_ = nullptr;
        fn_ = global_init_func();
        usize mark = temps_.size();
        pos_ = si.pos;
        Var* g = si.g;
        Expr* init = cast(rvalue(assignment()), g->ty);
        i64 cv;
        if (constant_init(init) || (g->ty->is_integer() && const_eval(init, &cv))) {
            write_const(g, g->ty, check_init(g->ty, init), 0);
            g->has_init = true;
            if (si.is_const && g->ty->is_integer() && (init->kind == ExprKind::Int || const_eval(init, &cv))) {
                g->const_init = true;
                g->const_value = init->kind == ExprKind::Int ? init->ival : wrap_int(cv, g->ty);
            }
        } else {
            push_static_init(g, assign(var_ref(g, g->loc), init), g->loc, implicit_instance(sd), false);
        }
        global_temps(mark, g->loc);
        pop_scope();
        restore(s);
    }
    UnorderedMap<u32, usize> last_method;
    for (usize i = 0; i < late_nx_.size(); ++i) {
        LateNx& l = late_nx_[i];
        if (l.f->cls->sd != sd) continue;
        if (l.methods && last_method.empty())
            for (usize j = 0; j < sd->methods.size(); ++j)
                if (!sd->methods[j]->is_ctor) last_method[sd->methods[j]->method] = j;
        if (!l.always && !nx_names_later_member(l, sd, l.methods ? &last_method : nullptr)) {
            late_nx_.erase(late_nx_.begin() + (i--));
            continue;
        }
        SavedState s = save();
        push_scope();
        enter_class_scope(st);
        cur_class_ = st;
        declare_this(st, method_cv(l.f));
        fn_ = global_init_func();
        pos_ = l.at;
        if (bool ne = true; noexcept_operand(&l.params, l.f->pack_syms(), ne)) {
            l.f->is_noexcept = ne, l.f->noexcept_false = !ne;
            l.f->strict_noexcept = ne && !l.f->runtime;
        }
        pop_scope();
        restore(s);
        late_nx_.erase(late_nx_.begin() + (i--));
    }
    if (verify_memos()) [[unlikely]]
        verify_deferred_nx(st, nx_first);
    auto object_free = [&](usize j) {
        for (usize e = initializer_end(j); j < e; ++j)
            if (toks_[j].kind == Tok::LBrack
                || (toks_[j].kind == Tok::Ident && (toks_[j].sym == S_this || has_field(toks_[j].sym))))
                return false;
        return true;
    };
    for (Field& f : sd->fields)
        if (f.init_pos && !f.init && sd->user_class && object_free(f.init_pos)) {
            SavedState s = save();
            usize mark = temps_.size();
            Func* sv_fn = exchange(fn_, global_init_func());
            bool sv_check = exchange(no_exc_check_, true);
            u32 nn = not_noexcept_;
            u32 sv_depth = field_init_depth_, sv_ns = cur_ns_;
            SavedSite sv_site = enter_site(Site::Member, 0, {});
            bool sv_sure = exchange(sure_fail_, false);
            if (sd->tmpl) ++decltype_depth_;
            bool ok = softly([&] { return (f.init_throws = !no_throw(field_init(f, st)) || nn != not_noexcept_), true; }, true);
            auto as_member = [&](bool loud) {
                Type* sv_cls = cur_class_;
                Var* sv_this = this_var_;
                SoftMark m;
                soft_enter(m);
                if (loud) --soft_depth;
                jmp_buf* sv_rec = loud ? exchange(recover_jmp, &m.jmp) : recover_jmp;
                bool done = false;
                sure_fail_ = false;
                if (setjmp(m.jmp) == 0) {
                    push_scope();
                    enter_class_scope(st);
                    cur_class_ = st;
                    declare_this(st);
                    field_init(f, st);
                    done = !sfinae_fail_;
                }
                recover_jmp = sv_rec;
                if (loud) ++soft_depth;
                soft_leave(m, false, false);
                cur_class_ = sv_cls, this_var_ = sv_this;
                return done || !sure_fail_;
            };
            if (!ok && sure_fail_ && !class_inst_depth_ && class_body_depth_ <= 1 && !in_template_code() && !in_runtime()
                && !as_member(false))
                as_member(true);
            sure_fail_ = sv_sure;
            leave_site(sv_site);
            field_init_depth_ = sv_depth, cur_ns_ = sv_ns;
            no_exc_check_ = sv_check;
            fn_ = sv_fn;
            temps_.resize(mark);
            restore(s);
        }
    if (incomplete_param_decls_ != incomplete_at && cxx() && sd->user_class && !class_inst_depth_ && class_body_depth_ <= 1
        && !in_runtime() && !in_template_code()
        && warn_on(Warn::IncompleteParameter))
        for (usize j = 0; j < sd->methods.size(); ++j)
            if (Func* m = sd->methods[j]; (m->lazy || m->body) && m->ty->params.size() > m->hidden)
                incomplete_params(m, m->loc);
#if FTLC_CUDA
    if (Cuda::device() && sd->local_class && fn_->inst_depth && !in_runtime()) [[unlikely]]
        for (Func* m : sd->methods)
            if (m->lazy) use(m);
#endif
    if (wall_ && cxx() && warn_on(Warn::ResourceCopy) && !in_runtime()) note_resource_class(st);
#if FTLC_CUDA
#else
    usize resume = pos_;
    for (auto& fr : friends) {
        if (fr.f->body) continue;
        fr.f->in_class = true;
        if (sd->tmpl || class_body_depth_ > 1) {
#endif
#if FTLC_CUDA
    leave();
#else
            fr.f->lazy = arena().make<LazyBody>(fr.at, fr.params);
            fr.f->set_friend_of(st);
            continue;
        }
        SavedState s = save();
        pos_ = fr.at;
        friend_class_ = st;
        function_body(fr.f, fr.params);
        friend_class_ = nullptr;
        restore(s);
    }
    pos_ = resume;
    body_class_ = sv_body;
    decl_types_lazy_ = sv_lazy_types;
    --class_body_depth_;
    for (usize i = shadow_mark; i < member_shadows_.size(); ++i) {
        auto& stack = table_[member_shadows_[i].first];
        forget_lookup(member_shadows_[i].first);
        for (usize j = stack.size(); j-- > 0;)
            if (stack[j].member && stack[j].p == member_shadows_[i].second) {
                stack.erase(stack.begin() + j);
                break;
            }
    }
    member_shadows_.resize(shadow_mark);
    if (local_depth && local_depth == depth()) {
        Vec<u32>& sc = scopes_.back();
        for (usize i = sc.size(); i-- > local_mark;)
            if (Vec<Entry>& es = table_[sc[i]]; es.back().member && class_scoped(sc[i], es.back().kind, es.back().p)) {
                es.pop_back();
                forget_lookup(sc[i]);
                sc.erase(sc.begin() + i);
            }
    }
#endif
    return st;
}

usize Parser::settle_member_nx(Type* ft, Vec<Var*>& params) {
    usize at = exchange(nx_defer_at_, 0);
    Type* nt = exchange(nx_defer_ty_, nullptr);
    if (!nt) fatal(toks_[at].loc(), "internal: a deferred noexcept-specifier without its function type");
    if (nt == ft && is(Tok::LBrace)) return at;
    Override sv_pos(pos_, at);
    Override sv_spec(last_noexcept_spec_, true);
    Override sv_dcv(decl_cv_, decl_cv_);
    Override sv_tcv(top_cv_, top_cv_);
    Override sv_tr(trailing_ret_, trailing_ret_);
    Override sv_xt(explicit_this_, explicit_this_);
    bool ne = true, evaluated = nx_operand_at(&params, packs_of(nt), ne);
    nt->nx = ne;
    if (nt != ft) return 0;
    if (u8 why = class_body_depth_ > 0 && !in_runtime() ? evaluated ? nx_names_member(at) : 1 : 0)
        nx_late_at_ = at, nx_late_always_ = !evaluated, nx_late_methods_ = why == 1;
    last_noexcept_ = ne;
    last_noexcept_strict_ = evaluated && ne;
    return 0;
}

void Parser::defer_nx(Func* f, Type* cls, usize at, ListRef<Var*> params) {
    nx_defer_.push_back({f, cls, at, params.vec(), packs_of(f->ty), -1});
    f->nx_defer = u32(nx_defer_.size());
    if (f->cls) ++cls->sd->nx_defer, nx_deferred_[cls->sd][f->method].push_back(f);
}

bool Parser::eval_nx(NxDefer& d, bool& ne) {
    SavedState s = enter_template(d.cls->sd->ns);
    bool sv_s = sfinae_, sv_pat = in_pattern_;
    sfinae_ = in_pattern_ = false;
    enter_class_scope(d.cls);
    cur_class_ = d.cls;
    declare_this(d.cls, method_cv(d.f));
    fn_ = global_init_func();
    pos_ = d.at;
    bool evaluated = noexcept_operand(&d.params, d.packs, ne);
    pop_scope();
    sfinae_ = sv_s, in_pattern_ = sv_pat;
    restore(s);
    return evaluated;
}

void Parser::resolve_nx(Func* f) {
    NxDefer d = nx_defer_[f->nx_defer - 1];
    f->nx_defer = 0;
    if (f->cls) --d.cls->sd->nx_defer;
    bool ne = true, evaluated = eval_nx(d, ne);
    f->is_noexcept = f->ty->nx = ne;
    f->noexcept_false = !ne;
    f->strict_noexcept = evaluated && ne && !f->runtime;
    if (d.eager >= 0 && d.eager != ne) [[unlikely]]
        fatal(f->loc, "internal: the deferred noexcept-specifier of '%s' is %d, %d at its class's end",
              String(interner().name(f->name)).c_str(), ne, d.eager);
}

void Parser::verify_deferred_nx(Type* st, usize from) {
    for (auto& [sym, a] : st->sd->bindings)
        if (a.ty && a.ty->is_struct() && a.ty->sd && !a.ty->sd->complete) return;
    for (usize i = from; i < nx_defer_.size(); ++i)
        if (NxDefer d = nx_defer_[i]; d.cls == st && d.f->nx_defer == i + 1)
            if (bool ne = true; eval_nx(d, ne)) nx_defer_[i].eager = ne;
}

bool Parser::explicit_spec() {
    next();
    if (!is(Tok::LParen)) return true;
    usize start = pos_;
    i64 v = 1;
    Func* sv_fn = fn_;
    if (!fn_) {
        fn_ = arena().make<Func>();
        fn_->ty = Types::func(void_type, {}, false);
    }
    bool formed = false;
    softly([&] {
        next();
        Expr* e = conditional();
        e = fold(e->ty->is_class() ? condition(e) : e);
        formed = !sfinae_fail_;
        if (e->kind == ExprKind::Cast && e->a->kind == ExprKind::Int) e = e->a;
        return e->kind == ExprKind::Int ? (v = e->ival), true : const_eval(e, &v);
    });
    fn_ = sv_fn;
    explicit_bad_ = !formed;
    pos_ = start;
    skip_parens();
    return v != 0;
}

bool Parser::empty_class(Type* t) { return t->empty_class(); }

bool Parser::lazy_member_skip(StructDef* sd) {
    auto [it, fresh] = lazy_skips_.try_emplace(pos_, LazySkip{});
    if (fresh) it->second = lazy_member_scan(pos_, sd->tmpl ? sd->tmpl->name : 0);
    const LazySkip& r = it->second;
    if (!r.end) return false;
    sd->lazy_members->decls.push_back({r.name, r.tmpl, false, pos_, r.end});
    ++sd->lazy_members->undeclared;
    sd->lazy_members->has_tmpl |= r.tmpl;
    pos_ = r.end;
    return true;
}

Parser::LazySkip Parser::lazy_member_scan(usize k, u32 cls) {
    LazySkip none;
    bool tmpl = toks_[k].kind == Tok::KwTemplate;
    if (tmpl) {
        if (toks_[++k].kind != Tok::Lt) return none;
        for (int d = 0;; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::Eof || t == Tok::Shr || t == Tok::Semi || t == Tok::LBrace) return none;
            d += angle_nesting(t);
            if (t == Tok::Gt && d == 0) break;
        }
        ++k;
        if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_requires) {
            if (toks_[++k].kind != Tok::LParen) return none;
            k = closer(k);
            if (toks_[k++].kind == Tok::Eof) return none;
        }
    }
    usize from = k;
    for (; toks_[k].kind != Tok::LParen; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || t == Tok::Assign || t == Tok::Tilde || t == Tok::Eof
            || t == Tok::KwTemplate || t == Tok::KwUsing || t == Tok::KwTypedef)
            return none;
        if (u32 s = toks_[k].sym; t == Tok::Ident
            && (s == S_operator || s == S_friend || s == S_virtual || s == S_explicit || s == S_requires))
            return none;
    }
#if FTLC_CUDA
    if (k == from) return none;
    bool paren_name = toks_[k + 1].kind == Tok::Ident && toks_[k + 2].kind == Tok::RParen
        && toks_[k + 3].kind == Tok::LParen;
    if (!paren_name && (toks_[k - 1].kind != Tok::Ident || k - 1 == from)) return none;
    u32 name = toks_[paren_name ? k + 1 : k - 1].sym;
#else
    if (k == from || toks_[k - 1].kind != Tok::Ident || k - 1 == from) return none;
    u32 name = toks_[k - 1].sym;
#endif
    if (name == cls) return none;
    int depth = 0;
    for (; toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (t == Tok::LParen || t == Tok::LBrack) ++depth;
        else if (t == Tok::RParen || t == Tok::RBrack) --depth;
        else if (depth == 0 && (t == Tok::Assign || t == Tok::Colon)) return none;
        else if (depth == 0 && (t == Tok::Semi || t == Tok::LBrace)) break;
    }
    if (toks_[k].kind == Tok::LBrace) k = closer(k);
    if (toks_[k].kind == Tok::Eof) return none;
    return {name, tmpl, k + 1};
}

void Parser::declare_lazy_members(Type* st, u32 sym) {
    LazyMembers* lz = st->sd->lazy_members;
    if (!lz || lz->decls.empty()) return;
    u64 key = (u64(lz->decls[0].pos) << 32) | sym;
    auto it = lazy_closure_.find(key);
    if (it == lazy_closure_.end()) {
        Vec<u32> need, seen, work{sym};
        while (!work.empty()) {
            u32 n = take_back(work);
            if (std::ranges::contains(seen, n)) continue;
            seen.push_back(n);
            for (usize i = 0; i < lz->decls.size(); ++i) {
                const LazyMembers::Decl& d = lz->decls[i];
                if (d.name != n) continue;
                need.push_back(u32(i));
                for (usize k = d.pos; k < d.end; ++k)
                    if (toks_[k].kind == Tok::Ident && toks_[k - 1].kind != Tok::Dot && toks_[k - 1].kind != Tok::Arrow)
                        work.push_back(toks_[k].sym);
            }
        }
        sort(need);
        it = lazy_closure_.emplace(key, std::move(need)).first;
    }
    Vec<usize> todo;
    for (u32 i : it->second)
        if (!lz->decls[i].declared) {
            lz->decls[i].declared = true;
            todo.push_back(i);
        }
    declare_lazy_decls(st, todo);
}

void Parser::lazy_named_slow(StructDef* sd, u32 sym) {
    if (sd->nx_defer) {
        auto it = nx_deferred_.find(sd);
        Vec<Func*> ms;
        if (it != nx_deferred_.end() && sym) {
            if (auto n = it->second.find(sym); n != it->second.end()) ms = std::move(n->second), it->second.erase(n);
        } else if (it != nx_deferred_.end()) {
            for (auto& [_, v] : exchange(it->second, {})) ms.insert(ms.end(), v.begin(), v.end());
        }
        for (Func* m : ms) settle_nx(m);
    }
    if (!sd->lazy_members || !sd->lazy_members->undeclared || !sd->complete) return;
    if (sym) declare_lazy_members(sd->lazy_members->cls, sym);
    else declare_all_lazy_members(sd);
}

void Parser::declare_all_lazy_members(StructDef* sd) {
    LazyMembers* lz = sd->lazy_members;
    Vec<usize> todo;
    for (usize i = 0; i < lz->decls.size(); ++i)
        if (!lz->decls[i].declared) {
            lz->decls[i].declared = true;
            todo.push_back(i);
        }
    declare_lazy_decls(lz->cls, todo);
}

void Parser::declare_lazy_decls(Type* st, const Vec<usize>& todo) {
    if (todo.empty()) return;
    LazyMembers* lz = st->sd->lazy_members;
    lz->undeclared -= todo.size();
    TemplateDef* td = st->sd->tmpl;
    SavedState s = enter_template(td->ns);
    cur_class_ = nullptr;
    this_var_ = nullptr;
    enter_class_scope(st);
    Type* sv_body = body_class_;
    body_class_ = st;
    bool sv_s = sfinae_, sv_pat = in_pattern_;
    sfinae_ = false;
    in_pattern_ = false;
    for (usize i : todo) {
        pos_ = lz->decls[i].pos;
        if (lz->decls[i].tmpl) {
            member_template(st);
            continue;
        }
        trailing_ret_ = false;
        explicit_this_ = nullptr;
        DeclSpec ds = decl_spec();
        u32 fname;
        Vec<Var*> params;
        Type* ft = declarator(ds, &fname, &params);
        if (ft == ds.ty && ft->kind == TypeKind::Func) ft = arena().make<Type>(*ft);
        complete_lazy(ft);
        deduced_return(ds, ft);
        Func* f = make_method(st, fname, ft, params, ds.is_static);
        f->strict_noexcept = last_noexcept_strict_ && !in_runtime();
        declaration_attrs(f, lz->decls[i].pos);
#if FTLC_CUDA
        if (Cuda::on() && !in_runtime()) [[unlikely]] f->cuda_side = side_said(lz->decls[i].pos);
#endif
        if (ds.is_inline) f->declared_inline = true;
        member_tail(f, params);
    }
    sfinae_ = sv_s;
    in_pattern_ = sv_pat;
    body_class_ = sv_body;
    pop_scope();
    restore(s);
}

bool Parser::trailing_constraint_holds(usize rp, ListRef<Var*> params, ListRef<u32> packs) {
    bool sv_od = temp_fn_on_demand_;
    bool held = softly([&] {
        push_scope();
        for (Var* p : params)
            if (p->name && p->name != S_this) declare(p->name, EntryKind::Var, p, 0, {});
        declare_packs(packs);
        Func* sv_fn = fn_;
        usize tmark = temps_.size();
        temp_fn_on_demand_ = !fn_;
        bool r = constraint_value(rp, requires_clause_end(rp));
        temp_fn_on_demand_ = sv_od;
        if (temps_.size() > tmark) temps_.resize(tmark);
        fn_ = sv_fn;
        pop_scope();
        return r;
    });
    temp_fn_on_demand_ = sv_od;
    return held;
}

bool Parser::deferred_constraint_holds(Func* f) {
    if (!f->req_pos) return true;
    auto it = deferred_constraints_.find(f);
    if (it == deferred_constraints_.end()) return true;
    if (it->second.state) return it->second.state > 0;
    it->second.state = -1;
    usize rp = it->second.rp;
    Vec<Var*> params = it->second.params;
    SavedState st = save();
    push_floor_scope();
    cur_ns_ = f->ns;
    Type* cls = f->cls ? f->cls : it->second.cls;
    bind_template_params(cls->sd->bindings);
    enter_class_scope(cls);
    cur_class_ = cls;
    this_var_ = nullptr;
    bool holds = trailing_constraint_holds(rp, params, f->pack_syms());
    pop_scope();
    restore(st);
    deferred_constraints_[f].state = holds ? 1 : -1;
    return holds;
}

void Parser::member_tail(Func* f, Vec<Var*>& params, bool listed) {
    usize rp = last_requires_;
    last_requires_ = 0;
    deleted_cm_ = {};
    f->req_pos = u32(rp);
    member_tail_rest(f, params, listed);
    if (in_pattern_) return;
    if (StructDef* sd = f->cls->sd; !rp && deleted_cm_.f != f)
        if (u8 bit = sm_bit(special_member_kind(sd, f))) {
            u8 clear = sd->sm.constraint & (bit == SmCopyCtor ? u8{SmCopyCtor | SmMoveCtor} : bit);
            sd->sm.deleted &= u8(~clear), sd->sm.constraint &= u8(~clear);
        }
    if (!rp) return mark_ineligible(f);
    if (!in_runtime() && !templated_member(f)) [[unlikely]]
        error(toks_[rp - 1].loc(), "constraints on a non-templated function");
    if (binds_incomplete(f->cls->sd)) {
        deferred_constraints_[f] = {rp, params};
        return mark_ineligible(f);
    }
    if (!in_runtime() && !sm_bit(special_member_kind(f->cls->sd, f))) {
        auto scan = [&] {
            auto names_encloser = [&](u32 sym) {
                for (Type* c = f->cls; c && c->is_struct() && c->sd && !c->sd->complete; c = c->sd->outer) {
                    if (c->sd->name == sym || (c->sd->tmpl && c->sd->tmpl->name == sym)) return true;
                    for (auto& [n, t] : c->sd->nested)
                        if (n == sym && t && t->is_struct())
                            for (Type* e = f->cls; e && e->is_struct() && e->sd && !e->sd->complete; e = e->sd->outer)
                                if (Types::unqual(t)->sd == e->sd) return true;
                }
                return false;
            };
#if FTLC_CUDA
            const usize end = requires_clause_end(rp);
            for (usize i = rp; i < end; ++i)
                if (toks_[i].kind == Tok::Ident && names_encloser(toks_[i].sym)) return true;
#else
            for (usize i = rp, d = 0; toks_[i].kind != Tok::Eof; ++i) {
                Tok t = toks_[i].kind;
                if (d == 0 && (t == Tok::LBrace || t == Tok::Semi || t == Tok::Assign || t == Tok::Colon)) break;
                d += t == Tok::LParen || t == Tok::LBrack ? 1 : (t == Tok::RParen || t == Tok::RBrack) && d ? -1 : 0;
                if (t == Tok::Ident && names_encloser(toks_[i].sym)) return true;
            }
#endif
            return false;
        };
        bool named;
        if (auto it = encloser_clauses_.find(rp); it != encloser_clauses_.end()) named = it->second;
        else encloser_clauses_.emplace(rp, named = scan());
        if (named) {
            deferred_constraints_[f] = {rp, params};
            return mark_ineligible(f);
        }
    }
    bool holds = trailing_constraint_holds(rp, params, f->pack_syms());
    f->req_unsat = !holds;
    auto& ms = f->cls->sd->methods.vec;
    if (holds && f->is_ctor && f->ty->params.size() == 1u) {
        StructDef* sd = f->cls->sd;
        if (!std::ranges::contains(ms, f)) {
            deleted_dflt_[sd].push_back(f);
            if (none_of(ms, [&](Func* m) { return m->is_ctor && m->req_pos && m->ty->params.size() == 1u && constraint_cmp(m, f) > 0; }))
                deleted_default_ctors_.insert(sd);
        } else if (std::ranges::all_of(deleted_dflt_[sd], [&](Func* d) { return constraint_cmp(f, d) > 0; })) {
            deleted_default_ctors_.erase(sd);
        }
    }
    if (!holds) {
        ms.erase_value(f);
        if (!std::ranges::contains(f->cls->sd->unsat_names, f->method)) f->cls->sd->unsat_names.push_back(f->method);
    }
    if (!holds && interner().name(f->method).starts_with("operator")) unsat_ops_.push_back({f->cls->sd, f->method});
    if (!holds && deleted_cm_.f == f) {
        StructDef* sd = f->cls->sd;
        sd->sm = deleted_cm_.sm;
    }
    auto kind = [&](const Func* m) { return sm_bit(special_member_kind(m->cls->sd, m)); };
    if (!holds && f->is_ctor) f->cls->sd->sm.constraint |= SmCtor;
    if (u8 bit = kind(f)) {
        StructDef* sd = f->cls->sd;
        auto declared = [&](u8 b) {
            for (Func* m : sd->methods.all())
                if (kind(m) == b) return true;
            return false;
        };
        u8& del = sd->sm.deleted;
        u8& con = sd->sm.constraint;
        if (!holds && !(del & bit) && !declared(bit) && !(bit == SmMoveCtor && declared(SmCopyCtor)))
            del |= bit, con |= bit;
        else if (holds && (con & bit) && deleted_cm_.f != f)
            del &= u8(~bit), con &= u8(~bit);
        if (holds && bit == SmCopyCtor && (con & SmMoveCtor))
            del &= u8(~SmMoveCtor), con &= u8(~SmMoveCtor);
    }
    if (!holds && f->cls->sd->dtor == f) {
        f->cls->sd->dtor = nullptr;
        for (Func* m : ms)
            if (m->method == S_dtor && (!f->cls->sd->dtor || constraint_cmp(m, f->cls->sd->dtor) > 0))
                f->cls->sd->dtor = m;
    }
    if (holds) mark_ineligible(f);
}

void Parser::mark_ineligible(Func* f) {
    StructDef* sd = f->cls->sd;
    if (!(sd->constrained_default |= f->req_pos && f->defaulted)) return;
    SpecialMember k = special_member_kind(sd, f);
    if (k == SpecialMember::None) return;
    for (Func* m : sd->methods)
        if (m != f && (m->req_pos || f->req_pos) && (m->defaulted || f->defaulted) && special_member_kind(sd, m) == k
            && same_self_param(m->ty->params[m->hidden], f->ty->params[f->hidden])) {
            int o = constraint_cmp(m, f);
            if (o > 0 && m->defaulted) f->ineligible = true;
            if (o < 0 && f->defaulted) m->ineligible = true;
        }
}

bool Parser::templated_member(const Func* f) const {
    for (Type* c = f->cls; c && c->is_struct(); c = enclosing_class(c))
        if (!c->sd->bindings.empty() || c->sd->tmpl || c->sd->is_closure) return true;
    for (Func* in = fn_; in; in = in->cls && in->cls->is_struct() && in->cls->sd->is_closure ? in->cls->sd->closure_of : nullptr)
        if (in->tmpl_inst || (in->lazy && !in->lazy->bindings.empty())
            || (in->cls && in->cls->is_struct() && generic_lambdas_.contains(in->cls->sd)))
            return true;
    return false;
}

void Parser::member_tail_rest(Func* f, Vec<Var*>& params, bool listed) {
    while (is_ident(S_override) || is_ident(S_final)) {
        if (is_ident(S_override)) f->is_virtual = f->is_override = true;
        else f->is_final = true;
        next();
    }
    if (contract_words_) [[unlikely]] member_contracts(f, params);
    if (accept(Tok::Assign)) {
        if (is(Tok::IntLit)) {
            if (peek().ival != 0) fatal(peek().loc(), "invalid pure specifier (only '= 0' is allowed)");
            auto overrides_base = [&](auto& self, const StructDef* c, int depth) -> bool {
                for (const BaseSpec& b : c->bases) {
                    if (depth > 64 || !b.ty->is_struct() || !b.ty->sd) continue;
                    for (Func* v : b.ty->sd->vtable)
                        if (overrides(f, v)) return true;
                    if (self(self, b.ty->sd, depth + 1)) return true;
                }
                return false;
            };
            if (!f->is_virtual && cxx() && !in_runtime() && f->cls && f->cls->sd
                && !overrides_base(overrides_base, f->cls->sd, 0))
                fatal(peek().loc(), "initializer specified for non-virtual method '{}'", signature(f));
            next();
            f->is_pure = true;
            if (f->cls) f->cls->sd->has_pure_virtual = true;
            pure_seen_ |= f->cls && f->cls->sd->user_class;
            f->is_virtual = true;
        } else if (StringView mn = interner().name(f->method);
                   accept(Tok::KwDefault)
                   && (mn == "operator<=>" || mn == "operator==" || mn == "operator!=" || mn == "operator<"
                       || mn == "operator<=" || mn == "operator>" || mn == "operator>=")) {
            if (defaulted_cmp(f->ty, f, f->cls->sd, mn)) {
                f->lazy = arena().make<LazyBody>(0, params);
                expect(Tok::Semi);
                return;
            }
            f->cls->sd->methods.vec.erase_value(f);
        } else if (toks_[pos_ - 1].kind == Tok::KwDefault) {
            bool special = special_member_kind(f->cls->sd, f) != SpecialMember::None;
            if (usize n = f->ty->params.size() - f->hidden; !in_runtime()
                && (f->is_ctor ? n > 0 && (n > 1 || !special) : f->method != S_dtor && !special))
                fatal(f->loc, "'{}' cannot be defaulted", signature(f));
            f->default_assign = !f->is_ctor && f->method == S_assign;
            f->defaulted = true;
            if (f->constexpr_kind == 1) f->constexpr_kind = 0;
            f->lazy = arena().make<LazyBody>(0, params);
        } else if (is_ident(S_delete)) {
            next();
            u32 reason = delete_reason();
            if (reason) delete_reasons_[f] = reason;
            bool copy_move = false;
            if (SpecialMember k = special_member_kind(f->cls->sd, f); k != SpecialMember::None) {
                StructDef* sd = f->cls->sd;
                copy_move = true;
                deleted_cm_ = {f, sd->sm};
                sd->sm.declared = true;
                u8 bit = k == SpecialMember::MoveAssign ? u8{SmMoveAssign} : sm_bit(k);
                sd->sm.deleted |= bit;
                if (reason) deleted_special_reasons_.push_back({f, bit});
                if (!in_runtime()) deleted_sms_.push_back(f);
            }
            if (f->is_ctor) deleted_ctor_classes_.insert(f->cls->sd);
            if (f->is_ctor && f->ty->params.size() == 1u && !f->req_pos
                && none_of(f->cls->sd->methods.vec, [](const Func* m) { return m->is_ctor && m->req_pos && m->ty->params.size() == 1u; })) {
                deleted_default_ctors_.insert(f->cls->sd);
                if (reason) deleted_special_reasons_.push_back({f, SmCtor});
            }
            f->cls->sd->methods.vec.erase_value(f);
            if (StringView mn = interner().name(f->method); !in_runtime() && mn.starts_with("operator ")
                && !mn.starts_with("operator new") && !mn.starts_with("operator delete")
                && !mn.starts_with("operator \"") && !mn.starts_with("operator co_await")) {
                MethodIndex* ix = method_index(f->cls->sd);
                ix->deleted_conversions.push_back(f);
                ix->conversions.insert(ix->conversions.begin() + ix->deleted_conversions.size() - 1, f);
                deleted_convs_.insert(f);
            }
            if (f->cls->sd->dtor == f) f->cls->sd->dtor = nullptr, f->cls->sd->dtor_hidden = true;
            else if (!copy_move && (f->is_ctor ? f->ty->params.size() > 1u : f->method != 0))
                deleted_fns_[f->method].push_back(f), f->cls->sd->deleted_members = true;
        }
        if (!listed || !is(Tok::Comma)) expect(Tok::Semi);
        return;
    }
    if (is(Tok::LBrace) || is(Tok::Colon)
        || (is_ident(S_try) && (peek(1).kind == Tok::LBrace || peek(1).kind == Tok::Colon))) {
        f->lazy = f->req_pos ? arena().make<LazyBody>(pos_, params) : arena().make<LazyBody>(pos_, std::move(params));
        f->in_class = true;
        skip_method_body();
        accept(Tok::Semi);
        return;
    }
    if (!listed || !is(Tok::Comma)) expect(Tok::Semi);
}

bool Parser::overrides(Func* m, Func* v) {
    if (m->method != v->method || m->is_static || m->is_ctor || m->inst_of) return false;
    usize hm = m->hidden, hv = v->hidden;
    if (m->ty->params.size() - hm != v->ty->params.size() - hv) return false;
    if (m->const_method != v->const_method || m->vol_method != v->vol_method || m->ref_qual != v->ref_qual) return false;
    for (usize i = 0; i < m->ty->params.size() - hm; ++i)
        if (!same_type(m->ty->params[hm + i], v->ty->params[hv + i])) return false;
    return true;
}

bool Parser::overrides_pure(Type* t, Func* p, int depth) {
    if (!t->is_class() || !t->sd || depth > 32 || (p->cls && t->sd == p->cls->sd)) return false;
    for (Func* m : t->sd->methods.all())
        if (!m->is_pure && overrides(m, p)) return true;
    for (const BaseSpec& b : t->sd->bases)
        if (p->cls && is_base_of(p->cls, b.ty, nullptr) && overrides_pure(b.ty, p, depth + 1)) return true;
    return false;
}

void Parser::collect_unoverridden_pures(Type* t, Vec<Func*>& out, int depth) {
    if (!t->is_class() || !t->sd || depth > 32) return;
    StructDef* sd = t->sd;
    for (const BaseSpec& b : sd->bases) {
        Vec<Func*> bp;
        collect_unoverridden_pures(b.ty, bp, depth + 1);
        for (Func* p : bp) {
            if (std::ranges::contains(out, p)) continue;
            bool overridden = false;
            for (Func* m : sd->methods.all()) overridden = overridden || (!m->is_pure && overrides(m, p));
            overridden = overridden || overrides_pure(b.ty, p, 0);
            bool shared = p->cls && any_of(sd->vbases, [&](const VBase& v) { return v.ty->sd == p->cls->sd; });
            for (const BaseSpec& o : sd->bases)
                if (!overridden && shared && &o != &b && is_base_of(p->cls, o.ty, nullptr))
                    overridden = overrides_pure(o.ty, p, depth + 1);
            if (!overridden) out.push_back(p);
        }
    }
    for (Func* m : sd->methods.all())
        if (m->is_pure) out.push_back(m);
}

Func* Parser::first_pure(Type* t) {
    if (!t->is_class() || !t->sd || !t->sd->polymorphic) return nullptr;
    Vec<Func*> ps;
    collect_unoverridden_pures(t, ps, 0);
    return ps.empty() ? nullptr : ps[0];
}

void Parser::finish_class(Type* st) {
    StructDef* sd = st->sd;
    if (sd->polymorphic) {
        for (const BaseSpec& b : sd->bases) sd->has_pure_virtual |= b.ty->sd->has_pure_virtual;
        pure_seen_ |= sd->has_pure_virtual && sd->user_class;
        const BaseSpec* pb = nullptr;
        for (const BaseSpec& b : sd->bases)
            if (!pb && b.ty->sd->polymorphic && !b.is_virtual) pb = &b;
        if (pb) sd->vtable = pb->ty->sd->vtable;
        bool base_virtual_dtor = false;
        for (const BaseSpec& b : sd->bases)
            if (b.ty->sd->polymorphic)
                for (Func* v : b.ty->sd->vtable) base_virtual_dtor |= v->method == S_dtor;
        if (base_virtual_dtor && !sd->dtor) {
            Vec<Var*> params;
            Type* fty = func(void_type, {}, false);
            Func* f = make_method(st, S_dtor, fty, params, false);
            f->ref_qual = 0;
            f->const_method = false;
            f->implicit = true;
            f->is_noexcept = f->strict_noexcept = !dtor_may_throw(st, false);
            f->lazy = arena().make<LazyBody>(0, params);
            sd->dtor = f;
        }
        if (methods_named(sd, S_assign).empty() && !sd->sm.del(SmCopyAssign)) {
            bool overrides = false;
            for (const BaseSpec& b : sd->bases)
                if (b.ty->sd->polymorphic)
                    for (Func* v : b.ty->sd->vtable) {
                        if (v->method != S_assign || v->ty->params.size() != v->hidden + 1u) continue;
                        Type* p = v->ty->params[v->hidden];
                        overrides |= p->kind == TypeKind::Ref && !p->rref && p->base->is_struct() && p->base->sd == sd
                            && (p->pcv & Type::cv_const) && !(p->pcv & Type::cv_volatile);
                    }
            if (overrides) {
                Vec<Var*> params{new_var(interner().intern("__other"), ref_cv(st, Type::cv_const))};
                Type* fty = func(Types::ref(st), {params[0]->ty}, false);
                Func* f = make_method(st, S_assign, fty, params, false);
                f->ref_qual = 0;
                f->const_method = false;
                f->implicit = true;
                f->defaulted = f->default_assign = true;
                f->lazy = arena().make<LazyBody>(0, params);
            }
        }
        auto overrides_secondary = [&](auto& self, const StructDef* c, Func* m, int depth) -> bool {
            for (const BaseSpec& b : c->bases) {
                if (!b.ty->sd->polymorphic || depth > 64) continue;
                for (Func* v : b.ty->sd->vtable)
                    if (overrides(m, v)) return true;
                if (self(self, b.ty->sd, m, depth + 1)) return true;
            }
            return false;
        };
        auto check_return = [&](Func* m, Func* v) {
            Type *a = m->ty->base, *r = v->ty->base;
            if (in_runtime() || !cxx() || (sd->tmpl && sd->tmpl->runtime) || same_type(a, r) || is_dependent(a)
                || is_dependent(r)
                || a == auto_ret_ || r == auto_ret_ || a == decltype_auto_ret_ || r == decltype_auto_ret_
                || a == auto_ref_ret_ || r == auto_ref_ret_)
                return;
            if ((a->kind == TypeKind::Ptr || a->kind == TypeKind::Ref) && a->base->is_class()) complete_lazy(a->base);
            bool covariant = a->kind == r->kind && (a->kind == TypeKind::Ptr || (a->kind == TypeKind::Ref && a->rref == r->rref))
                && a->base->is_class() && r->base->is_class()
                && (a->base->sd == r->base->sd || is_base_of(r->base, a->base, nullptr))
                && !(a->pcv & ~r->pcv);
            if (!covariant)
                fatal(m->loc, "conflicting return type specified for '{}' (overriding '{}')",
                      Types::display(a).append(" ").append(signature(m)),
                      Types::display(r).append(" ").append(signature(v)));
        };
        bool user = cxx() && !in_runtime() && !(sd->tmpl && sd->tmpl->runtime);
        auto check_override = [&](Func* m, Func* v) {
            check_return(m, v);
            if (v->strict_noexcept && !m->is_noexcept && !m->nx_defer && user)
                fatal(m->loc, "looser exception specification on overriding virtual function '{}'", signature(m));
            if (v->is_final && !in_runtime())
                fatal(m->loc, "virtual function '{}' overrides final function '{}'", signature(m), signature(v));
        };
        Vec<const StructDef*> others;
        auto collect_others = [&](auto& self, const StructDef* c, int depth) -> void {
            if (depth > 64) return;
            const BaseSpec* prim = nullptr;
            for (const BaseSpec& b : c->bases)
                if (!prim && b.ty->sd->polymorphic && !b.is_virtual) prim = &b;
            for (const BaseSpec& b : c->bases) {
                if (!b.ty->sd->polymorphic) continue;
                if (&b != prim) {
                    if (std::ranges::contains(others, b.ty->sd)) continue;
                    others.push_back(b.ty->sd);
                }
                self(self, b.ty->sd, depth + 1);
            }
        };
        if (user) collect_others(collect_others, sd, 0);
        for (Func* m : sd->methods) {
            if (m->is_ctor || m->is_static) continue;
            bool found = false, secondary = false;
            for (usize i = 0; i < sd->vtable.size(); ++i)
                if (overrides(m, sd->vtable[i])) {
                    check_override(m, sd->vtable[i]);
                    sd->vtable[i] = m;
                    m->vslot = i32(i);
                    m->is_virtual = true;
                    found = true;
                    if (auto* c = contracts_of(m)) [[unlikely]]
                        fatal(toks_[c->at].loc(), "a virtual function cannot have contract specifiers");
                    break;
                }
            for (const StructDef* c : others)
                for (Func* v : c->vtable)
                    if (overrides(m, v)) {
                        check_override(m, v);
                        secondary = true;
                    }
            if (!found && !m->is_virtual && (secondary || (!user && overrides_secondary(overrides_secondary, sd, m, 0))))
                m->is_virtual = true;
            if (!found && m->is_virtual) {
                m->vslot = i32(sd->vtable.size());
                sd->vtable.push_back(m);
            }
        }
        if (!sd->vbases.empty() && cxx() && !in_runtime() && !(sd->tmpl && sd->tmpl->runtime))
            for (const VBase& vb : sd->vbases)
                for (Func* f : vb.ty->sd->vtable) {
                    if (any_of(sd->methods, [&](Func* m) { return overrides(m, f); }))
                        continue;
                    Vec<Func*> rs;
                    for (const BaseSpec& b : sd->bases)
                        if (b.ty->sd != vb.ty->sd && is_base_of(vb.ty, b.ty, nullptr))
                            if (Func* r = final_overrider(b.ty, f); r != f) rs.push_back(r);
                    auto dominates = [&](Func* c) {
                        return std::ranges::all_of(
                            rs, [&](Func* r) {
                                return r->cls->sd == c->cls->sd
                                    || any_of(c->cls->sd->vbases,
                                                           [&](const VBase& v) { return v.ty->sd == r->cls->sd; });
                            });
                    };
                    if (!rs.empty() && none_of(rs, dominates))
                        fatal(peek().loc(), "no unique final overrider for '{}' in '{}'", signature(f),
                              Types::display(st));
                }
        poly_classes_.push_back(st);
        sd->class_id = i32(poly_classes_.size());
        assign_sub_ids(st);
    }
    for (Func* m : sd->methods) {
        if (!m->is_override) continue;
        auto overrides_any = [&](auto& self, const StructDef* c) -> bool {
            for (const BaseSpec& b : c->bases) {
                for (Func* v : b.ty->sd->methods)
                    if (v->is_virtual && overrides(m, v)) return true;
                if (self(self, b.ty->sd)) return true;
            }
            return false;
        };
        if (!overrides_any(overrides_any, sd)) {
            StringView n = interner().name(m->method);
            fatal(m->loc, "'{}' marked 'override' but does not override any member function of a base of '{}'",
                  n, Types::display(st));
        }
    }
    if (sd->polymorphic && !sd->bases.empty() && !in_runtime() && warn_on(Warn::MissingOverride)) [[unlikely]]
        lint_overrides(st);
}

template <class F> static void walk_poly_bases(Type* cls, u32 off, Type* complete, F& f) {
    for (const BaseSpec& b : cls->sd->bases) {
        if (!b.ty->sd->polymorphic) continue;
        u32 o = off + b.offset;
        if (b.is_virtual)
            for (const VBase& v : complete->sd->vbases)
                if (v.ty->sd == b.ty->sd) o = v.offset;
        f(b.ty, o);
        walk_poly_bases(b.ty, o, complete, f);
    }
}

static bool contains_subobject(Type* cls, u32 off, Type* complete, Type* t, u32 at) {
    if (cls->sd == t->sd && off == at) return true;
    bool found = false;
    auto f = [&](Type* x, u32 o) { found |= x->sd == t->sd && o == at; };
    walk_poly_bases(cls, off, complete, f);
    return found;
}

static bool public_contains(Type* cls, u32 off, Type* complete, Type* t, u32 at) {
    if (cls->sd == t->sd && off == at) return true;
    for (const BaseSpec& b : cls->sd->bases) {
        if (!b.ty->sd->polymorphic || !b.is_public) continue;
        u32 o = off + b.offset;
        if (b.is_virtual)
            for (const VBase& v : complete->sd->vbases)
                if (v.ty->sd == b.ty->sd) o = v.offset;
        if (public_contains(b.ty, o, complete, t, at)) return true;
    }
    return false;
}

static Vec<Pair<Type*, u32>> poly_subobjects(Type* c) {
    Vec<Pair<Type*, u32>> out{{c, 0}};
    auto f = [&](Type* x, u32 o) {
        for (auto& [t, a] : out)
            if (t->sd == x->sd && a == o) return;
        out.push_back({x, o});
    };
    walk_poly_bases(c, 0, c, f);
    return out;
}

void Parser::assign_sub_ids(Type* c) {
    StructDef* sd = c->sd;
    int poly_bases = 0;
    bool inherited = false;
    for (const BaseSpec& b : sd->bases)
        if (b.ty->sd->polymorphic) ++poly_bases, inherited |= b.ty->sd->poly_repeat;
    if (poly_bases < 2 && !inherited) return;
    Vec<Pair<Type*, u32>> subs = poly_subobjects(c);
    Vec<u32> words;
    for (auto& [t, at] : subs) {
        if (t->sd == sd) continue;
        u32 o = 0;
        is_base_of(t, c, &o);
        u32 w = at + t->sd->cid_offset;
        if (o != at && !std::ranges::contains(words, w)) words.push_back(w);
    }
    if (words.empty()) return;
    sd->poly_repeat = true;
    for (u32 w : words) sub_ids_.push_back({c, w, -i32(sub_ids_.size()) - 2});
}

i32 Parser::word_class_id(Type* cls, u32 word) {
    if (cls->sd->poly_repeat)
        for (const SubId& s : sub_ids_)
            if (s.cls->sd == cls->sd && s.word == word) return s.id;
    return cls->sd->class_id;
}

void Parser::class_views(Type* c, Type* t, Vec<Pair<i32, u32>>& out) {
    u32 o = 0;
    if (c->sd == t->sd || is_base_of(t, c, &o))
        if (word_class_id(c, o + t->sd->cid_offset) == c->sd->class_id) out.push_back({c->sd->class_id, o});
    Vec<Pair<Type*, u32>> subs = poly_subobjects(c);
    for (const SubId& s : sub_ids_) {
        if (s.cls->sd != c->sd || s.word < t->sd->cid_offset) continue;
        u32 at = s.word - t->sd->cid_offset;
        for (auto& [x, xo] : subs)
            if (x->sd == t->sd && xo == at) out.push_back({s.id, at});
    }
}

Func* Parser::subobject_overrider(Type* c, u32 s, Func* f, u32* at) {
    Vec<Pair<Type*, u32>> subs = poly_subobjects(c);
    Func* best = nullptr;
    Type* bt = nullptr;
    u32 bo = 0;
    for (auto& [x, o] : subs) {
        Func* m = nullptr;
        if (x->sd == f->cls->sd && o == s) m = f;
        else
            for (Func* k : x->sd->methods)
                if (overrides(k, f)) {
                    m = k;
                    break;
                }
        if (!m || !contains_subobject(x, o, c, f->cls, s)) continue;
        if (!best || contains_subobject(x, o, c, bt, bo)) best = m, bt = x, bo = o;
    }
    *at = bo;
    return best ? best : f;
}

bool Parser::subobject_downcast(Type* c, Type* from, u32 s, Type* target, u32* at) {
    if (!target) return *at = 0, true;
    Vec<Pair<Type*, u32>> subs = poly_subobjects(c);
    usize found = 0;
    u32 fo = 0;
    for (auto& [x, o] : subs)
        if (x->sd == target->sd && contains_subobject(x, o, c, from, s)) ++found, fo = o;
    if (found == 1 && public_contains(target, fo, c, from, s)) return *at = fo, true;
    *at = 0;
    return base_subobjects(target, c) == 1 && public_base(target, c)
        && (from->sd == c->sd || public_contains(c, 0, c, from, s))
        && is_base_of(target, c, at);
}

Expr* Parser::store_class_id(Type* cls, Expr* obj) {
    if (!cls->sd->polymorphic) return nullptr;
    if (!cls->sd->has_objects) cls->sd->has_objects = true, object_classes_.push_back(cls->sd);
    Expr* r = assign(member(obj, cls->sd->cid_offset, int_type), int_lit(word_class_id(cls, cls->sd->cid_offset), int_type));
    Vec<u32> offs;
    collect_cid_offsets(cls, 0, offs);
    for (u32 o : offs)
        if (o != cls->sd->cid_offset)
            r = comma(r, assign(member(obj, o, int_type), int_lit(word_class_id(cls, o), int_type)));
    for (const VBase& v : cls->sd->vbases) {
        if (!v.ty->sd->polymorphic) continue;
        Vec<u32> vo{v.ty->sd->cid_offset};
        collect_cid_offsets(v.ty, 0, vo);
        for (u32 o : vo) {
            r = comma(r, assign(member(vbase_lvalue(obj, v), o, int_type), int_lit(word_class_id(cls, v.offset + o), int_type)));
            Expr* at = bin(ExprKind::Sub, long_type, cast(addr_of(vbase_lvalue(obj, v)), long_type), cast(addr_of(obj), long_type));
            r = comma(r, assign(member(vbase_lvalue(obj, v), o + 4, int_type), cast(bin(ExprKind::Add, long_type, at, int_lit(o, long_type)), int_type)));
        }
    }
    return r;
}

#if FTLC_CUDA
static constexpr int base_bit = target_ptr_size == 8 ? 62 : 0;

Expr* Parser::tag_this(Expr* self, Expr* sub) {
    Expr* tag = bin(ExprKind::Shl, long_type, cast(sub, long_type), int_lit(base_bit, int_type));
    return cast(bin(ExprKind::BitOr, long_type, cast(self, long_type), tag), self->ty);
}

Var* Parser::untag_this(Vec<Stmt*>& out, SrcLoc loc) {
    Var* sub = new_temp(int_type, loc);
    constexpr i64 tag = i64{1} << base_bit;
    auto masked = [&](i64 mask) {
        return bin(ExprKind::BitAnd, long_type, cast(var_ref(this_var_, loc), long_type), int_lit(mask, long_type));
    };
    Expr* tagged = bin(ExprKind::Ne, int_type, masked(tag), int_lit(0, long_type));
    out.push_back(expr_stmt(assign(var_ref(sub, loc), tagged), loc));
    Expr* self = cast(masked(~tag), this_var_->ty);
    out.push_back(expr_stmt(bin(ExprKind::Assign, this_var_->ty, var_ref(this_var_, loc), self), loc));
    return sub;
#else
Var* Parser::vb_skip_flag_var() {
    if (!vb_skip_flag_var_) {
        vb_skip_flag_var_ = new_global("__ftl_vb_sub", int_type);
        vb_skip_flag_var_->tls = true;
    }
    return vb_skip_flag_var_;
#endif
}

#if FTLC_CUDA
Expr* Parser::as_subobject(Type* base, Expr* call, Expr* sub) {
#else
Expr* Parser::as_subobject(Type* base, Expr* call) {
#endif
    if (!call || !base->is_struct() || base->sd->vbases.empty()) return call;
#if FTLC_CUDA
    Expr* c = call;
    while (c->kind == ExprKind::Comma) c = c->b;
    if (c->kind == ExprKind::Call && c->fn && c->fn->cls && c->fn->cls->is_struct() && c->fn->cls->sd == base->sd
        && (c->fn->is_ctor || c->fn->method == S_dtor))
        c->args()[0] = tag_this(c->args()[0], sub ? sub : int_lit(1, int_type));
#else
    Expr** tail = &call;
    Expr* prev = nullptr;
    while ((*tail)->kind == ExprKind::Comma) prev = (*tail)->a, tail = &(*tail)->b;
    Expr* c = *tail;
    if (c->kind != ExprKind::Call || !c->fn || !c->fn->cls || !c->fn->cls->is_struct() || c->fn->cls->sd != base->sd
        || !(c->fn->is_ctor || c->fn->method == S_dtor))
        return call;
    Var* flag = vb_skip_flag_var();
    if (prev && prev->kind == ExprKind::Assign && prev->a->kind == ExprKind::Var && prev->a->var == flag) return call;
    Expr* pre = nullptr;
    for (Expr*& a : c->args()) a = bind_once(a, pre, c->loc);
    *tail = comma(pre, comma(assign(var_ref(flag, {}), int_lit(1, int_type)), c));
#endif
    return call;
}

Expr* Parser::vbase_init(Type* cls, Expr* self, const Vec<Pair<Type*, Vec<Expr*>>>* inits, SrcLoc loc,
                          bool as_sub, const Function<void(const VBase&)>& built) {
    if (cls->sd->vbases.empty()) return nullptr;
#if FTLC_CUDA
    Expr* known = nullptr;
    Var* sub = exchange(ctor_sub_, nullptr);
    if (!sub) sub = new_temp(int_type, loc), known = assign(var_ref(sub, loc), int_lit(as_sub, int_type));
#else
    Var* sub = new_temp(int_type, loc);
#endif
    vb_entry_ = sub;
#if FTLC_CUDA
#else
    if (as_sub) return assign(var_ref(sub, loc), int_lit(1, int_type));
    Expr* read = comma(
        assign(var_ref(sub, loc), var_ref(vb_skip_flag_var(), loc)),
        assign(var_ref(vb_skip_flag_var(), loc), int_lit(0, int_type))
    );
#endif
#if FTLC_CUDA
    if (as_sub || (cxx() && cls->sd->polymorphic && first_pure(cls))) return known;
#else
    if (cxx() && cls->sd->polymorphic && first_pure(cls)) return read;
#endif
    Expr* most = fill_vbptrs(cls, self, self, cls);
    for (const VBase& v : cls->sd->vbases) {
        Vec<Expr*> args;
        bool named = false;
        if (inits)
            for (auto& [t, a] : *inits)
                if (t && t->sd == v.ty->sd) args = a, named = true;
        Override sv(vb_sub_cls_, v.ty->sd->vbases.empty() ? nullptr : v.ty);
        Expr* c = args.size() == 1 && args[0]->kind == ExprKind::InitList
            ? list_init(v.ty, member(self, v.offset, v.ty), args[0], loc)
            : construct(v.ty, member(self, v.offset, v.ty), args, loc);
        if (c && named && args.empty() && v.ty->sd->vbases.empty() && value_init_zeroes(v.ty))
            c = comma(zero_bytes(member(self, v.offset, v.ty), loc), c);
        if (!c && !args.empty()) {
            Expr* list = paren_args(args, loc);
            c = bin(ExprKind::Assign, v.ty, member(self, v.offset, v.ty), check_init(v.ty, list));
        }
        most = comma(most, as_subobject(v.ty, c));
        for (auto& [sd, ts] : vbase_temps_)
            if (sd == v.ty->sd) {
                usize mark = temps_.size();
                temps_.insert(temps_.end(), ts.begin(), ts.end());
                most = comma(most, flush_temps(mark));
                ts.clear();
            }
        if (built) built(v);
    }
#if FTLC_CUDA
    return comma(known, when(bin(ExprKind::Eq, int_type, var_ref(sub, loc), int_lit(0, int_type)), most, loc));
#else
    return comma(read, when(bin(ExprKind::Eq, int_type, var_ref(sub, loc), int_lit(0, int_type)), most, loc));
#endif
}

Expr* Parser::fill_vbptrs(Type* sub, Expr* sub_obj, Expr* complete_obj, Type* complete) {
    Expr* seq = nullptr;
    for (const VBase& v : sub->sd->vbases) {
        u32 at = 0;
        for (const VBase& c : complete->sd->vbases)
            if (c.ty->sd == v.ty->sd) at = c.offset;
        seq = comma(seq, assign(member(sub_obj, v.ptr_offset, ptr(v.ty)), addr_of(member(complete_obj, at, v.ty))));
    }
    for (const BaseSpec& b : sub->sd->bases)
        if (!b.is_virtual && !b.ty->sd->vbases.empty())
            seq = comma(seq, fill_vbptrs(b.ty, member(sub_obj, b.offset, b.ty), complete_obj, complete));
    if (sub == complete)
        for (const VBase& v : complete->sd->vbases)
            if (!v.ty->sd->vbases.empty())
                seq = comma(seq, fill_vbptrs(v.ty, member(complete_obj, v.offset, v.ty), complete_obj, complete));
    return seq;
}

void Parser::collect_cid_offsets(Type* cls, u32 base, Vec<u32>& out) {
    for (const BaseSpec& b : cls->sd->bases)
        if (b.ty->sd->polymorphic && !b.is_virtual) {
            u32 o = base + b.offset + b.ty->sd->cid_offset;
            if (!std::ranges::contains(out, o)) out.push_back(o);
            collect_cid_offsets(b.ty, base + b.offset, out);
        }
}

bool Parser::may_declare_method(StructDef* sd, u32 name) {
    if (sd->methods.empty()) return false;
    auto bit = [](u32 sym) { return u64{1} << (sym * 0x9e3779b9u >> 26); };
    StructDef::MethodNames& names = sd->method_names;
    if (usize n = sd->methods.size(); names.count != n || names.last != sd->methods[n - 1]) {
        names = {0, n, sd->methods[n - 1]};
        for (Func* m : sd->methods) names.bits |= bit(m->method);
    }
    return names.bits & bit(name);
}

Func* Parser::final_overrider(Type* c, Func* f) {
    if (c->sd == f->cls->sd)
        return f->vslot >= 0 && f->vslot < i32(c->sd->vtable.size()) ? c->sd->vtable[f->vslot] : f;
    if (may_declare_method(c->sd, f->method))
        for (Func* m : c->sd->methods)
            if (m->method == f->method && overrides(m, f)) return m;
    Func* best = nullptr;
    for (const BaseSpec& b : c->sd->bases)
        if (b.ty->sd == f->cls->sd || is_base_of(f->cls, b.ty, nullptr)) {
            Func* r = final_overrider(b.ty, f);
            if (!best || (best->cls->sd != r->cls->sd && is_base_of(best->cls, r->cls, nullptr))) best = r;
        }
    return best ? best : f;
}

Expr* Parser::base_subobject(Expr* obj, const BaseSpec& b) { return member(obj, b.offset, b.ty); }

Expr* Parser::array_helper_call(Expr* arr, bool destroy_it, SrcLoc loc) {
    Type* et = arr->ty;
    i64 n = 1;
    for (; et->kind == TypeKind::Array; et = et->base) n *= et->count;
    if (!cxx() || n <= 64 || !et->is_struct()) return nullptr;
    return call(array_helper(et, destroy_it), {un(ExprKind::Cast, ptr(et), addr_of(arr)), int_lit(n, long_type)}, loc);
}

Expr* Parser::element_full_expr(Expr* e, usize mark) {
    if (cxx() && fn_ && temps_.size() > mark)
        if (Expr* t = flush_inner_temps(mark)) return comma(e, t);
    return e;
}

Expr* Parser::default_construct_elements(Expr* arr, bool track, SrcLoc loc) {
    Type* et = arr->ty;
    i64 n = 1;
    while (et->kind == TypeKind::Array) n *= et->count, et = et->base;
    if (!et->is_struct() || !needs_construction(et) || n <= 0) return nullptr;
    if (zero_default_ctor(et)) return zero_bytes(arr, loc);
    if (n > 64 && cxx())
        return call(array_helper(et, false), {cast(addr_of(arr), ptr(et)), int_lit(n, long_type)}, loc);
    auto elem = [&](i64 i) {
        if (arr->ty->base == et) return index(arr, int_lit(i, long_type), loc);
        return deref(binary(ExprKind::Add, cast(addr_of(arr), ptr(et)), int_lit(i, long_type), loc), loc);
    };
    Expr* seq = nullptr;
    usize elems_mark = live_.size();
    for (i64 i = 0; i < n; ++i) {
        Vec<Expr*> none;
        if (i && track) track_constructed(seq, elem(i - 1), et, loc);
        usize tm = temps_.size();
        seq = comma(seq, element_full_expr(construct(et, elem(i), none, loc), tm));
    }
    live_.resize(elems_mark);
    return seq;
}

Expr* Parser::pin_address(Expr*& e, Type* t, SrcLoc loc) {
    Var* p = new_temp(ptr(t), loc);
    Expr* set = assign(var_ref(p, loc), addr_of(e));
    e = un(ExprKind::Deref, t, var_ref(p, loc));
    return set;
}

Expr* Parser::implicit_init(Type* cls, Expr* obj, SrcLoc loc) {
    bool as_sub = vb_sub_cls_ == cls && cls->is_struct();
    vb_sub_cls_ = nullptr;
    Expr* seq = nullptr;
    if (!cls->sd->vbases.empty() && !is_pure(obj)) seq = pin_address(obj, cls, loc);
    usize live_mark = live_.size();
    Expr* vb_ptrs = nullptr;
    Expr* vi = vbase_init(cls, obj, nullptr, loc, as_sub, [&](const VBase& v) {
        usize n = live_.size();
        track_constructed(vb_ptrs, member(obj, v.offset, v.ty), v.ty, loc, true);
        if (live_.size() > n) live_.back().vb_cond = vb_entry_;
    });
    seq = comma(seq, comma(vb_ptrs, vi));
    for (const BaseSpec& b : cls->sd->bases) {
        if (b.is_virtual) continue;
        Vec<Expr*> none;
        Override base(implicit_base_, b.ty);
        seq = comma(seq, as_subobject(b.ty, construct_subobject(b.ty, base_subobject(obj, b), none, loc)));
        track_constructed(seq, base_subobject(obj, b), b.ty, loc, true);
    }
    seq = comma(seq, store_class_id(cls, obj));
    struct Untrack {
        Parser& p;
        usize mark;
        ~Untrack() { p.live_.resize(mark); }
    } untrack{*this, live_mark};
    init_fields(cls, obj, seq, loc, nullptr);
    return seq;
}

bool Parser::init_fields(Type* cls, Expr* obj, Expr*& seq, SrcLoc loc, Vec<Expr*>* lib_args) {
    const Field* prev = nullptr;
    for (const Field& f : cls->sd->fields) {
        Expr* m = member(obj, f);
        if (prev && !prev->variant && prev->ty->kind != TypeKind::Ref)
            track_constructed(seq, member(obj, *prev), prev->ty, loc);
        prev = &f;
        if (lib_args && f.name == S___base) {
            Vec<Expr*>& args = *lib_args;
            Expr* c = args.size() == 1 && args[0]->kind == ExprKind::InitList ? assign(m, args[0])
                : f.ty->is_vector()     ? vector_into(m, args, loc)
                : args.size() >= 2      ? string_ctor_n(m, args, loc)
                                        : assign(m, args[0]);
            if (!c) return false;
            seq = comma(seq, c);
            continue;
        }
        usize tm = temps_.size();
        struct Flush {
            Parser& p;
            usize tm;
            Expr*& seq;
            ~Flush() {
                if (p.temps_.size() > tm && p.fn_)
                    if (Expr* t = p.flush_inner_temps(tm)) seq = p.comma(seq, t);
            }
        } flush{*this, tm, seq};
        if (Expr* fi = f.uses_this && fn_ ? field_init_on(f, cls, obj, seq, loc) : field_init(f, cls)) {
            seq = comma(seq, init_member(m, fi, loc));
        } else if (f.variant) {
        } else if (f.ty->is_class()) {
            Vec<Expr*> none;
            seq = comma(seq, construct(f.ty, m, none, loc));
        } else if (f.ty->kind == TypeKind::Array) {
            if (Expr* c = default_construct_elements(m, true, loc)) seq = comma(seq, c);
        }
    }
    return true;
}

Expr* Parser::init_member(Expr* m, Expr* init, SrcLoc loc) {
    if (m->ty->kind == TypeKind::Ref) {
        if (init->kind == ExprKind::InitList && init->args().size() == 1) init = init->args()[0];
        if (m->ty->base->kind == TypeKind::Func) return bin(ExprKind::Assign, m->ty, m, addr_of(bind_fn_ref(init, m->ty)));
        return bin(ExprKind::Assign, m->ty, m, bind_reference(m->ty, init));
    }
    if (m->ty->is_owning() && init->kind != ExprKind::InitList) check_owning_init(m->ty, init, OwnInit::Copy);
    if (init->kind == ExprKind::InitList && init->args().size() == 1 && init->args()[0]->kind == ExprKind::Str
        && m->ty->kind == TypeKind::Array && m->ty->base->is_integer())
        init = init->args()[0];
    init = wide_string_elements(m->ty, init);
    if (init->kind == ExprKind::Str && m->ty->kind == TypeKind::Array && m->ty->base->size == 1 && m->ty->count > 0) {
        const String& text = lx_.strings[init->ival];
        if (cxx()) check_init(m->ty, init);
        Expr* l = mk(ExprKind::InitList, m->ty, loc);
        for (i64 k = 0; k < m->ty->count; ++k)
            l->args().push_back(
                int_lit(usize(k) < text.size() ? text[k] : 0, m->ty->base, loc)
            );
        return bin(ExprKind::Assign, m->ty, m, l);
    }
    if (init->kind == ExprKind::InitList) {
        if (m->ty->is_class()) return list_init(m->ty, m, init, loc);
        if (m->ty->kind == TypeKind::Array) return init_array(m, m->ty, init, loc, !in_runtime(), init->lv_comma);
        if (m->ty->is_string() && init->args().size() > 1 && char_list(init)) return assign(m, string_from_list(init, loc));
        if (m->ty->is_string() && init->args().size() == 1) return assign(m, init->args()[0]);
        if (m->ty->is_string() && init->args().empty()) return nullptr;
        if (m->ty->is_string() && init->args().size() == 2)
            return string_ctor2(m, init->args()[0], init->args()[1], loc);
    }
    if (cxx() && m->ty->is_struct() && (needs_construction(m->ty) || full_dtor(m->ty))) {
        if (Expr* e = elide_into(m, init)) return e;
        Vec<Expr*> one{init};
        if (Expr* c = construct(m->ty, m, one, loc, InitKind::Copy)) return c;
    }
    return copy_owning(m, init, loc, true);
}

bool Parser::outranked_ctor(Func* m) {
    for (Func* o : m->cls->sd->methods)
        if (o != m && o->req_pos && o->is_ctor && o->ty->params.size() == o->hidden && constraint_cmp(o, m) > 0) return true;
    return false;
}

static bool declares_ctor(Type* cls) {
    return (cls->sd->sm.constraint & SmCtor)
        || any_of(cls->sd->methods, [](const Func* f) { return f->is_ctor; })
        || any_of(cls->sd->member_templates, &TemplateDef::is_ctor);
}

bool Parser::value_init_zeroes(Type* cls) {
    if (!cls->is_struct() || !cls->sd || cls->empty_class()) return false;
    for (Func* m : cls->sd->methods)
        if (m->is_ctor && m->ty->params.size() == m->hidden && !outranked_ctor(m)) return m->defaulted && !default_inits_all(cls, 0);
    return !declares_ctor(cls) && !default_inits_all(cls, 0);
}

bool Parser::default_inits_all(Type* cls, int depth) {
    if (cls->is_owning()) return true;
    if (!cls->is_struct() || !cls->sd || cls->sd->is_union || depth > 8) return false;
    for (Func* m : cls->sd->methods)
        if (m->is_ctor && m->ty->params.size() == m->hidden && !m->defaulted && !outranked_ctor(m)) return false;
    for (const BaseSpec& b : cls->sd->bases)
        if (!default_inits_all(b.ty, depth + 1)) return false;
    for (const Field& f : cls->sd->fields)
        if (!f.init && !f.init_pos && (f.variant || f.bit_width || !default_inits_all(f.ty, depth + 1))) return false;
    return true;
}

bool Parser::zero_default_ctor(Type* cls, int depth) {
    if (cls->is_owning()) return true;
    if (!cxx() || !cls->is_struct() || !cls->sd || !cls->sd->complete || cls->sd->is_union || cls->sd->polymorphic
        || !cls->sd->vbases.empty() || cls->sd->lib_base || cls->sd->is_closure || depth > 8
        || deleted_default_ctors_.contains(cls->sd))
        return false;
    bool declared = false, dflt = false;
    for (Func* m : cls->sd->methods) {
        if (!m->is_ctor || m->implicit) continue;
        declared = true;
        if (m->defaulted && m->ty->params.size() == m->hidden && m->access) return false;
        dflt |= m->defaulted && m->ty->params.size() == m->hidden;
        if (m->defaulted) continue;
        if (m->defaults_from(0)) return false;
    }
    if (declared && !dflt) return false;
    if (any_of(cls->sd->member_templates, &TemplateDef::is_ctor)) return false;
    for (const BaseSpec& b : cls->sd->bases)
        if (b.is_virtual || !zero_default_ctor(b.ty, depth + 1)) return false;
    auto zero = [](auto& self, const Expr* e) -> bool {
        switch (e->kind) {
            case ExprKind::Int: return e->ival == 0;
            case ExprKind::Float: return std::bit_cast<u64>(e->fval) == 0;
            case ExprKind::Cast: return e->ty->is_scalar() && self(self, e->a);
            default: return false;
        }
    };
    for (const Field& f : cls->sd->fields) {
        if (f.variant || f.bit_width || f.uses_this || f.ty->kind == TypeKind::Ref || f.is_const) return false;
        Type* t = f.ty->elem();
        if (f.init_pos && !f.init) return false;
        if (f.init) {
            if (!t->is_scalar()) return false;
            if (f.init->kind == ExprKind::InitList) {
                for (const Expr* a : f.init->args())
                    if (a->kind == ExprKind::InitList || !zero(zero, a)) return false;
            } else if (f.ty->kind == TypeKind::Array || !zero(zero, f.init)) {
                return false;
            }
        } else if (t->is_scalar() || !zero_default_ctor(t, depth + 1)) {
            return false;
        }
    }
    return true;
}

bool Parser::padding_free(Type* t, int depth) {
    t = t->elem();
    if (t->bitw || (t->kind == TypeKind::Double && t->size > 8)) return false;
    if (!t->is_struct()) return t->is_scalar();
    if (!t->sd || !t->sd->complete || t->sd->is_union || t->sd->polymorphic || !t->sd->vbases.empty() || depth > 8)
        return false;
    Vec<Pair<u32, Type*>> parts;
    for (const BaseSpec& b : t->sd->bases) parts.push_back({b.offset, b.ty});
    for (const Field& f : t->sd->fields) {
        if (f.variant || f.in_union || f.bit_width || f.zero_size || f.ty->kind == TypeKind::Ref) return false;
        parts.push_back({f.offset, f.ty});
    }
    sort(parts, [](const auto& a, const auto& b) { return a.first < b.first; });
    u64 at = 0;
    for (auto& [off, pt] : parts) {
        if (off != at || !padding_free(pt, depth + 1)) return false;
        at = off + pt->size;
    }
    return at == t->size;
}

bool Parser::writes_whole(Type* t, u64 count, const Vec<Expr*>& args) {
    t = unqual(t);
    if (args.empty() || !padding_free(t)) return false;
    usize i = 0;
    auto part = [&](Type* ft) {
        Expr* a = i < args.size() ? args[i++] : nullptr;
        return a && a->kind != ExprKind::InitList && a->kind != ExprKind::Desig
            && (ft->is_scalar() ? a->ty->is_scalar() : same_type(unqual(a->ty), unqual(ft)));
    };
    if (!count && t->kind == TypeKind::Array) return writes_whole(t->base, t->count, args);
    if (!count && args.size() == 1 && part(t)) return true;
    if (!count && (i = 0, !t->is_struct() || !t->sd->bases.empty())) return false;
    if ((count ? count : t->sd->fields.size()) != args.size()) return false;
    for (usize k = 0; k < args.size(); ++k)
        if (!part(count ? t : t->sd->fields[k].ty)) return false;
    return true;
}

Expr* Parser::zero_bytes(Expr* obj, SrcLoc loc) {
    return rt_call(
        "memset",
        {cast(addr_of(obj), ptr(void_type)), int_lit(0, int_type), int_lit(obj->ty->size, long_type)}, loc
    );
}

Expr* Parser::value_construct(Type* cls, Expr* obj, SrcLoc loc) {
    Expr* pre = nullptr;
    if (value_init_zeroes(cls)) {
        if (!(obj->is_lvalue() && is_pure(obj))) {
            Var* p = new_temp(ptr(cls), loc);
            pre = assign(var_ref(p, loc), addr_of(obj));
            obj = deref(var_ref(p, loc), loc);
        }
        pre = comma(pre, zero_bytes(obj, loc));
    }
    Vec<Expr*> none;
    Expr* c = construct(cls, obj, none, loc);
    return c ? comma(pre, c) : nullptr;
}

Expr* Parser::value_construct_elems(Type* cls, Expr* first, i64 n, SrcLoc loc) {
    Expr* c = call(array_helper(cls, false), {first, int_lit(n, long_type)}, loc);
    if (!value_init_zeroes(cls)) return c;
    Expr* z = rt_call(
        "memset", {cast(first, ptr(void_type)), int_lit(0, int_type), int_lit(n * cls->size, long_type)}, loc
    );
    return comma(z, c);
}

bool Parser::has_user_ctor(Type* cls) {
    if (!cls->is_struct()) return false;
    if (declares_ctor(cls)) return true;
    if (Type* ib = cls->sd->inherit_ctors; ib && ib->sd != cls->sd && (ib->is_owning() || has_user_ctor(ib)))
        return true;
    for (Type* ib : cls->sd->inherit_more)
        if (has_user_ctor(ib)) return true;
    return false;
}

bool Parser::needs_construction(Type* cls) {
    if (!cls->is_struct()) return false;
    StructDef* sd = cls->sd;
    if (u8 m = __atomic_load_n(&sd->nc_memo, __ATOMIC_RELAXED)) return m == 2;
    static thread_local bool unsure = false;
    if (has_user_ctor(cls) || sd->polymorphic) {
        if (sd->complete && !sd->lazy) __atomic_store_n(&sd->nc_memo, u8(2), __ATOMIC_RELAXED);
        else unsure = true;
        return true;
    }
    static thread_local u32 nesting = 0;
    if (nesting > 1000) return unsure = true, false;
    ++nesting;
    bool outer_unsure = exchange(unsure, !sd->complete || sd->lazy);
    bool needs = any_of(cls->sd->bases, [&](const BaseSpec& b) { return needs_construction(b.ty); })
        || any_of(cls->sd->fields, [&](const Field& f) {
               return f.init || f.init_pos || (!f.variant && needs_construction(f.ty))
                   || (f.ty->kind == TypeKind::Array && needs_construction(f.ty->elem()));
           });
    --nesting;
    if (!unsure) __atomic_store_n(&sd->nc_memo, u8(needs ? 2 : 1), __ATOMIC_RELAXED);
    unsure |= outer_unsure;
    return needs;
}

static bool init_list_tmpl(const TemplateDecl* td) {
    return td && (td->runtime || !td->ns) && interner().name(td->name) == "initializer_list";
}
bool Parser::is_init_list(Type* t) { return t->kind == TypeKind::Struct && init_list_tmpl(t->sd->tmpl); }

Expr* Parser::make_init_list(Type* il_ty, Expr* list, SrcLoc loc) {
    Type* et = il_ty->sd->bindings.at(0).second.ty;
    i64 n = i64(list->args().size());
    Var* arr = new_temp(array(et, n ? n : 1), loc);
    Expr* seq = nullptr;
    bool dtor = cxx() && elem_needs_dtor(et);
    usize elems_mark = live_.size(), il_mark = il_elems_.size();
    usize first_call = exc_calls_.size();
    if (exc_active_ && dtor) {
        Vec<Expr*> cs;
        calls_in(list, cs);
        for (usize k = exc_calls_.size(), lo = fn_exc_from(0); k-- > lo;)
            if (std::ranges::contains(cs, exc_calls_[k].call)) first_call = k;
    }
    Vec<usize> starts = dtor ? elem_temp_starts(list->args()) : Vec<usize>{};
    for (i64 i = 0; i < n; ++i) {
        Expr* el = index(var_ref(arr, loc), int_lit(i, long_type), loc);
        Expr* a = list->args()[i];
        if (i && dtor) track_constructed(seq, index(var_ref(arr, loc), int_lit(i - 1, long_type), loc), et, loc);
        if (dtor && et->is_class() && !is_init_list(et)
            && (a->kind == ExprKind::InitList || !a->ty->is_struct()
                || (a->ty->sd != et->sd && !is_base_of(et, a->ty, nullptr)))) {
            if (i && live_.size() > elems_mark) add_elem_cleanup(a, elems_mark);
            seq = comma(seq, build_before_later_temps(starts[usize(i) + 1], starts, [&] {
                if (a->kind == ExprKind::InitList) return list_init(et, el, a, loc, InitKind::CopyList);
                Vec<Expr*> ca{a};
                Expr* c = construct(et, el, ca, loc, in_runtime() ? InitKind::Direct : InitKind::Copy);
                if (!c) cannot_convert(a->loc, a->ty, et);
                return c;
            }));
            continue;
        }
        if (et->is_struct() && a->kind == ExprKind::InitList && is_init_list(et)) {
            seq = comma(seq, bin(ExprKind::Assign, et, el, make_init_list(et, a, loc)));
            il_nested_.push_back({arr, last_il_array_});
        } else if ((is_i128(et) || is_sf(et)) && a->kind != ExprKind::InitList && !is_i128(a->ty) && !same_sf(a->ty, et)) {
            brace_narrowing(a, et);
            seq = comma(seq, assign(el, a));
        } else if (et->is_class()) {
            if (a->kind == ExprKind::InitList) {
                seq = comma(seq, list_init(et, el, a, loc, InitKind::CopyList));
            } else if (!a->ty->is_struct() || (a->ty->sd != et->sd && !is_base_of(et, a->ty, nullptr))) {
                Vec<Expr*> ca{a};
                Expr* c = construct(et, el, ca, loc, in_runtime() ? InitKind::Direct : InitKind::Copy);
                if (!c) cannot_convert(a->loc, a->ty, et);
                seq = comma(seq, c);
            } else if (Expr* m = elide_into(el, a)) {
                if (i && dtor && live_.size() > elems_mark) add_elem_cleanup(a, elems_mark);
                seq = comma(seq, m);
                if (exc_active_ && dtor) il_elems_.push_back({arr, a->b->var, i, first_call});
            } else {
                seq = comma(seq, copy_into(el, a, loc, true));
            }
        } else {
            if (et->is_arith()) brace_narrowing(a, et);
            else if (et->is_owning() && !in_runtime()) check_owning_init(et, a, OwnInit::Copy);
            seq = comma(seq, assign(el, a));
        }
    }
    live_.resize(elems_mark);
    for (usize e = il_mark; e < il_elems_.size(); ++e)
        if (il_elems_[e].arr == arr) il_elems_[e].calls_to = exc_calls_.size();
    if (dtor && n) temps_.push_back(arr);
    last_il_array_ = arr;
    Var* il = new_temp(il_ty, loc);
    seq = comma(seq, assign(member(var_ref(il, loc), 0, ptr(et)), decay(var_ref(arr, loc))));
    seq = comma(seq, assign(member(var_ref(il, loc), 8, long_type), int_lit(n, long_type)));
    return comma(seq, var_ref(il, loc));
}

Expr* Parser::no_explicit_ctor(Expr* c, Type* cls, SrcLoc loc) {
    if (c && last_ctor_ && last_ctor_->is_explicit && cxx()
        && !(last_ctor_->cls && last_ctor_->cls->is_struct() && cls->is_struct() && last_ctor_->cls->sd != cls->sd
             && !(cls->sd->inherit_ctors && is_base_of(last_ctor_->cls, cls, nullptr))))
        fatal(loc, "converting to '{}' from initializer list would use explicit constructor", Types::display(cls));
    return c;
}

void Parser::no_explicit_default(Type* cls, SrcLoc loc) {
    if (!cxx() || !cls->is_struct() || !cls->sd || (in_runtime() && !cls->sd->user_class)) return;
    if (cls->sd->lazy) complete_lazy(cls);
    for (Func* m : cls->sd->methods)
        if (m->is_ctor && m->is_explicit && m->defaults_from(0))
            fatal(loc, "converting to '{}' from initializer list would use explicit constructor", Types::display(cls));
}

Type* Parser::template_list_param(TemplateDef* td, Expr* list) {
    Vec<TArg> out;
    Vec<Expr*> a{list};
    if (!td->is_ctor || !softly([&] { return deduce(td, a, out); }) || !td->pattern
        || td->pattern->kind != TypeKind::Func || td->pattern->params.empty())
        return nullptr;
    Type* p = td->pattern->params[0];
    if (p->kind == TypeKind::Ref) {
        if (!p->rref && !p->copy_in && !((p->pcv | p->base->cv) & Type::cv_const)) return nullptr;
        p = p->base;
    }
    p = Types::unqual(p);
    if (is_init_list(p)) return p;
    if (p->kind != TypeKind::Dep || !init_list_tmpl(p->tmpl)) return nullptr;
    Func* f = nullptr;
    if (td->runtime || !softly([&] { return (f = instantiate_func(td, out)) != nullptr; }, true)
        || f->ty->params.size() <= f->hidden)
        return p;
    Type* made = Types::unqual(unref(f->ty->params[f->hidden]));
    return is_init_list(made) ? made : p;
}

Expr* Parser::list_init(Type* cls, Expr* obj, Expr* list, SrcLoc loc, InitKind k) {
    complete_lazy(cls);
    bool copy = k == InitKind::CopyList;
    auto nc_lref = [](const Type* p) {
        return p->kind == TypeKind::Ref && !p->rref && !p->copy_in && !((p->pcv | p->base->cv) & Type::cv_const);
    };
    if (is_init_list(cls)) return bin(ExprKind::Assign, cls, obj, make_init_list(cls, list, loc));
    if (is_function_wrapper(cls)) return construct(cls, obj, list->args(), loc);
    bool default_ctor
        = any_of(cls->sd->methods, [](Func* m) { return m->is_ctor && m->defaults_from(0); });
    auto no_default = [&](Type* t) {
        if (!t->is_struct() || !t->sd || !has_user_ctor(t)) return false;
        for (Func* m : t->sd->methods)
            if (m->is_ctor
                && (m->defaults_from(0)
                    || (m->ty->params.size() > m->hidden && is_init_list(unref(m->ty->params[m->hidden]))
                        && m->defaults_from(1))))
                return false;
        return none_of(t->sd->member_templates, [](TemplateDef* d) { return d->is_ctor; });
    };
    auto lvalue_of = [](const Expr* a) {
        Type* r = Types::ref(a->ty);
        if (a->kind == ExprKind::Str) r->pcv |= Type::cv_const;
        return r;
    };
    auto elems_fit = [&](Type* p, int* worst) {
        bool viable = true;
        if (Type* et = p->sd->bindings.at(0).second.ty; !et->is_struct() || et->sd)
            for (Expr* a : list->args()) {
                viable = viable
                    && !(a->ty && a->ty->is_struct() && a->ty->sd && a->kind != ExprKind::InitList
                         && !(et->is_struct() && et->sd == a->ty->sd) && !is_init_list(a->ty)
                         && !probe_convertible(a->ty, et))
                    && !simple_elem_mismatch(a, et) && !scalar_elem_mismatch(a, et)
                    && !(a->kind == ExprKind::InitList && a->args().empty() && no_default(et))
                    && !(a->ty && (a->ty->is_arith() || a->ty->kind == TypeKind::Ptr) && a->kind != ExprKind::InitList && a->kind != ExprKind::Desig
                         && et->is_class() && !probe_convertible(a->ty, et))
#if FTLC_CUDA
                    && !(a->kind == ExprKind::InitList && et->is_arith() && !a->args().empty()
                         && (a->args().size() > 1 || !converts(a->args()[0], et)))
#endif
                    && !(a->ty && a->ty->kind == TypeKind::Array && a->kind != ExprKind::InitList && et->is_class()
                         && !probe_convertible(a->is_lvalue() || a->kind == ExprKind::Str ? lvalue_of(a) : a->ty, et))
                    && !(a->kind == ExprKind::InitList && et->is_class() && et->sd && !is_init_list(et)
                         && !has_user_ctor(et) && !et->sd->polymorphic && !list_fits_aggregate(a, et))
                    && !(a->kind == ExprKind::InitList && et->is_struct() && et->sd && (et->sd->user_class || lib_tmpl(et, "pair"))
                         && !is_init_list(et) && has_user_ctor(et) && !list_converts(et, a));
                if (viable && a->kind != ExprKind::InitList && a->kind != ExprKind::Desig
                    && (!et->is_class() || (cxx() && a->ty && et->is_struct() && et->sd
                                            && !(a->ty->is_struct() && a->ty->sd == et->sd))))
                    *worst = max(*worst, seq_rank(implicit_seq(a, et)));
            }
        return viable;
    };
    Func* il_best = nullptr;
    Type* il_type = nullptr;
    int il_worst = 0;
    bool il_tie = false, arith = std::ranges::all_of(list->args(), [](const Expr* a) {
        return a->kind != ExprKind::InitList && a->kind != ExprKind::Desig && a->ty && a->ty->is_arith() && !a->ty->is_enum;
    });
    auto arith_elem = [](const Type* il) {
        Type* et = il->sd->bindings.at(0).second.ty;
        return et->is_arith() && !et->is_enum;
    };
    for (Func* m : cls->sd->methods) {
        if (!m->is_ctor || m->ty->params.size() < m->hidden + 1u || m->inst_of || !m->defaults_from(1)) continue;
        Type* p = m->ty->params[m->hidden];
        if (nc_lref(p)) continue;
        if (p->kind == TypeKind::Ref) p = p->base;
        if (!is_init_list(p) || (list->args().empty() && default_ctor)) continue;
        if (Type* a = list->args().size() == 1 ? list->args()[0]->ty : nullptr; a && a->is_struct() && a->sd
            && (a->sd == cls->sd || is_base_of(cls, a, nullptr))
            && !probe_convertible(a, p->sd->bindings.at(0).second.ty))
            continue;
        int worst = 0;
        if (!elems_fit(p, &worst)) continue;
        if (!il_best || worst < il_worst || (worst == il_worst && constraint_cmp(m, il_best) > 0))
            il_best = m, il_type = p, il_worst = worst, il_tie = false;
        else if (worst == il_worst && constraint_cmp(m, il_best) == 0 && worst < 3
                 && (list->args().empty() || (arith && arith_elem(p) && arith_elem(il_type))))
            il_tie = true;
    }
    auto from_template = [&](bool lib, Type* from) -> Expr* {
        for (TemplateDef* td : from->sd->member_templates) {
            if (!td->is_ctor || (td->runtime && !lib)) continue;
            Type* p = template_list_param(td, list);
            if (!p) continue;
            if (int w = 0; is_init_list(p) && !elems_fit(p, &w)) continue;
            Vec<Expr*> one{list};
            return construct(cls, obj, one, loc);
        }
        return nullptr;
    };
    if (il_best && il_worst > 0)
        if (Expr* c = from_template(true, cls)) return c;
    if (il_best) {
        if (il_tie) fatal(loc, "call to constructor of '{}' is ambiguous", Types::display(cls));
        if (copy && il_best->is_explicit && cxx())
            fatal(loc, "converting to '{}' from initializer list would use explicit constructor", Types::display(cls));
        return ctor_into(il_best, {obj, make_init_list(il_type, list, loc)}, loc);
    }
    if (!list->args().empty())
        if (Expr* c = from_template(false, cls)) return c;
    if (cxx() && list->args().size() == 1)
        if (Expr* e = elide_into(obj, list->args()[0])) return e;
    for (Type* bt = cls->sd->inherit_ctors; bt && bt->is_struct() && !list->args().empty(); bt = bt->sd->inherit_ctors) {
        Type* best = nullptr;
        int best_worst = 0;
        for (Func* m : bt->sd->methods) {
            if (!m->is_ctor || m->ty->params.size() < m->hidden + 1u) continue;
            bool rest_defaulted = m->defaults_from(1);
            Type* p = m->ty->params[m->hidden];
            if (nc_lref(p)) continue;
            if (p->kind == TypeKind::Ref) p = p->base;
            int worst = 0;
            if (!rest_defaulted || !is_init_list(p) || !elems_fit(p, &worst)) continue;
            if (!best || worst < best_worst) best = p, best_worst = worst;
        }
        if (!best || best_worst > 0)
            if (Expr* c = from_template(best != nullptr, bt)) return c;
        if (best) {
            Vec<Expr*> one{make_init_list(best, list, loc)};
            if (Expr* c = construct(cls, obj, one, loc)) return c;
        }
    }
    Type* lb = cls->sd->inherit_ctors;
    while (lb && lb->is_struct() && lb->sd->inherit_ctors) lb = lb->sd->inherit_ctors;
    if (lb && lb == lib_base_type(cls) && (lb->is_vector() || (lb->is_string() && char_list(list)))
        && !list->args().empty()) {
        Vec<Expr*> one{list};
        if (Expr* c = construct(cls, obj, one, loc)) return c;
    }
#if FTLC_CUDA
    if ((has_user_ctor(cls) || cls->sd->polymorphic || !cls->sd->vbases.empty()
         || (cls->sd->inherit_ctors && !list->args().empty()))
        && (list->args().empty() || !aggregate_class(cls->sd))) {
#else
    if (has_user_ctor(cls) || cls->sd->polymorphic || !cls->sd->vbases.empty()
        || (cls->sd->inherit_ctors && !list->args().empty())) {
#endif
        Vec<Expr*> elems = list->args();
        last_ctor_ = nullptr;
        Expr* c = elems.empty() ? value_construct(cls, obj, loc) : construct(cls, obj, list->args(), loc);
#if FTLC_CUDA
        Expr* call = c;
        while (call && call->kind == ExprKind::Comma) call = call->b;
        if (call && call->kind == ExprKind::Call && call->fn->is_ctor) call->braced = true;
#endif
        if (copy && !(elems.empty() && last_ctor_ && last_ctor_->cls != cls)) no_explicit_ctor(c, cls, loc);
        if (Func* f = c ? last_ctor_ : nullptr; f && f->ty && f->ty->kind == TypeKind::Func)
            for (usize i = 0; i < elems.size() && f->hidden + i < f->ty->params.size(); ++i)
                if (Type* p = unref(f->ty->params[f->hidden + i]); p->is_arith() && elems[i]->kind != ExprKind::InitList)
                    brace_narrowing(elems[i], Types::unqual(p));
        if (c) return c;
        if (Expr* a = elems.size() == 1 ? elems[0] : nullptr; !elems.empty() && cxx()
            && (has_user_ctor(cls) || cls->sd->polymorphic || !cls->sd->vbases.empty()) && !in_runtime()
            && !(a && a->kind != ExprKind::InitList && a->ty->is_struct()
                 && (a->ty->sd == cls->sd || is_base_of(cls, a->ty, nullptr))))
            fatal(loc, "no matching constructor for initialization of '{}'", Types::display(cls));
    }
    if (Expr* a = list->args().size() == 1 ? list->args()[0] : nullptr; a && a->kind != ExprKind::InitList
        && a->kind != ExprKind::Desig && a->ty->is_struct() && a->ty->sd
        && (a->ty->sd == cls->sd || is_base_of(cls, a->ty, nullptr)))
        return copy_into(obj, a, loc, true);
    auto explicit_default = [](const Field& f) {
        return f.ty->is_struct() && f.ty->sd && any_of(f.ty->sd->methods, [](Func* m) {
                   return m->is_ctor && m->is_explicit && m->defaults_from(0);
               });
    };
    if (list->args().empty() && cxx() && !cls->sd->nonpub.empty()
        && any_of(cls->sd->fields, explicit_default)
        && any_of(cls->sd->fields, [&](const Field& f) {
               return std::ranges::contains(cls->sd->nonpub, f.name, &PlainPair<u32, u8>::first);
           })) {
        for (const Field& f : cls->sd->fields)
            if (!f.init && !f.init_pos && !f.variant
                && (f.ty->kind == TypeKind::Ref || (f.is_const && !f.ty->is_class())))
                fatal(loc, "use of deleted function '{}::{}()'", Types::display(cls),
                      Types::display(cls));
        return value_construct(cls, obj, loc);
    }
    return aggregate_init(obj, list);
}

Expr* Parser::assign_through_refs(Expr* l, Expr* r) {
    auto lib_tuple = [&](Type* t) { return lib_tmpl(t, "pair"); };
    Type* lt = l->ty;
    if (!lib_tuple(lt) || !r->ty->is_struct() || !lib_tuple(r->ty)) return nullptr;
    if (r->ty->sd->fields.size() != lt->sd->fields.size()) return nullptr;
    bool refs = false;
    for (const Field& f : lt->sd->fields) refs |= f.ty->kind == TypeKind::Ref;
    if (!refs) return nullptr;
    SrcLoc loc = l->loc;
    if (cxx() && obj_const(l) && any_of(lt->sd->fields, [](const Field& f) { return f.ty->kind != TypeKind::Ref; })) {
        if (sfinae_fails()) return l;
        fatal(loc, "no viable overloaded '=': the object of type '{}' is const", Types::display(lt));
    }
    bool rv = !lvalue_like(r) || r->xvalue;
    if (rv && cxx())
        for (usize i = 0; i < lt->sd->fields.size() && rv; ++i) {
            const Field& df = lt->sd->fields[i];
            const Field& sf = r->ty->sd->fields[i];
            Type* db = unref(df.ty);
            if (db->is_class() && (sf.ty->kind != TypeKind::Ref || sf.ty->rref))
                rv = softly([&] { return assign(lvalue_of(db), as_xvalue(lvalue_of(unref(sf.ty)))) != nullptr; });
        }
    Var* pl = new_temp(ptr(lt), loc);
    Var* pr = new_temp(ptr(r->ty), loc);
    Expr* seq = comma(assign(var_ref(pl, loc), addr_of(materialize(l))), assign(var_ref(pr, loc), addr_of(materialize(r))));
    for (usize i = 0; i < lt->sd->fields.size(); ++i) {
        const Field& df = lt->sd->fields[i];
        const Field& sf = r->ty->sd->fields[i];
        Expr* d = member(deref(var_ref(pl, loc), loc), df.offset, df.ty);
        if (df.ty->kind == TypeKind::Ref) d = un(ExprKind::Deref, Types::pointee(df.ty), d);
        if (cxx() && df.ty->kind == TypeKind::Ref && !df.ty->base->is_class() && ((ref_cv(df.ty) | df.ty->base->cv) & Type::cv_const)) {
            if (sfinae_fails()) return l;
            fatal(loc, "no viable overloaded '=': element %zu of '%s' is a reference to const", i, Types::display(lt).c_str());
        }
        Expr* s = member(deref(var_ref(pr, loc), loc), sf);
        if (sf.ty->kind == TypeKind::Ref) s = un(ExprKind::Deref, Types::pointee(sf.ty), s);
        if (rv && (sf.ty->kind != TypeKind::Ref || sf.ty->rref)) s = as_xvalue(s);
        seq = comma(seq, cast(assign(d, s), void_type));
    }
    return comma(seq, deref(var_ref(pl, loc), loc));
}

bool Parser::has_implicit_move_ctor(const StructDef* sd) { return !no_implicit_move(sd); }

void Parser::mark_value_bytes(Type* t, usize at, Vec<u8>& used) {
    auto mark = [&](usize from, usize n) {
        for (usize i = from; i < from + n && i < used.size(); ++i) used[i] = 0xff;
    };
    t = Types::unqual(t);
    if (t->kind == TypeKind::Array) {
        for (i64 k = 0; k < t->count; ++k) mark_value_bytes(t->base, at + usize(k) * t->base->size, used);
        return;
    }
    if (is_ld(t)) return mark(at, 10);
    if (!t->is_class() || !t->sd || is_i128(t)) return mark(at, t->size);
    if (t->sd->polymorphic) mark(at, 8);
    for (const BaseSpec& b : t->sd->bases) mark_value_bytes(b.ty, at + b.offset, used);
    for (const Field& f : t->sd->fields)
        if (!f.bit_width) mark_value_bytes(f.ty, at + f.offset, used);
        else
            for (usize b = f.bit_offset; b < usize(f.bit_offset) + f.bit_width; ++b)
                if (usize i = at + f.offset + b / 8; i < used.size()) used[i] |= u8(1 << b % 8);
}

Expr* Parser::construct_impl(Type* cls, Expr* obj, Vec<Expr*>& args, SrcLoc loc, InitKind ik) {
    bool implicit = ik == InitKind::Copy;
    if (!cls->is_class()) return nullptr;
    CopyPart as_sub{.subobject = vb_sub_cls_ == cls};
    if (cls->sd && cls->sd->lazy) complete_lazy(cls);
    if (stack_low()) stack_overflow(loc);
    if (is_function_wrapper(cls)) {
        if (args.empty()) return assign(member(obj, member_off(cls, HookId::fn_id), long_type), int_lit(0, long_type, loc));
        if (implicit && args.size() == 1) args[0] = wrapper_copy_source(cls, args[0], loc);
        if (Type* a0 = Types::unqual(unref(args[0]->ty));
            cxx() && a0->is_class() && a0->sd->tmpl && interner().name(a0->sd->tmpl->name) == "in_place_type_t") {
            if (implicit) return nullptr;
            if (Type* t = a0->sd->bindings.empty() ? nullptr : a0->sd->bindings[0].second.ty;
                t && t->is_class() && !inline_callable(t)) {
                Var* p = new_temp(ptr(t), loc);
                Vec<Expr*> rest(args.begin() + 1, args.end());
                if (Expr* made = construct(t, un(ExprKind::Deref, t, var_ref(p, loc)), rest, loc))
                    return init_function(obj, un(ExprKind::Deref, t, var_ref(p, loc)), loc,
                                         comma(alloc_zeroed(p, t, loc), made));
            }
            return init_function(obj, lib_call("__ftl_in_place_make", args, loc), loc);
        }
        return init_function(obj, args[0], loc);
    }
    if (cls->sd->str_view && args.size() == 1
        && (args[0]->ty->is_string() || args[0]->kind == ExprKind::Str)) {
        Expr *d, *n, *pre;
        str_piece(args[0], &d, &n, &pre, loc);
        Expr* o = obj;
        if (!(obj->is_lvalue() && is_pure(obj))) {
            Var* p = new_temp(ptr(cls), loc);
            pre = comma(pre, assign(var_ref(p, loc), addr_of(obj)));
            o = deref(var_ref(p, loc), loc);
        }
        return comma(
            comma(pre, assign(member(o, member_off(cls, HookId::sv_data), char_ptr_type), d)),
            assign(member(o, member_off(cls, HookId::sv_size), ulong_type), cast(n, ulong_type))
        );
    }
    bool copy = args.size() == 1 && args[0]->ty->is_struct()
        && (args[0]->ty->sd == cls->sd || is_base_of(cls, args[0]->ty, nullptr));
#if FTLC_CUDA
    auto takes_volatile = [](const Type* p) {
        return p->kind == TypeKind::Ref && !p->copy_in
            && (((p->pcv | p->base->cv) & Type::cv_volatile) || p->base->kind == TypeKind::TParam);
    };
#endif
    if (copy && cxx() && !in_runtime() && obj_vol(args[0]) && !is_i128(cls) && !is_sf(cls)
        && none_of(cls->sd->methods, [&](Func* m) {
               usize first = sret_count(m) + 1;
#if FTLC_CUDA
               return m->is_ctor && m->ty->params.size() > first && takes_volatile(m->ty->params[first]);
           })
        && none_of(cls->sd->member_templates, [&](TemplateDef* m) {
               if (m->is_ctor) signature_pattern(m);
               return m->is_ctor && m->pattern && !m->pattern->params.empty() && takes_volatile(m->pattern->params[0]);
#else
               if (!m->is_ctor || m->ty->params.size() <= first) return false;
               Type* p = m->ty->params[first];
               return p->kind == TypeKind::Ref && !p->copy_in && ((p->pcv | p->base->cv) & Type::cv_volatile);
#endif
           })) {
        if (sfinae_fails()) return obj;
        fatal(loc, "no matching constructor for initialization of '{}' from 'volatile {}'", Types::display(cls),
              Types::display(Types::unqual(args[0]->ty)));
    }
    int bind_q = 2;
    bool own = false;
    auto binds = [&](Func* m) {
        if (!m->is_ctor || (implicit && m->is_explicit) || m->tmpl_inst) return false;
        usize first = sret_count(m) + 1;
        if (m->ty->params.size() <= first) return false;
        Type* p = m->ty->params[first];
        Type* b = p->kind == TypeKind::Ref ? p->base : p;
        if (!b->is_class() || !(b->sd == args[0]->ty->sd || is_base_of(b, args[0]->ty, nullptr))) return false;
        int q = p->kind != TypeKind::Ref || p->copy_in ? -1 : ((p->pcv | b->cv) & Type::cv_const) != 0;
        if (!q && !p->rref && !args[0]->is_lvalue()) return true;
        own |= b->sd == args[0]->ty->sd;
        if (q || !obj_const(args[0])) bind_q = min(bind_q, q);
        return true;
    };
    bool takes_arg = args.size() == 1 && args[0]->ty->is_struct() && !copy && count_if(cls->sd->methods, binds);
    bool inh = false;
    if (Type* ib = cls->sd->inherit_ctors; implicit && !takes_arg && !copy && args.size() == 1 && args[0]->ty->is_struct()
        && cxx() && ib && ib->is_struct() && ib->sd != cls->sd)
        takes_arg = inh = count_if(ib->sd->methods, binds);
    if (Type* ib = cls->sd->inherit_ctors; !takes_arg && !implicit && !copy && args.size() == 1 && args[0]->ty->is_struct()
        && ib && ib->is_struct() && ib->sd != cls->sd)
        takes_arg = any_of(ib->sd->methods, [&](Func* m) {
            usize first = sret_count(m) + 1;
            if (!m->is_ctor || m->tmpl_inst || m->ty->params.size() <= first) return false;
            Type* b = unref(m->ty->params[first]);
            return b->is_class() && (b->sd == args[0]->ty->sd || is_base_of(b, args[0]->ty, nullptr));
        });
    bool amb = false;
    if (Func* conv = takes_arg && implicit && cxx() && !in_runtime() ? best_conversion(args[0], cls, false, &amb) : nullptr;
        conv && !amb) {
        if (!own || (bind_q == 1 && conv->ref_qual == 2)) bind_q = 2;
        bool tie = bind_q < 0 || bind_q == conv->const_method;
        if (tie && (conv->inst_of || (!args[0]->is_lvalue() && conv->const_method && !conv->ref_qual)))
            bind_q = 0;
        else if (tie && inh)
            bind_q = 2;
        else if (tie)
            fatal(loc, "conversion from '{}' to '{}' is ambiguous", Types::display(args[0]->ty),
                  Types::display(cls));
        takes_arg = bind_q == 0;
    }
    if (implicit && args.size() == 1 && args[0]->ty->is_struct() && !copy && !takes_arg && cxx() && !in_runtime()
        && !obj_const(args[0]) && !cls->sd->member_templates.empty()) {
        bool amb2 = false;
        if (Func* conv = best_conversion(args[0], cls, false, &amb2); conv && !amb2 && conv->const_method && !conv->ref_qual)
            for (TemplateDef* td : cls->sd->member_templates) {
                if (!td->is_ctor || td->always_explicit) continue;
                Vec<TArg> out;
                Vec<Expr*> a = args;
                if (!softly([&] { return deduce(td, a, out); })) continue;
                Type* pat = td->pattern;
                takes_arg |= pat && pat->kind == TypeKind::Func && pat->params.size() == 1
                    && pat->params[0]->kind == TypeKind::Ref && pat->params[0]->rref && !pat->params[0]->pcv
                    && pat->params[0]->base->kind == TypeKind::TParam && !pat->params[0]->base->pack;
            }
    }
    bool conv_wins = false;
    if (implicit && args.size() == 1 && args[0]->ty->is_struct() && !copy && !takes_arg && cxx() && !in_runtime()
        && !cls->sd->member_templates.empty()) {
        bool amb3 = false;
        Func* conv = best_conversion(args[0], cls, false, &amb3);
        bool rv = !lvalue_like(args[0]) || args[0]->xvalue;
        int cv = conv && conv->const_method ? Type::cv_const : 0;
        Vec<Func*> ts;
        if (conv && !amb3) softly([&] { add_member_templates(cls, cls->sd->name, args, ts, false); return true; });
        int best = 3;
        for (Func* m : ts) {
            usize first = sret_count(m) + 1;
            if (!m->is_ctor || m->is_explicit || m->ty->params.size() <= first) continue;
            Type* p = m->ty->params[first];
            Type* b = unref(p);
            int q = (p->pcv | b->cv) & (Type::cv_const | Type::cv_volatile);
            bool ref = p->kind == TypeKind::Ref && !p->copy_in;
            if (!b->is_struct() || b->sd != args[0]->ty->sd || (ref && (rv ? !p->rref && !(q & Type::cv_const) : p->rref)))
                continue;
            if (!ref) best = min(best, 1);
            else if (rv && conv->ref_qual && p->rref != (conv->ref_qual == 2)) best = min(best, p->rref ? 0 : 2);
            else best = min(best, q == cv ? 1 : q < cv ? 0 : 2);
        }
        takes_arg = best == 0;
        conv_wins = best == 2 || (best == 1 && !conv->inst_of);
        if (best == 1 && conv->inst_of && cv == (obj_const(args[0]) ? Type::cv_const : 0))
            fatal(loc, "conversion from '{}' to '{}' is ambiguous", Types::display(args[0]->ty),
                  Types::display(cls));
    }
    if (args.size() == 1 && args[0]->ty->is_struct() && !copy && !takes_arg && !conv_wins && (args[0]->ty->sd->tmpl || !implicit))
        for (TemplateDef* td : cls->sd->member_templates) {
            if (!td->is_ctor || (implicit && td->always_explicit)) continue;
            Vec<TArg> out;
            Vec<Expr*> a = args;
            if (!softly([&] { return deduce(td, a, out); }) || !td->pattern || td->pattern->kind != TypeKind::Func)
                continue;
            for (usize i = 0; i < td->pattern->params.size(); ++i) {
                Type* p = td->pattern->params[i];
                if (p->kind == TypeKind::Ref) p = p->base;
                p = Types::unqual(p);
                takes_arg |= args[0]->ty->sd->tmpl && p->kind == TypeKind::Dep && p->tmpl == args[0]->ty->sd->tmpl;
                takes_arg |= !implicit && i == 0 && p->kind == TypeKind::TParam && !p->pack
                    && td->pattern->params.size() == 1;
            }
            if (takes_arg) break;
        }
    if (args.size() == 1 && args[0]->ty->is_struct() && !copy && !takes_arg) {
        Func* conv = best_conversion(args[0], cls, !implicit, &amb);
        if (amb && !in_runtime())
            fatal(loc, "conversion from '{}' to '{}' is ambiguous", Types::display(args[0]->ty),
                  Types::display(cls));
        if (conv) {
            Expr* v = conversion_call(conv, args[0], loc);
            if (v->ty->is_struct() && v->ty->sd == cls->sd) {
                Expr* el = elide_into(obj, v);
                return el ? el : copy_into(obj, v, loc, true, InitKind::Direct, as_sub);
            }
            return copy_into(obj, materialize(v), loc, true, InitKind::Direct, as_sub);
        }
    }
    Vec<Func*> ctors;
    Func* inherited = nullptr;
    auto same_params = [](Func* a, Func* b) {
        return a->ty->params.size() - a->hidden == b->ty->params.size() - b->hidden
            && std::equal(a->ty->params.begin() + a->hidden, a->ty->params.end(), b->ty->params.begin() + b->hidden,
                          [](Type* x, Type* y) { return same_type(x, y); });
    };
    for (Func* m : cls->sd->methods)
        if (m->is_ctor) ctors.push_back(m);
    if (!cls->sd->member_templates.empty()) add_member_templates(cls, cls->sd->name, args, ctors, false);
    if (Type* ib = cls->sd->inherit_ctors; ib && ib->is_struct() && !ctors.empty() && !args.empty() && !copy && cxx()) {
        Vec<Func*> inh;
        for (Func* m : ib->sd->methods)
            if (m->is_ctor) inh.push_back(m);
        if (!ib->sd->member_templates.empty()) add_member_templates(ib, ib->sd->name, args, inh, false);
        for (Func* m : inh)
            if (SpecialMember k = special_member_kind(ib->sd, m); k != SpecialMember::CopyCtor && k != SpecialMember::MoveCtor
                && none_of(ctors, [&](Func* o) {
                       return o->cls == cls && !o->inst_of == !m->inst_of
                           && (o->inst_of ? hides_template(o->inst_of, m->inst_of) : same_params(o, m));
                   }))
                ctors.push_back(m);
    }
    bool explicit_copy = false;
    if (implicit && (copy || any_of(ctors, [](Func* m) { return !m->is_explicit; }))) {
        explicit_copy = copy && any_of(ctors, [&](Func* m) {
            return m->is_explicit && special_member_kind(cls->sd, m) == SpecialMember::CopyCtor;
        });
        erase_if(ctors, [](Func* m) { return m->is_explicit; });
    }
    else if (implicit && !copy && !ctors.empty() && args.size() == 1 && args[0]->kind != ExprKind::InitList
             && (!in_template_code() || soft_depth > 0) && cxx()) {
        if (conv_ctx_.e == args[0]) conversion_error(args[0], cls);
        diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, args[0]->ty}, {DiagEntity::Type, cls}});
        fatal(args[0]->loc.line ? args[0]->loc : loc, "cannot convert '{}' to '{}' in initialization",
              Types::display(args[0]->ty), Types::display(cls));
    }
    if (implicit && args.size() == 1 && args[0]->kind != ExprKind::InitList && !copy && cxx()) {
        Type* at = args[0]->ty;
        erase_if(ctors, [&](Func* m) {
            usize first = sret_count(m) + 1;
            if (m->ty->params.size() <= first) return false;
            Type* p = m->ty->params[first];
            if (p->kind == TypeKind::Ref) p = p->base;
            if (is_dependent(p)) return false;
            if (!at->is_struct())
                return p->is_struct() && !is_init_list(p) && !is_function_wrapper(p) && !is_rt_scalar(p);
            if (!p->is_class()) {
                Type* lb = p->is_struct() ? lib_base_type(at) : nullptr;
                return p->is_scalar()
                    || (p->is_struct() && p->sd != at->sd && !(lb && same_type(Types::unqual(lb), Types::unqual(p))));
            }
            return p->sd != at->sd && !is_base_of(p, at, nullptr) && !is_init_list(p) && !is_function_wrapper(p);
        });
    }
    if (copy && cxx() && !in_runtime() && !cls->sd->user_class && args[0]->ty->sd == cls->sd) {
        bool xv = args[0]->xvalue || comma_last(args[0])->xvalue;
        if ((xv || !is_move_source(args[0])) && deleted_copy_member(cls->sd, true, xv && !obj_const(args[0]))) {
            if (sfinae_fails()) return obj;
            return copy_into(obj, args[0], loc, true, InitKind::Direct, as_sub);
        }
    }
    if (!ctors.empty()) {
        Vec<Expr*> full{obj};
        full.insert(full.end(), args.begin(), args.end());
        Func* c = nullptr;
        auto own_object = [&](const Expr* list) {
            if (list->args().size() != 1 || !list->args()[0]->ty) return false;
            Type* t = list->args()[0]->ty;
            if (t->kind == TypeKind::Ref) t = t->base;
            return t->is_struct() && (t->sd == cls->sd || derives_from(t->sd, cls->sd));
        };
#if !FTLC_CUDA
        if (cxx() && !copy && args.size() == 1 && args[0]->kind == ExprKind::InitList && !args[0]->args().empty() &&
            !own_object(args[0])) {
#endif
#if FTLC_CUDA
        if (cxx() && !copy && args.size() == 1 && args[0]->kind == ExprKind::InitList && !own_object(args[0])) {
#endif
            Vec<Func*> others = ctors;
            erase_if(others, [&](Func* m) {
                usize first = sret_count(m) + 1;
                if (m->ty->params.size() < first + 1) return false;
                for (usize i = 1; i < m->ty->params.size() - first; ++i)
                    if (i >= m->defaults.size() || !m->defaults[i]) return false;
                Type* p = m->ty->params[first];
                if (p->kind == TypeKind::Ref) p = p->base;
                return p->is_struct() && p->sd == cls->sd;
            });
#if FTLC_CUDA
            if (!others.empty()) c = pick_overload(others, full, loc, nullptr, cls->sd->name);
            if (!c && ik == InitKind::Direct && !in_pattern_) {
                Vec<Expr*> items{obj};
                items.insert(items.end(), args[0]->args().begin(), args[0]->args().end());
                const bool designated = any_of(items, [](const Expr* e) { return e->kind == ExprKind::Desig; });
                Func* f = designated ? nullptr : pick_overload(ctors, items, loc, nullptr, cls->sd->name);
                if (f && !f->is_explicit) return list_init(cls, obj, args[0], loc, InitKind::CopyList);
            }
#else
            if (!others.empty() && others.size() < ctors.size()) c = pick_overload(others, full, loc, nullptr, cls->sd->name);
#endif
        }
        if (!c && cxx() && !in_runtime() && ik == InitKind::Direct && args.size() == 1 && args[0]->kind == ExprKind::InitList
            && !pick_overload(ctors, full, loc, nullptr, cls->sd->name))
            return list_init(cls, obj, args[0], loc, InitKind::CopyList);
        if (!c)
            c = pick_overload(ctors, full, loc, copy || cls->sd->inherit_ctors ? nullptr : "constructor", cls->sd->name,
                              false, implicit);
        if (c && c->cls && c->cls->sd != cls->sd) inherited = c, c = nullptr;
        if (Type* ib = cls->sd->inherit_ctors; c && ib && ib->is_string() && args.size() == 1 && c->cls == cls
            && c->ty->params.size() > sret_count(c) + 1 && unref(c->ty->params[sret_count(c) + 1])->is_struct()) {
            Type* a = args[0]->ty->kind == TypeKind::Array ? args[0]->ty->base : args[0]->ty->is_ptr() ? args[0]->ty->base : nullptr;
            if (a && Types::unqual(a)->kind == TypeKind::Char && !args[0]->ty->nullp) c = nullptr;
        }
        if (c && copy && c->req_pos && !c->runtime && cxx() && !in_runtime())
            pick_overload(ctors, full, loc, "constructor", cls->sd->name, false, implicit);
        if (SpecialMember k = c && copy && cxx() && !in_runtime() && args[0]->ty->sd == cls->sd ? special_member_kind(cls->sd, c)
                                                                                              : SpecialMember::None;
            k != SpecialMember::None) {
            Expr* a = args[0];
            bool xv = a->xvalue || comma_last(a)->xvalue;
            if ((xv || !is_move_source(a))
                && ((c->defaulted && implicit_special_deleted(cls->sd, true, k == SpecialMember::MoveCtor)
                     && (k != SpecialMember::MoveCtor || special_deleted(cls, true, false)))
                    || (k == SpecialMember::CopyCtor && xv && !obj_const(a) && cls->sd->sm.del(SmMoveCtor)))) {
                if (sfinae_fails()) return obj;
                diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, cls}});
                fatal(loc, "call to deleted {} constructor of '{}'", xv && cls->sd->sm.del(SmMoveCtor) ? "move" : "copy",
                      Types::display(cls));
            }
            if (k == SpecialMember::MoveCtor && c->defaulted && implicit_special_deleted(cls->sd, true, true))
                for (Func* m : ctors)
                    if (special_member_kind(cls->sd, m) == SpecialMember::CopyCtor) c = m;
        }
        if (c && copy && c->ty->params.size() >= 2) {
            Type* p1 = c->ty->params[1];
            if (p1->kind == TypeKind::Ref) p1 = p1->base;
            if (!p1->is_struct() || (p1->sd != cls->sd && !is_base_of(p1, cls, nullptr) && p1->sd != args[0]->ty->sd))
                c = nullptr;
            bool by_copy = c
                && (c->ty->params[1]->kind != TypeKind::Ref || c->ty->params[1]->copy_in
                    || (!c->ty->params[1]->rref
                        && ((c->ty->params[1]->pcv & Type::cv_const)
                            || (c->ty->params[1]->base->cv & Type::cv_const))));
#if FTLC_CUDA
            if (by_copy && p1->is_struct() && p1->sd == cls->sd && c->tmpl_inst && !explicit_copy
                && !obj_vol(args[0]))
                c = nullptr;
#else
            if (by_copy && p1->is_struct() && p1->sd == cls->sd && c->tmpl_inst && !explicit_copy) c = nullptr;
#endif
            if (c && c->tmpl_inst && c->ty->params[1]->kind == TypeKind::Ref
                && c->ty->params[1]->rref && !c->ty->params[1]->copy_in && p1->is_struct() && p1->sd == cls->sd
                && !((c->ty->params[1]->pcv | p1->cv) & Type::cv_const)
                && has_implicit_move_ctor(cls->sd))
                c = nullptr;
            if (c && args[0]->ty->sd == cls->sd && p1->is_struct() && p1->sd != cls->sd
                && is_base_of(p1, cls, nullptr))
                c = nullptr;
        }
        if (c && c->access && sfinae_ && !(c->access == 1 && implicit_base_ && implicit_base_->sd == cls->sd)) {
            check_func_access(cls, c, loc);
            if (sfinae_fail_) return int_lit(0, int_type, loc);
        }
        if (c) {
            SpecialMember k = args.size() == 1 ? special_member_kind(cls->sd, c) : SpecialMember::None;
            const Type* from = k == SpecialMember::CopyCtor || k == SpecialMember::MoveCtor ? Types::unqual(args[0]->ty) : nullptr;
            if (from && from->is_class() && from->sd && from->sd != cls->sd) {
                if (std::ranges::contains(copy_conversions_, Pair<const StructDef*, const Type*>{cls->sd, from})) {
                    if (sfinae_fails()) return int_lit(0, int_type, loc);
                    fatal(loc, "no matching constructor for initialization of '{}' from '{}'", Types::display(cls),
                          Types::display(args[0]->ty));
                }
                copy_conversions_.push_back({cls->sd, from});
                struct Pop {
                    Vec<Pair<const StructDef*, const Type*>>& v;
                    ~Pop() { v.pop_back(); }
                } pop{copy_conversions_};
                Expr* r = ctor_into(c, full, loc);
                last_ctor_ = c;
                return r;
            }
            Expr* r = ctor_into(c, full, loc);
            last_ctor_ = c;
            return r;
        }
    }
    if (copy && explicit_copy) return nullptr;
    if (copy && cxx() && cls->sd->user_class && !in_runtime() && !deleted_ctor_classes_.contains(cls->sd)
        && any_of(ctors, [&](Func* m) { return !m->implicit && special_member_kind(cls->sd, m) != SpecialMember::None; })
        && none_of(ctors, [&](Func* m) {
               SpecialMember k = special_member_kind(cls->sd, m);
               return k == SpecialMember::CopyCtor && ((m->ty->params.back()->pcv | unref(m->ty->params.back())->cv) & Type::cv_const);
           }))
        return nullptr;
    if (copy) return copy_into(obj, args[0], loc, true, InitKind::Direct, as_sub);
#if FTLC_CUDA
    Func* from_base = nullptr;
#endif
    if (Type* ib = cls->sd->inherit_ctors; ib && cls->sd->inherit_more.empty() && args.size() == 1 && cxx() && !in_runtime()
        && args[0]->ty->is_struct() && args[0]->ty->sd != cls->sd
#if FTLC_CUDA
        && (args[0]->ty->sd == ib->sd || is_base_of(ib, args[0]->ty, nullptr))
        && !is_base_of(cls, args[0]->ty, nullptr)) {
        Vec<Func*> cands;
        for (Func* m : ib->sd->methods.all())
            if (m->is_ctor && !m->tmpl_inst) cands.push_back(m);
        add_member_templates(ib, ib->sd->name, args, cands, false);
        std::erase_if(cands, [&](Func* m) {
            usize first = sret_count(m) + 1;
            if (m->ty->params.size() <= first || (ik == InitKind::Copy && m->is_explicit)) return true;
            Type* p = m->ty->params[first];
            return p->kind == TypeKind::Ref && p->base->is_class()
                && (p->base->sd == ib->sd || is_base_of(ib, p->base, nullptr))
                && (p->base->sd == cls->sd || is_base_of(p->base, cls, nullptr));
        });
        Vec<Expr*> full{obj, args[0]};
        if (cands.empty() || !(from_base = pick_overload(cands, full, loc, nullptr, ib->sd->name))) return nullptr;
    }
#else
        && (args[0]->ty->sd == ib->sd || is_base_of(ib, args[0]->ty, nullptr)) && !is_base_of(cls, args[0]->ty, nullptr))
        return nullptr;
#endif
    if (cls->sd->inherit_ctors && !args.empty()) {
        Type* ib = cls->sd->inherit_ctors;
        if ((ik == InitKind::Copy || ik == InitKind::CopyList) && ib->is_string() && args.size() == 1
            && (is_str_view(unref(args[0]->ty)) || (args[0]->ty->is_struct() && sv_like_conversion(args[0], true))))
            return soft_error(loc, "cannot convert a string view to 'std::string' implicitly: the constructor is explicit");
        if (!cls->sd->inherit_more.empty() || deleted_ctor_classes_.contains(cls->sd)) {
            Vec<Func*> own, cands;
            for (Func* m : cls->sd->methods.all())
                if (m->is_ctor && !m->implicit) own.push_back(m), cands.push_back(m);
            if (auto it = deleted_fns_.find(cls->sd->name); it != deleted_fns_.end())
                for (Func* d : it->second)
                    if (d->is_ctor && d->cls->sd == cls->sd) own.push_back(d), cands.push_back(d);
            Vec<Type*> from{ib};
            from.insert(from.end(), cls->sd->inherit_more.begin(), cls->sd->inherit_more.end());
            Vec<Type*> via = from;
            for (usize i = 0; i < from.size() && from.size() < 16; ++i)
                if (Type* n = from[i]->sd->inherit_ctors; n && n->is_struct() && n->sd != from[i]->sd && !std::ranges::contains(from, n))
                    from.push_back(n), via.push_back(via[i]);
            for (Type* b : from) {
                for (Func* m : b->sd->methods.all()) {
                    SpecialMember k = m->is_ctor ? special_member_kind(b->sd, m) : SpecialMember::None;
                    if (m->is_ctor && k == SpecialMember::None && none_of(own, [&](Func* o) { return same_params(o, m); }))
                        cands.push_back(m);
                }
                add_member_templates(b, b->sd->name, args, cands, false);
            }
            if (ik == InitKind::Copy) erase_if(cands, [](Func* m) { return m->is_explicit; });
            Vec<Expr*> full{obj};
            full.insert(full.end(), args.begin(), args.end());
            Func* best = pick_overload(cands, full, loc, "constructor", cls->sd->name);
            for (usize i = 0; i < from.size(); ++i)
                if (best && best->cls && best->cls->is_struct() && best->cls->sd == from[i]->sd) ib = via[i];
        }
        Expr* whole = obj;
        Expr* seq = raw_storage(obj, loc);
        bool ok = false;
        usize live0 = live_.size();
        if (!cls->sd->vbases.empty()) {
            if (!is_pure(obj)) seq = comma(seq, pin_address(obj, cls, loc));
            Vec<Pair<Type*, Vec<Expr*>>> inits;
            for (const VBase& v : cls->sd->vbases)
                for (Type* c = ib; c && c->is_struct(); c = c->sd->inherit_ctors)
                    if (v.ty->sd == c->sd) {
                        inits.push_back({v.ty, args}), ok = true;
                        break;
                    }
            seq = comma(seq, vbase_init(cls, obj, &inits, loc, as_sub.subobject));
            for (const VBase& v : cls->sd->vbases) {
                usize n = live_.size();
                track_constructed(seq, member(obj, v.offset, v.ty), v.ty, loc, true);
                if (live_.size() > n) live_.back().vb_cond = vb_entry_;
            }
        }
        for (const BaseSpec& b : cls->sd->bases) {
            if (b.is_virtual) continue;
            Vec<Expr*> none;
            last_ctor_ = nullptr;
            Expr* c;
            {
                Override inheriting(inheriting_cls_, cls);
                Override sub(vb_sub_cls_, b.ty->is_struct() && !b.ty->sd->vbases.empty() ? b.ty : nullptr);
#if FTLC_CUDA
                c = b.ty->sd == ib->sd && from_base ? ctor_into(from_base, {base_subobject(obj, b), args[0]}, loc)
                    : b.ty->sd == ib->sd ? construct(b.ty, base_subobject(obj, b), args, loc, ik)
#else
                c = b.ty->sd == ib->sd ? construct(b.ty, base_subobject(obj, b), args, loc, ik)
#endif
                                       : construct(b.ty, base_subobject(obj, b), none, loc);
            }
            if (c && b.ty->sd == ib->sd && inherited && inherited != last_ctor_ && last_ctor_ && !inherited->tmpl_inst
                && inherited->cls && inherited->cls->sd == ib->sd
                && any_of(cls->sd->methods,
                                       [&](Func* o) { return o->is_ctor && !o->implicit && same_params(o, last_ctor_); })) {
                Vec<Expr*> full{base_subobject(obj, b)};
                full.insert(full.end(), args.begin(), args.end());
                c = ctor_into(inherited, full, loc);
            }
            if (b.ty->sd == ib->sd) ok = c != nullptr;
            seq = comma(seq, as_subobject(b.ty, c));
            track_constructed(seq, base_subobject(obj, b), b.ty, loc, true);
        }
        bool lib = ib == cls->sd->lib_base;
        if (ok || lib) {
            seq = comma(seq, store_class_id(cls, obj));
            if (!init_fields(cls, obj, seq, loc, lib ? &args : nullptr)) return live_.resize(live0), nullptr;
            live_.resize(live0);
            return seq ? seq : int_lit(0, int_type, loc);
        }
        live_.resize(live0);
        obj = whole;
    }
    if (args.empty()) {
        if (cxx() && !in_runtime() && cls->is_struct() && cls->sd->user_class && !cls->sd->is_closure && !cls->sd->inherit_ctors
            && any_of(cls->sd->member_templates, [](TemplateDef* t) { return t->is_ctor && !t->runtime; })
            && none_of(cls->sd->methods, [&](Func* m) {
                   return m->is_ctor && special_member_kind(cls->sd, m) != SpecialMember::CopyCtor
                       && special_member_kind(cls->sd, m) != SpecialMember::MoveCtor;
               })) {
            if (sfinae_fails()) return int_lit(0, int_type, loc);
            fatal(loc, "no matching constructor for initialization of '{}'", Types::display(cls));
        }
        if (Func* ic = implicit_default_ctor(cls)) { return ctor_into(ic, {obj}, loc); }
        Expr* pre = raw_storage(obj, loc);
        Expr* e = comma(pre, implicit_init(cls, obj, loc));
        return e ? e : int_lit(0, int_type, loc);
    }
    return nullptr;
}

Func* Parser::implicit_default_ctor(Type* cls) {
    if (!cxx() || cls->sd->is_union || cls->sd->lib_base || cls->sd->is_closure)
        return nullptr;
    if ((!has_exc_ || in_runtime()) && inline_ctor_weight(cls) <= 256) return nullptr;
    auto it = implicit_ctors_.find(cls->sd);
    if (it != implicit_ctors_.end()) return it->second;
    Func* f = nullptr;
    if (outlined_members(cls, false)) {
        Vec<Var*> params;
        f = synthesized_ctor(cls, func(void_type, {}, false), params);
    }
    implicit_ctors_[cls->sd] = f;
    return f;
}

bool Parser::outlined_members(Type* cls, bool copy) {
    usize parts = 0, owners = 0;
    auto part = [&](Type* t) {
        ++parts;
        owners += elem_needs_dtor(t->elem());
    };
    for (const BaseSpec& b : cls->sd->bases) part(b.ty);
    for (const Field& f : cls->sd->fields)
        if (!f.variant && f.ty->kind != TypeKind::Ref) part(f.ty);
    return (copy ? owners >= 2 : parts >= 2 && owners) || inline_ctor_weight(cls) > 256;
}

u32 Parser::inline_ctor_weight(Type* cls) {
    if (!cls->is_struct() || !cls->sd->complete) return 1;
    auto it = ctor_weights_.find(cls->sd);
    if (it != ctor_weights_.end()) return it->second;
    ctor_weights_[cls->sd] = 1;
    auto part = [&](Type* t) -> u64 {
        if (t->kind == TypeKind::Array) {
            i64 n = 1;
            for (; t->kind == TypeKind::Array; t = t->base) n *= t->count;
            if (!t->is_struct() || n <= 0) return 1;
            return n > 64 ? 1 : u64(n) * inline_ctor_weight(t);
        }
        if (!t->is_struct() || has_user_ctor(t) || implicit_ctors_.contains(t->sd)) return 1;
        return inline_ctor_weight(t);
    };
    u64 w = 1;
    for (const BaseSpec& b : cls->sd->bases) w += part(b.ty);
    for (const Field& f : cls->sd->fields)
        if (!f.variant) w += part(f.ty);
    u32 r = u32(min<u64>(w, 1u << 30));
    ctor_weights_[cls->sd] = r;
    return r;
}

Func* Parser::implicit_copy_fn(Type* cls, bool move, bool assign) {
    cls = Types::unqual(cls);
    if (!cxx() || !cls->is_struct() || cls->sd->is_union || !cls->sd->vbases.empty() || cls->sd->lib_base
        || cls->sd->is_closure)
        return nullptr;
    auto [it, fresh] = implicit_copies_.try_emplace(reinterpret_cast<uptr>(cls->sd) * 4 + assign * 2 + move, nullptr);
    if (!fresh) return it->second;
    for (const Field& fd : cls->sd->fields)
        if (fd.ty->kind == TypeKind::Array || fd.variant || fd.bit_width || fd.ty->kind == TypeKind::Ref
            || (assign && fd.is_const))
            return nullptr;
    if (assign && (!methods_named(cls->sd, S_assign).empty() || implicit_assign_deleted(cls, move))) return nullptr;
    if (!outlined_members(cls, true)) return nullptr;
    Type* pt = Types::ref(move || !implicit_copy_takes_const(cls, assign) ? cls : Types::qual(cls, Type::cv_const));
    pt->rref = move;
    Vec<Var*> params{new_var(interner().intern("__other"), pt)};
    Func* f = nullptr;
    if (assign) {
        f = make_method(cls, S_assign, func(Types::ref(cls), {pt}, false), params, false);
        f->ref_qual = 0;
        f->const_method = false;
        cls->sd->methods.pop_back();
        f->implicit = f->defaulted = f->default_assign = true;
        f->is_noexcept = nothrow_assign(cls, move), f->noexcept_false = false;
        f->lazy = arena().make<LazyBody>(0, params);
    } else {
        f = synthesized_ctor(cls, func(void_type, {pt}, false), params);
    }
    f->declared_inline = true;
    return it->second = f;
}

Func* Parser::synthesized_ctor(Type* cls, Type* fty, Vec<Var*>& params) {
    Func* f = make_method(cls, cls->sd->name, fty, params, false);
    f->ref_qual = 0;
    f->const_method = false;
    cls->sd->methods.pop_back();
    f->is_ctor = true;
    f->defaulted = true;
    Type* p = fty->params.empty() ? nullptr : fty->params[0];
    f->is_noexcept = nothrow_special(cls, !p ? 0 : p->rref ? 2 : 1, true), f->noexcept_false = false;
    f->lazy = arena().make<LazyBody>(0, params);
    return f;
}

Expr* Parser::ctor_into(Func* c, Vec<Expr*> full, SrcLoc loc) {
    Expr* pre = raw_storage(full[0], loc);
    return comma(pre, call_func(c, std::move(full), loc));
}

Expr* Parser::raw_storage(Expr*& obj, SrcLoc loc) {
    Type* cls = obj->ty;
    if (!cls->is_class() || !cls->needs_zero_init() || !obj->is_lvalue()) return nullptr;
    Expr* pre = nullptr;
    if (!is_simple_lvalue(obj)) pre = pin_address(obj, loc);
    return comma(pre, zero_owning(cls, obj, loc));
}

Expr* Parser::zero_owning(Type* cls, Expr* obj, SrcLoc loc) {
    if (cls->sd->vbases.empty() && !cls->zero_parts()) {
        if (cls->size > 512)
            return rt_call("memset", {un(ExprKind::Cast, ptr(void_type), addr_of(obj)), int_lit(0, int_type, loc),
                                      int_lit(cls->size, ulong_type, loc)}, loc);
        return bin(ExprKind::Assign, cls, obj, mk(ExprKind::InitList, cls, loc));
    }
    Expr* seq = nullptr;
    for (const BaseSpec& b : cls->sd->bases)
        if (!b.is_virtual && b.ty->needs_zero_init())
            seq = comma(seq, zero_owning(b.ty, member(obj, b.offset, b.ty), loc));
    for (const Field& f : cls->sd->fields) {
        if ((!cls->sd->vbases.empty() && f.variant) || !f.ty->needs_zero_init()) continue;
        Expr* m = member(obj, f.offset, f.ty);
        seq = comma(
            seq, f.ty->is_struct() && !f.variant && f.ty->sd->vbases.empty()
                     ? zero_owning(f.ty, m, loc)
                     : bin(ExprKind::Assign, f.ty, m, mk(ExprKind::InitList, f.ty, loc))
        );
    }
    return seq ? seq : int_lit(0, int_type, loc);
}

static bool trivial_copy(Type* t, Vec<const StructDef*>& open, SpecialMember want = SpecialMember::None);
static bool trivial_copy_parts(StructDef* sd, Vec<const StructDef*>& open, SpecialMember want = SpecialMember::None);
static bool trivial_member_class(StructDef* sd, Vec<const StructDef*>& open, SpecialMember want);
static thread_local bool tc_unsure = false;
static bool trivial_copy_class(StructDef* sd, Vec<const StructDef*>& open, SpecialMember want = SpecialMember::None) {
    if (want != SpecialMember::None) return trivial_member_class(sd, open, want);
    if (u8 m = __atomic_load_n(&sd->tc_memo, __ATOMIC_RELAXED)) return m == 2;
    if (std::ranges::contains(open, sd)) return tc_unsure = true, false;
    bool outer = tc_unsure;
    tc_unsure = !sd->complete;
    bool r = !sd->polymorphic && none_of(sd->methods, [&](Func* m) {
        return !m->defaulted && !m->ineligible && special_member_kind(sd, m) != SpecialMember::None;
    }) && trivial_copy_parts(sd, open, want);
    if (!tc_unsure) __atomic_store_n(&sd->tc_memo, u8(r ? 2 : 1), __ATOMIC_RELAXED);
    tc_unsure |= outer;
    return r;
}
static bool trivial_member_class(StructDef* sd, Vec<const StructDef*>& open, SpecialMember want) {
    if (sd->polymorphic || std::ranges::contains(open, sd)) return false;
    using S = SpecialMember;
    auto deleted = [&](S k) {
        return sd->sm.del(sm_bit(k));
    };
    u8 kinds = special_kinds(sd, false);
    auto declared = [&](S k) { return deleted(k) || has_kind(kinds, k); };
    S k = want;
    if (want == S::MoveCtor && !declared(S::MoveCtor) && no_implicit_move(sd)) k = S::CopyCtor;
    if (want == S::MoveAssign && !declared(S::MoveAssign) && no_implicit_move(sd)) k = S::CopyAssign;
    if ((k == S::CopyCtor || k == S::CopyAssign) && !declared(k) && (declared(S::MoveCtor) || declared(S::MoveAssign)))
        return false;
    if (deleted(k)) return false;
    for (Func* m : sd->methods)
        if (!m->defaulted && special_member_kind(sd, m) == k && !m->ineligible) return false;
    return trivial_copy_parts(sd, open, k);
}
static bool trivial_copy_parts(StructDef* sd, Vec<const StructDef*>& open, SpecialMember want) {
    if (sd->polymorphic || std::ranges::contains(open, sd)) return false;
    open.push_back(sd);
    bool ok = true;
    for (const BaseSpec& b : sd->bases)
        if (ok && (!b.ty->sd->complete || !trivial_copy_class(b.ty->sd, open, want)))
            ok = false, tc_unsure |= !b.ty->sd->complete;
    for (const Field& f : sd->fields)
        if (ok && !trivial_copy(f.ty, open, want)) ok = false;
    open.pop_back();
    return ok;
}
static bool trivial_copy(Type* t, Vec<const StructDef*>& open, SpecialMember want) {
    if (t->is_owning()) return false;
    if (t->kind == TypeKind::Array) return trivial_copy(t->base, open, want);
    if (t->is_struct()) return trivial_copy_class(t->sd, open, want);
    return true;
}
static bool trivial_copy(Type* t) {
    Vec<const StructDef*> open;
    return trivial_copy(t, open);
}
static bool trivial_copy_parts(StructDef* sd, SpecialMember want = SpecialMember::None) {
    Vec<const StructDef*> open;
    return trivial_copy_parts(sd, open, want);
}

bool Parser::trivial_copy_type(Type* t) { return trivial_copy(t); }
bool Parser::trivial_special_type(Type* t, int which) {
    Vec<const StructDef*> open;
    return trivial_copy(t, open, (SpecialMember)which);
}

#if FTLC_CUDA
bool Parser::value_in_varargs(const Type* t) {
    if (!t->is_struct() || !cxx()) return t->is_struct();
    Type* cls = const_cast<Type*>(t);
    auto trivial = [&](SpecialMember k) { return trivial_special_type(cls, int(k)); };
    return trivially_destructible(cls)
        && (trivial_copy_type(cls) || (trivial(SpecialMember::CopyCtor) && trivial(SpecialMember::MoveCtor)));
}

#endif
bool Parser::packable(Type* t) {
    t = t->elem();
    StructDef* sd = t->is_struct() ? t->sd : nullptr;
    if (sd) return sd->pod_layout || (sd->packed_layout && !sd->pragma_pack && !sd->unpacked_member);
    return !t->is_owning() && t->kind != TypeKind::Ref;
}

Func* Parser::elem_copy_helper(Type* et, bool construct, Type* whole, const Expr* use) {
    HelperFn h(*this, String(construct ? "__ftl_copyc<" : "__ftl_copy<") + type_key(et) + ">", void_type,
               {ptr(et), ptr(et), long_type, long_type}, {"d", "s", "n", "step"});
    Func* f = h.f;
    if (!h.made) return f;
    Override<u32> uneval(decltype_depth_, 0);
    SrcLoc loc{};
    Var* i = new_temp(long_type, loc);
    Stmt* loop = count_loop(i, f->params[2], loc);
    Expr* d = index(var_ref(f->params[0], loc), var_ref(i, loc), loc);
    Expr* src = index(
        var_ref(f->params[1], loc), binary(ExprKind::Mul, var_ref(i, loc), var_ref(f->params[3], loc), loc), loc
    );
    usize tm = temps_.size();
    usize mark = live_.size();
    if (construct && has_exc_ && cxx() && et->is_struct() && elem_needs_dtor(et)) {
        live_.push_back({f->params[0], depth(), true, false, true, i});
    }
    ElemCopyUse saved_use = elem_copy_use_;
    elem_copy_use_ = {whole, use, construct, h.saved_fn};
    Expr* copy = et->is_class() ? copy_into(d, src, loc, construct, InitKind::Direct, CopyPart{.src_const = true}) : nullptr;
    loop->body = expr_stmt(with_temps(tm, copy ? copy : copy_owning(d, src, loc, construct)), loc);
    elem_copy_use_ = saved_use;
    live_.resize(mark);
    Stmt* b = block_of({loop}, loc);
    f->body = b;
    return f;
}

bool Parser::declares_copy_assign(const Vec<Func*>& ops, Type* cls) {
    return any_of(ops, [&](Func* f) { return is_assign(special_member_kind(cls->sd, f)); });
}

bool Parser::is_move_source(const Expr* e) {
    for (;;) {
        if (is_rvalue(const_cast<Expr*>(e)) || e->xvalue) return true;
        if (e->kind == ExprKind::Comma && e->b) e = e->b;
        else if (e->kind == ExprKind::Member && e->a) e = e->a;
        else if (e->kind == ExprKind::Deref && e->a && e->a->kind == ExprKind::Add && e->a->a) e = e->a->a;
        else return false;
    }
}

Expr* Parser::copy_array(Expr* dst, Expr* src, SrcLoc loc, bool construct, bool nested, CopyPart part) {
    Type* at = dst->ty;
    bool by_template = !construct && cxx() && at->elem()->is_struct() && (src->xvalue || comma_last(src)->xvalue)
        && ((special_deleted(at, false, true) && template_assigns(at)) || parts_template_assigned(at->elem()->sd));
    if (trivial_copy(at) && !by_template) return bin(ExprKind::Assign, at, dst, src);
    Type* et = at->base;
    Expr* seq = nullptr;
    bool xv = src->xvalue || comma_last(src)->xvalue;
    if (!is_pure(src) || !src->is_lvalue()) seq = pin_address(src, at, loc);
    if (!dst->is_lvalue() || !is_pure(dst)) seq = comma(seq, pin_address(dst, at, loc));
    if (construct && !nested && at->needs_zero_init())
        seq = comma(seq, bin(ExprKind::Assign, at, dst, mk(ExprKind::InitList, at, loc)));
    if (cxx() && et->is_class() && at->count > 8) {
        bool c = part.src_const && !xv;
        Func* h = copy_array_helper(et, construct, xv, c);
        Expr* d = un(ExprKind::Cast, ptr(et), addr_of(dst));
        Expr* s = un(ExprKind::Cast, ptr(c ? Types::qual(et, Type::cv_const) : et), addr_of(src));
        return comma(seq, call(h, {d, s, int_lit(at->count, long_type)}, loc));
    }
    usize live_mark = live_.size();
    for (i64 i = 0; i < at->count; ++i) {
        Expr* di = index(dst, int_lit(i, long_type), loc);
        Expr* vi = index(src, int_lit(i, long_type), loc);
        vi->xvalue = xv;
        if (part.src_const && !xv && et->is_class()) vi->ty = Types::qual(et, Type::cv_const);
        usize tm = temps_.size();
        if (i && construct && et->elem()->is_class())
            track_constructed(seq, index(dst, int_lit(i - 1, long_type), loc), et, loc);
        if (et->is_class()) seq = comma(seq, element_full_expr(copy_into(di, vi, loc, construct, InitKind::Direct, part), tm));
        else if (et->kind == TypeKind::Array) seq = comma(seq, copy_array(di, vi, loc, construct, true, part));
        else if (xv && !(et->cv & Type::cv_const) && et->is_owning())
            vi->xvalue = false, seq = comma(seq, assign(di, steal_owning(vi, loc)));
        else seq = comma(seq, copy_owning(di, vi, loc, construct));
    }
    live_.resize(live_mark);
    return seq ? seq : cast(int_lit(0, int_type, loc), void_type);
}

#if FTLC_CUDA
bool Parser::copy_takes_const(Type* t, bool assign) {
    t = t->elem();
    if (!t->is_struct() || !t->sd || t->sd->is_union) return true;
    const SpecialMember kind = assign ? SpecialMember::CopyAssign : SpecialMember::CopyCtor;
    bool declared = false;
    for (Func* m : t->sd->methods) {
        if (m->implicit || special_member_kind(t->sd, m) != kind) continue;
        Type* p = m->ty->params[m->hidden];
        if (p->kind != TypeKind::Ref || p->copy_in || ((p->base->cv | p->pcv) & Type::cv_const)) return true;
        declared = true;
    }
    return !declared && implicit_copy_takes_const(t, assign);
}

#endif
bool Parser::implicit_copy_takes_const(Type* cls, bool assign) {
    uptr key = reinterpret_cast<uptr>(cls->sd) * 2 + assign;
    if (auto it = copy_takes_const_.find(key); it != copy_takes_const_.end()) return it->second;
    copy_takes_const_[key] = true;
#if FTLC_CUDA
    auto takes_const = [&](const auto& part) { return copy_takes_const(part.ty, assign); };
    bool r = std::ranges::all_of(cls->sd->bases, takes_const) && std::ranges::all_of(cls->sd->vbases, takes_const)
        && std::ranges::all_of(cls->sd->fields, [&](const Field& f) { return f.variant || takes_const(f); });
#else
    SpecialMember copy = assign ? SpecialMember::CopyAssign : SpecialMember::CopyCtor;
    auto part = [&](Type* t) {
        t = t->elem();
        if (!t->is_struct() || !t->sd || t->sd->is_union) return true;
        bool declared = false;
        for (Func* m : t->sd->methods) {
            if (m->implicit || special_member_kind(t->sd, m) != copy) continue;
            Type* p = m->ty->params[m->hidden];
            if (p->kind != TypeKind::Ref || p->copy_in || ((p->base->cv | p->pcv) & Type::cv_const)) return true;
            declared = true;
        }
        return !declared && implicit_copy_takes_const(t, assign);
    };
    bool r = std::ranges::all_of(cls->sd->bases, [&](const BaseSpec& b) { return part(b.ty); })
        && std::ranges::all_of(cls->sd->vbases, [&](const VBase& v) { return part(v.ty); })
        && std::ranges::all_of(cls->sd->fields, [&](const Field& f) { return f.variant || part(f.ty); });
#endif
    copy_takes_const_[key] = r;
    return r;
}

bool Parser::deleted_copy_member(StructDef* sd, bool construct, bool move) {
    if (move) {
        u8 kinds = special_kinds(sd, false);
        if (has_kind(kinds, construct ? SpecialMember::MoveCtor : SpecialMember::MoveAssign)
            || sd->sm.del(construct ? SmMoveCtor : SmMoveAssign) || !no_implicit_move(sd))
            return sd->sm.del(construct ? SmMoveCtor : SmMoveAssign);
    }
    return sd->sm.del(construct ? SmCopyCtor : SmCopyAssign);
}

bool Parser::special_part_hidden(StructDef* sd, Type* t, bool construct, bool mv, u8 min_access) {
    t = t->elem();
    if (!t->is_struct() || !t->sd || !t->sd->user_class) return false;
    if (auto it = befrienders_.find(plain_name(sd->name)); it != befrienders_.end() && std::ranges::contains(it->second, t->sd))
        return false;
    SpecialMember k = construct ? (mv ? SpecialMember::MoveCtor : SpecialMember::CopyCtor)
                                : (mv ? SpecialMember::MoveAssign : SpecialMember::CopyAssign);
    if (mv && !has_kind(special_kinds(t->sd, true), k) && no_implicit_move(t->sd))
        k = construct ? SpecialMember::CopyCtor : SpecialMember::CopyAssign;
    for (Func* f : t->sd->methods)
        if (!f->implicit && special_member_kind(t->sd, f) == k && f->access >= min_access) return true;
    return false;
}
bool Parser::parts_hidden(StructDef* sd, bool construct, bool move) {
    return any_of(sd->bases, [&](const BaseSpec& b) { return special_part_hidden(sd, b.ty, construct, move, 2); })
        || any_of(sd->fields, [&](const Field& f) {
               return !f.variant && f.ty->kind != TypeKind::Ref && special_part_hidden(sd, f.ty, construct, move && !f.is_const, 1);
           });
}

bool Parser::template_assigns(Type* t) {
    t = t->elem();
    return t->is_struct() && t->sd->user_class && t->sd->complete && !(t->cv & Type::cv_const)
        && any_of(t->sd->member_templates, [](TemplateDef* d) { return d->name == S_assign; })
        && trait_value("is_move_assignable", {t});
}

bool Parser::parts_template_assigned(StructDef* sd) {
    auto taken = [&](Type* t) {
        t = t->elem();
        return t->is_struct() && t->sd->user_class && t->sd->complete
            && ((special_deleted(t, false, true) && template_assigns(t)) || parts_template_assigned(t->sd));
    };
    return any_of(sd->bases, [&](const BaseSpec& b) { return taken(b.ty); })
        || any_of(sd->fields, [&](const Field& f) { return !f.variant && f.ty && taken(f.ty); });
}

bool Parser::implicit_special_deleted(StructDef* sd, bool construct, bool move) {
    auto hidden = [&](Type* t, bool mv, u8 min_access) { return special_part_hidden(sd, t, construct, mv, min_access); };
    auto refused = [&](Type* t, bool mv, u8 min_access) {
        return (hidden(t, mv, min_access) || special_deleted(t, construct, mv)) && (construct || !mv || !template_assigns(t));
    };
    for (const BaseSpec& b : sd->bases)
        if (refused(b.ty, move, 2)) return true;
    int which = construct ? (move ? 2 : 1) : (move ? 4 : 3);
    for (const Field& f : sd->fields) {
        if (construct && !move && f.ty->kind == TypeKind::Ref && f.ty->rref) return true;
        if (!construct && !f.variant && (f.ty->kind == TypeKind::Ref || (f.is_const && !f.ty->elem()->is_struct()))) return true;
        if ((sd->is_union || f.variant) && !trivial_special_type(f.ty, which)) return true;
        if (!f.variant && f.ty->kind != TypeKind::Ref
            && refused(f.ty, move && !f.is_const, 1))
            return true;
    }
    return false;
}

bool Parser::default_ctor_deleted_by_parts(Type* t) {
    StructDef* sd = t->sd;
    if (sd->std_vector || sd->std_string || sd->vec_members || sd->str_view || sd->is_closure) return false;
    if (auto it = default_ctor_parts_.find(sd); it != default_ctor_parts_.end()) return it->second;
    default_ctor_parts_[sd] = false;
    auto union_deleted = [&](const StructDef* u) {
        bool init = false, nontrivial = false;
        for (const Field& f : u->fields) {
            init |= f.init || f.init_pos;
            nontrivial |= f.ty && !trivially_default_constructible(f.ty, false, false);
        }
        return nontrivial && !init;
    };
    auto part_ill_formed = [&](Type* p, bool c, bool base = false) {
        Type* e = p->elem();
        if (!e->is_struct() || p->kind == TypeKind::Ref || c) return default_init_ill_formed(p, c);
        if (base && e->sd->is_closure && !sd->user_class) return false;
        if (e->sd == sd || (p->kind == TypeKind::Array && p->count == 0)) return false;
        return default_ctor_deleted(e) || (sd->user_class && default_ctor_inaccessible(sd, e->sd, base));
    };
    bool r = sd->is_union ? union_deleted(sd)
                          : any_of(sd->bases, [&](const BaseSpec& b) { return part_ill_formed(b.ty, false, true); })
            || any_of(sd->fields, [&](const Field& f) {
                   if (f.variant)
                       return f.anon_of && f.anon_of->is_union && union_deleted(f.anon_of);
                   return f.ty && !f.init && !f.init_pos && f.name && part_ill_formed(f.ty, f.is_const);
               });
    if (sd->complete) default_ctor_parts_[sd] = r;
    else default_ctor_parts_.erase(sd);
    return r;
}

bool Parser::default_ctor_inaccessible(const StructDef* sd, StructDef* e, bool base) {
    if (!e->user_class || e->friends_unknown) return false;
    for (Type* o = sd->outer; o && o->is_struct() && o->sd; o = o->sd->outer)
        if (o->sd == e) return false;
    for (const auto& [name, v] : befrienders_)
        if (std::ranges::contains(v, e)) return false;
    for (Func* m : e->methods)
        if (m->is_ctor && !m->implicit && !m->tmpl_inst && m->defaults_from(0))
            return m->access == 2 || (m->access == 1 && !base);
    return false;
}

bool Parser::implicit_default_ctor_deleted(Type* t) {
    for (Func* m : t->sd->methods)
        if (m->is_ctor && !m->implicit && !m->tmpl_inst && m->defaults_from(0)) return m->defaulted && default_ctor_deleted_by_parts(t);
    return !has_user_ctor(t) && default_ctor_deleted_by_parts(t);
}

bool Parser::default_ctor_deleted(Type* t) {
    StructDef* sd = t->sd;
    if (deleted_default_ctors_.contains(sd) || sd->sm.del(SmCtor)) return true;
    bool own = deleted_ctor_classes_.contains(sd);
    for (Func* m : sd->methods)
        if (m->is_ctor && !m->implicit && !m->tmpl_inst) {
            own = true;
            if (m->defaults_from(0)) return m->defaulted && default_ctor_deleted_by_parts(t);
        }
    bool tmpl = any_of(sd->member_templates, [](TemplateDef* td) { return td->is_ctor; });
    if ((own || tmpl || (sd->sm.constraint & SmCtor)) && !sd->inherit_ctors
        && none_of(sd->member_templates, [](TemplateDef* td) {
               return td->is_ctor && (!td->pattern || td->pattern->kind != TypeKind::Func || td->pattern->params.empty()
                                      || unref(td->pattern->params.back())->pack);
           }))
        return true;
    if (tmpl && !sd->inherit_ctors) {
        Vec<Func*> cs;
        Vec<Expr*> none;
        softly([&] { return add_member_templates(t, sd->name, none, cs, false), true; });
        if (cs.empty()) return true;
    }
    if (has_user_ctor(t)) return false;
    return default_ctor_deleted_by_parts(t);
}

bool Parser::special_deleted(Type* t, bool construct, bool move) {
    t = t->elem();
    if (!t->is_class() || !t->sd) return false;
    StructDef* m = t->sd;
    if (deleted_copy_member(m, construct, move)) return true;
    u8 key = u8((construct ? 2 : 0) + (move ? 1 : 0));
    if (auto it = m->complete ? special_deleted_.find(m) : special_deleted_.end();
        it != special_deleted_.end() && (it->second >> (2 * key) & 1))
        return it->second >> (2 * key + 1) & 1;
    bool r = special_deleted_uncached(m, construct, move);
    if (m->complete) special_deleted_[m] |= u8((1 | (r ? 2 : 0)) << (2 * key));
    return r;
}

bool Parser::special_deleted_uncached(StructDef* m, bool construct, bool move) {
    SpecialMember mk = construct ? SpecialMember::MoveCtor : SpecialMember::MoveAssign;
    if (move && no_implicit_move(m) && !has_kind(special_kinds(m, false), mk)) move = false;
    SpecialMember k = move ? mk : construct ? SpecialMember::CopyCtor : SpecialMember::CopyAssign;
    for (Func* f : m->methods)
        if (!f->defaulted && !f->implicit && special_member_kind(m, f) == k) return false;
    if (move && implicit_special_deleted(m, construct, true)) move = false;
    return implicit_special_deleted(m, construct, move);
}

Func* Parser::check_assign_choice(Type* cls, Func* f, Expr* dst, SrcLoc loc, Expr* src) {
    bool xv = src && (src->xvalue || comma_last(src)->xvalue);
    if (src && f->cls && f->cls->is_struct() && f->cls->sd == cls->sd && !in_runtime()
        && src->ty->is_struct() && src->ty->sd == cls->sd && special_member_kind(cls->sd, f) != SpecialMember::None
        && (xv || !is_move_source(src))
        && ((f->defaulted && implicit_special_deleted(cls->sd, false, special_member_kind(cls->sd, f) == SpecialMember::MoveAssign)
             && (special_member_kind(cls->sd, f) != SpecialMember::MoveAssign || special_deleted(cls, false, false)))
            || (special_member_kind(cls->sd, f) == SpecialMember::CopyAssign && xv && !obj_const(src)
                && cls->sd->sm.del(SmMoveAssign)))) {
        if (sfinae_fails()) return f;
        diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, cls}});
        fatal(loc, "call to deleted copy assignment operator of '{}'", Types::display(cls));
    }
    if (src && f->defaulted && f->cls && f->cls->sd == cls->sd
        && special_member_kind(cls->sd, f) == SpecialMember::MoveAssign && implicit_special_deleted(cls->sd, false, true)) {
        Vec<Func*> rest = methods_named(cls->sd, S_assign);
        std::erase(rest, f);
        Vec<Expr*> a{dst, src};
        if (Func* g = pick_overload(rest, a, loc, nullptr, 0)) f = g;
    }
    if (f->cls && f->cls->is_struct() && f->cls->sd == cls->sd) check_func_access(cls, f, loc);
    if (f->ref_qual == 1 && !f->const_method && cxx() && cls->sd->user_class && (dst->xvalue || is_rvalue(dst))) {
        if (sfinae_fails()) return f;
        fatal(loc, "cannot call '&'-qualified member function 'operator=' on an rvalue '{}'",
              Types::display(cls));
    }
    return f;
}

Func* Parser::member_template_takes(Type* cls, bool construct, Expr* dst, Expr* src, bool rref, bool cnst) {
    Vec<Expr*> a{dst, src};
    Vec<Expr*> one{src};
    Vec<Func*> tmpls;
    add_member_templates(cls, construct ? cls->sd->name : S_assign, construct ? one : a, tmpls, !construct);
    Func* f = nullptr;
    if (tmpls.empty() || !softly([&] { return (f = pick_overload(tmpls, a, {}, nullptr, 0)) != nullptr; }))
        return nullptr;
    Type* p = f->ty->params.size() > f->hidden ? f->ty->params[f->hidden] : nullptr;
    bool takes = p && f->cls && f->cls->sd == cls->sd && p->kind == TypeKind::Ref && !p->copy_in && p->rref == rref
#if FTLC_CUDA
        && p->base->is_struct() && p->base->sd == cls->sd
        && (obj_vol(src) || bool((p->pcv | p->base->cv) & Type::cv_const) == cnst);
#else
        && p->base->is_struct() && p->base->sd == cls->sd && bool((p->pcv | p->base->cv) & Type::cv_const) == cnst;
#endif
    return takes ? f : nullptr;
}

Expr* Parser::copy_into(Expr* dst, Expr* src, SrcLoc loc, bool construct, InitKind ik, CopyPart part) {
    bool copy_init = ik == InitKind::Copy;
    Type* cls = dst->ty;
    if (!src->ty->is_struct() && src->kind != ExprKind::InitList && is_i128(cls))
        src = to_i128(src, cls);
    else if (is_sf(cls) && !same_sf(src->ty, cls) && (src->ty->is_arith() || is_sf(src->ty)))
        src = to_sf(src, cls);
    if (cxx() && cls->is_struct() && cls->sd && !cls->sd->complete) {
        complete_lazy(cls);
        if (!cls->sd->complete && !std::ranges::contains(defining_, cls->sd))
            diag_kind(DiagKind::IncompleteType, {{DiagEntity::Type, cls}}),
                fatal(loc, "copy of incomplete type '{}'", Types::display(cls));
    }
    if (!res_classes_.empty() && cls->is_class()) check_resource_copy(cls, dst, src, loc, construct);
    if (is_function_wrapper(cls) && !cls->sd->bases.empty() && src->ty->is_struct()
        && src->ty->sd == cls->sd) {
        if ((construct ? cls->sd->sm.del(SmCopyCtor) : cls->sd->sm.del(SmCopyAssign)) && !is_move_source(src)) {
            diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, cls}});
            copied_var_entity(src);
            fatal(loc, "call to deleted {} of '{}'", construct ? "copy constructor" : "copy assignment operator",
                  Types::display(cls));
        }
        Type* b = cls->sd->bases[0].ty;
        bool rv = is_rvalue(src);
        Expr* s = un(ExprKind::Deref, b, cast(addr_of(materialize(src)), ptr(b)));
        s->xvalue = rv;
        Var* p = new_temp(ptr(cls), loc);
        Expr* setp = assign(var_ref(p, loc), addr_of(materialize(dst)));
        return comma(
            comma(setp, copy_into(un(ExprKind::Deref, b, cast(var_ref(p, loc), ptr(b))), s, loc, construct)),
            un(ExprKind::Deref, cls, var_ref(p, loc))
        );
    }
    bool other_class =
        src->ty->is_struct() && cls->is_struct() && src->ty->sd != cls->sd && !is_base_of(cls, src->ty, nullptr);
    if (cxx() && (!src->ty->is_struct() || other_class) && src->kind != ExprKind::InitList && has_user_ctor(cls)) {
        Vec<Expr*> one{src};
        if (construct) {
            if (Expr* c = Parser::construct(cls, dst, one, loc, ik)) return c;
        } else {
            Var* t = new_temp(cls, loc);
            if (Expr* c = Parser::construct(cls, var_ref(t, loc), one, loc, ik)) {
                temp_dtor(t);
                return comma(c, copy_into(dst, var_ref(t, loc), loc, false));
            }
        }
    }
    if (src->ty->is_class() && src->ty->sd != cls->sd) {
        if (cls->is_struct() && is_base_of(cls, src->ty, nullptr)) check_base_access(cls, src->ty, loc);
        bool rv = cxx() && is_rvalue(src);
        Expr* p = upcast(addr_of(materialize(src)), cls, true);
        src = un(ExprKind::Deref, cls, p);
        src->xvalue = rv;
    }
    bool xv = src->xvalue || comma_last(src)->xvalue, mv = xv && !obj_const(src);
    bool ms = !xv && cls->is_struct() && is_move_source(src), xpart = ms && !is_rvalue(src);
    bool dmv = mv || (xpart && !obj_const(src));
    auto copies_rvalue = [&] {
        return dmv && no_implicit_move(cls->sd)
            && !has_kind(special_kinds(cls->sd, false), construct ? SpecialMember::MoveCtor : SpecialMember::MoveAssign);
    };
    auto by_parts = [&] {
        return !copies_rvalue() && !deleted_copy_member(cls->sd, construct, dmv) && !trivial_copy(cls) && !cls->sd->is_union
            && none_of(cls->sd->fields, [](const Field& f) { return f.variant; })
            && !parts_hidden(cls->sd, construct, false) && !parts_hidden(cls->sd, construct, dmv);
    };
    bool del_xv = (mv || (!xv && !obj_const(src))) && cxx() && cls->is_struct() && cls->sd
        && !cls->sd->member_templates.empty()
        && special_deleted(cls, construct, mv);
    if (cxx() && cls->is_struct() && cls->sd && (xv || xpart || !ms)
        && special_deleted(cls, construct, dmv) && (mv || !xpart || special_deleted(cls, construct, false))
        && (soft_depth > 0 || !by_parts())
        && !(del_xv && (!in_runtime() || (cls->sd->user_class && (construct ? template_moves(cls) : mv)))
             && member_template_takes(cls, construct, dst, src, mv, false))) {
        if (!loc.line && elem_copy_use_.whole && elem_copy_use_.src && elem_copy_use_.src->loc.line)
            elem_copy_error(cls);
        diag_kind(DiagKind::DeletedFunction, {{DiagEntity::Type, cls}});
        copied_var_entity(src);
        bool m = mv && cls->sd->sm.del(construct ? SmMoveCtor : SmMoveAssign);
        u8 bit = construct ? (m ? SmMoveCtor : SmCopyCtor) : (m ? SmMoveAssign : SmCopyAssign);
        fatal(loc, "call to deleted {} {} of '{}'{}", m ? "move" : "copy", construct ? "constructor" : "assignment operator",
              Types::display(cls), deleted_special_reason(cls, bit));
    }
    if (copy_init && construct && cxx() && cls->is_struct() && cls->sd->user_class && !in_runtime()) {
        bool any = false, implicit_one = false;
        for (Func* m : cls->sd->methods)
            if (SpecialMember k = special_member_kind(cls->sd, m); k == SpecialMember::CopyCtor || k == SpecialMember::MoveCtor)
                any = true, implicit_one |= !m->is_explicit;
        if (any && !implicit_one) {
            Vec<Expr*> a{src};
            if (!special_deleted(cls, true, false))
                if (Expr* c = Parser::construct(cls, dst, a, loc, ik)) return c;
            if (sfinae_fails()) return dst;
            fatal(loc, "no matching constructor for copy-initialization of '{}'", Types::display(cls));
        }
    }
    bool triv = trivial_copy(cls);
    if (triv && !construct && mv && cxx() && cls->is_struct() && cls->sd->user_class)
        triv = !del_xv && !parts_template_assigned(cls->sd);
    if (cxx() && triv && empty_class(cls))
        return comma(cast(src, void_type), dst);
    bool resolve = construct && cxx() && cls->is_struct() && cls->sd->user_class && deleted_ctor_classes_.contains(cls->sd);
#if FTLC_CUDA
    bool src_c = obj_const(src), src_v = obj_vol(src);
#else
    bool src_c = obj_const(src);
#endif
    if (cxx() && (!in_runtime() || (!construct && del_xv && mv)) && !part.src_const
        && (!part.subobject || (!construct && del_xv && mv)) && cls->is_struct() && cls->sd->user_class
#if FTLC_CUDA
        && !cls->sd->member_templates.empty() && (src_v || (xv ? src_c || del_xv : !src_c && !is_rvalue(src)))
#else
        && !cls->sd->member_templates.empty() && (xv ? src_c || del_xv : !src_c && !is_rvalue(src))
#endif
        && none_of(cls->sd->member_templates, [](TemplateDef* td) { return td->runtime; })
        && none_of(cls->sd->methods, [&](Func* m) {
               SpecialMember k = special_member_kind(cls->sd, m);
               if (m->implicit || !(construct ? k == SpecialMember::CopyCtor || k == SpecialMember::MoveCtor
                                              : k == SpecialMember::CopyAssign || k == SpecialMember::MoveAssign))
                   return false;
               Type* p = m->ty->params.size() > m->hidden ? m->ty->params[m->hidden] : nullptr;
#if FTLC_CUDA
               if (src_v) return p && ((p->pcv | unref(p)->cv) & Type::cv_volatile);
#endif
               return !p || p->kind != TypeKind::Ref
                   || (p->rref == xv && bool((p->pcv | p->base->cv) & Type::cv_const) == src_c);
           })) {
        Vec<Expr*> a{dst, src};
        if (Func* f = member_template_takes(cls, construct, dst, src, xv, src_c); f && !f->is_explicit)
            return construct ? ctor_into(f, a, loc) : call_func(f, a, loc);
    }
    bool tm = construct && cxx() && cls->is_struct() && cls->sd->user_class && template_moves(cls);
    if (triv && !resolve && !tm) return bin(ExprKind::Assign, cls, dst, src);
    bool as_copy = false;
    if (construct) {
        Vec<Func*> ctors;
        for (Func* m : cls->sd->methods) {
            if (!m->is_ctor || m->tmpl_inst) continue;
            Type* p = m->ty->params.size() > m->hidden ? m->ty->params[m->hidden] : nullptr;
            if (p && p->kind == TypeKind::Ref) p = p->base;
            if (p && p->is_struct() && (p->sd == cls->sd || is_base_of(p, cls, nullptr))) ctors.push_back(m);
        }
        if (none_of(ctors, [&](Func* m) { return unref(m->ty->params[m->hidden])->sd == cls->sd; }))
            ctors.clear();
        tm &= ctors.empty();
        if ((!ctors.empty() || tm) && !cls->sd->member_templates.empty() && (tm || !in_runtime()) && !obj_const(src)
            && !part.src_const
            && none_of(cls->sd->member_templates, [](TemplateDef* td) { return td->runtime; })) {
            Vec<Expr*> one{src};
            add_member_templates(cls, cls->sd->name, one, ctors, false);
        }
        bool explicit_special = any_of(ctors, [&](Func* m) {
            return m->is_explicit && special_member_kind(cls->sd, m) != SpecialMember::None;
        });
        if (copy_init && cls->sd->user_class && erase_if(ctors, [](Func* m) { return m->is_explicit; }) && ctors.empty()
            && explicit_special) {
            if (sfinae_fails()) return dst;
            fatal(loc, "no matching constructor for copy-initialization of '{}'", Types::display(cls));
        }
        if (!ctors.empty()) {
            Vec<Expr*> a{dst, src};
            if (Func* f = pick_overload(ctors, a, loc, nullptr, 0)) {
                if (f->req_pos && !f->runtime && cxx() && !in_runtime())
                    pick_overload(ctors, a, loc, "constructor", cls->sd->name);
                if (f->access && !part.subobject && !part.member && f->cls->sd == cls->sd) check_func_access(cls, f, loc);
                Expr* c = ctor_into(f, a, loc);
                return part.subobject ? as_subobject(cls, c) : c;
            }
            if (auto it = cxx() && cls->sd->user_class && !in_runtime() ? deleted_fns_.find(ctors[0]->method) : deleted_fns_.end();
                it != deleted_fns_.end()) {
                Vec<Func*> dels;
                for (Func* d : it->second)
                    if (d->is_ctor && d->cls && d->cls->is_struct() && d->cls->sd == cls->sd) dels.push_back(d);
                Func* g = nullptr;
                Vec<Func*> all = dels;
                all.insert(all.end(), ctors.begin(), ctors.end());
                in_deleted_check_ = true;
                bool picked = softly([&] { return (g = pick_overload(all, a, loc, nullptr, 0)) != nullptr; });
                in_deleted_check_ = false;
                    if (picked && std::ranges::contains(dels, g)) {
                    if (sfinae_fails()) return dst;
                    deleted_call(g, loc, "constructor");
                }
            }
            if (cxx() && cls->sd->user_class && !in_runtime() && !part.subobject
                && any_of(ctors, [&](Func* m) { return !m->implicit && special_member_kind(cls->sd, m) != SpecialMember::None; })) {
                if (sfinae_fails()) return dst;
                fatal(loc, "no matching constructor for initialization of '{}'", Types::display(cls));
            }
        }
    } else {
        Vec<Func*> ops;
        collect_methods(cls, S_assign, ops);
        if (methods_named(cls->sd, S_assign).empty()) drop_base_copy_assigns(cls, ops);
        if (declares_copy_assign(ops, cls)) {
            Vec<Expr*> a{dst, src};
            if (has_member_templates(cls)) add_member_templates(cls, S_assign, a, ops, true);
            if (part.subobject || part.member) ops = ref_qual_viable(ops, dst, nullptr);
            if (Func* f = pick_overload(ops, a, loc, nullptr, 0)) {
                if (!part.subobject) f = check_assign_choice(cls, f, dst, loc, src);
                if (!f->default_assign || (!f->defaulted && f != fn_)) return call_func(f, a, loc);
                as_copy = special_member_kind(cls->sd, f) == SpecialMember::CopyAssign;
            }
        }
    }
    bool moving = cxx() && is_rvalue(src);
    bool steal_buffers = moving && !obj_const(src) && has_implicit_move_ctor(cls->sd);
    if (!part.subobject && (!moving || steal_buffers) && !unevaluated())
        if (Func* f = implicit_copy_fn(cls, moving, !construct); f && f != fn_) {
            Vec<Expr*> a{dst, src};
            return construct ? ctor_into(f, a, loc) : call_func(f, a, loc);
        }
    if (moving && !steal_buffers && !obj_const(src))
        for (Func* m : cls->sd->methods)
            if ((construct ? m->is_ctor : m->default_assign) && m->ty->params.size() > m->hidden
                && (m->defaulted || m->default_assign || (m->lazy && m->lazy->pos == 0))) {
                Type* p = m->ty->params[m->hidden];
                if (p->kind == TypeKind::Ref && p->rref && p->base->is_struct() && p->base->sd == cls->sd) steal_buffers = true;
            }
    bool no_move = false;
    if (moving && !steal_buffers) {
        no_move = no_implicit_move(cls->sd);
        if (has_kind(special_kinds(cls->sd, false), construct ? SpecialMember::MoveCtor : SpecialMember::MoveAssign)) no_move = false;
    }
    if (moving && !construct && !no_move && cxx() && implicit_assign_deleted(cls, true, true) && !implicit_assign_deleted(cls, false))
        no_move = true;
    if (moving && !no_move && cxx() && implicit_special_deleted(cls->sd, construct, true)) no_move = true, steal_buffers = false;
    bool const_rv = moving && cxx() && obj_const(src);
    no_move |= const_rv || as_copy;
    Expr* s = materialize(src);
    Expr* seq = nullptr;
    auto part_done = [&](usize tm, Expr* e) {
        if (construct || temps_.size() <= tm) return e;
        Expr* d = flush_inner_temps(tm);
        return d ? comma(cast(e, void_type), d) : e;
    };
    if (s->kind == ExprKind::Comma || !is_simple_lvalue(s)) seq = pin_address(s, cls, loc);
    if (!dst->is_lvalue() || !is_pure(dst->kind == ExprKind::Deref ? dst->a : dst))
        seq = comma(seq, pin_address(dst, cls, loc));
    bool top = !part.subobject;
    bool lib_nc = !part.src_const && !obj_const(src) && lib_tmpl(cls, "pair");
    bool src_const = (!moving || const_rv) && !lib_nc && (part.src_const || obj_const(src) || implicit_copy_takes_const(cls, !construct));
    if (construct && top && !cls->sd->vbases.empty()) seq = comma(seq, fill_vbptrs(cls, dst, dst, cls));
    CopyPart base_part{true, part.member, src_const};
    usize live_mark = live_.size();
    Vec<Pair<Expr*, bool>> done;
    auto copied = [&](Expr* part_obj, bool sub) {
        if (!construct || !cxx() || !has_exc_) return;
        Type* pt = part_obj->ty->elem();
        if (!trivial_copy(pt)) {
            for (auto& [d, dsub] : done) {
                usize n = live_.size();
                track_constructed(seq, d, d->ty, loc);
                if (dsub && live_.size() > n) live_.back().sub = true;
            }
            done.clear();
        }
        done.push_back({part_obj, sub});
    };
    auto copy_vbase = [&](const VBase& v) {
        Expr* d = vbase_lvalue(dst, v);
        Expr* sv = vbase_lvalue(s, v);
        if (src_const) sv->ty = Types::qual(sv->ty, Type::cv_const);
        sv->xvalue = (src->xvalue || moving) && !no_move;
        copied(d, true);
        usize tm = temps_.size();
        seq = comma(seq, part_done(tm, copy_into(d, sv, loc, construct, InitKind::Direct, base_part)));
    };
    if (top && construct)
        for (const VBase& v : cls->sd->vbases) copy_vbase(v);
    for (const BaseSpec& b : cls->sd->bases)
        if (b.is_virtual && !construct) {
            for (const VBase& v : cls->sd->vbases)
                if (v.ty->sd == b.ty->sd) copy_vbase(v);
        } else if (!b.is_virtual) {
            Expr* v = member(s, b.offset, src_const ? Types::qual(b.ty, Type::cv_const) : b.ty);
            v->xvalue = (src->xvalue || moving) && !no_move;
            Expr* d = member(dst, b.offset, b.ty);
            copied(d, true);
            usize tm = temps_.size();
            seq = comma(seq, part_done(tm, copy_into(d, v, loc, construct, InitKind::Direct, base_part)));
        }
    if (construct) seq = comma(seq, store_class_id(cls, dst));
    CopyPart member_part{false, true, src_const};
    const ThinVec<Field>& fields = cls->sd->fields;
    auto unsigned_of = [](u32 size) {
        return size == 1 ? uchar_type : size == 2 ? ushort_type : size == 4 ? uint_type : ulong_type;
    };
    auto runs = [&](const Field& f) {
        return f.bit_width && !f.in_union && !f.variant && !f.zero_size && !f.is_volatile && !f.ty->vol
            && !f.ty->atomic && f.ty->size <= 8;
    };
    for (usize fi = 0; fi < fields.size(); ++fi) {
        const Field& f = fields[fi];
        if (runs(f)) {
            usize first = fi;
            u32 unit = f.ty->size, start = f.bit_offset, end = f.bit_offset + f.bit_width;
            for (; fi + 1 < fields.size(); ++fi) {
                const Field& g = fields[fi + 1];
                if (!runs(g) || g.offset != f.offset || g.ty->size != unit || g.bit_offset < end) break;
                end = g.bit_offset + g.bit_width;
            }
            u64 lo = f.offset, hi = lo + unit;
            auto overlaps = [&](u64 at, u64 size) { return at < hi && lo < at + size; };
            bool whole = hi <= cls->size && !(!cls->sd->pod_layout && cls->sd->dsize && hi > cls->sd->dsize);
            for (const BaseSpec& b : cls->sd->bases) whole &= !overlaps(b.offset, b.ty->size);
            if (cls->sd->polymorphic) whole &= !overlaps(cls->sd->cid_offset, 8);
            for (const VBase& v : cls->sd->vbases)
                whole &= !overlaps(v.ptr_offset, target_ptr_size) && !overlaps(v.offset, v.ty->size);
            for (usize k = 0; k < fields.size() && whole; ++k)
                whole = (k >= first && k <= fi) || fields[k].zero_size
                    || !overlaps(fields[k].offset, fields[k].ty->size);
            if (whole) start = 0, end = unit * 8;
            Expr* d = member(dst, f.offset, unsigned_of(unit));
            Expr* v = member(s, f.offset, unsigned_of(unit));
            d->bit_width = v->bit_width = u8(end - start);
            d->bit_offset = v->bit_offset = u8(start);
            seq = comma(seq, assign(d, v));
            continue;
        }
        if (f.variant && !(f.ty->is_struct() && trivial_copy(f.ty))) continue;
        Type* ut = f.ty;
        if (f.bit_width && (ut->kind == TypeKind::Bool || ut->bitw) && ut->size <= 8) ut = unsigned_of(ut->size);
        Expr* d = member(dst, f.offset, ut);
        Expr* v = member(s, f.offset, src_const && ut->is_struct() && !f.is_mutable ? Types::qual(ut, Type::cv_const) : ut);
        d->in_union |= f.in_union, v->in_union |= f.in_union;
        if (f.bit_width && ut->size <= 8)
            d->bit_width = v->bit_width = f.bit_width, d->bit_offset = v->bit_offset = f.bit_offset;
        v->xvalue = (src->xvalue || moving) && !f.is_const && !no_move;
        if (construct && !f.ty->is_class() && f.ty->kind != TypeKind::Array && f.ty->needs_zero_init())
            seq = comma(seq, bin(ExprKind::Assign, f.ty, member(dst, f.offset, f.ty), mk(ExprKind::InitList, f.ty, loc)));
        if (f.ty->is_class() || f.ty->kind == TypeKind::Array) copied(d, false);
        usize tm = temps_.size();
        if (f.ty->is_class())
            seq = comma(seq, part_done(tm, copy_into(d, v, loc, construct, InitKind::Direct, member_part)));
        else if (f.ty->kind == TypeKind::Array)
            seq = comma(seq, part_done(tm, copy_array(d, v, loc, construct, false, member_part)));
        else if (f.ty->kind == TypeKind::Ref) {
            Expr* dp = mk(ExprKind::Member, f.ty, loc);
            dp->a = dst;
            dp->ival = f.offset;
            Expr* sp = mk(ExprKind::Member, f.ty, loc);
            sp->a = s;
            sp->ival = f.offset;
            seq = comma(seq, bin(ExprKind::Assign, f.ty, dp, sp));
        } else if (steal_buffers && !f.is_const && f.ty->is_owning()) {
            v->xvalue = false;
            seq = comma(seq, assign(d, steal_owning(v, loc)));
        } else {
            seq = comma(seq, copy_owning(d, v, loc, construct));
        }
    }
    live_.resize(live_mark);
    return comma(seq, dst);
}

Func* Parser::full_dtor_slow(Type* cls) {
    if (!cls->is_struct()) return nullptr;
    StructDef* sd = cls->sd;
    if (sd->dtor_checked) return sd->full_dtor;
    if (!sd->complete) return nullptr;
    for (const BaseSpec& b : sd->bases)
        if (b.ty->is_struct() && !b.ty->sd->complete) return nullptr;
    for (const Field& f : sd->fields)
        if (Type* t = f.ty->elem(); !f.variant && t->is_struct() && t->sd != sd && !t->sd->complete) return nullptr;
    sd->dtor_checked = true;
    bool needs = sd->dtor != nullptr;
    bool observable = needs;
    for (const BaseSpec& b : sd->bases)
        if (full_dtor(b.ty)) needs = true, observable |= b.ty->sd->dtor_observable;
    for (const VBase& v : sd->vbases)
        if (full_dtor(v.ty)) needs = true, observable |= v.ty->sd->dtor_observable;
    for (const Field& f : sd->fields) {
        if (f.variant) continue;
        Type* t = f.ty->elem();
        if (full_dtor(t)) needs = true, observable |= t->sd->dtor_observable;
        if (t->is_owning()) needs = true, observable |= t->is_vector() && destroy_runs_code(t);
    }
    sd->dtor_observable = observable;
    if (!needs) return nullptr;
    if (sd->dtor) return sd->full_dtor = sd->dtor;
    Vec<Var*> params;
    Func* f = make_method(cls, S_dtor, func(void_type, {}, false), params, false);
    f->ref_qual = 0;
    f->const_method = false;
    f->lazy = arena().make<LazyBody>(0, params);
    f->defaulted = f->implicit = true;
    f->is_noexcept = f->strict_noexcept = !dtor_may_throw(cls, false);
    sd->dtor = f;
    return sd->full_dtor = f;
}

Expr* Parser::destroy_members(Type* cls, Expr* obj, SrcLoc loc) {
    Vec<Pair<Expr*, bool>> parts;
    destroy_member_parts(cls, obj, loc, parts);
    bool throws = false;
    for (usize i = 0; i + 1 < parts.size(); ++i) throws |= parts[i].second;
    Expr* seq = nullptr;
    for (usize i = 0; i < parts.size(); ++i) {
        if (throws && parts[i].second && i + 1 < parts.size()) {
            Vec<Expr*> calls;
            calls_in(parts[i].first, calls);
            for (Expr* c : calls) {
                Vec<Pair<Expr*, bool>> again;
                Override saved(no_exc_check_, true);
                destroy_member_parts(cls, obj, loc, again);
                Expr* rest = nullptr;
                for (usize j = i + 1; j < again.size(); ++j) rest = comma(rest, again[j].first);
                c->b = comma(rest, c->b);
            }
        }
        seq = comma(seq, parts[i].first);
    }
    return seq;
}

void Parser::destroy_member_parts(Type* cls, Expr* obj, SrcLoc loc, Vec<Pair<Expr*, bool>>& parts) {
    Expr* seq = nullptr;
    auto flush = [&](Type* t) {
        if (seq) parts.push_back({seq, t && dtor_may_throw(t, true)});
        seq = nullptr;
    };
    auto& fs = cls->sd->fields;
    for (usize i = fs.size(); i-- > 0;) {
        const Field& f = fs[i];
        if (f.variant) continue;
        if (f.ty->is_class()) {
            if (full_dtor(f.ty)) seq = comma(seq, destroy(member(obj, f.offset, f.ty), false));
            flush(f.ty);
        } else if (f.ty->is_owning()) {
            seq = comma(seq, destroy_any(member(obj, f.offset, f.ty)));
        } else if (f.ty->kind == TypeKind::Array) {
            Type* et = f.ty->elem();
            if (!elem_needs_dtor(et)) continue;
            if (Expr* c = array_helper_call(member(obj, f.offset, f.ty), true, loc)) {
                seq = comma(seq, c);
                flush(et);
                continue;
            }
            auto each = [&](auto& self, Expr* a) -> void {
                for (i64 k = a->ty->count; k-- > 0;) {
                    Expr* e = index(a, int_lit(k, long_type), loc);
                    if (e->ty->kind == TypeKind::Array) self(self, e);
                    else seq = comma(seq, destroy_any(e)), flush(et);
                }
            };
            each(each, member(obj, f.offset, f.ty));
        }
    }
    flush(nullptr);
    auto& bs = cls->sd->bases;
    for (usize i = bs.size(); i-- > 0;)
        if (!bs[i].is_virtual && full_dtor(bs[i].ty))
            seq = comma(seq, as_subobject(bs[i].ty, destroy(member(obj, bs[i].offset, bs[i].ty), false))),
            flush(bs[i].ty);
    auto& vs = cls->sd->vbases;
    Expr* most = nullptr;
    for (usize i = vs.size(); i-- > 0;)
        if (full_dtor(vs[i].ty))
            most = comma(most, as_subobject(vs[i].ty, destroy(member(obj, vs[i].offset, vs[i].ty), false)));
    if (most && dtor_sub_)
        seq = comma(seq, when(bin(ExprKind::Eq, int_type, var_ref(dtor_sub_, loc), int_lit(0, int_type)), most, loc));
    flush(nullptr);
}

bool Parser::elem_needs_dtor(Type* t) { return (t->is_struct() && full_dtor(t)) || t->is_owning(); }
bool Parser::destroy_runs_code(Type* t) {
    for (t = t->elem(); t->is_vector(); t = t->base->elem()) {}
    if (!t->is_struct()) return false;
    if (!t->sd->complete) return true;
    return full_dtor(t) && t->sd->dtor_observable;
}
bool Parser::brings_program_code(Type* t, u32 depth) {
    for (;;) {
        if (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref || t->kind == TypeKind::Array) t = t->base;
        else if (t->is_vector()) t = t->base;
        else break;
    }
    if (t->kind == TypeKind::Func || t->kind == TypeKind::TParam || t->kind == TypeKind::Dep || depth > 8) return true;
    if (!t->is_struct() || t->is_string()) return false;
    StructDef* sd = t->sd;
    if (sd->user_class || sd->is_closure || sd->local_class) return true;
    auto args = [&](const ThinVec<PlainPair<u32, TArg>>& v) {
        for (const auto& [n, a] : v)
            if (a.fn() || a.obj() || a.tt() || (a.ty && brings_program_code(a.ty, depth + 1))) return true;
        return false;
    };
    return args(sd->bindings) || args(sd->primary_args);
}

Expr* Parser::destroy_any(Expr* obj) {
    if (obj->ty->is_class()) return destroy(obj, false);
    auto guarded = [&](Expr* test, Expr* free) -> Expr* {
        if (!is_simple_lvalue(obj)) return free;
        Expr* freed = cast(free, void_type);
        Expr* none = cast(int_lit(0, int_type), void_type);
        if (obj->ty->is_string())
            none = cast(
                comma(
                    comma(
                        assign(member(obj, str_off(HookId::str_data), long_type), int_lit(0, long_type)),
                        assign(member(obj, str_off(HookId::str_size), long_type), int_lit(0, long_type))
                    ),
                    assign(member(obj, str_off(HookId::str_cap), long_type), int_lit(0, long_type))
                ),
                void_type
            );
        return select(void_type, test, freed, none, obj->loc);
    };
    if (obj->ty->is_string()) {
        Override no_check(no_exc_check_, true);
        return guarded(
            bin(ExprKind::Lt, cmp_type(), cast(member(obj, str_flag_off(), schar_type), int_type),
                int_lit(0, int_type)),
            rt_call(HookId::rt_str_free, {addr_of(obj)}, obj->loc)
        );
    }
    if (!obj->ty->is_vector()) return nullptr;
    Type* et = vector_element(obj->ty);
    if (!elem_needs_dtor(et)) {
        Override no_check(no_exc_check_, true);
        return guarded(
            bin(ExprKind::Ne, cmp_type(), member(obj, vec_off(HookId::vec_data), long_type), int_lit(0, long_type)),
            rt_call(HookId::rt_vec_free, {cast(addr_of(obj), ptr(void_type))}, obj->loc)
        );
    }
    Func* f = nullptr;
    {
        HelperFn h(*this, "__ftl_destroy<" + type_key(et) + ">", void_type, {ptr(et), long_type}, {"p", "n"});
        f = h.f;
        if (h.made) {
            f->is_noexcept = true;
            f->strict_noexcept = et->is_struct() && dtor_may_throw(et, true);
            Override<u32> uneval(decltype_depth_, 0);
            SrcLoc loc{};
            Var* i = new_temp(long_type, loc);
            Stmt* loop = count_loop(i, h[1], loc);
            loop->body = expr_stmt(destroy_any(index(var_ref(h[0], loc), var_ref(i, loc), loc)), loc);
            f->body = block_of({loop}, loc);
        }
    }
    Var* pv = new_temp(ptr(obj->ty), obj->loc);
    Expr* set = assign(var_ref(pv, obj->loc), addr_of(obj));
    Expr* v = deref(var_ref(pv, obj->loc), obj->loc);
    Expr* elems = call(
        f,
        {member(v, vec_off(HookId::vec_data), ptr(et)),
         cast(member(deref(var_ref(pv, obj->loc), obj->loc), vec_off(HookId::vec_size), ulong_type), long_type)},
        obj->loc
    );
    Override no_check(no_exc_check_, true);
    return comma(
        comma(set, elems), rt_call(HookId::rt_vec_free, {cast(var_ref(pv, obj->loc), ptr(void_type))}, obj->loc)
    );
}

Expr* Parser::destroy(Expr* obj, bool is_virtual_call) {
    Func* d = full_dtor(obj->ty);
    if (!d) return nullptr;
    Vec<Expr*> args{obj};
    if (is_virtual_call && d->is_virtual) return virtual_call(d, args, obj->loc);
    return call_func(d, args, obj->loc);
}

void Parser::method_body(Func* f, Vec<Var*>& params, Type* cls) {
    Type* saved_class = cur_class_;
    cur_class_ = cls;
    struct NsRestore {
        u32& slot;
        u32 saved;
        ~NsRestore() { slot = saved; }
    } ns_restore{cur_ns_, cur_ns_};
    if (cxx() && cls->is_struct() && cls->sd) {
        const StructDef* top = cls->sd;
        while (top->outer && top->outer->is_struct() && top->outer->sd) top = top->outer->sd;
        u32 cns = top->ns;
        bool inside = false;
        for (u32 n = cns; n && n < nss_.size() && !inside; n = nss_[n].parent) inside = nss_[n].parent == cur_ns_;
        if (cns != cur_ns_ && inside) cur_ns_ = cns;
    }
    Func* saved_label_fn = enter_body(f, params);
    enter_class_scope(cls);
    auto bound_by_class = [&](usize i) {
        const auto& [sym, a] = f->lazy->bindings[i];
        for (Type* k = cls; k && k->is_struct() && k->sd; k = k->sd->outer)
            for (const auto& [s, c] : k->sd->bindings)
                if (s == sym)
                    return c.ty != a.ty || c.value != a.value || c.obj() != a.obj() || c.fn() != a.fn() || c.tt() != a.tt() ? 1 : 0;
        return -1;
    };
#if FTLC_CUDA
    auto nested_type = [&](u32 sym) {
        for (Type* k = cls; k && k->is_struct() && k->sd; k = k->sd->outer)
            if (k->sd->nested_named(sym)) return true;
        return false;
    };
    auto may_be_hidden = [&](usize i) {
        return f->tmpl_inst || !cls->sd->bases.empty() || nested_type(f->lazy->bindings[i].first);
    };
#endif
    bool rebind = false;
    for (usize i = 0, nb = f->lazy ? f->lazy->bindings.size() : 0; i < nb; ++i)
#if FTLC_CUDA
        if (int k = bound_by_class(i); k > 0 || (k < 0 && may_be_hidden(i))) {
#else
        if (int k = bound_by_class(i); k > 0 || (k < 0 && (f->tmpl_inst || !cls->sd->bases.empty()))) {
#endif
            u32 sym = f->lazy->bindings[i].first;
            Vec<Type*> bs;
            if (k > 0 || !f->tmpl_inst)
                for (const BaseSpec& b : cls->sd->bases)
                    if (!b.dependent) bs.push_back(b.ty);
            bool hidden = false;
            for (usize j = 0, direct = bs.size(); j < bs.size() && !hidden; ++j) {
                hidden = bs[j]->sd->nested_named(sym) || (j < direct && class_member_named(bs[j], sym));
                for (const BaseSpec& b : bs[j]->sd->bases)
                    if (!std::ranges::contains(bs, b.ty)) bs.push_back(b.ty);
            }
            if (hidden) continue;
            if (!rebind) push_scope(), rebind = true;
            bind_template_param(f->lazy->bindings[i].first, f->lazy->bindings[i].second);
        }
    if (cls->sd->local_class) push_scope();
    this_var_ = nullptr;
    declare_params(f, params);
    for (Var* p : params)
        if (p->name == S_this) {
            this_var_ = p;
            if (f->const_method) p->cv = Var::pointee_const;
            u8 tcv = (f->const_method ? Type::cv_const : 0) | (f->vol_method ? Type::cv_volatile : 0);
            if (tcv && cxx() && p->ty->kind == TypeKind::Ptr) p->ty = ptr(Types::qual(p->ty->base, tcv));
        }
    u32 fn_depth = depth();
    Stmt* outer = mk_stmt(StmtKind::Block, peek().loc());
    bool synthesized = pos_ == 0;
    usize body_from = pos_;
    SrcLoc loc = synthesized ? f->loc : peek().loc();
    usize init_mark = 0;
    bool fn_try_ctor = false;
    usize live_mark = live_.size(), saved_boundary = exc_boundary_;
    exc_boundary_ = live_mark;
    bool track_members = false;
    Var* sv_dtor_sub = dtor_sub_;
    dtor_sub_ = nullptr;
#if FTLC_CUDA
    const bool tagged = (f->is_ctor || f->method == S_dtor) && !cls->sd->vbases.empty();
    Var* sub = tagged ? untag_this(outer->list(), loc) : nullptr;
    if (!f->is_ctor) dtor_sub_ = sub;
#else
    if (f->method == S_dtor && !cls->sd->vbases.empty()) {
        dtor_sub_ = new_temp(int_type, loc);
        outer->list().push_back(expr_stmt(
            comma(
                assign(var_ref(dtor_sub_, loc), var_ref(vb_skip_flag_var(), loc)),
                assign(var_ref(vb_skip_flag_var(), loc), int_lit(0, int_type))
            ),
            loc
        ));
    }
#endif
    usize ctor_entry = outer->list().size();
    const FuncContracts* checked = contracts_of(f);
    if (checked && (f->is_ctor || synthesized)) contract_checks(ContractKind::Pre, outer->list());
    auto track = [&](Expr* obj, Type* t, bool sub = false, Var* vb_cond = nullptr) {
        Type* et = t->elem();
        if ((f->is_ctor && !track_members) || !elem_needs_dtor(et) || !et->size
            || (t->kind == TypeKind::Array && (t->count <= 0 || (f->is_ctor && !et->is_struct()))))
            return;
        Var* pv = new_temp(ptr(et), loc);
        Var* cnt = t->kind == TypeKind::Array ? new_temp(long_type, loc) : nullptr;
        outer->list().push_back(expr_stmt(assign(var_ref(pv, loc), cast(addr_of(obj), ptr(et))), loc));
        if (cnt) outer->list().push_back(expr_stmt(assign(var_ref(cnt, loc), int_lit(t->size / et->size, long_type)), loc));
        LiveObj lo{pv, fn_depth, true};
        lo.sub = sub, lo.vb_cond = vb_cond, lo.count = cnt;
        live_.push_back(lo);
    };
    if (f->is_ctor) {
        Vec<Pair<u32, Vec<Expr*>>> inits;
        Vec<Pair<Type*, Vec<Expr*>>> base_inits;
        fn_try_ctor = !synthesized && is_ident(S_try);
        if (fn_try_ctor) next();
        init_mark = outer->list().size();
        Vec<MemInitAt> init_at;
        struct InitTemps {
            u32 field;
            StructDef* base;
            Vec<Var*> temps;
            Vec<ExcCall> calls;
        };
        Vec<InitTemps> init_temps;
        Vec<const Expr*> braced_bases, paren_lists;
        if (!synthesized && accept(Tok::Colon)) {
            auto base_named = [&](u32 sym) -> Type* {
                Type* nb = named_base(cls, sym);
                if (!nb || !cls->sd->tmpl
                    || none_of(cls->sd->tmpl->params, [&](const TParamDef& p) { return p.sym == sym; }))
                    return nb;
                for (const BaseSpec& b : cls->sd->bases)
                    if (!b.dependent && (b.ty == nb || named_base(b.ty, sym))) return nb;
                return nullptr;
            };
            auto one_init = [&]() {
                SrcLoc l = peek().loc();
                usize init_from = pos_;
                Type* base_ty = nullptr;
                u32 field = 0;
                const TemplateDef* own = cls->sd->tmpl ? cls->sd->tmpl : cls->sd->spec_of;
#if FTLC_CUDA
                auto names_class = [&](u32 sym) {
                    return (own && sym == own->name)
                        || (cls->sd->name && sym == cls->sd->name && !find_field_any(cls, sym));
                };
                if (is(Tok::Ident) && names_class(peek().sym)
#else
                if (own && is(Tok::Ident) && peek().sym == own->name
#endif
                    && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)) {
                    next();
                    base_ty = cls;
                } else if (!own && is(Tok::Ident) && peek().sym == cls->sd->name
                           && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)) {
                    next();
                    base_ty = cls;
                } else if (is(Tok::Ident) && peek().sym == cls->sd->name && peek(1).kind == Tok::ColonColon
                           && peek(2).kind == Tok::Ident && peek(2).sym == cls->sd->name
                           && (peek(3).kind == Tok::LParen || peek(3).kind == Tok::LBrace)) {
                    pos_ += 3;
                    base_ty = cls;
                } else if (Type* nb = is(Tok::Ident) && (peek(1).kind == Tok::LParen || peek(1).kind == Tok::LBrace)
                               && !find_field_any(cls, peek().sym) ? base_named(peek().sym) : nullptr;
                           nb) {
                    next();
                    base_ty = nb;
                } else if (is_type_start(0) && (peek(1).kind == Tok::ColonColon || !find_field_any(cls, peek().sym))) {
                    base_ty = decl_spec().ty;
                    if (const StructDef* bs = base_ty && base_ty->is_struct() ? base_ty->sd : nullptr;
                        bs && is(Tok::ColonColon) && peek(1).kind == Tok::Ident
                        && (peek(2).kind == Tok::LParen || peek(2).kind == Tok::LBrace)
                        && (peek(1).sym == bs->name || (bs->tmpl && peek(1).sym == bs->tmpl->name)
                            || (bs->spec_of && peek(1).sym == bs->spec_of->name)))
                        pos_ += 2;
                } else {
                    field = expect(Tok::Ident).sym;
                    cls->sd->mem_inits = true;
                }
                Vec<Expr*> args;
                usize t0 = temps_.size(), c0 = exc_calls_.size();
                if (is(Tok::LBrace)) {
                    Expr* list = initializer();
                    args = list->args();
                    for (const Field& fd : cls->sd->fields)
                        if (!base_ty && fd.name == field && (fd.ty->is_vector() || (fd.ty->is_class() && !fd.ty->is_string()))) args = {list};
                        else if (!base_ty && fd.name == field && fd.ty->is_string() && char_list(list))
                            args = {string_from_list(list, list->loc)};
                        else if (!base_ty && fd.name == field && fd.ty->kind == TypeKind::Array && !args.empty())
                            args = {list}, braced_bases.push_back(list);
                        else if (!base_ty && fd.name == field && fd.ty->is_arith() && args.size() == 1)
                            brace_narrowing(args[0], fd.ty);
                    if (base_ty && base_ty->is_string() && char_list(list)) args = {string_from_list(list, list->loc)};
                    else if (base_ty && base_ty->is_owning()) args = {list};
                    else if (base_ty && base_ty != cls && base_ty->is_struct()) args = {list}, braced_bases.push_back(list);
                } else {
                    args = parse_args();
                    if (args.size() == 1 && args[0]->kind == ExprKind::InitList && !args[0]->lv_comma) paren_lists.push_back(args[0]);
                }
                init_at.push_back({field, u32(init_from), u32(pos_ - 1)});
                bool vb = base_ty && base_ty->is_struct()
                    && any_of(cls->sd->vbases, [&](const VBase& v) { return v.ty->sd == base_ty->sd; });
                if (vb && temps_.size() > t0) {
                    vbase_temps_.push_back(
                        {base_ty->sd, Vec<Var*>(temps_.begin() + t0, temps_.end())}
                    );
                    temps_.resize(t0);
                }
                if (base_ty && base_ty->is_owning() && cls->sd->lib_base && same_type(base_ty, cls->sd->lib_base)) {
                    if (args.size() == 1 && args[0]->ty->is_class())
                        if (Type* lb = lib_base_type(args[0]->ty); lb && same_type(lb, base_ty))
                            args[0] = lib_subobject(args[0]);
                    field = S___base;
                    inits.push_back({field, args});
                } else if (base_ty) {
                    if (base_ty->is_struct() && base_ty->sd == cls->sd) {
                        Func* before = exchange(last_ctor_, nullptr);
#if FTLC_CUDA
                        ctor_sub_ = sub;
#endif
                        Expr* c = args.empty() ? value_construct(cls, this_object(l), l) : construct(cls, this_object(l), args, l);
                        if (last_ctor_ == fn_ && !in_runtime())
                            fatal(l, "constructor delegates to itself");
                        if (!last_ctor_) last_ctor_ = before;
#if FTLC_CUDA
                        if (exchange(ctor_sub_, nullptr)) c = as_subobject(cls, c, var_ref(sub, l));
#endif
                        outer->list().push_back(expr_stmt(c, l));
                        if (Expr* t = flush_temps(t0)) outer->list().push_back(expr_stmt(t, l));
                        base_inits.push_back({nullptr, {}});
                    } else {
                        base_inits.push_back({base_ty, args});
                    }
                } else {
                    inits.push_back({field, args});
                }
                if (temps_.size() > t0) {
                    InitTemps it{field, base_ty && base_ty->is_class() ? base_ty->sd : nullptr, {}, {}};
                    it.temps.assign(temps_.begin() + t0, temps_.end());
                    for (usize k = c0; k < exc_calls_.size(); ++k)
                        if (exc_calls_[k].fn == fn_) {
                            ExcCall c = exc_calls_[k];
                            c.temps = c.temps > t0 ? c.temps - t0 : 0;
                            it.calls.push_back(c);
                            exc_calls_[k].fn = nullptr;
                        }
                    while (exc_calls_.size() > c0 && !exc_calls_.back().fn) exc_calls_.pop_back();
                    temps_.resize(t0);
                    init_temps.push_back(std::move(it));
                }
            };
            do {
                usize open = pos_;
                bool fpack = cls->sd->field_pack && peek().kind == Tok::Ident && peek().sym == cls->sd->field_pack;
                if (!pack_names_.empty() || pack_types_ || fpack)
                    while (toks_[open].kind != Tok::LParen && toks_[open].kind != Tok::LBrace
                           && toks_[open].kind != Tok::Eof && toks_[open].kind != Tok::Comma) {
                        usize ae = toks_[open].kind == Tok::Lt && open > pos_ && toks_[open - 1].kind == Tok::Ident
                            ? angle_end(open)
                            : 0;
                        open = ae ? ae : open + 1;
                    }
                usize close = open;
                if ((!pack_names_.empty() || pack_types_ || fpack)
                    && (toks_[open].kind == Tok::LParen || toks_[open].kind == Tok::LBrace))
                    close = closer(open);
                if (close > open && toks_[close].kind != Tok::Eof && toks_[close + 1].kind == Tok::Ellipsis) {
                    usize from = pos_;
                    int n = fpack ? int(cls->sd->field_pack_n) : pack_size(from, close + 1);
                    if (n < 0) fatal(peek().loc(), "pack expansion without a parameter pack");
                    usize after = close + 2;
                    PackSlots slots;
                    pack_slots(from, close + 1, slots);
                    for (int i = 0; i < n; ++i) {
                        Vec<Token> tk;
                        pack_tokens(from, close + 1, i, tk, slots);
                        if (fpack) tk[0].sym = interner().intern(String(interner().name(cls->sd->field_pack)) + std::to_string(i));
                        pos_ = append_tokens(tk, tk.empty() ? Token() : tk.back());
                        one_init();
                        if (!is(Tok::Eof)) fatal(peek().loc(), "this pack expansion is not supported by FTLC yet");
                    }
                    pos_ = after;
                } else {
                    one_init();
                }
            } while (accept(Tok::Comma));
            if (init_at.size() > 1 && w_reorder_) [[unlikely]]
                check_reorder(cls, params, init_at);
            if (!in_runtime() && cxx()) {
                auto at = [&](u32 field, usize nth) {
                    for (const MemInitAt& m : init_at)
                        if (m.field == field && nth-- == 0) return toks_[m.from].loc();
                    return loc;
                };
                for (usize i = 0; i < base_inits.size(); ++i) {
                    Type* t = base_inits[i].first;
                    if (!t || !t->is_struct() || t->sd == cls->sd) continue;
                    if (none_of(cls->sd->bases, [&](const BaseSpec& b) { return b.ty->sd == t->sd; })
                        && none_of(cls->sd->vbases, [&](const VBase& v) { return v.ty->sd == t->sd; }))
                        fatal(at(0, i), "type '{}' is not a direct or virtual base of '{}'", Types::display(t),
                              Types::display(cls));
                    for (usize j = 0; j < i; ++j)
                        if (base_inits[j].first && base_inits[j].first->sd == t->sd)
                            fatal(at(0, i), "multiple initializations given for base '{}'", Types::display(t));
                }
                for (usize i = 0; i < inits.size(); ++i) {
                    u32 n = inits[i].first;
                    if (n == S___base) continue;
                    StringView nm = interner().name(n);
                    if (!own_field(cls->sd, n))
                        fatal(at(n, 0), "class '{}' does not have any field named '{}'", Types::display(cls),
                              nm);
                    for (usize j = 0; j < i; ++j)
                        if (inits[j].first == n)
                            fatal(at(n, 1), "multiple initializations given for '{}'", nm);
                }
            }
        }
        Var* bytewise_copy_src = nullptr;
        if (synthesized && cxx()) {
            Var* src = nullptr;
            for (Var* p : params)
                if (p != this_var_ && p->name != sym_ret_) {
                    if (src || p->ty->kind != TypeKind::Ref || !p->ty->base->is_struct()
                        || p->ty->base->sd != cls->sd) {
                        src = nullptr;
                        break;
                    }
                    src = p;
                }
            bool simple_fields = true, variant = false;
            for (const Field& fd : cls->sd->fields)
                simple_fields &= fd.ty->kind != TypeKind::Array && !fd.variant && !fd.bit_width, variant |= fd.variant;
            if (src && !simple_fields
                && trivial_copy_parts(cls->sd, !variant              ? SpecialMember::None
                                                   : src->ty->rref ? SpecialMember::MoveCtor
                                                                   : SpecialMember::CopyCtor)) {
                bytewise_copy_src = src;
            } else if (src) {
                bool mv = src->ty->rref && !implicit_special_deleted(cls->sd, true, true);
                for (const BaseSpec& b : cls->sd->bases) {
                    Expr* e = base_subobject(var_ref(src, loc), b);
                    for (const VBase& v : cls->sd->vbases)
                        if (b.is_virtual && v.ty->sd == b.ty->sd) e = vbase_lvalue(var_ref(src, loc), v);
                    e->xvalue = mv;
                    base_inits.push_back({b.ty, {e}});
                }
                for (const VBase& v : cls->sd->vbases)
                    if (none_of(base_inits, [&](auto& bi) { return bi.first->sd == v.ty->sd; })) {
                        Expr* e = vbase_lvalue(var_ref(src, loc), v);
                        e->xvalue = mv;
                        base_inits.push_back({v.ty, {e}});
                    }
                auto covered = [&](const Field& fd) {
                    if (!fd.in_union || fd.ty->kind == TypeKind::Ref) return false;
                    for (const Field& o : cls->sd->fields)
                        if (&o != &fd && o.in_union && !o.bit_width && o.ty->kind != TypeKind::Ref
                            && o.offset <= fd.offset && o.offset + o.ty->size >= fd.offset + fd.ty->size
                            && (o.ty->size != fd.ty->size || &o < &fd || fd.bit_width))
                            return true;
                    return false;
                };
                for (const Field& fd : cls->sd->fields) {
                    if (covered(fd)) continue;
                    if (fd.ty->kind == TypeKind::Ref) {
                        Type* bt = fd.ty->base;
                        inits.push_back({fd.name, {un(ExprKind::Deref, bt, member(var_ref(src, loc), fd.offset, ptr(bt)))}});
                        continue;
                    }
                    Expr* e = member(var_ref(src, loc), fd);
                    e->xvalue = mv;
                    if (mv && !fd.is_const && fd.ty->is_owning()) e = steal_owning(e, loc);
                    inits.push_back({fd.name, {e}});
                }
            }
        }
        bool delegating = any_of(base_inits, [](const auto& b) { return !b.first; });
        if (delegating && base_inits.size() + inits.size() > 1)
            fatal(loc, "a delegating constructor's mem-initializer must be its only one");
        track_members = cxx() && has_exc_ && (!delegating || full_dtor(cls));
        if (track_members) exc_boundary_ = live_mark;
        if (track_members && delegating) {
            Var* pv = new_temp(ptr(cls), loc);
            outer->list().push_back(expr_stmt(assign(var_ref(pv, loc), addr_of(this_object(loc))), loc));
            live_.push_back({pv, fn_depth, true});
            if (!cls->sd->vbases.empty()) {
#if FTLC_CUDA
                Var* whole = new_temp(int_type, loc);
                Expr* is_whole = bin(ExprKind::Eq, int_type, var_ref(sub, loc), int_lit(0, int_type));
                outer->list().insert(outer->list().begin() + ctor_entry,
                                     expr_stmt(assign(var_ref(whole, loc), is_whole), loc));
#else
                Var *sub = new_temp(int_type, loc), *whole = new_temp(int_type, loc);
                outer->list().insert(outer->list().begin() + ctor_entry, expr_stmt(comma(
                    assign(var_ref(sub, loc), var_ref(vb_skip_flag_var(), loc)),
                    assign(var_ref(whole, loc), bin(ExprKind::Eq, int_type, var_ref(sub, loc), int_lit(0, int_type)))), loc));
#endif
                live_.back().unless = sub;
                live_.push_back({pv, fn_depth, true});
                live_.back().sub = true, live_.back().unless = whole;
            }
        }
        auto rearm = [&](Vec<Expr*>& as) {
            if (!track_members || live_.size() == live_mark) return;
            Vec<Expr*> stack(as.begin(), as.end());
            while (!stack.empty()) {
                Expr* e = stack.back();
                stack.pop_back();
                if (!e) continue;
                if (e->kind == ExprKind::Call && e->b) e->b = arm_cleanup(e->b, live_mark);
                else if (e->b) stack.push_back(e->b);
                stack.push_back(e->a);
                if (Expr* c = e->third()) stack.push_back(c);
                for (Expr* x : e->cargs()) stack.push_back(x);
            }
        };
        auto restore_temps = [&](u32 field, StructDef* base) {
            for (InitTemps& it : init_temps)
                if (!it.temps.empty() && it.field == field && it.base == base) {
                    usize mark = temps_.size();
                    temps_.insert(temps_.end(), it.temps.begin(), it.temps.end());
                    for (ExcCall c : it.calls) {
                        c.temps = c.temps ? c.temps + mark : 0;
                        note_exc_first();
                        exc_calls_.push_back(c);
                    }
                    it.temps.clear();
                    return;
                }
        };
        if (!delegating) {
            Expr* self = this_object(loc);
#if FTLC_CUDA
            ctor_sub_ = sub;
#endif
            if (Expr* vi = vbase_init(cls, self, &base_inits, loc, false,
                                      [&](const VBase& v) { track(member(self, v.offset, v.ty), v.ty, true, vb_entry_); }))
                outer->list().push_back(expr_stmt(vi, loc));
            for (const BaseSpec& b : cls->sd->bases) {
                if (b.is_virtual) continue;
                Vec<Expr*> args;
                bool given = false;
                for (auto& [t, a] : base_inits)
                    if (t->sd == b.ty->sd) args = a, given = true;
                rearm(args);
                usize tm = temps_.size();
                restore_temps(0, b.ty->sd);
                Expr* c = nullptr;
                if (args.size() == 1 && std::ranges::contains(braced_bases, args[0])) {
                    Override sv(vb_sub_cls_, b.ty->sd->vbases.empty() ? nullptr : b.ty);
                    c = as_subobject(b.ty, list_init(b.ty, base_subobject(self, b), args[0], loc));
                } else
                    c = as_subobject(b.ty, construct_subobject(b.ty, base_subobject(self, b), args, loc));
                if (c && given && args.empty() && b.ty->sd->vbases.empty() && value_init_zeroes(b.ty))
                    c = comma(zero_bytes(base_subobject(self, b), loc), c);
                if (!c && !args.empty()) {
                    Expr* list = paren_args(args, loc);
                    c = aggregate_init(base_subobject(self, b), list);
                }
                if (!c) fatal(loc, "no matching base constructor");
                outer->list().push_back(expr_stmt(c, loc));
                if (Expr* t = flush_temps(tm)) outer->list().push_back(expr_stmt(t, loc));
                track(base_subobject(self, b), b.ty, true);
            }
            auto sibling_given = [&](const Field& fd) {
                return fd.anon_of && any_of(cls->sd->fields, [&](const Field& o) {
                           return &o != &fd && o.anon_of == fd.anon_of && o.in_union
                               && any_of(inits, [&](const auto& i) { return i.first == o.name; });
                       });
            };
            if (Expr* c = store_class_id(cls, self)) outer->list().push_back(expr_stmt(c, loc));
            for (const Field& fd : cls->sd->fields) {
                usize tm = temps_.size();
                Vec<Expr*>* args = nullptr;
                for (auto& [n, a] : inits)
                    if (n == fd.name) args = &a;
                if (args) rearm(*args), restore_temps(fd.name, nullptr), drop_string_allocator(fd.ty, *args);
                Expr* target = member(self, fd);
                Expr* init = nullptr;
                auto elementwise = [&] { init = default_construct_elements(target, track_members, loc); };
                if (fd.ty->kind == TypeKind::Ref) {
                    Expr* src = args ? (args->size() == 1 ? (*args)[0] : nullptr) : field_init(fd);
                    if (!src)
                        fatal(loc, "reference member '{}' of '{}' must be initialized",
                              String(interner().name(fd.name)), Types::display(cls));
                    check_ref_init(fd.ty, src, true, loc);
                    if (args) (void)lref_member_binds(fd.ty, src);
                    if (wall_ && warn_on(Warn::Dangling) && ref_init_kind(fd.ty, src, true) == 1) {
                        StringView fname = interner().name(fd.name);
                        warning(
                            Warn::Dangling, src->loc.line ? src->loc : loc,
                            "reference member '{}' is bound to a temporary '{}' converted from '{}', destroyed when the "
                            "constructor returns",
                            fname, Types::display(fd.ty->base),
                            Types::display(src->ty));
                    }
                    Expr* m = mk(ExprKind::Member, fd.ty, loc);
                    m->a = self;
                    m->ival = fd.offset;
                    init = bin(ExprKind::Assign, fd.ty, m, bind_reference(fd.ty, src));
                } else if (args) {
                    if (args->empty() && fd.ty->kind == TypeKind::Array && fd.ty->base->is_struct()
                        && has_user_ctor(fd.ty->base) && needs_construction(fd.ty->base)
                        && !value_init_zeroes(fd.ty->base)) {
                        elementwise();
                    } else if (args->empty() && (fd.ty->is_class() || fd.ty->kind == TypeKind::Array)) {
                        Expr* list = mk(ExprKind::InitList, void_type, loc);
                        list->lv_comma = true;
                        init =
                            fd.ty->is_class() ? list_init(fd.ty, target, list, loc) : init_member(target, list, loc);
                    } else if (fd.ty->is_class() && args->size() == 1 && (*args)[0]->kind == ExprKind::InitList
                               && !(has_user_ctor(fd.ty) && contains(paren_lists, (*args)[0]))) {
                        init = list_init(fd.ty, target, (*args)[0], loc);
                    } else if (fd.ty->is_class()) {
                        init = args->size() == 1 ? elide_into(target, (*args)[0]) : nullptr;
                        if (!init) init = construct(fd.ty, target, *args, loc);
                        if (!init) {
                            Expr* list = paren_list(*args, loc);
                            init = aggregate_init(target, list);
                        }
                    } else if (fd.ty->is_vector() && args->size() == 1
                               && ((*args)[0]->ty->is_vector() || (*args)[0]->kind == ExprKind::InitList)) {
                        init = copy_owning(target, (*args)[0], loc, true);
                    } else if (fd.ty->is_vector()) {
                        init = vector_into(target, *args, loc);
                    } else if (fd.ty->is_string() && args->size() >= 2) {
                        init = string_ctor_n(target, *args, loc);
                    } else if (fd.ty->kind == TypeKind::Array && !args->empty()
                               && !(args->size() == 1 && (*args)[0]->ty->kind == TypeKind::Array)) {
                        Expr* list = (*args)[0];
                        bool elem_list = list->kind == ExprKind::InitList && fd.ty->base->is_class()
                            && !std::ranges::contains(braced_bases, list)
                            && none_of(list->args(),
                                            [](Expr* x) { return x->kind == ExprKind::InitList; });
                        if (args->size() != 1 || list->kind != ExprKind::InitList || elem_list) {
                            list = paren_args(*args, loc);
                        }
                        init = init_member(target, list, loc);
                    } else if (!args->empty()) {
                        if (fd.ty->is_owning() && args->size() == 1) {
                            check_owning_init(fd.ty, (*args)[0], OwnInit::Direct);
                            (*args)[0] = direct_string_arg(fd.ty, (*args)[0]);
                        }
                        if (Expr*& x = (*args)[0]->kind == ExprKind::InitList && (*args)[0]->args().size() == 1
                                ? (*args)[0]->args()[0] : (*args)[0];
                            fd.ty->is_scalar() && args->size() == 1 && x->ty->is_class())
                            x = explicit_cast(x, fd.ty);
                        init = args->size() == 1 && char_array_from_string(fd.ty, (*args)[0])
                            ? init_member(target, (*args)[0], loc)
                            : fd.ty->kind == TypeKind::Array
                            ? copy_array(target, (*args)[0], loc, true)
                            : assign(target, (*args)[0]);
                    } else if (fd.ty->is_scalar()) {
                        init = assign(target, scalar_zero(fd.ty, loc));
                    }
                } else if (Expr* fi = sibling_given(fd) ? nullptr : field_init(fd)) {
                    init = init_member(target, fi, loc);
                } else if (fd.variant) {
                } else if (fd.ty->is_class()) {
                    Vec<Expr*> none;
                    init = construct(fd.ty, target, none, loc);
                } else if (fd.ty->kind == TypeKind::Array) {
                    elementwise();
                }
                if (init) outer->list().push_back(expr_stmt(init, loc));
                if (Expr* t = flush_temps(tm)) outer->list().push_back(expr_stmt(t, loc));
                if ((init
                     || (track_members && (fd.ty->elem()->is_vector() || fd.ty->kind == TypeKind::Array)
                         && destroy_runs_code(fd.ty)))
                    && fd.ty->kind != TypeKind::Ref && (!fd.variant || args))
                    track(member(self, fd.offset, fd.ty), fd.ty);
            }
            if (bytewise_copy_src)
                outer->list().push_back(expr_stmt(
                    bin(ExprKind::Assign, cls, self, un(ExprKind::Deref, cls, var_ref(bytewise_copy_src, loc))), loc
                ));
        }
    }
    if (track_members) ctor_live_mark_ = live_mark;
    if (fn_try_ctor) {
        fn_try_prefix_.assign(outer->list().begin() + init_mark, outer->list().end());
        outer->list().resize(init_mark);
        fn_try_pending_ = true;
        fn_try_rethrow_ = true;
    }
    Var* other_param = nullptr;
    for (Var* p : params)
        if (p != this_var_ && p->name != sym_ret_) other_param = p;
    ContractBody* exit =
        checked && (f->method == S_dtor || synthesized) && checked->post ? post_exit_begin(f) : nullptr;
    auto add_return = [&](Stmt* s) {
        Stmt* value = nullptr;
        if (exit) return_to_post(s, value);
        if (value) outer->list().push_back(value);
        outer->list().push_back(s);
    };
    if (synthesized && f->default_assign && other_param) {
        auto object = [&] { return f->xobj && params.size() > 1 ? var_ref(params[0], loc) : this_object(loc); };
        Expr* self = object();
        Expr* other = var_ref(other_param, loc);
        other->xvalue = other_param->ty->kind == TypeKind::Ref && other_param->ty->rref;
        outer->list().push_back(expr_stmt(cast(copy_into(self, other, loc, false), void_type), loc));
        if (f->ty->base->kind == TypeKind::Ref) {
            add_return(return_of(cast(addr_of(object()), ptr(f->ty->base->base)), loc));
        }
    }
    if (synthesized && f->default_cmp_fn && other_param && !defaulted_cmp_deleted(f, loc)) {
        Expr* self = f->xobj ? var_ref(params[0], loc) : this_object(loc);
        add_return(defaulted_cmp_return(f->default_cmp_fn, self, var_ref(other_param, loc), f->ty->base, loc));
    }
    auto silent = [&] {
        if (!cls->sd->vbases.empty()) return false;
        if (synthesized && !brings_program_code(cls, 0)) return true;
        if (!synthesized && (!is(Tok::LBrace) || peek(1).kind != Tok::RBrace)) return false;
        for (const Field& fl : cls->sd->fields)
            if (destroy_runs_code(fl.ty)) return false;
        return true;
    };
    if (f->method == S_dtor && cls->sd->polymorphic && !silent()) {
        if (Expr* c = store_class_id(cls, this_object(loc))) outer->list().push_back(expr_stmt(c, loc));
    }
    if (f->method == S_dtor && !synthesized && (!f->is_noexcept || (is_ident(S_try) && peek(1).kind == Tok::LBrace))
        && has_exc_ && cxx() && !track_members) {
        Expr* self = this_object(loc);
        if (dtor_sub_)
            for (const VBase& v : cls->sd->vbases) track(member(self, v.offset, v.ty), v.ty, true, dtor_sub_);
        for (const BaseSpec& b : cls->sd->bases)
            if (!b.is_virtual) track(base_subobject(self, b), b.ty, true);
        for (const Field& fd : cls->sd->fields)
            if (!fd.variant && fd.ty->kind != TypeKind::Ref) track(member(self, fd.offset, fd.ty), fd.ty);
        if (live_.size() > live_mark) {
            track_members = true;
            exc_boundary_ = live_mark;
            ctor_live_mark_ = live_mark;
        }
    }
    dtor_live_mark_ = track_members ? live_mark : SIZE_MAX;
    Func* sv_dtor_fn = exchange(dtor_fn_, f->method == S_dtor && !synthesized ? f : nullptr);
    if (f->attrs & FnAttr::Naked) fatal(f->loc, "naked member functions are not supported by FTLC yet");
    if (!synthesized) outer->list().push_back(function_block(fn_depth));
    dtor_fn_ = sv_dtor_fn;
    dtor_live_mark_ = SIZE_MAX;
    if (!self_called_.empty() && !synthesized && !f->is_ctor && !in_runtime() && soft_depth == 0) [[unlikely]]
        check_infinite_recursion(f, outer->list().back());
    ctor_live_mark_ = SIZE_MAX;
    if (track_members) live_.resize(live_mark);
    exc_boundary_ = saved_boundary;
    if (f->ty->base == auto_ret_ || f->ty->base == auto_ref_ret_ || f->ty->base == decltype_auto_ret_)
        f->ty->base = void_type;
    if (f->method == S_dtor && !exchange(dtor_members_in_try_, false)) {
        if (Expr* d = destroy_members(cls, this_object(loc), loc)) outer->list().push_back(expr_stmt(d, loc));
    }
    if (exit) [[unlikely]] contract_exit(exit->exit, outer->list(), loc), post_exit_ = exit->outer;
    dtor_sub_ = sv_dtor_sub;
    if (w_virt_ctor_ && !synthesized && (f->is_ctor || f->method == S_dtor)) [[unlikely]]
        scan_virtual_in_ctor(f, body_from, pos_);
    f->body = outer;
    if (cls->sd->local_class) pop_scope();
    if (rebind) pop_scope();
    pop_scope();
    fn_ = nullptr;
    this_var_ = nullptr;
    cur_class_ = saved_class;
    label_fn_ = saved_label_fn;
}

bool Parser::find_field_any(Type* cls, u32 name) {
    u32 off;
    return find_field(cls, name, &off) != nullptr;
}

void Parser::out_of_class_body(Type* cls, u32 name, Type* fty, Vec<Var*>& params, usize decl_from, bool is_inline) {
    Func* target = nullptr;
    bool exact = false;
    ParamCv pcv = param_cv(fty, params);
    bool cv_exact = false;
    bool weak_def = tu_main_lines_ && !lx_.attrs.empty() && (attrs_in(decl_from, pos_).fn & FnAttr::Weak);
    auto yields = [&](Func* m) {
        auto it = tu_main_lines_ ? tu_defs_.find(m) : tu_defs_.end();
        return it != tu_defs_.end() && it->second.unit != tu_count_ && (it->second.weak || weak_def);
    };
    for (int pass = 0; pass < 2 && !target; ++pass)
        for (Func* m : method_index(cls->sd)->by_name[name]) {
            if (m->method != name || (m->body && !unit_end_made_.contains(m) && !yields(m)) || (m->inst_of != nullptr))
                continue;
            if ((pass == 0 || !in_runtime()) && (m->const_method != last_const_qual_ || m->ref_qual != last_ref_qual_))
                continue;
            usize vis = m->ty->params.size() - m->hidden;
            if (vis != fty->params.size()) continue;
            bool ok = true, ex = true;
            for (usize i = 0; i < vis && ok; ++i) {
                Type* x = m->ty->params[m->hidden + i];
                Type* y = fty->params[i];
                ex = ex && (x->kind == TypeKind::Ref) == (y->kind == TypeKind::Ref)
                    && (x->kind != TypeKind::Ref || x->rref == y->rref);
                if (x->kind == TypeKind::Ref) x = x->base;
                if (y->kind == TypeKind::Ref) y = y->base;
                ok = same_type(x, y);
            }
            bool cvx = !pcv.empty() && m->param_cv.size() >= pcv.size()
                && std::equal(pcv.begin(), pcv.end(), m->param_cv.end() - pcv.size());
            if (ok && (ex > exact || (ex == exact && (cvx || !cv_exact)))) target = m, exact = ex, cv_exact = cvx;
        }
    bool defaulted = is(Tok::Assign) && peek(1).kind == Tok::KwDefault;
    bool declares = is(Tok::Semi) && spec_pending_;
    if (!target && tu_main_lines_ && (is(Tok::LBrace) || is(Tok::Colon) || defaulted || declares))
        for (Func* m : cls->sd->methods)
            if (m->method == name && m->body
                && (is_inline || m->declared_inline || declares || main_line(peek().loc().line) != 1) && !m->inst_of
                && m->const_method == last_const_qual_ && m->ref_qual == last_ref_qual_
                && m->ty->params.size() - m->hidden == fty->params.size()
                && equal(fty->params, std::span(m->ty->params).subspan(m->hidden), [&](Type* x, Type* y) { return same_type(x, y); })) {
                if (defaulted) {
                    pos_ += 2;
                    expect(Tok::Semi);
                    return;
                }
                if (declares) {
                    next();
                    return;
                }
                skip_method_body();
                return;
            }
    if (!target)
        fatal(peek().loc(), "no declaration of '{}'{}{} in '{}' matches this definition",
              String(interner().name(name)), last_const_qual_ ? " const" : "",
              last_ref_qual_ == 2 ? " &&" : last_ref_qual_ ? " &" : "", Types::display(cls));
    if (last_contracts_ || !contracts_.empty()) [[unlikely]] {
        bool member_spec = false;
        for (Type* c = cls; c && c->is_struct(); c = c->sd->outer) member_spec |= c->sd->tmpl != nullptr;
        if (member_spec && !target->spec_declared) contracts_.erase(target);
        if (last_contracts_) declare_contracts(target, last_contracts_, params, !tu_main_lines_ && (!member_spec || target->spec_declared));
    }
    for (Type* c = cls; (is(Tok::Semi) || (is(Tok::Assign) && is_ident(S_delete, 1))) && c && c->is_struct(); c = c->sd->outer)
        if (c->sd->tmpl && is(Tok::Semi)) {
            target->spec_declared = !in_runtime();
            if (target->spec_declared && !target->body) target->lazy = nullptr, target->in_class = false;
            return void(next());
        } else if (c->sd->tmpl) {
            cls->sd->methods.vec.erase_value(target);
            deleted_fns_[target->method].push_back(target);
            pos_ += 2;
            if (u32 reason = delete_reason()) delete_reasons_[target] = reason;
            return void(expect(Tok::Semi));
        }
    if (target->body && yields(target)) {
        if (weak_def) return skip_method_body();
        target->body = nullptr, tu_defs_.erase(target), forget_labels(target);
    }
    declaration_attrs(target, decl_from);
    target->set_pack_syms(packs_of(fty));
    if (is_inline && !target->declared_inline)
        target->declared_inline = target->inline_out_of_class = true;
    add_hidden_params(params, target->cls && !target->is_static ? cls : nullptr, target->ty->base);
    for (usize i = 0; i < params.size(); ++i)
        if (params[i]->dflt_pos && i >= target->hidden) {
            if (target->defaults.size() <= i - target->hidden) target->defaults.resize(i - target->hidden + 1, 0);
            if (!target->defaults[i - target->hidden]) defaults_changed_ = ++overload_revision_;
            target->defaults[i - target->hidden] = params[i]->dflt_pos;
            if (MethodIndex* ix = cls->sd->method_index; target->is_ctor && ix) {
                ix->bits_n = 0;
                ix->ctor_defaults_changed = ctor_defaults_changed_ = true;
            }
        }
    if (is(Tok::Assign) && peek(1).kind == Tok::KwDefault) {
        pos_ += 2;
        expect(Tok::Semi);
        cls->sd->no_implicit_eq |= interner().name(target->method) == "operator<=>" && cls->sd->default_cmp < 2;
        defaulted_cmp(target->ty, target, cls->sd, interner().name(target->method));
        target->default_assign = !target->is_ctor && target->method == S_assign;
        target->lazy = arena().make<LazyBody>(0, params);
        parse_lazy(target);
        return;
    }
    if (unit_end_made_.erase(target)) target->body = nullptr;
    target->lazy = nullptr;
    target->def_loc = peek().loc();
    if (tu_main_lines_)
        tu_defs_.try_emplace(target, TuDef{tu_count_, pos_, target->def_loc, false, weak_def || weak_in_unit(target)});
    method_body(target, params, cls);
}

Expr* Parser::vector_into(Expr* target, Vec<Expr*>& args, SrcLoc loc) {
    Var* tmp = new_temp(Types::unqual(target->ty), loc);
    Expr* init = vector_init(tmp, args, nullptr, loc);
    if (!init) return nullptr;
    init = comma(init, bin(ExprKind::Assign, target->ty, target, var_ref(tmp, loc)));
    for (u32 off = 0; off < target->ty->size; off += 8)
        init = comma(init, assign(member(var_ref(tmp, loc), off, long_type), int_lit(0, long_type)));
    return init;
}

Expr* Parser::virtual_call(Func* f, Vec<Expr*>& args, SrcLoc loc) { return call_func(dispatcher_of(f), args, loc); }

Func* Parser::dispatcher_of(Func* f) {
    Func*& d = dispatchers_[f];
    if (!d) {
        d = arena().make<Func>();
        *d = *f;
        d->name = interner().intern(String(interner().name(f->name)) + ".dispatch");
        d->rare.own().dispatch_of = f;
        d->inst_of = nullptr;
        d->constexpr_kind = 0;
        d->lazy = nullptr;
        d->body = nullptr;
        d->referenced = false;
        d->is_virtual = false;
        if (!f->is_final && !(f->cls && f->cls->sd->is_final))
            d->attrs &= u16(~FnAttr::NoReturn);
        d->params.clear();
        d->locals.clear();
        for (usize i = 0; i < f->ty->params.size(); ++i) {
            Type* p = f->ty->params[i];
            Var* v = new_var(i + 1 == f->hidden ? S_this : 0, p);
            d->params.push_back(v);
            d->locals.push_back(v);
        }
        if (packs_varargs(f)) {
            d->va = new_var(interner().intern("__ftl_va"), ptr(char_type));
            d->params.push_back(d->va);
            d->locals.push_back(d->va);
        }
        if (f->ty->base->is_aggregate()) d->params[0]->name = sym_ret_;
        prog_.funcs.push_back(d);
        dispatch_order_.push_back(f);
    }
    return d;
}

Expr* Parser::covariant_return(Expr* c, Type* rt, SrcLoc loc) {
    Type* ct = c->ty;
    if (rt->kind != ct->kind || (rt->kind != TypeKind::Ptr && rt->kind != TypeKind::Ref) || ct->base == rt->base
        || !ct->base->is_struct() || !rt->base->is_struct() || ct->base->sd == rt->base->sd)
        return c;
    u32 off = 0;
    if (!is_base_of(rt->base, ct->base, &off)) return c;
    if (rt->kind == TypeKind::Ref)
        return un(ExprKind::Cast, rt, upcast(un(ExprKind::Cast, ptr(ct->base), c), rt->base));
    Var* t = new_temp(ct, loc);
    Expr* e = cond_of({rt,
        bin(ExprKind::Ne, int_type, cast(assign(var_ref(t, loc), c), long_type), int_lit(0, long_type)),
        upcast(var_ref(t, loc), rt->base), int_lit(0, rt, loc)}, loc);
    return e;
}

Expr* Parser::rebase(Type* c, Type* from, Var* p, u32 at, u32 io, SrcLoc loc) {
    if (c->sd->vbases.empty()) return nullptr;
    auto region = [&](u32 o) -> const VBase* {
        for (const VBase& v : c->sd->vbases)
            if (o >= v.offset && o < v.offset + max(base_extent(v.ty), 1u)) return &v;
        return nullptr;
    };
    const VBase* ra = region(at);
    const VBase* ri = region(io);
    if (ra == ri) return nullptr;
    Expr* pl = cast(var_node(p, p->ty, loc), long_type);
    Expr* obj = ra ? bin(ExprKind::Sub, long_type, bin(ExprKind::Add, long_type, pl, int_lit(from->sd->cid_offset, long_type)),
                         cast(member(un(ExprKind::Deref, from, cast(var_node(p, p->ty, loc), ptr(from))),
                                     from->sd->cid_offset + 4, int_type), long_type))
                   : bin(ExprKind::Sub, long_type, pl, int_lit(at, long_type));
    if (!ri) return bin(ExprKind::Add, long_type, obj, int_lit(io, long_type));
    Expr* vb = cast(member(un(ExprKind::Deref, c, cast(obj, ptr(c))), ri->ptr_offset, ptr(char_type)), long_type);
    return bin(ExprKind::Add, long_type, vb, int_lit(io - ri->offset, long_type));
}

void Parser::build_dispatcher(Func* f, Func* d) {
    SrcLoc loc = f->loc;
    Override in_d(fn_, d);
    d->locals.resize(d->params.size());
    Var* self = d->params[f->hidden - 1];
    Expr* self_e = var_node(self, self->ty, loc);
    Type* base = f->cls;
    Stmt* sw = mk_stmt(StmtKind::Switch, loc);
    sw->expr = member(un(ExprKind::Deref, base, self_e), base->sd->cid_offset, int_type);
    Stmt* body = mk_stmt(StmtKind::Block, loc);
    bool sret = f->ty->base->is_aggregate();
    auto adjust = [&](Func* impl, Type* c, u32 at, u32 io) -> Expr* {
        if (Expr* a = rebase(c, base, self, at, io, loc)) return cast(a, ptr(impl->cls));
        Expr* p = var_node(self, self->ty, loc);
        i64 delta = i64(io) - i64(at);
        return delta ? bin(ExprKind::Add, ptr(impl->cls), p, int_lit(delta, long_type)) : un(ExprKind::Cast, ptr(impl->cls), p);
    };
    auto call_adj = [&](Func* impl, Expr* adj) -> Stmt* {
        Expr* c = mk(ExprKind::Call, sret ? void_type : impl->ty->base, loc);
        c->fn = impl;
        use(impl);
        for (usize i = 0; i < d->params.size(); ++i) {
            if (d->params[i] == self) {
                c->args().push_back(adj);
                continue;
            }
            Expr* v = var_node(d->params[i], d->params[i]->ty, loc);
            c->args().push_back(v);
        }
        if (sret || f->ty->base->kind == TypeKind::Void) return block_of({expr_stmt(c, loc), return_of(nullptr, loc)}, loc);
        return return_of(covariant_return(c, f->ty->base, loc), loc);
    };
    auto call_to = [&](Func* impl, Type* cls) -> Stmt* {
        u32 off_f = 0, off_i = 0;
        if (cls->sd != base->sd) is_base_of(base, cls, &off_f);
        if (cls->sd != impl->cls->sd) is_base_of(impl->cls, cls, &off_i);
        return call_adj(impl, adjust(impl, cls, off_f, off_i));
    };
    VirtualArms& arms = virtual_arms_[d];
    for (Stmt* old : {arms.sw, arms.body})
        if (old) Vec<Stmt*>().swap(old->list());
    arms.sw = sw, arms.body = body;
    for (Type* c : poly_family(base)) {
        if (!c->sd->has_objects && !view_on_) continue;
        if (c->sd->poly_repeat) [[unlikely]] {
            Vec<Pair<i32, u32>> views;
            class_views(c, base, views);
            for (auto& [id, at] : views) {
                u32 io = 0;
                Func* impl = subobject_overrider(c, at, f, &io);
                if (impl->is_pure) continue;
                Stmt* cs = mk_stmt(StmtKind::Case, loc);
                cs->case_value = id;
                sw->list().push_back(cs);
                body->list().push_back(cs);
                body->list().push_back(call_adj(impl, adjust(impl, c, at, io)));
            }
            continue;
        }
        Func* impl = final_overrider(c, f);
        if (impl->is_pure) continue;
        VirtualArm& arm = arms.of[c->sd];
        if (arm.impl != impl) {
            usize locals = d->locals.size();
            Stmt* cs = mk_stmt(StmtKind::Case, loc);
            cs->case_value = c->sd->class_id;
            arm = {impl, cs, call_to(impl, c)};
            if (d->locals.size() != locals) arm.impl = nullptr;
        } else use(impl);
        sw->list().push_back(arm.cs);
        body->list().push_back(arm.cs);
        body->list().push_back(arm.run);
    }
    sw->body = body;
    Stmt* outer = block_of({sw}, loc);
    if (!f->is_pure) outer->list().push_back(call_to(f, base));
    else
        outer->list().push_back(expr_stmt(call(rt("__ftl_pure_virtual"), {}, loc), loc));
    d->body = outer;
}

Func* Parser::class_id_func(const String& name, Type* ret, ListRef<Type*> ps) {
    Func* f = internal_func(interner().intern(name), ret, ps);
    f->is_noexcept = true;
    return f;
}

Func* Parser::dynamic_cast_offset_func(Type* from, Type* target) {
    for (const DynamicCastOffset& d : dynamic_cast_offsets_)
        if (d.from->sd == from->sd && (d.target ? target && d.target->sd == target->sd : !target)) return d.f;
    String name = String(interner().name(from->sd->name)) + "::__dcoff_";
    name += target ? interner().name(target->sd->name) : StringView("void");
    Func* off = class_id_func(name, long_type, {int_type, long_type});
    dynamic_cast_offsets_.push_back({from, target, off});
    return off;
}

Expr* Parser::dynamic_cast_offset(const DynamicCastOffset& d, Type* c, u32 at, u32 ot) {
    SrcLoc loc{};
    if (Expr* a = rebase(c, d.from, d.f->params[1], at, ot, loc))
        return bin(ExprKind::Sub, long_type, a, var_node(d.f->params[1], long_type, loc));
    return int_lit(i64(ot) - i64(at), long_type, loc);
}

Func* Parser::id_dispatch_func(Vec<Pair<Type*, Func*>>& tab, Type* t, const char* suffix, Type* ret,
                               ListRef<Type*> ps) {
    for (auto& [c, f] : tab)
        if (c->sd == t->sd) return f;
    Func* f = class_id_func(String(interner().name(t->sd->name)) + suffix, ret, ps);
    tab.push_back({t, f});
    return f;
}

Func* Parser::destroying_delete_of(Type* cls, Type** tag) {
    static const u32 sym = interner().intern("operator delete");
    Vec<Func*> cands;
    collect_methods(cls, sym, cands);
    Func* r = nullptr;
    for (Func* f : cands)
        if (Type* tg = f->ty->params.size() - 2 <= 2 && !f->hidden ? f->ty->params[1] : nullptr; tg) {
            if (tg->kind == TypeKind::Ref) tg = tg->base;
            if (class_named(tg, "destroying_delete_t")) {
                r = f;
                *tag = tg;
            }
        }
    return r;
}

Expr* Parser::destroying_call(Func* dd, Type* tag, Type* cls, Expr* obj, SrcLoc loc) {
    Vec<Expr*> args{obj, var_ref(new_temp(tag, loc), loc)};
    for (usize i = 2; i < dd->ty->params.size(); ++i)
        args.push_back(cast(int_lit(dd->ty->params[i]->is_enum ? cls->align : cls->size, ulong_type, loc), dd->ty->params[i]));
    return call_func(dd, args, loc);
}

Expr* Parser::dynamic_cast_to(Expr* v, Type* to, SrcLoc loc) {
    bool is_ref = to->kind == TypeKind::Ref;
    Type* target = to->base;
    Expr* p = is_ref ? addr_of(v->is_lvalue() ? v : materialize(v)) : rvalue(v);
    bool to_void = !is_ref && target && target->kind == TypeKind::Void && p->ty->is_ptr() && p->ty->base->is_struct()
        && p->ty->base->sd->polymorphic;
    if (to_void) target = nullptr;
    else if (!p->ty->is_ptr() || !p->ty->base->is_struct() || !target || !target->is_struct()) {
        if (cxx() && !in_runtime() && (!in_template_code() || soft_probe()))
            fatal(loc, "cannot 'dynamic_cast' an operand of type '{}' to type '{}'", Types::display(v->ty),
                  Types::display(to));
        return is_ref ? un(ExprKind::Deref, target, cast(p, ptr(target))) : cast(p, to);
    }
    Type* from = p->ty->base;
    if (cxx() && !in_runtime() && !in_template_code() && ((target && !target->sd->complete) || !from->sd->complete))
        fatal(loc, "cannot 'dynamic_cast' an operand of type '{}' to type '{}' ({} is not a pointer or reference to a complete class)",
              Types::display(v->ty), Types::display(to), target && !target->sd->complete ? "target" : "source");
    u32 vo = 0;
    if (cxx() && ((!in_runtime() && (Types::pointee_cv(p->ty) & ~to->pcv))
                  || (target && from->sd != target->sd && is_base_of(target, from, nullptr)
                      && base_subobjects(target, from) > 1)))
        fatal(loc, "invalid 'dynamic_cast' from type '{}' to type '{}'", Types::display(v->ty),
              Types::display(to));
    if (target && (from->sd == target->sd || (is_base_of(target, from, &vo) && base_subobjects(target, from) == 1))) {
        Expr* r = upcast(p, target);
        return is_ref ? un(ExprKind::Deref, target, r) : cast(r, to);
    }
    if (!from->sd->polymorphic) fatal(loc, "dynamic_cast from a non-polymorphic class");
    if (is_ref) ++not_noexcept_;
    if (to_void) {
        Var* pv = new_temp(p->ty, loc);
        Func* off = dynamic_cast_offset_func(from, nullptr);
        Expr* cid = member(un(ExprKind::Deref, from, var_ref(pv, loc)), from->sd->cid_offset, int_type);
        Expr* c = cond_of({to, bin(ExprKind::Ne, int_type, cast(var_ref(pv, loc), long_type), int_lit(0, long_type)),
            cast(bin(ExprKind::Add, long_type, cast(var_ref(pv, loc), long_type), call(off, {cid, cast(var_ref(pv, loc), long_type)}, loc)), to),
            int_lit(0, to, loc)}, loc);
        return comma(assign(var_ref(pv, loc), p), c);
    }
    Var* pv = new_temp(p->ty, loc);
    Expr* set = assign(var_ref(pv, loc), p);
    Func* off = dynamic_cast_offset_func(from, target);
    Var* ov = new_temp(long_type, loc);
    Expr* cid = member(un(ExprKind::Deref, from, var_ref(pv, loc)), from->sd->cid_offset, int_type);
    Expr* nonnull = bin(ExprKind::Ne, int_type, cast(var_ref(pv, loc), long_type), int_lit(0, long_type));
    Expr* get_off = assign(var_ref(ov, loc), call(off, {cid, cast(var_ref(pv, loc), long_type)}, loc));
    Expr* ok =
        bin(ExprKind::LogAnd, int_type, nonnull,
            bin(ExprKind::Ne, int_type, comma(get_off, var_ref(ov, loc)), int_lit(LONG_MIN, long_type)));
    Expr* c = cond_of({ptr(target), ok,
        cast(bin(ExprKind::Add, long_type, cast(var_ref(pv, loc), long_type), var_ref(ov, loc)), ptr(target)),
        int_lit(0, ptr(target), loc)}, loc);
    return is_ref ? ref_cast_check(comma(set, c), target, loc) : cast(comma(set, c), to);
}
Expr* Parser::typeid_object(Type* t, SrcLoc loc) {
    while (t->kind == TypeKind::Ref) t = t->base;
    t = Types::unqual(t);
    if (t->kind == TypeKind::Array && t->elem()->cv)
        if (Type* s = array_minus_cv(t, t->elem()->cv)) t = s;
    const Entry* e = std_entry(interner().intern("type_info"));
    if (!e || e->kind != EntryKind::Type || !static_cast<Type*>(e->p)->sd->complete)
        fatal(loc, "'typeid' needs <typeinfo>, which is not included");
    Type* ti = static_cast<Type*>(e->p);
    StructDef* sd = t->is_struct() ? t->sd : nullptr;
    if (sd)
        if (auto it = class_typeids_.find(sd); it != class_typeids_.end()) return var_ref(it->second, loc);
    String key = type_key(t);
    bool internal = false;
    if (Func* lf = sd && sd->local_class ? sd->local_fn : nullptr)
        internal = !lf->cls && !lf->declared_inline && !lf->tmpl_inst && lf->constexpr_kind < 2 && !lf->runtime;
    for (u32 ns = sd && !sd->local_class ? sd->ns : 0; ns && !internal; ns = nss_[ns].parent)
        internal = nss_[ns].sym == 0 || interner().name(nss_[ns].sym).starts_with("(tu");
    if (internal) key += "#" + std::to_string(reinterpret_cast<uptr>(sd));
    Var*& g = typeids_[key];
    if (!g) {
        g = arena().make<Var>();
        String m = mangle(t);
        String gn = "__ftl_typeid<" + m + ">";
        if (typeid_names_[gn]++) gn += "." + key;
        g->name = interner().intern(gn);
        g->ty = ti;
        g->global = true;
        g->data().assign(ti->size, 0);
        g->has_init = true;
        g->relocs().push_back({0, i32(str_literal(m, loc)->ival)});
        prog_.globals.push_back(g);
    }
    if (sd) class_typeids_[sd] = g;
    return var_ref(g, loc);
}

Expr* Parser::typeid_dynamic(Expr* v, SrcLoc loc) {
    if (v->kind == ExprKind::Comma && v->b->kind == ExprKind::Deref) {
        Expr* t = typeid_dynamic(v->b, loc);
        return un(ExprKind::Deref, t->ty, comma(v->a, t->a));
    }
    Type* from = v->ty;
    while (from->kind == TypeKind::Ref) from = from->base;
    Type* ti = typeid_object(from, loc)->ty;
    if (!dyn_typeid_) dyn_typeid_ = class_id_func("__ftl_dyn_typeid", ptr(ti));
    bool of_ref = v->kind == ExprKind::Deref && v->a->ty->kind == TypeKind::Ref;
    bool null_check = v->kind == ExprKind::Deref && !of_ref
        && !(v->a->kind == ExprKind::Var && v->a->var->ty->kind == TypeKind::Ref);
    Expr* p = v->kind == ExprKind::Deref && !of_ref ? v->a : addr_of(v->is_lvalue() ? v : materialize(v));
    if (p->ty->kind == TypeKind::Ref) p = cast(p, ptr(from));
    Var* pv = new_temp(p->ty, loc);
    Expr* set = assign(var_ref(pv, loc), p);
    if (null_check)
        set = comma(set, when(bin(ExprKind::Eq, int_type, cast(var_ref(pv, loc), long_type), int_lit(0, long_type)),
                              lib_call(HookId::lib_throw_bad_typeid, {}, loc), loc));
    Expr* cid = member(un(ExprKind::Deref, from, var_ref(pv, loc)), from->sd->cid_offset, int_type);
    return un(ExprKind::Deref, ti, comma(set, call(dyn_typeid_, {cid}, loc)));
}

bool Parser::pod_layout_type(Type* t) {
    t = t->elem();
    if (t->is_struct()) return t->sd->pod_layout;
    return t->is_scalar() || t->kind == TypeKind::Func;
}

#if FTLC_CUDA
static String tparam_code(usize i) { return i ? "T" + std::to_string(i - 1) + "_" : String("T_"); }

static StringView ref_qualifier(const Type* t) { return t->mref == 1 ? "R" : t->mref == 2 ? "O" : ""; }

static const char* const anonymous_namespace = "12_GLOBAL__N_1";

static String length_and_name(StringView n) {
    if (n == "std ") n.remove_suffix(1);
    return std::to_string(n.size()) + String(n);
}

String Parser::namespace_code(u32 ns) const {
    const StringView name = interner().name(nss_[ns].sym);
    return !nss_[ns].sym || name.starts_with('(') ? String(anonymous_namespace) : length_and_name(name);
}

#endif
String Parser::mangle_plain(Type* t) {
#if FTLC_CUDA
    if (t->kind == TypeKind::TParam || t->kind == TypeKind::Dep) [[unlikely]] return mangle_dependent(t);
#endif
    if (t->cv) return String(t->cv & Type::cv_volatile ? "V" : "") + (t->cv & Type::cv_const ? "K" : "") + mangle_plain(t->unq);
    if (t->chr) return t->chr == 1 ? "Du" : t->chr == 2 ? "Ds" : t->chr == 3 ? "Di" : "w";
    if (t->is_enum)
#if FTLC_CUDA
        if (const EnumDef* d = enum_def(t); d && !d->key.empty() && (!d->anon || !d->typedef_name.empty())) {
            StringView k(d->typedef_name.empty() ? d->key : d->typedef_name);
#else
        if (const EnumDef* d = enum_def(t); d && !d->anon && !d->key.empty()) {
            StringView k(d->key);
#endif
            k = k.substr(0, k.find('#'));
            if (usize c = k.rfind("::");
                d->cls && c != StringView::npos && (!d->cls->sd->local_fn || k.find('<') != StringView::npos)) {
                String o = mangle_plain(d->cls);
                if (o.size() > 2 && o[0] == 'N') o = o.substr(1, o.size() - 2);
                StringView n = k.substr(c + 2);
#if FTLC_CUDA
                return "N" + o + length_and_name(n) + "E";
#else
                return "N" + o + std::to_string(n.size()) + String(n) + "E";
#endif
            }
            if (!k.empty() && k.find('<') == StringView::npos) {
                Vec<StringView> parts;
                for (usize at = 0;;) {
                    usize c = k.find("::", at);
                    parts.push_back(k.substr(at, c == StringView::npos ? StringView::npos : c - at));
                    if (c == StringView::npos) break;
                    at = c + 2;
                }
                bool in_std = parts.size() > 1 && parts[0] == "std";
                String r = in_std ? "St" : "";
#if FTLC_CUDA
                for (usize i = in_std; i < parts.size(); ++i) {
                    const bool anonymous = parts[i].starts_with("(") && Cuda::on();
                    r += anonymous ? String(anonymous_namespace) : length_and_name(parts[i]);
                }
#else
                for (usize i = in_std; i < parts.size(); ++i) r += std::to_string(parts[i].size()) + String(parts[i]);
#endif
                return parts.size() > (in_std ? 2u : 1u) ? "N" + r + "E" : r;
            }
        }
    if (t->mem_of && !t->nullp && t->mem_of->is_class()) {
        if (t->kind != TypeKind::Ptr) return "M" + mangle_plain(t->mem_of) + mangle_plain(t->base);
        const Type* f = t->base;
        if (f->kind == TypeKind::Func) {
            String r = String(t->pcv & Type::cv_volatile ? "V" : "") + (t->pcv & Type::cv_const ? "K" : "")
                + (f->nx ? "DoF" : "F") + mangle_plain(f->base);
            for (usize i = 1; i < f->params.size(); ++i) r += mangle_plain(f->params[i]);
#if FTLC_CUDA
            r += f->variadic ? "z" : f->params.size() <= 1 ? "v" : "";
            return "M" + mangle_plain(t->mem_of) + r + String(ref_qualifier(t)) + "E";
#else
            return "M" + mangle_plain(t->mem_of) + r + (f->variadic ? "z" : f->params.size() <= 1 ? "v" : "") + "E";
#endif
        }
    }
    switch (t->vkind()) {
        case TypeKind::Void: return "v";                case TypeKind::Bool: return "b";
        case TypeKind::Char: return t->alt ? "a" : "c"; case TypeKind::UChar: return "h";
        case TypeKind::Short: return "s";               case TypeKind::UShort: return "t";
        case TypeKind::Int: return "i";                 case TypeKind::UInt: return "j";
        case TypeKind::Long: return t->alt ? "x" : "l"; case TypeKind::ULong: return t->alt ? "y" : "m";
#if !FTLC_CUDA
        case TypeKind::Float: return "f";               case TypeKind::Double: return "d";
#endif
#if FTLC_CUDA
        case TypeKind::Float: return "f";               case TypeKind::Double: return t->alt == 1 ? "e" : "d";
#endif
        case TypeKind::Ptr: return t->nullp ? "Dn" : "P" + mangle_plain(Types::pointee(t));
        case TypeKind::Ref: {
            if (t->copy_in) return mangle_plain(t->base);
            u8 q = t->pcv & ~t->base->cv & (Type::cv_const | Type::cv_volatile);
            String m = mangle_plain(t->base);
            if (q) m = String(q & Type::cv_volatile ? "V" : "") + (q & Type::cv_const ? "K" : "") + m;
            return (t->rref ? "O" : "R") + m;
        }
        case TypeKind::Array:
#if FTLC_CUDA
            if (is_value_param(t->count)) [[unlikely]]
                return "A" + tparam_code(value_param_index(t->count)) + "_" + mangle_plain(t->base);
#endif
            return "A" + (t->count == Type::unknown_count ? "" : std::to_string(t->count)) + "_"
                 + mangle_plain(t->base);
        case TypeKind::String: return "NSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE";
        case TypeKind::Func: {
#if FTLC_CUDA
            String r = String(t->fn_vol ? "V" : "") + (t->fn_const ? "K" : "") + (t->nx ? "DoF" : "F");
            r += mangle_plain(t->base);
#else
            String r = (t->nx ? "DoF" : "F") + mangle_plain(t->base);
#endif
            for (Type* p : t->params) r += mangle_plain(p);
#if FTLC_CUDA
            return r + (t->variadic ? "z" : t->params.empty() ? "v" : "") + String(ref_qualifier(t)) + "E";
#else
            return r + (t->variadic ? "z" : t->params.empty() ? "v" : "") + "E";
#endif
        }
        case TypeKind::Struct: {
            if (t->is_vector()) {
                String e = mangle_plain(t->base);
                return "St6vectorI" + e + "SaI" + e + "EE";
            }
            if (is_function_wrapper(t))
                return (move_only_wrappers_.contains(t->sd) ? "St18move_only_functionI" : "St8functionI")
                     + mangle_plain(t->base) + "E";
#if FTLC_CUDA
            if (t->sd->is_closure && Cuda::on() && !in_runtime()) [[unlikely]] return mangle_closure(t);
#endif
            StringView n = interner().name(t->sd->tmpl ? t->sd->tmpl->name : t->sd->linkage_name ? t->sd->linkage_name : t->sd->name);
            if (n == "__ftl_i128" || n == "__ftl_u128") return n[6] == 'i' ? "n" : "o";
            if (is_sf(t)) {
                static const char* const codes[] = {"e", "DF128_", "DF16_", "DF16b"};
                return codes[sf_index(t)];
            }
            if (is_cplx(t)) return "C" + mangle_plain(cplx_part(t));
            static const struct {
                StringView spelled, basic, mangled;
            } lib_classes[] = {
                {"", "basic_ostream<char,char_traits<char>>", "So"},
                {"", "basic_istream<char,char_traits<char>>", "Si"},
                {"iostream", "basic_iostream<char,char_traits<char>>", "Sd"},
                {"ifstream", "basic_ifstream<char,char_traits<char>>", "St14basic_ifstreamIcSt11char_traitsIcEE"},
                {"ofstream", "basic_ofstream<char,char_traits<char>>", "St14basic_ofstreamIcSt11char_traitsIcEE"},
                {"fstream", "basic_fstream<char,char_traits<char>>", "St13basic_fstreamIcSt11char_traitsIcEE"},
                {"", "basic_filebuf<char,char_traits<char>>", "St13basic_filebufIcSt11char_traitsIcEE"},
                {"", "basic_streambuf<char,char_traits<char>>", "St15basic_streambufIcSt11char_traitsIcEE"},
                {"", "basic_ios<char,char_traits<char>>", "St9basic_iosIcSt11char_traitsIcEE"},
                {"istringstream", "basic_istringstream<char,char_traits<char>,allocator<char>>", "NSt7__cxx1119basic_istringstreamIcSt11char_traitsIcESaIcEEE"},
                {"ostringstream", "basic_ostringstream<char,char_traits<char>,allocator<char>>", "NSt7__cxx1119basic_ostringstreamIcSt11char_traitsIcESaIcEEE"},
                {"stringstream", "basic_stringstream<char,char_traits<char>,allocator<char>>", "NSt7__cxx1118basic_stringstreamIcSt11char_traitsIcESaIcEEE"},
                {"", "basic_stringbuf<char,char_traits<char>,allocator<char>>", "NSt7__cxx1115basic_stringbufIcSt11char_traitsIcESaIcEEE"},
                {"string_view", "", "St17basic_string_viewIcSt11char_traitsIcEE"},
            };
            if (!t->sd->tmpl && !t->sd->user_class && n.starts_with("basic_") && n.ends_with(">"))
                for (auto& c : lib_classes)
                    if (n == c.basic) return String(c.mangled);
            String r;
            int depth = 0;
            bool in_std = false;
            for (u32 ns = t->sd->ns; ns; ns = nss_[ns].parent) {
                StringView sn = nss_[ns].sym ? interner().name(nss_[ns].sym) : StringView("_GLOBAL__N_1");
                if (sn.starts_with("(tu")) sn = "_GLOBAL__N_1";
                in_std = !nss_[ns].parent && sn == "std";
#if FTLC_CUDA
                r = (in_std ? String("St") : Cuda::on() ? namespace_code(ns) : length_and_name(sn)) + r;
#else
                r = (in_std ? String("St") : std::to_string(sn.size()) + String(sn)) + r;
#endif
                ++depth;
            }
#if FTLC_CUDA
            if (!in_std && !n.starts_with("__") && of_std(t->sd)) {
#else
            auto lib_class = [&](Type* c) {
                return c->sd->tmpl ? c->sd->tmpl->runtime : !c->sd->user_class && c->sd->def_pos && cxx_lib_pos(c->sd->def_pos);
            };
            if (!in_std && !n.starts_with("__") && lib_class(t)) {
#endif
                r = "St" + r;
                ++depth;
                in_std = true;
            }
            if (in_std && depth == 1 && !t->sd->user_class) {
                if (!t->sd->tmpl)
                    for (auto& c : lib_classes)
                        if (n == c.spelled) return String(c.mangled);
                if (t->sd->tmpl && n == "allocator") r = "S", n = "a";
                if (t->sd->tmpl && (n == "list" || n == "basic_stringbuf" || n == "basic_string" || n == "numpunct"))
                    r += "7__cxx11", depth = 2;
            }
            bool nested = depth > (in_std ? 1 : 0);
            Func* lf = t->sd->local_fn;
            if (lf && !t->sd->tmpl && !t->sd->outer && lf->name && !(lf->cls && lf->cls->sd->is_closure)) {
                String fe;
                StringView fname = interner().name(lf->cls ? lf->method : lf->name);
                if (usize c = fname.rfind("::"); c != StringView::npos) fname = fname.substr(c + 2);
#if FTLC_CUDA
                String own = length_and_name(fname);
#else
                String own = std::to_string(fname.size()) + String(fname);
#endif
                if (lf->cls) {
                    String cm = mangle_plain(lf->cls);
                    if (cm.starts_with("N")) cm = cm.substr(1, cm.size() - 2);
                    fe = (lf->const_method ? "NK" : "N") + cm + own + "E";
                } else {
                    String q;
                    for (u32 ns = lf->ns; ns; ns = nss_[ns].parent) {
#if FTLC_CUDA
                        q = namespace_code(ns) + q;
#else
                        StringView sn = nss_[ns].sym ? interner().name(nss_[ns].sym) : StringView("_GLOBAL__N_1");
                if (sn.starts_with("(tu")) sn = "_GLOBAL__N_1";
                        q = std::to_string(sn.size()) + String(sn) + q;
#endif
                    }
                    if (lf->attrs & FnAttr::Internal) own = "L" + own;
                    fe = q.empty() ? own : "N" + q + own + "E";
                }
                usize first = lf->hidden;
                if (fe != "4main") {
                    for (usize i = first; i < lf->ty->params.size(); ++i) fe += mangle_plain(lf->ty->params[i]);
                    if (first >= lf->ty->params.size()) fe += lf->ty->variadic ? "z" : "v";
                    else if (lf->ty->variadic) fe += "z";
                }
                if (lf->inst_of && !fe.contains('<'))
                    for (const auto& [key, inst] : lf->inst_of->func_inst)
                        if (inst == lf) {
                            fe += "I" + String(key) + "E";
                            break;
                        }
                String disc;
                if (auto it = local_disc_.find(t->sd); it != local_disc_.end())
                    disc = it->second <= 10 ? "_" + std::to_string(it->second - 1) : "__" + std::to_string(it->second - 1) + "_";
#if FTLC_CUDA
                return "Z" + fe + "E" + length_and_name(n) + disc;
#else
                return "Z" + fe + "E" + std::to_string(n.size()) + String(n) + disc;
#endif
            }
#if FTLC_CUDA
            if (Type* o = t->sd->outer; o && !of_std(t->sd))
#else
            if (Type* o = t->sd->outer; o && !lib_class(t))
#endif
                if (String om = mangle_plain(o); om.starts_with('N') || std::isdigit(u8(om[0]))) {
                    r = om.starts_with('N') ? om.substr(1, om.size() - 2) : om;
                    nested = true;
                }
#if FTLC_CUDA
            const bool spec = !t->sd->tmpl && t->sd->spec_of && !t->sd->primary_args.empty();
            if (spec) n = interner().name(t->sd->spec_of->name);
            if (usize c = n.rfind("::"); spec && c != StringView::npos) n = n.substr(c + 2);
            r += r == "S" ? String(n) : length_and_name(n);
            if (t->sd->tmpl || spec) {
#else
            r += r == "S" ? String(n) : std::to_string(n.size()) + String(n);
            if (t->sd->tmpl) {
#endif
                r += "I";
#if FTLC_CUDA
#else
                auto literal = [&](Type* vty, i64 value) {
                    Type* vt = vty && vty->is_integer() ? vty : int_type;
                    String l = "L" + mangle_plain(vt);
                    if (vt->is_unsigned()) l += std::to_string(u64(value));
                    else l += (value < 0 ? "n" : "") + std::to_string(value < 0 ? 0 - u64(value) : u64(value));
                    return l + "E";
                };
                for (auto& b : t->sd->primary_args.empty() ? t->sd->bindings : t->sd->primary_args) {
                    const TArg& a = b.second;
                    if (a.ty && a.ty->kind == TypeKind::TParam && a.ty->pack && a.ty->count == Type::unknown_count) {
                        r += "J";
                        for (Type* e : a.ty->params) r += e->ntv ? literal(e->base, e->count) : mangle_plain(e);
                        r += "E";
                    } else {
#endif
#if FTLC_CUDA
                const auto& args = t->sd->primary_args.empty() ? t->sd->bindings : t->sd->primary_args;
                for (const auto& b : args) r += mangle_targ(b.second);
#else
                        auto named = [&](u32 sym, const Func* f) {
                            StringView nm = interner().name(sym);
                            String q;
                            for (usize at = 0, c = 0; c != StringView::npos; at = c + 2) {
                                c = nm.find("::", at);
                                StringView s = nm.substr(at, c == StringView::npos ? c : c - at);
                                q += std::to_string(s.size()) + String(s);
                            }
                            if (nm.contains("::")) q = "N" + q + "E";
                            if (!f) return "L_Z" + q + "E";
                            for (usize i = f->hidden; i < f->ty->params.size(); ++i) q += mangle_plain(f->ty->params[i]);
                            return "XadL_Z" + q + (f->ty->variadic ? "z" : f->hidden >= f->ty->params.size() ? "v" : "") + "EE";
                        };
                        r += a.ty ? mangle_plain(a.ty) : a.fn() ? named(a.fn()->name, a.fn()) : a.obj() && a.ref ? named(a.obj()->name, nullptr)
                                                                                                  : literal(a.vty, a.value);
                    }
                }
#endif
                r += "E";
            }
            return nested ? "N" + r + "E" : r;
        }
        default: return Types::str(t);
    }
}

#if FTLC_CUDA
String Parser::mangle_targ(const TArg& a) {
    String r;
    if (a.tt() && !a.ty && Cuda::on()) [[unlikely]] return mangle_template(a.tt());
    auto literal = [&](Type* vty, i64 value) {
        Type* vt = vty && vty->is_integer() ? vty : int_type;
        const bool negative = value < 0 && !vt->is_unsigned();
        const u64 bits = static_cast<u64>(value);
        return "L" + mangle_plain(vt) + (negative ? "n" : "") + std::to_string(negative ? 0 - bits : bits) + "E";
    };
    if (a.ty && a.ty->kind == TypeKind::TParam && a.ty->pack && a.ty->count == Type::unknown_count) {
        r += "J";
        for (Type* e : a.ty->params) {
            TArg name;
            if (e->kind == TypeKind::Void && e->tmpl) name.set_tt(e->tmpl);
            else if (Cuda::on() && e->ntv && e->nt_obj()) name.set_obj(e->nt_obj()), name.ref = e->nt_ref;
            else if (Cuda::on() && e->ntv && e->nt_fn()) name.set_fn(e->nt_fn());
            else if (e->ntv) name.vty = e->base, name.value = e->count;
            if (name.tt() || name.obj() || name.fn() || member_function(name)) r += mangle_targ(name);
            else r += e->ntv ? literal(e->base, e->count) : mangle_plain(e);
        }
        r += "E";
    } else {
        auto named = [&](u32 sym, const Func* f) {
            StringView nm = interner().name(sym);
            String q;
            for (usize at = 0, c = 0; c != StringView::npos; at = c + 2) {
                c = nm.find("::", at);
                StringView s = nm.substr(at, c == StringView::npos ? c : c - at);
                q += length_and_name(s);
            }
            if (nm.contains("::")) q = "N" + q + "E";
            if (!f) return "L_Z" + q + "E";
            for (usize i = f->hidden; i < f->ty->params.size(); ++i) q += mangle_plain(f->ty->params[i]);
            return "XadL_Z" + q + (f->ty->variadic ? "z" : f->hidden >= f->ty->params.size() ? "v" : "") + "EE";
        };
        if (a.ty) r += mangle_plain(a.ty);
        else if (a.obj() && a.ref) {
            const StringView symbol = cuda_name(a.obj());
            r += symbol.starts_with("_ZN") ? "L" + String(symbol) + "E" : named(a.obj()->name, nullptr);
        } else if (member_function(a) || (a.fn() && a.fn()->cls && a.fn()->tmpl_inst)) r += "?";
        else if (a.fn() && a.fn()->inst_of && Cuda::on()) r += "XadL_Z" + mangle_function(a.fn()) + "EE";
        else if (a.fn()) r += named(a.fn()->name, a.fn());
        else r += a.obj() && Cuda::on() ? String("?") : literal(a.vty, a.value);
    }
    return r;
}

template <class F> Type* Parser::open_type(F make) {
    Override mode(tree_mode_, true), pattern(in_pattern_, true), lossy(tree_lossy_, false);
    Type* t = nullptr;
    return softly([&] { return (t = make()) != nullptr; }) && !tree_lossy_ ? t : nullptr;
}

String Parser::mangle_dependent(Type* t) {
    String q = String(t->cv & Type::cv_volatile ? "V" : "") + (t->cv & Type::cv_const ? "K" : "");
    if (t->cv) t = t->unq;
    if (t->kind == TypeKind::TParam)
        return t->count < 0 || t->ntv ? String("?") : q + tparam_code(static_cast<usize>(t->count));
    const DepNode* n = t->dep();
    if (!n) return "?";
    if (n->op == DepOp::Member) {
        String o = mangle_plain(n->qual);
        if (o.starts_with('N')) o = o.substr(1, o.size() - 2);
        StringView m = interner().name(n->sym);
        return q + "N" + o + length_and_name(m) + "E";
    }
    TemplateDef* td = n->tmpl;
    while (TemplateDef* c = alias_of_template(td)) td = c;
    if (td->is_alias) {
        Type* named = open_type([&] { return instantiate_alias(td, n->targs); });
        String r = named ? mangle_plain(named) : String("?");
        return q == "K" && r.starts_with('K') ? r : q + r;
    }
    auto expansion = [](const TArg& a) {
        return a.ty && a.ty->kind == TypeKind::TParam && a.ty->pack && a.ty->count >= 0;
    };
    auto targ = [&](const TArg& a) {
        if (expansion(a)) {
            const String code = tparam_code(static_cast<usize>(a.ty->count));
            return a.ty->ntv ? "X" + code + "E" : "Dp" + code;
        }
        if (a.tt() && a.tt()->ttp_index >= 0) return tparam_code(static_cast<usize>(a.tt()->ttp_index));
        if (a.ty || a.tt() || !a.vph) return mangle_targ(a);
        if (a.vph != 1 || !is_value_param(a.value)) return String("?");
        return "X" + tparam_code(value_param_index(a.value)) + "E";
    };
    Vec<TArg> full = n->targs;
    usize pack = 0;
    while (pack < td->params.size() && !td->params[pack].is_pack) ++pack;
    if (td->ttp_index < 0 && full.size() < pack && none_of(full, expansion)
        && !open_type([&] { return full = template_args(td, std::move(full), pack), t; }))
        return "?";
    const bool packed = td->ttp_index < 0 && pack < td->params.size() && full.size() >= pack;
    String args;
    for (usize i = 0; i < full.size() || (packed && i == pack); ++i) {
        if (packed && i == pack) args += "J";
        if (i < full.size()) args += targ(full[i]);
    }
    if (packed) args += "E";
    if (td->ttp_index >= 0) return q + tparam_code(static_cast<usize>(td->ttp_index)) + "I" + args + "E";
    String name(interner().name(td->name)), scope = mangle_scope(td);
    if (usize c = name.rfind("::"); c != String::npos) name = name.substr(c + 2);
    if (scope.empty() && td->runtime && !name.starts_with("__")) scope = "St";
    String own = std::to_string(name.size()) + name + "I" + args + "E";
    if (scope.empty() || scope == "St") return q + scope + own;
    return q + "N" + scope + own + "E";
}

String Parser::mangle_scope(u32 ns) {
    String r;
    for (; ns; ns = nss_[ns].parent) {
        const bool is_std = nss_[ns].sym == S_std && !nss_[ns].parent;
        r = (is_std ? String("St") : namespace_code(ns)) + r;
    }
    return r;
}

String Parser::mangle_scope(const TemplateDef* td) {
    String r = td->owner ? mangle_plain(td->owner) : mangle_scope(td->ns);
    return td->owner && r.starts_with('N') ? r.substr(1, r.size() - 2) : r;
}

#endif
namespace {
#if FTLC_CUDA
struct ItaniumText {
    StringView s;
    ItaniumText(const String& t) : s(t) {}
    char operator[](usize i) const { return i < s.size() ? s[i] : '\0'; }
    [[nodiscard]] StringView substr(usize i, usize n = StringView::npos) const {
        return i < s.size() ? s.substr(i, n) : StringView();
    }
    [[nodiscard]] usize find(char c, usize i) const { return s.find(c, i); }
    [[nodiscard]] usize size() const { return s.size(); }
};
#endif
struct ItaniumSubst {
#if FTLC_CUDA
    ItaniumText p;
#else
    StringView p;
#endif
    Vec<StringView> table;
    bool bad = false;
#if FTLC_CUDA
    static bool is_digit(char c) { return c >= '0' && c <= '9'; }
    static bool is_tparam(const ItaniumText& p, usize i) {
        return p[i] == 'T' && (p[i + 1] == '_' || is_digit(p[i + 1]));
    }
#endif
    usize name_end(usize i) {
        usize n = 0;
#if FTLC_CUDA
        if (is_tparam(p, i)) return p.find('_', i) + 1;
        if (p.substr(i, 2) == "Ul") {
            for (i += 2; !bad && i < p.size() && p[i] != 'E';) i = skip(i);
            return i < p.size() && p.find('_', i) != StringView::npos ? p.find('_', i) + 1 : (bad = true, p.size());
        }
#endif
        if (i < p.size() && p[i] == 'L') ++i;
        while (i < p.size() && p[i] >= '0' && p[i] <= '9') n = n * 10 + usize(p[i++] - '0');
        if (!n || i + n > p.size()) bad = true;
        return bad ? p.size() : i + n;
    }
#if FTLC_CUDA
    [[nodiscard]] bool enum_value(usize i) const {
        return Cuda::on() && p[i] == 'L' && (p[i + 1] == 'N' || is_digit(p[i + 1]));
    }
#endif
    usize disc_end(usize i) {
        if (i >= p.size() || p[i] != '_') return i;
        usize u = p.substr(i, 2) == "__" ? p.find('_', i + 2) : i + 1;
        return u < p.size() ? u + 1 : (bad = true, p.size());
    }
    usize skip_args(usize i) {
        for (++i; !bad && i < p.size() && p[i] != 'E';) i = p[i] == 'J' ? skip_args(i) : skip(i);
        return i + 1;
    }
#if FTLC_CUDA
    usize function_end(usize i) {
        if (p[i] == 'N') return skip(i);
        i = name_end(i);
        return p[i] == 'I' ? skip_args(i) : i;
    }
#endif
    usize skip(usize i) {
        if (bad || i >= p.size()) return bad = true, p.size();
        char c = p[i];
        if (std::strchr("vbcahstijlmxyfdnoewz", c)) return i + 1;
#if FTLC_CUDA
        if (c == 'D' && p.substr(i, 2) == "Dp") return skip(i + 2);
        if (is_tparam(p, i)) {
            i = name_end(i);
            return i < p.size() && p[i] == 'I' ? skip_args(i) : i;
        }
#endif
        if (c == 'D') return p.substr(i, 3) == "DoF" ? skip(i + 2) : i + 2;
        if (c == 'K' || c == 'V' || c == 'P' || c == 'R' || c == 'O' || c == 'C') return skip(i + 1);
        if (c == 'M') return skip(skip(i + 1));
        if (c == 'A') {
#if FTLC_CUDA
            if (is_tparam(p, i + 1)) i = name_end(i + 1) - 1;
#endif
            while (++i < p.size() && p[i] != '_') {}
            return skip(i + 1);
        }
        if (c == 'F') {
            for (++i; !bad && i < p.size() && p[i] != 'E';) i = skip(i);
            return i + 1;
        }
        if (c == 'L' && p.substr(i, 3) == "L_Z") {
#if FTLC_CUDA
            usize j = function_end(i + 3);
#else
            usize j = p.substr(i + 3, 1) == "N" ? skip(i + 3) : name_end(i + 3);
#endif
            while (!bad && j < p.size() && p[j] != 'E') j = skip(j);
            return j + 1;
        }
#if FTLC_CUDA
        if (c == 'L') return p.find('E', enum_value(i) ? skip(i + 1) : i) + 1;
        if (c == 'X' && is_tparam(p, i + 1)) return name_end(i + 1) + 1;
#else
        if (c == 'L') return p.find('E', i) + 1;
#endif
        if (c == 'X') return p.substr(i, 3) == "Xad" ? skip(i + 3) + 1 : (bad = true, p.size());
        if (c == 'N') {
            if (p.substr(i + 1, 1) == "K") ++i;
            i += p.substr(i + 1, 2) == "St" ? 3 : 1;
            while (!bad && i < p.size() && p[i] != 'E') i = p[i] == 'I' ? skip_args(i) : name_end(i);
            return i + 1;
        }
        if (c == 'Z') {
            usize e = p.substr(i + 1, 1) == "L" ? name_end(i + 1) : skip(i + 1);
#if FTLC_CUDA
            if (e < p.size() && p[e] == 'E' && p.substr(e + 1, 2) == "Ul") return name_end(e + 1);
#endif
            while (!bad && e < p.size() && p[e] != 'E') e = skip(e);
            return disc_end(name_end(e + 1));
        }
        if (c == 'S' && i + 1 < p.size() && std::strchr("oid", p[i + 1])) return i + 2;
        if (c == 'S' && p.substr(i, 2) == "Sa") return skip_args(i + 2);
        if (c == 'S' && p.substr(i, 2) == "St") i += 2;
        else if (c < '0' || c > '9') return bad = true, p.size();
        i = name_end(i);
        return i < p.size() && p[i] == 'I' ? skip_args(i) : i;
    }
    String ref_of(usize k) { return k == 0 ? String("S_") : "S" + seq(k - 1) + "_"; }
    static String seq(usize n) {
        String r;
        do r.insert(r.begin(), "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"[n % 36]), n /= 36; while (n);
        return r;
    }
    isize find(StringView key) {
        for (usize k = 0; k < table.size(); ++k)
            if (table[k] == key) return isize(k);
        return -1;
    }
    String args(usize& i) {
        String r(1, p[i]);
        for (++i; !bad && i < p.size() && p[i] != 'E';) r += p[i] == 'J' ? args(i) : type(i);
        ++i;
        return r + "E";
    }
    String type(usize& i) {
        usize b = i, e = skip(i);
        if (bad) return {};
        StringView key = p.substr(b, e - b);
        char c = p[b];
#if FTLC_CUDA
        if (c == 'X' && is_tparam(p, b + 1)) {
            i = e;
            return String(key);
        }
#endif
        if (usize n = c == 'X' ? 6 : p.substr(b, 3) == "L_Z" ? 3 : 0) {
            String r(p.substr(b, n));
#if FTLC_CUDA
            usize ne = function_end(i += n);
            r += p[i] == 'N' || p[ne - 1] == 'E' ? name(i, ne, true) : String(p.substr(i, ne - i));
#else
            usize ne = p.substr(i += n, 1) == "N" ? skip(i) : name_end(i);
            r += p[i] == 'N' ? name(i, ne, true) : String(p.substr(i, ne - i));
#endif
            for (i = ne; !bad && i < p.size() && p[i] != 'E';) r += type(i);
            r += String(p.substr(i, e - i)), i = e;
            return r;
        }
#if FTLC_CUDA
        if (enum_value(b)) {
            String r = "L" + type(++i);
            r += String(p.substr(i, e - i)), i = e;
            return r;
        }
        if (std::strchr("vbcahstijlmxyfdnoewzL", c)
            || (c == 'D' && p.substr(b, 3) != "DoF" && p.substr(b, 2) != "Dp")) {
#else
        if (std::strchr("vbcahstijlmxyfdnoewzL", c) || (c == 'D' && p.substr(b, 3) != "DoF")) {
#endif
            i = e;
            return String(key);
        }
        if (c == 'S' && e == b + 2 && std::strchr("oid", p[b + 1])) {
            i = e;
            return String(key);
        }
#if FTLC_CUDA
        if (c == 'N' || (c >= '0' && c <= '9') || c == 'S' || c == 'T') return name(i, e);
#else
        if (c == 'N' || (c >= '0' && c <= '9') || c == 'S') return name(i, e);
#endif
        if (isize k = find(key); k >= 0) {
            i = e;
            return ref_of(usize(k));
        }
        String r;
        if (c == 'Z') {
            ++i;
            if (p[i] == 'N') {
                r = "Z" + name(i, skip(i), true);
#if FTLC_CUDA
            } else if (usize g = name_end(i); g < p.size() && p[g] == 'I') {
                r = "Z" + name(i, skip_args(g), true);
#endif
            } else {
                usize n = name_end(i);
                r = "Z" + String(p.substr(i, n - i));
                i = n;
            }
            while (!bad && i < p.size() && p[i] != 'E') r += type(i);
#if FTLC_CUDA
            if (p.substr(i + 1, 2) == "Ul") {
                r += "EUl";
                for (i += 3; !bad && i < p.size() && p[i] != 'E';) r += type(i);
                r += String(p.substr(i, e - i)), i = e;
                table.push_back(key);
                return r;
            }
#endif
            usize n = disc_end(name_end(++i));
            r += "E" + String(p.substr(i, n - i));
            i = n;
            table.push_back(key);
            return r;
        }
#if FTLC_CUDA
        if (c == 'D' && p[b + 1] == 'p') {
            i += 2;
            r = "Dp" + type(i);
        } else if (c == 'A') {
            usize u = p.find('_', is_tparam(p, i + 1) ? name_end(i + 1) : i);
#else
        if (c == 'A') {
            usize u = p.find('_', i);
#endif
            r = String(p.substr(i, u + 1 - i));
            i = u + 1;
            r += type(i);
        } else if (c == 'F' || c == 'D') {
            r = c == 'D' ? "DoF" : "F";
            for (i += r.size(); !bad && i < p.size() && p[i] != 'E';) r += type(i);
            ++i;
            r += "E";
        } else if (c == 'K' || c == 'V') {
            for (; i < p.size() && (p[i] == 'K' || p[i] == 'V'); ++i) r += p[i];
            r += type(i);
        } else {
            r = String(1, c);
            ++i;
            r += type(i);
            if (c == 'M') r += type(i);
        }
        table.push_back(key);
        return r;
    }
    String name(usize& i, usize e, bool fn = false) {
        bool nested = p[i] == 'N';
        usize from = i + (nested ? 1 : 0);
        bool k_const = nested && p[from] == 'K';
        from += k_const;
        usize end = nested ? e - 1 : e;
        Vec<usize> ends;
        usize j = from;
        bool lead_st = p.substr(j, 2) == "St" || p.substr(j, 2) == "Sa";
        if (lead_st) j += 2;
        if (p.substr(from, 2) == "Sa") ends.push_back(j);
        while (!bad && j < end) {
            j = p[j] == 'I' ? skip_args(j) : name_end(j);
            ends.push_back(j);
        }
        if (bad || ends.empty()) return {};
        usize done = from, k = ends.size() - (fn ? 1 : 0);
        String r;
        while (k-- > 0)
            if (isize s = find(p.substr(from, ends[k] - from)); s >= 0) {
                if (k + 1 == ends.size()) {
                    i = e;
                    return ref_of(usize(s));
                }
                r = ref_of(usize(s)), done = ends[k];
                break;
            }
        if (done == from && lead_st) {
            r = String(p.substr(from, 2)), done = from + 2;
        }
        for (usize n = 0; n < ends.size(); ++n) {
            if (ends[n] <= done) continue;
            if (p[done] == 'I') r += args(done);
            else r += String(p.substr(done, ends[n] - done)), done = ends[n];
            if (bad) return {};
            if ((p.substr(from, 2) != "Sa" || n) && !(fn && n + 1 == ends.size()))
                table.push_back(p.substr(from, ends[n] - from));
        }
        i = e;
        return nested ? (k_const ? "NK" : "N") + r + "E" : r;
    }
};
}

String Parser::mangle(Type* t) {
    String plain = mangle_plain(t);
    ItaniumSubst s{plain, {}, false};
    usize i = 0;
    String r = s.type(i);
    return s.bad || i != plain.size() ? plain : r;
}

Expr* Parser::ref_cast_check(Expr* r, Type* target, SrcLoc loc) {
    Var* rp = new_temp(ptr(target), loc);
    Expr* set = assign(var_ref(rp, loc), r);
    Expr* c = when(bin(ExprKind::Eq, int_type, cast(var_ref(rp, loc), long_type), int_lit(0, long_type)),
                   lib_call(HookId::lib_throw_bad_cast, {}, loc), loc);
    return un(ExprKind::Deref, target, comma(comma(set, c), var_ref(rp, loc)));
}

void Parser::list_poly_bases() {
    Vec<StructDef*> seen;
    auto walk = [&](auto& self, StructDef* sd) -> void {
        for (const BaseSpec& b : sd->bases)
            if (!b.is_virtual && !std::ranges::contains(seen, b.ty->sd)) {
                seen.push_back(b.ty->sd);
                self(self, b.ty->sd);
            }
    };
    auto bases = [&](StructDef* sd) {
        seen.clear();
        walk(walk, sd);
        for (const VBase& v : sd->vbases) {
            if (!std::ranges::contains(seen, v.ty->sd)) seen.push_back(v.ty->sd);
            walk(walk, v.ty->sd);
        }
    };
    for (; poly_listed_ < poly_classes_.size(); ++poly_listed_) {
        Type* c = poly_classes_[poly_listed_];
        bases(c->sd);
        for (StructDef* b : seen) {
            PolyBase& pb = poly_bases_[b];
            pb.derived.push_back(c);
            ++pb.version;
        }
        ++poly_bases_[c->sd].version, ++poly_epoch_;
    }
    for (; objects_listed_ < object_classes_.size(); ++objects_listed_) {
        StructDef* sd = object_classes_[objects_listed_];
#if FTLC_CUDA
        if (Cuda::device())
            for (Func* method : sd->methods)
                if (method->is_virtual && !method->is_pure && Cuda::launches_for_host(method)) use(method);
#endif
        bases(sd);
        for (StructDef* b : seen) ++poly_bases_[b].version;
        ++poly_bases_[sd].version, ++poly_epoch_;
    }
}

Vec<Type*> Parser::poly_family(Type* t) {
    list_poly_bases();
    Vec<Type*> r;
    if (i32 id = t->sd->class_id; id > 0 && usize(id) <= poly_classes_.size() && poly_classes_[id - 1]->sd == t->sd)
        r.push_back(poly_classes_[id - 1]);
    if (auto it = poly_bases_.find(t->sd); it != poly_bases_.end())
        r.insert(r.end(), it->second.derived.begin(), it->second.derived.end());
    return r;
}

void Parser::finish_polymorphism() {
    SrcLoc loc{};
    list_poly_bases();
    u32 epoch = poly_epoch_;
    bool same = epoch == polished_epoch_;
    bool all = ids_classes_ != poly_classes_.size() || ids_subs_ != sub_ids_.size();
    bool subs = ids_subs_ != sub_ids_.size();
    ids_classes_ = poly_classes_.size(), ids_subs_ = sub_ids_.size();
    Vec<Type*> fam;
    auto family = [&](Func* f, Type* t) -> Vec<Type*>* {
        if (f->body && same && !subs) return nullptr;
        fam = poly_family(t);
        u32& n = ids_built_[f];
        if (f->body && !subs && n == fam.size()) return nullptr;
        n = u32(fam.size());
        return &fam;
    };
    auto when_id = [&](Func* f, i64 k, Expr* then, Expr*& r) {
        Expr* cnd = cond_of({r->ty,
            bin(ExprKind::Eq, int_type, var_node(f->params[0], int_type, loc), int_lit(k, int_type)), then, r}, loc);
        r = cnd;
    };
    auto ids_of = [&](Type* c) {
        Vec<i32> ids{c->sd->class_id};
        if (c->sd->poly_repeat) [[unlikely]]
            for (const SubId& sub : sub_ids_)
                if (sub.cls->sd == c->sd) ids.push_back(sub.id);
        return ids;
    };
    auto return_body = [&](Func* f, Expr* r) {
        f->body = block_of({return_of(r, loc)}, loc);
    };
    for (const DynamicCastOffset& d : dynamic_cast_offsets_) {
        Vec<Type*>* cs = family(d.f, d.from);
        if (!cs) continue;
        Expr* r = int_lit(d.target ? LONG_MIN : 0, long_type, loc);
        auto when_off = [&](i64 id, Expr* off) {
            if (d.target || off->kind != ExprKind::Int || off->ival != 0) when_id(d.f, id, off, r);
        };
        for (Type* c : *cs) {
            if (c->sd->poly_repeat) [[unlikely]] {
                Vec<Pair<i32, u32>> views;
                class_views(c, d.from, views);
                for (auto& [id, at] : views) {
                    u32 ot = 0;
                    if (!subobject_downcast(c, d.from, at, d.target, &ot)) continue;
                    when_off(id, dynamic_cast_offset(d, c, at, ot));
                }
                continue;
            }
            u32 ot = 0, of = 0;
            bool has_t = !d.target || c->sd == d.target->sd || is_base_of(d.target, c, &ot);
            if (c->sd != d.from->sd) is_base_of(d.from, c, &of);
            if (!d.target || c->sd == d.target->sd) ot = 0;
            if (!has_t) continue;
            bool down = d.target && d.from->sd != d.target->sd && is_base_of(d.from, d.target, nullptr);
            if (d.target && c->sd != d.target->sd
                && (base_subobjects(d.target, c) != 1 || (!down && !public_base(d.target, c))))
                continue;
            if (d.target && c->sd != d.from->sd && !public_base(d.from, down ? d.target : c)) continue;
            when_off(c->sd->class_id, dynamic_cast_offset(d, c, of, ot));
        }
        return_body(d.f, r);
    }
    for (auto& [t, f] : ddel_funcs_) {
        Vec<Type*>* cs = family(f, t);
        if (!cs) continue;
        Override in_f(fn_, f);
        f->locals.resize(f->params.size());
        Expr* r = int_lit(0, int_type, loc);
        for (Type* c : *cs) {
            Type* tag = nullptr;
            Func* dd = destroying_delete_of(c, &tag);
            if (!dd) continue;
            Type* want = dd->ty->params[0];
            Type* wb = want->is_ptr() && want->base->is_struct() && want->base->sd != c->sd ? want->base : nullptr;
            if (wb && (base_subobjects(wb, c) > 1 || !public_base(wb, c))) {
                if (!c->sd->has_objects) continue;
                Func* dt = full_dtor(c);
                fatal(dt ? dt->loc : loc, "'{}' is an {} base of '{}'", Types::display(wb),
                      base_subobjects(wb, c) > 1 ? "ambiguous" : "inaccessible", Types::display(c));
            }
            for (i32 id : ids_of(c)) {
                Expr* obj = cast(var_node(f->params[1], f->params[1]->ty, loc), ptr(c));
                if (wb) obj = upcast(obj, wb);
                Expr* call = destroying_call(dd, tag, c, obj, loc);
                when_id(f, id, comma(cast(call, void_type), int_lit(1, int_type, loc)), r);
            }
        }
        return_body(f, r);
    }
    for (auto& [t, f] : mdel_funcs_) {
        Vec<Type*>* cs = family(f, t);
        if (!cs) continue;
        static const u32 sym = interner().intern("operator delete");
        Override in_f(fn_, f);
        f->locals.resize(f->params.size());
        Expr* r = int_lit(0, int_type, loc);
        Vec<Func*> mt;
        collect_methods(t, sym, mt);
        for (Type* c : *cs) {
            if (c->sd == t->sd) continue;
            Vec<Func*> mc;
            collect_methods(c, sym, mc);
            Type* tag = nullptr;
            bool over_aligned = c->align > 16 && c->align > t->align;
            if ((!over_aligned && (mc.empty() || mc == mt)) || destroying_delete_of(c, &tag)) continue;
            if (mc.size() > 1 && c->sd->bases.size() > 1 && ambiguous_method(c, sym, mc).first) {
                if (!c->sd->has_objects) continue;
                Func* dt = full_dtor(c);
                fatal(dt ? dt->loc : loc, "request for member 'operator delete' is ambiguous in '{}'",
                      Types::display(c));
            }
            for (i32 id : ids_of(c)) {
                Expr* top = var_node(f->params[1], f->params[1]->ty, loc);
                Expr* rel = class_release(c, top, var_node(f->params[2], ulong_type, loc), false, false, loc);
                when_id(f, id, comma(cast(rel, void_type), int_lit(1, int_type, loc)), r);
            }
        }
        return_body(f, r);
    }
    for (auto& [t, f] : dsize_funcs_) {
        Vec<Type*>* cs = family(f, t);
        if (!cs) continue;
        Expr* r = int_lit(t->size, ulong_type, loc);
        for (Type* c : *cs)
            if (c->sd != t->sd && c->size != t->size)
                for (i32 id : ids_of(c)) when_id(f, id, int_lit(c->size, ulong_type, loc), r);
        return_body(f, r);
    }
    if (dyn_typeid_ && (!dyn_typeid_->body || all) && poly_classes_.size() > 8) {
        Type* rt = dyn_typeid_->ty->base;
        i64 lo = sub_ids_.empty() ? 1 : sub_ids_.back().id, n = i64(poly_classes_.size()) - lo + 1;
        if (!dyn_typeid_tab_) dyn_typeid_tab_ = constant_object(array(rt, n), {}, {}, loc);
        Var* tab = dyn_typeid_tab_;
        tab->ty = array(rt, n);
        tab->data().assign(tab->ty->size, 0);
        tab->relocs().clear();
        for (Type* c : poly_classes_) {
            Expr* o = typeid_object(c, loc);
            addr_of(o);
            for (i32 id : ids_of(c)) tab->relocs().push_back({u32((id - lo) * rt->size), -1, o->var, 0});
        }
        auto slot = [&] {
            Expr* id = var_node(dyn_typeid_->params[0], int_type, loc);
            return cast(bin(ExprKind::Sub, int_type, id, int_lit(lo, int_type, loc)), uint_type);
        };
        Stmt* unknown = mk_stmt(StmtKind::If, loc);
        unknown->expr = bin(ExprKind::Ge, int_type, slot(), int_lit(n, uint_type, loc));
        unknown->body = return_of(int_lit(0, rt, loc), loc);
        Expr* off = bin(ExprKind::Mul, long_type, cast(slot(), long_type), int_lit(rt->size, long_type, loc));
        Expr* at = bin(ExprKind::Add, ptr(char_type), cast(addr_of(var_ref(tab, loc)), ptr(char_type)), off);
        dyn_typeid_->body = block_of({unknown, return_of(un(ExprKind::Deref, rt, cast(at, ptr(rt))), loc)}, loc);
    } else if (dyn_typeid_ && (!dyn_typeid_->body || all)) {
        Type* rt = dyn_typeid_->ty->base;
        Expr* r = int_lit(0, rt, loc);
        for (Type* c : poly_classes_)
            for (i32 id : ids_of(c)) when_id(dyn_typeid_, id, addr_of(typeid_object(c, loc)), r);
        return_body(dyn_typeid_, r);
    }
    list_poly_bases();
    for (usize i = poly_epoch_ == polished_epoch_ ? dispatch_checked_ : 0; i < dispatch_order_.size(); ++i)
        if (Func* f = dispatch_order_[i]; dispatch_version_[f] != poly_bases_[f->cls->sd].version) {
            u32 v = poly_bases_[f->cls->sd].version;
            build_dispatcher(f, dispatchers_[f]);
            dispatch_version_[f] = v;
        }
    dispatch_checked_ = dispatch_order_.size();
    polished_epoch_ = epoch;
}

Expr* Parser::elementwise_init(Expr* dst, Expr* src, SrcLoc loc) {
    if (dst->ty->kind == TypeKind::Array && src->kind == ExprKind::InitList) {
        Expr* r = nullptr;
        for (usize k = 0; k < src->args().size(); ++k)
            r = comma(r, elementwise_init(index(dst, int_lit(i64(k), long_type), loc), src->args()[k], loc));
        return r;
    }
#if FTLC_CUDA
    if (!dst->ty->is_class()) return assign(dst, src);
    if (src->kind == ExprKind::InitList) return aggregate_init(dst, src);
    return src->ty->is_struct() && src->ty->sd == dst->ty->sd ? copy_into(dst, src, loc, true) : assign(dst, src);
#else
    return dst->ty->is_class() && src->kind == ExprKind::InitList ? aggregate_init(dst, src) : assign(dst, src);
#endif
}

Expr* Parser::static_ref_init(Var* g, Expr* init, SrcLoc loc) {
    Type* bt = g->ty->base;
    if (init->kind == ExprKind::InitList && init->args().size() == 1) {
        Type* et = Types::unqual(init->args()[0]->ty);
        Type* ub = Types::unqual(bt);
        if (!ub->is_class() || (init->args()[0]->kind != ExprKind::InitList && et->is_class()
                                && (et->sd == ub->sd || is_base_of(ub, et, nullptr))))
            init = init->args()[0];
    }
    if (cxx() && !g->ty->rref && init->kind != ExprKind::InitList)
        if (Expr* rc = ref_conversion(init, bt)) init = rc;
    if (Var* v = folded_object(init)) init = var_ref(v, loc);
    check_ref_rvalue(g->ty, init, 0, false, loc);
    Expr* last = comma_last(init);
    Expr* p = nullptr;
    bool lvalue = last->is_lvalue() || (designates_lvalue(last) && same_type(Types::unqual(last->ty), Types::unqual(bt)));
    if (bt->kind == TypeKind::Func) p = addr_of(bind_fn_ref(init, g->ty));
    else if (lvalue && !(last->kind == ExprKind::Var && last->var->is_temp && !last->var->global) && !last->bit_width) {
        p = addr_of(init);
        bool lib_base = lib_base_of(bt, last->ty);
        if (!lib_base && ref_binds_converted(Types::unqual(bt), last)) p = nullptr;
        else if (bt->is_class() || lib_base) p = upcast(p, bt);
        else if (bt->is_scalar() && !same_type(p->ty->base, bt)
                 && !(similar_ptr(p->ty->base, bt) && qual_converts(p->ty->base, bt)))
            p = nullptr;
        if (Expr* r = p ? temp_root(init, temps_.size()) : nullptr; r && r->kind == ExprKind::Var && r->var->is_temp
            && !r->var->global && fn_ && std::ranges::contains(fn_->locals, r->var)) {
            Var* v = r->var;
            to_static(v, fn_, String(interner().name(g->name)) + ".ref");
            v->tls = g->tls;
            Var* pv = new_temp(p->ty, loc);
            Expr* c = assign(var_ref(pv, loc), p);
            p = comma(register_static_dtor(v, c, loc), var_ref(pv, loc));
        }
    }
    if (!p) {
        bt = bound_array(bt, init);
        Type* tt = bt->is_class() && init->kind != ExprKind::InitList && Types::unqual(init->ty)->is_class()
                && is_base_of(bt, Types::unqual(init->ty), nullptr)
            ? Types::unqual(init->ty)
            : bt;
        Var* t = new_global(String(interner().name(g->name)) + ".ref" + std::to_string(static_counter_++), tt);
        t->tls = g->tls;
        Expr* c = tt->is_class()                                                  ? init_object(t, init, loc)
            : tt->kind == TypeKind::Array && init->kind == ExprKind::InitList ? class_array_init(var_ref(t, loc), init, loc)
            : tt->kind == TypeKind::Array                                     ? copy_into(var_ref(t, loc), init, loc, true)
                                                                              : assign(var_ref(t, loc), init);
        if (!c) fatal(loc, "cannot initialize the reference's temporary");
        if (constinit_vars_.contains(g)) constinit_vars_.insert(t);
        constinit_dynamic(t, c, loc);
#if FTLC_CUDA
        Override no_addresses(ce_no_ptr_int_, true);
        if (!t->tls && !tt->elem()->is_owning() && !destroy_runs_code(tt) && !never_constant(c, t)
            && const_eval_into(t, c, t->data())) {
            const u8 cv = (bt->cv | g->ty->pcv) & (Type::cv_const | Type::cv_volatile);
            t->has_init = true;
            t->is_const = t->const_agg = cv == Type::cv_const;
            c = nullptr;
        } else {
            c = register_static_dtor(t, c, loc);
        }
#else
        c = register_static_dtor(t, c, loc);
#endif
        p = comma(c, tt == bt ? addr_of(var_ref(t, loc)) : upcast(addr_of(var_ref(t, loc)), bt, true));
    }
#if FTLC_CUDA
    if (ConstVal c = has_effects(p) ? ConstVal{} : const_value(p);
        c.kind == ConstVal::Sym && c.var && !c.var->tls && !Cuda::placed_later(c.var)) {
#else
    if (ConstVal c = has_effects(p) ? ConstVal{} : const_value(p); c.kind == ConstVal::Sym && c.var && !c.var->tls) {
#endif
        Var::Reloc r{0, -1};
        r.target = c.var;
        r.addend = c.i;
        g->relocs().push_back(r);
        g->has_init = true;
        return nullptr;
    }
    Expr* ve = var_node(g, g->ty, loc);
    return bin(ExprKind::Assign, g->ty, ve, p);
}

void Parser::flex_storage(Var* g, Type* ty, Expr* init) {
    if (!ty->is_struct() || !init || init->kind != ExprKind::InitList || ty->sd->fields.empty()) return;
    const Field& lf = ty->sd->fields.back();
    usize nf = ty->sd->fields.size();
    if (lf.ty->kind != TypeKind::Array || lf.ty->size != 0 || !lf.ty->base->size || init->args().size() < nf) return;
    Expr* la = init->args()[nf - 1];
    usize n = init->args().size() - (nf - 1);
    if (init->args().size() == nf && la->kind == ExprKind::InitList) n = la->args().size();
    else if (init->args().size() == nf && la->kind == ExprKind::Str) n = lx_.strings[la->ival].size();
    usize need = lf.offset + n * lf.ty->base->size;
    if (g->cdata().size() < need) g->data().resize(need, 0);
}

#if FTLC_CUDA
void Parser::note_static(u32 name, Var* v) {
    fn_statics_.push_back({fn_, name, v});
    if (Cuda::device() && !in_runtime() && !Cuda::runs_on_device(fn_)) [[unlikely]] Cuda::host_statics.insert(v);
}

#endif
Stmt* Parser::static_local(u32 name, Type* ty, SrcLoc loc, const DeclSpec& ds, u8& dcv, Type*& auto_first) {
    bool is_const = ds.is_const || ds.is_constexpr, tls = ds.is_tls;
    bool no_ptr_int = exchange(ce_no_ptr_int_, false);
    String uname = String(interner().name(name)) + "." + std::to_string(static_counter_++);
    Pair<Var*, Var*>* fs = field_static();
    Var* g = fs && fs->first ? fs->first : new_global(uname, ty);
    g->loc = loc;
    Var* guard = fs && fs->second ? fs->second : new_global(uname + ".guard", long_type);
    if (fs) *fs = {g, guard}, g->relocs().clear();
    g->tls = guard->tls = tls;
    note_section(g, ds.from, pos_);
    if (ds.is_constinit) constinit_vars_.insert(g);
    guard->lazy_guard = tls;
    if (!static_seq_) static_seq_ = new_global("__ftl_static_seq", long_type);
    declare(name, EntryKind::Var, g, 0, loc);
#if FTLC_CUDA
    note_static(name, g);
#else
    fn_statics_.push_back({fn_, name, g});
#endif
    usize tm = temps_.size();
    usize rb = ref_bound_.size();
    last_il_array_ = nullptr;
    struct DropCleanup {
        Vec<LiveObj>& live;
        usize at;
        Var* guard;
        ~DropCleanup() {
            if (live.size() > at && live[at].v == guard) live.erase(live.begin() + at);
        }
    } drop{live_, live_.size(), guard};
    if (cxx() && !tls) {
        guard->rare.own().cleanup = rt("__ftl_guard_abort");
        live_.push_back({guard, depth(), false, true});
    }
    Expr* init = nullptr;
    Vec<Expr*> args;
    bool paren = false, init_last = false, init_parens = false;
    if (accept(Tok::Assign)) {
        init_parens = paren_init(ds.decltype_auto);
        init = initializer();
        init_last = true;
    } else if (is(Tok::LBrace)) init = initializer(), enum_direct_list(ty, init);
    else if (is(Tok::LParen)) {
        args = parse_args();
        paren = true;
    }
    bool braced = init && init->kind == ExprKind::InitList;
    if (ds.is_auto || ty->kind == TypeKind::Dep) {
        declared_type(ds, ty, dcv, init, args, paren, auto_first, name, loc, init_last, init_parens);
        g->ty = ty;
        g->data().assign(ty->size, 0);
    }
    if (ty->kind == TypeKind::Array && ty->count < 0 && init) {
        ty = complete_array(ty, init);
        g->ty = ty;
        g->data().assign(ty->size, 0);
    }
    auto image = [&] {
        Type* e = ty->elem();
        g->has_init = true;
        g->ro_image = is_const && e->kind != TypeKind::Ptr && e->kind != TypeKind::Ref && !e->mem_of && !e->vol
            && !e->atomic && !(e->cv & Type::cv_volatile) && !(e->is_struct() && e->sd && e->sd->has_volatile);
        return mk_stmt(StmtKind::Block, loc);
    };
    if (ty->is_integer() && (!ty->is_enum || is_const) && (init || (paren && args.size() == 1))) {
        Expr* src = init ? init : args[0];
        if (src->kind == ExprKind::InitList && src->args().size() == 1) src = src->args()[0];
        i64 cv;
        ce_no_ptr_int_ = no_ptr_int;
        bool ok = src->kind != ExprKind::InitList && (src->ty->is_arith() || (cxx() && src->ty->is_class()))
            && (ds.is_constexpr || !src->ty->is_arith() || !never_constant(src, g))
            && softly([&] { return const_eval(src->ty->is_class() ? check_init(ty, src) : cast(rvalue(src), ty), &cv); });
        ce_no_ptr_int_ = false;
        if (ok) {
            cv = wrap_int(cv, ty);
            write_const(g, ty, int_lit(cv, ty, loc), 0);
            if (is_const) {
                g->is_const = true;
                g->const_init = true;
                g->const_value = cv;
            }
            return image();
        }
    }
    if (ty->is_float() && ty->size <= 8 && (init || (paren && args.size() == 1))) {
        Expr* src = init ? init : args[0];
        if (src->kind == ExprKind::InitList && src->args().size() == 1) src = src->args()[0];
        if (f64 dv; src->kind != ExprKind::InitList && src->ty->is_arith() && (ds.is_constexpr || !never_constant(src, g))
            && const_eval_float(cast(rvalue(src), ty), &dv)) {
            Expr* f = mk(ExprKind::Float, ty, loc);
            f->fval = ty->size == 4 ? f32_as_f64(f32_value(dv)) : dv;
            write_const(g, ty, f, 0);
            if (is_const) g->is_const = g->const_agg = true;
            return image();
        }
    }
#if FTLC_CUDA
    if (Cuda::on())
        if (Cuda::Space sp = Cuda::space_of(g); sp == Cuda::Space::Shared || sp == Cuda::Space::SharedDynamic)
            return mk_stmt(StmtKind::Block, loc);
#endif
    flex_storage(g, ty, init);
    Expr* c;
    if (ty->kind == TypeKind::Ref) {
        if (paren && args.size() == 1) init = args[0];
        else if (paren && args.size() > 1) {
            init = paren_args(args, loc);
        }
        if (!init) fatal(loc, "reference must be initialized");
        ref_array_elems(ty, init);
        c = static_ref_init(g, init, loc);
        if (!c) return mk_stmt(StmtKind::Block, loc);
    } else if (ty->is_class()) {
        if (paren) {
            c = construct(ty, var_ref(g, loc), args, loc);
            if (!c) {
                Expr* list = paren_args(args, loc);
                c = aggregate_init(var_ref(g, loc), list);
            }
        } else if (init) {
            c = init_object(g, init, loc);
        } else {
            Vec<Expr*> none;
            c = construct(ty, var_ref(g, loc), none, loc);
        }
    } else if (!init && !paren && (init = default_class_array_init(ty, loc))) {
        c = class_array_init(var_ref(g, loc), init, loc, true);
    } else if (is_ctor_class_array(ty, init)) {
        c = class_array_init(var_ref(g, loc), init, loc);
    } else if (ty->kind == TypeKind::Array && init && init->kind == ExprKind::InitList) {
        Type* et = ty->elem();
        if (et->is_scalar() && !et->needs_zero_init()) {
            Expr* chk = check_init(ty, init);
            if (constant_init(chk)) {
                write_const(g, ty, chk, 0);
                return image();
            }
            Vec<u8> img;
            ce_no_ptr_int_ = no_ptr_int;
            bool ok = et->is_arith() && !is_sf(et) && !is_i128(et) && const_eval_data(chk, ty, img);
            ce_no_ptr_int_ = false;
            if (ok) {
                g->data() = std::move(img);
                return image();
            }
        }
        auto elems = [&](auto& self, Expr* arr, Expr* list) -> Expr* {
            Expr* r = nullptr;
            for (usize k = 0; k < list->args().size(); ++k) {
                Expr* el = index(arr, int_lit(i64(k), long_type), loc);
                Expr* a = list->args()[k];
                r = comma(
                    r,
                    el->ty->is_class()
                        ? (a->kind == ExprKind::InitList           ? list_init(el->ty, el, a, loc)
                               : is_sf(el->ty) || is_i128(el->ty) ? assign(el, a)
                                                                    : construct_element(el->ty, el, a, loc))
                        : el->ty->kind == TypeKind::Array && a->kind == ExprKind::InitList ? self(self, el, a)
                                                                                           : assign(el, a)
                );
            }
            return r;
        };
        if (et->is_struct() && et->sd && any_of(init->args(), [&](Expr* a) {
                return a->kind != ExprKind::InitList && !same_type(Types::unqual(a->ty), Types::unqual(et));
            }))
            init = check_init(ty, init);
        c = elems(elems, var_ref(g, loc), init);
    } else if (paren && ty->is_vector()) {
        c = vector_init(g, args, nullptr, loc);
    } else if (paren && ty->is_string() && args.size() > 1) {
        c = string_ctor_n(var_ref(g, loc), args, loc);
    } else {
        if (paren && !args.empty()) init = args[0];
        c = init ? assign(var_ref(g, loc), init) : nullptr;
    }
    if (cxx() && braced && last_il_array_ && is_init_list(Types::unqual(unref(ty))))
        for (Var* a : with_nested_lists({last_il_array_})) {
            to_static(a, fn_, "__il"), c = register_static_dtor(a, c, loc);
            if (exc_active_) il_extended_.push_back(a);
        }
    Type* et = ty->elem();
    bool observable_dtor = destroy_runs_code(ty);
    if (in_runtime() && et->is_class() && derives_from_named(et, "basic_streambuf")) observable_dtor = false;
#if FTLC_CUDA
    if (!c && !observable_dtor && temps_.size() == tm && ref_bound_.size() == rb) return image();
#endif
    bool constexpr_obj = is_const && !no_ptr_int && et == ty;
    if (c && ty->kind != TypeKind::Ref) constinit_dynamic(g, c, loc);
    if (c && (et->is_class() || (ty->is_ptr() && !in_runtime())) && (!observable_dtor || constexpr_obj)
        && (ds.is_constexpr || (temps_.size() == tm && !never_constant(c, g)))
        && const_eval_into(g, c, g->data())) {
        if (is_const) g->const_agg = true;
        temps_.resize(tm);
        return image();
    }
    if (Expr* e = static_ref_temps(rb, tm, fn_, loc)) c = comma(c, e);
    if (Expr* t = flush_temps(tm)) c = comma(c, t);
    Stmt* s = mk_stmt(StmtKind::If, loc);
    Expr* seen = var_ref(guard, loc);
    if (arch_info.arch == Arch::A64 && !tls)
        seen = asm_expr(AsmOp::AtomicLoad, 8, {int_lit(0, long_type), cast(addr_of(seen), long_type)}, loc);
    s->expr = bin(tls ? ExprKind::Eq : ExprKind::Le, int_type, seen, int_lit(0, long_type));
    if (tls) {
        Expr* seq = comma(
            c,
            assign(
                var_ref(static_seq_, loc), binary(ExprKind::Add, var_ref(static_seq_, loc), int_lit(1, long_type), loc)
            )
        );
        s->body = expr_stmt(comma(seq, assign(var_ref(guard, loc), var_ref(static_seq_, loc))), loc);
    } else {
        Stmt* claim = mk_stmt(StmtKind::If, loc);
        claim->expr = rt_call(HookId::rt_guard_acquire, {addr_of(var_ref(guard, loc))}, loc);
        Expr* done = rt_call(
            "__ftl_guard_release", {addr_of(var_ref(guard, loc)), addr_of(var_ref(static_seq_, loc))}, loc
        );
        claim->body = expr_stmt(comma(c, done), loc);
        s->body = claim;
    }
    s->body->likely = -1;
    if (observable_dtor) {
        static_objs_.push_back({g, guard});
        if (tls) tls_objs_.push_back({g, guard});
    }
    return s;
}

void Parser::wrap_main_for_statics() {
    if (static_objs_.empty() || !prog_.main) return;
    for (usize i = 0; i < static_objs_.size(); ++i)
        if (Func* d = full_dtor(static_objs_[i].obj->ty->elem()); d && !d->body) use(d), drain_lazy();
    no_static_pick_ = true;
    Func* user = prog_.main;
    user->name = interner().intern("main.user");
    Func* w = arena().make<Func>();
    w->name = interner().intern("main");
    w->ty = user->ty;
    w->loc = user->loc;
    prog_.funcs.push_back(w);
    SrcLoc loc = user->loc;
    Func* sf = internal_func(interner().intern("main.statics"), void_type, {});
    sf->loc = loc;
    Override in_sf(fn_, sf);
    Var* k = new_temp(long_type, loc);
    auto count_down = [&] {
        Stmt* l = mk_stmt(StmtKind::For, loc);
        l->init = expr_stmt(assign(var_ref(k, loc), var_ref(static_seq_, loc)), loc);
        l->expr = binary(ExprKind::Gt, var_ref(k, loc), int_lit(0, long_type), loc);
        l->step = incdec(var_ref(k, loc), false, false, loc);
        return l;
    };
    auto destroy_at_k = [&](const auto& so) {
        Stmt* s = mk_stmt(StmtKind::If, loc);
        s->expr = bin(ExprKind::Eq, int_type, var_ref(so.seq, loc), var_ref(k, loc));
        s->body = destroy_var(so.obj);
        return s;
    };
    auto chain = [](Stmt* block, Stmt**& at, Stmt* d) {
        if (at) *at = d;
        else block->list().push_back(d);
        at = &d->els;
    };
    Stmt* sb = mk_stmt(StmtKind::Block, loc);
    if (any_of(static_objs_, [](const auto& so) { return so.obj->tls; })) {
        Var* top = new_temp(long_type, loc);
        auto set_top = [&] { return assign(var_ref(top, loc), var_ref(static_seq_, loc)); };
        Stmt* tl = count_down();
        tl->init = expr_stmt(comma(set_top(), assign(var_ref(k, loc), var_ref(top, loc))), loc);
        Stmt* tb = mk_stmt(StmtKind::Block, loc);
        Stmt** tls_at = nullptr;
        for (auto& so : static_objs_)
            if (so.obj->tls) {
                Stmt* s = destroy_at_k(so);
                Stmt* clear = expr_stmt(assign(var_ref(so.seq, loc), int_lit(-1, long_type, loc)), loc);
                Stmt* again = mk_stmt(StmtKind::If, loc);
                again->expr = binary(ExprKind::Ne, var_ref(static_seq_, loc), var_ref(top, loc), loc);
                Expr* next_k = binary(ExprKind::Add, var_ref(top, loc), int_lit(1, long_type, loc), loc);
                again->body = expr_stmt(comma(set_top(), assign(var_ref(k, loc), next_k)), loc);
                s->body = block_of({clear, s->body, again}, loc);
                chain(tb, tls_at, s);
            }
        tl->body = tb;
        sb->list().push_back(tl);
    }
    Stmt* loop = count_down();
    loop->step = assign(var_ref(k, loc), var_ref(static_seq_, loc));
    Expr* down = binary(ExprKind::Sub, var_ref(k, loc), int_lit(1, long_type), loc);
    Stmt* objs = mk_stmt(StmtKind::Block, loc);
    objs->list().push_back(expr_stmt(assign(var_ref(static_seq_, loc), down), loc));
    Stmt** at = nullptr;
    for (usize i = 0; i < static_objs_.size(); ++i)
        if (StaticObj so = static_objs_[i]; !so.obj->tls) {
            Stmt* d = destroy_at_k(so);
            d->body = block_of({d->body, expr_stmt(assign(var_ref(so.seq, loc), int_lit(INT64_MAX, long_type)), loc)}, loc);
            chain(objs, at, d);
        }
    auto run_handlers = [&](Expr* from) { return rt_call(HookId::rt_run_atexit_after, {from}, loc); };
    Stmt* after = mk_stmt(StmtKind::If, loc);
    after->expr = bin(ExprKind::Eq, int_type, run_handlers(var_ref(k, loc)), int_lit(0, int_type));
    after->body = objs;
    loop->body = after;
    Stmt* again = mk_stmt(StmtKind::DoWhile, loc);
    again->body = loop;
    again->expr = run_handlers(int_lit(0, long_type));
    sb->list().push_back(again);
    sf->body = sb;
    fn_ = w;
    Expr* call_main = mk(ExprKind::Call, int_type, loc);
    call_main->fn = user;
    for (Var* p : user->params) {
        Var* v = new_var(p->name, p->ty);
        v->loc = loc;
        w->params.push_back(v);
        w->locals.push_back(v);
        call_main->args().push_back(var_ref(v, loc));
    }
    use(user);
    use(sf);
    w->body = block_of({expr_stmt(
        rt_call(HookId::rt_statics_register, {addr_of(var_ref(static_seq_, loc)), func_address(sf, loc)}, loc), loc
    ), return_of(call_main, loc)}, loc);
    prog_.main = statics_main_ = w;
}

bool Parser::converted_to_defaulted_cmp(Expr*& l, Expr*& r, SrcLoc loc, u8 need) {
    Type* a = l->ty;
    Type* b = r->ty;
    if (!a->is_struct() || !b->is_struct() || same_type(a, b)) return false;
    bool to_l = a->sd->default_cmp >= need && probe_convertible(b, a);
    bool to_r = b->sd->default_cmp >= need && probe_convertible(a, b);
    if (to_l == to_r) return false;
    Type* ct = to_l ? a : b;
    Expr*& x = to_l ? r : l;
    Var* t = prvalue_temp(ct, loc);
    Vec<Expr*> one{x};
    Expr* c = construct(ct, var_ref(t, loc), one, loc);
    if (!c) return false;
    if (elem_needs_dtor(ct)) temps_.push_back(t);
    x = comma(c, var_ref(t, loc));
    return true;
}

bool Parser::defaulted_cmp(Type* ft, Func* f, StructDef* sd, StringView name) {
    u8 cmp = name == "operator<=>" ? 2 : name == "operator==" ? 1 : 0;
    if (sd->default_cmp < cmp) sd->default_cmp = cmp;
    sd->default_eq |= cmp == 1;
    if (cmp == 2) sd->default_cmp_cat = i8(ordering_kind(ft->base));
    if (Type* p = ft->params.size() == 2u ? ft->params[1] : nullptr; p && (p->kind != TypeKind::Ref || p->copy_in))
        sd->default_cmp_by_value |= cmp;
    if (!cmp || !f || f->ty->params.size() != 2u) return false;
    f->default_cmp_fn = cmp;
    if (f->constexpr_kind == 1) f->constexpr_kind = 0;
    return f->defaulted = true;
}

Stmt* Parser::defaulted_cmp_return(u8 cmp, Expr* l, Expr* r, Type* ret, SrcLoc loc) {
    if (l->ty->kind == TypeKind::Ref) l = deref(l, loc);
    if (r->ty->kind == TypeKind::Ref) r = deref(r, loc);
    cmp_param_operands_ = 2;
    Expr* v = cmp == 2 ? three_way(l, r, loc) : defaulted_compare(ExprKind::Eq, l, r, loc);
    cmp_param_operands_ = 0;
    if (!v) fatal(loc, "cannot synthesize the defaulted comparison");
    return return_of(cast(v, ret), loc);
}

bool Parser::defaulted_cmp_deleted(Func* f, SrcLoc loc) {
    if (!f->default_cmp_ok) {
        Expr* x = deref(cast(int_lit(0, long_type, loc), ptr(Types::qual(f->cls, Type::cv_const))), loc);
        Type* rt = nullptr;
        f->default_cmp_ok = softly([&] {
            u32 nn = not_noexcept_;
            fn_ = f;
            Expr* e = f->default_cmp_fn == 2 ? three_way(x, x, loc) : defaulted_compare(ExprKind::Eq, x, x, loc);
            f->is_noexcept |= e && no_throw(e) && nn == not_noexcept_;
            return (rt = e ? e->ty : nullptr) != nullptr;
        }) ? 1 : 2;
        if (rt && f->ty->base == auto_ret_) f->ty->base = rt;
    }
    return f->default_cmp_ok == 2;
}

bool Parser::user_function_named(u32 sym, i64 ns) {
    if (sym >= table_.size()) return false;
    auto in = [&](u32 n) { return ns < 0 || ns_effective(n) == ns_effective(u32(ns)); };
    for (const Entry& u : table_[sym]) {
        if (u.kind == EntryKind::Func)
            for (Func* f = static_cast<Func*>(u.p); f; f = f->next_overload)
                if (!f->runtime && in(f->ns)) return true;
        if (u.kind == EntryKind::Template) {
            for (Func* f = static_cast<TemplateDef*>(u.p)->plain; f; f = f->next_overload)
                if (!f->runtime && in(f->ns)) return true;
            for (TemplateDef* td = static_cast<TemplateDef*>(u.p); td; td = td->next)
                if (!td->runtime && in(td->ns)) return true;
        }
    }
    return false;
}
bool Parser::sole_defaulted_eq(Type* t, int depth) {
    static const u32 sym_eq = interner().intern("operator=="), sym_ne = interner().intern("operator!=");
    t = Types::unqual(t);
    if (depth > 4 || !t->is_struct() || !t->sd || !t->sd->bases.empty() || !t->sd->vbases.empty()) return false;
    const Vec<Func*>& ms = methods_named(t->sd, sym_eq);
    if (ms.size() != 1 || ms[0]->default_cmp_fn != 1 || ms[0]->is_virtual || ms[0]->access || ms[0]->default_cmp_ok == 2
        || !member_templates_named(t->sd, sym_eq).empty() || std::ranges::contains(befrienders_[sym_eq], t->sd)
        || !methods_named(t->sd, sym_ne).empty() || !member_templates_named(t->sd, sym_ne).empty()
        || deleted_fns_.contains(sym_ne))
        return false;
    for (const Field& f : t->sd->fields) {
        Type* ft = Types::unqual(f.ty);
        while (ft->kind == TypeKind::Array) ft = Types::unqual(ft->base);
        if (ft->is_vector() || (ft->is_struct() && !ft->is_string() && !sole_defaulted_eq(ft, depth + 1))) return false;
        if (ft->kind == TypeKind::Ref || ft->mem_of) return false;
    }
    return depth > 0 || (!user_function_named(sym_eq) && !user_function_named(sym_ne));
}

Expr* Parser::defaulted_compare(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    Type* cls = l->ty;
    if (cls->is_struct() != r->ty->is_struct() && cxx()) {
        Type* ct = cls->is_struct() ? cls : r->ty;
        Expr*& x = cls->is_struct() ? r : l;
        if (x->ty->kind == TypeKind::Func) x = addr_of(x);
        if (!ct->sd->default_cmp || x->ty->is_class() || !probe_convertible(x->ty, ct)) return nullptr;
        Var* t = prvalue_temp(ct, loc);
        Vec<Expr*> one{rvalue(x)};
        Expr* c = construct(ct, var_ref(t, loc), one, loc);
        if (!c) return nullptr;
        if (elem_needs_dtor(ct)) temps_.push_back(t);
        x = comma(c, var_ref(t, loc));
        return defaulted_compare(op, l, r, loc);
    }
    if (cls->is_struct() && r->ty->is_struct() && !(same_type(cls, r->ty) && cls->sd->default_cmp)) {
        Type* with = nullptr;
        bool ambiguous = false;
        auto find = [&](auto& self, Type* t) -> void {
            if (t->sd->default_cmp) {
                ambiguous |= with && with->sd != t->sd;
                with = t;
            } else {
                for (const BaseSpec& b : t->sd->bases)
                    if (!b.is_virtual) self(self, b.ty);
            }
        };
        find(find, cls);
        if (ambiguous) return nullptr;
        u32 off = 0;
        if (!with || (!same_type(with, r->ty) && !is_base_of(with, r->ty, &off))) {
            bool amb = false;
            if (cls->sd->default_cmp && best_conversion(r, cls, false, &amb) && !amb)
                if (Expr* rc = user_conversion(r, cls)) return defaulted_compare(op, l, rc, loc);
            if (r->ty->sd->default_cmp && best_conversion(l, r->ty, false, &amb) && !amb)
                if (Expr* lc = user_conversion(l, r->ty)) return defaulted_compare(op, lc, r, loc);
            if (!converted_to_defaulted_cmp(l, r, loc, 1)) return nullptr;
            return defaulted_compare(op, l, r, loc);
        }
        auto as_base = [&](Expr* e) { return deref(upcast(addr_of(materialize(e)), with, true), loc); };
        return defaulted_compare(op, same_type(with, cls) ? l : as_base(l), same_type(with, r->ty) ? r : as_base(r), loc);
    }
    if (!cls->is_struct() || !same_type(cls, r->ty) || !cls->sd->default_cmp) return nullptr;
    if (op != ExprKind::Eq && op != ExprKind::Ne && cls->sd->default_cmp < 2) return nullptr;
    static const u32 sym_eq = interner().intern("operator=="), sym_cmp3 = interner().intern("operator<=>");
    if ((op == ExprKind::Eq || op == ExprKind::Ne) && !cls->sd->default_eq
        && (cls->sd->no_implicit_eq || !methods_named(cls->sd, sym_eq).empty() || std::ranges::contains(befrienders_[sym_eq], cls->sd)))
        return nullptr;
    if (op != ExprKind::Eq && op != ExprKind::Ne && op != ExprKind::Lt && op != ExprKind::Gt && op != ExprKind::Le
        && op != ExprKind::Ge)
        return nullptr;
    if (op == ExprKind::Eq || op == ExprKind::Ne)
        check_default_cmp_access(cls, cls->sd->default_eq ? sym_eq : sym_cmp3, loc);
    if (op != ExprKind::Eq && op != ExprKind::Ne) {
        Expr* c = three_way(l, r, loc);
        if (ordering_kind(c->ty) == 2 && (op == ExprKind::Gt || op == ExprKind::Ge)) return partial_order_test(c, op == ExprKind::Ge);
        return bin(op, cmp_type(), cast(c, int_type), int_lit(0, int_type));
    }
    Var* pl = new_temp(ptr(cls), loc);
    Vec<Var*> copies;
    Var* pr = new_temp(ptr(cls), loc);
    Expr* pre =
        comma(assign(var_ref(pl, loc), addr_of(default_cmp_operand(l, cls->sd->default_eq ? 1 : 2, loc, copies))),
              assign(var_ref(pr, loc), addr_of(default_cmp_operand(r, cls->sd->default_eq ? 1 : 2, loc, copies))));
    struct Sub {
        u32 off;
        Type* ty;
        const Field* bf;
        const VBase* vb = nullptr;
    };
    Vec<Sub> fs;
    auto add = [&](auto& self, u32 off, Type* t) -> void {
        if (Type* flat = loop_compared_array(t)) fs.push_back({off, flat, nullptr});
        else if (t->kind == TypeKind::Array && t->count > 8 && t->base->size && t->base->kind != TypeKind::Array)
            fs.push_back({off, t, nullptr});
        else if (t->kind == TypeKind::Array && t->count > 0 && t->base->size)
            for (i64 k = 0; k < t->count; ++k) self(self, off + u32(k) * t->base->size, t->base);
        else fs.push_back({off, t, nullptr});
    };
    if (any_of(cls->sd->fields, [](const Field& f) { return f.in_union; })) return nullptr;
    for (const BaseSpec& b : cls->sd->bases) {
        if (!b.ty->sd->user_class && b.ty->sd->fields.empty() && b.ty->sd->bases.empty()
            && methods_named(b.ty->sd, sym_eq).empty() && methods_named(b.ty->sd, sym_cmp3).empty())
            continue;
        const VBase* vb = nullptr;
        for (const VBase& v : cls->sd->vbases)
            if (b.is_virtual && v.ty->sd == b.ty->sd) vb = &v;
        fs.push_back({b.offset, b.ty, nullptr, vb});
    }
    for (const Field& f : cls->sd->fields)
        if (f.name && f.bit_width) fs.push_back({f.offset, f.ty, &f});
        else if (f.name) add(add, f.offset, f.ty);
    auto side = [&](Var* p, const Sub& f) {
        Expr* o = deref(var_ref(p, loc), loc);
        return f.vb ? vbase_lvalue(o, *f.vb) : f.bf ? member(o, *f.bf) : member(o, f.off, f.ty);
    };
    auto array_step = [&](const Sub& f, Expr* rest) {
        Func* h = compare_array_helper(f.ty->base);
        Expr* a = un(ExprKind::Cast, ptr(f.ty->base), addr_of(side(pl, f)));
        Expr* b = un(ExprKind::Cast, ptr(f.ty->base), addr_of(side(pr, f)));
        Expr* v = call(h, {a, b, int_lit(f.ty->count, long_type)}, loc);
        return bin(ExprKind::LogAnd, cmp_type(), bin(ExprKind::Eq, cmp_type(), v, int_lit(0, int_type)), condition(rest));
    };
    Expr* res = int_lit(1, bool_type, loc);
    for (usize i = fs.size(); i-- > 0;)
        res = !fs[i].bf && fs[i].ty->kind == TypeKind::Array
            ? array_step(fs[i], res)
            : bin(ExprKind::LogAnd, cmp_type(), condition(binary(ExprKind::Eq, side(pl, fs[i]), side(pr, fs[i]), loc)),
                  condition(res));
    if (op == ExprKind::Ne) res = bin(ExprKind::Eq, cmp_type(), condition(res), int_lit(0, int_type));
    return comma(pre, default_cmp_end(res, copies, loc));
}
bool Parser::is_variant(Type* t) {
    return t && lib_tmpl(t, "variant");
}

Type* Parser::variant_base(Type* t) {
    if (!t || t->kind != TypeKind::Struct || is_variant(t)) return nullptr;
    Type* found = nullptr;
    for (const BaseSpec& b : t->sd->bases) {
        if (!b.is_public) continue;
        Type* v = is_variant(b.ty) ? b.ty : variant_base(b.ty);
        if (v && found && found->sd != v->sd) return nullptr;
        if (v) found = v;
    }
    return found;
}

Expr* Parser::variant_field(Expr* v, int k) {
    u32 off;
    const Field* f = find_field(v->ty, interner().intern(k < 0 ? "__i" : "__" + std::to_string(k)), &off);
    if (!f) fatal(v->loc, "variant index %d is out of range for '%s'", k, Types::display(v->ty).c_str());
    return member(v, off, f->ty);
}

int Parser::variant_index_of(Type* vt, Type* t, SrcLoc loc) {
    int found = -1;
    for (int k = 0; k + 1 < int(vt->sd->fields.size()); ++k) {
        u32 off;
        const Field* f = find_field(vt, interner().intern("__" + std::to_string(k)), &off);
        if (!f || !same_type_cv(f->ty, t)) continue;
        if (found >= 0 && soft_depth == 0) fatal(loc, "type occurs more than once in the variant");
        if (found < 0) found = k;
    }
    if (found >= 0 || soft_depth) return max(found, 0);
    fatal(loc, "type is not an alternative of the variant");
}

Expr* Parser::variant_visit(Expr* f, Expr* v, SrcLoc loc) {
    bool as_xvalues = is_rvalue(v) || v->xvalue;
    Var* p = new_temp(obj_const(v) ? pointee_const_ptr(v->ty) : ptr(v->ty), loc);
    Expr* pre = assign(var_ref(p, loc), addr_of(materialize(v)));
    Expr* fobj = f;
    if (f->ty->is_struct()) {
        bool fc = obj_const(f), fxv = is_rvalue(f) || f->xvalue;
        Var* fp = new_temp(fc ? pointee_const_ptr(f->ty) : ptr(f->ty), loc);
        pre = comma(pre, assign(var_ref(fp, loc), addr_of(materialize(f))));
        fobj = nullptr;
        f = deref(var_ref(fp, loc), loc);
        if (fxv) f = as_xvalue(f);
    }
    Vec<Pair<int, Expr*>> calls;
    Vec<usize> marks;
    for (int k = 0; k + 1 < int(v->ty->sd->fields.size()); ++k) {
        Expr* alt = variant_field(deref(var_ref(p, loc), loc), k);
        if (as_xvalues) alt = as_xvalue(alt);
        marks.push_back(temps_.size());
        Expr* c;
        if (!fobj) {
            Vec<Expr*> a{alt};
            c = method_call(f, S_operator_call, a, loc);
        } else {
            Vec<Expr*> a{alt};
            Entry fake{EntryKind::Func, 1, fobj->fn, 0};
            if (fobj->kind != ExprKind::FuncRef) fatal(loc, "this visitor is not supported by FTLC yet");
            usize n = 0;
            for (Func* o = fobj->fn; o; o = o->next_overload) n += !o->hidden_in;
            if (n > 1 && !in_runtime())
                fatal(loc, "no matching function for call to 'visit': the visitor names an overload set");
            c = call_overload_set(&fake, a, nullptr, loc);
        }
        calls.push_back({k, c});
    }
    marks.push_back(temps_.size());
    Type* rt = calls[0].second->ty;
    for (const auto& [k, c] : calls)
        if (!same_type(c->ty, rt)) fatal(loc, "'visit' requires the visitor to return the same type for every alternative");
    bool is_void = rt->kind == TypeKind::Void;
    const Type* ref0 = nullptr;
    auto ref_call = [&](Expr* c) {
        c = comma_last(c);
        if (!(c->kind == ExprKind::Deref && c->a->kind == ExprKind::Call && c->a->fn
              && c->a->fn->ty->base->kind == TypeKind::Ref && same_type(c->ty, rt)))
            return false;
        const Type* r = c->a->fn->ty->base;
        if (!ref0) ref0 = r;
        return r->rref == ref0->rref && r->pcv == ref0->pcv;
    };
    Var* ref_res = nullptr;
    bool ref_xv = false;
    if (!is_void && std::ranges::all_of(calls, [&](const auto& kc) { return ref_call(kc.second); })) {
        ref_xv = ref0->rref;
        ref_res = new_temp((ref0->pcv & Type::cv_const) ? pointee_const_ptr(rt) : ptr(rt), loc);
        for (auto& [k, c] : calls) c = assign(var_ref(ref_res, loc), addr_of(c));
        rt = void_type;
        is_void = true;
    }
    Var* res = nullptr;
    if (!is_void && !rt->is_scalar()) {
        res = prvalue_temp(rt, loc);
        temp_dtor(res);
    }
    Var* at = new_temp(int_type, loc);
    pre = comma(pre, assign(var_ref(at, loc), cast(variant_field(deref(var_ref(p, loc), loc), -1), int_type)));
    Expr* chain = nullptr;
    for (usize i = calls.size(); i-- > 0;) {
        Expr* c = calls[i].second;
        if (is_void) c = cast(c, void_type);
        else if (res) {
            Expr* last = comma_last(c);
            if (Expr* e = rt->is_class() ? elide_into(var_ref(res, loc), c) : nullptr) c = e;
            else if (rt->is_class() && !last->is_lvalue()) c = bin(ExprKind::Assign, rt, var_ref(res, loc), c);
            else if (rt->is_class()) c = copy_into(var_ref(res, loc), c, loc, true);
            else c = assign(var_ref(res, loc), c);
            c = cast(c, void_type);
        } else c = cast(c, rt);
        if (!chain) {
            chain = c;
            continue;
        }
        Expr* is_arm = bin(ExprKind::Eq, cmp_type(), var_ref(at, loc), int_lit(calls[i].first, int_type));
        chain = cond_of({res ? void_type : rt, arm_flags(is_arm, marks[i], marks[i + 1], marks[i + 1], marks.back()), c, chain}, loc);
    }
    bool may_valueless = false;
    if (has_exc_)
        for (int k = 0; k + 1 < int(v->ty->sd->fields.size()) && !may_valueless; ++k) {
            Type* t = variant_field(v, k)->ty;
            may_valueless = t->size > 256 || !trivial_copy(t)
                || (t->is_struct() && !trait_value("is_nothrow_move_constructible", {t}));
        }
    if (may_valueless)
        pre = comma(pre, when(bin(ExprKind::Lt, cmp_type(), var_ref(at, loc), int_lit(0, int_type)),
                              lib_call(HookId::lib_bad_visit, {}, loc), loc));
    chain = comma(pre, chain);
    if (ref_res) {
        Expr* r = deref(comma(chain, var_ref(ref_res, loc)), loc);
        return ref_xv ? as_xvalue(r) : r;
    }
    return res ? comma(chain, var_ref(res, loc)) : chain;
}
Expr* Parser::field_init_on(const Field& f, Type* cls, Expr* obj, Expr*& seq, SrcLoc loc) {
    Var* tv = new_temp(ptr(cls), loc);
    seq = comma(seq, assign(var_ref(tv, loc), addr_of(obj)));
    Override in_this(this_var_, tv);
    Override in_cls(cur_class_, cls);
    return field_init(f, cls);
}

Expr* Parser::field_init(const Field& f, Type* cls) {
    if (f.init || !f.init_pos) return f.init;
    SavedState st = save();
    pos_ = f.init_pos;
    no_gt_ = false;
    bool scoped = cls && cls->is_struct() && !(fn_ && fn_->cls && fn_->cls->sd == cls->sd);
    Type* sv_init = init_class_;
    if (scoped) {
        floor_ = depth() + 1;
        push_scope();
        cur_ns_ = cls->sd->ns;
        enter_class_scope(cls);
        init_class_ = cls;
    }
    SavedSite sv = enter_site(Site::Member, st.pos_, {});
    u32 sv_depth = field_init_depth_;
    FieldInitAt sv_at = exchange(field_init_at_, {&f, f.init_pos, initializer_end(f.init_pos)});
    push_scope();
    field_init_depth_ = depth();
    Expr* e = initializer();
    if (!is(Tok::Comma)) expect(Tok::Semi);
    pop_scope();
    field_init_depth_ = sv_depth, field_init_at_ = sv_at;
    leave_site(sv);
    init_class_ = sv_init;
    if (scoped) pop_scope();
    restore(st);
    if (e->kind == ExprKind::InitList && e->args().empty() && f.ty->is_owning())
        return nullptr;
    if (e->kind != ExprKind::InitList && f.ty->is_scalar()) e = cast(e->kind == ExprKind::FuncRef ? e : rvalue(e), f.ty);
    else if (e->kind == ExprKind::InitList && e->args().size() == 1 && f.ty->is_scalar() && e->args()[0]->ty->is_class()
             && toks_[f.init_pos - 1].kind != Tok::Assign && !in_runtime())
        e->args()[0] = explicit_cast(e->args()[0], f.ty);
    return e;
}

Pair<Var*, Var*>* Parser::field_static() {
    if (!field_init_at_.f || pos_ < field_init_at_.lo || pos_ >= field_init_at_.hi || !fn_ || fn_->tmpl_inst || !fn_->cls
        || !fn_->cls->is_struct() || !fn_->cls->sd->is_closure)
        return nullptr;
    return &field_statics_[{field_init_at_.f, pos_}];
}
}

bool trivially_copyable(Type* t) { return trivial_copy(t); }
}
