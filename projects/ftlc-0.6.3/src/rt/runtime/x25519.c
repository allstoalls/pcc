// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static const unsigned long __ftl_25519_p[4] = {~0UL - 18, ~0UL, ~0UL, ~0UL >> 1};
static void __ftl_25519_fold(unsigned long* r, const unsigned long* a, const unsigned long* high, unsigned long w) {
  unsigned __int128 v = 0;
  for (int i = 0; i < 4; ++i) v += (unsigned __int128)high[i] * w + a[i], r[i] = (unsigned long)v, v >>= 64;
  v *= 38;
  for (int i = 0; i < 4; ++i) v += r[i], r[i] = (unsigned long)v, v >>= 64;
  r[0] += 38 * (unsigned long)v;
}
static void __ftl_25519_mul_c(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  unsigned long t[8] = {0};
  for (int i = 0; i < 4; ++i) {
    unsigned __int128 v = 0;
    for (int j = 0; j < 4; ++j) v += (unsigned __int128)a[i] * b[j] + t[i + j], t[i + j] = (unsigned long)v, v >>= 64;
    t[i + 4] = (unsigned long)v;
  }
  __ftl_25519_fold(r, t, t + 4, 38);
}
#if defined(__x86_64__)
#define __FTL_25519_REDUCE \
  "movl $38, %%edx\n mulxq %%r12, %%rax, %%rcx\n addq %%rax, %%r8\n adcq %%rcx, %%r9\n" \
  "mulxq %%r14, %%rax, %%rcx\n adcq %%rax, %%r10\n adcq %%rcx, %%r11\n movl $0, %%r12d\n adcq $0, %%r12\n" \
  "mulxq %%r13, %%rax, %%rcx\n addq %%rax, %%r9\n adcq %%rcx, %%r10\n" \
  "mulxq %%r15, %%rax, %%rcx\n adcq %%rax, %%r11\n adcq %%rcx, %%r12\n imulq %%r12, %%rdx\n" \
  __FTL_25519_WRAP
#define __FTL_25519_WRAP \
  "addq %%rdx, %%r8\n adcq $0, %%r9\n adcq $0, %%r10\n adcq $0, %%r11\n sbbq %%rax, %%rax\n andl $38, %%eax\n" \
  "addq %%rax, %%r8\n movq %%r8, (%[r])\n movq %%r9, 8(%[r])\n movq %%r10, 16(%[r])\n movq %%r11, 24(%[r])\n"
#define __FTL_25519_CLOBBERS \
  "rax", "rcx", "rdx", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "cc", "memory"
__attribute__((noinline)) static void __ftl_25519_mul_x(unsigned long* r, const unsigned long* a,
                                                        const unsigned long* b) {
  if (r == b) b = a;
  else if (r != a) memcpy(r, a, 32);
  unsigned long* same;
  __asm__ volatile(
      "xorl %%r13d, %%r13d\n xorl %%r14d, %%r14d\n xorl %%r15d, %%r15d\n"
      __FTL_MONT_FIRST("%%r8", "%%r9", "%%r10", "%%r11", "%%r12")
      __FTL_MONT_ROW("8", "%%r9", "%%r10", "%%r11", "%%r12", "%%r13")
      __FTL_MONT_ROW("16", "%%r10", "%%r11", "%%r12", "%%r13", "%%r14")
      __FTL_MONT_ROW("24", "%%r11", "%%r12", "%%r13", "%%r14", "%%r15")
      __FTL_25519_REDUCE : [a] "=&r"(same) : [r] "0"(r), [b] "r"(b) : __FTL_25519_CLOBBERS);
}
__attribute__((noinline)) static void __ftl_25519_square_x(unsigned long* r, const unsigned long* a) {
  if (r != a) memcpy(r, a, 32);
  __asm__ volatile(__FTL_MONT_SQUARE __FTL_25519_REDUCE : : [r] "r"(r) : __FTL_25519_CLOBBERS);
}
#define __FTL_25519_SUM(name, op, carry) \
  static void name(unsigned long* r, const unsigned long* a, const unsigned long* b) { \
    __asm__ volatile( \
        "movq (%[a]), %%r8\n movq 8(%[a]), %%r9\n movq 16(%[a]), %%r10\n movq 24(%[a]), %%r11\n" \
        #op "q (%[b]), %%r8\n " #carry "q 8(%[b]), %%r9\n " #carry "q 16(%[b]), %%r10\n " #carry "q 24(%[b]), %%r11\n" \
        "sbbq %%rax, %%rax\n andl $38, %%eax\n " #op "q %%rax, %%r8\n " #carry "q $0, %%r9\n " #carry "q $0, %%r10\n " \
        #carry "q $0, %%r11\n sbbq %%rax, %%rax\n andl $38, %%eax\n " #op "q %%rax, %%r8\n" \
        "movq %%r8, (%[r])\n movq %%r9, 8(%[r])\n movq %%r10, 16(%[r])\n movq %%r11, 24(%[r])\n" \
        : : [r] "r"(r), [a] "r"(a), [b] "r"(b) : "rax", "r8", "r9", "r10", "r11", "cc", "memory"); \
  }
