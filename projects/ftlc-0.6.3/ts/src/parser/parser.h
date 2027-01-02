// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Parser {
struct JSDocInfo {
    Node* parent{};
    Slice<Node*> js_docs{};
};

struct ParserState {
    Scanner::ScannerState scanner_state{};
    NodeFlags context_flags{};
    int diagnostics_len{};
    int js_diagnostics_len{};
    int jsdoc_infos_len{};
    bool statement_has_await_identifier{};
    bool has_parse_error{};
    Node* common_js_module_indicator{};
    bool jsdoc_has_commonjs_construct{};
};

using Scanner::token_is_identifier_or_keyword;
template <auto f> constexpr auto call = [](Parser* p) { return (p->*f)(); };
void collect_module_references(SourceFile* file, Node* node, bool in_ambient_module);
Slice<Node*> parse_jsdoc_for_node(SourceFile* source_file, Node* node);
Parser* new_parser();
Parser* get_parser();
void put_parser(Parser* p);
bool is_commonjs_module_indicator(Node* node);
Slice<Pragma> extract_pragmas(CommentRange comment_range, Str text);
bool match(Str text, int pos, Str s);
int skip_blanks(Str text, int pos);
int skip_non_blanks(Str text, int pos);
int skip_to(Str text, int pos, Str s);
int line_end_pos(Str text, int pos);
Str extract_name(Str text, int pos);
Tup2<Str, bool> extract_quoted_string(Str text, int pos);

}
