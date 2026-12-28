// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "ir/ir.h"

namespace Ftl::IR::Facts {

extern bool on;
void inlined(const Function& f, const Function& g, const Inst* c);
void not_inlined(const Function& f, const Function& g, const Inst* c, const char* why);
struct SizeRefusal {
    u32 callee, caller, caller_cap, limit, cold_limit;
    bool recursive, cold_site, in_loop;
};
void not_inlined(const Function& f, const Function& g, const Inst* c, const SizeRefusal& r);
void loops_seen(const Function& f);
void vectorized(const Function& f, const Block* header, const char* how);
void not_vectorized(const Function& f, const Block* header, const char* by, const char* why, const Inst* at);
void optimized(const Module& m, const Function& f);

}
