// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
bool Program::source_file_may_be_emitted(SourceFile* source_file) {
    auto options = this->options();
    if (options->no_emit_for_js_files == TSTrue && is_source_file_js(source_file)) return false;
    if (source_file->is_declaration_file || is_source_file_from_external_library(source_file)) return false;
    if (get_project_reference_from_source(source_file->path_key())) return false;
    if (!is_json_source_file(source_file)) return true;
    if (options->out_dir == "") return false;
    if (options->root_dir != "" || options->config_file_path != "") {
        auto common_dir = OutputPaths::get_common_source_directory(
            options, [&]() -> Slice<RootedFilePath> { return nullptr; }, base_directory(), nullptr);
        auto output_path =
            OutputPaths::get_source_file_name_in_new_dir(source_file->file_name(), options->out_dir, common_dir);
        if (compare_paths(source_file->file_name(), output_path) == 0) return false;
    }
    return true;
}

RootedDirectoryPath Program::get_nearest_ancestor_directory_with_package_json(RootedDirectoryPath dirname) {
    auto scoped = resolver->get_package_scope_for_path(dirname);
    return PackageJson::InfoCacheEntry::exists(scoped) ? scoped->package_directory : "";
}

PackageJson::InfoCacheEntry* Program::get_package_json_info(RootedFilePath pkg_json_path) {
    auto directory = pkg_json_path.directory();
    auto scoped = resolver->get_package_scope_for_path(directory);
    return PackageJson::InfoCacheEntry::exists(scoped) && scoped->package_directory == directory ? scoped : nullptr;
}

RootedFilePath Program::get_source_of_project_reference_if_output_included(HasFileName* file) {
    if (auto [source, ok] = output_file_to_project_reference_source.find(file->path_key()); ok) return source;
    return file->file_name();
}

TsOptions::SourceOutputAndProjectReference* Program::get_project_reference_from_source(PathKey path) {
    return project_reference_file_mapper->get_project_reference_from_source(path);
}

TsOptions::SourceOutputAndProjectReference* Program::get_project_reference_from_output_dts(PathKey path) {
    return project_reference_file_mapper->get_project_reference_from_output_dts(path);
}

TsOptions::ParsedCommandLine* Program::get_redirect_for_resolution(HasFileName* file) {
    return project_reference_file_mapper->get_redirect_for_resolution(file).a;
}

RootedFilePath Program::get_parse_file_redirect_by_file_name(RootedFilePath file_name) {
    return project_reference_file_mapper->get_parse_file_redirect(new_has_file_name(file_name, to_path_key(file_name)))
        .a;
}

bool Program::range_resolved_project_reference(
    Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f) {
    return project_reference_file_mapper->range_resolved_project_reference(f);
}

Program* new_program(ProgramOptions opts) {
    auto p = build<Program>([&](Program& o_) {
        o_.opts = static_cast<ProgramConfig&>(opts);
        o_.hosts = static_cast<ProgramHosts&>(opts);
    });
    tie(static_cast<ProcessedFiles&>(*p), p->resolver) = process_all_program_files(opts, p->single_threaded());
    p->checker_pool = new_checker_pool(p);
    p->verify_compiler_options();
    return p;
}

bool Program::single_threaded() {
    return tristate_default_if_unknown(opts.single_threaded, options()->single_threaded) == TSTrue;
}

void Program::bind_source_files() {
    auto wg = new_work_group(work_group_concurrency(single_threaded()));
    for (auto file : files)
        if (!file->is_bound()) wg->queue(own([=]() mutable { Binder::bind_source_file(file); }));
    wg->run_and_wait();
}

Slice<Diagnostic*> Program::get_diagnostics() {
    auto all = Slices::clone(opts.config->get_config_file_parsing_diagnostics());
    auto of_config = len(all);
    auto is_clean = [&] { return len(all) == of_config; };
    for (auto file : files) all.push_all(get_syntactic_diagnostics(file));
    if (is_clean()) {
        all.push_all(program_diagnostics);
        all.push_all(include_processor.get_diagnostics(this)->get_global_diagnostics());
        bind_source_files();
        if (len(files) && options()->list_files_only != TSTrue) {
            all.push_all(checker_pool->get_global_diagnostics());
            if (is_clean()) {
                auto found = get_semantic_diagnostics();
                while (find_more_to_check && find_more_to_check()) found = get_semantic_diagnostics();
                all.push_all(found);
                all.push_all(checker_pool->get_global_diagnostics());
            }
            if (is_clean() && options()->no_emit == TSTrue && options()->get_emit_declarations())
                for (auto file : files) all.push_all(get_declaration_diagnostics(file));
        }
    }
    return sort_and_deduplicate_diagnostics(all);
}

Slice<Diagnostic*> Program::get_syntactic_diagnostics(SourceFile* file) {
    auto diags = concatenate(file->diagnostics(), file->js_diagnostics());
    if (is_source_file_js(file) && !is_check_js_enabled_for_file(file, options()))
        diags.push_all(get_additional_js_syntactic_diagnostics(file, options()));
    return diags;
}

static bool depends_on_order(Diagnostic* error) {
    switch (error->code()) {
        case 1036:
        case 1062:
        case 2303: case 2310: case 2313: case 2315: case 2456: case 2502: case 2506: case 2577: case 2614: case 2615:
        case 2716: case 7022: case 7023: case 7024:
        case 2343:
        case 2354: case 2807:
        case 2321:
        case 2563: case 2589: case 2590: case 2799: case 2800: case 2859: case 5114: case 5115:
        case 7027:
            return true;
        case 6133:
            return error->file() && error->file()->text()[error->pos()] == '[';
        default: return false;
    }
}

static bool compares_types(Diagnostic* error) {
    switch (error->code()) {
        case 1360: case 2322: case 2344: case 2345: case 2352: case 2353: case 2367: case 2375: case 2379: case 2411:
        case 2412: case 2415: case 2416: case 2417: case 2420: case 2430: case 2559: case 2560: case 2678: case 2684:
        case 2719: case 2739: case 2740: case 2741: case 2769: return true;
        default: return false;
    }
}

