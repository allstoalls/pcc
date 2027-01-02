// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

void Parser::note_unused_candidate(Var* v, usize from) {
    if (!fn_ || in_runtime() || soft_depth > 0 || !v->name) return;
    StringView n = interner().name(v->name);
    if (n.empty() || n[0] == '_') return;
    for (usize k = pos_ > 2 ? pos_ - 2 : 0; knr_float_ && k < pos_ + 3 && k < toks_.size(); ++k)
        if (toks_[k].kind == Tok::Ident && interner().name(toks_[k].sym).starts_with("__knr_")
            && interner().name(toks_[k].sym).substr(6) == n)
            return;
    v->unused_cand = true;
    unused_cands_.push_back({v, fn_, pos_, from});
}

void Parser::check_assign_in_condition() {
    if (in_runtime() || soft_depth > 0 || !is(Tok::LParen)) return;
    usize seg_start = pos_ + 1, end = SIZE_MAX;
    for (usize i = pos_ + 1;; ++i) {
        Tok k = toks_[i].kind;
        if (k == Tok::RParen || k == Tok::Eof) break;
        if (opens(k)) {
            i = closer(i);
            if (toks_[i].kind == Tok::Eof) break;
        } else if (k == Tok::Semi || k == Tok::Comma) {
            seg_start = i + 1;
        } else if (k == Tok::Assign) {
            bool init = false;
            if (end == SIZE_MAX) end = closer(pos_);
            for (usize q = i + 1; q < end && !init; ++q) {
                Tok kq = toks_[q].kind;
                if (opens(kq)) q = closer(q);
                else init = kq == Tok::Semi || kq == Tok::Comma;
            }
            if (init) continue;
            usize j = seg_start;
            if (toks_[j].kind != Tok::Ident) return;
            const Entry* e = lookup(toks_[j].sym);
            if (!e || e->kind != EntryKind::Var) return;
            ++j;
            while (j < i) {
                Tok t = toks_[j].kind;
                if ((t == Tok::Dot || t == Tok::Arrow) && toks_[j + 1].kind == Tok::Ident) {
                    j += 2;
                } else if (t == Tok::LBrack) {
                    j = min(closer(j), i) + 1;
                } else {
                    return;
                }
            }
            if (j != i) return;
            diag_label("this assigns");
            diag_help("to compare, use '=='; if the assignment is intended, wrap it in parentheses");
            diag_fix_replace(toks_[i].loc(), 1, "==");
            diag_fix_suggest_only();
            warning(Warn::Parentheses, toks_[i].loc(), "assignment used as a condition");
            return;
        }
    }
}

usize Parser::stmt_span_len(usize from) const {
    const Token& t0 = toks_[from];
    int d = 0;
    for (usize i = from; i < toks_.size() && toks_[i].line == t0.line && toks_[i].kind != Tok::Eof; ++i) {
        Tok k = toks_[i].kind;
        d += k == Tok::LParen || k == Tok::LBrack || k == Tok::LBrace ? 1 : 0;
        if (k == Tok::RParen || k == Tok::RBrack || k == Tok::RBrace) --d;
        if (d < 0) break;
        if (k == Tok::Semi && d == 0) return toks_[i].col >= t0.col ? toks_[i].col - t0.col + 1 : 0;
    }
    return 0;
}

void Parser::check_unreachable_after(usize at) {
    if (in_runtime() || soft_depth > 0 || at >= toks_.size() || pos_ >= toks_.size()) return;
    for (int guard = 0; guard < 16 && at < pos_; ++guard) {
        Tok k0 = toks_[at].kind;
        if (k0 == Tok::KwCase || k0 == Tok::KwDefault) {
            usize j = at;
            while (j < pos_ && toks_[j].kind != Tok::Colon) ++j;
            at = j + 1;
        } else if (k0 == Tok::Ident && toks_[at + 1].kind == Tok::Colon) {
            at += 2;
        } else {
            break;
        }
    }
    if (at >= pos_) return;
    const Token& t = toks_[at];
    Tok k = t.kind;
    bool is_throw = k == Tok::Ident && t.sym == S_throw;
    if (k != Tok::KwReturn && k != Tok::KwBreak && k != Tok::KwContinue && k != Tok::KwGoto && !is_throw) return;
    if (k == Tok::KwGoto && toks_[at + 1].kind == Tok::Star) return;
    if (macro_start_at(t.loc())) return;
    usize n = pos_;
    auto mark = [&](const Token& m) {
        return m.kind == Tok::Ident && (m.sym == sym_likely_mark_ || m.sym == sym_unlikely_mark_);
    };
    while (n < toks_.size() && (toks_[n].kind == Tok::Semi || mark(toks_[n]))) ++n;
    const Token& nx = toks_[n];
    Tok nk = nx.kind;
    if (nk == Tok::RBrace || nk == Tok::LBrace || nk == Tok::Eof || nk == Tok::KwCase || nk == Tok::KwDefault || nk == Tok::Hash) return;
    if (nk == Tok::Ident && toks_[n + 1].kind == Tok::Colon) return;
    if (nk == Tok::KwBreak && k != Tok::KwBreak) return;
    if (nk == Tok::KwReturn && fn_ && fn_->ty
        && (fn_->ty->base == auto_ret_ || fn_->ty->base == auto_ref_ret_ || fn_->ty->base == decltype_auto_ret_))
        return;
    if (nk == Tok::Ident) {
        StringView w = interner().name(nx.sym);
        if (w.find("unreachable") != StringView::npos || w.find("UNREACHABLE") != StringView::npos) return;
    }
    if (!nx.line || !t.line || nx.line < t.line) return;
    if (nk == Tok::KwFor || nk == Tok::KwWhile || nk == Tok::KwDo || nk == Tok::KwIf || nk == Tok::KwSwitch) {
        usize j = n + 1;
        if (nk != Tok::KwDo) j = top_next(j);
        for (int d = 0; j + 1 < toks_.size() && toks_[j].kind != Tok::Eof; ++j) {
            Tok q = toks_[j].kind, p = toks_[j - 1].kind;
            d += nesting(q);
            if (d < 0 || (d == 0 && (q == Tok::Semi || q == Tok::RBrace))) break;
            if (q == Tok::KwCase || q == Tok::KwDefault
                || (q == Tok::Ident && toks_[j + 1].kind == Tok::Colon
                    && (p == Tok::Semi || p == Tok::LBrace || p == Tok::RBrace || p == Tok::Colon || p == Tok::KwElse)))
                return;
        }
    }
    usize len = stmt_span_len(n);
    diag_span(nx.loc(), u32(len));
    StringView kw = is_throw ? StringView("throw") : StringView(k == Tok::KwReturn ? "return" : k == Tok::KwBreak ? "break" : k == Tok::KwContinue ? "continue" : "goto");
    diag_secondary(t.loc(), 0, "it follows this '{}'", kw);
    warning(Warn::UnreachableCode, nx.loc(), "code will never be executed");
}

bool Parser::may_not_return(const Expr* e) const {
    if (!e) return false;
    if (e->kind == ExprKind::Call) {
        if (!e->fn) return true;
        if (!e->fn->runtime) {
            if ((e->fn->attrs & FnAttr::NoReturn) || e->fn == throw_point_ || e->fn->is_ctor) return true;
        } else {
            StringView n = interner().name(e->fn->name);
            static const char* const no_return[] = {"exit", "abort", "terminate", "throw", "unreachable", "assert",
                "fail", "longjmp", "trap", "panic", "Exit", nullptr};
            for (const char* const* w = no_return; *w; ++w)
                if (n.find(*w) != StringView::npos) return true;
        }
    }
    if (e->kind == ExprKind::Syscall) return true;
    if (may_not_return(e->a) || may_not_return(e->b) || may_not_return(e->third())) return true;
    return any_of(e->args(), [&](const Expr* a) { return may_not_return(a); });
}

bool Parser::jumps_out(const Stmt* s, bool brk, bool cont) const {
    if (!s) return false;
    switch (s->kind) {
        case StmtKind::Break: return brk;
        case StmtKind::Continue: return cont;
        case StmtKind::While:
        case StmtKind::DoWhile:
        case StmtKind::For: return false;
        case StmtKind::Switch: return cont && jumps_out(s->body, false, cont);
        case StmtKind::If:
            if (s->expr && s->expr->kind == ExprKind::Int)
                return jumps_out(s->expr->ival ? s->body : s->els, brk, cont);
            return jumps_out(s->body, brk, cont) || jumps_out(s->els, brk, cont);
        case StmtKind::Block: {
            bool reach = true;
            for (const Stmt* x : s->list()) {
                bool label = x && (x->kind == StmtKind::Label || x->kind == StmtKind::Case);
                if (!reach && !label) continue;
                if (jumps_out(x, brk, cont)) return true;
                if (x != s->list().back()) reach = falls_through(label ? x->body : x);
            }
            return false;
        }
        default:
            for (const Stmt* x : s->list())
                if (jumps_out(x, brk, cont)) return true;
            return jumps_out(s->body, brk, cont);
    }
}

bool Parser::falls_through(const Stmt* s) const {
    if (!s) return true;
    switch (s->kind) {
        case StmtKind::Empty: return true;
        case StmtKind::Expr:
        case StmtKind::Decl: return !may_not_return(s->expr);
        case StmtKind::Block: {
            auto stops = [](const Stmt* x) { return !x || (x->kind >= StmtKind::Return && x->kind != StmtKind::Empty); };
            const Vec<Stmt*>& l = s->list();
            usize k = l.size();
            while (k > 0 && l[k - 1] && l[k - 1]->kind == StmtKind::Expr) --k;
            if (k > 0 && (stops(l[k - 1]) || (l[k - 1]->kind == StmtKind::Block && any_of(l[k - 1]->list(), stops))))
                return false;
            for (usize i = l.size(); i-- > 0;)
                if (stops(l[i]) || !falls_through(l[i])) return false;
            return true;
        }
        case StmtKind::If:
            if (may_not_return(s->expr)) return false;
            if (s->expr && s->expr->kind == ExprKind::Int) return falls_through(s->expr->ival ? s->body : s->els);
            return !s->els || falls_through(s->body) || falls_through(s->els);
        case StmtKind::While:
        case StmtKind::For:
            if (s->init && !falls_through(s->init)) return false;
            if (!s->expr || (s->expr->kind == ExprKind::Int && s->expr->ival)) return jumps_out(s->body, true, false);
            return !may_not_return(s->expr);
        case StmtKind::DoWhile: {
            const Expr* c = s->expr;
            bool can_end = c && !(c->kind == ExprKind::Int && c->ival) && c->kind != ExprKind::StmtExpr
                && !may_not_return(c);
            return (can_end && falls_through(s->body)) || jumps_out(s->body, true, can_end);
        }
        default: return false;
    }
}

void Parser::seen_names(const Vec<u32>& names, usize from, usize end) {
    for (u32 n : names) {
        if (name_seen_.size() <= n) name_seen_.resize(n + 1, {SIZE_MAX, SIZE_MAX});
        name_seen_[n] = {name_unseen, name_unseen};
    }
    for (usize k = from; k < end; ++k)
        if (u32 s = toks_[k].sym; toks_[k].kind == Tok::Ident && s < name_seen_.size() && name_seen_[s].first != SIZE_MAX) {
            auto& [first, last] = name_seen_[s];
            if (first == name_unseen) first = k;
            last = k;
        }
}

void Parser::finish_function_warnings(Func* f, Stmt* body, usize body_start, int errors_before) {
    if (soft_depth > 0) return;
    if (!self_called_.empty() && body && diag_error_events() == errors_before) check_infinite_recursion(f, body);
    if (!uninit_cands_.empty()) check_uninitialized(f, diag_error_events() == errors_before ? body : nullptr);
    if (w_thread_ && diag_error_events() == errors_before && !f->locals.empty()) check_joinable_threads(f, body_start);
    if (!move_cands_.empty()) check_moves(f);
    if (!view_cands_.empty()) check_views(f, body_start);
    if (diag_error_events() != errors_before) {
        usize w = 0;
        for (usize i = 0; i < unused_cands_.size(); ++i)
            if (unused_cands_[i].owner != f) unused_cands_[w++] = unused_cands_[i];
        unused_cands_.resize(w);
        return;
    }
    if (!unused_cands_.empty()) {
        usize lo = SIZE_MAX, end = min(pos_, toks_.size());
        auto named_later = [&](const UnusedCand& c) {
            usize k = c.v->dflt_pos;
            return c.v->cleanup()
                || (k >= c.pos && k < end && toks_[k].kind == Tok::Ident && toks_[k].sym == c.v->name);
        };
        Vec<u32> names;
        for (const UnusedCand& c : unused_cands_)
            if (c.owner == f && !named_later(c)) lo = min(lo, c.pos), names.push_back(c.v->name);
        seen_names(names, lo, end);
        usize w = 0;
        for (usize i = 0; i < unused_cands_.size(); ++i) {
            UnusedCand c = unused_cands_[i];
            if (c.owner != f) {
                unused_cands_[w++] = c;
                continue;
            }
            if (named_later(c)) continue;
            usize last = name_seen_[c.v->name].second;
            bool used = last != name_unseen && last >= c.pos;
            if (!used && cxx())
                for (usize j = c.pos; j-- > 1 && j + 64 > c.pos;)
                    if (toks_[j].sym == c.v->name && toks_[j].kind == Tok::Ident && toks_[j].line == c.v->loc.line
                        && toks_[j].col == c.v->loc.col) {
                        Token p = toks_[j - 1];
                        used = p.kind == Tok::Ident && interner().name(p.sym).ends_with("streampos");
                        break;
                    }
            auto marked = [&](const char* a) {
                if (diag_source_line_has(c.v->loc.line, a)) return true;
                if (c.from == 0 || c.from >= toks_.size()) return false;
                const Token &prev = toks_[c.from - 1], &first = toks_[c.from];
                return prev.line < first.line && diag_source_between_has(prev.line, prev.col + 1, first.line, first.col, a);
            };
            if (!used && !marked("maybe_unused") && !marked("(unused")) {
                StringView n = interner().name(c.v->name);
                warning(Warn::UnusedVariable, c.v->loc, "unused variable '{}'", n);
            }
        }
        for (u32 n : names) name_seen_[n] = {SIZE_MAX, SIZE_MAX};
        unused_cands_.resize(w);
    }
    bool unused_params = warn_on(Warn::UnusedParameter) && !f->runtime && !f->cls && !f->lazy && f->loc.line;
    bool value_params = warn_on(Warn::Perf) && !f->runtime && !f->cls && !f->lazy && !f->inst_depth && f->loc.line;
    usize name_at = SIZE_MAX;
    if (unused_params || value_params) {
        u32 bare = f->name;
        if (StringView n = interner().name(bare); n.rfind("::") != StringView::npos)
            bare = interner().intern(n.substr(n.rfind("::") + 2));
        for (usize k = body_start; k-- > 0 && k + 4096 > body_start;)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == bare
                && (toks_[k + 1].kind == Tok::LParen
                    || (toks_[k].line == f->loc.line && toks_[k].col == f->loc.col))) {
                name_at = k;
                break;
            }
    }
    if (unused_params) {
        Vec<u32> names;
        for (usize i = f->hidden; name_at != SIZE_MAX && i < f->params.size(); ++i) {
            Var* p = f->params[i];
            if (!p || !p->name || p == f->va || p->name == sym_ret_ || p->name == S_this) continue;
            StringView n = interner().name(p->name);
            if (n.empty() || n[0] == '_' || n.find('#') != StringView::npos) continue;
            if (!contains(names, p->name)) names.push_back(p->name);
        }
        seen_names(names, name_at, min(pos_, toks_.size()));
        for (u32 name : names) {
            auto [decl, last] = exchange(name_seen_[name], {SIZE_MAX, SIZE_MAX});
            if (decl == name_unseen || last != decl || diag_source_attr_before(toks_[decl].line, toks_[decl].col, "maybe_unused")
                || diag_source_attr_before(toks_[decl].line, toks_[decl].col, "unused)"))
                continue;
            StringView n = interner().name(name);
            warning(Warn::UnusedParameter, toks_[decl].loc(), "unused parameter '{}'", n);
        }
    }
    if (value_params && name_at != SIZE_MAX) check_value_params(f, name_at);
    Type* rt = f->ty ? f->ty->base : nullptr;
    if (!warn_on(Warn::ReturnType) || !rt || rt->kind == TypeKind::Void || rt == auto_ret_ || rt == auto_ref_ret_
        || rt == decltype_auto_ret_ || f->is_ctor || f->runtime || !body)
        return;
    StringView n = interner().name(f->name);
    if (n == "main" || n.find('<') != StringView::npos || n.find("operator") != StringView::npos
        || n.find("lambda") != StringView::npos || n.starts_with("__"))
        return;
    if (!falls_through(body)) return;
    SrcLoc end = pos_ > 0 ? toks_[pos_ - 1].loc() : f->loc;
    diag_label("control can reach the end without a return");
    warning(
        Warn::ReturnType, end, "non-void function '{}' does not return a value on every path", n);
}

usize Parser::decl_token(const Var* v) const {
    if (!v || !v->name) return SIZE_MAX;
    for (usize j = min(pos_, toks_.size() - 1); j-- > 1 && j + 8192 > pos_;)
        if (toks_[j].kind == Tok::Ident && toks_[j].sym == v->name) {
            if (toks_[j].line == v->loc.line && toks_[j].col == v->loc.col) return j;
            Tok p = toks_[j - 1].kind, n = toks_[j + 1].kind;
            bool decl_prev = p == Tok::Ident || (p >= Tok::KwInt && p <= Tok::KwSigned) || p == Tok::Amp;
            if (p == Tok::Ident) {
                StringView w = interner().name(toks_[j - 1].sym);
                if (w == "throw" || w == "co_return" || w == "co_yield" || w == "co_await" || w == "delete") continue;
                if (const Entry* e = lookup(toks_[j - 1].sym); e && e->kind == EntryKind::Var) continue;
            }
            if (p == Tok::Amp && toks_[j - 2].kind == Tok::Ident)
                if (const Entry* e = lookup(toks_[j - 2].sym); e && e->kind == EntryKind::Var) continue;
            if (decl_prev && (n == Tok::Comma || n == Tok::RParen || n == Tok::Assign || n == Tok::Semi)) return j;
        }
    return SIZE_MAX;
}

bool Parser::user_signed(const Expr* e, int depth) const {
    while (e && e->kind == ExprKind::Cast && e->a && e->a->ty && e->a->ty->is_integer() && e->a->ty->size <= e->ty->size
           && !e->a->ty->is_unsigned())
        e = e->a;
    if (!e || depth > 4) return false;
    switch (e->kind) {
        case ExprKind::Int: return true;
        case ExprKind::Neg: return user_signed(e->a, depth + 1);
        case ExprKind::Add:
        case ExprKind::Sub:
        case ExprKind::Mul: return user_signed(e->a, depth + 1) && user_signed(e->b, depth + 1);
        case ExprKind::Var: {
            usize k = decl_token(e->var);
            if (k == SIZE_MAX || k < 2) return false;
            if (toks_[k - 1].kind == Tok::Amp) --k;
            const Token& t = toks_[k - 1];
            if (t.kind == Tok::KwInt || t.kind == Tok::KwLong || t.kind == Tok::KwShort || t.kind == Tok::KwSigned)
                return true;
            if (t.kind != Tok::Ident) return false;
            StringView n = interner().name(t.sym);
            return n == "int8_t" || n == "int16_t" || n == "int32_t" || n == "int64_t" || n == "ptrdiff_t"
                || n == "ssize_t" || n == "intptr_t" || n == "intmax_t";
        }
        default: return false;
    }
}

bool Parser::nonneg_loop_counter(const Var* v) const {
    usize k = decl_token(v);
    if (k == SIZE_MAX || k < 3 || toks_[k - 2].kind != Tok::LParen || toks_[k - 3].kind != Tok::KwFor) return false;
    if (toks_[k + 1].kind != Tok::Assign || toks_[k + 2].kind != Tok::IntLit || toks_[k + 2].ival < 0) return false;
    u32 sym = toks_[k].sym;
    bool body = false;
    for (usize j = k + 3, d = 1; j + 2 < toks_.size(); ++j) {
        Tok t = toks_[j].kind;
        if (t == Tok::Eof) return false;
        if (opens(t)) ++d;
        if (closes(t)) {
            if (d == 0 || (--d == 0 && body)) break;
            if (d == 0 && !body) {
                body = true;
                if (toks_[j + 1].kind != Tok::LBrace) d = 1;
                continue;
            }
        }
        if (t != Tok::Ident || toks_[j].sym != sym) continue;
        Tok a = toks_[j + 1].kind, b = toks_[j - 1].kind;
        if (a == Tok::MinusMinus || b == Tok::MinusMinus || a == Tok::MinusEq || a == Tok::Assign || a == Tok::StarEq
            || a == Tok::SlashEq || b == Tok::Amp)
            return false;
        if (a == Tok::PlusEq && (toks_[j + 2].kind != Tok::IntLit || toks_[j + 2].ival < 0)) return false;
    }
    return true;
}

