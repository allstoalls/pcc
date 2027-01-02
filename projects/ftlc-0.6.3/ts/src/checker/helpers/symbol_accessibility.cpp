// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
bool has_non_global_augmentation_external_module_symbol(Node* declaration) {
    return is_module_with_string_literal_name(declaration)
        || declaration->kind == KindSourceFile && is_external_or_commonjs_module(declaration->as_source_file());
}

SymbolFlags get_qualified_left_meaning(SymbolFlags right_meaning) {
    return right_meaning == SymbolFlagsValue ? SymbolFlagsValue : SymbolFlagsNamespace;
}

bool has_external_module_symbol(Node* declaration) {
    return is_ambient_module(declaration)
        || declaration->kind == KindSourceFile && is_external_or_commonjs_module(declaration->as_source_file());
}

bool is_identifier_export_name(Str name) { return Scanner::is_identifier_text(name, LanguageVariantStandard); }

SymbolTableID symbol_table_id_from_locals(Node* node) { return StKindLocals | SymbolTableID(get_node_id(node)); }

SymbolTableID symbol_table_id_from_symbol(SymbolTableID kind, Symbol* sym) {
    return kind | SymbolTableID(get_symbol_id(sym));
}

bool is_umd_export_symbol(Symbol* symbol) {
    return symbol && len(symbol->declarations()) > 0 && symbol->declarations()[0]
        && is_namespace_export_declaration(symbol->declarations()[0]);
}

bool is_namespace_reexport_declaration(Node* node) {
    return is_namespace_export(node) && node->parent->module_specifier();
}

bool is_property_or_method_declaration_symbol(Symbol* symbol) {
    return len(symbol->declarations()) > 0 && every(symbol->declarations(), [](Node* d) {
               return d->kind == KindPropertyDeclaration || d->kind == KindMethodDeclaration || is_accessor(d);
           });
}

}
