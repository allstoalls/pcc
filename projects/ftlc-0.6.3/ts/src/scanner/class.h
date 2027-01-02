// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
int compare_decimal_strings(Str a, Str b) {
    a = Strings::trim_left(a, "0");
    b = Strings::trim_left(b, "0");
    if (a == "") a = "0";
    if (b == "") b = "0";
    if (len(a) != len(b)) {
        if (len(a) < len(b)) return -1;
        return 1;
    }
    return Strings::compare(a, b);
}

INLINE u8 keyword_hash(Str s, u32 multiplier) {
    auto x = u32(len(s)) | (u32(s[0]) << 8) | (u32(s[1]) << 16) | (u32(s[len(s) - 1]) << 24);
    return u8((x * multiplier) >> 24);
}

INLINE Ast::Kind lookup_keyword(Str str) {
    if (u32(len(str) - min_keyword_length) > max_keyword_length - min_keyword_length || u8(str[0] - 'a') >= 26)
        return KindUnknown;
    auto entry = &keyword_table[keyword_hash(str, keyword_hash_multiplier)];
    return len(entry->text) == len(str) && same_bytes(entry->text.p, str.p, len(str)) ? entry->kind : KindUnknown;
}

bool has_jsdoc_tag(Str text, std::initializer_list<Str> tags) {
    for (auto tag : tags) {
        if (!Strings::has_prefix(text, tag)) continue;
        if (len(text) == len(tag)) return true;
        auto ch = text[len(tag)];
        if (ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' || ch == '}' || ch == '*') return true;
    }
    return false;
}

INLINE const char* name_chars_end(const char* p, const char* e) {
#ifdef __AVX2__
    const auto low = _mm_setr_epi8(26, 30, 30, 30, 31, 30, 30, 30, 30, 30, 28, 4, 4, 4, 4, 12);
    const auto high = _mm_setr_epi8(0, 0, 1, 2, 4, 8, 4, 16, 0, 0, 0, 0, 0, 0, 0, 0);
    for (; e - p >= 16; p += 16) {
        auto x = _mm_loadu_si128(reinterpret_cast<const __m128i*>(p));
        auto upper = _mm_and_si128(_mm_srli_epi16(x, 4), _mm_set1_epi8(15));
        auto is = _mm_and_si128(_mm_shuffle_epi8(low, x), _mm_shuffle_epi8(high, upper));
        if (int stop = _mm_movemask_epi8(_mm_cmpeq_epi8(is, _mm_setzero_si128()))) return p + __builtin_ctz(stop);
    }
#endif
    while (p < e && is_ascii_identifier_part[u8(*p)]) p++;
    return p;
}

INLINE const char* plain_text_end(const char* p, const char* e, char quote) {
#ifdef __AVX2__
    for (; e - p >= 16; p += 16) {
        auto q = reinterpret_cast<const u8*>(p);
        if (auto stop = bytes_equal(q, u8(quote)) | bytes_equal(q, '\\') | bytes_equal(q, '\n') | bytes_equal(q, '\r'))
            return p + __builtin_ctz(stop);
    }
#endif
    while (p < e && *p != quote && *p != '\\' && *p != '\n' && *p != '\r') p++;
    return p;
}

INLINE const char* ascii_name_end(const char* p, const char* e) {
    p = name_chars_end(p, e);
    return p >= e || u8(*p) < Utf8::rune_self && *p != '\\' ? p : nullptr;
}

static const auto token_of_char = [] {
    Array<Ast::Kind, 256> r{};
    for (auto [text, kind] : {Tup2<u8, Ast::Kind>{'(', KindOpenParenToken},
                              {')', KindCloseParenToken}, {',', KindCommaToken}, {':', KindColonToken},
                              {';', KindSemicolonToken}, {'[', KindOpenBracketToken}, {']', KindCloseBracketToken},
                              {'{', KindOpenBraceToken}, {'}', KindCloseBraceToken}, {'~', KindTildeToken},
                              {'@', KindAtToken}})
        r[text] = kind;
    for (int c = 0; c < 128; ++c)
        if (StringUtil::is_ascii_letter(c) || c == '_' || c == '$') r[c] = KindIdentifier;
    return r;
}();

