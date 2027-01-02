// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Parser {
Slice<Str> viable_keyword_suggestions = Scanner::get_viable_keyword_suggestions();
Slice<Node*> missing_list_nodes = make_slice<Node*>(0, 1);
Sync_::Pool parser_pool = Sync_::Pool{.create = own([]() mutable -> Any { return Any(new_parser()); })};

void collect_external_module_references(SourceFile* file) {
    for (auto node : file->statements->nodes) collect_module_references(file, node, false);
    if ((file->flags & NodeFlagsPossiblyContainsDynamicImport) || is_in_js_file(file->as_node())) {
        for_each_dynamic_import_or_require_call(file, true, true, [&](Node* node, Node* module_specifier) -> bool {
            set_imports_of_source_file(file, append(file->imports(), module_specifier));
            return false;
        });
    }
}

void collect_module_references(SourceFile* file, Node* node, bool in_ambient_module) {
    if (is_any_import_or_re_export(node)) {
        auto module_name_expr = get_external_module_name(node);
        if (module_name_expr && is_string_literal(module_name_expr)) {
            auto module_name = module_name_expr->text();
            if (module_name != "" && (!in_ambient_module || !is_external_module_name_relative(module_name))) {
                set_imports_of_source_file(file, append(file->imports(), module_name_expr));
                if (file->uses_uri_style_node_core_modules != TSTrue && !file->is_declaration_file) {
                    if (Strings::has_prefix(module_name, "node:")
                        && !exclusively_prefixed_node_core_modules[module_name])
                        file->uses_uri_style_node_core_modules = TSTrue;
                    else if (file->uses_uri_style_node_core_modules == TSUnknown
                             && unprefixed_node_core_modules[module_name])
                        file->uses_uri_style_node_core_modules = TSFalse;
                }
            }
        }
        return;
    }
    if (is_module_declaration(node) && is_ambient_module(node)
        && (in_ambient_module || has_syntactic_modifier(node, ModifierFlagsAmbient) || file->is_declaration_file)) {
        auto name_text = node->as_module_declaration()->name()->text();
        if (is_external_module(file) || in_ambient_module && !is_external_module_name_relative(name_text)) {
            file->module_augmentations.push(node->as_module_declaration()->name());
        } else if (!in_ambient_module) {
            file->ambient_module_names.push(name_text);
            if (node->body())
                for (auto statement : node->body()->statements()) collect_module_references(file, statement, true);
        }
    }
}

LanguageVariant get_language_variant(ScriptKind script_kind) {
    if (is_any<ScriptKindTSX, ScriptKindJSX, ScriptKindJS, ScriptKindJSON>(script_kind)) return LanguageVariantJSX;
    return LanguageVariantStandard;
}

bool token_is_identifier_or_keyword_or_greater_than(Ast::Kind token) {
    return token == KindGreaterThanToken || token_is_identifier_or_keyword(token);
}

bool is_jsdoc_like_text(Str text) { return len(text) >= 4 && text[1] == '*' && text[2] == '*' && text[3] != '/'; }

Slice<CommentRange> get_jsdoc_comment_ranges(NodeFactory* f, Slice<CommentRange> comment_ranges, Node* node, Str text) {
    auto add = [&](CommentRange comment_range) {
        comment_ranges.push(comment_range);
        return true;
    };
    if (is_any<KindParameter, KindTypeParameter, KindFunctionExpression, KindArrowFunction, KindParenthesizedExpression,
               KindVariableDeclaration, KindExportSpecifier>(node->kind))
        Scanner::get_trailing_comment_ranges(f, text, node->pos())(add);
    Scanner::get_leading_comment_ranges(f, text, node->pos())(add);
    return Slices::delete_func(comment_ranges, [&](CommentRange comment) -> bool {
        auto comment_start = comment.pos();
        return comment.end() > node->end() || !is_jsdoc_like_text(text.sub(comment_start, comment.end()));
    });
}

}
