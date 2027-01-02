// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/lexer.h"
#include "plugin/plugin.h"
#include "support/diag.h"

namespace Ftl {

static bool has_plugin_attribute(const Vec<Token>& t, usize from, usize to) {
    if (u32 ns = using_namespace(t, from, to)) return Plugin::find(interner().name(ns));
    for (usize k = from, d = 0; k + 1 < to; ++k) {
        d += usize(nesting(t[k].kind) > 0);
        if (closes(t[k].kind)) --d;
        if (d == 0 && t[k].kind == Tok::Ident && t[k + 1].kind == Tok::ColonColon
            && (k == from || t[k - 1].kind == Tok::Comma) && Plugin::find(interner().name(t[k].sym)))
            return true;
    }
    return false;
}

static usize split_plugin_attributes(Vec<Token>& t, usize i, usize j, Vec<Token>& kept) {
    if (using_namespace(t, i + 2, j)) {
        kept.insert(kept.end(), t.begin() + i, t.begin() + (j + 2));
        return 0;
    }
    Vec<Token> rest;
    kept.push_back(t[i]), kept.push_back(t[i + 1]);
    usize plain = kept.size();
    for (usize k = i + 2; k < j;) {
        usize e = k;
        for (int d = 0; e < j && !(d == 0 && t[e].kind == Tok::Comma); ++e) d += nesting(t[e].kind);
        bool plugin = e > k + 1 && t[k].kind == Tok::Ident && t[k + 1].kind == Tok::ColonColon
            && Plugin::find(interner().name(t[k].sym));
        Vec<Token>& to = plugin ? kept : rest;
        if (to.size() > (plugin ? plain : 0)) to.push_back(t[k - 1]);
        to.insert(to.end(), t.begin() + k, t.begin() + e);
        k = e + 1;
    }
    kept.push_back(t[j]), kept.push_back(t[j + 1]);
    if (rest.empty()) return 0;
    usize start = j + 2 - rest.size() - 4;
    t[start] = t[i], t[start + 1] = t[i + 1];
    std::copy(rest.begin(), rest.end(), t.begin() + (start + 2));
    return start;
}

static void unknown_attribute_namespaces(const Vec<Token>& t, usize from, usize to) {
    bool u = using_namespace(t, from, to);
    for (usize k = from, d = 0; k + 1 < to; ++k) {
        d += usize(nesting(t[k].kind) > 0);
        if (closes(t[k].kind)) --d;
        bool entry = u ? k == from + 1
                       : t[k].kind == Tok::Ident && t[k + 1].kind == Tok::ColonColon
                             && (k == from || t[k - 1].kind == Tok::Comma);
        if (d != 0 || !entry) continue;
        StringView ns = interner().name(t[k].sym);
        if (ns == "gnu" || ns == "__gnu__" || ns == "clang" || ns == "_Clang" || ns == "msvc" || ns == "omp"
            || ns == "riscv" || ns == "nv" || Plugin::find(ns))
            continue;
        warning(Warn::Attributes, t[k].loc(), "unknown attribute namespace `{}` (no plugin of that name): ignored",
                String(ns));
    }
}

static void plugin_attributes(LexResult& lx, usize from) {
    Vec<Token>& t = lx.tokens;
    static const u32 sym_union = interner().intern("union"), sym_mark = interner().intern("__ftl_derive"),
                     sym_final = interner().intern("final"), sym_public = interner().intern("public"),
                     sym_private = interner().intern("private"), sym_protected = interner().intern("protected"),
                     sym_support = interner().intern("__ftl_support");
    auto class_key = [&](const Token& x) {
        return x.kind == Tok::KwStruct || x.kind == Tok::KwClass || (x.kind == Tok::Ident && x.sym == sym_union);
    };
    enum class Scope : u8 { Ns, Class, Other };
    struct Open {
        Scope kind;
        u32 name;
    };
    Vec<Open> scopes;
    Vec<Token> out;
    out.reserve(t.size() + 16);
    out.insert(out.end(), t.begin(), t.begin() + from);
    usize decl_start = out.size();
    struct Pending {
        usize at;
        Vec<Token> marks;
    };
    Vec<Pending> pending;
    Vec<Pair<usize, Array<Token, 2>>> class_marks;
    auto marker = [&](SrcLoc at, usize n) {
        Token m{};
        m.kind = Tok::Ident;
        m.sym = sym_mark;
        m.line = at.line, m.col = at.col;
        Token v = m;
        v.kind = Tok::IntLit;
        v.ival = i64(n);
        return Array<Token, 2>{m, v};
    };
    auto classify = [&]() -> Open {
        usize k = out.size() - 1;
        if (k == 0) return {Scope::Other, 0};
        for (usize j = k; j-- > decl_start;) {
            const Token& x = out[j];
            if (x.kind == Tok::KwNamespace || (x.kind == Tok::StrLit && j > 0 && out[j - 1].kind == Tok::KwExtern))
                return {Scope::Ns, 0};
            if (x.kind == Tok::LParen || x.kind == Tok::Assign || x.kind == Tok::RParen) return {Scope::Other, 0};
            if (class_key(x) || x.kind == Tok::KwEnum) {
                if (x.kind == Tok::KwEnum || (j > 0 && out[j - 1].kind == Tok::KwEnum)) return {Scope::Other, 0};
                u32 name = j + 1 < k && out[j + 1].kind == Tok::Ident ? out[j + 1].sym : 0;
                return {Scope::Class, name};
            }
        }
        return {Scope::Other, 0};
    };
    auto in_class = [&]() { return !scopes.empty() && scopes.back().kind == Scope::Class; };
    auto in_block = [&]() {
        for (const Open& o : scopes)
            if (o.kind == Scope::Other) return true;
        return false;
    };
    auto decl_end = [&](usize k, bool fn) {
        for (int d = 0; k < t.size() && t[k].kind != Tok::Eof; ++k) {
            Tok x = t[k].kind;
            if (x == Tok::Semi && d == 0) return k + 1;
            if (opens(x)) ++d;
            if (closes(x) && --d < 0) return k;
            if (closes(x) && d == 0 && x == Tok::RBrace) {
                if (fn || t[k + 1].kind == Tok::Semi) return k + (fn ? 1 : 2);
                usize o = k;
                for (int e = 0; o-- > 0;) {
                    if (t[o].kind == Tok::RBrace) ++e;
                    if (t[o].kind == Tok::LBrace && e-- == 0) break;
                }
                Tok before = o > 0 ? t[o - 1].kind : Tok::Eof;
                if (before != Tok::Assign && before != Tok::Ident && before != Tok::Comma) return k + 1;
            }
        }
        return k;
    };
    usize rec = 0, host = 0;
    for (usize i = from; i < t.size();) {
        for (usize p = 0; p < pending.size();)
            if (pending[p].at == i) {
                out.insert(out.end(), pending[p].marks.begin(), pending[p].marks.end());
                pending.erase(pending.begin() + p);
            } else {
                ++p;
            }
        for (; rec < lx.attrs.size() && lx.attrs[rec].at <= i; ++rec) lx.attrs[rec].at = u32(out.size());
        for (; host < lx.host_attrs.size() && lx.host_attrs[host].at <= i; ++host) lx.host_attrs[host].at = u32(out.size());
        const Token& x = t[i];
        if (x.kind == Tok::LBrace) {
            out.push_back(x);
            ++i;
            scopes.push_back(classify());
            decl_start = out.size();
            continue;
        }
        if (x.kind == Tok::RBrace) {
            out.push_back(x);
            ++i;
            bool cls = !scopes.empty() && scopes.back().kind == Scope::Class;
            if (!scopes.empty()) scopes.pop_back();
            if (cls && !in_class() && !class_marks.empty()) {
                usize at = i;
                for (int d = 0; at < t.size() && t[at].kind != Tok::Eof && (d > 0 || t[at].kind != Tok::Semi); ++at)
                    if ((d += opens(t[at].kind) - closes(t[at].kind)) < 0) break;
                at += at < t.size() && t[at].kind == Tok::Semi;
                stable_sort(class_marks,
                                 [](const auto& a, const auto& b) { return a.first < b.first; });
                Vec<Token> marks;
                for (const auto& [end, m] : class_marks) marks.insert(marks.end(), m.begin(), m.end());
                bool merged = false;
                for (Pending& p : pending)
                    if (p.at == at) p.marks.insert(p.marks.begin(), marks.begin(), marks.end()), merged = true;
                if (!merged) pending.push_back({at, marks});
                class_marks.clear();
            }
            if (cls) continue;
            decl_start = out.size();
            continue;
        }
        if (x.kind == Tok::Semi || (x.kind == Tok::Ident && x.sym == sym_support)
            || (x.kind == Tok::Colon && in_class() && !out.empty()
                                    && out.back().kind == Tok::Ident
                                    && (out.back().sym == sym_public || out.back().sym == sym_private
                                        || out.back().sym == sym_protected))) {
            out.push_back(x);
            ++i;
            decl_start = out.size();
            continue;
        }
        if (!(x.kind == Tok::LBrack && i + 1 < t.size() && t[i + 1].kind == Tok::LBrack)) {
            out.push_back(x);
            ++i;
            continue;
        }
        usize j = i + 2;
        for (int d = 0; j + 1 < t.size() && !(d == 0 && t[j].kind == Tok::RBrack && t[j + 1].kind == Tok::RBrack);
             ++j)
            d += nesting(t[j].kind);
        if (j + 1 >= t.size() || !has_plugin_attribute(t, i + 2, j)) {
            out.push_back(x);
            ++i;
            continue;
        }
        if (u32 ns = using_namespace(t, i + 2, j)) {
            error(t[i + 3].loc(), "plugin attributes take no `using` prefix: write `[[{}::...]]`",
                  String(interner().name(ns)));
            i = j + 2;
            continue;
        }
        SrcLoc open_at = t[i].loc(), close_at = t[j + 1].loc();
        usize next = j + 2;
        const Token* prev = out.size() > decl_start ? &out.back() : nullptr;
        bool head = prev && (class_key(*prev) || prev->kind == Tok::KwEnum);
        usize key_at = 0;
        if (prev && !head && prev->kind == Tok::Ident && out.size() >= decl_start + 2) {
            usize k = out.size() - 2;
            if (prev->sym == sym_final && k > decl_start) --k;
            if (class_key(out[k]) || out[k].kind == Tok::KwEnum) key_at = k + 1;
        }
        usize after = next;
        while (after + 1 < t.size() && t[after].kind == Tok::LBrack && t[after + 1].kind == Tok::LBrack) {
            for (int d = 0; after < t.size(); ++after) {
                d += nesting(t[after].kind);
                if (d == 0) break;
            }
            ++after;
        }
        bool before_key = !head && !key_at && after < t.size()
            && (class_key(t[after]) || t[after].kind == Tok::KwEnum);
        bool templ = decl_start < out.size() && out[decl_start].kind == Tok::KwTemplate;
        bool error_shown = false;
        auto misplaced = [&](SrcLoc key, const char* key_text) {
            String list = diag_source_text(open_at, close_at);
            if (!list.empty()) {
                diag_help("write it after `{}`", key_text);
                diag_fix_remove(open_at, u32(list.size()) + 1);
                diag_fix_insert_after(key, (" " + list).c_str());
            }
            error(open_at, "a plugin attribute on {} goes between `{}` and the name", key_text[0] == 'e' ? "an enum" : "a class",
                  key_text);
            error_shown = true;
        };
        if (key_at) {
            const Token& key = out[key_at - 1];
            const char* kt = key.kind == Tok::KwEnum ? "enum" : key.kind == Tok::KwClass ? "class"
                : key.kind == Tok::KwStruct ? "struct" : "union";
            if (key_at >= 2 && out[key_at - 2].kind == Tok::KwEnum) kt = key.kind == Tok::KwClass ? "enum class" : "enum struct";
            misplaced(key.loc(), kt);
        } else if (before_key) {
            const Token& key = t[after];
            usize ke = after;
            const char* kt = key.kind == Tok::KwEnum ? "enum" : key.kind == Tok::KwClass ? "class"
                : key.kind == Tok::KwStruct ? "struct" : "union";
            if (key.kind == Tok::KwEnum && (t[after + 1].kind == Tok::KwClass || t[after + 1].kind == Tok::KwStruct))
                ke = after + 1, kt = t[after + 1].kind == Tok::KwClass ? "enum class" : "enum struct";
            misplaced(t[ke].loc(), kt);
        }
        for (usize k = i + 2, d = 0; k < j; ++k) {
            if (opens(t[k].kind)) ++d;
            if (closes(t[k].kind)) --d;
            if (d != 0 || t[k].kind != Tok::Ident || t[k + 1].kind != Tok::ColonColon
                || (k != i + 2 && t[k - 1].kind != Tok::Comma))
                continue;
            const Plugin::Plugin* pl = Plugin::find(interner().name(t[k].sym));
            if (!pl) continue;
            SrcLoc at = t[k].loc();
            const char* kw = k + 2 < j ? keyword_text(t[k + 2].kind) : nullptr;
            if (k + 2 >= j || (t[k + 2].kind != Tok::Ident && !kw)) {
                error(at, "expected an attribute name after `{}::`", pl->name);
                continue;
            }
            u32 name = kw ? interner().intern(kw) : t[k + 2].sym;
            LexResult::PluginAttr pa{pl, name, 0, 0, false, false, at, {}, {}, {}};
            usize e = k + 3;
            if (e < j && t[e].kind == Tok::LParen) {
                for (int dd = 0; e < j; ++e) {
                    if (opens(t[e].kind)) ++dd;
                    if (closes(t[e].kind) && --dd == 0) break;
                    if (dd > 1 || (dd == 1 && t[e].kind != Tok::LParen)) pa.args.push_back(t[e]);
                }
            }
            k = e;
            bool known = false;
            String names;
            for (const auto* list : {&pl->derives, &pl->attributes, &pl->collects})
                for (const char* dn : *list)
                    if (dn) {
                        known |= interner().name(name) == dn;
                        names += String(names.empty() ? "" : ", ") + "`" + dn + "`";
                    }
            if (!known) {
                if (!names.empty()) diag_help("plugin `{}` has: {}", pl->name, names);
                error(at, "plugin `{}` has no attribute `{}`", pl->name, String(interner().name(name)));
                continue;
            }
            if (error_shown) continue;
            if (templ) {
                error(at, "plugin attribute `{}::{}` on a template is not supported by FTLC yet", pl->name,
                      String(interner().name(name)));
                continue;
            }
            if (in_block()) {
                error(at, "plugin attribute `{}::{}` on a declaration in a function body is not supported by FTLC yet",
                      pl->name, String(interner().name(name)));
                continue;
            }
            usize end = 0;
            if (head) {
                usize n = after;
                bool is_enum = prev->kind == Tok::KwEnum || (out.size() >= 2 && out[out.size() - 2].kind == Tok::KwEnum);
                pa.kind = u8(is_enum ? Plugin::Decl::Kind::Enum : Plugin::Decl::Kind::Class);
                if (n < t.size() && t[n].kind == Tok::Ident) pa.target = t[n].sym, pa.target_at = t[n].loc();
                usize b = n;
                while (b < t.size() && t[b].kind != Tok::LBrace && t[b].kind != Tok::Semi && t[b].kind != Tok::Eof) ++b;
                if (!pa.target || b >= t.size() || t[b].kind != Tok::LBrace) {
                    error(at, "plugin attribute `{}::{}` needs the {}'s definition", pl->name,
                          String(interner().name(name)), is_enum ? "enum" : "class");
                    continue;
                }
                end = decl_end(b, false);
            } else {
                pa.kind = u8(Plugin::Decl::Kind::Function);
                usize n = after, last_ident = 0;
                for (int dd = 0; n < t.size() && t[n].kind != Tok::Eof; ++n) {
                    Tok y = t[n].kind;
                    if (dd == 0 && (y == Tok::LParen || y == Tok::Assign || y == Tok::LBrace || y == Tok::Semi
                                    || y == Tok::LBrack || y == Tok::Comma || y == Tok::Colon)) {
                        if (y != Tok::LParen) pa.kind = u8(Plugin::Decl::Kind::Variable);
                        break;
                    }
                    dd += angle_nesting(y);
                    if (y == Tok::Ident) last_ident = n;
                }
                if (!last_ident) {
                    error(at, "plugin attribute `{}::{}` must be on a class, enum, function or variable", pl->name,
                          String(interner().name(name)));
                    continue;
                }
                pa.target = t[last_ident].sym, pa.target_at = t[last_ident].loc();
                pa.dtor = t[last_ident - 1].kind == Tok::Tilde;
                end = decl_end(after, pa.kind == u8(Plugin::Decl::Kind::Function));
                for (; n + 1 < min(end, t.size()); ++n) pa.deleted |= t[n].kind == Tok::Assign && t[n + 1].sym == S_delete;
            }
            for (const Open& o : scopes)
                if (o.kind == Scope::Class) pa.outer.push_back(o.name);
            usize n = lx.plugin_attrs.size();
            lx.plugin_attrs.push_back(std::move(pa));
            auto m = marker(at, n);
            if (in_class()) {
                class_marks.push_back({end, m});
            } else {
                bool merged = false;
                for (Pending& p : pending)
                    if (p.at == end) p.marks.insert(p.marks.end(), m.begin(), m.end()), merged = true;
                if (!merged) pending.push_back({end, {m.begin(), m.end()}});
            }
        }
        i = next;
        if (next < t.size() && x.line_start) t[next].line_start = true;
    }
    for (const Pending& p : pending)
        out.insert(!out.empty() && out.back().kind == Tok::Eof ? out.end() - 1 : out.end(), p.marks.begin(),
                   p.marks.end());
    for (; rec < lx.attrs.size(); ++rec) lx.attrs[rec].at = u32(out.size());
    for (; host < lx.host_attrs.size(); ++host) lx.host_attrs[host].at = u32(out.size());
    t = std::move(out);
}

}
