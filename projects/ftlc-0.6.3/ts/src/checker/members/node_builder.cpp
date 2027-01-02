// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

bool check_truncation_length() {
    if (ctx->truncating) return ctx->truncating;
    int max_length = ctx->flags & Nodebuilder::FlagsNoTruncation ? no_truncation_maximum_truncation_length
                                                                 : default_maximum_truncation_length;
    ctx->truncating = ctx->approximate_length > max_length;
    return ctx->truncating;
}

Node* append_reference_to_type(Node* root, Node* ref) {
    if (is_import_type_node(root)) {
        auto imprt = root->as_import_type_node();
        Node* qualifier = imprt->qualifier;
        for (auto id : get_access_stack(ref)) qualifier = qualifier ? f->make<QualifiedName>(qualifier, id) : +id;
        return f->update<ImportTypeNode>(imprt, imprt->is_type_of, imprt->argument, imprt->attributes, qualifier,
                                         ref->type_argument_list());
    } else if (is_type_reference_node(root)) {
        auto type_ref = root->as_type_reference_node();
        Node* type_name = type_ref->type_name;
        for (auto id : get_access_stack(ref)) type_name = f->make<QualifiedName>(type_name, id);
        return f->update<TypeReferenceNode>(type_ref, type_name, ref->type_argument_list());
    }
    Debug::fail_bad_syntax_kind(Any(root), nullptr);
    return nullptr;
}

Node* create_elided_information_placeholder() {
    ctx->approximate_length += 3;
    return create_elided_types(0);
}

Node* create_elided_types(int count) {
    if (ctx->flags & Nodebuilder::FlagsNoTruncation) return f->new_token(KindAnyKeyword);
    auto text = count > 0 ? Fmt::sprintf("... %d more ...", Args(count)) : Str("...");
    return f->make<TypeReferenceNode>(f->new_identifier(text), nullptr);
}

NodeList* map_to_type_nodes(Slice<Type*> list, bool is_bare_list) {
    if (len(list) == 0) return nullptr;
    if (check_truncation_length()) {
        if (!is_bare_list) {
            return f->new_node_list(slice_of<Node*>(create_elided_types(0)));
        } else if (len(list) > 2) {
            auto nodes = slice_of<Node*>(type_to_type_node(list[0]), nullptr, type_to_type_node(list[len(list) - 1]));
            nodes[1] = create_elided_types(len(list) - 2);
            return f->new_node_list(nodes);
        }
    }
    auto may_have_name_collisions = (ctx->flags & Nodebuilder::FlagsUseFullyQualifiedType) == Nodebuilder::Flags(0);
    struct SeenName {
        Type* t{};
        int i{};
    };
    Collections::MultiMap<Str, SeenName>* seen_names{};
    if (may_have_name_collisions) seen_names = create<Collections::MultiMap<Str, SeenName>>();
    auto result = make_slice<Node*>(0, len(list));
    for (auto [i, t] : enumerate(list)) {
        if (auto display_index = i + 1; check_truncation_length() && display_index + 2 < len(list) - 1) {
            result.push(create_elided_types(len(list) - display_index));
            if (auto type_node = type_to_type_node(list[len(list) - 1])) result.push(type_node);
            break;
        }
        ctx->approximate_length += 2;
        if (auto type_node = type_to_type_node(t)) {
            result.push(type_node);
            if (seen_names && is_identifier_type_reference(type_node))
                seen_names->add(type_node->as_type_reference_node()->type_name->text(),
                                SeenName{.t = t, .i = len(result) - 1});
        }
    }
    if (seen_names) {
        Func<void()> restore_flags = save_restore_flags();
        ctx->flags |= Nodebuilder::FlagsUseFullyQualifiedType;
        seen_names->values()([&](Slice<SeenName> types) -> bool {
            if (!every(types, [&](SeenName seen) { return types_are_same_reference(types[0].t, seen.t); }))
                for (auto seen : types) result[seen.i] = type_to_type_node(seen.t);
            return true;
        });
        restore_flags();
    }
    return f->new_node_list(result);
}

Node* serialize_type_name(Node* node, bool is_type_of, NodeList* type_arguments) {
    SymbolFlags meaning = is_type_of ? SymbolFlagsValue : SymbolFlagsType;
    auto symbol = ch->resolve_entity_name(node, meaning, true, false, node);
    if (!symbol) return nullptr;
    auto resolved_symbol = symbol->flags() & SymbolFlagsAlias ? ch->resolve_alias(symbol) : symbol;
    if (ch->is_symbol_accessible(symbol, ctx->enclosing_declaration, meaning, false).accessibility
        != Printer::SymbolAccessibilityAccessible)
        return nullptr;
    return symbol_to_type_node(resolved_symbol, meaning, type_arguments);
}

bool type_node_is_equivalent_to_type(Node* annotated_declaration, Type* t, Type* type_from_type_node) {
    if (type_from_type_node == t) return true;
    return annotated_declaration && is_optional_declaration(annotated_declaration)
        && ch->get_type_with_facts(t, TypeFactsNEUndefined) == type_from_type_node;
}

bool can_reuse_existing_js_type_node(Node* existing, Type* t) {
    return !ch->get_intended_type_from_jsdoc_type_reference(existing)
        && existing_type_node_is_not_reference_or_is_reference_with_compatible_type_argument_count(existing, t);
}

Symbol* try_get_resolved_symbol_from_type_node(Node* node) {
    if (!node || !node->parent) return nullptr;
    ch->get_type_from_type_node(node);
    auto links = ch->symbol_node_links.try_get(node);
    return links ? +links->resolved_symbol : nullptr;
}

bool existing_type_node_is_not_reference_or_is_reference_with_compatible_type_argument_count(Node* existing, Type* t) {
    if (!(t->object_flags_ & ObjectFlagsReference) || !is_type_reference_node(existing)) return true;
    auto symbol = try_get_resolved_symbol_from_type_node(existing);
    if (!symbol) return true;
    auto existing_target = ch->get_declared_type_of_symbol(symbol);
    if (!existing_target || existing_target != t->as_type_reference()->target_) return true;
    return len(existing->type_arguments())
        >= ch->get_min_type_argument_count(t->as_type_reference()->target_->as_interface_type()->type_parameters());
}

Node* try_reuse_existing_non_parameter_type_node(Node* existing, Type* t, Node* host, Type* annotation_type) {
    if (!host) host = ctx->enclosing_declaration;
    if (!annotation_type) annotation_type = get_type_from_type_node(existing, true);
    if (annotation_type && type_node_is_equivalent_to_type(host, t, annotation_type)
        && can_reuse_existing_js_type_node(existing, t))
        return try_reuse_existing_node_helper(existing);
    return nullptr;
}

Type* get_resolved_type_without_abstract_construct_signatures(StructuredType* t) {
    if (len(t->construct_signatures()) == 0) return t->as_type();
    if (t->extra->object_type_without_abstract_construct_signatures)
        return t->extra->object_type_without_abstract_construct_signatures;
    auto construct_signatures = Core::filter(t->construct_signatures(), [&](Signature* signature) {
        return (signature->flags & SignatureFlagsAbstract) == SignatureFlags(0);
    });
    if (len(construct_signatures) == len(t->construct_signatures())) {
        t->extra->object_type_without_abstract_construct_signatures = t->as_type();
        return t->as_type();
    }
    Symbol* symbol_of_type = t->symbol_;
    SymbolMap* members = t->get_members();
    auto type_copy = ch->new_anonymous_type(
        symbol_of_type, members, t->call_signatures(),
        len(construct_signatures) > 0 ? construct_signatures : slice_of<Signature*>(), t->get_index_infos());
    t->extra->object_type_without_abstract_construct_signatures = type_copy;
    type_copy->as_structured_type()->ensure_extra()->object_type_without_abstract_construct_signatures = type_copy;
    return type_copy;
}

Node* create_entity_name_from_symbol_chain(Slice<Symbol*> chain, int index) {
    auto symbol = chain[index];
    if (index == 0) ctx->flags |= Nodebuilder::FlagsInInitialEntityName;
    auto symbol_name = get_name_of_symbol_as_written(symbol);
    if (index == 0) ctx->flags ^= Nodebuilder::FlagsInInitialEntityName;
    auto identifier = f->new_identifier(symbol_name);
    if (index > 0) return f->make<QualifiedName>(create_entity_name_from_symbol_chain(chain, index - 1), identifier);
    return identifier;
}

Node* symbol_to_entity_name_node(Symbol* symbol) {
    auto identifier = f->new_identifier(symbol->name());
    if (symbol->parent()) return f->make<QualifiedName>(symbol_to_entity_name_node(symbol->parent()), identifier);
    return identifier;
}

Node* symbol_to_type_node(Symbol* symbol, SymbolFlags mask, NodeList* type_arguments) {
    auto chain = lookup_symbol_chain(
        symbol, mask, ((ctx->flags & Nodebuilder::FlagsUseAliasDefinedOutsideCurrentScope) == Nodebuilder::Flags(0)));
    if (len(chain) == 0) return nullptr;
    auto is_type_of = mask == SymbolFlagsValue;
    if (Core::some(chain[0]->declarations(), has_non_global_augmentation_external_module_symbol)) {
        Node* non_root_parts{};
        if (len(chain) > 1) non_root_parts = create_access_from_symbol_chain(chain, len(chain) - 1, 1, type_arguments);
        auto type_parameter_nodes = type_arguments;
        if (!type_parameter_nodes) type_parameter_nodes = lookup_type_parameter_nodes(chain, 0);
        auto context_file = get_source_file_of_node(e->most_original(ctx->enclosing_declaration));
        auto target_file = get_source_file_of_module(chain[0]);
        ModuleSpecifierResult specifier_result{};
        ModuleKind import_mode_override{};
        auto resolution_kind = ch->compiler_options->get_module_resolution_kind();
        auto has_import_modes =
            resolution_kind == ModuleResolutionKindNode16 || resolution_kind == ModuleResolutionKindNodeNext;
        if (has_import_modes) {
            if (target_file && context_file
                && ch->program->get_emit_module_format_of_file(target_file) == ModuleKindESNext
                && ch->program->get_emit_module_format_of_file(target_file)
                    != ch->program->get_emit_module_format_of_file(context_file)) {
                specifier_result = get_specifier_for_module_symbol(chain[0], ModuleKindESNext);
                import_mode_override = ModuleKindESNext;
            }
        }
        if (len(specifier_result.specifier) == 0)
            specifier_result = get_specifier_for_module_symbol(chain[0], ResolutionModeNone);
        if (!(ctx->flags & Nodebuilder::FlagsAllowNodeModulesRelativePaths)
            && Strings::contains(specifier_result.specifier.as_string(), "/node_modules/")) {
            auto old_specifier_result = specifier_result;
            if (has_import_modes) {
                ModuleKind swapped_mode = ModuleKindESNext;
                if (ch->program->get_emit_module_format_of_file(context_file) == ModuleKindESNext)
                    swapped_mode = ModuleKindCommonJS;
                specifier_result = get_specifier_for_module_symbol(chain[0], swapped_mode);
                if (Strings::contains(specifier_result.specifier.as_string(), "/node_modules/"))
                    specifier_result = old_specifier_result;
                else import_mode_override = swapped_mode;
            }
            if (import_mode_override == ResolutionModeNone) {
                ctx->encountered_error = true;
                ctx->tracker->report(Nodebuilder::ProblemUnsafeImport, old_specifier_result.specifier.as_string(),
                                     symbol->name());
            }
        }
        auto attributes = create_import_attributes_for_module_specifier(specifier_result, import_mode_override);
        auto lit = f->make<LiteralTypeNode>(new_string_literal(specifier_result.specifier.as_string()));
        ctx->approximate_length += len(specifier_result.specifier) + 10;
        if (!non_root_parts || is_entity_name(non_root_parts))
            return f->make<ImportTypeNode>(is_type_of, lit, attributes, non_root_parts, type_parameter_nodes);
        auto rebuild = [&](this auto& rebuild, Node* node) -> Node* {
            auto indexed_access = node->as_indexed_access_type_node();
            Node* object_type{};
            if (is_indexed_access_type_node(indexed_access->object_type)) {
                object_type = rebuild(indexed_access->object_type);
            } else if (is_parenthesized_type_node(indexed_access->object_type)) {
                auto qualifier = indexed_access->object_type->type()->as_type_query_node()->expr_name;
                object_type = f->template make<ImportTypeNode>(true, lit, attributes, qualifier, type_parameter_nodes);
            } else {
                auto qualifier = indexed_access->object_type->as_type_reference_node()->type_name;
                object_type =
                    f->template make<ImportTypeNode>(is_type_of, lit, attributes, qualifier, type_parameter_nodes);
            }
            return f->template make<IndexedAccessTypeNode>(object_type, indexed_access->index_type);
        };
        return rebuild(non_root_parts);
    }
    auto entity_name = create_access_from_symbol_chain(chain, len(chain) - 1, 0, type_arguments);
    if (is_indexed_access_type_node(entity_name)) return entity_name;
    Debug::assert(is_entity_name(entity_name));
    if (is_type_of) return f->template make<TypeQueryNode>(entity_name, type_arguments);
    return f->make<TypeReferenceNode>(entity_name, type_arguments);
}

