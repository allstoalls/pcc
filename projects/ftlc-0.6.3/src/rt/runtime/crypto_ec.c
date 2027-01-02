// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_curve {
  int n;
  unsigned long p0, p[6], q0, q[6], pp[6], qq[6];
  unsigned long one[6], b[6], g[2][6];
};
typedef unsigned long __ftl_fe[6];
struct __ftl_point { _Alignas(16) __ftl_fe x, y, z; };
static const struct __ftl_curve __ftl_p256 = {
    4, 0x1,
    {0xffffffffffffffff, 0x00000000ffffffff, 0, 0xffffffff00000001}, 0xccd1c8aaee00bc4f,
    {0xf3b9cac2fc632551, 0xbce6faada7179e84, 0xffffffffffffffff, 0xffffffff00000000},
    {3, 0xfffffffbffffffff, 0xfffffffffffffffe, 0x00000004fffffffd},
    {0x83244c95be79eea2, 0x4699799c49bd6fa6, 0x2845b2392b6bec59, 0x66e12d94f3d95620},
    {1, 0xffffffff00000000, 0xffffffffffffffff, 0x00000000fffffffe},
    {0xd89cdf6229c4bddf, 0xacf005cd78843090, 0xe5a220abf7212ed6, 0xdc30061d04874834},
    {{0x79e730d418a9143c, 0x75ba95fc5fedb601, 0x79fb732b77622510, 0x18905f76a53755c6},
     {0xddf25357ce95560a, 0x8b4ab8e4ba19e45c, 0xd2e88688dd21f325, 0x8571ff1825885d85}}};
static const struct __ftl_curve __ftl_p384 = {
    6, 0x100000001,
    {0x00000000ffffffff, 0xffffffff00000000, 0xfffffffffffffffe, 0xffffffffffffffff, 0xffffffffffffffff,
     0xffffffffffffffff}, 0x6ed46089e88fdc45,
    {0xecec196accc52973, 0x581a0db248b0a77a, 0xc7634d81f4372ddf, 0xffffffffffffffff, 0xffffffffffffffff,
     0xffffffffffffffff},
    {0xfffffffe00000001, 0x0000000200000000, 0xfffffffe00000000, 0x0000000200000000, 1, 0},
    {0x2d319b2419b409a9, 0xff3d81e5df1aa419, 0xbc3e483afcb82947, 0xd40d49174aab1cc5, 0x3fb05b7a28266895,
     0x0c84ee012b39bf21},
    {0xffffffff00000001, 0x00000000ffffffff, 1, 0, 0, 0},
    {0x081188719d412dcc, 0xf729add87a4c32ec, 0x77f2209b1920022e, 0xe3374bee94938ae2, 0xb62b21f41f022094,
     0xcd08114b604fbff9},
    {{0x3dd0756649c0b528, 0x20e378e2a0d6ce38, 0x879c3afc541b4d6e, 0x6454868459a30eff, 0x812ff723614ede2b,
      0x4d3aadc2299e1513},
     {0x23043dad4b03a4fe, 0xa1bfa8bf7bb4a9ac, 0x8bade7562e83b050, 0xc6c3521968f4ffd9, 0xdd8002263969a840,
      0x2b78abc25a15c5e9}}};
__attribute__((noinline)) static void __ftl_p256_mul_c(unsigned long* r, const unsigned long* a,
                                                       const unsigned long* b) {
  unsigned long t[4];
  __ftl_mont_mul_n(r, a, b, __ftl_p256.p, 1, 4, t);
}
#if defined(__x86_64__)
#define __FTL_P256_REDUCE(A, B, C, D, TOP) \
  "movq " A ", %%rdx\n movq " A ", %%rax\n shlq $32, %%rax\n movq " A ", %%rcx\n shrq $32, %%rcx\n" \
  "addq %%rax, " B "\n adcq %%rcx, " C "\n mulxq 24(%[m]), %%rax, %%rcx\n adcq %%rax, " D "\n" TOP
#define __FTL_P256_STEP(A, B, C, D, E) \
  __FTL_P256_REDUCE(A, B, C, D, "adcq %%rcx, " E "\n movl $0, %%edx\n adcq $0, %%rdx\n movq %%rdx, " A "\n")
