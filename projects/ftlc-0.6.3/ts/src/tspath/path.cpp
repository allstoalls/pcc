// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsPath {
SourceMapLocation to_source_map_location(Str path) { return SourceMapLocation(normalize_slashes(path)); }
bool contains_ignored_path(Str path) {
    for (auto pattern : ignored_paths)
        if (Strings::contains(path, pattern)) return true;
    return false;
}

bool contains_ignored_path_key(PathKey path) { return contains_ignored_path(path.as_string()); }
bool ModuleSpecifier::is_absolute() { return path_is_absolute(Str(*this)); }
bool ModuleSpecifier::is_relative() { return path_is_relative(Str(*this)); }
ModuleSpecifier ModuleSpecifier::resolve(Slice<Str> parts) {
    return ModuleSpecifier(resolve_path_without_trailing_directory_separator(Str(*this), parts));
}

ModuleSpecifier ModuleSpecifier::combine_relative(RelativePath path) {
    return ModuleSpecifier(combine_paths(Str(*this), slice_of<Str>(path.as_string())));
}

bool is_any_directory_separator(u8 char_) { return char_ == '/' || char_ == '\\'; }

bool is_network_path(Str path) {
    if (len(path) < 2 || !is_any_directory_separator(path[0])) return false;
    if (is_any_directory_separator(path[1])) return true;
    return len(path) >= 3 && path[1] == '?' && path[2] == '?'
        && (len(path) == 3 || is_any_directory_separator(path[3]));
}

bool is_rooted_disk_path(Str path) { return get_encoded_root_length(path) > 0; }
bool path_is_absolute(Str path) { return get_encoded_root_length(path) != 0; }

bool has_trailing_directory_separator(Str path) {
    return len(path) > 0 && is_any_directory_separator(path[len(path) - 1]);
}

Str combine_paths(Str first_path, Slice<Str> paths) {
    first_path = normalize_slashes(first_path);
    Strings::Builder b{};
    auto size = len(first_path) + len(paths);
    for (auto p : paths) size += len(p);
    b.grow(size);
    b.write_string(first_path);
    int start = 0;
    auto result = [&]() -> Str { return b.string().from(start); };
    auto set_result = [&](Str value) {
        start = b.len();
        b.write_string(value);
    };
    for (auto trailing_path : paths) {
        if (trailing_path == "") continue;
        trailing_path = normalize_slashes(trailing_path);
        auto result_is_empty = result() == "";
        auto trailing_path_is_rooted = !result_is_empty && get_root_length(trailing_path) != 0;
        if (result_is_empty || trailing_path_is_rooted) {
            set_result(trailing_path);
        } else {
            if (!has_trailing_directory_separator(result())) b.write_byte(directory_separator);
            b.write_string(trailing_path);
        }
    }
    return result();
}

Slice<Str> get_path_components(Str path) {
    path = normalize_slashes(path);
    return path_components(path, get_root_length(path));
}

Slice<Str> resolve_path_components(Str path, Str current_directory) {
    path = combine_paths(current_directory, slice_of<Str>(path));
    return path_components(path, get_root_length(path));
}

Slice<Str> path_components(Str path, int root_length) {
    auto root = path.to(root_length);
    auto rest = Strings::split(path.from(root_length), "/");
    if (len(rest) > 0 && rest[len(rest) - 1] == "") rest.pop();
    return concat(slice_of<Str>(root), rest);
}

bool is_volume_character(u8 char_) { return char_ >= 'a' && char_ <= 'z' || char_ >= 'A' && char_ <= 'Z'; }

int get_file_url_volume_separator_end(Str url, int start) {
    if (len(url) <= start) return -1;
    auto ch0 = url[start];
    if (ch0 == ':') return start + 1;
    if (ch0 == '%' && len(url) > start + 2 && url[start + 1] == '3') {
        if (auto ch2 = url[start + 2]; ch2 == 'a' || ch2 == 'A') return start + 3;
    }
    return -1;
}

