// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

bool is_declaration_visible(Node* node) {
    if (!node || !is_parse_tree_node(node)) return false;
    auto links = emit_resolver_links.declaration_links.get(node);
    if (links->is_visible == TSUnknown)
        links->is_visible = determine_if_declaration_is_visible(node) ? TSTrue : TSFalse;
    return links->is_visible == TSTrue;
}

bool determine_if_declaration_is_visible(Node* node) {
    switch (node->kind) {
        case KindJSDocCallbackTag: case KindJSDocTypedefTag:
            return node->parent && node->parent->parent && node->parent->parent->parent
                && is_source_file(node->parent->parent->parent);
        case KindBindingElement: return is_declaration_visible(node->parent->parent);
        case KindVariableDeclaration: case KindModuleDeclaration: case KindClassDeclaration:
        case KindInterfaceDeclaration: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
        case KindFunctionDeclaration: case KindEnumDeclaration: case KindImportEqualsDeclaration: {
            if (is_variable_declaration(node)) {
                if (is_binding_pattern(node->name()) && len(node->name()->elements()) == 0) return false;
            }
            if (is_external_module_augmentation(node) || is_implicitly_exported_jsdoc_declaration(node)) return true;
            auto parent = get_declaration_container(node);
            if (!(get_combined_modifier_flags_cached(node) & ModifierFlagsExport)
                && !(node->kind != KindImportEqualsDeclaration && parent->kind != KindSourceFile
                     && (parent->flags & NodeFlagsAmbient))) {
                return is_global_source_file(parent);
            }
            return is_declaration_visible(parent);
        }
        case KindPropertyDeclaration: case KindPropertySignature: case KindGetAccessor: case KindSetAccessor:
        case KindMethodDeclaration: case KindMethodSignature:
            return !get_effective_declaration_flags(node, ModifierFlagsPrivate | ModifierFlagsProtected)
                && is_declaration_visible(node->parent);
        case KindConstructor: case KindConstructSignature: case KindCallSignature: case KindIndexSignature:
        case KindParameter: case KindModuleBlock: case KindFunctionType: case KindConstructorType: case KindTypeLiteral:
        case KindTypeReference: case KindArrayType: case KindTupleType: case KindUnionType: case KindIntersectionType:
        case KindParenthesizedType: case KindNamedTupleMember: return is_declaration_visible(node->parent);
        case KindTypeParameter: case KindSourceFile: case KindNamespaceExportDeclaration: return true;
        case KindExportSpecifier: {
            auto export_decl = node->parent->parent;
            if (is_export_declaration(export_decl) && !export_decl->as_export_declaration()->module_specifier)
                return is_declaration_visible(export_decl->parent);
            return false;
        }
        default: return false;
    }
}

Printer::SymbolAccessibilityResult is_entity_name_visible(Node* entity_name, Node* enclosing_declaration,
                                                          bool should_compute_alias_to_make_visible) {
    if (!is_parse_tree_node(entity_name))
        return Printer::SymbolAccessibilityResult{.accessibility = Printer::SymbolAccessibilityNotAccessible};
    auto meaning = get_meaning_of_entity_name_reference(entity_name);
    auto first_identifier = get_first_identifier(entity_name);
    auto symbol = resolve_name(enclosing_declaration, first_identifier->text(), meaning, nullptr, false, false);
    if (symbol && (symbol->flags() & SymbolFlagsTypeParameter) && (meaning & SymbolFlagsType))
        return Printer::SymbolAccessibilityResult{.accessibility = Printer::SymbolAccessibilityAccessible};
    if (!symbol && is_this_identifier(first_identifier)) {
        auto sym = get_symbol_of_declaration(get_this_container(first_identifier, false, false));
        if (is_symbol_accessible(sym, enclosing_declaration, meaning, false).accessibility
            == Printer::SymbolAccessibilityAccessible)
            return Printer::SymbolAccessibilityResult{.accessibility = Printer::SymbolAccessibilityAccessible};
    }
    if (!symbol) {
        return Printer::SymbolAccessibilityResult{.accessibility = Printer::SymbolAccessibilityNotResolved,
                                                  .error_symbol_name = first_identifier->text(),
                                                  .error_node = first_identifier};
    }
    if (auto visible = has_visible_declarations(symbol, should_compute_alias_to_make_visible)) return *visible;
    return Printer::SymbolAccessibilityResult{.accessibility = Printer::SymbolAccessibilityNotAccessible,
                                              .error_symbol_name = first_identifier->text(),
                                              .error_node = first_identifier};
}

