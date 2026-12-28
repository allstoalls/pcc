// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

Program Parser::run() {
    if (has_exc_) init_exceptions();
    install_diag_context();
    while (peek().kind != Tok::Eof) {
        if (tu_main_lines_) {
            if (peek().kind == Tok::Ident && peek().sym == sym_tu_end_) {
                next();
                end_translation_unit();
                if (unit_langs_) set_lang(lang_at(pos_));
                continue;
            }
            if (unit_langs_) mixed_step();
        }
        if (pos_ < user_start_ && lib_attr_ahead() && lib_fn_attributes()) continue;
        if (pos_ >= lazy_decl_end_ && !layouts_adopted_) adopt_layouts();
        if (pos_ < lazy_decl_end_ && defer_runtime_decl()) continue;
        if (pos_ >= lazy_decl_end_ && pos_ < user_start_ && !in_c_lib()
            && (defer_prelude_alias() || defer_prelude_function()))
            continue;
        lib_prefix_ = pos_ < user_start_;
        if (recoverable()) guarded_top_level();
        else top_level();
    }
    lib_prefix_ = false;
    if (debug_env().demand_all && lx_.lib_load) [[unlikely]] {
        Vec<u32> keys;
        library_demand_keys(lx_.lib_load, keys);
        for (u32 k : keys) need_decl(k);
    }
    if (view_on_) [[unlikely]] {
        run_collectors();
        collect_inits();
    }
    finish_noproto_calls(true);
    auto link_to = [&](Func* af, Func* tf, bool symbol = false) {
        if (af != tf && !af->body && !af->link && tf->body && !af->runtime
            && ((symbol && unit_langs_ && (af->c_linkage == 1) != (tf->c_linkage == 1)) || !alias_thunk(af, tf)))
            af->link = tf;
    };
    unit_weak_end();
    facts_of_defining_unit();
    for (auto [af, tf] : alias_to_) {
        link_to(af, tf);
        if (af->c_runtime && !af->user_def && !af->ty->variadic && tf->body && !tf->runtime && alias_thunk(af, tf, true))
            af->user_def = true, user_malloc_ |= interner().name(af->name) == "malloc";
    }
    for (auto& [wf, wg] : prog_.weak_addrs)
        if (Func* t = wf->link) {
            while (t->link) t = t->link;
            i64 id = func_id(t, visible_func_type(t));
            std::memcpy(wg->data.data(), &id, 8);
            for (auto& [g, off, f] : prog_.weak_inits)
                if (f == wf) std::memcpy(g->data.data() + off, &id, target_ptr_size);
        }
    for (Func* f : prog_.funcs)
        if (!f->body && !f->runtime && !f->link && f->referenced && !f->cls
            && (unit_langs_ ? f->c_linkage == 1 : !cxx()))
            if (Func* r = runtime_func(interner().name(f->name)); r && r != f && r->c_runtime
                && none_of(prog_.funcs,
                                        [&](const Func* d) { return d->name == f->name && d->body && !d->runtime; }))
                alias_thunk(f, r);
    for (auto [f, first] : asm_same_func_) link_to(first, f, true);
    for (auto [f, first] : asm_same_func_) {
        while (first->link) first = first->link;
        link_to(f, first, true);
    }
    if (unit_langs_) set_lang(lib_cxx_);
    if (unit_langs_ || !c_view_first_.empty())
        for (Func* f : prog_.funcs)
            if (f->link && f->body) {
                Func* r = f;
                while (r->link) r = r->link;
                if (!r->body) f->link = nullptr, r->link = f;
            }
    if (user_malloc_ && runtime_func("__ftl_um_all"))
        for (auto [from, to] : {Pair<const char*, const char*>{"alloc", "alloc"}, {"node_take", "alloc"},
                 {"node_alloc", "alloc"}, {"node_free", "node_free"}, {"", "calloc"}, {"alloc_exc", "alloc_exc"},
                 {"alloc_aligned", "alloc_aligned"}, {"aligned", "aligned"}, {"vec_set_capacity", "vec_set_capacity"},
                 {"vec_set_capacity_slow", "vec_set_capacity"}, {"str_usable_for", "str_usable_for"}})
            if (String um = String("__ftl_um_all").substr(0, 9);
                Func* r = runtime_func(*from ? um.substr(0, 6) + from : String(to)))
                if (!r->link && !r->user_def) r->link = rt(um + to);
    if (!asm_files_.empty()) define_asm_functions();
    if (!vtmpl_pending_.empty()) define_pending_var_templates();
    for (Var* g : explicit_vtmpls_)
        if (auto it = find(prog_.globals, g); it != prog_.globals.end())
            prog_.globals.erase(it), prog_.globals.push_back(g);
    if (diag_errors()) diag_finish();
    prog_.roots.push_back(rt(HookId::rt_exit));
    if (!target_start_hook.empty() && runtime_func(target_start_hook))
        prog_.roots.push_back(rt(target_start_hook));
    if (profiling)
        for (const char* f : {"__ftl_prof_write", "__ftl_prof_thread", "__ftl_prof_thread_exit"})
            prog_.roots.push_back(rt(f));
    if (stack_protector)
        for (const char* f : {"__ftl_ssp_init", "__stack_chk_fail"}) prog_.roots.push_back(rt(f));
    drain_lazy();
    f64 fv;
    for (auto [init, g, loc, name, instance] : constexpr_dyn_)
        if (i64 v; (!instance || g->referenced)
            && !(init->ty->is_float() ? const_eval_float(init, &fv) : const_eval(init, &v)))
            constexpr_failed(name, loc);
    define_decl_only_instances();
    if (!contracts_.empty()) check_undefined_contracts();
    if (!res_classes_.empty()) report_resource_classes();
    if (auto s = runtime_.find("sinf"), c = runtime_.find("cosf");
        s != runtime_.end() && c != runtime_.end() && s->second->referenced && c->second->referenced) {
        prog_.roots.push_back(rt(HookId::rt_sincosf2));
        drain_lazy();
    }
    if (auto s = runtime_.find("sin"), c = runtime_.find("cos");
        s != runtime_.end() && c != runtime_.end() && s->second->referenced && c->second->referenced) {
        prog_.roots.push_back(rt(HookId::rt_sincos2));
        drain_lazy();
    }
    if (cxx() || unit_langs_) check_template_names();
    if (diag_errors()) diag_finish();
    lint_end();
    if (!pad_classes_.empty()) check_padding();
    if (!nx_classes_.empty()) check_noexcept_moves();
    if (exc_active_) {
        if (const Entry* e = hook_entry(HookId::rt_uncaught); e && e->kind == EntryKind::Func) {
            prog_.uncaught = static_cast<Func*>(e->p);
            use(prog_.uncaught);
            drain_lazy();
        }
        finish_exceptions();
    }
    exc_current_body();
    if (sanitize.checks) {
        prog_.ubsan = rt(HookId::rt_ubsan);
        drain_lazy();
    }
    for (Func* f : prog_.funcs)
        if (!f->runtime && f->body && interner().name(f->name) == "main") prog_.main = f;
    if (Func* m = prog_.main; m && (unit_langs_ ? m->c_linkage != 1 : cxx()) && !m->cls && !m->ns
        && m->ty->base->kind != TypeKind::Int)
        fatal(m->loc, "'main' must return 'int'");
    for (const LazyStatic& ls : lazy_statics_)
        if (!ls.var->referenced) ls.fn->body->list()[ls.index] = mk_stmt(StmtKind::Empty, ls.var->loc);
    for (auto [g, c] : constinit_later_)
        if (g->referenced) constinit_dynamic(g, c, g->loc);
    wrap_main_for_statics();
    if (Func* f = runtime_func(HookId::rt_tls_init); f && !f->body)
        f->body = mk_stmt(StmtKind::Block, {});
    if (tls_lazy_ && tls_lazy_->body->list().size() == 1
        && none_of(prog_.globals, [](const Var* g) { return g && g->tls_undef; })) {
        tls_lazy_->body->list()[0] = mk_stmt(StmtKind::Empty, tls_lazy_->loc);
        tls_flag_->tls = tls_flag_->lazy_guard = false;
        tls_flag_->data.assign(int_type->size, 0);
        tls_flag_->data[0] = 1;
        tls_flag_->has_init = tls_flag_->is_const = tls_flag_->const_init = tls_flag_->ro_image = true;
        tls_flag_->const_value = 1;
    }
    if (Func* f = runtime_func(HookId::rt_tls_fini); f && !f->body) {
        Override in_fini(fn_, f);
        SrcLoc loc = tls_objs_.empty() ? SrcLoc{} : tls_objs_[0].obj->loc;
        Var* n = new_temp(long_type, loc);
        Var* best = new_temp(long_type, loc);
        Var* which = new_temp(long_type, loc);
        auto lit = [&](usize v) { return int_lit(i64(v), long_type, loc); };
        Stmt* body = block_of({expr_stmt(comma(assign(var_ref(best, loc), lit(0)), assign(var_ref(which, loc), lit(0))), loc)}, loc);
        for (usize k = 0; k < tls_objs_.size(); ++k) {
            Stmt* s = mk_stmt(StmtKind::If, loc);
            s->expr = bin(ExprKind::Gt, int_type, var_ref(tls_objs_[k].seq, loc), var_ref(best, loc));
            s->body = expr_stmt(comma(assign(var_ref(best, loc), var_ref(tls_objs_[k].seq, loc)), assign(var_ref(which, loc), lit(k + 1))), loc);
            body->list().push_back(s);
        }
        for (usize k = 0; k < tls_objs_.size(); ++k) {
            Stmt* s = mk_stmt(StmtKind::If, loc);
            s->expr = bin(ExprKind::Eq, int_type, var_ref(which, loc), lit(k + 1));
            s->body = block_of({expr_stmt(assign(var_ref(tls_objs_[k].seq, loc), lit(0)), loc),
                                destroy_var(tls_objs_[k].obj)}, loc);
            body->list().push_back(s);
        }
        Stmt* l = mk_stmt(StmtKind::For, loc);
        l->init = expr_stmt(assign(var_ref(n, loc), lit(tls_objs_.size())), loc);
        l->expr = binary(ExprKind::Gt, var_ref(n, loc), lit(0), loc);
        l->step = incdec(var_ref(n, loc), false, false, loc);
        l->body = body;
        f->body = block_of({l}, loc);
    }
    for (const char* n : {"program_invocation_name", "program_invocation_short_name"})
        if (const Entry* e = lookup(interner().intern(n)); e && e->kind == EntryKind::Var
            && static_cast<Var*>(e->p)->referenced && prog_.main) {
            if (Func* f = runtime_func("__ftl_progname_init")) {
                Override in_init(fn_, global_init_func());
                global_init_->body->list().push_back(expr_stmt(call(f, {}, prog_.main->loc), prog_.main->loc));
            }
            break;
        }
    Vec<Stmt*> dtor_regs;
    for (auto [f, dtor, prio] : init_fns_) {
        while (f->link) f = f->link;
        if (!f->body && !f->lazy) continue;
        Override in_init(fn_, global_init_func());
        usize at = global_init_->body->list().size();
        if (!dtor) {
            static const char* const main_args[] = {"__ftl_main_argc", "__ftl_main_argv", "__ftl_main_envp"};
            Vec<Expr*> args;
            for (usize k = 0; k < f->ty->params.size(); ++k) {
                Func* r = k < 3 ? runtime_func(main_args[k]) : nullptr;
                args.push_back(cast(r ? call(r, {}, f->loc) : int_lit(0, long_type, f->loc), f->ty->params[k], true));
            }
            global_init_->body->list().push_back(expr_stmt(call(f, std::move(args), f->loc), f->loc));
        }
        else if (Func* ax = runtime_func("atexit"))
            global_init_->body->list().push_back(expr_stmt(call(ax, {func_address(f, f->loc)}, f->loc), f->loc)),
                dtor_regs.push_back(global_init_->body->list().back());
        if (prio <= 65535 && global_init_->body->list().size() > at) init_prio_code_.push_back({prio, at, at + 1});
    }
    if (!init_prio_code_.empty()) {
        std::ranges::stable_sort(init_prio_code_, {}, &PrioCode::prio);
        Vec<Stmt*>& list = global_init_->body->list();
        Vec<Stmt*> order;
        Vec<bool> moved(list.size());
        for (const PrioCode& pc : init_prio_code_)
            for (usize k = pc.begin; k < pc.end; ++k) order.push_back(list[k]), moved[k] = true;
        for (usize k = 0; k < list.size(); ++k)
            if (!moved[k]) order.push_back(list[k]);
        list = std::move(order);
    }
    drain_lazy();
    finish_gates();
    if (!fp_cast_sites_.empty()) [[unlikely]]
        warn_fp_casts();
    if (global_init_ && !global_init_->body->list().empty() && prog_.main) {
        Stmt* b = mk_stmt(StmtKind::Block, prog_.main->loc);
        Stmt* init = expr_stmt(call(global_init_, {}, prog_.main->loc), prog_.main->loc);
        if (prog_.main == statics_main_) {
            Vec<Stmt*>& l = prog_.main->body->list();
            for (Stmt* x : global_init_->body->list())
                if (contains(dtor_regs, x)) b->list().push_back(x);
            erase_if(global_init_->body->list(), [&](Stmt* x) { return contains(dtor_regs, x); });
            for (Stmt* x : {l[0], init, l[1]}) b->list().push_back(x);
        } else b->list() = {init, prog_.main->body};
        prog_.main->body = b;
    }
    for (Func* f : prog_.funcs)
        if (!f->runtime && f->body && interner().name(f->name) == "main") prog_.main = f;
    if (!prog_.main && !tu_main_lines_ && !parse_setup.main_optional) fatal("no definition of 'main'");
    if constexpr (target_has_host_names)
        if (!prog_.main && global_init_ && !global_init_->body->list().empty()) prog_.roots.push_back(global_init_);
    std::erase(prog_.globals, nullptr);
    prog_.vec_layout = hook(HookId::vec_layout);
    prog_.str_layout = hook(HookId::str_layout);
    prog_.vec_grow[0] = hook(HookId::rt_vec_reserve);
    prog_.vec_grow[1] = hook(HookId::rt_vec_grow);
    if (view_on_) prog_.view = build_view();
    prog_.fn_ids = first_func_id + i64(func_by_id_.size()) - 1;
    return std::move(prog_);
}