void Parser::check_sign_compare(Expr* l, Expr* r, usize l_start, usize op_at) {
    if (in_runtime() || soft_depth > 0 || !fn_ || pos_ >= toks_.size()) return;
    auto base = [](Type* t) { return t && t->kind == TypeKind::Ref ? t->base : t; };
    Type *lt = base(l->ty), *rt = base(r->ty);
    if (!lt || !rt || !lt->is_integer() || !rt->is_integer() || lt->kind == TypeKind::Bool
        || rt->kind == TypeKind::Bool || lt->is_enum || rt->is_enum || lt->chr || rt->chr)
        return;
    bool lu = lt->is_unsigned(), ru = rt->is_unsigned();
    if (lu == ru) return;
    Expr* se = lu ? r : l;
    Type *st = lu ? rt : lt, *ut = lu ? lt : rt;
    if (ut->size < 4 || st->size > ut->size) return;
    auto strip = [](Expr* e) {
        while (e && e->kind == ExprKind::Cast && e->a && e->a->ty && e->a->ty->is_integer()) e = e->a;
        return e;
    };
    Expr* s0 = strip(se);
    if (s0->kind == ExprKind::Int && s0->ival >= 0) return;
    if (s0->ty && s0->ty->is_integer() && s0->ty->is_unsigned() && s0->ty->size < st->size) return;
    Expr* u0 = strip(lu ? l : r);
    if (u0->kind == ExprKind::Member && u0->bit_width && u0->bit_width < 32) return;
    bool counter = s0->kind == ExprKind::Var && nonneg_loop_counter(s0->var);
    if (counter && u0->kind == ExprKind::Int && u0->ival >= 0 && u0->ival <= (st->size == 4 ? 0x7fffffff : INT64_MAX)) {
        diag_count_proven_safe();
        return;
    }
    if (!counter && (u0->kind == ExprKind::Int || !user_signed(se, 0))) return;
    SrcLoc op = toks_[op_at].loc(), end = toks_[pos_].loc();
    String ls = diag_source_between(toks_[l_start].loc(), op), rs = diag_source_between(toks_[op_at + 1].loc(), end);
    const String &ss = lu ? rs : ls, &us = lu ? ls : rs;
    String sty = Types::display(st), uty = Types::display(ut);
    if (counter) {
        StringView n = interner().name(s0->var->name);
        diag_span(toks_[lu ? op_at + 1 : l_start].loc(), u32(ss.size()));
        diag_label("'{}' counts up from 0 as '{}'", n, sty);
        if (!us.empty()) diag_note("the comparison is right while '{}' >= 0, but '{}' can exceed INT_MAX and then '{}' overflows",
                                   n, us, n);
        diag_help("declare the counter as 'size_t {}' (or use a range-for loop)", n);
        warning(Warn::SignCompare, toks_[op_at].loc(), "comparison of integers of different signs: '{}' and '{}'",
                sty, uty);
        return;
    }
    if (s0->kind == ExprKind::Int && (ss.empty() || ss[0] != '-')) return;
    diag_span(toks_[lu ? op_at + 1 : l_start].loc(), u32(ss.size()));
    if (!ss.empty()) diag_label("if negative, this converts to a huge '{}'", uty);
    else diag_label("a negative value converts to a huge '{}'", uty);
    diag_help("check that it is >= 0 first, or compare in a signed type (e.g. 'std::cmp_less')");
    warning(Warn::SignCompare, toks_[op_at].loc(), "comparison of integers of different signs: '{}' and '{}'",
            sty, uty);
}

void Parser::check_type_limits(ExprKind op, Expr* l, Expr* r, usize l_start, usize op_at) {
    {
        Expr* lit = r->kind == ExprKind::Int ? r : l;
        Expr* o = lit == r ? l : r;
        while (o->kind == ExprKind::Cast && o->a) o = o->a;
        const Type* ot = o->ty && o->ty->kind == TypeKind::Ref ? o->ty->base : o->ty;
        if (!ot || !ot->is_integer() || (!ot->is_unsigned() && ot->size >= 4 && lit->ival >= INT32_MIN && lit->ival <= INT32_MAX))
            return;
    }
    if (in_runtime() || soft_depth > 0 || !fn_ || in_template_code() || pos_ >= toks_.size() || pos_ <= op_at + 1)
        return;
    auto literal = [&](usize from, usize to, i64* v) {
        bool neg = to - from == 2 && toks_[from].kind == Tok::Minus;
        usize k = neg ? from + 1 : from;
        if (k + 1 != to) return false;
        const Token& t = toks_[k];
        if (t.kind == Tok::CharLit) {
            if (neg) return false;
        } else if (t.kind != Tok::IntLit || (t.suffix & SufUnsigned) || t.ival < 0
                   || ((t.suffix & SufRadix) && t.ival > INT32_MAX)) {
            return false;
        }
        *v = neg ? -t.ival : t.ival;
        return true;
    };
    i64 k = 0;
    bool lit_right = literal(op_at + 1, pos_, &k);
    if (!lit_right && !literal(l_start, op_at, &k)) return;
    Expr* e = lit_right ? l : r;
    usize e_from = lit_right ? l_start : op_at + 1, e_to = lit_right ? op_at : pos_;
    while (e->kind == ExprKind::Cast && e->a && e->a->ty && e->a->ty->is_integer() && e->ty
           && (e->ty->size > e->a->ty->size
               || (e->ty->size == e->a->ty->size && e->ty->is_unsigned() == e->a->ty->is_unsigned())))
        e = e->a;
    Type* t = e->ty && e->ty->kind == TypeKind::Ref ? e->ty->base : e->ty;
    if (!t) return;
    t = Types::unqual(t);
    if (!t->is_integer() || t->kind == TypeKind::Bool || t->is_enum || t->bitw || t->size > 8 || c_enum(t))
        return;
    if (e->kind != ExprKind::Var && e->kind != ExprKind::Member) return;
    bool uns = t->is_unsigned();
    int bits = int(t->size * 8);
    i64 lo = uns ? 0 : (bits == 64 ? INT64_MIN : -(i64(1) << (bits - 1)));
    u64 hi = uns ? (bits == 64 ? UINT64_MAX : (u64(1) << bits) - 1) : (u64(1) << (bits - 1)) - 1;
    if (!lit_right) {
        if (op == ExprKind::Lt) op = ExprKind::Gt;
        else if (op == ExprKind::Gt) op = ExprKind::Lt;
        else if (op == ExprKind::Le) op = ExprKind::Ge;
        else if (op == ExprKind::Ge) op = ExprKind::Le;
    }
    auto lt_lo = [&](i64 x) { return x < lo; };
    auto gt_hi = [&](i64 x) { return x >= 0 && u64(x) > hi; };
    int always = -1;
    switch (op) {
        case ExprKind::Ge: always = k <= lo ? 1 : gt_hi(k) ? 0 : -1; break;
        case ExprKind::Lt: always = k <= lo ? 0 : gt_hi(k) ? 1 : -1; break;
        case ExprKind::Gt: always = lt_lo(k) ? 1 : (k >= 0 && u64(k) >= hi) ? 0 : -1; break;
        case ExprKind::Le: always = lt_lo(k) ? 0 : (k >= 0 && u64(k) >= hi) ? 1 : -1; break;
        case ExprKind::Eq: always = lt_lo(k) || gt_hi(k) ? 0 : -1; break;
        case ExprKind::Ne: always = lt_lo(k) || gt_hi(k) ? 1 : -1; break;
        default: break;
    }
    if (always < 0) return;
    bool edge = !lt_lo(k) && !gt_hi(k);
    if (edge && !(uns && k == 0)) return;
    if (edge && !diag_source_at(toks_[lit_right ? pos_ - 1 : op_at - 1].loc(), "0")) return;
    if (uns && k < 0 && t->size >= 4) return;
    SrcLoc a = toks_[l_start].loc(), b = toks_[op_at].loc(), c = toks_[pos_ - 1].loc();
    auto same = [](SrcLoc x, SrcLoc y) { return x.line == y.line && x.col == y.col; };
    if (same(a, b) || same(b, c) || a.line == 0 || diag_line_in_header(a.line)) return;
    String tname;
    const Var* v = nullptr;
    if (e->kind == ExprKind::Var) {
        v = e->var;
        if (e_to != e_from + 1) return;
        usize d = decl_token(v);
        if (d == SIZE_MAX || d < 1) return;
        usize p = d - 1;
        if (toks_[p].kind == Tok::Amp) --p;
        Tok pk = toks_[p].kind;
        if (pk == Tok::Ident) tname = String(interner().name(toks_[p].sym));
        else if (!(pk >= Tok::KwInt && pk <= Tok::KwSigned) && pk != Tok::KwChar)
            return;
    } else if (e->kind == ExprKind::Member) {
        if (e->bit_width) return;
        for (usize j = e_from; j < e_to; ++j)
            if (toks_[j].kind != ((j - e_from) % 2 ? Tok::Dot : Tok::Ident)
                && !((j - e_from) % 2 && toks_[j].kind == Tok::Arrow))
                return;
    } else {
        return;
    }
    if (tname.empty()) tname = Types::display(t);
    String text = diag_source_text(toks_[l_start].loc(), toks_[pos_ - 1].loc());
    if (text.empty()) return;
    u32 len = diag_span_len(toks_[l_start].loc(), toks_[pos_ - 1].loc());
    String ename = diag_source_text(toks_[e_from].loc(), toks_[e_to - 1].loc());
    if (v && uns && always == 1 && l_start >= 1 && toks_[l_start - 1].kind == Tok::Semi
        && toks_[pos_].kind == Tok::Semi) {
        usize d = decl_token(v);
        usize f = d;
        while (f > 0 && f + 6 > d && toks_[f].kind != Tok::LParen) --f;
        bool header = f > 0 && toks_[f].kind == Tok::LParen && toks_[f - 1].kind == Tok::KwFor && d < l_start;
        for (usize j = d; header && j + 1 < l_start; ++j)
            if (toks_[j].kind == Tok::Semi) header = false;
        bool down = false;
        int depth = 0;
        for (usize j = pos_ + 1; header && j < toks_.size(); ++j) {
            Tok q = toks_[j].kind;
            if (q == Tok::LParen) ++depth;
            if (q == Tok::RParen && depth-- == 0) break;
            if (q == Tok::Ident && toks_[j].sym == v->name
                && (toks_[j - 1].kind == Tok::MinusMinus || toks_[j + 1].kind == Tok::MinusMinus
                    || toks_[j + 1].kind == Tok::MinusEq))
                down = true;
        }
        if (header && down) {
            StringView n = interner().name(v->name);
            const char* maxn = tname == "size_t" ? "SIZE_MAX"
                               : t->size == 8   ? (t->alt ? "ULLONG_MAX" : "ULONG_MAX")
                               : t->size == 4   ? "UINT_MAX"
                               : t->size == 2   ? "USHRT_MAX"
                                                : "UCHAR_MAX";
            diag_span(toks_[l_start].loc(), len);
            diag_label("'{}' wraps to {} after 0", n, maxn);
            usize semi = d + 1;
            while (semi < l_start && toks_[semi].kind != Tok::Semi) ++semi;
            if (toks_[d + 1].kind == Tok::Assign && semi >= d + 5 && toks_[semi - 1].kind == Tok::IntLit
                && toks_[semi - 1].ival == 1 && toks_[semi - 2].kind == Tok::Minus) {
                String from = diag_source_text(toks_[d + 2].loc(), toks_[semi - 3].loc());
                if (!from.empty())
                    diag_help("count down with 'for ({} {} = {}; {}-- > 0;)'", tname, n, from, n);
            } else {
                diag_help("count down with '{}-- > 0' as the condition (from one past the first value)",
                          n);
            }
            warning(Warn::TypeLimits, toks_[l_start].loc(), "the loop's condition '{}' is always true for '{}'",
                    text, tname);
            return;
        }
    }
    diag_span(toks_[l_start].loc(), len);
    if (edge || ename.empty())
        warning(Warn::TypeLimits, toks_[l_start].loc(), "'{}' is always {}: '{}' is '{}'", text,
                always ? "true" : "false", ename, tname);
    else if (uns)
        warning(Warn::TypeLimits, toks_[l_start].loc(), "'%s' is always %s: '%s' is '%s' (0 to %llu)", text.c_str(),
                always ? "true" : "false", ename.c_str(), tname.c_str(), static_cast<unsigned long long>(hi));
    else
        warning(Warn::TypeLimits, toks_[l_start].loc(), "'%s' is always %s: '%s' is '%s' (%lld to %llu)",
                text.c_str(), always ? "true" : "false", ename.c_str(), tname.c_str(), static_cast<long long>(lo),
                static_cast<unsigned long long>(hi));
}

void Parser::note_int_division(Expr* l, Expr* r, usize l_start, usize op_at) {
    if (in_runtime() || soft_depth > 0 || !fn_ || in_template_code() || pos_ <= op_at + 1) return;
    auto integral = [](const Expr* x) {
        const Type* t = x->ty && x->ty->kind == TypeKind::Ref ? x->ty->base : x->ty;
        return t && t->is_integer() && t->kind != TypeKind::Bool && !t->is_enum;
    };
    if (!integral(l) || !integral(r)) return;
    SrcLoc a = toks_[l_start].loc(), b = toks_[op_at].loc(), c = toks_[pos_ - 1].loc();
    if ((a.line == b.line && a.col == b.col) || (b.line == c.line && b.col == c.col) || a.line != c.line) return;
    IntDiv d{static_cast<u32>(l_start), u32(op_at), u32(pos_ - 1)};
    if (int_divs_.size() < 16) int_divs_.push_back(d);
    else int_divs_[int_div_next_++ % 16] = d;
}

void Parser::check_int_division(Expr* e, Type* to) {
    const IntDiv* d = nullptr;
    const Type* et = e->ty && e->ty->kind == TypeKind::Ref ? e->ty->base : e->ty;
    if ((e->kind != ExprKind::Div && e->kind != ExprKind::Int) || !et || !et->is_integer()) return;
    for (const IntDiv& x : int_divs_) {
        SrcLoc o = toks_[x.op].loc(), a = toks_[x.from].loc();
        if ((o.line == e->loc.line && o.col == e->loc.col) || (a.line == e->loc.line && a.col == e->loc.col)) d = &x;
    }
    if (!d || in_runtime() || in_template_code()) return;
    auto lit = [&](usize from, usize to_excl, u64* v) {
        if (to_excl != from + 1 || toks_[from].kind != Tok::IntLit) return false;
        *v = u64(toks_[from].ival);
        return true;
    };
    u64 lv = 0, rv = 0;
    bool lc = lit(d->from, d->op, &lv), rc = lit(d->op + 1, d->last + 1, &rv);
    if (lc && rc && (rv == 0 || lv % rv == 0)) return;
    if (d->from >= 2 && toks_[d->from - 1].kind == Tok::LParen && toks_[d->last + 1].kind == Tok::RParen) {
        Tok p = toks_[d->from - 2].kind;
        if (p == Tok::RParen || p == Tok::Gt || (p >= Tok::KwInt && p <= Tok::KwSigned)) return;
    }
    String text = diag_source_text(toks_[d->from].loc(), toks_[d->last].loc());
    String ls = diag_source_text(toks_[d->from].loc(), toks_[d->op - 1].loc());
    String rs = diag_source_text(toks_[d->op + 1].loc(), toks_[d->last].loc());
    if (text.empty() || ls.empty() || rs.empty()) return;
    String tname = Types::display(Types::unqual(to));
    diag_span(toks_[d->from].loc(), diag_span_len(toks_[d->from].loc(), toks_[d->last].loc()));
    const Token& lt = toks_[d->from];
    if (lc && lt.suffix == 0 && d->op == d->from + 1 && diag_source_at(lt.loc(), ls)) {
        diag_help("'{}.0 / {}'", ls, rs);
        diag_fix_insert_after(lt.loc(), ".0");
        diag_fix_suggest_only();
        diag_fix_no_preview();
    } else if (cxx()) {
        diag_help("'static_cast<{}>({}) / {}'", tname, ls, rs);
    } else {
        bool simple = d->op == d->from + 1;
        diag_help("'({}){}{}{} / {}'", tname, simple ? "" : "(", ls, simple ? "" : ")", rs);
    }
    if (lc && rc)
        warning(Warn::IntDivision, toks_[d->from].loc(), "'%s' is integer division (%llu), then converted to '%s'",
                text.c_str(), static_cast<unsigned long long>(lv / rv), tname.c_str());
    else
        warning(Warn::IntDivision, toks_[d->from].loc(), "'{}' is integer division, then converted to '{}'",
                text, tname);
}

void Parser::check_sizeof_pointer(Var* v, usize sizeof_at) {
    if (!warn_on(Warn::SizeofPointer) || soft_depth > 0 || in_template_code() || !v->name || pos_ >= toks_.size())
        return;
    usize name_at = sizeof_at + 1;
    bool paren = toks_[name_at].kind == Tok::LParen;
    if (paren) ++name_at;
    if (toks_[name_at].kind != Tok::Ident || toks_[name_at].sym != v->name) return;
    if (pos_ != name_at + (paren ? 2 : 1)) return;
    usize last = pos_ - 1;
    auto idiom = [&](usize j, usize* end) {
        if (toks_[j].kind != Tok::Slash || toks_[j + 1].kind != Tok::KwSizeof) return false;
        j += 2;
        bool par = toks_[j].kind == Tok::LParen;
        if (par) ++j;
        if (toks_[j].kind == Tok::Star && toks_[j + 1].kind == Tok::Ident && toks_[j + 1].sym == v->name) {
            j += 2;
        } else if (toks_[j].kind == Tok::Ident && toks_[j].sym == v->name && toks_[j + 1].kind == Tok::LBrack
                   && toks_[j + 2].kind == Tok::IntLit && toks_[j + 2].ival == 0 && toks_[j + 3].kind == Tok::RBrack) {
            j += 4;
        } else {
            return false;
        }
        if (par && toks_[j].kind != Tok::RParen) return false;
        *end = par ? j : j - 1;
        return true;
    };
    usize div_end = 0;
    bool div = idiom(pos_, &div_end);
    bool param = contains(fn_->params, v);
    usize d = SIZE_MAX;
    auto param_end = [&](usize j) {
        while (j < sizeof_at && toks_[j].kind == Tok::LBrack) j = skip_group(toks_, j);
        return toks_[j].kind == Tok::Comma || toks_[j].kind == Tok::RParen;
    };
    for (usize j = sizeof_at; param && j-- > 1 && j + 8192 > sizeof_at && toks_[j].loc().line >= fn_->loc.line;) {
        Tok pk = toks_[j - 1].kind;
        if (toks_[j].kind == Tok::Ident && toks_[j].sym == v->name && toks_[j + 1].kind == Tok::LBrack
            && (pk == Tok::Ident || (pk >= Tok::KwInt && pk <= Tok::KwSigned) || pk == Tok::KwDouble
                || pk == Tok::KwFloat || pk == Tok::KwConst || pk == Tok::Star)
            && param_end(j + 1)) {
            d = j;
            break;
        }
    }
    usize rb = 0;
    if (d != SIZE_MAX && toks_[d + 1].kind == Tok::LBrack) {
        rb = d + 1;
        while (rb < toks_.size() && toks_[rb].kind != Tok::RBrack && rb < d + 32) ++rb;
        if (toks_[rb].kind != Tok::RBrack) rb = 0;
    }
    if (!rb && !div) return;
    SrcLoc at = toks_[sizeof_at].loc();
    bool macro = at.line == toks_[last].loc().line && at.col == toks_[last].loc().col;
    if (at.line == 0 || diag_line_in_header(at.line)) return;
    StringView n = interner().name(v->name);
    String pt = Types::display(v->ty);
    String text = macro ? String() : diag_source_text(at, toks_[last].loc());
    if (div) {
        String all = macro ? String() : diag_source_text(at, toks_[div_end].loc());
        if (!all.empty()) diag_span(at, diag_span_len(at, toks_[div_end].loc()));
        if (rb) diag_secondary(toks_[d].loc(), diag_span_len(toks_[d].loc(), toks_[rb].loc()), "an array parameter is a '{}'",
                               pt);
        diag_help("pass the element count along with the pointer");
        if (!all.empty())
            warning(Warn::SizeofPointer, at, "'%s' divides the size of a pointer (%u) by an element's: not an element count",
                    all.c_str(), v->ty->size);
        else
            warning(Warn::SizeofPointer, at, "'sizeof(%.*s) / sizeof(%.*s[0])' divides the size of a pointer (%u) by an element's: not an element count",
                    int(n.size()), n.data(), int(n.size()), n.data(), v->ty->size);
        return;
    }
    String bound = diag_source_text(toks_[d + 1].loc(), toks_[rb].loc());
    if (!text.empty()) diag_span(at, diag_span_len(at, toks_[last].loc()));
    diag_secondary(toks_[d].loc(), diag_span_len(toks_[d].loc(), toks_[rb].loc()), "an array parameter is a '{}'",
                   pt);
    String et = Types::display(v->ty->base);
    if (cxx() && !bound.empty() && bound != "[]")
        diag_help("pass the size as a parameter, or take '{} (&{}){}'", et, n,
                  bound);
    else
        diag_help("pass the size as a parameter");
    if (!text.empty())
        warning(Warn::SizeofPointer, at, "'%s' is the size of a pointer (%u), not of the array", text.c_str(),
                v->ty->size);
    else
        warning(Warn::SizeofPointer, at, "'sizeof(%.*s)' is the size of a pointer (%u), not of the array",
                int(n.size()), n.data(), v->ty->size);
}

