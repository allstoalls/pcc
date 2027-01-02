// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsPath {
RootedPath to_rooted_path(Str path, RootedDirectoryPath current_directory) {
    if (path == "") panic(Str("path must not be empty"));
    auto normalized = get_normalized_absolute_path_from_directory(path, current_directory);
    if (get_encoded_root_length(normalized) == 0) panic(Str("path must be rooted"));
    return RootedPath(ensure_rooted_path_root_separator(normalized));
}

RootedPath rooted_path_from_absolute(Str path) {
    auto [result, ok] = try_rooted_path_from_absolute(path);
    if (!ok) panic(Str("path must be absolute"));
    return result;
}

Tup2<RootedPath, bool> try_rooted_path_from_absolute(Str path) {
    if (!path_is_absolute(path)) return {"", false};
    return {RootedPath(ensure_rooted_path_root_separator(get_normalized_absolute_path(path, ""))), true};
}

Str ensure_rooted_path_root_separator(Str path) {
    if (get_root_length(path) == len(path)) {
        if (!has_trailing_directory_separator(path)) return path + Str(rune_to_str(directory_separator));
    }
    return path;
}

RootedPath rooted_path_from_normalized(Str path) {
    auto [result, ok] = try_rooted_path_from_normalized(path);
    if (!ok) panic(Str("path must be rooted and normalized: ") + path);
    return result;
}

Tup2<RootedPath, bool> try_rooted_path_from_normalized(Str path) {
    auto root_length = get_encoded_root_length(path);
    if (root_length < 0) root_length = ~root_length;
    if (path == "" || root_length == 0 || Strings::index_byte(path, '\\') >= 0
        || root_length < len(path) && path[root_length] == '/' || has_relative_path_segment(path.from(root_length))
        || len(path) == root_length && !has_trailing_directory_separator(path)
        || len(path) > root_length && has_trailing_directory_separator(path)) {
        return {"", false};
    }
    return {RootedPath(path), true};
}

RootedFilePath to_rooted_file_path(Str file_name, RootedDirectoryPath current_directory) {
    return RootedFilePath(to_rooted_path(file_name, current_directory));
}

RootedFilePath rooted_file_path_from_normalized(Str file_name) {
    return RootedFilePath(rooted_path_from_normalized(file_name));
}

RootedDirectoryPath to_rooted_directory_path(Str directory, RootedDirectoryPath current_directory) {
    return RootedDirectoryPath(to_rooted_path(directory, current_directory));
}

RootedDirectoryPath rooted_directory_path_from_absolute(Str directory) {
    return RootedDirectoryPath(rooted_path_from_absolute(directory));
}

RootedDirectoryPath rooted_directory_path_from_normalized(Str directory) {
    return RootedDirectoryPath(rooted_path_from_normalized(directory));
}

RootedDirectoryPath RootedPath::directory() {
    auto path = Str(*this);
    auto root_length = get_root_length(path);
    if (root_length == len(path)) return RootedDirectoryPath(*this);
    path = remove_trailing_directory_separator(path);
    return RootedDirectoryPath(path.to(max<int>(root_length, last_directory_separator(path))));
}

RootedFilePath RootedFilePath::append_suffix(Str suffix) {
    validate_file_name_suffix(as_string(), suffix);
    auto result = RootedFilePath(Str(*this) + suffix);
    if (result != "") rooted_path_from_normalized(result.as_string());
    return result;
}

void validate_file_name_suffix(Str prefix, Str suffix) {
    if (prefix == "" && suffix != "") panic(Str("cannot append a suffix to an empty file name"));
    if (Strings::contains_any(suffix, "/\\")) panic(Str("file name suffix must not contain a directory separator"));
}

FileNameStem RootedFilePath::remove_file_extension() {
    return FileNameStem(TsPath::remove_file_extension(as_string()));
}