Slice<Diagnostic*> Program::get_semantic_diagnostics() {
    types_checked = true;
    auto of_files = make_slice<Slice<Diagnostic*>>(len(files));
    Atomic::Bool failed{};
    failed.store(Core::some(files, [](SourceFile* file) { return len(file->errors) > 0; }));
    Func<bool(SourceFile*)> and_then{};
    auto and_then_ = [&](SourceFile* file) -> bool {
        if (failed.load()) return false;
        get_declaration_diagnostics(file);
        return true;
    };
    if (options()->no_emit == TSTrue && options()->get_emit_declarations()) and_then = and_then_;
    auto unsure = make_slice<bool>(len(files));
    auto all_of = [&](SourceFile* file, Slice<Diagnostic*> found) {
        auto all = with_bind_diagnostics(file, found);
        if (options()->no_emit == TSTrue)
            all = Core::filter(all, [&](Diagnostic* d) { return !d->skipped_on_no_emit(); });
        all.push_all(get_include_processor_diagnostics(file));
        return all;
    };
    auto check_again = [&](int i) {
        of_files[i] = all_of(files[i], checker_pool->check_again(files[i]));
        unsure[i] = false;
    };
    checker_pool->for_each_checker_group_do(
        files, single_threaded(),
        [&](int i, Slice<Diagnostic*> found, Checker::SharedFile* helped) {
            of_files[i] = all_of(files[i], found);
            if (!len(of_files[i])) return;
            bool fits = double(arena_bytes()) < min(memory_limit(), 12e9) / 2;
            if (helped && fits && Core::some(of_files[i], [](Diagnostic* error) {
                    return depends_on_order(error) || compares_types(error);
                }))
                check_again(i);
            else
                unsure[i] = helped && !Core::some(all_of(files[i], helped->sure), [](Diagnostic* error) {
                                return error->code() != Unused_ts_expect_error_directive->code();
                            });
            if (len(of_files[i])) failed.store(true);
        },
        and_then);
    bool any_sure = false;
    for (int i = 0; i < len(files); ++i) any_sure |= len(of_files[i]) && !unsure[i];
    for (int i = 0; i < len(files) && !any_sure; ++i)
        if (unsure[i]) check_again(i);
    for (auto [i, file] : enumerate(files))
        if (file->is_known) of_files[i] = file->errors;
        else file->errors = of_files[i];
    return Slices::concat(of_files);
}

Module::ResolvedModule* Program::get_resolved_module(HasFileName* file, Str module_reference, ModuleKind mode) {
    return result_of(file->path_key())
        .resolutions_in_file[Module::ModeAwareCacheKey{.name = module_reference, .mode = mode}];
}

Module::ResolvedModule* Program::get_resolved_module_from_module_specifier(HasFileName* file, Node* module_specifier) {
    if (!is_string_literal_like(module_specifier)) panic(Str("moduleSpecifier must be a StringLiteralLike"));
    if (is_source_phase_import(module_specifier->parent)) return nullptr;
    return get_resolved_module(file, module_specifier->text(), get_mode_for_usage_location(file, module_specifier));
}

HashMap<Str, bool> Program::get_packages_map() {
    packages_map_once.run([&]() {
        packages_map = make_map<Str, bool>();
        for (auto result : results)
            for (auto [_, mod] : result->resolutions_in_file)
                if (mod->package_id.name != "")
                    packages_map.set(mod->package_id.name,
                                     packages_map[mod->package_id.name] || mod->extension == extension_dts);
    });
    return packages_map;
}

Slice<Diagnostic*> get_additional_js_syntactic_diagnostics(SourceFile* file, CompilerOptions* options) {
    if (options->experimental_decorators == TSTrue) return nullptr;
    Slice<Diagnostic*> diags{};
    auto walk = [&](this auto& walk, Node* node) -> bool {
        if (node->kind == KindParameter && has_decorators(node)) {
            auto decorator = Core::find(node->modifier_nodes(), is_decorator);
            if (decorator) diags.push(new_diagnostic(file, decorator->loc, Decorators_are_not_valid_here, nullptr));
        }
        node->for_each_child(walk);
        return false;
    };
    file->as_node()->for_each_child(walk);
    return diags;
}

Slice<Diagnostic*> Program::get_include_processor_diagnostics(SourceFile* source_file) {
    if (skip_type_checking(source_file)) return nullptr;
    auto [filtered, _1] = get_diagnostics_with_preceding_directives(
        source_file, include_processor.get_diagnostics(this)->get_diagnostics_for_file(source_file));
    return filtered;
}

bool Program::skip_type_checking(SourceFile* source_file) {
    return options()->no_check == TSTrue || source_file->is_known
        || options()->skip_lib_check == TSTrue && source_file->is_declaration_file
        || options()->skip_default_lib_check == TSTrue && is_source_file_default_library(source_file->path_key())
        || !can_include_bind_and_check_diagnostics(source_file);
}

bool Program::can_include_bind_and_check_diagnostics(SourceFile* source_file) {
    if (source_file->check_js_directive && !source_file->check_js_directive->enabled) return false;
    if (source_file->script_kind == ScriptKindTS || source_file->script_kind == ScriptKindTSX) return true;
    auto is_js = source_file->script_kind == ScriptKindJS || source_file->script_kind == ScriptKindJSX;
    auto is_check_js = is_js && is_check_js_enabled_for_file(source_file, options());
    return is_plain_js_file(source_file, options()->check_js) || is_check_js;
}

Slice<SourceFile*> Program::get_source_files_to_emit() {
    source_files_to_emit_once.run([&]() {
        source_files_to_emit = Core::filter(files, [&](SourceFile* file) { return source_file_may_be_emitted(file); });
    });
    return source_files_to_emit;
}

