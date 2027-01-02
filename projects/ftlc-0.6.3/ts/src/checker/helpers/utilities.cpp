// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
COLD Diagnostic* new_diagnostic_for_node(Node* node, Message* message, Slice<Any> args) {
    SourceFile* file{};
    TextRange loc{};
    if (node) {
        file = get_source_file_of_node(node);
        loc = Scanner::get_error_range_for_node(file, node);
    }
    return new_diagnostic(file, loc, message, args);
}

COLD Diagnostic* new_diagnostic_chain_for_node(Diagnostic* chain, Node* node, Message* message, Slice<Any> args) {
    if (chain) return new_diagnostic_chain(chain, message, args);
    return new_diagnostic_for_node(node, message, args);
}

bool has_override_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsOverride); }

bool has_async_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsAsync); }

ModifierFlags get_selected_modifier_flags(Node* node, ModifierFlags flags) { return node->modifier_flags() & flags; }

bool has_readonly_modifier(Node* node) { return has_syntactic_modifier(node, ModifierFlagsReadonly); }

INLINE bool is_static_private_identifier_property(Symbol* s) {
    auto name = s->name();
    return name[0] == internal_symbol_name_prefix[0] && name.n > 1 && name[1] == '#' && is_static_private_identifier(s);
}

bool is_static_private_identifier(Symbol* s) {
    return s->value_declaration() && is_private_identifier_class_element_declaration(s->value_declaration())
        && Ast::is_static(s->value_declaration());
}

AssignmentKind get_assignment_target_kind(Node* node) {
    auto target = get_assignment_target(node);
    if (!target) return AssignmentKindNone;
    switch (target->kind) {
        case KindBinaryExpression: {
            auto binary_operator = target->as_binary_expression()->operator_token->kind;
            if (binary_operator == KindEqualsToken || is_logical_or_coalescing_assignment_operator(binary_operator))
                return AssignmentKindDefinite;
            return AssignmentKindCompound;
        }
        case KindPrefixUnaryExpression: case KindPostfixUnaryExpression: return AssignmentKindCompound;
        case KindForInStatement: case KindForOfStatement: return AssignmentKindDefinite;
    }
    panic(Str("Unhandled case in getAssignmentTargetKind"));
}

bool is_delete_target(Node* node) {
    if (!is_access_expression(node)) return false;
    node = walk_up_parenthesized_expressions(node->parent);
    return node && node->kind == KindDeleteExpression;
}

bool is_in_compound_like_assignment(Node* node) {
    auto target = get_assignment_target(node);
    return target && is_assignment_expression(target, true) && is_compound_like_assignment(target);
}

bool is_compound_like_assignment(Node* assignment) {
    auto right = skip_parentheses(assignment->as_binary_expression()->right);
    return right->kind == KindBinaryExpression
        && is_shift_operator_or_higher(right->as_binary_expression()->operator_token->kind);
}

bool is_const_type_reference_name(Node* node) {
    return node && is_identifier(node) && node->parent && is_const_type_reference(node->parent) && node->parent->parent
        && is_assertion_expression(node->parent->parent);
}

bool is_export_assignment_expression_name(Node* node) {
    if (!node) return false;
    auto current = node;
    while (current->parent && is_property_access_or_qualified_name(current->parent)) current = current->parent;
    return current->parent && is_export_assignment(current->parent) && current->parent->expression() == current;
}

bool is_type_reference_identifier(Node* node) {
    while (node->parent->kind == KindQualifiedName) node = node->parent;
    return is_type_reference_node(node->parent);
}

bool is_in_type_query(Node* node) {
    return find_ancestor_or_quit(node,
                                 [&](Node* n) -> FindAncestorResult {
                                     switch (n->kind) {
                                         case KindTypeQuery: return FindAncestorTrue;
                                         case KindIdentifier: case KindQualifiedName: return FindAncestorFalse;
                                     }
                                     return FindAncestorQuit;
                                 })
        != nullptr;
}

bool can_have_locals(Node* node) {
    return is_any<KindArrowFunction, KindBlock, KindCallSignature, KindCaseBlock, KindCatchClause,
                  KindClassStaticBlockDeclaration, KindConditionalType, KindConstructor, KindConstructorType,
                  KindConstructSignature, KindForStatement, KindForInStatement, KindForOfStatement,
                  KindFunctionDeclaration, KindFunctionExpression, KindFunctionType, KindGetAccessor,
                  KindIndexSignature, KindJSDocSignature, KindMappedType, KindMethodDeclaration, KindMethodSignature,
                  KindModuleDeclaration, KindSetAccessor, KindSourceFile, KindTypeAliasDeclaration,
                  KindJSTypeAliasDeclaration>(node->kind);
}

