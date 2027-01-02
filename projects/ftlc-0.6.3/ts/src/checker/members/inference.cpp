// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.
// The cache of inferences follows tsc-rs, Copyright (c) 2026 T3 Tools Inc., licensed under MIT.

InferenceState* get_inference_state() {
    auto n = freeinference_state;
    if (!n) n = create<InferenceState>();
    freeinference_state = n->next;
    return n;
}

void put_inference_state(InferenceState* n) {
    n->visited.clear_();
    *n = InferenceState{
        .inferences = n->inferences.to(0), .visited = n->visited, .source_stack = n->source_stack.to(0),
        .target_stack = n->target_stack.to(0), .calls = n->calls.to(0), .next = freeinference_state};
    freeinference_state = n;
}

void infer_types(Slice<InferenceInfo*> inferences, Type* original_source, Type* original_target,
                 InferencePriority priority, bool contravariant) {
    auto n = get_inference_state();
    n->inferences = inferences;
    n->original_source = original_source;
    n->original_target = original_target;
    n->priority = priority;
    n->inference_priority = InferencePriorityMaxValue;
    n->contravariant = contravariant;
    if (original_target->long_inference) infer_from_types_once(n);
    else infer_from_types_first(n);
    put_inference_state(n);
}

void infer_from_types_first(InferenceState* n) {
    auto start = inference_steps;
    infer_from_types(n, n->original_source, n->original_target);
    if (inference_steps - start >= 16) n->original_target->long_inference = true;
}

void infer_from_types_once(InferenceState* n) {
    KeyBuilder b{};
    b.write(u64(n->original_source->id) << 32 | n->original_target->id);
    b.write(u64(n->priority) << 1 | u64(n->contravariant));
    List<InferenceInfo, 4> before;
    for (auto info : n->inferences) {
        b.write_type(info->type_parameter);
        b.write_types(info->candidates);
        b.write_types(info->contra_candidates);
        b.write(u64(u32(info->implied_arity)) << 32 | u64(info->priority) << 2 | u64(info->top_level) << 1
                | u64(info->is_fixed));
        before.push(*info);
    }
    auto key = b.hash();
    if (auto [after, ok] = inference_walks.find(key); ok) {
        if (after == nullptr) return;
        for (auto [i, info] : enumerate(n->inferences)) {
            info->candidates = after[i].candidates;
            info->contra_candidates = after[i].contra_candidates;
            info->priority = after[i].priority;
            info->top_level = after[i].top_level;
        }
        clear_cached_inferences(n->inferences);
        return;
    }
    auto start = work_done();
    auto save_reliability_flags = reliability_flags;
    reliability_flags = RelationComparisonResult(0);
    infer_from_types(n, n->original_source, n->original_target);
    bool final = work_done() == start && unfinished == 0 && reliability_flags == RelationComparisonResult(0)
        && every(type_resolutions, [](TypeResolution r) { return r.result; });
    reliability_flags |= save_reliability_flags;
    if (!final) return;
    bool changed = false;
    Slice<InferenceInfo> after{};
    for (auto [i, info] : enumerate(n->inferences)) {
        changed |= info->candidates.n != before[i].candidates.n
            || info->contra_candidates.n != before[i].contra_candidates.n || info->priority != before[i].priority
            || info->top_level != before[i].top_level;
        after.push(*info);
    }
    inference_walks.set(key, changed ? after : nullptr);
}

void infer_from_types(InferenceState* n, Type* source, Type* target) {
    ++inference_steps;
    if (!could_contain_type_variables(target) || is_no_infer_type(target)) return;
    if (source == wildcard_type || source == blocked_string_type) {
        ++inference_questions;
        auto save_propagation_type = n->propagation_type;
        n->propagation_type = source;
        infer_from_types(n, target, target);
        n->propagation_type = save_propagation_type;
        return;
    }
    if (source->alias && target->alias && source->alias->symbol_ == target->alias->symbol_) {
        if (len(source->alias->type_arguments_) != 0 || len(target->alias->type_arguments_) != 0)
            invoke_once(n, source, target, InferenceActionAliasArguments);
        return;
    }
    if (source == target && (source->flags_ & TypeFlagsUnionOrIntersection)) {
        for (auto t : source->types()) infer_from_types(n, t, t);
        return;
    }
    if (target->flags_ & TypeFlagsUnion) {
        auto only = few<Type*>(source);
        Slice<Type*> source_types = source->flags_ & TypeFlagsUnion ? source->types() : Slice<Type*>(only);
        auto [temp_sources, temp_targets] = infer_from_matching_types(
            n, source_types, target->types(),
            [](Checker* s_, Type* a0, Type* a1) { return s_->is_type_or_base_identical_to(a0, a1); }, false);
        auto [sources, targets] = infer_from_matching_types(
            n, temp_sources, temp_targets,
            [](Checker* s_, Type* a0, Type* a1) { return s_->is_type_closely_matched_by(a0, a1); }, true);
        if (len(targets) == 0) return;
        target = len(targets) == len(target->types()) ? get_union_of_its_types(target) : get_union_type(targets);
        if (len(sources) == 0) {
            infer_with_priority(n, source, target, InferencePriorityNakedTypeVariable);
            return;
        }
        source = (source->flags_ & TypeFlagsUnion) && len(sources) == len(source->types())
            ? get_union_of_its_types(source)
            : get_union_type(sources);
    } else if ((target->flags_ & TypeFlagsIntersection)
               && !every(target->types(), [this](Type* a0) { return is_non_generic_object_type(a0); })) {
        if (!(source->flags_ & TypeFlagsUnion)) {
            auto only = few<Type*>(source);
            Slice<Type*> source_types = source->flags_ & TypeFlagsIntersection ? source->types() : Slice<Type*>(only);
            auto [sources, targets] = infer_from_matching_types(
                n, source_types, target->types(),
                [](Checker* s_, Type* a0, Type* a1) { return s_->is_type_identical_to(a0, a1); }, false);
            if (len(sources) == 0 || len(targets) == 0) return;
            source = get_intersection_type(sources);
            target = get_intersection_type(targets);
        }
    }
    if (target->flags_ & (TypeFlagsIndexedAccess | TypeFlagsSubstitution)) {
        if (is_no_infer_type(target)) return;
        target = get_actual_type_variable(target);
    }
    if (target->flags_ & TypeFlagsTypeVariable) {
        ++inference_questions;
        if (is_from_inference_blocked_source(source)) return;
        if (auto inference = get_inference_info_for_type(n, target)) {
            if ((source->object_flags_ & ObjectFlagsNonInferrableType) || source == non_inferrable_any_type) return;
            if (!inference->is_fixed) {
                auto candidate = or_else(n->propagation_type, source);
                if (candidate == blocked_string_type) return;
                if (n->priority < inference->priority) {
                    inference->candidates = nullptr;
                    inference->contra_candidates = nullptr;
                    inference->top_level = true;
                    inference->priority = n->priority;
                }
                if (n->priority == inference->priority) {
                    if (n->contravariant && !n->bivariant) {
                        if (!Slices::contains(inference->contra_candidates, candidate)) {
                            inference->contra_candidates.push(candidate);
                            clear_cached_inferences(n->inferences);
                        }
                    } else if (!Slices::contains(inference->candidates, candidate)) {
                        inference->candidates.push(candidate);
                        clear_cached_inferences(n->inferences);
                    }
                }
                if (!(n->priority & InferencePriorityReturnType) && (target->flags_ & TypeFlagsTypeParameter)
                    && inference->top_level && !is_type_parameter_at_top_level(n->original_target, target, 0)) {
                    inference->top_level = false;
                    clear_cached_inferences(n->inferences);
                }
            }
            n->inference_priority = min<InferencePriority>(n->inference_priority, n->priority);
            return;
        }
        if (auto simplified = get_simplified_type(target, false); simplified != target) {
            infer_from_types(n, source, simplified);
        } else if (target->flags_ & TypeFlagsIndexedAccess) {
            auto index_type = get_simplified_type(target->as_indexed_access_type()->index_type, false);
            if (index_type->flags_ & TypeFlagsInstantiable) {
                auto simplified = distribute_index_over_object_type(
                    get_simplified_type(target->as_indexed_access_type()->object_type, false), index_type, false);
                if (simplified && simplified != target) infer_from_types(n, source, simplified);
            }
        }
    }
    if ((source->object_flags_ & ObjectFlagsReference) && (target->object_flags_ & ObjectFlagsReference)
        && (source->as_type_reference()->target_ == target->as_type_reference()->target_
            || is_array_type(source) && is_array_type(target))
        && !(source->as_type_reference()->node && target->as_type_reference()->node)) {
        invoke_once(n, source, target, InferenceActionReferenceArguments);
    } else if ((source->flags_ & TypeFlagsIndex) && (target->flags_ & TypeFlagsIndex)) {
        infer_from_contravariant_types(n, source->as_index_type()->target_, target->as_index_type()->target_);
    } else if ((is_literal_type(source) || (source->flags_ & TypeFlagsString)) && (target->flags_ & TypeFlagsIndex)) {
        auto empty = create_empty_object_type_from_string_literal(source);
        infer_from_contravariant_types_with_priority(n, empty, target->as_index_type()->target_,
                                                     InferencePriorityLiteralKeyof);
    } else if ((source->flags_ & TypeFlagsIndexedAccess) && (target->flags_ & TypeFlagsIndexedAccess)) {
        infer_from_types(n, source->as_indexed_access_type()->object_type,
                         target->as_indexed_access_type()->object_type);
        infer_from_types(n, source->as_indexed_access_type()->index_type, target->as_indexed_access_type()->index_type);
    } else if ((source->flags_ & TypeFlagsStringMapping) && (target->flags_ & TypeFlagsStringMapping)) {
        if (source->symbol_ == target->symbol_)
            infer_from_types(n, source->as_string_mapping_type()->target_, target->as_string_mapping_type()->target_);
    } else if (source->flags_ & TypeFlagsSubstitution) {
        infer_from_types(n, source->as_substitution_type()->base_type, target);
        infer_with_priority(n, get_substitution_intersection(source), target, InferencePrioritySubstituteSource);
    } else if (target->flags_ & TypeFlagsConditional) {
        invoke_once(n, source, target, InferenceActionConditionalType);
    } else if (target->flags_ & TypeFlagsUnionOrIntersection) {
        infer_to_multiple_types(n, source, target->types(), target->flags_);
    } else if (source->flags_ & TypeFlagsUnion) {
        for (auto source_type : source->types()) infer_from_types(n, source_type, target);
    } else if (target->flags_ & TypeFlagsTemplateLiteral) {
        infer_to_template_literal_type(n, source, target->as_template_literal_type());
    } else {
        source = get_reduced_type(source);
        if (is_generic_mapped_type(source) && is_generic_mapped_type(target))
            invoke_once(n, source, target, InferenceActionMappedTypes);
        if (!((n->priority & InferencePriorityNoConstraints)
              && (source->flags_ & (TypeFlagsIntersection | TypeFlagsInstantiable)))) {
            auto apparent_source = get_apparent_type(source);
            if (apparent_source != source && !(apparent_source->flags_ & (TypeFlagsObject | TypeFlagsIntersection))) {
                infer_from_types(n, apparent_source, target);
                return;
            }
            source = apparent_source;
        }
        if (source->flags_ & (TypeFlagsObject | TypeFlagsIntersection))
            invoke_once(n, source, target, InferenceActionObjectTypes);
    }
}