void Parser::check_reorder(Type* cls, ListRef<Var*> params, const Vec<MemInitAt>& inits) {
    if (in_runtime() || soft_depth > 0 || in_template_code() || !cls->sd) return;
    const ThinVec<Field>& fs = cls->sd->fields;
    auto index = [&](u32 sym) -> i64 {
        for (usize i = 0; i < fs.size(); ++i)
            if (fs[i].name == sym && !fs[i].anon_of) return i64(i);
        return -1;
    };
    struct M {
        i64 idx;
        const MemInitAt* at;
    };
    Vec<M> ms;
    bool base_after = false;
    for (const MemInitAt& m : inits) {
        if (m.last >= toks_.size() || m.from > m.last || toks_[m.from].line == 0) return;
        if (!m.field) {
            if (!ms.empty()) base_after = true;
            continue;
        }
        i64 k = index(m.field);
        if (k < 0) return;
        ms.push_back({k, &m});
    }
    if (std::ranges::is_sorted(ms, {}, &M::idx)) return;
    usize bad = SIZE_MAX;
    for (usize i = 0; i + 1 < ms.size() && bad == SIZE_MAX; ++i)
        for (usize j = i + 1; j < ms.size(); ++j)
            if (ms[j].idx < ms[i].idx) {
                bad = i;
                break;
            }
    if (bad == SIZE_MAX) return;
    SrcLoc first = toks_[ms[0].at->from].loc();
    if (diag_line_in_header(first.line)) return;
    for (const M& m : ms) {
        SrcLoc a = toks_[m.at->from].loc(), b = toks_[m.at->last].loc();
        if (a.line == b.line && a.col == b.col) return;
    }
    bool fix = !base_after;
    Vec<String> texts;
    for (const M& m : ms) {
        texts.push_back(diag_source_text(toks_[m.at->from].loc(), toks_[m.at->last].loc()));
        if (texts.back().empty()) fix = false;
    }
    auto attach_fix = [&] {
        if (!fix) return;
        Vec<usize> order;
        for (usize i = 0; i < ms.size(); ++i) order.push_back(i);
        stable_sort(order, [&](usize x, usize y) { return ms[x].idx < ms[y].idx; });
        for (usize i = 0; i < ms.size(); ++i) {
            if (order[i] == i) continue;
            SrcLoc at = toks_[ms[i].at->from].loc();
            diag_fix_replace(at, u32(texts[i].size()), texts[order[i]].c_str());
        }
    };
    auto name = [&](i64 k) { return interner().name(fs[k].name); };
    for (const M& m : ms) {
        for (u32 j = m.at->from + 1; j <= m.at->last; ++j) {
            const Token& t = toks_[j];
            Tok p = toks_[j - 1].kind;
            if (t.kind == Tok::LBrack && p != Tok::Ident && p != Tok::RParen && p != Tok::RBrack) {
                u32 e = j;
                for (int d = 0; e <= m.at->last; ++e) {
                    d += nesting(toks_[e].kind);
                    if (d == 0 && toks_[e].kind == Tok::RBrace) break;
                    if (d < 0) break;
                }
                j = e;
                continue;
            }
            if (t.kind != Tok::Ident) continue;
            if (p == Tok::Dot || p == Tok::Arrow || p == Tok::Amp || p == Tok::ColonColon || p == Tok::KwSizeof)
                continue;
            if (toks_[j + 1].kind == Tok::LParen || toks_[j + 1].kind == Tok::ColonColon) continue;
            i64 r = index(t.sym);
            if (r <= m.idx) continue;
            bool shadowed = false;
            for (const Var* pv : params)
                if (pv->name == t.sym) shadowed = true;
            if (shadowed || r >= i64(fs.size()) || !fs[r].ty->is_scalar()) continue;
            const M* other = nullptr;
            for (const M& o : ms)
                if (o.idx == r) other = &o;
            if (!other || other->at->from > m.at->from) continue;
            StringView a = name(m.idx), b = name(r);
            SrcLoc at = toks_[m.at->from].loc();
            diag_span(at, diag_span_len(at, toks_[m.at->last].loc()));
            diag_label("runs first: members initialize in declaration order ({}, then {})", a,
                       b);
            SrcLoc ot = toks_[other->at->from].loc();
            diag_secondary(ot, diag_span_len(ot, toks_[other->at->last].loc()), "runs second");
            diag_help("reorder the members, or the initializers to match");
            warning(Warn::Reorder, at, "'{}' is initialized from '{}' before '{}' is initialized", a, b, b);
            return;
        }
    }
    if (!warn_explicit(Warn::Reorder)) return;
    i64 later = ms[bad].idx, earlier = -1;
    for (usize j = bad + 1; j < ms.size(); ++j)
        if (ms[j].idx < later && (earlier < 0 || ms[j].idx < earlier)) earlier = ms[j].idx;
    StringView a = name(later), b = name(earlier);
    SrcLoc at = toks_[ms[bad].at->from].loc();
    diag_span(at, diag_span_len(at, toks_[ms[bad].at->last].loc()));
    if (fix) {
        diag_help("list the initializers in declaration order");
        attach_fix();
    }
    warning(Warn::Reorder, at, "'{}' is listed before '{}' but '{}' is initialized first", a,
            b, b);
}

const Expr* Parser::self_call(const Func* f, const Expr* e) const {
    if (!e) return nullptr;
    switch (e->kind) {
        case ExprKind::LogAnd:
        case ExprKind::LogOr: return self_call(f, e->a);
        case ExprKind::Cond: {
            if (const Expr* c = self_call(f, e->a)) return c;
            const Expr* x = self_call(f, e->b);
            return x && self_call(f, e->c) ? x : nullptr;
        }
        case ExprKind::StmtExpr: return nullptr;
        default: break;
    }
    if (e->kind == ExprKind::Call) {
        for (const Expr* a : e->cargs())
            if (const Expr* c = self_call(f, a)) return c;
        if (e->fn == f) return e;
    }
    if (const Expr* c = self_call(f, e->a)) return c;
    if (e->kind != ExprKind::Call)
        if (const Expr* c = self_call(f, e->b)) return c;
    if (e->kind != ExprKind::Call)
        for (const Expr* a : e->cargs())
            if (const Expr* c = self_call(f, a)) return c;
    return nullptr;
}

enum : int { PathsReachEnd, PathsCall, PathsUnsure };
int Parser::recursion_paths(const Func* f, const Stmt* s, const Expr** call) const {
    if (!s) return PathsReachEnd;
    auto expr = [&](const Expr* e) {
        if (const Expr* c = self_call(f, e)) {
            *call = c;
            return PathsCall;
        }
        return may_not_return(e) ? PathsUnsure : PathsReachEnd;
    };
    switch (s->kind) {
        case StmtKind::Empty: return PathsReachEnd;
        case StmtKind::Expr:
        case StmtKind::Decl: return expr(s->expr);
        case StmtKind::Return: return expr(s->expr) == PathsCall ? PathsCall : PathsUnsure;
        case StmtKind::Block:
            for (const Stmt* x : s->clist())
                if (int r = recursion_paths(f, x, call)) return r;
            return PathsReachEnd;
        case StmtKind::If: {
            if (int r = expr(s->expr)) return r;
            if (s->expr && s->expr->kind == ExprKind::Int) return PathsUnsure;
            const Expr* c1 = nullptr;
            int t = recursion_paths(f, s->body, &c1), e = recursion_paths(f, s->els, call);
            if (t == PathsUnsure || e == PathsUnsure) return PathsUnsure;
            if (t == PathsCall && e == PathsCall) return PathsCall;
            return PathsReachEnd;
        }
        case StmtKind::While:
        case StmtKind::For: {
            if (int r = recursion_paths(f, s->init, call)) return r;
            if (!s->expr) return PathsUnsure;
            if (int r = expr(s->expr)) return r;
            const Expr* c1 = nullptr;
            return recursion_paths(f, s->body, &c1) == PathsUnsure ? PathsUnsure : PathsReachEnd;
        }
        case StmtKind::DoWhile: {
            if (int r = recursion_paths(f, s->body, call)) return r;
            return expr(s->expr);
        }
        default: return PathsUnsure;
    }
}

void Parser::check_infinite_recursion(Func* f, Stmt* body) {
    bool called = false;
    usize w = 0;
    for (usize i = 0; i < self_called_.size(); ++i) {
        if (self_called_[i] == f) called = true;
        else self_called_[w++] = self_called_[i];
    }
    self_called_.resize(w);
    if (!called || !warn_on(Warn::InfiniteRecursion)) return;
    if (in_runtime() || in_template_code() || f->is_virtual || has_coro_ || !f->loc.line || f->runtime) return;
    const Expr* call = nullptr;
    if (recursion_paths(f, body, &call) != PathsCall || !call || !call->loc.line) return;
    if (diag_line_in_header(f->loc.line)) return;
    StringView n = interner().name(f->method ? f->method : f->name);
    SrcLoc at = call->loc;
    if (at.col > n.size()) at.col -= u32(n.size());
    if (diag_source_at(at, n) || diag_source_at(at = call->loc, n)) {
        diag_span(at, u32(n.size()));
        diag_label("always reached");
    } else {
        diag_note_at(call->loc, "always reached");
    }
    diag_help("add a base case that returns without recursing");
    warning(Warn::InfiniteRecursion, f->loc, "'{}' calls itself on every path and never returns", n);
}

namespace {
bool expr_mentions(const Expr* e, const Var* v) {
    if (!e) return false;
    if (e->kind == ExprKind::Var && e->var == v) return true;
    if (e->kind == ExprKind::StmtExpr) return true;
    if (expr_mentions(e->a, v) || expr_mentions(e->b, v) || expr_mentions(e->third(), v)) return true;
    return any_of(e->cargs(), [&](const Expr* a) { return expr_mentions(a, v); });
}
bool stmt_mentions(const Stmt* s, const Var* v) {
    if (!s) return false;
    if (s->kind == StmtKind::Label || s->kind == StmtKind::Case || s->kind == StmtKind::Goto) return true;
    if (expr_mentions(s->expr, v) || stmt_mentions(s->init, v) || stmt_mentions(s->body, v)
        || stmt_mentions(s->else_stmt(), v) || expr_mentions(s->step_expr(), v))
        return true;
    return any_of(s->clist(), [&](const Stmt* x) { return stmt_mentions(x, v); });
}
enum FirstUse : int { UseNone, UseRead, UseWrite, UseUnsure };
int first_use(const Expr* e, const Var* v, const Expr** read) {
    if (!e) return UseNone;
    switch (e->kind) {
        case ExprKind::Var:
            if (e->var != v) return UseNone;
            *read = e;
            return UseRead;
        case ExprKind::Assign:
            if (e->a && e->a->kind == ExprKind::Var && e->a->var == v) {
                int r = first_use(e->b, v, read);
                return r ? r : UseWrite;
            }
            if (int r = first_use(e->b, v, read)) return r;
            return first_use(e->a, v, read);
        case ExprKind::AddrOf: return expr_mentions(e->a, v) ? UseUnsure : UseNone;
        case ExprKind::LogAnd:
        case ExprKind::LogOr:
        case ExprKind::Cond:
            if (e->kind == ExprKind::Cond && e->a && e->a->kind == ExprKind::Int)
                return first_use(e->a->ival ? e->b : e->third(), v, read);
            if (int r = first_use(e->a, v, read)) return r;
            return expr_mentions(e->b, v) || expr_mentions(e->third(), v) ? UseUnsure : UseNone;
        case ExprKind::StmtExpr: return UseUnsure;
        case ExprKind::Call: {
            const ThinVec<Type*>* ps = e->fn && e->fn->ty ? &e->fn->ty->params : nullptr;
            const Vec<Expr*>& as = e->cargs();
            for (usize i = 0; i < as.size(); ++i) {
                bool ref = !ps || (i < ps->size() && (*ps)[i]->kind == TypeKind::Ref);
                const Expr* x = as[i];
                if (ref && x->kind == ExprKind::Comma && x->a && x->a->kind == ExprKind::Call && x->b
                    && x->b->kind == ExprKind::AddrOf && x->b->a && x->b->a->kind == ExprKind::Var
                    && x->b->a->var->is_temp && x->b->a->var != v) {
                    if (int r = first_use(x->a, v, read)) return r;
                    continue;
                }
                if (ref && expr_mentions(as[i], v)) return UseUnsure;
                if (int r = first_use(as[i], v, read)) return r;
            }
            if (!e->fn) return first_use(e->a, v, read) ? UseUnsure : UseNone;
            return UseNone;
        }
        default: break;
    }
    if (int r = first_use(e->a, v, read)) return r;
    if (int r = first_use(e->b, v, read)) return r;
    for (const Expr* a : e->cargs())
        if (int r = first_use(a, v, read)) return r;
    return UseNone;
}
}

void Parser::check_uninitialized(Func* f, Stmt* body) {
    Vec<Var*> vs;
    usize w = 0;
    usize end = min(pos_, toks_.size());
    for (usize i = 0; i < uninit_cands_.size(); ++i) {
        const UninitCand& c = uninit_cands_[i];
        if (c.fn != f) {
            uninit_cands_[w++] = c;
            continue;
        }
        usize j = c.pos, lim = min(end, c.pos + 64);
        while (j < lim && !(toks_[j].kind == Tok::Ident && toks_[j].sym == c.v->name)) ++j;
        if (j >= lim || j == 0) continue;
        Tok a = toks_[j + 1].kind, b = toks_[j - 1].kind;
        if (a == Tok::Assign || b == Tok::Amp || b == Tok::Dot || b == Tok::Arrow || b == Tok::ColonColon) continue;
        usize k = j;
        int pd = 0;
        while (k > c.pos) {
            Tok t = toks_[k - 1].kind;
            if (t == Tok::RParen || t == Tok::RBrack) ++pd;
            else if ((t == Tok::LParen || t == Tok::LBrack) && pd > 0) --pd;
            else if (pd == 0 && (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace)) break;
            --k;
        }
        if (k > c.pos && toks_[k - 1].kind == Tok::LBrace) continue;
        Tok t0 = toks_[k].kind;
        if (t0 == Tok::KwIf || t0 == Tok::KwFor || t0 == Tok::KwWhile || t0 == Tok::KwDo || t0 == Tok::KwElse
            || t0 == Tok::KwSwitch || t0 == Tok::KwCase || t0 == Tok::KwDefault || t0 == Tok::KwGoto)
            continue;
        vs.push_back(c.v);
    }
    uninit_cands_.resize(w);
    if (vs.empty() || !body || soft_depth > 0 || in_template_code() || in_runtime()) return;
    uninit_block(body, vs);
}

void Parser::uninit_block(Stmt* b, ListRef<Var*> vs) {
    if (!b) return;
    if (b->kind == StmtKind::Block) {
        const Vec<Stmt*>& L = b->clist();
        for (usize i = 0; i < L.size(); ++i) {
            Stmt* s = L[i];
            if (!s) continue;
            auto decl = [&](Stmt* d, const Vec<Stmt*>& in, usize at) {
                if (d->kind != StmtKind::Decl || d->expr || !d->var) return;
                for (Var* v : vs)
                    if (v == d->var) {
                        Vec<Stmt*> rest(in.begin() + at + 1, in.end());
                        for (usize j = i + 1; &in != &L && j < L.size(); ++j) rest.push_back(L[j]);
                        uninit_after(v, rest);
                    }
            };
            decl(s, L, i);
            if (s->kind == StmtKind::Block)
                for (usize k = 0; k < s->clist().size(); ++k)
                    if (s->clist()[k] && s->clist()[k]->kind == StmtKind::Decl) decl(s->clist()[k], s->clist(), k);
            uninit_block(s, vs);
        }
        return;
    }
    uninit_block(b->init, vs);
    uninit_block(b->body, vs);
    uninit_block(b->else_stmt(), vs);
    if (b->kind == StmtKind::Switch || b->kind == StmtKind::Try)
        for (Stmt* x : b->clist()) uninit_block(x, vs);
}

void Parser::uninit_after(Var* v, const Vec<Stmt*>& rest) {
    for (const Stmt* s : rest) {
        if (!s || !stmt_mentions(s, v)) continue;
        if (s->kind == StmtKind::Block) {
            bool flat = true;
            for (const Stmt* x : s->clist())
                if (x && x->kind != StmtKind::Expr && x->kind != StmtKind::Decl && x->kind != StmtKind::Return
                    && x->kind != StmtKind::Empty)
                    flat = false;
            if (!flat) return;
            uninit_after(v, s->clist());
            return;
        }
        if (s->kind != StmtKind::Expr && s->kind != StmtKind::Decl && s->kind != StmtKind::Return) return;
        const Expr* e = s->expr;
        if (s->kind == StmtKind::Expr && e && e->kind == ExprKind::Cast && e->ty && e->ty->kind == TypeKind::Void
            && e->a && e->a->kind == ExprKind::Var && e->a->var == v)
            continue;
        const Expr* read = nullptr;
        if (first_use(s->expr, v, &read) != UseRead || !read || !read->loc.line || !v->loc.line) return;
        if (diag_line_in_header(read->loc.line) || (read->loc.line == v->loc.line && read->loc.col == v->loc.col))
            return;
        StringView n = interner().name(v->name);
        if (n.empty() || n.starts_with("__") || !diag_source_at(read->loc, n)) return;
        SrcLoc decl = v->loc;
        if (!diag_source_at(decl, n)) {
            u32 c = diag_source_find_word(decl.line, n);
            if (c <= decl.col) return;
            decl.col = c;
        }
        Type* t = Types::unqual(v->ty);
        const char* init = t->is_ptr() ? (cxx() ? "nullptr" : "NULL") : t->is_arith() && !t->is_enum ? "0" : nullptr;
        String ty = Types::display(t);
        diag_span(read->loc, u32(n.size()));
        diag_label("read here");
        diag_secondary(decl, u32(n.size()), "declared without a value");
        if (init)
            diag_help("initialize it: '{} {} = {};'", ty, n, init);
        else if (cxx())
            diag_help("initialize it: '{} {}{{}};'", ty, n);
        warning(Warn::Uninitialized, read->loc, "'{}' is read before it is ever assigned", n);
        return;
    }
}

void Parser::check_joinable_threads(Func* f, usize body_start) {
    if (in_runtime() || in_template_code() || soft_depth > 0) return;
    usize end = min(pos_, toks_.size());
    for (const Var* v : f->locals) {
        Type* t = v->ty;
        if (!t || !t->is_class() || !t->sd || v->is_temp || !v->name || v->global) continue;
        if (interner().name(t->sd->name) != "thread" || Types::display(Types::unqual(t)) != "std::thread") continue;
        u32 sym = v->name;
        usize d = SIZE_MAX;
        for (usize j = body_start; j < end; ++j)
            if (toks_[j].kind == Tok::Ident && toks_[j].sym == sym && toks_[j].line == v->loc.line
                && toks_[j].col == v->loc.col) {
                d = j;
                break;
            }
        if (d == SIZE_MAX || d + 2 >= end) continue;
        Tok n1 = toks_[d + 1].kind, n2 = toks_[d + 2].kind;
        bool started = ((n1 == Tok::LParen && n2 != Tok::RParen) || (n1 == Tok::LBrace && n2 != Tok::RBrace))
            || (n1 == Tok::Assign && n2 != Tok::LBrace);
        if (!started || toks_[d - 1].kind == Tok::Amp || toks_[d - 1].kind == Tok::AmpAmp) continue;
        int depth = 0;
        usize close = SIZE_MAX, first_join = SIZE_MAX, ret = SIZE_MAX, lambda = SIZE_MAX;
        bool handled = false, escapes = false;
        for (usize j = d + 1; j < end; ++j) {
            Tok k = toks_[j].kind;
            if (k == Tok::LBrace || k == Tok::LParen || k == Tok::LBrack) ++depth;
            if ((k == Tok::RBrace || k == Tok::RParen || k == Tok::RBrack) && --depth < 0) {
                if (k == Tok::RBrace) close = j;
                break;
            }
            if (k == Tok::RBrack && (toks_[j + 1].kind == Tok::LParen || toks_[j + 1].kind == Tok::LBrace)) {
                usize o = opener(j, d + 1);
                if (o == SIZE_MAX) o = d;
                Tok pk = toks_[o - 1].kind;
                if (pk != Tok::Ident && pk != Tok::RParen && pk != Tok::RBrack && lambda == SIZE_MAX) lambda = j;
            }
            if (k == Tok::KwReturn && ret == SIZE_MAX && first_join == SIZE_MAX && lambda == SIZE_MAX) ret = j;
            if (k != Tok::Ident || toks_[j].sym != sym || toks_[j - 1].kind == Tok::Dot || toks_[j - 1].kind == Tok::Arrow)
                continue;
            Tok a = toks_[j + 1].kind, b = toks_[j - 1].kind;
            if (a == Tok::Dot && toks_[j + 2].kind == Tok::Ident) {
                StringView m = interner().name(toks_[j + 2].sym);
                if (m == "join" || m == "detach") {
                    handled = true;
                    if (first_join == SIZE_MAX) first_join = j;
                } else if (m == "swap") {
                    escapes = true;
                }
                continue;
            }
            if (a == Tok::Assign || b == Tok::Assign || b == Tok::Amp || b == Tok::LParen || b == Tok::Comma || b == Tok::LBrace
                || a == Tok::RParen || a == Tok::Comma || b == Tok::KwReturn)
                escapes = true;
        }
        if (close == SIZE_MAX || escapes) continue;
        SrcLoc cl = toks_[close].loc(), nl = toks_[d].loc();
        if (!cl.line || !nl.line || diag_line_in_header(nl.line) || (cl.line == nl.line && cl.col == nl.col)) continue;
        StringView n = interner().name(sym);
        if (handled && (ret == SIZE_MAX || first_join == SIZE_MAX || ret > first_join)) continue;
        diag_secondary(nl, u32(n.size()), "started here");
        if (handled) diag_secondary(toks_[ret].loc(), u32(stmt_span_len(ret)), "leaves without join() or detach()");
        else diag_label("its scope ends here without join() or detach()");
        diag_help("use 'std::jthread', or join on every path");
        warning(Warn::JoinableThread, cl, "'{}' may be destroyed while joinable, which calls std::terminate",
                n);
    }
}