FileNameStem RootedFilePath::remove_extension(Str extension) {
    validate_file_extension(extension);
    if (!Strings::has_suffix(as_string(), extension)) panic(Str("file name does not have extension: ") + extension);
    return FileNameStem(TsPath::remove_extension(as_string(), extension));
}

RootedFilePath FileNameStem::append_suffix(Str suffix) {
    validate_file_name_suffix(as_string(), suffix);
    return RootedFilePath(as_string() + suffix);
}

RootedFilePath RootedFilePath::change_extension(Str extension) {
    validate_file_extension(extension);
    return rooted_file_path_from_extension_mutation(TsPath::change_extension(Str(*this), extension));
}

void validate_file_extension(Str extension) {
    if (Strings::contains_any(extension, "/\\")) panic(Str("file extension must not contain a directory separator"));
}

RootedFilePath rooted_file_path_from_extension_mutation(Str path) {
    auto base_name = get_base_file_name_from_normalized(path);
    if (base_name == "." || base_name == ".."
        || has_trailing_directory_separator(path) && len(path) > get_root_length(path))
        panic(Str("file extension change must preserve path normalization"));
    return rooted_file_path_from_resolved(path);
}

Str RootedPath::base_name() { return get_base_file_name_from_normalized(Str(*this)); }
bool RootedFilePath::extension_is(Str extension) { return file_extension_is(Str(*this), extension); }

bool RootedFilePath::extension_is_one_of(Slice<Str> extensions) {
    return file_extension_is_one_of(Str(*this), extensions);
}

Str RootedFilePath::extension() { return try_get_extension_from_path(Str(*this)); }

Str RootedFilePath::any_extension(Slice<Str> extensions) {
    if (len(extensions) == 0) return get_any_extension_from_normalized_path(Str(*this));
    return get_any_extension_from_path(Str(*this), extensions);
}

bool RootedFilePath::has_extension() { return Strings::contains(get_base_file_name_from_normalized(Str(*this)), "."); }

bool RootedFilePath::has_implementation_ts_file_extension() {
    return TsPath::has_implementation_ts_file_extension(Str(*this));
}

bool RootedFilePath::has_ts_file_extension() { return TsPath::has_ts_file_extension(Str(*this)); }
Str RootedFilePath::try_extract_ts_extension() { return TsPath::try_extract_ts_extension(Str(*this)); }
Str RootedFilePath::declaration_file_extension() { return get_declaration_file_extension_from_normalized(Str(*this)); }
Str RootedFilePath::declaration_emit_extension() { return get_declaration_emit_extension_for_path(Str(*this)); }

Slice<Str> RootedFilePath::possible_original_input_extensions() {
    return get_possible_original_input_extension_for_extension(Str(*this));
}

bool RootedFilePath::has_js_file_extension() { return TsPath::has_js_file_extension(Str(*this)); }
bool RootedFilePath::is_declaration_file() { return get_declaration_file_extension_from_normalized(Str(*this)) != ""; }
int RootedFilePath::root_length() { return get_root_length(Str(*this)); }

Tup2<RelativePath, bool> RootedFilePath::relative_to(RootedDirectoryPath directory) {
    return as_path().relative_to(directory);
}

Tup2<RelativePath, bool> RootedPath::relative_to(RootedDirectoryPath directory) {
    return relative_path_within_directory(directory, (*this));
}

bool RootedFilePath::contains_lowercase_directory_sequence(Str sequence) {
    return Strings::contains(Str(*this), sequence);
}

Tup3<RootedDirectoryPath, RootedDirectoryPath, bool> RootedFilePath::split_at_last_component(Str component) {
    if (component == "" || Strings::contains_any(component, "/\\") || component == "." || component == "..")
        panic(Str("invalid path component"));
    auto needle = Str("/") + component;
    auto path = Str(*this);
    for (auto end = len(path); end > 0;) {
        auto index = Strings::last_index(path.to(end), needle);
        if (index == -1) return {"", "", false};
        auto component_end = index + len(needle);
        if (index >= root_length() - 1 && (component_end == len(path) || path[component_end] == directory_separator)) {
            auto before_end = max<int>(index, root_length());
            return {RootedDirectoryPath(path.to(before_end)), RootedDirectoryPath(path.to(component_end)), true};
        }
        end = index;
    }
    return {"", "", false};
}

