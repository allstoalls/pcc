// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

template <class F> bool write(const F& f) {
    auto flags = in_class_expression ? node_builder_flags & ~Nodebuilder::FlagsWriteClassExpressionAsTypeLiteral
                                     : node_builder_flags;
    auto node = node_builder->build(enclosing_declaration, flags, internal_node_builder_flags, this, f);
    if constexpr (std::is_convertible_v<decltype(node), Node*>)
        if (findings && node) written = node_builder->text(node, enclosing_declaration);
    return node != nullptr;
}

DeclarationChecker(Checker::Checker* c, SourceFile* file)
    : c(c),
      node_builder(Checker::new_node_builder(c)),
      file(file),
      isolated_declarations(c->compiler_options->isolated_declarations == TSTrue),
      strip_internal(c->compiler_options->strip_internal == TSTrue),
      enclosing_declaration(file->as_node()) {}

void check_source_file() {
    if (auto& marked = c->emit_resolver_links.declaration_file_links.get(file->as_node())->aliases_marked; !marked) {
        marked = true;
        if (file->commonjs_module_indicator) mark_aliases(file->as_node());
        else
            for (auto node : file->exports) mark_aliases(node);
    }
    if (file->commonjs_module_indicator) check_commonjs_exports(file->as_node(), true);
    if (file->commonjs_module_indicator || file->has_expandos) check_commonjs_exports(file->as_node(), false);
    visit_all(file->statements);
    check_late_marked_statements();
    if (!is_external_or_commonjs_module(file) || !is_in_js_file(file->as_node())) return;
    auto export_equals = file->DeclarationBase::symbol->exports()->get(internal_symbol_name_export_equals);
    if (!export_equals || len(export_equals->declarations()) < 2) return;
    for (auto node : export_equals->declarations())
        error(node, Multiple_module_exports_assignments_cannot_be_serialized_for_declaration_emit);
}

void error(Node* node, Diagnostics::Message* message, Slice<Any> args = nullptr) {
    diagnostics.push(Checker::new_diagnostic_for_node(node, message, args));
}

Node* error_location() {
    if (error_name_node) return error_name_node;
    return len(fallback_stack) > 0 ? fallback_stack[len(fallback_stack) - 1] : nullptr;
}

Str error_declaration_name() {
    if (error_name_node) return Scanner::declaration_name_to_string(error_name_node);
    auto node = error_location();
    if (!node) return "(Missing)";
    if (auto name = get_name_of_declaration(node); name) return Scanner::declaration_name_to_string(name);
    if (!is_export_assignment(node)) return "(Missing)";
    if (node->as_export_assignment()->is_export_equals) return "export=";
    return "default";
}

void report(Nodebuilder::Problem problem, Str name, Str symbol_name) {
    auto location = error_location();
    if (!location) return;
    auto declaration = error_declaration_name();
    switch (problem) {
        case Nodebuilder::ProblemCyclicStructure:
            return error(
                location,
                The_inferred_type_of_0_references_a_type_with_a_cyclic_structure_which_cannot_be_trivially_serialized_A_type_annotation_is_necessary,
                Args(declaration));
        case Nodebuilder::ProblemInaccessibleThis: case Nodebuilder::ProblemInaccessibleUniqueSymbol:
            return error(location,
                         The_inferred_type_of_0_references_an_inaccessible_1_type_A_type_annotation_is_necessary,
                         Args(declaration,
                              problem == Nodebuilder::ProblemInaccessibleThis ? Str("this") : Str("unique symbol")));
        case Nodebuilder::ProblemUnsafeImport:
            if (symbol_name != "") {
                return error(
                    location,
                    The_inferred_type_of_0_cannot_be_named_without_a_reference_to_2_from_1_This_is_likely_not_portable_A_type_annotation_is_necessary,
                    Args(declaration, name, symbol_name));
            }
            return error(
                location,
                The_inferred_type_of_0_cannot_be_named_without_a_reference_to_1_This_is_likely_not_portable_A_type_annotation_is_necessary,
                Args(declaration, name));
        case Nodebuilder::ProblemNonSerializableProperty:
            return error(location,
                         The_type_of_this_node_cannot_be_serialized_because_its_property_0_cannot_be_serialized,
                         Args(name));
        case Nodebuilder::ProblemPrivateInClassExpression:
            error(location, Property_0_of_exported_anonymous_class_type_may_not_be_private_or_protected, Args(name));
            if (is_variable_declaration(location->parent)) {
                diagnostics[len(diagnostics) - 1]->add_related_info(Checker::new_diagnostic_for_node(
                    location, Add_a_type_annotation_to_the_variable_0, Args(declaration)));
            }
            return;
        case Nodebuilder::ProblemTruncation:
            return error(
                location,
                The_inferred_type_of_this_node_exceeds_the_maximum_length_the_compiler_will_serialize_An_explicit_type_annotation_is_needed);
    }
}

void report_inference_fallback(Node* node) {
    if (!isolated_declarations || get_source_file_of_node(node) != file) return;
    report_expandos(node);
    if (!is_child_of_expando(node)) diagnostics.push(isolated_declaration_error(c, node));
}