void Program::verify_compiler_options() {
    auto options = this->options();
    auto config_file = opts.config->config_file;
    auto config_source = config_file ? config_file->source_file : nullptr;
    auto config_file_path = config_source ? config_source->file_name() : RootedFilePath();
    auto compiler_options_property = TsOptions::for_each_ts_config_prop_array<PropertyAssignment>(
        config_source, "compilerOptions", Core::identity<PropertyAssignment*>);
    auto compiler_options_syntax = include_processor.get_compiler_options_object_literal_syntax(this);
    auto report_at = [&](Node* node, Message* message, Slice<Any> args) -> Diagnostic* {
        auto diag = TsOptions::create_diagnostic_for_node_in_source_file(config_source, node, message, args);
        program_diagnostics.push(diag);
        return diag;
    };
    auto report_at_property = [&](ObjectLiteralExpression* object_literal, bool on_key, Str key1, Str key2,
                                  Message* message, Slice<Any> args) -> Diagnostic* {
        return TsOptions::for_each_property_assignment<Diagnostic>(
            object_literal, key1,
            [&](PropertyAssignment* property) -> Diagnostic* {
                return report_at(on_key ? property->name() : property->initializer.get(), message, args);
            },
            slice_of<Str>(key2));
    };
    auto create_compiler_options_diagnostic = [&](Message* message, Slice<Any> args) -> Diagnostic* {
        if (compiler_options_property) return report_at(compiler_options_property->name(), message, args);
        auto diag = new_compiler_diagnostic(message, args);
        program_diagnostics.push(diag);
        return diag;
    };
    auto create_diagnostic_for_option = [&](bool on_key, Str option1, Str option2, Message* message,
                                            Slice<Any> args) -> Diagnostic* {
        auto diag = report_at_property(compiler_options_syntax, on_key, option1, option2, message, args);
        return diag ? diag : create_compiler_options_diagnostic(message, args);
    };
    auto create_diagnostic_for_option_name = [&](Message* message, Str option1, Str option2 = "", Str option3 = "") {
        create_diagnostic_for_option(true, option1, option2, message, Args(option1, option2, option3));
    };
    auto needs = [&](Str option, Str needed, Str or_this = "") {
        create_diagnostic_for_option_name(or_this == ""
                                              ? Option_0_cannot_be_specified_without_specifying_option_1
                                              : Option_0_cannot_be_specified_without_specifying_option_1_or_option_2,
                                          option, needed, or_this);
    };
    auto excludes = [&](Str option, Str other) {
        create_diagnostic_for_option_name(Option_0_cannot_be_specified_with_option_1, option, other);
    };
    auto excludes_jsx = [&](Str option) {
        create_diagnostic_for_option_name(Option_0_cannot_be_specified_when_option_jsx_is_1, option,
                                          jsx_emit_string(options->jsx));
    };
    auto create_option_value_diagnostic = [&](Str option1, Message* message, Slice<Any> args) {
        create_diagnostic_for_option(false, option1, "", message, args);
    };
    auto create_removed_option_diagnostic = [&](Str name, Str value, Str use_instead) {
        auto diag = create_diagnostic_for_option(
            value == "", name, "",
            value == "" ? Option_0_has_been_removed_Please_remove_it_from_your_configuration
                        : Option_0_1_has_been_removed_Please_remove_it_from_your_configuration,
            Args(name, value));
        if (use_instead != "") diag->add_message_chain(new_compiler_diagnostic(Use_0_instead, Args(use_instead)));
    };
    if (options->base_url != "") {
        Str use_instead{};
        if (config_file_path != "") {
            auto relative = get_relative_path_from_file(config_file_path.as_string(), options->base_url.as_string());
            if (!(Strings::has_prefix(relative, "./") || Strings::has_prefix(relative, "../")))
                relative = Str("./") + relative;
            auto suggestion = combine_paths(relative, slice_of<Str>("*"));
            use_instead = Fmt::sprintf("\"paths\": {\"*\": [%s]}", Args(Strconv::quote(suggestion)));
        }
        create_removed_option_diagnostic("baseUrl", "", use_instead);
    }
    if (options->out_file != "") create_removed_option_diagnostic("outFile", "", "");
    if (options->target == ScriptTargetES5) create_removed_option_diagnostic("target", "ES5", "");
    if (options->module == ModuleKindAMD) create_removed_option_diagnostic("module", "AMD", "");
    if (options->module == ModuleKindSystem) create_removed_option_diagnostic("module", "System", "");
    if (options->module == ModuleKindUMD) create_removed_option_diagnostic("module", "UMD", "");
    if (options->module_resolution == ModuleResolutionKindClassic)
        create_removed_option_diagnostic("moduleResolution", "Classic", "");
    if (options->always_strict == TSFalse) create_removed_option_diagnostic("alwaysStrict", "false", "");
    if (options->es_module_interop == TSFalse) create_removed_option_diagnostic("esModuleInterop", "false", "");
    if (options->allow_synthetic_default_imports == TSFalse)
        create_removed_option_diagnostic("allowSyntheticDefaultImports", "false", "");
    if (options->module_resolution == ModuleResolutionKindNode10)
        create_removed_option_diagnostic("moduleResolution", "node10", "");
    if (options->downlevel_iteration != TSUnknown) create_removed_option_diagnostic("downlevelIteration", "", "");
    if (options->strict_property_initialization == TSTrue
        && !options->get_strict_option_value(options->strict_null_checks))
        needs("strictPropertyInitialization", "strictNullChecks");
    if (options->exact_optional_property_types == TSTrue
        && !options->get_strict_option_value(options->strict_null_checks))
        needs("exactOptionalPropertyTypes", "strictNullChecks");
    if (options->isolated_declarations == TSTrue) {
        if (options->get_allow_js()) excludes("allowJs", "isolatedDeclarations");
        if (!options->get_emit_declarations()) needs("isolatedDeclarations", "declaration", "composite");
    }
    if (options->inline_source_map == TSTrue) {
        if (options->source_map == TSTrue) excludes("sourceMap", "inlineSourceMap");
        if (options->map_root != "") excludes("mapRoot", "inlineSourceMap");
    }
    if (options->composite == TSTrue) {
        if (options->declaration == TSFalse)
            create_diagnostic_for_option_name(Composite_projects_may_not_disable_declaration_emit, "declaration");
        if (options->incremental == TSFalse)
            create_diagnostic_for_option_name(Composite_projects_may_not_disable_incremental_compilation,
                                              "declaration");
    }
    if (options->ts_build_info_file == "" && options->incremental == TSTrue && options->config_file_path == "") {
        create_compiler_options_diagnostic(
            Option_incremental_is_only_valid_with_a_known_configuration_file_like_tsconfig_json_or_when_tsBuildInfoFile_is_explicitly_provided,
            nullptr);
    }
    verify_project_references();
    if (options->composite == TSTrue) {
        Collections::Set<PathKey> root_paths{};
        for (auto file_name : opts.config->file_names()) root_paths.add(to_path_key(file_name));
        for (auto file : files) {
            if (auto root_path = file->path_key(); source_file_may_be_emitted(file) && !root_paths.has(root_path)) {
                processing_diagnostics.push(create(ProcessingDiagnostic{
                    .file = file->path_key(),
                    .message =
                        File_0_is_not_listed_within_the_file_list_of_project_1_Projects_must_list_all_files_or_use_an_include_pattern,
                    .args = slice_of<Str>(file->file_name().as_string(), config_file_path.as_string())}));
            }
        }
    }
    auto for_each_option_paths_syntax = [&](auto callback) -> Diagnostic* {
        return TsOptions::for_each_property_assignment<Diagnostic>(
            compiler_options_syntax, "paths",
            [&](PropertyAssignment* path_prop) -> Diagnostic* {
                if (!is_object_literal_expression(path_prop->initializer)) return nullptr;
                return callback(path_prop->initializer->as_object_literal_expression());
            },
            nullptr);
    };
    auto create_diagnostic_for_option_paths = [&](bool on_key, Str key, Message* message, Slice<Any> args) {
        if (!for_each_option_paths_syntax([&](ObjectLiteralExpression* paths) -> Diagnostic* {
                return report_at_property(paths, on_key, key, "", message, args);
            }))
            create_compiler_options_diagnostic(message, args);
    };
    auto create_diagnostic_for_option_path_key_value = [&](Str key, int value_index, Message* message,
                                                           Slice<Any> args) {
        if (!for_each_option_paths_syntax([&](ObjectLiteralExpression* paths) -> Diagnostic* {
                return TsOptions::for_each_property_assignment<Diagnostic>(
                    paths, key,
                    [&](PropertyAssignment* key_props) -> Diagnostic* {
                        if (!is_array_literal_expression(key_props->initializer)) return nullptr;
                        auto elements = key_props->initializer->elements();
                        return len(elements) > value_index ? report_at(elements[value_index], message, args) : nullptr;
                    },
                    nullptr);
            }))
            create_compiler_options_diagnostic(message, args);
    };
    for (auto [key, value] : each(options->paths)) {
        if (!has_zero_or_one_asterisk_character(key))
            create_diagnostic_for_option_paths(true, key, Pattern_0_can_have_at_most_one_Asterisk_character, Args(key));
        if (value == nullptr)
            create_diagnostic_for_option_paths(false, key, Substitutions_for_pattern_0_should_be_an_array, Args(key));
        else if (len(value) == 0)
            create_diagnostic_for_option_paths(false, key, Substitutions_for_pattern_0_shouldn_t_be_an_empty_array,
                                               Args(key));
        for (auto [i, subst] : enumerate(value)) {
            if (!has_zero_or_one_asterisk_character(subst)) {
                create_diagnostic_for_option_path_key_value(
                    key, i, Substitution_0_in_pattern_1_can_have_at_most_one_Asterisk_character, Args(subst, key));
            }
            if (!path_is_relative(subst) && !path_is_absolute(subst)) {
                create_diagnostic_for_option_path_key_value(
                    key, i, Non_relative_paths_are_not_allowed_Did_you_forget_a_leading_Slash, nullptr);
            } else if (is_network_path(get_normalized_absolute_path(
                           subst, options->get_paths_base_path(get_current_directory())))) {
                create_diagnostic_for_option_path_key_value(key, i, Network_path_0_is_not_supported, Args(subst));
            }
        }
    }
    if (options->source_map != TSTrue && options->inline_source_map != TSTrue) {
        if (options->inline_sources == TSTrue) {
            create_diagnostic_for_option_name(
                Option_0_can_only_be_used_when_either_option_inlineSourceMap_or_option_sourceMap_is_provided,
                "inlineSources");
        }
        if (options->source_root != "") {
            create_diagnostic_for_option_name(
                Option_0_can_only_be_used_when_either_option_inlineSourceMap_or_option_sourceMap_is_provided,
                "sourceRoot");
        }
    }
    if (options->map_root != "" && !(options->source_map == TSTrue || options->declaration_map == TSTrue))
        needs("mapRoot", "sourceMap", "declarationMap");
    if (options->declaration_dir != "" && !options->get_emit_declarations())
        needs("declarationDir", "declaration", "composite");
    if (options->declaration_map == TSTrue && !options->get_emit_declarations())
        needs("declarationMap", "declaration", "composite");
    if (options->lib != nullptr && options->no_lib == TSTrue) excludes("lib", "noLib");
    if (options->isolated_modules == TSTrue || options->verbatim_module_syntax == TSTrue) {
        if (options->preserve_const_enums == TSFalse) {
            create_diagnostic_for_option_name(
                Option_preserveConstEnums_cannot_be_disabled_when_0_is_enabled,
                options->verbatim_module_syntax == TSTrue ? Str("verbatimModuleSyntax") : "isolatedModules",
                "preserveConstEnums");
        }
    }
    if (options->out_dir != "" || options->root_dir != "" || options->source_root != "" || options->map_root != ""
        || options->get_emit_declarations() && options->declaration_dir != "") {
        auto dir = this->common_source_directory();
        if (options->out_dir != "" && dir == ""
            && Core::some(files, [&](SourceFile* f) { return f->file_name().root_length() > 1; })) {
            create_diagnostic_for_option_name(Cannot_find_the_common_subdirectory_path_for_the_input_files, "outDir");
        }
    }
    if (options->no_emit != TSTrue && options->composite != TSTrue && options->root_dir == ""
        && options->config_file_path != ""
        && (options->out_dir != "" || options->get_emit_declarations() && options->declaration_dir != ""
            || options->out_file != "")) {
        auto dir = this->common_source_directory();
        Slice<RootedFilePath> emitted_files{};
        for (auto file : files)
            if (!file->is_declaration_file && source_file_may_be_emitted(file)) emitted_files.push(file->file_name());
        auto computed_dir = OutputPaths::get_computed_common_source_directory(emitted_files, base_directory());
        if (computed_dir != "" && compare_paths(dir, computed_dir) != 0) {
            Str option1{};
            if (options->out_file != "") option1 = "outFile";
            else if (options->out_dir != "") option1 = "outDir";
            else option1 = "declarationDir";
            Str option2 = options->out_file == "" && options->out_dir != "" ? Str("declarationDir") : "";
            auto common_source_directory = computed_dir.as_string();
            if (auto [relative_path, ok] = relative_path_from_file(options->config_file_path, computed_dir); ok)
                common_source_directory = relative_path.as_module_specifier().as_string();
            auto diag = create_diagnostic_for_option(
                true, option1, option2,
                The_common_source_directory_of_0_is_1_The_rootDir_setting_must_be_explicitly_set_to_this_or_another_path_to_adjust_your_output_s_file_layout,
                Args(options->config_file_path.base_name(), common_source_directory));
            diag->add_message_chain(new_compiler_diagnostic(
                Visit_https_Colon_Slash_Slashaka_ms_Slashts6_for_migration_information, nullptr));
        }
    }
    if (options->check_js == TSTrue && !options->get_allow_js()) needs("checkJs", "allowJs");
    if (options->emit_declaration_only == TSTrue && !options->get_emit_declarations())
        needs("emitDeclarationOnly", "declaration", "composite");
    if (options->emit_decorator_metadata == TSTrue && options->experimental_decorators != TSTrue)
        needs("emitDecoratorMetadata", "experimentalDecorators");
    if (options->jsx_factory != "") {
        if (options->react_namespace != "") excludes("reactNamespace", "jsxFactory");
        if (options->jsx == JsxEmitReactJSX || options->jsx == JsxEmitReactJSXDev) excludes_jsx("jsxFactory");
        if (!Parser::parse_isolated_entity_name(options->jsx_factory)) {
            create_option_value_diagnostic("jsxFactory",
                                           Invalid_value_for_jsxFactory_0_is_not_a_valid_identifier_or_qualified_name,
                                           Args(options->jsx_factory));
        }
    } else if (options->react_namespace != ""
               && !Scanner::is_identifier_text(options->react_namespace, LanguageVariantStandard)) {
        create_option_value_diagnostic("reactNamespace", Invalid_value_for_reactNamespace_0_is_not_a_valid_identifier,
                                       Args(options->react_namespace));
    }
    if (options->jsx_fragment_factory != "") {
        if (options->jsx_factory == "") needs("jsxFragmentFactory", "jsxFactory");
        if (options->jsx == JsxEmitReactJSX || options->jsx == JsxEmitReactJSXDev) excludes_jsx("jsxFragmentFactory");
        if (!Parser::parse_isolated_entity_name(options->jsx_fragment_factory)) {
            create_option_value_diagnostic(
                "jsxFragmentFactory",
                Invalid_value_for_jsxFragmentFactory_0_is_not_a_valid_identifier_or_qualified_name,
                Args(options->jsx_fragment_factory));
        }
    }
    if (options->react_namespace != "") {
        if (options->jsx == JsxEmitReactJSX || options->jsx == JsxEmitReactJSXDev) excludes_jsx("reactNamespace");
    }
    if (options->jsx_import_source != "" && options->jsx == JsxEmitReact) excludes_jsx("jsxImportSource");
    auto module_kind = options->get_emit_module_kind();
    if (options->allow_importing_ts_extensions == TSTrue
        && !(options->no_emit == TSTrue || options->emit_declaration_only == TSTrue
             || options->rewrite_relative_import_extensions == TSTrue)) {
        create_option_value_diagnostic(
            "allowImportingTsExtensions",
            Option_allowImportingTsExtensions_can_only_be_used_when_one_of_noEmit_emitDeclarationOnly_or_rewriteRelativeImportExtensions_is_set,
            nullptr);
    }
    auto module_resolution = options->get_module_resolution_kind();
    if (options->resolve_package_json_exports == TSTrue
        && !module_resolution_supports_package_json_exports_and_imports(module_resolution)) {
        create_diagnostic_for_option_name(
            Option_0_can_only_be_used_when_moduleResolution_is_set_to_node16_nodenext_or_bundler,
            "resolvePackageJsonExports");
    }
    if (options->resolve_package_json_imports == TSTrue
        && !module_resolution_supports_package_json_exports_and_imports(module_resolution)) {
        create_diagnostic_for_option_name(
            Option_0_can_only_be_used_when_moduleResolution_is_set_to_node16_nodenext_or_bundler,
            "resolvePackageJsonImports");
    }
    if (options->custom_conditions != nullptr
        && !module_resolution_supports_package_json_exports_and_imports(module_resolution)) {
        create_diagnostic_for_option_name(
            Option_0_can_only_be_used_when_moduleResolution_is_set_to_node16_nodenext_or_bundler, "customConditions");
    }
    if (module_resolution == ModuleResolutionKindBundler && !module_kind_is_non_node_esm(module_kind)
        && module_kind != ModuleKindPreserve && module_kind != ModuleKindCommonJS) {
        create_option_value_diagnostic(
            "moduleResolution", Option_0_can_only_be_used_when_module_is_set_to_preserve_commonjs_or_es2015_or_later,
            Args(Str("bundler")));
    }
    if (ModuleKindNode16 <= module_kind && module_kind <= ModuleKindNodeNext
        && !(ModuleResolutionKindNode16 <= module_resolution && module_resolution <= ModuleResolutionKindNodeNext)) {
        auto [v, ok] = module_kind_to_module_resolution_kind.find(module_kind);
        create_option_value_diagnostic(
            "moduleResolution",
            Option_moduleResolution_must_be_set_to_0_or_left_unspecified_when_option_module_is_set_to_1,
            Args(ok ? module_resolution_kind_string(v) : Str("Node16"), module_kind_string(module_kind)));
    } else if (ModuleResolutionKindNode16 <= module_resolution && module_resolution <= ModuleResolutionKindNodeNext
               && !(ModuleKindNode16 <= module_kind && module_kind <= ModuleKindNodeNext)) {
        auto module_resolution_name = module_resolution_kind_string(module_resolution);
        create_option_value_diagnostic("module",
                                       Option_module_must_be_set_to_0_when_option_moduleResolution_is_set_to_1,
                                       Args(module_resolution_name, module_resolution_name));
    }
    if (options->no_emit != TSTrue && options->suppress_output_path_check != TSTrue) {
        Collections::Set<PathKey> emit_files_seen{};
        auto verify_emit_file_path = [&](RootedFilePath emit_file_name) {
            if (emit_file_name != "") {
                auto emit_file_path = to_path_key(emit_file_name);
                if (get_source_file_by_path(emit_file_path)) {
                    auto diag = new_compiler_diagnostic(Cannot_write_file_0_because_it_would_overwrite_input_file,
                                                        Args(emit_file_name));
                    if (config_file_path == "") {
                        diag->add_message_chain(new_compiler_diagnostic(
                            Adding_a_tsconfig_json_file_will_help_organize_projects_that_contain_both_TypeScript_and_JavaScript_files_Learn_more_at_https_Colon_Slash_Slashaka_ms_Slashtsconfig,
                            nullptr));
                    }
                    program_diagnostics.push(diag);
                }
                if (emit_files_seen.has(emit_file_path)) {
                    contested_outputs.add(emit_file_path);
                    program_diagnostics.push(new_compiler_diagnostic(
                        Cannot_write_file_0_because_it_would_be_overwritten_by_multiple_input_files,
                        Args(emit_file_name)));
                } else {
                    emit_files_seen.add(emit_file_path);
                }
            }
        };
        for (auto source_file : get_source_files_to_emit()) {
            auto paths = OutputPaths::get_output_paths_for(source_file, options, this, {});
            verify_emit_file_path(paths->js_file_path());
            verify_emit_file_path(paths->source_map_file_path());
            verify_emit_file_path(paths->declaration_file_path());
            verify_emit_file_path(paths->declaration_map_path());
        }
        verify_emit_file_path(opts.config->get_build_info_file_name());
    }
}

