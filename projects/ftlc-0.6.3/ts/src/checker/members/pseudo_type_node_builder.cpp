// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Node* pseudo_type_to_node_with_checker_fallback(PseudoChecker::PseudoType* t, Type* checker_type) {
    if (t->kind == PseudoChecker::PseudoTypeKindInferred) {
        if (!ctx->suppress_report_inference_fallback) {
            if (auto error_nodes = t->as<PseudoChecker::PseudoTypeInferred>()->error_nodes; len(error_nodes) > 0)
                for (auto n : error_nodes) ctx->tracker->report_inference_fallback(n);
            else ctx->tracker->report_inference_fallback(t->as<PseudoChecker::PseudoTypeInferred>()->expression);
        }
        return type_to_type_node_without_reports(checker_type);
    } else if (t->kind == PseudoChecker::PseudoTypeKindDirect) {
        auto existing = t->as<PseudoChecker::PseudoTypeDirect>()->type_node;
        if (!can_reuse_existing_js_type_node(existing, checker_type)) {
            if (!ctx->suppress_report_inference_fallback) ctx->tracker->report_inference_fallback(existing);
            return type_to_type_node_without_reports(checker_type);
        }
    }
    return pseudo_type_to_node(t);
}

Node* pseudo_type_to_node(PseudoChecker::PseudoType* t) {
    Later cleanup_later;
    Debug::assert(t);
    switch (t->kind) {
        case PseudoChecker::PseudoTypeKindDirect:
            return reuse_type_node(t->as<PseudoChecker::PseudoTypeDirect>()->type_node);
        case PseudoChecker::PseudoTypeKindInferred: {
            auto inferred = t->as<PseudoChecker::PseudoTypeInferred>();
            auto node = inferred->expression;
            if (auto error_nodes = inferred->error_nodes; len(error_nodes) > 0)
                for (auto n : error_nodes) ctx->tracker->report_inference_fallback(n);
            else if (is_entity_name_expression(node) && is_declaration(node->parent))
                ctx->tracker->report_inference_fallback(node->parent);
            else ctx->tracker->report_inference_fallback(node);
            if (inferred->is_signature_return)
                return serialize_return_type_for_signature(ch->get_signature_from_declaration(node), false);
            if (is_return_statement(node->parent)) {
                auto enclosing = get_containing_function(node);
                if (is_accessor(enclosing)) return serialize_type_for_declaration(enclosing, nullptr, nullptr, false);
                return serialize_return_type_for_signature(ch->get_signature_from_declaration(enclosing), false);
            }
            if (is_arrow_function(node->parent) && node->parent->as_arrow_function()->BodyBase::body == node)
                return serialize_return_type_for_signature(ch->get_signature_from_declaration(node->parent), false);
            if (is_declaration(node->parent))
                return serialize_type_for_declaration(node->parent, nullptr, nullptr, false);
            return type_to_type_node(ch->get_type_of_expression(node));
        }
        case PseudoChecker::PseudoTypeKindNoResult: {
            auto node = t->as<PseudoChecker::PseudoTypeNoResult>()->declaration;
            ctx->tracker->report_inference_fallback(node);
            if (is_function_like(node) && !is_accessor(node))
                return serialize_return_type_for_signature(ch->get_signature_from_declaration(node), false);
            return serialize_type_for_declaration(node, nullptr, nullptr, false);
        }
        case PseudoChecker::PseudoTypeKindMaybeConstLocation: {
            auto d = t->as<PseudoChecker::PseudoTypeMaybeConstLocation>();
            auto is_in_const_context = ch->is_const_context(d->node);
            if (!is_in_const_context && PseudoChecker::is_in_const_context(d->node)) {
                auto contextual_type = ch->get_contextual_type(d->node, ContextFlagsNone);
                auto t = pseudo_type_to_type(d->const_type);
                if (t
                    && ch->is_literal_of_contextual_type(
                        t, ch->instantiate_contextual_type(contextual_type, d->node, ContextFlagsNone)))
                    is_in_const_context = true;
            }
            return pseudo_type_to_node(is_in_const_context ? d->const_type : d->regular_type);
        }
        case PseudoChecker::PseudoTypeKindUnion: {
            Slice<Node*> res{};
            bool has_elided_type{};
            bool has_undefined{};
            auto members = t->as<PseudoChecker::PseudoTypeUnion>()->types;
            auto append_type_node = [&](this auto& append_type_node, Node* node) -> void {
                if (is_union_type_node(node)) {
                    for (auto node2 : node->as_union_type_node()->types->nodes) append_type_node(node2);
                    return;
                }
                if (node->kind == KindUndefinedKeyword) {
                    if (has_undefined) return;
                    has_undefined = true;
                }
                res.push(node);
            };
            for (auto m : members) {
                if (!ch->strict_null_checks
                    && (m->kind == PseudoChecker::PseudoTypeKindUndefined
                        || m->kind == PseudoChecker::PseudoTypeKindNull)) {
                    has_elided_type = true;
                    continue;
                }
                append_type_node(pseudo_type_to_node(m));
            }
            if (len(res) == 1) return res[0];
            if (len(res) == 0) return f->new_token(has_elided_type ? KindAnyKeyword : KindNeverKeyword);
            return f->make<UnionTypeNode>(f->new_node_list(res));
        }
        case PseudoChecker::PseudoTypeKindUndefined:
            return f->new_token(ch->strict_null_checks ? KindUndefinedKeyword : KindAnyKeyword);
        case PseudoChecker::PseudoTypeKindNull:
            if (!ch->strict_null_checks) return f->new_token(KindAnyKeyword);
            return f->make<LiteralTypeNode>(f->new_token(KindNullKeyword));
        case PseudoChecker::PseudoTypeKindAny: return f->new_token(KindAnyKeyword);
        case PseudoChecker::PseudoTypeKindString: return f->new_token(KindStringKeyword);
        case PseudoChecker::PseudoTypeKindNumber: return f->new_token(KindNumberKeyword);
        case PseudoChecker::PseudoTypeKindBigInt: return f->new_token(KindBigIntKeyword);
        case PseudoChecker::PseudoTypeKindBoolean: return f->new_token(KindBooleanKeyword);
        case PseudoChecker::PseudoTypeKindFalse: return f->make<LiteralTypeNode>(f->new_token(KindFalseKeyword));
        case PseudoChecker::PseudoTypeKindTrue: return f->make<LiteralTypeNode>(f->new_token(KindTrueKeyword));
        case PseudoChecker::PseudoTypeKindSingleCallSignature: {
            auto d = t->as<PseudoChecker::PseudoTypeSingleCallSignature>();
            auto signature = ch->get_signature_from_declaration(d->signature);
            auto expanded_params = ch->get_expanded_parameters(signature, true)[0];
            Func<void()> cleanup = enter_new_scope(d->signature, expanded_params, signature->type_parameters(),
                                                   signature->parameters, signature->mapper);
            cleanup_later.set([=, this]() mutable { cleanup(); });
            auto type_params = pseudo_type_parameters_to_node_list(d->type_parameters);
            auto params = pseudo_parameters_to_node_list(d->parameters);
            return f->make<FunctionTypeNode>(type_params, params, pseudo_type_to_node(d->return_type));
        }
        case PseudoChecker::PseudoTypeKindTuple: {
            Slice<Node*> res{};
            auto elements = t->as<PseudoChecker::PseudoTypeTuple>()->elements;
            for (auto e : elements) res.push(pseudo_type_to_node(e));
            return f->make<TypeOperatorNode>(KindReadonlyKeyword, f->make<TupleTypeNode>(f->new_node_list(res)));
        }
        case PseudoChecker::PseudoTypeKindObjectLiteral: {
            auto elements = t->as<PseudoChecker::PseudoTypeObjectLiteral>()->elements;
            if (len(elements) == 0) return f->make<TypeLiteralNode>(f->new_node_list(nullptr));
            auto is_const = ch->is_const_context(elements[0]->name->parent->parent);
            auto new_elements = make_slice<Node*>(0, len(elements));
            Func<void()> restore_object_literal_flags = save_restore_flags();
            ctx->flags |= Nodebuilder::FlagsInObjectTypeLiteral;
            for (auto e : elements) {
                ModifierList* modifiers{};
                if (is_const
                    || e->kind == PseudoChecker::PseudoObjectElementKindPropertyAssignment
                        && e->as<PseudoChecker::PseudoPropertyAssignment>()->readonly)
                    modifiers = f->new_modifier_list(slice_of<Node*>(f->new_token(KindReadonlyKeyword)));
                Func<void()> cleanup{};
                if (e->kind != PseudoChecker::PseudoObjectElementKindPropertyAssignment) {
                    auto signature = ch->get_signature_from_declaration(e->signature);
                    auto expanded_params = ch->get_expanded_parameters(signature, true)[0];
                    cleanup = enter_new_scope(e->signature, expanded_params, signature->type_parameters(),
                                              signature->parameters, signature->mapper);
                }
                Node* new_prop{};
                switch (e->kind) {
                    case PseudoChecker::PseudoObjectElementKindMethod: {
                        auto d = e->as<PseudoChecker::PseudoObjectMethod>();
                        auto type_params = pseudo_type_parameters_to_node_list(d->type_parameters);
                        auto name = reuse_name(e->name, !is_const);
                        auto parameter_list = pseudo_parameters_to_node_list(d->parameters);
                        auto result_type = pseudo_type_to_node(d->return_type);
                        if (is_const)
                            new_prop = f->make<PropertySignatureDeclaration>(
                                modifiers, name, nullptr,
                                f->make<FunctionTypeNode>(type_params, parameter_list, result_type), nullptr);
                        else
                            new_prop = f->make<MethodSignatureDeclaration>(modifiers, name, nullptr, type_params,
                                                                           parameter_list, result_type);
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindPropertyAssignment: {
                        auto d = e->as<PseudoChecker::PseudoPropertyAssignment>();
                        Node* name = reuse_name(e->name, false);
                        Node* type = pseudo_type_to_node(d->type);
                        new_prop = f->make<PropertySignatureDeclaration>(modifiers, name, nullptr, type, nullptr);
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindSetAccessor: {
                        auto d = e->as<PseudoChecker::PseudoSetAccessor>();
                        Node* name = reuse_name(e->name, false);
                        NodeList* parameter_list =
                            f->new_node_list(slice_of<Node*>(pseudo_parameter_to_node(d->parameter)));
                        new_prop = f->make<SetAccessorDeclaration>(nullptr, name, nullptr, parameter_list, nullptr,
                                                                   nullptr, nullptr);
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindGetAccessor: {
                        auto d = e->as<PseudoChecker::PseudoGetAccessor>();
                        Node* name = reuse_name(e->name, false);
                        Node* type = pseudo_type_to_node(d->type);
                        new_prop =
                            f->make<GetAccessorDeclaration>(nullptr, name, nullptr, nullptr, type, nullptr, nullptr);
                        break;
                    }
                }
                new_elements.push(new_prop);
                if (cleanup != nullptr) cleanup();
            }
            restore_object_literal_flags();
            return f->make<TypeLiteralNode>(f->new_node_list(new_elements));
        }
        case PseudoChecker::PseudoTypeKindStringLiteral: case PseudoChecker::PseudoTypeKindNumericLiteral:
        case PseudoChecker::PseudoTypeKindBigIntLiteral: {
            return f->make<LiteralTypeNode>(reuse_node(t->as<PseudoChecker::PseudoTypeLiteral>()->node));
        }
        default:
            Debug::assert_never(Any(t->kind), Args(Str("Unhandled pseudotype kind in pseudotype node construction")));
            return nullptr;
    }
}

NodeList* pseudo_type_parameters_to_node_list(Slice<TypeParameterDeclaration*> params) {
    if (len(params) == 0) return nullptr;
    return f->new_node_list(Core::map<TypeParameterDeclaration*, Node*>(
        params, [&](TypeParameterDeclaration* p) { return reuse_node(p->as_node()); }));
}

NodeList* pseudo_parameters_to_node_list(Slice<PseudoChecker::PseudoParameter*> params) {
    auto res = make_slice<Node*>(0, len(params));
    for (auto p : params) res.push(pseudo_parameter_to_node(p));
    return f->new_node_list(res);
}

Node* pseudo_parameter_to_node(PseudoChecker::PseudoParameter* p) {
    Node* dot_dot_dot = p->rest ? f->new_token(KindDotDotDotToken) : nullptr;
    Node* question_mark = p->optional ? f->new_token(KindQuestionToken) : nullptr;
    Node* parameter_name = parameter_to_parameter_declaration_name(p->name->parent->symbol(), p->name->parent);
    Node* parameter_type = pseudo_type_to_node(p->type);
    return f->make<ParameterDeclaration>(nullptr, dot_dot_dot, parameter_name, question_mark, parameter_type, nullptr);
}

bool pseudo_type_equivalent_to_type(PseudoChecker::PseudoType* t, Type* type, bool is_optional_annotated,
                                    bool report_errors) {
    if (type && ch->is_error_type(type)) return true;
    auto type_from_pseudo = pseudo_type_to_type(t);
    if (type_from_pseudo == type) return true;
    auto undefined_stripped = is_optional_annotated ? ch->get_type_with_facts(type, TypeFactsNEUndefined) : type;
    if (type_from_pseudo && type) {
        auto is_identical_union = [&](Type* t) {
            return (type_from_pseudo->flags_ & t->flags_ & TypeFlagsUnion)
                && ch->compare_types_identical(type_from_pseudo, t) == TernaryTrue;
        };
        if (is_optional_annotated && (undefined_stripped == type_from_pseudo || is_identical_union(undefined_stripped)))
            return true;
        if (ch->get_regular_type_of_literal_type(type_from_pseudo) == ch->get_regular_type_of_literal_type(type)
            || is_identical_union(type))
            return true;
    }
    auto fail = [&](Node* node) {
        if (report_errors) ctx->tracker->report_inference_fallback(node);
        return false;
    };
    switch (t->kind) {
        case PseudoChecker::PseudoTypeKindInferred:
            if (auto error_nodes = t->as<PseudoChecker::PseudoTypeInferred>()->error_nodes; len(error_nodes) > 0) {
                for (auto n : error_nodes) fail(n);
                return false;
            }
            return fail(t->as<PseudoChecker::PseudoTypeInferred>()->expression);
        case PseudoChecker::PseudoTypeKindObjectLiteral: {
            auto pt = t->as<PseudoChecker::PseudoTypeObjectLiteral>();
            if (!type) return false;
            auto target_props = ch->get_properties_of_type(undefined_stripped);
            int target_decl_count = 0;
            for (auto prop : target_props) target_decl_count += len(prop->declarations());
            if (len(pt->elements) != target_decl_count) return false;
            for (auto e : pt->elements) {
                auto elem_symbol = e->name->parent->symbol();
                Symbol* target_prop =
                    elem_symbol ? ch->get_property_of_type(undefined_stripped, elem_symbol->name()) : nullptr;
                if (!target_prop) {
                    target_prop = Core::find(target_props, [&](Symbol* prop) {
                        return prop->value_declaration() && prop->value_declaration()->name() == e->name;
                    });
                    if (!target_prop) return fail(e->name->parent);
                }
                auto target_is_optional = (target_prop->flags() & SymbolFlagsOptional) != SymbolFlags(0);
                if (e->optional != target_is_optional) return fail(e->name->parent);
                auto prop_type = ch->get_type_of_symbol(target_prop);
                prop_type = ch->remove_missing_type(prop_type, target_is_optional);
                switch (e->kind) {
                    case PseudoChecker::PseudoObjectElementKindPropertyAssignment: {
                        auto d = e->as<PseudoChecker::PseudoPropertyAssignment>();
                        if (!pseudo_type_equivalent_to_type(d->type, prop_type, e->optional, false)) {
                            if (d->type->kind == PseudoChecker::PseudoTypeKindInferred
                                && len(d->type->as<PseudoChecker::PseudoTypeInferred>()->error_nodes) > 0)
                                for (auto n : d->type->as<PseudoChecker::PseudoTypeInferred>()->error_nodes) fail(n);
                            else if (!is_structural_pseudo_type(d->type)) fail(e->name->parent);
                            return false;
                        }
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindMethod: {
                        auto d = e->as<PseudoChecker::PseudoObjectMethod>();
                        auto target_sig = ch->get_single_call_signature(prop_type);
                        if (!target_sig) continue;
                        auto param_eq = pseudo_parameters_equivalent_to_parameters(d->parameters, target_sig,
                                                                                   report_errors, e->name->parent);
                        if (!param_eq) return false;
                        if (auto target_predicate = ch->get_type_predicate_of_signature(target_sig)) {
                            if (!pseudo_return_type_matches_predicate(d->return_type, target_predicate))
                                return fail(e->name->parent);
                        } else if (!pseudo_type_equivalent_to_type(
                                       d->return_type, ch->get_return_type_of_signature(target_sig), false, false))
                            return fail(e->name->parent);
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindGetAccessor: {
                        auto d = e->as<PseudoChecker::PseudoGetAccessor>();
                        if (!pseudo_type_equivalent_to_type(d->type, prop_type, false, false))
                            return fail(e->name->parent);
                        break;
                    }
                    case PseudoChecker::PseudoObjectElementKindSetAccessor: {
                        auto d = e->as<PseudoChecker::PseudoSetAccessor>();
                        auto write_type = ch->get_write_type_of_symbol(target_prop);
                        if (!pseudo_type_equivalent_to_type(d->parameter->type, write_type, false, false))
                            return fail(e->name->parent);
                        break;
                    }
                }
            }
            return true;
        }
        case PseudoChecker::PseudoTypeKindTuple: {
            auto pt = t->as<PseudoChecker::PseudoTypeTuple>();
            if (!undefined_stripped || !is_tuple_type(undefined_stripped)) return false;
            if (undefined_stripped->target_tuple_type()->combined_flags & ElementFlagsNonRequired) return false;
            auto element_types = ch->get_type_arguments(undefined_stripped);
            if (len(pt->elements) != len(element_types)) return false;
            for (auto [i, elem] : enumerate(pt->elements))
                if (!pseudo_type_equivalent_to_type(elem, element_types[i], false, report_errors)) return false;
            return true;
        }
        case PseudoChecker::PseudoTypeKindSingleCallSignature: {
            auto target_sig = ch->get_single_call_signature(undefined_stripped);
            if (!target_sig) return false;
            auto pt = t->as<PseudoChecker::PseudoTypeSingleCallSignature>();
            if (len(target_sig->type_parameters()) != len(pt->type_parameters)) return fail(pt->signature);
            auto param_eq =
                pseudo_parameters_equivalent_to_parameters(pt->parameters, target_sig, report_errors, pt->signature);
            if (!param_eq) return false;
            if (auto target_predicate = ch->get_type_predicate_of_signature(target_sig)) {
                if (!pseudo_return_type_matches_predicate(pt->return_type, target_predicate))
                    return fail(pt->signature);
            } else if (!pseudo_type_equivalent_to_type(pt->return_type, ch->get_return_type_of_signature(target_sig),
                                                       false, report_errors)) {
                return false;
            }
            return true;
        }
        case PseudoChecker::PseudoTypeKindNoResult:
            return fail(t->as<PseudoChecker::PseudoTypeNoResult>()->declaration);
        default: return false;
    }
}

bool pseudo_parameters_equivalent_to_parameters(Slice<PseudoChecker::PseudoParameter*> params, Signature* target_sig,
                                                bool report_errors, Node* non_param_error_location) {
    auto fail = [&](Node* node) {
        if (report_errors) ctx->tracker->report_inference_fallback(node);
        return false;
    };
    if (auto this_parameter = target_sig->this_parameter()) {
        if (len(params) == 0 || !is_this_identifier(params[0]->name)) return fail(non_param_error_location);
        if (!pseudo_type_equivalent_to_type(params[0]->type, ch->get_type_of_parameter(this_parameter),
                                            params[0]->optional, false))
            return fail(params[0]->name->parent);
        params = params.from(1);
    }
    if (len(target_sig->parameters) != len(params)) return fail(non_param_error_location);
    for (auto [i, p] : enumerate(params)) {
        auto target_param = target_sig->parameters[i];
        if (p->optional != ch->is_optional_parameter(target_param->value_declaration())) return fail(p->name->parent);
        auto param_type = ch->get_type_of_parameter(target_param);
        if (!pseudo_type_equivalent_to_type(p->type, param_type, p->optional, false)) return fail(p->name->parent);
    }
    return true;
}

bool pseudo_return_type_matches_predicate(PseudoChecker::PseudoType* rt, TypePredicate* predicate) {
    if (rt->kind != PseudoChecker::PseudoTypeKindDirect) return false;
    auto node = rt->as<PseudoChecker::PseudoTypeDirect>()->type_node;
    if (!is_type_predicate_node(node)) return false;
    auto tp = node->as_type_predicate_node();
    auto is_asserts = tp->asserts_modifier != nullptr;
    auto predicate_is_asserts =
        predicate->kind == TypePredicateKindAssertsThis || predicate->kind == TypePredicateKindAssertsIdentifier;
    if (is_asserts != predicate_is_asserts) return false;
    auto is_this = is_this_type_node(tp->parameter_name);
    auto predicate_is_this =
        predicate->kind == TypePredicateKindThis || predicate->kind == TypePredicateKindAssertsThis;
    if (is_this != predicate_is_this || !is_this && tp->parameter_name->text() != predicate->parameter_name)
        return false;
    if (!predicate->t || !tp->type) return !predicate->t && !tp->type;
    return ch->compare_types_identical(ch->get_type_from_type_node(tp->type), predicate->t) == TernaryTrue;
}

Type* pseudo_type_to_type(PseudoChecker::PseudoType* t) {
    Debug::assert(t);
    switch (t->kind) {
        case PseudoChecker::PseudoTypeKindDirect:
            return ch->get_type_from_type_node(t->as<PseudoChecker::PseudoTypeDirect>()->type_node);
        case PseudoChecker::PseudoTypeKindInferred: {
            auto node = t->as<PseudoChecker::PseudoTypeInferred>()->expression;
            if (t->as<PseudoChecker::PseudoTypeInferred>()->is_signature_return)
                return ch->get_return_type_of_signature(ch->get_signature_from_declaration(node));
            return ch->get_widened_type(ch->get_regular_type_of_expression(node));
        }
        case PseudoChecker::PseudoTypeKindNoResult: return nullptr;
        case PseudoChecker::PseudoTypeKindMaybeConstLocation: {
            auto d = t->as<PseudoChecker::PseudoTypeMaybeConstLocation>();
            if (ch->is_const_context(d->node)) return pseudo_type_to_type(d->const_type);
            return pseudo_type_to_type(d->regular_type);
        }
        case PseudoChecker::PseudoTypeKindUnion: {
            Slice<Type*> res{};
            bool has_elided_type{};
            auto members = t->as<PseudoChecker::PseudoTypeUnion>()->types;
            for (auto m : members) {
                if (!ch->strict_null_checks
                    && (m->kind == PseudoChecker::PseudoTypeKindUndefined
                        || m->kind == PseudoChecker::PseudoTypeKindNull)) {
                    has_elided_type = true;
                    continue;
                }
                auto t = pseudo_type_to_type(m);
                if (!t) return nullptr;
                res.push(t);
            }
            if (len(res) == 1) return res[0];
            if (len(res) == 0) return has_elided_type ? ch->any_type : ch->never_type;
            return ch->get_union_type(res);
        }
        case PseudoChecker::PseudoTypeKindUndefined: return ch->undefined_widening_type;
        case PseudoChecker::PseudoTypeKindNull: return ch->null_widening_type;
        case PseudoChecker::PseudoTypeKindAny: return ch->any_type;
        case PseudoChecker::PseudoTypeKindString: return ch->string_type;
        case PseudoChecker::PseudoTypeKindNumber: return ch->number_type;
        case PseudoChecker::PseudoTypeKindBigInt: return ch->bigint_type;
        case PseudoChecker::PseudoTypeKindBoolean: return ch->boolean_type;
        case PseudoChecker::PseudoTypeKindFalse: return ch->false_type;
        case PseudoChecker::PseudoTypeKindTrue: return ch->true_type;
        case PseudoChecker::PseudoTypeKindStringLiteral: case PseudoChecker::PseudoTypeKindNumericLiteral:
        case PseudoChecker::PseudoTypeKindBigIntLiteral: {
            return ch->get_regular_type_of_expression(t->as<PseudoChecker::PseudoTypeLiteral>()->node);
        }
        case PseudoChecker::PseudoTypeKindObjectLiteral: case PseudoChecker::PseudoTypeKindSingleCallSignature:
        case PseudoChecker::PseudoTypeKindTuple: return nullptr;
        default: Debug::fail("Unhandled pseudochecker.PseudoTypeKind in pseudoTypeToType"); return nullptr;
    }
}
