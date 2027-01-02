// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace ModuleSpecifiers {
ModuleSpecifiersResult get_module_specifiers(Symbol* module_symbol, Checker::Checker* checker,
                                             CompilerOptions* compiler_options, SourceFile* importing_source_file,
                                             Compiler::Program* host, bool for_esm, ModuleKind override_import_mode) {
    auto ambient = try_get_module_name_from_ambient_module(module_symbol, checker);
    if (len(ambient.name) > 0)
        return ModuleSpecifiersResult{.specifiers = slice_of<ModuleSpecifier>(ambient.name),
                                      .ambient_module_symbol = ambient.symbol};
    auto module_source_file = get_source_file_of_module(module_symbol);
    if (!module_source_file) return ModuleSpecifiersResult{};
    auto info_of = [&](RootedFilePath name) { return Info{name, name.directory(), &checker->names_from_paths}; };
    auto info = info_of(host->get_source_of_project_reference_if_output_included(importing_source_file));
    auto module_paths = get_all_module_paths_worker(
        info, host->get_source_of_project_reference_if_output_included(module_source_file), host);
    return ModuleSpecifiersResult{.specifiers = compute_module_specifiers(
                                      info_of(importing_source_file->file_name()), module_paths, compiler_options,
                                      importing_source_file, host, for_esm, override_import_mode)};
}

AmbientModuleInfo try_get_module_name_from_ambient_module(Symbol* module_symbol, Checker::Checker* checker) {
    for (auto decl : module_symbol->declarations()) {
        if (is_module_with_string_literal_name(decl)
            && (!is_module_augmentation_external(decl) || !is_external_module_name_relative(decl->name()->text()))) {
            return AmbientModuleInfo{.name = decl->name()->text(), .symbol = module_symbol};
        }
    }
    for (auto d : module_symbol->declarations()) {
        if (!is_module_declaration(d)) continue;
        auto possible_container = find_ancestor(d, is_module_with_string_literal_name);
        if (!possible_container || !possible_container->parent || !is_source_file(possible_container->parent)) continue;
        auto [sym, ok] = possible_container->symbol()->exports()->lookup(internal_symbol_name_export_equals);
        if (!ok || !sym) continue;
        auto export_assignment_decl = sym->value_declaration();
        if (!export_assignment_decl || export_assignment_decl->kind != KindExportAssignment) continue;
        auto export_symbol = checker->get_symbol_at_location(export_assignment_decl->expression());
        if (!export_symbol) continue;
        if (export_symbol->flags() & SymbolFlagsAlias) export_symbol = checker->resolve_alias(export_symbol);
        if (export_symbol == d->symbol())
            return AmbientModuleInfo{.name = possible_container->name()->text(),
                                     .symbol = possible_container->symbol()};
    }
    return AmbientModuleInfo{};
}

Slice<ModulePath> get_all_module_paths_worker(Info info, RootedFilePath imported_file_name, Compiler::Program* host) {
    auto all_file_names = make_map<RootedFilePath, ModulePath>();
    auto paths = get_each_file_name_of_module(info.importing_source_file_name, imported_file_name, host, true);
    for (auto p : paths) all_file_names.set(p.file_name, p);
    auto compare_paths = [&](ModulePath a, ModulePath b) -> int { return compare_paths_by_redirect(a, b); };
    auto sorted_paths = make_slice<ModulePath>(0, len(paths));
    for (auto directory = info.source_directory; len(all_file_names) != 0;) {
        Slice<ModulePath> paths_in_directory{};
        for (auto [file_name, p] : all_file_names) {
            if (starts_with_directory(file_name, directory)) {
                paths_in_directory.push(p);
                all_file_names.del(file_name);
            }
        }
        if (len(paths_in_directory) > 0) {
            Slices::sort_func(paths_in_directory, compare_paths);
            sorted_paths.push_all(paths_in_directory);
        }
        auto new_directory = directory.as_path().directory();
        if (new_directory == directory) break;
        directory = new_directory;
    }
    if (len(all_file_names) > 0) {
        auto remaining_paths = Slices::collect(Maps::values(all_file_names));
        Slices::sort_func(remaining_paths, compare_paths);
        sorted_paths.push_all(remaining_paths);
    }
    return sorted_paths;
}

bool module_specifier_contains_node_modules(ModuleSpecifier specifier) { return specifier.contains("/node_modules/"); }

