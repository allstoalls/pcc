// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Module {
struct ModuleResolutionCacheKey {
    RootedDirectoryPath containing_directory{};
    Str module_name{};
    ModuleKind resolution_mode{};
    RootedFilePath redirect_config_name{};
    bool operator==(const ModuleResolutionCacheKey&) const = default;
    u64 hash() const { return hash_all(containing_directory, module_name, resolution_mode, redirect_config_name); }
};

struct TypeRefDirectiveResolutionCacheKey {
    RootedDirectoryPath containing_directory{};
    Str type_reference_name{};
    ModuleKind resolution_mode{};
    RootedFilePath redirect_config_name{};
    bool from_inferred_types_containing_file{};
    bool operator==(const TypeRefDirectiveResolutionCacheKey&) const = default;
    u64 hash() const {
        return hash_all(containing_directory, type_reference_name, resolution_mode, redirect_config_name,
                        from_inferred_types_containing_file);
    }
};

struct PackageId {
    Str name{};
    Str sub_module_name{};
    Str version{};
    Str peer_dependencies{};
    bool operator==(const PackageId&) const = default;
    u64 hash() const { return hash_all(name, sub_module_name, version, peer_dependencies); }
    Str string() { return Fmt::sprintf("%s@%s%s", Args(package_name(), version, peer_dependencies)); }
    Str package_name();
};

struct Resolved {
    RootedFilePath path{};
    Str extension{};
    PackageId package_id{};
    RootedFilePath original_path{};
    bool resolved_using_ts_extension{};
    static bool is_resolved(Resolved*);
};

struct ResolutionCandidate {
    RootedPath path{};
    bool directory_only{};
    Str as_string();
    Str string() { return as_string(); }
    RootedDirectoryPath as_directory_path() { return path; }
    RootedDirectoryPath directory() { return path.directory(); }
    bool has_trailing_directory_separator() { return directory_only; }
    FileNameStem remove_file_extension();
    FileNameStem remove_extension(Str extension);
    bool has_directory_prefix(RootedDirectoryPath directory);
    RelativePath relative_to_directory(RootedDirectoryPath directory);
    Tup2<FileNameStem, Str> split_extension();
};

struct DiagAndArgs {
    Message* message{};
    Slice<Any> args{};
};

struct ParsedPatterns {
    Collections::Set<Str> matchable_string_set{};
    Slice<Pattern> patterns{};
};

struct ModeAwareCacheKey {
    Str name{};
    ModuleKind mode{};
    bool operator==(const ModeAwareCacheKey&) const = default;
    u64 hash() const { return hash_all(name, mode); }
};

struct ResolvedModule {
    Slice<Diagnostic*> resolution_diagnostics{};
    RootedFilePath resolved_file_name{};
    PathKey resolved_path{};
    RootedFilePath original_path{};
    Str extension{};
    bool resolved_using_ts_extension{};
    bool is_external_library_import{};
    bool is_custom_resolution{};
    PackageId package_id{};
    RootedFilePath alternate_result{};
    static bool is_resolved(ResolvedModule* r) { return r && r->resolved_file_name != ""; }
};

struct ResolvedTypeReferenceDirective {
    Slice<Diagnostic*> resolution_diagnostics{};
    bool primary{};
    RootedFilePath resolved_file_name{};
    PathKey resolved_path{};
    RootedFilePath original_path{};
    PackageId package_id{};
    bool is_external_library_import{};
    bool is_resolved() { return resolved_file_name != ""; }
};

constexpr Str inferred_types_containing_file = "__inferred type names__.ts";
RootedDirectoryPath parse_node_module_package_root(Str path, bool is_directory);
int move_to_next_directory_separator_if_available(Str path, int prev_separator_index, bool is_folder);

}
