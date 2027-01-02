// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"

#include <cstdarg>
#include <cstdio>

namespace Ftl::Plugins::Toml {
using Ftl::Plugin::DK;
using Ftl::Plugin::DNode;
using Ftl::Plugin::Doc;
using Ftl::Plugin::FileIn;
using Ftl::Plugin::utf8_invalid;

constexpr u32 none = ~0u;

struct TNode {
    DNode v;
    u32 first = none, last = none, next = none;
    u32 count = 0;
    u32 parent = none;
    bool header = false;
    bool dotted = false;
    bool frozen = false;
    bool aot = false;
    u32 depth = 0;
};

struct Reader {
    const FileIn& in;
    Doc& d;
    StringView b;
    usize p = 0;
    Vec<TNode> t;
    bool failed = false;

    Reader(const FileIn& i, Doc& doc) : in(i), d(doc), b(i.bytes) {}

    __attribute__((format(printf, 3, 4))) bool err(usize at, const char* fmt, ...) {
        if (failed) return false;
        failed = true;
        char buf[512];
        va_list ap;
        va_start(ap, fmt);
        std::vsnprintf(buf, sizeof buf, fmt, ap);
        va_end(ap);
        in.error(static_cast<u32>(at), buf);
        return false;
    }
    bool at_end() const { return p >= b.size(); }
    char c() const { return p < b.size() ? b[p] : '\0'; }
    bool newline_at(usize q) const {
        return q < b.size() && (b[q] == '\n' || (b[q] == '\r' && q + 1 < b.size() && b[q + 1] == '\n'));
    }
    void skip_ws() {
        while (p < b.size() && (b[p] == ' ' || b[p] == '\t')) ++p;
    }
    bool skip_ws_comment() {
        skip_ws();
        if (c() != '#') return true;
        while (p < b.size() && !newline_at(p)) {
            u8 ch = static_cast<u8>(b[p]);
            if ((ch < 0x20 && ch != '\t') || ch == 0x7f) return err(p, "control character in a comment");
            ++p;
        }
        return true;
    }
    void skip_newline() {
        if (c() == '\r') ++p;
        if (c() == '\n') ++p;
    }
    bool skip_blank() {
        for (;;) {
            if (!skip_ws_comment()) return false;
            if (!newline_at(p)) return true;
            skip_newline();
        }
    }
    bool end_of_line(const char* what) {
        if (!skip_ws_comment()) return false;
        if (at_end()) return true;
        if (!newline_at(p)) {
            u8 ch = static_cast<u8>(b[p]);
            if (ch < 0x20 || ch == 0x7f) return err(p, "unexpected byte 0x%02X after %s (expected a newline)", ch, what);
            return err(p, "unexpected text after %s (expected a newline)", what);
        }
        skip_newline();
        return true;
    }

