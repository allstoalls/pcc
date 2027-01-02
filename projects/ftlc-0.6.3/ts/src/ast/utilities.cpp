// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
COLD Str kind_string(Kind i) {
    auto idx = int(i) - 0;
    if (i < Kind(0) || idx >= 354) return Str("Kind(") + Strconv::format_int(i64(i), 10) + ")";
    return _kind_name.sub(_kind_index[idx], _kind_index[idx + 1]);
}

FunctionFlags get_function_flags(Node* node) {
    if (!node) return FunctionFlagsInvalid;
    auto data = node->body_data();
    if (!data) return FunctionFlagsInvalid;
    FunctionFlags flags = FunctionFlagsNormal;
    switch (node->kind) {
        case KindFunctionDeclaration: case KindFunctionExpression: case KindMethodDeclaration:
            if (data->asterisk_token) flags |= FunctionFlagsGenerator;
            [[fallthrough]];
        case KindArrowFunction:
            if (has_syntactic_modifier(node, ModifierFlagsAsync)) flags |= FunctionFlagsAsync;
            break;
    }
    if (!data->body) flags |= FunctionFlagsInvalid;
    return flags;
}

template <class T, class F> INLINE u64 id_of(T* x, const F& fresh) {
    auto id = x->id.load();
    if (id == 0) {
        id = fresh();
        if (!many_checkers) x->id.v.store(id, std::memory_order_relaxed);
        else if (!x->id.compare_and_swap(0, id)) id = x->id.load();
    }
    return id;
}

NodeId get_node_id(Node* node) {
    return NodeId(id_of(node, [] { return next_node_id.add(1); }));
}

SymbolId get_symbol_id(Symbol* symbol) {
    return SymbolId(id_of(symbol, [] { return next_symbol_id.add(1); }));
}

template <class Counter> u64 IdBlocks::next(Counter& next_block) {
    if (next_id == last_id) {
        next_id = next_block.add(block_id_size) - block_id_size;
        last_id = next_id + block_id_size;
    }
    return next_id++ + block_id_offset;
}

NodeId NodeIdGenerator::get_node_id(Node* node) {
    return NodeId(id_of(node, [this] { return next(next_node_block_id); }));
}

SymbolId SymbolIdGenerator::get_symbol_id(Symbol* symbol) {
    return SymbolId(id_of(symbol, [this] { return next(next_symbol_block_id); }));
}

SymbolMap* get_symbol_table(P<SymbolMap>* data) {
    if (!(*data)) *data = new_symbol_table();
    return *data;
}

SymbolMap* get_members(Symbol* symbol, SymbolExtraArena* arena) {
    return get_symbol_table(&symbol->ensure_extra(arena)->members);
}

INLINE SymbolMap* get_exports(Symbol* symbol, SymbolExtraArena* arena) {
    return get_symbol_table(&symbol->ensure_extra(arena)->exports);
}

SymbolMap* get_locals(Node* container) { return get_symbol_table(&container->locals_container_data()->locals); }

bool node_is_missing(Node* node) {
    return !node || node->loc.pos() == node->loc.end() && node->loc.pos() >= 0 && node->kind != KindEndOfFile;
}

bool node_is_present(Node* node) { return !node_is_missing(node); }

bool node_is_synthesized(Node* node) {
    return position_is_synthesized(node->loc.pos()) || position_is_synthesized(node->loc.end());
}

bool position_is_synthesized(int pos) { return pos < 0; }
bool node_kind_is(Node* node, Slice<Kind> kinds) { return Slices::contains(kinds, node->kind); }
bool is_modifier(Node* node) { return is_modifier_kind(node->kind); }

bool is_compound_assignment(Kind token) {
    return token >= KindFirstCompoundAssignment && token <= KindLastCompoundAssignment;
}

bool is_assignment_expression(Node* node, bool exclude_compound_assignment) {
    if (node->kind == KindBinaryExpression) {
        auto expr = node->as_binary_expression();
        return (expr->operator_token->kind == KindEqualsToken
                || !exclude_compound_assignment && is_assignment_operator(expr->operator_token->kind))
            && is_left_hand_side_expression(expr->left);
    }
    return false;
}

Node* get_right_most_assigned_expression(Node* node) {
    while (is_assignment_expression(node, false)) node = node->as_binary_expression()->right;
    return node;
}

bool is_destructuring_assignment(Node* node) {
    if (is_assignment_expression(node, true)) {
        auto kind = node->as_binary_expression()->left->kind;
        return kind == KindObjectLiteralExpression || kind == KindArrayLiteralExpression;
    }
    return false;
}

bool is_binding_pattern(Node* node) {
    return node->kind == KindObjectBindingPattern || node->kind == KindArrayBindingPattern;
}

bool is_for_in_or_of_statement(Node* node) {
    return node && (node->kind == KindForInStatement || node->kind == KindForOfStatement);
}

bool is_assignment_target(Node* node) { return get_assignment_target(node) != nullptr; }

bool is_increment_or_decrement(Node* unary) {
    auto operator_ = unary->kind == KindPrefixUnaryExpression ? unary->as_prefix_unary_expression()->operator_
                                                              : unary->as_postfix_unary_expression()->operator_;
    return operator_ == KindPlusPlusToken || operator_ == KindMinusMinusToken;
}

Node* get_assignment_target(Node* node) {
    while (true) {
        auto parent = node->parent;
        switch (parent->kind) {
            case KindBinaryExpression:
                if (is_assignment_operator(parent->as_binary_expression()->operator_token->kind)
                    && parent->as_binary_expression()->left == node)
                    return parent;
                return nullptr;
            case KindPrefixUnaryExpression:
            case KindPostfixUnaryExpression: return is_increment_or_decrement(parent) ? parent : nullptr;
            case KindForInStatement: case KindForOfStatement:
                if (parent->initializer() == node) return parent;
                return nullptr;
            case KindParenthesizedExpression: case KindArrayLiteralExpression: case KindSpreadElement:
            case KindNonNullExpression: node = parent; break;
            case KindSpreadAssignment: node = parent->parent; break;
            case KindShorthandPropertyAssignment:
                if (parent->as_shorthand_property_assignment()->name() != node) return nullptr;
                node = parent->parent;
                break;
            case KindPropertyAssignment:
                if (parent->as_property_assignment()->name() == node) return nullptr;
                node = parent->parent;
                break;
            default: return nullptr;
        }
    }
}

bool is_logical_binary_operator(Kind token) { return token == KindBarBarToken || token == KindAmpersandAmpersandToken; }

bool is_logical_or_coalescing_binary_operator(Kind token) {
    return is_logical_binary_operator(token) || token == KindQuestionQuestionToken;
}

bool is_logical_or_coalescing_binary_expression(Node* expr) {
    return is_binary_expression(expr)
        && is_logical_or_coalescing_binary_operator(expr->as_binary_expression()->operator_token->kind);
}

bool is_logical_or_coalescing_assignment_expression(Node* expr) {
    return is_binary_expression(expr)
        && is_logical_or_coalescing_assignment_operator(expr->as_binary_expression()->operator_token->kind);
}

bool is_logical_expression(Node* node) {
    while (true)
        if (node->kind == KindParenthesizedExpression) node = node->expression();
        else if (node->kind == KindPrefixUnaryExpression
                 && node->as_prefix_unary_expression()->operator_ == KindExclamationToken)
            node = node->as_prefix_unary_expression()->operand;
        else return is_logical_or_coalescing_binary_expression(node);
}

bool is_accessor(Node* node) { return node->kind == KindGetAccessor || node->kind == KindSetAccessor; }

bool is_property_name_literal(Node* node) {
    return is_any<KindIdentifier, KindStringLiteral, KindNoSubstitutionTemplateLiteral, KindNumericLiteral>(node->kind);
}

bool is_entity_name(Node* node) { return node->kind == KindIdentifier || node->kind == KindQualifiedName; }

bool is_property_name(Node* node) {
    return is_any<KindIdentifier, KindPrivateIdentifier, KindStringLiteral, KindNumericLiteral,
                  KindComputedPropertyName>(node->kind);
}

bool is_identifier_name(Node* node) {
    auto parent = node->parent;
    switch (parent->kind) {
        case KindPropertyDeclaration: case KindPropertySignature: case KindMethodDeclaration: case KindMethodSignature:
        case KindGetAccessor: case KindSetAccessor: case KindEnumMember: case KindPropertyAssignment:
        case KindPropertyAccessExpression: return parent->name() == node;
        case KindQualifiedName: return parent->as_qualified_name()->right == node;
        case KindBindingElement: return parent->property_name() == node;
        case KindImportSpecifier: return parent->property_name() == node;
        case KindExportSpecifier: case KindJsxAttribute: case KindJsxSelfClosingElement: case KindJsxOpeningElement:
        case KindJsxClosingElement: return true;
    }
    return false;
}

bool is_push_or_unshift_identifier(Node* node) {
    auto text = node->text();
    return text == "push" || text == "unshift";
}

bool is_boolean_literal(Node* node) { return node->kind == KindTrueKeyword || node->kind == KindFalseKeyword; }
bool is_literal_expression(Node* node) { return is_literal_kind(node->kind); }

bool is_string_literal_like(Node* node) {
    return is_any<KindStringLiteral, KindNoSubstitutionTemplateLiteral>(node->kind);
}

bool is_string_or_numeric_literal_like(Node* node) { return is_string_literal_like(node) || is_numeric_literal(node); }

bool is_signed_numeric_literal(Node* node) {
    if (node->kind == KindPrefixUnaryExpression) {
        auto node2 = node->as_prefix_unary_expression();
        return (node2->operator_ == KindPlusToken || node2->operator_ == KindMinusToken)
            && is_numeric_literal(node2->operand);
    }
    return false;
}

bool is_optional_chain(Node* node) {
    if (node->flags & NodeFlagsOptionalChain) {
        if (is_any<KindPropertyAccessExpression, KindElementAccessExpression, KindCallExpression,
                   KindNonNullExpression>(node->kind))
            return true;
    }
    return false;
}

bool is_optional_chain_root(Node* node) {
    return is_optional_chain(node) && !is_non_null_expression(node) && node->question_dot_token();
}

bool is_outermost_optional_chain(Node* node) {
    auto parent = node->parent;
    return !is_optional_chain(parent) || is_optional_chain_root(parent) || node != parent->expression();
}

bool is_expression_of_optional_chain_root(Node* node) {
    return is_optional_chain_root(node->parent) && node->parent->expression() == node;
}

bool is_nullish_coalesce(Node* node) {
    return node->kind == KindBinaryExpression
        && node->as_binary_expression()->operator_token->kind == KindQuestionQuestionToken;
}

bool is_assertion_expression(Node* node) {
    auto kind = node->kind;
    return kind == KindTypeAssertionExpression || kind == KindAsExpression;
}

bool is_left_hand_side_expression_kind(Kind kind) {
    return is_any<KindPropertyAccessExpression, KindElementAccessExpression, KindNewExpression, KindCallExpression,
                  KindJsxElement, KindJsxSelfClosingElement, KindJsxFragment, KindTaggedTemplateExpression,
                  KindArrayLiteralExpression, KindParenthesizedExpression, KindObjectLiteralExpression,
                  KindClassExpression, KindFunctionExpression, KindIdentifier, KindPrivateIdentifier,
                  KindRegularExpressionLiteral, KindNumericLiteral, KindBigIntLiteral, KindStringLiteral,
                  KindNoSubstitutionTemplateLiteral, KindTemplateExpression, KindFalseKeyword, KindNullKeyword,
                  KindThisKeyword, KindTrueKeyword, KindSuperKeyword, KindNonNullExpression,
                  KindExpressionWithTypeArguments, KindMetaProperty, KindImportKeyword>(kind);
}

bool is_left_hand_side_expression(Node* node) {
    return is_left_hand_side_expression_kind(skip_partially_emitted_expressions(node)->kind);
}

bool is_unary_expression_kind(Kind kind) {
    if (is_any<KindPrefixUnaryExpression, KindPostfixUnaryExpression, KindDeleteExpression, KindTypeOfExpression,
               KindVoidExpression, KindAwaitExpression, KindTypeAssertionExpression>(kind))
        return true;
    return is_left_hand_side_expression_kind(kind);
}

bool is_expression_kind(Kind kind) {
    if (is_any<KindConditionalExpression, KindYieldExpression, KindArrowFunction, KindBinaryExpression,
               KindSpreadElement, KindAsExpression, KindOmittedExpression, KindPartiallyEmittedExpression,
               KindSatisfiesExpression>(kind))
        return true;
    return is_unary_expression_kind(kind);
}

bool is_expression(Node* node) { return is_expression_kind(skip_partially_emitted_expressions(node)->kind); }

bool is_comma_sequence(Node* node) {
    return node->kind == KindBinaryExpression && node->as_binary_expression()->operator_token->kind == KindCommaToken;
}

bool is_iteration_statement(Node* node, bool look_in_labeled_statements) {
    switch (node->kind) {
        case KindForStatement: case KindForInStatement: case KindForOfStatement: case KindDoStatement:
        case KindWhileStatement: return true;
        case KindLabeledStatement:
            return look_in_labeled_statements && is_iteration_statement(node->statement(), look_in_labeled_statements);
    }
    return false;
}

bool is_access_expression(Node* node) {
    return node->kind == KindPropertyAccessExpression || node->kind == KindElementAccessExpression;
}

constexpr bool is_function_like_declaration_kind(Kind kind) {
    return is_any<KindFunctionDeclaration, KindMethodDeclaration, KindConstructor, KindGetAccessor, KindSetAccessor,
                  KindFunctionExpression, KindArrowFunction>(kind);
}

