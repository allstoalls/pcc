// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Module {
DefaultResolver* new_resolver(Vfs::FS* fs, RootedDirectoryPath base_directory, CompilerOptions* compiler_options) {
    if (base_directory == "") panic(Str("resolver must have a rooted base directory"));
    return create(DefaultResolver{.compiler_options = compiler_options, .fs = fs, .base_directory = base_directory});
}

ResolvedModule* resolve_config(Str module_name, RootedFilePath containing_file, Vfs::FS* fs) {
    auto resolver = new_resolver(fs, containing_file.directory(),
                                 create(CompilerOptions{.module_resolution = ModuleResolutionKindNodeNext}));
    return resolver->resolve_config(module_name, containing_file);
}

ResolutionState* new_resolution_state(
    Str name, RootedDirectoryPath containing_directory, bool is_type_reference_directive, ModuleKind resolution_mode,
    CompilerOptions* compiler_options, TsOptions::ParsedCommandLine* redirected_reference, DefaultResolver* resolver,
    Tracer* trace_builder);

struct ResolutionState {
    DefaultResolver* resolver{};
    Tracer* tracer{};
    template <class... A> void trace(Message* message, const A&... args) {
        if (tracer) Tracer::write(tracer, message, Args(args...));
    }
    Str name{};
    RootedDirectoryPath containing_directory{};
    bool is_config_lookup{};
    NodeResolutionFeatures features{};
    bool esm_mode{};
    Slice<Str> conditions{};
    Extensions extensions{};
    CompilerOptions* compiler_options{};
    bool resolve_package_directory_only{};
    bool candidate_ending_is_from_config{};
    bool resolved_package_directory{};
    Slice<Diagnostic*> diagnostics{};
    Func<void(Message*, Slice<Any>)> get_trace_func();
    ResolvedTypeReferenceDirective* resolve_type_reference_directive(Slice<RootedDirectoryPath> type_roots,
                                                                     bool from_config,
                                                                     bool from_inferred_types_containing_file) {
        if (len(type_roots) > 0) {
            if (tracer)
                trace(Resolving_with_primary_search_path_0,
                      Strings::join(Core::map<RootedDirectoryPath, Str>(
                                        type_roots, [&](RootedDirectoryPath root) -> Str { return root.as_string(); }),
                                    ", "));
            for (auto type_root : type_roots)
                if (auto found = load_from_type_root(type_root, from_config))
                    return create_resolved_type_reference_directive(found, true);
        } else if (tracer) trace(Root_directory_cannot_be_determined_skipping_primary_search_paths);
        Resolved* resolved_{};
        if (!from_config || !from_inferred_types_containing_file) {
            if (tracer) trace(Looking_up_in_node_modules_folder_initial_location_0, containing_directory.as_string());
            if (!is_external_module_name_relative(name)) {
                resolved_ = load_module_from_nearest_node_modules_directory(false);
            } else {
                auto candidate = normalize_path_for_cjs_resolution(containing_directory, name);
                resolved_ = node_load_module_by_relative_name(ExtensionsDeclaration, candidate, true);
            }
        } else if (tracer)
            trace(
                Resolving_type_reference_directive_for_program_that_specifies_custom_typeRoots_skipping_lookup_in_node_modules_folder);
        return create_resolved_type_reference_directive(resolved_, false);
    }

    ResolutionCandidate get_candidate_from_type_root(RootedDirectoryPath type_root) {
        auto name_for_lookup = name;
        if (type_root.base_name() == "@types" && type_root.as_path().directory().base_name() == "node_modules")
            name_for_lookup = mangle_scoped_package_name(name);
        return resolution_candidate_from_directory_path(type_root, name_for_lookup);
    }

    Str mangle_scoped_package_name(Str name) {
        auto mangled = Module::mangle_scoped_package_name(name);
        if (tracer && mangled != name) trace(Scoped_package_detected_looking_in_0, mangled);
        return mangled;
    }

    Resolved* load_from_type_root(RootedDirectoryPath type_root, bool also_file) {
        auto candidate = get_candidate_from_type_root(type_root);
        if (!resolver->fs->directory_exists(type_root)) {
            trace(Directory_0_does_not_exist_skipping_all_lookups_in_it, type_root);
            return nullptr;
        }
        if (also_file && !candidate.has_trailing_directory_separator())
            if (auto file = load_module_from_file(ExtensionsDeclaration, candidate)) return with_package_of_file(file);
        return load_node_module_from_directory(ExtensionsDeclaration, candidate, true);
    }

    Resolved* with_package_of_file(Resolved* file) {
        if (auto package_directory = node_module_package_root_for_file(file->path); package_directory != "")
            file->package_id = get_package_id(file->path, get_package_json_info(package_directory));
        return file;
    }

    Resolved* resolve_from_type_root() {
        for (auto type_root : compiler_options->type_roots)
            if (auto found = load_from_type_root(type_root, true)) return found;
        return nullptr;
    }

    PackageJson::InfoCacheEntry* get_package_scope_for_path(RootedDirectoryPath directory) {
        return directory
            .for_each_ancestor_directory<PackageJson::InfoCacheEntry*>(
                [&](RootedDirectoryPath directory) -> Tup2<PackageJson::InfoCacheEntry*, bool> {
                    auto result = get_package_json_info(directory);
                    return {result, result != nullptr};
                })
            .a;
    }

    ResolvedModule* resolve_node_like() {
        if (tracer) {
            auto conditions = Strings::join(
                Core::map<Str, Str>(this->conditions, [&](Str c) -> Str { return Str("'") + c + "'"; }), ", ");
            trace(Resolving_in_0_mode_with_conditions_1, esm_mode ? Str("ESM") : Str("CJS"), conditions);
        }
        auto result = resolve_node_like_worker();
        if (resolved_package_directory && !is_config_lookup && (features & NodeResolutionFeaturesExports)
            && (extensions & (ExtensionsTypeScript | ExtensionsDeclaration)) && !is_external_module_name_relative(name)
            && ResolvedModule::is_resolved(result) && result->is_external_library_import
            && !extension_is_ok(ExtensionsTypeScript | ExtensionsDeclaration, result->extension)
            && Slices::contains(this->conditions, "import")) {
            trace(
                Resolution_of_non_relative_name_failed_trying_with_modern_Node_resolution_features_disabled_to_see_if_npm_library_needs_configuration_update);
            features = features & ~NodeResolutionFeaturesExports;
            extensions = extensions & (ExtensionsTypeScript | ExtensionsDeclaration);
            auto diagnostics_count = len(diagnostics);
            if (auto diagnostic_result = resolve_node_like_worker();
                ResolvedModule::is_resolved(diagnostic_result) && diagnostic_result->is_external_library_import) {
                result->alternate_result = diagnostic_result->resolved_file_name;
            }
            diagnostics = diagnostics.to(diagnostics_count);
        }
        return result;
    }