__FTL_25519_SUM(__ftl_25519_add, add, adc)
__FTL_25519_SUM(__ftl_25519_sub, sub, sbb)
#else
static void __ftl_25519_add(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  __ftl_25519_fold(r, a, b, 1);
}
static void __ftl_25519_sub(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  unsigned long borrow = 0;
  for (int i = 0; i < 4; ++i) {
    unsigned __int128 v = (unsigned __int128)a[i] - b[i] - borrow;
    r[i] = (unsigned long)v, borrow = (unsigned long)(v >> 64) & 1;
  }
  for (int again = 0; again < 2; ++again) {
    borrow *= 38;
    for (int i = 0; i < 4; ++i) {
      unsigned __int128 v = (unsigned __int128)r[i] - borrow;
      r[i] = (unsigned long)v, borrow = (unsigned long)(v >> 64) & 1;
    }
  }
}
#endif
static void __ftl_25519_mul(unsigned long* r, const unsigned long* a, const unsigned long* b) {
#if defined(__x86_64__)
  if (__FTL_CPU_HAS(__FTL_CPU_BMI2)) {
    if (a == b) __ftl_25519_square_x(r, a);
    else __ftl_25519_mul_x(r, a, b);
    return;
  }
#endif
  __ftl_25519_mul_c(r, a, b);
}
static void __ftl_25519_times(unsigned long* r, const unsigned long* a, unsigned long w) {
#if defined(__x86_64__)
  if (__FTL_CPU_HAS(__FTL_CPU_BMI2)) {
    __asm__ volatile(
        "mulxq (%[a]), %%r8, %%rcx\n mulxq 8(%[a]), %%r9, %%rax\n addq %%rcx, %%r9\n mulxq 16(%[a]), %%r10, %%rcx\n"
        "adcq %%rax, %%r10\n mulxq 24(%[a]), %%r11, %%rdx\n adcq %%rcx, %%r11\n adcq $0, %%rdx\n imulq $38, %%rdx\n"
        __FTL_25519_WRAP : "+d"(w) : [r] "r"(r), [a] "r"(a) : "rax", "rcx", "r8", "r9", "r10", "r11", "cc", "memory");
    return;
  }
#endif
  static const unsigned long zero[4] = {0};
  __ftl_25519_fold(r, zero, a, w);
}
static void __ftl_25519_reduce(unsigned long* a) {
  for (int again = 0; again < 2; ++again) {
    unsigned __int128 v = (a[3] >> 63) * 19;
    a[3] &= ~0UL >> 1;
    for (int i = 0; i < 4; ++i) v += a[i], a[i] = (unsigned long)v, v >>= 64;
  }
  __ftl_mod_once(a, a, 0, __ftl_25519_p, 4);
}
static void __ftl_25519_swap(unsigned long* a, unsigned long* b, unsigned long bit) {
  for (int i = 0; i < 8; ++i) {
    unsigned long t = (0 - bit) & (a[i] ^ b[i]);
    a[i] ^= t, b[i] ^= t;
    __asm__ volatile("" : : : "memory");
  }
}
static void __ftl_25519_double(unsigned long* x, unsigned long* z, const unsigned long* a, const unsigned long* b) {
  unsigned long g[4];
  __ftl_25519_sub(g, a, b), __ftl_25519_mul(x, a, b);
  __ftl_25519_times(z, g, 121666), __ftl_25519_add(z, z, b), __ftl_25519_mul(z, z, g);
}
static void __ftl_25519_halves(unsigned long* a, unsigned long* b, const unsigned long* x, const unsigned long* z) {
  unsigned long t[4];
  __ftl_25519_add(t, x, z), __ftl_25519_sub(b, x, z), __ftl_25519_mul(a, t, t), __ftl_25519_mul(b, b, b);
}
static unsigned long __ftl_25519_table[252][4];
static int __ftl_25519_uses;
static int __ftl_25519_ready;
static void __ftl_25519_fill(void) {
  unsigned long x[4] = {9}, z[4] = {1}, a[4], b[4], less[252][4], all[253][4] = {{1}};
  for (int i = 0; i < 252; ++i) {
    __ftl_25519_add(__ftl_25519_table[i], x, z), __ftl_25519_sub(less[i], x, z);
    __ftl_25519_mul(all[i + 1], all[i], less[i]);
    __ftl_25519_halves(a, b, x, z), __ftl_25519_double(x, z, a, b);
  }
  __ftl_25519_reduce(all[252]), __ftl_mod_inverse(z, all[252], __ftl_25519_p, 4);
  for (int i = 251; i >= 0; --i) {
    __ftl_25519_mul(a, z, all[i]), __ftl_25519_mul(z, z, less[i]);
    __ftl_25519_mul(__ftl_25519_table[i], __ftl_25519_table[i], a);
  }
  __atomic_store_n(&__ftl_25519_ready, 1, __ATOMIC_RELEASE);
}
static void __ftl_25519_base(unsigned long* p, const unsigned long* e) {
  unsigned long q[8] = {0x7e94e1fec82faabd, 0xbbf095ae14b2edf8, 0xadc7a0b9235d48e2, 0x1eaecdeee27cab34, 1}, first = 1;
  unsigned long a[4], b[4], c[4];
  p[4] = 1;
  for (int i = 0; i < 252; ++i) {
    unsigned long bit = e[(i + 3) >> 6] >> ((i + 3) & 63) & 1;
    __ftl_25519_swap(p, q, first ^ bit);
    first = bit;
    __ftl_25519_add(a, p, p + 4), __ftl_25519_sub(b, p, p + 4), __ftl_25519_mul(b, b, __ftl_25519_table[i]);
    __ftl_25519_add(c, a, b), __ftl_25519_mul(c, c, c), __ftl_25519_mul(p, c, q + 4);
    __ftl_25519_sub(c, a, b), __ftl_25519_mul(c, c, c), __ftl_25519_mul(p + 4, c, q);
  }
  for (int i = 0; i < 3; ++i) __ftl_25519_halves(a, b, p, p + 4), __ftl_25519_double(p, p + 4, a, b);
}
__attribute__((noinline)) int __ftl_x25519(unsigned char* out, const unsigned char* key, const unsigned char* point) {
  unsigned long e[4], x1[4], p[8] = {1}, q[8] = {0}, a[4], b[4], c[4], d[4], swap = 0;
  memcpy(e, key, 32), memcpy(x1, point, 32);
  e[0] &= ~7UL, e[3] = (e[3] & ~0UL >> 1) | 1UL << 62, x1[3] &= ~0UL >> 1;
  memcpy(q, x1, 32), q[4] = 1;
  int base = !((x1[0] ^ 9) | x1[1] | x1[2] | x1[3]);
  if (base && !__atomic_load_n(&__ftl_25519_ready, __ATOMIC_ACQUIRE)
      && (base = __atomic_fetch_add(&__ftl_25519_uses, 1, __ATOMIC_RELAXED) == 3))
    __ftl_25519_fill();
  if (base) __ftl_25519_base(p, e);
  for (int t = base ? -1 : 254; t >= 0; --t) {
    unsigned long bit = e[t >> 6] >> (t & 63) & 1;
    __ftl_25519_swap(p, q, swap ^ bit);
    swap = bit;
    __ftl_25519_add(c, q, q + 4), __ftl_25519_sub(d, q, q + 4), __ftl_25519_sub(b, p, p + 4), __ftl_25519_mul(c, c, b);
    __ftl_25519_add(a, p, p + 4), __ftl_25519_mul(d, d, a), __ftl_25519_mul(a, a, a), __ftl_25519_mul(b, b, b);
    __ftl_25519_add(q, d, c), __ftl_25519_mul(q, q, q);
    __ftl_25519_sub(q + 4, d, c), __ftl_25519_mul(q + 4, q + 4, q + 4), __ftl_25519_mul(q + 4, q + 4, x1);
    __ftl_25519_double(p, p + 4, a, b);
  }
  __ftl_25519_swap(p, q, swap);
  __ftl_25519_reduce(p + 4), __ftl_mod_inverse(a, p + 4, __ftl_25519_p, 4);
  __ftl_25519_mul(a, a, p), __ftl_25519_reduce(a);
  memcpy(out, a, 32);
  explicit_bzero(e, sizeof e), explicit_bzero(p, sizeof p), explicit_bzero(q, sizeof q);
  return (int)(~__ftl_is_zero(a, 4) & 1);
}
