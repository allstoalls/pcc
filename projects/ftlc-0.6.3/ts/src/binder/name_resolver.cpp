// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Binder {
static const auto passes_names = [] {
    Array<bool, 354> r{};
    for (int k = 0; k < 354; ++k) r[k] = !locals_container_data_at[k];
    for (auto k :
         {KindSourceFile, KindModuleDeclaration, KindEnumDeclaration, KindPropertyDeclaration, KindClassDeclaration,
          KindClassExpression, KindInterfaceDeclaration, KindExpressionWithTypeArguments, KindComputedPropertyName,
          KindDecorator, KindParameter, KindBindingElement, KindInferType, KindExportSpecifier, KindTypeQuery,
          KindAsExpression, KindTypeAssertionExpression, KindTypeAliasDeclaration, KindJSTypeAliasDeclaration})
        r[k] = false;
    return r;
}();
static const auto only_locals = [] {
    Array<bool, 354> r{};
    for (auto k : {KindBlock, KindCaseBlock, KindCatchClause, KindForStatement, KindForInStatement, KindForOfStatement,
                   KindConditionalType, KindMappedType, KindFunctionType, KindConstructorType, KindCallSignature,
                   KindConstructSignature, KindMethodSignature, KindIndexSignature})
        r[k] = true;
    return r;
}();