Type* get_union_of_its_types(Type* t) {
    auto key = CachedTypeKey{.kind = CachedTypeKindUnionOfItsTypes, .type_id = t->id};
    auto result = cached_types[key];
    if (!result) {
        result = get_union_type(t->types());
        cached_types.set(key, result);
    }
    return result;
}

void infer_from_alias_type_arguments(InferenceState* n, Type* source, Type* target) {
    auto params = type_alias_links.get(source->alias->symbol_)->type_parameters;
    auto node_is_in_js_file = is_in_js_file(source->alias->symbol_->value_declaration());
    auto source_types = fill_missing_type_arguments(source->alias->type_arguments_, params, node_is_in_js_file);
    auto target_types = fill_missing_type_arguments(target->alias->type_arguments_, params, node_is_in_js_file);
    infer_from_type_arguments(n, source_types, target_types, get_alias_variances(source->alias->symbol_));
}

void infer_from_reference_type_arguments(InferenceState* n, Type* source, Type* target) {
    auto source_types = get_type_arguments(source);
    auto target_types = get_type_arguments(target);
    infer_from_type_arguments(n, source_types, target_types, get_variances(source->as_type_reference()->target_));
}

void infer_from_type_arguments(InferenceState* n, Slice<Type*> source_types, Slice<Type*> target_types,
                               Slice<VarianceFlags> variances) {
    for (int i = 0; i < min<int>(len(source_types), len(target_types)); ++i)
        if (i < len(variances) && (variances[i] & VarianceFlagsVarianceMask) == VarianceFlagsContravariant)
            infer_from_contravariant_types(n, source_types[i], target_types[i]);
        else infer_from_types(n, source_types[i], target_types[i]);
}

void infer_with_priority(InferenceState* n, Type* source, Type* target, InferencePriority new_priority) {
    auto save_priority = n->priority;
    n->priority |= new_priority;
    infer_from_types(n, source, target);
    n->priority = save_priority;
}

void infer_from_contravariant_types_with_priority(InferenceState* n, Type* source, Type* target,
                                                  InferencePriority new_priority) {
    auto save_priority = n->priority;
    n->priority |= new_priority;
    infer_from_contravariant_types(n, source, target);
    n->priority = save_priority;
}

void infer_from_contravariant_types(InferenceState* n, Type* source, Type* target) {
    n->contravariant = !n->contravariant;
    infer_from_types(n, source, target);
    n->contravariant = !n->contravariant;
}

void infer_from_contravariant_types_if_strict_function_types(InferenceState* n, Type* source, Type* target) {
    if (strict_function_types || (n->priority & InferencePriorityAlwaysStrict))
        infer_from_contravariant_types(n, source, target);
    else infer_from_types(n, source, target);
}

void infer_by_action(InferenceState* n, Type* source, Type* target, InferenceAction action) {
    switch (action) {
        case InferenceActionAliasArguments: return infer_from_alias_type_arguments(n, source, target);
        case InferenceActionReferenceArguments: return infer_from_reference_type_arguments(n, source, target);
        case InferenceActionConditionalType: return infer_to_conditional_type(n, source, target);
        case InferenceActionMappedTypes: return infer_from_generic_mapped_types(n, source, target);
        case InferenceActionObjectTypes: return infer_from_object_types(n, source, target);
    }
}

void infer(InferenceState* n, Type* source, Type* target, InferenceAction action) {
    auto priority =
        InferencePriority(n->priority & ~InferencePriorityReturnType);
    KeyBuilder b{};
    b.write(u64(source->id) << 32 | target->id);
    b.write(u64(u32(priority)) << 5 | u64(action) << 2 | u64(n->contravariant) << 1 | u64(n->bivariant));
    auto key = b.hash();
    if (target->kept_inference) {
        if (auto [calls, ok] = inference_actions.find(key); ok) {
            auto saved = InferenceCall{nullptr, nullptr, n->priority, action, n->contravariant, n->bivariant};
            auto first = len(n->calls);
            for (auto& call : calls) {
                n->priority =
                    call.priority & ~InferencePriorityReturnType | saved.priority & InferencePriorityReturnType;
                n->contravariant = call.contravariant;
                n->bivariant = call.bivariant;
                invoke_once(n, call.source, call.target, call.action);
            }
            n->priority = saved.priority;
            n->contravariant = saved.contravariant;
            n->bivariant = saved.bivariant;
            n->calls = n->calls.to(first);
            return;
        }
    }
    auto first = len(n->calls);
    auto start = work_done() + inference_questions, work_before = n->work_of_calls;
    auto save_reliability_flags = reliability_flags;
    reliability_flags = RelationComparisonResult(0);
    n->work_of_calls = 0;
    infer_by_action(n, source, target, action);
    auto work = work_done() + inference_questions - start;
    if (work == n->work_of_calls && unfinished == 0 && reliability_flags == RelationComparisonResult(0)) {
        auto& seen = seen_actions[key.b >> 18];
        if (seen != key.a) {
            seen = key.a;
        } else if (every(type_resolutions, [](TypeResolution r) { return r.result; })) {
            if (inference_actions == nullptr) inference_actions = make_map<CacheHashKey, Slice<InferenceCall>>();
            inference_actions.set(key, Slices::clone<Slice<InferenceCall>>(n->calls.from(first)));
            target->kept_inference = true;
        }
    }
    reliability_flags |= save_reliability_flags;
    n->calls = n->calls.to(first);
    n->work_of_calls = work_before + work;
}

