// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace TsPath {
bool extension_is_ts(Str ext) {
    return ext == extension_ts || ext == extension_tsx || ext == extension_dts || ext == extension_mts
        || ext == extension_dmts || ext == extension_cts || ext == extension_dcts
        || len(ext) >= 7 && ext.to(3) == ".d." && ext.from(len(ext) - 3) == ".ts";
}

Str remove_file_extension(Str path) {
    for (auto ext : extensions_to_remove)
        if (Strings::has_suffix(path, ext)) return path.to(len(path) - len(ext));
    return path;
}

Str try_get_extension_from_path(Str p) {
    for (auto ext : extensions_to_remove)
        if (file_extension_is(p, ext)) return ext;
    return "";
}

Str remove_extension(Str path, Str extension) { return path.to(len(path) - len(extension)); }

bool file_extension_is_one_of(Str path, Slice<Str> extensions) {
    for (auto ext : extensions)
        if (file_extension_is(path, ext)) return true;
    return false;
}

Str try_extract_ts_extension(Str file_name) {
    for (auto ext : supported_ts_extensions_for_extract_extension)
        if (file_extension_is(file_name, ext)) return ext;
    return "";
}

bool has_ts_file_extension(Str path) { return file_extension_is_one_of(path, supported_ts_extensions_flat); }

bool has_implementation_ts_file_extension(Str path) {
    return file_extension_is_one_of(path, supported_ts_implementation_extensions) && !is_declaration_file_name(path);
}

bool has_js_file_extension(Str path) { return file_extension_is_one_of(path, supported_js_extensions_flat); }

bool is_declaration_file_name(Str file_name) {
    return Strings::contains(file_name, ".d.") && get_declaration_file_extension(file_name) != "";
}

Str get_declaration_file_extension(Str file_name) {
    if (!Strings::has_suffix(file_name, "ts") || !Strings::contains(file_name, ".d.")) return "";
    return get_declaration_file_extension_from_normalized(normalize_slashes(file_name));
}

Str get_declaration_file_extension_from_normalized(Str file_name) {
    if (!Strings::contains(file_name, ".d.")) return "";
    auto base = get_base_file_name_from_normalized(file_name);
    for (auto ext : supported_declaration_extensions)
        if (Strings::has_suffix(base, ext)) return ext;
    if (Strings::has_suffix(base, extension_ts)) {
        auto index = Strings::index(base, ".d.");
        if (index >= 0) return base.from(index);
    }
    return "";
}

Str get_declaration_emit_extension_for_path(Str path) {
    if (file_extension_is_one_of(path, slice_of<Str>(extension_mjs, extension_mts))) {
        return extension_dmts;
    } else if (file_extension_is_one_of(path, slice_of<Str>(extension_cjs, extension_cts))) {
        return extension_dcts;
    } else if (file_extension_is_one_of(path,
                                        slice_of<Str>(extension_ts, extension_tsx, extension_js, extension_jsx))) {
        return extension_dts;
    } else {
        if (auto ext = get_any_extension_from_path(path, nullptr); ext != "") return Str(".d") + ext + ".ts";
        return extension_dts;
    }
}

Str change_any_extension(Str path, Str ext, Slice<Str> extensions) {
    if (auto pathext = get_any_extension_from_path(path, extensions); pathext != "") {
        auto result = path.to(len(path) - len(pathext));
        if (ext == "") return result;
        if (Strings::has_prefix(ext, ".")) return result + ext;
        return result + "." + ext;
    }
    return path;
}

Str change_extension(Str path, Str new_extension) {
    return change_any_extension(path, new_extension, extensions_to_remove);
}

Str change_full_extension(Str path, Str new_extension) {
    auto declaration_extension = get_declaration_file_extension(path);
    if (declaration_extension == "") return change_extension(path, new_extension);
    return remove_extension(path, declaration_extension) + new_extension;
}

Slice<Str> get_possible_original_input_extension_for_extension(Str path) {
    if (file_extension_is_one_of(path, slice_of<Str>(extension_dmts, extension_mjs, extension_mts)))
        return slice_of<Str>(extension_mts, extension_mjs);
    if (file_extension_is_one_of(path, slice_of<Str>(extension_dcts, extension_cjs, extension_cts)))
        return slice_of<Str>(extension_cts, extension_cjs);
    if (auto ext = get_declaration_file_extension(path); ext != "" && ext != extension_dts)
        return slice_of<Str>(Str(".") + (ext.sub(3, len(ext) - 3)));
    return slice_of<Str>(extension_tsx, extension_ts, extension_jsx, extension_js);
}

}
