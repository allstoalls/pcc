// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
static Collections::Set<Str>* const not_shown = Collections::new_set_from_items<Str>(
    slice_of<Str>("help", "watch", "locale", "quiet", "singleThreaded", "pprofDir", "checkers", "runExternalCode",
                  "all", "version", "init", "project", "showConfig", "listFilesOnly", "ignoreConfig",
                  "preserveWatchOutput", "pretty", "noErrorTruncation", "listFiles", "listEmittedFiles"));
struct ConfigSerializer {
    RootedDirectoryPath directory{};
    Any path(Str p) {
        auto [relative, ok] = relative_path_from_directory(directory, get_normalized_absolute_path(p, directory));
        return Any(ok ? ensure_path_is_non_module_name(relative.as_string()) : p);
    }
    Any key_of(JsonMap* names, Any value) {
        for (auto [name, v] : each(names))
            if (v == value) return Any(name);
        return nullptr;
    }
    template <class T> Slice<Any> list(Slice<T> values) {
        return Core::map<T, Any>(values, [](T s) -> Any { return Any(Str(s)); });
    }
    Any value(CommandLineOption*, Tristate v) { return v == TSUnknown ? Any() : Any(v == TSTrue); }
    Any value(CommandLineOption*, bool v) { return Any(v); }
    Any value(CommandLineOption*, int* v) { return v ? Any(*v) : Any(); }
    Any value(CommandLineOption* option, Str v) { return v == "" ? Any() : option->is_file_path ? path(v) : Any(v); }
    template <class T> Any value(CommandLineOption* option, Slice<T> values) {
        if (values == nullptr) return nullptr;
        if constexpr (std::is_same_v<T, PluginImport>)
            return Any(Core::map<T, Any>(values, [](T plugin) -> Any {
                auto fields = create<JsonMap>();
                fields->set("name", Any(plugin.name));
                return Any(fields);
            }));
        else {
            auto element = option->elements();
            return Any(Core::map<T, Any>(values, [&](T v) -> Any {
                if (element->is_file_path) return path(v);
                auto name = element->enum_map() ? key_of(element->enum_map(), Any(Str(v))) : Any();
                return name == nullptr ? Any(Str(v)) : name;
            }));
        }
    }
    Any value(CommandLineOption*, StringLists paths) {
        if (!paths) return nullptr;
        auto object = create<JsonMap>();
        for (auto [pattern, targets] : each(paths)) object->set(pattern, Any(list(targets)));
        return Any(object);
    }
    template <class Enum>
        requires std::is_enum_v<Enum>
    Any value(CommandLineOption* option, Enum v) {
        return int(v) ? key_of(option->enum_map(), Any(v)) : Any();
    }
    void add_implied(JsonMap* shown, CompilerOptions* options) {
        auto is_shown = [names = Slices::collect(JsonMap::keys(shown))](Str name) {
            return Slices::contains(names, name);
        };
        CompilerOptions defaults{};
        auto add = [&](Str name, std::initializer_list<Str> dependencies, auto get) {
            if (is_shown(name) || !std::any_of(dependencies.begin(), dependencies.end(), is_shown)) return;
            if (auto implied = get(options); implied != get(&defaults))
                if (auto json = value(command_line_compiler_options_map.get(name), implied); json != nullptr)
                    shown->set(name, json);
        };
        using O = Core::CompilerOptions;
        add("module", {"target"}, [](O* o) { return o->get_emit_module_kind(); });
        add("moduleResolution", {"module", "target"}, [](O* o) { return o->get_module_resolution_kind(); });
        add("moduleDetection", {"module", "target"}, [](O* o) { return o->get_emit_module_detection_kind(); });
        add("isolatedModules", {"verbatimModuleSyntax"}, [](O* o) { return o->get_isolated_modules(); });
        add("preserveConstEnums", {"isolatedModules", "verbatimModuleSyntax"},
            [](O* o) { return o->should_preserve_const_enums(); });
        add("declaration", {"composite"}, [](O* o) { return o->get_emit_declarations(); });
        add("declarationMap", {"declaration", "composite"}, [](O* o) { return o->get_are_declaration_maps_enabled(); });
        add("incremental", {"composite"}, [](O* o) { return o->is_incremental(); });
        add("useDefineForClassFields", {"target", "module"}, [](O* o) { return o->get_use_define_for_class_fields(); });
        add("resolvePackageJsonExports", {"moduleResolution", "module", "target"},
            [](O* o) { return o->get_resolve_package_json_exports(); });
        add("resolvePackageJsonImports", {"moduleResolution", "resolvePackageJsonExports", "module", "target"},
            [](O* o) { return o->get_resolve_package_json_imports(); });
        add("resolveJsonModule", {"moduleResolution", "module", "target"},
            [](O* o) { return o->get_resolve_json_module(); });
        add("allowJs", {"checkJs"}, [](O* o) { return o->get_allow_js(); });
        add("allowImportingTsExtensions", {"rewriteRelativeImportExtensions"},
            [](O* o) { return o->get_allow_importing_ts_extensions(); });
    }
    JsonMap* options_of(CompilerOptions* options) {
        auto shown = create<JsonMap>();
#define O(T, FIELD, NAME) \
    if (auto option = command_line_compiler_options_map.get(NAME); \
        option && !Collections::Set<Str>::has(not_shown, NAME)) \
        if (auto json = value(option, options->FIELD); json != nullptr) shown->set(option->name, json);
        COMPILER_OPTIONS(O)
#undef O
        return shown;
    }
    JsonMap* config(ParsedCommandLine* parsed) {
        auto options = parsed->compiler_options();
        auto shown = options_of(options);
        add_implied(shown, options);
        auto result = create<JsonMap>();
        result->set("compilerOptions", Any(shown));
        auto add = [&](Str name, Slice<Any> values) {
            if (len(values)) result->set(name, Any(values));
        };
        add("references", Core::map<ProjectReference*, Any>(parsed->project_references(), [](auto reference) -> Any {
                auto fields = create<JsonMap>();
                fields->set("path", Any(reference->original_path));
                if (reference->circular) fields->set("circular", Any(true));
                return Any(fields);
            }));
        add("files", Core::map<RootedFilePath, Any>(parsed->file_names(), [&](auto file) { return path(file); }));
        if (auto specs = parsed->config_file_specs) {
            auto include = specs->validated_include_specs;
            if (len(include) != 1 || include[0] != default_include_spec) add("include", list(include));
            add("exclude", list(specs->validated_exclude_specs));
        }
        if (auto [raw, ok] = as_ok<JsonMap*>(parsed->raw); ok && raw && as<bool>(raw->get_or_zero("compileOnSave")))
            result->set("compileOnSave", Any(true));
        return result;
    }
};

