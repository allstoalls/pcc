// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

void reset() { *this = default_scanner(); }

TextRange token_range() { return new_text_range(token_start_, pos); }

void reset_pos(int pos) {
    if (pos < 0) panic(Str("Cannot reset token state to negative position"));
    this->pos = pos;
    full_start_pos = pos;
    token_start_ = pos;
}

void reset_token_state(int pos) {
    reset_pos(pos);
    token_ = KindUnknown;
    token_value_ = "";
    token_flags_ = TokenFlagsNone;
}

void set_skip_jsdoc_leading_asterisks(bool skip) {
    if (skip) skip_jsdoc_leading_asterisks += 1;
    else skip_jsdoc_leading_asterisks += -1;
}

bool has_extended_unicode_escape() { return (token_flags_ & TokenFlagsExtendedUnicodeEscape) != TokenFlags(0); }

bool has_preceding_line_break() { return (token_flags_ & TokenFlagsPrecedingLineBreak) != TokenFlags(0); }

bool has_preceding_jsdoc_comment() { return (token_flags_ & TokenFlagsPrecedingJSDocComment) != TokenFlags(0); }

bool has_preceding_jsdoc_leading_asterisks() {
    return (token_flags_ & TokenFlagsPrecedingJSDocLeadingAsterisks) != TokenFlags(0);
}

bool has_preceding_jsdoc_with_see_or_link() {
    return (token_flags_ & TokenFlagsPrecedingJSDocWithSeeOrLink) != TokenFlags(0);
}

void scan_jsdoc_comment_for_tags(Str comment_text) {
    for (int i; (i = Strings::index_byte(comment_text, '@')) >= 0;) {
        comment_text = comment_text.from(i + 1);
        if (has_jsdoc_tag(comment_text, {"see", "link", "linkcode", "linkplain"})) {
            token_flags_ |= TokenFlagsPrecedingJSDocWithSeeOrLink;
            return;
        }
    }
}

void set_text(Str text) {
    this->text = text;
    end = len(text);
    static_cast<ScannerState&>(*this) = ScannerState{};
}

void set_language_variant(LanguageVariant language_variant) { this->language_variant = language_variant; }

ScriptTarget language_version() {
    if (script_target == ScriptTargetNone) return ScriptTargetLatest;
    return script_target;
}

COLD void error_at(Message* diagnostic, int pos, int length, Slice<Any> args) {
    if (on_error != nullptr) on_error(diagnostic, pos, length, args);
}

rune char_() {
    if (pos < end) return rune(text[pos]);
    return -1;
}

rune char_at(int offset) {
    if (pos + offset < end) return rune(text[pos + offset]);
    return -1;
}

Tup2<rune, int> char_and_size() {
    if (pos < end) {
        if (auto b = text[pos]; b < Utf8::rune_self) return {rune(b), 1};
    }
    return Utf8::decode_rune_in_string(text.from(pos));
}

template <class F> void scan_ascii_while(const F& pred) {
    auto p = text.p + pos, e = text.p + end;
    while (p < e && u8(*p) < Utf8::rune_self && pred(u8(*p))) p++;
    pos = int(p - text.p);
}

SLOW Ast::Kind scan() {
    full_start_pos = pos;
    token_flags_ = TokenFlagsNone;
    if (LIKELY(skip_trivia)) {
        auto p = text.p + pos, e = text.p + end;
        constexpr u64 breaks = 1 << '\n' | 1 << '\r',
                      blanks = u64(1) << ' ' | 1 << '\t' | 1 << '\v' | 1 << '\f' | breaks;
        for (; p < e && u8(*p) <= ' ' && blanks >> *p & 1;
             p++)
            if (breaks >> *p & 1) token_flags_ |= TokenFlagsPrecedingLineBreak;
        pos = int(p - text.p);
        if (auto kind = p < e ? token_of_char[u8(*p)] : KindUnknown; kind != KindUnknown) {
            token_start_ = pos;
            if (kind != KindIdentifier) {
                ++pos;
                return token_ = kind;
            }
            if (auto stop = ascii_name_end(p + 1, e)) {
                pos = int(stop - text.p);
                token_value_ = Str(p, int(stop - p));
                return token_ = get_identifier_token(token_value_);
            }
        } else if (e - p > 1) {
            auto is = *p == '.' && token_of_char[u8(p[1])] == KindIdentifier ? KindDotToken
                : *p != '='                                                  ? KindUnknown
                : p[1] == ' '                                                ? KindEqualsToken
                : p[1] == '>'                                                ? KindEqualsGreaterThanToken
                                                                             : KindUnknown;
            if (is != KindUnknown) {
                token_start_ = pos;
                pos += is == KindEqualsGreaterThanToken ? 2 : 1;
                return token_ = is;
            }
        }
    }
    return scan_other();
}

INLINE Ast::Kind take(int length, Ast::Kind kind) {
    pos += length;
    return kind;
}

bool scan_conflict_marker() {
    if (char_at(1) != char_() || !is_conflict_marker_trivia(text, pos)) return false;
    auto report = [this](Message* message, int pos, int length, Slice<Any> args) {
        error_at(message, pos, length, args);
    };
    pos = scan_conflict_marker_trivia(text, pos, report);
    token_ = KindConflictMarkerTrivia;
    return true;
}