bool is_function_like_declaration(Node* node) { return node && is_function_like_declaration_kind(node->kind); }

bool is_function_like_kind(Kind kind) {
    return is_any<KindMethodSignature, KindCallSignature, KindConstructSignature, KindIndexSignature, KindFunctionType,
                  KindConstructorType, KindFunctionDeclaration, KindMethodDeclaration, KindConstructor, KindGetAccessor,
                  KindSetAccessor, KindFunctionExpression, KindArrowFunction>(kind);
}

bool is_function_like(Node* node) { return node && is_function_like_kind(node->kind); }

bool is_function_like_or_class_static_block_declaration(Node* node) {
    return node && (is_function_like(node) || is_class_static_block_declaration(node));
}

bool is_function_or_source_file(Node* node) { return is_function_like(node) || is_source_file(node); }
bool is_class_like(Node* node) { return node->kind == KindClassDeclaration || node->kind == KindClassExpression; }

bool is_class_element(Node* node) {
    return is_any<KindConstructor, KindPropertyDeclaration, KindMethodDeclaration, KindGetAccessor, KindSetAccessor,
                  KindIndexSignature, KindClassStaticBlockDeclaration, KindSemicolonClassElement>(node->kind);
}

bool is_method_or_accessor(Node* node) {
    return is_any<KindMethodDeclaration, KindGetAccessor, KindSetAccessor>(node->kind);
}

bool is_private_identifier_class_element_declaration(Node* node) {
    return (is_property_declaration(node) || is_method_or_accessor(node)) && is_private_identifier(node->name());
}

bool is_object_literal_or_class_expression_method_or_accessor(Node* node) {
    auto kind = node->kind;
    return (kind == KindMethodDeclaration || kind == KindGetAccessor || kind == KindSetAccessor)
        && (node->parent->kind == KindObjectLiteralExpression || node->parent->kind == KindClassExpression);
}

bool is_object_literal_element(Node* node) {
    return is_any<KindPropertyAssignment, KindShorthandPropertyAssignment, KindSpreadAssignment, KindMethodDeclaration,
                  KindGetAccessor, KindSetAccessor>(node->kind);
}

bool is_object_literal_method(Node* node) {
    return node && node->kind == KindMethodDeclaration && node->parent->kind == KindObjectLiteralExpression;
}

bool is_auto_accessor_property_declaration(Node* node) {
    return is_property_declaration(node) && has_accessor_modifier(node);
}

bool is_parameter_property_declaration(Node* node, Node* parent) {
    return is_parameter_declaration(node) && has_syntactic_modifier(node, ModifierFlagsParameterPropertyModifier)
        && parent->kind == KindConstructor;
}

bool is_jsx_attribute_like(Node* node) { return is_jsx_attribute(node) || is_jsx_spread_attribute(node); }

constexpr bool is_declaration_statement_kind(Kind kind) {
    return is_any<KindFunctionDeclaration, KindMissingDeclaration, KindClassDeclaration, KindInterfaceDeclaration,
                  KindTypeAliasDeclaration, KindJSTypeAliasDeclaration, KindEnumDeclaration, KindModuleDeclaration,
                  KindImportDeclaration, KindJSImportDeclaration, KindImportEqualsDeclaration, KindExportDeclaration,
                  KindExportAssignment, KindNamespaceExportDeclaration>(kind);
}

bool is_declaration_statement(Node* node) { return is_declaration_statement_kind(node->kind); }

constexpr bool is_statement_kind_but_not_declaration_kind(Kind kind) {
    return is_any<KindBreakStatement, KindContinueStatement, KindDebuggerStatement, KindDoStatement,
                  KindExpressionStatement, KindEmptyStatement, KindForInStatement, KindForOfStatement, KindForStatement,
                  KindIfStatement, KindLabeledStatement, KindReturnStatement, KindSwitchStatement, KindThrowStatement,
                  KindTryStatement, KindVariableStatement, KindWhileStatement, KindWithStatement,
                  KindNotEmittedStatement>(kind);
}

u64 name_bit(u32 hash) { return u64(1) << (hash * 0x9E3779B1u >> 26); }

u64 assigned_name(Node* n, bool root) {
    while (n) {
        switch (n->kind) {
            case KindParenthesizedExpression: case KindNonNullExpression:
            case KindSatisfiesExpression: n = n->expression(); continue;
            case KindVariableDeclaration:
                if (is_for_in_statement(n->parent->parent)) return ~u64(0);
                n = n->name();
                continue;
            case KindBindingElement: n = n->name(); continue;
            case KindPropertyAccessExpression: n = root ? n->expression() : n->name(); continue;
            case KindElementAccessExpression:
                if (!root) return ~u64(0);
                n = n->expression();
                continue;
            case KindThisKeyword: return name_bit(1);
            case KindIdentifier: return name_bit(n->as_identifier()->text.a->h);
            default: return ~u64(0);
        }
    }
    return ~u64(0);
}

u64 names_in(Node* reference) {
    u64 names = 0;
    for (auto n = reference;; n = n->expression()) {
        switch (n->kind) {
            case KindParenthesizedExpression: case KindNonNullExpression: case KindSatisfiesExpression: continue;
            case KindPropertyAccessExpression:
                if (n->name()->kind != KindIdentifier) return ~u64(0);
                names |= name_bit(n->name()->as_identifier()->text.a->h);
                continue;
            case KindIdentifier: return names | name_bit(n->as_identifier()->text.a->h);
            case KindThisKeyword: return names;
            default: return ~u64(0);
        }
    }
}

bool is_statement(Node* node) {
    return is_statement_kind_but_not_declaration_kind(node->kind) || is_declaration_statement_kind(node->kind)
        || node->kind == KindBlock && is_block_statement(node);
}

bool is_block_statement(Node* node) {
    if (node->kind != KindBlock) return false;
    if (node->parent && (node->parent->kind == KindTryStatement || node->parent->kind == KindCatchClause)) return false;
    return !is_function_block(node);
}

bool is_function_block(Node* node) {
    return node && node->kind == KindBlock && node->parent && is_function_like(node->parent);
}

bool is_block_or_catch_scoped(Node* declaration) {
    return (get_combined_node_flags(declaration) & NodeFlagsBlockScoped)
        || is_catch_clause_variable_declaration_or_binding_element(declaration);
}

bool is_catch_clause_variable_declaration_or_binding_element(Node* declaration) {
    auto node = get_root_declaration(declaration);
    return node->kind == KindVariableDeclaration && node->parent->kind == KindCatchClause;
}

bool is_type_node_kind(Kind kind) {
    if (is_any<KindAnyKeyword, KindUnknownKeyword, KindNumberKeyword, KindBigIntKeyword, KindObjectKeyword,
               KindBooleanKeyword, KindStringKeyword, KindSymbolKeyword, KindVoidKeyword, KindUndefinedKeyword,
               KindNeverKeyword, KindIntrinsicKeyword, KindJSDocAllType, KindJSDocNullableType,
               KindJSDocNonNullableType, KindJSDocOptionalType, KindJSDocVariadicType>(kind))
        return true;
    return kind >= KindFirstTypeNode && kind <= KindLastTypeNode;
}

bool is_type_node(Node* node) { return is_type_node_kind(node->kind); }

bool is_jsdoc_type_assertion(Node* node) {
    if (!node || !is_parenthesized_expression(node) || !is_in_js_file(node)) return false;
    auto expr = node->expression();
    return is_as_expression(expr) && expr->type() && (expr->type()->flags & NodeFlagsReparsed);
}

bool is_prologue_directive(Node* node) {
    return node->kind == KindExpressionStatement && node->expression()->kind == KindStringLiteral;
}

bool is_outer_expression(Node* node, OuterExpressionKinds kinds) {
    switch (node->kind) {
        case KindParenthesizedExpression:
            return (kinds & OEKParentheses)
                && !((kinds & OEKExcludeJSDocTypeAssertion) && is_jsdoc_type_assertion(node));
        case KindTypeAssertionExpression:
        case KindAsExpression: return (kinds & OEKTypeAssertions) != OuterExpressionKinds(0);
        case KindSatisfiesExpression:
            return (kinds & (OEKExpressionsWithTypeArguments | OEKSatisfies)) != OuterExpressionKinds(0);
        case KindExpressionWithTypeArguments:
            return (kinds & OEKExpressionsWithTypeArguments) != OuterExpressionKinds(0);
        case KindNonNullExpression: return (kinds & OEKNonNullAssertions) != OuterExpressionKinds(0);
        case KindPartiallyEmittedExpression: return (kinds & OEKPartiallyEmittedExpressions) != OuterExpressionKinds(0);
        case KindBinaryExpression:
            switch (node->as_binary_expression()->operator_token->kind) {
                case KindEqualsToken: return (kinds & OEKAssignments) != OuterExpressionKinds(0);
                case KindCommaToken: return (kinds & OEKComma) != OuterExpressionKinds(0);
            }
            break;
    }
    return false;
}

Node* skip_outer_expressions(Node* node, OuterExpressionKinds kinds) {
    while (is_outer_expression(node, kinds))
        if (is_binary_expression(node)) node = node->as_binary_expression()->right;
        else node = node->expression();
    return node;
}

INLINE Node* skip_parentheses(Node* node) { return skip_outer_expressions(node, OEKParentheses); }

Node* skip_type_parentheses(Node* node) {
    while (is_parenthesized_type_node(node)) node = node->type();
    return node;
}

INLINE Node* skip_partially_emitted_expressions(Node* node) {
    return skip_outer_expressions(node, OEKPartiallyEmittedExpressions);
}

Node* walk_up_parenthesized_expressions(Node* node) {
    while (node && node->kind == KindParenthesizedExpression) node = node->parent;
    return node;
}

Node* walk_up_parenthesized_types(Node* node) {
    while (node && node->kind == KindParenthesizedType) node = node->parent;
    return node;
}

SourceFile* get_source_file_of_node(Node* node) {
    while (node) {
        if (node->kind == KindSourceFile) return node->as_source_file();
        node = node->parent;
    }
    return nullptr;
}

Func<bool(Node*)> new_parent_in_children_setter() {
    Anon1& state = *create<Anon1>();
    state.visit = own([=, &state](Node* node) mutable -> bool {
        if (state.parent) node->parent = state.parent;
        auto save_parent = state.parent;
        state.parent = node;
        node->for_each_child(state.visit);
        state.parent = save_parent;
        return false;
    });
    return state.visit;
}

void set_parent_in_children(Node* node) {
    Func<bool(Node*)> fn = as<Func<bool(Node*)>>(set_parent_in_children_pool.get());
    auto taken = fn;
    Defer give_back([&] { set_parent_in_children_pool.put(Any(taken)); });
    fn(node);
}

void set_imports_of_source_file(SourceFile* node, Slice<Node*> imports) { node->imports_ = imports; }

Node* find_ancestor_kind(Node* node, Kind kind) {
    while (node) {
        if (node->kind == kind) return node;
        node = node->parent;
    }
    return nullptr;
}

FindAncestorResult to_find_ancestor_result(bool b) {
    if (b) return FindAncestorTrue;
    return FindAncestorFalse;
}

bool is_node_descendant_of(Node* node, Node* ancestor) {
    while (node) {
        if (node == ancestor) return true;
        node = node->parent;
    }
    return false;
}

ModifierFlags modifier_to_flag(Kind token) {
    switch (token) {
        case KindStaticKeyword: return ModifierFlagsStatic; case KindPublicKeyword: return ModifierFlagsPublic;
        case KindProtectedKeyword: return ModifierFlagsProtected; case KindPrivateKeyword: return ModifierFlagsPrivate;
        case KindAbstractKeyword: return ModifierFlagsAbstract; case KindAccessorKeyword: return ModifierFlagsAccessor;
        case KindExportKeyword: return ModifierFlagsExport; case KindDeclareKeyword: return ModifierFlagsAmbient;
        case KindConstKeyword: return ModifierFlagsConst; case KindDefaultKeyword: return ModifierFlagsDefault;
        case KindAsyncKeyword: return ModifierFlagsAsync; case KindReadonlyKeyword: return ModifierFlagsReadonly;
        case KindOverrideKeyword: return ModifierFlagsOverride; case KindInKeyword: return ModifierFlagsIn;
        case KindOutKeyword: return ModifierFlagsOut; case KindDecorator: return ModifierFlagsDecorator;
    }
    return ModifierFlagsNone;
}

ModifierFlags modifiers_to_flags(Slice<Node*> modifiers) {
    ModifierFlags flags{};
    for (auto modifier : modifiers) flags |= modifier_to_flag(modifier->kind);
    return flags;
}

bool has_syntactic_modifier(Node* node, ModifierFlags flags) {
    return (node->modifier_flags() & flags) != ModifierFlags(0);
}

bool has_accessor_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsAccessor); }
bool has_static_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsStatic); }

bool is_static(Node* node) {
    return is_class_element(node) && has_static_modifier(node) || is_class_static_block_declaration(node);
}