void Program::verify_project_references() {
    auto build_info_file_name =
        options()->suppress_output_path_check != TSTrue ? opts.config->get_build_info_file_name() : "";
    auto create_diagnostic_for_reference = [&](TsOptions::ParsedCommandLine* config, int index, Message* message,
                                               Slice<Any> args) {
        auto diag = TsOptions::create_diagnostic_at_reference_syntax(config, index, message, args);
        if (!diag) diag = new_compiler_diagnostic(message, args);
        program_diagnostics.push(diag);
    };
    range_resolved_project_reference([&](PathKey path, TsOptions::ParsedCommandLine* config,
                                         TsOptions::ParsedCommandLine* parent, int index) -> bool {
        auto ref = parent->project_references()[index];
        if (!config) {
            create_diagnostic_for_reference(parent, index, File_0_not_found, Args(ref->path));
            return true;
        }
        auto ref_options = TsOptions::ParsedCommandLine::compiler_options(config);
        if (ref_options->composite != TSTrue || ref_options->no_emit == TSTrue) {
            if (len(parent->file_names()) > 0) {
                if (ref_options->composite != TSTrue) {
                    create_diagnostic_for_reference(
                        parent, index, Referenced_project_0_must_have_setting_composite_Colon_true, Args(ref->path));
                }
                if (ref_options->no_emit == TSTrue)
                    create_diagnostic_for_reference(parent, index, Referenced_project_0_may_not_disable_emit,
                                                    Args(ref->path));
            }
        }
        if (build_info_file_name != "" && build_info_file_name == config->get_build_info_file_name()) {
            create_diagnostic_for_reference(
                parent, index,
                Cannot_write_file_0_because_it_will_overwrite_tsbuildinfo_file_generated_by_referenced_project_1,
                Args(build_info_file_name, ref->path));
        }
        return true;
    });
}

