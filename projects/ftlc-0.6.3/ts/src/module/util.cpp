// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Module {
RootedFilePath get_redirect_config_name(TsOptions::ParsedCommandLine* redirect) {
    if (redirect == nullptr) return "";
    return redirect->config_name();
}

Str PackageId::package_name() {
    if (sub_module_name != "") return name + "/" + sub_module_name;
    return name;
}

Str extensions_string(Extensions e) {
    auto result = make_slice<Str>(0, Bits::ones_count(u32(e)));
    if (e & ExtensionsTypeScript) result.push("TypeScript");
    if (e & ExtensionsJavaScript) result.push("JavaScript");
    if (e & ExtensionsDeclaration) result.push("Declaration");
    if (e & ExtensionsJson) result.push("JSON");
    return Strings::join(result, ", ");
}

bool is_applicable_versioned_types_key(Str key) {
    if (!Strings::has_prefix(key, "types@")) return false;
    auto [range_, ok] = Semver::try_parse_version_range(key.from(6));
    if (!ok) return false;
    return range_.has(Semver::type_script_version);
}

RootedDirectoryPath node_module_package_root_for_file(RootedFilePath resolved) {
    return parse_node_module_package_root(resolved.as_string(), false);
}

RootedDirectoryPath parse_node_module_package_root(Str path, bool is_directory) {
    auto idx = Strings::last_index(path, "/node_modules/");
    if (idx == -1) return "";
    auto index_after_node_modules = idx + 14;
    auto index_after_package_name =
        move_to_next_directory_separator_if_available(path, index_after_node_modules, is_directory);
    if (path[index_after_node_modules] == '@')
        index_after_package_name =
            move_to_next_directory_separator_if_available(path, index_after_package_name, is_directory);
    return rooted_directory_path_from_absolute(path.to(index_after_package_name));
}

Tup2<Str, Str> parse_package_name(Str module_name) {
    auto idx = Strings::index(module_name, "/");
    if (len(module_name) > 0 && module_name[0] == '@') {
        auto offset = idx + 1;
        idx = Strings::index(module_name.from(offset), "/");
        if (idx != -1) idx += offset;
    }
    if (idx == -1) return {module_name, ""};
    return {module_name.to(idx), module_name.from(idx + 1)};
}

Str mangle_scoped_package_name(Str package_name) {
    if (len(package_name) > 0 && package_name[0] == '@') {
        auto idx = Strings::index(package_name, "/");
        if (idx == -1) return package_name;
        return package_name.sub(1, idx) + "__" + package_name.from(idx + 1);
    }
    return package_name;
}

Str unmangle_scoped_package_name(Str package_name) {
    auto [before, after, ok] = Strings::cut(package_name, "__");
    if (ok) return Str("@") + before + "/" + after;
    return package_name;
}

Str get_types_package_name(Str package_name) { return Str("@types/") + mangle_scoped_package_name(package_name); }

Str get_package_name_from_types_package_name(Str mangled_name) {
    auto without_at_type_prefix = Strings::trim_prefix(mangled_name, "@types/");
    if (without_at_type_prefix != mangled_name) return unmangle_scoped_package_name(without_at_type_prefix);
    return mangled_name;
}

int compare_pattern_keys(Str a, Str b) {
    auto a_pattern_index = Strings::index(a, "*");
    auto b_pattern_index = Strings::index(b, "*");
    auto base_len_a = len(a);
    if (a_pattern_index != -1) base_len_a = a_pattern_index + 1;
    auto base_len_b = len(b);
    if (b_pattern_index != -1) base_len_b = b_pattern_index + 1;
    if (base_len_a > base_len_b) return -1;
    if (base_len_b > base_len_a || a_pattern_index == -1) return 1;
    if (b_pattern_index == -1) return -1;
    if (len(a) > len(b)) return -1;
    if (len(b) > len(a)) return 1;
    return 0;
}

Message* get_resolution_diagnostic(CompilerOptions* options, ResolvedModule* resolved_module, SourceFile* file) {
    auto need_jsx = [&]() -> Message* {
        if (options->jsx != JsxEmitNone) return nullptr;
        return Module_0_was_resolved_to_1_but_jsx_is_not_set;
    };
    auto need_allow_js = [&]() -> Message* {
        if (options->get_allow_js() || tristate_default_if_unknown(options->no_implicit_any, options->strict) != TSTrue)
            return nullptr;
        return Could_not_find_a_declaration_file_for_module_0_1_implicitly_has_an_any_type;
    };
    auto need_resolve_json_module = [&]() -> Message* {
        if (options->get_resolve_json_module()) return nullptr;
        return Module_0_was_resolved_to_1_but_resolveJsonModule_is_not_used;
    };
    auto need_allow_arbitrary_extensions = [&]() -> Message* {
        if (file->is_declaration_file || options->allow_arbitrary_extensions == TSTrue) return nullptr;
        return Module_0_was_resolved_to_1_but_allowArbitraryExtensions_is_not_set;
    };
    auto extension = resolved_module->extension;
    if (extension == TsPath::extension_ts || extension == TsPath::extension_dts || extension == TsPath::extension_mts
        || extension == TsPath::extension_dmts || extension == TsPath::extension_cts
        || extension == TsPath::extension_dcts) {
        return nullptr;
    } else if (extension == TsPath::extension_tsx) {
        return need_jsx();
    } else if (extension == TsPath::extension_jsx) {
        if (auto message = need_jsx(); message) return message;
        return need_allow_js();
    } else if (extension == TsPath::extension_js || extension == TsPath::extension_mjs
               || extension == TsPath::extension_cjs) {
        return need_allow_js();
    } else if (extension == TsPath::extension_json) {
        return need_resolve_json_module();
    } else {
        return need_allow_arbitrary_extensions();
    }
}

Str try_get_js_extension_for_file(Str file_name, CompilerOptions* options) {
    auto ext = try_get_extension_from_path(file_name);
    if (ext == TsPath::extension_ts || ext == TsPath::extension_dts) {
        return TsPath::extension_js;
    } else if (ext == TsPath::extension_tsx) {
        if (options->jsx == JsxEmitPreserve) return TsPath::extension_jsx;
        return TsPath::extension_js;
    } else if (ext == TsPath::extension_js || ext == TsPath::extension_jsx || ext == TsPath::extension_json) {
        return ext;
    } else if (ext == TsPath::extension_dmts || ext == TsPath::extension_mts || ext == TsPath::extension_mjs) {
        return TsPath::extension_mjs;
    } else if (ext == TsPath::extension_dcts || ext == TsPath::extension_cts || ext == TsPath::extension_cjs) {
        return TsPath::extension_cjs;
    } else {
        return "";
    }
}

Str try_get_js_extension_for_file_name(RootedFilePath file_name, CompilerOptions* options) {
    return try_get_js_extension_for_file(file_name.as_string(), options);
}

}
