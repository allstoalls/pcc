// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {
namespace {

static void lex_at(StringView s, Token proto, Vec<Token>& tk) {
    LexResult lx;
    lex(s, lx);
    for (Token t : lx.tokens) {
        if (t.kind == Tok::Eof) continue;
        t.line = proto.line;
        t.col = proto.col;
        t.line_start = false;
        tk.push_back(t);
    }
}

usize Parser::lambda_brace_at(usize k) {
    Tok pk = toks_[k - 1].kind;
    u32 ps = toks_[k - 1].sym;
    if (pk == Tok::Ident && (ps == sym_co_await_ || ps == sym_co_yield_ || ps == sym_co_return_ || ps == sym_co_await_kw_))
        pk = Tok::Comma;
    if (pk == Tok::RParen) {
        usize j = k - 1;
        for (int d = 0; j > 0; --j) {
            d += toks_[j].kind == Tok::RParen ? 1 : toks_[j].kind == Tok::LParen ? -1 : 0;
            if (d == 0) break;
        }
        if (j > 1 && toks_[j - 1].kind == Tok::KwConstexpr) --j;
        if (Tok c = toks_[j ? j - 1 : 0].kind; c == Tok::KwIf || c == Tok::KwFor || c == Tok::KwWhile) pk = Tok::Semi;
    }
    if (pk == Tok::Ident || pk == Tok::RParen || pk == Tok::RBrack || pk == Tok::StrLit || pk == Tok::IntLit
        || pk == Tok::LBrack || toks_[k + 1].kind == Tok::LBrack)
        return 0;
    k = closer(k);
    if (toks_[k].kind == Tok::Eof || toks_[k + 1].kind == Tok::Colon || toks_[k + 1].kind == Tok::Assign) return 0;
    for (int b = 0; toks_[k].kind != Tok::Eof; ++k) {
        Tok kk = toks_[k].kind;
        if (kk == Tok::LParen) ++b;
        else if (kk == Tok::RParen && --b < 0) break;
        else if (b == 0 && (kk == Tok::Semi || kk == Tok::RBrace)) break;
        else if (b == 0 && kk == Tok::LBrace) return k;
    }
    return 0;
}

bool Parser::coroutine_body(usize* resume) {
    bool fn_try = is_ident(S_try) && peek(1).kind == Tok::LBrace;
    if (!cxx() || !fn_ || !(is(Tok::LBrace) || fn_try)) return false;
    usize open = pos_, close = pos_ + fn_try;
    bool coro = false;
    Vec<usize> class_bodies;
    for (int d = 0;; ++close) {
        const Token& t = toks_[close];
        if (t.kind == Tok::Eof) return false;
        if (usize lb = t.kind == Tok::LBrack && close > open ? lambda_brace_at(close) : 0) {
            close = closer(lb);
            if (toks_[close].kind == Tok::Eof) return false;
            class_bodies.push_back(lb), class_bodies.push_back(close);
            continue;
        }
        if ((t.kind == Tok::KwStruct || t.kind == Tok::KwClass || (t.kind == Tok::Ident && t.sym == S_union))
            && close > open) {
            usize k = close + 1;
            usize names = 0;
            for (; toks_[k].kind == Tok::Ident || toks_[k].kind == Tok::ColonColon; ++k)
                if (toks_[k].kind == Tok::Ident && toks_[k].sym != S_final) ++names;
            if (toks_[k].kind == Tok::Colon)
                for (int b = 0; toks_[k].kind != Tok::Eof && toks_[k].kind != Tok::Semi; ++k) {
                    Tok kk = toks_[k].kind;
                    if (kk == Tok::LParen || kk == Tok::Lt) ++b;
                    else if (kk == Tok::RParen || kk == Tok::Gt) --b;
                    else if (kk == Tok::LBrace && b <= 0) break;
                }
            if (toks_[k].kind == Tok::LBrace && names < 2) {
                class_bodies.push_back(k);
                k = closer(k);
                if (toks_[k].kind == Tok::Eof) return false;
                class_bodies.push_back(k);
                close = k;
                continue;
            }
        }
        if (t.kind == Tok::LBrace) ++d;
        else if (t.kind == Tok::RBrace && --d == 0
                 && !(fn_try && toks_[close + 1].kind == Tok::Ident && (toks_[close + 1].sym == S_catch)))
            break;
        else if (t.kind == Tok::Ident && (t.sym == sym_co_await_ || t.sym == sym_co_yield_ || t.sym == sym_co_return_))
            coro = true;
    }
    if (!coro) return false;
    prog_.has_coroutines = true;
    if (fn_->cls && fn_->cls->is_struct() && fn_->cls->sd && fn_->cls->sd->is_closure) fn_->cls->sd->coro_closure = true;
    SrcLoc loc = peek().loc();
    Token proto = toks_[pos_ + fn_try];
    Vec<Token> tk;
    auto src = [&](StringView s) { lex_at(s, proto, tk); };
    auto ident = [&](u32 sym) {
        Token t = proto;
        t.kind = Tok::Ident;
        t.sym = sym;
        tk.push_back(t);
    };
    u32 sym_r = interner().intern("__ftl_coR");
    declare(sym_r, EntryKind::Type, fn_->ty->base, 0, loc);
    bool member = this_var_ && fn_->cls && !fn_->cls->sd->is_closure && !fn_->is_static;
    String traits = "typename std::coroutine_traits<__ftl_coR";
    bool closure = fn_->cls && fn_->cls->sd->is_closure && !fn_->is_static && !fn_->static_lambda && !fn_->xobj;
    String self;
    if (member || closure) {
        declare(interner().intern("__ftl_coC"), EntryKind::Type, fn_->cls, 0, loc);
        self = (member ? fn_->const_method : !fn_->mutable_lambda) ? "const __ftl_coC" : "__ftl_coC";
        traits += ", " + self + (fn_->ref_qual == 2 ? "&&" : "&");
    }
    if (closure)
        for (Var* p : fn_->params)
            if (p->name == S_this || p->name == sym_closure_)
                declare(interner().intern("__ftl_coS"), EntryKind::Var, p, 0, loc);
    usize n_arg = 0;
    for (usize i = 0; i < fn_->params.size(); ++i)
        if (Var* p = fn_->params[i]; !p->name && p != fn_->va) {
            p->name = interner().intern("__ftl_coP" + std::to_string(i));
            declare(p->name, EntryKind::Var, p, 0, loc);
        }
    for (Var* p : fn_->params) {
        if (p->name == sym_ret_ || p->name == S_this || p->name == sym_closure_ || p == fn_->va) continue;
        String a = "__ftl_coA" + std::to_string(n_arg++);
        declare(interner().intern(a), EntryKind::Type, p->ty->kind == TypeKind::Ref && p->ty->copy_in ? p->ty->base : p->ty,
                0, loc);
        traits += ", " + a;
    }
    traits += ">::promise_type";
    src("{ return __ftl_co_run<__ftl_coR, ");
    src(traits);
    src(">([&]() { return [");
    usize lambda_at = tk.size() - 1;
    bool first = true;
    Vec<u32> promise_args;
    for (Var* p : fn_->params) {
        if (!p->name || p->name == sym_ret_ || p->name == S_this || p->name == sym_closure_ || p == fn_->va)
            continue;
        if (!first) src(",");
        first = false;
        promise_args.push_back(p->name);
        if (p->ty->kind == TypeKind::Ref && !p->ty->copy_in) {
            src("&");
            ident(p->name);
        } else {
            ident(p->name);
            src("= std::move(");
            ident(p->name);
            src(")");
        }
    }
    const GenericLambda* sc = exchange(coro_self_copy_, nullptr);
    if (sc) src(first ? "" : ","), src("__self_copy = std::move(__self_copy)"), first = false;
    if (this_var_) src(first ? "this" : ", this");
    src("](");
    src(traits);
    src("& __ftl_pr, __ftl_co_hdr* __ftl_h) mutable -> void {");
    src("if (__ftl_h->spare) { __ftl_co_make_promise(__ftl_pr");
    if (member) src(", *this");
    if (closure) src(", *(" + self + "*)__ftl_h->req_aw");
    for (u32 a : promise_args) {
        src(",");
        ident(a);
    }
    src("); return; }");
    if (sc) {
        if (coro_self_name_) src("auto&"), ident(coro_self_name_), src("= __self_copy;");
        for (const GenericLambda::Cap& c : sc->caps)
            if (c.name != S_this) {
                src("auto&");
                ident(c.name);
                src(c.by_ref ? "= *__self_copy." : "= __self_copy.");
                ident(c.name);
                src(";");
            }
    }
    if (has_exc_) src("try { try {");
    struct Pending {
        int depth;
        bool yield;
        int angles = 0;
        int quest = 0;
    };
    Vec<Pending> pend;
    int d = 0;
    auto close_at = [&](Tok k) {
        while (!pend.empty() && pend.back().depth == d) {
            if (pend.back().yield) {
                if (k != Tok::Semi && k != Tok::Comma && k != Tok::RParen && k != Tok::RBrack && k != Tok::RBrace
                    && k != Tok::Colon)
                    break;
                src("))");
            } else {
                if (k != Tok::Semi) break;
                src("); return; }");
            }
            pend.pop_back();
        }
    };
    usize next_class = 0;
    Vec<int> handlers;
    usize handler_brace = 0;
    copied_attrs_ = {&tk, {}};
    auto rec = std::ranges::lower_bound(lx_.attrs, open, {}, &LexResult::AttrRec::at);
    auto carry = [&](usize k) {
        for (; rec != lx_.attrs.end() && rec->at <= k; ++rec)
            copied_attrs_.second.push_back(*rec), copied_attrs_.second.back().at = u32(tk.size());
    };
    for (usize k = open; k <= close; ++k) {
        carry(k);
        if (next_class < class_bodies.size() && k == class_bodies[next_class]) {
            for (; k < class_bodies[next_class + 1]; ++k) carry(k), tk.push_back(toks_[k]);
            tk.push_back(toks_[k]);
            next_class += 2;
            continue;
        }
        Token t = toks_[k];
        if (t.kind == Tok::RParen || t.kind == Tok::RBrack || t.kind == Tok::RBrace) {
            close_at(t.kind);
            if (!handlers.empty() && handlers.back() == d && t.kind == Tok::RBrace) handlers.pop_back();
            --d;
        } else if (!pend.empty() && pend.back().depth == d && (t.kind == Tok::Lt || pend.back().angles > 0)
                   && angle_nesting(t.kind)) {
            const Entry* e = t.kind == Tok::Lt && toks_[k - 1].kind == Tok::Ident ? lookup(toks_[k - 1].sym) : nullptr;
            bool qual = t.kind == Tok::Lt && toks_[k - 1].kind == Tok::Ident && toks_[k - 2].kind == Tok::ColonColon;
            if (t.kind != Tok::Lt
                || (qual ? !lt_compares(k, nullptr) : e && (e->kind == EntryKind::Template || e->kind == EntryKind::Type)))
                pend.back().angles = max(0, pend.back().angles + angle_nesting(t.kind));
        } else if (t.kind == Tok::Comma && !pend.empty() && pend.back().depth == d && pend.back().angles > 0) {
        } else if (t.kind == Tok::Question && !pend.empty() && pend.back().depth == d) {
            ++pend.back().quest;
        } else if (t.kind == Tok::Colon && !pend.empty() && pend.back().depth == d) {
            if (pend.back().quest) --pend.back().quest;
            else close_at(t.kind);
        } else if (t.kind == Tok::Semi || t.kind == Tok::Comma) {
            bool ret = !pend.empty() && pend.back().depth == d && !pend.back().yield && t.kind == Tok::Semi;
            close_at(t.kind);
            if (ret) continue;
        }
        if (t.kind == Tok::Ident && t.sym == sym_co_return_) {
            if (toks_[k + 1].kind == Tok::Semi) {
                src("{ __ftl_pr.return_void(); return; }");
                ++k;
            } else {
                src(toks_[k + 1].kind == Tok::LBrace ? "{ __ftl_pr.return_value(" : "{ __ftl_co_ret_kw(");
                pend.push_back({d, false});
            }
            continue;
        }
        if (t.kind == Tok::Ident && (t.sym == sym_co_yield_ || t.sym == sym_co_await_) && !handlers.empty())
            fatal(t.loc(), "{} expressions are not permitted in handlers",
                  t.sym == sym_co_yield_ ? "co_yield" : "co_await");
        if (t.kind == Tok::Ident && t.sym == S_catch && toks_[k + 1].kind == Tok::LParen) {
            usize j = min(closer(k + 1), close + 1);
            if (j < close && toks_[j + 1].kind == Tok::LBrace) handler_brace = j + 1;
        }
        if (t.kind == Tok::Ident && t.sym == sym_co_yield_) {
            tk.push_back(t), tk.back().sym = sym_co_yield_kw_;
            src("(__ftl_pr.yield_value(");
            pend.push_back({d, true});
            continue;
        }
        if (t.kind == Tok::Ident && t.sym == sym_co_await_) t.sym = sym_co_await_kw_;
        if (has_exc_ && t.kind == Tok::Ident && t.sym == S_catch && k + 4 <= close && toks_[k + 1].kind == Tok::LParen
            && toks_[k + 2].kind == Tok::Ellipsis && toks_[k + 3].kind == Tok::RParen && toks_[k + 4].kind == Tok::LBrace) {
            for (usize j = k; j < k + 5; ++j) tk.push_back(toks_[j]);
            ++d;
            handlers.push_back(d);
            k += 4;
            src("__ftl_co_keep_unwinding();");
            continue;
        }
        tk.push_back(t);
        if (k == close) src("__ftl_co_retvoid(__ftl_pr);");
        if (t.kind == Tok::LParen || t.kind == Tok::LBrack || t.kind == Tok::LBrace) ++d;
        if (k == handler_brace && k) handlers.push_back(d);
    }
    if (has_exc_)
        src("} catch (...) { if (__ftl_h->spare == 2) throw; __ftl_pr.unhandled_exception(); } } catch (...) { if "
            "(__ftl_h->spare != 2) { __ftl_co_escaped = 1; __ftl_co_exc = current_exception(); } }");
    src("}; }");
    if (member) src(", *this");
    if (closure) src(", *__ftl_coS");
    for (u32 a : promise_args) {
        src(",");
        ident(a);
    }
    src("); }");
    usize start = append_tokens(tk, tk.back());
    *resume = close + 1;
    pos_ = start;
    coro_lambda_pos_ = start + lambda_at;
    return true;
}

Expr* Parser::co_await_expr(SrcLoc loc, bool yield) {
    next();
    Expr* a = unary();
    Expr* init = nullptr;
    auto bind = [&](Expr* e) {
        u32 hid = interner().intern("__ftl_coa" + std::to_string(hidden_counter_++));
        Var* r = nullptr;
        Expr* set = nullptr;
        if (e->ty->is_class() || e->is_lvalue() || folded_object(e) || e->ty->kind == TypeKind::Array) {
            Expr* m = materialize(e);
            r = new_temp(Types::ref(obj_const(e) ? Types::qual(m->ty, Type::cv_const) : m->ty), loc);
            set = bin(ExprKind::Assign, r->ty, var_node(r, r->ty, loc), addr_of(m));
        } else {
            r = new_temp(e->ty, loc);
            set = assign(var_ref(r, loc), e);
        }
        declare(hid, EntryKind::Var, r, 0, loc);
        init = comma(init, set);
        return String(interner().name(hid));
    };
    bool rv = is_rvalue(a);
    String id = bind(a);
    Vec<Token> tk;
    Token proto = toks_[pos_ > 0 ? pos_ - 1 : 0];
    static const u32 sym_pr = interner().intern("__ftl_pr"), sym_xf = interner().intern("await_transform");
    bool xf = false;
    if (const Entry* pe = lookup(sym_pr); !yield && pe && pe->kind == EntryKind::Var)
        if (Type* pt = unref(static_cast<Var*>(pe->p)->ty); pt->is_class()) {
            complete_lazy(pt);
            Vec<Func*> ms;
            collect_methods(pt, sym_xf, ms);
            xf = !ms.empty() || has_member_template_named(pt, sym_xf);
        }
    if (xf || has_op_co_await_) {
        String aw = rv ? "static_cast<std::remove_reference_t<decltype(" + id + ")>&&>(" + id + ")" : id;
        if (xf) aw = "__ftl_pr.await_transform(" + aw + ")";
        if (has_op_co_await_) aw = "__ftl_co_op(" + aw + ")";
        lex_at(aw, proto, tk);
        id = bind(parse_synthetic(tk, false));
        tk.clear();
    }
    lex_at("(__ftl_co_suspend_on(__ftl_h, __ftl_pr, " + id + "), " + id + ".await_resume())", proto, tk);
    Expr* c = parse_synthetic(tk, false);
    Expr* last = comma_last(c);
    if (last->kind == ExprKind::Var && last->var->prvalue && (last->ty->is_class() || last->ty->is_owning()))
        while (c->kind == ExprKind::Comma) init = comma(init, c->a), c = c->b;
    return comma(init, c);
}

Expr* Parser::co_return_expr(SrcLoc) {
    next();
    expect(Tok::LParen);
    usize from = pos_;
    Expr* a = expression();
    usize first = from, last = pos_ - 1;
    while (first < last && toks_[first].kind == Tok::LParen && toks_[last].kind == Tok::RParen) ++first, --last;
    if (first == last && toks_[first].kind == Tok::Ident && a->ty->kind != TypeKind::Array
        && !(a->ty->cv & Type::cv_volatile)) {
        MoveSource ms = move_source(a);
        const LambdaCtx* body = lambdas_.back();
        const Entry* e = lookup(toks_[first].sym);
        bool param = body->coro_body && e && e->kind == EntryKind::Var
            && (std::ranges::contains(body->init_exprs, static_cast<Var*>(e->p), &Pair<Var*, Expr*>::first)
                || (static_cast<Var*>(e->p)->ty->rref && contains(body->explicit_caps, Pair{static_cast<Var*>(e->p), true})));
        if (param || ms.kind == MoveSource::Local || ms.kind == MoveSource::RRef) a = as_xvalue(a);
    }
    expect(Tok::RParen);
    bool v = a->ty->kind == TypeKind::Void;
    Vec<Token> tk;
    lex_at(v ? "__ftl_pr.return_void()" : "__ftl_pr.return_value(__ftl_co_ret_val)", toks_[pos_ - 1], tk);
    if (!v) co_ret_val_ = a;
    Expr* c = parse_synthetic(tk, false);
    co_ret_val_ = nullptr;
    return v ? comma(a, c) : c;
}

}
}
