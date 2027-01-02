// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
Func<void()> NodeBuilderImpl::add_symbol_type_to_context(Symbol* symbol, Type* t) {
    auto id = get_symbol_id(symbol);
    auto [old_type, old_type_exists] = ctx->enclosing_symbol_types.find(id);
    ctx->enclosing_symbol_types.set(id, t);
    return own([=, this]() mutable {
        if (old_type_exists) ctx->enclosing_symbol_types.set(id, old_type);
        else ctx->enclosing_symbol_types.del(id);
    });
}

Tup2<Slice<Symbol*>, Func<void()>> NodeBuilderImpl::enter_signature_scope(Signature* signature) {
    auto expanded_params = ch->get_expanded_parameters(signature, true)[0];
    return {expanded_params,
            enter_new_scope(signature->declaration_, expanded_params, signature->type_parameters(),
                            signature->parameters, signature->mapper)};
}

Func<void()> NodeBuilderImpl::enter_new_scope(Node* declaration, Slice<Symbol*> expanded_params,
                                              Slice<Type*> type_parameters, Slice<Symbol*> original_parameters,
                                              TypeMapper* mapper) {
    Func<void()> cleanup_context = clone_node_builder_context(ctx);
    Func<void()>& cleanup_params = *create<Func<void()>>();
    Func<void()>& cleanup_type_params = *create<Func<void()>>();
    auto old_enclosing_decl = ctx->enclosing_declaration;
    auto old_mapper = ctx->mapper;
    if (mapper) ctx->mapper = mapper;
    if (ctx->enclosing_declaration && declaration) {
        auto push_fake_scope = [&](Str kind0, Func<void(Func<void(Str, Symbol*)>)> add_all) -> Func<void()> {
            Str& kind = *alloc<Str>(kind0);
            Debug::assert(ctx->enclosing_declaration);
            Node*& existing_fake_scope = *create<Node*>();
            for (Node* node : {+ctx->enclosing_declaration, +ctx->enclosing_declaration->parent}) {
                auto links = node && !existing_fake_scope ? this->links.try_get(node) : nullptr;
                if (links && links->fake_scope_for_signature_declaration
                    && *links->fake_scope_for_signature_declaration == kind)
                    existing_fake_scope = node;
            }
            Debug::assert(!existing_fake_scope || is_block(existing_fake_scope));
            SymbolMap*& locals = *create<SymbolMap*>();
            if (existing_fake_scope) locals = existing_fake_scope->locals();
            if (!locals) locals = new_symbol_table();
            Slice<Str>& new_locals = *alloc<Slice<Str>>(slice_of<Str>());
            Slice<LocalsRecord>& old_locals = *alloc<Slice<LocalsRecord>>(slice_of<LocalsRecord>());
            add_all(own([=, &existing_fake_scope, &locals, &new_locals, &old_locals](Str name, Symbol* symbol) mutable {
                if (existing_fake_scope) {
                    auto [old_symbol, ok] = locals->lookup(name);
                    if (!ok || !old_symbol) new_locals.push(name);
                    else old_locals.push(LocalsRecord{.name = name, .old_symbol = old_symbol});
                }
                locals->set(name, symbol);
            }));
            if (!existing_fake_scope) {
                auto fake_scope = f->make<Ast::Block>(f->new_node_list(slice_of<Node*>()), false);
                this->links.get(fake_scope)->fake_scope_for_signature_declaration = &kind;
                fake_scope->locals_container_data()->locals = locals;
                fake_scope->parent = ctx->enclosing_declaration;
                ctx->enclosing_declaration = fake_scope;
                return nullptr;
            }
            return own([=, &new_locals, &locals, &old_locals]() mutable {
                for (auto s : new_locals) locals->delete_(s);
                for (auto s : old_locals) locals->set(s.name, s.old_symbol);
            });
        };
        if (Core::some(expanded_params, [&](Symbol* p) { return p != nullptr; })) {
            cleanup_params = push_fake_scope(
                "params", own([=, this](Func<void(Str, Symbol*)> add) mutable {
                    for (auto [p_index, param] : enumerate(expanded_params)) {
                        Symbol* original_param =
                            p_index < len(original_parameters) ? original_parameters[p_index] : nullptr;
                        if (original_parameters != nullptr && original_param != param) {
                            if (original_param) add(original_param->name(), original_param);
                        } else if (!Core::some(param->declarations(), [&](Node* d) -> bool {
                                       auto bind_names = [&](this auto& bind_names, Node* pattern) -> void {
                                           for (auto element : pattern->elements()) {
                                               if (is_omitted_expression(element)) continue;
                                               if (element->name() && is_binding_pattern(element->name()))
                                                   bind_names(element->name());
                                               else if (auto symbol = ch->get_symbol_of_declaration(element))
                                                   add(symbol->name(), symbol);
                                           }
                                       };
                                       if (!is_parameter_declaration(d) || !d->name() || !is_binding_pattern(d->name()))
                                           return false;
                                       bind_names(d->name());
                                       return true;
                                   })) {
                            add(param->name(), param);
                        }
                    }
                }));
        }
        if ((ctx->flags & Nodebuilder::FlagsGenerateNamesForShadowedTypeParams)
            && Core::some(type_parameters, [&](Type* p) { return p != nullptr; })) {
            cleanup_type_params =
                push_fake_scope("typeParams", own([=, this](Func<void(Str, Symbol*)> add) mutable {
                                    for (auto type_param : type_parameters)
                                        if (type_param)
                                            add(type_parameter_to_name(type_param)->text, type_param->symbol_);
                                }));
        }
    }
    return own([=, &cleanup_params, &cleanup_type_params, this]() mutable {
        if (cleanup_params != nullptr) cleanup_params();
        if (cleanup_type_params != nullptr) cleanup_type_params();
        cleanup_context();
        ctx->enclosing_declaration = old_enclosing_decl;
        ctx->mapper = old_mapper;
    });
}

