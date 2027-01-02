// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/lexer.cpp"

namespace Ftl {

void lex_plugin_support(StringView text, Vec<Token>& toks, Vec<String>& strs) {
    LexResult tmp;
    RawLexer r(text, tmp, toks);
    r.cxx = true;
    r.spellings = false;
    r.keep_pp_numbers = false;
    r.run();
    toks.pop_back();
    strs = std::move(tmp.strings);
}

namespace {
struct LexedSupport {
    Vec<Token> toks;
    Vec<String> strs;
    Vec<Token> tables;
};
const LexedSupport* support_of(const Plugin::Plugin* pl) {
    static Mutex mu;
    static UnorderedMap<const Plugin::Plugin*, Unique<LexedSupport>> cache;
    Guard lock(mu);
    Unique<LexedSupport>& slot = cache[pl];
    if (!slot) {
        slot = std::make_unique<LexedSupport>();
        if (pl->support && *pl->support && !image_plugin_support(pl->name, pl->support, slot->toks, slot->strs))
            lex_plugin_support(pl->support, slot->toks, slot->strs);
        String tables;
        for (usize i = 0; i < std::size(pl->collects) && pl->collects[i] && pl->collect; ++i)
            tables += "extern const ::std::span<const " + String(pl->entries[i] ? pl->entries[i] : "void") + "> "
                + Plugin::collect_table(pl->name, pl->collects[i]) + ";\n";
        if (!tables.empty()) {
            Vec<String> st;
            lex_plugin_support(tables, slot->tables, st);
        }
    }
    return slot.get();
}
}

void plugin_support_tokens(const Plugin::Plugin* pl, Vec<Token>& toks, Vec<String>& strs) {
    const LexedSupport* lx = support_of(pl);
    toks.assign(lx->toks.begin(), lx->toks.end());
    strs.assign(lx->strs.begin(), lx->strs.end());
}

static Token support_token(Token x, SrcLoc at, u32 base) {
    x.line = at.line, x.col = at.col;
    x.line_start = false;
    if ((x.kind == Tok::StrLit && !(x.suffix & SufUnterminated)) || x.kind == Tok::PPNumber) x.str += base;
    if (x.spelling) x.spelling += base;
    return x;
}

void provider_support_tokens(const Plugin::Plugin* pl, SrcLoc at, LexResult& out, Vec<Token>& toks) {
    if (!pl->support || !*pl->support) return;
    const LexedSupport* lx = support_of(pl);
    u32 base = u32(out.strings.size());
    out.strings.insert(out.strings.end(), lx->strs.begin(), lx->strs.end());
    bool directive = false;
    for (Token x : lx->toks) {
        if (x.line_start) directive = x.kind == Tok::Hash;
        if (!directive) toks.push_back(support_token(x, at, base));
    }
}

static void prepend_support(LexResult& out, Vec<Token>& raw) {
    Vec<usize> starts{0};
    if (const ProgramFiles* pf = lex_options.files; pf && !pf->units.empty()) {
        starts.clear();
        for (const ProgramFiles::UnitFiles& uf : pf->units) {
            auto main = std::ranges::lower_bound(raw, uf.main_line, {}, &Token::line);
            starts.push_back(usize(main - raw.begin()));
        }
    }
    const ProgramFiles* pf = lex_options.files;
    Vec<Vec<u8>> reach;
    auto file_at = [&](u32 line) {
        return std::ranges::upper_bound(pf->first_line, line) - pf->first_line.begin() - 1;
    };
    for (usize k = 0; pf && k < pf->units.size(); ++k) {
        Vec<u8>& r = reach.emplace_back(pf->first_line.size(), 0);
        Vec<u32> work{pf->units[k].root};
        r[work.back()] = 1;
        while (!work.empty()) {
            u32 f = take_back(work);
            for (auto i = std::ranges::lower_bound(pf->includes, pf->first_line[f], {}, &Pair<u32, i32>::first);
                 i != pf->includes.end() && i->first < pf->first_line[f + 1]; ++i)
                if (i->second >= 0 && usize(i->second) + 1 < r.size() && !r[i->second])
                    r[i->second] = 1, work.push_back(u32(i->second));
        }
    }
    Vec<Pair<const Plugin::Plugin*, Vec<u8>>> later;
    if (pf && pf->share) {
        auto cxx_unit = [&](usize k) { return !lex_options.unit_langs || (*lex_options.unit_langs)[k]; };
        Vec<Vec<u8>> all;
        for (usize f = 0; f + 1 < pf->first_line.size(); ++f)
            for (usize k = 0, seen = 0; k < reach.size(); ++k)
                if (reach[k][f] && cxx_unit(k) && seen++) {
                    if (all.empty()) all = reach;
                    reach[k][f] = 0;
                }
        Vec<const Plugin::Plugin*> pls;
        if (!all.empty())
            for (const LexResult::PluginUse& pu : out.plugin_uses)
                if (pu.plugin->support && *pu.plugin->support && !contains(pls, pu.plugin))
                    pls.push_back(pu.plugin);
        for (const Plugin::Plugin* pl : pls) {
            UnorderedSet<u32> names;
            i64 depth = 0;
            for (const Token& x : support_of(pl)->toks) {
                if (x.kind == Tok::LBrace) ++depth;
                else if (x.kind == Tok::RBrace) --depth;
                else if (x.kind == Tok::Ident && depth == 0) names.insert(x.sym);
            }
            Vec<u8> in_file(pf->first_line.size(), 0);
            bool directive = false;
            usize f = 0;
            for (const Token& x : raw) {
                if (x.line_start) directive = x.kind == Tok::Hash;
                if (x.kind != Tok::Ident || !names.contains(x.sym)) continue;
                while (f + 1 < pf->first_line.size() && pf->first_line[f + 1] <= x.line) ++f;
                in_file[f] |= directive ? 2 : 1;
            }
            Vec<u8> need(reach.size(), 0);
            for (usize k = 0; k < reach.size(); ++k) {
                bool used = false, named = false;
                for (usize g = 0; g < in_file.size(); ++g) named |= (reach[k][g] && in_file[g]) || (all[k][g] && in_file[g] & 2);
                for (usize i = 0; named && !used && i < out.plugin_uses.size(); ++i)
                    used = out.plugin_uses[i].plugin == pl && all[k][file_at(out.plugin_uses[i].at.line)];
                need[k] = used && cxx_unit(k);
            }
            later.push_back({pl, std::move(need)});
        }
    }
    usize u = out.plugin_uses.size();
    Vec<u32> use_file;
    if (!reach.empty())
        for (const LexResult::PluginUse& pu : out.plugin_uses) use_file.push_back(u32(file_at(pu.at.line)));
    Vec<Pair<usize, Vec<Token>>> blocks;
    usize added = 0;
    for (usize s = starts.size(); s-- > 0;) {
        Vec<const Plugin::Plugin*> used, collected;
        SrcLoc at{};
        auto take = [&](const LexResult::PluginUse& pu) {
            at = pu.at;
            if (!contains(used, pu.plugin)) used.insert(used.begin(), pu.plugin);
            if (pu.collect) collected.push_back(pu.plugin);
        };
        if (!reach.empty()) {
            for (usize k = out.plugin_uses.size(); k-- > 0;)
                if (reach[s][use_file[k]]) take(out.plugin_uses[k]);
        } else {
            while (u > 0 && out.plugin_uses[u - 1].index >= starts[s]) take(out.plugin_uses[--u]);
        }
        for (const auto& [pl, need] : later)
            if (need[s] && !contains(used, pl)) {
                used.push_back(pl);
                if (!at.line) at.line = raw[starts[s]].line, at.col = 1;
            }
        if (pf && starts[s] < raw.size() && at.line >= pf->first_line[file_at(raw[starts[s]].line) + 1])
            at.line = raw[starts[s]].line;
        Plugin::add_uses(used);
        for (const Plugin::Plugin* pl : used)
            if (!contains(out.plugins_used, pl)) out.plugins_used.push_back(pl);
        Vec<Token> sup;
        for (const Plugin::Plugin* pl : used) {
            out.support_given.push_back({static_cast<u32>(s), pl});
            bool tables = contains(collected, pl);
            if ((!pl->support || !*pl->support) && !tables) continue;
            const LexedSupport* lx = support_of(pl);
            u32 base = u32(out.strings.size());
            out.strings.insert(out.strings.end(), lx->strs.begin(), lx->strs.end());
            for (const Token& x : lx->toks) {
                if (x.kind == Tok::Hash && x.line_start)
                    fatal(at, "the support text of plugin '{}' has a preprocessor directive (name headers in support_headers)", pl->name);
                sup.push_back(support_token(x, at, base));
            }
            if (tables)
                for (const Token& x : lx->tables) sup.push_back(support_token(x, at, 0));
        }
        if (sup.empty()) continue;
        if (!out.unit_syms.empty())
            for (const Token& x : sup)
                if (x.kind == Tok::Ident) out.unit_syms.push_back(x.sym);
        out.exc_coro_words = 0;
        static const u32 mark = static_name("__ftl_support");
        Token m{};
        m.kind = Tok::Ident, m.sym = mark, m.line = at.line, m.col = at.col;
        m.line_start = true;
        sup.insert(sup.begin(), m);
        m.line_start = false;
        sup.push_back(m);
        if (starts[s] < raw.size()) raw[starts[s]].line_start = true;
        added += sup.size();
        blocks.push_back({starts[s], std::move(sup)});
    }
    usize from = raw.size(), to = from + added;
    raw.resize(to);
    for (const auto& [place, sup] : blocks) {
        std::move_backward(raw.begin() + place, raw.begin() + from,
                           raw.begin() + to);
        to -= from - place + sup.size();
        std::copy(sup.begin(), sup.end(), raw.begin() + to);
        from = place;
    }
}

static void find_collects(LexResult& out, Vec<Token>& raw, Vec<TokenBytes>& store) {
    i64 sym = interner().find("__collect");
    if (sym < 0) return;
    if (!store.empty() && !out.unit_syms.empty() && !contains(out.unit_syms, u32(sym)))
        return;
    if (!store.empty()) {
        const Token* t = reinterpret_cast<const Token*>(store.data());
        auto named = [&](const Token& x) { return x.kind == Tok::Ident && x.sym == u32(sym); };
        if (std::none_of(t, t + store.size(), named)) return;
        raw.assign(t, t + store.size());
        store.clear();
    }
    usize w = 0, n = raw.size();
    auto attr_name = [](const Token& x) {
        return x.kind == Tok::Ident ? interner().name(x.sym) : StringView(keyword_text(x.kind));
    };
    for (usize k = 0; k < n;) {
        const Token* t = raw.data();
        const Plugin::Plugin* pl = nullptr;
        if (t[k].kind == Tok::Ident && t[k].sym == u32(sym) && k + 5 < n && t[k + 1].kind == Tok::LParen
            && t[k + 2].kind == Tok::Ident && t[k + 3].kind == Tok::ColonColon
            && (t[k + 4].kind == Tok::Ident || keyword_text(t[k + 4].kind)) && t[k + 5].kind == Tok::RParen)
            pl = Plugin::find_collect(interner().name(t[k + 2].sym), attr_name(t[k + 4]));
        if (!pl && t[k].kind == Tok::Ident && t[k].sym == u32(sym)) {
            String msg = "'__collect' takes one plugin attribute that a plugin collects, written in place: "
                         "'__collect(plugin::attr)'";
            usize e = k + 1;
            if (e < n && t[e].kind == Tok::LParen) {
                if (e + 4 < n && t[e + 1].kind == Tok::Ident && t[e + 2].kind == Tok::ColonColon
                    && (t[e + 3].kind == Tok::Ident || keyword_text(t[e + 3].kind)) && t[e + 4].kind == Tok::RParen) {
                    StringView pn = interner().name(t[e + 1].sym), an = attr_name(t[e + 3]);
                    const Plugin::Plugin* p = Plugin::find(pn);
                    if (!p) {
                        msg = "no plugin named '" + String(pn) + "' (for '__collect(" + String(pn) + "::" + String(an) + ")')";
                    } else {
                        String names;
                        for (usize i = 0; i < std::size(p->collects) && p->collect && p->collects[i]; ++i)
                            names += String(names.empty() ? "" : ", ") + "'" + p->collects[i] + "'";
                        msg = "plugin '" + String(pn) + "' does not collect '" + String(an) + "' ("
                            + (names.empty() ? String("it has no collector") : "it collects " + names) + ")";
                    }
                }
                for (int d = 0; e < n && t[e].kind != Tok::Eof; ++e) {
                    if (t[e].kind == Tok::LParen) ++d;
                    if (t[e].kind == Tok::RParen && --d == 0) break;
                }
                if (e < n && t[e].kind == Tok::RParen) ++e;
            }
            out.collect_errors.push_back({t[k].loc(), std::move(msg)});
            raw[w++] = raw[k];
            k = e;
            continue;
        }
        if (!pl) {
            raw[w++] = raw[k++];
            continue;
        }
        Token x = t[k];
        u32 table = interner().intern(Plugin::collect_table(pl->name, attr_name(t[k + 4])));
        x.sym = table;
        x.spelling = 0;
        out.plugin_uses.push_back({pl, w, x.loc(), true});
        out.collect_uses.push_back({table, x.loc()});
        raw[w++] = x;
        k += 6;
    }
    raw.resize(w);
}

static void find_plugin_attributes(LexResult& out, Vec<Token>& raw, Vec<TokenBytes>& store) {
    Vec<Pair<u32, const Plugin::Plugin*>> names;
    for (const Plugin::Plugin* pl : Plugin::all()) {
        if (!pl->derives[0] && !pl->attributes[0] && !pl->collects[0] && !pl->named_use) continue;
        if (out.scoped_plugins
            && !contains(*out.scoped_plugins, pl))
            continue;
        if (i64 sym = interner().find(pl->name); sym >= 0) names.push_back({static_cast<u32>(sym), pl});
    }
    if (names.empty()) return;
    auto plugin_of = [&](u32 sym) -> const Plugin::Plugin* {
        for (const auto& [s, pl] : names)
            if (s == sym) return pl;
        return nullptr;
    };
    if (!store.empty() && !out.unit_syms.empty() && none_of(out.unit_syms, plugin_of)) return;
    const Token* t = store.empty() ? raw.data() : reinterpret_cast<const Token*>(store.data());
    usize n = store.empty() ? raw.size() : store.size();
    usize before = out.plugin_uses.size();
    u64 named = 0;
    for (const auto& [s, pl] : names)
        if (pl->named_use) named |= u64{1} << (s & 63);
    for (usize k = 0; k + 3 < n; ++k) {
        Tok next = t[k + 1].kind;
        if (next == Tok::ColonColon) {
            if (t[k].kind == Tok::Ident && (named >> (t[k].sym & 63) & 1)
                && (k == 0 || (t[k - 1].kind != Tok::ColonColon && t[k - 1].kind != Tok::Dot && t[k - 1].kind != Tok::Arrow)))
                if (const Plugin::Plugin* pl = plugin_of(t[k].sym); pl && pl->named_use)
                    out.plugin_uses.push_back({pl, k, t[k].loc()});
            continue;
        }
        if (next != Tok::LBrack || t[k].kind != Tok::LBrack) continue;
        for (usize j = k + 2, d = 0; j + 1 < n && t[j].kind != Tok::Eof; ++j) {
            Tok kj = t[j].kind;
            if (kj == Tok::LBrack || kj == Tok::LParen) ++d;
            else if (kj == Tok::RParen || (kj == Tok::RBrack && d > 0)) --d;
            else if (kj == Tok::RBrack) break;
            else if (d == 0 && kj == Tok::Ident && t[j + 1].kind == Tok::ColonColon
                     && (t[j - 1].kind == Tok::LBrack || t[j - 1].kind == Tok::Comma))
                if (const Plugin::Plugin* pl = plugin_of(t[j].sym)) out.plugin_uses.push_back({pl, k, t[j].loc()});
        }
    }
    if (out.plugin_uses.size() == before) return;
    stable_sort(out.plugin_uses,
                     [](const LexResult::PluginUse& a, const LexResult::PluginUse& b) { return a.index < b.index; });
    if (!store.empty()) {
        raw.assign(t, t + n);
        store.clear();
    }
}

}