    static bool hexval(char ch, u32* v) {
        if (ch >= '0' && ch <= '9') *v = static_cast<u32>(ch - '0');
        else if (ch >= 'a' && ch <= 'f') *v = static_cast<u32>(ch - 'a' + 10);
        else if (ch >= 'A' && ch <= 'F') *v = static_cast<u32>(ch - 'A' + 10);
        else return false;
        return true;
    }
    bool string(u32* a, u32* n, bool* in_file, bool multi) {
        char q = b[p];
        usize start = p;
        bool ml = multi && b.substr(p, 3) == (q == '"' ? "\"\"\"" : "'''");
        p += ml ? 3 : 1;
        if (ml && newline_at(p)) skip_newline();
        usize s = p;
        bool copied = false;
        auto copy_upto = [&](usize e) {
            if (!copied) {
                copied = true;
                *a = static_cast<u32>(d.text.size());
                d.text.append(b.substr(s, e - s));
            }
        };
        for (;;) {
            if (at_end()) return err(start, "unterminated string");
            char ch = b[p];
            if (ch == q) {
                if (!ml) {
                    if (!copied) *a = static_cast<u32>(s), *n = static_cast<u32>(p - s), *in_file = true;
                    else *n = static_cast<u32>(d.text.size() - *a), *in_file = false;
                    ++p;
                    return true;
                }
                usize k = p;
                while (k < b.size() && b[k] == q) ++k;
                usize run = k - p;
                if (run >= 3) {
                    if (run > 5) return err(p, "too many quotes at the end of a multi-line string");
                    usize content_end = k - 3;
                    if (copied) d.text.append(b.substr(p, content_end - p));
                    if (!copied) *a = static_cast<u32>(s), *n = static_cast<u32>(content_end - s), *in_file = true;
                    else *n = static_cast<u32>(d.text.size() - *a), *in_file = false;
                    p = k;
                    return true;
                }
                if (copied) d.text.append(b.substr(p, run));
                p = k;
                continue;
            }
            if (newline_at(p)) {
                if (!ml) return err(p, "newline in a single-line string");
                usize e = p;
                skip_newline();
                if (copied) d.text.append(b.substr(e, p - e));
                continue;
            }
            u8 u = static_cast<u8>(ch);
            if ((u < 0x20 && ch != '\t') || u == 0x7f) return err(p, "control character in a string (escape it)");
            if (ch == '\\' && q == '"') {
                copy_upto(p);
                usize esc = p++;
                if (at_end()) return err(start, "unterminated string");
                char e = b[p++];
                switch (e) {
                    case 'b': d.text += '\b'; break;
                    case 't': d.text += '\t'; break;
                    case 'n': d.text += '\n'; break;
                    case 'f': d.text += '\f'; break;
                    case 'r': d.text += '\r'; break;
                    case '"': d.text += '"'; break;
                    case '\\': d.text += '\\'; break;
                    case 'u':
                    case 'U': {
                        int digits = e == 'u' ? 4 : 8;
                        u32 cp = 0;
                        for (int k = 0; k < digits; ++k) {
                            u32 v;
                            if (p >= b.size() || !hexval(b[p], &v))
                                return err(esc, "invalid \\%c escape (%d hex digits expected)", e, digits);
                            cp = cp * 16 + v;
                            ++p;
                        }
                        if ((cp >= 0xD800 && cp <= 0xDFFF) || cp > 0x10FFFF)
                            return err(esc, "\\%c escape is not a Unicode scalar value", e);
                        put_utf8(d.text, cp);
                        break;
                    }
                    default: {
                        if (!ml) return err(esc, "invalid escape sequence");
                        usize k = esc + 1;
                        while (k < b.size() && (b[k] == ' ' || b[k] == '\t')) ++k;
                        if (!newline_at(k)) return err(esc, "invalid escape sequence");
                        p = k;
                        while (c() == ' ' || c() == '\t' || newline_at(p)) ++p;
                    }
                }
                continue;
            }
            if (copied) d.text += ch;
            ++p;
        }
    }

