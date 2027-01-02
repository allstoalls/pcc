// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

void Parser::maybe_check_std_prefix() {
    if (pos_ < user_start_ || std_prefix_state_ == 1) return;
    if (pos_ < toks_.size() && toks_[pos_].sym < std_names_.size() && std_names_[toks_[pos_].sym] == 1) return;
    if (!in_runtime()) check_std_prefix(pos_);
}

void Parser::install_diag_context() {
    w_unreach_ = warn_on(Warn::UnreachableCode);
    w_perf_ = warn_on(Warn::Perf);
    w_sign_ = warn_on(Warn::SignCompare);
    w_tlim_ = warn_on(Warn::TypeLimits);
    w_intdiv_ = warn_on(Warn::IntDivision);
    w_reorder_ = warn_on(Warn::Reorder);
    w_uninit_ = warn_on(Warn::Uninitialized);
    w_thread_ = warn_on(Warn::JoinableThread);
    w_unused_fn_ = warn_on(Warn::UnusedFunction);
    lint_install();
    w_costly_stmt_ = warn_on(Warn::DoubleLookup) || warn_on(Warn::StringConcatLoop) || warn_on(Warn::PointlessMove);
    w_pmove_ = warn_on(Warn::PointlessMove);
    w_rconv_ = warn_on(Warn::RangeLoopCopy);
    diag_ctx.self = this;
    Types::struct_display = [](const Type* t) { return static_cast<Parser*>(diag_ctx.self)->display_struct(t); };
    Types::enum_display = [](const Type* t) { return static_cast<Parser*>(diag_ctx.self)->enum_name(t); };
    diag_ctx.user_code = [](void* p) { return !static_cast<Parser*>(p)->in_runtime(); };
    diag_ctx.cascade = [](void* p, const char* msg) { return static_cast<Parser*>(p)->is_cascade(msg); };
    diag_ctx.user_loc = [](void* p, SrcLoc* out) {
        Parser* self = static_cast<Parser*>(p);
        if (self->user_pos_ < self->user_start_ || self->user_pos_ >= self->toks_.size()) return false;
        const Token& t = self->toks_[self->user_pos_];
        *out = {t.line, t.col};
        return t.line != 0;
    };
    diag_ctx.fallback_loc = [](void* p, SrcLoc* out) {
        Parser* self = static_cast<Parser*>(p);
        if (!self->fn_ || self->fn_->runtime || self->in_runtime()) return false;
        usize k = self->user_pos_;
        if (k < self->user_start_ || k >= self->toks_.size() || k > self->pos_) return false;
        *out = self->toks_[k].loc();
        return out->line != 0;
    };
    diag_ctx.instantiation = [](void* p) -> StringView {
        Parser* self = static_cast<Parser*>(p);
        if (!self->fn_) return {};
        StringView n = interner().name(self->fn_->name);
        return n.find('<') == StringView::npos || n.starts_with("operator") || n.starts_with("__ftl_") ? StringView() : n;
    };
    diag_ctx.backtrace = [](void* p, bool in_library, const char* msg) {
        return static_cast<Parser*>(p)->diag_backtrace(in_library, msg);
    };
    diag_ctx.describe = [](void* p, const DiagEntity& e, SrcLoc at, DiagEntityInfo* out) {
        return static_cast<Parser*>(p)->describe_entity(e, at, out);
    };
}

namespace {
bool is_instance(const Func* f) {
    if (f->runtime) return true;
    StringView n = interner().name(f->name);
    return n.find('<') != StringView::npos || (f->cls && f->cls->sd->tmpl);
}
String without_unnamed_ns(String n) {
    for (usize a = 0, e; (a = Types::unnamed_ns(n, a, e)) != String::npos;)
        if (n.compare(e, 2, "::") == 0) n.erase(a, e + 2 - a);
        else a = e;
    return n;
}
String frame_name(const Func* f) {
    StringView n = interner().name(f->name);
    usize k = n.find_first_not_of('_');
    String r(n.starts_with("__") && k != StringView::npos ? n.substr(k) : n);
    for (usize i = 1; i + 1 < r.size(); ++i)
        if (r[i] == ':' && r[i - 1] != ':' && r[i + 1] != ':' && (std::isdigit(u8(r[i + 1])) || r[i + 1] == '-')) {
            usize b = i;
            while (b > 0 && r[b - 1] != '<' && r[b - 1] != ',') --b;
            r.erase(b, i + 1 - b);
            i = b;
        }
    for (usize p; (p = r.find("__ftl_contig_iter<")) != String::npos;) {
        usize a = p + 18, e = a;
        for (int d = 1; e < r.size() && (d += r[e] == '<' ? 1 : r[e] == '>' ? -1 : 0) > 0; ++e) {}
        if (e == r.size()) break;
        StringView el = StringView(r).substr(a, e - a);
        bool cst = el.starts_with("K:") || el.starts_with("KV:");
        if (usize k = el.find(':'); k < 3) el = el.substr(k + 1);
        String it = contig_iter_name(el, cst);
        r = r.substr(0, p) + it.substr(5) + r.substr(e + 1);
    }
    for (usize p = 0; (p = r.find("pack(", p)) != String::npos;) {
        usize e = p + 5;
        for (int d = 1; e < r.size() && (d += r[e] == '(' ? 1 : r[e] == ')' ? -1 : 0) > 0;) ++e;
        if (p == 0 || (r[p - 1] != '<' && r[p - 1] != ',') || e == r.size()) { p += 5; continue; }
        r = r.substr(0, p) + r.substr(p + 5, e - p - 5 - (r[e - 1] == ',')) + r.substr(e + 1);
    }
    if (r.size() <= 48) return r;
    String s;
    int d = 0;
    bool cut = false;
    for (char c : r) {
        if (c == '<' && d++ == 0) cut = false;
        if (c == '>' && --d == 0 && cut) s += ", ...";
        if (c == ',' && d == 1) cut = true;
        if (!cut || d == 0) s += c;
    }
    return s;
}
}

