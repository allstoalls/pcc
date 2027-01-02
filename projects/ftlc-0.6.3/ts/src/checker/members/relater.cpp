// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

INLINE bool is_type_identical_to(Type* source, Type* target) {
    if (source == target) return true;
    auto rewritten = [](Type* t) -> bool {
        return (t->flags_
                & (TypeFlagsIntersection | TypeFlagsIndexedAccess | TypeFlagsConditional | TypeFlagsSubstitution))
            || (t->flags_ & TypeFlagsUnion) && (t->object_flags_ & ObjectFlagsContainsIntersections);
    };
    return (source->flags_ == target->flags_ || rewritten(source) || rewritten(target))
        && is_type_related_to(source, target, identity_relation);
}

Ternary compare_types_identical(Type* source, Type* target) {
    return is_type_related_to(source, target, identity_relation) ? TernaryTrue : TernaryFalse;
}

Ternary compare_types_assignable_simple(Type* source, Type* target) {
    return is_type_related_to(source, target, assignable_relation) ? TernaryTrue : TernaryFalse;
}

Ternary compare_types_assignable_worker(Type* source, Type* target, bool report_errors) {
    return is_type_related_to(source, target, assignable_relation) ? TernaryTrue : TernaryFalse;
}

Ternary compare_types_subtype_of(Type* source, Type* target) {
    return is_type_related_to(source, target, subtype_relation) ? TernaryTrue : TernaryFalse;
}

INLINE bool is_type_assignable_to(Type* source, Type* target) {
    return is_type_related_to(source, target, assignable_relation);
}

bool is_type_subtype_of(Type* source, Type* target) { return is_type_related_to(source, target, subtype_relation); }

bool is_type_strict_subtype_of(Type* source, Type* target) {
    return is_type_related_to(source, target, strict_subtype_relation);
}

bool is_type_comparable_to(Type* source, Type* target) {
    return is_type_related_to(source, target, comparable_relation);
}

bool are_types_comparable(Type* type1, Type* type2) {
    if (is_string_literal_outside_enum(type1) && is_string_literal_outside_enum(type2))
        return get_regular_type_of_literal_type(type1) == get_regular_type_of_literal_type(type2);
    return is_type_comparable_to(type1, type2) || is_type_comparable_to(type2, type1);
}

bool is_type_related_to(Type* source, Type* target, Relation* relation) {
    if (is_fresh_literal_type(source)) source = source->as_literal_type()->regular_type;
    if (is_fresh_literal_type(target)) target = target->as_literal_type()->regular_type;
    if (source == target) return true;
    if (relation != identity_relation) {
        if (relation == comparable_relation && !(target->flags_ & TypeFlagsNever)
                && is_simple_type_related_to(target, source, relation, nullptr)
            || is_simple_type_related_to(source, target, relation, nullptr)) {
            return true;
        }
    } else if (!((source->flags_ | target->flags_)
                 & ((TypeFlagsUnionOrIntersection | TypeFlagsIndexedAccess) | TypeFlagsConditional
                    | TypeFlagsSubstitution))) {
        if (source->flags_ != target->flags_) return false;
        if (source->flags_ & TypeFlagsSingleton) return true;
    }
    if ((source->flags_ & TypeFlagsObject) && (target->flags_ & TypeFlagsObject)) {
        auto [id, _1] = get_relation_key(source, target, IntersectionStateNone, relation == identity_relation, false);
        if (auto related = relation->get(id); related != RelationComparisonResultNone) {
            reliability_flags |=
                related & (RelationComparisonResultReportsUnmeasurable | RelationComparisonResultReportsUnreliable);
            return (related & RelationComparisonResultSucceeded) != RelationComparisonResult(0);
        }
        if (have_different_tags(source, target)) {
            relation->set(id, RelationComparisonResultFailed);
            return false;
        }
    }
    if ((source->flags_ & TypeFlagsStructuredOrInstantiable) || (target->flags_ & TypeFlagsStructuredOrInstantiable))
        return check_type_related_to(source, target, relation, nullptr);
    return false;
}

bool have_different_tags(Type* source, Type* target) {
    if (!(source->object_flags_ & target->object_flags_ & ObjectFlagsMembersResolved)) return false;
    if ((source->object_flags_ & target->object_flags_ & ObjectFlagsReference) && source->target() == target->target()
        || source->alias && target->alias && source->alias->symbol_ == target->alias->symbol_)
        return false;
    auto tag_of = [&](Symbol* property) -> Type* {
        auto links = property ? value_symbol_links.known(property) : nullptr;
        auto t = links ? links->resolved_type.get() : nullptr;
        return t && is_string_literal_outside_enum(t) ? get_regular_type_of_literal_type(t) : nullptr;
    };
    auto& properties = target->as_structured_type()->properties;
    auto first = len(properties) != 0 ? properties[0] : nullptr;
    auto tag = tag_of(first);
    if (!tag) return false;
    auto other = tag_of(source->as_structured_type()->get_member(first->name()));
    return other && other != tag;
}

INLINE bool is_simple_type_related_to(Type* source, Type* target, Relation* relation, ErrorReporter error_reporter) {
    if (((source->flags_ & ~TypeFlagsStructuredOrInstantiable)
         | (target->flags_ & ~(TypeFlagsStructuredOrInstantiable & ~TypeFlagsUnion)))
        == TypeFlags(0)) {
        return false;
    }
    constexpr auto quick_sources =
        TypeFlagsAnyOrUnknown | TypeFlagsNever | TypeFlagsUndefined | TypeFlagsNull | TypeFlagsEnumLiteral;
    constexpr auto quick_targets =
        TypeFlagsStructuredOrInstantiable & ~TypeFlagsUnion | TypeFlagsStringLiteral | TypeFlagsNumberLiteral;
    if (!(source->flags_ & quick_sources) && !(target->flags_ & ~quick_targets))
        return false;
    return is_simple_type_related_to_worker(source, target, relation, error_reporter);
}

bool is_simple_type_related_to_worker(Type* source, Type* target, Relation* relation, ErrorReporter error_reporter) {
    auto s = source->flags_;
    auto t = target->flags_;
    if (s == t
        && (s == (TypeFlagsNumberLiteral | TypeFlagsEnumLiteral)
            || s == (TypeFlagsStringLiteral | TypeFlagsEnumLiteral))) {
        return source->as_literal_type()->value == target->as_literal_type()->value
            && is_enum_type_related_to(source->symbol_, target->symbol_, error_reporter);
    }
    if (!((s | t) & ~TypeFlagsStructuredOrInstantiable))
        return (t & TypeFlagsUnion) && (relation == assignable_relation || relation == comparable_relation)
            && is_unknown_like_union_type(target);
    if ((t & TypeFlagsAny) || (s & TypeFlagsNever) || source == wildcard_type) return true;
    if ((t & TypeFlagsUnknown) && !(relation == strict_subtype_relation && (s & TypeFlagsAny))) return true;
    if (t & TypeFlagsNever) return false;
    if ((s & TypeFlagsStringLike) && (t & TypeFlagsString)) return true;
    if ((s & TypeFlagsStringLiteral) && (s & TypeFlagsEnumLiteral) && (t & TypeFlagsStringLiteral)
        && !(t & TypeFlagsEnumLiteral) && source->as_literal_type()->value == target->as_literal_type()->value) {
        return true;
    }
    if ((s & TypeFlagsNumberLike) && (t & TypeFlagsNumber)) return true;
    if ((s & TypeFlagsNumberLiteral) && (s & TypeFlagsEnumLiteral) && (t & TypeFlagsNumberLiteral)
        && !(t & TypeFlagsEnumLiteral) && source->as_literal_type()->value == target->as_literal_type()->value) {
        return true;
    }
    if ((s & TypeFlagsBigIntLike) && (t & TypeFlagsBigInt)) return true;
    if ((s & TypeFlagsBooleanLike) && (t & TypeFlagsBoolean)) return true;
    if ((s & TypeFlagsESSymbolLike) && (t & TypeFlagsESSymbol)) return true;
    if ((s & TypeFlagsEnum) && (t & TypeFlagsEnum) && source->symbol_->name() == target->symbol_->name()
        && is_enum_type_related_to(source->symbol_, target->symbol_, error_reporter)) {
        return true;
    }
    if ((s & TypeFlagsEnumLiteral) && (t & TypeFlagsEnumLiteral)) {
        if ((s & TypeFlagsUnion) && (t & TypeFlagsUnion)
            && is_enum_type_related_to(source->symbol_, target->symbol_, error_reporter))
            return true;
        if ((s & TypeFlagsLiteral) && (t & TypeFlagsLiteral)
            && source->as_literal_type()->value == target->as_literal_type()->value
            && is_enum_type_related_to(source->symbol_, target->symbol_, error_reporter)) {
            return true;
        }
    }
    if ((s & TypeFlagsUndefined)
        && (!strict_null_checks && !(t & TypeFlagsUnionOrIntersection) || (t & (TypeFlagsUndefined | TypeFlagsVoid))))
        return true;
    if ((s & TypeFlagsNull) && (!strict_null_checks && !(t & TypeFlagsUnionOrIntersection) || (t & TypeFlagsNull)))
        return true;
    if ((s & TypeFlagsObject) && (t & TypeFlagsNonPrimitive)
        && !(relation == strict_subtype_relation && is_empty_anonymous_object_type(source)
             && !(source->object_flags_ & ObjectFlagsFreshLiteral))) {
        return true;
    }
    if (relation == assignable_relation || relation == comparable_relation) {
        if (s & TypeFlagsAny) return true;
        if ((s & TypeFlagsNumber)
            && ((t & TypeFlagsEnum) || (t & TypeFlagsNumberLiteral) && (t & TypeFlagsEnumLiteral)))
            return true;
        if ((s & TypeFlagsNumberLiteral) && !(s & TypeFlagsEnumLiteral)
            && ((t & TypeFlagsEnum)
                || (t & TypeFlagsNumberLiteral) && (t & TypeFlagsEnumLiteral)
                    && source->as_literal_type()->value == target->as_literal_type()->value)) {
            return true;
        }
        if (is_unknown_like_union_type(target)) return true;
    }
    return false;
}

COLD bool is_enum_type_related_to(Symbol* source, Symbol* target, ErrorReporter error_reporter) {
    auto source_symbol = source->flags() & SymbolFlagsEnumMember ? get_parent_of_symbol(source) : source;
    auto target_symbol = target->flags() & SymbolFlagsEnumMember ? get_parent_of_symbol(target) : target;
    if (source_symbol == target_symbol) return true;
    if (source_symbol->name() != target_symbol->name() || !(source_symbol->flags() & SymbolFlagsRegularEnum)
        || !(target_symbol->flags() & SymbolFlagsRegularEnum)) {
        return false;
    }
    auto key = EnumRelationKey{.source_id = get_symbol_id(source_symbol), .target_id = get_symbol_id(target_symbol)};
    if (auto entry = enum_relation[key]; entry != RelationComparisonResultNone
        && !((entry & RelationComparisonResultFailed) && error_reporter != nullptr)) {
        return (entry & RelationComparisonResultSucceeded) != RelationComparisonResult(0);
    }
    auto fail = [&](Message* message, auto args) {
        if (error_reporter != nullptr) error_reporter(message, args());
        enum_relation.set(key, RelationComparisonResultFailed);
        return false;
    };
    auto target_enum_type = get_type_of_symbol(target_symbol);
    for (auto source_property : get_properties_of_type(get_type_of_symbol(source_symbol))) {
        if (source_property->flags() & SymbolFlagsEnumMember) {
            auto target_property = get_property_of_type(target_enum_type, source_property->name());
            if (!target_property || !(target_property->flags() & SymbolFlagsEnumMember)) {
                return fail(Property_0_is_missing_in_type_1, [&] {
                    return Args{symbol_to_string(source_property),
                                get_type_name_for_error_display(get_declared_type_of_symbol(target_symbol))};
                });
            }
            auto source_value = get_enum_member_value(get_declaration_of_kind(source_property, KindEnumMember)).value;
            auto target_value = get_enum_member_value(get_declaration_of_kind(target_property, KindEnumMember)).value;
            if (source_value != target_value) {
                if (source_value != nullptr && target_value != nullptr) {
                    return fail(Each_declaration_of_0_1_differs_in_its_value_where_2_was_expected_but_3_was_given, [&] {
                        return Args{symbol_to_string(target_symbol), symbol_to_string(target_property),
                                    value_to_string(target_value), value_to_string(source_value)};
                    });
                }
                if (is<Str>(source_value) || is<Str>(target_value)) {
                    return fail(
                        One_value_of_0_1_is_the_string_2_and_the_other_is_assumed_to_be_an_unknown_numeric_value, [&] {
                            return Args{symbol_to_string(target_symbol), symbol_to_string(target_property),
                                        value_to_string(or_else(source_value, target_value))};
                        });
                }
            }
        }
    }
    enum_relation.set(key, RelationComparisonResultSucceeded);
    return true;
}

