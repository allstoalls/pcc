// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
using JsonMap = Collections::OrderedMap<Str, Any>;

struct CommandLineOptionKind : Str {
    using Str::Str;
    constexpr CommandLineOptionKind() = default;
    constexpr CommandLineOptionKind(Str s) : Str(s) {}
};

struct CommandLineOptionNameMap : HashMap<Str, CommandLineOption*> {
    using HashMap<Str, CommandLineOption*>::HashMap;
    constexpr CommandLineOptionNameMap() = default;
    constexpr CommandLineOptionNameMap(HashMap<Str, CommandLineOption*> s) : HashMap<Str, CommandLineOption*>(s) {}
    CommandLineOption* get(Str name);
    CommandLineOption* get_spelling_suggestion(Str name);
};

struct CommandLineOption {
    Str name{};
    Str short_name{};
    CommandLineOptionKind kind{};
    CommandLineOptionPathKind path_kind{};
    bool is_file_path{};
    bool is_ts_config_only{};
    bool is_command_line_only{};
    int min_value{};
    bool list_preserve_falsy_values{};
    CommandLineOptionNameMap element_options{};
    Collections::Set<Str>* deprecated_keys();
    JsonMap* enum_map();
    CommandLineOption* elements();
    bool disallow_null_or_undefined() { return name == "extends"; }
};

struct NameMap {
    Collections::OrderedMap<Str, CommandLineOption*>* options_names{};
    HashMap<Str, Str> short_option_names{};
    CommandLineOption* get(Str name) { return options_names->get_or_zero(Strings::to_lower(name)); }
    CommandLineOption* get_option_declaration_from_name(Str option_name, bool allow_short);
};

struct ParsedCommandLine : OutputPaths::OutputPathsHost {
    ParsedOptions* parsed_config{};
    TsConfigSourceFile* config_file{};
    Slice<Diagnostic*> errors{};
    Any raw{};
    ConfigFileSpecs* config_file_specs{};
    RootedDirectoryPath base_directory_{};
    Sync_::Once source_and_output_maps_once{};
    HashMap<PathKey, SourceOutputAndProjectReference*> source_to_project_reference{};
    HashMap<PathKey, SourceOutputAndProjectReference*> output_dts_to_project_reference{};
    RootedDirectoryPath common_source_directory_{};
    Sync_::Once common_source_directory_once{};
    Slice<RootedFilePath> resolved_project_reference_paths_{};
    Sync_::Once resolved_project_reference_paths_once{};
    int literal_file_names_len{};
    Slice<Str> root_file_names_for_diagnostics{};
    static RootedFilePath config_name(ParsedCommandLine*);
    void parse_input_output_names();
    RootedDirectoryPath common_source_directory();
    RootedDirectoryPath base_directory() { return base_directory_; }
    RootedFilePath get_build_info_file_name();
    static CompilerOptions* compiler_options(ParsedCommandLine*);
    Slice<RootedFilePath> file_names() { return parsed_config->file_names; }
    Str root_file_name_for_diagnostic(int index);
    Slice<ProjectReference*> project_references() { return parsed_config->project_references; }
    Slice<RootedFilePath> resolved_project_reference_paths();
    Slice<Diagnostic*> get_config_file_parsing_diagnostics();
    Str get_matched_file_spec(RootedFilePath file_name);
    Tup2<Str, bool> get_matched_include_spec(RootedFilePath file_name);
    CompilerOptions* compiler_options() { return compiler_options(this); }
    RootedFilePath config_name() { return config_name(this); }
};

struct SourceOutputAndProjectReference {
    RootedFilePath source{};
    PathKey source_path{};
    RootedFilePath output_dts{};
    PathKey output_dts_path{};
    ParsedCommandLine* resolved{};
};

struct ParsedOptions {
    CompilerOptions* compiler_options{};
    Slice<RootedFilePath> file_names{};
    Slice<ProjectReference*> project_references{};
};

struct ExtendsResult {
    ParsedCompilerOptions* options{};
    Slice<Any> include{};
    Slice<Any> exclude{};
    Slice<Any> files{};
    SourceFile* content_mapper_source_file{};
    Collections::Set<RootedFilePath> extended_source_files{};
};

