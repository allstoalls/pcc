// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
static bool build_late(CompilerOptions* options) {
#ifdef FTL_LAZY
    return FTL_LAZY;
#endif
    return options->skip_lib_check == TSTrue;
}

Node* new_synthetic_import(NodeFactory* factory, Str text, SourceFile* file) {
    auto module_reference = factory->new_string_literal(text, TokenFlagsNone);
    auto import_decl =
        factory->make_as<ImportDeclaration>(KindImportDeclaration, nullptr, nullptr, module_reference, nullptr);
    module_reference->parent = import_decl;
    import_decl->parent = file->as_node();
    return module_reference;
}

Str get_library_name_from_lib_file_name(Str lib_file_name) {
    auto components = Strings::split(lib_file_name, ".");
    Strings::Builder path{};
    path.write_string("@typescript/lib-");
    if (len(components) > 1) path.write_string(components[1]);
    int i = 2;
    while (i < len(components) && components[i] != "" && components[i] != "d") {
        if (i == 2) path.write_byte('/');
        else path.write_byte('-');
        path.write_string(components[i]);
        ++i;
    }
    return path.string();
}

RootedFilePath get_inferred_library_name_resolve_from(RootedDirectoryPath base_directory, Str lib_file_name) {
    return base_directory.resolve_file(Str("__lib_node_modules_lookup_") + lib_file_name + "__.ts");
}

ModuleKind get_mode_for_type_reference_directive_in_file(FileReference* ref, SourceFile* file, SourceFileMetaData meta,
                                                         CompilerOptions* options) {
    if (ref->resolution_mode != ResolutionModeNone) return ref->resolution_mode;
    else return get_default_resolution_mode_for_file(file->file_name(), meta, options);
}

ModuleKind get_default_resolution_mode_for_file(RootedFilePath file_name, SourceFileMetaData meta,
                                                CompilerOptions* options) {
    if (import_syntax_affects_module_resolution(options))
        return get_implied_node_format_for_emit_worker(file_name, options->get_emit_module_kind(), meta);
    else return ResolutionModeNone;
}

ModuleKind get_mode_for_usage_location(RootedFilePath file_name, SourceFileMetaData meta, Node* usage,
                                       CompilerOptions* options) {
    if (is_import_declaration(usage->parent) || usage->parent->kind == KindJSImportDeclaration
        || is_export_declaration(usage->parent) || is_jsdoc_import_tag(usage->parent)) {
        if (is_exclusively_type_only_import_or_export(usage->parent))
            if (auto [override, ok] = Node::get_resolution_mode_override(usage->parent->attributes(), nullptr); ok)
                return override;
    }
    if (is_literal_type_node(usage->parent) && is_import_type_node(usage->parent->parent)) {
        if (auto [override, ok] =
                Node::get_resolution_mode_override(usage->parent->parent->as_import_type_node()->attributes, nullptr);
            ok)
            return override;
    }
    if (options && import_syntax_affects_module_resolution(options))
        return get_emit_syntax_for_usage_location_worker(file_name, meta, usage, options);
    return ResolutionModeNone;
}

bool import_syntax_affects_module_resolution(CompilerOptions* options) {
    auto module_resolution = options->get_module_resolution_kind();
    return ModuleResolutionKindNode16 <= module_resolution && module_resolution <= ModuleResolutionKindNodeNext
        || options->get_resolve_package_json_exports() || options->get_resolve_package_json_imports();
}

