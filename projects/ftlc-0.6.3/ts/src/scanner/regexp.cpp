// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
struct RegExpParser {
    Scanner* scanner{};
    int end{};
    RegularExpressionFlags reg_exp_flags{};
    bool any_unicode_mode{};
    bool unicode_sets_mode{};
    bool annex_b{};
    bool any_unicode_mode_or_non_annex_b{};
    bool named_capture_groups{};
    bool may_contain_strings{};
    int number_of_capturing_groups{};
    HashMap<Str, bool> group_specifiers{};
    Slice<GroupNameReference> group_name_references{};
    Slice<DecimalEscapeValue> decimal_escapes{};
    Slice<HashMap<Str, bool>> named_capturing_groups{};
    rune pending_low_surrogate{};
    int pos() { return scanner->pos; }

    void inc_pos(int n) { scanner->pos += n; }

    rune char_() { return scanner->char_(); }

    rune char_at(int pos) { return scanner->char_at(pos - this->pos()); }

    void error(Message* msg, int pos, int length, Slice<Any> args) { scanner->error_at(msg, pos, length, args); }

    Str text() { return scanner->text; }

    void scan_disjunction(bool is_in_group) {
        Collections::Set<Str> disjunction_names{};
        while (true) {
            named_capturing_groups.push(make_map<Str, bool>());
            scan_alternative(is_in_group);
            auto alternative_names = named_capturing_groups[len(named_capturing_groups) - 1];
            named_capturing_groups.pop();
            for (auto [name, _] : alternative_names) disjunction_names.add(name);
            if (char_() != '|') break;
            inc_pos(1);
        }
        if (is_in_group && len(named_capturing_groups) > 0) {
            auto parent_scope = named_capturing_groups[len(named_capturing_groups) - 1];
            for (auto [name, _] : disjunction_names.m) parent_scope.set(name, true);
        }
    }