Ast::Kind scan_other() {
    while (true) {
        if (skip_trivia)
            while (pos < end && text[pos] == ' ') pos++;
        auto ch = char_();
        token_start_ = pos;
        if (auto kind = token_of_char[ch & 255]; ch >= 0 && kind != KindUnknown) {
            if (kind != KindIdentifier) {
                ++pos;
                return token_ = kind;
            }
            scan_identifier(0, IdentifierVariantStandard);
            return token_ = get_identifier_token(token_value_);
        }
        switch (ch) {
            case '\t': case 0xb: case 0xc: case ' ': {
                ++pos;
                if (skip_trivia) continue;
                while (true) {
                    auto [ch, size] = char_and_size();
                    if (!StringUtil::is_white_space_single_line(ch)) break;
                    pos += size;
                }
                token_ = KindWhitespaceTrivia;
                break;
            }
            case '\n': case '\r':
                token_flags_ |= TokenFlagsPrecedingLineBreak;
                if (skip_trivia) {
                    ++pos;
                    scan_ascii_while([&](u8 b) { return b == ' ' || b >= '\t' && b <= '\r'; });
                    continue;
                }
                token_ = take(ch == '\r' && char_at(1) == '\n' ? 2 : 1, KindNewLineTrivia);
                break;
            case '!':
                if (char_at(1) == '=')
                    if (char_at(2) == '=') token_ = take(3, KindExclamationEqualsEqualsToken);
                    else token_ = take(2, KindExclamationEqualsToken);
                else token_ = take(1, KindExclamationToken);
                break;
            case '"': case '\'':
                token_value_ = scan_string(false);
                token_ = KindStringLiteral;
                break;
            case '`': token_ = scan_template_and_set_token_value(false); break;
            case '%': token_ = char_at(1) == '=' ? take(2, KindPercentEqualsToken) : take(1, KindPercentToken); break;
            case '&': {
                auto next = char_at(1);
                if (next == '&')
                    if (char_at(2) == '=') token_ = take(3, KindAmpersandAmpersandEqualsToken);
                    else token_ = take(2, KindAmpersandAmpersandToken);
                else if (next == '=') token_ = take(2, KindAmpersandEqualsToken);
                else token_ = take(1, KindAmpersandToken);
                break;
            }
            case '*': {
                if (auto next = char_at(1); next == '=') {
                    token_ = take(2, KindAsteriskEqualsToken);
                } else if (next == '*') {
                    if (char_at(2) == '=') token_ = take(3, KindAsteriskAsteriskEqualsToken);
                    else token_ = take(2, KindAsteriskAsteriskToken);
                } else {
                    ++pos;
                    if (skip_jsdoc_leading_asterisks != 0 && !(token_flags_ & TokenFlagsPrecedingJSDocLeadingAsterisks)
                        && (token_flags_ & TokenFlagsPrecedingLineBreak)) {
                        token_flags_ |= TokenFlagsPrecedingJSDocLeadingAsterisks;
                        continue;
                    }
                    token_ = KindAsteriskToken;
                }
                break;
            }
            case '+': {
                auto next = char_at(1);
                if (next == '=') token_ = take(2, KindPlusEqualsToken);
                else if (next == '+') token_ = take(2, KindPlusPlusToken);
                else token_ = take(1, KindPlusToken);
                break;
            }
            case '-': {
                auto next = char_at(1);
                if (next == '=') token_ = take(2, KindMinusEqualsToken);
                else if (next == '-') token_ = take(2, KindMinusMinusToken);
                else token_ = take(1, KindMinusToken);
                break;
            }
            case '.': {
                auto next = char_at(1);
                if (StringUtil::is_digit(next)) token_ = scan_number();
                else if (next == '.' && char_at(2) == '.') token_ = take(3, KindDotDotDotToken);
                else token_ = take(1, KindDotToken);
                break;
            }
            case '/': {
                if (char_at(1) == '/') {
                    pos += 2;
                    while (true) {
                        scan_ascii_while([&](u8 b) { return b != '\n' && b != '\r'; });
                        auto [ch1, size] = char_and_size();
                        if (size == 0 || StringUtil::is_line_break(ch1)) break;
                        pos += size;
                    }
                    process_comment_directive(token_start_, pos, false);
                    if (skip_trivia) continue;
                    token_ = KindSingleLineCommentTrivia;
                    return token_;
                }
                if (char_at(1) == '*') {
                    pos += 2;
                    auto is_jsdoc = char_() == '*' && char_at(1) != '/';
                    bool comment_closed = false;
                    auto last_line_start = token_start_;
                    for (auto p = text.p + pos + 1, e = text.p + end;
                         ;) {
                        p = p < e ? static_cast<const char*>(memchr(p, '/', usize(e - p))) : nullptr;
                        if (!p) {
                            pos = end;
                            break;
                        }
                        ++p;
                        if (p[-2] == '*') {
                            pos = int(p - text.p);
                            comment_closed = true;
                            break;
                        }
                    }
                    for (int i = pos; i > token_start_; --i)
                        if (u8 b = text[i - 1]; b == '\n' || b == '\r'
                            || (b == 0xA8 || b == 0xA9) && i - token_start_ > 3 && text[i - 2] == 0x80
                                && text[i - 3] == 0xE2) {
                            last_line_start = i;
                            token_flags_ |= TokenFlagsPrecedingLineBreak;
                            break;
                        }
                    if (is_jsdoc) {
                        token_flags_ |= TokenFlagsPrecedingJSDocComment;
                        scan_jsdoc_comment_for_tags(text.sub(token_start_, pos));
                    }
                    process_comment_directive(last_line_start, pos, true);
                    if (!comment_closed) error(Asterisk_Slash_expected);
                    if (skip_trivia) continue;
                    if (!comment_closed) token_flags_ |= TokenFlagsUnterminated;
                    token_ = KindMultiLineCommentTrivia;
                    return token_;
                }
                token_ = char_at(1) == '=' ? take(2, KindSlashEqualsToken) : take(1, KindSlashToken);
                break;
            }
            case '0': {
                if (char_at(1) == 'X' || char_at(1) == 'x') {
                    auto start = pos;
                    pos += 2;
                    auto digits = scan_hex_digits(1, true, true);
                    if (digits == "") {
                        error(Hexadecimal_digit_expected);
                        digits = "0";
                    }
                    auto raw_text = text.sub(start, pos);
                    token_value_ = Strings::has_prefix(raw_text, "0x") && raw_text.from(2) == digits
                        ? raw_text
                        : Str("0x") + digits;
                    token_flags_ |= TokenFlagsHexSpecifier;
                    token_ = scan_big_int_suffix();
                    break;
                }
                if (auto letter = char_at(1) | 0x20; letter == 'b' || letter == 'o') {
                    pos += 2;
                    auto digits = scan_binary_or_octal_digits(letter == 'b' ? 2 : 8);
                    if (digits == "") {
                        error(letter == 'b' ? Binary_digit_expected : Octal_digit_expected);
                        digits = "0";
                    }
                    token_value_ = (letter == 'b' ? Str("0b") : "0o") + digits;
                    token_flags_ |= letter == 'b' ? TokenFlagsBinarySpecifier : TokenFlagsOctalSpecifier;
                    token_ = scan_big_int_suffix();
                    break;
                }
                [[fallthrough]];
            }
            case '1': case '2': case '3': case '4': case '5': case '6': case '7': case '8':
            case '9': token_ = scan_number(); break;
            case '<':
                if (scan_conflict_marker()) {
                    if (skip_trivia) continue;
                    return token_;
                }
                if (char_at(1) == '<')
                    if (char_at(2) == '=') token_ = take(3, KindLessThanLessThanEqualsToken);
                    else token_ = take(2, KindLessThanLessThanToken);
                else if (char_at(1) == '=') token_ = take(2, KindLessThanEqualsToken);
                else if (language_variant == LanguageVariantJSX && char_at(1) == '/' && char_at(2) != '*')
                    token_ = take(2, KindLessThanSlashToken);
                else token_ = take(1, KindLessThanToken);
                break;
            case '=':
                if (scan_conflict_marker()) {
                    if (skip_trivia) continue;
                    return token_;
                }
                if (char_at(1) == '=')
                    if (char_at(2) == '=') token_ = take(3, KindEqualsEqualsEqualsToken);
                    else token_ = take(2, KindEqualsEqualsToken);
                else if (char_at(1) == '>') token_ = take(2, KindEqualsGreaterThanToken);
                else token_ = take(1, KindEqualsToken);
                break;
            case '>':
                if (scan_conflict_marker()) {
                    if (skip_trivia) continue;
                    return token_;
                }
                token_ = take(1, KindGreaterThanToken);
                break;
            case '?':
                if (char_at(1) == '.' && !StringUtil::is_digit(char_at(2))) token_ = take(2, KindQuestionDotToken);
                else if (char_at(1) == '?')
                    if (char_at(2) == '=') token_ = take(3, KindQuestionQuestionEqualsToken);
                    else token_ = take(2, KindQuestionQuestionToken);
                else token_ = take(1, KindQuestionToken);
                break;
            case '^': token_ = char_at(1) == '=' ? take(2, KindCaretEqualsToken) : take(1, KindCaretToken); break;
            case '|':
                if (scan_conflict_marker()) {
                    if (skip_trivia) continue;
                    return token_;
                }
                if (char_at(1) == '|')
                    if (char_at(2) == '=') token_ = take(3, KindBarBarEqualsToken);
                    else token_ = take(2, KindBarBarToken);
                else if (char_at(1) == '=') token_ = take(2, KindBarEqualsToken);
                else token_ = take(1, KindBarToken);
                break;
            case '\\':
                if (scan_identifier(0, IdentifierVariantStandard)) token_ = get_identifier_token(token_value_);
                else scan_invalid_character();
                break;
            case '#':
                if (char_at(1) == '!') {
                    if (pos == 0) {
                        pos += 2;
                        for (auto [ch, size] = char_and_size(); size > 0 && !StringUtil::is_line_break(ch);
                             tie(ch, size) = char_and_size())
                            pos += size;
                        continue;
                    }
                    error_at(X_can_only_be_used_at_the_start_of_a_file, pos, 2, nullptr);
                    token_ = take(2, KindUnknown);
                    break;
                }
                if (!scan_identifier(1, IdentifierVariantStandard)) {
                    error_at(Invalid_character, pos - 1, 1, nullptr);
                    token_value_ = "#";
                }
                token_ = KindPrivateIdentifier;
                break;
            default: {
                if (ch < 0) {
                    token_ = KindEndOfFile;
                    break;
                }
                if (scan_identifier(0, IdentifierVariantStandard)) {
                    token_ = get_identifier_token(token_value_);
                    break;
                }
                auto [ch, size] = char_and_size();
                if (ch == Utf8::rune_error) {
                    error_at(File_appears_to_be_binary, 0, 0, nullptr);
                    pos = len(text);
                    token_ = KindNonTextFileMarkerTrivia;
                    break;
                }
                if (StringUtil::is_white_space_single_line(ch)) {
                    pos += size;
                    if (skip_trivia) continue;
                    while (true) {
                        tie(ch, size) = char_and_size();
                        if (!StringUtil::is_white_space_single_line(ch)) break;
                        pos += size;
                    }
                    token_ = KindWhitespaceTrivia;
                    return token_;
                }
                if (StringUtil::is_line_break(ch)) {
                    token_flags_ |= TokenFlagsPrecedingLineBreak;
                    pos += size;
                    continue;
                }
                scan_invalid_character();
                break;
            }
        }
        return token_;
    }
}

