// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
bool command_line_option_path_kind_is_rooted(CommandLineOptionPathKind k) {
    return is_any<CommandLineOptionPathKindFile, CommandLineOptionPathKindDirectory,
                  CommandLineOptionPathKindFileOrDirectory, CommandLineOptionPathKindResolvedPathPattern>(k);
}

Collections::Set<Str>* CommandLineOption::deprecated_keys() {
    if (kind != command_line_option_type_enum) return nullptr;
    return command_line_option_deprecated[name];
}

JsonMap* CommandLineOption::enum_map() {
    if (kind != command_line_option_type_enum) return nullptr;
    return command_line_option_enum_map[name];
}

CommandLineOption* CommandLineOption::elements() {
    if (kind != command_line_option_type_list && kind != command_line_option_type_list_or_element) return nullptr;
    return command_line_option_elements[name];
}

Str get_input_option_name(Str input) { return Strings::trim_prefix(Strings::trim_prefix(input, "-"), "-"); }

Str try_read_file(RootedFilePath file_name, Vfs::FS* fs, Slice<Diagnostic*>& errors) {
    auto [text, ok] = fs->read_file(file_name);
    if (ok) return text;
    errors.push(new_compiler_diagnostic(Cannot_read_file_0, Args(file_name.as_string())));
    return "";
}

Tup2<Slice<Any>, Slice<Diagnostic*>> parse_list_type_option(CommandLineOption* opt, Str value) {
    value = Strings::trim_space(value);
    Slice<Diagnostic*> errors{};
    if (value == "" || Strings::has_prefix(value, "-")) return {slice_of<Any>(), errors};
    auto values = Strings::split(value, ",");
    auto kind = opt->elements()->kind;
    if (kind == "string") {
        auto elements = map_filtered<Str, Any>(values, [&](Str v) -> Tup2<Any, bool> { return {Any(v), v != ""}; });
        return {elements, errors};
    }
    auto result = map_filtered<Str, Any>(values, [&](Str v) -> Tup2<Any, bool> {
        auto [val, err] = convert_json_option_of_enum_type(
            opt->elements(), Strings::trim_func(v, StringUtil::is_white_space_like), nullptr, nullptr);
        if (auto [s, ok] = as_ok<Str>(val); ok && len(err) == 0 && s != "") return {Any(s), true};
        errors.push_all(err);
        return {Any(Str("")), false};
    });
    return {result, errors};
}

Tup2<Any, Slice<Diagnostic*>> convert_json_option_of_enum_type(CommandLineOption* opt, Str value,
                                                               Node* value_expression, SourceFile* source_file) {
    if (value == "") return {nullptr, nullptr};
    auto key = Strings::to_lower(value);
    auto type_map = opt->enum_map();
    if (!type_map) return {nullptr, nullptr};
    auto [val, ok] = type_map->get(key);
    if (ok) return {val, nullptr};
    return {nullptr,
            slice_of<Diagnostic*>(create_diagnostic_for_invalid_enum_type(opt, source_file, value_expression))};
}

struct CommandLineParser {
    NameMap* options_map{};
    bool is_build = false;
    Vfs::FS* fs{};
    RootedDirectoryPath current_directory{};
    JsonMap* options{};
    Slice<Str> file_names{};
    Slice<Diagnostic*> errors{};
    Collections::Set<PathKey> response_file_stack{};
    void parse_strings(Slice<Str> args) {
        int i = 0;
        while (i < len(args)) {
            auto s = args[i];
            ++i;
            if (s == "") continue;
            switch (s[0]) {
                case '@': parse_response_file(s.from(1)); break;
                case '-': {
                    auto input_option_name = get_input_option_name(s);
                    if (auto opt = options_map->get_option_declaration_from_name(input_option_name, true))
                        i = parse_option_value(args, i, opt);
                    else errors.push(unknown_option_on_command_line(input_option_name, s, is_build));
                    break;
                }
                default: file_names.push(s); break;
            }
        }
    }