static constexpr auto plain_comment_byte = [] {
    std::array<bool, 256> t{};
    for (int i = 0; i < 128; ++i) t[usize(i)] = i != '\n' && i != '\r' && i != '`' && i != '{' && i != '@';
    return t;
}();

Ast::Kind get_identifier_token(Str str) {
    if (auto keyword = lookup_keyword(str); keyword != KindUnknown) return keyword;
    return KindIdentifier;
}

bool is_valid_identifier(Str s) {
    if (len(s) == 0) return false;
    for (auto [i, ch] : Runes(s))
        if (i == 0 && !is_identifier_start(ch) || i != 0 && !is_identifier_part(ch)) return false;
    return true;
}

bool is_word_character(rune ch) { return StringUtil::is_ascii_letter(ch) || StringUtil::is_digit(ch) || ch == '_'; }

bool is_identifier_start(rune ch) {
    return StringUtil::is_ascii_letter(ch) || ch == '_' || ch == '$'
        || ch >= Utf8::rune_self && StringUtil::is_unicode_identifier_start(ch);
}

bool is_identifier_part(rune ch) { return is_identifier_part_ex(ch, LanguageVariantStandard); }

bool is_identifier_part_ex(rune ch, LanguageVariant language_variant) {
    return is_word_character(ch) || ch == '$' || ch >= Utf8::rune_self && StringUtil::is_unicode_identifier_part(ch)
        || language_variant == LanguageVariantJSX && ch == '-';
}

Str token_to_string(Ast::Kind token) { return token_to_text[token]; }

Ast::Kind string_to_token(Str s) {
    auto [kind, ok] = text_to_token.find(s);
    if (ok) return kind;
    return KindUnknown;
}

Slice<Str> get_viable_keyword_suggestions() {
    auto result = make_slice<Str>(0, len(text_to_keyword));
    for (auto [text, _] : text_to_keyword)
        if (len(text) > 2) result.push(text);
    return result;
}

int skip_trivia(Str text, int pos) { return skip_trivia_ex(text, pos, nullptr); }

int skip_trivia_ex(Str text, int pos, SkipTriviaOptions* options) {
    if (position_is_synthesized(pos)) return pos;
    SkipTriviaOptions none{};
    if (!options) options = &none;
    auto text_len = len(text);
    bool can_consume_star = false;
    while (true) {
        if (pos >= text_len) return pos;
        auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
        switch (ch) {
            case '\r':
                if (pos + 1 < text_len && text[pos + 1] == '\n') pos++;
                [[fallthrough]];
            case '\n':
                ++pos;
                if (options->stop_after_line_break) return pos;
                can_consume_star = options->in_jsdoc;
                continue;
            case '\t': case 0xb: case 0xc: case ' ': pos++; continue;
            case '/': {
                if (options->stop_at_comments) break;
                if (pos + 1 < text_len) {
                    if (text[pos + 1] == '/') {
                        pos += 2;
                        while (pos < text_len) {
                            auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
                            if (StringUtil::is_line_break(ch)) break;
                            pos += size;
                        }
                        can_consume_star = false;
                        continue;
                    }
                    if (text[pos + 1] == '*') {
                        pos += 2;
                        while (pos < text_len) {
                            if (text[pos] == '*' && pos + 1 < text_len && text[pos + 1] == '/') {
                                pos += 2;
                                break;
                            }
                            auto [_1, size] = Utf8::decode_rune_in_string(text.from(pos));
                            pos += size;
                        }
                        can_consume_star = false;
                        continue;
                    }
                }
                break;
            }
            case '<': case '|': case '=': case '>':
                if (is_conflict_marker_trivia(text, pos)) {
                    pos = scan_conflict_marker_trivia(text, pos, nullptr);
                    can_consume_star = false;
                    continue;
                }
                break;
            case '#':
                if (pos == 0 && is_shebang_trivia(text, pos)) {
                    pos = scan_shebang_trivia(text, pos);
                    can_consume_star = false;
                    continue;
                }
                break;
            case '*':
                if (can_consume_star) {
                    ++pos;
                    can_consume_star = false;
                    continue;
                }
                break;
            default:
                if (ch > rune(max_ascii_character) && StringUtil::is_white_space_like(ch)) {
                    pos += size;
                    continue;
                }
                break;
        }
        return pos;
    }
}