struct NameResolver {
    CompilerOptions* compiler_options{};
    Func<Symbol*(Node*)> get_symbol_of_declaration{};
    Func<Diagnostic*(Node*, Message*, Slice<Any>)> error{};
    SymbolMap* globals{};
    Symbol* arguments_symbol{};
    Symbol* require_symbol{};
    Func<Symbol*(SymbolMap*, Str, SymbolFlags)> lookup{};
    bool looks_up_similar{};
    Func<void(Symbol*, SymbolFlags)> symbol_referenced{};
    Func<void(Node*, Tristate)> set_requires_scope_change_cache{};
    Func<Tristate(Node*)> get_requires_scope_change_cache{};
    Func<bool(Node*, Str, Node*, Symbol*)> on_property_with_invalid_initializer{};
    Func<void(Node*, Str, SymbolFlags, Message*)> on_failed_to_resolve_symbol{};
    Func<void(Node*, Symbol*, SymbolFlags, Node*, Node*, bool)> on_successfully_resolved_symbol{};
    Symbol* resolve(Node* location, Str name, SymbolFlags meaning, Message* name_not_found_message, bool is_use,
                    bool exclude_globals) {
        Symbol* result{};
        Node* last_location{};
        Node* last_self_reference_location{};
        Node* property_with_invalid_initializer{};
        Node* associated_declaration_for_containing_initializer_or_binding_name{};
        bool within_deferred_context{};
        Node* grandparent{};
        auto original_location = location;
        auto name_is_const = name == "const";
        name = name.hashed();
        while (location) {
            if (passes_names[location->kind]) {
                last_location = location;
                location = location->parent;
                continue;
            }
            if (name_is_const && is_const_assertion(location)) return nullptr;
            if (is_module_or_enum_declaration(location) && last_location && location->name() == last_location) {
                last_location = location;
                location = location->parent;
            }
            auto is_module_attributes = is_module_declaration(location) && location->as_module_declaration()->attributes
                && last_location == location->as_module_declaration()->attributes;
            auto locals = location->locals();
            if (locals && (locals->may_have(name) || looks_up_similar) && !is_global_source_file(location)) {
                result = lookup(locals, name, meaning);
                if (result) {
                    bool use_result = true;
                    if (is_module_attributes) {
                        use_result = false;
                    } else if (is_function_like(location) && last_location && last_location != location->body()) {
                        if ((meaning & result->flags() & SymbolFlagsType) && last_location->kind != KindJSDoc) {
                            use_result = (result->flags() & SymbolFlagsTypeParameter)
                                && ((last_location->flags & NodeFlagsSynthesized) || last_location == location->type()
                                    || last_location->kind == KindParameter
                                    || last_location->kind == KindJSDocParameterTag
                                    || last_location->kind == KindJSDocReturnTag
                                    || last_location->kind == KindTypeParameter);
                        }
                        if (meaning & result->flags() & (SymbolFlagsVariable | SymbolFlagsFunction)) {
                            if (use_outer_variable_scope_in_parameter(result, location, last_location)) {
                                use_result = false;
                            } else if (result->flags() & SymbolFlagsFunctionScopedVariable) {
                                use_result = last_location->kind == KindParameter
                                    || (last_location->flags & NodeFlagsSynthesized)
                                    || last_location == location->type()
                                        && find_ancestor(result->value_declaration(), is_parameter_declaration);
                            }
                        }
                    } else if (location->kind == KindConditionalType) {
                        use_result = last_location == location->as_conditional_type_node()->true_type;
                    }
                    if (use_result) goto loop_break;
                    result = nullptr;
                }
            }
            if (only_locals[location->kind]) {
                last_location = location;
                location = location->parent;
                continue;
            }
            within_deferred_context = within_deferred_context || get_is_deferred_context(location, last_location);
            switch (location->kind) {
                case KindSourceFile:
                    if (!Ast::is_external_or_commonjs_module(location->as_source_file())) break;
                    [[fallthrough]];
                case KindModuleDeclaration: {
                    if (is_module_attributes) break;
                    auto module_symbol = get_symbol_of_declaration(location);
                    if (!module_symbol) break;
                    auto module_exports = module_symbol->exports();
                    if (is_source_file(location)
                        || is_module_declaration(location) && (location->flags & NodeFlagsAmbient)
                            && !is_global_scope_augmentation(location)) {
                        result = module_exports->get(internal_symbol_name_default);
                        if (result) {
                            auto local_symbol = get_local_symbol_for_export_default(result);
                            if (local_symbol && (result->flags() & meaning) && local_symbol->name() == name)
                                goto loop_break;
                            result = nullptr;
                        }
                        auto module_export = module_exports->get(name);
                        if (module_export && module_export->flags() == SymbolFlagsAlias
                            && (get_declaration_of_kind(module_export, KindExportSpecifier)
                                || get_declaration_of_kind(module_export, KindNamespaceExport))) {
                            break;
                        }
                    }
                    if (name != internal_symbol_name_default) {
                        if (result = lookup(module_exports, name, meaning & SymbolFlagsModuleMember); result) {
                            if (is_source_file(location) && location->as_source_file()->commonjs_module_indicator
                                && !(result->flags() & SymbolFlagsType))
                                result = nullptr;
                            else goto loop_break;
                        }
                    }
                    break;
                }
                case KindEnumDeclaration: {
                    auto enum_symbol = get_symbol_of_declaration(location);
                    if (!enum_symbol) break;
                    result = lookup(enum_symbol->exports(), name, meaning & SymbolFlagsEnumMember);
                    if (result) {
                        if (name_not_found_message && compiler_options->get_isolated_modules()
                            && !(location->flags & NodeFlagsAmbient)
                            && get_source_file_of_node(location)
                                != get_source_file_of_node(result->value_declaration())) {
                            auto isolated_modules_like_flag_name = compiler_options->verbatim_module_syntax == TSTrue
                                ? Str("verbatimModuleSyntax")
                                : "isolatedModules";
                            error(
                                original_location,
                                Cannot_access_0_from_another_file_without_qualification_when_1_is_enabled_Use_2_instead,
                                Args(name, isolated_modules_like_flag_name, enum_symbol->name() + "." + name));
                        }
                        goto loop_break;
                    }
                    break;
                }
                case KindPropertyDeclaration: {
                    if (!is_static(location)) {
                        if (auto ctor = find_constructor_declaration(location->parent); ctor && ctor->locals()) {
                            if (lookup(ctor->locals(), name, meaning & SymbolFlagsValue))
                                property_with_invalid_initializer = location;
                        }
                    }
                    break;
                }
                case KindClassDeclaration: case KindClassExpression: case KindInterfaceDeclaration: {
                    result = lookup(get_symbol_of_declaration(location)->members(), name, meaning & SymbolFlagsType);
                    if (result) {
                        if (!is_type_parameter_symbol_declared_in_container(result, location)) {
                            result = nullptr;
                            break;
                        }
                        if (last_location && is_static(last_location)) {
                            if (name_not_found_message)
                                error(original_location, Static_members_cannot_reference_class_type_parameters,
                                      nullptr);
                            return nullptr;
                        }
                        goto loop_break;
                    }
                    if (is_class_expression(location) && (meaning & SymbolFlagsClass)) {
                        if (auto class_name = location->name(); class_name && name == class_name->text()) {
                            result = location->symbol();
                            goto loop_break;
                        }
                    }
                    break;
                }
                case KindExpressionWithTypeArguments: {
                    if (last_location == location->expression() && is_heritage_clause(location->parent)
                        && location->parent->as_heritage_clause()->token == KindExtendsKeyword) {
                        if (auto container = location->parent->parent; is_class_like(container)) {
                            result = lookup(get_symbol_of_declaration(container)->members(), name,
                                            meaning & SymbolFlagsType);
                            if (result) {
                                if (name_not_found_message)
                                    error(original_location,
                                          Base_class_expressions_cannot_reference_class_type_parameters, nullptr);
                                return nullptr;
                            }
                        }
                    }
                    break;
                }
                case KindComputedPropertyName:
                    grandparent = location->parent->parent;
                    if (is_class_like(grandparent) || is_interface_declaration(grandparent)) {
                        result =
                            lookup(get_symbol_of_declaration(grandparent)->members(), name, meaning & SymbolFlagsType);
                        if (result) {
                            if (name_not_found_message) {
                                error(
                                    original_location,
                                    A_computed_property_name_cannot_reference_a_type_parameter_from_its_containing_type,
                                    nullptr);
                            }
                            return nullptr;
                        }
                    }
                    break;
                case KindMethodDeclaration: case KindConstructor: case KindGetAccessor: case KindSetAccessor:
                case KindFunctionDeclaration:
                    if ((meaning & SymbolFlagsVariable) && name == "arguments") {
                        result = arguments_symbol;
                        goto loop_break;
                    }
                    break;
                case KindFunctionExpression: {
                    if ((meaning & SymbolFlagsVariable) && name == "arguments") {
                        result = arguments_symbol;
                        goto loop_break;
                    }
                    if (meaning & SymbolFlagsFunction) {
                        auto function_name = location->as_function_expression()->name();
                        if (function_name && name == function_name->text()) {
                            result = location->symbol();
                            goto loop_break;
                        }
                    }
                    break;
                }
                case KindDecorator:
                    if (location->parent && location->parent->kind == KindParameter) location = location->parent;
                    if (location->parent
                        && (is_class_element(location->parent) || location->parent->kind == KindClassDeclaration))
                        location = location->parent;
                    break;
                case KindParameter: {
                    auto parameter_declaration = location->as_parameter_declaration();
                    if (last_location
                        && (last_location == parameter_declaration->initializer
                            || last_location == parameter_declaration->name() && is_binding_pattern(last_location))) {
                        if (!associated_declaration_for_containing_initializer_or_binding_name)
                            associated_declaration_for_containing_initializer_or_binding_name = location;
                    }
                    break;
                }
                case KindBindingElement: {
                    auto binding_element = location->as_binding_element();
                    if (last_location
                        && (last_location == binding_element->initializer
                            || last_location == binding_element->name() && is_binding_pattern(last_location))) {
                        if (is_part_of_parameter_declaration(location)
                            && !associated_declaration_for_containing_initializer_or_binding_name)
                            associated_declaration_for_containing_initializer_or_binding_name = location;
                    }
                    break;
                }
                case KindInferType: {
                    if (meaning & SymbolFlagsTypeParameter) {
                        auto parameter_name =
                            location->as_infer_type_node()->type_parameter->as_type_parameter_declaration()->name();
                        if (parameter_name && name == parameter_name->text()) {
                            result = location->as_infer_type_node()->type_parameter->symbol();
                            goto loop_break;
                        }
                    }
                    break;
                }
                case KindExportSpecifier: {
                    auto export_specifier = location->as_export_specifier();
                    if (last_location && last_location == export_specifier->property_name
                        && location->parent->parent->module_specifier())
                        location = location->parent->parent->parent;
                    break;
                }
            }
            if (is_self_reference_location(location, last_location)) last_self_reference_location = location;
            last_location = location;
            location = location->parent;
        }
    loop_break:;
        if (is_use && result && (!last_self_reference_location || result != last_self_reference_location->symbol())) {
            if (symbol_referenced != nullptr) symbol_referenced(result, meaning);
        }
        if (!result && !exclude_globals) result = lookup(globals, name, meaning | SymbolFlagsGlobalLookup);
        if (!result) {
            if (original_location && is_in_js_file(original_location) && original_location->parent) {
                if (is_require_call(original_location->parent, false)) return require_symbol;
            }
        }
        if (name_not_found_message) {
            if (property_with_invalid_initializer && on_property_with_invalid_initializer != nullptr
                && on_property_with_invalid_initializer(original_location, name, property_with_invalid_initializer,
                                                        result)) {
                return nullptr;
            }
            if (!result) {
                if (on_failed_to_resolve_symbol != nullptr)
                    on_failed_to_resolve_symbol(original_location, name, meaning, name_not_found_message);
            } else if (on_successfully_resolved_symbol != nullptr) {
                on_successfully_resolved_symbol(original_location, result, meaning, last_location,
                                                associated_declaration_for_containing_initializer_or_binding_name,
                                                within_deferred_context);
            }
        }
        return result;
    }

