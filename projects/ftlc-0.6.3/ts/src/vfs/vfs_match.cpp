// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace VfsMatch {
Tup2<GlobPattern, bool> compile_glob_pattern(Str spec, RootedDirectoryPath base_path, Usage usage) {
    auto parts = get_normalized_path_components(spec, base_path.as_string());
    if (usage != UsageExclude && last_or_nil(parts) == "**") return {GlobPattern{}, false};
    parts[0] = remove_trailing_directory_separator(parts[0]);
    if (is_implicit_glob(last_or_nil(parts))) parts = append(parts, "**", "*");
    auto p = GlobPattern{.components = make_slice<Component>(0, len(parts)),
                         .is_exclude = usage == UsageExclude,
                         .exclude_min_js = usage == UsageFiles};
    for (auto part : parts) p.components.push(parse_component(part, usage != UsageExclude));
    while (p.start_len < len(parts) && p.components[p.start_len].kind == KindLiteral) p.start_len++;
    p.start = Strings::join(parts.to(p.start_len), "/") + "/";
    return {p, true};
}

Slice<GlobPattern> compile_glob_patterns(Slice<PathPattern> specs, RootedDirectoryPath base_path, Usage usage) {
    Slice<GlobPattern> patterns{};
    for (auto spec : specs)
        if (auto [p, ok] = compile_glob_pattern(spec, base_path, usage); ok) patterns.push(p);
    return patterns;
}

GlobMatcher* new_glob_matcher(Slice<PathPattern> include_specs, Slice<PathPattern> exclude_specs,
                              RootedDirectoryPath base_path, Usage usage) {
    return create(GlobMatcher{.includes = compile_glob_patterns(include_specs, base_path, usage),
                              .excludes = compile_glob_patterns(exclude_specs, base_path, UsageExclude),
                              .had_includes = len(include_specs) > 0});
}

Tup2<int, bool> GlobMatcher::matches_file_parts(Str prefix, Str suffix) {
    for (auto& exclude : excludes)
        if (exclude.matches_parts(prefix, suffix)) return {0, false};
    for (int i = 0; i < len(includes); ++i)
        if (includes[i].matches_parts(prefix, suffix)) return {i, true};
    return {0, !had_includes};
}

bool GlobMatcher::matches_directory_parts(Str prefix, Str suffix) {
    for (auto& exclude : excludes)
        if (exclude.matches_parts(prefix, suffix)) return false;
    for (auto& include : includes)
        if (include.matches_prefix_parts(prefix, suffix)) return true;
    return !had_includes;
}

Slice<RootedFilePath> read_directory(Vfs::FS* host, RootedDirectoryPath path, Slice<Str> extensions,
                                     Slice<PathPattern> excludes, Slice<PathPattern> includes, bool single_threaded) {
    auto file_matcher = new_glob_matcher(includes, excludes, path, UsageFiles);
    DirectoryReader reader{
        .host = host, .file_matcher = file_matcher,
        .directory_matcher = new_glob_matcher(includes, excludes, path, UsageDirectories), .extensions = extensions,
        .wg = new_work_group(work_group_concurrency(single_threaded)),
        .results = make_slice<Slice<RootedFilePath>>(max<int>(len(file_matcher->includes), 1))};
    auto base_paths = get_base_paths(path, includes);
    if (!single_threaded) {
        for (auto base_path : base_paths) reader.read_ahead(base_path, "");
        reader.wg->run_and_wait();
    }
    for (auto base_path : base_paths) reader.visit(base_path, "");
    return flatten(reader.results);
}

int match_file_name_index(Slice<GlobPattern> patterns, RootedFilePath path) {
    for (int i = 0; i < len(patterns); ++i)
        if (patterns[i].matches(path)) return i;
    return -1;
}

}
