// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

FlowType new_flow_type(Type* t, bool incomplete) {
    if (incomplete && (t->flags_ & TypeFlagsNever)) t = silent_never_type;
    return FlowType{.t = t, .incomplete = incomplete};
}

FlowState* get_flow_state() {
    auto f = free_flow_state;
    if (!f) f = rarely([] { return create<FlowState>(); });
    free_flow_state = f->next;
    return f;
}

void put_flow_state(FlowState* f) {
    *f = FlowState{.reduce_labels = f->reduce_labels.to(0), .next = free_flow_state};
    free_flow_state = f;
}

Type* get_flow_type_of_reference(Node* reference, Type* declared_type) {
    return get_flow_type_of_reference_ex(reference, declared_type, declared_type, nullptr, nullptr);
}

Type* get_flow_type_of_reference_ex(Node* reference, Type* declared_type, Type* initial_type, Node* flow_container,
                                    FlowNode* flow_node) {
    if (flow_analysis_disabled) return error_type;
    if (!flow_node) {
        flow_node = get_flow_node_of_node(reference);
        if (!flow_node) return declared_type;
    }
    auto f = get_flow_state();
    f->reference = reference;
    f->root = assigned_name(reference, true);
    f->names = names_in(reference);
    if (is_this_in_type_query(reference)) f->root = f->names = ~u64(0);
    f->declared_type = declared_type;
    f->initial_type = coalesce<Type*, Type>(initial_type, declared_type);
    f->flow_container = flow_container;
    f->shared_flow_start = len(shared_flows);
    f->walk = ++last_flow_walk;
    ++flow_invocation_count;
    f->start_doubts = doubts;
    ++open_flows;
    auto evolved_type = get_type_at_flow_node(f, flow_node).t;
    --open_flows;
    for (auto& far : shared_flows.from(min(len(shared_flows), f->shared_flow_start + 16)))
        far_shared_flows.del(FlowStateKey{far.flow, f->walk});
    shared_flows = shared_flows.to(f->shared_flow_start);
    put_flow_state(f);
    Type* result_type{};
    if ((evolved_type->object_flags_ & ObjectFlagsEvolvingArray) && is_evolving_array_operation_target(reference))
        result_type = auto_array_type;
    else result_type = finalize_evolving_array_type(evolved_type);
    if (result_type == unreachable_never_type
        || reference->parent && is_non_null_expression(reference->parent) && !(result_type->flags_ & TypeFlagsNever)
            && (get_type_with_facts(result_type, TypeFactsNEUndefinedOrNull)->flags_ & TypeFlagsNever)) {
        return declared_type;
    }
    return result_type;
}

FlowType stop_flow_analysis(FlowState* f) {
    flow_analysis_disabled = true;
    report_flow_control_error(f->reference);
    return FlowType{.t = error_type};
}

INLINE int find_shared_flow(FlowState* f, FlowNode* flow) {
    int start = f->shared_flow_start, count = len(shared_flows);
    for (int i = start; i < min(count, start + 16); ++i)
        if (shared_flows[i].flow == flow) return i;
    return count - start <= 16 ? -1 : find_far_shared_flow(f, flow);
}

SLOW int find_far_shared_flow(FlowState* f, FlowNode* flow) {
    auto known = far_shared_flows.lookup(FlowStateKey{flow, f->walk});
    return known ? known->v : -1;
}

FlowType get_type_at_flow_node(FlowState* f, FlowNode* flow) {
    if (f->depth == 2000) return stop_flow_analysis(f);
    auto depth = f->depth++;
    f->deepest = max(f->deepest, f->depth);
    FlowNode* shared_flow{};
    while (true) {
        auto flags = flow->flags;
        if (flags & FlowFlagsShared) {
            if (int i = find_shared_flow(f, flow); i >= 0) {
                f->depth = depth;
                return shared_flows[i].flow_type;
            }
            shared_flow = flow;
        }
        FlowType t{};
        if (flags & FlowFlagsAssignment) {
            if (!(flow->names & f->root)) {
                flow = flow->skip;
                continue;
            }
            if (!(flow->own & f->names)) {
                flow = flow->antecedent;
                continue;
            }
            t = get_type_at_flow_assignment(f, flow);
            if (t.is_nil()) {
                flow = flow->antecedent;
                continue;
            }
        } else if (flags & FlowFlagsCall) {
            if (!has_no_effects(flow)) t = get_type_at_flow_call(f, flow);
            if (t.is_nil()) {
                flow = flow->antecedent;
                continue;
            }
        } else if (flags & FlowFlagsCondition) {
            if (can_narrow(f, flow)) {
                t = known_flow_type(f, flow, [&] { return get_type_at_flow_condition(f, flow); });
            } else if (shared_flow) {
                t = get_type_at_flow_node(f, flow->antecedent);
            } else {
                if (f->depth++ == 2000) {
                    f->depth = depth;
                    return stop_flow_analysis(f);
                }
                f->deepest = max(f->deepest, f->depth);
                flow = flow->antecedent;
                continue;
            }
        } else if (flags & FlowFlagsSwitchClause) {
            t = known_flow_type(f, flow, [&] { return get_type_at_switch_clause(f, flow); });
        } else if (flags & FlowFlagsBranchLabel) {
            auto antecedents = get_branch_label_antecedents(flow, f->reduce_labels);
            if (!antecedents->next) {
                flow = antecedents->flow;
                continue;
            }
            t = known_flow_type(f, flow, [&] { return get_type_at_flow_branch_label(f, flow, antecedents); });
        } else if (flags & FlowFlagsLoopLabel) {
            if (!flow->antecedents->next) {
                flow = flow->antecedents->flow;
                continue;
            }
            t = get_type_at_flow_loop_label(f, flow);
        } else if (flags & FlowFlagsArrayMutation) {
            t = get_type_at_flow_array_mutation(f, flow);
            if (t.is_nil()) {
                flow = flow->antecedent;
                continue;
            }
        } else if (flags & FlowFlagsReduceLabel) {
            ++doubts;
            f->reduce_labels.push(flow->node->as_flow_reduce_label_data());
            t = get_type_at_flow_node(f, flow->antecedent);
            f->reduce_labels.pop();
        } else if (flags & FlowFlagsStart) {
            auto container = flow->node;
            if (container && container != f->flow_container && !is_property_access_expression(f->reference)
                && !is_element_access_expression(f->reference)
                && !(f->reference->kind == KindThisKeyword && !is_arrow_function(container))) {
                flow = container->flow_node_data()->flow_node;
                continue;
            }
            t = FlowType{.t = f->initial_type};
        } else {
            t = FlowType{.t = convert_auto_to_any(f->declared_type)};
        }
        if (shared_flow) {
            if (len(shared_flows) - f->shared_flow_start >= 16 && find_shared_flow(f, shared_flow) < 0)
                far_shared_flows.set(FlowStateKey{shared_flow, f->walk}, len(shared_flows));
            shared_flows.push(SharedFlow{.flow = shared_flow, .flow_type = t});
        }
        f->depth = depth;
        return t;
    }
}

FlowType known_flow_type(FlowState* f, FlowNode* flow, const auto& find) {
    if (len(f->reduce_labels) || inline_level || open_loops || effects_lookups || open_flows > 1
        || f->declared_type == auto_type || f->declared_type == auto_array_type)
        return find();
    if (f->ref_key.is_zero()) f->ref_key = get_flow_reference_key(f);
    if (f->ref_key == non_dotted_name_cache_key) return find();
    auto key = FlowLoopKey{.flow_node = flow, .ref_key = f->ref_key};
    if (auto known = known_flow_types.lookup(key); known && f->depth + known->v.depth < 2000) {
        f->deepest = max(f->deepest, f->depth + known->v.depth);
        return FlowType{.t = known->v.t};
    }
    auto deepest = std::exchange(f->deepest, f->depth);
    auto t = find();
    if (t.incomplete || t.t == silent_never_type || t.t == unreachable_never_type || flow_analysis_disabled) ++doubts;
    if (f->deepest - f->depth > 2 && f->start_doubts == doubts)
        known_flow_types.set(key, KnownFlowType{.t = t.t, .depth = f->deepest - f->depth});
    f->deepest = max(f->deepest, deepest);
    return t;
}

FlowType get_type_at_flow_assignment(FlowState* f, FlowNode* flow) {
    auto node = flow->node;
    if (is_matching_reference(f->reference, node)) {
        if (!is_reachable_flow_node(flow)) return FlowType{.t = unreachable_never_type};
        if (get_assignment_target_kind(node) == AssignmentKindCompound) {
            auto flow_type = get_type_at_flow_node(f, flow->antecedent);
            return new_flow_type(get_base_type_of_literal_type(flow_type.t), flow_type.incomplete);
        }
        if (f->declared_type == auto_type || f->declared_type == auto_array_type) {
            if (is_empty_array_assignment(node)) return FlowType{.t = get_evolving_array_type(never_type)};
            auto assigned_type = get_widened_literal_type(get_initial_or_assigned_type(f, flow));
            if (is_type_assignable_to(assigned_type, f->declared_type)) return FlowType{.t = assigned_type};
            return FlowType{.t = any_array_type};
        }
        auto t = f->declared_type;
        if (is_in_compound_like_assignment(node)) t = get_base_type_of_literal_type(t);
        if (t->flags_ & TypeFlagsUnion)
            return FlowType{.t = get_assignment_reduced_type(t, get_initial_or_assigned_type(f, flow))};
        return FlowType{.t = t};
    }
    if (contains_matching_reference(f->reference, node)) {
        if (!is_reachable_flow_node(flow)) return FlowType{.t = unreachable_never_type};
        if (is_variable_declaration(node) && (is_in_js_file(node) || Ast::is_var_const_like(node))) {
            if (auto init = node->initializer(); init && is_function_expression_or_arrow_function(init))
                return get_type_at_flow_node(f, flow->antecedent);
        }
        return FlowType{.t = f->declared_type};
    }
    if (is_variable_declaration(node) && is_for_in_statement(node->parent->parent)
        && (is_matching_reference(f->reference, node->parent->parent->expression())
            || optional_chain_contains_reference(node->parent->parent->expression(), f->reference))) {
        return FlowType{.t = get_non_nullable_type_if_needed(
                            finalize_evolving_array_type(get_type_at_flow_node(f, flow->antecedent).t))};
    }
    return FlowType{};
}

Type* get_initial_or_assigned_type(FlowState* f, FlowNode* flow) {
    ++doubts;
    if (is_variable_declaration(flow->node) || is_binding_element(flow->node))
        return get_narrowable_type_for_reference(get_initial_type(flow->node), f->reference, CheckModeNormal);
    return get_narrowable_type_for_reference(get_assigned_type(flow->node), f->reference, CheckModeNormal);
}

bool is_empty_array_assignment(Node* node) {
    return is_variable_declaration(node) && node->initializer() && is_empty_array_literal(node->initializer())
        || !is_binding_element(node) && is_binary_expression(node->parent)
        && is_empty_array_literal(node->parent->as_binary_expression()->right);
}

FlowType get_type_at_flow_call(FlowState* f, FlowNode* flow) {
    if (auto signature = get_effects_signature_at(flow)) {
        auto predicate = get_type_predicate_of_signature(signature);
        if (predicate
            && (predicate->kind == TypePredicateKindAssertsThis
                || predicate->kind == TypePredicateKindAssertsIdentifier)) {
            auto flow_type = get_type_at_flow_node(f, flow->antecedent);
            auto t = finalize_evolving_array_type(flow_type.t);
            Type* narrowed_type{};
            if (predicate->t) {
                narrowed_type = narrow_type_by_type_predicate(f, t, predicate, flow->node, true);
            } else if (predicate->kind == TypePredicateKindAssertsIdentifier && predicate->parameter_index >= 0
                       && int(predicate->parameter_index) < len(flow->node->arguments())) {
                narrowed_type = narrow_type_by_assertion(f, t, flow->node->arguments()[predicate->parameter_index]);
            } else {
                narrowed_type = t;
            }
            if (narrowed_type == t) return flow_type;
            return new_flow_type(narrowed_type, flow_type.incomplete);
        }
        if (get_return_type_of_signature(signature)->flags_ & TypeFlagsNever)
            return FlowType{.t = unreachable_never_type};
    }
    return FlowType{};
}

Type* narrow_type_by_type_predicate(FlowState* f, Type* t, TypePredicate* predicate, Node* call_expression,
                                    bool assume_true) {
    if (predicate->t
        && !(is_type_any(t) && (predicate->t == global_object_type || predicate->t == global_function_type))) {
        if (auto predicate_argument = get_type_predicate_argument(predicate, call_expression)) {
            if (is_matching_reference(f->reference, predicate_argument))
                return get_narrowed_type(t, predicate->t, assume_true, false);
            if (strict_null_checks && optional_chain_contains_reference(predicate_argument, f->reference)
                && (assume_true && !has_type_facts(predicate->t, TypeFactsEQUndefined)
                    || !assume_true && every_type(predicate->t, [this](Type* a0) { return is_nullable_type(a0); }))) {
                t = get_adjusted_type_with_facts(t, TypeFactsNEUndefinedOrNull);
            }
            auto access = get_discriminant_property_access(f, predicate_argument, t);
            if (access)
                return narrow_type_by_discriminant(t, access, [&](Type* t) -> Type* {
                    return get_narrowed_type(t, predicate->t, assume_true, false);
                });
        }
    }
    return t;
}

