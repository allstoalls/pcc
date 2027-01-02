// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace JsNum {
static bool is_str_white_space(rune r) {
    return r == '\n' || r == '\r' || r == '\t' || r == 0xb || r == 0xc || r == 0x2028 || r == 0x2029 || r == 0xFEFF
        || Unicode::is_space_separator(r);
}

Number from_string(Str s) {
    if (s.n && s.n < 16) {
        i64 value = 0;
        int i = 0;
        for (; i < s.n && u8(s[i] - '0') < 10; ++i) value = value * 10 + (s[i] - '0');
        if (i == s.n) return Number(value);
    }
    s = Strings::trim_func(s, is_str_white_space);
    if (s == "") return 0;
    if (s.n > 2 && s[0] == '0' && Strings::contains("xXoObB", s.sub(1, 2))) {
        Big b;
        return Strings::index_byte(s, '_') < 0 && parse_big(s, b) ? b.to_double() : nan();
    }
    int i = s[0] == '-' || s[0] == '+';
    if (s.from(i) == "Infinity") return inf(s[0] == '-' ? -1 : 1);
    auto digits = [&] {
        int from = i;
        while (i < s.n && StringUtil::is_digit(s[i])) ++i;
        return i > from;
    };
    bool is_number = digits();
    if (i < s.n && s[i] == '.') {
        ++i;
        is_number |= digits();
    }
    if (is_number && i < s.n && (s[i] | 32) == 'e') {
        ++i;
        if (i < s.n && (s[i] == '-' || s[i] == '+')) ++i;
        is_number = digits();
    }
    return is_number && i == s.n ? strtod((s + Str("\0", 1)).p, nullptr) : nan();
}

bool is_numeric_literal_name(Str name) {
    if (!name.n || u8(name[0] - '0') > 9 && name[0] != '-' && name[0] != 'I' && name[0] != 'N')
        return false;
    return JsNum::number_string(from_string(name)) == name;
}

}