Slice<ModulePath> get_each_file_name_of_module(RootedFilePath importing_file_name, RootedFilePath imported_file_name,
                                               Compiler::Program* host, bool prefer_symlinks) {
    auto imported_path = to_path_key(imported_file_name);
    RootedFilePath reference_redirect{};
    auto output_and_reference = host->get_project_reference_from_source(imported_path);
    if (output_and_reference && output_and_reference->output_dts != "")
        reference_redirect = output_and_reference->output_dts;
    auto redirects = host->get_redirect_targets(imported_path);
    auto imported_file_names = make_slice<RootedFilePath>(0, 2 + len(redirects));
    if (reference_redirect != "") imported_file_names.push(reference_redirect);
    imported_file_names.push(imported_file_name);
    imported_file_names.push_all(redirects);
    auto targets = imported_file_names;
    auto should_filter_ignored_paths = !every(targets, contains_ignored_path);
    auto results = make_slice<ModulePath>(0, 2);
    auto add_targets = [&] {
        for (auto p : targets)
            if (!should_filter_ignored_paths || !contains_ignored_path(p))
                results.push(ModulePath{.file_name = p,
                                        .is_in_node_modules = p.contains_lowercase_directory_sequence("/node_modules/"),
                                        .is_redirect = reference_redirect == p});
    };
    if (!prefer_symlinks) add_targets();
    if (auto symlink_cache = host->get_symlink_cache()) {
        imported_file_name.directory().for_each_ancestor_directory<bool>(
            [&](RootedDirectoryPath real_path_directory) -> Tup2<bool, bool> {
                auto [symlink_set, ok] =
                    symlink_cache->directories_by_realpath()->load(to_path_key(real_path_directory));
                if (!ok) return {false, false};
                if (contains_path(real_path_directory, importing_file_name)) return {false, true};
                for (auto target : targets) {
                    auto [relative, ok] = relative_path_within_directory(real_path_directory, target);
                    if (!ok) continue;
                    symlink_set->range([&](RootedDirectoryPath symlink_directory) -> bool {
                        auto option = symlink_directory.resolve_relative_file(relative);
                        results.push(ModulePath{
                            .file_name = option,
                            .is_in_node_modules = option.contains_lowercase_directory_sequence("/node_modules/"),
                            .is_redirect = target == reference_redirect});
                        should_filter_ignored_paths = true;
                        return true;
                    });
                }
                return {false, false};
            });
    }
    if (prefer_symlinks) add_targets();
    return results;
}

Slice<ModuleSpecifier> compute_module_specifiers(Info info, Slice<ModulePath> module_paths,
                                                 CompilerOptions* compiler_options, SourceFile* importing_source_file,
                                                 Compiler::Program* host, bool for_esm,
                                                 ModuleKind override_import_mode) {
    ModuleSpecifier existing_specifier{};
    for (auto module_path : module_paths) {
        auto target_path = to_path_key(module_path.file_name);
        Node* existing_import{};
        for (auto import_specifier : importing_source_file->imports()) {
            auto resolved_module =
                host->get_resolved_module_from_module_specifier(importing_source_file, import_specifier);
            if (Module::ResolvedModule::is_resolved(resolved_module) && resolved_module->resolved_path == target_path) {
                existing_import = import_specifier;
                break;
            }
        }
        if (existing_import) {
            auto existing_mode = host->get_mode_for_usage_location(importing_source_file, existing_import);
            auto target_mode = override_import_mode;
            if (target_mode == ResolutionModeNone)
                target_mode = host->get_default_resolution_mode_for_file(importing_source_file);
            if (existing_mode != target_mode && existing_mode != ResolutionModeNone
                && target_mode != ResolutionModeNone)
                continue;
            existing_specifier = existing_import->text();
            break;
        }
    }
    if (existing_specifier != "") return slice_of<ModuleSpecifier>(existing_specifier);
    auto imported_file_is_in_node_modules =
        Core::some(module_paths, [&](ModulePath p) { return p.is_in_node_modules; });
    auto import_mode = override_import_mode;
    if (import_mode == ResolutionModeNone)
        import_mode = host->get_default_resolution_mode_for_file(importing_source_file);
    auto allowed_endings =
        get_allowed_endings_in_preferred_order(for_esm, host, compiler_options, importing_source_file, import_mode);
    Slice<ModuleSpecifier> paths_specifiers{};
    Slice<ModuleSpecifier> redirect_paths_specifiers{};
    Slice<ModuleSpecifier> node_modules_specifiers{};
    Slice<ModuleSpecifier> relative_specifiers{};
    for (auto module_path : module_paths) {
        ModuleSpecifier specifier{};
        if (module_path.is_in_node_modules)
            specifier = try_get_module_name_as_node_module(module_path, info, importing_source_file, host,
                                                           compiler_options, for_esm, override_import_mode);
        if (len(specifier) > 0) {
            node_modules_specifiers.push(specifier);
            if (module_path.is_redirect) return node_modules_specifiers;
        }
        auto local = get_local_module_specifier(module_path.file_name, info, compiler_options, host, import_mode,
                                                allowed_endings, module_path.is_redirect || len(specifier) > 0);
        if (len(local) == 0) continue;
        if (module_path.is_redirect) redirect_paths_specifiers.push(local);
        else if (path_is_bare_specifier(local))
            if (module_specifier_contains_node_modules(local)) relative_specifiers.push(local);
            else paths_specifiers.push(local);
        else if (!imported_file_is_in_node_modules || module_path.is_in_node_modules) relative_specifiers.push(local);
    }
    if (len(paths_specifiers) > 0) return paths_specifiers;
    if (len(redirect_paths_specifiers) > 0) return redirect_paths_specifiers;
    if (len(node_modules_specifiers) > 0) return node_modules_specifiers;
    return relative_specifiers;
}