struct ConfigFileSpecs {
    Slice<RootedFilePath> validated_file_names{};
    HashMap<PathKey, FileSpec> file_spec_by_path{};
    Slice<PathPattern> validated_include_specs{};
    Slice<PathPattern> validated_exclude_specs{};
    Slice<PathPattern> validated_include_specs_before_substitution{};
    bool is_default_include_spec{};
    PathPattern get_matched_include_spec(RootedFilePath file_name, RootedDirectoryPath current_directory);
    FileSpec get_matched_file_spec(PathKey file_path);
};

struct ExtendedConfigCacheEntry {
    TsConfigSourceFile* extended_result{};
    ParsedTsconfig* extended_config{};
    Slice<Diagnostic*> errors{};
};

struct ParsedTsconfig {
    Any raw{};
    ParsedCompilerOptions* options{};
    Slice<RootedFilePath> extended_config_paths{};
    SourceFile* content_mapper_source_file{};
};

struct ParsedCompilerOptions {
    CompilerOptions* compiler_options{};
    UnresolvedCompilerOptionPaths unresolved_paths{};
    void parse_option(Str key, Any value);
};

struct TsConfigSourceFile {
    Slice<RootedFilePath> extended_source_files{};
    SourceFile* source_file{};
};

struct JsonConversionNotifier {
    CommandLineOption* root_options{};
    Func<Tup2<Any, Slice<Diagnostic*>>(Str, Any, PropertyAssignment*, CommandLineOption*, CommandLineOption*)>
        on_property_set{};
};

constexpr CommandLineOptionKind command_line_option_type_string = "string";
constexpr CommandLineOptionKind command_line_option_type_number = "number";
constexpr CommandLineOptionKind command_line_option_type_boolean = "boolean";
constexpr CommandLineOptionKind command_line_option_type_object = "object";
constexpr CommandLineOptionKind command_line_option_type_list = "list";
constexpr CommandLineOptionKind command_line_option_type_list_or_element = "listOrElement";
constexpr CommandLineOptionKind command_line_option_type_enum = "enum";
constexpr Str config_dir_template = "${configDir}";
constexpr Str default_include_spec = "**/*";
Tup2<Any, Slice<Diagnostic*>> convert_json_option_of_enum_type(CommandLineOption* opt, Str value,
                                                               Node* value_expression, SourceFile* source_file);
Diagnostic* create_diagnostic_for_invalid_enum_type(CommandLineOption* opt, SourceFile* source_file, Node* node);
Str format_enum_type_keys(CommandLineOption* opt, Slice<Str> keys);
Diagnostic* create_diagnostic_for_node_in_source_file_or_compiler_diagnostic(SourceFile* source_file, Node* node,
                                                                             Message* message, Slice<Any> args);
Any convert_option_to_absolute_path(Str name, Any value, RootedDirectoryPath cwd);
Diagnostic* unknown_option_on_command_line(Str name, Str as_written, bool is_build);
NameMap* get_name_map_from_list(Slice<CommandLineOption*> opt_decls);
ParsedCommandLine* new_parsed_command_line(CompilerOptions* compiler_options, Slice<RootedFilePath> root_file_names,
                                           Slice<ProjectReference*> project_references,
                                           RootedDirectoryPath base_directory);
Tristate parse_tristate(Any value);
Slice<Str> parse_string_array(Any value);
Collections::OrderedMap<Str, Slice<Str>>* parse_string_map(Any value);
Str parse_string(Any value);
RootedFilePath parse_file_name(Any value);
RootedDirectoryPath parse_directory_name(Any value);
RootedPath parse_file_or_directory_name(Any value);
Slice<RootedDirectoryPath> parse_directory_names(Any value);
int* parse_number(Any value);
void parse_compiler_options(Str key, Any value, CompilerOptions* all_options);
template <class T> T float_or_int32_to_flag(Any value);
Tup2<Any, Slice<Diagnostic*>> convert_config_file_to_object(SourceFile* source_file,
                                                            JsonConversionNotifier* json_conversion_notifier);
