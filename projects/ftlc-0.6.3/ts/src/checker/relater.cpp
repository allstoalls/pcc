// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
u64* Relation::find(u64 key) {
    for (u32 i = u32(key >> 32 ^ key >> 6) & mask;; i = (i + 1) & mask)
        if (!slots[i] || (slots[i] ^ key) >> 6 == 0) return &slots[i];
}

RelationComparisonResult Relation::get(CacheHashKey key) {
    return live ? RelationComparisonResult(*find(relation_key(key)) & 63) : RelationComparisonResultNone;
}

void Relation::set(CacheHashKey key, RelationComparisonResult result) {
    if (live * 4 >= mask * 3) grow();
    auto k = relation_key(key);
    auto slot = find(k);
    live += !*slot;
    *slot = k | u64(result);
}

void Relation::grow() {
    auto old = slots;
    u32 size = old ? mask + 1 : 0, more = size ? size * 2 : 64;
    slots = static_cast<u64*>(alloc_zero(more * sizeof(u64)));
    mask = more - 1;
    for (u32 i = 0; i < size; ++i)
        if (old[i]) *find(old[i]) = old[i];
    if (old) free_block(old, size * sizeof(u64));
}

int Relation::size() { return int(live + skipped); }

INLINE StackedType::StackedType(Type* t) : t(t) {
    if (has_own_recursion_identity(t)) {
        identity = get_recursion_identity_from_target(t);
    } else if (t->flags_ & TypeFlagsIntersection) {
        u32 bits = 0;
        for (auto part : t->types())
            bits |= has_own_recursion_identity(part) ? get_recursion_identity_from_target(part).bit() : ~u32(0);
        parts = bits;
    }
}

Type* get_recursion_identity_target(Type* t) {
    if (t->flags_ & TypeFlagsIndexedAccess)
        return get_recursion_identity_target(t->as_indexed_access_type()->object_type);
    if ((t->object_flags_ & ObjectFlagsInstantiatedMapped) == ObjectFlagsInstantiatedMapped) {
        auto target = t->checker->get_modifiers_type_from_mapped_type(t);
        if (target
            && (target->symbol_
                || (target->flags_ & TypeFlagsIntersection)
                    && Core::some(target->types(), [&](Type* t) { return t->symbol_ != nullptr; }))) {
            return get_recursion_identity_target(target);
        }
    }
    return t;
}

struct TypeDiscriminator : Discriminator {
    P<Checker> c{};
    Slice<Symbol*> props{};
    Func<Ternary(Type*, Type*)> is_related_to{};
    int len_() { return len(props); }

    Str name(int index) { return props[index]->name(); }

    bool matches(int index, Type* t) {
        auto prop_type = c->get_type_of_symbol(props[index]);
        for (auto s : prop_type->distributed())
            if (is_related_to(s, t) != TernaryFalse) return true;
        return false;
    }
};

struct SharedVariances {
    enum { Unknown, InWork, Writing, Known };
    std::atomic<int> state{Unknown};
    Slice<VarianceFlags> variances{};
    Slice<VarianceFlags> get(bool may_wait) {
        if (int seen = Unknown; state.compare_exchange_strong(seen, InWork, std::memory_order_acquire)) return nullptr;
        while (may_wait && state.load(std::memory_order_acquire) == InWork) std::this_thread::yield();
        return state.load(std::memory_order_acquire) == Known ? variances : nullptr;
    }

    void set(Slice<VarianceFlags> of) {
        if (int seen = InWork; state.compare_exchange_strong(seen, Writing, std::memory_order_acquire)) {
            variances = of;
            state.store(Known, std::memory_order_release);
        }
    }
};

struct Relater {
    P<Checker> c{};
    P<Relation> relation{};
    P<Node> error_node{};
    P<ErrorChain> error_chain{};
    Slice<Diagnostic*> related_info{};
    Slice<CacheHashKey> maybe_keys{};
    Collections::Set<CacheHashKey> maybe_keys_set{};
    static constexpr int few_maybe_keys = 8;
    Slice<StackedType> source_stack{};
    Slice<StackedType> target_stack{};
    ExpandingFlags expanding_flags{};
    bool overflow{};
    int relation_count{};
    P<Relater> next{};
    Ternary is_related_to_simple(Type* source, Type* target) {
        return is_related_to_ex(source, target, RecursionFlagsBoth, false, nullptr, IntersectionStateNone);
    }

    Ternary is_related_to_worker(Type* source, Type* target, bool report_errors) {
        return is_related_to_ex(source, target, RecursionFlagsBoth, report_errors, nullptr, IntersectionStateNone);
    }

    Ternary is_related_to(Type* source, Type* target, RecursionFlags recursion_flags, bool report_errors) {
        return is_related_to_ex(source, target, recursion_flags, report_errors, nullptr, IntersectionStateNone);
    }

    Ternary is_related_to_ex(Type* original_source, Type* original_target, RecursionFlags recursion_flags,
                             bool report_errors, Message* head_message, IntersectionState intersection_state) {
        if (original_source == original_target) return TernaryTrue;
        if ((original_source->flags_ & TypeFlagsObject) && (original_target->flags_ & TypeFlagsPrimitive)) {
            if (relation == c->comparable_relation && !(original_target->flags_ & TypeFlagsNever)
                    && c->is_simple_type_related_to(original_target, original_source, relation, nullptr)
                || c->is_simple_type_related_to(
                    original_source, original_target, relation,
                    report_errors ? Func<void(Message*, Slice<Any>)>(
                                        [this](Message* a0, Slice<Any> a1) -> void { return report_error(a0, a1); })
                                  : nullptr)) {
                return TernaryTrue;
            }
            if (report_errors)
                report_error_results(original_source, original_target, original_source, original_target, head_message);
            return TernaryFalse;
        }
        if ((original_target->flags_ & TypeFlagsTemplateLiteral) && relation != c->identity_relation
            && c->is_definitely_not_related_to_template_literal(
                original_source, original_target->as_template_literal_type(), relation)) {
            if (report_errors) {
                auto source = c->get_normalized_type(original_source, false);
                report_error_results(original_source, original_target, source, original_target, head_message);
            }
            return TernaryFalse;
        }
        auto source = c->get_normalized_type(original_source, false);
        auto target = c->get_normalized_type(original_target, true);
        if (source == target) return TernaryTrue;
        if (relation == c->identity_relation) {
            if (source->flags_ != target->flags_) return TernaryFalse;
            if (source->flags_ & TypeFlagsSingleton) return TernaryTrue;
            return recursive_type_related_to(source, target, false, IntersectionStateNone, recursion_flags);
        }
        if ((source->flags_ & TypeFlagsTypeParameter) && c->get_constraint_of_type(source) == target)
            return TernaryTrue;
        if ((source->flags_ & TypeFlagsDefinitelyNonNullable) && (target->flags_ & TypeFlagsUnion)) {
            auto types = target->types();
            Type* candidate{};
            if (len(types) == 2 && (types[0]->flags_ & TypeFlagsNullable)) candidate = types[1];
            else if (len(types) == 3 && (types[0]->flags_ & TypeFlagsNullable)
                     && (types[1]->flags_ & TypeFlagsNullable))
                candidate = types[2];
            if (candidate && !(candidate->flags_ & TypeFlagsNullable)) {
                target = c->get_normalized_type(candidate, true);
                if (source == target) return TernaryTrue;
            }
        }
        if (relation == c->comparable_relation && !(target->flags_ & TypeFlagsNever)
                && c->is_simple_type_related_to(target, source, relation, nullptr)
            || c->is_simple_type_related_to(
                source, target, relation,
                report_errors ? Func<void(Message*, Slice<Any>)>(
                                    [this](Message* a0, Slice<Any> a1) -> void { return report_error(a0, a1); })
                              : nullptr)) {
            return TernaryTrue;
        }
        if ((source->flags_ & TypeFlagsStructuredOrInstantiable)
            || (target->flags_ & TypeFlagsStructuredOrInstantiable)) {
            auto is_performing_excess_property_checks = !(intersection_state & IntersectionStateTarget)
                && is_object_literal_type(source) && (source->object_flags_ & ObjectFlagsFreshLiteral);
            if (is_performing_excess_property_checks) {
                if (has_excess_properties(source, target, report_errors)) {
                    if (report_errors)
                        report_relation_error(head_message, source,
                                              original_target->alias != nullptr ? original_target : target);
                    return TernaryFalse;
                }
            }
            auto is_performing_common_property_checks = (relation != c->comparable_relation || is_unit_type(source))
                && !(intersection_state & IntersectionStateTarget)
                && (source->flags_ & ((TypeFlagsPrimitive | TypeFlagsObject) | TypeFlagsIntersection))
                && source != c->global_object_type && (target->flags_ & (TypeFlagsObject | TypeFlagsIntersection))
                && c->is_weak_type(target)
                && (len(c->get_properties_of_type(source)) > 0 || c->type_has_call_or_construct_signatures(source));
            auto is_comparing_jsx_attributes = (source->object_flags_ & ObjectFlagsJsxAttributes) != ObjectFlags(0);
            if (is_performing_common_property_checks
                && !c->has_common_properties(source, target, is_comparing_jsx_attributes)) {
                if (report_errors) {
                    auto source_string =
                        c->type_to_string(original_source->alias != nullptr ? original_source : source);
                    auto target_string =
                        c->type_to_string(original_target->alias != nullptr ? original_target : target);
                    auto calls = c->get_signatures_of_type(source, SignatureKindCall);
                    auto constructs = c->get_signatures_of_type(source, SignatureKindConstruct);
                    if (len(calls) > 0
                            && is_related_to(c->get_return_type_of_signature(calls[0]), target, RecursionFlagsSource,
                                             false)
                                != TernaryFalse
                        || len(constructs) > 0
                            && is_related_to(c->get_return_type_of_signature(constructs[0]), target,
                                             RecursionFlagsSource, false)
                                != TernaryFalse) {
                        report_error(Value_of_type_0_has_no_properties_in_common_with_type_1_Did_you_mean_to_call_it,
                                     Args(source_string, target_string));
                    } else {
                        report_error(Type_0_has_no_properties_in_common_with_type_1,
                                     Args(source_string, target_string));
                    }
                }
                return TernaryFalse;
            }
            auto skip_caching =
                (source->flags_ & TypeFlagsUnion) && len(source->types()) < 4 && !(target->flags_ & TypeFlagsUnion)
                || (target->flags_ & TypeFlagsUnion) && len(target->types()) < 4
                    && !(source->flags_ & TypeFlagsStructuredOrInstantiable);
            Ternary result = skip_caching
                ? union_or_intersection_related_to(source, target, report_errors, intersection_state)
                : recursive_type_related_to(source, target, report_errors, intersection_state, recursion_flags);
            if (result != TernaryFalse) return result;
        }
        if (report_errors) report_error_results(original_source, original_target, source, target, head_message);
        return TernaryFalse;
    }

