// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Checker {
SymbolTrackerImpl* new_symbol_tracker_impl(NodeBuilderContext* context, Nodebuilder::SymbolTracker* tracker) {
    while (tracker != nullptr) {
        auto [t, ok] = as_ok<SymbolTrackerImpl*>(tracker);
        if (!ok) break;
        tracker = t->inner;
    }
    return build<SymbolTrackerImpl>([&](SymbolTrackerImpl& o_) {
        o_.context = context;
        o_.inner = tracker;
        o_.disable_track_symbol = false;
    });
}

bool SymbolTrackerImpl::track_symbol(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning) {
    if (!disable_track_symbol) {
        if (inner != nullptr && inner->track_symbol(symbol, enclosing_declaration, meaning)) {
            context->reported_diagnostic = true;
            return true;
        }
        if (!(symbol->flags() & SymbolFlagsTypeParameter)) {
            context->tracked_symbols.push(create(TrackedSymbolArgs{
                .symbol = symbol, .enclosing_declaration = enclosing_declaration, .meaning = meaning}));
        }
    }
    return false;
}

void SymbolTrackerImpl::report(Nodebuilder::Problem problem, Str name, Str symbol_name) {
    context->reported_diagnostic = true;
    if (inner) inner->report(problem, name, symbol_name);
}

void SymbolTrackerImpl::report_inference_fallback(Node* node) {
    if (inner) inner->report_inference_fallback(node);
}

Func<void()> clone_node_builder_context(NodeBuilderContext* context) {
    Func<void()> restore_names = context->type_parameter_names.enter_scope();
    Func<void()> restore_names_by_text = context->type_parameter_names_by_text.enter_scope();
    Func<void()> restore_names_by_text_next_name_count =
        context->type_parameter_names_by_text_next_name_count.enter_scope();
    Func<void()> restore_symbol_list = context->type_parameter_symbol_list.enter_scope();
    return own([=]() mutable {
        restore_names();
        restore_names_by_text();
        restore_names_by_text_next_name_count();
        restore_symbol_list();
    });
}

Slice<Node*> get_access_stack(Node* ref) {
    Slice<Node*> ids{};
    auto visit = [&](this auto& visit, Node* name) -> void {
        if (is_qualified_name(name)) visit(name->as_qualified_name()->left);
        ids.push(get_last_identifier_of_entity_name(name));
    };
    visit(ref->as_type_reference_node()->type_name);
    return ids;
}

bool is_class_instance_side(Checker* c, Type* t) {
    return t->symbol_ && (t->symbol_->flags() & SymbolFlagsClass)
        && (t == c->get_declared_type_of_class_or_interface(t->symbol_)
            || (t->flags_ & TypeFlagsObject) && (t->object_flags_ & ObjectFlagsIsClassInstanceClone));
}

bool is_identifier_type_reference(Node* node) {
    return is_type_reference_node(node) && is_identifier(node->as_type_reference_node()->type_name);
}

bool types_are_same_reference(Type* a, Type* b) {
    return a == b || a->symbol_ && a->symbol_ == b->symbol_ || a->alias && a->alias == b->alias;
}

bool can_use_property_access(Str name) {
    if (len(name) == 0) return false;
    if (Strings::has_prefix(name, "#"))
        return len(name) > 1 && Scanner::is_identifier_text(name.from(1), LanguageVariantStandard);
    return Scanner::is_identifier_text(name, LanguageVariantStandard);
}

bool starts_with_single_or_double_quote(Str str) {
    return Strings::has_prefix(str, "'") || Strings::has_prefix(str, "\"");
}

bool starts_with_square_bracket(Str str) { return Strings::has_prefix(str, "["); }

bool is_default_binding_context(Node* location) {
    return location->kind == KindSourceFile || is_ambient_module(location);
}

bool can_have_module_specifier(Node* node) {
    if (!node) return false;
    return is_any<KindVariableDeclaration, KindBindingElement, KindImportDeclaration, KindExportDeclaration,
                  KindImportEqualsDeclaration, KindImportClause, KindNamespaceExport, KindNamespaceImport,
                  KindExportSpecifier, KindImportSpecifier, KindImportType>(node->kind);
}

Node* try_get_module_specifier_from_declaration(Node* node) {
    auto res = try_get_module_specifier_from_declaration_worker(node);
    if (!res || !is_string_literal(res)) return nullptr;
    return res;
}