bool track_symbol(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning) {
    if ((symbol->flags() & SymbolFlagsTypeParameter) || symbol == watched_class_symbol) return false;
    return check_accessibility(c->is_symbol_accessible(symbol, enclosing_declaration, meaning, true));
}

bool check_accessibility(const Printer::SymbolAccessibilityResult& result) {
    if (result.accessibility == Printer::SymbolAccessibilityAccessible)
        for (auto node : result.aliases_to_make_visible)
            late_marked_statements = append_if_unique<Node*>(late_marked_statements, node);
    if (result.accessibility == Printer::SymbolAccessibilityAccessible
        || result.accessibility == Printer::SymbolAccessibilityNotResolved
        || !context.node)
        return false;
    auto [node, message, name] = access_error(context, result);
    if (!message) return false;
    if (result.error_node) node = result.error_node;
    error(node, message,
          name ? Args(Scanner::get_text_of_node(name), result.error_symbol_name, result.error_module_name)
               : Args(result.error_symbol_name, result.error_module_name));
    return true;
}

void check_entity_name(Node* name) {
    check_accessibility(c->is_entity_name_visible(name, enclosing_declaration, true));
}

void check_dynamic_name(Node* node) {
    Restore saved_context(context);
    if (!keep_context) context = {node, ErrorContextName};
    error_name_node = node->name();
    check_entity_name(node->name()->expression());
    error_name_node = nullptr;
}

bool is_private(Node* node) {
    return c->get_effective_declaration_flags(node, ModifierFlagsPrivate) != ModifierFlagsNone;
}

bool is_binding_visible(Node* node) {
    if (is_omitted_expression(node) || !node->name()) return false;
    if (!is_binding_pattern(node->name())) return is_visible(node);
    return Core::some(node->name()->elements(), [&](Node* e) { return is_binding_visible(e); });
}

bool is_invisible_declaration(Node* node) {
    switch (node->kind) {
        case KindFunctionDeclaration: case KindModuleDeclaration: case KindInterfaceDeclaration:
        case KindClassDeclaration: case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
        case KindEnumDeclaration: return !is_visible(node);
        case KindVariableDeclaration: return !is_binding_visible(node);
        case KindClassStaticBlockDeclaration: return true; default: return false;
    }
}

bool is_internal(Node* node) {
    if (!strip_internal || node->kind == KindJsxText) return false;
    auto text = file->text();
    bool last{}, any{};
    auto look = [&](CommentRange comment) -> bool {
        last = Strings::contains(text.sub(comment.pos(), comment.end()), "@internal");
        any = any || last;
        return true;
    };
    if (!is_parameter_declaration(node)) {
        Scanner::get_leading_comment_ranges(nullptr, text, node->pos())(look);
        return any;
    }
    auto parameters = node->parent->parameters();
    auto index = Slices::index(parameters, node);
    auto start = index > 0 ? parameters[index - 1]->end() + 1 : node->pos();
    auto after_previous =
        Scanner::skip_trivia_ex(text, start, create(Scanner::SkipTriviaOptions{.stop_at_comments = true}));
    Scanner::get_trailing_comment_ranges(nullptr, text, after_previous)(look);
    if (index > 0) Scanner::get_leading_comment_ranges(nullptr, text, node->pos())(look);
    return last;
}

bool is_implementation_of_overload(Node* node) {
    if (!is_function_like(node) || !node_is_present(node->body()) || is_accessor(node)) return false;
    auto signatures = c->get_signatures_of_symbol(c->get_symbol_of_declaration(node));
    if (len(signatures) != 1) return len(signatures) > 1;
    if (signatures[0] == c->get_signature_of_full_signature_type(node)) return false;
    auto declaration = signatures[0]->declaration_;
    return declaration != node && !(declaration->flags & NodeFlagsJSDoc);
}

bool is_global_symbol_object(Node* node) {
    if (!is_property_access_expression(node) || !is_identifier(node->name())) return false;
    auto object = node->expression();
    if (is_identifier(object)) {
        return object->text() == "Symbol"
            && c->get_resolved_symbol(object)
            == c->get_global_symbol("Symbol", SymbolFlagsValue | SymbolFlagsExportValue, nullptr);
    }
    return is_property_access_expression(object) && object->name()->text() == "Symbol"
        && is_identifier(object->expression()) && object->expression()->text() == "globalThis"
        && c->get_resolved_symbol(object->expression()) == c->global_this_symbol;
}

bool is_import_required_by_augmentation(ImportDeclaration* node) {
    auto file_symbol = file->DeclarationBase::symbol;
    auto target = file_symbol ? c->get_external_module_file_from_declaration(node->as_node()) : nullptr;
    if (!target || target == file) return false;
    for (auto symbol : SymbolMap::list(c->get_exports_of_module(file_symbol))) {
        auto merged = c->get_merged_symbol(symbol);
        if (merged == symbol) continue;
        for (auto declaration : merged->declarations())
            if (get_source_file_of_node(declaration) == target) return true;
    }
    return false;
}