Type* narrow_type_by_assertion(FlowState* f, Type* t, Node* expr) {
    auto node = skip_parentheses(expr);
    if (node->kind == KindFalseKeyword) return unreachable_never_type;
    if (node->kind == KindBinaryExpression) {
        if (node->as_binary_expression()->operator_token->kind == KindAmpersandAmpersandToken)
            return narrow_type_by_assertion(f, narrow_type_by_assertion(f, t, node->as_binary_expression()->left),
                                            node->as_binary_expression()->right);
        if (node->as_binary_expression()->operator_token->kind == KindBarBarToken) {
            return get_union_type(few<Type*>(narrow_type_by_assertion(f, t, node->as_binary_expression()->left),
                                             narrow_type_by_assertion(f, t, node->as_binary_expression()->right)));
        }
    }
    return narrow_type(f, t, node, true);
}

FlowType get_type_at_flow_condition(FlowState* f, FlowNode* flow) {
    auto flow_type = get_type_at_flow_node(f, flow->antecedent);
    if (flow_type.t->flags_ & TypeFlagsNever) return flow_type;
    auto assume_true = (flow->flags & FlowFlagsTrueCondition) != FlowFlags(0);
    auto non_evolving_type = finalize_evolving_array_type(flow_type.t);
    Type* narrowed_type{};
    if (flow->flags & FlowFlagsNonNullish) {
        auto node = skip_outer_expressions(flow->node, OEKAll);
        narrowed_type =
            narrow_type_by_truthiness(f, narrow_type_by_optionality(f, non_evolving_type, node, true), node, false);
    } else {
        narrowed_type = narrow_type(f, non_evolving_type, flow->node, assume_true);
    }
    if (narrowed_type == non_evolving_type) return flow_type;
    return new_flow_type(narrowed_type, flow_type.incomplete);
}

Type* narrow_type(FlowState* f, Type* t, Node* expr, bool assume_true) {
    if (is_expression_of_optional_chain_root(expr)
        || is_binary_expression(expr->parent)
            && (expr->parent->as_binary_expression()->operator_token->kind == KindQuestionQuestionToken
                || expr->parent->as_binary_expression()->operator_token->kind == KindQuestionQuestionEqualsToken)
            && expr->parent->as_binary_expression()->left == expr) {
        return narrow_type_by_optionality(f, t, expr, assume_true);
    }
    switch (expr->kind) {
        case KindIdentifier: {
            if (!is_matching_reference(f->reference, expr) && inline_level < 5) {
                if (auto symbol = get_resolved_symbol(expr); is_constant_variable(symbol)) {
                    auto declaration = symbol->value_declaration();
                    if (declaration && is_variable_declaration(declaration) && !declaration->type()
                        && declaration->initializer() && is_constant_reference(f->reference)) {
                        ++inline_level;
                        auto result = narrow_type(f, t, declaration->initializer(), assume_true);
                        --inline_level;
                        return result;
                    }
                }
            }
            [[fallthrough]];
        }
        case KindThisKeyword: case KindSuperKeyword: case KindPropertyAccessExpression:
        case KindElementAccessExpression: return narrow_type_by_truthiness(f, t, expr, assume_true);
        case KindCallExpression: return narrow_type_by_call_expression(f, t, expr, assume_true);
        case KindParenthesizedExpression: case KindNonNullExpression:
        case KindSatisfiesExpression: return narrow_type(f, t, expr->expression(), assume_true);
        case KindBinaryExpression:
            return narrow_type_by_binary_expression(f, t, expr->as_binary_expression(), assume_true);
        case KindPrefixUnaryExpression:
            if (expr->as_prefix_unary_expression()->operator_ == KindExclamationToken)
                return narrow_type(f, t, expr->as_prefix_unary_expression()->operand, !assume_true);
            break;
    }
    return t;
}

Type* narrow_type_by_optionality(FlowState* f, Type* t, Node* expr, bool assume_present) {
    if (is_matching_reference(f->reference, expr))
        return get_adjusted_type_with_facts(t,
                                            assume_present ? TypeFactsNEUndefinedOrNull : TypeFactsEQUndefinedOrNull);
    if (auto access = get_discriminant_property_access(f, expr, t)) {
        return narrow_type_by_discriminant(t, access, [&](Type* t) -> Type* {
            return get_type_with_facts(t, assume_present ? TypeFactsNEUndefinedOrNull : TypeFactsEQUndefinedOrNull);
        });
    }
    return t;
}

Type* narrow_type_by_truthiness(FlowState* f, Type* t, Node* expr, bool assume_true) {
    if (is_matching_reference(f->reference, expr))
        return get_adjusted_type_with_facts(t, assume_true ? TypeFactsTruthy : TypeFactsFalsy);
    if (strict_null_checks && assume_true && optional_chain_contains_reference(expr, f->reference))
        t = get_adjusted_type_with_facts(t, TypeFactsNEUndefinedOrNull);
    if (auto access = get_discriminant_property_access(f, expr, t)) {
        return narrow_type_by_discriminant(t, access, [&](Type* t) -> Type* {
            return get_type_with_facts(t, assume_true ? TypeFactsTruthy : TypeFactsFalsy);
        });
    }
    return t;
}

Type* narrow_type_by_call_expression(FlowState* f, Type* t, Node* call_expression, bool assume_true) {
    if (has_matching_argument(call_expression, f->reference)) {
        TypePredicate* predicate{};
        if (assume_true || !is_call_chain(call_expression)) {
            if (auto signature = get_effects_signature(call_expression))
                predicate = get_type_predicate_of_signature(signature);
        }
        if (predicate && (predicate->kind == TypePredicateKindThis || predicate->kind == TypePredicateKindIdentifier))
            return narrow_type_by_type_predicate(f, t, predicate, call_expression, assume_true);
    }
    if (contains_missing_type(t) && is_access_expression(f->reference)
        && is_property_access_expression(call_expression->expression())) {
        auto call_access = call_expression->expression();
        if (is_matching_reference(f->reference->expression(), get_reference_candidate(call_access->expression()))
            && is_identifier(call_access->name()) && call_access->name()->text() == "hasOwnProperty"
            && len(call_expression->arguments()) == 1) {
            auto argument = call_expression->arguments()[0];
            if (auto [accessed_name, ok] = get_accessed_property_name(f->reference);
                ok && is_string_literal_like(argument) && accessed_name == argument->text()) {
                return get_type_with_facts(t, assume_true ? TypeFactsNEUndefined : TypeFactsEQUndefined);
            }
        }
    }
    return t;
}

Type* narrow_type_by_binary_expression(FlowState* f, Type* t, BinaryExpression* expr, bool assume_true) {
    switch (expr->operator_token->kind) {
        case KindEqualsToken: case KindBarBarEqualsToken: case KindAmpersandAmpersandEqualsToken:
        case KindQuestionQuestionEqualsToken:
            return narrow_type_by_truthiness(f, narrow_type(f, t, expr->right, assume_true), expr->left, assume_true);
        case KindEqualsEqualsToken: case KindExclamationEqualsToken: case KindEqualsEqualsEqualsToken:
        case KindExclamationEqualsEqualsToken: {
            auto operator_ = expr->operator_token->kind;
            auto left = get_reference_candidate(expr->left);
            auto right = get_reference_candidate(expr->right);
            if (left->kind == KindTypeOfExpression && is_string_literal_like(right))
                return narrow_type_by_typeof(f, t, left->as_type_of_expression(), operator_, right, assume_true);
            if (right->kind == KindTypeOfExpression && is_string_literal_like(left))
                return narrow_type_by_typeof(f, t, right->as_type_of_expression(), operator_, left, assume_true);
            if (is_matching_reference(f->reference, left))
                return narrow_type_by_equality(t, operator_, right, assume_true);
            if (is_matching_reference(f->reference, right))
                return narrow_type_by_equality(t, operator_, left, assume_true);
            if (strict_null_checks) {
                if (optional_chain_contains_reference(left, f->reference))
                    t = narrow_type_by_optional_chain_containment(f, t, operator_, right, assume_true);
                else if (optional_chain_contains_reference(right, f->reference))
                    t = narrow_type_by_optional_chain_containment(f, t, operator_, left, assume_true);
            }
            if (auto left_access = get_discriminant_property_access(f, left, t))
                return narrow_type_by_discriminant_property(t, left_access, operator_, right, assume_true);
            if (auto right_access = get_discriminant_property_access(f, right, t))
                return narrow_type_by_discriminant_property(t, right_access, operator_, left, assume_true);
            if (is_matching_constructor_reference(f, left))
                return narrow_type_by_constructor(t, operator_, right, assume_true);
            if (is_matching_constructor_reference(f, right))
                return narrow_type_by_constructor(t, operator_, left, assume_true);
            if (is_boolean_literal(right) && !is_access_expression(left))
                return narrow_type_by_boolean_comparison(f, t, left, right, operator_, assume_true);
            if (is_boolean_literal(left) && !is_access_expression(right))
                return narrow_type_by_boolean_comparison(f, t, right, left, operator_, assume_true);
            break;
        }
        case KindInstanceOfKeyword: return narrow_type_by_instanceof(f, t, expr, assume_true);
        case KindInKeyword: {
            if (is_private_identifier(expr->left))
                return narrow_type_by_private_identifier_in_in_expression(f, t, expr, assume_true);
            auto target = get_reference_candidate(expr->right);
            if (contains_missing_type(t) && is_access_expression(f->reference)
                && is_matching_reference(f->reference->expression(), target)) {
                if (auto left_type = get_type_of_expression(expr->left); is_type_usable_as_property_name(left_type)) {
                    if (auto [accessed_name, ok] = get_accessed_property_name(f->reference);
                        ok && accessed_name == get_property_name_from_type(left_type))
                        return get_type_with_facts(t, assume_true ? TypeFactsNEUndefined : TypeFactsEQUndefined);
                }
            }
            if (is_matching_reference(f->reference, target)) {
                auto left_type = get_type_of_expression(expr->left);
                if (is_type_usable_as_property_name(left_type))
                    return narrow_type_by_in_keyword(f, t, left_type, assume_true);
            }
            break;
        }
        case KindCommaToken: return narrow_type(f, t, expr->right, assume_true);
        case KindAmpersandAmpersandToken:
            if (assume_true) return narrow_type(f, narrow_type(f, t, expr->left, true), expr->right, true);
            return get_union_type(
                few<Type*>(narrow_type(f, t, expr->left, false), narrow_type(f, t, expr->right, false)));
        case KindBarBarToken:
            if (assume_true)
                return get_union_type(
                    few<Type*>(narrow_type(f, t, expr->left, true), narrow_type(f, t, expr->right, true)));
            return narrow_type(f, narrow_type(f, t, expr->left, false), expr->right, false);
    }
    return t;
}

Type* narrow_type_by_equality(Type* t, Ast::Kind operator_, Node* value, bool assume_true) {
    if (t->flags_ & TypeFlagsAny) return t;
    if (operator_ == KindExclamationEqualsToken || operator_ == KindExclamationEqualsEqualsToken)
        assume_true = !assume_true;
    auto value_type = get_type_of_expression(value);
    auto double_equals = operator_ == KindEqualsEqualsToken || operator_ == KindExclamationEqualsToken;
    if (value_type->flags_ & TypeFlagsNullable) {
        if (!strict_null_checks) return t;
        TypeFacts facts{};
        if (double_equals) facts = assume_true ? TypeFactsEQUndefinedOrNull : TypeFactsNEUndefinedOrNull;
        else if (value_type->flags_ & TypeFlagsNull) facts = assume_true ? TypeFactsEQNull : TypeFactsNENull;
        else facts = assume_true ? TypeFactsEQUndefined : TypeFactsNEUndefined;
        return get_adjusted_type_with_facts(t, facts);
    }
    if (assume_true) {
        if (!double_equals && ((t->flags_ & TypeFlagsUnknown) || some_type(t, [this](Type* a0) {
                                   return is_empty_anonymous_object_type(a0);
                               }))) {
            if ((value_type->flags_ & (TypeFlagsPrimitive | TypeFlagsNonPrimitive))
                || is_empty_anonymous_object_type(value_type))
                return value_type;
            if (value_type->flags_ & TypeFlagsObject) return non_primitive_type;
        }
        if (!double_equals && (value_type->flags_ & TypeFlagsPrimitive) && is_uniform_union_type(t)) {
            auto regular_type = get_regular_type_of_literal_type(value_type);
            if (union_contains_type(t, regular_type, false)) return regular_type;
        }
        auto filtered_type = filter_type(t, [&](Type* t) {
            return are_types_comparable(t, value_type)
                || double_equals && is_coercible_under_double_equals(t, value_type);
        });
        return replace_primitives_with_literals(filtered_type, value_type);
    }
    if (is_unit_type(value_type)) {
        if (is_uniform_union_type(t)) {
            auto filtered_type = remove_type(t, get_regular_type_of_literal_type(value_type));
            if (filtered_type != t) return filtered_type;
        }
        return filter_type(t, [&](Type* t) { return !(is_unit_like_type(t) && are_types_comparable(t, value_type)); });
    }
    return t;
}