bool starts_with_config_dir_template(Str value);
bool is_network_path_value(Str value, RootedDirectoryPath base_path);
Tup2<Any, Slice<Diagnostic*>> convert_json_option(CommandLineOption* opt, Any value, RootedDirectoryPath base_path,
                                                  PropertyAssignment* property_assignment, Node* value_expression,
                                                  SourceFile* source_file);
Tup2<Slice<RootedFilePath>, Slice<Diagnostic*>> get_extends_config_path_or_array(
    Any value, Vfs::FS* fs, RootedDirectoryPath base_path, RootedFilePath config_file_name,
    PropertyAssignment* property_assignment, Node* value_expression, SourceFile* source_file);
Tup2<RootedFilePath, Slice<Diagnostic*>> get_extends_config_path(Str extended_config, Vfs::FS* fs,
                                                                 RootedDirectoryPath base_path, Node* value_expression,
                                                                 SourceFile* source_file);
CommandLineOptionNameMap command_line_options_to_map(Slice<CommandLineOption*> compiler_options);
Tup2<Any, Slice<Diagnostic*>> convert_to_json(SourceFile* source_file, Node* root_expression,
                                              JsonConversionNotifier* json_conversion_notifier);
Tup2<Any, Slice<Diagnostic*>> convert_property_value_to_json(SourceFile* source_file, Node* value_expression,
                                                             CommandLineOption* option,
                                                             JsonConversionNotifier* json_conversion_notifier);
ExtendedConfigCacheEntry* parse_extended_config(RootedFilePath file_name, PathKey path, Slice<PathKey> resolution_stack,
                                                Vfs::FS* fs, ExtendedConfigCache* extended_config_cache);
Tup2<ParsedTsconfig*, Slice<Diagnostic*>> parse_config(TsConfigSourceFile* source_file, Vfs::FS* fs,
                                                       RootedDirectoryPath base_path, RootedFilePath config_file_name,
                                                       Slice<PathKey> resolution_stack,
                                                       ExtendedConfigCache* extended_config_cache);
bool is_string_value(Any value);
Diagnostic* create_diagnostic_for_spec(SourceFile* json_source_file, Str spec_key, Message* message, Str spec);
Tup2<Slice<PathPattern>, Slice<Diagnostic*>> validate_specs(Slice<Any> specs, bool disallow_trailing_recursion,
                                                            RootedDirectoryPath base_path, SourceFile* json_source_file,
                                                            Str spec_key);
Message* spec_to_diagnostic(Str spec, bool disallow_trailing_recursion, RootedDirectoryPath base_path);
bool invalid_trailing_recursion(Str spec);
bool invalid_dot_dot_after_recursive_wildcard(Str s);
StringLiteral* get_ts_config_prop_array_element_value(SourceFile* ts_config_source_file, Str prop_key,
                                                      Str element_value);
template <class T, class F2>
T* for_each_ts_config_prop_array(SourceFile* ts_config_source_file, Str prop_key, const F2& callback);
Diagnostic* create_diagnostic_at_project_reference_property(TsConfigSourceFile* source_file, int index,
                                                            Str property_name, Message* message, Slice<Any> args);
Func<Node*(PropertyAssignment*)> get_callback_for_finding_property_assignment_by_value(Str value);
template <class T, class F2>
T* for_each_property_assignment(ObjectLiteralExpression* object_literal, Str key, const F2& callback, Slice<Str> key2);
ObjectLiteralExpression* get_ts_config_object_literal_expression(SourceFile* ts_config_source_file);
Str get_substituted_path_with_config_dir_template(Str value, RootedDirectoryPath base_path);
template <class T>
Slice<T> get_substituted_string_array_with_config_dir_template(Slice<T> list, RootedDirectoryPath base_path);
Tup2<Slice<RootedFilePath>, int> get_file_names_from_config_specs(ConfigFileSpecs specs, RootedDirectoryPath base_path,
                                                                  CompilerOptions* options, Vfs::FS* host);
Slice<Slice<Str>> get_supported_extensions(CompilerOptions* compiler_options);
Slice<Slice<Str>> get_supported_extensions_with_json_if_resolve_json_module(CompilerOptions* compiler_options,
                                                                            Slice<Slice<Str>> supported_extensions);

}