bool Parser::asm_impossible_now(Expr* e) const {
    if (cxx() || !fn_ || bcp_fn_ == fn_) return false;
    while (e->kind == ExprKind::Cast) e = e->a;
    return e->kind == ExprKind::Var && contains(fn_->params, e->var)
        && !c_static_fns_.contains(fn_) && !fn_->declared_inline && !fn_->always_inline;
}

static u16 target_attrs(StringView s, u64& isa) {
    if (!target_attr_isa) return 0;
    u64 t = target_attr_isa(s);
    u16 a = 0;
    if (t & Avx512) a |= FnAttr::Avx512;
    if (!(t & Popcnt)) a |= FnAttr::NoPopcnt;
    if (t & ~target_isa_bits) a |= FnAttr::RaisesIsa, isa |= t;
    else if (target_isa_bits & ~t) isa |= isa_lowered | t;
    return a;
}

static bool rewrite_vector_typedef(
    Vec<Token>& t, usize from, usize& w, usize i, Token at, const Vec<Token>& b, bool cxx
) {
    usize td = w;
    while (td > from && t[td - 1].kind != Tok::KwTypedef && t[td - 1].kind != Tok::Semi
           && t[td - 1].kind != Tok::LBrace && t[td - 1].kind != Tok::RBrace)
        --td;
    if (td == from || t[td - 1].kind != Tok::KwTypedef) return false;
    bool name_follows = i + 1 < t.size() && t[i].kind == Tok::Ident && t[i + 1].kind == Tok::Semi;
    usize end = name_follows ? w : w - 1;
    if (end <= td || (!name_follows && t[w - 1].kind != Tok::Ident)) return false;
    Vec<Token> elem(t.begin() + td, t.begin() + end), out;
    Token name = t[w - 1];
    auto tok = [&](Tok k) {
        Token x = at;
        x.kind = k;
        x.line_start = false;
        out.push_back(x);
    };
    Token v = at;
    v.kind = Tok::Ident;
    v.sym = interner().intern(cxx ? "__ftl_gvec" : "__ftl_vector_size");
    out.push_back(v);
    if (cxx) {
        tok(Tok::Lt);
        out.insert(out.end(), elem.begin(), elem.end());
        tok(Tok::Comma);
    }
    tok(Tok::LParen);
    out.insert(out.end(), b.begin(), b.end());
    tok(Tok::RParen);
    if (cxx) tok(Tok::Gt);
    else out.insert(out.end(), elem.begin(), elem.end());
    if (!name_follows) out.push_back(name);
    w = td;
    for (const Token& x : out) t[w++] = x;
    return true;
}

static thread_local Vec<LexResult::AttrRec>* strip_recs = nullptr;
static void insert_tokens(Vec<Token>& t, usize k, usize& w, const Vec<Token>& ins) {
    usize n = ins.size();
    if (strip_recs)
        for (usize r = strip_recs->size(); r-- > 0 && (*strip_recs)[r].at >= k;) (*strip_recs)[r].at += u32(n);
    for (usize j = w; j-- > k;) t[j + n] = t[j];
    for (usize j = 0; j < n; ++j) t[k + j] = ins[j];
    w += n;
}

static Vec<Token> marker_call(Token at, u32 mark, const Vec<Token>& args, bool align = false) {
    Vec<Token> ins;
    at.line_start = false;
    at.kind = Tok::Ident;
    at.sym = mark;
    ins.push_back(at);
    at.kind = Tok::LParen;
    ins.push_back(at);
    if (align && args.empty()) {
        Token n = at;
        n.kind = Tok::IntLit;
        n.ival = 16;
        n.suffix = 0;
        ins.push_back(n);
    }
    ins.insert(ins.end(), args.begin(), args.end());
    at.kind = Tok::RParen;
    ins.push_back(at);
    return ins;
}

static void place_vector_size(Vec<Token>& t, usize from, usize& w, usize i, Token at, const Vec<Token>& b, u32 mark) {
    Vec<Token> ins = marker_call(at, mark, b);
    static const u32 sym_attr = interner().intern("__attribute__");
    while (i + 1 < t.size() && t[i].kind == Tok::Ident && t[i].sym == sym_attr && t[i + 1].kind == Tok::LParen) {
        usize c = i + 1;
        for (int d = 0; c < t.size() && (d += (t[c].kind == Tok::LParen) - (t[c].kind == Tok::RParen)) > 0;) ++c;
        i = c + 1;
    }
    bool after_declarator = w > from && (t[w - 1].kind == Tok::Ident || t[w - 1].kind == Tok::RBrack)
        && i < t.size()
        && (t[i].kind == Tok::Semi || t[i].kind == Tok::Assign || t[i].kind == Tok::Comma || t[i].kind == Tok::RParen);
    usize k = w;
    if (after_declarator) {
        for (int d = 0; k > from; --k) {
            Tok kd = t[k - 1].kind;
            if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
            else if (kd == Tok::LParen || kd == Tok::LBrack) {
                if (--d < 0) break;
            } else if (d == 0
                       && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Colon
                           || kd == Tok::Comma)) {
                break;
            }
        }
    }
    insert_tokens(t, k, w, ins);
}

static usize alias_value_start(const Vec<Token>& t, usize from, usize w) {
    for (usize k = w; k > from + 2; --k) {
        Tok kd = t[k - 1].kind;
        if (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace) return 0;
        if (kd == Tok::Assign && t[k - 2].kind == Tok::Ident && t[k - 3].kind == Tok::KwUsing) return k;
    }
    return 0;
}

static bool is_noreturn_attr(StringView n) { return n == "noreturn" || n == "__noreturn__" || n == "_Noreturn"; }
static u64 nonnull_bits(const Vec<Token>& t, usize i, StringView n) {
    n = attr_plain_name(n);
    if (n == "returns_nonnull") return u64{1} << 63;
    if (n != "nonnull") return 0;
    if (i + 1 >= t.size() || t[i + 1].kind != Tok::LParen) return ~(u64{1} << 63);
    u64 bits = 0;
    for (usize j = i + 2; j < t.size() && t[j].kind != Tok::RParen && t[j].kind != Tok::Eof; ++j)
        if (t[j].kind == Tok::IntLit && t[j].ival >= 1 && t[j].ival <= 63) bits |= u64{1} << (t[j].ival - 1);
    return bits;
}
static constexpr StringView host_name_attrs[] = {"import_module", "import_name", "export_name"};
static void host_name_attr(const LexResult& lx, usize i, StringView a, u32* host) {
    const Vec<Token>& t = lx.tokens;
    if (i + 2 < t.size() && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::StrLit)
        for (int k = 0; k < 3; ++k)
            if (a == host_name_attrs[k]) host[k] = interner().intern(lx.strings[t[i + 2].str]) + 1;
}
static u16 fn_attr_bit(StringView n) {
    n = attr_plain_name(n);
    if (n == "noinline") return FnAttr::NoInline;
    if (n == "weak") return FnAttr::Weak;
    if (n == "cold") return FnAttr::Cold;
    if (n == "hot") return FnAttr::Hot;
    if (n == "pure") return FnAttr::Pure;
    if (n == "const") return FnAttr::Const;
    if (n == "nodiscard" || n == "warn_unused_result") return FnAttr::NoDiscard;
    if (n == "gnu_inline") return FnAttr::GnuInline;
    if (n == "naked") return FnAttr::Naked;
    return 0;
}

bool Parser::lib_fn_attributes() {
    const Token& t = peek();
    bool gnu = t.kind == Tok::Ident && t.sym == S___attribute__;
    if (!gnu && !(t.kind == Tok::LBrack && peek(1).kind == Tok::LBrack)) return false;
    u16 bits = 0;
    usize k = pos_ + (gnu ? 1 : 0);
    for (int d = 0;;) {
        const Token& x = toks_[k++];
        if (x.kind == Tok::LParen || x.kind == Tok::LBrack) {
            ++d;
        } else if (x.kind == Tok::RParen || x.kind == Tok::RBrack) {
            if (--d == 0) break;
        } else if (x.kind == Tok::Eof) {
            fatal(t.loc(), "unterminated attribute");
        } else if (x.kind == Tok::KwConst) {
            bits |= FnAttr::Const;
        } else if (x.kind == Tok::Ident) {
            if (x.sym == S_hooks && toks_[k].kind == Tok::LParen) {
                for (++k;; k += 4) {
                    const Token &h = toks_[k], &e = toks_[k + 2];
                    usize i = h.kind == Tok::Ident ? hook_index(interner().name(h.sym), hook_next_) : hook_count;
                    hook_next_ = i + 1;
                    Tok end = toks_[k + 3].kind;
                    if (i == hook_count || toks_[k + 1].kind != Tok::Assign || e.kind != Tok::Ident
                        || (end != Tok::Comma && end != Tok::RParen))
                        fatal(h.loc(), "malformed library hook declaration");
                    hook_sym_[i] = e.sym;
                    if (end == Tok::RParen) break;
                }
                k += 4;
                continue;
            }
            StringView n = interner().name(x.sym);
            bool ai = n == "always_inline" || n == "__always_inline__";
            bits |= ai ? u16(FnAttr::AlwaysInline) : fn_attr_bit(n);
        }
    }
    if (toks_[k].kind == Tok::Semi) {
        pos_ = k + 1;
        return true;
    }
    pos_ = k;
    for (usize j = k; toks_[j].kind != Tok::Eof && toks_[j].kind != Tok::Semi && toks_[j].kind != Tok::LBrace; ++j)
        if (toks_[j].kind == Tok::LParen) {
            if (j > k && toks_[j - 1].kind == Tok::Ident) prog_.rt_fn_attrs[toks_[j - 1].sym] |= bits;
            break;
        }
    return true;
}

Type* Parser::layout_type(HookId layout) {
    auto it = hook(layout) ? tags_.find(hook(layout)) : tags_.end();
    if (it == tags_.end()) fatal(peek().loc(), "internal: the library declares no layout hook %d", int(layout));
    return it->second;
}
void Parser::adopt_layouts() {
    layouts_adopted_ = true;
    if (hook(HookId::str_layout) && hook(HookId::vec_layout))
        Types::adopt_container_layouts(layout_type(HookId::str_layout), layout_type(HookId::vec_layout));
}
u32 Parser::find_member_off(Type* cls, HookId field) {
    u32 off = 0;
    if (!hook(field) || !find_field(cls, hook(field), &off))
        fatal(peek().loc(), "internal: the library declares no member hook %d", int(field));
    return off;
}

