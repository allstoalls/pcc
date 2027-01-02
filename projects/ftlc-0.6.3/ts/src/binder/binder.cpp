// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Binder {
void bind_source_file(SourceFile* file) {
    if (!file->is_bound()) bind_now(file);
}

Str get_symbol_name_for_private_identifier(Symbol* containing_class_symbol, Str description) {
    return internal_symbol_name_prefix + "#" + Strconv::itoa(int(get_symbol_id(containing_class_symbol))) + "@"
        + description;
}

void set_flow_node_referenced(FlowNode* flow) {
    if (!(flow->flags & FlowFlagsReferenced)) flow->flags |= FlowFlagsReferenced;
    else flow->flags |= FlowFlagsShared;
}

static constexpr auto can_be_container = [] {
    Array<bool, 354> r{};
    for (auto k : {
            KindClassExpression, KindClassDeclaration, KindEnumDeclaration, KindObjectLiteralExpression,
            KindTypeLiteral, KindJsxAttributes, KindInterfaceDeclaration, KindModuleDeclaration,
            KindTypeAliasDeclaration, KindJSTypeAliasDeclaration, KindMappedType, KindIndexSignature, KindSourceFile,
            KindGetAccessor, KindSetAccessor, KindMethodDeclaration, KindConstructor, KindFunctionDeclaration,
            KindClassStaticBlockDeclaration, KindMethodSignature, KindCallSignature, KindFunctionType,
            KindConstructSignature, KindConstructorType, KindFunctionExpression, KindArrowFunction, KindModuleBlock,
            KindPropertyDeclaration, KindCatchClause, KindForStatement, KindForInStatement, KindForOfStatement,
            KindCaseBlock, KindBlock})
        r[k] = true;
    return r;
}();

Node* get_parent_of_property_assignment(Node* node) {
    switch (node->kind) {
        case KindBinaryExpression: return node->as_binary_expression()->left->expression();
        case KindCallExpression: return node->arguments()[0];
    }
    panic(Str("Unhandled case in getParentOfPropertyAssignment"));
}

Symbol* get_initializer_symbol(Symbol* symbol) {
    if (!symbol || !symbol->value_declaration()) return nullptr;
    auto declaration = symbol->value_declaration();
    if (is_function_declaration(declaration) || is_in_js_file(declaration) && is_class_declaration(declaration)) {
        return symbol;
    } else if (is_variable_declaration(declaration)
               && ((declaration->parent->flags & NodeFlagsConst) || is_in_js_file(declaration))) {
        auto initializer = declaration->initializer();
        if (is_expando_initializer(declaration, initializer)) return initializer->symbol();
    } else if (is_binary_expression(declaration) && is_in_js_file(declaration)) {
        auto initializer = declaration->as_binary_expression()->right;
        if (is_expando_initializer(declaration, initializer)) return initializer->symbol();
    }
    return nullptr;
}

bool is_use_strict_prologue_directive(SourceFile* source_file, Node* node) {
    auto node_text = Scanner::get_source_text_of_node_from_source_file(source_file, node->expression(), false);
    return node_text == "\"use strict\"" || node_text == "'use strict'";
}

Node* find_use_strict_prologue(SourceFile* source_file, Slice<Node*> statements) {
    for (auto statement : statements) {
        if (is_prologue_directive(statement)) {
            if (is_use_strict_prologue_directive(source_file, statement)) return statement;
        } else {
            return nullptr;
        }
    }
    return nullptr;
}

bool is_eval_or_arguments_identifier(Node* node) {
    if (is_identifier(node)) {
        auto text = node->text();
        return text == "eval" || text == "arguments";
    }
    return false;
}

bool is_logical_assignment_expression(Node* node) {
    return is_logical_or_coalescing_assignment_expression(skip_parentheses(node));
}

void set_flow_node(Node* node, FlowNode* flow_node) {
    if (auto data = node->flow_node_data()) data->flow_node = flow_node;
}

void set_return_flow_node(Node* node, FlowNode* return_flow_node) {
    switch (node->kind) {
        case KindConstructor: node->as_constructor_declaration()->return_flow_node = return_flow_node; break;
        case KindFunctionDeclaration: node->as_function_declaration()->return_flow_node = return_flow_node; break;
        case KindFunctionExpression: node->as_function_expression()->return_flow_node = return_flow_node; break;
        case KindClassStaticBlockDeclaration:
            node->as_class_static_block_declaration()->return_flow_node = return_flow_node;
            break;
    }
}

bool is_generator_function_expression(Node* node) {
    return is_function_expression(node) && node->as_function_expression()->asterisk_token;
}

INLINE void set_value_declaration(Symbol* symbol, Node* node) {
    auto value_declaration = symbol->known_value_declaration();
    if (!value_declaration || is_assignment_declaration(value_declaration) && !is_assignment_declaration(node)
        || value_declaration->kind != node->kind && is_effective_module_declaration(value_declaration)) {
        symbol->set_value_declaration(node);
    }
}

ContainerFlags get_container_flags(Node* node) {
    switch (node->kind) {
        case KindClassExpression: case KindClassDeclaration: case KindEnumDeclaration: case KindObjectLiteralExpression:
        case KindTypeLiteral: case KindJsxAttributes: return ContainerFlagsIsContainer;
        case KindInterfaceDeclaration: return ContainerFlagsIsContainer | ContainerFlagsIsInterface;
        case KindModuleDeclaration: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration: case KindMappedType:
        case KindIndexSignature: return ContainerFlagsIsContainer;
        case KindSourceFile: return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer);
        case KindGetAccessor: case KindSetAccessor: case KindMethodDeclaration:
            if (is_object_literal_or_class_expression_method_or_accessor(node)) {
                return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer) | ContainerFlagsIsFunctionLike
                    | ContainerFlagsIsObjectLiteralOrClassExpressionMethodOrAccessor | ContainerFlagsIsThisContainer;
            }
            [[fallthrough]];
        case KindConstructor: case KindFunctionDeclaration: case KindClassStaticBlockDeclaration:
            return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer) | ContainerFlagsIsFunctionLike
                | ContainerFlagsIsThisContainer;
        case KindMethodSignature: case KindCallSignature: case KindFunctionType: case KindConstructSignature:
        case KindConstructorType:
            return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer) | ContainerFlagsIsFunctionLike
                | ContainerFlagsPropagatesThisKeyword;
        case KindFunctionExpression:
            return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer) | ContainerFlagsIsFunctionLike
                | ContainerFlagsIsFunctionExpression | ContainerFlagsIsThisContainer;
        case KindArrowFunction:
            return (ContainerFlagsIsContainer | ContainerFlagsIsControlFlowContainer) | ContainerFlagsIsFunctionLike
                | ContainerFlagsIsFunctionExpression | ContainerFlagsPropagatesThisKeyword;
        case KindModuleBlock: return ContainerFlagsIsControlFlowContainer;
        case KindPropertyDeclaration:
            if (node->initializer()) return ContainerFlagsIsControlFlowContainer | ContainerFlagsIsThisContainer;
            else return ContainerFlagsNone;
        case KindCatchClause: case KindForStatement: case KindForInStatement: case KindForOfStatement:
        case KindCaseBlock: return ContainerFlagsIsBlockScopedContainer;
        case KindBlock:
            if (is_function_like(node->parent) || is_class_static_block_declaration(node->parent))
                return ContainerFlagsNone;
            else return ContainerFlagsIsBlockScopedContainer;
    }
    return ContainerFlagsNone;
}

bool is_narrowing_expression(Node* expr) {
    switch (expr->kind) {
        case KindIdentifier: case KindThisKeyword: return true;
        case KindPropertyAccessExpression: case KindElementAccessExpression: return contains_narrowable_reference(expr);
        case KindCallExpression: return has_narrowable_argument(expr);
        case KindParenthesizedExpression: case KindNonNullExpression:
        case KindTypeOfExpression: return is_narrowing_expression(expr->expression());
        case KindBinaryExpression: return is_narrowing_binary_expression(expr->as_binary_expression());
        case KindPrefixUnaryExpression:
            return expr->as_prefix_unary_expression()->operator_ == KindExclamationToken
                && is_narrowing_expression(expr->as_prefix_unary_expression()->operand);
    }
    return false;
}

bool contains_narrowable_reference(Node* expr) {
    if (is_narrowable_reference(expr)) return true;
    if (expr->flags & NodeFlagsOptionalChain) {
        if (is_any<KindPropertyAccessExpression, KindElementAccessExpression, KindCallExpression,
                   KindNonNullExpression>(expr->kind))
            return contains_narrowable_reference(expr->expression());
    }
    return false;
}

bool is_narrowable_reference(Node* node) {
    switch (node->kind) {
        case KindIdentifier: case KindThisKeyword: case KindSuperKeyword: case KindMetaProperty: return true;
        case KindPropertyAccessExpression: case KindParenthesizedExpression:
        case KindNonNullExpression: return is_narrowable_reference(node->expression());
        case KindElementAccessExpression: {
            auto expr = node->as_element_access_expression();
            return is_string_or_numeric_literal_like(expr->argument_expression)
                || is_entity_name_expression(expr->argument_expression) && is_narrowable_reference(expr->expression);
        }
        case KindBinaryExpression: {
            auto expr = node->as_binary_expression();
            return expr->operator_token->kind == KindCommaToken && is_narrowable_reference(expr->right)
                || is_assignment_operator(expr->operator_token->kind) && is_left_hand_side_expression(expr->left);
        }
    }
    return false;
}

bool has_narrowable_argument(Node* expr) {
    auto call = expr->as_call_expression();
    for (auto argument : call->arguments->nodes)
        if (contains_narrowable_reference(argument)) return true;
    if (is_property_access_expression(call->expression)) {
        if (contains_narrowable_reference(call->expression->expression())) return true;
    }
    return false;
}

bool is_narrowing_binary_expression(BinaryExpression* expr) {
    switch (expr->operator_token->kind) {
        case KindEqualsToken: case KindBarBarEqualsToken: case KindAmpersandAmpersandEqualsToken:
        case KindQuestionQuestionEqualsToken: return contains_narrowable_reference(expr->left);
        case KindEqualsEqualsToken: case KindExclamationEqualsToken: case KindEqualsEqualsEqualsToken:
        case KindExclamationEqualsEqualsToken: {
            auto left = skip_parentheses(expr->left);
            auto right = skip_parentheses(expr->right);
            return is_narrowable_operand(left) || is_narrowable_operand(right)
                || is_narrowing_type_of_operands(right, left) || is_narrowing_type_of_operands(left, right)
                || (is_boolean_literal(right) && is_narrowing_expression(left)
                    || is_boolean_literal(left) && is_narrowing_expression(right));
        }
        case KindInstanceOfKeyword: return is_narrowable_operand(expr->left);
        case KindInKeyword: return is_narrowing_expression(expr->right);
        case KindCommaToken: return is_narrowing_expression(expr->right);
    }
    return false;
}

bool is_narrowable_operand(Node* expr) {
    switch (expr->kind) {
        case KindParenthesizedExpression: return is_narrowable_operand(expr->expression());
        case KindBinaryExpression: {
            auto binary = expr->as_binary_expression();
            switch (binary->operator_token->kind) {
                case KindEqualsToken: return is_narrowable_operand(binary->left);
                case KindCommaToken: return is_narrowable_operand(binary->right);
            }
            break;
        }
    }
    return contains_narrowable_reference(expr);
}

bool is_narrowing_type_of_operands(Node* expr1, Node* expr2) {
    return is_type_of_expression(expr1) && is_narrowable_operand(expr1->expression()) && is_string_literal_like(expr2);
}

INLINE SymbolFlags get_optional_symbol_flag_for_node(Node* node) {
    auto postfix_token = node->postfix_token();
    return postfix_token && postfix_token->kind == KindQuestionToken ? SymbolFlagsOptional : SymbolFlagsNone;
}

bool is_statement_condition(Node* node) {
    switch (node->parent->kind) {
        case KindIfStatement: case KindWhileStatement: case KindDoStatement: return node->parent->expression() == node;
        case KindForStatement: return node->parent->as_for_statement()->condition == node;
        case KindConditionalExpression: return node->parent->as_conditional_expression()->condition == node;
    }
    return false;
}

bool is_top_level_logical_expression(Node* node) {
    while (is_parenthesized_expression(node->parent)
           || is_prefix_unary_expression(node->parent)
               && node->parent->as_prefix_unary_expression()->operator_ == KindExclamationToken) {
        node = node->parent;
    }
    return !is_statement_condition(node) && !is_logical_expression(node->parent)
        && !(is_optional_chain(node->parent) && node->parent->expression() == node);
}

