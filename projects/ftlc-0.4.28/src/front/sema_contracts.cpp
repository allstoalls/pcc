// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

u8 Parser::contracts() const {
    if (!lex_options.contracts || !cxx() || in_runtime()) return 0;
    return unit_contracts && tu_count_ < unit_contracts->size() ? (*unit_contracts)[tu_count_] : lex_options.contracts;
}

void Parser::contract_word(usize i, usize user_start) {
    if (toks_[i].sym == S_handle_contract_violation) return;
    contract_words_ = true;
    const Token& key = toks_[i - 1];
    if (toks_[i].sym == S_contract_assert && (lex_options.contracts || lex_options.cxx26)
        && (key.kind == Tok::KwStruct || key.kind == Tok::KwClass || key.kind == Tok::KwEnum
            || (key.kind == Tok::Ident && key.sym == S_union)))
        error(toks_[i].loc(), "'contract_assert' is a keyword and cannot be used as a name");
    static constexpr Tok calls[] = {Tok::Semi,  Tok::LBrace, Tok::RBrace, Tok::Dot,   Tok::Arrow,
                                    Tok::ColonColon, Tok::Assign, Tok::LParen, Tok::Comma, Tok::KwReturn};
    if (lex_options.contracts > ContractIgnore
        && (toks_[i].sym == S_contract_assert
            || (contract_token(i) && i > user_start && !contains(calls, toks_[i - 1].kind))))
        has_exc_ = true;
}

void Parser::declarator_contracts(Type* t, const u32* name, bool not_function) {
    if (contract_token(pos_) && !last_contracts_ && cxx() && t->kind == TypeKind::Func) contract_specs();
    if (name && *name == S_contract_assert && contracts()) fatal(peek().loc(), "'contract_assert' is a keyword and cannot be used as a name");
    if (last_contracts_ && (not_function || t->kind != TypeKind::Func))
        fatal(toks_[last_contracts_].loc(), "only a function's declaration can have contract specifiers");
}

void Parser::member_contracts(Func* f, const Vec<Var*>& params) {
    if (contract_at(0)) contract_specs();
    if (!last_contracts_) return;
    if (f->is_virtual) fatal(toks_[last_contracts_].loc(), "a virtual function cannot have contract specifiers");
    declare_contracts(f, last_contracts_, params, false);
}

void Parser::contract_specs() {
    if (!contracts()) fatal(peek().loc(), "contract assertions are a C++26 feature: compile with -std=c++26 or -fcontracts");
    last_contracts_ = pos_;
    while (contract_at(0)) next(), skip_parens();
}

Vec<Var*> Parser::written_params(const Vec<Var*>& params) const {
    Vec<Var*> r;
    for (Var* p : params)
        if (p->name != S_this && p->name != sym_ret_ && p->name != sym_closure_) r.push_back(p);
    return r;
}

bool Parser::same_contracts(const FuncContracts& a, const FuncContracts& b) const {
    auto index = [&](const FuncContracts& c, usize spec, usize at) -> usize {
        const u32 sym = toks_[at].sym;
        if (Tok before = toks_[at - 1].kind; before == Tok::Dot || before == Tok::Arrow || before == Tok::ColonColon) return 0;
        if (toks_[spec + 3].kind == Tok::Colon && toks_[spec + 2].kind == Tok::Ident && toks_[spec + 2].sym == sym) return 1;
        for (usize k = 0; k < c.params.size(); ++k)
            if (c.params[k]->name == sym) return 2 + k;
        for (usize k = 0; k < c.bindings.size(); ++k)
            if (c.bindings[k].first == sym) return 2 + c.params.size() + k;
        return 0;
    };
    usize i = a.at, j = b.at;
    for (; contract_token(i) && contract_token(j); ++i, ++j) {
        if (toks_[i].sym != toks_[j].sym) return false;
        for (usize si = i, sj = j, end = closer(i + 1); i < end; ++i, ++j) {
            const Token &x = toks_[i + 1], &y = toks_[j + 1];
            if (x.kind != y.kind) return false;
            if (x.kind == Tok::Ident) {
                usize n = index(a, si, i + 1);
                if (n != index(b, sj, j + 1) || (!n && x.sym != y.sym)) return false;
            } else if (spell_token(lx_, x) != spell_token(lx_, y)) {
                return false;
            }
        }
    }
    return !contract_token(i) && !contract_token(j);
}

