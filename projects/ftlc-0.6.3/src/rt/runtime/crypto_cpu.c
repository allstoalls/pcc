// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_CPU_KNOWN 1
#define __FTL_CPU_SHA 2
#define __FTL_CPU_AES 4
#define __FTL_CPU_AVX 8
#define __FTL_CPU_VAES 16
#define __FTL_CPU_AVX2 32
#define __FTL_CPU_SCALAR 64
#define __FTL_CPU_BMI2 128
#define __FTL_CPU_ADX 256
#define __FTL_CPU_AVX512 512
static int __ftl_cpu;
__attribute__((noinline)) int __ftl_cpu_detect(void) {
  int has = __FTL_CPU_KNOWN;
#if defined(__x86_64__)
  unsigned a, b, c, d, top, b7 = 0, c7 = 0, os = 0;
  __asm__("cpuid" : "=a"(top), "=b"(b), "=c"(c), "=d"(d) : "a"(0), "c"(0));
  if (top >= 7) __asm__("cpuid" : "=a"(a), "=b"(b7), "=c"(c7), "=d"(d) : "a"(7), "c"(0));
  __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(1), "c"(0));
  if (c >> 27 & 1) __asm__("xgetbv" : "=a"(os), "=d"(d) : "c"(0));
  if ((c >> 9 & 1) && (c >> 19 & 1)) {
    if (b7 >> 29 & 1) has |= __FTL_CPU_SHA;
    if ((c >> 25 & 1) && (c >> 1 & 1)) has |= __FTL_CPU_AES;
  }
  if ((b7 >> 8 & 1) && (b7 >> 3 & 1)) has |= b7 >> 19 & 1 ? __FTL_CPU_BMI2 | __FTL_CPU_ADX : __FTL_CPU_BMI2;
  if (!(c >> 9 & 1)) has |= __FTL_CPU_SCALAR;
  if ((os & 6) == 6 && (c >> 28 & 1)) {
    has |= b7 >> 5 & 1 ? __FTL_CPU_AVX | __FTL_CPU_AVX2 : __FTL_CPU_AVX;
    if ((has & __FTL_CPU_AES) && (b7 >> 5 & 1) && (c7 >> 9 & 1) && (c7 >> 10 & 1)) has |= __FTL_CPU_VAES;
    if ((os & 0xE0) == 0xE0 && (b7 & 0xC0230000) == 0xC0230000) has |= __FTL_CPU_AVX512;
  }
#elif defined(__aarch64__) && defined(__APPLE__)
  has |= __FTL_CPU_SHA | __FTL_CPU_AES;
#elif defined(__aarch64__)
  unsigned long cap = __ftl_auxval(16);
  if ((cap >> 3 & 1) && (cap >> 4 & 1)) has |= __FTL_CPU_AES;
  if (cap >> 6 & 1) has |= __FTL_CPU_SHA;
#endif
  return __ftl_cpu = has;
}
#define __FTL_CPU_HAS(what) ((__ftl_cpu ? __ftl_cpu : __ftl_cpu_detect()) & (what))