void mark_aliases(Node* node) {
    if (is_commonjs_module_exports(node)) {
        if (auto value = node->as_binary_expression()->right; is_identifier(value)) mark_linked_aliases(value);
    } else if (is_export_assignment(node)) {
        if (is_identifier(node->expression())) mark_linked_aliases(node->expression());
    } else if (is_export_specifier(node)) {
        mark_linked_aliases(node->property_name_or_name());
    }
    node->for_each_child([&](Node* child) -> bool {
        mark_aliases(child);
        return false;
    });
}

void mark_linked_aliases(Node* node) {
    Symbol* symbol = is_export_specifier(node->parent)
        ? c->get_target_of_export_specifier(node->parent, any_meaning, false)
        : c->resolve_name(node, node->text(), any_meaning, nullptr, false, false);
    Collections::Set<Symbol*> seen{};
    while (symbol && !seen.has(symbol)) {
        seen.add(symbol);
        Symbol* next{};
        for (auto declaration : symbol->declarations()) {
            c->emit_resolver_links.declaration_links.get(declaration)->is_visible = TSTrue;
            if (!is_internal_module_import_equals_declaration(declaration)) continue;
            auto name = get_first_identifier(declaration->as_import_equals_declaration()->module_reference);
            next = c->resolve_name(declaration, name->text(), any_meaning, nullptr, false, false);
        }
        symbol = next;
    }
}

void visit_all(NodeList* nodes) {
    if (!nodes) return;
    for (auto node : nodes->nodes) visit(node);
}

void visit_children(Node* node) {
    node->for_each_child([&](Node* child) -> bool {
        visit(child);
        return false;
    });
}

void visit(Node* node) {
    if (!node) return;
    switch (node->kind) {
        case KindFunctionDeclaration: case KindModuleDeclaration: case KindImportEqualsDeclaration:
        case KindInterfaceDeclaration: case KindClassDeclaration: case KindJSTypeAliasDeclaration:
        case KindTypeAliasDeclaration: case KindEnumDeclaration: case KindVariableStatement: case KindImportDeclaration:
        case KindJSImportDeclaration:
            if (!checked_statements.has(node) && check_statement(node)) checked_statements.add(node);
            break;
        case KindExportDeclaration: break;
        case KindExportAssignment:
            if (!is_internal(node)) check_export_assignment(node, node, node->expression());
            break;
        default:
            if (!is_statement(node)) check_member(node);
    }
}

void check_member(Node* node) {
    if (is_internal(node) || is_invisible_declaration(node) || is_implementation_of_overload(node)) return drop(node);
    auto is_dynamic = is_declaration(node) && has_dynamic_name(node);
    if (is_dynamic) {
        auto name = node->name()->expression();
        if (!isolated_declarations) {
            if (!(c->get_symbol_of_declaration(node)->check_flags() & CheckFlagsLate)
                || !is_entity_name_expression(name))
                return drop(node);
        } else if (!is_global_symbol_object(name)) {
            if (is_class_declaration(node->parent) || is_object_literal_expression(node->parent)) {
                return error(
                    node,
                    Computed_property_names_on_class_or_object_literals_cannot_be_inferred_with_isolatedDeclarations);
            } else if ((is_interface_declaration(node->parent) || is_type_literal_node(node->parent))
                       && !is_entity_name_expression(name)) {
                return error(
                    node,
                    Computed_properties_must_be_number_or_string_literals_variables_or_dotted_expressions_with_isolatedDeclarations);
            }
        }
    }
    Restore saved_enclosing(enclosing_declaration);
    Restore saved_context(context);
    Restore saved_name(error_name_node);
    Restore saved_keep(keep_context);
    if (is_enclosing_declaration(node)) enclosing_declaration = node;
    if (can_produce_diagnostics(node) && !keep_context) context = {node};
    if (node->kind == KindTypeLiteral || node->kind == KindMappedType)
        keep_context = keep_context || !is_type_or_js_type_alias_declaration(node->parent);
    if (!check_member_kind(node)) drop(node);
    else if (is_dynamic && can_produce_diagnostics(node)) check_dynamic_name(node);
}

