// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

void check_unmatched_jsdoc_parameters(Node* node) {
    if (!is_in_js_file(node)) return;
    Slice<Node*> jsdoc_parameters{};
    for (auto tag : get_all_jsdoc_tags(node)) {
        if (tag->kind == KindJSDocParameterTag) {
            auto name = tag->as_jsdoc_parameter_or_property_tag()->name();
            if (is_identifier(name) && len(name->text()) == 0) continue;
            jsdoc_parameters.push(tag);
        }
    }
    if (len(jsdoc_parameters) == 0) return;
    auto parameters = Collections::Set<Str>{};
    auto excluded_parameters = Collections::Set<int>{};
    for (auto [i, param] : enumerate(node->parameters())) {
        auto name = param->as_parameter_declaration()->name();
        if (is_identifier(name)) parameters.add(name->text());
        if (is_binding_pattern(name)) excluded_parameters.add(i);
    }
    if (contains_arguments_reference(node)) {
        auto last_jsdoc_param_index = len(jsdoc_parameters) - 1;
        auto last_jsdoc_param = jsdoc_parameters[last_jsdoc_param_index]->as_jsdoc_parameter_or_property_tag();
        if (!last_jsdoc_param || !is_identifier(last_jsdoc_param->name())) return;
        if (excluded_parameters.has(last_jsdoc_param_index) || parameters.has(last_jsdoc_param->name()->text())) return;
        if (!last_jsdoc_param->type_expression || !last_jsdoc_param->type_expression->type()) return;
        if (is_array_type(get_type_from_type_node(last_jsdoc_param->type_expression->type()))) return;
        error(
            last_jsdoc_param->name(),
            JSDoc_param_tag_has_name_0_but_there_is_no_parameter_with_that_name_It_would_match_arguments_if_it_had_an_array_type,
            Args(last_jsdoc_param->name()->text()));
    } else {
        for (auto [index, tag] : enumerate(jsdoc_parameters)) {
            auto name = tag->as_jsdoc_parameter_or_property_tag()->name();
            auto is_name_first = tag->as_jsdoc_parameter_or_property_tag()->is_name_first;
            if (excluded_parameters.has(index) || is_identifier(name) && parameters.has(name->text())) continue;
            if (is_qualified_name(name)) {
                error(name, Qualified_name_0_is_not_allowed_without_a_leading_param_object_1,
                      Args{entity_name_to_string(name), entity_name_to_string(name->as_qualified_name()->left)});
            } else if (!is_name_first) {
                error(name, JSDoc_param_tag_has_name_0_but_there_is_no_parameter_with_that_name, Args(name->text()));
            }
        }
    }
}

void check_jsdoc_augments_tag_matches_extends(Node* node, Node* base_type_node, Type* base_type) {
    if (!is_in_js_file(node)) return;
    auto file = get_file_of(node);
    for (auto j : node->eager_jsdoc(file)) {
        if (!j->as_jsdoc()->tags) continue;
        for (auto tag : j->as_jsdoc()->tags->nodes) {
            if (tag->kind != KindJSDocAugmentsTag) continue;
            auto source_type_node = tag->class_name();
            auto source_type = get_type_from_type_node(source_type_node);
            auto source_name =
                get_last_identifier_of_entity_name(source_type_node->as_type_reference_node()->type_name);
            if (is_entity_name_expression(base_type_node->expression())) {
                if (is_type_identical_to(source_type, base_type)) continue;
                auto target_name = get_identifier_from_entity_name_expression(base_type_node->expression());
                if (target_name && source_name) {
                    error(source_name, JSDoc_0_1_does_not_match_the_extends_2_clause,
                          Args(tag->tag_name()->text(), source_name->text(), target_name->text()));
                }
            } else if (source_name && !is_type_assignable_to(base_type, source_type)) {
                error(source_name, JSDoc_0_1_does_not_match_the_extends_2_clause,
                      Args(tag->tag_name()->text(), source_name->text(),
                           Scanner::get_text_of_node(base_type_node->expression())));
            }
        }
    }
}
