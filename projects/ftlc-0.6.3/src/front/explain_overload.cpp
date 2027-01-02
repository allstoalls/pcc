// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"

namespace Ftl {

static String pattern_str(const Type* t, const TemplateDef* td) {
    if (!t) return "?";
    switch (t->kind) {
        case TypeKind::TParam:
            if (t->count >= 0 && usize(t->count) < td->params.size())
                return String(interner().name(td->params[t->count].sym)) + (t->pack ? "..." : "");
            return "auto";
        case TypeKind::Ref:
        case TypeKind::Ptr: {
            StringView cv = t->pcv == 3 ? "const volatile" : t->pcv == 1 ? "const" : t->pcv ? "volatile" : "";
            String b = pattern_str(t->base, td);
            if (!cv.empty()) b = t->base->kind == TypeKind::Ptr ? b + " " + String(cv) : String(cv) + " " + b;
            return b + (t->kind == TypeKind::Ptr ? "*" : t->rref && !t->copy_in ? "&&" : t->copy_in ? "" : "&");
        }
        case TypeKind::Dep: {
            if (!t->tmpl) return "typename ...";
            String r = String(interner().name(t->tmpl->name)) + "<";
            for (usize i = 0; i < t->params.size(); ++i) r += (i ? ", " : "") + pattern_str(t->params[i], td);
            return r + ">";
        }
        default: return Types::display(t);
    }
}

static String decl_text(SrcLoc at) {
    StringView ln;
    if (!at.line || !at.col || diag_in_expansion(at) || !diag_source_line(at.line, &ln) || at.col > ln.size()) return "";
    usize i = ln.find('(', at.col - 1);
    if (i == StringView::npos) return "";
    for (int d = 0; i < ln.size(); ++i) {
        if (ln[i] == '(') ++d;
        if (ln[i] == ')' && --d == 0) {
            String r(ln.substr(at.col - 1, i + 1 - (at.col - 1)));
            usize k = i + 1;
            while (k < ln.size() && ln[k] == ' ') ++k;
            if (ln.substr(k, 5) == "const" && (k + 5 == ln.size() || !std::isalnum(u8(ln[k + 5]))))
                r += " const";
            return r;
        }
    }
    return "";
}

String Parser::template_sig(TemplateDef* td) {
    if (!td->runtime)
        for (usize k = td->pos; k-- > 0 && k + 64 > td->pos;)
            if (toks_[k].kind == Tok::KwTemplate) {
                String r = decl_text(toks_[k].loc());
                if (!r.empty()) return r;
                break;
            }
    String r = "template <";
    for (usize i = 0; i < td->params.size(); ++i) {
        r += i ? ", " : "";
        r += td->params[i].is_type ? "class" : "auto";
        r += td->params[i].is_pack ? "... " : " ";
        r += interner().name(td->params[i].sym);
    }
    r += "> ";
    StringView n = interner().name(td->name);
    r += td->owner && n.find('<') != StringView::npos ? display_canonical(td->owner) : String(n);
    r += "(";
    if (td->pattern && td->pattern->kind == TypeKind::Func)
        for (usize i = 0; i < td->pattern->params.size(); ++i)
            r += (i ? ", " : "") + pattern_str(td->pattern->params[i], td);
    return r + ")";
}

static SrcLoc decl_loc(Func* f) {
    SrcLoc at = f->loc;
    StringView ln;
    if (f->runtime || !at.line || !at.col || !diag_source_line(at.line, &ln) || at.col > ln.size()) return SrcLoc{};
    StringView name = interner().name(f->method ? f->method : f->name);
    if (ln.substr(at.col - 1, name.size()) == name) return at;
    usize k = ln.substr(0, at.col - 1).rfind(String(name) + "(");
    if (k == StringView::npos) return at;
    at.col = u32(k + 1);
    return at;
}

void Parser::check_abstract_class(Type* t, u32 name, SrcLoc loc, Type* owner, bool cast) {
    Type* e = t->elem();
    if (!e->is_class() || !e->sd->complete || !e->sd->polymorphic || in_pattern_ || (in_runtime() && !e->sd->user_class))
        return;
    for (Type* c = owner ? owner->sd->outer : nullptr; c; c = c->sd->outer)
        if (c->sd->tmpl) return;
    Func* p = first_pure(e);
    if (!p || sfinae_fails(true)) return;
    String c = display_canonical(e);
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, e}});
    if (!diag_quiet()) {
        StringView fn = interner().name(p->method);
        diag_note_at(decl_loc(p), "'{}' is pure within '{}'{}", fn, c,
                     p->cls && p->cls->sd != e->sd
                         && any_of(e->sd->methods, [&](const Func* m) { return m->method == p->method; })
                         ? ": its override has another signature"
                         : "");
    }
    if (cast) fatal(loc, "invalid cast to abstract class type '{}'", c);
    if (e != t) fatal(loc, "creating array of '{}', which is an abstract class type", c);
    if (!name) fatal(loc, "invalid new-expression of abstract class type '{}'", c);
    StringView n = interner().name(name);
    if (owner)
        fatal(loc, "cannot declare field '{}::{}' to be of abstract type '{}'", Types::display(owner),
              n, c);
    fatal(loc, "cannot declare variable '{}' to be of abstract type '{}'", n, c);
}

