// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Core {
template <class T> struct Arena {
    Stored<T>* create();
    Slice<T> new_slice(int size);
    Slice<T> new_slice1(T t);
    Slice<T> clone(Slice<T> t);
};

struct ProjectReference {
    RootedPath path{};
    Str original_path{};
    bool circular{};
};

struct LevenshteinBuffers {
    Slice<double> previous{};
    Slice<double> current{};
};

template <class K, class V> struct LinkStore {
    using R = Stored<V>*;
    ::FlatMap<K, R> entries{};
    R get(K key);
    bool has(K key);
    R try_get(K key);
};

template <class V> struct PagedLinkStore {
    using R = Stored<V>*;
    static constexpr bool in = sizeof(V) <= 4 * sizeof(Packed);
    static constexpr int shift = in ? 6 : 8;
    struct Page {
        u64 used = 0;
        Stored<V> v[64];
    };
    using Pg = std::conditional_t<in, Page, Array<R, 256>>;
    Slice<Pg*> pages{};
    R get(u64 key);
    COLD R create(u64 key);
    R try_get(u64 key);
};

struct PluginImport {
    Str name{};
    u64 hash() const { return hash_all(name); }
};

using StringLists = Collections::OrderedMap<Str, Slice<Str>>*;
#define COMPILER_OPTIONS(O) \
  O(Tristate, allow_js, "allowJs") O(Tristate, allow_arbitrary_extensions, "allowArbitraryExtensions") \
  O(Tristate, allow_importing_ts_extensions, "allowImportingTsExtensions") \
  O(Tristate, allow_non_ts_extensions, "allowNonTsExtensions") O(Tristate, allow_umd_global_access, "allowUmdGlobalAccess") \
  O(Tristate, allow_unreachable_code, "allowUnreachableCode") O(Tristate, allow_unused_labels, "allowUnusedLabels") \
  O(Tristate, assume_changes_only_affect_direct_dependencies, "assumeChangesOnlyAffectDirectDependencies") \
  O(Tristate, check_js, "checkJs") O(Slice<Str>, custom_conditions, "customConditions") \
  O(Tristate, composite, "composite") O(Tristate, emit_declaration_only, "emitDeclarationOnly") \
  O(Tristate, emit_bom, "emitBOM") O(Tristate, emit_decorator_metadata, "emitDecoratorMetadata") \
  O(Tristate, declaration, "declaration") O(RootedDirectoryPath, declaration_dir, "declarationDir") \
  O(Tristate, declaration_map, "declarationMap") O(Tristate, deduplicate_packages, "deduplicatePackages") \
  O(Tristate, disable_size_limit, "disableSizeLimit") \
  O(Tristate, disable_source_of_project_reference_redirect, "disableSourceOfProjectReferenceRedirect") \
  O(Tristate, disable_solution_searching, "disableSolutionSearching") \
  O(Tristate, disable_referenced_project_load, "disableReferencedProjectLoad") \
  O(Tristate, erasable_syntax_only, "erasableSyntaxOnly") \
  O(Tristate, exact_optional_property_types, "exactOptionalPropertyTypes") \
  O(Tristate, experimental_decorators, "experimentalDecorators") \
  O(Tristate, force_consistent_casing_in_file_names, "forceConsistentCasingInFileNames") \
  O(Tristate, isolated_modules, "isolatedModules") O(Tristate, isolated_declarations, "isolatedDeclarations") \
  O(Tristate, ignore_config, "ignoreConfig") O(Str, ignore_deprecations, "ignoreDeprecations") \
  O(Tristate, import_helpers, "importHelpers") O(Tristate, inline_source_map, "inlineSourceMap") \
  O(Tristate, inline_sources, "inlineSources") O(Tristate, init, "init") O(Tristate, incremental, "incremental") \
  O(JsxEmit, jsx, "jsx") O(Str, jsx_factory, "jsxFactory") O(Str, jsx_fragment_factory, "jsxFragmentFactory") \
  O(Str, jsx_import_source, "jsxImportSource") O(Slice<Str>, lib, "lib") O(Tristate, lib_replacement, "libReplacement") \
  O(Str, locale, "locale") O(SourceMapLocation, map_root, "mapRoot") O(ModuleKind, module, "module") \
  O(ModuleResolutionKind, module_resolution, "moduleResolution") O(Slice<Str>, module_suffixes, "moduleSuffixes") \
  O(ModuleDetectionKind, module_detection, "moduleDetection") O(NewLineKind, new_line, "newLine") \
  O(Tristate, no_emit, "noEmit") O(Tristate, no_check, "noCheck") O(Tristate, no_error_truncation, "noErrorTruncation") \
  O(Tristate, no_fallthrough_cases_in_switch, "noFallthroughCasesInSwitch") O(Tristate, no_implicit_any, "noImplicitAny") \
  O(Tristate, no_implicit_this, "noImplicitThis") O(Tristate, no_implicit_returns, "noImplicitReturns") \
  O(Tristate, no_emit_helpers, "noEmitHelpers") O(Tristate, no_lib, "noLib") \
  O(Tristate, no_property_access_from_index_signature, "noPropertyAccessFromIndexSignature") \
  O(Tristate, no_unchecked_indexed_access, "noUncheckedIndexedAccess") O(Tristate, no_emit_on_error, "noEmitOnError") \
  O(Tristate, no_unused_locals, "noUnusedLocals") O(Tristate, no_unused_parameters, "noUnusedParameters") \
  O(Tristate, no_resolve, "noResolve") O(Tristate, no_implicit_override, "noImplicitOverride") \
  O(Tristate, no_unchecked_side_effect_imports, "noUncheckedSideEffectImports") \
  O(RootedDirectoryPath, out_dir, "outDir") O(StringLists, paths, "paths") \
  O(Slice<PluginImport>, plugins, "plugins") O(Tristate, preserve_const_enums, "preserveConstEnums") \
  O(Tristate, preserve_symlinks, "preserveSymlinks") O(RootedPath, project, "project") \
  O(Tristate, resolve_json_module, "resolveJsonModule") \
  O(Tristate, resolve_package_json_exports, "resolvePackageJsonExports") \
  O(Tristate, resolve_package_json_imports, "resolvePackageJsonImports") O(Tristate, remove_comments, "removeComments") \
  O(Tristate, disable_dynamic_import_extension_rewriting, "disableDynamicImportExtensionRewriting") \
  O(Tristate, rewrite_relative_import_extensions, "rewriteRelativeImportExtensions") \
  O(Str, react_namespace, "reactNamespace") O(RootedDirectoryPath, root_dir, "rootDir") \
  O(Slice<RootedDirectoryPath>, root_dirs, "rootDirs") O(Tristate, skip_lib_check, "skipLibCheck") \
  O(Tristate, stable_type_ordering, "stableTypeOrdering") O(Tristate, strict, "strict") \
  O(Tristate, strict_bind_call_apply, "strictBindCallApply") \
  O(Tristate, strict_builtin_iterator_return, "strictBuiltinIteratorReturn") \
  O(Tristate, strict_function_types, "strictFunctionTypes") O(Tristate, strict_null_checks, "strictNullChecks") \
  O(Tristate, strict_property_initialization, "strictPropertyInitialization") \
  O(Tristate, strip_internal, "stripInternal") O(Tristate, skip_default_lib_check, "skipDefaultLibCheck") \
  O(Tristate, source_map, "sourceMap") O(SourceMapLocation, source_root, "sourceRoot") \
  O(Tristate, suppress_output_path_check, "suppressOutputPathCheck") O(ScriptTarget, target, "target") \
  O(Tristate, trace_resolution, "traceResolution") O(RootedFilePath, ts_build_info_file, "tsBuildInfoFile") \
  O(Slice<RootedDirectoryPath>, type_roots, "typeRoots") O(Slice<Str>, types, "types") \
  O(Tristate, use_define_for_class_fields, "useDefineForClassFields") \
  O(Tristate, use_unknown_in_catch_variables, "useUnknownInCatchVariables") \
  O(Tristate, verbatim_module_syntax, "verbatimModuleSyntax") O(int*, max_node_module_js_depth, "maxNodeModuleJsDepth") \
  O(Tristate, allow_synthetic_default_imports, "allowSyntheticDefaultImports") O(Tristate, always_strict, "alwaysStrict") \
  O(RootedDirectoryPath, base_url, "baseUrl") O(Tristate, downlevel_iteration, "downlevelIteration") \
  O(Tristate, es_module_interop, "esModuleInterop") O(RootedFilePath, out_file, "outFile") \
  O(RootedFilePath, config_file_path, "configFilePath") O(Tristate, no_dts_resolution, "noDtsResolution") \
  O(RootedDirectoryPath, paths_base_path, "pathsBasePath") O(Tristate, diagnostics, "diagnostics") \
  O(Tristate, extended_diagnostics, "extendedDiagnostics") \
  O(RootedFilePath, generate_cpu_profile, "generateCpuProfile") \
  O(RootedDirectoryPath, generate_trace, "generateTrace") O(Tristate, list_emitted_files, "listEmittedFiles") \
  O(Tristate, list_files, "listFiles") O(Tristate, explain_files, "explainFiles") \
  O(Tristate, list_files_only, "listFilesOnly") O(Tristate, no_emit_for_js_files, "noEmitForJsFiles") \
  O(Tristate, preserve_watch_output, "preserveWatchOutput") O(Tristate, pretty, "pretty") \
  O(Tristate, version, "version") O(Tristate, watch, "watch") O(Tristate, show_config, "showConfig") \
  O(Tristate, build, "build") O(Tristate, help, "help") O(Tristate, all, "all") \
  O(Tristate, run_external_code, "runExternalCode") O(RootedDirectoryPath, pprof_dir, "pprofDir") \
  O(Tristate, single_threaded, "singleThreaded") O(Tristate, quiet, "quiet") O(int*, checkers, "checkers")