bool is_shorthand_ambient_module_symbol(Symbol* module_symbol) {
    return is_shorthand_ambient_module(module_symbol->value_declaration());
}

bool is_shorthand_ambient_module(Node* node) { return node && node->kind == KindModuleDeclaration && !node->body(); }

Node* get_alias_declaration_from_name(Node* node) {
    switch (node->parent->kind) {
        case KindImportClause: case KindImportSpecifier: case KindNamespaceImport: case KindExportSpecifier:
        case KindExportAssignment: case KindImportEqualsDeclaration: case KindNamespaceExport: return node->parent;
        case KindQualifiedName: return get_alias_declaration_from_name(node->parent);
    }
    return nullptr;
}

Str entity_name_to_string(Node* name) { return Ast::entity_name_to_string(name, Scanner::get_text_of_node); }

Node* get_containing_qualified_name_node(Node* node) {
    while (is_qualified_name(node->parent)) node = node->parent;
    return node;
}

bool is_side_effect_import(Node* node) {
    auto ancestor = find_ancestor(node, is_import_declaration);
    return ancestor && !ancestor->import_clause();
}

Node* get_external_module_require_argument(Node* node) {
    if (is_variable_declaration_initialized_to_require(node)) return node->initializer()->arguments()[0];
    return nullptr;
}

bool is_top_level_in_external_module_augmentation(Node* node) {
    return node && node->parent && is_module_block(node->parent)
        && is_external_module_augmentation(node->parent->parent);
}

bool is_syntactic_default(Node* node) {
    return is_export_assignment(node) && !node->as_export_assignment()->is_export_equals
        || has_syntactic_modifier(node, ModifierFlagsDefault) || is_export_specifier(node) || is_namespace_export(node);
}

bool has_export_assignment_symbol(Symbol* module_symbol) {
    return module_symbol->exports()->get(internal_symbol_name_export_equals) != nullptr;
}

bool is_type_alias(Node* node) { return is_type_or_js_type_alias_declaration(node); }

bool has_only_expression_initializer(Node* node) {
    return is_any<KindVariableDeclaration, KindParameter, KindBindingElement, KindPropertyDeclaration,
                  KindPropertyAssignment, KindEnumMember>(node->kind);
}

bool has_dot_dot_dot_token(Node* node) {
    switch (node->kind) {
        case KindParameter: return node->as_parameter_declaration()->dot_dot_dot_token != nullptr;
        case KindBindingElement: return node->as_binding_element()->dot_dot_dot_token != nullptr;
        case KindNamedTupleMember: return node->as_named_tuple_member()->dot_dot_dot_token != nullptr;
        case KindJsxExpression: return node->as_jsx_expression()->dot_dot_dot_token != nullptr;
    }
    return false;
}

bool is_type_any(Type* t) { return t && (t->flags_ & TypeFlagsAny); }

bool is_exclamation_token(Node* node) { return node && node->kind == KindExclamationToken; }

bool is_optional_declaration(Node* declaration) { return has_question_token(declaration); }

bool is_empty_array_literal(Node* expression) {
    return is_array_literal_expression(expression) && len(expression->elements()) == 0;
}

bool declaration_belongs_to_private_ambient_member(Node* declaration) {
    auto root = get_root_declaration(declaration);
    return is_private_within_ambient(root->kind == KindParameter ? +root->parent : root);
}

bool is_private_within_ambient(Node* node) {
    return (has_syntactic_modifier(node, ModifierFlagsPrivate) || is_private_identifier_class_element_declaration(node))
        && (node->flags & NodeFlagsAmbient);
}

bool is_type_assertion(Node* node) { return is_assertion_expression(skip_parentheses(node)); }

int compare_types(Type* t1, Type* t2) {
    if (t1 == t2) return 0;
    if (!t1) return -1;
    if (!t2) return 1;
    if (t1->checker != t2->checker) panic(Str("Cannot compare types from different checkers"));
    if (auto c = get_sort_order_flags(t1) - get_sort_order_flags(t2); c != 0) return c;
    if (t1->flags_ == TypeFlagsStringLiteral && !t1->alias && !t2->alias) {
        if (auto c = Strings::compare(as<Str>(t1->as_literal_type()->value), as<Str>(t2->as_literal_type()->value));
            c != 0)
            return c;
        return int(t1->id) - int(t2->id);
    }
    return compare_types_with_equal_flags(t1, t2);
}