    struct Key {
        u32 a, n, pos;
        bool in_file;
    };
    static bool bare_char(char ch) {
        return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '_'
            || ch == '-';
    }
    bool simple_key(Key* k) {
        k->pos = static_cast<u32>(p);
        if (c() == '"' || c() == '\'') return string(&k->a, &k->n, &k->in_file, false);
        usize s = p;
        while (p < b.size() && bare_char(b[p])) ++p;
        if (p == s) {
            if (at_end() || newline_at(p)) return err(p, "a key expected");
            return err(p, "unexpected character '%c' in a key", b[p] >= 0x20 && b[p] < 0x7f ? b[p] : '?');
        }
        k->a = static_cast<u32>(s), k->n = static_cast<u32>(p - s), k->in_file = true;
        return true;
    }
    bool dotted_key(Vec<Key>& keys) {
        keys.clear();
        for (;;) {
            Key k;
            if (!simple_key(&k)) return false;
            keys.push_back(k);
            skip_ws();
            if (c() != '.') return true;
            ++p;
            skip_ws();
        }
    }
    StringView key_text(const Key& k) const { return (k.in_file ? b : StringView(d.text)).substr(k.a, k.n); }
    StringView node_key(const TNode& n) const {
        return (n.v.in_file & DNode::key_in_file ? b : StringView(d.text)).substr(n.v.ka, n.v.kn);
    }
    // Tables with many keys: an open-addressing index of their children, by table and key.
    static constexpr u32 index_from = 32;
    Vec<u32> slots;
    usize used = 0;
    usize slot(u32 table, StringView name) const {
        usize h = std::hash<StringView>()(name) + table * 0x9E3779B97F4A7C15ULL;
        for (h &= slots.size() - 1;; h = (h + 1) & (slots.size() - 1)) {
            u32 k = slots[h];
            if (k == none || (t[k].parent == table && node_key(t[k]) == name)) return h;
        }
    }
    void index_child(u32 id) {
        if (2 * (used + 1) > slots.size()) {
            Vec<u32> old = std::move(slots);
            slots.assign(std::max<usize>(256, old.size() * 2), none);
            for (u32 k : old)
                if (k != none) slots[slot(t[k].parent, node_key(t[k]))] = k;
        }
        slots[slot(t[id].parent, node_key(t[id]))] = id;
        ++used;
    }
    u32 child(u32 table, StringView name) const {
        if (t[table].v.k == DK::Obj && t[table].count >= index_from) return slots[slot(table, name)];
        for (u32 k = t[table].first; k != none; k = t[k].next)
            if (node_key(t[k]) == name) return k;
        return none;
    }
    u32 add_child(u32 parent, const Key& k, DK kind, usize pos) {
        TNode n;
        n.v.k = kind;
        n.v.pos = static_cast<u32>(pos);
        n.v.ka = k.a, n.v.kn = k.n, n.v.kpos = k.pos;
        if (k.in_file) n.v.in_file |= DNode::key_in_file;
        n.depth = t[parent].depth + 1;
        u32 id = add(n);
        link(parent, id);
        return id;
    }
    u32 add(const TNode& n) {
        t.push_back(n);
        return static_cast<u32>(t.size() - 1);
    }
    void link(u32 parent, u32 id) {
        TNode& par = t[parent];
        if (par.last == none) par.first = id;
        else t[par.last].next = id;
        par.last = id;
        ++par.count;
        t[id].parent = parent;
        if (par.v.k != DK::Obj || par.count < index_from) return;
        if (par.count > index_from) return index_child(id);
        for (u32 k = par.first; k != none; k = t[k].next) index_child(k);
    }
    String shown(const Key& k) const {
        StringView s = key_text(k);
        return String(s.substr(0, 80));
    }
    String shown(const Vec<Key>& keys) const {
        String s;
        for (const Key& k : keys) s += (s.empty() ? "" : ".") + shown(k);
        return s;
    }
    bool descend(u32* table, const Vec<Key>& keys, usize upto, bool dotted) {
        for (usize i = 0; i < upto; ++i) {
            u32 ch = child(*table, key_text(keys[i]));
            if (ch == none) {
                ch = add_child(*table, keys[i], DK::Obj, keys[i].pos);
            } else if (t[ch].v.k == DK::Arr && t[ch].aot && !dotted) {
                ch = t[ch].last;
            } else if (t[ch].v.k != DK::Obj) {
                return err(keys[i].pos, "'%s' is already a value, not a table", shown(keys[i]).c_str());
            } else if (t[ch].frozen) {
                return err(keys[i].pos, "'%s' is an inline table (it cannot be extended)", shown(keys[i]).c_str());
            } else if (dotted && t[ch].header) {
                return err(
                    keys[i].pos, "table '%s' is defined by a header (dotted keys cannot extend it)",
                    shown(keys[i]).c_str()
                );
            }
            t[ch].dotted |= dotted;
            *table = ch;
        }
        return true;
    }

