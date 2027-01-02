// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.
// Based on Microsoft TypeScript, Copyright (c) Microsoft Corporation, licensed under Apache-2.0.
// Translated to C++ and modified by Rysana, Inc. in 2026. See NOTICE.md.

namespace Diagnostics {
Str category_name(Category category) {
    switch (category) {
        case CategoryWarning: return "warning"; case CategoryError: return "error";
        case CategorySuggestion: return "suggestion"; case CategoryMessage: return "message";
    }
    panic(Str("Unhandled diagnostic category"));
}

Str Message::localize(Slice<Any> args) { return format(text, stringify_args(args)); }

Slice<Str> stringify_args(Slice<Any> args) {
    if (len(args) == 0) return nullptr;
    auto result = make_slice<Str>(len(args));
    for (auto [i, arg] : enumerate(args))
        if (auto [s, ok] = as_ok<Str>(arg); ok) result[i] = s;
        else result[i] = Fmt::sprintf("%v", Args(arg));
    return result;
}

}