Node* try_get_module_specifier_from_declaration_worker(Node* node) {
    switch (node->kind) {
        case KindVariableDeclaration: case KindBindingElement: {
            auto module_call = find_ancestor(
                node->initializer(), [&](Node* node) { return is_require_call(node, true) || is_import_call(node); });
            if (!module_call) return nullptr;
            return module_call->arguments()[0];
        }
        case KindImportDeclaration: case KindExportDeclaration:
        case KindJSDocImportTag: return node->module_specifier();
        case KindImportEqualsDeclaration: {
            auto ref = node->as_import_equals_declaration()->module_reference;
            if (ref->kind != KindExternalModuleReference) return nullptr;
            return ref->expression();
        }
        case KindImportClause: case KindNamespaceExport: return node->parent->module_specifier();
        case KindNamespaceImport: case KindExportSpecifier: return node->parent->parent->module_specifier();
        case KindImportSpecifier: return node->parent->parent->parent->module_specifier();
        case KindImportType:
            if (is_literal_import_type_node(node))
                return node->as_import_type_node()->argument->as_literal_type_node()->literal;
            return nullptr;
        default: Debug::assert_never(Any(node), nullptr); return nullptr;
    }
}

Node* get_effective_parameter_declaration(Symbol* symbol) {
    if (auto parameter_declaration = get_declaration_of_kind(symbol, KindParameter)) return parameter_declaration;
    if (!(symbol->flags() & SymbolFlagsTransient)) return get_declaration_of_kind(symbol, KindJSDocParameterTag);
    return nullptr;
}

Slice<Slice<Symbol*>> Checker::get_expanded_parameters(Signature* sig, bool skip_union_expanding) {
    if (signature_has_rest_parameter(sig)) {
        auto rest_index = len(sig->parameters) - 1;
        auto rest_symbol = sig->parameters[rest_index];
        auto rest_type = get_type_of_symbol(rest_symbol);
        auto get_uniq_associated_names_from_tuple_type = [&](Type* t, Symbol* rest_symbol) -> Slice<Str> {
            auto names = map_index<TupleElementInfo, Str>(
                t->target()->as_tuple_type()->element_infos,
                [&](TupleElementInfo info, int i) -> Str { return get_tuple_element_label(info, rest_symbol, i); });
            if (len(names) > 0) {
                auto duplicates = slice_of<int>();
                auto unique_names = make_map<Str, bool>();
                for (auto [i, name] : enumerate(names))
                    if (unique_names.has(name)) duplicates.push(i);
                    else unique_names.set(name, true);
                auto counters = make_map<Str, int>();
                for (auto i : duplicates) {
                    auto [counter, ok] = counters.find(names[i]);
                    if (!ok) counter = 1;
                    auto name = Fmt::sprintf("%s_%d", Args(names[i], counter));
                    while (unique_names.has(name)) name = Fmt::sprintf("%s_%d", Args(names[i], ++counter));
                    unique_names.set(name, true);
                    names[i] = name;
                    counters.set(names[i], counter + 1);
                }
            }
            return names;
        };
        auto expand_signature_parameters_with_tuple_members = [&](Type* rest_type, int rest_index,
                                                                  Symbol* rest_symbol) -> Slice<Symbol*> {
            auto element_types = get_type_arguments(rest_type);
            auto associated_names = get_uniq_associated_names_from_tuple_type(rest_type, rest_symbol);
            auto rest_params = map_index<Type*, Symbol*>(element_types, [&](Type* t, int i) -> Symbol* {
                auto name = associated_names[i];
                auto flags = rest_type->target()->as_tuple_type()->element_infos[i].flags;
                CheckFlags check_flags{};
                if (flags & ElementFlagsVariable) check_flags = CheckFlagsRestParameter;
                else if (flags & ElementFlagsOptional) check_flags = CheckFlagsOptionalParameter;
                auto symbol = new_symbol_ex(SymbolFlagsFunctionScopedVariable, name, check_flags);
                auto links = value_symbol_links.get(symbol);
                links->resolved_type = flags & ElementFlagsRest ? create_array_type(t) : t;
                return symbol;
            });
            return concatenate(sig->parameters.sub(0, rest_index), rest_params);
        };
        if (is_tuple_type(rest_type)) {
            return slice_of<Slice<Symbol*>>(
                expand_signature_parameters_with_tuple_members(rest_type, rest_index, rest_symbol));
        } else if (!skip_union_expanding && (rest_type->flags_ & TypeFlagsUnion)
                   && every<Type*>(rest_type->as_union_type()->types_, is_tuple_type)) {
            return Core::map<Type*, Slice<Symbol*>>(rest_type->as_union_type()->types_, [&](Type* t) -> Slice<Symbol*> {
                return expand_signature_parameters_with_tuple_members(t, rest_index, rest_symbol);
            });
        }
    }
    return slice_of<Slice<Symbol*>>(sig->parameters);
}

bool has_type_annotation(Node* declaration) {
    return declaration && declaration->type() && !is_type_or_js_type_alias_declaration(declaration);
}