bool check_member_kind(Node* node) {
    switch (node->kind) {
        case KindPropertyDeclaration: case KindPropertySignature:
            if (is_private_identifier(node->name())) return false;
            check_type(node);
            check_initializer(node);
            return true;
        case KindMethodDeclaration: case KindMethodSignature:
            if (is_private(node))
                return !node->symbol() || len(node->symbol()->declarations()) == 0
                    || node->symbol()->declarations()[0] == node;
            if (is_private_identifier(node->name())) return false;
            check_signature(node);
            return true;
        case KindGetAccessor: case KindSetAccessor:
            if (is_private_identifier(node->name())) return false;
            check_accessor_parameters(node);
            if (is_get_accessor_declaration(node)) check_type(node);
            return true;
        case KindCallSignature: case KindConstructSignature: check_signature(node); return true;
        case KindConstructor: check_parameters(node); return true;
        case KindIndexSignature:
            visit(node->type());
            check_parameters(node);
            return true;
        case KindConstructorType: case KindFunctionType:
            visit_all(node->type_parameter_list());
            check_parameters(node);
            visit(node->type());
            return true;
        case KindVariableDeclaration: check_variable(node); return true;
        case KindMappedType: {
            auto type = node->as_mapped_type_node();
            visit(type->type);
            visit(type->type_parameter);
            visit(type->name_type);
            return true;
        }
        case KindConditionalType: {
            auto type = node->as_conditional_type_node();
            visit(type->check_type);
            visit(type->extends_type);
            auto outer = enclosing_declaration;
            enclosing_declaration = type->true_type;
            visit(type->true_type);
            enclosing_declaration = outer;
            visit(type->false_type);
            return true;
        }
        case KindImportType:
            if (is_literal_import_type_node(node)) visit_all(node->type_argument_list());
            return true;
        case KindHeritageClause:
            for (auto type : node->as_heritage_clause()->types->nodes) {
                if (node_is_missing(type)) continue;
                auto name = get_heritage_clause_element_name(type);
                auto extends_null = node->as_heritage_clause()->token == KindExtendsKeyword
                    && is_expression_with_type_arguments(type) && type->expression()->kind == KindNullKeyword;
                if (is_entity_name(name) || is_entity_name_expression(name) || extends_null) visit(type);
            }
            return true;
        case KindTypeParameter:
            if (is_method_declaration(node->parent) && is_private(node->parent)) return true;
            break;
        case KindTypeReference: check_entity_name(node->as_type_reference_node()->type_name); break;
        case KindTypeQuery: check_entity_name(node->as_type_query_node()->expr_name); break;
        case KindExpressionWithTypeArguments:
            if (is_entity_name(node->expression()) || is_entity_name_expression(node->expression()))
                check_entity_name(node->expression());
            break;
        case KindQualifiedName:
            if (auto right = node->as_qualified_name()->right; is_private_identifier(right)) {
                error(
                    node,
                    Declaration_emit_elides_private_members_but_0_refers_to_a_private_member_Write_an_explicit_type_here,
                    Args(right->text()));
            }
            break;
    }
    visit_children(node);
    return true;
}

void check_type(Node* node, bool ignore_private = false) {
    if (!ignore_private && is_private(node) || is_written_with_initializer(node)) return;
    if (!is_export_assignment(node) && !is_binding_element(node) && node->type()
        && (!is_parameter_declaration(node)
            || !c->requires_adding_implicit_undefined(node, nullptr, enclosing_declaration))) {
        if (!file->is_js()) return visit(node->type());
        if (write([&](auto* b) { return b->reuse_node(node->type()); })) return find_type(node);
    }
    Restore saved_name(error_name_node);
    Restore saved_context(context);
    error_name_node = node->name();
    if (!keep_context && can_produce_diagnostics(node)) context = {node};
    bool is_written = write([&](auto* b) -> Node* {
        if (has_inferred_type(node))
            return b->serialize_type_for_declaration(node, nullptr, c->get_symbol_of_declaration(node), true);
        auto signature = c->get_signature_from_declaration(node);
        auto [_, leave_scope] = b->enter_signature_scope(signature);
        auto result = b->serialize_return_type_for_signature(signature, true);
        leave_scope();
        return result;
    });
    if (is_written) find_type(node);
}

bool is_written_with_initializer(Node* node) {
    switch (node->kind) {
        case KindPropertyDeclaration: case KindPropertySignature:
            if (is_private(node)) return false;
            break;
        case KindParameter: case KindVariableDeclaration: break;
        default: return false;
    }
    if (!node->initializer()
        || !Checker::is_declaration_readonly(node) && !(is_variable_declaration(node) && is_var_const(node)))
        return false;
    auto symbol = c->get_symbol_of_declaration(node);
    return symbol && Checker::is_fresh_literal_type(c->get_type_of_symbol(symbol));
}

void find_type(Node* node) {
    if (findings) findings->types.set(node, written);
}

void check_initializer(Node* node) {
    if (!is_written_with_initializer(node)) return;
    if (!is_primitive_literal_value(unwrap_parentheses(node->initializer()), true)) report_inference_fallback(node);
    check_literal_value(node);
}

bool check_literal_value(Node* node) {
    auto type = c->get_type_of_symbol(c->get_symbol_of_declaration(node));
    if (type->flags_ & Checker::TypeFlagsEnumLike) {
        auto name =
            node_builder->build(node, Nodebuilder::FlagsNone, Nodebuilder::InternalFlagsNone, this,
                                [&](auto* b) { return b->symbol_to_expression(type->symbol_, SymbolFlagsValue); });
        if (findings && name) findings->values.set(node, node_builder->text(name, node));
        return true;
    }
    if (findings && type->flags_ & Checker::TypeFlagsLiteral)
        findings->values.set(node, c->type_to_string_ex(type, node, Nodebuilder::FlagsNoTruncation));
    return (type->flags_ & Checker::TypeFlagsLiteral) != Checker::TypeFlagsNone;
}

void check_signature(Node* node) {
    check_type_parameters(node);
    check_parameters(node);
    check_type(node);
}

void check_type_parameters(Node* node) {
    if (is_private(node)) return;
    if (auto parameters = node->type_parameter_list(); parameters) return visit_all(parameters);
    if (auto function = node->function_like_data(); !function || !function->full_signature) return;
    Restore saved_name(error_name_node);
    Restore saved_context(context);
    error_name_node = node->name();
    if (!keep_context && can_produce_diagnostics(node)) context = {node};
    write(
        [&](auto* b) { return b->type_parameters_to_type_parameter_declarations(c->get_symbol_of_declaration(node)); });
}