    ResolvedModule* resolve_node_like_worker() {
        if (auto resolved = try_load_module_using_optional_resolution_settings())
            return create_resolved_module_handling_symlink(resolved);
        if (!is_external_module_name_relative(name)) {
            if ((features & NodeResolutionFeaturesImports) && Strings::has_prefix(name, "#")) {
                if (auto resolved = load_module_from_imports())
                    return create_resolved_module_handling_symlink(resolved);
            }
            if (features & NodeResolutionFeaturesSelfName) {
                if (auto resolved = load_module_from_self_name_reference())
                    return create_resolved_module_handling_symlink(resolved);
            }
            if (Strings::contains(name, ":")) {
                if (tracer)
                    trace(Skipping_module_0_that_looks_like_an_absolute_URI_target_file_types_Colon_1, name,
                          Module::extensions_string(extensions));
                return create_resolved_module(nullptr, false);
            }
            if (tracer)
                trace(Loading_module_0_from_node_modules_folder_target_file_types_Colon_1, name,
                      Module::extensions_string(extensions));
            if (auto resolved = load_module_from_nearest_node_modules_directory(false))
                return create_resolved_module_handling_symlink(resolved);
            if (extensions & ExtensionsDeclaration) {
                if (auto resolved = resolve_from_type_root()) return create_resolved_module_handling_symlink(resolved);
            }
        } else {
            auto candidate = normalize_path_for_cjs_resolution(containing_directory, name);
            auto resolved = node_load_module_by_relative_name(extensions, candidate, true);
            return create_resolved_module(
                resolved, resolved && resolved->path.contains_lowercase_directory_sequence("/node_modules/"));
        }
        return create_resolved_module(nullptr, false);
    }

    Resolved* load_module_from_self_name_reference() {
        auto scope = get_package_scope_for_path(containing_directory);
        if (!PackageJson::InfoCacheEntry::exists(scope) || scope->contents->exports.is_falsy()) return nullptr;
        if (scope->contents->name.type != PackageJson::JSONValueTypeString) return nullptr;
        auto parts = get_path_components(this->name);
        auto name_parts = get_path_components(scope->contents->name.text);
        if (len(parts) < len(name_parts) || !Slices::equal(name_parts, parts.to(len(name_parts)))) return nullptr;
        auto trailing_parts = parts.from(len(name_parts));
        Str subpath = len(trailing_parts) > 0 ? combine_paths(".", trailing_parts) : ".";
        if (compiler_options->get_allow_js()
            && !containing_directory.contains_lowercase_directory_sequence("/node_modules/"))
            return load_module_from_exports(scope, extensions, subpath);
        auto priority_extensions = extensions & (ExtensionsTypeScript | ExtensionsDeclaration);
        auto secondary_extensions = extensions & ~(ExtensionsTypeScript | ExtensionsDeclaration);
        if (auto resolved = load_module_from_exports(scope, priority_extensions, subpath)) return resolved;
        return load_module_from_exports(scope, secondary_extensions, subpath);
    }

    Resolved* load_module_from_imports() {
        if (name == "#" || Strings::has_prefix(name, "#/") && !(features & NodeResolutionFeaturesImportsPatternRoot)) {
            trace(Invalid_import_specifier_0_has_no_possible_resolutions, name);
            return nullptr;
        }
        auto directory_path = containing_directory;
        auto scope = get_package_scope_for_path(directory_path);
        if (!PackageJson::InfoCacheEntry::exists(scope)) {
            if (tracer)
                trace(Directory_0_has_no_containing_package_json_scope_Imports_will_not_resolve,
                      directory_path.as_string());
            return nullptr;
        }
        if (scope->contents->imports.type != PackageJson::JSONValueTypeObject) {
            trace(X_package_json_scope_0_has_no_imports_defined, scope->package_directory);
            return nullptr;
        }
        if (auto result =
                load_module_from_exports_or_imports(extensions, name, scope->contents->imports.members, scope, true))
            return result;
        trace(Import_specifier_0_does_not_exist_in_package_json_scope_at_path_1, name, scope->package_directory);
        return nullptr;
    }

    Resolved* load_module_from_exports(PackageJson::InfoCacheEntry* package_info, Extensions ext, Str subpath) {
        if (!PackageJson::InfoCacheEntry::exists(package_info) || package_info->contents->exports.is_falsy())
            return nullptr;
        if (subpath == ".") {
            PackageJson::JSONValue main_export{};
            switch (package_info->contents->exports.type) {
                case PackageJson::JSONValueTypeString:
                case PackageJson::JSONValueTypeArray: main_export = package_info->contents->exports; break;
                case PackageJson::JSONValueTypeObject:
                    if (package_info->contents->exports.is_conditions()) main_export = package_info->contents->exports;
                    else if (auto [dot, ok] = package_info->contents->exports.members->get("."); ok) main_export = dot;
                    break;
            }
            if (main_export.type != PackageJson::JSONValueTypeNotPresent)
                return load_module_from_target_export_or_import(ext, subpath, package_info, false, main_export, "",
                                                                false, ".");
        } else if (package_info->contents->exports.type == PackageJson::JSONValueTypeObject
                   && package_info->contents->exports.is_subpaths()) {
            if (auto result = load_module_from_exports_or_imports(ext, subpath, package_info->contents->exports.members,
                                                                  package_info, false)) {
                return result;
            }
        }
        trace(Export_specifier_0_does_not_exist_in_package_json_scope_at_path_1, subpath,
              package_info->package_directory);
        return nullptr;
    }

    Resolved* load_module_from_exports_or_imports(Extensions extensions, Str module_name,
                                                  Collections::OrderedMap<Str, PackageJson::JSONValue>* lookup_table,
                                                  PackageJson::InfoCacheEntry* scope, bool is_imports) {
        if (!Strings::has_suffix(module_name, "/") && !Strings::contains(module_name, "*")) {
            if (auto [target, ok] = lookup_table->get(module_name); ok)
                return load_module_from_target_export_or_import(extensions, module_name, scope, is_imports, target, "",
                                                                false, module_name);
        }
        auto expanding_keys =
            make_slice<Str>(0, Collections::OrderedMap<Str, PackageJson::JSONValue>::size(lookup_table));
        for (auto [key, _] : each(lookup_table))
            if (Strings::count(key, "*") == 1 || Strings::has_suffix(key, "/")) expanding_keys.push(key);
        Slices::sort_func(expanding_keys, compare_pattern_keys);
        for (auto potential_target : expanding_keys) {
            auto load = [&](Str subpath, bool is_pattern) {
                return load_module_from_target_export_or_import(extensions, module_name, scope, is_imports,
                                                                lookup_table->get_or_zero(potential_target), subpath,
                                                                is_pattern, potential_target);
            };
            auto star = Strings::index(potential_target, "*");
            if ((features & NodeResolutionFeaturesExportsPatternTrailers)
                && matches_pattern_with_trailer(potential_target, module_name))
                return load(module_name.sub(star, len(module_name) - (len(potential_target) - 1 - star)), true);
            if (Strings::has_suffix(potential_target, "*")
                && Strings::has_prefix(module_name, potential_target.to(len(potential_target) - 1)))
                return load(module_name.from(len(potential_target) - 1), true);
            if (Strings::has_prefix(module_name, potential_target))
                return load(module_name.from(len(potential_target)), false);
        }
        return nullptr;
    }

