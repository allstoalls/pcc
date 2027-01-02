// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Ast {
ExternalModuleIndicatorOptions get_external_module_indicator_options(RootedFilePath file_name, CompilerOptions* options,
                                                                     SourceFileMetaData metadata) {
    if (file_name.is_declaration_file()) return ExternalModuleIndicatorOptions{};
    switch (options->get_emit_module_detection_kind()) {
        case ModuleDetectionKindForce: return ExternalModuleIndicatorOptions{.force = true};
        case ModuleDetectionKindLegacy: return ExternalModuleIndicatorOptions{};
        case ModuleDetectionKindAuto:
            return ExternalModuleIndicatorOptions{
                .jsx = options->jsx == JsxEmitReactJSX || options->jsx == JsxEmitReactJSXDev,
                .force = is_file_forced_to_be_module_by_format(file_name, options, metadata)};
        default: return ExternalModuleIndicatorOptions{};
    }
}

bool is_file_forced_to_be_module_by_format(RootedFilePath file_name, CompilerOptions* options,
                                           SourceFileMetaData metadata) {
    if (get_implied_node_format_for_emit_worker(file_name, options->get_emit_module_kind(), metadata)
            == ModuleKindESNext
        || file_name.extension_is_one_of(is_file_forced_to_be_module_by_format_extensions)) {
        return true;
    }
    return false;
}

void set_external_module_indicator(SourceFile* file, ExternalModuleIndicatorOptions opts) {
    file->external_module_indicator = get_external_module_indicator(file, opts);
}

Node* get_external_module_indicator(SourceFile* file, ExternalModuleIndicatorOptions opts) {
    if (file->script_kind == ScriptKindJSON) return nullptr;
    if (auto node = is_file_probably_external_module(file); node) return node;
    if (file->is_declaration_file) return nullptr;
    if (opts.jsx) {
        if (auto node = is_file_module_from_using_jsx_tag(file); node) return node;
    }
    if (opts.force) return file->as_node();
    return nullptr;
}

Node* is_file_probably_external_module(SourceFile* source_file) {
    for (auto statement : source_file->statements->nodes)
        if (is_an_external_module_indicator_node(statement)) return statement;
    return get_import_meta_if_necessary(source_file);
}

bool is_an_external_module_indicator_node(Node* node) {
    return has_syntactic_modifier(node, ModifierFlagsExport)
        || is_import_equals_declaration(node)
        && is_external_module_reference(node->as_import_equals_declaration()->module_reference)
        || is_import_declaration(node) || is_export_assignment(node) || is_export_declaration(node);
}

Node* get_import_meta_if_necessary(SourceFile* source_file) {
    if (source_file->as_node()->flags & NodeFlagsPossiblyContainsImportMeta)
        return find_child_node(source_file->as_node(), is_import_meta);
    return nullptr;
}

Node* find_child_node(Node* root, Func<bool(Node*)> check) {
    Node* result{};
    auto visit = [&](this auto& visit, Node* node) -> bool {
        if (check(node)) {
            result = node;
            return true;
        }
        return node->for_each_child(visit);
    };
    visit(root);
    return result;
}

Node* is_file_module_from_using_jsx_tag(SourceFile* file) { return walk_tree_for_jsx_tags(file->as_node()); }

Node* walk_tree_for_jsx_tags(Node* node) {
    Node* found{};
    auto visitor = [&](this auto& visitor, Node* node) -> bool {
        if (found) return true;
        if (is_jsx_opening_like_element(node) || is_jsx_fragment(node)) {
            found = node;
            return true;
        }
        return node->for_each_child(visitor);
    };
    visitor(node);
    return found;
}

}