ModuleKind get_emit_syntax_for_usage_location_worker(RootedFilePath file_name, SourceFileMetaData meta, Node* usage,
                                                     CompilerOptions* options) {
    if (is_require_call(usage->parent, false)
        || is_external_module_reference(usage->parent) && is_import_equals_declaration(usage->parent->parent)) {
        return ModuleKindCommonJS;
    }
    auto file_emit_mode = get_emit_module_format_of_file_worker(file_name, options, meta);
    if (auto call = walk_up_parenthesized_expressions(usage->parent); is_import_call(call)) {
        if (is_source_phase_import_call(call)) return ModuleKindESNext;
        if (should_transform_import_call(file_name, options, file_emit_mode)) return ModuleKindCommonJS;
        return ModuleKindESNext;
    }
    if (file_emit_mode == ModuleKindCommonJS) return ModuleKindCommonJS;
    else if (module_kind_is_non_node_esm(file_emit_mode) || file_emit_mode == ModuleKindPreserve)
        return ModuleKindESNext;
    return ModuleKindNone;
}

struct FileLoader {
    ProgramConfig opts{};
    CompilerHost* host{};
    Module::DefaultResolver* resolver{};
    RootedDirectoryPath default_library_path{};
    Slice<Slice<Str>> supported_extensions{};
    Slice<Slice<Str>> supported_extensions_with_json_if_resolve_json_module{};
    FilesParser* files_parser{};
    Slice<ParseTask*> root_tasks{};
    Atomic::Int32 total_file_count{};
    Atomic::Int32 lib_file_count{};
    Sync_::Mutex factory_mu{};
    NodeFactory factory{};
    ProjectReferenceFileMapper* project_references{};
    Collections::SyncMap<Str, LibFile*> path_for_lib_file_cache{};
    Collections::SyncMap<PathKey, LibResolution*> path_for_lib_file_resolutions{};
    void add_lib_task(Str name, FileIncludeReason* include_reason) {
        auto lib_file = path_for_lib_file(name);
        auto file_name = lib_file->path;
        if (TsOptions::ParsedCommandLine::compiler_options(opts.config)->allow_non_ts_extensions == TSTrue
            || file_name.has_extension()) {
            root_tasks.push(build<ParseTask>([&](ParseTask& o_) {
                o_.normalized_file_path = file_name;
                o_.path = to_path_key(file_name);
                o_.lib_file = lib_file;
                o_.include_reason = include_reason;
            }));
        }
    }

    ParseTask* root_file_task(RootedFilePath file_name, int index) {
        auto include_reason = create(FileIncludeReason{.kind = file_include_kind_root_file, .index = index});
        ProcessingDiagnostic* diagnostic{};
        if (index < opts.config->literal_file_names_len) {
            auto [found, wrong] =
                get_source_file_from_reference(file_name, opts.config->root_file_name_for_diagnostic(index));
            if (!wrong) file_name = found;
            diagnostic = wrong;
        } else host->fs()->exists(file_name);
        return build<ParseTask>([&](ParseTask& o_) {
            o_.normalized_file_path = file_name;
            o_.path = to_path_key(file_name);
            o_.include_reason = include_reason;
            if (!diagnostic) return;
            diagnostic->diagnostic_reason = include_reason;
            o_.failed_lookup = true;
            o_.parse_task_result = create<ParseTaskResult>();
            o_.parse_task_result->processing_diagnostics.push(diagnostic);
        });
    }

    void add_automatic_type_directive_tasks() {
        auto containing_file_name = opts.config->base_directory().resolve_file(Module::inferred_types_containing_file);
        root_tasks.push(build<ParseTask>([&](ParseTask& o_) {
            o_.normalized_file_path = containing_file_name;
            o_.path = to_path_key(containing_file_name);
            o_.is_for_automatic_type_directive = true;
        }));
    }