    Resolved* load_module_from_target_export_or_import(Extensions extensions, Str module_name,
                                                       PackageJson::InfoCacheEntry* scope, bool is_imports,
                                                       PackageJson::JSONValue target, Str subpath, bool is_pattern,
                                                       Str key) {
        Later at_end;
        auto invalid = [&]() -> Resolved* {
            trace(X_package_json_scope_0_has_invalid_type_for_target_of_specifier_1, scope->package_directory,
                  module_name);
            return nullptr;
        };
        switch (target.type) {
            case PackageJson::JSONValueTypeString: {
                auto target_string = target.text;
                if (!is_pattern && len(subpath) > 0 && !Strings::has_suffix(target_string, "/")) return invalid();
                if (!Strings::has_prefix(target_string, "./")) {
                    if (is_imports && !Strings::has_prefix(target_string, "../")
                        && !Strings::has_prefix(target_string, "/") && !is_rooted_disk_path(target_string)) {
                        auto combined_lookup = target_string + subpath;
                        if (is_pattern) combined_lookup = Strings::replace_all(target_string, "*", subpath);
                        auto scope_containing_directory =
                            ensure_trailing_directory_separator(scope->package_directory.as_string());
                        if (tracer) {
                            trace(Using_0_subpath_1_with_target_2, Str("imports"), key, combined_lookup);
                            trace(Resolving_module_0_from_1, combined_lookup, scope_containing_directory);
                        }
                        Str name = this->name;
                        RootedDirectoryPath containing_directory = this->containing_directory;
                        this->name = combined_lookup;
                        this->containing_directory = scope->package_directory;
                        at_end.set([=, this]() mutable {
                            this->name = name;
                            this->containing_directory = containing_directory;
                        });
                        if (auto result = resolve_node_like(); ResolvedModule::is_resolved(result)) {
                            return create(Resolved{
                                .path = result->resolved_file_name, .extension = result->extension,
                                .package_id = result->package_id, .original_path = result->original_path,
                                .resolved_using_ts_extension = result->resolved_using_ts_extension});
                        }
                        return nullptr;
                    }
                    return invalid();
                }
                Slice<Str> parts = path_is_relative(target_string) ? get_path_components(target_string).from(1)
                                                                   : get_path_components(target_string);
                auto leaves_package = [](Slice<Str> parts) {
                    return Slices::contains(parts, "..") || Slices::contains(parts, ".")
                        || Slices::contains(parts, "node_modules");
                };
                if (leaves_package(parts.from(1)) || leaves_package(get_path_components(subpath))) return invalid();
                Str target_path =
                    is_pattern ? Strings::replace_all(target_string, "*", subpath) : target_string + subpath;
                if (tracer)
                    trace(Using_0_subpath_1_with_target_2, is_imports ? Str("imports") : "exports", key, target_path);
                auto final_path = resolution_candidate_from_directory_path(scope->package_directory, target_path);
                if (auto input_link = try_load_input_file_for_path(
                        final_path, subpath, scope->package_directory.resolve_file("package.json"), is_imports)) {
                    input_link->package_id = get_package_id(input_link->path, scope);
                    return input_link;
                }
                if (auto result = load_file_name_from_package_json_field(extensions, final_path, target_string)) {
                    result->package_id = get_package_id(result->path, scope);
                    return result;
                }
                return nullptr;
            }
            case PackageJson::JSONValueTypeObject: {
                trace(Entering_conditional_exports);
                for (auto [condition, sub_target] : each(target.members)) {
                    if (condition_matches(condition)) {
                        if (tracer) trace(Matched_0_condition_1, is_imports ? Str("imports") : "exports", condition);
                        if (auto result = load_module_from_target_export_or_import(
                                extensions, module_name, scope, is_imports, sub_target, subpath, is_pattern, key)) {
                            if (Resolved::is_resolved(result) && tracer) trace(Resolved_under_condition_0, condition);
                            trace(Exiting_conditional_exports);
                            return result;
                        } else if (tracer) trace(Failed_to_resolve_under_condition_0, condition);
                    } else {
                        trace(Saw_non_matching_condition_0, condition);
                    }
                }
                trace(Exiting_conditional_exports);
                return nullptr;
            }
            case PackageJson::JSONValueTypeArray:
                if (len(target.items) == 0) return invalid();
                for (auto elem : target.items) {
                    if (auto result = load_module_from_target_export_or_import(
                            extensions, module_name, scope, is_imports, elem, subpath, is_pattern, key)) {
                        return result;
                    }
                }
                break;
            case PackageJson::JSONValueTypeNull:
                trace(X_package_json_scope_0_explicitly_maps_specifier_1_to_null, scope->package_directory,
                      module_name);
                return create<Resolved>();
        }
        return invalid();
    }

    Resolved* try_load_input_file_for_path(ResolutionCandidate final_candidate, Str entry, RootedFilePath package_path,
                                           bool is_imports) {
        if (final_candidate.directory_only) return nullptr;
        auto final_path = final_candidate.path;
        RootedFilePath final_file_name = final_path;
        if (!is_config_lookup && (compiler_options->declaration_dir != "" || compiler_options->out_dir != "")
            && !final_file_name.contains_lowercase_directory_sequence("/node_modules/")
            && (compiler_options->config_file_path == ""
                || contains_path(package_path.directory(), compiler_options->config_file_path))) {
            RootedDirectoryPath root_dir{};
            if (compiler_options->root_dir != "") {
                root_dir = compiler_options->root_dir;
            } else if (compiler_options->config_file_path != "") {
                root_dir = compiler_options->config_file_path.directory();
            } else {
                auto diagnostic = new_diagnostic(
                    nullptr, TextRange{},
                    is_imports
                        ? The_project_root_is_ambiguous_but_is_required_to_resolve_import_map_entry_0_in_file_1_Supply_the_rootDir_compiler_option_to_disambiguate
                        : The_project_root_is_ambiguous_but_is_required_to_resolve_export_map_entry_0_in_file_1_Supply_the_rootDir_compiler_option_to_disambiguate,
                    Args(entry == "" ? Str(".") : entry, package_path.as_string()));
                diagnostics.push(diagnostic);
                return create<Resolved>();
            }
            auto candidate_directories = get_output_directories();
            for (auto candidate_dir : candidate_directories) {
                if (auto [path_fragment, ok] = relative_path_within_directory(candidate_dir, final_file_name); ok) {
                    auto possible_input_base = root_dir.resolve_relative_file(path_fragment);
                    auto js_and_dts_extensions = slice_of<Str>(
                        TsPath::extension_mjs, TsPath::extension_cjs, TsPath::extension_js, TsPath::extension_json,
                        TsPath::extension_dmts, TsPath::extension_dcts, TsPath::extension_dts);
                    for (auto ext : js_and_dts_extensions) {
                        if (possible_input_base.extension_is(ext)) {
                            auto input_exts = possible_input_base.possible_original_input_extensions();
                            for (auto possible_ext : input_exts) {
                                if (!extension_is_ok(extensions, possible_ext)) continue;
                                auto possible_input_with_input_extension =
                                    possible_input_base.change_extension(possible_ext);
                                if (resolver->fs->file_exists(possible_input_with_input_extension)) {
                                    auto resolved = load_file_name_from_package_json_field(
                                        extensions,
                                        resolution_candidate_from_file_name(possible_input_with_input_extension), "");
                                    if (resolved) return resolved;
                                }
                            }
                        }
                    }
                }
            }
        }
        return nullptr;
    }

