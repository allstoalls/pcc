// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

void __builtin_ftl_vop(long enc, void* d, const void* a, const void* b);
void __builtin_ftl_vsplat(long lanes, void* d, long x);
void __builtin_ftl_vsplatf(long lanes, void* d, double x);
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
#if defined(__linux__)
void __clear_cache(void* begin, void* end) { __builtin_ftl_asm(34, begin, end); }
#endif
void __builtin_ftl_vmov(void* d, const void* s);
long __builtin_ftl_vtoint(long kind, const void* a);
typedef struct { long v[2]; } __ftl_q;
#define __FTL_VOP(name, code) \
  static inline __ftl_q name(__ftl_q a, __ftl_q b) { \
    __builtin_ftl_vop(code | 0x2400000000L, &a, &a, &b); \
    return a; \
  }
__FTL_VOP(__ftl_eq1, 0x91) __FTL_VOP(__ftl_eq4, 0xd1) __FTL_VOP(__ftl_eq8, 0xf1) __FTL_VOP(__ftl_sub1, 0x90)
__FTL_VOP(__ftl_or, 0x43) __FTL_VOP(__ftl_and, 0x03) __FTL_VOP(__ftl_xor, 0x83) __FTL_VOP(__ftl_maxp, 0x94) __FTL_VOP(__ftl_shrn4, 0x4030e)
static inline __ftl_q __ftl_load(const void* p) {
  __ftl_q v;
  __builtin_ftl_vmov(&v, p);
  return v;
}
static inline __ftl_q __ftl_splat(unsigned c) {
  __ftl_q v;
  __builtin_ftl_vsplat(4, &v, (long)(c * 0x01010101u));
  return v;
}
static inline unsigned long __ftl_nibbles(__ftl_q m) {
  m = __ftl_shrn4(m, m);
  return (unsigned long)__builtin_ftl_vtoint(3, &m);
}
static inline int __ftl_any(__ftl_q m) {
  m = __ftl_maxp(m, m);
  return __builtin_ftl_vtoint(3, &m) != 0;
}
static inline long __ftl_first(unsigned long m) { return __builtin_ctzl(m) >> 2; }
static inline long __ftl_final(unsigned long m) { return 15 - (__builtin_clzl(m) >> 2); }
static inline __ftl_q __ftl_hits(const char* p, int n, __ftl_q a, __ftl_q b, __ftl_q c, __ftl_q d) {
  __ftl_q v = __ftl_load(p), r = __ftl_eq1(v, a);
  if (n > 1) r = __ftl_or(r, __ftl_eq1(v, b));
  if (n > 2) r = __ftl_or(r, __ftl_or(__ftl_eq1(v, c), __ftl_eq1(v, d)));
  return r;
}
#define __FTL_SET const __ftl_q a = __ftl_splat(set & 255), b = __ftl_splat(set >> 8 & 255), c = __ftl_splat(set >> 16 & 255), d = __ftl_splat(set >> 24);
#define __FTL_HITS(p) __ftl_hits(p, n, a, b, c, d)
#define __FTL_NONE64(p) \
  !__ftl_any(__ftl_or(__ftl_or(__FTL_HITS(p), __FTL_HITS((p) + 16)), __ftl_or(__FTL_HITS((p) + 32), __FTL_HITS((p) + 48))))