    void resolve_automatic_type_directives(ParseTask* t) {
        auto result = t->parse_task_result;
        for (auto name :
             Module::get_automatic_type_directive_names(TsOptions::ParsedCommandLine::compiler_options(opts.config),
                                                        opts.config->base_directory(), host->fs())) {
            ModuleKind resolution_mode = ResolutionModeNone;
            auto [resolved, trace] =
                resolver->resolve_type_reference_directive(name, t->normalized_file_path, resolution_mode, nullptr);
            result->type_resolutions_in_file.ref(Module::ModeAwareCacheKey{.name = name, .mode = resolution_mode}) =
                resolved;
            if (len(resolved->resolution_diagnostics)) result->has_diagnostics = true;
            result->type_resolutions_trace.push_all(trace);
            auto include_reason =
                create(FileIncludeReason{.kind = file_include_kind_automatic_type_directive_file,
                                         .automatic_type_directive = create(AutomaticTypeDirectiveFileData{
                                             .type_reference = name, .package_id = resolved->package_id})});
            if (resolved->is_resolved()) {
                t->add_sub_task(ResolvedRef{
                    .file_name = resolved->resolved_file_name, .path = resolved->resolved_path,
                    .increase_depth = resolved->is_external_library_import, .include_reason = include_reason,
                    .package_id = package_id_ref(&resolved->package_id)});
            } else {
                result->processing_diagnostics.push(
                    create(ProcessingDiagnostic{.diagnostic_reason = include_reason,
                                                .message = Cannot_find_type_definition_file_for_0,
                                                .args = slice_of<Str>(name)}));
            }
        }
    }

    void add_project_reference_tasks(bool single_threaded) {
        this->project_references =
            create(ProjectReferenceFileMapper{.config = opts.config, .loading_from = host->fs()});
        auto project_references = opts.config->resolved_project_reference_paths();
        if (len(project_references) == 0) return;
        create(ProjectReferenceParser{.loader = this, .wg = new_work_group(work_group_concurrency(single_threaded))})
            ->parse(create_project_reference_parse_tasks(project_references));
    }

    void sort_libs(Slice<SourceFile*> lib_files) {
        Slices::sort_stable_func(lib_files, [&](SourceFile* f1, SourceFile* f2) -> int {
            return Cmp::compare(get_default_lib_file_priority(f1), get_default_lib_file_priority(f2));
        });
    }

    int get_default_lib_file_priority(SourceFile* a) {
        if (auto [relative, ok] = a->file_name().relative_to(default_library_path); ok && relative != "") {
            auto basename = relative.base_name();
            if (basename == "lib.d.ts" || basename == "lib.es6.d.ts") return 0;
            auto name = Strings::trim_suffix(Strings::trim_prefix(basename, "lib."), ".d.ts");
            auto index = Slices::index(TsOptions::libs, name);
            if (index != -1) return index + 1;
        }
        return len(TsOptions::libs) + 2;
    }

    SourceFileMetaData load_source_file_meta_data(RootedFilePath file_name) {
        auto package_json_scope = resolver->get_package_scope_for_path(file_name.directory());
        auto module_resolution_kind =
            TsOptions::ParsedCommandLine::compiler_options(opts.config)->get_module_resolution_kind();
        Str package_json_type{};
        RootedDirectoryPath package_json_directory{};
        if (PackageJson::InfoCacheEntry::exists(package_json_scope)) {
            package_json_directory = package_json_scope->package_directory;
            if (auto& type = package_json_scope->contents->type; type.type == PackageJson::JSONValueTypeString) {
                if (!file_name.extension_is_one_of(
                        slice_of<Str>(extension_mts, extension_cts, extension_mjs, extension_cjs))
                        && ModuleResolutionKindNode16 <= module_resolution_kind
                        && module_resolution_kind <= ModuleResolutionKindNodeNext
                    || file_name.contains_lowercase_directory_sequence("/node_modules/")) {
                    package_json_type = type.text;
                }
            }
        }
        auto implied_node_format = get_implied_node_format_for_file(file_name, package_json_type);
        return SourceFileMetaData{.package_json_type = package_json_type,
                                  .package_json_directory = package_json_directory,
                                  .implied_node_format = implied_node_format};
    }

    SourceFile* parse_source_file(ParseTask* t) {
        auto options = project_references->get_compiler_options_for_file(t);
        auto parse_options =
            SourceFileParseOptions{.file_name = t->normalized_file_path,
                                   .path_key = t->path,
                                   .external_module_indicator_options = get_external_module_indicator_options(
                                       t->normalized_file_path, options, t->parse_task_result->metadata),
                                   .lazy = is_declaration_file_name(t->normalized_file_path)
                                       && build_late(TsOptions::ParsedCommandLine::compiler_options(opts.config))};
        return host->get_source_file(parse_options);
    }

