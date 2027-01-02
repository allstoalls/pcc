// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

void __builtin_ftl_vop(long enc, void* d, const void* a, const void* b);
long __builtin_ftl_vtoint(long kind, const void* a);
void __builtin_ftl_vsplat(long lanes, void* d, long x);
void __builtin_ftl_vmov(void* d, const void* s);
struct __ftl_v16 { long long __ftl_v[2]; };
unsigned long __ftl_divlu(unsigned long u1, unsigned long u0, unsigned long v, unsigned long* r) {
  unsigned long q, rem;
  __asm__("divq %4" : "=a"(q), "=d"(rem) : "a"(u0), "d"(u1), "r"(v));
  *r = rem;
  return q;
}
void __builtin_ftl_ymov(void* d, const void* s);
struct __ftl_v32 { long long __ftl_vy[4]; };
int __ftl_eq16(const void* p, struct __ftl_v16* splat) {
  struct __ftl_v16 x;
  __builtin_ftl_vmov(&x, p);
  __builtin_ftl_vop(0x74, &x, &x, splat);
  return (int)__builtin_ftl_vtoint(0, &x);
}
unsigned __ftl_eq32(const void* p, struct __ftl_v32* splat) {
  struct __ftl_v32 x;
  __builtin_ftl_ymov(&x, p);
  __builtin_ftl_vop(0xE0008074L, &x, &x, splat);
  return (unsigned)__builtin_ftl_vtoint(16, &x);
}
unsigned __ftl_ends32(const char* h, long n, struct __ftl_v32* F, struct __ftl_v32* L) {
  struct __ftl_v32 x, y;
  __builtin_ftl_ymov(&x, h);
  __builtin_ftl_ymov(&y, h + n - 1);
  __builtin_ftl_vop(0xE0008074L, &x, &x, F);
  __builtin_ftl_vop(0xE0008074L, &y, &y, L);
  __builtin_ftl_vop(0xE00080DBL, &x, &x, &y);
  return (unsigned)__builtin_ftl_vtoint(16, &x);
}
__attribute__((noinline)) long __ftl_mismatch32(const char* x, const char* y, long n) {
  struct __ftl_v32 a, b, c, d, t;
  long i = 0;
  for (; i + 128 <= n; i += 128) {
    __builtin_ftl_ymov(&a, x + i);
    __builtin_ftl_ymov(&t, y + i);
    __builtin_ftl_vop(0xE0008074L, &a, &a, &t);
    __builtin_ftl_ymov(&b, x + i + 32);
    __builtin_ftl_ymov(&t, y + i + 32);
    __builtin_ftl_vop(0xE0008074L, &b, &b, &t);
    __builtin_ftl_ymov(&c, x + i + 64);
    __builtin_ftl_ymov(&t, y + i + 64);
    __builtin_ftl_vop(0xE0008074L, &c, &c, &t);
    __builtin_ftl_ymov(&d, x + i + 96);
    __builtin_ftl_ymov(&t, y + i + 96);
    __builtin_ftl_vop(0xE0008074L, &d, &d, &t);
    __builtin_ftl_vop(0xE00080DBL, &a, &a, &b);
    __builtin_ftl_vop(0xE00080DBL, &c, &c, &d);
    __builtin_ftl_vop(0xE00080DBL, &a, &a, &c);
    if ((unsigned)__builtin_ftl_vtoint(16, &a) != 0xffffffffu) break;
  }
  for (;; i += 32) {
    if (i + 32 > n) {
      if (i >= n) return n;
      i = n - 32;
    }
    __builtin_ftl_ymov(&a, x + i);
    __builtin_ftl_ymov(&t, y + i);
    __builtin_ftl_vop(0xE0008074L, &a, &a, &t);
    unsigned m = ~(unsigned)__builtin_ftl_vtoint(16, &a);
    if (m) return i + __builtin_ctz(m);
    if (i + 32 == n) return n;
  }
}
__attribute__((noinline)) void* __ftl_memchr32_tail(const char* p, int c, const char* e) {
  struct __ftl_v32 v, a, b, x, y, t, u;
  __builtin_ftl_vsplat(4 | 256, &v, (long)((unsigned char)c * 0x1010101u));
  unsigned long m;
  if ((unsigned long)p & 16) {
    struct __ftl_v16 w;
    __builtin_ftl_vsplat(4, &w, (long)((unsigned char)c * 0x1010101u));
    m = (unsigned)__ftl_eq16(p, &w);
    if (e - p < 16) m &= (1UL << (e - p)) - 1;
    if (m) return (char*)p + __builtin_ctzll(m);
    p += 16;
  }
  for (; ((unsigned long)p & 127) && p < e; p += 32) {
    m = __ftl_eq32(p, &v);
    if (e - p < 32) m &= (1UL << (e - p)) - 1;
    if (m) return (char*)p + __builtin_ctzll(m);
  }
  for (; p <= e - 128; p += 128) {
    __builtin_ftl_ymov(&a, p);
    __builtin_ftl_ymov(&b, p + 32);
    __builtin_ftl_ymov(&x, p + 64);
    __builtin_ftl_ymov(&y, p + 96);
    __builtin_ftl_vop(0xE0008074L, &a, &a, &v);
    __builtin_ftl_vop(0xE0008074L, &b, &b, &v);
    __builtin_ftl_vop(0xE0008074L, &x, &x, &v);
    __builtin_ftl_vop(0xE0008074L, &y, &y, &v);
    __builtin_ftl_vop(0xE00080EBL, &t, &a, &b);
    __builtin_ftl_vop(0xE00080EBL, &u, &x, &y);
    __builtin_ftl_vop(0xE00080EBL, &t, &t, &u);
    if (__builtin_ftl_vtoint(16, &t)) {
      m = (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &a) | (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &b) << 32;
      if (m) return (char*)p + __builtin_ctzll(m);
      m = (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &x) | (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &y) << 32;
      return (char*)p + 64 + __builtin_ctzll(m);
    }
  }
  for (; p < e; p += 32) {
    m = __ftl_eq32(p, &v);
    if (e - p < 32) m &= (1UL << (e - p)) - 1;
    if (m) return (char*)p + __builtin_ctzll(m);
  }
  return 0;
}
__attribute__((noinline)) const unsigned* __ftl_find_u32(const unsigned* p, const unsigned* e, unsigned v) {
  struct __ftl_v32 s, a, b, x, y;
  __builtin_ftl_vsplat(4 | 256, &s, (long)v);
  for (; e - p >= 32; p += 32) {
    __builtin_ftl_ymov(&a, p);
    __builtin_ftl_ymov(&b, p + 8);
    __builtin_ftl_ymov(&x, p + 16);
    __builtin_ftl_ymov(&y, p + 24);
    __builtin_ftl_vop(0xE0008076L, &a, &a, &s);
    __builtin_ftl_vop(0xE0008076L, &b, &b, &s);
    __builtin_ftl_vop(0xE0008076L, &x, &x, &s);
    __builtin_ftl_vop(0xE0008076L, &y, &y, &s);
    __builtin_ftl_vop(0xE00080EBL, &a, &a, &b);
    __builtin_ftl_vop(0xE00080EBL, &x, &x, &y);
    __builtin_ftl_vop(0xE00080EBL, &a, &a, &x);
    if (__builtin_ftl_vtoint(16, &a)) break;
  }
  while (p != e && *p != v) p++;
  return p;
}
unsigned __ftl_any32(const char* p, struct __ftl_v32* S) {
  struct __ftl_v32 x, t, u;
  __builtin_ftl_ymov(&x, p);
  __builtin_ftl_vop(0xE0008074L, &t, &x, &S[0]);
  __builtin_ftl_vop(0xE0008074L, &u, &x, &S[1]);
  __builtin_ftl_vop(0xE00080EBL, &t, &t, &u);
  __builtin_ftl_vop(0xE0008074L, &u, &x, &S[2]);
  __builtin_ftl_vop(0xE00080EBL, &t, &t, &u);
  __builtin_ftl_vop(0xE0008074L, &u, &x, &S[3]);
  __builtin_ftl_vop(0xE00080EBL, &t, &t, &u);
  return (unsigned)__builtin_ftl_vtoint(16, &t);
}
__attribute__((noinline)) long __ftl_find_any32(const char* h, long pos, long n, const char* set, long m) {
  struct __ftl_v32 S[4];
  for (int k = 0; k < 4; k++)
    __builtin_ftl_vsplat(4 | 256, &S[k], (long)((unsigned char)set[k < m ? k : m - 1] * 0x1010101u));
  const char* s = h + pos;
  const char* e = h + n;
  unsigned long off = (unsigned long)s & 31;
  const char* p = s - off;
  unsigned long b = (unsigned long)__ftl_any32(p, S) & (~0UL << off);
  for (;;) {
    if (e - p < 32) b &= (1UL << (e - p)) - 1;
    if (b) return p + __builtin_ctzll(b) - h;
    p += 32;
    if (p >= e) return -1;
    b = __ftl_any32(p, S);
  }
}
__attribute__((noinline)) long __ftl_rfind_any32(const char* h, long pos, const char* set, long m) {
  struct __ftl_v32 S[4];
  for (int k = 0; k < 4; k++)
    __builtin_ftl_vsplat(4 | 256, &S[k], (long)((unsigned char)set[k < m ? k : m - 1] * 0x1010101u));
  const char* e = h + pos;
  const char* p = (const char*)((unsigned long)e & ~31UL);
  unsigned long b = (unsigned long)__ftl_any32(p, S) & ((2UL << (e - p)) - 1);
  for (;;) {
    if (p < h) b &= ~0UL << (h - p);
    if (b) return p + (63 - __builtin_clzll(b)) - h;
    if (p <= h) return -1;
    p -= 32;
    b = __ftl_any32(p, S);
  }
}
void* memset(void* d, int c, unsigned long n) {
  char* p = (char*)d;
  unsigned long w = (unsigned long)(unsigned char)c * 0x0101010101010101UL;
  if (n >= 16) {
    struct __ftl_v16 v;
    __builtin_ftl_vsplat(8, &v, (long)w);
    unsigned long i = 0;
    for (; i + 64 <= n; i += 64) {
      __builtin_ftl_vmov(p + i, &v);
      __builtin_ftl_vmov(p + i + 16, &v);
      __builtin_ftl_vmov(p + i + 32, &v);
      __builtin_ftl_vmov(p + i + 48, &v);
    }
    for (; i + 16 <= n; i += 16) __builtin_ftl_vmov(p + i, &v);
    if (i < n) __builtin_ftl_vmov(p + n - 16, &v);
  } else if (n >= 8) {
    *(unsigned long*)p = w;
    *(unsigned long*)(p + n - 8) = w;
  } else if (n >= 4) {
    *(unsigned*)p = (unsigned)w;
    *(unsigned*)(p + n - 4) = (unsigned)w;
  } else {
    for (unsigned long i = 0; i < n; i++) p[i] = (char)c;
  }
  return d;
}
void* memcpy(void* d, const void* s, unsigned long n) {
  char* a = (char*)d;
  const char* b = (const char*)s;
  if (n >= 16) {
    struct __ftl_v16 x0, x1, x2, x3, last;
    __builtin_ftl_vmov(&last, b + n - 16);
    unsigned long i = 0;
    for (; i + 64 <= n; i += 64) {
      __builtin_ftl_vmov(&x0, b + i);
      __builtin_ftl_vmov(&x1, b + i + 16);
      __builtin_ftl_vmov(&x2, b + i + 32);
      __builtin_ftl_vmov(&x3, b + i + 48);
      __builtin_ftl_vmov(a + i, &x0);
      __builtin_ftl_vmov(a + i + 16, &x1);
      __builtin_ftl_vmov(a + i + 32, &x2);
      __builtin_ftl_vmov(a + i + 48, &x3);
    }
    for (; i + 16 <= n; i += 16) {
      __builtin_ftl_vmov(&x0, b + i);
      __builtin_ftl_vmov(a + i, &x0);
    }
    __builtin_ftl_vmov(a + n - 16, &last);
  } else if (n >= 8) {
    long x = *(const long*)b, y = *(const long*)(b + n - 8);
    *(long*)a = x;
    *(long*)(a + n - 8) = y;
  } else if (n >= 4) {
    int x = *(const int*)b, y = *(const int*)(b + n - 4);
    *(int*)a = x;
    *(int*)(a + n - 4) = y;
  } else {
    for (unsigned long i = 0; i < n; i++) a[i] = b[i];
  }
  return d;
}
__attribute__((pure)) unsigned long strlen(const char* s) {
//@cuda
  if (__builtin_ftl_device()) {
    const char* e = s;
    while (*e) e++;
    return e - s;
  }
//@end-cuda
  struct __ftl_v16 z;
  __builtin_ftl_vsplat(8, &z, 0);
  unsigned long a = (unsigned long)s;
  const char* p = (const char*)(a & ~15UL);
  unsigned m = (unsigned)__ftl_eq16(p, &z) >> (a & 15);
  if (m) return __builtin_ctz(m);
  for (p += 16;; p += 16) {
    int k = __ftl_eq16(p, &z);
    if (k) return p - s + __builtin_ctz((unsigned)k);
  }
}
unsigned long __ftl_wscan(const int* s, int c, int d, unsigned long n) {
//@cuda
  if (__builtin_ftl_device()) {
    unsigned long i = 0;
    while (i < n && s[i] != c && s[i] != d) i++;
    return i;
  }
//@end-cuda
  struct __ftl_v16 C, D, x, y;
  if (!n) return 0;
  __builtin_ftl_vsplat(4, &C, (long)c);
  __builtin_ftl_vsplat(4, &D, (long)d);
  const char* p = (const char*)((unsigned long)s & ~15UL);
  for (unsigned skip = (unsigned)((unsigned long)s & 15);; skip = 0) {
    __builtin_ftl_vmov(&x, p);
    __builtin_ftl_vop(0x76, &y, &x, &C);
    __builtin_ftl_vop(0x76, &x, &x, &D);
    __builtin_ftl_vop(0xEB, &x, &x, &y);
    unsigned m = (unsigned)__builtin_ftl_vtoint(0, &x) >> skip << skip;
    if (m) {
      unsigned long i = (unsigned long)(p + __builtin_ctz(m) - (const char*)s) >> 2;
      return i < n ? i : n;
    }
    p += 16;
    if ((unsigned long)(p - (const char*)s) >> 2 >= n) return n;
  }
}
unsigned long __ftl_wcopy(int* d, const int* s, unsigned long n) {
  struct __ftl_v16 x, y, z;
  __builtin_ftl_vsplat(8, &z, 0);
  unsigned long i = 0;
  while (n - i >= 4) {
    if (((unsigned long)(s + i) & 4095) > 4080) {
      if (!s[i]) return i;
      d[i] = s[i];
      i++;
      continue;
    }
    __builtin_ftl_vmov(&x, s + i);
    __builtin_ftl_vop(0x76, &y, &x, &z);
    if (__builtin_ftl_vtoint(0, &y)) return i;
    __builtin_ftl_vmov(d + i, &x);
    i += 4;
  }
  return i;
}
long __ftl_wcsdiff16(const int* a, const int* b) {
  struct __ftl_v16 x, y, z;
  __builtin_ftl_vmov(&x, a);
  __builtin_ftl_vmov(&y, b);
  __builtin_ftl_vsplat(8, &z, 0);
  __builtin_ftl_vop(0x76, &y, &y, &x);
  __builtin_ftl_vop(0x76, &z, &z, &x);
  return (long)(((unsigned)__builtin_ftl_vtoint(0, &y) ^ 0xffffu) | (unsigned)__builtin_ftl_vtoint(0, &z));
}
long __ftl_mismatch16(const char* x, const char* y, long n) {
  struct __ftl_v16 u, v;
  __builtin_ftl_vmov(&u, x);
  __builtin_ftl_vmov(&v, y);
  __builtin_ftl_vop(0x74, &u, &u, &v);
  return __builtin_ctz(~(unsigned)__builtin_ftl_vtoint(0, &u) | (1u << n));
}
long __ftl_find_linear(const char* h, const char* p, long n, long from, long last);
#define __FTL_FIND_BUDGET(j)                                                                \
  if ((work += n) > 256 * ((j) - from0) + 1048576) return __ftl_find_linear(h, p, n, j, last)
