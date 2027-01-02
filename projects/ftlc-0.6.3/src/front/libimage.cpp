// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "front/libimage.h"
#include "front/hooks.h"

#include <algorithm>
#include <array>
#include <bit>
#include <cstring>

#include "support/parallel.h"

namespace Ftl {

extern const char* const runtime_source;
extern const char* const prelude_source;
extern const unsigned long long lib_source_hash;
extern const unsigned long long runtime_source_size;
extern const unsigned long long prelude_source_size;

namespace {

constexpr char magic[8] = {'F', 'T', 'L', 'I', 'M', 'G', '0', '9'};
enum : u32 { ValNone, ValU32, ValU64, ValSym, ValStr, ValLazy, ValBack };
constexpr u32 in_namespace = 1u << 31, from_runtime = 1u << 30, by_runtime = in_namespace;

constexpr u64 layout_hash = [] {
    u64 x = fnv1a("ftlimg-v23");
    usize keywords = 0;
#define X(name, text) ++keywords;
    FTL_KEYWORDS(X)
#undef X
    for (u64 fact : {u64(hook_count), u64(hook_names_count), u64(hook_entry_count), u64(Tok::Count), u64(sizeof(Token)),
                     u64(alignof(Token)), u64(keywords)})
        for (u32 b = 0; b < 64; b += 8) x = fnv1a(StringView("\0", 1), x ^ (fact >> b & 255));
    for (usize k = 0; k < hook_count; ++k) x = fnv1a(hook_name(k), fnv1a(StringView("\0", 1), x));
#define X(name, cls) x = fnv1a(#name, fnv1a(StringView("\0", 1), x));
#define K(id, text) x = fnv1a(text, fnv1a(StringView("\0", 1), x));
    FTL_KNOWN_SYMS(X, K)
#undef K
#undef X
    return x;
}();
u64 source_hash() { return layout_hash ^ lib_source_hash; }
#if defined(FTLC_MKIMAGE)
u64 compute_source_hash() {
    u64 h = fnv1a(runtime_source);
    h = fnv1a(StringView("\0", 1), h);
    return fnv1a(prelude_source, h);
}

struct Writer {
    String out;
    void put_u8(u8 v) { out.push_back(char(v)); }
    void put_u32(u32 v) { put_le(out, v); }
    void put_u64(u64 v) { put_le(out, v); }
    void str(StringView s) {
        put_u32(u32(s.size()));
        out.append(s);
    }
    void tokens(const Token* t, usize n, bool brace_links = false) {
        static_assert(u8(Tok::Count) <= 128);
        String words, suf, esc, val;
        u32 nsuf = 0, nesc = 0, prev = n ? t[0].line : 0;
        Vec<u32> link(brace_links ? n : 0, 0), open;
        for (usize i = 0; i < link.size(); ++i)
            if (t[i].kind == Tok::LBrace) open.push_back(u32(i));
            else if (t[i].kind == Tok::RBrace && !open.empty())
                link[open.back()] = u32(i - open.back()), link[i] = 0u - link[open.back()], open.pop_back();
        put_u32(prev);
        for (usize i = 0; i < n; ++i) {
            Tok k = t[i].kind;
            u64 v;
            std::memcpy(&v, &t[i].ival, 8);
            if (brace_links && (k == Tok::LBrace || k == Tok::RBrace)) v = link[i];
            u32 cls = k == Tok::Ident                            ? ValSym
                    : k == Tok::StrLit || k == Tok::PPNumber     ? ValStr
                    : k == Tok::LazyBody                         ? ValLazy
                    : v == 0                                     ? ValNone
                    : k == Tok::RBrace                           ? ValBack
                    : k != Tok::FloatLit && v < (1ULL << 32)     ? ValU32
                                                                 : ValU64;
            if (t[i].col >= 8192) fatal("library image: a library token past column 8191");
            i64 d = i64(t[i].line) - i64(prev);
            prev = t[i].line;
            if (d < -128 || d >= 128) d = 0, put_le(esc, u32(i)), put_le(esc, prev), ++nesc;
            put_le(words, u32(k) | (t[i].line_start ? 1u << 7 : 0) | t[i].col << 8 | cls << 21 | u32(d) << 24);
            if (t[i].suffix) {
                put_le(suf, u32(i));
                suf.push_back(char(t[i].suffix));
                ++nsuf;
            }
            if (cls == ValU64) put_le(val, v);
            else if (cls != ValNone) put_le(val, u32(v));
        }
        put_u32(nsuf);
        put_u32(nesc);
        out.append(words);
        out.append(suf);
        out.append(esc);
        out.append(val);
    }
    void tokens(const Vec<Token>& v) { tokens(v.data(), v.size()); }
};
#endif

u32 u32_at(const u8* p) {
    u32 v;
    std::memcpy(&v, p, 4);
    return v;
}

struct Reader {
    const u8* p;
    const u8* end;
    bool ok = true, trusted = false;
    u32 sym_limit = 0, nstr = 0, nlazy = 0;
    bool need(usize n) {
        if (usize(end - p) < n) ok = false;
        return ok;
    }
    u8 read_u8() { return need(1) ? *p++ : 0; }
    u32 read_u32() {
        if (!need(4)) return 0;
        u32 v;
        std::memcpy(&v, p, 4);
        p += 4;
        return v;
    }
    u64 read_u64() {
        if (!need(8)) return 0;
        u64 v;
        std::memcpy(&v, p, 8);
        p += 8;
        return v;
    }
    StringView str() {
        u32 n = read_u32();
        if (!need(n)) return {};
        StringView s(reinterpret_cast<const char*>(p), n);
        p += n;
        return s;
    }
    void tokens(Token* t, u32 n, u32 keep, u32 str_base, u32 lazy_base) {
        u32 line = read_u32(), nsuf = read_u32(), nesc = read_u32();
        usize head = usize(n) * 4 + usize(nsuf) * 5 + usize(nesc) * 8;
        if (!need(head)) return;
        const u8* words = p;
        const u8* sufs = words + 4 * usize(n);
        const u8* escs = sufs + 5 * usize(nsuf);
        p += head;
        const u64 base[8] = {0, 0, 0, 0, str_base, lazy_base, 0 - (low + 1), 0};
        for (u32 i = 0, k = 0; i < keep && ok; ++k) {
            u32 stop = k < nesc ? u32_at(escs + 8 * usize(k)) : keep;
            if (stop < i || stop > keep) stop = keep, ok = false;
            trusted ? run<false>(t, words, n, i, stop, line, base) : run<true>(t, words, n, i, stop, line, base);
            i = stop;
            if (k < nesc) line = u32_at(escs + 8 * usize(k) + 4);
        }
        for (u32 k = 0; k < nsuf; ++k) {
            u32 at = u32_at(sufs + 5 * usize(k));
            if (at >= keep) ok = false;
            else t[at].suffix = sufs[5 * usize(k) + 4];
        }
    }
    static constexpr u64 low = 0xffffffff;
    template <bool Checked>
    [[gnu::noinline]] void run(Token* t, const u8* words, u32 n, u32 from, u32 to, u32 line, const u64* base) {
        static_assert(sizeof(Token) == 24 && offsetof(Token, line) == 4 && offsetof(Token, col) == 8);
        static constexpr auto may_hold = [] {
            Array<u8, 128> a{};
            for (u32 k = 0; k < u32(Tok::Count); ++k) a[k] = 1 << ValNone | 1 << ValU32 | 1 << ValU64;
            a[u8(Tok::Ident)] = 1 << ValSym;
            a[u8(Tok::StrLit)] = a[u8(Tok::PPNumber)] = 1 << ValStr;
            a[u8(Tok::LazyBody)] = 1 << ValLazy;
            a[u8(Tok::RBrace)] = 1 << ValNone | 1 << ValBack;
            return a;
        }();
        static constexpr u64 mask[8] = {0, low, ~u64{0}, low, low, low, low, 0};
        static constexpr u64 bytes[8] = {0, 4, 8, 4, 4, 4, 4, 0};
        const u8* vp = p;
        const u8* w = words + 4 * usize(from);
        u64 bad = 0;
        for (char *x = reinterpret_cast<char*>(t + from), *e = reinterpret_cast<char*>(t + to); x < e; x += 24, w += 4) {
            u32 m = u32_at(w);
            line += u32(i32(m) >> 24);
            u32 c = m >> 21 & 7;
            u64 v = 0;
            if constexpr (Checked) {
                if (usize(end - vp) < bytes[c]) {
                    ok = false;
                    return;
                }
                std::memcpy(&v, vp, bytes[c]);
                const u64 limit[8] = {1, low + 1, low + 1, sym_limit, nstr, nlazy, low + 1, 0};
                bad |= u64((v & low) >= limit[c]) | (~u32(may_hold[m & 127]) >> c & 1);
                u64 at = u64(w - words) / 4;
                if ((m & 127) == u32(Tok::LBrace) && v)
                    bad |= v >= n - at || (u32_at(w + 4 * v) & 127) != u32(Tok::RBrace);
                if (c == ValBack) {
                    u64 back = (low + 1) - v;
                    bad |= back > at || (u32_at(w - 4 * back) & 127) != u32(Tok::LBrace);
                }
            } else {
                std::memcpy(&v, vp, 8);
                v &= mask[c];
            }
            vp += bytes[c];
            v += base[c];
            u64 w0 = (m & 0x7f) | (m & 0x80) << 9 | u64(line) << 32, w1 = m >> 8 & 8191;
            std::memcpy(x, &w0, 8);
            std::memcpy(x + 8, &w1, 8);
            std::memcpy(x + 16, &v, 8);
        }
        p = vp;
        if (bad) ok = false;
    }
    void tokens(Vec<Token>& dst, u32 n, u32 str_base, u32 lazy_base) {
        if (!need(12 + usize(n) * 4)) return;
        usize first = dst.size();
        dst.resize(first + n);
        tokens(dst.data() + first, n, n, str_base, lazy_base);
    }
};

struct ChunkDir {
    const u8* dir = nullptr;
    const u8* end;
    u32 n = 0;
    ChunkDir(const u8* at, const u8* e) : end(e) {
        if (e - at >= 4 && usize(e - at - 4) / 8 >= u32_at(at)) n = u32_at(at), dir = at + 4;
    }
    u32 ntok(u32 ci) const { return u32_at(dir + 8 * usize(ci)); }
    u32 stop(u32 ci) const { return u32_at(dir + 8 * usize(ci) + 4); }
    u32 at(u32 ci) const { return ci ? stop(ci - 1) : 0; }
    u32 bytes(u32 ci) const { return stop(ci) - at(ci); }
    Reader data() const {
        Reader r{dir ? dir + 8 * usize(n) : end, end};
        if (!dir && end) r.ok = false;
        return r;
    }
};

#if defined(FTLC_MKIMAGE)
usize matching_close(const Vec<Token>& toks, usize j, Tok open, Tok close) {
    for (int depth = 0; j < toks.size(); ++j)
        if (toks[j].kind == open) ++depth;
        else if (toks[j].kind == close && --depth == 0) break;
    return j;
}

void collapse_expanded_bodies(LexResult& lr, Vec<Vec<Token>>& bodies) {
    bodies.assign(lr.lazy.size(), {});
    Vec<Token> out;
    out.reserve(lr.tokens.size());
    int depth = 0;
    bool saw_assign = false;
    const Vec<Token>& in = lr.tokens;
    for (usize i = 0; i < in.size(); ++i) {
        const Token& t = in[i];
        if (t.kind == Tok::LBrace && depth == 0 && !saw_assign && !out.empty() && out.back().kind == Tok::RParen) {
            usize j = matching_close(in, i, Tok::LBrace, Tok::RBrace);
            if (j < in.size()) {
                Token lz = t;
                lz.kind = Tok::LazyBody;
                lz.suffix = 0;
                lz.spelling = 0;
                lz.ival = i64(lr.lazy.size());
                lr.lazy.push_back({nullptr, 0, t.line, t.col});
                bodies.emplace_back(in.data() + i, in.data() + j + 1);
                out.push_back(lz);
                i = j;
                continue;
            }
        }
        if (t.kind == Tok::LBrace) ++depth;
        else if (t.kind == Tok::RBrace && --depth == 0) saw_assign = false;
        else if (t.kind == Tok::Semi && depth == 0) saw_assign = false;
        else if (t.kind == Tok::Assign && depth == 0) saw_assign = true;
        out.push_back(t);
    }
    lr.tokens = std::move(out);
}

struct Droppable {
    Vec<u32> name;
    Vec<Pair<usize, usize>> range;
    Vec<u8> cond;
    Vec<u8> cls;
    Vec<u8> nested;
    Vec<u32> gate_words, gate_keys;
    Vec<Vec<u32>> trig;
    Vec<Vec<u32>> uses;
    Vec<u32> always;
    Vec<u32> demand;
    Vec<u32> pinned;
    Vec<u32> in_place;
    Vec<Pair<u32, Vec<StringView>>> cond_pins;
};
#endif
#if defined(FTLC_MKIMAGE)

static void drop_other_build(String& text) {
    struct Open { bool ours, keep, outer; };
    Vec<Open> open;
    bool keep = true;
    for (usize b = 0, e; b < text.size(); b = e + 1) {
        e = text.find('\n', b);
        if (e == String::npos) e = text.size();
        StringView line = StringView(text).substr(b, e - b);
        bool was = keep;
        if (line == "#if FTLC_CUDA" || line == "#if !FTLC_CUDA") {
            open.push_back({true, keep && (line.size() == 13) == bool(FTLC_CUDA), keep});
            keep = open.back().keep;
        } else if (line.starts_with("#if")) {
            open.push_back({false, keep, keep});
        } else if (line == "#else" && !open.empty() && open.back().ours) {
            keep = open.back().outer && !open.back().keep;
        } else if (line.starts_with("#endif") && !open.empty()) {
            keep = open.back().outer;
            open.pop_back();
        }
        if (!was || !keep)
            for (usize i = b; i < e; ++i) text[i] = ' ';
    }
}

const Vec<String>& compiler_names() {
    static Vec<String> names = [] {
        Vec<String> files = {"src/unity.cpp"}, seen;
        Vec<String> out;
        bool any = false;
        while (!files.empty()) {
            String path = take_back(files);
            if (contains(seen, path)) continue;
            seen.push_back(path);
            String text;
            if (!read_regular_file(path, text)) continue;
            any = true;
            drop_other_build(text);
            for (usize at = text.find("#include \""); at != String::npos; at = text.find("#include \"", at + 1)) {
                usize b = at + 10, e = text.find('"', b);
                if (e == String::npos) break;
                String inc = text.substr(b, e - b);
                if (inc.starts_with("rt/")) continue;
                if (inc.starts_with("ftlc_plugin")) continue;
                if (inc == "arch/x64/att_asm.cpp" || inc == "arch/x64/isa.h") continue;
                files.push_back("src/" + inc);
            }
            static constexpr StringView skip_begin = "//@names-reported", skip_end = "//@end";
            for (usize i = 0; i + 1 < text.size(); ++i) {
                char ch = text[i];
                if (ch == '/' && text[i + 1] == '/') {
                    if (StringView(text).substr(i, skip_begin.size()) == skip_begin) i = text.find(skip_end, i);
                    else i = text.find('\n', i);
                    if (i == String::npos) break;
                } else if (ch == '/' && text[i + 1] == '*') {
                    i = text.find("*/", i + 2);
                    if (i == String::npos) break;
                } else if (ch == '\'') {
                    const char* t = Lit::skip_token(text.data(), text.data() + i, text.data() + text.size());
                    if (t != text.data() + i) i = usize(t - text.data()) - 1;
                } else if (ch == '"') {
                    usize b = i + 1, e = b;
                    const char* s0 = text.data();
                    if (const char* d = Lit::raw_string_open(s0, s0 + i, s0 + text.size())) {
                        const char* past = Lit::raw_string_close(s0 + i, d, s0 + text.size());
                        if (!past) break;
                        b = usize(d - s0) + 1;
                        e = usize(past - s0) - (b - i);
                        i = usize(past - s0) - 1;
                    } else {
                        while (e < text.size() && text[e] != '"') e += text[e] == '\\' ? 2 : 1;
                        i = e;
                    }
                    StringView before = StringView(text).substr(0, b - 1);
                    bool compared = before.ends_with("== ") || before.ends_with("!= ")
                                 || before.ends_with("starts_with(") || before.ends_with("ends_with(");
                    usize line = before.rfind('\n'), lo = line == StringView::npos ? 0 : line + 1;
                    for (usize q = before.size(), d = 0; q > lo; --q) {
                        char c = before[q - 1];
                        if (c == ')') ++d;
                        if (c != '(' || d--) continue;
                        StringView fn = before.substr(0, q - 1);
                        compared |= fn.ends_with("tok_named") || fn.ends_with("is_ident");
                        break;
                    }
                    StringView lit = StringView(text).substr(b, e - b);
                    if (compared || lit.ends_with(".h") || lit.ends_with(".hpp")) continue;
                    String plain(lit);
                    for (usize p; (p = plain.find("{}")) != String::npos;) plain.erase(p, 2);
                    bool prose = plain.find(' ') != String::npos && plain.find_first_of("{};=#") == String::npos;
                    for (usize w = b; w < e;) {
                        if (!is_ident_char(text[w]) || (text[w] >= '0' && text[w] <= '9')) {
                            w += text[w] == '\\' ? 2 : 1;
                            while (w < e && text[w - 1] >= '0' && text[w - 1] <= '9' && is_ident_char(text[w])) ++w;
                            continue;
                        }
                        usize we = w;
                        while (we < e && is_ident_char(text[we])) ++we;
                        StringView word = StringView(text).substr(w, we - w);
                        bool named = !prose || word.starts_with("__")
                                  || StringView(text).substr(b, w - b).ends_with("::");
                        if (!named) {
                            w = we;
                            continue;
                        }
                        out.push_back(String(word));
                        if (text[we - 1] == '_' && we - w >= 3 && (we == e || text[we] == '%'))
                            out.push_back(text.substr(w, we - w) + "*");
                        w = we;
                    }
                }
            }
        }
        if (!any) return Vec<String>{""};
        for (StringView src : {StringView(runtime_source), StringView(prelude_source)}) {
            for (usize at = src.find("ftl::hooks("); at != StringView::npos; at = src.find("ftl::hooks(", at + 1)) {
                usize e = src.find(')', at);
                if (e == StringView::npos) break;
                StringView list = src.substr(at + 11, e - at - 11);
                for (StringView item : split(list, ',')) {
                    usize eq = item.find('=');
                    if (eq == StringView::npos) continue;
                    auto trim = [](StringView s) {
                        while (!s.empty() && (s[0] == ' ' || s[0] == '\n')) s.remove_prefix(1);
                        while (!s.empty() && (s.back() == ' ' || s.back() == '\n')) s.remove_suffix(1);
                        return s;
                    };
                    usize id = hook_index(trim(item.substr(0, eq)));
                    if (id >= hook_entry_begin && id < hook_count && !hook_on_demand(id))
                        out.push_back(String(trim(item.substr(eq + 1))));
                }
            }
        }
        sort_unique(out);
        return out;
    }();
    return names;
}
bool demandable_name(StringView n) {
    const Vec<String>& keep = compiler_names();
    return !keep.empty() && !(keep.size() == 1 && keep[0].empty()) && n != "main" && n != "std";
}
bool droppable_name(StringView n) {
    if (!demandable_name(n)) return false;
    const Vec<String>& keep = compiler_names();
    if (std::binary_search(keep.begin(), keep.end(), String(n))) return false;
    if (n == "__ftl_print_error") return false;
    for (const String& k : keep) {
        if (k.back() == '*' && n.starts_with(StringView(k).substr(0, k.size() - 1))) return false;
        if (k[0] == '_' && k.size() >= 5 && k.back() == '_' && n.size() > k.size() && n.starts_with(k)
            && interner().find(k) < 0)
            return false;
    }
    return true;
}

static usize close_of(const Vec<Token>& t, usize i, usize e) {
    for (int depth = 0; i < e; ++i)
        if ((depth += nesting(t[i].kind)) == 0) return i;
    return e;
}

void find_c_records(const LexResult& lr, bool runtime, Droppable& d, bool one_name = false) {
    const Vec<Token>& t = lr.tokens;
    auto add = [&](u32 key, usize s, usize e, bool fn = false) {
        StringView nm = interner().name(key);
        if (runtime && fn && !droppable_name(nm) && demandable_name(nm)) d.demand.push_back(key);
        else if (runtime ? !droppable_name(nm) : !nm.starts_with("_")) return;
        d.name.push_back(key);
        d.range.push_back({s, e});
        d.cond.push_back(0);
        d.cls.push_back(0);
        d.nested.push_back(0);
        d.trig.emplace_back();
    };
    auto word = [&](usize i, StringView w) { return t[i].kind == Tok::Ident && interner().name(t[i].sym) == w; };
    auto first_paren = [&](usize s, usize e) -> usize {
        for (usize j = s; j < e; ++j) {
            if (t[j].kind != Tok::LParen) continue;
            if (j == s || !word(j - 1, "__attribute__")) return j;
            j = close_of(t, j, e);
        }
        return 0;
    };
    usize start = 0, open = 0;
    int depth = 0;
    for (usize i = 0; i < t.size(); ++i) {
        Tok k = t[i].kind;
        if (k == Tok::Eof) break;
        if (k == Tok::LBrace && depth == 0) open = i;
        depth += nesting(k);
        if (depth != 0) continue;
        if (k == Tok::RBrace) {
            if (!runtime) {
                start = i + 1;
                continue;
            }
            bool body = open > start && t[open - 1].kind == Tok::RParen;
            for (usize j = start; j < open && body; ++j)
                if (t[j].kind == Tok::Assign) body = false;
            if (!body) continue;
            usize lp = first_paren(start, open);
            if (lp > start && t[lp - 1].kind == Tok::Ident) add(t[lp - 1].sym, start, i + 1, true);
            start = i + 1;
            continue;
        }
        if (k != Tok::Semi && k != Tok::LazyBody) continue;
        usize s = start, e = i + 1;
        start = e;
        if (k == Tok::LazyBody) {
            bool ok = true;
            for (usize j = s; j < i && ok; ++j)
                if (t[j].kind == Tok::KwTemplate || t[j].kind == Tok::ColonColon || t[j].kind == Tok::Assign) ok = false;
            usize lp = first_paren(s, i);
            if (ok && lp > s && t[lp - 1].kind == Tok::Ident) add(t[lp - 1].sym, s, e, true);
            continue;
        }
        if (!runtime || e - s < 3) continue;
        bool plain = true, tagged = false, several = false;
        u32 tag = 0;
        usize stop = 0;
        int dp = 0;
        for (usize j = s; j < e && plain; ++j) {
            Tok x = t[j].kind;
            if (x == Tok::KwEnum) plain = false;
            if ((x == Tok::KwStruct || word(j, "union")) && t[j + 1].kind == Tok::Ident
                && t[j + 2].kind == Tok::LBrace) {
                if (tagged) plain = false;
                tagged = true;
                tag = t[j + 1].sym;
            }
            if (dp == 0 && x == Tok::Comma) plain = false, several = true, stop = stop ? stop : j;
            if (dp == 0 && !stop && (x == Tok::Assign || x == Tok::LBrack || x == Tok::LParen || x == Tok::Semi)
                && !(x == Tok::LParen && j > s && (word(j - 1, "__attribute__") || word(j - 1, "_Alignas"))))
                stop = j;
            dp += nesting(x);
        }
        if (one_name && t[s].kind != Tok::KwTypedef && (several || (tagged && stop && t[stop - 1].kind == Tok::Ident)))
            fatal(t[s].loc(), "library image: '{}': one name per runtime declaration",
                  t[stop - 1].kind == Tok::Ident ? String(interner().name(t[stop - 1].sym)).c_str() : "?");
        if (!plain || !stop) continue;
        bool aggregate = t[s].kind == Tok::KwStruct || word(s, "union");
        if (t[s].kind == Tok::KwTypedef) {
            usize nm = t[stop].kind == Tok::Semi ? e - 2
                       : t[stop + 1].kind == Tok::Star && t[stop + 3].kind == Tok::RParen ? stop + 2 : 0;
            if (nm && t[nm].kind == Tok::Ident && (!tagged || tag == t[nm].sym)) add(t[nm].sym, s, e);
        } else if (aggregate && t[s + 1].kind == Tok::Ident
                   && (e - s == 3
                       || (t[s + 2].kind == Tok::LBrace && t[e - 2].kind == Tok::RBrace && stop == e - 1))) {
            add(t[s + 1].sym, s, e);
        } else if (!tagged && stop > s && t[stop].kind == Tok::LParen && t[stop + 1].kind == Tok::Star
                   && t[stop + 2].kind == Tok::Ident
                   && (t[stop + 3].kind == Tok::RParen || t[stop + 3].kind == Tok::LBrack)) {
            add(t[stop + 2].sym, s, e);
        } else if (!tagged && stop > s + 1 && t[stop - 1].kind == Tok::Ident && !word(stop - 1, "_Static_assert")
                   && !word(stop - 1, "static_assert") && !word(stop - 1, "__attribute__")) {
            if (t[stop].kind != Tok::LParen) {
                add(t[stop - 1].sym, s, e);
            } else {
                usize close = close_of(t, stop, e);
                if (close == e - 2) add(t[stop - 1].sym, s, e, true);
            }
        }
    }
}

void find_cxx_records(const LexResult& lr, Droppable& d, bool gated) {
    const Vec<Token>& t = lr.tokens;
    usize n = t.size();
    auto kind = [&](usize i) { return i < n ? t[i].kind : Tok::Eof; };
    auto word = [&](usize i, StringView w) { return kind(i) == Tok::Ident && interner().name(t[i].sym) == w; };
    auto match = [&](usize i) { return close_of(t, i, n); };
    auto skip_angles = [&](usize i) {
        int ang = 0;
        for (; i < n; ++i) {
            if (opens(t[i].kind)) {
                i = match(i);
                continue;
            }
            ang += angle_nesting(t[i].kind);
            if (ang <= 0) return i + 1;
        }
        return n;
    };
    auto angle_back = [&](usize i, usize lo) -> usize {
        int ang = 0;
        for (;; --i) {
            if (closes(t[i].kind)) {
                int depth = 0;
                for (;; --i) {
                    depth += nesting(t[i].kind);
                    if (depth == 0 || i <= lo) break;
                }
            } else {
                ang += angle_nesting(t[i].kind);
            }
            if (ang >= 0) return t[i].kind == Tok::Lt ? i : 0;
            if (i <= lo) return 0;
        }
    };
    auto paren_word = [&](usize i) {
        if (kind(i) == Tok::KwNoexcept) return true;
        for (StringView w : {"decltype", "alignas", "__attribute__", "requires", "typeof", "__typeof__", "explicit"})
            if (word(i, w)) return true;
        return false;
    };
    auto requires_params = [&](usize i) {
        if (i < 2 || !word(i - 1, "requires")) return false;
        Tok p = t[i - 2].kind;
        return word(i - 2, "requires") || p == Tok::Assign || p == Tok::AmpAmp || p == Tok::PipePipe
            || p == Tok::LParen || p == Tok::Comma || p == Tok::Bang || p == Tok::KwReturn || p == Tok::Lt
            || p == Tok::Colon || p == Tok::Question;
    };
    auto decl_end = [&](usize q) {
        while (kind(q) == Tok::KwTemplate && kind(q + 1) == Tok::Lt) q = skip_angles(q + 1);
        int depth = 0;
        bool assign = false, colon = false, ends = false, paren_requires = false;
        for (; q < n; ++q) {
            Tok k = t[q].kind;
            if (k == Tok::Eof) return q;
            if (depth == 0 && word(q, "operator")) {
                ++q;
                while (q < n && t[q].kind != Tok::LParen) ++q;
                if (kind(q + 1) == Tok::RParen && kind(q + 2) == Tok::LParen) q += 2;
                if (q >= n) return n;
                k = t[q].kind;
            }
            if (k == Tok::LParen || k == Tok::LBrack) {
                if (depth == 0 && k == Tok::LParen) paren_requires = requires_params(q);
                ++depth;
            } else if (k == Tok::RParen || k == Tok::RBrack) {
                --depth;
            } else if (k == Tok::LBrace) {
                if (depth == 0) {
                    Tok p = kind(q - 1);
                    bool expr = word(q - 1, "requires") || (p == Tok::RParen && paren_requires);
                    bool init = colon && (p == Tok::Ident || p == Tok::Gt || p == Tok::Shr);
                    ends = !expr && !init;
                }
                ++depth;
            } else if (k == Tok::RBrace) {
                if (--depth < 0) return q;
                if (depth == 0 && ends && !assign && kind(q + 1) != Tok::Semi) return q + 1;
            } else if (depth == 0) {
                if (k == Tok::Semi) return q + 1;
                assign |= k == Tok::Assign;
                colon |= k == Tok::Colon;
            }
        }
        return n;
    };
    int ns_depth = 0;
    Vec<u8> scopes;
    for (usize s = 0; s < n;) {
        Tok k = t[s].kind;
        if (k == Tok::Eof) break;
        if (k == Tok::RBrace || k == Tok::Semi) {
            ns_depth -= k == Tok::RBrace;
            if (k == Tok::RBrace && !scopes.empty()) scopes.pop_back();
            ++s;
            continue;
        }
        usize ns = k == Tok::KwInline && kind(s + 1) == Tok::KwNamespace ? s + 1 : s;
        bool ns_gate = k == Tok::KwNamespace && !ns_depth && kind(s + 1) == Tok::Ident
                    && kind(s + 2) == Tok::LBrace && contains(d.gate_words, t[s + 1].sym);
        if (t[ns].kind == Tok::KwNamespace && !ns_gate) {
            usize q = ns + 1;
            while (kind(q) == Tok::Ident || kind(q) == Tok::ColonColon || kind(q) == Tok::KwInline) ++q;
            if (kind(q) == Tok::LBrace) {
                s = q + 1;
                ++ns_depth;
                scopes.push_back(1);
                continue;
            }
        }
        if (k == Tok::KwExtern && kind(s + 1) == Tok::StrLit && kind(s + 2) == Tok::LBrace) {
            s += 3;
            ++ns_depth;
            scopes.push_back(0);
            continue;
        }
        usize e = decl_end(s);
        if (e <= s) e = s + 1;
        usize j = s, s0 = s;
        s = e;
        bool tmpl = false;
        while (kind(j) == Tok::KwTemplate && kind(j + 1) == Tok::Lt) j = skip_angles(j + 1), tmpl = true;
        if (int d = 0; tmpl && word(j, "requires"))
            for (usize q = j + 1; q < e; ++q) {
                d += nesting(t[q].kind);
                if (d == 0 && (t[q].kind == Tok::KwStruct || t[q].kind == Tok::KwClass)) {
                    j = q;
                    break;
                }
            }
        if (j >= e) continue;
        bool whole = true;
        bool cls_decl = t[j].kind == Tok::KwStruct || t[j].kind == Tok::KwClass || word(j, "union");
        int depth = 0, ang = 0;
        bool body = false;
        bool req_body = false;
        for (usize q = j; q + 2 < e && whole; ++q) {
            if (depth == 0 && t[q].kind == Tok::LBrace && q > j) {
                usize p = q - 1;
                if (t[p].kind == Tok::RParen)
                    for (int d2 = 0; p > j; --p)
                        if ((d2 += nesting(t[p].kind)) == 0) break;
                req_body = p > j && word(p - (t[p].kind == Tok::LParen ? 1 : 0), "requires");
            }
            body |= depth == 0 && t[q].kind == Tok::LBrace;
            depth += nesting(t[q].kind);
            if (depth != 0) continue;
            if ((ang += angle_nesting(t[q].kind)) > 0 && cls_decl) continue;
            Tok a = t[q + 1].kind;
            if (t[q].kind == Tok::RBrace && req_body) {
                req_body = false;
            } else if (t[q].kind == Tok::RBrace) {
                whole = a == Tok::Comma || a == Tok::LBrace || a == Tok::AmpAmp || a == Tok::PipePipe
                     || a == Tok::RParen || a == Tok::Semi || a == Tok::Gt;
            } else if (t[q].kind == Tok::Comma && ang <= 0 && (body || !cls_decl)) {
                usize r = q + 1;
                while (r < e && (t[r].kind == Tok::Star || t[r].kind == Tok::Amp || t[r].kind == Tok::AmpAmp)) ++r;
                Tok b = kind(r + 1);
                whole = kind(r) != Tok::Ident
                     || !(b == Tok::Assign || b == Tok::Semi || b == Tok::Comma || b == Tok::LParen || b == Tok::LBrack
                          || b == Tok::LBrace);
            }
        }
        if (!whole) continue;
        auto add = [&](u32 key, u8 cond = 0, bool cls = false) {
            if (!cond && !droppable_name(interner().name(key))) {
                if (gated) d.gate_keys.push_back(key);
                else if (demandable_name(interner().name(key))) d.demand.push_back(key);
                else return;
            }
            u8 nested = u8(contains(scopes, u8{1}) ? 2 : ns_depth > 0);
            if (!cond && !d.name.empty() && d.name.back() == key && d.range.back().second == s0 && !d.cond.back()
                && d.cls.back() == cls && d.nested.back() == nested) {
                d.range.back().second = e;
                return;
            }
            d.name.push_back(key);
            d.range.push_back({s0, e});
            d.cond.push_back(cond);
            d.cls.push_back(cls);
            d.nested.push_back(nested);
            d.trig.emplace_back();
        };
        auto root = [&](usize p) -> i64 {
            for (;;) {
                if (p > j && t[p - 1].kind == Tok::Tilde) --p;
                if (p < j + 2 || t[p - 1].kind != Tok::ColonColon) break;
                usize b = p - 2;
                if (t[b].kind == Tok::Gt || t[b].kind == Tok::Shr) {
                    b = angle_back(b, j);
                    if (b <= j) return -1;
                    --b;
                }
                if (t[b].kind != Tok::Ident) return -1;
                p = b;
            }
            return t[p].kind == Tok::Ident ? i64(t[p].sym) : -1;
        };
        bool semi = t[e - 1].kind == Tok::Semi;
        if (ns_gate) {
            add(t[j + 1].sym);
        } else if (word(j, "static_assert")) {
            if (semi) add(0, 1);
        } else if (t[j].kind == Tok::KwUsing) {
            bool op = false;
            for (usize q = j; q < e; ++q) op |= word(q, "operator") || t[q].kind == Tok::Comma;
            if (kind(j + 1) == Tok::Ident && kind(j + 2) == Tok::Assign && semi) add(t[j + 1].sym);
            else if (kind(j + 1) != Tok::KwNamespace && semi && !op && e - j >= 5 && t[e - 2].kind == Tok::Ident
                     && t[e - 3].kind == Tok::ColonColon)
                add(t[e - 2].sym);
        } else if (t[j].kind == Tok::KwTypedef) {
            bool plain = semi && e - j >= 3 && t[e - 2].kind == Tok::Ident;
            int ang = 0;
            for (usize q = j; q < e && plain; ++q) {
                ang += angle_nesting(t[q].kind);
                plain = !opens(t[q].kind) && (ang > 0 || t[q].kind != Tok::Comma);
            }
            if (plain) add(t[e - 2].sym);
        } else if (tmpl && word(j, "concept")) {
            if (kind(j + 1) == Tok::Ident && semi) add(t[j + 1].sym);
        } else if (t[j].kind == Tok::KwStruct || t[j].kind == Tok::KwClass || t[j].kind == Tok::KwEnum
                   || word(j, "union")) {
            usize q = j + 1;
            bool scoped = t[j].kind != Tok::KwEnum;
            if (!scoped && (kind(q) == Tok::KwClass || kind(q) == Tok::KwStruct)) ++q, scoped = true;
            Tok a = kind(q + 1);
            if (kind(q) != Tok::Ident || paren_word(q) || !semi) continue;
            usize brace = j;
            bool head = scoped && (a == Tok::Lt || a == Tok::Colon);
            while (brace < e && t[brace].kind != Tok::LBrace && t[brace].kind != Tok::LParen) ++brace;
            while (head && brace < e && t[brace].kind == Tok::LParen) {
                brace = match(brace) + 1;
                while (brace < e && t[brace].kind != Tok::LBrace && t[brace].kind != Tok::LParen) ++brace;
            }
            bool def = scoped && (a == Tok::LBrace || a == Tok::Colon || a == Tok::Lt || word(q + 1, "final"))
                    && brace < e && t[brace].kind == Tok::LBrace && match(brace) == e - 2;
            bool fwd = brace == e && (a == Tok::Semi || a == Tok::Lt || a == Tok::Colon);
            if (def || fwd) add(t[q].sym, 0, def);
        } else {
            int ang = 0;
            bool cexpr = false, paren_requires = false, tagged = false;
            for (usize q = j; q < e; ++q) {
                Tok x = t[q].kind;
                cexpr |= x == Tok::KwConstexpr;
                tagged |= x == Tok::KwStruct || x == Tok::KwClass || x == Tok::KwEnum || word(q, "union");
                if (word(q, "operator")) {
                    if (q > j && t[q - 1].kind == Tok::ColonColon) {
                        if (i64 key = root(q); key >= 0) add(u32(key));
                        break;
                    }
                    if (kind(q + 1) == Tok::StrLit && kind(q + 2) == Tok::Ident
                        && interner().name(t[q + 2].sym).starts_with("operator\"\"")) {
                        add(t[q + 2].sym);
                        break;
                    }
                    usize lp = q + 1;
                    while (lp < e && t[lp].kind != Tok::LParen) ++lp;
                    if (kind(lp + 1) == Tok::RParen && kind(lp + 2) == Tok::LParen) lp += 2;
                    usize rp = match(lp);
                    if (rp >= e) break;
                    add(0, 2);
                    bool start = true;
                    int pang = 0;
                    for (usize i = lp + 1; i < rp; ++i) {
                        Tok x2 = t[i].kind;
                        if (opens(x2)) {
                            i = match(i);
                            start = false;
                            continue;
                        }
                        pang += angle_nesting(x2);
                        if (pang <= 0 && x2 == Tok::Comma) {
                            start = true;
                            continue;
                        }
                        if (!start) continue;
                        if (x2 == Tok::KwConst || x2 == Tok::KwVolatile || x2 == Tok::KwTypename || x2 == Tok::KwStruct
                            || x2 == Tok::KwClass || x2 == Tok::KwEnum || x2 == Tok::ColonColon)
                            continue;
                        if (x2 == Tok::Ident) {
                            d.trig.back().push_back(t[i].sym);
                            if (kind(i + 1) == Tok::ColonColon) continue;
                        }
                        start = false;
                    }
                    break;
                }
                if (x == Tok::LBrack) {
                    q = match(q);
                } else if (x == Tok::LParen) {
                    if (ang > 0 || paren_word(q - 1)) {
                        paren_requires = requires_params(q);
                        q = match(q);
                        continue;
                    }
                    usize p = q - 1;
                    if (q > j && (t[p].kind == Tok::Gt || t[p].kind == Tok::Shr)) {
                        p = angle_back(p, j);
                        if (p <= j) break;
                        --p;
                    }
                    if (q > j && t[p].kind == Tok::Ident && !word(p, "asm") && !word(p, "__asm__"))
                        if (i64 key = root(p); key >= 0) add(u32(key));
                    break;
                } else if (x == Tok::LBrace
                           && (word(q - 1, "requires") || (kind(q - 1) == Tok::RParen && paren_requires))) {
                    q = match(q);
                } else if (ang <= 0 && (x == Tok::Assign || x == Tok::LBrace || x == Tok::Semi)) {
                    if (!cexpr || !semi || q == j || tagged) break;
                    if (x == Tok::LBrace && match(q) != e - 2) break;
                    usize p = q - 1;
                    if (t[p].kind == Tok::Gt || t[p].kind == Tok::Shr) {
                        p = angle_back(p, j);
                        if (p <= j) break;
                        --p;
                    }
                    if (t[p].kind == Tok::Ident)
                        if (i64 key = root(p); key >= 0) add(u32(key));
                    break;
                } else {
                    ang += angle_nesting(x);
                }
            }
        }
    }
}

struct SegSource {
    u8 kind = 0, cxx = 0, strict = 0;
    bool token_bodies = false;
    bool text_bodies = false;
    StringView names;
    LexResult lr;
    Vec<Vec<Token>> kept;
    static constexpr u32 body_str = 1u << 30;
    Vec<String> body_strings;
    const String& string(u32 i) const { return i >= body_str ? body_strings[i - body_str] : lr.strings[i]; }
    Droppable drop;
    Vec<Pair<u16, u32>> hooks;
    Vec<u32> hook_names;
    Vec<u32> hook_entities;
    const char* src = nullptr;
    u64 text_off = 0;
    Shared<MacroTable> predefined;
};

void take_hooks(SegSource& g) {
    Vec<Token>& t = g.lr.tokens;
    usize w = 0, hint = 0;
    for (usize i = 0; i < t.size();) {
        bool decl = i + 6 < t.size() && t[i].kind == Tok::LBrack && t[i + 1].kind == Tok::LBrack
            && t[i + 2].kind == Tok::Ident && t[i + 3].kind == Tok::ColonColon && t[i + 4].kind == Tok::Ident
            && t[i + 5].kind == Tok::LParen && interner().name(t[i + 2].sym) == "ftl"
            && t[i + 4].sym == S_hooks;
        if (!decl) {
            t[w++] = t[i++];
            continue;
        }
        g.hook_names.push_back(t[i + 2].sym);
        g.hook_names.push_back(t[i + 4].sym);
        usize k = i + 6;
        for (;; k += 4) {
            if (k + 3 >= t.size()) fatal(t[i].loc(), "malformed library hook declaration");
            const Token &h = t[k], &e = t[k + 2];
            usize id = h.kind == Tok::Ident ? hook_index(interner().name(h.sym), hint) : hook_count;
            hint = id + 1;
            Tok end = t[k + 3].kind;
            if (id == hook_count || t[k + 1].kind != Tok::Assign || e.kind != Tok::Ident
                || (end != Tok::Comma && end != Tok::RParen))
                fatal(h.loc(), "malformed library hook declaration");
            g.hooks.push_back({static_cast<u16>(id), e.sym});
            g.hook_names.push_back(h.sym);
            if (id < hook_names_begin && !hook_on_demand(id)) g.hook_entities.push_back(e.sym);
            if (end == Tok::RParen) break;
        }
        if (k + 6 >= t.size() || t[k + 4].kind != Tok::RBrack || t[k + 5].kind != Tok::RBrack)
            fatal(t[i].loc(), "malformed library hook declaration");
        i = t[k + 6].kind == Tok::Semi ? k + 7 : k + 6;
    }
    t.resize(w);
}

#endif
String bitg_ll(StringView n) {
    return n == "__builtin_popcountg" || n == "__builtin_clzg" || n == "__builtin_ctzg"
             ? String(n.substr(0, n.size() - 1)) + "ll" : String();
}
#if defined(FTLC_MKIMAGE)

void record_uses(SegSource& g, const Vec<u8>& is_key) {
    Droppable& d = g.drop;
    LexResult lr = g.lr;
    const Vec<Token>& t = g.lr.tokens;
    auto declared = [](const Vec<Token>& toks, usize i) {
        if (i == 0 || i + 1 >= toks.size()) return false;
        if (toks[i + 1].kind == Tok::LParen) {
            usize j = matching_close(toks, i + 1, Tok::LParen, Tok::RParen);
            while (++j < toks.size() && (toks[j].kind == Tok::KwConst || toks[j].kind == Tok::Ident))
                if (toks[j].kind == Tok::Ident && toks[j].sym == S_requires) {
                    for (int depth = 0; ++j < toks.size();) {
                        Tok k = toks[j].kind;
                        depth += k == Tok::LParen ? 1 : k == Tok::RParen ? -1 : 0;
                        if (depth == 0 && (k == Tok::LBrace || k == Tok::LazyBody || k == Tok::Semi)) break;
                    }
                    break;
                }
            if (j >= toks.size() || (toks[j].kind != Tok::LBrace && toks[j].kind != Tok::LazyBody)) return false;
        } else if (toks[i + 1].kind != Tok::Assign) {
            return false;
        }
        switch (toks[i - 1].kind) {
            case Tok::Ident:    case Tok::KwInt:   case Tok::KwLong:     case Tok::KwShort:
            case Tok::KwChar:   case Tok::KwBool:  case Tok::KwUnsigned: case Tok::KwSigned:
            case Tok::KwDouble: case Tok::KwFloat: case Tok::KwAuto:     case Tok::Amp:
            case Tok::Star: return true;
            default: return false;
        }
    };
    auto member = [](const Vec<Token>& toks, usize i) {
        if (i > 1 && toks[i - 1].kind == Tok::KwTemplate) --i;
        return i > 1
            && (toks[i - 1].kind == Tok::Dot
                || (toks[i - 1].kind == Tok::Arrow && toks[i - 2].kind == Tok::Ident && toks[i - 2].sym == S_this));
    };
    auto builtin_of = [&](u32 sym) -> u32 {
        StringView n = interner().name(sym);
        if (n.size() <= 10 || !n.starts_with("__builtin_")) return 0;
        String ll = bitg_ll(n);
        u32 x = interner().intern(ll.empty() ? String(n.substr(10)) : ll);
        return x < is_key.size() && is_key[x] ? x : 0;
    };
    auto starts_class = [](const Vec<Token>& toks, usize b, usize i) {
        for (int angle = 0; i-- > b;) {
            Tok k = toks[i].kind;
            if (k == Tok::Semi || k == Tok::LBrace || k == Tok::RBrace || k == Tok::Assign || k == Tok::LazyBody)
                return false;
            angle -= angle_nesting(k);
            if (angle == 0 && (k == Tok::KwStruct || k == Tok::KwClass || (k == Tok::Ident && toks[i].sym == S_union)))
                return i == b || toks[i - 1].kind != Tok::KwEnum;
        }
        return false;
    };
    auto prototype = [](const Vec<Token>& toks, usize b, usize i) {
        if (i == b || i + 1 >= toks.size() || toks[i + 1].kind != Tok::LParen) return false;
        Tok p = toks[i - 1].kind;
        if (p != Tok::Ident && p != Tok::Amp && p != Tok::Star && p != Tok::AmpAmp && p != Tok::KwInt
            && p != Tok::KwLong && p != Tok::KwBool && p != Tok::KwChar && p != Tok::KwAuto)
            return false;
        usize j = matching_close(toks, i + 1, Tok::LParen, Tok::RParen);
        while (++j < toks.size() && (toks[j].kind == Tok::KwConst || toks[j].kind == Tok::Ident)) {}
        if (j >= toks.size() || toks[j].kind != Tok::Semi) return false;
        for (usize k = i; k-- > b;) {
            Tok x = toks[k].kind;
            if (x == Tok::Semi || x == Tok::LBrace || x == Tok::RBrace || x == Tok::Colon) break;
            if (x == Tok::Assign || (x == Tok::Ident && toks[k].sym == S_friend)) return false;
        }
        return true;
    };
    auto type_end = [](Tok k) {
        return k == Tok::Ident || k == Tok::Star || k == Tok::Amp || k == Tok::AmpAmp || k == Tok::Gt || k == Tok::Shr
            || k == Tok::KwInt || k == Tok::KwLong || k == Tok::KwShort || k == Tok::KwChar || k == Tok::KwBool
            || k == Tok::KwUnsigned || k == Tok::KwSigned || k == Tok::KwDouble || k == Tok::KwFloat
            || k == Tok::KwVoid || k == Tok::KwBool2 || k == Tok::KwAuto || k == Tok::KwConst;
    };
    UnorderedMap<u32, Vec<u32>> lazy_params;
    Vec<u32> params;
    auto parameters = [&](const Vec<Token>& toks, usize b, usize i) -> usize {
        if (i == b || i + 1 >= toks.size() || toks[i + 1].kind != Tok::LParen || !type_end(toks[i - 1].kind)) return 0;
        usize j = matching_close(toks, i + 1, Tok::LParen, Tok::RParen);
        usize k = j;
        while (++k < toks.size() && (toks[k].kind == Tok::KwConst || toks[k].kind == Tok::KwNoexcept || toks[k].kind == Tok::Ident)) {}
        if (k >= toks.size()) return 0;
        Tok after = toks[k].kind;
        if (after != Tok::LBrace && after != Tok::LazyBody && after != Tok::Semi) return 0;
        if (after == Tok::Semi) {
            usize s = i;
            while (s > b && (type_end(toks[s - 1].kind) || toks[s - 1].kind == Tok::ColonColon
                             || toks[s - 1].kind == Tok::Lt || toks[s - 1].kind == Tok::Comma))
                --s;
            Tok p = s > b ? toks[s - 1].kind : Tok::Semi;
            if (p != Tok::Semi && p != Tok::LBrace && p != Tok::RBrace && p != Tok::LazyBody && p != Tok::KwExtern
                && p != Tok::KwStatic && p != Tok::KwInline)
                return 0;
        }
        usize n0 = params.size();
        bool in_default = false, typed = false;
        for (usize q = i + 2, depth = 0; q < j; ++q) {
            Tok x = toks[q].kind;
            if (x == Tok::LParen || x == Tok::LBrack || x == Tok::LBrace) ++depth;
            else if ((x == Tok::RParen || x == Tok::RBrack || x == Tok::RBrace) && depth) --depth;
            if (depth) continue;
            if (x == Tok::Comma) in_default = typed = false;
            else if (x == Tok::Assign) in_default = true;
            Tok next = toks[q + 1].kind;
            if (x == Tok::Ident && typed && !in_default && type_end(toks[q - 1].kind) && toks[q - 1].kind != Tok::KwConst
                && (next == Tok::Comma || next == Tok::Assign || next == Tok::LBrack || q + 1 == j))
                params.push_back(toks[q].sym);
            typed |= type_end(x) && x != Tok::Star && x != Tok::Amp && x != Tok::AmpAmp;
        }
        if (params.size() == n0) return 0;
        if (after == Tok::LazyBody) {
            Vec<u32>& lp = lazy_params[u32(toks[k].ival)];
            lp.insert(lp.end(), params.begin() + n0, params.end());
        }
        if (after != Tok::LBrace) return k + 1;
        return matching_close(toks, k, Tok::LBrace, Tok::RBrace);
    };
    Vec<u8> braces;
    auto note = [&](const Vec<Token>& toks, usize b, usize e, Vec<u32>& out, const Vec<u32>* outer = nullptr) {
        braces.clear();
        params.clear();
        usize params_end = 0;
        for (usize i = b; i < e; ++i) {
            if (toks[i].kind == Tok::LBrace) braces.push_back(starts_class(toks, b, i));
            else if (toks[i].kind == Tok::RBrace && !braces.empty()) braces.pop_back();
            if (toks[i].kind != Tok::Ident) continue;
            if (i >= params_end) params.clear();
            if (usize end = parameters(toks, b, i)) params_end = max(params_end, end);
            if (declared(toks, i) || member(toks, i)) continue;
            if (i == b || toks[i - 1].kind != Tok::ColonColon) {
                if (i < params_end && contains(params, toks[i].sym)) continue;
                if (outer && contains(*outer, toks[i].sym)) continue;
            }
            if (!braces.empty() && braces.back() && prototype(toks, b, i)) continue;
            static constexpr StringView on_demand = "__ftl_od_";
            if (g.kind == 1 && interner().name(toks[i].sym).starts_with(on_demand)) continue;
            if (toks[i].sym < is_key.size() && is_key[toks[i].sym]) out.push_back(toks[i].sym);
            else if (u32 x = builtin_of(toks[i].sym)) out.push_back(x);
        }
    };
    Vec<Token> body;
    auto* macros = g.lr.lazy_macros ? &std::static_pointer_cast<MacroTable>(g.lr.lazy_macros)->all() : nullptr;
    UnorderedMap<u32, Vec<u32>> macro_keys;
    auto through_macros = [&](const Vec<Token>& toks, Vec<u32>& out) {
        if (!macros) return;
        Vec<u32> work, seen;
        for (const Token& x : toks)
            if (x.kind == Tok::Ident && macros->contains(x.sym)) work.push_back(x.sym);
        while (!work.empty()) {
            u32 m = take_back(work);
            if (contains(seen, m)) continue;
            seen.push_back(m);
            auto [it, fresh] = macro_keys.try_emplace(m);
            const Vec<Token>& mb = macros->find(m)->second.body;
            if (fresh) note(mb, 0, mb.size(), it->second);
            out.insert(out.end(), it->second.begin(), it->second.end());
            for (const Token& x : mb)
                if (x.kind == Tok::Ident && macros->contains(x.sym)) work.push_back(x.sym);
        }
    };
    auto names_in = [&](usize b, usize e, Vec<u32>& out) {
        note(t, b, e, out);
        for (usize i = b; i < e; ++i) {
            if (t[i].kind != Tok::LazyBody) continue;
            u32 idx = u32(t[i].ival);
            auto lp = lazy_params.find(idx);
            Vec<u32> outer = lp != lazy_params.end() ? lp->second : Vec<u32>{};
            if (idx < g.kept.size() && !g.kept[idx].empty()) {
                note(g.kept[idx], 0, g.kept[idx].size(), out, &outer);
                through_macros(g.kept[idx], out);
            } else {
                body.clear();
                lex_lazy_body(lr, idx, body);
                note(body, 0, body.size(), out, &outer);
                through_macros(body, out);
            }
        }
    };
    d.uses.assign(d.name.size(), {});
    usize at = 0;
    for (usize k = 0; k < d.name.size(); ++k) {
        names_in(d.range[k].first, d.range[k].second, d.uses[k]);
        sort_unique(d.uses[k]);
        if (!d.cond[k]) d.uses[k].erase(std::remove(d.uses[k].begin(), d.uses[k].end(), d.name[k]), d.uses[k].end());
        if (d.cond[k] == 1) d.trig[k] = d.uses[k];
        names_in(at, d.range[k].first, d.always);
        at = d.range[k].second;
    }
    names_in(at, t.size(), d.always);
    for (u32 sym : g.hook_names)
        if (sym < is_key.size() && is_key[sym]) d.always.push_back(sym);
    sort_unique(d.always);
}

void check_demand_records(const Vec<SegSource>& segs) {
    for (const SegSource& h : segs)
        for (auto [id, entity] : h.hooks) {
            if (!hook_on_demand(id)) continue;
            auto world = [&](const SegSource& g) { return g.cxx == h.cxx && g.strict == h.strict; };
            Vec<u32> keys = {entity};
            for (usize i = 0; i < keys.size(); ++i)
                for (const SegSource& g : segs) {
                    if (!world(g)) continue;
                    const Droppable& d = g.drop;
                    u32 key = keys[i] & ~by_runtime;
                    for (usize k = 0; k < d.name.size(); ++k) {
                        if (d.cond[k] || d.name[k] != key || (keys[i] != key && d.nested[k] == 2)) continue;
                        if (std::binary_search(d.pinned.begin(), d.pinned.end(), key)) continue;
                        if (d.nested[k])
                            fatal("library image: '{}', a record the on-demand hook class '{}' names, is inside a "
                                  "namespace", String(interner().name(key)),
                                  String(interner().name(entity)));
                        for (u32 u : d.uses[k])
                            if (u32 w = g.kind != 1 ? u | by_runtime : u; !contains(keys, w))
                                keys.push_back(w);
                    }
                }
            Vec<u32> pins;
            for (const SegSource& g : segs)
                if (world(g)) pins.insert(pins.end(), g.drop.pinned.begin(), g.drop.pinned.end());
            for (const SegSource& g : segs) {
                if (!world(g)) continue;
                const Droppable& d = g.drop;
                for (usize k = 0; k < d.name.size(); ++k)
                    for (u32 u : d.trig[k])
                        if (d.cond[k] && d.nested[k] && contains(keys, u) && !contains(pins, u))
                            fatal("library image: '{}', a record the on-demand hook class '{}' names, triggers a "
                                  "conditional record inside a namespace", String(interner().name(u)),
                                  String(interner().name(entity)));
            }
            for (const SegSource& g : segs)
                for (u32 w : g.drop.gate_words)
                    if (world(g) && (contains(keys, w) || contains(keys, w | by_runtime)))
                        fatal("library image: the on-demand hook class '{}' names the gate word '{}'",
                              String(interner().name(entity)), String(interner().name(w)));
            if (debug_env().image_records)
            {
                std::fprintf(stderr, "demand %s: %zu names:", String(interner().name(entity)).c_str(), keys.size());
                for (u32 k : keys) std::fprintf(stderr, " %s", String(interner().name(k & ~by_runtime)).c_str());
                std::fprintf(stderr, "\n");
            }
        }
}

void pick_demand_keys(Vec<SegSource>& segs) {
    for (SegSource& g : segs)
        if (g.kind != 1 && g.cxx)
            for (usize k = 0; k < g.drop.name.size(); ++k) {
                if (g.drop.cond[k]) continue;
                StringView key = interner().name(g.drop.name[k]);
                bool builtin = false;
                for (usize q = g.drop.range[k].first; q < g.drop.range[k].second && !builtin; ++q) {
                    StringView w = g.lr.tokens[q].kind == Tok::Ident ? interner().name(g.lr.tokens[q].sym) : StringView();
                    builtin = w.size() == key.size() + 10 && w.starts_with("__builtin_") && w.ends_with(key);
                }
                if (builtin) g.drop.in_place.push_back(g.drop.name[k]);
            }
    for (u8 cxx : {0, 1})
        for (u8 strict : {0, 1}) {
            auto world = [&](const SegSource& g) { return g.cxx == cxx && g.strict == strict; };
            struct User {
                u32 key;
                bool rt, ns;
            };
            UnorderedMap<u32, Vec<User>> users;
            constexpr u32 everywhere = ~0u;
            UnorderedMap<u32, Vec<u32>> bad, bad_rt;
            Vec<Pair<u32, bool>> todo;
            auto add = [](Vec<u32>& to, const Vec<u32>& from) {
                if (!to.empty() && to.back() == everywhere) return false;
                if (!from.empty() && from.back() == everywhere) {
                    to = {everywhere};
                    return true;
                }
                usize n = to.size();
                for (u32 s : from)
                    if (!contains(to, s)) to.push_back(s);
                if (to.size() == n) return false;
                sort(to);
                return true;
            };
            auto pin = [&](u32 k, bool rt, const Vec<u32>& why) {
                if (add(bad[k], why)) todo.push_back({k, false});
                if (rt && add(bad_rt[k], why)) todo.push_back({k, true});
            };
            auto source = [&](const SegSource& g) {
                bool own = g.kind == 1 && g.names.find("ftl/") != StringView::npos;
                for (StringView n : split(g.names, ' '))
                    own &= n.empty() || n.starts_with("ftl/");
                return Vec<u32>{own ? u32(&g - segs.data()) : everywhere};
            };
            UnorderedSet<u32> hooked;
            for (const SegSource& g : segs)
                if (world(g)) hooked.insert(g.hook_entities.begin(), g.hook_entities.end());
            for (SegSource& g : segs) {
                if (!world(g)) continue;
                for (usize k = 0; k < g.drop.name.size(); ++k)
                    if (!g.drop.cond[k] && hooked.contains(g.drop.name[k])) {
                        g.drop.demand.push_back(g.drop.name[k]);
                        if (g.kind != 1) pin(g.drop.name[k], true, {everywhere});
                    }
            }

            for (const SegSource& g : segs) {
                if (!world(g)) continue;
                const Droppable& d = g.drop;
                const Vec<u32> here = source(g);
                for (usize k = 0; k < d.name.size(); ++k) {
                    if (d.cond[k]) {
                        for (u32 t : d.trig[k]) {
                            if (d.nested[k]) pin(t, false, here);
                            for (u32 u : d.uses[k]) users[u].push_back({t, false, true});
                        }
                        continue;
                    }
                    if (d.nested[k]) pin(d.name[k], d.nested[k] == 1, here);
                    for (u32 u : d.uses[k]) users[u].push_back({d.name[k], g.kind != 1, d.nested[k] == 2});
                }
                for (u32 w : d.gate_words) pin(w, true, here);
            }
            UnorderedSet<u32> candidates;
            for (const SegSource& g : segs)
                if (world(g)) candidates.insert(g.drop.demand.begin(), g.drop.demand.end());
            while (!todo.empty()) {
                auto [b, rt] = take_back(todo);
                auto it = users.find(b);
                if (it == users.end() || candidates.contains(b)) continue;
                const Vec<u32> why = (rt ? bad_rt : bad)[b];
                for (const User& u : it->second)
                    if (u.rt == rt) pin(u.key, rt || !u.ns, why);
            }
            for (SegSource& g : segs) {
                if (!world(g)) continue;
                Droppable& d = g.drop;
                sort_unique(d.demand);
                usize w = 0;
                for (u32 key : d.demand) {
                    auto it = bad.find(key);
                    if (it == bad.end()) {
                        d.demand[w++] = key;
                        continue;
                    }
                    d.pinned.push_back(key);
                    Vec<StringView> sections;
                    bool always = false;
                    for (u32 s : it->second) {
                        always |= s == everywhere || segs[s].names == g.names;
                        if (!always) sections.push_back(segs[s].names);
                    }
                    if (always) {
                        d.always.push_back(key);
                    } else {
                        sort_unique(sections);
                        d.cond_pins.push_back({key, std::move(sections)});
                    }
                }
                d.demand.resize(w);
                sort_unique(d.always);
            }
        }
}

void dump_records(const SegSource& g, bool all) {
    const Droppable& d = g.drop;
    usize in_recs = 0;
    for (auto& r : d.range) in_recs += r.second - r.first;
    std::fprintf(stderr, "segment %d %s'%.*s': %zu tokens, %zu in %zu records, always names %zu keys\n", g.kind,
                 g.cxx ? "" : "(C) ", int(g.names.size()), g.names.data(), g.lr.tokens.size(), in_recs,
                 d.name.size(), d.always.size());
    if (!all) return;
    auto name = [](u32 sym) { return String(interner().name(sym)); };
    auto run = [&](const char* what, usize b, usize e, usize limit) {
        if (b >= e) return;
        std::fprintf(stderr, "  %s %zu:", what, e - b);
        for (usize i = b; i < e && i < b + limit; ++i) {
            const Token& x = g.lr.tokens[i];
            std::fprintf(stderr, " %s", x.kind == Tok::Ident ? name(x.sym).c_str() : token_name(x.kind));
        }
        std::fprintf(stderr, "\n");
    };
    usize at = 0;
    for (usize k = 0; k < d.name.size(); ++k) {
        run("always", at, d.range[k].first, 30);
        run(d.cond[k] ? "rec ?" : ("rec " + name(d.name[k])).c_str(), d.range[k].first, d.range[k].second, 14);
        at = d.range[k].second;
    }
    run("always", at, g.lr.tokens.size(), 30);
    std::fprintf(stderr, "  gate keys:");
    for (u32 u : d.gate_keys) std::fprintf(stderr, " %s", name(u).c_str());
    std::fprintf(stderr, "\n  always keys:");
    for (u32 u : d.always) std::fprintf(stderr, " %s", name(u).c_str());
    std::fprintf(stderr, "\n");
}

struct BodyPool {
    String data;
    UnorderedMap<String, u32> at;
    u32 add(const String& enc) {
        auto [it, fresh] = at.try_emplace(enc, u32(data.size()));
        if (fresh) data += enc;
        return it->second;
    }
};

void write_macro_table(Writer& w, MacroTable* t, bool spellings, const Vec<u32>& at_new) {
    Vec<Pair<u32, const Macro*>> ms;
    for (auto& [sym, m] : t->all()) ms.push_back({sym, &m});
    sort(ms, [](const auto& a, const auto& b) { return a.first < b.first; });
    w.put_u32(u32(ms.size()));
    Writer r;
    for (auto& [sym, m] : ms) {
        w.put_u32(sym);
        w.put_u32(u32(r.out.size()));
        r.put_u32(sym);
        r.put_u8(m->function_like ? 1 : 0);
        r.put_u8(m->variadic ? 1 : 0);
        r.put_u32(u32(m->params.size()));
        for (u32 p : m->params) r.put_u32(p);
        Vec<Token> body = m->body;
        for (Token& x : body)
            if (x.kind == Tok::StrLit || x.kind == Tok::PPNumber) x.str = at_new[x.str];
        r.put_u32(u32(body.size()));
        r.tokens(body);
        if (!spellings) continue;
        u32 n = 0;
        for (const Token& x : m->body) n += x.spelling != 0;
        r.put_u32(n);
        for (usize k = 0; k < m->body.size(); ++k)
            if (m->body[k].spelling) r.put_u32(u32(k)), r.put_u32(at_new[m->body[k].spelling - 1]);
    }
    w.put_u32(u32(r.out.size()));
    w.out.append(r.out);
}

String segment_body(const SegSource& g, BodyPool& pool, const Vec<u8>& demand_any) {
    const LexResult& lr = g.lr;
    const Droppable& d = g.drop;
    Writer w;
    w.put_u32(u32(lr.tokens.size()));
    Writer f;
    usize nrec = d.name.size();
    Vec<Pair<usize, usize>> chunks;
    Vec<u32> always_chunks, rec_chunk(nrec);
    usize at = 0;
    for (usize k = 0; k < nrec; ++k) {
        if (d.range[k].first > at) {
            always_chunks.push_back(u32(chunks.size()));
            chunks.push_back({at, d.range[k].first});
        }
        rec_chunk[k] = u32(chunks.size());
        chunks.push_back(d.range[k]);
        at = d.range[k].second;
    }
    always_chunks.push_back(u32(chunks.size()));
    chunks.push_back({at, lr.tokens.size()});
    f.put_u32(u32(nrec));
    Writer rp;
    for (usize k = 0; k < nrec; ++k) {
        f.put_u32(d.cond[k] ? ~0u : d.name[k]);
        f.put_u32(u32(rp.out.size()));
        f.put_u32(rec_chunk[k]);
        if (d.cond[k]) {
            rp.put_u32(u32(d.trig[k].size()));
            for (u32 u : d.trig[k]) rp.put_u32(u);
        }
        u32 flags = (!d.cond[k] && d.nested[k] == 2 ? in_namespace : 0) | (g.kind != 1 ? from_runtime : 0);
        rp.put_u32(u32(d.uses[k].size()) | flags);
        for (u32 u : d.uses[k]) rp.put_u32(u);
    }
    f.put_u32(u32(rp.out.size()));
    f.out += rp.out;
    u32 ncond = 0;
    for (usize k = 0; k < nrec; ++k) ncond += d.cond[k] != 0;
    f.put_u32(ncond);
    for (usize k = 0; k < nrec; ++k)
        if (d.cond[k]) f.put_u32(u32(k));
    f.put_u32(u32(d.always.size()));
    for (u32 u : d.always) f.put_u32(u);
    f.put_u32(u32(d.gate_words.size()));
    for (u32 u : d.gate_words) f.put_u32(u);
    f.put_u32(u32(d.gate_words.empty() ? 0 : d.gate_keys.size()));
    if (!d.gate_words.empty())
        for (u32 u : d.gate_keys) f.put_u32(u);
    f.put_u32(u32(g.hooks.size()));
    for (auto [h, sym] : g.hooks) f.put_u32(h), f.put_u32(sym);
    f.put_u32(u32(d.demand.size()));
    for (u32 u : d.demand) f.put_u32(u);
    usize room = 0;
    for (usize k = 0; k < nrec; ++k)
        if (!d.cond[k] && d.name[k] < demand_any.size() && demand_any[d.name[k]])
            room += d.range[k].second - d.range[k].first;
    f.put_u32(u32(room));
    f.put_u32(u32(d.in_place.size()));
    for (u32 u : d.in_place) f.put_u32(u);
    f.put_u32(u32(d.cond_pins.size()));
    for (const auto& [key, sections] : d.cond_pins) {
        f.put_u32(key);
        f.put_u32(u32(sections.size()));
        for (StringView n : sections) f.str(n);
    }
    Vec<Token> toks = lr.tokens;
    Vec<u32> at_new(lr.strings.size(), ~0u);
    auto named = [&](const Token& x) {
        if (x.kind == Tok::StrLit || x.kind == Tok::PPNumber) at_new[x.str] = 0;
        if (x.spelling) at_new[x.spelling - 1] = 0;
    };
    for (const Token& x : toks) named(x);
    Vec<MacroTable*> tables;
    if (lr.lazy_macros) tables.push_back(std::static_pointer_cast<MacroTable>(lr.lazy_macros).get());
    if (g.kind == 0) tables.push_back(g.predefined.get());
    for (MacroTable* t : tables)
        for (auto& [sym, m] : t->all())
            for (const Token& x : m.body) named(x);
    if (g.kind == 0)
        for (u32 k = g.predefined->str_from; k < g.predefined->str_to; ++k) at_new[k] = 0;
    Vec<const String*> strings;
    for (usize k = 0; k < at_new.size(); ++k)
        if (at_new[k] == 0) at_new[k] = u32(strings.size()), strings.push_back(&lr.strings[k]);
    for (Token& x : toks)
        if (x.kind == Tok::StrLit || x.kind == Tok::PPNumber) x.str = at_new[x.str];
    f.put_u32(u32(always_chunks.size()));
    for (u32 c : always_chunks) f.put_u32(c);
    f.put_u32(u32(chunks.size()));
    String data;
    for (auto& r : chunks) {
        Writer cw;
        cw.tokens(toks.data() + r.first, r.second - r.first, true);
        data += cw.out;
        f.put_u32(u32(r.second - r.first));
        f.put_u32(u32(data.size()));
    }
    f.out += data;
    w.str(f.out);
    w.put_u32(u32(strings.size()));
    for (const String* s : strings) w.str(*s);
    w.put_u32(u32(lr.lazy.size()));
    Writer sw;
    for (usize k = 0; k < lr.lazy.size(); ++k) {
        const LexResult::LazySpan& sp = lr.lazy[k];
        const Vec<Token>* toks = g.token_bodies && !g.kept[k].empty() ? &g.kept[k] : nullptr;
        if (toks && g.text_bodies) {
            String text;
            for (const Token& x : *toks) text += (text.empty() ? "" : " ") + spell_token(g.lr, x);
            for (u32 v : {0u, u32(text.size()), sp.line, sp.col, 0u, pool.add(text)}) w.put_u32(v);
            for (u32 v : {u32(text.size()), 0u, 0u}) w.put_u32(v);
            continue;
        }
        u64 off = toks ? 0 : u64(sp.begin - lr.lazy_src) + g.text_off;
        if (!toks && std::memcmp(g.src + off, sp.begin, sp.len) != 0) fatal("library image: a lazy span is misplaced");
        w.put_u32(u32(off));
        w.put_u32(sp.len);
        w.put_u32(sp.line);
        w.put_u32(sp.col);
        if (!toks) {
            for (int q = 0; q < 5; ++q) w.put_u32(0);
            continue;
        }
        Vec<Token> b = *toks;
        Vec<u32> local;
        UnorderedMap<u32, u32> renum;
        for (Token& x : b)
            if (x.kind == Tok::StrLit || x.kind == Tok::PPNumber) {
                auto [it, fresh] = renum.try_emplace(x.str, u32(local.size()));
                if (fresh) local.push_back(x.str);
                x.ival = it->second;
            }
        Writer tw;
        tw.tokens(b);
        w.put_u32(u32(b.size()));
        w.put_u32(pool.add(tw.out));
        w.put_u32(u32(tw.out.size()));
        w.put_u32(u32(sw.out.size()));
        w.put_u32(u32(local.size()));
        for (u32 q : local) sw.str(g.string(q));
    }
    w.str(sw.out);
    w.put_u64(lr.lazy_bytes);
    w.put_u8(lr.lazy_macros ? 1 : 0);
    if (lr.lazy_macros) write_macro_table(w, std::static_pointer_cast<MacroTable>(lr.lazy_macros).get(), false, at_new);
    if (g.kind == 0) {
        auto kept_before = [&](u32 k) { return u32(std::count_if(at_new.begin(), at_new.begin() + k, [](u32 v) { return v != ~0u; })); };
        w.put_u32(kept_before(g.predefined->str_from)), w.put_u32(kept_before(g.predefined->str_to));
        w.put_u8(g.predefined->ldbl);
        write_macro_table(w, g.predefined.get(), true, at_new);
    }
    return w.out;
}

#endif
}

Vec<Pair<StringView, StringView>> prelude_sections() {
    Vec<Pair<StringView, StringView>> r;
    StringView pre(prelude_source);
    usize pos = 0;
    while (pos < pre.size()) {
        usize start = pre.find("//@section", pos);
        if (start == StringView::npos) break;
        usize eol = pre.find('\n', start);
        if (eol == StringView::npos) eol = pre.size();
        usize next = pre.find("//@section", eol);
        if (next == StringView::npos) next = pre.size();
        r.push_back({pre.substr(start + 10, eol - start - 10), pre.substr(eol, next - eol)});
        pos = next;
    }
    return r;
}

bool prelude_section_wanted(StringView names, const Vec<StringView>& headers, bool all) {
    bool library = names.contains("ftl/") && !names.contains("ftl/debug.h") && !names.contains("ftl/sha256.h");
    if (all && !library && names.find('&') == StringView::npos) return true;
    usize k = 0;
    while (k < names.size()) {
        while (k < names.size() && names[k] == ' ') ++k;
        usize e = names.find(' ', k);
        if (e == StringView::npos) e = names.size();
        StringView n = names.substr(k, e - k);
        k = e;
        if (n.starts_with("?")) continue;
        if (n.starts_with("&")) {
            if (!contains(headers, n)) return false;
            if (all) return true;
            continue;
        }
        if (n == "*") return true;
        for (StringView h : headers)
            if (h == n) return true;
    }
    return false;
}

namespace {

#if defined(FTLC_MKIMAGE)
Vec<Pair<StringView, StringView>> plugin_supports() {
    Vec<Pair<StringView, StringView>> v;
    for (const PluginSupportText* p = PluginSupportText::first; p; p = p->next) v.push_back({p->name, p->text});
    sort(v);
    return v;
}
#endif

const u8* support_at = nullptr;
const u8* support_end = nullptr;
u32 support_nsym = 0;

}

#if defined(FTLC_MKIMAGE)
String build_library_image() {
    if (compute_source_hash() != lib_source_hash)
        fatal("library image: lib_source_hash does not match the embedded sources");
    init_keywords();
    StringView rt(runtime_source);
    auto sections = prelude_sections();
    auto section_offset = [](StringView text) -> u64 {
        usize at = StringView(prelude_source).find(text);
        if (at == StringView::npos) fatal("library image: a prelude section is not in the prelude");
        return at;
    };
    Vec<SegSource> segs;
    usize rt_tokens[2][2];
    Shared<void> rt_macros[2][2];
    for (int cxx = 0; cxx < 2; ++cxx)
        for (int strict = 0; strict < 2; ++strict) {
            lex_options.cxx = cxx;
            lex_options.strict_std = strict;
            SegSource& g = segs.emplace_back();
            g.kind = 0, g.cxx = u8(cxx), g.strict = u8(strict);
            g.src = runtime_source;
            lex(rt, g.lr, true);
            rt_tokens[cxx][strict] = g.lr.tokens.size();
            take_hooks(g);
            collapse_expanded_bodies(g.lr, g.kept);
            find_c_records(g.lr, true, g.drop, true);
            rt_macros[cxx][strict] = g.lr.lazy_macros;
            g.predefined = predefined_core_table(g.lr);
        }
    for (int strict = 0; strict < 2; ++strict)
        for (int cxx = 1; cxx >= 0; --cxx) {
            lex_options.cxx = cxx;
            lex_options.strict_std = strict;
            for (auto& [names, text] : sections) {
                bool c = names.starts_with("-c");
                if (!cxx && !c) continue;
                SegSource& g = segs.emplace_back();
                g.kind = 1, g.cxx = u8(cxx), g.strict = u8(strict);
                g.names = names;
                g.token_bodies = true;
                g.src = prelude_source;
                g.text_off = section_offset(text);
                if (c) {
                    g.text_bodies = true;
                    lex(text, g.lr, true);
                    take_hooks(g);
                    collapse_expanded_bodies(g.lr, g.kept);
                    find_c_records(g.lr, names.starts_with("-cr "), g.drop);
                } else {
                    lex(text, g.lr);
                    take_hooks(g);
                    for (usize at = names.find('?'); at != StringView::npos; at = names.find('?', at + 1)) {
                        usize e = names.find(' ', at);
                        StringView w = names.substr(at + 1, (e == StringView::npos ? names.size() : e) - at - 1);
                        g.drop.gate_words.push_back(interner().intern(w));
                    }
                    find_cxx_records(g.lr, g.drop, !g.drop.gate_words.empty());
                }
                g.kept.resize(g.lr.lazy.size());
            }
        }
    if (StringView(prelude_source).find("__FTL_X87_LONG_DOUBLE") != StringView::npos
        || StringView(prelude_source).find("LDBL_") != StringView::npos)
        fatal("library image: the prelude depends on the x87 long double (its sections are stored once)");
    Vec<Pair<usize, usize>> x87_text;
    Vec<Pair<u32, u32>> x87_lines;
    for (usize at = rt.find("#ifdef __FTL_X87_LONG_DOUBLE"); at != StringView::npos;
         at = rt.find("#ifdef __FTL_X87_LONG_DOUBLE", at + 1)) {
        usize end = rt.find("\n#endif", at);
        if (end == StringView::npos || rt.substr(at + 1, end - at).find("\n#if") != StringView::npos)
            fatal("library image: an x87 block has no #endif of its own");
        auto line_of = [&](usize off) { return u32(1 + std::count(rt.begin(), rt.begin() + off, '\n')); };
        x87_text.push_back({at, end});
        x87_lines.push_back({line_of(at), line_of(end + 1)});
    }
    auto in_x87 = [&](u32 line) {
        for (auto& [b, e] : x87_lines)
            if (line > b && line < e) return true;
        return false;
    };
    bool x87_was = x87_long_double;
    x87_long_double = true;
    Vec<SegSource> layers;
    for (int cxx = 0; cxx < 2 && target_long_double == LongDouble::X87; ++cxx)
        for (int strict = 0; strict < 2; ++strict) {
            lex_options.cxx = cxx;
            lex_options.strict_std = strict;
            LexResult full;
            lex(rt, full, true);
            for (const LexResult::LazySpan& sp : full.lazy)
                for (auto& [b, e] : x87_text)
                    if (rt.data() + b >= sp.begin && rt.data() + b < sp.begin + sp.len)
                        fatal("library image: an x87 block inside a function body");
            SegSource& g = layers.emplace_back();
            g.kind = 2, g.cxx = u8(cxx), g.strict = u8(strict);
            g.token_bodies = true;
            g.src = runtime_source;
            LexResult& layer = g.lr;
            layer.lazy_src = full.lazy_src;
            for (const Token& t : full.tokens) {
                if (t.kind != Tok::Eof && !in_x87(t.line)) continue;
                Token x = t;
                if (t.kind == Tok::LazyBody) {
                    const LexResult::LazySpan& sp = full.lazy[t.ival];
                    x.ival = i64(layer.lazy.size());
                    layer.lazy.push_back(sp);
                    layer.lazy_bytes += sp.len;
                } else if (t.kind == Tok::StrLit || t.kind == Tok::PPNumber) {
                    x.ival = i64(layer.strings.size());
                    layer.strings.push_back(full.strings[t.ival]);
                }
                layer.tokens.push_back(x);
            }
            if (layer.tokens.size() - 1 + rt_tokens[cxx][strict] != full.tokens.size())
                fatal("library image: the x87 layer is not the x87 blocks' lines");
            auto own = std::make_shared<MacroTable>();
            auto base = std::static_pointer_cast<MacroTable>(rt_macros[cxx][strict]);
            if (full.lazy_macros && base)
                for (auto& [sym, m] : std::static_pointer_cast<MacroTable>(full.lazy_macros)->all())
                    if (!base->contains(sym)) {
                        Macro copy = m;
                        for (Token& x : copy.body)
                            if (x.kind == Tok::StrLit || x.kind == Tok::PPNumber) {
                                layer.strings.push_back(full.strings[x.ival]);
                                x.ival = i64(layer.strings.size() - 1);
                            }
                        own->map.try_emplace(sym, std::move(copy));
                    }
            layer.lazy_macros = own;
            g.kept.resize(layer.lazy.size());
            find_c_records(layer, true, g.drop, true);
        }
    {
        UnorderedSet<u32> unsafe;
        for (const char* b : {"__LINE__", "__FILE__", "__BASE_FILE__", "__COUNTER__", "__DATE__", "__TIME__", "assert",
                              "__has_c_attribute", "__has_cpp_attribute", "__has_include", "__has_embed"})
            unsafe.insert(interner().intern(b));
        for (const SegSource& g : layers)
            if (g.lr.lazy_macros)
                for (auto& [sym, m] : std::static_pointer_cast<MacroTable>(g.lr.lazy_macros)->all()) unsafe.insert(sym);
        auto unsafe_name = [&](u32 sym) {
            return unsafe.contains(sym) || interner().name(sym).starts_with("LDBL_");
        };
        for (SegSource& g : segs) {
            if (g.kind != 0 || !g.lr.lazy_macros) continue;
            auto& table = std::static_pointer_cast<MacroTable>(g.lr.lazy_macros)->all();
            for (bool more = true; more;) {
                more = false;
                for (auto& [sym, m] : table) {
                    if (unsafe.contains(sym)) continue;
                    for (const Token& x : m.body)
                        if (x.kind == Tok::Ident && unsafe_name(x.sym)) {
                            unsafe.insert(sym);
                            more = true;
                            break;
                        }
                }
            }
        }
        for (SegSource& g : segs) {
            if (g.kind != 0) continue;
            lex_options.cxx = g.cxx;
            lex_options.strict_std = g.strict;
            g.token_bodies = true;
            for (usize k = 0; k < g.lr.lazy.size(); ++k) {
                if (!g.kept[k].empty()) continue;
                const LexResult::LazySpan& sp = g.lr.lazy[k];
                bool safe = true;
                for (usize i = 0; i < sp.len && safe;) {
                    if (!is_ident_char(sp.begin[i])) {
                        ++i;
                        continue;
                    }
                    usize e = i;
                    while (e < sp.len && is_ident_char(sp.begin[e])) ++e;
                    i64 id = interner().find(StringView(sp.begin + i, e - i));
                    safe = id < 0 || !unsafe_name(u32(id));
                    i = e;
                }
                if (!safe) continue;
                usize s0 = g.lr.strings.size();
                Vec<Token>& b = g.kept[k];
                lex_lazy_body(g.lr, u32(k), b);
                UnorderedMap<u32, u32> moved;
                for (Token& x : b) {
                    if (x.spelling) safe = false;
                    if ((x.kind == Tok::StrLit || x.kind == Tok::PPNumber) && x.str >= s0) {
                        auto [it, fresh] = moved.try_emplace(x.str, SegSource::body_str + g.body_strings.size());
                        if (fresh) g.body_strings.push_back(g.lr.strings[x.str]);
                        x.ival = it->second;
                    }
                }
                g.lr.strings.resize(s0);
                if (!safe) b.clear();
            }
        }
    }
    {
        UnorderedSet<u32> named;
        auto words = [&](StringView t) {
            for (usize i = 0; i < t.size();) {
                if (!is_ident_char(t[i])) {
                    ++i;
                    continue;
                }
                usize e = i;
                while (e < t.size() && is_ident_char(t[e])) ++e;
                if (i64 id = interner().find(t.substr(i, e - i)); id >= 0) named.insert(u32(id));
                i = e;
            }
        };
        words(prelude_source);
        for (const SegSource& g : layers) {
            for (const LexResult::LazySpan& sp : g.lr.lazy) words(StringView(sp.begin, sp.len));
            if (g.lr.lazy_macros)
                for (auto& [sym, m] : std::static_pointer_cast<MacroTable>(g.lr.lazy_macros)->all()) {
                    named.insert(sym);
                    for (const Token& x : m.body)
                        if (x.kind == Tok::Ident) named.insert(x.sym);
                }
        }
        for (const SegSource& g : segs)
            if (g.kind == 0)
                for (usize k = 0; k < g.lr.lazy.size(); ++k)
                    if (k >= g.kept.size() || g.kept[k].empty()) words(StringView(g.lr.lazy[k].begin, g.lr.lazy[k].len));
        for (SegSource& g : segs) {
            if (g.kind != 0 || !g.lr.lazy_macros) continue;
            auto& table = std::static_pointer_cast<MacroTable>(g.lr.lazy_macros)->all();
            auto helper = [&](u32 sym) {
                StringView n = interner().name(sym);
                if (!(n.starts_with("__FTL_") || n.starts_with("__ftl_")) || named.contains(sym)) return false;
                for (const Token& x : table.find(sym)->second.body)
                    if (x.kind == Tok::StrLit) return true;
                return false;
            };
            UnorderedSet<u32> keep;
            Vec<u32> work;
            for (auto& [sym, m] : table)
                if (!helper(sym)) keep.insert(sym), work.push_back(sym);
            while (!work.empty()) {
                u32 sym = work.back();
                work.pop_back();
                for (const Token& x : table.find(sym)->second.body)
                    if (x.kind == Tok::Ident && table.contains(x.sym) && keep.insert(x.sym).second) work.push_back(x.sym);
            }
            Vec<u32> drop;
            for (auto& [sym, m] : table)
                if (!keep.contains(sym)) drop.push_back(sym);
            for (u32 sym : drop) table.erase(sym);
        }
    }
    x87_long_double = x87_was;
    {
        Vec<SegSource> all;
        all.reserve(segs.size() + layers.size());
        for (usize k = 0; k < 4; ++k) all.push_back(std::move(segs[k]));
        for (SegSource& g : layers) all.push_back(std::move(g));
        for (usize k = 4; k < segs.size(); ++k) all.push_back(std::move(segs[k]));
        segs = std::move(all);
    }
    Vec<u8> is_key(interner().size(), 0), class_key(interner().size(), 0);
    for (const SegSource& g : segs)
        for (usize k = 0; k < g.drop.name.size(); ++k)
            if (!g.drop.cond[k]) is_key[g.drop.name[k]] = 1, class_key[g.drop.name[k]] |= g.drop.cls[k];
    for (const SegSource& g : segs)
        for (u32 w : g.drop.gate_words) is_key[w] = 1;
    for (SegSource& g : segs) {
        Droppable& d = g.drop;
        usize w = 0;
        for (usize k = 0; k < d.name.size(); ++k) {
            if (d.cond[k] == 2) {
                Vec<u32>& tr = d.trig[k];
                tr.erase(std::remove_if(tr.begin(), tr.end(), [&](u32 sym) { return !class_key[sym]; }), tr.end());
                sort_unique(tr);
                if (tr.empty()) continue;
            }
            if (w != k) {
                d.name[w] = d.name[k], d.range[w] = d.range[k], d.cond[w] = d.cond[k], d.cls[w] = d.cls[k];
                d.nested[w] = d.nested[k];
                d.trig[w] = std::move(d.trig[k]);
            }
            ++w;
        }
        d.name.resize(w), d.range.resize(w), d.cond.resize(w), d.cls.resize(w), d.nested.resize(w), d.trig.resize(w);
    }
    struct Dir {
        u8 kind, cxx, strict;
        u32 body;
        StringView names;
    };
    Vec<Dir> dir;
    UnorderedMap<String, u32> body_index;
    Vec<StringView> bodies;
    BodyPool pool;
    const char* dump = debug_env().image_records;
    for (const SegSource& g : segs)
        for (auto [id, entity] : g.hooks)
            if (id == u16(HookId::lib_map_btree) && entity < is_key.size()) is_key[entity] = 0;
    Vec<u8> c_use_key = is_key, c_name(is_key.size(), 0);
    for (const SegSource& g : segs)
        if (!g.cxx)
            for (u32 k : g.drop.name) c_name[k] = 1;
    for (usize k = 0; k < c_use_key.size(); ++k)
        if (!c_name[k] && !interner().name(u32(k)).starts_with("__")) c_use_key[k] = 0;
    for (SegSource& g : segs) {
        const Vec<u8>& keys = g.kind == 1 || !g.cxx ? is_key : c_use_key;
        if (g.kind == 2) {
            auto all = std::make_shared<MacroTable>(*std::static_pointer_cast<MacroTable>(rt_macros[g.cxx][g.strict]));
            auto own = g.lr.lazy_macros;
            for (auto& [sym, m] : std::static_pointer_cast<MacroTable>(own)->all()) all->all().try_emplace(sym, m);
            g.lr.lazy_macros = all;
            record_uses(g, keys);
            g.lr.lazy_macros = own;
        } else {
            record_uses(g, keys);
        }
    }
    pick_demand_keys(segs);
    Vec<u8> demand_any(interner().size(), 0);
    for (const SegSource& g : segs)
        for (u32 k : g.drop.demand)
            if (k < demand_any.size()) demand_any[k] = 1;
    for (const SegSource& g : segs)
        for (const auto& [k, sections] : g.drop.cond_pins)
            if (k < demand_any.size()) demand_any[k] = 1;
    Vec<u64> posts;
    for (SegSource& g : segs) {
        if (dump && !g.strict) dump_records(g, dump[0] == '2');
        String body = segment_body(g, pool, demand_any);
        auto [it, fresh] = body_index.try_emplace(std::move(body), u32(bodies.size()));
        if (fresh) {
            bodies.push_back(it->first);
            const Droppable& d = g.drop;
            if (bodies.size() > 4096 || d.name.size() > (1u << 20)) fatal("library image: too many segments or records");
            for (usize k = 0; k < d.name.size(); ++k)
                if (!d.cond[k]) posts.push_back(u64(d.name[k]) << 32 | u64(it->second) << 20 | k);
        }
        dir.push_back({g.kind, g.cxx, g.strict, it->second, g.names});
    }
    sort(posts);
    check_demand_records(segs);
    lex_options.cxx = false;
    lex_options.strict_std = false;
    Writer w;
    w.out.append(magic, 8);
    w.put_u64(source_hash());
    Interner& in = interner();
    w.put_u32(first_non_keyword_sym());
    w.put_u32(in.size());
    String blob;
    for (u32 i = 0; i < in.size(); ++i) blob.append(in.name(i));
    w.str(blob);
    w.put_u32(0);
    for (u32 i = 0, end = 0; i < in.size(); ++i) w.put_u32(end += u32(in.name(i).size()));
    in.spread(2);
    w.put_u32(u32(in.slots().size()));
    for (u64 s : in.slots()) w.put_u64(s);
    w.str(pool.data);
    w.put_u32(u32(bodies.size()));
    for (StringView b : bodies) w.put_u32(u32(b.size()));
    for (StringView b : bodies) w.out.append(b);
    w.put_u32(u32(dir.size()));
    for (const Dir& d : dir) {
        w.put_u8(d.kind);
        w.put_u8(d.cxx);
        w.put_u8(d.strict);
        w.str(d.names);
        w.put_u32(d.body);
    }
    w.put_u32(u32(posts.size()));
    for (u32 s = 0, q = 0; s <= in.size(); ++s) {
        while (q < posts.size() && posts[q] >> 32 < s) ++q;
        w.put_u32(q);
    }
    for (u64 p : posts) w.put_u32(u32(p));
    u32 nsym = in.size();
    const Vec<Pair<StringView, StringView>> supports = plugin_supports();
    w.put_u32(u32(supports.size()));
    for (auto [name, text] : supports) {
        Vec<Token> toks;
        Vec<String> strs;
        lex_plugin_support(text, toks, strs);
        Vec<u32> local;
        Vec<StringView> own;
        for (Token& t : toks) {
            if (t.spelling || t.kind == Tok::LazyBody) fatal("library image: plugin support code it cannot store");
            if (t.kind != Tok::Ident || t.sym < nsym) continue;
            usize k = t.sym - nsym;
            if (local.size() <= k) local.resize(k + 1, 0);
            if (!local[k]) own.push_back(in.name(t.sym)), local[k] = u32(own.size());
            t.sym = nsym + local[k] - 1;
        }
        w.str(name);
        w.str(text);
        w.put_u32(u32(own.size()));
        for (StringView x : own) w.str(x);
        w.put_u32(u32(strs.size()));
        for (const String& x : strs) w.str(x);
        Writer tw;
        tw.tokens(toks);
        w.put_u32(u32(toks.size()));
        w.str(tw.out);
    }
    w.put_u64(0);
    return w.out;
}
#endif

LexResult::LazySpan image_lazy_span(const LexResult& lx, u32 idx) {
    usize k = usize(std::ranges::upper_bound(lx.lazy_images, idx, {}, &LexResult::LazyImage::first)
                                 - lx.lazy_images.begin());
    if (k == 0 || idx - lx.lazy_images[k - 1].first >= lx.lazy_images[k - 1].n) fatal("library image: no lazy body %u", idx);
    const LexResult::LazyImage& li = lx.lazy_images[k - 1];
    const u8* r = li.recs + 36 * usize(idx - li.first);
    LexResult::LazySpan sp;
    u32 off = u32_at(r);
    sp.len = u32_at(r + 4);
    sp.line = u32_at(r + 8);
    sp.col = u32_at(r + 12);
    sp.table = li.table;
    sp.ntok = u32_at(r + 16);
    if (!sp.ntok) {
        u32 tlen = u32_at(r + 24), toff = u32_at(r + 20);
        if (u64(tlen ? toff : off) + sp.len > (tlen ? li.pool.size() : li.src_size))
            fatal("library image: a lazy body is corrupt");
        sp.begin = tlen ? li.pool.data() + toff : li.src + off;
        return sp;
    }
    u32 poff = u32_at(r + 20), plen = u32_at(r + 24), soff = u32_at(r + 28);
    sp.nstr = u32_at(r + 32);
    if (u64(poff) + plen > li.pool.size() || soff > li.strs.size()) fatal("library image: a lazy body is corrupt");
    sp.begin = li.pool.data() + poff;
    sp.len = plen;
    sp.trusted = li.trusted;
    sp.strs = li.strs.data() + soff;
    const char* q = sp.strs;
    for (u32 i = 0; i < sp.nstr; ++i) {
        if (usize(li.strs.data() + li.strs.size() - q) < 4) fatal("library image: a lazy body is corrupt");
        u32 n;
        std::memcpy(&n, q, 4);
        if (usize(li.strs.data() + li.strs.size() - q) - 4 < n) fatal("library image: a lazy body is corrupt");
        q += 4 + n;
    }
    return sp;
}

void decode_lazy_tokens(LexResult& lx, const LexResult::LazySpan& sp, Vec<Token>& dst) {
    u32 base = u32(lx.strings.size());
    const char* q = sp.strs;
    for (u32 i = 0; i < sp.nstr; ++i) {
        u32 n;
        std::memcpy(&n, q, 4);
        lx.strings.emplace_back(q + 4, n);
        q += 4 + n;
    }
    const u8* enc = reinterpret_cast<const u8*>(sp.begin);
    Reader s{enc, enc + sp.len};
    s.trusted = sp.trusted, s.sym_limit = interner().size(), s.nstr = sp.nstr;
    s.tokens(dst, sp.ntok, base, 0);
    if (!s.ok || s.p != enc + sp.len) fatal("library image: a lazy body's tokens are corrupt");
}

[[gnu::noinline]] static Shared<MacroTable> read_macro_table(
    Reader& s, u32 nm, u32 nsym, u32 str_base, u32 lazy_base, u32 ns, u32 nl, bool spellings = false
) {
    auto table = std::make_shared<MacroTable>();
    if (!s.need(usize(nm) * 8 + 4)) return table;
    const u8* index = s.p;
    s.p += usize(nm) * 8;
    u32 len = s.read_u32();
    if (!s.need(len)) return table;
    const u8* recs = s.p;
    s.p += len;
    table->sources.push_back({recs + len, nsym, str_base, lazy_base, ns, nl, spellings, s.trusted});
    table->lazy.resize(nm);
    table->lazy_bits.assign(nsym / 64 + 1, 0);
    u32 prev = 0;
    for (u32 i = 0; i < nm; ++i) {
        u32 sym = u32_at(index + 8 * usize(i)), off = u32_at(index + 8 * usize(i) + 4);
        if (sym >= nsym || off >= len || (i && sym <= prev)) {
            s.ok = false;
            break;
        }
        prev = sym;
        table->lazy[i] = {recs + off, sym, 0, false};
        table->lazy_bits[sym >> 6] |= u64{1} << (sym & 63);
    }
    table->live = s.ok ? nm : 0;
    return table;
}

Macro* MacroTable::decode(u32 sym) {
    Lazy* e = lazy_of(sym);
    if (!e) return nullptr;
    e->taken = true;
    --live;
    if (e->src == text_src) return decode_text(sym, reinterpret_cast<const char*>(e->at));
    const Source& src = sources[e->src];
    Reader s{e->at, src.end};
    s.trusted = src.trusted, s.sym_limit = src.nsym, s.nstr = src.nstr, s.nlazy = src.nlazy;
    s.read_u32();
    Macro m;
    m.function_like = s.read_u8() != 0;
    m.variadic = s.read_u8() != 0;
    u32 np = s.read_u32();
    for (u32 k = 0; k < np && s.ok; ++k) m.params.push_back(s.read_u32());
    for (u32 q : m.params)
        if (q >= src.nsym) s.ok = false;
    s.tokens(m.body, s.read_u32(), src.str_base, src.lazy_base);
    if (src.spellings)
        for (u32 n = s.read_u32(); n && s.ok; --n) {
            u32 k = s.read_u32(), q = s.read_u32();
            if (k >= m.body.size() || q >= src.nstr) s.ok = false;
            else m.body[k].spelling = 1 + src.str_base + q;
        }
    if (!s.ok) fatal("library image: a corrupt macro record");
    auto word = [](const Token& x) {
        return x.kind == Tok::Ident || (x.kind >= Tok::KwInt && x.kind <= Tok::KwNoexcept) || x.kind == Tok::IntLit
            || x.kind == Tok::FloatLit;
    };
    for (usize k = 1; k < m.body.size(); ++k) m.body[k].space = word(m.body[k - 1]) && word(m.body[k]);
    return &map.try_emplace(sym, std::move(m)).first->second;
}

bool library_image_current(const void* data, usize size) {
    if (!data || size < 16 || std::memcmp(data, magic, 8) != 0) return false;
    Reader r{static_cast<const u8*>(data) + 8, static_cast<const u8*>(data) + size};
    return r.read_u64() == source_hash();
}

bool library_image_may_name(const void* data, usize size, StringView name) {
    if (!data || size < 16 || std::memcmp(data, magic, 8) != 0) return true;
    Reader r{static_cast<const u8*>(data) + 8, static_cast<const u8*>(data) + size};
    if (r.read_u64() != source_hash()) return true;
    r.read_u32();
    u32 nsym = r.read_u32();
    StringView blob = r.str();
    const u8* starts = r.p;
    usize table = (usize(nsym) + 1) * 4;
    if (!r.need(table)) return true;
    r.p += table;
    u32 nslots = r.read_u32();
    if (!r.need(usize(nslots) * 8) || nslots == 0 || (nslots & (nslots - 1))) return true;
    u64 h = Interner::hash_call(name);
    for (u32 i = u32(h) & (nslots - 1), probes = 0; probes < nslots; i = (i + 1) & (nslots - 1), ++probes) {
        u32 v = u32_at(r.p + 8 * usize(i));
        if (!v) return false;
        if (v > nsym) return true;
        u32 b = u32_at(starts + 4 * usize(v - 1)), e = u32_at(starts + 4 * usize(v));
        if (b <= e && e <= blob.size() && blob.substr(b, e - b) == name) return true;
    }
    return true;
}

bool load_library_image(
    const void* data, usize size, bool cxx, bool strict, const Vec<StringView>& headers, bool all_sections,
    LexResult& lx, LibraryLoad& load, bool trusted
) {
    if (!data || size < 16 || std::memcmp(data, magic, 8) != 0) return false;
    if (interner().size() != 0) return false;
    Reader r{static_cast<const u8*>(data) + 8, static_cast<const u8*>(data) + size};
    if (r.read_u64() != source_hash()) return false;
    u32 first_ident = r.read_u32();
    u32 nsym = r.read_u32();
    StringView blob = r.str();
    if (!r.need((usize(nsym) + 1) * 4)) return false;
    const u8* starts = r.p;
    r.p = starts + (usize(nsym) + 1) * 4;
    u32 nslots = r.read_u32();
    if (!r.need(usize(nslots) * 8) || nslots == 0 || (nslots & (nslots - 1)) || nsym * 2 > nslots)
        return false;
    const u8* slots = r.p;
    r.p += usize(nslots) * 8;
    if (!trusted) {
        bool ok = u32_at(starts) == 0 && u32_at(starts + 4 * usize(nsym)) <= blob.size();
        for (usize i = 0; i < nsym; ++i) ok &= u32_at(starts + 4 * i + 4) >= u32_at(starts + 4 * i);
        for (const u8* p = slots; p < slots + 8 * usize(nslots); p += 8)
            ok &= u32_at(p) <= nsym && (u32_at(p) || !u32_at(p + 4));
        if (!ok) return false;
    }
    StringView pool = r.str();
    u32 nbody = r.read_u32();
    if (!r.need(usize(nbody) * 4)) return false;
    Vec<const u8*> body_at(nbody), body_end(nbody);
    const u8* lens = r.p;
    r.p += usize(nbody) * 4;
    for (u32 i = 0; i < nbody && r.ok; ++i) {
        u32 n = u32_at(lens + 4 * usize(i));
        if (!r.need(n)) break;
        body_at[i] = r.p;
        body_end[i] = r.p + n;
        r.p += n;
    }
    u32 ndir = r.read_u32();
    struct Seg {
        u8 kind, cxx, strict;
        u32 body;
        StringView names;
    };
    Vec<Seg> segs;
    auto wanted = [&](const Seg& g) {
        if (g.cxx != (cxx ? 1 : 0) || g.strict != (strict ? 1 : 0)) return false;
        if (g.kind == 2) return x87_long_double;
        return g.kind == 0 || prelude_section_wanted(g.names, headers, cxx && all_sections);
    };
    for (u32 i = 0; i < ndir && r.ok; ++i) {
        Seg g;
        g.kind = r.read_u8();
        g.cxx = r.read_u8();
        g.strict = r.read_u8();
        g.names = r.str();
        g.body = r.read_u32();
        if (g.body >= nbody) return false;
        if (wanted(g)) segs.push_back(g);
    }
    u32 npost = r.read_u32();
    if (!r.need((usize(nsym) + 1 + npost) * 4)) return false;
    const u8* post_at = r.p;
    const u8* posts = post_at + (usize(nsym) + 1) * 4;
    r.p = posts + usize(npost) * 4;
    if (!trusted) {
        bool ok = u32_at(post_at) == 0 && u32_at(post_at + 4 * usize(nsym)) == npost;
        for (usize i = 0; i < nsym; ++i) ok &= u32_at(post_at + 4 * i + 4) >= u32_at(post_at + 4 * i);
        for (usize i = 0; i < npost; ++i) ok &= u32_at(posts + 4 * i) >> 20 < nbody;
        if (!ok) return false;
    }
    const u8* sup_at = r.p;
    r.p = r.end;
    if (!r.ok) return false;
    bool have_runtime = false;
    for (const Seg& g : segs) have_runtime |= g.kind == 0;
    if (!have_runtime || !lx.tokens.empty()) return false;
    load = LibraryLoad();
    load.nsym = nsym, load.trusted = trusted;
    load.nbody = nbody, load.post_at = post_at, load.posts = posts;
    usize nstrings = 0;
    for (const Seg& g : segs) {
        Reader s{body_at[g.body], body_end[g.body]};
        s.read_u32(), s.str();
        nstrings += min<usize>(s.read_u32(), usize(s.end - s.p) / 4);
    }
    lx.strings.reserve(nstrings + 64);
    for (const Seg& g : segs) {
        Reader s{body_at[g.body], body_end[g.body]};
        s.trusted = trusted;
        LibraryLoad::Seg ls;
        ls.kind = g.kind;
        ls.body = g.body;
        ls.c_shared = g.names.starts_with("-c");
#if FTLC_CUDA
        ls.headers = g.names;
#endif
        ls.names = g.names;
        ls.str_base = u32(lx.strings.size());
        ls.lazy_base = lx.lazy_count;
        s.read_u32();
        u32 flen = s.read_u32();
        if (!s.need(flen)) flen = 0;
        ls.filter = s.p;
        ls.filter_end = s.p + flen;
        s.p += flen;
        u32 ns = s.read_u32();
        for (u32 i = 0; i < ns && s.ok; ++i) lx.strings.emplace_back(s.str());
        u32 nl = s.read_u32();
        ls.nstr = ns, ls.nlazy = nl;
        u32 str_base = ls.str_base, lazy_base = ls.lazy_base;
        LexResult::LazyImage li;
        li.first = lazy_base;
        li.n = nl;
        li.recs = s.p;
        s.p += s.need(usize(nl) * 36) ? usize(nl) * 36 : 0;
        li.strs = s.str();
        li.src = g.kind != 1 ? runtime_source : prelude_source;
        li.src_size = g.kind != 1 ? runtime_source_size : nl ? prelude_source_size : 0;
        li.pool = pool, li.trusted = trusted;
        lx.lazy_images.push_back(li);
        lx.lazy_count += nl;
        lx.lazy_bytes += s.read_u64();
        bool has_table = s.read_u8() != 0;
        auto table = has_table ? read_macro_table(s, s.read_u32(), nsym, str_base, lazy_base, ns, nl) : nullptr;
        if (g.kind == 0) {
            u32 from = s.read_u32(), to = s.read_u32();
            u8 ldbl = s.read_u8();
            auto pre = read_macro_table(s, s.read_u32(), nsym, str_base, lazy_base, ns, nl, true);
            if (from > to || to > ns) s.ok = false;
            pre->str_from = str_base + from, pre->str_to = str_base + to, pre->ldbl = ldbl;
            pre->predefined = u8(1 + (cxx ? 1 : 0) + (strict ? 2 : 0));
            lx.predefined_macros = std::move(pre);
        }
        if (has_table) {
            if (g.kind == 0) {
                lx.lazy_macros = table;
            } else if (g.kind == 2 && lx.lazy_macros) {
                auto rt_table = std::static_pointer_cast<MacroTable>(lx.lazy_macros);
                for (auto& [sym, m] : table->all())
                    if (!rt_table->contains(sym)) rt_table->map.try_emplace(sym, std::move(m));
            } else {
                lx.lazy_tables.push_back(table);
                lx.lazy_images.back().table = u32(lx.lazy_tables.size());
            }
        }
        if (!s.ok || s.p != s.end) {
            lx = LexResult();
            return false;
        }
        load.segs.push_back(ls);
    }
    load.strings_seen = lx.strings.size();
    auto chars = [](const u8* p) { return reinterpret_cast<const char*>(p); };
    interner().set_base(blob, chars(starts), chars(slots), nsym, nslots);
    set_first_non_keyword_sym(first_ident);
    support_at = sup_at, support_end = r.end, support_nsym = nsym;
    return true;
}

bool image_plugin_support(StringView name, StringView text, Vec<Token>& toks, Vec<String>& strs) {
    if (!support_at) return false;
    Reader r{support_at, support_end};
    r.sym_limit = support_nsym;
    u32 n = r.read_u32();
    for (u32 i = 0; i < n && r.ok; ++i) {
        StringView nm = r.str(), tx = r.str();
        bool it = nm == name;
        if (it && tx != text) return false;
        u32 nown = r.read_u32();
        Vec<u32> own;
        for (u32 k = 0; k < nown && r.ok; ++k) {
            StringView x = r.str();
            if (it) own.push_back(interner().intern(x));
        }
        u32 ns = r.read_u32();
        for (u32 k = 0; k < ns && r.ok; ++k) {
            StringView x = r.str();
            if (it) strs.emplace_back(x);
        }
        u32 nt = r.read_u32();
        StringView enc = r.str();
        if (!it) continue;
        auto* b = reinterpret_cast<const u8*>(enc.data());
        Reader t{b, b + enc.size()};
        t.sym_limit = support_nsym + nown, t.nstr = ns;
        t.tokens(toks, nt, 0, 0);
        if (r.ok && t.ok && t.p == t.end && own.size() == nown) {
            for (Token& x : toks)
                if (x.kind == Tok::Ident && x.sym >= support_nsym) x.sym = own[x.sym - support_nsym];
            return true;
        }
        toks.clear(), strs.clear();
        return false;
    }
    return false;
}

namespace {

constexpr usize demand_room = 16384;

[[noreturn]] void image_corrupt() { fatal("FTLC's standard library is damaged: reinstall FTLC"); }

template <class Fn>
bool each_record(const LibraryLoad& f, u32 s, Fn fn) {
    const u8* at = f.post_at + 4 * usize(s);
    for (u32 b = u32_at(at), q = u32_at(at + 4); q-- > b;) {
        u32 p = u32_at(f.posts + 4 * usize(q)), k = p & 0xfffff;
        for (i32 pi = f.body_part[p >> 20]; pi >= 0; pi = f.parts[usize(pi)].dup) {
            if (k >= f.parts[usize(pi)].nrec) image_corrupt();
            if (fn(u32(pi), k)) return true;
        }
    }
    return false;
}
bool record_loaded(const LibraryLoad& f, u32 pi, u32 k) { return f.loaded[f.parts[pi].word + k / 64] >> (k % 64) & 1; }

struct Filter {
    LibraryLoad& f;
    LexResult& lx;
    Vec<u32>* fresh = nullptr;
    struct Payload {
        const u8* trig;
        const u8* uses;
        u32 ntrig, nuse;
        u32 count() const { return nuse & 0x3fffffff; }
        bool ns() const { return nuse >> 31; }
        bool rt() const { return nuse >> 30 & 1; }
    };
    Payload payload(u32 pi, u32 k) const {
        const LibraryLoad::Part& part = f.parts[pi];
        const u8* e = part.ent + 12 * usize(k);
        u32 key = u32_at(e), off = u32_at(e + 4);
        u32 end = k + 1 < part.nrec ? u32_at(e + 16) : part.npay;
        if (off >= end || end > part.npay) corrupt();
        const u8 *p = part.pay + off, *pe = part.pay + end;
        Payload r{};
        if (key >= f.nsym && pe - p >= 4) r.ntrig = u32_at(p), p += 4;
        if (usize(pe - p) < usize(r.ntrig) * 4 + 4) corrupt();
        r.trig = p;
        p += usize(r.ntrig) * 4;
        r.nuse = u32_at(p), p += 4;
        if (usize(pe - p) < usize(r.count()) * 4) corrupt();
        r.uses = p;
        return r;
    }
    [[noreturn]] static void corrupt() { image_corrupt(); }
    void set_loaded(u32 pi, u32 k) {
        const LibraryLoad::Part& part = f.parts[pi];
        f.loaded[part.word + k / 64] |= u64{1} << (k % 64);
        ++f.nloaded;
        if (fresh) fresh->push_back(u32(part.first + k));
    }
    void want(u32 s) {
        if (s < f.nsym && !(f.need[s] & 1)) f.need[s] |= 1, f.work.push_back(s);
    }
    void want_rt(u32 s) {
        if (s >= f.nsym || f.need[s]) return;
        bool ns = each_record(f, s, [&](u32 pi, u32 k) { return payload(pi, k).ns(); });
        f.need[s] = ns ? 2 : 1;
        f.work.push_back(ns ? s | by_runtime : s);
    }
    void want_in(bool runtime, u32 s) { runtime ? want_rt(s) : want(s); }
    void want_name(StringView n) {
        if (i64 id = interner().find(n); id >= 0) want(u32(id));
    }
    bool init() {
        f.need.assign(f.nsym, 0);
        f.body_part.assign(f.nbody, -1);
        f.demand.clear();
        f.demand_room = 0;
        f.in_place.clear();
        bool ok = true;
        usize total = 0;
        u32 words = 0;
        Vec<u32> always;
        for (const LibraryLoad::Seg& g : f.segs) {
            Reader s{g.filter, g.filter_end};
            u32 nrec = s.read_u32();
            if (!s.need(usize(nrec) * 12)) nrec = 0;
            LibraryLoad::Part np;
            np.first = total, np.nrec = nrec, np.word = words;
            np.ent = s.p;
            s.p += usize(nrec) * 12;
            np.npay = s.read_u32();
            if (!s.need(np.npay)) np.nrec = nrec = np.npay = 0;
            np.pay = s.p;
            s.p += np.npay;
            const u32 pi = u32(f.parts.size());
            ok &= pi < 4096 && g.body < f.nbody;
            if (!ok) break;
            np.dup = f.body_part[g.body];
            f.body_part[g.body] = i32(pi);
            f.parts.push_back(np);
            total += nrec;
            words += (nrec + 63) / 64;
            u32 nc = s.read_u32();
            if (!s.need(usize(nc) * 4)) nc = 0;
            for (u32 q = 0; q < nc; ++q) {
                u32 k = u32_at(s.p + 4 * usize(q));
                ok &= k < nrec;
                f.conds.push_back(pi << 20 | (k & 0xfffff));
            }
            s.p += usize(nc) * 4;
            u32 na = s.read_u32();
            if (!s.need(usize(na) * 4)) na = 0;
            for (u32 q = 0; q < na; ++q)
                always.push_back(u32_at(s.p + 4 * usize(q)) | (g.kind != 1 ? by_runtime : 0));
            s.p += usize(na) * 4;
            LibraryLoad::Gate gt;
            gt.nword = s.read_u32();
            if (!s.need(usize(gt.nword) * 4)) gt.nword = 0;
            gt.words = s.p;
            s.p += usize(gt.nword) * 4;
            gt.nkey = s.read_u32();
            if (!s.need(usize(gt.nkey) * 4)) gt.nkey = 0;
            gt.keys = s.p;
            s.p += usize(gt.nkey) * 4;
            if (gt.nword) f.gates.push_back(gt);
            LibraryLoad::Part& part = f.parts.back();
            part.nhook = s.read_u32();
            if (!s.need(usize(part.nhook) * 8)) part.nhook = 0;
            part.hooks = s.p;
            s.p += usize(part.nhook) * 8;
            for (u32 q = 0; q < part.nhook; ++q)
                ok &= u32_at(part.hooks + 8 * q) < hook_count && u32_at(part.hooks + 8 * q + 4) < f.nsym;
            u32 nd = s.read_u32();
            if (!s.need(usize(nd) * 4)) nd = 0;
            if (nd) {
                const u8* keys = s.p;
                s.p += usize(nd) * 4;
                usize at = f.demand.size();
                f.demand.resize(at + nd);
                std::memcpy(f.demand.data() + at, keys, usize(nd) * 4);
                if (!f.trusted) {
                    const u32 nsym = f.nsym;
                    for (usize q = at; q < f.demand.size(); ++q) ok &= f.demand[q] < nsym;
                }
            }
            f.demand_room += s.read_u32();
            u32 ni = s.read_u32();
            if (!s.need(usize(ni) * 4)) ni = 0;
            for (u32 q = 0; q < ni; ++q)
                if (u32 k = s.read_u32(); k < f.nsym) f.in_place.push_back(k);
            u32 ncp = s.read_u32();
            for (u32 q = 0; q < ncp && s.ok; ++q) {
                u32 key = s.read_u32(), nsec = s.read_u32();
                bool with = false;
                for (u32 c = 0; c < nsec && s.ok; ++c) {
                    StringView n = s.str();
                    for (const LibraryLoad::Seg& w : f.segs) with |= w.names == n;
                }
                ok &= key < f.nsym;
                if (with) always.push_back(key | (g.kind != 1 ? by_runtime : 0));
                else f.demand.push_back(key);
            }
            part.nalways = s.read_u32();
            if (!s.need(usize(part.nalways) * 4)) part.nalways = 0;
            part.always = s.p;
            s.p += usize(part.nalways) * 4;
            part.chunks = s.p;
            ok &= s.ok;
        }
        f.loaded.assign(words, 0);
        if (!ok) return false;
        for (u32 a : always) want_in(a & by_runtime, a & ~by_runtime);
        return true;
    }
    void mark(const Token* t, usize n) {
        usize first = f.work.size();
        if (lx.unit_syms.empty()) {
            const u32 nsym = f.nsym;
            u8* need = f.need.data();
            for (const Token* e = t + n; t < e; ++t)
                if (t->kind == Tok::Ident && t->sym < nsym && !(need[t->sym] & 1))
                    need[t->sym] |= 1, f.work.push_back(t->sym);
        } else {
            for (u32 sym : lx.unit_syms) want(sym);
        }
        for (usize k = f.strings_seen; k < lx.strings.size(); ++k) {
            const String& s = lx.strings[k];
            if (lex_options.cxx && !s.empty() && s.size() <= 64 && ((s[0] >= '0' && s[0] <= '9') || s[0] == '.')
                && !(s.size() > 1 && s[0] == '0' && ((s[1] | 32) == 'x' || (s[1] | 32) == 'b'))) {
                for (usize i = 1; i < s.size(); ++i) {
                    char c = s[i], p = s[i - 1];
                    bool exponent = (c | 32) == 'e' && i + 1 < s.size()
                                 && ((s[i + 1] >= '0' && s[i + 1] <= '9') || s[i + 1] == '+' || s[i + 1] == '-');
                    if ((std::isalpha(u8(c)) || c == '_') && ((p >= '0' && p <= '9') || p == '.') && !exponent
                        && s.find_first_not_of("uUlLfFzZ", i) != String::npos)
                        want_name(String("operator\"\"") + s.substr(i));
                }
                continue;
            }
            if (!s.empty() && s.size() <= 64 && !(s[0] >= '0' && s[0] <= '9') && std::ranges::all_of(s, is_ident_char))
                want_name(s);
        }
        f.strings_seen = lx.strings.size();
        auto builtin = [&](u32 s) {
            StringView nm = interner().name(s);
            if (nm.size() > 10 && nm.starts_with("__builtin_")) {
                String ll = bitg_ll(nm);
                ll.empty() ? want_name(nm.substr(10)) : want_name(ll);
                nm.remove_prefix(10);
            }
            if (nm.size() < 5 || (nm.back() >= 'c' && nm.back() != 'x')) return;
            for (StringView end : {"f16", "f16b", "f32", "f64", "f32x", "f64x"})
                if (nm.ends_with(end)) {
                    String base(nm.substr(0, nm.size() - end.size()));
                    for (const char* form : {"", "f", "l"}) want_name(base + form);
                }
        };
        if (contains(lx.includes, "tgmath.h"))
            for (usize i = first, e = f.work.size(); i < e; ++i) {
                String n(interner().name(f.work[i]));
                if (n.size() < 3 || n.size() > 10) continue;
                String c = "c" + (n[0] == 'f' ? n.substr(1) : n);
                for (const String& t : {n + "f", n + "l", c, c + "f", c + "l"}) want_name(t);
            }
        for (const String& h : lx.includes) {
            if (!h.starts_with("linux/")) continue;
            bool netlink = h == "linux/netlink.h" || h == "linux/neighbour.h" || h == "linux/genetlink.h";
            StringView names = h == "linux/rtnetlink.h" ? " nlmsghdr rtattr rtmsg rtnexthop tcmsg ifinfomsg ifaddrmsg "
                             : h == "linux/if_link.h"   ? " nlmsghdr rtattr ifinfomsg "
                             : h == "linux/if_addr.h"   ? " nlmsghdr rtattr ifaddrmsg "
                             : netlink                  ? " nlmsghdr "
                             : h == "linux/input.h"     ? " input_absinfo "
                                                        : "";
            for (StringView w : split(names, ' '))
                if (!w.empty()) want_name(w);
        }
        for (usize i = first; i < f.work.size(); ++i) builtin(f.work[i]);
        for (u32 s = max(f.nsym, f.syms_seen); s < interner().size(); ++s) builtin(s);
        f.syms_seen = interner().size();
    }
    void load_marked_records() {
        while (!f.work.empty()) {
            u32 sym = f.work.back() & ~by_runtime;
            bool rt = f.work.back() & by_runtime;
            f.work.pop_back();
            each_record(f, sym, [&](u32 pi, u32 k) {
                if (record_loaded(f, pi, k)) return false;
                const Payload pl = payload(pi, k);
                if (pl.ns() && rt) return false;
                set_loaded(pi, k);
                for (u32 q = 0; q < pl.count(); ++q) want_in(pl.rt(), u32_at(pl.uses + 4 * q));
                return false;
            });
        }
    }
    bool settle_conds() {
        bool any = false;
        for (u32 c : f.conds) {
            const u32 pi = c >> 20, k = c & 0xfffff;
            if (record_loaded(f, pi, k)) continue;
            const Payload pl = payload(pi, k);
            bool all = true;
            for (u32 q = 0; q < pl.ntrig && all; ++q) {
                u32 u = u32_at(pl.trig + 4 * q);
                all = u < f.nsym && (f.need[u] & 1);
            }
            if (!all) continue;
            set_loaded(pi, k);
            any = true;
            for (u32 q = 0; q < pl.count(); ++q) want(u32_at(pl.uses + 4 * q));
            load_marked_records();
        }
        return any;
    }
    void load_to_fixpoint() {
        load_marked_records();
        for (bool more = true; more;) {
            more = false;
            for (LibraryLoad::Gate& gt : f.gates) {
                for (u32 q = 0; q < gt.nword && !gt.open; ++q) {
                    u32 u = u32_at(gt.words + 4 * q);
                    gt.open = u < f.nsym && (f.need[u] & 3);
                }
                if (!gt.open || !gt.nkey) continue;
                for (u32 q = 0; q < gt.nkey; ++q) want(u32_at(gt.keys + 4 * q));
                gt.nkey = 0;
                more |= !f.work.empty();
                load_marked_records();
            }
            more |= settle_conds();
        }
    }
    void decode(Vec<Token>& out, usize unit) {
        bool ok = true;
        const u32 nsym = f.nsym;
        usize count = 0, room = f.demand_room;
        struct Piece {
            const u8* p;
            u32 seg, n, keep, bytes;
            usize to;
        };
        Vec<Piece> keep;
        keep.reserve(f.nloaded + 64);
        Vec<usize> seg_end(f.parts.size(), 0);
        for (usize pi = 0; pi < f.parts.size() && ok; ++pi) {
            const LibraryLoad::Part& part = f.parts[pi];
            ChunkDir h{part.chunks, f.segs[pi].filter_end};
            Reader s = h.data();
            const usize size = usize(s.end - s.p);
            const u32 nchunk = s.ok ? h.n : 0;
            if (nchunk && h.stop(nchunk - 1) != size) s.ok = false;
            auto take = [&](u32 ci) {
                if (ci >= nchunk || h.at(ci) > h.stop(ci) || h.stop(ci) > size) s.ok = false;
                if (!s.ok) return;
                keep.push_back({s.p + h.at(ci), u32(pi), h.ntok(ci), h.ntok(ci), h.bytes(ci), count});
                count += h.ntok(ci);
            };
            u32 ai = 0;
            const u32 nword = s.ok ? (part.nrec + 63) / 64 : 0;
            const u64* bits = f.loaded.data() + part.word;
            const u8* ent = part.ent;
            for (u32 w = 0; w < nword && s.ok; ++w)
                for (u64 m = bits[w]; m && s.ok; m &= m - 1) {
                    const u32 k = w * 64 + u32(std::countr_zero(m));
                    const u32 chunk = u32_at(ent + 12 * usize(k) + 8);
                    for (; ai < part.nalways && u32_at(part.always + 4 * ai) < chunk; ++ai)
                        take(u32_at(part.always + 4 * ai));
                    take(chunk);
                }
            for (; ai < part.nalways && s.ok; ++ai) take(u32_at(part.always + 4 * ai));
            ok &= s.ok && count > (pi ? seg_end[pi - 1] : 0) && keep.back().n;
            if (ok && pi + 1 < f.parts.size()) --keep.back().keep, --count;
            seg_end[pi] = count;
        }
        lx.lib_demand_room = room;
        const usize room_for = count + unit + runtime_source_size / 2 + 65536 + demand_room + room;
        const bool parallel = jobs() > 1 && count >= 65536 && unit >= 65536 && out.empty();
        if (parallel) {
            out.resize(room_for);
            out.resize(count);
            prefault(out.data(), count * sizeof(Token));
        } else {
            SmallPages small((count + unit) * sizeof(Token) < (320u << 10));
            out.reserve(room_for + (lex_options.cxx ? template_room_beside(room_for) : 0));
            small.keep(out.data(), out.capacity() * sizeof(Token));
        }
        lx.c_shared_lib.clear();
        lx.lib_hooks.clear();
        usize nhook = 0;
        for (const LibraryLoad::Part& part : f.parts) nhook += part.nhook;
        lx.lib_hooks.reserve(nhook);
        for (usize pi = 0; pi < f.parts.size() && ok; ++pi) {
            const LibraryLoad::Seg& g = f.segs[pi];
            const LibraryLoad::Part& part = f.parts[pi];
            for (u32 q = 0; q < part.nhook; ++q)
                lx.lib_hooks.push_back({u16(u32_at(part.hooks + 8 * q)), u32_at(part.hooks + 8 * q + 4)});
            usize seg_from = pi ? seg_end[pi - 1] : 0, seg_to = seg_end[pi] + (pi + 1 < f.parts.size());
            if (g.kind != 1) lx.runtime_end = seg_to - 1;
            if (g.c_shared) lx.c_shared_lib.push_back({seg_from, seg_to});
        }
        auto decode_pieces = [&](usize k, usize e) {
            bool good = true;
            for (; k < e; ++k) {
                const Piece& x = keep[k];
                if (k + 2 < e)
                    for (u32 q = 0; q < min(keep[k + 2].bytes, 1024u); q += 64) __builtin_prefetch(keep[k + 2].p + q);
                const LibraryLoad::Seg& g = f.segs[x.seg];
                Reader cs{x.p, g.filter_end};
                cs.trusted = f.trusted, cs.sym_limit = nsym, cs.nstr = g.nstr, cs.nlazy = g.nlazy;
                if (!parallel) out.resize(x.to + x.keep);
                if (x.keep < x.n)
                    good &= x.bytes >= 12 + 4 * usize(x.n) && (u32_at(x.p + 8 + 4 * usize(x.n)) & 127) == u32(Tok::Eof);
                cs.tokens(out.data() + x.to, x.n, x.keep, g.str_base, g.lazy_base);
                good &= cs.ok && cs.p == x.p + x.bytes;
            }
            return good;
        };
        if (ok && parallel) {
            Vec<u32> runs;
            for (usize k = 0, at = 0; k < keep.size(); ++k)
                if (keep[k].to >= at) runs.push_back(u32(k)), at = keep[k].to + 8192;
            Vec<u8> good(runs.size(), 0);
            parallel_for(iota_order(runs.size()), count / 8 * work_ns, [&](u32 r) {
                good[r] = decode_pieces(runs[r], r + 1 < runs.size() ? runs[r + 1] : keep.size());
            });
            ok = !contains(good, u8{0});
        } else if (ok) {
            ok = decode_pieces(0, keep.size());
        }
        if (!ok) fatal("FTLC's standard library is damaged: reinstall FTLC");
        if (!out.empty() && out.back().kind == Tok::Eof) {
            Token semi = out.back();
            semi.kind = Tok::Semi;
            out.insert(out.end() - 1, semi);
        }
    }
};

}

usize demand_library(void* load, u32 sym, LexResult& lx, Vec<Pair<usize, u32>>& recs) {
    LibraryLoad& f = *static_cast<LibraryLoad*>(load);
    if (sym >= f.nsym || (f.need[sym] & 1) || !each_record(f, sym, [](u32, u32) { return true; })) return 0;
    Vec<u32> fresh;
    Filter flt{f, lx, &fresh};
    flt.want(sym);
    flt.load_marked_records();
    while (flt.settle_conds()) {}
    Vec<Token> out;
    bool ok = true;
    sort(fresh);
    Vec<u32> mine;
    for (usize pi = 0, at = 0; pi < f.parts.size() && at < fresh.size() && ok; ++pi) {
        const LibraryLoad::Seg& g = f.segs[pi];
        const LibraryLoad::Part& part = f.parts[pi];
        mine.clear();
        for (; at < fresh.size() && fresh[at] < part.first + part.nrec; ++at)
            mine.push_back(u32(fresh[at] - part.first));
        if (mine.empty()) continue;
        ChunkDir h{part.chunks, g.filter_end};
        Reader s = h.data();
        const u8* data = s.p;
        usize from = lx.tokens.size() + out.size();
        if (g.kind != 1 && (lx.runtime_demanded.empty() || lx.runtime_demanded.back().second != from))
            lx.runtime_demanded.push_back({from, from});
        for (u32 rec : mine) {
            u32 ci = u32_at(part.ent + 12 * usize(rec) + 8);
            ok &= ci < h.n && h.at(ci) <= h.stop(ci) && h.stop(ci) <= usize(s.end - data);
            if (!ok) break;
            u32 key = u32_at(part.ent + 12 * usize(rec)), n = h.ntok(ci), bytes = h.bytes(ci);
            recs.push_back({lx.tokens.size() + out.size(), key < f.nsym ? key : 0});
            Reader cs{data + h.at(ci), g.filter_end};
            cs.trusted = f.trusted, cs.sym_limit = f.nsym, cs.nstr = g.nstr, cs.nlazy = g.nlazy;
            cs.tokens(out, n, g.str_base, g.lazy_base);
            ok &= cs.ok && cs.p == data + h.at(ci) + bytes;
        }
        if (g.kind != 1) lx.runtime_demanded.back().second = lx.tokens.size() + out.size();
        if (g.c_shared) lx.c_shared_lib.push_back({from, lx.tokens.size() + out.size()});
    }
    if (!ok) fatal("FTLC's standard library is damaged: reinstall FTLC");
    if (lx.tokens.size() + out.size() + 1 > lx.tokens.capacity()) fatal("internal: token stream capacity exceeded");
    lx.tokens.insert(lx.tokens.end(), out.begin(), out.end());
    return out.size();
}

bool library_left_out(const void* load, u32 sym) {
    if (!load) return false;
    const LibraryLoad& f = *static_cast<const LibraryLoad*>(load);
    if (sym >= f.nsym || f.body_part.empty()) return false;
    return each_record(f, sym, [&](u32 pi, u32 k) { return !record_loaded(f, pi, k); });
#if FTLC_CUDA
}

bool library_headers_lack(const void* load, u32 sym, const Vec<String>& headers) {
    if (!load) return false;
    const LibraryLoad& f = *static_cast<const LibraryLoad*>(load);
    if (sym >= f.nsym || f.body_part.empty()) return false;
    if (any_of(headers, [](const String& h) { return h.starts_with("bits/") || h.starts_with("ext/"); })) return false;
    Vec<StringView> names(headers.begin(), headers.end());
    for (const char* h : {"tgmath.h", "ctgmath", "complex.h", "ccomplex"})
        if (contains(headers, h)) names.insert(names.end(), {"cmath", "complex"});
    bool elsewhere = false;
    const bool here = each_record(f, sym, [&](u32 pi, u32 k) {
        if (f.segs[pi].kind != 1 || !record_loaded(f, pi, k)) return false;
        elsewhere = true;
        return prelude_section_wanted(f.segs[pi].headers, names, false);
    });
    return elsewhere && !here;
#endif
}

void library_demand_keys(void* load, Vec<u32>& out) {

    LibraryLoad& f = *static_cast<LibraryLoad*>(load);
    const u8* need = f.need.data();
    out.reserve(out.size() + f.demand.size());
    for (u32 k : f.demand)
        if (!(need[k] & 1)) out.push_back(k);
}

usize library_mark_demand_keys(void* load, Vec<u8>& pend, usize size) {
    LibraryLoad& f = *static_cast<LibraryLoad*>(load);
    if (f.demand.empty()) return 0;
    if (f.nsym > pend.size()) pend.resize(max<usize>(f.nsym, size));
    const u8* need = f.need.data();
    u8* p = pend.data();
    usize open = 0;
    for (u32 k : f.demand)
        if (!(need[k] & 1)) open += !p[k], p[k] |= 2;
    return open;
}

void mark_in_place(LibraryLoad& f, bool on) {
    if (on) {
        f.in_place_marked.clear();
        for (u32 k : f.in_place)
            if (!(f.need[k] & 1)) f.need[k] |= 1, f.in_place_marked.push_back(k);
    } else {
        for (u32 k : f.in_place_marked) f.need[k] &= 2;
        f.in_place_marked.clear();
    }
}

void place_library_tokens(void* load, const Token* unit, usize n, LexResult& lx) {
    LibraryLoad& f = *static_cast<LibraryLoad*>(load);
    lx.lib_load = load;
    Filter flt{f, lx};
    if (!flt.init()) fatal("FTLC's standard library is damaged: reinstall FTLC");
#ifdef FTL_CHECKED
    if (!lx.unit_syms.empty()) {
        Vec<u8> have(max<usize>(interner().size(), f.nsym), 0);
        for (u32 s : lx.unit_syms) have[s] = 1;
        for (usize k = 0; k < n; ++k)
            if (unit[k].kind == Tok::Ident && unit[k].sym < f.nsym && !have[unit[k].sym])
                fatal(unit[k].loc(), "internal: unit_syms misses '{}'", interner().name(unit[k].sym));
    }
#endif
    flt.mark(unit, n);
    flt.load_to_fixpoint();
#ifdef FTL_CHECKED
    if (debug_env().image_records)
        for (u32 pi = 0; pi < f.parts.size(); ++pi)
            for (u32 k = 0; k < f.parts[pi].nrec; ++k)
                if (u32 key = u32_at(f.parts[pi].ent + 12 * usize(k));
                    record_loaded(f, pi, k) && key < f.nsym && flt.payload(pi, k).rt()) {
                    StringView name = interner().name(key);
                    std::fprintf(stderr, "libload %.*s\n", int(name.size()), name.data());
                }
#endif
    mark_in_place(f, true);
    flt.decode(lx.tokens, n + n / 8);
    f.user_start = lx.tokens.size() - 1;
}

usize reload_library_for_pasted_names(LibraryLoad& load, LexResult& lx) {
    LibraryLoad& f = load;
    if (!lx.pasted_name && lx.pasted_syms.empty()) return f.user_start;
    Filter flt{f, lx};
    usize before = f.nloaded;
    lx.unit_syms.clear();
    if (!lx.pasted_name) lx.unit_syms.swap(lx.pasted_syms);
    mark_in_place(f, false);
    flt.mark(lx.tokens.data() + f.user_start, lx.tokens.size() - f.user_start);
    lx.unit_syms.clear();
    flt.load_to_fixpoint();
    mark_in_place(f, true);
    if (f.nloaded == before) return f.user_start;
    Vec<Token> out;
    usize unit = lx.tokens.size() - f.user_start;
    flt.decode(out, unit);
    if (!out.empty() && out.back().kind == Tok::Eof) out.pop_back();
    usize user_start = out.size();
    out.insert(out.end(), lx.tokens.begin() + f.user_start, lx.tokens.end());
    lx.tokens.swap(out);
    return f.user_start = user_start;
}

}