Node* create_access_from_symbol_chain(Slice<Symbol*> chain, int index, int stopper, NodeList* override_type_arguments) {
    auto type_parameter_nodes = override_type_arguments;
    if (index != (len(chain) - 1)) type_parameter_nodes = lookup_type_parameter_nodes(chain, index);
    auto symbol = chain[index];
    Symbol* parent = index > 0 ? chain[index - 1] : nullptr;
    Str symbol_name{};
    if (index == 0) {
        ctx->flags |= Nodebuilder::FlagsInInitialEntityName;
        symbol_name = get_name_of_symbol_as_written(symbol);
        ctx->approximate_length += len(symbol_name) + 1;
        ctx->flags ^= Nodebuilder::FlagsInInitialEntityName;
    } else if (parent) {
        if (auto exports = ch->get_exports_of_symbol(parent)) {
            auto [res, ok] = exports->lookup(symbol->name());
            if (symbol->name() != internal_symbol_name_export_equals && !is_late_bound_name(symbol->name()) && ok && res
                && ch->get_symbol_if_same_reference(res, symbol)) {
                symbol_name = symbol->name();
            } else {
                Symbol* first{};
                for (auto [name, ex] : SymbolMap::all(exports)) {
                    if (ch->get_symbol_if_same_reference(ex, symbol) && !is_late_bound_name(name)
                        && name != internal_symbol_name_export_equals
                        && (!first || ch->compare_symbols(ex, first) <= 0)) {
                        first = ex;
                        symbol_name = name;
                    }
                }
            }
        }
    }
    auto export_name = symbol_name;
    if (len(symbol_name) == 0) {
        auto name = first_non_nil<Node*, Node*>(symbol->declarations(), get_name_of_declaration);
        if (name && is_computed_property_name(name) && is_entity_name(name->expression())) {
            auto lhs = create_access_from_symbol_chain(chain, index - 1, stopper, override_type_arguments);
            if (is_entity_name(lhs)) {
                Node* object_type = f->make<ParenthesizedTypeNode>(f->make<TypeQueryNode>(lhs, nullptr));
                Node* type_of_object = f->make<TypeQueryNode>(name->expression(), nullptr);
                return f->make<IndexedAccessTypeNode>(object_type, type_of_object);
            }
            return lhs;
        }
        symbol_name = get_name_of_symbol_as_written(symbol);
        export_name = symbol->name();
    }
    ctx->approximate_length += len(symbol_name) + 1;
    auto members = parent && !(ctx->flags & Nodebuilder::FlagsForbidIndexedAccessSymbolReferences)
        ? ch->get_members_of_symbol(parent)
        : nullptr;
    if (auto member = members ? members->get(symbol->name()) : nullptr;
        member && ch->get_symbol_if_same_reference(member, symbol)) {
        auto lhs = create_access_from_symbol_chain(chain, index - 1, stopper, override_type_arguments);
        if (is_indexed_access_type_node(lhs))
            return f->make<IndexedAccessTypeNode>(lhs, f->make<LiteralTypeNode>(new_string_literal(symbol_name)));
        Node* type_of_object = f->make<TypeReferenceNode>(lhs, reference_type_arguments(lhs, type_parameter_nodes));
        Node* index_type = f->make<LiteralTypeNode>(new_string_literal(symbol_name));
        return f->make<IndexedAccessTypeNode>(type_of_object, index_type);
    }
    if (index > stopper && !Scanner::is_identifier_text(export_name, LanguageVariantStandard)) {
        auto lhs = create_access_from_symbol_chain(chain, index - 1, stopper, override_type_arguments);
        if (!is_indexed_access_type_node(lhs))
            lhs = f->make<ParenthesizedTypeNode>(f->make<TypeQueryNode>(lhs, nullptr));
        return f->make<IndexedAccessTypeNode>(lhs, f->make<LiteralTypeNode>(new_string_literal(export_name)));
    }
    auto identifier = f->new_identifier(symbol_name);
    if (index > stopper) {
        auto lhs = create_access_from_symbol_chain(chain, index - 1, stopper, override_type_arguments);
        if (is_indexed_access_type_node(lhs))
            return f->make<IndexedAccessTypeNode>(lhs, f->make<LiteralTypeNode>(new_string_literal(export_name)));
        return f->make<QualifiedName>(lhs, identifier);
    }
    return identifier;
}

Node* symbol_to_expression(Symbol* symbol, SymbolFlags mask) {
    ctx->tracker->track_symbol(symbol, ctx->enclosing_declaration, mask);
    return symbol_to_expression_worker(symbol, mask);
}

Node* symbol_to_expression_worker(Symbol* symbol, SymbolFlags mask) {
    auto chain = lookup_symbol_chain_worker(symbol, mask, false);
    return create_expression_from_symbol_chain(chain, len(chain) - 1);
}

Node* create_expression_from_symbol_chain(Slice<Symbol*> chain, int index) {
    auto type_parameter_nodes = lookup_expression_chain_type_argument_nodes(chain, index);
    auto symbol = chain[index];
    if (index == 0) ctx->flags |= Nodebuilder::FlagsInInitialEntityName;
    auto symbol_name = get_name_of_symbol_as_written(symbol);
    if (index == 0) ctx->flags ^= Nodebuilder::FlagsInInitialEntityName;
    if (starts_with_single_or_double_quote(symbol_name)
        && Core::some(symbol->declarations(), has_non_global_augmentation_external_module_symbol)) {
        auto specifier_result = get_specifier_for_module_symbol(symbol, ResolutionModeNone);
        ctx->approximate_length += 2 + len(specifier_result.specifier);
        return new_string_literal(specifier_result.specifier.as_string());
    }
    if (index == 0 || can_use_property_access(symbol_name)) {
        auto identifier = f->new_identifier(symbol_name);
        ctx->approximate_length += 1 + len(symbol_name);
        set_display_type_arguments_if_any(identifier, type_parameter_nodes);
        if (index > 0) {
            return f->make<PropertyAccessExpression>(create_expression_from_symbol_chain(chain, index - 1), nullptr,
                                                     identifier);
        }
        return identifier;
    }
    if (starts_with_square_bracket(symbol_name)) symbol_name = symbol_name.sub(1, len(symbol_name) - 1);
    Node* expression{};
    if (starts_with_single_or_double_quote(symbol_name) && !(symbol->flags() & SymbolFlagsEnumMember)) {
        auto literal_text = StringUtil::unquote_string(symbol_name);
        ctx->approximate_length += len(literal_text) + 2;
        expression = new_string_literal_ex(literal_text, symbol_name[0] == '\'');
    } else if (JsNum::is_numeric_literal_name(symbol_name)) {
        ctx->approximate_length += len(symbol_name);
        expression = f->new_numeric_literal(symbol_name, TokenFlagsNone);
    }
    if (!expression) {
        ctx->approximate_length += len(symbol_name);
        expression = f->new_identifier(symbol_name);
        set_display_type_arguments_if_any(expression, type_parameter_nodes);
    }
    ctx->approximate_length += 2;
    return f->make<ElementAccessExpression>(create_expression_from_symbol_chain(chain, index - 1), nullptr, expression);
}

Str get_name_of_symbol_from_name_type(Symbol* symbol) {
    auto links = ch->value_symbol_links.try_get(symbol);
    if (auto name_type = links ? links->get_name_type() : nullptr) {
        if (name_type->flags_ & TypeFlagsStringOrNumberLiteral) {
            Str name = Evaluator::any_to_string(name_type->as_literal_type()->value);
            if (!Scanner::is_identifier_text(name, LanguageVariantStandard) && !JsNum::is_numeric_literal_name(name))
                return ch->value_to_string(name_type->as_literal_type()->value);
            if (JsNum::is_numeric_literal_name(name) && Strings::has_prefix(name, "-"))
                return Fmt::sprintf("[%s]", Args(name));
            return name;
        }
        if (name_type->flags_ & TypeFlagsUniqueESSymbol)
            return Fmt::sprintf("[%s]",
                                Args(get_name_of_symbol_as_written(name_type->as_unique_es_symbol_type()->symbol_)));
    }
    return "";
}

Str get_name_of_symbol_as_written(Symbol* symbol) {
    auto [result, ok] = ctx->remapped_symbol_references.find(get_symbol_id(symbol));
    if (ok) symbol = result;
    if (symbol->name() == internal_symbol_name_default
        && !(ctx->flags & Nodebuilder::FlagsUseAliasDefinedOutsideCurrentScope)
        && (!(ctx->flags & Nodebuilder::FlagsInInitialEntityName) || len(symbol->declarations()) == 0
            || ctx->enclosing_declaration
                && find_ancestor(symbol->declarations()[0], is_default_binding_context)
                    != find_ancestor(ctx->enclosing_declaration, is_default_binding_context))) {
        return "default";
    }
    if (len(symbol->declarations()) > 0) {
        auto name = first_non_nil<Node*, Node*>(symbol->declarations(), get_name_of_declaration);
        if (name) {
            if (is_computed_property_name(name) && !(symbol->check_flags() & CheckFlagsLate)) {
                auto links = ch->value_symbol_links.try_get(symbol);
                if (links && links->get_name_type()
                    && (links->get_name_type()->flags_ & TypeFlagsStringOrNumberLiteral))
                    if (auto result = get_name_of_symbol_from_name_type(symbol); len(result) > 0) return result;
            }
            return Scanner::declaration_name_to_string(name);
        }
        auto declaration = symbol->declarations()[0];
        if (declaration->parent && declaration->parent->kind == KindVariableDeclaration)
            return Scanner::declaration_name_to_string(declaration->parent->as_variable_declaration()->name());
        if (is_class_expression(declaration) || is_function_expression(declaration) || is_arrow_function(declaration)) {
            if (!(ctx->flags & Nodebuilder::FlagsAllowAnonymousIdentifier)) ctx->encountered_error = true;
            return is_class_expression(declaration) ? Str("(Anonymous class)") : "(Anonymous function)";
        }
    }
    auto name = get_name_of_symbol_from_name_type(symbol);
    if (len(name) > 0) return name;
    return escape_internal_symbol_name(symbol->name());
}

Slice<Type*> get_type_parameters_of_class_or_interface(Symbol* symbol) {
    auto result = make_slice<Type*>(0);
    result.push_all(ch->get_outer_type_parameters_of_class_or_interface(symbol));
    result.push_all(ch->get_local_type_parameters_of_class_or_interface_or_type_alias(symbol));
    return result;
}

NodeList* lookup_type_parameter_nodes(Slice<Symbol*> chain, int index) {
    Debug::assert(chain != nullptr && 0 <= index && index < len(chain));
    auto symbol = chain[index];
    auto symbol_id = get_symbol_id(symbol);
    if (ctx->type_parameter_symbol_list.has(symbol_id)) return nullptr;
    ctx->type_parameter_symbol_list.add(symbol_id);
    if ((ctx->flags & Nodebuilder::FlagsWriteTypeParametersInQualifiedName) && index < (len(chain) - 1)) {
        if (auto type_argument_nodes = lookup_instantiated_type_argument_nodes(chain, index))
            return type_argument_nodes;
        auto type_parameter_nodes = type_parameters_to_type_parameter_declarations(symbol);
        if (len(type_parameter_nodes) > 0) return f->new_node_list(type_parameter_nodes);
    }
    return nullptr;
}

Slice<Symbol*> lookup_symbol_chain(Symbol* symbol, SymbolFlags meaning, bool yield_module_symbol) {
    ctx->tracker->track_symbol(symbol, ctx->enclosing_declaration, meaning);
    return lookup_symbol_chain_worker(symbol, meaning, yield_module_symbol);
}

Slice<Symbol*> lookup_symbol_chain_worker(Symbol* symbol, SymbolFlags meaning, bool yield_module_symbol) {
    Slice<Symbol*> chain{};
    auto is_type_parameter = (symbol->flags() & SymbolFlagsTypeParameter) != SymbolFlags(0);
    if (!is_type_parameter && (ctx->enclosing_declaration || (ctx->flags & Nodebuilder::FlagsUseFullyQualifiedType))
        && !(ctx->internal_flags & Nodebuilder::InternalFlagsDoNotIncludeSymbolChain)) {
        chain = get_symbol_chain(symbol, meaning, true, yield_module_symbol);
        Debug::assert(len(chain) > 0);
    } else {
        chain.push(symbol);
    }
    return chain;
}

Slice<Symbol*> get_symbol_chain(Symbol* symbol, SymbolFlags meaning, bool end_of_chain, bool yield_module_symbol) {
    auto accessible_symbol_chain = ch->get_accessible_symbol_chain(symbol, ctx->enclosing_declaration, meaning);
    auto qualifier_meaning = meaning;
    if (len(accessible_symbol_chain) > 1) qualifier_meaning = get_qualified_left_meaning(meaning);
    if (len(accessible_symbol_chain) == 0
        || ch->needs_qualification(accessible_symbol_chain[0], ctx->enclosing_declaration, qualifier_meaning)) {
        auto root = symbol;
        if (len(accessible_symbol_chain) > 0) root = accessible_symbol_chain[0];
        if (auto parents = ch->get_containers_of_symbol(root, ctx->enclosing_declaration, meaning); len(parents) > 0) {
            auto parent_specifiers =
                Core::map<Symbol*, SortedSymbolNamePair>(parents, [&](Symbol* symbol) -> SortedSymbolNamePair {
                    if (!Core::some(symbol->declarations(), has_non_global_augmentation_external_module_symbol))
                        return {symbol};
                    return {symbol, get_specifier_for_module_symbol(symbol, ResolutionModeNone).specifier.as_string()};
                });
            Slices::sort_stable_func(
                parent_specifiers,
                [this](SortedSymbolNamePair a0, SortedSymbolNamePair a1) -> int { return sort_by_best_name(a0, a1); });
            for (auto pair : parent_specifiers) {
                auto parent = pair.sym;
                auto parent_chain =
                    get_symbol_chain(parent, get_qualified_left_meaning(meaning), false, yield_module_symbol);
                if (len(parent_chain) > 0) {
                    if (parent->exports()) {
                        auto [exported, ok] = parent->exports()->lookup(internal_symbol_name_export_equals);
                        if (ok && ch->get_symbol_if_same_reference(exported, symbol)) {
                            accessible_symbol_chain = parent_chain;
                            break;
                        }
                    }
                    auto next_syms = accessible_symbol_chain;
                    if (len(next_syms) == 0) {
                        auto fallback = ch->get_alias_for_symbol_in_container(parent, symbol);
                        if (!fallback) fallback = symbol;
                        next_syms.push(fallback);
                    }
                    accessible_symbol_chain = concat(parent_chain, next_syms);
                    break;
                }
            }
        }
    }
    if (len(accessible_symbol_chain) > 0) return accessible_symbol_chain;
    if (end_of_chain || !(symbol->flags() & (SymbolFlagsTypeLiteral | SymbolFlagsObjectLiteral))) {
        if (!end_of_chain && !yield_module_symbol
            && Core::some(symbol->declarations(), has_non_global_augmentation_external_module_symbol))
            return nullptr;
        return slice_of<Symbol*>(symbol);
    }
    return nullptr;
}

int sort_by_best_name(SortedSymbolNamePair a, SortedSymbolNamePair b) {
    auto specifier_a = a.name;
    if (auto specifier_b = b.name; len(specifier_a) > 0 && len(specifier_b) > 0) {
        auto is_b_relative = path_is_relative(specifier_b);
        if (path_is_relative(specifier_a) == is_b_relative)
            return ModuleSpecifiers::count_path_components(specifier_a)
                - ModuleSpecifiers::count_path_components(specifier_b);
        return is_b_relative ? -1 : 1;
    }
    return ch->compare_symbols(a.sym, b.sym);
}