static inline char* __ftl_scan(const char* s, int ends, const char* end, unsigned set, int n) {
  __FTL_SET
  const char* p = (const char*)((unsigned long)s & ~15UL);
  unsigned long m = __ftl_nibbles(__FTL_HITS(p)) >> ((unsigned long)s * 4 & 63);
  if (m) {
    p = s + __ftl_first(m);
    return ends && p >= end ? 0 : (char*)p;
  }
  do {
    p += 16;
    if (!((unsigned long)p & 63))
      while ((!ends || (p < end && end - p >= 64)) && __FTL_NONE64(p)) p += 64;
    if (ends && p >= end) return 0;
    m = __ftl_nibbles(__FTL_HITS(p));
  } while (!m);
  p += __ftl_first(m);
  return ends && p >= end ? 0 : (char*)p;
}
static inline char* __ftl_scan_back(const char* s, const char* e, unsigned set, int n) {
  __FTL_SET
  const char* p = (const char*)((unsigned long)(e - 1) & ~15UL);
  unsigned long m = __ftl_nibbles(__FTL_HITS(p)) << ((unsigned long)-(long)e * 4 & 63);
  if (m) {
    p = e - 16 + __ftl_final(m);
    return p < s ? 0 : (char*)p;
  }
  do {
    if (p <= s) return 0;
    if (!((unsigned long)p & 63))
      while (p - s >= 64 && __FTL_NONE64(p - 64)) p -= 64;
    if (p <= s) return 0;
    p -= 16, m = __ftl_nibbles(__FTL_HITS(p));
  } while (!m);
  p += __ftl_final(m);
  return p < s ? 0 : (char*)p;
}
__attribute__((noinline, pure)) unsigned long strlen(const char* s) { return (unsigned long)(__ftl_scan(s, 0, 0, 0, 1) - s); }
__attribute__((noinline, pure)) void* rawmemchr(const void* s, int c) { return __ftl_scan((const char*)s, 0, 0, (unsigned char)c, 1); }
__attribute__((noinline)) char* strchrnul(const char* s, int c) { return __ftl_scan(s, 0, 0, (unsigned char)c, 2); }
__attribute__((noinline, pure)) void* memchr(const void* s, int c, unsigned long n) {
  const char *p = (const char*)s, *e = n > ~(unsigned long)p ? (const char*)~0UL : p + n;
  return n ? __ftl_scan(p, 1, e, (unsigned char)c, 1) : 0;
}
__attribute__((noinline, pure)) void* memrchr(const void* s, int c, unsigned long n) {
  return n ? __ftl_scan_back((const char*)s, (const char*)s + n, (unsigned char)c, 1) : 0;
}
__attribute__((noinline)) long __ftl_find_any4(const char* h, long pos, long n, unsigned set) {
  const char* r = pos < n ? __ftl_scan(h + pos, 1, h + n, set, 4) : 0;
  return r ? r - h : -1;
}
__attribute__((noinline)) long __ftl_rfind_any4(const char* h, long pos, unsigned set) {
  const char* r = pos >= 0 ? __ftl_scan_back(h, h + pos + 1, set, 4) : 0;
  return r ? r - h : -1;
}
__attribute__((noinline, pure)) char* strrchr(const char* s, int c) {
  const __ftl_q k = __ftl_splat((unsigned char)c), zero = __ftl_splat(0);
  const char *p = (const char*)((unsigned long)s & ~15UL), *q = p;
  unsigned long last = 0, at, end, in = ~0UL << ((unsigned long)s * 4 & 63);
  __ftl_q v = __ftl_load(p);
  for (;; in = ~0UL) {
    at = __ftl_nibbles(__ftl_eq1(v, k)) & in, end = __ftl_nibbles(__ftl_eq1(v, zero)) & in;
    if (end) break;
    if (at) last = at, q = p;
    do v = __ftl_load(p += 16);
    while (!__ftl_any(__ftl_or(__ftl_eq1(v, k), __ftl_eq1(v, zero))));
  }
  at &= end ^ (end - 1);
  if (at) last = at, q = p;
  return last ? (char*)q + __ftl_final(last) : 0;
}
__attribute__((noinline)) long __ftl_mismatch32(const char* x, const char* y, long n) {
  long i = 0;
  if (n < 16) {
    if (n >= 8) {
      unsigned long d = __ftl_word(x) ^ __ftl_word(y);
      if (!d) i = n - 8, d = __ftl_word(x + i) ^ __ftl_word(y + i);
      return d ? i + (__builtin_ctzl(d) >> 3) : n;
    }
    while (i < n && x[i] == y[i]) i++;
    return i;
  }
#define __FTL_DIFFER(k) __ftl_xor(__ftl_load(x + i + k), __ftl_load(y + i + k))
  while (n - i >= 64 && !__ftl_any(__ftl_or(__ftl_or(__FTL_DIFFER(0), __FTL_DIFFER(16)), __ftl_or(__FTL_DIFFER(32), __FTL_DIFFER(48))))) i += 64;
  for (; i < n; i += 16) {
    if (i > n - 16) i = n - 16;
    unsigned long m = ~__ftl_nibbles(__ftl_eq1(__ftl_load(x + i), __ftl_load(y + i)));
    if (m) return i + __ftl_first(m);
  }
  return n;
}
static inline int __ftl_compare(const char* a, const char* b, int ends, unsigned long n) {
  const __ftl_q zero = __ftl_splat(0);
  for (unsigned long i = 0, stop = n && (((unsigned long)a | (unsigned long)b) & 4095) <= 4080 ? 16 : 0;;) {
    for (; i < stop; i += 16) {
      __ftl_q v = __ftl_load(a + i);
      unsigned long m = __ftl_nibbles(__ftl_eq1(__ftl_and(v, __ftl_eq1(v, __ftl_load(b + i))), zero));
      if (m) return i += (unsigned long)__ftl_first(m), ends && i >= n ? 0 : (unsigned char)a[i] - (unsigned char)b[i];
    }
    if (ends && i >= n) return 0;
    unsigned long x = (unsigned long)(a + i) & 4095, y = (unsigned long)(b + i) & 4095, room = 4096 - (x > y ? x : y);
    stop = i + (room & ~15UL);
    if (ends && stop > n) stop = n;
    if (stop > i) continue;
    if (!a[i] || a[i] != b[i]) return (unsigned char)a[i] - (unsigned char)b[i];
    i++;
  }
}
__attribute__((noinline, pure)) int strncmp(const char* a, const char* b, unsigned long n) { return __ftl_compare(a, b, 1, n); }
__attribute__((noinline, pure)) int __ftl_strcmp_rest(const char* a, const char* b) { return __ftl_compare(a, b, 0, 1); }
#define __FTL_FIND(name, T, eq) \
  __attribute__((noinline)) const T* name(const T* p, const T* e, T v) { \
    __ftl_q k; \
    __builtin_ftl_vsplat(sizeof(T), &k, (long)v); \
    const long step = 16 / sizeof(T); \
    for (; e - p >= 4 * step; p += 4 * step) \
      if (__ftl_any(__ftl_or(__ftl_or(eq(__ftl_load(p), k), eq(__ftl_load(p + step), k)), \
                             __ftl_or(eq(__ftl_load(p + 2 * step), k), eq(__ftl_load(p + 3 * step), k))))) break; \
    for (; e - p >= step; p += step) { \
      unsigned long m = __ftl_nibbles(eq(__ftl_load(p), k)); \
      if (m) return p + __ftl_first(m) / sizeof(T); \
    } \
    while (p != e && *p != v) p++; \
    return p; \
  }
