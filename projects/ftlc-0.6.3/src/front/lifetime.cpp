// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

void Parser::span_tokens(usize from, usize to) {
    if (from >= toks_.size()) return;
    if (to >= toks_.size() || to < from) to = from;
    diag_span_to(toks_[from].loc(), toks_[to].loc());
}
u32 Parser::tokens_len(usize from, usize to) const {
    if (from >= toks_.size() || to >= toks_.size() || to < from) return 0;
    return diag_span_len(toks_[from].loc(), toks_[to].loc());
}
usize Parser::expr_last_token(usize k) const {
    usize j = k;
    for (Tok t; j < toks_.size() && (t = toks_[j].kind) != Tok::Semi && t != Tok::Comma && t != Tok::Colon && t != Tok::Eof
                && !closes(t);)
        j = top_next(j);
    return j < toks_.size() && j > k ? j - 1 : k;
}

Var* Parser::local_object(const Expr* e) const {
    while (e && e->kind == ExprKind::Member) e = e->a;
    if (!e || !fn_) return nullptr;
    Var* v = nullptr;
    if (e->kind == ExprKind::Var) {
        v = e->var;
        if (!v || v->ty->kind == TypeKind::Ref || v->prvalue || v->alias || v->at_ptr || v->bf_obj()) return nullptr;
    } else if (e->kind == ExprKind::Deref && e->a && e->a->kind == ExprKind::Var) {
        v = e->a->var;
        if (!v || v->ty->kind != TypeKind::Ref || !v->ty->copy_in
            || !contains(fn_->params, v))
            return nullptr;
    } else {
        return nullptr;
    }
    if (v->global || v->tls || !v->name) return nullptr;
    if (v->loc.line == 0 && !contains(fn_->params, v)) return nullptr;
    StringView n = interner().name(v->name);
    if (n.empty() || n.find_first_of(".#<$ ") != StringView::npos || n.starts_with("__")) return nullptr;
    return v;
}

static bool is_view_type(const Type* t) {
    if (!t || !t->is_struct() || !t->sd) return false;
    if (t->sd->str_view) return true;
    const TemplateDef* td = t->sd->tmpl;
    return td && td->runtime && interner().name(td->name) == "span";
}

static bool owns_storage(const Type* t) {
    return t && (t->is_string() || t->kind == TypeKind::Array || t->is_vector());
}

static bool is_temporary(const Expr* e) {
    return e && e->kind == ExprKind::Comma && e->b && e->b->kind == ExprKind::Var && e->b->var && e->b->var->prvalue;
}

void Parser::check_return_lifetime(Expr* e, Type* rt, usize from) {
    if (!rt || !e || soft_depth > 0 || pos_ <= from) return;
    usize to = pos_ - 1;
    Var* v = nullptr;
    const char* what = nullptr;
    bool temp = false;
    if (rt->kind == TypeKind::Ref) {
        if (ref_init_kind(rt, e, true) == 1) {
            span_tokens(from, to);
            warning(
                Warn::ReturnLocalAddr, toks_[from].loc(), "returning a reference to a temporary '{}' converted from '{}'",
                Types::display(rt->base), Types::display(Types::unqual(e->ty)));
            return;
        }
        what = "a reference to";
        v = local_object(e);
        bool named = true;
        for (usize k = from; k <= to; ++k)
            named &= toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon || toks_[k].kind == Tok::LParen
                || toks_[k].kind == Tok::RParen;
        temp = !v
            && (is_temporary(e) || ((e->kind == ExprKind::Int || e->kind == ExprKind::Float) && !named)
                || (e->kind >= ExprKind::Add && e->kind <= ExprKind::LogOr)
                || (e->kind == ExprKind::Call && e->ty && e->ty->kind != TypeKind::Void));
    } else if (rt->kind == TypeKind::Ptr) {
        what = "a pointer to";
        if (e->kind == ExprKind::AddrOf) v = local_object(e->a);
        else if (e->ty && e->ty->kind == TypeKind::Array) v = local_object(e);
    } else if (is_view_type(rt)) {
        what = "a view of";
        if (owns_storage(e->ty)) {
            v = local_object(e);
            temp = !v && is_temporary(e);
        }
    }
    if (!v && !temp) return;
    span_tokens(from, to);
    if (temp) {
        diag_label("this temporary is destroyed at the end of the return statement");
        diag_note("the caller gets a dangling {}; return by value instead", rt->kind == TypeKind::Ref ? "reference" : "view");
        warning(Warn::ReturnLocalAddr, toks_[from].loc(), "returning {} a temporary", what);
        return;
    }
    StringView n = interner().name(v->name);
    bool param = contains(fn_->params, v);
    String fname = fn_->cls && fn_->cls->sd->is_closure ? String("the lambda")
                                                        : "'" + String(last_name(interner().name(fn_->name))) + "'";
    if (v->loc.line) {
        diag_label("dangles: '{}' is destroyed when {} returns", n, fname);
        diag_secondary(v->loc, 0, "declared here");
    } else {
        diag_label("dangles: the parameter '{}' is a copy, destroyed when {} returns", n,
                   fname);
    }
    warning(Warn::ReturnLocalAddr, toks_[from].loc(), "returning {} {} '{}'", what,
            param ? "parameter" : "local variable", n);
}