bool can_have_symbol(Node* node) {
    return is_any<KindArrowFunction, KindBinaryExpression, KindBindingElement, KindCallExpression, KindCallSignature,
                  KindClassDeclaration, KindClassExpression, KindClassStaticBlockDeclaration, KindConstructor,
                  KindConstructorType, KindConstructSignature, KindElementAccessExpression, KindEnumDeclaration,
                  KindEnumMember, KindExportAssignment, KindExportDeclaration, KindExportSpecifier,
                  KindFunctionDeclaration, KindFunctionExpression, KindFunctionType, KindGetAccessor, KindImportClause,
                  KindImportEqualsDeclaration, KindImportSpecifier, KindIndexSignature, KindInterfaceDeclaration,
                  KindJSTypeAliasDeclaration, KindJsxAttribute, KindJsxAttributes, KindJsxSpreadAttribute,
                  KindMappedType, KindMethodDeclaration, KindMethodSignature, KindModuleDeclaration,
                  KindNamedTupleMember, KindNamespaceExport, KindNamespaceExportDeclaration, KindNamespaceImport,
                  KindNewExpression, KindNoSubstitutionTemplateLiteral, KindNumericLiteral, KindObjectLiteralExpression,
                  KindParameter, KindPropertyAccessExpression, KindPropertyAssignment, KindPropertyDeclaration,
                  KindPropertySignature, KindSetAccessor, KindShorthandPropertyAssignment, KindSourceFile,
                  KindSpreadAssignment, KindStringLiteral, KindTypeAliasDeclaration, KindTypeLiteral, KindTypeParameter,
                  KindVariableDeclaration>(node->kind);
}

bool can_have_illegal_decorators(Node* node) {
    return is_any<KindPropertyAssignment, KindShorthandPropertyAssignment, KindFunctionDeclaration, KindConstructor,
                  KindIndexSignature, KindClassStaticBlockDeclaration, KindMissingDeclaration, KindVariableStatement,
                  KindInterfaceDeclaration, KindTypeAliasDeclaration, KindEnumDeclaration, KindModuleDeclaration,
                  KindImportEqualsDeclaration, KindImportDeclaration, KindJSImportDeclaration,
                  KindNamespaceExportDeclaration, KindExportDeclaration, KindExportAssignment>(node->kind);
}

bool can_have_illegal_modifiers(Node* node) {
    return is_any<KindClassStaticBlockDeclaration, KindPropertyAssignment, KindShorthandPropertyAssignment,
                  KindMissingDeclaration, KindNamespaceExportDeclaration>(node->kind);
}

bool can_have_modifiers(Node* node) {
    return is_any<KindTypeParameter, KindParameter, KindPropertySignature, KindPropertyDeclaration, KindMethodSignature,
                  KindMethodDeclaration, KindConstructor, KindGetAccessor, KindSetAccessor, KindIndexSignature,
                  KindConstructorType, KindFunctionExpression, KindArrowFunction, KindClassExpression,
                  KindVariableStatement, KindFunctionDeclaration, KindClassDeclaration, KindInterfaceDeclaration,
                  KindTypeAliasDeclaration, KindEnumDeclaration, KindModuleDeclaration, KindImportEqualsDeclaration,
                  KindImportDeclaration, KindJSImportDeclaration, KindExportAssignment, KindExportDeclaration>(
        node->kind);
}

bool can_have_decorators(Node* node) {
    return is_any<KindParameter, KindPropertyDeclaration, KindMethodDeclaration, KindGetAccessor, KindSetAccessor,
                  KindClassExpression, KindClassDeclaration>(node->kind);
}

bool is_function_or_module_block(Node* node) {
    return is_source_file(node) || is_module_block(node) || is_block(node) && is_function_like(node->parent);
}

bool is_function_expression_or_arrow_function(Node* node) {
    return is_function_expression(node) || is_arrow_function(node);
}

bool for_each_return_statement(Node* body, Func<bool(Node*)> visitor) {
    auto traverse = [&](this auto& traverse, Node* node) -> bool {
        switch (node->kind) {
            case KindReturnStatement: return visitor(node);
            case KindCaseBlock: case KindBlock: case KindIfStatement: case KindDoStatement: case KindWhileStatement:
            case KindForStatement: case KindForInStatement: case KindForOfStatement: case KindWithStatement:
            case KindSwitchStatement: case KindCaseClause: case KindDefaultClause: case KindLabeledStatement:
            case KindTryStatement: case KindCatchClause: return node->for_each_child(traverse);
        }
        return false;
    };
    return traverse(body);
}

Node* get_root_declaration(Node* node) {
    while (node->kind == KindBindingElement) node = node->parent->parent;
    return node;
}

INLINE ModifierFlags get_combined_modifier_flags(Node* node) {
    if (node->kind == KindBindingElement || node->kind == KindVariableDeclaration
        || node->kind == KindVariableDeclarationList)
        return combined_modifier_flags(node);
    return node->modifier_flags();
}

ModifierFlags combined_modifier_flags(Node* node) {
    node = get_root_declaration(node);
    auto flags = node->modifier_flags();
    if (node->kind == KindVariableDeclaration) node = node->parent;
    if (node && node->kind == KindVariableDeclarationList) {
        flags |= node->modifier_flags();
        node = node->parent;
    }
    if (node && node->kind == KindVariableStatement) flags |= node->modifier_flags();
    return flags;
}

NodeFlags get_combined_node_flags(Node* node) {
    node = get_root_declaration(node);
    auto flags = node->flags;
    if (node->kind == KindVariableDeclaration) node = node->parent;
    if (node && node->kind == KindVariableDeclarationList) {
        flags |= node->flags;
        node = node->parent;
    }
    if (node && node->kind == KindVariableStatement) flags |= node->flags;
    return flags;
}

bool is_var_const(Node* node) { return (get_combined_node_flags(node) & NodeFlagsBlockScoped) == NodeFlagsConst; }

bool is_var_const_like(Node* node) {
    if (is_any<NodeFlagsConst, NodeFlagsUsing, NodeFlagsAwaitUsing>(get_combined_node_flags(node)
                                                                    & NodeFlagsBlockScoped))
        return true;
    return false;
}

bool is_import_meta(Node* node) {
    if (node->kind == KindMetaProperty)
        return node->as_meta_property()->keyword_token == KindImportKeyword
            && node->as_meta_property()->name()->text() == "meta";
    return false;
}

Node* walk_up_binding_elements_and_patterns(Node* binding) {
    auto node = binding->parent;
    while (is_binding_element(node->parent)) node = node->parent->parent;
    return node->parent;
}

bool is_source_file_js(SourceFile* file) {
    return file->script_kind == ScriptKindJS || file->script_kind == ScriptKindJSX;
}

bool is_in_js_file(Node* node) { return node && (node->flags & NodeFlagsJavaScriptFile); }

bool is_declaration(Node* node) {
    if (node->kind == KindTypeParameter) return node->parent != nullptr;
    return is_declaration_node(node);
}

bool is_declaration_name(Node* name) {
    return !is_source_file(name) && !is_binding_pattern(name) && is_declaration(name->parent)
        && name->parent->name() == name;
}

bool is_declaration_name_or_import_property_name(Node* name) {
    switch (name->parent->kind) {
        case KindImportSpecifier:
        case KindExportSpecifier: return is_identifier(name) || name->kind == KindStringLiteral;
        default: return is_declaration_name(name);
    }
}

bool is_external_module_import_equals_declaration(Node* node) {
    return node->kind == KindImportEqualsDeclaration
        && node->as_import_equals_declaration()->module_reference->kind == KindExternalModuleReference;
}

bool is_module_or_enum_declaration(Node* node) {
    return node->kind == KindModuleDeclaration || node->kind == KindEnumDeclaration;
}

bool is_literal_import_type_node(Node* node) {
    return is_import_type_node(node) && is_literal_type_node(node->as_import_type_node()->argument)
        && is_string_literal(node->as_import_type_node()->argument->as_literal_type_node()->literal);
}

bool is_jsx_tag_name(Node* node) {
    auto parent = node->parent;
    if (is_any<KindJsxOpeningElement, KindJsxClosingElement, KindJsxSelfClosingElement>(parent->kind))
        return parent->tag_name() == node;
    return false;
}

bool is_import_or_export_specifier(Node* node) { return is_import_specifier(node) || is_export_specifier(node); }
bool is_exports_identifier(Node* node) { return is_identifier(node) && node->text() == "exports"; }
bool is_module_identifier(Node* node) { return is_identifier(node) && node->text() == "module"; }
bool is_this_identifier(Node* node) { return is_identifier(node) && node->text() == "this"; }

bool is_this_parameter(Node* node) {
    return is_parameter_declaration(node) && node->name() && is_this_identifier(node->name());
}

bool is_bindable_static_access_expression(Node* node, bool exclude_this_keyword) {
    return is_property_access_expression(node)
        && (!exclude_this_keyword && node->expression()->kind == KindThisKeyword
            || is_identifier(node->name()) && is_bindable_static_name_expression(node->expression(), true))
        || is_bindable_static_element_access_expression(node, exclude_this_keyword);
}

bool is_bindable_static_element_access_expression(Node* node, bool exclude_this_keyword) {
    return is_literal_like_element_access(node)
        && (!exclude_this_keyword && node->expression()->kind == KindThisKeyword
            || is_entity_name_expression(node->expression())
            || is_bindable_static_access_expression(node->expression(), true));
}

bool is_prototype_access(Node* node) {
    if (is_bindable_static_access_expression(node, false)) {
        if (auto name = get_element_or_property_access_name(node); name) return name->text() == "prototype";
    }
    return false;
}

bool is_literal_like_element_access(Node* node) {
    return is_element_access_expression(node)
        && is_string_or_numeric_literal_like(node->as_element_access_expression()->argument_expression);
}

bool is_bindable_static_name_expression(Node* node, bool exclude_this_keyword) {
    return is_entity_name_expression(node) || is_bindable_static_access_expression(node, exclude_this_keyword);
}

Node* get_element_or_property_access_name(Node* node) {
    switch (node->kind) {
        case KindPropertyAccessExpression:
            if (is_identifier(node->name())) return node->name();
            return nullptr;
        case KindElementAccessExpression:
            if (auto arg = skip_parentheses(node->as_element_access_expression()->argument_expression);
                is_string_or_numeric_literal_like(arg))
                return arg;
            return nullptr;
    }
    panic(Str("Unhandled case in GetElementOrPropertyAccessName"));
}

bool is_expression_with_type_arguments_in_class_extends_clause(Node* node) {
    return try_get_class_extending_expression_with_type_arguments(node) != nullptr;
}

Node* try_get_class_extending_expression_with_type_arguments(Node* node) {
    if (!is_expression_with_type_arguments(node)) return nullptr;
    auto [cls, is_implements] = try_get_class_implementing_or_extending_heritage_clause_element(node);
    if (cls && !is_implements) return cls;
    return nullptr;
}

Tup2<Node*, bool> try_get_class_implementing_or_extending_heritage_clause_element(Node* node) {
    if ((is_expression_with_type_arguments(node) || is_type_reference_node(node)) && is_heritage_clause(node->parent)
        && is_class_like(node->parent->parent)) {
        return {node->parent->parent, node->parent->as_heritage_clause()->token == KindImplementsKeyword};
    }
    return {nullptr, false};
}

Node* get_name_of_declaration(Node* declaration) {
    if (!declaration) return nullptr;
    if (auto non_assigned_name = get_non_assigned_name_of_declaration(declaration)) return non_assigned_name;
    if (is_function_expression(declaration) || is_arrow_function(declaration) || is_class_expression(declaration))
        return get_assigned_name(declaration);
    return nullptr;
}

Node* get_non_assigned_name_of_declaration(Node* declaration) {
    switch (declaration->kind) {
        case KindBinaryExpression: case KindCallExpression: {
            switch (get_assignment_declaration_kind(declaration)) {
                case JSDeclarationKindProperty: case JSDeclarationKindThisProperty:
                case JSDeclarationKindExportsProperty: {
                    auto left = declaration->as_binary_expression()->left;
                    if (auto name = get_element_or_property_access_name(left); name) return name;
                    return left;
                }
                case JSDeclarationKindObjectDefinePropertyValue:
                case JSDeclarationKindObjectDefinePropertyExports: return declaration->arguments()[1];
            }
            return nullptr;
        }
        case KindExportAssignment: {
            if (auto expr = declaration->expression(); is_identifier(expr)) return expr;
            return nullptr;
        }
    }
    return declaration->name();
}

Node* get_assigned_name(Node* node) {
    auto parent = node->parent;
    if (parent) {
        switch (parent->kind) {
            case KindPropertyAssignment: return parent->as_property_assignment()->name();
            case KindBindingElement: return parent->as_binding_element()->name();
            case KindBinaryExpression: {
                if (node == parent->as_binary_expression()->right) {
                    auto left = parent->as_binary_expression()->left;
                    switch (left->kind) {
                        case KindIdentifier: return left;
                        case KindPropertyAccessExpression: return left->as_property_access_expression()->name();
                        case KindElementAccessExpression: {
                            auto arg = skip_parentheses(left->as_element_access_expression()->argument_expression);
                            if (is_string_or_numeric_literal_like(arg)) return arg;
                            break;
                        }
                    }
                }
                break;
            }
            case KindVariableDeclaration: {
                auto name = parent->as_variable_declaration()->name();
                if (is_identifier(name)) return name;
                break;
            }
        }
    }
    return nullptr;
}

JSDeclarationKind get_assignment_declaration_kind(Node* node) {
    switch (node->kind) {
        case KindBinaryExpression: {
            auto bin = node->as_binary_expression();
            if (bin->operator_token->kind == KindEqualsToken && is_access_expression(bin->left)) {
                if (is_in_js_file(bin->left)) {
                    if (is_module_exports_access_expression(bin->left) && !is_exports_identifier(bin->right))
                        return JSDeclarationKindModuleExports;
                    if ((is_module_exports_access_expression(bin->left->expression())
                         || is_exports_identifier(bin->left->expression()))
                        && get_element_or_property_access_name(bin->left)) {
                        return JSDeclarationKindExportsProperty;
                    }
                    if (bin->left->expression()->kind == KindThisKeyword) return JSDeclarationKindThisProperty;
                }
                if (bin->left->kind == KindPropertyAccessExpression
                        && is_entity_name_expression_ex(bin->left->expression(), is_in_js_file(bin->left))
                        && is_identifier(bin->left->name())
                    || bin->left->kind == KindElementAccessExpression
                        && is_entity_name_expression_ex(bin->left->expression(), is_in_js_file(bin->left))) {
                    return JSDeclarationKindProperty;
                }
            }
            break;
        }
        case KindCallExpression: {
            if (is_in_js_file(node) && is_bindable_object_define_property_call(node)) {
                auto entity_name = node->arguments()[0];
                if (is_exports_identifier(entity_name) || is_module_exports_access_expression(entity_name))
                    return JSDeclarationKindObjectDefinePropertyExports;
                return JSDeclarationKindObjectDefinePropertyValue;
            }
            break;
        }
    }
    return JSDeclarationKindNone;
}