String Parser::candidate_sig(Func* f) {
    if (!f->runtime && !f->inst_of) {
        SrcLoc at = decl_loc(f);
        StringView ln;
        StringView name = interner().name(f->method ? f->method : f->name);
        String r = at.line && diag_source_line(at.line, &ln) && ln.substr(at.col - 1, name.size()) == name ? decl_text(at) : "";
        if (!r.empty()) return r;
    }
    StringView n = interner().name(f->method ? f->method : f->name);
    bool ctor = f->is_ctor || (f->intrinsic_member && n == "__ftl_construct");
    if (f->intrinsic_member && owning_shown_ && n == "__ftl_operand") n = interner().name(owning_shown_);
    String r = ctor && f->cls ? display_canonical(f->cls) : String(n);
    r += "(";
    usize first = (f->ty->base->is_aggregate() ? 1 : 0) + (f->cls && !f->is_static ? 1 : 0);
    for (usize i = first; i < f->ty->params.size(); ++i) {
        Type* p = f->ty->params[i];
        r += i > first ? ", " : "";
        u8 cv = f->param_cv.size() == f->ty->params.size() ? f->param_cv[i] : 0;
        if (!p->pcv && (cv & (p->kind == TypeKind::Ptr ? Var::pointee_const : Var::obj_const))) r += "const ";
        r += Types::display(p->kind == TypeKind::Ref && p->copy_in ? p->base : p);
    }
    if (f->ty->variadic) r += f->ty->params.size() > first ? ", ..." : "...";
    r += ")";
    r += String(f->const_method ? " const" : "") + (f->vol_method ? " volatile" : "")
        + (f->ref_qual == 1 ? " &" : f->ref_qual == 2 ? " &&" : "");
    return r;
}

String Parser::arg_type_name(const Expr* a) {
    if (a->kind == ExprKind::InitList) return "<brace-enclosed initializer list>";
    bool lit = cxx() && a->kind == ExprKind::Str && a->ty->kind == TypeKind::Array && !a->ty->base->cv;
    bool oc = a->kind != ExprKind::Str && !(Types::obj_cv(a->ty) & Type::cv_const) && obj_const(a);
    return (lit || oc ? "const " : "") + Types::display(a->ty);
}