    Slice<RootedDirectoryPath> get_output_directories() {
        Slice<RootedDirectoryPath> candidate_directories{};
        if (compiler_options->declaration_dir != "") candidate_directories.push(compiler_options->declaration_dir);
        if (compiler_options->out_dir != "" && compiler_options->out_dir != compiler_options->declaration_dir)
            candidate_directories.push(compiler_options->out_dir);
        return candidate_directories;
    }

    Resolved* load_module_from_nearest_node_modules_directory(bool types_scope_only) {
        ModuleKind mode = ResolutionModeCommonJS;
        if (esm_mode || condition_matches("import")) mode = ResolutionModeESM;
        auto priority_extensions = extensions & (ExtensionsTypeScript | ExtensionsDeclaration);
        auto secondary_extensions = extensions & ~(ExtensionsTypeScript | ExtensionsDeclaration);
        if (priority_extensions != Extensions(0)) {
            if (tracer)
                trace(Searching_all_ancestor_node_modules_directories_for_preferred_extensions_Colon_0,
                      Module::extensions_string(priority_extensions));
            if (auto result =
                    load_module_from_nearest_node_modules_directory_worker(priority_extensions, mode, types_scope_only))
                return result;
        }
        if (secondary_extensions != Extensions(0) && !types_scope_only) {
            if (tracer)
                trace(Searching_all_ancestor_node_modules_directories_for_fallback_extensions_Colon_0,
                      Module::extensions_string(secondary_extensions));
            return load_module_from_nearest_node_modules_directory_worker(secondary_extensions, mode, types_scope_only);
        }
        return nullptr;
    }

    Resolved* load_module_from_nearest_node_modules_directory_worker(Extensions ext, ModuleKind mode,
                                                                     bool types_scope_only) {
        auto [result3, _3] = containing_directory.for_each_ancestor_directory<Resolved*>(
            [&](RootedDirectoryPath directory) -> Tup2<Resolved*, bool> {
                if (directory.base_name() != "node_modules") {
                    auto result = load_module_from_immediate_node_modules_directory(ext, directory, types_scope_only);
                    return {result, result != nullptr};
                }
                return {nullptr, false};
            });
        return result3;
    }

    Resolved* load_module_from_immediate_node_modules_directory(Extensions extensions, RootedDirectoryPath directory,
                                                                bool types_scope_only) {
        auto node_modules_folder = directory.resolve_directory("node_modules");
        if (!resolver->fs->directory_exists(node_modules_folder)) {
            trace(Directory_0_does_not_exist_skipping_all_lookups_in_it, node_modules_folder);
            return nullptr;
        }
        if (!types_scope_only) {
            if (auto package_result =
                    load_module_from_specific_node_modules_directory(extensions, name, node_modules_folder))
                return package_result;
        }
        if (extensions & ExtensionsDeclaration) {
            auto node_modules_at_types = node_modules_folder.resolve_directory("@types");
            if (!resolver->fs->directory_exists(node_modules_at_types)) {
                trace(Directory_0_does_not_exist_skipping_all_lookups_in_it, node_modules_at_types);
                return nullptr;
            }
            return load_module_from_specific_node_modules_directory(
                ExtensionsDeclaration, mangle_scoped_package_name(name), node_modules_at_types);
        }
        return nullptr;
    }

    Resolved* load_module_from_specific_node_modules_directory(Extensions ext, Str module_name,
                                                               RootedDirectoryPath node_modules_directory) {
        auto candidate = resolution_candidate_from_directory_path(node_modules_directory, module_name);
        auto candidate_directory = candidate.as_directory_path();
        auto [package_name, rest] = parse_package_name(module_name);
        RootedDirectoryPath package_directory{};
        package_directory =
            package_name == "" ? candidate_directory : node_modules_directory.resolve_directory(package_name);
        if (resolve_package_directory_only) {
            if (resolver->fs->directory_exists(package_directory)) return create(Resolved{.path = package_directory});
            return nullptr;
        }
        PackageJson::InfoCacheEntry* root_package_info{};
        auto package_info = get_package_json_info(candidate_directory);
        if (rest != "" && PackageJson::InfoCacheEntry::exists(package_info)) {
            if (features & NodeResolutionFeaturesExports) root_package_info = get_package_json_info(package_directory);
            if (!PackageJson::InfoCacheEntry::exists(root_package_info)
                || root_package_info->contents->exports.type == PackageJson::JSONValueTypeNotPresent) {
                if (auto from_file = load_module_from_file(ext, candidate)) return from_file;
                if (auto from_directory =
                        load_node_module_from_directory_worker(ext, candidate_directory, package_info)) {
                    from_directory->package_id = get_package_id(from_directory->path, package_info);
                    return from_directory;
                }
            }
        }
        auto loader = [&](Extensions extensions_, ResolutionCandidate candidate) -> Resolved* {
            if (rest != "" || !esm_mode) {
                if (auto from_file = load_module_from_file(extensions_, candidate)) {
                    from_file->package_id = get_package_id(from_file->path, package_info);
                    return from_file;
                }
            }
            if (auto from_directory =
                    load_node_module_from_directory_worker(extensions_, candidate.as_directory_path(), package_info)) {
                from_directory->package_id = get_package_id(from_directory->path, package_info);
                return from_directory;
            }
            if (rest == "" && PackageJson::InfoCacheEntry::exists(package_info)
                && (package_info->contents->exports.type == PackageJson::JSONValueTypeNotPresent
                    || package_info->contents->exports.type == PackageJson::JSONValueTypeNull)
                && esm_mode) {
                auto index_candidate =
                    resolution_candidate_from_directory_path(candidate.as_directory_path(), "index.js");
                if (auto index_result = load_module_from_file(extensions_, index_candidate)) {
                    index_result->package_id = get_package_id(index_result->path, package_info);
                    return index_result;
                }
            }
            return nullptr;
        };
        if (rest != "") {
            package_info = root_package_info;
            if (!package_info) package_info = get_package_json_info(package_directory);
        }
        if (package_info) {
            resolved_package_directory = true;
            if ((features & NodeResolutionFeaturesExports) && PackageJson::InfoCacheEntry::exists(package_info)
                && !package_info->contents->exports.is_falsy()) {
                return load_module_from_exports(package_info, ext, combine_paths(".", slice_of<Str>(rest)));
            }
            if (rest != "" && PackageJson::InfoCacheEntry::exists(package_info)) {
                auto version_paths = package_info->contents->get_version_paths(get_trace_func());
                if (PackageJson::VersionPaths::exists(&version_paths)) {
                    trace(
                        X_package_json_has_a_typesVersions_entry_0_that_matches_compiler_version_1_looking_for_a_pattern_to_match_module_name_2,
                        version_paths.version, Core::version(), rest);
                    auto path_patterns = try_parse_patterns(version_paths.get_paths());
                    if (auto from_paths = try_load_module_using_paths(
                            ext, rest, package_directory, version_paths.get_paths(), path_patterns, loader)) {
                        return from_paths;
                    }
                }
            }
        }
        return loader(ext, candidate);
    }