bool is_bindable_object_define_property_call(Node* node) {
    if (auto args = node->arguments(); len(args) == 3) {
        if (auto expr = node->expression(); is_property_access_expression(expr) && is_identifier(expr->expression())
            && expr->expression()->text() == "Object" && expr->name()->text() == "defineProperty"
            && is_string_or_numeric_literal_like(args[1]) && is_bindable_static_name_expression(args[0], true)) {
            return true;
        }
    }
    return false;
}

INLINE bool has_dynamic_name(Node* declaration) {
    auto name = get_name_of_declaration(declaration);
    return name && is_dynamic_name(name);
}

bool is_dynamic_name(Node* name) {
    Node* expr{};
    switch (name->kind) {
        case KindComputedPropertyName: expr = name->expression(); break;
        case KindElementAccessExpression:
            expr = skip_parentheses(name->as_element_access_expression()->argument_expression);
            break;
        default: return false;
    }
    return !is_string_or_numeric_literal_like(expr) && !is_signed_numeric_literal(expr);
}

bool is_entity_name_expression(Node* node) { return is_entity_name_expression_ex(node, false); }

bool is_entity_name_expression_ex(Node* node, bool allow_js) {
    return is_identifier(node) || is_property_access_entity_name_expression(node, allow_js)
        || allow_js && (node->kind == KindThisKeyword || is_element_access_entity_name_expression(node, allow_js));
}

bool is_property_access_entity_name_expression(Node* node, bool allow_js) {
    return is_property_access_expression(node) && is_identifier(node->name())
        && is_entity_name_expression_ex(node->expression(), allow_js);
}

bool is_element_access_entity_name_expression(Node* node, bool allow_js) {
    return is_element_access_expression(node)
        && is_string_or_numeric_literal_like(node->as_element_access_expression()->argument_expression)
        && is_entity_name_expression_ex(node->expression(), allow_js);
}

bool is_dotted_name(Node* node) {
    switch (node->kind) {
        case KindIdentifier: case KindThisKeyword: case KindSuperKeyword: case KindMetaProperty: return true;
        case KindPropertyAccessExpression: case KindParenthesizedExpression: return is_dotted_name(node->expression());
    }
    return false;
}

bool is_ambient_module(Node* node) {
    return is_module_declaration(node)
        && (node->as_module_declaration()->name()->kind == KindStringLiteral || is_global_scope_augmentation(node));
}

bool is_ambient_module_symbol_name(Str s) {
    auto [_1, ok] = try_get_ambient_module_name_from_symbol_name(s);
    return ok;
}

Tup2<Str, bool> try_get_ambient_module_name_from_symbol_name(Str s) {
    if (Strings::has_prefix(s, "\"") && Strings::has_suffix(s, "\"")) return {s.sub(1, len(s) - 1), true};
    Str pattern_prefix = internal_symbol_name_prefix + "\"";
    auto [rest, ok] = Strings::cut_prefix(s, pattern_prefix);
    if (!ok) return {"", false};
    auto marker_index = Strings::last_index(rest, "\"pattern@");
    if (marker_index < 1) return {"", false};
    return {rest.to(marker_index), true};
}

bool is_external_module(SourceFile* file) { return file->external_module_indicator != nullptr; }

bool is_external_or_commonjs_module(SourceFile* file) {
    return file->external_module_indicator || file->commonjs_module_indicator;
}

bool is_effective_external_module(SourceFile* node, CompilerOptions* compiler_options) {
    return is_external_module(node)
        || is_commonjs_containing_module_kind(compiler_options->get_emit_module_kind())
        && node->commonjs_module_indicator;
}

bool is_commonjs_containing_module_kind(ModuleKind kind) {
    return kind == ModuleKindCommonJS || ModuleKindNode16 <= kind && kind <= ModuleKindNodeNext;
}

bool is_global_scope_augmentation(Node* node) {
    return is_module_declaration(node) && node->as_module_declaration()->keyword == KindGlobalKeyword;
}

bool is_module_augmentation_external(Node* node) {
    switch (node->parent->kind) {
        case KindSourceFile: return is_external_module(node->parent->as_source_file());
        case KindModuleBlock: {
            auto grand_parent = node->parent->parent;
            return is_ambient_module(grand_parent) && is_source_file(grand_parent->parent)
                && !is_external_module(grand_parent->parent->as_source_file());
        }
    }
    return false;
}

bool is_module_with_string_literal_name(Node* node) {
    return is_module_declaration(node) && node->name()->kind == KindStringLiteral;
}

Node* get_containing_class(Node* node) { return find_ancestor(node->parent, is_class_like); }

Slice<Node*> get_extends_heritage_clause_elements(Node* node) {
    return get_heritage_elements(node, KindExtendsKeyword);
}

Slice<Node*> get_implements_heritage_clause_elements(Node* node) {
    return get_heritage_elements(node, KindImplementsKeyword);
}

Slice<Node*> get_heritage_elements(Node* node, Kind kind) {
    if (auto clause = get_heritage_clause(node, kind)) return clause->as_heritage_clause()->types->nodes;
    return nullptr;
}

Node* get_heritage_clause_element_name(Node* node) {
    if (is_type_reference_node(node)) return node->as_type_reference_node()->type_name;
    return node->as_expression_with_type_arguments()->expression;
}

bool is_name_of_heritage_clause_type_reference(Node* node) {
    while (is_qualified_name(node->parent)) node = node->parent;
    return is_type_reference_node(node->parent) && node->parent->as_type_reference_node()->type_name == node
        && is_heritage_clause(node->parent->parent);
}

Node* get_heritage_clause(Node* node, Kind kind) {
    if (auto clauses = get_heritage_clauses(node)) {
        for (auto clause : clauses->nodes)
            if (clause->as_heritage_clause()->token == kind) return clause;
    }
    return nullptr;
}

NodeList* get_heritage_clauses(Node* node) {
    switch (node->kind) {
        case KindClassDeclaration: return node->as_class_declaration()->heritage_clauses;
        case KindClassExpression: return node->as_class_expression()->heritage_clauses;
        case KindInterfaceDeclaration: return node->as_interface_declaration()->heritage_clauses;
    }
    return nullptr;
}

bool is_part_of_type_query(Node* node) {
    while (node->kind == KindQualifiedName || node->kind == KindIdentifier) node = node->parent;
    return node->kind == KindTypeQuery;
}

bool is_part_of_parameter_declaration(Node* node) { return get_root_declaration(node)->kind == KindParameter; }

bool is_in_top_level_context(Node* node) {
    if (is_identifier(node)) {
        auto parent = node->parent;
        if ((is_class_declaration(parent) || is_function_declaration(parent)) && parent->name() == node) node = parent;
    }
    return is_source_file(get_this_container(node, true, false));
}

Node* get_this_container(Node* node, bool include_arrow_functions, bool include_class_computed_property_name) {
    while (true) {
        node = node->parent;
        if (!node) panic(Str("nil parent in getThisContainer"));
        switch (node->kind) {
            case KindComputedPropertyName:
                if (include_class_computed_property_name && is_class_like(node->parent->parent)) return node;
                node = node->parent->parent;
                break;
            case KindDecorator:
                if (node->parent->kind == KindParameter && is_class_element(node->parent->parent))
                    node = node->parent->parent;
                else if (is_class_element(node->parent)) node = node->parent;
                break;
            case KindArrowFunction:
                if (include_arrow_functions) return node;
                break;
            case KindFunctionDeclaration: case KindFunctionExpression: case KindModuleDeclaration:
            case KindClassStaticBlockDeclaration: case KindPropertyDeclaration: case KindPropertySignature:
            case KindMethodDeclaration: case KindMethodSignature: case KindConstructor: case KindGetAccessor:
            case KindSetAccessor: case KindCallSignature: case KindConstructSignature: case KindIndexSignature:
            case KindEnumDeclaration: case KindSourceFile: return node;
        }
    }
}

Node* get_immediately_invoked_function_expression(Node* fn) {
    if (is_function_expression_or_arrow_function(fn)) {
        auto prev = fn;
        auto parent = fn->parent;
        while (is_parenthesized_expression(parent)) {
            prev = parent;
            parent = parent->parent;
        }
        if (is_call_expression(parent) && parent->expression() == prev) return parent;
    }
    return nullptr;
}

bool is_enum_const(Node* node) { return (get_combined_modifier_flags(node) & ModifierFlagsConst) != ModifierFlags(0); }
bool expression_is_alias(Node* node) { return is_entity_name_expression(node) || is_class_expression(node); }

bool is_instance_of_expression(Node* node) {
    return is_binary_expression(node) && node->as_binary_expression()->operator_token->kind == KindInstanceOfKeyword;
}

bool is_any_import_or_re_export(Node* node) { return is_import_node(node) || is_export_declaration(node); }

bool is_import_node(Node* node) {
    return is_any_import_syntax(node) || node_kind_is(node, few<Kind>(KindJSImportDeclaration));
}

bool is_any_import_syntax(Node* node) {
    return node_kind_is(node, few<Kind>(KindImportDeclaration, KindImportEqualsDeclaration));
}

bool is_json_source_file(SourceFile* file) { return file->script_kind == ScriptKindJSON; }
bool is_in_json_file(Node* node) { return (node->flags & NodeFlagsJsonFile) != NodeFlags(0); }

Node* get_external_module_name(Node* node) {
    switch (node->kind) {
        case KindImportDeclaration: case KindJSImportDeclaration:
        case KindExportDeclaration: return node->module_specifier();
        case KindImportEqualsDeclaration:
            if (node->as_import_equals_declaration()->module_reference->kind == KindExternalModuleReference)
                return node->as_import_equals_declaration()->module_reference->expression();
            return nullptr;
        case KindImportType: return get_import_type_node_literal(node);
        case KindCallExpression: return first_or_nil(node->arguments());
        case KindModuleDeclaration:
            if (is_string_literal(node->as_module_declaration()->name())) return node->as_module_declaration()->name();
            return nullptr;
    }
    panic(Str("Unhandled case in getExternalModuleName"));
}

bool has_import_attributes(Node* node) {
    return is_any<KindImportDeclaration, KindJSImportDeclaration, KindExportDeclaration, KindImportType>(node->kind);
}

Node* get_import_attributes(Node* node) {
    switch (node->kind) {
        case KindImportDeclaration: case KindJSImportDeclaration: return node->as_import_declaration()->attributes;
        case KindExportDeclaration: return node->as_export_declaration()->attributes;
        case KindImportType: return node->as_import_type_node()->attributes;
    }
    panic(Str("Unhandled case in getImportAttributes: ") + Ast::kind_string(node->kind));
}

Node* get_import_type_node_literal(Node* node) {
    if (is_import_type_node(node)) {
        if (auto import_type_node = node->as_import_type_node(); is_literal_type_node(import_type_node->argument)) {
            auto literal_type_node = import_type_node->argument->as_literal_type_node();
            if (is_string_literal(literal_type_node->literal)) return literal_type_node->literal;
        }
    }
    return nullptr;
}

bool is_expression_node(Node* node) {
    switch (node->kind) {
        case KindSuperKeyword: case KindNullKeyword: case KindTrueKeyword: case KindFalseKeyword:
        case KindRegularExpressionLiteral: case KindArrayLiteralExpression: case KindObjectLiteralExpression:
        case KindPropertyAccessExpression: case KindElementAccessExpression: case KindCallExpression:
        case KindNewExpression: case KindTaggedTemplateExpression: case KindAsExpression:
        case KindTypeAssertionExpression: case KindSatisfiesExpression: case KindNonNullExpression:
        case KindParenthesizedExpression: case KindFunctionExpression: case KindClassExpression: case KindArrowFunction:
        case KindVoidExpression: case KindDeleteExpression: case KindTypeOfExpression: case KindPrefixUnaryExpression:
        case KindPostfixUnaryExpression: case KindBinaryExpression: case KindConditionalExpression:
        case KindSpreadElement: case KindTemplateExpression: case KindOmittedExpression: case KindJsxElement:
        case KindJsxSelfClosingElement: case KindJsxFragment: case KindYieldExpression:
        case KindAwaitExpression: return true;
        case KindMetaProperty: return !is_import_call(node->parent) || node->parent->expression() != node;
        case KindExpressionWithTypeArguments: return !is_heritage_clause(node->parent);
        case KindQualifiedName:
            while (node->parent->kind == KindQualifiedName) node = node->parent;
            return is_type_query_node(node->parent) || is_jsdoc_link_like(node->parent)
                || is_jsdoc_name_reference(node->parent) || is_jsx_tag_name(node);
        case KindPrivateIdentifier:
            return is_binary_expression(node->parent) && node->parent->as_binary_expression()->left == node
                && node->parent->as_binary_expression()->operator_token->kind == KindInKeyword;
        case KindIdentifier:
            if (is_type_query_node(node->parent) || is_jsdoc_link_like(node->parent)
                || is_jsdoc_name_reference(node->parent) || is_jsx_tag_name(node))
                return true;
            [[fallthrough]];
        case KindNumericLiteral: case KindBigIntLiteral: case KindStringLiteral: case KindNoSubstitutionTemplateLiteral:
        case KindThisKeyword: return is_in_expression_context(node);
        default: return false;
    }
}