int get_sort_order_flags(Type* t) {
    if ((t->flags_ & (TypeFlagsEnumLiteral | TypeFlagsEnum)) && !(t->flags_ & TypeFlagsUnion))
        return int(TypeFlagsEnum);
    return int(t->flags_);
}

Symbol* get_type_name_symbol(Type* t) {
    if (t->alias) return t->alias->symbol_;
    if ((t->flags_ & (TypeFlagsTypeParameter | TypeFlagsStringMapping))
        || (t->object_flags_ & (ObjectFlagsClassOrInterface | ObjectFlagsReference))) {
        return t->symbol_;
    }
    return nullptr;
}

int compare_tuple_types(TupleType* t1, TupleType* t2) {
    if (t1 == t2) return 0;
    if (t1->readonly != t2->readonly) return t1->readonly ? 1 : -1;
    if (len(t1->element_infos) != len(t2->element_infos)) return len(t1->element_infos) - len(t2->element_infos);
    for (int i = 0; i < len(t1->element_infos); ++i)
        if (auto c = int(t1->element_infos[i].flags) - int(t2->element_infos[i].flags); c != 0) return c;
    for (int i = 0; i < len(t1->element_infos); ++i)
        if (auto c = compare_element_labels(t1->element_infos[i].labeled_declaration,
                                            t2->element_infos[i].labeled_declaration);
            c != 0)
            return c;
    return 0;
}

int compare_element_labels(Node* n1, Node* n2) {
    if (n1 == n2) return 0;
    if (!n1) return -1;
    if (!n2) return 1;
    return Strings::compare(n1->name()->text(), n2->name()->text());
}

INLINE int compare_type_lists(Slice<Type*> s1, Slice<Type*> s2) {
    if (len(s1) != len(s2)) return len(s1) - len(s2);
    for (auto [i, t1] : enumerate(s1))
        if (auto c = compare_types(t1, s2[i]); c != 0) return c;
    return 0;
}

int compare_type_mappers(TypeMapper* m1, TypeMapper* m2) {
    if (m1 == m2) return 0;
    if (!m1) return 1;
    if (!m2) return -1;
    auto kind1 = comparable_mapper_kind(m1->kind());
    if (auto kind2 = comparable_mapper_kind(m2->kind()); kind1 != kind2) return int(kind1) - int(kind2);
    switch (kind1) {
        case TypeMapperKindSimple: {
            auto m12 = cast_type_mapper<SimpleTypeMapper>(m1, TypeMapperKindSimple);
            auto m23 = cast_type_mapper<SimpleTypeMapper>(m2, TypeMapperKindSimple);
            if (auto c = compare_types(m12->source, m23->source); c != 0) return c;
            return compare_types(m12->target, m23->target);
        }
        case TypeMapperKindArray: {
            auto m14 = cast_type_mapper<ArrayTypeMapper>(m1, TypeMapperKindArray);
            auto m25 = cast_type_mapper<ArrayTypeMapper>(m2, TypeMapperKindArray);
            if (auto c = compare_type_lists(m14->sources, m25->sources); c != 0) return c;
            return compare_type_lists(m14->targets, m25->targets);
        }
        case TypeMapperKindMerged: {
            auto m16 = cast_type_mapper<MergedTypeMapper>(m1, TypeMapperKindMerged);
            auto m27 = cast_type_mapper<MergedTypeMapper>(m2, TypeMapperKindMerged);
            if (auto c = compare_type_mappers(m16->m1, m27->m1); c != 0) return c;
            return compare_type_mappers(m16->m2, m27->m2);
        }
    }
    return 0;
}

TypeMapperKind comparable_mapper_kind(TypeMapperKind kind) {
    if (is_any<TypeMapperKindSimple, TypeMapperKindArray, TypeMapperKindMerged>(kind)) return kind;
    return TypeMapperKindUnknown;
}

ModifierFlags get_declaration_modifier_flags_from_symbol(Symbol* s) {
    return get_declaration_modifier_flags_from_symbol_ex(s, false);
}

ModifierFlags get_declaration_modifier_flags_from_symbol_ex(Symbol* s, bool is_write) {
    auto is_plain = (s->check_flags() & CheckFlagsPlain) && !(s->flags() & SymbolFlagsVariable);
    if (is_plain) return ModifierFlagsNone;
    if (auto value = s->known_value_declaration();
        !value || (s->check_flags() & CheckFlagsSynthetic) || (s->flags() & SymbolFlagsAccessor))
        return other_modifier_flags_from_symbol(s, is_write);
    else return modifier_flags_of_member(s, value);
}

