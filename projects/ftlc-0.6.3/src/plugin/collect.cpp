// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/parser_impl.h"
#include "plugin/plugin.h"

namespace Ftl {

namespace Plugin {

bool report(const Plugin* pl, const Vec<Message>& messages, SrcLoc fallback, const char* derive) {
    if (messages.empty()) return false;
    bool lift = !derive && link_warnings && diag_no_warnings();
    if (lift) diag_set_no_warnings(false);
    bool failed = false;
    Diagnostic g;
    bool have = false;
    auto loc = [&](const Message& m) { return m.pos.loc_line ? SrcLoc{m.pos.loc_line, m.pos.col} : fallback; };
    auto flush = [&] {
        if (!have) return;
        if (derive && (g.loc.line != fallback.line || g.loc.col != fallback.col))
            g.notes.push_back({DiagNote::PluginExpansion, fallback,
                               "in expansion of derive from plugin " + String(pl->name), {}});
        diag_report(std::move(g));
    };
    for (const Message& m : messages) {
        if (m.severity == Severity::Note) {
            if (have) g.notes.push_back({DiagNote::Plain, loc(m), m.text, {}});
            continue;
        }
        flush();
        failed |= m.severity == Severity::Error;
        have = m.severity == Severity::Error || warnings_on(pl);
        if (!have) continue;
        g = Diagnostic{};
        g.loc = loc(m);
        g.message = m.text;
        g.severity = m.severity == Severity::Error ? DiagSeverity::Error : DiagSeverity::Warning;
        if (m.severity == Severity::Warning) g.flag = warning_flag(pl);
        if ((!m.fixit.empty() || m.len) && g.loc.line)
            g.fix.push_back({m.len ? DiagFixEdit::At : DiagFixEdit::Token, g.loc, m.len, m.fixit});
    }
    flush();
    if (lift) diag_set_no_warnings(true);
    return failed;
}

String source_line(const Pos& p, u32 next) {
    static Mutex mu;
    Guard lock(mu);
    StringView ln;
    return p.loc_line && diag_source_line(p.loc_line + next, &ln) ? String(ln) : String();
}

Vec<const Plugin*> with_hook(const Vec<const Plugin*>& used, bool emit) {
    Vec<const Plugin*> v;
    for (const Plugin* p : used)
        if ((emit ? p->emit != nullptr : p->check != nullptr) && !contains(v, p)) v.push_back(p);
    sort(v, [](const Plugin* a, const Plugin* b) { return StringView(a->name) < b->name; });
    return v;
}

void run_checks(const Vec<const Plugin*>& checks, const Program& p) {
    Vec<Diags> out(checks.size());
    u64 work = 0;
    for (const Decl* d : p.decls) work += 1 + d->calls.size();
    parallel_for(iota_order(checks.size()), work * 50 * checks.size() * work_ns,
                 [&](u32 k) { out[k].plugin = checks[k], checks[k]->check(p, out[k]); });
    for (usize k = 0; k < checks.size(); ++k) {
        if (lex_options.plugin_trace)
            std::fprintf(stderr, "plugin %s: check: %zu message%s\n", checks[k]->name, out[k].messages.size(),
                         out[k].messages.size() == 1 ? "" : "s");
        report(checks[k], out[k].messages, {});
    }
}

}

usize Parser::first_collect(usize from, usize to) const {
    for (usize k = from; k < to && k < toks_.size(); ++k)
        for (const auto& [sym, at] : lx_.collect_uses)
            if (toks_[k].kind == Tok::Ident && toks_[k].sym == sym) return k;
    return to;
}

void Parser::collect_inits() {
    for (const CollectInit& ci : collect_inits_) {
        fn_ = ci.fn;
        if (!diag_errors() && const_eval_into(ci.g, ci.init, ci.g->data())) {
            ci.g->has_init = true;
            ci.g->const_agg = true;
        } else {
            ci.fn->body->list().push_back(expr_stmt(ci.init, ci.g->loc));
        }
    }
    fn_ = nullptr;
    collect_inits_.clear();
}

void Parser::collect_in_constant(usize from, usize to) {
    usize k = first_collect(from, to);
    if (k == to) return;
    String shown = "__collect";
    for (const Plugin::Plugin* pl : Plugin::all())
        for (usize i = 0; i < std::size(pl->collects) && pl->collects[i]; ++i)
            if (interner().name(toks_[k].sym) == Plugin::collect_table(pl->name, pl->collects[i]))
                shown = "__collect(" + String(pl->name) + "::" + pl->collects[i] + ")";
    diag_help("use the table at run time (it is constant-initialized: no startup cost)");
    fatal(toks_[k].loc(), "`{}` is not usable in a constant expression: its table is built after every file is "
                          "compiled", shown);
}

void Parser::run_collectors() {
    if (!Plugin::whole_program || diag_errors()) return;
    Vec<const Plugin::Plugin*> pls;
    for (const Plugin::Plugin* pl : lx_.plugins_used)
        if (pl->collect && pl->collects[0]) pls.push_back(pl);
    if (pls.empty()) return;
    sort(pls, [](const Plugin::Plugin* a, const Plugin::Plugin* b) {
        return StringView(a->name) < b->name;
    });
    if (tu_main_lines_) end_translation_unit();
    bool lang = cxx();
    if (unit_langs_) set_lang(true);
    struct Restore {
        Parser& p;
        bool lang;
        ~Restore() {
            if (p.unit_langs_) p.set_lang(lang);
        }
    } restore{*this, lang};
    Unique<Plugin::Program> view = build_view();
    Vec<Token> tk;
    auto add_tokens = [&](const Vec<Token>& part, Vec<String>& strs, SrcLoc at) {
        u32 base = u32(lx_.strings.size());
        for (String& s : strs) lx_.strings.push_back(std::move(s));
        for (Token x : part) {
            if ((x.kind == Tok::StrLit && !(x.suffix & SufUnterminated)) || x.kind == Tok::PPNumber) x.str += base;
            x.line = at.line, x.col = at.col;
            x.line_start = false;
            x.spelling = 0;
            if (x.kind == Tok::StrLit && !x.suffix && !tk.empty() && tk.back().kind == Tok::StrLit && !tk.back().suffix) {
                String merged = lx_.strings[tk.back().str] + lx_.strings[x.str];
                tk.back().str = u32(lx_.strings.size());
                lx_.strings.push_back(std::move(merged));
                continue;
            }
            tk.push_back(x);
        }
    };
    auto use_of = [&](const Plugin::Plugin* pl, StringView attr) -> const SrcLoc* {
        u32 sym = interner().intern(Plugin::collect_table(pl->name, attr));
        for (const auto& [s, l] : lx_.collect_uses)
            if (s == sym) return &l;
        return nullptr;
    };
    auto trigger = [&](const Plugin::Plugin* pl, StringView attr, const Vec<const Plugin::Decl*>& marked) {
        if (const SrcLoc* l = use_of(pl, attr)) return *l;
        if (!marked.empty())
            if (const Plugin::Attr* a = marked[0]->attr(pl->name, attr); a && a->pos)
                return SrcLoc{a->pos.loc_line, a->pos.col};
        return SrcLoc{};
    };
    for (const Plugin::Plugin* pl : pls) {
        const SrcLoc* first = nullptr;
        for (usize i = 0; i < std::size(pl->collects) && pl->collects[i] && !first; ++i)
            first = use_of(pl, pl->collects[i]);
        if (tu_main_lines_ && first) {
            Vec<Token> part;
            Vec<String> strs;
            plugin_support_tokens(pl, part, strs);
            add_tokens(part, strs, *first);
        }
        for (usize i = 0; i < std::size(pl->collects) && pl->collects[i]; ++i) {
            StringView attr = pl->collects[i];
            String table = Plugin::collect_table(pl->name, attr);
            Vec<const Plugin::Decl*> marked = view->marked(pl->name, attr);
            SrcLoc at = trigger(pl, attr, marked);
            bool internal = false;
            for (const Plugin::Decl* d : marked) {
                if (!d->is_internal) continue;
                const Plugin::Attr* a = d->attr(pl->name, attr);
                if (String ln = Plugin::source_line(d->pos); !d->is_method && d->pos.col && d->pos.col <= ln.size()) {
                    usize b = ln.rfind("]]", d->pos.col - 1);
                    b = b == String::npos ? 0 : b + 2;
                    for (usize s = ln.find("static ", b); s != String::npos && s < d->pos.col - 1; s = ln.find("static ", s + 1))
                        if (s == 0 || !is_ident_char(ln[s - 1])) {
                            diag_fix_remove(SrcLoc{d->pos.loc_line, u32(s + 1)}, 7);
                            break;
                        }
                }
                diag_help("give it external linkage: not `static`, not a namespace-scope `const` variable, not in an "
                          "unnamed namespace");
                error(SrcLoc{a->pos.loc_line, a->pos.col},
                      "`[[{}::{}]]` on `{}`, which has internal linkage: `__collect` builds its table in a "
                      "translation unit of its own, which cannot name it",
                      pl->name, String(attr), d->name);
                internal = true;
            }
            if (internal) continue;
            Plugin::Out out;
            out.plugin = pl;
            pl->collect(*view, attr, out);
            if (Plugin::report(pl, out.messages, at)) continue;
            if (!use_of(pl, attr)) {
                if (lex_options.plugin_trace)
                    std::fprintf(stderr, "plugin %s: collect %s (%zu marked): not used by `__collect`\n", pl->name,
                                 String(attr).c_str(), marked.size());
                continue;
            }
            String inits;
            for (const Plugin::Out::Piece& pc : out.pieces)
                if (pc.kind == Plugin::Out::Kind::Code) inits += pc.text;
            bool empty = inits.find_first_not_of(" \t\r\n,") == String::npos;
            String e = pl->entries[i] ? pl->entries[i] : "void";
            String code = out.decls + "\n";
            if (!empty) code += "constexpr " + e + " " + table + "_data[] = {" + inits + "\n};\n";
            code += "constexpr ::std::span<const " + e + "> " + table + (empty ? "{}" : "{" + table + "_data}") + ";\n";
            if (lex_options.plugin_trace)
                std::fprintf(stderr, "%s:%u: plugin %s: collect %s (%zu marked) -> %s", diag_where(at).c_str(), at.col,
                             pl->name, String(attr).c_str(), marked.size(), code.c_str());
            Vec<Token> part;
            Vec<String> strs;
            lex_plugin_support(code, part, strs);
            usize first = tk.size();
            add_tokens(part, strs, at);
            if (at.line && tk.size() > first)
                diag_add_expansion(SrcLoc{at.line, at.col ? at.col - 1 : 0}, at, "collect", pl->name, at);
        }
    }
    if (tk.empty()) return;
    grow_tokens(tk.size() + 1);
    usize resume = pos_;
    pos_ = append_tokens(tk, tk.back());
    collecting_ = true;
    while (!is(Tok::Eof)) top_level();
    collecting_ = false;
    pos_ = resume;
}

}
