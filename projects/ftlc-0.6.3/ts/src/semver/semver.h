// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Semver {
struct Version {
    u32 part[3]{};
    Slice<Str> prerelease{};
};

struct Bound {
    int side;
    bool or_equal;
    Version at;
};

struct VersionRange {
    Slice<Slice<Bound>> alternatives{};
    bool has(const Version& version) const;
};

}
