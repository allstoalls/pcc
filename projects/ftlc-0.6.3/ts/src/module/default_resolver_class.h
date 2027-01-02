// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Module {
bool Resolved::is_resolved(Resolved* r) { return r && r->path != ""; }

ResolutionCandidate resolution_candidate_from_file_name(RootedFilePath file_name) {
    return ResolutionCandidate{.path = file_name};
}

ResolutionCandidate resolution_candidate_from_directory_path(RootedDirectoryPath directory, Str path) {
    return ResolutionCandidate{.path = directory.resolve_file(path),
                               .directory_only = TsPath::has_trailing_directory_separator(path)};
}

ResolutionCandidate resolution_candidate_from_relative_path(RootedDirectoryPath directory, RelativePath path) {
    auto directory_only = path == "" || path.has_trailing_directory_separator();
    if (path != "" && directory_only) path = path.without_trailing_directory_separator();
    if (path == "") return ResolutionCandidate{.path = directory, .directory_only = true};
    return ResolutionCandidate{.path = directory.resolve_relative_file(path), .directory_only = directory_only};
}

Str ResolutionCandidate::as_string() {
    if (directory_only) return ensure_trailing_directory_separator(path.as_string());
    return path.as_string();
}

FileNameStem ResolutionCandidate::remove_file_extension() { return RootedFilePath(path).remove_file_extension(); }

FileNameStem ResolutionCandidate::remove_extension(Str extension) {
    return RootedFilePath(path).remove_extension(extension);
}

bool ResolutionCandidate::has_directory_prefix(RootedDirectoryPath directory) {
    auto [relative, ok] = path.relative_to(directory);
    return ok && (relative != "" || directory_only);
}

RelativePath ResolutionCandidate::relative_to_directory(RootedDirectoryPath directory) {
    auto [relative, ok] = path.relative_to(directory);
    if (!ok) panic(Str("resolution candidate must be within prefix"));
    if (directory_only) return relative.with_trailing_directory_separator();
    return relative;
}

Tup2<FileNameStem, Str> ResolutionCandidate::split_extension() {
    RootedFilePath file_name = this->path;
    auto extension = file_name.extension();
    auto extensionless = remove_file_extension();
    if (extensionless.as_string() == this->path.as_string()) {
        auto path = this->path.as_string();
        extension = path.from(Strings::last_index(path, "."));
        extensionless = remove_extension(extension);
    }
    return {extensionless, extension};
}

struct Tracer {
    Slice<DiagAndArgs> traces{};
    static void write(Tracer* t, Message* diag, Slice<Any> args) {
        if (t) t->traces.push(DiagAndArgs{.message = diag, .args = args});
    }

    static Slice<DiagAndArgs> get_traces(Tracer* t) {
        if (t) return t->traces;
        return nullptr;
    }

    void trace_resolution_using_project_reference(TsOptions::ParsedCommandLine* redirected_reference) {
        if (redirected_reference != nullptr && redirected_reference->compiler_options())
            Tracer::write(this, Using_compiler_options_of_project_reference_redirect_0,
                          Args(redirected_reference->config_name()));
    }

    void trace_type_reference_directive_result(Str type_reference_directive_name,
                                               ResolvedTypeReferenceDirective* result) {
        if (!result->is_resolved()) {
            Tracer::write(this, Type_reference_directive_0_was_not_resolved, Args(type_reference_directive_name));
        } else if (result->package_id.name != "") {
            Tracer::write(this,
                          Type_reference_directive_0_was_successfully_resolved_to_1_with_Package_ID_2_primary_Colon_3,
                          Args(type_reference_directive_name, result->resolved_file_name, result->package_id.string(),
                               result->primary));
        } else {
            Tracer::write(this, Type_reference_directive_0_was_successfully_resolved_to_1_primary_Colon_2,
                          Args(type_reference_directive_name, result->resolved_file_name, result->primary));
        }
    }
};

CompilerOptions* get_compiler_options_with_redirect(CompilerOptions* compiler_options,
                                                    TsOptions::ParsedCommandLine* redirected_reference) {
    if (redirected_reference == nullptr) return compiler_options;
    if (auto options_from_redirect = redirected_reference->compiler_options()) return options_from_redirect;
    return compiler_options;
}

Slice<Str> get_conditions(CompilerOptions* options, ModuleKind resolution_mode) {
    auto module_resolution = options->get_module_resolution_kind();
    if (resolution_mode == ModuleKindNone && module_resolution == ModuleResolutionKindBundler)
        resolution_mode = ModuleKindESNext;
    auto conditions = make_slice<Str>(0, 3 + len(options->custom_conditions));
    if (resolution_mode == ModuleKindESNext) conditions.push("import");
    else conditions.push("require");
    if (options->no_dts_resolution != TSTrue) conditions.push("types");
    if (module_resolution != ModuleResolutionKindBundler) conditions.push("node");
    conditions = concatenate(conditions, options->custom_conditions);
    return conditions;
}

NodeResolutionFeatures get_node_resolution_features(CompilerOptions* options) {
    switch (options->get_module_resolution_kind()) {
        case ModuleResolutionKindNode16: return NodeResolutionFeaturesNode16Default;
        case ModuleResolutionKindNodeNext: return NodeResolutionFeaturesNodeNextDefault;
    }
    auto features = NodeResolutionFeaturesAll;
    if (options->resolve_package_json_exports == TSTrue) features |= NodeResolutionFeaturesExports;
    else if (options->resolve_package_json_exports == TSFalse) features &= ~NodeResolutionFeaturesExports;
    if (options->resolve_package_json_imports == TSTrue) features |= NodeResolutionFeaturesImports;
    else if (options->resolve_package_json_imports == TSFalse) features &= ~NodeResolutionFeaturesImports;
    return features;
}

