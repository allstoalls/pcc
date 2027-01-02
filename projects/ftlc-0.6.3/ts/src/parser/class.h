// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Parser {
struct Parser {
    Scanner::Scanner* scanner{};
    NodeFactory factory{};
    SourceFileParseOptions opts{};
    Str source_text{};
    ScriptKind script_kind{};
    LanguageVariant language_variant{};
    Slice<Diagnostic*> diagnostics{};
    Slice<Diagnostic*> js_diagnostics{};
    Slice<Diagnostic*> jsdoc_diagnostics{};
    Ast::Kind token{};
    NodeFlags source_flags{};
    NodeFlags context_flags{};
    ParsingContexts parsing_contexts{};
    bool statement_has_await_identifier{};
    bool has_parse_error{};
    Collections::Set<int> not_parenthesized_arrow{};
    Arena<Node*> node_slice_arena{};
    Arena<Str> string_slice_arena{};
    Slice<JSDocInfo> jsdoc_infos{};
    std::pair<int, NodeFlags> declaration_at{-1, {}};
    Slice<int> possible_await_spans{};
    Slice<Str> jsdoc_comments_space{};
    Slice<CommentRange> jsdoc_comment_ranges_space{};
    Slice<Str> jsdoc_tag_comments_space{};
    Slice<Node*> jsdoc_tag_comments_parts_space{};
    Slice<Node*> reparse_list{};
    Node* common_js_module_indicator{};
    bool jsdoc_has_commonjs_construct{};
    template <Ast::Kind operator_, Node* (Parser::*parse_constituent_type)()> Node* parse_union_or_intersection_type();
    NodeList* parse_template_spans(bool is_tagged_template);
    template <class F> Node* do_in_context(NodeFlags flags, bool value, const F& f) {
        auto save_context_flags = context_flags;
        set_context_flags(flags, value);
        auto result = f(this);
        context_flags = save_context_flags;
        return result;
    }
#include "parser/members/jsdoc.cpp"
#include "parser/members/parser.cpp"
#include "parser/members/reparser.cpp"
};

}
