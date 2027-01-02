// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "arch/wasm/wasm.h"

namespace Ftl::Backend::Wasm::Eh {

constexpr u8 TryTable = 0x1F;
constexpr u8 Throw = 0x08;
constexpr u8 Catch = 0x00;
constexpr u8 TagSection = 13, TagAttribute = 0x00;

inline Sig jmp_sig() {
    Sig s;
    s.params.push_back(addr_type);
    return s;
}
constexpr u32 jmp_tag = 0;
constexpr u64 jb_frame = 0, jb_state = 8, jb_value = 12, jb_sp = 16, jb_function = 24;

}