void process_comment_directive(int start, int end, bool multiline) {
    auto pos = start;
    if (multiline) {
        while (pos < end && (text[pos] == ' ' || text[pos] == '\t')) pos++;
        while (pos < end && (text[pos] == '/' || text[pos] == '*')) pos++;
    } else {
        pos += 2;
        while (pos < end && text[pos] == '/') pos++;
    }
    while (pos < end && (text[pos] == ' ' || text[pos] == '\t')) pos++;
    if (!(pos < end && text[pos] == '@')) return;
    ++pos;
    CommentDirectiveKind kind{};
    if (Strings::has_prefix(text.from(pos), "ts-expect-error")) kind = CommentDirectiveKindExpectError;
    else if (Strings::has_prefix(text.from(pos), "ts-ignore")) kind = CommentDirectiveKindIgnore;
    else return;
    comment_directives_.push(CommentDirective{.loc = new_text_range(start, end), .kind = kind});
}

Ast::Kind re_scan_less_than_token() {
    if (token_ == KindLessThanLessThanToken) {
        pos = token_start_ + 1;
        token_ = KindLessThanToken;
    }
    return token_;
}

Ast::Kind re_scan_greater_than_token() {
    if (token_ == KindGreaterThanToken) re_scan_greater_than_token_inner();
    return token_;
}

void re_scan_greater_than_token_inner() {
    pos = token_start_ + 1;
    if (char_() == '>') {
        if (char_at(1) == '>')
            if (char_at(2) == '=') token_ = take(3, KindGreaterThanGreaterThanGreaterThanEqualsToken);
            else token_ = take(2, KindGreaterThanGreaterThanGreaterThanToken);
        else if (char_at(1) == '=') token_ = take(2, KindGreaterThanGreaterThanEqualsToken);
        else token_ = take(1, KindGreaterThanGreaterThanToken);
    } else if (char_() == '=') {
        token_ = take(1, KindGreaterThanEqualsToken);
    }
}

Ast::Kind re_scan_template_token(bool is_tagged_template) {
    pos = token_start_;
    token_ = scan_template_and_set_token_value(!is_tagged_template);
    return token_;
}

Ast::Kind re_scan_asterisk_equals_token() {
    if (token_ != KindAsteriskEqualsToken) panic(Str("'ReScanAsteriskEqualsToken' should only be called on a '*='"));
    pos = token_start_ + 1;
    token_ = KindEqualsToken;
    return token_;
}

