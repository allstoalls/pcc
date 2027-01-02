// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Type* check_jsx_element(Node* node, CheckMode check_mode) {
    check_node_deferred(node);
    return get_jsx_element_type_at(node);
}

void check_jsx_element_deferred(Node* node) {
    auto jsx_element = node->as_jsx_element();
    check_jsx_opening_like_element_or_opening_fragment(jsx_element->opening_element);
    if (is_jsx_intrinsic_tag_name(jsx_element->closing_element->tag_name()))
        get_intrinsic_tag_symbol(jsx_element->closing_element);
    else check_expression(jsx_element->closing_element->tag_name());
    check_jsx_children(node, CheckModeNormal);
}

Type* check_jsx_expression(Node* node, CheckMode check_mode) {
    check_grammar_jsx_expression(node->as_jsx_expression());
    if (!node->expression()) return error_type;
    auto t = check_expression_ex(node->expression(), check_mode);
    if (node->as_jsx_expression()->dot_dot_dot_token && t != any_type && !is_array_type(t))
        error(node, JSX_spread_child_must_be_an_array_type, nullptr);
    return t;
}

Type* check_jsx_self_closing_element(Node* node, CheckMode check_mode) {
    check_node_deferred(node);
    return get_jsx_element_type_at(node);
}

void check_jsx_self_closing_element_deferred(Node* node) { check_jsx_opening_like_element_or_opening_fragment(node); }

Type* check_jsx_fragment(Node* node) {
    check_jsx_opening_like_element_or_opening_fragment(node->as_jsx_fragment()->opening_fragment);
    auto node_source_file = get_file_of(node);
    if (compiler_options->get_jsx_transform_enabled()
        && (compiler_options->jsx_factory != "" || get_pragma_from_source_file(node_source_file, "jsx"))
        && compiler_options->jsx_fragment_factory == "" && !get_pragma_from_source_file(node_source_file, "jsxfrag")) {
        auto message = compiler_options->jsx_factory != ""
            ? The_jsxFragmentFactory_compiler_option_must_be_provided_to_use_JSX_fragments_with_the_jsxFactory_compiler_option
            : An_jsxFrag_pragma_is_required_when_using_an_jsx_pragma_with_JSX_fragments;
        error(node, message, nullptr);
    }
    check_jsx_children(node, CheckModeNormal);
    auto t = get_jsx_element_type_at(node);
    return is_error_type(t) ? any_type.get() : t;
}

Type* check_jsx_attributes(Node* node, CheckMode check_mode) {
    return create_jsx_attributes_type_from_attributes_property(node->parent, check_mode);
}

void check_jsx_opening_like_element_or_opening_fragment(Node* node) {
    auto is_node_opening_like_element = is_jsx_opening_like_element(node);
    if (is_node_opening_like_element) check_grammar_jsx_element(node);
    check_jsx_preconditions(node);
    mark_jsx_alias_referenced(node);
    auto sig = get_resolved_signature(node, nullptr, CheckModeNormal);
    if (is_node_opening_like_element) {
        if (auto element_type_constraint = get_jsx_element_type_type_at(node)) {
            auto tag_name = node->tag_name();
            Type* tag_type = is_jsx_intrinsic_tag_name(tag_name) ? get_string_literal_type(tag_name->text())
                                                                 : check_expression(tag_name);
            Slice<Diagnostic*>& diags = *create<Slice<Diagnostic*>>();
            if (!check_type_related_to_ex(tag_type, element_type_constraint, assignable_relation, tag_name,
                                          Its_type_0_is_not_a_valid_JSX_element_type, &diags)) {
                add_diagnostic(new_diagnostic_chain(diags[0], X_0_cannot_be_used_as_a_JSX_component,
                                                    Args(Scanner::get_text_of_node(tag_name))));
            }
        } else {
            JsxReferenceKind reference_kind = get_jsx_reference_kind(node);
            Type* return_type = get_return_type_of_signature(sig);
            check_jsx_return_assignable_to_appropriate_bound(reference_kind, return_type, node);
        }
    }
}

void check_jsx_preconditions(Node* error_node) {
    if (compiler_options->jsx == JsxEmitNone)
        error(error_node, Cannot_use_JSX_unless_the_jsx_flag_is_provided, nullptr);
    if (no_implicit_any && !get_jsx_element_type_at(error_node))
        error(error_node, JSX_element_implicitly_has_type_any_because_the_global_type_JSX_Element_does_not_exist,
              nullptr);
}

void check_jsx_return_assignable_to_appropriate_bound(JsxReferenceKind ref_kind, Type* elem_instance_type,
                                                      Node* opening_like_element) {
    Type* bound{};
    Message* message{};
    switch (ref_kind) {
        case JsxReferenceKindFunction:
            bound = get_jsx_stateless_element_type_at(opening_like_element);
            message = Its_return_type_0_is_not_a_valid_JSX_element;
            break;
        case JsxReferenceKindComponent:
            bound = get_jsx_element_class_type_at(opening_like_element);
            message = Its_instance_type_0_is_not_a_valid_JSX_element;
            break;
        default: {
            auto sfc_return_constraint = get_jsx_stateless_element_type_at(opening_like_element);
            auto class_constraint = get_jsx_element_class_type_at(opening_like_element);
            if (sfc_return_constraint && class_constraint)
                bound = get_union_type(few<Type*>(sfc_return_constraint, class_constraint));
            message = Its_element_type_0_is_not_a_valid_JSX_element;
        }
    }
    if (!bound) return;
    Slice<Diagnostic*>& diags = *create<Slice<Diagnostic*>>();
    check_type_related_to_ex(elem_instance_type, bound, assignable_relation, opening_like_element->tag_name(), message,
                             &diags);
    if (len(diags) != 0) {
        add_diagnostic(new_diagnostic_chain(diags[0], X_0_cannot_be_used_as_a_JSX_component,
                                            Args(Scanner::get_text_of_node(opening_like_element->tag_name()))));
    }
}

Slice<Type*> infer_jsx_type_arguments(Node* node, Signature* signature, CheckMode check_mode,
                                      InferenceContext* context) {
    auto param_type = get_effective_first_argument_for_jsx_signature(signature, node);
    auto check_attr_type = check_expression_with_contextual_type(node->attributes(), param_type, context, check_mode);
    infer_types(context->inferences, check_attr_type, param_type, InferencePriorityNone, false);
    return get_inferred_types(context);
}

Type* get_contextual_type_for_jsx_expression(Node* node, ContextFlags context_flags) {
    if (is_jsx_attribute_like(node->parent)) return get_contextual_type(node, context_flags);
    if (is_jsx_element(node->parent))
        return get_contextual_type_for_child_jsx_expression(node->parent, node, context_flags);
    return nullptr;
}

Type* get_contextual_type_for_jsx_attribute(Node* attribute, ContextFlags context_flags) {
    if (is_jsx_attribute(attribute)) {
        auto attributes_type = get_apparent_type_of_contextual_type(attribute->parent, context_flags);
        if (!attributes_type || is_type_any(attributes_type)) return nullptr;
        return get_type_of_property_of_contextual_type(attributes_type, attribute->name()->text());
    }
    return get_contextual_type(attribute->parent, context_flags);
}

Type* get_contextual_jsx_element_attributes_type(Node* node, ContextFlags context_flags) {
    if (is_jsx_opening_element(node) && context_flags != ContextFlagsIgnoreNodeInferences) {
        auto index = find_contextual_node(node->parent, context_flags == ContextFlagsNone);
        if (index >= 0) return contextual_infos[index].t;
    }
    return get_contextual_type_for_argument_at_index(node, 0);
}