bool Parser::explain_candidates(const Vec<Func*>& cands, Vec<Expr*>& args, const char* what, u32 name) {
    struct Why {
        int score;
        SrcLoc at;
        String text;
        String reason;
        String sig;
        String takes;
        usize req = 0;
        bool arity = false, at_decl = false;
    };
    auto takes = [](usize req, usize want, bool variadic) {
        return variadic ? "at least " + std::to_string(req)
            : req == want ? std::to_string(want) : std::to_string(req) + " to " + std::to_string(want);
    };
    auto expects = [&](usize req, usize want, bool variadic, usize n) {
        String t = takes(req, want, variadic);
        return "expects " + t + (t == "1" ? " argument, " : " arguments, ") + std::to_string(n) + " given";
    };
    Vec<Why> whys;
    String help;
    usize constraint_fails = 0;
    bool ctor = std::strcmp(what, "constructor") == 0;
    bool member = ctor || std::strcmp(what, "member function") == 0;
    usize obj = member && !args.empty() ? 1 : 0;
    for (Func* f : cands) {
        if (f->inst_of) continue;
        usize first = f->ty->base->is_aggregate() ? 1 : 0;
        bool this_param = f->cls && !f->is_static && !f->xobj;
        usize lead = this_param || f->xobj ? 1 : 0;
        usize want = f->ty->params.size() - first - lead, req = want;
        while (req > 0 && req - 1 < f->defaults.size() && f->defaults[req - 1]) --req;
        usize skip = !this_param && obj ? 1 : 0;
        usize self = this_param && (obj || std::strcmp(what, "operator") == 0) ? 1 : 0;
        usize n = args.size() > skip + self ? args.size() - skip - self : 0;
        String sig = candidate_sig(f);
        if ((n > want && !f->ty->variadic) || n < req) {
            int ok = 0;
            for (usize i = 0; i < n && i < want; ++i)
                ok += converts(args[args.size() - n + i], f->ty->params[first + lead + i]);
            String r = expects(req, want, f->ty->variadic, n);
            SrcLoc at = decl_loc(f);
            whys.push_back({ok * 10 - 1 - 3 * int(n > want ? n - want : req - n), at,
                            "candidate '" + sig + "': " + r, r, sig, takes(req, want, f->ty->variadic), req, true,
                            !decl_text(at).empty()});
            continue;
        }
        int ok = 0;
        String fail;
        for (usize i = 0; i < n && i < want; ++i) {
            Expr* a = args[args.size() - n + i];
            Type* p = f->ty->params[first + lead + i];
            if (converts(a, p)) {
                ++ok;
                continue;
            }
            if (fail.empty()) {
                const Var* pv = f->params.size() == f->ty->params.size() ? f->params[first + lead + i]
                    : f->params.size() == want ? f->params[i] : nullptr;
                StringView pn = pv && pv->name ? interner().name(pv->name) : StringView();
                fail = "no conversion from '" + arg_type_name(a) + "' to '"
                    + Types::display(p->kind == TypeKind::Ref && p->copy_in ? p->base : p) + "' for "
                    + (pn.empty() || pn.starts_with("__") ? "argument " + std::to_string(i + 1) : "'" + String(pn) + "'");
            }
        }
        if (fail.empty()) fail = this_param && obj ? "the object argument does not fit (const?)" : "not viable";
        SrcLoc at = decl_loc(f);
        whys.push_back({ok * 10 + 5, at, "candidate '" + sig + "': " + fail, fail, sig, {}, 0, false, !decl_text(at).empty()});
    }
    Vec<TemplateDef*> tds;
    for (TemplateDef* td = overload_tmpls_; td && td->name == name; td = td->next) tds.push_back(td);
    if (member && !args.empty()) {
        Type* c = args[0]->ty->kind == TypeKind::Ptr ? args[0]->ty->base : args[0]->ty;
        if (c && c->is_class())
            for (TemplateDef* td : member_templates_named(c->sd, name)) tds.push_back(td);
    }
    for (TemplateDef* td : tds) {
        if (td->is_class || (td->runtime && std::strcmp(what, "operator") == 0)) continue;
        Vec<Expr*> a(args.begin() + (td->owner && !td->xobj ? long(obj) : 0), args.end());
        Vec<TArg> bound = overload_explicit_ && !td->owner ? *overload_explicit_ : Vec<TArg>{};
        DeduceWhy why;
        why_ = &why;
        bool ok = deduce(td, a, bound);
        why_ = nullptr;
        if (!td->pattern || td->pattern->kind != TypeKind::Func) continue;
        String sig = template_sig(td);
        SrcLoc at{};
        if (!td->runtime)
            for (usize k = td->pos; k < toks_.size() && k < td->pos + 64; ++k)
                if (toks_[k].kind == Tok::Ident && toks_[k].sym == td->name) {
                    at = toks_[k].loc();
                    break;
                }
        auto pname = [&](usize i) { return String(interner().name(td->params[i].sym)); };
        String r, tk;
        usize treq = 0;
        bool arity = false;
        SrcLoc name_at = at;
        int score = 0;
        if (ok) {
            Func* fi = instantiate_func(td, bound);
            r = "an argument does not convert to its deduced parameter type";
            score = 5;
            usize first = fi ? (fi->ty->base->is_aggregate() ? 1 : 0) + (fi->cls && !fi->is_static && !fi->xobj ? 1 : 0) : 0;
            for (usize i = 0; fi && i < a.size() && first + i < fi->ty->params.size(); ++i) {
                Type* p = fi->ty->params[first + i];
                if (converts(a[i], p)) {
                    score += 10;
                    continue;
                }
                r = "no conversion from '" + arg_type_name(a[i]) + "' to '"
                    + Types::display(p->kind == TypeKind::Ref && p->copy_in ? p->base : p) + "' for argument "
                    + std::to_string(i + 1);
                break;
            }
        } else {
            switch (why.kind) {
                case DeduceWhy::Arity: {
                    usize np = td->pattern->params.size(), req = np;
                    while (req > 0 && req - 1 < td->pattern_defaults.size() && td->pattern_defaults[req - 1]) --req;
                    r = expects(req, np, false, a.size());
                    arity = true, tk = takes(req, np, false), treq = req;
                    score = -10 - int(a.size() > np ? a.size() - np : req - a.size());
                    break;
                }
                case DeduceWhy::Conflict: {
                    r = "'" + pname(why.param) + "' deduced as '" + Types::display(why.a) + "' from argument "
                        + std::to_string(why.from[why.param] + 1) + " but as '" + Types::display(why.b) + "' from argument "
                        + std::to_string(why.arg + 1);
                    score = int(a.size()) * 10 - 5;
                    auto plain = [&](usize i) {
                        if (i >= td->pattern->params.size()) return false;
                        const Type* p = td->pattern->params[i];
                        if (p->kind == TypeKind::Ref) p = p->base;
                        return p->kind == TypeKind::TParam && !p->pack;
                    };
                    if (why.a->is_arith() && why.b->is_arith() && help.empty() && td->params.size() == 1 && !ctor
                        && plain(why.from[why.param]) && plain(why.arg)) {
                        Type* t = arith_conv(why.a, why.b);
                        help = "convert an argument, or name the type: '" + String(interner().name(td->name)) + "<"
                            + Types::display(t) + ">(...)'";
                    }
                    break;
                }
                case DeduceWhy::Mismatch:
                    r = "argument " + std::to_string(why.arg + 1) + " of type '" + Types::display(why.b)
                        + "' does not match '" + pattern_str(why.a, td) + "'";
                    score = int(why.arg) * 10;
                    break;
                case DeduceWhy::Constraint: {
                    String c;
                    for (usize k = why.pos; k < toks_.size() && toks_[k].kind == Tok::Ident; k += 2) {
                        c += interner().name(toks_[k].sym);
                        if (toks_[k + 1].kind != Tok::ColonColon) break;
                        c += "::";
                    }
                    r = pname(why.param) + " = '" + Types::display(why.a) + "' does not satisfy "
                        + (c.contains("__") || c.contains("ftl_") ? String("the library's requirements") : "'" + c + "'");
                    usize k = why.pos;
                    while (toks_[k + 1].kind == Tok::ColonColon) k += 2;
                    if (auto it = concept_defs_.find(toks_[k].sym); it != concept_defs_.end() && toks_[k + 1].kind != Tok::Lt
                        && !it->second->td->params.empty()) {
                        String atom = first_false_atom(it->second->expr_pos, {{it->second->td->params[0].sym, TArg{why.a, 0}}});
                        if (!atom.empty()) r += ": '" + atom + "' is not satisfied";
                    }
                    if (!td->runtime && why.pos < toks_.size()) at = toks_[why.pos].loc();
                    score = int(a.size()) * 10 - 2;
                    ++constraint_fails;
                    break;
                }
                case DeduceWhy::Requires: {
                    String b;
                    for (usize i = 0; i < td->params.size() && i < bound.size(); ++i)
                        if (bound[i].ty) b += (b.empty() ? " with " : ", ") + pname(i) + " = '" + Types::display(bound[i].ty) + "'";
                    ThinVec<PlainPair<u32, TArg>> bs;
                    pair_params(td->params, bound, bs);
                    usize atom_at = why.pos;
                    String atom = first_false_atom(why.pos, bs, &atom_at);
                    why.pos = atom_at;
                    r = atom.empty() ? "its requires-clause is not satisfied" + b : "'" + atom + "' is not satisfied" + b;
                    if (!td->runtime && why.pos < toks_.size()) at = toks_[why.pos].loc();
                    score = int(a.size()) * 10 - 2;
                    ++constraint_fails;
                    break;
                }
                case DeduceWhy::Substitution: r = "substituting the deduced types into its signature failed"; score = int(a.size()) * 10 - 3; break;
                case DeduceWhy::Undeduced: r = "cannot deduce template parameter '" + pname(why.param) + "'"; score = 0; break;
                case DeduceWhy::Explicit: r = "the explicit template arguments do not fit its parameters"; score = -5; break;
                default: r = "template argument deduction failed"; score = 0; break;
            }
        }
        whys.push_back({score, at, "candidate '" + sig + "': " + r, r, sig, tk, treq, arity,
                        at.line && at.line == name_at.line && at.col == name_at.col && !decl_text(at).empty()});
    }
    stable_sort(whys, [](const Why& x, const Why& y) { return x.score > y.score; });
    if (constraint_fails && constraint_fails == whys.size()) diag_kind(DiagKind::UnsatisfiedConstraint);
    usize shown = diag_all_candidates ? whys.size() : min<usize>(whys.size(), 3);
    bool all_arity = !whys.empty() && std::ranges::all_of(whys, [](const Why& w) { return w.arity; });
    bool any_decl = std::any_of(whys.begin(), whys.begin() + shown, [](const Why& w) { return w.at_decl; });
    std::stable_sort(whys.begin(), whys.begin() + shown, [](const Why& x, const Why& y) {
        u32 lx = x.at.line ? x.at.line : ~0u, ly = y.at.line ? y.at.line : ~0u;
        return lx < ly || (lx == ly && x.at.col < y.at.col);
    });
    String others = shown < whys.size() ? std::to_string(whys.size() - shown) + " other candidate"
            + (whys.size() - shown == 1 ? "" : "s") + " (--all-candidates)" : String();
    if (all_arity) {
        Vec<Pair<usize, String>> ts;
        for (const Why& w : whys)
            if (none_of(ts, [&](const auto& t) { return t.second == w.takes; })) ts.push_back({w.req, w.takes});
        stable_sort(ts, [](const auto& x, const auto& y) { return x.first < y.first; });
        String list;
        for (usize i = 0; i < ts.size(); ++i) list += (i == 0 ? "" : i + 1 == ts.size() ? " or " : ", ") + ts[i].second;
        if (whys.size() == 1) diag_note("the candidate takes {}:", list);
        else diag_note("the %zu candidates take %s:", whys.size(), list.c_str());
        u32 last = 0;
        for (usize i = 0; i < shown; ++i) {
            const Why& w = whys[i];
            bool shown_line = w.at_decl && w.at.line == last;
            if (w.at_decl) last = w.at.line;
            diag_note_line(DiagNote::Listing, w.at_decl && !shown_line ? w.at : SrcLoc{}, w.sig, w.text);
        }
        if (!others.empty()) diag_note_at(SrcLoc{}, "and {}", others);
    } else {
        if (any_decl) {
            if (!others.empty())
                diag_note("the %zu closest of the %zu candidates (--all-candidates shows all):", shown, whys.size());
            else if (whys.size() == 1) diag_note("the candidate:");
            else diag_note("the %zu candidates:", whys.size());
        }
        for (usize i = 0; i < shown; ++i)
            if (whys[i].at_decl)
                diag_note_line(DiagNote::Labeled, whys[i].at,
                               whys[i].arity ? "takes " + whys[i].takes + (whys[i].takes == "1" ? " argument" : " arguments")
                                             : whys[i].reason,
                               whys[i].text);
            else diag_note_at(whys[i].at, "{}", whys[i].text);
        if (!others.empty() && !any_decl)
            diag_note_at(SrcLoc{}, "%zu other candidate%s not viable (--all-candidates)", whys.size() - shown,
                         whys.size() - shown == 1 ? "" : "s");
    }
    if (!help.empty()) diag_help("{}", help), diag_help_after_notes();
    return all_arity;
}

