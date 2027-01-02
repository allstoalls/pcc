// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
struct GroupNameReference {
    int pos{};
    int end{};
    Str name{};
};

struct DecimalEscapeValue {
    int pos{};
    int end{};
    int value{};
};

struct KeywordEntry {
    Str text{};
    Ast::Kind kind{};
};

struct ScannerState {
    int pos{};
    int full_start_pos{};
    int token_start_{};
    Ast::Kind token_{};
    Str token_value_{};
    TokenFlags token_flags_{};
    Slice<CommentDirective> comment_directives_{};
    int skip_jsdoc_leading_asterisks{};
};

struct SkipTriviaOptions {
    bool stop_after_line_break{};
    bool stop_at_comments{};
    bool in_jsdoc{};
};

constexpr int min_keyword_length = 2;
constexpr int max_keyword_length = 11;
constexpr i64 keyword_hash_multiplier = 0x9e6867bfu;
bool token_is_identifier_or_keyword(Ast::Kind token);
Str strip_leading_jsdoc_comment(Str line);
Str get_text_of_node_from_source_text(Str source_text, Node* node, bool include_trivia);
u8 keyword_hash(Str s, u32 multiplier);
Ast::Kind lookup_keyword(Str str);
bool is_identifier_start(rune ch);
bool is_identifier_part(rune ch);
bool is_identifier_part_ex(rune ch, LanguageVariant language_variant);
int skip_trivia(Str text, int pos);
int skip_trivia_ex(Str text, int pos, SkipTriviaOptions* options);
bool is_conflict_marker_trivia(Str text, int pos);
int scan_conflict_marker_trivia(Str text, int pos, Func<void(Message*, int, int, Slice<Any>)> report_error);
bool is_shebang_trivia(Str text, int pos);
int scan_shebang_trivia(Str text, int pos);
int get_ecma_line_of_position(SourceFile* source_file, int pos);
int get_ecma_end_line_position(SourceFile* source_file, int line);
int compute_position_of_line_and_byte_offset(Slice<TextPos> line_starts, int line, int byte_offset);
Iter::Seq<CommentRange> iterate_comment_ranges(NodeFactory* f, Str text, int pos, bool trailing);

}