int get_encoded_root_length(Str path) {
    auto ln = len(path);
    if (ln == 0) return 0;
    auto ch0 = path[0];
    if (ch0 == '/' || ch0 == '\\') {
        if (ln == 1 || path[1] != ch0) return 1;
        int offset = 2;
        auto p1 = Strings::index_byte(path.from(offset), ch0);
        if (p1 < 0) return ln;
        return p1 + offset + 1;
    }
    if (is_volume_character(ch0) && ln > 1 && path[1] == ':') {
        if (ln == 2) return 2;
        if (auto ch2 = path[2]; ch2 == '/' || ch2 == '\\') return 3;
    }
    if (ch0 == '^' && ln > 1 && path[1] == '/') return 2;
    if (auto scheme_end = Strings::index(path, url_scheme_separator); scheme_end != -1) {
        auto authority_start = scheme_end + 3;
        if (auto authority_length = Strings::index(path.from(authority_start), "/"); authority_length != -1) {
            auto authority_end = authority_start + authority_length;
            auto scheme = path.to(scheme_end);
            auto authority = path.sub(authority_start, authority_end);
            if (StringUtil::equate_string_case_insensitive(scheme, "file")
                && (authority == "" || StringUtil::equate_string_case_insensitive(authority, "localhost"))
                && len(path) > authority_end + 2 && is_volume_character(path[authority_end + 1])) {
                auto volume_separator_end = get_file_url_volume_separator_end(path, authority_end + 2);
                if (volume_separator_end != -1) {
                    if (volume_separator_end == len(path)) return ~volume_separator_end;
                    if (path[volume_separator_end] == '/') return ~(volume_separator_end + 1);
                }
            }
            return ~(authority_end + 1);
        }
        return ~ln;
    }
    return 0;
}

int get_root_length(Str path) {
    auto root_length = get_encoded_root_length(path);
    if (root_length < 0) return ~root_length;
    return root_length;
}

Str get_directory_path(Str path) { return get_directory_path_from_normalized(normalize_slashes(path)); }

Str get_directory_path_from_normalized(Str path) {
    auto root_length = get_root_length(path);
    if (root_length == len(path)) return path;
    path = remove_trailing_directory_separator(path);
    return path.to(max<int>(root_length, Strings::last_index(path, "/")));
}

Str get_path_from_path_components(Slice<Str> path_components) {
    if (len(path_components) == 0) return "";
    auto root = path_components[0];
    if (root != "") root = ensure_trailing_directory_separator(root);
    return root + Strings::join(path_components.from(1), "/");
}

Str normalize_slashes(Str path) { return Strings::replace_all(path, "\\", "/"); }

Slice<Str> reduce_path_components(Slice<Str> components) {
    if (len(components) == 0) return slice_of<Str>();
    auto reduced = slice_of<Str>(components[0]);
    for (int i = 1; i < len(components); ++i) {
        auto component = components[i];
        if (component == "") continue;
        if (component == ".") continue;
        if (component == "..") {
            if (len(reduced) > 1) {
                if (reduced[len(reduced) - 1] != "..") {
                    reduced.pop();
                    continue;
                }
            } else if (reduced[0] != "") {
                continue;
            }
        }
        reduced.push(component);
    }
    return reduced;
}

Str resolve_path(Str path, Slice<Str> paths) {
    Str combined_path = len(paths) > 0 ? combine_paths(path, paths) : normalize_slashes(path);
    return normalize_path(combined_path);
}

Str resolve_path_without_trailing_directory_separator(Str path, Slice<Str> paths) {
    auto resolved = resolve_path(path, paths);
    if (len(resolved) > get_root_length(resolved)) return remove_trailing_directory_separator(resolved);
    return resolved;
}

Slice<Str> get_normalized_path_components(Str path, Str current_directory) {
    return get_normalized_path_components_from_combined(combine_paths(current_directory, slice_of<Str>(path)));
}

