// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if __FTL_HCMP
#define __FTL_HCF(C, TEST) \
  __ftl_hd bool __ftl_cmp_##C(__FTL_HT a, __FTL_HT b) { return __FTL_HP(_##C)(a.__x, b.__x); } \
  __ftl_hd __FTL_HT2 __ftl_cmp2_##C(__FTL_HT2 a, __FTL_HT2 b) { \
    return __FTL_HU(__FTL_HP(2_##C)(__ftl_pack(a), __ftl_pack(b))); \
  } \
  __ftl_hd unsigned __ftl_cmpm_##C(__FTL_HT2 a, __FTL_HT2 b) { return __FTL_HP(m_##C)(__ftl_pack(a), __ftl_pack(b)); } \
  __ftl_hd bool __ftl_cmpb_##C(__FTL_HT2 a, __FTL_HT2 b) { return __FTL_HP(b_##C)(__ftl_pack(a), __ftl_pack(b)); }
#else
#define __FTL_HCF(C, TEST) \
  __ftl_hd bool __ftl_cmp_##C(__FTL_HT p, __FTL_HT q) { \
    const float a = __FTL_HF(p), b = __FTL_HF(q); \
    return TEST; \
  } \
  __ftl_hd __FTL_HT2 __ftl_cmp2_##C(__FTL_HT2 a, __FTL_HT2 b) { \
    return __FTL_HU((__ftl_cmp_##C(a.x, b.x) ? __FTL_H1 : 0u) | (__ftl_cmp_##C(a.y, b.y) ? __FTL_H1 << 16 : 0u)); \
  } \
  __ftl_hd unsigned __ftl_cmpm_##C(__FTL_HT2 a, __FTL_HT2 b) { \
    return (__ftl_cmp_##C(a.x, b.x) ? 0xffffu : 0u) | (__ftl_cmp_##C(a.y, b.y) ? 0xffff0000u : 0u); \
  } \
  __ftl_hd bool __ftl_cmpb_##C(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmp_##C(a.x, b.x) & __ftl_cmp_##C(a.y, b.y); }
#endif
__FTL_HCF(eq, a == b)
__FTL_HCF(ne, a < b || a > b)
__FTL_HCF(lt, a < b)
__FTL_HCF(le, a <= b)
__FTL_HCF(gt, a > b)
__FTL_HCF(ge, a >= b)
__FTL_HCF(equ, !(a < b || a > b))
__FTL_HCF(neu, a != b)
__FTL_HCF(ltu, !(a >= b))
__FTL_HCF(leu, !(a > b))
__FTL_HCF(gtu, !(a <= b))
__FTL_HCF(geu, !(a < b))
__FTL_HCF(nan, a != a || b != b)
#undef __FTL_HCF
#define __FTL_HC(C) \
  __ftl_hd bool __h##C(__FTL_HT a, __FTL_HT b) { return __ftl_cmp_##C(a, b); } \
  __ftl_hd bool __h##C##u(__FTL_HT a, __FTL_HT b) { return __ftl_cmp_##C##u(a, b); } \
  __ftl_hd __FTL_HT2 __h##C##2(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmp2_##C(a, b); } \
  __ftl_hd __FTL_HT2 __h##C##u2(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmp2_##C##u(a, b); } \
  __ftl_hd unsigned __h##C##2_mask(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmpm_##C(a, b); } \
  __ftl_hd unsigned __h##C##u2_mask(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmpm_##C##u(a, b); } \
  __ftl_hd bool __hb##C##2(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmpb_##C(a, b); } \
  __ftl_hd bool __hb##C##u2(__FTL_HT2 a, __FTL_HT2 b) { return __ftl_cmpb_##C##u(a, b); }
__FTL_HC(eq) __FTL_HC(ne) __FTL_HC(lt) __FTL_HC(le) __FTL_HC(gt) __FTL_HC(ge)
#undef __FTL_HC
__ftl_hd bool __hisnan(__FTL_HT a) { return __ftl_cmp_nan(a, a); }
__ftl_hd __FTL_HT2 __hisnan2(__FTL_HT2 a) { return __ftl_cmp2_nan(a, a); }