    ResolvedModule* create_resolved_module_handling_symlink(Resolved* resolved) {
        auto is_external_library_import =
            resolved && resolved->path.contains_lowercase_directory_sequence("/node_modules/");
        if (is_external_library_import && resolved->original_path == "" && should_resolve_symlink(resolved->path)) {
            auto [original_path, resolved_file_name] = get_original_and_resolved_file_name(resolved->path);
            if (original_path != "") {
                resolved->path = resolved_file_name;
                resolved->original_path = original_path;
            }
        }
        return create_resolved_module(resolved, is_external_library_import);
    }

    bool should_resolve_symlink(RootedFilePath file_name) {
        return compiler_options->preserve_symlinks != TSTrue
            && file_name.contains_lowercase_directory_sequence("/node_modules/")
            && !is_external_module_name_relative(name);
    }

    ResolvedModule* create_resolved_module(Resolved* resolved, bool is_external_library_import) {
        ResolvedModule& resolved_module = *create<ResolvedModule>();
        resolved_module.resolution_diagnostics = diagnostics;
        if (resolved) {
            if (Resolved::is_resolved(resolved)) {
                resolved_module.resolved_file_name = resolved->path;
                resolved_module.resolved_path = to_path_key(resolved->path);
                if (resolved->original_path != "") resolved_module.original_path = resolved->original_path;
            }
            resolved_module.is_external_library_import = is_external_library_import;
            resolved_module.resolved_using_ts_extension = resolved->resolved_using_ts_extension;
            resolved_module.extension = resolved->extension;
            resolved_module.package_id = resolved->package_id;
        }
        return &resolved_module;
    }

    ResolvedTypeReferenceDirective* create_resolved_type_reference_directive(Resolved* resolved, bool primary) {
        ResolvedTypeReferenceDirective& resolved_type_reference_directive = *create<ResolvedTypeReferenceDirective>();
        resolved_type_reference_directive.resolution_diagnostics = diagnostics;
        if (Resolved::is_resolved(resolved)) {
            if (!extension_is_ts(resolved->extension)) panic(Str("expected a TypeScript file extension"));
            resolved_type_reference_directive.resolved_file_name = resolved->path;
            resolved_type_reference_directive.primary = primary;
            resolved_type_reference_directive.package_id = resolved->package_id;
            resolved_type_reference_directive.is_external_library_import =
                resolved->path.contains_lowercase_directory_sequence("/node_modules/");
            if (compiler_options->preserve_symlinks != TSTrue) {
                auto [original_path, resolved_file_name] = get_original_and_resolved_file_name(resolved->path);
                if (original_path != "") {
                    resolved_type_reference_directive.resolved_file_name = resolved_file_name;
                    resolved_type_reference_directive.original_path = original_path;
                }
            }
            resolved_type_reference_directive.resolved_path =
                to_path_key(resolved_type_reference_directive.resolved_file_name);
        }
        return &resolved_type_reference_directive;
    }

    Tup2<RootedFilePath, RootedFilePath> get_original_and_resolved_file_name(RootedFilePath file_name) {
        auto resolved_file_name = real_path(file_name);
        if (compare_paths(file_name, resolved_file_name) == 0) return {"", file_name};
        return {file_name, resolved_file_name};
    }

    Resolved* try_load_module_using_optional_resolution_settings() {
        if (auto resolved = try_load_module_using_paths_if_eligible()) return resolved;
        if (!is_external_module_name_relative(name)) return nullptr;
        else return try_load_module_using_root_dirs();
    }

    Resolved* try_load_module_using_paths_if_eligible() {
        if (Collections::OrderedMap<Str, Slice<Str>>::size(compiler_options->paths) > 0 && !path_is_relative(name))
            trace(X_paths_option_is_specified_looking_for_a_pattern_to_match_module_name_0, name);
        else return nullptr;
        auto base_directory = compiler_options->get_paths_base_path(resolver->base_directory);
        auto path_patterns = resolver->get_parsed_patterns_for_paths(compiler_options->paths);
        return try_load_module_using_paths(this->extensions, name, base_directory, compiler_options->paths,
                                           path_patterns,
                                           [&](Extensions extensions_, ResolutionCandidate candidate) -> Resolved* {
                                               return node_load_module_by_relative_name(extensions_, candidate, true);
                                           });
    }

    Resolved* try_load_module_using_paths(
        Extensions extensions, Str module_name, RootedDirectoryPath containing_directory,
        Collections::OrderedMap<Str, Slice<Str>>* paths, ParsedPatterns* path_patterns,
        Func<Resolved*(Extensions, ResolutionCandidate)> loader) {
        if (auto matched_pattern = match_pattern_or_exact(path_patterns, module_name); matched_pattern.is_valid()) {
            auto matched_star = matched_pattern.matched_text(module_name);
            trace(Module_name_0_matched_pattern_1, module_name, matched_pattern.text);
            for (auto subst : paths->get_or_zero(matched_pattern.text)) {
                auto path = Strings::replace(subst, "*", matched_star, 1);
                auto candidate = resolution_candidate_from_directory_path(containing_directory, path);
                trace(Trying_substitution_0_candidate_module_location_Colon_1, subst, path);
                auto extension_from_subst = try_get_extension_from_path(subst);
                if (extension_from_subst != "") {
                    if (auto [path, ok] = try_file(candidate, extension_from_subst); ok)
                        return create(Resolved{.path = path, .extension = extension_from_subst});
                }
                auto save_candidate_ending_is_from_config = candidate_ending_is_from_config;
                if (extension_from_subst != "") candidate_ending_is_from_config = true;
                auto resolved_ = loader(extensions, candidate);
                candidate_ending_is_from_config = save_candidate_ending_is_from_config;
                if (resolved_) return resolved_;
            }
        }
        return nullptr;
    }

