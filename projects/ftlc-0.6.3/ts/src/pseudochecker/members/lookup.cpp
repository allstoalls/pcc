// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

PseudoType* get_return_type_of_signature(Node* signature_node) {
    switch (signature_node->kind) {
        case KindGetAccessor: return get_type_of_accessor(signature_node);
        case KindMethodDeclaration: case KindFunctionDeclaration: case KindConstructor: case KindMethodSignature:
        case KindCallSignature: case KindConstructSignature: case KindSetAccessor: case KindIndexSignature:
        case KindFunctionType: case KindConstructorType: case KindFunctionExpression: case KindArrowFunction:
        case KindJSDocSignature: return create_return_from_signature(signature_node);
        default:
            Debug::fail_bad_syntax_kind(Any(signature_node), Args(Str("Node needs to be an inferrable node")));
            return nullptr;
    }
}

PseudoType* get_type_of_declaration(Node* node) {
    switch (node->kind) {
        case KindParameter: return type_from_parameter(node->as_parameter_declaration());
        case KindVariableDeclaration: return type_from_variable(node->as_variable_declaration());
        case KindPropertySignature: case KindPropertyDeclaration:
        case KindJSDocPropertyTag: return type_from_property(node);
        case KindBindingElement: case KindCallExpression: return new_pseudo_type_no_result(node);
        case KindExportAssignment: return type_from_expression(node->as_export_assignment()->expression);
        case KindPropertyAccessExpression: case KindElementAccessExpression:
        case KindBinaryExpression: return type_from_expando_property(node);
        case KindPropertyAssignment: case KindShorthandPropertyAssignment: return type_from_property_assignment(node);
        default:
            Debug::fail_bad_syntax_kind(Any(node), Args(Str("node needs to be an inferrable node")));
            return nullptr;
    }
}

PseudoType* type_from_property_assignment(Node* node) {
    if (auto annotation = node->type()) return new_pseudo_type_direct(annotation);
    if (node->kind == KindPropertyAssignment && node->initializer())
        if (auto expr = type_from_expression(node->initializer()); !is_only_inferred(expr)) return expr;
    return new_pseudo_type_no_result(node);
}

PseudoType* type_from_expando_property(Node* node) {
    auto declared_type = node->type();
    return declared_type ? new_pseudo_type_direct(declared_type) : new_pseudo_type_no_result(node);
}

PseudoType* type_from_property(Node* node) {
    if (auto t = node->type()) return new_pseudo_type_direct(t);
    if (is_property_declaration(node)) {
        if (auto init = node->initializer(); init && !is_contextually_typed(node)) {
            if (has_syntactic_modifier(node, ModifierFlagsReadonly) && is_template_expression(init))
                return new_pseudo_type_no_result(node);
            auto expr = type_from_expression(init);
            if (!is_only_inferred(expr))
                return expr->kind != PseudoTypeKindDirect && node->question_token()
                    ? add_undefined_if_definitely_required(expr)
                    : expr;
        }
    }
    return new_pseudo_type_no_result(node);
}

PseudoType* type_from_variable(VariableDeclaration* declaration) {
    if (auto t = declaration->type) return new_pseudo_type_direct(t);
    auto init = declaration->initializer;
    auto symbol = declaration->DeclarationBase::symbol;
    if (init && symbol && count_where(symbol->declarations(), is_variable_declaration) == 1) {
        if (!is_contextually_typed(declaration->as_node())) {
            if (is_var_const(declaration->as_node()) && is_template_expression(init))
                return new_pseudo_type_no_result(declaration->as_node());
            if (auto expr = type_from_expression(init); !is_only_inferred(expr)) return expr;
        }
    }
    return new_pseudo_type_no_result(declaration->as_node());
}

PseudoType* type_from_accessor(Node* accessor) {
    auto accessor_declarations =
        get_all_accessor_declarations_for_declaration(accessor, accessor->declaration_data()->symbol->declarations());
    auto accessor_type = get_type_annotation_from_all_accessor_declarations(accessor, accessor_declarations);
    if (accessor_type && !is_type_predicate_node(accessor_type)) return new_pseudo_type_direct(accessor_type);
    if (accessor_declarations.get_accessor) {
        auto res = create_return_from_signature(accessor_declarations.get_accessor->as_node());
        if (is_only_inferred(res)) {
            auto error_nodes = slice_of<Node*>(accessor_declarations.get_accessor->as_node());
            if (accessor_declarations.set_accessor) error_nodes.push(accessor_declarations.set_accessor->as_node());
            res = new_pseudo_type_inferred(res->as<PseudoTypeInferred>()->expression,
                                           res->as<PseudoTypeInferred>()->is_signature_return, error_nodes);
        }
        return res;
    }
    return new_pseudo_type_no_result(accessor);
}