static bool call_span(const Vec<Token>& t, usize lo, usize k, SrcLoc* at, u32* len, bool last_name = false) {
    if (k <= lo || k >= t.size()) return false;
    if (t[k].kind != Tok::RBrack && t[k - 1].kind == Tok::RBrack) {
        int d = 0;
        for (usize i = k - 1; i > lo + 1; --i) {
            if (t[i].kind == Tok::RBrack) ++d;
            if (t[i].kind == Tok::LBrack && --d == 0) {
                if (t[i - 1].kind != Tok::Ident || t[i - 1].line != t[k - 1].line) return false;
                *at = t[i - 1].loc();
                *len = t[k - 1].col + 1 - t[i - 1].col;
                return true;
            }
        }
        return false;
    }
    auto opener = [&](Tok open, Tok close) -> usize {
        int d = 0;
        for (usize i = k; i > lo; --i) {
            if (t[i].kind == close) ++d;
            if (t[i].kind == open && --d == 0) return i;
        }
        return 0;
    };
    if (t[k].kind != Tok::RParen && t[k - 1].kind == Tok::RParen) --k;
    if (t[k].kind == Tok::RParen)
        if (usize o = opener(Tok::LParen, Tok::RParen)) k = o;
    if (t[k].kind == Tok::LParen && k > lo) --k;
    if (t[k].kind == Tok::Gt)
        if (usize o = opener(Tok::Lt, Tok::Gt)) k = o - 1;
    if (t[k].kind != Tok::Ident) return false;
    usize b = k;
    while (!last_name && b >= lo + 2 && t[b - 1].kind == Tok::ColonColon && t[b - 2].kind == Tok::Ident && t[b - 2].line == t[k].line)
        b -= 2;
    *at = t[b].loc();
    *len = t[k].col + u32(interner().name(t[k].sym).size()) - t[b].col;
    return t[b].line != 0;
}

static String statement_text(const Vec<Token>& t, usize k) {
    if (k >= t.size()) return "";
    usize b = k, e = k;
    for (int d = 0; b > 0; --b) {
        Tok x = t[b - 1].kind;
        if (x == Tok::RParen || x == Tok::RBrack) ++d;
        if ((x == Tok::LParen || x == Tok::LBrack) && --d < 0) break;
        if (d <= 0 && (x == Tok::Semi || x == Tok::LBrace || x == Tok::RBrace)) break;
    }
    for (int d = 0; e < t.size() && t[e].kind != Tok::Eof; ++e) {
        Tok x = t[e].kind;
        if (x == Tok::LParen || x == Tok::LBrack) ++d;
        if ((x == Tok::RParen || x == Tok::RBrack) && --d < 0) break;
        if (d <= 0 && (x == Tok::Semi || x == Tok::LBrace || x == Tok::RBrace)) break;
    }
    if (e <= b || e - b > 40) return "";
    String r;
    u32 prev_len = 0;
    for (usize i = b; i < e; ++i) {
        Tok x = t[i].kind;
        String w;
        if (x == Tok::Ident)
            w = interner().name(t[i].sym);
        else if (x == Tok::IntLit)
            w = std::to_string(t[i].ival);
        else if ((x >= Tok::LParen && x <= Tok::Hash) || (x > Tok::PPNumber && x < Tok::EmbedLit))
            w = token_name(x);
        else
            return "";
        if (i > b && (t[i].line != t[i - 1].line || t[i].col > t[i - 1].col + prev_len)) r += ' ';
        r += w;
        prev_len = u32(w.size());
    }
    while (!r.empty() && r.back() == ' ') r.pop_back();
    return r.size() > 90 ? "" : r;
}

