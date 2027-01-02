// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Compiler {
struct ProjectReferenceParseTask {
    RootedFilePath config_name{};
    TsOptions::ParsedCommandLine* resolved{};
    Slice<ProjectReferenceParseTask*> sub_tasks{};
    void parse(ProjectReferenceParser* project_reference_parser);
};

struct IncludeReasonDiagnosticKey {
    FileIncludeReason* reason{};
    bool relative_file_name{};
    RootedDirectoryPath relative_to{};
    bool operator==(const IncludeReasonDiagnosticKey&) const = default;
    u64 hash() const { return hash_all(reason, relative_file_name, relative_to); }
};

struct IncludeProcessor {
    Collections::SyncMap<IncludeReasonDiagnosticKey, Diagnostic*> reason_diagnostics{};
    Collections::SyncMap<FileIncludeReason*, ReferenceFileLocation*> reason_to_reference_location{};
    Collections::SyncMap<FileIncludeReason*, Diagnostic*> include_reason_to_related_info{};
    Collections::SyncMap<PathKey, Slice<Diagnostic*>> redirect_and_file_format{};
    DiagnosticsCollection* computed_diagnostics{};
    Sync_::Once computed_diagnostics_once{};
    ObjectLiteralExpression* compiler_options_syntax{};
    Sync_::Once compiler_options_syntax_once{};
    DiagnosticsCollection* get_diagnostics(Program* p);
    ReferenceFileLocation* get_reference_location(FileIncludeReason* r, Program* program);
    ObjectLiteralExpression* get_compiler_options_object_literal_syntax(Program* program);
    Diagnostic* get_related_info(FileIncludeReason* r, Program* program);
    Slice<Diagnostic*> explain_redirect_and_implied_format(Program* program, PathKey file_path,
                                                           Func<Str(RootedFilePath)> to_file_name);
};

struct CheckerAssociationPolicy {
    bool prioritize_source_files{};
    int source_file_weight_multiplier{};
    int balance_penalty_multiplier{};
};

struct ProcessingDiagnostic {
    PathKey file{};
    FileIncludeReason* diagnostic_reason{};
    Message* message{};
    Slice<Str> args{};
    Diagnostic* to_diagnostic(Program* program);
    Diagnostic* explain_unknown_reference(Program* program);
    Diagnostic* create_diagnostic_explaining_file(Program* program);
};

struct ProgramConfig {
    TsOptions::ParsedCommandLine* config{};
    Tristate single_threaded{};
};

struct ProgramHosts {
    CompilerHost* host{};
};

struct ProgramOptions : ProgramConfig, ProgramHosts {};

struct ProcessedFiles {
    FilesParser* files_parser{};
    Slice<ProcessingDiagnostic*> processing_diagnostics{};
    Slice<SourceFile*> files{};
    HashMap<PathKey, ParseTask*> tasks_by_path{};
    Slice<ParseTaskResult*> results{};
    ProjectReferenceFileMapper* project_reference_file_mapper{};
    HashMap<PathKey, LibFile*> lib_files{};
    HashMap<PathKey, RootedFilePath> output_file_to_project_reference_source{};
    HashMap<PathKey, Slice<RootedFilePath>> redirect_targets_map{};
    HashMap<PathKey, RedirectsFile*> redirect_files_by_path{};
    Slice<FileIncludeReason*> include_reasons(PathKey path);
    ParseTaskResult& result_of(PathKey path);
};