Ast::Kind re_scan_slash_token(Slice<bool> report_errors) {
    auto should_report_errors = len(report_errors) > 0 && report_errors[0];
    if (token_ == KindSlashToken || token_ == KindSlashEqualsToken) {
        auto start_of_reg_exp_body = token_start_ + 1;
        auto p = start_of_reg_exp_body;
        bool in_escape = false;
        bool named_capture_groups = false;
        bool in_character_class = false;
        while (true) {
            if (p >= end) {
                token_flags_ |= TokenFlagsUnterminated;
                goto loop_break;
            }
            if (auto ch = rune(text[p]); StringUtil::is_line_break(ch)) {
                token_flags_ |= TokenFlagsUnterminated;
                goto loop_break;
            } else if (in_escape) {
                in_escape = false;
            } else if (ch == '/' && !in_character_class) {
                goto loop_break;
            } else if (ch == '[') {
                in_character_class = true;
            } else if (ch == '\\') {
                in_escape = true;
            } else if (ch == ']') {
                in_character_class = false;
            } else if (!in_character_class && ch == '(' && p + 1 < end && text[p + 1] == '?' && p + 2 < end
                       && text[p + 2] == '<' && (p + 3 >= end || text[p + 3] != '=' && text[p + 3] != '!')) {
                named_capture_groups = true;
            }
            ++p;
        }
    loop_break:;
        auto end_of_reg_exp_body = p;
        if (token_flags_ & TokenFlagsUnterminated) {
            p = start_of_reg_exp_body;
            in_escape = false;
            int character_class_depth = 0;
            bool in_decimal_quantifier = false;
            int group_depth = 0;
            while (p < end_of_reg_exp_body) {
                auto ch = rune(text[p]);
                if (in_escape) {
                    in_escape = false;
                } else if (ch == '\\') {
                    in_escape = true;
                } else if (ch == '[') {
                    ++character_class_depth;
                } else if (ch == ']' && character_class_depth != 0) {
                    --character_class_depth;
                } else if (character_class_depth == 0) {
                    if (ch == '{') {
                        in_decimal_quantifier = true;
                    } else if (ch == '}' && in_decimal_quantifier) {
                        in_decimal_quantifier = false;
                    } else if (!in_decimal_quantifier) {
                        if (ch == '(') group_depth++;
                        else if (ch == ')' && group_depth != 0) group_depth--;
                        else if (ch == ')' || ch == ']' || ch == '}') break;
                    }
                }
                ++p;
            }
            while (p > start_of_reg_exp_body) {
                auto [ch, size] = Utf8::decode_last_rune_in_string(text.to(p));
                if (StringUtil::is_white_space_like(ch) || ch == ';') p -= size;
                else break;
            }
            error_at(Unterminated_regular_expression_literal, token_start_, p - token_start_, nullptr);
        } else {
            ++p;
            RegularExpressionFlags reg_exp_flags{};
            while (p < end) {
                auto [ch, size] = Utf8::decode_rune_in_string(text.from(p));
                if (ch == Utf8::rune_error || !is_identifier_part(ch)) break;
                if (should_report_errors) {
                    auto [flag, ok] = char_code_to_reg_exp_flag.find(ch);
                    if (!ok) {
                        error_at(Unknown_regular_expression_flag, p, size, nullptr);
                    } else if (reg_exp_flags & flag) {
                        error_at(Duplicate_regular_expression_flag, p, size, nullptr);
                    } else if (((reg_exp_flags | flag) & RegularExpressionFlagsAnyUnicodeMode)
                               == RegularExpressionFlagsAnyUnicodeMode) {
                        error_at(The_Unicode_u_flag_and_the_Unicode_Sets_v_flag_cannot_be_set_simultaneously, p, size,
                                 nullptr);
                    } else {
                        reg_exp_flags |= flag;
                        check_regular_expression_flag_availability(flag, p, size);
                    }
                }
                p += size;
            }
            if (should_report_errors) {
                pos = start_of_reg_exp_body;
                auto save_end = end;
                auto save_token_pos = token_start_;
                auto save_token_flags = token_flags_;
                end = end_of_reg_exp_body;
                auto parser =
                    create(RegExpParser{.scanner = this,
                                        .end = end_of_reg_exp_body,
                                        .reg_exp_flags = reg_exp_flags,
                                        .any_unicode_mode = (reg_exp_flags & RegularExpressionFlagsAnyUnicodeMode)
                                            != RegularExpressionFlags(0),
                                        .unicode_sets_mode = (reg_exp_flags & RegularExpressionFlagsUnicodeSets)
                                            != RegularExpressionFlags(0),
                                        .annex_b = true,
                                        .named_capture_groups = named_capture_groups,
                                        .group_specifiers = make_map<Str, bool>()});
                parser->run();
                end = save_end;
                pos = p;
                token_start_ = save_token_pos;
                token_flags_ = save_token_flags;
            } else {
                pos = p;
            }
        }
        pos = p;
        token_value_ = text.sub(token_start_, pos);
        token_ = KindRegularExpressionLiteral;
    }
    return token_;
}

Ast::Kind re_scan_jsx_token(bool allow_multiline_jsx_text) {
    pos = full_start_pos;
    token_start_ = full_start_pos;
    token_ = scan_jsx_token_ex(allow_multiline_jsx_text);
    return token_;
}

Ast::Kind re_scan_hash_token() {
    if (token_ == KindPrivateIdentifier) {
        pos = token_start_ + 1;
        token_ = KindHashToken;
    }
    return token_;
}

Ast::Kind re_scan_question_token() {
    if (token_ != KindQuestionQuestionToken) panic(Str("'reScanQuestionToken' should only be called on a '?\?'"));
    pos = token_start_ + 1;
    token_ = KindQuestionToken;
    return token_;
}

Ast::Kind scan_jsx_token_ex(bool allow_multiline_jsx_text) {
    full_start_pos = pos;
    token_start_ = pos;
    if (auto ch = char_(); ch < 0) {
        token_ = KindEndOfFile;
    } else if (ch == '<') {
        token_ = char_at(1) == '/' ? take(2, KindLessThanSlashToken) : take(1, KindLessThanToken);
    } else if (ch == '{') {
        token_ = take(1, KindOpenBraceToken);
    } else {
        int first_non_whitespace = 0;
        while (true) {
            auto [ch, size] = char_and_size();
            if (size == 0 || ch == '{') break;
            if (ch == '<') {
                if (scan_conflict_marker()) return token_;
                break;
            }
            if (ch == '>') error_at(Unexpected_token_Did_you_mean_or_gt, pos, 1, nullptr);
            else if (ch == '}') error_at(Unexpected_token_Did_you_mean_or_rbrace, pos, 1, nullptr);
            if (StringUtil::is_line_break(ch) && first_non_whitespace == 0) first_non_whitespace = -1;
            else if (!allow_multiline_jsx_text && StringUtil::is_line_break(ch) && first_non_whitespace > 0) break;
            else if (!StringUtil::is_white_space_like(ch)) first_non_whitespace = pos;
            pos += size;
        }
        token_value_ = text.sub(full_start_pos, pos);
        token_ = KindJsxText;
        if (first_non_whitespace == -1) token_ = KindJsxTextAllWhiteSpaces;
    }
    return token_;
}

Ast::Kind scan_jsx_identifier() {
    if (token_ != KindPrivateIdentifier && token_is_identifier_or_keyword(token_)) {
        token_value_ += scan_identifier_parts(IdentifierVariantJSX);
        token_ = get_identifier_token(token_value_);
    }
    return token_;
}