bool Parser::diag_backtrace(bool in_library, const char*) {
    bool shown = false;
    Func* f = fn_;
    usize depth = min<usize>(class_inst_at_.size(), class_inst_depth_);
    for (usize k = depth; k-- > 0;) {
        auto [t, at, by] = class_inst_at_[k];
        if (depth > 4 && k + 3 == depth) {
            diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "... %zu more instantiations ...", depth - 3);
            k = 1;
        } else if (at >= user_start_ && at < toks_.size() && !runtime_at(at) && !in_library) {
            diag_note_line(DiagNote::Instantiation, toks_[at].loc(), "in instantiation of '" + Types::display(t) + "'",
                           "required from here");
            shown = true;
        }
        if (!f) f = by;
    }
    if (!f || !f->use_pos || !is_instance(f) || f->use_pos >= toks_.size()) return shown;
    Vec<Func*> chain;
    for (Func* g = f; g && chain.size() < 4096; g = g->used_from) {
        if (g->cls && g->cls->sd->is_closure && !g->runtime && g != f) continue;
        if (!g->use_pos || !is_instance(g) || g->use_pos >= toks_.size()) break;
        chain.push_back(g);
    }
    usize i = 0;
    auto lib_run = [&](usize from) {
        usize e = from;
        while (e < chain.size() && chain[e]->runtime) ++e;
        return e - from;
    };
    auto public_name = [&](usize k) {
        String s = frame_name(chain[k]);
        if (s.starts_with("ftl_vec_members<")) s.replace(0, 15, "vector");
        return s.contains("__") || s.contains("ftl_") ? String() : s;
    };
    auto lib_notes = [&](usize from, usize n, const char* lead) {
        String deep = n > 1 ? ", " + std::to_string(n) + " frames deep (--lib-frames shows them)" : String();
        if (diag_lib_frames) {
            for (usize k = 0, said = 0; k < n; ++k)
                if (String s = public_name(from + k); !s.empty())
                    diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "{} '{}' (standard library)", said++ ? "called from" : lead, s);
        } else if (n) {
            String s;
            for (usize k = 0; k < n && s.empty(); ++k) s = public_name(from + k);
            if (s.empty()) diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "{} the standard library{}", lead, deep);
            else diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "{} '{}' in the standard library{}", lead, s, deep);
        }
    };
    if (in_library) {
        usize n = lib_run(0);
        if (!n) return false;
        SrcLoc at;
        u32 len;
        if (call_span(toks_, user_start_, chain[0]->use_pos, &at, &len)) diag_span(at, len);
        diag_label("instantiated from here");
        diag_entity(DiagEntity::Entry, chain[n - 1], at);
        lib_notes(0, n, "the error is in");
        String stmt = statement_text(toks_, pos_ > 0 ? pos_ - 1 : pos_);
        if (!stmt.empty()) diag_note_at(SrcLoc{}, "failing library code: '{}'", stmt);
        i = n;
    }
    usize user_frames = 0, total = 0;
    for (usize k = i; k < chain.size(); ++k) total += !chain[k]->runtime;
    for (; i < chain.size(); ++i) {
        Func* g = chain[i];
        if (g->runtime) continue;
        ++user_frames;
        if (total > 4 && user_frames > 2 && user_frames < total) {
            if (user_frames == 3) diag_note_kind(DiagNote::Instantiation, SrcLoc{}, "... %zu more instantiations ...", total - 3);
            continue;
        }
        usize n = lib_run(i + 1);
        SrcLoc at = toks_[g->use_pos].loc(), name_at;
        u32 len;
        if (call_span(toks_, user_start_, g->use_pos, &name_at, &len, true)) at = name_at;
        String via = n && !diag_lib_frames ? " (through " + std::to_string(n) + " frame" + (n > 1 ? "s" : "") + " in the standard library)" : "";
        String with, shown = frame_desc(g, &with);
        diag_note_line(DiagNote::Instantiation, at, "in instantiation of '" + shown + "'" + with + via,
                       "required from here");
        if (diag_lib_frames) lib_notes(i + 1, n, "through");
        i += n;
    }
    return true;
}

static SrcLoc decl_loc(Func* f);

static String bare_name(StringView s) {
    for (StringView pre : {StringView("const "), StringView("volatile ")})
        while (s.starts_with(pre)) s.remove_prefix(pre.size());
    String r;
    int d = 0;
    for (char c : s) {
        if (c == '<') ++d;
        else if (c == '>') --d;
        else if (!d) r += c;
    }
    while (!r.empty() && (r.back() == '&' || r.back() == '*' || r.back() == ' ')) r.pop_back();
    if (r.ends_with(" const")) r.resize(r.size() - 6);
    return r;
}

void Parser::member_entities(Type* obj, StringView name, SrcLoc dot) {
    if (diag_quiet()) return;
    diag_kind(DiagKind::NoSuchMember, {{DiagEntity::Type, Types::unqual(obj)}});
    StringView ln;
    if (!dot.line || !dot.col || !diag_source_line(dot.line, &ln)) return diag_entity_name(name);
    for (usize c = dot.col - 1; c < ln.size() && c < dot.col + 3; ++c)
        if (ln.substr(c, name.size()) == name) return diag_entity_name(name, {dot.line, u32(c + 1)});
    diag_entity_name(name);
}
void Parser::copied_var_entity(const Expr* src) {
    const Expr* v = src->kind == ExprKind::Deref && src->a->kind == ExprKind::Var && src->a->var
            && src->a->var->ty->kind == TypeKind::Ref
        ? src->a
        : src;
    if (v->kind == ExprKind::Var && v->var && !v->var->is_temp && !(v->var->cv & Var::obj_const) && v->loc.line)
        diag_entity(DiagEntity::Var, v->var, v->loc);
}