void invoke_once(InferenceState* n, Type* source, Type* target, InferenceAction action) {
    n->calls.push({source, target, n->priority, action, n->contravariant, n->bivariant});
    auto key = visit_key(n, n->priority, source, target);
    if (auto [status, ok] = n->visited.get(key); ok) {
        n->inference_priority = min<InferencePriority>(n->inference_priority, status);
        return;
    }
    n->visited.set(key, InferencePriorityCircularity);
    auto save_inference_priority = n->inference_priority;
    n->inference_priority = InferencePriorityMaxValue;
    auto save_expanding_flags = n->expanding_flags;
    StackedType stacked_source = source, stacked_target = target;
    n->source_stack.push(stacked_source);
    n->target_stack.push(stacked_target);
    if (is_deeply_nested_type(stacked_source, n->source_stack, 2)) n->expanding_flags |= ExpandingFlagsSource;
    if (is_deeply_nested_type(stacked_target, n->target_stack, 2)) n->expanding_flags |= ExpandingFlagsTarget;
    if (n->expanding_flags != ExpandingFlagsBoth) infer(n, source, target, action);
    else n->inference_priority = InferencePriorityCircularity;
    n->target_stack.pop();
    n->source_stack.pop();
    n->expanding_flags = save_expanding_flags;
    n->visited.set(key, n->inference_priority);
    n->inference_priority = min<InferencePriority>(n->inference_priority, save_inference_priority);
}

Tup2<Slice<Type*>, Slice<Type*>> infer_from_matching_types(InferenceState* n, Slice<Type*> sources,
                                                           Slice<Type*> targets,
                                                           Func<bool(Checker*, Type*, Type*)> matches, bool sort) {
    UniqueList<Type*, 8> matched_sources, matched_targets;
    for (auto t : targets) {
        for (auto s : sources) {
            if (matches(this, s, t)) {
                if (!sort) infer_from_types(n, s, t);
                matched_sources.add(s);
                matched_targets.add(t);
            }
        }
    }
    if (sort) {
        List<Type*, 8> sorted;
        sorted.push_all(matched_targets);
        Slices::sort_func(sorted, compare_types_and_depth);
        for (auto t : sorted) {
            for (auto s : matched_sources)
                if (matches(this, s, t)) infer_from_types(n, s, t);
        }
    }
    if (len(matched_sources) != 0) sources = Core::filter(sources, [&](Type* t) { return !matched_sources.find(t); });
    if (len(matched_targets) != 0) targets = Core::filter(targets, [&](Type* t) { return !matched_targets.find(t); });
    return {sources, targets};
}

Type* get_only_inferred_part(InferenceState* n, Type* target) {
    if (!(target->flags_ & TypeFlagsConditional) || n->expanding_flags != ExpandingFlagsNone) return nullptr;
    for (auto& s : n->target_stack)
        if (s.t->flags_ & TypeFlagsConditional) return nullptr;
    Type* only{};
    auto results =
        few<Type*>(get_true_type_from_conditional_type(target), get_false_type_from_conditional_type(target));
    for (auto result : Slice<Type*>(results)) {
        if (!could_contain_type_variables(result)) continue;
        auto single = few<Type*>(result);
        for (auto part : result->flags_& TypeFlagsIntersection ? result->types() : Slice<Type*>(single)) {
            if (!could_contain_type_variables(part)) continue;
            if (only && only != part || !(part->flags_ & TypeFlagsObject)) return nullptr;
            only = part;
        }
    }
    return only;
}

void infer_to_multiple_types(InferenceState* n, Type* source, Slice<Type*> targets, TypeFlags target_flags) {
    int type_variable_count = 0;
    if (target_flags & TypeFlagsUnion) {
        Type* naked_type_variable{};
        auto only = few<Type*>(source);
        Slice<Type*> sources = source->flags_ & TypeFlagsUnion ? source->types() : Slice<Type*>(only);
        List<bool, 32> matched, met_part;
        for (int i = 0; i < len(sources); ++i) matched.push(false), met_part.push(false);
        Type* last_part{};
        bool inference_circularity = false;
        for (auto t : targets) {
            if (get_inference_info_for_type(n, t)) {
                naked_type_variable = t;
                ++type_variable_count;
            } else if (could_contain_type_variables(t)) {
                auto part = get_only_inferred_part(n, t);
                if (part) inference_questions++;
                if (part != last_part)
                    for (auto& m : met_part) m = false;
                last_part = part;
                for (int i = 0; i < len(sources); ++i) {
                    if (met_part[i]) continue;
                    auto save_inference_priority = n->inference_priority;
                    n->inference_priority = InferencePriorityMaxValue;
                    infer_from_types(n, sources[i], t);
                    if (n->inference_priority == n->priority) matched[i] = true;
                    inference_circularity =
                        inference_circularity || n->inference_priority == InferencePriorityCircularity;
                    n->inference_priority = min<InferencePriority>(n->inference_priority, save_inference_priority);
                    if (part && (sources[i]->flags_ & TypeFlagsObject) && !(sources[i]->alias && t->alias)) {
                        auto priority =
                            n->contravariant ? n->priority | InferencePriorityContravariantConditional : n->priority;
                        met_part[i] = n->visited.get(visit_key(n, priority, sources[i], part)).b;
                    }
                }
            }
        }
        if (type_variable_count == 0) {
            auto intersection_type_variable = get_single_type_variable_from_intersection_types(n, targets);
            if (intersection_type_variable)
                infer_with_priority(n, source, intersection_type_variable, InferencePriorityNakedTypeVariable);
            return;
        }
        if (type_variable_count == 1 && !inference_circularity) {
            Slice<Type*> unmatched{};
            for (auto [i, s] : enumerate(sources))
                if (!matched[i]) unmatched.push(s);
            if (len(unmatched) != 0) {
                infer_from_types(n, get_union_type(unmatched), naked_type_variable);
                return;
            }
        }
    } else {
        for (auto t : targets)
            if (get_inference_info_for_type(n, t)) type_variable_count++;
            else infer_from_types(n, source, t);
    }
    if ((target_flags & TypeFlagsIntersection) && type_variable_count == 1
        || !(target_flags & TypeFlagsIntersection) && type_variable_count > 0) {
        for (auto t : targets)
            if (get_inference_info_for_type(n, t))
                infer_with_priority(n, source, t, InferencePriorityNakedTypeVariable);
    }
}

void infer_to_multiple_types_with_priority(InferenceState* n, Type* source, Slice<Type*> targets,
                                           TypeFlags target_flags, InferencePriority new_priority) {
    auto save_priority = n->priority;
    n->priority |= new_priority;
    infer_to_multiple_types(n, source, targets, target_flags);
    n->priority = save_priority;
}

void infer_to_conditional_type(InferenceState* n, Type* source, Type* target) {
    if (source->flags_ & TypeFlagsConditional) {
        auto source2 = get_non_distributed_conditional_type(source);
        infer_from_types(n, source2->as_conditional_type()->check_type, target->as_conditional_type()->check_type);
        infer_from_types(n, source2->as_conditional_type()->extends_type, target->as_conditional_type()->extends_type);
        auto source_true_type = get_true_type_from_conditional_type(source2);
        infer_from_types(n, source_true_type, get_true_type_from_conditional_type(target));
        auto source_false_type = get_false_type_from_conditional_type(source2);
        infer_from_types(n, source_false_type, get_false_type_from_conditional_type(target));
    } else {
        Type* true_type = get_true_type_from_conditional_type(target);
        infer_to_multiple_types_with_priority(
            n, source, few<Type*>(true_type, get_false_type_from_conditional_type(target)), target->flags_,
            n->contravariant ? InferencePriorityContravariantConditional : InferencePriority(0));
    }
}