    void scan_alternative(bool is_in_group) {
        bool is_previous_term_quantifiable = false;
        while (pos() < end) {
            auto start = pos();
            auto ch = char_();
            switch (ch) {
                case '^': case '$':
                    inc_pos(1);
                    is_previous_term_quantifiable = false;
                    break;
                case '\\':
                    inc_pos(1);
                    switch (char_()) {
                        case 'b': case 'B':
                            inc_pos(1);
                            is_previous_term_quantifiable = false;
                            break;
                        default:
                            scan_atom_escape();
                            is_previous_term_quantifiable = true;
                            break;
                    }
                    break;
                case '(': {
                    inc_pos(1);
                    if (char_() == '?') {
                        inc_pos(1);
                        switch (char_()) {
                            case '=': case '!':
                                inc_pos(1);
                                is_previous_term_quantifiable = !any_unicode_mode_or_non_annex_b;
                                break;
                            case '<': {
                                auto group_name_start = pos();
                                inc_pos(1);
                                switch (char_()) {
                                    case '=': case '!':
                                        inc_pos(1);
                                        is_previous_term_quantifiable = false;
                                        break;
                                    default:
                                        scan_group_name(false);
                                        scan_expected_char('>');
                                        if (scanner->language_version() < ScriptTargetES2018) {
                                            error(
                                                Named_capturing_groups_are_only_available_when_targeting_ES2018_or_later,
                                                group_name_start, pos() - group_name_start, nullptr);
                                        }
                                        ++number_of_capturing_groups;
                                        is_previous_term_quantifiable = true;
                                        break;
                                }
                                break;
                            }
                            default: {
                                auto flags_start = pos();
                                auto set_flags = scan_pattern_modifiers(RegularExpressionFlagsNone);
                                if (char_() == '-') {
                                    inc_pos(1);
                                    scan_pattern_modifiers(set_flags);
                                    if (pos() == flags_start + 1)
                                        error(Subpattern_flags_must_be_present_when_there_is_a_minus_sign, flags_start,
                                              pos() - flags_start, nullptr);
                                }
                                if (pos() != flags_start && scanner->language_version() < ScriptTargetES2025) {
                                    error(
                                        Regular_expression_pattern_modifiers_are_only_available_when_targeting_0_or_later,
                                        flags_start, pos() - flags_start,
                                        Args(Strings::to_lower(script_target_string(ScriptTargetES2025))));
                                }
                                scan_expected_char(':');
                                is_previous_term_quantifiable = true;
                                break;
                            }
                        }
                    } else {
                        ++number_of_capturing_groups;
                        is_previous_term_quantifiable = true;
                    }
                    scan_disjunction(true);
                    scan_expected_char(')');
                    break;
                }
                case '{': {
                    inc_pos(1);
                    auto digits_start = pos();
                    scan_digits();
                    auto min_str = scanner->token_value_;
                    if (!any_unicode_mode_or_non_annex_b && min_str == "") {
                        is_previous_term_quantifiable = true;
                        continue;
                    }
                    if (char_() == ',') {
                        inc_pos(1);
                        scan_digits();
                        auto max_str = scanner->token_value_;
                        if (min_str == "") {
                            if (max_str != "" || char_() == '}') {
                                error(Incomplete_quantifier_Digit_expected, digits_start, 0, nullptr);
                            } else {
                                error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, start, 1,
                                      Args(Str(rune_to_str(ch))));
                                is_previous_term_quantifiable = true;
                                continue;
                            }
                        } else if (max_str != "") {
                            if (compare_decimal_strings(min_str, max_str) > 0
                                && (any_unicode_mode_or_non_annex_b || char_() == '}'))
                                error(Numbers_out_of_order_in_quantifier, digits_start, pos() - digits_start, nullptr);
                        }
                    } else if (min_str == "") {
                        if (any_unicode_mode_or_non_annex_b)
                            error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, start, 1,
                                  Args(Str(rune_to_str(ch))));
                        is_previous_term_quantifiable = true;
                        continue;
                    }
                    if (char_() != '}') {
                        if (any_unicode_mode_or_non_annex_b) {
                            error(X_0_expected, pos(), 0, Args(Str("}")));
                            inc_pos(-1);
                        } else {
                            is_previous_term_quantifiable = true;
                            continue;
                        }
                    }
                    [[fallthrough]];
                }
                case '*': case '+': case '?':
                    inc_pos(1);
                    if (char_() == '?') inc_pos(1);
                    if (!is_previous_term_quantifiable)
                        error(There_is_nothing_available_for_repetition, start, pos() - start, nullptr);
                    is_previous_term_quantifiable = false;
                    break;
                case '.':
                    inc_pos(1);
                    is_previous_term_quantifiable = true;
                    break;
                case '[':
                    inc_pos(1);
                    if (unicode_sets_mode) {
                        scan_class_set_expression();
                    } else {
                        scan_class_ranges();
                        pending_low_surrogate = 0;
                    }
                    scan_expected_char(']');
                    is_previous_term_quantifiable = true;
                    break;
                case ')':
                    if (is_in_group) return;
                    [[fallthrough]];
                case ']': case '}':
                    if (any_unicode_mode_or_non_annex_b || ch == ')')
                        error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, pos(), 1,
                              Args(Str(rune_to_str(ch))));
                    inc_pos(1);
                    is_previous_term_quantifiable = true;
                    break;
                case '/': case '|': return;
                default:
                    scan_source_character();
                    is_previous_term_quantifiable = true;
                    break;
            }
        }
    }

    RegularExpressionFlags scan_pattern_modifiers(RegularExpressionFlags curr_flags) {
        while (pos() < end) {
            auto [ch, size] = Utf8::decode_rune_in_string(text().from(pos()));
            if (ch == Utf8::rune_error || !is_identifier_part(ch)) break;
            auto [flag, ok] = char_code_to_reg_exp_flag.find(ch);
            if (!ok) error(Unknown_regular_expression_flag, pos(), size, nullptr);
            else if (curr_flags & flag) error(Duplicate_regular_expression_flag, pos(), size, nullptr);
            else if (!(flag & RegularExpressionFlagsModifiers))
                error(This_regular_expression_flag_cannot_be_toggled_within_a_subpattern, pos(), size, nullptr);
            else curr_flags |= flag;
            inc_pos(size);
        }
        return curr_flags;
    }

    void scan_atom_escape() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '\\');
        switch (char_()) {
            case 'k':
                inc_pos(1);
                if (char_() == '<') {
                    inc_pos(1);
                    scan_group_name(true);
                    scan_expected_char('>');
                } else if (any_unicode_mode_or_non_annex_b || named_capture_groups) {
                    error(X_k_must_be_followed_by_a_capturing_group_name_enclosed_in_angle_brackets, pos() - 2, 2,
                          nullptr);
                }
                break;
            case 'q':
                if (unicode_sets_mode) {
                    inc_pos(1);
                    error(X_q_is_only_available_inside_character_class, pos() - 2, 2, nullptr);
                    return;
                }
                [[fallthrough]];
            default:
                if (!scan_character_class_escape() && !scan_decimal_escape())
                    Debug::assert(scan_character_escape(true) != "");
                break;
        }
    }

    bool scan_decimal_escape() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '\\');
        if (auto ch = char_(); ch >= '1' && ch <= '9') {
            auto start = pos();
            scan_digits();
            auto [val, err] = Strconv::atoi(scanner->token_value_);
            if (err != nullptr) val = Math::max_int;
            decimal_escapes.push(DecimalEscapeValue{.pos = start, .end = pos(), .value = val});
            return true;
        }
        return false;
    }

    Str scan_character_escape(bool atom_escape) {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '\\');
        auto ch = char_();
        switch (ch) {
            case -1: error(Undetermined_character_escape, pos() - 1, 1, nullptr); return "\\";
            case 'c':
                inc_pos(1);
                ch = char_();
                if (StringUtil::is_ascii_letter(ch)) {
                    inc_pos(1);
                    return Str(rune_to_str(ch & 0x1f));
                }
                if (any_unicode_mode_or_non_annex_b) {
                    error(X_c_must_be_followed_by_an_ASCII_letter, pos() - 2, 2, nullptr);
                } else if (atom_escape) {
                    inc_pos(-1);
                    return "\\";
                }
                return Str(rune_to_str(ch));
            case '^': case '$': case '/': case '\\': case '.': case '*': case '+': case '?': case '(': case ')':
            case '[': case ']': case '{': case '}': case '|': inc_pos(1); return Str(rune_to_str(ch));
            default: {
                inc_pos(-1);
                EscapeSequenceScanningFlags flags = EscapeSequenceScanningFlagsRegularExpression;
                if (annex_b) flags |= EscapeSequenceScanningFlagsAnnexB;
                if (any_unicode_mode) flags |= EscapeSequenceScanningFlagsAnyUnicodeMode;
                if (atom_escape) flags |= EscapeSequenceScanningFlagsAtomEscape;
                return scanner->scan_escape_sequence(flags);
            }
        }
    }

    void scan_group_name(bool is_reference) {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '<');
        scanner->token_start_ = pos();
        if (!scanner->scan_identifier(0, IdentifierVariantRegExpGroupName)) {
            error(Expected_a_capturing_group_name, pos(), 0, nullptr);
        } else if (is_reference) {
            group_name_references.push(
                GroupNameReference{.pos = scanner->token_start_, .end = pos(), .name = scanner->token_value_});
        } else if (named_capturing_groups_contains(scanner->token_value_)) {
            error(Named_capturing_groups_with_the_same_name_must_be_mutually_exclusive_to_each_other,
                  scanner->token_start_, pos() - scanner->token_start_, nullptr);
        } else {
            if (group_specifiers[scanner->token_value_] && scanner->language_version() >= ScriptTargetES2018
                && scanner->language_version() < ScriptTargetES2025) {
                error(Duplicate_named_capturing_groups_are_only_available_when_targeting_0_or_later,
                      scanner->token_start_, pos() - scanner->token_start_,
                      Args(Strings::to_lower(script_target_string(ScriptTargetES2025))));
            }
            if (len(named_capturing_groups) > 0)
                named_capturing_groups[len(named_capturing_groups) - 1].set(scanner->token_value_, true);
            group_specifiers.set(scanner->token_value_, true);
        }
    }

    bool named_capturing_groups_contains(Str name) {
        for (auto group : named_capturing_groups)
            if (group[name]) return true;
        return false;
    }

    bool is_class_content_exit(rune ch) { return ch == ']' || pos() >= end; }

    void scan_class_ranges() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '[');
        pending_low_surrogate = 0;
        if (char_() == '^') inc_pos(1);
        while (pos() < end) {
            auto ch = char_();
            if (is_class_content_exit(ch)) return;
            auto min_start = pos();
            auto min_character = scan_class_atom();
            if (char_() == '-') {
                inc_pos(1);
                ch = char_();
                if (is_class_content_exit(ch)) return;
                if (min_character == "" && any_unicode_mode_or_non_annex_b)
                    error(A_character_class_range_must_not_be_bounded_by_another_character_class, min_start,
                          pos() - 1 - min_start, nullptr);
                auto max_start = pos();
                auto max_character = scan_class_atom();
                if (max_character == "" && any_unicode_mode_or_non_annex_b) {
                    error(A_character_class_range_must_not_be_bounded_by_another_character_class, max_start,
                          pos() - max_start, nullptr);
                    continue;
                }
                if (min_character == "") continue;
                auto [min_character_value, min_size] = StringUtil::decode_js_string_rune(min_character);
                auto [max_character_value, max_size] = StringUtil::decode_js_string_rune(max_character);
                if (len(min_character) == min_size && len(max_character) == max_size
                    && min_character_value > max_character_value)
                    error(Range_out_of_order_in_character_class, min_start, pos() - min_start, nullptr);
            }
        }
    }

    void scan_class_set_expression() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '[');
        bool is_character_complement = false;
        if (char_() == '^') {
            inc_pos(1);
            is_character_complement = true;
        }
        auto check_complement = [&](int start) {
            if (is_character_complement && may_contain_strings)
                error(
                    Anything_that_would_possibly_match_more_than_a_single_character_is_invalid_inside_a_negated_character_class,
                    start, pos() - start, nullptr);
        };
        bool expression_may_contain_strings = false;
        auto ch = char_();
        if (is_class_content_exit(ch)) return;
        auto start = pos();
        Str operand{};
        Str two_chars = "";
        if (pos() + 1 < end) two_chars = text().sub(pos(), pos() + 2);
        if (two_chars == "--" || two_chars == "&&") {
            error(Expected_a_class_set_operand, pos(), 0, nullptr);
            may_contain_strings = false;
        } else {
            operand = scan_class_set_operand();
        }
        switch (char_()) {
            case '-':
                if (pos() + 1 < end && char_at(pos() + 1) == '-') {
                    check_complement(start);
                    expression_may_contain_strings = may_contain_strings;
                    scan_class_set_sub_expression(ClassSetExpressionTypeClassSubtraction);
                    may_contain_strings = !is_character_complement && expression_may_contain_strings;
                    return;
                }
                break;
            case '&':
                if (pos() + 1 < end && char_at(pos() + 1) == '&') {
                    scan_class_set_sub_expression(ClassSetExpressionTypeClassIntersection);
                    check_complement(start);
                    expression_may_contain_strings = may_contain_strings;
                    may_contain_strings = !is_character_complement && expression_may_contain_strings;
                    return;
                }
                break;
            default:
                check_complement(start);
                expression_may_contain_strings = may_contain_strings;
                break;
        }
        while (pos() < end) {
            ch = char_();
            switch (ch) {
                case '-': {
                    inc_pos(1);
                    ch = char_();
                    if (is_class_content_exit(ch)) {
                        may_contain_strings = !is_character_complement && expression_may_contain_strings;
                        return;
                    }
                    if (ch == '-') {
                        inc_pos(1);
                        error(Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead,
                              pos() - 2, 2, nullptr);
                        start = pos() - 2;
                        operand = text().sub(start, pos());
                        continue;
                    }
                    if (operand == "")
                        error(A_character_class_range_must_not_be_bounded_by_another_character_class, start,
                              pos() - 1 - start, nullptr);
                    auto second_start = pos();
                    auto second_operand = scan_class_set_operand();
                    check_complement(second_start);
                    expression_may_contain_strings = expression_may_contain_strings || may_contain_strings;
                    if (second_operand == "") {
                        error(A_character_class_range_must_not_be_bounded_by_another_character_class, second_start,
                              pos() - second_start, nullptr);
                    } else if (operand != "") {
                        auto [min_character_value, min_size] = StringUtil::decode_js_string_rune(operand);
                        auto [max_character_value, max_size] = StringUtil::decode_js_string_rune(second_operand);
                        if (len(operand) == min_size && len(second_operand) == max_size
                            && min_character_value > max_character_value)
                            error(Range_out_of_order_in_character_class, start, pos() - start, nullptr);
                    }
                    break;
                }
                case '&':
                    if (pos() + 1 < end && char_at(pos() + 1) == '&') {
                        start = pos();
                        inc_pos(2);
                        error(Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead,
                              pos() - 2, 2, nullptr);
                        if (char_() == '&') {
                            error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, pos(), 1,
                                  Args(Str(rune_to_str(ch))));
                            inc_pos(1);
                        }
                        operand = text().sub(start, pos());
                        continue;
                    }
                    break;
            }
            if (is_class_content_exit(char_())) break;
            start = pos();
            two_chars = "";
            if (pos() + 1 < end) two_chars = text().sub(pos(), pos() + 2);
            if (two_chars == "--" || two_chars == "&&") {
                error(Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead, pos(), 2,
                      nullptr);
                inc_pos(2);
                operand = text().sub(start, pos());
            } else {
                operand = scan_class_set_operand();
                check_complement(start);
                expression_may_contain_strings = expression_may_contain_strings || may_contain_strings;
            }
        }
        may_contain_strings = !is_character_complement && expression_may_contain_strings;
    }

    void scan_class_set_sub_expression(ClassSetExpressionType expression_type) {
        auto expression_may_contain_strings = may_contain_strings;
        while (pos() < end) {
            auto ch = char_();
            if (is_class_content_exit(ch)) break;
            switch (ch) {
                case '-':
                    inc_pos(1);
                    if (char_() == '-') {
                        inc_pos(1);
                        if (expression_type != ClassSetExpressionTypeClassSubtraction)
                            error(
                                Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead,
                                pos() - 2, 2, nullptr);
                    } else {
                        error(Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead,
                              pos() - 1, 1, nullptr);
                    }
                    break;
                case '&':
                    inc_pos(1);
                    if (char_() == '&') {
                        inc_pos(1);
                        if (expression_type != ClassSetExpressionTypeClassIntersection)
                            error(
                                Operators_must_not_be_mixed_within_a_character_class_Wrap_it_in_a_nested_class_instead,
                                pos() - 2, 2, nullptr);
                        if (char_() == '&') {
                            error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, pos(), 1,
                                  Args(Str(rune_to_str(ch))));
                            inc_pos(1);
                        }
                    } else {
                        error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, pos() - 1, 1,
                              Args(Str(rune_to_str(ch))));
                    }
                    break;
                default:
                    switch (expression_type) {
                        case ClassSetExpressionTypeClassSubtraction:
                            error(X_0_expected, pos(), 0, Args(Str("--")));
                            break;
                        case ClassSetExpressionTypeClassIntersection:
                            error(X_0_expected, pos(), 0, Args(Str("&&")));
                            break;
                    }
                    break;
            }
            ch = char_();
            if (is_class_content_exit(ch)) {
                error(Expected_a_class_set_operand, pos(), 0, nullptr);
                break;
            }
            scan_class_set_operand();
            if (expression_type == ClassSetExpressionTypeClassIntersection)
                expression_may_contain_strings = expression_may_contain_strings && may_contain_strings;
        }
        may_contain_strings = expression_may_contain_strings;
    }

    Str scan_class_set_operand() {
        may_contain_strings = false;
        switch (char_()) {
            case '[':
                inc_pos(1);
                scan_class_set_expression();
                scan_expected_char(']');
                return "";
            case '\\':
                inc_pos(1);
                if (scan_character_class_escape()) {
                    return "";
                } else if (char_() == 'q') {
                    inc_pos(1);
                    if (char_() == '{') {
                        inc_pos(1);
                        scan_class_string_disjunction_contents();
                        scan_expected_char('}');
                        return "";
                    }
                    error(X_q_must_be_followed_by_string_alternatives_enclosed_in_braces, pos() - 2, 2, nullptr);
                    return "q";
                }
                inc_pos(-1);
                [[fallthrough]];
            default: return scan_class_set_character();
        }
    }

    void scan_class_string_disjunction_contents() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '{');
        int character_count = 0;
        while (pos() < end) {
            auto ch = char_();
            switch (ch) {
                case '}':
                    if (character_count != 1) may_contain_strings = true;
                    return;
                case '|':
                    if (character_count != 1) may_contain_strings = true;
                    inc_pos(1);
                    character_count = 0;
                    break;
                default:
                    scan_class_set_character();
                    ++character_count;
                    break;
            }
        }
    }

    Str scan_class_set_character() {
        auto ch = char_();
        if (ch == '\\') {
            inc_pos(1);
            auto inner_ch = char_();
            switch (inner_ch) {
                case 'b': inc_pos(1); return "\010";
                case '&': case '-': case '!': case '#': case '%': case ',': case ':': case ';': case '<': case '=':
                case '>': case '@': case '`': case '~': inc_pos(1); return Str(rune_to_str(inner_ch));
                default: return scan_character_escape(false);
            }
        } else if (pos() + 1 < end && ch == char_at(pos() + 1)) {
            switch (ch) {
                case '&': case '!': case '#': case '%': case '*': case '+': case ',': case '.': case ':': case ';':
                case '<': case '=': case '>': case '?': case '@': case '`': case '~':
                    error(
                        A_character_class_must_not_contain_a_reserved_double_punctuator_Did_you_mean_to_escape_it_with_backslash,
                        pos(), 2, nullptr);
                    inc_pos(2);
                    return text().sub(pos() - 2, pos());
            }
        }
        switch (ch) {
            case '/': case '(': case ')': case '[': case ']': case '{': case '}': case '-': case '|':
                error(Unexpected_0_Did_you_mean_to_escape_it_with_backslash, pos(), 1, Args(Str(rune_to_str(ch))));
                inc_pos(1);
                return Str(rune_to_str(ch));
        }
        return scan_source_character();
    }

    Str scan_class_atom() {
        if (char_() == '\\') {
            inc_pos(1);
            auto ch = char_();
            switch (ch) {
                case 'b': inc_pos(1); return "\010";
                case '-': inc_pos(1); return Str(rune_to_str(ch));
                default:
                    if (scan_character_class_escape()) return "";
                    return scan_character_escape(false);
            }
        } else {
            return scan_source_character();
        }
    }

    bool scan_character_class_escape() {
        Debug::assert(pos() > 0 && text()[pos() - 1] == '\\');
        bool is_character_complement = false;
        auto start = pos() - 1;
        auto ch = char_();
        switch (ch) {
            case 'd': case 'D': case 's': case 'S': case 'w': case 'W': inc_pos(1); return true;
            case 'P': is_character_complement = true; [[fallthrough]];
            case 'p': {
                inc_pos(1);
                if (char_() == '{') {
                    inc_pos(1);
                    auto property_name_or_value_start = pos();
                    auto property_name_or_value = scan_word_characters();
                    if (char_() == '=') {
                        auto property_name = non_binary_unicode_properties[property_name_or_value];
                        if (pos() == property_name_or_value_start) {
                            error(Expected_a_Unicode_property_name, pos(), 0, nullptr);
                        } else if (property_name == "") {
                            error(Unknown_Unicode_property_name, property_name_or_value_start,
                                  pos() - property_name_or_value_start, nullptr);
                            auto suggestion = get_spelling_suggestion_for_unicode_property_name(property_name_or_value);
                            if (suggestion != "")
                                error(Did_you_mean_0, property_name_or_value_start,
                                      pos() - property_name_or_value_start, Args(suggestion));
                        }
                        inc_pos(1);
                        auto property_value_start = pos();
                        auto property_value = scan_word_characters();
                        if (pos() == property_value_start) {
                            error(Expected_a_Unicode_property_value, pos(), 0, nullptr);
                        } else if (property_name != "") {
                            auto values = values_of_non_binary_unicode_properties[property_name];
                            if (values && !Collections::Set<Str>::has(values, property_value)) {
                                error(Unknown_Unicode_property_value, property_value_start,
                                      pos() - property_value_start, nullptr);
                                auto suggestion =
                                    get_spelling_suggestion_for_unicode_property_value(property_name, property_value);
                                if (suggestion != "")
                                    error(Did_you_mean_0, property_value_start, pos() - property_value_start,
                                          Args(suggestion));
                            }
                        }
                    } else if (pos() == property_name_or_value_start) {
                        error(Expected_a_Unicode_property_name_or_value, pos(), 0, nullptr);
                    } else if (Collections::Set<Str>::has(binary_unicode_properties_of_strings,
                                                          property_name_or_value)) {
                        if (!unicode_sets_mode) {
                            error(
                                Any_Unicode_property_that_would_possibly_match_more_than_a_single_character_is_only_available_when_the_Unicode_Sets_v_flag_is_set,
                                property_name_or_value_start, pos() - property_name_or_value_start, nullptr);
                        } else if (is_character_complement) {
                            error(
                                Anything_that_would_possibly_match_more_than_a_single_character_is_invalid_inside_a_negated_character_class,
                                property_name_or_value_start, pos() - property_name_or_value_start, nullptr);
                        } else {
                            may_contain_strings = true;
                        }
                    } else if (!Collections::Set<Str>::has(values_of_non_binary_unicode_properties["General_Category"],
                                                           property_name_or_value)
                               && !Collections::Set<Str>::has(binary_unicode_properties, property_name_or_value)) {
                        error(Unknown_Unicode_property_name_or_value, property_name_or_value_start,
                              pos() - property_name_or_value_start, nullptr);
                        auto suggestion =
                            get_spelling_suggestion_for_unicode_property_name_or_value(property_name_or_value);
                        if (suggestion != "")
                            error(Did_you_mean_0, property_name_or_value_start, pos() - property_name_or_value_start,
                                  Args(suggestion));
                    }
                    scan_expected_char('}');
                    if (!any_unicode_mode) {
                        error(
                            Unicode_property_value_expressions_are_only_available_when_the_Unicode_u_flag_or_the_Unicode_Sets_v_flag_is_set,
                            start, pos() - start, nullptr);
                    }
                } else if (any_unicode_mode_or_non_annex_b) {
                    error(X_0_must_be_followed_by_a_Unicode_property_value_expression_enclosed_in_braces, pos() - 2, 2,
                          Args(Str(rune_to_str(ch))));
                } else {
                    inc_pos(-1);
                    return false;
                }
                return true;
            }
        }
        return false;
    }

    Str get_spelling_suggestion_for_unicode_property_name(Str name) {
        return get_spelling_suggestion_for_strings(name, Maps::keys(non_binary_unicode_properties));
    }

    Str get_spelling_suggestion_for_unicode_property_value(Str property_name, Str value) {
        auto values = values_of_non_binary_unicode_properties[property_name];
        if (!values) return "";
        return get_spelling_suggestion_for_strings(value, Maps::keys(Collections::Set<Str>::keys(values)));
    }

    Str get_spelling_suggestion_for_unicode_property_name_or_value(Str name) {
        return get_spelling_suggestion_for_strings(
            name,
            concatenate_seq<Str>(slice_of<Iter::Seq<Str>>(
                Maps::keys(Collections::Set<Str>::keys(values_of_non_binary_unicode_properties["General_Category"])),
                Maps::keys(Collections::Set<Str>::keys(binary_unicode_properties)),
                Maps::keys(Collections::Set<Str>::keys(binary_unicode_properties_of_strings)))));
    }

    Str scan_word_characters() {
        auto start = pos();
        while (pos() < end) {
            if (auto ch = char_(); !is_word_character(ch)) break;
            inc_pos(1);
        }
        return text().sub(start, pos());
    }

    Str scan_source_character() {
        if (pos() >= end) return "";
        if (!any_unicode_mode) {
            if (pending_low_surrogate != 0) {
                auto [_1, size] = Utf8::decode_rune_in_string(text().from(pos()));
                inc_pos(size);
                auto low = pending_low_surrogate;
                pending_low_surrogate = 0;
                return StringUtil::encode_js_string_rune(low);
            }
            auto [ch, size] = Utf8::decode_rune_in_string(text().from(pos()));
            if (size == 0) return "";
            if (ch == Utf8::rune_error && size == 1) {
                inc_pos(1);
                return Str(rune_to_str(text()[pos() - 1]));
            }
            if (Utf16::rune_len(ch) == 2) {
                auto [high, low] = StringUtil::code_point_to_surrogate_pair(ch);
                pending_low_surrogate = low;
                return StringUtil::encode_js_string_rune(high);
            }
            inc_pos(size);
            return Str(rune_to_str(ch));
        }
        auto [ch, size] = Utf8::decode_rune_in_string(text().from(pos()));
        if (size == 0) return "";
        if (ch == Utf8::rune_error && size == 1) {
            inc_pos(1);
            return "";
        }
        inc_pos(size);
        return Str(rune_to_str(ch));
    }

    void scan_expected_char(rune ch) {
        if (char_() == ch) inc_pos(1);
        else error(X_0_expected, pos(), 0, Args(Str(rune_to_str(ch))));
    }

    void scan_digits() {
        auto start = pos();
        while (pos() < end && StringUtil::is_digit(char_())) inc_pos(1);
        scanner->token_value_ = text().sub(start, pos());
    }

    void run() {
        any_unicode_mode_or_non_annex_b = any_unicode_mode || !annex_b;
        scan_disjunction(false);
        for (auto reference : group_name_references) {
            if (!group_specifiers[reference.name]) {
                error(There_is_no_capturing_group_named_0_in_this_regular_expression, reference.pos,
                      reference.end - reference.pos, Args(reference.name));
                if (len(group_specifiers) > 0) {
                    auto suggestion = get_spelling_suggestion_for_strings(reference.name, Maps::keys(group_specifiers));
                    if (suggestion != "")
                        error(Did_you_mean_0, reference.pos, reference.end - reference.pos, Args(suggestion));
                }
            }
        }
        for (auto escape : decimal_escapes) {
            if (escape.value > number_of_capturing_groups) {
                if (number_of_capturing_groups > 0) {
                    error(
                        This_backreference_refers_to_a_group_that_does_not_exist_There_are_only_0_capturing_groups_in_this_regular_expression,
                        escape.pos, escape.end - escape.pos, Args(number_of_capturing_groups));
                } else {
                    error(
                        This_backreference_refers_to_a_group_that_does_not_exist_There_are_no_capturing_groups_in_this_regular_expression,
                        escape.pos, escape.end - escape.pos, nullptr);
                }
            }
        }
    }
};

}
