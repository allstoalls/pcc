// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_FENV(op, p) __builtin_ftl_asm(22 | (op) << 8, 0, (p))
int fegetround(void) {
  unsigned c;
  __FTL_FENV(2, &c);
  return (int)(c & 0xc00000);
}
int fesetround(int r) {
  unsigned c;
  if (r & ~0xc00000) return 1;
  __FTL_FENV(2, &c);
  c = (c & ~0xc00000u) | (unsigned)r;
  __FTL_FENV(3, &c);
  return 0;
}
int fetestexcept(int e) {
  unsigned s;
  __FTL_FENV(0, &s);
  return (int)(s & (unsigned)e & 0x1f);
}
int feclearexcept(int e) {
  unsigned s;
  __FTL_FENV(0, &s);
  s &= ~((unsigned)e & 0x1f);
  __FTL_FENV(1, &s);
  return 0;
}
int feraiseexcept(int e) {
  unsigned s;
  __FTL_FENV(0, &s);
  s |= (unsigned)e & 0x1f;
  __FTL_FENV(1, &s);
  return 0;
}
int fegetenv(fenv_t* e) {
  __FTL_FENV(2, &e->__fpcr);
  __FTL_FENV(0, &e->__fpsr);
  return 0;
}
int fesetenv(const fenv_t* e) {
  unsigned c, s;
  __FTL_FENV(2, &c);
  __FTL_FENV(0, &s);
  if (e == (const fenv_t*)-1L) {
    c &= ~(0xc00000u | 0x9f00u);
    s &= ~0x1fu;
  } else {
    c = (c & ~(0xc00000u | 0x9f00u)) | (e->__fpcr & 0xc00000u);
    s = (s & ~0x1fu) | (e->__fpsr & 0x1f);
  }
  __FTL_FENV(3, &c);
  __FTL_FENV(1, &s);
  return 0;
}
int feholdexcept(fenv_t* e) {
  unsigned s;
  fegetenv(e);
  s = e->__fpsr & ~0x1fu;
  __FTL_FENV(1, &s);
  return 0;
}
int fegetexcept(void) { return 0; }
int feenableexcept(int e) { return e & 0x1f ? -1 : 0; }
int fedisableexcept(int e) {
  (void)e;
  return 0;
}
static int __ftl_fma_check(void) { return __ftl_fma_hw = 2; }
static unsigned long __ftl_hwcap(void) { return __ftl_auxval(16); }
int __builtin_cpu_supports(const char* f) {
  static const char* const names[] = {"fp", "simd", "aes", "pmull", "sha1", "sha2", "crc", "lse", "fp16", "rdm",
    "jscvt", "fcma", "rcpc", "dpb", "sha3", "sm4", "dotprod", "sve", "fp16fml", "dit", "flagm", "ssbs", "sb", 0};
  static const unsigned char bits[] = {0, 1, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 17, 19, 20, 22, 23, 24, 27, 28,
    29};
  for (int i = 0; names[i]; i++)
    if (!strcmp(names[i], f)) return (int)(__ftl_hwcap() >> bits[i] & 1);
  return 0;
}
int __builtin_cpu_is(const char* name) { return 0; }
