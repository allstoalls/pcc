// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

__attribute__((always_inline)) static inline void __ftl_mod_once(unsigned long* r, const unsigned long* t,
                                                                 unsigned long high, const unsigned long* m, int n) {
  unsigned long s[128], borrow = 0;
  for (int i = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)t[i] - m[i] - borrow;
    s[i] = (unsigned long)v, borrow = (unsigned long)(v >> 64) & 1;
  }
  unsigned long keep = 0 - (borrow & (high ^ 1));
  for (int i = 0; i < n; ++i) r[i] = (t[i] & keep) | (s[i] & ~keep);
}
__attribute__((always_inline)) static inline void __ftl_mont_mul_n(unsigned long* r, const unsigned long* a,
                                                                   const unsigned long* b, const unsigned long* m,
                                                                   unsigned long mod0, int n, unsigned long* t) {
  unsigned long high = 0;
  for (int i = 0; i < n; ++i) t[i] = 0;
  for (int i = 0; i < n; ++i) {
    unsigned long c = 0, d = 0, w = b[i];
    unsigned __int128 v = (unsigned __int128)a[0] * w + t[0];
    unsigned long q = (unsigned long)v * mod0;
    unsigned __int128 u = (unsigned __int128)q * m[0] + (unsigned long)v;
    c = (unsigned long)(v >> 64), d = (unsigned long)(u >> 64);
    for (int j = 1; j < n; ++j) {
      v = (unsigned __int128)a[j] * w + t[j] + c, c = (unsigned long)(v >> 64);
      u = (unsigned __int128)q * m[j] + (unsigned long)v + d, d = (unsigned long)(u >> 64);
      t[j - 1] = (unsigned long)u;
    }
    v = (unsigned __int128)high + c + d;
    t[n - 1] = (unsigned long)v, high = (unsigned long)(v >> 64);
  }
  __ftl_mod_once(r, t, high, m, n);
}
#if defined(__x86_64__)
#define __FTL_MONT_ROW(i, A, B, C, D, E) \
  "movq " i "(%[b]), %%rdx\n mulxq (%[a]), %%rax, %%rcx\n addq %%rax, " A "\n adcq %%rcx, " B "\n" \
  "mulxq 16(%[a]), %%rax, %%rcx\n adcq %%rax, " C "\n adcq %%rcx, " D "\n adcq $0, " E "\n" \
  "mulxq 8(%[a]), %%rax, %%rcx\n addq %%rax, " B "\n adcq %%rcx, " C "\n" \
  "mulxq 24(%[a]), %%rax, %%rcx\n adcq %%rax, " D "\n adcq %%rcx, " E "\n"
#define __FTL_MONT_FIRST(A, B, C, D, E) \
  "movq (%[b]), %%rdx\n mulxq (%[a]), " A ", " B "\n mulxq 8(%[a]), %%rax, " C "\n addq %%rax, " B "\n" \
  "mulxq 16(%[a]), %%rax, " D "\n adcq %%rax, " C "\n mulxq 24(%[a]), %%rax, " E "\n adcq %%rax, " D "\n" \
  "adcq $0, " E "\n"
#define __FTL_MONT_REDUCE(A, B, C, D, E) \
  "movq -8(%[m]), %%rdx\n imulq " A ", %%rdx\n mulxq (%[m]), %%rax, %%rcx\n addq %%rax, " A "\n adcq %%rcx, " B "\n" \
  "mulxq 16(%[m]), %%rax, %%rcx\n adcq %%rax, " C "\n adcq %%rcx, " D "\n adcq $0, " E "\n adcq $0, " A "\n" \
  "mulxq 8(%[m]), %%rax, %%rcx\n addq %%rax, " B "\n adcq %%rcx, " C "\n" \
  "mulxq 24(%[m]), %%rax, %%rcx\n adcq %%rax, " D "\n adcq %%rcx, " E "\n adcq $0, " A "\n"