void Parser::explain_tie(const IcsCand& x, const IcsCand& y, Vec<Expr*>& args) {
    auto what = [](const ConvSeq& s) {
        static const char* const rank[] = {"an exact match", "a promotion", "a conversion"};
        return s.kind == ConvSeq::Standard ? rank[s.rank] : s.kind == ConvSeq::Ellipsis ? "an ellipsis conversion"
                                                                                         : "a user-defined conversion";
    };
    auto param = [&](const IcsCand& c, usize j) -> Type* {
        usize k = sret_count(c.f) + j - c.skip;
        if (j < c.skip || k >= c.f->ty->params.size()) return nullptr;
        Type* p = c.f->ty->params[k];
        p = p->kind == TypeKind::Ref && p->copy_in ? p->base : p;
        return is_ld(p) ? Types::ldouble_type : p;
    };
    usize n = min({args.size(), x.seqs.size(), y.seqs.size()});
    bool members = (has_this(x.f) || x.skip) && (has_this(y.f) || y.skip);
    auto skipped = [&](usize j) {
        const ConvSeq &a = x.seqs[j], &b = y.seqs[j];
        return (j == 0 && members) || (a.implicit_obj && !a.ref) || (b.implicit_obj && !b.ref) || !param(x, j)
            || !param(y, j);
    };
    bool x_better = false, y_better = false;
    for (usize j = 0; j < n; ++j) {
        if (skipped(j)) continue;
        int o = compare_ics(x.seqs[j], y.seqs[j]);
        x_better |= o > 0, y_better |= o < 0;
    }
    usize shown = 0;
    for (usize j = 0; j < n; ++j) shown += !skipped(j);
    String help;
    for (const IcsCand* c : {&x, &y}) {
        String why;
        for (usize j = 0; j < n; ++j) {
            if (skipped(j)) continue;
            const ConvSeq& s = c->seqs[j];
            bool exact = s.kind == ConvSeq::Standard && s.rank == ConvSeq::Exact;
            if (exact && shown > 1) continue;
            bool object = j == 0 && has_this(c->f);
            String arg = object ? "the object argument" : "argument " + std::to_string(j + !members);
            why += why.empty() ? ": " : "; ";
            why += arg + " '" + arg_type_name(args[j]) + "'";
            if (!object) why += " to '" + Types::display(param(*c, j)) + "'";
            why += String(" is ") + what(s);
            if (help.empty() && !exact && !object)
                help = "convert the argument to the parameter type you mean, e.g. 'static_cast<"
                    + Types::display(param(*c, j)) + ">(...)' for " + arg;
        }
        diag_note_at(decl_loc(c->f), "candidate '{}'{}", candidate_sig(c->f), why);
    }
    diag_note_at(SrcLoc{}, x_better && y_better ? "each candidate is better for a different argument"
                                                : "neither candidate is better for any argument");
    if (!help.empty()) diag_help("{}", help), diag_help_after_notes();
}

