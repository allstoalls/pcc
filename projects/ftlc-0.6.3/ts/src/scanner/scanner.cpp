// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Scanner {
Scanner default_scanner() { return Scanner{.skip_trivia = true}; }

Scanner* new_scanner() {
    Scanner& s = *alloc<Scanner>(default_scanner());
    return &s;
}

Scanner* get_scanner_for_source_file(SourceFile* source_file, int pos) {
    auto s = new_scanner();
    s->text = source_file->text();
    s->pos = pos;
    s->end = len(s->text);
    s->language_variant = source_file->language_variant;
    s->scan();
    return s;
}

Ast::Kind scan_token_at_position(SourceFile* source_file, int pos) {
    return get_scanner_for_source_file(source_file, pos)->token_;
}

TextRange get_range_of_token_at_position(SourceFile* source_file, int pos) {
    auto s = get_scanner_for_source_file(source_file, pos);
    return new_text_range(s->token_start_, s->pos);
}

COLD TextRange get_error_range_for_node(SourceFile* source_file, Node* node) {
    auto error_node = node;
    switch (node->kind) {
        case KindSourceFile: {
            auto pos = skip_trivia(source_file->text(), 0);
            if (pos == len(source_file->text())) return new_text_range(0, 0);
            return get_range_of_token_at_position(source_file, pos);
        }
        case KindFunctionDeclaration: case KindMethodDeclaration:
            if (node->flags & NodeFlagsReparsed) {
                error_node = node;
                break;
            }
            [[fallthrough]];
        case KindVariableDeclaration: case KindBindingElement: case KindClassDeclaration: case KindInterfaceDeclaration:
        case KindModuleDeclaration: case KindEnumDeclaration: case KindEnumMember: case KindFunctionExpression:
        case KindGetAccessor: case KindSetAccessor: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
        case KindPropertyDeclaration: case KindPropertySignature:
        case KindNamespaceImport: error_node = get_name_of_declaration(node); break;
        case KindClassExpression: error_node = node->name(); break;
        case KindArrowFunction: return get_error_range_for_arrow_function(source_file, node);
        case KindCaseClause: case KindDefaultClause: {
            auto start = skip_trivia(source_file->text(), node->pos());
            auto end = node->end();
            auto statements = node->statements();
            if (len(statements) != 0) end = statements[0]->pos();
            return new_text_range(start, end);
        }
        case KindReturnStatement: case KindYieldExpression: {
            return get_range_of_token_at_position(source_file, skip_trivia(source_file->text(), node->pos()));
        }
        case KindSatisfiesExpression: {
            if (auto js_doc_satisfies_tag = find_originating_jsdoc_satisfies_tag(source_file, node);
                js_doc_satisfies_tag)
                return get_range_of_token_at_position(
                    source_file, skip_trivia(source_file->text(), js_doc_satisfies_tag->tag_name()->pos()));
            auto pos = skip_trivia(source_file->text(), node->as_satisfies_expression()->expression->end());
            return get_range_of_token_at_position(source_file, pos);
        }
        case KindConstructor: {
            if (node->flags & NodeFlagsReparsed) {
                error_node = node;
                break;
            }
            auto scanner = get_scanner_for_source_file(source_file, node->pos());
            auto start = scanner->token_start();
            while (scanner->token() != KindConstructorKeyword && scanner->token() != KindStringLiteral
                   && scanner->token() != KindEndOfFile) {
                scanner->scan();
            }
            return new_text_range(start, scanner->token_end());
        }
    }
    if (!error_node) return get_range_of_token_at_position(source_file, node->pos());
    auto pos = error_node->pos();
    if (!node_is_missing(error_node) && !is_jsx_text(error_node)) pos = skip_trivia(source_file->text(), pos);
    return new_text_range(pos, error_node->end());
}

}