    Str extensions_in_message() { return Str("'") + Strings::join(flatten(supported_extensions), "', '") + "'"; }

    ProcessingDiagnostic* unsupported_extension(RootedFilePath file_name, Str name_in_message) {
        if (Core::some(supported_extensions_with_json_if_resolve_json_module,
                       [&](Slice<Str> extensions) { return file_name.extension_is_one_of(extensions); }))
            return nullptr;
        if (file_name.has_js_file_extension())
            return create(
                ProcessingDiagnostic{.message = File_0_is_a_JavaScript_file_Did_you_mean_to_enable_the_allowJs_option,
                                     .args = slice_of<Str>(name_in_message)});
        return create(
            ProcessingDiagnostic{.message = File_0_has_an_unsupported_extension_The_only_supported_extensions_are_1,
                                 .args = slice_of<Str>(name_in_message, extensions_in_message())});
    }

    Tup2<RootedFilePath, ProcessingDiagnostic*> get_source_file_from_reference(RootedFilePath file_name,
                                                                               Str reference_text) {
        auto name_in_message = normalize_slashes(reference_text);
        auto not_found = [&](Message* message) -> Tup2<RootedFilePath, ProcessingDiagnostic*> {
            return {"", create(ProcessingDiagnostic{.message = message, .args = slice_of<Str>(name_in_message)})};
        };
        if (is_network_path(file_name)) return not_found(Network_path_0_is_not_supported);
        auto allow_non_ts_extensions =
            TsOptions::ParsedCommandLine::compiler_options(opts.config)->allow_non_ts_extensions == TSTrue;
        if (allow_non_ts_extensions || file_name.has_extension()) {
            if (!allow_non_ts_extensions)
                if (auto wrong = unsupported_extension(file_name, name_in_message)) return {"", wrong};
            if (!host->fs()->file_exists(file_name)) return not_found(File_0_not_found);
            return {file_name, nullptr};
        }
        for (auto ext : supported_extensions[0])
            if (auto candidate = file_name.append_suffix(ext); host->fs()->file_exists(candidate))
                return {candidate, nullptr};
        return {"",
                create(ProcessingDiagnostic{.message = Could_not_resolve_the_path_0_with_the_extensions_Colon_1,
                                            .args = slice_of<Str>(name_in_message, extensions_in_message())})};
    }

    Tup2<ResolvedRef, ProcessingDiagnostic*> resolve_tripleslash_path_reference(Str module_name,
                                                                                RootedFilePath containing_file,
                                                                                int index) {
        auto include_reason = new_referenced_file_include_reason(
            file_include_kind_reference_file, to_path_key(containing_file), index, SyntheticImportNone);
        auto [file_name, diagnostic] =
            get_source_file_from_reference(containing_file.directory().resolve_file(module_name), module_name);
        if (!diagnostic && file_name == containing_file)
            diagnostic = create(ProcessingDiagnostic{.message = A_file_cannot_have_a_reference_to_itself});
        if (diagnostic) diagnostic->diagnostic_reason = include_reason;
        return {ResolvedRef{.file_name = file_name, .path = to_path_key(file_name), .include_reason = include_reason},
                diagnostic};
    }