struct Program : OutputPaths::OutputPathsHost, ProcessedFiles {
    ProgramConfig opts{};
    ProgramHosts hosts{};
    Module::DefaultResolver* resolver{};
    IncludeProcessor include_processor{};
    CheckerPool* checker_pool{};
    RootedDirectoryPath common_source_directory_{};
    Sync_::Once common_source_directory_once{};
    Collections::SyncMap<SourceFile*, Slice<Diagnostic*>> declaration_diagnostic_cache{};
    Slice<Diagnostic*> program_diagnostics{};
    Collections::Set<PathKey> contested_outputs{};
    bool types_checked{};
    Func<bool()> find_more_to_check{};
    Sync_::Once source_files_to_emit_once{};
    Slice<SourceFile*> source_files_to_emit{};
    Symlinks::KnownSymlinks known_symlinks{};
    Sync_::Once known_symlinks_once{};
    Collections::SyncMap<Node*, Checker::SharedVariances*> variances{};
    Sync_::Once packages_map_once{};
    HashMap<Str, bool> packages_map{};
    bool file_exists(RootedFilePath path) { return host()->fs()->file_exists(path); }
    RootedDirectoryPath base_directory() { return opts.config->base_directory(); }
    RootedDirectoryPath get_current_directory() { return base_directory(); }
    RootedDirectoryPath get_nearest_ancestor_directory_with_package_json(RootedDirectoryPath dirname);
    PackageJson::InfoCacheEntry* get_package_json_info(RootedFilePath pkg_json_path);
    Slice<RootedFilePath> get_redirect_targets(PathKey path) { return redirect_targets_map[path]; }
    RootedFilePath get_source_of_project_reference_if_output_included(HasFileName* file);
    TsOptions::SourceOutputAndProjectReference* get_project_reference_from_source(PathKey path);
    TsOptions::SourceOutputAndProjectReference* get_project_reference_from_output_dts(PathKey path);
    TsOptions::ParsedCommandLine* get_redirect_for_resolution(HasFileName* file);
    RootedFilePath get_parse_file_redirect_by_file_name(RootedFilePath file_name);
    bool range_resolved_project_reference(
        Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f);
    Slice<SourceFile*> source_files() { return files; }
    CompilerOptions* options() { return TsOptions::ParsedCommandLine::compiler_options(opts.config); }
    CompilerHost* host() { return hosts.host; }
    bool single_threaded();
    void bind_source_files();
    Module::ResolvedModule* get_resolved_module(HasFileName* file, Str module_reference, ModuleKind mode);
    Module::ResolvedModule* get_resolved_module_from_module_specifier(HasFileName* file, Node* module_specifier);
    HashMap<Str, bool> get_packages_map();
    Slice<Diagnostic*> get_syntactic_diagnostics(SourceFile* source_file);
    Slice<Diagnostic*> get_semantic_diagnostics();
    Slice<Diagnostic*> get_diagnostics();
    Slice<Diagnostic*> get_include_processor_diagnostics(SourceFile* source_file);
    void explain_files(Io::Writer* w, RootedDirectoryPath current_directory);
    bool skip_type_checking(SourceFile* source_file);
    bool can_include_bind_and_check_diagnostics(SourceFile* source_file);
    Slice<SourceFile*> get_source_files_to_emit();
    void verify_compiler_options();
    void verify_project_references();
    Slice<Diagnostic*> get_declaration_diagnostics(SourceFile* source_file);
    Slice<Diagnostic*> with_bind_diagnostics(SourceFile* source_file, Slice<Diagnostic*> found);
    Tup2<Slice<Diagnostic*>, HashMap<int, CommentDirective>> get_diagnostics_with_preceding_directives(
        SourceFile* source_file, Slice<Diagnostic*> diags);
    SourceFileMetaData get_source_file_meta_data(PathKey path) { return result_of(path).metadata; }
    CompilerOptions* options_for(HasFileName* file);
    ModuleKind get_emit_module_format_of_file(HasFileName* source_file);
    ModuleKind get_emit_syntax_for_usage_location(HasFileName* source_file, Node* location);
    ModuleKind get_implied_node_format_for_emit(HasFileName* source_file);
    ModuleKind get_mode_for_usage_location(HasFileName* source_file, Node* location);
    ModuleKind get_default_resolution_mode_for_file(HasFileName* source_file);
    bool is_source_file_default_library(PathKey path) { return lib_files.has(path); }
    RootedDirectoryPath common_source_directory();
    bool check_source_files_belong_to_path(Slice<RootedFilePath> source_files, RootedDirectoryPath root_directory);
    SourceFile* get_source_file(RootedFilePath file_name);
    SourceFile* get_source_file_for_resolved_module(Module::ResolvedModule* resolved);
    SourceFile* get_source_file_with_redirect(RootedFilePath file_name, PathKey path);
    SourceFile* get_source_file_by_path(PathKey path);
    Slice<SourceFile*> get_source_files() { return files; }
    bool is_source_file_from_external_library(SourceFile* file);
    Tup2<Str, Node*> get_jsx_runtime_import_specifier(PathKey path);
    Node* get_import_helpers_import_specifier(PathKey path);
    bool source_file_may_be_emitted(SourceFile* source_file);
    Symlinks::KnownSymlinks* get_symlink_cache();
};