ModuleSpecifier get_local_module_specifier(RootedFilePath module_file_name, Info info,
                                           CompilerOptions* compiler_options, Compiler::Program* host,
                                           ModuleKind import_mode, Slice<ModuleSpecifierEnding> allowed_endings,
                                           bool paths_only) {
    auto paths = compiler_options->paths;
    auto root_dirs = compiler_options->root_dirs;
    if (paths_only && !paths) return "";
    auto source_directory = info.source_directory;
    ModuleSpecifier relative_path{};
    if (len(root_dirs) > 0)
        relative_path = try_get_module_name_from_root_dirs(root_dirs, module_file_name, source_directory,
                                                           allowed_endings, compiler_options, host);
    if (len(relative_path) == 0) {
        auto [relative_path_from_source, ok] = relative_path_from_directory(source_directory, module_file_name);
        auto path = module_file_name.as_string();
        if (ok) path = relative_path_from_source.as_module_specifier().as_string();
        relative_path = process_ending(path, module_file_name, allowed_endings, compiler_options, host);
    }
    if (!paths && !compiler_options->get_resolve_package_json_imports()) {
        if (paths_only) return "";
        return relative_path;
    }
    auto base_directory = host->base_directory();
    if (auto paths_base_path = compiler_options->get_paths_base_path(base_directory); paths_base_path != "")
        base_directory = paths_base_path;
    auto relative_to_base_url = get_relative_path_if_in_same_volume(module_file_name, base_directory);
    if (len(relative_to_base_url) == 0) {
        if (paths_only) return "";
        return relative_path;
    }
    ModuleSpecifier from_package_json_imports{};
    if (!paths_only) {
        from_package_json_imports =
            try_get_module_name_from_package_json_imports(module_file_name, source_directory, compiler_options, host,
                                                          import_mode, prefers_ts_extension(allowed_endings));
    }
    Str from_paths{};
    if ((paths_only || len(from_package_json_imports) == 0) && paths) {
        Str key = module_file_name.as_string() + "\n";
        for (auto ending : allowed_endings) key = key + Strconv::itoa(int(ending));
        if (!info.from_paths->has(key))
            info.from_paths->set(
                key,
                try_get_module_name_from_paths(relative_to_base_url.as_string(), module_file_name, paths,
                                               allowed_endings, base_directory, host, compiler_options));
        from_paths = (*info.from_paths)[key];
    }
    if (paths_only) return from_paths;
    Str maybe_non_relative = len(from_package_json_imports) > 0 ? from_package_json_imports.as_string() : from_paths;
    if (len(maybe_non_relative) == 0) return relative_path;
    if (!path_is_relative(maybe_non_relative)) {
        PathKey project_directory{};
        if (auto config_file_name = compiler_options->config_file_path; config_file_name != "")
            project_directory = to_path_key(config_file_name.directory());
        else project_directory = to_path_key(host->base_directory());
        auto canonical_source_directory = to_path_key(source_directory);
        auto module_path = to_path_key(module_file_name);
        auto source_is_internal = project_directory.contains_path(canonical_source_directory);
        auto target_is_internal = project_directory.contains_path(module_path);
        if (source_is_internal && !target_is_internal || !source_is_internal && target_is_internal)
            return maybe_non_relative;
        auto nearest_target_package_json =
            host->get_nearest_ancestor_directory_with_package_json(module_file_name.directory());
        auto nearest_source_package_json = host->get_nearest_ancestor_directory_with_package_json(source_directory);
        if (!package_json_paths_are_equal(nearest_target_package_json, nearest_source_package_json))
            return maybe_non_relative;
        return relative_path;
    }
    if (Strings::has_prefix(maybe_non_relative, "..")
        || count_path_components(relative_path.as_string()) < count_path_components(maybe_non_relative))
        return relative_path;
    return maybe_non_relative;
}

