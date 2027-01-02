// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace PackageJson {
VersionPaths PackageJson::get_version_paths(Func<void(Message*, Slice<Any>)> trace) {
    once.run([&]() {
        auto note = [&](Message* message, Slice<Any> args) {
            version_traces.push(DiagnosticAndArgs{.message = message, .args = args});
        };
        if (types_versions.type == JSONValueTypeNotPresent)
            return note(X_package_json_does_not_have_a_0_field, Args(Str("typesVersions")));
        if (types_versions.type != JSONValueTypeObject)
            return note(Expected_type_of_0_field_in_package_json_to_be_1_got_2,
                        Args(Str("typesVersions"), Str("object"), json_value_type_string(types_versions.type)));
        note(X_package_json_has_a_typesVersions_field_with_version_specific_path_mappings, Args(Str("typesVersions")));
        for (auto [key, value] : each(types_versions.members)) {
            auto [key_range, ok] = Semver::try_parse_version_range(key);
            if (!ok) {
                note(X_package_json_has_a_typesVersions_entry_0_that_is_not_a_valid_semver_range, Args(key));
            } else if (key_range.has(Semver::type_script_version)) {
                if (value.type == JSONValueTypeObject)
                    version_paths = VersionPaths{.version = key, .paths_json = value.members};
                else
                    note(Expected_type_of_0_field_in_package_json_to_be_1_got_2,
                         Args(Str("typesVersions['") + key + "']", Str("object"), json_value_type_string(value.type)));
                return;
            }
        }
        note(X_package_json_does_not_have_a_typesVersions_entry_that_matches_version_0, Args(version_major_minor()));
    });
    if (trace != nullptr)
        for (auto msg : version_traces) trace(msg.message, msg.args);
    return version_paths;
}

Collections::OrderedMap<Str, Slice<Str>>* VersionPaths::get_paths() {
    if (!VersionPaths::exists(this)) return nullptr;
    if (this->paths) return this->paths;
    auto paths = create<Collections::OrderedMap<Str, Slice<Str>>>();
    for (auto [key, value] : each(paths_json)) {
        if (value.type != JSONValueTypeArray) continue;
        auto slice = make_slice<Str>(len(value.items));
        for (auto [i, path] : enumerate(value.items)) {
            if (path.type != JSONValueTypeString) continue;
            slice[i] = path.text;
        }
        paths->set(key, slice);
    }
    this->paths = paths;
    return this->paths;
}

struct InfoCacheEntry {
    RootedDirectoryPath package_directory{};
    bool directory_exists{};
    PackageJson* contents{};
    static bool exists(InfoCacheEntry* p) { return p && p->contents; }

    static PackageJson* get_contents(InfoCacheEntry* p) { return p ? p->contents : nullptr; }
};

}
