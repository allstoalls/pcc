// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Declarations {
using Diagnostics::Message;

struct Wording {
    const Printer::SymbolAccessibilityResult& result;
    Message* operator()(Message* unnameable, Message* private_module, Message* private_name) const {
        if (result.error_module_name == "") return private_name;
        return result.accessibility == Printer::SymbolAccessibilityCannotBeNamed ? unnameable : private_module;
    }
    Message* operator()(Message* private_module, Message* private_name) const {
        return (*this)(private_module, private_module, private_name);
    }
};

Message* property_message(Node* node, const Wording& wording) {
    if (Ast::is_static(node)) {
        return wording(
            Public_static_property_0_of_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Public_static_property_0_of_exported_class_has_or_is_using_name_1_from_private_module_2,
            Public_static_property_0_of_exported_class_has_or_is_using_private_name_1);
    } else if (is_class_declaration(node->parent) || is_parameter_declaration(node)) {
        return wording(
            Public_property_0_of_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Public_property_0_of_exported_class_has_or_is_using_name_1_from_private_module_2,
            Public_property_0_of_exported_class_has_or_is_using_private_name_1);
    } else {
        return wording(Property_0_of_exported_interface_has_or_is_using_name_1_from_private_module_2,
                       Property_0_of_exported_interface_has_or_is_using_private_name_1);
    }
}

Message* method_name_message(Node* node, const Wording& wording) {
    if (Ast::is_static(node)) {
        return wording(
            Public_static_method_0_of_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Public_static_method_0_of_exported_class_has_or_is_using_name_1_from_private_module_2,
            Public_static_method_0_of_exported_class_has_or_is_using_private_name_1);
    } else if (node->parent->kind == KindClassDeclaration) {
        return wording(
            Public_method_0_of_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Public_method_0_of_exported_class_has_or_is_using_name_1_from_private_module_2,
            Public_method_0_of_exported_class_has_or_is_using_private_name_1);
    } else {
        return wording(Method_0_of_exported_interface_has_or_is_using_name_1_from_private_module_2,
                       Method_0_of_exported_interface_has_or_is_using_private_name_1);
    }
}

Message* variable_message(const Wording& wording) {
    return wording(Exported_variable_0_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                   Exported_variable_0_has_or_is_using_name_1_from_private_module_2,
                   Exported_variable_0_has_or_is_using_private_name_1);
}

Message* accessor_type_message(Node* node, const Wording& wording) {
    if (node->kind == KindSetAccessor) {
        if (Ast::is_static(node)) {
            return wording(
                Parameter_type_of_public_static_setter_0_from_exported_class_has_or_is_using_name_1_from_private_module_2,
                Parameter_type_of_public_static_setter_0_from_exported_class_has_or_is_using_private_name_1);
        } else {
            return wording(
                Parameter_type_of_public_setter_0_from_exported_class_has_or_is_using_name_1_from_private_module_2,
                Parameter_type_of_public_setter_0_from_exported_class_has_or_is_using_private_name_1);
        }
    } else if (Ast::is_static(node)) {
        return wording(
            Return_type_of_public_static_getter_0_from_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Return_type_of_public_static_getter_0_from_exported_class_has_or_is_using_name_1_from_private_module_2,
            Return_type_of_public_static_getter_0_from_exported_class_has_or_is_using_private_name_1);
    } else {
        return wording(
            Return_type_of_public_getter_0_from_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
            Return_type_of_public_getter_0_from_exported_class_has_or_is_using_name_1_from_private_module_2,
            Return_type_of_public_getter_0_from_exported_class_has_or_is_using_private_name_1);
    }
}