ModuleSpecifierResult get_specifier_for_module_symbol(Symbol* symbol, ModuleKind override_import_mode) {
    auto enclosing_declaration = e->most_original(ctx->enclosing_declaration);
    Node* original_module_specifier{};
    if (can_have_module_specifier(enclosing_declaration))
        original_module_specifier = try_get_module_specifier_from_declaration(enclosing_declaration);
    Type* original_import_attributes_type{};
    if (original_module_specifier)
        original_import_attributes_type =
            ch->get_import_attributes_type_for_module_specifier(original_module_specifier);
    auto file = get_declaration_of_kind(symbol, KindSourceFile);
    if (!file) {
        auto equivalent_symbol = first_non_nil<Node*, Symbol*>(symbol->declarations(), [&](Node* d) -> Symbol* {
            return ch->get_file_symbol_if_file_symbol_export_equals_container(d, symbol);
        });
        if (equivalent_symbol) file = get_declaration_of_kind(equivalent_symbol, KindSourceFile);
    }
    if (!file) {
        if (auto declaration = Core::find(symbol->declarations(), is_module_with_string_literal_name); declaration) {
            auto specifier = declaration->name()->text();
            if (original_import_attributes_type
                && module_specifier_resolves_to_symbol(specifier, original_import_attributes_type, symbol))
                return ModuleSpecifierResult{.specifier = specifier,
                                             .import_attributes_type = original_import_attributes_type};
            return ModuleSpecifierResult{.specifier = specifier,
                                         .import_attributes_type = ch->get_type_of_module_import_attributes(symbol)};
        }
        if (auto [specifier, ok] = try_get_ambient_module_name_from_symbol_name(symbol->name()); ok)
            return ModuleSpecifierResult{.specifier = specifier};
    }
    if (!ctx->enclosing_file) {
        if (auto [specifier, ok] = try_get_ambient_module_name_from_symbol_name(symbol->name()); ok)
            return ModuleSpecifierResult{.specifier = specifier};
        return ModuleSpecifierResult{.specifier = get_source_file_of_module(symbol)->file_name().as_module_specifier()};
    }
    auto context_file = ctx->enclosing_file;
    auto resolution_mode = override_import_mode;
    if (resolution_mode == ResolutionModeNone && original_module_specifier)
        resolution_mode = ch->program->get_mode_for_usage_location(context_file, original_module_specifier);
    else if (resolution_mode == ResolutionModeNone && context_file)
        resolution_mode = ch->program->get_default_resolution_mode_for_file(context_file);
    auto cache_key = Module::ModeAwareCacheKey{.name = Str(context_file->path_key()), .mode = resolution_mode};
    auto links = symbol_links.get(symbol);
    if (links->specifier_cache == nullptr)
        links->specifier_cache = make_map<Module::ModeAwareCacheKey, ModuleSpecifierResult>();
    auto [result, ok] = links->specifier_cache.find(cache_key);
    if (ok) return module_specifier_result_for_symbol(result, original_import_attributes_type, symbol);
    auto module_specifiers_result =
        ModuleSpecifiers::get_module_specifiers(symbol, ch, ch->compiler_options, context_file, ctx->host,
                                                resolution_mode == ResolutionModeESM, override_import_mode);
    Debug::assert(len(module_specifiers_result.specifiers) > 0);
    result = ModuleSpecifierResult{.specifier = module_specifiers_result.specifiers[0]};
    if (module_specifiers_result.ambient_module_symbol)
        result.import_attributes_type =
            ch->get_type_of_module_import_attributes(module_specifiers_result.ambient_module_symbol);
    links->specifier_cache.set(cache_key, result);
    return module_specifier_result_for_symbol(result, original_import_attributes_type, symbol);
}

ModuleSpecifierResult module_specifier_result_for_symbol(ModuleSpecifierResult result, Type* import_attributes_type,
                                                         Symbol* symbol) {
    if (import_attributes_type && module_specifier_resolves_to_symbol(result.specifier, import_attributes_type, symbol))
        result.import_attributes_type = import_attributes_type;
    return result;
}

bool module_specifier_resolves_to_symbol(ModuleSpecifier specifier, Type* import_attributes_type, Symbol* symbol) {
    auto location = ctx->enclosing_declaration;
    if (!location && ctx->enclosing_file) location = ctx->enclosing_file->as_node();
    if (!location) return false;
    auto resolved =
        ch->resolve_external_module(location, specifier.as_string(), nullptr, nullptr, false, import_attributes_type);
    return resolved && ch->get_merged_symbol(resolved) == ch->get_merged_symbol(symbol);
}

Node* create_import_attributes_for_module_specifier(ModuleSpecifierResult result, ModuleKind import_mode_override) {
    auto is_empty_attributes_type =
        !result.import_attributes_type || ch->is_empty_object_type(result.import_attributes_type);
    if (is_empty_attributes_type && import_mode_override == ResolutionModeNone) return nullptr;
    Slice<Symbol*> properties{};
    if (!is_empty_attributes_type)
        properties = Slices::clone(ch->get_properties_of_type(result.import_attributes_type));
    Slices::sort_func(properties, [&](Symbol* a, Symbol* b) -> int { return Strings::compare(a->name(), b->name()); });
    auto attributes = make_slice<Node*>(0, len(properties) + 1);
    Str resolution_mode = "";
    if (import_mode_override != ResolutionModeNone) {
        resolution_mode = import_mode_override == ResolutionModeESM ? Str("import") : "require";
        Node* attribute_name = new_string_literal("resolution-mode");
        Node* attribute_value = new_string_literal(resolution_mode);
        attributes.push(f->make<ImportAttribute>(attribute_name, attribute_value));
        ctx->approximate_length += 15 + len(resolution_mode) + 6;
    }
    for (auto property : properties) {
        auto name = property->name();
        auto property_type = ch->get_type_of_symbol(property);
        if (!(property_type->flags_ & TypeFlagsStringLiteral)) continue;
        auto value = get_string_literal_value(property_type);
        Node* name_node{};
        if (Scanner::is_identifier_text(name, LanguageVariantStandard)) {
            name_node = f->new_identifier(name);
        } else {
            name_node = new_string_literal(name);
            ctx->approximate_length += 2;
        }
        attributes.push(f->make<ImportAttribute>(name_node, new_string_literal(value)));
        ctx->approximate_length += len(name) + len(value) + 4;
    }
    if (len(attributes) == 0) return nullptr;
    ctx->approximate_length += 16 + 2 * (len(attributes) - 1);
    return f->make<ImportAttributes>(KindWithKeyword, f->new_node_list(attributes), false);
}

Node* type_parameter_to_declaration_with_constraint(Type* type_parameter, Node* constraint_node) {
    Func<void()> restore_flags = save_restore_flags();
    ctx->flags &= ~Nodebuilder::FlagsWriteTypeParametersInQualifiedName;
    auto modifiers =
        create_modifiers_from_modifier_flags(ch->get_type_parameter_modifiers(type_parameter),
                                             own([=](Ast::Kind a0) mutable -> Node* { return f->new_token(a0); }));
    ModifierList* modifiers_list = len(modifiers) > 0 ? f->new_modifier_list(modifiers) : nullptr;
    auto name = type_parameter_to_name(type_parameter);
    auto default_parameter = ch->get_default_from_type_parameter(type_parameter);
    Node* default_parameter_declaration_node = default_parameter ? type_to_type_node(default_parameter) : nullptr;
    restore_flags();
    return f->make<TypeParameterDeclaration>(modifiers_list, name->as_node(), constraint_node, nullptr,
                                             default_parameter_declaration_node);
}

Node* set_text_range(Node* node, Node* location) {
    if (!node) return node;
    if (!node_is_synthesized(node) || !(node->flags & NodeFlagsSynthesized) || !ctx->enclosing_file
        || ctx->enclosing_file != get_source_file_of_node(e->most_original(node))) {
        node = node->clone(f);
        node->loc = new_text_range(-1, -1);
    }
    if (node == location || !location) return node;
    auto original = e->original(node);
    while (original && original != location) original = e->original(original);
    if (!original) e->set_original(node, location, true);
    auto is_in_file = ctx->enclosing_file && ctx->enclosing_file == get_source_file_of_node(e->most_original(location));
    node->loc = is_in_file ? location->loc : new_text_range(-1, -1);
    return node;
}

bool type_parameter_shadows_other_type_parameter_in_scope(Str name, Type* type_parameter) {
    auto result = ch->resolve_name(ctx->enclosing_declaration, name, SymbolFlagsType, nullptr, false, false);
    return result && (result->flags() & SymbolFlagsTypeParameter) && result != type_parameter->symbol_;
}

Identifier* type_parameter_to_name(Type* type_parameter) {
    if (ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams) {
        if (auto [cached, ok] = ctx->type_parameter_names.get(type_parameter->id); ok) return cached;
    }
    auto chain = lookup_symbol_chain(type_parameter->symbol_, SymbolFlagsType, false);
    if (len(chain) != 1 && (ctx->flags & Nodebuilder::FlagsAllowQualifiedNameInPlaceOfIdentifier))
        ctx->encountered_error = true;
    auto result = create_entity_name_from_symbol_chain(chain, len(chain) - 1);
    if (!is_identifier(result)) return f->new_identifier("(Missing type parameter)")->as_identifier();
    if (type_parameter->symbol_ && len(type_parameter->symbol_->declarations()) > 0) {
        auto decl = type_parameter->symbol_->declarations()[0];
        if (decl && is_type_parameter_declaration(decl)) result = set_text_range(result, decl->name());
    }
    if (ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams) {
        auto raw_text = result->text();
        auto [i, _1] = ctx->type_parameter_names_by_text_next_name_count.get(raw_text);
        auto text = raw_text;
        while (ctx->type_parameter_names_by_text.has(text)
               || type_parameter_shadows_other_type_parameter_in_scope(text, type_parameter))
            text = Fmt::sprintf("%s_%d", Args(raw_text, ++i));
        if (text != raw_text) result = f->new_identifier(text);
        ctx->type_parameter_names_by_text_next_name_count.set(raw_text, i);
        ctx->type_parameter_names.set(type_parameter->id, result->as_identifier());
        ctx->type_parameter_names_by_text.add(text);
    }
    return result->as_identifier();
}

bool is_mapped_type_homomorphic(Type* mapped) { return ch->get_homomorphic_type_variable(mapped) != nullptr; }

bool is_homomorphic_mapped_type_with_non_homomorphic_instantiation(MappedType* mapped) {
    return mapped->target_ && !is_mapped_type_homomorphic(mapped->as_type())
        && is_mapped_type_homomorphic(mapped->target_);
}

Node* create_mapped_type_node_from_type(Type* t) {
    Debug::assert(t->flags() & TypeFlagsObject);
    auto mapped = t->as_mapped_type();
    Node* readonly_token{};
    if (mapped->declaration->readonly_token) readonly_token = f->new_token(mapped->declaration->readonly_token->kind);
    Node* question_token{};
    if (mapped->declaration->question_token) question_token = f->new_token(mapped->declaration->question_token->kind);
    Node* appropriate_constraint_type_node{};
    Node* new_type_variable{};
    auto template_type = ch->get_template_type_from_mapped_type(t);
    auto type_parameter = ch->get_type_parameter_from_mapped_type(t);
    auto needs_modifier_preserving_wrapper = !ch->is_mapped_type_with_keyof_constraint_declaration(t)
        && !(ch->get_modifiers_type_from_mapped_type(t)->flags_ & TypeFlagsUnknown)
        && (ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams)
        && !((ch->get_constraint_type_from_mapped_type(t)->flags_ & TypeFlagsTypeParameter)
             && (ch->get_constraint_of_type_parameter(ch->get_constraint_type_from_mapped_type(t))->flags_
                 & TypeFlagsIndex));
    if (ch->is_mapped_type_with_keyof_constraint_declaration(t)) {
        if ((ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams)
            && is_homomorphic_mapped_type_with_non_homomorphic_instantiation(mapped)) {
            auto new_constraint_param = ch->new_type_parameter(ch->new_symbol(SymbolFlagsTypeParameter, "T"));
            auto name = type_parameter_to_name(new_constraint_param);
            auto target = t->target();
            new_type_variable = f->make<TypeReferenceNode>(name->as_node(), nullptr);
            Type* target_template = ch->get_template_type_from_mapped_type(target);
            TypeMapper* to_original_types =
                new_type_mapper(slice_of<Type*>(ch->get_type_parameter_from_mapped_type(target),
                                                ch->get_modifiers_type_from_mapped_type(target)),
                                slice_of<Type*>(type_parameter, new_constraint_param));
            template_type = ch->instantiate_type(target_template, to_original_types);
        }
        auto index_target = new_type_variable;
        if (!index_target) index_target = type_to_type_node(ch->get_modifiers_type_from_mapped_type(t));
        appropriate_constraint_type_node = f->make<TypeOperatorNode>(KindKeyOfKeyword, index_target);
    } else if (needs_modifier_preserving_wrapper) {
        auto new_param = ch->new_type_parameter(ch->new_symbol(SymbolFlagsTypeParameter, "T"));
        auto name = type_parameter_to_name(new_param);
        new_type_variable = f->make<TypeReferenceNode>(name->as_node(), nullptr);
        appropriate_constraint_type_node = new_type_variable;
    } else {
        appropriate_constraint_type_node = type_to_type_node(ch->get_constraint_type_from_mapped_type(t));
    }
    Func<void()> cleanup =
        enter_new_scope(mapped->declaration->as_node(), nullptr,
                        slice_of<Type*>(ch->get_type_parameter_from_mapped_type(t)), nullptr, nullptr);
    auto type_parameter_declaration_node =
        type_parameter_to_declaration_with_constraint(type_parameter, appropriate_constraint_type_node);
    Node* name_type_node =
        mapped->declaration->name_type ? type_to_type_node(ch->get_name_type_from_mapped_type(t)) : nullptr;
    auto template_type_node = type_to_type_node(ch->remove_missing_type(
        template_type, (get_mapped_type_modifiers(t) & MappedTypeModifiersIncludeOptional) != MappedTypeModifiers(0)));
    cleanup();
    auto result = f->make<MappedTypeNode>(readonly_token, type_parameter_declaration_node, name_type_node,
                                          question_token, template_type_node, nullptr);
    ctx->approximate_length += 10;
    if ((ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams)
        && is_homomorphic_mapped_type_with_non_homomorphic_instantiation(mapped)) {
        auto raw_constraint_type_from_declaration = get_type_from_type_node(
            mapped->declaration->type_parameter->as_type_parameter_declaration()->constraint->type(), false);
        if (raw_constraint_type_from_declaration)
            raw_constraint_type_from_declaration =
                ch->get_constraint_of_type_parameter(raw_constraint_type_from_declaration);
        if (!raw_constraint_type_from_declaration) raw_constraint_type_from_declaration = ch->unknown_type;
        auto original_constraint = ch->instantiate_type(raw_constraint_type_from_declaration, mapped->mapper_);
        Node* original_constraint_node{};
        if (!(original_constraint->flags_ & TypeFlagsUnknown))
            original_constraint_node = type_to_type_node(original_constraint);
        Node* check_type = type_to_type_node(ch->get_modifiers_type_from_mapped_type(t));
        Node* extends_type = f->make<InferTypeNode>(
            f->make<TypeParameterDeclaration>(nullptr, new_type_variable->as_type_reference_node()->type_name->clone(f),
                                              original_constraint_node, nullptr, nullptr));
        Node* never_keyword = f->new_token(KindNeverKeyword);
        return f->make<ConditionalTypeNode>(check_type, extends_type, result, never_keyword);
    } else if (needs_modifier_preserving_wrapper) {
        Node* constraint_node = type_to_type_node(ch->get_constraint_type_from_mapped_type(t));
        Node* inferred_name = new_type_variable->as_type_reference_node()->type_name->clone(f);
        Node* inferred_constraint =
            f->make<TypeOperatorNode>(KindKeyOfKeyword, type_to_type_node(ch->get_modifiers_type_from_mapped_type(t)));
        Node* extends_node = f->make<InferTypeNode>(
            f->make<TypeParameterDeclaration>(nullptr, inferred_name, inferred_constraint, nullptr, nullptr));
        return f->make<ConditionalTypeNode>(constraint_node, extends_node, result, f->new_token(KindNeverKeyword));
    }
    return result;
}