bool is_in_expression_context(Node* node) {
    auto parent = node->parent;
    switch (parent->kind) {
        case KindVariableDeclaration: case KindParameter: case KindPropertyDeclaration: case KindPropertySignature:
        case KindEnumMember: case KindPropertyAssignment: case KindBindingElement: return parent->initializer() == node;
        case KindExpressionStatement: case KindIfStatement: case KindDoStatement: case KindWhileStatement:
        case KindReturnStatement: case KindWithStatement: case KindSwitchStatement: case KindCaseClause:
        case KindDefaultClause: case KindThrowStatement: case KindTypeAssertionExpression: case KindAsExpression:
        case KindTemplateSpan: case KindComputedPropertyName:
        case KindSatisfiesExpression: return parent->expression() == node;
        case KindForStatement: {
            auto s = parent->as_for_statement();
            return s->initializer == node && s->initializer->kind != KindVariableDeclarationList || s->condition == node
                || s->incrementor == node;
        }
        case KindForInStatement: case KindForOfStatement: {
            auto s = parent->as_for_in_or_of_statement();
            return s->initializer == node && s->initializer->kind != KindVariableDeclarationList
                || s->expression == node;
        }
        case KindDecorator: case KindJsxExpression: case KindJsxSpreadAttribute: case KindSpreadAssignment: return true;
        case KindExpressionWithTypeArguments: return parent->expression() == node && !is_part_of_type_node(parent);
        case KindShorthandPropertyAssignment:
            return parent->as_shorthand_property_assignment()->object_assignment_initializer == node;
        case KindFunctionExpression: case KindClassExpression: return parent->name() != node;
        default: return is_expression_node(parent);
    }
}

bool is_part_of_type_node(Node* node) {
    auto kind = node->kind;
    if (kind >= KindFirstTypeNode && kind <= KindLastTypeNode) return true;
    switch (node->kind) {
        case KindAnyKeyword: case KindUnknownKeyword: case KindNumberKeyword: case KindBigIntKeyword:
        case KindStringKeyword: case KindBooleanKeyword: case KindSymbolKeyword: case KindObjectKeyword:
        case KindUndefinedKeyword: case KindNullKeyword: case KindNeverKeyword: return true;
        case KindVoidKeyword: return node->parent->kind != KindVoidExpression;
        case KindExpressionWithTypeArguments: return is_part_of_type_expression_with_type_arguments(node);
        case KindTypeParameter: return node->parent->kind == KindMappedType || node->parent->kind == KindInferType;
        case KindIdentifier: {
            auto parent = node->parent;
            if (is_qualified_name(parent) && parent->as_qualified_name()->right == node)
                return is_part_of_type_node_in_parent(parent);
            if (is_property_access_expression(parent) && parent->as_property_access_expression()->name() == node)
                return is_part_of_type_node_in_parent(parent);
            return is_part_of_type_node_in_parent(node);
        }
        case KindQualifiedName: case KindPropertyAccessExpression:
        case KindThisKeyword: return is_part_of_type_node_in_parent(node);
    }
    return false;
}

bool is_part_of_type_node_in_parent(Node* node) {
    auto parent = node->parent;
    if (parent->kind == KindTypeQuery) return false;
    if (parent->kind == KindImportType) return !parent->as_import_type_node()->is_type_of;
    if (parent->kind >= KindFirstTypeNode && parent->kind <= KindLastTypeNode) return true;
    switch (parent->kind) {
        case KindExpressionWithTypeArguments: return is_part_of_type_expression_with_type_arguments(parent);
        case KindTypeParameter: return node == parent->as_type_parameter_declaration()->constraint;
        case KindVariableDeclaration: case KindParameter: case KindPropertyDeclaration: case KindPropertySignature:
        case KindFunctionDeclaration: case KindFunctionExpression: case KindArrowFunction: case KindConstructor:
        case KindMethodDeclaration: case KindMethodSignature: case KindGetAccessor: case KindSetAccessor:
        case KindCallSignature: case KindConstructSignature: case KindIndexSignature:
        case KindTypeAssertionExpression: return node == parent->type();
        case KindCallExpression: case KindNewExpression:
        case KindTaggedTemplateExpression: return Slices::contains(parent->type_arguments(), node);
    }
    return false;
}

bool is_part_of_type_expression_with_type_arguments(Node* node) {
    auto parent = node->parent;
    return is_heritage_clause(parent)
        && (!is_class_like(parent->parent) || parent->as_heritage_clause()->token == KindImplementsKeyword);
}

bool is_jsdoc_link_like(Node* node) {
    return node_kind_is(node, few<Kind>(KindJSDocLink, KindJSDocLinkCode, KindJSDocLinkPlain));
}

bool is_import_call(Node* node) {
    if (!is_call_expression(node)) return false;
    auto e = node->expression();
    return e->kind == KindImportKeyword || is_import_phase_meta_property(e);
}

INLINE bool is_import_phase_meta_property(Node* node) {
    return is_import_defer_meta_property(node) || is_import_source_meta_property(node);
}

bool is_import_defer_meta_property(Node* node) { return is_import_meta_property(node, "defer"); }
bool is_import_source_meta_property(Node* node) { return is_import_meta_property(node, "source"); }

bool is_import_meta_property(Node* node, Str name) {
    return is_meta_property(node) && rarely([=] {
               return node->as_meta_property()->keyword_token == KindImportKeyword
                   && node->as_meta_property()->name()->text() == name;
           });
}

bool is_source_phase_import(Node* node) {
    if (is_import_declaration(node)) {
        auto clause = node->as_import_declaration()->import_clause;
        return clause && clause->as_import_clause()->phase_modifier == KindSourceKeyword;
    }
    return is_source_phase_import_call(node);
}

bool is_source_phase_import_call(Node* node) {
    return is_call_expression(node) && is_import_source_meta_property(node->expression());
}

bool is_computed_non_literal_name(Node* name) {
    return is_computed_property_name(name) && !is_string_or_numeric_literal_like(name->expression());
}

bool is_question_token(Node* node) { return node && node->kind == KindQuestionToken; }

Str entity_name_to_string(Node* name, Func<Str(Node*)> get_text_of_node) {
    switch (name->kind) {
        case KindThisKeyword: return "this";
        case KindIdentifier: case KindPrivateIdentifier:
            if (node_is_synthesized(name) || get_text_of_node == nullptr) return name->text();
            return get_text_of_node(name);
        case KindQualifiedName:
            return entity_name_to_string(name->as_qualified_name()->left, get_text_of_node) + "."
                + entity_name_to_string(name->as_qualified_name()->right, get_text_of_node);
        case KindPropertyAccessExpression:
            return entity_name_to_string(name->expression(), get_text_of_node) + "."
                + entity_name_to_string(name->as_property_access_expression()->name(), get_text_of_node);
        case KindJsxNamespacedName:
            return entity_name_to_string(name->as_jsx_namespaced_name()->namespace_, get_text_of_node) + ":"
                + entity_name_to_string(name->as_jsx_namespaced_name()->name(), get_text_of_node);
    }
    panic(Str("Unhandled case in EntityNameToString"));
}

Str get_text_of_property_name(Node* name) {
    auto [text, _1] = try_get_text_of_property_name(name);
    return text;
}

Tup2<Str, bool> try_get_text_of_property_name(Node* name) {
    switch (name->kind) {
        case KindIdentifier: case KindPrivateIdentifier: case KindStringLiteral: case KindNumericLiteral:
        case KindBigIntLiteral: case KindNoSubstitutionTemplateLiteral: return {name->text(), true};
        case KindComputedPropertyName:
            if (is_string_or_numeric_literal_like(name->expression())) return {name->expression()->text(), true};
            break;
        case KindJsxNamespacedName:
            return {name->as_jsx_namespaced_name()->namespace_->text() + ":" + name->name()->text(), true};
    }
    return {"", false};
}

bool is_jsdoc_node(Node* node) { return node->kind >= KindFirstJSDocNode && node->kind <= KindLastJSDocNode; }

Node* get_new_target_container(Node* node) {
    if (auto container = get_this_container(node, false, false)) {
        if (is_any<KindConstructor, KindFunctionDeclaration, KindFunctionExpression>(container->kind)) return container;
    }
    return nullptr;
}

Node* get_enclosing_block_scope_container(Node* node) {
    return find_ancestor(node->parent, [&](Node* current) { return is_block_scope(current, current->parent); });
}

bool is_block_scope(Node* node, Node* parent_node) {
    switch (node->kind) {
        case KindSourceFile: case KindCaseBlock: case KindCatchClause: case KindModuleDeclaration:
        case KindForStatement: case KindForInStatement: case KindForOfStatement: case KindConstructor:
        case KindMethodDeclaration: case KindGetAccessor: case KindSetAccessor: case KindFunctionDeclaration:
        case KindFunctionExpression: case KindArrowFunction: case KindPropertyDeclaration:
        case KindClassStaticBlockDeclaration: return true;
        case KindBlock: return !is_function_like_or_class_static_block_declaration(parent_node);
    }
    return false;
}

bool is_property_access_or_qualified_name(Node* node) {
    return node->kind == KindPropertyAccessExpression || node->kind == KindQualifiedName;
}

Slice<Node*> push_ancestor(Slice<Node*> ancestors, Node* parent) { return append(ancestors, parent); }

Tup2<Slice<Node*>, Node*> pop_ancestor(Slice<Node*> ancestors, Node* node) {
    if (len(ancestors) == 0) return {nullptr, node->parent};
    auto n = len(ancestors) - 1;
    return {ancestors.to(n), ancestors[n]};
}

ModuleInstanceState get_module_instance_state(Node* node) { return get_module_instance_state(node, nullptr, nullptr); }

ModuleInstanceState get_module_instance_state(Node* node, Slice<Node*> ancestors,
                                              HashMap<NodeId, ModuleInstanceState> visited) {
    auto module = node->as_module_declaration();
    if (module->BodyBase::body)
        return get_module_instance_state_cached(module->BodyBase::body, push_ancestor(ancestors, node), visited);
    else return ModuleInstanceStateInstantiated;
}

ModuleInstanceState get_module_instance_state_cached(Node* node, Slice<Node*> ancestors,
                                                     HashMap<NodeId, ModuleInstanceState> visited) {
    if (visited == nullptr) visited = make_map<NodeId, ModuleInstanceState>();
    auto node_id = get_node_id(node);
    if (auto [cached, ok] = visited.find(node_id); ok) {
        if (cached != ModuleInstanceStateUnknown) return cached;
        return ModuleInstanceStateNonInstantiated;
    }
    visited.set(node_id, ModuleInstanceStateUnknown);
    auto result = get_module_instance_state_worker(node, ancestors, visited);
    visited.set(node_id, result);
    return result;
}

ModuleInstanceState get_module_instance_state_worker(Node* node, Slice<Node*> ancestors,
                                                     HashMap<NodeId, ModuleInstanceState> visited) {
    switch (node->kind) {
        case KindInterfaceDeclaration: case KindTypeAliasDeclaration:
        case KindJSTypeAliasDeclaration: return ModuleInstanceStateNonInstantiated;
        case KindEnumDeclaration:
            if (is_enum_const(node)) return ModuleInstanceStateConstEnumOnly;
            break;
        case KindImportDeclaration: case KindJSImportDeclaration: case KindImportEqualsDeclaration:
            if (!has_syntactic_modifier(node, ModifierFlagsExport)) return ModuleInstanceStateNonInstantiated;
            break;
        case KindExportDeclaration: {
            auto decl = node->as_export_declaration();
            if (!decl->module_specifier && decl->export_clause && decl->export_clause->kind == KindNamedExports) {
                ModuleInstanceState state = ModuleInstanceStateNonInstantiated;
                ancestors = push_ancestor(ancestors, node);
                ancestors = push_ancestor(ancestors, decl->export_clause);
                for (auto specifier : decl->export_clause->elements()) {
                    auto specifier_state = get_module_instance_state_for_alias_target(specifier, ancestors, visited);
                    if (specifier_state > state) state = specifier_state;
                    if (state == ModuleInstanceStateInstantiated) return state;
                }
                return state;
            }
            break;
        }
        case KindModuleBlock: {
            ModuleInstanceState state = ModuleInstanceStateNonInstantiated;
            ancestors = push_ancestor(ancestors, node);
            node->for_each_child([&](Node* n) -> bool {
                auto child_state = get_module_instance_state_cached(n, ancestors, visited);
                switch (child_state) {
                    case ModuleInstanceStateNonInstantiated: return false;
                    case ModuleInstanceStateConstEnumOnly: state = ModuleInstanceStateConstEnumOnly; return false;
                    case ModuleInstanceStateInstantiated: state = ModuleInstanceStateInstantiated; return true;
                }
                panic(Str("Unhandled case in getModuleInstanceStateWorker"));
            });
            return state;
        }
        case KindModuleDeclaration: return get_module_instance_state(node, ancestors, visited);
    }
    return ModuleInstanceStateInstantiated;
}