bool has_zero_or_one_asterisk_character(Str str) { return Strings::count(str, "*") < 2; }

bool module_resolution_supports_package_json_exports_and_imports(ModuleResolutionKind module_resolution) {
    return module_resolution >= ModuleResolutionKindNode16 && module_resolution <= ModuleResolutionKindNodeNext
        || module_resolution == ModuleResolutionKindBundler;
}

Slice<Diagnostic*> Program::with_bind_diagnostics(SourceFile* source_file, Slice<Diagnostic*> found) {
    auto compiler_options = options();
    if (skip_type_checking(source_file)) return nullptr;
    auto diags = Slices::clip(source_file->bind_diagnostics());
    diags.push_all(found);
    if (is_plain_js_file(source_file, compiler_options->check_js)) {
        return Core::filter(diags,
                            [&](Diagnostic* d) { return Collections::Set<i32>::has(plain_js_errors, d->code()); });
    }
    auto is_js = source_file->script_kind == ScriptKindJS || source_file->script_kind == ScriptKindJSX;
    if (auto is_check_js = is_js && is_check_js_enabled_for_file(source_file, compiler_options))
        diags.push_all(source_file->jsdoc_diagnostics());
    auto [filtered, directives_by_line] = get_diagnostics_with_preceding_directives(source_file, diags);
    for (auto [_, directive] : directives_by_line)
        if (directive.kind == CommentDirectiveKindExpectError)
            filtered.push(new_diagnostic(source_file, directive.loc, Unused_ts_expect_error_directive, nullptr));
    return filtered;
}

