// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
ParsedCommandLine* new_parsed_command_line(CompilerOptions* compiler_options, Slice<RootedFilePath> root_file_names,
                                           Slice<ProjectReference*> project_references,
                                           RootedDirectoryPath base_directory) {
    return build<ParsedCommandLine>([&](ParsedCommandLine& o_) {
        o_.parsed_config = create(ParsedOptions{.compiler_options = compiler_options,
                                                .file_names = root_file_names,
                                                .project_references = project_references});
        o_.literal_file_names_len = len(root_file_names);
        o_.base_directory_ = base_directory;
    });
}

RootedFilePath ParsedCommandLine::config_name(ParsedCommandLine* p) {
    return p && p->config_file ? p->config_file->source_file->file_name() : "";
}

void ParsedCommandLine::parse_input_output_names() {
    source_and_output_maps_once.run([&]() {
        for (auto file_name : parsed_config->file_names) {
            auto reference = create(SourceOutputAndProjectReference{
                .source = file_name, .source_path = to_path_key(file_name), .resolved = this});
            if (!file_name.is_declaration_file() && !file_name.extension_is(extension_json)) {
                reference->output_dts =
                    OutputPaths::get_output_declaration_file_name_worker(file_name, compiler_options(), this);
                reference->output_dts_path = to_path_key(reference->output_dts);
                output_dts_to_project_reference.ref(reference->output_dts_path) = reference;
            }
            source_to_project_reference.ref(reference->source_path) = reference;
        }
    });
}

RootedDirectoryPath ParsedCommandLine::common_source_directory() {
    common_source_directory_once.run([&]() {
        auto files = [&]() -> Slice<RootedFilePath> {
            return Core::filter(parsed_config->file_names, [&](RootedFilePath file) {
                return !(parsed_config->compiler_options->no_emit_for_js_files == TSTrue
                         && file.has_js_file_extension())
                    && !file.is_declaration_file();
            });
        };
        common_source_directory_ =
            OutputPaths::get_common_source_directory(parsed_config->compiler_options, files, base_directory(), nullptr);
    });
    return common_source_directory_;
}

RootedFilePath ParsedCommandLine::get_build_info_file_name() {
    return OutputPaths::get_build_info_file_name(ParsedCommandLine::compiler_options(this));
}

CompilerOptions* ParsedCommandLine::compiler_options(ParsedCommandLine* p) {
    if (!p) return nullptr;
    return p->parsed_config->compiler_options;
}

Str ParsedCommandLine::root_file_name_for_diagnostic(int index) {
    if (index < len(root_file_names_for_diagnostics)) return root_file_names_for_diagnostics[index];
    return parsed_config->file_names[index].as_string();
}

Slice<RootedFilePath> ParsedCommandLine::resolved_project_reference_paths() {
    resolved_project_reference_paths_once.run([&]() {
        resolved_project_reference_paths_ = Core::map<ProjectReference*, RootedFilePath>(
            parsed_config->project_references, resolve_project_reference_path);
    });
    return resolved_project_reference_paths_;
}

Slice<Diagnostic*> ParsedCommandLine::get_config_file_parsing_diagnostics() {
    if (config_file)
        return Slices::concat(slice_of<Slice<Diagnostic*>>(config_file->source_file->diagnostics(), errors));
    return errors;
}

Str ParsedCommandLine::get_matched_file_spec(RootedFilePath file_name) {
    return config_file_specs->get_matched_file_spec(to_path_key(file_name)).as_string();
}

Tup2<Str, bool> ParsedCommandLine::get_matched_include_spec(RootedFilePath file_name) {
    auto specs = config_file_specs;
    if (len(specs->validated_include_specs) == 0) return {"", false};
    if (specs->is_default_include_spec) return {specs->validated_include_specs[0].as_string(), true};
    return {specs->get_matched_include_spec(file_name, base_directory_).as_string(), false};
}

}
