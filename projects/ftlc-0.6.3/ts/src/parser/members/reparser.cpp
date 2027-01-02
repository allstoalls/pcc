// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Node* finish_reparsed_node(Node* node, Node* location_node) {
    node->flags = context_flags | NodeFlagsReparsed;
    node->loc = location_node->loc;
    override_parent_in_immediate_children(node);
    return node;
}

void finish_mutated_node(Node* node) {
    override_parent_in_immediate_children(node);
    check_commonjs_module_indicator(node);
}

Node* add_transformed_reparse(Node* new_node, Node* old) {
    finish_reparsed_node(new_node, old);
    new_node->flags |= NodeFlagsReparserTransformedLiteral;
    return new_node;
}

Node* check_non_identifier_name(Node* name) {
    if (!name) return nullptr;
    if (Ast::is_identifier(name) && !Scanner::is_valid_identifier(name->as_identifier()->text)) {
        auto err_loc = name->loc;
        if (err_loc.len() == 0) err_loc = new_text_range(name->loc.pos() - 1, name->loc.pos());
        parse_error_at_range(err_loc, Identifier_expected, nullptr);
    }
    return name;
}

void reparse_tags(Node* parent, Slice<Node*> js_doc) {
    for (auto j : js_doc) {
        auto is_last = j == js_doc[len(js_doc) - 1];
        auto tags = j->as_jsdoc()->tags;
        if (!tags) continue;
        for (auto tag : tags->nodes) {
            reparse_unhosted(tag, parent, j);
            if (is_last) reparse_hosted(tag, parent, j);
        }
    }
}

void reparse_unhosted(Node* tag, Node* parent, Node* js_doc) {
    switch (tag->kind) {
        case KindJSDocTypedefTag: case KindJSDocCallbackTag: {
            auto type_expression = tag->type_expression();
            if (!type_expression) break;
            auto full_name = tag->name();
            auto is_namespace = full_name && is_module_declaration(full_name);
            ModifierList* modifiers = is_namespace ? create_export_modifier(tag) : nullptr;
            auto name = get_innermost_name_of_jsdoc_namespace(full_name);
            if (is_jsdoc_typedef_tag(tag)) check_non_identifier_name(name);
            name = factory.deep_clone_reparse(name);
            auto type_parameters = gather_type_parameters(js_doc, true);
            Node* t{};
            switch (type_expression->kind) {
                case KindJSDocTypeExpression: t = factory.deep_clone_reparse(type_expression->type()); break;
                case KindJSDocTypeLiteral: t = reparse_jsdoc_type_literal(type_expression); break;
                case KindJSDocSignature: t = reparse_jsdoc_signature(type_expression, tag, js_doc, tag, nullptr); break;
                default:
                    panic(Str("unexpected type of a typedef or callback tag: ") + kind_string(type_expression->kind));
            }
            auto type_alias =
                factory.make_as<TypeAliasDeclaration>(KindJSTypeAliasDeclaration, modifiers, name, type_parameters, t);
            finish_reparsed_node(type_alias, tag);
            jsdoc_infos.push(JSDocInfo{.parent = type_alias, .js_docs = slice_of<Node*>(js_doc)});
            type_alias->flags |= NodeFlagsHasJSDoc;
            reparse_list.push(wrap_in_jsdoc_namespace(full_name, type_alias, false));
            break;
        }
        case KindJSDocImportTag: {
            auto import_tag = tag->as_jsdoc_import_tag();
            if (!import_tag->import_clause) break;
            auto import_clause = factory.deep_clone_reparse(import_tag->import_clause);
            import_clause->as_import_clause()->phase_modifier = KindTypeKeyword;
            ModifierList* import_modifiers = factory.deep_clone_reparse_modifiers(import_tag->modifiers());
            Node* module_specifier = factory.deep_clone_reparse(import_tag->module_specifier);
            Node* attributes = factory.deep_clone_reparse(import_tag->attributes);
            auto import_declaration = factory.make_as<ImportDeclaration>(KindJSImportDeclaration, import_modifiers,
                                                                         import_clause, module_specifier, attributes);
            finish_reparsed_node(import_declaration, tag);
            reparse_list.push(import_declaration);
            break;
        }
        case KindJSDocOverloadTag:
            if ((is_function_declaration(parent) || is_method_declaration(parent) || is_constructor_declaration(parent))
                && !(parsing_contexts & (4096))) {
                reparse_list.push(reparse_jsdoc_signature(tag->as_jsdoc_overload_tag()->type_expression, parent, js_doc,
                                                          tag, parent->modifiers()));
            }
            break;
    }
}

