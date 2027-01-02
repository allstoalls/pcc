// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Parser {
static constexpr auto char_kinds = [] {
    struct {
        u8 of[256] = {};
    } t;
    for (int c = 0; c < 256; ++c) {
        bool start = u8((c | 32) - 'a') < 26 && c < 128 || c == '_' || c == '$';
        t.of[c] = start ? 3 : u8(c - '0') < 10 ? 1 : c == '\\' || c >= 128 ? 4 : 0;
    }
    for (int c : {'k', 'u', 'r', 'i'}) t.of[c] |= 8;
    return t;
}();
struct Skim {
    const char *p, *end, *start;
    const char* last;
    bool line = false;
    bool ok = true;
    bool no_conditional = false;
    int depth = 0;
    Skim(Str text, int from) : p(text.p + from), end(text.p + text.n), start(text.p), last(p) { space(); }
    int result() { return ok ? int(last - start) : -1; }
    bool fail() {
        ok = false;
        p = end;
        return false;
    }
    Str seen;
    static bool is_start(char c) { return char_kinds.of[u8(c)] & 2; }
    static bool is_part(char c) { return char_kinds.of[u8(c)] & 1; }
    char at(int i = 0) {
        return p[i];
    }
    INLINE void space() {
        line = false;
        if (u8(*p) <= ' ' || *p == '/') spaces();
    }
    void spaces() {
        if (*p == ' ' && u8(at(1)) > ' ' && p[1] != '/') return void(p++);
        skip_spaces();
    }
    SLOW void skip_spaces() {
#if FTL_LAZY
        auto from = p;
        Defer d([&] {
            if (ok && Strings::contains(Str(from, int(p - from)), "@ts-")) fail();
        });
#endif
        for (line = false; p < end; ++p) {
            if (*p == '\n' || *p == '\r') {
                line = true;
#ifdef __AVX2__
                while (end - p > 16)
                    if (auto blanks = bytes_equal(reinterpret_cast<const u8*>(p + 1), ' '); true) {
                        int n = __builtin_ctz(~blanks);
                        p += n;
                        if (n < 16) break;
                    }
#endif
            } else if (*p != ' ' && *p != '\t') {
                if (*p != '/') return;
                if (at(1) == '/') {
                    auto to = static_cast<const char*>(memchr(p, '\n', usize(end - p)));
                    p = (to ? to : end) - 1;
                } else if (at(1) == '*') {
                    auto from = p;
                    for (p += 2;; ++p) {
                        p = static_cast<const char*>(memchr(p, '/', usize(end - p)));
                        if (!p) return void(fail());
                        if (p[-1] == '*' && p > from + 2) break;
                    }
                    line = line || memchr(from, '\n', usize(p - from));
                } else return;
            }
        }
    }
    void take(int n) {
        last = p += n;
        space();
    }
    bool is(char c) { return at() == c; }
    bool eat(char c) { return is(c) ? (take(1), true) : false; }
    bool need(char c) { return eat(c) || fail(); }
    static bool has_odd_lines(Str text) {
        auto any = [&](char c, auto test) {
            auto end = text.p + text.n;
            for (auto p = text.p; (p = static_cast<const char*>(memchr(p, c, usize(end - p)))); ++p)
                if (test(p)) return true;
            return false;
        };
        return any('\r', [](const char* p) { return p[1] != '\n'; })
            || any('\xE2', [](const char* p) { return p[1] == '\x80' && (p[2] == '\xA8' || p[2] == '\xA9'); });
    }
    Str word() {
        if (seen.p == p) return seen;
        auto q = is_start(at()) ? Scanner::name_chars_end(p, end) : p;
        if (char_kinds.of[u8(*q)] & 4) return fail(), Str();
        return seen = Str(p, int(q - p));
    }
    INLINE bool at(Str w) { return is(w.p[0]) && word() == w; }
    INLINE bool eat(Str w) { return at(w) ? (take(w.n), true) : false; }
    char after(Str w) {
        auto here = *this;
        here.take(w.n);
        return here.ok && !here.line ? here.at() : 0;
    }
    static bool reserved(Str w) {
        auto k = Scanner::lookup_keyword(w);
        return k >= KindFirstReservedWord && k <= KindLastReservedWord || k == KindAwaitKeyword
            || k == KindYieldKeyword;
    }
    bool name() {
        auto w = word();
        if (!w.n || reserved(w)) return fail();
        take(w.n);
        return true;
    }
    bool any_name() {
        auto w = word();
        if (!w.n) return fail();
        take(w.n);
        return true;
    }
    bool string() {
        char quote = at();
        for (auto q = p + 1;; q += 2) {
            q = Scanner::plain_text_end(q, end, quote);
            if (q < end && *q == quote) return take(int(q - p) + 1), true;
            if (end - q < 2 || *q != '\\' || !q[1] || !strchr("nrt\\'\"`/", q[1])) return fail();
        }
    }
    bool number() {
        int n = 0;
        while (u8(at(n) - '0') < 10) n++;
        if (!n || n > 1 && is('0')) return fail();
        if (at(n) == '.')
            for (n++; u8(at(n) - '0') < 10;) n++;
        if (is_part(at(n)) || at(n) == '.' || u8(at(n)) >= 128) return fail();
        take(n);
        return true;
    }
    bool dotted() {
        auto w = word();
        return w.n && !reserved(w) ? dotted_rest(w) : fail();
    }
    bool dotted_rest(Str first) {
        take(first.n);
        while (is('.')) {
            take(1);
            if (line || !any_name()) return fail();
        }
        return true;
    }
    bool type_arguments() {
        if (line || !is('<')) return ok;
        take(1);
        do type();
        while (eat(',') && !is('>'));
        return need('>');
    }
    bool type_parameters() {
        if (!eat('<')) return ok;
        do {
            for (auto w = word(); (w == "const" || w == "in" || w == "out") && is_start(after(w)); w = word())
                take(w.n);
            if (is_modifier_kind(Scanner::lookup_keyword(word())) || !name()) return fail();
            if (eat("extends")) type();
            if (eat('=')) type();
        } while (eat(',') && !is('>'));
        return need('>');
    }
    bool pattern() {
        char close = is('{') ? '}' : ']';
        take(1);
        while (ok && !is(close)) {
            if (is('.')) {
                if (at(1) != '.' || at(2) != '.') return fail();
                take(3);
                name();
            } else if (close == '}') {
                if (name() && eat(':')) is('{') || is('[') ? pattern() : name();
            } else is('{') || is('[') ? pattern() : name();
            if (!is(close) && !eat(',')) return fail();
        }
        return need(close);
    }
    bool parameters() {
        if (!need('(')) return false;
        while (ok && !is(')')) {
            bool is_rest = is('.');
            if (is_rest) {
                if (at(1) != '.' || at(2) != '.') return fail();
                take(3);
            }
            if (is('{') || is('[')) pattern();
            else if (!eat("this")) name();
            else if (is_rest || is('?')) return fail();
            eat('?');
            if (eat(':')) type();
            if (!is(')') && !eat(',')) return fail();
        }
        return need(')');
    }
    bool return_type() {
        if (auto w = word(); w.n && !strchr(";,)|<>[", at(w.n)) && w != "asserts" && after(w) == 'i') {
            auto saved = *this;
            take(w.n);
            if (word() == "is" && !line && (w == "this" || !reserved(w))) return take(2), type();
            *this = saved;
        }
        return type();
    }
    bool signature() { return type_parameters() && parameters() && (!eat(':') || return_type()); }
    bool is_function_type() {
        auto here = *this;
        here.take(1);
        if (here.is(')') || here.is('.')) return true;
        auto w = here.word();
        if (!w.n) return false;
        here.take(w.n);
        char c = here.at();
        if (c == ':' || c == ',' || c == '?' || c == '=') return true;
        if (c != ')') return false;
        here.take(1);
        return here.is('=') && here.at(1) == '>';
    }
    bool function_type() {
        if (!type_parameters() || !parameters() || !is('=') || at(1) != '>') return fail();
        take(2);
        return return_type();
    }
    bool type() {
        if (++depth > 100) return fail();
        type_here();
        --depth;
        return ok;
    }
    bool type_here() {
        char c = at();
        if (c == '<' || c == '(' && is_function_type()) return function_type();
        if (c == 'n' && at("new") || c == 'a' && at("abstract") && after(word()) == 'n') {
            eat("abstract");
            return eat("new") ? function_type() : fail();
        }
        union_type();
        if (line || !at("extends")) return ok;
        if (no_conditional) return fail();
        take(7);
        no_conditional = true;
        type();
        no_conditional = false;
        return need('?') && type() && need(':') && type();
    }
    bool union_type() {
        if (is('|') || is('&')) take(1);
        do operand();
        while (ok && (eat('|') || eat('&')));
        return ok;
    }
    bool operand() {
        if (char_kinds.of[u8(at())] & 8) {
            while (eat("keyof") || eat("unique") || eat("readonly")) {}
            if (eat("infer")) return name() && (!at("extends") || fail());
        }
        is_start(at()) ? named_type() : primary();
        while (ok && !line && is('[')) {
            take(1);
            if (!is(']')) type();
            need(']');
        }
        return ok && !is('!');
    }
    bool primary() {
        char c = at();
        if (c == '"' || c == '\'') return string();
        if (c == '`') return template_type();
        if (c == '{') return is_mapped() ? mapped_type() : members(false);
        if (c == '[') return tuple();
        if (c == '(') {
            take(1);
            return type() && need(')') && (!is('=') || at(1) != '>' || fail());
        }
        if (c == '-') return take(1), number();
        if (u8(c - '0') < 10) return number();
        return fail();
    }
    bool named_type() {
        auto w = word();
        switch (Scanner::lookup_keyword(w)) {
            case KindUnknown: return ok && dotted_rest(w) && type_arguments();
            case KindVoidKeyword: case KindNullKeyword: case KindTrueKeyword:
            case KindFalseKeyword: take(w.n); return !is('.') && !is('<') || fail();
            case KindAnyKeyword: case KindUnknownKeyword: case KindStringKeyword: case KindNumberKeyword:
            case KindBigIntKeyword: case KindSymbolKeyword: case KindBooleanKeyword: case KindObjectKeyword:
            case KindUndefinedKeyword: case KindNeverKeyword:
            case KindIntrinsicKeyword: take(w.n); return !is('.') && (line || !is('<')) || fail();
            case KindThisKeyword: take(w.n); return line || word() != "is" || fail();
            case KindTypeOfKeyword: take(w.n); return dotted() && type_arguments();
            case KindAssertsKeyword:
                if (is_start(after(w))) {
                    take(w.n);
                    return (eat("this") || name()) && (line || !eat("is") || type());
                }
                break;
        }
        return dotted() && type_arguments();
    }
    bool template_type() {
        for (p++;; ++p) {
            if (p >= end || *p == '\\') return fail();
            if (*p == '`') return take(1), true;
            if (*p == '$' && at(1) == '{') {
                take(2);
                if (!type() || !is('}')) return fail();
            }
        }
    }
    bool tuple() {
        take(1);
        while (ok && !is(']')) {
            if (is('.')) {
                if (at(1) != '.' || at(2) != '.') return fail();
                take(3);
            }
            auto w = word();
            auto here = *this;
            if (w.n) here.take(w.n);
            if (w.n && (here.is(':') || here.is('?') && (here.take(1), here.is(':')))) {
                *this = here;
                take(1);
            }
            type();
            if (!line) eat('?');
            if (!is(']') && !eat(',')) return fail();
        }
        return need(']');
    }
    bool is_mapped() {
        auto here = *this;
        here.take(1);
        if (here.is('+') || here.is('-')) return true;
        here.eat("readonly");
        if (!here.eat('[')) return false;
        here.take(here.word().n);
        return here.word() == "in";
    }
    bool mapped_type() {
        take(1);
        if (is('+') || is('-')) {
            take(1);
            if (word() != "readonly") return fail();
        }
        eat("readonly");
        if (!need('[') || !name() || !eat("in") || !type()) return fail();
        if (eat("as")) type();
        need(']');
        if (is('+') || is('-')) {
            take(1);
            if (!is('?')) return fail();
        }
        eat('?');
        if (!need(':') || !type()) return false;
        eat(';');
        return need('}');
    }
    bool members(bool of_class) {
        if (++depth > 100 || !need('{')) return fail();
        while (ok && !is('}')) {
            if (of_class && eat(';')) continue;
            if (!member(of_class)) return false;
            if (!eat(';') && !(!of_class && eat(',')) && !line && !is('}')) return fail();
        }
        --depth;
        return need('}');
    }
    bool member(bool of_class) {
        bool is_accessor = false;
        if (is('(') || is('<')) return !of_class && signature() || fail();
        auto w = word();
        for (; w.n && !strchr(":?(<;", at(w.n)); w = word()) {
            bool accessor = w == "get" || w == "set";
            if (!accessor && w != "readonly"
                && !(of_class
                     && (w == "static" || w == "private" || w == "protected" || w == "public" || w == "abstract"
                         || w == "override" || w == "declare")))
                break;
            char next = after(w);
            if (accessor || w == "static") {
                auto here = *this;
                here.take(w.n);
                if (here.line && (is_part(here.at()) || !strchr(":?(<;,}!=", here.at()))) return fail();
            }
            if (!is_part(next) && next != '[' && next != '"' && next != '\'' && next != '#') break;
            take(w.n);
            if ((is_accessor = accessor)) break;
        }
        w = word();
        if (w.n) {
            take(w.n);
            if (w == "constructor" && of_class) return parameters() && !is(':') && !is('{') || fail();
        } else if (is('"') || is('\'')) string();
        else if (is('#') && of_class) {
            ++p;
            any_name();
        } else if (eat('[')) {
            if (is('"') || is('\'')) string();
            else if (auto w = word(); dotted() && last == w.p + w.n && eat(':'))
                return type() && need(']') && need(':') && type();
            need(']');
        } else number();
        if (is_accessor) return is('(') && parameters() && (!eat(':') || type()) && !is('{') || fail();
        if (is('?') || of_class && is('!')) take(1);
        if (is('(') || is('<')) return signature() && !is('{') || fail();
        if (eat(':')) return type() && !is('=') || fail();
        if (of_class && eat('=')) {
            if (is('"') || is('\'')) return string();
            if (eat("true") || eat("false")) return true;
            eat('-');
            return number();
        }
        return ok;
    }
    bool ends() { return !is('{') && !is('=') && (is(';') || is('}') || line || p >= end) || fail(); }
    bool heritage(bool of_class) {
        if (eat("extends")) do
                dotted() && type_arguments();
            while (!of_class && eat(','));
        if (of_class && eat("implements")) do
                dotted() && type_arguments();
            while (eat(','));
        return ok;
    }
};

}