    void resolve_type_reference_directives(ParseTask* t) {
        auto file = t->file;
        if (len(file->type_reference_directives) == 0) return;
        auto meta = t->parse_task_result->metadata;
        auto type_resolutions_in_file = make_map<Module::ModeAwareCacheKey, Module::ResolvedTypeReferenceDirective*>(
            len(file->type_reference_directives));
        Slice<Module::DiagAndArgs> type_resolutions_trace{};
        for (auto [index, ref] : enumerate(file->type_reference_directives)) {
            auto [redirect, file_name] = project_references->get_redirect_for_resolution(file);
            auto resolution_mode = get_mode_for_type_reference_directive_in_file(
                ref, file, meta,
                Module::get_compiler_options_with_redirect(TsOptions::ParsedCommandLine::compiler_options(opts.config),
                                                           redirect));
            auto [resolved, trace] =
                resolver->resolve_type_reference_directive(ref->file_name, file_name, resolution_mode, redirect);
            type_resolutions_in_file.set(Module::ModeAwareCacheKey{.name = ref->file_name, .mode = resolution_mode},
                                         resolved);
            if (len(resolved->resolution_diagnostics)) t->parse_task_result->has_diagnostics = true;
            auto include_reason = new_referenced_file_include_reason(file_include_kind_type_reference_directive,
                                                                     t->path, index, SyntheticImportNone);
            type_resolutions_trace.push_all(trace);
            if (resolved->is_resolved()) {
                t->add_sub_task(ResolvedRef{
                    .file_name = resolved->resolved_file_name, .path = resolved->resolved_path,
                    .increase_depth = resolved->is_external_library_import, .include_reason = include_reason,
                    .package_id = package_id_ref(&resolved->package_id)});
            } else {
                t->parse_task_result->processing_diagnostics.push(
                    create(ProcessingDiagnostic{.diagnostic_reason = include_reason}));
            }
        }
        t->parse_task_result->type_resolutions_in_file = type_resolutions_in_file;
        t->parse_task_result->type_resolutions_trace = type_resolutions_trace;
    }

