// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace ModuleSpecifiers {
struct NodeModulePathParts {
    RootedDirectoryPath top_level_node_modules_search_root{};
    RootedDirectoryPath top_level_node_modules_directory{};
    RootedDirectoryPath package_root_directory{};
    Str package_name{};
    RelativePath package_relative_path{};
    bool is_direct_node_modules_file{};
};

struct AmbientModuleInfo {
    ModuleSpecifier name{};
    Symbol* symbol{};
};

struct Info {
    RootedFilePath importing_source_file_name{};
    RootedDirectoryPath source_directory{};
    HashMap<Str, Str>* from_paths = nullptr;
};

struct PkgJsonDirAttemptResult {
    RootedFilePath module_file_to_try{};
    RootedDirectoryPath package_root_directory{};
    bool blocked_by_exports{};
    ModuleSpecifier verbatim_from_exports{};
};

struct SpecPair {
    ModuleSpecifierEnding ending{};
    ModuleSpecifier value{};
};

struct ModuleSpecifiersResult {
    Slice<ModuleSpecifier> specifiers{};
    Symbol* ambient_module_symbol{};
};

struct ModulePath {
    RootedFilePath file_name{};
    bool is_in_node_modules{};
    bool is_redirect{};
};

Str extension_from_path(Str path);
bool is_path_relative_to_parent(RelativePath path);
RelativePath get_relative_path_if_in_same_volume(RootedFilePath path, RootedDirectoryPath directory_path);
AmbientModuleInfo try_get_module_name_from_ambient_module(Symbol* module_symbol, Checker::Checker* checker);
Slice<ModulePath> get_each_file_name_of_module(RootedFilePath importing_file_name, RootedFilePath imported_file_name,
                                               Compiler::Program* host, bool prefer_symlinks);
ModuleSpecifier process_ending(ModuleSpecifier specifier, RootedFilePath source_file_name,
                               Slice<ModuleSpecifierEnding> allowed_endings, CompilerOptions* options,
                               Compiler::Program* host);
ModuleSpecifier try_get_module_name_from_root_dirs(
    Slice<RootedDirectoryPath> root_dirs, RootedFilePath module_file_name, RootedDirectoryPath source_directory,
    Slice<ModuleSpecifierEnding> allowed_endings, CompilerOptions* compiler_options, Compiler::Program* host);
PkgJsonDirAttemptResult try_directory_with_package_json(
    RootedDirectoryPath package_root_directory, RootedDirectoryPath package_base_directory, Str package_name,
    ModulePath path_obj, SourceFile* importing_source_file, Compiler::Program* host, ModuleKind override_mode,
    CompilerOptions* options, Slice<ModuleSpecifierEnding> allowed_endings);
bool is_package_main_file(RootedFilePath module_file_name, RootedDirectoryPath package_root_directory,
                          Str main_file_relative, Str package_type);
ModuleSpecifier try_get_module_name_from_exports(CompilerOptions* options, Compiler::Program* host,
                                                 RootedFilePath target_file_name, RootedDirectoryPath package_directory,
                                                 Str package_name, PackageJson::JSONValue exports,
                                                 Slice<Str> conditions);
ModuleSpecifier try_get_module_name_from_package_json_imports(RootedFilePath module_file_name,
                                                              RootedDirectoryPath source_directory,
                                                              CompilerOptions* options, Compiler::Program* host,
                                                              ModuleKind import_mode, bool prefer_ts_extension);
Str try_get_module_name_from_paths(Str relative_to_base_url, RootedFilePath file_name,
                                   Collections::OrderedMap<Str, Slice<Str>>* paths,
                                   Slice<ModuleSpecifierEnding> allowed_endings, RootedDirectoryPath base_directory,
                                   Compiler::Program* host, CompilerOptions* compiler_options);
bool validate_ending(SpecPair c, Str relative_to_base_url, RootedFilePath file_name, CompilerOptions* compiler_options,
                     Compiler::Program* host);
Str try_get_module_name_from_exports_or_imports(CompilerOptions* options, Compiler::Program* host,
                                                RootedFilePath target_file_name, RootedDirectoryPath package_directory,
                                                Str package_name, PackageJson::JSONValue exports, Slice<Str> conditions,
                                                MatchingMode mode, bool is_imports, bool prefer_ts_extension);
Slice<ModulePath> get_all_module_paths_worker(Info info, RootedFilePath imported_file_name, Compiler::Program* host);
Slice<ModuleSpecifier> compute_module_specifiers(Info info, Slice<ModulePath> module_paths,
                                                 CompilerOptions* compiler_options, SourceFile* importing_source_file,
                                                 Compiler::Program* host, bool for_esm,
                                                 ModuleKind override_import_mode);
ModuleSpecifier get_local_module_specifier(RootedFilePath module_file_name, Info info,
                                           CompilerOptions* compiler_options, Compiler::Program* host,
                                           ModuleKind import_mode, Slice<ModuleSpecifierEnding> allowed_endings,
                                           bool paths_only);
ModuleSpecifier try_get_module_name_as_node_module(ModulePath path_obj, Info info, SourceFile* importing_source_file,
                                                   Compiler::Program* host, CompilerOptions* options, bool for_esm,
                                                   ModuleKind override_mode);

}