bool is_conflict_marker_trivia(Str text, int pos) {
    if (pos < 0) panic(Str("pos < 0"));
    if (pos + 1 >= len(text) || text[pos + 1] != text[pos]) return false;
    auto at_line_start = pos == 0 || StringUtil::is_line_break(rune(text[pos - 1]));
    if (!at_line_start && text[pos - 1] > max_ascii_character) {
        auto [prev, _1] = Utf8::decode_last_rune_in_string(text.to(pos));
        at_line_start = StringUtil::is_line_break(prev);
    }
    if (at_line_start) {
        auto ch = text[pos];
        if ((pos + merge_conflict_marker_length) < len(text)) {
            for (int i = 0; i < merge_conflict_marker_length; ++i)
                if (text[pos + i] != ch) return false;
            return ch == '=' || text[pos + merge_conflict_marker_length] == ' ';
        }
    }
    return false;
}

int scan_conflict_marker_trivia(Str text, int pos, Func<void(Message*, int, int, Slice<Any>)> report_error) {
    if (report_error != nullptr)
        report_error(Merge_conflict_marker_encountered, pos, merge_conflict_marker_length, nullptr);
    auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
    auto length = len(text);
    if (ch == '<' || ch == '>') {
        while (pos < length && !StringUtil::is_line_break(ch)) {
            pos += size;
            tie(ch, size) = Utf8::decode_rune_in_string(text.from(pos));
        }
    } else {
        if (ch != '|' && ch != '=') panic(Str("Assertion failed: ch must be either '|' or '='"));
        while (pos < length) {
            auto current_char = text[pos];
            if ((current_char == '=' || current_char == '>') && rune(current_char) != ch
                && is_conflict_marker_trivia(text, pos))
                break;
            ++pos;
        }
    }
    return pos;
}

bool is_shebang_trivia(Str text, int pos) {
    if (len(text) < 2) return false;
    if (pos != 0) panic(Str("Shebangs check must only be done at the start of the file"));
    return text[0] == '#' && text[1] == '!';
}

int scan_shebang_trivia(Str text, int pos) {
    pos += 2;
    while (pos < len(text)) {
        auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
        if (StringUtil::is_line_break(ch)) break;
        pos += size;
    }
    return pos;
}

int get_token_pos_of_node(Node* node, SourceFile* source_file, bool include_jsdoc) {
    if (node_is_missing(node)) return node->pos();
    if (is_jsdoc_node(node) || node->kind == KindJsxText) {
        SkipTriviaOptions stop{.stop_at_comments = true};
        return skip_trivia_ex(source_file->text(), node->pos(), &stop);
    }
    if (include_jsdoc && len(node->jsdoc(source_file)) > 0)
        return get_token_pos_of_node(node->jsdoc(source_file)[0], source_file, false);
    SkipTriviaOptions jsdoc{.in_jsdoc = (node->flags & NodeFlagsJSDoc) != NodeFlags(0)};
    return skip_trivia_ex(source_file->text(), node->pos(), &jsdoc);
}

