// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
NodeVisitor* get_existing_node_tree_visitor(NodeBuilderImpl* b, RecoveryBoundary* bound) {
    NodeVisitor*& visitor = *create<NodeVisitor*>();
    Func<Node*(Node*, Node*, Symbol*)> attach_symbol_to_leftmost_identifier =
        own([=](Node* leftmost, Node* node, Symbol* sym) mutable -> Node* {
            NodeVisitor*& vis = *create<NodeVisitor*>();
            Func<Node*(Node*)> visitor_func = own([=, &vis](Node* node) mutable -> Node* {
                if (node == leftmost) {
                    Node* name{};
                    if (sym) {
                        auto type = b->ch->get_declared_type_of_symbol(sym);
                        if (sym->flags() & SymbolFlagsTypeParameter) name = b->type_parameter_to_name(type)->as_node();
                    }
                    if (!name) name = b->f->new_identifier(node->text());
                    name = b->set_text_range(name, node);
                    b->e->verbatim.add(name);
                    return name;
                }
                return b->set_text_range(node->visit_each_child(vis), node);
            });
            vis = new_node_visitor(visitor_func, b->f, NodeVisitorHooks{});
            return visitor_func(node);
        });
    Func<Tup2<bool, Node*>(Node*)> track_existing_entity_name = own([=](Node* node) mutable -> Tup2<bool, Node*> {
        auto enclosing_declaration = b->ctx->enclosing_declaration;
        bool introduces_error = false;
        auto leftmost = get_first_identifier(node);
        if (is_in_js_file(node)
            && (is_exports_identifier(leftmost) || is_module_exports_access_expression(leftmost->parent)
                || is_qualified_name(leftmost->parent)
                    && is_module_identifier(leftmost->parent->as_qualified_name()->left)
                    && is_exports_identifier(leftmost->parent->as_qualified_name()->right))) {
            return {true, b->set_text_range(b->f->deep_clone_node(node), node)};
        }
        auto meaning = get_meaning_of_entity_name_reference(node);
        Symbol* sym{};
        if (is_this_identifier(leftmost)) {
            sym = b->ch->get_symbol_of_declaration(b->ch->get_this_container(leftmost, false, false));
            if (b->ch->is_symbol_accessible(sym, leftmost, meaning, false).accessibility
                != Printer::SymbolAccessibilityAccessible) {
                introduces_error = true;
                b->ctx->tracker->report(Nodebuilder::ProblemInaccessibleThis);
            }
            return {introduces_error, attach_symbol_to_leftmost_identifier(leftmost, node, sym)};
        }
        sym = b->ch->resolve_entity_name(leftmost, meaning, true, true, nullptr);
        if (b->ctx->enclosing_declaration && !(sym && (sym->flags() & SymbolFlagsTypeParameter))) {
            sym = b->ch->get_export_symbol_of_value_symbol_if_exported(sym);
            auto sym_at_location =
                b->ch->resolve_entity_name(leftmost, meaning, true, true, b->ctx->enclosing_declaration);
            if (sym_at_location == b->ch->unknown_symbol || !sym_at_location && sym
                || sym_at_location && sym
                    && !b->ch->get_symbol_if_same_reference(
                        b->ch->get_export_symbol_of_value_symbol_if_exported(sym_at_location), sym)) {
                if (sym_at_location != b->ch->unknown_symbol) b->ctx->tracker->report_inference_fallback(node);
                return {true, b->set_text_range(b->f->deep_clone_node(node), node)};
            }
            sym = sym_at_location;
        }
        if (sym) {
            if ((sym->flags() & SymbolFlagsFunctionScopedVariable) && sym->value_declaration()) {
                if (is_part_of_parameter_declaration(sym->value_declaration())
                    || is_jsdoc_parameter_tag(sym->value_declaration()))
                    return {introduces_error, attach_symbol_to_leftmost_identifier(leftmost, node, sym)};
            }
            if (!(sym->flags() & SymbolFlagsTypeParameter) && !is_declaration_name(node)
                && b->ch->is_symbol_accessible(sym, enclosing_declaration, meaning, false).accessibility
                    != Printer::SymbolAccessibilityAccessible) {
                b->ctx->tracker->report_inference_fallback(node);
                introduces_error = true;
            } else {
                b->ctx->tracker->track_symbol(sym, enclosing_declaration, meaning);
            }
            return {introduces_error, attach_symbol_to_leftmost_identifier(leftmost, node, sym)};
        }
        return {introduces_error, b->set_text_range(b->f->deep_clone_node(node), node)};
    });
    Func<Node*(Node*)>& try_visit_simple_type_node = *create<Func<Node*(Node*)>>();
    Func<Node*(Node*)> try_visit_indexed_access =
        own([=, &try_visit_simple_type_node, &visitor](Node* node) mutable -> Node* {
            auto result_object_type = try_visit_simple_type_node(node->as_indexed_access_type_node()->object_type);
            if (!result_object_type) return nullptr;
            return b->set_text_range(b->f->update<IndexedAccessTypeNode>(
                                         node->as_indexed_access_type_node(), result_object_type,
                                         visitor->visit_node(node->as_indexed_access_type_node()->index_type)),
                                     node);
        });
    Func<Node*(Node*)> try_visit_key_of = own([=, &try_visit_simple_type_node](Node* node) mutable -> Node* {
        auto to = node->as_type_operator_node();
        auto t = try_visit_simple_type_node(to->type);
        if (!t) return nullptr;
        return b->set_text_range(b->f->update<TypeOperatorNode>(to, to->operator_, t), node);
    });
    Func<Node*(Node*)> try_visit_type_query = own([=, &visitor](Node* node) mutable -> Node* {
        auto [introduces_error, expr_name] = track_existing_entity_name(node->as_type_query_node()->expr_name);
        if (!introduces_error) {
            return b->set_text_range(
                b->f->update<TypeQueryNode>(
                    node->as_type_query_node(), expr_name,
                    visitor->visit_nodes(+node->as_type_query_node()->NodeWithTypeArgumentsBase::type_arguments)),
                node);
        }
        auto serialized_name = b->serialize_type_name(
            node->as_type_query_node()->expr_name, true,
            visitor->visit_nodes(+node->as_type_query_node()->NodeWithTypeArgumentsBase::type_arguments));
        if (serialized_name) return b->set_text_range(serialized_name, node->as_type_query_node()->expr_name);
        return nullptr;
    });
    Func<Node*(Node*)> try_visit_type_reference = own([=, &visitor](Node* node) mutable -> Node* {
        if (is_const_type_reference(node)) return nullptr;
        auto s = b->try_get_resolved_symbol_from_type_node(node);
        if (!s) return nullptr;
        if (s->flags() & SymbolFlagsTypeParameter) {
            auto declared_type = b->ch->get_declared_type_of_symbol(s);
            if (b->ctx->mapper && get_mapped_type(declared_type, b->ctx->mapper) != declared_type) return nullptr;
        }
        if (!b->can_reuse_existing_js_type_node(node, b->get_type_from_type_node(node, false))) return nullptr;
        auto [introduces_error, new_name] = track_existing_entity_name(node->as_type_reference_node()->type_name);
        if (!introduces_error) {
            auto type_arguments =
                visitor->visit_nodes(+node->as_type_reference_node()->NodeWithTypeArgumentsBase::type_arguments);
            return b->set_text_range(
                b->f->update<TypeReferenceNode>(node->as_type_reference_node(), new_name, type_arguments), node);
        } else {
            auto serialized_name = b->serialize_type_name(
                node->as_type_reference_node()->type_name, false,
                visitor->visit_nodes(+node->as_type_reference_node()->NodeWithTypeArgumentsBase::type_arguments));
            if (serialized_name) return b->set_text_range(serialized_name, node->as_type_reference_node()->type_name);
            return nullptr;
        }
    });
    try_visit_simple_type_node = own([=, &visitor](Node* node) mutable -> Node* {
        auto inner_node = skip_parentheses(node);
        switch (inner_node->kind) {
            case KindTypeReference: return try_visit_type_reference(inner_node);
            case KindTypeQuery: return try_visit_type_query(inner_node);
            case KindIndexedAccessType: return try_visit_indexed_access(inner_node);
            case KindTypeOperator:
                if (inner_node->as_type_operator_node()->operator_ == KindKeyOfKeyword)
                    return try_visit_key_of(inner_node);
                break;
        }
        return visitor->visit_node(node);
    });
    Func<Node*(Node*)> visit_existing_node_tree_symbols_worker = own([=, &visitor](Node* node) mutable -> Node* {
        auto factory = b->f;
        auto fail = [&](Node* node) {
            bound->mark_error(nullptr);
            return node;
        };
        if (node->kind == KindJSDocTypeExpression) return visitor->visit_node(node->as_jsdoc_type_expression()->type);
        if (node->kind == KindJSDocAllType) return factory->new_token(KindAnyKeyword);
        if (node->kind == KindJSDocNullableType) {
            auto union_members = slice_of<Node*>(visitor->visit_node(node->as_jsdoc_nullable_type()->type),
                                                 factory->make<LiteralTypeNode>(factory->new_token(KindNullKeyword)));
            return factory->make<UnionTypeNode>(factory->new_node_list(union_members));
        }
        if (node->kind == KindJSDocOptionalType) {
            auto union_members = slice_of<Node*>(visitor->visit_node(node->as_jsdoc_optional_type()->type),
                                                 factory->new_token(KindUndefinedKeyword));
            return factory->make<UnionTypeNode>(factory->new_node_list(union_members));
        }
        if (node->kind == KindJSDocNonNullableType)
            return visitor->visit_node(node->as_jsdoc_non_nullable_type()->type);
        if (node->kind == KindJSDocVariadicType)
            return factory->make<ArrayTypeNode>(visitor->visit_node(node->as_jsdoc_variadic_type()->type));
        if (node->kind == KindJSDocTypeLiteral) {
            Slice<Node*> members{};
            for (auto t : node->as_jsdoc_type_literal()->jsdoc_property_tags) {
                if (t->kind != KindJSDocPropertyTag && t->kind != KindJSDocParameterTag) continue;
                auto n = t->name();
                auto name = visitor->visit_node(get_last_identifier_of_entity_name(n));
                auto should_be_optional = t->as_jsdoc_parameter_or_property_tag()->is_bracketed
                    || t->type_expression() && t->type_expression()->kind == KindJSDocOptionalType;
                Node* question = should_be_optional ? factory->new_token(KindQuestionToken) : nullptr;
                auto ty = visitor->visit_node(t->type_expression());
                members.push(factory->make<PropertySignatureDeclaration>(nullptr, name, question, ty, nullptr));
            }
            return factory->make<TypeLiteralNode>(factory->new_node_list(members));
        }
        if (is_type_reference_node(node) && is_identifier(node->as_type_reference_node()->type_name)
            && node->as_type_reference_node()->type_name->as_identifier()->text == "") {
            auto replacement = factory->new_token(KindAnyKeyword);
            b->e->set_original(replacement, node);
            return replacement;
        }
        if (is_this_type_node(node)) return node;
        if (is_type_parameter_declaration(node)) {
            auto [_1, new_name] = track_existing_entity_name(node->name());
            ModifierList* modifiers = visitor->visit_nodes(node->modifiers());
            Node* constraint = visitor->visit_node(node->as_type_parameter_declaration()->constraint);
            Node* expression = visitor->visit_node(node->as_type_parameter_declaration()->expression);
            Node* default_type = visitor->visit_node(node->as_type_parameter_declaration()->default_type);
            return factory->update<TypeParameterDeclaration>(node->as_type_parameter_declaration(), modifiers, new_name,
                                                             constraint, expression, default_type);
        }
        if (is_indexed_access_type_node(node)) {
            auto result = try_visit_indexed_access(node);
            return result ? result : fail(node);
        }
        if (is_type_reference_node(node)) {
            auto result = try_visit_type_reference(node);
            return result ? result : fail(node);
        }
        if (is_type_query_node(node)) {
            auto result = try_visit_type_query(node);
            return result ? result : fail(node);
        }
        if (is_type_operator_node(node)) {
            if (node->as_type_operator_node()->operator_ == KindUniqueKeyword
                && node->as_type_operator_node()->type->kind == KindSymbolKeyword) {
                auto non_fake_enclosing = b->get_enclosing_declaration_ignoring_fake_scope();
                auto same_scope = find_ancestor(node, [&](Node* a) { return a == non_fake_enclosing; });
                if (!same_scope) {
                    bound->mark_error(nullptr);
                    return node;
                }
            } else if (node->as_type_operator_node()->operator_ == KindKeyOfKeyword) {
                auto result = try_visit_key_of(node);
                return result ? result : fail(node);
            }
        }
        if (is_literal_import_type_node(node)) {
            if (node->as_import_type_node()->attributes
                && node->as_import_type_node()->attributes->as_import_attributes()->token == KindAssertKeyword) {
                return fail(node);
            }
            if (auto t = b->get_type_from_type_node(node, true); !t) return fail(node);
            auto original_spec = node->as_import_type_node()->argument->as_literal_type_node()->literal;
            auto specifier = b->rewrite_module_specifier(node, original_spec);
            if (original_spec == specifier) specifier = visitor->visit_node(specifier);
            auto arg = node->as_import_type_node()->argument;
            if (specifier != original_spec) arg = factory->make<LiteralTypeNode>(specifier);
            Node* attributes = visitor->visit_node(node->as_import_type_node()->attributes);
            Node* qualifier = visitor->visit_node(node->as_import_type_node()->qualifier);
            NodeList* new_type_arguments =
                visitor->visit_nodes(+node->as_import_type_node()->NodeWithTypeArgumentsBase::type_arguments);
            return factory->update<ImportTypeNode>(node->as_import_type_node(), node->as_import_type_node()->is_type_of,
                                                   arg, attributes, qualifier, new_type_arguments);
        }
        if (node->name() && node->name()->kind == KindComputedPropertyName && !b->ch->has_late_bindable_name(node)) {
            if (!has_dynamic_name(node)) return visitor->visit_each_child(node);
            auto should_remove_declaration =
                !((b->ctx->internal_flags & Nodebuilder::InternalFlagsAllowUnresolvedNames)
                  && is_entity_name_expression(node->name()->as_computed_property_name()->expression)
                  && (b->ch->check_computed_property_name(node->name())->flags_ & TypeFlagsAny));
            if (should_remove_declaration) return nullptr;
        }
        if ((is_function_like(node)
             || (is_property_declaration(node) || is_property_signature_declaration(node)
                 || is_parameter_declaration(node))
                 && !node->initializer())
            && !node->type()) {
            auto visited = visitor->visit_each_child(node);
            if (visited == node) visited = b->set_text_range(node->clone(factory), node);
            node = visited;
            auto new_type = factory->new_token(KindAnyKeyword);
            switch (node->kind) {
                case KindPropertyDeclaration:
                    return factory->update<PropertyDeclaration>(node->as_property_declaration(), node->modifiers(),
                                                                node->name(), node->postfix_token(), new_type, nullptr);
                case KindPropertySignature:
                    return factory->update<PropertySignatureDeclaration>(node->as_property_signature_declaration(),
                                                                         node->modifiers(), node->name(),
                                                                         node->postfix_token(), new_type, nullptr);
                case KindParameter:
                    return factory->update<ParameterDeclaration>(
                        node->as_parameter_declaration(), nullptr, node->as_parameter_declaration()->dot_dot_dot_token,
                        node->name(), node->as_parameter_declaration()->question_token, new_type, nullptr);
                case KindMethodSignature:
                    return factory->update<MethodSignatureDeclaration>(
                        node->as_method_signature_declaration(), node->modifiers(), node->name(),
                        node->as_method_signature_declaration()->NamedMemberBase::postfix_token,
                        node->as_method_signature_declaration()->FunctionLikeBase::type_parameters,
                        node->as_method_signature_declaration()->FunctionLikeBase::parameters, new_type);
                case KindCallSignature:
                    return factory->update<CallSignatureDeclaration>(
                        node->as_call_signature_declaration(),
                        node->as_call_signature_declaration()->FunctionLikeBase::type_parameters,
                        node->as_call_signature_declaration()->FunctionLikeBase::parameters, new_type);
                case KindJSDocSignature:
                    return factory->update<JSDocSignature>(node->as_jsdoc_signature(),
                                                           node->as_jsdoc_signature()->type_parameters,
                                                           node->as_jsdoc_signature()->parameters, new_type);
                case KindConstructSignature:
                    return factory->update<ConstructSignatureDeclaration>(
                        node->as_construct_signature_declaration(),
                        node->as_construct_signature_declaration()->FunctionLikeBase::type_parameters,
                        node->as_construct_signature_declaration()->FunctionLikeBase::parameters, new_type);
                case KindIndexSignature:
                    return factory->update<IndexSignatureDeclaration>(
                        node->as_index_signature_declaration(), node->modifiers(),
                        node->as_index_signature_declaration()->FunctionLikeBase::parameters, new_type);
                case KindFunctionType:
                    return factory->update<FunctionTypeNode>(
                        node->as_function_type_node(), node->as_function_type_node()->FunctionLikeBase::type_parameters,
                        node->as_function_type_node()->FunctionLikeBase::parameters, new_type);
                case KindConstructorType:
                    return factory->update<ConstructorTypeNode>(
                        node->as_constructor_type_node(), node->modifiers(),
                        node->as_constructor_type_node()->FunctionLikeBase::type_parameters,
                        node->as_constructor_type_node()->FunctionLikeBase::parameters, new_type);
            }
        }
        if (is_computed_property_name(node)
            && is_entity_name_expression(node->as_computed_property_name()->expression)) {
            auto [introduces_error, result] = track_existing_entity_name(node->as_computed_property_name()->expression);
            if (introduces_error) return visitor->visit_each_child(fail(node));
            return factory->update<ComputedPropertyName>(node->as_computed_property_name(), result);
        }
        if (is_type_predicate_node(node)) {
            Node* parameter_name{};
            if (is_identifier(node->as_type_predicate_node()->parameter_name)) {
                auto [introduces_error, result] =
                    track_existing_entity_name(node->as_type_predicate_node()->parameter_name);
                if (introduces_error) bound->mark_error(nullptr);
                parameter_name = result;
            } else {
                parameter_name = node->as_type_predicate_node()->parameter_name->clone(factory);
            }
            Node* asserts_modifier = visitor->visit_node(node->as_type_predicate_node()->asserts_modifier);
            Node* type = visitor->visit_node(node->as_type_predicate_node()->type);
            return factory->update<TypePredicateNode>(node->as_type_predicate_node(), asserts_modifier, parameter_name,
                                                      type);
        }
        if (is_conditional_type_node(node)) {
            auto check_type = visitor->visit_node(node->as_conditional_type_node()->check_type);
            Func<void()> dispose =
                b->enter_new_scope(node, nullptr, b->ch->get_infer_type_parameters(node), nullptr, nullptr);
            auto extends_type = visitor->visit_node(node->as_conditional_type_node()->extends_type);
            auto true_type = visitor->visit_node(node->as_conditional_type_node()->true_type);
            dispose();
            auto false_type = visitor->visit_node(node->as_conditional_type_node()->false_type);
            return factory->update<ConditionalTypeNode>(node->as_conditional_type_node(), check_type, extends_type,
                                                        true_type, false_type);
        }
        if (is_tuple_type_node(node)
            || !(b->ctx->flags & Nodebuilder::FlagsMultilineObjectLiterals) && is_type_literal_node(node)
            || is_mapped_type_node(node)) {
            auto res = visitor->visit_each_child(node);
            return res == node ? b->set_text_range(node->clone(factory), node) : res;
        }
        if (is_string_literal_like(node)) {
            auto c = node->clone(b->f);
            b->e->verbatim.add(c);
            return c;
        }
        return visitor->visit_each_child(node);
    });
    bool& non_local_node = *alloc<bool>(true);
    visitor = new_node_visitor(
        own([=](Node* node) mutable -> Node* {
            if (bound->had_error) return node;
            auto scope_before = bound->start_recovery_scope();
            Func<void()> exit{};
            if (is_function_like(node)) {
                auto sig = b->ch->get_signature_from_declaration(node);
                exit = b->enter_new_scope(node, sig->parameters, sig->type_parameters(), nullptr, nullptr);
            } else if (is_mapped_type_node(node)) {
                auto type_param = b->ch->get_declared_type_of_type_parameter(
                    b->ch->get_symbol_of_declaration(node->as_mapped_type_node()->type_parameter));
                exit = b->enter_new_scope(node, nullptr, slice_of<Type*>(type_param), nullptr, nullptr);
            }
            auto result = visit_existing_node_tree_symbols_worker(node);
            if (exit != nullptr) exit();
            if (result == node && !node_is_synthesized(node)) result = b->f->deep_clone_node(node);
            result = b->set_text_range(result, node);
            if (bound->had_error) {
                if (is_type_node(node) && !is_type_predicate_node(node)) {
                    bound->end_recovery_scope(scope_before);
                    return b->type_to_type_node(b->get_type_from_type_node(node, false));
                }
                return b->set_text_range(node->clone(b->f), node);
            }
            return result;
        }),
        b->f,
        NodeVisitorHooks{.visit_node = own([=, &non_local_node](Node* node, NodeVisitor* v) mutable -> Node* {
                             auto old_non_local_node = non_local_node;
                             non_local_node = !b->ctx->enclosing_file
                                 || b->ctx->enclosing_file != get_source_file_of_node(b->e->most_original(node));
                             auto res = v->visit_node(node);
                             non_local_node = old_non_local_node;
                             return res;
                         }),
                         .visit_nodes = own([=, &non_local_node](NodeList* nodes, NodeVisitor* v) mutable -> NodeList* {
                             auto res = v->visit_nodes(nodes);
                             if (non_local_node && res) {
                                 if (res == nodes) res = nodes->clone(b->f);
                                 res->loc = new_text_range(-1, -1);
                             }
                             return res;
                         })});
    return visitor;
}

}