Message* return_type_message(Node* node, const Wording& wording) {
    switch (node->kind) {
        case KindConstructSignature:
            return wording(
                Return_type_of_constructor_signature_from_exported_interface_has_or_is_using_name_0_from_private_module_1,
                Return_type_of_constructor_signature_from_exported_interface_has_or_is_using_private_name_0);
        case KindCallSignature:
            return wording(
                Return_type_of_call_signature_from_exported_interface_has_or_is_using_name_0_from_private_module_1,
                Return_type_of_call_signature_from_exported_interface_has_or_is_using_private_name_0);
        case KindIndexSignature:
            return wording(
                Return_type_of_index_signature_from_exported_interface_has_or_is_using_name_0_from_private_module_1,
                Return_type_of_index_signature_from_exported_interface_has_or_is_using_private_name_0);
        case KindMethodDeclaration: case KindMethodSignature:
            if (Ast::is_static(node)) {
                return wording(
                    Return_type_of_public_static_method_from_exported_class_has_or_is_using_name_0_from_external_module_1_but_cannot_be_named,
                    Return_type_of_public_static_method_from_exported_class_has_or_is_using_name_0_from_private_module_1,
                    Return_type_of_public_static_method_from_exported_class_has_or_is_using_private_name_0);
            } else if (node->parent->kind == KindClassDeclaration) {
                return wording(
                    Return_type_of_public_method_from_exported_class_has_or_is_using_name_0_from_external_module_1_but_cannot_be_named,
                    Return_type_of_public_method_from_exported_class_has_or_is_using_name_0_from_private_module_1,
                    Return_type_of_public_method_from_exported_class_has_or_is_using_private_name_0);
            } else {
                return wording(
                    Return_type_of_method_from_exported_interface_has_or_is_using_name_0_from_private_module_1,
                    Return_type_of_method_from_exported_interface_has_or_is_using_private_name_0);
            }
        case KindFunctionDeclaration:
            return wording(
                Return_type_of_exported_function_has_or_is_using_name_0_from_external_module_1_but_cannot_be_named,
                Return_type_of_exported_function_has_or_is_using_name_0_from_private_module_1,
                Return_type_of_exported_function_has_or_is_using_private_name_0);
        default: panic(Str("This is unknown kind for signature: ") + kind_string(node->kind));
    }
}

Message* parameter_type_message(Node* node, const Wording& wording) {
    switch (node->parent->kind) {
        case KindConstructor:
            return wording(
                Parameter_0_of_constructor_from_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                Parameter_0_of_constructor_from_exported_class_has_or_is_using_name_1_from_private_module_2,
                Parameter_0_of_constructor_from_exported_class_has_or_is_using_private_name_1);
        case KindConstructSignature: case KindConstructorType:
            return wording(
                Parameter_0_of_constructor_signature_from_exported_interface_has_or_is_using_name_1_from_private_module_2,
                Parameter_0_of_constructor_signature_from_exported_interface_has_or_is_using_private_name_1);
        case KindCallSignature:
            return wording(
                Parameter_0_of_call_signature_from_exported_interface_has_or_is_using_name_1_from_private_module_2,
                Parameter_0_of_call_signature_from_exported_interface_has_or_is_using_private_name_1);
        case KindIndexSignature:
            return wording(
                Parameter_0_of_index_signature_from_exported_interface_has_or_is_using_name_1_from_private_module_2,
                Parameter_0_of_index_signature_from_exported_interface_has_or_is_using_private_name_1);
        case KindMethodDeclaration: case KindMethodSignature:
            if (Ast::is_static(node->parent)) {
                return wording(
                    Parameter_0_of_public_static_method_from_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                    Parameter_0_of_public_static_method_from_exported_class_has_or_is_using_name_1_from_private_module_2,
                    Parameter_0_of_public_static_method_from_exported_class_has_or_is_using_private_name_1);
            } else if (node->parent->parent->kind == KindClassDeclaration) {
                return wording(
                    Parameter_0_of_public_method_from_exported_class_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                    Parameter_0_of_public_method_from_exported_class_has_or_is_using_name_1_from_private_module_2,
                    Parameter_0_of_public_method_from_exported_class_has_or_is_using_private_name_1);
            } else {
                return wording(
                    Parameter_0_of_method_from_exported_interface_has_or_is_using_name_1_from_private_module_2,
                    Parameter_0_of_method_from_exported_interface_has_or_is_using_private_name_1);
            }
        case KindFunctionDeclaration: case KindFunctionType: case KindArrowFunction: case KindFunctionExpression:
            return wording(
                Parameter_0_of_exported_function_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                Parameter_0_of_exported_function_has_or_is_using_name_1_from_private_module_2,
                Parameter_0_of_exported_function_has_or_is_using_private_name_1);
        case KindSetAccessor: case KindGetAccessor:
            return wording(Parameter_0_of_accessor_has_or_is_using_name_1_from_external_module_2_but_cannot_be_named,
                           Parameter_0_of_accessor_has_or_is_using_name_1_from_private_module_2,
                           Parameter_0_of_accessor_has_or_is_using_private_name_1);
        default: panic(Str("Unknown parent for parameter: ") + kind_string(node->parent->kind));
    }
}

