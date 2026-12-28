// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/ast.h"
#include "ir/ir.h"

namespace Ftl::IR {

struct UndefinedUse {
    Func* fn;
    Func* user;
    Function* irf;
};

struct LowerOptions {
    bool lifetime_marks = false;
    bool strict_aliasing = false;
    bool debug = false;
    bool debug_vars = false;
    bool call_scan = false;
    bool link = false;
    const Vec<String>* units = nullptr;
    UnorderedSet<const Func*>* reached = nullptr;
    Vec<UndefinedUse>* undefined = nullptr;
};

[[noreturn]] void report_undefined(Program& prog, const Vec<UndefinedUse>& undefined, const Vec<String>* units);

[[nodiscard]] Module lower(Program& prog, const LowerOptions& opts);

}