Type* get_contextual_type_for_child_jsx_expression(Node* node, Node* child, ContextFlags context_flags) {
    auto attributes_type =
        get_apparent_type_of_contextual_type(node->as_jsx_element()->opening_element->attributes(), context_flags);
    auto jsx_children_property_name = get_jsx_element_children_property_name(get_jsx_namespace_at(node));
    if (!(attributes_type && !is_type_any(attributes_type) && jsx_children_property_name != internal_symbol_name_missing
          && jsx_children_property_name != "")) {
        return nullptr;
    }
    auto real_children = get_semantic_jsx_children(node->children()->nodes);
    auto child_index = Slices::index(real_children, child);
    auto child_field_type = get_type_of_property_of_contextual_type(attributes_type, jsx_children_property_name);
    if (!child_field_type) return nullptr;
    if (len(real_children) == 1) return child_field_type;
    return map_type_ex(
        child_field_type,
        [&](Type* t) -> Type* {
            if (is_array_like_type(t))
                return get_indexed_access_type(t, get_number_literal_type(JsNum::Number(child_index)));
            return t;
        },
        true);
}

Type* discriminate_contextual_type_by_jsx_attributes(Node* node, Type* contextual_type) {
    auto key = DiscriminatedContextualTypeKey{.node_id = get_node_id(node), .type_id = contextual_type->id};
    if (auto discriminated = discriminated_contextual_types[key]; discriminated) return discriminated;
    auto jsx_children_property_name = get_jsx_element_children_property_name(get_jsx_namespace_at(node));
    auto discriminant_properties = Core::filter(node->properties(), [&](Node* p) -> bool {
        auto symbol = p->symbol();
        if (!symbol || !is_jsx_attribute(p)) return false;
        auto initializer = p->initializer();
        return (!initializer || is_possibly_discriminant_value(initializer))
            && is_discriminant_property(contextual_type, symbol->name());
    });
    auto discriminant_members = Core::filter(get_properties_of_type(contextual_type), [&](Symbol* s) -> bool {
        if (!(s->flags() & SymbolFlagsOptional) || !node->symbol()) return false;
        auto element = node->parent->parent;
        if (s->name() == jsx_children_property_name && is_jsx_element(element)
            && len(get_semantic_jsx_children(element->children()->nodes)) != 0) {
            return false;
        }
        return !node->symbol()->members()->get(s->name()) && is_discriminant_property(contextual_type, s->name());
    });
    auto discriminator = build<ObjectLiteralDiscriminator>([&](ObjectLiteralDiscriminator& o_) {
        o_.c = this;
        o_.props = discriminant_properties;
        o_.members = discriminant_members;
    });
    auto discriminated = discriminate_type_by_discriminable_items(contextual_type, discriminator);
    discriminated_contextual_types.set(key, discriminated);
    return discriminated;
}

bool elaborate_jsx_components(Node* node, Type* source, Type* target, Relation* relation,
                              Slice<Diagnostic*>* diagnostic_output) {
    bool reported_error = false;
    for (auto prop : node->properties()) {
        if (!is_jsx_spread_attribute(prop) && !is_hyphenated_jsx_name(prop->name()->text())) {
            auto name_type = get_string_literal_type(prop->name()->text());
            if (name_type && !(name_type->flags_ & TypeFlagsNever)) {
                reported_error = elaborate_element(source, target, relation, prop->name(), prop->initializer(),
                                                   name_type, nullptr, nullptr, diagnostic_output)
                    || reported_error;
            }
        }
    }
    if (is_jsx_opening_element(node->parent) && is_jsx_element(node->parent->parent)) {
        auto containing_element = node->parent->parent;
        Str& children_prop_name = *alloc<Str>(get_jsx_element_children_property_name(get_jsx_namespace_at(node)));
        if (children_prop_name == internal_symbol_name_missing) children_prop_name = "children";
        auto children_name_type = get_string_literal_type(children_prop_name);
        auto children_target_type = get_indexed_access_type(target, children_name_type);
        auto valid_children = get_semantic_jsx_children(containing_element->children()->nodes);
        if (len(valid_children) == 0) return reported_error;
        Type* array_like_target_parts{};
        Type* non_array_like_target_parts{};
        if (get_global_iterable_type() != empty_generic_type) {
            auto any_iterable = create_iterable_type(any_type);
            array_like_target_parts =
                filter_type(children_target_type, [&](Type* t) { return is_type_assignable_to(t, any_iterable); });
            non_array_like_target_parts =
                filter_type(children_target_type, [&](Type* t) { return !is_type_assignable_to(t, any_iterable); });
        } else {
            array_like_target_parts =
                filter_type(children_target_type, [this](Type* a0) mutable { return is_array_or_tuple_like_type(a0); });
            non_array_like_target_parts =
                filter_type(children_target_type, [&](Type* t) { return !is_array_or_tuple_like_type(t); });
        }
        Func<Tup2<Message*, Slice<Any>>()> get_invalid_textual_child_diagnostic = own([=, &children_prop_name,
                                                                                       this]() mutable
                                                                                      -> Tup2<Message*, Slice<Any>> {
            return {
                X_0_components_don_t_accept_text_as_child_elements_Text_in_JSX_has_the_type_string_but_the_expected_type_of_1_is_2,
                slice_of<Any>(Any(Scanner::get_text_of_node(node->parent->tag_name())), Any(children_prop_name),
                              Any(type_to_string(children_target_type)))};
        });
        if (len(valid_children) > 1) {
            if (array_like_target_parts != never_type) {
                auto real_source = create_tuple_type(check_jsx_children(containing_element, CheckModeNormal));
                Iter::Seq<JsxElaborationElement> children =
                    generate_jsx_children(containing_element, get_invalid_textual_child_diagnostic);
                reported_error = elaborate_iterable_or_array_like_target_elementwise(
                                     children, real_source, array_like_target_parts, relation, diagnostic_output)
                    || reported_error;
            } else if (!is_type_related_to(get_indexed_access_type(source, children_name_type), children_target_type,
                                           relation)) {
                auto diag =
                    error(containing_element->as_jsx_element()->opening_element->tag_name(),
                          This_JSX_tag_s_0_prop_expects_a_single_child_of_type_1_but_multiple_children_were_provided,
                          Args(children_prop_name, type_to_string(children_target_type)));
                report_diagnostic(diag, diagnostic_output);
                reported_error = true;
            }
        } else if (non_array_like_target_parts != never_type) {
            auto child = valid_children[0];
            auto e =
                get_elaboration_element_for_jsx_child(child, children_name_type, get_invalid_textual_child_diagnostic);
            if (e.error_node) {
                reported_error = elaborate_element(source, target, relation, e.error_node, e.inner_expression,
                                                   e.name_type, nullptr, e.create_diagnostic, diagnostic_output)
                    || reported_error;
            }
        } else if (!is_type_related_to(get_indexed_access_type(source, children_name_type), children_target_type,
                                       relation)) {
            auto diag = error(
                containing_element->as_jsx_element()->opening_element->tag_name(),
                This_JSX_tag_s_0_prop_expects_type_1_which_requires_multiple_children_but_only_a_single_child_was_provided,
                Args(children_prop_name, type_to_string(children_target_type)));
            report_diagnostic(diag, diagnostic_output);
            reported_error = true;
        }
    }
    return reported_error;
}

Iter::Seq<JsxElaborationElement> generate_jsx_children(Node* node,
                                                       Func<Tup2<Message*, Slice<Any>>()> get_invalid_text_diagnostic) {
    return own([=, this](Func<bool(JsxElaborationElement)> yield) mutable {
        int member_offset = 0;
        for (auto [i, child] : enumerate(node->children()->nodes)) {
            auto name_type = get_number_literal_type(JsNum::Number(i - member_offset));
            auto e = get_elaboration_element_for_jsx_child(child, name_type, get_invalid_text_diagnostic);
            if (e.error_node) {
                if (!yield(e)) return;
            } else {
                ++member_offset;
            }
        }
    });
}