int compare_paths(Str a, Str b) {
    if (a == b) return 0;
    if (a == "") return -1;
    if (b == "") return 1;
    auto a_root_length = get_root_length(a);
    auto b_root_length = get_root_length(b);
    if (auto result = StringUtil::compare_strings_case_insensitive(a.to(a_root_length), b.to(b_root_length));
        result != 0)
        return result;
    return Strings::compare(a.from(a_root_length), b.from(b_root_length));
}

bool contains_path(RootedDirectoryPath parent, Str child, bool ignore_case) {
    return trim_contained_path(parent, child, ignore_case).b;
}

bool starts_with_directory(RootedFilePath file_name, RootedDirectoryPath directory) {
    auto [relative, ok] = trim_contained_path(directory, file_name, false);
    return ok && relative != "";
}

Tup2<RelativePath, bool> relative_path_within_directory(RootedDirectoryPath directory, Str path) {
    auto [relative, ok] = trim_contained_path(directory, path, false);
    if (!ok) return {"", false};
    return {RelativePath(relative), true};
}

Tup2<Str, bool> trim_prefix_ignoring_case(Str text, Str prefix) {
    prefix = to_file_name_lower_case(prefix);
    if (!Strings::has_prefix(to_file_name_lower_case(text), prefix)) return {text, false};
    return {trim_rune_count(text, Utf8::rune_count_in_string(prefix)), true};
}

Tup2<Str, bool> trim_contained_path(Str parent, Str child, bool ignore_case) {
    if (parent == "" || child == "") return {"", false};
    auto parent_root_length = get_root_length(parent);
    auto child_root_length = get_root_length(child);
    if (!StringUtil::equate_string_case_insensitive(parent.to(parent_root_length), child.to(child_root_length)))
        return {"", false};
    auto child_rest = child.from(child_root_length), parent_rest = parent.from(parent_root_length);
    auto [relative, ok] =
        ignore_case ? trim_prefix_ignoring_case(child_rest, parent_rest) : Strings::cut_prefix(child_rest, parent_rest);
    if (!ok
        || relative != "" && !has_trailing_directory_separator(parent) && len(parent) != parent_root_length
            && relative[0] != directory_separator) {
        return {"", false};
    }
    return {Strings::trim_prefix(relative, Str(rune_to_str(directory_separator))), true};
}

Str relative_path_from_normalized_paths(Str from, Str to, bool ignore_case) {
    auto from_components = path_components(from, get_root_length(from));
    auto to_components = path_components(to, get_root_length(to));
    return get_path_from_path_components(get_path_components_relative_to(from_components, to_components, ignore_case));
}

RootedDirectoryPath common_directory_of_files(Slice<RootedFilePath> file_names) {
    Slice<Str> common_path_components{};
    for (auto file_name : file_names) {
        auto path_components = get_path_components(file_name.as_string());
        path_components.pop();
        if (common_path_components == nullptr) {
            common_path_components = path_components;
            continue;
        }
        auto n = min<int>(len(common_path_components), len(path_components));
        for (int i = 0; i < n; ++i) {
            if (common_path_components[i] != path_components[i]) {
                if (i == 0) return "";
                common_path_components = common_path_components.to(i);
                break;
            }
        }
        if (len(path_components) < len(common_path_components))
            common_path_components = common_path_components.to(len(path_components));
    }
    if (len(common_path_components) == 0) return "";
    return RootedDirectoryPath(get_path_from_path_components(common_path_components));
}

bool RootedDirectoryPath::contains_lowercase_directory_sequence(Str sequence) {
    return Strings::contains(Str(*this), sequence);
}