bool Parser::redeclares(const Func* f, SrcLoc at) const {
    return !f->runtime && !tu_main_lines_ && !f->tmpl_inst && (f->loc.line != at.line || f->loc.col != at.col);
}

void Parser::declare_contracts(Func* f, usize at, const Vec<Var*>& params, bool redeclared, Vec<Pair<u32, TArg>> bindings) {
    last_contracts_ = 0;
    SrcLoc loc = toks_[at].loc();
    if (is(Tok::Assign) && (peek(1).kind == Tok::KwDefault || is_ident(S_delete, 1)))
        fatal(loc, "a {} function cannot have contract specifiers", is_ident(S_delete, 1) ? "deleted" : "defaulted");
    FuncContracts c{at, false, false, written_params(params), std::move(bindings)};
    const Type* rt = f->ty->base;
    bool deduced = is(Tok::Semi) && (rt == auto_ret_ || rt == auto_ref_ret_ || rt == decltype_auto_ret_);
    for (usize k = at; contract_token(k); k = closer(k + 1) + 1) {
        c.post |= toks_[k].sym == S_post;
        if (deduced && toks_[k].sym == S_post && toks_[k + 2].kind == Tok::Ident && toks_[k + 3].kind == Tok::Colon)
            fatal(toks_[k + 2].loc(), "a deduced result can be named only where the function is defined");
    }
    auto [it, fresh] = contracts_.try_emplace(f, c);
    if (fresh && !redeclared) return;
    c.checked = it->second.checked;
    if (!fresh && same_contracts(it->second, c)) return void(it->second = std::move(c));
    diag_secondary(fresh ? f->loc : toks_[it->second.at].loc(), 0, "first declared here");
    fatal_printf(loc, fresh ? "a redeclaration of '%s' cannot add contract specifiers"
                     : "the contract specifiers of '%s' differ from its first declaration's", signature(f).c_str());
}

String Parser::contract_text(usize from, usize to) const {
    String out;
    usize prev = 0;
    bool written = false;
    for (usize k = from; k < to; ++k) {
        const Token &t = toks_[k], &p = toks_[k - 1];
        String s = spell_token(lx_, t), own = diag_source_text(t.loc(), t.loc());
        bool here = own == s || (!own.empty() && (own[0] == '.' || (own[0] >= '0' && own[0] <= '9')) && s.starts_with(own));
        if (k > from) {
            String gap = t.line == p.line && t.loc().col > p.loc().col ? diag_source_text(p.loc(), t.loc()) : String();
            if (t.line != p.line) out += " ";
            else if (gap.size() < prev + own.size()) out += t.space ? " " : "";
            else if (here && written) out += gap.substr(prev, gap.size() - prev - own.size());
            else if (gap.size() > own.size() && gap[gap.size() - own.size() - 1] == ' ') out += " ";
        }
        out += s;
        written = here, prev = here ? s.size() : own.size();
    }
    return out;
}

void Parser::contract_const(Expr* e) const {
    usize k = pos_ - 1;
    while (toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon) --k;
    bool declared = toks_[pos_].kind == Tok::RParen && toks_[k].kind == Tok::LParen && toks_[k - 1].sym == S_decltype
        && toks_[k - 1].kind == Tok::Ident;
    if (e->ty->kind != TypeKind::Func && !declared) e->ty = Types::qual(e->ty, e->ty->cv | Type::cv_const);
}