Node* reparse_jsdoc_signature(Node* js_signature, Node* fun, Node* js_doc, Node* tag, ModifierList* modifiers) {
    Node* signature{};
    auto cloned_modifiers = factory.deep_clone_reparse_modifiers(modifiers);
    switch (fun->kind) {
        case KindFunctionDeclaration:
            signature = factory.make<FunctionDeclaration>(
                cloned_modifiers, nullptr, factory.deep_clone_reparse(check_non_identifier_name(fun->name())), nullptr,
                nullptr, nullptr, nullptr, nullptr);
            break;
        case KindMethodDeclaration:
            signature = factory.make<MethodDeclaration>(
                cloned_modifiers, nullptr, factory.deep_clone_reparse(check_non_identifier_name(fun->name())), nullptr,
                nullptr, nullptr, nullptr, nullptr, nullptr);
            break;
        case KindConstructor:
            signature =
                factory.make<ConstructorDeclaration>(cloned_modifiers, nullptr, nullptr, nullptr, nullptr, nullptr);
            break;
        case KindJSDocCallbackTag:
            signature = factory.make<FunctionTypeNode>(nullptr, nullptr, factory.new_token(KindAnyKeyword));
            break;
        default: panic(Str("Unexpected kind ") + kind_string(fun->kind));
    }
    if (tag->kind != KindJSDocCallbackTag)
        signature->function_like_data()->type_parameters = gather_type_parameters(js_doc, false);
    auto parameters = node_slice_arena.new_slice(0);
    for (auto [pi, param] : enumerate(js_signature->as_jsdoc_signature()->parameters->nodes)) {
        Node* parameter{};
        if (param->kind == KindJSDocThisTag) {
            auto this_tag = param->as_jsdoc_this_tag();
            auto this_ident = finish_reparsed_node(factory.new_identifier("this"), this_tag);
            parameter = factory.make<ParameterDeclaration>(nullptr, nullptr, this_ident, nullptr, nullptr, nullptr);
            if (this_tag->type_expression)
                parameter->as_parameter_declaration()->type =
                    factory.deep_clone_reparse(this_tag->type_expression->type());
        } else if (param->kind == KindJSDocParameterTag || param->kind == KindJSDocPropertyTag) {
            auto jsparam = param->as_jsdoc_parameter_or_property_tag();
            if (is_qualified_name(jsparam->name())) continue;
            Node* dot_dot_dot_token{};
            Node* param_type{};
            if (jsparam->type_expression) {
                if (jsparam->type_expression->type()->kind == KindJSDocVariadicType) {
                    dot_dot_dot_token = finish_reparsed_node(factory.new_token(KindDotDotDotToken), jsparam);
                    auto variadic_type = jsparam->type_expression->type()->as_jsdoc_variadic_type();
                    param_type = reparse_jsdoc_type_literal(variadic_type->type);
                } else {
                    param_type = reparse_jsdoc_type_literal(jsparam->type_expression->type());
                }
            }
            auto name = jsparam->name();
            if (Ast::is_identifier(name) && !Scanner::is_valid_identifier(name->as_identifier()->text)) {
                auto result = Strings::Builder{};
                for (auto [i, ch] : Runes(name->as_identifier()->text))
                    result.write_rune(
                        (i == 0 ? Scanner::is_identifier_start(ch) : Scanner::is_identifier_part(ch)) ? ch : '_');
                if (result.len() == 0) {
                    result.write_rune('_');
                    result.write_string(Strconv::itoa(pi));
                }
                name = add_transformed_reparse(factory.new_identifier(result.string()), name);
            } else {
                name = factory.deep_clone_reparse(name);
            }
            parameter = factory.make<ParameterDeclaration>(nullptr, dot_dot_dot_token, name,
                                                           make_question_if_optional(jsparam), param_type, nullptr);
        }
        finish_reparsed_node(parameter, param);
        parameters.push(parameter);
        reparse_jsdoc_comment(parameter, param);
    }
    signature->function_like_data()->parameters =
        new_node_list(js_signature->as_jsdoc_signature()->parameters->loc, parameters);
    if (auto return_tag = js_signature->as_jsdoc_signature()->type; return_tag && return_tag->type_expression())
        signature->function_like_data()->type = factory.deep_clone_reparse(return_tag->type_expression()->type());
    auto loc = js_signature;
    if (tag->kind == KindJSDocOverloadTag) loc = tag->tag_name();
    finish_reparsed_node(signature, loc);
    return signature;
}