#define __FTL_MONT_LAST(A, B, C, D, E, U) \
  "movq " A ", %%rax\n movq " B ", %%rcx\n movq " C ", %%rdx\n movq " D ", " U "\n" \
  "subq (%[m]), %%rax\n sbbq 8(%[m]), %%rcx\n sbbq 16(%[m]), %%rdx\n sbbq 24(%[m]), " U "\n sbbq $0, " E "\n" \
  "cmovcq " A ", %%rax\n cmovcq " B ", %%rcx\n cmovcq " C ", %%rdx\n cmovcq " D ", " U "\n" \
  "movq %%rax, (%[r])\n movq %%rcx, 8(%[r])\n movq %%rdx, 16(%[r])\n movq " U ", 24(%[r])\n"
#define __FTL_MONT_SQUARE \
  "movq (%[r]), %%rdx\n mulxq 8(%[r]), %%r9, %%r10\n mulxq 16(%[r]), %%rax, %%r11\n addq %%rax, %%r10\n" \
  "mulxq 24(%[r]), %%rax, %%r12\n adcq %%rax, %%r11\n adcq $0, %%r12\n" \
  "movq 8(%[r]), %%rdx\n mulxq 16(%[r]), %%rax, %%rcx\n addq %%rax, %%r11\n adcq %%rcx, %%r12\n" \
  "mulxq 24(%[r]), %%rax, %%r13\n adcq $0, %%r13\n addq %%rax, %%r12\n adcq $0, %%r13\n" \
  "movq 16(%[r]), %%rdx\n mulxq 24(%[r]), %%rax, %%r14\n addq %%rax, %%r13\n adcq $0, %%r14\n" \
  "addq %%r9, %%r9\n adcq %%r10, %%r10\n adcq %%r11, %%r11\n adcq %%r12, %%r12\n adcq %%r13, %%r13\n" \
  "adcq %%r14, %%r14\n movl $0, %%r15d\n adcq %%r15, %%r15\n" \
  "movq (%[r]), %%rdx\n mulxq %%rdx, %%r8, %%rax\n addq %%rax, %%r9\n" \
  "movq 8(%[r]), %%rdx\n mulxq %%rdx, %%rax, %%rcx\n adcq %%rax, %%r10\n adcq %%rcx, %%r11\n" \
  "movq 16(%[r]), %%rdx\n mulxq %%rdx, %%rax, %%rcx\n adcq %%rax, %%r12\n adcq %%rcx, %%r13\n" \
  "movq 24(%[r]), %%rdx\n mulxq %%rdx, %%rax, %%rcx\n adcq %%rax, %%r14\n adcq %%rcx, %%r15\n"
#define __FTL_MONT_HALF(A, B, C, D) \
  "movq -8(%[m]), %%rdx\n imulq " A ", %%rdx\n mulxq (%[m]), %%rax, %%rcx\n addq %%rax, " A "\n adcq %%rcx, " B "\n" \
  "mulxq 16(%[m]), %%rax, %%rcx\n adcq %%rax, " C "\n adcq %%rcx, " D "\n adcq $0, " A "\n" \
  "mulxq 8(%[m]), %%rax, %%rcx\n addq %%rax, " B "\n adcq %%rcx, " C "\n" \
  "mulxq 24(%[m]), %%rax, %%rcx\n adcq %%rax, " D "\n adcq %%rcx, " A "\n"
#define __FTL_MONT_JOIN \
  "addq %%r12, %%r8\n adcq %%r13, %%r9\n adcq %%r14, %%r10\n adcq %%r15, %%r11\n movl $0, %%r12d\n adcq $0, %%r12\n" \
  __FTL_MONT_LAST("%%r8", "%%r9", "%%r10", "%%r11", "%%r12", "%%r13")