bool Parser::describe_entity(const DiagEntity& e, SrcLoc at, DiagEntityInfo* out) {
    switch (e.kind) {
    case DiagEntity::Type:
    case DiagEntity::Source: {
        Type* t = static_cast<Type*>(const_cast<void*>(e.handle));
        out->shown = Types::display(t);
        out->name = bare_name(out->shown);
        out->library = out->name.starts_with("std::") || out->name.starts_with("__");
        return true;
    }
    case DiagEntity::Func:
    case DiagEntity::Candidate:
    case DiagEntity::Entry: {
        Func* f = static_cast<Func*>(const_cast<void*>(e.handle));
        out->shown = frame_name(f);
        if (f->cls && f->method) out->name = bare_name(Types::display(f->cls)) + "::" + String(interner().name(f->method));
        else {
            String n = bare_name(interner().name(f->name)), pre = ns_prefix(f->ns);
            out->name = n.starts_with(pre) ? n : pre + n;
        }
        out->library = f->runtime;
        out->decl = decl_loc(f);
        StringView ln;
        if (e.kind == DiagEntity::Entry && out->name.find("__") != String::npos && at.col
            && diag_source_line(at.line, &ln) && at.col <= ln.size()) {
            usize b = at.col - 1, k = b;
            while (k < ln.size() && (std::isalnum(u8(ln[k])) || ln[k] == '_' || ln[k] == ':')) ++k;
            String n(ln.substr(b, k - b));
            out->name = n.starts_with("std::") || !f->runtime ? n : "std::" + n;
        }
        if (f->runtime && !out->name.starts_with("std::") && !out->name.starts_with("__")) out->name = "std::" + out->name;
        return true;
    }
    case DiagEntity::Var: {
        const Var* v = static_cast<const Var*>(e.handle);
        out->shown = out->name = String(interner().name(v->name));
        out->decl = v->loc;
        return true;
    }
    case DiagEntity::Name:
        out->shown = out->name = static_cast<const char*>(e.handle);
        return true;
    }
    return false;
}

void Parser::comparison_help(ExprKind op, Type* lt, Type* rt) {
    if (!lt->is_class() || !rt->is_class() || lt->sd != rt->sd || lt->sd->tmpl) return;
    StringView n = interner().name(lt->sd->name);
    if (n.empty() || n.starts_with("__")) return;
    bool eq = op == ExprKind::Eq || op == ExprKind::Ne;
    const char* lib = in_runtime() ? ", or pass a comparator" : "";
    diag_help_after_notes();
    if (eq)
        diag_help("add 'bool operator==(const {}&) const = default;' to '{}'", n, n);
    else
        diag_help(
            "add 'auto operator<=>(const {}&) const = default;' to '{}'{}", n, n, lib);
}

void Parser::note_spelled_alias(usize spec_from, const Type* ty) {
    spelled_alias_.ty = ty && ty->is_class() && cxx() ? ty : nullptr;
    spelled_alias_.from = spec_from;
    spelled_alias_.to = pos_;
}

String Parser::missing_member_type() {
    if (!is(Tok::ColonColon) || peek(1).kind != Tok::Ident || diag_quiet()) return "";
    usize s = pos_;
    for (;;) {
        if (s > 0 && (toks_[s - 1].kind == Tok::Gt || toks_[s - 1].kind == Tok::Shr)) {
            int depth = 0;
            do depth += angle_nesting(toks_[--s].kind);
            while (s > 0 && depth < 0);
            if (depth != 0) return "";
        }
        if (s == 0 || toks_[s - 1].kind != Tok::Ident) return "";
        if (--s == 0 || toks_[s - 1].kind != Tok::ColonColon) break;
        Tok before = --s == 0 ? Tok::Eof : toks_[s - 1].kind;
        if (before != Tok::Ident && before != Tok::Gt && before != Tok::Shr) break;
    }
    usize colon = pos_;
    u32 name = peek(1).sym;
    Type* t = nullptr;
    SavedState st = save();
    pos_ = s, peek_lim_ = 0;
    bool ok = false;
    softly([&] { return (t = type_name()), (ok = pos_ == colon); });
    restore(st);
    if (!ok || !t || !t->is_class() || !t->sd->complete || is_dependent(t) || names_member(t, name)) return "";
    if (name == S_operator && peek(2).kind == Tok::LParen && peek(3).kind == Tok::RParen && is_function_wrapper(t))
        return fn_call_address(t);
    return fmt_args("no type named '{}' in '{}'", {interner().name(name), Types::display(t)});
}

String Parser::fn_call_address(const Type* t) {
    return fmt_args("FTLC does not support the address of '{}::operator()': its std::function is built in "
                    "(call it, or wrap it in a lambda)", {Types::display(t)});
}

String Parser::not_a_type_name() const {
    usize end = 0;
    if (peek().kind != Tok::Ident && peek().kind != Tok::ColonColon) return "";
    qual_chain(0, &end);
    if (peek(end).kind != Tok::Ident) return "";
    if ((is_ident(S_ranges, end) || is_ident(S_views, end)) && peek(end + 1).kind == Tok::ColonColon
        && peek(end + 2).kind == Tok::Ident)
        end += 2;
    String name;
    usize from = pos_;
    while (from >= 2 && toks_[from - 1].kind == Tok::ColonColon && toks_[from - 2].kind == Tok::Ident) from -= 2;
    for (usize k = from; k <= pos_ + end; ++k)
        name += toks_[k].kind == Tok::ColonColon ? "::" : String(interner().name(toks_[k].sym));
    return fmt_args("'{}' does not name a type", {name});
}

