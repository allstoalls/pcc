// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Symlinks {
struct KnownSymlinks {
    Collections::SyncSet<PathKey> directories{};
    Collections::SyncMap<PathKey, Collections::SyncSet<RootedDirectoryPath>*> directories_by_realpath_{};
    bool has_directory(PathKey symlink_path) { return directories.m.load(symlink_path).b; }
    Collections::SyncMap<PathKey, Collections::SyncSet<RootedDirectoryPath>*>* directories_by_realpath();
    void process_resolution(RootedFilePath original_file_name, RootedFilePath resolved_file_name);
    Tup2<RootedDirectoryPath, RootedDirectoryPath> guess_directory_symlink_from_file_paths(RootedFilePath a,
                                                                                           RootedFilePath b);
    bool is_node_modules_or_scoped_package_directory(Str s);
};

}