ModuleInstanceState get_module_instance_state_for_alias_target(Node* node, Slice<Node*> ancestors,
                                                               HashMap<NodeId, ModuleInstanceState> visited) {
    auto name = node->property_name_or_name();
    if (name->kind != KindIdentifier) return ModuleInstanceStateInstantiated;
    for (auto [ancestors2, p] = pop_ancestor(ancestors, node); p; tie(ancestors2, p) = pop_ancestor(ancestors2, p)) {
        if (is_block(p) || is_module_block(p) || is_source_file(p)) {
            ModuleInstanceState found = ModuleInstanceStateUnknown;
            auto statements_ancestors = push_ancestor(ancestors2, p);
            for (auto statement : p->statements()) {
                if (node_has_name(statement, name)) {
                    auto state = get_module_instance_state_cached(statement, statements_ancestors, visited);
                    if (found == ModuleInstanceStateUnknown || state > found) found = state;
                    if (found == ModuleInstanceStateInstantiated) return found;
                    if (statement->kind == KindImportEqualsDeclaration) found = ModuleInstanceStateInstantiated;
                }
            }
            if (found != ModuleInstanceStateUnknown) return found;
        }
    }
    return ModuleInstanceStateInstantiated;
}

bool is_instantiated_module(Node* node, bool preserve_const_enums) {
    auto module_state = get_module_instance_state(node);
    return module_state == ModuleInstanceStateInstantiated
        || preserve_const_enums && module_state == ModuleInstanceStateConstEnumOnly;
}

bool node_has_name(Node* statement, Node* id) {
    if (auto name = statement->name()) return is_identifier(name) && name->text() == id->text();
    if (is_variable_statement(statement)) {
        auto declarations =
            statement->as_variable_statement()->declaration_list->as_variable_declaration_list()->declarations->nodes;
        return Core::some<Node*>(declarations, [&](Node* d) -> bool { return node_has_name(d, id); });
    }
    return false;
}

bool is_internal_module_import_equals_declaration(Node* node) {
    return is_import_equals_declaration(node)
        && node->as_import_equals_declaration()->module_reference->kind != KindExternalModuleReference;
}

bool is_const_assertion(Node* node) {
    switch (node->kind) {
        case KindAsExpression: case KindTypeAssertionExpression: return is_const_type_reference(node->type());
    }
    return false;
}

bool is_const_type_reference(Node* node) {
    return is_type_reference_node(node) && len(node->type_arguments()) == 0
        && is_identifier(node->as_type_reference_node()->type_name)
        && node->as_type_reference_node()->type_name->text() == "const";
}

bool is_global_source_file(Node* node) {
    return node->kind == KindSourceFile && !is_external_or_commonjs_module(node->as_source_file());
}

Node* get_declaration_of_kind(Symbol* symbol, Kind kind) {
    for (auto declaration : symbol->declarations())
        if (declaration->kind == kind) return declaration;
    return nullptr;
}

Node* find_constructor_declaration(Node* node) {
    for (auto member : node->members())
        if (is_constructor_declaration(member) && node_is_present(member->body())) return member;
    return nullptr;
}

Node* get_first_identifier(Node* node) {
    switch (node->kind) {
        case KindIdentifier: return node;
        case KindQualifiedName: return get_first_identifier(node->as_qualified_name()->left);
        case KindPropertyAccessExpression:
            return get_first_identifier(node->as_property_access_expression()->expression);
    }
    panic(Str("Unhandled case in GetFirstIdentifier"));
}

Node* get_namespace_declaration_node(Node* node) {
    switch (node->kind) {
        case KindImportDeclaration: case KindJSImportDeclaration: {
            auto import_clause = node->import_clause();
            if (import_clause && import_clause->as_import_clause()->named_bindings
                && is_namespace_import(import_clause->as_import_clause()->named_bindings))
                return import_clause->as_import_clause()->named_bindings;
            break;
        }
        case KindImportEqualsDeclaration: return node;
        case KindExportDeclaration: {
            auto export_clause = node->as_export_declaration()->export_clause;
            if (export_clause && is_namespace_export(export_clause)) return export_clause;
            break;
        }
        default: panic(Str("Unhandled case in getNamespaceDeclarationNode"));
    }
    return nullptr;
}

bool module_export_name_is_default(Node* node) { return node->text() == internal_symbol_name_default; }

ModuleKind get_implied_node_format_for_file(RootedFilePath file_name, Str package_json_type) {
    ModuleKind implied_node_format = ResolutionModeNone;
    if (file_name.extension_is_one_of(few<Str>(extension_dmts, extension_mts, extension_mjs))) {
        implied_node_format = ResolutionModeESM;
    } else if (file_name.extension_is_one_of(few<Str>(extension_dcts, extension_cts, extension_cjs))) {
        implied_node_format = ResolutionModeCommonJS;
    } else if (file_name.extension_is_one_of(
                   few<Str>(extension_dts, extension_ts, extension_tsx, extension_js, extension_jsx))) {
        implied_node_format = package_json_type == "module" ? ResolutionModeESM : ResolutionModeCommonJS;
    }
    return implied_node_format;
}

ModuleKind get_emit_module_format_of_file_worker(RootedFilePath file_name, CompilerOptions* options,
                                                 SourceFileMetaData source_file_meta_data) {
    auto result =
        get_implied_node_format_for_emit_worker(file_name, options->get_emit_module_kind(), source_file_meta_data);
    if (result != ModuleKindNone) return result;
    return options->get_emit_module_kind();
}

ModuleKind get_implied_node_format_for_emit_worker(RootedFilePath file_name, ModuleKind emit_module_kind,
                                                   SourceFileMetaData source_file_meta_data) {
    if (ModuleKindNode16 <= emit_module_kind && emit_module_kind <= ModuleKindNodeNext)
        return source_file_meta_data.implied_node_format;
    if (source_file_meta_data.implied_node_format == ModuleKindCommonJS
        && (source_file_meta_data.package_json_type == "commonjs"
            || file_name.extension_is_one_of(few<Str>(extension_cjs, extension_cts)))) {
        return ModuleKindCommonJS;
    }
    if (source_file_meta_data.implied_node_format == ModuleKindESNext
        && (source_file_meta_data.package_json_type == "module"
            || file_name.extension_is_one_of(few<Str>(extension_mjs, extension_mts)))) {
        return ModuleKindESNext;
    }
    return ModuleKindNone;
}

Node* get_declaration_container(Node* node) {
    return find_ancestor(get_root_declaration(node),
                         [&](Node* node) -> bool {
                             return !is_any<KindVariableDeclaration, KindVariableDeclarationList, KindImportSpecifier,
                                            KindNamedImports, KindNamespaceImport, KindImportClause>(node->kind);
                         })
        ->parent;
}

bool is_non_local_alias(Symbol* symbol, SymbolFlags excludes) {
    if (!symbol) return false;
    return (symbol->flags() & (SymbolFlagsAlias | excludes)) == SymbolFlagsAlias
        || (symbol->flags() & SymbolFlagsAlias) && (symbol->flags() & SymbolFlagsAssignment);
}

bool is_alias_symbol_declaration(Node* node) {
    switch (node->kind) {
        case KindImportEqualsDeclaration: case KindNamespaceExportDeclaration: case KindNamespaceImport:
        case KindNamespaceExport: case KindImportSpecifier: case KindExportSpecifier: return true;
        case KindImportClause: return node->as_import_clause()->name() != nullptr;
        case KindExportAssignment: return expression_is_alias(node->expression());
        case KindVariableDeclaration:
        case KindBindingElement: return is_variable_declaration_initialized_to_require(node);
        case KindBinaryExpression:
            switch (get_assignment_declaration_kind(node)) {
                case JSDeclarationKindModuleExports:
                case JSDeclarationKindExportsProperty: return expression_is_alias(node->as_binary_expression()->right);
            }
            break;
    }
    return false;
}

bool is_parse_tree_node(Node* node) { return (node->flags & NodeFlagsSynthesized) == NodeFlags(0); }

Node* get_node_at_position(SourceFile* file, int position, bool include_jsdoc) {
    auto current = file->as_node();
    while (true) {
        Node* child{};
        if (include_jsdoc) {
            for (auto jsdoc : current->jsdoc(file)) {
                if (node_contains_position(jsdoc, position)) {
                    child = jsdoc;
                    break;
                }
            }
        }
        if (!child) {
            current->for_each_child([&](Node* node) -> bool {
                if (node_contains_position(node, position)) {
                    child = node;
                    return true;
                }
                return false;
            });
        }
        if (!child || is_meta_property(child)) return current;
        current = child;
    }
}

bool node_contains_position(Node* node, int position) {
    return node->kind >= KindFirstNode && node->pos() <= position
        && (position < node->end() || position == node->end() && node->kind == KindEndOfFile);
}

Tup2<int, int> find_import_or_require(Str text, int start, int (&next)[2]) {
    static constexpr Str words[2] = {"import", "require"};
    int n = len(text);
    for (int k = 0; k < 2; ++k)
        if (next[k] < start) {
            int i = Strings::index(text.from(start), words[k]);
            next[k] = i < 0 ? n : start + i;
        }
    int k = next[1] < next[0];
    return next[k] < n ? Tup2<int, int>{next[k], words[k].n} : Tup2<int, int>{-1, 0};
}

bool for_each_dynamic_import_or_require_call(SourceFile* file, bool include_type_space_imports,
                                             bool require_string_literal_like_argument, Func<bool(Node*, Node*)> cb) {
    auto is_javascript_file = is_in_js_file(file->as_node());
    int next[2] = {
        -1, is_javascript_file ? -1 : len(file->text())};
    auto [last_index, size] = find_import_or_require(file->text(), 0, next);
    while (last_index >= 0) {
        auto node = get_node_at_position(file, last_index, is_javascript_file && include_type_space_imports);
        if (is_javascript_file && is_require_call(node, require_string_literal_like_argument)) {
            if (cb(node, node->arguments()[0])) return true;
        } else if (is_import_call(node) && len(node->arguments()) > 0
                   && (!require_string_literal_like_argument || is_string_literal_like(node->arguments()[0]))) {
            if (cb(node, node->arguments()[0])) return true;
        } else if (include_type_space_imports && is_literal_import_type_node(node)) {
            if (cb(node, node->as_import_type_node()->argument->as_literal_type_node()->literal)) return true;
        }
        last_index += size;
        tie(last_index, size) = find_import_or_require(file->text(), last_index, next);
    }
    return false;
}

bool is_require_call(Node* node, bool require_string_literal_like_argument) {
    if (!is_call_expression(node)) return false;
    auto call = node->as_call_expression();
    if (!is_identifier(call->expression) || call->expression->text() != "require") return false;
    if (len(call->arguments->nodes) != 1) return false;
    return !require_string_literal_like_argument || is_string_literal_like(call->arguments->nodes[0]);
}

Str get_jsx_implicit_import_base(CompilerOptions* compiler_options, SourceFile* file) {
    auto jsx_import_source_pragma = get_pragma_from_source_file(file, "jsximportsource");
    auto jsx_runtime_pragma = get_pragma_from_source_file(file, "jsxruntime");
    if (get_pragma_argument(jsx_runtime_pragma, "factory") == "classic") return "";
    if (compiler_options->jsx == JsxEmitReactJSX || compiler_options->jsx == JsxEmitReactJSXDev
        || compiler_options->jsx_import_source != "" || jsx_import_source_pragma
        || get_pragma_argument(jsx_runtime_pragma, "factory") == "automatic") {
        auto result = get_pragma_argument(jsx_import_source_pragma, "factory");
        if (result == "") result = compiler_options->jsx_import_source;
        if (result == "") result = "react";
        return result;
    }
    return "";
}

Str get_jsx_runtime_import(Str base, CompilerOptions* options) {
    if (base == "") return base;
    return base + "/" + (options->jsx == JsxEmitReactJSXDev ? Str("jsx-dev-runtime") : "jsx-runtime");
}

Pragma* get_pragma_from_source_file(SourceFile* file, Str name) {
    Pragma* result{};
    if (file) {
        for (int i = 0; i < len(file->pragmas); ++i)
            if (file->pragmas[i].name == name) result = &file->pragmas[i];
    }
    return result;
}

Str get_pragma_argument(Pragma* pragma, Str name) {
    if (pragma) {
        if (auto [arg, ok] = pragma->args.find(name); ok) return arg.value;
    }
    return "";
}

bool is_variable_declaration_initialized_to_require(Node* node) {
    if (node->kind == KindBindingElement) node = node->parent->parent;
    return is_variable_declaration_initialized_with_require_helper(node, false);
}

bool is_variable_declaration_initialized_to_bare_or_accessed_require(Node* node) {
    return is_variable_declaration_initialized_with_require_helper(node, true);
}

bool is_variable_declaration_initialized_with_require_helper(Node* node, bool allow_accessed_require) {
    if (!is_in_js_file(node) || node->kind != KindVariableDeclaration) return false;
    auto initializer = node->initializer();
    if (!initializer) return false;
    if (allow_accessed_require) initializer = get_leftmost_access_expression(initializer);
    return !(node->parent->parent->modifier_flags() & ModifierFlagsExport) && !node->type()
        && is_require_call(initializer, true);
}

Node* get_module_specifier_of_bare_or_accessed_require(Node* node) {
    if (is_variable_declaration_initialized_with_require_helper(node, false))
        return node->initializer()->arguments()[0];
    if (is_variable_declaration_initialized_with_require_helper(node, true)) {
        auto leftmost = get_leftmost_access_expression(node->initializer());
        if (is_require_call(leftmost, true)) return leftmost->arguments()[0];
    }
    return nullptr;
}

bool is_module_exports_access_expression(Node* node) {
    if (is_access_expression(node) && is_module_identifier(node->expression())) {
        if (auto name = get_element_or_property_access_name(node); name) return name->text() == "exports";
    }
    return false;
}

bool is_check_js_enabled_for_file(SourceFile* source_file, CompilerOptions* compiler_options) {
    if (source_file->check_js_directive) return source_file->check_js_directive->enabled;
    return compiler_options->check_js == TSTrue;
}