JsxElaborationElement get_elaboration_element_for_jsx_child(
    Node* child, Type* name_type, Func<Tup2<Message*, Slice<Any>>()> get_invalid_text_diagnostic) {
    switch (child->kind) {
        case KindJsxExpression:
            return JsxElaborationElement{
                .error_node = child, .inner_expression = child->expression(), .name_type = name_type};
        case KindJsxText: {
            if (child->as_jsx_text()->contains_only_trivia_white_spaces) return JsxElaborationElement{};
            return JsxElaborationElement{.error_node = child,
                                         .inner_expression = nullptr,
                                         .name_type = name_type,
                                         .create_diagnostic = own([=](Node* prop) mutable -> Diagnostic* {
                                             auto [error_message, error_args] = get_invalid_text_diagnostic();
                                             return new_diagnostic_for_node(prop, error_message, error_args);
                                         })};
        }
        case KindJsxElement: case KindJsxSelfClosingElement: case KindJsxFragment:
            return JsxElaborationElement{.error_node = child, .inner_expression = child, .name_type = name_type};
    }
    panic(Str("Unhandled case in getElaborationElementForJsxChild"));
}

bool elaborate_iterable_or_array_like_target_elementwise(Iter::Seq<JsxElaborationElement> iterator, Type* source,
                                                         Type* target, Relation* relation,
                                                         Slice<Diagnostic*>* diagnostic_output) {
    auto tuple_or_array_like_target_parts =
        filter_type(target, [this](Type* a0) mutable { return is_array_or_tuple_like_type(a0); });
    auto non_tuple_or_array_like_target_parts =
        filter_type(target, [&](Type* t) { return !is_array_or_tuple_like_type(t); });
    Type* iteration_type{};
    if (non_tuple_or_array_like_target_parts != never_type)
        iteration_type = get_iteration_type_of_iterable(IterationUseForOf, IterationTypeKindYield,
                                                        non_tuple_or_array_like_target_parts, nullptr);
    bool reported_error = false;
    iterator([&](JsxElaborationElement e) -> bool {
        auto prop = e.error_node;
        auto next = e.inner_expression;
        auto name_type = e.name_type;
        auto target_prop_type = iteration_type;
        Type* target_indexed_prop_type{};
        if (tuple_or_array_like_target_parts != never_type)
            target_indexed_prop_type =
                get_best_match_indexed_access_type_or_undefined(source, tuple_or_array_like_target_parts, name_type);
        if (target_indexed_prop_type && !(target_indexed_prop_type->flags_ & TypeFlagsIndexedAccess)) {
            if (iteration_type) target_prop_type = get_union_type(few<Type*>(iteration_type, target_indexed_prop_type));
            else target_prop_type = target_indexed_prop_type;
        }
        if (!target_prop_type) return true;
        auto source_prop_type =
            get_indexed_access_type_or_undefined(source, name_type, AccessFlagsNone, nullptr, nullptr);
        if (!source_prop_type) return true;
        auto prop_name = get_property_name_from_index(name_type, nullptr);
        if (!check_type_related_to(source_prop_type, target_prop_type, relation, nullptr)) {
            auto elaborated =
                next && elaborate_error(next, source_prop_type, target_prop_type, relation, nullptr, diagnostic_output);
            reported_error = true;
            if (!elaborated) {
                auto specific_source = source_prop_type;
                if (next)
                    specific_source =
                        check_expression_for_mutable_location_with_contextual_type(next, source_prop_type);
                if (e.create_diagnostic != nullptr) {
                    report_diagnostic(e.create_diagnostic(prop), diagnostic_output);
                } else if (exact_optional_property_types
                           && is_exact_optional_property_mismatch(specific_source, target_prop_type)) {
                    auto diag = new_diagnostic_for_node(
                        prop,
                        Type_0_is_not_assignable_to_type_1_with_exactOptionalPropertyTypes_Colon_true_Consider_adding_undefined_to_the_type_of_the_target,
                        Args{type_to_string(specific_source), type_to_string(target_prop_type)});
                    report_diagnostic(diag, diagnostic_output);
                } else {
                    auto target_is_optional = prop_name != internal_symbol_name_missing
                        && (or_else(get_property_of_type(tuple_or_array_like_target_parts, prop_name), unknown_symbol)
                                ->flags()
                            & SymbolFlagsOptional);
                    auto source_is_optional = prop_name != internal_symbol_name_missing
                        && (or_else(get_property_of_type(source, prop_name), unknown_symbol)->flags()
                            & SymbolFlagsOptional);
                    target_prop_type = remove_missing_type(target_prop_type, target_is_optional);
                    source_prop_type = remove_missing_type(source_prop_type, target_is_optional && source_is_optional);
                    auto result = check_type_related_to_ex(specific_source, target_prop_type, relation, prop, nullptr,
                                                           diagnostic_output);
                    if (result && specific_source != source_prop_type)
                        check_type_related_to_ex(source_prop_type, target_prop_type, relation, prop, nullptr,
                                                 diagnostic_output);
                }
            }
        }
        return true;
    });
    return reported_error;
}

Symbol* get_suggested_symbol_for_nonexistent_jsx_attribute(Str name, Type* containing_type) {
    auto properties = get_properties_of_type(containing_type);
    Symbol* jsx_specific{};
    if (name == "for")
        jsx_specific = Core::find(properties, [&](Symbol* x) { return Ast::symbol_name(x) == "htmlFor"; });
    else if (name == "class")
        jsx_specific = Core::find(properties, [&](Symbol* x) { return Ast::symbol_name(x) == "className"; });
    if (jsx_specific) return jsx_specific;
    return get_spelling_suggestion_for_name(name, Slices::values(properties), SymbolFlagsValue);
}

Type* get_jsx_fragment_type(Node* node) {
    auto links = source_file_links.get(get_file_of(node));
    if (links->jsx_fragment_type) return links->jsx_fragment_type;
    auto jsx_fragment_factory_name = get_jsx_namespace(node);
    auto should_resolve_factory_reference =
        (compiler_options->jsx == JsxEmitReact || compiler_options->jsx_fragment_factory != "")
        && jsx_fragment_factory_name != "null";
    if (!should_resolve_factory_reference) {
        links->jsx_fragment_type = any_type;
        return links->jsx_fragment_type;
    }
    auto jsx_factory_symbol = get_jsx_namespace_container_for_implicit_import(node);
    if (!jsx_factory_symbol) {
        auto should_module_ref_err =
            compiler_options->jsx != JsxEmitPreserve && compiler_options->jsx != JsxEmitReactNative;
        SymbolFlags flags = SymbolFlagsValue;
        if (!should_module_ref_err) flags &= ~SymbolFlagsEnum;
        jsx_factory_symbol = resolve_name(
            node, jsx_fragment_factory_name, flags,
            Using_JSX_fragments_requires_fragment_factory_0_to_be_in_scope_but_it_could_not_be_found, true, false);
    }
    if (!jsx_factory_symbol) {
        links->jsx_fragment_type = error_type;
        return links->jsx_fragment_type;
    }
    if (jsx_factory_symbol->name() == react_names.fragment) {
        links->jsx_fragment_type = get_type_of_symbol(jsx_factory_symbol);
        return links->jsx_fragment_type;
    }
    auto resolved_alias = jsx_factory_symbol;
    if (jsx_factory_symbol->flags() & SymbolFlagsAlias) resolved_alias = resolve_alias(jsx_factory_symbol);
    auto react_exports = get_exports_of_symbol(resolved_alias);
    if (auto type_symbol = get_symbol(react_exports, react_names.fragment, SymbolFlagsBlockScopedVariable))
        links->jsx_fragment_type = get_type_of_symbol(type_symbol);
    else links->jsx_fragment_type = error_type;
    return links->jsx_fragment_type;
}

