// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include "plugin/load.h"
#include "plugin/plugin.h"

#include <cstdarg>
#include <cstdio>

namespace Ftl::Plugins::Json {
using Ftl::Plugin::DK;
using Ftl::Plugin::DNode;
using Ftl::Plugin::Doc;
using Ftl::Plugin::FileIn;
using Ftl::Plugin::utf8_invalid;

struct Reader {
    const FileIn& in;
    Doc& d;
    const u8* jb = nullptr;
    const u8* jp = nullptr;
    const u8* je = nullptr;
    u32 str_bad = 0;
    bool failed = false;

    Reader(const FileIn& i, Doc& doc) : in(i), d(doc) {}
    u32 off_of(const u8* p) const { return static_cast<u32>(p - jb); }
    __attribute__((format(printf, 3, 4))) void err(u32 at, const char* fmt, ...) {
        if (failed) return;
        failed = true;
        char buf[512];
        va_list ap;
        va_start(ap, fmt);
        std::vsnprintf(buf, sizeof buf, fmt, ap);
        va_end(ap);
        in.error(at, buf);
        jp = je;
    }
    void skip_ws() {
        while (jp < je && (*jp == ' ' || *jp == '\n' || *jp == '\t' || *jp == '\r')) ++jp;
    }
    void unexpected(const char* what) {
        if (jp >= je) return err(off_of(jp), "unexpected end of file, expected %s", what);
        if (*jp == '\'') return err(off_of(jp), "single-quoted strings are not JSON; use \"...\"");
        if (*jp == '/') return err(off_of(jp), "comments are not JSON");
        if (*jp < 0x20 || *jp >= 0x7f) return err(off_of(jp), "unexpected byte 0x%02X, expected %s", *jp, what);
        err(off_of(jp), "unexpected character '%c', expected %s", *jp, what);
    }
    u32 hex4(const u8* p) {
        u32 v = 0;
        for (int k = 0; k < 4; ++k) {
            u8 c = p + k < je ? p[k] : 0;
            u32 dg = c >= '0' && c <= '9' ? c - '0'
                : c >= 'a' && c <= 'f'    ? c - 'a' + 10
                : c >= 'A' && c <= 'F'    ? c - 'A' + 10
                                          : 99;
            if (dg == 99) {
                err(off_of(p + k), "invalid \\u escape (4 hex digits expected)");
                return 0;
            }
            v = v * 16 + dg;
        }
        return v;
    }
    bool json_string(u32* a, u32* n, bool* in_file) {
        ++jp;
        String& text = d.text;
        const u8* start = jp;
        bool copied = false;
        for (;;) {
            const u8* s = jp;
            while (jp < je && *jp != '"' && *jp != '\\' && *jp >= 0x20) ++jp;
            if (jp > s) {
                usize bad = utf8_invalid(s, jp);
                if (bad < static_cast<usize>(jp - s) && !str_bad) str_bad = off_of(s + bad) + 1;
                if (copied) text.append(reinterpret_cast<const char*>(s), static_cast<usize>(jp - s));
            }
            if (jp >= je) return err(off_of(jp), "unterminated string"), false;
            if (*jp == '"') {
                if (!copied) {
                    *a = off_of(start);
                    *n = static_cast<u32>(jp - start);
                    *in_file = true;
                    ++jp;
                    return true;
                }
                ++jp;
                break;
            }
            if (*jp < 0x20) return err(off_of(jp), "control character in a string (escape it)"), false;
            if (!copied) {
                copied = true;
                *a = static_cast<u32>(text.size());
                text.append(reinterpret_cast<const char*>(start), static_cast<usize>(jp - start));
            }
            const u8* esc = jp++;
            if (jp >= je) return err(off_of(esc), "unterminated string"), false;
            switch (*jp++) {
                case '"': text += '"'; break;
                case '\\': text += '\\'; break;
                case '/': text += '/'; break;
                case 'b': text += '\b'; break;
                case 'f': text += '\f'; break;
                case 'n': text += '\n'; break;
                case 'r': text += '\r'; break;
                case 't': text += '\t'; break;
                case 'u': {
                    u32 cp = hex4(jp);
                    if (failed) return false;
                    jp += 4;
                    if (cp >= 0xD800 && cp <= 0xDBFF) {
                        if (!(jp + 1 < je && jp[0] == '\\' && jp[1] == 'u'))
                            return err(off_of(esc), "lone surrogate \\u%04X", cp), false;
                        u32 lo = hex4(jp + 2);
                        if (failed) return false;
                        if (lo < 0xDC00 || lo > 0xDFFF) return err(off_of(esc), "lone surrogate \\u%04X", cp), false;
                        jp += 6;
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                    } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
                        return err(off_of(esc), "lone surrogate \\u%04X", cp), false;
                    }
                    put_utf8(text, cp);
                    break;
                }
                default: return err(off_of(esc), "invalid escape sequence"), false;
            }
        }
        *n = static_cast<u32>(text.size() - *a);
        *in_file = false;
        return true;
    }
    void json_number(DNode& v) {
        const u8* s = jp;
        Ftl::Plugin::NumberRules rules;
        rules.leading_zeros = false;
        Ftl::Plugin::Number num = Ftl::Plugin::scan_number(
            StringView(reinterpret_cast<const char*>(jp), static_cast<usize>(je - jp)), rules
        );
        jp += num.len;
        using E = Ftl::Plugin::NumberError;
        switch (num.error) {
            case E::None: break;
            case E::LeadingZero: return err(off_of(s), "leading zeros are not allowed in JSON numbers");
            case E::Fraction: return err(off_of(s), "invalid number (digits expected after '.')");
            case E::Exponent: return err(off_of(s), "invalid number (exponent digits expected)");
            default: return err(off_of(s), "invalid number");
        }
        bool is_float = num.is_float || (num.neg && num.mag == 0), over = num.over, neg = num.neg;
        u64 mag = num.mag;
        if (jp < je && ((*jp >= 'a' && *jp <= 'z') || (*jp >= 'A' && *jp <= 'Z') || *jp == '.'))
            return err(off_of(s), "invalid number");
        if (is_float) {
            v.k = DK::Float;
            v.a = off_of(s);
            v.n = static_cast<u32>(jp - s);
            v.in_file = DNode::text_in_file;
            return;
        }
        if (over || (neg && mag > 0x8000000000000000ULL)) return err(off_of(s), "integer out of the 64-bit range");
        if (neg) {
            v.k = DK::Int;
            v.i = mag == 0x8000000000000000ULL ? INT64_MIN : -static_cast<i64>(mag);
        } else if (mag > 0x7fffffffffffffffULL) {
            v.k = DK::UInt;
            v.u = mag;
        } else {
            v.k = DK::Int;
            v.i = static_cast<i64>(mag);
        }
    }
    bool word(const char* w) {
        usize n = std::strlen(w);
        if (static_cast<usize>(je - jp) < n || std::memcmp(jp, w, n) != 0) return false;
        const u8* q = jp + n;
        if (q < je && ((*q >= 'a' && *q <= 'z') || (*q >= 'A' && *q <= 'Z') || (*q >= '0' && *q <= '9') || *q == '_'))
            return false;
        jp = q;
        return true;
    }
    u32 json_value(int depth) {
        skip_ws();
        Vec<DNode>& nodes = d.nodes;
        u32 id = static_cast<u32>(nodes.size());
        nodes.emplace_back();
        if (failed) return id;
        if (depth > 256) return err(off_of(jp), "nesting deeper than 256"), id;
        nodes[id].pos = off_of(jp);
        if (jp >= je) return unexpected("a value"), id;
        u8 c = *jp;
        if (c == '{' || c == '[') {
            bool obj = c == '{';
            nodes[id].k = obj ? DK::Obj : DK::Arr;
            ++jp;
            Vec<u32> mine;
            for (;;) {
                skip_ws();
                if (failed) return id;
                if (mine.empty() && jp < je && *jp == (obj ? '}' : ']')) {
                    ++jp;
                    break;
                }
                u32 ka = 0, kn = 0, kpos = 0;
                bool kfile = false;
                if (obj) {
                    if (jp >= je || *jp != '"')
                        return unexpected(mine.empty() ? "a key string or '}'" : "a key string"), id;
                    kpos = off_of(jp);
                    str_bad = 0;
                    if (!json_string(&ka, &kn, &kfile)) return id;
                    if (str_bad) return err(str_bad - 1, "invalid UTF-8 in a key"), id;
                    skip_ws();
                    if (failed) return id;
                    if (jp >= je || *jp != ':') return unexpected("':'"), id;
                    ++jp;
                }
                u32 ch = json_value(depth + 1);
                if (failed) return id;
                if (obj) {
                    DNode& m = nodes[ch];
                    m.ka = ka, m.kn = kn, m.kpos = kpos;
                    if (kfile) m.in_file |= DNode::key_in_file;
                }
                mine.push_back(ch);
                skip_ws();
                if (failed) return id;
                if (jp < je && *jp == ',') {
                    const u8* comma = jp++;
                    skip_ws();
                    if (jp < je && *jp == (obj ? '}' : ']')) return err(off_of(comma), "a trailing comma is not JSON"), id;
                    continue;
                }
                if (jp < je && *jp == (obj ? '}' : ']')) {
                    ++jp;
                    break;
                }
                return unexpected(obj ? "',' or '}'" : "',' or ']'"), id;
            }
            nodes[id].a = static_cast<u32>(d.kids.size());
            nodes[id].n = static_cast<u32>(mine.size());
            nodes[id].len = off_of(jp) - nodes[id].pos;
            d.kids.insert(d.kids.end(), mine.begin(), mine.end());
            return id;
        }
        if (c == '"') {
            u32 a = 0, n = 0;
            bool in_file = false;
            str_bad = 0;
            if (!json_string(&a, &n, &in_file)) return id;
            DNode& v = nodes[id];
            v.k = DK::Str;
            v.a = a, v.n = n;
            v.in_file = in_file ? DNode::text_in_file : 0;
            v.bad = str_bad;
            v.len = off_of(jp) - v.pos;
            return id;
        }
        if (c == '-' || (c >= '0' && c <= '9')) {
            json_number(nodes[id]);
            nodes[id].len = off_of(jp) - nodes[id].pos;
            return id;
        }
        if (word("true")) nodes[id].k = DK::Bool, nodes[id].b = true;
        else if (word("false")) nodes[id].k = DK::Bool;
        else if (word("null")) nodes[id].k = DK::Null;
        else if (word("NaN") || word("Infinity") || word("nan") || word("inf"))
            return err(nodes[id].pos, "NaN and Infinity are not JSON"), id;
        else return unexpected("a value"), id;
        nodes[id].len = off_of(jp) - nodes[id].pos;
        return id;
    }
};

void parse(const FileIn& in, Doc& d) {
    Reader r(in, d);
    r.jb = reinterpret_cast<const u8*>(in.bytes.data());
    r.je = r.jb + in.bytes.size();
    r.jp = r.jb;
    if (r.je - r.jp >= 3 && r.jp[0] == 0xEF && r.jp[1] == 0xBB && r.jp[2] == 0xBF) r.jp += 3;
    d.nodes.reserve(in.bytes.size() / 8 + 16);
    d.root = r.json_value(0);
    r.skip_ws();
    if (r.jp < r.je) r.err(r.off_of(r.jp), "unexpected text after the JSON value");
}

}

FTLC_PLUGIN({.name = "json", .loaders = {".json"}, .load = Ftl::Plugins::Json::parse});