Message* type_parameter_message(Node* node) {
    switch (node->parent->kind) {
        case KindClassDeclaration: return Type_parameter_0_of_exported_class_has_or_is_using_private_name_1;
        case KindInterfaceDeclaration: return Type_parameter_0_of_exported_interface_has_or_is_using_private_name_1;
        case KindMappedType: return Type_parameter_0_of_exported_mapped_object_type_is_using_private_name_1;
        case KindConstructorType: case KindConstructSignature:
            return Type_parameter_0_of_constructor_signature_from_exported_interface_has_or_is_using_private_name_1;
        case KindCallSignature:
            return Type_parameter_0_of_call_signature_from_exported_interface_has_or_is_using_private_name_1;
        case KindMethodDeclaration: case KindMethodSignature:
            if (Ast::is_static(node->parent))
                return Type_parameter_0_of_public_static_method_from_exported_class_has_or_is_using_private_name_1;
            else if (node->parent->parent->kind == KindClassDeclaration)
                return Type_parameter_0_of_public_method_from_exported_class_has_or_is_using_private_name_1;
            else return Type_parameter_0_of_method_from_exported_interface_has_or_is_using_private_name_1;
        case KindFunctionType:
        case KindFunctionDeclaration: return Type_parameter_0_of_exported_function_has_or_is_using_private_name_1;
        case KindInferType: return Extends_clause_for_inferred_type_0_has_or_is_using_private_name_1;
        case KindTypeAliasDeclaration:
        case KindJSTypeAliasDeclaration: return Type_parameter_0_of_exported_type_alias_has_or_is_using_private_name_1;
        default: panic(Str("This is unknown parent for type parameter: ") + kind_string(node->parent->kind));
    }
}

