// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "support/containers.h"

namespace Ftl::Own {

struct File {
    const char* name;
    const char* text;
    usize size;
};
inline constexpr StringView root = "/__ftlc__/";
inline bool is_own(StringView path) { return path.starts_with(root); }
const File* file(StringView path);
const File* cuda_file(StringView path);

}
