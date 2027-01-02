// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
FileIncludeReason* new_referenced_file_include_reason(FileIncludeKind kind, PathKey file, int index,
                                                      SyntheticImportKind synthetic) {
    return create(FileIncludeReason{
        .kind = kind,
        .referenced_file = create(ReferencedFileData{.file = file, .index = index, .synthetic = synthetic})});
}

Str ReferenceFileLocation::text() {
    if (node)
        if (!node_is_synthesized(node))
            return file->text().sub(Scanner::skip_trivia(file->text(), node->loc.pos()), node->end());
        else return Fmt::sprintf("\"%s\"", Args(node->text()));
    else return file->text().sub(ref->pos(), ref->end());
}

Diagnostic* ReferenceFileLocation::diagnostic_at(Message* message, Slice<Any> args) {
    if (node) return TsOptions::create_diagnostic_for_node_in_source_file(file, node, message, args);
    else return new_diagnostic(file, static_cast<TextRange&>((*ref)), message, args);
}

bool FileIncludeReason::is_referenced_file(FileIncludeReason* r) {
    return r && r->kind <= file_include_kind_lib_reference_directive;
}

ReferenceFileLocation* FileIncludeReason::get_referenced_location(Program* program) {
    auto ref = referenced_file;
    auto file = program->get_source_file_by_path(ref->file);
    switch (kind) {
        case file_include_kind_import: {
            Node* specifier{};
            auto is_synthetic = ref->synthetic != SyntheticImportNone;
            if (ref->synthetic == SyntheticImportHelpers) {
                specifier = program->result_of(ref->file).import_helpers_import_specifier;
            } else if (ref->synthetic == SyntheticImportJSXRuntime) {
                specifier = program->result_of(ref->file).jsx_runtime_import_specifier->specifier;
            } else if (ref->index < len(file->imports())) {
                specifier = file->imports()[ref->index];
            } else {
                auto aug_index = len(file->imports());
                for (auto imp : file->module_augmentations) {
                    if (imp->kind == KindStringLiteral) {
                        if (aug_index == ref->index) {
                            specifier = imp;
                            break;
                        }
                        ++aug_index;
                    }
                }
            }
            auto resolution = program->get_resolved_module_from_module_specifier(file, specifier);
            return create(ReferenceFileLocation{
                .file = file, .node = specifier, .package_id = resolution->package_id, .is_synthetic = is_synthetic});
        }
        case file_include_kind_reference_file:
            return create(ReferenceFileLocation{.file = file, .ref = file->referenced_files[ref->index]});
        case file_include_kind_type_reference_directive:
            return create(ReferenceFileLocation{.file = file, .ref = file->type_reference_directives[ref->index]});
        case file_include_kind_lib_reference_directive:
            return create(ReferenceFileLocation{.file = file, .ref = file->lib_reference_directives[ref->index]});
        default: panic(Fmt::sprintf("unknown reason: %v", Args(kind)));
    }
}

Diagnostic* FileIncludeReason::to_diagnostic(Program* program, bool relative_file_name,
                                             RootedDirectoryPath relative_to) {
    auto key = IncludeReasonDiagnosticKey{
        .reason = this, .relative_file_name = relative_file_name, .relative_to = relative_to};
    if (auto [diagnostic, ok] = program->include_processor.reason_diagnostics.load(key); ok) return diagnostic;
    auto diagnostic = compute_diagnostic(program, [&](RootedFilePath file_name) -> Str {
        if (relative_file_name) {
            if (auto [relative_path, ok] = relative_path_from_directory(relative_to, file_name); ok)
                return relative_path.as_string();
        }
        return file_name.as_string();
    });
    tie(diagnostic, ignore) = program->include_processor.reason_diagnostics.load_or_store(key, diagnostic);
    return diagnostic;
}

Diagnostic* FileIncludeReason::compute_diagnostic(Program* program, Func<Str(RootedFilePath)> to_file_name) {
    if (FileIncludeReason::is_referenced_file(this)) return compute_reference_file_diagnostic(program, to_file_name);
    switch (kind) {
        case file_include_kind_root_file: {
            auto config = program->opts.config;
            if (config->config_file) {
                auto file_name = config->file_names()[index];
                if (auto matched_file_spec = config->get_matched_file_spec(file_name); matched_file_spec != "") {
                    return new_compiler_diagnostic(Part_of_files_list_in_tsconfig_json,
                                                   Args(matched_file_spec, to_file_name(file_name)));
                }
                auto [matched_include_spec, is_default_include_spec] = config->get_matched_include_spec(file_name);
                if (matched_include_spec != "" && is_default_include_spec) {
                    return new_compiler_diagnostic(Matched_by_default_include_pattern_Asterisk_Asterisk_Slash_Asterisk,
                                                   nullptr);
                }
                if (matched_include_spec != "") {
                    return new_compiler_diagnostic(
                        Matched_by_include_pattern_0_in_1,
                        Args(matched_include_spec, to_file_name(TsOptions::ParsedCommandLine::config_name(config))));
                }
            }
            return new_compiler_diagnostic(Root_file_specified_for_compilation, nullptr);
        }
        case file_include_kind_automatic_type_directive_file: {
            auto [type_reference, package_id] = *automatic_type_directive;
            if (package_id.name == "") {
                return new_compiler_diagnostic(program->options()->uses_wildcard_types()
                                                   ? Entry_point_for_implicit_type_library_0
                                                   : Entry_point_of_type_library_0_specified_in_compilerOptions,
                                               Args(type_reference));
            }
            return new_compiler_diagnostic(
                program->options()->uses_wildcard_types()
                    ? Entry_point_for_implicit_type_library_0_with_packageId_1
                    : Entry_point_of_type_library_0_specified_in_compilerOptions_with_packageId_1,
                Args(type_reference, package_id.string()));
        }
        case file_include_kind_lib_file:
            if (!is_default_lib)
                return new_compiler_diagnostic(Library_0_specified_in_compilerOptions,
                                               Args(program->options()->lib[index]));
            if (auto target = script_target_string(program->options()->get_emit_script_target()); target != "")
                return new_compiler_diagnostic(Default_library_for_target_0, Args(target));
            return new_compiler_diagnostic(Default_library, nullptr);
        default: panic(Fmt::sprintf("unknown reason: %v", Args(kind)));
    }
}