Node* get_type_annotation_from_all_accessor_declarations(Node* node, AllAccessorDeclarations accessors) {
    auto accessor_type = get_type_annotation_from_accessor(node);
    if (!accessor_type && node != accessors.first_accessor)
        accessor_type = get_type_annotation_from_accessor(accessors.first_accessor);
    if (!accessor_type && accessors.second_accessor && node != accessors.second_accessor)
        accessor_type = get_type_annotation_from_accessor(accessors.second_accessor);
    return accessor_type;
}

Node* get_type_annotation_from_accessor(Node* node) {
    if (!node) return nullptr;
    if (node->kind == KindGetAccessor) return node->as_get_accessor_declaration()->FunctionLikeBase::type;
    auto set = node->as_set_accessor_declaration();
    if (!set->FunctionLikeBase::parameters || len(set->FunctionLikeBase::parameters->nodes) < 1) return nullptr;
    auto p = set->FunctionLikeBase::parameters->nodes[0];
    if (!is_parameter_declaration(p)) return nullptr;
    return p->as_parameter_declaration()->type;
}

PseudoType* create_return_from_signature(Node* fn) {
    if (is_function_like(fn))
        if (auto return_type = fn->function_like_data()->type) return new_pseudo_type_direct(return_type);
    if (is_value_signature_declaration(fn)) return type_from_single_return_expression(fn);
    return new_pseudo_type_no_result(fn);
}

PseudoType* type_from_single_return_expression(Node* fn) {
    Node* candidate_expr{};
    if (fn && !node_is_missing(fn->body())) {
        auto flags = get_function_flags(fn);
        if (flags & FunctionFlagsAsyncGenerator) return new_pseudo_type_inferred(fn, true);
        auto body = fn->body();
        if (is_block(body)) {
            for_each_return_statement(body, [&](Node* stmt) -> bool {
                auto is_second = candidate_expr || stmt->parent != body;
                candidate_expr = is_second ? nullptr : +stmt->as_return_statement()->expression;
                return is_second;
            });
        } else {
            candidate_expr = body;
        }
    }
    if (candidate_expr) {
        if (is_contextually_typed(candidate_expr)) {
            Node* t{};
            if (candidate_expr->kind == KindTypeAssertionExpression) t = candidate_expr->as_type_assertion()->type;
            else if (candidate_expr->kind == KindAsExpression) t = candidate_expr->as_as_expression()->type;
            if (t && !is_const_type_reference(t)) return new_pseudo_type_direct(t);
        } else {
            return type_from_expression(candidate_expr);
        }
    }
    return new_pseudo_type_inferred(fn, true);
}

PseudoType* type_from_expression(Node* node) {
    switch (node->kind) {
        case KindOmittedExpression: return pseudo_type_undefined;
        case KindParenthesizedExpression: return type_from_expression(node->as_parenthesized_expression()->expression);
        case KindIdentifier:
            if (node->as_identifier()->text == "undefined") return pseudo_type_undefined;
            break;
        case KindNullKeyword: return pseudo_type_null;
        case KindArrowFunction: case KindFunctionExpression: return type_from_function_like_expression(node);
        case KindTypeAssertionExpression:
            return type_from_type_assertion(node->as_type_assertion()->expression, node->as_type_assertion()->type);
        case KindAsExpression:
            return type_from_type_assertion(node->as_as_expression()->expression, node->as_as_expression()->type);
        case KindPrefixUnaryExpression:
            if (is_primitive_literal_value(node, true))
                return type_from_primitive_literal_prefix(node->as_prefix_unary_expression());
            break;
        case KindArrayLiteralExpression: return type_from_array_literal(node->as_array_literal_expression());
        case KindObjectLiteralExpression: return type_from_object_literal(node->as_object_literal_expression());
        case KindClassExpression: return new_pseudo_type_inferred(node, false, slice_of<Node*>(node));
        case KindTemplateExpression:
            if (is_in_const_context(node)) return new_pseudo_type_inferred(node, false);
            return new_pseudo_type_maybe_const_location(node, new_pseudo_type_inferred(node, false),
                                                        pseudo_type_string);
        case KindNumericLiteral:
            return new_pseudo_type_maybe_const_location(
                node, new_pseudo_type_literal(PseudoTypeKindNumericLiteral, node), pseudo_type_number);
        case KindNoSubstitutionTemplateLiteral: case KindStringLiteral:
            return new_pseudo_type_maybe_const_location(
                node, new_pseudo_type_literal(PseudoTypeKindStringLiteral, node), pseudo_type_string);
        case KindBigIntLiteral:
            return new_pseudo_type_maybe_const_location(
                node, new_pseudo_type_literal(PseudoTypeKindBigIntLiteral, node), pseudo_type_big_int);
        case KindTrueKeyword: return new_pseudo_type_maybe_const_location(node, pseudo_type_true, pseudo_type_boolean);
        case KindFalseKeyword:
            return new_pseudo_type_maybe_const_location(node, pseudo_type_false, pseudo_type_boolean);
    }
    return new_pseudo_type_inferred(node, false);
}