String Parser::spelled_alias() const {
    String name;
    bool want_ident = true, done = false;
    for (usize i = spelled_alias_.from; i < spelled_alias_.to && i < toks_.size(); ++i) {
        Tok k = toks_[i].kind;
        if (k == Tok::Ident && want_ident && !done) {
            name += interner().name(toks_[i].sym);
            want_ident = false;
        } else if (k == Tok::ColonColon && !want_ident && !done) {
            name += "::";
            want_ident = true;
        } else if (k > Tok::LazyBody && (want_ident || !name.empty())) {
            done = !name.empty();
        } else {
            return "";
        }
    }
    return want_ident ? "" : name;
}

void Parser::cannot_convert(SrcLoc loc, const Type* from, const Type* to) {
    String a = Types::display(from), b = Types::display(to);
    if (!diag_quiet()) diag_type_diff(display_canonical(from).c_str(), display_canonical(to).c_str());
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, from}, {DiagEntity::Type, to}});
    fatal(loc, "cannot convert '{}' to '{}'", a, b);
}

static u32 return_type_span(const Func* f, SrcLoc* at) {
    StringView ln;
    if (!f || !f->loc.line || f->loc.col < 2 || !diag_source_line(f->loc.line, &ln) || f->loc.col - 1 > ln.size())
        return 0;
    usize b = 0, e = f->loc.col - 1;
    while (e > 0 && ln[e - 1] == ' ') --e;
    for (;;) {
        while (b < e && ln[b] == ' ') ++b;
        bool skipped = false;
        for (StringView w : {"static ", "inline ", "constexpr ", "virtual ", "extern ", "friend ", "consteval "})
            if (ln.substr(b, w.size()) == w) b += w.size(), skipped = true;
        if (ln.substr(b, 2) == "[[") {
            usize c = ln.find("]]", b);
            if (c == StringView::npos || c >= e) return 0;
            b = c + 2, skipped = true;
        }
        if (!skipped) break;
    }
    if (b >= e) return 0;
    for (usize i = b; i < e; ++i)
        if (ln[i] == '(' || ln[i] == ';' || ln[i] == '{' || ln[i] == '}' || ln[i] == '=') return 0;
    *at = f->loc;
    at->col = u32(b + 1);
    return u32(e - b);
}

void Parser::conversion_error(const Expr* e, const Type* to) {
    ConvCtx c = conv_ctx_;
    conv_ctx_ = {};
    const Type* from = e->ty;
    String a = Types::display(from), b = Types::display(to);
    if (!(from->cv & Type::cv_const) && from->kind != TypeKind::Ptr && obj_const(e)) a = "const " + a;
    SrcLoc at = toks_[c.from].loc(), last = toks_[c.last].loc();
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, from}, {DiagEntity::Type, to}});
    String text, what;
    if (!diag_quiet()) {
        if (u32 len = diag_span_len(at, last)) diag_span(at, len);
        diag_label("a '{}'", a);
        diag_type_diff(display_canonical(from).c_str(), display_canonical(to).c_str());
        text = diag_source_text(at, last);
        if (!text.empty() && text.size() <= 40) what = "'" + text + "' ";
        SrcLoc rt;
        if (c.kind == ConvCtx::Return)
            if (u32 n = return_type_span(fn_, &rt)) diag_secondary(rt, n, "the return type");
    }
    if (c.kind == ConvCtx::Return)
        fatal(at, "cannot convert {}from '{}' to the return type '{}'", what, a, b);
    fatal(at, "cannot convert {}from '{}' to '{}' in the initialization of '{}'", what, a, b,
          c.name);
}

void Parser::elem_copy_error(Type* cls) {
    ElemCopyUse u = elem_copy_use_;
    elem_copy_use_ = {};
    SrcLoc at = u.src->loc;
    String whole = Types::display(u.whole), c = Types::display(cls);
    if (!diag_quiet()) {
        bool own = u.whole->is_class() && u.whole->sd->user_class;
        diag_label_printf(own ? "copying a '%s' copies each member" : "copying a '%s' copies each element", whole.c_str());
        StringView whole_name = whole;
        if (usize lt = whole_name.find('<'); lt != StringView::npos) whole_name = whole_name.substr(0, lt);
        if (usize q = whole_name.rfind("::"); q != StringView::npos) whole_name.remove_prefix(q + 2);
        if (u.construct && !own)
            diag_note_kind(DiagNote::InsideLibrary, SrcLoc{}, "the error is in '{}::{}(const {}&)' in the standard library", whole,
                      whole_name, whole_name);
        StringView ln;
        String what = u.src->kind == ExprKind::Var ? String(interner().name(u.src->var->name)) : String();
        if (!what.empty() && diag_source_line(at.line, &ln) && at.col >= 1 && at.col - 1 + what.size() <= ln.size()
            && ln.substr(at.col - 1, what.size()) == what) {
            usize b = ln.find_first_not_of(" \t"), e = ln.find(';', at.col - 1);
            usize eq = ln.rfind('=', at.col - 1);
            StringView decl = b != StringView::npos && eq != StringView::npos && eq > b ? ln.substr(b, eq - b) : StringView();
            while (!decl.empty() && decl.back() == ' ') decl.remove_suffix(1);
            usize sp = decl.rfind(' ');
            if (e == at.col - 1 + what.size() && sp != StringView::npos && decl.find_first_of("(),.[") == StringView::npos) {
                String type(decl.substr(0, sp)), name(decl.substr(sp + 1));
                diag_help("move it ('{} {} = std::move({});') or take a reference ('{}& {} = {};')", type,
                          name, what, type, name, what);
            } else {
                diag_help("move it ('std::move({})') or take a reference", what);
            }
        }
    }
    diag_help_after_notes();
    fn_ = u.caller;
    fatal(at, "call to deleted {} of '{}'", u.construct ? "copy constructor" : "copy assignment operator", c);
}

