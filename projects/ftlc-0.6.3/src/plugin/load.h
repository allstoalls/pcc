// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/common.h"

namespace Ftl {
extern Vec<String> load_deps;
extern Vec<String> load_dirs;
extern Vec<Vec<String>> load_unit_dirs;
bool is_c_cxx_keyword(StringView s);
bool is_load_pattern(StringView p);
Vec<String> glob_pattern(const String& base, StringView pattern, Vec<String>& dirs);
}

namespace Ftl::Plugin {

String project(StringView name);
String field_name(StringView key);
usize bind_field(const Vec<StringView>& fields, StringView key);
StringView trim(StringView s);
struct NumberRules {
    bool plus = false;
    bool leading_zeros = true;
    bool underscores = false;
    bool radix = false;
    bool inf_nan = false;
};
enum class NumberError : u8 { None, Syntax, LeadingZero, Fraction, Exponent, SignedRadix, RadixDigits };
struct Number {
    u64 mag = 0;
    usize len = 0;
    bool neg = false, is_float = false;
    bool over = false;
    NumberError error = NumberError::None;
};
inline int number_digit(char c, int base) {
    int v = c >= '0' && c <= '9' ? c - '0' : (c | 0x20) >= 'a' && (c | 0x20) <= 'f' ? (c | 0x20) - 'a' + 10 : 99;
    return v < base ? v : -1;
}
inline bool scan_digits(StringView s, usize* at, int base, bool underscores, u64* mag, bool* over) {
    const char* p = s.data();
    usize i = *at, start = i, n = s.size();
    u64 m = mag ? *mag : 0;
    for (;;) {
        if (!mag && base == 10) {
            while (i < n && u8(p[i]) - u32('0') <= 9) ++i;
        } else if (base == 10) {
            for (; i < n; ++i) {
                u64 d = u8(p[i]) - u64('0');
                if (d > 9) break;
                if (m < 1844674407370955161ULL || (m == 1844674407370955161ULL && d <= 5)) m = m * 10 + d;
                else *over = true;
            }
        } else {
            int bits = base == 16 ? 4 : base == 8 ? 3 : 1;
            for (int d; i < n && (d = number_digit(p[i], base)) >= 0; ++i) {
                if (m >> (64 - bits)) *over = true;
                else m = m << bits | u64(d);
            }
        }
        if (i == n || p[i] != '_' || !underscores) break;
        if (i == start || i + 1 == n || number_digit(p[i + 1], base) < 0) return *at = i, false;
        ++i;
    }
    if (mag) *mag = m;
    *at = i;
    return i > start;
}
inline Number scan_number(StringView s, const NumberRules& r) {
    Number n;
    usize i = 0;
    NumberError e = NumberError::None;
    if (i < s.size() && (s[i] == '-' || (r.plus && s[i] == '+'))) n.neg = s[i++] == '-';
    if (r.inf_nan && (s.substr(i, 3) == "inf" || s.substr(i, 3) == "nan")) {
        n.is_float = true;
        i += 3;
    } else if (r.radix && s.size() - i > 2 && s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'o' || s[i + 1] == 'b')) {
        int base = s[i + 1] == 'x' ? 16 : s[i + 1] == 'o' ? 8 : 2;
        if (i > 0) e = NumberError::SignedRadix;
        else if (i += 2; !scan_digits(s, &i, base, r.underscores, &n.mag, &n.over)) e = NumberError::RadixDigits;
    } else if (usize ds = i; !scan_digits(s, &i, 10, r.underscores, &n.mag, &n.over)) {
        e = NumberError::Syntax;
    } else if (!r.leading_zeros && s[ds] == '0' && i - ds > 1) {
        e = NumberError::LeadingZero;
    } else {
        if (i < s.size() && s[i] == '.') {
            ++i;
            n.is_float = true;
            if (!scan_digits(s, &i, 10, r.underscores, nullptr, nullptr)) e = NumberError::Fraction;
        }
        if (e == NumberError::None && i < s.size() && (s[i] == 'e' || s[i] == 'E')) {
            ++i;
            if (i < s.size() && (s[i] == '+' || s[i] == '-')) ++i;
            n.is_float = true;
            if (!scan_digits(s, &i, 10, r.underscores, nullptr, nullptr)) e = NumberError::Exponent;
        }
    }
    n.error = e;
    n.len = i;
    return n;
}
bool parse_double(StringView text, f64* out);
bool parse_float(StringView text, f32* out);
int parse_number(StringView v, bool* neg, u64* mag, bool* is_float);

enum class DK : u8 { Null, Bool, Int, UInt, Float, Str, Arr, Obj, Raw };

struct DNode {
    static constexpr u8 text_in_file = 1, key_in_file = 2;
    static constexpr u8 checked = 1;
    static constexpr u8 positional = 2;
    DK k = DK::Null;
    bool b = false;
    u8 in_file = 0;
    u8 mark = 0;
    u32 pos = 0, len = 0;
    u32 a = 0, n = 0;
    u32 ka = 0, kn = 0, kpos = 0;
    union {
        i64 i = 0;
        u64 u;
        u32 bad;
    };
};

struct Doc {
    struct Check {
        u32 node, pos;
        String text;
        bool after = false;
    };
    struct Column {
        u32 field, label;
    };
    StringView bytes;
    Vec<DNode> nodes;
    Vec<u32> kids;
    String text;
    Vec<Check> checks;
    Vec<Column> columns;
    String missing;
    const char* label_word = "label";
    const char* raw_noun = "an untyped value";
    String err_field;
    i64 err_index = -1;
    u32 root = 0;
    u32 err_row = 0, err_cell = 0;
    u32 err_label = ~0u;
    bool err_deferred = false;
    bool err_has_field = false;

    StringView str(const DNode& v) const {
        return StringView((v.in_file & DNode::text_in_file ? bytes.data() : text.data()) + v.a, v.n);
    }
    StringView key(const DNode& v) const {
        return StringView((v.in_file & DNode::key_in_file ? bytes.data() : text.data()) + v.ka, v.kn);
    }
    const DNode& kid(const DNode& v, u32 k) const { return nodes[kids[v.a + k]]; }
};

}