void Parser::const_drop_error(Func* f, const Vec<Expr*>& args, usize skip, usize n, SrcLoc loc) {
    const Expr* x = args[n - 1 + skip];
    bool obj = n == 1 && has_this(f);
    Type* xt = Types::unqual(obj && x->ty->is_ptr() ? x->ty->base : x->ty);
    if (!diag_quiet()) diag_note_at(decl_loc(f), "candidate '{}'", candidate_sig(f));
    diag_kind(DiagKind::FailedConversion, {{DiagEntity::Type, x->ty}, {DiagEntity::Type, f->ty->params[sret_count(f) + n - 1]}});
    if (obj) {
        diag_entity(DiagEntity::Func, f);
        const Expr* y = x;
        while (y && (y->kind == ExprKind::Deref || y->kind == ExprKind::AddrOf || y->kind == ExprKind::Add
                     || y->kind == ExprKind::Cast || y->kind == ExprKind::Member))
            y = y->a;
        if (y && y->kind == ExprKind::Call && y->fn && y->fn->runtime) diag_entity(DiagEntity::Entry, y->fn);
        else if (y && y->kind == ExprKind::Var && y->var && y != x) diag_entity(DiagEntity::Source, y->var->ty);
        bool c = !f->const_method && (x->ty->is_ptr() ? points_to_const(x) : obj_const(x));
        fatal(
            loc, "cannot call non-{} member function '{}' on a {} '{}'", c ? "const" : "volatile",
            String(interner().name(f->method)), c ? "const" : "volatile", Types::display(xt));
    }
    fatal(
        x->loc.line ? x->loc : loc, "binding reference of type '{}' to 'const {}' discards qualifiers",
        Types::display(f->ty->params[sret_count(f) + n - 1]), Types::display(xt));
}