static const char* std_header_of(StringView name, Suggester* all = nullptr) {
    //@names-reported
    static const char* const table[][2] = {
        {"vector", "vector"}, {"string", "string"}, {"to_string", "string"}, {"stoi", "string"}, {"stol", "string"},
        {"stoll", "string"}, {"stod", "string"}, {"getline", "string"}, {"map", "map"}, {"multimap", "map"},
        {"set", "set"}, {"multiset", "set"}, {"unordered_map", "unordered_map"},
        {"unordered_multimap", "unordered_map"}, {"unordered_set", "unordered_set"},
        {"unordered_multiset", "unordered_set"}, {"deque", "deque"}, {"list", "list"},
        {"forward_list", "forward_list"}, {"queue", "queue"}, {"priority_queue", "queue"}, {"stack", "stack"},
        {"array", "array"}, {"optional", "optional"}, {"nullopt", "optional"}, {"make_optional", "optional"},
        {"variant", "variant"}, {"visit", "variant"}, {"get_if", "variant"}, {"holds_alternative", "variant"},
        {"monostate", "variant"}, {"any", "any"}, {"any_cast", "any"}, {"function", "functional"},
        {"ref", "functional"}, {"cref", "functional"}, {"reference_wrapper", "functional"},
        {"unique_ptr", "memory"}, {"shared_ptr", "memory"}, {"weak_ptr", "memory"}, {"make_unique", "memory"},
        {"make_shared", "memory"}, {"sort", "algorithm"}, {"stable_sort", "algorithm"}, {"find", "algorithm"},
        {"find_if", "algorithm"}, {"min_element", "algorithm"}, {"max_element", "algorithm"},
        {"reverse", "algorithm"}, {"count_if", "algorithm"}, {"all_of", "algorithm"}, {"any_of", "algorithm"},
        {"none_of", "algorithm"}, {"lower_bound", "algorithm"}, {"upper_bound", "algorithm"},
        {"accumulate", "numeric"}, {"iota", "numeric"}, {"gcd", "numeric"}, {"lcm", "numeric"},
        {"string_view", "string_view"}, {"span", "span"}, {"tuple", "tuple"}, {"make_tuple", "tuple"},
        {"tie", "tuple"}, {"thread", "thread"}, {"mutex", "mutex"}, {"lock_guard", "mutex"},
        {"unique_lock", "mutex"}, {"scoped_lock", "mutex"}, {"condition_variable", "condition_variable"},
        {"atomic", "atomic"}, {"chrono", "chrono"}, {"regex", "regex"}, {"stringstream", "sstream"},
        {"ostringstream", "sstream"}, {"istringstream", "sstream"}, {"ifstream", "fstream"},
        {"ofstream", "fstream"}, {"fstream", "fstream"}, {"setw", "iomanip"}, {"setprecision", "iomanip"},
        {"setfill", "iomanip"}, {"numeric_limits", "limits"}, {"bitset", "bitset"}, {"format", "format"},
        {"println", "print"}, {"expected", "expected"}, {"unexpected", "expected"}, {"cout", "iostream"},
        {"cin", "iostream"}, {"cerr", "iostream"}, {"endl", "iostream"}, {"complex", "complex"},
        {"mt19937", "random"}, {"random_device", "random"}, {"uniform_int_distribution", "random"},
        {"uniform_real_distribution", "random"}, {"filesystem", "filesystem"}, {"source_location", "source_location"},
        {"initializer_list", "initializer_list"}, {"type_index", "typeindex"}, {"exchange", "utility"},
        {"runtime_error", "stdexcept"}, {"invalid_argument", "stdexcept"}, {"out_of_range", "stdexcept"},
        {"contracts", "contracts"},
    };
    //@end
    for (auto& e : table) {
        if (all) all->consider(e[0], std::strlen(e[0]));
        if (!name.empty() && e[0][0] == name[0] && name == e[0]) return e[1];
    }
    return nullptr;
}

bool Parser::suggest_include(StringView name) {
    if (!cxx()) return false;
    const char* h = std_header_of(name);
    if (!h) return false;
    usize k = pos_ + 1;
    while (k-- > 0 && k + 4 > pos_)
        if (k < toks_.size() && toks_[k].kind == Tok::Ident && interner().name(toks_[k].sym) == name) break;
    if (k + 4 <= pos_ || k >= toks_.size()) return false;
    bool qualified = k >= 2 && toks_[k - 1].kind == Tok::ColonColon && toks_[k - 2].kind == Tok::Ident
        && toks_[k - 2].sym == S_std;
    if (!qualified && (k >= 1 && toks_[k - 1].kind == Tok::ColonColon)) return false;
    if (!qualified && !diag_source_has("using namespace std")) return false;
    String angled = String("<") + h + ">";
    if (diag_source_has(angled.c_str())) return false;
    diag_span(toks_[k].loc(), 0);
    diag_label("'std::{}' is declared in <{}>", name, h);
    diag_help("add '#include <{}>'", h);
    diag_fix_include(h);
    return true;
}