Signature* resolve_jsx_opening_like_element(Node* node, Slice<Signature*>* candidates_out_array, CheckMode check_mode) {
    auto is_jsx_open_fragment = is_jsx_opening_fragment(node);
    Type* expr_types{};
    if (!is_jsx_open_fragment) {
        if (is_jsx_intrinsic_tag_name(node->tag_name())) {
            auto result = get_intrinsic_attributes_type_from_jsx_opening_like_element(node);
            auto fake_signature = create_signature_for_jsx_intrinsic(node, result);
            check_type_assignable_to_and_optionally_elaborate(
                check_expression_with_contextual_type(
                    node->attributes(), get_effective_first_argument_for_jsx_signature(fake_signature, node), nullptr,
                    CheckModeNormal),
                result, node->tag_name(), node->attributes(), nullptr, nullptr);
            auto type_arguments = node->type_arguments();
            if (len(type_arguments) != 0) {
                check_source_elements(type_arguments);
                auto source_file = get_file_of(node);
                auto type_argument_list = node->type_argument_list();
                auto loc = new_text_range(Scanner::skip_trivia(source_file->text(), type_argument_list->loc.pos()),
                                          type_argument_list->loc.end());
                add_diagnostic(new_diagnostic(source_file, loc, Expected_0_type_arguments_but_got_1,
                                              Args(0, len(type_arguments))));
            }
            return fake_signature;
        }
        expr_types = check_expression(node->tag_name());
    } else {
        expr_types = get_jsx_fragment_type(node);
    }
    auto apparent_type = get_apparent_type(expr_types);
    if (is_error_type(apparent_type)) return resolve_error_call(node);
    auto signatures = get_uninstantiated_jsx_signatures_of_type(expr_types, node);
    if (is_untyped_function_call(expr_types, apparent_type, len(signatures), 0)) return resolve_untyped_call(node);
    if (len(signatures) == 0) {
        auto error_node = is_jsx_open_fragment ? node : node->tag_name();
        error(error_node, JSX_element_type_0_does_not_have_any_construct_or_call_signatures,
              Args(Scanner::get_text_of_node(error_node)));
        return resolve_error_call(node);
    }
    return resolve_call(node, signatures, candidates_out_array, check_mode, SignatureFlagsNone, nullptr);
}

bool check_applicable_signature_for_jsx_call_like_element(Node* node, Signature* signature, Relation* relation,
                                                          CheckMode check_mode, bool report_errors,
                                                          Slice<Diagnostic*>* diagnostic_output) {
    auto param_type = get_effective_first_argument_for_jsx_signature(signature, node);
    Type* attributes_type{};
    if (is_jsx_opening_fragment(node))
        attributes_type = create_jsx_attributes_type_from_attributes_property(node, CheckModeNormal);
    else attributes_type = check_expression_with_contextual_type(node->attributes(), param_type, nullptr, check_mode);
    Type* check_attributes_type{};
    auto check_tag_name_does_not_expect_too_many_arguments = [&]() -> bool {
        if (get_jsx_namespace_container_for_implicit_import(node)) return true;
        Type* tag_type{};
        if ((is_jsx_opening_element(node) || is_jsx_self_closing_element(node))
            && !(is_jsx_intrinsic_tag_name(node->tag_name()) || is_jsx_namespaced_name(node->tag_name()))) {
            tag_type = check_expression(node->tag_name());
        }
        if (!tag_type) return true;
        auto tag_call_signatures = get_signatures_of_type(tag_type, SignatureKindCall);
        if (len(tag_call_signatures) == 0) return true;
        auto factory = get_jsx_factory_entity(node);
        if (!factory) return true;
        auto factory_symbol = resolve_entity_name(factory, SymbolFlagsValue, true, false, node);
        if (!factory_symbol) return true;
        auto factory_type = get_type_of_symbol(factory_symbol);
        auto call_signatures = get_signatures_of_type(factory_type, SignatureKindCall);
        if (len(call_signatures) == 0) return true;
        bool has_first_param_signatures = false;
        int max_param_count = 0;
        for (auto sig : call_signatures) {
            auto firstparam = get_type_at_position(sig, 0);
            auto signatures_of_param = get_signatures_of_type(firstparam, SignatureKindCall);
            if (len(signatures_of_param) == 0) continue;
            for (auto param_sig : signatures_of_param) {
                has_first_param_signatures = true;
                if (has_effective_rest_parameter(param_sig)) return true;
                max_param_count = max(max_param_count, get_parameter_count(param_sig));
            }
        }
        if (!has_first_param_signatures) return true;
        int absolute_min_arg_count = Math::max_int;
        for (auto tag_sig : tag_call_signatures)
            absolute_min_arg_count = min(absolute_min_arg_count, get_min_argument_count(tag_sig));
        if (absolute_min_arg_count <= max_param_count) return true;
        if (report_errors) {
            auto tag_name = node->tag_name();
            auto diag = new_diagnostic_for_node(
                tag_name, Tag_0_expects_at_least_1_arguments_but_the_JSX_factory_2_provides_at_most_3,
                Args{entity_name_to_string(tag_name), absolute_min_arg_count, entity_name_to_string(factory),
                     max_param_count});
            auto tag_name_symbol = get_symbol_at_location(tag_name);
            if (tag_name_symbol && tag_name_symbol->value_declaration()) {
                diag->add_related_info(new_diagnostic_for_node(
                    tag_name_symbol->value_declaration(), X_0_is_declared_here, Args(entity_name_to_string(tag_name))));
            }
            report_diagnostic(diag, diagnostic_output);
        }
        return false;
    };
    if (check_mode & CheckModeSkipContextSensitive)
        check_attributes_type = get_regular_type_of_object_literal(attributes_type);
    else check_attributes_type = attributes_type;
    if (!check_tag_name_does_not_expect_too_many_arguments()) return false;
    Node* error_node = report_errors ? is_jsx_opening_fragment(node) ? node : node->tag_name() : nullptr;
    Node* attributes = !is_jsx_opening_fragment(node) ? node->attributes() : nullptr;
    return check_type_related_to_and_optionally_elaborate(check_attributes_type, param_type, relation, error_node,
                                                          attributes, nullptr, diagnostic_output);
}