void check_parameters(Node* node) {
    if (is_private(node)) return;
    for (auto parameter : node->parameters()) check_parameter(parameter);
}

void check_parameter(Node* node) {
    Restore saved_context(context);
    if (!keep_context) context = {node};
    check_binding_name(node->name());
    check_type(node, true);
    check_initializer(node);
}

void check_accessor_parameters(Node* node) {
    if (is_private(node)) return;
    auto this_parameter = get_this_parameter(node);
    if (this_parameter) check_parameter(this_parameter);
    auto index = this_parameter ? 1 : 0;
    if (is_set_accessor_declaration(node) && index < len(node->parameters()))
        check_parameter(node->parameters()[index]);
}

void check_binding_name(Node* node) {
    if (is_binding_pattern(node)) {
        for (auto element : node->elements()) check_binding_name(element);
    } else if (is_binding_element(node)) {
        auto name = node->property_name();
        if (name && is_computed_property_name(name) && is_entity_name_expression(name->expression()))
            check_entity_name(name->expression());
        if (node->name()) check_binding_name(node->name());
    }
}

void check_binding_element(Node* node) {
    if (!is_binding_visible(node)) return;
    if (!is_binding_pattern(node->name())) return check_type(node);
    for (auto element : node->name()->elements()) check_binding_element(element);
}

void check_variable(Node* node) {
    auto name = node->name();
    if (file->commonjs_module_indicator && is_variable_declaration_initialized_to_require(node)) {
        if (!is_object_binding_pattern(name)) return;
        for (auto e : name->elements()) {
            auto property = e->property_name();
            if (!is_identifier(e->name()) || e->as_binding_element()->dot_dot_dot_token
                || property && is_dynamic_name(property))
                check_binding_element(e);
        }
        return;
    }
    if (is_binding_pattern(name) && has_initializers(name)) return check_binding_element(node);
    keep_context = true;
    check_binding_name(name);
    check_type(node);
    check_initializer(node);
}

bool check_statement(Node* node) {
    late_marked_statements = Core::filter(late_marked_statements, [&](Node* n) { return n != node; });
    if (is_internal(node)) return false;
    if (is_any_import_syntax(node)) return check_import(node);
    if (is_invisible_declaration(node) || is_implementation_of_overload(node)) return false;
    if (expando_hosts.has(node) || deferred_expando_assignments.find(node).b) {
        check_deferred_expandos(node);
        return expando_hosts.has(node);
    }
    Restore saved_enclosing(enclosing_declaration);
    Restore saved_context(context);
    Restore saved_name(error_name_node);
    if (is_enclosing_declaration(node)) enclosing_declaration = node;
    if (can_produce_diagnostics(node)) context = {node};
    switch (node->kind) {
        case KindTypeAliasDeclaration: case KindJSTypeAliasDeclaration:
            visit(node->type());
            visit_all(node->type_parameter_list());
            break;
        case KindInterfaceDeclaration:
            visit_all(node->type_parameter_list());
            visit_all(node->as_interface_declaration()->heritage_clauses);
            visit_all(node->as_interface_declaration()->members);
            break;
        case KindFunctionDeclaration:
            report_expandos(node);
            check_signature(node);
            break;
        case KindModuleDeclaration: check_module(node->as_module_declaration()); break;
        case KindClassDeclaration: check_class(node); break;
        case KindEnumDeclaration: check_enum(node->as_enum_declaration()); break;
        case KindVariableStatement: {
            auto declarations =
                node->as_variable_statement()->declaration_list->as_variable_declaration_list()->declarations;
            if (!Core::some<Node*>(declarations->nodes, [&](Node* n) { return is_binding_visible(n); })) return false;
            visit_all(declarations);
            break;
        }
    }
    return true;
}

void check_late_marked_statements() {
    while (len(late_marked_statements) > 0) {
        auto node = late_marked_statements[0];
        if (check_statement(node)) checked_statements.add(node);
    }
}

bool check_import(Node* node) {
    if (is_import_equals_declaration(node)) {
        if (!is_visible(node)) return false;
        auto reference = node->as_import_equals_declaration()->module_reference;
        if (is_external_module_reference(reference)) return true;
        Restore saved_context(context);
        context = {node};
        check_entity_name(reference);
        return true;
    }
    auto clause = node->as_import_declaration()->import_clause;
    if (!clause || clause->name() && is_visible(clause)) return true;
    auto bindings = clause->as_import_clause()->named_bindings;
    if (!bindings) return false;
    if (is_namespace_import(bindings)) return is_visible(bindings);
    if (Core::some(bindings->elements(), [&](Node* n) { return is_visible(n); })) return true;
    if (!is_import_required_by_augmentation(node->as_import_declaration())) return false;
    if (isolated_declarations) {
        error(
            node,
            Declaration_emit_for_this_file_requires_preserving_this_import_for_augmentations_This_is_not_supported_with_isolatedDeclarations);
    }
    return true;
}

void check_module(ModuleDeclaration* node) {
    auto body = node->BodyBase::body;
    if (!body || body->kind != KindModuleBlock) return visit(body);
    visit_all(body->statement_list());
    check_late_marked_statements();
}