Node* reparse_jsdoc_type_literal(Node* t) {
    if (!t) return nullptr;
    if (t->kind == KindJSDocTypeLiteral) {
        auto jstypeliteral = t->as_jsdoc_type_literal();
        auto is_array_type = jstypeliteral->is_array_type;
        auto properties = node_slice_arena.new_slice(0);
        for (auto prop : jstypeliteral->jsdoc_property_tags) {
            if (prop->kind != KindJSDocPropertyTag && prop->kind != KindJSDocParameterTag) continue;
            auto jsprop = prop->as_jsdoc_parameter_or_property_tag();
            auto name = prop->name();
            if (name->kind == KindQualifiedName) name = name->as_qualified_name()->right;
            if (Ast::is_identifier(name) && !Scanner::is_valid_identifier(name->as_identifier()->text))
                name = add_transformed_reparse(factory.new_string_literal(name->as_identifier()->text, TokenFlagsNone),
                                               name);
            else name = factory.deep_clone_reparse(name);
            auto property = factory.make<PropertySignatureDeclaration>(nullptr, name, make_question_if_optional(jsprop),
                                                                       nullptr, nullptr);
            if (jsprop->type_expression)
                property->as_property_signature_declaration()->type =
                    reparse_jsdoc_type_literal(jsprop->type_expression->type());
            finish_reparsed_node(property, prop);
            properties.push(property);
            reparse_jsdoc_comment(property, prop);
        }
        t = factory.make<TypeLiteralNode>(new_node_list(jstypeliteral->loc, properties));
        if (is_array_type) {
            finish_reparsed_node(t, jstypeliteral->as_node());
            t = factory.make<ArrayTypeNode>(t);
        }
        finish_reparsed_node(t, jstypeliteral->as_node());
        return t;
    }
    return factory.deep_clone_reparse(t);
}

void reparse_jsdoc_comment(Node* node, Node* tag) {
    if (auto comment = tag->comment_list(); comment) {
        auto new_comment = factory.new_node_list(
            Core::map<Node*, Node*>(comment->nodes, [=](Node* a0) -> Node* { return factory.deep_clone_reparse(a0); }));
        new_comment->loc = comment->loc;
        auto prop_jsdoc = factory.make<JSDoc>(new_comment, nullptr);
        finish_reparsed_node(prop_jsdoc, tag);
        prop_jsdoc->parent = node;
        jsdoc_infos.push(JSDocInfo{.parent = node, .js_docs = slice_of<Node*>(prop_jsdoc)});
        node->flags |= NodeFlagsHasJSDoc;
    }
}