TextRange get_error_range_for_arrow_function(SourceFile* source_file, Node* node) {
    auto pos = skip_trivia(source_file->text(), node->pos());
    auto body = node->body();
    if (body && body->kind == KindBlock) {
        auto start_line = get_ecma_line_of_position(source_file, body->pos());
        auto end_line = get_ecma_line_of_position(source_file, body->end());
        if (start_line < end_line) return new_text_range(pos, get_ecma_end_line_position(source_file, start_line) + 1);
    }
    return new_text_range(pos, node->end());
}

Node* find_originating_jsdoc_satisfies_tag(SourceFile* source_file, Node* node) {
    auto target_type = node->as_satisfies_expression()->type;
    if (!(target_type->flags & NodeFlagsReparsed)) return nullptr;
    for (auto current = node->parent; current; current = current->parent) {
        if (!(current->flags & NodeFlagsHasJSDoc)) continue;
        Node* first_satisfies_tag{};
        for (auto js_doc : current->eager_jsdoc(source_file)) {
            if (auto tags = js_doc->as_jsdoc()->tags; tags) {
                for (auto tag : tags->nodes) {
                    if (!is_jsdoc_satisfies_tag(tag)) continue;
                    if (!first_satisfies_tag) first_satisfies_tag = tag;
                    if (auto type_expr = tag->as_jsdoc_satisfies_tag()->type_expression; type_expr) {
                        if (auto t = type_expr->type(); t && t->loc == target_type->loc) return tag;
                    }
                }
            }
        }
        return first_satisfies_tag;
    }
    return nullptr;
}

int compute_line_of_position(Slice<TextPos> line_starts, int pos) {
    int low = 0;
    auto high = len(line_starts) - 1;
    while (low <= high) {
        auto middle = low + ((high - low) >> 1);
        if (auto value = int(line_starts[middle]); value < pos) low = middle + 1;
        else if (value > pos) high = middle - 1;
        else return middle;
    }
    return low - 1;
}

int get_ecma_line_of_position(SourceFile* source_file, int pos) {
    return compute_line_of_position(source_file->ecma_line_map(), pos);
}

Tup2<int, UTF16Offset> get_ecma_line_and_utf16_character_of_position(SourceFile* source_file, int pos) {
    int line{};
    UTF16Offset character{};
    auto line_map = source_file->ecma_line_map();
    line = compute_line_of_position(line_map, pos);
    static thread_local struct {
        const char* line;
        int pos;
        UTF16Offset character;
    } last;
    auto text = source_file->text();
    int start = line_map[line];
    if (pos - start < 256) return {line, utf16_len(text.sub(start, pos))};
    if (last.line != text.p + start) last = {text.p + start, start, 0};
    bool inside = pos < len(text) && (u8(text[pos]) & 0xC0) == 0x80;
    if (last.pos <= pos) character = last.character + utf16_len(text.sub(last.pos, pos));
    else if (!inside && last.pos - pos < pos - start) character = last.character - utf16_len(text.sub(pos, last.pos));
    else character = utf16_len(text.sub(start, pos));
    if (!inside) last = {text.p + start, pos, character};
    return {line, character};
}

int get_ecma_end_line_position(SourceFile* source_file, int line) {
    auto pos = int(source_file->ecma_line_map()[line]);
    while (true) {
        auto [ch, size] = Utf8::decode_rune_in_string(source_file->text().from(pos));
        if (size == 0 || StringUtil::is_line_break(ch)) return pos - 1;
        pos += size;
    }
}

int get_ecma_position_of_line_and_byte_offset(SourceFile* source_file, int line, int byte_offset) {
    return compute_position_of_line_and_byte_offset(source_file->ecma_line_map(), line, byte_offset);
}

int compute_position_of_line_and_byte_offset(Slice<TextPos> line_starts, int line, int byte_offset) {
    if (line < 0 || line >= len(line_starts))
        panic(Fmt::sprintf("Bad line number. Line: %d, lineStarts.length: %d.", Args(line, len(line_starts))));
    return int(line_starts[line]) + byte_offset;
}