bool check_type_assignable_to(Type* source, Type* target, Node* error_node, Message* head_message) {
    return check_type_related_to_ex(source, target, assignable_relation, error_node, head_message, nullptr);
}

bool check_type_assignable_to_ex(Type* source, Type* target, Node* error_node, Message* head_message,
                                 Slice<Diagnostic*>* diagnostic_output) {
    return check_type_related_to_ex(source, target, assignable_relation, error_node, head_message, diagnostic_output);
}

bool check_type_comparable_to(Type* source, Type* target, Node* error_node, Message* head_message) {
    return check_type_related_to_ex(source, target, comparable_relation, error_node, head_message, nullptr);
}

bool check_type_related_to(Type* source, Type* target, Relation* relation, Node* error_node) {
    return check_type_related_to_ex(source, target, relation, error_node, nullptr, nullptr);
}

bool check_type_related_to_ex(Type* source, Type* target, Relation* relation, Node* error_node, Message* head_message,
                              Slice<Diagnostic*>* diagnostic_output) {
    auto r = get_relater();
    r->relation = relation;
    r->error_node = error_node;
    r->relation_count = (16000000 - relation->size()) / 8;
    auto result = r->is_related_to_ex(source, target, RecursionFlagsBoth, error_node != nullptr, head_message,
                                      IntersectionStateNone);
    if (r->overflow) {
        auto [id, _1] = get_relation_key(source, target, IntersectionStateNone, relation == identity_relation, false);
        relation->set(id, RelationComparisonResultFailed | RelationComparisonResultComplexityOverflow);
        if (!error_node) error_node = current_node;
        report_diagnostic(new_diagnostic_for_node(error_node, Excessive_complexity_comparing_types_0_and_1,
                                                  Args{type_to_string(source), type_to_string(target)}),
                          diagnostic_output);
    } else if (r->error_chain) {
        if (head_message && error_node && result == TernaryFalse && source->symbol_
            && export_type_links.has(source->symbol_)) {
            auto links = export_type_links.get(source->symbol_);
            if (links->originating_import && !is_import_call(links->originating_import)) {
                auto helpful_retry =
                    check_type_related_to(get_type_of_symbol(links->target), target, relation, nullptr);
                if (helpful_retry) {
                    r->related_info.push(new_diagnostic_for_node(
                        links->originating_import,
                        Type_originates_at_this_import_A_namespace_style_import_cannot_be_called_or_constructed_and_will_cause_a_failure_at_runtime_Consider_using_a_default_import_or_import_require_here_instead,
                        nullptr));
                }
            }
        }
        report_diagnostic(create_diagnostic_chain_from_error_chain(r->error_chain, r->error_node, r->related_info),
                          diagnostic_output);
    }
    put_relater(r);
    return result != TernaryFalse;
}

void report_diagnostic(Diagnostic* diagnostic, Slice<Diagnostic*>* diagnostic_output) {
    if (diagnostic) {
        if (diagnostic_output) (*diagnostic_output).push(diagnostic);
        else add_diagnostic(diagnostic);
    }
}

bool check_type_assignable_to_and_optionally_elaborate(Type* source, Type* target, Node* error_node, Node* expr,
                                                       Message* head_message, Slice<Diagnostic*>* diagnostic_output) {
    return check_type_related_to_and_optionally_elaborate(source, target, assignable_relation, error_node, expr,
                                                          head_message, diagnostic_output);
}

bool check_type_related_to_and_optionally_elaborate(Type* source, Type* target, Relation* relation, Node* error_node,
                                                    Node* expr, Message* head_message,
                                                    Slice<Diagnostic*>* diagnostic_output) {
    if (is_type_related_to(source, target, relation)) return true;
    if (error_node && !elaborate_error(expr, source, target, relation, head_message, diagnostic_output))
        return check_type_related_to_ex(source, target, relation, error_node, head_message, diagnostic_output);
    return false;
}

bool elaborate_error(Node* node, Type* source, Type* target, Relation* relation, Message* head_message,
                     Slice<Diagnostic*>* diagnostic_output) {
    if (!node || is_or_has_generic_conditional(target) || compiler_options->no_check == TSTrue) return false;
    if (elaborate_did_you_mean_to_call_or_construct(node, source, target, relation, SignatureKindConstruct,
                                                    head_message, diagnostic_output)
        || elaborate_did_you_mean_to_call_or_construct(node, source, target, relation, SignatureKindCall, head_message,
                                                       diagnostic_output)) {
        return true;
    }
    switch (node->kind) {
        case KindAsExpression:
            if (!is_const_assertion(node)) break;
            [[fallthrough]];
        case KindJsxExpression: case KindParenthesizedExpression:
            return elaborate_error(node->expression(), source, target, relation, head_message, diagnostic_output);
        case KindBinaryExpression:
            switch (node->as_binary_expression()->operator_token->kind) {
                case KindEqualsToken: case KindCommaToken:
                    return elaborate_error(node->as_binary_expression()->right, source, target, relation, head_message,
                                           diagnostic_output);
            }
            break;
        case KindObjectLiteralExpression:
            return elaborate_object_literal(node, source, target, relation, diagnostic_output);
        case KindArrayLiteralExpression:
            return elaborate_array_literal(node, source, target, relation, diagnostic_output);
        case KindArrowFunction: return elaborate_arrow_function(node, source, target, relation, diagnostic_output);
        case KindJsxAttributes: return elaborate_jsx_components(node, source, target, relation, diagnostic_output);
    }
    return false;
}

bool is_or_has_generic_conditional(Type* t) {
    return (t->flags_ & TypeFlagsConditional)
        || (t->flags_ & TypeFlagsIntersection)
        && Core::some(t->types(), [this](Type* a0) { return is_or_has_generic_conditional(a0); });
}

bool elaborate_did_you_mean_to_call_or_construct(Node* node, Type* source, Type* target, Relation* relation,
                                                 SignatureKind kind, Message* head_message,
                                                 Slice<Diagnostic*>* diagnostic_output) {
    if (Core::some(get_signatures_of_type(source, kind), [&](Signature* s) -> bool {
            auto return_type = get_return_type_of_signature(s);
            return !(return_type->flags_ & (TypeFlagsAny | TypeFlagsNever))
                && check_type_related_to(return_type, target, relation, nullptr);
        })) {
        Slice<Diagnostic*>& diags = *create<Slice<Diagnostic*>>();
        if (!check_type_related_to_ex(source, target, relation, node, head_message, &diags)) {
            auto diagnostic = diags[0];
            auto message = kind == SignatureKindConstruct ? Did_you_mean_to_use_new_with_this_expression
                                                          : Did_you_mean_to_call_this_expression;
            report_diagnostic(diagnostic->add_related_info(new_diagnostic_for_node(node, message, nullptr)),
                              diagnostic_output);
            return true;
        }
    }
    return false;
}

bool elaborate_object_literal(Node* node, Type* source, Type* target, Relation* relation,
                              Slice<Diagnostic*>* diagnostic_output) {
    if (target->flags_ & (TypeFlagsPrimitive | TypeFlagsNever)) return false;
    bool reported_error = false;
    for (auto prop : node->properties()) {
        if (is_spread_assignment(prop)) continue;
        auto name_type = get_literal_type_from_property(get_symbol_of_declaration(prop),
                                                        TypeFlagsStringOrNumberLiteralOrUnique, false);
        if (!name_type || (name_type->flags_ & TypeFlagsNever)) continue;
        switch (prop->kind) {
            case KindSetAccessor: case KindGetAccessor: case KindMethodDeclaration:
            case KindShorthandPropertyAssignment:
                reported_error = elaborate_element(source, target, relation, prop->name(), nullptr, name_type, nullptr,
                                                   nullptr, diagnostic_output)
                    || reported_error;
                break;
            case KindPropertyAssignment: {
                auto message = is_computed_non_literal_name(prop->name())
                    ? Type_of_computed_property_s_value_is_0_which_is_not_assignable_to_type_1
                    : nullptr;
                reported_error = elaborate_element(source, target, relation, prop->name(), prop->initializer(),
                                                   name_type, message, nullptr, diagnostic_output)
                    || reported_error;
                break;
            }
        }
    }
    return reported_error;
}

bool elaborate_array_literal(Node* node, Type* source, Type* target, Relation* relation,
                             Slice<Diagnostic*>* diagnostic_output) {
    if (target->flags_ & (TypeFlagsPrimitive | TypeFlagsNever)) return false;
    if (!is_tuple_like_type(source)) {
        push_contextual_type(node, target, false);
        source = check_array_literal(node, CheckModeContextual | CheckModeForceTuple);
        pop_contextual_type();
        if (!is_tuple_like_type(source)) return false;
    }
    bool reported_error = false;
    for (auto [i, element] : enumerate(node->elements())) {
        if (is_omitted_expression(element)
            || is_tuple_like_type(target) && !get_property_of_type(target, JsNum::number_string(JsNum::Number(i))))
            continue;
        auto name_type = get_number_literal_type(JsNum::Number(i));
        auto check_node = get_effective_check_node(element);
        reported_error = elaborate_element(source, target, relation, check_node, check_node, name_type, nullptr,
                                           nullptr, diagnostic_output)
            || reported_error;
    }
    return reported_error;
}

bool elaborate_element(Type* source, Type* target, Relation* relation, Node* prop, Node* next, Type* name_type,
                       Message* error_message, Func<Diagnostic*(Node*)> diagnostic_factory,
                       Slice<Diagnostic*>* diagnostic_output) {
    auto target_prop_type = get_best_match_indexed_access_type_or_undefined(source, target, name_type);
    if (!target_prop_type || (target_prop_type->flags_ & TypeFlagsIndexedAccess)) return false;
    auto source_prop_type = get_indexed_access_type_or_undefined(source, name_type, AccessFlagsNone, nullptr, nullptr);
    if (!source_prop_type || check_type_related_to(source_prop_type, target_prop_type, relation, nullptr)) return false;
    if (next && elaborate_error(next, source_prop_type, target_prop_type, relation, nullptr, diagnostic_output))
        return true;
    Slice<Diagnostic*>& diags = *create<Slice<Diagnostic*>>();
    auto specific_source = source_prop_type;
    if (next) specific_source = check_expression_for_mutable_location_with_contextual_type(next, source_prop_type);
    if (diagnostic_factory != nullptr) {
        diags.push(diagnostic_factory(prop));
    } else if (exact_optional_property_types
               && is_exact_optional_property_mismatch(specific_source, target_prop_type)) {
        diags.push(new_diagnostic_for_node(
            prop,
            Type_0_is_not_assignable_to_type_1_with_exactOptionalPropertyTypes_Colon_true_Consider_adding_undefined_to_the_type_of_the_target,
            Args{type_to_string(specific_source), type_to_string(target_prop_type)}));
    } else {
        auto prop_name = get_property_name_from_index(name_type, nullptr);
        auto is_optional = [&](Type* t) {
            auto property = get_property_of_type(t, prop_name);
            return property && (property->flags() & SymbolFlagsOptional);
        };
        auto target_is_optional = is_optional(target), source_is_optional = is_optional(source);
        target_prop_type = remove_missing_type(target_prop_type, target_is_optional);
        source_prop_type = remove_missing_type(source_prop_type, target_is_optional && source_is_optional);
        auto result =
            check_type_related_to_ex(specific_source, target_prop_type, relation, prop, error_message, &diags);
        if (result && specific_source != source_prop_type)
            check_type_related_to_ex(source_prop_type, target_prop_type, relation, prop, error_message, &diags);
    }
    if (len(diags) == 0) return false;
    auto diagnostic = diags[0];
    Str property_name{};
    Symbol* target_prop{};
    if (is_type_usable_as_property_name(name_type)) {
        property_name = get_property_name_from_type(name_type);
        target_prop = get_property_of_type(target, property_name);
    }
    bool issued_elaboration = false;
    if (!target_prop) {
        auto index_info = get_applicable_index_info(target, name_type);
        if (index_info && index_info->declaration
            && !program->is_source_file_default_library(get_file_of(index_info->declaration)->path_key())) {
            issued_elaboration = true;
            diagnostic->add_related_info(new_diagnostic_for_node(
                index_info->declaration, The_expected_type_comes_from_this_index_signature, nullptr));
        }
    }
    auto target_node = target_prop ? first_or_nil(target_prop->declarations()) : nullptr;
    if (!target_node && target->symbol_) target_node = first_or_nil(target->symbol_->declarations());
    if (!issued_elaboration && target_node) {
        if (property_name == "" || (name_type->flags_ & TypeFlagsUniqueESSymbol))
            property_name = type_to_string(name_type);
        if (!program->is_source_file_default_library(get_file_of(target_node)->path_key())) {
            diagnostic->add_related_info(new_diagnostic_for_node(
                target_node, The_expected_type_comes_from_property_0_which_is_declared_here_on_type_1,
                Args(property_name, type_to_string(target))));
        }
    }
    report_diagnostic(diagnostic, diagnostic_output);
    return true;
}

