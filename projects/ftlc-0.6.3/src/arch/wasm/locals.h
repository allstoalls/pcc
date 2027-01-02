// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"

namespace Ftl::Wasm {

Vec<i32> share_locals(
    const IR::Function& f, const Vec<i32>& cls, const Vec<u8>& folded, i32 first, Vec<i32>& classes,
    Vec<u8>* early = nullptr
);

}