static void insert_at_decl_start(
    Vec<Token>& t, usize from, usize& w, const Vec<Token>& ins, bool prefix, usize before = 0, bool param = false
) {
    usize k = before ? before : w;
    if (!prefix) {
        static const u32 tu_end = interner().intern("__ftl_tu_end");
        usize comma = 0;
        for (int d = 0; k > from; --k) {
            Tok kd = t[k - 1].kind;
            if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
            else if (kd == Tok::LParen || kd == Tok::LBrack) {
                if (--d < 0) {
                    if (comma) k = comma;
                    break;
                }
            } else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Colon
                                  || (kd == Tok::Ident && t[k - 1].sym == tu_end))) {
                break;
            } else if (param && d == 0 && kd == Tok::Comma && !comma) {
                comma = k;
            }
        }
        if (k + 2 <= w && t[k].kind == Tok::KwExtern && t[k + 1].kind == Tok::StrLit) k += 2;
        static const u32 mark_align = interner().intern("__ftl_alignas"), mark_packed = interner().intern("__ftl_packed");
        while (k > from && k < w && t[k - 1].kind == Tok::RBrace && t[k].kind == Tok::Ident && t[k].sym == mark_packed)
            ++k;
        for (bool body = k > from && t[k - 1].kind == Tok::LBrace; body && k < w && t[k].kind == Tok::Ident;) {
            if (t[k].sym == mark_packed) {
                ++k;
                continue;
            }
            usize j = k + 1;
            if (t[k].sym != mark_align || j >= w || t[j].kind != Tok::LParen) break;
            for (int d = 0; j < w; ++j) {
                d += t[j].kind == Tok::LParen ? 1 : t[j].kind == Tok::RParen ? -1 : 0;
                if (d == 0) break;
            }
            if (j >= w) break;
            k = j + 1;
        }
    }
    insert_tokens(t, k, w, ins);
}

static bool follows_body(const Vec<Token>& t, usize from, usize w) {
    static const u32 sym_union = interner().intern("union");
    for (int d = 0; w > from; --w) {
        Tok kd = t[w - 1].kind;
        if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
        else if ((kd == Tok::LParen || kd == Tok::LBrack) && --d < 0) return false;
        else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::Colon || kd == Tok::Comma))
            return false;
        else if (d == 0 && kd == Tok::RBrace) break;
    }
    if (w <= from) return false;
    usize k = w - 1;
    for (int d = 0; k > from; --k) {
        if (t[k].kind == Tok::RBrace) ++d;
        if (t[k].kind == Tok::LBrace && --d == 0) break;
    }
    if (k == from || t[k - 1].kind == Tok::RParen) return false;
    for (usize j = k; j-- > from;) {
        Tok kd = t[j].kind;
        if (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::RParen) return false;
        if (kd == Tok::KwStruct || kd == Tok::KwClass || kd == Tok::KwEnum || (kd == Tok::Ident && t[j].sym == sym_union))
            return true;
    }
    return false;
}

static i64 gnu_mode_bytes(const Token& mt) {
    StringView m = attr_plain_name(interner().name(mt.sym));
    static constexpr struct { StringView name; i64 code; } formats[] = {{"HF", 2}, {"BF", 3}, {"SF", 4}, {"DF", 8},
        {"XF", 10}, {"TF", 16}};
    for (auto& f : formats)
        if (m.size() == 2 && m[0] == f.name[0] && (m[1] == 'F' || m[1] == 'C')) return f.code + (m[1] == 'F' ? 32 : 64);
    i64 n = m == "QI" || m == "byte" ? 1 : m == "HI" ? 2 : m == "SI" ? 4
        : m == "DI" ? 8 : m == "word" || m == "pointer" || m == "unwind_word" ? target_ptr_size : m == "TI" ? 16 : 0;
    if (!n)
        fatal(mt.loc(), "machine mode '{}' in attribute 'mode' is not supported by FTLC yet", m);
    return n;
}
static void check_init_priority(const Token& n) {
    if (n.ival < 101 || n.ival > 65535)
        fatal(n.loc(), "requested 'init_priority' %lld is out of range [101, 65535]", static_cast<long long>(n.ival));
}
static void insert_alignas(
    Vec<Token>& t, usize from, usize& w, Token at, u32 sym_alignas, const Vec<Token>& arg, bool prefix,
    bool param = false, usize before = 0
) {
    insert_at_decl_start(t, from, w, marker_call(at, sym_alignas, arg, true), prefix, before, param);
}

static bool attribute_applies(StringView ns, StringView a, bool cxx) {
    static constexpr StringView either[] = {"noreturn", "deprecated", "fallthrough", "nodiscard", "maybe_unused"};
    static constexpr StringView cxx_only[] = {"likely", "unlikely", "no_unique_address", "assume", "carries_dependency"};
    static constexpr StringView clang[] = {"noinline", "always_inline", "assume", "fallthrough", "warn_unused_result",
                                           "import_module", "import_name", "export_name"};
    ns = attr_plain_name(ns);
    if (ns.empty()) return std::ranges::contains(either, a) || (cxx ? std::ranges::contains(cxx_only, a) : a == "_Noreturn");
    if (ns == "gnu") return a == "assume" || (a != "nodiscard" && a != "maybe_unused" && !std::ranges::contains(cxx_only, a));
    if (ns == "msvc") return a == "noinline" || (a == "no_unique_address" && target_os_windows);
    return (ns == "clang" || ns == "_Clang") && std::ranges::contains(clang, a);
}

static void drop_foreign_attributes(Vec<Token>& t, usize from, usize to, bool cxx) {
    u32 all = using_namespace(t, from, to);
    auto drop = [&](usize a, usize b) {
        for (; a < b; ++a) t[a].kind = Tok::Comma;
    };
    if (all) drop(from, from + 3), from += 3;
    for (usize k = from, e; k < to; k = e + 1) {
        e = k;
        for (int d = 0; e < to && !(d == 0 && t[e].kind == Tok::Comma); ++e) d += nesting(t[e].kind);
        bool scoped = !all && k + 2 < e && t[k].kind == Tok::Ident && t[k + 1].kind == Tok::ColonColon;
        u32 ns = scoped ? t[k].sym : all;
        usize n = scoped ? k + 2 : k;
        bool named = n < e && (t[n].kind == Tok::Ident || t[n].kind == Tok::KwConst)
            && (n + 1 == e || t[n + 1].kind == Tok::LParen);
        StringView full = named && t[n].kind == Tok::Ident ? interner().name(t[n].sym) : "";
        StringView a = !named ? "" : t[n].kind == Tok::KwConst ? "const" : attr_plain_name(full);
        bool ours = named && attribute_applies(ns ? interner().name(ns) : "", a, cxx);
        if (ours && a.size() != full.size() && t[n].kind == Tok::Ident) t[n].sym = interner().intern(a);
        drop(k, ours ? n : e);
    }
}