AccessError access_error(ErrorContext context, const Printer::SymbolAccessibilityResult& result) {
    auto node = context.node;
    auto name = get_name_of_declaration(node);
    Wording wording{result};
    if (context.kind == ErrorContextDefaultExport)
        return {node, Default_export_of_the_module_has_or_is_using_private_name_0};
    if (context.kind == ErrorContextExtendsClause)
        return {node, X_extends_clause_of_exported_class_0_has_or_is_using_private_name_1,
                node->parent->parent->name()};
    auto for_name = context.kind == ErrorContextName;
    switch (node->kind) {
        case KindVariableDeclaration: case KindBindingElement: return {node, variable_message(wording), name};
        case KindPropertyDeclaration: case KindPropertySignature: case KindPropertyAccessExpression:
        case KindElementAccessExpression:
        case KindBinaryExpression: return {node, property_message(node, wording), name};
        case KindConstructor: return {};
        case KindSetAccessor: case KindGetAccessor:
            if (for_name) return {node, property_message(node, wording), name};
            return {name, accessor_type_message(node, wording), name};
        case KindMethodDeclaration: case KindMethodSignature:
            if (for_name) return {node, method_name_message(node, wording), name};
            [[fallthrough]];
        case KindConstructSignature: case KindCallSignature: case KindFunctionDeclaration:
        case KindIndexSignature: return {name ? name : node, return_type_message(node, wording)};
        case KindParameter: {
            auto is_private_property = is_parameter_property_declaration(node, node->parent)
                && has_syntactic_modifier(node->parent, ModifierFlagsPrivate);
            return {node, is_private_property ? property_message(node, wording) : parameter_type_message(node, wording),
                    name};
        }
        case KindTypeParameter: return {node, type_parameter_message(node), name};
        case KindExpressionWithTypeArguments: case KindTypeReference: {
            auto owner = node->parent->parent;
            auto is_implements =
                is_heritage_clause(node->parent) && node->parent->as_heritage_clause()->token == KindImplementsKeyword;
            auto message = X_extends_clause_of_exported_interface_0_has_or_is_using_private_name_1;
            if (is_class_declaration(owner)) {
                if (is_implements && owner->name())
                    message = Implements_clause_of_exported_class_0_has_or_is_using_private_name_1;
                else if (is_implements) message = Default_export_of_the_module_has_or_is_using_private_name_0;
                else if (owner->name()) message = X_extends_clause_of_exported_class_0_has_or_is_using_private_name_1;
                else message = X_extends_clause_of_exported_class_has_or_is_using_private_name_0;
            }
            return {node, message, get_name_of_declaration(owner)};
        }
        case KindImportEqualsDeclaration: return {node, Import_declaration_0_is_using_private_name_1, name};
        case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
            return {node->type(),
                    wording(Exported_type_alias_0_has_or_is_using_private_name_1_from_module_2,
                            Exported_type_alias_0_has_or_is_using_private_name_1),
                    node->name()};
        case KindCallExpression: return {node->arguments()[1], variable_message(wording), node->arguments()[1]};
        default: panic(Str("no wording for an inaccessible name in ") + kind_string(node->kind));
    }
}

Message* suggestion(Ast::Kind kind) {
    switch (kind) {
        case KindArrowFunction: return Add_a_return_type_to_the_function_expression;
        case KindFunctionExpression: return Add_a_return_type_to_the_function_expression;
        case KindMethodDeclaration: return Add_a_return_type_to_the_method;
        case KindGetAccessor: return Add_a_return_type_to_the_get_accessor_declaration;
        case KindSetAccessor: return Add_a_type_to_parameter_of_the_set_accessor_declaration;
        case KindFunctionDeclaration: return Add_a_return_type_to_the_function_declaration;
        case KindConstructSignature: return Add_a_return_type_to_the_function_declaration;
        case KindParameter: return Add_a_type_annotation_to_the_parameter_0;
        case KindVariableDeclaration: return Add_a_type_annotation_to_the_variable_0;
        case KindPropertyDeclaration: return Add_a_type_annotation_to_the_property_0;
        case KindPropertySignature: return Add_a_type_annotation_to_the_property_0;
        case KindExportAssignment:
            return Move_the_expression_in_default_export_to_a_variable_and_add_a_type_annotation_to_it;
        default: return nullptr;
    }
}

