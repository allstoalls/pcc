// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace ModuleSpecifiers {
int compare_paths_by_redirect(ModulePath a, ModulePath b) {
    if (auto c = compare_booleans(b.is_redirect, a.is_redirect); c != 0) return c;
    if (auto c = Cmp::compare(a.file_name.directory_separator_count(), b.file_name.directory_separator_count()); c != 0)
        return c;
    return TsPath::compare_paths(a.file_name, b.file_name);
}

bool path_is_bare_specifier(ModuleSpecifier path) { return !path.is_absolute() && !path.is_relative(); }

Str get_js_extension_for_declaration_file_extension(Str ext) {
    if (ext == extension_dts) return extension_js;
    else if (ext == extension_dmts) return extension_mjs;
    else if (ext == extension_dcts) return extension_cjs;
    else return ext.sub(2, len(ext) - 3);
}

Str try_get_real_file_name_for_non_js_declaration_file_name(Str file_name) {
    auto base_name = get_base_file_name(file_name);
    if (!Strings::has_suffix(file_name, extension_ts) || !Strings::contains(base_name, ".d.")
        || Strings::has_suffix(base_name, extension_dts)) {
        return "";
    }
    auto no_extension = remove_extension(file_name, extension_ts);
    auto last_dot_index = Strings::last_index(no_extension, ".");
    auto ext = no_extension.from(last_dot_index);
    auto [before, _1, _2] = Strings::cut(no_extension, ".d.");
    return before + ext;
}

Str get_js_extension_for_file(Str file_name, CompilerOptions* options) {
    auto result = Module::try_get_js_extension_for_file(file_name, options);
    if (len(result) == 0)
        panic(Fmt::sprintf("Extension %s is unsupported:: FileName:: %s",
                           Args(extension_from_path(file_name), file_name)));
    return result;
}

Str get_js_extension_for_file_name(RootedFilePath file_name, CompilerOptions* options) {
    auto result = Module::try_get_js_extension_for_file_name(file_name, options);
    if (len(result) == 0)
        panic(Fmt::sprintf("Extension %s is unsupported:: FileName:: %s", Args(file_name.extension(), file_name)));
    return result;
}

Str extension_from_path(Str path) {
    auto ext = try_get_extension_from_path(path);
    if (len(ext) == 0) panic(Fmt::sprintf("File %s has unknown extension.", Args(path)));
    return ext;
}

bool try_get_any_file_from_path(Compiler::Program* host, RootedFilePath path) {
    auto exists = [&](Str extension) { return host->file_exists(path.append_suffix(extension)); };
    for (auto extensions : all_supported_extensions)
        for (auto extension : extensions)
            if (exists(extension)) return true;
    return exists(".node") || exists(".json");
}

Slice<RelativePath> get_paths_relative_to_root_dirs(RootedFilePath path, Slice<RootedDirectoryPath> root_dirs) {
    Slice<RelativePath> results{};
    for (auto root_dir : root_dirs) {
        auto relative_path = get_relative_path_if_in_same_volume(path, root_dir);
        if (!is_path_relative_to_parent(relative_path)) results.push(relative_path);
    }
    return results;
}

bool is_path_relative_to_parent(RelativePath path) { return path.is_parent_relative(); }

RelativePath get_relative_path_if_in_same_volume(RootedFilePath path, RootedDirectoryPath directory_path) {
    auto [relative_path, ok] = relative_path_from_directory(directory_path, path);
    if (!ok) return "";
    return relative_path;
}

Str resolve_path_pattern_if_in_same_volume(Str path, RootedDirectoryPath directory_path) {
    auto relative_path =
        resolve_relative_path_to_directory_or_url(directory_path.as_string(), path, false, directory_path);
    if (is_rooted_disk_path(relative_path)) return "";
    return relative_path;
}

bool package_json_paths_are_equal(RootedDirectoryPath a, RootedDirectoryPath b) {
    if (a == b) return true;
    if (a == "" || b == "") return false;
    return TsPath::compare_paths(a, b) == 0;
}

bool prefers_ts_extension(Slice<ModuleSpecifierEnding> allowed_endings) {
    auto js_priority = Slices::index(allowed_endings, ModuleSpecifierEndingJsExtension);
    auto ts_priority = Slices::index(allowed_endings, ModuleSpecifierEndingTsExtension);
    if (ts_priority > -1) return ts_priority < js_priority;
    return false;
}

Str replace_first_star(Str s, Str replacement) { return Strings::replace(s, "*", replacement, 1); }

NodeModulePathParts* get_node_module_path_parts(RootedFilePath file_name) {
    auto full_path = file_name.as_string();
    int top_level_node_modules_index = -1;
    int package_name_start = -1;
    int package_root_index = -1;
    int part_end = 0;
    NodeModulesPathParseState state = NodeModulesPathParseStateBeforeNodeModules;
    while (part_end >= 0) {
        auto part_start = part_end;
        part_end = index_after(full_path, "/", part_start + 1);
        switch (state) {
            case NodeModulesPathParseStateBeforeNodeModules:
                if (Strings::has_prefix(full_path.from(part_start), "/node_modules/")) {
                    top_level_node_modules_index = part_start;
                    state = NodeModulesPathParseStateNodeModules;
                }
                break;
            case NodeModulesPathParseStateNodeModules:
                package_name_start = part_start + 1;
                if (package_name_start >= len(full_path)) return nullptr;
                if (full_path[package_name_start] == '@') {
                    state = NodeModulesPathParseStateScope;
                } else {
                    package_root_index = part_end;
                    state = NodeModulesPathParseStatePackageContent;
                }
                break;
            case NodeModulesPathParseStateScope:
                package_root_index = part_end;
                state = NodeModulesPathParseStatePackageContent;
                break;
            case NodeModulesPathParseStatePackageContent:
                if (Strings::has_prefix(full_path.from(part_start), "/node_modules/"))
                    state = NodeModulesPathParseStateNodeModules;
                break;
        }
    }
    if (top_level_node_modules_index == -1 || package_name_start == -1) return nullptr;
    auto root_length = file_name.root_length();
    auto search_root_end = max<int>(top_level_node_modules_index, root_length);
    auto top_level_node_modules_search_root = rooted_directory_path_from_normalized(full_path.to(search_root_end));
    auto top_level_node_modules_directory =
        rooted_directory_path_from_normalized(full_path.to(top_level_node_modules_index + 13));
    if (package_root_index == -1) {
        return create(NodeModulePathParts{.top_level_node_modules_search_root = top_level_node_modules_search_root,
                                          .top_level_node_modules_directory = top_level_node_modules_directory,
                                          .package_name = full_path.from(package_name_start),
                                          .is_direct_node_modules_file = true});
    }
    auto package_root_directory = rooted_directory_path_from_normalized(full_path.to(package_root_index));
    return create(NodeModulePathParts{
        .top_level_node_modules_search_root = top_level_node_modules_search_root,
        .top_level_node_modules_directory = top_level_node_modules_directory,
        .package_root_directory = package_root_directory,
        .package_name = full_path.sub(package_name_start, package_root_index),
        .package_relative_path = relative_path_from_normalized(full_path.from(package_root_index + 1))});
}

}
