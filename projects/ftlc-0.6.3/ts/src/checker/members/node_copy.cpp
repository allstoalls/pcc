// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Node* reuse_node(Node* node) { return node ? try_reuse_existing_node_helper(node) : nullptr; }

Node* reuse_name(Node* node, bool is_method) {
    auto res = reuse_node(node);
    if (!res) return res;
    auto [text, ok] = try_get_text_of_property_name(res);
    if (!ok) return res;
    auto kind = classify_property_name(text, is_string_literal(res), is_method);
    if (is_identifier(res) && kind == PropertyNameNodeKindIdentifier) return res;
    if (is_string_literal(res) && kind == PropertyNameNodeKindStringLiteral) return res;
    Node* renamed{};
    switch (kind) {
        case PropertyNameNodeKindIdentifier: renamed = f->new_identifier(text); break;
        case PropertyNameNodeKindStringLiteral: renamed = f->new_string_literal(text, TokenFlagsNone); break;
        default: return res;
    }
    e->set_original(renamed, res);
    return set_text_range(renamed, res);
}

Node* reuse_type_node(Node* node) {
    if (!node) return node;
    if (auto reused = reuse_node(node)) return reused;
    ctx->tracker->report_inference_fallback(node);
    return type_to_type_node(get_type_from_type_node(node, false));
}

RecoveryBoundary* create_recovery_boundary() {
    auto bound = create(RecoveryBoundary{
        .ctx = ctx, .old_tracker = ctx->tracker, .old_tracked_symbols = ctx->tracked_symbols,
        .old_encountered_error = ctx->encountered_error, .old_approximate_length = ctx->approximate_length});
    ctx->tracker = new_symbol_tracker_impl(ctx, new_wrapping_tracker(ctx->tracker, bound));
    ctx->tracked_symbols = nullptr;
    return bound;
}

bool finalize_boundary(RecoveryBoundary* bound) {
    ctx->tracker = bound->old_tracker;
    ctx->tracked_symbols = bound->old_tracked_symbols;
    ctx->encountered_error = bound->old_encountered_error;
    ctx->approximate_length = bound->old_approximate_length;
    for (auto f : bound->deferred_reports) f();
    if (bound->had_error) return false;
    for (auto a : bound->tracked_symbols) ctx->tracker->track_symbol(a->symbol, a->enclosing_declaration, a->meaning);
    return true;
}

Node* try_reuse_existing_node_helper(Node* existing) {
    auto bound = create_recovery_boundary();
    auto transformed = get_existing_node_tree_visitor(this, bound)->visit_node(existing);
    if (!finalize_boundary(bound)) return nullptr;
    ctx->approximate_length += existing->loc.end() - existing->loc.pos();
    return transformed;
}

Str get_module_specifier_override(Node* parent, Node* lit) {
    if (ctx->enclosing_file != get_source_file_of_node(lit)) {
        ModuleKind mode = ResolutionModeNone;
        if (parent->as_import_type_node()->attributes)
            tie(mode, ignore) = Node::get_resolution_mode_override(
                parent->as_import_type_node()->attributes->as_import_attributes(), nullptr);
        auto name = lit->text();
        auto original_name = name;
        auto node_symbol = try_get_resolved_symbol_from_type_node(parent);
        SymbolFlags meaning = parent->as_import_type_node()->is_type_of ? SymbolFlagsValue : SymbolFlagsType;
        Symbol* parent_symbol{};
        if (node_symbol
            && ch->is_symbol_accessible(node_symbol, ctx->enclosing_declaration, meaning, false).accessibility
                == Printer::SymbolAccessibilityAccessible) {
            parent_symbol = lookup_symbol_chain(node_symbol, meaning, true)[0];
        }
        if (parent_symbol && is_external_module_symbol(parent_symbol)) {
            name = get_specifier_for_module_symbol(parent_symbol, mode).specifier.as_string();
        } else {
            auto target_file = ch->get_external_module_file_from_declaration(parent);
            if (target_file)
                name =
                    get_specifier_for_module_symbol(target_file->DeclarationBase::symbol, mode).specifier.as_string();
        }
        if (len(name) > 0 && Strings::contains(name, "/node_modules/")) {
            ctx->encountered_error = true;
            ctx->tracker->report(Nodebuilder::ProblemUnsafeImport, name);
        }
        if (name != original_name) return name;
    }
    return "";
}

Node* rewrite_module_specifier(Node* parent, Node* lit) {
    auto new_name = get_module_specifier_override(parent, lit);
    if (len(new_name) == 0) return lit;
    auto res = f->new_string_literal(new_name, TokenFlagsNone);
    e->set_original(res, lit);
    return res;
}

Node* get_enclosing_declaration_ignoring_fake_scope() {
    auto enc = ctx->enclosing_declaration;
    while (enc && links.get(enc)->fake_scope_for_signature_declaration) enc = enc->parent;
    return enc;
}