__attribute__((noinline)) static void __ftl_p256_mul_x(unsigned long* r, const unsigned long* a,
                                                       const unsigned long* b) {
  unsigned long t0, t1, t2, t3, t4, u;
  __asm__ volatile(
      __FTL_MONT_FIRST("%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[t4]")
      __FTL_P256_STEP("%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[t4]")
      __FTL_MONT_ROW("8", "%[t1]", "%[t2]", "%[t3]", "%[t4]", "%[t0]")
      __FTL_P256_STEP("%[t1]", "%[t2]", "%[t3]", "%[t4]", "%[t0]")
      __FTL_MONT_ROW("16", "%[t2]", "%[t3]", "%[t4]", "%[t0]", "%[t1]")
      __FTL_P256_STEP("%[t2]", "%[t3]", "%[t4]", "%[t0]", "%[t1]")
      __FTL_MONT_ROW("24", "%[t3]", "%[t4]", "%[t0]", "%[t1]", "%[t2]")
      __FTL_P256_STEP("%[t3]", "%[t4]", "%[t0]", "%[t1]", "%[t2]")
      __FTL_MONT_LAST("%[t4]", "%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[u]")
      : [t0] "=&r"(t0), [t1] "=&r"(t1), [t2] "=&r"(t2), [t3] "=&r"(t3), [t4] "=&r"(t4), [u] "=&r"(u)
      : [r] "r"(r), [a] "r"(a), [b] "r"(b), [m] "r"(__ftl_p256.p) : "rax", "rcx", "rdx", "cc", "memory");
}
#define __FTL_P256_HALF(A, B, C, D) __FTL_P256_REDUCE(A, B, C, D, "movq %%rcx, " A "\n adcq $0, " A "\n")
__attribute__((noinline)) static void __ftl_p256_square_x(unsigned long* r, const unsigned long* a) {
  if (r != a) memcpy(r, a, 32);
  __asm__ volatile(
      __FTL_MONT_SQUARE
      __FTL_P256_HALF("%%r8", "%%r9", "%%r10", "%%r11") __FTL_P256_HALF("%%r9", "%%r10", "%%r11", "%%r8")
      __FTL_P256_HALF("%%r10", "%%r11", "%%r8", "%%r9") __FTL_P256_HALF("%%r11", "%%r8", "%%r9", "%%r10")
      __FTL_MONT_JOIN
      : : [r] "r"(r), [m] "r"(__ftl_p256.p)
      : "rax", "rcx", "rdx", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "cc", "memory");
}
static void __ftl_p256_mul(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  if (!__FTL_CPU_HAS(__FTL_CPU_BMI2)) __ftl_p256_mul_c(r, a, b);
  else if (a == b) __ftl_p256_square_x(r, a);
  else __ftl_p256_mul_x(r, a, b);
}
static void __ftl_p256_add(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  unsigned long t0, t1, t2, t3, t4 = 0, u;
  __asm__ volatile(
      "movq (%[a]), %[t0]\n movq 8(%[a]), %[t1]\n movq 16(%[a]), %[t2]\n movq 24(%[a]), %[t3]\n"
      "addq (%[b]), %[t0]\n adcq 8(%[b]), %[t1]\n adcq 16(%[b]), %[t2]\n adcq 24(%[b]), %[t3]\n adcq $0, %[t4]\n"
      __FTL_MONT_LAST("%[t0]", "%[t1]", "%[t2]", "%[t3]", "%[t4]", "%[u]")
      : [t0] "=&r"(t0), [t1] "=&r"(t1), [t2] "=&r"(t2), [t3] "=&r"(t3), [t4] "+&r"(t4), [u] "=&r"(u)
      : [r] "r"(r), [a] "r"(a), [b] "r"(b), [m] "r"(__ftl_p256.p) : "rax", "rcx", "rdx", "cc", "memory");
}
static void __ftl_p256_sub(unsigned long* r, const unsigned long* a, const unsigned long* b) {
  unsigned long t0, t1, t2, t3, u;
  __asm__ volatile(
      "movq (%[a]), %[t0]\n movq 8(%[a]), %[t1]\n movq 16(%[a]), %[t2]\n movq 24(%[a]), %[t3]\n"
      "subq (%[b]), %[t0]\n sbbq 8(%[b]), %[t1]\n sbbq 16(%[b]), %[t2]\n sbbq 24(%[b]), %[t3]\n"
      "sbbq %%rax, %%rax\n movq %%rax, %%rcx\n shrq $32, %%rcx\n movq 24(%[m]), %[u]\n andq %%rax, %[u]\n"
      "addq %%rax, %[t0]\n adcq %%rcx, %[t1]\n adcq $0, %[t2]\n adcq %[u], %[t3]\n"
      "movq %[t0], (%[r])\n movq %[t1], 8(%[r])\n movq %[t2], 16(%[r])\n movq %[t3], 24(%[r])\n"
      : [t0] "=&r"(t0), [t1] "=&r"(t1), [t2] "=&r"(t2), [t3] "=&r"(t3), [u] "=&r"(u)
      : [r] "r"(r), [a] "r"(a), [b] "r"(b), [m] "r"(__ftl_p256.p) : "rax", "rcx", "cc", "memory");
}
#else
#define __ftl_p256_mul __ftl_p256_mul_c
#define __ftl_p256_add(r, a, b) __ftl_mod_add(r, a, b, __ftl_p256.p, 4)
#define __ftl_p256_sub(r, a, b) __ftl_mod_sub(r, a, b, __ftl_p256.p, 4)
#endif
static void __ftl_fe_mul(const struct __ftl_curve* c, unsigned long* r, const unsigned long* a,
                         const unsigned long* b) {
  if (c->n == 4) __ftl_p256_mul(r, a, b);
  else __ftl_mont_mul(r, a, b, c->p, c->p0, 6);
}
static void __ftl_fe_add(const struct __ftl_curve* c, unsigned long* r, const unsigned long* a,
                         const unsigned long* b) {
  if (c->n == 4) __ftl_p256_add(r, a, b);
  else __ftl_mod_add(r, a, b, c->p, 6);
}
static void __ftl_fe_sub(const struct __ftl_curve* c, unsigned long* r, const unsigned long* a,
                         const unsigned long* b) {
  if (c->n == 4) __ftl_p256_sub(r, a, b);
  else __ftl_mod_sub(r, a, b, c->p, 6);
}
#define __FTL_EC_MUL(r, a, b) __ftl_fe_mul(c, r, a, b)
#define __FTL_EC_ADD(r, a, b) __ftl_fe_add(c, r, a, b)
#define __FTL_EC_SUB(r, a, b) __ftl_fe_sub(c, r, a, b)
__attribute__((noinline)) static void __ftl_point_double(const struct __ftl_curve* c, struct __ftl_point* r) {
  __ftl_fe d, g, b, a, t, u;
  __FTL_EC_MUL(d, r->z, r->z), __FTL_EC_SUB(a, r->x, d), __FTL_EC_ADD(t, r->x, d), __FTL_EC_MUL(a, a, t);
  __FTL_EC_ADD(t, a, a), __FTL_EC_ADD(a, a, t);
  __FTL_EC_ADD(t, r->y, r->y), __FTL_EC_MUL(g, r->y, t), __FTL_EC_MUL(r->z, t, r->z);
  __FTL_EC_ADD(u, g, g), __FTL_EC_MUL(b, r->x, u), __FTL_EC_MUL(g, g, u);
  __FTL_EC_MUL(r->x, a, a), __FTL_EC_ADD(t, b, b), __FTL_EC_SUB(r->x, r->x, t);
  __FTL_EC_SUB(t, b, r->x), __FTL_EC_MUL(t, a, t), __FTL_EC_SUB(r->y, t, g);
}
static void __ftl_point_select(struct __ftl_point* r, const struct __ftl_point* a, unsigned long mask) {
  unsigned long* to = (unsigned long*)r;
  for (int i = 0; i < 18; ++i) to[i] ^= (to[i] ^ ((const unsigned long*)a)[i]) & mask;
}
__attribute__((noinline)) static unsigned long __ftl_point_add(const struct __ftl_curve* c, struct __ftl_point* r,
                                                               const struct __ftl_point* q, int affine) {
  struct __ftl_point p = *r;
  __ftl_fe zz, u, s, h, e, t, v;
  unsigned long p0 = __ftl_is_zero(p.z, c->n), q0 = __ftl_is_zero(q->z, c->n);
  if (!affine) {
    __FTL_EC_MUL(t, q->z, q->z), __FTL_EC_MUL(p.x, p.x, t), __FTL_EC_MUL(t, t, q->z), __FTL_EC_MUL(p.y, p.y, t);
  }
  __FTL_EC_MUL(zz, p.z, p.z), __FTL_EC_MUL(u, q->x, zz), __FTL_EC_MUL(s, zz, p.z), __FTL_EC_MUL(s, s, q->y);
  __FTL_EC_SUB(h, u, p.x), __FTL_EC_SUB(e, s, p.y);
  unsigned long same = __ftl_is_zero(h, c->n) & __ftl_is_zero(e, c->n) & ~p0 & ~q0;
  __FTL_EC_MUL(p.z, p.z, h);
  if (!affine) __FTL_EC_MUL(p.z, p.z, q->z);
  __FTL_EC_MUL(t, h, h), __FTL_EC_MUL(v, p.x, t), __FTL_EC_MUL(t, t, h), __FTL_EC_MUL(s, p.y, t);
  __FTL_EC_MUL(p.x, e, e), __FTL_EC_SUB(p.x, p.x, t), __FTL_EC_SUB(p.x, p.x, v), __FTL_EC_SUB(p.x, p.x, v);
  __FTL_EC_SUB(v, v, p.x), __FTL_EC_MUL(v, v, e), __FTL_EC_SUB(p.y, v, s);
  __ftl_point_select(&p, q, p0), __ftl_point_select(r, &p, ~q0);
  return same;
}
static void __ftl_pick(void* to, const void* from, int size, unsigned long k) {
#if defined(__FTL_CRYPTO_VEC)
  struct __ftl_v m[16];
  for (unsigned i = 1; i <= 16; ++i) m[i - 1] = __ftl_v_all32(0 - (((i ^ (unsigned)k) - 1) >> 31));
  for (int j = 0; j < size; j += 16) {
    struct __ftl_v r = __ftl_v_and(__ftl_v_load((const char*)from + j), m[0]);
    for (int i = 1; i < 16; ++i) r = __ftl_v_or(r, __ftl_v_and(__ftl_v_load((const char*)from + i * size + j), m[i]));
    __ftl_v_store((char*)to + j, r);
  }
#else
  unsigned long r[18] = {0};
  for (unsigned long i = 1; i <= 16; ++i) {
    unsigned long m = 0 - (((i ^ k) - 1) >> 63);
    for (int j = 0; j < size / 8; ++j, from = (const char*)from + 8) r[j] |= *(const unsigned long*)from & m;
  }
  memcpy(to, r, size);
#endif
}
static unsigned long __ftl_digit(const unsigned long* k, int n, int i, unsigned long* sign) {
  int at = 5 * i - 1;
  unsigned long w = i ? k[at >> 6] >> (at & 63) : k[0] << 1;
  if (i && (at & 63) > 58 && (at >> 6) + 1 < n) w |= k[(at >> 6) + 1] << (64 - (at & 63));
  w &= 63, *sign = 0 - (w >> 5);
  unsigned long d = (w + 1) >> 1;
  return (d ^ *sign) + (33 & *sign);
}
static void __ftl_point_sign(const struct __ftl_curve* c, struct __ftl_point* p, unsigned long sign) {
  static const __ftl_fe zero = {0};
  __ftl_fe y;
  __ftl_fe_sub(c, y, zero, p->y);
  for (int i = 0; i < c->n; ++i) p->y[i] ^= (p->y[i] ^ y[i]) & sign;
}
static void __ftl_point_mul(const struct __ftl_curve* c, struct __ftl_point* r, const unsigned long* k1,
                            const struct __ftl_point* p1, const unsigned long* k2, const struct __ftl_point* p2) {
  struct __ftl_point w[2][16], t;
  unsigned long sign;
  for (int l = 0; l < (k2 ? 2 : 1); ++l) {
    const struct __ftl_point* p = l ? p2 : p1;
    w[l][0] = *p;
    for (int i = 1; i < 16; ++i)
      if (i & 1) w[l][i] = w[l][i / 2], __ftl_point_double(c, &w[l][i]);
      else w[l][i] = w[l][i - 1], __ftl_point_add(c, &w[l][i], p, 1);
  }
  memset(r, 0, sizeof *r);
  for (int i = 64 * c->n / 5; i >= 0; --i) {
    for (int j = 0; j < 5; ++j) __ftl_point_double(c, r);
    for (int l = 0; l < (k2 ? 2 : 1); ++l) {
      __ftl_pick(&t, w[l], sizeof t, __ftl_digit(l ? k2 : k1, c->n, i, &sign));
      __ftl_point_sign(c, &t, sign);
      unsigned long same = __ftl_point_add(c, r, &t, 0);
      if (k2 && same) *r = t, __ftl_point_double(c, r);
    }
  }
  explicit_bzero(w, sizeof w), explicit_bzero(&t, sizeof t), explicit_bzero(&sign, sizeof sign);
}
static void __ftl_fe_inverse(const struct __ftl_curve* c, unsigned long* r, const unsigned long* a) {
  __ftl_mod_inverse(r, a, c->p, c->n);
  __ftl_fe_mul(c, r, r, c->pp), __ftl_fe_mul(c, r, r, c->pp);
}
static _Alignas(16) unsigned long __ftl_p256_table[26][16][8];
static int __ftl_p256_uses;
static int __ftl_p256_ready;
static void __ftl_p256_fill(void) {
  const struct __ftl_curve* c = &__ftl_p256;
  struct __ftl_point g = {{0}}, w[16];
  __ftl_fe z, zz, y, part[16];
  memcpy(g.x, c->g[0], 32), memcpy(g.y, c->g[1], 32), memcpy(g.z, c->one, 32);
  for (int i = 0; i < 26; ++i) {
    w[0] = g;
    for (int j = 1; j < 16; ++j)
      if (j & 1) w[j] = w[j / 2], __ftl_point_double(c, &w[j]);
      else w[j] = w[j - 1], __ftl_point_add(c, &w[j], &g, 0);
    memcpy(part[0], w[0].z, 32);
    for (int j = 1; j < 16; ++j) __ftl_p256_mul(part[j], part[j - 1], w[j].z);
    __ftl_fe_inverse(c, z, part[15]);
    for (int j = 15; j >= 0; --j) {
      if (j) __ftl_p256_mul(y, z, part[j - 1]), __ftl_p256_mul(z, z, w[j].z);
      else memcpy(y, z, 32);
      __ftl_p256_mul(zz, y, y), __ftl_p256_mul(y, y, zz);
      __ftl_p256_mul(__ftl_p256_table[i][j], w[j].x, zz), __ftl_p256_mul(__ftl_p256_table[i][j] + 4, w[j].y, y);
    }
    for (int j = 0; j < 10; ++j) __ftl_point_double(c, &g);
  }
  __atomic_store_n(&__ftl_p256_ready, 1, __ATOMIC_RELEASE);
}
static void __ftl_p256_base(struct __ftl_point* r, const unsigned long* k) {
  const struct __ftl_curve* c = &__ftl_p256;
  struct __ftl_point t = {{0}};
  unsigned long sign, xy[8];
  if (!__atomic_load_n(&__ftl_p256_ready, __ATOMIC_ACQUIRE)) {
    if (__atomic_fetch_add(&__ftl_p256_uses, 1, __ATOMIC_RELAXED) != 3) {
      memcpy(t.x, c->g[0], 32), memcpy(t.y, c->g[1], 32), memcpy(t.z, c->one, 32);
      __ftl_point_mul(c, r, k, &t, 0, 0);
      return;
    }
    __ftl_p256_fill();
  }
  memset(r, 0, sizeof *r);
  for (int i = 51; i >= 0; i -= i == 1 ? -49 : 2) {
    if (i == 50)
      for (int j = 0; j < 5; ++j) __ftl_point_double(c, r);
    unsigned long d = __ftl_digit(k, 4, i, &sign), some = 0 - ((d + 31) >> 5);
    __ftl_pick(xy, __ftl_p256_table[i / 2], 64, d);
    memcpy(t.x, xy, 32), memcpy(t.y, xy + 4, 32);
    for (int j = 0; j < 4; ++j) t.z[j] = c->one[j] & some;
    __ftl_point_sign(c, &t, sign);
    __ftl_point_add(c, r, &t, 1);
  }
  explicit_bzero(&t, sizeof t), explicit_bzero(xy, sizeof xy), explicit_bzero(&sign, sizeof sign);
}
static int __ftl_point_read(const struct __ftl_curve* c, struct __ftl_point* r, const unsigned char* p) {
  int n = c->n;
  __ftl_fe x, y, t, u;
  if (p[0] != 4) return 0;
  __ftl_from_be(x, p + 1, n), __ftl_from_be(y, p + 1 + 8 * n, n);
  if (!(__ftl_less(x, c->p, n) & __ftl_less(y, c->p, n))) return 0;
  memset(r, 0, sizeof *r);
  __ftl_fe_mul(c, r->x, x, c->pp), __ftl_fe_mul(c, r->y, y, c->pp), memcpy(r->z, c->one, 8 * n);
  __ftl_fe_mul(c, t, r->x, r->x);
  for (int i = 0; i < 3; ++i) __ftl_fe_sub(c, t, t, c->one);
  __ftl_fe_mul(c, t, t, r->x), __ftl_fe_add(c, t, t, c->b);
  __ftl_fe_mul(c, u, r->y, r->y);
  return memcmp(t, u, 8 * n) == 0;
}
static void __ftl_point_affine(const struct __ftl_curve* c, unsigned long* x, unsigned long* y,
                               const struct __ftl_point* p) {
  static const __ftl_fe one = {1};
  __ftl_fe z, zz;
  __ftl_fe_inverse(c, z, p->z);
  __ftl_fe_mul(c, zz, z, z), __ftl_fe_mul(c, x, p->x, zz), __ftl_fe_mul(c, x, x, one);
  if (y) __ftl_fe_mul(c, z, z, zz), __ftl_fe_mul(c, y, p->y, z), __ftl_fe_mul(c, y, y, one);
}
static unsigned long __ftl_p256_scalar(unsigned long* k, const unsigned char* p) {
  __ftl_from_be(k, p, 4);
  return __ftl_less(k, __ftl_p256.q, 4) & ~__ftl_is_zero(k, 4);
}
int __ftl_p256_public(unsigned char* out, const unsigned char* key) {
  struct __ftl_point r;
  __ftl_fe k, x, y;
  unsigned long ok = __ftl_p256_scalar(k, key);
  __ftl_p256_base(&r, k);
  __ftl_point_affine(&__ftl_p256, x, y, &r);
  out[0] = 4, __ftl_to_be(out + 1, x, 4), __ftl_to_be(out + 33, y, 4);
  explicit_bzero(k, sizeof k), explicit_bzero(&r, sizeof r);
  return (int)(ok & 1);
}
int __ftl_p256_ecdh(unsigned char* out, const unsigned char* key, const unsigned char* peer) {
  struct __ftl_point p, r;
  __ftl_fe k, x;
  if (!__ftl_point_read(&__ftl_p256, &p, peer)) return 0;
  unsigned long ok = __ftl_p256_scalar(k, key);
  __ftl_point_mul(&__ftl_p256, &r, k, &p, 0, 0);
  __ftl_point_affine(&__ftl_p256, x, 0, &r);
  __ftl_to_be(out, x, 4);
  explicit_bzero(k, sizeof k), explicit_bzero(&r, sizeof r), explicit_bzero(x, sizeof x);
  return (int)(ok & 1);
}
static void __ftl_ecdsa_digest(const struct __ftl_curve* c, unsigned long* z, const unsigned char* digest,
                               unsigned long size) {
  static const __ftl_fe zero = {0};
  unsigned char b[48] = {0};
  unsigned long most = 8 * (unsigned long)c->n, take = size < most ? size : most;
  memcpy(b + most - take, digest, take);
  __ftl_from_be(z, b, c->n);
  __ftl_mod_add(z, z, zero, c->q, c->n);
}
void __ftl_p256_digest(unsigned char* out, const unsigned char* digest, unsigned long size) {
  __ftl_fe z;
  __ftl_ecdsa_digest(&__ftl_p256, z, digest, size);
  __ftl_to_be(out, z, 4);
}
int __ftl_p256_sign(unsigned char* sig, const unsigned char* key, const unsigned char* nonce,
                    const unsigned char* digest, unsigned long size) {
  const struct __ftl_curve* c = &__ftl_p256;
  static const __ftl_fe zero = {0};
  struct __ftl_point p;
  __ftl_fe d, k, r, s, z;
  unsigned long ok = __ftl_p256_scalar(d, key) & __ftl_p256_scalar(k, nonce);
  __ftl_p256_base(&p, k);
  __ftl_point_affine(c, r, 0, &p);
  __ftl_mod_add(r, r, zero, c->q, 4);
  __ftl_ecdsa_digest(c, z, digest, size);
  __ftl_mod_inverse(k, k, c->q, 4), __ftl_mont_mul(k, k, c->qq, c->q, c->q0, 4);
  __ftl_mont_mul(s, d, c->qq, c->q, c->q0, 4), __ftl_mont_mul(s, s, r, c->q, c->q0, 4);
  __ftl_mod_add(s, s, z, c->q, 4), __ftl_mont_mul(s, s, k, c->q, c->q0, 4);
  ok &= ~__ftl_is_zero(r, 4) & ~__ftl_is_zero(s, 4);
  __ftl_to_be(sig, r, 4), __ftl_to_be(sig + 32, s, 4);
  explicit_bzero(d, sizeof d), explicit_bzero(k, sizeof k), explicit_bzero(&p, sizeof p);
  return (int)(ok & 1);
}
int __ftl_ecdsa_verify(int bits, const unsigned char* key, const unsigned char* digest, unsigned long size,
                       const unsigned char* sig) {
  const struct __ftl_curve* c = bits == 256 ? &__ftl_p256 : &__ftl_p384;
  int n = c->n;
  struct __ftl_point a, g, p;
  __ftl_fe r, s, z, u, t;
  if (!__ftl_point_read(c, &a, key)) return 0;
  __ftl_from_be(r, sig, n), __ftl_from_be(s, sig + 8 * n, n);
  if (__ftl_is_zero(r, n) | __ftl_is_zero(s, n) | ~__ftl_less(r, c->q, n) | ~__ftl_less(s, c->q, n)) return 0;
  __ftl_ecdsa_digest(c, z, digest, size);
  __ftl_mod_inverse(s, s, c->q, n), __ftl_mont_mul(s, s, c->qq, c->q, c->q0, n);
  __ftl_mont_mul(z, z, s, c->q, c->q0, n), __ftl_mont_mul(u, r, s, c->q, c->q0, n);
  memset(&g, 0, sizeof g), memcpy(g.x, c->g[0], 8 * n), memcpy(g.y, c->g[1], 8 * n), memcpy(g.z, c->one, 8 * n);
  if (n == 4 && __atomic_load_n(&__ftl_p256_ready, __ATOMIC_ACQUIRE)) {
    __ftl_p256_base(&p, z), __ftl_point_mul(c, &g, u, &a, 0, 0);
    if (__ftl_point_add(c, &p, &g, 0)) p = g, __ftl_point_double(c, &p);
  } else {
    __ftl_point_mul(c, &p, z, &g, u, &a);
  }
  if (__ftl_is_zero(p.z, n)) return 0;
  for (int again = 0; again < 2; ++again) {
    __ftl_fe_mul(c, t, r, c->pp), __ftl_fe_mul(c, t, t, p.z), __ftl_fe_mul(c, t, t, p.z);
    if (memcmp(t, p.x, 8 * n) == 0) return 1;
    unsigned long carry = 0;
    for (int i = 0; i < n; ++i) {
      unsigned __int128 v = (unsigned __int128)r[i] + c->q[i] + carry;
      r[i] = (unsigned long)v, carry = (unsigned long)(v >> 64);
    }
    if (carry || !__ftl_less(r, c->p, n)) return 0;
  }
  return 0;
}
