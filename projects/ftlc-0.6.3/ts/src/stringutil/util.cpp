// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace StringUtil {
bool is_white_space_like(rune ch) { return is_white_space_single_line(ch) || is_line_break(ch); }

bool is_white_space_single_line(rune ch) {
    switch (ch) {
        case ' ': case '\t': case 0xb: case 0xc: case 0x00A0: case 0x1680: case 0x2000: case 0x2001: case 0x2002:
        case 0x2003: case 0x2004: case 0x2005: case 0x2006: case 0x2007: case 0x2008: case 0x2009: case 0x200A:
        case 0x202F: case 0x205F: case 0x3000: case 0xFEFF: return true;
    }
    return false;
}

bool is_line_break(rune ch) {
    switch (ch) {
        case '\n': case '\r': case 0x2028: case 0x2029: return true;
    }
    return false;
}

bool is_digit(rune ch) { return ch >= '0' && ch <= '9'; }
bool is_octal_digit(rune ch) { return ch >= '0' && ch <= '7'; }
bool is_hex_digit(rune ch) { return ch >= '0' && ch <= '9' || ch >= 'A' && ch <= 'F' || ch >= 'a' && ch <= 'f'; }
bool is_ascii_letter(rune ch) { return ch >= 'A' && ch <= 'Z' || ch >= 'a' && ch <= 'z'; }
bool is_high_surrogate(rune ch) { return Utf16::is_surrogate(ch) && ch < surrogate_low_start; }
bool is_low_surrogate(rune ch) { return Utf16::is_surrogate(ch) && ch >= surrogate_low_start; }
bool is_surrogate(rune ch) { return Utf16::is_surrogate(ch); }
rune surrogate_pair_to_code_point(rune high, rune low) { return Utf16::decode_rune(high, low); }
Tup2<rune, rune> code_point_to_surrogate_pair(rune ch) { return Utf16::encode_rune(ch); }

Str encode_js_string_rune(rune ch) {
    if (is_surrogate(ch)) {
        return Str(to_str(slice_of<u8>(surrogate_utf8_lead, u8(utf8_cont_marker | ((ch >> 6) & utf8_cont_mask)),
                                       u8(utf8_cont_marker | (ch & utf8_cont_mask)))));
    }
    return Str(rune_to_str(ch));
}

Tup2<rune, int> decode_js_string_rune(Str s) {
    if (len(s) >= 3 && s[0] == surrogate_utf8_lead && s[1] >= surrogate_utf8_byte1_min
        && s[1] <= surrogate_utf8_byte1_max && s[2] >= utf8_cont_marker && s[2] <= utf8_cont_max) {
        return {surrogate_utf8_lead_bits | (rune(s[1] & utf8_cont_mask) << 6) | rune(s[2] & utf8_cont_mask), 3};
    }
    return Utf8::decode_rune_in_string(s);
}

Str combine_surrogate_pairs(Str s) {
    if (Strings::index_byte(s, surrogate_utf8_lead) < 0) return s;
    Strings::Builder b{};
    b.grow(len(s));
    for (int i = 0; i < len(s);) {
        auto [r, size] = decode_js_string_rune(s.from(i));
        if (is_high_surrogate(r)) {
            if (auto [low, low_size] = decode_js_string_rune(s.from(i + size)); is_low_surrogate(low)) {
                b.write_rune(surrogate_pair_to_code_point(r, low));
                i += size + low_size;
                continue;
            }
        }
        b.write_string(s.sub(i, i + size));
        i += size;
    }
    return b.string();
}

bool equate_string_case_insensitive(Str a, Str b) { return Strings::equal_fold(a, b); }

int compare_strings_case_insensitive(Str a, Str b) {
    if (a == b) return comparison_equal;
    while (true) {
        auto [ca, sa] = Utf8::decode_rune_in_string(a);
        auto [cb, sb] = Utf8::decode_rune_in_string(b);
        if (sa == 0) {
            if (sb == 0) return comparison_equal;
            return comparison_less_than;
        }
        if (sb == 0) return comparison_greater_than;
        auto lca = Unicode::to_lower(ca);
        if (auto lcb = Unicode::to_lower(cb); lca != lcb) {
            if (lca < lcb) return comparison_less_than;
            return comparison_greater_than;
        }
        a = a.from(sa);
        b = b.from(sb);
    }
}

bool is_in(const Runes& t, rune r) {
    int lo = 0, hi = t.n;
    while (lo < hi)
        if (int m = (lo + hi) / 2; r > t.p[m * 2 + 1]) lo = m + 1;
        else if (r < t.p[m * 2]) hi = m;
        else return true;
    return false;
}

bool is_unicode_identifier_start(rune ch) { return is_in(unicode_esnext_identifier_start, ch); }
bool is_unicode_identifier_part(rune ch) { return is_in(unicode_esnext_identifier_part, ch); }

Str to_lower_js(Str str) {
    if (auto [ascii, ok] = change_ascii_case(str, 'A'); ok) return ascii;
    Strings::Builder builder{};
    builder.grow(len(str));
    bool cased_before = false;
    for (int i = 0; i < len(str);) {
        auto [r, size] = decode_js_string_rune(str.from(i));
        i += size;
        if (is_surrogate(r)) builder.write_string(encode_js_string_rune(r));
        else if (r == 0x3A3 && is_final_sigma_context(cased_before, str, i)) builder.write_string("\u03c2");
        else builder.write_string(change_case(r, false));
        if (!is_unicode_case_ignorable(r)) cased_before = is_sigma_cased(r);
    }
    return builder.string();
}

Str to_upper_js(Str str) {
    if (auto [ascii, ok] = change_ascii_case(str, 'a'); ok) return ascii;
    Strings::Builder builder{};
    builder.grow(len(str));
    for (int i = 0; i < len(str);) {
        auto [r, size] = decode_js_string_rune(str.from(i));
        if (is_surrogate(r)) builder.write_string(str.sub(i, i + size));
        else builder.write_string(change_case(r, true));
        i += size;
    }
    return builder.string();
}

Tup2<Str, bool> change_ascii_case(Str str, char from) {
    auto changes = [&](u8 ch) { return from <= ch && ch < from + 26; };
    bool needs_mapping = false;
    for (int i = 0; i < len(str); ++i) {
        if (str[i] >= Utf8::rune_self) return {"", false};
        needs_mapping |= changes(str[i]);
    }
    if (!needs_mapping) return {str, true};
    auto buf = to_bytes(str);
    for (auto [i, ch] : enumerate(buf))
        if (changes(ch)) buf[i] = ch ^ 0x20;
    return {Str(to_str(buf)), true};
}

bool is_final_sigma_context(bool cased_before, Str str, int after_offset) {
    return cased_before && !has_sigma_cased_after(str, after_offset);
}

bool has_sigma_cased_after(Str str, int start) {
    for (auto i = start; i < len(str);) {
        auto [r, size] = decode_js_string_rune(str.from(i));
        i += size;
        if (is_unicode_case_ignorable(r)) continue;
        return is_sigma_cased(r);
    }
    return false;
}

bool is_sigma_cased(rune r) { return is_in(unicode_cased_ranges, r); }
bool is_unicode_case_ignorable(rune r) { return is_in(unicode_case_ignorable_ranges, r); }

}
