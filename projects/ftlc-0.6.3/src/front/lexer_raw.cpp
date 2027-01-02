// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/predef.cpp"
#include "front/ident_ranges.h"
#include "support/scan.h"

namespace Ftl {

namespace {

constexpr u32 kw_base = u32(Tok::KwInt);
enum : u8 { SufHashHash = 1 };
enum : u8 { SufDigraph = 2 };
static const char* digraph_spelling(Tok k) {
    return k == Tok::LBrack ? "<:" : k == Tok::RBrack ? ":>" : k == Tok::LBrace ? "<%" : k == Tok::RBrace ? "%>" : "%:";
}

enum : u8 { CcIdStart = 1, CcIdChar = 2, CcBlankCommentOrSplice = 4, CcLiteralPrefix = 8, CcPunct = 16, CcNameGoesOn = 32 };
struct CharClassTable {
    u8 c[256] = {};
    constexpr CharClassTable() {
        for (int k = 0; k < 256; ++k) {
            bool start = (k >= 'a' && k <= 'z') || (k >= 'A' && k <= 'Z') || k == '_' || k == '$';
            bool digit = k >= '0' && k <= '9';
            bool space =
                k == ' ' || k == '\t' || k == '\r' || k == '\f' || k == '\v' || k == '\n' || k == '\\' || k == '/';
            bool prefix = k == 'R' || k == 'L' || k == 'U' || k == 'u';
            bool punct = false;
            for (const char* q = "(){}[];,?~:+-*/%^!=&|<>"; *q; ++q) punct |= *q == k;
            c[k] = u8(
                (start ? CcIdStart : 0) | (start || digit ? CcIdChar : 0) | (space ? CcBlankCommentOrSplice : 0)
                | (prefix ? CcLiteralPrefix : 0) | (punct ? CcPunct : 0)
                | (k >= 0x80 || k == '\\' || k == '$' ? CcNameGoesOn : 0)
            );
        }
    }
};
constexpr CharClassTable char_class;
enum : u8 {
    FastSlow, FastIdent, FastPrefix, FastSingle, FastMulti, FastBlank, FastNewline, FastDigit, FastSlash, FastDot,
    FastQuote, FastTick, FastHash, FastPercent
};
struct FastTable {
    u8 cls[256] = {};
    Tok one[256] = {}, eq[256] = {}, twice[256] = {};
    constexpr FastTable() {
        for (int c = 0; c < 256; ++c)
            if (char_class.c[c] & CcIdStart) cls[c] = char_class.c[c] & CcLiteralPrefix ? FastPrefix : FastIdent;
            else if (c >= '0' && c <= '9') cls[c] = FastDigit;
        for (char c : {' ', '\t', '\r', '\f', '\v'}) cls[u8(c)] = FastBlank;
        cls[u8('\n')] = FastNewline, cls[u8('/')] = FastSlash;
        cls[u8('.')] = FastDot, cls[u8('"')] = FastQuote, cls[u8('\'')] = FastTick;
        cls[u8('#')] = FastHash, cls[u8('%')] = FastPercent;
        auto put = [&](char c, u8 k, Tok a, Tok b = Tok::Eof, Tok d = Tok::Eof) {
            u8 i = u8(c);
            cls[i] = k, one[i] = a, eq[i] = b, twice[i] = d;
        };
        put('(', FastSingle, Tok::LParen), put(')', FastSingle, Tok::RParen), put('{', FastSingle, Tok::LBrace);
        put('}', FastSingle, Tok::RBrace), put('[', FastSingle, Tok::LBrack), put(']', FastSingle, Tok::RBrack);
        put(';', FastSingle, Tok::Semi), put(',', FastSingle, Tok::Comma), put('?', FastSingle, Tok::Question);
        put('~', FastSingle, Tok::Tilde);
        put('+', FastMulti, Tok::Plus, Tok::PlusEq, Tok::PlusPlus);
        put('-', FastMulti, Tok::Minus, Tok::MinusEq, Tok::MinusMinus);
        put('*', FastMulti, Tok::Star, Tok::StarEq), put('^', FastMulti, Tok::Caret, Tok::CaretEq);
        put('!', FastMulti, Tok::Bang, Tok::Ne), put('=', FastMulti, Tok::Assign, Tok::EqEq);
        put('&', FastMulti, Tok::Amp, Tok::AmpEq, Tok::AmpAmp);
        put('|', FastMulti, Tok::Pipe, Tok::PipeEq, Tok::PipePipe);
        put('<', FastMulti, Tok::Lt, Tok::Le, Tok::Shl), put('>', FastMulti, Tok::Gt, Tok::Ge, Tok::Shr);
        put(':', FastMulti, Tok::Colon, Tok::Eof, Tok::ColonColon);
    }
};
constexpr FastTable fast;
struct PunctTable {
    u8 row[256] = {}, col[256] = {};
    u16 e[32][16] = {};
    constexpr PunctTable() {
        u8 rows = 0;
        const char* seconds = "=+-&|<>:./*%0";
        for (u8 k = 0; seconds[k]; ++k) col[u8(seconds[k])] = u8(k + 1);
        for (int d = '0'; d <= '9'; ++d) col[d] = col[u8('0')];
        for (int c = 0; c < 256; ++c) {
            u8 k = fast.cls[c];
            if (k != FastSingle && k != FastMulti && k != FastDot && k != FastSlash) continue;
            row[c] = ++rows;
            for (int j = 0; j < 14; ++j) {
                char d = j ? seconds[j - 1] : ' ';
                auto put = [&](Tok t, u32 n) { e[rows][j] = u16(u32(t) | n << 8 | 0x8000); };
                if (k == FastDot) {
                    if (d != '.' && d != '0') put(Tok::Dot, 1);
                } else if (k == FastSlash) {
                    if (d != '/' && d != '*') put(d == '=' ? Tok::SlashEq : Tok::Slash, d == '=' ? 2 : 1);
                } else if (k == FastSingle) {
                    put(fast.one[c], 1);
                } else if (d == '=' && c != ':') {
                    put(fast.eq[c], 2);
                } else if (d == c && fast.twice[c] != Tok::Eof) {
                    if (c != ':' && c != '<' && c != '>') put(fast.twice[c], 2);
                } else if (c == '-' && d == '>') {
                    put(Tok::Arrow, 2);
                } else if (!(c == '<' && (d == ':' || d == '%')) && !(c == ':' && d == '>')) {
                    put(fast.one[c], 1);
                }
            }
        }
    }
    u32 at(u8 c, u8 d) const { return e[row[c]][col[d]]; }
};
constexpr PunctTable puncts;
inline bool is_id_start(char c) { return char_class.c[u8(c)] & CcIdStart; }
inline bool is_digit(char c) { return c >= '0' && c <= '9'; }
inline u32 hex_digit(char c) { return u32(is_digit(c) ? c - '0' : (c | 32) - 'a' + 10); }
inline bool is_id_char(char c) { return char_class.c[u8(c)] & CcIdChar; }
static bool imag_suffix(char c) { return (c | 32) == 'i' || (c | 32) == 'j'; }
u8 floatn_suffix(StringView s, bool c) {
    u8 imag = 0;
    if (c && s.size() > 1 && (imag_suffix(s.back()) || imag_suffix(s.front()))) {
        imag = SufImag;
        imag_suffix(s.back()) ? s.remove_suffix(1) : s.remove_prefix(1);
    }
    char l[5] = {};
    if (s.size() > 4) return 0;
    for (usize i = 0; i < s.size(); ++i) l[i] = char(s[i] | 32);
    StringView w(l, s.size());
    u8 f = w == "f32" ? SufFloat | SufFloatN : w == "f64" ? SufFloatN : w == "f32x" ? SufFloatN | SufUnsigned
        : w == "f64x" ? SufLong : w == "f16" ? SufSoft | SufFloat : w == "f128" || w == "q" ? SufSoft | SufLong
        : w == "bf16" ? SufSoft | SufUnsigned : 0;
    return f ? f | imag : 0;
}
inline bool int_suffix_ok(StringView s, bool cxx) {
    bool u = (s[0] | 32) == 'u';
    if (u) s.remove_prefix(1);
    if (s.starts_with("ll") || s.starts_with("LL")) s.remove_prefix(2);
    else if (!s.empty() && ((s[0] | 32) == 'l' || (cxx && (s[0] | 32) == 'z'))) s.remove_prefix(1);
    if (!u && !s.empty() && (s[0] | 32) == 'u') s.remove_prefix(1);
    return s.empty();
}
bool c_suffix(StringView s, bool is_float) {
    if (imag_suffix(s.back())) s.remove_suffix(1);
    else if (imag_suffix(s.front())) s.remove_prefix(1);
    if (s.empty()) return true;
    if (is_float) {
        String l(s);
        for (char& c : l) c = char(c | 32);
        for (StringView ok : {"f", "l", "w", "q", "df", "dd", "dl", "f16", "f32", "f64", "f128", "f32x", "f64x", "bf16"})
            if (l == ok) return true;
        return false;
    }
    bool u = (s[0] | 32) == 'u';
    if (u) s.remove_prefix(1);
    if (s.starts_with("ll") || s.starts_with("LL") || s.starts_with("wb") || s.starts_with("WB")) s.remove_prefix(2);
    else if (!s.empty() && (s[0] | 32) == 'l') s.remove_prefix(1);
    if (!u && !s.empty() && (s[0] | 32) == 'u') s.remove_prefix(1);
    return s.empty();
}
inline bool splice_joins(char a, const char* at, const char* end) {
    for (const char* r = at; r < end && *r == '\\'; at = ++r) {
        for (++r; r < end && (*r == ' ' || *r == '\t'); ++r) {}
        if (r < end && *r == '\r') ++r;
        if (r >= end || *r != '\n') break;
    }
    char b = at < end ? *at : 0;
    auto word = [](char c) { return std::isalnum(u8(c)) || c == '_' || c == '$' || u8(c) >= 0x80; };
    static constexpr const char* puncts = "+-*/%^&|<>=!:#.";
    if (!a || !b) return false;
    if (a == '\\') return true;
    if (a == '"' || a == '\'') return word(b);
    if (word(a) || a == '.') return word(b) || std::strchr(".(\"'+-", b);
    return std::strchr(puncts, a) && std::strchr(puncts, b);
}

struct ShortWord {
    u64 lo, hi;
    u32 n;
};
#if defined(__x86_64__) && !defined(FTL_LEX_SWAR)
[[gnu::always_inline]] inline __m128i load_bytes(const char* s) {
    return _mm_loadu_si128(reinterpret_cast<const __m128i*>(s));
}
[[gnu::always_inline]] inline u32 id_run(__m128i w) {
    __m128i lower = _mm_or_si128(w, _mm_set1_epi8(0x20));
    __m128i alpha = _mm_cmpgt_epi8(_mm_add_epi8(lower, _mm_set1_epi8(127 - 'z')), _mm_set1_epi8(127 - 26));
    __m128i digit = _mm_cmpgt_epi8(_mm_add_epi8(w, _mm_set1_epi8(127 - '9')), _mm_set1_epi8(127 - 10));
    __m128i other = _mm_or_si128(_mm_cmpeq_epi8(w, _mm_set1_epi8('_')), _mm_cmpeq_epi8(w, _mm_set1_epi8('$')));
    return u32(__builtin_ctz(~u32(_mm_movemask_epi8(_mm_or_si128(_mm_or_si128(alpha, digit), other)))));
}
[[gnu::always_inline]] inline u32 id_run(const char* s) { return id_run(load_bytes(s)); }
[[gnu::always_inline]] inline u32 space_run(const char* s) {
    return u32(__builtin_ctz(~u32(_mm_movemask_epi8(_mm_cmpeq_epi8(load_bytes(s), _mm_set1_epi8(' '))))));
}
constexpr signed char keep_bytes[32] = {-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1};
[[gnu::always_inline]] inline ShortWord short_word(const char* s) {
    __m128i w = load_bytes(s);
    u32 n = id_run(w);
    w = _mm_and_si128(w, _mm_loadu_si128(reinterpret_cast<const __m128i*>(keep_bytes + 16 - n)));
    return {u64(_mm_cvtsi128_si64(w)), u64(_mm_cvtsi128_si64(_mm_unpackhi_epi64(w, w))), n};
}
#else
static_assert(std::endian::native == std::endian::little);
constexpr u64 byte_ones = 0x0101010101010101, byte_tops = 0x8080808080808080;
[[gnu::always_inline]] inline u64 load_word(const char* s) {
    u64 w;
    std::memcpy(&w, s, 8);
    return w;
}
[[gnu::always_inline]] inline u64 name_ends(u64 w) {
    u64 x = w & ~byte_tops, lower = x | byte_ones * 0x20, next = lower + byte_ones;
    u64 alpha = (lower + byte_ones * (0x7f - '`')) ^ (next + byte_ones * (0x7f - '{')), underscore = next & ~(x << 2);
    u64 not_digit = (x ^ byte_ones * '0') + byte_ones * (0x80 - 10);
    return ((not_digit & ~(alpha | underscore)) | w) & byte_tops;
}
[[gnu::always_inline]] inline ShortWord short_word(const char* s) {
    u64 lo = load_word(s), z = name_ends(lo);
    if (z) return {lo & (z ^ (z - 1)) >> 8, 0, u32(std::countr_zero(z)) / 8};
    u64 hi = load_word(s + 8);
    z = name_ends(hi);
    if (!z) return {lo, hi, 16};
    return {lo, hi & (z ^ (z - 1)) >> 8, 8 + u32(std::countr_zero(z)) / 8};
}
[[gnu::always_inline]] inline u32 id_run(const char* s) { return short_word(s).n; }
[[gnu::always_inline]] inline u32 space_run(const char* s) {
    if (u64 z = load_word(s) ^ byte_ones * ' ') return u32(std::countr_zero(z)) / 8;
    u64 z = load_word(s + 8) ^ byte_ones * ' ';
    return z ? 8 + u32(std::countr_zero(z)) / 8 : 16;
}
#endif

constexpr u32 local_sym = 0x80000000u;
struct ChunkLex {
    const Vec<const char*>* stops = nullptr;
    const Vec<const char*>* stop_lines = nullptr;
    usize next = 0;
    usize stopped = ~usize{0};
    u32 end_line = 1;
    u32 line0 = 0;
    bool failed = false;
    const Vec<u8>* usable = nullptr;
    struct Name {
        const char* s;
        u32 len;
        u64 h;
    };
    Vec<Name> names;
    Vec<u32> slots = Vec<u32>(1024, 0);
    void reset() {
        next = 0, stopped = ~usize{0}, end_line = 1, line0 = 0, failed = false;
        names.clear();
        std::memset(slots.data(), 0, slots.size() * sizeof(u32));
    }
    u32 local(const char* s, u32 len, u64 h) {
        usize mask = slots.size() - 1;
        usize i = h & mask;
        for (;; i = (i + 1) & mask) {
            u32 v = slots[i];
            if (!v) break;
            const Name& n = names[v - 1];
            if (n.h == h && n.len == len && std::memcmp(n.s, s, len) == 0) return (v - 1) | local_sym;
        }
        u32 id = u32(names.size());
        names.push_back({s, len, h});
        if (names.size() * 2 > slots.size()) {
            slots.assign(slots.size() * 2, 0);
            mask = slots.size() - 1;
            for (u32 k = 0; k < names.size(); ++k) {
                usize j = names[k].h & mask;
                while (slots[j]) j = (j + 1) & mask;
                slots[j] = k + 1;
            }
        } else {
            slots[i] = id + 1;
        }
        return id | local_sym;
    }
};

namespace Lit {
using Plugin::Holes;

struct Seg {
    bool hole;
    const char* b;
    const char* e;
};

//@names-reported (the library image's name filter: an expansion is lexed into the unit's tokens, which it sees)
void template_string(const Plugin::LiteralIn& in, Plugin::Out& out) {
    String fmt;
    usize holes = 0;
    for (const Plugin::LiteralIn::Part& p : in.parts) {
        if (p.hole) {
            fmt += "{}";
            ++holes;
            continue;
        }
        for (char c : in.part(p)) {
            if (c == '{' || c == '}') fmt += c;
            fmt += c;
        }
    }
    if (!holes) {
        String text;
        for (const Plugin::LiteralIn::Part& p : in.parts) text += in.part(p);
        out.code("std::string(", 0);
        out.string(text, 0);
        out.code(", " + std::to_string(text.size()) + "UL)", 0);
        return;
    }
    out.code("std::format(", 0);
    out.string(fmt, 0);
    for (const Plugin::LiteralIn::Part& p : in.parts) {
        if (!p.hole) continue;
        out.code(", (", p.begin);
        out.source(p.begin, p.end);
        out.code(")", p.end);
    }
    out.code(")", u32(in.text.size()));
}
//@end
const Plugin::Plugin template_strings{.name = "template string", .literal = template_string};

const Plugin::Plugin* kind_of(StringView tag) { return tag.empty() ? &template_strings : Plugin::find_literal(tag); }

const char* scan_body(const char* q, const char* e, u32 n, Holes style, Vec<Seg>* segs);

StringView tag_before(const char* lo, const char* q) {
    const char* b = q;
    while (b > lo && is_id_char(b[-1])) --b;
    while (b < q && is_digit(*b)) ++b;
    return StringView(b, usize(q - b));
}

const char* skip_literal(const char* lo, const char* q, const char* e) {
    const Plugin::Plugin* pl = kind_of(tag_before(lo, q));
    Holes style = pl ? pl->holes : Holes::Dollar;
    u32 n = 0;
    while (q < e && *q == '`') ++q, ++n;
    const char* c = scan_body(q, e, n, style, nullptr);
    return c ? c + n : nullptr;
}

void drop_crlf_cr(String& s) {
    usize w = 0;
    for (usize i = 0; i < s.size(); ++i)
        if (!(s[i] == '\r' && i + 1 < s.size() && s[i + 1] == '\n')) s[w++] = s[i];
    s.resize(w);
}

const char* raw_string_open(const char* lo, const char* q, const char* e) {
    if (q <= lo || q[-1] != 'R') return nullptr;
    const char* pre = q - 1;
    if (pre > lo && (pre[-1] == 'L' || pre[-1] == 'u' || pre[-1] == 'U')) --pre;
    else if (pre - lo >= 2 && pre[-1] == '8' && pre[-2] == 'u') pre -= 2;
    if (pre > lo && is_id_char(pre[-1])) return nullptr;
    const char* d = q + 1;
    const char* o = d;
    while (o < e && o - d <= 16 && *o != '(' && *o != ')' && *o != '\\' && *o != ' ' && *o != '\t'
           && *o != '\n' && *o != '\r' && *o != '\v' && *o != '\f')
        ++o;
    return o < e && *o == '(' && o - d <= 16 ? o : nullptr;
}
const char* raw_string_close(const char* q, const char* o, const char* e) {
    String close = ")" + String(q + 1, o) + "\"";
    usize at = StringView(o, usize(e - o)).find(close);
    return at == StringView::npos ? nullptr : o + at + close.size();
}

bool digit_separator(const char* lo, const char* q, const char* e) {
    if (q + 1 >= e || !is_id_char(q[1])) return false;
    const char* b = q;
    while (b > lo && (is_id_char(b[-1]) || b[-1] == '\'' || b[-1] == '.')) --b;
    return b < q && is_digit(*b);
}

const char* skip_token(const char* lo, const char* q, const char* e) {
    char c = *q;
    if (c == '"' || (c == '\'' && !digit_separator(lo, q, e))) {
        if (const char* d = c == '"' ? raw_string_open(lo, q, e) : nullptr) return raw_string_close(q, d, e);
        ++q;
        while (q < e && *q != c && *q != '\n') q += *q == '\\' ? 2 : 1;
        return q < e && *q == c ? q + 1 : q < e ? q : e;
    }
    if (c == '/' && q + 1 < e && q[1] == '/') {
        while (q < e && *q != '\n')
            q += *q != '\\' || q + 1 == e ? 1 : q[1] == '\n' ? 2 : q[1] == '\r' && q + 2 < e && q[2] == '\n' ? 3 : 1;
        return q;
    }
    if (c == '/' && q + 1 < e && q[1] == '*') {
        q += 2;
        while (q + 1 < e && !(q[0] == '*' && q[1] == '/')) ++q;
        return q + 2 < e ? q + 2 : e;
    }
    if (c == '`') return skip_literal(lo, q, e);
    return q;
}

const char* skip_hole(const char* lo, const char* q, const char* e) {
    int depth = 1;
    while (q < e) {
        const char* t = skip_token(lo, q, e);
        if (!t) return nullptr;
        if (t != q) {
            q = t;
            continue;
        }
        char c = *q;
        if (c == '{') ++depth;
        else if (c == '}' && --depth == 0) return q;
        ++q;
    }
    return nullptr;
}

const char* scan_body(const char* q, const char* e, u32 n, Holes style, Vec<Seg>* segs) {
    const char* lo = q;
    const char* t = q;
    auto text = [&](const char* b, const char* x) {
        if (segs && x > b) segs->push_back({false, b, x});
    };
    while (q < e) {
        char c = *q;
        if (c == '`') {
            u32 m = 0;
            const char* r = q;
            while (r < e && *r == '`') ++r, ++m;
            if (m == n) {
                text(t, q);
                return q;
            }
            q = r;
            continue;
        }
        if (n == 1 && c == '\\' && q + 1 < e) {
            if (q[1] == '$' || q[1] == '{') {
                text(t, q);
                t = q + 1;
            }
            q += 2;
            continue;
        }
        const char* open = nullptr;
        if (style == Holes::Brace && n == 1) {
            if ((c == '{' || c == '}') && q + 1 < e && q[1] == c) {
                text(t, q + 1);
                q += 2;
                t = q;
                continue;
            }
            if (c == '{') {
                text(t, q);
                open = q;
            }
        } else if (c == '$') {
            const char* r = q;
            while (r < e && *r == '$') ++r;
            if (u32(r - q) >= n && r < e && *r == '{') {
                text(t, r - n);
                open = r;
            } else {
                q = r;
                continue;
            }
        }
        if (open) {
            const char* close = skip_hole(lo, open + 1, e);
            if (!close) return nullptr;
            if (segs) segs->push_back({true, open + 1, close});
            q = t = close + 1;
            continue;
        }
        ++q;
    }
    return nullptr;
}

String kinds_list() {
    String s;
    for (const Plugin::Plugin* p : Plugin::all())
        for (const char* k : p->literals)
            if (k) s += "'" + String(k) + "', ";
    return s + "template strings (untagged)";
}

}

class TokenOut {
    Vec<Token>& v_;
    Token *b_, *w_, *e_;
    usize room_ = 16;

public:
    explicit TokenOut(Vec<Token>& v) : v_(v), b_(v.data()), w_(b_ + v.size()), e_(w_) {}
    TokenOut(const TokenOut&) = delete;
    TokenOut& operator=(const TokenOut&) = delete;

