// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/preprocess.cpp"

namespace Ftl {

static String widen_narrow_literal(StringView s) {
    String r;
    for (usize k = 0; k < s.size();) {
        u8 b = u8(s[k]);
        usize n = b >= 0xc2 && b <= 0xdf ? 2 : b >= 0xe0 && b <= 0xef ? 3 : b >= 0xf0 && b <= 0xf4 ? 4 : 1;
        bool seq = n > 1 && k + n <= s.size();
        for (usize m = 1; seq && m < n; ++m) seq = (u8(s[k + m]) & 0xc0) == 0x80;
        if (!seq && b >= 0x80) {
            put_utf8(r, b);
            ++k;
            continue;
        }
        usize len = seq ? n : 1;
        r += s.substr(k, len);
        k += len;
    }
    return r;
}

static void report_literal(LexResult& out, const Token& t) {
    LexResult::Lit& lit = out.lits[t.str];
    if (lit.reported) return;
    lit.reported = true;
    for (usize i = 0; i < lit.messages.size(); ++i) {
        const LexResult::LitMessage& m = lit.messages[i];
        if (m.severity != u8(Plugin::Severity::Error)) continue;
        if (!diag_quiet()) {
            if (m.len) diag_span(m.at, m.len);
            for (usize k = i + 1;
                 k < lit.messages.size() && lit.messages[k].severity == u8(Plugin::Severity::Note); ++k)
                diag_note_at(lit.messages[k].at, "{}", lit.messages[k].text);
        }
        fatal(m.at, "{}", m.text);
    }
    if (lit.messages.empty() || !lit.plugin || !Plugin::warnings_on(lit.plugin)) return;
    Diagnostic g;
    bool have = false;
    auto flush = [&] {
        if (have) diag_report(std::move(g));
        g = Diagnostic{};
        have = false;
    };
    for (const LexResult::LitMessage& m : lit.messages) {
        if (m.severity == u8(Plugin::Severity::Note)) {
            if (have) {
                g.notes.push_back({DiagNote::Plain, m.at, m.text, {}});
                continue;
            }
        }
        flush();
        g.loc = m.at;
        g.message = m.text;
        g.flag = Plugin::warning_flag(lit.plugin);
        g.severity = DiagSeverity::Warning;
        have = true;
    }
    flush();
}

static constexpr Array<bool, 256> finish_kinds = [] {
    Array<bool, 256> a{};
    a[u8(Tok::Ident)] = true;
    for (Tok k : finish_checked) a[u8(k)] = true;
    return a;
}();

static bool plain_int_literal(StringView sp, Token& t) {
    usize i = 0, n = sp.size();
    u32 base = 10;
    if (n > 2 && sp[0] == '0' && (sp[1] == 'x' || sp[1] == 'X')) base = 16, i = 2;
    else if (n > 2 && sp[0] == '0' && (sp[1] == 'b' || sp[1] == 'B')) base = 2, i = 2;
    else if (n > 1 && sp[0] == '0' && (std::isdigit(u8(sp[1])) || sp[1] == '\'')) base = 8, i = 1;
    usize first = i;
    u64 v = 0;
    u32 digits = 0;
    for (; i < n; ++i) {
        char c = sp[i];
        if (c == '\'' && i > first) continue;
        u32 d = c >= '0' && c <= '9' ? u32(c - '0')
            : (c | 32) >= 'a' && (c | 32) <= 'f' && base == 16 ? u32((c | 32) - 'a' + 10)
                                                              : 99;
        if (d >= base) break;
        v = v * base + d, ++digits;
    }
    if (digits == 0 || sp[i - 1] == '\'' || (base == 8 && digits > 20) || (base == 10 && digits > 19)) return false;
    if (i < n && std::isdigit(u8(sp[i]))) return false;
    u8 suffix = base != 10 ? SufRadix : 0;
    if (n - i > 1 && !int_suffix_ok(sp.substr(i), false)) return false;
    for (; i < n; ++i) {
        char c = sp[i] | 32;
        if (c == 'u') suffix |= SufUnsigned;
        else if (c == 'l') suffix |= (suffix & SufLong) ? SufLong | SufLongLong : SufLong;
        else return false;
    }
    t.kind = Tok::IntLit;
    t.ival = i64(v);
    t.suffix = suffix;
    return true;
}

static void finish_tokens(
    Vec<Token>& toks, LexResult& out, usize base, bool check_bad, const Pair<const u32*, usize>* marks = nullptr
) {
    static const u32 sym_pragma = static_name("_Pragma");
    usize w = base, r = base;
    bool spill = false;
    Vec<Token> res;
    UnorderedMap<u32, Pair<u32, u32>> relexed;
    Vec<Token> relexed_toks;
    const Token* bad = nullptr;
    Token bad_tok{};
    u32 merged_str = ~u32{0};
    u8 pack = 0;
    Vec<Pair<u8, String>> pack_stack;
    bool pack_unit_ended = false;
    static const u32 sym_tu_end = static_name("__ftl_tu_end");
#if FTLC_CUDA
    Vec<usize> unit_ends;
    if (lex_options.unit_langs)
        for (usize k = base; k < toks.size(); ++k)
            if (toks[k].kind == Tok::Ident && toks[k].sym == sym_tu_end) unit_ends.push_back(k);
#endif
    auto read_rank = [&](usize at) {
        const ProgramFiles* pf = lex_options.files;
        if (!pf || pf->out_at.empty()) return ~u32{0};
        return u32(std::upper_bound(pf->out_at.begin(), pf->out_at.end(), at) - pf->out_at.begin() - 1);
    };
    Vec<String> target_stack;
    String target_now;
    usize target_seen = w;
    auto target_pragma = [&](StringView word, StringView args) {
        usize out_size = spill ? w + res.size() : w;
        for (usize k = target_seen; k < out_size && (!target_now.empty() || !target_stack.empty()); ++k) {
            const Token& x = k < w ? toks[k] : res[k - w];
            if (x.kind == Tok::Ident && x.sym == sym_tu_end) target_now.clear(), target_stack.clear();
        }
        target_seen = out_size;
        String was = target_now;
        if (word == "push_options") target_stack.push_back(target_now);
        else if (word == "pop_options" && !target_stack.empty()) target_now = target_stack.back(), target_stack.pop_back();
        else if (word == "reset_options") target_now.clear();
        for (usize q = args.find('"'); word == "target" && q != StringView::npos; q = args.find('"', q + 1)) {
            usize e = args.find('"', q + 1);
            if (e == StringView::npos) break;
            String item(args.substr(q + 1, e - q - 1));
            if (target_now != item && !target_now.ends_with("," + item))
                target_now += (target_now.empty() ? "" : ",") + item;
            q = e;
        }
        if (target_now == was) return;
        u32 at = u32(spill ? w + res.size() : w);
        if (!out.pragma_targets.empty() && out.pragma_targets.back().first == at) out.pragma_targets.back().second = target_now;
        else out.pragma_targets.push_back({at, target_now});
    };
    auto last = [&]() -> Token* {
        if (spill && !res.empty()) return &res.back();
        return w > base ? &toks[w - 1] : nullptr;
    };
    auto put = [&](const Token& x) {
        if (check_bad && !bad && (x.kind == Tok::CharLit || x.kind == Tok::StrLit) && (x.suffix & SufUnterminated))
            bad_tok = x, bad = &bad_tok;
        if (x.kind == Tok::KwTemplate && lex_options.cxx
            && !(lex_options.unit_langs && r + 1 < toks.size() && toks[r + 1].kind != Tok::Ident)) {
            Token* l = last();
            if (l && (l->kind == Tok::ColonColon || l->kind == Tok::Dot || l->kind == Tok::Arrow)) {
                l->suffix |= SufTemplateNext;
                return;
            }
        }
        if (x.kind == Tok::StrLit) {
            Token* l = last();
            if (l && l->kind == Tok::Ident && lex_options.cxx && interner().name(l->sym).starts_with("operator\"\"")) {
                Token* l2 = spill && res.size() >= 2 ? &res[res.size() - 2]
                    : spill && res.size() == 1 && w > base ? &toks[w - 1]
                    : !spill && w > base + 1           ? &toks[w - 2]
                                                       : nullptr;
                if (l2 && l2->kind == Tok::StrLit) {
                    if (r + 1 < toks.size() && toks[r + 1].kind == Tok::Ident && toks[r + 1].sym == l->sym) ++r;
                    l = l2;
                }
            }
            if (l && l->kind == Tok::StrLit) {
                if (l->str != merged_str) {
                    usize n = out.strings[l->str].size();
                    for (usize k = r; k < toks.size() && toks[k].kind == Tok::StrLit; ++k)
                        n += out.strings[toks[k].str].size();
                    String merged;
                    merged.reserve(n);
                    merged += out.strings[l->str];
                    l->str = merged_str = u32(out.strings.size());
                    out.strings.push_back(std::move(merged));
                }
                bool wide = l->suffix & SufWide, wide_x = x.suffix & SufWide;
                if (wide_x && !wide) out.strings[merged_str] = widen_narrow_literal(out.strings[merged_str]);
                if (wide && !wide_x && x.spelling) {
                    String sp = String(l->suffix & SufChar16 ? "u" : l->suffix & SufChar32 ? "U" : "L")
                        + out.strings[x.spelling - 1];
                    Vec<Token> tk;
                    RawLexer rl(StringView(sp), out, tk);
                    rl.run();
                    out.strings[merged_str] += out.strings[tk.empty() ? x.str : tk[0].str];
                } else if (wide && !wide_x) {
                    out.strings[merged_str] += widen_narrow_literal(out.strings[x.str]);
                } else {
                    out.strings[merged_str] += out.strings[x.str];
                }
                l->suffix |= x.suffix & (SufWide | SufChar16 | SufChar32 | u8(SufStr8) | u8(SufUnevalEscape));
                return;
            }
        }
        if (!spill && w <= r) {
            toks[w++] = x;
            return;
        }
        spill = true;
        res.push_back(x);
    };
    auto passes = [](const Token& t) {
        return !finish_kinds[u8(t.kind)] || (t.kind == Tok::Ident && t.sym != sym_pragma);
    };
#ifdef FTL_CHECKED
    for (usize k = r, m = 0; marks && k < toks.size(); ++k) {
        bool marked = m < marks->second && marks->first[m] == k;
        m += marked;
        if (!marked && !passes(toks[k])) fatal(toks[k].loc(), "internal: finish_tokens is not told of a token");
    }
#endif
    usize next_mark = 0;
    auto next_check = [&](usize e, usize n) {
        if (marks) {
            while (next_mark < marks->second && marks->first[next_mark] < e) ++next_mark;
            return next_mark < marks->second ? usize(marks->first[next_mark]) : n;
        }
        while (e < n && passes(toks[e])) ++e;
        return e;
    };
    for (; r < toks.size(); ++r) {
        Tok k = toks[r].kind;
        if (passes(toks[r])) {
            if (spill) {
                res.push_back(toks[r]);
            } else {
                usize e = next_check(r + 1, toks.size());
                if (w != r) std::memmove(&toks[w], &toks[r], (e - r) * sizeof(Token));
                w += e - r;
                r = e - 1;
            }
            continue;
        }
        if (k == Tok::PluginLit) {
            if (toks[r].line_start && r + 1 < toks.size()) toks[r + 1].line_start = true;
            report_literal(out, toks[r]);
            continue;
        }
        if (k == Tok::Ident) {
            if (toks[r].sym == sym_pragma && r + 3 < toks.size() && toks[r + 1].kind == Tok::LParen
                && toks[r + 2].kind == Tok::StrLit && toks[r + 3].kind == Tok::RParen) {
                if (toks[r].line_start && r + 4 < toks.size()) toks[r + 4].line_start = true;
                if (out.strings[toks[r + 2].str].starts_with("pack")) {
                    if (exchange(pack_unit_ended, false)) pack = 0, pack_stack.clear();
                    StringView s(out.strings[toks[r + 2].str]);
                    usize p = 4;
                    while (p < s.size() && (s[p] == ' ' || s[p] == '(')) ++p;
                    int op = 0;
                    if (p >= s.size() || s[p] == ')') pack = 0;
                    while (p < s.size() && s[p] != ')') {
                        usize e = p;
                        while (e < s.size() && s[e] != ',' && s[e] != ')' && s[e] != ' ') ++e;
                        StringView a = s.substr(p, e - p);
                        bool first = op == 0;
                        op = op ? op : a == "push" ? 1 : a == "pop" ? 2 : 3;
                        if (first && op == 1) pack_stack.push_back({pack, ""});
                        else if (first && op == 2) {
                            if (!pack_stack.empty()) pack = pack_stack.back().first, pack_stack.pop_back();
                        } else if (!a.empty() && is_digit(a[0])) {
                            pack = u8(std::strtoul(String(a).c_str(), nullptr, 0));
                        } else if (op == 1 && !a.empty()) {
                            pack_stack.back().second = String(a);
                        } else if (op == 2 && !a.empty()) {
                            usize n = pack_stack.size();
                            while (n > 0 && pack_stack[n - 1].second != a) --n;
                            if (n > 0) pack = pack_stack[n - 1].first, pack_stack.resize(n - 1);
                        }
                        p = e;
                        while (p < s.size() && (s[p] == ',' || s[p] == ' ')) ++p;
                    }
                    for (usize k = r + 4; k < toks.size(); ++k) {
                        const Token& x = toks[k];
                        if (x.kind == Tok::Ident && x.sym == sym_pragma && k + 2 < toks.size()
                            && toks[k + 2].kind == Tok::StrLit && out.strings[toks[k + 2].str].starts_with("pack"))
                            break;
                        if (x.kind == Tok::Ident && x.sym == sym_tu_end) {
                            pack_unit_ended = true;
                            break;
                        }
                        if (x.kind == Tok::KwStruct || x.kind == Tok::KwClass
                            || (x.kind == Tok::Ident && x.sym == S_union))
                            toks[k].suffix = pack;
                    }
                }
                StringView p = out.strings[toks[r + 2].str];
                if (check_bad && (p.starts_with("GCC diagnostic") || p.starts_with("clang diagnostic")))
                    diag_pragma(toks[r].loc(), p, read_rank(r));
                if (p.starts_with("GCC ")) p.remove_prefix(4);
                if (check_bad && p.size() != out.strings[toks[r + 2].str].size()) {
                    usize word = 0;
                    while (word < p.size() && (std::isalnum(u8(p[word])) || p[word] == '_')) ++word;
                    if (is_target_pragma(p.substr(0, word))) target_pragma(p.substr(0, word), p.substr(word));
                }
#if FTLC_CUDA
                if ((p.starts_with("unroll ") || (Cuda::on() && p.starts_with("unroll("))) && r + 4 < toks.size()
#else
                if (p.starts_with("unroll ") && r + 4 < toks.size()
#endif
                    && (toks[r + 4].kind == Tok::KwFor || toks[r + 4].kind == Tok::KwWhile
                        || toks[r + 4].kind == Tok::KwDo)) {
#if FTLC_CUDA
                    if (Cuda::on() && p.substr(6).find_first_not_of(" 0123456789") != StringView::npos) {
                        put(toks[r]);
                        continue;
                    }
#endif
                    u32 n = 0;
                    for (char c : p.substr(7))
                        n = c >= '0' && c <= '9' && n < 255 ? n * 10 + u32(c - '0') : n;
                    toks[r + 4].suffix = u8(min(n, u32{255}));
                }
                r += 3;
                continue;
            }
            put(toks[r]);
            continue;
        }
        if (k != Tok::PPNumber) {
            put(toks[r]);
            continue;
        }
        Token at = toks[r];
        if (Token t{}; plain_int_literal(out.strings[at.str], t)) {
            t.line = at.line, t.col = at.col, t.line_start = at.line_start;
            put(t);
            continue;
        }
        auto it = relexed.find(at.str);
        if (it == relexed.end()) {
            String spelling = out.strings[at.str];
            StringView sv(spelling);
            Vec<Token> tk;
            RawLexer rl(sv, out, tk);
#if FTLC_CUDA
            if (const Vec<u8>* langs = lex_options.unit_langs)
                rl.cxx = (*langs)[min(usize(std::ranges::lower_bound(unit_ends, r) - unit_ends.begin()), langs->size() - 1)];
#endif
            rl.relex_number(at.loc(), sv);
            u32 b = u32(relexed_toks.size());
            if (tk.size() >= 2 && (tk[0].kind == Tok::IntLit || tk[0].kind == Tok::FloatLit) && !tk[0].spelling
                && tk[1].kind == Tok::Ident) {
                StringView sfx = interner().name(tk[1].sym);
                if (sfx.starts_with("operator\"\"") && sv.ends_with(sfx.substr(10))) {
                    tk[0].spelling = u32(out.strings.size()) + 1;
                    out.strings.emplace_back(sv.substr(0, sv.size() - (sfx.size() - 10)));
                }
            }
            for (const Token& t : tk) {
                if (t.kind == Tok::Eof) break;
                if (t.kind == Tok::Ident && !interner().name(t.sym).starts_with("operator\"\""))
                    fatal(at.loc(), "invalid suffix on numeric literal '{}'", spelling);
                if (t.kind == Tok::Ident) out.pasted_syms.push_back(t.sym);
                relexed_toks.push_back(t);
            }
            it = relexed.emplace(at.str, Pair<u32, u32>{b, u32(relexed_toks.size()) - b}).first;
        }
        for (u32 j = 0; j < it->second.second; ++j) {
            Token t = relexed_toks[it->second.first + j];
            t.line = at.line;
            t.col = at.col;
            t.line_start = at.line_start && j == 0;
            put(t);
        }
    }
    if (bad) [[unlikely]] {
        const char* m = bad->kind == Tok::CharLit ? "unterminated character literal" : "unterminated string literal";
        if (bad->kind == Tok::CharLit && bad->spelling) {
            StringView s = out.strings[bad->spelling - 1];
            usize points = 0;
            for (char c : s.substr(s.find('\''))) points += (u8(c) & 0xc0) != 0x80;
            m = s.ends_with("''")  ? "empty character constant"
                : s.contains('\\') ? "invalid character literal"
                : points == 3      ? "character not encodable in a single code unit"
                                   : "multi-character literal cannot have an encoding prefix";
        }
        fatal(bad->loc(), "{}", m);
    }
    toks.resize(w);
    toks.insert(toks.end(), res.begin(), res.end());
}

static const char* splice_before(const char* nl, const char* lo) {
    const char* bs = nl;
    if (bs > lo && bs[-1] == '\r') --bs;
    while (bs > lo && (bs[-1] == ' ' || bs[-1] == '\t')) --bs;
    return bs > lo && bs[-1] == '\\' ? bs - 1 : nullptr;
}

static Vec<const char*> chunk_starts(const char* b, const char* e, usize size, Vec<const char*>& lines) {
    Vec<const char*> r{b};
    lines.assign(1, b);
    auto token_start = [](char c) { return is_id_start(c) || c == '#' || c == '}' || c == '"'; };
    const char* scanned = b;
    int unclosed = 0;
    auto raw_end_after = [&](const char* at) -> const char* {
        while (lex_options.cxx && scanned < at && unclosed < 8) {
            const char* q = static_cast<const char*>(memmem(scanned, usize(at - scanned), "R\"", 2));
            if (!q) break;
            scanned = q + 2;
            const char* open = Lit::raw_string_open(b, q + 1, e);
            const char* past = open ? Lit::raw_string_close(q + 1, open, e) : nullptr;
            unclosed += open && !past;
            if (past) scanned = past;
            if (past && past > at) return past;
        }
        scanned = max(scanned, at);
        return nullptr;
    };
    for (const char* t = b + size; t < e;) {
        const char* nl = static_cast<const char*>(std::memchr(t, '\n', usize(e - t)));
        if (!nl || nl + 1 >= e) break;
        const char* l = nl + 1;
        t = l;
        if (splice_before(nl, b)) continue;
        while (t < e && (*t == ' ' || *t == '\t')) ++t;
        if (t >= e || !token_start(*t)) continue;
        if (const char* past = raw_end_after(l)) {
            t = past;
            continue;
        }
        r.push_back(t);
        lines.push_back(l);
        t += size;
    }
    return r;
}

struct TokenBytes {
    alignas(Token) unsigned char b[sizeof(Token)];
    TokenBytes() {}
};
static bool lex_chunked(
    const char* b, const char* e, LexResult& out, Vec<Token>& raw, Vec<TokenBytes>& store,
    bool* needs, bool quit_at_splice, u32 line0
) {
    u64 min_work = min_parallel_work();
    usize size = usize(e - b), chunk_size = 2048;
    if (min_work) {
        if (size < (usize{256} << 10) || jobs() <= 1) return false;
        chunk_size = usize{128} << 10;
    }
    Vec<const char*> lines;
    Vec<const char*> starts = chunk_starts(b, e, chunk_size, lines);
    usize n = starts.size();
    if (n < 2) return false;
    Vec<const char*> stops(starts.begin() + 1, starts.end()), stop_lines(lines.begin() + 1, lines.end());
    stops.push_back(e);
    stop_lines.push_back(e);
    struct Chunk {
        ChunkLex cx;
        LexResult lr;
        Vec<Token> toks;
        Vec<u32> syms;
        usize tok_at = 0, str_at = 0;
        u32 line_base = 1;
        bool needs = false;
    };
    Vec<u32> first_lines(n, 1);
    first_lines[0] = line0;
    if (lex_options.files) {
        Vec<u32> breaks(n, 0);
        parallel_for(iota_order(n - 1), size / 64 * work_ns,
                     [&](u32 i) { breaks[i + 1] = u32(std::count(lines[i], lines[i + 1], '\n')); });
        for (usize i = 1; i < n; ++i) first_lines[i] = first_lines[i - 1] + breaks[i];
    }
    Vec<Unique<Chunk>> made;
    Vec<Chunk*> at(n, nullptr);
    Vec<Vec<String>> strs(n);
    Vec<usize> str_at(n, 0);
    Vec<u8> done(n, 0);
    Vec<Chunk*> free, ready, late;
    Mutex mu;
    bool committing = false, finished = false, ended = false;
    usize next_chunk = 0, frontier = 0;
    Vec<u32> used;
    usize ntok = 0, nstr = out.strings.size(), redo = ~usize{0};
    const usize syms_base = out.unit_syms.size();
    u32 line = line0;
    const usize room = size / 3 + 64;
    store.resize(room);
    Token* dst = reinterpret_cast<Token*>(store.data());
    auto lex_one = [&](Chunk& c, usize i) {
        c.cx.stops = &stops;
        c.cx.stop_lines = &stop_lines;
        c.cx.next = i;
        c.toks.reserve(
            min<usize>(usize(stops[i] - starts[i]) / 3 + 16, (usize{1} << 20) / sizeof(Token)));
        RawLexer rl(starts[i], e, c.lr, c.toks);
        rl.line_begin = lines[i];
        rl.quit_at_splice = quit_at_splice;
        c.cx.line0 = first_lines[i] - 1;
        rl.use_chunk(&c.cx);
        rl.stop = stops[i];
        rl.run();
        c.needs = rl.needs_splice;
        c.syms.resize(c.cx.names.size());
        for (usize k = 0; k < c.cx.names.size(); ++k) {
            const ChunkLex::Name& m = c.cx.names[k];
            i64 id = interner().find_in_base(StringView(m.s, m.len), m.h);
            c.syms[k] = id < 0 ? ~u32{0} : u32(id);
        }
    };
    auto take_names = [&](Chunk& c) {
        constexpr usize ahead = 12;
        usize m = c.cx.names.size();
        for (usize k = 0; k < m; ++k) {
            if (k + ahead < m && c.syms[k + ahead] == ~u32{0}) interner().prefetch_slot(c.cx.names[k + ahead].h);
            const ChunkLex::Name& x = c.cx.names[k];
            if (c.syms[k] == ~u32{0}) c.syms[k] = interner().intern_above_base(StringView(x.s, x.len), x.h);
        }
        for (String& inc : c.lr.includes) out.includes.push_back(std::move(inc));
        c.lr.includes.clear();
    };
    auto placed = [](const Chunk& c, Token t, u32 dl, u32 ds) {
        t.line += dl;
        if (t.kind == Tok::Ident) {
            u32 g = c.syms[t.sym & ~local_sym];
            t.ival = 0;
            if (g < first_ident_id) t.kind = static_cast<Tok>(kw_base + g);
            else t.sym = g;
        } else {
            if (t.kind == Tok::PPNumber || (t.kind == Tok::StrLit && !(t.suffix & SufUnterminated))) t.str += ds;
        }
        if (t.spelling) t.spelling += ds;
        return t;
    };
    auto place = [&](Chunk& c) {
        u32 dl = c.line_base - 1, ds = u32(c.str_at);
        Token* d = dst + c.tok_at;
        for (const Token& t0 : c.toks) {
            Token t = placed(c, t0, dl, ds);
            std::memcpy(static_cast<void*>(d++), &t, sizeof(Token));
        }
    };
    auto commit = [&](usize i) {
        Chunk& c = *at[i];
        if (c.cx.failed) {
            redo = i, ended = true;
            return false;
        }
        used.push_back(u32(i));
        *needs |= c.needs;
        c.tok_at = ntok, c.str_at = nstr, c.line_base = line;
        ntok += c.toks.size();
        nstr += c.lr.strings.size();
        take_names(c);
        out.unit_syms.insert(out.unit_syms.end(), c.syms.begin(), c.syms.end());
        str_at[i] = c.str_at;
        strs[i].swap(c.lr.strings);
        if (c.cx.stopped == ~usize{0}) ended = true;
        else line += c.cx.end_line - 1, frontier = c.cx.stopped + 1;
        return true;
    };
    usize gone = 0;
    auto team = [&] {
        std::unique_lock<Mutex> lock(mu);
        for (u32 idle = 0;;) {
            if (next_chunk >= n && gone && ready.size() > 2) return;
            if (!ready.empty()) {
                Chunk* c = ready.back();
                ready.pop_back();
                lock.unlock();
                place(*c);
                c->cx.reset(), c->toks.clear(), c->lr.strings.clear();
                lock.lock();
                free.push_back(c);
                continue;
            }
            if (next_chunk < n && !(finished && redo == ~usize{0})) {
                usize i = next_chunk++;
                Chunk* c = nullptr;
                if (!free.empty()) c = free.back(), free.pop_back();
                lock.unlock();
                Unique<Chunk> fresh;
                if (!c) fresh = std::make_unique<Chunk>(), c = fresh.get();
                lex_one(*c, i);
                lock.lock();
                if (fresh) made.push_back(std::move(fresh));
                at[i] = c, done[i] = 1;
                if (committing) continue;
                committing = true;
                while (!finished && done[frontier]) {
                    lock.unlock();
                    c = at[frontier];
                    bool ok = commit(frontier);
                    lock.lock();
                    finished = ended;
                    if (ok) (c->tok_at + c->toks.size() <= room ? ready : late).push_back(c);
                }
                committing = false;
                continue;
            }
            if (finished || ++idle > 64) {
                ++gone;
                return;
            }
            lock.unlock();
            for (int k = 0; k < 40; ++k) {
#if defined(__aarch64__) && !defined(__FTLC__)
                __asm__ __volatile__("yield" ::: "memory");
#else
                __builtin_ia32_pause();
#endif
            }
            lock.lock();
        }
    };
    parallel_team(thread_count(n, size / 16 * work_ns), size / 16 * work_ns, team);
    if (!ready.empty())
        parallel_for(iota_order(ready.size()), ready.size() * (chunk_size / 16) * work_ns, [&](u32 k) { place(*ready[k]); });
    if (redo == ~usize{0}) {
        u32 words[exc_unit_word_count];
        u64 bits[16] = {};
        usize nw = 0, k = 0, lead = 0;
        each_exc_unit_word(lex_options.cxx ? exc_unit_word_count : exc_c_words, [&](StringView w) {
            if (i64 id = interner().find(w); id >= 0) words[nw++] = u32(id), bits[id >> 6 & 15] |= u64(1) << (id & 63);
            if (k++ < exc_cxx_words) lead = nw;
        });
        u8 r = 1;
        for (u32 s : out.unit_syms) {
            if (!(bits[s >> 6 & 15] >> (s & 63) & 1)) continue;
            const u32* w = std::find(words, words + nw, s);
            if (w == words + nw) continue;
            r = 3;
            if (usize(w - words) >= lead) {
                r = 2;
                break;
            }
        }
        out.exc_coro_words = r;
    } else out.unit_syms.resize(syms_base);
    store.resize(ntok);
    dst = reinterpret_cast<Token*>(store.data());
    if (!late.empty())
        parallel_for(iota_order(late.size()), late.size() * (chunk_size / 16) * work_ns, [&](u32 k) { place(*late[k]); });
    out.strings.resize(nstr);
    for (u32 i : used) std::move(strs[i].begin(), strs[i].end(), out.strings.begin() + isize(str_at[i]));
    if (redo == ~usize{0}) return true;
    for (u32 i : used) at[i] = nullptr;
    usize total = ntok;
    for (const Chunk* c : at) total += c ? c->toks.size() : 0;
    raw.reserve(total + total / 8 + 16);
    raw.assign(dst, dst + ntok);
    store.clear();
    Vec<u8> usable(n, 0);
    for (usize j = 0; j + 1 < n; ++j) usable[j] = at[j + 1] && !at[j + 1]->cx.failed;
    for (usize i = redo;;) {
        ChunkLex rs;
        rs.stops = &stops;
        rs.stop_lines = &stop_lines;
        rs.next = i;
        rs.usable = &usable;
        RawLexer rl(starts[i], e, out, raw);
        rl.line_begin = lines[i];
        rl.line = line;
        rl.resume = &rs;
        rl.needs_splice = *needs;
        rl.quit_at_splice = quit_at_splice;
        rl.stop = stops[i];
        rl.run();
        *needs |= rl.needs_splice;
        if (rs.stopped == ~usize{0}) return true;
        line = rs.end_line;
        for (i = rs.stopped + 1; at[i] && !at[i]->cx.failed;) {
            Chunk& c = *at[i];
            *needs |= c.needs;
            take_names(c);
            u32 ds = u32(out.strings.size());
            for (const Token& t : c.toks) raw.push_back(placed(c, t, line - 1, ds));
            for (String& x : c.lr.strings) out.strings.push_back(std::move(x));
            if (c.cx.stopped == ~usize{0}) return true;
            line += c.cx.end_line - 1;
            i = c.cx.stopped + 1;
        }
    }
}

void lex_source(const char* b, const char* e, SrcLoc at, LexResult& out, Vec<Token>& toks) {
    usize n = toks.size();
    RawLexer r(b, e, out, toks);
    r.cxx = true;
    r.line = at.line;
    r.line_begin = b - (at.col - 1);
    r.at_line_start = false;
    r.run();
    toks.pop_back();
    for (usize k = n; k < toks.size(); ++k) toks[k].line_start = false;
}
void lex_code(const StringView& code, SrcLoc at, LexResult& out, Vec<Token>& toks) {
    usize n = toks.size();
    lex_source(code.data(), code.data() + code.size(), at, out, toks);
    for (usize k = n; k < toks.size(); ++k) toks[k].line = at.line, toks[k].col = at.col;
}

}

#include "front/lexer_plugins.cpp"

namespace Ftl {

String spell_token(const LexResult& lx, const Token& t) { return spell_text(lx, t); }

bool exc_library_word(u32 sym) {
    static const auto syms = [] {
        Pair<Array<u32, exc_unit_word_count - exc_cxx_words>, Array<u64, 16>> r{};
        usize k = 0;
        each_exc_unit_word(exc_unit_word_count, [&](StringView w) {
            if (k >= exc_cxx_words) {
                u32 s = interner().intern(w);
                r.first[k - exc_cxx_words] = s, r.second[s >> 6 & 15] |= u64(1) << (s & 63);
            }
            ++k;
        });
        return r;
    }();
    return syms.second[sym >> 6 & 15] >> (sym & 63) & 1 && contains(syms.first, sym);
}

String macro_definitions(LexResult& lx) {
    if (!lx.final_macros) return {};
    MacroTable& table = *std::static_pointer_cast<MacroTable>(lx.final_macros);
    Vec<Pair<StringView, const Macro*>> ms;
    for (const auto& [sym, m] : table.all()) {
        StringView n = interner().name(sym);
        if (n != "keyword macros") ms.push_back({n, &m});
    }
    sort(ms, [](const auto& a, const auto& b) { return a.first < b.first; });
    static const u32 sym_va = static_name("__VA_ARGS__");
    String out;
    for (const auto& [name, m] : ms) {
        out += "#define ";
        out += name;
        if (m->function_like) {
            out += '(';
            for (usize k = 0; k < m->params.size(); ++k) {
                bool va = m->variadic && k + 1 == m->params.size();
                if (k) out += ",";
                if (!va || m->params[k] != sym_va) out += interner().name(m->params[k]);
                if (va) out += "...";
            }
            out += ')';
        }
        usize prev_len = 0;
        for (usize k = 0; k < m->body.size(); ++k) {
            const Token& t = m->body[k];
            String sp = spell_text(lx, t);
            if (k == 0) out += ' ';
            else {
                const Token& a = m->body[k - 1];
                if (t.space || t.line != a.line || t.col > a.col + prev_len) out += ' ';
            }
            out += sp;
            prev_len = sp.size();
        }
        if (m->body.empty()) out += ' ';
        out += '\n';
    }
    return out;
}

static bool splice_text(StringView src, String& out) {
    const char* b = src.data();
    const char* e = b + src.size();
    auto splice_end = [&](const char* q) -> const char* {
        const char* r = q + 1;
        while (r < e && (*r == ' ' || *r == '\t')) ++r;
        if (r < e && *r == '\r' && r + 1 < e && r[1] == '\n') ++r;
        return r < e && *r == '\n' ? r + 1 : nullptr;
    };
    Vec<Pair<usize, usize>> raw;
    auto in_raw = [&](const char* q) { return in_ranges(raw, usize(q - b)); };
    auto next_splice = [&](const char* q) -> const char* {
        while (q < e && (q = static_cast<const char*>(std::memchr(q, '\\', usize(e - q))))) {
            const char* r = splice_end(q);
            bool sp = r && r - q > 2 && !(r - q == 3 && q[1] == '\r');
            if (r && (sp || (q > b && splice_joins(q[-1], r, e))) && !in_raw(q)) return q;
            q = r ? r : q + 1;
        }
        return nullptr;
    };
    auto splice_at = [&](const char* nl, const char* lo) {
        const char* bs = splice_before(nl, lo);
        return bs && !in_raw(bs) ? bs : nullptr;
    };
    const char* first = next_splice(b);
    if (!first) return false;
    for (const char* r = b; (r = static_cast<const char*>(memmem(r, usize(e - r), "R\"", 2))); ++r) {
        const char* o = Lit::raw_string_open(b, r + 1, e);
        if (!o) continue;
        const char* c = Lit::raw_string_close(r + 1, o, e);
        if (!c) continue;
        raw.push_back({usize(r + 1 - b), usize(c - b)});
        r = c - 1;
    }
    out.assign(b, e);
    char* o = out.data();
    for (const char* q = first; q && q < e;) {
        const char* ls = q;
        for (const char* s = q; s; s = ls > b ? splice_at(ls - 1, b) : nullptr) {
            ls = s;
            while (ls > b && ls[-1] != '\n') --ls;
        }
        const char* le = q;
        while ((le = find_byte(le, e, '\n')) < e && (splice_at(le, ls) || in_raw(le))) ++le;
        usize w = usize(ls - b), lines = 0, blanks = 0;
        for (const char* x = ls; x < le;) {
            const char* r = *x == '\\' && !in_raw(x) ? splice_end(x) : nullptr;
            if (r && r <= le) {
                ++lines;
                blanks += usize(r - x) - 1;
                x = r;
            } else if (lines && x > ls && in_raw(x) && !in_raw(x - 1)) {
                usize p = w;
                while (p > usize(ls - b) && (std::isalnum(u8(o[p - 1])) || o[p - 1] == '_'))
                    --p;
                String prefix(o + p, o + w);
                for (w = p; blanks; --blanks) o[w++] = ' ';
                for (; lines; --lines) o[w++] = '\n';
                for (char c : prefix) o[w++] = c;
                o[w++] = *x++;
            } else {
                o[w++] = *x++;
            }
        }
        for (; blanks; --blanks) o[w++] = ' ';
        for (; lines; --lines) o[w++] = '\n';
        q = next_splice(le);
    }
    return true;
}

void lex(StringView src, LexResult& out, bool lazy_bodies,
         void (*before_output)(void*, const Token*, usize, LexResult&), void* hook_arg) {
    bool keep_raw = src.data() == diag_source_all().data()
        && (warn_on(Warn::UnusedField) || warn_on(Warn::UnusedPrivateField));
    RawLexer::first_uses = nullptr;
    out.exc_coro_words = 0;
    out.unit_syms.clear();
    out.pasted_name = false;
    out.pasted_syms.clear();
    out.plugin_uses.clear();
    out.plugins_used.clear();
    out.support_given.clear();
    out.spliced.clear();
    Vec<Token> raw;
    Vec<TokenBytes> store;
    usize n_strings = out.strings.size(), n_includes = out.includes.size(), n_lits = out.lits.size(),
          n_lazy = out.lazy.size(), lazy_bytes = out.lazy_bytes;
    bool needs = false;
    auto lex_text = [&](bool quit_at_splice) {
        StringView dm = lex_options.defer_macros, text = src;
        u32 line0 = 1;
        if (!dm.empty() && !lazy_bodies && src.starts_with(dm)) {
            out.deferred_macros = dm, out.deferred_line = 1, text = src.substr(dm.size());
            line0 += u32(std::ranges::count(dm, '\n'));
        } else if (!dm.empty() && !lazy_bodies && lex_options.defer_line && src.ends_with(dm)) {
            out.deferred_macros = dm, out.deferred_line = lex_options.defer_line, text.remove_suffix(dm.size());
        }
        if (!lazy_bodies && lex_chunked(text.data(), text.data() + text.size(), out, raw, store, &needs, quit_at_splice, line0)) return;
        raw.reserve(text.size() / 4 + 16);
        RawLexer rl(text, out, raw);
        rl.line = line0;
        rl.lazy_bodies = lazy_bodies;
        rl.quit_at_splice = quit_at_splice;
        if (lazy_bodies) out.lazy_src = rl.p;
        if (!lazy_bodies && before_output && text.size() >= (usize{64} << 10)) rl.run_noting(out.unit_syms);
        else rl.run();
        needs = rl.needs_splice;
    };
    lex_text(!lazy_bodies);
    if (needs && !lazy_bodies) [[unlikely]] {
        if (splice_text(src, out.spliced)) {
            for (auto& [cb, ce] : lex_options.c_ranges)
                cb = out.spliced.data() + (cb - src.data()), ce = out.spliced.data() + (ce - src.data());
            src = StringView(out.spliced);
        }
        raw.clear();
        store.clear();
        out.strings.resize(n_strings);
        out.includes.resize(n_includes);
        out.lits.resize(n_lits);
        out.lazy.resize(n_lazy);
        out.lazy_bytes = lazy_bytes;
        out.plugin_uses.clear();
        out.unit_syms.clear();
        out.exc_coro_words = 0;
        needs = false;
        lex_text(false);
    }
    out.collect_uses.clear();
    out.collect_errors.clear();
    if (lex_options.cxx && before_output) find_collects(out, raw, store), find_plugin_attributes(out, raw, store);
    if (!out.plugin_uses.empty()) prepend_support(out, raw);
    TokenSpan in =
        store.empty() ? TokenSpan(raw) : TokenSpan(reinterpret_cast<const Token*>(store.data()), store.size());
    bool has_directives = !out.includes.empty() || lex_options.unit_langs;
    static const u32 sym_line = static_name("__LINE__");
    for (usize k = 0; k < in.size() && !has_directives; ++k) {
        const Token& t = in[k];
        has_directives =
            t.kind == Tok::Hash || (t.kind == Tok::Ident && (t.sym == sym_line || Preprocessor::is_predefined(t.sym)));
    }
    if (before_output && (!lex_options.cxx || lex_options.unit_langs)
        && contains(out.includes, "tgmath.h")) {
        UnorderedSet<u32> seen;
        for (usize k = 0; k < in.size(); ++k) {
            if (in[k].kind != Tok::Ident || !seen.insert(in[k].sym).second) continue;
            String n(interner().name(in[k].sym));
            int g = tgmath_generic(n);
            if (!g) continue;
            out.strings.push_back(n + "f");
            out.strings.push_back(n + "l");
            if (g == 2) {
                String c = "c" + (n[0] == 'f' ? n.substr(1) : n);
                out.strings.push_back(c);
                out.strings.push_back(c + "f");
            }
        }
    }
    if (before_output) before_output(hook_arg, in.p, in.size(), out);
    if (!out.tokens.empty() && out.tokens.back().kind == Tok::Eof) out.tokens.pop_back();
    usize base = out.tokens.size();
    out.tokens.reserve(base + in.size());
    prefault(out.tokens.data() + base, in.size() * sizeof(Token));
    if (ProgramFiles* pf = lex_options.files; pf && !lazy_bodies) {
        auto* t = const_cast<Token*>(in.p);
        pf->tok_begin.assign(1, 0);
        for (usize f = 1; f < pf->first_line.size(); ++f) {
            u32 last = pf->first_line[f] - 1;
            Token* k = std::lower_bound(t + pf->tok_begin.back(), t + in.size() - 1, last,
                                        [](const Token& x, u32 l) { return x.line < l; });
            if (k->kind != Tok::Hash || k->line != last) fatal(k->loc(), "a file ends inside a comment or literal");
            *k = in[in.size() - 1];
            k->line = last - 1;
            pf->tok_begin.push_back(u32(k - t + 1));
        }
    }
    struct FreeMarks {
        void operator()(u32* p) const { std::free(p); }
    };
    std::unique_ptr<u32, FreeMarks> marks;
    Pair<const u32*, usize> marked{};
    bool have_marks = false;
    if (has_directives) {
        auto lexed_strings = u32(out.strings.size());
        Preprocessor pp(in, out.tokens, out);
        if (in.size() >= 8192) {
            usize room = in.size() + in.size() / 2;
            marks.reset(static_cast<u32*>(std::malloc(room * sizeof(u32))));
            pp.marks = pp.mark_end = marks.get(), pp.noted = base;
            pp.mark_cap = marks ? marks.get() + room : nullptr;
        }
        if (lex_options.unit_langs && !lazy_bodies) pp.start_units(lex_options.unit_langs);
        pp.strict_directives = !lazy_bodies;
        pp.strings_own = u32(n_strings), pp.strings_from = lexed_strings;
        if (lex_options.files && !lazy_bodies) pp.start_program_files(lex_options.files);
        pp.run();
#if FTLC_CUDA
        const auto of_program = [&](const String& h) { return !pp.includes_library(h); };
        out.includes.erase(std::remove_if(out.includes.begin() + isize(n_includes), out.includes.end(), of_program),
                           out.includes.end());
#endif
        if (pp.apart) marks.reset(pp.marks);
        if (pp.marks) marked = {pp.marks, usize(pp.mark_end - pp.marks)}, have_marks = true;
        if (ProgramFiles* pf = pp.program_files) {
            stable_sort(out.line_marks,
                             [](const LexResult::LineMark& a, const LexResult::LineMark& b) { return a.from < b.from; });
            auto by_line = [](const Pair<u32, u32>& a, const Pair<u32, u32>& b) { return a.first < b.first; };
            stable_sort(pf->order, by_line);
            pf->order.erase(std::unique(pf->order.begin(), pf->order.end(),
                                        [](const Pair<u32, u32>& a, const Pair<u32, u32>& b) { return a.first == b.first; }),
                            pf->order.end());
            if (!pp.apart) pp.order_unit_strings(base, lexed_strings);
            for (auto& [table, at] : out.collect_uses) {
                u32 from = *std::prev(std::ranges::upper_bound(pf->first_line, at.line));
                auto reading = find(pf->line_alias, from, &Pair<u32, u32>::second);
                if (reading != pf->line_alias.end()) at.line += reading->first - from;
            }
        }
        if (pp.exc_coro_body)
            out.exc_coro_words = pp.exc_lib_body || out.exc_coro_words % 2 == 0 ? 2 : 3;
        if (lazy_bodies) out.lazy_macros = pp.table;
        if (out.preprocessed) out.final_macros = pp.table;
    } else {
        out.tokens.insert(out.tokens.end(), in.p, in.p + in.size());
    }
    if (out.providers && lex_options.cxx && (interner().find("__import") >= 0 || interner().find("__import_type") >= 0))
        out.providers(out.providers_arg, out, base), have_marks = false;
    if (out.preprocessed && out.preprocessed(out.preprocessed_arg, out, base)) return;
    finish_tokens(out.tokens, out, base, true, have_marks ? &marked : nullptr);
    if (keep_raw) {
        out.user_raw = in.p, out.user_raw_n = in.size();
        if (store.empty()) out.user_raw_owner = std::make_shared<Vec<Token>>(std::move(raw));
        else out.user_raw_owner = std::make_shared<Vec<TokenBytes>>(std::move(store));
    }
}

static const Array<u8, 256> bracket_class = [] {
    Array<u8, 256> c{};
    c[0] = 1;
    for (u32 k = 0; k < 6; ++k) c[u32(Tok::LParen) + k] = u8(2 + k);
    return c;
}();

void link_brackets(Token* t, usize n) {
    Vec<u32> open[3];
    for (usize k = 0; k < n; ++k) {
        u32 c = bracket_class[u8(t[k].kind)];
        if (!c) [[likely]]
            continue;
        if (c == 1) {
            open[0].clear(), open[1].clear(), open[2].clear();
            continue;
        }
        Vec<u32>& o = open[(c - 2) >> 1];
        if (!(c & 1)) {
            o.push_back(u32(k));
            t[k].ival = 0;
        } else if (!o.empty()) {
            u32 j = take_back(o);
            t[j].ival = i64(k - j);
            t[k].ival = -t[j].ival;
        } else {
            t[k].ival = 0;
        }
    }
}

thread_local bool bracket_links_frozen = false;

usize link_close(Token* t, usize n, usize k) {
    Tok open = t[k].kind, close = static_cast<Tok>(u8(open) + 1);
    if (!opens(open)) open = close = Tok::Eof;
    usize at[64];
    for (usize j = k, d = 0; j < n; ++j) {
        Tok q = t[j].kind;
        if (q == Tok::Eof) return j;
        if (q == open) {
            if (d < 64) at[d] = j;
            ++d;
        } else if (q == close) {
            if (--d < 64 && !bracket_links_frozen)
                t[at[d]].ival = i64(j - at[d]), t[j].ival = -t[at[d]].ival;
            if (d == 0) return j;
        }
    }
    return n - 1;
}

usize open_scan(const Token* t, usize k, usize lo) {
    Tok c = t[k].kind, o = static_cast<Tok>(u8(c) - 1);
    for (usize j = k, m = 0; j-- > lo;)
        if (t[j].kind == c) ++m;
        else if (t[j].kind == o && m-- == 0) return j;
    return SIZE_MAX;
}

static void append_finished(Vec<Token>& out, LexResult& lx, Vec<Token>& dst) {
    finish_tokens(out, lx, 0, false);
    if (!out.empty() && out.back().kind == Tok::Eof) out.pop_back();
    dst.insert(dst.end(), out.begin(), out.end());
}

void lex_c_runtime_extras(StringView runtime, LexResult& lx, Vec<Token>& dst) {
    String text;
    int depth = 0;
    for (usize at = 0; at < runtime.size();) {
        usize nl = runtime.find('\n', at);
        if (nl == StringView::npos) nl = runtime.size();
        StringView ln = runtime.substr(at, nl - at);
        at = nl + 1;
        if (depth == 0) {
            if (ln.starts_with("#ifndef __cplusplus")) depth = 1;
        } else if (ln.starts_with("#endif") && depth == 1) {
            depth = 0;
        } else {
            if (ln.starts_with("#if")) ++depth;
            else if (ln.starts_with("#endif")) --depth;
            text += ln;
        }
        text += '\n';
    }
    bool cxx = lex_options.cxx;
    lex_options.cxx = false;
    Vec<Token> raw;
    RawLexer rl(StringView(text), lx, raw);
    rl.run();
    lex_options.cxx = cxx;
    using Table = MacroTable;
    Shared<Table> table =
        lx.lazy_macros ? std::make_shared<Table>(*std::static_pointer_cast<Table>(lx.lazy_macros)) : nullptr;
    Vec<Token> out;
    Preprocessor pp(raw, out, lx, table);
    pp.run();
    append_finished(out, lx, dst);
}

void lex_lazy_body(LexResult& lx, u32 idx, Vec<Token>& dst) {
    const LexResult::LazySpan sp = idx < lx.lazy.size() ? lx.lazy[idx] : image_lazy_span(lx, idx);
    if (sp.ntok) {
        decode_lazy_tokens(lx, sp, dst);
        return;
    }
    Vec<Token> raw;
    raw.reserve(sp.len / 4 + 16);
    StringView body(sp.begin, sp.len);
    RawLexer rl(body, lx, raw);
    rl.line = sp.line;
    rl.line_begin = rl.p - (sp.col - 1);
    rl.at_line_start = false;
    rl.run();
    Vec<Token> out;
    const Shared<void>& table = sp.table ? lx.lazy_tables[sp.table - 1] : lx.lazy_macros;
    if (table) {
        out.reserve(raw.size() + raw.size() / 4 + 16);
        Preprocessor pp(raw, out, lx, std::static_pointer_cast<MacroTable>(table));
        pp.run();
    } else {
        out = std::move(raw);
    }
    append_finished(out, lx, dst);
}

const char* Plugin::skip_cxx_token(const char* lo, const char* q, const char* e) { return Lit::skip_token(lo, q, e); }
const char* Plugin::skip_cxx_hole(const char* lo, const char* q, const char* e) { return Lit::skip_hole(lo, q, e); }
const char* Plugin::skip_cxx_literal(const char* lo, const char* q, const char* e) { return Lit::skip_literal(lo, q, e); }

}
