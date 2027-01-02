// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
DiagnosticsCollection* IncludeProcessor::get_diagnostics(Program* p) {
    computed_diagnostics_once.run([&]() {
        computed_diagnostics = create<DiagnosticsCollection>();
        for (auto d : p->processing_diagnostics) computed_diagnostics->add(d->to_diagnostic(p));
        auto add_all = [&](const auto& resolutions) {
            for (auto [_, resolved] : resolutions)
                for (auto diag : resolved->resolution_diagnostics) computed_diagnostics->add(diag);
        };
        for (auto result : p->results)
            if (result->has_diagnostics)
                add_all(result->resolutions_in_file), add_all(result->type_resolutions_in_file);
    });
    return computed_diagnostics;
}

ReferenceFileLocation* IncludeProcessor::get_reference_location(FileIncludeReason* r, Program* program) {
    if (auto [existing, ok] = reason_to_reference_location.load(r); ok) return existing;
    auto [loc, _1] = reason_to_reference_location.load_or_store(r, r->get_referenced_location(program));
    return loc;
}

ObjectLiteralExpression* IncludeProcessor::get_compiler_options_object_literal_syntax(Program* program) {
    compiler_options_syntax_once.run([&]() {
        auto config_file = program->opts.config->config_file;
        auto property = TsOptions::for_each_ts_config_prop_array<PropertyAssignment>(
            config_file ? config_file->source_file : nullptr, "compilerOptions", Core::identity<PropertyAssignment*>);
        if (property && property->initializer && is_object_literal_expression(property->initializer))
            compiler_options_syntax = property->initializer->as_object_literal_expression();
    });
    return compiler_options_syntax;
}

Diagnostic* IncludeProcessor::get_related_info(FileIncludeReason* r, Program* program) {
    if (auto [existing, ok] = include_reason_to_related_info.load(r); ok) return existing;
    auto [related_info, _1] = include_reason_to_related_info.load_or_store(r, r->to_related_info(program));
    return related_info;
}

Slice<Diagnostic*> IncludeProcessor::explain_redirect_and_implied_format(Program* program, PathKey file_path,
                                                                         Func<Str(RootedFilePath)> to_file_name) {
    if (auto [existing, ok] = redirect_and_file_format.load(file_path); ok) return existing;
    HasFileName* file{};
    SourceFile* source_file{};
    auto redirects_file = program->redirect_files_by_path[file_path];
    if (redirects_file) {
        file = redirects_file;
    } else {
        source_file = program->get_source_file_by_path(file_path);
        if (!source_file) return nullptr;
        file = source_file;
    }
    Slice<Diagnostic*> result{};
    if (auto source = program->get_source_of_project_reference_if_output_included(file); source != file->file_name())
        result.push(new_compiler_diagnostic(File_is_output_of_project_reference_source_0, Args(to_file_name(source))));
    if (redirects_file) {
        auto target_file = program->get_source_file_by_path(redirects_file->target);
        result.push(new_compiler_diagnostic(File_redirects_to_file_0, Args(to_file_name(target_file->file_name()))));
    }
    if (source_file && is_external_or_commonjs_module(source_file)) {
        auto meta_data = program->get_source_file_meta_data(file->path_key());
        auto explain = [&](Message* message) {
            result.push(new_compiler_diagnostic(
                message, Args(to_file_name(meta_data.package_json_directory.resolve_file("package.json")))));
        };
        switch (program->get_implied_node_format_for_emit(file)) {
            case ModuleKindESNext:
                if (meta_data.package_json_type == "module")
                    explain(File_is_ECMAScript_module_because_0_has_field_type_with_value_module);
                break;
            case ModuleKindCommonJS:
                if (meta_data.package_json_type != "")
                    explain(File_is_CommonJS_module_because_0_has_field_type_whose_value_is_not_module);
                else if (meta_data.package_json_directory != "")
                    explain(File_is_CommonJS_module_because_0_does_not_have_field_type);
                else
                    result.push(
                        new_compiler_diagnostic(File_is_CommonJS_module_because_package_json_was_not_found, nullptr));
                break;
        }
    }
    tie(result, ignore) = redirect_and_file_format.load_or_store(file_path, result);
    return result;
}

void Program::explain_files(Io::Writer* w, RootedDirectoryPath current_directory) {
    auto to_relative_file_name = [&](RootedFilePath file_name) -> Str {
        if (auto [relative_path, ok] = relative_path_from_directory(current_directory, file_name); ok)
            return relative_path.as_string();
        return file_name.as_string();
    };
    auto explain_file = [&](HasFileName* file) {
        Fmt::fprintf(w, "%s\n", Args(to_relative_file_name(file->file_name())));
        for (auto reason : include_reasons(file->path_key()))
            Fmt::fprintf(w, "   %s\n", Args(reason->to_diagnostic(this, true, current_directory)->localize()));
        for (auto diag :
             include_processor.explain_redirect_and_implied_format(this, file->path_key(), to_relative_file_name))
            Fmt::fprintf(w, "   %s\n", Args(diag->localize()));
    };
    auto redirect_files = Slices::sorted_func(Maps::values(redirect_files_by_path),
                                              [](RedirectsFile* a, RedirectsFile* b) { return a->index - b->index; });
    int explained = 0;
    auto next_redirect = redirect_files;
    for (auto file : get_source_files()) {
        for (; len(next_redirect) && next_redirect[0]->index <= explained; ++explained) {
            explain_file(next_redirect[0]);
            next_redirect = next_redirect.from(1);
        }
        explain_file(file);
        ++explained;
    }
    for (auto redirect : next_redirect) explain_file(redirect);
}

}
