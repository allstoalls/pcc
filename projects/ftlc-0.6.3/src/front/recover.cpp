// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

usize Parser::skip_erroneous(usize from, bool top) const {
    bool need_semi = toks_[from].kind == Tok::KwDo;
    if (top) {
        usize k = from;
        if (toks_[k].kind == Tok::KwTemplate) {
            int d = 0;
            for (++k; k < toks_.size() && toks_[k].kind != Tok::Eof; ++k)
                if (int a = angle_nesting(toks_[k].kind); (d += a) <= 0 && a < 0) {
                    ++k;
                    break;
                }
        }
        Tok k0 = toks_[k].kind;
        bool is_union = k0 == Tok::Ident && toks_[k].sym == S_union;
        need_semi |= k0 == Tok::KwStruct || k0 == Tok::KwClass || k0 == Tok::KwEnum || k0 == Tok::KwTypedef
            || k0 == Tok::KwUsing || is_union;
    }
    Vec<Tok> open;
    int braces = 0;
    usize first_brace = 0;
    bool assign = false, saw_for = false;
    usize i = from;
    for (; i < toks_.size() && toks_[i].kind != Tok::Eof; ++i) {
        Tok k = toks_[i].kind;
        usize d = open.size();
        if (k == Tok::KwFor && braces == 0) saw_for = true;
        if (opens(k)) {
            if (k == Tok::LBrace && open.empty()) first_brace = i;
            open.push_back(k);
            braces += k == Tok::LBrace;
        } else if (k == Tok::RParen || k == Tok::RBrack) {
            if (d > 0 && open.back() == (k == Tok::RParen ? Tok::LParen : Tok::LBrack)) open.pop_back();
        } else if (k == Tok::RBrace) {
            if (braces == 0) return i;
            while (open.back() != Tok::LBrace) open.pop_back();
            open.pop_back();
            --braces;
            const Token& before = toks_[first_brace > 0 ? first_brace - 1 : 0];
            bool init = first_brace > from && toks_[i + 1].kind != Tok::Semi
                && ((before.kind == Tok::Ident && before.sym != S_try) || before.kind == Tok::Gt);
            if (open.empty() && !need_semi && !assign && !init) {
                const Token& n = toks_[i + 1];
                if (n.kind == Tok::KwElse || (n.kind == Tok::Ident && n.sym == S_catch)) continue;
                if (n.kind == Tok::KwWhile && toks_[from].kind == Tok::KwDo) continue;
                return n.kind == Tok::Semi ? i + 2 : i + 1;
            }
        } else if (k == Tok::Semi && (d == 0 || (braces == 0 && !saw_for))) {
            const Token& n = toks_[i + 1];
            if (n.kind == Tok::KwElse) continue;
            if (need_semi && toks_[from].kind == Tok::KwDo && n.kind == Tok::KwWhile) continue;
            return i + 1;
        } else if (k == Tok::Assign && d == 0) {
            assign = true;
        }
    }
    return i;
}

const Func* Parser::poison_inst() const { return fn_ && is_instance(fn_) && !fn_->runtime ? fn_ : nullptr; }