NodeList* gather_type_parameters(Node* j, bool typedef_or_callback) {
    Slice<Node*> type_parameters{};
    int pos = -1;
    int end_pos = -1;
    bool first_template = true;
    for (auto tag : j->as_jsdoc()->tags->nodes) {
        if (!typedef_or_callback && (is_jsdoc_typedef_tag(tag) || is_jsdoc_callback_tag(tag))) return nullptr;
        if (!is_jsdoc_template_tag(tag)) continue;
        if (first_template) {
            pos = tag->pos();
            first_template = false;
        }
        end_pos = tag->end();
        auto constraint = tag->as_jsdoc_template_tag()->constraint;
        bool first_type_parameter = true;
        for (auto tp : tag->type_parameters()) {
            Node* reparse{};
            if (constraint && first_type_parameter) {
                ModifierList* modifiers = factory.deep_clone_reparse_modifiers(tp->modifiers());
                Node* name = factory.deep_clone_reparse(check_non_identifier_name(tp->name()));
                Node* type = factory.deep_clone_reparse(constraint->type());
                Node* default_type = factory.deep_clone_reparse(tp->as_type_parameter_declaration()->default_type);
                reparse = factory.make<TypeParameterDeclaration>(modifiers, name, type, nullptr, default_type);
                finish_reparsed_node(reparse, tp);
            } else {
                reparse = factory.deep_clone_reparse(tp);
            }
            if (type_parameters == nullptr) type_parameters = node_slice_arena.new_slice(0);
            type_parameters.push(reparse);
            first_type_parameter = false;
        }
    }
    if (len(type_parameters) == 0) return nullptr;
    else return new_node_list(new_text_range(pos, end_pos), type_parameters);
}