    void resolve_imports_and_module_augmentations(ParseTask* t) {
        auto file = t->file;
        auto meta = t->parse_task_result->metadata;
        auto module_names = make_slice<Node*>(0, len(file->imports()) + len(file->module_augmentations) + 2);
        auto is_javascript_file = is_source_file_js(file);
        auto is_external_module_file = is_external_module(file);
        auto [redirect, file_name] = project_references->get_redirect_for_resolution(file);
        auto options_for_file = Module::get_compiler_options_with_redirect(
            TsOptions::ParsedCommandLine::compiler_options(opts.config), redirect);
        if (is_javascript_file
            || !file->is_declaration_file && (options_for_file->get_isolated_modules() || is_external_module_file)) {
            if (options_for_file->import_helpers == TSTrue) {
                auto specifier = create_synthetic_import(external_helpers_module_name_text, file);
                module_names.push(specifier);
                t->parse_task_result->import_helpers_import_specifier = specifier;
            }
        }
        if (is_javascript_file || file->script_kind == ScriptKindTSX) {
            auto jsx_import =
                get_jsx_runtime_import(get_jsx_implicit_import_base(options_for_file, file), options_for_file);
            if (jsx_import != "") {
                auto specifier = create_synthetic_import(jsx_import, file);
                module_names.push(specifier);
                t->parse_task_result->jsx_runtime_import_specifier =
                    create(JsxRuntimeImportSpecifier{.module_reference = jsx_import, .specifier = specifier});
            }
        }
        auto imports_start = len(module_names);
        module_names.push_all(file->imports());
        for (auto imp : file->module_augmentations)
            if (imp->kind == KindStringLiteral) module_names.push(imp);
        if (len(module_names) != 0) {
            auto resolutions_in_file = make_map<Module::ModeAwareCacheKey, Module::ResolvedModule*>(len(module_names));
            Slice<Module::DiagAndArgs> resolutions_trace{};
            constexpr int part = 16;
            std::atomic<int>* done = nullptr;
            if (len(module_names) > 2 * part && thread_count() > 1 && options_for_file->trace_resolution != TSTrue) {
                done = alloc<std::atomic<int>>(0);
                for (int from = part; from < len(module_names); from += part)
                    files_parser->wg->queue(own([=, this, file_name = file_name, redirect = redirect] {
                        for (int i = from; i < min<int>(from + part, len(module_names)); ++i)
                            if (auto entry = module_names[i]; i > *done && entry->text() != "")
                                resolver->resolve_module_name(
                                    entry->text(), file_name,
                                    get_mode_for_usage_location(file->file_name(), meta, entry, options_for_file),
                                    redirect);
                    }));
            }
            for (auto [index, entry] : enumerate(module_names)) {
                if (done) *done = index;
                auto module_name = entry->text();
                if (module_name == "" || is_source_phase_import(entry->parent)) continue;
                auto mode = get_mode_for_usage_location(file->file_name(), meta, entry, options_for_file);
                if (Slices::contains(file->ambient_module_names, module_name)) {
                    if (options_for_file->trace_resolution == TSTrue) {
                        resolutions_trace.push(Module::DiagAndArgs{
                            .message = Module_0_was_resolved_as_locally_declared_ambient_module_in_file_1,
                            .args = slice_of<Any>(Any(module_name), Any(file->file_name()))});
                    }
                    resolutions_in_file.set(Module::ModeAwareCacheKey{.name = module_name, .mode = mode},
                                            create<Module::ResolvedModule>());
                    continue;
                }
                auto [resolved_module, trace] = resolver->resolve_module_name(module_name, file_name, mode, redirect);
                if (!resolved_module) resolved_module = create<Module::ResolvedModule>();
                resolutions_in_file.set(Module::ModeAwareCacheKey{.name = module_name, .mode = mode}, resolved_module);
                if (len(resolved_module->resolution_diagnostics)) t->parse_task_result->has_diagnostics = true;
                resolutions_trace.push_all(trace);
                if (!Module::ResolvedModule::is_resolved(resolved_module)) continue;
                auto resolved_file_name = resolved_module->resolved_file_name;
                auto is_from_node_modules_search = resolved_module->is_external_library_import;
                auto is_js_file = !resolved_file_name.extension_is_one_of(supported_ts_extensions_with_json_flat)
                    && !project_references->get_redirect_parsed_command_line_for_resolution(
                        new_has_file_name(resolved_file_name, resolved_module->resolved_path));
                auto is_js_file_from_node_modules = is_from_node_modules_search && is_js_file
                    && resolved_file_name.contains_lowercase_directory_sequence("/node_modules/");
                auto import_index = index - imports_start;
                auto should_add_file = module_name != ""
                    && !Module::get_resolution_diagnostic(options_for_file, resolved_module, file)
                    && options_for_file->no_resolve != TSTrue && !(is_js_file && !options_for_file->get_allow_js())
                    && (import_index < 0
                        || import_index < len(file->imports())
                            && (is_in_js_file(file->imports()[import_index])
                                || !(file->imports()[import_index]->flags & NodeFlagsJSDoc)));
                if (should_add_file) {
                    SyntheticImportKind synthetic{};
                    if (import_index < 0)
                        synthetic = entry == t->parse_task_result->import_helpers_import_specifier
                            ? SyntheticImportHelpers
                            : SyntheticImportJSXRuntime;
                    t->add_sub_task(ResolvedRef{.file_name = resolved_file_name,
                                                .path = resolved_module->resolved_path,
                                                .increase_depth = resolved_module->is_external_library_import,
                                                .elide_on_depth = is_js_file_from_node_modules,
                                                .include_reason = new_referenced_file_include_reason(
                                                    file_include_kind_import, t->path, import_index, synthetic),
                                                .package_id = package_id_ref(&resolved_module->package_id)});
                }
            }
            t->parse_task_result->resolutions_in_file = resolutions_in_file;
            t->parse_task_result->resolutions_trace = resolutions_trace;
        }
    }

    Node* create_synthetic_import(Str text, SourceFile* file) {
        factory_mu.lock();
        Defer unlock([&] { factory_mu.unlock(); });
        return new_synthetic_import(&factory, text, file);
    }

