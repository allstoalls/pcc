// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include "front/lexer.h"

namespace Ftl::OpenMP {

inline constexpr bool supported = target_is_x64 && target_os_linux;
inline constexpr const char *headers = "/__ftlc__/openmp/include/", *library = "/__ftlc__/openmp/openmp.cpp";

inline constexpr StringView directive_name = "__ftl_omp_directive";
inline constexpr StringView enabled_macro = "__FTL_OPENMP__";
enum : u8 {
    SufTeam = 1,
    SufTask = 2,
    SufElement = 1,
    SufSource = 2,
    SufCopy = 1,
    SufThreadPrivate = 8,
    SufAddress = 1,
};

inline constexpr StringView threadprivate_check = "__builtin_omp_threadprivate";
inline bool threadprivate_used = false;

void rewrite_tokens(LexResult& lx, usize from, bool cxx, const Vec<u8>* unit_langs);

}
