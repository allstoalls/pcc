// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace StringUtil {
struct Runes {
    const rune* p;
    int n;
};
struct CaseRange {
    rune first, last;
    int to_lower, to_upper;
};

struct CaseMapping {
    rune first;
    Str lower, upper;
};

constexpr int surrogate_low_start = 56320;
constexpr int surrogate_utf8_lead = 237;
constexpr int surrogate_utf8_lead_bits = 53248;
constexpr int utf8_cont_marker = 128;
constexpr int utf8_cont_max = 191;
constexpr int utf8_cont_mask = 63;
constexpr int surrogate_utf8_byte1_min = 160;
constexpr int surrogate_utf8_byte1_max = 191;
constexpr int comparison_less_than = -1;
constexpr int comparison_equal = 0;
constexpr int comparison_greater_than = 1;
bool is_white_space_single_line(rune ch);
bool is_line_break(rune ch);
Tup2<Str, bool> change_ascii_case(Str str, char from);
bool is_final_sigma_context(bool cased_before, Str str, int after_offset);
bool has_sigma_cased_after(Str str, int start);
bool is_sigma_cased(rune r);
bool is_unicode_case_ignorable(rune r);

}