Type* narrow_type_by_typeof(FlowState* f, Type* t, TypeOfExpression* type_of_expr, Ast::Kind operator_, Node* literal,
                            bool assume_true) {
    if (operator_ == KindExclamationEqualsToken || operator_ == KindExclamationEqualsEqualsToken)
        assume_true = !assume_true;
    if (auto target = get_reference_candidate(type_of_expr->expression); !is_matching_reference(f->reference, target)) {
        if (strict_null_checks && optional_chain_contains_reference(target, f->reference)
            && assume_true == (literal->text() != "undefined"))
            t = get_adjusted_type_with_facts(t, TypeFactsNEUndefinedOrNull);
        if (auto property_access = get_discriminant_property_access(f, target, t)) {
            return narrow_type_by_discriminant(t, property_access, [&](Type* t) -> Type* {
                return narrow_type_by_literal_expression(t, literal, assume_true);
            });
        }
        return t;
    }
    return narrow_type_by_literal_expression(t, literal, assume_true);
}

Type* narrow_type_by_literal_expression(Type* t, Node* literal, bool assume_true) {
    if (assume_true) return narrow_type_by_type_name(t, literal->text());
    auto [facts, ok] = typeof_ne_facts.find(literal->text());
    if (!ok) facts = TypeFactsTypeofNEHostObject;
    return get_adjusted_type_with_facts(t, facts);
}

Type* narrow_type_by_type_name(Type* t, Str type_name) {
    if (type_name == "string") {
        return narrow_type_by_type_facts(t, string_type, TypeFactsTypeofEQString);
    } else if (type_name == "number") {
        return narrow_type_by_type_facts(t, number_type, TypeFactsTypeofEQNumber);
    } else if (type_name == "bigint") {
        return narrow_type_by_type_facts(t, bigint_type, TypeFactsTypeofEQBigInt);
    } else if (type_name == "boolean") {
        return narrow_type_by_type_facts(t, boolean_type, TypeFactsTypeofEQBoolean);
    } else if (type_name == "symbol") {
        return narrow_type_by_type_facts(t, es_symbol_type, TypeFactsTypeofEQSymbol);
    } else if (type_name == "object") {
        if (t->flags_ & TypeFlagsAny) return t;
        return get_union_type(few<Type*>(narrow_type_by_type_facts(t, non_primitive_type, TypeFactsTypeofEQObject),
                                         narrow_type_by_type_facts(t, null_type, TypeFactsEQNull)));
    } else if (type_name == "function") {
        if (t->flags_ & TypeFlagsAny) return t;
        return narrow_type_by_type_facts(t, global_function_type, TypeFactsTypeofEQFunction);
    } else if (type_name == "undefined") {
        return narrow_type_by_type_facts(t, undefined_type, TypeFactsEQUndefined);
    }
    return narrow_type_by_type_facts(t, non_primitive_type, TypeFactsTypeofEQHostObject);
}

Type* narrow_type_by_type_facts(Type* t, Type* implied_type, TypeFacts facts) {
    return map_type(t, [&](Type* t) -> Type* {
        if (is_type_related_to(t, implied_type, strict_subtype_relation)) {
            if (has_type_facts(t, facts)) return t;
            return never_type;
        } else if (is_type_subtype_of(implied_type, t)) {
            return implied_type;
        } else if (has_type_facts(t, facts)) {
            return get_intersection_type(few<Type*>(t, implied_type));
        }
        return never_type;
    });
}

Type* narrow_type_by_discriminant_property(Type* t, Node* access, Ast::Kind operator_, Node* value, bool assume_true) {
    if ((operator_ == KindEqualsEqualsEqualsToken || operator_ == KindExclamationEqualsEqualsToken)
        && (t->flags_ & TypeFlagsUnion)) {
        if (auto key_property_name = get_key_property_name(t); key_property_name != "") {
            if (auto [accessed_name, ok] = get_accessed_property_name(access);
                ok && key_property_name == accessed_name) {
                if (auto candidate = get_constituent_type_for_key_type(t, get_type_of_expression(value))) {
                    if (assume_true && operator_ == KindEqualsEqualsEqualsToken
                        || !assume_true && operator_ == KindExclamationEqualsEqualsToken) {
                        return candidate;
                    }
                    if (auto prop_type = get_type_of_property_of_type(candidate, key_property_name);
                        prop_type && is_unit_type(prop_type))
                        return remove_type(t, candidate);
                    return t;
                }
            }
        }
    }
    return narrow_type_by_discriminant(
        t, access, [&](Type* t) -> Type* { return narrow_type_by_equality(t, operator_, value, assume_true); });
}

Type* narrow_type_by_discriminant(Type* t, Node* access, Func<Type*(Type*)> narrow_type) {
    auto [prop_name, ok] = get_accessed_property_name(access);
    if (!ok) return t;
    auto optional_chain = is_optional_chain(access);
    auto remove_nullable = strict_null_checks && (optional_chain || is_non_null_access(access))
        && maybe_type_of_kind(t, TypeFlagsNullable);
    auto non_null_type = t;
    if (remove_nullable) non_null_type = get_type_with_facts(t, TypeFactsNEUndefinedOrNull);
    auto prop_type = get_type_of_property_of_type(non_null_type, prop_name);
    if (!prop_type) return t;
    if (remove_nullable && optional_chain) prop_type = get_optional_type(prop_type, false);
    auto narrowed_prop_type = narrow_type(prop_type);
    return filter_type(t, [&](Type* t) -> bool {
        auto discriminant_type = or_else(get_type_of_property_or_index_signature_of_type(t, prop_name), unknown_type);
        return !(discriminant_type->flags_ & TypeFlagsNever) && !(narrowed_prop_type->flags_ & TypeFlagsNever)
            && are_types_comparable(narrowed_prop_type, discriminant_type);
    });
}

bool is_matching_constructor_reference(FlowState* f, Node* expr) {
    Node* name{};
    if (is_property_access_expression(expr)) name = expr->as_property_access_expression()->name();
    else if (is_element_access_expression(expr)
             && is_string_literal_like(expr->as_element_access_expression()->argument_expression))
        name = expr->as_element_access_expression()->argument_expression;
    return name && name->text() == "constructor" && is_matching_reference(f->reference, expr->expression());
}

Type* narrow_type_by_constructor(Type* t, Ast::Kind operator_, Node* identifier, bool assume_true) {
    if (assume_true && operator_ != KindEqualsEqualsToken && operator_ != KindEqualsEqualsEqualsToken
        || !assume_true && operator_ != KindExclamationEqualsToken && operator_ != KindExclamationEqualsEqualsToken) {
        return t;
    }
    auto identifier_type = get_type_of_expression(identifier);
    if (!is_function_type(identifier_type) && !is_constructor_type(identifier_type)) return t;
    auto prototype_property = get_property_of_type(identifier_type, "prototype");
    if (!prototype_property) return t;
    auto prototype_type = get_type_of_symbol(prototype_property);
    Type* candidate = !is_type_any(prototype_type) ? prototype_type : nullptr;
    if (!candidate || candidate == global_object_type || candidate == global_function_type) return t;
    if (is_type_any(t)) return candidate;
    return filter_type(t, [&](Type* t) { return is_constructed_by(t, candidate); });
}

bool is_constructed_by(Type* source, Type* target) {
    if ((source->flags_ & TypeFlagsObject) && (source->object_flags_ & ObjectFlagsClass)
        || (target->flags_ & TypeFlagsObject) && (target->object_flags_ & ObjectFlagsClass)) {
        return source->symbol_ == target->symbol_;
    }
    return is_type_subtype_of(source, target);
}

Type* narrow_type_by_boolean_comparison(FlowState* f, Type* t, Node* expr, Node* bool_value, Ast::Kind operator_,
                                        bool assume_true) {
    assume_true = (assume_true != (bool_value->kind == KindTrueKeyword))
        != (operator_ != KindExclamationEqualsEqualsToken && operator_ != KindExclamationEqualsToken);
    return narrow_type(f, t, expr, assume_true);
}

Type* narrow_type_by_instanceof(FlowState* f, Type* t, BinaryExpression* expr, bool assume_true) {
    auto left = get_reference_candidate(expr->left);
    if (!is_matching_reference(f->reference, left)) {
        if (assume_true && strict_null_checks && optional_chain_contains_reference(left, f->reference))
            return get_adjusted_type_with_facts(t, TypeFactsNEUndefinedOrNull);
        return t;
    }
    auto right = expr->right;
    auto right_type = get_type_of_expression(right);
    if (!is_type_derived_from(right_type, global_object_type)) return t;
    TypePredicate* predicate{};
    if (auto signature = get_effects_signature(expr->as_node()); signature)
        predicate = get_type_predicate_of_signature(signature);
    if (predicate && predicate->kind == TypePredicateKindIdentifier && predicate->parameter_index == 0)
        return get_narrowed_type(t, predicate->t, assume_true, true);
    if (!is_type_derived_from(right_type, global_function_type)) return t;
    auto instance_type = map_type(right_type, [this](Type* a0) mutable -> Type* { return get_instance_type(a0); });
    if (is_type_any(t) && (instance_type == global_object_type || instance_type == global_function_type)
        || !assume_true
            && !((instance_type->flags_ & TypeFlagsObject) && !is_empty_anonymous_object_type(instance_type))) {
        return t;
    }
    return get_narrowed_type(t, instance_type, assume_true, true);
}

Type* get_narrowed_type(Type* t, Type* candidate, bool assume_true, bool check_derived) {
    if (!(t->flags_ & TypeFlagsUnion)) return get_narrowed_type_worker(t, candidate, assume_true, check_derived);
    auto key =
        NarrowedTypeKey{.t = t, .candidate = candidate, .assume_true = assume_true, .check_derived = check_derived};
    if (auto [narrowed_type, ok] = narrowed_types.find(key); ok) return narrowed_type;
    auto narrowed_type = get_narrowed_type_worker(t, candidate, assume_true, check_derived);
    narrowed_types.set(key, narrowed_type);
    return narrowed_type;
}

Type* get_narrowed_type_worker(Type* t, Type* candidate, bool assume_true, bool check_derived) {
    if (!assume_true) {
        if (t == candidate) return never_type;
        if (check_derived) return filter_type(t, [&](Type* t) { return !is_type_derived_from(t, candidate); });
        if (t->flags_ & TypeFlagsUnknown) t = unknown_union_type;
        auto true_type = get_narrowed_type(t, candidate, true, false);
        return recombine_unknown_type(filter_type(t, [&](Type* t) { return !is_type_subset_of(t, true_type); }));
    }
    if (t->flags_ & TypeFlagsAnyOrUnknown || t == candidate) return candidate;
    Str key_property_name = t->flags_ & TypeFlagsUnion ? get_key_property_name(t) : "";
    Str tag_name =
        len(t->distributed()) >= 10 && !check_derived ? get_key_property_candidate_name(t->distributed()) : "";
    auto tag_of = [&](Type* t) -> Type* {
        auto tag = tag_name != "" ? get_type_of_property_of_type(t, tag_name) : nullptr;
        return tag && is_string_literal_outside_enum(tag) ? get_regular_type_of_literal_type(tag) : nullptr;
    };
    auto narrowed_type = this->map_type(candidate, [&](Type* n) -> Type* {
        auto matching = t;
        if (key_property_name != "") {
            if (auto discriminant = get_type_of_property_of_type(n, key_property_name); discriminant) {
                if (auto constituent = get_constituent_type_for_key_type(t, discriminant); constituent)
                    matching = constituent;
            }
        }
        auto tag = tag_of(n);
        auto directly_related = map_type(matching, [&](Type* t) -> Type* {
            if (tag)
                if (auto other = tag_of(t); other && other != tag) return never_type;
            if (check_derived)
                return is_type_derived_from(t, n) ? t : is_type_derived_from(n, t) ? n : never_type.get();
            if (is_type_strict_subtype_of(t, n)) return t;
            else if (is_type_strict_subtype_of(n, t)) return n;
            else if (is_type_subtype_of(t, n)) return t;
            else if (is_type_subtype_of(n, t)) return n;
            return never_type;
        });
        if (!(directly_related->flags_ & TypeFlagsNever)) return directly_related;
        auto is_related = [&](Type* a0, Type* a1) {
            return check_derived ? is_type_derived_from(a0, a1) : is_type_subtype_of(a0, a1);
        };
        return this->map_type(t, [&](Type* t) -> Type* {
            if (maybe_type_of_kind(t, TypeFlagsInstantiable)) {
                auto constraint = or_else(get_base_constraint_of_type(t), unknown_type);
                if (is_related(n, constraint)) return get_intersection_type(few<Type*>(t, n));
            }
            return never_type;
        });
    });
    if (!(narrowed_type->flags_ & TypeFlagsNever)) return narrowed_type;
    else if (is_type_subtype_of(candidate, t)) return candidate;
    else if (is_type_assignable_to(t, candidate)) return t;
    else if (is_type_assignable_to(candidate, t)) return candidate;
    return get_intersection_type(few<Type*>(t, candidate));
}

Type* get_instance_type(Type* constructor_type) {
    auto prototype_property_type = get_type_of_property_of_type(constructor_type, "prototype");
    if (prototype_property_type && !is_type_any(prototype_property_type)) return prototype_property_type;
    auto construct_signatures = get_signatures_of_type(constructor_type, SignatureKindConstruct);
    if (len(construct_signatures) != 0) {
        return get_union_type(Core::map<Signature*, Type*>(construct_signatures, [&](Signature* signature) -> Type* {
            return get_return_type_of_signature(get_erased_signature(signature));
        }));
    }
    return empty_object_type;
}