Type* get_best_match_indexed_access_type_or_undefined(Type* source, Type* target, Type* name_type) {
    if (auto idx = get_indexed_access_type_or_undefined(target, name_type, AccessFlagsNone, nullptr, nullptr))
        return idx;
    if (target->flags_ & TypeFlagsUnion) {
        auto best = get_best_matching_type(source, target, own([this](Type* a0, Type* a1) mutable -> Ternary {
                                               return compare_types_assignable_simple(a0, a1);
                                           }));
        if (best) return get_indexed_access_type_or_undefined(best, name_type, AccessFlagsNone, nullptr, nullptr);
    }
    return nullptr;
}

Type* check_expression_for_mutable_location_with_contextual_type(Node* next, Type* source_prop_type) {
    push_contextual_type(next, source_prop_type, false);
    auto result = check_expression_for_mutable_location(next, CheckModeContextual);
    pop_contextual_type();
    return result;
}

bool elaborate_arrow_function(Node* node, Type* source, Type* target, Relation* relation,
                              Slice<Diagnostic*>* diagnostic_output) {
    if (is_block(node->body()) || Core::some(node->parameters(), has_type)) return false;
    auto source_sig = get_single_call_signature(source);
    if (!source_sig) return false;
    auto target_signatures = get_signatures_of_type(target, SignatureKindCall);
    if (len(target_signatures) == 0) return false;
    auto return_expression = node->body();
    auto source_return = get_return_type_of_signature(source_sig);
    auto target_return = get_union_type(Core::map<Signature*, Type*>(
        target_signatures, [this](Signature* a0) -> Type* { return get_return_type_of_signature(a0); }));
    if (check_type_related_to(source_return, target_return, relation, nullptr)) return false;
    if (return_expression
        && elaborate_error(return_expression, source_return, target_return, relation, nullptr, diagnostic_output))
        return true;
    Slice<Diagnostic*>& diags = *create<Slice<Diagnostic*>>();
    check_type_related_to_ex(source_return, target_return, relation, return_expression, nullptr, &diags);
    if (len(diags) != 0) {
        auto diagnostic = diags[0];
        if (target->symbol_ && len(target->symbol_->declarations()) != 0) {
            diagnostic->add_related_info(
                new_diagnostic_for_node(target->symbol_->declarations()[0],
                                        The_expected_type_comes_from_the_return_type_of_this_signature, nullptr));
        }
        if (!(get_function_flags(node) & FunctionFlagsAsync) && !get_type_of_property_of_type(source_return, "then")
            && check_type_related_to(create_promise_type(source_return), target_return, relation, nullptr)) {
            diagnostic->add_related_info(
                new_diagnostic_for_node(node, Did_you_mean_to_mark_this_function_as_async, nullptr));
        }
        report_diagnostic(diagnostic, diagnostic_output);
        return true;
    }
    return false;
}

Type* get_type_with_same_members(Type* t) {
    if (t->object_flags_ & (ObjectFlagsMembersResolved | ObjectFlagsMapped)) return nullptr;
    auto target = t->object_flags_ & (ObjectFlagsReference | ObjectFlagsInstantiated) ? t->target() : nullptr;
    if (!target || target == t || (target->object_flags_ & ObjectFlagsTuple)) return nullptr;
    auto is_fixed = [](Type* base) {
        return base->object_flags_ & (ObjectFlagsClassOrInterface | ObjectFlagsReference);
    };
    return every(get_base_types(target), is_fixed) ? target : nullptr;
}

Slice<Symbol*> without_optional(Slice<Symbol*> properties) {
    if (len(properties) < 12) return properties;
    auto& known = required_properties[int(reinterpret_cast<uptr>(properties.p) >> 5 & 127)];
    if (known.of.p != properties.p || known.of.n != properties.n) {
        auto is_required = [](Symbol* p) { return !(p->flags() & SymbolFlagsOptional); };
        if (len(properties) < 64) known = {properties, Core::filter(properties, is_required)};
        else if (auto kept = many_required_properties.lookup(properties.p); kept && kept->v.of.n == properties.n)
            known = kept->v;
        else many_required_properties.set(properties.p, known = {properties, Core::filter(properties, is_required)});
    }
    return known.required;
}

COLD bool is_weak_type(Type* t) {
    if (t->flags_ & TypeFlagsObject) {
        if (auto generic = get_type_with_same_members(t)) return is_weak_type(generic);
        auto resolved = resolve_structured_type_members(t);
        return len(resolved->get_signatures()) == 0 && len(resolved->get_index_infos()) == 0
            && get_property_count_of_type(t) != 0
            && every(without_optional(get_layout_properties_of_type(t)),
                     [&](Symbol* p) { return (p->flags() & SymbolFlagsOptional) != SymbolFlags(0); });
    }
    if (t->flags_ & TypeFlagsSubstitution) return is_weak_type(t->as_substitution_type()->base_type);
    if (t->flags_ & TypeFlagsIntersection) return every(t->types(), [this](Type* a0) { return is_weak_type(a0); });
    return false;
}

bool has_common_properties(Type* source, Type* target, bool is_comparing_jsx_attributes) {
    for (auto prop : get_properties_of_type(source))
        if (is_known_property(target, prop->name(), is_comparing_jsx_attributes)) return true;
    return false;
}

bool is_known_property(Type* target_type, Str name, bool is_comparing_jsx_attributes) {
    if (target_type->flags_ & TypeFlagsObject) {
        if (get_property_of_object_type(target_type, name) || get_applicable_index_info_for_name(target_type, name)
            || is_late_bound_name(name) && get_index_info_of_type(target_type, string_type)
            || is_comparing_jsx_attributes && is_hyphenated_jsx_name(name)) {
            return true;
        }
    }
    if (target_type->flags_ & TypeFlagsSubstitution)
        return is_known_property(target_type->as_substitution_type()->base_type, name, is_comparing_jsx_attributes);
    if ((target_type->flags_ & TypeFlagsUnionOrIntersection) && is_excess_property_check_target(target_type)) {
        for (auto t : target_type->types())
            if (is_known_property(t, name, is_comparing_jsx_attributes)) return true;
    }
    return false;
}

INLINE bool is_deeply_nested_type(StackedType s, Slice<StackedType> stack, int max_depth) {
    return len(stack) >= max_depth && is_deeply_nested_type_worker(s, stack, max_depth);
}

SLOW bool is_deeply_nested_type_worker(StackedType s, Slice<StackedType> stack, int max_depth) {
    auto identity = s.identity;
    if (!identity.value) {
        auto target = get_recursion_identity_target(s.t);
        if (target->flags_ & TypeFlagsIntersection) {
            for (auto t : target->types())
                if (is_deeply_nested_type(t.get(), stack, max_depth)) return true;
            return false;
        }
        identity = get_recursion_identity_from_target(target);
    }
    int count = 0;
    TypeId last_type_id = TypeId(0);
    for (auto& other : stack) {
        if (other.identity.value
                ? other.identity.value.v != identity.value.v
                : !(other.parts & identity.bit()) || !has_matching_recursion_identity(other.t, identity))
            continue;
        auto id = other.t->id;
        if (id >= last_type_id && ++count >= max_depth) return true;
        last_type_id = id;
    }
    return false;
}

Type* get_best_matching_type(Type* source, Type* target, Func<Ternary(Type*, Type*)> is_related_to) {
    if (auto t = find_matching_discriminant_type(source, target, is_related_to); t) return t;
    if (auto t = find_matching_type_reference_or_type_alias_reference(source, target); t) return t;
    if (auto t = find_best_type_for_object_literal(source, target); t) return t;
    if (auto t = find_best_type_for_invokable(source, target, SignatureKindCall); t) return t;
    if (auto t = find_best_type_for_invokable(source, target, SignatureKindConstruct); t) return t;
    return find_most_overlappy_type(source, target);
}

Type* find_matching_type_reference_or_type_alias_reference(Type* source, Type* union_target) {
    auto source_object_flags = source->object_flags_;
    if ((source_object_flags & (ObjectFlagsReference | ObjectFlagsAnonymous))
        && (union_target->flags_ & TypeFlagsUnion)) {
        for (auto target : union_target->types()) {
            if (target->flags_ & TypeFlagsObject) {
                auto overlap_obj_flags = source_object_flags & target->object_flags_;
                if ((overlap_obj_flags & ObjectFlagsReference) && source->target() == target->target()) return target;
                if ((overlap_obj_flags & ObjectFlagsAnonymous) && source->alias && target->alias
                    && source->alias->symbol_ == target->alias->symbol_)
                    return target;
            }
        }
    }
    return nullptr;
}

Type* find_best_type_for_invokable(Type* source, Type* union_target, SignatureKind kind) {
    if (len(get_signatures_of_type(source, kind)) != 0)
        return Core::find(union_target->types(), [&](Type* t) { return len(get_signatures_of_type(t, kind)) != 0; });
    return nullptr;
}

Type* find_most_overlappy_type(Type* source, Type* union_target) {
    Type* best_match{};
    if (!(source->flags_ & (TypeFlagsPrimitive | TypeFlagsInstantiablePrimitive))) {
        int matching_count = 0;
        for (auto target : union_target->types()) {
            if (!(target->flags_ & (TypeFlagsPrimitive | TypeFlagsInstantiablePrimitive))) {
                auto overlap = get_intersection_type(few<Type*>(get_index_type(source), get_index_type(target)));
                if (overlap->flags_ & TypeFlagsIndex) {
                    return target;
                } else if (is_unit_type(overlap) || (overlap->flags_ & TypeFlagsUnion)) {
                    int length = 1;
                    if (overlap->flags_ & TypeFlagsUnion) length = count_where(overlap->types(), is_unit_type);
                    if (length >= matching_count) {
                        best_match = target;
                        matching_count = length;
                    }
                }
            }
        }
    }
    return best_match;
}

Type* find_best_type_for_object_literal(Type* source, Type* union_target) {
    if ((source->object_flags_ & ObjectFlagsObjectLiteral)
        && some_type(union_target, [this](Type* a0) { return is_array_like_type(a0); })) {
        return Core::find(union_target->types(), [&](Type* t) { return !is_array_like_type(t); });
    }
    return nullptr;
}

bool should_report_unmatched_property_error(Type* source, Type* target) {
    auto type_call_signatures = get_signatures_of_structured_type(source, SignatureKindCall);
    auto type_construct_signatures = get_signatures_of_structured_type(source, SignatureKindConstruct);
    auto type_properties = get_properties_of_object_type(source);
    if ((len(type_call_signatures) != 0 || len(type_construct_signatures) != 0) && len(type_properties) == 0) {
        if (len(get_signatures_of_type(target, SignatureKindCall)) != 0 && len(type_call_signatures) != 0
            || len(get_signatures_of_type(target, SignatureKindConstruct)) != 0
                && len(type_construct_signatures) != 0) {
            return true;
        }
        return false;
    }
    return true;
}

PropertyFilter property_filter(Type* t) {
    t = get_reduced_apparent_type(t);
    if (!(t->flags_ & TypeFlagsObject) || !(t->object_flags_ & ObjectFlagsMembersResolved)
        || len(resolving_object_type_stack) != 0)
        return {};
    return {t->as_structured_type()->member_names(), true};
}

INLINE bool lacks(const PropertyFilter& f, Str name) {
    return f.usable && (!f.members || !(f.members->filter & SymbolMap::bit(name.hash32())))
        && !maybe_builtin_name(name);
}

SLOW void common_properties(const PropertyFilter& f, Slice<Symbol*> properties, List<Symbol*, 32>& common) {
    if (!f.usable || !builtin_names_ready && find_builtin_names()) return common.push_all(properties);
    auto own = f.members ? f.members->filter : 0;
    auto builtin = builtin_names;
    for (auto prop : properties)
        if (auto h = prop->name_hash(); (own >> SymbolMap::place(h) | builtin[h >> 6 & 3] >> (h & 63)) & 1)
            common.push(prop);
}