void Parser::check_view_init(Type* ty, Expr* init, u32 name, usize from) {
    if (!init || soft_depth > 0 || !is_view_type(ty) || !owns_storage(init->ty) || !is_temporary(init) || pos_ <= from)
        return;
    StringView n = interner().name(name);
    const char* what = init->ty->is_string() ? "string" : "vector";
    span_tokens(from, pos_ - 1);
    diag_label("this temporary {} is destroyed at the end of the declaration", what);
    diag_note("every later use of '{}' reads freed memory", n);
    diag_help("keep the {} alive in a named variable and view that, or make '{}' a std::{}", what, n, what);
    warning(Warn::Dangling, toks_[from].loc(), "'{}' views a temporary that is destroyed right away", n);
}

void Parser::note_move(Expr* x) {
    if (in_runtime() || soft_depth > 0 || !fn_ || pos_ < 3 || unevaluated()) return;
    usize k = pos_ - 2;
    if (toks_[pos_ - 1].kind != Tok::RParen || toks_[k].kind != Tok::Ident || toks_[k - 1].kind != Tok::LParen) return;
    Var* v = local_object(x);
    if (!v || (x->kind == ExprKind::Var && x->var != v)) return;
    if (v->is_const || (v->cv & Var::obj_const) || toks_[k].sym != v->name) return;
    Type* t = unref(v->ty);
    if (t->kind == TypeKind::Struct && t->sd
        && (t->sd->tmpl ? t->sd->tmpl->runtime : any_of(t->sd->methods, [](const Func* f) { return f->runtime; }))) {
        StringView tn = last_name(interner().name(t->sd->tmpl ? t->sd->tmpl->name : t->sd->name));
        for (const char* n : {"unique_ptr", "shared_ptr", "weak_ptr", "unique_lock", "shared_lock", "thread", "jthread",
                              "any", "future", "shared_future", "promise", "packaged_task"})
            if (tn == n) return;
    }
    bool observable = t->is_owning()
        || (t->is_struct() && t->sd && !t->sd->is_closure && any_of(t->sd->methods, [&](const Func* m) {
               return m->is_ctor && m->ty->params.size() == 2u && m->ty->params[1]->kind == TypeKind::Ref
                   && m->ty->params[1]->rref && m->ty->params[1]->base->is_struct()
                   && m->ty->params[1]->base->sd == t->sd && !m->defaulted;
           }));
    if (!observable) return;
    if (contains(move_cands_, k, &MoveCand::at)) return;
    move_cands_.push_back({fn_, k});
}

