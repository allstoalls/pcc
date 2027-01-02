// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace ModuleSpecifiers {
int count_path_components(Str path) {
    int initial = Strings::has_prefix(path, "./") ? 2 : 0;
    return Strings::count(path.from(initial), "/");
}

bool should_allow_importing_ts_extension(CompilerOptions* compiler_options, RootedFilePath from_file_name) {
    return compiler_options->get_allow_importing_ts_extensions() || from_file_name.is_declaration_file();
}

bool uses_extensions_on_imports(SourceFile* file) {
    for (auto ref : file->imports()) {
        auto text = ref->text();
        if (path_is_relative(text)
            && !file_extension_is_one_of(text, extensions_not_supporting_extensionless_resolution))
            return has_ts_file_extension(text) || has_js_file_extension(text);
    }
    return false;
}

ModuleSpecifierEnding infer_preference(ModuleKind resolution_mode, SourceFile* source_file,
                                       bool module_resolution_is_node_next) {
    bool uses_js_extensions = false;
    for (auto specifier : source_file->imports()) {
        auto path = specifier->text();
        if (!path_is_relative(path)) continue;
        if (module_resolution_is_node_next && resolution_mode == ResolutionModeCommonJS) continue;
        if (file_extension_is_one_of(path, extensions_not_supporting_extensionless_resolution)) continue;
        if (has_ts_file_extension(path)) return ModuleSpecifierEndingTsExtension;
        if (has_js_file_extension(path)) uses_js_extensions = true;
    }
    return uses_js_extensions ? ModuleSpecifierEndingJsExtension : ModuleSpecifierEndingMinimal;
}

ModuleSpecifierEnding get_preferred_ending(bool for_esm, CompilerOptions* compiler_options, SourceFile* source_file,
                                           ModuleKind resolution_mode) {
    auto module_resolution = compiler_options->get_module_resolution_kind();
    auto module_resolution_is_node_next =
        ModuleResolutionKindNode16 <= module_resolution && module_resolution <= ModuleResolutionKindNodeNext;
    auto allows_ts_extension = compiler_options->get_allow_importing_ts_extensions();
    if (for_esm || resolution_mode == ResolutionModeESM && module_resolution_is_node_next) {
        if (allows_ts_extension
            && infer_preference(resolution_mode, source_file, module_resolution_is_node_next)
                != ModuleSpecifierEndingJsExtension)
            return ModuleSpecifierEndingTsExtension;
        return ModuleSpecifierEndingJsExtension;
    }
    if (allows_ts_extension) return infer_preference(resolution_mode, source_file, module_resolution_is_node_next);
    return uses_extensions_on_imports(source_file) ? ModuleSpecifierEndingJsExtension : ModuleSpecifierEndingMinimal;
}

Slice<ModuleSpecifierEnding> get_allowed_endings_in_preferred_order(bool for_esm, Compiler::Program* host,
                                                                    CompilerOptions* compiler_options,
                                                                    SourceFile* importing_source_file,
                                                                    ModuleKind syntax_implied_node_format) {
    auto resolution_mode = host->get_default_resolution_mode_for_file(importing_source_file);
    auto preferred_ending = get_preferred_ending(
        for_esm, compiler_options, importing_source_file,
        syntax_implied_node_format == ResolutionModeNone ? resolution_mode : syntax_implied_node_format);
    auto module_resolution = compiler_options->get_module_resolution_kind();
    auto module_resolution_is_node_next =
        ModuleResolutionKindNode16 <= module_resolution && module_resolution <= ModuleResolutionKindNodeNext;
    auto allow_importing_ts_extension =
        should_allow_importing_ts_extension(compiler_options, importing_source_file->file_name());
    constexpr auto js = ModuleSpecifierEndingJsExtension, ts = ModuleSpecifierEndingTsExtension;
    constexpr auto minimal = ModuleSpecifierEndingMinimal, index = ModuleSpecifierEndingIndex;
    auto effective_syntax_mode = syntax_implied_node_format;
    if (effective_syntax_mode == ResolutionModeNone) effective_syntax_mode = resolution_mode;
    if (effective_syntax_mode == ResolutionModeESM && module_resolution_is_node_next)
        return allow_importing_ts_extension ? slice_of<ModuleSpecifierEnding>(ts, js)
                                            : slice_of<ModuleSpecifierEnding>(js);
    if (preferred_ending == ts) return slice_of<ModuleSpecifierEnding>(ts, minimal, js, index);
    if (preferred_ending == js) {
        return allow_importing_ts_extension ? slice_of<ModuleSpecifierEnding>(js, ts, minimal, index)
                                            : slice_of<ModuleSpecifierEnding>(js, minimal, index);
    }
    return allow_importing_ts_extension ? slice_of<ModuleSpecifierEnding>(minimal, index, ts, js)
                                        : slice_of<ModuleSpecifierEnding>(minimal, index, js);
}

}
