// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PseudoChecker {
static bool is_only_inferred(PseudoType* t) {
    return t->kind == PseudoTypeKindInferred && len(t->as<PseudoTypeInferred>()->error_nodes) == 0;
}

bool is_value_signature_declaration(Node* node) {
    return is_function_expression(node) || is_arrow_function(node) || is_method_declaration(node) || is_accessor(node)
        || is_function_declaration(node) || is_constructor_declaration(node);
}

bool is_const_context_propagating_kind(Ast::Kind kind) {
    return is_any<KindArrayLiteralExpression, KindObjectLiteralExpression, KindParenthesizedExpression,
                  KindSpreadElement, KindPropertyAssignment, KindShorthandPropertyAssignment, KindTemplateSpan,
                  KindPrefixUnaryExpression>(kind);
}

bool is_in_const_context(Node* node) {
    auto maybe_assertion = find_ancestor(node->parent, [&](Node* n) {
        return is_assertion_expression(n) || !is_const_context_propagating_kind(n->kind);
    });
    return is_const_assertion(maybe_assertion);
}

bool is_undefined_pseudo_type(PseudoType* t) {
    return t->kind == PseudoTypeKindUndefined
        || t->kind == PseudoTypeKindMaybeConstLocation
        && is_undefined_pseudo_type(t->as<PseudoTypeMaybeConstLocation>()->const_type);
}

bool type_node_could_refer_to_undefined(Node* node) {
    while (node->kind == KindParenthesizedType) node = node->as_parenthesized_type_node()->type;
    switch (node->kind) {
        case KindTypeReference: case KindIndexedAccessType: case KindTypeQuery: case KindOptionalType:
        case KindRestType: case KindImportType: case KindConditionalType: case KindTypeOperator: case KindTypePredicate:
        case KindUndefinedKeyword: return true;
        case KindIntersectionType:
            return every<Node*>(node->as_intersection_type_node()->types->nodes, type_node_could_refer_to_undefined);
        case KindUnionType:
            return Core::some<Node*>(node->as_union_type_node()->types->nodes, type_node_could_refer_to_undefined);
        default: return false;
    }
}

bool could_already_refer_to_undefined_type(PseudoType* t) {
    if (t->kind == PseudoTypeKindNoResult || t->kind == PseudoTypeKindInferred || is_undefined_pseudo_type(t))
        return true;
    if (t->kind == PseudoTypeKindMaybeConstLocation)
        return could_already_refer_to_undefined_type(t->as<PseudoTypeMaybeConstLocation>()->regular_type);
    if (t->kind == PseudoTypeKindDirect)
        return type_node_could_refer_to_undefined(t->as<PseudoTypeDirect>()->type_node);
    if (t->kind == PseudoTypeKindUnion)
        return Core::some(t->as<PseudoTypeUnion>()->types, could_already_refer_to_undefined_type);
    return false;
}

int last_required_param_index(Slice<Node*> params) {
    return 1 + find_last_index(params, [](Node* node) {
               auto p = node->as_parameter_declaration();
               return !p->dot_dot_dot_token && !p->initializer && !p->question_token;
           });
}

PseudoType* add_undefined_if_definitely_required(PseudoType* expr) {
    if (could_already_refer_to_undefined_type(expr)) return expr;
    return new_pseudo_type_union(slice_of<PseudoType*>(expr, pseudo_type_undefined));
}

bool is_contextually_typed(Node* node) {
    return find_ancestor(node->parent,
                         [&](Node* n) -> bool {
                             return is_call_expression(n) || is_satisfies_expression(n) || is_jsx_element(n)
                                 || is_jsx_expression(n)
                                 || (is_variable_parameter_or_property(n) || is_assertion_expression(n)) && n->type()
                                 && !is_const_assertion(n);
                         })
        != nullptr;
}

struct PseudoChecker {
    bool strict_null_checks{};
    bool exact_optional_property_types{};
    PseudoType* get_type_of_accessor(Node* accessor) { return type_from_accessor(accessor); }
#include "pseudochecker/members/lookup.cpp"
};

}