Type* create_jsx_attributes_type_from_attributes_property(Node* opening_like_element, CheckMode check_mode) {
    SymbolMap* all_attributes_table = strict_null_checks ? new_symbol_table() : nullptr;
    auto attributes_table = new_symbol_table();
    Symbol* attributes_symbol{};
    auto attribute_parent = opening_like_element;
    auto spread = empty_jsx_object_type;
    bool has_spread_any_type{};
    Type* type_to_intersect{};
    bool explicitly_specify_children_attribute{};
    ObjectFlags object_flags = ObjectFlagsJsxAttributes;
    auto create_jsx_attributes_type = [&]() -> Type* {
        object_flags |= ObjectFlagsFreshLiteral;
        auto result = new_anonymous_type(attributes_symbol, attributes_table, nullptr, nullptr, nullptr);
        result->object_flags_ |= object_flags | ObjectFlagsObjectLiteral | ObjectFlagsContainsObjectOrArrayLiteral;
        return result;
    };
    auto jsx_children_property_name =
        get_jsx_element_children_property_name(get_jsx_namespace_at(opening_like_element));
    if (!is_jsx_opening_fragment(opening_like_element)) {
        auto attributes = opening_like_element->attributes();
        attributes_symbol = attributes->symbol();
        attribute_parent = attributes;
        auto contextual_type = get_contextual_type(attributes, ContextFlagsNone);
        for (auto attribute_decl : attributes->properties()) {
            auto member = attribute_decl->symbol();
            if (is_jsx_attribute(attribute_decl)) {
                auto expr_type = check_jsx_attribute(attribute_decl, check_mode);
                object_flags |= expr_type->object_flags_ & ObjectFlagsPropagatingFlags;
                auto attribute_symbol = new_symbol(SymbolFlagsProperty | member->flags(), member->name());
                attribute_symbol->set_declarations(member->declarations());
                attribute_symbol->set_parent(member->parent());
                if (member->value_declaration()) attribute_symbol->set_value_declaration(member->value_declaration());
                auto links = value_symbol_links.get(attribute_symbol);
                links->resolved_type = expr_type;
                links->target = member;
                attributes_table->set(attribute_symbol->name(), attribute_symbol);
                if (all_attributes_table) all_attributes_table->set(attribute_symbol->name(), attribute_symbol);
                if (attribute_decl->name()->text() == jsx_children_property_name)
                    explicitly_specify_children_attribute = true;
                if (contextual_type && (check_mode & CheckModeInferential)
                    && !(check_mode & CheckModeSkipContextSensitive) && is_context_sensitive(attribute_decl)) {
                    auto inference_context = get_inference_context(attributes);
                    Debug::assert(inference_context);
                    auto inference_node = attribute_decl->initializer()->expression();
                    add_intra_expression_inference_site(inference_context, inference_node, expr_type);
                }
            } else {
                Debug::assert(attribute_decl->kind == KindJsxSpreadAttribute);
                if (SymbolMap::len(attributes_table) != 0) {
                    auto attributes_type = create_jsx_attributes_type();
                    spread = get_spread_type(spread, attributes_type, attributes_symbol, object_flags, false);
                    attributes_table = new_symbol_table();
                }
                auto expr_type = get_reduced_type(
                    check_expression_ex(attribute_decl->expression(), check_mode & CheckModeInferential));
                if (is_type_any(expr_type)) has_spread_any_type = true;
                if (is_valid_spread_type(expr_type)) {
                    spread = get_spread_type(spread, expr_type, attributes_symbol, object_flags, false);
                    if (all_attributes_table)
                        check_spread_prop_overrides(expr_type, all_attributes_table, attribute_decl);
                } else {
                    error(attribute_decl->expression(), Spread_types_may_only_be_created_from_object_types, nullptr);
                    type_to_intersect =
                        type_to_intersect ? get_intersection_type(few<Type*>(type_to_intersect, expr_type)) : expr_type;
                }
            }
        }
        if (!has_spread_any_type) {
            if (SymbolMap::len(attributes_table) != 0) {
                auto attributes_type = create_jsx_attributes_type();
                spread = get_spread_type(spread, attributes_type, attributes_symbol, object_flags, false);
            }
        }
    }
    auto parent_has_semantic_jsx_children = [&](Node* opening_like_element) -> bool {
        auto parent = opening_like_element->parent;
        if (!parent) return false;
        Slice<Node*> children{};
        if (is_jsx_element(parent)) {
            if (parent->as_jsx_element()->opening_element == opening_like_element) children = parent->children()->nodes;
        } else if (is_jsx_fragment(parent)) {
            if (parent->as_jsx_fragment()->opening_fragment == opening_like_element)
                children = parent->children()->nodes;
        }
        return len(get_semantic_jsx_children(children)) != 0;
    };
    if (parent_has_semantic_jsx_children(opening_like_element)) {
        Slice<Type*> child_types = check_jsx_children(opening_like_element->parent, check_mode);
        if (!has_spread_any_type && jsx_children_property_name != internal_symbol_name_missing
            && jsx_children_property_name != "") {
            if (explicitly_specify_children_attribute) {
                error(attribute_parent, X_0_are_specified_twice_The_attribute_named_0_will_be_overwritten,
                      Args(jsx_children_property_name));
            }
            Type* children_contextual_type{};
            if (is_jsx_opening_element(opening_like_element)) {
                if (auto contextual_type =
                        get_apparent_type_of_contextual_type(opening_like_element->attributes(), ContextFlagsNone);
                    contextual_type)
                    children_contextual_type =
                        get_type_of_property_of_contextual_type(contextual_type, jsx_children_property_name);
            }
            auto children_prop_symbol = new_symbol(SymbolFlagsProperty, jsx_children_property_name);
            auto links = value_symbol_links.get(children_prop_symbol);
            if (len(child_types) == 1) links->resolved_type = child_types[0];
            else if (children_contextual_type
                     && some_type(children_contextual_type, [this](Type* a0) { return is_tuple_like_type(a0); }))
                links->resolved_type = create_tuple_type(child_types);
            else links->resolved_type = create_array_type(get_union_type(child_types));
            children_prop_symbol->set_value_declaration(factory.make<PropertySignatureDeclaration>(
                nullptr, factory.new_identifier(jsx_children_property_name), nullptr, nullptr, nullptr));
            children_prop_symbol->value_declaration()->parent = attribute_parent;
            children_prop_symbol->value_declaration()->as_property_signature_declaration()->DeclarationBase::symbol =
                children_prop_symbol;
            auto child_prop_map = new_symbol_table();
            child_prop_map->set(jsx_children_property_name, children_prop_symbol);
            Type* children_type = new_anonymous_type(attributes_symbol, child_prop_map, nullptr, nullptr, nullptr);
            spread = get_spread_type(spread, children_type, attributes_symbol,
                                     object_flags | get_propagating_flags_of_types(child_types, TypeFlagsNone), false);
        }
    }
    if (has_spread_any_type) return any_type;
    if (type_to_intersect) {
        if (spread != empty_jsx_object_type) return get_intersection_type(few<Type*>(type_to_intersect, spread));
        return type_to_intersect;
    }
    if (spread == empty_jsx_object_type) return create_jsx_attributes_type();
    return spread;
}

Type* check_jsx_attribute(Node* node, CheckMode check_mode) {
    if (node->initializer()) return check_expression_for_mutable_location(node->initializer(), check_mode);
    return true_type;
}

Slice<Type*> check_jsx_children(Node* node, CheckMode check_mode) {
    Slice<Type*> child_types{};
    for (auto child : node->children()->nodes) {
        if (is_jsx_text(child)) {
            if (!child->as_jsx_text()->contains_only_trivia_white_spaces) child_types.push(string_type);
        } else if (is_jsx_expression(child) && !child->expression()) {
            continue;
        } else {
            child_types.push(check_expression_for_mutable_location(child, check_mode));
        }
    }
    return child_types;
}

Slice<Signature*> get_uninstantiated_jsx_signatures_of_type(Type* element_type, Node* caller) {
    if (element_type->flags_ & TypeFlagsString) return slice_of<Signature*>(any_signature);
    if (element_type->flags_ & TypeFlagsStringLiteral) {
        auto intrinsic_type = get_intrinsic_attributes_type_from_string_literal_type(element_type, caller);
        if (!intrinsic_type) {
            error(caller, Property_0_does_not_exist_on_type_1,
                  Args(get_string_literal_value(element_type), Str("JSX.") + jsx_names.intrinsic_elements));
            return nullptr;
        }
        return slice_of<Signature*>(create_signature_for_jsx_intrinsic(caller, intrinsic_type));
    }
    auto apparent_elem_type = get_apparent_type(element_type);
    auto signatures = get_signatures_of_type(apparent_elem_type, SignatureKindConstruct);
    if (len(signatures) == 0) signatures = get_signatures_of_type(apparent_elem_type, SignatureKindCall);
    if (len(signatures) == 0 && (apparent_elem_type->flags_ & TypeFlagsUnion)) {
        signatures = get_union_signatures(Core::map<Type*, Slice<Signature*>>(
            apparent_elem_type->types(),
            [&](Type* t) -> Slice<Signature*> { return get_uninstantiated_jsx_signatures_of_type(t, caller); }));
    }
    return signatures;
}

