// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
bool token_is_identifier_or_keyword(Ast::Kind token) { return token >= KindIdentifier; }
Ast::Kind identifier_to_keyword_kind(Identifier* node) { return lookup_keyword(node->text); }

Str get_source_text_of_node_from_source_file(SourceFile* source_file, Node* node, bool include_trivia) {
    return get_text_of_node_from_source_text(source_file->text(), node, include_trivia);
}

bool is_jsdoc_type_expression_or_child(Node* node) {
    if (is_jsdoc_type_expression(node)) return true;
    if (!(node->flags & (NodeFlagsJSDoc | NodeFlagsReparsed))) return false;
    for (auto current = node; current; current = current->parent)
        if (is_type_node(current)) return true;
    return false;
}

Str normalize_jsdoc_type_source_text(Str text) {
    auto line_starts = compute_ecma_line_starts(text);
    if (len(line_starts) == 1) return strip_leading_jsdoc_comment(text);
    Strings::Builder result{};
    result.grow(len(text));
    auto new_line = new_line_kind_get_new_line_character(NewLineKindLF);
    for (auto [i, line_start] : enumerate(line_starts)) {
        if (i > 0) result.write_string(new_line);
        auto line_end = len(text);
        if (i + 1 < len(line_starts)) line_end = int(line_starts[i + 1]);
        auto line = Strings::trim_right_func(text.sub(line_start, line_end), StringUtil::is_line_break);
        result.write_string(strip_leading_jsdoc_comment(line));
    }
    return result.string();
}

Str strip_leading_jsdoc_comment(Str line) {
    line = Strings::trim_left_func(line, StringUtil::is_white_space_like);
    if (len(line) > 0 && line[0] == '*') line = line.from(1);
    return Strings::trim_left_func(line, StringUtil::is_white_space_like);
}

Str get_text_of_node_from_source_text(Str source_text, Node* node, bool include_trivia) {
    if (node_is_missing(node)) return "";
    auto pos = node->pos();
    if (!include_trivia) pos = skip_trivia(source_text, pos);
    auto text = source_text.sub(pos, node->end());
    if (is_jsdoc_type_expression_or_child(node)) text = normalize_jsdoc_type_source_text(text);
    if (node->flags & NodeFlagsReparserTransformedLiteral) {
        if (is_string_literal(node)) {
            if (node->as_string_literal()->token_flags & TokenFlagsSingleQuote) return Str("'") + text + "'";
            return Str("\"") + text + "\"";
        } else if (is_identifier(node)) {
            return node->text();
        }
        Debug::fail_bad_syntax_kind(Any(node), Args(Str("Unexpected reparser-transformed node kind")));
    }
    return text;
}

Str get_text_of_node(Node* node) {
    return get_source_text_of_node_from_source_file(get_source_file_of_node(node), node, false);
}

Str declaration_name_to_string(Node* name) {
    if (!name || name->pos() == name->end()) return "(Missing)";
    return get_text_of_node(name);
}

bool is_identifier_text(Str name, LanguageVariant language_variant) {
    auto [ch, size] = Utf8::decode_rune_in_string(name);
    if (!is_identifier_start(ch)) return false;
    for (auto i = size; i < len(name);) {
        tie(ch, size) = Utf8::decode_rune_in_string(name.from(i));
        if (!is_identifier_part_ex(ch, language_variant)) return false;
        i += size;
    }
    return true;
}

bool is_intrinsic_jsx_name(Str name) {
    return len(name) != 0 && (name[0] >= 'a' && name[0] <= 'z' || Strings::contains_rune(name, '-'));
}

}
