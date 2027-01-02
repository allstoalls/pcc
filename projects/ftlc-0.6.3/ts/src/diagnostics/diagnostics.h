// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Diagnostics {
struct Message {
    i32 code_{};
    Category category_{};
    Str text{};
    bool elided_in_compatibility_pyramid_{};
    i32 code() { return code_; }
    Category category() { return category_; }
    bool elided_in_compatibility_pyramid() { return elided_in_compatibility_pyramid_; }
    Str localize(Slice<Any> args);
};

COLD Slice<Str> stringify_args(Slice<Any> args);
#define M(CODE, CAT, NAME, ...) \
    inline Message NAME##_v{CODE, Category##CAT, __VA_ARGS__}; \
    inline Message* const NAME = &NAME##_v;
#include "diagnostics/messages.inc"
#undef M

}