Type* narrow_type_by_private_identifier_in_in_expression(FlowState* f, Type* t, BinaryExpression* expr,
                                                         bool assume_true) {
    if (auto target = get_reference_candidate(expr->right); !is_matching_reference(f->reference, target)) return t;
    auto symbol = get_symbol_for_private_identifier_expression(expr->left);
    if (!symbol) return t;
    auto class_symbol = symbol->parent();
    Type* target_type = has_static_modifier(symbol->value_declaration()) ? get_type_of_symbol(class_symbol)
                                                                         : get_declared_type_of_symbol(class_symbol);
    return get_narrowed_type(t, target_type, assume_true, true);
}

Type* narrow_type_by_in_keyword(FlowState* f, Type* t, Type* name_type, bool assume_true) {
    auto name = get_property_name_from_type(name_type);
    auto is_known_property = some_type(t, [&](Type* t) { return is_type_presence_possible(t, name, true); });
    if (is_known_property)
        return filter_type(t, [&](Type* t) { return is_type_presence_possible(t, name, assume_true); });
    if (assume_true) {
        auto record_symbol = get_global_record_symbol();
        if (record_symbol)
            return get_intersection_type(few<Type*>(
                t, get_type_alias_instantiation(record_symbol, slice_of<Type*>(name_type, unknown_type), nullptr)));
    }
    return t;
}

bool is_type_presence_possible(Type* t, Str prop_name, bool assume_true) {
    auto prop = get_property_of_type(t, prop_name);
    if (prop) return (prop->flags() & SymbolFlagsOptional) || (prop->check_flags() & CheckFlagsPartial) || assume_true;
    return get_applicable_index_info_for_name(t, prop_name) || !assume_true;
}

Type* narrow_type_by_optional_chain_containment(FlowState* f, Type* t, Ast::Kind operator_, Node* value,
                                                bool assume_true) {
    auto equals_operator = operator_ == KindEqualsEqualsToken || operator_ == KindEqualsEqualsEqualsToken;
    TypeFlags nullable_flags{};
    if (operator_ == KindEqualsEqualsToken || operator_ == KindExclamationEqualsToken)
        nullable_flags = TypeFlagsNullable;
    else nullable_flags = TypeFlagsUndefined;
    auto value_type = get_type_of_expression(value);
    auto remove_nullable = equals_operator != assume_true
            && every_type(value_type, [&](Type* t) { return (t->flags_ & nullable_flags) != TypeFlags(0); })
        || equals_operator == assume_true && every_type(value_type, [&](Type* t) {
               return (t->flags_ & (TypeFlagsAnyOrUnknown | nullable_flags)) == TypeFlags(0);
           });
    if (remove_nullable) return get_adjusted_type_with_facts(t, TypeFactsNEUndefinedOrNull);
    return t;
}

FlowType get_type_at_switch_clause(FlowState* f, FlowNode* flow) {
    auto data = flow->node->as_flow_switch_clause_data();
    auto expr = skip_parentheses(data->switch_statement->expression());
    auto flow_type = get_type_at_flow_node(f, flow->antecedent);
    auto non_evolving_type = finalize_evolving_array_type(flow_type.t);
    auto t = non_evolving_type;
    if (is_matching_reference(f->reference, expr)) {
        t = narrow_type_by_switch_on_discriminant(t, data);
    } else if (expr->kind == KindTypeOfExpression && is_matching_reference(f->reference, expr->expression())) {
        t = narrow_type_by_switch_on_type_of(t, data);
    } else if (expr->kind == KindTrueKeyword) {
        t = narrow_type_by_switch_on_true(f, t, data);
    } else {
        if (strict_null_checks) {
            if (optional_chain_contains_reference(expr, f->reference)) {
                t = narrow_type_by_switch_optional_chain_containment(t, data, [&](Type* t) {
                    return (t->flags_ & (TypeFlagsUndefined | TypeFlagsNever)) == TypeFlags(0);
                });
            } else if (is_type_of_expression(expr)
                       && optional_chain_contains_reference(expr->expression(), f->reference)) {
                t = narrow_type_by_switch_optional_chain_containment(t, data, [&](Type* t) {
                    return !((t->flags_ & TypeFlagsNever)
                             || (t->flags_ & TypeFlagsStringLiteral) && get_string_literal_value(t) == "undefined");
                });
            }
        }
        if (auto access = get_discriminant_property_access(f, expr, t))
            t = narrow_type_by_switch_on_discriminant_property(t, access, data);
    }
    if (t == non_evolving_type) return flow_type;
    return new_flow_type(t, flow_type.incomplete);
}

Type* narrow_type_by_switch_on_discriminant(Type* t, FlowSwitchClauseData* data) {
    auto switch_types = get_switch_clause_types(data->switch_statement);
    if (len(switch_types) == 0) return t;
    auto clause_types = switch_types.sub(data->clause_start, data->clause_end);
    auto has_default_clause = data->clause_start == data->clause_end || Slices::contains(clause_types, never_type);
    if ((t->flags_ & TypeFlagsUnknown) && !has_default_clause) {
        Slice<Type*> ground_clause_types{};
        for (auto [i, s] : enumerate(clause_types)) {
            if (s->flags_ & (TypeFlagsPrimitive | TypeFlagsNonPrimitive)) {
                if (ground_clause_types != nullptr) ground_clause_types.push(s);
            } else if (s->flags_ & TypeFlagsObject) {
                if (ground_clause_types == nullptr) ground_clause_types = clause_types.sub3(0, i, i);
                ground_clause_types.push(non_primitive_type);
            } else {
                return t;
            }
        }
        return get_union_type(ground_clause_types == nullptr ? clause_types : ground_clause_types);
    }
    auto discriminant_type = get_union_type(clause_types);
    Type* case_type{};
    if (discriminant_type->flags_ & TypeFlagsNever) {
        case_type = never_type;
    } else {
        if ((discriminant_type->flags_ & TypeFlagsPrimitive) && is_uniform_union_type(t)) {
            auto regular_type = get_regular_type_of_literal_type(discriminant_type);
            if (union_contains_type(t, regular_type, false)) case_type = regular_type;
        }
        if (!case_type) {
            auto filtered = filter_type(t, [&](Type* t) { return are_types_comparable(discriminant_type, t); });
            case_type = replace_primitives_with_literals(filtered, discriminant_type);
        }
    }
    if (!has_default_clause) return case_type;
    auto default_type = filter_type(t, [&](Type* t) -> bool {
        if (!is_unit_like_type(t)) return true;
        auto u = undefined_type;
        if (!(t->flags_ & TypeFlagsUndefined)) u = get_regular_type_of_literal_type(extract_unit_type(t));
        return !Slices::contains_func(switch_types,
                                      [&](Type* st) { return is_unit_type(st) && are_types_comparable(st, u); });
    });
    if (case_type->flags_ & TypeFlagsNever) return default_type;
    return get_union_type(few<Type*>(case_type, default_type));
}

Type* narrow_type_by_switch_on_type_of(Type* t, FlowSwitchClauseData* data) {
    auto witnesses = get_switch_clause_type_of_witnesses(data->switch_statement);
    if (witnesses == nullptr) return t;
    auto clauses = data->switch_statement->as_switch_statement()->case_block->as_case_block()->clauses->nodes;
    auto default_index = find_index<Node*>(clauses, [&](Node* clause) { return clause->kind == KindDefaultClause; });
    auto clause_start = int(data->clause_start);
    auto clause_end = int(data->clause_end);
    if ((clause_start == clause_end || default_index >= clause_start && default_index < clause_end)) {
        auto not_equal_facts = get_not_equal_facts_from_typeof_switch(clause_start, clause_end, witnesses);
        return filter_type(t, [&](Type* t) { return get_type_facts(t, not_equal_facts) == not_equal_facts; });
    }
    auto clause_witnesses = witnesses.sub(clause_start, clause_end);
    return get_union_type(Core::map<Str, Type*>(clause_witnesses, [&](Str text) -> Type* {
        if (text != "") return narrow_type_by_type_name(t, text);
        return never_type;
    }));
}

Type* narrow_type_by_switch_on_true(FlowState* f, Type* t, FlowSwitchClauseData* data) {
    auto clauses = data->switch_statement->as_switch_statement()->case_block->as_case_block()->clauses->nodes;
    auto default_index = find_index<Node*>(clauses, [&](Node* clause) { return clause->kind == KindDefaultClause; });
    auto clause_start = int(data->clause_start);
    auto clause_end = int(data->clause_end);
    auto has_default_clause = clause_start == clause_end || default_index >= clause_start && default_index < clause_end;
    for (int i = 0; i < clause_start; ++i) {
        auto clause = clauses[i];
        if (clause->kind == KindCaseClause) t = narrow_type(f, t, clause->expression(), false);
    }
    if (has_default_clause) {
        for (auto i = clause_end; i < len(clauses); ++i) {
            auto clause = clauses[i];
            if (clause->kind == KindCaseClause) t = narrow_type(f, t, clause->expression(), false);
        }
        return t;
    }
    return get_union_type(Core::map<Node*, Type*>(clauses.sub(clause_start, clause_end), [&](Node* clause) -> Type* {
        if (clause->kind == KindCaseClause) return narrow_type(f, t, clause->expression(), true);
        return never_type;
    }));
}

Type* narrow_type_by_switch_optional_chain_containment(Type* t, FlowSwitchClauseData* data,
                                                       Func<bool(Type*)> clause_check) {
    auto every_clause_checks = data->clause_start != data->clause_end
        && every(get_switch_clause_types(data->switch_statement).sub(data->clause_start, data->clause_end),
                 clause_check);
    if (every_clause_checks) return get_type_with_facts(t, TypeFactsNEUndefinedOrNull);
    return t;
}

Type* narrow_type_by_switch_on_discriminant_property(Type* t, Node* access, FlowSwitchClauseData* data) {
    if (data->clause_start < data->clause_end && (t->flags_ & TypeFlagsUnion)) {
        auto [accessed_name, _1] = get_accessed_property_name(access);
        if (accessed_name != "" && get_key_property_name(t) == accessed_name) {
            auto clause_types =
                get_switch_clause_types(data->switch_statement).sub(data->clause_start, data->clause_end);
            auto candidate = get_union_type(Core::map<Type*, Type*>(clause_types, [&](Type* s) -> Type* {
                if (auto result = get_constituent_type_for_key_type(t, s)) return result;
                return unknown_type;
            }));
            if (candidate != unknown_type) return candidate;
        }
    }
    return narrow_type_by_discriminant(
        t, access, [&](Type* t) -> Type* { return narrow_type_by_switch_on_discriminant(t, data); });
}

FlowType get_type_at_flow_branch_label(FlowState* f, FlowNode* flow, FlowList* antecedents) {
    auto antecedent_start = len(antecedent_types);
    bool subtype_reduction = false;
    bool seen_incomplete = false;
    FlowNode* bypass_flow{};
    for (auto list = antecedents; list; list = list->next) {
        auto antecedent = list->flow;
        if (!bypass_flow && (antecedent->flags & FlowFlagsSwitchClause)
            && antecedent->node->as_flow_switch_clause_data()->is_empty()) {
            bypass_flow = antecedent;
            continue;
        }
        auto flow_type = get_type_at_flow_node(f, antecedent);
        if (flow_type.t == f->declared_type && f->declared_type == f->initial_type) {
            antecedent_types = antecedent_types.to(antecedent_start);
            return FlowType{.t = flow_type.t};
        }
        if (!Slices::contains(antecedent_types.from(antecedent_start), flow_type.t)) antecedent_types.push(flow_type.t);
        if (!is_type_subset_of(flow_type.t, f->initial_type)) subtype_reduction = true;
        if (flow_type.incomplete) seen_incomplete = true;
    }
    if (bypass_flow) {
        auto flow_type = get_type_at_flow_node(f, bypass_flow);
        if (!(flow_type.t->flags_ & TypeFlagsNever)
            && !Slices::contains(antecedent_types.from(antecedent_start), flow_type.t)
            && !is_exhaustive_switch_statement(bypass_flow->node->as_flow_switch_clause_data()->switch_statement)) {
            if (flow_type.t == f->declared_type && f->declared_type == f->initial_type) {
                antecedent_types = antecedent_types.to(antecedent_start);
                return FlowType{.t = flow_type.t};
            }
            antecedent_types.push(flow_type.t);
            if (!is_type_subset_of(flow_type.t, f->initial_type)) subtype_reduction = true;
            if (flow_type.incomplete) seen_incomplete = true;
        }
    }
    auto result = new_flow_type(
        get_union_or_evolving_array_type(f, antecedent_types.from(antecedent_start),
                                         subtype_reduction ? UnionReductionSubtype : UnionReductionLiteral),
        seen_incomplete);
    antecedent_types = antecedent_types.to(antecedent_start);
    return result;
}

Type* get_union_or_evolving_array_type(FlowState* f, Slice<Type*> types, UnionReduction subtype_reduction) {
    if (is_evolving_array_type_list(types)) {
        return get_evolving_array_type(get_union_type(Core::map<Type*, Type*>(
            types, [this](Type* a0) -> Type* { return get_element_type_of_evolving_array_type(a0); })));
    }
    auto result = recombine_unknown_type(
        get_union_type_ex(same_map(types, [this](Type* a0) -> Type* { return finalize_evolving_array_type(a0); }),
                          subtype_reduction, nullptr, nullptr));
    if (result != f->declared_type && (result->flags_ & f->declared_type->flags_ & TypeFlagsUnion)
        && Slices::equal(result->as_union_type()->types_, f->declared_type->as_union_type()->types_)) {
        return f->declared_type;
    }
    return result;
}