void Parser::check_moves(Func* f) {
    usize w = 0;
    usize end = min(pos_, toks_.size()), lo = end;
    Vec<u32> names;
    for (const MoveCand& c : move_cands_)
        if (c.owner == f) lo = min(lo, c.at), names.push_back(toks_[c.at].sym);
    seen_names(names, lo, end);
    for (usize i = 0; i < move_cands_.size(); ++i) {
        MoveCand c = move_cands_[i];
        if (c.owner != f) {
            move_cands_[w++] = c;
            continue;
        }
        u32 sym = toks_[c.at].sym;
        usize s = c.at;
        bool ok = true;
        for (int d = 0; s > 0; --s) {
            Tok k = toks_[s - 1].kind;
            if (k == Tok::RParen || k == Tok::RBrack) ++d;
            if (k == Tok::LParen || k == Tok::LBrack) {
                if (--d < 0) {
                    if (k == Tok::LBrack) ok = false;
                    if (s >= 2) {
                        Tok p = toks_[s - 2].kind;
                        if (p == Tok::KwIf || p == Tok::KwWhile || p == Tok::KwFor || p == Tok::KwSwitch) ok = false;
                    }
                    d = 0;
                }
            }
            if (d <= 0 && (k == Tok::Semi || k == Tok::LBrace || k == Tok::RBrace)) break;
        }
        if (s < toks_.size()) {
            Tok k0 = toks_[s].kind;
            if (k0 == Tok::KwElse || k0 == Tok::KwDo || k0 == Tok::KwCase || k0 == Tok::KwDefault || k0 == Tok::KwReturn)
                ok = false;
            if (s > 0 && toks_[s - 1].kind == Tok::RParen) ok = false;
        }
        for (usize k = c.at, opened = 0; ok && k > 1; --k) {
            Tok t = toks_[k - 1].kind;
            bool arg = opened || (t == Tok::RBrace && (toks_[k].kind == Tok::Comma || toks_[k].kind == Tok::RParen));
            if (t == Tok::Semi || (!arg && (t == Tok::LBrace || t == Tok::RBrace))) break;
            if (closes(t)) ++opened;
            else if (opens(t) && opened) --opened;
            else if (t == Tok::LParen && tok_named(k - 2, "try_emplace")) ok = false;
        }
        usize e = c.at;
        for (int d = 0; ok && e < end; ++e) {
            Tok k = toks_[e].kind;
            if (k == Tok::LParen || k == Tok::LBrack) ++d;
            if (k == Tok::RParen || k == Tok::RBrack) --d;
            if (d <= 0 && k == Tok::Semi) break;
            if (k == Tok::LBrace || k == Tok::RBrace) ok = false;
        }
        for (usize k = s; ok && k < e; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::Question || t == Tok::AmpAmp || t == Tok::PipePipe || t == Tok::KwFor || t == Tok::KwIf
                || t == Tok::KwWhile || tok_named(k, "co_await") || tok_named(k, "co_yield") || tok_named(k, "throw"))
                ok = false;
            if (k != c.at && t == Tok::Ident && toks_[k].sym == sym && toks_[k + 1].kind == Tok::Assign
                && (k == 0 || (toks_[k - 1].kind != Tok::Dot && toks_[k - 1].kind != Tok::Arrow)))
                ok = false;
        }
        if (ok && c.callee) ok = !keeps_param(c.callee, c.param);
        if (ok) {
            usize q = c.at - 2;
            for (int d = 0; q > 1; --q) {
                Tok t = toks_[q - 1].kind;
                if (t == Tok::Semi && d == 0) break;
                if (closes(t)) ++d;
                if (opens(t) && d-- == 0) break;
            }
            if (q > 1 && toks_[q - 1].kind == Tok::LParen && tok_named(q - 2, "visit")
                && toks_[q].kind == Tok::LBrack && lambda_visitor_keeps(q))
                ok = false;
        }
        usize use = SIZE_MAX;
        bool last = false;
        for (usize k = e + 1, d = 0; ok && k < end && k <= name_seen_[sym].second; ++k) {
            Tok t = toks_[k].kind;
            if (last && t == Tok::Semi) break;
            if (t == Tok::KwReturn || tok_named(k, "throw") || tok_named(k, "co_return")) {
                last = true;
                continue;
            }
            if (t == Tok::LBrace && (toks_[k - 1].kind == Tok::RBrack
                                     || (toks_[k - 1].kind == Tok::RParen && toks_[opener(k - 1) - 1].kind == Tok::RBrack))) {
                k = min(closer(k), end);
                continue;
            }
            if (t == Tok::LBrace) ++d;
            if (t == Tok::RBrace && d-- == 0) break;
            if (t == Tok::KwGoto || t == Tok::KwCase || t == Tok::KwDefault || t == Tok::KwBreak || t == Tok::KwContinue
                || (t == Tok::Ident && toks_[k + 1].kind == Tok::Colon && toks_[k - 1].kind != Tok::Question))
                break;
            if (t != Tok::Ident || toks_[k].sym != sym) continue;
            Tok p = toks_[k - 1].kind, n = toks_[k + 1].kind;
            if (p == Tok::Dot || p == Tok::Arrow || p == Tok::ColonColon) continue;
            if (n == Tok::Assign || p == Tok::Amp || (p == Tok::Ident && !last) || p == Tok::Gt || p == Tok::Star
                || p == Tok::AmpAmp || (p > Tok::LazyBody && p != Tok::KwReturn))
                break;
            if (n == Tok::Dot && (tok_named(k + 2, "clear") || tok_named(k + 2, "assign") || tok_named(k + 2, "reset")
                                  || tok_named(k + 2, "emplace") || tok_named(k + 2, "swap")))
                break;
            usize q = k + 1;
            while (toks_[q].kind == Tok::Dot && toks_[q + 1].kind == Tok::Ident && toks_[q + 2].kind != Tok::LParen) q += 2;
            Tok nq = toks_[q].kind;
            if ((nq == Tok::Dot && (tok_named(q + 1, "empty") || tok_named(q + 1, "size") || tok_named(q + 1, "length")
                                    || tok_named(q + 1, "capacity") || tok_named(q + 1, "has_value")
                                    || tok_named(q + 1, "get_allocator")))
                || nq == Tok::EqEq || nq == Tok::Ne || nq == Tok::Question || p == Tok::Bang)
                break;
            if ((p == Tok::LParen || p == Tok::Comma) && (n == Tok::Comma || n == Tok::RParen)) {
                usize q = enclosing_open(k, 1);
                if (q == SIZE_MAX || toks_[q].kind != Tok::LParen) break;
                //@names-reported (callee names compared; unevaluated operands too)
                static const char* const out_params[] = {"getline", "swap", "move", "exchange", "addressof", "read",
                    "scanf", "sscanf", "fscanf", "from_chars", "tie", "forward", "get", "decltype", "alignof", "typeid"};
                //@end
                if (toks_[q - 1].kind != Tok::Ident
                    || any_of(out_params, [&](const char* o) { return tok_named(q - 1, o); }))
                    break;
            }
            use = k;
            break;
        }
        if (use == SIZE_MAX) continue;
        StringView n = interner().name(sym);
        diag_label("used here after the move");
        usize mf = c.at, mt = c.at;
        if (mf >= 2 && toks_[mf - 1].kind == Tok::LParen && toks_[mf - 2].kind == Tok::Ident) {
            mf -= 2;
            if (mf >= 2 && toks_[mf - 1].kind == Tok::ColonColon && toks_[mf - 2].kind == Tok::Ident) mf -= 2;
            if (mt + 1 < toks_.size() && toks_[mt + 1].kind == Tok::RParen) ++mt;
        }
        diag_secondary(toks_[mf].loc(), tokens_len(mf, mt), "moved from here: its value is now unspecified");
        diag_help("give '{}' a new value before using it again, or pass a copy instead of std::move", n);
        warning(Warn::UseAfterMove, toks_[use].loc(), "'{}' is used after it was moved from", n);
    }
    for (u32 n : names) name_seen_[n] = {SIZE_MAX, SIZE_MAX};
    move_cands_.resize(w);
}