void infer_to_template_literal_type(InferenceState* n, Type* source, TemplateLiteralType* target) {
    auto matches = infer_types_from_template_literal_type(source, target, compare_types_assignable);
    auto types = target->types_;
    if (len(matches) != 0 || every<Str>(target->texts, [&](Str s) -> bool { return s == ""; })) {
        for (auto [i, target] : enumerate(types)) {
            Type* source = len(matches) != 0 ? matches[i] : never_type;
            if ((source->flags_ & TypeFlagsStringLiteral) && (target->flags_ & TypeFlagsTypeVariable)) {
                if (auto inference_context = get_inference_info_for_type(n, target); inference_context) {
                    if (auto constraint = get_base_constraint_of_type(inference_context->type_parameter);
                        constraint && !is_type_any(constraint)) {
                        TypeFlags all_type_flags = TypeFlagsNone;
                        for (auto t : constraint->distributed()) all_type_flags |= t->flags_;
                        if (!(all_type_flags & TypeFlagsString)) {
                            auto str = get_string_literal_value(source);
                            if ((all_type_flags & TypeFlagsNumberLike) && !is_valid_number_string(str, true))
                                all_type_flags &= ~TypeFlagsNumberLike;
                            if ((all_type_flags & TypeFlagsBigIntLike) && !is_valid_big_int_string(str, true))
                                all_type_flags &= ~TypeFlagsBigIntLike;
                            auto choose = [&](Type* left, Type* right) -> Type* {
                                if (!(right->flags_ & all_type_flags)) {
                                    return left;
                                } else if (left->flags_ & TypeFlagsString) {
                                    return left;
                                } else if (right->flags_ & TypeFlagsString) {
                                    return source;
                                } else if (left->flags_ & TypeFlagsTemplateLiteral) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsTemplateLiteral)
                                           && is_type_matched_by_template_literal_type(
                                               source, right->as_template_literal_type(), compare_types_assignable)) {
                                    return source;
                                } else if (left->flags_ & TypeFlagsStringMapping) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsStringMapping)
                                           && str == apply_string_mapping(right->symbol_, str)) {
                                    return source;
                                } else if (left->flags_ & TypeFlagsStringLiteral) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsStringLiteral)
                                           && get_string_literal_value(right) == str) {
                                    return right;
                                } else if (left->flags_ & TypeFlagsNumber) {
                                    return left;
                                } else if (right->flags_ & TypeFlagsNumber) {
                                    return get_number_literal_type(JsNum::from_string(str));
                                } else if (left->flags_ & TypeFlagsEnum) {
                                    return left;
                                } else if (right->flags_ & TypeFlagsEnum) {
                                    return get_number_literal_type(JsNum::from_string(str));
                                } else if (left->flags_ & TypeFlagsNumberLiteral) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsNumberLiteral)
                                           && get_number_literal_value(right) == JsNum::from_string(str)) {
                                    return right;
                                } else if (left->flags_ & TypeFlagsBigInt) {
                                    return left;
                                } else if (right->flags_ & TypeFlagsBigInt) {
                                    return parse_big_int_literal_type(str);
                                } else if (left->flags_ & TypeFlagsBigIntLiteral) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsBigIntLiteral)
                                           && pseudo_big_int_to_string(get_big_int_literal_value(right)) == str) {
                                    return right;
                                } else if (left->flags_ & TypeFlagsBoolean) {
                                    return left;
                                } else if (right->flags_ & TypeFlagsBoolean) {
                                    if (str == "true") return true_type;
                                    else if (str == "false") return false_type;
                                    else return boolean_type;
                                } else if (left->flags_ & TypeFlagsBooleanLiteral) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsBooleanLiteral)
                                           && (get_boolean_literal_value(right) ? Str("true") : "false") == str) {
                                    return right;
                                } else if (left->flags_ & TypeFlagsUndefined) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsUndefined)
                                           && right->as_intrinsic_type()->intrinsic_name == str) {
                                    return right;
                                } else if (left->flags_ & TypeFlagsNull) {
                                    return left;
                                } else if ((right->flags_ & TypeFlagsNull)
                                           && right->as_intrinsic_type()->intrinsic_name == str) {
                                    return right;
                                } else {
                                    return left;
                                }
                            };
                            auto matching_type = never_type;
                            for (auto t : constraint->distributed()) matching_type = choose(matching_type, t);
                            if (!(matching_type->flags_ & TypeFlagsNever)) {
                                infer_from_types(n, matching_type, target);
                                continue;
                            }
                        }
                    }
                }
            }
            infer_from_types(n, source, target);
        }
    }
}

void infer_from_generic_mapped_types(InferenceState* n, Type* source, Type* target) {
    Type* a1_ = get_constraint_type_from_mapped_type(source);
    Type* a2_ = get_constraint_type_from_mapped_type(target);
    infer_from_types(n, a1_, a2_);
    Type* a3_ = get_template_type_from_mapped_type(source);
    Type* a4_ = get_template_type_from_mapped_type(target);
    infer_from_types(n, a3_, a4_);
    auto source_name_type = get_name_type_from_mapped_type(source);
    auto target_name_type = get_name_type_from_mapped_type(target);
    if (source_name_type && target_name_type) infer_from_types(n, source_name_type, target_name_type);
}

void infer_from_object_types(InferenceState* n, Type* source, Type* target) {
    if ((source->object_flags_ & ObjectFlagsReference) && (target->object_flags_ & ObjectFlagsReference)
        && (source->target() == target->target() || is_array_type(source) && is_array_type(target))) {
        infer_from_reference_type_arguments(n, source, target);
        return;
    }
    if (is_generic_mapped_type(source) && is_generic_mapped_type(target))
        infer_from_generic_mapped_types(n, source, target);
    if ((target->object_flags_ & ObjectFlagsMapped) && !target->as_mapped_type()->declaration->name_type) {
        auto constraint_type = get_constraint_type_from_mapped_type(target);
        if (infer_to_mapped_type(n, source, target, constraint_type)) return;
    }
    if (types_definitely_unrelated(source, target)) return;
    if (is_array_or_tuple_type(source)) {
        if (is_tuple_type(target)) {
            auto source_arity = get_type_reference_arity(source);
            auto target_arity = get_type_reference_arity(target);
            auto element_types = get_type_arguments(target);
            auto element_infos = target->target_tuple_type()->element_infos;
            if (is_tuple_type(source) && is_tuple_type_structure_matching(source, target)) {
                for (int i = 0; i < target_arity; ++i)
                    infer_from_types(n, get_type_arguments(source)[i], element_types[i]);
                return;
            }
            int start_length = 0;
            int end_length = 0;
            if (is_tuple_type(source)) {
                start_length =
                    min<int>(source->target_tuple_type()->fixed_length, target->target_tuple_type()->fixed_length);
                if (target->target_tuple_type()->combined_flags & ElementFlagsVariable) {
                    end_length = min<int>(get_end_element_count(source->target_tuple_type(), ElementFlagsFixed),
                                          get_end_element_count(target->target_tuple_type(), ElementFlagsFixed));
                }
            }
            for (int i = 0; i < start_length; ++i) infer_from_types(n, get_type_arguments(source)[i], element_types[i]);
            if (!is_tuple_type(source)
                || source_arity - start_length - end_length == 1
                    && (source->target_tuple_type()->element_infos[start_length].flags & ElementFlagsRest)) {
                auto rest_type = get_type_arguments(source)[start_length];
                for (auto i = start_length; i < target_arity - end_length; ++i) {
                    auto t = rest_type;
                    if (element_infos[i].flags & ElementFlagsVariadic) t = create_array_type(t);
                    infer_from_types(n, t, element_types[i]);
                }
            } else if (auto middle_length = target_arity - start_length - end_length; middle_length == 2) {
                if (element_infos[start_length].flags & element_infos[start_length + 1].flags & ElementFlagsVariadic) {
                    auto target_info = get_inference_info_for_type(n, element_types[start_length]);
                    if (target_info && target_info->implied_arity >= 0) {
                        infer_from_types(n,
                                         slice_tuple_type(source, start_length,
                                                          end_length + source_arity - target_info->implied_arity),
                                         element_types[start_length]);
                        infer_from_types(
                            n, slice_tuple_type(source, start_length + target_info->implied_arity, end_length),
                            element_types[start_length + 1]);
                    }
                } else if ((element_infos[start_length].flags & ElementFlagsVariadic)
                           && (element_infos[start_length + 1].flags & ElementFlagsRest)) {
                    if (auto info = get_inference_info_for_type(n, element_types[start_length]); info) {
                        auto constraint = get_base_constraint_of_type(info->type_parameter);
                        if (constraint && is_tuple_type(constraint)
                            && !(constraint->target_tuple_type()->combined_flags & ElementFlagsVariable)) {
                            auto implied_arity = constraint->target_tuple_type()->fixed_length;
                            infer_from_types(
                                n,
                                slice_tuple_type(source, start_length, source_arity - (start_length + implied_arity)),
                                element_types[start_length]);
                            if (auto rest_type = get_element_type_of_slice_of_tuple_type(
                                    source, start_length + implied_arity, end_length, false, false);
                                rest_type)
                                infer_from_types(n, rest_type, element_types[start_length + 1]);
                        }
                    }
                } else if ((element_infos[start_length].flags & ElementFlagsRest)
                           && (element_infos[start_length + 1].flags & ElementFlagsVariadic)) {
                    if (auto info = get_inference_info_for_type(n, element_types[start_length + 1]); info) {
                        auto constraint = get_base_constraint_of_type(info->type_parameter);
                        if (constraint && is_tuple_type(constraint)
                            && !(constraint->target_tuple_type()->combined_flags & ElementFlagsVariable)) {
                            auto implied_arity = constraint->target_tuple_type()->fixed_length;
                            auto end_index =
                                source_arity - get_end_element_count(target->target_tuple_type(), ElementFlagsFixed);
                            if (auto start_index = end_index - implied_arity; start_index >= start_length) {
                                auto trailing_slice = create_tuple_type_ex(
                                    get_type_arguments(source).sub(start_index, end_index),
                                    source->target_tuple_type()->element_infos.sub(start_index, end_index), false);
                                if (auto rest_type = get_element_type_of_slice_of_tuple_type(
                                        source, start_length, end_length + implied_arity, false, false);
                                    rest_type) {
                                    infer_from_types(n, rest_type, element_types[start_length]);
                                }
                                infer_from_types(n, trailing_slice, element_types[start_length + 1]);
                            }
                        }
                    }
                }
            } else if (middle_length == 1 && (element_infos[start_length].flags & ElementFlagsVariadic)) {
                auto priority = element_infos[target_arity - 1].flags & ElementFlagsOptional
                    ? InferencePrioritySpeculativeTuple
                    : InferencePriority(0);
                auto source_slice = slice_tuple_type(source, start_length, end_length);
                infer_with_priority(n, source_slice, element_types[start_length], priority);
            } else if (middle_length == 1 && (element_infos[start_length].flags & ElementFlagsRest)) {
                if (auto rest_type =
                        get_element_type_of_slice_of_tuple_type(source, start_length, end_length, false, false))
                    infer_from_types(n, rest_type, element_types[start_length]);
            }
            for (int i = 0; i < end_length; ++i)
                infer_from_types(n, get_type_arguments(source)[source_arity - i - 1],
                                 element_types[target_arity - i - 1]);
            return;
        }
        if (is_array_type(target)) {
            infer_from_index_types(n, source, target);
            return;
        }
    }
    infer_from_properties(n, source, target);
    infer_from_signatures(n, source, target, SignatureKindCall);
    infer_from_signatures(n, source, target, SignatureKindConstruct);
    infer_from_index_types(n, source, target);
}