bool Parser::class_names(Type* cls, u32 sym, int depth) {
    if (!cls || !cls->has_declared_members() || !cls->sd || depth > 16) return false;
    StructDef* sd = cls->sd;
    lazy_named(sd, sym);
    for (const Field& f : sd->fields)
        if (f.name == sym) return true;
    for (Func* f : sd->methods)
        if (f->name == sym) return true;
    for (auto& [n, v] : sd->statics)
        if (n == sym) return true;
    for (auto& [n, t] : sd->nested)
        if (n == sym) return true;
    for (auto& e : sd->enumerators)
        if (e.sym == sym) return true;
    for (TemplateDef* td : sd->member_templates)
        if (td->name == sym) return true;
    for (const BaseSpec& b : sd->bases)
        if (class_names(b.ty, sym, depth + 1)) return true;
    return class_names(sd->outer, sym, depth + 1);
}

void Parser::check_template_names() {
    auto expr_before = [](Tok k) {
        switch (k) {
            case Tok::KwReturn: case Tok::Assign: case Tok::PlusEq: case Tok::MinusEq: case Tok::StarEq:
            case Tok::SlashEq: case Tok::PercentEq: case Tok::AmpEq: case Tok::PipeEq: case Tok::CaretEq:
            case Tok::ShlEq: case Tok::ShrEq: case Tok::Plus: case Tok::Minus: case Tok::Slash: case Tok::Percent:
            case Tok::EqEq: case Tok::Ne: case Tok::Le: case Tok::Ge: case Tok::AmpAmp: case Tok::PipePipe:
            case Tok::Bang: case Tok::Question: case Tok::Caret: case Tok::Pipe: case Tok::Shl: case Tok::LParen:
                return true;
            default: return false;
        }
    };
    auto expr_after = [](Tok k) {
        switch (k) {
            case Tok::Semi: case Tok::RParen: case Tok::RBrack: case Tok::Comma: case Tok::Dot: case Tok::Arrow:
            case Tok::LBrack: case Tok::PlusPlus: case Tok::MinusMinus: case Tok::Assign: case Tok::PlusEq:
            case Tok::MinusEq: case Tok::Plus: case Tok::Minus: case Tok::Slash: case Tok::Percent: case Tok::EqEq:
            case Tok::Ne: case Tok::Le: case Tok::Ge: case Tok::AmpAmp: case Tok::PipePipe: case Tok::Question:
            case Tok::Caret: case Tok::Pipe: case Tok::Shl:
                return true;
            default: return false;
        }
    };
    Vec<Pair<u32, usize>> cands;
    Vec<u32> count;
    Vec<usize> ops, dropped;
    Vec<u8> std_name;
    UnorderedSet<u32> lib_based;
    Vec<Type*> bases;
    usize end = prog_end_, done = 0;
    stable_sort(tmpl_at_, [](auto& a, auto& b) { return a.first < b.first; });
    for (auto [i, owner] : tmpl_at_) {
        if (i < done || i + 1 >= end || toks_[i + 1].kind != Tok::Lt || (unit_langs_ && !lang_at(i))) continue;
        usize j = i + 2;
        for (int angle = 1; j < end && angle > 0; j = top_next(j)) angle += angle_nesting(toks_[j].kind);
        usize from = j, body = 0;
        bool directive = false;
        ops.clear();
        for (int depth = 0; j < end; ++j) {
            Tok k = toks_[j].kind;
            if (k == Tok::Ident) {
                Tok before = toks_[j - 1].kind, after = toks_[j + 1].kind;
                auto rref_decl = [&] {
                    Tok t2 = toks_[j - 2].kind, t3 = toks_[j - 3].kind;
                    return after == Tok::Assign && (t2 != Tok::Ident || !expr_before(t3) || t3 == Tok::LParen);
                };
                auto names_fn = [&] {
                    const Token& t = toks_[j - 2];
                    if (before != Tok::LParen || after != Tok::RParen || toks_[j + 2].kind != Tok::LParen) return false;
                    const Entry* e = t.kind == Tok::Ident ? lookup(t.sym) : nullptr;
                    return t.kind == Tok::Ident ? !e || e->kind == EntryKind::Type
                        : t.kind == Tok::Star || t.kind == Tok::Amp || t.kind == Tok::Gt
                            || (t.kind >= Tok::KwInt && t.kind <= Tok::KwFloat);
                };
                if (expr_before(before) && expr_after(after) && !names_fn()
                    && !(before == Tok::AmpAmp && (after == Tok::Comma || after == Tok::RParen || rref_decl())))
                    ops.push_back(j);
                continue;
            }
            directive |= k == Tok::KwUsing
                && (toks_[j + 1].kind == Tok::KwNamespace || toks_[j + 1].kind == Tok::KwEnum);
            if (k < Tok::LParen || k > Tok::Semi) continue;
            if (k == Tok::Semi && depth == 0) break;
            if (k == Tok::LBrace && depth == 0 && !body) body = j;
            depth += nesting(k);
            if (k == Tok::RBrace && depth == 0 && (j + 1 >= end || toks_[j + 1].kind != Tok::Semi)) break;
        }
        bool lib_base = false, after_colon = false;
        u32 cls = 0;
        bases.clear();
        for (usize k = from; k < body; ++k) {
            const Token& t = toks_[k];
            if ((t.kind == Tok::KwStruct || t.kind == Tok::KwClass) && toks_[k + 1].kind == Tok::Ident && !cls)
                cls = toks_[k + 1].sym;
            after_colon |= t.kind == Tok::Colon;
            if (t.kind != Tok::Ident) continue;
            if (after_colon && std_name.size() <= t.sym) std_name.resize(t.sym + 1, 0);
            if (after_colon && (!std_name[t.sym] || verify_memos())) {
                u8 known = 1 + !!std_header_of(interner().name(t.sym));
                if (std_name[t.sym] && std_name[t.sym] != known) fatal("internal: std_header_of memo differs");
                std_name[t.sym] = known;
            }
            lib_base |= lib_based.contains(t.sym) || (after_colon && (t.sym == S_std || std_name[t.sym] == 2));
            if (const Entry* e = after_colon && toks_[k + 1].kind != Tok::Lt ? lookup(t.sym) : nullptr;
                e && e->kind == EntryKind::Type && static_cast<Type*>(e->p)->is_class()) {
                Type* b = static_cast<Type*>(e->p);
                lib_base |= b->sd && b->sd->lib_derived();
                bases.push_back(b);
            }
        }
        done = j;
        if (lib_base || directive) {
            if (cls && lib_base) lib_based.insert(cls);
            continue;
        }
        auto declared = [&](u32 sym) { return (sym < table_.size() && !table_[sym].empty()) || pending(sym); };
        usize kept = 0;
        dropped.clear();
        for (usize k : ops) {
            u32 sym = toks_[k].sym;
            if (declared(sym)) {
                if (verify_memos()) dropped.push_back(k);
                continue;
            }
            if (count.size() <= sym) count.resize(sym + 1, 0);
            count[sym] = 1;
            ops[kept++] = k;
        }
        ops.resize(kept);
        if (!ops.empty())
            for (usize k = from; k < j; ++k)
                if (u32 sym = toks_[k].sym; toks_[k].kind == Tok::Ident && sym < count.size() && count[sym]) ++count[sym];
        for (usize k : ops) {
            const Token& t = toks_[k];
            if (exchange(count[t.sym], 0) != 2 || declared(t.sym)) continue;
            if (owner && class_names(owner, t.sym)) continue;
            if (any_of(bases, [&](Type* b) { return class_names(b, t.sym); })) continue;
            StringView n = interner().name(t.sym);
            bool lower = false;
            for (char c : n) lower |= c >= 'a' && c <= 'z';
            if (n.empty() || n[0] == '_' || !lower) continue;
            cands.push_back({t.sym, k});
        }
        for (usize k : dropped)
            if (!declared(toks_[k].sym)) fatal("internal: check_template_names dropped a name declared no longer");
    }
    if (cands.empty()) return;
    usize left = 0;
    for (auto& [sym, at] : cands)
        if (!count[sym]) count[sym] = 1, ++left;
    for (usize k = user_start_; k < toks_.size(); ++k)
        if (u32 sym = toks_[k].sym; toks_[k].kind == Tok::Ident && sym < count.size() && count[sym])
            if (++count[sym] == 3 && !--left) break;
    for (auto& [sym, at] : cands) {
        if (count[sym] != 2) continue;
        StringView n = interner().name(sym);
        if (std_header_of(n) || find_header_int(n)) continue;
        static const char* const words[] = {"this", "operator", "new", "delete", "throw", "try", "catch",
            "static_cast", "dynamic_cast", "reinterpret_cast", "const_cast", "decltype", "alignof", "alignas",
            "typeid", "co_await", "co_yield", "co_return", "requires", "concept", "union", "asm", "and", "or",
            "not", "xor", "bitand", "bitor", "compl", "not_eq", "and_eq", "or_eq", "xor_eq", "wchar_t",
            "char8_t", "char16_t", "char32_t", "static_assert", "thread_local", "mutable", "virtual",
            "explicit", "friend", "public", "private", "protected", "override", "final", "consteval",
            "constinit", "export", "import", "module", "restrict",
            "npos"};
        if (any_of(words, [&](const char* w) { return n == w; })) continue;
        error(toks_[at].loc(), "use of undeclared identifier '{}'", n);
    }
}

bool Parser::costly_copy(Type* t) {
    if (!t) return false;
    if (t->is_owning()) return true;
    if (!t->is_struct() || !t->sd || !copyable_class(t)) return false;
    return t->size > 64 || t->needs_zero_init();
}

bool Parser::call_arg_read(usize k, bool strict) const {
    usize idx = 0, lp = k;
    for (int depth = 0; lp-- > 0;) {
        Tok t = toks_[lp].kind;
        if (closes(t)) ++depth;
        else if (opens(t) && depth-- == 0) break;
        else if (t == Tok::Comma && depth == 0) ++idx;
        else if (t == Tok::Semi || t == Tok::LBrace) return true;
    }
    if (lp == SIZE_MAX || toks_[lp].kind != Tok::LParen || lp == 0 || toks_[lp - 1].kind != Tok::Ident) return !strict;
    u32 callee = toks_[lp - 1].sym;
    StringView c = interner().name(callee);
    if (c == "move" || c == "swap" || c == "forward" || c == "exchange" || c == "sort" || c == "getline") return false;
    if (lp >= 2 && (toks_[lp - 2].kind == Tok::Dot || toks_[lp - 2].kind == Tok::Arrow)) return !strict;
    if (callee >= table_.size() || table_[callee].empty()) return builtin_call_name(c);
    bool any = false;
    for (const Entry& e : table_[callee]) {
        if (e.kind == EntryKind::Type) return !strict;
        if (e.kind != EntryKind::Func) return false;
        const Func* f = static_cast<const Func*>(e.p);
        usize at = sret_count(f) + (f->cls && !f->is_static ? 1 : 0) + idx;
        if (at >= f->ty->params.size()) {
            any |= f->ty->variadic;
            continue;
        }
        const Type* pt = f->ty->params[at];
        if (pt->kind == TypeKind::Ref && !pt->copy_in && !(pt->pcv & Type::cv_const)) return false;
        any = true;
    }
    return any;
}

bool Parser::only_read(u32 sym, usize from, usize to) const {
    static const char* const const_methods[] = {"size", "empty", "length", "c_str", "find", "rfind", "count",
        "contains", "starts_with", "ends_with", "substr", "compare", "cbegin", "cend", "find_first_of", "find_last_of",
        "find_first_not_of", "str", "get", "x", "y", "z", "name", "id", "value", nullptr};
    for (usize k = from; k < to && k + 2 < toks_.size(); ++k) {
        const Token& t = toks_[k];
        if (t.kind != Tok::Ident || t.sym != sym) continue;
        Tok p = toks_[k - 1].kind, n = toks_[k + 1].kind;
        if (p == Tok::Dot || p == Tok::Arrow || p == Tok::ColonColon) continue;
        if (p == Tok::PlusPlus || p == Tok::MinusMinus || p == Tok::Amp || n == Tok::PlusPlus || n == Tok::MinusMinus)
            return false;
        if (n == Tok::Assign || (n >= Tok::PlusEq && n <= Tok::ShrEq)) return false;
        if (n == Tok::Shr) return false;
        if (p == Tok::LBrack || (p == Tok::Comma && (n == Tok::Comma || n == Tok::RBrack))) return false;
        if (p == Tok::Colon || p == Tok::Assign) {
            bool amp = false, cst = false;
            for (usize j = k - 1; j-- > from && toks_[j].kind != Tok::LParen && toks_[j].kind != Tok::Semi
                             && toks_[j].kind != Tok::LBrace && toks_[j].kind != Tok::RBrace;)
                amp |= toks_[j].kind == Tok::Amp || toks_[j].kind == Tok::AmpAmp, cst |= toks_[j].kind == Tok::KwConst;
            if (amp && !cst) return false;
        }
        if (p == Tok::KwReturn && n == Tok::Semi) return false;
        if ((p == Tok::LParen || p == Tok::Comma) && (n == Tok::RParen || n == Tok::Comma) && !call_arg_read(k))
            return false;
        if (n == Tok::LBrack) {
            usize j = min(closer(k + 1), to);
            Tok a = j + 1 < toks_.size() ? toks_[j + 1].kind : Tok::Eof;
            if (a == Tok::Assign || (a >= Tok::PlusEq && a <= Tok::ShrEq) || a == Tok::PlusPlus
                || a == Tok::MinusMinus || a == Tok::Dot)
                return false;
            continue;
        }
        if (n == Tok::Dot || n == Tok::Arrow) {
            if (toks_[k + 2].kind != Tok::Ident) return false;
            StringView m = interner().name(toks_[k + 2].sym);
            bool ok = false;
            for (const char* const* c = const_methods; *c && !ok; ++c) ok = m == *c;
            Tok a = k + 3 < toks_.size() ? toks_[k + 3].kind : Tok::Eof;
            if (!ok && a != Tok::LParen) {
                ok = !(a == Tok::Assign || (a >= Tok::PlusEq && a <= Tok::ShrEq) || a == Tok::PlusPlus
                       || a == Tok::MinusMinus || a == Tok::Dot || a == Tok::LBrack);
            }
            if (!ok) return false;
        }
    }
    return true;
}

void Parser::check_range_copy(u32 name, usize name_at) {
    if (in_runtime() || soft_depth > 0 || !fn_ || fn_->inst_depth || !name) return;
    Var* v = nullptr;
    for (usize i = fn_->locals.size(); i-- > 0 && !v;)
        if (fn_->locals[i] && fn_->locals[i]->name == name) v = fn_->locals[i];
    if (!v || !costly_copy(v->ty) || !only_read(name, name_at + 1, pos_)) return;
    usize from = name_at;
    while (from > 0 && toks_[from - 1].kind != Tok::LParen) --from;
    if (toks_[from].kind != Tok::KwAuto && !(toks_[from].kind == Tok::KwConst && toks_[from + 1].kind == Tok::KwAuto))
        return;
    for (usize j = name_at + 2; j < toks_.size() && toks_[j].kind != Tok::RParen; ++j)
        if (toks_[j].kind != Tok::Ident && toks_[j].kind != Tok::Dot && toks_[j].kind != Tok::Arrow) return;
    String decl = diag_source_between(toks_[from].loc(), toks_[name_at + 1].loc());
    StringView n = interner().name(name);
    String ty = toks_[from].kind == Tok::KwAuto ? String("auto") : decl.substr(0, decl.size() > n.size() ? decl.size() - n.size() : 0);
    while (!ty.empty() && ty.back() == ' ') ty.pop_back();
    if (ty.starts_with("const ")) ty = ty.substr(6);
    diag_span(toks_[from].loc(), u32(decl.size()));
    diag_label("copies each element");
    diag_help("use 'const {}& {}'", ty, n);
    warning(Warn::Perf, toks_[name_at].loc(), "the loop variable '{}' is a copy of each '{}'", n,
            Types::display(v->ty));
}

void Parser::check_return_move() {
    if (in_runtime() || soft_depth > 0 || !fn_ || fn_->inst_depth || pos_ + 6 >= toks_.size()) return;
    usize k = pos_;
    if (toks_[k].kind == Tok::Ident && toks_[k].sym == S_std && toks_[k + 1].kind == Tok::ColonColon)
        k += 2;
    if (toks_[k].kind != Tok::Ident || interner().name(toks_[k].sym) != "move" || toks_[k + 1].kind != Tok::LParen
        || toks_[k + 2].kind != Tok::Ident || toks_[k + 3].kind != Tok::RParen || toks_[k + 4].kind != Tok::Semi)
        return;
    const Entry* e = lookup(toks_[k + 2].sym);
    if (!e || e->kind != EntryKind::Var) return;
    Var* v = static_cast<Var*>(e->p);
    Type* rt = fn_->ty ? fn_->ty->base : nullptr;
    if (!v || !rt) return;
    Type* vt = v->ty->kind == TypeKind::Ref && v->ty->copy_in ? v->ty->base : v->ty;
    if (!costly_copy(vt) || vt->kind != rt->kind || vt->sd != rt->sd) return;
    if (vt->is_vector() && !same_type_cv(vt, rt)) return;
    if (!contains(fn_->locals, v)) return;
    bool param = contains(fn_->params, v);
    StringView n = interner().name(v->name);
    String text = diag_source_between(toks_[pos_].loc(), toks_[k + 4].loc());
    diag_span(toks_[pos_].loc(), u32(text.size()));
    diag_label(param ? "a parameter is moved from on return anyway" : "this disables the return value optimization");
    diag_help("write 'return {};'", n);
    warning(Warn::Perf, toks_[pos_].loc(), param ? "redundant 'std::move' in a return statement"
                                                 : "'std::move' of a local in a return statement prevents copy elision");
}

void Parser::check_endl_in_loop(usize from) {
    if (in_runtime() || soft_depth > 0 || !fn_ || from >= toks_.size()) return;
    Tok k = toks_[from].kind;
    if (k != Tok::KwFor && k != Tok::KwWhile && k != Tok::KwDo) return;
    static const u32 endl = interner().intern("endl");
    for (usize j = from; j < pos_ && j + 1 < toks_.size(); ++j)
        if (toks_[j].kind == Tok::Ident && toks_[j].sym == endl && j >= 2 && toks_[j - 1].kind == Tok::ColonColon
            && toks_[j - 2].kind == Tok::Ident && toks_[j - 2].sym == S_std) {
            diag_span(toks_[j - 2].loc(), 9);
            diag_label("flushes the stream on every iteration");
            diag_help("write '\\n' instead (the stream is flushed at exit, or call std::flush once after the loop)");
            warning(Warn::Perf, toks_[j - 2].loc(), "'std::endl' in a loop");
            return;
        }
}

void Parser::check_value_params(Func* f, usize name_at) {
    for (usize k = name_at; k < pos_ && k < toks_.size(); ++k)
        if (toks_[k].kind == Tok::Ident && interner().name(toks_[k].sym).starts_with("co_")) return;
    if (f->ty && f->ty->base && f->ty->base->is_struct() && f->ty->base->sd
        && interner().name(f->ty->base->sd->name).find("generator") != StringView::npos)
        return;
    for (usize i = f->hidden; i < f->params.size(); ++i) {
        Var* p = f->params[i];
        if (!p || !p->name || p == f->va || p->name == S_this || !p->ty) continue;
        Type* pt = p->ty->kind == TypeKind::Ref && p->ty->copy_in ? p->ty->base : p->ty;
        if (!costly_copy(pt)) continue;
        usize decl = SIZE_MAX;
        for (usize k = name_at; k < pos_ && k < toks_.size(); ++k)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == p->name) {
                decl = k;
                break;
            }
        if (decl == SIZE_MAX || toks_[decl - 1].kind == Tok::Amp || toks_[decl - 1].kind == Tok::AmpAmp
            || toks_[decl - 1].kind == Tok::Star)
            continue;
        if (!only_read(p->name, decl + 1, pos_)) continue;
        usize from = decl;
        while (from > 0 && toks_[from - 1].kind != Tok::LParen && toks_[from - 1].kind != Tok::Comma) --from;
        String text = diag_source_between(toks_[from].loc(), toks_[decl + 1].loc());
        StringView n = interner().name(p->name);
        String ty = text.size() > n.size() ? text.substr(0, text.size() - n.size()) : String();
        while (!ty.empty() && ty.back() == ' ') ty.pop_back();
        if (ty.empty()) continue;
        diag_span(toks_[from].loc(), u32(text.size()));
        diag_label("copied on every call, never modified");
        diag_help("take it as 'const {}& {}'", ty, n);
        warning(Warn::Perf, toks_[decl].loc(), "parameter '%.*s' is passed by value (%u bytes%s)", int(n.size()), n.data(),
                pt->size, pt->size <= 64 || pt->is_owning() ? " + what it owns" : "");
    }
}

namespace {
String tok_text(const Vec<Token>& t, usize a, usize b) {
    if (b + 1 >= t.size() || t[a].line != t[b].line) return "";
    if (t[b + 1].line == t[b].line) return diag_source_between(t[a].loc(), t[b + 1].loc());
    StringView ln;
    if (!diag_source_line(t[a].line, &ln) || t[a].col == 0 || t[a].col - 1 > ln.size()) return "";
    StringView r = ln.substr(t[a].col - 1);
    while (!r.empty() && (r.back() == ' ' || r.back() == '\t' || r.back() == '\r')) r.remove_suffix(1);
    return String(r);
}
bool tok_ident(const Token& t, StringView n) { return t.kind == Tok::Ident && interner().name(t.sym) == n; }
bool same_tok(const Token& a, const Token& b) {
    if (a.kind != b.kind) return false;
    if (a.kind == Tok::Ident) return a.sym == b.sym;
    if (a.kind == Tok::IntLit) return a.ival == b.ival && a.spelling == b.spelling;
    return a.kind == Tok::Dot || a.kind == Tok::Arrow || a.kind == Tok::ColonColon;
}
bool plain_key(const Vec<Token>& t, usize a, usize b) {
    if (a >= b) return false;
    for (usize k = a; k < b; ++k) {
        Tok q = t[k].kind;
        if (q != Tok::Ident && q != Tok::Dot && q != Tok::Arrow && q != Tok::ColonColon && q != Tok::IntLit)
            return false;
    }
    return true;
}
usize closing(const Vec<Token>& t, usize k, usize end) {
    usize c = bracket_close(t.data(), t.size(), k);
    return c < end && t[c].kind != Tok::Eof ? c : SIZE_MAX;
}
}