bool is_assignment_declaration(Node* decl) {
    return is_binary_expression(decl) || is_access_expression(decl) || is_identifier(decl) || is_call_expression(decl);
}

bool is_effective_module_declaration(Node* node) { return is_module_declaration(node) || is_identifier(node); }
Binder* get_binder();

struct Binder {
    SourceFile* file{};
    FlowNode* unreachable_flow{};
    Node* container{};
    Node* this_container{};
    Node* block_scope_container{};
    FlowNode* current_flow{};
    FlowNode* current_break_target{};
    FlowNode* current_continue_target{};
    FlowNode* current_return_target{};
    FlowNode* current_true_target{};
    FlowNode* current_false_target{};
    FlowNode* current_nullish_target{};
    FlowNode* current_falsy_target{};
    FlowNode* current_exception_target{};
    FlowNode* pre_switch_case_flow{};
    ActiveLabel* active_label_list{};
    NodeFlags emit_flags{};
    bool seen_this_keyword{};
    bool has_explicit_return{};
    bool has_flow_effects{};
    Slice<FlowNode*> assignments{};
    bool in_assignment_pattern{};
    bool seen_parse_error{};
    int symbol_count{};
    Collections::Set<Symbol*> not_const_enum_only_modules{};
    Arena<SymbolWithData> symbol_with_data_arena{};
    SymbolExtraArena symbol_extra_arena{};
    Arena<FlowNode> flow_node_arena{};
    Arena<FlowList> flow_list_arena{};
    HashMap<FlowNode*, LongFlowList*> long_lists{};
    Slice<ExpandoAssignmentInfo> expando_assignments{};
    bool seen_commonjs_module_indicator{};
    Symbol* new_symbol(SymbolFlags flags, Str name) {
        ++symbol_count;
        auto result = symbol_with_data_arena.create()->initialize();
        result->set_flags(flags);
        result->set_name(name);
        return result;
    }

    Symbol* declare_symbol(SymbolMap* symbol_table, Symbol* parent, Node* node, SymbolFlags includes,
                           SymbolFlags excludes) {
        return declare_symbol_ex(symbol_table, parent, node, includes, excludes, false, false);
    }

    Symbol* declare_export(Node* container, Node* node, SymbolFlags includes, SymbolFlags excludes) {
        auto symbol = container->symbol();
        return declare_symbol(get_exports(symbol, &symbol_extra_arena), symbol, node, includes, excludes);
    }

    Symbol* declare_local(Node* container, Node* node, SymbolFlags includes, SymbolFlags excludes) {
        return declare_symbol(get_locals(container), nullptr, node, includes, excludes);
    }

    Symbol* declare_symbol_ex(SymbolMap* symbol_table, Symbol* parent, Node* node, SymbolFlags includes,
                              SymbolFlags excludes, bool is_replaceable_by_method, bool is_computed_name) {
        auto is_default_export = has_syntactic_modifier(node, ModifierFlagsDefault)
            || is_export_specifier(node) && module_export_name_is_default(node->as_export_specifier()->name());
        Str name{};
        if (is_computed_name) name = internal_symbol_name_computed;
        else if (is_default_export && parent) name = internal_symbol_name_default;
        else name = get_declaration_name(node);
        Symbol* symbol{};
        if (name == internal_symbol_name_missing) {
            symbol = new_symbol(SymbolFlagsNone, internal_symbol_name_missing);
        } else {
            symbol = symbol_table->get(name);
            if (!symbol) {
                symbol = new_symbol(SymbolFlagsNone, name);
                symbol_table->add(name, symbol);
                if (is_replaceable_by_method) symbol->set_flags(symbol->flags() | SymbolFlagsReplaceableByMethod);
            } else if (is_replaceable_by_method && !(symbol->flags() & SymbolFlagsReplaceableByMethod)) {
                return symbol;
            } else if (symbol->flags() & excludes) {
                if (symbol->flags() & SymbolFlagsReplaceableByMethod) {
                    symbol = new_symbol(SymbolFlagsNone, name);
                    symbol_table->set(name, symbol);
                } else if (!((includes & SymbolFlagsVariable) && (symbol->flags() & SymbolFlagsAssignment)
                             || (includes & SymbolFlagsAssignment) && (symbol->flags() & SymbolFlagsVariable))) {
                    auto message = symbol->flags() & SymbolFlagsBlockScopedVariable
                        ? Cannot_redeclare_block_scoped_variable_0
                        : Duplicate_identifier_0;
                    bool message_needs_name = true;
                    if ((symbol->flags() | includes) & SymbolFlagsEnum) {
                        message = Enum_declarations_can_only_merge_with_namespace_or_other_enum_declarations;
                        message_needs_name = false;
                    }
                    auto multiple_default_exports = len(symbol->declarations()) != 0
                        && (is_default_export
                            || is_export_assignment(node) && !node->as_export_assignment()->is_export_equals);
                    if (multiple_default_exports) {
                        message = A_module_cannot_have_multiple_default_exports;
                        message_needs_name = false;
                    }
                    auto redeclared = [&](Node* at, Node* declaration) {
                        return message_needs_name
                            ? create_diagnostic_for_node(at, message, Args(get_display_name(declaration)))
                            : create_diagnostic_for_node(at, message, nullptr);
                    };
                    Node* declaration_name = or_else(get_name_of_declaration(node), node);
                    auto diag = redeclared(declaration_name, node);
                    if (is_type_alias_declaration(node) && node_is_missing(node->type())
                        && has_syntactic_modifier(node, ModifierFlagsExport)
                        && (symbol->flags() & ((SymbolFlagsAlias | SymbolFlagsType) | SymbolFlagsNamespace))) {
                        diag->add_related_info(create_diagnostic_for_node(
                            node, Did_you_mean_0,
                            Args(Str("export type { ") + node->as_type_alias_declaration()->name()->text() + " }")));
                    }
                    for (auto [index, declaration] : enumerate(symbol->declarations())) {
                        Node* decl = or_else(get_name_of_declaration(declaration), declaration);
                        auto d = redeclared(decl, declaration);
                        if (multiple_default_exports) {
                            d->add_related_info(create_diagnostic_for_node(
                                declaration_name, index == 0 ? Another_export_default_is_here : X_and_here, nullptr));
                        }
                        add_diagnostic(d);
                        if (multiple_default_exports)
                            diag->add_related_info(
                                create_diagnostic_for_node(decl, The_first_export_default_is_here, nullptr));
                    }
                    add_diagnostic(diag);
                    if ((symbol->flags() & SymbolFlagsAccessor)
                        && (symbol->flags() & SymbolFlagsAccessor) != (includes & SymbolFlagsAccessor)) {
                        symbol->set_flags(symbol->flags() | SymbolFlagsAccessor);
                    }
                    symbol = new_symbol(SymbolFlagsNone, name);
                }
            }
        }
        add_declaration_to_symbol(symbol, node, includes);
        if (!symbol->parent()) symbol->set_parent(parent);
        else if (symbol->parent() != parent) panic(Str("Existing symbol parent should match new one"));
        return symbol;
    }

    Str get_declaration_name(Node* node) {
        if (is_export_assignment(node))
            return node->as_export_assignment()->is_export_equals ? internal_symbol_name_export_equals
                                                                  : internal_symbol_name_default;
        if (auto name = get_name_of_declaration(node)) {
            if (is_ambient_module(node)) {
                auto module_name = name->text();
                if (is_global_scope_augmentation(node)) return internal_symbol_name_global;
                if (auto pattern = try_parse_pattern(module_name); pattern.is_valid() && pattern.star_index >= 0) {
                    if (auto attributes = node->as_module_declaration()->attributes; attributes) {
                        return internal_symbol_name_prefix + "\"" + module_name + "\"pattern@"
                            + Strconv::format_uint(u64(get_node_id(attributes)), 10);
                    }
                }
                return Str("\"") + module_name + "\"";
            }
            if (is_private_identifier(name)) {
                auto containing_class = get_containing_class(node);
                if (!containing_class) return internal_symbol_name_missing;
                return get_symbol_name_for_private_identifier(containing_class->symbol(), name->text());
            }
            if (is_property_name_literal(name) || is_jsx_namespaced_name(name)) return name->text();
            if (is_computed_property_name(name)) {
                auto name_expression = name->expression();
                if (is_string_or_numeric_literal_like(name_expression)) return name_expression->text();
                if (is_signed_numeric_literal(name_expression)) {
                    auto unary_expression = name_expression->as_prefix_unary_expression();
                    return Scanner::token_to_string(unary_expression->operator_) + unary_expression->operand->text();
                }
                panic(Str("Only computed properties with literal names have declaration names"));
            }
            return internal_symbol_name_missing;
        }
        switch (node->kind) {
            case KindConstructor: return internal_symbol_name_constructor;
            case KindFunctionType: case KindCallSignature: return internal_symbol_name_call;
            case KindConstructorType: case KindConstructSignature: return internal_symbol_name_new;
            case KindIndexSignature: return internal_symbol_name_index;
            case KindExportDeclaration: return internal_symbol_name_export_star;
            case KindSourceFile: case KindBinaryExpression: return internal_symbol_name_export_equals;
        }
        return internal_symbol_name_missing;
    }

    Str get_display_name(Node* node) {
        if (auto name_node = node->name()) return Scanner::declaration_name_to_string(name_node);
        if (auto name = get_declaration_name(node); name != internal_symbol_name_missing) return name;
        return "(Missing)";
    }

    Symbol* declare_module_member(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        auto container = this->container;
        auto has_export_modifier =
            (get_combined_modifier_flags(node) & ModifierFlagsExport) || is_implicitly_exported_jsdoc_declaration(node);
        if (symbol_flags & SymbolFlagsAlias) {
            if (node->kind == KindExportSpecifier || node->kind == KindImportEqualsDeclaration && has_export_modifier)
                return declare_export(container, node, symbol_flags, symbol_excludes);
            return declare_local(container, node, symbol_flags, symbol_excludes);
        }
        if (!is_ambient_module(node) && (has_export_modifier || (container->flags & NodeFlagsExportContext))) {
            if (!is_locals_container(container)
                || has_syntactic_modifier(node, ModifierFlagsDefault)
                    && get_declaration_name(node) == internal_symbol_name_missing) {
                return declare_export(container, node, symbol_flags, symbol_excludes);
            }
            SymbolFlags export_kind = SymbolFlagsNone;
            if (symbol_flags & SymbolFlagsValue) export_kind = SymbolFlagsExportValue;
            auto local = declare_local(container, node, export_kind, symbol_excludes);
            local->set_export_symbol(declare_export(container, node, symbol_flags, symbol_excludes),
                                     &symbol_extra_arena);
            node->exportable_data()->local_symbol = local;
            return local;
        }
        return declare_local(container, node, symbol_flags, symbol_excludes);
    }

    Symbol* declare_class_member(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        if (is_static(node)) return declare_export(container, node, symbol_flags, symbol_excludes);
        return declare_symbol(get_members(container->symbol(), &symbol_extra_arena), container->symbol(), node,
                              symbol_flags, symbol_excludes);
    }

    Symbol* declare_source_file_member(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        if (is_external_module(file)) return declare_module_member(node, symbol_flags, symbol_excludes);
        return declare_local(file->as_node(), node, symbol_flags, symbol_excludes);
    }

    Symbol* declare_symbol_and_add_to_symbol_table(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        switch (container->kind) {
            case KindModuleDeclaration: return declare_module_member(node, symbol_flags, symbol_excludes);
            case KindSourceFile: return declare_source_file_member(node, symbol_flags, symbol_excludes);
            case KindClassExpression:
            case KindClassDeclaration: return declare_class_member(node, symbol_flags, symbol_excludes);
            case KindEnumDeclaration: {
                return declare_export(container, node, symbol_flags, symbol_excludes);
            }
            case KindTypeLiteral: case KindObjectLiteralExpression: case KindInterfaceDeclaration:
            case KindJsxAttributes: {
                return declare_symbol(get_members(container->symbol(), &symbol_extra_arena), container->symbol(), node,
                                      symbol_flags, symbol_excludes);
            }
            case KindFunctionType: case KindConstructorType: case KindCallSignature: case KindConstructSignature:
            case KindIndexSignature: case KindMethodDeclaration: case KindMethodSignature: case KindConstructor:
            case KindGetAccessor: case KindSetAccessor: case KindFunctionDeclaration: case KindFunctionExpression:
            case KindArrowFunction: case KindClassStaticBlockDeclaration: case KindTypeAliasDeclaration:
            case KindJSTypeAliasDeclaration:
            case KindMappedType: return declare_local(container, node, symbol_flags, symbol_excludes);
        }
        panic(Str("Unhandled case in declareSymbolAndAddToSymbolTable"));
    }