__attribute__((noinline)) long __ftl_find32_rest(const char* h, const char* p, long n, long from, long last) {
  struct __ftl_v32 F, L, a, b, c, d;
  long work = 0, from0 = from;
  long probe = n - 1;
  if (n >= 8 && p[probe] == p[0]) {
    const unsigned long diff = *(const unsigned long*)(p + n - 8) ^ ((unsigned char)p[0] * 0x0101010101010101UL);
    if (diff) probe -= __builtin_clzll(diff) >> 3;
  }
  const long check = n - 1 - (probe == n - 1);
  __builtin_ftl_vsplat(4 | 256, &F, (long)((unsigned char)p[0] * 0x1010101u));
  __builtin_ftl_vsplat(4 | 256, &L, (long)((unsigned char)p[probe] * 0x1010101u));
  long end = last + 1, i = from;
  unsigned m;
  for (;;) {
    long stop;
    if (i + 128 <= end) {
      __builtin_ftl_ymov(&a, h + i);
      __builtin_ftl_ymov(&b, h + i + 32);
      __builtin_ftl_ymov(&c, h + i + 64);
      __builtin_ftl_ymov(&d, h + i + 96);
      __builtin_ftl_vop(0xE0008074L, &a, &a, &F);
      __builtin_ftl_vop(0xE0008074L, &b, &b, &F);
      __builtin_ftl_vop(0xE0008074L, &c, &c, &F);
      __builtin_ftl_vop(0xE0008074L, &d, &d, &F);
      __builtin_ftl_vop(0xE00080EBL, &a, &a, &b);
      __builtin_ftl_vop(0xE00080EBL, &c, &c, &d);
      __builtin_ftl_vop(0xE00080EBL, &a, &a, &c);
      if (!__builtin_ftl_vtoint(16, &a)) {
        i += 128;
        continue;
      }
      stop = i + 128;
    } else if (i + 32 <= end) {
      stop = i + 32;
    } else {
      break;
    }
    for (; i < stop; i += 32) {
      for (m = __ftl_ends32(h + i, probe + 1, &F, &L); m; m &= m - 1) {
        long j = i + __builtin_ctz(m);
        __FTL_FIND_BUDGET(j);
        if (__ftl_memeq_mid(h + j + 1, p + 1, check)) return j;
      }
    }
  }
  if (i >= end) return -1;
  unsigned long q = (unsigned long)(h + i);
  if (((q ^ (q + (unsigned long)n + 30)) >> 12) == 0) {
    for (m = __ftl_ends32(h + i, probe + 1, &F, &L) & ((1u << (end - i)) - 1); m; m &= m - 1) {
      long j = i + __builtin_ctz(m);
      if (__ftl_memeq_mid(h + j + 1, p + 1, check)) return j;
    }
    return -1;
  }
  for (; i < end; i++)
    if (h[i] == p[0] && h[i + n - 1] == p[n - 1] && __ftl_memeq_mid(h + i + 1, p + 1, n - 2)) return i;
  return -1;
}
long __ftl_find32(const char* h, const char* p, long n, long from, long last) {
  if (n > 10) return __ftl_find32_rest(h, p, n, from, last);
  long end = last + 1;
  struct __ftl_v32 F, L;
  __builtin_ftl_vsplat(4 | 256, &F, (long)((unsigned char)p[0] * 0x1010101u));
  __builtin_ftl_vsplat(4 | 256, &L, (long)((unsigned char)p[n - 1] * 0x1010101u));
  for (int blk = 0; blk < 4; blk++) {
    unsigned long q = (unsigned long)(h + from);
    unsigned m;
    if (from + 32 <= end)
      m = __ftl_ends32(h + from, n, &F, &L);
    else if (((q ^ (q + (unsigned long)n + 30)) >> 12) == 0)
      m = __ftl_ends32(h + from, n, &F, &L) & ((1u << (end - from)) - 1);
    else
      return __ftl_find32_rest(h, p, n, from, last);
    for (; m; m &= m - 1) {
      long j = from + __builtin_ctz(m);
      if (__ftl_memeq_mid(h + j + 1, p + 1, n - 2)) return j;
    }
    from += 32;
    if (from >= end) return -1;
  }
  return __ftl_find32_rest(h, p, n, from, last);
}
long __ftl_find_swar(const char* h, const char* p, long n, long from, long last) {
//@cuda
  if (__builtin_ftl_device()) return __ftl_find_linear(h, p, n, from, last);
//@end-cuda
  if (__builtin_ftl_isa() & 256) return __ftl_find32(h, p, n, from, last);
  struct __ftl_v16 F, L, x, y;
  long work = 0, from0 = from;
  __builtin_ftl_vsplat(4, &F, (long)((unsigned char)p[0] * 0x1010101u));
  __builtin_ftl_vsplat(4, &L, (long)((unsigned char)p[n - 1] * 0x1010101u));
  long i = from;
  for (; i + 16 <= last + 1; i += 16) {
    __builtin_ftl_vmov(&x, h + i);
    __builtin_ftl_vmov(&y, h + i + n - 1);
    __builtin_ftl_vop(0x74, &x, &x, &F);
    __builtin_ftl_vop(0x74, &y, &y, &L);
    __builtin_ftl_vop(0xDB, &x, &x, &y);
    unsigned t = (unsigned)__builtin_ftl_vtoint(0, &x);
    if (!t) continue;
    work += (long)__builtin_popcount(t) * n;
    while (t) {
      long j = i + __builtin_ctz(t);
      long k = 1;
      while (k < n - 1 && h[j + k] == p[k]) k++;
      if (k >= n - 1) return j;
      t &= t - 1;
    }
    if (work > 256 * (i - from0) + 1048576) return __ftl_find_linear(h, p, n, i + 16, last);
  }
  for (; i <= last; i++) {
    i = __ftl_index_of(h, i, last + 1, p[0]);
    if (i < 0) return -1;
    long k = 1;
    while (k < n && h[i + k] == p[k]) k++;
    if (k == n) return i;
  }
  return -1;
}
long __ftl_strdiff16(const char* a, const char* b) {
  struct __ftl_v16 x, y, z;
  __builtin_ftl_vmov(&x, a);
  __builtin_ftl_vmov(&y, b);
  __builtin_ftl_vsplat(8, &z, 0);
  __builtin_ftl_vop(0x74, &y, &y, &x);
  __builtin_ftl_vop(0x74, &z, &z, &x);
  return (long)(((unsigned)__builtin_ftl_vtoint(0, &y) ^ 0xffffu) | (unsigned)__builtin_ftl_vtoint(0, &z));
}
long __ftl_strdiff32(const char* a, const char* b) {
  struct __ftl_v32 x, y, z;
  __builtin_ftl_ymov(&x, a);
  __builtin_ftl_ymov(&y, b);
  __builtin_ftl_vsplat(8 | 256, &z, 0);
  __builtin_ftl_vop(0xE0008074L, &y, &y, &x);
  __builtin_ftl_vop(0xE0008074L, &z, &z, &x);
  return (long)(~(unsigned)__builtin_ftl_vtoint(16, &y) | (unsigned)__builtin_ftl_vtoint(16, &z));
}
__attribute__((noinline)) char* __ftl_strchrnul32(const char* p, int c) {
  struct __ftl_v32 v, z, x, y, t, u;
  __builtin_ftl_vsplat(4 | 256, &v, (long)((unsigned char)c * 0x1010101u));
  __builtin_ftl_vsplat(8 | 256, &z, 0);
  if ((unsigned long)p & 16) p -= 16;
  if ((unsigned long)p & 32) {
    __builtin_ftl_ymov(&x, p);
    __builtin_ftl_vop(0xE0008074L, &t, &x, &v);
    __builtin_ftl_vop(0xE0008074L, &x, &x, &z);
    __builtin_ftl_vop(0xE00080EBL, &x, &x, &t);
    unsigned m = (unsigned)__builtin_ftl_vtoint(16, &x);
    if (m) return (char*)p + __builtin_ctz(m);
    p += 32;
  }
  for (;; p += 64) {
    __builtin_ftl_ymov(&x, p);
    __builtin_ftl_ymov(&y, p + 32);
    __builtin_ftl_vop(0xE0008074L, &t, &x, &v);
    __builtin_ftl_vop(0xE0008074L, &x, &x, &z);
    __builtin_ftl_vop(0xE00080EBL, &x, &x, &t);
    __builtin_ftl_vop(0xE0008074L, &u, &y, &v);
    __builtin_ftl_vop(0xE0008074L, &y, &y, &z);
    __builtin_ftl_vop(0xE00080EBL, &y, &y, &u);
    __builtin_ftl_vop(0xE00080EBL, &t, &x, &y);
    if (__builtin_ftl_vtoint(16, &t)) {
      unsigned long m = (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &x) | (unsigned long)(unsigned)__builtin_ftl_vtoint(16, &y) << 32;
      return (char*)p + __builtin_ctzll(m);
    }
  }
}
__attribute__((noinline)) char* strchrnul(const char* s, int c) {
//@cuda
  if (__builtin_ftl_device()) {
    while (*s && *s != (char)c) s++;
    return (char*)s;
  }
//@end-cuda
  struct __ftl_v16 v, z, x, y;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  __builtin_ftl_vsplat(8, &z, 0);
  unsigned long a = (unsigned long)s;
  const char* p = (const char*)(a & ~15UL);
  for (unsigned skip = (unsigned)(a & 15);; p += 16, skip = 0) {
    if ((__builtin_ftl_isa() & 256) && !skip && p - s >= 16) return __ftl_strchrnul32(p, c);
    __builtin_ftl_vmov(&x, p);
    __builtin_ftl_vop(0x74, &y, &x, &v);
    __builtin_ftl_vop(0x74, &x, &x, &z);
    __builtin_ftl_vop(0xEB, &x, &x, &y);
    unsigned m = (unsigned)__builtin_ftl_vtoint(0, &x) >> skip << skip;
    if (m) return (char*)p + __builtin_ctz(m);
  }
}
__attribute__((noinline)) char* __ftl_strrchr32(const char* p, int c, const char* r) {
  struct __ftl_v32 v, z, x, y, t;
  __builtin_ftl_vsplat(4 | 256, &v, (long)((unsigned char)c * 0x1010101u));
  __builtin_ftl_vsplat(8 | 256, &z, 0);
  if ((unsigned long)p & 16) p -= 16;
  for (;; p += 32) {
    __builtin_ftl_ymov(&x, p);
    __builtin_ftl_vop(0xE0008074L, &y, &x, &v);
    __builtin_ftl_vop(0xE0008074L, &x, &x, &z);
    __builtin_ftl_vop(0xE00080EBL, &t, &x, &y);
    if (!__builtin_ftl_vtoint(16, &t)) continue;
    unsigned m = (unsigned)__builtin_ftl_vtoint(16, &y), e = (unsigned)__builtin_ftl_vtoint(16, &x);
    if (e) m &= e ^ (e - 1);
    if (m) r = p + 31 - __builtin_clz(m);
    if (e) return (char*)r;
  }
}
__attribute__((noinline)) char* strrchr(const char* s, int c) {
//@cuda
  if (__builtin_ftl_device()) {
    const char* r = 0;
    do if (*s == (char)c) r = s;
    while (*s++);
    return (char*)r;
  }
//@end-cuda
  struct __ftl_v16 v, z, x, y;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  __builtin_ftl_vsplat(8, &z, 0);
  unsigned long a = (unsigned long)s;
  const char* p = (const char*)(a & ~15UL);
  const char* r = 0;
  for (unsigned skip = (unsigned)(a & 15);; p += 16, skip = 0) {
    if ((__builtin_ftl_isa() & 256) && p - s >= 64) return __ftl_strrchr32(p, c, r);
    __builtin_ftl_vmov(&x, p);
    __builtin_ftl_vop(0x74, &y, &x, &v);
    __builtin_ftl_vop(0x74, &x, &x, &z);
    unsigned m = (unsigned)__builtin_ftl_vtoint(0, &y) >> skip << skip;
    unsigned e = (unsigned)__builtin_ftl_vtoint(0, &x) >> skip << skip;
    if (e) {
      m &= (e ^ (e - 1));
      return m ? (char*)p + 31 - __builtin_clz(m) : (char*)r;
    }
    if (m) r = p + 31 - __builtin_clz(m);
  }
}
__attribute__((noinline)) unsigned long __ftl_span_table(const char* s, const char* a, int in, unsigned long n) {
  unsigned char stop[256];
  memset(stop, in, 256);
  for (; *a; a++) stop[(unsigned char)*a] = !in;
  stop[0] = 1;
  for (;; n += 4) {
    if (stop[(unsigned char)s[n]]) return n;
    if (stop[(unsigned char)s[n + 1]]) return n + 1;
    if (stop[(unsigned char)s[n + 2]]) return n + 2;
    if (stop[(unsigned char)s[n + 3]]) return n + 3;
  }
}
__attribute__((noinline)) unsigned long __ftl_span(const char* s, const char* a, int in) {
  int k = 0;
//@cuda
  while (k < (__builtin_ftl_device() ? 1 : 6) && a[k]) k++;
//@else
  while (k < 6 && a[k]) k++;
//@end-cuda
  if (in && !k) return 0;
//@cuda
  if (k + !in <= 5 && !__builtin_ftl_device()) {
//@else
  if (k + !in <= 5) {
//@end-cuda
    struct __ftl_v16 S[5], x, t, u;
    for (int j = 0; j < 5; j++) __builtin_ftl_vsplat(4, &S[j], (long)((unsigned char)(j < k ? a[j] : in ? a[0] : 0) * 0x1010101u));
    unsigned long ad = (unsigned long)s;
    const char* p = (const char*)(ad & ~15UL);
    for (unsigned skip = (unsigned)(ad & 15);; p += 16, skip = 0) {
      __builtin_ftl_vmov(&x, p);
      __builtin_ftl_vop(0x74, &t, &x, &S[0]);
      __builtin_ftl_vop(0x74, &u, &x, &S[1]);
      __builtin_ftl_vop(0xEB, &t, &t, &u);
      __builtin_ftl_vop(0x74, &u, &x, &S[2]);
      __builtin_ftl_vop(0xEB, &t, &t, &u);
      __builtin_ftl_vop(0x74, &u, &x, &S[3]);
      __builtin_ftl_vop(0xEB, &t, &t, &u);
      if (k + !in == 5) {
        __builtin_ftl_vop(0x74, &u, &x, &S[4]);
        __builtin_ftl_vop(0xEB, &t, &t, &u);
      }
      unsigned m = (unsigned)__builtin_ftl_vtoint(0, &t);
      if (in) m ^= 0xffffu;
      m = m >> skip << skip;
      if (m) return (unsigned long)(p + __builtin_ctz(m) - s);
    }
  }
  unsigned long ad = (unsigned long)a;
//@cuda
  if ((ad & 4095) <= 4080 && !__builtin_ftl_device()) {
//@else
  if ((ad & 4095) <= 4080) {
//@end-cuda
    struct __ftl_v16 A, v;
    __builtin_ftl_vmov(&A, a);
    __builtin_ftl_vsplat(8, &v, 0);
    __builtin_ftl_vop(0x74, &v, &v, &A);
    unsigned nul = (unsigned)__builtin_ftl_vtoint(0, &v);
    if (nul) {
      unsigned live = (nul & (0u - nul)) - 1;
      for (unsigned long n = 0; n < 64; n++) {
        unsigned char c = (unsigned char)s[n];
        if (!c) return n;
        __builtin_ftl_vsplat(4, &v, (long)(c * 0x1010101u));
        __builtin_ftl_vop(0x74, &v, &v, &A);
        if ((((unsigned)__builtin_ftl_vtoint(0, &v) & live) != 0) != in) return n;
      }
      return __ftl_span_table(s, a, in, 64);
    }
  }
  unsigned long set[4] = {0, 0, 0, 0};
  for (const char* q = a; *q; q++) set[(unsigned char)*q >> 6] |= 1UL << ((unsigned char)*q & 63);
  if (!in) set[0] |= 1;
  for (unsigned long n = 0; n < 64; n++) {
    unsigned char c = (unsigned char)s[n];
    if ((int)(set[c >> 6] >> (c & 63) & 1) != in) return n;
  }
  return __ftl_span_table(s, a, in, 64);
}
__attribute__((pure)) void* memchr(const void* s, int c, unsigned long n) {
//@cuda
  if (__builtin_ftl_device()) {
    for (const char* p = (const char*)s; n; n--, p++)
      if (*p == (char)c) return (void*)p;
    return 0;
  }
//@end-cuda
  if (!n) return 0;
  struct __ftl_v16 v;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  const char* p = (const char*)((unsigned long)s & ~15UL);
  unsigned long off = (unsigned long)s & 15;
  unsigned m = (unsigned)__ftl_eq16(p, &v) >> off;
  if (n < 16 - off) m &= (1u << n) - 1;
  if (m) return (char*)s + __builtin_ctz(m);
  if (n <= 16 - off) return 0;
  n -= 16 - off;
  p += 16;
  if ((__builtin_ftl_isa() & 256) && n > 96)
    return __ftl_memchr32_tail(p, c, n > (~0UL >> 1) - (unsigned long)p ? (const char*)(~0UL >> 1) : p + n);
  for (; n >= 16; p += 16, n -= 16) {
    m = (unsigned)__ftl_eq16(p, &v);
    if (m) return (char*)p + __builtin_ctz(m);
  }
  if (n) {
    m = (unsigned)__ftl_eq16(p, &v) & ((1u << n) - 1);
    if (m) return (char*)p + __builtin_ctz(m);
  }
  return 0;
}
void* memrchr(const void* s, int c, unsigned long n);
__attribute__((noinline)) void* __ftl_memrchr32(const char* b, int c, const char* p) {
  struct __ftl_v32 v;
  __builtin_ftl_vsplat(4 | 256, &v, (long)((unsigned char)c * 0x1010101u));
  while (p - b >= 32) {
    p -= 32;
    unsigned m = __ftl_eq32(p, &v);
    if (m) return (char*)p + 31 - __builtin_clz(m);
  }
  return memrchr(b, c, (unsigned long)(p - b));
}
__attribute__((pure)) void* memrchr(const void* s, int c, unsigned long n) {
//@cuda
  if (__builtin_ftl_device()) {
    while (n--)
      if (((const char*)s)[n] == (char)c) return (char*)s + n;
    return 0;
  }
//@end-cuda
  if (!n) return 0;
  struct __ftl_v16 v;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  const char* b = (const char*)s;
  const char* p = (const char*)((unsigned long)(b + n - 1) & ~15UL);
  unsigned m = (unsigned)__ftl_eq16(p, &v) & ((2u << (b + n - 1 - p)) - 1);
  for (;; m = (unsigned)__ftl_eq16(p, &v)) {
    if (p < b) m = m >> (b - p) << (b - p);
    if (m) return (char*)p + 31 - __builtin_clz(m);
    if ((__builtin_ftl_isa() & 256) && p - b >= 64) return __ftl_memrchr32(b, c, p);
    if (p <= b) return 0;
    p -= 16;
  }
}
long __ftl_count_bytes(const void* s, int c, unsigned long n) {
//@cuda
  if (__builtin_ftl_device()) {
    long k = 0;
    while (n--) k += ((const char*)s)[n] == (char)c;
    return k;
  }
//@end-cuda
  if (!n) return 0;
  struct __ftl_v16 v;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  const char* p = (const char*)((unsigned long)s & ~15UL);
  unsigned long off = (unsigned long)s & 15;
  unsigned m = (unsigned)__ftl_eq16(p, &v) >> off;
  if (n < 16 - off) return __builtin_popcount(m & ((1u << n) - 1));
  long k = __builtin_popcount(m);
  n -= 16 - off;
  for (p += 16; n >= 16; p += 16, n -= 16) k += __builtin_popcount((unsigned)__ftl_eq16(p, &v));
  if (n) k += __builtin_popcount((unsigned)__ftl_eq16(p, &v) & ((1u << n) - 1));
  return k;
}
void* __ftl_memchr_long(const void* s, int c, unsigned long n) {
//@cuda
  if (__builtin_ftl_device()) return memchr(s, c, n);
//@end-cuda
  if (!n) return 0;
  struct __ftl_v16 v;
  __builtin_ftl_vsplat(4, &v, (long)((unsigned char)c * 0x1010101u));
  const char* p = (const char*)((unsigned long)s & ~15UL);
  unsigned long off = (unsigned long)s & 15;
  unsigned m = (unsigned)__ftl_eq16(p, &v) >> off;
  if (n < 16 - off) m &= (1u << n) - 1;
  if (m) return (char*)s + __builtin_ctz(m);
  if (n <= 16 - off) return 0;
  n -= 16 - off;
  if ((__builtin_ftl_isa() & 256) && n > 96) {
    p += 16;
    unsigned long w = (unsigned long)(unsigned)__ftl_eq16(p, &v) | (unsigned long)(unsigned)__ftl_eq16(p + 16, &v) << 16;
    if (w) return (char*)p + __builtin_ctzll(w);
    return __ftl_memchr32_tail(p + 32, c, n > (~0UL >> 1) - (unsigned long)p ? (const char*)(~0UL >> 1) : p + n);
  }
  for (p += 16; n >= 16; p += 16, n -= 16) {
    m = (unsigned)__ftl_eq16(p, &v);
    if (m) return (char*)p + __builtin_ctz(m);
  }
  if (n) {
    m = (unsigned)__ftl_eq16(p, &v) & ((1u << n) - 1);
    if (m) return (char*)p + __builtin_ctz(m);
  }
  return 0;
}
#define __FTL_FENV(op, p) __builtin_ftl_asm(22 | (op) << 8, 0, (p))
int fegetround(void) {
  unsigned m;
  __FTL_FENV(0, &m);
  return (int)(m >> 3 & 0xc00);
}
int fesetround(int r) {
  unsigned m;
  unsigned short cw;
  if (r & ~0xc00) return 1;
  __FTL_FENV(2, &cw);
  cw = (unsigned short)((cw & ~0xc00) | r);
  __FTL_FENV(3, &cw);
  __FTL_FENV(0, &m);
  m = (m & ~0x6000u) | (unsigned)r << 3;
  __FTL_FENV(1, &m);
  return 0;
}
int fetestexcept(int e) {
  unsigned m;
  unsigned short sw;
  __FTL_FENV(0, &m);
  __FTL_FENV(4, &sw);
  return (int)((m | sw) & e & 0x3d);
}
int fegetenv(fenv_t* e) {
  __FTL_FENV(6, e);
  __FTL_FENV(7, e);
  __FTL_FENV(0, &e->__w[7]);
  return 0;
}
int fesetenv(const fenv_t* e) {
  fenv_t t;
  __FTL_FENV(6, &t);
  if (e == (const fenv_t*)-1L) {
    t.__w[0] = (t.__w[0] & ~0xffffu) | 0x37f;
    t.__w[1] &= ~0x3fu;
    t.__w[7] = 0x1f80;
  } else {
    t.__w[0] = e->__w[0];
    t.__w[1] = (t.__w[1] & ~0x3fu) | (e->__w[1] & 0x3f);
    t.__w[7] = e->__w[7];
  }
  __FTL_FENV(7, &t);
  __FTL_FENV(1, &t.__w[7]);
  return 0;
}
int feclearexcept(int e) {
  fenv_t t;
  unsigned m;
  __FTL_FENV(6, &t);
  t.__w[1] &= ~(unsigned)(e & 0x3d);
  __FTL_FENV(7, &t);
  __FTL_FENV(0, &m);
  m &= ~(unsigned)(e & 0x3d);
  __FTL_FENV(1, &m);
  return 0;
}
int fegetexcept(void) {
  unsigned short cw;
  __FTL_FENV(2, &cw);
  return (int)(~cw & 0x3d);
}
int raise(int sig);
int feraiseexcept(int e) {
  unsigned m;
  __FTL_FENV(0, &m);
  m |= (unsigned)(e & 0x3d);
  __FTL_FENV(1, &m);
  if (e & fegetexcept()) raise(8);
  return 0;
}
int feholdexcept(fenv_t* e) {
  unsigned m;
  __FTL_FENV(6, e);
  __FTL_FENV(5, 0);
  __FTL_FENV(0, &e->__w[7]);
  m = (e->__w[7] | 0x1f80) & ~0x3fu;
  __FTL_FENV(1, &m);
  return 0;
}
static int __ftl_fe_traps(int e, int on) {
  unsigned m;
  unsigned short cw;
  int old = fegetexcept();
  e &= 0x3d;
  __FTL_FENV(2, &cw);
  cw = (unsigned short)(on ? cw & ~e : cw | e);
  __FTL_FENV(3, &cw);
  __FTL_FENV(0, &m);
  m = on ? m & ~((unsigned)e << 7) : m | (unsigned)e << 7;
  __FTL_FENV(1, &m);
  return old;
}
int feenableexcept(int e) { return __ftl_fe_traps(e, 1); }
int fedisableexcept(int e) { return __ftl_fe_traps(e, 0); }
static int __ftl_fma_check(void) {
  unsigned a, b, c, d;
  __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(1), "c"(0));
  int ok = (c >> 12 & 1) && (c >> 27 & 1) && (c >> 28 & 1);
  if (ok) {
    unsigned lo, hi;
    __asm__("xgetbv" : "=a"(lo), "=d"(hi) : "c"(0));
    ok = (lo & 6) == 6;
  }
  return __ftl_fma_hw = ok ? 2 : 1;
}
unsigned __get_cpuid_max(unsigned ext, unsigned* sig) {
  unsigned a, b, c, d;
  __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(ext), "c"(0));
  if (sig) *sig = b;
  return a;
}
int __get_cpuid_count(unsigned leaf, unsigned sub, unsigned* a, unsigned* b, unsigned* c, unsigned* d) {
  unsigned ext = leaf & 0x80000000u;
  if (__get_cpuid_max(ext, 0) < leaf) return 0;
  unsigned ra, rb, rc, rd;
  __asm__("cpuid" : "=a"(ra), "=b"(rb), "=c"(rc), "=d"(rd) : "a"(leaf), "c"(sub));
  *a = ra, *b = rb, *c = rc, *d = rd;
  return 1;
}
static int __ftl_cpu_supports(const char* f) {
  static const char* const names[] = {"cmov", "mmx", "sse", "sse2", "sse3", "pclmul", "ssse3", "fma", "sse4.1",
    "sse4.2", "movbe", "popcnt", "aes", "avx", "f16c", "bmi", "avx2", "bmi2", "avx512f", "avx512dq", "avx512cd",
    "sha", "avx512bw", "avx512vl", "lzcnt", "avx512ifma", "avx512vbmi", "avx512vbmi2", "gfni", "vpclmulqdq",
    "avx512vnni", "avx512bitalg", "avx512vpopcntdq", "abm", "adx", "avx512bf16", "clflushopt", "clwb", "clzero",
    "cmpxchg16b", "cmpxchg8b", "fsgsbase", "fxsave", "lahf_lm", "lm", "mwaitx", "osxsave", "pku", "prfchw", "rdpid",
    "rdrnd", "rdseed", "shstk", "sse4a", "vaes", "wbnoinvd", "xsave", "xsaveopt", "xsavec", "xsaves", "3dnow",
    "3dnowp", "fma4", "xop", "lwp", "tbm", "avxvnni", "avxifma", "cmpccxadd", "hle", "rtm", "sgx",
    "avx512vp2intersect", "avx512fp16", "serialize", "tsxldtrk", "pconfig", "waitpkg", "movdiri", "movdir64b",
    "cldemote", "enqcmd", "uintr", "hreset", 0};
  static const short bits[] = {15, 23, 25, 26, 32, 33, 41, 44 | 512, 51, 52, 54, 55, 57, 60 | 512, 61 | 512, 67, 69 | 512, 72,
    80 | 1024, 81 | 1024, 92 | 1024, 93, 94 | 1024, 95 | 1024, 101, 85 | 1024, 129 | 1024, 134 | 1024, 136, 138 | 512, 139 | 1024, 140 | 1024, 142 | 1024,
    101, 83, 293 | 1024, 87, 88, 224, 45, 8, 64, 24, 96, 221, 125, 59, 132, 104, 150, 62, 82, 135, 102, 137 | 512, 233, 58,
    256, 257, 259, 223, 222, 112 | 512, 107 | 512, 111, 117, 292 | 512, 311 | 512, 295, 68, 75, 66, 168 | 1024, 183 | 1024, 174, 176,
    178, 133, 155, 156, 153, 157, 165, 310};
  static unsigned w[10], xcr0, ready;
  if (!ready) {
    unsigned a, b, c, d, top, ext;
    __asm__("cpuid" : "=a"(top), "=b"(b), "=c"(c), "=d"(d) : "a"(0), "c"(0));
    __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(w[1]), "=d"(w[0]) : "a"(1), "c"(0));
    if (top >= 7) __asm__("cpuid" : "=a"(a), "=b"(w[2]), "=c"(w[4]), "=d"(w[5]) : "a"(7), "c"(0));
    if (top >= 7 && a >= 1) __asm__("cpuid" : "=a"(w[9]), "=b"(b), "=c"(c), "=d"(d) : "a"(7), "c"(1));
    if (top >= 0xd) __asm__("cpuid" : "=a"(w[8]), "=b"(b), "=c"(c), "=d"(d) : "a"(0xd), "c"(1));
    __asm__("cpuid" : "=a"(ext), "=b"(b), "=c"(c), "=d"(d) : "a"(0x80000000u), "c"(0));
    if (ext >= 0x80000001u) __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(w[3]), "=d"(w[6]) : "a"(0x80000001u), "c"(0));
    if (ext >= 0x80000008u) __asm__("cpuid" : "=a"(a), "=b"(w[7]), "=c"(c), "=d"(d) : "a"(0x80000008u), "c"(0));
    if (w[1] >> 27 & 1) __asm__("xgetbv" : "=a"(xcr0), "=d"(d) : "c"(0));
    ready = 1;
  }
  for (int i = 0; names[i]; i++) {
    if (strcmp(names[i], f)) continue;
    int k = bits[i] & 511;
    if ((bits[i] & 512) && (xcr0 & 6) != 6) return 0;
    if ((bits[i] & 1024) && (xcr0 & 0xE6) != 0xE6) return 0;
    return w[k >> 5] >> (k & 31) & 1;
  }
  return 0;
}
int __builtin_cpu_supports(const char* f) {
  static const char* const levels[] = {"x86-64-v2", "x86-64-v3", "x86-64-v4", 0};
  static const char* const adds[] = {"cmpxchg16b lahf_lm popcnt sse3 sse4.1 sse4.2 ssse3",
    "avx avx2 bmi bmi2 f16c fma lzcnt movbe xsave", "avx512f avx512bw avx512cd avx512dq avx512vl"};
  if (!strcmp(f, "x86-64")) return 1;
  for (int i = 0; levels[i]; i++) {
    if (strcmp(levels[i], f)) continue;
    for (int j = 0; j <= i; j++)
      for (const char* p = adds[j]; *p;) {
        char t[16];
        int n = 0;
        while (*p && *p != ' ') t[n++] = *p++;
        t[n] = 0, p += *p == ' ';
        if (!__ftl_cpu_supports(t)) return 0;
      }
    return 1;
  }
  return __ftl_cpu_supports(f);
}
void __builtin_ftl_vprefetch(const void* p, long hint) {}
int __builtin_cpu_is(const char* name) {
  static const struct { const char* name; unsigned char family, lo, hi; } amd[] = {{"amdfam10h", 0x10, 0, 255},
    {"barcelona", 0x10, 2, 2}, {"btver1", 0x14, 0, 255}, {"amdfam15h", 0x15, 0, 255}, {"bdver1", 0x15, 0, 0x0f},
    {"bdver2", 0x15, 0x10, 0x2f}, {"bdver3", 0x15, 0x30, 0x4f}, {"bdver4", 0x15, 0x60, 0x7f}, {"btver2", 0x16, 0, 255},
    {"amdfam17h", 0x17, 0, 255}, {"znver1", 0x17, 0, 0x1f}, {"znver2", 0x17, 0x30, 255}, {"amdfam19h", 0x19, 0, 255},
    {"znver3", 0x19, 0, 0x0f}, {"znver3", 0x19, 0x20, 0x5f}, {"znver4", 0x19, 0x10, 0x1f}, {"znver4", 0x19, 0x60, 0xaf},
    {"znver5", 0x1a, 0, 0x77}};
  unsigned a, b, c, d;
  __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(0), "c"(0));
  if (!strcmp(name, "intel")) return b == 0x756e6547u;
  if (!strcmp(name, "amd")) return b == 0x68747541u;
  if (b != 0x68747541u) return 0;
  __asm__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d) : "a"(1), "c"(0));
  unsigned family = (a >> 8 & 15) + (a >> 20 & 255), model = (a >> 4 & 15) | (a >> 12 & 0xf0);
  for (unsigned i = 0; i < sizeof amd / sizeof amd[0]; i++)
    if (!strcmp(amd[i].name, name) && family == amd[i].family && model >= amd[i].lo && model <= amd[i].hi) return 1;
  return 0;
}
long __ftl_reverse16(char* lo, char* hi, long esz) {
//@cuda
  if (__builtin_ftl_device()) return 0;
//@end-cuda
  struct __ftl_v16 x, y;
  char* p = lo;
  for (; hi - lo >= 32; lo += 16, hi -= 16) {
    __builtin_ftl_vmov(&x, lo);
    __builtin_ftl_vmov(&y, hi - 16);
    if (esz == 4) {
      __builtin_ftl_vop(0x1B5070L, &x, &x, &x);
      __builtin_ftl_vop(0x1B5070L, &y, &y, &y);
    } else {
      __builtin_ftl_vop(0x4E5070L, &x, &x, &x);
      __builtin_ftl_vop(0x4E5070L, &y, &y, &y);
    }
    __builtin_ftl_vmov(lo, &y);
    __builtin_ftl_vmov(hi - 16, &x);
  }
  return (lo - p) / esz;
}