Slice<Str> get_normalized_path_components_from_combined(Str path) {
    auto root_length = get_root_length(path);
    auto components = make_slice<Str>(1, 8);
    components[0] = path.to(root_length);
    for (auto i = root_length; i < len(path);) {
        while (i < len(path) && path[i] == '/') i++;
        if (i >= len(path)) break;
        auto start = i;
        while (i < len(path) && path[i] != '/') i++;
        auto component = path.sub(start, i);
        if (component == "" || component == ".") continue;
        if (component == "..") {
            if (len(components) > 1) {
                if (components[len(components) - 1] != "..") {
                    components.pop();
                    continue;
                }
            } else if (components[0] != "") {
                continue;
            }
        }
        components.push(component);
    }
    return components;
}

Str get_normalized_absolute_path(Str file_name, RootedDirectoryPath current_directory) {
    auto root_length = get_root_length(file_name);
    if (root_length == 0 && current_directory != "")
        file_name = combine_paths(current_directory.as_string(), slice_of<Str>(file_name));
    else file_name = normalize_slashes(file_name);
    return get_normalized_absolute_path_from_normalized_slashes(file_name);
}

Str get_normalized_absolute_path_from_directory(Str file_name, RootedDirectoryPath current_directory) {
    auto root_length = get_root_length(file_name);
    if (root_length == 0 && current_directory != "")
        if (file_name == "") file_name = current_directory.as_string();
        else file_name = append_path_to_directory(current_directory, normalize_slashes(file_name));
    else file_name = normalize_slashes(file_name);
    return get_normalized_absolute_path_from_normalized_slashes(file_name);
}

Str get_normalized_absolute_path_from_normalized_slashes(Str file_name) {
    auto root_length = get_root_length(file_name);
    if (auto [simple_normalized, ok] = simple_normalize_path(file_name); ok) {
        auto length = len(simple_normalized);
        if (length > root_length) return remove_trailing_directory_separator(simple_normalized);
        if (length == root_length && root_length != 0) return ensure_trailing_directory_separator(simple_normalized);
        return simple_normalized;
    }
    auto length = len(file_name);
    auto root = file_name.to(root_length);
    bool changed{};
    Str normalized{};
    int segment_start{};
    auto index = root_length;
    auto normalized_up_to = index;
    auto seen_non_dot_dot_segment = root_length != 0;
    while (index < length) {
        segment_start = index;
        auto ch = file_name[index];
        while (ch == '/') {
            ++index;
            if (index < length) ch = file_name[index];
            else break;
        }
        if (index > segment_start) {
            if (!changed) {
                normalized = file_name.to(max<int>(root_length, segment_start - 1));
                changed = true;
            }
            if (index == length) break;
            segment_start = index;
        }
        auto segment_end = Strings::index_byte(file_name.from(index + 1), '/');
        if (segment_end == -1) segment_end = length;
        else segment_end += index + 1;
        if (auto segment_length = segment_end - segment_start; segment_length == 1 && file_name[index] == '.') {
            if (!changed) {
                normalized = file_name.to(normalized_up_to);
                changed = true;
            }
        } else if (segment_length == 2 && file_name[index] == '.' && file_name[index + 1] == '.') {
            if (!seen_non_dot_dot_segment) {
                if (changed)
                    if (len(normalized) == root_length) normalized += "..";
                    else normalized += "/..";
                else normalized_up_to = index + 2;
            } else if (!changed) {
                if (normalized_up_to - 1 >= 0)
                    normalized = file_name.to(
                        max<int>(root_length, Strings::last_index_byte(file_name.to(normalized_up_to - 1), '/')));
                else normalized = file_name.to(normalized_up_to);
                changed = true;
                seen_non_dot_dot_segment = (len(normalized) != root_length || root_length != 0) && normalized != ".."
                    && !Strings::has_suffix(normalized, "/..");
            } else {
                auto last_slash = Strings::last_index_byte(normalized, '/');
                normalized = last_slash != -1 ? normalized.to(max<int>(root_length, last_slash)) : root;
                seen_non_dot_dot_segment = (len(normalized) != root_length || root_length != 0) && normalized != ".."
                    && !Strings::has_suffix(normalized, "/..");
            }
        } else if (changed) {
            if (len(normalized) != root_length) normalized += "/";
            seen_non_dot_dot_segment = true;
            normalized += file_name.sub(segment_start, segment_end);
        } else {
            seen_non_dot_dot_segment = true;
            normalized_up_to = segment_end;
        }
        index = segment_end + 1;
    }
    if (changed) return normalized;
    if (length > root_length) return remove_trailing_directory_separators(file_name);
    if (length == root_length) return ensure_trailing_directory_separator(file_name);
    return file_name;
}