String Parser::first_false_atom(usize pos, const ThinVec<PlainPair<u32, TArg>>& bindings, usize* at) {
    if (pos < user_start_ || pos >= toks_.size()) return "";
    Vec<Pair<usize, usize>> atoms;
    usize from = pos;
    int d = 0;
    auto is_requires = [&](usize k) { return toks_[k].kind == Tok::Ident && toks_[k].sym == S_requires; };
    for (usize k = pos; k < toks_.size() && toks_[k].kind != Tok::Eof; ++k) {
        Tok t = toks_[k].kind;
        if (d == 0 && t == Tok::LBrace && k > from && !is_requires(from)) {
            atoms.push_back({from, k});
            break;
        }
        if (t == Tok::LParen || t == Tok::LBrack || t == Tok::LBrace) ++d;
        if ((t == Tok::RParen || t == Tok::RBrack || t == Tok::RBrace) && --d < 0) {
            atoms.push_back({from, k});
            break;
        }
        if (d == 0 && t == Tok::RParen && pos > 0 && is_requires(pos - 1) && k + 1 < toks_.size()
            && toks_[k + 1].kind != Tok::AmpAmp && toks_[k + 1].kind != Tok::PipePipe) {
            atoms.push_back({from, k + 1});
            break;
        }
        if (d == 0 && t == Tok::Semi) {
            atoms.push_back({from, k});
            break;
        }
        if (d == 0 && t == Tok::AmpAmp) atoms.push_back({from, k}), from = k + 1;
        if (k - pos > 512) return "";
    }
    for (auto [a, b] : atoms) {
        if (a >= b) continue;
        bool ok = softly([&] {
            SavedState st = save();
            push_floor_scope();
            bind_template_params(bindings);
            pos_ = a;
            no_gt_ = false;
            Expr* e = binary_expr(3);
            i64 v = 0;
            bool r = (const_eval(e, &v) || (e->kind == ExprKind::Int && ((v = e->ival), true))) && v != 0;
            pop_scope();
            restore(st);
            return r;
        });
        if (ok) continue;
        StringView ln;
        if (diag_in_expansion(toks_[a].loc()) || !diag_source_line(toks_[a].line, &ln) || toks_[a].col == 0
            || toks_[a].col > ln.size())
            return "";
        usize e = toks_[b].line == toks_[a].line && toks_[b].col > toks_[a].col ? toks_[b].col - 1 : ln.size();
        if (at) *at = a;
        return String(trim_right(ln.substr(toks_[a].col - 1, e - (toks_[a].col - 1))));
    }
    return "";
}