bool is_plain_js_file(SourceFile* file, Tristate check_js) {
    return file && (file->script_kind == ScriptKindJS || file->script_kind == ScriptKindJSX)
        && !file->check_js_directive && check_js == TSUnknown;
}

Node* get_leftmost_access_expression(Node* expr) {
    while (is_access_expression(expr)) expr = expr->expression();
    return expr;
}

bool is_type_only_import_declaration(Node* node) {
    switch (node->kind) {
        case KindImportSpecifier: return node->is_type_only() || node->parent->parent->is_type_only();
        case KindNamespaceImport: return node->parent->is_type_only();
        case KindImportClause: case KindImportEqualsDeclaration: return node->is_type_only();
    }
    return false;
}

bool is_type_only_export_declaration(Node* node) {
    switch (node->kind) {
        case KindExportSpecifier: return node->is_type_only() || node->parent->parent->is_type_only();
        case KindExportDeclaration: {
            auto d = node->as_export_declaration();
            return d->is_type_only && d->module_specifier && !d->export_clause;
        }
        case KindNamespaceExport: return node->parent->is_type_only();
    }
    return false;
}

bool is_type_only_import_or_export_declaration(Node* node) {
    return is_type_only_import_declaration(node) || is_type_only_export_declaration(node);
}

bool is_exclusively_type_only_import_or_export(Node* node) {
    switch (node->kind) {
        case KindExportDeclaration: return node->is_type_only();
        case KindImportDeclaration: case KindJSImportDeclaration: case KindJSDocImportTag:
            if (auto import_clause = node->import_clause(); import_clause)
                return import_clause->as_import_clause()->is_type_only();
            break;
    }
    return false;
}

Node* get_class_like_declaration_of_symbol(Symbol* symbol) { return Core::find(symbol->declarations(), is_class_like); }

bool is_jsx_call_like(Node* node) {
    return is_any<KindJsxOpeningElement, KindJsxSelfClosingElement, KindJsxOpeningFragment>(node->kind);
}

bool is_contextual_keyword(Kind token) {
    return KindFirstContextualKeyword <= token && token <= KindLastContextualKeyword;
}

INLINE bool is_this_in_type_query(Node* node) {
    return node->kind == KindIdentifier && node->parent
        && (node->parent->kind == KindTypeQuery || node->parent->kind == KindQualifiedName) && is_this_in_name(node);
}

SLOW bool is_this_in_name(Node* node) {
    if (!is_this_identifier(node)) return false;
    while (is_qualified_name(node->parent) && node->parent->as_qualified_name()->left == node) node = node->parent;
    return node->parent->kind == KindTypeQuery;
}

bool is_class_member_modifier(Kind token) {
    return is_parameter_property_modifier(token) || token == KindStaticKeyword || token == KindOverrideKeyword
        || token == KindAccessorKeyword;
}

bool is_parameter_property_modifier(Kind kind) {
    return (modifier_to_flag(kind) & ModifierFlagsParameterPropertyModifier) != ModifierFlags(0);
}

bool is_type_reference_type(Node* node) {
    return node->kind == KindTypeReference || node->kind == KindExpressionWithTypeArguments;
}

bool is_variable_like(Node* node) {
    return is_any<KindBindingElement, KindEnumMember, KindParameter, KindPropertyAssignment, KindPropertyDeclaration,
                  KindPropertySignature, KindShorthandPropertyAssignment, KindVariableDeclaration>(node->kind);
}

bool is_variable_parameter_or_property(Node* node) {
    return is_any<KindVariableDeclaration, KindParameter, KindPropertySignature, KindPropertyDeclaration>(node->kind);
}

Node* get_class_extends_heritage_element(Node* node) {
    auto heritage_elements = get_heritage_elements(node, KindExtendsKeyword);
    if (len(heritage_elements) > 0) return heritage_elements[0];
    return nullptr;
}

bool is_valid_type_only_alias_use_site(Node* use_site) {
    return (use_site->flags & (NodeFlagsAmbient | NodeFlagsJSDoc)) || is_part_of_type_query(use_site)
        || is_identifier_in_non_emitting_heritage_clause(use_site)
        || is_part_of_possibly_valid_type_or_abstract_computed_property_name(use_site)
        || !(is_expression_node(use_site) || is_shorthand_property_name_use_site(use_site));
}

bool is_identifier_in_non_emitting_heritage_clause(Node* node) {
    if (!is_identifier(node)) return false;
    auto parent = node->parent;
    while (is_property_access_expression(parent) || is_expression_with_type_arguments(parent)) parent = parent->parent;
    return is_heritage_clause(parent)
        && (parent->as_heritage_clause()->token == KindImplementsKeyword || is_interface_declaration(parent->parent));
}

bool is_part_of_possibly_valid_type_or_abstract_computed_property_name(Node* node) {
    while (node_kind_is(node, few<Kind>(KindIdentifier, KindPropertyAccessExpression))) node = node->parent;
    if (node->kind != KindComputedPropertyName) return false;
    if (has_syntactic_modifier(node->parent, ModifierFlagsAbstract)) return true;
    return node_kind_is(node->parent->parent, few<Kind>(KindInterfaceDeclaration, KindTypeLiteral));
}

bool is_shorthand_property_name_use_site(Node* use_site) {
    return is_identifier(use_site) && is_shorthand_property_assignment(use_site->parent)
        && use_site->parent->as_shorthand_property_assignment()->name() == use_site;
}

Str get_property_name_for_property_name_node(Node* name) {
    switch (name->kind) {
        case KindIdentifier: case KindPrivateIdentifier: case KindStringLiteral: case KindNoSubstitutionTemplateLiteral:
        case KindNumericLiteral: case KindBigIntLiteral: case KindJsxNamespacedName: return name->text();
        case KindComputedPropertyName: {
            auto name_expression = name->expression();
            if (is_string_or_numeric_literal_like(name_expression)) return name_expression->text();
            if (is_signed_numeric_literal(name_expression)) {
                auto text = name_expression->as_prefix_unary_expression()->operand->text();
                if (name_expression->as_prefix_unary_expression()->operator_ == KindMinusToken) text = Str("-") + text;
                return text;
            }
            return internal_symbol_name_missing;
        }
    }
    panic(Str("Unhandled case in getPropertyNameForPropertyNameNode"));
}

bool is_part_of_type_only_import_or_export_declaration(Node* node) {
    return find_ancestor(node, is_type_only_import_or_export_declaration) != nullptr;
}

bool is_emittable_import(Node* node) {
    switch (node->kind) {
        case KindImportDeclaration: return node->import_clause() && !node->import_clause()->is_type_only();
        case KindExportDeclaration: case KindImportEqualsDeclaration: return !node->is_type_only();
        case KindCallExpression: return is_import_call(node);
    }
    return false;
}

bool is_resolution_mode_override_host(Node* node) {
    if (!node) return false;
    return is_any<KindImportType, KindExportDeclaration, KindImportDeclaration, KindJSImportDeclaration>(node->kind);
}

bool has_resolution_mode_override(Node* node) {
    if (!node) return false;
    Node* attributes{};
    switch (node->kind) {
        case KindImportType: attributes = node->as_import_type_node()->attributes; break;
        case KindImportDeclaration:
        case KindJSImportDeclaration: attributes = node->as_import_declaration()->attributes; break;
        case KindExportDeclaration: attributes = node->as_export_declaration()->attributes; break;
    }
    if (attributes) {
        auto [_1, ok] = Node::get_resolution_mode_override(attributes, nullptr);
        return ok;
    }
    return false;
}

bool is_template_literal_kind(Kind kind) { return KindFirstTemplateToken <= kind && kind <= KindLastTemplateToken; }

Node* get_external_module_import_equals_declaration_expression(Node* node) {
    Debug::assert(is_external_module_import_equals_declaration(node));
    return node->as_import_equals_declaration()->module_reference->expression();
}

Slice<Node*> create_modifiers_from_modifier_flags(ModifierFlags flags, Func<Node*(Kind)> create_modifier) {
    Slice<Node*> result{};
    if (flags & ModifierFlagsExport) result.push(create_modifier(KindExportKeyword));
    if (flags & ModifierFlagsAmbient) result.push(create_modifier(KindDeclareKeyword));
    if (flags & ModifierFlagsDefault) result.push(create_modifier(KindDefaultKeyword));
    if (flags & ModifierFlagsConst) result.push(create_modifier(KindConstKeyword));
    if (flags & ModifierFlagsPublic) result.push(create_modifier(KindPublicKeyword));
    if (flags & ModifierFlagsPrivate) result.push(create_modifier(KindPrivateKeyword));
    if (flags & ModifierFlagsProtected) result.push(create_modifier(KindProtectedKeyword));
    if (flags & ModifierFlagsAbstract) result.push(create_modifier(KindAbstractKeyword));
    if (flags & ModifierFlagsStatic) result.push(create_modifier(KindStaticKeyword));
    if (flags & ModifierFlagsOverride) result.push(create_modifier(KindOverrideKeyword));
    if (flags & ModifierFlagsReadonly) result.push(create_modifier(KindReadonlyKeyword));
    if (flags & ModifierFlagsAccessor) result.push(create_modifier(KindAccessorKeyword));
    if (flags & ModifierFlagsAsync) result.push(create_modifier(KindAsyncKeyword));
    if (flags & ModifierFlagsIn) result.push(create_modifier(KindInKeyword));
    if (flags & ModifierFlagsOut) result.push(create_modifier(KindOutKeyword));
    return result;
}

Node* get_this_parameter(Node* signature) {
    if (len(signature->parameters()) != 0) {
        if (auto this_parameter = signature->parameters()[0]; is_this_parameter(this_parameter)) return this_parameter;
    }
    return nullptr;
}

bool is_late_visibility_painted_statement(Node* node) {
    return is_any<KindImportDeclaration, KindJSImportDeclaration, KindImportEqualsDeclaration, KindVariableStatement,
                  KindClassDeclaration, KindFunctionDeclaration, KindModuleDeclaration, KindTypeAliasDeclaration,
                  KindJSTypeAliasDeclaration, KindInterfaceDeclaration, KindEnumDeclaration>(node->kind);
}

bool is_external_module_augmentation(Node* node) {
    return is_ambient_module(node) && is_module_augmentation_external(node);
}

SourceFile* get_source_file_of_module(Symbol* module) {
    auto declaration = module->value_declaration();
    if (!declaration) declaration = get_non_augmentation_declaration(module);
    return get_source_file_of_node(declaration);
}

Node* get_non_augmentation_declaration(Symbol* symbol) {
    return Core::find(symbol->declarations(),
                      [&](Node* d) { return !is_external_module_augmentation(d) && !is_global_scope_augmentation(d); });
}

bool is_type_declaration(Node* node) {
    switch (node->kind) {
        case KindTypeParameter: case KindClassDeclaration: case KindInterfaceDeclaration: case KindTypeAliasDeclaration:
        case KindJSTypeAliasDeclaration: case KindEnumDeclaration: return true;
        case KindImportClause: return node->is_type_only() && node->as_import_clause()->name();
        case KindImportSpecifier: case KindExportSpecifier: return node->parent->parent->is_type_only();
        default: return false;
    }
}

bool is_right_side_of_qualified_name_or_property_access(Node* node) {
    auto parent = node->parent;
    switch (parent->kind) {
        case KindQualifiedName: return parent->as_qualified_name()->right == node;
        case KindPropertyAccessExpression: return parent->as_property_access_expression()->name() == node;
        case KindMetaProperty: return parent->as_meta_property()->name() == node;
    }
    return false;
}

bool should_transform_import_call(RootedFilePath file_name, CompilerOptions* options,
                                  ModuleKind implied_node_format_for_emit) {
    auto module_kind = options->get_emit_module_kind();
    if (ModuleKindNode16 <= module_kind && module_kind <= ModuleKindNodeNext || module_kind == ModuleKindPreserve)
        return false;
    return implied_node_format_for_emit < ModuleKindES2015;
}

bool has_question_token(Node* node) { return is_question_token(node->question_token()); }

bool is_jsx_opening_like_element(Node* node) {
    return is_jsx_opening_element(node) || is_jsx_self_closing_element(node);
}

bool is_call_or_new_expression(Node* node) { return is_call_expression(node) || is_new_expression(node); }

int index_of_node(Slice<Node*> nodes, Node* node) {
    auto [index, ok] = Slices::binary_search_func(nodes, node, compare_node_positions);
    if (ok) return index;
    return -1;
}

int compare_node_positions(Node* n1, Node* n2) { return compare_text_ranges(n1->loc, n2->loc); }

bool is_unterminated_literal(Node* node) {
    return is_literal_kind(node->kind) && (node->literal_like_data()->token_flags & TokenFlagsUnterminated)
        || is_template_literal_kind(node->kind)
        && (node->template_literal_like_data()->template_flags & TokenFlagsUnterminated);
}

bool is_initialized_property(Node* member) { return member->kind == KindPropertyDeclaration && member->initializer(); }
bool has_decorators(Node* node) { return has_syntactic_modifier(node, ModifierFlagsDecorator); }

HasFileName* new_has_file_name(RootedFilePath file_name, PathKey path) {
    return ::build<HasFileNameImpl>([&](HasFileNameImpl& o_) {
        o_.file_name_ = file_name;
        o_.path = path;
    });
}

Slice<Node*> get_semantic_jsx_children(Slice<Node*> children) {
    return Core::filter(children, [&](Node* i) -> bool {
        switch (i->kind) {
            case KindJsxExpression: return i->expression() != nullptr;
            case KindJsxText: return !i->as_jsx_text()->contains_only_trivia_white_spaces;
            default: return true;
        }
    });
}