INLINE Symbol* get_unmatched_property(Type* source, Type* target, bool require_optional_properties,
                                      bool match_discriminant_properties) {
    return get_unmatched_properties_worker(source, target, require_optional_properties, match_discriminant_properties,
                                           nullptr, nullptr);
}

Slice<Symbol*> get_unmatched_properties(Type* source, Type* target, bool require_optional_properties,
                                        bool match_discriminant_properties) {
    Slice<Symbol*>& props = *create<Slice<Symbol*>>();
    get_unmatched_properties_worker(source, target, require_optional_properties, match_discriminant_properties, &props,
                                    nullptr);
    return props;
}

Symbol* get_unmatched_properties_worker(Type* source, Type* target, bool require_optional_properties,
                                        bool match_discriminant_properties, Slice<Symbol*>* props_out,
                                        MatchedProperties* matched) {
    auto filter = property_filter(source);
    auto properties = get_layout_properties_of_type(target);
    for (auto target_prop : require_optional_properties ? properties : without_optional(properties)) {
        if ((require_optional_properties
             || !(target_prop->flags() & SymbolFlagsOptional) && !(target_prop->check_flags() & CheckFlagsPartial))
            && !is_static_private_identifier_property(target_prop)) {
            auto source_prop =
                lacks(filter, target_prop->name()) ? nullptr : get_property_of_type(source, target_prop->name());
            if (matched && source_prop) matched->push({target_prop->name().p, source_prop});
            if (!source_prop || match_discriminant_properties)
                if (auto found = get_property_of_type(target, target_prop->name()); found || !props_out)
                    target_prop = found;
            if (!source_prop) {
                if (!props_out) return target_prop;
                (*props_out).push(target_prop);
            } else if (match_discriminant_properties) {
                if (auto target_type = get_type_of_symbol(target_prop); target_type->flags_ & TypeFlagsUnit) {
                    auto source_type = get_type_of_symbol(source_prop);
                    if (!((source_type->flags_ & TypeFlagsAny)
                          || get_regular_type_of_literal_type(source_type)
                              == get_regular_type_of_literal_type(target_type))) {
                        if (!props_out) return target_prop;
                        (*props_out).push(target_prop);
                    }
                }
            }
        }
    }
    return nullptr;
}

Type* find_matching_discriminant_type(Type* source, Type* target, Func<Ternary(Type*, Type*)> is_related_to) {
    if ((target->flags_ & TypeFlagsUnion) && (source->flags_ & (TypeFlagsIntersection | TypeFlagsObject))) {
        if (auto match = get_matching_union_constituent_for_type(target, source); match) return match;
        if (auto discriminant_properties = find_discriminant_properties(get_properties_of_type(source), target);
            len(discriminant_properties) != 0) {
            auto discriminator = build<TypeDiscriminator>([&](TypeDiscriminator& o_) {
                o_.c = this;
                o_.props = discriminant_properties;
                o_.is_related_to = is_related_to;
            });
            if (auto discriminated = discriminate_type_by_discriminable_items(target, discriminator);
                discriminated != target)
                return discriminated;
        }
    }
    return nullptr;
}

Slice<Symbol*> find_discriminant_properties(Slice<Symbol*> source_properties, Type* target) {
    Slice<Symbol*> result{};
    for (auto source_property : source_properties)
        if (is_discriminant_property(target, source_property->name())) result.push(source_property);
    return result;
}

bool is_discriminant_property(Type* t, Str name) {
    if (t && (t->flags_ & TypeFlagsUnion)) {
        auto prop = get_union_or_intersection_property(t, name, false);
        if (prop && (prop->check_flags() & CheckFlagsSyntheticProperty)) {
            if (!(prop->check_flags() & CheckFlagsIsDiscriminantComputed)) {
                Unfinished mark(this);
                prop->set_check_flags(prop->check_flags() | CheckFlagsIsDiscriminantComputed);
                if ((prop->check_flags() & CheckFlagsNonUniformAndLiteral) == CheckFlagsNonUniformAndLiteral
                    && !is_generic_type(get_type_of_symbol(prop))) {
                    prop->set_check_flags(prop->check_flags() | CheckFlagsIsDiscriminant);
                }
            }
            return (prop->check_flags() & CheckFlagsIsDiscriminant) != CheckFlags(0);
        }
    }
    return false;
}

Type* get_matching_union_constituent_for_type(Type* union_type, Type* t) {
    auto key_property_name = get_key_property_name(union_type);
    if (key_property_name == "") return nullptr;
    auto prop_type = get_type_of_property_of_type(t, key_property_name);
    if (!prop_type) return nullptr;
    return get_constituent_type_for_key_type(union_type, prop_type);
}

Str get_key_property_name(Type* t) {
    auto u = t->as_union_type();
    if (u->key_property_name == "")
        tie(u->key_property_name, u->constituent_map) = compute_key_property_name_and_map(t);
    if (u->key_property_name == internal_symbol_name_missing) return "";
    return u->key_property_name;
}

Type* get_constituent_type_for_key_type(Type* t, Type* key_type) {
    auto result = t->as_union_type()->constituent_map[get_regular_type_of_literal_type(key_type)];
    if (result != unknown_type) return result;
    return nullptr;
}

Tup2<Str, HashMap<Type*, Type*>> compute_key_property_name_and_map(Type* t) {
    auto types = t->types();
    if (len(types) < 10 || (t->object_flags_ & ObjectFlagsPrimitiveUnion)
        || count_where(types, is_object_or_instantiable_non_primitive) < 10) {
        return {internal_symbol_name_missing, nullptr};
    }
    auto key_property_name = get_key_property_candidate_name(types);
    if (key_property_name == "") return {internal_symbol_name_missing, nullptr};
    auto map_by_key_property = map_types_by_key_property(types, key_property_name);
    if (map_by_key_property == nullptr) return {internal_symbol_name_missing, nullptr};
    return {key_property_name, map_by_key_property};
}

Str get_key_property_candidate_name(Slice<Type*> types) {
    for (auto t : types) {
        if (t->flags_ & (TypeFlagsObject | TypeFlagsInstantiableNonPrimitive)) {
            for (auto p : get_properties_of_type(t))
                if (is_unit_type(get_type_of_symbol(p))) return p->name();
        }
    }
    return "";
}

HashMap<Type*, Type*> map_types_by_key_property(Slice<Type*> types, Str key_property_name) {
    auto types_by_key = make_map<Type*, Type*>();
    Release types_by_key_room(types_by_key);
    int count = 0;
    for (auto t : types) {
        if (t->flags_ & ((TypeFlagsObject | TypeFlagsIntersection) | TypeFlagsInstantiableNonPrimitive)) {
            auto discriminant = get_type_of_property_of_type(t, key_property_name);
            if (!discriminant || !is_literal_type(discriminant)) return nullptr;
            bool duplicate = false;
            for (auto d : discriminant->distributed()) {
                auto key = get_regular_type_of_literal_type(d);
                if (auto existing = types_by_key[key]; !existing) {
                    types_by_key.set(key, t);
                } else if (existing != unknown_type) {
                    types_by_key.set(key, unknown_type);
                    duplicate = true;
                }
            }
            if (!duplicate) count++;
        }
    }
    if (count >= 10 && count * 2 >= len(types)) return std::exchange(types_by_key, nullptr);
    return nullptr;
}

Type* discriminate_type_by_discriminable_items(Type* target, Discriminator* discriminator) {
    auto types = target->types();
    List<int, 64> left, matching;
    for (auto [i, t] : enumerate(types))
        if (!(t->flags_ & TypeFlagsPrimitive) && !(get_reduced_type(t)->flags_ & TypeFlagsNever)) left.push(i);
    for (int n = 0, count = discriminator->len_(); n < count; ++n) {
        bool matched = false;
        matching.n = 0;
        for (int i : left) {
            auto target_type = get_type_of_property_or_index_signature_of_type(types[i], discriminator->name(n));
            bool matches = target_type && discriminator->matches(n, target_type);
            matched |= matches;
            if (!target_type || matches) matching.push(i);
        }
        if (matched && matching.n < left.n) {
            left.n = 0;
            for (int i : matching) left.push(i);
        }
    }
    if (left.n < len(types)) {
        Slice<Type*> filtered_types{};
        for (int i : left) filtered_types.push(types[i]);
        auto filtered = get_union_type_ex(filtered_types, UnionReductionNone, nullptr, nullptr);
        if (!(filtered->flags_ & TypeFlagsNever)) return filtered;
    }
    return target;
}

Type* filter_primitives_if_contains_non_primitive(Type* union_type) {
    if (maybe_type_of_kind(union_type, TypeFlagsNonPrimitive)) {
        auto result = filter_type(union_type, is_non_primitive_type);
        if (!(result->flags_ & TypeFlagsNever)) return result;
    }
    return union_type;
}

Tup2<Str, Str> get_type_names_for_error_display(Type* left, Type* right) {
    auto display = [&](Type* t) {
        return type_to_string(
            t, symbol_value_declaration_is_context_sensitive(t->symbol_) ? t->symbol_->value_declaration() : nullptr);
    };
    auto left_str = display(left), right_str = display(right);
    if (left_str == right_str) {
        left_str = get_type_name_for_error_display(left);
        right_str = get_type_name_for_error_display(right);
    }
    return {left_str, right_str};
}

Str get_type_name_for_error_display(Type* t) {
    return type_to_string_ex(t, nullptr, Nodebuilder::FlagsUseFullyQualifiedType);
}

bool symbol_value_declaration_is_context_sensitive(Symbol* symbol) {
    return symbol && symbol->value_declaration() && Ast::is_expression(symbol->value_declaration())
        && !is_context_sensitive(symbol->value_declaration());
}

bool type_could_have_top_level_singleton_types(Type* t) {
    if (t->flags_ & TypeFlagsBoolean) return false;
    if (t->flags_ & TypeFlagsUnionOrIntersection)
        return Core::some(t->types(), [this](Type* a0) { return type_could_have_top_level_singleton_types(a0); });
    if (t->flags_ & TypeFlagsInstantiable) {
        auto constraint = get_constraint_of_type(t);
        if (constraint && constraint != t) return type_could_have_top_level_singleton_types(constraint);
    }
    return is_unit_type(t) || (t->flags_ & TypeFlagsTemplateLiteral) || (t->flags_ & TypeFlagsStringMapping);
}

Slice<VarianceFlags> get_variances(Type* t) {
    if (t == global_array_type || t == global_readonly_array_type || (t->object_flags_ & ObjectFlagsTuple))
        return array_variances;
    return get_variances_worker(t->symbol_, t->as_interface_type()->type_parameters());
}

Slice<VarianceFlags> get_alias_variances(Symbol* symbol) {
    return get_variances_worker(symbol, type_alias_links.get(symbol)->type_parameters);
}

Slice<VarianceFlags> get_variances_worker(Symbol* symbol, Slice<Type*> type_parameters) {
    auto links = variance_links.get(symbol);
    if (links->variances == nullptr) {
        Unfinished mark(this);
        if (auto stack_index = get_variance_stack_index(symbol); stack_index < 0) {
            auto shared = get_shared_variances(symbol);
            if (auto known = shared->get(variance_claims == 0); len(known) && len(known) == len(type_parameters))
                return links->variances = known;
            ++variance_claims;
            auto save_resolution_start = resolution_start;
            if (len(variance_stack) == 0) resolution_start = len(type_resolutions);
            variance_stack.push(VarianceStackEntry{.symbol = symbol, .type_parameters = type_parameters});
            auto variances = make_slice<VarianceFlags>(len(type_parameters));
            for (auto [i, tp] : enumerate(type_parameters)) {
                auto modifiers = get_type_parameter_modifiers(tp);
                VarianceFlags variance{};
                if (modifiers & ModifierFlagsOut) {
                    variance = modifiers & ModifierFlagsIn ? VarianceFlagsInvariant : VarianceFlagsCovariant;
                } else if (modifiers & ModifierFlagsIn) {
                    variance = VarianceFlagsContravariant;
                } else {
                    auto save_reliability_flags = reliability_flags;
                    reliability_flags = RelationComparisonResult(0);
                    auto type_with_super = create_marker_type(symbol, tp, marker_super_type);
                    auto type_with_sub = create_marker_type(symbol, tp, marker_sub_type);
                    variance = (is_type_assignable_to(type_with_sub, type_with_super) ? VarianceFlagsCovariant
                                                                                      : VarianceFlags(0))
                        | (is_type_assignable_to(type_with_super, type_with_sub) ? VarianceFlagsContravariant
                                                                                 : VarianceFlags(0));
                    if (variance == VarianceFlagsBivariant
                        && is_type_assignable_to(create_marker_type(symbol, tp, marker_other_type), type_with_super))
                        variance = VarianceFlagsIndependent;
                    if (reliability_flags & RelationComparisonResultReportsUnmeasurable)
                        variance |= VarianceFlagsUnmeasurable;
                    if (reliability_flags & RelationComparisonResultReportsUnreliable)
                        variance |= VarianceFlagsUnreliable;
                    reliability_flags = save_reliability_flags;
                }
                if (len(links->variances) != 0) break;
                variances[i] = variance;
            }
            if (len(links->variances) == 0) links->variances = variances;
            shared->set(links->variances);
            --variance_claims;
            variance_stack.pop();
            if (len(variance_stack) == 0) resolution_start = save_resolution_start;
        } else {
            auto min_index = stack_index;
            for (auto i = stack_index + 1; i < len(variance_stack); ++i)
                if (compare_symbols(variance_stack[i].symbol, variance_stack[min_index].symbol) < 0) min_index = i;
            if (min_index > stack_index) {
                auto save_variance_stack = variance_stack;
                variance_stack = nullptr;
                get_variances_worker(save_variance_stack[min_index].symbol,
                                     save_variance_stack[min_index].type_parameters);
                variance_stack = save_variance_stack;
            }
            if (len(links->variances) == 0) links->variances = slice_of<VarianceFlags>();
        }
    }
    return links->variances;
}