bool Parser::body_moves(usize from, u32 sym) {
    usize end = toks_.size(), body = from;
    if (from >= end) return true;
    if (toks_[from].kind == Tok::Colon)
        for (body = from + 1; body < end; body = top_next(body))
            if (toks_[body].kind == Tok::LBrace && (toks_[body - 1].kind == Tok::RParen || toks_[body - 1].kind == Tok::RBrace))
                break;
    if (body >= end || toks_[body].kind != Tok::LBrace) return true;
    body = min(closer(body), end);
    for (usize k = from + 1; k < body; ++k) {
        if (toks_[k].kind != Tok::Ident || toks_[k].sym != sym) continue;
        Tok p = toks_[k - 1].kind, n = toks_[k + 1].kind;
        if (p == Tok::Dot || p == Tok::Arrow || p == Tok::ColonColon) continue;
        if (p == Tok::RParen && toks_[k - 2].kind == Tok::KwVoid && toks_[k - 3].kind == Tok::LParen) continue;
        bool safe = n == Tok::Dot || n == Tok::Arrow || n == Tok::LBrack || n == Tok::EqEq || n == Tok::Ne
            || n == Tok::Lt || n == Tok::Gt || n == Tok::Le || n == Tok::Ge || p == Tok::Shl || p == Tok::EqEq
            || p == Tok::Ne || p == Tok::Lt || p == Tok::Le || p == Tok::Ge || p == Tok::Bang;
        if (!safe || p == Tok::Assign || p == Tok::Colon || p == Tok::RParen) return true;
        for (usize j = k; j-- > from;) {
            Tok t = toks_[j].kind;
            if (t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace || (closes(t) && (j = opener(j, from)) == SIZE_MAX))
                break;
            if (t == Tok::LParen
                     && (toks_[j - 1].kind == Tok::Gt || tok_named(j - 1, "move") || tok_named(j - 1, "forward")
                         || tok_named(j - 1, "exchange") || tok_named(j - 1, "move_if_noexcept")))
                return true;
        }
    }
    return false;
}

bool Parser::keeps_param(Func* f, u32 i) {
    Type* p = f->ty->params[i];
    if (!p->rref) return true;
    if (f->runtime || library_instance(f))
        return f->inst_of && interner().name(f->inst_of->name) == "forward_as_tuple";
    if (f->is_virtual || f->defaulted || f->implicit) return false;
    usize at = f->lazy ? f->lazy->pos : 0;
    if (!f->lazy && !f->is_ctor)
        if (auto it = body_at_.find(f); it != body_at_.end()) at = it->second;
    const auto& ps = f->lazy ? f->lazy->params : f->params;
    usize j = i - (ps.size() < f->ty->params.size() ? f->ty->params.size() - ps.size() : 0);
    if (!at || j >= ps.size() || body_moves(at, ps[j]->name)) return false;
    return none_of(f->pack_syms(), [&](u32 s) { return body_moves(at, s); });
}

bool Parser::lambda_visitor_keeps(usize lb) {
    usize k = closer(lb), end = toks_.size();
    if (++k >= end || toks_[k].kind != Tok::LParen) return false;
    Vec<u32> names;
    bool ref = false;
    for (int d = 0; ++k < end;) {
        Tok t = toks_[k].kind;
        if (d == 0 && (t == Tok::Comma || t == Tok::RParen)) {
            if (!ref || toks_[k - 1].kind != Tok::Ident) return false;
            names.push_back(toks_[k - 1].sym);
            ref = false;
            if (t == Tok::RParen) break;
            continue;
        }
        if (opens(t)) ++d;
        if (closes(t)) --d;
        if (d == 0 && (t == Tok::Amp || t == Tok::AmpAmp)) ref = true;
        if (d == 0 && (t == Tok::Assign || t == Tok::Ellipsis)) return false;
    }
    while (++k < end && toks_[k].kind != Tok::LBrace)
        if (toks_[k].kind == Tok::Semi || toks_[k].kind == Tok::LParen) return false;
    if (k >= end || names.empty()) return false;
    return none_of(names, [&](u32 s) { return body_moves(k, s); });
}

static bool is_std_error_code(const StructDef* sd) {
    StringView n = interner().name(sd->name);
    if (n != "std::error_code" && n != "error_code") return false;
    return any_of(sd->methods, [](const Func* f) { return f->runtime; });
}

bool Parser::warn_unchecked(Func* f, usize from) {
    Type* t = f->ty->base;
    if (!t || !t->is_struct() || !t->sd || f->is_ctor || soft_depth > 0) return false;
    StringView fname = interner().name(f->name);
    if (fname.contains("operator") || fname.contains("lambda")) return false;
    const TemplateDef* td = t->sd->tmpl;
    StringView tn = td && td->runtime ? interner().name(td->name) : StringView();
    const char* what = tn == "expected" ? "std::expected"
        : tn == "optional"             ? "std::optional"
        : is_std_error_code(t->sd)         ? "std::error_code"
                                       : nullptr;
    if (!what) return false;
    fname = last_name(fname);
    if (usize c = fname.find('<'); c != StringView::npos) fname = fname.substr(0, c);
    String call = pos_ > from ? diag_source_text(toks_[from].loc(), toks_[pos_ - 1].loc()) : String();
    if (call.empty() || call.size() > 48) call = String(fname) + "(...)";
    if (pos_ > from) span_tokens(from, pos_ - 1);
    diag_label(what[5] == 'o' ? "a missing value here would go unnoticed" : "an error here would go unnoticed");
    if (what[5] == 'e' && what[6] == 'r')
        diag_help("check it: 'if (auto ec = {}) ...', or discard it explicitly: '(void){};'", call, call);
    else
        diag_help("check it: 'if (auto r = {}; !r) ...', or discard it explicitly: '(void){};'", call,
                  call);
    warning(Warn::UncheckedResult, toks_[from].loc(), "the {} returned by '{}' is discarded", what,
            fname);
    return true;
}