void infer_from_properties(InferenceState* n, Type* source, Type* target) {
    auto properties = get_properties_of_object_type(target);
    for (auto target_prop : properties) {
        auto source_prop = get_property_of_type(source, target_prop->name());
        if (source_prop && !Core::some(source_prop->declarations(), [this](Node* a0) {
                return is_skip_direct_inference_node(a0);
            })) {
            auto type_of = [&](Symbol* prop) {
                return remove_missing_type(get_type_of_symbol(prop), bool(prop->flags() & SymbolFlagsOptional));
            };
            auto source_type = type_of(source_prop);
            infer_from_types(n, source_type, type_of(target_prop));
        }
    }
}

void infer_from_signatures(InferenceState* n, Type* source, Type* target, SignatureKind kind) {
    auto source_signatures = get_signatures_of_type(source, kind);
    if (auto source_len = len(source_signatures); source_len > 0) {
        auto target_signatures = get_signatures_of_type(target, kind);
        auto target_len = len(target_signatures);
        for (int i = 0; i < target_len; ++i) {
            auto source_index = max<int>(source_len - target_len + i, 0);
            auto source_signature = get_base_signature(source_signatures[source_index]);
            infer_from_signature(n, source_signature, get_erased_signature(target_signatures[i]));
        }
    }
}

void infer_from_signature(InferenceState* n, Signature* source, Signature* target) {
    if (!(source->flags & SignatureFlagsIsNonInferrable)) {
        auto save_bivariant = n->bivariant;
        Ast::Kind kind = target->declaration_ ? target->declaration_->kind : KindUnknown;
        n->bivariant =
            n->bivariant || kind == KindMethodDeclaration || kind == KindMethodSignature || kind == KindConstructor;
        apply_to_parameter_types(source, target, [&](Type* s, Type* t) {
            infer_from_contravariant_types_if_strict_function_types(n, s, t);
        });
        n->bivariant = save_bivariant;
    }
    apply_to_return_types(source, target, [&](Type* s, Type* t) { infer_from_types(n, s, t); });
}

void apply_to_parameter_types(Signature* source, Signature* target, Func<void(Type*, Type*)> callback) {
    auto source_count = get_parameter_count(source);
    auto target_count = get_parameter_count(target);
    auto source_rest_type = get_effective_rest_type(source);
    auto target_rest_type = get_effective_rest_type(target);
    auto target_non_rest_count = target_count;
    if (target_rest_type) target_non_rest_count--;
    auto param_count = target_non_rest_count;
    if (!source_rest_type) param_count = min<int>(source_count, target_non_rest_count);
    if (auto source_this_type = get_this_type_of_signature(source)) {
        if (auto target_this_type = get_this_type_of_signature(target)) callback(source_this_type, target_this_type);
    }
    for (int i = 0; i < param_count; ++i) {
        auto source_type = get_type_at_position(source, i);
        callback(source_type, get_type_at_position(target, i));
    }
    if (target_rest_type) {
        callback(get_rest_type_at_position(
                     source, param_count,
                     is_const_type_variable(target_rest_type, 0)
                         && !some_type(target_rest_type, [this](Type* a0) { return is_mutable_array_like_type(a0); })),
                 target_rest_type);
    }
}

void apply_to_return_types(Signature* source, Signature* target, Func<void(Type*, Type*)> callback) {
    if (auto target_type_predicate = get_type_predicate_of_signature(target)) {
        auto source_type_predicate = get_type_predicate_of_signature(source);
        if (source_type_predicate && type_predicate_kinds_match(source_type_predicate, target_type_predicate)
            && source_type_predicate->t && target_type_predicate->t) {
            callback(source_type_predicate->t, target_type_predicate->t);
            return;
        }
    }
    auto target_return_type = get_return_type_of_signature(target);
    if (could_contain_type_variables(target_return_type))
        callback(get_return_type_of_signature(source), target_return_type);
}

void infer_from_index_types(InferenceState* n, Type* source, Type* target) {
    InferencePriority priority = InferencePriorityNone;
    if (source->object_flags_ & target->object_flags_ & ObjectFlagsMapped)
        priority = InferencePriorityHomomorphicMappedType;
    auto index_infos = get_index_infos_of_type(target);
    if (is_object_type_with_inferable_index(source)) {
        for (auto target_info : index_infos) {
            Slice<Type*> prop_types{};
            for (auto prop : get_properties_of_type(source)) {
                if (is_applicable_index_type(
                        get_literal_type_from_property(prop, TypeFlagsStringOrNumberLiteralOrUnique, false),
                        target_info->key_type)) {
                    auto prop_type = get_type_of_symbol(prop);
                    if (prop->flags() & SymbolFlagsOptional) prop_type = remove_missing_or_undefined_type(prop_type);
                    prop_types.push(prop_type);
                }
            }
            for (auto info : get_index_infos_of_type(source))
                if (is_applicable_index_type(info->key_type, target_info->key_type)) prop_types.push(info->value_type);
            if (len(prop_types) != 0)
                infer_with_priority(n, get_union_type(prop_types), target_info->value_type, priority);
        }
    }
    for (auto target_info : index_infos)
        if (auto source_info = get_applicable_index_info(source, target_info->key_type))
            infer_with_priority(n, source_info->value_type, target_info->value_type, priority);
}

bool infer_to_mapped_type(InferenceState* n, Type* source, Type* target, Type* constraint_type) {
    if (constraint_type->flags_ & TypeFlagsUnionOrIntersection) {
        bool result = false;
        for (auto t : constraint_type->types()) result = or_else(infer_to_mapped_type(n, source, target, t), result);
        return result;
    }
    if (constraint_type->flags_ & TypeFlagsIndex) {
        auto inference = get_inference_info_for_type(n, constraint_type->as_index_type()->target_);
        if (inference && !inference->is_fixed && !is_from_inference_blocked_source(source)) {
            if (auto inferred_type = infer_type_for_homomorphic_mapped_type(source, target, constraint_type)) {
                infer_with_priority(n, inferred_type, inference->type_parameter,
                                    (source->object_flags_ & ObjectFlagsNonInferrableType) != ObjectFlags(0)
                                        ? InferencePriorityPartialHomomorphicMappedType
                                        : InferencePriorityHomomorphicMappedType);
            }
        }
        return true;
    }
    if (constraint_type->flags_ & TypeFlagsTypeParameter) {
        infer_with_priority(
            n,
            get_index_type_ex(source,
                              pattern_for_type[source] != nullptr ? IndexFlagsNoIndexSignatures : IndexFlagsNone),
            constraint_type, InferencePriorityMappedTypeConstraint);
        auto extended_constraint = get_constraint_of_type(constraint_type);
        if (extended_constraint && infer_to_mapped_type(n, source, target, extended_constraint)) return true;
        auto prop_types = Core::map<Symbol*, Type*>(get_properties_of_type(source),
                                                    [this](Symbol* a0) -> Type* { return get_type_of_symbol(a0); });
        auto index_types = Core::map<IndexInfo*, Type*>(get_index_infos_of_type(source), [&](IndexInfo* info) -> Type* {
            if (info != enum_number_index_info) return info->value_type;
            return never_type;
        });
        auto value_type = get_union_type(concatenate(prop_types, index_types));
        infer_from_types(n, value_type, get_template_type_from_mapped_type(target));
        return true;
    }
    return false;
}