SharedVariances* get_shared_variances(Symbol* symbol) {
    if (is_alone) return create<SharedVariances>();
    auto declaration = symbol->declarations()[0];
    if (auto [shared, ok] = program->variances.load(declaration); ok) return shared;
    return program->variances.load_or_store(declaration, create<SharedVariances>()).a;
}

int get_variance_stack_index(Symbol* symbol) {
    for (auto [i, entry] : enumerate(variance_stack))
        if (entry.symbol == symbol) return i;
    return -1;
}

Type* create_marker_type(Symbol* symbol, Type* source, Type* target) {
    auto mapper = new_simple_type_mapper(source, target);
    auto t = get_declared_type_of_symbol(symbol);
    if (is_error_type(t)) return t;
    Type* result{};
    if (symbol->flags() & SymbolFlagsTypeAlias)
        result = get_type_alias_instantiation(
            symbol, instantiate_types(type_alias_links.get(symbol)->type_parameters, mapper), nullptr);
    else result = create_type_reference(t, instantiate_types(t->as_interface_type()->type_parameters(), mapper));
    marker_types.add(result);
    return result;
}

bool is_marker_type(Type* t) { return marker_types.has(t); }

ModifierFlags get_type_parameter_modifiers(Type* tp) {
    ModifierFlags flags{};
    if (tp->symbol_)
        for (auto d : tp->symbol_->declarations()) flags |= d->modifier_flags();
    return flags & ((ModifierFlagsIn | ModifierFlagsOut) | ModifierFlagsConst);
}

bool has_covariant_void_argument(Slice<Type*> type_arguments, Slice<VarianceFlags> variances) {
    for (auto [i, v] : enumerate(variances))
        if ((v & VarianceFlagsVarianceMask) == VarianceFlagsCovariant && (type_arguments[i]->flags_ & TypeFlagsVoid))
            return true;
    return false;
}

bool is_signature_assignable_to(Signature* source, Signature* target, bool ignore_return_types) {
    return compare_signatures_related(
               source, target, ignore_return_types ? SignatureCheckModeIgnoreReturnTypes : SignatureCheckModeNone,
               false, nullptr, compare_types_assignable, nullptr)
        != TernaryFalse;
}

Signature* get_callback_signature(Type* t) {
    if (t->flags_ & TypeFlagsObject) return get_single_call_signature(t);
    if (!(t->flags_ & TypeFlagsUnion)) return nullptr;
    int objects = 0;
    for (auto member : t->types()) objects += (member->flags_ & TypeFlagsObject) != 0;
    return objects == 1 ? get_single_call_signature(get_non_nullable_type(t)) : nullptr;
}

Ternary compare_signatures_related(Signature* source, Signature* target, SignatureCheckMode check_mode,
                                   bool report_errors, ErrorReporter error_reporter, TypeComparer compare_types,
                                   TypeMapper* report_unreliable_markers) {
    if (source == target) return TernaryTrue;
    if (!((check_mode & SignatureCheckModeStrictTopSignature) && is_top_signature(source)) && is_top_signature(target))
        return TernaryTrue;
    if ((check_mode & SignatureCheckModeStrictTopSignature) && is_top_signature(source) && !is_top_signature(target))
        return TernaryFalse;
    auto target_count = get_parameter_count(target);
    bool source_has_more_parameters{};
    if (!has_effective_rest_parameter(target)) {
        if (check_mode & SignatureCheckModeStrictArity)
            source_has_more_parameters =
                has_effective_rest_parameter(source) || get_parameter_count(source) > target_count;
        else source_has_more_parameters = get_min_argument_count(source) > target_count;
    }
    if (source_has_more_parameters) {
        if (report_errors && !(check_mode & SignatureCheckModeStrictArity)) {
            error_reporter(Target_signature_provides_too_few_arguments_Expected_0_or_more_but_got_1,
                           Args(get_min_argument_count(source), target_count));
        }
        return TernaryFalse;
    }
    if (len(source->type_parameters()) != 0 && !Core::same(source->type_parameters(), target->type_parameters()))
        source = instantiate_signature_in_context_of(source, target, nullptr, compare_types);
    auto source_count = get_parameter_count(source);
    auto source_rest_type = get_non_array_rest_type(source);
    auto target_rest_type = get_non_array_rest_type(target);
    if (source_rest_type || target_rest_type)
        instantiate_type(source_rest_type != nullptr ? source_rest_type : target_rest_type, report_unreliable_markers);
    Ast::Kind kind = target->declaration_ ? target->declaration_->kind : KindUnknown;
    auto strict_variance = !(check_mode & SignatureCheckModeCallback) && strict_function_types
        && kind != KindMethodDeclaration && kind != KindMethodSignature && kind != KindConstructor;
    Ternary result = TernaryTrue;
    if (auto source_this_type = get_this_type_of_signature(source); source_this_type && source_this_type != void_type) {
        if (auto target_this_type = get_this_type_of_signature(target)) {
            Ternary related{};
            if (!strict_variance) related = compare_types(source_this_type, target_this_type, false);
            if (related == TernaryFalse) related = compare_types(target_this_type, source_this_type, report_errors);
            if (related == TernaryFalse) {
                if (report_errors) error_reporter(The_this_types_of_each_signature_are_incompatible, nullptr);
                return TernaryFalse;
            }
            result &= related;
        }
    }
    int param_count = source_rest_type || target_rest_type ? min<int>(source_count, target_count)
                                                           : max<int>(source_count, target_count);
    int rest_index = source_rest_type || target_rest_type ? param_count - 1 : -1;
    for (int i = 0; i < param_count; ++i) {
        Type* source_type =
            i == rest_index ? get_rest_or_any_type_at_position(source, i) : try_get_type_at_position(source, i);
        Type* target_type =
            i == rest_index ? get_rest_or_any_type_at_position(target, i) : try_get_type_at_position(target, i);
        if (source_type && target_type
            && (source_type != target_type || (check_mode & SignatureCheckModeStrictArity))) {
            Signature* source_sig{};
            Signature* target_sig{};
            if (!(check_mode & SignatureCheckModeCallback) && !is_instantiated_generic_parameter(source, i))
                source_sig = get_callback_signature(source_type);
            if (source_sig && !(check_mode & SignatureCheckModeCallback)
                && !is_instantiated_generic_parameter(target, i))
                target_sig = get_callback_signature(target_type);
            auto callbacks = source_sig && target_sig && !get_type_predicate_of_signature(source_sig)
                && !get_type_predicate_of_signature(target_sig)
                && get_type_facts(source_type, TypeFactsIsUndefinedOrNull)
                    == get_type_facts(target_type, TypeFactsIsUndefinedOrNull);
            Ternary related{};
            if (callbacks) {
                related = compare_signatures_related(
                    target_sig, source_sig,
                    (check_mode & SignatureCheckModeStrictArity)
                        | (strict_variance ? SignatureCheckModeStrictCallback : SignatureCheckModeBivariantCallback),
                    report_errors, error_reporter, compare_types, report_unreliable_markers);
            } else {
                if (!(check_mode & SignatureCheckModeCallback) && !strict_variance)
                    related = compare_types(source_type, target_type, false);
                if (related == TernaryFalse) related = compare_types(target_type, source_type, report_errors);
            }
            if (related != TernaryFalse && (check_mode & SignatureCheckModeStrictArity)
                && i >= get_min_argument_count(source) && i < get_min_argument_count(target)
                && compare_types(source_type, target_type, false) != TernaryFalse) {
                related = TernaryFalse;
            }
            if (related == TernaryFalse) {
                if (report_errors) {
                    error_reporter(
                        Types_of_parameters_0_and_1_are_incompatible,
                        Args{get_parameter_name_at_position(source, i), get_parameter_name_at_position(target, i)});
                }
                return TernaryFalse;
            }
            result &= related;
        }
    }
    if (!(check_mode & SignatureCheckModeIgnoreReturnTypes)) {
        auto target_return_type = get_non_circular_return_type_of_signature(target);
        if (target_return_type == void_type || target_return_type == any_type) return result;
        auto source_return_type = get_non_circular_return_type_of_signature(source);
        if (auto target_type_predicate = get_type_predicate_of_signature(target)) {
            if (auto source_type_predicate = get_type_predicate_of_signature(source)) {
                result &= compare_type_predicate_related_to(source_type_predicate, target_type_predicate, report_errors,
                                                            error_reporter, compare_types);
            } else if (target_type_predicate->kind == TypePredicateKindIdentifier
                       || target_type_predicate->kind == TypePredicateKindThis) {
                if (report_errors)
                    error_reporter(Signature_0_must_be_a_type_predicate, Args(signature_to_string(source)));
                return TernaryFalse;
            }
        } else {
            Ternary related{};
            if (check_mode & SignatureCheckModeBivariantCallback)
                related = compare_types(target_return_type, source_return_type, false);
            if (related == TernaryFalse) related = compare_types(source_return_type, target_return_type, report_errors);
            result &= related;
            if (result == TernaryFalse && report_errors) {
                Message* message{};
                if (len(source->parameters) == 0 && len(target->parameters) == 0) {
                    message = (source->flags & SignatureFlagsConstruct) != SignatureFlags(0)
                        ? Construct_signatures_with_no_arguments_have_incompatible_return_types_0_and_1
                        : Call_signatures_with_no_arguments_have_incompatible_return_types_0_and_1;
                } else {
                    message = (source->flags & SignatureFlagsConstruct) != SignatureFlags(0)
                        ? Construct_signature_return_types_0_and_1_are_incompatible
                        : Call_signature_return_types_0_and_1_are_incompatible;
                }
                error_reporter(message, Args{type_to_string(source_return_type), type_to_string(target_return_type)});
            }
        }
    }
    return result;
}

Ternary compare_type_predicate_related_to(TypePredicate* source, TypePredicate* target, bool report_errors,
                                          ErrorReporter error_reporter, TypeComparer compare_types) {
    auto related = TernaryFalse;
    if (source->kind != target->kind) {
        if (report_errors)
            error_reporter(A_this_based_type_guard_is_not_compatible_with_a_parameter_based_type_guard, nullptr);
    } else if ((source->kind == TypePredicateKindIdentifier || source->kind == TypePredicateKindAssertsIdentifier)
               && source->parameter_index != target->parameter_index) {
        if (report_errors)
            error_reporter(Parameter_0_is_not_in_the_same_position_as_parameter_1,
                           Args(source->parameter_name, target->parameter_name));
    } else if (source->t == target->t) {
        related = TernaryTrue;
    } else if (source->t && target->t) {
        related = compare_types(source->t, target->t, report_errors);
    }
    if (related == TernaryFalse && report_errors)
        error_reporter(Type_predicate_0_is_not_assignable_to_1,
                       Args{type_predicate_to_string(source), type_predicate_to_string(target)});
    return related;
}

bool is_top_signature(Signature* s) {
    if (len(s->type_parameters()) == 0
        && (!s->this_parameter() || is_type_any(get_type_of_parameter(s->this_parameter()))) && len(s->parameters) == 1
        && signature_has_rest_parameter(s)) {
        auto param_type = get_type_of_parameter(s->parameters[0]);
        Type* rest_type = is_array_type(param_type) ? get_type_arguments(param_type)[0].get() : param_type;
        return (rest_type->flags_ & (TypeFlagsAny | TypeFlagsNever))
            && (get_return_type_of_signature(s)->flags_ & TypeFlagsAnyOrUnknown);
    }
    return false;
}