Node* type_predicate_to_type_predicate_node(TypePredicate* predicate) {
    Node* asserts_modifier{};
    if (predicate->kind == TypePredicateKindAssertsIdentifier || predicate->kind == TypePredicateKindAssertsThis)
        asserts_modifier = f->new_token(KindAssertsKeyword);
    Node* parameter_name{};
    if (predicate->kind == TypePredicateKindIdentifier || predicate->kind == TypePredicateKindAssertsIdentifier)
        parameter_name = f->new_identifier(predicate->parameter_name);
    else parameter_name = f->make<ThisTypeNode>();
    Node* type_node = predicate->t ? type_to_type_node(predicate->t) : nullptr;
    return f->make<TypePredicateNode>(asserts_modifier, parameter_name, type_node);
}

Node* type_to_type_node_helper_with_possible_reusable_type_node(Type* t, Node* type_node) {
    if (!t) return f->new_token(KindAnyKeyword);
    if (type_node && get_type_from_type_node(type_node, false) == t)
        if (auto reused = try_reuse_existing_node_helper(type_node)) return reused;
    return type_to_type_node(t);
}

Node* type_parameter_to_declaration(Type* parameter) {
    auto constraint = ch->get_constraint_of_type_parameter(parameter);
    Node* constraint_node{};
    if (constraint)
        constraint_node = type_to_type_node_helper_with_possible_reusable_type_node(
            constraint, ch->get_constraint_declaration(parameter));
    return type_parameter_to_declaration_with_constraint(parameter, constraint_node);
}

Slice<Node*> type_parameters_to_type_parameter_declarations(Symbol* symbol) {
    auto target_symbol = ch->get_target_symbol(symbol);
    Slice<Type*> params{};
    if (target_symbol->flags() & (SymbolFlagsClass | SymbolFlagsInterface | SymbolFlagsTypeAlias))
        params = ch->get_local_type_parameters_of_class_or_interface_or_type_alias(symbol);
    else if (target_symbol->flags() & SymbolFlagsFunction)
        params = ch->get_type_parameters_from_declaration(symbol->value_declaration());
    return Core::map<Type*, Node*>(params, [&](Type* param) { return type_parameter_to_declaration(param); });
}

Node* symbol_to_parameter_declaration(Symbol* parameter_symbol) {
    auto parameter_declaration = get_effective_parameter_declaration(parameter_symbol);
    auto parameter_type = ch->get_type_of_symbol(parameter_symbol);
    auto parameter_type_node =
        serialize_type_for_declaration(parameter_declaration, parameter_type, parameter_symbol, true);
    auto is_rest = parameter_declaration && is_rest_parameter(parameter_declaration)
        || (parameter_symbol->check_flags() & CheckFlagsRestParameter);
    Node* dot_dot_dot_token = is_rest ? f->new_token(KindDotDotDotToken) : nullptr;
    auto name = parameter_to_parameter_declaration_name(parameter_symbol, parameter_declaration);
    auto is_optional = parameter_declaration && ch->is_optional_parameter(parameter_declaration)
        || (parameter_symbol->check_flags() & CheckFlagsOptionalParameter);
    Node* question_token = is_optional ? f->new_token(KindQuestionToken) : nullptr;
    auto parameter_node =
        f->make<ParameterDeclaration>(nullptr, dot_dot_dot_token, name, question_token, parameter_type_node, nullptr);
    ctx->approximate_length += len(parameter_symbol->name()) + 3;
    return parameter_node;
}

Node* parameter_to_parameter_declaration_name(Symbol* parameter_symbol, Node* parameter_declaration) {
    if (!parameter_declaration || !parameter_declaration->name()) return f->new_identifier(parameter_symbol->name());
    auto name = parameter_declaration->name();
    switch (name->kind) {
        case KindIdentifier: return f->deep_clone_node(name);
        case KindQualifiedName: return f->deep_clone_node(name->as_qualified_name()->right);
        default: return clone_binding_name(name);
    }
}

Node* clone_binding_name(Node* node) {
    if (is_computed_property_name(node) && ch->is_late_bindable_name(node))
        track_computed_name(node->expression(), ctx->enclosing_declaration);
    auto visited = clone_binding_name_visitor->visit_each_child(node);
    if (is_binding_element(visited)) {
        auto binding_element = visited->as_binding_element();
        visited = f->update<BindingElement>(binding_element, binding_element->dot_dot_dot_token,
                                            binding_element->property_name, binding_element->name(), nullptr);
    }
    if (!node_is_synthesized(visited)) visited = f->deep_clone_node(visited);
    return visited;
}

Node* serialize_type_for_expression(Node* expr) {
    return type_to_type_node(
        ch->instantiate_type(ch->get_widened_type(ch->get_regular_type_of_expression(expr)), ctx->mapper));
}

Node* serialize_inferred_return_type_for_signature(Signature* signature, Type* return_type) {
    auto old_suppress_report_inference_fallback = ctx->suppress_report_inference_fallback;
    ctx->suppress_report_inference_fallback = true;
    auto type_predicate = ch->get_type_predicate_of_signature(signature);
    Node* return_type_node{};
    if (type_predicate) {
        TypePredicate* predicate =
            ctx->mapper ? ch->instantiate_type_predicate(type_predicate, ctx->mapper) : type_predicate;
        return_type_node = type_predicate_to_type_predicate_node(predicate);
    } else {
        return_type_node = type_to_type_node(return_type);
    }
    ctx->suppress_report_inference_fallback = old_suppress_report_inference_fallback;
    return return_type_node;
}

Node* signature_to_signature_declaration_helper(Signature* signature, Ast::Kind kind,
                                                SignatureToSignatureDeclarationOptions* options) {
    auto [expanded_params, cleanup] = enter_signature_scope(signature);
    ctx->approximate_length += 3;
    auto type_parameters = Core::map<Type*, Node*>(
        signature->type_parameters(), [&](Type* parameter) { return type_parameter_to_declaration(parameter); });
    bool rest_is_not_last = Core::some(expanded_params, [&](Symbol* p) {
        return p != expanded_params[len(expanded_params) - 1] && (p->check_flags() & CheckFlagsRestParameter);
    });
    auto parameters = Core::map<Symbol*, Node*>(
        rest_is_not_last ? Slice<Symbol*>(signature->parameters) : expanded_params,
        [&](Symbol* parameter) -> Node* { return symbol_to_parameter_declaration(parameter); });
    if (auto this_parameter = try_get_this_parameter_declaration(signature); this_parameter)
        parameters = concat(slice_of<Node*>(this_parameter), parameters);
    auto return_type_node = serialize_return_type_for_signature(signature, true);
    Slice<Node*> modifiers{};
    if (options) modifiers = options->modifiers;
    if (kind == KindConstructorType && (signature->flags & SignatureFlagsAbstract)) {
        auto flags = modifiers_to_flags(modifiers);
        modifiers = create_modifiers_from_modifier_flags(
            flags | ModifierFlagsAbstract, own([=](Ast::Kind a0) mutable -> Node* { return f->new_token(a0); }));
    }
    auto param_list = f->new_node_list(parameters);
    NodeList* type_param_list = len(type_parameters) != 0 ? f->new_node_list(type_parameters) : nullptr;
    ModifierList* modifier_list = len(modifiers) > 0 ? f->new_modifier_list(modifiers) : nullptr;
    Node* name = options ? options->name : nullptr;
    if (!name) name = f->new_identifier("");
    Node* node{};
    if (kind == KindCallSignature) {
        node = f->make<CallSignatureDeclaration>(type_param_list, param_list, return_type_node);
    } else if (kind == KindConstructSignature) {
        node = f->make<ConstructSignatureDeclaration>(type_param_list, param_list, return_type_node);
    } else if (kind == KindMethodSignature) {
        Node* question_token = options ? options->question_token : nullptr;
        node = f->make<MethodSignatureDeclaration>(modifier_list, name, question_token, type_param_list, param_list,
                                                   return_type_node);
    } else if (kind == KindGetAccessor) {
        node = f->make<GetAccessorDeclaration>(modifier_list, name, nullptr, param_list, return_type_node, nullptr,
                                               nullptr);
    } else if (kind == KindSetAccessor) {
        node = f->make<SetAccessorDeclaration>(modifier_list, name, nullptr, param_list, nullptr, nullptr, nullptr);
    } else if (kind == KindFunctionType) {
        if (!return_type_node) return_type_node = f->make<TypeReferenceNode>(f->new_identifier(""), nullptr);
        node = f->make<FunctionTypeNode>(type_param_list, param_list, return_type_node);
    } else if (kind == KindConstructorType) {
        if (!return_type_node) return_type_node = f->make<TypeReferenceNode>(f->new_identifier(""), nullptr);
        node = f->make<ConstructorTypeNode>(modifier_list, type_param_list, param_list, return_type_node);
    } else {
        panic(Str("Unhandled kind in signatureToSignatureDeclarationHelper"));
    }
    cleanup();
    return node;
}

Node* try_get_this_parameter_declaration(Signature* signature) {
    return signature->this_parameter() ? symbol_to_parameter_declaration(signature->this_parameter()) : nullptr;
}

Node* serialize_return_type_for_signature(Signature* signature, bool try_reuse) {
    Func<void()> restore_flags = save_restore_flags();
    Node* return_type_node{};
    Type* return_type{};
    if (signature->declaration_ && !node_is_synthesized(signature->declaration_)) {
        auto symbol = ch->get_symbol_of_declaration(signature->declaration_);
        bool ok{};
        tie(return_type, ok) = ctx->enclosing_symbol_types.find(get_symbol_id(symbol));
        if (!ok || !return_type)
            return_type = ch->instantiate_type(ch->get_return_type_of_signature(signature), ctx->mapper);
    } else {
        return_type = ch->get_return_type_of_signature(signature);
    }
    if (try_reuse && ctx->enclosing_declaration && signature->declaration_
        && !node_is_synthesized(signature->declaration_)) {
        auto declaration_symbol = ch->get_symbol_of_declaration(signature->declaration_);
        Func<void()> restore = add_symbol_type_to_context(declaration_symbol, return_type);
        auto pt = pc->get_return_type_of_signature(signature->declaration_);
        if (pseudo_type_equivalent_to_type(pt, return_type, false, !ctx->suppress_report_inference_fallback)) {
            auto type_predicate = ch->get_type_predicate_of_signature(signature);
            if (type_predicate && !pseudo_return_type_matches_predicate(pt, type_predicate)) {
                if (!ctx->suppress_report_inference_fallback)
                    ctx->tracker->report_inference_fallback(signature->declaration_);
                pt = nullptr;
            }
            if (pt) return_type_node = pseudo_type_to_node_with_checker_fallback(pt, return_type);
        }
        restore();
    }
    if (!return_type_node) return_type_node = serialize_inferred_return_type_for_signature(signature, return_type);
    if (!return_type_node) return_type_node = f->new_token(KindAnyKeyword);
    restore_flags();
    return return_type_node;
}

bool is_trivially_serializable_computed_name(Node* e) {
    auto shape_good =
        e && e->name() && is_computed_property_name(e->name()) && is_entity_name_expression(e->name()->expression());
    if (!shape_good) return false;
    return ch->is_entity_name_visible(e->name()->expression(), ctx->enclosing_declaration, false).accessibility
        == Printer::SymbolAccessibilityAccessible;
}

Slice<Node*> index_info_to_object_computed_names_or_signature_declaration(IndexInfo* index_info, Node* type_node) {
    if (len(index_info->components) > 0) {
        auto all_component_computed_names_serializable = ctx->enclosing_declaration
            && every(index_info->components, [this](Node* a0) { return is_trivially_serializable_computed_name(a0); });
        if (all_component_computed_names_serializable) {
            auto new_components =
                Core::filter(index_info->components, [&](Node* c) { return !ch->has_late_bindable_name(c); });
            bool bailed = false;
            auto results = Core::map<Node*, Node*>(new_components, [&](Node* e) -> Node* {
                auto name = reuse_node(e->name());
                if (name) {
                    track_computed_name(e->name()->expression(), ctx->enclosing_declaration);
                    ModifierList* mods{};
                    if (index_info->is_readonly)
                        mods = f->new_modifier_list(slice_of<Node*>(f->new_token(KindReadonlyKeyword)));
                    Node* postfix_token = e->postfix_token() ? e->postfix_token()->clone(f) : nullptr;
                    auto current_type_node = type_node ? f->deep_clone_node(type_node)
                                                       : type_to_type_node(ch->get_type_of_symbol(e->symbol()));
                    auto sig =
                        f->make<PropertySignatureDeclaration>(mods, name, postfix_token, current_type_node, nullptr);
                    sig->loc = e->loc;
                    return sig;
                }
                bailed = true;
                return nullptr;
            });
            if (!bailed) return results;
        }
    }
    return slice_of<Node*>(index_info_to_index_signature_declaration_helper(index_info, type_node));
}

Node* index_info_to_index_signature_declaration_helper(IndexInfo* index_info, Node* type_node) {
    auto name = get_name_from_index_info(index_info);
    auto indexer_type_node = type_to_type_node(index_info->key_type);
    auto indexing_parameter =
        f->make<ParameterDeclaration>(nullptr, nullptr, f->new_identifier(name), nullptr, indexer_type_node, nullptr);
    if (!type_node)
        type_node = !index_info->value_type ? f->new_token(KindAnyKeyword) : type_to_type_node(index_info->value_type);
    if (!index_info->value_type && !(ctx->flags & Nodebuilder::FlagsAllowEmptyIndexInfoType))
        ctx->encountered_error = true;
    ctx->approximate_length += len(name) + 4;
    ModifierList* modifiers{};
    if (index_info->is_readonly) {
        ctx->approximate_length += 9;
        modifiers = f->new_modifier_list(slice_of<Node*>(f->new_token(KindReadonlyKeyword)));
    }
    return f->make<IndexSignatureDeclaration>(modifiers, f->new_node_list(slice_of<Node*>(indexing_parameter)),
                                              type_node);
}

