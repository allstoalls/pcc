// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace VfsMatch {
struct Component {
    ComponentKind kind{};
    Str literal{};
    Slice<Segment> segments{};
    bool skip_package_folders{};
};

struct Segment {
    SegmentKind kind{};
    Str literal{};
};

struct GlobMatcher {
    Slice<GlobPattern> includes{};
    Slice<GlobPattern> excludes{};
    bool had_includes{};
    Tup2<int, bool> matches_file_parts(Str prefix, Str suffix);
    bool matches_directory_parts(Str prefix, Str suffix);
};

struct MatchedFile {
    int include;
    RootedFilePath path;
};

struct MatchedDirectory {
    RootedDirectoryPath path{};
    RootedDirectoryPath real_path{};
};

struct Directory {
    RootedDirectoryPath real_path{};
    Slice<MatchedFile> files{};
    Slice<MatchedDirectory> directories{};
};

Slice<Segment> parse_segments(Str s);

}