static void strip_attributes(LexResult& lx, usize from, bool cxx) {
    Vec<Token>& t = lx.tokens;
    strip_recs = &lx.attrs;
    u32 sym_ai = interner().intern("always_inline"), sym_ai2 = interner().intern("__always_inline__");
    u32 sym_nua = interner().intern("no_unique_address"), sym_nua_mark = interner().intern("__ftl_no_unique_address");
    u32 sym_asm = interner().intern("asm"), sym_asm2 = interner().intern("__asm__"),
        sym_asm3 = interner().intern("__asm");
    u32 sym_attr = interner().intern("__attribute__"), sym_restrict = interner().intern("__restrict"),
        sym_restrict2 = interner().intern("__restrict__"), sym_restrict3 = interner().intern("__ftl_restrict"),
        sym_ext = interner().intern("__extension__"), sym_alignas = interner().intern("alignas"),
        sym_alignas2 = interner().intern("_Alignas"), sym_attr2 = interner().intern("__attribute"),
        sym_packed = interner().intern("packed"), sym_packed2 = interner().intern("__packed__"),
        sym_packed_mark = interner().intern("__ftl_packed"), sym_packed_field = interner().intern("__ftl_packed_field"),
        sym_vsize = interner().intern("vector_size"),
        sym_vsize2 = interner().intern("__vector_size__"), sym_vsize_mark = interner().intern("__ftl_vector_size"),
        sym_gvec_mark = interner().intern("__ftl_gvec_size"),
        sym_target = interner().intern("target"), sym_alignas_mark = interner().intern("__ftl_alignas"),
        sym_decl_align_mark = interner().intern("__ftl_decl_align"),
        sym_union = interner().intern("union");
    u32 sym_aligned = interner().intern("aligned"), sym_aligned2 = interner().intern("__aligned__");
    u32 sym_ctor = interner().intern("constructor"), sym_ctor2 = interner().intern("__constructor__"),
        sym_dtor = interner().intern("destructor"), sym_dtor2 = interner().intern("__destructor__");
    u32 sym_cleanup = interner().intern("cleanup"), sym_cleanup2 = interner().intern("__cleanup__"),
        sym_cleanup_mark = interner().intern("__ftl_cleanup");
    u32 sym_likely = interner().intern("likely"), sym_unlikely = interner().intern("unlikely"),
        sym_likely_mark = interner().intern("__ftl_likely"), sym_unlikely_mark = interner().intern("__ftl_unlikely");
    u32 sym_alignas_kw = cxx ? sym_alignas : sym_alignas2;
    u32 sym_may_alias = interner().intern("may_alias"), sym_may_alias2 = interner().intern("__may_alias__");
    auto is_may_alias = [&](u32 sym) { return sym == sym_may_alias || sym == sym_may_alias2; };
    if (usize n = t.size(), k = n - 2; n > from + 3 && t[n - 1].kind == Tok::Eof
        && (t[k].kind == Tok::RParen || (t[k].kind == Tok::RBrack && t[k - 1].kind == Tok::RBrack))) {
        auto opens = [&](usize i) { return t[i].kind == Tok::LParen || t[i].kind == Tok::LBrack; };
        auto closes = [&](usize i) { return t[i].kind == Tok::RParen || t[i].kind == Tok::RBrack; };
        for (int d = 0; k > from && (d += closes(k) - opens(k)) != 0;) --k;
        auto attr_at = [&](usize i) { return t[i].kind == Tok::Ident && (t[i].sym == sym_attr || t[i].sym == sym_attr2); };
        if ((t[k].kind == Tok::LBrack && t[k + 1].kind == Tok::LBrack) || attr_at(k - 1))
            error(t[n - 1].loc(), "expected a declaration after the attribute, but found the end of the file");
        else if (k > from + 1 && t[k - 1].kind == Tok::LParen && attr_at(k - 2))
            error(t[n - 1].loc(), "expected ')' to close the attribute, but found the end of the file");
    }
    usize w = from;
    Vec<Token> align_mark;
    bool alias_mark = false;
    Token packed_mark{};
    packed_mark.sym = 0;
    Vec<u8> special;
    for (u32 sym :
         {sym_attr, sym_attr2, sym_alignas, sym_alignas2, sym_asm, sym_asm2, sym_asm3, sym_restrict, sym_restrict2,
          sym_restrict3, sym_ext}) {
        if (sym >= special.size()) special.resize(sym + 1, 0);
        special[sym] = 1;
    }
    u32 sym_ft = interner().intern("fallthrough"), sym_ft2 = interner().intern("__fallthrough__");
    auto mark_fallthrough = [&](usize a, usize b) {
        if (b < t.size() && t[b].kind == Tok::Semi)
            for (usize k = a, d = 0; k < b; d += nesting(t[k++].kind))
                if (!d && t[k].kind == Tok::Ident && (t[k].sym == sym_ft || t[k].sym == sym_ft2)) t[b].suffix |= SufFallthrough;
    };
    auto past_packed = [&]() { return w > from && t[w - 1].kind == Tok::Ident && t[w - 1].sym == sym_packed_mark ? w - 1 : w; };
    auto after_template_header = [&]() {
        if (!cxx || w == from || t[w - 1].kind != Tok::Gt) return false;
        usize k = w - 1;
        for (int d = 0; k > from; --k) {
            d += t[k].kind == Tok::Gt ? 1 : t[k].kind == Tok::Lt ? -1 : 0;
            if (d == 0) break;
        }
        return k > from && t[k].kind == Tok::Lt && t[k - 1].kind == Tok::KwTemplate;
    };
    auto leads_decl = [&](bool param = false) {
        Tok k = w == from ? Tok::Semi : t[w - 1].kind;
        return k == Tok::Semi || k == Tok::LBrace || k == Tok::RBrace || (param && (k == Tok::LParen || k == Tok::Comma));
    };
    auto in_class_body = [&] {
        usize k = w;
        for (int d = 0; k > from; --k) {
            Tok kd = t[k - 1].kind;
            if (closes(kd)) ++d;
            else if (opens(kd) && d-- == 0) break;
        }
        if (k < from + 2 || t[k - 1].kind != Tok::LBrace || t[k - 2].kind == Tok::RParen) return false;
        bool any = false;
        for (--k; k > from; --k) {
            Tok kd = t[k - 1].kind;
            if (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::KwEnum) return any && kd != Tok::KwEnum;
            any |= kd == Tok::KwStruct || kd == Tok::KwClass || (kd == Tok::Ident && t[k - 1].sym == S_union);
        }
        return any;
    };
    auto leads_member = [&](usize first) {
        if (!leads_decl() && (t[w - 1].kind != Tok::Colon || w < from + 2 || t[w - 2].kind != Tok::Ident
                || !(t[w - 2].sym == S_public || t[w - 2].sym == S_private || t[w - 2].sym == S_protected)))
            return false;
        for (usize k = first; k < t.size() && t[k].kind != Tok::Eof; ++k) {
            Tok kd = t[k].kind;
            if (kd == Tok::LParen || (kd == Tok::Ident && t[k].sym == S_operator)) return false;
            if (kd == Tok::Semi) return k > first;
            if (kd == Tok::LBrace || kd == Tok::Colon || kd == Tok::Assign) return true;
        }
        return false;
    };
    auto one_of_several = [&](usize after) {
        for (usize k = w, d = 0; k > from; --k) {
            Tok kd = t[k - 1].kind;
            if (kd == Tok::RParen || kd == Tok::RBrack || kd == Tok::RBrace) ++d;
            else if ((kd == Tok::LParen || kd == Tok::LBrack || kd == Tok::LBrace) && d > 0) --d;
            else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Colon)) break;
            else if (d == 0 && kd == Tok::Comma) return true;
        }
        for (usize k = after, d = 0; k < t.size() && t[k].kind != Tok::Eof; ++k) {
            Tok kd = t[k].kind;
            if (kd == Tok::LParen || kd == Tok::LBrack || kd == Tok::LBrace) ++d;
            else if (kd == Tok::RParen || kd == Tok::RBrack || kd == Tok::RBrace) {
                if (d-- == 0) return false;
            } else if (d == 0 && (kd == Tok::Comma || kd == Tok::Semi)) return kd == Tok::Comma;
        }
        return false;
    };
    auto is_specifier_word = [&](u32 sym) {
        StringView n = interner().name(sym);
        return sym == sym_union || n == "thread_local" || n == "_Thread_local" || n == "constinit" || n == "consteval"
            || n == "friend" || n == "mutable" || n == "virtual" || n == "explicit" || n == "__thread";
    };
    auto is_class_head = [&]() {
        usize e = past_packed();
        return e > from
            && (t[e - 1].kind == Tok::KwStruct || t[e - 1].kind == Tok::KwClass
                || (t[e - 1].kind == Tok::Ident && t[e - 1].sym == sym_union));
    };
    auto past_marks = [&]() {
        usize e = w;
        while (e > from) {
            if (t[e - 1].kind == Tok::Ident && t[e - 1].sym == sym_packed_mark) {
                --e;
                continue;
            }
            if (t[e - 1].kind != Tok::RParen) break;
            usize k = e - 1;
            for (int d = 0; k > from; --k) {
                if (t[k].kind == Tok::RParen) ++d;
                if (t[k].kind == Tok::LParen && --d == 0) break;
            }
            if (k <= from || t[k - 1].kind != Tok::Ident || t[k - 1].sym != sym_alignas_mark) break;
            e = k - 1;
        }
        return e;
    };
    usize class_body_at = 0;
    auto closes_class_body = [&]() {
        class_body_at = 0;
        if (past_marks() <= from || t[past_marks() - 1].kind != Tok::RBrace) return false;
        usize k = past_marks() - 1;
        for (int d = 0; k > from; --k) {
            if (t[k].kind == Tok::RBrace) ++d;
            if (t[k].kind == Tok::LBrace && --d == 0) break;
        }
        if (k == from || t[k - 1].kind == Tok::RParen) return false;
        for (usize j = k; j-- > from;) {
            Tok kd = t[j].kind;
            if (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace) break;
            if (kd == Tok::KwStruct || kd == Tok::KwClass || kd == Tok::KwEnum
                || (kd == Tok::Ident && t[j].sym == sym_union)) {
                class_body_at = kd == Tok::KwEnum ? 0 : k;
                return true;
            }
        }
        return false;
    };
    auto place_cleanup = [&](Token at, const Vec<Token>& fn, usize after) {
        bool prefix = leads_decl();
        if (prefix || !one_of_several(after)) return insert_alignas(t, from, w, at, sym_cleanup_mark, fn, prefix);
        for (const Token& x : marker_call(at, sym_cleanup_mark, fn)) t[w++] = x;
    };
    auto place_aligned = [&](Token at, const Vec<Token>& arg, bool gnu_form, usize after, u32& fn_align) {
        if (is_class_head()) {
            Vec<Token> m = marker_call(at, sym_alignas_mark, arg, true);
            align_mark.insert(align_mark.end(), m.begin(), m.end());
        } else if (cxx && w >= from + 2 && t[w - 1].kind == Tok::Ident && t[w - 2].kind == Tok::KwUsing) {
            align_mark = marker_call(at, sym_alignas_mark, arg, true);
            align_mark[0].sym = sym_alignas;
            alias_mark = true;
        } else if (gnu_form && closes_class_body()) {
            if (cxx && class_body_at) insert_tokens(t, class_body_at + 1, w, marker_call(at, sym_alignas_mark, arg, true));
            else
                for (const Token& x : marker_call(at, sym_alignas_mark, arg, true)) t[w++] = x;
        } else if (after_template_header()) {
        } else if (w > from && t[w - 1].kind == Tok::RParen) {
            usize k = w - 1;
            for (int d = 0; k > from; --k) {
                d += t[k].kind == Tok::RParen ? 1 : t[k].kind == Tok::LParen ? -1 : 0;
                if (d == 0) break;
            }
            Vec<Token> n;
            for (const Token& x : arg)
                if (x.kind != Tok::LParen && x.kind != Tok::RParen) n.push_back(x);
            if (k > from && t[k].kind == Tok::LParen && t[k - 1].kind == Tok::Ident && n.size() <= 1
                && (n.empty() || n[0].kind == Tok::IntLit)) {
                i64 a = n.empty() ? 16 : n[0].ival;
                if (a <= 0 || (a & (a - 1))) fatal(at.loc(), "requested alignment %lld is not a power of 2", (long long)a);
                if (a > 4096) fatal(at.loc(), "a function alignment above 4096 is not supported by FTLC yet");
                fn_align = max(fn_align, u32(a));
            }
        } else {
            bool prefix = leads_decl();
            if (!prefix && (t[w - 1].kind == Tok::Ident || t[w - 1].kind == Tok::RBrack)
                && (one_of_several(after) || follows_body(t, from, w))) {
                for (Token x : marker_call(at, sym_alignas_mark, arg, true)) {
                    if (x.sym == sym_alignas_mark) x.sym = sym_decl_align_mark;
                    t[w++] = x;
                }
                return;
            }
            usize colon = 0;
            for (usize k = w, d = 0; !prefix && k > from && t[w - 1].kind != Tok::Ident && t[w - 1].kind != Tok::RBrack; --k) {
                Tok kd = t[k - 1].kind;
                if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
                else if ((kd == Tok::LParen || kd == Tok::LBrack) && d > 0) --d;
                else if (d == 0 && kd == Tok::Colon) {
                    Tok b2 = k >= from + 3 ? t[k - 3].kind : Tok::Semi;
                    if (k >= from + 3 && t[k - 2].kind == Tok::Ident && b2 != Tok::Semi && b2 != Tok::LBrace
                        && b2 != Tok::RBrace && b2 != Tok::Colon && b2 != Tok::KwCase)
                        colon = k - 1;
                    break;
                } else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Comma
                                      || kd == Tok::Assign || kd == Tok::Question))
                    break;
            }
            insert_alignas(t, from, w, at, sym_alignas_kw, arg, prefix, false, colon);
        }
    };
    auto paren_arg = [&](usize& j) {
        Vec<Token> a;
        for (int e = 1; ++j < t.size() && t[j].kind != Tok::Eof;) {
            if (t[j].kind == Tok::LParen) ++e;
            if (t[j].kind == Tok::RParen && --e == 0) break;
            a.push_back(t[j]);
        }
        return a;
    };
    usize region_next = 0, region_filed = SIZE_MAX;
    LexResult::AttrRec region{};
    static const u32 sym_tu_end = interner().intern("__ftl_tu_end");
    auto enter_regions = [&](usize i) {
        if ((region.fn || region.isa) && t[i].kind == Tok::Ident && t[i].sym == sym_tu_end)
            region = {};
        for (; region_next < lx.pragma_targets.size() && lx.pragma_targets[region_next].first <= i; ++region_next) {
            StringView s = lx.pragma_targets[region_next].second;
            region.isa = 0;
            region.fn = s.empty() ? 0 : target_attrs(s, region.isa);
        }
        auto access_label = [&]() {
            if (w > from + 1 && t[w - 1].kind == Tok::StrLit && t[w - 2].kind == Tok::KwExtern) return true;
            return w > from + 1 && t[w - 1].kind == Tok::Colon && t[w - 2].kind == Tok::Ident
                && (t[w - 2].sym == S_public || t[w - 2].sym == S_private || t[w - 2].sym == S_protected);
        };
        if ((!region.fn && !region.isa) || (w > from && t[w - 1].kind != Tok::Semi && t[w - 1].kind != Tok::LBrace
                           && t[w - 1].kind != Tok::RBrace && !(t[w - 1].kind == Tok::Gt && after_template_header())
                           && !access_label()))
            return;
        if (region_filed == w) return;
        region.at = u32(region_filed = w);
        lx.attrs.push_back(region);
    };
    Vec<Token> kept;
    auto flush_kept = [&](usize i, bool now) -> usize {
        if (!now && i + 1 < t.size()
            && (t[i].kind == Tok::LBrack
                    ? t[i + 1].kind == Tok::LBrack
                    : t[i].kind == Tok::Ident && (t[i].sym == sym_alignas || t[i].sym == sym_alignas2)))
            return 0;
        usize more = 0;
        if (w + kept.size() > i) {
            more = w + kept.size() - i;
            t.insert(t.begin() + i, more, Token{});
            for (usize k = region_next; k < lx.pragma_targets.size(); ++k) lx.pragma_targets[k].first += u32(more);
        }
        for (const Token& x : kept) t[w++] = x;
        kept.clear();
        return more;
    };
    for (usize i = from; i < t.size();) {
        usize stop = t.size();
        if (!lx.pragma_targets.empty()) [[unlikely]] {
            enter_regions(i);
            stop = region.fn || region.isa ? i + 1
                : region_next < lx.pragma_targets.size() ? min<usize>(stop, lx.pragma_targets[region_next].first)
                                                          : stop;
        }
        if (align_mark.empty() && !packed_mark.sym) {
            usize n = t.size(), ns = special.size();
            const u8* sp = special.data();
            usize s = i;
            for (; i < stop; ++i) {
                Tok k = t[i].kind;
                if (k == Tok::Ident ? t[i].sym < ns && sp[t[i].sym]
                                    : k == Tok::LBrack && i + 1 < n && t[i + 1].kind == Tok::LBrack)
                    break;
            }
            if (w != s) std::memmove(&t[w], &t[s], (i - s) * sizeof(Token));
            w += i - s;
            if (i >= n) break;
            if (i == stop) continue;
        }
        if ((!align_mark.empty() || packed_mark.sym)
            && (t[i].kind == Tok::LBrace || t[i].kind == Tok::Semi || (alias_mark && t[i].kind == Tok::Assign))) {
            bool body = t[i].kind == Tok::LBrace || t[i].kind == Tok::Assign;
            alias_mark = false;
            t[w++] = t[i++];
            if (body && !align_mark.empty()) {
                usize n = align_mark.size();
                if (w + n > i) {
                    t.insert(t.begin() + i, w + n - i, Token());
                    i = w + n;
                }
                for (const Token& x : align_mark) t[w++] = x;
            }
            if (body && packed_mark.sym) t[w++] = packed_mark;
            align_mark.clear();
            packed_mark.sym = 0;
            continue;
        }
        if (t[i].kind == Tok::Ident
            && (t[i].sym == sym_attr || t[i].sym == sym_attr2
                || (cxx && (t[i].sym == sym_alignas || t[i].sym == sym_alignas2)))
            && i + 1 < t.size() && t[i + 1].kind == Tok::LParen) {
            Token at = t[i];
            usize c = i + 1;
            for (int d = 0; c < t.size() && (d += (t[c].kind == Tok::LParen) - (t[c].kind == Tok::RParen)) > 0;) ++c;
            mark_fallthrough(i + 3, c + 1);
            if (cxx && (at.sym == sym_alignas || at.sym == sym_alignas2)) {
                if (is_class_head()) {
                    usize j = i + 1;
                    Vec<Token> arg = paren_arg(j);
                    Vec<Token> m = marker_call(at, sym_alignas_mark, arg, true);
                    align_mark.insert(align_mark.end(), m.begin(), m.end());
                    i = j + 1;
                    if (!kept.empty()) i += flush_kept(i, false);
                    continue;
                }
                if (w > from && kept.empty()
                    && (t[w - 1].kind == Tok::RBrack || (t[w - 1].kind == Tok::Ident && !is_specifier_word(t[w - 1].sym)))) {
                    usize j = i + 1;
                    Vec<Token> arg = paren_arg(j);
                    i = j + 1;
                    u32 fn_align = 0;
                    place_aligned(at, arg, false, i, fn_align);
                    if (fn_align) lx.attrs.push_back({.at = u32(w), .align = fn_align});
                    continue;
                }
                if (!kept.empty()) i += flush_kept(i, true);
                t[w++] = t[i++];
                continue;
            }
            if (i + 3 < t.size() && (t[i + 2].kind != Tok::LParen || t[i + 3].kind == Tok::LParen))
                error(t[i + 2].loc(), "expected '__attribute__((name, ...))': two parentheses around the attribute list");
            bool packed = false, aligned = false;
            u16 fattrs = 0;
            u64 target_isa = 0;
            u64 nonnull = 0;
            u32 format = 0;
            Vec<Token> vsize, align_arg;
            bool aligned_after_vsize = false;
            Vec<Token> cleanup_fn;
            i64 mode_bytes = 0;
            u32 init_fn[2] = {};
            u32 alias_of = 0, section = 0;
            u32 host[3] = {};
            u32 init_prio = 0;
            int d = 0;
            do {
                if (t[i].kind == Tok::LParen) ++d;
                else if (t[i].kind == Tok::RParen) --d;
                else if (t[i].kind == Tok::Semi || t[i].kind == Tok::LBrace)
                    fatal(at.loc(), "expected ')' to close the attribute before '%c'", t[i].kind == Tok::Semi ? ';' : '{');
                else if (t[i].kind == Tok::Ident && (t[i].sym == sym_packed || t[i].sym == sym_packed2)
                         && d == 2)
                    packed = true;
                else if (t[i].kind == Tok::Ident && (t[i].sym == sym_ai || t[i].sym == sym_ai2) && d == 2)
                    fattrs |= FnAttr::AlwaysInline;
                else if (t[i].kind == Tok::Ident && (t[i].sym == sym_aligned || t[i].sym == sym_aligned2) && d == 2) {
                    aligned = true, aligned_after_vsize = !vsize.empty();
                    if (i + 1 < t.size() && t[i + 1].kind == Tok::LParen) {
                        usize j = i + 1;
                        align_arg = paren_arg(j);
                        i = j;
                    }
                } else if (t[i].kind == Tok::Ident && d == 2
                           && (t[i].sym == sym_ctor || t[i].sym == sym_ctor2 || t[i].sym == sym_dtor
                               || t[i].sym == sym_dtor2)) {
                    u32& pr = init_fn[t[i].sym == sym_ctor || t[i].sym == sym_ctor2 ? 0 : 1];
                    pr = 65536;
                    if (i + 3 < t.size() && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::IntLit
                        && t[i + 3].kind == Tok::RParen && t[i + 2].ival >= 0 && t[i + 2].ival <= 65535)
                        pr = u32(t[i + 2].ival), i += 3;
                } else if (t[i].kind == Tok::Ident && (t[i].sym == sym_cleanup || t[i].sym == sym_cleanup2) && d == 2
                           && i + 3 < t.size() && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::Ident
                           && t[i + 3].kind == Tok::RParen) {
                    cleanup_fn = {t[i + 2]};
                    i += 3;
                } else if (t[i].kind == Tok::Ident && d == 2 && attr_plain_name(interner().name(t[i].sym)) == "target"
                           && i + 2 < t.size() && t[i + 2].kind == Tok::StrLit) {
                    const String& s = lx.strings[t[i + 2].str];
                    fattrs |= target_attrs(s, target_isa);
                } else if (t[i].kind == Tok::Ident && d == 2 && (t[i].sym == sym_vsize || t[i].sym == sym_vsize2)
                           && i + 1 < t.size() && t[i + 1].kind == Tok::LParen) {
                    usize j = i + 1;
                    vsize = paren_arg(j);
                    i = j;
                } else if (d == 2 && t[i].kind == Tok::Ident && i + 3 < t.size() && t[i + 1].kind == Tok::LParen
                           && t[i + 2].kind == Tok::Ident && t[i + 3].kind == Tok::RParen
                           && (interner().name(t[i].sym) == "mode" || interner().name(t[i].sym) == "__mode__")) {
                    mode_bytes = gnu_mode_bytes(t[i + 2]);
                    i += 3;
                } else if (d == 2 && t[i].kind == Tok::KwConst) {
                    fattrs |= FnAttr::Const;
                } else if (d == 2 && t[i].kind == Tok::Ident) {
                    StringView a = attr_plain_name(interner().name(t[i].sym));
                    if (a == "hardbool") fatal_unsupported(t[i].loc(), Unsupported::hardbool);
                    if (a == "ms_abi") fatal_unsupported(t[i].loc(), Unsupported::ms_abi);
                    if (a == "scalar_storage_order") fatal_unsupported(t[i].loc(), Unsupported::scalar_storage_order);
                    if (a == "strub") fatal_unsupported(t[i].loc(), Unsupported::strub);
                    if (i + 2 < t.size() && t[i + 2].kind == Tok::StrLit && (a == "alias" || a == "section"))
                        (a == "alias" ? alias_of : section) = interner().intern(lx.strings[t[i + 2].str]) + 1;
                    if constexpr (target_has_host_names) host_name_attr(lx, i, a, host);
                    if (a == "init_priority" && i + 3 < t.size()
                        && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::IntLit && t[i + 3].kind == Tok::RParen) {
                        check_init_priority(t[i + 2]);
                        init_prio = u32(t[i + 2].ival);
                    }
                    fattrs |= fn_attr_bit(a);
                    if (is_noreturn_attr(a)) fattrs |= FnAttr::NoReturn;
                    if (a == "format" && i + 6 < t.size() && t[i + 1].kind == Tok::LParen
                        && t[i + 2].kind == Tok::Ident && t[i + 4].kind == Tok::IntLit
                        && t[i + 6].kind == Tok::IntLit) {
                        StringView k = interner().name(t[i + 2].sym);
                        bool scan = k.contains("scanf");
                        if ((scan || k.contains("printf")) && t[i + 4].ival > 0 && t[i + 4].ival < 256
                            && t[i + 6].ival >= 0 && t[i + 6].ival < 256)
                            format = u32(scan) << 16 | u32(t[i + 4].ival) << 8
                                | u32(t[i + 6].ival) | 1u << 24;
                    }
                    if (a == "deprecated") fattrs |= FnAttr::Deprecated;
                    if (sanitize.checks & (SanNonnull | SanReturnsNonnull)) [[unlikely]]
                        nonnull |= nonnull_bits(t, i, a);
                    lx.may_alias |= is_may_alias(t[i].sym);
                }
                ++i;
            } while (i < t.size() && t[i].kind != Tok::Eof && (d > 0 || t[i - 1].kind != Tok::RParen));
            bool class_head = is_class_head();
            LexResult::AttrRec rec{.fn = fattrs,
                                   .init_prio = init_prio, .alias = alias_of, .section = section, .format = format,
                                   .init_fn = {init_fn[0], init_fn[1]}, .nonnull = nonnull};
            rec.isa = target_isa;
            auto after_width = [&]() -> usize {
                if (w == from || t[w - 1].kind == Tok::Colon) return 0;
                for (usize k = w, d = 0; k > from; --k) {
                    Tok kd = t[k - 1].kind;
                    if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
                    else if ((kd == Tok::LParen || kd == Tok::LBrack) && d > 0) --d;
                    else if (d == 0 && kd == Tok::Colon) return k - 1;
                    else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Comma
                                        || kd == Tok::Assign || kd == Tok::Question))
                        return 0;
                }
                return 0;
            };
            usize width_colon = packed && !class_head && w > from && t[w - 1].kind != Tok::Ident
                    && t[w - 1].kind != Tok::RBrack ? after_width() : 0;
            if (packed && !class_head && w > from
                && (t[w - 1].kind == Tok::Ident || t[w - 1].kind == Tok::RBrack || width_colon)) {
                bool one = i >= t.size() || t[i].kind != Tok::Comma;
                for (usize k = width_colon ? width_colon : w, d = 0; one && k > from; --k) {
                    Tok kd = t[k - 1].kind;
                    if (kd == Tok::RParen || kd == Tok::RBrack) ++d;
                    else if ((kd == Tok::LParen || kd == Tok::LBrack) && d > 0) --d;
                    else if (d == 0 && (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace || kd == Tok::Colon))
                        break;
                    else if (d == 0 && kd == Tok::Comma) one = false;
                }
                Token m = at;
                m.sym = sym_packed_field;
                m.line_start = false;
                if (one) insert_at_decl_start(t, from, w, {m}, false, width_colon);
                else t[w++] = m;
            } else if (packed && w > from && !closes_class_body()
                       && ((t[w - 1].kind >= Tok::KwInt && t[w - 1].kind <= Tok::KwFloat)
                           || (cxx ? leads_member(i) : t[w - 1].kind == Tok::Semi || t[w - 1].kind == Tok::LBrace))
                       && (!cxx || in_class_body())) {
                at.sym = sym_packed_field;
                at.line_start = false;
                t[w++] = at;
            } else if (packed
                       && (!cxx || closes_class_body()
                           || (w > from && (t[w - 1].kind == Tok::KwEnum
                                            || (w > from + 1 && t[w - 2].kind == Tok::KwEnum
                                                && (t[w - 1].kind == Tok::KwClass || t[w - 1].kind == Tok::KwStruct)))))) {
                at.sym = sym_packed_mark;
                if (cxx && class_body_at) insert_tokens(t, class_body_at + 1, w, {at});
                else t[w++] = at;
            } else if (packed && class_head) {
                packed_mark = at;
                packed_mark.sym = sym_packed_mark;
            }
            if (aligned) place_aligned(at, align_arg, true, i, rec.align);
            if (!cleanup_fn.empty()) place_cleanup(at, cleanup_fn, i);
            if (mode_bytes) {
                bool prefix = leads_decl(true);
                Token n = at;
                n.kind = Tok::IntLit;
                n.ival = mode_bytes;
                n.suffix = 0;
                insert_alignas(t, from, w, at, interner().intern("__ftl_mode"), {n}, prefix, true);
            }
            if (!vsize.empty() && cxx && w >= from + 2 && t[w - 2].kind == Tok::KwUsing && t[w - 1].kind == Tok::Ident
                && i < t.size() && t[i].kind == Tok::Assign) {
                t[w++] = t[i++];
                if (alias_mark && aligned_after_vsize) {
                    if (w + align_mark.size() > i) {
                        t.insert(t.begin() + i, w + align_mark.size() - i, Token());
                        i = w + align_mark.size();
                    }
                    for (const Token& x : align_mark) t[w++] = x;
                    align_mark.clear();
                    alias_mark = false;
                }
                place_vector_size(t, from, w, i, at, vsize, sym_gvec_mark);
            } else if (usize u = !vsize.empty() && cxx && !aligned && i < t.size() && t[i].kind == Tok::Semi
                                     ? alias_value_start(t, from, w) : 0) {
                insert_tokens(t, u, w, marker_call(at, sym_gvec_mark, vsize));
            } else if (!vsize.empty() && !rewrite_vector_typedef(t, from, w, i, at, vsize, cxx)) {
                place_vector_size(t, from, w, i, at, vsize, cxx ? sym_gvec_mark : sym_vsize_mark);
            }
            if (!class_head
                && (rec.fn || rec.isa || rec.align || rec.init_prio || rec.alias || rec.section || rec.format || rec.nonnull
                    || init_fn[0] || init_fn[1] || host[0] || host[1] || host[2])) {
                rec.at = u32(w);
                lx.attrs.push_back(rec);
                lx.sections |= rec.section != 0;
                if (host[0] || host[1] || host[2]) lx.host_attrs.push_back({rec.at, {host[0], host[1], host[2]}});
            }
            continue;
        }
        if (t[i].kind == Tok::Ident && (t[i].sym == sym_asm || t[i].sym == sym_asm2 || t[i].sym == sym_asm3)
            && w > from && i + 3 < t.size() && t[i + 1].kind == Tok::LParen && t[i + 2].kind == Tok::StrLit) {
            usize j = i + 2;
            String label;
            while (j < t.size() && t[j].kind == Tok::StrLit) label += lx.strings[t[j++].str];
            bool is_label = j < t.size() && t[j].kind == Tok::RParen;
            const Token& prev = t[w - 1];
            usize open = from;
            if (is_label && prev.kind == Tok::RParen) {
                open = w - 1;
                for (int d = 0; open > from; --open) {
                    if (t[open].kind == Tok::RParen) ++d;
                    if (t[open].kind == Tok::LParen && --d == 0) break;
                }
                Tok before = open > from ? t[open - 1].kind : Tok::Semi;
                is_label =
                    before != Tok::KwIf && before != Tok::KwWhile && before != Tok::KwFor && before != Tok::KwSwitch;
            } else if (is_label) {
                static const u32 tu_end = interner().intern("__ftl_tu_end");
                is_label = (prev.kind == Tok::Ident && prev.sym != tu_end) || prev.kind == Tok::RBrack;
            }
            if (is_label) {
                const Token* decl = prev.kind == Tok::Ident ? &prev : nullptr;
                if (prev.kind == Tok::RParen && open > from && t[open - 1].kind == Tok::Ident) decl = &t[open - 1];
                if (prev.kind == Tok::RParen && open > from && t[open - 1].kind == Tok::RParen)
                    for (usize k = open - 1; !decl && k-- > from && t[k].kind != Tok::LParen;)
                        if (t[k].kind == Tok::Ident) decl = &t[k];
                for (usize k = w; !decl && k > from + 1 && t[k - 1].kind == Tok::RBrack;) {
                    for (int d = 0; k > from; --k)
                        if (t[k - 1].kind == Tok::RBrack) ++d;
                        else if (t[k - 1].kind == Tok::LBrack && --d == 0) break;
                    if (--k > from && t[k - 1].kind == Tok::Ident) decl = &t[k - 1];
                }
                if (decl && interner().name(decl->sym) != label)
                    lx.asm_labels[u64{decl->sym} << 32 | decl->line] = interner().intern(label);
                if (prev.kind == Tok::Ident) {
                    for (usize k = w; k > from; --k) {
                        Tok kd = t[k - 1].kind;
                        if (kd == Tok::Semi || kd == Tok::LBrace || kd == Tok::RBrace) break;
                        if (kd == Tok::KwRegister) {
                            lx.asm_regs[u64{prev.sym} << 32 | prev.line] = label;
                            break;
                        }
                    }
                }
                i = j + 1;
                continue;
            }
        }
        if (t[i].kind == Tok::Ident
            && (t[i].sym == sym_restrict || t[i].sym == sym_restrict2 || t[i].sym == sym_restrict3
                || t[i].sym == sym_ext)) {
            if (t[i].sym != sym_ext && w > from
                && (t[w - 1].kind == Tok::Star
                    || (w > from + 1 && t[w - 1].kind == Tok::KwConst && t[w - 2].kind == Tok::Star))
                && i + 2 < t.size() && t[i + 1].kind == Tok::Ident
                && (t[i + 2].kind == Tok::Comma || t[i + 2].kind == Tok::RParen))
                t[i + 1].suffix |= SufRestrictName;
            ++i;
            continue;
        }
        if (t[i].kind == Tok::LBrack && i + 1 < t.size() && t[i + 1].kind == Tok::LBrack) {
            usize j = i + 2;
            int d = 0;
            while (j + 1 < t.size() && !(d == 0 && t[j].kind == Tok::RBrack && t[j + 1].kind == Tok::RBrack)) {
                if (t[j].kind == Tok::LBrack || t[j].kind == Tok::LParen) ++d;
                else if (t[j].kind == Tok::RBrack || t[j].kind == Tok::RParen) --d;
                ++j;
            }
            if (j + 1 < t.size() && cxx && has_plugin_attribute(t, i + 2, j)) {
                lx.plugin_attr_lists = true;
                usize rest = split_plugin_attributes(t, i, j, kept);
                i = rest ? rest : j + 2;
                if (!rest) i += flush_kept(i, false);
                continue;
            }
            if (j + 1 < t.size() && cxx && warn_on(Warn::Attributes)) unknown_attribute_namespaces(t, i + 2, j);
            if (j + 1 < t.size()) {
                if (Token& c = t[i + 2]; c.kind == Tok::Ident && t[i + 3 + (t[i + 3].kind == Tok::Ident)].kind == Tok::Colon)
                    if (StringView a = attr_plain_name(interner().name(c.sym)); c.sym == S_pre || c.sym == S_post || a == "assert")
                        fatal(c.loc(), "'[[{}: ...]]' is not a C++ contract: write '{}(...)'", String(a), a == "assert" ? "contract_assert" : String(a));
                drop_foreign_attributes(t, i + 2, j, cxx);
                mark_fallthrough(i + 2, j + 2);
                usize vs = 0;
                for (usize k = i + 2, d = 0; k + 1 < j; d += nesting(t[k++].kind))
                    if (!d && t[k].kind == Tok::Ident && (t[k].sym == sym_vsize || t[k].sym == sym_vsize2)
                        && t[k + 1].kind == Tok::LParen)
                        vs = k;
                if (vs && j + 2 < t.size() && t[j + 2].kind == Tok::Assign) {
                    Vec<Token> out{t[j + 2]};
                    for (usize k = vs + 1; k + 1 < j; ++k)
                        if (t[k].kind == Tok::Ident && (t[k].sym == sym_aligned || t[k].sym == sym_aligned2)
                            && t[k + 1].kind == Tok::LParen) {
                            usize q = k + 1;
                            Vec<Token> a = marker_call(t[k], sym_alignas, paren_arg(q), true);
                            out.insert(out.end(), a.begin(), a.end());
                        }
                    Token m = t[vs];
                    m.sym = cxx ? sym_gvec_mark : sym_vsize_mark;
                    out.push_back(m);
                    for (usize k = vs + 1, d = 0; k < j; ++k) {
                        out.push_back(t[k]);
                        if (t[k].kind == Tok::LParen) ++d;
                        if (t[k].kind == Tok::RParen && --d == 0) break;
                    }
                    for (const Token& x : out) t[w++] = x;
                    i = j + 3;
                    if (!kept.empty()) i += flush_kept(i, true);
                    continue;
                }
                if (vs) {
                    usize q = vs + 1;
                    Vec<Token> vsize = paren_arg(q);
                    Token at = t[vs];
                    i = j + 2;
                    if (!rewrite_vector_typedef(t, from, w, i, at, vsize, cxx))
                        place_vector_size(t, from, w, i, at, vsize, cxx ? sym_gvec_mark : sym_vsize_mark);
                    if (!kept.empty()) i += flush_kept(i, true);
                    continue;
                }
                for (usize k = i + 2, d = 0; k + 3 < j + 1; d += nesting(t[k++].kind))
                    if (!d && t[k].kind == Tok::Ident && t[k + 1].kind == Tok::LParen && t[k + 2].kind == Tok::Ident
                        && t[k + 3].kind == Tok::RParen && interner().name(t[k].sym) == "mode") {
                        i64 mb = gnu_mode_bytes(t[k + 2]);
                        bool prefix = leads_decl(true);
                        Token n = t[k + 2];
                        n.kind = Tok::IntLit;
                        n.ival = mb;
                        n.suffix = 0;
                        insert_alignas(t, from, w, t[k], interner().intern("__ftl_mode"), {n}, prefix, true);
                    }
                bool nua = false, aligned = false, enum_packed = false, field_packed = false;
                u16 fattrs = 0;
                u64 target_isa = 0;
                u32 init_prio = 0;
                u32 init_fn[2] = {};
                Vec<Token> cleanup_fn;
                Token cleanup_at{};
                Vec<Token> align_arg;
                String msg;
                u32 alias_of = 0, section = 0;
                u32 host[3] = {};
                u32 hint = 0;
                for (usize k = i + 2, d = 0; k < j; d += nesting(t[k++].kind)) {
                    if (d) continue;
                    if (t[k].kind == Tok::KwConst) fattrs |= FnAttr::Const;
                    if (t[k].kind != Tok::Ident) continue;
                    u32 sym = t[k].sym;
                    StringView a = interner().name(sym);
                    if (sym == sym_likely || sym == sym_unlikely) hint = sym;
                    lx.may_alias |= is_may_alias(sym);
                    if (sym == sym_ai || sym == sym_ai2) fattrs |= FnAttr::AlwaysInline;
                    if (a == "ms_abi") fatal_unsupported(t[k].loc(), Unsupported::ms_abi);
                    nua |= sym == sym_nua;
                    if (a == "deprecated") fattrs |= FnAttr::Deprecated;
                    if (k + 2 < j && t[k + 2].kind == Tok::StrLit) {
                        const String& str = lx.strings[t[k + 2].str];
                        if (sym == sym_target) fattrs |= target_attrs(str, target_isa);
                        if (t[k + 1].kind == Tok::LParen && (a == "nodiscard" || a == "deprecated")) msg = str;
                    }
                    if (sym == sym_aligned || sym == sym_aligned2) {
                        aligned = true;
                        if (t[k + 1].kind == Tok::LParen) {
                            usize q = k + 1;
                            align_arg = paren_arg(q);
                        }
                    } else if (sym == sym_ctor || sym == sym_ctor2 || sym == sym_dtor || sym == sym_dtor2) {
                        u32& pr = init_fn[sym == sym_ctor || sym == sym_ctor2 ? 0 : 1];
                        pr = 65536;
                        if (k + 3 < j + 1 && t[k + 1].kind == Tok::LParen && t[k + 2].kind == Tok::IntLit
                            && t[k + 3].kind == Tok::RParen && t[k + 2].ival >= 0 && t[k + 2].ival <= 65535)
                            pr = u32(t[k + 2].ival);
                    } else if ((sym == sym_cleanup || sym == sym_cleanup2) && k + 3 < j + 1 && t[k + 1].kind == Tok::LParen
                               && t[k + 2].kind == Tok::Ident && t[k + 3].kind == Tok::RParen) {
                        cleanup_fn = {t[k + 2]};
                        cleanup_at = t[k];
                    } else if ((a == "init_priority" || a == "__init_priority__") && k + 3 < j + 1
                               && t[k + 1].kind == Tok::LParen && t[k + 2].kind == Tok::IntLit
                               && t[k + 3].kind == Tok::RParen) {
                        check_init_priority(t[k + 2]);
                        if (w > from && t[w - 1].kind == Tok::Ident) init_prio = u32(t[k + 2].ival);
                    } else if ((sym == sym_packed || sym == sym_packed2) && is_class_head()) {
                        packed_mark = t[k];
                        packed_mark.sym = sym_packed_mark;
                    } else if ((sym == sym_packed || sym == sym_packed2) && w > from && t[w - 1].kind == Tok::KwEnum) {
                        enum_packed = true;
                    } else if (sym == sym_packed) {
                        field_packed = true;
                    } else if (k + 2 < j && t[k + 2].kind == Tok::StrLit && t[k + 1].kind == Tok::LParen
                               && (a == "alias" || a == "section")) {
                        (a == "alias" ? alias_of : section) = interner().intern(lx.strings[t[k + 2].str]) + 1;
                    } else {
                        fattrs |= fn_attr_bit(a);
                        if (is_noreturn_attr(a)) fattrs |= FnAttr::NoReturn;
                        if constexpr (target_has_host_names)
                            if (!(w > from && t[w - 1].kind == Tok::RParen)) host_name_attr(lx, k, a, host);
                    }
                }
                if (!cleanup_fn.empty()) place_cleanup(cleanup_at, cleanup_fn, j + 2);
                bool class_head = is_class_head();
                LexResult::AttrRec rec{.fn = fattrs,
                                       .cls = class_head, .init_prio = init_prio, .alias = alias_of,
                                       .section = section, .init_fn = {init_fn[0], init_fn[1]}};
                rec.isa = target_isa;
                if (class_head) rec.fn &= FnAttr::NoDiscard | FnAttr::Deprecated;
                if (!msg.empty() && (rec.fn & (FnAttr::NoDiscard | FnAttr::Deprecated))) {
                    lx.attr_texts.push_back(msg);
                    rec.msg = u32(lx.attr_texts.size());
                }
                if (hint) {
                    Token m = t[i];
                    m.kind = Tok::Ident;
                    m.sym = hint == sym_likely ? sym_likely_mark : sym_unlikely_mark;
                    t[w++] = m;
                }
                if (enum_packed) {
                    Token m = t[i];
                    m.kind = Tok::Ident;
                    m.sym = sym_packed_mark;
                    t[w++] = m;
                }
                if (field_packed && in_class_body()) {
                    Token m = t[i];
                    m.kind = Tok::Ident;
                    m.sym = sym_packed_field;
                    m.line_start = false;
                    Tok after = t[j + 2].kind;
                    if (leads_decl() || t[w - 1].kind == Tok::Colon) {
                        if (leads_member(j + 2)) t[w++] = m;
                    } else if (t[w - 1].kind != Tok::Ident && t[w - 1].kind != Tok::RBrack) {
                    } else if (after == Tok::Comma || one_of_several(j + 2)) {
                        t[w++] = m;
                    } else if (after == Tok::Semi || after == Tok::Assign || after == Tok::LBrace) {
                        insert_at_decl_start(t, from, w, {m}, false, 0);
                    }
                }
                bool ls = t[i].line_start;
                if (nua && cxx) {
                    Token m = t[i];
                    m.kind = Tok::Ident;
                    m.sym = sym_nua_mark;
                    Tok after = j + 2 < t.size() ? t[j + 2].kind : Tok::Eof;
                    if (w > from && t[w - 1].kind == Tok::Ident
                        && (after == Tok::Semi || after == Tok::Comma || after == Tok::Assign || after == Tok::LBrace)) {
                        usize k = w;
                        while (k > from && t[k - 1].kind != Tok::Semi && t[k - 1].kind != Tok::LBrace
                               && t[k - 1].kind != Tok::RBrace && t[k - 1].kind != Tok::Colon)
                            --k;
                        insert_tokens(t, k, w, {m});
                    } else {
                        t[w++] = m;
                    }
                }
                i = j + 2;
                if (aligned) place_aligned(t[i - 1], align_arg, false, i, rec.align);
                if (rec.fn || rec.isa || rec.align || rec.init_prio || rec.alias || rec.section || init_fn[0] || init_fn[1]
                    || host[0] || host[1] || host[2]) {
                    rec.at = u32(w);
                    lx.attrs.push_back(rec);
                    lx.sections |= rec.section != 0;
                    if (host[0] || host[1] || host[2]) lx.host_attrs.push_back({rec.at, {host[0], host[1], host[2]}});
                }
                if (ls && i < t.size()) t[i].line_start = true;
                if (!kept.empty()) i += flush_kept(i, false);
                continue;
            }
        }
        t[w++] = t[i++];
    }
    t.resize(w);
    strip_recs = nullptr;
}