static bool own_copy_ops(const StructDef* sd, int depth = 0) {
    if (sd->sm.declared || depth > 8) return true;
    for (const Func* m : sd->methods) {
        if (m->is_static || m->ty->params.size() != 2u) continue;
        if (!m->is_ctor && m->method != S_assign) continue;
        const Type* p = m->ty->params[1];
        if (p->kind == TypeKind::Ref) p = p->base;
        if (p->is_struct() && p->sd == sd) return true;
    }
    for (const BaseSpec& b : sd->bases)
        if (b.ty && b.ty->sd && own_copy_ops(b.ty->sd, depth + 1)) return true;
    for (const Field& f : sd->fields)
        if (f.ty->copies_by_ctor() && f.ty->sd && f.ty->sd != sd && own_copy_ops(f.ty->sd, depth + 1)) return true;
    return false;
}

void Parser::note_resource_class(Type* st) {
    StructDef* sd = st->sd;
    Func* d = sd->dtor;
    if (!d || d->defaulted || !d->lazy || d->lazy->pos == 0 || sd->tmpl || sd->is_union || sd->is_closure
        || sd->local_id || own_copy_ops(sd))
        return;
    usize k = d->lazy->pos;
    if (k >= toks_.size() || toks_[k].kind != Tok::LBrace) return;
    auto is_this = [&](usize i) {
        return i < toks_.size() && toks_[i].kind == Tok::Ident && toks_[i].sym == S_this;
    };
    auto field_at = [&](usize i) -> const Field* {
        if (is_this(i) && toks_[i + 1].kind == Tok::Arrow) i += 2;
        if (toks_[i].kind != Tok::Ident) return nullptr;
        for (const Field& f : sd->fields)
            if (f.name == toks_[i].sym && (f.ty->kind == TypeKind::Ptr || f.ty->is_integer())) return &f;
        return nullptr;
    };
    //@names-reported (callee names compared)
    static const char* const closers[] = {"close", "fclose", "closedir", "pclose", "free", "munmap", "dlclose"};
    //@end
    usize end = min(toks_.size(), k + 4096);
    for (usize i = k + 1, depth = 0; i < end; ++i) {
        Tok t = toks_[i].kind;
        if (t == Tok::LBrace) ++depth;
        if (t == Tok::RBrace && depth-- == 0) break;
        if (t != Tok::Ident) continue;
        const Field* f = nullptr;
        const char* verb = nullptr;
        usize at = i;
        if (tok_named(i, "delete")) {
            usize j = i + 1;
            if (toks_[j].kind == Tok::LBrack && toks_[j + 1].kind == Tok::RBrack) j += 2;
            f = field_at(j);
            verb = "delete";
        } else if (toks_[i + 1].kind == Tok::LParen && toks_[i - 1].kind != Tok::Dot && toks_[i - 1].kind != Tok::Arrow) {
            for (const char* c : closers)
                if (tok_named(i, c)) {
                    verb = c;
                    break;
                }
            if (verb) {
                f = field_at(i + 2);
                usize after = i + 3 + (is_this(i + 2) ? 2 : 0);
                if (f && toks_[after].kind != Tok::RParen && toks_[after].kind != Tok::Comma) f = nullptr;
                verb = verb[0] == 'f' && verb[1] == 'r' ? "free" : verb[0] == 'm' ? "unmap" : "close";
            }
        } else if (usize th = is_this(i) ? 2 : 0; (f = field_at(i)) && toks_[i + 1 + th].kind == Tok::Arrow) {
            usize m = i + 2 + th;
            if (!(tok_named(m, "release") || tok_named(m, "Release") || tok_named(m, "destroy"))
                || toks_[m + 1].kind != Tok::LParen || f->ty->kind != TypeKind::Ptr)
                f = nullptr;
            verb = "release";
        }
        if (f && verb && (verb[0] != 'd' || f->ty->kind == TypeKind::Ptr)) {
            res_classes_.push_back({sd, verb, toks_[at].loc(), f->name, false});
            return;
        }
    }
}

static const char* verb_past(const char* v) {
    return v[0] == 'd' ? "deletes" : v[0] == 'f' ? "frees" : v[0] == 'u' ? "unmaps" : v[0] == 'c' ? "closes" : "releases";
}

void Parser::check_resource_copy(Type* cls, Expr* dst, Expr* src, SrcLoc loc, bool construct) {
    if (in_runtime() || soft_depth > 0 || !warn_on(Warn::ResourceCopy) || !src->ty || !src->ty->is_struct()
        || src->ty->sd != cls->sd)
        return;
    ResClass* rc = nullptr;
    for (ResClass& r : res_classes_)
        if (r.sd == cls->sd) rc = &r;
    if (!rc) return;
    if (!src->is_lvalue() || (src->kind == ExprKind::Var && src->var && src->var->prvalue)) return;
    if (dst->kind == ExprKind::Deref && dst->a && dst->a->kind == ExprKind::Var && dst->a->var == ret_slot_) return;
    if (fn_ && (fn_->cls == cls || (fn_->runtime))) return;
    rc->reported = true;
    StringView cn = last_name(interner().name(cls->sd->name)), fn = interner().name(rc->field);
    diag_label("{} '{}' with the implicit {}", construct ? "this copies" : "this assigns", cn,
               construct ? "copy constructor" : "copy assignment");
    diag_secondary(rc->at, 0, "'~{}' {} '{}': the copy and the original would both do it", cn,
                 verb_past(rc->verb), fn);
    diag_help("make '{}' move-only: '{}(const {}&) = delete;' and a move constructor that empties the source",
              cn, cn, cn);
    warning(Warn::ResourceCopy, src->loc.line ? src->loc : loc, "copying '{}' would {} '{}' twice", cn, rc->verb, fn);
}