FlowType get_type_at_flow_loop_label(FlowState* f, FlowNode* flow) {
    ++doubts;
    if (f->ref_key.is_zero()) f->ref_key = get_flow_reference_key(f);
    if (f->ref_key == non_dotted_name_cache_key) return FlowType{.t = f->declared_type};
    auto key = FlowLoopKey{.flow_node = flow, .ref_key = f->ref_key};
    if (auto cached = flow_loop_cache[key]; cached) return FlowType{.t = cached};
    for (auto loop_info : flow_loop_stack)
        if (loop_info.key == key && len(loop_info.types) != 0)
            return new_flow_type(get_union_or_evolving_array_type(f, loop_info.types, UnionReductionLiteral), true);
    auto antecedent_types = make_slice<Type*>(0, 4);
    bool subtype_reduction = false;
    FlowType first_antecedent_type{};
    for (auto list = flow->antecedents; list; list = list->next) {
        FlowType flow_type{};
        if (first_antecedent_type.is_nil()) {
            first_antecedent_type = get_type_at_flow_node(f, list->flow);
            flow_type = first_antecedent_type;
        } else {
            flow_loop_stack.push(FlowLoopInfo{.key = key, .types = antecedent_types});
            ++open_loops;
            auto save_flow_type_cache = flow_type_cache;
            flow_type_cache = nullptr;
            flow_type = get_type_at_flow_node(f, list->flow);
            flow_type_cache = save_flow_type_cache;
            flow_loop_stack.pop();
            --open_loops;
            if (auto cached = flow_loop_cache[key]; cached) return FlowType{.t = cached};
        }
        antecedent_types = append_if_unique<Type*>(antecedent_types, flow_type.t);
        if (!is_type_subset_of(flow_type.t, f->initial_type)) subtype_reduction = true;
        if (flow_type.t == f->declared_type) break;
    }
    auto result = get_union_or_evolving_array_type(f, antecedent_types,
                                                   subtype_reduction ? UnionReductionSubtype : UnionReductionLiteral);
    if (first_antecedent_type.incomplete) return new_flow_type(result, true);
    flow_loop_cache.set(key, result);
    return FlowType{.t = result};
}

FlowType get_type_at_flow_array_mutation(FlowState* f, FlowNode* flow) {
    if (f->declared_type == auto_type || f->declared_type == auto_array_type) {
        auto node = flow->node;
        Node* expr = Ast::is_call_expression(node) ? node->expression()->expression()
                                                   : node->as_binary_expression()->left->expression();
        if (is_matching_reference(f->reference, get_reference_candidate(expr))) {
            auto flow_type = get_type_at_flow_node(f, flow->antecedent);
            if (flow_type.t->object_flags_ & ObjectFlagsEvolvingArray) {
                auto evolved_type = flow_type.t;
                if (Ast::is_call_expression(node)) {
                    for (auto arg : node->arguments())
                        evolved_type = add_evolving_array_element_type(evolved_type, arg);
                } else {
                    auto index_type = get_context_free_type_of_expression(
                        node->as_binary_expression()->left->as_element_access_expression()->argument_expression);
                    if (is_type_assignable_to_kind(index_type, TypeFlagsNumberLike))
                        evolved_type =
                            add_evolving_array_element_type(evolved_type, node->as_binary_expression()->right);
                }
                return new_flow_type(evolved_type, flow_type.incomplete);
            }
            return flow_type;
        }
    }
    return FlowType{};
}

Node* get_discriminant_property_access(FlowState* f, Node* expr, Type* computed_type) {
    if ((f->declared_type->flags_ & TypeFlagsUnion) || (computed_type->flags_ & TypeFlagsUnion)) {
        if (auto access = get_candidate_discriminant_property_access(f, expr)) {
            if (auto [name, ok] = get_accessed_property_name(access); ok) {
                auto t = computed_type;
                if ((f->declared_type->flags_ & TypeFlagsUnion) && is_type_subset_of(computed_type, f->declared_type))
                    t = f->declared_type;
                if (is_discriminant_property(t, name)) return access;
            }
        }
    }
    return nullptr;
}

Node* get_candidate_discriminant_property_access(FlowState* f, Node* expr) {
    if (is_binding_pattern(f->reference) || is_function_expression_or_arrow_function(f->reference)
        || is_object_literal_method(f->reference)) {
        if (is_identifier(expr)) {
            auto symbol = get_resolved_symbol(expr);
            auto declaration = get_export_symbol_of_value_symbol_if_exported(symbol)->value_declaration();
            if (declaration && (is_binding_element(declaration) || is_parameter_declaration(declaration))
                && f->reference == declaration->parent && !declaration->initializer()
                && !has_dot_dot_dot_token(declaration)) {
                return declaration;
            }
        }
    } else if (is_access_expression(expr)) {
        if (is_matching_reference(f->reference, expr->expression())) return expr;
    } else if (is_identifier(expr)) {
        if (auto symbol = get_resolved_symbol(expr); is_constant_variable(symbol)) {
            auto declaration = symbol->value_declaration();
            auto initializer = get_candidate_variable_declaration_initializer(declaration);
            if (initializer && is_access_expression(initializer)
                && is_matching_reference(f->reference, initializer->expression()))
                return initializer;
            if (is_binding_element(declaration) && !declaration->initializer()) {
                initializer = get_candidate_variable_declaration_initializer(declaration->parent->parent);
                if (initializer && (is_identifier(initializer) || is_access_expression(initializer))
                    && is_matching_reference(f->reference, initializer)) {
                    return declaration;
                }
            }
        }
    }
    return nullptr;
}

Type* get_evolving_array_type(Type* element_type) {
    auto key = CachedTypeKey{.kind = CachedTypeKindEvolvingArrayType, .type_id = element_type->id};
    auto result = cached_types[key];
    if (!result) {
        result = new_object_type(ObjectFlagsEvolvingArray, nullptr);
        result->as_evolving_array_type()->element_type = element_type;
        cached_types.set(key, result);
    }
    return result;
}

Type* get_element_type_of_evolving_array_type(Type* t) {
    if (t->object_flags_ & ObjectFlagsEvolvingArray) return t->as_evolving_array_type()->element_type;
    return never_type;
}

bool is_evolving_array_operation_target(Node* node) {
    auto root = get_reference_root(node);
    auto parent = root->parent;
    auto is_length_push_or_unshift = is_property_access_expression(parent)
        && (parent->name()->text() == "length"
            || Ast::is_call_expression(parent->parent) && is_identifier(parent->name())
                && is_push_or_unshift_identifier(parent->name()));
    auto is_element_assignment =
        is_element_access_expression(parent) && parent->expression() == root && is_binary_expression(parent->parent)
        && parent->parent->as_binary_expression()->operator_token->kind == KindEqualsToken
        && parent->parent->as_binary_expression()->left == parent && !is_assignment_target(parent->parent)
        && is_type_assignable_to_kind(
            get_type_of_expression(parent->as_element_access_expression()->argument_expression), TypeFlagsNumberLike);
    return is_length_push_or_unshift || is_element_assignment;
}

Type* add_evolving_array_element_type(Type* evolving_array_type, Node* node) {
    auto new_element_type =
        get_regular_type_of_object_literal(get_base_type_of_literal_type(get_context_free_type_of_expression(node)));
    auto element_type = evolving_array_type->as_evolving_array_type()->element_type;
    if (is_type_subset_of(new_element_type, element_type)) return evolving_array_type;
    return get_evolving_array_type(get_union_type(few<Type*>(element_type, new_element_type)));
}

Type* finalize_evolving_array_type(Type* t) {
    if (t->object_flags_ & ObjectFlagsEvolvingArray) return get_final_array_type(t->as_evolving_array_type());
    return t;
}

Type* get_final_array_type(EvolvingArrayType* t) {
    if (!t->final_array_type) t->final_array_type = create_final_array_type(t->element_type);
    return t->final_array_type;
}

Type* create_final_array_type(Type* element_type) {
    if (element_type->flags_ & TypeFlagsNever) return auto_array_type;
    else if (element_type->flags_ & TypeFlagsUnion)
        return create_array_type(get_union_type_ex(element_type->types(), UnionReductionSubtype, nullptr, nullptr));
    return create_array_type(element_type);
}

void report_flow_control_error(Node* node) {
    auto block = find_ancestor(node, is_function_or_module_block);
    auto source_file = get_file_of(node);
    auto span = Scanner::get_range_of_token_at_position(source_file, block->statement_list()->pos());
    add_diagnostic(new_diagnostic(
        source_file, span, The_containing_function_or_module_body_is_too_large_for_control_flow_analysis, nullptr));
}

bool is_matching_reference(Node* source, Node* target) {
    switch (target->kind) {
        case KindParenthesizedExpression:
        case KindNonNullExpression: return is_matching_reference(source, target->expression());
        case KindBinaryExpression:
            return is_assignment_expression(target, false)
                && is_matching_reference(source, target->as_binary_expression()->left)
                || is_binary_expression(target)
                && target->as_binary_expression()->operator_token->kind == KindCommaToken
                && is_matching_reference(source, target->as_binary_expression()->right);
    }
    switch (source->kind) {
        case KindMetaProperty:
            return is_meta_property(target)
                && source->as_meta_property()->keyword_token == target->as_meta_property()->keyword_token
                && source->name()->text() == target->name()->text();
        case KindIdentifier: case KindPrivateIdentifier:
            if (source->kind == KindIdentifier) {
                auto name = is_identifier(target)                                   ? target
                    : is_variable_declaration(target) || is_binding_element(target) ? target->name()
                                                                                    : nullptr;
                if (name && is_identifier(name)) {
                    auto a = name->as_identifier()->text, b = source->as_identifier()->text;
                    if (a.a.v != b.a.v
                        && (len(b) <= 64 || a != b)) {
                        if (name == target)
                            get_resolved_symbol(target);
                        return false;
                    }
                }
            }
            if (is_this_in_type_query(source)) return target->kind == KindThisKeyword;
            if (is_identifier(target)) return get_resolved_symbol(source) == get_resolved_symbol(target);
            if (is_variable_declaration(target) || is_binding_element(target))
                return get_export_symbol_of_value_symbol_if_exported(get_resolved_symbol(source))
                    == get_symbol_of_declaration(target);
            return false;
        case KindThisKeyword: return target->kind == KindThisKeyword;
        case KindSuperKeyword: return target->kind == KindSuperKeyword;
        case KindNonNullExpression: case KindParenthesizedExpression:
        case KindSatisfiesExpression: return is_matching_reference(source->expression(), target);
        case KindPropertyAccessExpression: case KindElementAccessExpression: {
            if (!is_access_expression(target)) return false;
            if (auto [source_property_name, ok] = get_accessed_property_name(source); ok) {
                if (auto [target_property_name, ok] = get_accessed_property_name(target); ok)
                    return target_property_name == source_property_name
                        && is_matching_reference(source->expression(), target->expression());
            }
            if (is_element_access_expression(source) && is_element_access_expression(target)) {
                auto source_arg = source->as_element_access_expression()->argument_expression;
                auto target_arg = target->as_element_access_expression()->argument_expression;
                if (is_identifier(source_arg) && is_identifier(target_arg)) {
                    auto symbol = get_resolved_symbol(source_arg);
                    if (symbol == get_resolved_symbol(target_arg)
                        && (is_constant_variable(symbol)
                            || is_parameter_or_mutable_local_variable(symbol) && !is_symbol_assigned(symbol))) {
                        return is_matching_reference(source->expression(), target->expression());
                    }
                }
            }
            break;
        }
        case KindQualifiedName:
            if (is_access_expression(target)) {
                if (auto [target_property_name, ok] = get_accessed_property_name(target); ok) {
                    return source->as_qualified_name()->right->text() == target_property_name
                        && is_matching_reference(source->as_qualified_name()->left, target->expression());
                }
            }
            break;
        case KindBinaryExpression:
            return is_binary_expression(source)
                && source->as_binary_expression()->operator_token->kind == KindCommaToken
                && is_matching_reference(source->as_binary_expression()->right, target);
    }
    return false;
}

CacheHashKey get_flow_reference_key(FlowState* f) {
    KeyBuilder b{};
    if (write_flow_cache_key(&b, f->reference, f->declared_type, f->initial_type, f->flow_container)) return b.hash();
    return non_dotted_name_cache_key;
}

