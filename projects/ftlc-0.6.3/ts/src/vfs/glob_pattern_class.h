// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace VfsMatch {
bool is_implicit_glob(Str last_path_component) { return !Strings::contains_any(last_path_component, ".*?"); }

Str get_include_base_path(Str absolute) {
    auto wildcard_offset = Strings::index_any(absolute, "*?");
    if (wildcard_offset < 0) {
        if (!has_extension(absolute)) return absolute;
        else return remove_trailing_directory_separator(get_directory_path(absolute));
    }
    return absolute.to(
        max<int>(Strings::last_index_byte(absolute.to(wildcard_offset), '/'), get_root_length(absolute)));
}

Slice<RootedDirectoryPath> get_base_paths(RootedDirectoryPath path, Slice<PathPattern> includes) {
    auto include_base_paths = Core::map<PathPattern, RootedDirectoryPath>(includes, [&](Str include) {
        return to_rooted_directory_path(
            get_include_base_path(normalize_path(combine_paths(path.as_string(), slice_of<Str>(include)))), path);
    });
    Slices::sort_stable_func(include_base_paths, [](Str a, Str b) { return compare_paths(a, b); });
    auto base_paths = slice_of<RootedDirectoryPath>(path);
    for (auto candidate : include_base_paths)
        if (!Core::some(base_paths, [&](RootedDirectoryPath base) { return contains_path(base, candidate); }))
            base_paths.push(candidate);
    return base_paths;
}

Component parse_component(Str s, bool is_include) {
    if (s == "**") return Component{.kind = KindDoubleAsterisk};
    if (!Strings::contains_any(s, "*?")) return Component{.kind = KindLiteral, .literal = s};
    return Component{.kind = KindWildcard, .segments = parse_segments(s), .skip_package_folders = is_include};
}

Slice<Segment> parse_segments(Str s) {
    Slice<Segment> result{};
    for (int at; (at = Strings::index_any(s, "*?")) >= 0; s = s.from(at + 1)) {
        if (at) result.push(Segment{.kind = SegLiteral, .literal = s.to(at)});
        result.push(Segment{.kind = s[at] == '*' ? SegStar : SegQuestion});
    }
    if (len(s)) result.push(Segment{.kind = SegLiteral, .literal = s});
    return result;
}

Tup3<Str, int, bool> next_path_part_single(Str s, int offset) {
    if (offset >= len(s)) return {"", offset, false};
    if (offset == 0 && len(s) > 0 && s[0] == '/') return {"", 1, true};
    while (offset < len(s) && s[offset] == '/') offset++;
    if (offset >= len(s)) return {"", offset, false};
    auto rest = s.from(offset);
    if (auto idx = Strings::index_byte(rest, '/'); idx >= 0) return {rest.to(idx), offset + idx, true};
    return {rest, len(s), true};
}

Tup3<Str, int, bool> next_path_part_parts(Str prefix, Str suffix, int offset) {
    if (len(suffix) == 0) return next_path_part_single(prefix, offset);
    if (len(prefix) == 0) return next_path_part_single(suffix, offset);
    auto total_len = len(prefix) + len(suffix);
    if (offset >= total_len) return {"", offset, false};
    if (offset == 0 && prefix[0] == '/') return {"", 1, true};
    if (offset < len(prefix)) {
        while (offset < len(prefix) && prefix[offset] == '/') offset++;
        if (offset < len(prefix)) {
            auto rest = prefix.from(offset);
            auto idx = Strings::index_byte(rest, '/');
            return {rest.to(idx), offset + idx, true};
        }
    }
    auto s_off = offset - len(prefix);
    if (s_off >= len(suffix)) return {"", offset, false};
    return {suffix.from(s_off), total_len, true};
}

bool is_hidden_path(Str name) { return len(name) > 0 && name[0] == '.'; }

bool is_package_folder(Str name) {
    switch (len(name)) {
        case 12: return Strings::equal_fold(name, "node_modules");
        case 13: return Strings::equal_fold(name, "jspm_packages");
        case 16: return Strings::equal_fold(name, "bower_components");
    }
    return false;
}

struct DirectoryReader {
    Vfs::FS* host{};
    GlobMatcher* file_matcher{};
    GlobMatcher* directory_matcher{};
    Slice<Str> extensions{};
    WorkGroup* wg{};
    Sync_::Mutex mu{};
    HashMap<RootedDirectoryPath, Directory*> ahead{};
    Collections::Set<PathKey> visited{};
    Slice<Slice<RootedFilePath>> results{};
    Directory* read(RootedDirectoryPath path, RootedDirectoryPath real_path) {
        auto entries = host->get_accessible_entries(path);
        auto found = create(Directory{.real_path = real_path});
        auto prefix = ensure_trailing_directory_separator(path.as_string());
        for (auto name : entries.files)
            if (file_extension_is_one_of(name, extensions))
                if (auto [include, ok] = file_matcher->matches_file_parts(prefix, name); ok)
                    found->files.push({include, to_path_key(path.resolve_file(name))});
        for (auto name : entries.directories)
            if (directory_matcher->matches_directory_parts(prefix, name))
                found->directories.push({.path = path.resolve_directory(name),
                                         .real_path = entries.symlinks.has(name) ? RootedDirectoryPath()
                                                                                 : real_path.resolve_directory(name)});
        return found;
    }

    void read_ahead(RootedDirectoryPath path, RootedDirectoryPath real_path) {
        wg->queue(own([=, this] {
            auto found = read(path, real_path != "" ? real_path : RootedDirectoryPath(host->realpath(path)));
            mu.lock();
            ahead.ref(path) = found;
            mu.unlock();
            for (auto child : found->directories)
                if (child.real_path != "") read_ahead(child.path, child.real_path);
        }));
    }

    void visit(RootedDirectoryPath path, RootedDirectoryPath real_path) {
        auto found = ahead[path];
        if (real_path == "") real_path = found ? found->real_path : RootedDirectoryPath(host->realpath(path));
        if (!visited.add_if_absent(to_path_key(real_path))) return;
        if (!found) found = read(path, real_path);
        for (auto [include, file] : found->files) results[include].push(file);
        for (auto child : found->directories) visit(child.path, child.real_path);
    }
};

struct GlobPattern {
    Slice<Component> components{};
    bool is_exclude{};
    bool exclude_min_js{};
    Str start{};
    int start_len{};
    bool matches(Str path) { return match(path, "", false); }
    bool matches_parts(Str prefix, Str suffix) { return match(prefix, suffix, false); }
    bool matches_prefix_parts(Str prefix, Str suffix) { return match(prefix, suffix, true); }
#include "vfs/members/vfs_match.cpp"
};

}
