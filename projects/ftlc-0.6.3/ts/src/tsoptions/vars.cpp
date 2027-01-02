// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsOptions {
enum OptionFlag { CommandLineOnly, ConfigOnly, KeepFalsy, AtLeastOne };
constexpr auto IsFile = CommandLineOptionPathKindFile, IsDirectory = CommandLineOptionPathKindDirectory,
               IsFileOrDirectory = CommandLineOptionPathKindFileOrDirectory,
               IsFileSpec = CommandLineOptionPathKindFileSpec, IsSourceMap = CommandLineOptionPathKindSourceMapLocation,
               IsPathPattern = CommandLineOptionPathKindPathPattern, IsConfig = CommandLineOptionPathKindConfigLocator;

struct Option : CommandLineOption {
    template <usize n> Option(const char (&name)[n]) : Option(Str(name), "boolean") {}
    template <class... More> Option(Str text, CommandLineOptionKind of_kind, More... more) {
        int end = Strings::index(text, " -");
        name = end < 0 ? text : text.to(end), short_name = end < 0 ? Str() : text.from(end + 2), kind = of_kind;
        (set(more), ...);
    }
    void set(CommandLineOptionPathKind of) {
        path_kind = of, is_file_path = of == IsFile || of == IsDirectory || of == IsFileOrDirectory;
    }
    void set(CommandLineOptionNameMap elements) { element_options = elements; }
    void set(OptionFlag flag) {
        if (flag == CommandLineOnly) is_command_line_only = true;
        if (flag == ConfigOnly) is_ts_config_only = true;
        if (flag == KeepFalsy) list_preserve_falsy_values = true;
        if (flag == AtLeastOne) min_value = 1;
    }
};

CommandLineOption* option(const Option& row) { return create(CommandLineOption(row)); }
template <class... More> CommandLineOption* option(Str name, CommandLineOptionKind kind, More... more) {
    return option(Option(name, kind, more...));
}

Slice<CommandLineOption*> options(std::initializer_list<Option> list) {
    Slice<CommandLineOption*> result{};
    for (auto& row : list) result.push(option(row));
    return result;
}

HashMap<Str, CommandLineOption*> elements_of(std::initializer_list<Tup2<Str, Option>> list) {
    HashMap<Str, CommandLineOption*> result = make_map<Str, CommandLineOption*>(int(list.size()));
    for (auto& [name, row] : list) result.set(name, option(row));
    return result;
}

JsonMap* values(std::initializer_list<Tup2<Str, Any>> list) {
    auto result = create<JsonMap>();
    for (auto& [name, value] : list) result->set(name, value);
    return result;
}

Collections::Set<Str>* names(std::initializer_list<Str> list) {
    auto result = create<Collections::Set<Str>>();
    for (auto name : list) result->add(name);
    return result;
}

struct Lib {
    Str name{};
    Str file{};
    template <usize n> Lib(const char (&name)[n]) : name(name), file(name) {}
    Lib(Str name, Str file) : name(name), file(file) {}
};

JsonMap* lib_map_of(std::initializer_list<Lib> list) {
    auto result = create<JsonMap>();
    for (auto& lib : list) result->set(lib.name, Any(Str("lib.") + lib.file + ".d.ts"));
    return result;
}