void Parser::member_access_hint(Expr* e, SrcLoc loc, bool arrow) {
    if (!arrow) {
        Type* b = e->ty->base;
        if (!b || !b->is_struct()) return;
    }
    SrcLoc op_loc = loc;
    for (usize k = pos_; k-- > 0 && k + 8 > pos_;)
        if (toks_[k].kind == (arrow ? Tok::Arrow : Tok::Dot)) {
            op_loc = toks_[k].loc();
            break;
        }
    diag_span(op_loc, arrow ? 2 : 1);
    diag_label(arrow ? "use '.'" : "use '->'");
    diag_fix_replace(op_loc, arrow ? 2 : 1, arrow ? "." : "->");
    fatal(loc, "member reference type '{}' is {}", Types::display(e->ty), arrow ? "not a pointer" : "a pointer");
}

u8 Parser::scan_std_usings() {
    usize end = min(prog_end_, toks_.size());
    auto mark = [&](u32 sym) {
        if (std_names_.size() <= sym) std_names_.resize(sym + 1, 0);
        std_names_[sym] = 1;
    };
    const Token* const at = toks_.data();
    for (usize k = user_start_; k < end; ++k) {
        while (k < end && at[k].kind != Tok::KwNamespace && at[k].kind != Tok::KwUsing) ++k;
        if (k >= end) break;
        if (toks_[k].kind == Tok::KwNamespace) {
            usize n = k + 1 < end && toks_[k + 1].kind == Tok::ColonColon ? k + 2 : k + 1;
            if (n >= end || toks_[n].kind != Tok::Ident || toks_[n].sym != S_std) continue;
            if (n + 1 >= end || toks_[n + 1].kind != Tok::LBrace) return 1;
            for (usize i = n + 2, depth = 1; i < end && depth; ++i) {
                if (opens(toks_[i].kind)) ++depth;
                else if (closes(toks_[i].kind)) --depth;
                else if (depth == 1 && toks_[i].kind == Tok::Ident) mark(toks_[i].sym);
            }
            continue;
        }
        bool from_std = false, alias = false;
        u32 last = 0;
        for (usize i = k + 1, depth = 0; i < end; ++i) {
            Tok t = toks_[i].kind;
            if (opens(t)) ++depth;
            if (closes(t) && depth) --depth;
            if (depth) continue;
            if (t == Tok::Ident) {
                if (toks_[i].sym == S_std && i + 1 < end && toks_[i + 1].kind == Tok::ColonColon) from_std = true;
                last = toks_[i].sym;
            } else if (t == Tok::Assign || t == Tok::KwNamespace) {
                alias = true;
            } else if (t == Tok::Comma || t == Tok::Semi || t == Tok::LBrace || t == Tok::RBrace) {
                if (from_std && !alias && last) mark(last);
                from_std = alias = false;
                last = 0;
                if (t != Tok::Comma) break;
            }
        }
    }
    return 2;
}

void Parser::check_std_prefix(usize at) {
    if (!cxx()) std_prefix_state_ = 1;
    if (std_prefix_state_ == 1 || soft_depth > 0) return;
    if (at >= toks_.size() || (at > 0 && toks_[at - 1].kind == Tok::ColonColon)) return;
    const Token& t = toks_[at];
    if (t.kind != Tok::Ident) return;
    if (std_names_.size() <= t.sym) std_names_.resize(t.sym + 1, 0);
    if (!std_names_[t.sym]) std_names_[t.sym] = std_header_of(interner().name(t.sym)) ? 2 : 1;
    if (std_names_[t.sym] == 1) return;
    if (std_prefix_state_ == 0) std_prefix_state_ = scan_std_usings();
    if (std_prefix_state_ == 1 || std_names_[t.sym] == 1) return;
    for (Type* c : {cur_class_, body_class_, fn_ ? fn_->cls : nullptr})
        if (c && c->is_struct() && c->sd && c->sd->spec_of && c->sd->spec_of->runtime) return;
    StringView name = interner().name(t.sym);
    if (!diag_source_at(t.loc(), name)) return;
    const Entry* e = lookup(t.sym);
    if (e ? !e->rt : !spec_name(t.sym)) return;
    String inst = "std::" + String(name) + "<";
    for (Type* c : {cur_class_, body_class_})
        for (Vec<Type*> todo{c}; c && c->is_struct() && !todo.empty();) {
            Type* k = todo.back();
            todo.pop_back();
#if FTLC_CUDA
            if (t.sym == (k->sd->tmpl ? k->sd->tmpl->name : k->sd->ctor_name ? k->sd->ctor_name : k->sd->name)) return;
#endif
            if (k->sd->outer && k->sd->outer->is_struct()) todo.push_back(k->sd->outer);
            for (const Field& f : k->sd->fields)
                if (f.name == S___base && Types::display(f.ty).starts_with(inst)) return;
            for (const BaseSpec& b : k->sd->bases)
                if (b.ty->is_struct()) {
                    if (b.ty->sd->name == t.sym || Types::display(b.ty).starts_with(inst)) return;
                    todo.push_back(b.ty);
                }
        }
    for (usize r : std_prefix_reported_)
        if (r == at) return;
    std_prefix_reported_.push_back(at);
    diag_label("did you mean 'std::{}'?", name);
    diag_fix_replace(t.loc(), 0, "std::");
    error(t.loc(), "use of undeclared identifier '{}'", name);
}