void Parser::report_resource_classes() {
    if (!warn_explicit(Warn::ResourceCopy)) res_classes_.clear();
    for (ResClass& r : res_classes_) {
        if (r.reported) continue;
        StringView cn = last_name(interner().name(r.sd->name)), fn = interner().name(r.field);
        diag_label("a copy would {} '{}' a second time", r.verb, fn);
        diag_help("make it move-only: '{}(const {}&) = delete; {}& operator=(const {}&) = delete;'",
                  cn, cn, cn, cn);
        warning(Warn::ResourceCopy, r.at, "'{}' {} '{}' in its destructor but is copyable", cn, verb_past(r.verb), fn);
    }
    res_classes_.clear();
}

void Parser::check_delete_dtor(Type* t, SrcLoc loc) {
    StructDef* sd = t->sd;
    if (in_runtime() || soft_depth > 0 || !sd || !sd->polymorphic || sd->vtable.empty()) return;
    for (const Func* v : sd->vtable)
        if (v->method == S_dtor) return;
    if (sd->dtor_hidden || sd->is_final) return;
    StringView cn = last_name(interner().name(sd->name));
    bool abstract = any_of(sd->vtable, [](const Func* f) { return f->is_pure; });
    for (usize k = pos_; k-- > 0 && k + 64 > pos_;)
        if (toks_[k].line == loc.line && toks_[k].col == loc.col) {
            span_tokens(k, pos_ - 1);
            break;
        }
    if (abstract)
        diag_label("'{}' is abstract: this deletes a derived object, whose destructor does not run", cn);
    else
        diag_label("if this points to a class derived from '{}', its destructor does not run", cn);
    usize tilde = 0;
    if (sd->dtor && sd->dtor->lazy && sd->dtor->lazy->pos > 0)
        for (usize k = sd->dtor->lazy->pos; k-- > 0 && k + 8 > sd->dtor->lazy->pos;)
            if (toks_[k].kind == Tok::Tilde) {
                tilde = k;
                break;
            }
    if (tilde) diag_secondary(toks_[tilde].loc(), tokens_len(tilde, tilde + 1), "the destructor of '{}' is not virtual", cn);
    else diag_note("'{}' has virtual functions but its destructor is not virtual", cn);
    diag_help("declare it virtual in '{}': 'virtual ~{}() = default;'", cn, cn);
    warning(Warn::DeleteNonVirtualDtor, loc,
            "deleting an object of {} class type '{}' which has a non-virtual destructor", abstract ? "abstract" : "polymorphic",
            cn);
}

static bool reallocates(StringView m) {
    return m == "push_back" || m == "emplace_back" || m == "insert" || m == "emplace" || m == "resize"
        || m == "reserve" || m == "clear" || m == "assign" || m == "shrink_to_fit" || m == "append_range"
        || m == "insert_range";
}

void Parser::note_vector_view(Expr* vec, u32 ref, usize vec_at, usize from, bool loop, bool is_ref) {
    if (in_runtime() || soft_depth > 0 || !fn_ || !vec) return;
    const Expr* e = vec->kind == ExprKind::Deref && vec->a && vec->a->kind == ExprKind::Var ? vec->a : vec;
    if (e->kind != ExprKind::Var || !e->var || e->var->global || toks_[vec_at].sym != e->var->name) return;
    Type* t = e->var->ty->kind == TypeKind::Ref || e->var->ty->kind == TypeKind::Ptr ? e->var->ty->base : e->var->ty;
    if (vec->kind == ExprKind::Var && !e->var->ty->is_vector()) return;
    if (!t || !t->is_vector()) return;
    if (contains(view_cands_, vec_at, &ViewCand::vec_at)) return;
    view_cands_.push_back({ref, e->var->name, vec_at, from, fn_, loop, is_ref});
}