Node* serialize_type_for_declaration(Node* declaration, Type* t, Symbol* symbol, bool try_reuse) {
    if (!declaration && symbol) {
        declaration = symbol->value_declaration();
        if (!declaration) declaration = first_or_nil(symbol->declarations());
    }
    if (!symbol) symbol = ch->get_symbol_of_declaration(declaration);
    if (!t) {
        if (!symbol) {
            if (is_variable_like(declaration))
                t = ch->get_type_for_variable_like_declaration(declaration, false, CheckModeNormal);
            else t = ch->error_type;
        } else {
            t = ctx->enclosing_symbol_types[get_symbol_id(symbol)];
            if (!t) {
                if ((symbol->flags() & SymbolFlagsAccessor) && declaration->kind == KindSetAccessor)
                    t = ch->instantiate_type(ch->get_write_type_of_symbol(symbol), ctx->mapper);
                else if (symbol && !(symbol->flags() & (SymbolFlagsTypeLiteral | SymbolFlagsSignature)))
                    t = ch->instantiate_type(ch->get_widened_literal_type(ch->get_type_of_symbol(symbol)), ctx->mapper);
                else t = ch->error_type;
            }
        }
    }
    auto is_parameter_or_property = declaration
        && (is_parameter_declaration(declaration) || is_property_signature_declaration(declaration)
            || is_property_declaration(declaration));
    auto requires_adding_undefined = is_parameter_or_property
        && ch->requires_adding_implicit_undefined(declaration, symbol, ctx->enclosing_declaration);
    if (auto add_undefined_for_parameter = requires_adding_undefined && is_parameter_declaration(declaration))
        t = ch->get_optional_type(t, false);
    Func<void()> restore_flags = save_restore_flags();
    if ((t->flags_ & TypeFlagsUniqueESSymbol) && t->symbol_ == symbol
        && (!ctx->enclosing_declaration || Core::some(symbol->declarations(), [&](Node* d) {
               return get_source_file_of_node(d) == ctx->enclosing_file;
           }))) {
        ctx->flags |= Nodebuilder::FlagsAllowUniqueESSymbolType;
    }
    Node* result{};
    bool reported_inference_fallback{};
    if (try_reuse && ctx->enclosing_declaration && declaration
        && (is_accessor(declaration)
            || has_inferred_type(declaration) && !node_is_synthesized(declaration)
                && !(t->object_flags() & ObjectFlagsRequiresWidening))) {
        Func<void()> remove{};
        if (symbol) remove = add_symbol_type_to_context(symbol, t);
        auto pt =
            is_accessor(declaration) ? pc->get_type_of_accessor(declaration) : pc->get_type_of_declaration(declaration);
        if ((!pt || pt->kind == PseudoChecker::PseudoTypeKindNoResult) && is_binary_expression(declaration) && symbol) {
            if (auto decl = Core::find(symbol->declarations(), has_type_annotation); decl)
                pt = pc->get_type_of_declaration(decl);
        }
        auto report_errors = !ctx->suppress_report_inference_fallback;
        if (pseudo_type_equivalent_to_type(
                pt, t, !requires_adding_undefined && is_parameter_or_property && is_optional_declaration(declaration),
                report_errors)) {
            auto ptt = pseudo_type_to_type(pt);
            if (ptt && requires_adding_undefined && contains_non_missing_undefined_type(ch, t)
                && !contains_non_missing_undefined_type(ch, ptt))
                pt = PseudoChecker::new_pseudo_type_union(
                    slice_of<PseudoChecker::PseudoType*>(pt, PseudoChecker::pseudo_type_undefined));
            result = pseudo_type_to_node_with_checker_fallback(pt, t);
        } else {
            reported_inference_fallback = report_errors && pt->kind == PseudoChecker::PseudoTypeKindInferred
                && len(pt->as<PseudoChecker::PseudoTypeInferred>()->error_nodes) > 0;
            bool should_add_undefined = false;
            if (requires_adding_undefined) {
                if (auto ptt = pseudo_type_to_type(pt); ptt)
                    should_add_undefined = !contains_non_missing_undefined_type(ch, ptt);
                else should_add_undefined = !PseudoChecker::could_already_refer_to_undefined_type(pt);
            }
            if (should_add_undefined) {
                pt = PseudoChecker::new_pseudo_type_union(
                    slice_of<PseudoChecker::PseudoType*>(pt, PseudoChecker::pseudo_type_undefined));
                if (pseudo_type_equivalent_to_type(pt, t, false, report_errors)) {
                    result = pseudo_type_to_node_with_checker_fallback(pt, t);
                    reported_inference_fallback = false;
                }
            }
        }
        if (remove != nullptr) remove();
    }
    if (!result) result = reported_inference_fallback ? type_to_type_node_without_reports(t) : type_to_type_node(t);
    restore_flags();
    if (!result) return f->new_token(KindAnyKeyword);
    return result;
}

Node* type_to_type_node_without_reports(Type* t) {
    auto old_suppress = ctx->suppress_report_inference_fallback;
    ctx->suppress_report_inference_fallback = true;
    auto result = type_to_type_node(t);
    ctx->suppress_report_inference_fallback = old_suppress;
    return result;
}

bool should_use_placeholder_for_property(Symbol* property_symbol) {
    if (!(ctx->flags & Nodebuilder::FlagsAllowAnonymousIdentifier)) return false;
    if (!(property_symbol->check_flags() & CheckFlagsReverseMapped)) return false;
    if (Slices::contains(ctx->reverse_mapped_stack, property_symbol)) return true;
    if (len(ctx->reverse_mapped_stack) > 0) {
        auto last = ctx->reverse_mapped_stack[len(ctx->reverse_mapped_stack) - 1];
        if (auto links = ch->reverse_mapped_symbol_links.try_get(last)) {
            auto property_type = links->property_type;
            if (property_type && !(property_type->object_flags_ & ObjectFlagsAnonymous)) return true;
        }
    }
    if (len(ctx->reverse_mapped_stack) < MAX_REVERSE_MAPPED_NESTING_INSPECTION_DEPTH) return false;
    auto property_links = ch->reverse_mapped_symbol_links.try_get(property_symbol);
    if (!property_links) return false;
    auto prop_mapped_type = property_links->mapped_type;
    if (!prop_mapped_type || !prop_mapped_type->symbol_) return false;
    for (int i = 0; i < len(ctx->reverse_mapped_stack); ++i) {
        if (i > MAX_REVERSE_MAPPED_NESTING_INSPECTION_DEPTH) break;
        auto prop = ctx->reverse_mapped_stack[len(ctx->reverse_mapped_stack) - 1 - i];
        if (auto links = ch->reverse_mapped_symbol_links.try_get(prop)) {
            auto mapped_type = links->mapped_type;
            if (mapped_type && mapped_type->symbol_ == prop_mapped_type->symbol_) return true;
        }
    }
    return false;
}

void track_computed_name(Node* access_expression, Node* enclosing_declaration) {
    auto first_identifier = get_first_identifier(access_expression);
    auto name = ch->resolve_name(enclosing_declaration, first_identifier->text(),
                                 SymbolFlagsValue | SymbolFlagsExportValue, nullptr, true, false);
    if (!name)
        name = ch->resolve_name(first_identifier, first_identifier->text(), SymbolFlagsValue | SymbolFlagsExportValue,
                                nullptr, true, false);
    if (name) ctx->tracker->track_symbol(name, enclosing_declaration, SymbolFlagsValue);
}

Node* create_property_name_node_for_identifier_or_literal(Str name, bool single_quote, bool string_named,
                                                          bool is_method, Symbol* symbol) {
    switch (classify_property_name(name, string_named, is_method)) {
        case PropertyNameNodeKindIdentifier: return f->new_identifier(name);
        case PropertyNameNodeKindNumericLiteral: return f->new_numeric_literal(name, TokenFlagsNone);
        default: return f->new_string_literal(name, single_quote ? TokenFlagsSingleQuote : TokenFlagsNone);
    }
}

bool is_string_named(Node* d) {
    auto name = get_name_of_declaration(d);
    if (!name) return false;
    if (is_computed_property_name(name))
        return bool(ch->check_expression(name->expression())->flags_ & TypeFlagsStringLike);
    if (is_element_access_expression(name))
        return bool(ch->check_expression(name->as_element_access_expression()->argument_expression)->flags_
                    & TypeFlagsStringLike);
    return is_string_literal(name);
}

bool is_single_quoted_string_named(Node* d) {
    auto name = get_name_of_declaration(d);
    return name && is_string_literal(name) && (name->as_string_literal()->token_flags & TokenFlagsSingleQuote);
}

Node* get_property_name_node_for_symbol(Symbol* symbol, Node* enclosing_declaration) {
    if (symbol->value_declaration()) {
        auto decl_name = symbol->value_declaration()->name();
        if (decl_name && is_private_identifier(decl_name)) return f->deep_clone_node(decl_name);
    }
    auto string_named = len(symbol->declarations()) != 0
        && every(symbol->declarations(), [this](Node* a0) { return is_string_named(a0); });
    auto single_quote = len(symbol->declarations()) != 0
        && every(symbol->declarations(), [this](Node* a0) { return is_single_quoted_string_named(a0); });
    auto is_method = (symbol->flags() & SymbolFlagsMethod) != SymbolFlags(0);
    auto from_name_type = get_property_name_node_for_symbol_from_name_type(symbol, enclosing_declaration, single_quote,
                                                                           string_named, is_method);
    if (from_name_type) return from_name_type;
    auto name = symbol->name();
    constexpr Str private_name_prefix = "\376#";
    if (Strings::has_prefix(name, private_name_prefix))
        name = Str("__#private") + Strings::trim_left_func(name.from(2), StringUtil::is_digit);
    return create_property_name_node_for_identifier_or_literal(name, single_quote, string_named, is_method, symbol);
}

Node* get_property_name_node_for_symbol_from_name_type(Symbol* symbol, Node* enclosing_declaration, bool single_quote,
                                                       bool string_named, bool is_method) {
    auto links = ch->value_symbol_links.try_get(symbol);
    auto name_type = links ? links->get_name_type() : nullptr;
    if (!name_type) return nullptr;
    auto enum_enclosing_declaration = enclosing_declaration;
    if (!enum_enclosing_declaration && ctx->enclosing_file) enum_enclosing_declaration = ctx->enclosing_file->as_node();
    if (name_type->flags_ & TypeFlagsEnumLiteral) {
        auto enum_symbol = name_type->symbol_->parent();
        if (!enum_symbol) enum_symbol = name_type->symbol_;
        if (enum_enclosing_declaration
            && ch->is_symbol_accessible_by_flags(enum_symbol, enum_enclosing_declaration, SymbolFlagsValue)) {
            auto save_enclosing_declaration = ctx->enclosing_declaration;
            ctx->enclosing_declaration = enum_enclosing_declaration;
            auto result = f->make<ComputedPropertyName>(symbol_to_expression(name_type->symbol_, SymbolFlagsValue));
            ctx->enclosing_declaration = save_enclosing_declaration;
            return result;
        }
    }
    if (name_type->flags_ & TypeFlagsStringOrNumberLiteral) {
        Str name = Evaluator::any_to_string(name_type->as_literal_type()->value);
        if (!Scanner::is_identifier_text(name, LanguageVariantStandard)
            && (string_named || !JsNum::is_numeric_literal_name(name))) {
            return f->new_string_literal(name, single_quote ? TokenFlagsSingleQuote : TokenFlagsNone);
        }
        if (JsNum::is_numeric_literal_name(name) && name[0] == '-') {
            return f->make<ComputedPropertyName>(
                f->make<PrefixUnaryExpression>(KindMinusToken, f->new_numeric_literal(name.from(1), TokenFlagsNone)));
        }
        return create_property_name_node_for_identifier_or_literal(name, single_quote, string_named, is_method, symbol);
    }
    if (name_type->flags_ & TypeFlagsUniqueESSymbol)
        return f->make<ComputedPropertyName>(
            symbol_to_expression_worker(name_type->as_unique_es_symbol_type()->symbol_, SymbolFlagsValue));
    return nullptr;
}

