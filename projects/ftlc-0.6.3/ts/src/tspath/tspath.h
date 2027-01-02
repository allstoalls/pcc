// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsPath {
struct SourceMapLocation : Str {
    using Str::Str;
    constexpr SourceMapLocation() = default;
    constexpr SourceMapLocation(Str s) : Str(s) {}
};

struct FileSpec : Str {
    using Str::Str;
    constexpr FileSpec() = default;
    constexpr FileSpec(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
};

struct PathPattern : Str {
    using Str::Str;
    constexpr PathPattern() = default;
    constexpr PathPattern(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
};

struct ModuleSpecifier : Str {
    using Str::Str;
    constexpr ModuleSpecifier() = default;
    constexpr ModuleSpecifier(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    bool is_absolute();
    bool is_relative();
    bool contains(Str substring) { return Strings::contains(Str(*this), substring); }
    ModuleSpecifier resolve(Slice<Str> parts);
    ModuleSpecifier combine_relative(RelativePath path);
};

struct PathKey : Str {
    using Str::Str;
    constexpr PathKey() = default;
    constexpr PathKey(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    PathKey parent() { return PathKey(get_directory_path_from_normalized(Str(*this))); }
    bool extension_is_one_of(Slice<Str> extensions) { return file_extension_is_one_of(Str(*this), extensions); }
    bool has_js_file_extension();
    PathKey case_insensitive_key();
    bool contains_path(PathKey child);
};

struct RelativePath : Str {
    using Str::Str;
    constexpr RelativePath() = default;
    constexpr RelativePath(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    ModuleSpecifier as_module_specifier();
    RelativePath change_extension(Str extension);
    Str base_name();
    bool is_parent_relative() { return (*this) == ".." || Strings::has_prefix(Str(*this), "../"); }
    bool has_trailing_directory_separator();
    RelativePath without_trailing_directory_separator();
    RelativePath with_trailing_directory_separator();
    bool requires_resolution();
};

struct RootedPath : Str {
    using Str::Str;
    constexpr RootedPath() = default;
    constexpr RootedPath(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    RootedDirectoryPath directory();
    Str base_name();
    Tup2<RelativePath, bool> relative_to(RootedDirectoryPath directory);
};

struct RootedFilePath : Str {
    using Str::Str;
    constexpr RootedFilePath() = default;
    constexpr RootedFilePath(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    int compare(RootedFilePath other) { return Strings::compare(Str(*this), Str(other)); }
    RootedPath as_path() { return RootedPath(*this); }
    ModuleSpecifier as_module_specifier() { return ModuleSpecifier(*this); }
    RootedDirectoryPath directory() { return as_path().directory(); }
    RootedFilePath append_suffix(Str suffix);
    FileNameStem as_stem() { return FileNameStem(*this); }
    FileNameStem remove_file_extension();
    FileNameStem remove_extension(Str extension);
    RootedFilePath change_extension(Str extension);
    Str base_name() { return as_path().base_name(); }
    bool extension_is(Str extension);
    bool extension_is_one_of(Slice<Str> extensions);
    Str extension();
    Str any_extension(Slice<Str> extensions);
    bool has_extension();
    bool has_implementation_ts_file_extension();
    bool has_ts_file_extension();
    Str try_extract_ts_extension();
    Str declaration_file_extension();
    Str declaration_emit_extension();
    Slice<Str> possible_original_input_extensions();
    bool has_js_file_extension();
    bool is_declaration_file();
    int root_length();
    Tup2<RelativePath, bool> relative_to(RootedDirectoryPath directory);
    bool contains_lowercase_directory_sequence(Str sequence);
    Tup3<RootedDirectoryPath, RootedDirectoryPath, bool> split_at_last_component(Str component);
    int directory_separator_count() { return Strings::count(Str(*this), "/"); }
};

struct FileNameStem : Str {
    using Str::Str;
    constexpr FileNameStem() = default;
    constexpr FileNameStem(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    RootedFilePath append_suffix(Str suffix);
};

struct RootedDirectoryPath : Str {
    using Str::Str;
    constexpr RootedDirectoryPath() = default;
    constexpr RootedDirectoryPath(Str s) : Str(s) {}
    Str as_string() { return Str(*this); }
    RootedPath as_path() { return RootedPath(*this); }
    Str base_name() { return as_path().base_name(); }
    bool contains_lowercase_directory_sequence(Str sequence);
    RootedFilePath resolve_file(Str path);
    RootedFilePath resolve_relative_file(RelativePath path);
    RootedDirectoryPath resolve_directory(Str path);
    template <class T, class F0> Tup2<T, bool> for_each_ancestor_directory(const F0& callback);
};

constexpr Str extension_ts = ".ts";
constexpr Str extension_tsx = ".tsx";
constexpr Str extension_dts = ".d.ts";
constexpr Str extension_js = ".js";
constexpr Str extension_jsx = ".jsx";
constexpr Str extension_json = ".json";
constexpr Str extension_ts_build_info = ".tsbuildinfo";
constexpr Str extension_mjs = ".mjs";
constexpr Str extension_mts = ".mts";
constexpr Str extension_dmts = ".d.mts";
constexpr Str extension_cjs = ".cjs";
constexpr Str extension_cts = ".cts";
constexpr Str extension_dcts = ".d.cts";
constexpr rune directory_separator = 47;
constexpr Str url_scheme_separator = "://";
bool is_declaration_file_name(Str file_name);
Str get_declaration_file_extension(Str file_name);
Str get_declaration_file_extension_from_normalized(Str file_name);
bool path_is_absolute(Str path);
Str combine_paths(Str first_path, Slice<Str> paths);
Slice<Str> path_components(Str path, int root_length);
int get_encoded_root_length(Str path);
int get_root_length(Str path);
Str get_directory_path_from_normalized(Str path);
Str normalize_slashes(Str path);
Str resolve_path_without_trailing_directory_separator(Str path, Slice<Str> paths);
Slice<Str> get_normalized_path_components_from_combined(Str path);
Str get_normalized_absolute_path_from_normalized_slashes(Str file_name);
Tup2<Str, bool> simple_normalize_path(Str path);
bool has_relative_path_segment(Str p);
Str normalize_path(Str path);
Str remove_trailing_directory_separator(Str path);
Str remove_trailing_directory_separators(Str path);
Str ensure_trailing_directory_separator(Str path);
Slice<Str> get_path_components_relative_to(Slice<Str> from_components, Slice<Str> to_components, bool ignore_case);
Str resolve_relative_path_to_directory_or_url(Str directory_path_or_url, Str relative_or_absolute_path,
                                              bool is_absolute_path_an_url, RootedDirectoryPath current_directory);
Str get_relative_path_to_directory_or_url(Slice<Str> path_components, bool is_absolute_path_an_url);
Str get_base_file_name_from_normalized(Str path);
Str get_any_extension_from_path(Str path, Slice<Str> extensions);
Str get_any_extension_from_normalized_path(Str path);
Str get_any_extension_from_path_worker(Str path, Slice<Str> extensions);
Str try_get_extension_from_path(Str path, Str extension);
bool path_is_relative(Str path);
Str ensure_path_is_non_module_name(Str path);
bool file_extension_is(Str path, Str extension);
Tup2<RelativePath, bool> relative_path_from_directory(RootedDirectoryPath directory, Str to, bool ignore_case = false);
Tup2<RootedPath, bool> try_rooted_path_from_absolute(Str path);
Str ensure_rooted_path_root_separator(Str path);
Tup2<RootedPath, bool> try_rooted_path_from_normalized(Str path);
void validate_file_name_suffix(Str prefix, Str suffix);
void validate_file_extension(Str extension);
RootedFilePath rooted_file_path_from_extension_mutation(Str path);
bool contains_path(RootedDirectoryPath parent, Str child, bool ignore_case = false);
Tup2<RelativePath, bool> relative_path_within_directory(RootedDirectoryPath directory, Str path);
Tup2<Str, bool> trim_contained_path(Str parent, Str child, bool ignore_case);
Str relative_path_from_normalized_paths(Str from, Str to, bool ignore_case);
RootedFilePath rooted_file_path_from_resolved(Str path);
bool can_append_path_without_normalization(Str path);
bool is_normalized_slashes_relative_path(Str path);
Tup2<Str, bool> append_path_with_leading_dot_segments(RootedDirectoryPath directory, Str path);
Str append_path_to_directory(RootedDirectoryPath directory, Str path);
int last_directory_separator(Str path);

}