ModuleSpecifier process_ending(ModuleSpecifier specifier, RootedFilePath source_file_name,
                               Slice<ModuleSpecifierEnding> allowed_endings, CompilerOptions* options,
                               Compiler::Program* host) {
    auto file_name = specifier.as_string();
    if (file_extension_is_one_of(file_name, slice_of<Str>(extension_json, extension_mjs, extension_cjs)))
        return specifier;
    auto no_extension = remove_file_extension(file_name);
    if (file_name == no_extension) return specifier;
    auto js_priority = Slices::index(allowed_endings, ModuleSpecifierEndingJsExtension);
    auto ts_priority = Slices::index(allowed_endings, ModuleSpecifierEndingTsExtension);
    if (file_extension_is_one_of(file_name, slice_of<Str>(extension_mts, extension_cts)) && ts_priority != -1
        && ts_priority < js_priority) {
        return specifier;
    }
    if (file_extension_is_one_of(file_name, slice_of<Str>(extension_dmts, extension_dcts))) {
        auto input_ext = get_declaration_file_extension(file_name);
        return remove_extension(file_name, input_ext) + get_js_extension_for_declaration_file_extension(input_ext);
    }
    if (file_extension_is_one_of(file_name, slice_of<Str>(extension_mts, extension_cts)))
        return no_extension + get_js_extension_for_file(file_name, options);
    if (!file_extension_is_one_of(file_name, slice_of<Str>(extension_dts))
        && file_extension_is_one_of(file_name, slice_of<Str>(extension_ts)) && Strings::contains(file_name, ".d.")) {
        if (auto result = try_get_real_file_name_for_non_js_declaration_file_name(file_name); result != "")
            return result;
    }
    switch (allowed_endings[0]) {
        case ModuleSpecifierEndingMinimal: {
            auto without_index = Strings::trim_suffix(no_extension, "/index");
            if (host != nullptr && without_index != no_extension
                && try_get_any_file_from_path(host, source_file_name.directory()))
                return no_extension;
            return without_index;
        }
        case ModuleSpecifierEndingIndex: return no_extension;
        case ModuleSpecifierEndingJsExtension: return no_extension + get_js_extension_for_file(file_name, options);
        case ModuleSpecifierEndingTsExtension:
            if (is_declaration_file_name(file_name)) {
                int extensionless_priority = -1;
                for (auto [i, e] : enumerate(allowed_endings)) {
                    if (e == ModuleSpecifierEndingMinimal || e == ModuleSpecifierEndingIndex) {
                        extensionless_priority = i;
                        break;
                    }
                }
                if (extensionless_priority != -1 && extensionless_priority < js_priority) return no_extension;
                return no_extension + get_js_extension_for_file(file_name, options);
            }
            return specifier;
        default: Debug::assert_never(Any(allowed_endings[0]), nullptr); return "";
    }
}

ModuleSpecifier try_get_module_name_from_root_dirs(
    Slice<RootedDirectoryPath> root_dirs, RootedFilePath module_file_name, RootedDirectoryPath source_directory,
    Slice<ModuleSpecifierEnding> allowed_endings, CompilerOptions* compiler_options, Compiler::Program* host) {
    auto normalized_target_paths = get_paths_relative_to_root_dirs(module_file_name, root_dirs);
    if (len(normalized_target_paths) == 0) return "";
    auto normalized_source_paths = get_paths_relative_to_root_dirs(source_directory, root_dirs);
    ModuleSpecifier shortest{};
    int shortest_sep_count{};
    for (auto source_path : normalized_source_paths) {
        for (auto target_path : normalized_target_paths) {
            auto candidate = relative_path_from_relative_directory(source_path, target_path).as_module_specifier();
            auto candidate_sep_count = Strings::count(candidate.as_string(), "/");
            if (len(shortest) == 0 || candidate_sep_count < shortest_sep_count) {
                shortest = candidate;
                shortest_sep_count = candidate_sep_count;
            }
        }
    }
    if (len(shortest) == 0) return "";
    return process_ending(shortest, module_file_name, allowed_endings, compiler_options, host);
}