Type* get_effective_first_argument_for_jsx_signature(Signature* signature, Node* node) {
    if (is_jsx_opening_fragment(node) || get_jsx_reference_kind(node) != JsxReferenceKindComponent)
        return get_jsx_props_type_from_call_signature(signature, node);
    return get_jsx_props_type_from_class_type(signature, node);
}

Type* get_jsx_props_type_from_call_signature(Signature* sig, Node* context) {
    auto props_type = get_type_of_first_parameter_of_signature_with_fallback(sig, unknown_type);
    props_type = get_jsx_managed_attributes_from_located_attributes(context, get_jsx_namespace_at(context), props_type);
    auto intrinsic_attribs = get_jsx_type(jsx_names.intrinsic_attributes, context);
    if (!is_error_type(intrinsic_attribs)) props_type = intersect_types(intrinsic_attribs, props_type);
    return props_type;
}

Type* get_jsx_props_type_from_class_type(Signature* sig, Node* context) {
    auto ns = get_jsx_namespace_at(context);
    auto forced_lookup_location = get_jsx_element_properties_name(ns);
    Type* attributes_type{};
    if (forced_lookup_location == internal_symbol_name_missing) {
        attributes_type = get_type_of_first_parameter_of_signature_with_fallback(sig, unknown_type);
    } else if (forced_lookup_location == "") {
        attributes_type = get_return_type_of_signature(sig);
    } else {
        attributes_type = get_jsx_props_type_for_signature_from_member(sig, forced_lookup_location);
        if (!attributes_type && len(context->attributes()->properties()) != 0) {
            error(context, JSX_element_class_does_not_support_attributes_because_it_does_not_have_a_0_property,
                  Args(forced_lookup_location));
        }
    }
    if (!attributes_type) return unknown_type;
    attributes_type = get_jsx_managed_attributes_from_located_attributes(context, ns, attributes_type);
    if (is_type_any(attributes_type)) return attributes_type;
    auto apparent_attributes_type = attributes_type;
    auto intrinsic_class_attribs = get_jsx_type(jsx_names.intrinsic_class_attributes, context);
    if (!is_error_type(intrinsic_class_attribs)) {
        auto type_params =
            get_local_type_parameters_of_class_or_interface_or_type_alias(intrinsic_class_attribs->symbol_);
        auto host_class_type = get_return_type_of_signature(sig);
        Type* library_managed_attribute_type{};
        if (type_params != nullptr) {
            auto inferred_args =
                fill_missing_type_arguments(slice_of<Type*>(host_class_type), type_params, is_in_js_file(context));
            library_managed_attribute_type =
                instantiate_type(intrinsic_class_attribs, new_type_mapper(type_params, inferred_args));
        } else {
            library_managed_attribute_type = intrinsic_class_attribs;
        }
        apparent_attributes_type = intersect_types(library_managed_attribute_type, apparent_attributes_type);
    }
    auto intrinsic_attribs = get_jsx_type(jsx_names.intrinsic_attributes, context);
    if (!is_error_type(intrinsic_attribs))
        apparent_attributes_type = intersect_types(intrinsic_attribs, apparent_attributes_type);
    return apparent_attributes_type;
}

Type* get_jsx_props_type_for_signature_from_member(Signature* sig, Str forced_lookup_location) {
    if (sig->get_composite()) {
        Slice<Type*> results{};
        for (auto signature : sig->get_composite()->signatures) {
            auto instance = get_return_type_of_signature(signature);
            if (is_type_any(instance)) return instance;
            auto prop_type = get_type_of_property_of_type(instance, forced_lookup_location);
            if (!prop_type) return nullptr;
            results.push(prop_type);
        }
        return get_intersection_type(results);
    }
    auto instance_type = get_return_type_of_signature(sig);
    if (is_type_any(instance_type)) return instance_type;
    return get_type_of_property_of_type(instance_type, forced_lookup_location);
}

Type* get_jsx_managed_attributes_from_located_attributes(Node* context, Symbol* ns, Type* attributes_type) {
    if (auto managed_sym = get_jsx_library_managed_attributes(ns)) {
        auto evaluate = [&]() -> Type* {
            return instantiate_alias_or_interface_with_defaults(
                managed_sym, slice_of<Type*>(get_static_type_of_referenced_jsx_constructor(context), attributes_type),
                is_in_js_file(context));
        };
        Type* result{};
        if (is_jsx_opening_fragment(context) || !is_jsx_intrinsic_tag_name(context->tag_name())) {
            result = evaluate();
        } else {
            KeyBuilder b{};
            b.write_symbol(ns);
            b.write_type(get_intrinsic_attributes_type_from_jsx_opening_like_element(context));
            b.write_type(attributes_type);
            b.write_byte(is_in_js_file(context));
            result = get_repeated_evaluation(b.hash(), evaluate);
        }
        if (result) return result;
    }
    return attributes_type;
}

Type* get_repeated_evaluation(CacheHashKey key, Func<Type*()> evaluate) {
    Relation* relations[] = {subtype_relation, strict_subtype_relation, assignable_relation, comparable_relation,
                             identity_relation};
    auto count = [&]() -> EvaluationWork {
        EvaluationWork work{{type_count, symbol_count, signature_count, total_instantiation_count, lazy_work}};
        for (int i = 0; i < 5; ++i) work[5 + i] = u32(relations[i]->size());
        return work;
    };
    if (len(instantiation_stack) != 0 || conditional_constraint_depth != 0) return evaluate();
    auto last = evaluations[key];
    if (last.repeats && last.replacements == replacements) {
        bool near_limit = instantiation_count + last.work[3] >= 5000000;
        for (int i = 0; i < 5; ++i) near_limit |= relations[i]->size() + 8 * int(last.work[5 + i]) >= 15000000;
        if (near_limit) return evaluate();
        type_count += last.work[0];
        symbol_count += last.work[1];
        signature_count += last.work[2];
        total_instantiation_count += last.work[3];
        instantiation_count += last.work[3];
        for (int i = 0; i < 5; ++i) relations[i]->skipped += last.work[5 + i];
        return last.result;
    }
    if (len(type_resolutions) != 0 || unfinished != 0) return evaluate();
    auto start = count();
    auto start_other = other_work + u32(flow_invocation_count);
    auto save_reliability_flags = reliability_flags;
    reliability_flags = RelationComparisonResult(0);
    auto result = evaluate();
    if (start_other == other_work + u32(flow_invocation_count) && reliability_flags == RelationComparisonResult(0)) {
        auto work = count();
        for (int i = 0; i < 10; ++i) work[i] -= start[i];
        bool repeats = last.result == result && last.work == work && last.replacements == replacements;
        evaluations.set(key,
                        Evaluation{.result = result, .work = work, .replacements = replacements, .repeats = repeats});
    }
    reliability_flags |= save_reliability_flags;
    return result;
}

Type* instantiate_alias_or_interface_with_defaults(Symbol* managed_sym, Slice<Type*> type_arguments,
                                                   bool in_javascript) {
    auto declared_managed_type = get_declared_type_of_symbol(managed_sym);
    if (managed_sym->flags() & SymbolFlagsTypeAlias) {
        if (auto params = type_alias_links.get(managed_sym)->type_parameters; len(params) >= len(type_arguments)) {
            auto args = fill_missing_type_arguments(type_arguments, params, in_javascript);
            if (len(args) == 0) return declared_managed_type;
            return get_type_alias_instantiation(managed_sym, args, nullptr);
        }
    }
    if ((declared_managed_type->object_flags_ & ObjectFlagsClassOrInterface)
        && len(declared_managed_type->as_interface_type()->type_parameters()) >= len(type_arguments)) {
        auto args = fill_missing_type_arguments(
            type_arguments, declared_managed_type->as_interface_type()->type_parameters(), in_javascript);
        return create_type_reference(declared_managed_type, args);
    }
    return nullptr;
}