int move_to_next_directory_separator_if_available(Str path, int prev_separator_index, bool is_folder) {
    auto offset = prev_separator_index + 1;
    int next_separator_index = -1;
    if (offset <= len(path)) next_separator_index = Strings::index(path.from(offset), "/");
    if (next_separator_index == -1) {
        if (is_folder) return len(path);
        return prev_separator_index;
    }
    return next_separator_index + offset;
}

ParsedPatterns* try_parse_patterns(Collections::OrderedMap<Str, Slice<Str>>* path_mappings) {
    auto parsed = create<ParsedPatterns>();
    for (auto [path, _] : each(path_mappings)) {
        auto pattern = try_parse_pattern(path);
        if (!pattern.is_valid()) continue;
        if (pattern.star_index == -1) parsed->matchable_string_set.add(path);
        else parsed->patterns.push(pattern);
    }
    return parsed;
}

Pattern match_pattern_or_exact(ParsedPatterns* patterns, Str candidate) {
    if (patterns->matchable_string_set.has(candidate)) return Pattern{.text = candidate, .star_index = -1};
    if (len(patterns->patterns) == 0) return Pattern{};
    return find_best_pattern_match<Pattern>(patterns->patterns, Core::identity<Pattern>, candidate);
}

ResolutionCandidate normalize_path_for_cjs_resolution(RootedDirectoryPath containing_directory, Str module_name) {
    auto trimmed_module_name = Strings::trim_right(module_name, "/\\");
    auto last_separator = Strings::last_index_any(trimmed_module_name, "/\\");
    auto last_part = trimmed_module_name.from(last_separator + 1);
    auto candidate = resolution_candidate_from_directory_path(containing_directory, module_name);
    auto directory_only = len(trimmed_module_name) != len(module_name) || last_part == "." || last_part == ".."
        || TsPath::has_trailing_directory_separator(candidate.path.as_string());
    candidate.directory_only = directory_only;
    return candidate;
}

bool matches_pattern_with_trailer(Str target, Str name) {
    if (Strings::has_suffix(target, "*")) return false;
    auto [before, after, ok] = Strings::cut(target, "*");
    if (!ok) return false;
    return Strings::has_prefix(name, before) && Strings::has_suffix(name, after);
}

bool extension_is_ok(Extensions extensions, Str extension) {
    return ((extensions & ExtensionsJavaScript)
                && (extension == TsPath::extension_js || extension == TsPath::extension_jsx
                    || extension == TsPath::extension_mjs || extension == TsPath::extension_cjs)
            || (extensions & ExtensionsTypeScript)
                && (extension == TsPath::extension_ts || extension == TsPath::extension_tsx
                    || extension == TsPath::extension_mts || extension == TsPath::extension_cts)
            || (extensions & ExtensionsDeclaration)
                && (extension == TsPath::extension_dts || extension == TsPath::extension_dmts
                    || extension == TsPath::extension_dcts)
            || (extensions & ExtensionsJson) && extension == TsPath::extension_json);
}

Slice<Str> get_automatic_type_directive_names(CompilerOptions* options, RootedDirectoryPath base_directory,
                                              Vfs::FS* fs) {
    if (!options->uses_wildcard_types()) {
        if (options->types != nullptr) return options->types;
        return slice_of<Str>();
    }
    Slice<Str> wildcard_matches{};
    auto [type_roots, _1] = options->get_effective_type_roots(base_directory);
    for (auto root : type_roots) {
        if (fs->directory_exists(root)) {
            for (auto type_directive_path : fs->get_accessible_entries(root).directories) {
                auto type_directive_directory = root.resolve_directory(type_directive_path);
                auto package_json_path = type_directive_directory.resolve_file("package.json");
                bool is_not_needed_package = false;
                if (fs->file_exists(package_json_path))
                    is_not_needed_package = PackageJson::parse(fs->read_file(package_json_path).a).typings.type
                        == PackageJson::JSONValueTypeNull;
                if (!is_not_needed_package) {
                    auto base_file_name = type_directive_directory.base_name();
                    if (!Strings::has_prefix(base_file_name, ".")) wildcard_matches.push(base_file_name);
                }
            }
        }
    }
    Slice<Str> result{};
    for (auto t : options->types)
        if (t == "*") result.push_all(wildcard_matches);
        else result.push(t);
    return deduplicate(result);
}

struct DefaultResolver {
    CompilerOptions* compiler_options{};
    Vfs::FS* fs{};
    RootedDirectoryPath base_directory{};
    Collections::SyncMap<PathKey, PackageJson::InfoCacheEntry*> package_jsons{};
    Collections::SyncMap<ModuleResolutionCacheKey, ResolvedModule*> module_resolution_cache{};
    Collections::SyncMap<TypeRefDirectiveResolutionCacheKey, ResolvedTypeReferenceDirective*>
        type_ref_directive_resolution_cache{};
    Collections::SyncMap<StringLists, ParsedPatterns*> parsed_patterns_for_paths{};
#include "module/members/resolver.cpp"
};

}