Message* isolated_message(Ast::Kind kind) {
    switch (kind) {
        case KindFunctionExpression:
            return Function_must_have_an_explicit_return_type_annotation_with_isolatedDeclarations;
        case KindFunctionDeclaration:
            return Function_must_have_an_explicit_return_type_annotation_with_isolatedDeclarations;
        case KindArrowFunction: return Function_must_have_an_explicit_return_type_annotation_with_isolatedDeclarations;
        case KindMethodDeclaration:
            return Method_must_have_an_explicit_return_type_annotation_with_isolatedDeclarations;
        case KindConstructSignature:
            return Method_must_have_an_explicit_return_type_annotation_with_isolatedDeclarations;
        case KindGetAccessor:
            return At_least_one_accessor_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindSetAccessor:
            return At_least_one_accessor_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindParameter: return Parameter_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindVariableDeclaration: return Variable_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindPropertyDeclaration: return Property_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindPropertySignature: return Property_must_have_an_explicit_type_annotation_with_isolatedDeclarations;
        case KindComputedPropertyName:
            return Computed_property_names_on_class_or_object_literals_cannot_be_inferred_with_isolatedDeclarations;
        case KindSpreadAssignment:
            return Objects_that_contain_spread_assignments_can_t_be_inferred_with_isolatedDeclarations;
        case KindShorthandPropertyAssignment:
            return Objects_that_contain_shorthand_properties_can_t_be_inferred_with_isolatedDeclarations;
        case KindArrayLiteralExpression: return Only_const_arrays_can_be_inferred_with_isolatedDeclarations;
        case KindExportAssignment: return Default_exports_can_t_be_inferred_with_isolatedDeclarations;
        case KindSpreadElement: return Arrays_with_spread_elements_can_t_inferred_with_isolatedDeclarations;
        default: return nullptr;
    }
}

Node* nearest_declaration(Node* node) {
    auto result = find_ancestor(node, [](Node* n) {
        return is_export_assignment(n) || is_statement(n) || is_variable_declaration(n) || is_property_declaration(n)
            || is_parameter_declaration(n);
    });
    if (!result || is_export_assignment(result)) return result;
    if (is_return_statement(result))
        return find_ancestor(result,
                             [](Node* n) { return is_function_like_declaration(n) && !is_constructor_declaration(n); });
    return is_statement(result) ? nullptr : result;
}

void add_suggestion(Diagnostic* diagnostic, Node* node) {
    if (!node || !suggestion(node->kind)) return;
    auto name = !is_export_assignment(node) && node->name() ? Scanner::get_text_of_node(node->name()) : Str("");
    diagnostic->add_related_info(Checker::new_diagnostic_for_node(node, suggestion(node->kind), Args(name)));
}

Diagnostic* accessor_type_error(Node* node) {
    auto accessors = get_all_accessor_declarations_for_declaration(node, node->symbol()->declarations());
    auto target = is_set_accessor_declaration(node) && len(node->parameters()) > 0 ? +node->parameters()[0] : node;
    auto diagnostic = Checker::new_diagnostic_for_node(target, isolated_message(node->kind), nullptr);
    if (accessors.set_accessor) add_suggestion(diagnostic, accessors.set_accessor->as_node());
    if (accessors.get_accessor) add_suggestion(diagnostic, accessors.get_accessor->as_node());
    return diagnostic;
}

Diagnostic* expression_error(Node* node, Message* message = nullptr) {
    auto declaration = nearest_declaration(node);
    auto parent = node->parent;
    while (!is_statement(parent) && (is_parenthesized_expression(parent) || is_assertion_expression(parent)))
        parent = parent->parent;
    auto is_whole_value = declaration && declaration == parent;
    if (!message && is_whole_value) message = isolated_message(declaration->kind);
    if (!message) message = Expression_type_can_t_be_inferred_with_isolatedDeclarations;
    auto diagnostic = Checker::new_diagnostic_for_node(node, message, nullptr);
    add_suggestion(diagnostic, declaration);
    if (declaration && !is_whole_value) {
        diagnostic->add_related_info(Checker::new_diagnostic_for_node(
            node, Add_satisfies_and_a_type_assertion_to_this_expression_satisfies_T_as_T_to_make_the_type_explicit,
            nullptr));
    }
    return diagnostic;
}