bool write_flow_cache_key(KeyBuilder* b, Node* node, Type* declared_type, Type* initial_type, Node* flow_container) {
    switch (node->kind) {
        case KindIdentifier: {
            if (!is_this_in_type_query(node)) {
                auto symbol = get_resolved_symbol(node);
                if (symbol == unknown_symbol) return false;
                b->write_symbol(symbol);
            }
            [[fallthrough]];
        }
        case KindThisKeyword:
            b->write_byte(':');
            b->write_type(declared_type);
            if (initial_type != declared_type) {
                b->write_byte('=');
                b->write_type(initial_type);
            }
            if (flow_container) {
                b->write_byte('@');
                b->write_node(flow_container);
            }
            return true;
        case KindNonNullExpression: case KindParenthesizedExpression:
            return write_flow_cache_key(b, node->expression(), declared_type, initial_type, flow_container);
        case KindQualifiedName:
            if (!write_flow_cache_key(b, node->as_qualified_name()->left, declared_type, initial_type, flow_container))
                return false;
            b->write_byte('.');
            b->write_string(node->as_qualified_name()->right->text());
            return true;
        case KindPropertyAccessExpression: case KindElementAccessExpression: {
            if (auto [prop_name, ok] = get_accessed_property_name(node); ok) {
                if (!write_flow_cache_key(b, node->expression(), declared_type, initial_type, flow_container))
                    return false;
                b->write_byte('.');
                b->write_string(prop_name);
                return true;
            }
            if (is_element_access_expression(node)
                && is_identifier(node->as_element_access_expression()->argument_expression)) {
                auto symbol = get_resolved_symbol(node->as_element_access_expression()->argument_expression);
                if (is_constant_variable(symbol)
                    || is_parameter_or_mutable_local_variable(symbol) && !is_symbol_assigned(symbol)) {
                    if (!write_flow_cache_key(b, node->expression(), declared_type, initial_type, flow_container))
                        return false;
                    b->write_string(".@");
                    b->write_symbol(symbol);
                    return true;
                }
            }
            break;
        }
        case KindObjectBindingPattern: case KindArrayBindingPattern: case KindFunctionDeclaration:
        case KindFunctionExpression: case KindArrowFunction: case KindMethodDeclaration:
            b->write_node(node);
            b->write_byte('#');
            b->write_type(declared_type);
            return true;
    }
    return false;
}

Tup2<Str, bool> get_accessed_property_name(Node* access) {
    if (is_property_access_expression(access)) return {access->name()->text(), true};
    if (is_element_access_expression(access))
        return try_get_element_access_expression_name(access->as_element_access_expression());
    if (is_binding_element(access)) return get_destructuring_property_name(access);
    if (is_parameter_declaration(access))
        return {Strconv::itoa(Slices::index(access->parent->parameters(), access)), true};
    return {"", false};
}

Tup2<Str, bool> try_get_element_access_expression_name(ElementAccessExpression* node) {
    if (is_string_or_numeric_literal_like(node->argument_expression)) return {node->argument_expression->text(), true};
    else if (is_entity_name_expression(node->argument_expression))
        return try_get_name_from_entity_name_expression(node->argument_expression);
    return {"", false};
}

Tup2<Str, bool> try_get_name_from_entity_name_expression(Node* node) {
    auto symbol = resolve_entity_name(node, SymbolFlagsValue, true, false, nullptr);
    if (!symbol || !(is_constant_variable(symbol) || (symbol->flags() & SymbolFlagsEnumMember))) return {"", false};
    auto declaration = symbol->value_declaration();
    if (!declaration) return {"", false};
    if (auto t = try_get_type_from_type_node(declaration)) {
        if (auto [name, ok] = try_get_name_from_type(t); ok) return {name, true};
    }
    if (has_only_expression_initializer(declaration) && !is_binding_element(declaration)
        && is_block_scoped_name_declared_before_use(declaration, node)) {
        if (auto initializer = declaration->initializer(); initializer) {
            if (auto initializer_type = get_type_of_expression(initializer); initializer_type)
                return try_get_name_from_type(initializer_type);
        } else if (is_enum_member(declaration)) {
            return try_get_text_of_property_name(declaration->name());
        }
    }
    return {"", false};
}

Tup2<Str, bool> get_destructuring_property_name(Node* node) {
    auto parent = node->parent;
    if (is_binding_element(node) && is_object_binding_pattern(parent))
        return get_literal_property_name_text(get_binding_element_property_name(node));
    if (is_property_assignment(node) || is_shorthand_property_assignment(node))
        return get_literal_property_name_text(node->name());
    if (is_array_literal_expression(parent) || is_array_binding_pattern(parent))
        return {Strconv::itoa(Slices::index(parent->elements(), node)), true};
    return {"", false};
}

Tup2<Str, bool> get_literal_property_name_text(Node* name) {
    auto t = get_literal_type_from_property_name(name);
    if (t->flags_ & (TypeFlagsStringLiteral | TypeFlagsNumberLiteral))
        return {Evaluator::any_to_string(t->as_literal_type()->value), true};
    return {"", false};
}

bool is_constant_reference(Node* node) {
    switch (node->kind) {
        case KindThisKeyword: return true;
        case KindIdentifier: {
            if (!is_this_in_type_query(node)) {
                auto symbol = get_resolved_symbol(node);
                return is_constant_variable(symbol)
                    || is_parameter_or_mutable_local_variable(symbol) && !is_symbol_assigned(symbol)
                    || symbol->value_declaration() && is_function_expression(symbol->value_declaration());
            }
            break;
        }
        case KindPropertyAccessExpression: case KindElementAccessExpression: {
            if (is_constant_reference(node->expression())) {
                if (auto symbol = get_resolved_symbol_or_nil(node)) return is_readonly_symbol(symbol);
            }
            break;
        }
        case KindObjectBindingPattern: case KindArrayBindingPattern: {
            auto root_declaration = get_root_declaration(node->parent);
            if (is_parameter_declaration(root_declaration)
                || is_variable_declaration(root_declaration) && is_catch_clause(root_declaration->parent)) {
                return !is_some_symbol_assigned(root_declaration);
            }
            return is_variable_declaration(root_declaration) && is_var_const_like(root_declaration);
        }
    }
    return false;
}

INLINE bool contains_matching_reference(Node* source, Node* target) {
    while (is_access_expression(source)) {
        source = source->expression();
        if (is_matching_reference(source, target)) return true;
    }
    return false;
}

bool optional_chain_contains_reference(Node* source, Node* target) {
    while (is_optional_chain(source)) {
        source = source->expression();
        if (is_matching_reference(source, target)) return true;
    }
    return false;
}

Node* get_reference_candidate(Node* node) {
    switch (node->kind) {
        case KindParenthesizedExpression: return get_reference_candidate(node->expression());
        case KindBinaryExpression:
            switch (node->as_binary_expression()->operator_token->kind) {
                case KindEqualsToken: case KindBarBarEqualsToken: case KindAmpersandAmpersandEqualsToken:
                case KindQuestionQuestionEqualsToken:
                    return get_reference_candidate(node->as_binary_expression()->left);
                case KindCommaToken: return get_reference_candidate(node->as_binary_expression()->right);
            }
            break;
    }
    return node;
}

Node* get_reference_root(Node* node) {
    auto parent = node->parent;
    if (is_parenthesized_expression(parent)
        || is_binary_expression(parent) && parent->as_binary_expression()->operator_token->kind == KindEqualsToken
            && parent->as_binary_expression()->left == node
        || is_binary_expression(parent) && parent->as_binary_expression()->operator_token->kind == KindCommaToken
            && parent->as_binary_expression()->right == node) {
        return get_reference_root(parent);
    }
    return node;
}

bool has_matching_argument(Node* expression, Node* reference) {
    for (auto argument : expression->arguments())
        if (is_or_contains_matching_reference(reference, argument)
            || optional_chain_contains_reference(argument, reference))
            return true;
    if (is_property_access_expression(expression->expression())
        && is_or_contains_matching_reference(reference, expression->expression()->expression())) {
        return true;
    }
    return false;
}

bool is_or_contains_matching_reference(Node* source, Node* target) {
    return is_matching_reference(source, target) || contains_matching_reference(source, target);
}

Type* replace_primitives_with_literals(Type* type_with_primitives, Type* type_with_literals) {
    if (maybe_type_of_kind(type_with_primitives,
                           (TypeFlagsString | TypeFlagsTemplateLiteral) | TypeFlagsNumber | TypeFlagsBigInt)
        && maybe_type_of_kind(type_with_literals,
                              (TypeFlagsStringLiteral | TypeFlagsTemplateLiteral) | TypeFlagsStringMapping
                                  | TypeFlagsNumberLiteral | TypeFlagsBigIntLiteral)) {
        return map_type(type_with_primitives, [&](Type* t) -> Type* {
            if (t->flags_ & TypeFlagsString) {
                return extract_types_of_kind(
                    type_with_literals,
                    (TypeFlagsString | TypeFlagsStringLiteral) | TypeFlagsTemplateLiteral | TypeFlagsStringMapping);
            } else if (is_pattern_literal_type(t)
                       && !maybe_type_of_kind(type_with_literals,
                                              (TypeFlagsString | TypeFlagsTemplateLiteral) | TypeFlagsStringMapping)) {
                return extract_types_of_kind(type_with_literals, TypeFlagsStringLiteral);
            } else if (t->flags_ & TypeFlagsNumber) {
                return extract_types_of_kind(type_with_literals, TypeFlagsNumber | TypeFlagsNumberLiteral);
            } else if (t->flags_ & TypeFlagsBigInt) {
                return extract_types_of_kind(type_with_literals, TypeFlagsBigInt | TypeFlagsBigIntLiteral);
            } else {
                return t;
            }
        });
    }
    return type_with_primitives;
}

bool is_exhaustive_switch_statement(Node* node) {
    auto links = switch_statement_links.get(node);
    if (links->exhaustive_state == ExhaustiveStateUnknown) {
        links->exhaustive_state = ExhaustiveStateComputing;
        auto is_exhaustive = compute_exhaustive_switch_statement(node);
        if (links->exhaustive_state == ExhaustiveStateComputing)
            links->exhaustive_state = is_exhaustive ? ExhaustiveStateTrue : ExhaustiveStateFalse;
    } else if (links->exhaustive_state == ExhaustiveStateComputing) {
        ++doubts;
        links->exhaustive_state = ExhaustiveStateFalse;
    }
    return links->exhaustive_state == ExhaustiveStateTrue;
}

bool compute_exhaustive_switch_statement(Node* node) {
    if (is_type_of_expression(node->expression())) {
        auto witnesses = get_switch_clause_type_of_witnesses(node);
        if (witnesses == nullptr) return false;
        auto operand_constraint =
            get_base_constraint_or_type(check_expression_cached(node->expression()->expression()));
        auto not_equal_facts = get_not_equal_facts_from_typeof_switch(0, 0, witnesses);
        if (operand_constraint->flags_ & TypeFlagsAnyOrUnknown)
            return (TypeFactsAllTypeofNE & not_equal_facts) == TypeFactsAllTypeofNE;
        return !some_type(operand_constraint,
                          [&](Type* t) { return get_type_facts(t, not_equal_facts) == not_equal_facts; });
    }
    auto t = get_base_constraint_or_type(check_expression_cached(node->expression()));
    if (!is_literal_type(t)) return false;
    auto switch_types = get_switch_clause_types(node);
    if (len(switch_types) == 0 || Core::some(switch_types, is_neither_unit_type_nor_never)) return false;
    return each_type_contained_in(
        map_type(t, [this](Type* a0) mutable -> Type* { return get_regular_type_of_literal_type(a0); }), switch_types);
}

bool each_type_contained_in(Type* source, Slice<Type*> types) {
    if (source->flags_ & TypeFlagsUnion)
        return !Core::some<Type*>(source->as_union_type()->types_,
                                  [&](Type* t) { return !Slices::contains(types, t); });
    return Slices::contains(types, source);
}

Slice<Str> get_switch_clause_type_of_witnesses(Node* node) {
    auto links = switch_statement_links.get(node);
    if (!links->witnesses_computed) {
        auto clauses = node->as_switch_statement()->case_block->as_case_block()->clauses->nodes;
        auto witnesses = make_slice<Str>(len(clauses));
        for (auto [i, clause] : enumerate(clauses)) {
            if (clause->kind == KindCaseClause) {
                if (!is_string_literal_like(clause->expression())) {
                    witnesses = nullptr;
                    break;
                }
                if (auto text = clause->expression()->text(); !Slices::contains(witnesses, text)) witnesses[i] = text;
            }
        }
        links->witnesses = witnesses;
        links->witnesses_computed = true;
    }
    return links->witnesses;
}

TypeFacts get_not_equal_facts_from_typeof_switch(int start, int end, Slice<Str> witnesses) {
    TypeFacts facts = TypeFactsNone;
    for (auto [i, witness] : enumerate(witnesses)) {
        if ((i < start || i >= end) && witness != "") {
            auto [f, ok] = typeof_ne_facts.find(witness);
            if (!ok) f = TypeFactsTypeofNEHostObject;
            facts |= f;
        }
    }
    return facts;
}

Slice<Type*> get_switch_clause_types(Node* node) {
    auto links = switch_statement_links.get(node);
    if (!links->switch_types_computed) {
        auto clauses = node->as_switch_statement()->case_block->as_case_block()->clauses->nodes;
        auto types = make_slice<Type*>(len(clauses));
        for (auto [i, clause] : enumerate(clauses)) types[i] = get_type_of_switch_clause(clause);
        links->switch_types = types;
        links->switch_types_computed = true;
    }
    return links->switch_types;
}

Type* get_type_of_switch_clause(Node* clause) {
    if (clause->kind == KindCaseClause)
        return get_regular_type_of_literal_type(get_type_of_expression(clause->expression()));
    return never_type;
}

INLINE bool has_no_effects(FlowNode* call) { return __atomic_load_n(&call->own, __ATOMIC_RELAXED) & flow_bit; }

Signature* get_effects_signature_at(FlowNode* call) {
    auto signature = get_effects_signature(call->node);
    if (!signature && !effects_lookups)
        __atomic_fetch_or(&call->own, flow_bit, __ATOMIC_RELAXED);
    return signature;
}