Printer::SymbolAccessibilityResult* has_visible_declarations(Symbol* symbol,
                                                             bool should_compute_alias_to_make_visible) {
    HashMap<NodeId, Node*> aliases_to_make_visible_set{};
    auto add_visible_alias = [&](Node* declaration, Node* aliasing_statement) {
        if (!should_compute_alias_to_make_visible) return;
        emit_resolver_links.declaration_links.get(declaration)->is_visible = TSTrue;
        if (aliases_to_make_visible_set == nullptr) aliases_to_make_visible_set = make_map<NodeId, Node*>();
        aliases_to_make_visible_set.set(get_node_id(declaration), aliasing_statement);
    };
    for (auto declaration : symbol->declarations()) {
        if (is_identifier(declaration)) continue;
        if (!is_declaration_visible(declaration)) {
            auto any_import_syntax = get_any_import_syntax(declaration);
            if (any_import_syntax && !has_syntactic_modifier(any_import_syntax, ModifierFlagsExport)
                && is_declaration_visible(any_import_syntax->parent)) {
                add_visible_alias(declaration, any_import_syntax);
                continue;
            }
            if (is_variable_declaration(declaration) && is_variable_statement(declaration->parent->parent)
                && !has_syntactic_modifier(declaration->parent->parent, ModifierFlagsExport)
                && is_declaration_visible(declaration->parent->parent->parent)) {
                add_visible_alias(declaration, declaration->parent->parent);
                continue;
            }
            if (is_late_visibility_painted_statement(declaration)
                && !has_syntactic_modifier(declaration, ModifierFlagsExport)
                && is_declaration_visible(declaration->parent)) {
                add_visible_alias(declaration, declaration);
                continue;
            }
            if (is_binding_element(declaration)) {
                if ((symbol->flags() & SymbolFlagsAlias) && is_in_js_file(declaration)
                    && is_variable_declaration(declaration->parent->parent)) {
                    auto statement = declaration->parent->parent->parent->parent;
                    if (is_variable_statement(statement) && !has_syntactic_modifier(statement, ModifierFlagsExport)
                        && is_declaration_visible(statement->parent)) {
                        add_visible_alias(declaration, statement);
                        continue;
                    }
                }
                if (symbol->flags() & SymbolFlagsBlockScopedVariable) {
                    auto root_declaration = walk_up_binding_elements_and_patterns(declaration);
                    if (is_parameter_declaration(root_declaration)) return nullptr;
                    auto variable_statement = root_declaration->parent->parent;
                    if (!is_variable_statement(variable_statement)) return nullptr;
                    if (has_syntactic_modifier(variable_statement, ModifierFlagsExport)) continue;
                    if (!is_declaration_visible(variable_statement->parent)) return nullptr;
                    add_visible_alias(declaration, variable_statement);
                    continue;
                }
            }
            return nullptr;
        }
    }
    return create(Printer::SymbolAccessibilityResult{
        .accessibility = Printer::SymbolAccessibilityAccessible,
        .aliases_to_make_visible = Slices::collect(Maps::values(aliases_to_make_visible_set))});
}

bool requires_adding_implicit_undefined(Node* declaration, Symbol* symbol, Node* enclosing_declaration) {
    if (!is_parse_tree_node(declaration)) return false;
    switch (declaration->kind) {
        case KindPropertyDeclaration: case KindPropertySignature: case KindJSDocPropertyTag: {
            if (!symbol) symbol = get_symbol_of_declaration(declaration);
            auto t = get_type_of_symbol(symbol);
            return (symbol->flags() & SymbolFlagsProperty) && (symbol->flags() & SymbolFlagsOptional)
                && is_optional_declaration(declaration) && reverse_mapped_symbol_links.has(symbol)
                && reverse_mapped_symbol_links.get(symbol)->mapped_type && contains_non_missing_undefined_type(this, t);
        }
        case KindParameter: case KindJSDocParameterTag:
            return requires_adding_implicit_undefined_worker(declaration, enclosing_declaration);
        default: panic(Str("Node cannot possibly require adding undefined"));
    }
}

bool requires_adding_implicit_undefined_worker(Node* parameter, Node* enclosing_declaration) {
    return (is_required_initialized_parameter(parameter, enclosing_declaration)
            || is_optional_uninitialized_parameter_property(parameter))
        && !declared_parameter_type_contains_undefined(parameter);
}

bool declared_parameter_type_contains_undefined(Node* parameter) {
    auto type_node = parameter->type();
    if (!type_node) return false;
    auto t = get_type_from_type_node(type_node);
    return is_error_type(t) || contains_undefined_type(t);
}

bool is_optional_uninitialized_parameter_property(Node* parameter) {
    return strict_null_checks && is_optional_parameter(parameter) && !parameter->initializer()
        && has_syntactic_modifier(parameter, ModifierFlagsParameterPropertyModifier);
}

bool is_required_initialized_parameter(Node* parameter, Node* enclosing_declaration) {
    if (!strict_null_checks || is_optional_parameter(parameter) || !parameter->initializer()) return false;
    if (has_syntactic_modifier(parameter, ModifierFlagsParameterPropertyModifier))
        return enclosing_declaration && is_function_like_declaration(enclosing_declaration);
    return true;
}