ParseSetup parse_setup;
int target_vector_bytes = 16;
u64 target_isa_bits = target_is_x64 ? 1 : 0;
u64 (*target_attr_isa)(StringView) = nullptr;
void set_target_vector_bytes(int bytes) { target_vector_bytes = bytes; }

u32 Parser::read_of_line(u32 line) const {
    if (line >= diag_foreign_base) [[unlikely]]
        return parse_setup.foreign_reads ? line : 0;
    const auto& lr = *parse_setup.line_reads;
    auto it = std::ranges::upper_bound(lr, line, {}, &Pair<u32, u32>::first);
    return it == lr.begin() ? 0 : std::prev(it)->second;
}

bool Parser::reads_have(const Vec<u32>& reads, u32 read) const {
    if (read < diag_foreign_base) [[likely]]
        return std::ranges::binary_search(reads, read);
    const auto& fr = *parse_setup.foreign_reads;
    u32 first = 0;
    for (const auto& [b, at] : fr)
        if (b <= read) first = max(first, b);
    return any_of(fr, [&](const Pair<u32, u32>& e) {
        u32 r = e.first == first && e.second < read ? read_of_line(e.second) : 0;
        return r && reads_have(reads, r);
    });
}

bool Parser::unseen_exact(const void* p) const {
    auto it = tu_view_decls_.find(p);
    if (it == tu_view_decls_.end() || pos_ < tu_start_ || tu_count_ >= parse_setup.exact_reads->size()) return false;
    const Vec<u32>& reads = (*parse_setup.exact_reads)[tu_count_];
    return none_of(it->second, [&](Pair<u32, u32> e) {
        return e.first == tu_count_ || (e.second && reads_have(reads, e.second));
    });
}