Expr* Parser::contract_var(Var* v, SrcLoc loc) {
    Expr* r = use_var(v, loc);
    const Entry* e = lookup(v->name);
    if (e && e->p == v && e->depth > contract_->depth) return r;
    if (const Func* f = contract_->fn; contract_->post && f == fn_ && v->name != S_this && !unevaluated() && !in_requires_)
        if (usize k = find(f->params, v) - f->params.begin(); k < f->params.size()) {
            auto by_value = [&](const Var* p) {
                return (p->ty->kind != TypeKind::Ref || p->ty->copy_in) && !(p->cv & Var::obj_const) && !p->is_const;
            };
            const Vec<Var*>& declared = contracts_.at(f).params;
            usize hidden = f->params.size() - written_params(f->params).size();
            if (by_value(v) || (k >= hidden && k - hidden < declared.size() && by_value(declared[k - hidden])))
                fatal(loc, "parameter '{}' must be const to be used in a postcondition", String(interner().name(v->name)));
        }
    if (fn_ != contract_->fn && !lambdas_.empty() && lambdas_.back()->fn == fn_)
        for (const LambdaCtx::Cap& cap : lambdas_.back()->caps)
            if (cap.var == v && !cap.by_ref) return r;
    contract_const(r);
    return r;
}

void Parser::contract_result() {
    SrcLoc loc = peek().loc();
    u32 name = next().sym;
    next();
    Type* rt = fn_->ty->base;
    if (rt->kind == TypeKind::Void) fatal(loc, "a function returning 'void' has no result to name");
    if (any_of(contracts_.at(fn_).params, [&](const Var* p) { return p->name == name; }))
        fatal(loc, "the result name '{}' is already the name of a parameter", String(interner().name(name)));
    Var* r = post_exit_->result;
    if (ret_slot_) {
        r = new_temp(rt, loc);
        r->at_ptr = ret_slot_, r->no_dtor = true;
    } else {
        r->is_temp = false;
        r->ty = rt;
    }
    declare(name, EntryKind::Var, r, 0, loc);
}

bool Parser::has_exc_check(const Expr* e) {
    if (!e) return false;
    if ((e->kind == ExprKind::Call && e->b) || e->body_stmt()) return true;
    return has_exc_check(e->a) || has_exc_check(e->b) || has_exc_check(e->third())
        || any_of(e->cargs(), has_exc_check);
}

Stmt* Parser::contract_check(ContractKind kind, usize at) {
    SrcLoc loc = toks_[at].loc();
    usize end = closer(at + 1);
    u8 sem = contracts();
    pos_ = at + 2;
    push_scope();
    if (kind == ContractKind::Post && is(Tok::Ident) && peek(1).kind == Tok::Colon) contract_result();
    const ContractScope here{pos_, end, fn_, depth(), kind == ContractKind::Post,
        (kind == ContractKind::Pre && fn_->is_ctor) || (kind == ContractKind::Post && fn_->cls && fn_->method == S_dtor),
        this_var_ && this_var_->ty->kind == TypeKind::Ptr && ((this_var_->cv & Var::pointee_const) || (this_var_->ty->base->cv & Type::cv_const))};
    Override scope(contract_, &here);
    usize first = pos_, mark = temps_.size();
    Expr* c;
    {
        Var none, *self = this_var_ && this_var_->ty->kind == TypeKind::Ptr ? this_var_ : &none;
        Override self_ty(self->ty, self == &none ? nullptr : ptr(Types::qual(self->ty->base, self->ty->base->cv | Type::cv_const)));
        Override self_cv(self->cv, u8(self->cv | Var::pointee_const));
        Override boundary(exc_boundary_, live_.size());
        c = cond_temps(mark, condition(conditional()));
    }
    if (pos_ != end) fatal(peek().loc(), "expected ')' after the predicate");
    ++pos_;
    pop_scope();
    auto branch = [&](Expr* e, Stmt* then) {
        Stmt* s = mk_stmt(StmtKind::If, loc);
        s->expr = e, s->body = then;
        return s;
    };
    if (sem == ContractIgnore) return branch(int_lit(0, int_type, loc), expr_stmt(cast(c, void_type), loc));
    auto violation = [&](int mode) {
        Stmt* b = mk_stmt(StmtKind::Block, loc);
        if (sem != ContractQuickEnforce) {
            String file;
            u32 line = presumed_line_file(loc, &file);
            b->list().push_back(expr_stmt(rt_call(HookId::rt_contract_violation,
                {str_literal(contract_text(first, end), loc), str_literal(file, loc), str_literal(pretty_name(fn_), loc),
                 int_lit(line, int_type, loc), int_lit(loc.col, int_type, loc),
                 int_lit(int(kind) | sem << 4 | mode << 8, int_type, loc)}, loc), loc));
        }
        if (sem != ContractObserve) b->list().push_back(expr_stmt(rt_call(HookId::rt_contract_stop, {}, loc), loc));
        return b;
    };
    if (!has_exc_check(c)) return branch(un(ExprKind::LogNot, cmp_type(), c), violation(1));
    Var* holds = new_temp(int_type, loc);
    auto set = [&](Expr* e) { return expr_stmt(assign(var_ref(holds, loc), cast(e, int_type)), loc); };
    TryParts parts{set(cast(c, bool_type)), [&] { return block_of({violation(2), set(int_lit(1, int_type, loc))}, loc); }};
    Stmt* t = try_stmt(loc, nullptr, false, &parts);
    return block_of({t, branch(un(ExprKind::LogNot, cmp_type(), var_ref(holds, loc)), violation(1))}, loc);
}