static bool copy_observable(const Type* t, int depth) {
    while (t->kind == TypeKind::Array) t = t->base;
    if (!t->is_class() || !t->sd || depth > 8) return false;
    const StructDef* sd = t->sd;
    if (sd->dtor && !sd->dtor->implicit && !sd->dtor->defaulted && !sd->dtor->runtime) return true;
    for (Func* m : sd->methods) {
        if (!m->is_ctor || m->implicit || m->defaulted || m->runtime || !m->ty || m->ty->params.empty()) continue;
        const auto& ps = m->ty->params;
        Type* last = ps.back();
        usize n = ps.size() - (ps.size() == 2 && ps[0]->is_ptr() && ps[0]->base && Types::unqual(ps[0]->base)->sd == sd);
        if (n == 1 && last->kind == TypeKind::Ref && Types::unqual(last->base)->sd == sd) return true;
    }
    for (const BaseSpec& b : sd->bases)
        if (copy_observable(b.ty, depth + 1)) return true;
    return any_of(sd->fields,
                               [&](const Field& f) { return !f.variant && copy_observable(f.ty, depth + 1); });
}

void Parser::check_costly_statement(usize at) {
    if (in_runtime() || soft_depth > 0 || !fn_ || fn_->inst_depth || fn_->runtime || at + 5 >= pos_
        || pos_ > toks_.size())
        return;
    if (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd && fn_->cls->sd->tmpl) return;
    const Vec<Token>& t = toks_;
    auto var_of = [&](usize k) -> Var* {
        if (t[k].kind != Tok::Ident || (k > 0 && (t[k - 1].kind == Tok::Dot || t[k - 1].kind == Tok::Arrow
                                                  || t[k - 1].kind == Tok::ColonColon)))
            return nullptr;
        return global_named(t[k].sym);
    };
    auto obj_type = [](Var* v) { return unref(v->ty); };
    if (!cont_depth_.empty() && warn_on(Warn::StringConcatLoop) && t[at].kind == Tok::Ident
        && t[at + 1].kind == Tok::Assign && t[at + 2].kind == Tok::Ident && t[at + 2].sym == t[at].sym
        && t[at + 3].kind == Tok::Plus && t[pos_ - 1].kind == Tok::Semi) {
        Var* v = var_of(at);
        if (v && obj_type(v)->is_string() && !(v->cv & Var::obj_const)) {
            Vec<Pair<usize, usize>> terms;
            usize from = at + 4;
            bool simple = true;
            for (usize k = from; k < pos_ - 1; k = top_next(k)) {
                Tok q = t[k].kind;
                if (q == Tok::Plus) {
                    terms.push_back({from, k}), from = k + 1;
                    continue;
                }
                if (!opens(q) && !closes(q) && q != Tok::Ident && q != Tok::Dot && q != Tok::Arrow
                    && q != Tok::ColonColon && q != Tok::StrLit && q != Tok::CharLit && q != Tok::IntLit)
                    simple = false;
            }
            terms.push_back({from, pos_ - 1});
            for (auto [a, b] : terms) simple &= a < b && t[a].line == t[at].line && t[b].line == t[at].line;
            String rhs = simple ? tok_text(t, at + 4, pos_ - 2) : String();
            StringView n = interner().name(t[at].sym);
            if (!rhs.empty()) {
                String whole = tok_text(t, at + 1, pos_ - 2);
                diag_span(t[at + 1].loc(), u32(whole.size()));
                if (terms.size() == 1) {
                    diag_help("append in place: '{} += {};'", n, rhs);
                    String fixed = String(n) + " += " + rhs;
                    String stmt = tok_text(t, at, pos_ - 2);
                    static const u32 op_plus = interner().intern("operator+");
                    const Entry* op = lookup(op_plus);
                    bool user_plus = op && op->kind == EntryKind::Func && !static_cast<Func*>(op->p)->runtime;
                    user_plus = user_plus || any_of(prog_.funcs, [&](const Func* f) {
                        return !f->runtime && interner().name(f->name).ends_with("operator+");
                    });
                    if (!stmt.empty() && !user_plus) diag_fix_replace(t[at].loc(), u32(stmt.size()), fixed.c_str());
                } else {
                    bool self = false;
                    for (usize k = at + 4; k < pos_ - 1; ++k) self |= t[k].kind == Tok::Ident && t[k].sym == t[at].sym;
                    String h;
                    for (auto [a, b] : terms) {
                        String term = tok_text(t, a, b - 1);
                        h += (h.empty() ? "" : " ") + String(n) + " += " + term + ";";
                    }
                    if (self) diag_help("append in place with '+='");
                    else diag_help("append in place: '{}'", h);
                }
                warning(Warn::StringConcatLoop, t[at + 1].loc(), "'{} = {} + ...' builds a new string each iteration",
                        n, n);
            }
        }
    }
    if (warn_on(Warn::PointlessMove) && t[at].kind == Tok::Ident && t[at + 1].kind == Tok::Dot
        && (tok_ident(t[at + 2], "push_back") || tok_ident(t[at + 2], "emplace_back")) && t[at + 3].kind == Tok::LParen
        && t[at + 4].kind == Tok::Ident && (t[at + 5].kind == Tok::LParen || t[at + 5].kind == Tok::LBrace)) {
        usize c = closing(t, at + 5, pos_);
        Var* v = var_of(at);
        const Entry* e = lookup(t[at + 4].sym);
        Type* vt = v ? obj_type(v) : nullptr;
        if (c != SIZE_MAX && c + 2 == pos_ - 1 && t[c + 1].kind == Tok::RParen && t[c + 2].kind == Tok::Semi && vt
            && vt->is_vector() && !(v->cv & Var::obj_const) && e && e->kind == EntryKind::Type
            && t[at].line == t[c + 1].line) {
            Type* et = static_cast<Type*>(e->p);
            Type* elem = Types::unqual(vt->base);
            bool ok = et && et->is_class() && et->sd && Types::unqual(et) == elem && !et->sd->tmpl && !et->sd->std_string;
            bool user_ctor = false, list_ctor = false;
            if (ok)
                for (Func* m : et->sd->methods)
                    if (m->is_ctor && !m->implicit && m->loc.line) {
                        user_ctor = true;
                        ok = ok && !m->access;
                        for (usize i = m->hidden; i < m->params.size(); ++i)
                            if (m->params[i] && Types::display(m->params[i]->ty).find("initializer_list") != String::npos)
                                list_ctor = true;
                    }
            ok = ok && user_ctor && !(t[at + 5].kind == Tok::LBrace && list_ctor)
                && et->sd->def_pos >= user_start_;
            for (usize k = at + 6; ok && k < c; ++k) {
                ok = !(t[k].kind == Tok::Ident && t[k].sym == t[at].sym) && t[k].kind != Tok::LBrace;
                bool alone = (t[k - 1].kind == Tok::Comma || k == at + 6)
                    && (t[k + 1].kind == Tok::Comma || k + 1 == c);
                if (alone && ((t[k].kind == Tok::IntLit && t[k].ival == 0) || tok_ident(t[k], "NULL"))) ok = false;
                const Entry* arg = alone && t[k].kind == Tok::Ident ? lookup(t[k].sym) : nullptr;
                if (arg && arg->kind == EntryKind::Func) ok = false;
            }
            if (ok) {
                String args = c > at + 6 ? tok_text(t, at + 6, c - 1) : String();
                String call = tok_text(t, at + 2, c + 1);
                StringView vn = interner().name(t[at].sym), mn = interner().name(t[at + 2].sym);
                if (!call.empty() && (c == at + 6 || !args.empty())) {
                    String shown =
                        call.size() <= 48 ? call : String(mn) + "(" + tok_text(t, at + 4, at + 4) + "(...))";
                    diag_span(t[at + 2].loc(), u32(call.size()));
                    diag_help("'{}.emplace_back({});'", vn, args);
                    bool observable = copy_observable(et, 0);
                    String fixed = "emplace_back(" + args + ")";
                    if (!observable) diag_fix_replace(t[at + 2].loc(), u32(call.size()), fixed.c_str());
                    warning_printf(Warn::PointlessMove, t[at + 2].loc(),
                            mn == "push_back" ? "'%s' builds a temporary and moves it"
                                              : "'%s' builds a temporary and moves it: emplace_back gains nothing",
                            shown.c_str());
                }
            }
        }
    }
    if (warn_on(Warn::DoubleLookup) && t[at].kind == Tok::KwIf && t[at + 1].kind == Tok::LParen
        && t[at + 2].kind == Tok::Ident && t[at + 3].kind == Tok::Dot && t[at + 4].kind == Tok::Ident
        && t[at + 5].kind == Tok::LParen) {
        StringView how = interner().name(t[at + 4].sym);
        usize kc = closing(t, at + 5, pos_), cond_end = closing(t, at + 1, pos_);
        Var* v = var_of(at + 2);
        Type* mt = v ? obj_type(v) : nullptr;
        String mtn = mt && mt->is_class() ? Types::display(mt) : String();
        bool map = mtn.starts_with("std::map<") || mtn.starts_with("std::unordered_map<");
        if (kc != SIZE_MAX && cond_end != SIZE_MAX && map && plain_key(t, at + 6, kc)) {
            usize first_end = SIZE_MAX;
            if ((how == "count" || how == "contains") && kc + 1 == cond_end) first_end = kc;
            else if (how == "find" && t[kc + 1].kind == Tok::Ne && t[kc + 2].kind == Tok::Ident
                     && t[kc + 2].sym == t[at + 2].sym && t[kc + 3].kind == Tok::Dot && tok_ident(t[kc + 4], "end")
                     && t[kc + 5].kind == Tok::LParen && t[kc + 6].kind == Tok::RParen && kc + 7 == cond_end)
                first_end = kc + 6;
            usize klen = kc - (at + 6);
            for (usize k = cond_end + 1; first_end != SIZE_MAX && k + klen + 2 < pos_; ++k) {
                if (t[k].kind == Tok::KwElse) break;
                if (t[k].kind != Tok::Ident) continue;
                if (t[k].sym == t[at + 2].sym && t[k - 1].kind != Tok::Dot && t[k - 1].kind != Tok::Arrow) {
                    usize ks = SIZE_MAX, ke = 0;
                    if (t[k + 1].kind == Tok::LBrack) ks = k + 2, ke = closing(t, k + 1, pos_);
                    else if (t[k + 1].kind == Tok::Dot && tok_ident(t[k + 2], "at") && t[k + 3].kind == Tok::LParen)
                        ks = k + 4, ke = closing(t, k + 3, pos_);
                    bool same = ks != SIZE_MAX && ke != SIZE_MAX && ke - ks == klen;
                    for (usize i = 0; same && i < klen; ++i) same = same_tok(t[ks + i], t[at + 6 + i]);
                    if (!same) break;
                    String first = tok_text(t, at + 2, first_end), second = tok_text(t, k, ke);
                    String key = tok_text(t, at + 6, kc - 1);
                    StringView mn = interner().name(t[at + 2].sym);
                    if (first.empty() || second.empty() || key.empty()) break;
                    diag_secondary(t[at + 2].loc(), u32(first.size()), "first lookup");
                    diag_span(t[k].loc(), u32(second.size()));
                    diag_label("second lookup");
                    if (t[cond_end + 1].kind == Tok::KwReturn && t[ke + 1].kind == Tok::Semi && cond_end + 2 == k)
                        diag_help("'if (auto it = {}.find({}); it != {}.end()) return it->second;'", mn, key, mn);
                    else
                        diag_help("'if (auto it = {}.find({}); it != {}.end())', then use 'it->second'",
                                  mn, key, mn);
                    warning(Warn::DoubleLookup, t[k].loc(), "'{}' is searched twice for '{}'", mn, key);
                    break;
                }
                bool in_key = false;
                for (usize i = at + 6; i < kc; ++i) in_key |= t[i].kind == Tok::Ident && t[i].sym == t[k].sym;
                if (in_key) {
                    Tok a = t[k + 1].kind, b = t[k - 1].kind;
                    if (a == Tok::Assign || (a >= Tok::PlusEq && a <= Tok::ShrEq) || a == Tok::PlusPlus
                        || a == Tok::MinusMinus || b == Tok::PlusPlus || b == Tok::MinusMinus || b == Tok::Amp
                        || ((b == Tok::LParen || b == Tok::Comma) && (a == Tok::RParen || a == Tok::Comma) && !call_arg_read(k)))
                        break;
                }
            }
        }
    }
}

void Parser::check_pointless_move(usize move_at) {
    if (in_runtime() || soft_depth > 0 || !fn_ || fn_->inst_depth || fn_->runtime || move_at + 3 >= toks_.size())
        return;
    if (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd && fn_->cls->sd->tmpl) return;
    if (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd && fn_->cls->sd->is_closure) {
        Func* o = fn_->cls->sd->closure_of;
        if (o && (o->inst_depth || (o->cls && o->cls->is_struct() && o->cls->sd && o->cls->sd->tmpl))) return;
    }
    const Vec<Token>& t = toks_;
    usize s = move_at;
    if (s >= 2 && t[s - 1].kind == Tok::ColonColon && tok_ident(t[s - 2], "std")) s -= 2;
    else return;
    if (t[move_at + 1].kind != Tok::LParen || t[move_at + 2].kind != Tok::Ident || t[move_at + 3].kind != Tok::RParen)
        return;
    Tok after = t[move_at + 4].kind, before = s > 0 ? t[s - 1].kind : Tok::Eof;
    bool sink = false;
    if (before == Tok::Assign && after == Tok::Semi) {
        sink = true;
        for (usize k = s - 1; sink && k-- > 0 && t[k].kind != Tok::Semi && t[k].kind != Tok::LBrace
                              && t[k].kind != Tok::RBrace;)
            sink = t[k].kind != Tok::Amp && t[k].kind != Tok::AmpAmp && !tok_ident(t[k], "decltype")
                && t[k].kind != Tok::LParen;
    } else if (t[s - 1].kind == Tok::KwReturn) {
        Type* rt = fn_->ty ? fn_->ty->base : nullptr;
        sink = after == Tok::Semi && rt && rt->kind != TypeKind::Ref && rt->kind != TypeKind::Void;
    } else if (before == Tok::LParen && after == Tok::RParen && s >= 2) {
        sink = tok_ident(t[s - 2], "push_back") || tok_ident(t[s - 2], "emplace_back") || tok_ident(t[s - 2], "insert")
            || tok_ident(t[s - 2], "push");
    }
    if (!sink) return;
    for (Type* c = fn_->cls; c && c->is_struct() && c->sd; c = c->sd->outer)
        if (c->sd->tmpl || c->sd->spec_of) return;
    const Entry* e = lookup(t[move_at + 2].sym);
    if (!e || e->kind != EntryKind::Var) return;
    Var* v = static_cast<Var*>(e->p);
    if (!v || !v->ty || v->is_temp) return;
    bool ref = v->ty->kind == TypeKind::Ref;
    Type* ot = ref ? v->ty->base : v->ty;
    if (is_dependent(ot) || ot->kind == TypeKind::Array || ot->kind == TypeKind::Func || ot->kind == TypeKind::Void)
        return;
    bool is_c = ((v->cv & Var::obj_const) || v->is_const || (ot->cv & Type::cv_const)
                 || (ref && (v->ty->pcv & Type::cv_const)))
        && !ot->is_ptr();
    bool trivial = ot->is_arith();
    if (!is_c && !trivial) return;
    if (is_c && !trivial && !(ot->is_struct() && ot->sd)) return;
    StringView n = interner().name(v->name);
    String ty = Types::display(ot);
    if (is_c && !ty.starts_with("const ")) ty = "const " + ty;
    String decl = ty + (ref ? (v->ty->rref ? "&&" : "&") : "") + " " + String(n);
    String text = tok_text(t, s, move_at + 3);
    if (text.empty()) return;
    diag_span(t[s].loc(), u32(text.size()));
    if (is_c) diag_label("'{}' is const", n);
    else diag_label("'{}' is trivially copyable", ty);
    warning(Warn::PointlessMove, t[s].loc(), "'std::move' on '{}' copies anyway", decl);
}

void Parser::check_range_conv(Type* decl_ty, Expr* el) {
    if (in_runtime() || soft_depth > 0 || !fn_ || fn_->inst_depth || fn_->runtime || decl_ty->kind != TypeKind::Ref)
        return;
    if (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd && fn_->cls->sd->tmpl) return;
    Type* b = decl_ty->base;
    if (!decl_ty->rref && !(decl_ty->pcv & Type::cv_const) && !(b->cv & Type::cv_const)) return;
    Type* et = el->ty;
    if (!b->is_class() || !et || !et->is_class() || Types::unqual(b) == Types::unqual(et) || is_dependent(b) || is_dependent(et))
        return;
    if (!ref_binds_converted(Types::unqual(b), el)) return;
    usize from = range_decl_at_, name_at = from;
    while (name_at < pos_ && toks_[name_at].kind != Tok::Colon) ++name_at;
    if (name_at >= pos_ || name_at < from + 2) return;
    usize amp = name_at - 2;
    if (toks_[amp].kind != Tok::Amp && toks_[amp].kind != Tok::AmpAmp) return;
    usize ts = from;
    if (toks_[ts].kind == Tok::KwConst) ++ts;
    String ty = tok_text(toks_, ts, amp);
    usize r0 = name_at + 1, r1 = r0;
    for (int d = 0; r1 < toks_.size() && (d || toks_[r1].kind != Tok::RParen); ++r1)
        d += (toks_[r1].kind == Tok::LParen) - (toks_[r1].kind == Tok::RParen);
    String range = r1 > r0 ? tok_text(toks_, r0, r1 - 1) : String();
    if (ty.empty() || range.empty()) return;
    StringView n = interner().name(toks_[name_at - 1].sym);
    diag_span(toks_[ts].loc(), u32(ty.size()));
    diag_label("binds a converted temporary");
    if (et->sd && Types::display(et).starts_with("std::pair<const "))
        diag_help("use 'const auto& {}', or 'const auto& [key, value]'", n);
    else diag_help("use 'const auto& {}'", n);
    warning(Warn::RangeLoopCopy, toks_[ts].loc(), "each element of '{}' is copied: its elements are '{}'", range,
            Types::display(et));
}

void Parser::check_trivial_dtor(Type* st, usize from, usize to) {
    StructDef* sd = st->sd;
    if (sd->polymorphic || !sd->vbases.empty() || sd->local_class || sd->is_closure) return;
    for (const BaseSpec& b : sd->bases)
        if (!trivially_destructible(b.ty)) return;
    for (const Field& f : sd->fields) {
        Type* ft = f.ty;
        while (ft && ft->kind == TypeKind::Array) ft = ft->base;
        if (!ft || ft->kind == TypeKind::Ref || !trivially_destructible(ft)) return;
    }
    int d = toks_[from].kind == Tok::LBrace ? 0 : 1;
    for (usize k = from; k + 5 <= to && k + 5 < toks_.size(); ++k) {
        Tok q = toks_[k].kind;
        d += nesting(q);
        if (d != 1 || q != Tok::Tilde || toks_[k + 1].kind != Tok::Ident || toks_[k + 1].sym != sd->name) continue;
        if (toks_[k + 2].kind != Tok::LParen || toks_[k + 3].kind != Tok::RParen) return;
        usize j = k + 4;
        if (toks_[j].kind == Tok::KwNoexcept && toks_[j + 1].kind != Tok::LParen) ++j;
        if (toks_[j].kind != Tok::LBrace || toks_[j + 1].kind != Tok::RBrace) return;
        for (usize p = k; p-- > from && toks_[p].kind != Tok::Semi && toks_[p].kind != Tok::RBrace
                          && toks_[p].kind != Tok::LBrace && toks_[p].kind != Tok::Colon;)
            if (tok_ident(toks_[p], "virtual") || toks_[p].kind == Tok::KwConstexpr) return;
        String text = tok_text(toks_, k, j + 1);
        String body = tok_text(toks_, j, j + 1);
        if (text.empty() || body.empty()) return;
        StringView n = interner().name(sd->name);
        diag_span(toks_[k].loc(), u32(text.size()));
        diag_help("remove it or write '~{}() = default;' so arrays and vectors of '{}' need no destructor loop",
                  n, n);
        diag_fix_replace(toks_[j].loc(), u32(body.size()), "= default;");
        warning(Warn::TrivialDtor, toks_[k].loc(), "the empty destructor makes '{}' non-trivially destructible",
                n);
        return;
    }
}

bool Parser::nothrow_move_type(Type* t) {
    if (!t) return false;
    if (t->is_scalar() || t->is_owning()) return true;
    if (!t->is_class() || !t->sd || !t->sd->complete) return false;
    if (trivially_copyable(t)) return true;
    String n = Types::display(t);
    return n.starts_with("std::unique_ptr<") || n.starts_with("std::shared_ptr<");
}