INLINE int get_parameter_count(Signature* signature) {
    auto length = len(signature->parameters);
    if (signature_has_rest_parameter(signature)) {
        if (auto rest_type = get_type_of_symbol(signature->parameters[length - 1]); is_tuple_type(rest_type)) {
            return length + rest_type->target_tuple_type()->fixed_length
                - ((rest_type->target_tuple_type()->combined_flags & ElementFlagsVariable) != ElementFlags(0) ? 0 : 1);
        }
    }
    return length;
}

int get_min_argument_count(Signature* signature) {
    return get_min_argument_count_ex(signature, MinArgumentCountFlagsNone);
}

int get_min_argument_count_ex(Signature* signature, MinArgumentCountFlags flags) {
    auto strong_arity_for_untyped_js = flags & MinArgumentCountFlagsStrongArityForUntypedJS;
    auto void_is_non_optional = flags & MinArgumentCountFlagsVoidIsNonOptional;
    if (void_is_non_optional != MinArgumentCountFlags(0) || signature->resolved_min_argument_count == -1) {
        int min_argument_count = -1;
        if (signature_has_rest_parameter(signature)) {
            auto rest_type = get_type_of_symbol(signature->parameters[len(signature->parameters) - 1]);
            if (is_tuple_type(rest_type)) {
                auto first_optional_index = find_index<TupleElementInfo>(
                    rest_type->target_tuple_type()->element_infos,
                    [&](TupleElementInfo info) { return (info.flags & ElementFlagsRequired) == ElementFlags(0); });
                auto required_count = first_optional_index;
                if (first_optional_index < 0) required_count = rest_type->target_tuple_type()->fixed_length;
                if (required_count > 0) min_argument_count = len(signature->parameters) - 1 + required_count;
            }
        }
        if (min_argument_count == -1) {
            if (strong_arity_for_untyped_js == MinArgumentCountFlags(0)
                && (signature->flags & SignatureFlagsIsUntypedSignatureInJSFile))
                return 0;
            min_argument_count = int(signature->min_argument_count);
        }
        if (void_is_non_optional != MinArgumentCountFlags(0)) return min_argument_count;
        for (auto i = min_argument_count - 1; i >= 0; --i) {
            auto t = get_type_at_position(signature, i);
            if (!some_type(t, [&](Type* t) { return (t->flags_ & TypeFlagsVoid) != TypeFlags(0); })) break;
            min_argument_count = i;
        }
        signature->resolved_min_argument_count = i32(min_argument_count);
    }
    return int(signature->resolved_min_argument_count);
}

INLINE bool has_effective_rest_parameter(Signature* signature) {
    if (signature_has_rest_parameter(signature)) {
        auto rest_type = get_type_of_symbol(signature->parameters[len(signature->parameters) - 1]);
        return !is_tuple_type(rest_type) || (rest_type->target_tuple_type()->combined_flags & ElementFlagsVariable);
    }
    return false;
}

Type* get_type_at_position(Signature* signature, int pos) {
    return or_else(try_get_type_at_position(signature, pos), any_type);
}

Type* try_get_type_at_position(Signature* signature, int pos) {
    auto param_count = len(signature->parameters) - (signature_has_rest_parameter(signature) ? 1 : 0);
    if (pos < param_count) return get_type_of_parameter(signature->parameters[pos]);
    if (signature_has_rest_parameter(signature)) {
        auto rest_type = get_type_of_symbol(signature->parameters[param_count]);
        auto index = pos - param_count;
        if (!is_tuple_type(rest_type) || (rest_type->target_tuple_type()->combined_flags & ElementFlagsVariable)
            || index < rest_type->target_tuple_type()->fixed_length) {
            return get_indexed_access_type(rest_type, get_number_literal_type(JsNum::Number(index)));
        }
    }
    return nullptr;
}

Type* get_rest_or_any_type_at_position(Signature* source, int pos) {
    auto rest_type = get_rest_type_at_position(source, pos, false);
    if (rest_type) {
        if (auto element_type = get_element_type_of_array_type(rest_type); element_type && is_type_any(element_type))
            return any_type;
    }
    return rest_type;
}

Type* get_rest_type_at_position(Signature* source, int pos, bool readonly) {
    auto parameter_count = get_parameter_count(source);
    auto min_argument_count = get_min_argument_count(source);
    auto rest_type = get_effective_rest_type(source);
    if (rest_type && pos >= parameter_count - 1) {
        if (pos == parameter_count - 1) return rest_type;
        return create_array_type(get_indexed_access_type(rest_type, number_type));
    }
    auto length = parameter_count - pos;
    if (length <= 0) return create_tuple_type_ex(nullptr, nullptr, readonly);
    auto types = make_slice<Type*>(length);
    auto infos = make_slice<TupleElementInfo>(length);
    for (int i = 0; i < len(types); ++i) {
        ElementFlags flags{};
        if (!rest_type || i < len(types) - 1) {
            types[i] = get_type_at_position(source, i + pos);
            flags = i + pos < min_argument_count ? ElementFlagsRequired : ElementFlagsOptional;
        } else {
            types[i] = rest_type;
            flags = ElementFlagsVariadic;
        }
        infos[i] = TupleElementInfo{.flags = flags,
                                    .labeled_declaration = get_nameable_declaration_at_position(source, i + pos)};
    }
    return create_tuple_type_ex(types, infos, readonly);
}

Node* get_nameable_declaration_at_position(Signature* signature, int pos) {
    auto param_count = len(signature->parameters) - (signature_has_rest_parameter(signature) ? 1 : 0);
    if (pos < param_count) {
        auto decl = signature->parameters[pos]->value_declaration();
        return decl && is_valid_declaration_for_tuple_label(decl) ? decl : nullptr;
    }
    if (signature_has_rest_parameter(signature)) {
        auto rest_parameter = signature->parameters[param_count];
        if (auto rest_type = get_type_of_symbol(rest_parameter); is_tuple_type(rest_type)) {
            auto element_infos = rest_type->target_tuple_type()->element_infos;
            auto index = pos - param_count;
            return index < len(element_infos) ? +element_infos[index].labeled_declaration : nullptr;
        }
        if (rest_parameter->value_declaration()
            && is_valid_declaration_for_tuple_label(rest_parameter->value_declaration()))
            return rest_parameter->value_declaration();
    }
    return nullptr;
}

bool is_valid_declaration_for_tuple_label(Node* d) {
    return is_named_tuple_member(d) || is_parameter_declaration(d) && d->name() && is_identifier(d->name());
}

Type* get_non_array_rest_type(Signature* signature) {
    auto rest_type = get_effective_rest_type(signature);
    return rest_type && !is_array_type(rest_type) && !is_type_any(rest_type) ? rest_type : nullptr;
}

Type* get_effective_rest_type(Signature* signature) {
    if (signature_has_rest_parameter(signature)) {
        auto rest_type = get_type_of_symbol(signature->parameters[len(signature->parameters) - 1]);
        if (!is_tuple_type(rest_type)) return is_type_any(rest_type) ? any_array_type.get() : rest_type;
        if (rest_type->target_tuple_type()->combined_flags & ElementFlagsVariable)
            return slice_tuple_type(rest_type, rest_type->target_tuple_type()->fixed_length, 0);
    }
    return nullptr;
}

Type* slice_tuple_type(Type* t, int index, int end_skip_count) {
    auto target = t->target_tuple_type();
    auto end_index = get_type_reference_arity(t) - max<int>(end_skip_count, 0);
    if (index > target->fixed_length) {
        if (auto rest_array_type = get_rest_array_type_of_tuple_type(t); rest_array_type) return rest_array_type;
        return create_tuple_type(nullptr);
    }
    if (index >= end_index) return create_tuple_type(nullptr);
    return create_tuple_type_ex(get_type_arguments(t).sub(index, end_index),
                                target->element_infos.sub(index, end_index), false);
}

Type* get_known_keys_of_tuple_type(Type* t) {
    auto fixed_length = t->target_tuple_type()->fixed_length;
    auto keys = make_slice<Type*>(fixed_length + 1);
    for (int i = 0; i < fixed_length; ++i) keys[i] = get_string_literal_type(Strconv::itoa(i));
    keys[fixed_length] =
        get_index_type(t->target_tuple_type()->readonly ? global_readonly_array_type : global_array_type);
    return get_union_type(keys);
}

Type* get_rest_array_type_of_tuple_type(Type* t) {
    auto rest_type = get_rest_type_of_tuple_type(t);
    return rest_type ? create_array_type(rest_type) : nullptr;
}

Type* get_this_type_of_signature(Signature* signature) {
    return signature->this_parameter() ? get_type_of_symbol(signature->this_parameter()) : nullptr;
}

bool is_instantiated_generic_parameter(Signature* signature, int pos) {
    if (!signature->target) return false;
    auto t = try_get_type_at_position(signature->target, pos);
    return t && is_generic_type(t);
}

Str get_parameter_name_at_position(Signature* signature, int pos) {
    auto param_count = len(signature->parameters) - (signature_has_rest_parameter(signature) ? 1 : 0);
    if (pos < param_count) return signature->parameters[pos]->name();
    auto rest_parameter = signature->parameters[param_count];
    if (auto rest_type = get_type_of_symbol(rest_parameter); is_tuple_type(rest_type)) {
        auto index = pos - param_count;
        return get_tuple_element_label(rest_type->target_tuple_type()->element_infos[index], rest_parameter, index);
    }
    return rest_parameter->name();
}

Str get_tuple_element_label(TupleElementInfo element_info, Symbol* rest_symbol, int index) {
    if (element_info.labeled_declaration) return element_info.labeled_declaration->name()->text();
    if (rest_symbol && rest_symbol->value_declaration() && is_parameter_declaration(rest_symbol->value_declaration()))
        return get_tuple_element_label_from_binding_element(rest_symbol->value_declaration(), index,
                                                            element_info.flags);
    Str root_name = rest_symbol ? rest_symbol->name() : "arg";
    return root_name + "_" + Strconv::itoa(index);
}

Str get_tuple_element_label_from_binding_element(Node* node, int index, ElementFlags element_flags) {
    if (node->name()) {
        switch (node->name()->kind) {
            case KindIdentifier: {
                auto name = node->name()->text();
                if (has_dot_dot_dot_token(node)) {
                    if (element_flags & ElementFlagsVariable) return name;
                    return name + "_" + Strconv::itoa(index);
                }
                if (element_flags & ElementFlagsFixed) return name;
                return name + "_n";
            }
            case KindArrayBindingPattern: {
                if (has_dot_dot_dot_token(node)) {
                    auto elements = node->name()->elements();
                    auto last_element = last_or_nil(elements);
                    auto last_element_is_binding_element_rest =
                        last_element && is_binding_element(last_element) && has_dot_dot_dot_token(last_element);
                    auto element_count = len(elements) - (last_element_is_binding_element_rest ? 1 : 0);
                    if (index < element_count) {
                        auto element = elements[index];
                        if (is_binding_element(element))
                            return get_tuple_element_label_from_binding_element(element, index, element_flags);
                    } else if (last_element_is_binding_element_rest) {
                        return get_tuple_element_label_from_binding_element(last_element, index - element_count,
                                                                            element_flags);
                    }
                }
                break;
            }
        }
    }
    return Str("arg_") + Strconv::itoa(index);
}

TypePredicate* get_type_predicate_of_signature(Signature* sig) {
    if (!sig->get_resolved_type_predicate(this)) {
        if (sig->target) {
            auto target_type_predicate = get_type_predicate_of_signature(sig->target);
            if (target_type_predicate)
                sig->set_resolved_type_predicate(this, instantiate_type_predicate(target_type_predicate, sig->mapper));
        } else if (sig->get_composite()) {
            sig->set_resolved_type_predicate(this,
                                             get_union_or_intersection_type_predicate(sig->get_composite()->signatures,
                                                                                      sig->get_composite()->is_union));
        } else if (sig->declaration_) {
            if (auto type_node = sig->declaration_->type()) {
                if (is_type_predicate_node(type_node))
                    sig->set_resolved_type_predicate(this,
                                                     create_type_predicate_from_type_predicate_node(type_node, sig));
            } else if (is_function_like_declaration(sig->declaration_)
                       && (!sig->resolved_return_type || (sig->resolved_return_type->flags_ & TypeFlagsBoolean))
                       && get_parameter_count(sig) > 0) {
                Unfinished mark(this);
                sig->set_resolved_type_predicate(this, no_type_predicate);
                sig->set_resolved_type_predicate(this, get_type_predicate_from_body(sig->declaration_));
            }
        }
        if (!sig->get_resolved_type_predicate(this)) sig->set_resolved_type_predicate(this, no_type_predicate);
    }
    auto predicate = sig->get_resolved_type_predicate(this);
    if (predicate == no_type_predicate) return nullptr;
    return predicate;
}