    bool use_outer_variable_scope_in_parameter(Symbol* result, Node* location, Node* last_location) {
        if (is_parameter_declaration(last_location)) {
            auto body = location->body();
            if (body && result->value_declaration() && result->value_declaration()->pos() >= body->pos()
                && result->value_declaration()->end() <= body->end()) {
                auto function_location = location;
                auto declaration_requires_scope_change = get_requires_scope_change_cache(function_location);
                if (declaration_requires_scope_change == TSUnknown) {
                    declaration_requires_scope_change =
                        Core::some(function_location->parameters(),
                                   [this](Node* a0) { return requires_scope_change(a0); })
                        ? TSTrue
                        : TSFalse;
                    set_requires_scope_change_cache(function_location, declaration_requires_scope_change);
                }
                return declaration_requires_scope_change != TSTrue;
            }
        }
        return false;
    }

    bool requires_scope_change(Node* node) {
        auto d = node->as_parameter_declaration();
        return requires_scope_change_worker(d->name())
            || d->initializer && requires_scope_change_worker(d->initializer);
    }

    bool requires_scope_change_worker(Node* node) {
        switch (node->kind) {
            case KindArrowFunction: case KindFunctionExpression: case KindFunctionDeclaration:
            case KindConstructor: return false;
            case KindMethodDeclaration: case KindGetAccessor: case KindSetAccessor:
            case KindPropertyAssignment: return requires_scope_change_worker(node->name());
            case KindPropertyDeclaration:
                if (has_static_modifier(node)) return !compiler_options->get_emit_standard_class_fields();
                return requires_scope_change_worker(node->as_property_declaration()->name());
            default:
                if (is_nullish_coalesce(node) || is_optional_chain(node))
                    return compiler_options->get_emit_script_target() < ScriptTargetES2020;
                if (is_binding_element(node) && node->as_binding_element()->dot_dot_dot_token
                    && is_object_binding_pattern(node->parent))
                    return compiler_options->get_emit_script_target() < ScriptTargetES2017;
                if (is_type_node(node)) return false;
                return node->for_each_child(own([this](Node* a0) mutable { return requires_scope_change_worker(a0); }));
        }
    }
};