INLINE ModifierFlags modifier_flags_of_member(Symbol* s, Node* declaration) {
    auto flags = get_combined_modifier_flags(declaration);
    if (!flags && (s->flags() & (SymbolFlagsProperty | SymbolFlagsAccessor)) == SymbolFlagsProperty)
        s->add_check_flags(CheckFlagsPlain);
    return s->parent() && (s->parent()->flags() & SymbolFlagsClass) ? flags
                                                                    : flags & ~ModifierFlagsAccessibilityModifier;
}

ModifierFlags other_modifier_flags_from_symbol(Symbol* s, bool is_write) {
    if (s->check_flags() & CheckFlagsSynthetic) {
        ModifierFlags access_modifier{};
        if (!is_write && (s->check_flags() & CheckFlagsContainsPublic)
            || is_write && (s->check_flags() & CheckFlagsContainsWritePublic)) {
            access_modifier = ModifierFlagsPublic;
        } else if (!is_write && (s->check_flags() & CheckFlagsContainsProtected)
                   || is_write && (s->check_flags() & CheckFlagsContainsWriteProtected)) {
            access_modifier = ModifierFlagsProtected;
        } else if (!is_write && (s->check_flags() & CheckFlagsContainsPrivate)
                   || is_write && (s->check_flags() & CheckFlagsContainsWritePrivate)) {
            access_modifier = ModifierFlagsPrivate;
        }
        if (s->check_flags() & CheckFlagsContainsStatic) return access_modifier | ModifierFlagsStatic;
        return access_modifier;
    }
    if (auto value = s->known_value_declaration()) {
        Node* declaration{};
        if (is_write && (s->flags() & SymbolFlagsSetAccessor))
            declaration = Core::find(s->declarations(), is_set_accessor_declaration);
        if (!declaration && (s->flags() & SymbolFlagsGetAccessor))
            declaration = Core::find(s->declarations(), is_get_accessor_declaration);
        return modifier_flags_of_member(s, declaration ? declaration : value);
    }
    if (s->flags() & SymbolFlagsPrototype) return ModifierFlagsPublic | ModifierFlagsStatic;
    return ModifierFlagsNone;
}

bool is_exponentiation_operator(Ast::Kind kind) { return kind == KindAsteriskAsteriskToken; }

bool is_multiplicative_operator(Ast::Kind kind) {
    return kind == KindAsteriskToken || kind == KindSlashToken || kind == KindPercentToken;
}

bool is_multiplicative_operator_or_higher(Ast::Kind kind) {
    return is_exponentiation_operator(kind) || is_multiplicative_operator(kind);
}

bool is_additive_operator(Ast::Kind kind) { return kind == KindPlusToken || kind == KindMinusToken; }

bool is_additive_operator_or_higher(Ast::Kind kind) {
    return is_additive_operator(kind) || is_multiplicative_operator_or_higher(kind);
}

bool is_shift_operator(Ast::Kind kind) {
    return kind == KindLessThanLessThanToken || kind == KindGreaterThanGreaterThanToken
        || kind == KindGreaterThanGreaterThanGreaterThanToken;
}

bool is_shift_operator_or_higher(Ast::Kind kind) {
    return is_shift_operator(kind) || is_additive_operator_or_higher(kind);
}

bool is_object_literal_type(Type* t) { return (t->object_flags_ & ObjectFlagsObjectLiteral) != ObjectFlags(0); }

bool is_declaration_readonly(Node* declaration) {
    return (get_combined_modifier_flags(declaration) & ModifierFlagsReadonly)
        && !is_parameter_property_declaration(declaration, declaration->parent);
}

template <class T> bool OrderedSet<T>::contains(T value) {
    if (len(this->values_by_key) == 0) return Slices::contains(this->values, value);
    return this->values_by_key.has(value);
}

template <class T> void OrderedSet<T>::add(T value) {
    this->values.push(value);
    if (len(this->values_by_key) == 0) {
        if (len(this->values) <= ordered_set_map_threshold) return;
        if (this->values_by_key == nullptr) this->values_by_key = make_map<T, Unit>(len(this->values));
        for (auto v : this->values.to(len(this->values) - 1)) this->values_by_key.set(v, Unit{});
    }
    this->values_by_key.set(value, Unit{});
}

template <class T> bool OrderedSet<T>::replace(T old_value, T new_value) {
    if (!this->contains(old_value)) return false;
    this->values[Slices::index(this->values, old_value)] = new_value;
    if (len(this->values_by_key) != 0) {
        this->values_by_key.del(old_value);
        this->values_by_key.set(new_value, Unit{});
    }
    return true;
}