    FlowNode* new_flow_node(FlowFlags flags) {
        auto result = flow_node_arena.create();
        result->flags = flags;
        return result;
    }

    FlowNode* new_flow_node_ex(FlowFlags flags, Node* node, FlowNode* antecedent) {
        auto result = new_flow_node(flags);
        result->node = node;
        result->antecedent = antecedent;
        return result;
    }

    FlowNode* create_loop_label() { return new_flow_node(FlowFlagsLoopLabel); }

    FlowNode* create_branch_label() { return new_flow_node(FlowFlagsBranchLabel); }

    FlowNode* create_reduce_label(FlowNode* target, FlowList* antecedents, FlowNode* antecedent) {
        return new_flow_node_ex(FlowFlagsReduceLabel, new_flow_reduce_label_data(target, antecedents), antecedent);
    }

    FlowNode* create_flow_condition(FlowFlags flags, FlowNode* antecedent, Node* expression) {
        if (antecedent->flags & FlowFlagsUnreachable) return antecedent;
        if (!expression) {
            if (flags & FlowFlagsTrueCondition) return antecedent;
            return unreachable_flow;
        }
        if (flags & FlowFlagsNonNullish) {
            auto kind = skip_parentheses(expression)->kind;
            if (kind == KindTrueKeyword || kind == KindNullKeyword) return unreachable_flow;
        }
        if ((expression->kind == KindTrueKeyword && (flags & FlowFlagsFalseCondition)
             || expression->kind == KindFalseKeyword && (flags & FlowFlagsTrueCondition))
            && !is_expression_of_optional_chain_root(expression) && !is_nullish_coalesce(expression->parent)) {
            return unreachable_flow;
        }
        if (!is_narrowing_expression(expression)) return antecedent;
        set_flow_node_referenced(antecedent);
        return new_flow_node_ex(flags, expression, antecedent);
    }

    FlowNode* create_flow_mutation(FlowFlags flags, FlowNode* antecedent, Node* node) {
        set_flow_node_referenced(antecedent);
        has_flow_effects = true;
        auto result = new_flow_node_ex(flags, node, antecedent);
        if (current_exception_target) add_antecedent(current_exception_target, result);
        if (flags == FlowFlagsAssignment) {
            result->names = assigned_name(node, true);
            result->own = assigned_name(node, false);
            result->skip = antecedent;
            assignments.push(result);
        }
        return result;
    }

    bool is_declared_before(Node* target) {
        while (is_parenthesized_expression(target) || is_non_null_expression(target) || is_access_expression(target))
            target = target->expression();
        if (!is_identifier(target)) return true;
        auto symbol = lookup_name(target->as_identifier()->text, target);
        if (!symbol || (symbol->flags() & (SymbolFlagsClassMember | SymbolFlagsAlias))) return false;
        return !symbol->value_declaration() || symbol->value_declaration()->end() <= target->pos();
    }

    void link_assignments() {
        auto length = [](FlowNode* n) { return n->flags & FlowFlagsAssignment ? n->run : 0; };
        for (auto node : assignments) {
            if (!is_declared_before(node->node)) {
                if (node->own == node->names) node->own = ~u64(0);
                node->names = ~u64(0);
            }
            auto antecedent = node->antecedent.get();
            node->run = length(antecedent) + 1;
            if (!(antecedent->flags & FlowFlagsAssignment)) continue;
            auto next = antecedent->skip.get();
            if ((next->flags & FlowFlagsAssignment) && !((antecedent->flags | next->flags) & FlowFlagsShared)
                && antecedent->run - next->run == next->run - length(next->skip)) {
                node->names |= antecedent->names | next->names;
                node->skip = next->skip;
            }
        }
    }

    FlowNode* create_flow_switch_clause(FlowNode* antecedent, Node* switch_statement, int clause_start,
                                        int clause_end) {
        set_flow_node_referenced(antecedent);
        return new_flow_node_ex(FlowFlagsSwitchClause,
                                new_flow_switch_clause_data(switch_statement, clause_start, clause_end), antecedent);
    }

    FlowNode* create_flow_call(FlowNode* antecedent, Node* node) {
        set_flow_node_referenced(antecedent);
        has_flow_effects = true;
        return new_flow_node_ex(FlowFlagsCall, node, antecedent);
    }

    FlowList* new_flow_list(FlowNode* head, FlowList* tail) {
        auto result = flow_list_arena.create();
        result->flow = head;
        result->next = tail;
        return result;
    }

    FlowList* combine_flow_lists(FlowList* head, FlowList* tail) {
        if (!head) return tail;
        return new_flow_list(head->flow, combine_flow_lists(head->next, tail));
    }

    void add_antecedent(FlowNode* label, FlowNode* antecedent) {
        if (antecedent->flags & FlowFlagsUnreachable) return;
        FlowList* last{};
        int length = 0;
        for (auto list = label->antecedents; list; list = list->next) {
            if (list->flow == antecedent) return;
            last = list;
            if (++length < 32) continue;
            auto& known = long_lists.ref(label);
            if (!known || known->first != label->antecedents) {
                known = create<LongFlowList>();
                known->first = label->antecedents;
                for (auto item = known->first; item; item = item->next) known->flows.add(item->flow), last = item;
            } else {
                for (last = known->last; last->next; last = last->next) known->flows.add(last->next->flow);
            }
            if (!known->flows.add_if_absent(antecedent)) return;
            known->last = last->next = new_flow_list(antecedent, nullptr);
            set_flow_node_referenced(antecedent);
            return;
        }
        if (!last) label->antecedents = new_flow_list(antecedent, nullptr);
        else last->next = new_flow_list(antecedent, nullptr);
        set_flow_node_referenced(antecedent);
    }

    FlowNode* finish_flow_label(FlowNode* label) {
        if (!label->antecedents) return unreachable_flow;
        if (!label->antecedents->next) return label->antecedents->flow;
        return label;
    }

    INLINE bool bind(Node* node) {
        if (!node) return false;
        if (node->kind != KindIdentifier) {
            auto is_plain_token = node->kind <= KindLastToken && node->kind != KindPrivateIdentifier
                && node->kind != KindThisKeyword && node->kind != KindSuperKeyword;
            return is_plain_token && !(node->flags & NodeFlagsThisNodeHasError) ? false : bind_other(node);
        }
        node->as_identifier()->flow_node = current_flow;
        if (!(node->flags & (NodeFlagsAmbient | NodeFlagsPlainName))) check_contextual_identifier(node);
        if (UNLIKELY((node->flags & NodeFlagsThisNodeHasError) != NodeFlags(0))) {
            node->flags |= NodeFlagsThisNodeOrAnySubNodesHasError;
            seen_parse_error = true;
        }
        return false;
    }