Symbol* get_jsx_library_managed_attributes(Symbol* jsx_namespace) {
    if (jsx_namespace)
        return get_symbol(jsx_namespace->exports(), jsx_names.library_managed_attributes, SymbolFlagsType);
    return nullptr;
}

Symbol* get_jsx_element_type_symbol(Symbol* jsx_namespace) {
    if (jsx_namespace) return get_symbol(jsx_namespace->exports(), jsx_names.element_type, SymbolFlagsType);
    return nullptr;
}

Str get_jsx_element_properties_name(Symbol* jsx_namespace) {
    return get_name_from_jsx_element_attributes_container(jsx_names.element_attributes_property_name_container,
                                                          jsx_namespace);
}

Str get_jsx_element_children_property_name(Symbol* jsx_namespace) {
    if (compiler_options->jsx == JsxEmitReactJSX || compiler_options->jsx == JsxEmitReactJSXDev) return "children";
    return get_name_from_jsx_element_attributes_container(jsx_names.element_children_attribute_name_container,
                                                          jsx_namespace);
}

Str get_name_from_jsx_element_attributes_container(Str name_of_attrib_prop_container, Symbol* jsx_namespace) {
    if (jsx_namespace) {
        auto jsx_element_attrib_prop_interface_sym =
            get_symbol(jsx_namespace->exports(), name_of_attrib_prop_container, SymbolFlagsType);
        if (jsx_element_attrib_prop_interface_sym) {
            auto jsx_element_attrib_prop_interface_type =
                get_declared_type_of_symbol(jsx_element_attrib_prop_interface_sym);
            auto properties_of_jsx_element_attrib_prop_interface =
                get_properties_of_type(jsx_element_attrib_prop_interface_type);
            if (len(properties_of_jsx_element_attrib_prop_interface) == 0) return "";
            if (len(properties_of_jsx_element_attrib_prop_interface) == 1)
                return properties_of_jsx_element_attrib_prop_interface[0]->name();
            if (len(properties_of_jsx_element_attrib_prop_interface) > 1
                && len(jsx_element_attrib_prop_interface_sym->declarations()) != 0) {
                error(jsx_element_attrib_prop_interface_sym->declarations()[0],
                      The_global_type_JSX_0_may_not_have_more_than_one_property, Args(name_of_attrib_prop_container));
            }
        }
    }
    return internal_symbol_name_missing;
}

Type* get_static_type_of_referenced_jsx_constructor(Node* context) {
    if (is_jsx_opening_fragment(context)) return get_jsx_fragment_type(context);
    if (is_jsx_intrinsic_tag_name(context->tag_name())) {
        auto result = get_intrinsic_attributes_type_from_jsx_opening_like_element(context);
        return get_or_create_type_from_signature(create_signature_for_jsx_intrinsic(context, result));
    }
    auto tag_type = check_expression_cached(context->tag_name());
    if (tag_type->flags_ & TypeFlagsStringLiteral) {
        auto result = get_intrinsic_attributes_type_from_string_literal_type(tag_type, context);
        if (!result) return error_type;
        return get_or_create_type_from_signature(create_signature_for_jsx_intrinsic(context, result));
    }
    return tag_type;
}

Type* get_intrinsic_attributes_type_from_string_literal_type(Type* t, Node* location) {
    auto intrinsic_elements_type = get_jsx_type(jsx_names.intrinsic_elements, location);
    if (!is_error_type(intrinsic_elements_type)) {
        auto string_literal_type_name = get_string_literal_value(t);
        auto intrinsic_prop = get_property_of_type(intrinsic_elements_type, string_literal_type_name);
        return intrinsic_prop ? get_type_of_symbol(intrinsic_prop)
                              : get_index_type_of_type(intrinsic_elements_type, string_type);
    }
    return any_type;
}

JsxReferenceKind get_jsx_reference_kind(Node* node) {
    if (is_jsx_intrinsic_tag_name(node->tag_name())) return JsxReferenceKindMixed;
    auto tag_type = get_apparent_type(check_expression(node->tag_name()));
    if (len(get_signatures_of_type(tag_type, SignatureKindConstruct)) != 0) return JsxReferenceKindComponent;
    if (len(get_signatures_of_type(tag_type, SignatureKindCall)) != 0) return JsxReferenceKindFunction;
    return JsxReferenceKindMixed;
}

Signature* create_signature_for_jsx_intrinsic(Node* node, Type* result) {
    auto element_type = get_jsx_element_type_at(node);
    auto parameter_symbol = new_symbol(SymbolFlagsFunctionScopedVariable, "props");
    value_symbol_links.get(parameter_symbol)->resolved_type = result;
    return new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, slice_of<Symbol*>(parameter_symbol),
                         element_type, nullptr, 1);
}

Type* get_intrinsic_attributes_type_from_jsx_opening_like_element(Node* node) {
    Debug::assert(is_jsx_intrinsic_tag_name(node->tag_name()));
    auto links = jsx_element_links.get(node);
    if (links->resolved_jsx_element_attributes_type) return links->resolved_jsx_element_attributes_type;
    auto symbol = get_intrinsic_tag_symbol(node);
    if (links->jsx_flags & JsxFlagsIntrinsicNamedElement) {
        links->resolved_jsx_element_attributes_type = or_else(get_type_of_symbol(symbol), error_type);
        return links->resolved_jsx_element_attributes_type;
    }
    if (links->jsx_flags & JsxFlagsIntrinsicIndexedElement) {
        auto index_info = get_applicable_index_info_for_name(get_jsx_type(jsx_names.intrinsic_elements, node),
                                                             node->tag_name()->text());
        if (index_info) {
            links->resolved_jsx_element_attributes_type = index_info->value_type;
            return links->resolved_jsx_element_attributes_type;
        }
    }
    links->resolved_jsx_element_attributes_type = error_type;
    return links->resolved_jsx_element_attributes_type;
}

Symbol* get_intrinsic_tag_symbol(Node* node) {
    auto links = symbol_node_links.get(node);
    if (links->resolved_symbol) return links->resolved_symbol;
    auto intrinsic_elements_type = get_jsx_type(jsx_names.intrinsic_elements, node);
    if (!is_error_type(intrinsic_elements_type)) {
        auto tag_name = node->tag_name();
        if (!is_identifier(tag_name) && !is_jsx_namespaced_name(tag_name)) panic(Str("Invalid tag name"));
        auto prop_name = tag_name->text();
        if (auto intrinsic_prop = get_property_of_type(intrinsic_elements_type, prop_name)) {
            jsx_element_links.get(node)->jsx_flags |= JsxFlagsIntrinsicNamedElement;
            links->resolved_symbol = intrinsic_prop;
            return links->resolved_symbol;
        }
        auto index_symbol = get_applicable_index_symbol(intrinsic_elements_type, get_string_literal_type(prop_name));
        if (index_symbol) {
            jsx_element_links.get(node)->jsx_flags |= JsxFlagsIntrinsicIndexedElement;
            links->resolved_symbol = index_symbol;
            return links->resolved_symbol;
        }
        if (get_type_of_property_or_index_signature_of_type(intrinsic_elements_type, prop_name)) {
            jsx_element_links.get(node)->jsx_flags |= JsxFlagsIntrinsicIndexedElement;
            links->resolved_symbol = intrinsic_elements_type->symbol_;
            return links->resolved_symbol;
        }
        error(node, Property_0_does_not_exist_on_type_1,
              Args(tag_name->text(), Str("JSX.") + jsx_names.intrinsic_elements));
        links->resolved_symbol = unknown_symbol;
        return links->resolved_symbol;
    }
    if (no_implicit_any)
        error(node, JSX_element_implicitly_has_type_any_because_no_interface_JSX_0_exists,
              Args(jsx_names.intrinsic_elements));
    links->resolved_symbol = unknown_symbol;
    return links->resolved_symbol;
}