Tup2<Str, bool> simple_normalize_path(Str path) {
    if (!has_relative_path_segment(path)) return {path, true};
    auto simplified = Strings::replace_all(path, "/./", "/");
    auto trimmed = Strings::trim_prefix(simplified, "./");
    if (trimmed != path && !has_relative_path_segment(trimmed)
        && !(trimmed != simplified && Strings::has_prefix(trimmed, "/"))) {
        path = trimmed;
        return {path, true};
    }
    return {"", false};
}

bool has_relative_path_segment(Str p) {
    auto n = len(p);
    if (n == 0) return false;
    if (p == "." || p == "..") return true;
    if (p[0] == '.') {
        if (n >= 2 && p[1] == '/' || n >= 3 && p[1] == '.' && p[2] == '/') return true;
    }
    if (p[n - 1] == '.') {
        if (n >= 2 && p[n - 2] == '/' || n >= 3 && p[n - 2] == '.' && p[n - 3] == '/') return true;
    }
    for (auto s = p; (n = Strings::index_byte(s, '/')) >= 0;) {
        s = s.from(n + 1);
        if (!s.n || u8(s[0] - '.') > 1) continue;
        if (s[0] == '/' || s.n > 1 && s[1] == '/' || s.n > 2 && s[1] == '.' && s[2] == '/') return true;
    }
    return false;
}

Str normalize_path(Str path) {
    path = normalize_slashes(path);
    auto normalized = get_normalized_absolute_path_from_normalized_slashes(path);
    if (normalized != "" && has_trailing_directory_separator(path))
        normalized = ensure_trailing_directory_separator(normalized);
    return normalized;
}

Str trim_rune_count(Str s, int rune_count) {
    int i = 0;
    for (int count = 0; count < rune_count; ++count) {
        if (i >= len(s)) break;
        auto [_2, size] = Utf8::decode_rune_in_string(s.from(i));
        i += size;
    }
    return s.from(i);
}

Str to_file_name_lower_case(Str file_name) {
    constexpr rune i_with_dot = 304;
    bool ascii = true;
    bool needs_lower = false;
    auto file_name_len = len(file_name);
    for (int i = 0; i < file_name_len; ++i) {
        auto c = file_name[i];
        if (c >= 0x80) {
            ascii = false;
            break;
        }
        if ('A' <= c && c <= 'Z') needs_lower = true;
    }
    if (ascii) {
        if (!needs_lower) return file_name;
        auto b = make_slice<u8>(file_name_len);
        for (int i = 0; i < file_name_len; ++i) {
            auto c = file_name[i];
            if ('A' <= c && c <= 'Z') c += 32;
            b[i] = c;
        }
        return Str(reinterpret_cast<const char*>(&b[0]), len(b));
    }
    return Strings::map(
        [&](rune r) -> rune {
            if (r == i_with_dot) return r;
            return Unicode::to_lower(r);
        },
        file_name);
}

Str remove_trailing_directory_separator(Str path) {
    if (has_trailing_directory_separator(path)) return path.to(len(path) - 1);
    return path;
}

Str remove_trailing_directory_separators(Str path) {
    while (has_trailing_directory_separator(path)) path = remove_trailing_directory_separator(path);
    return path;
}

Str ensure_trailing_directory_separator(Str path) {
    if (!has_trailing_directory_separator(path)) return path + "/";
    return path;
}

Slice<Str> get_path_components_relative_to(Str from, Str to) {
    return get_path_components_relative_to(reduce_path_components(get_path_components(from)),
                                           reduce_path_components(get_path_components(to)), false);
}

Slice<Str> resolve_path_components_relative_to(Str from, Str to, RootedDirectoryPath current_directory) {
    Slice<Str> from_components = reduce_path_components(resolve_path_components(from, current_directory.as_string()));
    Slice<Str> to_components = reduce_path_components(resolve_path_components(to, current_directory.as_string()));
    return get_path_components_relative_to(from_components, to_components, false);
}