    bool has_excess_properties(Type* source, Type* target, bool report_errors) {
        if (!is_excess_property_check_target(target)
            || !c->no_implicit_any && (target->object_flags_ & ObjectFlagsJSLiteral))
            return false;
        auto is_comparing_jsx_attributes = (source->object_flags_ & ObjectFlagsJsxAttributes) != ObjectFlags(0);
        if ((relation == c->assignable_relation || relation == c->comparable_relation)
            && (c->is_type_subset_of(c->global_object_type, target)
                || !is_comparing_jsx_attributes && c->is_empty_object_type(target))) {
            return false;
        }
        auto reduced_target = target;
        Slice<Type*> check_types{};
        if (target->flags_ & TypeFlagsUnion) {
            reduced_target = c->find_matching_discriminant_type(
                source, target,
                own([this](Type* a0, Type* a1) mutable -> Ternary { return is_related_to_simple(a0, a1); }));
            if (!reduced_target) reduced_target = c->filter_primitives_if_contains_non_primitive(target);
            check_types = reduced_target->distributed();
        }
        for (auto prop : c->get_properties_of_type(source)) {
            if (should_check_as_excess_property(prop, source->symbol_) && !is_ignored_jsx_property(source, prop)) {
                if (!c->is_known_property(reduced_target, prop->name(), is_comparing_jsx_attributes)) {
                    if (report_errors) {
                        auto error_target = c->filter_type(reduced_target, is_excess_property_check_target);
                        if (!error_node) panic(Str("No errorNode in hasExcessProperties"));
                        if (is_jsx_attributes(error_node) || is_jsx_opening_like_element(error_node)
                            || is_jsx_opening_like_element(error_node->parent)) {
                            if (prop->value_declaration() && is_jsx_attribute(prop->value_declaration())
                                && get_source_file_of_node(error_node)
                                    == get_source_file_of_node(prop->value_declaration()->name())) {
                                error_node = prop->value_declaration()->name();
                            }
                            auto prop_name = c->symbol_to_string(prop);
                            auto suggestion_symbol =
                                c->get_suggested_symbol_for_nonexistent_jsx_attribute(prop_name, error_target);
                            if (suggestion_symbol) {
                                report_error(Property_0_does_not_exist_on_type_1_Did_you_mean_2,
                                             Args{prop_name, c->type_to_string(error_target),
                                                  c->symbol_to_string(suggestion_symbol)});
                            } else {
                                report_error(Property_0_does_not_exist_on_type_1,
                                             Args(prop_name, c->type_to_string(error_target)));
                            }
                        } else {
                            Node* object_literal_declaration{};
                            if (source->symbol_)
                                object_literal_declaration = first_or_nil(source->symbol_->declarations());
                            Str suggestion{};
                            if (prop->value_declaration() && is_object_literal_element(prop->value_declaration())
                                && find_ancestor(prop->value_declaration(),
                                                 [&](Node* d) { return d == object_literal_declaration; })
                                && get_source_file_of_node(object_literal_declaration)
                                    == get_source_file_of_node(error_node)) {
                                auto name = prop->value_declaration()->name();
                                error_node = name;
                                if (is_identifier(name))
                                    suggestion = c->get_suggestion_for_nonexistent_property(name->text(), error_target);
                            }
                            if (suggestion != "") {
                                report_error(
                                    Object_literal_may_only_specify_known_properties_but_0_does_not_exist_in_type_1_Did_you_mean_to_write_2,
                                    Args{c->symbol_to_string(prop), c->type_to_string(error_target), suggestion});
                            } else {
                                report_error(
                                    Object_literal_may_only_specify_known_properties_and_0_does_not_exist_in_type_1,
                                    Args{c->symbol_to_string(prop), c->type_to_string(error_target)});
                            }
                        }
                    }
                    return true;
                }
                if (check_types == nullptr) continue;
                auto prop_type = c->get_type_of_symbol(prop);
                auto target_prop_type = c->get_type_of_property_in_types(check_types, prop->name());
                if (is_related_to(prop_type, target_prop_type, RecursionFlagsBoth, report_errors) == TernaryFalse) {
                    if (report_errors)
                        report_error(Types_of_property_0_are_incompatible, Args(c->symbol_to_string(prop)));
                    return true;
                }
            }
        }
        return false;
    }

    Ternary union_or_intersection_related_to(Type* source, Type* target, bool report_errors,
                                             IntersectionState intersection_state) {
        if (source->flags_ & TypeFlagsUnion) {
            if (target->flags_ & TypeFlagsUnion) {
                auto source_origin = source->as_union_type()->origin;
                if (source_origin && (source_origin->flags_ & TypeFlagsIntersection) && target->alias
                    && Slices::contains(source_origin->types(), target))
                    return TernaryTrue;
                auto target_origin = target->as_union_type()->origin;
                if (target_origin && (target_origin->flags_ & TypeFlagsUnion) && source->alias
                    && Slices::contains(target_origin->types(), source))
                    return TernaryTrue;
            }
            report_errors = report_errors && !(source->flags_ & TypeFlagsPrimitive);
            return relation == c->comparable_relation
                ? some_type_related_to_type(source, target, report_errors, intersection_state)
                : each_type_related_to_type(source, target, report_errors, intersection_state);
        }
        if (target->flags_ & TypeFlagsUnion) {
            return type_related_to_some_type(
                c->get_regular_type_of_object_literal(source), target,
                report_errors && !(source->flags_ & TypeFlagsPrimitive) && !(target->flags_ & TypeFlagsPrimitive),
                intersection_state);
        }
        if (target->flags_ & TypeFlagsIntersection)
            return type_related_to_each_type(source, target, report_errors, IntersectionStateTarget);
        if (relation == c->comparable_relation && (target->flags_ & TypeFlagsPrimitive)) {
            auto constraints = same_map(source->types(), [&](Type* t) -> Type* {
                return t->flags_ & TypeFlagsInstantiable ? or_else(c->get_base_constraint_of_type(t), c->unknown_type)
                                                         : t;
            });
            if (!Core::same(constraints, source->types())) {
                source = c->get_intersection_type(constraints);
                if (source->flags_ & TypeFlagsNever) return TernaryFalse;
                if (!(source->flags_ & TypeFlagsIntersection)) {
                    if (auto result = is_related_to(source, target, RecursionFlagsSource, false);
                        result != TernaryFalse)
                        return result;
                    return is_related_to(target, source, RecursionFlagsSource, false);
                }
            }
        }
        return some_type_related_to_type(source, target, false, IntersectionStateSource);
    }

    Ternary some_type_related_to_type(Type* source, Type* target, bool report_errors,
                                      IntersectionState intersection_state) {
        auto source_types = source->types();
        if ((source->flags_ & TypeFlagsUnion) && contains_type(source_types, target)) return TernaryTrue;
        for (auto [i, t] : enumerate(source_types)) {
            auto related = is_related_to_ex(t, target, RecursionFlagsSource,
                                            report_errors && i == len(source_types) - 1, nullptr, intersection_state);
            if (related != TernaryFalse) return related;
        }
        return TernaryFalse;
    }