    Resolved* try_load_module_using_root_dirs() {
        auto root_dirs = compiler_options->root_dirs;
        if (len(root_dirs) == 0) return nullptr;
        trace(X_rootDirs_option_is_set_using_it_to_resolve_relative_module_name_0, name);
        auto candidate = resolution_candidate_from_directory_path(containing_directory, name);
        RootedDirectoryPath matched_root_dir{};
        for (auto root_dir : root_dirs) {
            auto is_longest_matching_prefix = candidate.has_directory_prefix(root_dir)
                && (matched_root_dir == "" || len(matched_root_dir) < len(root_dir));
            if (tracer)
                trace(Checking_if_0_is_the_longest_matching_prefix_for_1_2,
                      ensure_trailing_directory_separator(root_dir.as_string()), candidate, is_longest_matching_prefix);
            if (is_longest_matching_prefix) matched_root_dir = root_dir;
        }
        if (matched_root_dir != "") {
            if (tracer)
                trace(Longest_matching_prefix_for_0_is_1, candidate,
                      ensure_trailing_directory_separator(matched_root_dir.as_string()));
            auto suffix = candidate.relative_to_directory(matched_root_dir);
            if (tracer)
                trace(Loading_0_from_the_root_dir_1_candidate_location_2, suffix.as_string(),
                      ensure_trailing_directory_separator(matched_root_dir.as_string()), candidate);
            auto loader = [&](Extensions extensions_, ResolutionCandidate candidate) -> Resolved* {
                return node_load_module_by_relative_name(extensions_, candidate, true);
            };
            if (auto resolved_file_name = loader(this->extensions, candidate)) return resolved_file_name;
            trace(Trying_other_entries_in_rootDirs);
            for (auto root_dir : root_dirs) {
                if (root_dir == matched_root_dir) continue;
                auto candidate = resolution_candidate_from_relative_path(root_dir, suffix);
                if (tracer)
                    trace(Loading_0_from_the_root_dir_1_candidate_location_2, suffix.as_string(), root_dir.as_string(),
                          candidate);
                if (auto resolved_file_name = loader(this->extensions, candidate)) return resolved_file_name;
            }
            trace(Module_resolution_using_rootDirs_has_failed);
        }
        return nullptr;
    }

    Resolved* node_load_module_by_relative_name(Extensions extensions, ResolutionCandidate candidate,
                                                bool consider_package_json) {
        if (tracer)
            trace(Loading_module_as_file_Slash_folder_candidate_module_location_0_target_file_types_Colon_1, candidate,
                  Module::extensions_string(extensions));
        if (!candidate.has_trailing_directory_separator()) {
            if (auto parent_of_candidate = candidate.directory();
                !resolver->fs->directory_exists(parent_of_candidate)) {
                trace(Directory_0_does_not_exist_skipping_all_lookups_in_it, parent_of_candidate);
                return nullptr;
            }
            if (auto file = load_module_from_file(extensions, candidate))
                return consider_package_json ? with_package_of_file(file) : file;
        }
        if (!resolver->fs->directory_exists(candidate.as_directory_path())) {
            trace(Directory_0_does_not_exist_skipping_all_lookups_in_it, candidate);
            return nullptr;
        }
        if (!esm_mode) return load_node_module_from_directory(extensions, candidate, consider_package_json);
        return nullptr;
    }

    Resolved* load_module_from_file(Extensions extensions, ResolutionCandidate candidate) {
        if (auto resolved_by_replacing_extension = load_module_from_file_no_implicit_extensions(extensions, candidate))
            return resolved_by_replacing_extension;
        if (!esm_mode)
            return try_adding_extensions(RootedFilePath(candidate.path).as_stem(), candidate.directory(), extensions,
                                         "");
        return nullptr;
    }

    Resolved* load_module_from_file_no_implicit_extensions(Extensions extensions, ResolutionCandidate candidate) {
        if (auto base = candidate.path.base_name(); !Strings::contains(base, ".")) return nullptr;
        auto [extensionless, extension] = candidate.split_extension();
        trace(File_name_0_has_a_1_extension_stripping_it, candidate, extension);
        return try_adding_extensions(extensionless, candidate.directory(), extensions, extension);
    }

    Resolved* try_adding_extensions(FileNameStem extensionless, RootedDirectoryPath directory, Extensions extensions,
                                    Str original_extension) {
        if (directory != "" && !resolver->fs->directory_exists(directory)) return nullptr;
        auto is = [&](auto... extension) { return ((original_extension == extension) || ...); };
        auto try_each = [&](std::initializer_list<Tup2<Extensions, Str>> candidates, bool using_ts_extension) {
            for (auto [kind, extension] : candidates)
                if (extensions & kind)
                    if (auto found = try_extension(
                            extension, extensionless,
                            using_ts_extension && (kind == ExtensionsTypeScript || kind == ExtensionsDeclaration)))
                        return found;
            return static_cast<Resolved*>(nullptr);
        };
        constexpr auto ts = ExtensionsTypeScript, dts = ExtensionsDeclaration, js = ExtensionsJavaScript;
        using namespace TsPath;
        if (is(extension_mjs, extension_mts, extension_dmts))
            return try_each({{ts, extension_mts}, {dts, extension_dmts}, {js, extension_mjs}}, !is(extension_mjs));
        if (is(extension_cjs, extension_cts, extension_dcts))
            return try_each({{ts, extension_cts}, {dts, extension_dcts}, {js, extension_cjs}}, !is(extension_cjs));
        if (is(extension_json)) return try_each({{dts, ".d.json.ts"}, {ExtensionsJson, extension_json}}, false);
        if (is(extension_tsx, extension_jsx))
            return try_each({{ts, extension_tsx},
                             {ts, extension_ts},
                             {dts, extension_dts},
                             {js, extension_jsx},
                             {js, extension_js}},
                            is(extension_tsx));
        if (is(extension_ts, extension_dts, extension_js, Str())) {
            if (auto found = try_each({{ts, extension_ts},
                                       {ts, extension_tsx},
                                       {dts, extension_dts},
                                       {js, extension_js},
                                       {js, extension_jsx}},
                                      is(extension_ts, extension_dts)))
                return found;
            return is_config_lookup ? try_extension(extension_json, extensionless, false) : nullptr;
        }
        auto file_name = extensionless.append_suffix(original_extension);
        if ((extensions & ExtensionsDeclaration) && !file_name.is_declaration_file())
            return try_extension(Str(".d") + original_extension + ".ts", extensionless, false);
        return nullptr;
    }