Symbol* get_local_symbol_for_export_default(Symbol* symbol) {
    if (!is_export_default_symbol(symbol)) return nullptr;
    for (auto decl : symbol->declarations())
        if (auto local_symbol = decl->local_symbol()) return local_symbol;
    return nullptr;
}

bool is_export_default_symbol(Symbol* symbol) {
    return symbol && len(symbol->declarations()) > 0
        && has_syntactic_modifier(symbol->declarations()[0], ModifierFlagsDefault);
}

bool get_is_deferred_context(Node* location, Node* last_location) {
    if (location->kind != KindArrowFunction && location->kind != KindFunctionExpression) {
        return is_type_query_node(location)
            || (is_function_like_declaration(location)
                || location->kind == KindPropertyDeclaration && !is_static(location))
            && (!last_location || last_location != location->name());
    }
    if (last_location && last_location == location->name()) return false;
    if (location->body_data()->asterisk_token || has_syntactic_modifier(location, ModifierFlagsAsync)) return true;
    return get_immediately_invoked_function_expression(location) == nullptr;
}

bool is_type_parameter_symbol_declared_in_container(Symbol* symbol, Node* container) {
    return Core::some(symbol->declarations(),
                      [&](Node* d) { return d->kind == KindTypeParameter && d->parent == container; });
}

bool is_self_reference_location(Node* node, Node* last_location) {
    switch (node->kind) {
        case KindParameter: return last_location && last_location == node->name();
        case KindFunctionDeclaration: case KindClassDeclaration: case KindInterfaceDeclaration:
        case KindEnumDeclaration: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
        case KindModuleDeclaration: return true;
    }
    return false;
}

}