static void write_json(Any value, Str new_line, Strings::Builder& out) {
    auto members = [&](char open, char close, int count, auto write) {
        out.write_byte(u8(open));
        for (int i = 0; i < count; ++i) {
            out.write_string(i ? Str(",") + new_line : new_line);
            out.write_string("    ");
            write(i);
        }
        if (count) out.write_string(new_line);
        out.write_byte(u8(close));
    };
    auto inner = new_line + "    ";
    auto text = [&](Str s) { out.write_string("\"" + Printer::escape_string(s, '"') + "\""); };
    if (auto [object, ok] = as_ok<JsonMap*>(value); ok) {
        auto keys = Slices::collect(JsonMap::keys(object));
        members('{', '}', len(keys), [&](int i) {
            text(keys[i]);
            out.write_string(": ");
            write_json(object->get_or_zero(keys[i]), inner, out);
        });
    } else if (auto [list, ok] = as_ok<Slice<Any>>(value); ok) {
        members('[', ']', len(list), [&](int i) { write_json(list[i], inner, out); });
    } else if (auto [s, ok] = as_ok<Str>(value); ok) text(s);
    else if (auto [b, ok] = as_ok<bool>(value); ok) out.write_string(b ? Str("true") : Str("false"));
    else out.write_string(to_string(value));
}

Str show_config(ParsedCommandLine* parsed, RootedFilePath config_file_name) {
    Strings::Builder out;
    write_json(Any(ConfigSerializer{config_file_name.directory()}.config(parsed)), "\n", out);
    return out.string();
}

static constexpr Str initial_config_text = R"({
  // Visit https://aka.ms/tsconfig to read more about this file
  "compilerOptions": {
    // File Layout
    // "rootDir": "./src",
    // "outDir": "./dist",

    // Environment Settings
    // See also https://aka.ms/tsconfig/module
    "module": "nodenext",
    "target": "esnext",
    "types": [],
    // For nodejs:
    // "lib": ["esnext"],
    // "types": ["node"],
    // and npm install -D @types/node

    // Other Outputs
    "sourceMap": true,
    "declaration": true,
    "declarationMap": true,

    // Stricter Typechecking Options
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,

    // Style Options
    // "noImplicitReturns": true,
    // "noImplicitOverride": true,
    // "noUnusedLocals": true,
    // "noUnusedParameters": true,
    // "noFallthroughCasesInSwitch": true,
    // "noPropertyAccessFromIndexSignature": true,

    // Recommended Options
    "strict": true,
    "jsx": "react-jsx",
    "verbatimModuleSyntax": true,
    "isolatedModules": true,
    "noUncheckedSideEffectImports": true,
    "moduleDetection": "force",
    "skipLibCheck": true,
  }
}
)";

Str initial_config(ParsedCommandLine* parsed, RootedFilePath file) {
    auto lines = Strings::split(initial_config_text, "\n");
    auto shown = ConfigSerializer{file.directory()}.options_of(parsed->compiler_options());
    int end = len(lines) - 3;
    for (auto [name, value] : each(shown)) {
        auto start = "\"" + name + "\": ";
        auto is_place = [&](Str line) {
            return Strings::has_prefix(Strings::trim_prefix(Strings::trim_space(line), "// "), start);
        };
        int at = Slices::index_func(lines, is_place);
        if (at < 0) lines = Slices::insert(lines, at = end++, slice_of<Str>(""));
        Strings::Builder json;
        if (auto [list, ok] = as_ok<Slice<Any>>(value); ok) {
            for (auto [i, v] : enumerate(list)) json.write_string(i ? Str(", ") : Str("[")), write_json(v, "", json);
            json.write_string(len(list) ? Str("]") : Str("[]"));
        } else write_json(value, "\n    ", json);
        lines[at] = "    " + start + json.string() + ",";
    }
    return Strings::join(lines, "\n");
}

}