struct Pattern {
    Str text{};
    int star_index{};
    bool operator==(const Pattern&) const = default;
    bool is_valid() { return star_index == -1 || star_index < len(text); }
    bool matches(Str candidate);
    Str matched_text(Str candidate);
};

struct TextRange {
    TextPos pos_{};
    TextPos end_{};
    bool operator==(const TextRange&) const = default;
    u64 hash() const { return hash_all(pos_, end_); }
    int pos() { return int(pos_); }
    int end() { return int(end_); }
    int len() { return int(end_ - pos_); }
    bool contains(int pos) { return pos >= int(this->pos_) && pos < int(end_); }
    bool contains_inclusive(int pos) { return pos >= int(this->pos_) && pos <= int(end_); }
};

template <class T> struct Stack {
    Slice<T> data{};
    int len();
};

extern Func<HashMap<Str, bool>()> node_core_modules;
RootedFilePath resolve_config_file_name_of_project_reference(RootedPath path);
template <class T, class U, class F1> Slice<U> map(Slice<T> slice, const F1& f);
template <class T> bool same(Slice<T> s1, Slice<T> s2);
template <class T, class F1> int find_last_index(Slice<T> slice, const F1& f);
template <class T> Func<T()> memoize(Func<T()> create);
Iter::Seq<TextPos> compute_ecma_line_starts_seq(Str text);
template <class T, class F2, class F3>
T get_spelling_suggestion(Str name, Iter::Seq<T> candidates, const F2& get_name, const F3& compare, int max_candidates);
template <class T> T identity(T t);
template <class T, class F1> bool some(Slice<T> slice, const F1& f) {
    for (auto value : slice)
        if (f(value)) return true;
    return false;
}

template <class T, class F1> bool every(Slice<T> slice, const F1& f) {
    for (auto value : slice)
        if (!f(value)) return false;
    return true;
}

}