Slice<CommandLineOption*> common_options_with_build = options({
    {"help -h", "boolean", CommandLineOnly}, {"help -?", "boolean", CommandLineOnly},
    {"watch -w", "boolean", CommandLineOnly}, "preserveWatchOutput", "listFiles", "explainFiles", "listEmittedFiles",
    "pretty", "traceResolution", "diagnostics", "extendedDiagnostics", {"generateCpuProfile", "string", IsFile},
    {"generateTrace", "string", IsDirectory}, "incremental -i", "declaration -d", "declarationMap",
    "emitDeclarationOnly", "sourceMap", "inlineSourceMap", "noCheck", "deduplicatePackages", "noEmit",
    "assumeChangesOnlyAffectDirectDependencies", {"locale", "string", CommandLineOnly}, "quiet -q", "singleThreaded",
    {"pprofDir", "string", IsDirectory}, {"checkers", "number", AtLeastOne},
    {"runExternalCode", "boolean", CommandLineOnly},
});
Slice<CommandLineOption*> options_for_compiler = options({
    "all", "version -v", "init",
    {"project -p", "string", IsFileOrDirectory}, {"showConfig", "boolean", CommandLineOnly},
    {"listFilesOnly", "boolean", CommandLineOnly}, {"ignoreConfig", "boolean", CommandLineOnly}, {"target -t", "enum"},
    {"module -m", "enum"}, {"lib", "list"}, "allowJs", "checkJs",
    {"jsx", "enum"}, {"outFile", "string", IsFile}, {"outDir", "string", IsDirectory},
    {"rootDir", "string", IsDirectory}, {"composite", "boolean", ConfigOnly}, {"tsBuildInfoFile", "string", IsFile},
    "removeComments", "importHelpers", "downlevelIteration", "isolatedModules", "verbatimModuleSyntax",
    "isolatedDeclarations", "erasableSyntaxOnly", "libReplacement", "strict", "noImplicitAny", "strictNullChecks",
    "strictFunctionTypes", "strictBindCallApply", "strictPropertyInitialization", "strictBuiltinIteratorReturn",
    "noImplicitThis", "useUnknownInCatchVariables", "alwaysStrict", "stableTypeOrdering", "noUnusedLocals",
    "noUnusedParameters", "exactOptionalPropertyTypes", "noImplicitReturns", "noFallthroughCasesInSwitch",
    "noUncheckedIndexedAccess", "noImplicitOverride", "noPropertyAccessFromIndexSignature",
    {"moduleResolution", "enum"}, {"baseUrl", "string", IsDirectory}, {"paths", "object", ConfigOnly},
    {"rootDirs", "list", ConfigOnly}, {"typeRoots", "list"}, {"types", "list"}, "allowSyntheticDefaultImports",
    "esModuleInterop", "preserveSymlinks", "allowUmdGlobalAccess", {"moduleSuffixes", "list", KeepFalsy},
    "allowImportingTsExtensions", "rewriteRelativeImportExtensions", "disableDynamicImportExtensionRewriting",
    "resolvePackageJsonExports", "resolvePackageJsonImports", {"customConditions", "list"},
    "noUncheckedSideEffectImports", {"sourceRoot", "string", IsSourceMap}, {"mapRoot", "string", IsSourceMap},
    "inlineSources", "experimentalDecorators", "emitDecoratorMetadata", {"jsxFactory", "string"},
    {"jsxFragmentFactory", "string"}, {"jsxImportSource", "string"}, "resolveJsonModule", "allowArbitraryExtensions",
    {"reactNamespace", "string"}, "skipDefaultLibCheck", "emitBOM", {"newLine", "enum"}, "noErrorTruncation", "noLib",
    "noResolve", "stripInternal", "disableSizeLimit",
    {"disableSourceOfProjectReferenceRedirect", "boolean", ConfigOnly},
    {"disableSolutionSearching", "boolean", ConfigOnly}, {"disableReferencedProjectLoad", "boolean", ConfigOnly},
    "noEmitHelpers", "noEmitOnError", "preserveConstEnums", {"declarationDir", "string", IsDirectory}, "skipLibCheck",
    "allowUnusedLabels", "allowUnreachableCode", "forceConsistentCasingInFileNames", {"maxNodeModuleJsDepth", "number"},
    "useDefineForClassFields", {"plugins", "list", ConfigOnly}, {"moduleDetection", "enum"},
    {"ignoreDeprecations", "string"},
});
Slice<CommandLineOption*> options_declarations =
    Slices::concat(slice_of<Slice<CommandLineOption*>>(common_options_with_build, options_for_compiler));
Slice<CommandLineOption*> type_acquisition_decls = options({
    "enable", {"include", "list"}, {"exclude", "list"}, "disableFilenameBasedTypeAcquisition",
});
HashMap<Str, CommandLineOption*> command_line_option_elements = elements_of({
    {"lib", {"lib", "enum"}}, {"rootDirs", {"rootDirs", "string", IsDirectory}},
    {"typeRoots", {"typeRoots", "string", IsDirectory}}, {"types", {"types", "string"}},
    {"moduleSuffixes", {"moduleSuffixes", "string"}}, {"customConditions", {"condition", "string"}},
    {"plugins", {"plugin", "object"}}, {"references", {"references", "object"}},
    {"contentMappers", {"contentMappers", "object"}}, {"files", {"files", "string", IsFileSpec}},
    {"include", {"include", "string", IsPathPattern}}, {"exclude", {"exclude", "string", IsPathPattern}},
    {"extends", {"extends", "string", IsConfig}}, {"libFiles", {"libFiles", "string"}},
});
CommandLineOption tsc_build_option = Option("build -b");
Slice<CommandLineOption*> options_for_build =
    Slices::concat(slice_of<Slice<CommandLineOption*>>(slice_of<CommandLineOption*>(&tsc_build_option),
                                                       options({
                                                           "verbose -v", "dry -d", "force -f", "clean",
                                                           {"builders", "number", AtLeastOne}, "stopBuildOnErrors",
                                                       })));
