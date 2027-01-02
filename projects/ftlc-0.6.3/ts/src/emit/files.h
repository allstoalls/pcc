// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
struct Written {
    std::mutex mu;
    Slice<Str> files, problems;
    Slice<Diagnostic*> diagnostics;
    bool is_incomplete = false;
};

using WriteFile = Func<bool(RootedFilePath, Str)>;

}