    LibFile* path_for_lib_file(Str name) {
        if (auto [cached, ok] = path_for_lib_file_cache.load(name); ok) return cached;
        auto path = default_library_path.resolve_file(name);
        auto path_key = to_path_key(path);
        if (TsOptions::ParsedCommandLine::compiler_options(opts.config)->lib_replacement == TSTrue
            && name != "lib.d.ts") {
            auto library_name = get_library_name_from_lib_file_name(name);
            auto resolve_from = get_inferred_library_name_resolve_from(opts.config->base_directory(), name);
            auto [resolution, trace] =
                resolver->resolve_module_name(library_name, resolve_from, ModuleKindCommonJS, nullptr);
            if (Module::ResolvedModule::is_resolved(resolution)) {
                path = resolution->resolved_file_name;
                path_key = resolution->resolved_path;
            }
            path_for_lib_file_resolutions.load_or_store(
                to_path_key(resolve_from),
                create(LibResolution{.library_name = library_name, .resolution = resolution, .trace = trace}));
        }
        auto [lib_path, _1] = path_for_lib_file_cache.load_or_store(
            name, create(LibFile{.name = name, .path = path, .path_key = path_key}));
        return lib_path;
    }
};

Tup2<ProcessedFiles, Module::DefaultResolver*> process_all_program_files(ProgramOptions opts, bool single_threaded) {
    auto compiler_options = TsOptions::ParsedCommandLine::compiler_options(opts.config);
    auto root_files = opts.config->file_names();
    auto supported_extensions = TsOptions::get_supported_extensions(compiler_options);
    auto supported_extensions_with_json_if_resolve_json_module =
        TsOptions::get_supported_extensions_with_json_if_resolve_json_module(compiler_options, supported_extensions);
    FileLoader& loader = *alloc<FileLoader>(init<FileLoader>([&](FileLoader& o_) {
        o_.opts = static_cast<ProgramConfig&>(opts);
        o_.host = opts.host;
        o_.default_library_path = opts.host->default_library_path();
        o_.files_parser = create(FilesParser{
            .wg = new_work_group(work_group_concurrency(single_threaded)),
            .max_depth = compiler_options->max_node_module_js_depth ? *compiler_options->max_node_module_js_depth : 0});
        o_.root_tasks = make_slice<ParseTask*>(0, len(root_files) + len(compiler_options->lib));
        o_.supported_extensions = supported_extensions;
        o_.supported_extensions_with_json_if_resolve_json_module =
            supported_extensions_with_json_if_resolve_json_module;
    }));
    loader.add_project_reference_tasks(single_threaded);
    loader.resolver = Module::new_resolver(opts.host->fs(), opts.config->base_directory(), compiler_options);
    loader.root_tasks = loader.root_tasks.to(len(root_files));
    auto wg = new_work_group(work_group_concurrency(single_threaded));
    for (int from = 0; from < len(root_files); from += 100) {
        wg->queue(own([&loader, &root_files, &opts, from]() mutable {
            for (int i = from; i < min<int>(from + 100, len(root_files)); ++i)
                loader.root_tasks[i] = loader.root_file_task(root_files[i], i);
        }));
    }
    wg->run_and_wait();
    if (len(root_files) > 0 && compiler_options->no_lib != TSTrue) {
        if (compiler_options->lib == nullptr) {
            loader.add_lib_task(TsOptions::get_default_lib_file_name(compiler_options),
                                create(FileIncludeReason{.kind = file_include_kind_lib_file, .is_default_lib = true}));
        } else {
            for (auto [index, lib] : enumerate(compiler_options->lib))
                if (auto [name, ok] = TsOptions::get_lib_file_name(lib); ok)
                    loader.add_lib_task(name,
                                        create(FileIncludeReason{.kind = file_include_kind_lib_file, .index = index}));
        }
    }
    if (len(root_files) > 0) loader.add_automatic_type_directive_tasks();
    loader.files_parser->parse(&loader, loader.root_tasks);
    auto files = loader.files_parser->get_processed_files(&loader);
    files.project_reference_file_mapper->loading_from = nullptr;
    return {files, loader.resolver};
}

}