static bool names_function(const Entry& e) {
    if (e.kind != EntryKind::Template) return e.kind == EntryKind::Func;
    const TemplateDef* t = static_cast<TemplateDef*>(e.p);
    return !t->is_class && !t->is_var;
}

void Parser::contract_checks(ContractKind kind, Vec<Stmt*>& out) {
    const FuncContracts* declared = contracts_of(fn_);
    if (!declared) return;
    const FuncContracts c = *declared;
    Override at(pos_, c.at);
    usize hidden = hidden_entries_.size();
    Vec<Var*> own = written_params(fn_->params);
    push_scope();
    if (!c.bindings.empty()) bind_template_params(c.bindings);
    for (usize k = 0; k < own.size() && k < c.params.size(); ++k)
        if (own[k]->name && own[k]->name != c.params[k]->name) hide_entry(own[k]->name, own[k]);
    for (usize k = 0; k < own.size() && k < c.params.size(); ++k)
        if (const Var* p = c.params[k]; p->name && own[k]->name != p->name) declare(p->name, EntryKind::Var, own[k], 0, p->loc);
    const u32 seen = seq_at(c.at);
    const bool inst = fn_->tmpl_inst || (fn_->cls && fn_->cls->sd->tmpl);
    for (usize k = c.at, end = c.at; seen < decl_seq_ && (k < end || contract_token(k)); ++k) {
        if (k >= end) end = closer(k + 1) + 1;
        else if (toks_[k].kind == Tok::Ident)
            for (const Entry& e : Vec<Entry>(table_[toks_[k].sym]))
                if (e.depth == 0 && e.seq > seen && !e.member && !(inst && names_function(e))) hide_entry(toks_[k].sym, e.p);
    }
    for (usize k = c.at; contract_token(k); k = closer(k + 1) + 1) {
        if ((toks_[k].sym == S_post) != (kind == ContractKind::Post)) continue;
        pos_ = k;
        if (recoverable()) guarded_statement(out, true);
        else out.push_back(contract_check(kind, k));
    }
    pop_scope();
    unhide_entries(hidden);
}

void Parser::return_to_post(Stmt* s, Stmt*& value_stmt) {
    if (s->expr) {
        if (!post_exit_->result) post_exit_->result = new_temp(s->expr->ty, s->loc);
        value_stmt = expr_stmt(assign(var_node(post_exit_->result, s->expr->ty, s->loc), s->expr), s->loc);
        s->expr = nullptr;
    }
    s->kind = StmtKind::Goto;
    s->label = post_exit_->label;
    ++post_exit_->jumps;
}