void Parser::check_noexcept_moves() {
    for (auto& [st, range] : nx_classes_) {
        StructDef* sd = st->sd;
        if (!Types::has_vector(st) || !sd->bases.empty() || sd->sm.del(SmCopyCtor)) continue;
        for (const Field& f : sd->fields)
            if (!nothrow_move_type(f.ty) || f.init_throws || (f.init && !no_throw(f.init))) goto next_class;
        {
            usize from = range.first, to = range.second;
            u32 cn = sd->name;
            bool copy_ctor = false;
            DeclToks mvd;
            for (Func* m : sd->methods) {
                SpecialMember sk = m->implicit ? SpecialMember::None : special_member_kind(sd, m);
                if (sk != SpecialMember::CopyCtor && sk != SpecialMember::MoveCtor) continue;
                DeclToks dt = decl_toks(m);
                Type* p = m->ty->params[m->hidden];
                if (dt.name <= from || dt.name >= to || m->ty->params.size() != m->hidden + 1u
                    || p->pcv != (sk == SpecialMember::CopyCtor ? Type::cv_const : 0))
                    continue;
                if (sk == SpecialMember::CopyCtor) copy_ctor |= !(toks_[dt.rparen + 1].kind == Tok::Assign
                                                                   && tok_ident(toks_[dt.rparen + 2], "delete"));
                else mvd = dt;
            }
            if (!mvd.name || !copy_ctor) continue;
            usize mv = mvd.name, close = mvd.rparen;
            usize k = close + 1;
            if (toks_[k].kind != Tok::Colon && toks_[k].kind != Tok::LBrace) continue;
            auto field = [&](u32 sym) -> const Field* {
                for (const Field& f : sd->fields)
                    if (f.name == sym) return &f;
                return nullptr;
            };
            auto plain = [&](usize a, usize b) {
                for (usize i = a; i < b; ++i) {
                    Tok q = toks_[i].kind;
                    if (q == Tok::LParen || q == Tok::RParen || q == Tok::LBrace || q == Tok::RBrace
                        || q == Tok::LBrack || tok_ident(toks_[i], "new") || tok_ident(toks_[i], "throw")
                        || tok_ident(toks_[i], "delete") || tok_ident(toks_[i], "operator")
                        || q == Tok::Semi || q == Tok::Comma || is_assign_or_incdec(q) || q == Tok::Shl)
                        return false;
                    if (keyword_text(q) && q != Tok::KwNullptr && q != Tok::KwTrue
                        && q != Tok::KwFalse)
                        return false;
                }
                return a < b;
            };
            bool ok = true;
            if (toks_[k].kind == Tok::Colon) {
                ++k;
                while (ok) {
                    const Field* f = toks_[k].kind == Tok::Ident ? field(toks_[k].sym) : nullptr;
                    if (!f || (toks_[k + 1].kind != Tok::LParen && toks_[k + 1].kind != Tok::LBrace)) {
                        ok = false;
                        break;
                    }
                    usize e = closing(toks_, k + 1, to);
                    if (e == SIZE_MAX) {
                        ok = false;
                        break;
                    }
                    usize a = k + 2;
                    if (tok_ident(toks_[a], "std") && toks_[a + 1].kind == Tok::ColonColon && tok_ident(toks_[a + 2], "move")
                        && toks_[a + 3].kind == Tok::LParen && closing(toks_, a + 3, to) == e - 1)
                        ok = plain(a + 4, e - 1);
                    else ok = (f->ty->is_scalar() || trivially_copyable(f->ty)) && plain(a, e);
                    k = e + 1;
                    if (toks_[k].kind == Tok::Comma) ++k;
                    else break;
                }
                if (toks_[k].kind != Tok::LBrace) ok = false;
            }
            usize end = ok ? closing(toks_, k, to + 1) : SIZE_MAX;
            if (end == SIZE_MAX) continue;
            for (usize i = k + 1; ok && i < end;) {
                usize j = i;
                while (j < end && toks_[j].kind != Tok::Semi) ++j;
                usize eq = i;
                while (eq < j && toks_[eq].kind != Tok::Assign) ++eq;
                Tok a = toks_[i].kind, z = j > i ? toks_[j - 1].kind : Tok::Eof;
                if (eq == j && (a == Tok::PlusPlus || a == Tok::MinusMinus)) ok = j < end && plain(i + 1, j);
                else if (eq == j && (z == Tok::PlusPlus || z == Tok::MinusMinus)) ok = j < end && plain(i, j - 1);
                else ok = j < end && eq < j && plain(i, eq) && plain(eq + 1, j);
                i = j + 1;
            }
            if (!ok) continue;
            String text = tok_text(toks_, mv, close);
            StringView n = interner().name(cn);
            if (text.empty()) continue;
            diag_span(toks_[mv].loc(), u32(text.size()));
            diag_label("throws nothing");
            diag_help("mark it 'noexcept'");
            diag_fix_insert_after(toks_[close].loc(), " noexcept");
            u32 src = toks_[close - 1].kind == Tok::Ident ? toks_[close - 1].sym : 0;
            for (usize i = k + 1; i < end; ++i)
                if ((i == k + 1 || toks_[i - 1].kind == Tok::Semi)
                    && !(toks_[i].kind == Tok::Ident && toks_[i].sym == src && toks_[i + 1].kind == Tok::Dot)) {
                    diag_fix_suggest_only();
                    break;
                }
            warning(Warn::NoexceptMove, toks_[mv].loc(),
                    "'{}({}&&)' is not noexcept, so std::vector<{}> copies instead of moving when it grows",
                    n, n, n);
        }
    next_class:;
    }
}

static Func* const sole_user_many = reinterpret_cast<Func*>(uptr{1});

void Parser::note_user_of(Func* f) {
    if (soft_depth > 0) return;
    Func* by = fn_ && !in_runtime() && fn_ != global_init_ ? fn_ : sole_user_many;
    if (!f->sole_user) f->sole_user = by;
    else if (f->sole_user != by) f->sole_user = sole_user_many;
}

void report_unused_functions(const Program& prog, const UnorderedSet<const Func*>& reached) {
    Vec<const Func*> dead;
    for (const Func* f : prog.funcs) {
        if (!f || f->runtime || f->constexpr_kind != 1 || (!f->body && !f->lazy) || f == prog.main || !f->loc.line) continue;
        if (f->is_virtual || f->is_ctor || f->defaulted || f->dispatch_of() || f->inst_depth || reached.contains(f))
            continue;
        if (f->referenced && (!f->sole_user || f->sole_user == sole_user_many)) continue;
#if FTLC_CUDA
        if (Cuda::on() && Cuda::needed_elsewhere(f)) continue;
#endif
        bool tmpl_member = false;
        for (const Type* c = f->cls; c && c->is_struct() && c->sd && !tmpl_member; c = c->sd->outer)
            tmpl_member = c->sd->tmpl != nullptr;
        if (tmpl_member) continue;
        StringView n = interner().name(f->name);
        if (n.empty() || n.find_first_of("<~") != StringView::npos || n.find("operator") != StringView::npos
            || n.starts_with("__") || n == "main")
            continue;
        if (usize c = n.find("::"); c != StringView::npos && Plugin::find(n.substr(0, c))
            && diag_source_text(f->loc, f->loc) != n.substr(n.rfind("::") + 2))
            continue;
        StringView m = f->method ? interner().name(f->method) : n;
        if (m.starts_with("await_") || m.ends_with("_suspend") || m == "get_return_object" || m == "return_value"
            || m == "return_void" || m == "yield_value" || m == "unhandled_exception" || m == "get")
            continue;
        dead.push_back(f);
    }
    UnorderedSet<const Func*> dead_set(dead.begin(), dead.end());
    for (bool changed = true; changed;) {
        changed = false;
        usize w = 0;
        for (const Func* f : dead) {
            bool keep = !f->referenced || dead_set.contains(f->sole_user);
            if (keep) dead[w++] = f;
            else dead_set.erase(f), changed = true;
        }
        dead.resize(w);
    }
    if (dead.empty()) return;
    sort(dead, [](const Func* a, const Func* b) {
        return a->loc.line != b->loc.line ? a->loc.line < b->loc.line : a->loc.col < b->loc.col;
    });
    Vec<const Func*> shown;
    for (const Func* f : dead) {
        if (!shown.empty() && shown.back()->loc.line == f->loc.line && shown.back()->loc.col == f->loc.col) continue;
        if (diag_line_in_header(f->loc.line)) continue;
        if (diag_in_expansion(f->loc)) continue;
        if (diag_pragma_ignores(Warn::UnusedFunction, f->loc)) continue;
        if (diag_pragma_errors(Warn::UnusedFunction, f->loc)
            && (!(f->attrs & FnAttr::Internal) || f->cls || f->referenced || f->declared_inline))
            continue;
        static const char* const keep[] = {"used", "__used__", "unused", "__unused__", "maybe_unused", "constructor",
            "__constructor__", "destructor", "__destructor__", "weak", "__weak__"};
        if (any_of(keep, [&](const char* w) {
                return diag_source_find_word(f->loc.line, w) != 0;
            }))
            continue;
        if (f->loc.line > 1 && diag_source_line_has(f->loc.line - 1, "__attribute__")) continue;
        shown.push_back(f);
    }
    if (shown.empty()) return;
    auto name_of = [](const Func* f) { return without_unnamed_ns(String(interner().name(f->name))); };
    auto name_loc = [](const Func* f) {
        StringView m = interner().name(f->method ? f->method : f->name);
        if (usize c = m.rfind("::"); c != StringView::npos) m.remove_prefix(c + 2);
        for (u32 l = f->loc.line; l > 0 && l + 3 > f->loc.line; --l)
            if (u32 c = diag_source_find_word(l, m)) return SrcLoc{l, c};
        return f->loc;
    };
    String first = name_of(shown[0]);
    constexpr usize max_notes = 6;
    const char* file0 = "";
    u32 l0 = 0;
    diag_line_file(shown[0]->loc.line, &file0, &l0);
    String f0 = file0;
    for (usize i = 1; i < shown.size() && i <= max_notes; ++i) {
        const char* fi = "";
        u32 li = 0;
        diag_line_file(shown[i]->loc.line, &fi, &li);
        if (f0 == fi)
            diag_secondary(name_loc(shown[i]), 0, "'{}' is never called either", name_of(shown[i]));
        else
            diag_note_at(name_loc(shown[i]), "'%s' (%s:%u) is never called either", name_of(shown[i]).c_str(), fi, li);
    }
    if (shown.size() > max_notes + 1)
        diag_help("remove them, or call them (%zu more not shown)", shown.size() - max_notes - 1);
    else
        diag_help("remove {}, or call {}", shown.size() == 1 ? "it" : "them", shown.size() == 1 ? "it" : "them");
    SrcLoc at = name_loc(shown[0]);
    if (shown.size() == 1)
        warning(Warn::UnusedFunction, at, "function '{}' is never called in the program", first);
    else
        warning(Warn::UnusedFunction, at, "%zu functions are never called in the program", shown.size());
}

void report_inline_notes(const Program& prog, Vec<IR::InlineNote> notes) {
    if (notes.empty()) return;
    UnorderedMap<String, const Func*> by_name;
    auto system_line = [](u32 line) {
        const char* file;
        u32 l;
        return diag_line_in_header(line) && diag_line_file(line, &file, &l) && std::strncmp(file, "/usr/", 5) == 0;
    };
    for (const Func* f : prog.funcs)
        if (f && !f->runtime && f->loc.line && !system_line(f->loc.line))
            by_name.emplace(String(interner().name(f->name)), f);
    auto clean = [](String n) { return without_unnamed_ns(std::move(n)); };
    auto call_site = [](const Func* caller, StringView m) {
        if (usize c = m.rfind("::"); c != StringView::npos) m.remove_prefix(c + 2);
        SrcLoc at = caller->def_loc.line ? caller->def_loc : caller->loc, first{};
        for (u32 l = at.line; l < at.line + 400; ++l)
            if (u32 c = diag_source_find_word(l, m); c && !(l == at.line && c <= at.col)) {
                if (!first.line) first = {l, c};
                bool loop = false;
                for (u32 b = l; b + 3 > l && b >= at.line && !loop; --b)
                    loop = diag_source_line_has(b, "for (") || diag_source_line_has(b, "while (");
                if (loop) {
                    first = {l, c};
                    break;
                }
            }
        if (first.line) at = first;
        diag_span(at, u32(m.size()));
        return at;
    };
    {
        Vec<const IR::InlineNote*> ai;
        for (const IR::InlineNote& n : notes)
            if (n.why) ai.push_back(&n);
        sort(ai, [](const IR::InlineNote* a, const IR::InlineNote* b) {
            if (a->callee != b->callee) return a->callee < b->callee;
            return a->caller < b->caller;
        });
        int shown_ai = 0;
        for (usize k = 0; k < ai.size(); ++k) {
            const IR::InlineNote& n = *ai[k];
            if (k && ai[k - 1]->callee == n.callee && ai[k - 1]->caller == n.caller) continue;
            auto caller = by_name.find(n.caller);
            if (caller == by_name.end()) continue;
            if (shown_ai++ == 10) break;
            String callee_name = clean(n.callee);
            SrcLoc at = call_site(caller->second, callee_name);
            if (StringView(n.why) == "callee too large")
                warning(Warn::Perf, at, "always_inline call to '%s' not inlined: '%s' is too large (%u instructions, the limit "
                        "is %u)", callee_name.c_str(), callee_name.c_str(), n.size, n.limit);
            else
                warning(Warn::Perf, at, "always_inline call to '{}' not inlined: {}", callee_name, n.why);
        }
    }
    usize w = 0;
    for (const IR::InlineNote& n : notes)
        if (!n.why && n.size <= 200 && n.size > n.limit) notes[w++] = n;
    notes.resize(w);
    sort(notes, [](const IR::InlineNote& a, const IR::InlineNote& b) {
        if (a.size != b.size) return a.size < b.size;
        if (a.callee != b.callee) return a.callee < b.callee;
        return a.caller < b.caller;
    });
    Vec<String> done;
    int shown = 0;
    for (const IR::InlineNote& n : notes) {
        if (shown >= 3) break;
        auto caller = by_name.find(n.caller), callee = by_name.find(n.callee);
        if (caller == by_name.end() || callee == by_name.end() || callee->second->declared_inline) continue;
        if (contains(done, n.callee)) continue;
        done.push_back(n.callee);
        SrcLoc at = call_site(caller->second, n.via.empty() ? n.callee : n.via);
        String callee_name = clean(n.callee);
        if (n.via.empty()) diag_label("called in a loop, not inlined");
        else diag_label("calls '{}' in a loop (inlined here), not inlined", callee_name);
        diag_help("if this call is hot, declare '{}' inline (calls in loops then inline up to 200)",
                  callee_name);
        warning(Warn::Perf, at, "call to '%s' not inlined: '%s' is too large (%u instructions, the limit is %u)",
                callee_name.c_str(), callee_name.c_str(), n.size, n.limit);
        ++shown;
    }
}

namespace {
u32 natural_size(const Vec<const Field*>& fs, u32* align_out) {
    u32 off = 0, al = 1;
    for (const Field* f : fs) {
        off = (off + f->ty->align - 1) & ~(f->ty->align - 1);
        off += f->ty->size;
        al = max(al, f->ty->align);
    }
    if (align_out) *align_out = al;
    return (off + al - 1) & ~(al - 1);
}
}

void Parser::check_padding() {
    struct Hit {
        const PadClass* pc;
        Vec<const Field*> order;
        u32 old_size, new_size;
    };
    Vec<Hit> hits;
    Vec<u32> seen;
    for (const PadClass& pc : pad_classes_) {
        const StructDef* sd = pc.st->sd;
        if (contains(seen, pc.begin)) continue;
        seen.push_back(pc.begin);
        if (!sd->bases.empty() || sd->polymorphic || sd->lib_base || !sd->vbases.empty() || sd->is_union) continue;
        bool in_tmpl = false;
        for (const Type* o = sd->outer; o && o->sd; o = o->sd->outer) in_tmpl |= o->sd->tmpl || o->sd->spec_of;
        if (in_tmpl) continue;
        if (u32 top = sd->ns) {
            while (nss_[top].parent) top = nss_[top].parent;
            const Token &b = toks_[pc.begin], &e = toks_[pc.end];
            if (b.line == e.line && b.col == e.col && Plugin::find(interner().name(nss_[top].sym))) continue;
        }
        Vec<const Field*> fs;
        bool ok = true;
        for (const Field& f : sd->fields) {
            ok &= !f.bit_width && !f.align && !f.anon_of && !f.in_union && !f.variant && f.ty && f.ty->size
                && !(f.ty->kind == TypeKind::Array && f.ty->count <= 0) && f.ty->kind != TypeKind::Func;
            fs.push_back(&f);
        }
        if (!ok || fs.size() < 2) continue;
        u32 al = 0;
        if (natural_size(fs, &al) != pc.st->size || al != pc.st->align) continue;
        u32 off = 0;
        for (const Field* f : fs) {
            off = (off + f->ty->align - 1) & ~(f->ty->align - 1);
            ok &= f->offset == off;
            off += f->ty->size;
        }
        if (!ok) continue;
        Vec<const Field*> sorted = fs;
        stable_sort(sorted, [](const Field* a, const Field* b) {
            return a->ty->align > b->ty->align;
        });
        u32 ns = natural_size(sorted, nullptr);
        if (ns < pc.st->size && (pc.st->size - ns) * 100 >= pc.st->size)
            hits.push_back({&pc, std::move(sorted), pc.st->size, ns});
    }
    if (hits.empty()) return;
    Vec<Pair<u32, usize>> names;
    auto add_name = [&](u32 sym, usize h) {
        if (find(names, Pair<u32, usize>{sym, h}) == names.end()) names.push_back({sym, h});
    };
    for (usize h = 0; h < hits.size(); ++h) {
        names.push_back({hits[h].pc->st->sd->name, h});
        if (const Token& v = toks_[hits[h].pc->end + 1]; v.kind == Tok::Ident)
            names.push_back({v.sym, h});
    }
    usize end = toks_.size();
    while (end > user_start_ && toks_[end - 1].kind == Tok::Eof) --end;
    for (usize i = user_start_; i + 2 < end; ++i) {
        if (toks_[i].kind == Tok::KwUsing && toks_[i + 1].kind == Tok::Ident && toks_[i + 2].kind == Tok::Assign) {
            for (usize k = i + 3; k < end && toks_[k].kind != Tok::Semi; ++k)
                for (usize n = 0, c = names.size(); n < c; ++n)
                    if (toks_[k].kind == Tok::Ident && toks_[k].sym == names[n].first)
                        add_name(toks_[i + 1].sym, names[n].second);
        } else if (toks_[i].kind == Tok::KwTypedef) {
            usize k = i + 1;
            int d = 0;
            Vec<usize> ids;
            for (; k < end && !(d == 0 && toks_[k].kind == Tok::Semi); ++k) {
                Tok t = toks_[k].kind;
                d += t == Tok::LBrace || t == Tok::LParen ? 1 : t == Tok::RBrace || t == Tok::RParen ? -1 : 0;
                if (d == 0 && t == Tok::Ident) ids.push_back(k);
            }
            for (usize j = 0; j + 1 < ids.size(); ++j)
                for (usize n = 0, c = names.size(); n < c; ++n)
                    if (toks_[ids[j]].sym == names[n].first) add_name(toks_[ids.back()].sym, names[n].second);
        }
    }
    UnorderedMap<u32, Vec<usize>> by_sym;
    u64 sym_bits = 0;
    for (auto [sym, h] : names) by_sym[sym].push_back(h), sym_bits |= u64{1} << (sym & 63);
    Vec<usize> positional(hits.size(), 0);
    Vec<bool> user_ctor(hits.size(), false);
    for (usize h = 0; h < hits.size() && cxx(); ++h)
        for (const Func* m : hits[h].pc->st->sd->methods) user_ctor[h] = user_ctor[h] || (m->is_ctor && !m->defaulted);
    auto positional_list = [&](usize lb) {
        return lb + 1 < end && toks_[lb + 1].kind != Tok::RBrace && toks_[lb + 1].kind != Tok::RParen
            && toks_[lb + 1].kind != Tok::Dot;
    };
    for (usize i = user_start_ + 1; i + 1 < end; ++i) {
        const Token& t = toks_[i];
        if (t.kind == Tok::Ident) {
            if (!(sym_bits >> (t.sym & 63) & 1)) continue;
            auto it = by_sym.find(t.sym);
            if (it == by_sym.end()) continue;
            for (usize h : it->second) {
                if (positional[h]) continue;
                usize k = i + 1;
                if (toks_[k].kind == Tok::Assign) ++k;
                else if (toks_[k].kind == Tok::RParen && toks_[k + 1].kind == Tok::LBrace) ++k;
                else if (toks_[k].kind == Tok::Ident) {
                    ++k;
                    if (toks_[k].kind == Tok::LBrack)
                        while (k < end && toks_[k].kind != Tok::RBrack) ++k;
                    if (toks_[k].kind == Tok::RBrack) ++k;
                    if (toks_[k].kind == Tok::Assign) ++k;
                }
                if (k == hits[h].pc->begin - 1) continue;
                const Token& pv = toks_[i - 1];
                StringView pn = pv.kind == Tok::Ident ? interner().name(pv.sym) : StringView();
                if (pn == "public" || pn == "private" || pn == "protected") continue;
                if (pv.kind == Tok::Colon && i >= 3 && toks_[i - 2].kind == Tok::Ident
                    && (toks_[i - 3].kind == Tok::KwStruct || toks_[i - 3].kind == Tok::KwClass))
                    continue;
                if ((toks_[k].kind == Tok::LBrace || toks_[k].kind == Tok::LParen) && positional_list(k)
                    && !user_ctor[h])
                    positional[h] = k;
            }
        }
    }
    for (usize h = 0; h < hits.size(); ++h) {
        const Hit& hit = hits[h];
        const StructDef* sd = hit.pc->st->sd;
        u32 data = 0;
        for (const Field& f : sd->fields) data += f.ty->size;
        StringView name = interner().name(sd->name);
        if (name.starts_with("__anon")) {
            const Token& v = toks_[hit.pc->end + 1];
            bool td = false;
            for (usize k = hit.pc->begin - 1; k-- > user_start_ && k + 8 > hit.pc->begin;) {
                if (toks_[k].kind == Tok::Semi || toks_[k].kind == Tok::RBrace || toks_[k].kind == Tok::LBrace) break;
                td |= toks_[k].kind == Tok::KwTypedef;
            }
            name = td && v.kind == Tok::Ident ? interner().name(v.sym) : StringView("(anonymous)");
        }
        usize at = hit.pc->begin - 1;
        for (usize k = at; k-- > user_start_ && k + 64 > at;) {
            Tok tk = toks_[k].kind;
            if (tk == Tok::Semi || tk == Tok::RBrace || tk == Tok::LBrace) break;
            if (tk == Tok::Ident && toks_[k].sym == sd->name) {
                at = k;
                break;
            }
        }
        String order;
        for (const Field* f : hit.order) {
            StringView n = interner().name(f->name);
            if (!order.empty()) order += ", ";
            order += String(n);
        }
        String why;
        Vec<u32> lines;
        usize b = hit.pc->begin;
        for (usize k = hit.pc->begin; k < hit.pc->end && why.empty(); k = top_next(k)) {
            if (toks_[k].kind != Tok::Semi) continue;
            if (lines.empty() && toks_[b].kind == Tok::Ident && toks_[b + 1].kind == Tok::Colon) {
                StringView a = interner().name(toks_[b].sym);
                if (a == "public" || a == "private" || a == "protected") b += 2;
            }
            usize fi = lines.size();
            bool one = fi < sd->fields.size() && toks_[b].line == toks_[k].line && toks_[k + 1].line > toks_[k].line
                && (lines.empty() || toks_[b].line > lines.back());
            bool named = false;
            for (usize j = b; j < k && one; ++j) {
                Tok x = toks_[j].kind;
                if (x == Tok::Ident && toks_[j].sym == sd->fields[fi].name && !named) {
                    named = true;
                    Tok n = toks_[j + 1].kind;
                    if (n != Tok::Semi && n != Tok::Assign && n != Tok::LBrace && n != Tok::LBrack) one = false;
                    break;
                }
                if (x == Tok::LParen || x == Tok::LBrace || x == Tok::Comma || x == Tok::Colon || x == Tok::KwStatic
                    || x == Tok::KwTypedef || x == Tok::KwUsing || x == Tok::KwEnum || x == Tok::KwStruct
                    || x == Tok::KwClass)
                    one = one && x == Tok::KwStruct && j == b;
            }
            if (!one || !named) {
                why = "its members are not one declaration per line";
                break;
            }
            lines.push_back(toks_[b].line);
            b = k + 1;
        }
        if (why.empty() && lines.size() != sd->fields.size()) why = "its members are not one declaration per line";
        for (u32 l = 1; l < lines.size() && why.empty(); ++l)
            if (lines[l] != lines[l - 1] + 1) why = "its member declarations are not on consecutive lines";
        auto names_member = [&](const Field& f) {
            if (!f.init_pos) return true;
            for (usize j = f.init_pos, e = initializer_end(f.init_pos); j < e; ++j) {
                if (toks_[j].kind != Tok::Ident) continue;
                u32 s = toks_[j].sym;
                if (s == S_this || any_of(sd->fields, [&](const Field& g) { return g.name == s; })
                    || any_of(sd->methods, [&](const Func* m) { return m->name == s; }))
                    return true;
            }
            return false;
        };
        if (why.empty())
            for (const Field& f : sd->fields)
                if (f.uses_this && names_member(f)) {
                    StringView n = interner().name(f.name);
                    why = "the default initializer of '" + String(n) + "' refers to other members";
                    break;
                }
        if (why.empty() && sd->mem_inits) why = "a constructor's mem-initializer list names its members";
        if (why.empty() && cxx())
            for (const Func* m : sd->methods)
                if (m->method == sd->name && !m->defaulted
                    && ((!m->body && !m->lazy) || (m->lazy && toks_[m->lazy->pos].kind == Tok::Colon))) {
                    why = m->lazy ? "a constructor's mem-initializer list names its members"
                                  : "it has a constructor defined elsewhere";
                    break;
                }
        if (why.empty() && sd->pos_init.line)
            why = (sd->desig_init ? "a designated initializer at " + diag_where(sd->pos_init)
                           + " names its members in declaration order"
                                  : "it is initialized positionally at " + diag_where(sd->pos_init));
        if (why.empty() && positional[h])
            why = "it is initialized positionally at " + diag_where(toks_[positional[h]].loc());
        if (why.empty() && cxx())
            for (usize k = user_start_ + 1, end = min(prog_end_, toks_.size()); k + 1 < end; ++k) {
                Tok p = toks_[k - 1].kind;
                if (toks_[k].kind != Tok::LBrack || (p != Tok::KwAuto && p != Tok::Amp && p != Tok::AmpAmp)) continue;
                usize names = 0, j = k + 1;
                for (; j + 1 < end && toks_[j].kind == Tok::Ident; j += 2) {
                    ++names;
                    if (toks_[j + 1].kind != Tok::Comma) break;
                }
                if (j + 1 < end && toks_[j + 1].kind == Tok::RBrack && names == sd->fields.size()) {
                    why = "a structured binding at " + diag_where(toks_[k].loc()) + " may unpack it by position";
                    break;
                }
            }
        Vec<String> texts;
        if (why.empty())
            for (u32 l : lines) {
                StringView s;
                if (!diag_source_line(l, &s)) {
                    why = "its source is not available";
                    break;
                }
                texts.push_back(String(s));
            }
        diag_label("%u bytes, %u of them padding", hit.old_size, hit.old_size - data);
        if (why.empty()) {
            diag_help("order the members {}", order);
            diag_fix_no_preview();
            diag_fix_suggest_only();
            for (usize k = 0; k < lines.size(); ++k) {
                usize src = 0;
                while (&sd->fields[src] != hit.order[k]) ++src;
                if (src == k) continue;
                diag_fix_replace(SrcLoc{lines[k], 1}, u32(texts[k].size()), texts[src].c_str());
            }
        } else diag_help("order the members {} (no fix-it: {})", order, why);
        warning(
            Warn::Padding, toks_[at].loc(), "'%.*s' has %u bytes of padding; reordering its members saves %u bytes (%u -> %u)",
            int(name.size()), name.data(), hit.old_size - data, hit.old_size - hit.new_size, hit.old_size, hit.new_size
        );
    }
}