Ast::Kind scan_jsx_attribute_value() {
    full_start_pos = pos;
    for (auto [ch, size] = char_and_size(); size > 0 && StringUtil::is_white_space_like(ch);
         tie(ch, size) = char_and_size())
        pos += size;
    token_start_ = pos;
    switch (char_()) {
        case '"': case '\'':
            token_value_ = scan_string(true);
            token_ = KindStringLiteral;
            return token_;
        default: return scan();
    }
}

Ast::Kind scan_jsdoc_comment_text_token(bool in_backticks) {
    full_start_pos = pos;
    token_flags_ = TokenFlagsNone;
    if (pos >= len(text)) {
        token_ = KindEndOfFile;
        return token_;
    }
    token_start_ = pos;
    while (pos < end && plain_comment_byte[u8(text[pos])]) pos++;
    for (auto [ch, size] = char_and_size(); pos < len(text) && !StringUtil::is_line_break(ch) && ch != '`';
         tie(ch, size) = char_and_size()) {
        if (!in_backticks) {
            if (ch == '{') {
                break;
            } else if (ch == '@' && pos >= 0) {
                auto [previous, _1] = Utf8::decode_last_rune_in_string(text.to(pos));
                if (StringUtil::is_white_space_single_line(previous)) {
                    auto [next, _2] = Utf8::decode_rune_in_string(text.from(pos + size));
                    if (is_identifier_start(next)) break;
                }
            }
        }
        pos += size;
    }
    if (pos == token_start_) return scan_jsdoc_token();
    token_value_ = text.sub(token_start_, pos);
    token_ = KindJSDocCommentTextToken;
    return token_;
}

bool can_follow_jsdoc_at() {
    if (pos >= len(text)) return true;
    auto [ch, _1] = Utf8::decode_rune_in_string(text.from(pos));
    return is_identifier_start(ch) || StringUtil::is_white_space_single_line(ch) || StringUtil::is_line_break(ch);
}

Ast::Kind scan_jsdoc_token() {
    full_start_pos = pos;
    token_flags_ = TokenFlagsNone;
    if (pos >= len(text)) {
        token_ = KindEndOfFile;
        return token_;
    }
    token_start_ = pos;
    auto [ch, size] = char_and_size();
    pos += size;
    switch (ch) {
        case '\t': case 0xb: case 0xc: case ' ':
            for (auto [ch2, size2] = char_and_size(); size2 > 0 && StringUtil::is_white_space_single_line(ch2);
                 tie(ch2, size2) = char_and_size())
                pos += size2;
            token_ = KindWhitespaceTrivia;
            return token_;
        case '@': token_ = KindAtToken; return token_;
        case '\r':
            if (char_() == '\n') pos++;
            [[fallthrough]];
        case '\n':
            token_flags_ |= TokenFlagsPrecedingLineBreak;
            token_ = KindNewLineTrivia;
            return token_;
        case '*': token_ = KindAsteriskToken; return token_;
        case '{': token_ = KindOpenBraceToken; return token_;
        case '}': token_ = KindCloseBraceToken; return token_;
        case '[': token_ = KindOpenBracketToken; return token_;
        case ']': token_ = KindCloseBracketToken; return token_;
        case '(': token_ = KindOpenParenToken; return token_;
        case ')': token_ = KindCloseParenToken; return token_;
        case '<': token_ = KindLessThanToken; return token_;
        case '>': token_ = KindGreaterThanToken; return token_;
        case '=': token_ = KindEqualsToken; return token_;
        case ',': token_ = KindCommaToken; return token_;
        case '.': token_ = KindDotToken; return token_;
        case '`': token_ = KindBacktickToken; return token_;
        case '#': token_ = KindHashToken; return token_;
    }
    pos = token_start_;
    if (scan_identifier(0, IdentifierVariantJSX)) {
        token_ = get_identifier_token(token_value_);
        return token_;
    }
    pos = token_start_ + size;
    token_ = KindUnknown;
    return token_;
}

bool scan_identifier(int prefix_length, IdentifierVariant variant) {
    auto start = pos;
    pos += prefix_length;
    auto identifier_start = pos;
    auto ch = char_();
    if (variant != IdentifierVariantJSX && ch >= 0 && token_of_char[ch & 255] == KindIdentifier) {
        if (auto p = ascii_name_end(text.p + pos + 1, text.p + end)) {
            pos = int(p - text.p);
            token_value_ = text.sub(start, pos);
            return true;
        }
    }
    int size{};
    tie(ch, size) = char_and_size();
    if (is_identifier_start(ch)) {
        LanguageVariant language_variant = LanguageVariantStandard;
        if (variant == IdentifierVariantJSX) language_variant = LanguageVariantJSX;
        while (true) {
            pos += size;
            tie(ch, size) = char_and_size();
            if (!is_identifier_part_ex(ch, language_variant)) break;
        }
        token_value_ = text.sub(start, pos);
        if (ch == '\\') token_value_ += scan_identifier_parts(variant);
        return true;
    }
    if (ch == '\\') {
        if (auto [escaped, ok] =
                scan_identifier_escape(is_identifier_start, variant == IdentifierVariantRegExpGroupName);
            ok) {
            token_value_ =
                text.sub(start, identifier_start) + Str(rune_to_str(escaped)) + scan_identifier_parts(variant);
            return true;
        }
    }
    return false;
}

COLD Str scan_identifier_parts(IdentifierVariant variant) {
    Strings::Builder sb{};
    auto start = pos;
    LanguageVariant language_variant = LanguageVariantStandard;
    if (variant == IdentifierVariantJSX) language_variant = LanguageVariantJSX;
    while (true) {
        auto [ch, size] = char_and_size();
        if (is_identifier_part_ex(ch, language_variant)) {
            pos += size;
            continue;
        }
        if (ch == '\\') {
            auto escape_start = pos;
            auto [escaped, ok] =
                scan_identifier_escape([&](rune ch) { return is_identifier_part_ex(ch, language_variant); },
                                       variant == IdentifierVariantRegExpGroupName);
            if (ok) {
                sb.write_string(text.sub(start, escape_start));
                sb.write_rune(escaped);
                start = pos;
                continue;
            }
        }
        break;
    }
    sb.write_string(text.sub(start, pos));
    return Name(sb.view());
}

COLD Tup2<rune, bool> scan_identifier_escape(Func<bool(rune)> is_valid, bool allow_surrogate_pair_escape) {
    auto escaped = peek_unicode_escape();
    if (escaped >= 0 && is_valid(escaped)) return {scan_unicode_escape(true), true};
    if (allow_surrogate_pair_escape && char_at(2) != '{' && StringUtil::is_high_surrogate(escaped)) {
        auto saved_pos = pos;
        auto saved_token_flags = token_flags_;
        scan_unicode_escape(false);
        if (char_at(2) != '{') {
            if (auto [code_point, ok] = scan_low_surrogate_escape(escaped); ok && is_valid(code_point))
                return {code_point, true};
        }
        pos = saved_pos;
        token_flags_ = saved_token_flags;
    }
    return {0, false};
}