void Parser::poison_decls(usize from, usize to) {
    for (usize i = from; i < to && i < toks_.size(); ++i) {
        Tok k = toks_[i].kind;
        if (k == Tok::ColonColon) continue;
        if (k == Tok::Ident && !(i + 1 < to && toks_[i + 1].kind == Tok::ColonColon)) {
            StringView n = interner().name(toks_[i].sym);
            bool kw = n == "static_assert" || n == "_Static_assert" || n == "friend" || n == "__extension__"
                || n == "operator" || n.starts_with("__attribute") || n == "alignas" || n == "_Alignas";
            if (!kw && !lookup(toks_[i].sym)) poison_.push_back({toks_[i].sym, diag_errors(), poison_inst()});
            break;
        }
        if (k == Tok::Ident || k < Tok::LazyBody) break;
    }
    int angle = 0;
    for (usize i = from + 1; i < to && i + 1 < toks_.size(); ++i) {
        Tok k = toks_[i].kind;
        if (k == Tok::Lt && toks_[i - 1].kind == Tok::Ident) ++angle;
        if (k == Tok::Gt && angle > 0) --angle;
        if (k == Tok::Shr) angle = angle > 2 ? angle - 2 : 0;
        if (k == Tok::Semi || k == Tok::LBrace) angle = 0;
        if (k != Tok::Ident || angle > 0) continue;
        Tok p = toks_[i - 1].kind, n = toks_[i + 1].kind;
        bool prev_ok = p == Tok::Ident || p > Tok::LazyBody || p == Tok::Star || p == Tok::Amp || p == Tok::AmpAmp
            || p == Tok::Gt || p == Tok::Shr || p == Tok::ColonColon;
        bool next_ok = n == Tok::Assign || n == Tok::Semi || n == Tok::Comma || n == Tok::LParen || n == Tok::LBrack
            || n == Tok::LBrace || n == Tok::Colon || n == Tok::RParen;
        if (!prev_ok || !next_ok) continue;
        if (const Entry* e = lookup(toks_[i].sym); e && e->kind == EntryKind::Var) {
            const Var* v = static_cast<const Var*>(e->p);
            SrcLoc at = toks_[from].loc();
            if (v->loc.line && (v->loc.line < at.line || (v->loc.line == at.line && v->loc.col < at.col))) continue;
        }
        poison_.push_back({toks_[i].sym, diag_errors(), poison_inst()});
    }
}

int Parser::is_cascade(const char* msg) {
    if (poison_.empty()) return 0;
    const Func* inst = poison_inst();
    auto poisoned = [&](u32 sym) {
        for (usize k = poison_.size(); k-- > 0;)
            if (poison_[k].sym == sym && (!poison_[k].inst || poison_[k].inst == inst)) return poison_[k].error;
        return 0;
    };
    for (const char* q = std::strchr(msg, '\''); q;) {
        const char* e = std::strchr(q + 1, '\'');
        if (!e) break;
        StringView name(q + 1, usize(e - q - 1));
        if (!name.empty())
            if (i64 id = interner().find(name); id >= 0)
                if (int n = poisoned(u32(id))) return n;
        q = std::strchr(e + 1, '\'');
    }
    usize from = recover_starts_.empty() ? pos_ : recover_starts_.back();
    for (usize i = from; i <= pos_ && i < toks_.size(); ++i)
        if (toks_[i].kind == Tok::Ident)
            if (int n = poisoned(toks_[i].sym)) return n;
    return 0;
}

void Parser::guarded_statement(Vec<Stmt*>& out, bool contract) {
    SavedState st = save();
    volatile usize n_scopes = scopes_.size(), n_temps = temps_.size(), n_lambdas = lambdas_.size(),
                   n_queue = lazy_queue_.size();
    volatile usize n_live = live_.size(), n_break = break_depth_.size(), n_cont = cont_depth_.size(),
                   n_sw = switches_.size();
    volatile usize n_usings = block_usings_.size(), n_defining = defining_.size(), n_inst = instantiating_.size();
    volatile usize n_hidden = hidden_entries_.size();
    u32 n_undo = undo_log.n;
    usize s_mark = stmt_temp_mark_;
    jmp_buf here;
    jmp_buf* outer = recover_jmp;
    recover_starts_.push_back(pos_);
    if (setjmp(here) == 0) {
        recover_jmp = &here;
        Stmt* s = contract ? contract_check(toks_[pos_].sym == S_post ? ContractKind::Post : ContractKind::Pre, pos_) : statement();
        recover_jmp = outer;
        recover_starts_.pop_back();
        out.push_back(s);
        return;
    }
    recover_jmp = outer;
    recover_starts_.pop_back();
    bool nested = fn_ != st.fn_ || cur_class_ != st.cur_class_ || floor_ != st.floor_;
    undo_log.replay(n_undo);
    unhide_entries(n_hidden);
    while (scopes_.size() > n_scopes) pop_scope();
    if (temps_.size() > n_temps) temps_.resize(n_temps);
    if (lambdas_.size() > n_lambdas) lambdas_.resize(n_lambdas);
    for (usize i = n_queue; i < lazy_queue_.size(); ++i) lazy_queue_[i]->queued = false;
    if (lazy_queue_.size() > n_queue) lazy_queue_.resize(n_queue);
    if (live_.size() > n_live) live_.resize(n_live);
    if (break_depth_.size() > n_break) break_depth_.resize(n_break);
    if (cont_depth_.size() > n_cont) cont_depth_.resize(n_cont);
    if (switches_.size() > n_sw) switches_.resize(n_sw), switch_types_.resize(n_sw);
    if (defining_.size() > n_defining) defining_.resize(n_defining);
    if (instantiating_.size() > n_inst) instantiating_.resize(n_inst);
    if (block_usings_.size() > n_usings) block_usings_.resize(n_usings);
    stmt_temp_mark_ = s_mark;
    restore(st);
    if (nested) diag_finish();
    if (contract) return;
    usize end = skip_erroneous(st.pos_, false);
    if (end == st.pos_ && toks_[end].kind != Tok::Eof) ++end;
    poison_decls(st.pos_, end);
    pos_ = end;
}