PseudoType* type_from_object_literal(ObjectLiteralExpression* node) {
    if (auto error_nodes = can_get_type_from_object_literal(node); error_nodes != nullptr)
        return new_pseudo_type_inferred(node->as_node(), false, error_nodes);
    if (!node->properties || len(node->properties->nodes) == 0)
        return create(PseudoTypeObjectLiteral{{PseudoTypeKindObjectLiteral}, nullptr});
    auto results = make_slice<PseudoObjectElement*>(0, len(node->properties->nodes));
    for (auto e : node->properties->nodes) {
        switch (e->kind) {
            case KindMethodDeclaration: {
                auto optional = e->question_token() != nullptr;
                if (e->function_like_data()->full_signature) {
                    results.push(create(
                        PseudoPropertyAssignment{{PseudoObjectElementKindPropertyAssignment, e->name(), optional},
                                                 false,
                                                 new_pseudo_type_direct(e->function_like_data()->full_signature)}));
                } else {
                    Slice<PseudoParameter*> parameters = clone_parameters(e->parameter_list());
                    PseudoType* return_type = create_return_from_signature(e);
                    results.push(create(PseudoObjectMethod{
                        {PseudoObjectElementKindMethod, e->name(), optional, e},
                        clone_type_parameters(e->as_method_declaration()->FunctionLikeBase::type_parameters),
                        parameters, return_type}));
                }
                break;
            }
            case KindPropertyAssignment:
                results.push(create(PseudoPropertyAssignment{
                    {PseudoObjectElementKindPropertyAssignment, e->name(), e->question_token() != nullptr},
                    false,
                    type_from_expression(e->initializer())}));
                break;
            case KindSetAccessor: case KindGetAccessor:
                if (auto member = get_accessor_member(e, e->name())) results.push(member);
                break;
        }
    }
    return create(PseudoTypeObjectLiteral{{PseudoTypeKindObjectLiteral}, results});
}

PseudoObjectElement* get_accessor_member(Node* accessor, Node* name) {
    auto all_accessors = get_all_accessor_declarations_for_declaration(accessor, accessor->symbol()->declarations());
    if (all_accessors.get_accessor && all_accessors.get_accessor->FunctionLikeBase::type && all_accessors.set_accessor
        && len(all_accessors.set_accessor->FunctionLikeBase::parameters->nodes) > 0
        && all_accessors.set_accessor->FunctionLikeBase::parameters->nodes[0]->as_parameter_declaration()->type) {
        if (is_get_accessor_declaration(accessor)) {
            return create(PseudoGetAccessor{{PseudoObjectElementKindGetAccessor, name, false, accessor},
                                            type_from_accessor(accessor)});
        } else {
            return create(PseudoSetAccessor{
                {PseudoObjectElementKindSetAccessor, name, false, accessor},
                clone_parameters(accessor->as_set_accessor_declaration()->FunctionLikeBase::parameters)[0]});
        }
    }
    if (accessor == all_accessors.first_accessor) {
        auto accessor_type = type_from_accessor(accessor);
        auto readonly = is_get_accessor_declaration(accessor) && !all_accessors.second_accessor;
        return create(PseudoPropertyAssignment{
            {PseudoObjectElementKindPropertyAssignment, name, false}, readonly, accessor_type});
    }
    return nullptr;
}

Slice<Node*> can_get_type_from_object_literal(ObjectLiteralExpression* node) {
    if (!node->properties || len(node->properties->nodes) == 0) return nullptr;
    Slice<Node*> error_nodes{};
    for (auto e : node->properties->nodes)
        if ((e->flags & NodeFlagsThisNodeHasError) || e->kind == KindShorthandPropertyAssignment
            || e->kind == KindSpreadAssignment)
            error_nodes.push(e);
        else if ((e->name()->flags & NodeFlagsThisNodeHasError)
                 || is_computed_property_name(e->name()) && !is_primitive_literal_value(e->name()->expression(), false))
            error_nodes.push(e->name());
        else if (is_private_identifier(e->name())) error_nodes.push(e);
    return error_nodes;
}