ModuleSpecifier try_get_module_name_as_node_module(ModulePath path_obj, Info info, SourceFile* importing_source_file,
                                                   Compiler::Program* host, CompilerOptions* options, bool for_esm,
                                                   ModuleKind override_mode) {
    auto parts = get_node_module_path_parts(path_obj.file_name);
    if (!parts) return "";
    if (!contains_path(parts->top_level_node_modules_search_root, info.source_directory)) return "";
    auto allowed_endings =
        get_allowed_endings_in_preferred_order(for_esm, host, options, importing_source_file, ResolutionModeNone);
    auto module_specifier = path_obj.file_name.as_string();
    bool is_package_root_path = false;
    if (parts->is_direct_node_modules_file) {
        module_specifier =
            process_ending(path_obj.file_name.as_module_specifier(), path_obj.file_name, allowed_endings, options, host)
                .as_string();
    } else {
        RootedFilePath module_file_name{};
        auto package_root_directory = parts->package_root_directory;
        auto relative_components = Strings::split(parts->package_relative_path.as_string(), "/");
        for (int i = 0;; ++i) {
            auto [package_path, ok] =
                package_root_directory.as_path().relative_to(parts->top_level_node_modules_directory);
            if (!ok) return "";
            auto pkg_json_results = try_directory_with_package_json(
                package_root_directory, parts->package_root_directory, package_path.as_string(), path_obj,
                importing_source_file, host, override_mode, options, allowed_endings);
            auto module_file_to_try = pkg_json_results.module_file_to_try;
            auto resolved_package_root = pkg_json_results.package_root_directory;
            if (pkg_json_results.blocked_by_exports) return "";
            if (pkg_json_results.verbatim_from_exports != "") return pkg_json_results.verbatim_from_exports;
            if (resolved_package_root != "") {
                module_specifier = resolved_package_root.as_string();
                is_package_root_path = true;
                break;
            }
            if (len(module_file_name) == 0) module_file_name = module_file_to_try;
            if (i >= len(relative_components) - 1) {
                module_specifier = process_ending(module_file_name.as_module_specifier(), module_file_name,
                                                  allowed_endings, options, host)
                                       .as_string();
                break;
            }
            package_root_directory = package_root_directory.resolve_directory(relative_components[i]);
        }
    }
    if (path_obj.is_redirect && !is_package_root_path) return "";
    auto node_modules_prefix = ensure_trailing_directory_separator(parts->top_level_node_modules_directory.as_string());
    if (!Strings::has_prefix(module_specifier, node_modules_prefix)) return "";
    return Module::get_package_name_from_types_package_name(module_specifier.from(len(node_modules_prefix)));
}

PkgJsonDirAttemptResult try_directory_with_package_json(
    RootedDirectoryPath package_root_directory, RootedDirectoryPath package_base_directory, Str package_name,
    ModulePath path_obj, SourceFile* importing_source_file, Compiler::Program* host, ModuleKind override_mode,
    CompilerOptions* options, Slice<ModuleSpecifierEnding> allowed_endings) {
    auto package_json_path = package_root_directory.resolve_file("package.json");
    auto module_file_to_try = path_obj.file_name;
    bool maybe_blocked_by_types_versions = false;
    auto package_json = host->get_package_json_info(package_json_path);
    if (!package_json) {
        auto [relative, ok] = module_file_to_try.relative_to(package_base_directory);
        if (!ok) panic(Str("module file was not contained by package root"));
        auto file_name = relative.as_string();
        if (file_name == "index.d.ts" || file_name == "index.js" || file_name == "index.ts" || file_name == "index.tsx")
            return PkgJsonDirAttemptResult{.module_file_to_try = module_file_to_try,
                                           .package_root_directory = package_root_directory};
        else return PkgJsonDirAttemptResult{.module_file_to_try = module_file_to_try};
    }
    auto import_mode = override_mode;
    if (import_mode == ResolutionModeNone)
        import_mode = host->get_default_resolution_mode_for_file(importing_source_file);
    auto package_json_content = PackageJson::InfoCacheEntry::get_contents(package_json);
    if (options->get_resolve_package_json_exports()) {
        auto package_name2 = Module::get_package_name_from_types_package_name(package_name);
        if (path_obj.file_name.extension_is_one_of(few<Str>(extension_cjs, extension_cts, extension_dcts)))
            import_mode = ResolutionModeCommonJS;
        else if (path_obj.file_name.extension_is_one_of(few<Str>(extension_mjs, extension_mts, extension_dmts)))
            import_mode = ResolutionModeESM;
        auto conditions = Module::get_conditions(options, import_mode);
        ModuleSpecifier from_exports{};
        if (package_json_content && package_json_content->exports.type != PackageJson::JSONValueTypeNotPresent) {
            from_exports = try_get_module_name_from_exports(options, host, path_obj.file_name, package_root_directory,
                                                            package_name2, package_json_content->exports, conditions);
        }
        if (len(from_exports) > 0) return PkgJsonDirAttemptResult{.verbatim_from_exports = from_exports};
        if (package_json_content && package_json_content->exports.type != PackageJson::JSONValueTypeNotPresent)
            return PkgJsonDirAttemptResult{.module_file_to_try = module_file_to_try, .blocked_by_exports = true};
    }
    PackageJson::VersionPaths version_paths{};
    if (package_json_content && package_json_content->types_versions.type == PackageJson::JSONValueTypeObject)
        version_paths = package_json_content->get_version_paths(nullptr);
    if (version_paths.get_paths()) {
        auto [sub_module_name, ok] = module_file_to_try.relative_to(package_root_directory);
        if (!ok) panic(Str("module file was not contained by package root"));
        auto from_paths =
            try_get_module_name_from_paths(sub_module_name.as_string(), module_file_to_try, version_paths.get_paths(),
                                           allowed_endings, package_root_directory, host, options);
        if (len(from_paths) == 0) maybe_blocked_by_types_versions = true;
        else module_file_to_try = package_root_directory.resolve_file(from_paths);
    }
    Str main_file_relative = "index.js";
    if (package_json_content) {
        if (package_json_content->typings.type == PackageJson::JSONValueTypeString)
            main_file_relative = package_json_content->typings.text;
        else if (package_json_content->types.type == PackageJson::JSONValueTypeString)
            main_file_relative = package_json_content->types.text;
        else if (package_json_content->main.type == PackageJson::JSONValueTypeString)
            main_file_relative = package_json_content->main.text;
    }
    if (len(main_file_relative) > 0
        && !(
            maybe_blocked_by_types_versions
            && Module::match_pattern_or_exact(Module::try_parse_patterns(version_paths.get_paths()), main_file_relative)
                != Pattern{})) {
        Str package_type = "";
        if (package_json_content) package_type = package_json_content->type.text;
        if (is_package_main_file(module_file_to_try, package_root_directory, main_file_relative, package_type))
            return PkgJsonDirAttemptResult{.module_file_to_try = module_file_to_try,
                                           .package_root_directory = package_root_directory};
    }
    return PkgJsonDirAttemptResult{.module_file_to_try = module_file_to_try};
}