NodeBuilderImpl* new_node_builder_impl(Checker* ch, Printer::EmitContext* e) {
    auto b = create(NodeBuilderImpl{
        .f = e->factory, .ch = ch, .e = e,
        .pc = PseudoChecker::new_pseudo_checker(ch->strict_null_checks, ch->exact_optional_property_types)});
    b->clone_binding_name_visitor = new_node_visitor(
        own([=](Node* a0) mutable -> Node* { return b->clone_binding_name(a0); }), b->f, NodeVisitorHooks{});
    return b;
}

Func<void()> NodeBuilderImpl::save_restore_flags() {
    auto flags = ctx->flags;
    auto internal_flags = ctx->internal_flags;
    return own([=, this]() mutable {
        ctx->flags = flags;
        ctx->internal_flags = internal_flags;
    });
}

Node* TypeAlias::to_type_reference_node(NodeBuilderImpl* b) {
    Node* alias_name = b->symbol_to_entity_name_node(TypeAlias::symbol(this));
    NodeList* type_arguments = b->map_to_type_nodes(TypeAlias::type_arguments(this), false);
    return b->f->make<TypeReferenceNode>(alias_name, type_arguments);
}

void NodeBuilder::enter_context(Node* enclosing_declaration, Nodebuilder::Flags flags,
                                Nodebuilder::InternalFlags internal_flags, Nodebuilder::SymbolTracker* tracker) {
    ctx_stack.push(impl->ctx);
    impl->ctx = create(NodeBuilderContext{
        .host = impl->ch->program, .flags = flags, .internal_flags = internal_flags,
        .enclosing_declaration = enclosing_declaration,
        .enclosing_file = get_source_file_of_node(enclosing_declaration), .infer_type_parameters = make_slice<Type*>(0),
        .symbol_depth = make_map<CompositeSymbolIdentity, int>(), .tracked_symbols = make_slice<TrackedSymbolArgs*>(0),
        .reverse_mapped_stack = make_slice<Symbol*>(0), .enclosing_symbol_types = make_map<SymbolId, Type*>(),
        .remapped_symbol_references = make_map<SymbolId, Symbol*>()});
    impl->ctx->tracker = new_symbol_tracker_impl(impl->ctx, tracker);
}

bool NodeBuilder::exit_context() {
    if (impl->ctx->truncating && (impl->ctx->flags & Nodebuilder::FlagsNoTruncation))
        impl->ctx->tracker->report(Nodebuilder::ProblemTruncation);
    auto failed = impl->ctx->encountered_error;
    impl->ctx = ctx_stack[len(ctx_stack) - 1];
    ctx_stack.pop();
    return !failed;
}

NodeBuilder* new_node_builder(Checker* ch) {
    return create(NodeBuilder{.impl = new_node_builder_impl(ch, Printer::new_emit_context())});
}

}