Str scan_string(bool jsx_attribute_string) {
    auto quote = char_();
    if (quote == '\'') token_flags_ |= TokenFlagsSingleQuote;
    ++pos;
    auto start = pos;
    pos = int(plain_text_end(text.p + pos, text.p + end, char(quote)) - text.p);
    if (char_() == quote) return text.sub(start, pos++);
    Strings::Builder sb{};
    while (true) {
        pos = int(plain_text_end(text.p + pos, text.p + end, char(quote)) - text.p);
        auto ch = char_();
        if (ch < 0) {
            sb.write_string(text.sub(start, pos));
            token_flags_ |= TokenFlagsUnterminated;
            error(Unterminated_string_literal);
            break;
        }
        if (ch == quote) {
            sb.write_string(text.sub(start, pos));
            ++pos;
            break;
        }
        if (ch == '\\' && !jsx_attribute_string) {
            sb.write_string(text.sub(start, pos));
            sb.write_string(
                scan_escape_sequence(EscapeSequenceScanningFlagsString | EscapeSequenceScanningFlagsReportErrors));
            start = pos;
            continue;
        }
        if ((ch == '\n' || ch == '\r') && !jsx_attribute_string) {
            sb.write_string(text.sub(start, pos));
            token_flags_ |= TokenFlagsUnterminated;
            error(Unterminated_string_literal);
            break;
        }
        ++pos;
    }
    return Name(sb.view());
}

Ast::Kind scan_template_and_set_token_value(bool should_emit_invalid_escape_error) {
    auto started_with_backtick = char_() == '`';
    ++pos;
    auto start = pos;
    auto parts = make_slice<Str>(0, 4);
    Ast::Kind token{};
    while (true) {
        scan_ascii_while([&](u8 b) { return b != '`' && b != '$' && b != '\\' && b != '\r'; });
        auto ch = char_();
        if (ch < 0 || ch == '`') {
            parts.push(text.sub(start, pos));
            if (ch == '`') {
                ++pos;
            } else {
                token_flags_ |= TokenFlagsUnterminated;
                error(Unterminated_template_literal);
            }
            token = started_with_backtick ? KindNoSubstitutionTemplateLiteral : KindTemplateTail;
            break;
        }
        if (ch == '$' && char_at(1) == '{') {
            parts.push(text.sub(start, pos));
            pos += 2;
            token = started_with_backtick ? KindTemplateHead : KindTemplateMiddle;
            break;
        }
        if (ch == '\\') {
            parts.push(text.sub(start, pos));
            parts.push(
                scan_escape_sequence(EscapeSequenceScanningFlagsString
                                     | (should_emit_invalid_escape_error ? EscapeSequenceScanningFlagsReportErrors
                                                                         : EscapeSequenceScanningFlags(0))));
            start = pos;
            continue;
        }
        if (ch == '\r') {
            parts.push(text.sub(start, pos));
            ++pos;
            if (char_() == '\n') pos++;
            parts.push("\n");
            start = pos;
            continue;
        }
        ++pos;
    }
    token_value_ = Strings::join(parts, "");
    return token;
}

Str scan_escape_sequence(EscapeSequenceScanningFlags flags) {
    auto start = pos;
    ++pos;
    auto ch = char_();
    if (ch < 0) {
        error(Unexpected_end_of_text);
        return "";
    }
    ++pos;
    switch (ch) {
        case '0':
            if (!StringUtil::is_digit(char_())) return "\000";
            [[fallthrough]];
        case '1': case '2': case '3':
            if (StringUtil::is_octal_digit(char_())) pos++;
            [[fallthrough]];
        case '4': case '5': case '6': case '7': {
            if (StringUtil::is_octal_digit(char_())) pos++;
            token_flags_ |= TokenFlagsContainsInvalidEscape;
            if (flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors) {
                auto [code, _1] = Strconv::parse_int(text.sub(start + 1, pos), 8, 32);
                if ((flags & EscapeSequenceScanningFlagsRegularExpression)
                    && !(flags & EscapeSequenceScanningFlagsAtomEscape) && ch != '0') {
                    error_at(
                        Octal_escape_sequences_and_backreferences_are_not_allowed_in_a_character_class_If_this_was_intended_as_an_escape_sequence_use_the_syntax_0_instead,
                        start, pos - start, Args(Fmt::sprintf("\\x%02x", Args(code))));
                } else {
                    error_at(Octal_escape_sequences_are_not_allowed_Use_the_syntax_0, start, pos - start,
                             Args(Fmt::sprintf("\\x%02x", Args(code))));
                }
                return Str(rune_to_str(rune(code)));
            }
            return text.sub(start, pos);
        }
        case '8': case '9':
            token_flags_ |= TokenFlagsContainsInvalidEscape;
            if (flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors) {
                if ((flags & EscapeSequenceScanningFlagsRegularExpression)
                    && !(flags & EscapeSequenceScanningFlagsAtomEscape))
                    error_at(Decimal_escape_sequences_and_backreferences_are_not_allowed_in_a_character_class, start,
                             pos - start, nullptr);
                else error_at(Escape_sequence_0_is_not_allowed, start, pos - start, Args(text.sub(start, pos)));
                return Str(rune_to_str(ch));
            }
            return text.sub(start, pos);
        case 'b': return "\010"; case 't': return "\t"; case 'n': return "\n"; case 'v': return "\013";
        case 'f': return "\014"; case 'r': return "\r"; case '\'': return "'"; case '"': return "\"";
        case 'u': {
            auto extended = char_() == '{';
            pos -= 2;
            auto code_point = scan_unicode_escape((flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors)
                                                  != EscapeSequenceScanningFlags(0));
            if (extended) {
                if (!(flags & EscapeSequenceScanningFlagsAllowExtendedUnicodeEscape)) {
                    token_flags_ |= TokenFlagsContainsInvalidEscape;
                    if (flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors) {
                        error_at(
                            Unicode_escape_sequences_are_only_available_when_the_Unicode_u_flag_or_the_Unicode_Sets_v_flag_is_set,
                            start, pos - start, nullptr);
                    }
                }
                if (code_point < 0) return text.sub(start, pos);
                if (!(flags & EscapeSequenceScanningFlagsRegularExpression)
                    && StringUtil::is_high_surrogate(code_point)) {
                    if (auto [combined, ok] = scan_low_surrogate_escape(code_point); ok)
                        return Str(rune_to_str(combined));
                }
                return StringUtil::encode_js_string_rune(code_point);
            }
            if (code_point < 0) {
                return text.sub(start, pos);
            } else if (StringUtil::is_high_surrogate(code_point)) {
                if (!(flags & EscapeSequenceScanningFlagsRegularExpression)) {
                    if (auto [combined, ok] = scan_low_surrogate_escape(code_point); ok)
                        return Str(rune_to_str(combined));
                } else if ((flags & EscapeSequenceScanningFlagsAnyUnicodeMode) && char_() == '\\' && char_at(1) == 'u'
                           && char_at(2) != '{') {
                    auto saved_pos = pos;
                    auto next_code_point =
                        scan_unicode_escape((flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors)
                                            != EscapeSequenceScanningFlags(0));
                    if (StringUtil::is_low_surrogate(next_code_point))
                        return Str(rune_to_str(StringUtil::surrogate_pair_to_code_point(code_point, next_code_point)));
                    pos = saved_pos;
                }
            }
            return StringUtil::encode_js_string_rune(code_point);
        }
        case 'x': {
            for (; pos < start + 4; ++pos) {
                if (!StringUtil::is_hex_digit(char_())) {
                    token_flags_ |= TokenFlagsContainsInvalidEscape;
                    if (flags & EscapeSequenceScanningFlagsReportInvalidEscapeErrors) error(Hexadecimal_digit_expected);
                    return text.sub(start, pos);
                }
            }
            token_flags_ |= TokenFlagsHexEscape;
            auto [escaped_value, _2] = Strconv::parse_int(text.sub(start + 2, pos), 16, 32);
            return Str(rune_to_str(rune(escaped_value)));
        }
        case '\r':
            if (char_() == '\n') pos++;
            [[fallthrough]];
        case '\n': return "";
        default:
            if (ch >= Utf8::rune_self) {
                --pos;
                int size{};
                tie(ch, size) = Utf8::decode_rune_in_string(text.from(pos));
                pos += size;
            }
            if (ch == 0x2028 || ch == 0x2029) return "";
            if ((flags & EscapeSequenceScanningFlagsAnyUnicodeMode)
                || (flags & EscapeSequenceScanningFlagsRegularExpression)
                    && !(flags & EscapeSequenceScanningFlagsAnnexB) && is_identifier_part(ch)) {
                error_at(This_character_cannot_be_escaped_in_a_regular_expression, start, pos - start, nullptr);
            }
            return Str(rune_to_str(ch));
    }
}