Type* infer_type_for_homomorphic_mapped_type(Type* source, Type* target, Type* constraint) {
    auto key = ReverseMappedTypeKey{.source_id = source->id, .target_id = target->id, .constraint_id = constraint->id};
    if (auto cached = reverse_homomorphic_mapped_cache[key]; cached) return cached;
    auto t = create_reverse_mapped_type(source, target, constraint);
    reverse_homomorphic_mapped_cache.set(key, t);
    return t;
}

Type* create_reverse_mapped_type(Type* source, Type* target, Type* constraint) {
    if (!(get_index_info_of_type(source, string_type)
          || len(get_properties_of_type(source)) != 0 && is_partially_inferable_type(source)))
        return nullptr;
    if (is_array_type(source)) {
        auto element_type = infer_reverse_mapped_type(get_type_arguments(source)[0], target, constraint);
        if (!element_type) return nullptr;
        return create_array_type_ex(element_type, is_readonly_array_type(source));
    }
    if (is_tuple_type(source)) {
        auto element_types = Core::map<Type*, Type*>(get_element_types(source), [&](Type* t) -> Type* {
            return infer_reverse_mapped_type(t, target, constraint);
        });
        if (!every(element_types, [&](Type* t) { return t != nullptr; })) return nullptr;
        auto element_infos = source->target_tuple_type()->element_infos;
        if (get_mapped_type_modifiers(target) & MappedTypeModifiersIncludeOptional) {
            element_infos = same_map<TupleElementInfo>(element_infos, [&](TupleElementInfo info) -> TupleElementInfo {
                if (info.flags & ElementFlagsOptional)
                    return TupleElementInfo{.flags = ElementFlagsRequired,
                                            .labeled_declaration = info.labeled_declaration};
                return info;
            });
        }
        return create_tuple_type_ex(element_types, element_infos, source->target_tuple_type()->readonly);
    }
    auto reversed = new_object_type(ObjectFlagsReverseMapped | ObjectFlagsAnonymous, nullptr);
    reversed->as_reverse_mapped_type()->source = source;
    reversed->as_reverse_mapped_type()->mapped_type = target;
    reversed->as_reverse_mapped_type()->constraint_type = constraint;
    return reversed;
}

bool is_partially_inferable_type(Type* t) {
    return !(t->object_flags_ & ObjectFlagsNonInferrableType)
        || is_object_literal_type(t)
        && Core::some(get_properties_of_type(t),
                      [&](Symbol* prop) { return is_partially_inferable_type(get_type_of_symbol(prop)); })
        || is_tuple_type(t)
        && Core::some(get_element_types(t), [this](Type* a0) { return is_partially_inferable_type(a0); });
}

Type* infer_reverse_mapped_type(Type* source, Type* target, Type* constraint) {
    auto key = ReverseMappedTypeKey{.source_id = source->id, .target_id = target->id, .constraint_id = constraint->id};
    if (auto [cached, ok] = reverse_mapped_cache.find(key); ok) return or_else(cached, unknown_type);
    reverse_mapped_source_stack.push(source);
    reverse_mapped_target_stack.push(target);
    auto save_expanding_flags = reverse_expanding_flags;
    if (is_deeply_nested_type(source, reverse_mapped_source_stack, 2)) reverse_expanding_flags |= ExpandingFlagsSource;
    if (is_deeply_nested_type(target, reverse_mapped_target_stack, 2)) reverse_expanding_flags |= ExpandingFlagsTarget;
    Type* t{};
    if (reverse_expanding_flags != ExpandingFlagsBoth) t = infer_reverse_mapped_type_worker(source, target, constraint);
    reverse_mapped_source_stack.pop();
    reverse_mapped_target_stack.pop();
    reverse_expanding_flags = save_expanding_flags;
    reverse_mapped_cache.set(key, t);
    return t;
}

Type* infer_reverse_mapped_type_worker(Type* source, Type* target, Type* constraint) {
    auto type_parameter =
        get_indexed_access_type(constraint->as_index_type()->target_, get_type_parameter_from_mapped_type(target));
    auto template_type = get_template_type_from_mapped_type(target);
    auto inference = new_inference_info(type_parameter);
    infer_types(few<InferenceInfo*>(inference), source, template_type, InferencePriorityNone, false);
    return get_widened_type(or_else(get_type_from_inference(inference), unknown_type));
}

void resolve_reverse_mapped_type_members(Type* t) {
    auto r = t->as_reverse_mapped_type();
    auto index_info = get_index_info_of_type(r->source, string_type);
    auto modifiers = get_mapped_type_modifiers(r->mapped_type);
    auto readonly_mask = (modifiers & MappedTypeModifiersIncludeReadonly) == MappedTypeModifiers(0);
    auto optional_mask = modifiers & MappedTypeModifiersIncludeOptional ? SymbolFlags(0) : SymbolFlagsOptional;
    Slice<IndexInfo*> index_infos{};
    if (index_info) {
        auto value_type = infer_reverse_mapped_type(index_info->value_type, r->mapped_type, r->constraint_type);
        index_infos = slice_of<IndexInfo*>(new_index_info(string_type, or_else(value_type, unknown_type),
                                                          readonly_mask && index_info->is_readonly, nullptr, nullptr));
    }
    auto members = new_symbol_table_with_capacity(get_property_count_of_type(r->source));
    auto limited_constraint = get_limited_constraint(t);
    for (auto prop : get_properties_of_type(r->source)) {
        if (get_declaration_modifier_flags_from_symbol(prop) & ModifierFlagsNonPublicAccessibilityModifier) continue;
        if (limited_constraint) {
            auto property_name_type =
                get_literal_type_from_property(prop, TypeFlagsStringOrNumberLiteralOrUnique, false);
            if (!is_type_assignable_to(property_name_type, limited_constraint)) continue;
        }
        auto check_flags =
            CheckFlagsReverseMapped | (readonly_mask && is_readonly_symbol(prop) ? CheckFlagsReadonly : CheckFlags(0));
        auto inferred_prop =
            new_symbol_ex(SymbolFlagsProperty | (prop->flags() & optional_mask), prop->name(), check_flags);
        inferred_prop->set_declarations(prop->declarations());
        value_symbol_links.get(inferred_prop)->set_name_type(this, value_symbol_links.get(prop)->get_name_type());
        auto links = reverse_mapped_symbol_links.get(inferred_prop);
        links->property_type = get_type_of_symbol(prop);
        auto constraint_target = r->constraint_type->as_index_type()->target_;
        if ((constraint_target->flags_ & TypeFlagsIndexedAccess)
            && (constraint_target->as_indexed_access_type()->object_type->flags_ & TypeFlagsTypeParameter)
            && (constraint_target->as_indexed_access_type()->index_type->flags_ & TypeFlagsTypeParameter)) {
            auto new_type_param = constraint_target->as_indexed_access_type()->object_type;
            auto new_mapped_type = replace_indexed_access(r->mapped_type, constraint_target, new_type_param);
            links->mapped_type = new_mapped_type;
            links->constraint_type = get_index_type(new_type_param);
        } else {
            links->mapped_type = r->mapped_type;
            links->constraint_type = r->constraint_type;
        }
        members->set(prop->name(), inferred_prop);
    }
    set_structured_type_members(t, members, nullptr, nullptr, index_infos);
}

SLOW Type* get_type_of_reverse_mapped_symbol(Symbol* symbol) {
    auto links = value_symbol_links.get(symbol);
    if (!links->resolved_type) {
        auto reverse_links = reverse_mapped_symbol_links.get(symbol);
        links->resolved_type =
            or_else(infer_reverse_mapped_type(reverse_links->property_type, reverse_links->mapped_type,
                                              reverse_links->constraint_type),
                    unknown_type);
    }
    return links->resolved_type;
}

