// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "device_functions.h"

__FTL_PTX(unsigned, __ftl_shfl_idx, (unsigned v, unsigned b, unsigned c, unsigned m),
          "shfl.sync.idx.b32 %0, %1, %2, %3, %4;")
__FTL_PTX(unsigned, __ftl_shfl_up, (unsigned v, unsigned b, unsigned c, unsigned m),
          "shfl.sync.up.b32 %0, %1, %2, %3, %4;")
__FTL_PTX(unsigned, __ftl_shfl_down, (unsigned v, unsigned b, unsigned c, unsigned m),
          "shfl.sync.down.b32 %0, %1, %2, %3, %4;")
__FTL_PTX(unsigned, __ftl_shfl_xor, (unsigned v, unsigned b, unsigned c, unsigned m),
          "shfl.sync.bfly.b32 %0, %1, %2, %3, %4;")
#define __FTL_SHFL32(NAME, OP, ARG, BOUND, T) \
  __ftl_d T NAME##_sync(unsigned mask, T v, ARG a, int width = 32) { \
    const unsigned c = (unsigned)(32 - width) << 8 | BOUND; \
    return __builtin_bit_cast(T, OP(__builtin_bit_cast(unsigned, v), (unsigned)a, c, mask)); \
  } \
  __ftl_d T NAME(T v, ARG a, int width = 32) { return NAME##_sync(__activemask(), v, a, width); }
#define __FTL_SHFL64(NAME, OP, ARG, BOUND, T) \
  __ftl_d T NAME##_sync(unsigned mask, T v, ARG a, int width = 32) { \
    const unsigned c = (unsigned)(32 - width) << 8 | BOUND; \
    const unsigned long long u = __builtin_bit_cast(unsigned long long, v); \
    const unsigned lo = OP((unsigned)u, (unsigned)a, c, mask), hi = OP((unsigned)(u >> 32), (unsigned)a, c, mask); \
    return __builtin_bit_cast(T, (unsigned long long)hi << 32 | lo); \
  } \
  __ftl_d T NAME(T v, ARG a, int width = 32) { return NAME##_sync(__activemask(), v, a, width); }
#define __FTL_SHFL(NAME, OP, ARG, BOUND) \
  __FTL_SHFL32(NAME, OP, ARG, BOUND, int) __FTL_SHFL32(NAME, OP, ARG, BOUND, unsigned) \
  __FTL_SHFL64(NAME, OP, ARG, BOUND, long) __FTL_SHFL64(NAME, OP, ARG, BOUND, unsigned long) \
  __FTL_SHFL64(NAME, OP, ARG, BOUND, long long) __FTL_SHFL64(NAME, OP, ARG, BOUND, unsigned long long) \
  __FTL_SHFL32(NAME, OP, ARG, BOUND, float) __FTL_SHFL64(NAME, OP, ARG, BOUND, double)
__FTL_SHFL(__shfl, __ftl_shfl_idx, int, 31)
__FTL_SHFL(__shfl_up, __ftl_shfl_up, unsigned, 0)
__FTL_SHFL(__shfl_down, __ftl_shfl_down, unsigned, 31)
__FTL_SHFL(__shfl_xor, __ftl_shfl_xor, int, 31)
#undef __FTL_SHFL
#undef __FTL_SHFL32
#undef __FTL_SHFL64

__FTL_PTX(unsigned, __ftl_match_any32, (unsigned m, unsigned v), "match.any.sync.b32 %0, %2, %1;")
__FTL_PTX(unsigned, __ftl_match_any64, (unsigned m, unsigned long long v), "match.any.sync.b64 %0, %2, %1;")
__FTL_PTX(unsigned, __ftl_match_all32, (unsigned m, unsigned v), "{ .reg .pred p; match.all.sync.b32 %0|p, %2, %1; }")
__FTL_PTX(unsigned, __ftl_match_all64, (unsigned m, unsigned long long v),
          "{ .reg .pred p; match.all.sync.b64 %0|p, %2, %1; }")
#define __FTL_MATCH(T, N, U) \
  __ftl_d unsigned __match_any_sync(unsigned m, T v) { return __ftl_match_any##N(m, __builtin_bit_cast(U, v)); } \
  __ftl_d unsigned __match_all_sync(unsigned m, T v, int* pred) { \
    unsigned r = __ftl_match_all##N(m, __builtin_bit_cast(U, v)); \
    *pred = r != 0; \
    return r; \
  }
__FTL_MATCH(int, 32, unsigned) __FTL_MATCH(unsigned, 32, unsigned) __FTL_MATCH(float, 32, unsigned)
__FTL_MATCH(long, 64, unsigned long long) __FTL_MATCH(unsigned long, 64, unsigned long long)
__FTL_MATCH(long long, 64, unsigned long long) __FTL_MATCH(unsigned long long, 64, unsigned long long)
__FTL_MATCH(double, 64, unsigned long long)
#undef __FTL_MATCH

#define __FTL_REDUX(NAME, T, OP) \
  __FTL_PTX(T, __ftl_##NAME##_##T, (unsigned m, T v), "redux.sync." OP " %0, %2, %1;") \
  __ftl_d T __##NAME##_sync(unsigned m, T v) { return __ftl_##NAME##_##T(m, v); }
__FTL_REDUX(reduce_add, int, "add.s32")
__FTL_REDUX(reduce_add, unsigned, "add.u32")
__FTL_REDUX(reduce_min, int, "min.s32")
__FTL_REDUX(reduce_min, unsigned, "min.u32")
__FTL_REDUX(reduce_max, int, "max.s32")
__FTL_REDUX(reduce_max, unsigned, "max.u32")
__FTL_REDUX(reduce_and, unsigned, "and.b32")
__FTL_REDUX(reduce_or, unsigned, "or.b32")
__FTL_REDUX(reduce_xor, unsigned, "xor.b32")
#undef __FTL_REDUX