void Parser::note_iterator_decl(Type* ty, u32 name, usize from) {
    if (in_runtime() || soft_depth > 0 || !fn_ || !name) return;
    usize k = from, end = pos_;
    bool addr = toks_[k].kind == Tok::Amp;
    if (addr) ++k;
    if (toks_[k].kind != Tok::Ident) return;
    usize vec_at = k++;
    bool iter = false, elem = false;
    if (toks_[k].kind == Tok::Dot && toks_[k + 1].kind == Tok::Ident && toks_[k + 2].kind == Tok::LParen
        && toks_[k + 3].kind == Tok::RParen && k + 4 == end) {
        StringView m = interner().name(toks_[k + 1].sym);
        iter = !addr && (m == "begin" || m == "end" || m == "cbegin" || m == "cend" || m == "rbegin" || m == "rend"
                         || m == "crbegin" || m == "crend" || m == "data");
        elem = m == "front" || m == "back";
    } else if (toks_[k].kind == Tok::LBrack && toks_[end - 1].kind == Tok::RBrack) {
        if (closer(k) + 1 != end) return;
        elem = true;
    }
    if (!iter && !elem) return;
    if (elem && !(addr ? ty->kind == TypeKind::Ptr : ty->kind == TypeKind::Ref)) return;
    const Entry* e = lookup(toks_[vec_at].sym);
    if (!e || e->kind != EntryKind::Var) return;
    Var* v = static_cast<Var*>(e->p);
    Expr* ve = var_node(v, v->ty, toks_[vec_at].loc());
    if (v->ty->kind == TypeKind::Ref) ve = un(ExprKind::Deref, v->ty->base, ve);
    usize q = from;
    while (q > 0 && q + 16 > from && toks_[q - 1].kind != Tok::Semi && toks_[q - 1].kind != Tok::LBrace
           && toks_[q - 1].kind != Tok::RBrace && toks_[q - 1].kind != Tok::LParen)
        --q;
    if (iter && q >= 2 && toks_[q - 1].kind == Tok::LParen && toks_[q - 2].kind == Tok::KwFor) {
        usize r = closer(q - 1);
        if (r + 1 < toks_.size()) note_vector_view(ve, name, vec_at, r + 1, true);
        return;
    }
    note_vector_view(ve, name, vec_at, end, false, elem && !addr);
}

