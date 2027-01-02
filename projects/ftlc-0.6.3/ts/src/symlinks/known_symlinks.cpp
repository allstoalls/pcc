// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Symlinks {
Collections::SyncMap<PathKey, Collections::SyncSet<RootedDirectoryPath>*>*

KnownSymlinks::directories_by_realpath() {
    return &directories_by_realpath_;
}

void KnownSymlinks::process_resolution(RootedFilePath original_file_name, RootedFilePath resolved_file_name) {
    if (original_file_name == "" || resolved_file_name == "") return;
    auto [common_resolved, common_original] =
        guess_directory_symlink_from_file_paths(resolved_file_name, original_file_name);
    if (common_resolved != "" && common_original != "") {
        auto symlink_path = to_path_key(common_original);
        if (!contains_ignored_path_key(symlink_path) && directories.add_if_absent(symlink_path)) {
            auto real_path = to_path_key(common_resolved);
            directories_by_realpath_.load_or_store(real_path, create<Collections::SyncSet<RootedDirectoryPath>>())
                .a->add(common_original);
        }
    }
}

Tup2<RootedDirectoryPath, RootedDirectoryPath> KnownSymlinks::guess_directory_symlink_from_file_paths(
    RootedFilePath a, RootedFilePath b) {
    bool is_directory = false;
    while (true) {
        auto a_parent = a.directory();
        auto b_parent = b.directory();
        if (a_parent == a || b_parent == b || is_node_modules_or_scoped_package_directory(a_parent.base_name())
            || is_node_modules_or_scoped_package_directory(b_parent.base_name()) || a.base_name() != b.base_name()) {
            break;
        }
        a = a_parent;
        b = b_parent;
        is_directory = true;
    }
    if (is_directory) return {a, b};
    return {"", ""};
}

bool KnownSymlinks::is_node_modules_or_scoped_package_directory(Str s) {
    return s != "" && (s == "node_modules" || Strings::has_prefix(s, "@"));
}

}
