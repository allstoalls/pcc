// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

Tracer* new_trace_builder() {
    if (compiler_options->trace_resolution == TSTrue) return create<Tracer>();
    return nullptr;
}

ParsedPatterns* get_parsed_patterns_for_paths(StringLists paths) {
    auto [patterns, ok] = parsed_patterns_for_paths.load(paths);
    return ok ? patterns : parsed_patterns_for_paths.load_or_store(paths, try_parse_patterns(paths)).a;
}

PackageJson::InfoCacheEntry* get_package_scope_for_path(RootedDirectoryPath directory) {
    return create(ResolutionState{.resolver = this, .compiler_options = compiler_options})
        ->get_package_scope_for_path(directory);
}

Tup2<ResolvedTypeReferenceDirective*, Slice<DiagAndArgs>> resolve_type_reference_directive(
    Str type_reference_directive_name, RootedFilePath containing_file, ModuleKind resolution_mode,
    TsOptions::ParsedCommandLine* redirected_reference) {
    auto containing_directory = containing_file.directory();
    auto trace_builder = new_trace_builder();
    auto from_inferred_types_containing_file = containing_file.base_name() == inferred_types_containing_file;
    auto cache_key = TypeRefDirectiveResolutionCacheKey{
        .containing_directory = containing_directory, .type_reference_name = type_reference_directive_name,
        .resolution_mode = resolution_mode, .redirect_config_name = get_redirect_config_name(redirected_reference),
        .from_inferred_types_containing_file = from_inferred_types_containing_file};
    if (!trace_builder) {
        if (auto [cached, ok] = type_ref_directive_resolution_cache.load(cache_key); ok) return {cached, nullptr};
    }
    auto compiler_options = get_compiler_options_with_redirect(this->compiler_options, redirected_reference);
    auto [type_roots, from_config] = compiler_options->get_effective_type_roots(base_directory);
    if (trace_builder) {
        Tracer::write(
            trace_builder, Resolving_type_reference_directive_0_containing_file_1_root_directory_2,
            Args(type_reference_directive_name, containing_file.as_string(),
                 Strings::join(Core::map<RootedDirectoryPath, Str>(
                                   type_roots, [&](RootedDirectoryPath root) -> Str { return root.as_string(); }),
                               ",")));
        trace_builder->trace_resolution_using_project_reference(redirected_reference);
    }
    auto state = new_resolution_state(type_reference_directive_name, containing_directory, true, resolution_mode,
                                      compiler_options, redirected_reference, this, trace_builder);
    auto result = state->resolve_type_reference_directive(type_roots, from_config, from_inferred_types_containing_file);
    if (trace_builder) trace_builder->trace_type_reference_directive_result(type_reference_directive_name, result);
    type_ref_directive_resolution_cache.store(cache_key, result);
    return {result, Tracer::get_traces(trace_builder)};
}

Tup2<ResolvedModule*, Slice<DiagAndArgs>> resolve_module_name(Str module_name, RootedFilePath containing_file,
                                                              ModuleKind resolution_mode,
                                                              TsOptions::ParsedCommandLine* redirected_reference) {
    auto containing_directory = containing_file.directory();
    auto trace_builder = new_trace_builder();
    containing_directory.h = containing_directory.hash32();
    auto cache_key = ModuleResolutionCacheKey{.containing_directory = containing_directory,
                                              .module_name = module_name,
                                              .resolution_mode = resolution_mode,
                                              .redirect_config_name = get_redirect_config_name(redirected_reference)};
    if (!trace_builder) {
        if (auto [cached, ok] = module_resolution_cache.load(cache_key); ok) return {cached, nullptr};
    }
    auto compiler_options = get_compiler_options_with_redirect(this->compiler_options, redirected_reference);
    if (trace_builder) {
        Tracer::write(trace_builder, Resolving_module_0_from_1, Args(module_name, containing_file.as_string()));
        trace_builder->trace_resolution_using_project_reference(redirected_reference);
    }
    auto module_resolution = compiler_options->get_module_resolution_kind();
    Tracer::write(trace_builder,
                  compiler_options->module_resolution != module_resolution
                      ? Module_resolution_kind_is_not_specified_using_0
                      : Explicitly_specified_module_resolution_kind_Colon_0,
                  Args(module_resolution_kind_string(module_resolution)));
    auto result = new_resolution_state(module_name, containing_directory, false, resolution_mode, compiler_options,
                                       redirected_reference, this, trace_builder)
                      ->resolve_node_like();
    if (trace_builder) {
        if (ResolvedModule::is_resolved(result)) {
            Tracer::write(trace_builder,
                          result->package_id.name != "" ? Module_name_0_was_successfully_resolved_to_1_with_Package_ID_2
                                                        : Module_name_0_was_successfully_resolved_to_1,
                          Args(module_name, result->resolved_file_name, result->package_id.string()));
        } else {
            Tracer::write(trace_builder, Module_name_0_was_not_resolved, Args(module_name));
        }
    }
    module_resolution_cache.load_or_store(cache_key, result);
    return {result, Tracer::get_traces(trace_builder)};
}

ResolvedModule* resolve_package_directory(Str module_name, RootedFilePath containing_file, ModuleKind resolution_mode,
                                          TsOptions::ParsedCommandLine* redirected_reference) {
    auto compiler_options = get_compiler_options_with_redirect(this->compiler_options, redirected_reference);
    auto containing_directory = containing_file.directory();
    auto state = new_resolution_state(module_name, containing_directory, false, resolution_mode, compiler_options,
                                      redirected_reference, this, nullptr);
    if (is_external_module_name_relative(module_name)) {
        auto package_directory = containing_directory.resolve_directory(module_name);
        if (fs->directory_exists(package_directory)) {
            auto [original_path, resolved_path] = state->get_original_and_resolved_file_name(package_directory);
            return state->create_resolved_module_handling_symlink(
                create(Resolved{.path = resolved_path, .original_path = original_path}));
        }
        return nullptr;
    }
    state->resolve_package_directory_only = true;
    if (auto result = state->load_module_from_nearest_node_modules_directory(false); result && result->path != "")
        return state->create_resolved_module_handling_symlink(result);
    return nullptr;
}

ResolvedModule* resolve_config(Str module_name, RootedFilePath containing_file) {
    auto containing_directory = containing_file.directory();
    auto state = new_resolution_state(module_name, containing_directory, false, ModuleKindCommonJS, compiler_options,
                                      nullptr, this, nullptr);
    state->is_config_lookup = true;
    state->extensions = ExtensionsJson;
    return state->resolve_node_like();
}