Tup2<Slice<Diagnostic*>, HashMap<int, CommentDirective>> Program::get_diagnostics_with_preceding_directives(
    SourceFile* source_file, Slice<Diagnostic*> diags) {
    if (len(source_file->comment_directives) == 0) return {diags, nullptr};
    auto directives_by_line = make_map<int, CommentDirective>();
    for (auto directive : source_file->comment_directives) {
        auto line = Scanner::get_ecma_line_of_position(source_file, directive.loc.pos());
        directives_by_line.set(line, directive);
    }
    auto line_starts = source_file->ecma_line_map();
    auto filtered = make_slice<Diagnostic*>(0, len(diags));
    for (auto diagnostic : diags) {
        bool ignore_diagnostic = false;
        if (diagnostic->file() != source_file) {
            filtered.push(diagnostic);
            continue;
        }
        for (auto line = Scanner::compute_line_of_position(line_starts, diagnostic->pos()) - 1; line >= 0; --line) {
            if (auto [directive, ok] = directives_by_line.find(line); ok) {
                ignore_diagnostic = true;
                directive.kind = CommentDirectiveKindIgnore;
                directives_by_line.set(line, directive);
                break;
            }
            if (!is_comment_or_blank_line(source_file->text(), int(line_starts[line]))) break;
        }
        if (!ignore_diagnostic) filtered.push(diagnostic);
    }
    return {filtered, directives_by_line};
}