Diagnostic* FileIncludeReason::compute_reference_file_diagnostic(Program* program,
                                                                 Func<Str(RootedFilePath)> to_file_name) {
    auto location = program->include_processor.get_reference_location(this, program);
    auto text = location->text();
    auto file_name = to_file_name(location->file->file_name());
    auto explain = [&](Message* message, Message* with_package_id) {
        if (location->package_id.name == "") return new_compiler_diagnostic(message, Args(text, file_name));
        return new_compiler_diagnostic(with_package_id, Args(text, file_name, location->package_id.string()));
    };
    switch (kind) {
        case file_include_kind_import:
            if (!location->is_synthetic)
                return explain(Imported_via_0_from_file_1, Imported_via_0_from_file_1_with_packageId_2);
            if (referenced_file->synthetic == SyntheticImportHelpers)
                return explain(
                    Imported_via_0_from_file_1_to_import_importHelpers_as_specified_in_compilerOptions,
                    Imported_via_0_from_file_1_with_packageId_2_to_import_importHelpers_as_specified_in_compilerOptions);
            return explain(Imported_via_0_from_file_1_to_import_jsx_and_jsxs_factory_functions,
                           Imported_via_0_from_file_1_with_packageId_2_to_import_jsx_and_jsxs_factory_functions);
        case file_include_kind_reference_file: return explain(Referenced_via_0_from_file_1, nullptr);
        case file_include_kind_type_reference_directive:
            return explain(Type_library_referenced_via_0_from_file_1,
                           Type_library_referenced_via_0_from_file_1_with_packageId_2);
        case file_include_kind_lib_reference_directive: return explain(Library_referenced_via_0_from_file_1, nullptr);
        default: panic(Fmt::sprintf("unknown reason: %v", Args(kind)));
    }
}

Diagnostic* FileIncludeReason::to_related_info(Program* program) {
    if (FileIncludeReason::is_referenced_file(this)) return compute_reference_file_related_info(program);
    auto config = program->opts.config;
    if (!config->config_file) return nullptr;
    auto config_source = config->config_file->source_file;
    auto options = program->options();
    auto options_syntax = program->include_processor.get_compiler_options_object_literal_syntax(program);
    auto related_at = [&](Node* node, Message* message) -> Diagnostic* {
        return node ? TsOptions::create_diagnostic_for_node_in_source_file(config_source, node, message, nullptr)
                    : nullptr;
    };
    switch (kind) {
        case file_include_kind_root_file: {
            auto file_name = config->file_names()[index];
            if (auto matched_file_spec = config->get_matched_file_spec(file_name); matched_file_spec != "")
                return related_at(
                    TsOptions::get_ts_config_prop_array_element_value(config_source, "files", matched_file_spec),
                    File_is_matched_by_files_list_specified_here);
            if (auto [matched_include_spec, is_default_include_spec] = config->get_matched_include_spec(file_name);
                matched_include_spec != "" && !is_default_include_spec)
                return related_at(
                    TsOptions::get_ts_config_prop_array_element_value(config_source, "include", matched_include_spec),
                    File_is_matched_by_include_pattern_specified_here);
            return nullptr;
        }
        case file_include_kind_automatic_type_directive_file:
            if (options->uses_wildcard_types()) return nullptr;
            return related_at(TsOptions::get_options_syntax_by_array_element_value(
                                  options_syntax, "types", automatic_type_directive->type_reference),
                              File_is_entry_point_of_type_library_specified_here);
        case file_include_kind_lib_file:
            if (!is_default_lib)
                return related_at(
                    TsOptions::get_options_syntax_by_array_element_value(options_syntax, "lib", options->lib[index]),
                    File_is_library_specified_here);
            if (auto target = script_target_string(options->get_emit_script_target()); target != "")
                return related_at(
                    TsOptions::for_each_property_assignment<Node>(
                        options_syntax, "target",
                        TsOptions::get_callback_for_finding_property_assignment_by_value(target), nullptr),
                    File_is_default_library_for_target_specified_here);
            return nullptr;
        default: panic(Fmt::sprintf("unknown reason: %v", Args(kind)));
    }
}

Diagnostic* FileIncludeReason::compute_reference_file_related_info(Program* program) {
    auto reference_location = program->include_processor.get_reference_location(this, program);
    if (reference_location->is_synthetic) return nullptr;
    switch (kind) {
        case file_include_kind_import:
            return reference_location->diagnostic_at(File_is_included_via_import_here, nullptr);
        case file_include_kind_reference_file:
            return reference_location->diagnostic_at(File_is_included_via_reference_here, nullptr);
        case file_include_kind_type_reference_directive:
            return reference_location->diagnostic_at(File_is_included_via_type_library_reference_here, nullptr);
        case file_include_kind_lib_reference_directive:
            return reference_location->diagnostic_at(File_is_included_via_library_reference_here, nullptr);
        default: panic(Fmt::sprintf("unknown reason: %v", Args(kind)));
    }
}

}