bool is_jsdoc_name_reference_context(Node* node) {
    return (node->flags & NodeFlagsJSDoc)
        && find_ancestor(node, [&](Node* node) { return is_jsdoc_name_reference(node) || is_jsdoc_link_like(node); });
}

Node* get_jsdoc_root(Node* node) {
    return find_ancestor(node->parent, [&](Node* n) { return n->kind == KindJSDoc; });
}

Node* get_jsdoc_host(Node* node) {
    auto js_doc = get_jsdoc_root(node);
    if (!js_doc) return nullptr;
    return js_doc->parent;
}

Node* get_host_signature_from_jsdoc(Node* node) {
    auto host = get_jsdoc_host(node);
    if (!host) return nullptr;
    if (is_property_signature_declaration(host) && host->type() && is_function_like(host->type())) return host->type();
    if (is_function_like(host)) return host;
    return nullptr;
}

Node* get_next_jsdoc_comment_location(Node* node) {
    if (auto parent = node->parent; parent) {
        switch (parent->kind) {
            case KindPropertyAssignment: case KindExportAssignment: case KindPropertyDeclaration:
            case KindVariableDeclaration: case KindSatisfiesExpression: case KindReturnStatement:
            case KindVariableStatement: case KindExpressionStatement: return parent;
            case KindVariableDeclarationList:
                if (parent->as_variable_declaration_list()->declarations->nodes[0] == node) return parent;
                break;
        }
    }
    return nullptr;
}

bool is_import_or_import_equals_declaration(Node* node) {
    return is_import_declaration(node) || is_import_equals_declaration(node);
}

bool is_primitive_literal_value(Node* node, bool include_big_int) {
    switch (node->kind) {
        case KindTrueKeyword: case KindFalseKeyword: case KindNumericLiteral: case KindStringLiteral:
        case KindNoSubstitutionTemplateLiteral: return true;
        case KindBigIntLiteral: return include_big_int;
        case KindPrefixUnaryExpression:
            if (node->as_prefix_unary_expression()->operator_ == KindMinusToken) {
                return is_numeric_literal(node->as_prefix_unary_expression()->operand)
                    || include_big_int && is_big_int_literal(node->as_prefix_unary_expression()->operand);
            }
            if (node->as_prefix_unary_expression()->operator_ == KindPlusToken)
                return is_numeric_literal(node->as_prefix_unary_expression()->operand);
            return false;
        default: return false;
    }
}

bool has_inferred_type(Node* node) {
    return is_any<KindParameter, KindPropertySignature, KindPropertyDeclaration, KindBindingElement,
                  KindPropertyAccessExpression, KindElementAccessExpression, KindBinaryExpression, KindCallExpression,
                  KindVariableDeclaration, KindExportAssignment, KindPropertyAssignment,
                  KindShorthandPropertyAssignment, KindJSDocParameterTag, KindJSDocPropertyTag>(node->kind);
}

bool is_keyword(Kind token) { return KindFirstKeyword <= token && token <= KindLastKeyword; }
bool is_non_contextual_keyword(Kind token) { return is_keyword(token) && !is_contextual_keyword(token); }

bool is_expando_initializer(Node* declaration, Node* initializer) {
    if (!initializer) return false;
    if (is_function_expression_or_arrow_function(initializer)) return true;
    if (is_in_js_file(initializer)) {
        return is_class_expression(initializer)
            || is_object_literal_expression(initializer) && len(initializer->properties()) == 0 && !declaration->type();
    }
    return false;
}

Node* get_containing_function(Node* node) { return find_ancestor(node->parent, is_function_like); }

bool is_implicitly_exported_jsdoc_declaration(Node* node) {
    if (!is_source_file(node->parent) || !is_external_or_commonjs_module(node->parent->as_source_file())) return false;
    if (is_js_type_alias_declaration(node)) return true;
    return is_module_declaration(node) && (node->flags & NodeFlagsReparsed);
}

bool has_context_sensitive_parameters(Node* node) {
    if (node->type_parameters() == nullptr) {
        if (Core::some(node->parameters(), [&](Node* p) { return p->type() == nullptr; })) return true;
        if (!is_arrow_function(node)) {
            auto parameter = first_or_nil(node->parameters());
            if (!parameter || !is_this_parameter(parameter))
                return (node->flags & NodeFlagsContainsThis) != NodeFlags(0);
        }
    }
    return false;
}

bool is_infinity_or_na_n_string(Str name) { return name == "Infinity" || name == "-Infinity" || name == "NaN"; }

bool is_potentially_executable_node(Node* node) {
    if (KindFirstStatement <= node->kind && node->kind <= KindLastStatement) {
        if (is_variable_statement(node)) {
            auto declaration_list = node->as_variable_statement()->declaration_list;
            if (get_combined_node_flags(declaration_list) & NodeFlagsBlockScoped) return true;
            auto declarations = declaration_list->as_variable_declaration_list()->declarations->nodes;
            return Core::some<Node*>(declarations, [&](Node* d) -> bool { return d->initializer() != nullptr; });
        }
        return true;
    }
    return is_class_declaration(node) || is_enum_declaration(node) || is_module_declaration(node);
}

bool has_abstract_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsAbstract); }
bool has_ambient_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsAmbient); }

bool node_can_be_decorated(bool use_legacy_decorators, Node* node, Node* parent, Node* grandparent) {
    if (use_legacy_decorators && node->name() && is_private_identifier(node->name())) return false;
    switch (node->kind) {
        case KindClassDeclaration: return true;
        case KindClassExpression: return !use_legacy_decorators;
        case KindPropertyDeclaration:
            return parent
                && (use_legacy_decorators && is_class_declaration(parent)
                    || !use_legacy_decorators && is_class_like(parent) && !has_abstract_modifier(node)
                        && !has_ambient_modifier(node));
        case KindGetAccessor: case KindSetAccessor: case KindMethodDeclaration:
            return parent && node->body()
                && (use_legacy_decorators && is_class_declaration(parent)
                    || !use_legacy_decorators && is_class_like(parent));
        case KindParameter:
            if (!use_legacy_decorators) return false;
            return parent && parent->body()
                && (parent->kind == KindConstructor || parent->kind == KindMethodDeclaration
                    || parent->kind == KindSetAccessor)
                && get_this_parameter(parent) != node && grandparent && grandparent->kind == KindClassDeclaration;
    }
    return false;
}

bool class_or_constructor_parameter_is_decorated(bool use_legacy_decorators, Node* node) {
    if (node_is_decorated(use_legacy_decorators, node, nullptr, nullptr)) return true;
    auto constructor = find_constructor_declaration(node);
    return constructor && child_is_decorated(use_legacy_decorators, constructor, node);
}

bool class_element_or_class_element_parameter_is_decorated(bool use_legacy_decorators, Node* node, Node* parent) {
    NodeList* parameters{};
    if (is_accessor(node)) {
        auto decls = get_all_accessor_declarations(parent->members(), node);
        Node* first_accessor_with_decorators{};
        if (has_decorators(decls.first_accessor)) first_accessor_with_decorators = decls.first_accessor;
        else if (decls.second_accessor && has_decorators(decls.second_accessor))
            first_accessor_with_decorators = decls.second_accessor;
        if (!first_accessor_with_decorators || node != first_accessor_with_decorators) return false;
        if (decls.set_accessor) parameters = decls.set_accessor->FunctionLikeBase::parameters;
    } else if (is_method_declaration(node)) {
        parameters = node->parameter_list();
    }
    if (node_is_decorated(use_legacy_decorators, node, parent, nullptr)) return true;
    if (parameters && len(parameters->nodes) > 0) {
        for (auto parameter : parameters->nodes) {
            if (is_this_parameter(parameter)) continue;
            if (node_is_decorated(use_legacy_decorators, parameter, node, parent)) return true;
        }
    }
    return false;
}

bool node_is_decorated(bool use_legacy_decorators, Node* node, Node* parent, Node* grandparent) {
    return has_decorators(node) && node_can_be_decorated(use_legacy_decorators, node, parent, grandparent);
}

bool node_or_child_is_decorated(bool use_legacy_decorators, Node* node, Node* parent, Node* grandparent) {
    return node_is_decorated(use_legacy_decorators, node, parent, grandparent)
        || child_is_decorated(use_legacy_decorators, node, parent);
}

bool child_is_decorated(bool use_legacy_decorators, Node* node, Node* parent) {
    switch (node->kind) {
        case KindClassDeclaration: case KindClassExpression:
            return Core::some(node->members(), [&](Node* m) {
                return node_or_child_is_decorated(use_legacy_decorators, m, node, parent);
            });
        case KindMethodDeclaration: case KindSetAccessor: case KindConstructor:
            return Core::some(node->parameters(),
                              [&](Node* p) { return node_is_decorated(use_legacy_decorators, p, node, parent); });
        default: return false;
    }
}

AllAccessorDeclarations get_all_accessor_declarations_for_declaration(Node* accessor,
                                                                      Slice<Node*> declarations_of_symbol) {
    if (!is_accessor(accessor)) panic(Fmt::sprintf("Unexpected node kind %q", Args(accessor->kind)));
    auto is_setter = accessor->kind == KindSetAccessor;
    auto other_kind = is_setter ? KindGetAccessor : KindSetAccessor;
    auto other = Core::find<Node*>(declarations_of_symbol, [&](Node* d) { return d->kind == other_kind; });
    auto other_is_first = other && other->pos() < accessor->pos();
    auto setter = is_setter ? accessor : other, getter = is_setter ? other : accessor;
    return AllAccessorDeclarations{.first_accessor = other_is_first ? other : accessor,
                                   .second_accessor = other_is_first ? accessor : other,
                                   .set_accessor = setter ? setter->as_set_accessor_declaration() : nullptr,
                                   .get_accessor = getter ? getter->as_get_accessor_declaration() : nullptr};
}

AllAccessorDeclarations get_all_accessor_declarations(Slice<Node*> parent_declarations, Node* accessor) {
    if (has_dynamic_name(accessor))
        return get_all_accessor_declarations_for_declaration(accessor, slice_of<Node*>(accessor));
    auto accessor_name = get_property_name_for_property_name_node(accessor->name());
    auto accessor_static = is_static(accessor);
    Slice<Node*> matches{};
    for (auto member : parent_declarations) {
        if (!is_accessor(member) || is_static(member) != accessor_static) continue;
        auto member_name = get_property_name_for_property_name_node(member->name());
        if (member_name == accessor_name) matches.push(member);
    }
    return get_all_accessor_declarations_for_declaration(accessor, matches);
}

bool is_async_function(Node* node) {
    if (is_any<KindFunctionDeclaration, KindFunctionExpression, KindArrowFunction, KindMethodDeclaration>(node->kind)) {
        auto data = node->body_data();
        return data->body && !data->asterisk_token && has_syntactic_modifier(node, ModifierFlagsAsync);
    }
    return false;
}

Node* get_rest_parameter_element_type(Node* node) {
    if (!node) return node;
    if (node->kind == KindArrayType) return node->as_array_type_node()->element_type;
    if (node->kind == KindTypeReference && node->as_type_reference_node()->NodeWithTypeArgumentsBase::type_arguments)
        return first_or_nil<Node*>(node->as_type_reference_node()->NodeWithTypeArgumentsBase::type_arguments->nodes);
    return nullptr;
}

bool tag_names_are_equivalent(Node* lhs, Node* rhs) {
    if (lhs->kind != rhs->kind) return false;
    switch (lhs->kind) {
        case KindIdentifier: return lhs->text() == rhs->text();
        case KindThisKeyword: return true;
        case KindJsxNamespacedName:
            return lhs->as_jsx_namespaced_name()->namespace_->text()
                == rhs->as_jsx_namespaced_name()->namespace_->text()
                && lhs->as_jsx_namespaced_name()->name()->text() == rhs->as_jsx_namespaced_name()->name()->text();
        case KindPropertyAccessExpression:
            return lhs->as_property_access_expression()->name()->text()
                == rhs->as_property_access_expression()->name()->text()
                && tag_names_are_equivalent(lhs->expression(), rhs->expression());
    }
    panic(Str("Unhandled case in TagNamesAreEquivalent"));
}

bool is_expando_property_declaration(Node* node) { return node && is_binary_expression(node); }

bool is_super_property(Node* node) {
    return (is_property_access_expression(node) || is_element_access_expression(node))
        && node->expression()->kind == KindSuperKeyword;
}

bool is_named_evaluation_source(Node* node) {
    switch (node->kind) {
        case KindPropertyAssignment: return !is_proto_setter(node->as_property_assignment()->name());
        case KindShorthandPropertyAssignment:
            return node->as_shorthand_property_assignment()->object_assignment_initializer != nullptr;
        case KindVariableDeclaration:
            return is_identifier(node->as_variable_declaration()->name()) && node->initializer();
        case KindParameter:
            return is_identifier(node->as_parameter_declaration()->name()) && node->initializer()
                && !node->as_parameter_declaration()->dot_dot_dot_token;
        case KindBindingElement:
            return is_identifier(node->as_binding_element()->name()) && node->initializer()
                && !node->as_binding_element()->dot_dot_dot_token;
        case KindPropertyDeclaration: return node->initializer() != nullptr;
        case KindBinaryExpression:
            switch (node->as_binary_expression()->operator_token->kind) {
                case KindEqualsToken: case KindAmpersandAmpersandEqualsToken: case KindBarBarEqualsToken:
                case KindQuestionQuestionEqualsToken: return is_identifier(node->as_binary_expression()->left);
            }
            break;
        case KindExportAssignment: return true;
    }
    return false;
}

bool is_proto_setter(Node* node) {
    return (is_identifier(node) || is_string_literal(node)) && node->text() == "__proto__";
}

}