    [[gnu::noinline]] Token* grow(Token* w) {
        usize n = usize(w - b_), spare = v_.capacity() - n, want = room_;
        room_ = min<usize>(room_ * 2, 256);
        if (spare < want) {
            if (spare >= 4) want = spare;
            else v_.reserve(max(v_.capacity() * 2, n + want));
        }
        v_.resize(n + want);
        b_ = v_.data(), w_ = b_ + n, e_ = b_ + v_.size();
        return w_;
    }
    Token* cursor() const { return w_; }
    Token* limit() const { return e_; }
    void advance_to(Token* w) { w_ = w; }
    void trim() { v_.resize(size()), e_ = w_; }

    usize size() const { return usize(w_ - b_); }
    bool empty() const { return w_ == b_; }
    Token& back() { return w_[-1]; }
    Token& operator[](usize i) { return b_[i]; }
    Token& emplace_back() {
        if (w_ == e_) [[unlikely]] grow(w_);
        return *w_++;
    }
    void push_back(const Token& t) { emplace_back() = t; }
    void pop_back() { *--w_ = Token{}; }
};

struct RawLexer {
    bool cxx_here() const {
        if (!cxx || lex_options.c_ranges.empty()) return cxx;
        for (auto [b, e] : lex_options.c_ranges)
            if (p >= b && p < e) return false;
        return true;
    }
    const char* p;
    const char* end;
    const char* line_begin;
    LexResult& out;
    TokenOut toks;
    const char* stop;
    ChunkLex* chunk = nullptr;
    ChunkLex* resume = nullptr;
    const UnsupportedFeature* np_suffix = nullptr;
    u32 line = 1;
    int depth = 0;
    bool lazy_bodies = false, in_directive = false, saw_assign = false;
#if FTLC_CUDA
    bool global_next = false;
#endif
    bool wide_escape = false;
    bool uneval_escape = false;
    bool in_define = false;
    bool in_if = false;
    bool at_line_start = true;
    bool keep_pp_numbers = true;
    bool bad_suffix = false;
    char no_digits = 0;
    char odd_suffix = 0;
    bool spellings = lex_options.spellings;
    bool cxx = lex_options.cxx;
    char bad_digit = 0;
    bool needs_splice = false;
    bool quit_at_splice = false;
    usize outer_use = ~usize{0};

    RawLexer(const StringView& src, LexResult& o, Vec<Token>& t)
        : p(src.data()), end(src.data() + src.size()), line_begin(src.data()), out(o), toks(t), stop(end) {}
    RawLexer(const char* b, const char* e, LexResult& o, Vec<Token>& t)
        : p(b), end(e), line_begin(b), out(o), toks(t), stop(e) {}

    bool chunk_stop() {
        ChunkLex* c = chunk ? chunk : resume;
        const Vec<const char*>& b = *c->stops;
        usize j = c->next;
        while (b[j] < p) ++j;
        if (b[j] == p && line_begin == (*c->stop_lines)[j] && at_line_start && (!c->usable || (*c->usable)[j])) {
            c->stopped = j;
            c->end_line = line;
            return true;
        }
        if (b[j] == p) ++j;
        c->next = j;
        stop = b[j];
        return false;
    }
    void fail_chunk() const { chunk->failed = true; }
    u32 intern_name(StringView n) const {
        if (!chunk) {
            u32 sym = interner().intern(n);
            first_use(sym);
            return sym;
        }
        char* copy = static_cast<char*>(arena().alloc(n.size() + 1, 1));
        std::memcpy(copy, n.data(), n.size());
        copy[n.size()] = 0;
        return chunk->local(copy, u32(n.size()), Interner::hash_call(n));
    }

    SrcLoc here() const { return {line, u32(p - line_begin + 1)}; }