COLD rune scan_unicode_escape(bool should_emit_invalid_escape_error) {
    pos += 2;
    auto start = pos;
    auto extended = char_() == '{';
    Str hex_digits{};
    if (extended) {
        ++pos;
        hex_digits = scan_hex_digits(1, true, false);
    } else {
        token_flags_ |= TokenFlagsUnicodeEscape;
        hex_digits = scan_hex_digits(4, false, false);
    }
    if (hex_digits == "") {
        token_flags_ |= TokenFlagsContainsInvalidEscape;
        if (should_emit_invalid_escape_error) error(Hexadecimal_digit_expected);
        return -1;
    }
    auto [hex_value, _1] = Strconv::parse_int(hex_digits, 16, 32);
    if (extended) {
        bool is_invalid_extended_escape = false;
        if (hex_value > 0x10FFFF) {
            if (should_emit_invalid_escape_error) {
                error_at(An_extended_Unicode_escape_value_must_be_between_0x0_and_0x10FFFF_inclusive, start + 1,
                         pos - start - 1, nullptr);
            }
            is_invalid_extended_escape = true;
        }
        if (pos >= end) {
            if (should_emit_invalid_escape_error) error(Unexpected_end_of_text);
            is_invalid_extended_escape = true;
        } else if (char_() == '}') {
            ++pos;
        } else {
            if (should_emit_invalid_escape_error) error(Unterminated_Unicode_escape_sequence);
            is_invalid_extended_escape = true;
        }
        if (is_invalid_extended_escape) {
            token_flags_ |= TokenFlagsContainsInvalidEscape;
            return -1;
        }
        token_flags_ |= TokenFlagsExtendedUnicodeEscape;
    }
    return rune(hex_value);
}

Tup2<rune, bool> scan_low_surrogate_escape(rune high) {
    if (char_() != '\\' || char_at(1) != 'u') return {0, false};
    auto saved_pos = pos;
    auto saved_token_flags = token_flags_;
    auto low = scan_unicode_escape(false);
    if (StringUtil::is_low_surrogate(low)) return {StringUtil::surrogate_pair_to_code_point(high, low), true};
    pos = saved_pos;
    token_flags_ = saved_token_flags;
    return {0, false};
}

rune peek_unicode_escape() {
    if (char_at(1) == 'u') {
        auto save_pos = pos;
        auto save_token_flags = token_flags_;
        auto code_point = scan_unicode_escape(false);
        pos = save_pos;
        token_flags_ = save_token_flags;
        return code_point;
    }
    return -1;
}