Slice<Str> get_path_components_relative_to(Slice<Str> from_components, Slice<Str> to_components, bool ignore_case) {
    int start = 0;
    auto max_common_components = min<int>(len(from_components), len(to_components));
    for (; start < max_common_components; ++start) {
        auto from_component = from_components[start];
        auto to_component = to_components[start];
        if (start == 0 || ignore_case) {
            if (!StringUtil::equate_string_case_insensitive(from_component, to_component)) break;
        } else if (from_component != to_component) break;
    }
    if (start == 0) return to_components;
    auto num_dot_dot_slashes = len(from_components) - start;
    auto result = make_slice<Str>(1 + num_dot_dot_slashes + len(to_components) - start);
    result[0] = "";
    int i = 1;
    for (int count = 0; count < num_dot_dot_slashes; ++count) {
        result[i] = "..";
        ++i;
    }
    for (auto component : to_components.from(start)) {
        result[i] = component;
        ++i;
    }
    return result;
}

Str get_relative_path_from_directory(Str from_directory, Str to) {
    if ((get_root_length(from_directory) > 0) != (get_root_length(to) > 0))
        panic(Str("paths must either both be absolute or both be relative"));
    return get_path_from_path_components(get_path_components_relative_to(from_directory, to));
}

Str get_relative_path_from_file(Str from, Str to) {
    return ensure_path_is_non_module_name(get_relative_path_from_directory(get_directory_path(from), to));
}

Str convert_to_relative_path(Str absolute_or_relative_path, RootedDirectoryPath current_directory) {
    if (!is_rooted_disk_path(absolute_or_relative_path)) return absolute_or_relative_path;
    return resolve_relative_path_to_directory_or_url(current_directory.as_string(), absolute_or_relative_path, false,
                                                     current_directory);
}

Str resolve_relative_path_to_directory_or_url(Str directory_path_or_url, Str relative_or_absolute_path,
                                              bool is_absolute_path_an_url, RootedDirectoryPath current_directory) {
    auto path_components =
        resolve_path_components_relative_to(directory_path_or_url, relative_or_absolute_path, current_directory);
    return get_relative_path_to_directory_or_url(path_components, is_absolute_path_an_url);
}

Str get_relative_path_to_directory_or_url(Slice<Str> path_components, bool is_absolute_path_an_url) {
    if (auto first_component = path_components[0]; is_absolute_path_an_url && is_rooted_disk_path(first_component)) {
        Str prefix = first_component[0] == directory_separator ? Str("file://") : "file:///";
        path_components[0] = prefix + first_component;
    }
    return get_path_from_path_components(path_components);
}

Str get_base_file_name(Str path) { return get_base_file_name_from_normalized(normalize_slashes(path)); }

Str get_base_file_name_from_normalized(Str path) {
    auto root_length = get_root_length(path);
    if (root_length == len(path)) return "";
    path = remove_trailing_directory_separator(path);
    return path.from(max<int>(root_length, Strings::last_index_byte(path, directory_separator) + 1));
}

Str get_any_extension_from_path(Str path, Slice<Str> extensions) {
    if (len(extensions) > 0)
        return get_any_extension_from_path_worker(remove_trailing_directory_separator(path), extensions);
    return get_any_extension_from_normalized_path(normalize_slashes(path));
}

Str get_any_extension_from_normalized_path(Str path) {
    auto base_file_name = get_base_file_name_from_normalized(path);
    auto extension_index = Strings::last_index(base_file_name, ".");
    if (extension_index >= 0) return base_file_name.from(extension_index);
    return "";
}

Str get_any_extension_from_path_worker(Str path, Slice<Str> extensions) {
    for (auto extension : extensions)
        if (auto result = try_get_extension_from_path(path, extension); result != "") return result;
    return "";
}