    Ternary each_type_related_to_type(Type* source, Type* target, bool report_errors,
                                      IntersectionState intersection_state) {
        Ternary result = TernaryTrue;
        auto source_types = source->types();
        auto stripped_target = get_undefined_stripped_target_if_needed(source, target);
        Slice<Type*> stripped_types{};
        if (stripped_target->flags_ & TypeFlagsUnion) stripped_types = stripped_target->types();
        for (auto [i, source_type] : enumerate(source_types)) {
            if ((stripped_target->flags_ & TypeFlagsUnion) && len(source_types) >= len(stripped_types)
                && len(source_types) % len(stripped_types) == 0) {
                auto related = is_related_to_ex(source_type, stripped_types[i % len(stripped_types)],
                                                RecursionFlagsBoth, false, nullptr, intersection_state);
                if (related != TernaryFalse) {
                    result &= related;
                    continue;
                }
            }
            auto related =
                is_related_to_ex(source_type, target, RecursionFlagsSource, report_errors, nullptr, intersection_state);
            if (related == TernaryFalse) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Type* get_undefined_stripped_target_if_needed(Type* source, Type* target) {
        if ((source->flags_ & TypeFlagsUnion) && (target->flags_ & TypeFlagsUnion)
            && !(source->types()[0]->flags_ & TypeFlagsUndefined)
            && (target->types()[0]->flags_ & TypeFlagsUndefined)) {
            return c->extract_types_of_kind(target, ~TypeFlagsUndefined);
        }
        return target;
    }

    Ternary type_related_to_some_type(Type* source, Type* target, bool report_errors,
                                      IntersectionState intersection_state) {
        auto target_types = target->types();
        if (target->flags_ & TypeFlagsUnion) {
            if (contains_type(target_types, source)) return TernaryTrue;
            if (relation != c->comparable_relation && (target->object_flags_ & ObjectFlagsPrimitiveUnion)
                && !(source->flags_ & TypeFlagsEnumLiteral)
                && ((source->flags_ & ((TypeFlagsStringLiteral | TypeFlagsBooleanLiteral) | TypeFlagsBigIntLiteral))
                    || (relation == c->subtype_relation || relation == c->strict_subtype_relation)
                        && (source->flags_ & TypeFlagsNumberLiteral))) {
                auto literal = source->as_literal_type();
                Type* alternate_form = source == literal->regular_type ? literal->fresh_type : literal->regular_type;
                Type* primitive{};
                if (source->flags_ & TypeFlagsStringLiteral) primitive = c->string_type;
                else if (source->flags_ & TypeFlagsNumberLiteral) primitive = c->number_type;
                else if (source->flags_ & TypeFlagsBigIntLiteral) primitive = c->bigint_type;
                return primitive && contains_type(target_types, primitive)
                        || alternate_form && contains_type(target_types, alternate_form)
                    ? TernaryTrue
                    : TernaryFalse;
            }
            int before = 0;
            if (relation != c->identity_relation && c->surely_fits_in_union(source, target_types, before)) {
                relation->skipped += before;
                relation_count -= before;
                if (relation_count > 0) return TernaryTrue;
                overflow = true;
                return TernaryFalse;
            }
            if (auto match = c->get_matching_union_constituent_for_type(target, source)) {
                auto related =
                    is_related_to_ex(source, match, RecursionFlagsTarget, false, nullptr, intersection_state);
                if (related != TernaryFalse) return related;
            }
        }
        for (auto t : target_types) {
            auto related = is_related_to_ex(source, t, RecursionFlagsTarget, false, nullptr, intersection_state);
            if (related != TernaryFalse) return related;
        }
        if (report_errors) {
            auto best_matching_type = c->get_best_matching_type(
                source, target,
                own([this](Type* a0, Type* a1) mutable -> Ternary { return is_related_to_simple(a0, a1); }));
            if (best_matching_type)
                is_related_to_ex(source, best_matching_type, RecursionFlagsTarget, true, nullptr, intersection_state);
        }
        return TernaryFalse;
    }

    Ternary type_related_to_each_type(Type* source, Type* target, bool report_errors,
                                      IntersectionState intersection_state) {
        Ternary result = TernaryTrue;
        auto target_types = target->types();
        for (auto target_type : target_types) {
            auto related =
                is_related_to_ex(source, target_type, RecursionFlagsTarget, report_errors, nullptr, intersection_state);
            if (related == TernaryFalse) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Ternary each_type_related_to_some_type(Type* source, Type* target) {
        Ternary result = TernaryTrue;
        auto source_types = source->types();
        for (auto source_type : source_types) {
            auto related = type_related_to_some_type(source_type, target, false, IntersectionStateNone);
            if (related == TernaryFalse) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Ternary recursive_type_related_to(Type* source, Type* target, bool report_errors,
                                      IntersectionState intersection_state, RecursionFlags recursion_flags) {
        if (overflow) return TernaryFalse;
        auto [id, constrained] =
            get_relation_key(source, target, intersection_state, relation == c->identity_relation, false);
        if (auto entry = relation->get(id); entry != RelationComparisonResultNone) {
            if (!report_errors || !(entry & RelationComparisonResultFailed)
                || (entry & RelationComparisonResultOverflow)) {
                c->reliability_flags |=
                    entry & (RelationComparisonResultReportsUnmeasurable | RelationComparisonResultReportsUnreliable);
                if (report_errors && (entry & RelationComparisonResultOverflow))
                    report_error(Excessive_complexity_comparing_types_0_and_1,
                                 Args{c->type_to_string(source), c->type_to_string(target)});
                return entry & RelationComparisonResultSucceeded ? TernaryTrue : TernaryFalse;
            }
        }
        if (relation_count <= 0) {
            overflow = true;
            return TernaryFalse;
        }
        if (is_maybe_key(id)) return TernaryMaybe;
        if (constrained) {
            auto [broadest_equivalent_id, _3] =
                get_relation_key(source, target, intersection_state, relation == c->identity_relation, true);
            if (is_maybe_key(broadest_equivalent_id)) return TernaryMaybe;
        }
        if (len(source_stack) == 100 || len(target_stack) == 100) return TernaryMaybe;
        auto maybe_start = len(maybe_keys);
        if (maybe_start >= few_maybe_keys) maybe_keys_set.add(id);
        maybe_keys.push(id);
        auto save_expanding_flags = expanding_flags;
        if (recursion_flags & RecursionFlagsSource) {
            StackedType stacked = source;
            source_stack.push(stacked);
            if (!(expanding_flags & ExpandingFlagsSource) && c->is_deeply_nested_type(stacked, source_stack, 3))
                expanding_flags |= ExpandingFlagsSource;
        }
        if (recursion_flags & RecursionFlagsTarget) {
            StackedType stacked = target;
            target_stack.push(stacked);
            if (!(expanding_flags & ExpandingFlagsTarget) && c->is_deeply_nested_type(stacked, target_stack, 3))
                expanding_flags |= ExpandingFlagsTarget;
        }
        auto save_reliability_flags = c->reliability_flags;
        c->reliability_flags = RelationComparisonResult(0);
        Ternary result = expanding_flags == ExpandingFlagsBoth
            ? TernaryMaybe
            : structured_type_related_to(source, target, report_errors, intersection_state);
        auto propagating_variance_flags = c->reliability_flags;
        c->reliability_flags |= save_reliability_flags;
        if (recursion_flags & RecursionFlagsSource) source_stack.pop();
        if (recursion_flags & RecursionFlagsTarget) target_stack.pop();
        expanding_flags = save_expanding_flags;
        if (result != TernaryFalse) {
            if (result == TernaryTrue || len(source_stack) == 0 && len(target_stack) == 0)
                reset_maybe_stack(maybe_start, propagating_variance_flags,
                                  result == TernaryTrue || result == TernaryMaybe);
        } else {
            relation->set(id, RelationComparisonResultFailed | propagating_variance_flags);
            --relation_count;
            reset_maybe_stack(maybe_start, propagating_variance_flags, false);
        }
        return result;
    }

    bool is_maybe_key(CacheHashKey key) {
        int n = len(maybe_keys);
        for (int i = 0; i < min(n, few_maybe_keys); ++i)
            if (maybe_keys[i] == key) return true;
        return n > few_maybe_keys && maybe_keys_set.has(key);
    }

    void reset_maybe_stack(int maybe_start, RelationComparisonResult propagating_variance_flags,
                           bool mark_all_as_succeeded) {
        if (!mark_all_as_succeeded && len(maybe_keys) > maybe_start + 1)
            ++c->other_work;
        for (auto i = maybe_start; i < len(maybe_keys); ++i) {
            if (i >= few_maybe_keys) maybe_keys_set.delete_(maybe_keys[i]);
            if (mark_all_as_succeeded) {
                relation->set(maybe_keys[i], RelationComparisonResultSucceeded | propagating_variance_flags);
                --relation_count;
            }
        }
        maybe_keys = maybe_keys.to(maybe_start);
    }

    ErrorState get_error_state() { return ErrorState{.error_chain = error_chain, .related_info = related_info}; }

    void restore_error_state(ErrorState e) {
        error_chain = e.error_chain;
        related_info = e.related_info;
    }

    Ternary structured_type_related_to(Type* source, Type* target, bool report_errors,
                                       IntersectionState intersection_state) {
        auto save_error_state = get_error_state();
        auto result = structured_type_related_to_worker(source, target, report_errors, intersection_state);
        if (relation != this->c->identity_relation) {
            if (result == TernaryFalse
                && ((source->flags_ & TypeFlagsIntersection)
                    || (source->flags_ & TypeFlagsTypeParameter) && (target->flags_ & TypeFlagsUnion))) {
                Slice<Type*> source_types =
                    source->flags_ & TypeFlagsIntersection ? source->types() : slice_of<Type*>(source);
                auto constraint = this->c->get_effective_constraint_of_intersection(
                    source_types, (target->flags_ & TypeFlagsUnion) != TypeFlags(0));
                if (constraint && every_type(constraint, [&](Type* c) { return c != source; }))
                    result =
                        is_related_to_ex(constraint, target, RecursionFlagsSource, false, nullptr, intersection_state);
            }
            if (result != TernaryFalse && !(intersection_state & IntersectionStateTarget)
                && (target->flags_ & TypeFlagsIntersection) && !this->c->is_generic_object_type(target)
                && (source->flags_ & (TypeFlagsObject | TypeFlagsIntersection))) {
                result &= properties_related_to(source, target, report_errors, Collections::Set<Str>{}, false,
                                                IntersectionStateNone);
                if (result != Ternary(0) && is_object_literal_type(source)
                    && (source->object_flags_ & ObjectFlagsFreshLiteral))
                    result &= index_signatures_related_to(source, target, false, report_errors, IntersectionStateNone);
            } else if (result != Ternary(0) && this->c->is_non_generic_object_type(target)
                       && !this->c->is_array_or_tuple_type(target)
                       && is_source_intersection_needing_extra_check(source, target)) {
                result &= properties_related_to(source, target, report_errors, Collections::Set<Str>{}, true,
                                                intersection_state);
            }
        }
        if (result != TernaryFalse) restore_error_state(save_error_state);
        return result;
    }

    bool is_source_intersection_needing_extra_check(Type* source, Type* target) {
        return (source->flags_ & TypeFlagsIntersection)
            && (c->get_apparent_type(source)->flags_ & TypeFlagsStructuredType)
            && !Core::some(source->types(),
                           [&](Type* t) { return t == target || (t->object_flags_ & ObjectFlagsNonInferrableType); });
    }

    Tup2<Ternary, bool> relate_variances(Slice<Type*> source_type_arguments, Slice<Type*> target_type_arguments,
                                         Slice<VarianceFlags> variances, bool report_errors,
                                         IntersectionState intersection_state, ErrorState save_error_state,
                                         bool* variance_check_failed, ErrorChain** original_error_chain) {
        if (auto result = type_arguments_related_to(source_type_arguments, target_type_arguments, variances,
                                                    report_errors, intersection_state);
            result != TernaryFalse) {
            return {result, true};
        }
        if (Core::some(variances, [&](VarianceFlags v) {
                return (v & VarianceFlagsAllowsStructuralFallback) != VarianceFlags(0);
            })) {
            *original_error_chain = nullptr;
            restore_error_state(save_error_state);
            return {TernaryFalse, false};
        }
        auto allow_structural_fallback = c->has_covariant_void_argument(target_type_arguments, variances);
        *variance_check_failed = !allow_structural_fallback;
        if (len(variances) != 0 && !allow_structural_fallback) {
            if (*variance_check_failed && !(report_errors && Core::some(variances, [&](VarianceFlags v) {
                                                return (v & VarianceFlagsVarianceMask) == VarianceFlagsInvariant;
                                            }))) {
                return {TernaryFalse, true};
            }
            *original_error_chain = error_chain;
            restore_error_state(save_error_state);
        }
        return {TernaryFalse, false};
    }

    Ternary structured_type_related_to_worker(Type* source, Type* target, bool report_errors,
                                              IntersectionState intersection_state) {
        Ternary result{};
        bool variance_check_failed = false;
        ErrorChain* original_error_chain = nullptr;
        auto save_error_state = get_error_state();
        if (relation == this->c->identity_relation) {
            result = TernaryTrue;
            auto also_identical = [&](Type* s, Type* t) {
                result &= is_related_to(s, t, RecursionFlagsBoth, false);
                return result != TernaryFalse;
            };
            if (source->flags_ & TypeFlagsUnionOrIntersection) {
                auto result = each_type_related_to_some_type(source, target);
                if (result != TernaryFalse) result &= each_type_related_to_some_type(target, source);
                return result;
            } else if (source->flags_ & TypeFlagsIndex) {
                return is_related_to(source->target(), target->target(), RecursionFlagsBoth, false);
            } else if (source->flags_ & TypeFlagsIndexedAccess) {
                if (also_identical(source->as_indexed_access_type()->object_type,
                                   target->as_indexed_access_type()->object_type)
                    && also_identical(source->as_indexed_access_type()->index_type,
                                      target->as_indexed_access_type()->index_type))
                    return result;
            } else if (source->flags_ & TypeFlagsConditional) {
                if (source->as_conditional_type()->root->is_distributive
                    == target->as_conditional_type()->root->is_distributive) {
                    auto s = this->c->get_non_distributed_conditional_type(source);
                    auto t = this->c->get_non_distributed_conditional_type(target);
                    if (also_identical(s->as_conditional_type()->check_type, t->as_conditional_type()->check_type)
                        && also_identical(s->as_conditional_type()->extends_type,
                                          t->as_conditional_type()->extends_type)) {
                        auto true_type = this->c->get_true_type_from_conditional_type(s);
                        if (also_identical(true_type, this->c->get_true_type_from_conditional_type(t))) {
                            auto false_type = this->c->get_false_type_from_conditional_type(s);
                            if (also_identical(false_type, this->c->get_false_type_from_conditional_type(t)))
                                return result;
                        }
                    }
                }
            } else if (source->flags_ & TypeFlagsSubstitution) {
                if (also_identical(source->as_substitution_type()->base_type, target->as_substitution_type()->base_type)
                    && also_identical(source->as_substitution_type()->constraint,
                                      target->as_substitution_type()->constraint))
                    return result;
            } else if (source->flags_ & TypeFlagsTemplateLiteral) {
                if (Slices::equal(source->as_template_literal_type()->texts,
                                  target->as_template_literal_type()->texts)) {
                    for (auto [i, source_type] : enumerate(source->as_template_literal_type()->types_))
                        if (!also_identical(source_type, target->as_template_literal_type()->types_[i])) break;
                    return result;
                }
            } else if (source->flags_ & TypeFlagsStringMapping) {
                if (source->as_string_mapping_type()->symbol() == target->as_string_mapping_type()->symbol())
                    return is_related_to(source->as_string_mapping_type()->target_,
                                         target->as_string_mapping_type()->target_, RecursionFlagsBoth, false);
            }
            if (!(source->flags_ & TypeFlagsObject)) return TernaryFalse;
        } else if ((source->flags_ & TypeFlagsUnionOrIntersection) || (target->flags_ & TypeFlagsUnionOrIntersection)) {
            result = union_or_intersection_related_to(source, target, report_errors, intersection_state);
            if (result != TernaryFalse) return result;
            if (!((source->flags_ & TypeFlagsInstantiable)
                  || (source->flags_ & TypeFlagsObject) && (target->flags_ & TypeFlagsUnion)
                  || (source->flags_ & TypeFlagsIntersection)
                      && (target->flags_ & ((TypeFlagsObject | TypeFlagsUnion) | TypeFlagsInstantiable)))) {
                return TernaryFalse;
            }
        }
        if ((source->flags_ & (TypeFlagsObject | TypeFlagsConditional)) && source->alias
            && len(source->alias->type_arguments_) != 0 && target->alias
            && source->alias->symbol_ == target->alias->symbol_
            && !(this->c->is_marker_type(source) || this->c->is_marker_type(target))) {
            auto variances = this->c->get_alias_variances(source->alias->symbol_);
            if (len(variances) == 0) return TernaryUnknown;
            auto params = this->c->type_alias_links.get(source->alias->symbol_)->type_parameters;
            auto node_is_in_js_file = is_in_js_file(source->alias->symbol_->value_declaration());
            auto source_types =
                this->c->fill_missing_type_arguments(source->alias->type_arguments_, params, node_is_in_js_file);
            auto target_types =
                this->c->fill_missing_type_arguments(target->alias->type_arguments_, params, node_is_in_js_file);
            auto [variance_result, ok] =
                relate_variances(source_types, target_types, variances, report_errors, intersection_state,
                                 save_error_state, &variance_check_failed, &original_error_chain);
            if (ok) return variance_result;
        }
        if (is_single_element_generic_tuple_type(source) && !source->target_tuple_type()->readonly) {
            result = is_related_to(this->c->get_type_arguments(source)[0], target, RecursionFlagsSource, false);
            if (result != TernaryFalse) return result;
        }
        if (is_single_element_generic_tuple_type(target)
            && (target->target_tuple_type()->readonly
                || this->c->is_mutable_array_or_tuple(this->c->get_base_constraint_or_type(source)))) {
            result = is_related_to(source, this->c->get_type_arguments(target)[0], RecursionFlagsTarget, false);
            if (result != TernaryFalse) return result;
        }
        if (target->flags_ & TypeFlagsTypeParameter) {
            auto is_mapped_over_keys_of_target = [&] {
                auto keys = this->c->get_index_type(target);
                return is_related_to(keys, this->c->get_constraint_type_from_mapped_type(source), RecursionFlagsBoth,
                                     false)
                    != TernaryFalse;
            };
            if ((source->object_flags_ & ObjectFlagsMapped) && !source->as_mapped_type()->declaration->name_type
                && is_mapped_over_keys_of_target()) {
                if (!(get_mapped_type_modifiers(source) & MappedTypeModifiersIncludeOptional)) {
                    auto template_type = this->c->get_template_type_from_mapped_type(source);
                    auto indexed_access_type =
                        this->c->get_indexed_access_type(target, this->c->get_type_parameter_from_mapped_type(source));
                    result = is_related_to(template_type, indexed_access_type, RecursionFlagsBoth, report_errors);
                    if (result != TernaryFalse) return result;
                }
            }
            if (relation == this->c->comparable_relation && (source->flags_ & TypeFlagsTypeParameter)) {
                if (auto constraint = this->c->get_constraint_of_type_parameter(source); constraint
                    && some_type(constraint,
                                 [&](Type* c) { return (c->flags_ & TypeFlagsTypeParameter) != TypeFlags(0); })) {
                    return is_related_to(constraint, target, RecursionFlagsSource, false);
                }
                return TernaryFalse;
            }
        } else if (target->flags_ & TypeFlagsIndexedAccess) {
            if (source->flags_ & TypeFlagsIndexedAccess) {
                result =
                    is_related_to(source->as_indexed_access_type()->object_type,
                                  target->as_indexed_access_type()->object_type, RecursionFlagsBoth, report_errors);
                if (result != TernaryFalse) {
                    result &=
                        is_related_to(source->as_indexed_access_type()->index_type,
                                      target->as_indexed_access_type()->index_type, RecursionFlagsBoth, report_errors);
                }
                if (result != TernaryFalse) return result;
                if (report_errors) original_error_chain = error_chain;
            }
            if (relation == this->c->assignable_relation || relation == this->c->comparable_relation) {
                auto object_type = target->as_indexed_access_type()->object_type;
                auto index_type = target->as_indexed_access_type()->index_type;
                auto base_object_type = this->c->get_base_constraint_or_type(object_type);
                auto base_index_type = this->c->get_base_constraint_or_type(index_type);
                if (!this->c->is_generic_object_type(base_object_type)
                    && !this->c->is_generic_index_type(base_index_type)) {
                    auto access_flags = AccessFlagsWriting
                        | (base_object_type != object_type ? AccessFlagsNoIndexSignatures : AccessFlags(0));
                    auto constraint = this->c->get_indexed_access_type_or_undefined(base_object_type, base_index_type,
                                                                                    access_flags, nullptr, nullptr);
                    if (constraint) {
                        if (report_errors && original_error_chain) restore_error_state(save_error_state);
                        result = is_related_to_ex(source, constraint, RecursionFlagsTarget, report_errors, nullptr,
                                                  intersection_state);
                        if (result != TernaryFalse) return result;
                        if (report_errors && original_error_chain && error_chain) {
                            if (chain_depth(original_error_chain) <= chain_depth(error_chain))
                                error_chain = original_error_chain;
                        }
                    }
                }
            }
            if (report_errors) original_error_chain = nullptr;
        } else if (target->flags_ & TypeFlagsIndex) {
            auto target_type = target->as_index_type()->target_;
            if (source->flags_ & TypeFlagsIndex) {
                result = is_related_to(target_type, source->as_index_type()->target_, RecursionFlagsBoth, false);
                if (result != TernaryFalse) return result;
            }
            if (is_tuple_type(target_type)) {
                result = is_related_to(source, this->c->get_known_keys_of_tuple_type(target_type), RecursionFlagsTarget,
                                       report_errors);
                if (result != TernaryFalse) return result;
            } else if (auto constraint = this->c->get_simplified_type_or_constraint(target_type)) {
                if (is_related_to(source,
                                  this->c->get_index_type_ex(
                                      constraint, target->as_index_type()->index_flags | IndexFlagsNoReducibleCheck),
                                  RecursionFlagsTarget, report_errors)
                    == TernaryTrue) {
                    return TernaryTrue;
                }
            } else if (this->c->is_generic_mapped_type(target_type)) {
                auto name_type = this->c->get_name_type_from_mapped_type(target_type);
                auto constraint_type = this->c->get_constraint_type_from_mapped_type(target_type);
                Type* target_keys{};
                if (name_type && this->c->is_mapped_type_with_keyof_constraint_declaration(target_type)) {
                    auto mapped_keys = this->c->get_apparent_mapped_type_keys(name_type, target_type);
                    target_keys = this->c->get_union_type(few<Type*>(mapped_keys, name_type));
                } else if (name_type) {
                    target_keys = name_type;
                } else {
                    target_keys = constraint_type;
                }
                if (is_related_to(source, target_keys, RecursionFlagsTarget, report_errors) == TernaryTrue)
                    return TernaryTrue;
            }
        } else if (target->flags_ & TypeFlagsConditional) {
            if (this->c->is_deeply_nested_type(target, target_stack, 10)) return TernaryMaybe;
            auto c = target->as_conditional_type();
            if (c->root->infer_type_parameters == nullptr && !this->c->is_distribution_dependent(c->root)
                && !((source->flags_ & TypeFlagsConditional) && source->as_conditional_type()->root == c->root)) {
                auto check_type = this->c->get_permissive_instantiation(c->check_type);
                auto skip_true =
                    !this->c->is_type_assignable_to(check_type, this->c->get_permissive_instantiation(c->extends_type));
                auto skip_false = !skip_true;
                if (skip_false) {
                    check_type = this->c->get_restrictive_instantiation(c->check_type);
                    skip_false = this->c->is_type_assignable_to(
                        check_type, this->c->get_restrictive_instantiation(c->extends_type));
                }
                if (skip_true) {
                    result = TernaryTrue;
                } else {
                    result = is_related_to_ex(source, this->c->get_true_type_from_conditional_type(target),
                                              RecursionFlagsTarget, false, nullptr, intersection_state);
                }
                if (result != TernaryFalse) {
                    if (skip_false) {
                        result &= TernaryTrue;
                    } else {
                        result &= is_related_to_ex(source, this->c->get_false_type_from_conditional_type(target),
                                                   RecursionFlagsTarget, false, nullptr, intersection_state);
                    }
                    if (result != TernaryFalse) return result;
                }
            }
        } else if (target->flags_ & TypeFlagsTemplateLiteral) {
            if (source->flags_ & TypeFlagsTemplateLiteral) {
                if (relation == this->c->comparable_relation) {
                    if (this->c->template_literal_types_definitely_unrelated(source->as_template_literal_type(),
                                                                             target->as_template_literal_type()))
                        return TernaryFalse;
                    return TernaryTrue;
                }
                this->c->instantiate_type(source, this->c->report_unreliable_mapper);
            }
            if (this->c->is_type_matched_by_template_literal_type(
                    source, target->as_template_literal_type(),
                    own([this](Type* a0, Type* a1, bool a2) mutable -> Ternary {
                        return is_related_to_worker(a0, a1, a2);
                    }))) {
                return TernaryTrue;
            }
        } else if (target->flags_ & TypeFlagsStringMapping) {
            if (!(source->flags_ & TypeFlagsStringMapping)) {
                if (this->c->is_member_of_string_mapping(source, target)) return TernaryTrue;
            }
        } else if (this->c->is_generic_mapped_type(target) && relation != this->c->identity_relation) {
            auto keys_remapped = target->as_mapped_type()->declaration->name_type != nullptr;
            auto template_type = this->c->get_template_type_from_mapped_type(target);
            if (auto modifiers = get_mapped_type_modifiers(target); !(modifiers & MappedTypeModifiersExcludeOptional)) {
                if (!keys_remapped && (template_type->flags_ & TypeFlagsIndexedAccess)
                    && template_type->as_indexed_access_type()->object_type == source
                    && template_type->as_indexed_access_type()->index_type
                        == this->c->get_type_parameter_from_mapped_type(target)) {
                    return TernaryTrue;
                }
                if (!this->c->is_generic_mapped_type(source)) {
                    Type* target_keys = keys_remapped ? this->c->get_name_type_from_mapped_type(target)
                                                      : this->c->get_constraint_type_from_mapped_type(target);
                    auto source_keys = this->c->get_index_type_ex(source, IndexFlagsNoIndexSignatures);
                    auto include_optional = (modifiers & MappedTypeModifiersIncludeOptional) != MappedTypeModifiers(0);
                    Type* filtered_by_applicability =
                        include_optional ? this->c->intersect_types(target_keys, source_keys) : nullptr;
                    if (include_optional && !(filtered_by_applicability->flags_ & TypeFlagsNever)
                        || !include_optional
                            && is_related_to(target_keys, source_keys, RecursionFlagsBoth, false) != TernaryFalse) {
                        auto template_type = this->c->get_template_type_from_mapped_type(target);
                        auto type_parameter = this->c->get_type_parameter_from_mapped_type(target);
                        auto non_null_component = this->c->extract_types_of_kind(template_type, ~TypeFlagsNullable);
                        if (!keys_remapped && (non_null_component->flags_ & TypeFlagsIndexedAccess)
                            && non_null_component->as_indexed_access_type()->index_type == type_parameter) {
                            result = is_related_to(source, non_null_component->as_indexed_access_type()->object_type,
                                                   RecursionFlagsTarget, report_errors);
                            if (result != TernaryFalse) return result;
                        } else {
                            auto indexing_type = type_parameter;
                            if (keys_remapped) indexing_type = or_else(filtered_by_applicability, target_keys);
                            else if (filtered_by_applicability)
                                indexing_type = this->c->get_intersection_type(
                                    few<Type*>(filtered_by_applicability, type_parameter));
                            auto indexed_access_type = this->c->get_indexed_access_type(source, indexing_type);
                            result =
                                is_related_to(indexed_access_type, template_type, RecursionFlagsBoth, report_errors);
                            if (result != TernaryFalse) return result;
                        }
                    }
                    original_error_chain = error_chain;
                    restore_error_state(save_error_state);
                }
            }
        }
        if (source->flags_ & TypeFlagsTypeVariable) {
            if (!(source->flags_ & TypeFlagsIndexedAccess) || !(target->flags_ & TypeFlagsIndexedAccess)) {
                auto constraint = this->c->get_constraint_of_type(source);
                if (!constraint) constraint = this->c->unknown_type;
                result = is_related_to_ex(constraint, target, RecursionFlagsSource, false, nullptr, intersection_state);
                if (result != TernaryFalse) return result;
                auto constraint_with_this = this->c->get_type_with_this_argument(constraint, source, false);
                result = is_related_to_ex(constraint_with_this, target, RecursionFlagsSource,
                                          report_errors && constraint != this->c->unknown_type
                                              && !(target->flags_ & source->flags_ & TypeFlagsTypeParameter),
                                          nullptr, intersection_state);
                if (result != TernaryFalse) return result;
                if (this->c->is_mapped_type_generic_indexed_access(source)) {
                    auto index_constraint =
                        this->c->get_constraint_of_type(source->as_indexed_access_type()->index_type);
                    if (index_constraint) {
                        result = is_related_to(this->c->get_indexed_access_type(
                                                   source->as_indexed_access_type()->object_type, index_constraint),
                                               target, RecursionFlagsSource, report_errors);
                        if (result != TernaryFalse) return result;
                    }
                }
            }
        } else if (source->flags_ & TypeFlagsIndex) {
            auto is_deferred_mapped_index =
                this->c->should_defer_index_type(source->as_index_type()->target_, source->as_index_type()->index_flags)
                && (source->as_index_type()->target_->object_flags_ & ObjectFlagsMapped);
            result = is_related_to(this->c->string_number_symbol_type, target, RecursionFlagsSource,
                                   report_errors && !is_deferred_mapped_index);
            if (result != TernaryFalse) return result;
            if (is_deferred_mapped_index) {
                auto mapped_type = source->as_index_type()->target_;
                auto name_type = this->c->get_name_type_from_mapped_type(mapped_type);
                Type* source_mapped_keys{};
                if (name_type && this->c->is_mapped_type_with_keyof_constraint_declaration(mapped_type))
                    source_mapped_keys = this->c->get_apparent_mapped_type_keys(name_type, mapped_type);
                else if (name_type) source_mapped_keys = name_type;
                else source_mapped_keys = this->c->get_constraint_type_from_mapped_type(mapped_type);
                result = is_related_to(source_mapped_keys, target, RecursionFlagsSource, report_errors);
                if (result != TernaryFalse) return result;
            }
        } else if (source->flags_ & TypeFlagsConditional) {
            if (this->c->is_deeply_nested_type(source, source_stack, 10)) return TernaryMaybe;
            if (target->flags_ & TypeFlagsConditional) {
                auto s = this->c->get_non_distributed_conditional_type(source);
                auto t = this->c->get_non_distributed_conditional_type(target);
                auto source_params = s->as_conditional_type()->root->infer_type_parameters;
                auto source_extends = s->as_conditional_type()->extends_type;
                TypeMapper* mapper{};
                if (len(source_params) != 0) {
                    auto ctx =
                        this->c->new_inference_context(source_params, nullptr, InferenceFlagsNone,
                                                       own([this](Type* a0, Type* a1, bool a2) mutable -> Ternary {
                                                           return is_related_to_worker(a0, a1, a2);
                                                       }));
                    this->c->infer_types(ctx->inferences, t->as_conditional_type()->extends_type, source_extends,
                                         InferencePriorityNoConstraints | InferencePriorityAlwaysStrict, false);
                    source_extends = this->c->instantiate_type(source_extends, ctx->mapper);
                    mapper = ctx->mapper;
                }
                if (this->c->is_type_identical_to(source_extends, t->as_conditional_type()->extends_type)
                    && (is_related_to(s->as_conditional_type()->check_type, t->as_conditional_type()->check_type,
                                      RecursionFlagsBoth, false)
                            != Ternary(0)
                        || is_related_to(t->as_conditional_type()->check_type, s->as_conditional_type()->check_type,
                                         RecursionFlagsBoth, false)
                            != Ternary(0))) {
                    auto true_type = this->c->instantiate_type(this->c->get_true_type_from_conditional_type(s), mapper);
                    result = is_related_to(true_type, this->c->get_true_type_from_conditional_type(t),
                                           RecursionFlagsBoth, report_errors);
                    if (result != TernaryFalse) {
                        auto false_type = this->c->get_false_type_from_conditional_type(s);
                        result &= is_related_to(false_type, this->c->get_false_type_from_conditional_type(t),
                                                RecursionFlagsBoth, report_errors);
                    }
                    if (result != TernaryFalse) return result;
                }
            }
            if (auto default_constraint = this->c->get_default_constraint_of_conditional_type(source)) {
                result = is_related_to(default_constraint, target, RecursionFlagsSource, report_errors);
                if (result != TernaryFalse) return result;
            }
            if (!(target->flags_ & TypeFlagsConditional) && this->c->has_non_circular_base_constraint(source)) {
                if (auto distributive_constraint = this->c->get_constraint_of_distributive_conditional_type(source)) {
                    restore_error_state(save_error_state);
                    result = is_related_to(distributive_constraint, target, RecursionFlagsSource, report_errors);
                    if (result != TernaryFalse) return result;
                }
            }
        } else if ((source->flags_ & TypeFlagsTemplateLiteral) && !(target->flags_ & TypeFlagsObject)) {
            if (!(target->flags_ & TypeFlagsTemplateLiteral)) {
                if (auto constraint = this->c->get_base_constraint_of_type(source);
                    constraint && constraint != source) {
                    result = is_related_to(constraint, target, RecursionFlagsSource, report_errors);
                    if (result != TernaryFalse) return result;
                }
            }
        } else if (source->flags_ & TypeFlagsStringMapping) {
            if (target->flags_ & TypeFlagsStringMapping) {
                if (source->as_string_mapping_type()->symbol_ != target->as_string_mapping_type()->symbol_)
                    return TernaryFalse;
                result = is_related_to(source->as_string_mapping_type()->target_,
                                       target->as_string_mapping_type()->target_, RecursionFlagsBoth, report_errors);
                if (result != TernaryFalse) return result;
            } else if (auto constraint = this->c->get_base_constraint_of_type(source)) {
                result = is_related_to(constraint, target, RecursionFlagsSource, report_errors);
                if (result != TernaryFalse) return result;
            }
        } else {
            if (relation != this->c->subtype_relation && relation != this->c->strict_subtype_relation
                && is_partial_mapped_type(target) && this->c->is_empty_object_type(source)) {
                return TernaryTrue;
            }
            if (this->c->is_generic_mapped_type(target)) {
                if (this->c->is_generic_mapped_type(source)) {
                    result = mapped_type_related_to(source, target, report_errors);
                    if (result != TernaryFalse) return result;
                }
                return TernaryFalse;
            }
            auto source_is_primitive = (source->flags_ & TypeFlagsPrimitive) != TypeFlags(0);
            if (relation != this->c->identity_relation) source = this->c->get_apparent_type(source);
            else if (this->c->is_generic_mapped_type(source)) return TernaryFalse;
            if ((source->object_flags_ & ObjectFlagsReference) && (target->object_flags_ & ObjectFlagsReference)
                && source->target() == target->target() && !is_tuple_type(source) && !this->c->is_marker_type(source)
                && !this->c->is_marker_type(target)) {
                if (this->c->is_empty_array_literal_type(source)) return TernaryTrue;
                auto variances = this->c->get_variances(source->target());
                if (len(variances) == 0) return TernaryUnknown;
                auto source_arguments = this->c->get_type_arguments(source);
                auto target_arguments = this->c->get_type_arguments(target);
                auto [variance_result, ok] =
                    relate_variances(source_arguments, target_arguments, variances, report_errors, intersection_state,
                                     save_error_state, &variance_check_failed, &original_error_chain);
                if (ok) return variance_result;
            } else if (this->c->is_array_type(target)
                       && (this->c->is_readonly_array_type(target)
                               && every_type(source, [=](Type* a0) { return this->c->is_array_or_tuple_type(a0); })
                           || every_type(source, is_mutable_tuple_type))) {
                if (relation == this->c->identity_relation) return TernaryFalse;
                auto source_element =
                    this->c->get_index_type_of_type_ex(source, this->c->number_type, this->c->any_type);
                auto target_element =
                    this->c->get_index_type_of_type_ex(target, this->c->number_type, this->c->any_type);
                return is_related_to(source_element, target_element, RecursionFlagsBoth, report_errors);
            } else if (is_generic_tuple_type(source) && is_tuple_type(target) && !is_generic_tuple_type(target)) {
                auto constraint = this->c->get_base_constraint_or_type(source);
                if (constraint != source) return is_related_to(constraint, target, RecursionFlagsSource, report_errors);
            } else if ((relation == this->c->subtype_relation || relation == this->c->strict_subtype_relation)
                       && this->c->is_empty_object_type(target) && (target->object_flags_ & ObjectFlagsFreshLiteral)
                       && !this->c->is_empty_object_type(source)) {
                return TernaryFalse;
            }
            if ((source->flags_ & (TypeFlagsObject | TypeFlagsIntersection)) && (target->flags_ & TypeFlagsObject)) {
                auto report_structural_errors =
                    report_errors && error_chain == save_error_state.error_chain && !source_is_primitive;
                result = properties_related_to(source, target, report_structural_errors, Collections::Set<Str>{}, false,
                                               intersection_state);
                if (result != TernaryFalse) {
                    result &= signatures_related_to(source, target, SignatureKindCall, report_structural_errors,
                                                    intersection_state);
                    if (result != TernaryFalse) {
                        result &= signatures_related_to(source, target, SignatureKindConstruct,
                                                        report_structural_errors, intersection_state);
                        if (result != TernaryFalse)
                            result &= index_signatures_related_to(source, target, source_is_primitive,
                                                                  report_structural_errors, intersection_state);
                    }
                }
                if (result != TernaryFalse) {
                    if (!variance_check_failed) return result;
                    if (original_error_chain) error_chain = original_error_chain;
                    else if (!error_chain) error_chain = save_error_state.error_chain;
                }
            }
            if ((source->flags_ & (TypeFlagsObject | TypeFlagsIntersection)) && (target->flags_ & TypeFlagsUnion)) {
                auto object_only_target = this->c->extract_types_of_kind(
                    target, (TypeFlagsObject | TypeFlagsIntersection) | TypeFlagsSubstitution);
                if (object_only_target->flags_ & TypeFlagsUnion) {
                    auto result = type_related_to_discriminated_type(source, object_only_target);
                    if (result != TernaryFalse) return result;
                }
            }
        }
        return TernaryFalse;
    }

    Ternary type_arguments_related_to(Slice<Type*> sources, Slice<Type*> targets, Slice<VarianceFlags> variances,
                                      bool report_errors, IntersectionState intersection_state) {
        if (len(sources) != len(targets) && relation == c->identity_relation) return TernaryFalse;
        auto length = min<int>(len(sources), len(targets));
        Ternary result = TernaryTrue;
        for (int i = 0; i < length; ++i) {
            VarianceFlags variance_flags = i < len(variances) ? variances[i] : VarianceFlagsCovariant;
            if (auto variance = variance_flags & VarianceFlagsVarianceMask; variance != VarianceFlagsIndependent) {
                auto s = sources[i];
                auto t = targets[i];
                Ternary related{};
                if (variance_flags & VarianceFlagsUnmeasurable) {
                    if (relation == c->identity_relation) related = is_related_to(s, t, RecursionFlagsBoth, false);
                    else related = c->compare_types_identical(s, t);
                } else {
                    if (len(c->variance_stack) != 0 && (variance_flags & VarianceFlagsUnreliable))
                        c->instantiate_type(s, c->report_unreliable_mapper);
                    if (variance == VarianceFlagsCovariant) {
                        related =
                            is_related_to_ex(s, t, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
                    } else if (variance == VarianceFlagsContravariant) {
                        related =
                            is_related_to_ex(t, s, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
                    } else if (variance == VarianceFlagsBivariant) {
                        related = is_related_to(t, s, RecursionFlagsBoth, false);
                        if (related == TernaryFalse)
                            related =
                                is_related_to_ex(s, t, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
                    } else {
                        related =
                            is_related_to_ex(s, t, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
                        if (related != TernaryFalse)
                            related &=
                                is_related_to_ex(t, s, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
                    }
                }
                if (related == TernaryFalse) return TernaryFalse;
                result &= related;
            }
        }
        return result;
    }

    Ternary mapped_type_related_to(Type* source, Type* target, bool report_errors) {
        auto modifiers_related = relation == c->comparable_relation
            || relation == c->identity_relation
                && get_mapped_type_modifiers(source) == get_mapped_type_modifiers(target)
            || relation != c->identity_relation
                && c->get_combined_mapped_type_optionality(source) <= c->get_combined_mapped_type_optionality(target);
        if (modifiers_related) {
            auto target_constraint = c->get_constraint_type_from_mapped_type(target);
            auto source_constraint = c->get_constraint_type_from_mapped_type(source);
            auto is_required = c->get_combined_mapped_type_optionality(source) < 0;
            source_constraint = c->instantiate_type(
                source_constraint, is_required ? c->report_unmeasurable_mapper : c->report_unreliable_mapper);
            if (auto result = is_related_to(target_constraint, source_constraint, RecursionFlagsBoth, report_errors);
                result != TernaryFalse) {
                auto type_parameter = c->get_type_parameter_from_mapped_type(source);
                auto mapper = new_simple_type_mapper(type_parameter, c->get_type_parameter_from_mapped_type(target));
                if (c->instantiate_type(c->get_name_type_from_mapped_type(source), mapper)
                    == c->instantiate_type(c->get_name_type_from_mapped_type(target), mapper)) {
                    auto template_type = c->instantiate_type(c->get_template_type_from_mapped_type(source), mapper);
                    return result
                        & is_related_to(template_type, c->get_template_type_from_mapped_type(target),
                                        RecursionFlagsBoth, report_errors);
                }
            }
        }
        return TernaryFalse;
    }

    Ternary type_related_to_discriminated_type(Type* source, Type* target) {
        auto source_properties = c->get_properties_of_type(source);
        auto source_properties_filtered = c->find_discriminant_properties(source_properties, target);
        if (len(source_properties_filtered) == 0) return TernaryFalse;
        int num_combinations = 1;
        for (auto source_property : source_properties_filtered) {
            num_combinations *= count_types(c->get_non_missing_type_of_symbol(source_property));
            if (num_combinations > 25 || num_combinations == 0) return TernaryFalse;
        }
        auto source_discriminant_types = make_slice<Slice<Type*>>(len(source_properties_filtered));
        Collections::Set<Str> excluded_properties{};
        for (auto [i, source_property] : enumerate(source_properties_filtered)) {
            source_discriminant_types[i] = c->get_non_missing_type_of_symbol(source_property)->distributed();
            excluded_properties.add(source_property->name());
        }
        auto combination = make_slice<Type*>(len(source_discriminant_types));
        auto matches = [&](Type* t) {
            for (auto [i, source_property] : enumerate(source_properties_filtered)) {
                auto target_property = c->get_property_of_type(t, source_property->name());
                if (!target_property) return false;
                if (source_property == target_property) continue;
                auto related = property_related_to(
                    source, target, source_property, target_property, [&](Symbol*) -> Type* { return combination[i]; },
                    false, IntersectionStateNone, c->strict_null_checks || relation == c->comparable_relation);
                if (related == TernaryFalse) return false;
            }
            return true;
        };
        Slice<Type*> matching_types{};
        for (int i = 0; i < num_combinations; ++i) {
            for (int j = len(source_discriminant_types) - 1, n = i; j >= 0; --j) {
                auto source_types = source_discriminant_types[j];
                combination[j] = source_types[n % len(source_types)];
                n /= len(source_types);
            }
            bool has_match = false;
            for (auto t : target->types()) {
                if (!matches(t)) continue;
                matching_types = append_if_unique<Type*>(matching_types, t);
                has_match = true;
            }
            if (!has_match) return TernaryFalse;
        }
        Ternary result = TernaryTrue;
        for (auto t : matching_types) {
            result &= properties_related_to(source, t, false, excluded_properties, false, IntersectionStateNone);
            if (result != TernaryFalse) {
                result &= signatures_related_to(source, t, SignatureKindCall, false, IntersectionStateNone);
                if (result != TernaryFalse) {
                    result &= signatures_related_to(source, t, SignatureKindConstruct, false, IntersectionStateNone);
                    if (result != TernaryFalse && !(is_tuple_type(source) && is_tuple_type(t)))
                        result &= index_signatures_related_to(source, t, false, false, IntersectionStateNone);
                }
            }
            if (result == TernaryFalse) return result;
        }
        return result;
    }

    Ternary properties_related_to(Type* source, Type* target, bool report_errors,
                                  Collections::Set<Str> excluded_properties, bool optionals_only,
                                  IntersectionState intersection_state) {
        if (relation == c->identity_relation) return properties_identical_to(source, target, excluded_properties);
        Ternary result = TernaryTrue;
        if (is_tuple_type(target)) {
            if (c->is_array_or_tuple_type(source)) {
                if (!target->target_tuple_type()->readonly
                    && (c->is_readonly_array_type(source)
                        || is_tuple_type(source) && source->target_tuple_type()->readonly)) {
                    return TernaryFalse;
                }
                auto source_arity = c->get_type_reference_arity(source);
                auto target_arity = c->get_type_reference_arity(target);
                bool source_rest =
                    !is_tuple_type(source) || (source->target_tuple_type()->combined_flags & ElementFlagsRest);
                auto target_has_rest_element =
                    (target->target_tuple_type()->combined_flags & ElementFlagsRest) != ElementFlags(0);
                auto target_has_variable_element =
                    (target->target_tuple_type()->combined_flags & ElementFlagsVariable) != ElementFlags(0);
                int source_min_length = is_tuple_type(source) ? source->target_tuple_type()->min_length : 0;
                auto target_min_length = target->target_tuple_type()->min_length;
                if (!source_rest && source_arity < target_min_length) {
                    if (report_errors)
                        report_error(Source_has_0_element_s_but_target_requires_1,
                                     Args(source_arity, target_min_length));
                    return TernaryFalse;
                }
                if (!target_has_variable_element && target_arity < source_min_length) {
                    if (report_errors)
                        report_error(Source_has_0_element_s_but_target_allows_only_1,
                                     Args(source_min_length, target_arity));
                    return TernaryFalse;
                }
                if (!target_has_variable_element && (source_rest || target_arity < source_arity)) {
                    if (report_errors) {
                        if (source_min_length < target_min_length)
                            report_error(Target_requires_0_element_s_but_source_may_have_fewer,
                                         Args(target_min_length));
                        else report_error(Target_allows_only_0_element_s_but_source_may_have_more, Args(target_arity));
                    }
                    return TernaryFalse;
                }
                auto source_type_arguments = c->get_type_arguments(source);
                auto target_type_arguments = c->get_type_arguments(target);
                auto target_start_count = get_start_element_count(target->target_tuple_type(), ElementFlagsNonRest);
                auto target_end_count = get_end_element_count(target->target_tuple_type(), ElementFlagsNonRest);
                auto can_exclude_discriminants = len(excluded_properties.m) != 0;
                for (int source_position = 0; source_position < source_arity; ++source_position) {
                    ElementFlags source_flags = is_tuple_type(source)
                        ? source->target_tuple_type()->element_infos[source_position].flags
                        : ElementFlagsRest;
                    auto source_position_from_end = source_arity - 1 - source_position;
                    int target_position{};
                    if (target_has_rest_element && source_position >= target_start_count) {
                        target_position = target_arity - 1 - min<int>(source_position_from_end, target_end_count);
                    } else {
                        if (source_position >= target_arity) {
                            if (report_errors)
                                report_error(Target_allows_only_0_element_s_but_source_may_have_more,
                                             Args(target_arity));
                            return TernaryFalse;
                        }
                        target_position = source_position;
                    }
                    ElementFlags target_flags = target_position >= 0
                        ? target->target_tuple_type()->element_infos[target_position].flags
                        : ElementFlagsNone;
                    if ((target_flags & ElementFlagsVariadic) && !(source_flags & ElementFlagsVariadic)) {
                        if (report_errors)
                            report_error(Source_provides_no_match_for_variadic_element_at_position_0_in_target,
                                         Args(target_position));
                        return TernaryFalse;
                    }
                    if ((source_flags & ElementFlagsVariadic) && !(target_flags & ElementFlagsVariable)) {
                        if (report_errors) {
                            report_error(
                                Variadic_element_at_position_0_in_source_does_not_match_element_at_position_1_in_target,
                                Args(source_position, target_position));
                        }
                        return TernaryFalse;
                    }
                    if ((target_flags & ElementFlagsRequired) && !(source_flags & ElementFlagsRequired)) {
                        if (report_errors)
                            report_error(Source_provides_no_match_for_required_element_at_position_0_in_target,
                                         Args(target_position));
                        return TernaryFalse;
                    }
                    if ((source_flags | target_flags) & ElementFlagsVariable) can_exclude_discriminants = false;
                    if (can_exclude_discriminants && excluded_properties.has(Strconv::itoa(source_position))) continue;
                    auto source_type =
                        c->remove_missing_type(source_type_arguments[source_position],
                                               (source_flags & target_flags & ElementFlagsOptional) != ElementFlags(0));
                    auto target_type = target_type_arguments[target_position];
                    Type* target_check_type{};
                    if ((source_flags & ElementFlagsVariadic) && (target_flags & ElementFlagsRest))
                        target_check_type = c->create_array_type(target_type);
                    else
                        target_check_type = c->remove_missing_type(
                            target_type, (target_flags & ElementFlagsOptional) != ElementFlags(0));
                    auto related = is_related_to_ex(source_type, target_check_type, RecursionFlagsBoth, report_errors,
                                                    nullptr, intersection_state);
                    if (related == TernaryFalse) {
                        if (report_errors && (target_arity > 1 || source_arity > 1)) {
                            if (target_has_rest_element && source_position >= target_start_count
                                && source_position_from_end >= target_end_count
                                && target_start_count != source_arity - target_end_count - 1) {
                                report_error(
                                    Type_at_positions_0_through_1_in_source_is_not_compatible_with_type_at_position_2_in_target,
                                    Args(target_start_count, source_arity - target_end_count - 1, target_position));
                            } else {
                                report_error(
                                    Type_at_position_0_in_source_is_not_compatible_with_type_at_position_1_in_target,
                                    Args(source_position, target_position));
                            }
                        }
                        return TernaryFalse;
                    }
                    result &= related;
                }
                return result;
            }
            if (target->target_tuple_type()->combined_flags & ElementFlagsVariable) return TernaryFalse;
        }
        auto require_optional_properties = (relation == c->subtype_relation || relation == c->strict_subtype_relation)
            && !is_object_literal_type(source) && !c->is_empty_array_literal_type(source) && !is_tuple_type(source);
        MatchedProperties matched;
        auto unmatched_property =
            c->get_unmatched_properties_worker(source, target, require_optional_properties, false, nullptr, &matched);
        if (unmatched_property) {
            if (report_errors && c->should_report_unmatched_property_error(source, target))
                report_unmatched_property(source, target, unmatched_property, require_optional_properties);
            return TernaryFalse;
        }
        if (is_object_literal_type(target)) {
            for (auto source_prop : exclude_properties(c->get_properties_of_type(source), excluded_properties)) {
                if (!c->get_property_of_object_type(target, source_prop->name())) {
                    if (report_errors)
                        report_error(Property_0_does_not_exist_on_type_1,
                                     Args{c->symbol_to_string(source_prop), c->type_to_string(target)});
                    return TernaryFalse;
                }
            }
        }
        auto properties = c->get_properties_of_type(target);
        auto numeric_names_only = is_tuple_type(source) && is_tuple_type(target);
        int next = 0;
        List<Symbol*, 32> common;
        c->common_properties(c->property_filter(source), exclude_properties(properties, excluded_properties), common);
        for (auto target_prop : common) {
            auto name = target_prop->name();
            auto source_prop = next < matched.n && matched[next].a == name.p ? matched[next++].b : nullptr;
            if (!(target_prop->flags() & SymbolFlagsPrototype) && (!numeric_names_only || rarely([=] {
                    return JsNum::is_numeric_literal_name(name) || name == "length";
                }))
                && (!optionals_only || (target_prop->flags() & SymbolFlagsOptional))) {
                if (!source_prop) source_prop = c->get_property_of_type(source, name);
                if (source_prop && source_prop != target_prop) {
                    auto related = property_related_to(
                        source, target, source_prop, target_prop,
                        [&](Symbol* a0) -> Type* { return c->get_non_missing_type_of_symbol(a0); }, report_errors,
                        intersection_state, relation == c->comparable_relation);
                    if (related == TernaryFalse) return TernaryFalse;
                    result &= related;
                }
            }
        }
        return result;
    }

    Ternary property_related_to(Type* source, Type* target, Symbol* source_prop, Symbol* target_prop,
                                Func<Type*(Symbol*)> get_type_of_source_property, bool report_errors,
                                IntersectionState intersection_state, bool skip_optional) {
        auto source_prop_flags = get_declaration_modifier_flags_from_symbol(source_prop);
        auto target_prop_flags = get_declaration_modifier_flags_from_symbol(target_prop);
        if ((source_prop_flags & ModifierFlagsPrivate) || (target_prop_flags & ModifierFlagsPrivate)) {
            if (source_prop->value_declaration() != target_prop->value_declaration()) {
                if (report_errors) {
                    if ((source_prop_flags & ModifierFlagsPrivate) && (target_prop_flags & ModifierFlagsPrivate)) {
                        report_error(Types_have_separate_declarations_of_a_private_property_0,
                                     Args(c->symbol_to_string(target_prop)));
                    } else {
                        auto source_is_private = bool(source_prop_flags & ModifierFlagsPrivate);
                        report_error(Property_0_is_private_in_type_1_but_not_in_type_2,
                                     Args{c->symbol_to_string(target_prop),
                                          c->type_to_string(source_is_private ? source : target),
                                          c->type_to_string(source_is_private ? target : source)});
                    }
                }
                return TernaryFalse;
            }
        } else if (target_prop_flags & ModifierFlagsProtected) {
            if (!c->is_valid_override_of(source_prop, target_prop)) {
                if (report_errors) {
                    auto source_type = or_else(c->get_declaring_class(source_prop), source);
                    auto target_type = or_else(c->get_declaring_class(target_prop), target);
                    report_error(Property_0_is_protected_but_type_1_is_not_a_class_derived_from_2,
                                 Args{c->symbol_to_string(target_prop), c->type_to_string(source_type),
                                      c->type_to_string(target_type)});
                }
                return TernaryFalse;
            }
        } else if (source_prop_flags & ModifierFlagsProtected) {
            if (report_errors) {
                report_error(
                    Property_0_is_protected_in_type_1_but_public_in_type_2,
                    Args{c->symbol_to_string(target_prop), c->type_to_string(source), c->type_to_string(target)});
            }
            return TernaryFalse;
        }
        if (relation == c->strict_subtype_relation && c->is_readonly_symbol(source_prop)
            && !c->is_readonly_symbol(target_prop))
            return TernaryFalse;
        auto related = is_property_symbol_type_related(source_prop, target_prop, get_type_of_source_property,
                                                       report_errors, intersection_state);
        if (related == TernaryFalse) {
            if (report_errors)
                report_error(Types_of_property_0_are_incompatible, Args(c->symbol_to_string(target_prop)));
            return TernaryFalse;
        }
        if (!skip_optional && (source_prop->flags() & SymbolFlagsOptional)
            && (target_prop->flags() & SymbolFlagsClassMember) && !(target_prop->flags() & SymbolFlagsOptional)) {
            if (report_errors) {
                report_error(
                    Property_0_is_optional_in_type_1_but_required_in_type_2,
                    Args{c->symbol_to_string(target_prop), c->type_to_string(source), c->type_to_string(target)});
            }
            return TernaryFalse;
        }
        return related;
    }

    Ternary is_property_symbol_type_related(Symbol* source_prop, Symbol* target_prop,
                                            Func<Type*(Symbol*)> get_type_of_source_property, bool report_errors,
                                            IntersectionState intersection_state) {
        auto target_is_optional = c->strict_null_checks && (target_prop->check_flags() & CheckFlagsPartial);
        auto effective_target =
            c->add_optionality_ex(c->get_non_missing_type_of_symbol(target_prop), false, target_is_optional);
        if (effective_target->flags_ & (relation == c->strict_subtype_relation ? TypeFlagsAny : TypeFlagsAnyOrUnknown))
            return TernaryTrue;
        auto effective_source = get_type_of_source_property(source_prop);
        return is_related_to_ex(effective_source, effective_target, RecursionFlagsBoth, report_errors, nullptr,
                                intersection_state);
    }

    void report_unmatched_property(Type* source, Type* target, Symbol* unmatched_property,
                                   bool require_optional_properties) {
        if (unmatched_property->value_declaration() && unmatched_property->value_declaration()->name()
            && is_private_identifier(unmatched_property->value_declaration()->name()) && source->symbol_
            && (source->symbol_->flags() & SymbolFlagsClass)) {
            auto private_identifier_description = unmatched_property->value_declaration()->name()->text();
            auto symbol_table_key =
                Binder::get_symbol_name_for_private_identifier(source->symbol_, private_identifier_description);
            if (c->get_property_of_type(source, symbol_table_key)) {
                report_error(
                    Property_0_in_type_1_refers_to_a_different_member_that_cannot_be_accessed_from_within_type_2,
                    Args{private_identifier_description, c->symbol_to_string(source->symbol_),
                         c->symbol_to_string(target->symbol_)});
                return;
            }
        }
        if (auto props = c->get_unmatched_properties(source, target, require_optional_properties, false);
            len(props) == 1) {
            auto [source_type, target_type] = c->get_type_names_for_error_display(source, target);
            auto prop_name = c->symbol_to_string(unmatched_property);
            report_error(Property_0_is_missing_in_type_1_but_required_in_type_2,
                         Args(prop_name, source_type, target_type));
            if (len(unmatched_property->declarations()) != 0)
                related_info.push(new_diagnostic_for_node(unmatched_property->declarations()[0], X_0_is_declared_here,
                                                          Args(prop_name)));
        } else if (try_elaborate_array_like_errors(source, target, false)) {
            auto [source_type, target_type] = c->get_type_names_for_error_display(source, target);
            if (len(props) > 5) {
                auto prop_names = Strings::join(
                    Core::map<Symbol*, Str>(props.to(4), [=](Symbol* a0) -> Str { return c->symbol_to_string(a0); }),
                    ", ");
                report_error(Type_0_is_missing_the_following_properties_from_type_1_Colon_2_and_3_more,
                             Args(source_type, target_type, prop_names, len(props) - 4));
            } else {
                auto prop_names = Strings::join(
                    Core::map<Symbol*, Str>(props, [=](Symbol* a0) -> Str { return c->symbol_to_string(a0); }), ", ");
                report_error(Type_0_is_missing_the_following_properties_from_type_1_Colon_2,
                             Args(source_type, target_type, prop_names));
            }
        }
    }

    bool try_elaborate_array_like_errors(Type* source, Type* target, bool report_errors) {
        if (is_tuple_type(source)) {
            if (source->target_tuple_type()->readonly && c->is_mutable_array_or_tuple(target)) {
                if (report_errors) {
                    report_error(The_type_0_is_readonly_and_cannot_be_assigned_to_the_mutable_type_1,
                                 Args{c->type_to_string(source), c->type_to_string(target)});
                }
                return false;
            }
            return c->is_array_or_tuple_type(target);
        }
        if (c->is_readonly_array_type(source) && c->is_mutable_array_or_tuple(target)) {
            if (report_errors) {
                report_error(The_type_0_is_readonly_and_cannot_be_assigned_to_the_mutable_type_1,
                             Args{c->type_to_string(source), c->type_to_string(target)});
            }
            return false;
        }
        if (is_tuple_type(target)) return c->is_array_type(source);
        return true;
    }

    void try_elaborate_errors_for_primitives_and_objects(Type* source, Type* target) {
        if (source == c->global_string_type && target == c->string_type
            || source == c->global_number_type && target == c->number_type
            || source == c->global_boolean_type && target == c->boolean_type
            || source == c->get_global_es_symbol_type() && target == c->es_symbol_type) {
            report_error(X_0_is_a_primitive_but_1_is_a_wrapper_object_Prefer_using_0_when_possible,
                         Args{c->type_to_string(target), c->type_to_string(source)});
        }
    }

    Ternary properties_identical_to(Type* source, Type* target, Collections::Set<Str> excluded_properties) {
        if (!(source->flags_ & TypeFlagsObject) || !(target->flags_ & TypeFlagsObject)) return TernaryFalse;
        auto source_properties = exclude_properties(c->get_properties_of_object_type(source), excluded_properties);
        auto target_properties = exclude_properties(c->get_properties_of_object_type(target), excluded_properties);
        if (len(source_properties) != len(target_properties)) return TernaryFalse;
        Ternary result = TernaryTrue;
        for (auto source_prop : source_properties) {
            auto target_prop = c->get_property_of_object_type(target, source_prop->name());
            if (!target_prop) return TernaryFalse;
            auto related = c->compare_properties(
                source_prop, target_prop,
                own([this](Type* a0, Type* a1) mutable -> Ternary { return is_related_to_simple(a0, a1); }));
            if (related == TernaryFalse) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Ternary signatures_related_to(Type* source, Type* target, SignatureKind kind, bool report_errors,
                                  IntersectionState intersection_state) {
        if (relation == c->identity_relation) return signatures_identical_to(source, target, kind);
        if (source == c->any_function_type) return TernaryTrue;
        if (target == c->any_function_type) return TernaryFalse;
        auto source_signatures = c->get_signatures_of_type(source, kind);
        auto target_signatures = c->get_signatures_of_type(target, kind);
        if (kind == SignatureKindConstruct && len(source_signatures) != 0 && len(target_signatures) != 0) {
            auto source_is_abstract = (source_signatures[0]->flags & SignatureFlagsAbstract) != SignatureFlags(0);
            auto target_is_abstract = (target_signatures[0]->flags & SignatureFlagsAbstract) != SignatureFlags(0);
            if (source_is_abstract && !target_is_abstract) {
                if (report_errors)
                    report_error(Cannot_assign_an_abstract_constructor_type_to_a_non_abstract_constructor_type,
                                 nullptr);
                return TernaryFalse;
            }
            if (!constructor_visibilities_are_compatible(source_signatures[0], target_signatures[0], report_errors))
                return TernaryFalse;
        }
        Ternary result = TernaryTrue;
        if ((source->object_flags_ & ObjectFlagsInstantiated) && (target->object_flags_ & ObjectFlagsInstantiated)
                && source->symbol_ == target->symbol_
            || (source->object_flags_ & ObjectFlagsReference) && (target->object_flags_ & ObjectFlagsReference)
                && source->target() == target->target()) {
            for (int i = 0; i < len(target_signatures); ++i) {
                auto related = signature_related_to(source_signatures[i], target_signatures[i], true, report_errors,
                                                    intersection_state);
                if (related == TernaryFalse) return TernaryFalse;
                result &= related;
            }
        } else if (len(source_signatures) == 1 && len(target_signatures) == 1) {
            auto erase_generics = relation == c->comparable_relation;
            result = signature_related_to(source_signatures[0], target_signatures[0], erase_generics, report_errors,
                                          intersection_state);
        } else {
            for (auto t : target_signatures) {
                {
                    auto save_error_state = get_error_state();
                    auto should_elaborate_errors = report_errors;
                    for (auto s : source_signatures) {
                        auto related = signature_related_to(s, t, true, should_elaborate_errors, intersection_state);
                        if (related != TernaryFalse) {
                            result &= related;
                            restore_error_state(save_error_state);
                            goto outer_continue;
                        }
                        should_elaborate_errors = false;
                    }
                    if (should_elaborate_errors)
                        report_error(Type_0_provides_no_match_for_the_signature_1,
                                     Args{c->type_to_string(source), c->signature_to_string(t)});
                    return TernaryFalse;
                }
            outer_continue:;
            }
        }
        return result;
    }

    bool constructor_visibilities_are_compatible(Signature* source_signature, Signature* target_signature,
                                                 bool report_errors) {
        if (!source_signature->declaration_ || !target_signature->declaration_) return true;
        auto source_accessibility =
            source_signature->declaration_->modifier_flags() & ModifierFlagsNonPublicAccessibilityModifier;
        auto target_accessibility =
            target_signature->declaration_->modifier_flags() & ModifierFlagsNonPublicAccessibilityModifier;
        if (target_accessibility == ModifierFlagsPrivate) return true;
        if (target_accessibility == ModifierFlagsProtected && source_accessibility != ModifierFlagsPrivate) return true;
        if (target_accessibility != ModifierFlagsProtected && source_accessibility == ModifierFlags(0)) return true;
        if (report_errors) {
            report_error(Cannot_assign_a_0_constructor_type_to_a_1_constructor_type,
                         Args(visibility_to_string(source_accessibility), visibility_to_string(target_accessibility)));
        }
        return false;
    }

    Ternary signature_related_to(Signature* source, Signature* target, bool erase, bool report_errors,
                                 IntersectionState intersection_state) {
        SignatureCheckMode check_mode = SignatureCheckModeNone;
        if (relation == c->subtype_relation) check_mode = SignatureCheckModeStrictTopSignature;
        else if (relation == c->strict_subtype_relation)
            check_mode = SignatureCheckModeStrictTopSignature | SignatureCheckModeStrictArity;
        if (erase) {
            source = c->get_erased_signature(source);
            target = c->get_erased_signature(target);
        }
        auto is_related_to_worker = [&](Type* source, Type* target, bool report_errors) -> Ternary {
            return is_related_to_ex(source, target, RecursionFlagsBoth, report_errors, nullptr, intersection_state);
        };
        return c->compare_signatures_related(
            source, target, check_mode, report_errors,
            [this](Message* a0, Slice<Any> a1) -> void { return report_error(a0, a1); }, is_related_to_worker,
            c->report_unreliable_mapper);
    }

    Ternary signatures_identical_to(Type* source, Type* target, SignatureKind kind) {
        auto source_signatures = c->get_signatures_of_type(source, kind);
        auto target_signatures = c->get_signatures_of_type(target, kind);
        if (len(source_signatures) != len(target_signatures)) return TernaryFalse;
        Ternary result = TernaryTrue;
        for (int i = 0; i < len(source_signatures); ++i) {
            auto related = c->compare_signatures_identical(
                source_signatures[i], target_signatures[i], false, false, false,
                [this](Type* a0, Type* a1) mutable -> Ternary { return is_related_to_simple(a0, a1); });
            if (related == Ternary(0)) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Ternary index_signatures_related_to(Type* source, Type* target, bool source_is_primitive, bool report_errors,
                                        IntersectionState intersection_state) {
        if (relation == c->identity_relation) return index_signatures_identical_to(source, target);
        auto index_infos = c->get_index_infos_of_type(target);
        auto target_has_string_index =
            Core::some(index_infos, [&](IndexInfo* info) { return info->key_type == c->string_type; });
        Ternary result = TernaryTrue;
        for (auto target_info : index_infos) {
            Ternary related{};
            if (relation != c->strict_subtype_relation && !source_is_primitive && target_has_string_index
                && (target_info->value_type->flags_ & TypeFlagsAny))
                related = TernaryTrue;
            else if (c->is_generic_mapped_type(source) && target_has_string_index)
                related = is_related_to(c->get_template_type_from_mapped_type(source), target_info->value_type,
                                        RecursionFlagsBoth, report_errors);
            else related = type_related_to_index_info(source, target_info, report_errors, intersection_state);
            if (related == TernaryFalse) return TernaryFalse;
            result &= related;
        }
        return result;
    }

    Ternary type_related_to_index_info(Type* source, IndexInfo* target_info, bool report_errors,
                                       IntersectionState intersection_state) {
        if (auto source_info = c->get_applicable_index_info(source, target_info->key_type))
            return index_info_related_to(source_info, target_info, report_errors, intersection_state);
        if (!(intersection_state & IntersectionStateSource)
            && (relation != c->strict_subtype_relation || (source->object_flags_ & ObjectFlagsFreshLiteral))
            && c->is_object_type_with_inferable_index(source)) {
            return members_related_to_index_info(source, target_info, report_errors, intersection_state);
        }
        if (report_errors) {
            report_error(Index_signature_for_type_0_is_missing_in_type_1,
                         Args{c->type_to_string(target_info->key_type), c->type_to_string(source)});
        }
        return TernaryFalse;
    }

    Ternary members_related_to_index_info(Type* source, IndexInfo* target_info, bool report_errors,
                                          IntersectionState intersection_state) {
        Ternary result = TernaryTrue;
        auto key_type = target_info->key_type;
        Slice<Symbol*> props = source->flags_ & TypeFlagsIntersection
            ? c->get_properties_of_union_or_intersection_type(source)
            : c->get_properties_of_object_type(source);
        for (auto prop : props) {
            if (is_ignored_jsx_property(source, prop)) continue;
            if (c->is_applicable_index_type(
                    c->get_literal_type_from_property(prop, TypeFlagsStringOrNumberLiteralOrUnique, false), key_type)) {
                auto prop_type = c->get_non_missing_type_of_symbol(prop);
                Type* t{};
                if (c->exact_optional_property_types || (prop_type->flags_ & TypeFlagsUndefined)
                    || key_type == c->number_type || !(prop->flags() & SymbolFlagsOptional)) {
                    t = prop_type;
                } else {
                    t = c->get_type_with_facts(prop_type, TypeFactsNEUndefined);
                }
                auto related = is_related_to_ex(t, target_info->value_type, RecursionFlagsBoth, report_errors, nullptr,
                                                intersection_state);
                if (related == TernaryFalse) {
                    if (report_errors)
                        report_error(Property_0_is_incompatible_with_index_signature, Args(c->symbol_to_string(prop)));
                    return TernaryFalse;
                }
                result &= related;
            }
        }
        for (auto info : c->get_index_infos_of_type(source)) {
            if (c->is_applicable_index_type(info->key_type, key_type)) {
                auto related = index_info_related_to(info, target_info, report_errors, intersection_state);
                if (!(related != Ternary(0))) return TernaryFalse;
                result &= related;
            }
        }
        return result;
    }

    Ternary index_info_related_to(IndexInfo* source_info, IndexInfo* target_info, bool report_errors,
                                  IntersectionState intersection_state) {
        auto related = is_related_to_ex(source_info->value_type, target_info->value_type, RecursionFlagsBoth,
                                        report_errors, nullptr, intersection_state);
        if (related == TernaryFalse && report_errors) {
            if (source_info->key_type == target_info->key_type) {
                report_error(X_0_index_signatures_are_incompatible, Args(c->type_to_string(source_info->key_type)));
            } else {
                report_error(X_0_and_1_index_signatures_are_incompatible,
                             Args{c->type_to_string(source_info->key_type), c->type_to_string(target_info->key_type)});
            }
        }
        return related;
    }

    Ternary index_signatures_identical_to(Type* source, Type* target) {
        auto source_infos = c->get_index_infos_of_type(source);
        auto target_infos = c->get_index_infos_of_type(target);
        if (len(source_infos) != len(target_infos)) return TernaryFalse;
        for (auto target_info : target_infos) {
            auto source_info = c->get_index_info_of_type(source, target_info->key_type);
            if (!(source_info
                  && is_related_to(source_info->value_type, target_info->value_type, RecursionFlagsBoth, false)
                      != TernaryFalse
                  && source_info->is_readonly == target_info->is_readonly)) {
                return TernaryFalse;
            }
        }
        return TernaryTrue;
    }

    COLD void report_error_results(Type* original_source, Type* original_target, Type* source, Type* target,
                                   Message* head_message) {
        auto source_has_base = c->get_single_base_for_non_augmenting_subtype(original_source) != nullptr;
        auto target_has_base = c->get_single_base_for_non_augmenting_subtype(original_target) != nullptr;
        if (original_source->alias || source_has_base) source = original_source;
        if (original_target->alias || target_has_base) target = original_target;
        if ((source->flags_ & TypeFlagsObject) && (target->flags_ & TypeFlagsObject))
            try_elaborate_array_like_errors(source, target, true);
        if ((source->flags_ & TypeFlagsObject) && (target->flags_ & TypeFlagsPrimitive)) {
            try_elaborate_errors_for_primitives_and_objects(source, target);
        } else if (source->symbol_ && (source->flags_ & TypeFlagsObject) && c->global_object_type == source) {
            report_error(The_Object_type_is_assignable_to_very_few_other_types_Did_you_mean_to_use_the_any_type_instead,
                         nullptr);
        } else if ((source->object_flags_ & ObjectFlagsJsxAttributes) && (target->flags_ & TypeFlagsIntersection)) {
            auto target_types = target->types();
            auto intrinsic_attributes = c->get_jsx_type(jsx_names.intrinsic_attributes, error_node);
            auto intrinsic_class_attributes = c->get_jsx_type(jsx_names.intrinsic_class_attributes, error_node);
            if (!c->is_error_type(intrinsic_attributes) && !c->is_error_type(intrinsic_class_attributes)
                && (Slices::contains(target_types, intrinsic_attributes)
                    || Slices::contains(target_types, intrinsic_class_attributes))) {
                return;
            }
        } else if ((original_target->flags_ & TypeFlagsIntersection)
                   && (original_target->object_flags_ & ObjectFlagsIsNeverIntersection)) {
            auto message =
                The_intersection_0_was_reduced_to_never_because_property_1_has_conflicting_types_in_some_constituents;
            auto prop = Core::find(c->get_properties_of_union_or_intersection_type(original_target),
                                   [=](Symbol* a0) { return c->is_discriminant_with_never_type(a0); });
            if (!prop) {
                message =
                    The_intersection_0_was_reduced_to_never_because_property_1_exists_in_multiple_constituents_and_is_private_in_some;
                prop = Core::find(c->get_properties_of_union_or_intersection_type(original_target),
                                  is_conflicting_private_property);
            }
            if (prop)
                report_error(message,
                             Args{c->type_to_string_ex(original_target, nullptr, Nodebuilder::FlagsNoTypeReduction),
                                  c->symbol_to_string(prop)});
        }
        report_relation_error(head_message, source, target);
        if ((source->flags_ & TypeFlagsTypeParameter) && source->symbol_ && len(source->symbol_->declarations()) != 0
            && !c->get_constraint_of_type(source)) {
            auto synthetic_param = c->clone_type_parameter(source);
            synthetic_param->as_type_parameter()->constraint =
                c->instantiate_type(target, new_simple_type_mapper(source, synthetic_param));
            if (c->has_non_circular_base_constraint(synthetic_param)) {
                auto target_constraint_string = c->type_to_string(target);
                related_info.push(new_diagnostic_for_node(source->symbol_->declarations()[0],
                                                          This_type_parameter_might_need_an_extends_0_constraint,
                                                          Args(target_constraint_string)));
            }
        }
    }

    COLD void report_relation_error(Message* message, Type* source, Type* target) {
        auto [source_type, target_type] = c->get_type_names_for_error_display(source, target);
        auto generalized_source = source;
        auto generalized_source_type = source_type;
        if (!(target->flags_ & TypeFlagsNever) && is_literal_type(source)
            && !c->type_could_have_top_level_singleton_types(target)) {
            generalized_source = c->get_base_type_of_literal_type(source);
            generalized_source_type = c->get_type_name_for_error_display(generalized_source);
        }
        TypeFlags target_flags{};
        if ((target->flags_ & TypeFlagsIndexedAccess) && !(source->flags_ & TypeFlagsIndexedAccess))
            target_flags = target->as_indexed_access_type()->object_type->flags_;
        else target_flags = target->flags_;
        if ((target_flags & TypeFlagsTypeParameter) && target != c->marker_super_type_for_check
            && target != c->marker_sub_type_for_check) {
            auto constraint = c->get_base_constraint_of_type(target);
            if (is_distributed_type_parameter(target)
                && c->is_type_assignable_to(generalized_source, target->as_type_parameter()->constraint)) {
                report_error(X_0_is_only_assignable_to_the_non_distributed_1_but_1_has_been_distributed_here,
                             Args(generalized_source_type, target_type));
            } else if (constraint && c->is_type_assignable_to(generalized_source, constraint)) {
                report_error(
                    X_0_is_assignable_to_the_constraint_of_type_1_but_1_could_be_instantiated_with_a_different_subtype_of_constraint_2,
                    Args(generalized_source_type, target_type, c->type_to_string(constraint)));
            } else if (constraint && c->is_type_assignable_to(source, constraint)) {
                report_error(
                    X_0_is_assignable_to_the_constraint_of_type_1_but_1_could_be_instantiated_with_a_different_subtype_of_constraint_2,
                    Args(source_type, target_type, c->type_to_string(constraint)));
            } else {
                error_chain = nullptr;
                report_error(X_0_could_be_instantiated_with_an_arbitrary_type_which_could_be_unrelated_to_1,
                             Args(target_type, generalized_source_type));
            }
        }
        if (!message) {
            if (relation == c->comparable_relation) {
                message = Type_0_is_not_comparable_to_type_1;
            } else if (source_type == target_type) {
                message =
                    Type_0_is_not_assignable_to_type_1_Two_different_types_with_this_name_exist_but_they_are_unrelated;
            } else if (c->exact_optional_property_types
                       && len(c->get_exact_optional_unassignable_properties(source, target)) != 0) {
                message =
                    Type_0_is_not_assignable_to_type_1_with_exactOptionalPropertyTypes_Colon_true_Consider_adding_undefined_to_the_types_of_the_target_s_properties;
            } else {
                if ((source->flags_ & TypeFlagsStringLiteral) && (target->flags_ & TypeFlagsUnion)) {
                    if (auto suggested_type =
                            c->get_suggested_type_for_nonexistent_string_literal_type(source, target)) {
                        report_error(Type_0_is_not_assignable_to_type_1_Did_you_mean_2,
                                     Args(generalized_source_type, target_type, c->type_to_string(suggested_type)));
                        return;
                    }
                }
                message = Type_0_is_not_assignable_to_type_1;
            }
        } else if (message == Argument_of_type_0_is_not_assignable_to_parameter_of_type_1
                   && c->exact_optional_property_types
                   && len(c->get_exact_optional_unassignable_properties(source, target)) > 0) {
            message =
                Argument_of_type_0_is_not_assignable_to_parameter_of_type_1_with_exactOptionalPropertyTypes_Colon_true_Consider_adding_undefined_to_the_types_of_the_target_s_properties;
        }
        auto inner = get_chain_message(0);
        if (inner == Object_literal_may_only_specify_known_properties_and_0_does_not_exist_in_type_1
            || inner
                == Object_literal_may_only_specify_known_properties_but_0_does_not_exist_in_type_1_Did_you_mean_to_write_2) {
            return;
        } else if (inner == Excessive_complexity_comparing_types_0_and_1
                   || inner == The_type_0_is_readonly_and_cannot_be_assigned_to_the_mutable_type_1) {
            if (chain_args_match(Args(generalized_source_type, target_type))) return;
        } else if (inner == Property_0_is_missing_in_type_1_but_required_in_type_2) {
            if (!is_conversion_or_interface_implementation_message(message)
                && chain_args_match(Args(nullptr, generalized_source_type, target_type)))
                return;
        } else if (inner == Type_0_is_missing_the_following_properties_from_type_1_Colon_2_and_3_more
                   || inner == Type_0_is_missing_the_following_properties_from_type_1_Colon_2) {
            if (!is_conversion_or_interface_implementation_message(message)
                && chain_args_match(Args(generalized_source_type, target_type)))
                return;
        }
        report_error(message, Args(generalized_source_type, target_type));
    }

    COLD void report_error(Message* message, Slice<Any> args) {
        if (message == Types_of_property_0_are_incompatible) {
            auto inner = get_chain_message(0);
            if (inner == Object_literal_may_only_specify_known_properties_and_0_does_not_exist_in_type_1
                || inner
                    == Object_literal_may_only_specify_known_properties_but_0_does_not_exist_in_type_1_Did_you_mean_to_write_2) {
                return;
            }
            Str arg{};
            auto return_message = get_chain_message(1);
            if (return_message == Call_signatures_with_no_arguments_have_incompatible_return_types_0_and_1)
                arg = get_property_name_arg(args[0]) + "()";
            else if (return_message == Construct_signatures_with_no_arguments_have_incompatible_return_types_0_and_1)
                arg = Str("new ") + get_property_name_arg(args[0]) + "()";
            else if (return_message == Call_signature_return_types_0_and_1_are_incompatible)
                arg = get_property_name_arg(args[0]) + "(...)";
            else if (return_message == Construct_signature_return_types_0_and_1_are_incompatible)
                arg = Str("new ") + get_property_name_arg(args[0]) + "(...)";
            if (arg != "") {
                message = The_types_returned_by_0_are_incompatible_between_these_types;
                args[0] = Any(arg);
                error_chain = error_chain->next->next;
            }
            auto cause = get_chain_message(1);
            if (cause == Types_of_property_0_are_incompatible
                || cause == The_types_of_0_are_incompatible_between_these_types
                || cause == The_types_returned_by_0_are_incompatible_between_these_types) {
                auto head = get_property_name_arg(args[0]);
                auto tail = get_property_name_arg(error_chain->next->args[0]);
                auto arg = add_to_dotted_name(head, tail);
                error_chain = error_chain->next->next;
                if (message == Types_of_property_0_are_incompatible)
                    message = The_types_of_0_are_incompatible_between_these_types;
                report_error(message, Args(arg));
                return;
            }
        }
        error_chain = create(ErrorChain{.next = error_chain, .message = message, .args = args});
    }

    Message* get_chain_message(int index) {
        auto e = error_chain;
        while (true) {
            if (!e) return nullptr;
            if (index == 0) return e->message;
            e = e->next;
            --index;
        }
    }

    bool chain_args_match(Slice<Any> args) {
        for (auto [i, a] : enumerate(args))
            if (a != nullptr && a != error_chain->args[i]) return false;
        return true;
    }
};

}
