// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once

#include "support/containers.h"

namespace Ftl {

struct Type;
struct Func;

struct ConvSeq {
    enum Kind : u8 { Bad, Standard, User, Ambiguous, Ellipsis };
    enum Rank : u8 { Exact, Promotion, Conversion };

    Kind kind = Bad;
    Rank rank = Exact;
    Rank second = Exact;
    bool qual = false;
    bool ref = false;
    bool rref = false;
    bool arg_rvalue = false;
    bool implicit_obj = false;
    bool func_lvalue = false;
    u8 ref_cv = 0;
    u8 qual_cv = 0;
    bool to_init_list = false;
    bool arr_unknown = false;
    bool ptr_to_bool = false;
    bool enum_to_underlying = false;
    bool to_void_ptr = false;
    bool derived_to_base : 1 = false;
    bool mem_ptr : 1 = false;
    bool fp_conv : 1 = false;
    bool fp_down : 1 = false;
    i32 arr_n = -1;
    Type* arr_elem = nullptr;
    Type* from = nullptr;
    Type* to = nullptr;
    Func* user = nullptr;

    bool viable() const { return kind != Bad; }
};
static_assert(sizeof(ConvSeq) == (sizeof(void*) == 8 ? 56 : 40));

}