    bool in_number(const char* s) const {
        const char* q = p;
        while (q > s && (is_id_char(q[-1]) || q[-1] == '\'' || q[-1] == '.')) --q;
        return q < p && is_digit(*q) && p + 1 < end && is_id_char(p[1]);
    }
    bool raw_string_end(const char* lo) {
        const char* o = Lit::raw_string_open(lo, p, end);
        const char* e = o ? Lit::raw_string_close(p, o, end) : nullptr;
        if (!e) return false;
        for (const char* q = p; q < e; ++q)
            if (*q == '\n') ++line, line_begin = q + 1;
        p = e;
        return true;
    }
    void lazy_body(Token& t) {
        const char* s = p;
        u32 l0 = line, c0 = u32(p - line_begin + 1);
        int d = 0;
#if FTLC_CUDA
        static constexpr auto plain = [] {
            Array<bool, 256> t{};
            for (usize c = 0; c < 256; ++c) t[c] = c != '\n' && c != '\'' && c != '"' && c != '/' && c != '{' && c != '}';
            return t;
        }();
#endif
        while (p < end) {
#if FTLC_CUDA
            const auto is_plain = [&](int k) { return plain[static_cast<u8>(p[k])]; };
            while (end - p >= 4 && is_plain(0) & is_plain(1) & is_plain(2) & is_plain(3)) p += 4;
            while (p < end && plain[static_cast<u8>(*p)]) ++p;
            if (p >= end) break;
#endif
            char c = *p;
            if (c == '\n') {
                ++p;
                ++line;
                line_begin = p;
                continue;
            }
            if (c == '\'' && p > s && in_number(s)) {
                ++p;
                continue;
            }
            if (c == '"' && p > s && p[-1] == 'R' && raw_string_end(s)) continue;
            if (c == '"' || c == '\'') {
                ++p;
                while (p < end && *p != c && *p != '\n') {
                    if (*p == '\\' && p + 1 < end && p[1] == '\n') {
                        p += 2;
                        ++line;
                        line_begin = p;
                        continue;
                    }
                    if (*p == '\\') ++p;
                    ++p;
                }
                if (p < end && *p == c) ++p;
                continue;
            }
            if (c == '/' && p + 1 < end && p[1] == '/') {
                while (p < end && *p != '\n') ++p;
                continue;
            }
            if (c == '/' && p + 1 < end && p[1] == '*') {
                p += 2;
                while (p + 1 < end && !(p[0] == '*' && p[1] == '/')) {
                    if (*p++ == '\n') {
                        ++line;
                        line_begin = p;
                    }
                }
                p += 2;
                continue;
            }
            ++p;
            if (c == '{') ++d;
            else if (c == '}' && --d == 0) break;
        }
        t.kind = Tok::LazyBody;
        t.ival = i64(out.lazy.size());
        out.lazy.push_back({s, u32(p - s), l0, c0});
        out.lazy_bytes += usize(p - s);
    }

    void skip_space() {
        const char* q = p;
        const char* e = end;
        while (q < e) {
            char c = *q;
            if (c == ' ' || c == '\t') {
                ++q;
                if (e - q >= 16 && *q == ' ') q += space_run(q);
            } else if (c == '\n') {
                ++q;
                ++line;
                line_begin = q;
                at_line_start = true;
                in_directive = in_define = in_if = false;
            } else if (char_class.c[u8(c)] & CcBlankCommentOrSplice) {
                p = q;
                if (!skip_other()) return;
                q = p;
            } else {
                break;
            }
        }
        p = q;
    }

    bool skip_other() {
        {
            char c = *p;
            if (c == '\r' || c == '\f' || c == '\v') {
                ++p;
            } else if (c == '\\') {
                return blank_backslash();
            } else if (c == '/' && p + 1 < end && p[1] == '/') {
                const char* nl = find_byte(p + 2, end, '\n', '\\');
                if (nl == end || *nl == '\n') {
                    p = nl;
                    return true;
                }
                line_comment_rest();
            } else if (c == '/' && p + 1 < end && p[1] == '*') {
                SrcLoc open = here();
                p += 2;
                const char* close = p;
                if (end - p > 1) {
                    const char* lim = end - 1;
                    const char* q = p;
                    for (;;) {
                        q = find_byte(q, lim, '\n', '/');
                        if (q >= lim) {
                            close = *lim == '/' && lim - 1 >= p && lim[-1] == '*' ? lim - 1 : lim;
                            break;
                        }
                        if (*q == '\n') {
                            ++line;
                            line_begin = ++q;
                        } else if (q > p && q[-1] == '*') {
                            close = q - 1;
                            break;
                        } else {
                            if (q[-1] == '\n') [[unlikely]]
                                spliced_close(q - 1);
                            ++q;
                        }
                    }
                }
                if (close + 2 > end || close[0] != '*' || close[1] != '/') {
                    if (chunk || (needs_splice && !lazy_bodies)) {
                        if (chunk) fail_chunk();
                        p = end;
                        return true;
                    }
                    fatal(open, "unterminated comment");
                }
                p = close + 2;
            } else {
                return false;
            }
        }
        return true;
    }

    [[gnu::noinline]] bool blank_backslash() {
        if (p + 1 < end && (p[1] == '\n' || p[1] == '\r')) {
            const char* at = p;
            p += (p[1] == '\r' && p + 2 < end && p[2] == '\n') ? 3 : 2;
            if (at > line_begin && splice_joins(at[-1], p, end)) needs_splice = true;
            ++line;
            line_begin = p;
            if (needs_splice && quit_at_splice) p = end;
            return true;
        }
        if (p + 1 < end && (p[1] == ' ' || p[1] == '\t') && blank_splice()) return odd_splice(), true;
        return false;
    }
    [[gnu::noinline]] void line_comment_rest() {
        while (p < end && *p != '\n')
            if (!splice_line()) {
                if (*p == '\\' && p + 1 < end && (p[1] == ' ' || p[1] == '\t') && blank_splice()) odd_splice();
                else ++p;
            }
    }
    void odd_splice() {
        needs_splice = true;
        if (quit_at_splice) p = end;
    }
    bool blank_splice() {
        const char* q = p + 1;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r')) ++q;
        if (q >= end || *q != '\n') return false;
        p = q;
        return true;
    }
    [[gnu::noinline, gnu::cold]] void spliced_close(const char* q) {
        for (const char* k = q;; k -= 2) {
            if (k[-1] == '\r') --k;
            while (k[-1] == ' ' || k[-1] == '\t') --k;
            if (k[-1] != '\\') return;
            if (k[-2] != '\n') {
                needs_splice |= k[-2] == '*';
                return;
            }
        }
    }
    bool spliced() {
        while (p < end && splice_line()) {}
        return p < end;
    }
    bool splice_line() {
        if (*p != '\\' || p + 1 >= end || (p[1] != '\n' && p[1] != '\r')) return false;
        p += (p[1] == '\r' && p + 2 < end && p[2] == '\n') ? 3 : 2;
        ++line;
        line_begin = p;
        return true;
    }

    bool ucn(u32& v) {
        int n = *p == 'u' ? 4 : *p == 'U' ? 8 : 0;
        v = 0;
        if (n == 4 && p + 1 < end && p[1] == '{') {
            const char* q = p + 2;
            for (; q < end && isxdigit(u8(*q)); ++q)
                v = v * 16 + hex_digit(*q);
            if (q >= end || *q != '}' || q == p + 2) return false;
            p = q + 1;
        } else {
            if (!n) return false;
            const char *sp = p, *sb = line_begin;
            u32 sl = line;
            ++p;
            for (int i = 0; i < n; ++i, ++p) {
                if (!spliced() || !isxdigit(u8(*p))) {
                    p = sp, line_begin = sb, line = sl, v = 0;
                    return false;
                }
                v = v * 16 + hex_digit(*p);
            }
        }
        return true;
    }
    bool ucn(String& s) {
        u32 v;
        return ucn(v) && (put_utf8(s, v), true);
    }
    u32 quoted_element(bool utf8, bool& is_ucn) {
        if (*p != '\\') return utf8 ? decode_utf8(p, end) : u8(*p++);
        ++p;
        while (p < end && splice_line()) {}
        u32 v;
        if ((is_ucn = ucn(v))) return v;
        return u32(escape());
    }
    [[gnu::noinline]] bool decode_quoted(char quote, bool wide, String& s) {
        wide_escape = false;
        uneval_escape = false;
        if (quote == '"' && !wide)
            if (const char* close = literal_end(p)) quick_literal(close, s);
        while (p < end && *p != quote) {
            const char* run = p;
            if (*p != '\\' && *p != '\n') p = find_byte(p + 1, end, quote, '\\', '\n');
            if (p != run) {
                s.append(run, usize(p - run));
                continue;
            }
            if (*p == '\n') return false;
            if (splice_line()) continue;
            bool is_ucn = false;
            u32 v = quoted_element(false, is_ucn);
            if (wide || is_ucn) put_utf8(s, v);
            else s += char(v), wide_escape |= v > 0xff;
        }
        return p < end;
    }
    const char* literal_end(const char* from) const {
        for (const char* q = from;;) {
            const char* x = find_byte(q, end, '"', '\n');
            if (x >= end || *x == '\n') return nullptr;
            const char* b = x;
            while (b > from && b[-1] == '\\') --b;
            if (((x - b) & 1) == 0) return x;
            q = x + 1;
        }
    }
    void quick_literal(const char* close, String& s) {
        s.resize(usize(close - p));
        char* w = s.data();
        const char* r = p;
        while (r < close) {
            if (*r != '\\') {
                *w++ = *r++;
                continue;
            }
            char e = r[1];
            if (u8(e - '0') < 8) {
                uneval_escape = true;
                u32 v = u32(e - '0'), d = u8(r[2] - '0');
                if (d >= 8) {
                    r += 2;
                } else if ((v = v * 8 + d, d = u8(r[3] - '0')) >= 8) {
                    r += 3;
                } else {
                    v = v * 8 + d;
                    r += 4;
                }
                *w++ = char(v);
                continue;
            }
            if (e == 'u' || e == 'U' || e == '\r') {
                s.clear();
                return;
            }
            const char* sv = p;
            p = r + 1;
            int v = escape();
            wide_escape |= v > 0xff;
            *w++ = char(v);
            r = p;
            p = sv;
        }
        s.resize(usize(w - s.data()));
        p = close;
    }
    int escape() {
        char c = *p++;
        if (StringView("\\\"'?abfnrtv").find(c) == StringView::npos) uneval_escape = true;
        switch (c) {
            case 'n': return '\n';
            case 't': return '\t';
            case 'r': return '\r';
            case '0': case '1': case '2': case '3': case '4': case '5': case '6': case '7': {
                int v = c - '0';
                for (int i = 0; i < 2 && spliced() && *p >= '0' && *p <= '7'; ++i) v = v * 8 + (*p++ - '0');
                return v;
            }
            case 'o':
                if (p < end && *p == '{') {
                    u32 v = 0;
                    for (++p; p < end && *p >= '0' && *p <= '7'; ++p) v = v * 8 + u32(*p - '0');
                    if (p < end && *p == '}') ++p;
                    return int(v);
                }
                return c;
            case 'x': {
                u32 v = 0;
                bool braced = p < end && *p == '{';
                if (braced) ++p;
                while (spliced() && isxdigit(u8(*p))) {
                    char h = *p++;
                    v = v * 16 + hex_digit(h);
                }
                if (braced && p < end && *p == '}') ++p;
                return int(v);
            }
            case 'N':
                if (p < end && *p == '{') {
                    if (chunk) {
                        fail_chunk();
                        return c;
                    }
                    fatal_unsupported({line, u32(p - line_begin - 1)}, Unsupported::named_escapes);
                }
                return c;
            case 'a': return 7;
            case 'b': return 8;
            case 'f': return 12;
            case 'v': return 11;
            case 'e':
            case 'E': return 27;
            default: return c;
        }
    }

    [[gnu::noinline]] void keep_spelling(Token& t) {
        if (line == t.line) keep_text(t, line_begin + t.col - 1, p);
    }
    void keep_text(Token& t, const char* b, const char* e) {
        t.spelling = u32(out.strings.size()) + 1;
        out.strings.emplace_back(b, e);
    }
    [[gnu::noinline]] void int_spelling(Token& t, const char* sfx, bool respell) {
        if (!keep_pp_numbers || t.kind != Tok::IntLit || (t.suffix & SufBitInt)) return;
        const char* canon = t.suffix == 0                       ? ""
            : t.suffix == SufUnsigned                           ? "U"
            : t.suffix == SufLong                               ? "L"
            : t.suffix == (SufLong | SufLongLong)               ? "LL"
            : t.suffix == (SufUnsigned | SufLong)               ? "UL"
            : t.suffix == (SufUnsigned | SufLong | SufLongLong) ? "ULL"
                                                                : nullptr;
        if (respell || !canon || StringView(sfx, usize(p - sfx)) != canon) keep_spelling(t);
    }
    [[gnu::noinline]] void quoted_spelling(Token& t) {
        if (line != t.line) return;
        const char* e = p - 1;
        char quote = *e;
        const char* b = line_begin + t.col - 1;
        while (*b++ != quote) {}
        for (const char* q = b; (q = static_cast<const char*>(std::memchr(q, '\\', usize(e - q))));
             q += 2) {
            char x = q[1];
            if (x != quote && x != '\\' && !(x >= 'a' && std::strchr("abtnvfr", x))) return keep_spelling(t);
        }
    }