RootedFilePath RootedDirectoryPath::resolve_file(Str path) {
    if ((*this) == "") panic(Str("cannot resolve from an empty directory name"));
    if (path == "") return RootedFilePath(*this);
    if (can_append_path_without_normalization(path))
        return rooted_file_path_from_resolved(append_path_to_directory((*this), path));
    if (is_normalized_slashes_relative_path(path)) {
        if (auto [resolved, ok] = append_path_with_leading_dot_segments((*this), path); ok)
            return rooted_file_path_from_resolved(resolved);
        return rooted_file_path_from_resolved(
            get_normalized_absolute_path_from_normalized_slashes(append_path_to_directory((*this), path)));
    }
    return to_rooted_file_path(path, (*this));
}

RootedFilePath RootedDirectoryPath::resolve_relative_file(RelativePath path) {
    if ((*this) == "") panic(Str("cannot resolve from an empty directory name"));
    if (path == "") return RootedFilePath(*this);
    if (path.requires_resolution()) return to_rooted_file_path(path.as_string(), (*this));
    return rooted_file_path_from_resolved(append_path_to_directory((*this), path.as_string()));
}

RootedDirectoryPath RootedDirectoryPath::resolve_directory(Str path) {
    if ((*this) == "") panic(Str("cannot resolve from an empty directory name"));
    if (path == "") return (*this);
    if (can_append_path_without_normalization(path))
        return RootedDirectoryPath(rooted_file_path_from_resolved(append_path_to_directory((*this), path)));
    if (is_normalized_slashes_relative_path(path)) {
        if (auto [resolved, ok] = append_path_with_leading_dot_segments((*this), path); ok)
            return RootedDirectoryPath(rooted_file_path_from_resolved(resolved));
        return RootedDirectoryPath(rooted_file_path_from_resolved(
            get_normalized_absolute_path_from_normalized_slashes(append_path_to_directory((*this), path))));
    }
    return to_rooted_directory_path(path, (*this));
}

RootedFilePath rooted_file_path_from_resolved(Str path) { return RootedFilePath(path); }
template <class T, class F0> Tup2<T, bool> RootedDirectoryPath::for_each_ancestor_directory(const F0& callback) {
    auto directory = *this;
    while (true) {
        auto [result, stop] = callback(directory);
        if (stop) return {result, true};
        auto parent = RootedDirectoryPath(get_directory_path_from_normalized(directory.as_string()));
        if (parent == directory) return {};
        directory = parent;
    }
}

bool can_append_path_without_normalization(Str path) {
    return is_normalized_slashes_relative_path(path) && !has_relative_path_segment(path)
        && !has_trailing_directory_separator(path);
}

bool is_normalized_slashes_relative_path(Str path) {
    return path != "" && get_encoded_root_length(path) == 0 && Strings::index_byte(path, '\\') < 0;
}

Tup2<Str, bool> append_path_with_leading_dot_segments(RootedDirectoryPath directory, Str path) {
    auto dir = directory.as_string();
    auto rest = path;
    while (true) {
        if (Strings::has_prefix(rest, "./")) {
            rest = rest.from(2);
        } else if (Strings::has_prefix(rest, "../")) {
            auto parent = get_directory_path_from_normalized(dir);
            if (parent == dir) return {"", false};
            dir = parent;
            rest = rest.from(3);
        } else {
            break;
        }
    }
    if (len(rest) == len(path) || !can_append_path_without_normalization(rest)) return {"", false};
    return {append_path_to_directory(RootedDirectoryPath(dir), rest), true};
}

Str append_path_to_directory(RootedDirectoryPath directory, Str path) {
    if (has_trailing_directory_separator(directory.as_string())) return directory.as_string() + path;
    return directory.as_string() + "/" + path;
}

int last_directory_separator(Str path) {
    for (auto i = len(path) - 1; i >= 0; --i)
        if (path[i] == directory_separator) return i;
    return -1;
}

}