    void parse_response_file(Str file_name) {
        auto typed_file_name = current_directory;
        if (file_name != "") typed_file_name = to_rooted_file_path(file_name, current_directory);
        auto path = to_path_key(typed_file_name);
        if (!response_file_stack.add_if_absent(path)) return;
        Defer leave_file([&] { response_file_stack.delete_(path); });
        auto file_contents = try_read_file(typed_file_name, fs, errors);
        if (file_contents == "") return;
        Slice<Str> args{};
        auto text = to_runes(file_contents);
        auto text_length = len(text);
        int pos = 0;
        while (pos < text_length) {
            while (pos < text_length && text[pos] <= ' ') pos++;
            if (pos >= text_length) break;
            auto start = pos;
            if (text[pos] == '"') {
                ++pos;
                while (pos < text_length && text[pos] != '"') pos++;
                if (pos < text_length) {
                    args.push(Str(to_str(text.sub(start + 1, pos))));
                    ++pos;
                } else {
                    errors.push(
                        new_compiler_diagnostic(Unterminated_quoted_string_in_response_file_0, Args(file_name)));
                }
            } else {
                while (pos < text_length && text[pos] > ' ') pos++;
                args.push(Str(to_str(text.sub(start, pos))));
            }
        }
        parse_strings(args);
    }

    int parse_option_value(Slice<Str> args, int i, CommandLineOption* opt) {
        auto value = i < len(args) ? args[i] : Str();
        auto wrong = [&](Message* message, Slice<Any> args) { errors.push(new_compiler_diagnostic(message, args)); };
        if (i < len(args) && value == "null") {
            options->set(opt->name, nullptr);
            return i + 1;
        }
        if (opt->kind == "boolean") {
            bool is_value = value == "true" || value == "false";
            if (!opt->is_ts_config_only || value == "false") options->set(opt->name, Any(value != "false"));
            else
                wrong(Option_0_can_only_be_specified_in_tsconfig_json_file_or_set_to_false_or_null_on_command_line,
                      Args(opt->name));
            return is_value ? i + 1 : i;
        }
        if (opt->is_ts_config_only) {
            wrong(Option_0_can_only_be_specified_in_tsconfig_json_file_or_set_to_null_on_command_line, Args(opt->name));
            return len(value) != 0 && !Strings::has_prefix(value, "-") ? i + 1 : i;
        }
        if (i >= len(args)) {
            wrong(is_build ? Build_option_0_requires_a_value_of_type_1 : Compiler_option_0_expects_an_argument,
                  Args(opt->name, get_compiler_option_value_type_string(opt)));
            if (opt->kind == "list") options->set(opt->name, Any(slice_of<Any>()));
            else if (opt->kind == "enum") errors.push(create_diagnostic_for_invalid_enum_type(opt, nullptr, nullptr));
            return i;
        }
        if (opt->kind == "number") {
            auto [number, not_one] = Strconv::atoi(value);
            if (not_one)
                wrong(is_build ? Build_option_0_requires_a_value_of_type_1 : Compiler_option_0_expects_an_argument,
                      Args(opt->name, Str("number")));
            else if (number >= opt->min_value) options->set(opt->name, Any(number));
            else wrong(Option_0_requires_value_to_be_greater_than_1, Args(opt->name, Strconv::itoa(opt->min_value)));
        } else if (opt->kind == "string") {
            if (command_line_option_path_kind_is_rooted(opt->path_kind)
                && is_network_path_value(value, current_directory))
                wrong(Network_path_0_is_not_supported, Args(value));
            else options->set(opt->name, Any(value));
        } else if (opt->kind == "list") {
            auto [result, err] = parse_list_type_option(opt, value);
            options->set(opt->name, Any(result));
            errors.push_all(err);
            if (!len(result) && !len(err)) return i;
        } else {
            auto [result, err] = convert_json_option_of_enum_type(
                opt, Strings::trim_func(value, StringUtil::is_white_space_like), nullptr, nullptr);
            options->set(opt->name, result);
            errors.push_all(err);
        }
        return i + 1;
    }
};

ParsedCommandLine* parse_command_line(Slice<Str> command_line, Vfs::FS* fs, RootedDirectoryPath current_directory,
                                      bool is_build) {
    CommandLineParser parser{
        .is_build = is_build, .fs = fs, .current_directory = current_directory, .options = create<JsonMap>(),
        .file_names = slice_of<Str>()};
    parser.options_map = is_build ? build_name_map : get_name_map_from_list(options_declarations);
    parser.parse_strings(command_line);
    auto compiler_options = create<CompilerOptions>();
    for (auto [key, value] : each(parser.options))
        parse_compiler_options(key, convert_option_to_absolute_path(key, value, current_directory), compiler_options);
    auto result = new_parsed_command_line(
        compiler_options,
        Core::map<Str, RootedFilePath>(
            parser.file_names, [&](Str file_name) { return to_rooted_file_path(file_name, current_directory); }),
        nullptr, current_directory);
    result->root_file_names_for_diagnostics = parser.file_names;
    result->errors = parser.errors;
    result->raw = Any(parser.options);
    return result;
}

}