void check_enum(EnumDeclaration* node) {
    if (!isolated_declarations) return;
    c->compute_enum_member_values(node->as_node());
    for (auto member : node->members->nodes) {
        if (is_internal(member) || !member->initializer() || is_computed_property_name(member->name())) continue;
        if (!c->enum_member_links.has(member) || !c->enum_member_links.get(member)->value.has_external_references)
            continue;
        error(
            member,
            Enum_member_initializers_must_be_computable_without_references_to_external_symbols_with_isolatedDeclarations);
    }
}

void check_class(Node* node) {
    enclosing_declaration = node;
    error_name_node = node->name();
    fallback_stack.push(node);
    check_type_parameters(node);
    check_class_members(node);
    auto base = get_class_extends_heritage_element(node);
    if (base && !is_entity_name_expression(base->expression()) && base->expression()->kind != KindNullKeyword) {
        report_inference_fallback(base->expression());
        context = {base, ErrorContextExtendsClause};
        if (write([&](auto* b) { return b->serialize_type_for_expression(base->expression()); })) find_type(base);
        visit_all(base->type_argument_list());
    }
    visit_all(node->class_like_data()->heritage_clauses);
    fallback_stack.pop();
}

void check_class_expression(Node* node) {
    Restore saved_enclosing(enclosing_declaration);
    Restore saved_in_class(in_class_expression);
    enclosing_declaration = node;
    in_class_expression = true;
    check_class_members(node);
    check_type_parameters(node);
    visit_all(node->class_like_data()->heritage_clauses);
}

void check_class_members(Node* node) {
    if (is_in_js_file(node)) check_this_properties(node);
    if (auto constructor = find_constructor_declaration(node); constructor) {
        Restore saved_context(context);
        for (auto parameter : constructor->parameters()) {
            if (!has_syntactic_modifier(parameter, ModifierFlagsParameterPropertyModifier) || is_internal(parameter))
                continue;
            context = {parameter};
            if (is_identifier(parameter->name())) {
                check_type(parameter);
                if (auto [type, ok] = findings ? findings->types.find(parameter) : Tup2<Str, bool>(); ok) {
                    findings->properties.set(parameter, type);
                    findings->types.del(parameter);
                }
                check_initializer(parameter);
            } else {
                check_binding_element(parameter);
            }
        }
    }
    check_index_signatures(node);
    visit_all(node->class_like_data()->members);
}

void check_index_signatures(Node* class_node) {
    auto symbol = class_node->symbol();
    auto infos = Slices::clone(c->get_index_infos_of_type(c->get_type_of_symbol(symbol)));
    if (auto index_symbol = c->get_index_symbol(symbol); index_symbol)
        infos.push_all(
            c->get_index_infos_of_index_symbol(index_symbol, SymbolMap::list(c->get_members_of_symbol(symbol))));
    for (auto info : infos) {
        if (info->declaration || info == c->any_base_type_index_info) continue;
        auto is_nameable = [&](Node* member) {
            auto name = member->name();
            return name && is_computed_property_name(name) && is_entity_name_expression(name->expression())
                && c->is_entity_name_visible(name->expression(), enclosing_declaration, false).accessibility
                == Printer::SymbolAccessibilityAccessible;
        };
        if (len(info->components) == 0 || !every(info->components, is_nameable)) {
            if (write([&](auto* b) { return b->index_info_to_index_signature_declaration_helper(info, nullptr); })
                && findings)
                findings->signatures.ref(class_node).push(written);
            continue;
        }
        for (auto member : info->components) {
            if (c->has_late_bindable_name(member)) continue;
            auto name = get_first_identifier(member->name()->expression());
            auto name_symbol =
                c->resolve_name(name, name->text(), SymbolFlagsValue | SymbolFlagsExportValue, nullptr, true, false);
            if (name_symbol) track_symbol(name_symbol, enclosing_declaration, SymbolFlagsValue);
            if (write([&](auto* b) { return b->type_to_type_node(c->get_type_of_symbol(member->symbol())); })
                && findings)
                findings->signatures.ref(class_node)
                    .push((Ast::is_static(member) ? Str("static ") : Str())
                          + (info->is_readonly ? Str("readonly ") : Str()) + Scanner::get_text_of_node(member->name())
                          + (member->postfix_token() && member->postfix_token()->kind == KindQuestionToken ? Str("?: ")
                                                                                                           : Str(": "))
                          + written);
        }
    }
}

void check_exported_value(Node* node) {
    fallback_stack.push(node);
    check_type(node);
    fallback_stack.pop();
}

void check_export_assignment(Node* node, Node* assignment, Node* expression) {
    if (is_identifier(expression) && (is_source_file(node->parent) || is_module_block(node->parent))) return;
    context = {node, ErrorContextDefaultExport};
    fallback_stack.push(assignment);
    auto value = skip_outer_expressions(expression, OEKExpressionTypePassthrough);
    if (is_class_expression(value)) {
        check_class_expression(value);
    } else if (is_function_like(value)) {
        Node* signature = value->function_like_data()->full_signature;
        if (!signature) signature = assignment->type();
        if (signature) visit(signature);
        else check_signature(value);
    } else if (!is_primitive_literal_value(unwrap_parentheses(expression), true) || !check_literal_value(assignment)) {
        check_type(assignment);
    }
    if (findings && !findings->types.has(assignment) && !findings->values.has(assignment)) {
        int errors = len(diagnostics);
        check_type(assignment);
        diagnostics = diagnostics.to(errors);
    }
    fallback_stack.pop();
}