void Parser::suggest_identifier(StringView name) {
    if (suggest_include(name)) return;
    Suggester sg(name.data(), name.size());
    static const char* const keywords[] = {"return", "while", "for", "if", "else", "struct", "const", "unsigned",
        "double", "break", "continue", "sizeof", "switch", "case", "default", "static", "class", "typedef", "nullptr",
        "true", "false", "auto", "void", "float", "char", "long", "short", "signed", "template", "typename",
        "namespace", "using", nullptr};
    for (const char* const* k = keywords; *k; ++k) sg.consider(*k, std::strlen(*k), 1);
    if (cxx() && pos_ >= 3 && toks_[pos_ - 2].kind == Tok::ColonColon && interner().name(toks_[pos_ - 1].sym) == name
        && toks_[pos_ - 3].kind == Tok::Ident && toks_[pos_ - 3].sym == S_std)
        std_header_of({}, &sg);
#if FTLC_CUDA
    for (u32 sym = first_non_keyword_sym(), end = u32(min<usize>(table_.size(), interner().size())); sym < end; ++sym) {
#else
    for (u32 sym = first_non_keyword_sym(); sym < table_.size(); ++sym) {
#endif
        bool dropped = library_left_out(lx_.lib_load, sym);
        if (table_[sym].empty() && !pending(sym) && !frame_entry(sym, false) && !dropped) continue;
#if FTLC_CUDA
        const Entry* e = pending(sym) ? nullptr : lookup(sym);
        if (!e && !dropped && !pending(sym)) continue;
#else
        bool demand = table_[sym].empty() && sym < decl_pending_.size() && (decl_pending_[sym] & 3) == 2;
        const Entry* e = demand ? nullptr : lookup(sym);
        if (!e && !dropped) continue;
#endif
        StringView n = interner().name(sym);
        if (n.find_first_of("<:.~ ") != StringView::npos) continue;
        sg.consider(n.data(), n.size(), !e || e->rt ? 1 : 0);
    }
    if (sg.found()) {
        span_name(name);
        String where;
        const Entry* e = lookup(interner().intern(StringView(sg.best(), usize(sg.best_len()))));
        SrcLoc dl = !e || e->rt ? SrcLoc{}
            : e->kind == EntryKind::Var ? static_cast<const Var*>(e->p)->loc
            : e->kind == EntryKind::Func ? static_cast<const Func*>(e->p)->loc : SrcLoc{};
        const char *f1, *f2;
        u32 l1, l2;
        if (dl.line && pos_ > 0 && diag_line_file(dl.line, &f1, &l1) && diag_line_file(toks_[pos_ - 1].line, &f2, &l2)
            && std::strcmp(f1, f2) == 0 && l1 != l2)
            where = " (line " + std::to_string(l1) + ")";
        diag_label("did you mean '%.*s'%s?", sg.best_len(), sg.best(), where.c_str());
        diag_fix_typo(sg);
    }
}

void Parser::suggest_member(Type* t, StringView name, bool qualified) {
    span_name(name);
    while (t && (t->kind == TypeKind::Ptr || t->kind == TypeKind::Ref)) t = t->base;
    if (!t || !t->has_declared_members() || !t->sd) return;
    Suggester sg(name.data(), name.size());
    auto consider_sym = [&](u32 sym) {
        StringView n = interner().name(sym);
        sg.consider(n.data(), n.size());
    };
    Vec<StructDef*> work{t->sd};
    for (usize w = 0; w < work.size() && w < 16; ++w) {
        StructDef* sd = work[w];
        lazy_named(sd, 0);
        for (const Field& f : sd->fields) consider_sym(f.name);
        for (Func* m : sd->methods) consider_sym(m->method ? m->method : m->name);
        if (qualified) {
            for (const auto& [n, v] : sd->statics) consider_sym(n);
            for (const auto& [n, nt] : sd->nested) consider_sym(n);
            for (const auto& [n, nt] : sd->nested_templates) consider_sym(n);
            for (const TemplateDef* m : sd->member_templates) consider_sym(m->name);
        }
        for (const BaseSpec& b : sd->bases)
            if (b.ty && b.ty->has_declared_members() && b.ty->sd) work.push_back(b.ty->sd);
    }
    if (sg.found()) diag_label("did you mean '%.*s'?", sg.best_len(), sg.best());
    diag_fix_typo(sg);
}

void Parser::span_name(StringView name) {
    for (usize k = pos_ + 1; k-- > 0 && k + 12 > pos_;)
        if (k < toks_.size() && toks_[k].kind == Tok::Ident && interner().name(toks_[k].sym) == name) {
            diag_span(toks_[k].loc(), 0);
            return;
        }
}

void Parser::suggest_from(StringView name, const char* const* cands) {
    span_name(name);
    Suggester sg(name.data(), name.size());
    for (; *cands; ++cands) sg.consider(*cands, std::strlen(*cands));
    if (sg.found()) diag_label("did you mean '%.*s'?", sg.best_len(), sg.best());
    diag_fix_typo(sg);
}

}