Slice<Diagnostic*> Program::get_declaration_diagnostics(SourceFile* source_file) {
    if (source_file->is_declaration_file || source_file->known_declarations) return nullptr;
    if (auto [cached, ok] = declaration_diagnostic_cache.load(source_file); ok) return cached;
    if (is_json_source_file(source_file) || !source_file_may_be_emitted(source_file)) return nullptr;
    auto& declarations = *alloc<Declarations::DeclarationChecker>(
        Declarations::DeclarationChecker(checker_pool->file_associations[source_file],
                                         source_file));
    declarations.check_source_file();
    auto diagnostics = declarations.diagnostics;
    tie(diagnostics, ignore) = declaration_diagnostic_cache.load_or_store(source_file, diagnostics);
    return diagnostics;
}

bool is_comment_or_blank_line(Str text, int pos) {
    while (pos < len(text) && (text[pos] == ' ' || text[pos] == '\t')) pos++;
    return pos == len(text) || pos < len(text) && (text[pos] == '\r' || text[pos] == '\n')
        || pos + 1 < len(text) && text[pos] == '/' && text[pos + 1] == '/';
}

Slice<Diagnostic*> sort_and_deduplicate_diagnostics(Slice<Diagnostic*> diagnostics) {
    diagnostics = Slices::clone(diagnostics);
    Slices::sort_func(diagnostics, compare_diagnostics);
    return compact_and_merge_related_infos(diagnostics);
}

Slice<Diagnostic*> compact_and_merge_related_infos(Slice<Diagnostic*> diagnostics) {
    if (len(diagnostics) < 2) return diagnostics;
    int i = 0;
    int j = 0;
    while (i < len(diagnostics)) {
        auto d = diagnostics[i];
        int n = 1;
        while (i + n < len(diagnostics) && equal_diagnostics_no_related_info(d, diagnostics[i + n])) n++;
        if (n > 1) {
            Slice<Diagnostic*> related_infos{};
            for (int k = 0; k < n; ++k) related_infos.push_all(diagnostics[i + k]->related_information());
            if (related_infos != nullptr) {
                Slices::sort_func(related_infos, compare_diagnostics);
                related_infos = Slices::compact_func(related_infos, equal_diagnostics);
                d = d->clone()->set_related_info(related_infos);
            }
        }
        diagnostics[j] = d;
        i += n;
        ++j;
    }
    clear(diagnostics.from(j));
    return diagnostics.to(j);
}

CompilerOptions* Program::options_for(HasFileName* file) {
    return project_reference_file_mapper->get_compiler_options_for_file(file);
}

ModuleKind Program::get_emit_module_format_of_file(HasFileName* file) {
    return get_emit_module_format_of_file_worker(file->file_name(), options_for(file),
                                                 get_source_file_meta_data(file->path_key()));
}

ModuleKind Program::get_emit_syntax_for_usage_location(HasFileName* file, Node* location) {
    return get_emit_syntax_for_usage_location_worker(file->file_name(), get_source_file_meta_data(file->path_key()),
                                                     location, options_for(file));
}

ModuleKind Program::get_implied_node_format_for_emit(HasFileName* file) {
    return get_implied_node_format_for_emit_worker(file->file_name(), options_for(file)->get_emit_module_kind(),
                                                   get_source_file_meta_data(file->path_key()));
}

ModuleKind Program::get_mode_for_usage_location(HasFileName* file, Node* location) {
    return Compiler::get_mode_for_usage_location(file->file_name(), get_source_file_meta_data(file->path_key()),
                                                 location, options_for(file));
}

ModuleKind Program::get_default_resolution_mode_for_file(HasFileName* file) {
    return Compiler::get_default_resolution_mode_for_file(
        file->file_name(), get_source_file_meta_data(file->path_key()), options_for(file));
}

RootedDirectoryPath Program::common_source_directory() {
    common_source_directory_once.run([&]() {
        auto files = [&]() -> Slice<RootedFilePath> {
            return map_filtered<SourceFile*, RootedFilePath>(
                this->files, [&](SourceFile* file) -> Tup2<RootedFilePath, bool> {
                    return {file->file_name(), source_file_may_be_emitted(file) && !file->is_declaration_file};
                });
        };
        common_source_directory_ = OutputPaths::get_common_source_directory(
            options(), files, base_directory(), own([this](Slice<RootedFilePath> a0, RootedDirectoryPath a1) mutable {
                return check_source_files_belong_to_path(a0, a1);
            }));
    });
    return common_source_directory_;
}