TypePredicate* get_union_or_intersection_type_predicate(Slice<Signature*> signatures, bool is_union) {
    TypePredicate* last{};
    Slice<Type*> types{};
    for (auto sig : signatures) {
        if (auto pred = get_type_predicate_of_signature(sig)) {
            if (pred->kind != TypePredicateKindThis && pred->kind != TypePredicateKindIdentifier
                || last && !type_predicate_kinds_match(last, pred))
                return nullptr;
            last = pred;
            types.push(pred->t);
        } else {
            Type* return_type = is_union ? get_return_type_of_signature(sig) : nullptr;
            if (return_type != false_type && return_type != regular_false_type) return nullptr;
        }
    }
    if (!last) return nullptr;
    auto composite_type = get_union_or_intersection_type(types, is_union, UnionReductionLiteral);
    return new_type_predicate(last->kind, last->parameter_name, last->parameter_index, composite_type);
}

bool type_predicate_kinds_match(TypePredicate* a, TypePredicate* b) {
    return a->kind == b->kind && a->parameter_index == b->parameter_index;
}

TypePredicate* create_type_predicate_from_type_predicate_node(Node* node, Signature* signature) {
    auto predicate_node = node->as_type_predicate_node();
    Type* t = predicate_node->type ? get_type_from_type_node(predicate_node->type) : nullptr;
    if (is_this_type_node(predicate_node->parameter_name)) {
        auto kind = predicate_node->asserts_modifier != nullptr ? TypePredicateKindAssertsThis : TypePredicateKindThis;
        return new_type_predicate(kind, "", 0, t);
    }
    auto kind =
        predicate_node->asserts_modifier != nullptr ? TypePredicateKindAssertsIdentifier : TypePredicateKindIdentifier;
    auto name = predicate_node->parameter_name->text();
    auto index = find_index<Symbol*>(signature->parameters, [&](Symbol* p) -> bool { return p->name() == name; });
    return new_type_predicate(kind, name, i32(index), t);
}

TypePredicate* instantiate_type_predicate(TypePredicate* predicate, TypeMapper* mapper) {
    auto t = instantiate_type(predicate->t, mapper);
    if (t == predicate->t) return predicate;
    return new_type_predicate(predicate->kind, predicate->parameter_name, predicate->parameter_index, t);
}

TypePredicate* new_type_predicate(TypePredicateKind kind, Str parameter_name, i32 parameter_index, Type* t) {
    return create(
        TypePredicate{.kind = kind, .parameter_index = parameter_index, .parameter_name = parameter_name, .t = t});
}

bool is_resolving_return_type_of_signature(Signature* signature) {
    if (signature->get_composite() && Core::some(signature->get_composite()->signatures, [this](Signature* a0) {
            return is_resolving_return_type_of_signature(a0);
        })) {
        return true;
    }
    return !signature->resolved_return_type
        && find_resolution_cycle_start_index(Any(signature), TypeSystemPropertyNameResolvedReturnType) >= 0;
}

Slice<Signature*> find_matching_signatures(Slice<Slice<Signature*>> signature_lists, Signature* signature,
                                           int list_index) {
    if (len(signature->type_parameters()) != 0) {
        if (list_index > 0) return nullptr;
        for (int i = 1; i < len(signature_lists); ++i)
            if (!find_matching_signature(signature_lists[i], signature, false, false, false)) return nullptr;
        return slice_of<Signature*>(signature);
    }
    Slice<Signature*> result{};
    for (int i = 0; i < len(signature_lists); ++i) {
        Signature* match{};
        if (i == list_index) {
            match = signature;
        } else {
            match = find_matching_signature(signature_lists[i], signature, false, false, true);
            if (!match) match = find_matching_signature(signature_lists[i], signature, true, false, true);
        }
        if (!match) return nullptr;
        result = append_if_unique(result, match);
    }
    return result;
}

Signature* find_matching_signature(Slice<Signature*> signature_list, Signature* signature, bool partial_match,
                                   bool ignore_this_types, bool ignore_return_types) {
    Func<Ternary(Type*, Type*)> compare_types = partial_match
        ? Func<Ternary(Type*, Type*)>(
              own([this](Type* a0, Type* a1) mutable -> Ternary { return compare_types_subtype_of(a0, a1); }))
        : own([this](Type* a0, Type* a1) mutable -> Ternary { return compare_types_identical(a0, a1); });
    for (auto s : signature_list)
        if (compare_signatures_identical(s, signature, partial_match, ignore_this_types, ignore_return_types,
                                         compare_types)
            != Ternary(0))
            return s;
    return nullptr;
}

Ternary compare_signatures_identical(Signature* source, Signature* target, bool partial_match, bool ignore_this_types,
                                     bool ignore_return_types, Func<Ternary(Type*, Type*)> compare_types) {
    if (source == target) return TernaryTrue;
    if (!is_matching_signature(source, target, partial_match)) return TernaryFalse;
    if (len(source->type_parameters()) != len(target->type_parameters())) return TernaryFalse;
    if (len(target->type_parameters()) != 0) {
        auto mapper = new_type_mapper(source->type_parameters(), target->type_parameters());
        for (int i = 0; i < len(target->type_parameters()); ++i) {
            auto s = source->type_parameters()[i];
            auto t = target->type_parameters()[i];
            if (s == t) continue;
            auto constraint = instantiate_type(get_constraint_or_unknown_from_type_parameter(s), mapper);
            if (compare_types(constraint, get_constraint_or_unknown_from_type_parameter(t)) == TernaryFalse)
                return TernaryFalse;
            auto default_type = instantiate_type(get_default_or_unknown_from_type_parameter(s), mapper);
            if (compare_types(default_type, get_default_or_unknown_from_type_parameter(t)) == TernaryFalse)
                return TernaryFalse;
        }
        source = instantiate_signature_ex(source, mapper, true);
    }
    Ternary result = TernaryTrue;
    if (!ignore_this_types) {
        auto source_this_type = get_this_type_of_signature(source);
        if (auto target_this_type = source_this_type ? get_this_type_of_signature(target) : nullptr)
            result = compare_types(source_this_type, target_this_type);
        if (result == TernaryFalse) return TernaryFalse;
    }
    for (int i = 0, count = get_parameter_count(target); i < count; ++i) {
        auto s = get_type_at_position(source, i);
        result &= compare_types(get_type_at_position(target, i), s);
        if (result == TernaryFalse) return TernaryFalse;
    }
    if (!ignore_return_types) {
        auto source_type_predicate = get_type_predicate_of_signature(source);
        auto target_type_predicate = get_type_predicate_of_signature(target);
        if (source_type_predicate || target_type_predicate) {
            result &= compare_type_predicates_identical(source_type_predicate, target_type_predicate, compare_types);
        } else {
            auto source_return_type = get_return_type_of_signature(source);
            result &= compare_types(source_return_type, get_return_type_of_signature(target));
        }
    }
    return result;
}

bool is_matching_signature(Signature* source, Signature* target, bool partial_match) {
    auto source_parameter_count = get_parameter_count(source);
    auto target_parameter_count = get_parameter_count(target);
    auto source_min_argument_count = get_min_argument_count(source);
    auto target_min_argument_count = get_min_argument_count(target);
    auto source_has_rest_parameter = has_effective_rest_parameter(source);
    auto target_has_rest_parameter = has_effective_rest_parameter(target);
    return source_parameter_count == target_parameter_count && source_min_argument_count == target_min_argument_count
        && source_has_rest_parameter == target_has_rest_parameter
        || partial_match && source_min_argument_count <= target_min_argument_count;
}

bool compare_type_parameters_identical(Slice<Type*> source_params, Slice<Type*> target_params) {
    if (len(source_params) != len(target_params)) return false;
    auto mapper = new_type_mapper(target_params, source_params);
    for (int i = 0; i < len(source_params); ++i) {
        auto source = source_params[i];
        auto target = target_params[i];
        if (source == target) continue;
        auto source_constraint = get_constraint_or_unknown_from_type_parameter(source);
        auto target_constraint = instantiate_type(get_constraint_or_unknown_from_type_parameter(target), mapper);
        if (!is_type_identical_to(source_constraint, target_constraint)) return false;
    }
    return true;
}

Ternary compare_type_predicates_identical(TypePredicate* source, TypePredicate* target,
                                          Func<Ternary(Type*, Type*)> compare_types) {
    if (!source || !target || !type_predicate_kinds_match(source, target)) return TernaryFalse;
    else if (source->t == target->t) return TernaryTrue;
    else if (source->t && target->t) return compare_types(source->t, target->t);
    return TernaryFalse;
}

Type* get_effective_constraint_of_intersection(Slice<Type*> types, bool target_is_union) {
    Slice<Type*> constraints{};
    bool has_disjoint_domain_type = false;
    for (auto t : types) {
        if (t->flags_ & TypeFlagsInstantiable) {
            auto constraint = get_constraint_of_type(t);
            while (constraint
                   && (constraint->flags_ & ((TypeFlagsTypeParameter | TypeFlagsIndex) | TypeFlagsConditional)))
                constraint = get_constraint_of_type(constraint);
            if (constraint) {
                constraints.push(constraint);
                if (target_is_union) constraints.push(t);
            }
        } else if ((t->flags_ & TypeFlagsDisjointDomains) || is_empty_anonymous_object_type(t)) {
            has_disjoint_domain_type = true;
        }
    }
    if (constraints != nullptr && (target_is_union || has_disjoint_domain_type)) {
        if (has_disjoint_domain_type) {
            for (auto t : types)
                if ((t->flags_ & TypeFlagsDisjointDomains) || is_empty_anonymous_object_type(t)) constraints.push(t);
        }
        return get_normalized_type(
            get_intersection_type_ex(constraints, IntersectionFlagsNoConstraintReduction, nullptr), false);
    }
    return nullptr;
}

bool template_literal_types_definitely_unrelated(TemplateLiteralType* source, TemplateLiteralType* target) {
    auto source_start = source->texts[0];
    auto target_start = target->texts[0];
    auto source_end = source->texts[len(source->texts) - 1];
    auto target_end = target->texts[len(target->texts) - 1];
    auto start_len = min<int>(len(source_start), len(target_start));
    auto end_len = min<int>(len(source_end), len(target_end));
    return source_start.to(start_len) != target_start.to(start_len)
        || source_end.from(len(source_end) - end_len) != target_end.from(len(target_end) - end_len);
}

COLD bool is_definitely_not_related_to_template_literal(Type* source, TemplateLiteralType* target, Relation* relation) {
    auto target_texts = target->texts;
    auto last = len(target_texts) - 1;
    auto target_start = target_texts[0];
    auto target_end = target_texts[last];
    if (source->flags_ & TypeFlagsStringLiteral) {
        auto value = get_string_literal_value(source);
        if (len(value) < len(target_start) + len(target_end) || !Strings::has_prefix(value, target_start)
            || !Strings::has_suffix(value, target_end))
            return true;
        auto middle = value.sub(len(target_start), len(value) - len(target_end));
        int pos = 0;
        for (auto delim : target_texts.sub(1, last)) {
            if (len(delim) > 0) {
                auto d = Strings::index(middle.from(pos), delim);
                if (d < 0) return true;
                pos += d + len(delim);
            }
        }
        return false;
    } else if (source->flags_ & TypeFlagsTemplateLiteral) {
        auto s = source->as_template_literal_type();
        if (relation == comparable_relation) return template_literal_types_definitely_unrelated(s, target);
        auto source_start = s->texts[0];
        auto source_end = s->texts[len(s->texts) - 1];
        if (Strings::has_prefix(source_start, target_start) && Strings::has_suffix(source_end, target_end))
            return false;
        return every<Type*>(s->types_, [&](Type* t) {
            return (t->flags_ & TypeFlagsPrimitive) && !(t->flags_ & TypeFlagsInstantiable);
        });
    }
    return false;
}

bool is_type_matched_by_template_literal_type(Type* source, TemplateLiteralType* target, TypeComparer compare_types) {
    if ((source->flags_ & TypeFlagsStringLiteral) && !starts_and_ends_like(get_string_literal_value(source), target))
        return false;
    auto inferences = infer_types_from_template_literal_type(source, target, compare_types);
    if (inferences != nullptr) {
        for (auto [i, inference] : enumerate(inferences))
            if (!is_valid_type_for_template_literal_placeholder(inference, target->types_[i], compare_types))
                return false;
        return true;
    }
    return false;
}

