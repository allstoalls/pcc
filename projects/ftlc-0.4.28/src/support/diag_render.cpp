// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <cstdarg>
#include <unistd.h>

#include "support/diag_state.h"

namespace Ftl {

namespace {
const char* diag_kind_name(DiagKind k) {
    static const char* const names[] = {"generic",          "no-matching-call",      "no-such-member",
                                        "invalid-operands", "failed-conversion",     "unsatisfied-constraint",
                                        "deleted-function", "static-assert-failure", "incomplete-type"};
    static_assert(std::size(names) == usize(DiagKind::IncompleteType) + 1, "one name per DiagKind");
    return names[int(k)];
}

}

String vformat(const char* fmt, va_list ap) {
    char buf[4096];
    va_list again;
    va_copy(again, ap);
    int n = std::vsnprintf(buf, sizeof buf, fmt, ap);
    if (n < 0) n = 0;
    String r;
    if (n < int(sizeof buf)) {
        r.assign(buf, usize(n));
    } else {
        r.resize(usize(n) + 1);
        std::vsnprintf(r.data(), r.size(), fmt, again);
        r.resize(usize(n));
    }
    va_end(again);
    return r;
}
String fmt_printf(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    String r = vformat(fmt, ap);
    va_end(ap);
    return r;
}

namespace {

struct Message {
    const char* fmt;
    va_list* ap;
    InitList<FmtArg> args;
    String text() const { return ap ? vformat(fmt, *ap) : fmt_args(fmt, args); }
};

struct FmtTestOut {
    char buf[64] = {};
    usize n = 0;
    constexpr void put(const char* p, usize k) {
        for (usize i = 0; i < k; ++i) buf[n++] = p[i];
    }
};
template <class... A>
constexpr bool fmt_test(const char* want, const char* fmt, const A&... a) {
    FmtTestOut out;
    const FmtArg args[sizeof...(A) + 1] = {FmtArg(a)..., FmtArg(0)};
    fmt_emit(out, fmt, args);
    usize i = 0;
    for (; want[i]; ++i)
        if (i >= out.n || out.buf[i] != want[i]) return false;
    return i == out.n;
}
static_assert(fmt_test("give 'x' a new value", "give '{}' a new value", StringView("x")));
static_assert(fmt_test("a-12b4294967295c18446744073709551615d", "a{}b{}c{}d", -12, ~u32{0}, ~u64{0}));
static_assert(fmt_test("-9223372036854775808 0 1 z (null)", "{} {} {} {} {}", i64(-1) - 9223372036854775807, 0, true,
                       'z', static_cast<const char*>(nullptr)));
static_assert(fmt_test("{x} %d", "{{{}}} %d", "x"));
template <class... A>
consteval u8 fmt_test_check(const char* fmt) {
    constexpr FmtKind k[sizeof...(A) + 1] = {fmt_kind_of<A>()..., FmtKind::Bad};
    return fmt_check(fmt, k, sizeof...(A));
}
static_assert(fmt_test_check<String, int>("{} {}") == FmtOk);
static_assert(fmt_test_check<String>("{} {}") == FmtCount);
static_assert(fmt_test_check<String, int>("{}") == FmtCount);
static_assert(fmt_test_check<int>("{} }") == FmtBrace);
static_assert(fmt_test_check<double>("{}") == FmtKindBad);
static_assert(fmt_test_check<int, const char*>("'%.*s'") == FmtOk);
static_assert(fmt_test_check<usize, u64, long, char>("%zu %lu %ld %c") == FmtOk);
static_assert(fmt_test_check<double, u32, char*>("%.3f %5u %-8s %%") == FmtOk);
static_assert(fmt_test_check<String>("%s") == FmtKindBad);
static_assert(fmt_test_check<i64>("%d") == FmtKindBad);
static_assert(fmt_test_check<int>("%d %d") == FmtCount);
static_assert(fmt_test_check<int, int>("%d") == FmtCount);
static_assert(fmt_test_check<int>("%n") == FmtConversion);

struct Style {
    const char *reset, *bold, *dim, *red, *yellow, *cyan, *blue, *green, *kw, *ty, *num, *str, *com;
};
const Style& palette() {
    static const Style on{"\x1b[0m",    "\x1b[1m",    "\x1b[2m",    "\x1b[1;31m", "\x1b[1;33m",
                          "\x1b[1;36m", "\x1b[1;34m", "\x1b[1;32m", "\x1b[35m",   "\x1b[34m",
                          "\x1b[36m",   "\x1b[32m",   "\x1b[2;3m"};
    static const Style off{"", "", "", "", "", "", "", "", "", "", "", "", ""};
    return diag_color() && !diag_json() ? on : off;
}

bool is_ident_char(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}
bool loc_le(SrcLoc a, SrcLoc b) { return a.line < b.line || (a.line == b.line && a.col <= b.col); }
StringView trim_right(StringView t) {
    while (!t.empty() && (t.back() == ' ' || t.back() == '\t')) t.remove_suffix(1);
    return t;
}

bool source_line(u32 line, StringView* out) {
    DiagState& d = diag_state();
    if (!d.src || line == 0) return false;
    if (auto it = d.line_text.find(line); it != d.line_text.end()) return *out = it->second, true;
    line = diag_text_line(line);
    if (d.end_lines && std::binary_search(d.end_lines->begin(), d.end_lines->end(), line)) return false;
    if (d.line_starts.empty()) d.line_starts.push_back(0);
    const char* end = d.src + d.src_len;
    for (const char* p = d.src + d.line_starts.back(); line > d.line_starts.size()
         && (p = static_cast<const char*>(std::memchr(p, '\n', usize(end - p))));) {
        d.line_starts.push_back(u32(++p - d.src));
    }
    if (line > d.line_starts.size()) return false;
    u32 b = d.line_starts[line - 1];
    if (b >= d.src_len && line > 1) return false;
    StringView ln(d.src + b, usize(end - (d.src + b)));
    ln = ln.substr(0, ln.find('\n'));
    *out = ln.substr(0, ln.find('\r'));
    return true;
}

u32 token_len(StringView ln, usize i) {
    if (i >= ln.size()) return 1;
    char c = ln[i];
    usize j = i;
    auto name_byte = [](char ch) { return is_ident_char(ch) || u8(ch) >= 0x80; };
    if (is_ident_char(c)) {
        while (j < ln.size() && (name_byte(ln[j]) || (c >= '0' && c <= '9' && (ln[j] == '.' || ln[j] == '\''))))
            ++j;
        return u32(j - i);
    }
    if (c == '"' || c == '\'') {
        ++j;
        while (j < ln.size() && ln[j] != c) j += ln[j] == '\\' ? 2 : 1;
        return u32((j < ln.size() ? j + 1 : ln.size()) - i);
    }
    static const char* const ops[] = {"<<=", ">>=", "...", "<=>", "->*", "::", "->", "++", "--", "<<", ">>", "<=",
        ">=", "==", "!=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", ".*"};
    for (const char* op : ops) {
        usize n = std::strlen(op);
        if (ln.substr(i, n) == op) return u32(n);
    }
    return 1;
}

bool is_keyword(StringView w, bool* type) {
    static const char* const types[] = {"int", "char", "void", "bool", "_Bool", "short", "long", "float", "double",
        "signed", "unsigned", "auto", "const", "constexpr", "static", "struct", "class", "union", "enum", "typename",
        "template", "namespace", "using", "typedef", "inline", "virtual", "volatile", "extern", "size_t", "nullptr",
        "true", "false", "this", "public", "private", "protected", "friend", "operator", "mutable", "explicit",
        "override", "final", "noexcept", "consteval", "constinit", "register", "static_cast", "const_cast",
        "reinterpret_cast", "dynamic_cast", "decltype", "sizeof", "alignof", "concept", "requires", "NULL"};
    static const char* const ctl[] = {"if", "else", "for", "while", "do", "switch", "case", "default", "break",
        "continue", "return", "goto", "try", "catch", "throw", "new", "delete", "co_return", "co_yield", "co_await"};
    for (const char* k : types)
        if (w == k) return *type = true, true;
    for (const char* k : ctl)
        if (w == k) return *type = false, true;
    return false;
}

u32 display_col(StringView ln, usize i) {
    u32 c = 0;
    for (usize k = 0; k < i && k < ln.size(); ++k) {
        if (ln[k] == '\t') c = (c / 4 + 1) * 4;
        else if ((u8(ln[k]) & 0xC0) != 0x80) ++c;
    }
    if (i > ln.size()) c += u32(i - ln.size());
    return c;
}

void append_code(String& out, StringView ln) {
    const Style& s = palette();
    usize i = 0;
    u32 col = 0;
    auto emit_raw = [&](StringView t) {
        for (char ch : t) {
            if (ch == '\t') {
                u32 n = (col / 4 + 1) * 4 - col;
                out.append(n, ' ');
                col += n;
            } else {
                out += ch;
                if ((u8(ch) & 0xC0) != 0x80) ++col;
            }
        }
    };
    auto emit = [&](const char* style, StringView t) {
        if (*style) out += style;
        emit_raw(t);
        if (*style) out += s.reset;
    };
    if (!*s.reset) return emit_raw(ln);
    usize first = 0;
    while (first < ln.size() && (ln[first] == ' ' || ln[first] == '\t')) ++first;
    if (first < ln.size() && ln[first] == '#') {
        emit_raw(ln.substr(0, first));
        usize e = first + 1;
        while (e < ln.size() && (ln[e] == ' ' || is_ident_char(ln[e]))) ++e;
        emit(s.kw, ln.substr(first, e - first));
        emit(s.str, ln.substr(e));
        return;
    }
    while (i < ln.size()) {
        char c = ln[i];
        if (c == '/' && i + 1 < ln.size() && ln[i + 1] == '/') {
            emit(s.com, ln.substr(i));
            return;
        }
        if (c == '/' && i + 1 < ln.size() && ln[i + 1] == '*') {
            usize e = ln.find("*/", i + 2);
            e = e == StringView::npos ? ln.size() : e + 2;
            emit(s.com, ln.substr(i, e - i));
            i = e;
            continue;
        }
        if (c == '"' || c == '\'') {
            u32 n = token_len(ln, i);
            emit(s.str, ln.substr(i, n));
            i += n;
            continue;
        }
        if (c == '`') {
            usize n = 0;
            while (i + n < ln.size() && ln[i + n] == '`') ++n;
            usize e = i + n;
            while ((e = ln.find('`', e)) != StringView::npos) {
                usize run = e;
                while (e < ln.size() && ln[e] == '`') ++e;
                if (e - run == n) break;
            }
            if (e == StringView::npos) e = ln.size();
            emit(s.str, ln.substr(i, e - i));
            i = e;
            continue;
        }
        if (c >= '0' && c <= '9') {
            u32 n = token_len(ln, i);
            emit(s.num, ln.substr(i, n));
            i += n;
            continue;
        }
        if (is_ident_char(c)) {
            usize e = i;
            while (e < ln.size() && is_ident_char(ln[e])) ++e;
            StringView w = ln.substr(i, e - i);
            bool type = false;
            emit(is_keyword(w, &type) ? (type ? s.ty : s.kw) : "", w);
            i = e;
            continue;
        }
        emit_raw(ln.substr(i, 1));
        ++i;
    }
}

u32 digits(u32 n) {
    u32 d = 1;
    while (n >= 10) n /= 10, ++d;
    return d;
}

const Vec<LineMapEntry>* line_map = nullptr;
const char* input_path = "<input>";
struct ForeignLine {
    String file;
    u32 line;
};
Vec<ForeignLine> foreign_lines;
constexpr u32 foreign_base = diag_foreign_base;
const Vec<LineMark>* line_marks = nullptr;
void map_line(u32 line, const char** file, u32* out_line, bool presumed = true) {
    *file = input_path;
    *out_line = line;
    if (line >= foreign_base && line - foreign_base < foreign_lines.size()) {
        *file = foreign_lines[line - foreign_base].file.c_str();
        *out_line = foreign_lines[line - foreign_base].line;
        return;
    }
    if (const LineMapEntry* best = line_map_find(line_map, line)) {
        *file = best->file.c_str();
        *out_line = line - best->first + best->orig_line;
    }
    if (!presumed || !line_marks || line_marks->empty()) return;
    auto m = std::lower_bound(line_marks->begin(), line_marks->end(), line,
                              [](const LineMark& k, u32 l) { return k.from < l; });
    while (m != line_marks->begin()) {
        const char* f;
        u32 l;
        map_line((--m)->from, &f, &l, false);
        if (std::strcmp(f, *file) != 0) continue;
        *out_line = u32(max<i64>(*out_line + m->delta, 1));
        if (!m->file.empty()) *file = m->file.c_str();
        return;
    }
}

bool user_context() { return diag_state().src && (!diag_ctx.user_code || diag_ctx.user_code(diag_ctx.self)); }

void gutter(
    String& out, u32 width, StringView num, const char* bar = "\xe2\x94\x82", const char* color = palette().dim
) {
    out += color;
    out.append(width + 1 - min<usize>(width + 1, num.size()), ' ');
    out += num;
    out += ' ';
    out += bar;
    out += ' ';
    out += palette().reset;
}
void code_row(String& out, u32 width, StringView num, StringView ln) {
    gutter(out, width, num);
    append_code(out, ln);
    out += '\n';
}

void append_snippet(
    String& out, u32 line, u32 col, u32 len, bool insert_after, const char* color, char mark, const String& label,
    u32 width
) {
    const Style& s = palette();
    StringView ln;
    if (!source_line(line, &ln)) return;
    const char* file;
    u32 shown;
    map_line(line, &file, &shown);
    usize at = col ? col - 1 : 0;
    if (!len) len = token_len(ln, at);
    if (insert_after) at += len, len = 1;
    ln = trim_right(ln);
    constexpr usize window = 160;
    bool cut_front = false, cut_back = false;
    if (ln.size() > window + window / 2) {
        usize from = at > window / 2 ? at - window / 2 : 0;
        if (from + window > ln.size()) from = ln.size() > window ? ln.size() - window : 0;
        while (from > 0 && (u8(ln[from]) & 0xC0) == 0x80) --from;
        usize to = min(ln.size(), max(from + window, at + len));
        while (to < ln.size() && (u8(ln[to]) & 0xC0) == 0x80) ++to;
        cut_front = from > 0, cut_back = to < ln.size();
        ln = ln.substr(from, to - from);
        at = at >= from ? at - from : 0;
        if (at + len > ln.size()) len = u32(ln.size() > at ? ln.size() - at : 1);
    }
    gutter(out, width, std::to_string(shown));
    if (cut_front) out += "...";
    append_code(out, ln);
    if (cut_back) out += "...";
    out += '\n';
    u32 dc = display_col(ln, at);
    u32 dl = display_col(ln, at + len) - dc;
    if (cut_front) dc += 3;
    if (dl == 0) dl = 1;
    gutter(out, width, "");
    out.append(dc, ' ');
    out += color;
    out.append(dl, mark);
    if (!label.empty()) {
        out += ' ';
        out += label;
    }
    out += s.reset;
    out += '\n';
}

struct Mark {
    const char* color;
    String label;
    u32 line, col, len;
    bool insert_after;
    char ch;
};
void append_multi_snippet(String& out, Vec<Mark> marks, u32 width) {
    const Style& s = palette();
    for (usize i = 1; i < marks.size(); ++i)
        for (usize j = i; j > 0 && (marks[j].line < marks[j - 1].line
                                    || (marks[j].line == marks[j - 1].line && marks[j].col < marks[j - 1].col));
             --j)
            swap(marks[j], marks[j - 1]);
    u32 prev = 0;
    for (usize i = 0; i < marks.size();) {
        u32 line = marks[i].line;
        usize j = i;
        while (j < marks.size() && marks[j].line == line) ++j;
        StringView ln;
        if (!source_line(line, &ln)) {
            i = j;
            continue;
        }
        ln = trim_right(ln);
        if (prev && line > prev + 2) {
            out += s.dim;
            out.append(width + 2, ' ');
            out += "\xe2\x8b\xae\n";
            out += s.reset;
        } else if (prev && line == prev + 2) {
            StringView mid;
            if (source_line(prev + 1, &mid)) {
                const char* f;
                u32 shown;
                map_line(prev + 1, &f, &shown);
                code_row(out, width, std::to_string(shown), mid);
            }
        }
        prev = line;
        const char* f;
        u32 shown;
        map_line(line, &f, &shown);
        code_row(out, width, std::to_string(shown), ln);
        gutter(out, width, "");
        u32 cur = 0;
        Vec<Pair<u32, usize>> extra;
        for (usize k = i; k < j; ++k) {
            Mark& m = marks[k];
            usize at = m.col ? m.col - 1 : 0;
            u32 len = m.len ? m.len : token_len(ln, at);
            if (m.insert_after) at += len, len = 1;
            u32 dc = display_col(ln, at), dl = display_col(ln, at + len) - dc;
            if (dl == 0) dl = 1;
            if (dc < cur) dc = cur;
            out.append(dc - cur, ' ');
            out += m.color;
            out.append(dl, m.ch);
            out += s.reset;
            cur = dc + dl;
            if (!m.label.empty()) {
                if (k + 1 == j) {
                    out += ' ';
                    out += m.color;
                    out += m.label;
                    out += s.reset;
                } else {
                    extra.push_back({dc, k});
                }
            }
        }
        out += '\n';
        for (usize e = extra.size(); e-- > 0;) {
            gutter(out, width, "");
            out.append(extra[e].first, ' ');
            out += marks[extra[e].second].color;
            out += marks[extra[e].second].label;
            out += s.reset;
            out += '\n';
        }
        i = j;
    }
}

void append_type_diff(String& out, const String& a, const String& b, u32 width) {
    const Style& s = palette();
    usize p = 0;
    while (p < a.size() && p < b.size() && a[p] == b[p]) ++p;
    usize sfx = 0;
    while (sfx < a.size() - p && sfx < b.size() - p && a[a.size() - 1 - sfx] == b[b.size() - 1 - sfx]) ++sfx;
    while (p > 0 && is_ident_char(a[p - 1])
           && ((p < a.size() && is_ident_char(a[p])) || (p < b.size() && is_ident_char(b[p]))))
        --p;
    while (sfx > 0 && is_ident_char(a[a.size() - sfx])
           && ((a.size() - sfx > p && is_ident_char(a[a.size() - sfx - 1]))
               || (b.size() - sfx > p && is_ident_char(b[b.size() - sfx - 1]))))
        --sfx;
    usize ma = a.size() - p - sfx, mb = b.size() - p - sfx;
    auto line = [&](const char* tag, const String& t, usize m) {
        out.append(width + 4, ' ');
        out += s.dim;
        out += tag;
        out += s.reset;
        out += t.substr(0, p);
        if (m) {
            out += s.green;
            out += t.substr(p, m);
            out += s.reset;
        }
        out += t.substr(p + m);
        out += '\n';
    };
    out.append(width + 2, ' ');
    out += s.blue;
    out += "note:";
    out += s.reset;
    out += " the types differ here:\n";
    line("from: ", a, ma);
    line("  to: ", b, mb);
    out.append(width + 4 + 6 + p, ' ');
    out += s.green;
    out += '^';
    out += s.reset;
    out += '\n';
}

void append_note_line(String& out, const char* kind, const char* color, const String& text, u32 width) {
    const Style& s = palette();
    out.append(width + 2, ' ');
    out += color;
    out += kind;
    out += ':';
    out += s.reset;
    out += ' ';
    for (char c : text) {
        out += c;
        if (c == '\n') out.append(width + 4 + std::strlen(kind), ' ');
    }
    out += '\n';
}

bool find_define(StringView name, u32 before, u32* line, usize* body) {
    for (u32 l = before; l-- > 1 && before - l < 20000;) {
        StringView ln;
        if (!source_line(l, &ln)) continue;
        usize i = 0;
        while (i < ln.size() && (ln[i] == ' ' || ln[i] == '\t')) ++i;
        if (i >= ln.size() || ln[i] != '#') continue;
        ++i;
        while (i < ln.size() && (ln[i] == ' ' || ln[i] == '\t')) ++i;
        if (ln.substr(i, 6) != "define") continue;
        i += 6;
        while (i < ln.size() && (ln[i] == ' ' || ln[i] == '\t')) ++i;
        if (ln.substr(i, name.size()) != name || (i + name.size() < ln.size() && is_ident_char(ln[i + name.size()])))
            continue;
        i += name.size();
        if (i < ln.size() && ln[i] == '(') i = ln.find(')', i) == StringView::npos ? ln.size() : ln.find(')', i) + 1;
        *line = l;
        *body = i;
        return true;
    }
    return false;
}

bool macro_spelling(StringView name, u32 before, StringView word, int depth, SrcLoc* at, String* in,
                    Vec<StringView>& seen) {
    u32 l;
    usize i;
    if (depth > 4 || contains(seen, name)) return false;
    seen.push_back(name);
    if (!find_define(name, before, &l, &i)) return false;
    Vec<Pair<u32, usize>> words;
    for (u32 k = 0; k < 64; ++k, i = 0) {
        StringView ln;
        if (!source_line(l + k, &ln)) break;
        while (i < ln.size()) {
            if (ln[i] == '"' || ln[i] == '\'') {
                i += token_len(ln, i);
                continue;
            }
            if (!is_ident_char(ln[i]) || (i > 0 && is_ident_char(ln[i - 1]))) {
                ++i;
                continue;
            }
            usize e = i;
            while (e < ln.size() && is_ident_char(ln[e])) ++e;
            if (ln.substr(i, e - i) == word && !(i > 0 && ln[i - 1] == '#')) {
                *at = SrcLoc{l + k, u32(i + 1)};
                *in = String(name);
                return true;
            }
            if (!std::isdigit(u8(ln[i]))) words.push_back({l + k, i});
            i = e;
        }
        if (ln.empty() || ln.back() != '\\') break;
    }
    for (auto [wl, wc] : words) {
        StringView ln;
        source_line(wl, &ln);
        usize e = wc;
        while (e < ln.size() && is_ident_char(ln[e])) ++e;
        StringView w = ln.substr(wc, e - wc);
        if (macro_spelling(w, before, word, depth + 1, at, in, seen)) return true;
    }
    return false;
}

void macro_origin(Diagnostic& g, SrcLoc loc) {
    if (!macro_start_at(loc)) return;
    StringView ln;
    if (!source_line(loc.line, &ln) || loc.col == 0 || loc.col > ln.size()) return;
    usize e = loc.col - 1;
    while (e < ln.size() && is_ident_char(ln[e])) ++e;
    StringView name = ln.substr(loc.col - 1, e - (loc.col - 1));
    auto defined_here = [&] {
        u32 l;
        usize i;
        StringView dl;
        if (name.empty() || !find_define(name, loc.line, &l, &i) || !source_line(l, &dl)) return;
        usize at = dl.find(name, dl.find("define") + 6);
        if (at == StringView::npos) return;
        g.secondaries.push_back({SrcLoc{l, u32(at + 1)}, u32(name.size()),
                                 "in expansion of macro '" + String(name) + "', defined here"});
    };
    usize q = g.message.find('\'');
    usize qe = q == String::npos ? q : g.message.find('\'', q + 1);
    if (qe == String::npos) return defined_here();
    StringView word = StringView(g.message).substr(q + 1, qe - q - 1);
    if (word.empty() || word == name || !std::ranges::all_of(word, [](char c) { return is_ident_char(c); }))
        return defined_here();
    SrcLoc at;
    String in;
    Vec<StringView> seen;
    if (!macro_spelling(name, loc.line, word, 0, &at, &in, seen)) {
        for (usize i = ln.find(word, e); i != StringView::npos; i = ln.find(word, i + 1))
            if (!is_ident_char(ln[i - 1]) && (i + word.size() >= ln.size() || !is_ident_char(ln[i + word.size()]))) {
                g.has_span = true, g.insert_after = false, g.span_len = u32(word.size());
                g.span_at = SrcLoc{loc.line, u32(i + 1)};
                if (g.label.empty() || g.label == "not declared in this scope")
                    g.label = "in the arguments of macro '" + String(name) + "'";
                return;
            }
        return defined_here();
    }
    g.secondaries.push_back({at, u32(word.size()), "written here, in macro '" + in + "'"});
    g.has_span = true, g.insert_after = false, g.span_at = loc, g.span_len = u32(name.size());
    g.label = "expanded here";
}

String render_text(Diagnostic& g, SrcLoc head) {
    DiagState& d = diag_state();
    const Style& s = palette();
    bool is_error = g.severity == DiagSeverity::Error;
    String out;
    if (d.printed++) out += '\n';
    const char* file;
    u32 line;
    map_line(head.line, &file, &line);
    const char* sev = is_error ? s.red : s.yellow;
    out += s.bold;
    if (head.line) out += String(file) + ":" + std::to_string(line) + ":" + std::to_string(head.col) + ":";
    else out += "ftlc:";
    out += s.reset;
    out += ' ';
    out += sev;
    out += is_error ? "error:" : "warning:";
    out += s.reset;
    out += ' ';
    out += s.bold;
    out += g.message;
    out += s.reset;
    if (g.flag) {
        out += ' ';
        out += s.dim;
        out += is_error ? "[-Werror=" : "[-W";
        out += g.flag;
        out += ']';
        out += s.reset;
    }
    out += '\n';
    u32 width = 1;
    if (g.snippet) {
        width = digits(line);
        SrcLoc at = g.has_span ? g.span_at : g.loc;
        Vec<Mark> marks;
        for (DiagSpan& sc : g.secondaries)
            marks.push_back({s.blue, sc.label, sc.at.line, sc.at.col, sc.len, false, '-'});
        auto widen = [&](u32 at_line) {
            const char* f2;
            u32 l2;
            map_line(at_line, &f2, &l2);
            width = max(width, digits(l2));
        };
        for (DiagNote& n : g.notes) widen(n.at.line);
        for (const Mark& m : marks) widen(m.line + 1);
        if (width < 2) width = 2;
        u32 plen = g.has_span && !g.insert_after ? g.span_len : 0;
        if (marks.empty()) {
            append_snippet(out, at.line, at.col, plen, g.insert_after, sev, '^', g.label, width);
        } else {
            marks.push_back({sev, g.label, at.line, at.col, plen, g.insert_after, '^'});
            append_multi_snippet(out, std::move(marks), width);
        }
    }
    auto help = [&] {
        bool fixable = !g.fix.empty() && fix_prepare(g, g.loc, g.snippet && !g.in_library);
        if (!g.help.empty()) append_note_line(out, "help", s.cyan, fixable ? g.help + " (ftlc --fix)" : g.help, width);
        if (!g.fix.empty()) fix_commit(out, g, width);
    };
    if (!g.help_at) help();
    for (usize i = 0; i < g.notes.size(); ++i) {
        DiagNote& n = g.notes[i];
        bool code = g.snippet && n.at.line;
        if (n.kind == DiagNote::Listing) {
            StringView ln;
            const char* f;
            u32 shown;
            map_line(n.at.line, &f, &shown);
            if (code && source_line(n.at.line, &ln)) {
                gutter(out, width, std::to_string(shown));
                append_code(out, trim_right(ln));
            } else {
                gutter(out, width, "");
                out += n.text;
            }
            out += '\n';
        } else if (n.kind == DiagNote::Labeled && code) {
            append_snippet(out, n.at.line, n.at.col, n.len, false, s.blue, '-', n.text, width);
        } else {
            if (n.kind == DiagNote::Labeled) append_note_line(out, "note", s.blue, n.text2, width);
            else if (n.kind == DiagNote::TypeDiff) append_type_diff(out, n.text, n.text2, width);
            else append_note_line(out, "note", s.blue, n.text, width);
            if (code)
                append_snippet(out, n.at.line, n.at.col, n.len, false, s.blue, '-',
                               n.kind == DiagNote::Instantiation ? n.text2 : String(), width);
        }
        if (g.help_at == i + 1) help();
    }
    return out;
}

usize utf8_seq(StringView t, usize i) {
    u8 c = u8(t[i]);
    usize n = c >= 0xc2 && c <= 0xdf ? 2 : c >= 0xe0 && c <= 0xef ? 3 : c >= 0xf0 && c <= 0xf4 ? 4 : 0;
    if (!n || i + n > t.size()) return 0;
    u8 lo = c == 0xe0 ? 0xa0 : c == 0xf0 ? 0x90 : 0x80, hi = c == 0xed ? 0x9f : c == 0xf4 ? 0x8f : 0xbf;
    for (usize k = 1; k < n; ++k) {
        u8 x = u8(t[i + k]);
        if (x < (k == 1 ? lo : 0x80) || x > (k == 1 ? hi : 0xbf)) return 0;
    }
    return n;
}

void json_str(String& out, StringView t) {
    out += '"';
    for (usize i = 0; i < t.size(); ++i) {
        char c = t[i];
        if (u8(c) >= 0x80) {
            usize n = utf8_seq(t, i);
            if (!n) {
                out += "\\ufffd";
                continue;
            }
            out.append(t.data() + i, n);
            i += n - 1;
        } else if (c == '"' || c == '\\') out += '\\', out += c;
        else if (c == '\n') out += "\\n";
        else if (c == '\t') out += "\\t";
        else if (u8(c) < 0x20) {
            char b[8];
            std::snprintf(b, sizeof b, "\\u%04x", int(c));
            out += b;
        } else out += c;
    }
    out += '"';
}
void json_loc(String& out, SrcLoc at, bool presumed = true) {
    const char* file;
    u32 line;
    map_line(at.line, &file, &line, presumed);
    if (!at.line) return void(out += "\"file\":null,\"line\":0,\"col\":0");
    out += "\"file\":";
    json_str(out, file);
    out += ",\"line\":" + std::to_string(line) + ",\"col\":" + std::to_string(at.col);
}

String render_json(Diagnostic& g, SrcLoc head) {
    static const char* const note_kinds[] = {"note",        "type-diff",        "instantiation", "loaded-here",
                                             "plugin-expansion", "inside-library", "note",        "note"};
    static_assert(std::size(note_kinds) == DiagNote::Labeled + 1, "one name per DiagNote::Kind");
    bool applies = false;
    if (!g.fix.empty()) {
        String preview;
        fix_prepare(g, g.loc, g.snippet && !g.in_library);
        applies = fix_pending_ok() && !g.fix_suggest_only;
        fix_commit(preview, g, 80);
    }
    String out = "{\"kind\":\"";
    out += diag_kind_name(g.kind);
    out += g.severity == DiagSeverity::Error ? "\",\"severity\":\"error\"," : "\",\"severity\":\"warning\",";
    json_loc(out, head);
    out += ",\"message\":";
    json_str(out, g.message);
    if (g.explained_by) out += ",\"explained_by\":\"" + String(g.explained_by) + "\"";
    if (g.flag) out += ",\"flag\":\"-W" + String(g.flag) + "\"";
    if (!g.label.empty()) out += ",\"label\":", json_str(out, g.label);
    if (!g.help.empty()) out += ",\"help\":", json_str(out, g.help);
    out += ",\"notes\":[";
    bool first = true;
    auto note = [&](const char* kind, SrcLoc at, const String& text) {
        out += first ? "{\"kind\":\"" : ",{\"kind\":\"";
        first = false;
        out += kind;
        out += "\",";
        json_loc(out, at);
        out += ",\"message\":";
        json_str(out, text);
        out += '}';
    };
    for (const DiagSpan& sc : g.secondaries) note("note", sc.at, sc.label);
    for (const DiagNote& n : g.notes)
        note(
            note_kinds[n.kind], n.at,
            n.kind == DiagNote::TypeDiff ? "from '" + n.text + "' to '" + n.text2 + "'"
                : (n.kind == DiagNote::Listing || n.kind == DiagNote::Labeled) && !n.text2.empty() ? n.text2
                : n.text
        );
    out += "],\"fixits\":[";
    first = true;
    for (const FixEdit& fe : g.fix) {
        out += first ? "{" : ",{";
        first = false;
        if (fe.kind == FixEdit::Include) {
            out += "\"include\":";
            json_str(out, fe.text);
            out += applies ? ",\"applies\":true" : ",\"applies\":false";
        } else {
            static const char* const kinds[] = {"replace", "replace-token", "insert-after-token", "replace-span"};
            static_assert(std::size(kinds) == FixEdit::Include, "one name per edit kind (Include: above)");
            out += "\"edit\":\"";
            out += kinds[fe.kind];
            out += "\",";
            SrcLoc at = fe.kind == FixEdit::Span ? (g.has_span ? g.span_at : g.loc) : fe.at;
            u32 len = fe.kind == FixEdit::Span ? g.span_len : fe.len;
            StringView ln;
            bool token = fe.kind == FixEdit::Token || fe.kind == FixEdit::AfterToken || (fe.kind == FixEdit::Span && !len);
            if (token && at.col && source_line(at.line, &ln) && at.col <= ln.size()) {
                u32 n = token_len(ln, at.col - 1);
                if (fe.kind == FixEdit::AfterToken) at.col += n;
                else len = n;
            }
            json_loc(out, at, false);
            out += ",\"len\":" + std::to_string(len) + ",\"text\":";
            json_str(out, fe.text);
            out += applies ? ",\"applies\":true" : ",\"applies\":false";
        }
        out += '}';
    }
    out += "]}\n";
    return out;
}

}

void diag_driver_message(bool error, StringView text) {
    String out;
    if (diag_state().format == DiagFormat::Json) {
        out = error ? "{\"kind\":\"generic\",\"severity\":\"error\"," : "{\"kind\":\"generic\",\"severity\":\"warning\",";
        out += "\"file\":null,\"line\":0,\"col\":0,\"message\":";
        json_str(out, text);
        out += ",\"notes\":[],\"fixits\":[]}\n";
    } else out = String(error ? "ftlc: error: " : "ftlc: warning: ") + String(text) + "\n";
    std::fwrite(out.data(), 1, out.size(), stderr);
}
bool diag_json() { return diag_state().format == DiagFormat::Json; }

void diag_set_color(ColorMode m) {
    diag_state().mode = m;
    diag_state().color = -1;
}
bool diag_color() {
    DiagState& d = diag_state();
    if (d.color < 0) {
        if (d.mode == ColorMode::Always) d.color = 1;
        else if (d.mode == ColorMode::Never) d.color = 0;
        else {
            const char* force = std::getenv("FORCE_COLOR");
            const char* no = std::getenv("NO_COLOR");
            if (force && *force && std::strcmp(force, "0") != 0) d.color = 1;
            else if (no && *no) d.color = 0;
            else d.color = isatty(2) ? 1 : 0;
        }
    }
    return d.color == 1;
}

}

namespace Ftl {
String fmt_args(const char* fmt, InitList<FmtArg> args) {
    struct Out {
        String s;
        void put(const char* p, usize n) { s.append(p, n); }
    } out;
    fmt_emit(out, fmt, args.begin());
    return std::move(out.s);
}
}