bool is_package_main_file(RootedFilePath module_file_name, RootedDirectoryPath package_root_directory,
                          Str main_file_relative, Str package_type) {
    auto main_is_directory = has_trailing_directory_separator(main_file_relative);
    auto main_export_file = package_root_directory.resolve_file(main_file_relative);
    if (!main_is_directory
        && TsPath::compare_paths(main_export_file.remove_file_extension(), module_file_name.remove_file_extension())
            == 0) {
        return true;
    }
    RootedDirectoryPath main_export_directory = main_export_file;
    return package_type != "module"
        && !module_file_name.extension_is_one_of(extensions_not_supporting_extensionless_resolution)
        && TsPath::compare_paths(module_file_name.directory(), main_export_directory) == 0
        && remove_file_extension(module_file_name.base_name()) == "index";
}

ModuleSpecifier try_get_module_name_from_exports(CompilerOptions* options, Compiler::Program* host,
                                                 RootedFilePath target_file_name, RootedDirectoryPath package_directory,
                                                 Str package_name, PackageJson::JSONValue exports,
                                                 Slice<Str> conditions) {
    if (exports.is_subpaths()) {
        for (auto [k, subk] : each(exports.members)) {
            auto sub_package_name = resolve_path_without_trailing_directory_separator(package_name, slice_of<Str>(k));
            MatchingMode mode = MatchingModeExact;
            if (Strings::has_suffix(k, "/")) mode = MatchingModeDirectory;
            else if (Strings::contains(k, "*")) mode = MatchingModePattern;
            auto result =
                try_get_module_name_from_exports_or_imports(options, host, target_file_name, package_directory,
                                                            sub_package_name, subk, conditions, mode, false, false);
            if (len(result) > 0) return result;
        }
    }
    return try_get_module_name_from_exports_or_imports(options, host, target_file_name, package_directory, package_name,
                                                       exports, conditions, MatchingModeExact, false, false);
}