    static bool exact_decimal(const char* b, const char* e, f64& v) {
        static constexpr f64 tens[23] = {1e0,  1e1,  1e2,  1e3,  1e4,  1e5,  1e6,  1e7,  1e8,  1e9,  1e10, 1e11,
                                         1e12, 1e13, 1e14, 1e15, 1e16, 1e17, 1e18, 1e19, 1e20, 1e21, 1e22};
        u64 m = 0;
        int scale = 0, digits = 0;
        bool dot = false;
        for (; b < e; ++b) {
            u32 d = u32(u8(*b)) - '0';
            if (d < 10) {
                m = m * 10 + d;
                if ((digits += m != 0) > 18) return false;
                scale -= dot;
            } else if (*b == '.') {
                dot = true;
            } else if (*b != '\'') {
                break;
            }
        }
        if (b < e) {
            ++b;
            bool minus = b < e && *b == '-';
            b += b < e && (*b == '-' || *b == '+');
            int x = 0;
            const char* first = b;
            for (; b < e && is_digit(*b) && x < 1000; ++b) x = x * 10 + (*b - '0');
            if (b < e || b == first) return false;
            scale += minus ? -x : x;
        }
        if (m > u64{1} << 53 || scale < -22 || scale > 22) return false;
        v = scale < 0 ? f64(m) / tens[-scale] : f64(m) * tens[scale];
        return true;
    }
    static String without_separators(const char* b, const char* e) {
        String digits;
        for (; b < e; ++b)
            if (*b != '\'') digits += *b;
        return digits;
    }
    void number(Token& t) {
        const char* s = p;
        bool is_float = false;
        bool respell = false, exact = false;
        no_digits = 0;
        auto sep = [&](auto digit) { return *p == '\'' && p + 1 < end && digit(u8(p[1])); };
        if (p[0] == '0' && p + 1 < end && (p[1] == 'x' || p[1] == 'X')) {
            p += 2;
            if (p >= end || !(isxdigit(u8(*p)) || *p == '.')) no_digits = 'x';
            u64 v = 0;
            while (p < end && (isxdigit(u8(*p)) || sep(isxdigit))) {
                if (*p != '\'') v = v * 16 + hex_digit(*p);
                ++p;
            }
            t.ival = i64(v);
            if (p < end && (*p == '.' || *p == 'p' || *p == 'P')) {
                if (*p == '.') {
                    ++p;
                    while (p < end && (isxdigit(u8(*p)) || sep(isxdigit))) ++p;
                }
                if (p < end && (*p == 'p' || *p == 'P')) {
                    ++p;
                    if (p < end && (*p == '+' || *p == '-')) ++p;
                    if (p >= end || !is_digit(*p)) no_digits = 'e';
                    while (p < end && (is_digit(*p) || sep(is_digit))) ++p;
                }
                String digits = without_separators(s, p);
                t.kind = Tok::FloatLit;
                t.fval = std::strtod(digits.c_str(), nullptr);
            }
        } else if (p[0] == '0' && p + 1 < end && (p[1] == 'b' || p[1] == 'B')) {
            p += 2;
            if (p >= end || (*p != '0' && *p != '1')) no_digits = 'x';
            u64 v = 0;
            while (p < end && (*p == '0' || *p == '1' || sep(is_digit))) {
                if (*p != '\'') v = v * 2 + (*p - '0');
                ++p;
            }
            if (p < end && is_digit(*p)) bad_digit = *p;
            t.ival = i64(v);
        } else {
            while (p < end && is_digit(*p)) ++p;
            bool seps = p < end && *p == '\'';
            while (p < end && (is_digit(*p) || sep(is_digit))) ++p;
            if (p < end && *p == '.') {
                is_float = true;
                ++p;
                while (p < end && (is_digit(*p) || sep(is_digit))) ++p;
            }
            if (p < end && (*p == 'e' || *p == 'E')) {
                is_float = true;
                ++p;
                if (p < end && (*p == '+' || *p == '-')) ++p;
                if (p >= end || !is_digit(*p)) no_digits = 'e';
                while (p < end && (is_digit(*p) || sep(is_digit))) ++p;
            }
            usize len = usize(p - s);
            if (!is_float && len <= 19 && (len == 1 || s[0] != '0') && !seps) {
                u64 v = 0;
                for (const char* q = s; q < p; ++q) v = v * 10 + u64(*q - '0');
                t.ival = i64(v);
            } else if (is_float && exact_decimal(s, p, t.fval)) {
                t.kind = Tok::FloatLit;
                exact = true;
            } else {
                String digits = without_separators(s, p);
                if (is_float) {
                    t.kind = Tok::FloatLit;
                    t.fval = std::strtod(digits.c_str(), nullptr);
                } else if (digits.size() > 1 && digits[0] == '0') {
                    t.ival = i64(std::strtoull(digits.c_str(), nullptr, 8));
                    for (char c : digits)
                        if (c == '8' || c == '9') bad_digit = c;
                } else {
                    t.ival = i64(std::strtoull(digits.c_str(), nullptr, 10));
                    respell = true;
                }
            }
        }
        const char* sfx = p;
        while (p < end && (is_id_char(*p) || (*p == '\'' && p + 1 < end && is_id_char(p[1])) || *p == '.'
                           || ((*p == '+' || *p == '-') && ((p[-1] | 32) == 'e' || (p[-1] | 32) == 'p'))))
            ++p;
        bool ext_sfx = p > sfx && *sfx == '_' && p < end && (u8(*p) >= 0x80 || *p == '\\') && cxx_here();
        if (ext_sfx) [[unlikely]] {
            String rest;
            ext_suffix(rest);
        }
        bool plain = true;
        for (const char* q = sfx; q < p; ++q) {
            char c = *q | 32;
            if (c != 'u' && c != 'l' && !(c == 'f' && t.kind == Tok::FloatLit)
                && !(c == 'z' && t.kind == Tok::IntLit && cxx_here()))
                plain = false;
        }
        if (!plain && t.kind == Tok::FloatLit) [[unlikely]]
            np_suffix = unsupported_suffix(StringView(sfx, usize(p - sfx)));
        bool float_rounded = false;
        if (t.kind == Tok::FloatLit && (p - sfx == 1 || (p - sfx == 3 && sfx[1] == '3' && sfx[2] == '2'))
            && (*sfx | 32) == 'f') {
            bool tie = (std::bit_cast<u64>(t.fval) & 0x1fffffff) == 0x10000000;
            f64 v = exact && !tie ? f64(f32(t.fval)) : f64(std::strtof(without_separators(s, sfx).c_str(), nullptr));
            float_rounded = v != t.fval;
            t.fval = v;
        }
        odd_suffix = 0;
        if (plain && sfx < p
            && (t.kind == Tok::FloatLit ? cxx_here() && (p - sfx > 1 || (*sfx | 32) == 'u')
                                        : p - sfx > 1 && !int_suffix_ok(StringView(sfx, usize(p - sfx)), cxx_here())))
            [[unlikely]]
            odd_suffix = t.kind == Tok::FloatLit ? 2 : 1;
        if (sfx < p && !cxx_here() && !odd_suffix && !c_suffix(StringView(sfx, usize(p - sfx)), t.kind == Tok::FloatLit))
            bad_suffix = true, plain = false;
        bool radix = t.kind == Tok::IntLit && s[0] == '0' && sfx > s + 1;
        if (radix) t.suffix |= SufRadix;
        if (keep_pp_numbers && (radix || !plain || no_digits || odd_suffix || (in_directive && (is_float || sfx < p)))) {
            t.kind = Tok::PPNumber;
            t.str = u32(out.strings.size());
            out.strings.emplace_back(s, p);
            return;
        }
        if (t.kind == Tok::FloatLit && plain
            && (float_rounded || (spellings && !shortest_fixed(s, sfx, p)) || std::memchr(sfx, 'L', p - sfx)))
            keep_text(t, s, p);
        u8 float_n = !plain && t.kind == Tok::FloatLit
            ? floatn_suffix(StringView(sfx, usize(p - sfx)), !cxx_here()) : 0;
        if (!plain && cxx_here() && !float_n) {
            if (!keep_pp_numbers && !t.spelling) keep_text(t, s, sfx);
            udl.assign(sfx, p);
            if (ext_sfx) [[unlikely]] {
                const char* e = p;
                p = sfx;
                udl.clear();
                ext_suffix(udl);
                p = e;
            }
            return;
        }
        for (const char* q = sfx; q < p; ++q) {
            char c = *q | 32;
            if (c == 'u') t.suffix |= SufUnsigned;
            else if (c == 'l')
                t.suffix |= t.kind == Tok::IntLit && (t.suffix & SufLong) ? SufLong | SufLongLong : SufLong;
            else if (c == 'z' && t.kind == Tok::IntLit) t.suffix |= SufLong;
            else if (c == 'f' && t.kind == Tok::FloatLit) t.suffix |= SufFloat;
            else if ((c == 'i' || c == 'j') && !cxx_here()) t.suffix |= SufImag;
            else if (c == 'w' && t.kind == Tok::IntLit && !cxx_here()) {
                t.suffix |= SufBitInt;
                if (sfx - s > 16 && !t.spelling)
                    keep_text(t, s, sfx);
            }
        }
        if ((sfx < p || respell) && spellings) int_spelling(t, sfx, respell);
        if (float_n) {
            t.suffix = float_n;
            if (float_n & (SufLong | SufSoft)) keep_text(t, s, sfx);
        }
    }
    static bool shortest_fixed(const char* s, const char* sfx, const char* e) {
        const char* dot = s;
        while (dot < sfx && is_digit(*dot)) ++dot;
        if (dot == s || dot >= sfx || *dot != '.' || dot + 1 == sfx || (s[0] == '0' && dot != s + 1)) return false;
        for (const char* q = dot + 1; q < sfx; ++q)
            if (!is_digit(*q)) return false;
        if (sfx[-1] == '0' && sfx != dot + 2) return false;
        if (sfx - dot - 1 > 17) return false;
        const char* first = s;
        while (first < sfx && (*first == '0' || *first == '.')) ++first;
        if (sfx - first - (first < dot) > 15) return false;
        return e == sfx || (e == sfx + 1 && (*sfx == 'f' || *sfx == 'L'));
    }
    String udl;

    void header_identity_macros(const Token& at) {
        StringView h = out.includes.back();
        bool c = !cxx_here();
        if (h == "setjmp.h") {
            define_line(at, "_setjmp setjmp");
            define_line(at, "_longjmp longjmp");
        }
        if (h == "stdbool.h" && c && c_before_c23) {
            define_line(at, "bool _Bool");
            define_line(at, "true 1");
            define_line(at, "false 0");
        }
        if (h == "iso646.h" && c)
            for (const char* m : {"and &&", "and_eq &=", "bitand &", "bitor |", "compl ~", "not !", "not_eq !=", "or ||", "or_eq |=",
                                  "xor ^", "xor_eq ^="})
                define_line(at, m);
        if ((h == "complex.h" || h == "tgmath.h") && c) define_line(at, "complex _Complex");
        if (h == "pthread.h") {
            define_line(at, "pthread_cleanup_push(f,a) { __ftl_cleanup_t __ftl_cu = __ftl_cleanup_push(f,a);");
            define_line(at, "pthread_cleanup_pop(x) __ftl_cleanup_pop(&__ftl_cu,x); }");
            return;
        }
        StringView math = "M_E M_LOG2E M_LOG10E M_LN2 M_LN10 M_PI M_PI_2 M_PI_4 M_1_PI M_2_PI M_2_SQRTPI M_SQRT2 M_SQRT1_2"
                          " isnan isinf isfinite isnormal signbit fpclassify isgreater isgreaterequal isless"
                          " islessequal islessgreater isunordered";
        StringView names = h == "stddef.h" || h == "cstddef"          ? "offsetof"
            : h == "stdarg.h" || h == "cstdarg"                         ? "va_arg va_start va_end va_copy"
            : h == "assert.h" || h == "cassert"                         ? "assert"
            : h == "errno.h" || h == "cerrno"                           ? "errno"
            : h == "stdio.h" || h == "cstdio"                           ? "stdin stdout stderr"
            : h == "setjmp.h" || h == "csetjmp"                         ? "setjmp"
            : h == "alloca.h" || h == "stdlib.h"                        ? "alloca"
            : (h == "math.h" && c) || h == "tgmath.h"                   ? math
#if FTLC_CUDA
            : h == "math.h" || h == "cmath" || h == "complex" || h == "random" || h == "valarray" || h == "ccomplex" || h == "ctgmath" ? math.substr(0, math.find(" isnan"))
#else
            : h == "math.h" || h == "cmath"                             ? math.substr(0, math.find(" isnan"))
#endif
            : h == "complex.h" && c                                     ? "I _Complex_I CMPLX CMPLXF CMPLXL"
            : h == "stdatomic.h" && c                                   ? "kill_dependency"
            : h == "sys/stat.h"                                         ? "st_atime st_mtime st_ctime"
            : h == "bits/stdc++.h" ? "assert offsetof va_arg va_start va_end va_copy errno stdin stdout stderr setjmp"
                                      " alloca"
                                                                        : StringView();
        for (StringView rest : {names, h == "bits/stdc++.h" ? math.substr(0, math.find(" isnan")) : StringView()})
            while (!rest.empty()) {
                usize sp = rest.find(' ');
                String word(rest.substr(0, sp));
                rest = sp == StringView::npos ? StringView() : rest.substr(sp + 1);
                define_line(at, word + " " + word);
            }
    }