Signature* get_effects_signature(Node* node) {
    auto links = signature_links.get(node);
    auto signature = links->effects_signature;
    if (!signature) {
        ++effects_lookups;
        Type* func_type{};
        if (is_binary_expression(node)) {
            auto right_type = check_non_null_expression(node->as_binary_expression()->right);
            func_type = get_symbol_has_instance_method_of_object_type(right_type);
        } else if (is_expression_statement(node->parent)) {
            func_type = get_type_of_dotted_name(node->expression(), nullptr);
        } else if (node->expression()->kind != KindSuperKeyword) {
            if (is_optional_chain(node))
                func_type = check_non_null_type(
                    get_optional_expression_type(check_expression(node->expression()), node->expression()),
                    node->expression());
            else func_type = check_non_null_expression(node->expression());
        }
        Type* apparent_type = func_type ? get_apparent_type(func_type) : nullptr;
        auto signatures = get_signatures_of_type(or_else(apparent_type, unknown_type), SignatureKindCall);
        if (len(signatures) == 1 && len(signatures[0]->type_parameters()) == 0) signature = signatures[0];
        else if (Core::some(signatures, [this](Signature* a0) { return has_type_predicate_or_never_return_type(a0); }))
            signature = get_resolved_signature(node, nullptr, CheckModeNormal);
        if (!(signature && has_type_predicate_or_never_return_type(signature))) signature = unknown_signature;
        links->effects_signature = signature;
        --effects_lookups;
    }
    if (signature == unknown_signature) return nullptr;
    return signature;
}

Type* get_symbol_has_instance_method_of_object_type(Type* t) {
    auto has_instance_property_name = get_property_name_for_known_symbol_name("hasInstance");
    if (all_types_assignable_to_kind(t, TypeFlagsNonPrimitive)) {
        if (auto has_instance_property = get_property_of_type(t, has_instance_property_name)) {
            auto has_instance_property_type = get_type_of_symbol(has_instance_property);
            if (has_instance_property_type
                && len(get_signatures_of_type(has_instance_property_type, SignatureKindCall)) != 0)
                return has_instance_property_type;
        }
    }
    return nullptr;
}

Str get_property_name_for_known_symbol_name(Str symbol_name) {
    if (auto ctor_type = get_global_es_symbol_constructor_symbol_or_nil()) {
        auto unique_type = get_type_of_property_of_type(get_type_of_symbol(ctor_type), symbol_name);
        if (unique_type && is_type_usable_as_property_name(unique_type))
            return get_property_name_from_type(unique_type);
    }
    return internal_symbol_name_prefix + "@" + symbol_name;
}

Type* get_type_of_dotted_name(Node* node, Diagnostic* diagnostic) {
    if (!(node->flags & NodeFlagsInWithStatement)) {
        switch (node->kind) {
            case KindIdentifier: {
                return get_explicit_type_of_symbol(
                    get_export_symbol_of_value_symbol_if_exported(get_resolved_symbol(node)), diagnostic);
            }
            case KindThisKeyword: return get_explicit_this_type(node);
            case KindSuperKeyword: return check_super_expression(node);
            case KindPropertyAccessExpression: {
                if (auto t = get_type_of_dotted_name(node->expression(), diagnostic)) {
                    auto name = node->name();
                    Symbol* prop{};
                    if (is_private_identifier(name)) {
                        if (t->symbol_)
                            prop = get_property_of_type(
                                t, Binder::get_symbol_name_for_private_identifier(t->symbol_, name->text()));
                    } else {
                        prop = get_property_of_type(t, name->text());
                    }
                    if (prop) return get_explicit_type_of_symbol(prop, diagnostic);
                }
                break;
            }
            case KindParenthesizedExpression: return get_type_of_dotted_name(node->expression(), diagnostic);
        }
    }
    return nullptr;
}

Type* get_explicit_type_of_symbol(Symbol* symbol, Diagnostic* diagnostic) {
    symbol = resolve_symbol(symbol);
    if (!resolving_explicit_type_of_symbol.add_if_absent(symbol)) return nullptr;
    auto d1_a0 = symbol;
    Defer d1_([&] { resolving_explicit_type_of_symbol.delete_(d1_a0); });
    if (symbol->flags() & ((SymbolFlagsFunction | SymbolFlagsMethod) | SymbolFlagsClass | SymbolFlagsValueModule))
        return get_type_of_symbol(symbol);
    if (symbol->flags() & (SymbolFlagsVariable | SymbolFlagsProperty)) {
        if (symbol->check_flags() & CheckFlagsMapped) {
            auto origin = mapped_symbol_links.get(this, symbol)->synthetic_origin;
            if (origin && get_explicit_type_of_symbol(origin, diagnostic)) return get_type_of_symbol(symbol);
        }
        if (auto declaration = symbol->value_declaration()) {
            if (is_declaration_with_explicit_type_annotation(declaration)) return get_type_of_symbol(symbol);
            if (is_variable_declaration(declaration) && is_for_of_statement(declaration->parent->parent)) {
                auto statement = declaration->parent->parent;
                if (auto expression_type = get_type_of_dotted_name(statement->expression(), nullptr)) {
                    IterationUse use{};
                    use = statement->as_for_in_or_of_statement()->await_modifier ? IterationUseForAwaitOf
                                                                                 : IterationUseForOf;
                    return check_iterated_type_or_element_type(use, expression_type, undefined_type, nullptr);
                }
            }
            if (diagnostic) {
                diagnostic->add_related_info(new_diagnostic_for_node(declaration, X_0_needs_an_explicit_type_annotation,
                                                                     Args(symbol_to_string(symbol))));
            }
        }
    }
    return nullptr;
}

bool is_declaration_with_explicit_type_annotation(Node* node) {
    return (is_variable_declaration(node) || is_property_declaration(node) || is_property_signature_declaration(node)
            || is_parameter_declaration(node))
        && node->type()
        || is_expando_property_function_with_return_type_annotation(node);
}

bool is_expando_property_function_with_return_type_annotation(Node* node) {
    if (is_binary_expression(node)) {
        if (auto expr = node->as_binary_expression()->right; is_function_like(expr) && expr->type()) return true;
    }
    return false;
}

bool has_type_predicate_or_never_return_type(Signature* sig) {
    return get_type_predicate_of_signature(sig)
        || sig->declaration_
        && (or_else(get_return_type_from_annotation(sig->declaration_), unknown_type)->flags_ & TypeFlagsNever);
}

Type* get_explicit_this_type(Node* node) {
    auto container = Ast::get_this_container(node, false, false);
    if (is_function_like(container)) {
        auto signature = get_signature_from_declaration(container);
        if (signature->this_parameter()) return get_explicit_type_of_symbol(signature->this_parameter(), nullptr);
    }
    if (container->parent && is_class_like(container->parent)) {
        auto symbol = get_symbol_of_declaration(container->parent);
        if (Ast::is_static(container)) return get_type_of_symbol(symbol);
        else return get_declared_type_of_symbol(symbol)->as_interface_type()->this_type;
    }
    return nullptr;
}

Type* get_initial_type(Node* node) {
    switch (node->kind) {
        case KindVariableDeclaration: return get_initial_type_of_variable_declaration(node);
        case KindBindingElement: return get_initial_type_of_binding_element(node);
    }
    panic(Str("Unhandled case in getInitialType"));
}

Type* get_initial_type_of_variable_declaration(Node* node) {
    if (node->initializer()) return get_type_of_initializer(node->initializer());
    if (is_for_in_statement(node->parent->parent)) return string_type;
    if (is_for_of_statement(node->parent->parent)) {
        if (auto t = check_right_hand_side_of_for_of(node->parent->parent)) return t;
    }
    return error_type;
}

Type* get_type_of_initializer(Node* node) {
    if (type_node_links.has(node)) {
        if (auto t = type_node_links.get(node)->resolved_type) return t;
    }
    return get_type_of_expression(node);
}

Type* get_initial_type_of_binding_element(Node* node) {
    auto pattern = node->parent;
    auto parent_type = get_initial_type(pattern->parent);
    Type* t{};
    if (is_object_binding_pattern(pattern))
        t = get_type_of_destructured_property(parent_type, get_binding_element_property_name(node));
    else if (!has_dot_dot_dot_token(node))
        t = get_type_of_destructured_array_element(parent_type, Slices::index(pattern->elements(), node));
    else t = get_type_of_destructured_spread_expression(parent_type);
    return get_type_with_default(t, node->initializer());
}

Type* get_assigned_type(Node* node) {
    auto parent = node->parent;
    switch (parent->kind) {
        case KindForInStatement: return string_type;
        case KindForOfStatement: {
            if (auto t = check_right_hand_side_of_for_of(parent)) return t;
            break;
        }
        case KindBinaryExpression: return get_assigned_type_of_binary_expression(parent);
        case KindDeleteExpression: return undefined_type;
        case KindArrayLiteralExpression: return get_assigned_type_of_array_literal_element(parent, node);
        case KindSpreadElement: return get_assigned_type_of_spread_expression(parent);
        case KindPropertyAssignment: return get_assigned_type_of_property_assignment(parent);
        case KindShorthandPropertyAssignment: return get_assigned_type_of_shorthand_property_assignment(parent);
    }
    return error_type;
}

Type* get_assigned_type_of_binary_expression(Node* node) {
    auto is_destructuring_default_assignment =
        is_array_literal_expression(node->parent) && is_destructuring_assignment_target(node->parent)
        || is_property_assignment(node->parent) && is_destructuring_assignment_target(node->parent->parent);
    if (is_destructuring_default_assignment)
        return get_type_with_default(get_assigned_type(node), node->as_binary_expression()->right);
    return get_type_of_expression(node->as_binary_expression()->right);
}

Type* get_assigned_type_of_array_literal_element(Node* node, Node* element) {
    return get_type_of_destructured_array_element(get_assigned_type(node), Slices::index(node->elements(), element));
}

Type* get_type_of_destructured_array_element(Type* t, int index) {
    if (every_type(t, [this](Type* a0) { return is_tuple_like_type(a0); })) {
        if (auto element_type = get_tuple_element_type(t, index); element_type) return element_type;
    }
    if (auto element_type = check_iterated_type_or_element_type(IterationUseDestructuring, t, undefined_type, nullptr);
        element_type)
        return include_undefined_in_index_signature(element_type);
    return error_type;
}

Type* include_undefined_in_index_signature(Type* t) {
    if (!t) return nullptr;
    if (compiler_options->no_unchecked_indexed_access == TSTrue) return get_union_type(few<Type*>(t, missing_type));
    return t;
}

Type* get_assigned_type_of_spread_expression(Node* node) {
    return get_type_of_destructured_spread_expression(get_assigned_type(node->parent));
}

Type* get_type_of_destructured_spread_expression(Type* t) {
    auto element_type = check_iterated_type_or_element_type(IterationUseDestructuring, t, undefined_type, nullptr);
    if (!element_type) element_type = error_type;
    return create_array_type(element_type);
}

Type* get_assigned_type_of_property_assignment(Node* node) {
    return get_type_of_destructured_property(get_assigned_type(node->parent), node->name());
}

Type* get_type_of_destructured_property(Type* t, Node* name) {
    auto name_type = get_literal_type_from_property_name(name);
    if (!is_type_usable_as_property_name(name_type)) return error_type;
    auto text = get_property_name_from_type(name_type);
    if (auto prop_type = get_type_of_property_of_type(t, text); prop_type) return prop_type;
    if (auto index_info = get_applicable_index_info_for_name(t, text); index_info)
        return include_undefined_in_index_signature(index_info->value_type);
    return error_type;
}

Type* get_assigned_type_of_shorthand_property_assignment(Node* node) {
    return get_type_with_default(get_assigned_type_of_property_assignment(node),
                                 node->as_shorthand_property_assignment()->object_assignment_initializer);
}

bool is_destructuring_assignment_target(Node* parent) {
    return is_binary_expression(parent->parent) && parent->parent->as_binary_expression()->left == parent
        || is_for_of_statement(parent->parent) && parent->parent->initializer() == parent;
}

Type* get_type_with_default(Type* t, Node* default_expression) {
    if (default_expression)
        return get_union_type(few<Type*>(get_non_undefined_type(t), get_type_of_expression(default_expression)));
    return t;
}

Type* get_assignment_reduced_type(Type* declared_type, Type* assigned_type) {
    if (declared_type == assigned_type) return declared_type;
    if (assigned_type->flags_ & TypeFlagsNever) return assigned_type;
    auto key = AssignmentReducedKey{.id1 = declared_type->id, .id2 = assigned_type->id};
    auto result = assignment_reduced_types[key];
    if (!result) {
        result = get_assignment_reduced_type_worker(declared_type, assigned_type);
        assignment_reduced_types.set(key, result);
    }
    return result;
}

Type* get_assignment_reduced_type_worker(Type* declared_type, Type* assigned_type) {
    auto filtered_type =
        filter_type(declared_type, [&](Type* t) { return type_maybe_assignable_to(assigned_type, t); });
    auto reduced_type = filtered_type;
    if ((assigned_type->flags_ & TypeFlagsBooleanLiteral) && is_fresh_literal_type(assigned_type))
        reduced_type =
            map_type(filtered_type, [this](Type* a0) mutable -> Type* { return get_fresh_type_of_literal_type(a0); });
    if (is_type_assignable_to(assigned_type, reduced_type)) return reduced_type;
    return declared_type;
}

bool type_maybe_assignable_to(Type* source, Type* target) {
    if (!(source->flags_ & TypeFlagsUnion)) return is_type_assignable_to(source, target);
    if (contains_type(source->types(), target)) return true;
    for (auto t : source->types())
        if (is_type_assignable_to(t, target)) return true;
    return false;
}