bool Parser::ns_view_hides(u64 id) const {
    if (id < ns_view_seen_.size() && ns_view_seen_[id] == tu_count_ + 1) return false;
    if (view_hides(ns_view_key(id))) return true;
    if (pos_ >= tu_start_ && !class_inst_depth_ && !(fn_ && fn_->inst_depth)) {
        if (id >= ns_view_seen_.size()) ns_view_seen_.resize(nss_.size());
        ns_view_seen_[id] = u32(tu_count_ + 1);
    }
    return false;
}
bool Parser::fn_view_hides(Func* f) {
    if (f->view_exact) [[unlikely]]
        return pos_ < tu_start_ || class_inst_depth_ || (fn_ && fn_->inst_depth) ? f->exact_older : unseen_exact(f);
    if (pos_ < tu_start_ || class_inst_depth_ || (fn_ && fn_->inst_depth) || in_runtime()) return false;
    Vec<Pair<u32, u32>>& v = tu_view_decls_.find(f)->second;
    if (v.back().first == tu_count_) return false;
    if (view_hides(f)) return true;
    v.push_back({static_cast<u32>(tu_count_), 0});
    return false;
}
bool Parser::view_hides(const void* p, bool enums) const {
    if (pos_ < tu_start_ || class_inst_depth_ || (fn_ && fn_->inst_depth) || in_runtime() || !cxx()
        || tu_count_ >= parse_setup.unit_reads->size())
        return false;
    const auto& views = enums ? tu_view_enums_ : tu_view_decls_;
    auto it = views.find(p);
    if (it == views.end()) return false;
    const Vec<u32>& reads = (*parse_setup.unit_reads)[tu_count_];
    for (usize i = it->second.size(); i--;)
        if (auto [unit, read] = it->second[i]; unit == tu_count_ || (read && reads_have(reads, read)))
            return false;
    return true;
}