Slice<CommandLineOption*> build_opts =
    Slices::concat(slice_of<Slice<CommandLineOption*>>(common_options_with_build, options_for_build));
CommandLineOption* type_acquisition_declaration =
    option("typeAcquisition", "object", command_line_options_to_map(type_acquisition_decls));
CommandLineOption* extends_option_declaration =
    option("extends", "listOrElement", command_line_options_to_map(options({{"extends", "string", IsConfig}})));
CommandLineOption* compile_on_save_command_line_option = option("compileOnSave");
JsonMap* lib_map = lib_map_of({
    "es5", {"es6", "es2015"}, "es2015", {"es7", "es2016"}, "es2016", "es2017", "es2018", "es2019", "es2020", "es2021",
    "es2022", "es2023", "es2024", "es2025", "es2026", "esnext", "dom", "dom.iterable", "dom.asynciterable", "webworker",
    "webworker.importscripts", "webworker.iterable", "webworker.asynciterable", "scripthost", "es2015.core",
    "es2015.collection", "es2015.generator", "es2015.iterable", "es2015.promise", "es2015.proxy", "es2015.reflect",
    "es2015.symbol", "es2015.symbol.wellknown", "es2016.array.include", "es2016.intl", "es2017.arraybuffer",
    "es2017.date", "es2017.object", "es2017.sharedmemory", "es2017.string", "es2017.intl", "es2017.typedarrays",
    "es2018.asyncgenerator", "es2018.asynciterable", "es2018.intl", "es2018.promise", "es2018.regexp", "es2019.array",
    "es2019.object", "es2019.string", "es2019.symbol", "es2019.intl", "es2020.bigint", "es2020.date", "es2020.promise",
    "es2020.sharedmemory", "es2020.string", "es2020.symbol.wellknown", "es2020.intl", "es2020.number", "es2021.promise",
    "es2021.string", "es2021.weakref", "es2021.intl", "es2022.array", "es2022.error", "es2022.intl", "es2022.object",
    "es2022.string", "es2022.regexp", "es2023.array", "es2023.collection", "es2023.intl", "es2024.arraybuffer",
    "es2024.collection", "es2024.object", "es2024.promise", "es2024.regexp", "es2024.sharedmemory", "es2024.string",
    "es2025.collection", "es2025.float16", "es2025.intl", "es2025.iterator", "es2025.promise", "es2025.regexp",
    "es2026.array", "es2026.collection", "es2026.error", "es2026.iterator", "es2026.json", "es2026.math",
    "es2026.typedarrays", {"esnext.asynciterable", "es2018.asynciterable"}, {"esnext.symbol", "es2019.symbol"},
    {"esnext.bigint", "es2020.bigint"}, {"esnext.weakref", "es2021.weakref"},
    {"esnext.object", "es2024.object"}, {"esnext.regexp", "es2024.regexp"},
    {"esnext.string", "es2024.string"}, {"esnext.float16", "es2025.float16"},
    {"esnext.array", "es2026.array"}, {"esnext.collection", "es2026.collection"},
    {"esnext.error", "es2026.error"}, {"esnext.typedarrays", "es2026.typedarrays"}, "esnext.iterator", "esnext.promise",
    "esnext.date", "esnext.decorators", "esnext.disposable", "esnext.intl", "esnext.modulesource",
    "esnext.sharedmemory", "esnext.temporal", "decorators", "decorators.legacy"});
JsonMap* module_resolution_option_map = values({
    {"node16", ModuleResolutionKindNode16}, {"nodenext", ModuleResolutionKindNodeNext},
    {"bundler", ModuleResolutionKindBundler}, {"classic", ModuleResolutionKindClassic},
    {"node", ModuleResolutionKindNode10}, {"node10", ModuleResolutionKindNode10}});
JsonMap* module_option_map = values({
    {"commonjs", ModuleKindCommonJS}, {"amd", ModuleKindAMD}, {"system", ModuleKindSystem}, {"umd", ModuleKindUMD},
    {"es6", ModuleKindES2015}, {"es2015", ModuleKindES2015}, {"es2020", ModuleKindES2020}, {"es2022", ModuleKindES2022},
    {"esnext", ModuleKindESNext}, {"node16", ModuleKindNode16},
    {"node18", ModuleKindNode18}, {"node20", ModuleKindNode20}, {"nodenext", ModuleKindNodeNext},
    {"preserve", ModuleKindPreserve}});