Slice<Type*> infer_types_from_template_literal_type(Type* source, TemplateLiteralType* target,
                                                    TypeComparer compare_types) {
    if (source->flags_ & TypeFlagsStringLiteral) {
        Str text = get_string_literal_value(source);
        return infer_from_literal_parts_to_template_literal({&text, 1, 1}, nullptr, target);
    } else if (source->flags_ & TypeFlagsTemplateLiteral) {
        if (Slices::equal(source->as_template_literal_type()->texts, target->texts)) {
            return map_index<Type*, Type*>(source->as_template_literal_type()->types_, [&](Type* s, int i) -> Type* {
                auto constraint = get_base_constraint_or_type(s);
                auto is_related =
                    compare_types(constraint, get_base_constraint_or_type(target->types_[i]), false) != TernaryFalse;
                return is_related ? s : get_string_like_type_for_type(s);
            });
        }
        return infer_from_literal_parts_to_template_literal(source->as_template_literal_type()->texts,
                                                            source->as_template_literal_type()->types_, target);
    } else {
        return nullptr;
    }
}

Slice<Type*> infer_from_literal_parts_to_template_literal(Slice<Str> source_texts, Slice<Type*> source_types,
                                                          TemplateLiteralType* target) {
    auto last_source_index = len(source_texts) - 1;
    auto source_start_text = source_texts[0];
    auto source_end_text = source_texts[last_source_index];
    auto target_texts = target->texts;
    auto last_target_index = len(target_texts) - 1;
    auto target_start_text = target_texts[0];
    auto target_end_text = target_texts[last_target_index];
    if (last_source_index == 0 && len(source_start_text) < len(target_start_text) + len(target_end_text)
        || !Strings::has_prefix(source_start_text, target_start_text)
        || !Strings::has_suffix(source_end_text, target_end_text)) {
        return nullptr;
    }
    auto remaining_end_text = source_end_text.to(len(source_end_text) - len(target_end_text));
    int seg = 0;
    auto pos = len(target_start_text);
    Slice<Type*> matches{};
    auto get_source_text = [&](int index) -> Str {
        if (index < last_source_index) return source_texts[index];
        return remaining_end_text;
    };
    auto add_match = [&](int s, int p) {
        Type* match_type{};
        if (s == seg) {
            match_type = get_string_literal_type(StringUtil::combine_surrogate_pairs(get_source_text(s).sub(pos, p)));
        } else {
            auto match_texts = make_slice<Str>(s - seg + 1);
            match_texts[0] = source_texts[seg].from(pos);
            copy(match_texts.from(1), source_texts.sub(seg + 1, s));
            match_texts[s - seg] = get_source_text(s).to(p);
            match_type = get_template_literal_type(match_texts, source_types.sub(seg, s));
        }
        matches.push(match_type);
        seg = s;
        pos = p;
    };
    for (int i = 1; i < last_target_index; ++i) {
        if (auto delim = target_texts[i]; len(delim) > 0) {
            auto s = seg;
            auto p = pos;
            while (true) {
                if (auto d = Strings::index(get_source_text(s).from(p), delim); d >= 0) {
                    p += d;
                    break;
                }
                ++s;
                if (s == len(source_texts)) return nullptr;
                p = 0;
            }
            add_match(s, p);
            pos += len(delim);
        } else if (auto source_text = get_source_text(seg); pos < len(source_text)) {
            auto [_1, size] = StringUtil::decode_js_string_rune(source_text.from(pos));
            add_match(seg, pos + size);
        } else if (seg < last_source_index) {
            add_match(seg + 1, 0);
        } else {
            return nullptr;
        }
    }
    add_match(last_source_index, len(get_source_text(last_source_index)));
    return matches;
}

Type* get_string_like_type_for_type(Type* t) {
    if (t->flags_ & (TypeFlagsAny | TypeFlagsStringLike)) return t;
    return get_template_literal_type(slice_of<Str>("", ""), slice_of<Type*>(t));
}

bool is_valid_type_for_template_literal_placeholder(Type* source, Type* target, TypeComparer compare_types) {
    if (target->flags_ & TypeFlagsIntersection) {
        return every(target->types(), [&](Type* t) {
            return t == empty_type_literal_type
                || is_valid_type_for_template_literal_placeholder(source, t, compare_types);
        });
    } else if ((target->flags_ & TypeFlagsString) || compare_types(source, target, false) != TernaryFalse) {
        return true;
    } else if (source->flags_ & TypeFlagsStringLiteral) {
        auto value = get_string_literal_value(source);
        return (target->flags_ & TypeFlagsNumber) && is_valid_number_string(value, false)
            || (target->flags_ & TypeFlagsBigInt) && is_valid_big_int_string(value, false)
            || (target->flags_ & (TypeFlagsBooleanLiteral | TypeFlagsNullable))
            && value == target->as_intrinsic_type()->intrinsic_name
            || (target->flags_ & TypeFlagsStringMapping) && is_member_of_string_mapping(source, target)
            || (target->flags_ & TypeFlagsTemplateLiteral)
            && is_type_matched_by_template_literal_type(source, target->as_template_literal_type(), compare_types);
    } else if (source->flags_ & TypeFlagsTemplateLiteral) {
        auto texts = source->as_template_literal_type()->texts;
        return len(texts) == 2 && texts[0] == "" && texts[1] == ""
            && compare_types(source->as_template_literal_type()->types_[0], target, false) != TernaryFalse;
    }
    return false;
}

bool is_member_of_string_mapping(Type* source, Type* target) {
    if (target->flags_ & TypeFlagsAny) {
        return true;
    } else if (target->flags_ & (TypeFlagsString | TypeFlagsTemplateLiteral)) {
        return is_type_assignable_to(source, target);
    } else if (target->flags_ & TypeFlagsStringMapping) {
        auto [mapped, inner] = apply_target_string_mapping_to_source(source, target);
        return mapped == source && is_member_of_string_mapping(source, inner);
    }
    return false;
}

Tup2<Type*, Type*> apply_target_string_mapping_to_source(Type* source, Type* target) {
    auto inner = target->as_string_mapping_type()->target_;
    if (inner->flags_ & TypeFlagsStringMapping)
        tie(source, inner) = apply_target_string_mapping_to_source(source, inner);
    return {get_string_mapping_type(target->symbol_, source), inner};
}

Relater* get_relater() {
    auto r = free_relater;
    if (!r) r = create(Relater{.c = this});
    free_relater = r->next;
    return r;
}

void put_relater(Relater* r) {
    clear(r->maybe_keys_set.m);
    *r = Relater{
        .c = this, .maybe_keys = r->maybe_keys.to(0), .maybe_keys_set = r->maybe_keys_set,
        .source_stack = r->source_stack.to(0), .target_stack = r->target_stack.to(0), .next = free_relater};
    free_relater = r;
}

Type* get_type_of_property_in_types(Slice<Type*> types, Str name) {
    Slice<Type*> prop_types{};
    for (auto t : types) prop_types.push(get_type_of_property_in_type(t, name));
    return get_union_type(prop_types);
}

Type* get_type_of_property_in_type(Type* t, Str name) {
    t = get_apparent_type(t);
    auto prop = t->flags_ & TypeFlagsUnionOrIntersection ? get_property_of_union_or_intersection_type(t, name, false)
                                                         : get_property_of_object_type(t, name);
    if (prop) return get_type_of_symbol(prop);
    auto index_info = get_applicable_index_info_for_name(t, name);
    return index_info ? index_info->value_type : undefined_type;
}

bool is_type_subset_of(Type* source, Type* target) {
    return source == target || (source->flags_ & TypeFlagsNever)
        || (target->flags_ & TypeFlagsUnion) && is_type_subset_of_union(source, target);
}

bool is_type_subset_of_union(Type* source, Type* target) {
    if (source->flags_ & TypeFlagsUnion) {
        Slice<Type*> source_types = source->types();
        Slice<Type*> target_types = target->types();
        if (len(source_types) > len(target_types)) return false;
        if (len(source_types) * Bits::len(u32(len(target_types))) * 8 >= len(target_types)) {
            for (auto t : source_types) {
                auto i = Slices::index(target_types, t);
                if (i < 0) return false;
                target_types = target_types.from(i + 1);
            }
            return true;
        }
        for (auto t : source_types) {
            auto [i, found] = Slices::binary_search_func(target_types, t, compare_types);
            if (!found) return false;
            target_types = target_types.from(i + 1);
        }
        return true;
    }
    if ((source->flags_ & TypeFlagsEnumLike) && get_base_type_of_enum_like_type(source) == target) return true;
    return contains_type(target->types(), source);
}

bool surely_fits_in_union(Type* source, Slice<Type*> types, int& before) {
    auto fits = [&](Type* t) { return surely_fits_in_union(t, types, before); };
    if (source->flags_ & TypeFlagsIntersection) return Core::some(source->types(), fits);
    if (source->flags_ & TypeFlagsUnion) return every(source->types(), fits);
    if (source->flags_ & TypeFlagsTypeParameter) {
        auto constraint = get_constraint_of_type(source);
        return constraint && fits(constraint);
    }
    if (source->flags_ & TypeFlagsConditional) {
        auto root = source->as_conditional_type()->root;
        auto is_checked_or_never = [&](Node* branch) -> bool {
            auto t = get_type_from_type_node(branch);
            if (t->flags_ & TypeFlagsSubstitution) t = t->as_substitution_type()->base_type;
            return t == root->check_type || t == never_type;
        };
        return is_checked_or_never(root->node->true_type) && is_checked_or_never(root->node->false_type)
            && fits(source->as_conditional_type()->check_type);
    }
    if (!(source->flags_ & (TypeFlagsUnit | TypeFlagsObject))) return false;
    auto [index, found] = Slices::binary_search_func(types, source, compare_types);
    if (found) before += index;
    return found;
}

bool is_object_type_with_inferable_index(Type* t) {
    if (t->flags_ & TypeFlagsIntersection)
        return every(t->types(), [this](Type* a0) { return is_object_type_with_inferable_index(a0); });
    return t->symbol_
        && (t->symbol_->flags()
            & ((SymbolFlagsObjectLiteral | SymbolFlagsTypeLiteral) | SymbolFlagsEnum | SymbolFlagsValueModule))
        && !(t->symbol_->flags() & SymbolFlagsClass) && !type_has_call_or_construct_signatures(t)
        || (t->object_flags_ & (ObjectFlagsJSLiteral | ObjectFlagsObjectRestType))
        || (t->object_flags_ & ObjectFlagsReverseMapped)
        && is_object_type_with_inferable_index(t->as_reverse_mapped_type()->source);
}

bool is_type_derived_from(Type* source, Type* target) {
    if (source->flags_ & TypeFlagsUnion) {
        return every<Type*>(source->as_union_type()->types_, [&](Type* t) { return is_type_derived_from(t, target); });
    } else if (target->flags_ & TypeFlagsUnion) {
        return Core::some<Type*>(target->as_union_type()->types_,
                                 [&](Type* t) { return is_type_derived_from(source, t); });
    } else if (source->flags_ & TypeFlagsIntersection) {
        return Core::some<Type*>(source->as_intersection_type()->types_,
                                 [&](Type* t) { return is_type_derived_from(t, target); });
    } else if (source->flags_ & TypeFlagsInstantiableNonPrimitive) {
        auto constraint = get_base_constraint_of_type(source);
        if (!constraint) constraint = unknown_type;
        return is_type_derived_from(constraint, target);
    } else if (is_empty_anonymous_object_type(target)) {
        return (source->flags_ & (TypeFlagsObject | TypeFlagsNonPrimitive)) != TypeFlags(0);
    } else if (target == global_object_type) {
        return (source->flags_ & (TypeFlagsObject | TypeFlagsNonPrimitive)) && !is_empty_anonymous_object_type(source);
    } else if (target == global_function_type) {
        return (source->flags_ & TypeFlagsObject) && is_function_object_type(source);
    } else {
        return has_base_type(source, get_target_type(target))
            || is_array_type(target) && !is_readonly_array_type(target)
            && is_type_derived_from(source, global_readonly_array_type);
    }
}

bool is_distribution_dependent(ConditionalRoot* root) {
    return root->is_distributive
        && (is_type_parameter_possibly_referenced(root->check_type, root->node->true_type)
            || is_type_parameter_possibly_referenced(root->check_type, root->node->false_type));
}
