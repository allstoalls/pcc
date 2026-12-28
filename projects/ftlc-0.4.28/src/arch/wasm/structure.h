// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "ir/ir.h"

#if defined(FTL_ARCH_WASM) || defined(FTL_CHECKED)
#define FTL_STRUCTURE 1
#else
#define FTL_STRUCTURE 0
#endif

namespace Ftl::Wasm {

enum class Ev : u8 {
    Block,    Loop,     If,       Else,     End,      Code,     Copies,
    Br,       BrIf,     BrTable,  SetState, Return,   Unreachable,
};
inline constexpr u32 state_local = ~0u;

struct Event {
    Ev ev;
    bool negate = false;
    u32 a = 0, b = 0;
};

struct Structured {
    Vec<Event> events;
    Vec<u32> table;
    u32 max_depth = 0;
    u32 states = 0;
    bool dispatch = false;
    Vec<Pair<const IR::Inst*, u32>> resume;
};

[[nodiscard]] Structured structure(const IR::Function& f, const Vec<u8>* early = nullptr);
[[nodiscard]] Structured structure_setjmp(const IR::Function& f);
inline bool is_setjmp_call(const IR::Inst* i) {
    return i->op == IR::Op::Call && i->callee && i->callee->is_runtime
        && (i->callee->name == "setjmp" || i->callee->name == "sigsetjmp");
}

}