JsonMap* target_option_map = values({
    {"es5", ScriptTargetES5}, {"es6", ScriptTargetES2015}, {"es2015", ScriptTargetES2015},
    {"es2016", ScriptTargetES2016}, {"es2017", ScriptTargetES2017},
    {"es2018", ScriptTargetES2018}, {"es2019", ScriptTargetES2019},
    {"es2020", ScriptTargetES2020}, {"es2021", ScriptTargetES2021},
    {"es2022", ScriptTargetES2022}, {"es2023", ScriptTargetES2023},
    {"es2024", ScriptTargetES2024}, {"es2025", ScriptTargetES2025}, {"es2026", ScriptTargetES2026},
    {"esnext", ScriptTargetESNext}});
JsonMap* module_detection_option_map = values(
    {{"auto", ModuleDetectionKindAuto}, {"legacy", ModuleDetectionKindLegacy}, {"force", ModuleDetectionKindForce}});
JsonMap* jsx_option_map = values({
    {"preserve", JsxEmitPreserve}, {"react-native", JsxEmitReactNative}, {"react-jsx", JsxEmitReactJSX},
    {"react-jsxdev", JsxEmitReactJSXDev}, {"react", JsxEmitReact}});
JsonMap* new_line_option_map = values({{"crlf", NewLineKindCRLF}, {"lf", NewLineKindLF}});
HashMap<Str, JsonMap*> command_line_option_enum_map = map_of<Str, JsonMap*>({
    {"lib", lib_map}, {"moduleResolution", module_resolution_option_map}, {"module", module_option_map},
    {"target", target_option_map}, {"moduleDetection", module_detection_option_map}, {"jsx", jsx_option_map},
    {"newLine", new_line_option_map}});
HashMap<Str, Collections::Set<Str>*> command_line_option_deprecated =
    map_of<Str, Collections::Set<Str>*>({{"moduleResolution", names({"node", "classic", "node10"})},
                                         {"module", names({"none", "amd", "system", "umd"})},
                                         {"target", names({"es5"})}});
HashMap<ScriptTarget, Str> target_to_lib_map = map_of<ScriptTarget, Str>({
    {ScriptTargetESNext, "lib.esnext.full.d.ts"}, {ScriptTargetES2026, "lib.es2026.full.d.ts"},
    {ScriptTargetES2025, "lib.es2025.full.d.ts"}, {ScriptTargetES2024, "lib.es2024.full.d.ts"},
    {ScriptTargetES2023, "lib.es2023.full.d.ts"}, {ScriptTargetES2022, "lib.es2022.full.d.ts"},
    {ScriptTargetES2021, "lib.es2021.full.d.ts"}, {ScriptTargetES2020, "lib.es2020.full.d.ts"},
    {ScriptTargetES2019, "lib.es2019.full.d.ts"}, {ScriptTargetES2018, "lib.es2018.full.d.ts"},
    {ScriptTargetES2017, "lib.es2017.full.d.ts"}, {ScriptTargetES2016, "lib.es2016.full.d.ts"},
    {ScriptTargetES2015, "lib.es6.d.ts"}});
Slice<Str> libs = Slices::collect(JsonMap::keys(lib_map));
Collections::Set<Str>* lib_files_set = Collections::new_set_from_items<Str>(
    Core::map<Any, Str>(Slices::collect(JsonMap::values(lib_map)), [](Any s) -> Str { return as<Str>(s); }));
NameMap* build_name_map = get_name_map_from_list(build_opts);
CommandLineOptionNameMap command_line_compiler_options_map = command_line_options_to_map(options_declarations);
CommandLineOption* compiler_options_declaration =
    option("compilerOptions", "object", command_line_compiler_options_map);
CommandLineOption* tsconfig_root_options_map =
    option("undefined", "object",
           command_line_options_to_map(Slices::concat(slice_of<Slice<CommandLineOption*>>(
               slice_of<CommandLineOption*>(compiler_options_declaration, type_acquisition_declaration,
                                            extends_option_declaration, compile_on_save_command_line_option),
               options({
                   {"references", "list"}, {"contentMappers", "list"}, {"files", "list"}, {"include", "list"},
                   {"exclude", "list"}})))));

}