void Parser::check_views(Func* f, usize body_start) {
    usize w = 0, end = min(pos_, toks_.size());
    Vec<u32> names;
    for (const ViewCand& c : view_cands_)
        if (c.owner == f) names.push_back(c.ref), names.push_back(c.vec);
    seen_names(names, body_start, end);
    auto is_jump = [&](usize k) {
        Tok t = toks_[k].kind;
        return t == Tok::KwReturn || t == Tok::KwBreak || t == Tok::KwContinue || t == Tok::KwGoto || t == Tok::KwCase
            || t == Tok::KwDefault || tok_named(k, "throw") || tok_named(k, "co_return");
    };
    auto modifies = [&](usize k, u32 vec) {
        return toks_[k].kind == Tok::Ident && toks_[k].sym == vec && toks_[k + 1].kind == Tok::Dot
            && toks_[k + 2].kind == Tok::Ident && toks_[k + 3].kind == Tok::LParen
            && reallocates(interner().name(toks_[k + 2].sym)) && toks_[k - 1].kind != Tok::Dot
            && toks_[k - 1].kind != Tok::Arrow && toks_[k - 1].kind != Tok::ColonColon;
    };
    for (usize i = 0; i < view_cands_.size(); ++i) {
        ViewCand c = view_cands_[i];
        if (c.owner != f) {
            view_cands_[w++] = c;
            continue;
        }
        StringView vn = interner().name(c.vec);
        if (c.ref == 0 || c.loop) {
            usize k = c.from;
            usize body_end = k;
            if (toks_[k].kind == Tok::LBrace) {
                body_end = min(closer(k), end);
            } else {
                for (int d = 0; body_end < end; ++body_end) {
                    Tok t = toks_[body_end].kind;
                    if (t == Tok::LBrace || t == Tok::LParen || t == Tok::LBrack) ++d;
                    else if (t == Tok::RParen || t == Tok::RBrack) --d;
                    else if (t == Tok::RBrace && (d <= 0 || (--d == 0 && toks_[body_end + 1].kind != Tok::KwElse))) break;
                    else if (t == Tok::Semi && d == 0) break;
                }
            }
            for (; k < body_end; ++k) {
                if (toks_[k].kind == Tok::KwFor || (toks_[k].kind == Tok::LBrack && toks_[k + 1].kind != Tok::RBrack
                                                    && toks_[k - 1].kind != Tok::Ident && toks_[k - 1].kind != Tok::RBrack
                                                    && toks_[k - 1].kind != Tok::RParen))
                    break;
                if (toks_[k].kind == Tok::Ident && toks_[k].sym == c.vec && k > c.from
                    && (toks_[k - 1].kind == Tok::Ident || toks_[k - 1].kind == Tok::Gt)
                    && toks_[k + 1].kind != Tok::Dot && toks_[k + 1].kind != Tok::Arrow
                    && toks_[k + 1].kind != Tok::LBrack)
                    break;
                if (!modifies(k, c.vec)) continue;
                if (toks_[k - 1].kind == Tok::Assign && toks_[k - 2].kind == Tok::Ident && toks_[k - 2].sym == c.ref)
                    continue;
                usize semi = k;
                for (int d = 0; semi < body_end; ++semi) {
                    Tok t = toks_[semi].kind;
                    if (t == Tok::LParen) ++d;
                    if (t == Tok::RParen) --d;
                    if (d == 0 && t == Tok::Semi) break;
                }
                usize q = semi + 1;
                bool leaves = false;
                for (usize j = q, depth = 0; j < body_end && !leaves; ++j) {
                    Tok t = toks_[j].kind;
                    if (t == Tok::LBrace || t == Tok::LParen || t == Tok::LBrack) ++depth;
                    else if ((t == Tok::RParen || t == Tok::RBrack) && depth) --depth;
                    else if (t == Tok::RBrace && depth-- == 0) break;
                    else if (depth == 0 && (t == Tok::KwIf || t == Tok::KwWhile || t == Tok::KwFor || t == Tok::KwSwitch
                                            || t == Tok::KwDo || t == Tok::KwCase || t == Tok::KwDefault))
                        break;
                    else if (depth == 0 && is_jump(j)) leaves = true;
                }
                if (leaves) break;
                while (q < body_end && toks_[q].kind == Tok::RBrace) ++q;
                if (q < body_end && is_jump(q)) break;
                StringView mn = interner().name(toks_[k + 2].sym);
                span_tokens(k, k + 2);
                if (c.loop) {
                    StringView rn = interner().name(c.ref);
                    diag_label("may reallocate '{}' and invalidate '{}'", vn, rn);
                    diag_secondary(toks_[c.vec_at].loc(), tokens_len(c.vec_at, expr_last_token(c.vec_at)),
                                   "the loop walks '{}' with the iterator '{}'", vn, rn);
                    diag_help("loop over indices instead, or append after the loop");
                    warning(Warn::IteratorInvalidation, toks_[k].loc(), "'{}.{}' inside a loop iterating over '{}'",
                            vn, mn, vn);
                    break;
                }
                diag_label("may reallocate '{}' while the loop iterates over it", vn);
                diag_secondary(toks_[c.vec_at].loc(), tokens_len(c.vec_at, expr_last_token(c.vec_at)),
                               "the range-for holds iterators into '{}' for the whole loop",
                             vn);
                diag_help("loop over indices instead ('for (size_t i = 0; i < {}.size(); ++i)'), or append after the loop",
                          vn);
                warning(Warn::IteratorInvalidation, toks_[k].loc(), "'{}.{}' inside a range-for over '{}'",
                        vn, mn, vn);
                break;
            }
            continue;
        }
        bool reserved = false;
        for (usize k = max(body_start + 1, name_seen_[c.vec].first); k < c.vec_at && !reserved; ++k)
            reserved = toks_[k].kind == Tok::Ident && toks_[k].sym == c.vec && toks_[k - 1].kind != Tok::Dot
                && toks_[k - 1].kind != Tok::Arrow && toks_[k + 1].kind == Tok::Dot && tok_named(k + 2, "reserve");
        if (reserved) continue;
        usize mod = SIZE_MAX, use = SIZE_MAX;
        int d = 0;
        for (usize k = c.from; k < end && k <= name_seen_[c.ref].second; ++k) {
            Tok t = toks_[k].kind;
            if (t == Tok::LBrace) ++d;
            if (t == Tok::RBrace && --d < 0) break;
            if (d == 0 && is_jump(k)) break;
            if (t == Tok::Ident && toks_[k + 1].kind == Tok::Colon && toks_[k - 1].kind != Tok::Question) break;
            if (t != Tok::Ident) continue;
            if (toks_[k].sym == c.ref) {
                Tok p = toks_[k - 1].kind, n = toks_[k + 1].kind;
                if (p == Tok::Dot || p == Tok::Arrow || p == Tok::ColonColon) continue;
                bool rebound = n == Tok::Assign && !c.is_ref;
                if (rebound || p == Tok::Amp || p == Tok::Ident || p > Tok::LazyBody) break;
                if (mod != SIZE_MAX) {
                    use = k;
                    break;
                }
                continue;
            }
            if (mod == SIZE_MAX && d == 0 && modifies(k, c.vec)) {
                mod = k;
                for (int pd = 0; k + 1 < end; ++k) {
                    Tok tk = toks_[k + 1].kind;
                    if (tk == Tok::LParen) ++pd;
                    if (tk == Tok::RParen) --pd;
                    if ((pd == 0 && tk == Tok::Semi) || tk == Tok::LBrace || tk == Tok::RBrace) break;
                }
                usize n = k + 1;
                while (toks_[n].kind == Tok::Semi || toks_[n].kind == Tok::RBrace) {
                    if (toks_[n + 1].kind != Tok::KwElse) break;
                    usize b = n + 2;
                    for (int pd = 0, bd = 0; b < end; ++b) {
                        Tok tk = toks_[b].kind;
                        pd += (tk == Tok::LParen) - (tk == Tok::RParen);
                        bd += (tk == Tok::LBrace) - (tk == Tok::RBrace);
                        if (pd == 0 && bd == 0 && (tk == Tok::Semi || tk == Tok::RBrace)) break;
                    }
                    if (b >= end) break;
                    n = b, k = b;
                }
                continue;
            }
            if (toks_[k].sym == c.vec && toks_[k + 1].kind == Tok::Assign) break;
        }
        if (use == SIZE_MAX) continue;
        StringView rn = interner().name(c.ref);
        diag_label("'{}' may be dangling here", rn);
        diag_secondary(toks_[c.vec_at].loc(), tokens_len(c.vec_at, expr_last_token(c.vec_at)),
                       "'{}' points into '{}' from here", rn, vn);
        bool cleared = interner().name(toks_[mod + 2].sym) == "clear";
        diag_secondary_printf(toks_[mod].loc(), tokens_len(mod, mod + 2),
                       cleared ? "destroys the elements of '%.*s'" : "may move the elements of '%.*s' to new storage",
                       int(vn.size()), vn.data());
        diag_help("use an index instead, or take '{}' again after the call", rn);
        warning_printf(Warn::IteratorInvalidation, toks_[use].loc(),
                cleared ? "'%.*s' is used after '%.*s' was cleared" : "'%.*s' is used after '%.*s' may have reallocated",
                int(rn.size()), rn.data(), int(vn.size()), vn.data());
    }
    for (u32 n : names) name_seen_[n] = {SIZE_MAX, SIZE_MAX};
    view_cands_.resize(w);
}

}