__attribute__((noinline)) static void __ftl_mont_square_4(unsigned long* r, const unsigned long* a,
                                                          const unsigned long* m) {
  if (r != a) memcpy(r, a, 32);
  __asm__ volatile(
      __FTL_MONT_SQUARE
      __FTL_MONT_HALF("%%r8", "%%r9", "%%r10", "%%r11") __FTL_MONT_HALF("%%r9", "%%r10", "%%r11", "%%r8")
      __FTL_MONT_HALF("%%r10", "%%r11", "%%r8", "%%r9") __FTL_MONT_HALF("%%r11", "%%r8", "%%r9", "%%r10")
      __FTL_MONT_JOIN
      : : [r] "r"(r), [m] "r"(m)
      : "rax", "rcx", "rdx", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "cc", "memory");
}
__attribute__((noinline)) static void __ftl_mont_mul_4(unsigned long* r, const unsigned long* a, const unsigned long* b,
                                                       const unsigned long* m) {
  unsigned long t0, t1, t2, t3, t4, u;
  __asm__ volatile(
      __FTL_MONT_FIRST("%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[t4]")
      __FTL_MONT_REDUCE("%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[t4]")
      __FTL_MONT_ROW("8", "%[t1]", "%[t2]", "%[t3]", "%[t4]", "%[t0]")
      __FTL_MONT_REDUCE("%[t1]", "%[t2]", "%[t3]", "%[t4]", "%[t0]")
      __FTL_MONT_ROW("16", "%[t2]", "%[t3]", "%[t4]", "%[t0]", "%[t1]")
      __FTL_MONT_REDUCE("%[t2]", "%[t3]", "%[t4]", "%[t0]", "%[t1]")
      __FTL_MONT_ROW("24", "%[t3]", "%[t4]", "%[t0]", "%[t1]", "%[t2]")
      __FTL_MONT_REDUCE("%[t3]", "%[t4]", "%[t0]", "%[t1]", "%[t2]")
      __FTL_MONT_LAST("%[t4]", "%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[u]")
      : [t0] "=&r"(t0), [t1] "=&r"(t1), [t2] "=&r"(t2), [t3] "=&r"(t3), [t4] "=&r"(t4), [u] "=&r"(u)
      : [r] "r"(r), [a] "r"(a), [b] "r"(b), [m] "r"(m) : "rax", "rcx", "rdx", "cc", "memory");
}
#define __FTL_MONT_PAIR(i, k) \
  "mulxq " #i "(%[a]), %[x], %[y]\n adcxq %[c], %[x]\n adoxq " #i "(%[t]), %[x]\n movq %[x], " #i "(%[t])\n" \
  "mulxq " #k "(%[a]), %[x], %[c]\n adcxq %[y], %[x]\n adoxq " #k "(%[t]), %[x]\n movq %[x], " #k "(%[t])\n"
#define __FTL_MONT_WALK(body, size, step) \
  "xorl %k[x], %k[x]\n 1:\n" body "leaq " #size "(%[a]), %[a]\n leaq " #size "(%[t]), %[t]\n" \
  "leaq -" #step "(%[n]), %[n]\n jrcxz 2f\n jmp 1b\n 2:\n movl $0, %k[x]\n adcxq %[x], %[c]\n adoxq %[x], %[c]\n"