Diagnostic* isolated_declaration_error(Checker::Checker* c, Node* node) {
    auto error = [&](Message* message, Node* suggestion_for, Slice<Any> args = nullptr) {
        auto diagnostic = Checker::new_diagnostic_for_node(node, message, args);
        add_suggestion(diagnostic, suggestion_for);
        return diagnostic;
    };
    if (find_ancestor(node, is_heritage_clause))
        return error(Extends_clause_can_t_contain_an_expression_with_isolatedDeclarations, nullptr);
    if (is_part_of_type_node(node) || is_type_query_node(node) || is_entity_name(node)
        || is_entity_name_expression(node)) {
        return error(Type_containing_private_name_0_can_t_be_used_with_isolatedDeclarations, nearest_declaration(node),
                     Args(Scanner::get_text_of_node(node)));
    }
    switch (node->kind) {
        case KindGetAccessor: case KindSetAccessor: return accessor_type_error(node);
        case KindComputedPropertyName: case KindShorthandPropertyAssignment: case KindSpreadAssignment:
        case KindArrayLiteralExpression:
        case KindSpreadElement: return error(isolated_message(node->kind), nearest_declaration(node));
        case KindMethodDeclaration: case KindConstructSignature: case KindFunctionExpression: case KindArrowFunction:
        case KindFunctionDeclaration: {
            auto diagnostic = error(isolated_message(node->kind), nearest_declaration(node));
            add_suggestion(diagnostic, node);
            return diagnostic;
        }
        case KindBindingElement:
            return error(Binding_elements_with_initializers_can_t_be_exported_directly_with_isolatedDeclarations,
                         nullptr);
        case KindPropertyDeclaration: case KindVariableDeclaration: return error(isolated_message(node->kind), node);
        case KindParameter:
            if (is_set_accessor_declaration(node->parent)) return accessor_type_error(node->parent);
            if (is_parse_tree_node(node) && c->requires_adding_implicit_undefined(node, nullptr, nullptr)) {
                return error(
                    Declaration_emit_for_this_parameter_requires_implicitly_adding_undefined_to_its_type_This_is_not_supported_with_isolatedDeclarations,
                    node);
            }
            return node->initializer() ? expression_error(node->initializer())
                                       : error(isolated_message(node->kind), node);
        case KindPropertyAssignment: return expression_error(node->initializer());
        case KindClassExpression:
            return expression_error(node, Inference_from_class_expressions_is_not_supported_with_isolatedDeclarations);
        default: return expression_error(node);
    }
}

constexpr Nodebuilder::Flags node_builder_flags = Nodebuilder::Flags(531469);
constexpr Nodebuilder::InternalFlags internal_node_builder_flags = Nodebuilder::InternalFlags(24);

constexpr SymbolFlags any_meaning = SymbolFlagsValue | SymbolFlagsType | SymbolFlagsNamespace | SymbolFlagsAlias;

template <class T> struct Restore {
    T& field;
    T saved;
    Restore(T& field) : field(field), saved(field) {}
    ~Restore() { field = saved; }
};

bool is_commonjs_module_exports(Node* node) {
    if (!is_binary_expression(node) || !is_expression_statement(node->parent) || !is_source_file(node->parent->parent)
        || !node->parent->parent->as_source_file()->commonjs_module_indicator) {
        return false;
    }
    auto kind = get_assignment_declaration_kind(node);
    return kind == JSDeclarationKindModuleExports || kind == JSDeclarationKindExportsProperty;
}

bool can_produce_diagnostics(Node* node) {
    switch (node->kind) {
        case KindVariableDeclaration: case KindPropertyDeclaration: case KindPropertySignature: case KindBindingElement:
        case KindSetAccessor: case KindGetAccessor: case KindConstructSignature: case KindCallSignature:
        case KindMethodDeclaration: case KindMethodSignature: case KindFunctionDeclaration: case KindParameter:
        case KindTypeParameter: case KindExpressionWithTypeArguments: case KindImportEqualsDeclaration:
        case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration: case KindConstructor: case KindIndexSignature:
        case KindPropertyAccessExpression: case KindElementAccessExpression: case KindBinaryExpression:
        case KindCallExpression: return true;
        case KindTypeReference: return is_heritage_clause(node->parent) && !is_class_expression(node->parent->parent);
        default: return false;
    }
}