Type* get_limited_constraint(Type* t) {
    auto constraint = get_constraint_type_from_mapped_type(t->as_reverse_mapped_type()->mapped_type);
    if (!(constraint->flags_ & TypeFlagsUnionOrIntersection)) return nullptr;
    auto origin = constraint;
    if (constraint->flags_ & TypeFlagsUnion) origin = constraint->as_union_type()->origin;
    if (!origin || !(origin->flags_ & TypeFlagsIntersection)) return nullptr;
    auto constraint_type = t->as_reverse_mapped_type()->constraint_type;
    auto limited_constraint =
        get_intersection_type(Core::filter(origin->types(), [&](Type* t) { return t != constraint_type; }));
    return limited_constraint != never_type ? limited_constraint : nullptr;
}

Type* replace_indexed_access(Type* instantiable, Type* t, Type* replacement) {
    return instantiate_type(
        instantiable,
        new_type_mapper(
            slice_of<Type*>(t->as_indexed_access_type()->index_type, t->as_indexed_access_type()->object_type),
            slice_of<Type*>(get_number_literal_type(0), create_tuple_type(slice_of<Type*>(replacement)))));
}

bool types_definitely_unrelated(Type* source, Type* target) {
    if (is_tuple_type(source) && is_tuple_type(target)) return tuple_types_definitely_unrelated(source, target);
    return get_unmatched_property(source, target, false, true) && get_unmatched_property(target, source, false, false);
}

bool is_tuple_type_structure_matching(Type* t1, Type* t2) {
    if (get_type_reference_arity(t1) != get_type_reference_arity(t2)) return false;
    for (auto [i, e] : enumerate(t1->target_tuple_type()->element_infos))
        if ((e.flags & ElementFlagsVariable)
            != (t2->target_tuple_type()->element_infos[i].flags & ElementFlagsVariable))
            return false;
    return true;
}

INLINE bool is_type_or_base_identical_to(Type* s, Type* t) {
    if (t == missing_type) return s == t;
    return is_type_identical_to(s, t) || (t->flags_ & TypeFlagsString) && (s->flags_ & TypeFlagsStringLiteral)
        || (t->flags_ & TypeFlagsNumber) && (s->flags_ & TypeFlagsNumberLiteral);
}

bool is_type_closely_matched_by(Type* s, Type* t) {
    return (s->flags_ & TypeFlagsObject) && (t->flags_ & TypeFlagsObject) && s->symbol_ && s->symbol_ == t->symbol_
        || s->alias && t->alias && len(s->alias->type_arguments_) != 0 && s->alias->symbol_ == t->alias->symbol_;
}

Type* create_empty_object_type_from_string_literal(Type* t) {
    auto members = new_symbol_table();
    for (auto t2 : t->distributed()) {
        if (!(t2->flags_ & TypeFlagsStringLiteral)) continue;
        auto name = get_string_literal_value(t2);
        auto literal_prop = new_symbol(SymbolFlagsProperty, name);
        value_symbol_links.get(literal_prop)->resolved_type = any_type;
        if (t2->symbol_) {
            literal_prop->set_declarations(t2->symbol_->declarations());
            literal_prop->set_value_declaration(t2->symbol_->value_declaration());
        }
        members->set(name, literal_prop);
    }
    Slice<IndexInfo*> index_infos{};
    if (t->flags_ & TypeFlagsString)
        index_infos = slice_of<IndexInfo*>(new_index_info(string_type, empty_object_type, false, nullptr, nullptr));
    return new_anonymous_type(nullptr, members, nullptr, nullptr, index_infos);
}

InferenceContext* new_inference_context(Slice<Type*> type_parameters, Signature* signature, InferenceFlags flags,
                                        TypeComparer compare_types) {
    if (compare_types == nullptr) compare_types = compare_types_assignable;
    return new_inference_context_worker(Core::map<Type*, InferenceInfo*>(type_parameters, new_inference_info),
                                        signature, flags, compare_types);
}

InferenceContext* clone_inference_context(InferenceContext* n, InferenceFlags extra_flags) {
    if (!n) return nullptr;
    return new_inference_context_worker(Core::map<InferenceInfo*, InferenceInfo*>(n->inferences, clone_inference_info),
                                        n->signature, n->flags | extra_flags, n->compare_types);
}

InferenceContext* clone_inferred_part_of_context(InferenceContext* n) {
    auto inferences = Core::filter<InferenceInfo*>(n->inferences, has_inference_candidates);
    if (len(inferences) == 0) return nullptr;
    return new_inference_context_worker(Core::map<InferenceInfo*, InferenceInfo*>(inferences, clone_inference_info),
                                        n->signature, n->flags, n->compare_types);
}

InferenceContext* new_inference_context_worker(Slice<InferenceInfo*> inferences, Signature* signature,
                                               InferenceFlags flags, TypeComparer compare_types) {
    auto n = create(InferenceContext{
        .inferences = inferences, .signature = signature, .flags = flags, .compare_types = compare_types});
    n->mapper = init_inference_type_mapper(&n->mapper_storage[0], n, true);
    n->non_fixing_mapper = init_inference_type_mapper(&n->mapper_storage[1], n, false);
    return n;
}

void add_intra_expression_inference_site(InferenceContext* n, Node* node, Type* t) {
    if (!n->intra_expression_inference_sites)
        n->intra_expression_inference_sites = create<Slice<IntraExpressionInferenceSite>>();
    n->intra_expression_inference_sites->push(IntraExpressionInferenceSite{.node = node, .t = t});
}

void infer_from_intra_expression_sites(InferenceContext* n) {
    if (!n->intra_expression_inference_sites) return;
    for (auto site : *n->intra_expression_inference_sites) {
        auto contextual_type = is_method_declaration(site.node)
            ? get_contextual_type_for_object_literal_method(site.node, ContextFlagsNoConstraints)
            : get_contextual_type(site.node, ContextFlagsNoConstraints);
        if (contextual_type) infer_types(n->inferences, site.t, contextual_type, InferencePriorityNone, false);
    }
    n->intra_expression_inference_sites = nullptr;
}

Type* get_inferred_type(InferenceContext* n, int index) {
    auto inference = n->inferences[index];
    if (!inference->inferred_type) {
        if (inference->type_parameter == error_type) return inference->type_parameter;
        Type* inferred_type{};
        Type* fallback_type{};
        if (n->signature) {
            Type* inferred_covariant_type{};
            if (len(inference->candidates) != 0)
                inferred_covariant_type = get_covariant_inference(inference, n->signature);
            Type* inferred_contravariant_type{};
            if (len(inference->contra_candidates) != 0)
                inferred_contravariant_type = get_contravariant_inference(inference);
            if (inferred_covariant_type || inferred_contravariant_type) {
                auto prefer_covariant_type = inferred_covariant_type
                    && (!inferred_contravariant_type
                        || !(inferred_covariant_type->flags_ & (TypeFlagsNever | TypeFlagsAny))
                            && Core::some<Type*>(
                                inference->contra_candidates,
                                [&](Type* t) { return is_type_assignable_to(inferred_covariant_type, t); })
                            && every<InferenceInfo*>(n->inferences, [&](InferenceInfo* other) -> bool {
                                   return other != inference
                                       && get_constraint_of_type_parameter(other->type_parameter)
                                           != inference->type_parameter
                                       || every<Type*>(other->candidates, [&](Type* t) {
                                              return is_type_assignable_to(t, inferred_covariant_type);
                                          });
                               }));
                if (prefer_covariant_type) {
                    inferred_type = inferred_covariant_type;
                    fallback_type = inferred_contravariant_type;
                } else {
                    inferred_type = inferred_contravariant_type;
                    fallback_type = inferred_covariant_type;
                }
            } else if (n->flags & InferenceFlagsNoDefault) {
                inferred_type = silent_never_type;
            } else if (auto default_type = get_default_from_type_parameter(inference->type_parameter)) {
                inferred_type = instantiate_type(
                    default_type, merge_type_mappers(new_backreference_mapper(n, index), n->non_fixing_mapper));
            }
        } else {
            inferred_type = get_type_from_inference(inference);
        }
        inference->inferred_type = inferred_type;
        if (!inference->inferred_type)
            inference->inferred_type =
                (n->flags & InferenceFlagsAnyDefault) != InferenceFlags(0) ? any_type : unknown_type;
        if (auto constraint = get_constraint_of_type_parameter(inference->type_parameter)) {
            auto instantiated_constraint = instantiate_type(constraint, n->non_fixing_mapper);
            if (inferred_type
                && (!(n->flags & InferenceFlagsNoConstraintChecks)
                    || inference->priority == InferencePriorityReturnType)) {
                auto constraint_with_this = get_type_with_this_argument(instantiated_constraint, inferred_type, false);
                if (n->compare_types(inferred_type, constraint_with_this, false) == TernaryFalse) {
                    Type* filtered_by_constraint{};
                    if (inference->priority == InferencePriorityReturnType) {
                        filtered_by_constraint = map_type(inferred_type, [&](Type* t) -> Type* {
                            return n->compare_types(t, constraint_with_this, false) != TernaryFalse ? t
                                                                                                    : never_type.get();
                        });
                    }
                    inferred_type = filtered_by_constraint && !(filtered_by_constraint->flags_ & TypeFlagsNever)
                        ? filtered_by_constraint
                        : nullptr;
                }
            }
            if (!inferred_type) {
                inferred_type = fallback_type
                        && n->compare_types(fallback_type,
                                            get_type_with_this_argument(instantiated_constraint, fallback_type, false),
                                            false)
                            != TernaryFalse
                    ? fallback_type
                    : instantiated_constraint;
            }
            inference->inferred_type = inferred_type;
        }
        clear_active_mapper_caches();
    }
    return inference->inferred_type;
}