String Parser::gcc_type_name(const Type* t) {
    if (t->kind == TypeKind::Ref) t = t->base;
    if (t->cv) t = t->unq;
    auto named = [&](auto& self, const Type* x, u8 cv) -> String {
        String q = cv & Type::cv_const ? "const " : "";
        if (cv & Type::cv_volatile) q += "volatile ";
        if (x->cv) return self(self, x->unq, u8(cv | x->cv));
        if (x->kind == TypeKind::Ptr && !x->nullp && x->base->kind != TypeKind::Func) {
            String b = self(self, x->base, u8(x->pcv | (x->const_pointee ? Type::cv_const : 0)));
            return b + (cxx() ? "*" : " *") + (cv ? (cv & Type::cv_const ? " const" : " volatile") : "");
        }
        if (x->chr) return q + Types::str(x);
        if (x->kind == TypeKind::Ptr && x->nullp) return cxx() ? "void*" : "void *";
        if (is_sf(x)) return q + sf_name(x);
        if (x->is_enum) return q + shown_type(const_cast<Type*>(x));
        switch (x->kind) {
            case TypeKind::Bool: return q + (cxx() ? "bool" : "_Bool");
            case TypeKind::Short: return q + "short int";
            case TypeKind::UShort: return q + "short unsigned int";
            case TypeKind::Long: return q + (x->alt ? "long long int" : "long int");
            case TypeKind::ULong: return q + (x->alt ? "long long unsigned int" : "long unsigned int");
            case TypeKind::Struct:
                if (!cxx()) return q + Types::str(x);
                [[fallthrough]];
            default: return q + Types::display(x);
        }
    };
    if (t->kind == TypeKind::Array) return named(named, t->base, 0) + (cxx() ? "*" : " *");
    if (t->kind == TypeKind::Func) return named(named, Types::ptr(const_cast<Type*>(t)), 0);
    return named(named, t, 0);
}

SrcLoc Parser::format_char_loc(const Expr* lit, usize offset) {
    StringView line;
    if (!lit || !diag_source_line(lit->loc.line, &line) || lit->loc.col == 0) return lit ? lit->loc : SrcLoc{};
    usize i = lit->loc.col - 1, d = 0;
    auto open = [&] {
        while (i < line.size() && (line[i] == 'u' || line[i] == 'U' || line[i] == 'L' || line[i] == '8')) ++i;
        if (i >= line.size() || line[i] != '"') return false;
        ++i;
        return true;
    };
    if (!open()) return lit->loc;
    while (i < line.size()) {
        if (line[i] == '"') {
            ++i;
            while (i < line.size() && (line[i] == ' ' || line[i] == '\t')) ++i;
            if (!open()) return lit->loc;
            continue;
        }
        if (d == offset) return {lit->loc.line, u32(i + 1)};
        if (line[i] == '\\' && i + 1 < line.size()) {
            char c = line[++i];
            if (c == 'x') {
                ++i;
                while (i < line.size() && std::isxdigit(u8(line[i]))) ++i;
            } else if (c >= '0' && c <= '7') {
                for (int k = 0; k < 3 && i < line.size() && line[i] >= '0' && line[i] <= '7'; ++k) ++i;
            } else if (c == 'u' || c == 'U') {
                usize n = c == 'u' ? 4 : 8;
                u32 cp = i + 1 + n <= line.size()
                    ? u32(std::strtoul(String(line.substr(i + 1, n)).c_str(), nullptr, 16))
                    : 0;
                d += cp < 0x80 ? 0 : cp < 0x800 ? 1 : cp < 0x10000 ? 2 : 3;
                i += n + 1;
            } else {
                ++i;
            }
        } else {
            ++i;
        }
        ++d;
    }
    return lit->loc;
}

static bool size_member_name(StringView n) {
    if (n.find("view") != StringView::npos && n.find("string_view") == StringView::npos) return false;
    if (usize c = n.rfind("::"); c != StringView::npos) n = n.substr(c + 2);
    return n == "size" || n == "length" || n == "max_size" || n == "capacity";
}

static bool format_type_known(const Expr* e, bool cxx) {
    switch (e->kind) {
        case ExprKind::Var: {
            const Var* v = e->var;
            if (!v || v->is_temp || v->sb_decl_ty()) return false;
            if (v->loc.line == 0) return true;
            return diag_source_find_word(v->loc.line, "auto") == 0 && diag_source_find_word(v->loc.line, "decltype") == 0;
        }
        case ExprKind::Int: {
            StringView line;
            if (!diag_source_line(e->loc.line, &line) || e->loc.col == 0 || e->loc.col > line.size()) return false;
            char c = line[e->loc.col - 1];
            return (c >= '0' && c <= '9') || line.substr(e->loc.col - 1).starts_with("sizeof");
        }
        case ExprKind::Cast: return true;
        case ExprKind::Member: {
            const Type* o = e->a ? e->a->ty : nullptr;
            if (o && o->kind == TypeKind::Ref) o = o->base;
            if (o && o->cv) o = o->unq;
            return cxx && o && o->is_struct() && o->sd && o->sd->user_class && !e->bit_width;
        }
        case ExprKind::Call: {
            if (!e->fn) return false;
            if (e->fn->cls && cxx && e->ty && e->ty->kind == TypeKind::ULong && !e->ty->alt
                && size_member_name(interner().name(e->fn->name)))
                return true;
            return !e->fn->runtime && (!cxx || e->fn->constexpr_kind != 0) && !e->fn->cls;
        }
        case ExprKind::Eq: case ExprKind::Ne: case ExprKind::Lt: case ExprKind::Le: case ExprKind::Gt:
        case ExprKind::Ge: case ExprKind::LogAnd: case ExprKind::LogOr: case ExprKind::LogNot:
            return true;
        case ExprKind::Neg: case ExprKind::BitNot: return e->a && format_type_known(e->a, cxx);
        case ExprKind::Add: case ExprKind::Sub: case ExprKind::Mul: case ExprKind::Div: case ExprKind::Rem:
        case ExprKind::BitAnd: case ExprKind::BitOr: case ExprKind::BitXor:
            return e->a && e->b && format_type_known(e->a, cxx) && format_type_known(e->b, cxx);
        case ExprKind::Shl: case ExprKind::Shr: return e->a && format_type_known(e->a, cxx);
        case ExprKind::Cond: return e->b && e->c && format_type_known(e->b, cxx) && format_type_known(e->c, cxx);
        default: return false;
    }
}

static bool format_size_t(const Expr* e) {
    auto is_word = [](char c) { return std::isalnum(u8(c)) || c == '_'; };
    StringView line;
    if (e->kind == ExprKind::Var && e->var && !e->var->is_temp && e->var->loc.line) {
        SrcLoc d = e->var->loc;
        if (!diag_source_line(d.line, &line) || d.col == 0 || d.col > line.size()) return false;
        StringView pre = line.substr(0, d.col - 1);
        if (usize c = pre.find_last_of(";{("); c != StringView::npos) pre = pre.substr(c + 1);
        for (usize k = pre.find("size_t"); k != StringView::npos; k = pre.find("size_t", k + 1))
            if ((k == 0 || !is_word(pre[k - 1])) && (k + 6 >= pre.size() || !is_word(pre[k + 6]))) return true;
        return false;
    }
    if (!diag_source_line(e->loc.line, &line) || e->loc.col == 0 || e->loc.col > line.size()) return false;
    StringView s = line.substr(e->loc.col - 1);
    if (s.starts_with("sizeof")) return true;
    usize i = 0, last = 0;
    while (i < s.size() && (is_word(s[i]) || s[i] == '.' || s[i] == ':' || (s[i] == '-' && i + 1 < s.size() && s[i + 1] == '>')))
        if (is_word(s[i++])) continue;
        else last = i += s[i - 1] == '-';
    return last > 0 && size_member_name(s.substr(last, i - last)) && s.substr(i).starts_with("()");
}

void Parser::check_format_call(const Func* f, StringView name, const Vec<Expr*>& args, SrcLoc loc) {
    if (!f->cls) {
        auto it = format_attr_.empty() ? format_attr_.end() : format_attr_.find(f);
        if (it != format_attr_.end()) {
            u32 n = it->second >> 8 & 0xff, m = it->second & 0xff;
            if (n >= 1 && (m == 0 || m > n)) {
                warn_format_security(args, n - 1, m ? m - 1 : SIZE_MAX, loc);
                check_format(args, n - 1, m ? m - 1 : SIZE_MAX, it->second >> 16 & 1);
            }
            return;
        }
    }
    if (!f->runtime || f->cls || name.empty() || name.back() != 'f') return;
    if (usize c = name.rfind("::"); c != StringView::npos) name = name.substr(c + 2);
    static const struct {
        const char* name;
        u8 fmt, first;
        bool scan;
    } fns[] = {{"printf", 1, 2, false}, {"fprintf", 2, 3, false}, {"dprintf", 2, 3, false},
               {"sprintf", 2, 3, false}, {"snprintf", 3, 4, false}, {"asprintf", 2, 3, false},
               {"vprintf", 1, 0, false}, {"vfprintf", 2, 0, false}, {"vsprintf", 2, 0, false},
               {"vsnprintf", 3, 0, false}, {"vdprintf", 2, 0, false}, {"vasprintf", 2, 0, false},
               {"scanf", 1, 2, true}, {"fscanf", 2, 3, true}, {"sscanf", 2, 3, true},
               {"vscanf", 1, 0, true}, {"vfscanf", 2, 0, true}, {"vsscanf", 2, 0, true}};
    for (const auto& x : fns)
        if (name == x.name) {
            warn_format_security(args, x.fmt - 1, x.first ? x.first - 1 : SIZE_MAX, loc);
            return check_format(args, x.fmt - 1, x.first ? x.first - 1 : SIZE_MAX, x.scan);
        }
}

void Parser::warn_format_security(const Vec<Expr*>& args, usize fmt, usize first, SrcLoc loc) {
    if (first == SIZE_MAX || fmt >= args.size() || first < args.size() || !warn_on(Warn::FormatSecurity)) return;
    const Expr* bad = nullptr;
    auto strip = [](const Expr* e) {
        while (e->a && (e->kind == ExprKind::Cast || e->kind == ExprKind::Deref
                        || (e->kind == ExprKind::AddrOf && e->a->ty->kind == TypeKind::Array)))
            e = e->a;
        return e;
    };
    auto literal = [&](auto& self, const Expr* e) -> bool {
        e = strip(e);
        if (e->kind == ExprKind::Cond && e->b && e->c) return self(self, e->b) && self(self, e->c);
        if (e->kind == ExprKind::Str) return true;
        if (e->kind == ExprKind::Var && e->ty->kind == TypeKind::Array && (obj_const(e) || c_const_obj(e)))
            return true;
        if (!bad) bad = e;
        return false;
    };
    const Expr* e = strip(args[fmt]);
    if (!literal(literal, e))
        warning(Warn::FormatSecurity, e->kind == ExprKind::Cond ? bad->loc : loc,
                "format not a string literal and no format arguments");
}

namespace {
void parse_fmt_length(StringView f, usize& i, FmtDirective& d) {
    auto at = [&](usize k) { return k < f.size() ? f[k] : '\0'; };
    d.len_at = i;
    char c = at(i);
    if (c == 'h') d.len = at(i + 1) == 'h' ? (++i, LenHH) : LenH, ++i;
    else if (c == 'l') d.len = at(i + 1) == 'l' ? (++i, LenLL) : LenL, ++i;
    else if (c == 'L' || c == 'q') d.len = c == 'q' ? LenLL : LenBigL, d.extended = c == 'q', ++i;
    else if (c == 'j') d.len = LenJ, ++i;
    else if (c == 'z' || c == 'Z') d.len = LenZ, d.extended = c == 'Z', ++i;
    else if (c == 't') d.len = LenT, ++i;
    else if (c == 'w' && i + 1 < f.size()) {
        bool fast = f[i + 1] == 'f';
        usize j = i + 1 + fast;
        u32 n = 0;
        while (std::isdigit(u8(at(j)))) n = n * 10 + u32(f[j++] - '0');
        if (n == 8 || n == 16 || n == 32 || n == 64) {
            d.len = n == 64 || (fast && n > 8) ? LenL : n == 32 ? LenNone : n == 16 ? LenH : LenHH, i = j;
            static const char* const names[] = {"int_least8_t", "int_least16_t", "int_least32_t", "int_least64_t",
                                                "int_fast8_t",  "int_fast16_t",  "int_fast32_t",  "int_fast64_t"};
            d.len_name = names[(n == 8 ? 0 : n == 16 ? 1 : n == 32 ? 2 : 3) + (fast ? 4 : 0)];
            d.extended = true;
        }
    }
}

void parse_fmt_directive(StringView f, usize& i, FmtDirective& d) {
    auto at = [&](usize k) { return k < f.size() ? f[k] : '\0'; };
    for (char c; (c = at(i)) && std::strchr("-+ #0'I", c); ++i)
        d.flags |= c == '-' ? FmtLeft : c == '0' ? FmtZero : c == '+' ? FmtPlus : c == ' ' ? FmtSpace : c == '#' ? FmtAlt : 0,
            d.extended |= c == 'I';
    auto digits = [&](i64& v, u32& n) {
        for (v = 0; std::isdigit(u8(at(i))); ++i)
            if (++n <= 7) v = v * 10 + (f[i] - '0');
    };
    if (at(i) == '*') d.width_star = i++;
    else digits(d.width, d.width_digits);
    if (at(i) == '.') {
        ++i;
        if (at(i) == '*') d.prec_star = i++;
        digits(d.prec, d.prec_digits);
    }
    parse_fmt_length(f, i, d);
}
}

