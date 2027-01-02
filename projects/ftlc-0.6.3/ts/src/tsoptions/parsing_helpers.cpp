// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
Tristate parse_tristate(Any value) {
    if (value == nullptr) return TSUnknown;
    if (auto [v, ok] = as_ok<Tristate>(value); ok) return v;
    if (value == Any(true)) return TSTrue;
    else return TSFalse;
}

Slice<Str> parse_string_array(Any value) {
    if (auto [arr, ok] = as_ok<Slice<Str>>(value); ok) return arr;
    if (auto [arr, ok] = as_ok<Slice<Any>>(value); ok) {
        if (arr == nullptr) return nullptr;
        auto result = make_slice<Str>(0, len(arr));
        for (auto v : arr)
            if (auto [str, ok] = as_ok<Str>(v); ok) result.push(str);
        return result;
    }
    return nullptr;
}

Collections::OrderedMap<Str, Slice<Str>>* parse_string_map(Any value) {
    if (auto [m, ok] = as_ok<Collections::OrderedMap<Str, Slice<Str>>*>(value); ok) return m;
    if (auto [m, ok] = as_ok<JsonMap*>(value); ok) {
        auto result = create<Collections::OrderedMap<Str, Slice<Str>>>();
        for (auto [k, v] : each(m)) result->set(k, parse_string_array(v));
        return result;
    }
    return nullptr;
}

Str parse_string(Any value) {
    if (auto [str, ok] = as_ok<Str>(value); ok) return str;
    return "";
}

RootedFilePath parse_file_name(Any value) {
    auto path = parse_string(value);
    if (path == "") return "";
    return rooted_file_path_from_normalized(path);
}

RootedDirectoryPath parse_directory_name(Any value) {
    auto path = parse_string(value);
    if (path == "") return "";
    return rooted_directory_path_from_normalized(path);
}

RootedPath parse_file_or_directory_name(Any value) {
    auto path = parse_string(value);
    if (path == "") return "";
    return rooted_path_from_normalized(path);
}

Slice<RootedDirectoryPath> parse_directory_names(Any value) {
    return Core::map<Str, RootedDirectoryPath>(parse_string_array(value), [&](Str path) -> RootedDirectoryPath {
        if (path == "") return "";
        return rooted_directory_path_from_normalized(path);
    });
}

int* parse_number(Any value) {
    if (auto [num, ok] = as_ok<int>(value); ok) return alloc<int>(num);
    if (auto [num, ok] = as_ok<double>(value); ok) return alloc<int>(int(num));
    return nullptr;
}

bool compiler_option_contains_config_dir_template(Str key, Any value) {
    auto option = command_line_compiler_options_map.get(key);
    if (!option) return false;
    auto path_kind = option->path_kind;
    if (option->kind == command_line_option_type_list) {
        auto element = option->elements();
        if (!element) return false;
        path_kind = element->path_kind;
    }
    if (!TsOptions::command_line_option_path_kind_is_rooted(path_kind)) return false;
    if (option->kind == command_line_option_type_list)
        return Core::some(parse_string_array(value), starts_with_config_dir_template);
    auto [path, ok] = as_ok<Str>(value);
    return ok && starts_with_config_dir_template(path);
}

template <class T> T float_or_int32_to_flag(Any value) {
    if (auto [v, ok] = as_ok<T>(value); ok) return v;
    return T(int(as<double>(value)));
}

ParsedCompilerOptions* merge_parsed_compiler_options(ParsedCompilerOptions* target_options,
                                                     ParsedCompilerOptions* source_options, Any raw_source) {
    if (!source_options) return target_options;
    if (!target_options)
        target_options = create(ParsedCompilerOptions{.compiler_options = create<CompilerOptions>(),
                                                      .unresolved_paths = make_map<Str, Any>()});
    Collections::Set<Str> explicit_null_fields{};
    if (auto raw = as<JsonMap*>(raw_source))
        for (auto [key, value] : each(as<JsonMap*>(raw->get_or_zero("compilerOptions")))) {
            if (value == nullptr) explicit_null_fields.add(key);
            target_options->unresolved_paths.del(key);
        }
    if (source_options->compiler_options)
        merge_compiler_option_fields(target_options->compiler_options, source_options->compiler_options,
                                     explicit_null_fields);
    Maps::copy(target_options->unresolved_paths, source_options->unresolved_paths);
    return target_options;
}

Any convert_option_to_absolute_path(Str name, Any value, RootedDirectoryPath cwd) {
    auto absolute = [&](Any path) -> Any {
        auto [text, ok] = as_ok<Str>(path);
        return ok ? Any(get_normalized_absolute_path(text, cwd)) : path;
    };
    auto option = command_line_compiler_options_map.get(name);
    if (!option) return value;
    if (option->kind != "list") return option->is_file_path ? absolute(value) : value;
    auto [list, ok] = as_ok<Slice<Any>>(value);
    return ok && option->elements()->is_file_path ? Any(Core::map<Any, Any>(list, absolute)) : value;
}

}