Slice<Node*> add_property_to_element_list(Symbol* property_symbol, Slice<Node*> type_elements) {
    auto property_is_reverse_mapped = (property_symbol->check_flags() & CheckFlagsReverseMapped) != CheckFlags(0);
    Type* property_type = should_use_placeholder_for_property(property_symbol)
        ? ch->any_type.get()
        : ch->get_non_missing_type_of_symbol(property_symbol);
    auto save_enclosing_declaration = ctx->enclosing_declaration;
    ctx->enclosing_declaration = nullptr;
    if (is_late_bound_name(property_symbol->name())) {
        if (len(property_symbol->declarations()) > 0) {
            if (auto decl = property_symbol->declarations()[0]; ch->has_late_bindable_name(decl)) {
                if (is_binary_expression(decl)) {
                    auto name = get_name_of_declaration(decl);
                    if (name && is_element_access_expression(name)
                        && is_property_access_entity_name_expression(
                            name->as_element_access_expression()->argument_expression, false)) {
                        track_computed_name(name->as_element_access_expression()->argument_expression,
                                            save_enclosing_declaration);
                    }
                } else {
                    track_computed_name(decl->name()->expression(), save_enclosing_declaration);
                }
            }
        } else {
            ctx->tracker->report(Nodebuilder::ProblemNonSerializableProperty, ch->symbol_to_string(property_symbol));
        }
    }
    if (property_symbol->value_declaration()) ctx->enclosing_declaration = property_symbol->value_declaration();
    else if (len(property_symbol->declarations()) > 0 && property_symbol->declarations()[0])
        ctx->enclosing_declaration = property_symbol->declarations()[0];
    else ctx->enclosing_declaration = save_enclosing_declaration;
    auto property_name = get_property_name_node_for_symbol(property_symbol, save_enclosing_declaration);
    ctx->enclosing_declaration = save_enclosing_declaration;
    ctx->approximate_length += len(Ast::symbol_name(property_symbol)) + 1;
    if (property_symbol->flags() & SymbolFlagsAccessor) {
        auto write_type = ch->get_write_type_of_symbol(property_symbol);
        if (!ch->is_error_type(property_type) && !ch->is_error_type(write_type)) {
            auto prop_declaration = get_declaration_of_kind(property_symbol, KindPropertyDeclaration);
            if (property_type != write_type
                || property_symbol->parent() && (property_symbol->parent()->flags() & SymbolFlagsClass)
                    && !prop_declaration) {
                auto symbol_mapper = ch->value_symbol_links.get(property_symbol)->mapper;
                for (auto kind : {KindGetAccessor, KindSetAccessor}) {
                    auto declaration = get_declaration_of_kind(property_symbol, kind);
                    if (!declaration) continue;
                    auto signature = ch->get_signature_from_declaration(declaration);
                    if (symbol_mapper) signature = ch->instantiate_signature(signature, symbol_mapper);
                    type_elements.push(signature_to_signature_declaration_helper(
                        signature, kind, create(SignatureToSignatureDeclarationOptions{.name = property_name})));
                }
                return type_elements;
            } else if (property_symbol->parent() && (property_symbol->parent()->flags() & SymbolFlagsClass)
                       && prop_declaration && Core::find(prop_declaration->modifier_nodes(), [&](Node* m) {
                              return m->kind == KindAccessorKeyword;
                          })) {
                auto fake_getter_signature = ch->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, nullptr,
                                                               property_type, nullptr, 0);
                auto fake_getter_declaration = signature_to_signature_declaration_helper(
                    fake_getter_signature, KindGetAccessor,
                    create(SignatureToSignatureDeclarationOptions{.name = property_name}));
                type_elements.push(fake_getter_declaration);
                auto setter_param = ch->new_symbol(SymbolFlagsFunctionScopedVariable, "arg");
                ch->value_symbol_links.get(setter_param)->resolved_type = write_type;
                auto fake_setter_signature =
                    ch->new_signature(SignatureFlagsNone, nullptr, nullptr, nullptr, slice_of<Symbol*>(setter_param),
                                      ch->void_type, nullptr, 0);
                auto fake_setter_declaration = signature_to_signature_declaration_helper(
                    fake_setter_signature, KindSetAccessor,
                    create(SignatureToSignatureDeclarationOptions{.name = property_name}));
                type_elements.push(fake_setter_declaration);
                return type_elements;
            }
        }
    }
    Node* optional_token{};
    optional_token = property_symbol->flags() & SymbolFlagsOptional ? f->new_token(KindQuestionToken) : nullptr;
    if ((property_symbol->flags() & (SymbolFlagsFunction | SymbolFlagsMethod))
        && len(ch->get_properties_of_object_type(property_type)) == 0 && !ch->is_readonly_symbol(property_symbol)) {
        auto signatures = ch->get_signatures_of_type(
            ch->filter_type(property_type, [&](Type* t) { return (t->flags_ & TypeFlagsUndefined) == TypeFlags(0); }),
            SignatureKindCall);
        for (auto signature : signatures) {
            auto method_declaration = signature_to_signature_declaration_helper(
                signature, KindMethodSignature,
                create(
                    SignatureToSignatureDeclarationOptions{.name = property_name, .question_token = optional_token}));
            type_elements.push(method_declaration);
        }
        if (len(signatures) != 0 || !optional_token) return type_elements;
    }
    Node* property_type_node{};
    if (should_use_placeholder_for_property(property_symbol)) {
        property_type_node = create_elided_information_placeholder();
    } else {
        if (property_is_reverse_mapped) ctx->reverse_mapped_stack.push(property_symbol);
        if (property_type)
            property_type_node = serialize_type_for_declaration(nullptr, property_type, property_symbol, true);
        else property_type_node = f->new_token(KindAnyKeyword);
        if (property_is_reverse_mapped) ctx->reverse_mapped_stack.pop();
    }
    ModifierList* modifiers{};
    if (ch->is_readonly_symbol(property_symbol)) {
        modifiers = f->new_modifier_list(slice_of<Node*>(f->new_token(KindReadonlyKeyword)));
        ctx->approximate_length += 9;
    }
    auto property_signature =
        f->make<PropertySignatureDeclaration>(modifiers, property_name, optional_token, property_type_node, nullptr);
    type_elements.push(property_signature);
    return type_elements;
}

NodeList* create_type_nodes_from_resolved_type(StructuredType* resolved_type) {
    if (check_truncation_length()) {
        if (ctx->flags & Nodebuilder::FlagsNoTruncation) return f->new_node_list(nullptr);
        return f->new_node_list(slice_of<Node*>(
            f->make<PropertySignatureDeclaration>(nullptr, f->new_identifier("..."), nullptr, nullptr, nullptr)));
    }
    Slice<Node*> type_elements{};
    for (auto signature : resolved_type->call_signatures())
        type_elements.push(signature_to_signature_declaration_helper(signature, KindCallSignature, nullptr));
    for (auto signature : resolved_type->construct_signatures()) {
        if (signature->flags & SignatureFlagsAbstract) continue;
        type_elements.push(signature_to_signature_declaration_helper(signature, KindConstructSignature, nullptr));
    }
    for (auto info : resolved_type->get_index_infos()) {
        Node* type_node{};
        if ((resolved_type->object_flags_ & ObjectFlagsReverseMapped)
            && (ctx->flags & Nodebuilder::FlagsAllowAnonymousIdentifier))
            type_node = create_elided_information_placeholder();
        type_elements = Slices::concat(slice_of<Slice<Node*>>(
            type_elements, index_info_to_object_computed_names_or_signature_declaration(info, type_node)));
    }
    auto properties = resolved_type->get_properties();
    if (len(properties) == 0) return f->new_node_list(type_elements);
    int i = 0;
    for (auto property_symbol : properties) {
        ++i;
        if (ctx->flags & Nodebuilder::FlagsWriteClassExpressionAsTypeLiteral) {
            if (property_symbol->flags() & SymbolFlagsPrototype) continue;
            if (get_declaration_modifier_flags_from_symbol(property_symbol)
                & (ModifierFlagsPrivate | ModifierFlagsProtected))
                ctx->tracker->report(Nodebuilder::ProblemPrivateInClassExpression, property_symbol->name());
            if (is_private_identifier_symbol(property_symbol))
                ctx->tracker->report(Nodebuilder::ProblemPrivateInClassExpression, Ast::symbol_name(property_symbol));
        }
        if (check_truncation_length() && i + 2 < len(properties) - 1) {
            if (!(ctx->flags & Nodebuilder::FlagsNoTruncation)) {
                auto text = Fmt::sprintf("... %d more ...", Args(len(properties) - i));
                type_elements.push(
                    f->make<PropertySignatureDeclaration>(nullptr, f->new_identifier(text), nullptr, nullptr, nullptr));
            }
            type_elements = add_property_to_element_list(properties[len(properties) - 1], type_elements);
            break;
        }
        type_elements = add_property_to_element_list(property_symbol, type_elements);
    }
    return len(type_elements) != 0 ? f->new_node_list(type_elements) : nullptr;
}

Node* create_type_node_from_object_type(Type* t) {
    if (ch->is_generic_mapped_type(t) || (t->object_flags_ & ObjectFlagsMapped) && t->as_mapped_type()->contains_error)
        return create_mapped_type_node_from_type(t);
    auto resolved = ch->resolve_structured_type_members(t);
    auto call_sigs = resolved->call_signatures();
    auto ctor_sigs = resolved->construct_signatures();
    if (len(resolved->get_properties()) == 0 && len(resolved->get_index_infos()) == 0) {
        if (len(call_sigs) == 0 && len(ctor_sigs) == 0) {
            ctx->approximate_length += 2;
            return f->make<TypeLiteralNode>(f->new_node_list(slice_of<Node*>()));
        }
        if (len(call_sigs) == 1 && len(ctor_sigs) == 0)
            return signature_to_signature_declaration_helper(call_sigs[0], KindFunctionType, nullptr);
        if (len(ctor_sigs) == 1 && len(call_sigs) == 0)
            return signature_to_signature_declaration_helper(ctor_sigs[0], KindConstructorType, nullptr);
    }
    auto abstract_signatures = Core::filter(ctor_sigs, [&](Signature* signature) {
        return (signature->flags & SignatureFlagsAbstract) != SignatureFlags(0);
    });
    if (len(abstract_signatures) > 0) {
        auto types = Core::map<Signature*, Type*>(
            abstract_signatures, [&](Signature* s) -> Type* { return ch->get_or_create_type_from_signature(s); });
        int prototypes = count_where(resolved->get_properties(),
                                     [&](Symbol* p) { return (p->flags() & SymbolFlagsPrototype) == SymbolFlags(0); });
        int property_count = len(resolved->get_properties());
        auto type_element_count = len(call_sigs) + (len(ctor_sigs) - len(abstract_signatures))
            + len(resolved->get_index_infos())
            + ((ctx->flags & Nodebuilder::FlagsWriteClassExpressionAsTypeLiteral) != Nodebuilder::Flags(0)
                   ? prototypes
                   : property_count);
        if (type_element_count != 0) types.push(get_resolved_type_without_abstract_construct_signatures(resolved));
        return type_to_type_node(ch->get_intersection_type(types));
    }
    Func<void()> restore_flags = save_restore_flags();
    ctx->flags |= Nodebuilder::FlagsInObjectTypeLiteral;
    auto members = create_type_nodes_from_resolved_type(resolved);
    restore_flags();
    auto type_literal_node = f->make<TypeLiteralNode>(members);
    ctx->approximate_length += 2;
    return type_literal_node;
}

Tup2<bool, Symbol*> should_write_type_of_function_symbol(Symbol* symbol, TypeId type_id) {
    auto is_static_method_symbol =
        (symbol->flags() & SymbolFlagsMethod) && Scanner::is_identifier_text(symbol->name(), LanguageVariantStandard)
        && Core::some(symbol->declarations(), [&](Node* declaration) {
               return Ast::is_static(declaration)
                   && !ch->is_late_bindable_index_signature(get_name_of_declaration(declaration));
           });
    bool is_non_local_function_symbol = false;
    bool is_function_expression_symbol = false;
    if (symbol->flags() & SymbolFlagsFunction) {
        if (symbol->parent()) {
            is_non_local_function_symbol = true;
        } else {
            for (auto declaration : symbol->declarations()) {
                if (declaration->parent->kind == KindSourceFile || declaration->parent->kind == KindModuleBlock) {
                    is_non_local_function_symbol = true;
                    break;
                }
                if (is_function_expression_or_arrow_function(declaration)
                    && is_variable_declaration(declaration->parent)
                    && is_variable_declaration_list(declaration->parent->parent)
                    && is_variable_statement(declaration->parent->parent->parent)
                    && declaration->parent->parent->parent->parent
                    && (declaration->parent->parent->parent->parent->kind == KindSourceFile
                        || declaration->parent->parent->parent->parent->kind == KindModuleBlock)) {
                    is_non_local_function_symbol = true;
                    is_function_expression_symbol = true;
                    break;
                }
            }
        }
    }
    if (is_static_method_symbol || is_non_local_function_symbol) {
        if (is_function_expression_symbol && symbol->value_declaration() && symbol->value_declaration()->parent
            && symbol->value_declaration()->parent != ctx->enclosing_declaration) {
            symbol = ch->get_merged_symbol(symbol->value_declaration()->parent->symbol());
        }
        return {((ctx->flags & Nodebuilder::FlagsUseTypeOfFunction) || ctx->visited_types.has(type_id))
                    && (!(ctx->flags & Nodebuilder::FlagsUseStructuralFallback)
                        || ch->is_value_symbol_accessible(symbol, ctx->enclosing_declaration)),
                symbol};
    }
    return {false, symbol};
}

Tup2<bool, Symbol*> should_emit_type_of_symbol(SymbolFlags is_instance_type, Symbol* symbol, TypeId type_id) {
    auto non_function_result = (symbol->flags() & SymbolFlagsClass) && !ch->get_base_type_variable_of_class(symbol)
            && !(symbol->value_declaration() && is_class_like(symbol->value_declaration())
                 && (ctx->flags & Nodebuilder::FlagsWriteClassExpressionAsTypeLiteral)
                 && (!is_class_declaration(symbol->value_declaration())
                     || ch->is_symbol_accessible(symbol, ctx->enclosing_declaration, is_instance_type, false)
                             .accessibility
                         != Printer::SymbolAccessibilityAccessible))
        || (symbol->flags() & (SymbolFlagsEnum | SymbolFlagsValueModule));
    if (non_function_result) return {true, symbol};
    return should_write_type_of_function_symbol(symbol, type_id);
}

Node* create_anonymous_type_node(Type* t) {
    auto type_id = t->id;
    auto visit_object_type = [&] {
        return visit_and_transform_type(
            t, [](NodeBuilderImpl* b, Type* t) -> Node* { return b->create_type_node_from_object_type(t); });
    };
    if (auto symbol = t->symbol_) {
        if (t->object_flags_ & ObjectFlagsInstantiationExpressionType) {
            auto existing = t->as_instantiation_expression_type()->node;
            if (is_type_query_node(existing) && get_type_from_type_node(existing, false) == t) {
                if (ctx->visited_types.has(type_id)) return create_elided_information_placeholder();
                ctx->visited_types.add(type_id);
                auto type_node = try_reuse_existing_non_parameter_type_node(existing, t, nullptr, nullptr);
                ctx->visited_types.delete_(type_id);
                if (type_node) return type_node;
            }
            if (ctx->visited_types.has(type_id)) return create_elided_information_placeholder();
            return visit_object_type();
        }
        SymbolFlags is_instance_type = is_class_instance_side(ch, t) ? SymbolFlagsType : SymbolFlagsValue;
        if (auto [ok, symbol2] = should_emit_type_of_symbol(is_instance_type, symbol, type_id); ok)
            return symbol_to_type_node(symbol2, is_instance_type, nullptr);
        if (!ctx->visited_types.has(type_id)) return visit_object_type();
        auto type_alias = get_type_alias_for_type_literal(ch, t);
        return type_alias ? symbol_to_type_node(type_alias, SymbolFlagsType, nullptr)
                          : create_elided_information_placeholder();
    } else if ((t->object_flags_ & ObjectFlagsReverseMapped)
               && !(ctx->flags & Nodebuilder::FlagsAllowAnonymousIdentifier)) {
        if (ctx->visited_types.has(type_id)) return create_elided_information_placeholder();
        return visit_object_type();
    } else {
        return create_type_node_from_object_type(t);
    }
}

Type* get_type_from_type_node(Node* node, bool no_mapped_types) {
    if (!node->parent) return ch->error_type;
    auto t = ch->get_type_from_type_node(node);
    if (!ctx->mapper) return t;
    auto instantiated = ch->instantiate_type(t, ctx->mapper);
    if (no_mapped_types && instantiated != t) return nullptr;
    return instantiated;
}

Node* type_to_type_node_or_circularity_elision(Type* t) {
    if (t->flags_ & TypeFlagsUnion) {
        if (ctx->visited_types.has(t->id)) {
            if (!(ctx->flags & Nodebuilder::FlagsAllowAnonymousIdentifier)) {
                ctx->encountered_error = true;
                ctx->tracker->report(Nodebuilder::ProblemCyclicStructure);
            }
            return create_elided_information_placeholder();
        }
        return visit_and_transform_type(
            t, [](NodeBuilderImpl* s_, Type* a0) -> Node* { return s_->type_to_type_node(a0); });
    }
    return type_to_type_node(t);
}