PropertyNameNodeKind classify_property_name(Str name, bool string_named, bool is_method) {
    if (is_method && name == "new") return PropertyNameNodeKindStringLiteral;
    if (Scanner::is_identifier_text(name, LanguageVariantStandard)) return PropertyNameNodeKindIdentifier;
    return !string_named && JsNum::is_numeric_literal_name(name) && JsNum::from_string(name) >= 0
        ? PropertyNameNodeKindNumericLiteral
        : PropertyNameNodeKindStringLiteral;
}

Symbol* get_type_alias_for_type_literal(Checker* c, Type* t) {
    if (t->symbol_ && (t->symbol_->flags() & SymbolFlagsTypeLiteral) && t->symbol_->declarations() != nullptr) {
        auto node = walk_up_parenthesized_types(t->symbol_->declarations()[0]->parent);
        if (is_type_alias_declaration(node)) return c->get_symbol_of_declaration(node);
    }
    return nullptr;
}

struct RecoveryBoundary {
    P<NodeBuilderContext> ctx{};
    bool had_error{};
    Slice<Func<void()>> deferred_reports{};
    P<Nodebuilder::SymbolTracker> old_tracker{};
    Slice<TrackedSymbolArgs*> old_tracked_symbols{};
    Slice<TrackedSymbolArgs*> tracked_symbols{};
    bool old_encountered_error{};
    int old_approximate_length{};
    void mark_error(Func<void()> f) {
        had_error = true;
        if (f != nullptr) deferred_reports.push(f);
    }

    OriginalRecoveryScopeState start_recovery_scope() {
        return OriginalRecoveryScopeState{.tracked_symbols_top = len(ctx->tracked_symbols),
                                          .unreported_errors_top = len(deferred_reports),
                                          .had_error = had_error};
    }

    void end_recovery_scope(OriginalRecoveryScopeState state) {
        had_error = state.had_error;
        ctx->tracked_symbols = ctx->tracked_symbols.sub(0, state.tracked_symbols_top);
        deferred_reports = deferred_reports.sub(0, state.unreported_errors_top);
    }
};

struct WrappingTracker : Nodebuilder::SymbolTracker {
    P<Nodebuilder::SymbolTracker> wrapped{};
    P<RecoveryBoundary> bound{};
    void report_inference_fallback(Node* node) { wrapped->report_inference_fallback(node); }

    void report(Nodebuilder::Problem problem, Str name, Str symbol_name) {
        if (problem == Nodebuilder::ProblemTruncation) return wrapped->report(problem);
        bound->mark_error(own([=, this]() mutable { wrapped->report(problem, name, symbol_name); }));
    }

    bool track_symbol(Symbol* symbol, Node* enclosing_declaration, SymbolFlags meaning) {
        bound->tracked_symbols.push(create(
            TrackedSymbolArgs{.symbol = symbol, .enclosing_declaration = enclosing_declaration, .meaning = meaning}));
        return false;
    }
};

WrappingTracker* new_wrapping_tracker(Nodebuilder::SymbolTracker* inner, RecoveryBoundary* bound) {
    return build<WrappingTracker>([&](WrappingTracker& o_) {
        o_.wrapped = inner;
        o_.bound = bound;
    });
}

bool is_structural_pseudo_type(PseudoChecker::PseudoType* t) {
    switch (t->kind) {
        case PseudoChecker::PseudoTypeKindObjectLiteral: case PseudoChecker::PseudoTypeKindTuple:
        case PseudoChecker::PseudoTypeKindSingleCallSignature: return true;
        case PseudoChecker::PseudoTypeKindMaybeConstLocation: {
            auto d = t->as<PseudoChecker::PseudoTypeMaybeConstLocation>();
            return is_structural_pseudo_type(d->const_type) || is_structural_pseudo_type(d->regular_type);
        }
    }
    return false;
}

struct NodeBuilderImpl {
    P<NodeFactory> f{};
    P<Checker> ch{};
    P<Printer::EmitContext> e{};
    P<PseudoChecker::PseudoChecker> pc{};
    LinkStore<Node*, NodeBuilderLinks> links{};
    LinkStore<Symbol*, NodeBuilderSymbolLinks> symbol_links{};
    P<NodeBuilderContext> ctx{};
    P<NodeVisitor> clone_binding_name_visitor{};
    Func<void()> save_restore_flags();
    Node* new_string_literal(Str text) { return new_string_literal_ex(text, false); }
    Func<void()> add_symbol_type_to_context(Symbol* symbol, Type* t);
    Tup2<Slice<Symbol*>, Func<void()>> enter_signature_scope(Signature* signature);
    Func<void()> enter_new_scope(Node* declaration, Slice<Symbol*> expanded_params, Slice<Type*> type_parameters,
                                 Slice<Symbol*> original_parameters, TypeMapper* mapper);
#include "checker/members/node_builder.cpp"
#include "checker/members/node_copy.cpp"
#include "checker/members/pseudo_type_node_builder.cpp"
};

}