    Resolved* try_extension(Str extension, FileNameStem extensionless, bool resolved_using_ts_extension) {
        auto file_name = resolution_candidate_from_file_name(extensionless.append_suffix(extension));
        if (auto [path, ok] = try_file(file_name, extension); ok) {
            return create(Resolved{
                .path = path,
                .extension = extension,
                .resolved_using_ts_extension = !candidate_ending_is_from_config && resolved_using_ts_extension});
        }
        return nullptr;
    }

    Tup2<RootedFilePath, bool> try_file(ResolutionCandidate file_name, Str extension) {
        if (file_name.directory_only) return {"", false};
        extension = RootedFilePath(file_name.path).extension();
        if (len(compiler_options->module_suffixes) == 0) {
            if (RootedFilePath candidate = file_name.path; try_file_lookup(candidate)) return {candidate, true};
            return {"", false};
        }
        auto file_name_no_extension = file_name.remove_extension(extension);
        for (auto suffix : compiler_options->module_suffixes) {
            auto path = file_name_no_extension.append_suffix(suffix + extension);
            if (try_file_lookup(path)) return {path, true};
        }
        return {"", false};
    }

    bool try_file_lookup(RootedFilePath file_name) {
        if (resolver->fs->file_exists(file_name)) {
            trace(File_0_exists_use_it_as_a_name_resolution_result, file_name);
            return true;
        } else if (tracer) trace(File_0_does_not_exist, file_name);
        return false;
    }

    Resolved* load_node_module_from_directory(Extensions extensions, ResolutionCandidate candidate,
                                              bool consider_package_json) {
        auto candidate_directory = candidate.as_directory_path();
        PackageJson::InfoCacheEntry* package_info =
            consider_package_json ? get_package_json_info(candidate_directory) : nullptr;
        return load_node_module_from_directory_worker(extensions, candidate_directory, package_info);
    }

    Resolved* load_node_module_from_directory_worker(Extensions ext, RootedDirectoryPath candidate,
                                                     PackageJson::InfoCacheEntry* package_info) {
        ResolutionCandidate package_file{};
        PackageJson::VersionPaths version_paths{};
        if (PackageJson::InfoCacheEntry::exists(package_info)) {
            version_paths = package_info->contents->get_version_paths(get_trace_func());
            if (compare_paths(candidate, package_info->package_directory) == 0) {
                if (auto [file, ok] = get_package_file(ext, package_info); ok) package_file = file;
            }
        }
        auto loader = [&](Extensions extensions_, ResolutionCandidate candidate) -> Resolved* {
            if (auto from_file =
                    load_file_name_from_package_json_field(extensions_, candidate, package_file.as_string()))
                return from_file;
            auto expanded_extensions = extensions_;
            if (extensions_ == ExtensionsDeclaration)
                expanded_extensions = ExtensionsTypeScript | ExtensionsDeclaration;
            auto save_esm_mode = esm_mode;
            auto save_candidate_ending_is_from_config = candidate_ending_is_from_config;
            candidate_ending_is_from_config = true;
            if (PackageJson::InfoCacheEntry::exists(package_info) && package_info->contents->type.text != "module")
                esm_mode = false;
            auto result = node_load_module_by_relative_name(expanded_extensions, candidate, false);
            esm_mode = save_esm_mode;
            candidate_ending_is_from_config = save_candidate_ending_is_from_config;
            return result;
        };
        ResolutionCandidate index_path = is_config_lookup
            ? resolution_candidate_from_file_name(candidate.resolve_file("tsconfig"))
            : resolution_candidate_from_file_name(candidate.resolve_file("index"));
        if (PackageJson::VersionPaths::exists(&version_paths)
            && (package_file.path == "" || contains_path(candidate, package_file.path, true))) {
            auto module_path = index_path.path;
            if (package_file.path != "") module_path = package_file.path;
            auto [relative_module_path, ok] = relative_path_from_directory(candidate, module_path, true);
            if (!ok) panic(Str("package module path must have the same root as its candidate directory"));
            auto module_name = relative_module_path.as_string();
            trace(
                X_package_json_has_a_typesVersions_entry_0_that_matches_compiler_version_1_looking_for_a_pattern_to_match_module_name_2,
                version_paths.version, Core::version(), module_name);
            auto path_patterns = try_parse_patterns(version_paths.get_paths());
            if (auto result = try_load_module_using_paths(ext, module_name, candidate, version_paths.get_paths(),
                                                          path_patterns, loader)) {
                if (result->package_id.name != "") panic(Str("expected packageId to be empty"));
                return result;
            }
        }
        if (package_file.path != "") {
            if (auto package_file_result = loader(ext, package_file)) {
                if (package_file_result->package_id.name != "") panic(Str("expected packageId to be empty"));
                return package_file_result;
            }
        }
        if (!esm_mode) {
            if (!resolver->fs->directory_exists(candidate)) return nullptr;
            return load_module_from_file(ext, index_path);
        }
        return nullptr;
    }

    Resolved* load_file_name_from_package_json_field(Extensions extensions, ResolutionCandidate candidate,
                                                     Str package_json_value) {
        if (candidate.directory_only) return nullptr;
        RootedFilePath file_name = candidate.path;
        if ((extensions & ExtensionsTypeScript) && file_name.has_implementation_ts_file_extension()
            || (extensions & ExtensionsDeclaration) && file_name.is_declaration_file()) {
            if (auto [path, ok] = try_file(candidate, file_name.extension()); ok) {
                auto extension = path.try_extract_ts_extension();
                auto resolved_using_ts_extension = Strings::has_suffix(package_json_value, "*") && extension != "";
                return create(Resolved{
                    .path = path, .extension = extension, .resolved_using_ts_extension = resolved_using_ts_extension});
            }
            return nullptr;
        }
        if (is_config_lookup && (extensions & ExtensionsJson) && file_name.extension_is(TsPath::extension_json)) {
            if (auto [path, ok] = try_file(candidate, TsPath::extension_json); ok)
                return create(Resolved{.path = path, .extension = TsPath::extension_json});
        }
        return load_module_from_file_no_implicit_extensions(extensions, candidate);
    }

    Tup2<ResolutionCandidate, bool> get_package_file(Extensions extensions, PackageJson::InfoCacheEntry* package_info) {
        if (!PackageJson::InfoCacheEntry::exists(package_info)) return {ResolutionCandidate{}, false};
        auto& contents = *package_info->contents;
        auto field = [&](Str name, PackageJson::JSONValue& value) {
            return get_package_json_path_field(name, value, package_info->package_directory);
        };
        if (is_config_lookup) return field("tsconfig", contents.ts_config);
        if (extensions & ExtensionsDeclaration) {
            if (auto found = field("typings", contents.typings); found.b) return found;
            if (auto found = field("types", contents.types); found.b) return found;
        }
        if (extensions & (ExtensionsImplementationFiles | ExtensionsDeclaration)) return field("main", contents.main);
        return {ResolutionCandidate{}, false};
    }