Type* get_jsx_stateless_element_type_at(Node* location) {
    auto jsx_element_type = get_jsx_element_type_at(location);
    return jsx_element_type ? get_union_type(few<Type*>(jsx_element_type, null_type)) : nullptr;
}

Type* get_jsx_element_class_type_at(Node* location) {
    auto t = get_jsx_type(jsx_names.element_class, location);
    return is_error_type(t) ? nullptr : t;
}

Type* get_jsx_element_type_at(Node* location) { return get_jsx_type(jsx_names.element, location); }

Type* get_jsx_element_type_type_at(Node* location) {
    auto ns = get_jsx_namespace_at(location);
    if (!ns) return nullptr;
    auto sym = get_jsx_element_type_symbol(ns);
    if (!sym) return nullptr;
    auto t = instantiate_alias_or_interface_with_defaults(sym, nullptr, is_in_js_file(location));
    return t && !is_error_type(t) ? t : nullptr;
}

Type* get_jsx_type(Str name, Node* location) {
    auto jsx_namespace = get_jsx_namespace_at(location);
    auto exports = jsx_namespace ? get_exports_of_symbol(jsx_namespace) : nullptr;
    auto type_symbol = exports ? get_symbol(exports, name, SymbolFlagsType) : nullptr;
    return type_symbol ? get_declared_type_of_symbol(type_symbol) : error_type.get();
}

Symbol* get_jsx_namespace_at(Node* location) {
    JsxElementLinks* links = location ? jsx_element_links.get(location) : nullptr;
    if (links && links->jsx_namespace && links->jsx_namespace != unknown_symbol) return links->jsx_namespace;
    if (!links || links->jsx_namespace != unknown_symbol) {
        auto resolved_namespace = get_jsx_namespace_container_for_implicit_import(location);
        if (!resolved_namespace || resolved_namespace == unknown_symbol) {
            auto namespace_name = get_jsx_namespace(location);
            resolved_namespace = resolve_name(location, namespace_name, SymbolFlagsNamespace, nullptr, false, false);
        }
        if (resolved_namespace) {
            auto candidate = resolve_symbol(get_symbol(get_exports_of_symbol(resolve_symbol(resolved_namespace)),
                                                       jsx_names.jsx, SymbolFlagsNamespace));
            if (candidate && candidate != unknown_symbol) {
                if (links) links->jsx_namespace = candidate;
                return candidate;
            }
        }
        if (links) links->jsx_namespace = unknown_symbol;
    }
    auto s = resolve_symbol(get_global_symbol(jsx_names.jsx, SymbolFlagsNamespace, nullptr));
    return s != unknown_symbol ? s : nullptr;
}

Str get_jsx_namespace(Node* location) {
    if (location) {
        if (auto file = get_file_of(location)) {
            auto links = source_file_links.get(file);
            if (is_jsx_opening_fragment(location)) {
                if (links->local_jsx_fragment_namespace != "") return links->local_jsx_fragment_namespace;
                if (auto entity = get_jsx_fragment_factory_entity(location)) {
                    links->local_jsx_fragment_factory = entity;
                    links->local_jsx_fragment_namespace = get_first_identifier(entity)->text();
                    return links->local_jsx_fragment_namespace;
                }
            } else {
                if (auto local_jsx_namespace = get_local_jsx_namespace(file); local_jsx_namespace != "")
                    return local_jsx_namespace;
            }
        }
    }
    if (_jsx_namespace == "") {
        _jsx_namespace = "React";
        if (compiler_options->jsx_factory != "") {
            _jsx_factory_entity = parse_isolated_entity_name(compiler_options->jsx_factory);
            if (_jsx_factory_entity) _jsx_namespace = get_first_identifier(_jsx_factory_entity)->text();
        } else if (compiler_options->react_namespace != "") {
            _jsx_namespace = compiler_options->react_namespace;
        }
    }
    if (!_jsx_factory_entity) {
        Node* namespace_name = factory.new_identifier(_jsx_namespace);
        Node* function_name = factory.new_identifier("createElement");
        _jsx_factory_entity = factory.make<QualifiedName>(namespace_name, function_name);
    }
    return _jsx_namespace;
}

Str get_local_jsx_namespace(SourceFile* file) {
    auto links = source_file_links.get(file);
    if (auto jsx_pragma = links->local_jsx_namespace == "" ? get_pragma_from_source_file(file, "jsx") : nullptr) {
        links->local_jsx_factory = parse_isolated_entity_name(jsx_pragma->args["factory"].value);
        if (links->local_jsx_factory)
            links->local_jsx_namespace = get_first_identifier(links->local_jsx_factory)->text();
    }
    return links->local_jsx_namespace;
}

Node* get_jsx_factory_entity(Node* location) {
    if (location) {
        get_jsx_namespace(location);
        if (auto local_jsx_factory = source_file_links.get(get_file_of(location))->local_jsx_factory; local_jsx_factory)
            return local_jsx_factory;
    }
    return _jsx_factory_entity;
}

Node* get_jsx_fragment_factory_entity(Node* location) {
    if (location) {
        if (auto file = get_file_of(location)) {
            auto links = source_file_links.get(file);
            if (links->local_jsx_fragment_factory) return links->local_jsx_fragment_factory;
            if (auto jsx_frag_pragma = get_pragma_from_source_file(file, "jsxfrag")) {
                links->local_jsx_fragment_factory = parse_isolated_entity_name(jsx_frag_pragma->args["factory"].value);
                return links->local_jsx_fragment_factory;
            }
        }
    }
    if (compiler_options->jsx_fragment_factory != "")
        return parse_isolated_entity_name(compiler_options->jsx_fragment_factory);
    return nullptr;
}

Node* parse_isolated_entity_name(Str name) {
    auto result = Parser::parse_isolated_entity_name(name);
    if (result) mark_as_synthetic(result);
    return result;
}

Symbol* get_jsx_namespace_container_for_implicit_import(Node* location) {
    auto file = get_file_of(location);
    auto links = jsx_element_links.get(file->as_node());
    if (links->jsx_implicit_import_container)
        return links->jsx_implicit_import_container == unknown_symbol ? nullptr : links->jsx_implicit_import_container;
    auto canonical_error_tag = links->first_jsx_tag_in_file;
    if (!canonical_error_tag) {
        auto visit = [&](this auto& visit, Node* node) -> bool {
            if (is_jsx_element(node) || is_jsx_self_closing_element(node)) {
                links->first_jsx_tag_in_file = node;
                return true;
            }
            if (is_jsx_fragment(node)) {
                links->first_jsx_tag_in_file = node->as_jsx_fragment()->opening_fragment;
                return true;
            }
            return node->for_each_child(visit);
        };
        file->for_each_child(visit);
        canonical_error_tag = links->first_jsx_tag_in_file;
    }
    auto [module_reference, specifier] = get_jsx_runtime_import_specifier(file);
    if (module_reference == "") return nullptr;
    auto error_message =
        This_JSX_tag_requires_the_module_path_0_to_exist_but_none_could_be_found_Make_sure_you_have_types_for_the_appropriate_package_installed;
    auto mod = resolve_external_module(or_else(specifier, canonical_error_tag), module_reference, error_message,
                                       canonical_error_tag, false, nullptr);
    Symbol* result = mod && mod != unknown_symbol ? get_merged_symbol(resolve_symbol(mod)) : nullptr;
    links->jsx_implicit_import_container = or_else(result, unknown_symbol);
    return result;
}

Tup2<Str, Node*> get_jsx_runtime_import_specifier(SourceFile* file) {
    return program->get_jsx_runtime_import_specifier(file->path_key());
}