__FTL_FIND(__ftl_find_u32, unsigned, __ftl_eq4)
__FTL_FIND(__ftl_find_u64, unsigned long, __ftl_eq8)
__attribute__((noinline)) long __ftl_count_bytes(const void* s, int c, unsigned long n) {
  const __ftl_q k = __ftl_splat((unsigned char)c);
  const unsigned char* p = (const unsigned char*)s;
  long total = 0;
  while (n >= 16) {
    __ftl_q sum = __ftl_splat(0);
    for (const unsigned char* e = p + (n < 4080 ? n & ~15UL : 4080); p != e; p += 16, n -= 16) sum = __ftl_sub1(sum, __ftl_eq1(__ftl_load(p), k));
    for (int j = 0; j < 2; j++) {
      unsigned long x = (unsigned long)sum.v[j], low = 0x00ff00ff00ff00ffUL;
      total += (long)(((x & low) + (x >> 8 & low)) * 0x0001000100010001UL >> 48);
    }
  }
  for (; n; n--) total += *p++ == (unsigned char)c;
  return total;
}
__attribute__((noinline)) long __ftl_find_pair(const char* h, long i, long last, int c0, int c1, const char* t) {
  const __ftl_q a = __ftl_splat((unsigned char)c0), b = __ftl_splat((unsigned char)c1);
#define __FTL_PAIR(i) __ftl_and(__ftl_eq1(__ftl_load(h + (i)), a), __ftl_eq1(__ftl_load(t + (i)), b))
  while (last - i >= 31 && !__ftl_any(__ftl_or(__FTL_PAIR(i), __FTL_PAIR(i + 16)))) i += 32;
  while (i <= last) {
    long at = i < last - 15 ? i : last - 15;
    unsigned long m = __ftl_nibbles(__FTL_PAIR(at)) >> ((i - at) * 4);
    if (m) return i + __ftl_first(m);
    i = at + 16;
  }
  return -1;
}