    void define_line(const Token& at, StringView text) {
        Token x = at;
        x.kind = Tok::Hash;
        x.line_start = true;
        toks.push_back(x);
        x.line_start = false;
        x.kind = Tok::Ident;
        x.sym = intern_name("define");
        x.col = at.col + 1;
        toks.push_back(x);
        for (usize k = 0; k < text.size();) {
            char ch = text[k];
            x.col = at.col + 8 + u32(k);
            if (ch == ' ') {
                ++k;
                continue;
            }
            if (is_id_char(ch)) {
                usize e = k;
                while (e < text.size() && is_id_char(text[e])) ++e;
                if (is_digit(ch)) {
                    x.kind = Tok::IntLit;
                    x.ival = 0;
                    for (usize q = k; q < e; ++q) x.ival = x.ival * 10 + (text[q] - '0');
                } else {
                    u32 sym = intern_name(text.substr(k, e - k));
                    x.kind = !chunk && sym < first_ident_id ? static_cast<Tok>(kw_base + sym) : Tok::Ident;
                    x.sym = sym;
                }
                toks.push_back(x);
                x.ival = 0;
                k = e;
                continue;
            }
            char then = k + 1 < text.size() ? text[k + 1] : ' ';
            if (Tok op = ch == '&' && then == '&' ? Tok::AmpAmp
                    : ch == '|' && then == '|'    ? Tok::PipePipe
                    : ch == '&' && then == '='    ? Tok::AmpEq
                    : ch == '|' && then == '='    ? Tok::PipeEq
                    : ch == '^' && then == '='    ? Tok::CaretEq
                    : ch == '!' && then == '='    ? Tok::Ne
                                                  : Tok::Eof;
                op != Tok::Eof) {
                x.kind = op;
                toks.push_back(x);
                k += 2;
                continue;
            }
            x.kind = ch == '{'   ? Tok::LBrace
                : ch == '}'      ? Tok::RBrace
                : ch == '('      ? Tok::LParen
                : ch == ')'      ? Tok::RParen
                : ch == ','      ? Tok::Comma
                : ch == ';'      ? Tok::Semi
                : ch == '='      ? Tok::Assign
                : ch == '|'      ? Tok::Pipe
                : ch == '^'      ? Tok::Caret
                : ch == '~'      ? Tok::Tilde
                : ch == '!'      ? Tok::Bang
                                 : Tok::Amp;
            toks.push_back(x);
            ++k;
        }
    }