Iter::Seq<CommentRange> get_leading_comment_ranges(NodeFactory* f, Str text, int pos) {
    return iterate_comment_ranges(f, text, pos, false);
}

Iter::Seq<CommentRange> get_trailing_comment_ranges(NodeFactory* f, Str text, int pos) {
    return iterate_comment_ranges(f, text, pos, true);
}

Iter::Seq<CommentRange> iterate_comment_ranges(NodeFactory* f, Str text, int pos0, bool trailing) {
    int& pos = *alloc<int>(pos0);
    return own([=, &pos](Func<bool(CommentRange)> yield) mutable {
        auto collecting = trailing;
        if (pos == 0) {
            collecting = true;
            if (is_shebang_trivia(text, pos)) pos = scan_shebang_trivia(text, pos);
        }
        while (pos >= 0 && pos < len(text)) {
            auto [ch, size] = Utf8::decode_rune_in_string(text.from(pos));
            switch (ch) {
                case '\r':
                    if (pos + 1 < len(text) && text[pos + 1] == '\n') pos++;
                    [[fallthrough]];
                case '\n':
                    ++pos;
                    if (trailing) return;
                    collecting = true;
                    continue;
                case '\t': case 0xb: case 0xc: case ' ': pos++; continue;
                case '/': {
                    u8 next_char{};
                    if (pos + 1 < len(text)) next_char = text[pos + 1];
                    if (next_char == '/' || next_char == '*') {
                        Ast::Kind kind = next_char == '/' ? KindSingleLineCommentTrivia : KindMultiLineCommentTrivia;
                        auto start_pos = pos;
                        pos += 2;
                        if (next_char == '/') {
                            while (pos < len(text)) {
                                auto [c, s] = Utf8::decode_rune_in_string(text.from(pos));
                                if (StringUtil::is_line_break(c)) break;
                                pos += s;
                            }
                        } else {
                            if (auto i = Strings::index(text.from(pos), "*/"); i >= 0) pos += i + 2;
                            else pos = len(text);
                        }
                        if (collecting && !yield(f->new_comment_range(kind, start_pos, pos))) return;
                        continue;
                    }
                    return;
                }
                default:
                    if (ch > Unicode::max_ascii && StringUtil::is_white_space_like(ch)) {
                        pos += size;
                        continue;
                    }
                    return;
            }
        }
    });
}

Scanner* get_scanner_for_source_file(SourceFile* source_file, int pos);
TextRange get_range_of_token_at_position(SourceFile* source_file, int pos);
Scanner default_scanner();

struct Scanner : ScannerState {
    Str text{};
    int end{};
    LanguageVariant language_variant{};
    ScriptTarget script_target{};
    ErrorCallback on_error{};
    bool skip_trivia{};
    Ast::Kind token() { return token_; }
    TokenFlags token_flags() { return token_flags_; }
    int token_full_start() { return full_start_pos; }
    int token_start() { return token_start_; }
    int token_end() { return pos; }
    Str token_text() { return text.sub(token_start_, pos); }
    Str token_value() { return token_value_; }
    Slice<CommentDirective> comment_directives() { return comment_directives_; }
    ScannerState mark() { return static_cast<ScannerState&>(*this); }
    void rewind(ScannerState state) { static_cast<ScannerState&>(*this) = state; }
    void set_skip_trivia(bool skip) { skip_trivia = skip; }
    bool has_unicode_escape() { return (token_flags_ & TokenFlagsUnicodeEscape) != TokenFlags(0); }
    void set_on_error(ErrorCallback error_callback) { on_error = error_callback; }
    void set_script_target(ScriptTarget script_target) { this->script_target = script_target; }
    void error(Message* diagnostic) { error_at(diagnostic, pos, 0, nullptr); }
    Ast::Kind scan_jsx_token() { return scan_jsx_token_ex(true); }
#include "scanner/members/regexp.cpp"
#include "scanner/members/scanner.cpp"
};

}