void reparse_hosted(Node* tag, Node* parent, Node* js_doc) {
    switch (tag->kind) {
        case KindJSDocTypeTag: {
            switch (parent->kind) {
                case KindVariableStatement:
                    if (parent->as_variable_statement()->declaration_list) {
                        for (auto declaration : parent->as_variable_statement()
                                                    ->declaration_list->as_variable_declaration_list()
                                                    ->declarations->nodes) {
                            if (!declaration->type() && tag->type_expression()) {
                                declaration->as_mutable()->set_type(
                                    factory.deep_clone_reparse(tag->type_expression()->type()));
                                finish_mutated_node(declaration);
                                return;
                            }
                        }
                    }
                    break;
                case KindVariableDeclaration: case KindExportAssignment: case KindPropertyDeclaration:
                case KindPropertyAssignment: case KindShorthandPropertyAssignment: case KindGetAccessor:
                    if (!parent->type() && tag->type_expression()) {
                        parent->as_mutable()->set_type(factory.deep_clone_reparse(tag->type_expression()->type()));
                        finish_mutated_node(parent);
                        return;
                    }
                    break;
                case KindParameter:
                    if (!parent->type() && tag->type_expression()) {
                        parent->as_mutable()->set_type(reparse_jsdoc_type_literal(tag->type_expression()->type()));
                        finish_mutated_node(parent);
                        return;
                    }
                    break;
                case KindExpressionStatement: {
                    if (parent->expression()->kind == KindBinaryExpression) {
                        auto bin = parent->expression()->as_binary_expression();
                        if (auto kind = get_assignment_declaration_kind(bin->as_node());
                            kind != JSDeclarationKindNone && tag->type_expression()) {
                            bin->as_mutable()->set_type(factory.deep_clone_reparse(tag->type_expression()->type()));
                            finish_mutated_node(bin->as_node());
                            return;
                        }
                    }
                    break;
                }
                case KindReturnStatement: case KindParenthesizedExpression:
                    if (parent->expression() && tag->type_expression()) {
                        parent->as_mutable()->set_expression(make_new_cast(
                            factory.deep_clone_reparse(tag->type_expression()->type()), parent->expression(), true));
                        finish_mutated_node(parent);
                        return;
                    }
                    break;
            }
            if (auto fun = get_function_like_host(parent); fun) {
                auto no_typed_params = every(fun->parameters(), [&](Node* param) { return param->type() == nullptr; });
                if (!fun->type_parameter_list() && !fun->type() && no_typed_params && tag->type_expression()) {
                    fun->function_like_data()->full_signature =
                        factory.deep_clone_reparse(tag->type_expression()->type());
                    finish_mutated_node(fun);
                }
            }
            break;
        }
        case KindJSDocSatisfiesTag: {
            switch (parent->kind) {
                case KindVariableStatement:
                    if (parent->as_variable_statement()->declaration_list) {
                        for (auto declaration : parent->as_variable_statement()
                                                    ->declaration_list->as_variable_declaration_list()
                                                    ->declarations->nodes) {
                            if (declaration->initializer() && tag->type_expression()) {
                                declaration->as_mutable()->set_initializer(
                                    make_new_cast(factory.deep_clone_reparse(tag->type_expression()->type()),
                                                  declaration->initializer(), false));
                                finish_mutated_node(declaration);
                                break;
                            }
                        }
                    }
                    break;
                case KindVariableDeclaration: case KindPropertyDeclaration: case KindPropertyAssignment:
                    if (parent->initializer() && tag->type_expression()) {
                        parent->as_mutable()->set_initializer(make_new_cast(
                            factory.deep_clone_reparse(tag->type_expression()->type()), parent->initializer(), false));
                        finish_mutated_node(parent);
                    }
                    break;
                case KindShorthandPropertyAssignment: {
                    auto shorthand = parent->as_shorthand_property_assignment();
                    if (shorthand->object_assignment_initializer && tag->as_jsdoc_satisfies_tag()->type_expression) {
                        shorthand->object_assignment_initializer = make_new_cast(
                            factory.deep_clone_reparse(tag->as_jsdoc_satisfies_tag()->type_expression->type()),
                            shorthand->object_assignment_initializer, false);
                        finish_mutated_node(parent);
                    }
                    break;
                }
                case KindReturnStatement: case KindParenthesizedExpression: case KindExportAssignment:
                    if (parent->expression() && tag->type_expression()) {
                        parent->as_mutable()->set_expression(make_new_cast(
                            factory.deep_clone_reparse(tag->type_expression()->type()), parent->expression(), false));
                        finish_mutated_node(parent);
                    }
                    break;
                case KindExpressionStatement: {
                    if (parent->expression()->kind == KindBinaryExpression) {
                        auto bin = parent->expression()->as_binary_expression();
                        if (auto kind = get_assignment_declaration_kind(bin->as_node());
                            kind != JSDeclarationKindNone && tag->type_expression()) {
                            bin->right = make_new_cast(factory.deep_clone_reparse(tag->type_expression()->type()),
                                                       bin->right, false);
                            finish_mutated_node(bin->as_node());
                        }
                    }
                    break;
                }
            }
            break;
        }
        case KindJSDocTemplateTag: {
            if (auto fun = get_function_like_host(parent); fun) {
                if (fun->type_parameters() == nullptr && !fun->function_like_data()->full_signature) {
                    fun->function_like_data()->type_parameters = gather_type_parameters(js_doc, false);
                    finish_mutated_node(fun);
                }
            } else if (auto class_ = get_class_like_data(parent); class_ && !class_->type_parameters) {
                class_->type_parameters = gather_type_parameters(js_doc, false);
                finish_mutated_node(parent);
            }
            break;
        }
        case KindJSDocParameterTag: {
            if (auto fun = get_function_like_host(parent); fun && !fun->function_like_data()->full_signature) {
                auto parameter_tag = tag->as_jsdoc_parameter_or_property_tag();
                if (auto [param, ok] = find_matching_parameter(fun, parameter_tag, js_doc); ok) {
                    if (!param->type && parameter_tag->type_expression)
                        param->as_parameter_declaration()->type =
                            reparse_jsdoc_type_literal(parameter_tag->type_expression->type());
                    if (!param->question_token) {
                        if (auto question = make_question_if_optional(parameter_tag); question)
                            param->question_token = question;
                    }
                    finish_mutated_node(param->as_node());
                }
            }
            break;
        }
        case KindJSDocThisTag: {
            if (auto fun = get_function_like_host(parent); fun) {
                auto params = fun->parameters();
                if (len(params) == 0
                    || params[0]->name()->kind != KindThisKeyword && !is_this_identifier(params[0]->name())) {
                    auto this_param = factory.make<ParameterDeclaration>(
                        nullptr, nullptr, factory.new_identifier("this"), nullptr, nullptr, nullptr);
                    if (tag->as_jsdoc_this_tag()->type_expression)
                        this_param->as_parameter_declaration()->type =
                            factory.deep_clone_reparse(tag->as_jsdoc_this_tag()->type_expression->type());
                    finish_reparsed_node(this_param, tag->tag_name());
                    auto new_params = node_slice_arena.new_slice(len(params) + 1).to(0);
                    new_params.push(this_param);
                    new_params.push_all(params);
                    fun->function_like_data()->parameters = new_node_list(fun->parameter_list()->loc, new_params);
                    finish_mutated_node(fun);
                }
            }
            break;
        }
        case KindJSDocReturnTag:
            if (auto fun = get_function_like_host(parent); fun && !fun->function_like_data()->full_signature) {
                if (!fun->type() && tag->type_expression()) {
                    fun->function_like_data()->type = factory.deep_clone_reparse(tag->type_expression()->type());
                    finish_mutated_node(fun);
                }
            }
            break;
        case KindJSDocReadonlyTag: case KindJSDocPrivateTag: case KindJSDocPublicTag: case KindJSDocProtectedTag:
        case KindJSDocOverrideTag: {
            if (parent->kind == KindExpressionStatement) parent = parent->expression();
            switch (parent->kind) {
                case KindMethodDeclaration: case KindGetAccessor: case KindSetAccessor:
                    if (parsing_contexts & (4096)) return;
                    [[fallthrough]];
                case KindPropertyDeclaration: case KindConstructor: case KindBinaryExpression: {
                    Ast::Kind keyword{};
                    switch (tag->kind) {
                        case KindJSDocReadonlyTag: keyword = KindReadonlyKeyword; break;
                        case KindJSDocPrivateTag: keyword = KindPrivateKeyword; break;
                        case KindJSDocPublicTag: keyword = KindPublicKeyword; break;
                        case KindJSDocProtectedTag: keyword = KindProtectedKeyword; break;
                        case KindJSDocOverrideTag: keyword = KindOverrideKeyword; break;
                    }
                    auto modifier = finish_reparsed_node(factory.new_token(keyword), tag);
                    auto nodes = append(parent->modifier_nodes(), modifier);
                    auto loc = parent->modifiers() ? parent->modifiers()->loc : tag->loc;
                    parent->as_mutable()->set_modifiers(new_modifier_list(loc, nodes));
                    finish_mutated_node(parent);
                    break;
                }
            }
            break;
        }
        case KindJSDocImplementsTag: {
            if (auto class_ = get_class_like_data(parent); class_) {
                auto implements_tag = tag->as_jsdoc_implements_tag();
                if (class_->heritage_clauses) {
                    auto implements_clause = Core::find<Node*>(class_->heritage_clauses->nodes, [&](Node* node) {
                        return node->as_heritage_clause()->token == KindImplementsKeyword;
                    });
                    if (implements_clause) {
                        implements_clause->as_heritage_clause()->types->nodes.push(
                            factory.deep_clone_reparse(implements_tag->class_name));
                        finish_mutated_node(implements_clause);
                        return;
                    }
                }
                auto types_list =
                    new_node_list(implements_tag->class_name->loc,
                                  node_slice_arena.new_slice1(factory.deep_clone_reparse(implements_tag->class_name)));
                auto heritage_clause = factory.make<HeritageClause>(KindImplementsKeyword, types_list);
                finish_reparsed_node(heritage_clause, implements_tag->class_name);
                if (!class_->heritage_clauses) {
                    auto heritage_clauses =
                        new_node_list(implements_tag->class_name->loc, node_slice_arena.new_slice1(heritage_clause));
                    class_->heritage_clauses = heritage_clauses;
                } else {
                    class_->heritage_clauses->nodes.push(heritage_clause);
                }
                finish_mutated_node(parent);
            }
            break;
        }
        case KindJSDocAugmentsTag: {
            if (auto class_ = get_class_like_data(parent); class_ && class_->heritage_clauses) {
                auto extends_clause = Core::find<Node*>(class_->heritage_clauses->nodes, [&](Node* node) {
                    return node->as_heritage_clause()->token == KindExtendsKeyword;
                });
                if (extends_clause && len(extends_clause->as_heritage_clause()->types->nodes) == 1) {
                    auto target =
                        extends_clause->as_heritage_clause()->types->nodes[0]->as_expression_with_type_arguments();
                    auto source = tag->class_name()->as_type_reference_node();
                    if (!target->type_arguments && source->NodeWithTypeArgumentsBase::type_arguments
                        && target->expression->kind != KindNullKeyword
                        && (!is_entity_name_expression(target->expression)
                            || is_same_entity_name(target->expression, source->type_name))) {
                        set_reparsed_type_arguments(target, source->NodeWithTypeArgumentsBase::type_arguments);
                    }
                }
            }
            break;
        }
    }
}