    usize include_keyword() const {
        usize n = end - p >= 12 && std::memcmp(p, "include_next", 12) == 0 ? 12
            : end - p >= 7 && std::memcmp(p, "include", 7) == 0          ? 7
                                                                          : 0;
        return n && (end - p == isize(n) || !is_id_char(p[n])) ? n : 0;
    }
    bool include_name_follows(usize kw) const {
        const char* q = p + kw;
        while (q < end && (*q == ' ' || *q == '\t')) ++q;
        return q < end && (*q == '<' || *q == '"');
    }
#if !FTLC_CUDA
    void include() {
#endif
#if FTLC_CUDA
    void include(const Token& at) {
#endif
        while (p < end && (*p == ' ' || *p == '\t')) ++p;
        char close = *p == '<' ? '>' : '"';
        const char* s = ++p;
        while (p < end && *p != close && *p != '\n') ++p;
        out.includes.emplace_back(s, p);
        drop_line();
#if FTLC_CUDA
        Token x = at;
        x.kind = Tok::Hash;
        toks.push_back(x);
        x.line_start = false;
        x.kind = Tok::Ident;
        for (StringView name : {library_include, StringView(out.includes.back())}) x.sym = intern_name(name), toks.push_back(x);
#endif
    }
    void drop_line() {
        while (p < end && *p != '\n')
            if (*p == '/' && p + 1 < end && (p[1] == '*' || p[1] == '/')) skip_other();
            else ++p;
    }

    bool program_file_include(Token t, bool next) {
        if (!lex_options.files) return false;
        u32 line = t.line + (chunk ? chunk->line0 : 0);
        i32 f = lex_options.files->target(line);
        if (f == ProgramFiles::Builtin || (f == ProgramFiles::Unseen && line < lex_options.files->first_line[0]))
            return false;
        while (p < end && (*p == ' ' || *p == '\t')) ++p;
        bool angle = *p == '<';
        const char* s = ++p;
        while (p < end && *p != (angle ? '>' : '"') && *p != '\n') ++p;
        StringView name(s, usize(p - s));
        if (p < end && *p != '\n') ++p;
        include_tokens(t, f, u8(angle | next << 1), name);
        return true;
    }
    void include_tokens(Token t, i32 f, u8 flags, StringView name) {
        t.kind = Tok::Hash;
        toks.push_back(t);
        t.kind = Tok::EmbedLit, t.line_start = false, t.col += 1, t.ival = f, t.suffix = flags;
        toks.push_back(t);
        if (f != ProgramFiles::Unseen) return;
        t.kind = Tok::StrLit, t.suffix = 0, t.str = u32(out.strings.size());
        out.strings.push_back('\x01' + String(name));
        toks.push_back(t);
    }

    bool unknown_include(Token t) {
        while (p < end && (*p == ' ' || *p == '\t')) ++p;
        char close = *p == '<' ? '>' : '"';
        const char* s = p + 1;
        const char* e = s;
        while (e < end && *e != close && *e != '\n') ++e;
        if (builtin_header(StringView(s, usize(e - s)), lex_options.cxx, close == '>')) return false;
        p = e;
        drop_line();
        include_tokens(t, ProgramFiles::Unseen, 0, StringView(s, usize(e - s)));
        return true;
    }

    u32 utf8_at(const char* q, u32& v) const {
        u8 b = u8(*q);
        u32 n = b >= 0xc2 && b <= 0xdf ? 2 : b >= 0xe0 && b <= 0xef ? 3 : b >= 0xf0 && b <= 0xf4 ? 4 : 0;
        if (!n || end - q < isize(n)) return 0;
        v = b & (0x7f >> n);
        for (u32 k = 1; k < n; ++k) {
            if ((u8(q[k]) & 0xc0) != 0x80) return 0;
            v = v << 6 | (u8(q[k]) & 0x3f);
        }
        bool overlong = (n == 3 && v < 0x800) || (n == 4 && (v < 0x10000 || v > 0x10ffff));
        return overlong || (v >= 0xd800 && v < 0xe000) ? 0 : n;
    }
    String ext_id_char(bool start, usize& len) {
        u32 v = 0;
        if (*p == '\\') {
            const char* at = p++;
            bool ok = ucn(v);
            len = usize(p - at);
            String sp(at, p);
            p = at;
            if (!ok) return len = 0, String("");
            if (v < 0x80 || ident_char_class(v) < (start ? 2u : 1u))
                return "universal character " + sp + " is not valid " + (start && v >= 0x80 && ident_char_class(v) ? "at the start of" : "in") + " an identifier";
            return String();
        }
        len = utf8_at(p, v);
        char hex[64];
        if (!len) {
            len = 1;
            std::snprintf(hex, sizeof hex, "stray byte 0x%02x in program (not UTF-8)", u8(*p));
            return hex;
        }
        if (ident_char_class(v) >= (start ? 2u : 1u)) return String();
        std::snprintf(hex, sizeof hex, "U+%04X", v);
        return "character " + String(p, p + len) + " (" + hex + ") is not valid " + (start && ident_char_class(v) ? "at the start of" : "in") + " an identifier";
    }
    enum class ExtStart : u8 { BackslashNoUcn, Ident, NotIdentInChunk, StrayAdded };
    [[gnu::noinline]] ExtStart ext_start(Token& t) {
        usize len;
        String why = ext_id_char(true, len);
        if (!len) return ExtStart::BackslashNoUcn;
        if (why.empty()) return ExtStart::Ident;
        if (chunk) return ExtStart::NotIdentInChunk;
        p += len;
        stray(t, std::move(why), len);
        return ExtStart::StrayAdded;
    }
    [[gnu::noinline]] u32 ident_ext(const char* s) {
        String name(s, p);
        ext_suffix(name, true);
        bool spelled = !std::memchr(s, '\\', usize(p - s));
        u64 hn = Interner::hash_call(name);
        if (!chunk) return interner().intern_hashed(StringView(name), hn);
        if (spelled) return chunk->local(s, u32(p - s), hn);
        const String* kept = new String(std::move(name));
        return chunk->local(kept->data(), u32(kept->size()), hn);
    }

    struct NameCacheEntry {
        u64 h;
        const char* name;
        u32 len, sym;
    };
    static constexpr usize name_cache_size = 2048;
    struct NameCache {
        NameCacheEntry* at;
        constexpr NameCache() : at(nullptr) {}
        NameCache(const NameCache&) = delete;
        ~NameCache() { std::free(exchange(at, nullptr)); }
    };
    static inline thread_local NameCache name_cache;
    static NameCacheEntry* thread_name_cache() {
        if (!name_cache.at
            && !(name_cache.at = static_cast<NameCacheEntry*>(std::calloc(name_cache_size, sizeof(NameCacheEntry)))))
            fatal("out of memory");
        return name_cache.at;
    }
    NameCacheEntry* const ncache = thread_name_cache();
    static inline thread_local Vec<u32>* first_uses = nullptr;
    void run_noting(Vec<u32>& to) {
        std::memset(static_cast<void*>(ncache), 0, name_cache_size * sizeof(NameCacheEntry));
        std::memset(static_cast<void*>(shorts), 0, short_cache_size * sizeof(ShortName));
        first_uses = &to;
        run();
        first_uses = nullptr;
    }
    static void forget_names() {
        if (name_cache.at) std::memset(static_cast<void*>(name_cache.at), 0, name_cache_size * sizeof(NameCacheEntry));
        for (ShortCache& c : short_caches)
            if (c.at) std::memset(static_cast<void*>(c.at), 0, short_cache_size * sizeof(ShortName));
    }
    static void first_use(u32 sym) {
        if (first_uses && sym >= first_ident_id) [[unlikely]] first_uses->push_back(sym);
    }
    u32 serial_sym(StringView n, u64 h) const {
        NameCacheEntry& e = ncache[(h ^ h >> 29) & (name_cache_size - 1)];
        if (e.h == h && e.len == n.size() && e.name && Interner::same_name(StringView(e.name, e.len), n)) return e.sym;
        u32 sym = interner().intern_hashed(n, h);
        StringView kept = interner().name(sym);
        e = {h, kept.data(), u32(kept.size()), sym};
        first_use(sym);
        return sym;
    }
    struct ShortName {
        u64 lo, hi;
        u32 sym;
    };
    static constexpr usize short_cache_size = 2048;
    struct ShortCache {
        ShortName* at;
        constexpr ShortCache() : at(nullptr) {}
        ShortCache(const ShortCache&) = delete;
        ~ShortCache() { std::free(exchange(at, nullptr)); }
    };
    static inline thread_local ShortCache short_caches[2];
    static ShortName* thread_short_cache(bool local) {
        ShortName*& at = short_caches[local].at;
        if (!at && !(at = static_cast<ShortName*>(std::calloc(short_cache_size, sizeof(ShortName)))))
            fatal("out of memory");
        return at;
    }
    ShortName* shorts = thread_short_cache(false);
    void use_chunk(ChunkLex* c) {
        chunk = c;
        shorts = thread_short_cache(true);
        std::memset(static_cast<void*>(shorts), 0, short_cache_size * sizeof(ShortName));
    }
    static usize short_slot(u64 lo, u64 hi) {
        static_assert(short_cache_size == usize{1} << 11);
        return (lo ^ std::rotl(hi, 21)) * 0xa0761d6478bd642fULL >> 53;
    }
    [[gnu::always_inline]] bool short_ident(u32& sym) {
        const char* s = p;
        if (end - s < 17) [[unlikely]] return false;
        auto [lo, hi, n] = short_word(s);
        if (n >= 16) return false;
        if (char_class.c[u8(s[n])] & CcNameGoesOn) [[unlikely]] return false;
        ShortName& e = shorts[short_slot(lo, hi)];
        p = s + n;
        if (e.lo == lo && e.hi == hi) [[likely]] {
            sym = e.sym;
            return true;
        }
        sym = short_miss(s, n, e, lo, hi);
        return true;
    }
    void ident(Token& t, int first = 1) {
        if (u32 sym; first && short_ident(sym)) {
            if (sym < first_ident_id) {
                t.kind = static_cast<Tok>(kw_base + sym);
            } else {
                t.kind = Tok::Ident;
                t.sym = sym;
            }
            return;
        }
        rest_of_ident(t, p + first);
    }
    void rest_of_ident(Token& t, const char* q) {
        const char* s = p;
        const char* e = end;
        while (e - q >= 16) {
            u32 n = id_run(q);
            q += n;
            if (n < 16) break;
        }
        while (q < e && is_id_char(*q)) ++q;
        p = q;
        u32 sym;
        if (q < e && (u8(*q) >= 0x80 || *q == '\\')) [[unlikely]] {
            sym = ident_ext(s);
            first_use(sym);
            if (spellings && std::memchr(s, '\\', usize(p - s))) keep_spelling(t);
        } else if (u64 h = Interner::hash(StringView(s, q - s)); chunk) {
            sym = chunk->local(s, u32(q - s), h);
        } else {
            sym = serial_sym(StringView(s, q - s), h);
        }
        if (sym < first_ident_id) {
            t.kind = static_cast<Tok>(kw_base + sym);
        } else {
            t.kind = Tok::Ident;
            t.sym = sym;
        }
    }

    static void normalize(const char* b, const char* e, String& text, Vec<const char*>& map, bool* mixed) {
        auto blank = [](char c) { return c == ' ' || c == '\t' || c == '\r'; };
        auto put = [&](const char* s) {
            if (*s == '\r' && s + 1 < e && s[1] == '\n') return;
            text.push_back(*s);
            map.push_back(s);
        };
        const char* q = b;
        while (q < e && blank(*q)) ++q;
        if (q >= e || *q != '\n') {
            for (const char* s = b; s < e; ++s) put(s);
            map.push_back(e);
            return;
        }
        const char* cb = q + 1;
        const char* ls = e;
        while (ls > cb && ls[-1] != '\n') --ls;
        bool alone = true;
        for (const char* s = ls; s < e && alone; ++s) alone = blank(*s);
        const char* ce = alone ? (ls > cb ? ls - 1 : cb) : e;
        if (alone && ce > cb && ce[-1] == '\r') --ce;
        StringView prefix;
        bool have = false;
        auto meet = [&](StringView ws) {
            if (!have) {
                prefix = ws, have = true;
                return;
            }
            usize k = 0;
            while (k < prefix.size() && k < ws.size() && prefix[k] == ws[k]) ++k;
            if (k < prefix.size() && k < ws.size()) *mixed = true;
            prefix = prefix.substr(0, k);
        };
        if (alone) meet(StringView(ls, usize(e - ls)));
        for (const char* l = cb; l <= ce;) {
            const char* le = l;
            while (le < ce && *le != '\n') ++le;
            const char* w = l;
            while (w < le && (*w == ' ' || *w == '\t')) ++w;
            if (!std::all_of(w, le, blank)) meet(StringView(l, usize(w - l)));
            if (le >= ce) break;
            l = le + 1;
        }
        for (const char* l = cb; l <= ce;) {
            const char* le = l;
            while (le < ce && *le != '\n') ++le;
            if (!std::all_of(l, le, blank))
                for (const char* s = l + prefix.size(); s < le; ++s) put(s);
            if (le >= ce) break;
            text.push_back('\n');
            map.push_back(le);
            l = le + 1;
        }
        map.push_back(e);
    }

    bool chunk_keyword(u32 sym) const {
        static const Vec<StringView> keywords = [] {
            Vec<StringView> v;
#define X(name, text) v.push_back(text);
            FTL_KEYWORDS(X)
#undef X
            sort(v);
            return v;
        }();
        const auto& n = chunk->names[sym & ~local_sym];
        return std::ranges::binary_search(keywords, StringView(n.s, n.len));
    }
    bool global_std(bool line_start) {
        const char* q = p;
        while (q < end && (*q == ' ' || *q == '\t')) ++q;
        if (end - q < 4 || q[0] != 's' || q[1] != 't' || q[2] != 'd' || is_id_char(q[3]) || u8(q[3]) >= 0x80 || q[3] == '\\'
            || !cxx_here())
            return false;
        if (!toks.empty()) {
            Tok k = toks.back().kind;
            if (k == Tok::Gt || k == Tok::Shr) return false;
            if (k == Tok::Ident && !(chunk && (toks.back().sym & local_sym) && chunk_keyword(toks.back().sym))
                && !(in_define && toks.size() >= 3 && toks[toks.size() - 3].kind == Tok::Hash))
                return false;
        }
        at_line_start = line_start;
        return true;
    }

    void stray(Token& t, String msg, usize n = 1) {
        u32 li = u32(out.lits.size());
        out.lits.push_back({nullptr, String(p - n, p), 0, false, {}});
        out.lits[li].messages.push_back({u8(Plugin::Severity::Error), 0, t.loc(), std::move(msg)});
        t.kind = Tok::PluginLit;
        t.str = li;
        toks.push_back(t);
    }

    void backtick(Token& t) {
        const char* open = p;
        StringView tag = Lit::tag_before(line_begin, p);
        if (!tag.empty()) {
            u32 tcol = u32(tag.data() - line_begin + 1);
            if (toks.empty() || toks.back().line != line || toks.back().col != tcol
                || toks.back().kind != Tok::Ident) {
                tag = {};
            } else {
                t.line_start = toks.back().line_start;
                t.col = tcol;
                toks.pop_back();
            }
        }
        SrcLoc loc = t.loc();
        const Plugin::Plugin* pl = Lit::kind_of(tag);
        u32 n = 0;
        while (p < end && *p == '`') ++p, ++n;
        const char* body = p;
        Vec<Lit::Seg> segs;
        const char* close = Lit::scan_body(body, end, n, pl ? pl->holes : Plugin::Holes::Dollar, &segs);
        u32 li = u32(out.lits.size());
        out.lits.push_back({pl, {}, 0, false, {}});
        Token mk = t;
        mk.kind = Tok::PluginLit;
        mk.str = li;
        toks.push_back(mk);
        usize first_tok = toks.size();
        auto finish = [&](const char* past) {
            LexResult::Lit& lit = out.lits[li];
            lit.spelling.assign(tag.empty() ? open : tag.data(), past);
            lit.ntok = u32(toks.size() - first_tok);
            p = past;
            for (const char* s = open; s < p; ++s)
                if (*s == '\n') ++line, line_begin = s + 1;
        };
        auto defer_error = [&](String msg, const char* past) {
            out.lits[li].messages.push_back({u8(Plugin::Severity::Error), 0, loc, std::move(msg)});
            finish(past);
        };
        if (!close) {
            const char* le = body;
            while (le < end && *le != '\n') ++le;
            return defer_error(String("unterminated literal (no closing ") + (n == 1 ? "backtick)" : "backtick fence)"),
                               le);
        }
        if (!pl)
            return defer_error("no plugin provides the literal kind '" + String(tag) + "' (available: "
                                   + Lit::kinds_list() + ")",
                               close + n);
        String text;
        Vec<const char*> map;
        bool mixed = false;
        normalize(body, close, text, map, &mixed);
        auto norm = [&](const char* s) {
            return u32(std::lower_bound(map.begin(), map.end(), s) - map.begin());
        };
        Plugin::LiteralIn in;
        in.tag = tag;
        in.text = text;
        in.raw = StringView(body, usize(close - body));
        in.fence = n;
        for (const Lit::Seg& sg : segs) {
            u32 b = norm(sg.b), e = norm(sg.e);
            if (b < e || sg.hole) in.parts.push_back({sg.hole, b, e});
        }
        usize use_at = outer_use != ~usize{0} ? outer_use : first_tok - 1;
        Plugin::Out o;
        o.plugin = pl;
        const Plugin::LiteralIn::Part* empty = nullptr;
        for (const Plugin::LiteralIn::Part& p : in.parts)
            if (!empty && p.hole && !pl->empty_holes && in.part(p).find_first_not_of(" \t\r\n") == StringView::npos)
                empty = &p;
        if (empty) o.error(empty->begin, "empty hole: write an expression between the braces");
        else if (pl->literal) pl->literal(in, o);
        const char* cur = open;
        u32 cl = line;
        const char* clb = line_begin;
        auto loc_of = [&](const char* s) -> SrcLoc {
            if (s < cur) cur = open, cl = line, clb = line_begin;
            for (; cur < s; ++cur)
                if (*cur == '\n') ++cl, clb = cur + 1;
            return {cl, u32(s - clb + 1)};
        };
        auto src_of = [&](u32 off) { return off < map.size() ? map[off] : close; };
        if (lex_options.plugin_trace) {
            String x;
            for (const Plugin::Out::Piece& pc : o.pieces) {
                if (pc.kind == Plugin::Out::Kind::Code) {
                    x += pc.text + " ";
                } else if (pc.kind == Plugin::Out::Kind::Source) {
                    x.append(src_of(pc.at), src_of(pc.end));
                } else {
                    x += " " + Plugin::cxx_string(pc.text) + " ";
                }
            }
            if (tag.empty())
                std::fprintf(stderr, "%s:%u: template string -> %s\n", diag_where(loc).c_str(), loc.col, x.c_str());
            else
                std::fprintf(stderr, "%s:%u: plugin %s: literal %.*s -> %s\n", diag_where(loc).c_str(), loc.col,
                             pl->name, int(tag.size()), tag.data(), x.c_str());
        }
        if (tag.empty()) diag_add_expansion(loc, loc_of(close + n - 1), "template string", nullptr);
        else diag_add_expansion(loc, loc_of(close + n - 1), "literal", pl->name);
        if (mixed)
            out.lits[li].messages.push_back({u8(Plugin::Severity::Warning), 0, loc,
                                             "block literal indentation mixes tabs and spaces: only the common "
                                             "prefix is stripped"});
        for (const Plugin::Message& m : o.messages)
            out.lits[li].messages.push_back({u8(m.severity), m.len, loc_of(src_of(m.at)), m.text});
        if (o.failed()) return finish(close + n);
        out.plugin_uses.push_back({pl, use_at, loc});
        Vec<Token> sub;
        bool first = true;
        for (const Plugin::Out::Piece& pc : o.pieces) {
            sub.clear();
            if (pc.kind == Plugin::Out::Kind::String) {
                Token s{};
                s.kind = Tok::StrLit;
                SrcLoc l = loc_of(src_of(pc.at));
                s.line = l.line, s.col = l.col;
                s.str = u32(out.strings.size());
                out.strings.push_back(pc.text);
                sub.push_back(s);
            } else if (pc.kind == Plugin::Out::Kind::Code) {
                StringView code = pc.text;
                RawLexer r(code, out, sub);
                r.cxx = cxx;
                r.outer_use = use_at;
                r.at_line_start = false;
                r.run();
                sub.pop_back();
                SrcLoc l = loc_of(src_of(pc.at));
                for (Token& x : sub) x.line = l.line, x.col = l.col;
            } else {
                const char* b = src_of(pc.at);
                const char* e = src_of(pc.end);
                SrcLoc l = loc_of(b);
                RawLexer r(b, e, out, sub);
                r.cxx = cxx;
                r.outer_use = use_at;
                r.line = l.line;
                r.line_begin = b - (l.col - 1);
                r.at_line_start = false;
                r.run();
                sub.pop_back();
            }
            for (Token& x : sub) {
                x.line_start = first && t.line_start;
                first = false;
                toks.push_back(x);
            }
        }
        finish(close + n);
    }

    [[gnu::noinline]] bool raw_lines(const char* body, const char* body_end) {
        bool cr = false;
        for (const char* q = body; (q = find_byte(q, body_end, '\n')) < body_end; ++q) {
            ++line;
            line_begin = q + 1;
            cr |= q > body && q[-1] == '\r';
        }
        return cr;
    }
    void relex_number(SrcLoc loc, StringView sp) {
        keep_pp_numbers = false;
        run();
        if (bad_digit)
            fatal(loc, "invalid digit '%c' in %s constant", bad_digit, (sp[1] | 0x20) == 'b' ? "binary" : "octal");
        if (np_suffix) fatal_unsupported(loc, *np_suffix);
        if (bad_suffix) fatal(loc, "invalid suffix on numeric literal '{}'", sp);
        if (odd_suffix) [[unlikely]] {
            usize k = sp.size();
            while (k > 0 && StringView(odd_suffix == 2 ? "uUlLfF" : "uUlLzZ").find(sp[k - 1]) != StringView::npos) --k;
            if (odd_suffix == 2) fatal(loc, "invalid suffix \"{}\" on floating constant", sp.substr(k));
            warning(Warn::InvalidNumberLiteral, loc, "invalid suffix \"{}\" on integer constant", sp.substr(k));
        }
        if (no_digits == 'e' && !bad_digit && !bad_suffix)
            warning(Warn::InvalidNumberLiteral, loc, "exponent has no digits in '{}'", sp);
        else if (no_digits && !bad_digit && !bad_suffix)
            warning(Warn::InvalidNumberLiteral, loc, "numeric literal '{}' has no digits after its prefix", sp);
    }

    [[gnu::noinline]] u32 short_miss(const char* s, u32 n, ShortName& e, u64 lo, u64 hi) const {
        StringView name(s, n);
        u64 h = Interner::hash(name);
        u32 sym = chunk ? chunk->local(s, n, h) : serial_sym(name, h);
        e = {lo, hi, sym};
        return sym;
    }
    [[gnu::always_inline]] static Token* put_words(Token* w, u64 a, u64 b, u64 c) {
        const u64 words[3] = {a, b, c};
        std::memcpy(static_cast<void*>(w), words, sizeof words);
        return w + 1;
    }
    [[gnu::noinline]] Token* long_ident(const char* q, u32 n, u64 tag, const char* lb1, Token* w) {
        Token t{};
        p = q, line = u32(tag >> 32), line_begin = lb1 + 1;
        t.line_start = tag >> 16 & 1, t.line = line, t.col = u32(q - lb1);
        rest_of_ident(t, q + n);
        std::memcpy(static_cast<void*>(w), &t, sizeof t);
        return w + 1;
    }
    [[gnu::noinline]] const char* comment(const char* q, u64 tag, const char* lb1) {
        if (q[1] == '/') {
            const char* z = find_byte(q + 2, end, '\n', '\\');
            return z == end || *z != '\n' ? nullptr : z;
        }
        p = q, line = u32(tag >> 32), line_begin = lb1 + 1;
        skip_other();
        return p;
    }
    [[gnu::noinline]] bool common_int(Token& t, const char* s, const char*& z) {
        if (!keep_pp_numbers) return false;
        u32 n = id_run(s);
        char after = s[n];
        if (after == '.' || after == '\'' || char_class.c[u8(after)] & CcNameGoesOn || n >= 16) return false;
        const char *q = s, *e = s + n;
        u64 v = 0;
        if (in_directive || s[0] == '0') return false;
        for (; q < e && is_digit(*q); ++q) v = v * 10 + u64(*q - '0');
        const char* sfx = q;
        for (; q < e; ++q)
            if ((*q | 32) != 'u' && (*q | 32) != 'l') return false;
        {
            StringView u(sfx, usize(e - sfx));
            u8 f = u == "U" || u == "u" ? SufUnsigned : u == "L" || u == "l" ? SufLong
                : u == "UL" || u == "ul" ? SufUnsigned | SufLong : u == "LL" || u == "ll" ? SufLong | SufLongLong
                : u == "ULL" || u == "ull" ? SufUnsigned | SufLong | SufLongLong : 0;
            if (!f) return false;
            t.kind = Tok::IntLit;
            t.suffix = f;
            t.ival = i64(v);
            if (spellings && *sfx >= 'a') keep_text(t, s, e);
        }
        z = e;
        return true;
    }
    bool common_string(Token& t) {
        const char* b = ++p;
        const char* z = find_byte(b, end, '"', '\\', '\n');
        if (z < end && *z == '"') {
            p = z + 1;
            literal_udl(true);
            t.str = u32(out.strings.size());
            out.strings.emplace_back(b, z);
        } else {
            String s;
            if (!decode_quoted('"', false, s)) return false;
            ++p;
            if (spellings) quoted_spelling(t);
            else if (wide_escape) keep_spelling(t);
            literal_udl(true);
            t.str = u32(out.strings.size());
            out.strings.push_back(std::move(s));
        }
        t.kind = Tok::StrLit;
        return true;
    }
    static int simple_char(const char* q, u32& n) {
        char c = q[1];
        if (c != '\\') return n = 3, q[2] == '\'' && c != '\'' && c != '\n' ? u8(c) : -1;
        n = 4;
        if (q[3] != '\'') return -1;
        switch (q[2]) {
            case 'n': return '\n';
            case 't': return '\t';
            case 'r': return '\r';
            case 'a': return 7;
            case 'b': return 8;
            case 'f': return 12;
            case 'v': return 11;
            case '\\': return '\\';
            case '\'': return '\'';
            default: return -1;
        }
    }
    [[gnu::noinline]] bool common_hash(const char* q) {
        in_directive = true;
        for (p = q + 1; p < end && (*p == ' ' || *p == '\t'); ++p) {}
        in_define = end - p >= 6 && std::memcmp(p, "define", 6) == 0 && (end - p == 6 || !is_id_char(p[6]));
        in_if = (end - p >= 2 && p[0] == 'i' && p[1] == 'f') || (end - p >= 4 && std::memcmp(p, "elif", 4) == 0);
        usize kw = include_keyword();
        return !(kw && include_name_follows(kw));
    }
    enum class Odd : u8 { Number, String };
    [[gnu::noinline]] Token* odd_token(Odd what, const char* q, const char* z, u64 tag, const char* lb1, Token* w) {
        Token t{};
        p = q, line = u32(tag >> 32), line_begin = lb1 + 1;
        t.line_start = tag >> 16 & 1, t.line = line, t.col = u32(q - lb1);
        if (what == Odd::String) {
            if (!common_string(t)) return nullptr;
        } else if (z && common_int(t, q, z)) {
            p = z;
        } else {
            t.kind = Tok::IntLit;
            number(t);
        }
        std::memcpy(static_cast<void*>(w++), &t, sizeof t);
        if (!udl.empty()) [[unlikely]] {
            t = udl_token(t);
            std::memcpy(static_cast<void*>(w++), &t, sizeof t);
        }
        return w;
    }
    [[gnu::noinline]] void run_common() {
        static_assert(sizeof(Token) == 3 * sizeof(u64) && offsetof(Token, line_start) == 2 && offsetof(Token, line) == 4
                      && offsetof(Token, col) == 8 && offsetof(Token, spelling) == 12 && offsetof(Token, sym) == 16);
        const char *q = p, *lb1 = line_begin - 1;
        const char* const lim = min(stop, end - 32);
        ShortName* const names = shorts;
        u64 tag = u64(line) << 32 | u64(at_line_start) << 16;
        Token* w = toks.cursor();
        Token* full = toks.limit();
        while (q < lim) {
            if (w + 1 >= full) [[unlikely]] {
                w = toks.grow(w);
                full = toks.limit();
            }
            if (*q == ' ' && ++q >= lim) [[unlikely]] break;
            u8 c = u8(*q);
            switch (fast.cls[c]) {
                case FastPrefix:
                    if (q[1] == '"' || q[1] == '\'' || (q[1] == 'R' && q[2] == '"')
                        || (q[1] == '8' && (q[2] == '"' || q[2] == '\'' || q[2] == 'R')))
                        goto out;
                    [[fallthrough]];
                case FastIdent: {
                    auto [lo, hi, n] = short_word(q);
                    if (n >= 16 || char_class.c[u8(q[n])] & CcNameGoesOn) [[unlikely]] {
                        w = long_ident(q, n, tag, lb1, w);
                        q = p, tag = u64(line) << 32, lb1 = line_begin - 1;
                        continue;
                    }
                    ShortName& e = names[short_slot(lo, hi)];
                    u32 sym = e.sym;
                    if ((e.lo ^ lo) | (e.hi ^ hi)) [[unlikely]] sym = short_miss(q, n, e, lo, hi);
                    bool kw = sym < first_ident_id;
                    u32 name = u32(kw) - 1;
                    w = put_words(w, tag | ((kw_base + sym) & ~name) | (u32(Tok::Ident) & name), u64(q - lb1), sym & name);
                    tag &= ~u64{0x10000};
                    q += n;
                    continue;
                }
                case FastNewline: {
                    lb1 = q++;
                    tag = (tag & ~u64{0x10000}) + (u64{1} << 32 | 0x10000);
                    q += space_run(q);
                    in_directive = in_define = in_if = false;
                    continue;
                }
                case FastBlank: {
                    ++q;
                    q += space_run(q);
                    continue;
                }
                case FastSingle:
                    w = put_words(w, tag | u64(fast.one[c]), u64(q - lb1), 0);
                    ++q;
                    tag &= ~u64{0x10000};
                    continue;
                case FastMulti: {
                    if (u32 a = puncts.at(c, u8(q[1]))) {
                        w = put_words(w, tag | (a & 0xff), u64(q - lb1), 0);
                        q += a >> 8 & 3;
                        tag &= ~u64{0x10000};
                        continue;
                    }
                    u8 d = u8(q[1]);
                    Tok t;
                    u32 n = 2;
                    if (d != c) goto out;
                    if (c == ':') {
                        const char* z = q + 2;
                        while (*z == ' ' || *z == '\t') ++z;
                        if (end - z >= 4 && std::memcmp(z, "std", 3) == 0 && !is_id_char(z[3])) goto out;
                        t = Tok::ColonColon;
                    } else if (q[2] == '=') {
                        t = c == '<' ? Tok::ShlEq : Tok::ShrEq, n = 3;
                    } else {
                        t = c == '<' ? Tok::Shl : Tok::Shr;
                    }
                    w = put_words(w, tag | u64(t), u64(q - lb1), 0);
                    q += n;
                    tag &= ~u64{0x10000};
                    continue;
                }
                case FastDigit: {
                    const char* z = q + 1;
                    u64 v = c - '0';
                    while (is_digit(*z)) v = v * 10 + u64(*z++ - '0');
                    if (z - q > 18 || z >= end || (c == '0' && z != q + 1) || is_id_char(*z) || *z == '.' || *z == '\'') {
                        w = odd_token(Odd::Number, q, z, tag, lb1, w);
                        q = p, tag = u64(line) << 32, lb1 = line_begin - 1;
                        continue;
                    }
                    w = put_words(w, tag | u64(Tok::IntLit), u64(q - lb1), v);
                    q = z;
                    tag &= ~u64{0x10000};
                    continue;
                }
                case FastDot: {
                    if (u32 a = puncts.at(c, u8(q[1]))) {
                        w = put_words(w, tag | (a & 0xff), u64(q - lb1), 0);
                        q += a >> 8 & 3;
                        tag &= ~u64{0x10000};
                        continue;
                    }
                    if (is_digit(q[1])) {
                        w = odd_token(Odd::Number, q, nullptr, tag, lb1, w);
                        q = p, tag = u64(line) << 32, lb1 = line_begin - 1;
                        continue;
                    }
                    bool dots = q[2] == '.';
                    w = put_words(w, tag | u64(dots ? Tok::Ellipsis : Tok::Dot), u64(q - lb1), 0);
                    q += dots ? 3 : 1;
                    tag &= ~u64{0x10000};
                    continue;
                }
                case FastSlash: {
                    if (u32 a = puncts.at(c, u8(q[1]))) {
                        w = put_words(w, tag | (a & 0xff), u64(q - lb1), 0);
                        q += a >> 8 & 3;
                        tag &= ~u64{0x10000};
                        continue;
                    }
                    bool block = q[1] == '*';
                    const char* z = comment(q, tag, lb1);
                    if (!z) goto out;
                    q = z;
                    if (block) tag = u64(line) << 32 | (tag & 0x10000), lb1 = line_begin - 1;
                    continue;
                }
                case FastQuote: {
                    Token* z = odd_token(Odd::String, q, nullptr, tag, lb1, w);
                    if (!z) goto out;
                    w = z;
                    q = p, tag = u64(line) << 32, lb1 = line_begin - 1;
                    continue;
                }
                case FastTick: {
                    u32 n;
                    int v = simple_char(q, n);
                    if (v < 0 || is_id_start(q[n])) goto out;
                    w = put_words(w, tag | u64(Tok::CharLit), u64(q - lb1), u64(plain_char_signed ? i64(i8(v)) : i64(v)));
                    q += n;
                    tag &= ~u64{0x10000};
                    continue;
                }
                case FastHash:
                    if ((tag & 0x10000) && !common_hash(q)) goto out;
                    w = put_words(w, tag | u64(Tok::Hash), u64(q - lb1), 0);
                    ++q;
                    tag &= ~u64{0x10000};
                    continue;
                case FastPercent: {
                    if ((tag & 0x10000) || q[1] == ':' || q[1] == '>') goto out;
                    bool eq = q[1] == '=';
                    w = put_words(w, tag | u64(eq ? Tok::PercentEq : Tok::Percent), u64(q - lb1), 0);
                    q += eq ? 2 : 1;
                    continue;
                }
                default: goto out;
            }
        }
    out:
        toks.advance_to(w);
        p = q, line = u32(tag >> 32), line_begin = lb1 + 1, at_line_start = tag >> 16 & 1;
    }

    void run() {
        lex_all();
        toks.trim();
    }
    void lex_all() {
        for (;;) {
            if (!lazy_bodies && end - p > 32) run_common();
            if (p < end && (char_class.c[u8(*p)] & CcBlankCommentOrSplice)) skip_space();
            if (p >= stop) [[unlikely]] {
                if (p >= end) {
                    SrcLoc loc = here();
                    Token& t = toks.emplace_back();
                    t.kind = Tok::Eof;
                    t.line_start = at_line_start;
                    t.line = loc.line;
                    t.col = loc.col;
                    at_line_start = false;
                    return;
                }
                if (chunk_stop()) return;
            }
            bool line_start = at_line_start;
            at_line_start = false;
            SrcLoc loc = here();
            char c = *p;
            u8 cls = char_class.c[u8(c)];
            if ((cls & (CcIdStart | CcLiteralPrefix)) == CcIdStart
                || ((cls & CcIdStart) && !(p + 1 < end && (p[1] == '"' || p[1] == '\'' || p[1] == 'R' || p[1] == '8')))) {
                Token& t = toks.emplace_back();
                t.line_start = line_start;
                t.line = loc.line;
                t.col = loc.col;
#if FTLC_CUDA
                t.suffix = std::exchange(global_next, false);
#endif
                ident(t);
                continue;
            }
            if ((cls & CcPunct) && !(c == '{' && lazy_bodies) && !(c == '%' && line_start)) {
                static constexpr Array<Tok, 256> single = [] {
                    Array<Tok, 256> a{};
                    for (auto [ch, k] : {Pair<char, Tok>{'(', Tok::LParen}, {')', Tok::RParen}, {'{', Tok::LBrace},
                                         {'}', Tok::RBrace}, {'[', Tok::LBrack}, {']', Tok::RBrack}, {';', Tok::Semi},
                                         {',', Tok::Comma}, {'?', Tok::Question}, {'~', Tok::Tilde}})
                        a[u8(ch)] = k;
                    return a;
                }();
                Tok kind = single[u8(c)];
                bool multi = kind == Tok::Eof;
                if (multi) kind = punct();
                else ++p;
                note_punct(kind);
                if (kind == Tok::ColonColon && global_std(line_start)) {
                    if (spellings) {
                        bool space = *p != 's';
                        while (*p != 's') ++p;
                        Token& t = toks.emplace_back();
                        t.line_start = line_start, at_line_start = false;
                        t.line = line, t.col = here().col;
                        ident(t);
                        t.suffix = space ? SufGlobalStd | SufGlobalGap : SufGlobalStd;
#if FTLC_CUDA
                    } else {
                        global_next = true;
#endif
                    }
                    continue;
                }
                Token& t = toks.emplace_back();
                t.kind = kind;
                t.line_start = line_start;
                t.line = loc.line;
                t.col = loc.col;
                if (multi) mark_digraph(t, c);
                continue;
            }
            if (is_digit(c)) {
                const char* q = p + 1;
                u64 v = u64(c - '0');
                while (q < end && is_digit(*q)) v = v * 10 + u64(*q++ - '0');
                if (q < end && q - p <= 18 && (c != '0' || q == p + 1) && !is_id_char(*q) && *q != '.' && *q != '\'') {
                    Token& t = toks.emplace_back();
                    t.kind = Tok::IntLit;
                    t.line_start = line_start;
                    t.line = loc.line;
                    t.col = loc.col;
                    t.ival = i64(v);
                    p = q;
                    continue;
                }
            }
            Token t{};
            ExtStart k;
            t.line_start = line_start;
            t.line = loc.line;
            t.col = loc.col;
            usize raw_pre = (c == 'L' || c == 'U' || c == 'u') && end - p > 2 && p[1] == 'R' && p[2] == '"' ? 1
                            : c == 'u' && end - p > 3 && p[1] == '8' && p[2] == 'R' && p[3] == '"'      ? 2
                                                                                                    : 0;
            const char* open = ((c == 'R' && p + 1 < end && p[1] == '"') || raw_pre)
                ? Lit::raw_string_open(p, p + raw_pre + 1, end) : nullptr;
            if (open) {
                char raw_prefix = raw_pre == 2 ? '8' : raw_pre ? c : 0;
                const char* lit = p;
                const char* past = Lit::raw_string_close(p + raw_pre + 1, open, end);
                if (!past) {
                    if (chunk) return fail_chunk();
                    fatal(loc, "unterminated raw string literal");
                }
                const char* body = open + 1;
                const char* body_end = past - (open - (p + raw_pre + 2)) - 2;
                String s(body, body_end);
                bool cr = raw_lines(body, body_end);
                if (cr) Lit::drop_crlf_cr(s);
                p = past;
                t.kind = Tok::StrLit;
                if (raw_prefix == '8') t.suffix = SufStr8;
                else if (raw_prefix)
                    t.suffix = SufWide | (raw_prefix == 'u' ? SufChar16 : raw_prefix == 'U' ? SufChar32 : 0);
                t.str = u32(out.strings.size());
                out.strings.push_back(std::move(s));
                keep_text(t, lit, p);
                if (cr) Lit::drop_crlf_cr(out.strings.back());
                toks.push_back(t);
                literal_udl(true);
                push_udl(t);
                continue;
            }
            bool wide = false;
            char prefix = 0;
            if ((c == 'L' || c == 'U' || c == 'u') && p + 1 < end && (p[1] == '"' || p[1] == '\'')) {
                wide = true;
                prefix = c;
                ++p;
                c = *p;
            } else if (c == 'u' && p + 2 < end && p[1] == '8' && (p[2] == '"' || p[2] == '\'')) {
                prefix = '8';
                p += 2;
                c = *p;
            }
            if (wide && c == '\'') {
                const char* body = ++p;
                bool is_ucn;
                long v = 0;
                while (p < end && *p != '\'' && *p != '\n' && (p == body || !cxx_here()))
                    v = i32(quoted_element(true, is_ucn));
                if (p == body || p >= end || *p != '\'') {
                    if (p < end && *p == '\'') ++p, keep_spelling(t);
                    else while (p < end && *p != '\n') ++p;
                    t.kind = Tok::CharLit;
                    t.suffix = SufUnterminated;
                    toks.push_back(t);
                    continue;
                }
                ++p;
                t.kind = Tok::IntLit;
                t.ival = v;
                t.suffix = prefix == 'u' ? SufChar16 : prefix == 'U' ? SufChar32 : SufChar16 | SufChar32;
                if (spellings) keep_spelling(t);
                literal_udl(false);
                toks.push_back(t);
                push_udl(t);
                continue;
            }
            if (is_id_start(c)) {
                ident(t);
            } else if (is_digit(c) || (c == '.' && p + 1 < end && is_digit(p[1]))) {
                t.kind = Tok::IntLit;
                number(t);
            } else if (c == '\'') {
                ++p;
                String u;
                bool closed = decode_quoted('\'', false, u);
                if (closed && u.size() > 1 && !prefix) {
                    u32 m = 0;
                    for (char b : u) m = m << 8 | u8(b);
                    ++p;
                    t.kind = Tok::IntLit;
                    t.ival = i32(m);
                    if (t.ival < 0) t.suffix = SufNegChar;
                    if (spellings) keep_spelling(t);
                    toks.push_back(t);
                    continue;
                }
                if (!closed || u.size() != 1) {
                    if (closed) ++p, keep_spelling(t);
                    else while (p < end && *p != '\n') ++p;
                    t.kind = Tok::CharLit;
                    t.suffix = SufUnterminated;
                    toks.push_back(t);
                    continue;
                }
                ++p;
                t.kind = Tok::CharLit;
                t.ival = plain_char_signed ? i64(i8(u[0])) : u8(u[0]);
                if (prefix == '8') t.suffix = SufChar8;
                if (spellings) quoted_spelling(t);
                literal_udl(false);
            } else if (c == '"') {
                ++p;
                String s;
                bool bad = !decode_quoted('"', wide, s);
                if (bad) {
                    t.kind = Tok::StrLit;
                    t.suffix = SufUnterminated;
                    t.str = 0;
                    toks.push_back(t);
                    continue;
                }
                ++p;
                if (spellings) quoted_spelling(t);
                else if (wide_escape) keep_spelling(t);
                literal_udl(true);
                t.kind = Tok::StrLit;
                if (wide) t.suffix = SufWide | (prefix == 'u' ? SufChar16 : prefix == 'U' ? SufChar32 : 0);
                else if (prefix == '8') t.suffix = SufStr8;
                else if (uneval_escape && lex_options.cxx26) t.suffix = SufUnevalEscape;
                t.str = u32(out.strings.size());
                out.strings.push_back(std::move(s));
            } else if (lazy_bodies && c == '{' && depth == 0 && !in_directive && !saw_assign && !toks.empty()
                       && toks.back().kind == Tok::RParen) {
                lazy_body(t);
            } else if ((c == '#' || (c == '%' && p + 1 < end && p[1] == ':')) && t.line_start) {
                in_directive = true;
                p += c == '#' ? 1 : 2;
                while (p < end && (*p == ' ' || *p == '\t')) ++p;
                in_define = end - p >= 6 && std::memcmp(p, "define", 6) == 0 && (end - p == 6 || !is_id_char(p[6]));
                in_if = (end - p >= 2 && p[0] == 'i' && p[1] == 'f') || (end - p >= 4 && std::memcmp(p, "elif", 4) == 0);
                if (usize kw = include_keyword(); kw && include_name_follows(kw)) {
                    p += kw;
                    if (program_file_include(t, kw == 12) || unknown_include(t)) continue;
#if FTLC_CUDA
                    include(t);
#else
                    include();
#endif
                    header_identity_macros(t);
                    continue;
                }
                t.kind = Tok::Hash;
            } else if (c == '`' && in_if) {
                if (chunk) return fail_chunk();
                ++p;
                stray(t, "a backtick is not allowed in #if");
                continue;
            } else if (c == '`' && cxx_here() && (!in_directive || in_define)) {
                if (chunk) return fail_chunk();
                backtick(t);
                continue;
            } else if ((u8(c) >= 0x80 || (c == '\\' && p + 1 < end && (p[1] == 'u' || p[1] == 'U')))
                       && (k = ext_start(t)) != ExtStart::BackslashNoUcn) {
                if (k == ExtStart::Ident) ident(t, 0);
                else if (k == ExtStart::NotIdentInChunk) return fail_chunk();
                else continue;
            } else {
                t.kind = punct();
                mark_digraph(t, c);
                if (t.kind == Tok::Eof && in_directive && !(in_define && (c != '\\' || !blank_to_line_end()))
                    && !(!toks.empty() && toks.back().kind == Tok::Hash && toks.back().line_start))
                    continue;
                if (t.kind == Tok::Eof) {
                    if (chunk) return fail_chunk();
                    String ch(1, c);
                    if (u8(c) < 0x20 || c == 0x7f) ch = {'\\', 'x', "01234567"[c >> 4], "0123456789abcdef"[c & 15]};
                    stray(t, c == '`' ? String("tagged literals and template strings are C++ only")
                                      : "unexpected character '" + ch + "'");
                    continue;
                }
                note_punct(t.kind);
            }
            toks.push_back(t);
            push_udl(t);
        }
    }
    void literal_udl(bool string) {
        if (p >= end || !is_id_start(*p) || !cxx_here()) return;
        const char* q = p;
        while (q < end && is_id_char(*q)) ++q;
        StringView sf(p, usize(q - p));
        if (sf[0] != '_' && !(string && (sf == "s" || sf == "sv"))) return;
        udl.assign(sf);
        p = q;
        if (udl[0] == '_' && p < end && (u8(*p) >= 0x80 || *p == '\\')) [[unlikely]]
            ext_suffix(udl);
    }
    [[gnu::noinline]] void ext_suffix(String& s, bool ident = false) {
        while (p < end) {
            if (is_id_char(*p)) {
                s += *p++;
                continue;
            }
            if (u8(*p) < 0x80 && *p != '\\') break;
            usize len;
            if (!ext_id_char(ident && s.empty(), len).empty() || !len) break;
            if (*p == '\\') {
                ++p;
                ucn(s);
            } else {
                s.append(p, p + len);
                p += len;
            }
        }
    }
    void push_udl(const Token& t) {
        if (!udl.empty()) push_udl_token(t);
    }
    [[gnu::noinline]] void push_udl_token(const Token& t) { toks.push_back(udl_token(t)); }
    Token udl_token(const Token& t) {
        Token u = t;
        u.kind = Tok::Ident;
        u.suffix = 0;
        u.spelling = 0;
        u.sym = intern_name("operator\"\"" + udl);
        udl.clear();
        return u;
    }

    static void mark_digraph(Token& t, char c) {
        if ((c == '<' || c == ':' || c == '%')
            && ((t.kind >= Tok::LBrace && t.kind <= Tok::RBrack) || t.kind == Tok::Hash))
            t.suffix = SufDigraph;
    }

    void note_punct(Tok kind) {
        if (kind == Tok::LBrace) ++depth;
        else if (kind == Tok::RBrace && --depth == 0) saw_assign = false;
        else if (kind == Tok::Semi && depth == 0) saw_assign = false;
        else if (kind == Tok::Assign && depth == 0) saw_assign = true;
    }

    bool blank_to_line_end() const {
        const char* q = p;
        while (q < end && (*q == ' ' || *q == '\t' || *q == '\r')) ++q;
        return q == end || *q == '\n';
    }
    Tok punct() {
        char c = *p++;
        char n = p < end ? *p : 0;
        char n2 = p + 1 < end ? p[1] : 0;
        auto take = [&](int k, Tok kind) {
            p += k;
            return kind;
        };
        switch (c) {
            case '{': return Tok::LBrace;
            case '#': return Tok::Hash;
            case '.': return n == '.' && n2 == '.' ? take(2, Tok::Ellipsis) : Tok::Dot;
            case ':': return n == ':' ? take(1, Tok::ColonColon) : n == '>' ? take(1, Tok::RBrack) : Tok::Colon;
            case '+': return n == '+' ? take(1, Tok::PlusPlus) : n == '=' ? take(1, Tok::PlusEq) : Tok::Plus;
            case '-':
                return n == '-' ? take(1, Tok::MinusMinus)
                    : n == '='  ? take(1, Tok::MinusEq)
                    : n == '>'  ? take(1, Tok::Arrow)
                                : Tok::Minus;
            case '*': return n == '=' ? take(1, Tok::StarEq) : Tok::Star;
            case '/': return n == '=' ? take(1, Tok::SlashEq) : Tok::Slash;
            case '%':
                return n == '=' ? take(1, Tok::PercentEq)
                    : n == '>'  ? take(1, Tok::RBrace)
                    : n == ':'  ? take(1, Tok::Hash)
                                : Tok::Percent;
            case '^': return n == '=' ? take(1, Tok::CaretEq) : Tok::Caret;
            case '!': return n == '=' ? take(1, Tok::Ne) : Tok::Bang;
            case '=': return n == '=' ? take(1, Tok::EqEq) : Tok::Assign;
            case '&': return n == '&' ? take(1, Tok::AmpAmp) : n == '=' ? take(1, Tok::AmpEq) : Tok::Amp;
            case '|': return n == '|' ? take(1, Tok::PipePipe) : n == '=' ? take(1, Tok::PipeEq) : Tok::Pipe;
            case '<':
                if (n == '<') return n2 == '=' ? take(2, Tok::ShlEq) : take(1, Tok::Shl);
                if (n == '%') return take(1, Tok::LBrace);
                if (n == ':' && !(cxx_here() && n2 == ':' && !(p + 2 < end && (p[2] == ':' || p[2] == '>'))))
                    return take(1, Tok::LBrack);
                return n == '=' ? take(1, Tok::Le) : Tok::Lt;
            case '>':
                if (n == '>') return n2 == '=' ? take(2, Tok::ShrEq) : take(1, Tok::Shr);
                return n == '=' ? take(1, Tok::Ge) : Tok::Gt;
            default: return Tok::Eof;
        }
    }
};
}

const Plugin::Plugin& Plugin::template_strings() { return Lit::template_strings; }

}