struct FileIncludeReason {
    FileIncludeKind kind{};
    bool is_default_lib{};
    int index{};
    ReferencedFileData* referenced_file{};
    AutomaticTypeDirectiveFileData* automatic_type_directive{};
    static bool is_referenced_file(FileIncludeReason*);
    ReferenceFileLocation* get_referenced_location(Program* program);
    Diagnostic* to_diagnostic(Program* program, bool relative_file_name, RootedDirectoryPath relative_to);
    Diagnostic* compute_diagnostic(Program* program, Func<Str(RootedFilePath)> to_file_name);
    Diagnostic* compute_reference_file_diagnostic(Program* program, Func<Str(RootedFilePath)> to_file_name);
    Diagnostic* to_related_info(Program* program);
    Diagnostic* compute_reference_file_related_info(Program* program);
};

struct ReferencedFileData {
    PathKey file{};
    int index{};
    SyntheticImportKind synthetic{};
};

struct ReferenceFileLocation {
    SourceFile* file{};
    Node* node{};
    FileReference* ref{};
    Module::PackageId package_id{};
    bool is_synthetic{};
    Str text();
    Diagnostic* diagnostic_at(Message* message, Slice<Any> args);
};

struct AutomaticTypeDirectiveFileData {
    Str type_reference{};
    Module::PackageId package_id{};
};

struct LibResolution {
    Str library_name{};
    Module::ResolvedModule* resolution{};
    Slice<Module::DiagAndArgs> trace{};
};

struct LibFile {
    Str name{};
    RootedFilePath path{};
    PathKey path_key{};
};

struct RedirectsFile : HasFileName {
    int index{};
    RootedFilePath file_name_{};
    PathKey path{};
    PathKey target{};
    RootedFilePath file_name() { return file_name_; }
    PathKey path_key() { return path; }
};

struct JsxRuntimeImportSpecifier {
    Str module_reference{};
    Node* specifier{};
};

struct ProjectReferenceFileMapper {
    TsOptions::ParsedCommandLine* config{};
    HashMap<PathKey, TsOptions::ParsedCommandLine*> config_to_project_reference{};
    HashMap<PathKey, Slice<PathKey>> references_in_config_file{};
    HashMap<PathKey, TsOptions::SourceOutputAndProjectReference*> source_to_project_reference{};
    HashMap<PathKey, TsOptions::SourceOutputAndProjectReference*> output_dts_to_project_reference{};
    Collections::SyncMap<PathKey, TsOptions::SourceOutputAndProjectReference*> realpath_dts_to_source{};
    Vfs::FS* loading_from{};
    PathKey root_config_path();
    Tup2<RootedFilePath, PathKey> get_parse_file_redirect(HasFileName* file);
    TsOptions::SourceOutputAndProjectReference* get_project_reference_from_source(PathKey path);
    TsOptions::SourceOutputAndProjectReference* get_project_reference_from_output_dts(PathKey path);
    void resolve_symlink(HasFileName* file);
    CompilerOptions* get_compiler_options_for_file(HasFileName* file);
    TsOptions::ParsedCommandLine* get_redirect_parsed_command_line_for_resolution(HasFileName* file);
    Tup2<TsOptions::ParsedCommandLine*, RootedFilePath> get_redirect_for_resolution(HasFileName* file);
    bool range_resolved_project_reference(
        Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f);
    bool range_resolved_reference_worker(
        Slice<PathKey> references,
        Func<bool(PathKey, TsOptions::ParsedCommandLine*, TsOptions::ParsedCommandLine*, int)> f,
        TsOptions::ParsedCommandLine* parent, Collections::Set<PathKey>* seen_ref);
};

struct ParseTask : HasFileName {
    RootedFilePath normalized_file_path{};
    PathKey path{};
    SourceFile* file{};
    LibFile* lib_file{};
    ParseTask* redirected_parse_task{};
    Slice<ParseTask*> sub_tasks{};
    bool loaded{};
    bool is_for_automatic_type_directive{};
    bool failed_lookup{};
    FileIncludeReason* include_reason{};
    Module::PackageId* package_id{};
    bool increase_depth{};
    bool elide_on_depth{};
    ParseTaskData* data{};
    ParseTaskResult* parse_task_result{};
    RootedFilePath file_name() { return normalized_file_path; }
    PathKey path_key() { return path; }
    void load(FileLoader* loader);
    void add_sub_task(ResolvedRef ref, LibFile* lib_file = nullptr);
};