Slice<Type*> get_inferred_types(InferenceContext* n) {
    auto result = make_slice<Type*>(len(n->inferences));
    for (int i = 0; i < len(n->inferences); ++i) result[i] = get_inferred_type(n, i);
    return result;
}

TypeMapper* get_mapper_from_context(InferenceContext* n) { return n ? +n->mapper : nullptr; }

TypeMapper* create_outer_return_mapper(InferenceContext* context) {
    if (!context->outer_return_mapper) {
        auto mapper = clone_inference_context(context, InferenceFlagsNone)->mapper;
        if (context->return_mapper) mapper = new_merged_type_mapper(context->return_mapper, mapper);
        context->outer_return_mapper = mapper;
    }
    return context->outer_return_mapper;
}

Type* get_covariant_inference(InferenceInfo* inference, Signature* signature) {
    auto candidates = union_object_and_array_literal_candidates(inference->candidates);
    auto primitive_constraint =
        has_primitive_constraint(inference->type_parameter) || is_const_type_variable(inference->type_parameter, 0);
    auto widen_literal_types = !primitive_constraint && inference->top_level
        && (inference->is_fixed
            || !is_type_parameter_at_top_level_in_return_type(signature, inference->type_parameter));
    Slice<Type*> base_candidates{};
    if (primitive_constraint)
        base_candidates =
            same_map(candidates, [this](Type* a0) -> Type* { return get_regular_type_of_literal_type(a0); });
    else if (widen_literal_types)
        base_candidates = same_map(candidates, [this](Type* a0) -> Type* { return get_widened_literal_type(a0); });
    else base_candidates = candidates;
    Type* unwidened_type{};
    if (inference->priority & InferencePriorityPriorityImpliesCombination)
        unwidened_type = get_union_type_ex(base_candidates, UnionReductionSubtype, nullptr, nullptr);
    else unwidened_type = get_common_supertype(base_candidates);
    return get_widened_type(unwidened_type);
}

Type* get_contravariant_inference(InferenceInfo* inference) {
    if (inference->priority & InferencePriorityPriorityImpliesCombination)
        return get_intersection_type(inference->contra_candidates);
    return get_common_subtype(inference->contra_candidates);
}

Slice<Type*> union_object_and_array_literal_candidates(Slice<Type*> candidates) {
    if (len(candidates) > 1) {
        auto object_literals = Core::filter(candidates, is_object_or_array_literal_type);
        if (len(object_literals) != 0) {
            auto literals_type = get_union_type_ex(object_literals, UnionReductionSubtype, nullptr, nullptr);
            auto non_literal_types =
                Core::filter(candidates, [&](Type* t) { return !is_object_or_array_literal_type(t); });
            return concatenate(non_literal_types, slice_of<Type*>(literals_type));
        }
    }
    return candidates;
}

bool has_primitive_constraint(Type* t) {
    if (auto constraint = get_constraint_of_type_parameter(t)) {
        if (constraint->flags_ & TypeFlagsConditional)
            constraint = get_default_constraint_of_conditional_type(constraint);
        return maybe_type_of_kind(
            constraint, (TypeFlagsPrimitive | TypeFlagsIndex) | TypeFlagsTemplateLiteral | TypeFlagsStringMapping);
    }
    return false;
}

bool is_type_parameter_at_top_level(Type* t, Type* tp, int depth) {
    return t == tp
        || (t->flags_ & TypeFlagsUnionOrIntersection)
        && Core::some(t->types(), [&](Type* t) { return is_type_parameter_at_top_level(t, tp, depth); })
        || depth < 3 && (t->flags_ & TypeFlagsConditional)
        && (is_type_parameter_at_top_level(get_true_type_from_conditional_type(t), tp, depth + 1)
            || is_type_parameter_at_top_level(get_false_type_from_conditional_type(t), tp, depth + 1));
}

bool is_type_parameter_at_top_level_in_return_type(Signature* signature, Type* type_parameter) {
    if (auto type_predicate = get_type_predicate_of_signature(signature))
        return type_predicate->t && is_type_parameter_at_top_level(type_predicate->t, type_parameter, 0);
    return is_type_parameter_at_top_level(get_return_type_of_signature(signature), type_parameter, 0);
}

Type* get_type_from_inference(InferenceInfo* inference) {
    if (len(inference->candidates) != 0)
        return get_union_type_ex(inference->candidates, UnionReductionSubtype, nullptr, nullptr);
    else if (len(inference->contra_candidates) != 0) return get_intersection_type(inference->contra_candidates);
    return nullptr;
}

Type* get_common_supertype(Slice<Type*> types) {
    if (len(types) == 1) return types[0];
    auto primary_types = types;
    if (strict_null_checks) {
        primary_types = same_map(types, [&](Type* t) -> Type* {
            return filter_type(t, [&](Type* u) { return (u->flags_ & TypeFlagsNullable) == TypeFlags(0); });
        });
    }
    Type* supertype = literal_types_with_same_base_type(primary_types) ? get_union_type(primary_types)
                                                                       : get_single_common_supertype(primary_types);
    if (Core::same(primary_types, types)) return supertype;
    return get_nullable_type(supertype, get_combined_type_flags(types) & TypeFlagsNullable);
}

Type* get_single_common_supertype(Slice<Type*> types) {
    auto candidate = find_leftmost_type(
        types, [](Checker* s_, Type* a0, Type* a1) { return s_->is_type_strict_subtype_of(a0, a1); });
    if (every(types, [&](Type* t) { return t == candidate || is_type_strict_subtype_of(t, candidate); }))
        return candidate;
    return find_leftmost_type(types, [](Checker* s_, Type* a0, Type* a1) { return s_->is_type_subtype_of(a0, a1); });
}

Type* find_leftmost_type(Slice<Type*> types, Func<bool(Checker*, Type*, Type*)> f) {
    Type* candidate{};
    for (auto t : types)
        if (!candidate || f(this, candidate, t)) candidate = t;
    return candidate;
}

Type* get_common_subtype(Slice<Type*> types) {
    Type* subtype{};
    for (auto t : types)
        if (!subtype || is_type_subtype_of(t, subtype)) subtype = t;
    return subtype;
}

TypeFlags get_combined_type_flags(Slice<Type*> types) {
    TypeFlags flags = TypeFlagsNone;
    for (auto t : types)
        if (t->flags_ & TypeFlagsUnion) flags |= get_combined_type_flags(t->types());
        else flags |= t->flags_;
    return flags;
}

bool literal_types_with_same_base_type(Slice<Type*> types) {
    Type* common_base_type{};
    for (auto t : types) {
        if (!(t->flags_ & TypeFlagsNever)) {
            auto base_type = get_base_type_of_literal_type(t);
            if (!common_base_type) common_base_type = base_type;
            if (base_type == t || base_type != common_base_type) return false;
        }
    }
    return true;
}

bool is_from_inference_blocked_source(Type* t) {
    return t->symbol_
        && Core::some(t->symbol_->declarations(), [this](Node* a0) { return is_skip_direct_inference_node(a0); });
}

bool is_skip_direct_inference_node(Node* node) { return skip_direct_inference_nodes.has(node); }

void merge_inferences(Slice<InferenceInfo*> target, Slice<InferenceInfo*> source) {
    for (int i = 0; i < len(target); ++i)
        if (!has_inference_candidates(target[i]) && has_inference_candidates(source[i])) target[i] = source[i];
}