bool Program::check_source_files_belong_to_path(Slice<RootedFilePath> source_files,
                                                RootedDirectoryPath root_directory) {
    bool all_files_belong_to_path = true;
    for (auto file : source_files) {
        if (!contains_path(root_directory, file)) {
            processing_diagnostics.push(create(ProcessingDiagnostic{
                .file = to_path_key(file),
                .message = File_0_is_not_under_rootDir_1_rootDir_is_expected_to_contain_all_source_files,
                .args = slice_of<Str>(file.as_string(), root_directory.as_string())}));
            all_files_belong_to_path = false;
        }
    }
    return all_files_belong_to_path;
}

SourceFile* Program::get_source_file(RootedFilePath file_name) {
    return get_source_file_by_path(to_path_key(file_name));
}

SourceFile* Program::get_source_file_for_resolved_module(Module::ResolvedModule* resolved) {
    return get_source_file_with_redirect(resolved->resolved_file_name, resolved->resolved_path);
}

SourceFile* Program::get_source_file_with_redirect(RootedFilePath file_name, PathKey path) {
    auto file = get_source_file_by_path(path);
    if (!file) {
        auto filename = get_parse_file_redirect_by_file_name(file_name);
        if (filename != "") return get_source_file(filename);
    }
    return file;
}

SourceFile* Program::get_source_file_by_path(PathKey path) {
    if (auto redirect = redirect_files_by_path[path]) path = redirect->target;
    auto task = tasks_by_path[path];
    return task ? task->file : nullptr;
}

bool Program::is_source_file_from_external_library(SourceFile* file) {
    auto task = tasks_by_path[file->path_key()];
    return task && task->data->lowest_depth > 0;
}

Tup2<Str, Node*> Program::get_jsx_runtime_import_specifier(PathKey path) {
    if (auto result = result_of(path).jsx_runtime_import_specifier)
        return {result->module_reference, result->specifier};
    return {};
}

Node* Program::get_import_helpers_import_specifier(PathKey path) {
    return result_of(path).import_helpers_import_specifier;
}

Symlinks::KnownSymlinks* Program::get_symlink_cache() {
    known_symlinks_once.run([&] {
        auto add_all = [&](const auto& resolutions) {
            for (auto [_, resolution] : resolutions)
                known_symlinks.process_resolution(resolution->original_path, resolution->resolved_file_name);
        };
        for (auto result : results) add_all(result->resolutions_in_file);
        for (auto result : results) add_all(result->type_resolutions_in_file);
        Collections::Set<PathKey> seen_package_jsons{};
        for (auto file : files) {
            auto& meta = result_of(file->path_key()).metadata;
            if (meta.package_json_directory == "" || !source_file_may_be_emitted(file)
                || !seen_package_jsons.add_if_absent(to_path_key(meta.package_json_directory))) {
                continue;
            }
            auto package_json_name = meta.package_json_directory.resolve_file("package.json");
            auto info = get_package_json_info(package_json_name);
            if (!PackageJson::InfoCacheEntry::get_contents(info)) continue;
            for (auto [dep, _] : Collections::Set<Str>::keys(
                     PackageJson::InfoCacheEntry::get_contents(info)->get_runtime_dependency_names())) {
                auto possible_directory_path = to_path_key(
                    meta.package_json_directory.resolve_directory(combine_paths("node_modules", slice_of<Str>(dep))));
                if (known_symlinks.has_directory(possible_directory_path)) continue;
                if (!Strings::has_prefix(dep, "@types")) {
                    auto possible_types_directory_path = to_path_key(meta.package_json_directory.resolve_directory(
                        combine_paths("node_modules", slice_of<Str>(Module::get_types_package_name(dep)))));
                    if (known_symlinks.has_directory(possible_types_directory_path)) continue;
                }
                if (auto package_resolution =
                        resolver->resolve_package_directory(dep, package_json_name, ResolutionModeCommonJS, nullptr);
                    Module::ResolvedModule::is_resolved(package_resolution)
                    && package_resolution->original_path != "") {
                    known_symlinks.process_resolution(
                        RootedDirectoryPath(package_resolution->original_path).resolve_file("package.json"),
                        RootedDirectoryPath(package_resolution->resolved_file_name).resolve_file("package.json"));
                }
            }
        }
    });
    return &known_symlinks;
}

struct DiskHost : CompilerHost {
    Vfs::FS* fs_{};
    RootedDirectoryPath default_library_path_{};
    TsOptions::ExtendedConfigCache* extended_config_cache{};
    Func<void(Message*, Slice<Any>)> trace_{};
    CompilerOptions* build_options{};
    Collections::OrderedMap<Str, Any>* raw_build_options{};
    Vfs::FS* fs() { return fs_; }
    RootedDirectoryPath default_library_path() { return default_library_path_; }
    void trace(Message* msg, Slice<Any> args) { trace_(msg, args); }

    SourceFile* get_source_file(SourceFileParseOptions opts) {
        auto [text, ok] = fs()->read_file(opts.file_name);
        if (!ok) return nullptr;
        auto file = Parser::parse_source_file(opts, text, ensure_script_kind_from_file_name(opts.file_name));
        Binder::bind_source_file(file);
        return file;
    }

    TsOptions::ParsedCommandLine* get_resolved_project_reference(RootedFilePath file_name, PathKey path) {
        return TsOptions::get_parsed_command_line_of_config_file_path(file_name, path, build_options, raw_build_options,
                                                                      fs_, extended_config_cache)
            .a;
    }
};

DiskHost* new_cached_fs_compiler_host(Vfs::FS* fs, RootedDirectoryPath default_library_path,
                                      TsOptions::ExtendedConfigCache* extended_config_cache,
                                      Func<void(Message*, Slice<Any>)> trace) {
    return build<DiskHost>([&](DiskHost& o_) {
        o_.fs_ = build<CachedVfs::FS>([&](CachedVfs::FS& cached) { cached.fs = fs; });
        o_.default_library_path_ = default_library_path;
        o_.extended_config_cache = extended_config_cache;
        o_.trace_ = trace;
    });
}

}