void Parser::explain_operator(ExprKind op, Expr* l, Expr* r) {
    if (in_runtime() || (!l->ty->is_class() && !r->ty->is_class())) return;
    u32 sym = interner().intern(op_name(op));
    Vec<Func*> cands;
    if (l->ty->is_class()) collect_methods(l->ty, sym, cands);
    TemplateDef* tds = nullptr;
    if (const Entry* e = lookup(sym)) {
        Func* head = e->kind == EntryKind::Func ? static_cast<Func*>(e->p)
            : e->kind == EntryKind::Template       ? static_cast<TemplateDef*>(e->p)->plain
                                                   : nullptr;
        for (Func* f = head; f; f = f->next_overload) cands.push_back(f);
        if (e->kind == EntryKind::Template && !static_cast<TemplateDef*>(e->p)->runtime) tds = static_cast<TemplateDef*>(e->p);
    }
    erase_if(cands, [](Func* f) { return f->runtime; });
    if (cands.empty() && !tds) return;
    Vec<Expr*> ops{l, r};
    Override sv(overload_tmpls_, tds);
    explain_candidates(cands, ops, "operator", sym);
}

Expr* Parser::soft_bad_operands(ExprKind op, Expr* l, Expr* r, SrcLoc loc, Type* t) {
    if (sfinae_fails()) return int_lit(0, t, loc);
    bad_operands(op, l, r, loc);
}

void Parser::bad_operands(ExprKind op, Expr* l, Expr* r, SrcLoc loc) {
    Type* lt = operand_type(l);
    Type* rt = operand_type(r);
    bool cmp = op >= ExprKind::Eq && op <= ExprKind::Ge;
    if (!diag_quiet() && !sfinae_) {
        explain_operator(op, l, r);
        if (cmp) comparison_help(op, lt, rt);
    }
    diag_kind(DiagKind::InvalidOperands, {{DiagEntity::Type, lt}, {DiagEntity::Type, rt}});
    diag_entity_name(op_name(op));
    fatal(
        loc, "invalid operands '{}' and '{}' to binary '{}'", Types::display(Types::unqual(lt)),
        Types::display(Types::unqual(rt)),
        op_name(op));
}

}