Node* get_type_predicate_argument(TypePredicate* predicate, Node* call_expression) {
    if (predicate->kind == TypePredicateKindIdentifier || predicate->kind == TypePredicateKindAssertsIdentifier) {
        auto arguments = call_expression->arguments();
        if (predicate->parameter_index >= 0 && int(predicate->parameter_index) < len(arguments))
            return arguments[predicate->parameter_index];
    } else {
        auto invoked_expression = skip_parentheses(call_expression->expression());
        if (is_access_expression(invoked_expression)) return skip_parentheses(invoked_expression->expression());
    }
    return nullptr;
}

Type* get_flow_type_in_constructor(Symbol* symbol, Node* constructor) {
    Node* access_name{};
    if (Strings::has_prefix(symbol->name(), internal_symbol_name_prefix + "#"))
        access_name = factory.make<PrivateIdentifier>(symbol->name().from(Strings::index(symbol->name(), "@") + 1));
    else access_name = factory.new_identifier(symbol->name());
    auto reference = factory.make<PropertyAccessExpression>(factory.new_token(KindThisKeyword), nullptr, access_name);
    reference->expression()->parent = reference;
    reference->parent = constructor;
    reference->flow_node_data()->flow_node = constructor->as_constructor_declaration()->return_flow_node;
    auto flow_type = get_flow_type_of_property(reference, symbol);
    if (no_implicit_any && (flow_type == auto_type || flow_type == auto_array_type)) {
        error(symbol->value_declaration(), Member_0_implicitly_has_an_1_type,
              Args{symbol_to_string(symbol), type_to_string(flow_type)});
    }
    if (every_type(flow_type, [this](Type* a0) { return is_nullable_type(a0); })) return nullptr;
    return convert_auto_to_any(flow_type);
}

Type* get_flow_type_in_static_blocks(Symbol* symbol, Slice<Node*> static_blocks) {
    Node* access_name{};
    if (Strings::has_prefix(symbol->name(), internal_symbol_name_prefix + "#"))
        access_name = factory.make<PrivateIdentifier>(symbol->name().from(Strings::index(symbol->name(), "@") + 1));
    else access_name = factory.new_identifier(symbol->name());
    for (auto static_block : static_blocks) {
        auto reference =
            factory.make<PropertyAccessExpression>(factory.new_token(KindThisKeyword), nullptr, access_name);
        reference->expression()->parent = reference;
        reference->parent = static_block;
        reference->flow_node_data()->flow_node = static_block->as_class_static_block_declaration()->return_flow_node;
        auto flow_type = get_flow_type_of_property(reference, symbol);
        if (no_implicit_any && (flow_type == auto_type || flow_type == auto_array_type)) {
            error(symbol->value_declaration(), Member_0_implicitly_has_an_1_type,
                  Args{symbol_to_string(symbol), type_to_string(flow_type)});
        }
        if (every_type(flow_type, [this](Type* a0) { return is_nullable_type(a0); })) continue;
        return convert_auto_to_any(flow_type);
    }
    return nullptr;
}

bool is_reachable_flow_node(FlowNode* flow) {
    auto f = get_flow_state();
    reduced_flow_reachable.clear();
    auto result = is_reachable_flow_node_worker(f, flow, false);
    put_flow_state(f);
    last_flow_node = flow;
    last_flow_node_reachable = result;
    return result;
}

bool is_reachable_flow_node_worker(FlowState* f, FlowNode* flow, bool no_cache_check) {
    while (true) {
        if (flow == last_flow_node) return last_flow_node_reachable;
        auto flags = flow->flags;
        if (flags & FlowFlagsShared) {
            if (!no_cache_check && len(f->reduce_labels) == 0) {
                if (auto [reachable, ok] = flow_node_reachable.find(flow); ok) return reachable;
                auto reachable = is_reachable_flow_node_worker(f, flow, true);
                flow_node_reachable.set(flow, reachable);
                return reachable;
            }
            if (!no_cache_check) {
                auto key = FlowStateKey{flow, f->labels};
                if (auto known = reduced_flow_reachable.lookup(key)) return known->v;
                auto reachable = is_reachable_flow_node_worker(f, flow, true);
                reduced_flow_reachable.set(key, reachable);
                return reachable;
            }
            no_cache_check = false;
        }
        if (flags & FlowFlagsAssignment) {
            flow = flow->skip;
        } else if (flags & (FlowFlagsCondition | FlowFlagsArrayMutation)) {
            flow = flow->antecedent;
        } else if (flags & FlowFlagsCall) {
            if (auto signature = has_no_effects(flow) ? nullptr : get_effects_signature_at(flow); signature) {
                if (auto predicate = get_type_predicate_of_signature(signature);
                    predicate && predicate->kind == TypePredicateKindAssertsIdentifier && !predicate->t) {
                    if (auto arguments = flow->node->arguments(); predicate->parameter_index >= 0
                        && int(predicate->parameter_index) < len(arguments)
                        && is_false_expression(arguments[predicate->parameter_index])) {
                        return false;
                    }
                }
                if (get_return_type_of_signature(signature)->flags_ & TypeFlagsNever) return false;
            }
            flow = flow->antecedent;
        } else if (flags & FlowFlagsBranchLabel) {
            for (auto list = get_branch_label_antecedents(flow, f->reduce_labels); list; list = list->next)
                if (is_reachable_flow_node_worker(f, list->flow, false)) return true;
            return false;
        } else if (flags & FlowFlagsLoopLabel) {
            if (!flow->antecedents) return false;
            flow = flow->antecedents->flow;
        } else if (flags & FlowFlagsSwitchClause) {
            auto data = flow->node->as_flow_switch_clause_data();
            if (data->clause_start == data->clause_end && is_exhaustive_switch_statement(data->switch_statement))
                return false;
            flow = flow->antecedent;
        } else if (flags & FlowFlagsReduceLabel) {
            last_flow_node = nullptr;
            ++doubts;
            f->reduce_labels.push(flow->node->as_flow_reduce_label_data());
            auto labels = std::exchange(f->labels, hash_all(f->labels, flow->node));
            auto result = is_reachable_flow_node_worker(f, flow->antecedent, false);
            f->labels = labels;
            f->reduce_labels.pop();
            return result;
        } else {
            return (flags & FlowFlagsUnreachable) == FlowFlags(0);
        }
    }
}

bool is_false_expression(Node* expr) {
    auto node = skip_parentheses(expr);
    if (node->kind == KindFalseKeyword) return true;
    if (is_binary_expression(node)) {
        auto binary = node->as_binary_expression();
        return binary->operator_token->kind == KindAmpersandAmpersandToken
            && (is_false_expression(binary->left) || is_false_expression(binary->right))
            || binary->operator_token->kind == KindBarBarToken && is_false_expression(binary->left)
            && is_false_expression(binary->right);
    }
    return false;
}

bool is_post_super_flow_node(FlowNode* flow, bool no_cache_check) {
    auto f = get_flow_state();
    auto result = is_post_super_flow_node_worker(f, flow, no_cache_check);
    put_flow_state(f);
    return result;
}

bool is_post_super_flow_node_worker(FlowState* f, FlowNode* flow, bool no_cache_check) {
    while (true) {
        auto flags = flow->flags;
        if (flags & FlowFlagsShared) {
            if (!no_cache_check) {
                if (auto [post_super, ok] = flow_node_post_super.find(flow); ok) return post_super;
                auto post_super = is_post_super_flow_node_worker(f, flow, true);
                flow_node_post_super.set(flow, post_super);
                return post_super;
            }
            no_cache_check = false;
        }
        if (flags & ((FlowFlagsAssignment | FlowFlagsCondition) | FlowFlagsArrayMutation | FlowFlagsSwitchClause)) {
            flow = flow->antecedent;
        } else if (flags & FlowFlagsCall) {
            if (flow->node->expression()->kind == KindSuperKeyword) return true;
            flow = flow->antecedent;
        } else if (flags & FlowFlagsBranchLabel) {
            for (auto list = get_branch_label_antecedents(flow, f->reduce_labels); list; list = list->next)
                if (!is_post_super_flow_node_worker(f, list->flow, false)) return false;
            return true;
        } else if (flags & FlowFlagsLoopLabel) {
            flow = flow->antecedents->flow;
        } else if (flags & FlowFlagsReduceLabel) {
            ++doubts;
            f->reduce_labels.push(flow->node->as_flow_reduce_label_data());
            auto result = is_post_super_flow_node_worker(f, flow->antecedent, false);
            f->reduce_labels.pop();
            return result;
        } else {
            return (flags & FlowFlagsUnreachable) != FlowFlags(0);
        }
    }
}

bool is_symbol_assigned_definitely(Symbol* symbol) {
    ensure_assignments_marked(symbol);
    return marked_assignment_symbol_links.get(symbol)->has_definite_assignment;
}

bool is_symbol_assigned(Symbol* symbol) {
    ensure_assignments_marked(symbol);
    return marked_assignment_symbol_links.get(symbol)->last_assignment_pos != 0;
}

bool is_past_last_assignment(Symbol* symbol, Node* location) {
    ensure_assignments_marked(symbol);
    auto last_assignment_pos = marked_assignment_symbol_links.get(symbol)->last_assignment_pos;
    return last_assignment_pos == 0 || location && int(last_assignment_pos) < location->pos();
}

void ensure_assignments_marked(Symbol* symbol) {
    auto parent = find_ancestor(symbol->value_declaration(), is_function_or_source_file);
    if (!parent) return;
    if (auto links = node_links.get(parent); !(links->flags & NodeCheckFlagsAssignmentsMarked)) {
        links->flags |= NodeCheckFlagsAssignmentsMarked;
        if (!has_parent_with_assignments_marked(parent)) mark_assignments_in(parent);
    }
}

bool has_parent_with_assignments_marked(Node* node) {
    return find_ancestor(node->parent,
                         [&](Node* node) {
                             return is_function_or_source_file(node)
                                 && (node_links.get(node)->flags & NodeCheckFlagsAssignmentsMarked);
                         })
        != nullptr;
}

bool mark_node_assignments_worker(Node* node) {
    switch (node->kind) {
        case KindIdentifier: {
            if (auto assignment_kind = get_assignment_target_kind(node); assignment_kind != AssignmentKindNone) {
                if (auto symbol = get_resolved_symbol(node); is_parameter_or_mutable_local_variable(symbol)) {
                    auto links = marked_assignment_symbol_links.get(symbol);
                    if (auto pos = links->last_assignment_pos; pos == 0 || pos != Math::max_int32) {
                        auto referencing_function = find_ancestor(node, is_function_or_source_file);
                        auto declaring_function =
                            find_ancestor(symbol->value_declaration(), is_function_or_source_file);
                        if (referencing_function == declaring_function)
                            links->last_assignment_pos =
                                i32(extend_assignment_position(node, symbol->value_declaration()));
                        else links->last_assignment_pos = Math::max_int32;
                    }
                    if (assignment_kind == AssignmentKindDefinite) links->has_definite_assignment = true;
                }
            }
            return false;
        }
        case KindExportSpecifier: {
            auto export_declaration = node->as_export_specifier()->parent->parent->as_export_declaration();
            auto name = node->property_name_or_name();
            if (!node->is_type_only() && !export_declaration->is_type_only && !export_declaration->module_specifier
                && !is_string_literal(name)) {
                auto symbol = resolve_entity_name(name, SymbolFlagsValue, true, true, nullptr);
                if (symbol && is_parameter_or_mutable_local_variable(symbol)) {
                    auto links = marked_assignment_symbol_links.get(symbol);
                    links->last_assignment_pos = Math::max_int32;
                }
            }
            return false;
        }
    }
    return !cannot_assign(node) && node->for_each_child(mark_node_assignments);
}

void mark_assignments_in(Node* root) {
    auto file = get_file_of(root);
    if (is_in_js_file(root) || file->is_declaration_file)
        return void(mark_node_assignments(root));
    auto all = file->assignments;
    int done = 0;
    for (int i = Slices::binary_search_func(all, root->pos(), [](Node* n, int pos) -> int { return n->pos() - pos; }).a;
         i < len(all) && all[i]->pos() < root->end(); i++) {
        auto node = all[i].get();
        if (node->pos() < done || find_ancestor(node, [&](Node* n) { return n == root || cannot_assign(n); }) != root)
            continue;
        auto target = is_binary_expression(node) ? node->as_binary_expression()->left.get()
            : is_for_in_or_of_statement(node)    ? node->initializer()
            : is_prefix_unary_expression(node)   ? node->as_prefix_unary_expression()->operand.get()
            : is_export_specifier(node)          ? node
                                                 : node->as_postfix_unary_expression()->operand.get();
        mark_node_assignments_worker(target);
        done = target->end();
    }
}

int extend_assignment_position(Node* node, Node* declaration) {
    auto pos = node->pos();
    while (node && node->pos() > declaration->pos()) {
        switch (node->kind) {
            case KindVariableStatement: case KindExpressionStatement: case KindIfStatement: case KindDoStatement:
            case KindWhileStatement: case KindForStatement: case KindForInStatement: case KindForOfStatement:
            case KindWithStatement: case KindSwitchStatement: case KindTryStatement:
            case KindClassDeclaration: pos = node->end(); break;
        }
        node = node->parent;
    }
    return pos;
}