Node* get_containing_function_or_class_static_block(Node* node) {
    return find_ancestor(node->parent, is_function_like_or_class_static_block_declaration);
}

bool is_type_usable_as_property_name(Type* t) {
    return (t->flags_ & TypeFlagsStringOrNumberLiteralOrUnique) != TypeFlags(0);
}

Str get_property_name_from_type(Type* t) {
    if (t->flags_ & TypeFlagsStringLiteral) return as<Str>(t->as_literal_type()->value);
    else if (t->flags_ & TypeFlagsNumberLiteral)
        return rarely([=] { return JsNum::number_string(as<JsNum::Number>(t->as_literal_type()->value)); });
    else if (t->flags_ & TypeFlagsUniqueESSymbol) return t->as_unique_es_symbol_type()->name;
    panic(Str("Unhandled case in getPropertyNameFromType"));
}

bool is_this_property(Node* node) {
    return (is_property_access_expression(node) || is_element_access_expression(node))
        && node->expression()->kind == KindThisKeyword;
}

bool is_valid_number_string(Str s, bool round_trip_only) {
    if (s == "") return false;
    auto n = JsNum::from_string(s);
    return !JsNum::number_is_na_n(n) && !JsNum::number_is_inf(n) && (!round_trip_only || JsNum::number_string(n) == s);
}

bool is_valid_big_int_string(Str s, bool round_trip_only) {
    if (s == "") return false;
    auto scanner2 = Scanner::new_scanner();
    scanner2->set_skip_trivia(false);
    bool& success = *alloc<bool>(true);
    scanner2->set_on_error(
        own([=, &success](Message* diagnostic, int start, int length, Slice<Any> args) mutable { success = false; }));
    scanner2->set_text(s + "n");
    auto result = scanner2->scan();
    auto negative = result == KindMinusToken;
    if (negative) result = scanner2->scan();
    auto flags = scanner2->token_flags();
    return success && result == KindBigIntLiteral && scanner2->token_end() == len(s) + 1
        && !(flags & TokenFlagsContainsSeparator)
        && (!round_trip_only
            || s
                == pseudo_big_int_to_string(
                    JsNum::new_pseudo_big_int(JsNum::parse_pseudo_big_int(scanner2->token_value()), negative)));
}

bool is_valid_es_symbol_declaration(Node* node) {
    if (is_variable_declaration(node)) {
        return is_var_const(node) && is_identifier(node->as_variable_declaration()->name())
            && is_variable_declaration_in_variable_statement(node);
    }
    if (is_property_declaration(node)) return has_readonly_modifier(node) && has_static_modifier(node);
    return is_property_signature_declaration(node) && has_readonly_modifier(node);
}

bool is_variable_declaration_in_variable_statement(Node* node) {
    return is_variable_declaration_list(node->parent) && is_variable_statement(node->parent->parent);
}

bool is_known_symbol(Symbol* symbol) { return is_late_bound_name(symbol->name()); }

bool is_private_identifier_symbol(Symbol* symbol) {
    if (!symbol) return false;
    return Strings::has_prefix(symbol->name(), internal_symbol_name_prefix + "#");
}

bool is_late_bound_name(Str name) { return len(name) >= 2 && name[0] == 0xfe && name[1] == '@'; }

bool is_object_or_array_literal_type(Type* t) {
    return (t->object_flags_ & (ObjectFlagsObjectLiteral | ObjectFlagsArrayLiteral)) != ObjectFlags(0);
}

Node* get_containing_class_excluding_class_decorators(Node* node) {
    auto decorator = find_ancestor_or_quit(node->parent, [&](Node* n) -> FindAncestorResult {
        if (is_class_like(n)) return FindAncestorQuit;
        if (Ast::is_decorator(n)) return FindAncestorTrue;
        return FindAncestorFalse;
    });
    if (decorator && is_class_like(decorator->parent)) return get_containing_class(decorator->parent);
    if (decorator) return get_containing_class(decorator);
    return get_containing_class(node);
}

bool is_this_type_parameter(Type* t) {
    return (t->flags_ & TypeFlagsTypeParameter) && t->as_type_parameter()->is_this_type;
}

bool is_class_instance_property(Node* node) {
    if (is_in_js_file(node) && is_expando_property_declaration(node)) {
        auto left = node->as_binary_expression()->left;
        return (!is_bindable_static_access_expression(left, false) || !is_prototype_access(left->expression()))
            && !is_bindable_static_name_expression(left, true);
    }
    return node->parent && is_class_like(node->parent) && is_property_declaration(node) && !has_accessor_modifier(node);
}

