// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_HOB(OP, N) \
  __ftl_hd __FTL_HO operator OP(__FTL_HO a, __FTL_HO b) { return __FTL_HN(N)(a, b); } \
  __ftl_hd __FTL_HO& operator OP##=(__FTL_HO& a, __FTL_HO b) { return a = __FTL_HN(N)(a, b); }
__FTL_HOB(+, add) __FTL_HOB(-, sub) __FTL_HOB(*, mul) __FTL_HOB(/, div)
#undef __FTL_HOB
__ftl_hd __FTL_HO operator+(__FTL_HO a) { return a; }
__ftl_hd __FTL_HO operator-(__FTL_HO a) { return __FTL_HN(neg)(a); }
#define __FTL_HOS(OP) \
  __ftl_hd __FTL_HO& operator OP##OP(__FTL_HO& a) { return a OP##= __FTL_HO(1.0f); } \
  __ftl_hd __FTL_HO operator OP##OP(__FTL_HO& a, int) { \
    const __FTL_HO old = a; \
    return OP##OP a, old; \
  }
__FTL_HOS(+) __FTL_HOS(-)
#undef __FTL_HOS
#define __FTL_HOC(OP, N) \
  __ftl_hd bool operator OP(__FTL_HO a, __FTL_HO b) { return __FTL_HNB(N)(a, b); }
__FTL_HOC(==, eq) __FTL_HOC(!=, neu) __FTL_HOC(<, lt) __FTL_HOC(<=, le) __FTL_HOC(>, gt) __FTL_HOC(>=, ge)
#undef __FTL_HOC
#undef __FTL_HO
#undef __FTL_HN
#undef __FTL_HNB