struct ParseTaskResult {
    SourceFileMetaData metadata{};
    Module::ModeAwareCache<Module::ResolvedModule*> resolutions_in_file{};
    Slice<Module::DiagAndArgs> resolutions_trace{};
    Module::ModeAwareCache<Module::ResolvedTypeReferenceDirective*> type_resolutions_in_file{};
    Slice<Module::DiagAndArgs> type_resolutions_trace{};
    Slice<ProcessingDiagnostic*> processing_diagnostics{};
    bool has_diagnostics{};
    Node* import_helpers_import_specifier{};
    JsxRuntimeImportSpecifier* jsx_runtime_import_specifier{};
};

struct ResolvedRef {
    RootedFilePath file_name{};
    PathKey path{};
    bool increase_depth{};
    bool elide_on_depth{};
    FileIncludeReason* include_reason{};
    Module::PackageId* package_id{};
};

struct FilesParser {
    WorkGroup* wg{};
    Collections::SyncMap<PathKey, ParseTaskData*> task_data_by_path{};
    int max_depth{};
    void parse(FileLoader* loader, Slice<ParseTask*> tasks);
    void start(FileLoader* loader, Slice<ParseTask*> tasks, int depth);
    void visit(FileLoader* loader, ParseTask* task, int depth);
    void visit_alone(FileLoader* loader, ParseTask* task, int depth);
    ProcessedFiles get_processed_files(FileLoader* loader);
};

struct ParseTaskData {
    ParseTask* task{};
    PathKey path_lower_case{};
    Sync_::Mutex mu{};
    bool busy{};
    Slice<Func<void()>> waiting{};
    int lowest_depth{};
    Atomic::Int32 settled_depth{Math::max_int32};
    Atomic::Bool has_package_id{};
    bool collected{};
    Slice<FileIncludeReason*> include_reasons{};
    Module::PackageId package_id{};
};

constexpr int checker_association_text_weight_divisor = 100;
constexpr int checker_association_source_file_weight_multiplier = 4;
constexpr int checker_association_balance_penalty_multiplier = 16;
constexpr int checker_association_prioritized_source_penalty = 12;
constexpr int file_include_kind_import = 0;
constexpr int file_include_kind_reference_file = 1;
constexpr int file_include_kind_type_reference_directive = 2;
constexpr int file_include_kind_lib_reference_directive = 3;
constexpr int file_include_kind_root_file = 4;
constexpr int file_include_kind_lib_file = 5;
constexpr int file_include_kind_automatic_type_directive_file = 6;
constexpr Str external_helpers_module_name_text = "tslib";
Slice<ProjectReferenceParseTask*> create_project_reference_parse_tasks(Slice<RootedFilePath> project_references);
bool should_prioritize_source_files(int total_weight, int declaration_weight, int checker_count);
Slice<Diagnostic*> get_additional_js_syntactic_diagnostics(SourceFile* file, CompilerOptions* options);
bool has_zero_or_one_asterisk_character(Str str);
bool module_resolution_supports_package_json_exports_and_imports(ModuleResolutionKind module_resolution);
bool is_comment_or_blank_line(Str text, int pos);
Slice<Diagnostic*> sort_and_deduplicate_diagnostics(Slice<Diagnostic*> diagnostics);
Slice<Diagnostic*> compact_and_merge_related_infos(Slice<Diagnostic*> diagnostics);
Tup2<ProcessedFiles, Module::DefaultResolver*> process_all_program_files(ProgramOptions opts, bool single_threaded);
ModuleKind get_default_resolution_mode_for_file(RootedFilePath file_name, SourceFileMetaData meta,
                                                CompilerOptions* options);
ModuleKind get_mode_for_usage_location(RootedFilePath file_name, SourceFileMetaData meta, Node* usage,
                                       CompilerOptions* options);
bool import_syntax_affects_module_resolution(CompilerOptions* options);
ModuleKind get_emit_syntax_for_usage_location_worker(RootedFilePath file_name, SourceFileMetaData meta, Node* usage,
                                                     CompilerOptions* options);
Module::PackageId* package_id_ref(Module::PackageId* id);

}