void Parser::guarded_top_level() {
    SavedState st = save();
    volatile usize n_scopes = scopes_.size(), n_temps = temps_.size(), n_lambdas = lambdas_.size(),
                   n_queue = lazy_queue_.size();
    volatile usize n_live = live_.size(), n_defining = defining_.size(), n_inst = instantiating_.size();
    volatile usize n_hidden = hidden_entries_.size(), n_bodies = outer_bodies_.size();
    u32 n_undo = undo_log.n;
    int sv_decl_ns = decl_ns_, sv_class_depth = class_body_depth_;
    Type *sv_outer = nested_outer_, *sv_friend = friend_class_;
    bool sv_spec = spec_pending_, sv_pattern = in_pattern_, sv_force = force_global_, sv_pack = pack_types_;
    jmp_buf here;
    jmp_buf* outer = recover_jmp;
    recover_starts_.push_back(pos_);
    volatile usize n_poison = poison_.size();
    if (setjmp(here) == 0) {
        recover_jmp = &here;
        top_level();
        recover_jmp = outer;
        recover_starts_.pop_back();
        if (poison_.size() > n_poison) poison_.resize(n_poison);
        return;
    }
    recover_jmp = outer;
    recover_starts_.pop_back();
    if (poison_.size() > n_poison) poison_.resize(n_poison);
    bool nested = fn_ != st.fn_;
    undo_log.replay(n_undo);
    unhide_entries(n_hidden);
    while (scopes_.size() > n_scopes) pop_scope();
    if (temps_.size() > n_temps) temps_.resize(n_temps);
    if (lambdas_.size() > n_lambdas) lambdas_.resize(n_lambdas);
    for (usize i = n_queue; i < lazy_queue_.size(); ++i) lazy_queue_[i]->queued = false;
    if (lazy_queue_.size() > n_queue) lazy_queue_.resize(n_queue);
    if (live_.size() > n_live) live_.resize(n_live);
    if (defining_.size() > n_defining) defining_.resize(n_defining);
    if (instantiating_.size() > n_inst) instantiating_.resize(n_inst);
    if (outer_bodies_.size() > n_bodies) leave_bodies(n_bodies);
    restore(st);
    decl_ns_ = sv_decl_ns;
    class_body_depth_ = sv_class_depth;
    nested_outer_ = sv_outer;
    friend_class_ = sv_friend;
    spec_pending_ = sv_spec;
    in_pattern_ = sv_pattern;
    force_global_ = sv_force;
    pack_types_ = sv_pack;
    if (nested) diag_finish();
    usize end = skip_erroneous(st.pos_, true);
    if (end == st.pos_ && toks_[end].kind != Tok::Eof) ++end;
    poison_decls(st.pos_, end);
    pos_ = end;
}

}
