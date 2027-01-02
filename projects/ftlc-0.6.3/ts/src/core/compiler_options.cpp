// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Core {
struct CompilerOptions {
#define O(T, name, key) T name{};
    COMPILER_OPTIONS(O)
#undef O
    ScriptTarget get_emit_script_target() {
        if (target != ScriptTargetNone) return target;
        return ScriptTargetLatestStandard;
    }

    ModuleKind get_emit_module_kind() {
        if (module != ModuleKindNone) return module;
        auto target = get_emit_script_target();
        if (target == ScriptTargetESNext) return ModuleKindESNext;
        if (target >= ScriptTargetES2022) return ModuleKindES2022;
        if (target >= ScriptTargetES2020) return ModuleKindES2020;
        if (target >= ScriptTargetES2015) return ModuleKindES2015;
        return ModuleKindCommonJS;
    }

    ModuleResolutionKind get_module_resolution_kind() {
        if (is_any<ModuleResolutionKindUnknown, ModuleResolutionKindClassic, ModuleResolutionKindNode10>(
                module_resolution)) {
            switch (get_emit_module_kind()) {
                case ModuleKindNode16: case ModuleKindNode18: case ModuleKindNode20: return ModuleResolutionKindNode16;
                case ModuleKindNodeNext: return ModuleResolutionKindNodeNext;
                default: return ModuleResolutionKindBundler;
            }
        }
        return module_resolution;
    }

    ModuleDetectionKind get_emit_module_detection_kind() {
        if (module_detection != ModuleDetectionKindNone) return module_detection;
        auto module_kind = get_emit_module_kind();
        if (ModuleKindNode16 <= module_kind && module_kind <= ModuleKindNodeNext) return ModuleDetectionKindForce;
        return ModuleDetectionKindAuto;
    }

    bool get_resolve_package_json_exports() { return resolve_package_json_exports != TSFalse; }

    bool get_resolve_package_json_imports() { return resolve_package_json_imports != TSFalse; }

    bool get_allow_importing_ts_extensions() {
        return allow_importing_ts_extensions == TSTrue || rewrite_relative_import_extensions == TSTrue;
    }

    bool allow_importing_ts_extensions_from(RootedFilePath file_name) {
        return get_allow_importing_ts_extensions() || file_name.is_declaration_file();
    }

    bool get_resolve_json_module() {
        if (resolve_json_module != TSUnknown) return resolve_json_module == TSTrue;
        switch (get_emit_module_kind()) {
            case ModuleKindNode20: case ModuleKindNodeNext: return true;
        }
        return get_module_resolution_kind() == ModuleResolutionKindBundler;
    }

    bool should_preserve_const_enums() { return preserve_const_enums == TSTrue || get_isolated_modules(); }

    bool get_allow_js() {
        if (allow_js != TSUnknown) return allow_js == TSTrue;
        return check_js == TSTrue;
    }

    bool get_jsx_transform_enabled() {
        auto jsx = this->jsx;
        return jsx == JsxEmitReact || jsx == JsxEmitReactJSX || jsx == JsxEmitReactJSXDev;
    }

    bool get_strict_option_value(Tristate value) {
        if (value != TSUnknown) return value == TSTrue;
        return strict != TSFalse;
    }

    Tup2<Slice<RootedDirectoryPath>, bool> get_effective_type_roots(RootedDirectoryPath current_directory) {
        if (this->type_roots != nullptr) return {this->type_roots, true};
        RootedDirectoryPath base_dir{};
        if (config_file_path != "") {
            base_dir = config_file_path.directory();
        } else {
            base_dir = current_directory;
            if (base_dir == "")
                panic(Str("cannot get effective type roots without a config file path or current directory"));
        }
        auto type_roots = make_slice<RootedDirectoryPath>(0, Strings::count(base_dir.as_string(), "/"));
        base_dir.for_each_ancestor_directory<Any>([&](RootedDirectoryPath dir) -> Tup2<Any, bool> {
            type_roots.push(dir.resolve_directory("node_modules/@types"));
            return {nullptr, false};
        });
        return {type_roots, false};
    }

    bool uses_wildcard_types() { return Slices::contains(types, "*"); }

    bool get_isolated_modules() { return isolated_modules == TSTrue || verbatim_module_syntax == TSTrue; }

    bool is_incremental() { return incremental == TSTrue || composite == TSTrue; }

    bool get_emit_standard_class_fields() {
        return use_define_for_class_fields != TSFalse && get_emit_script_target() >= ScriptTargetES2022;
    }

    bool get_use_define_for_class_fields() {
        if (use_define_for_class_fields == TSUnknown) return get_emit_script_target() >= ScriptTargetES2022;
        return use_define_for_class_fields == TSTrue;
    }

    bool get_emit_declarations() { return declaration == TSTrue || composite == TSTrue; }

    bool get_are_declaration_maps_enabled() { return declaration_map == TSTrue && get_emit_declarations(); }

    RootedDirectoryPath get_paths_base_path(RootedDirectoryPath current_directory) {
        if (Collections::OrderedMap<Str, Slice<Str>>::size(paths) == 0) return "";
        if (paths_base_path != "") return paths_base_path;
        return current_directory;
    }
};

bool module_kind_is_non_node_esm(ModuleKind module_kind) {
    return module_kind >= ModuleKindES2015 && module_kind <= ModuleKindESNext;
}

bool module_kind_supports_import_attributes(ModuleKind module_kind) {
    return ModuleKindNode18 <= module_kind && module_kind <= ModuleKindNodeNext || module_kind == ModuleKindPreserve
        || module_kind == ModuleKindESNext;
}

bool module_kind_supports_deferred_imports(ModuleKind module_kind) {
    return module_kind == ModuleKindESNext || module_kind == ModuleKindPreserve;
}

bool module_kind_supports_source_phase_imports(ModuleKind module_kind) {
    return module_kind == ModuleKindESNext || module_kind == ModuleKindNodeNext || module_kind == ModuleKindPreserve;
}

Str new_line_kind_get_new_line_character(NewLineKind new_line) {
    switch (new_line) {
        case NewLineKindCRLF: return "\r\n";
        default: return "\n";
    }
}

}