void Parser::drop_last_jump(Stmt* s, PostExit& x) {
    if (!s) return;
    if (s->kind == StmtKind::Goto && s->label == x.label) {
        s->kind = StmtKind::Empty;
        --x.jumps;
    } else if (s->kind == StmtKind::Block && !s->list().empty()) {
        drop_last_jump(s->list().back(), x);
    } else if (s->kind == StmtKind::If) {
        drop_last_jump(s->body, x), drop_last_jump(s->els, x);
    }
}

void Parser::contract_exit(PostExit& x, Vec<Stmt*>& list, SrcLoc loc) {
    Type*& rt = fn_->ty->base;
    if (rt == auto_ret_ || rt == auto_ref_ret_ || rt == decltype_auto_ret_) rt = void_type;
    if (!list.empty()) drop_last_jump(list.back(), x);
    if (x.jumps) {
        Stmt* l = mk_stmt(StmtKind::Label, loc);
        l->label = x.label;
        list.push_back(l);
    }
    bool value = rt->kind != TypeKind::Void && !ret_slot_;
    Type* held = rt->kind == TypeKind::Ref ? ptr(rt->base) : rt;
    if (value && !x.result) x.result = new_temp(held, loc);
    contract_checks(ContractKind::Post, list);
    Stmt* r = mk_stmt(StmtKind::Return, loc);
    if (value) r->expr = var_node(x.result, held, loc);
    list.push_back(r);
}

Parser::ContractBody* Parser::contract_body_begin() {
    const FuncContracts& c = *contracts_of(fn_);
    auto* cb = arena().make<ContractBody>(ContractBody{post_exit_for(fn_), {}, peek().loc(), post_exit_});
    if (!fn_->is_ctor) contract_checks(ContractKind::Pre, cb->list);
    if (c.post && fn_->method != S_dtor) post_exit_ = &cb->exit;
    if (post_exit_ == &cb->exit && !fn_->cls && !fn_->ns && interner().name(fn_->name) == "main") {
        cb->exit.result = new_temp(int_type, cb->loc);
        Expr* zero = assign(var_ref(cb->exit.result, cb->loc), int_lit(0, int_type, cb->loc));
        cb->list.push_back(expr_stmt(zero, cb->loc));
    }
    return cb;
}

Parser::ContractBody* Parser::post_exit_begin(Func* f) {
    auto* cb = arena().make<ContractBody>(ContractBody{post_exit_for(f), {}, {}, post_exit_});
    post_exit_ = &cb->exit;
    return cb;
}

Stmt* Parser::contract_body_end(ContractBody* cb, Stmt* b) {
    cb->list.push_back(b);
    if (post_exit_ == &cb->exit) contract_exit(cb->exit, cb->list, cb->loc);
    post_exit_ = cb->outer;
    Stmt* s = mk_stmt(StmtKind::Block, cb->loc);
    s->list() = std::move(cb->list);
    return s;
}

void Parser::check_undefined_contracts() {
    Vec<Pair<const Func*, usize>> todo;
    for (auto& [f, c] : contracts_)
        if (!exchange(c.checked, true) && !f->body && !f->lazy && !f->link && !f->tmpl_inst && !(f->cls && f->cls->sd->tmpl))
            todo.push_back({f, c.at});
    std::ranges::sort(todo, {}, &Pair<const Func*, usize>::second);
    for (auto [f, at] : todo) {
        Func* g = arena().make<Func>(*f);
        contracts_[g] = contracts_.at(f);
        SavedState s = save();
        PostExit x = post_exit_for(g);
        Override exit(post_exit_, &x);
        pos_ = at, cur_ns_ = f->ns, cur_class_ = f->cls, this_var_ = nullptr;
        Vec<Var*> params = contracts_.at(f).params;
        add_hidden_params(params, f->cls && !f->is_static ? f->cls : nullptr, f->ty->base);
        Func* labels = enter_body(g, params);
        if (f->cls) enter_class_scope(f->cls);
        declare_params(g, params);
        if (f->cls && !f->is_static) this_var_ = params[f->hidden - 1];
        Vec<Stmt*> out;
        contract_checks(ContractKind::Pre, out);
        contract_exit(x, out, toks_[at].loc());
        pop_scope();
        label_fn_ = labels;
        restore(s);
    }
}

}
}