    bool bind_other(Node* node) {
        switch (node->kind) {
            case KindThisKeyword: case KindSuperKeyword:
                if (node->kind == KindThisKeyword) seen_this_keyword = true;
                node->as_keyword_expression()->flow_node = current_flow;
                break;
            case KindQualifiedName:
                if (current_flow && is_part_of_type_query(node)) node->as_qualified_name()->flow_node = current_flow;
                break;
            case KindMetaProperty: node->as_meta_property()->flow_node = current_flow; break;
            case KindPrivateIdentifier: check_private_identifier(node); break;
            case KindPropertyAccessExpression: case KindElementAccessExpression:
                if (current_flow && is_narrowable_reference(node)) set_flow_node(node, current_flow);
                break;
            case KindBinaryExpression:
                switch (get_assignment_declaration_kind(node)) {
                    case JSDeclarationKindModuleExports: bind_module_exports_assignment(node); break;
                    case JSDeclarationKindExportsProperty: bind_exports_or_object_define_property(node); break;
                    case JSDeclarationKindProperty: bind_expando_property_assignment(node); break;
                    case JSDeclarationKindThisProperty: bind_this_property_assignment(node); break;
                }
                check_strict_mode_binary_expression(node);
                break;
            case KindCatchClause: check_strict_mode_catch_clause(node); break;
            case KindDeleteExpression: check_strict_mode_delete_expression(node); break;
            case KindPostfixUnaryExpression: check_strict_mode_postfix_unary_expression(node); break;
            case KindPrefixUnaryExpression: check_strict_mode_prefix_unary_expression(node); break;
            case KindForInStatement: case KindForOfStatement:
                if (!is_variable_declaration_list(node->initializer())) file->assignments.push(node);
                break;
            case KindWithStatement: check_strict_mode_with_statement(node); break;
            case KindLabeledStatement: check_strict_mode_labeled_statement(node); break;
            case KindThisType: seen_this_keyword = true; break;
            case KindTypeParameter: bind_type_parameter(node); break;
            case KindParameter: bind_parameter(node); break;
            case KindVariableDeclaration: bind_variable_declaration_or_binding_element(node); break;
            case KindBindingElement:
                node->as_binding_element()->flow_node = current_flow;
                bind_variable_declaration_or_binding_element(node);
                break;
            case KindPropertyDeclaration: case KindPropertySignature: bind_property_worker(node); break;
            case KindPropertyAssignment: case KindShorthandPropertyAssignment:
                bind_property_or_method_or_accessor(node, SymbolFlagsProperty, SymbolFlagsPropertyExcludes);
                break;
            case KindEnumMember:
                bind_property_or_method_or_accessor(node, SymbolFlagsEnumMember, SymbolFlagsEnumMemberExcludes);
                break;
            case KindCallSignature: case KindConstructSignature: case KindIndexSignature:
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsSignature, SymbolFlagsNone);
                break;
            case KindMethodDeclaration: case KindMethodSignature:
                bind_property_or_method_or_accessor(
                    node, SymbolFlagsMethod | get_optional_symbol_flag_for_node(node),
                    is_object_literal_method(node) ? SymbolFlagsValue : SymbolFlagsMethodExcludes);
                break;
            case KindFunctionDeclaration: bind_function_declaration(node); break;
            case KindConstructor:
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsConstructor, SymbolFlagsNone);
                break;
            case KindGetAccessor:
                bind_property_or_method_or_accessor(node, SymbolFlagsGetAccessor, SymbolFlagsGetAccessorExcludes);
                break;
            case KindSetAccessor:
                bind_property_or_method_or_accessor(node, SymbolFlagsSetAccessor, SymbolFlagsSetAccessorExcludes);
                break;
            case KindFunctionType: case KindConstructorType: bind_function_or_constructor_type(node); break;
            case KindTypeLiteral: case KindMappedType:
                bind_anonymous_declaration(node, SymbolFlagsTypeLiteral, internal_symbol_name_type);
                break;
            case KindObjectLiteralExpression:
                bind_anonymous_declaration(node, SymbolFlagsObjectLiteral, internal_symbol_name_object);
                break;
            case KindFunctionExpression: case KindArrowFunction: bind_function_expression(node); break;
            case KindClassExpression: case KindClassDeclaration: bind_class_like_declaration(node); break;
            case KindInterfaceDeclaration:
                bind_block_scoped_declaration(node, SymbolFlagsInterface, SymbolFlagsInterfaceExcludes);
                break;
            case KindCallExpression:
                switch (get_assignment_declaration_kind(node)) {
                    case JSDeclarationKindObjectDefinePropertyValue: bind_expando_property_assignment(node); break;
                    case JSDeclarationKindObjectDefinePropertyExports:
                        bind_exports_or_object_define_property(node);
                        break;
                }
                if (is_in_js_file(node)) bind_call_expression(node);
                break;
            case KindTypeAliasDeclaration:
                bind_block_scoped_declaration(node, SymbolFlagsTypeAlias, SymbolFlagsTypeAliasExcludes);
                break;
            case KindJSTypeAliasDeclaration:
                if (!is_source_file(block_scope_container))
                    bind_block_scoped_declaration(node, SymbolFlagsTypeAlias, SymbolFlagsTypeAliasExcludes);
                break;
            case KindEnumDeclaration: bind_enum_declaration(node); break;
            case KindModuleDeclaration: bind_module_declaration(node); break;
            case KindImportEqualsDeclaration: case KindNamespaceImport: case KindImportSpecifier:
            case KindExportSpecifier:
                if (node->kind == KindExportSpecifier && !file->is_declaration_file)
                    file->exports.push(node), file->assignments.push(node);
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsAlias, SymbolFlagsAliasExcludes);
                break;
            case KindNamespaceExportDeclaration: bind_namespace_export_declaration(node); break;
            case KindImportClause: bind_import_clause(node); break;
            case KindExportDeclaration: bind_export_declaration(node); break;
            case KindExportAssignment:
                if (!file->is_declaration_file) file->exports.push(node);
                bind_export_assignment(node);
                break;
            case KindSourceFile: bind_source_file_if_external_module(); break;
            case KindJsxAttributes:
                bind_anonymous_declaration(node, SymbolFlagsObjectLiteral, internal_symbol_name_jsx_attributes);
                break;
            case KindJsxAttribute:
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsProperty, SymbolFlagsPropertyExcludes);
                break;
        }
        if (node->flags & NodeFlagsLazy) return false;
        return bind_inside(node);
    }

    bool bind_inside(Node* node) {
        auto this_node_or_any_subnodes_has_error = (node->flags & NodeFlagsThisNodeHasError) != NodeFlags(0);
        if (node->kind > KindLastToken) {
            auto save_seen_parse_error = seen_parse_error;
            seen_parse_error = false;
            auto container_flags = can_be_container[node->kind] ? get_container_flags(node) : ContainerFlagsNone;
            if (container_flags == ContainerFlagsNone) bind_children(node);
            else bind_container(node, container_flags);
            if (seen_parse_error) this_node_or_any_subnodes_has_error = true;
            seen_parse_error = save_seen_parse_error;
        }
        if (this_node_or_any_subnodes_has_error) {
            node->flags |= NodeFlagsThisNodeOrAnySubNodesHasError;
            seen_parse_error = true;
        }
        return false;
    }

    void bind_property_worker(Node* node) {
        auto is_auto_accessor = is_auto_accessor_property_declaration(node);
        auto includes = is_auto_accessor ? SymbolFlagsAccessor : SymbolFlagsProperty;
        auto excludes = is_auto_accessor ? SymbolFlagsAccessorExcludes : SymbolFlagsPropertyExcludes;
        bind_property_or_method_or_accessor(node, includes | get_optional_symbol_flag_for_node(node), excludes);
    }

    void bind_source_file_if_external_module() {
        set_export_context_flag(file->as_node());
        if (is_external_or_commonjs_module()) {
            bind_source_file_as_external_module();
        } else if (is_json_source_file(file)) {
            bind_source_file_as_external_module();
            auto original_symbol = file->DeclarationBase::symbol;
            declare_symbol(get_exports(file->DeclarationBase::symbol, &symbol_extra_arena),
                           file->DeclarationBase::symbol, file->as_node(), SymbolFlagsProperty, SymbolFlagsAll);
            file->DeclarationBase::symbol = original_symbol;
        }
    }

    void bind_source_file_as_external_module() {
        bind_anonymous_declaration(file->as_node(), SymbolFlagsValueModule,
                                   Str("\"") + file->file_name().remove_file_extension().as_string() + "\"");
    }

    void bind_module_declaration(Node* node) {
        set_export_context_flag(node);
        if (is_ambient_module(node)) {
            if (has_syntactic_modifier(node, ModifierFlagsExport)) {
                error_on_first_token(
                    node,
                    X_export_modifier_cannot_be_applied_to_ambient_modules_and_module_augmentations_since_they_are_always_visible,
                    nullptr);
            }
            if (is_module_augmentation_external(node)) {
                declare_module_symbol(node);
            } else {
                auto name = node->as_module_declaration()->name();
                auto symbol = declare_symbol_and_add_to_symbol_table(node, SymbolFlagsValueModule,
                                                                     SymbolFlagsValueModuleExcludes);
                if (is_string_literal(name)) {
                    auto attributes = node->as_module_declaration()->attributes;
                    if (auto pattern = try_parse_pattern(name->text()); !pattern.is_valid()) {
                        error_on_first_token(name, Pattern_0_can_have_at_most_one_Asterisk_character,
                                             Args(name->text()));
                    } else if (pattern.star_index >= 0) {
                        file->pattern_ambient_modules.push(
                            create(PatternAmbientModule{.pattern = pattern, .symbol = symbol}));
                    } else if (attributes) {
                        error_on_node(
                            name,
                            An_ambient_module_declaration_with_import_attributes_must_use_a_pattern_name_with_an_Asterisk_character,
                            nullptr);
                    }
                }
            }
        } else if (auto state = declare_module_symbol(node); state != ModuleInstanceStateNonInstantiated) {
            auto symbol = node->symbol();
            auto const_enum_only_module =
                !(symbol->flags() & ((SymbolFlagsFunction | SymbolFlagsClass) | SymbolFlagsRegularEnum))
                && state == ModuleInstanceStateConstEnumOnly && !not_const_enum_only_modules.has(symbol);
            if (const_enum_only_module) {
                symbol->set_flags(symbol->flags() | SymbolFlagsConstEnumOnlyModule);
            } else {
                symbol->set_flags(symbol->flags() & ~SymbolFlagsConstEnumOnlyModule);
                not_const_enum_only_modules.add(symbol);
            }
        }
    }

    ModuleInstanceState declare_module_symbol(Node* node) {
        auto state = get_module_instance_state(node);
        auto instantiated = state != ModuleInstanceStateNonInstantiated;
        declare_symbol_and_add_to_symbol_table(
            node, instantiated ? SymbolFlagsValueModule : SymbolFlagsNamespaceModule,
            instantiated ? SymbolFlagsValueModuleExcludes : SymbolFlagsNamespaceModuleExcludes);
        return state;
    }

    void bind_namespace_export_declaration(Node* node) {
        if (node->modifiers()) error_on_node(node, Modifiers_cannot_appear_here, nullptr);
        if (!is_source_file(node->parent)) {
            error_on_node(node, Global_module_exports_may_only_appear_at_top_level, nullptr);
        } else if (!is_external_module(node->parent->as_source_file())) {
            error_on_node(node, Global_module_exports_may_only_appear_in_module_files, nullptr);
        } else if (!node->parent->as_source_file()->is_declaration_file) {
            error_on_node(node, Global_module_exports_may_only_appear_in_declaration_files, nullptr);
        } else {
            declare_symbol(get_symbol_table(&file->global_exports), file->DeclarationBase::symbol, node,
                           SymbolFlagsAlias, SymbolFlagsAliasExcludes);
        }
    }

    void bind_import_clause(Node* node) {
        if (node->as_import_clause()->name())
            declare_symbol_and_add_to_symbol_table(node, SymbolFlagsAlias, SymbolFlagsAliasExcludes);
    }

    void bind_export_declaration(Node* node) {
        auto decl = node->as_export_declaration();
        if (!container->symbol()) bind_anonymous_declaration(node, SymbolFlagsExportStar, get_declaration_name(node));
        else if (!decl->export_clause) declare_export(container, node, SymbolFlagsExportStar, SymbolFlagsNone);
        else if (is_namespace_export(decl->export_clause))
            declare_export(container, decl->export_clause, SymbolFlagsAlias, SymbolFlagsAliasExcludes);
    }

    void bind_export_assignment(Node* node) {
        auto container = this->container;
        if (!container->symbol() && is_export_assignment(node)) {
            bind_anonymous_declaration(node, SymbolFlagsValue, get_declaration_name(node));
        } else {
            auto flags = expression_is_alias(node->expression()) ? SymbolFlagsAlias : SymbolFlagsProperty;
            auto symbol = declare_export(container, node, flags, SymbolFlagsAll);
            if (node->as_export_assignment()->is_export_equals) set_value_declaration(symbol, node);
        }
    }

    void set_export_context_flag(Node* node) {
        if ((node->flags & NodeFlagsAmbient) && !has_export_declarations(node)) node->flags |= NodeFlagsExportContext;
        else node->flags &= ~NodeFlagsExportContext;
    }

    bool has_export_declarations(Node* node) {
        Slice<Node*> statements{};
        switch (node->kind) {
            case KindSourceFile: statements = node->statements(); break;
            case KindModuleDeclaration: {
                auto body = node->body();
                if (body && is_module_block(body)) statements = body->statements();
                break;
            }
        }
        return Core::some(statements, [&](Node* s) { return is_export_declaration(s) || is_export_assignment(s); });
    }

    void note_async_function(Node* node) {
        if (!file->is_declaration_file && !(node->flags & NodeFlagsAmbient) && is_async_function(node))
            emit_flags |= NodeFlagsHasAsyncFunctions;
    }

    void bind_function_expression(Node* node) {
        note_async_function(node);
        set_flow_node(node, current_flow);
        Str binding_name = internal_symbol_name_function;
        if (is_function_expression(node) && node->as_function_expression()->name()) {
            check_strict_mode_function_name(node);
            binding_name = node->as_function_expression()->name()->text();
        }
        bind_anonymous_declaration(node, SymbolFlagsFunction, binding_name);
    }

    void bind_call_expression(Node* node) {
        if (!seen_commonjs_module_indicator && is_require_call(node, false)) set_commonjs_module_indicator(node);
    }

    bool set_commonjs_module_indicator(Node* node) {
        if (!file->commonjs_module_indicator) {
            Debug::assert(file->external_module_indicator && file->external_module_indicator != file->as_node());
            return false;
        }
        if (!seen_commonjs_module_indicator) {
            seen_commonjs_module_indicator = true;
            if (!file->external_module_indicator) bind_source_file_as_external_module();
        }
        return true;
    }

    bool is_external_or_commonjs_module() { return file->external_module_indicator || seen_commonjs_module_indicator; }

    void bind_class_like_declaration(Node* node) {
        auto name = node->name();
        if (!(node->flags & NodeFlagsAmbient)) check_strict_mode_eval_or_arguments(node, name);
        switch (node->kind) {
            case KindClassDeclaration:
                bind_block_scoped_declaration(node, SymbolFlagsClass, SymbolFlagsClassExcludes);
                break;
            case KindClassExpression: {
                Str name_text = name ? name->text() : internal_symbol_name_class;
                bind_anonymous_declaration(node, SymbolFlagsClass, name_text);
                break;
            }
        }
        auto symbol = node->symbol();
        auto prototype_symbol = new_symbol(SymbolFlagsProperty | SymbolFlagsPrototype, "prototype");
        auto exports = get_exports(symbol, &symbol_extra_arena);
        if (auto symbol_export = exports->get(prototype_symbol->name()); symbol_export)
            error_on_node(symbol_export->declarations()[0], Duplicate_identifier_0,
                          Args(symbol_name(prototype_symbol)));
        exports->set(prototype_symbol->name(), prototype_symbol);
        prototype_symbol->set_parent(symbol);
    }

    void bind_property_or_method_or_accessor(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        note_async_function(node);
        if (current_flow && is_object_literal_or_class_expression_method_or_accessor(node))
            set_flow_node(node, current_flow);
        if (has_dynamic_name(node)) bind_anonymous_declaration(node, symbol_flags, internal_symbol_name_computed);
        else declare_symbol_and_add_to_symbol_table(node, symbol_flags, symbol_excludes);
    }

    void bind_function_or_constructor_type(Node* node) {
        auto symbol = new_symbol(SymbolFlagsSignature, get_declaration_name(node));
        add_declaration_to_symbol(symbol, node, SymbolFlagsSignature);
        auto type_literal_symbol = new_symbol(SymbolFlagsTypeLiteral, internal_symbol_name_type);
        add_declaration_to_symbol(type_literal_symbol, node, SymbolFlagsTypeLiteral);
        type_literal_symbol->set_members(new_symbol_table(), &symbol_extra_arena);
        type_literal_symbol->members()->set(symbol->name(), symbol);
    }

    void add_late_bound_assignment_declaration_to_symbol(Node* node, Symbol* symbol) {
        auto exports = get_exports(symbol, &symbol_extra_arena);
        auto assignment_symbol = exports->get(internal_symbol_name_assignment_declaration);
        if (!assignment_symbol) {
            assignment_symbol = new_symbol(SymbolFlagsNone, internal_symbol_name_assignment_declaration);
            exports->set(internal_symbol_name_assignment_declaration, assignment_symbol);
        }
        assignment_symbol->set_declarations(append(assignment_symbol->declarations(), node));
    }

    void bind_module_exports_assignment(Node* node) {
        if (set_commonjs_module_indicator(node)) {
            auto container = file->as_node();
            auto flags =
                expression_is_alias(node->as_binary_expression()->right) ? SymbolFlagsAlias : SymbolFlagsProperty;
            auto symbol = declare_export(container, node, flags, SymbolFlags(0));
            set_value_declaration(symbol, node);
        }
    }

    void bind_expando_property_assignment(Node* node) {
        expando_assignments.push(ExpandoAssignmentInfo{
            .node = node, .container = container, .block_scope_container = block_scope_container});
    }

    void bind_deferred_expando_assignments() {
        for (auto info : expando_assignments) {
            container = info.container;
            block_scope_container = info.block_scope_container;
            bind_deferred_expando_assignment(info.node);
        }
    }

    void bind_commonjs_type_exports(Symbol* module_symbol) {
        auto module_exports = module_symbol->exports();
        if (auto export_equals = module_exports->get(internal_symbol_name_export_equals); export_equals) {
            for (auto symbol : SymbolMap::values(module_exports)) {
                if (symbol->name() != internal_symbol_name_export_equals
                    && (symbol->flags() & (SymbolFlagsType | SymbolFlagsNamespace))) {
                    get_exports(export_equals, &symbol_extra_arena)->set(symbol->name(), symbol);
                    export_equals->set_flags(export_equals->flags() | SymbolFlagsNamespaceModule);
                }
            }
        }
    }

    void bind_deferred_expando_assignment(Node* node) {
        file->has_expandos = true;
        auto parent = get_parent_of_property_assignment(node);
        auto symbol = lookup_entity(parent, block_scope_container);
        if (symbol = get_initializer_symbol(symbol); symbol) {
            if (has_dynamic_name(node)) {
                bind_anonymous_declaration(node, SymbolFlagsProperty | SymbolFlagsAssignment,
                                           internal_symbol_name_computed);
                add_late_bound_assignment_declaration_to_symbol(node, symbol);
            } else {
                auto exports = get_exports(symbol, &symbol_extra_arena);
                if (auto existing = exports->get(get_declaration_name(node));
                    !existing || (existing->flags() & SymbolFlagsAssignment))
                    declare_symbol(exports, symbol, node, SymbolFlagsProperty | SymbolFlagsAssignment,
                                   SymbolFlagsPropertyExcludes);
            }
        }
    }

    void bind_exports_or_object_define_property(Node* node) {
        if (set_commonjs_module_indicator(node)) {
            auto container = file->as_node();
            auto flags = is_binary_expression(node) && expression_is_alias(node->as_binary_expression()->right)
                ? SymbolFlagsAlias
                : SymbolFlagsFunctionScopedVariable;
            declare_export(container, node, flags, SymbolFlagsFunctionScopedVariableExcludes);
        }
    }

    void bind_this_property_assignment(Node* node) {
        if (!is_in_js_file(node)) return;
        auto bin = node->as_binary_expression();
        if (is_property_access_expression(bin->left)
                && is_private_identifier(bin->left->as_property_access_expression()->name())
            || !this_container) {
            return;
        }
        if (auto [class_symbol, symbol_table] = get_this_class_and_symbol_table(); symbol_table) {
            if (has_dynamic_name(node)) {
                declare_symbol_ex(symbol_table, class_symbol, node, SymbolFlagsProperty, SymbolFlagsNone, true, true);
                add_late_bound_assignment_declaration_to_symbol(node, class_symbol);
            } else {
                declare_symbol_ex(symbol_table, class_symbol, node, SymbolFlagsProperty | SymbolFlagsAssignment,
                                  SymbolFlagsNone, true, false);
            }
        } else if (this_container->kind != KindFunctionDeclaration && this_container->kind != KindFunctionExpression) {
            panic(Str("Unhandled case in bindThisPropertyAssignment: ") + kind_string(this_container->kind));
        }
    }

    Tup2<Symbol*, SymbolMap*> get_this_class_and_symbol_table() {
        Symbol* class_symbol{};
        SymbolMap* symbol_table{};
        if (!this_container) return {nullptr, nullptr};
        switch (this_container->kind) {
            case KindFunctionDeclaration: case KindFunctionExpression: break;
            case KindConstructor: case KindPropertyDeclaration: case KindMethodDeclaration: case KindGetAccessor:
            case KindSetAccessor: case KindClassStaticBlockDeclaration:
                class_symbol = this_container->parent->symbol();
                if (is_static(this_container)) symbol_table = get_exports(class_symbol, &symbol_extra_arena);
                else symbol_table = get_members(class_symbol, &symbol_extra_arena);
                break;
        }
        return {class_symbol, symbol_table};
    }

    void bind_enum_declaration(Node* node) {
        if (is_enum_const(node))
            bind_block_scoped_declaration(node, SymbolFlagsConstEnum, SymbolFlagsConstEnumExcludes);
        else bind_block_scoped_declaration(node, SymbolFlagsRegularEnum, SymbolFlagsRegularEnumExcludes);
    }

    void bind_variable_declaration_or_binding_element(Node* node) {
        check_strict_mode_eval_or_arguments(node, node->name());
        if (auto name = node->name(); name && !is_binding_pattern(name)) {
            if (is_variable_declaration_initialized_to_require(node))
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsAlias, SymbolFlagsAliasExcludes);
            else if (is_block_or_catch_scoped(node))
                bind_block_scoped_declaration(node, SymbolFlagsBlockScopedVariable,
                                              SymbolFlagsBlockScopedVariableExcludes);
            else if (is_part_of_parameter_declaration(node))
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsFunctionScopedVariable,
                                                       SymbolFlagsParameterExcludes);
            else
                declare_symbol_and_add_to_symbol_table(node, SymbolFlagsFunctionScopedVariable,
                                                       SymbolFlagsFunctionScopedVariableExcludes);
        }
    }

    void bind_parameter(Node* node) {
        auto decl = node->as_parameter_declaration();
        if (!(node->flags & NodeFlagsAmbient)) check_strict_mode_eval_or_arguments(node, decl->name());
        if (is_binding_pattern(decl->name())) {
            auto index = Slices::index(node->parent->parameters(), node);
            bind_anonymous_declaration(node, SymbolFlagsFunctionScopedVariable, Str("__") + Strconv::itoa(index));
        } else {
            declare_symbol_and_add_to_symbol_table(node, SymbolFlagsFunctionScopedVariable,
                                                   SymbolFlagsParameterExcludes);
        }
        if (is_parameter_property_declaration(node, node->parent)) {
            auto class_declaration = node->parent->parent;
            auto flags =
                SymbolFlagsProperty | (decl->question_token != nullptr ? SymbolFlagsOptional : SymbolFlagsNone);
            declare_symbol(get_members(class_declaration->symbol(), &symbol_extra_arena), class_declaration->symbol(),
                           node, flags, SymbolFlagsPropertyExcludes);
        }
    }

    void bind_function_declaration(Node* node) {
        note_async_function(node);
        check_strict_mode_function_name(node);
        bind_block_scoped_declaration(node, SymbolFlagsFunction, SymbolFlagsFunctionExcludes);
    }

    Node* get_infer_type_container(Node* node) {
        auto extends_type = find_ancestor(node, [&](Node* n) -> bool {
            auto parent = n->parent;
            return parent && is_conditional_type_node(parent) && parent->as_conditional_type_node()->extends_type == n;
        });
        if (extends_type) return extends_type->parent;
        return nullptr;
    }

    void bind_anonymous_declaration(Node* node, SymbolFlags symbol_flags, Str name) {
        auto symbol = new_symbol(symbol_flags, name);
        if (symbol_flags & (SymbolFlagsEnumMember | SymbolFlagsClassMember)) symbol->set_parent(container->symbol());
        add_declaration_to_symbol(symbol, node, symbol_flags);
    }

    INLINE void bind_block_scoped_declaration(Node* node, SymbolFlags symbol_flags, SymbolFlags symbol_excludes) {
        if (block_scope_container->kind == KindModuleDeclaration
            || block_scope_container->kind == KindSourceFile && is_external_or_commonjs_module())
            declare_module_member(node, symbol_flags, symbol_excludes);
        else declare_local(block_scope_container, node, symbol_flags, symbol_excludes);
    }

    void bind_type_parameter(Node* node) {
        if (node->parent->kind == KindInferType)
            if (auto container = get_infer_type_container(node->parent))
                declare_local(container, node, SymbolFlagsTypeParameter, SymbolFlagsTypeParameterExcludes);
            else bind_anonymous_declaration(node, SymbolFlagsTypeParameter, get_declaration_name(node));
        else declare_symbol_and_add_to_symbol_table(node, SymbolFlagsTypeParameter, SymbolFlagsTypeParameterExcludes);
    }

    Symbol* lookup_entity(Node* node, Node* container) {
        if (is_identifier(node)) return lookup_name(node->text(), container);
        if (node->expression()->kind == KindThisKeyword) {
            if (auto [_1, symbol_table] = get_this_class_and_symbol_table(); symbol_table) {
                if (auto name = get_element_or_property_access_name(node); name) return symbol_table->get(name->text());
            }
            return nullptr;
        }
        if (auto symbol = get_initializer_symbol(lookup_entity(node->expression(), container));
            symbol && symbol->exports()) {
            if (auto name = get_element_or_property_access_name(node); name)
                return symbol->exports()->get(name->text());
        }
        return nullptr;
    }

    Symbol* lookup_name(Str name, Node* container) {
        for (; container; container = container->parent) {
            if (auto locals_container = container->locals_container_data(); locals_container) {
                if (auto local = locals_container->locals->get(name);
                    local && (local->flags() & ((SymbolFlagsValue | SymbolFlagsExportValue) | SymbolFlagsAlias))) {
                    return or_else(local->export_symbol(), local);
                }
            }
            if (auto declaration = container->declaration_data(); declaration && declaration->symbol) {
                if (auto symbol = declaration->symbol->exports()->get(name); symbol) return symbol;
            }
            if (container == this->container) break;
        }
        return nullptr;
    }

    void check_contextual_identifier(Node* node) {
        if (len(file->diagnostics()) == 0 && !(node->flags & NodeFlagsAmbient) && !(node->flags & NodeFlagsJSDoc)
            && !is_identifier_name(node)) {
            auto original_keyword_kind = Scanner::get_identifier_token(node->text());
            if (original_keyword_kind == KindIdentifier) return;
            if (original_keyword_kind >= KindFirstFutureReservedWord
                && original_keyword_kind <= KindLastFutureReservedWord) {
                error_on_node(node, get_strict_mode_identifier_message(node),
                              Args(Any(Scanner::declaration_name_to_string(node))));
            } else if (original_keyword_kind == KindAwaitKeyword) {
                if (is_external_module(file) && is_in_top_level_context(node)) {
                    error_on_node(node, Identifier_expected_0_is_a_reserved_word_at_the_top_level_of_a_module,
                                  Args(Scanner::declaration_name_to_string(node)));
                } else if (node->flags & NodeFlagsAwaitContext) {
                    error_on_node(node, Identifier_expected_0_is_a_reserved_word_that_cannot_be_used_here,
                                  Args(Scanner::declaration_name_to_string(node)));
                }
            } else if (original_keyword_kind == KindYieldKeyword && (node->flags & NodeFlagsYieldContext)) {
                error_on_node(node, Identifier_expected_0_is_a_reserved_word_that_cannot_be_used_here,
                              Args(Scanner::declaration_name_to_string(node)));
            }
        }
    }

    void check_private_identifier(Node* node) {
        if (node->text() == "#constructor") {
            if (len(file->diagnostics()) == 0)
                error_on_node(node, X_constructor_is_a_reserved_word, Args(Scanner::declaration_name_to_string(node)));
        }
    }

    Message* get_strict_mode_identifier_message(Node* node) {
        if (get_containing_class(node))
            return Identifier_expected_0_is_a_reserved_word_in_strict_mode_Class_definitions_are_automatically_in_strict_mode;
        if (file->external_module_indicator)
            return Identifier_expected_0_is_a_reserved_word_in_strict_mode_Modules_are_automatically_in_strict_mode;
        return Identifier_expected_0_is_a_reserved_word_in_strict_mode;
    }

    void check_strict_mode_function_name(Node* node) {
        if (!(node->flags & NodeFlagsAmbient)) check_strict_mode_eval_or_arguments(node, node->name());
    }

    void check_strict_mode_binary_expression(Node* node) {
        auto expr = node->as_binary_expression();
        if (is_left_hand_side_expression(expr->left) && is_assignment_operator(expr->operator_token->kind))
            check_strict_mode_eval_or_arguments(node, expr->left);
        if (is_assignment_operator(expr->operator_token->kind)) file->assignments.push(node);
    }

    void check_strict_mode_catch_clause(Node* node) {
        auto clause = node->as_catch_clause();
        if (clause->variable_declaration)
            check_strict_mode_eval_or_arguments(node, clause->variable_declaration->as_variable_declaration()->name());
    }

    void check_strict_mode_delete_expression(Node* node) {
        auto expr = node->as_delete_expression();
        if (expr->expression->kind == KindIdentifier)
            error_on_node(expr->expression, X_delete_cannot_be_called_on_an_identifier_in_strict_mode, nullptr);
    }

    void check_strict_mode_postfix_unary_expression(Node* node) {
        check_strict_mode_eval_or_arguments(node, node->as_postfix_unary_expression()->operand);
        file->assignments.push(node);
    }

    void check_strict_mode_prefix_unary_expression(Node* node) {
        auto expr = node->as_prefix_unary_expression();
        if (expr->operator_ == KindPlusPlusToken || expr->operator_ == KindMinusMinusToken) {
            check_strict_mode_eval_or_arguments(node, expr->operand);
            file->assignments.push(node);
        }
    }

    void check_strict_mode_with_statement(Node* node) {
        error_on_first_token(node, X_with_statements_are_not_allowed_in_strict_mode, nullptr);
    }

    void check_strict_mode_labeled_statement(Node* node) {
        auto data = node->as_labeled_statement();
        if (is_declaration_statement(data->statement) || is_variable_statement(data->statement))
            error_on_first_token(data->label, A_label_is_not_allowed_here, nullptr);
    }

    void check_strict_mode_eval_or_arguments(Node* context_node, Node* name) {
        if (name && is_eval_or_arguments_identifier(name))
            error_on_node(name, get_strict_mode_eval_or_arguments_message(context_node), Args(name->text()));
    }

    Message* get_strict_mode_eval_or_arguments_message(Node* node) {
        if (is_class_like(node) || get_containing_class(node)) {
            return Code_contained_in_a_class_is_evaluated_in_JavaScript_s_strict_mode_which_does_not_allow_this_use_of_0_For_more_information_see_https_Colon_Slash_Slashdeveloper_mozilla_org_Slashen_US_Slashdocs_SlashWeb_SlashJavaScript_SlashReference_SlashStrict_mode;
        }
        if (file->external_module_indicator) return Invalid_use_of_0_Modules_are_automatically_in_strict_mode;
        return Invalid_use_of_0_in_strict_mode;
    }

    void bind_container(Node* node, ContainerFlags container_flags) {
        auto save_container = container;
        auto save_this_container = this_container;
        auto saved_block_scope_container = block_scope_container;
        if (container_flags & ContainerFlagsIsContainer) {
            container = node;
            block_scope_container = node;
        } else if (container_flags & ContainerFlagsIsBlockScopedContainer) {
            block_scope_container = node;
        }
        if (container_flags & ContainerFlagsIsThisContainer) this_container = node;
        if (container_flags & ContainerFlagsIsControlFlowContainer) {
            auto save_current_flow = current_flow;
            auto save_break_target = current_break_target;
            auto save_continue_target = current_continue_target;
            auto save_return_target = current_return_target;
            auto save_exception_target = current_exception_target;
            auto save_active_label_list = active_label_list;
            auto save_has_explicit_return = has_explicit_return;
            auto save_seen_this_keyword = seen_this_keyword;
            auto is_immediately_invoked = (container_flags & ContainerFlagsIsFunctionExpression)
                    && !has_syntactic_modifier(node, ModifierFlagsAsync) && !is_generator_function_expression(node)
                    && get_immediately_invoked_function_expression(node)
                || node->kind == KindClassStaticBlockDeclaration;
            if (!is_immediately_invoked) {
                auto flow_start = new_flow_node(FlowFlagsStart);
                current_flow = flow_start;
                if (container_flags
                    & (ContainerFlagsIsFunctionExpression
                       | ContainerFlagsIsObjectLiteralOrClassExpressionMethodOrAccessor))
                    flow_start->node = node;
            }
            if (is_immediately_invoked || node->kind == KindConstructor)
                current_return_target = new_flow_node(FlowFlagsBranchLabel);
            else current_return_target = nullptr;
            current_exception_target = nullptr;
            current_break_target = nullptr;
            current_continue_target = nullptr;
            active_label_list = nullptr;
            has_explicit_return = false;
            seen_this_keyword = false;
            bind_children(node);
            node->flags &= ~(NodeFlagsReachabilityAndEmitFlags | NodeFlagsContainsThis);
            if (!(current_flow->flags & FlowFlagsUnreachable) && (container_flags & ContainerFlagsIsFunctionLike)) {
                auto body_data = node->body_data();
                if (body_data && node_is_present(body_data->body)) {
                    node->flags |= NodeFlagsHasImplicitReturn;
                    if (has_explicit_return) node->flags |= NodeFlagsHasExplicitReturn;
                    body_data->end_flow_node = current_flow;
                }
            }
            if (seen_this_keyword) node->flags |= NodeFlagsContainsThis;
            if (node->kind == KindSourceFile) node->flags |= emit_flags;
            if (current_return_target) {
                add_antecedent(current_return_target, current_flow);
                current_flow = finish_flow_label(current_return_target);
                if (node->kind == KindConstructor || node->kind == KindClassStaticBlockDeclaration)
                    set_return_flow_node(node, current_flow);
            }
            if (!is_immediately_invoked) current_flow = save_current_flow;
            current_break_target = save_break_target;
            current_continue_target = save_continue_target;
            current_return_target = save_return_target;
            current_exception_target = save_exception_target;
            active_label_list = save_active_label_list;
            has_explicit_return = save_has_explicit_return;
            if (container_flags & ContainerFlagsPropagatesThisKeyword)
                seen_this_keyword = save_seen_this_keyword || seen_this_keyword;
            else seen_this_keyword = save_seen_this_keyword;
        } else if (container_flags & ContainerFlagsIsInterface) {
            auto save_seen_this_keyword = seen_this_keyword;
            seen_this_keyword = false;
            bind_children(node);
            if (seen_this_keyword) node->flags |= NodeFlagsContainsThis;
            else node->flags &= ~NodeFlagsContainsThis;
            seen_this_keyword = save_seen_this_keyword;
        } else {
            bind_children(node);
        }
        if (is_source_file(node) && is_in_js_file(node)) {
            for (auto statement : node->statements())
                if (is_js_type_alias_declaration(statement))
                    bind_block_scoped_declaration(statement, SymbolFlagsTypeAlias, SymbolFlagsTypeAliasExcludes);
            Debug::assert(seen_commonjs_module_indicator == (file->commonjs_module_indicator != nullptr));
            if (seen_commonjs_module_indicator) {
                declare_commonjs_variable("module");
                declare_commonjs_variable("exports");
            }
        }
        if (is_source_file(node) && is_external_or_commonjs_module() || is_ambient_module(node))
            bind_commonjs_type_exports(node->symbol());
        container = save_container;
        this_container = save_this_container;
        block_scope_container = saved_block_scope_container;
    }

    void declare_commonjs_variable(Str name) {
        if (auto locals = get_locals(file->as_node()); !locals->get(name)) {
            auto symbol = new_symbol(SymbolFlagsFunctionScopedVariable | SymbolFlagsModuleExports, name);
            symbol->set_declarations(few<Node*>(file->as_node()));
            symbol->set_value_declaration(symbol->declarations()[0]);
            if (name == "module") {
                auto exports_property = new_symbol(SymbolFlagsModuleExports | SymbolFlagsProperty, "exports");
                exports_property->set_declarations(symbol->declarations());
                exports_property->set_value_declaration(symbol->value_declaration());
                exports_property->set_parent(symbol);
                symbol->set_members(new_symbol_table_with_capacity(1), &symbol_extra_arena);
                symbol->members()->set("exports", exports_property);
            }
            locals->set(name, symbol);
        }
    }

    void bind_children(Node* node) {
        auto save_in_assignment_pattern = in_assignment_pattern;
        in_assignment_pattern = false;
        if (current_flow == unreachable_flow) {
            if (auto flow_node_data = node->flow_node_data(); flow_node_data) flow_node_data->flow_node = nullptr;
            if (is_potentially_executable_node(node)) node->flags |= NodeFlagsUnreachable;
            bind_each_child(node);
            in_assignment_pattern = save_in_assignment_pattern;
            return;
        }
        if (KindFirstStatement <= node->kind && node->kind <= KindLastStatement) {
            if (auto flow_node_data = node->flow_node_data(); flow_node_data) flow_node_data->flow_node = current_flow;
        }
        switch (node->kind) {
            case KindWhileStatement: bind_while_statement(node); break;
            case KindDoStatement: bind_do_statement(node); break;
            case KindForStatement: bind_for_statement(node); break;
            case KindForInStatement: case KindForOfStatement: bind_for_in_or_for_of_statement(node); break;
            case KindIfStatement: bind_if_statement(node); break;
            case KindReturnStatement: bind_return_statement(node); break;
            case KindThrowStatement: bind_throw_statement(node); break;
            case KindBreakStatement:
                bind_break_or_continue_statement(node->label(), current_break_target, &ActiveLabel::break_target);
                break;
            case KindContinueStatement:
                bind_break_or_continue_statement(node->label(), current_continue_target, &ActiveLabel::continue_target);
                break;
            case KindTryStatement: bind_try_statement(node); break;
            case KindSwitchStatement: bind_switch_statement(node); break;
            case KindCaseBlock: bind_case_block(node); break;
            case KindCaseClause: case KindDefaultClause: bind_case_or_default_clause(node); break;
            case KindExpressionStatement: bind_expression_statement(node); break;
            case KindLabeledStatement: bind_labeled_statement(node); break;
            case KindPrefixUnaryExpression: bind_prefix_unary_expression_flow(node); break;
            case KindPostfixUnaryExpression: bind_postfix_unary_expression_flow(node); break;
            case KindBinaryExpression:
                if (is_destructuring_assignment(node)) {
                    in_assignment_pattern = save_in_assignment_pattern;
                    bind_destructuring_assignment_flow(node);
                    return;
                }
                bind_binary_expression_flow(node);
                break;
            case KindDeleteExpression: bind_delete_expression_flow(node); break;
            case KindConditionalExpression: bind_conditional_expression_flow(node); break;
            case KindVariableDeclaration: bind_variable_declaration_flow(node); break;
            case KindPropertyAccessExpression: case KindElementAccessExpression:
            case KindNonNullExpression: bind_chainable_expression_flow(node); break;
            case KindCallExpression: bind_call_expression_flow(node); break;
            case KindSourceFile: {
                auto source_file = node->as_source_file();
                bind_each_statement_functions_first(source_file->statements);
                bind(source_file->end_of_file_token);
                break;
            }
            case KindBlock: case KindModuleBlock: bind_each_statement_functions_first(node->statement_list()); break;
            case KindBindingElement: bind_binding_element_flow(node); break;
            case KindParameter: bind_parameter_flow(node); break;
            case KindObjectLiteralExpression: case KindArrayLiteralExpression: case KindPropertyAssignment:
            case KindSpreadElement:
                in_assignment_pattern = save_in_assignment_pattern;
                bind_each_child(node);
                break;
            default: bind_each_child(node); break;
        }
        in_assignment_pattern = save_in_assignment_pattern;
    }

    void bind_each_child(Node* node) {
        each_child_of_node(node, [this](Node* child) { return bind(child); });
    }

    void bind_each(Slice<Node*> nodes) {
        for (auto node : nodes) bind(node);
    }

    void bind_node_list(NodeList* node_list) {
        if (node_list) bind_each(node_list->nodes);
    }

    void bind_each_statement_functions_first(NodeList* statements) {
        for (auto node : statements->nodes)
            if (node->kind == KindFunctionDeclaration) bind(node);
        for (auto node : statements->nodes)
            if (node->kind != KindFunctionDeclaration) bind(node);
    }

    FlowNode* set_continue_target(Node* node, FlowNode* target) {
        auto label = active_label_list;
        while (label && node->parent->kind == KindLabeledStatement) {
            label->continue_target = target;
            label = label->next;
            node = node->parent;
        }
        return target;
    }

    template <class F>
    void with_conditional_branches(FlowNode* true_target, FlowNode* false_target, const F& bind_part) {
        auto saved_true_target = current_true_target;
        auto saved_false_target = current_false_target;
        current_true_target = true_target;
        current_false_target = false_target;
        bind_part();
        current_true_target = saved_true_target;
        current_false_target = saved_false_target;
    }

    void add_condition_flow(Node* node, FlowNode* true_target, FlowNode* false_target) {
        add_antecedent(true_target, create_flow_condition(FlowFlagsTrueCondition, current_flow, node));
        add_antecedent(false_target, create_flow_condition(FlowFlagsFalseCondition, current_flow, node));
    }

    void bind_condition(Node* node, FlowNode* true_target, FlowNode* false_target) {
        with_conditional_branches(true_target, false_target, [&] { bind(node); });
        if (!node
            || !is_logical_assignment_expression(node) && !is_logical_expression(node)
                && !(is_optional_chain(node) && is_outermost_optional_chain(node))) {
            add_condition_flow(node, true_target, false_target);
        }
    }

    void bind_iterative_statement(Node* node, FlowNode* break_target, FlowNode* continue_target) {
        auto save_break_target = current_break_target;
        auto save_continue_target = current_continue_target;
        current_break_target = break_target;
        current_continue_target = continue_target;
        bind(node);
        current_break_target = save_break_target;
        current_continue_target = save_continue_target;
    }

    void bind_assignment_target_flow(Node* node) {
        switch (node->kind) {
            case KindArrayLiteralExpression:
                for (auto e : node->elements())
                    if (e->kind == KindSpreadElement) bind_assignment_target_flow(e->expression());
                    else bind_destructuring_target_flow(e);
                break;
            case KindObjectLiteralExpression:
                for (auto p : node->properties()) {
                    switch (p->kind) {
                        case KindPropertyAssignment: bind_destructuring_target_flow(p->initializer()); break;
                        case KindShorthandPropertyAssignment:
                            bind_assignment_target_flow(p->as_shorthand_property_assignment()->name());
                            break;
                        case KindSpreadAssignment: bind_assignment_target_flow(p->expression()); break;
                    }
                }
                break;
            default:
                if (is_narrowable_reference(node))
                    current_flow = create_flow_mutation(FlowFlagsAssignment, current_flow, node);
                break;
        }
    }

    void bind_destructuring_target_flow(Node* node) {
        if (is_binary_expression(node) && node->as_binary_expression()->operator_token->kind == KindEqualsToken)
            bind_assignment_target_flow(node->as_binary_expression()->left);
        else bind_assignment_target_flow(node);
    }

    void bind_while_statement(Node* node) {
        auto stmt = node->as_while_statement();
        auto pre_while_label = set_continue_target(node, create_loop_label());
        auto pre_body_label = create_branch_label();
        auto post_while_label = create_branch_label();
        add_antecedent(pre_while_label, current_flow);
        current_flow = pre_while_label;
        bind_condition(stmt->expression, pre_body_label, post_while_label);
        current_flow = finish_flow_label(pre_body_label);
        bind_iterative_statement(stmt->IterationStatementBase::statement, post_while_label, pre_while_label);
        add_antecedent(pre_while_label, current_flow);
        current_flow = finish_flow_label(post_while_label);
    }

    void bind_do_statement(Node* node) {
        auto stmt = node->as_do_statement();
        auto pre_do_label = create_loop_label();
        auto pre_condition_label = set_continue_target(node, create_branch_label());
        auto post_do_label = create_branch_label();
        add_antecedent(pre_do_label, current_flow);
        current_flow = pre_do_label;
        bind_iterative_statement(stmt->IterationStatementBase::statement, post_do_label, pre_condition_label);
        add_antecedent(pre_condition_label, current_flow);
        current_flow = finish_flow_label(pre_condition_label);
        bind_condition(stmt->expression, pre_do_label, post_do_label);
        current_flow = finish_flow_label(post_do_label);
    }

    void bind_for_statement(Node* node) {
        auto stmt = node->as_for_statement();
        bind(stmt->initializer);
        if (current_flow == unreachable_flow) {
            bind(stmt->condition);
            bind(stmt->IterationStatementBase::statement);
            bind(stmt->incrementor);
            return;
        }
        auto pre_loop_label = set_continue_target(node, create_loop_label());
        auto pre_body_label = create_branch_label();
        auto pre_incrementor_label = create_branch_label();
        auto post_loop_label = create_branch_label();
        add_antecedent(pre_loop_label, current_flow);
        current_flow = pre_loop_label;
        bind_condition(stmt->condition, pre_body_label, post_loop_label);
        current_flow = finish_flow_label(pre_body_label);
        bind_iterative_statement(stmt->IterationStatementBase::statement, post_loop_label, pre_incrementor_label);
        add_antecedent(pre_incrementor_label, current_flow);
        current_flow = finish_flow_label(pre_incrementor_label);
        bind(stmt->incrementor);
        add_antecedent(pre_loop_label, current_flow);
        current_flow = finish_flow_label(post_loop_label);
    }

    void bind_for_in_or_for_of_statement(Node* node) {
        auto stmt = node->as_for_in_or_of_statement();
        bind(stmt->expression);
        if (current_flow == unreachable_flow) {
            bind(stmt->initializer);
            bind(stmt->statement);
            return;
        }
        auto pre_loop_label = set_continue_target(node, create_loop_label());
        auto post_loop_label = create_branch_label();
        add_antecedent(pre_loop_label, current_flow);
        current_flow = pre_loop_label;
        if (node->kind == KindForOfStatement) bind(stmt->await_modifier);
        add_antecedent(post_loop_label, current_flow);
        bind(stmt->initializer);
        if (stmt->initializer->kind != KindVariableDeclarationList) bind_assignment_target_flow(stmt->initializer);
        bind_iterative_statement(stmt->statement, post_loop_label, pre_loop_label);
        add_antecedent(pre_loop_label, current_flow);
        current_flow = finish_flow_label(post_loop_label);
    }

    void bind_if_statement(Node* node) {
        auto stmt = node->as_if_statement();
        auto then_label = create_branch_label();
        auto else_label = create_branch_label();
        auto post_if_label = create_branch_label();
        bind_condition(stmt->expression, then_label, else_label);
        current_flow = finish_flow_label(then_label);
        bind(stmt->then_statement);
        add_antecedent(post_if_label, current_flow);
        current_flow = finish_flow_label(else_label);
        bind(stmt->else_statement);
        add_antecedent(post_if_label, current_flow);
        current_flow = finish_flow_label(post_if_label);
    }

    void bind_return_statement(Node* node) {
        bind(node->expression());
        if (current_return_target) add_antecedent(current_return_target, current_flow);
        current_flow = unreachable_flow;
        has_explicit_return = true;
        has_flow_effects = true;
    }

    void bind_throw_statement(Node* node) {
        bind(node->expression());
        current_flow = unreachable_flow;
        has_flow_effects = true;
    }

    void bind_break_or_continue_statement(Node* label, FlowNode* target, FlowNode* ActiveLabel::*target_of_label) {
        bind(label);
        if (label) {
            auto active_label = find_active_label(label->text());
            if (!active_label) return;
            active_label->referenced = true;
            target = active_label->*target_of_label;
        }
        if (target) {
            add_antecedent(target, current_flow);
            current_flow = unreachable_flow;
            has_flow_effects = true;
        }
    }

    ActiveLabel* find_active_label(Str name) {
        for (auto label = active_label_list; label; label = label->next)
            if (label->name == name) return label;
        return nullptr;
    }

    void bind_try_statement(Node* node) {
        auto stmt = node->as_try_statement();
        auto save_return_target = current_return_target;
        auto save_exception_target = current_exception_target;
        auto normal_exit_label = create_branch_label();
        auto return_label = create_branch_label();
        auto exception_label = create_branch_label();
        if (stmt->finally_block) current_return_target = return_label;
        add_antecedent(exception_label, current_flow);
        current_exception_target = exception_label;
        bind(stmt->try_block);
        add_antecedent(normal_exit_label, current_flow);
        if (stmt->catch_clause) {
            current_flow = finish_flow_label(exception_label);
            exception_label = create_branch_label();
            add_antecedent(exception_label, current_flow);
            current_exception_target = exception_label;
            bind(stmt->catch_clause);
            add_antecedent(normal_exit_label, current_flow);
        }
        current_return_target = save_return_target;
        current_exception_target = save_exception_target;
        if (stmt->finally_block) {
            auto finally_label = create_branch_label();
            finally_label->antecedents =
                combine_flow_lists(normal_exit_label->antecedents,
                                   combine_flow_lists(exception_label->antecedents, return_label->antecedents));
            current_flow = finally_label;
            bind(stmt->finally_block);
            if (current_flow->flags & FlowFlagsUnreachable) {
                current_flow = unreachable_flow;
            } else {
                if (current_return_target && return_label->antecedents)
                    add_antecedent(current_return_target,
                                   create_reduce_label(finally_label, return_label->antecedents, current_flow));
                if (current_exception_target && exception_label->antecedents)
                    add_antecedent(current_exception_target,
                                   create_reduce_label(finally_label, exception_label->antecedents, current_flow));
                if (normal_exit_label->antecedents)
                    current_flow = create_reduce_label(finally_label, normal_exit_label->antecedents, current_flow);
                else current_flow = unreachable_flow;
            }
        } else {
            current_flow = finish_flow_label(normal_exit_label);
        }
    }

    void bind_switch_statement(Node* node) {
        auto stmt = node->as_switch_statement();
        auto post_switch_label = create_branch_label();
        bind(stmt->expression);
        auto save_break_target = current_break_target;
        auto save_pre_switch_case_flow = pre_switch_case_flow;
        current_break_target = post_switch_label;
        pre_switch_case_flow = current_flow;
        bind(stmt->case_block);
        add_antecedent(post_switch_label, current_flow);
        auto has_default = Core::some<Node*>(stmt->case_block->as_case_block()->clauses->nodes,
                                             [&](Node* c) { return c->kind == KindDefaultClause; });
        if (!has_default)
            add_antecedent(post_switch_label, create_flow_switch_clause(pre_switch_case_flow, node, 0, 0));
        current_break_target = save_break_target;
        pre_switch_case_flow = save_pre_switch_case_flow;
        current_flow = finish_flow_label(post_switch_label);
    }

    void bind_case_block(Node* node) {
        auto switch_statement = node->parent;
        auto clauses = node->as_case_block()->clauses->nodes;
        auto is_narrowing_switch = switch_statement->expression()->kind == KindTrueKeyword
            || is_narrowing_expression(switch_statement->expression());
        FlowNode* fallthrough_flow = unreachable_flow;
        for (int i = 0; i < len(clauses); ++i) {
            auto clause_start = i;
            while (len(clauses[i]->statements()) == 0 && i + 1 < len(clauses)) {
                if (fallthrough_flow == unreachable_flow) current_flow = pre_switch_case_flow;
                bind(clauses[i]);
                ++i;
            }
            auto pre_case_label = create_branch_label();
            auto pre_case_flow = pre_switch_case_flow;
            if (is_narrowing_switch)
                pre_case_flow = create_flow_switch_clause(pre_switch_case_flow, switch_statement, clause_start, i + 1);
            add_antecedent(pre_case_label, pre_case_flow);
            add_antecedent(pre_case_label, fallthrough_flow);
            current_flow = finish_flow_label(pre_case_label);
            auto clause = clauses[i];
            bind(clause);
            fallthrough_flow = current_flow;
            if (!(current_flow->flags & FlowFlagsUnreachable) && i != len(clauses) - 1)
                clause->case_or_default_clause_data()->fallthrough_flow_node = current_flow;
        }
    }

    void bind_case_or_default_clause(Node* node) {
        auto clause = node->case_or_default_clause_data();
        if (node->kind == KindCaseClause) {
            auto save_current_flow = current_flow;
            current_flow = pre_switch_case_flow;
            bind(node->expression());
            current_flow = save_current_flow;
        }
        bind_each(clause->statements->nodes);
    }

    void bind_expression_statement(Node* node) {
        auto stmt = node->as_expression_statement();
        bind(stmt->expression);
        maybe_bind_expression_flow_if_call(stmt->expression);
    }

    void maybe_bind_expression_flow_if_call(Node* node) {
        if (is_call_expression(node)) {
            if (node->expression()->kind != KindSuperKeyword && is_dotted_name(node->expression()))
                current_flow = create_flow_call(current_flow, node);
        }
    }

    void bind_labeled_statement(Node* node) {
        auto stmt = node->as_labeled_statement();
        auto post_statement_label = create_branch_label();
        active_label_list = create(ActiveLabel{
            .next = active_label_list, .break_target = post_statement_label, .continue_target = nullptr,
            .name = stmt->label->text(), .referenced = false});
        bind(stmt->label);
        bind(stmt->statement);
        if (!active_label_list->referenced) stmt->label->flags |= NodeFlagsUnreachable;
        active_label_list = active_label_list->next;
        add_antecedent(post_statement_label, current_flow);
        current_flow = finish_flow_label(post_statement_label);
    }

    void bind_prefix_unary_expression_flow(Node* node) {
        if (auto expr = node->as_prefix_unary_expression(); expr->operator_ == KindExclamationToken) {
            auto save_true_target = current_true_target;
            current_true_target = current_false_target;
            current_false_target = save_true_target;
            bind_each_child(node);
            current_false_target = current_true_target;
            current_true_target = save_true_target;
        } else {
            bind_each_child(node);
            if (expr->operator_ == KindPlusPlusToken || expr->operator_ == KindMinusMinusToken)
                bind_assignment_target_flow(expr->operand);
        }
    }

    void bind_postfix_unary_expression_flow(Node* node) {
        auto expr = node->as_postfix_unary_expression();
        bind_each_child(node);
        if (expr->operator_ == KindPlusPlusToken || expr->operator_ == KindMinusMinusToken)
            bind_assignment_target_flow(expr->operand);
    }

    void bind_destructuring_assignment_flow(Node* node) {
        auto expr = node->as_binary_expression();
        if (in_assignment_pattern) {
            in_assignment_pattern = false;
            bind(expr->operator_token);
            bind(expr->right);
            in_assignment_pattern = true;
            bind(expr->left);
            bind(expr->type);
        } else {
            in_assignment_pattern = true;
            bind(expr->left);
            bind(expr->type);
            in_assignment_pattern = false;
            bind(expr->operator_token);
            bind(expr->right);
        }
        bind_assignment_target_flow(expr->left);
    }

    void bind_binary_expression_flow(Node* node) {
        auto expr = node->as_binary_expression();
        auto operator_ = expr->operator_token->kind;
        if (is_logical_or_coalescing_binary_operator(operator_)
            || is_logical_or_coalescing_assignment_operator(operator_)) {
            if (is_top_level_logical_expression(node)) {
                auto post_expression_label = create_branch_label();
                auto save_current_flow = current_flow;
                auto save_has_flow_effects = has_flow_effects;
                has_flow_effects = false;
                bind_logical_like_expression(node, post_expression_label, post_expression_label);
                current_flow = has_flow_effects ? finish_flow_label(post_expression_label) : save_current_flow;
                has_flow_effects = has_flow_effects || save_has_flow_effects;
            } else {
                bind_logical_like_expression(node, current_true_target, current_false_target);
            }
        } else {
            bind(expr->left);
            bind(expr->type);
            if (operator_ == KindCommaToken) maybe_bind_expression_flow_if_call(expr->left);
            bind(expr->operator_token);
            bind(expr->right);
            if (operator_ == KindCommaToken) maybe_bind_expression_flow_if_call(expr->right);
            if (is_assignment_operator(operator_) && !is_assignment_target(node)) {
                bind_assignment_target_flow(expr->left);
                if (operator_ == KindEqualsToken && expr->left->kind == KindElementAccessExpression) {
                    auto element_access = expr->left->as_element_access_expression();
                    if (is_narrowable_operand(element_access->expression))
                        current_flow = create_flow_mutation(FlowFlagsArrayMutation, current_flow, node);
                }
            }
        }
    }

    void bind_logical_like_expression(Node* node, FlowNode* true_target, FlowNode* false_target) {
        auto expr = node->as_binary_expression();
        auto pre_right_label = create_branch_label();
        if (expr->operator_token->kind == KindAmpersandAmpersandToken
            || expr->operator_token->kind == KindAmpersandAmpersandEqualsToken)
            bind_condition(expr->left, pre_right_label, false_target);
        else if (expr->operator_token->kind == KindQuestionQuestionToken
                 || expr->operator_token->kind == KindQuestionQuestionEqualsToken)
            bind_nullish_coalescing_left(node, true_target, false_target, pre_right_label);
        else bind_condition(expr->left, true_target, pre_right_label);
        current_flow = finish_flow_label(pre_right_label);
        bind(expr->operator_token);
        if (is_logical_or_coalescing_assignment_operator(expr->operator_token->kind)) {
            with_conditional_branches(true_target, false_target, [&] { bind(expr->right); });
            bind_assignment_target_flow(expr->left);
            add_condition_flow(node, true_target, false_target);
        } else {
            bind_condition(expr->right, true_target, false_target);
        }
    }

    void bind_nullish_coalescing_left(Node* node, FlowNode* true_target, FlowNode* false_target,
                                      FlowNode* pre_right_label) {
        auto left = node->as_binary_expression()->left;
        auto falsy_target = false_target;
        if (auto parent = walk_up_parenthesized_expressions(node->parent);
            is_optional_chain_root(parent) && skip_parentheses(parent->expression()) == node) {
            falsy_target = true_target;
        } else if (false_target == current_nullish_target) {
            falsy_target = current_falsy_target;
        }
        auto save_nullish_target = current_nullish_target;
        auto save_falsy_target = current_falsy_target;
        current_nullish_target = pre_right_label;
        current_falsy_target = falsy_target;
        bind_condition(left, true_target, pre_right_label);
        current_nullish_target = save_nullish_target;
        current_falsy_target = save_falsy_target;
        if (is_logical_assignment_expression(left) || is_logical_expression(left))
            add_antecedent(falsy_target, finish_flow_label(pre_right_label));
        else if (falsy_target != true_target)
            add_antecedent(falsy_target,
                           create_flow_condition(FlowFlagsFalseCondition | FlowFlagsNonNullish, current_flow, left));
    }

    void bind_delete_expression_flow(Node* node) {
        auto expr = node->as_delete_expression();
        bind_each_child(node);
        if (expr->expression->kind == KindPropertyAccessExpression) bind_assignment_target_flow(expr->expression);
    }

    void bind_conditional_expression_flow(Node* node) {
        auto expr = node->as_conditional_expression();
        auto true_label = create_branch_label();
        auto false_label = create_branch_label();
        auto post_expression_label = create_branch_label();
        auto save_current_flow = current_flow;
        auto save_has_flow_effects = has_flow_effects;
        has_flow_effects = false;
        bind_condition(expr->condition, true_label, false_label);
        current_flow = finish_flow_label(true_label);
        bind(expr->question_token);
        bind(expr->when_true);
        add_antecedent(post_expression_label, current_flow);
        current_flow = finish_flow_label(false_label);
        bind(expr->colon_token);
        bind(expr->when_false);
        add_antecedent(post_expression_label, current_flow);
        current_flow = has_flow_effects ? finish_flow_label(post_expression_label) : save_current_flow;
        has_flow_effects = has_flow_effects || save_has_flow_effects;
    }

    void bind_variable_declaration_flow(Node* node) {
        bind_each_child(node);
        if (node->initializer() || is_for_in_or_of_statement(node->parent->parent))
            bind_initialized_variable_flow(node);
    }

    void bind_initialized_variable_flow(Node* node) {
        auto name = node->name();
        if (name && is_binding_pattern(name))
            for (auto child : name->elements()) bind_initialized_variable_flow(child);
        else current_flow = create_flow_mutation(FlowFlagsAssignment, current_flow, node);
    }

    void bind_chainable_expression_flow(Node* node) {
        if (is_optional_chain(node)) bind_optional_chain_flow(node);
        else bind_each_child(node);
    }

    void bind_optional_chain_flow(Node* node) {
        if (is_top_level_logical_expression(node)) {
            auto post_expression_label = create_branch_label();
            auto save_current_flow = current_flow;
            auto save_has_flow_effects = has_flow_effects;
            bind_optional_chain(node, post_expression_label, post_expression_label);
            current_flow = has_flow_effects ? finish_flow_label(post_expression_label) : save_current_flow;
            has_flow_effects = has_flow_effects || save_has_flow_effects;
        } else {
            bind_optional_chain(node, current_true_target, current_false_target);
        }
    }

    void bind_optional_chain(Node* node, FlowNode* true_target, FlowNode* false_target) {
        FlowNode* pre_chain_label = is_optional_chain_root(node) ? create_branch_label() : nullptr;
        bind_optional_expression(node->expression(), pre_chain_label != nullptr ? pre_chain_label : true_target,
                                 false_target);
        if (pre_chain_label) current_flow = finish_flow_label(pre_chain_label);
        with_conditional_branches(true_target, false_target, [&] { bind_optional_chain_rest(node); });
        if (is_outermost_optional_chain(node)) add_condition_flow(node, true_target, false_target);
    }

    void bind_optional_expression(Node* node, FlowNode* true_target, FlowNode* false_target) {
        with_conditional_branches(true_target, false_target, [&] { bind(node); });
        if (!is_optional_chain(node) || is_outermost_optional_chain(node))
            add_condition_flow(node, true_target, false_target);
    }

    void bind_optional_chain_rest(Node* node) {
        switch (node->kind) {
            case KindPropertyAccessExpression:
                bind(node->question_dot_token());
                bind(node->name());
                break;
            case KindElementAccessExpression:
                bind(node->question_dot_token());
                bind(node->as_element_access_expression()->argument_expression);
                break;
            case KindCallExpression:
                bind(node->question_dot_token());
                bind_node_list(node->type_argument_list());
                bind_each(node->arguments());
                break;
        }
    }

    void bind_call_expression_flow(Node* node) {
        auto call = node->as_call_expression();
        if (is_optional_chain(node)) {
            bind_optional_chain_flow(node);
        } else {
            auto expr = skip_parentheses(call->expression);
            if (expr->kind == KindFunctionExpression || expr->kind == KindArrowFunction) {
                bind_node_list(call->type_arguments);
                bind_each(call->arguments->nodes);
                bind(call->expression);
            } else {
                bind_each_child(node);
                if (call->expression->kind == KindSuperKeyword) current_flow = create_flow_call(current_flow, node);
            }
        }
        if (is_property_access_expression(call->expression)) {
            auto access = call->expression->as_property_access_expression();
            if (is_identifier(access->name()) && is_narrowable_operand(access->expression)
                && is_push_or_unshift_identifier(access->name()))
                current_flow = create_flow_mutation(FlowFlagsArrayMutation, current_flow, node);
        }
    }

    void bind_binding_element_flow(Node* node) {
        auto elem = node->as_binding_element();
        bind(elem->dot_dot_dot_token);
        bind(elem->property_name);
        bind_initializer(elem->initializer);
        bind(elem->name());
    }

    INLINE void bind_parameter_flow(Node* node) {
        auto param = node->as_parameter_declaration();
        bind_node_list(param->ModifiersBase::modifiers());
        bind(param->dot_dot_dot_token);
        bind(param->question_token);
        bind(param->type);
        bind_initializer(param->initializer);
        bind(param->name());
    }

    void bind_initializer(Node* node) {
        if (!node) return;
        auto entry_flow = current_flow;
        bind(node);
        if (entry_flow == unreachable_flow || entry_flow == current_flow) return;
        auto exit_flow = create_branch_label();
        add_antecedent(exit_flow, entry_flow);
        add_antecedent(exit_flow, current_flow);
        current_flow = finish_flow_label(exit_flow);
    }

    void add_declaration_to_symbol(Symbol* symbol, Node* node, SymbolFlags symbol_flags) {
        symbol->set_flags(symbol->flags() | symbol_flags);
        node->declaration_data()->symbol = symbol;
        bool lazy = symbol->is_lazy() || (node->flags & NodeFlagsLazy);
        if (len(symbol->declarations()) == 0) symbol->set_declarations(few<Node*>(node));
        else symbol->set_declarations(append_if_unique(symbol->declarations(), node));
        if (lazy) symbol->set_lazy();
        if ((symbol->flags() & SymbolFlagsConstEnumOnlyModule)
            && (symbol->flags() & ((SymbolFlagsFunction | SymbolFlagsClass) | SymbolFlagsRegularEnum))) {
            symbol->set_flags(symbol->flags() & ~SymbolFlagsConstEnumOnlyModule);
            not_const_enum_only_modules.add(symbol);
        }
        if (symbol_flags & SymbolFlagsValue) set_value_declaration(symbol, node);
    }

    COLD void error_on_node(Node* node, Message* message, Slice<Any> args) {
        add_diagnostic(create_diagnostic_for_node(node, message, args));
    }

    COLD void error_on_first_token(Node* node, Message* message, Slice<Any> args) {
        auto span = Scanner::get_range_of_token_at_position(file, node->pos());
        add_diagnostic(new_diagnostic(file, span, message, args));
    }

    COLD Diagnostic* create_diagnostic_for_node(Node* node, Message* message, Slice<Any> args) {
        return new_diagnostic(file, Scanner::get_error_range_for_node(file, node), message, args);
    }

    COLD void add_diagnostic(Diagnostic* diagnostic) {
        file->set_bind_diagnostics(append(file->bind_diagnostics(), diagnostic));
    }
};

Sync_::Pool binder_pool = Sync_::Pool{.create = own([]() mutable -> Any { return Any(create<Binder>()); })};

Binder* get_binder() { return as<Binder*>(binder_pool.get()); }

void put_binder(Binder* b) {
    *b = Binder{.assignments = b->assignments.to(0)};
    binder_pool.put(Any(b));
}

void bind_now(SourceFile* file) {
    file->bind_once([&]() {
        auto b = get_binder();
        auto taken = b;
        Defer give_back([&] { put_binder(taken); });
        b->file = file;
        building = true;
        Defer not_building([] { building = false; });
        b->unreachable_flow = b->new_flow_node(FlowFlagsUnreachable);
        b->bind(file->as_node());
        b->bind_deferred_expando_assignments();
        b->link_assignments();
        Slices::sort_stable_func(file->assignments, [](Node* a, Node* b) -> int { return a->pos() - b->pos(); });
        file->symbol_count = b->symbol_count;
    });
}

}