bool is_enclosing_declaration(Node* node) {
    if (is_any<KindTypeAliasDeclaration, KindJSTypeAliasDeclaration, KindModuleDeclaration, KindClassDeclaration,
               KindInterfaceDeclaration, KindMappedType, KindVariableDeclaration>(node->kind))
        return true;
    return is_function_like(node);
}

Node* unwrap_parentheses(Node* node) {
    while (is_parenthesized_expression(node)) node = node->expression();
    return node;
}

bool has_initializers(Node* pattern) {
    return Core::some(pattern->elements(), [](Node* e) {
        return is_binding_element(e)
            && (e->initializer() || e->name() && is_binding_pattern(e->name()) && has_initializers(e->name()));
    });
}

Node* expando_statement(Node* declaration) {
    return is_variable_declaration(declaration) ? +declaration->parent->parent : declaration;
}

ThisPropertyKey this_property_key(Node* name, Node* node, bool is_static) {
    ThisPropertyKey key{.node = node, .is_static = is_static, .is_private = is_private_identifier(name)};
    if (is_dynamic_name(name)) return key;
    if (auto [text, ok] = try_get_text_of_property_name(name); ok) key.name = text, key.node = nullptr;
    return key;
}

bool is_derived_class(Node* node) {
    auto clause = get_heritage_clause(node, KindExtendsKeyword);
    auto types = clause ? +clause->as_heritage_clause()->types : nullptr;
    auto extends_null = types && len(types->nodes) == 1 && types->nodes[0]->expression()->kind == KindNullKeyword;
    auto clauses = node->class_like_data()->heritage_clauses;
    return clauses && len(clauses->nodes) > 0 && !extends_null;
}

bool is_inherited_this_property(Checker::Checker* c, Node* node) {
    auto symbol = c->get_symbol_of_declaration(node);
    if (!symbol || !symbol->parent()) return false;
    for (auto base : c->get_base_types(c->get_declared_type_of_symbol(symbol->parent()))) {
        auto inherited = c->get_property_of_type(base, symbol->name());
        if (!inherited) continue;
        if (inherited->flags() & (SymbolFlagsAccessor | SymbolFlagsMethod | SymbolFlagsFunction)) return true;
        auto same_optional = (symbol->flags() & SymbolFlagsOptional) == (inherited->flags() & SymbolFlagsOptional);
        if (same_optional && c->is_readonly_symbol(inherited) == c->is_readonly_symbol(symbol)
            && c->is_type_identical_to(c->get_type_of_symbol(symbol), c->get_type_of_symbol(inherited))) {
            return true;
        }
    }
    return false;
}

struct DeclarationChecker : Nodebuilder::SymbolTracker {
    Checker::Checker* c{};
    Checker::NodeBuilder* node_builder{};
    SourceFile* file{};
    bool isolated_declarations{};
    bool strip_internal{};
    Slice<Diagnostic*> diagnostics{};
    Findings* findings{};
    Str written{};
    ErrorContext context{};
    bool keep_context{};
    Node* error_name_node{};
    Slice<Node*> fallback_stack{};
    Node* enclosing_declaration{};
    bool in_class_expression{};
    Symbol* watched_class_symbol{};
    Slice<Node*> late_marked_statements{};
    Collections::Set<Node*> checked_statements{};
    Collections::Set<Str> common_js_exports{};
    Collections::Set<Node*> expando_hosts{};
    HashMap<Node*, Slice<Node*>> deferred_expando_assignments{};
    Collections::Set<ThisPropertyKey> this_properties{};
    bool is_visible(Node* node) { return c->is_declaration_visible(node); }
    void drop(Node* node) {
        if (findings) findings->dropped.add(node);
    }
#include "declarations/members/check.cpp"
};

}