ModuleSpecifier try_get_module_name_from_package_json_imports(RootedFilePath module_file_name,
                                                              RootedDirectoryPath source_directory,
                                                              CompilerOptions* options, Compiler::Program* host,
                                                              ModuleKind import_mode, bool prefer_ts_extension) {
    if (!options->get_resolve_package_json_imports()) return "";
    auto ancestor_directory_with_package_json =
        host->get_nearest_ancestor_directory_with_package_json(source_directory);
    if (len(ancestor_directory_with_package_json) == 0) return "";
    auto package_json_path = ancestor_directory_with_package_json.resolve_file("package.json");
    auto info = host->get_package_json_info(package_json_path);
    if (!info) return "";
    auto imports = PackageJson::InfoCacheEntry::get_contents(info)->imports;
    switch (imports.type) {
        case PackageJson::JSONValueTypeNotPresent: case PackageJson::JSONValueTypeArray:
        case PackageJson::JSONValueTypeString: return "";
        case PackageJson::JSONValueTypeObject: {
            auto conditions = Module::get_conditions(options, import_mode);
            auto top = imports.members;
            for (auto [k, value] : each(top)) {
                if (k == "#" || k == "#/" || !Strings::has_prefix(k, "#")) continue;
                if (Strings::has_prefix(k, "#/")
                    && options->get_module_resolution_kind() != ModuleResolutionKindNodeNext
                    && options->get_module_resolution_kind() != ModuleResolutionKindBundler) {
                    continue;
                }
                MatchingMode mode = MatchingModeExact;
                if (Strings::has_suffix(k, "/")) mode = MatchingModeDirectory;
                else if (Strings::contains(k, "*")) mode = MatchingModePattern;
                auto result = try_get_module_name_from_exports_or_imports(
                    options, host, module_file_name, ancestor_directory_with_package_json, k, value, conditions, mode,
                    true, prefer_ts_extension);
                if (len(result) > 0) return result;
            }
            break;
        }
    }
    return "";
}

Str try_get_module_name_from_paths(Str relative_to_base_url, RootedFilePath file_name,
                                   Collections::OrderedMap<Str, Slice<Str>>* paths,
                                   Slice<ModuleSpecifierEnding> allowed_endings, RootedDirectoryPath base_directory,
                                   Compiler::Program* host, CompilerOptions* compiler_options) {
    for (auto [key, values] : each(paths)) {
        for (auto pattern_text : values) {
            auto normalized = normalize_path(pattern_text);
            auto pattern = resolve_path_pattern_if_in_same_volume(normalized, base_directory);
            if (len(pattern) == 0) pattern = normalized;
            auto [prefix, suffix, ok] = Strings::cut(pattern, "*");
            Slice<SpecPair> candidates{};
            for (auto ending : allowed_endings) {
                auto result = process_ending(relative_to_base_url, file_name, slice_of<ModuleSpecifierEnding>(ending),
                                             compiler_options, host);
                candidates.push(SpecPair{.ending = ending, .value = result});
            }
            if (len(try_get_extension_from_path(pattern)) > 0)
                candidates.push(SpecPair{.ending = ModuleSpecifierEndingJsExtension, .value = relative_to_base_url});
            if (ok) {
                for (auto c : candidates) {
                    auto value = c.value.as_string();
                    if (len(value) >= len(prefix) + len(suffix) && Strings::has_prefix(value, prefix)
                        && Strings::has_suffix(value, suffix)
                        && validate_ending(c, relative_to_base_url, file_name, compiler_options, host)) {
                        auto matched_star = value.sub(len(prefix), len(value) - len(suffix));
                        if (!path_is_relative(matched_star)) return replace_first_star(key, matched_star);
                    }
                }
            } else if (Core::some(candidates,
                                  [&](SpecPair c) {
                                      return c.ending != ModuleSpecifierEndingMinimal && pattern == c.value.as_string();
                                  })
                       || Core::some(candidates, [&](SpecPair c) {
                              return c.ending == ModuleSpecifierEndingMinimal && pattern == c.value.as_string()
                                  && validate_ending(c, relative_to_base_url, file_name, compiler_options, host);
                          })) {
                return key;
            }
        }
    }
    return "";
}

bool validate_ending(SpecPair c, Str relative_to_base_url, RootedFilePath file_name, CompilerOptions* compiler_options,
                     Compiler::Program* host) {
    return c.ending != ModuleSpecifierEndingMinimal
        || c.value
        == process_ending(relative_to_base_url, file_name, slice_of<ModuleSpecifierEnding>(c.ending), compiler_options,
                          host);
}