static unsigned long __ftl_mont_row(unsigned long* t, const unsigned long* a, unsigned long w, long n) {
  unsigned long c = 0, x, y;
  if (n & 7)
    __asm__ volatile(__FTL_MONT_WALK(__FTL_MONT_PAIR(0, 8), 16, 2)
                     : [a] "+r"(a), [t] "+r"(t), [n] "+c"(n), [c] "+&r"(c), [x] "=&r"(x), [y] "=&r"(y) : "d"(w)
                     : "cc", "memory");
  else
    __asm__ volatile(__FTL_MONT_WALK(__FTL_MONT_PAIR(0, 8) __FTL_MONT_PAIR(16, 24) __FTL_MONT_PAIR(32, 40)
                                     __FTL_MONT_PAIR(48, 56), 64, 8)
                     : [a] "+r"(a), [t] "+r"(t), [n] "+c"(n), [c] "+&r"(c), [x] "=&r"(x), [y] "=&r"(y) : "d"(w)
                     : "cc", "memory");
  return c;
}
static void __ftl_mont_mul_x(unsigned long* r, const unsigned long* a, const unsigned long* b, const unsigned long* m,
                             unsigned long mod0, int n) {
  unsigned long t[257], *p = t;
  memset(t, 0, 8 * (unsigned long)n + 8);
  for (int i = 0; i < n; ++i, ++p) {
    unsigned __int128 v = (unsigned __int128)p[n] + __ftl_mont_row(p, a, b[i], n);
    v += __ftl_mont_row(p, m, p[0] * mod0, n);
    p[n] = (unsigned long)v, p[n + 1] = (unsigned long)(v >> 64);
  }
  __ftl_mod_once(r, p, p[n], m, n);
}
static void __ftl_mont_square_x(unsigned long* r, const unsigned long* a, const unsigned long* m, unsigned long mod0,
                                int n) {
  unsigned long t[256], b[129], c = 0, top = 0;
  memset(t, 0, 16 * (unsigned long)n), memcpy(b, a, 8 * (unsigned long)n), b[n] = 0;
  for (int i = 0; i < n - 1; ++i) {
    int k = (n - i) & ~1;
    t[2 * i + 1 + k] += __ftl_mont_row(t + 2 * i + 1, b + i + 1, b[i], k);
  }
  for (int i = 0; i < n; ++i) {
    unsigned long low = t[2 * i], high = t[2 * i + 1];
    unsigned __int128 v = (unsigned __int128)b[i] * b[i];
    unsigned __int128 u = (unsigned __int128)(low << 1 | top) + (unsigned long)v + c;
    v = (unsigned __int128)(high << 1 | low >> 63) + (unsigned long)(v >> 64) + (unsigned long)(u >> 64);
    t[2 * i] = (unsigned long)u, t[2 * i + 1] = (unsigned long)v, c = (unsigned long)(v >> 64), top = high >> 63;
  }
  for (int i = c = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)t[n + i] + __ftl_mont_row(t + i, m, t[i] * mod0, n) + c;
    t[n + i] = (unsigned long)v, c = (unsigned long)(v >> 64);
  }
  __ftl_mod_once(r, t + n, c, m, n);
}
#endif
static void __ftl_mont_mul(unsigned long* r, const unsigned long* a, const unsigned long* b, const unsigned long* m,
                           unsigned long mod0, int n) {
#if defined(__x86_64__)
  if (n == 4 && __FTL_CPU_HAS(__FTL_CPU_BMI2)) {
    if (a == b) __ftl_mont_square_4(r, a, m);
    else __ftl_mont_mul_4(r, a, b, m);
    return;
  }
  if (__FTL_CPU_HAS(__FTL_CPU_ADX) && n % 2 == 0) {
    if (a == b && n > 6) __ftl_mont_square_x(r, a, m, mod0, n);
    else __ftl_mont_mul_x(r, a, b, m, mod0, n);
    return;
  }
#endif
  unsigned long t[128];
  __ftl_mont_mul_n(r, a, b, m, mod0, n, t);
}
static unsigned long __ftl_mont_mod0(unsigned long m) {
  unsigned long x = m;
  for (int i = 0; i < 5; ++i) x *= 2 - m * x;
  return 0 - x;
}
static void __ftl_limbs62(long* r, const unsigned long* a, int n) {
  for (int i = 0; i <= n; ++i) {
    int at = 62 * i, w = at >> 6, k = at & 63;
    unsigned long x = w < n ? a[w] >> k : 0;
    if (k > 2 && w + 1 < n) x |= a[w + 1] << (64 - k);
    r[i] = (long)(x & ~0UL >> 2);
  }
}
static void __ftl_apply62(long* a, long* b, const long* t, const long* p, unsigned long inverse, int n) {
  const long low = ~0UL >> 2;
  long x = p ? (t[0] & a[n] >> 63) + (t[1] & b[n] >> 63) : 0, y = p ? (t[2] & a[n] >> 63) + (t[3] & b[n] >> 63) : 0;
  __int128 c = 0, d = 0;
  for (int i = 0; i <= n; ++i) {
    long ai = a[i], bi = b[i];
    c += (__int128)t[0] * ai + (__int128)t[1] * bi, d += (__int128)t[2] * ai + (__int128)t[3] * bi;
    if (p && !i) {
      x -= (long)((inverse * (unsigned long)c + (unsigned long)x) & (unsigned long)low);
      y -= (long)((inverse * (unsigned long)d + (unsigned long)y) & (unsigned long)low);
    }
    if (p) c += (__int128)p[i] * x, d += (__int128)p[i] * y;
    if (i) a[i - 1] = (long)c & low, b[i - 1] = (long)d & low;
    c >>= 62, d >>= 62;
  }
  a[n] = (long)c, b[n] = (long)d;
}
static void __ftl_mod_inverse(unsigned long* r, const unsigned long* a, const unsigned long* m, int n) {
  long p[7], f[7], g[7], d[7] = {0}, e[7] = {1}, zeta = -1;
  __ftl_limbs62(p, m, n), __ftl_limbs62(f, m, n), __ftl_limbs62(g, a, n);
  for (int turn = n == 4 ? 10 : 15; turn; --turn) {
    unsigned long x = (unsigned long)f[0], y = (unsigned long)g[0];
    long t[4] = {1, 0, 0, 1};
    for (int half = 0; half < 2; ++half) {
      unsigned long u = 1, q = 1UL << 32;
      for (int i = 0; i < 31; ++i) {
        unsigned long minus = (unsigned long)(zeta >> 63), odd = 0 - (y & 1), swap = minus & odd;
        y += ((x ^ minus) - minus) & odd, q += ((u ^ minus) - minus) & odd;
        zeta = (zeta ^ (long)swap) - 1;
        x += y & swap, u = (u + (q & swap)) << 1, y >>= 1;
      }
      const unsigned long most = 0x7FFFFFFF;
      u += most << 32 | most, q += most << 32 | most;
      long a0 = (long)(u & ~0U) - (long)most, a1 = (long)(u >> 32) - (long)most;
      long b0 = (long)(q & ~0U) - (long)most, b1 = (long)(q >> 32) - (long)most, t0 = t[0], t1 = t[1];
      t[0] = a0 * t0 + a1 * t[2], t[1] = a0 * t1 + a1 * t[3], t[2] = b0 * t0 + b1 * t[2], t[3] = b0 * t1 + b1 * t[3];
    }
    __ftl_apply62(f, g, t, 0, 0, n), __ftl_apply62(d, e, t, p, 0 - __ftl_mont_mod0(m[0]), n);
  }
  long minus = f[n] >> 63;
  for (int again = 0; again < 2; ++again) {
    long add = d[n] >> 63, c = 0;
    for (int i = 0; i <= n; ++i) {
      c += ((d[i] + (p[i] & add)) ^ minus) - minus;
      d[i] = i < n ? c & (long)(~0UL >> 2) : c, c >>= 62;
    }
    minus = 0;
  }
  for (int i = 0; i < n; ++i) r[i] = (unsigned long)d[i] >> (2 * i) | (unsigned long)d[i + 1] << (62 - 2 * i);
  explicit_bzero(f, sizeof f), explicit_bzero(g, sizeof g), explicit_bzero(d, sizeof d), explicit_bzero(e, sizeof e);
}
static inline void __ftl_mod_add(unsigned long* r, const unsigned long* a, const unsigned long* b,
                                 const unsigned long* m, int n) {
  unsigned long t[128], carry = 0;
  for (int i = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)a[i] + b[i] + carry;
    t[i] = (unsigned long)v, carry = (unsigned long)(v >> 64);
  }
  __ftl_mod_once(r, t, carry, m, n);
}
static inline void __ftl_mod_sub(unsigned long* r, const unsigned long* a, const unsigned long* b,
                                 const unsigned long* m, int n) {
  unsigned long borrow = 0, carry = 0;
  for (int i = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)a[i] - b[i] - borrow;
    r[i] = (unsigned long)v, borrow = (unsigned long)(v >> 64) & 1;
  }
  for (int i = 0; i < n; ++i) {
    unsigned __int128 v = (unsigned __int128)r[i] + (m[i] & (0 - borrow)) + carry;
    r[i] = (unsigned long)v, carry = (unsigned long)(v >> 64);
  }
}
static unsigned long __ftl_less(const unsigned long* a, const unsigned long* b, int n) {
  unsigned long borrow = 0;
  for (int i = 0; i < n; ++i) borrow = (unsigned long)(((unsigned __int128)a[i] - b[i] - borrow) >> 64) & 1;
  return 0 - borrow;
}
static unsigned long __ftl_is_zero(const unsigned long* a, int n) {
  unsigned long x = 0;
  for (int i = 0; i < n; ++i) x |= a[i];
  return ((x | (0 - x)) >> 63) - 1;
}
static void __ftl_from_be(unsigned long* r, const unsigned char* p, int n) {
  for (int i = 0; i < n; ++i) r[n - 1 - i] = __ftl_be64(p + 8 * i);
}
static void __ftl_to_be(unsigned char* p, const unsigned long* a, int n) {
  for (int i = 0; i < n; ++i) {
    unsigned long x = __builtin_bswap64(a[n - 1 - i]);
    memcpy(p + 8 * i, &x, 8);
  }
}