bool is_this_initialized_object_binding_expression(Node* node) {
    return node && (is_shorthand_property_assignment(node) || is_property_assignment(node))
        && is_binary_expression(node->parent->parent)
        && node->parent->parent->as_binary_expression()->operator_token->kind == KindEqualsToken
        && node->parent->parent->as_binary_expression()->right->kind == KindThisKeyword;
}

bool is_this_initialized_declaration(Node* node) {
    return node && is_variable_declaration(node) && node->initializer() && node->initializer()->kind == KindThisKeyword;
}

bool is_in_ambient_or_type_node(Node* node) {
    return (node->flags & NodeFlagsAmbient) || find_ancestor(node, [&](Node* n) {
               return is_interface_declaration(n) || is_type_or_js_type_alias_declaration(n) || is_type_literal_node(n);
           });
}

bool is_literal_expression_of_object(Node* node) {
    return is_any<KindObjectLiteralExpression, KindArrayLiteralExpression, KindRegularExpressionLiteral,
                  KindFunctionExpression, KindClassExpression>(node->kind);
}

bool is_non_null_access(Node* node) { return is_access_expression(node) && is_non_null_expression(node->expression()); }

Node* get_binding_element_property_name(Node* node) { return node->property_name_or_name(); }

bool is_call_chain(Node* node) { return Ast::is_call_expression(node) && (node->flags & NodeFlagsOptionalChain); }

bool is_super_call(Node* n) { return Ast::is_call_expression(n) && n->expression()->kind == KindSuperKeyword; }

Slice<Node*> get_members_of_declaration(Node* node) {
    switch (node->kind) {
        case KindInterfaceDeclaration: case KindClassDeclaration: case KindClassExpression:
        case KindTypeLiteral: return node->members();
        case KindObjectLiteralExpression: return node->properties();
    }
    return nullptr;
}

bool is_in_right_side_of_import_or_export_assignment(Node* node) {
    while (node->parent->kind == KindQualifiedName) node = node->parent;
    return node->parent->kind == KindImportEqualsDeclaration
        && node->parent->as_import_equals_declaration()->module_reference == node
        || node->parent->kind == KindExportAssignment && node->parent->expression() == node;
}

bool is_jsx_intrinsic_tag_name(Node* tag_name) {
    return is_identifier(tag_name) && Scanner::is_intrinsic_jsx_name(tag_name->text())
        || is_jsx_namespaced_name(tag_name);
}

Node* get_containing_object_literal(Node* f) {
    if ((f->kind == KindMethodDeclaration || f->kind == KindGetAccessor || f->kind == KindSetAccessor)
        && f->parent->kind == KindObjectLiteralExpression) {
        return f->parent;
    } else if (f->kind == KindFunctionExpression && f->parent->kind == KindPropertyAssignment) {
        return f->parent->parent;
    }
    return nullptr;
}

Node* is_import_type_qualifier_part(Node* node) {
    auto parent = node->parent;
    while (is_qualified_name(parent)) {
        node = parent;
        parent = parent->parent;
    }
    if (parent && parent->kind == KindImportType && parent->as_import_type_node()->qualifier == node) return parent;
    return nullptr;
}

bool is_in_name_of_expression_with_type_arguments_or_heritage_type_reference(Node* node) {
    while (node->parent->kind == KindPropertyAccessExpression || node->parent->kind == KindQualifiedName)
        node = node->parent;
    return node->parent->kind == KindExpressionWithTypeArguments || is_name_of_heritage_clause_type_reference(node);
}

bool expression_result_is_unused(Node* node) {
    while (true) {
        auto parent = node->parent;
        if (is_parenthesized_expression(parent)) {
            node = parent;
            continue;
        }
        if (is_expression_statement(parent) || is_void_expression(parent)
            || is_for_statement(parent)
                && (parent->initializer() == node || parent->as_for_statement()->incrementor == node)) {
            return true;
        }
        if (is_binary_expression(parent) && parent->as_binary_expression()->operator_token->kind == KindCommaToken) {
            if (node == parent->as_binary_expression()->left) return true;
            node = parent;
            continue;
        }
        return false;
    }
}

Str pseudo_big_int_to_string(JsNum::PseudoBigInt value) { return value.string(); }

