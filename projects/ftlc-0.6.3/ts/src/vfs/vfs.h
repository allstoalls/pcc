// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Vfs {
struct Entries {
    Slice<Str> files{};
    Slice<Str> directories{};
    HashMap<Str, Unit> symlinks{};
};

inline void FS::exists(RootedFilePath) {}

}