Node* conditional_type_to_type_node(Type* _t) {
    if (check_truncation_length()) return create_elided_information_placeholder();
    auto t = _t->as_conditional_type();
    auto check_type_node = type_to_type_node(t->check_type);
    ctx->approximate_length += 15;
    if ((ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams) && t->root->is_distributive
        && !(t->check_type->flags_ & TypeFlagsTypeParameter)) {
        auto new_param = ch->new_type_parameter(ch->new_symbol(SymbolFlagsTypeParameter, "T"));
        auto name = type_parameter_to_name(new_param);
        auto new_type_variable = f->make<TypeReferenceNode>(name->as_node(), nullptr);
        ctx->approximate_length += 37;
        auto new_mapper = prepend_type_mapping(t->root->check_type, new_param, t->mapper_);
        auto save_infer_type_parameters = ctx->infer_type_parameters;
        ctx->infer_type_parameters = t->root->infer_type_parameters;
        auto extends_type_node = type_to_type_node(ch->instantiate_type(t->root->extends_type, new_mapper));
        ctx->infer_type_parameters = save_infer_type_parameters;
        auto true_type_node = type_to_type_node_or_circularity_elision(
            ch->instantiate_type(get_type_from_type_node(t->root->node->true_type, false), new_mapper));
        auto false_type_node = type_to_type_node_or_circularity_elision(
            ch->instantiate_type(get_type_from_type_node(t->root->node->false_type, false), new_mapper));
        auto new_id = new_type_variable->as_type_reference_node()->type_name->as_identifier()->clone(f);
        auto synthetic_extends_node =
            f->make<InferTypeNode>(f->make<TypeParameterDeclaration>(nullptr, new_id, nullptr, nullptr, nullptr));
        auto inner_check_conditional_node =
            f->make<ConditionalTypeNode>(new_type_variable, extends_type_node, true_type_node, false_type_node);
        Node* checked_type = f->make<TypeReferenceNode>(name->clone(f), nullptr);
        Node* extends_node = f->deep_clone_node(check_type_node);
        Node* never_keyword = f->new_token(KindNeverKeyword);
        auto synthetic_true_node =
            f->make<ConditionalTypeNode>(checked_type, extends_node, inner_check_conditional_node, never_keyword);
        return f->make<ConditionalTypeNode>(check_type_node, synthetic_extends_node, synthetic_true_node,
                                            f->new_token(KindNeverKeyword));
    }
    auto save_infer_type_parameters = ctx->infer_type_parameters;
    ctx->infer_type_parameters = t->root->infer_type_parameters;
    auto extends_type_node = type_to_type_node(t->extends_type);
    ctx->infer_type_parameters = save_infer_type_parameters;
    auto true_type_node = type_to_type_node_or_circularity_elision(ch->get_true_type_from_conditional_type(_t));
    auto false_type_node = type_to_type_node_or_circularity_elision(ch->get_false_type_from_conditional_type(_t));
    return f->make<ConditionalTypeNode>(check_type_node, extends_type_node, true_type_node, false_type_node);
}

Symbol* get_parent_symbol_of_type_parameter(TypeParameter* type_parameter) {
    auto tp = get_declaration_of_kind(type_parameter->symbol_, KindTypeParameter);
    return tp->parent ? ch->get_symbol_of_node(tp->parent) : nullptr;
}

Node* array_or_tuple_type_to_node(Type* t) {
    Slice<Type*> type_arguments = ch->get_type_arguments(t);
    if (t->target() == ch->global_array_type || t->target() == ch->global_readonly_array_type) {
        if (ctx->flags & Nodebuilder::FlagsWriteArrayAsGenericType) {
            auto type_argument_node = type_to_type_node(type_arguments[0]);
            Node* array_name = f->new_identifier(t->target() == ch->global_array_type ? Str("Array") : "ReadonlyArray");
            NodeList* element_types = f->new_node_list(slice_of<Node*>(type_argument_node));
            return f->make<TypeReferenceNode>(array_name, element_types);
        }
        auto element_type = type_to_type_node(type_arguments[0]);
        auto array_type = f->make<ArrayTypeNode>(element_type);
        return t->target() == ch->global_array_type ? array_type
                                                    : f->make<TypeOperatorNode>(KindReadonlyKeyword, array_type);
    } else {
        Debug::assert(t->target()->object_flags_ & ObjectFlagsTuple);
        auto tuple = t->target()->as_tuple_type();
        type_arguments = same_map_index(type_arguments, [&](Type* arg, int i) -> Type* {
            bool is_optional = i < len(tuple->element_infos) && (tuple->element_infos[i].flags & ElementFlagsOptional);
            return ch->remove_missing_type(arg, is_optional);
        });
        auto elements = map_to_type_nodes(type_arguments.sub(0, ch->get_type_reference_arity(t)), false);
        if (elements) {
            for (int i = 0; i < len(elements->nodes); ++i) {
                auto info = tuple->element_infos[i];
                Node* element = elements->nodes[i];
                if (info.flags & ElementFlagsRest) element = f->make<ArrayTypeNode>(element);
                if (info.labeled_declaration) {
                    Node* dot_dot_dot_token =
                        info.flags & ElementFlagsVariable ? f->new_token(KindDotDotDotToken) : nullptr;
                    Node* label = f->new_identifier(ch->get_tuple_element_label(info, nullptr, i));
                    Node* question_token =
                        info.flags & ElementFlagsOptional ? f->new_token(KindQuestionToken) : nullptr;
                    element = f->make<NamedTupleMember>(dot_dot_dot_token, label, question_token, element);
                } else if (info.flags & ElementFlagsVariable) {
                    element = f->make<RestTypeNode>(element);
                } else if (info.flags & ElementFlagsOptional) {
                    element = f->make<OptionalTypeNode>(element);
                }
                elements->nodes[i] = element;
            }
        } else if (ctx->encountered_error || (ctx->flags & Nodebuilder::FlagsAllowEmptyTuple)) {
            elements = f->new_node_list(slice_of<Node*>());
        } else {
            ctx->encountered_error = true;
            return nullptr;
        }
        auto tuple_type_node = f->make<TupleTypeNode>(elements);
        return tuple->readonly ? f->make<TypeOperatorNode>(KindReadonlyKeyword, tuple_type_node) : tuple_type_node;
    }
}

Node* type_reference_to_type_node(Type* t) {
    Slice<Type*> type_arguments = ch->get_type_arguments(t);
    if ((ctx->flags & Nodebuilder::FlagsWriteClassExpressionAsTypeLiteral) && t->symbol_->value_declaration()
        && is_class_like(t->symbol_->value_declaration())
        && !ch->is_value_symbol_accessible(t->symbol_, ctx->enclosing_declaration)) {
        return create_anonymous_type_node(t);
    }
    auto outer_type_parameters = t->target()->as_interface_type()->outer_type_parameters();
    int i = 0;
    Node* result_type{};
    if (outer_type_parameters != nullptr) {
        auto length = len(outer_type_parameters);
        while (i < length) {
            auto start = i;
            auto parent = get_parent_symbol_of_type_parameter(outer_type_parameters[i]->as_type_parameter());
            for (bool ok = true; ok; ok = i < length
                     && get_parent_symbol_of_type_parameter(outer_type_parameters[i]->as_type_parameter()) == parent)
                ++i;
            if (!Slices::equal(outer_type_parameters.sub(start, i), type_arguments.sub(start, i))) {
                auto type_argument_slice = map_to_type_nodes(type_arguments.sub(start, i), false);
                Func<void()> restore_flags = save_restore_flags();
                ctx->flags |= Nodebuilder::FlagsForbidIndexedAccessSymbolReferences;
                auto ref = symbol_to_type_node(parent, SymbolFlagsType, type_argument_slice);
                restore_flags();
                result_type = !result_type ? ref : append_reference_to_type(result_type, ref);
            }
        }
    }
    NodeList* type_argument_nodes{};
    if (len(type_arguments) > 0) {
        int type_parameter_count = 0;
        if (auto type_params = t->target()->as_interface_type()->type_parameters(); type_params != nullptr) {
            type_parameter_count = min<int>(len(type_params), len(type_arguments));
            if (ch->is_reference_to_type(t, ch->get_global_iterable_type())
                || ch->is_reference_to_type(t, ch->get_global_iterable_iterator_type())
                || ch->is_reference_to_type(t, ch->get_global_async_iterable_type())
                || ch->is_reference_to_type(t, ch->get_global_async_iterable_iterator_type())) {
                if (!t->as_type_reference()->node || !is_type_reference_node(t->as_type_reference()->node)
                    || t->as_type_reference()->node->type_arguments() == nullptr
                    || len(t->as_type_reference()->node->type_arguments()) < type_parameter_count) {
                    while (type_parameter_count > 0) {
                        auto type_argument = type_arguments[type_parameter_count - 1];
                        auto type_parameter =
                            t->target()->as_interface_type()->type_parameters()[type_parameter_count - 1];
                        auto default_type = ch->get_default_from_type_parameter(type_parameter);
                        if (!default_type || !ch->is_type_identical_to(type_argument, default_type)) break;
                        --type_parameter_count;
                    }
                }
            }
        }
        type_argument_nodes = map_to_type_nodes(type_arguments.sub(i, type_parameter_count), false);
    }
    Func<void()> restore_flags = save_restore_flags();
    ctx->flags |= Nodebuilder::FlagsForbidIndexedAccessSymbolReferences;
    auto final_ref = symbol_to_type_node(t->symbol_, SymbolFlagsType, type_argument_nodes);
    restore_flags();
    return result_type ? append_reference_to_type(result_type, final_ref) : final_ref;
}

Node* visit_and_transform_type(Type* t, Func<Node*(NodeBuilderImpl*, Type*)> transform) {
    Later restore_depth;
    if (check_truncation_length()) return create_elided_information_placeholder();
    auto type_id = t->id;
    auto is_array_or_tuple = ch->is_array_or_tuple_type(t);
    if (is_array_or_tuple) type_id = ch->create_type_reference(t->target(), ch->get_type_arguments(t))->id;
    if (ctx->visited_types.has(type_id)) return create_elided_information_placeholder();
    auto is_constructor_object =
        (t->object_flags_ & ObjectFlagsAnonymous) && t->symbol_ && (t->symbol_->flags() & SymbolFlagsClass);
    CompositeSymbolIdentity* id{};
    if ((t->object_flags_ & ObjectFlagsReference) && t->as_type_reference()->node) {
        id = create(CompositeSymbolIdentity{
            .is_constructor_node = false, .symbol_id = 0, .node_id = get_node_id(t->as_type_reference()->node)});
    } else if (t->flags_ & TypeFlagsConditional) {
        id = create(CompositeSymbolIdentity{.is_constructor_node = false,
                                            .symbol_id = 0,
                                            .node_id = get_node_id(t->as_conditional_type()->root->node->as_node())});
    } else if (!is_array_or_tuple && t->symbol_) {
        id = create(CompositeSymbolIdentity{
            .is_constructor_node = is_constructor_object, .symbol_id = get_symbol_id(t->symbol_), .node_id = 0});
    }
    auto key =
        CompositeTypeCacheIdentity{.type_id = type_id, .flags = ctx->flags, .internal_flags = ctx->internal_flags};
    if (len(ctx->infer_type_parameters) != 0) key.infer_type_parameters = get_type_list_key(ctx->infer_type_parameters);
    auto can_use_cache = !(ctx->flags & Nodebuilder::FlagsWriteTypeParametersInQualifiedName);
    if (can_use_cache && ctx->enclosing_declaration && this->links.has(ctx->enclosing_declaration)) {
        auto links = this->links.get(ctx->enclosing_declaration);
        auto [cached_result, ok] = links->serialized_types.find(key);
        if (ok) {
            for (auto arg : cached_result->tracked_symbols)
                ctx->tracker->track_symbol(arg->symbol, arg->enclosing_declaration, arg->meaning);
            if (cached_result->truncating) ctx->truncating = true;
            ctx->approximate_length += cached_result->added_length;
            return f->deep_clone_node(cached_result->node);
        }
    }
    if (t->object_flags_ & ObjectFlagsReverseMapped) {
        auto origin = CompositeSymbolIdentity{
            .node_id = get_node_id(t->as_reverse_mapped_type()->mapped_type->as_mapped_type()->declaration->as_node())};
        auto depth = ctx->symbol_depth[origin];
        if (depth >= 100) {
            ctx->truncating = true;
            return create_elided_information_placeholder();
        }
        ctx->symbol_depth.set(origin, depth + 1);
        restore_depth.set([=, this]() mutable { ctx->symbol_depth.set(origin, depth); });
    }
    int depth{};
    if (id) {
        depth = ctx->symbol_depth[*id];
        if (depth > 10) return create_elided_information_placeholder();
        ctx->symbol_depth.set(*id, depth + 1);
    }
    ctx->visited_types.add(type_id);
    auto prev_tracked_symbols = ctx->tracked_symbols;
    ctx->tracked_symbols = nullptr;
    auto start_length = ctx->approximate_length;
    auto result = transform(this, t);
    auto added_length = ctx->approximate_length - start_length;
    if (can_use_cache && ctx->enclosing_declaration && !ctx->reported_diagnostic && !ctx->encountered_error) {
        auto links = this->links.get(ctx->enclosing_declaration);
        if (links->serialized_types == nullptr)
            links->serialized_types = make_map<CompositeTypeCacheIdentity, SerializedTypeEntry*>();
        links->serialized_types.set(key,
                                    create(SerializedTypeEntry{.node = result,
                                                               .truncating = ctx->truncating,
                                                               .added_length = added_length,
                                                               .tracked_symbols = ctx->tracked_symbols}));
    }
    ctx->visited_types.delete_(type_id);
    if (id) ctx->symbol_depth.set(*id, depth);
    ctx->tracked_symbols = prev_tracked_symbols;
    return result;
}