void check_commonjs_exports(Node* node, bool module_exports) {
    Restore saved_context(context);
    Restore saved_name(error_name_node);
    Restore saved_keep(keep_context);
    if (can_produce_diagnostics(node) && !keep_context) context = {node};
    if (node->kind == KindTypeLiteral || node->kind == KindMappedType)
        keep_context = keep_context || !is_type_or_js_type_alias_declaration(node->parent);
    auto kind = get_assignment_declaration_kind(node);
    if (module_exports) {
        if (kind == JSDeclarationKindModuleExports)
            check_export_assignment(node->parent, node, node->as_binary_expression()->right);
    } else if (kind == JSDeclarationKindProperty) {
        check_expando_assignment(node);
    } else if (file->commonjs_module_indicator) {
        if (kind == JSDeclarationKindExportsProperty)
            check_commonjs_export(node, get_element_or_property_access_name(node->as_binary_expression()->left));
        else if (kind == JSDeclarationKindObjectDefinePropertyExports)
            check_commonjs_export(node, node->arguments()[1]);
    }
    node->for_each_child([&](Node* child) -> bool {
        check_commonjs_exports(child, module_exports);
        return false;
    });
}

void check_commonjs_export(Node* node, Node* name) {
    auto is_literal = is_string_literal_like(name) || is_numeric_literal(name);
    auto text = is_literal || is_identifier(name) ? name->text() : Str("");
    if (text != "" && common_js_exports.has(text)) return;
    common_js_exports.add(text);
    if (is_binary_expression(node)) {
        auto value = node->as_binary_expression()->right;
        auto is_top_level = is_expression_statement(node->parent) && is_source_file(node->parent->parent);
        if (is_top_level && is_identifier(value) && node->symbol() && len(node->symbol()->declarations()) == 1)
            return check_entity_name(value);
        if (value = unwrap_parentheses(value); is_class_expression(value)) {
            Restore saved_watched(watched_class_symbol);
            if (value->name() && value->name()->text() != "") watched_class_symbol = value->symbol();
            return check_class_expression(value);
        }
    }
    auto keyword = Scanner::string_to_token(text);
    auto is_name = is_identifier(name)
        || is_literal && Scanner::is_identifier_text(text, LanguageVariantStandard) && keyword == KindUnknown;
    if (is_name && text != "default") {
        auto declaration = referenced_declaration(name);
        if (!declaration || declaration == node) return check_exported_value(node);
    }
    context = {node, ErrorContextDefaultExport};
    check_exported_value(node);
}

Node* referenced_declaration(Node* name) {
    auto symbol = c->get_resolved_symbol_or_nil(name);
    if (!symbol)
        symbol = c->resolve_name(name, name->text(), SymbolFlagsExportValue | SymbolFlagsValue | SymbolFlagsAlias,
                                 nullptr, false, false);
    return symbol ? +c->get_export_symbol_of_value_symbol_if_exported(symbol)->value_declaration() : nullptr;
}

Slice<Symbol*> expando_properties(Node* function) {
    auto symbol = c->get_symbol_of_declaration(function);
    if (!symbol) return nullptr;
    return Core::filter(c->get_properties_of_type(c->get_type_of_symbol(symbol)),
                        [](Symbol* p) { return is_expando_property_declaration(p->value_declaration()); });
}

void report_expandos(Node* function) {
    if (!isolated_declarations) return;
    for (auto property : expando_properties(function)) {
        Node* target = property->value_declaration();
        if (is_binary_expression(target)) target = target->as_binary_expression()->left;
        error(
            target,
            Assigning_properties_to_functions_without_declaring_them_is_not_supported_with_isolatedDeclarations_Add_an_explicit_declaration_for_the_properties_assigned_to_this_function);
    }
}

bool is_child_of_expando(Node* node) {
    for (; node && !is_source_file(node) && !is_block(node); node = node->parent) {
        if (!is_expando_property_declaration(node)
            || !is_property_access_expression(node->as_binary_expression()->left))
            continue;
        auto name = get_leftmost_access_expression(node->as_binary_expression()->left);
        auto function = is_identifier(name) ? referenced_declaration(name) : nullptr;
        if (function && len(expando_properties(function)) > 0) return true;
    }
    return false;
}

