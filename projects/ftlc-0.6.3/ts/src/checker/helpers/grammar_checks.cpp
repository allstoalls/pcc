// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Node* get_last_identifier_of_entity_name(Node* name) {
    return is_qualified_name(name) ? +name->as_qualified_name()->right : name;
}

Node* get_identifier_from_entity_name_expression(Node* node) {
    switch (node->kind) {
        case KindIdentifier: return node;
        case KindPropertyAccessExpression: return node->as_property_access_expression()->name();
        default: return nullptr;
    }
}

struct ModifierProblem {
    Message* message{};
    Str first{}, second{};
};

static ModifierProblem find_modifier_problem(Node* node, Node* modifier, ModifierFlags flags,
                                             NodeFlags block_scope_kind) {
    auto kind = modifier->kind;
    auto text = Scanner::token_to_string(kind);
    auto parent = node->parent;
    auto is_parameter = node->kind == KindParameter;
    auto is_module_element = parent->kind == KindModuleBlock || parent->kind == KindSourceFile;
    auto has = [&](Ast::Kind other) { return (flags & modifier_to_flag(other)) != ModifierFlagsNone; };
    auto early = [&](std::initializer_list<Ast::Kind> later) -> Str {
        if (!(modifier->flags & NodeFlagsReparsed))
            for (auto other : later)
                if (has(other)) return Scanner::token_to_string(other);
        return "";
    };
    auto must_precede = [&](Str other) { return ModifierProblem{X_0_modifier_must_precede_1_modifier, text, other}; };
    auto not_with = [&](Ast::Kind other) {
        return ModifierProblem{X_0_modifier_cannot_be_used_with_1_modifier, text, Scanner::token_to_string(other)};
    };
    auto is_accessibility = kind == KindPublicKeyword || kind == KindProtectedKeyword || kind == KindPrivateKeyword;
    if (kind != KindReadonlyKeyword) {
        if (node->kind == KindPropertySignature || node->kind == KindMethodSignature)
            return {X_0_modifier_cannot_appear_on_a_type_member, text};
        if (node->kind == KindIndexSignature && (kind != KindStaticKeyword || !is_class_like(parent)))
            return {X_0_modifier_cannot_appear_on_an_index_signature, text};
    }
    if (node->kind == KindTypeParameter && kind != KindInKeyword && kind != KindOutKeyword && kind != KindConstKeyword)
        return {X_0_modifier_cannot_appear_on_a_type_parameter, text};
    if (is_accessibility && (flags & ModifierFlagsAccessibilityModifier)) return {Accessibility_modifier_already_seen};
    if (has(kind) && kind != KindDefaultKeyword && kind != KindConstKeyword && kind != KindInKeyword
        && kind != KindOutKeyword) {
        return {X_0_modifier_already_seen, text};
    }
    switch (kind) {
        case KindConstKeyword:
            if (node->kind == KindTypeParameter && !is_function_like_declaration(parent) && !is_class_like(parent)
                && !is_function_type_node(parent) && !is_constructor_type_node(parent)
                && !is_call_signature_declaration(parent) && !is_construct_signature_declaration(parent)
                && !is_method_signature_declaration(parent)) {
                return {X_0_modifier_can_only_appear_on_a_type_parameter_of_a_function_method_or_class, text};
            }
            break;
        case KindOverrideKeyword:
            if (has(KindDeclareKeyword)) return not_with(KindDeclareKeyword);
            if (auto other = early({KindReadonlyKeyword, KindAccessorKeyword, KindAsyncKeyword}); other != "")
                return must_precede(other);
            break;
        case KindPublicKeyword: case KindProtectedKeyword: case KindPrivateKeyword:
            if (auto other = early({KindOverrideKeyword, KindStaticKeyword, KindAccessorKeyword, KindReadonlyKeyword,
                                    KindAsyncKeyword});
                other != "") {
                return must_precede(other);
            }
            if (is_module_element) return {X_0_modifier_cannot_appear_on_a_module_or_namespace_element, text};
            if (has(KindAbstractKeyword)) {
                if (kind == KindPrivateKeyword) return not_with(KindAbstractKeyword);
                if (auto other = early({KindAbstractKeyword}); other != "") return must_precede(other);
            } else if (is_private_identifier_class_element_declaration(node)) {
                return {An_accessibility_modifier_cannot_be_used_with_a_private_identifier};
            }
            break;
        case KindStaticKeyword:
            if (auto other = early({KindReadonlyKeyword, KindAsyncKeyword, KindAccessorKeyword}); other != "")
                return must_precede(other);
            if (is_module_element) return {X_0_modifier_cannot_appear_on_a_module_or_namespace_element, text};
            if (is_parameter) return {X_0_modifier_cannot_appear_on_a_parameter, text};
            if (has(KindAbstractKeyword)) return not_with(KindAbstractKeyword);
            if (auto other = early({KindOverrideKeyword}); other != "") return must_precede(other);
            break;
        case KindAccessorKeyword:
            if (has(KindReadonlyKeyword)) return not_with(KindReadonlyKeyword);
            if (has(KindDeclareKeyword)) return not_with(KindDeclareKeyword);
            if (node->kind != KindPropertyDeclaration)
                return {X_accessor_modifier_can_only_appear_on_a_property_declaration};
            break;
        case KindReadonlyKeyword:
            if (node->kind != KindPropertyDeclaration && node->kind != KindPropertySignature
                && node->kind != KindIndexSignature && !is_parameter) {
                return {X_readonly_modifier_can_only_appear_on_a_property_declaration_or_index_signature};
            }
            if (has(KindAccessorKeyword)) return not_with(KindAccessorKeyword);
            break;
        case KindExportKeyword:
            if (auto other = early({KindDeclareKeyword, KindAbstractKeyword, KindAsyncKeyword}); other != "")
                return must_precede(other);
            if (is_class_like(parent) && !is_js_type_alias_declaration(node))
                return {X_0_modifier_cannot_appear_on_class_elements_of_this_kind, text};
            if (is_parameter) return {X_0_modifier_cannot_appear_on_a_parameter, text};
            break;
        case KindDefaultKeyword: {
            auto container = parent->kind == KindSourceFile ? parent : parent->parent;
            if (container->kind == KindModuleDeclaration && !is_ambient_module(container))
                return {A_default_export_can_only_be_used_in_an_ECMAScript_style_module};
            break;
        }
        case KindDeclareKeyword:
            if (auto other = early({KindAbstractKeyword}); other != "") return must_precede(other);
            for (auto other : {KindAsyncKeyword, KindOverrideKeyword})
                if (has(other))
                    return {X_0_modifier_cannot_be_used_in_an_ambient_context, Scanner::token_to_string(other)};
            if (is_class_like(parent) && !is_property_declaration(node))
                return {X_0_modifier_cannot_appear_on_class_elements_of_this_kind, text};
            if (is_parameter) return {X_0_modifier_cannot_appear_on_a_parameter, text};
            break;
        case KindAbstractKeyword:
            if (node->kind != KindClassDeclaration && node->kind != KindConstructorType) {
                if (node->kind != KindMethodDeclaration && node->kind != KindPropertyDeclaration
                    && node->kind != KindGetAccessor && node->kind != KindSetAccessor) {
                    return {X_abstract_modifier_can_only_appear_on_a_class_method_or_property_declaration};
                }
                if (parent->kind != KindClassDeclaration || !has_syntactic_modifier(parent, ModifierFlagsAbstract)) {
                    return {node->kind == KindPropertyDeclaration
                                ? Abstract_properties_can_only_appear_within_an_abstract_class
                                : Abstract_methods_can_only_appear_within_an_abstract_class};
                }
                for (auto other : {KindStaticKeyword, KindPrivateKeyword, KindAsyncKeyword})
                    if (has(other))
                        return {X_0_modifier_cannot_be_used_with_1_modifier, Scanner::token_to_string(other), text};
                if (auto other = early({KindOverrideKeyword, KindAccessorKeyword}); other != "")
                    return must_precede(other);
            }
            if (auto name = node->name(); name && name->kind == KindPrivateIdentifier)
                return {X_0_modifier_cannot_be_used_with_a_private_identifier, text};
            break;
        case KindAsyncKeyword:
            if (has(KindDeclareKeyword) || (parent->flags & NodeFlagsAmbient))
                return {X_0_modifier_cannot_be_used_in_an_ambient_context, text};
            if (is_parameter) return {X_0_modifier_cannot_appear_on_a_parameter, text};
            if (has(KindAbstractKeyword)) return not_with(KindAbstractKeyword);
            break;
        case KindInKeyword: case KindOutKeyword:
            if (node->kind != KindTypeParameter
                || !is_interface_declaration(parent) && !is_class_like(parent)
                    && !is_type_or_js_type_alias_declaration(parent)) {
                return {X_0_modifier_can_only_appear_on_a_type_parameter_of_a_class_interface_or_type_alias, text};
            }
            if (has(kind)) return {X_0_modifier_already_seen, text};
            if (kind == KindInKeyword && has(KindOutKeyword)) return must_precede("out");
            break;
    }
    if (kind == KindExportKeyword || kind == KindDefaultKeyword || kind == KindDeclareKeyword) {
        if (block_scope_kind == NodeFlagsUsing) return {X_0_modifier_cannot_appear_on_a_using_declaration, text};
        if (block_scope_kind == NodeFlagsAwaitUsing)
            return {X_0_modifier_cannot_appear_on_an_await_using_declaration, text};
    }
    if (kind == KindDefaultKeyword && !has(KindExportKeyword) && !(modifier->flags & NodeFlagsReparsed))
        return {X_0_modifier_must_precede_1_modifier, "export", text};
    if (kind == KindDeclareKeyword) {
        if ((parent->flags & NodeFlagsAmbient) && parent->kind == KindModuleBlock)
            return {A_declare_modifier_cannot_be_used_in_an_already_ambient_context};
        if (is_private_identifier_class_element_declaration(node))
            return {X_0_modifier_cannot_be_used_with_a_private_identifier, text};
        if (has(KindAccessorKeyword)) return not_with(KindAccessorKeyword);
    }
    return {};
}

static bool is_negated(Node* expr, Ast::Kind literal) {
    return expr->kind == KindPrefixUnaryExpression && expr->as_prefix_unary_expression()->operator_ == KindMinusToken
        && expr->as_prefix_unary_expression()->operand->kind == literal;
}

bool is_initializer_string_or_number_literal_expression(Node* expr) {
    return is_string_or_numeric_literal_like(expr) || is_negated(expr, KindNumericLiteral);
}

bool is_initializer_big_int_literal_expression(Node* expr) {
    return expr->kind == KindBigIntLiteral || is_negated(expr, KindBigIntLiteral);
}

}