    static bool digit(char ch) { return ch >= '0' && ch <= '9'; }
    static bool is_date(StringView s) {
        return s.size() >= 10 && digit(s[0]) && digit(s[1]) && digit(s[2]) && digit(s[3]) && s[4] == '-';
    }
    static bool is_time(StringView s) { return s.size() >= 8 && digit(s[0]) && digit(s[1]) && s[2] == ':'; }
    static bool two(StringView s, usize i, int lo, int hi) {
        if (i + 2 > s.size() || !digit(s[i]) || !digit(s[i + 1])) return false;
        int v = (s[i] - '0') * 10 + (s[i + 1] - '0');
        return v >= lo && v <= hi;
    }
    static bool datetime(StringView s) {
        usize i = 0;
        bool date = is_date(s);
        if (date) {
            if (!two(s, 5, 1, 12) || s[7] != '-' || !two(s, 8, 1, 31))
                return false;
            int y = (s[0] - '0') * 1000 + (s[1] - '0') * 100 + (s[2] - '0') * 10 + (s[3] - '0');
            int m = (s[5] - '0') * 10 + (s[6] - '0'), day = (s[8] - '0') * 10 + (s[9] - '0');
            bool leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
            int days = m == 2 ? (leap ? 29 : 28) : m == 4 || m == 6 || m == 9 || m == 11 ? 30 : 31;
            if (day > days) return false;
            if (s.size() == 10) return true;
            if (s[10] != 'T' && s[10] != 't' && s[10] != ' ') return false;
            i = 11;
        }
        if (!two(s, i, 0, 23) || i + 8 > s.size() || s[i + 2] != ':' || !two(s, i + 3, 0, 59) || s[i + 5] != ':'
            || !two(s, i + 6, 0, 60))
            return false;
        i += 8;
        if (i < s.size() && s[i] == '.') {
            usize f = ++i;
            while (i < s.size() && digit(s[i])) ++i;
            if (i == f) return false;
        }
        if (i == s.size()) return true;
        if (!date) return false;
        if (s[i] == 'Z' || s[i] == 'z') return i + 1 == s.size();
        return (s[i] == '+' || s[i] == '-') && s.size() == i + 6 && two(s, i + 1, 0, 23) && s[i + 3] == ':'
            && two(s, i + 4, 0, 59);
    }
    static bool ctrl(char ch) { return static_cast<u8>(ch) < 0x20 || ch == 0x7f; }
    bool scalar(DNode& v) {
        usize s = p;
        while (p < b.size() && b[p] != ' ' && b[p] != '\t' && b[p] != ',' && b[p] != ']' && b[p] != '}' && b[p] != '#'
               && !ctrl(b[p]))
            ++p;
        if (p - s == 10 && is_date(b.substr(s, 10)) && p + 3 < b.size() && b[p] == ' ' && digit(b[p + 1])
            && digit(b[p + 2]) && b[p + 3] == ':') {
            ++p;
            while (p < b.size() && b[p] != ' ' && b[p] != '\t' && b[p] != ',' && b[p] != ']' && b[p] != '}'
                   && b[p] != '#' && !ctrl(b[p]))
                ++p;
        }
        StringView tok = b.substr(s, p - s);
        v.pos = static_cast<u32>(s);
        v.len = static_cast<u32>(p - s);
        if (tok.empty()) {
            if (at_end() || newline_at(s)) return err(s, "a value expected");
            return err(s, "unexpected character '%c', expected a value", b[s] >= 0x20 && b[s] < 0x7f ? b[s] : '?');
        }
        if (tok == "true" || tok == "false") {
            v.k = DK::Bool;
            v.b = tok == "true";
            return true;
        }
        if (is_date(tok) || is_time(tok)) {
            if (!datetime(tok)) return err(s, "invalid date-time '%.*s'", static_cast<int>(tok.size()), tok.data());
            v.k = DK::Str;
            v.a = v.pos, v.n = v.len;
            v.in_file = DNode::text_in_file;
            return true;
        }
        Ftl::Plugin::NumberRules rules;
        rules.plus = rules.underscores = rules.radix = rules.inf_nan = true;
        rules.leading_zeros = false;
        Ftl::Plugin::Number num = Ftl::Plugin::scan_number(tok, rules);
        using E = Ftl::Plugin::NumberError;
        if (num.error == E::SignedRadix)
            return err(s, "a sign is not allowed on a hexadecimal, octal or binary integer");
        bool radix = tok.size() > 2 && tok[0] == '0' && (tok[1] == 'x' || tok[1] == 'o' || tok[1] == 'b');
        if (num.error != E::None || num.len != tok.size())
            return err(s, "invalid %s '%.*s'", radix ? "integer" : "number", static_cast<int>(tok.size()), tok.data());
        if (!num.is_float) {
            if (num.over || (num.neg ? num.mag > 0x8000000000000000ULL : num.mag > 0x7fffffffffffffffULL))
                return err(s, "integer out of the 64-bit range");
            v.k = DK::Int;
            v.i = num.neg ? (num.mag == 0x8000000000000000ULL ? INT64_MIN : -static_cast<i64>(num.mag))
                          : static_cast<i64>(num.mag);
            return true;
        }
        v.k = DK::Float;
        v.a = static_cast<u32>(d.text.size());
        for (char ch : tok)
            if (ch != '_' && ch != '+') d.text += ch;
        v.n = static_cast<u32>(d.text.size() - v.a);
        return true;
    }
    bool value(u32* out, int depth) {
        if (depth > 256) return err(p, "nesting deeper than 256");
        TNode n;
        n.v.pos = static_cast<u32>(p);
        char ch = c();
        if (ch == '"' || ch == '\'') {
            u32 a = 0, len = 0;
            bool in_file = false;
            if (!string(&a, &len, &in_file, true)) return false;
            n.v.k = DK::Str;
            n.v.a = a, n.v.n = len;
            n.v.in_file = in_file ? DNode::text_in_file : 0;
            n.v.len = static_cast<u32>(p) - n.v.pos;
            *out = add(n);
            return true;
        }
        if (ch == '[') {
            ++p;
            n.v.k = DK::Arr;
            n.frozen = true;
            u32 id = add(n);
            for (;;) {
                if (!skip_blank()) return false;
                if (c() == ']') {
                    ++p;
                    break;
                }
                u32 el;
                if (!value(&el, depth + 1)) return false;
                link(id, el);
                if (!skip_blank()) return false;
                if (c() == ',') {
                    ++p;
                    continue;
                }
                if (c() == ']') {
                    ++p;
                    break;
                }
                return err(p, "expected ',' or ']'");
            }
            t[id].v.len = static_cast<u32>(p) - t[id].v.pos;
            *out = id;
            return true;
        }
        if (ch == '{') {
            ++p;
            n.v.k = DK::Obj;
            n.depth = static_cast<u32>(depth) + 1;
            u32 id = add(n);
            skip_ws();
            if (c() == '}') {
                ++p;
            } else {
                for (;;) {
                    skip_ws();
                    if (!key_value(id)) return false;
                    skip_ws();
                    if (c() == ',') {
                        usize comma = p++;
                        skip_ws();
                        if (c() == '}') return err(comma, "a trailing comma is not allowed in an inline table");
                        continue;
                    }
                    if (c() == '}') {
                        ++p;
                        break;
                    }
                    return err(p, "expected ',' or '}' (an inline table is on one line, without a trailing comma)");
                }
            }
            freeze(id);
            t[id].v.len = static_cast<u32>(p) - t[id].v.pos;
            *out = id;
            return true;
        }
        if (!scalar(n.v)) return false;
        *out = add(n);
        return true;
    }
    void freeze(u32 id) {
        t[id].frozen = true;
        for (u32 k = t[id].first; k != none; k = t[k].next)
            if (t[k].v.k == DK::Obj) freeze(k);
    }
    bool key_value(u32 table) {
        Vec<Key> keys;
        if (!dotted_key(keys)) return false;
        if (!descend(&table, keys, keys.size() - 1, true)) return false;
        const Key& last = keys.back();
        if (u32 prev = child(table, key_text(last)); prev != none)
            return err(last.pos, "duplicate key '%s'", shown(last).c_str());
        skip_ws();
        if (c() != '=') return err(p, "expected '=' after the key");
        ++p;
        skip_ws();
        u32 v;
        if (!value(&v, static_cast<int>(t[table].depth))) return false;
        TNode& n = t[v];
        n.v.ka = last.a, n.v.kn = last.n, n.v.kpos = last.pos;
        if (last.in_file) n.v.in_file |= DNode::key_in_file;
        link(table, v);
        return true;
    }
    bool header(u32* current) {
        usize start = p;
        bool aot = b.substr(p, 2) == "[[";
        p += aot ? 2 : 1;
        skip_ws();
        Vec<Key> keys;
        if (!dotted_key(keys)) return false;
        if (aot ? b.substr(p, 2) != "]]" : c() != ']') return err(p, "expected '%s'", aot ? "]]" : "]");
        p += aot ? 2 : 1;
        u32 table = 0;
        if (!descend(&table, keys, keys.size() - 1, false)) return false;
        const Key& last = keys.back();
        u32 ch = child(table, key_text(last));
        if (aot) {
            if (ch == none) {
                ch = add_child(table, last, DK::Arr, start);
                t[ch].aot = true;
            } else if (!(t[ch].v.k == DK::Arr && t[ch].aot)) {
                return err(last.pos, "'%s' is already defined (not an array of tables)", shown(keys).c_str());
            }
            TNode el;
            el.v.k = DK::Obj;
            el.v.pos = static_cast<u32>(start);
            el.header = true;
            el.depth = t[ch].depth + 1;
            u32 id = add(el);
            link(ch, id);
            *current = id;
        } else {
            if (ch == none) {
                ch = add_child(table, last, DK::Obj, start);
            } else if (t[ch].v.k != DK::Obj) {
                return err(last.pos, "'%s' is already defined (not a table)", shown(keys).c_str());
            } else if (t[ch].header || t[ch].dotted || t[ch].frozen) {
                return err(last.pos, "table '%s' is defined twice", shown(keys).c_str());
            } else {
                t[ch].v.pos = static_cast<u32>(start);
            }
            t[ch].header = true;
            *current = ch;
        }
        if (t[*current].depth > 256) return err(start, "nesting deeper than 256");
        return end_of_line("a table header");
    }
    bool document() {
        TNode root;
        root.v.k = DK::Obj;
        add(root);
        u32 current = 0;
        for (;;) {
            if (!skip_blank()) return false;
            if (at_end()) return true;
            if (c() == '[') {
                if (!header(&current)) return false;
            } else {
                if (!key_value(current)) return false;
                if (!end_of_line("a value")) return false;
            }
        }
    }
    u32 emit(u32 id) {
        const TNode& n = t[id];
        DNode v = n.v;
        if (v.k == DK::Obj || v.k == DK::Arr) {
            Vec<u32> mine;
            mine.reserve(n.count);
            for (u32 k = n.first; k != none; k = t[k].next) mine.push_back(emit(k));
            v.a = static_cast<u32>(d.kids.size());
            v.n = static_cast<u32>(mine.size());
            d.kids.insert(d.kids.end(), mine.begin(), mine.end());
        }
        d.nodes.push_back(v);
        return static_cast<u32>(d.nodes.size() - 1);
    }
};

void parse(const FileIn& in, Doc& d) {
    Reader r(in, d);
    const u8* ub = reinterpret_cast<const u8*>(in.bytes.data());
    usize bad = utf8_invalid(ub, ub + in.bytes.size());
    if (bad < in.bytes.size()) return in.error(static_cast<u32>(bad), "invalid UTF-8");
    if (in.bytes.starts_with("\xEF\xBB\xBF")) r.p = 3;
    r.t.reserve(in.bytes.size() / 16 + 16);
    if (!r.document()) return;
    d.nodes.reserve(r.t.size());
    d.root = r.emit(0);
}

}

FTLC_PLUGIN({.name = "toml", .loaders = {".toml"}, .load = Ftl::Plugins::Toml::parse});