PseudoType* type_from_array_literal(ArrayLiteralExpression* node) {
    if (auto error_nodes = can_get_type_from_array_literal(node); error_nodes != nullptr)
        return new_pseudo_type_inferred(node->as_node(), false, error_nodes);
    if (is_in_const_context(node->as_node()) && is_contextually_typed(node->as_node()))
        return new_pseudo_type_inferred(node->as_node(), false);
    auto results = make_slice<PseudoType*>(0, len(node->elements->nodes));
    for (auto e : node->elements->nodes) results.push(type_from_expression(e));
    return create(PseudoTypeTuple{{PseudoTypeKindTuple}, results});
}

Slice<Node*> can_get_type_from_array_literal(ArrayLiteralExpression* node) {
    if (!is_in_const_context(node->as_node())) return slice_of<Node*>(node->as_node());
    for (auto e : node->elements->nodes)
        if (e->kind == KindSpreadElement) return slice_of<Node*>(e);
    return nullptr;
}

PseudoType* type_from_primitive_literal_prefix(PrefixUnaryExpression* node) {
    auto expr = node->as_node();
    if (node->operator_ == KindPlusToken) expr = node->operand;
    auto inner = node->operand;
    if (inner->kind == KindBigIntLiteral)
        return new_pseudo_type_maybe_const_location(
            node->as_node(), new_pseudo_type_literal(PseudoTypeKindBigIntLiteral, expr->as_node()),
            pseudo_type_big_int);
    if (inner->kind == KindNumericLiteral)
        return new_pseudo_type_maybe_const_location(
            node->as_node(), new_pseudo_type_literal(PseudoTypeKindNumericLiteral, expr->as_node()),
            pseudo_type_number);
    Debug::fail_bad_syntax_kind(Any(inner), nullptr);
    return nullptr;
}

PseudoType* type_from_type_assertion(Node* expression, Node* type_node) {
    if (is_const_type_reference(type_node)) return type_from_expression(expression);
    return new_pseudo_type_direct(type_node);
}

PseudoType* type_from_function_like_expression(Node* node) {
    if (node->function_like_data()->full_signature)
        return new_pseudo_type_direct(node->function_like_data()->full_signature);
    auto return_type = create_return_from_signature(node);
    auto type_parameters = clone_type_parameters(node->function_like_data()->type_parameters);
    auto parameters = clone_parameters(node->function_like_data()->parameters);
    return create(PseudoTypeSingleCallSignature{
        {PseudoTypeKindSingleCallSignature}, node, parameters, type_parameters, return_type});
}

Slice<TypeParameterDeclaration*> clone_type_parameters(NodeList* nodes) {
    if (!nodes || len(nodes->nodes) == 0) return nullptr;
    auto result = make_slice<TypeParameterDeclaration*>(0, len(nodes->nodes));
    for (auto e : nodes->nodes) result.push(e->as_type_parameter_declaration());
    return result;
}

PseudoType* type_from_parameter(ParameterDeclaration* node) {
    auto parameters = node->parent->parameters();
    return type_from_parameter_worker(node, Slices::index(parameters, node->as_node()),
                                      last_required_param_index(parameters));
}

PseudoType* type_from_parameter_worker(ParameterDeclaration* node, int self_idx, int last_required) {
    auto parent = node->parent;
    if (parent->kind == KindSetAccessor) return get_type_of_accessor(parent);
    auto has_required_after = self_idx < last_required - 1;
    if (auto declared_type = node->type) {
        auto result = new_pseudo_type_direct(declared_type);
        if (strict_null_checks && node->initializer && has_required_after)
            return add_undefined_if_definitely_required(result);
        return result;
    }
    if (node->initializer && is_identifier(node->name()) && !is_contextually_typed(node->as_node())) {
        auto expr = type_from_expression(node->initializer);
        if (is_only_inferred(expr))
            expr = new_pseudo_type_inferred(expr->as<PseudoTypeInferred>()->expression, false,
                                            slice_of<Node*>(node->as_node()));
        return strict_null_checks && has_required_after ? add_undefined_if_definitely_required(expr) : expr;
    }
    return new_pseudo_type_no_result(node->as_node());
}

Slice<PseudoParameter*> clone_parameters(NodeList* nodes) {
    if (!nodes || len(nodes->nodes) == 0) return nullptr;
    auto last_required = last_required_param_index(nodes->nodes);
    auto result = make_slice<PseudoParameter*>(0, len(nodes->nodes));
    for (auto [i, e] : enumerate(nodes->nodes)) {
        auto p = e->as_parameter_declaration();
        auto optional = p->question_token != nullptr;
        if (!optional && p->initializer) optional = i >= last_required - 1;
        result.push(create(PseudoParameter{p->dot_dot_dot_token != nullptr, e->name(), optional,
                                           type_from_parameter_worker(p, i, last_required)}));
    }
    return result;
}