Node* get_super_container(Node* node, bool stop_on_functions) {
    while (true) {
        node = node->parent;
        if (!node) return nullptr;
        switch (node->kind) {
            case KindComputedPropertyName: node = node->parent; break;
            case KindFunctionDeclaration: case KindFunctionExpression: case KindArrowFunction:
                if (!stop_on_functions) continue;
                [[fallthrough]];
            case KindPropertyDeclaration: case KindPropertySignature: case KindMethodDeclaration:
            case KindMethodSignature: case KindConstructor: case KindGetAccessor: case KindSetAccessor:
            case KindClassStaticBlockDeclaration: return node;
            case KindDecorator:
                if (is_parameter_declaration(node->parent) && is_class_element(node->parent->parent))
                    node = node->parent->parent;
                else if (is_class_element(node->parent)) node = node->parent;
                break;
        }
    }
}

bool for_each_yield_expression(Node* body, Func<bool(Node*)> visitor) {
    auto traverse = [&](this auto& traverse, Node* node) -> bool {
        switch (node->kind) {
            case KindYieldExpression: {
                if (visitor(node)) return true;
                auto operand = node->expression();
                if (!operand) return false;
                return traverse(operand);
            }
            case KindEnumDeclaration: case KindInterfaceDeclaration: case KindModuleDeclaration:
            case KindTypeAliasDeclaration: break;
            default:
                if (is_function_like(node)) {
                    if (node->name() && is_computed_property_name(node->name()))
                        return traverse(node->name()->expression());
                } else if (!is_part_of_type_node(node)) {
                    return node->for_each_child(traverse);
                }
                break;
        }
        return false;
    };
    return traverse(body);
}

Node* get_enclosing_container(Node* node) {
    return find_ancestor(node->parent, [&](Node* n) {
        return (Binder::get_container_flags(n) & Binder::ContainerFlagsIsContainer) != Binder::ContainerFlags(0);
    });
}

Slice<Node*> get_declarations_of_kind(Symbol* symbol, Ast::Kind kind) {
    return Core::filter(symbol->declarations(), [&](Node* d) { return d->kind == kind; });
}

bool has_type(Node* node) { return node->type() != nullptr; }

int get_non_rest_parameter_count(Signature* sig) {
    return len(sig->parameters) - (signature_has_rest_parameter(sig) ? 1 : 0);
}

template <class T, class F1> Tup2<int, int> min_and_max(Slice<T> slice, const F1& get_value) {
    if (len(slice) == 0) return {0, 0};
    int smallest = get_value(slice[0]), largest = smallest;
    for (auto element : slice.from(1)) {
        int value = get_value(element);
        smallest = min(smallest, value);
        largest = max(largest, value);
    }
    return {smallest, largest};
}

TextRange range_of_type_parameters(SourceFile* source_file, NodeList* type_parameters) {
    return new_text_range(
        type_parameters->pos() - 1,
        min<int>(len(source_file->text()), Scanner::skip_trivia(source_file->text(), type_parameters->end()) + 1));
}

Str try_get_property_access_or_identifier_to_string(Node* expr) {
    if (is_property_access_expression(expr)) {
        auto base_str = try_get_property_access_or_identifier_to_string(expr->expression());
        if (base_str != "") return base_str + "." + entity_name_to_string(expr->name());
    } else if (is_element_access_expression(expr)) {
        auto base_str = try_get_property_access_or_identifier_to_string(expr->expression());
        if (base_str != "" && is_property_name(expr->as_element_access_expression()->argument_expression))
            return base_str + "."
                + get_property_name_for_property_name_node(expr->as_element_access_expression()->argument_expression);
    } else if (is_identifier(expr)) {
        return expr->text();
    } else if (is_jsx_namespaced_name(expr)) {
        return entity_name_to_string(expr);
    }
    return "";
}

bool all_declarations_in_same_source_file(Symbol* symbol) {
    auto declarations = symbol->declarations();
    return len(declarations) < 2 || every(declarations, [&](Node* d) {
               return get_source_file_of_node(d) == get_source_file_of_node(declarations[0]);
           });
}

Node* get_any_import_syntax(Node* node) {
    switch (node->kind) {
        case KindImportEqualsDeclaration: return node; case KindImportClause: return node->parent;
        case KindNamespaceImport: return node->parent->parent;
        case KindImportSpecifier: return node->parent->parent->parent; default: return nullptr;
    }
}

bool is_reserved_member_name(Str name) { return len(name) >= 2 && name[0] == 0xfe && name[1] != '@' && name[1] != '#'; }

bool is_external_module_symbol(Symbol* module_symbol) { return module_symbol->is_external_module(); }

Str value_to_string(Any value) {
    if (is<Str>(value)) return Str("\"") + Printer::escape_string(as<Str>(value), '"') + "\"";
    return Evaluator::any_to_string(value) + (is<JsNum::PseudoBigInt>(value) ? Str("n") : "");
}