bool Parser::lang_at(usize pos) const {
    if (pos >= c_lib_begin_ && pos < c_lib_end_) return false;
    if (pos < user_start_ || pos >= user_end_) return lib_cxx_;
    auto it = std::upper_bound(unit_starts_.begin(), unit_starts_.end(), pos);
    usize k = usize(it - unit_starts_.begin());
    return (*unit_langs_)[k - 1];
}

void Parser::end_translation_unit() {
    auto constructed = [](Type* c) {
        bool any = false, used = false;
        for (Func* k : c->sd->methods)
            if (k->is_ctor) any = true, used |= k->body || k->referenced || k->queued;
        return !any || used;
    };
    drain_lazy();
    unit_weak_end();
    for (usize i = unit_member_defs_ ? 0 : poly_unit_start_; i < poly_classes_.size(); ++i)
        for (Func* m : poly_classes_[i]->sd->methods) {
            const TemplateDef* td = poly_classes_[i]->sd->tmpl;
            if (!m->is_virtual || m->body) continue;
            if (i >= poly_unit_start_ && m->lazy && (td ? constructed(poly_classes_[i]) : !m->runtime && in_tu_main(m->loc)))
                lazy_queue_.push_back(m);
            else if (td && !m->lazy && !m->queued && any_of(td->members, [&](const TemplateDef* d) {
                         return d->name == m->method && d->pos >= tu_start_;
                     }))
                lazy_queue_.push_back(m), unit_end_made_.insert(m);
        }
    drain_lazy();
    for (bool more = true; more;) {
        more = false;
        usize queued = lazy_queue_.size();
        for (; statics_unit_start_ < static_objs_.size(); ++statics_unit_start_)
            if (Func* d = full_dtor(static_objs_[statics_unit_start_].obj->ty->elem())) use(d);
        more = lazy_queue_.size() > queued;
        for (usize k = fid_unit_start_; k < func_by_id_.size(); ++k)
            if (Func* f = func_by_id_[k]; !f->body && !f->queued && f->lazy && !f->runtime)
                f->queued = more = true, lazy_queue_.push_back(f);
        if (more) drain_lazy();
    }
    fid_unit_start_ = func_by_id_.size();
    poly_unit_start_ = poly_classes_.size();
    unit_member_defs_ = false;
    define_decl_only_instances();
    if (!contracts_.empty()) check_undefined_contracts();
    finish_noproto_calls(false);
    bool group_end = unit_langs_ ? lang_at(pos_ - 1) != lang_at(pos_) || !lang_at(pos_ - 1) : !cxx();
    if (group_end) header_statics_.clear();
    else unit_header_statics();
    if (group_end) {
        tu_local_.insert(tu_local_.end(), group_local_.begin(), group_local_.end());
        tu_tags_.insert(tu_tags_.end(), group_tags_.begin(), group_tags_.end());
        group_local_.clear();
        group_tags_.clear();
    }
    forget_all_lookups();
    unit_usings_end();
    unit_funcs_end();
    for (auto& [sym, p] : tu_local_) {
        auto& st = table_[sym];
        for (usize i = st.size(); i-- > 0;)
            if (st[i].depth == 0 && st[i].p == p) {
                Func* kept = nullptr;
                bool fn = st[i].kind == EntryKind::Func;
                if (fn || st[i].kind == EntryKind::Template) {
                    Func** tail = &kept;
                    for (Func* f = fn ? static_cast<Func*>(p) : static_cast<TemplateDef*>(p)->plain; f; f = f->next_overload)
                        if (f->hidden_in || (fn && !(f->attrs & FnAttr::Internal) && !f->runtime))
                            *tail = f, tail = &f->next_overload;
                    *tail = nullptr;
                }
                if (kept) st[i].p = kept, st[i].kind = EntryKind::Func;
                else st.erase(st.begin() + i);
                break;
            }
    }
    undo_unit_edits(unit_undo_);
    if (group_end) undo_unit_edits(group_undo_);
    for (const HdrExtern& h : tu_hdr_externs_)
        if (!any_of(table_[h.sym], [&](const Entry& e) {
                return e.depth == 0 && e.kind == EntryKind::Var && e.ns == h.ns;
            }))
            outer_var(h.sym, h.ns, h.ty, h.tls, h.is_const, SrcLoc{}, true);
    tu_hdr_externs_.clear();
    for (auto& [key, t] : tu_tags_) {
        if (auto it = tags_.find(key); it != tags_.end() && it->second == t) tags_.erase(it);
        auto p = tu_tag_pos_.find(t);
        usize at = p != tu_tag_pos_.end() ? p->second : SIZE_MAX;
        auto [prev, fresh] = tu_prev_tags_.try_emplace(key, TuTag{t, at});
        if (!fresh && prev->second.t == t && prev->second.pos == SIZE_MAX) prev->second.pos = at;
        if (!group_tags_.empty()) tu_tag_pos_.erase(t);
    }
    if (group_tags_.empty()) tu_tag_pos_.clear();
    tu_local_.clear();
    tu_funcs_.clear();
    tu_tags_.clear();
    tu_distinct_tags_.clear();
    tu_distinct_typedefs_.clear();
    tu_unit_defs_.clear();
    for (auto& e : tu_enums_) {
        auto [prev, fresh] = tu_prev_enums_.try_emplace(e.key, TuTag{e.t, e.pos});
        if (!fresh && prev->second.t == e.t && prev->second.pos == SIZE_MAX) prev->second.pos = e.pos;
    }
    tu_enums_.clear();
    tu_unit_defs_built_ = false;
    ++tu_count_;
    tu_start_ = pos_;
    for (usize k = 1; k < nss_.size(); ++k)
        if (nss_[k].sym == 0 && (!nss_[k].header || group_end)) {
            nss_[k].sym =
                interner().intern("(tu" + std::to_string(tu_count_) + "-anonymous" + std::to_string(k) + ")");
            nss_[k].inl = false;
        }
    forget_all_lookups();
}

Func* Parser::mangled_func(StringView s) {
    usize i = 2, n = 0;
    for (; s.starts_with("_Z") && i < s.size() && s[i] >= '0' && s[i] <= '9'; ++i) n = n * 10 + usize(s[i] - '0');
    const Entry* e = n && i + n < s.size() ? lookup(interner().intern(s.substr(i, n))) : nullptr;
    for (Func* f = e && e->kind == EntryKind::Func ? static_cast<Func*>(e->p) : nullptr; f; f = f->next_overload) {
        String m;
        for (Type* p : f->ty->params) m += mangle(p);
        if ((m.empty() ? String("v") : m) == s.substr(i + n)) return f;
    }
    return nullptr;
}

void Parser::facts_of_defining_unit() {
    if (tu_facts_.empty()) return;
    UnorderedMap<Func*, TuFacts> own;
    for (const TuFacts& x : tu_facts_) {
        auto def = tu_defs_.find(x.f);
        if (def == tu_defs_.end()) continue;
        TuFacts& o = own.try_emplace(x.f, TuFacts{x.f, def->second.unit, 0, 0, 0}).first->second;
        bool seen = x.unit == o.unit
            || (x.read && parse_setup.exact_reads && o.unit < parse_setup.exact_reads->size()
                && reads_have((*parse_setup.exact_reads)[o.unit], x.read));
        if (seen) o.fn |= x.fn, o.nonnull |= x.nonnull;
    }
    for (const auto& [f, o] : own) {
        f->attrs &= u16(~(TuFacts::mask & ~o.fn));
        if (auto it = prog_.fn_nonnull.find(f); it != prog_.fn_nonnull.end()) it->second &= o.nonnull;
    }
}

void Parser::unit_weak_end() {
    auto labelled = [&](u32 t) -> Func* {
        for (const auto& [key, label] : lx_.asm_labels)
            if (const Entry* e = label == t ? lookup(u32(key >> 32)) : nullptr;
                e && e->kind == EntryKind::Func)
                return static_cast<Func*>(e->p);
        return nullptr;
    };
    for (auto [af, t] : alias_of_)
        if (Func* lf = lx_.asm_labels.empty() ? nullptr : labelled(t)) alias_to_.push_back({af, lf});
        else if (const Entry* te = lookup(t); te && te->kind == EntryKind::Func)
            alias_to_.push_back({af, static_cast<Func*>(te->p)});
        else if (Func* g = mangled_func(interner().name(t))) alias_to_.push_back({af, g});
    alias_of_.clear();
    for (auto& [e, loc, name] : tu_weak_later_)
        if (!weak_in_unit(e) && !diag_quiet()) {
            SrcLoc first = tu_defs_[const_cast<void*>(e)].loc;
            diag_note_at(first, "first defined in {}", diag_where(first));
            fatal(loc, "multiple definition of '{}'", name);
        }
    tu_weak_later_.clear();
}