void check_expando_assignment(Node* node) {
    auto left = node->as_binary_expression()->left;
    auto value = node->as_binary_expression()->right;
    auto symbol = node->symbol();
    if (!symbol || !(symbol->flags() & SymbolFlagsAssignment)) return;
    auto name = get_leftmost_access_expression(left);
    auto declaration = name && is_identifier(name) ? referenced_declaration(name) : nullptr;
    if (!declaration || !declaration->symbol() || is_internal(declaration)) return;
    if (is_variable_declaration(declaration) && (declaration->type() || !is_function_like(declaration->initializer())))
        return;
    if (is_function_declaration(declaration) && declaration->function_like_data()->full_signature) return;
    Str property{};
    if (is_property_access_expression(left)) property = left->name()->text();
    else if (auto [text, ok] = c->try_get_element_access_expression_name(left->as_element_access_expression()); ok)
        property = text;
    if (!Scanner::is_identifier_text(property, LanguageVariantStandard)) return;
    if (is_invisible_declaration(declaration))
        return deferred_expando_assignments.ref(expando_statement(declaration)).push(node);
    auto is_overload_without_body = [](Node* n) { return is_function_declaration(n) && !n->body(); };
    if (is_function_declaration(declaration) && every(declaration->symbol()->declarations(), is_overload_without_body))
        return;
    check_expando_host(declaration);
    Restore saved_context(context);
    Restore saved_name(error_name_node);
    if (!keep_context) context = {node};
    if (is_identifier(value)) {
        if (findings)
            findings->expandos.ref(expando_statement(declaration)).push({property, value->text(), true, false});
        return check_entity_name(value);
    }
    auto is_taken = c->resolve_name(enclosing_declaration, property,
                                    SymbolFlagsValue | SymbolFlagsType | SymbolFlagsNamespace, nullptr, false, false);
    bool is_reserved = is_taken || is_non_contextual_keyword(Scanner::string_to_token(property));
    auto local_name = is_reserved ? Str("(") + property + ")" : property;
    auto factory = node_builder->impl->f;
    auto module =
        factory->make<ModuleDeclaration>(nullptr, KindNamespaceKeyword, name, nullptr,
                                         factory->make<ModuleBlock>(factory->new_node_list(slice_of<Node*>())));
    module->parent = enclosing_declaration;
    module->declaration_data()->symbol = declaration->symbol();
    auto locals = new_symbol_table();
    locals->set(local_name, symbol);
    module->locals_container_data()->locals = locals;
    Restore saved_enclosing(enclosing_declaration);
    enclosing_declaration = module;
    check_type(node);
    if (findings)
        findings->expandos.ref(expando_statement(declaration))
            .push({property, findings->types[node], false, is_reserved});
}

void check_expando_host(Node* declaration) {
    auto statement = expando_statement(declaration);
    if (expando_hosts.has(statement)) return;
    if (is_class_declaration(declaration)) {
        check_statement(declaration);
        return expando_hosts.add(statement);
    }
    Restore saved_context(context);
    Restore saved_name(error_name_node);
    if (!keep_context) context = {declaration};
    check_signature(is_variable_declaration(declaration) ? +declaration->initializer() : declaration);
    report_expandos(declaration);
    expando_hosts.add(statement);
    if (checked_statements.has(statement)) check_deferred_expandos(statement);
}

void check_deferred_expandos(Node* host) {
    auto assignments = deferred_expando_assignments[host];
    deferred_expando_assignments.del(host);
    for (auto assignment : assignments) check_expando_assignment(assignment);
}

void check_this_properties(Node* class_node) {
    this_properties = {};
    for (auto member : class_node->class_like_data()->members->nodes)
        if (member->name()) this_properties.add(this_property_key(member->name(), member, Ast::is_static(member)));
    for (auto member : class_node->class_like_data()->members->nodes) {
        member->for_each_child([&](Node* child) -> bool {
            check_this_property(child, class_node);
            return false;
        });
    }
}

void check_this_property(Node* node, Node* class_node) {
    auto container = get_this_container(node, false, false);
    if (container->parent != class_node) return;
    auto check = [&] {
        if (get_assignment_declaration_kind(node) != JSDeclarationKindThisProperty) return;
        auto symbol = c->get_resolved_symbol_or_nil(node);
        if (!symbol && node->symbol()) symbol = c->get_merged_symbol(node->symbol());
        if (!symbol || !c->get_export_symbol_of_value_symbol_if_exported(symbol)->value_declaration()) return;
        auto name = get_name_of_declaration(node);
        auto key = this_property_key(name, node,
                                     has_static_modifier(container) || is_class_static_block_declaration(container));
        if (this_properties.has(key)) return;
        this_properties.add(key);
        if (is_derived_class(class_node)) {
            report_inference_fallback(class_node);
            if (is_inherited_this_property(c, node)) return;
        }
        if (has_dynamic_name(node)) {
            if (!is_string_literal_like(name) && !is_numeric_literal(name) && !is_keyword(name->kind)) return;
            check_dynamic_name(node);
        }
        if (key.name == "constructor") return;
        check_type(node);
        if (!findings) return;
        auto flags = Checker::get_declaration_modifier_flags_from_symbol_ex(symbol, false);
        Str line = flags & ModifierFlagsPrivate ? Str("private ")
            : flags & ModifierFlagsProtected    ? Str("protected ")
                                                : Str();
        if (key.is_static) line = line + "static ";
        if (c->is_readonly_symbol(symbol)) line = line + "readonly ";
        line = line + Scanner::get_text_of_node(name);
        findings->signatures.ref(class_node)
            .push(flags & ModifierFlagsPrivate ? line : line + ": " + findings->types[node]);
    };
    check();
    node->for_each_child([&](Node* child) -> bool {
        check_this_property(child, class_node);
        return false;
    });
}