void set_reparsed_type_arguments(ExpressionWithTypeArguments* target, NodeList* source) {
    auto type_arguments = node_slice_arena.new_slice(len(source->nodes));
    for (auto [i, type_argument] : enumerate(source->nodes))
        type_arguments[i] = factory.deep_clone_reparse(type_argument);
    target->type_arguments = new_node_list(source->loc, type_arguments);
    finish_mutated_node(target->as_node());
}

Node* make_question_if_optional(JSDocParameterOrPropertyTag* parameter) {
    if (parameter->is_bracketed
        || parameter->type_expression && parameter->type_expression->type()->kind == KindJSDocOptionalType)
        return finish_reparsed_node(factory.new_token(KindQuestionToken), parameter);
    return nullptr;
}

Node* make_new_cast(Node* t, Node* e, bool is_assertion) {
    auto cast = is_assertion ? factory.make<AsExpression>(e, t) : factory.make<SatisfiesExpression>(e, t);
    return finish_node_with_end(cast, e->pos(), e->end());
}

ModifierList* create_export_modifier(Node* location_node) {
    auto export_modifier = finish_reparsed_node(factory.new_token(KindExportKeyword), location_node);
    return new_modifier_list(location_node->loc, node_slice_arena.new_slice1(export_modifier));
}

Node* get_innermost_name_of_jsdoc_namespace(Node* full_name) {
    if (!full_name) return nullptr;
    while (full_name->kind == KindModuleDeclaration) {
        auto body = full_name->as_module_declaration()->BodyBase::body;
        if (!body) return full_name->name();
        full_name = body;
    }
    return full_name;
}

Node* wrap_in_jsdoc_namespace(Node* full_name, Node* statement, bool nested) {
    if (!full_name || !is_module_declaration(full_name)) return statement;
    auto wrapped = wrap_in_jsdoc_namespace(full_name->body(), statement, true);
    auto block = factory.make<ModuleBlock>(new_node_list(full_name->loc, node_slice_arena.new_slice1(wrapped)));
    finish_reparsed_node(block, full_name);
    ModifierList* modifiers = nested ? create_export_modifier(full_name) : nullptr;
    auto result = factory.make<ModuleDeclaration>(modifiers, KindNamespaceKeyword,
                                                  factory.deep_clone_reparse(full_name->name()), nullptr, block);
    finish_reparsed_node(result, full_name);
    return result;
}