Node* type_to_type_node(Type* t) {
    if (!t) {
        if (!(ctx->flags & Nodebuilder::FlagsAllowEmptyUnionOrIntersection)) {
            ctx->encountered_error = true;
            return nullptr;
        }
        ctx->approximate_length += 3;
        return f->new_token(KindAnyKeyword);
    }
    auto keyword = [&](Ast::Kind kind) {
        ctx->approximate_length += len(Scanner::token_to_string(kind));
        return f->new_token(kind);
    };
    t = get_non_distributed_type_parameter(t);
    if (!(ctx->flags & Nodebuilder::FlagsNoTypeReduction)) t = ch->get_reduced_type(t);
    if (t->flags_ & TypeFlagsAny) {
        if (t->alias) return t->alias->to_type_reference_node(this);
        ctx->approximate_length += 3;
        return f->new_token(t == ch->intrinsic_marker_type ? KindIntrinsicKeyword : KindAnyKeyword);
    }
    if (t->flags_ & TypeFlagsUnknown) return f->new_token(KindUnknownKeyword);
    if (t->flags_ & TypeFlagsString) return keyword(KindStringKeyword);
    if (t->flags_ & TypeFlagsNumber) return keyword(KindNumberKeyword);
    if (t->flags_ & TypeFlagsBigInt) return keyword(KindBigIntKeyword);
    if ((t->flags_ & TypeFlagsBoolean) && !t->alias) return keyword(KindBooleanKeyword);
    if (t->flags_ & TypeFlagsEnumLike) {
        if (t->symbol_->flags() & SymbolFlagsEnumMember) {
            auto parent_symbol = ch->get_parent_of_symbol(t->symbol_);
            auto parent_name = symbol_to_type_node(parent_symbol, SymbolFlagsType, nullptr);
            if (ch->get_declared_type_of_symbol(parent_symbol) == t) return parent_name;
            auto member_name = Ast::symbol_name(t->symbol_);
            if (Scanner::is_identifier_text(member_name, LanguageVariantStandard))
                return append_reference_to_type(parent_name,
                                                f->make<TypeReferenceNode>(f->new_identifier(member_name), nullptr));
            if (is_import_type_node(parent_name)) {
                parent_name->as_import_type_node()->is_type_of = true;
                return f->make<IndexedAccessTypeNode>(parent_name,
                                                      f->make<LiteralTypeNode>(new_string_literal(member_name)));
            } else if (is_type_reference_node(parent_name)) {
                Node* type_query_node =
                    f->make<TypeQueryNode>(parent_name->as_type_reference_node()->type_name, nullptr);
                Node* literal_type_node = f->make<LiteralTypeNode>(new_string_literal(member_name));
                return f->make<IndexedAccessTypeNode>(type_query_node, literal_type_node);
            } else {
                panic(Str("Unhandled type node kind returned from `symbolToTypeNode`."));
            }
        }
        return symbol_to_type_node(t->symbol_, SymbolFlagsType, nullptr);
    }
    if (t->flags_ & TypeFlagsStringLiteral) {
        ctx->approximate_length += len(as<Str>(t->as_literal_type()->value)) + 2;
        auto lit = new_string_literal(as<Str>(t->as_literal_type()->value));
        e->verbatim.add(lit);
        return f->make<LiteralTypeNode>(lit);
    }
    if (t->flags_ & TypeFlagsNumberLiteral) {
        auto value = as<JsNum::Number>(t->as_literal_type()->value);
        auto text = JsNum::number_string(value);
        ctx->approximate_length += len(text);
        if (value >= 0 || JsNum::number_is_na_n(value))
            return f->make<LiteralTypeNode>(f->new_numeric_literal(text, TokenFlagsNone));
        return f->make<LiteralTypeNode>(
            f->make<PrefixUnaryExpression>(KindMinusToken, f->new_numeric_literal(text.from(1), TokenFlagsNone)));
    }
    if (t->flags_ & TypeFlagsBigIntLiteral) {
        auto text = pseudo_big_int_to_string(get_big_int_literal_value(t)) + "n";
        ctx->approximate_length += len(text);
        return f->make<LiteralTypeNode>(f->make<BigIntLiteral>(text, TokenFlagsNone));
    }
    if (t->flags_ & TypeFlagsBooleanLiteral) {
        auto is_true = as<bool>(t->as_literal_type()->value);
        return f->make<LiteralTypeNode>(keyword(is_true ? KindTrueKeyword : KindFalseKeyword));
    }
    if (t->flags_ & TypeFlagsUniqueESSymbol) {
        if (!(ctx->flags & Nodebuilder::FlagsAllowUniqueESSymbolType)) {
            if (ch->is_value_symbol_accessible(t->symbol_, ctx->enclosing_declaration)) {
                ctx->approximate_length += 6;
                return symbol_to_type_node(t->symbol_, SymbolFlagsValue, nullptr);
            }
            ctx->tracker->report(Nodebuilder::ProblemInaccessibleUniqueSymbol);
        }
        ctx->approximate_length += 13;
        return f->make<TypeOperatorNode>(KindUniqueKeyword, f->new_token(KindSymbolKeyword));
    }
    if (t->flags_ & TypeFlagsVoid) return keyword(KindVoidKeyword);
    if (t->flags_ & TypeFlagsUndefined) return keyword(KindUndefinedKeyword);
    if (t->flags_ & TypeFlagsNull) return f->make<LiteralTypeNode>(keyword(KindNullKeyword));
    if (t->flags_ & TypeFlagsNever) return keyword(KindNeverKeyword);
    if (t->flags_ & TypeFlagsESSymbol) return keyword(KindSymbolKeyword);
    if (t->flags_ & TypeFlagsNonPrimitive) return keyword(KindObjectKeyword);
    if (is_this_type_parameter(t)) {
        if (ctx->flags & Nodebuilder::FlagsInObjectTypeLiteral) {
            if (!ctx->encountered_error && !(ctx->flags & Nodebuilder::FlagsAllowThisInObjectLiteral))
                ctx->encountered_error = true;
            ctx->tracker->report(Nodebuilder::ProblemInaccessibleThis);
        }
        ctx->approximate_length += 4;
        return f->make<ThisTypeNode>();
    }
    if (t->alias
        && ((ctx->flags & Nodebuilder::FlagsUseAliasDefinedOutsideCurrentScope)
            || ch->is_type_symbol_accessible(TypeAlias::symbol(t->alias), ctx->enclosing_declaration))) {
        auto sym = TypeAlias::symbol(t->alias);
        auto type_argument_nodes = map_to_type_nodes(TypeAlias::type_arguments(t->alias), false);
        if (is_reserved_member_name(sym->name()) && !(sym->flags() & SymbolFlagsClass))
            return f->make<TypeReferenceNode>(f->new_identifier(""), type_argument_nodes);
        if (type_argument_nodes && len(type_argument_nodes->nodes) == 1 && sym == ch->global_array_type->symbol_)
            return f->make<ArrayTypeNode>(type_argument_nodes->nodes[0]);
        return symbol_to_type_node(sym, SymbolFlagsType, type_argument_nodes);
    }
    auto object_flags = t->object_flags_;
    if (object_flags & ObjectFlagsReference) {
        Debug::assert(t->flags() & TypeFlagsObject);
        if (ch->is_array_or_tuple_type(t))
            return visit_and_transform_type(
                t, [](NodeBuilderImpl* s_, Type* a0) -> Node* { return s_->array_or_tuple_type_to_node(a0); });
        else if (t->as_type_reference()->node)
            return visit_and_transform_type(
                t, [](NodeBuilderImpl* s_, Type* a0) -> Node* { return s_->type_reference_to_type_node(a0); });
        else return type_reference_to_type_node(t);
    }
    if ((t->flags_ & TypeFlagsTypeParameter) || (object_flags & ObjectFlagsClassOrInterface)) {
        if ((t->flags_ & TypeFlagsTypeParameter) && Slices::contains(ctx->infer_type_parameters, t)) {
            ctx->approximate_length += len(Ast::symbol_name(t->symbol_)) + 6;
            Node* constraint_node{};
            if (auto constraint = ch->get_constraint_of_type_parameter(t)) {
                auto inferred_constraint = ch->get_inferred_type_parameter_constraint(t, true);
                if (!(inferred_constraint && ch->is_type_identical_to(constraint, inferred_constraint))) {
                    ctx->approximate_length += 9;
                    constraint_node = type_to_type_node(constraint);
                }
            }
            return f->make<InferTypeNode>(type_parameter_to_declaration_with_constraint(t, constraint_node));
        }
        if ((ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams)
            && (t->flags_ & TypeFlagsTypeParameter)) {
            auto name = type_parameter_to_name(t);
            ctx->approximate_length += len(name->text);
            return f->make<TypeReferenceNode>(f->new_identifier(name->text), nullptr);
        }
        if (t->symbol_) return symbol_to_type_node(t->symbol_, SymbolFlagsType, nullptr);
        Str name{};
        if ((t == ch->marker_super_type_for_check || t == ch->marker_sub_type_for_check) && ch->variance_type_parameter
            && ch->variance_type_parameter->symbol_) {
            name = (t == ch->marker_sub_type_for_check ? Str("sub-") : "super-")
                + Ast::symbol_name(ch->variance_type_parameter->symbol_);
        } else {
            name = "?";
        }
        return f->make<TypeReferenceNode>(f->new_identifier(name), nullptr);
    }
    if ((t->flags_ & TypeFlagsUnion) && t->as_union_type()->origin) t = t->as_union_type()->origin;
    if (t->flags_ & (TypeFlagsUnion | TypeFlagsIntersection)) {
        Slice<Type*> types{};
        if (t->flags_ & TypeFlagsUnion) types = ch->format_union_types(t->as_union_type()->types_);
        else types = t->as_intersection_type()->types_;
        if (len(types) == 1) return type_to_type_node(types[0]);
        if (auto type_nodes = map_to_type_nodes(types, true); type_nodes && len(type_nodes->nodes) > 0) {
            if (t->flags_ & TypeFlagsUnion) return f->make<UnionTypeNode>(type_nodes);
            else return f->make<IntersectionTypeNode>(type_nodes);
        } else {
            if (!ctx->encountered_error && !(ctx->flags & Nodebuilder::FlagsAllowEmptyUnionOrIntersection))
                ctx->encountered_error = true;
            return nullptr;
        }
    }
    if (object_flags & (ObjectFlagsAnonymous | ObjectFlagsMapped)) {
        Debug::assert(t->flags() & TypeFlagsObject);
        return create_anonymous_type_node(t);
    }
    if (t->flags_ & TypeFlagsIndex) {
        auto indexed_type = t->target();
        ctx->approximate_length += 6;
        return f->make<TypeOperatorNode>(KindKeyOfKeyword, type_to_type_node(indexed_type));
    }
    if (t->flags_ & TypeFlagsTemplateLiteral) {
        auto texts = t->as_template_literal_type()->texts;
        auto types = t->as_template_literal_type()->types_;
        auto template_head = f->make<TemplateHead>(texts[0], Str(""), TokenFlagsNone);
        e->verbatim.add(template_head);
        auto template_spans = f->new_node_list(map_index<Type*, Node*>(types, [&](Type* t, int i) -> Node* {
            Node* res = i < len(types) - 1 ? f->make<TemplateMiddle>(texts[i + 1], Str(""), TokenFlagsNone)
                                           : f->make<TemplateTail>(texts[i + 1], Str(""), TokenFlagsNone);
            e->verbatim.add(res);
            return f->make<TemplateLiteralTypeSpan>(type_to_type_node(t), res);
        }));
        ctx->approximate_length += 2;
        return f->make<TemplateLiteralTypeNode>(template_head, template_spans);
    }
    if (t->flags_ & TypeFlagsStringMapping) {
        auto type_node = type_to_type_node(t->target());
        return symbol_to_type_node(t->as_string_mapping_type()->symbol_, SymbolFlagsType,
                                   f->new_node_list(slice_of<Node*>(type_node)));
    }
    if (t->flags_ & TypeFlagsIndexedAccess) {
        auto object_type_node = type_to_type_node(t->as_indexed_access_type()->object_type);
        auto index_type_node = type_to_type_node(t->as_indexed_access_type()->index_type);
        ctx->approximate_length += 2;
        return f->make<IndexedAccessTypeNode>(object_type_node, index_type_node);
    }
    if (t->flags_ & TypeFlagsConditional)
        return visit_and_transform_type(
            t, [](NodeBuilderImpl* s_, Type* a0) -> Node* { return s_->conditional_type_to_type_node(a0); });
    if (t->flags_ & TypeFlagsSubstitution) {
        auto type_node = type_to_type_node(t->as_substitution_type()->base_type);
        if (!ch->is_no_infer_type(t)) return type_node;
        auto no_infer_symbol = ch->get_global_type_alias_symbol("NoInfer", 1, false);
        if (no_infer_symbol)
            return symbol_to_type_node(no_infer_symbol, SymbolFlagsType, f->new_node_list(slice_of<Node*>(type_node)));
        else return type_node;
    }
    panic(Str("Should be unreachable."));
}

Node* new_string_literal_ex(Str text, bool is_single_quote) {
    return f->new_string_literal(text, is_single_quote ? TokenFlagsSingleQuote : TokenFlagsNone);
}

void set_display_type_arguments_if_any(Node* node, NodeList* type_arguments) {
    if (type_arguments && len(type_arguments->nodes) != 0) e->display.set(node, type_arguments);
}

NodeList* reference_type_arguments(Node* name, NodeList* type_arguments) {
    if (!type_arguments || !Core::some<Node*>(type_arguments->nodes, is_type_parameter_declaration))
        return type_arguments;
    e->display.set(get_last_identifier_of_entity_name(name), type_arguments);
    return nullptr;
}

NodeList* lookup_instantiated_type_argument_nodes(Slice<Symbol*> chain, int index) {
    if (should_write_type_parameters_in_qualified_name(chain, index)) {
        auto symbol = chain[index];
        auto next_symbol = chain[index + 1];
        if (!(next_symbol->check_flags() & CheckFlagsInstantiated)) return nullptr;
        auto target_symbol = symbol;
        if ((symbol->flags() & SymbolFlagsAlias) && !ch->can_get_type_parameters_of_class_or_interface(symbol))
            target_symbol = ch->resolve_alias(symbol);
        if (!ch->can_get_type_parameters_of_class_or_interface(target_symbol)) return nullptr;
        auto params = get_type_parameters_of_class_or_interface(target_symbol);
        auto target_mapper = ch->value_symbol_links.get(next_symbol)->mapper;
        if (target_mapper)
            params = Core::map<Type*, Type*>(params, [=](Type* a0) -> Type* { return target_mapper->map(a0); });
        return map_to_type_nodes(params, false);
    }
    return nullptr;
}

NodeList* lookup_expression_chain_type_argument_nodes(Slice<Symbol*> chain, int index) {
    if (should_write_type_parameters_in_qualified_name(chain, index)) {
        auto symbol = chain[index];
        auto symbol_id = get_symbol_id(symbol);
        if (ctx->type_parameter_symbol_list.has(symbol_id)) return nullptr;
        ctx->type_parameter_symbol_list.add(symbol_id);
        if (auto type_argument_nodes = lookup_instantiated_type_argument_nodes(chain, index); type_argument_nodes)
            return type_argument_nodes;
        auto type_parameter_nodes = type_parameters_to_type_parameter_declarations(symbol);
        if (len(type_parameter_nodes) > 0) return f->new_node_list(type_parameter_nodes);
    }
    return nullptr;
}

bool should_write_type_parameters_in_qualified_name(Slice<Symbol*> chain, int index) {
    return (ctx->flags & Nodebuilder::FlagsWriteTypeParametersInQualifiedName) && index < len(chain) - 1;
}