void Parser::unit_usings_end() {
    auto own = [&](usize at) {
        return at > tu_start_ && in_tu_main(toks_[at - 1].loc()) && !in_group_header(toks_[at - 1].loc());
    };
    erase_if(using_std_at_, own);
    bool any = using_std_ && using_std_at_.empty();
    using_std_ = !using_std_at_.empty();
    for (NsInfo& n : nss_) {
        if (n.using_std_pos && n.using_std_pos != SIZE_MAX && own(n.using_std_pos)) n.using_std_pos = 0, any = true;
        for (usize i = n.usings.size(); i-- > 0;)
            if (own(n.using_pos[i])) {
                n.usings.erase(n.usings.begin() + i);
                n.using_pos.erase(n.using_pos.begin() + i);
                any = true;
            }
    }
    if (!any) return;
    user_using_pos_.push_back(pos_);
    note_lookup_change();
}

void Parser::undo_unit_edits(Vec<UnitUndo>& log) {
    if (log.empty()) return;
    note_lookup_change();
    for (usize k = log.size(); k-- > 0;) {
        const UnitUndo& u = log[k];
        switch (u.kind) {
        case UnitEdit::Entry:
        case UnitEdit::Var: {
            auto& st = table_[u.key];
            for (usize i = st.size(); i-- > 0;) {
                if (st[i].depth != 0 || st[i].ns != u.bits) continue;
                if (st[i].p == u.p) {
                    st.erase(st.begin() + i);
                    if (u.kind == UnitEdit::Var) unit_hidden_vars_[u.bits << 32 | u.key] = static_cast<Var*>(u.p);
                    break;
                }
                if (u.kind != UnitEdit::Entry || st[i].kind != EntryKind::Func) continue;
                Func* g = static_cast<Func*>(st[i].p);
                while (g->next_overload && g->next_overload != u.p) g = g->next_overload;
                if (g->next_overload) {
                    g->next_overload = nullptr;
                    break;
                }
            }
            break;
        }
        case UnitEdit::Chain: {
            auto* head = static_cast<TemplateDef*>(u.p);
            for (TemplateDef* x = head; x; x = x->next)
                if (x->next == reinterpret_cast<TemplateDef*>(u.bits)) {
                    x->next = nullptr;
                    break;
                }
            if (u.key) {
                Func* prev = nullptr;
                Func* f = head->plain;
                while (f && f->ns != head->ns) prev = f, f = f->next_overload;
                if (prev) prev->next_overload = nullptr;
                head->plain = f;
            }
            break;
        }
        case UnitEdit::Deleted:
            if (auto it = deleted_fns_.find(u.key); it != deleted_fns_.end()) {
                std::erase(it->second, static_cast<Func*>(u.p));
                if (it->second.empty()) deleted_fns_.erase(it);
            }
            break;
        case UnitEdit::Guide: static_cast<TemplateDef*>(u.p)->guides.erase_value(reinterpret_cast<TemplateDef*>(u.bits)); break;
        case UnitEdit::NsLibFunc: ns_lib_funcs_.erase(u.bits); break;
        case UnitEdit::NsUsedAt: ns_used_lib_at_.erase(u.bits); break;
        case UnitEdit::NsUsed: ns_used_lib_.erase(u.key); break;
        }
    }
    log.clear();
}

void Parser::unit_funcs_end() {
    if (!lx_.collect_uses.empty()) tu_main_funcs_.clear();
    for (auto& [sym, f] : tu_main_funcs_) {
        bool gone = (f->attrs & FnAttr::Internal) || (deleted_templates_ && deleted_specs_.contains(f));
        if ((!gone && (tu_hdr_redeclared_.contains(f) || f->extern_c || f->c_linkage)) || f->cls || f->runtime
            || f->inst_of || f->tmpl_inst)
            continue;
        auto& st = table_[sym];
        for (usize i = st.size(); i-- > 0;) {
            bool fn = st[i].kind == EntryKind::Func;
            if (st[i].depth != 0 || (!fn && (!gone || st[i].kind != EntryKind::Template))) continue;
            Func* head = fn ? static_cast<Func*>(st[i].p) : static_cast<TemplateDef*>(st[i].p)->plain;
            bool found = false, lib = false;
            for (Func* g = head; g; g = g->next_overload) found |= g == f, lib |= g->runtime;
            if (!found) continue;
            if (lib && !gone) break;
            if (head == f) head = f->next_overload;
            else
                for (Func* g = head; g; g = g->next_overload)
                    if (g->next_overload == f) {
                        g->next_overload = f->next_overload;
                        break;
                    }
            if (!fn) static_cast<TemplateDef*>(st[i].p)->plain = head;
            else if (head) st[i].p = head;
            else st.erase(st.begin() + i);
            f->next_overload = nullptr;
            if (!gone) unit_hidden_funcs_[sym].push_back(f);
            break;
        }
    }
    tu_main_funcs_.clear();
    tu_hdr_redeclared_.clear();
}

Func* Parser::unhide_func(u32 name, Type* ty, const ParamCv& pcv) {
    auto it = unit_hidden_funcs_.find(name);
    if (it == unit_hidden_funcs_.end()) return nullptr;
    for (usize i = 0; i < it->second.size(); ++i)
        if (Func* f = it->second[i]; f->ns == cur_ns_ && same_signature(f->ty, ty) && f->param_cv == pcv) {
            it->second.erase(it->second.begin() + i);
            return f;
        }
    return nullptr;
}

void Parser::unit_header_statics() {
    UnorderedMap<Var*, Var*> copies;
    for (auto& [sym, v] : header_statics_) {
        if (v->tls_dyn || !v->global || v->header_code_use) continue;
        auto& st = table_[sym];
        usize i = st.size();
        while (i > 0 && !(st[i - 1].depth == 0 && st[i - 1].p == v)) --i;
        if (i == 0) continue;
        Var* c = new_var(sym, v->ty);
        *c = *v;
        c->id = -1;
        c->referenced = c->addr_taken = false;
        prog_.globals.push_back(c);
        st[i - 1].p = c;
        copies[v] = c;
        v = c;
    }
    for (auto& [old, c] : copies)
        for (Var::Reloc& r : c->relocs)
            if (auto it = copies.find(r.target); it != copies.end()) r.target = it->second;
}

void Parser::c_names() {
    auto included = [&](const char* h) { return contains(lx_.includes, h); };
    bool c17 = c_before_c23, stdbool = included("stdbool.h");
    bool complex_kw = included("complex.h") || included("tgmath.h");
    bool tls_kw = !c17 || included("threads.h");
    u32 sym_complex = interner().intern("complex"), sym_complex_kw = interner().intern("_Complex"),
        sym_tls = interner().intern("thread_local"), sym_tls_kw = interner().intern("_Thread_local");
    u8 name[256] = {};
    for (Tok k : {Tok::KwClass, Tok::KwTemplate, Tok::KwTypename, Tok::KwUsing, Tok::KwNamespace, Tok::KwNoexcept})
        name[u8(k)] = 1;
    name[u8(Tok::KwNullptr)] = name[u8(Tok::KwConstexpr)] = c17;
    for (Tok k : {Tok::KwBool, Tok::KwTrue, Tok::KwFalse}) name[u8(k)] = c17 && !stdbool;
    for (usize i = user_start_; i < prog_end_; ++i) {
        Token& t = toks_[i];
        if (t.kind == Tok::Ident) {
            u32 to = t.sym == sym_complex && complex_kw ? sym_complex_kw : t.sym == sym_tls && tls_kw ? sym_tls_kw : 0;
            if (to && !(unit_langs_ && lang_at(i))) t.sym = to;
            continue;
        }
        if (!name[u8(t.kind)] || (unit_langs_ && lang_at(i))) continue;
        t.sym = u32(t.kind) - u32(Tok::KwInt);
        t.kind = Tok::Ident;
        t.suffix = 0;
    }
}

void Parser::set_lang(bool cxx) {
    prog_.cxx = cxx;
    if (c_view_ == !cxx) return;
    c_view_ = !cxx;
    forget_all_lookups();
    auto hide = [&](const Vec<Pair<u32, Entry>>& es) {
        for (auto& [sym, e] : es) {
            auto& st = table_[sym];
            for (usize i = st.size(); i-- > 0;)
                if (st[i].p == e.p && st[i].depth == 0 && st[i].kind == e.kind) {
                    st.erase(st.begin() + i);
                    break;
                }
        }
    };
    auto show = [&](const Vec<Pair<u32, Entry>>& es) {
        for (auto& [sym, e] : es) {
            auto& st = table_[sym];
            usize i = 0;
            while (i < st.size() && st[i].rt) ++i;
            st.insert(st.begin() + i, e);
        }
    };
    hide(cxx ? c_lib_entries_ : cxx_lib_entries_);
    show(cxx ? cxx_lib_entries_ : c_lib_entries_);
    for (auto& [key, t] : cxx_lib_tags_) {
        if (!cxx) {
            if (auto it = tags_.find(key); it != tags_.end() && it->second == t) tags_.erase(it);
        } else {
            if (Type*& slot = tags_[key]; !slot) slot = t;
        }
    }
}

Program parse(LexResult& lx, usize user_start, bool cxx) {
    Types::init();
    strip_attributes(lx, user_start, cxx);
    if (lx.plugin_attr_lists) plugin_attributes(lx, user_start);
    Program prog = skip_teardown ? (new Parser(lx, user_start, cxx))->run() : Parser(lx, user_start, cxx).run();
    diag_ctx = {};
    Types::struct_display = nullptr;
    Types::enum_display = nullptr;
    return prog;
}

bool Parser::link_earlier_unit_instance(Func* f) {
    auto key = [](Func* x) {
        for (const auto& [k, i] : x->inst_of->func_inst)
            if (i == x) return String(k);
        return String("?");
    };
    for (u32 i = u32(earlier_named_.size()); i < prog_.funcs.size(); ++i) {
        u32 n = prog_.funcs[i]->name;
        if (n >= last_named_.size()) last_named_.resize(max<usize>(n + 1, last_named_.size() * 2), UINT32_MAX);
        earlier_named_.push_back(exchange(last_named_[n], i));
    }
    Vec<Func*> named;
    for (u32 i = f->name < last_named_.size() ? last_named_[f->name] : UINT32_MAX; i != UINT32_MAX; i = earlier_named_[i])
        named.push_back(prog_.funcs[i]);
    if (named.empty()) return false;
    reverse(named);
    String sig = Types::signature(f), fk = key(f);
    for (Func* g : named)
        if (g != f && g->name == f->name && g->inst_of && g->inst_of != f->inst_of && g->body && !g->runtime
            && same_type(g->ty, f->ty) && Types::signature(g) == sig && key(g) == fk) {
            f->link = g;
            f->lazy = nullptr;
            use(g);
            return true;
        }
    return false;
}

void Parser::define_decl_only_instances() {
    if (!decl_only_members_.empty()) {
        Vec<Func*> members = std::move(decl_only_members_);
        decl_only_members_.clear();
        for (Func* f : members)
            if (!f->body && !f->lazy) parse_lazy(f);
        drain_lazy();
    }
    if (decl_only_insts_.empty()) return;
    Vec<Pair<Func*, LazyBody*>> pending = std::move(decl_only_insts_);
    decl_only_insts_.clear();
    for (auto [f, lazy] : pending) {
        if (f->body || f->lazy || f->link) continue;
        if (link_earlier_unit_instance(f)) continue;
        TemplateDef* td = f->inst_of;
        TemplateDef* sv_def = td->def;
        if (!td->def && !td->owner)
            if (const Entry* e = lookup_in(td->ns, td->name); e && e->kind == EntryKind::Template)
                for (int alike = 1; alike >= 0 && !td->def; --alike)
                    for (auto* t = static_cast<TemplateDef*>(e->p); t && !td->def; t = t->next)
                        if (t != td && t->params.size() == td->params.size() && t->sig_params == td->sig_params
                            && (!alike || t->sig_shape == td->sig_shape) && t->constraints() == td->constraints()
                            && t->ns == td->ns && !t->runtime && t->pos >= tu_start_)
                            td->def = t->def ? t->def : t->fwd_decl ? nullptr : t;
        f->lazy = lazy;
        attach_late_template_definition(f);
        td->def = sv_def;
        if (toks_[f->lazy->pos].kind == Tok::Semi) f->lazy = nullptr, decl_only_insts_.push_back({f, lazy});
        else parse_lazy(f);
    }
    drain_lazy();
}

}