Str try_get_module_name_from_exports_or_imports(CompilerOptions* options, Compiler::Program* host,
                                                RootedFilePath target_file_name, RootedDirectoryPath package_directory,
                                                Str package_name, PackageJson::JSONValue exports, Slice<Str> conditions,
                                                MatchingMode mode, bool is_imports, bool prefer_ts_extension) {
    ModuleSpecifier package_specifier = package_name;
    switch (exports.type) {
        case PackageJson::JSONValueTypeNotPresent: return "";
        case PackageJson::JSONValueTypeString: {
            auto str_value = exports.text;
            RootedFilePath output_file{};
            RootedFilePath declaration_file{};
            if (is_imports) {
                output_file = OutputPaths::get_output_js_file_name_worker(target_file_name, options, host);
                declaration_file =
                    OutputPaths::get_output_declaration_file_name_worker(target_file_name, options, host);
            }
            RootedFilePath extension_swapped_target{};
            if (target_file_name.has_ts_file_extension()) {
                extension_swapped_target = target_file_name.remove_file_extension().append_suffix(
                    Module::try_get_js_extension_for_file_name(target_file_name, options));
            }
            auto can_try_ts_extension = prefer_ts_extension && target_file_name.has_implementation_ts_file_extension();
            switch (mode) {
                case MatchingModeExact: {
                    if (has_trailing_directory_separator(str_value)) return "";
                    auto resolved_target = package_directory.resolve_file(str_value);
                    auto is_target = [&](RootedFilePath file) {
                        return len(file) > 0 && TsPath::compare_paths(file, resolved_target) == 0;
                    };
                    if (is_target(extension_swapped_target) || is_target(target_file_name) || is_target(output_file)
                        || is_target(declaration_file))
                        return package_name;
                    break;
                }
                case MatchingModeDirectory: {
                    auto resolved_target =
                        package_directory.resolve_directory(remove_trailing_directory_separator(str_value));
                    if (can_try_ts_extension && contains_path(target_file_name, resolved_target)) {
                        auto [fragment, _1] = relative_path_from_directory(resolved_target, target_file_name);
                        return package_specifier.resolve(slice_of<Str>(str_value, fragment.as_string())).as_string();
                    }
                    auto fragment_of = [&](RootedFilePath file) -> Tup2<RelativePath, bool> {
                        if (len(file) == 0 || !contains_path(resolved_target, file)) return {};
                        return relative_path_from_directory(resolved_target, file);
                    };
                    for (auto file :
                         {extension_swapped_target, can_try_ts_extension ? RootedFilePath() : target_file_name})
                        if (auto [fragment, ok] = fragment_of(file); ok)
                            return package_specifier.resolve(slice_of<Str>(str_value, fragment.as_string()))
                                .as_string();
                    if (auto [fragment, ok] = fragment_of(output_file); ok)
                        return package_specifier.combine_relative(fragment).as_string();
                    if (auto [fragment, ok] = fragment_of(declaration_file); ok) {
                        auto js_extension = get_js_extension_for_file_name(declaration_file, options);
                        return package_specifier.combine_relative(fragment.change_extension(js_extension)).as_string();
                    }
                    break;
                }
                case MatchingModePattern: {
                    auto path_or_pattern = resolve_path(package_directory.as_string(), slice_of<Str>(str_value));
                    auto [leading_slice, trailing_slice, _6] = Strings::cut(path_or_pattern, "*");
                    auto name_for = [&](RootedFilePath file) -> Tup2<Str, bool> {
                        auto path = file.as_string();
                        if (path == "" || len(path) < len(leading_slice) + len(trailing_slice)
                            || !Strings::has_prefix(path, leading_slice) || !Strings::has_suffix(path, trailing_slice))
                            return {};
                        return {replace_first_star(package_name,
                                                   path.sub(len(leading_slice), len(path) - len(trailing_slice))),
                                true};
                    };
                    if (can_try_ts_extension)
                        if (auto [name, ok] = name_for(target_file_name); ok) return name;
                    for (auto file : {extension_swapped_target, target_file_name, output_file})
                        if (auto [name, ok] = name_for(file); ok) return name;
                    if (auto [name, ok] = name_for(declaration_file); ok) {
                        auto js_extension = Module::try_get_js_extension_for_file_name(declaration_file, options);
                        if (len(js_extension) > 0) return change_full_extension(name, js_extension);
                    }
                    break;
                }
            }
            return "";
        }
        case PackageJson::JSONValueTypeArray: {
            auto arr = exports.items;
            for (auto e : arr) {
                auto result = try_get_module_name_from_exports_or_imports(
                    options, host, target_file_name, package_directory, package_name, e, conditions, mode, is_imports,
                    prefer_ts_extension);
                if (len(result) > 0) return result;
            }
            break;
        }
        case PackageJson::JSONValueTypeObject: {
            auto obj = exports.members;
            for (auto [key, value] : each(obj)) {
                if (key == "default" || Slices::contains(conditions, key)
                    || Slices::contains(conditions, "types") && Module::is_applicable_versioned_types_key(key)) {
                    auto result = try_get_module_name_from_exports_or_imports(
                        options, host, target_file_name, package_directory, package_name, value, conditions, mode,
                        is_imports, prefer_ts_extension);
                    if (len(result) > 0) return result;
                }
            }
            break;
        }
        case PackageJson::JSONValueTypeNull: return "";
    }
    return "";
}

}