void Parser::check_format(const Vec<Expr*>& args, usize fmt, usize first, bool scan) {
    if (fmt >= args.size()) return;
    const Expr* lit = args[fmt];
    while (lit->kind == ExprKind::Cast && lit->a) lit = lit->a;
    if (lit->kind != ExprKind::Str) return;
    const String& whole = lx_.strings[lit->ival];
    usize nul = whole.find('\0');
    String cut = nul == String::npos ? String() : whole.substr(0, nul);
    const String& f = nul == String::npos ? whole : cut;
    for (usize d = f.find('$'); d != String::npos; d = f.find('$', d + 1)) {
        usize k = d;
        while (k > 0 && std::isdigit(u8(f[k - 1]))) --k;
        if (k < d && k > 0 && (f[k - 1] == '%' || f[k - 1] == '*')) return;
    }
    const char* pstar = cxx() ? "*" : " *";
    usize next = first;
    bool va = first == SIZE_MAX;
    auto arg_type = [&](usize k) -> const Type* {
        const Type* t = args[k]->ty;
        if (t && t->kind == TypeKind::Ref) t = t->base;
        if (t && t->cv) t = t->unq;
        return t;
    };
    enum : int { NotInteger = -1, RankInt, RankLong, RankLongLong };
    auto rank = [&](const Type* t) {
        if (!t || !t->is_integer() || t->bitw || scoped_enum(t)) return NotInteger;
        if (t->cv) t = t->unq;
        if (t->kind == TypeKind::Long || t->kind == TypeKind::ULong) return t->alt == 2 ? RankLongLong : RankLong;
        return RankInt;
    };
    auto pointee = [&](const Type* t) -> const Type* {
        if (!t) return nullptr;
        if (t->kind == TypeKind::Array) return t->base;
        if (t->kind == TypeKind::Ptr && !t->nullp) return t->base->cv ? t->base->unq : t->base;
        return nullptr;
    };
    auto is_null_const = [&](usize k) {
        const Expr* e = args[k];
        while (e->kind == ExprKind::Cast && e->a) e = e->a;
        return e->kind == ExprKind::Int && e->ival == 0;
    };
    bool int_conv = false;
    bool lacked = false;
    usize dir_at = 0, len_at = 0;
    const char* len_name = nullptr;
    auto take_arg = [&](usize at, const String& dir, const char* want, const char* what) -> const Type* {
        if (va) return nullptr;
        if (next >= args.size()) {
            SrcLoc where = format_char_loc(lit, at);
            if (what) warning(Warn::Format, where, "{} expects a matching '{}' argument", what, want);
            else warning(Warn::Format, where, "format '{}' expects a matching '{}' argument", dir, want);
            ++next;
            return nullptr;
        }
        const Type* t = arg_type(next++);
        return !t || t->kind == TypeKind::TParam || t->kind == TypeKind::Dep || t->kind == TypeKind::Void ? nullptr : t;
    };
    auto mismatch = [&](usize at, const String& dir, const char* want, const char* what, const Type* t, usize k) {
        if (int_conv && (rank(t) >= RankInt || (std::strchr(want, '*') && rank(pointee(t)) >= RankInt))
            && !format_type_known(args[k]->kind == ExprKind::AddrOf && args[k]->a ? args[k]->a : args[k], cxx()))
            return;
        SrcLoc where = format_char_loc(lit, at);
        String have = rank(t) == RankInt && t->kind != TypeKind::UInt && !t->is_enum && t->size < 4 ? String("int")
            : t->kind == TypeKind::Float ? String("double") : gcc_type_name(args[k]->ty);
        const Expr* ax = args[k];
        while (ax->kind == ExprKind::Cast && ax->a && !ax->loc.line) ax = ax->a;
        if (ax->loc.line) {
            String raw = what ? String() : f.substr(dir_at, at + 1 - dir_at);
            SrcLoc dloc = format_char_loc(lit, what ? at : dir_at);
            bool exact = !what && dloc.line && diag_source_at(dloc, raw);
            diag_secondary(what ? where : dloc, exact ? u32(raw.size()) : 1, "expects '{}'", want);
            String fixed;
            char conv = raw.empty() ? 0 : raw.back();
            if (exact && !len_name && len_at >= dir_at && len_at <= at) {
                const char* mod = nullptr;
                const Type* p = scan ? pointee(t) : nullptr;
                if (scan && p && p->cv) p = p->unq;
                if (scan && p && std::strchr("diouxX", conv) && rank(p) >= RankInt && !p->is_enum
                    && p->kind != TypeKind::Bool)
                    mod = p->size == 1 ? "hh" : p->size == 2 ? "h" : p->size == 4 ? ""
                        : rank(p) == RankLongLong ? "ll" : "l";
                else if (scan && p && std::strchr("fFeEgGaA", conv) && (p->kind == TypeKind::Float || p->kind == TypeKind::Double))
                    mod = is_ld(p) ? "L" : p->kind == TypeKind::Double ? "l" : "";
                else if (!scan && int_conv && std::strchr("diouxX", conv) && rank(t) >= RankInt && !t->is_enum) {
                    mod = rank(t) == RankLongLong ? "ll" : rank(t) == RankLong ? "l" : "";
                    if (t->kind == TypeKind::ULong && !t->alt && format_size_t(ax))
                        mod = "z", conv = conv == 'd' || conv == 'i' ? 'u' : conv;
                }
                else if (!scan && std::strchr("fFeEgGaA", conv)
                         && (t->kind == TypeKind::Float || t->kind == TypeKind::Double || is_ld(t)))
                    mod = is_ld(t) || (t->kind == TypeKind::Double && t->alt == 1) ? "L" : "";
                if (mod) fixed = raw.substr(0, len_at - dir_at) + mod + conv;
            }
            if (!fixed.empty() && fixed != raw) {
                diag_label("'{}': use '{}'", have, fixed);
                diag_fix_replace(dloc, u32(raw.size()), fixed.c_str());
            } else {
                diag_label("'{}'", have);
            }
            where = ax->loc;
        }
        if (what)
            warning(Warn::Format, where, "%s expects argument of type '%s', but argument %zu has type '%s'", what,
                    want, k + 1, have.c_str());
        else
            warning(Warn::Format, where, "format '%s' expects argument of type '%s', but argument %zu has type '%s'",
                    dir.c_str(), want, k + 1, have.c_str());
    };
    auto take = [&](usize at, const String& dir, const char* want, auto ok, const char* what = nullptr) {
        if (const Type* t = take_arg(at, dir, want, what); t && !ok(t, next - 1))
            mismatch(at, dir, want, what, t, next - 1);
    };
    for (usize i = 0; i < f.size(); ++i) {
        if (f[i] != '%') continue;
        usize start = i++;
        if (i >= f.size()) {
            warning(Warn::Format, format_char_loc(lit, start), "spurious trailing '%%' in format");
            break;
        }
        if (f[i] == '%') continue;
        dir_at = start;
        bool suppress = false;
        int_conv = true;
        bool alloc = false;
        FmtDirective d;
        if (scan) {
            for (; i < f.size() && std::strchr("*'I", f[i]); ++i) suppress |= f[i] == '*';
            while (i < f.size() && std::isdigit(u8(f[i]))) ++i;
            if (i < f.size() && (f[i] == 'm' || f[i] == 'a') && i + 1 < f.size()
                && (f[i + 1] == 's' || f[i + 1] == 'c' || f[i + 1] == '[' || f[i + 1] == 'S'))
                alloc = true, ++i;
            parse_fmt_length(f, i, d);
        } else {
            parse_fmt_directive(f, i, d);
            auto is_int = [&](const Type* t, usize) { return rank(t) == RankInt; };
            if (d.width_star != SIZE_MAX) take(d.width_star, "", "int", is_int, "field width specifier '*'");
            if (d.prec_star != SIZE_MAX) take(d.prec_star, "", "int", is_int, "field precision specifier '.*'");
        }
        bool zero = d.flags & FmtZero, plus = d.flags & FmtPlus, space = d.flags & FmtSpace, precision = d.prec >= 0;
        int len = d.len;
        len_at = d.len_at, len_name = d.len_name;
        if (i >= f.size()) {
            warning(Warn::Format, format_char_loc(lit, start), "spurious trailing '%%' in format");
            break;
        }
        char conv = f[i];
        if (conv == '%') {
            warning(Warn::Format, format_char_loc(lit, i - 1), "conversion lacks type at end of format");
            i -= 1;
            lacked = true;
            continue;
        }
        int_conv = std::strchr("diouxXnbBcC", conv) != nullptr;
        String dir = f.substr(start, i + 1 - start);
        if (alloc) {
            if (!suppress && !va) ++next;
            if (conv == '[')
                while (i < f.size() && f[i] != ']') ++i;
            continue;
        }
        if (scan && conv == '[') {
            usize j = i + 1;
            if (j < f.size() && f[j] == '^') ++j;
            if (j < f.size() && f[j] == ']') ++j;
            while (j < f.size() && f[j] != ']') ++j;
            dir = "%[";
            if (!suppress) {
                String want = String(len == LenL ? "wchar_t" : "char") + pstar;
                take(i, dir, want.c_str(), [&](const Type* t, usize) {
                    const Type* p = pointee(t);
                    return p && (len == LenL ? p->chr == 4 || p->kind == c_wchar_type()->kind
                                          : (p->kind == TypeKind::Char || p->kind == TypeKind::UChar) && !p->chr);
                });
            }
            i = j;
            continue;
        }
        if (dir.size() > 1) {
            usize j = start + 1;
            while (j < i && (std::strchr("-+ #0'I.*", f[j]) || std::isdigit(u8(f[j])))) ++j;
            dir = "%" + f.substr(j, i + 1 - j);
        }
        static const char* const sint_names[] = {"int", "signed char", "short", "long", "long long", "?",
                                                 "intmax_t", "signed size_t", "ptrdiff_t"};
        static const char* const suint_names[] = {"unsigned int", "unsigned char", "unsigned short",
                                                  "unsigned long", "unsigned long long", "?",
                                                  "uintmax_t", "size_t", "ptrdiff_t"};
        if (len == LenBigL && std::strchr("diouxX", conv)) len = LenLL;
        int want_rank = len == LenL || len >= LenJ ? RankLong : len == LenLL ? RankLongLong : RankInt;
        if (std::strchr("diouxXnbB", conv) && len != LenBigL) {
            bool sgn = conv == 'd' || conv == 'i' || conv == 'n';
            for (char flag : {'+', ' '})
                if ((flag == '+' ? plus : space) && !sgn)
                    warning(Warn::Format, format_char_loc(lit, i), "'%c' flag used with '%%%c' gnu_printf format", flag,
                            conv);
            if (zero && precision && conv != 'n')
                warning(Warn::Format, lit->loc, "'0' flag ignored with precision and '%%%c' gnu_printf format", conv);
            String wname = len_name ? String(sgn ? "" : "u") + len_name : String();
            if (suppress) continue;
            if (scan || conv == 'n') {
                String want = String(sgn ? sint_names[len] : suint_names[len]) + pstar;
                take(i, dir, want.c_str(), [&](const Type* t, usize) {
                    const Type* p = pointee(t);
                    if (!p || rank(p) != want_rank) return false;
                    if (len == LenHH) return p->kind == TypeKind::Char || p->kind == TypeKind::UChar;
                    if (len == LenH) return p->kind == TypeKind::Short || p->kind == TypeKind::UShort;
                    if (len == LenNone) return p->kind == TypeKind::Int || p->kind == TypeKind::UInt;
                    return true;
                });
            } else {
                usize as = len == LenHH || len == LenH ? LenNone : len;
                take(i, dir, len_name ? wname.c_str() : (sgn ? sint_names : suint_names)[as],
                     [&](const Type* t, usize) { return rank(t) == want_rank; });
            }
            continue;
        }
        if (std::strchr("fFeEgGaA", conv)) {
            if (suppress) continue;
            bool ld = len == LenBigL;
            if (scan) {
                const char* want = ld ? "long double" : len == LenL ? "double" : "float";
                String w = String(want) + pstar;
                take(i, dir, w.c_str(), [&](const Type* t, usize) {
                    const Type* p = pointee(t);
                    if (!p) return false;
                    if (ld) return (p->kind == TypeKind::Double && p->alt == 1) || is_ld(p);
                    if (len == LenL) return p->kind == TypeKind::Double && p->alt != 1;
                    return p->kind == TypeKind::Float;
                });
            } else {
                take(i, dir, ld ? "long double" : "double", [&](const Type* t, usize) {
                    if (ld) return (t->kind == TypeKind::Double && t->alt == 1) || is_ld(t);
                    return t->kind == TypeKind::Float || (t->kind == TypeKind::Double && t->alt != 1);
                });
            }
            continue;
        }
        if (conv == 'c' || conv == 'C' || conv == 's' || conv == 'S') {
            if (suppress) continue;
            bool wide = len == LenL || conv == 'C' || conv == 'S';
            if (!scan && (conv == 'c' || conv == 'C')) {
                take(i, dir, wide ? "wint_t" : "int", [&](const Type* t, usize) { return rank(t) == RankInt; });
                continue;
            }
            String want = String(wide ? "wchar_t" : "char") + pstar;
            take(i, dir, want.c_str(), [&](const Type* t, usize) {
                const Type* p = pointee(t);
                if (!p) return false;
                if (wide) return p->chr == 4 || (!cxx() && p->kind == c_wchar_type()->kind);
                return (p->kind == TypeKind::Char || p->kind == TypeKind::UChar) && (!p->chr || p->chr == 1);
            });
            continue;
        }
        if (conv == 'p') {
            if (suppress) continue;
            String want = String("void") + pstar;
            if (scan) want += "*";
            take(i, dir, want.c_str(), [&](const Type* t, usize k) {
                if (scan) {
                    const Type* p = pointee(t);
                    return p && p->kind == TypeKind::Ptr;
                }
                return t->kind == TypeKind::Ptr || t->kind == TypeKind::Array || t->kind == TypeKind::Func
                    || (cxx() && is_null_const(k));
            });
            continue;
        }
        if (conv == 'm' && !scan) continue;
        warning(Warn::Format, format_char_loc(lit, i), "unknown conversion type character '%c' in format", conv);
        va = true;
    }
    if (first != SIZE_MAX && next < args.size() && !lacked)
        warning(Warn::Format, lit->loc, "too many arguments for format");
}

void Parser::warn_switch(const Stmt* sw, Type* et, usize cfrom, usize cto) {
    const Vec<Pair<u32, i64>>* sc = enum_scope(et);
    if (!sc || sc->empty()) return;
    bool dflt = false;
    UnorderedSet<i64> cases;
    Vec<Pair<i64, i64>> ranges;
    for (const Stmt* c : sw->list()) {
        if (c->is_default) dflt = true;
        else if (c->expr) ranges.push_back({c->case_value, c->case_hi()});
        else cases.insert(c->case_value);
    }
    auto handled_value = [&](i64 v) {
        if (cases.contains(v)) return true;
        for (auto [lo, hi] : ranges)
            if (lo <= hi ? v >= lo && v <= hi : u64(v) >= u64(lo) && u64(v) <= u64(hi)) return true;
        return false;
    };
    UnorderedSet<i64> values;
    for (const auto& [sym, v] : *sc) values.insert(v);
    Warn w = !dflt && warn_on(Warn::Switch) ? Warn::Switch : Warn::SwitchEnum;
    if (!dflt || warn_on(Warn::SwitchEnum)) {
        Vec<String> missing, handled;
        UnorderedSet<i64> listed;
        String qual = cxx() && scoped_enum(et) ? shown_type(et) + "::" : String();
        for (const auto& [sym, v] : *sc) {
            if (!listed.insert(v).second) continue;
            StringView n = interner().name(sym);
            (handled_value(v) ? handled : missing).push_back(String(n));
        }
        if (!missing.empty()) {
            auto join = [](const Vec<String>& xs, const String& pre, const String& post) {
                usize shown = xs.size() > 4 ? 3 : xs.size();
                String out;
                for (usize k = 0; k < shown; ++k) {
                    if (k) out += k + 1 == shown && shown == xs.size() ? " and " : ", ";
                    out += "'" + pre + xs[k] + post + "'";
                }
                if (shown < xs.size()) out += " and " + std::to_string(xs.size() - shown) + " more";
                return out;
            };
            usize total = missing.size() + handled.size();
            const char* has = dflt ? "has its own case" : "is handled";
            if (handled.empty()) diag_label("no enumerator {}", has);
            else if (handled.size() <= 3)
                diag_label("only {} {}", join(handled, qual, ""),
                           handled.size() == 1 ? has : dflt ? "have their own case" : "are handled");
            else diag_label("%zu of %zu %s", handled.size(), total, dflt ? "have their own case" : "handled");
            String cs = join(missing, "case " + qual, ":");
            if (dflt) diag_help("add {}", cs);
            else diag_help("add {}, or a 'default:'", cs);
            span_tokens(cfrom, cto);
            warning(w, toks_[cfrom].loc(), "enumeration value{} {} not handled in switch", missing.size() == 1 ? "" : "s",
                    join(missing, "", ""));
        }
    }
    if (!warn_on(Warn::Switch)) return;
    String ename;
    for (const Stmt* c : sw->list())
        if (!c->is_default && !c->expr && !values.contains(c->case_value)) {
            if (ename.empty()) {
                const EnumDef* d = enum_def(et);
                ename = d && !d->c_name.empty() ? d->c_name : shown_type(et);
            }
            warning(Warn::Switch, c->loc, "case value '%lld' not in enumerated type '%s'",
                    static_cast<long long>(c->case_value), ename.c_str());
        }
}

static bool guard_ctor(const Func* m, const Type* t) {
    for (usize k = m->hidden; m->ty && k < m->ty->params.size(); ++k) {
        Type* p = m->ty->params[k];
        if (p->kind == TypeKind::Ref && !p->rref && !(p->pcv & Type::cv_const) && !(p->base->cv & Type::cv_const)
            && !(p->base->is_struct() && p->base->sd == t->sd))
            return true;
    }
    return false;
}

void Parser::warn_unused_raii(const Expr* e, usize from) {
    Type* t = Types::unqual(e->ty);
    if (!t->is_class() || !t->sd || !t->sd->dtor || pos_ < from + 3 || pos_ > toks_.size()) return;
    usize close = pos_ - 1;
    Tok ck = toks_[close].kind;
    if (ck != Tok::RParen && ck != Tok::RBrace) return;
    usize open = close;
    for (int d = 0;; --open) {
        Tok k = toks_[open].kind;
        if (k == Tok::RParen || k == Tok::RBrace) ++d;
        else if ((k == Tok::LParen || k == Tok::LBrace) && --d == 0) break;
        if (open == from) return;
    }
    if (open == from || open + 1 == close) return;
    usize last_name = SIZE_MAX;
    for (usize k = from, depth = 0; k < open; ++k) {
        Tok x = toks_[k].kind;
        if (x == Tok::Lt) ++depth;
        else if (x == Tok::Gt) --depth;
        else if (x == Tok::Shr) depth -= 2;
        else if (depth == 0 && x == Tok::Ident) last_name = k;
        else if (depth == 0 && x != Tok::ColonColon) return;
    }
    if (last_name == SIZE_MAX) return;
    StringView shown_t = interner().name(t->sd->name), nm = interner().name(toks_[last_name].sym);
    if (usize lt = shown_t.find('<'); lt != StringView::npos) shown_t = shown_t.substr(0, lt);
    if (usize c = shown_t.rfind("::"); c != StringView::npos) shown_t = shown_t.substr(c + 2);
    if (shown_t != nm) {
        Type* alias = typedef_named(toks_[last_name].sym);
        if (!alias || Types::unqual(alias) != t) return;
    }
    const Func* m = nullptr;
    for (Vec<const Expr*> todo{e}; !todo.empty() && !m;) {
        const Expr* x = todo.back();
        todo.pop_back();
        if (!x) continue;
        if (x->kind == ExprKind::Call && x->fn && x->fn->is_ctor && x->fn->cls && x->fn->cls->sd == t->sd) m = x->fn;
        else if (x->kind == ExprKind::Comma) todo.push_back(x->b), todo.push_back(x->a);
    }
    if (!m || !guard_ctor(m, t)) return;
    String shown = shown_type(t);
    bool decl = ck == Tok::RParen && close == open + 2 && toks_[open + 1].kind == Tok::Ident;
    if (diag_quiet()) return;
    String gname = raii_guard_name();
    diag_fix_insert_after(toks_[open - 1].loc(), (" " + gname).c_str());
    diag_fix_suggest_only();
    if (decl) {
        StringView v = interner().name(toks_[open + 1].sym);
        if (u32 n = diag_span_len(toks_[from].loc(), toks_[close].loc())) diag_span(toks_[from].loc(), n);
        diag_label("declares '{} {}'", shown, v);
        diag_help("name the guard so it guards '{}' until the end of the scope", v);
        warning(Warn::UnusedRaii, toks_[from].loc(), "this declares a new variable '{}', not a guard of '{}'",
                v, v);
    } else {
        diag_help("name the object so that it lives to the end of the scope");
        warning(Warn::UnusedRaii, toks_[from].loc(),
                "temporary '{}' is destroyed at the end of the statement: it guards nothing", shown);
    }
}

String Parser::raii_guard_name() {
    if (raii_fn_ != fn_) raii_fn_ = fn_, raii_used_ = 0;
    for (u32 k = raii_used_ + 1;; ++k) {
        String name = k == 1 ? String("guard") : "guard" + std::to_string(k);
        if (lookup(interner().intern(name))) continue;
        raii_used_ = k;
        return name;
    }
}

void Parser::warn_raii_declaration(Type* t, usize from) {
    t = Types::unqual(t);
    if (!t->is_class() || !t->sd || !t->sd->dtor || pos_ <= from) return;
    const Entry* old = lookup(peek(1).sym);
    if (!old || old->kind != EntryKind::Var) return;
    bool guard = false, dflt = false;
    for (const Func* m : t->sd->methods) {
        if (!m->is_ctor || !m->ty) continue;
        if (m->ty->params.size() == m->hidden || (!m->defaults.empty() && m->defaults[0])) dflt = true;
        guard |= guard_ctor(m, t);
    }
    for (const TemplateDef* mt : t->sd->member_templates)
        dflt |= mt->name == t->sd->name;
    if (!guard || (dflt && !warn_on(Warn::UnusedRaii))) return;
    StringView v = interner().name(peek(1).sym);
    const Var* ov = static_cast<const Var*>(old->p);
    const Type* vt = ov && ov->ty ? Types::unqual(ov->ty) : nullptr;
    bool mutex = vt && vt->is_class() && shown_type(const_cast<Type*>(vt)).find("mutex") != String::npos;
    String meant = mutex ? "a lock on the mutex '" + String(v) + "'" : "a guard of '" + String(v) + "'";
    String shown = Types::display(t);
    SrcLoc at = toks_[from].loc();
    if (!diag_quiet()) {
        if (u32 n = diag_span_len(at, toks_[pos_ + 2].loc())) diag_span(at, n);
        diag_label("declares '{} {}'{}", shown, v,
                   dflt ? "" : " (no constructor takes 0 arguments)");
        String gname = raii_guard_name();
        diag_fix_insert_after(toks_[pos_ - 1].loc(), (" " + gname).c_str());
        if (dflt) diag_fix_suggest_only();
        diag_help("name the guard so it {} '{}' until the end of the scope", mutex ? "locks" : "guards",
                  v);
    }
    if (dflt)
        warning(Warn::UnusedRaii, at, "this declares a new variable '{}', not {}", v,
                meant);
    else
        fatal(at, "this declares a new variable '{}', not {}", v, meant);
}

}