    PackageJson::InfoCacheEntry* get_package_json_info(RootedDirectoryPath directory) {
        auto& known = resolver->package_jsons;
        auto key = to_path_key(directory);
        if (auto existing = known.load(key).a) {
            if (tracer && (existing->contents || existing->directory_exists))
                trace(existing->contents ? File_0_exists_according_to_earlier_cached_lookups
                                         : File_0_does_not_exist_according_to_earlier_cached_lookups,
                      directory.resolve_file("package.json"));
            return existing->contents ? existing : nullptr;
        }
        auto file_name = directory.resolve_file("package.json");
        auto entry = create(PackageJson::InfoCacheEntry{.package_directory = directory,
                                                        .directory_exists = resolver->fs->directory_exists(directory)});
        if (entry->directory_exists && resolver->fs->file_exists(file_name)) {
            auto fields = PackageJson::parse(resolver->fs->read_file(file_name).a);
            trace(Found_package_json_at_0, file_name);
            entry->contents = build<PackageJson::PackageJson>(
                [&](PackageJson::PackageJson& o_) { static_cast<PackageJson::Fields&>(o_) = fields; });
        } else if (entry->directory_exists) trace(File_0_does_not_exist, file_name);
        entry = known.load_or_store(key, entry).a;
        return entry->contents ? entry : nullptr;
    }

    PackageId get_package_id(RootedFilePath resolved_file_name, PackageJson::InfoCacheEntry* package_info) {
        if (PackageJson::InfoCacheEntry::exists(package_info)) {
            auto &name = package_info->contents->name, &version = package_info->contents->version;
            if (name.type == PackageJson::JSONValueTypeString && version.type == PackageJson::JSONValueTypeString)
                return PackageId{.name = name.text,
                                 .sub_module_name = resolved_file_name.relative_to(package_info->package_directory).a,
                                 .version = version.text,
                                 .peer_dependencies = read_package_json_peer_dependencies(package_info)};
        }
        return PackageId{};
    }

    Str read_package_json_peer_dependencies(PackageJson::InfoCacheEntry* package_json_info) {
        auto& known = package_json_info->contents->peer_dependencies_text;
        if (auto k = known.load(std::memory_order_acquire); k && !tracer) return *k;
        auto result = read_package_json_peer_dependencies_worker(package_json_info);
        known.store(alloc<Str>(result), std::memory_order_release);
        return result;
    }

    Str read_package_json_peer_dependencies_worker(PackageJson::InfoCacheEntry* package_json_info) {
        auto& peer_dependencies = package_json_info->contents->peer_dependencies;
        auto ok = validate_package_json_field("peerDependencies", peer_dependencies, PackageJson::JSONValueTypeObject);
        if (!ok || !len(each(peer_dependencies.members))) return "";
        trace(X_package_json_has_a_peerDependencies_field);
        auto package_directory = real_path(package_json_info->package_directory);
        RootedDirectoryPath node_modules{};
        tie(ignore, node_modules, ok) = package_directory.split_at_last_component("node_modules");
        if (!ok) return "";
        auto names = Slices::collect(Maps::keys(each(peer_dependencies.members)));
        Slices::sort(names);
        auto builder = Strings::Builder{};
        for (auto name : names) {
            auto peer_package_json = get_package_json_info(node_modules.resolve_directory(name));
            if (PackageJson::InfoCacheEntry::exists(peer_package_json)) {
                auto version = peer_package_json->contents->version.text;
                builder.write_string("+");
                builder.write_string(name);
                builder.write_string("@");
                builder.write_string(version);
                trace(Found_peerDependency_0_with_1_version, name, version);
            } else if (tracer) trace(Failed_to_find_peerDependency_0, name);
        }
        return builder.string();
    }

    RootedFilePath real_path(RootedFilePath path) {
        auto rp = resolver->fs->realpath(path);
        trace(Resolving_real_path_for_0_result_1, path, rp);
        return rp;
    }

    bool validate_package_json_field(Str field_name, PackageJson::JSONValue& field, PackageJson::JSONValueType type) {
        if (field.type != PackageJson::JSONValueTypeNotPresent) {
            if (type == PackageJson::JSONValueTypeObject ? field.has_only_text() : field.type == type) return true;
            trace(Expected_type_of_0_field_in_package_json_to_be_1_got_2, field_name,
                  PackageJson::json_value_type_string(type), PackageJson::json_value_type_string(field.type));
        }
        trace(X_package_json_does_not_have_a_0_field, field_name);
        return false;
    }

    Tup2<ResolutionCandidate, bool> get_package_json_path_field(Str field_name, PackageJson::JSONValue& field,
                                                                RootedDirectoryPath directory) {
        if (!validate_package_json_field(field_name, field, PackageJson::JSONValueTypeString))
            return {ResolutionCandidate{}, false};
        if (field.text == "") {
            trace(X_package_json_had_a_falsy_0_field, field_name);
            return {ResolutionCandidate{}, false};
        }
        auto path = resolution_candidate_from_directory_path(directory, field.text);
        trace(X_package_json_has_0_field_1_that_references_2, field_name, field.text, path);
        return {path, true};
    }

    bool condition_matches(Str condition) {
        if (condition == "default" || Slices::contains(conditions, condition)) return true;
        if (!Slices::contains(conditions, "types")) return false;
        return is_applicable_versioned_types_key(condition);
    }
};

ResolutionState* new_resolution_state(
    Str name, RootedDirectoryPath containing_directory, bool is_type_reference_directive, ModuleKind resolution_mode,
    CompilerOptions* compiler_options, TsOptions::ParsedCommandLine* redirected_reference, DefaultResolver* resolver,
    Tracer* trace_builder) {
    auto state = create(ResolutionState{
        .resolver = resolver, .tracer = trace_builder, .name = name, .containing_directory = containing_directory,
        .compiler_options = get_compiler_options_with_redirect(compiler_options, redirected_reference)});
    if (is_type_reference_directive) state->extensions = ExtensionsDeclaration;
    else if (compiler_options->no_dts_resolution == TSTrue) state->extensions = ExtensionsImplementationFiles;
    else state->extensions = (ExtensionsTypeScript | ExtensionsJavaScript) | ExtensionsDeclaration;
    if (!is_type_reference_directive && compiler_options->get_resolve_json_module())
        state->extensions |= ExtensionsJson;
    auto module_resolution = compiler_options->get_module_resolution_kind();
    state->features = get_node_resolution_features(compiler_options);
    state->esm_mode = module_resolution != ModuleResolutionKindBundler && resolution_mode == ModuleKindESNext;
    state->conditions = get_conditions(compiler_options, resolution_mode);
    return state;
}

Func<void(Message*, Slice<Any>)> ResolutionState::get_trace_func() {
    if (tracer) return own([=](Message* a0, Slice<Any> a1) mutable -> void { return Tracer::write(tracer, a0, a1); });
    return nullptr;
}

}