Ast::Kind scan_number() {
    auto start = pos;
    while (StringUtil::is_digit(char_())) pos++;
    if (int n = pos - start; n && n < 16 && (n == 1 || text[start] != '0'))
        if (auto ch = char_(); ch < 0 || ch < Utf8::rune_self && !is_ascii_identifier_part[ch] && ch != '.') {
            token_value_ = text.sub(start, pos);
            return KindNumericLiteral;
        }
    pos = start;
    Str fixed_part{};
    if (char_() == '0') {
        ++pos;
        if (char_() == '_') {
            token_flags_ |= TokenFlagsContainsSeparator | TokenFlagsContainsInvalidSeparator;
            error_at(Numeric_separators_are_not_allowed_here, pos, 1, nullptr);
            pos = start;
            fixed_part = scan_number_fragment();
        } else {
            auto [digits, is_octal] = scan_digits();
            if (digits == "") {
                fixed_part = "0";
            } else if (!is_octal) {
                token_flags_ |= TokenFlagsContainsLeadingZero;
                fixed_part = digits;
            } else {
                auto [val, _1] = Strconv::parse_int(digits, 8, 64);
                token_value_ = Strconv::format_int(val, 10);
                token_flags_ |= TokenFlagsOctal;
                auto with_minus = token_ == KindMinusToken;
                auto literal = (with_minus ? Str("-") : "") + "0o" + Strconv::format_int(val, 8);
                if (with_minus) start--;
                error_at(Octal_literals_are_not_allowed_Use_the_syntax_0, start, pos - start, Args(literal));
                return KindNumericLiteral;
            }
        }
    } else {
        fixed_part = scan_number_fragment();
    }
    auto fixed_part_end = pos;
    Str fractional_part = "";
    Str exponent_preamble = "";
    Str exponent_part = "";
    if (char_() == '.') {
        ++pos;
        fractional_part = scan_number_fragment();
    }
    auto end = pos;
    if (char_() == 'E' || char_() == 'e') {
        ++pos;
        token_flags_ |= TokenFlagsScientific;
        if (char_() == '+' || char_() == '-') pos++;
        auto start_numeric_part = pos;
        exponent_part = scan_number_fragment();
        if (exponent_part == "") {
            error(Digit_expected);
        } else {
            exponent_preamble = text.sub(end, start_numeric_part);
            end = pos;
        }
    }
    if (token_flags_ & TokenFlagsContainsSeparator) {
        token_value_ = fixed_part;
        if (fractional_part != "") token_value_ += Str(".") + fractional_part;
        if (exponent_part != "") token_value_ += exponent_preamble + exponent_part;
    } else {
        token_value_ = text.sub(start, end);
    }
    if (token_flags_ & TokenFlagsContainsLeadingZero) {
        error_at(Decimals_with_leading_zeros_are_not_allowed, start, pos - start, nullptr);
        token_value_ = JsNum::number_string(JsNum::from_string(token_value_));
        return KindNumericLiteral;
    }
    Ast::Kind result{};
    if (fixed_part_end == pos) {
        result = scan_big_int_suffix();
    } else {
        token_value_ = JsNum::number_string(JsNum::from_string(token_value_));
        result = KindNumericLiteral;
    }
    auto [ch, _2] = char_and_size();
    if (is_identifier_start(ch)) {
        auto id_start = pos;
        auto id = scan_identifier_parts(IdentifierVariantStandard);
        if (result != KindBigIntLiteral && len(id) == 1 && text[id_start] == 'n') {
            if (token_flags_ & TokenFlagsScientific) {
                error_at(A_bigint_literal_cannot_use_exponential_notation, start, pos - start, nullptr);
                return result;
            }
            if (fixed_part_end < id_start) {
                error_at(A_bigint_literal_must_be_an_integer, start, pos - start, nullptr);
                return result;
            }
        }
        error_at(An_identifier_or_keyword_cannot_immediately_follow_a_numeric_literal, id_start, pos - id_start,
                 nullptr);
        pos = id_start;
    }
    return result;
}

Str scan_number_fragment() {
    auto start = pos;
    bool allow_separator = false;
    bool is_previous_token_separator = false;
    Strings::Builder result{};
    while (true) {
        auto before = pos;
        scan_ascii_while([&](u8 b) { return b >= '0' && b <= '9'; });
        if (pos > before) {
            allow_separator = true;
            is_previous_token_separator = false;
        }
        if (char_() == '_') {
            token_flags_ |= TokenFlagsContainsSeparator;
            if (allow_separator) {
                allow_separator = false;
                is_previous_token_separator = true;
                result.write_string(text.sub(start, pos));
            } else {
                token_flags_ |= TokenFlagsContainsInvalidSeparator;
                if (is_previous_token_separator)
                    error_at(Multiple_consecutive_numeric_separators_are_not_permitted, pos, 1, nullptr);
                else error_at(Numeric_separators_are_not_allowed_here, pos, 1, nullptr);
            }
            ++pos;
            start = pos;
            continue;
        }
        break;
    }
    if (is_previous_token_separator) {
        token_flags_ |= TokenFlagsContainsInvalidSeparator;
        error_at(Numeric_separators_are_not_allowed_here, pos - 1, 1, nullptr);
    }
    if (result.len() == 0) return text.sub(start, pos);
    result.write_string(text.sub(start, pos));
    return Name(result.view());
}

Tup2<Str, bool> scan_digits() {
    auto start = pos;
    bool is_octal = true;
    while (StringUtil::is_digit(char_())) {
        if (!StringUtil::is_octal_digit(char_())) is_octal = false;
        ++pos;
    }
    return {text.sub(start, pos), is_octal};
}

Str scan_hex_digits(int min_count, bool scan_as_many_as_possible, bool can_have_separators) {
    int digit_count = 0;
    auto start = pos;
    bool allow_separator = false;
    bool is_previous_token_separator = false;
    while (digit_count < min_count || scan_as_many_as_possible) {
        if (auto ch = char_(); StringUtil::is_hex_digit(ch)) {
            allow_separator = can_have_separators;
            is_previous_token_separator = false;
            ++digit_count;
        } else if (can_have_separators && ch == '_') {
            token_flags_ |= TokenFlagsContainsSeparator;
            if (allow_separator) {
                allow_separator = false;
                is_previous_token_separator = true;
            } else if (is_previous_token_separator) {
                error_at(Multiple_consecutive_numeric_separators_are_not_permitted, pos, 1, nullptr);
            } else {
                error_at(Numeric_separators_are_not_allowed_here, pos, 1, nullptr);
            }
        } else {
            break;
        }
        ++pos;
    }
    if (is_previous_token_separator) error_at(Numeric_separators_are_not_allowed_here, pos - 1, 1, nullptr);
    if (digit_count < min_count) return "";
    auto digits = text.sub(start, pos);
    if (token_flags_ & TokenFlagsContainsSeparator) digits = Strings::replace_all(digits, "_", "");
    return Strings::to_lower(digits);
}

Str scan_binary_or_octal_digits(i32 base) {
    Strings::Builder sb{};
    bool allow_separator = false;
    bool is_previous_token_separator = false;
    while (true) {
        if (auto ch = char_(); StringUtil::is_digit(ch) && ch - '0' < base) {
            sb.write_byte(u8(ch));
            allow_separator = true;
            is_previous_token_separator = false;
        } else if (ch == '_') {
            token_flags_ |= TokenFlagsContainsSeparator;
            if (allow_separator) {
                allow_separator = false;
                is_previous_token_separator = true;
            } else if (is_previous_token_separator) {
                error_at(Multiple_consecutive_numeric_separators_are_not_permitted, pos, 1, nullptr);
            } else {
                error_at(Numeric_separators_are_not_allowed_here, pos, 1, nullptr);
            }
        } else {
            break;
        }
        ++pos;
    }
    if (is_previous_token_separator) error_at(Numeric_separators_are_not_allowed_here, pos - 1, 1, nullptr);
    return Name(sb.view());
}

Ast::Kind scan_big_int_suffix() {
    if (char_() == 'n') {
        this->token_value_ += "n";
        if (token_flags_ & TokenFlagsBinaryOrOctalSpecifier)
            this->token_value_ = JsNum::parse_pseudo_big_int(this->token_value_) + "n";
        ++pos;
        return KindBigIntLiteral;
    }
    token_value_ = JsNum::number_string(JsNum::from_string(token_value_));
    return KindNumericLiteral;
}

void scan_invalid_character() {
    auto [_1, size] = char_and_size();
    error_at(Invalid_character, pos, size, nullptr);
    pos += size;
    token_ = KindUnknown;
}
