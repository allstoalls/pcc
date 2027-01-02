// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
SymbolFlags get_meaning_of_entity_name_reference(Node* entity_name) {
    if (entity_name->parent->kind == KindTypeQuery
        || entity_name->parent->kind == KindExpressionWithTypeArguments && !is_part_of_type_node(entity_name->parent)
        || entity_name->parent->kind == KindComputedPropertyName
        || entity_name->parent->kind == KindTypePredicate
            && entity_name->parent->as_type_predicate_node()->parameter_name == entity_name
        || entity_name->parent->kind == KindBinaryExpression) {
        return SymbolFlagsValue | SymbolFlagsExportValue;
    }
    if (entity_name->kind == KindQualifiedName || entity_name->kind == KindPropertyAccessExpression
        || entity_name->parent->kind == KindImportEqualsDeclaration
        || entity_name->parent->kind == KindQualifiedName
            && entity_name->parent->as_qualified_name()->left == entity_name
        || entity_name->parent->kind == KindPropertyAccessExpression && entity_name->parent->expression() == entity_name
        || entity_name->parent->kind == KindElementAccessExpression
            && entity_name->parent->expression() == entity_name) {
        return SymbolFlagsNamespace;
    }
    return SymbolFlagsType;
}

}