Str try_get_extension_from_path(Str path, Str extension) {
    if (!Strings::has_prefix(extension, ".")) extension = Str(".") + extension;
    if (len(path) >= len(extension) && path[len(path) - len(extension)] == '.') {
        auto path_extension = path.from(len(path) - len(extension));
        if (path_extension == extension) return path_extension;
    }
    return "";
}

bool path_is_relative(Str path) {
    if (path == "." || path == "..") return true;
    if (len(path) >= 2 && path[0] == '.' && (path[1] == '/' || path[1] == '\\')) return true;
    return len(path) >= 3 && path[0] == '.' && path[1] == '.' && (path[2] == '/' || path[2] == '\\');
}

Str ensure_path_is_non_module_name(Str path) {
    if (!path_is_absolute(path) && !path_is_relative(path)) return Str("./") + path;
    return path;
}

bool is_external_module_name_relative(Str module_name) {
    return path_is_relative(module_name) || is_rooted_disk_path(module_name);
}

bool file_extension_is(Str path, Str extension) {
    return len(path) > len(extension) && Strings::has_suffix(path, extension);
}

bool has_extension(Str file_name) { return Strings::contains(get_base_file_name(file_name), "."); }
PathKey to_path_key(Str path) { return PathKey(path.hashed()); }
bool PathKey::has_js_file_extension() { return TsPath::has_js_file_extension(Str(*this)); }
PathKey PathKey::case_insensitive_key() { return PathKey(to_file_name_lower_case(Str(*this))); }

bool PathKey::contains_path(PathKey child) {
    if (len(*this) == 0) return false;
    auto parent = Str(*this);
    auto child_text = Str(child);
    auto parent_root_length = get_root_length(parent);
    auto child_root_length = get_root_length(child_text);
    if (!StringUtil::equate_string_case_insensitive(parent.to(parent_root_length), child_text.to(child_root_length)))
        return false;
    auto parent_rest = parent.from(parent_root_length);
    auto child_rest = child_text.from(child_root_length);
    return parent_rest == child_rest
        || len(child_rest) > len(parent_rest) && Strings::has_prefix(child_rest, parent_rest)
        && (parent_rest == "" || parent_rest[len(parent_rest) - 1] == '/' || child_rest[len(parent_rest)] == '/');
}

RelativePath relative_path_from_normalized(Str path) {
    if (get_encoded_root_length(path) != 0 || normalize_path(path) != path)
        panic(Str("relative path must be relative and normalized: ") + path);
    return RelativePath(path);
}

ModuleSpecifier RelativePath::as_module_specifier() {
    return ModuleSpecifier(ensure_path_is_non_module_name(Str(*this)));
}

RelativePath RelativePath::change_extension(Str extension) {
    validate_file_extension(extension);
    return RelativePath(TsPath::change_extension(Str(*this), extension));
}

Str RelativePath::base_name() { return get_base_file_name_from_normalized(Str(*this)); }
bool RelativePath::has_trailing_directory_separator() { return TsPath::has_trailing_directory_separator(Str(*this)); }

RelativePath RelativePath::without_trailing_directory_separator() {
    if (!has_trailing_directory_separator()) return (*this);
    return RelativePath(remove_trailing_directory_separator(Str(*this)));
}

RelativePath RelativePath::with_trailing_directory_separator() {
    if ((*this) == "" || has_trailing_directory_separator()) return (*this);
    return RelativePath(Str(*this) + "/");
}

bool RelativePath::requires_resolution() {
    return is_parent_relative() || TsPath::has_trailing_directory_separator(Str(*this));
}

Tup2<RelativePath, bool> relative_path_from_directory(RootedDirectoryPath directory, Str to, bool ignore_case) {
    auto path = relative_path_from_normalized_paths(directory, to, ignore_case);
    if (get_encoded_root_length(path) != 0) return {"", false};
    return {RelativePath(path), true};
}

Tup2<RelativePath, bool> relative_path_from_file(RootedFilePath from, Str to) {
    return relative_path_from_directory(from.directory(), to);
}

RelativePath relative_path_from_relative_directory(RelativePath directory, RelativePath file_name) {
    return RelativePath(relative_path_from_normalized_paths(directory, file_name, false));
}

}