bool node_starts_new_lexical_environment(Node* node) {
    return is_any<KindConstructor, KindFunctionExpression, KindFunctionDeclaration, KindArrowFunction,
                  KindMethodDeclaration, KindGetAccessor, KindSetAccessor, KindModuleDeclaration, KindSourceFile>(
        node->kind);
}

DiagnosticDetails create_module_not_found_chain(Compiler::Program* program, SourceFile* file, Str module_reference,
                                                ModuleKind mode, Str package_name) {
    auto resolved_module = program->get_resolved_module(file, module_reference, mode);
    if (resolved_module && resolved_module->alternate_result != "") {
        if (resolved_module->alternate_result.contains_lowercase_directory_sequence("/node_modules/@types/"))
            package_name = Str("@types/") + Module::mangle_scoped_package_name(package_name);
        return DiagnosticDetails{
            .message =
                There_are_types_at_0_but_this_result_could_not_be_resolved_when_respecting_package_json_exports_The_1_library_may_need_to_update_its_package_json_or_typings,
            .args = slice_of<Any>(Any(resolved_module->alternate_result), Any(package_name))};
    }
    auto packages_map = program->get_packages_map();
    if (packages_map.has(Module::get_types_package_name(package_name))) {
        return DiagnosticDetails{
            .message =
                If_the_0_package_actually_exposes_this_module_consider_sending_a_pull_request_to_amend_https_Colon_Slash_Slashgithub_com_SlashDefinitelyTyped_SlashDefinitelyTyped_Slashtree_Slashmaster_Slashtypes_Slash_1,
            .args = slice_of<Any>(Any(package_name), Any(Module::mangle_scoped_package_name(package_name)))};
    }
    if (packages_map[package_name]) {
        return DiagnosticDetails{
            .message =
                If_the_0_package_actually_exposes_this_module_try_adding_a_new_declaration_d_ts_file_containing_declare_module_1,
            .args = slice_of<Any>(Any(package_name), Any(module_reference))};
    }
    return DiagnosticDetails{
        .message =
            Try_npm_i_save_dev_types_Slash_1_if_it_exists_or_add_a_new_declaration_d_ts_file_containing_declare_module_0,
        .args = slice_of<Any>(Any(module_reference), Any(Module::mangle_scoped_package_name(package_name)))};
}

DiagnosticDetails create_mode_mismatch_details(Compiler::Program* program, SourceFile* file) {
    auto ext = file->file_name().extension();
    auto target_ext = ext == extension_ts ? extension_mts : (ext == extension_js ? extension_mjs : "");
    auto meta = program->get_source_file_meta_data(file->path_key());
    auto package_json_type = meta.package_json_type;
    auto package_json_directory = meta.package_json_directory;
    if (package_json_directory != "" && package_json_type == "") {
        if (target_ext != "") {
            return DiagnosticDetails{
                .message =
                    To_convert_this_file_to_an_ECMAScript_module_change_its_file_extension_to_0_or_add_the_field_type_Colon_module_to_1,
                .args = slice_of<Any>(Any(target_ext),
                                      Any(package_json_directory.resolve_file("package.json").as_string()))};
        }
        return DiagnosticDetails{
            .message = To_convert_this_file_to_an_ECMAScript_module_add_the_field_type_Colon_module_to_0,
            .args = slice_of<Any>(Any(package_json_directory.resolve_file("package.json").as_string()))};
    }
    if (target_ext != "") {
        return DiagnosticDetails{
            .message =
                To_convert_this_file_to_an_ECMAScript_module_change_its_file_extension_to_0_or_create_a_local_package_json_file_with_type_Colon_module,
            .args = slice_of<Any>(Any(target_ext))};
    }
    return DiagnosticDetails{
        .message = To_convert_this_file_to_an_ECMAScript_module_create_a_local_package_json_file_with_type_Colon_module,
        .args = nullptr};
}

Node* walk_up_outer_expressions(Node* node) {
    auto parent = node->parent;
    while (parent && is_outer_expression(parent, OEKAll)) parent = parent->parent;
    return parent;
}

Node* get_set_accessor_value_parameter(Node* accessor) {
    auto parameters = accessor->parameters();
    if (len(parameters) == 0) return nullptr;
    return parameters[len(parameters) == 2 && is_this_parameter(parameters[0]) ? 1 : 0];
}

COLD Str quoted_and_comma_separated(Slice<Str> items) {
    return Strings::join(Core::map<Str, Str>(items, [&](Str item) -> Str { return Str("'") + item + "'"; }), ", ");
}

}
