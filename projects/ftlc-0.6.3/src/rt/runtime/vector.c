// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_VEC_POISON 0
#ifdef __cplusplus
[[ftl::hooks(vec_layout = __ftl_vec, vec_data = p, vec_size = n, vec_cap = cap)]]
#endif
struct __ftl_vec { char* p; long n; long cap; };
void* aligned_alloc(unsigned long al, unsigned long n);
__attribute__((noinline)) static char* __ftl_vec_alloc_aligned(long bytes, long al) {
  return (char*)aligned_alloc((unsigned long)al, (unsigned long)bytes);
}
static char* __ftl_vec_alloc(long bytes, long esz) {
  return bytes <= 1024 || (esz & -esz) <= 16 ? (char*)malloc((unsigned long)bytes) : __ftl_vec_alloc_aligned(bytes, esz & -esz);
}
__attribute__((noinline)) char* __ftl_vec_reservation(long bytes) {
  unsigned long lim[2];
  if (__builtin_syscall(__FTL_NR_getrlimit, 9, (long)lim) == 0 && lim[0] != ~0UL) return 0;
  long len = bytes < (1L << 28) ? 1L << 32 : (bytes * 16 + 2097151) & ~2097151L;
  char* h = __ftl_mmap_aligned(len, 2097152, 34 | 0x4000);
  if (!h) return 0;
  __ftl_huge(h, len);
  __ftl_mem_live += len - 16;
  *(long*)h = (len - 16) | (255L << 48);
  *(long*)(h + 8) = __FTL_TAG(h + 16);
  return h + 16;
}
__attribute__((noinline)) int __ftl_vec_set_capacity_slow(struct __ftl_vec* v, long c, long esz) {
  if ((unsigned long)(c | esz) >> 23 && (unsigned long)c > 0x7fffffffffffUL / (unsigned long)esz)
    __ftl_out_of_memory();
  long bytes = c * esz;
  char* o = v->p;
  long w = 0, room = 0, hc = o ? __ftl_hl_class(o) : 0;
  if (hc) {
    room = hc << 4;
  } else if (o && *(long*)(o - 8) == __FTL_TAG(o)) {
    w = *(long*)(o - 16);
//@cuda
    if (w >> 48 < 105 || w >> 48 == 255) room = w & 0xfffffffffff0L;
//@else
    if (w >> 48 < 105 || w >> 48 == 255) room = w & 0xffffffffffffL;
//@end-cuda
  }
  long keep = v->n * esz;
  if (bytes <= room || (w && __ftl_grow_in_place(o, w, (unsigned long)bytes))) {
    if (__FTL_VEC_POISON) memset(o + keep, 0xAB, (unsigned long)(bytes - keep));
    v->cap = c;
    return 0;
  }
  char* p = o && bytes >= 16777216 && (esz & -esz) <= 16 && !__FTL_VEC_POISON ? __ftl_vec_reservation(bytes) : 0;
  int zeroed = 1;
  if (!p) {
    p = __ftl_vec_alloc(bytes, esz);
    zeroed = __ftl_last_block_zeroed;
    if (!p) p = __ftl_alloc(bytes);
    else if (bytes <= 1024) zeroed = 0;
  }
  if (__FTL_VEC_POISON) {
    memset(p + keep, 0xAB, (unsigned long)(bytes - keep));
    zeroed = 0;
  }
  if (o) {
    memcpy(p, o, (unsigned long)keep);
    __ftl_free_later(o);
  }
  v->p = p;
  v->cap = c;
  return zeroed;
}
int __ftl_um_vec_set_capacity(struct __ftl_vec* v, long c, long esz) {
  if ((unsigned long)(c | esz) >> 23 && (unsigned long)c > 0x7fffffffffffUL / (unsigned long)esz)
    __ftl_out_of_memory();
  long bytes = c * esz, keep = v->n * esz;
  char* o = v->p;
  if (bytes <= 0) {
    v->cap = c;
    return 0;
  }
  char* p = (esz & -esz) > 16 ? __ftl_vec_alloc_aligned(bytes, esz & -esz) : (char*)malloc((unsigned long)bytes);
  if (!p) p = __ftl_alloc(bytes);
  if (__FTL_VEC_POISON) memset(p + keep, 0xAB, (unsigned long)(bytes - keep));
  if (o) {
    memcpy(p, o, (unsigned long)keep);
    __ftl_free_later(o);
  }
  v->p = p;
  v->cap = c;
  return 0;
}
void __ftl_um_all(void) {
  (void)__ftl_um_alloc, (void)__ftl_um_node_free, (void)__ftl_um_calloc, (void)__ftl_um_alloc_exc, (void)__ftl_um_aligned;
  (void)__ftl_um_alloc_aligned, (void)__ftl_um_vec_set_capacity, (void)__ftl_um_str_usable_for;
}
int __ftl_vec_set_capacity(struct __ftl_vec* v, long c, long esz) {
  if (!__FTL_VEC_POISON && !v->p && !((unsigned long)(c | esz) >> 23) && c * esz <= 1024) {
    long k = (c * esz + 15) >> 4;
    char* p = __ftl_free_lists[k];
    if (p) {
      if (__FTL_HARD) __ftl_pop(&__ftl_free_lists[k], p);
      else __ftl_free_lists[k] = *(char**)p;
      v->p = p;
      v->cap = c;
      return 0;
    }
  }
  return __ftl_vec_set_capacity_slow(v, c, esz);
}
long __ftl_vec_floor;
__attribute__((noinline)) void __ftl_vec_reserve(struct __ftl_vec* v, long need, long esz) {
  if (need <= v->cap) return;
  long c = v->n * 2;
  if (c < need) c = need;
  if ((unsigned long)c * (unsigned long)esz < (unsigned long)__ftl_vec_floor && esz <= 64) c = __ftl_vec_floor / esz;
  __ftl_vec_set_capacity(v, c, esz);
}
__attribute__((noinline)) void __ftl_vec_free(struct __ftl_vec* v) {
  free(v->p);
  v->p = 0;
  v->n = 0;
  v->cap = 0;
}
void* __ftl_vecx_slot(struct __ftl_vec* v, long esz, char** np) {
  if (v->n < v->cap) {
    *np = 0;
    return v->p + v->n * esz;
  }
  long c = v->n ? v->n * 2 : 1;
  if ((unsigned long)c > 0x7fffffffffffUL / (unsigned long)esz) __ftl_alloc(-1);
  char* p = (esz & -esz) > 16 ? __ftl_vec_alloc_aligned(c * esz, esz & -esz) : (char*)malloc((unsigned long)(c * esz));
  if (!p) p = __ftl_alloc(c * esz);
  if (__FTL_VEC_POISON) memset(p, 0xAB, (unsigned long)(c * esz));
  *np = p;
  return p + v->n * esz;
}
void __ftl_vecx_finish(struct __ftl_vec* v, char* np) {
  if (np) {
    __ftl_free_later(v->p);
    v->p = np;
    v->cap = v->n ? v->n * 2 : 1;
  }
  v->n++;
}
void* __ftl_vec_push_slot(struct __ftl_vec* v, long esz) {
  if (v->n == v->cap) __ftl_vec_reserve(v, v->n + 1, esz);
  return v->p + (v->n++) * esz;
}
__attribute__((noinline)) void __ftl_vec_regrow_zeroed(struct __ftl_vec* v, long c, long n, long esz) {
  long o = v->n;
  if (!__ftl_vec_set_capacity(v, c, esz)) memset(v->p + o * esz, 0, (unsigned long)((n - o) * esz));
}
void __ftl_vec_assign_fill(struct __ftl_vec* v, long n, const char* x, long esz) {
  unsigned long w = 0, w2 = 0;
  if (esz <= 8) memcpy(&w, x, (unsigned long)esz);
  else memcpy(&w, x, 8), memcpy(&w2, x + 8, (unsigned long)(esz - 8));
  if (n < 0) n = 0;
  int zeroed = 0;
  if (n > v->cap) {
    if ((unsigned long)n > 0x7fffffffffffUL / (unsigned long)esz) __ftl_alloc(-1);
    char* p = (char*)malloc((unsigned long)(n * esz));
    zeroed = n * esz > 1024 && __ftl_last_block_zeroed && !__FTL_VEC_POISON;
    if (!p) p = __ftl_alloc(n * esz), zeroed = 0;
    free(v->p);
    v->p = p;
    v->cap = n;
  }
  v->n = n;
  unsigned long bytes = (unsigned long)(n * esz);
  if (!bytes) return;
  unsigned long b0 = w & 0xff, rep = b0 * 0x0101010101010101UL;
  unsigned long mask = esz >= 8 ? ~0UL : (1UL << (esz * 8)) - 1;
  if ((w & mask) == (rep & mask) && (esz <= 8 || w2 == (rep & (esz >= 16 ? ~0UL : (1UL << ((esz - 8) * 8)) - 1)))) {
    if (b0 || !zeroed) memset(v->p, (int)b0, bytes);
    return;
  }
  if (esz == 4) {
    unsigned int* q = (unsigned int*)v->p;
    for (long k = 0; k < n; k++) q[k] = (unsigned int)w;
  } else if (esz == 8) {
    unsigned long* q = (unsigned long*)v->p;
    for (long k = 0; k < n; k++) q[k] = w;
  } else if (esz == 2) {
    unsigned short* q = (unsigned short*)v->p;
    for (long k = 0; k < n; k++) q[k] = (unsigned short)w;
  } else {
    char one[16];
    memcpy(one, &w, 8), memcpy(one + 8, &w2, 8);
    for (long k = 0; k < n; k++) memcpy(v->p + k * esz, one, (unsigned long)esz);
  }
}
void __ftl_vec_resize(struct __ftl_vec* v, long n, long esz) {
  long o = v->n;
  if (n > v->cap) __ftl_vec_regrow_zeroed(v, o * 2 < n ? n : o * 2, n, esz);
  else if (n > o) memset(v->p + o * esz, 0, (unsigned long)((n - o) * esz));
  v->n = n;
}
void __ftl_vec_resize_uninit(struct __ftl_vec* v, long n, long esz) {
  if (n > v->cap) __ftl_vec_set_capacity(v, v->n * 2 < n ? n : v->n * 2, esz);
  v->n = n;
}
char* __ftl_vec_insert_gap(struct __ftl_vec* v, long at, long cnt, long esz) {
  if (v->n + cnt > v->cap) __ftl_vec_reserve(v, v->n + cnt, esz);
  char* p = v->p + at * esz;
  long tail = (v->n - at) * esz;
  v->n += cnt;
  if (tail > 0) memmove(p + cnt * esz, p, (unsigned long)tail);
  memset(p, 0, (unsigned long)(cnt * esz));
  return p;
}
__attribute__((noinline)) void __ftl_vec_insert_copy(char* vp, long at, const char* src, long cnt, long esz) {
  struct __ftl_vec* v = (struct __ftl_vec*)vp;
  if (v->n + cnt > v->cap) __ftl_vec_reserve(v, v->n + cnt, esz);
  char* p = v->p + at * esz;
  long tail = (v->n - at) * esz;
  v->n += cnt;
  if (tail > 0) memmove(p + cnt * esz, p, (unsigned long)tail);
  memcpy(p, src, (unsigned long)(cnt * esz));
}
void __ftl_vec_erase(struct __ftl_vec* v, long at, long cnt, long esz) {
  char* p = v->p + at * esz;
  long tail = (v->n - at - cnt) * esz;
  if (tail > 0) memmove(p, p + cnt * esz, (unsigned long)tail);
  if (__FTL_VEC_POISON) memset(p + (tail > 0 ? tail : 0), 0xAB, (unsigned long)(cnt * esz));
  v->n -= cnt;
}
void __ftl_vec_copy(struct __ftl_vec* d, struct __ftl_vec* s, long esz, int kind);
void __ftl_elem_copy(char* d, char* s, long esz, int kind) {
  if (kind == 1) __ftl_str_copy((struct __ftl_string*)d, (struct __ftl_string*)s);
  else if ((kind & 255) == 2) __ftl_vec_copy((struct __ftl_vec*)d, (struct __ftl_vec*)s, kind >> 8, 0);
  else memcpy(d, s, (unsigned long)esz);
}
void __ftl_str_free(struct __ftl_string* s);
__attribute__((noinline)) static void __ftl_vec_drop(struct __ftl_vec* d, long from, long esz, int kind) {
  for (long i = from; i < d->n; i++)
    if (kind == 1) __ftl_str_free((struct __ftl_string*)(d->p + i * esz));
    else free(((struct __ftl_vec*)(d->p + i * esz))->p);
}
void __ftl_vec_copy(struct __ftl_vec* d, struct __ftl_vec* s, long esz, int kind) {
  if (s->n == 0) {
    if (kind && d->n) __ftl_vec_drop(d, 0, esz, kind);
    d->n = 0;
    return;
  }
  if (d == s) return;
  if (kind == 0) {
    if (s->n > d->cap) {
      char* p = __ftl_vec_alloc(s->n * esz, esz);
      if (!p) p = __ftl_alloc(s->n * esz);
      __ftl_free_later(d->p);
      d->p = p;
      d->cap = s->n;
    }
    long n = s->n;
    d->n = n;
    memcpy(d->p, s->p, (unsigned long)(n * esz));
    return;
  }
  if (d->n > s->n) __ftl_vec_drop(d, s->n, esz, kind);
  __ftl_vec_resize(d, s->n, esz);
  for (long i = 0; i < s->n; i++) __ftl_elem_copy(d->p + i * esz, s->p + i * esz, esz, kind);
}
void __ftl_vec_fill_copy(struct __ftl_vec* v, char* val, long esz, int kind) {
  long n = v->n;
  if (kind == 0 && esz == 8) {
    long x = *(long*)val, *p = (long*)v->p;
    for (long i = 0; i < n; i++) p[i] = x;
    return;
  }
  if (kind == 0 && esz == 4) {
    int x = *(int*)val, *p = (int*)v->p;
    for (long i = 0; i < n; i++) p[i] = x;
    return;
  }
  if (kind == 0 && esz == 1) {
    memset(v->p, *val, (unsigned long)n);
    return;
  }
  for (long i = 0; i < n; i++) __ftl_elem_copy(v->p + i * esz, val, esz, kind);
}
long __ftl_reverse16(char* lo, char* hi, long esz);
#if defined(__aarch64__)
#define __ftl_reverse_blocks(turn) \
  for (; n >= 32 / esz; p += 16, n -= 32 / esz) { \
    unsigned long *a = (unsigned long*)p, *b = (unsigned long*)(p + n * esz) - 2, x = a[0], y = a[1], u = b[0], v = b[1]; \
    a[0] = turn(v), a[1] = turn(u), b[0] = turn(y), b[1] = turn(x); \
  }
static inline unsigned long __ftl_turn8(unsigned long x) { return x; }
static inline unsigned long __ftl_turn4(unsigned long x) { return x >> 32 | x << 32; }
static inline unsigned long __ftl_turn2(unsigned long x) {
  x = x >> 32 | x << 32;
  return (x >> 16 & 0x0000ffff0000ffffUL) | (x & 0x0000ffff0000ffffUL) << 16;
}
#endif
void __ftl_reverse(char* p, long n, long esz) {
#if defined(__aarch64__)
  if (esz == 8) { __ftl_reverse_blocks(__ftl_turn8) }
  else if (esz == 4) { __ftl_reverse_blocks(__ftl_turn4) }
  else if (esz == 2) { __ftl_reverse_blocks(__ftl_turn2) }
  else if (esz == 1) { __ftl_reverse_blocks(__builtin_bswap64) }
#endif
  if (esz == 4 || esz == 8) {
    long k = __ftl_reverse16(p, p + n * esz, esz);
    p += k * esz;
    n -= 2 * k;
  }
  if (esz == 8) {
    long* a = (long*)p;
    for (long i = 0, j = n - 1; i < j; i++, j--) { long t = a[i]; a[i] = a[j]; a[j] = t; }
    return;
  }
  if (esz == 4) {
    int* a = (int*)p;
    for (long i = 0, j = n - 1; i < j; i++, j--) { int t = a[i]; a[i] = a[j]; a[j] = t; }
    return;
  }
  if (esz == 1) {
    for (; n >= 16; p += 8, n -= 16) {
      unsigned long a = *(unsigned long*)p, b = *(unsigned long*)(p + n - 8);
      *(unsigned long*)p = __builtin_bswap64(b);
      *(unsigned long*)(p + n - 8) = __builtin_bswap64(a);
    }
    for (long i = 0, j = n - 1; i < j; i++, j--) { char t = p[i]; p[i] = p[j]; p[j] = t; }
    return;
  }
  for (long i = 0, j = n - 1; i < j; i++, j--) {
    char* a = p + i * esz;
    char* b = p + j * esz;
    long k = 0;
    for (; k + 8 <= esz; k += 8) {
      long t = *(long*)(a + k);
      *(long*)(a + k) = *(long*)(b + k);
      *(long*)(b + k) = t;
    }
    for (; k < esz; k++) {
      char t = a[k];
      a[k] = b[k];
      b[k] = t;
    }
  }
}
#ifdef __cplusplus
#define FTL_SORT(NAME, T, LESS)                                                                               \
  static void NAME##_sift(T* a, long i, long n) {                                                             \
    T v = a[i];                                                                                               \
    for (long c; (c = 2 * i + 1) < n; i = c) {                                                                \
      if (c + 1 < n && LESS(a[c], a[c + 1])) c++;                                                             \
      if (!LESS(v, a[c])) break;                                                                              \
      a[i] = a[c];                                                                                            \
    }                                                                                                         \
    a[i] = v;                                                                                                 \
  }                                                                                                           \
  static void NAME##_intro(T* a, long n, int depth) {                                                         \
    while (n > 16) {                                                                                          \
      if (depth-- == 0) {                                                                                     \
        for (long i = n / 2; i-- > 0;) NAME##_sift(a, i, n);                                                  \
        for (long m = n - 1; m > 0; m--) { T t = a[0]; a[0] = a[m]; a[m] = t; NAME##_sift(a, 0, m); }         \
        return;                                                                                               \
      }                                                                                                       \
      T x = a[0], y = a[n / 2], z = a[n - 1];                                                                 \
      T piv = LESS(x, y) ? (LESS(y, z) ? y : (LESS(x, z) ? z : x)) : (LESS(x, z) ? x : (LESS(y, z) ? z : y)); \
      long i = 0, j = n - 1;                                                                                  \
      while (1) {                                                                                             \
        while (LESS(a[i], piv)) i++;                                                                          \
        while (LESS(piv, a[j])) j--;                                                                          \
        if (i >= j) break;                                                                                    \
        T t = a[i]; a[i] = a[j]; a[j] = t;                                                                    \
        i++; j--;                                                                                             \
      }                                                                                                       \
      if (j + 1 < n - j - 1) { NAME##_intro(a, j + 1, depth); a += j + 1; n -= j + 1; }                       \
      else { NAME##_intro(a + j + 1, n - j - 1, depth); n = j + 1; }                                          \
    }                                                                                                         \
    for (long i = 1; i < n; i++) {                                                                            \
      T v = a[i]; long k = i;                                                                                 \
      if (LESS(v, a[0])) for (; k; k--) a[k] = a[k - 1];                                                      \
      else for (; LESS(v, a[k - 1]); k--) a[k] = a[k - 1];                                                    \
      a[k] = v;                                                                                               \
    }                                                                                                         \
  }                                                                                                           \
  void NAME(T* a, long n) {                                                                                   \
    int depth = 0;                                                                                            \
    for (long k = n; k > 1; k >>= 1) depth += 2;                                                              \
    NAME##_intro(a, n, depth);                                                                                \
  }
#define FTL_LT(x, y) ((x) < (y))
FTL_SORT(__ftl_qsort_i32, int, FTL_LT)
FTL_SORT(__ftl_qsort_u32, unsigned int, FTL_LT)
FTL_SORT(__ftl_qsort_i64, long, FTL_LT)
FTL_SORT(__ftl_qsort_u64, unsigned long, FTL_LT)
FTL_SORT(__ftl_qsort_f64, double, FTL_LT)
#define FTL_RCOUNT(k) \
  if ((k) < ND) cnt[((k) << DB) + ((x >> ((k) * DB)) & MASK)]++;
#define FTL_RADIX(NAME, T, KEYBITS, D)                                                           \
  int NAME(T* a, long n) { \
    enum { DB = D, ND = (KEYBITS + D - 1) / D, MASK = (1 << D) - 1 };                                    \
    if (n > 0xffffffffL) return 0;                                                               \
    unsigned* cnt = (unsigned*)calloc((unsigned long)ND << D, sizeof(unsigned));                 \
    T* tmp = cnt ? (T*)malloc((unsigned long)n * sizeof(T)) : 0;                                 \
    if (!tmp) {                                                                                  \
      free(cnt);                                                                                 \
      return 0;                                                                                  \
    }                                                                                            \
    for (long i = 0; i < n; i++) {                                                               \
      T x = a[i];                                                                                \
      FTL_RCOUNT(0) FTL_RCOUNT(1) FTL_RCOUNT(2) FTL_RCOUNT(3)                                    \
      FTL_RCOUNT(4) FTL_RCOUNT(5) FTL_RCOUNT(6) FTL_RCOUNT(7)                                    \
    }                                                                                            \
    T* src = a;                                                                                  \
    T* dst = tmp;                                                                                \
    for (int d = 0; d < ND; d++) {                                                               \
      unsigned* c = cnt + ((unsigned long)d << D);                                               \
      int shift = d * D;                                                                         \
      if (c[(src[0] >> shift) & MASK] == (unsigned)n) continue;                                  \
      unsigned sum = 0;                                                                          \
      for (int i = 0; i <= MASK; i++) { unsigned k = c[i]; c[i] = sum; sum += k; }              \
      for (long i = 0; i < n; i++) { T x = src[i]; dst[c[(x >> shift) & MASK]++] = x; }          \
      T* t = src; src = dst; dst = t;                                                            \
    }                                                                                            \
    if (src != a) memcpy(a, src, (unsigned long)n * sizeof(T));                                  \
    free(tmp);                                                                                   \
    free(cnt);                                                                                   \
    return 1;                                                                                    \
  }
FTL_RADIX(__ftl_radix8_u32, unsigned, 32, 8)
FTL_RADIX(__ftl_radix11_u32, unsigned, 32, 11)
FTL_RADIX(__ftl_radix8_u64, unsigned long, 64, 8)
FTL_RADIX(__ftl_radix11_u64, unsigned long, 64, 11)
#define FTL_SORTED(a, n)                                   \
  do {                                                     \
    long up_ = 1;                                          \
    while (up_ < (n) && (a)[up_ - 1] <= (a)[up_]) up_++;   \
    if (up_ >= (n)) return;                                \
  } while (0)
int __ftl_radix_u32(unsigned* a, long n) { return n > 8192 ? __ftl_radix11_u32(a, n) : __ftl_radix8_u32(a, n); }
int __ftl_radix_u64(unsigned long* a, long n) { return n > 8192 ? __ftl_radix11_u64(a, n) : __ftl_radix8_u64(a, n); }
void __ftl_sort_i32(int* a, long n) {
  if (n < 256) { __ftl_qsort_i32(a, n); return; }
  FTL_SORTED(a, n);
  unsigned* u = (unsigned*)a;
  for (long i = 0; i < n; i++) u[i] ^= 0x80000000u;
  int ok = __ftl_radix_u32(u, n);
  for (long i = 0; i < n; i++) u[i] ^= 0x80000000u;
  if (!ok) __ftl_qsort_i32(a, n);
}
void __ftl_sort_u32(unsigned* a, long n) {
  if (n < 256) { __ftl_qsort_u32(a, n); return; }
  FTL_SORTED(a, n);
  if (!__ftl_radix_u32(a, n)) __ftl_qsort_u32(a, n);
}
void __ftl_sort_u64(unsigned long* a, long n) {
  if (n < 256) { __ftl_qsort_u64(a, n); return; }
  FTL_SORTED(a, n);
  if (!__ftl_radix_u64(a, n)) __ftl_qsort_u64(a, n);
}
void __ftl_sort_i64(long* a, long n) {
  if (n < 256) { __ftl_qsort_i64(a, n); return; }
  FTL_SORTED(a, n);
  unsigned long* u = (unsigned long*)a;
  for (long i = 0; i < n; i++) u[i] ^= 0x8000000000000000UL;
  int ok = __ftl_radix_u64(u, n);
  for (long i = 0; i < n; i++) u[i] ^= 0x8000000000000000UL;
  if (!ok) __ftl_qsort_i64(a, n);
}
void __ftl_sort_f64(double* a, long n) {
  if (n < 256) { __ftl_qsort_f64(a, n); return; }
  unsigned long* u = (unsigned long*)a;
  for (long i = 0; i < n; i++)
    if (a[i] != a[i]) { __ftl_qsort_f64(a, n); return; }
  for (long i = 0; i < n; i++) u[i] = (u[i] >> 63) ? ~u[i] : u[i] | 0x8000000000000000UL;
  int ok = __ftl_radix_u64(u, n);
  for (long i = 0; i < n; i++) u[i] = (u[i] >> 63) ? u[i] & 0x7fffffffffffffffUL : ~u[i];
  if (!ok) __ftl_qsort_f64(a, n);
}
int __ftl_str_less(struct __ftl_string a, struct __ftl_string b) { return __ftl_str_cmp(&a, &b) < 0; }
#define FTL_STRLT(x, y) (__ftl_str_less((x), (y)))
FTL_SORT(__ftl_qsort_str, struct __ftl_string, FTL_STRLT)
struct __ftl_skey { unsigned long k; unsigned idx; unsigned rem; };
static void __ftl_skey_load(struct __ftl_skey* e, struct __ftl_string* a, long d) {
  struct __ftl_string* s = a + e->idx;
  long r = __ftl_slen(s) - d;
  const unsigned char* p = (const unsigned char*)__ftl_sdata(s) + d;
  unsigned long k = 0;
  if (r >= 8) k = __builtin_bswap64(*(const unsigned long*)p);
  else
    for (long i = 0; i < r; i++) k |= (unsigned long)p[i] << (56 - 8 * i);
  e->k = k;
  e->rem = r > 8 ? 9 : (unsigned)r;
}
static int __ftl_skey_cmp(struct __ftl_skey* x, struct __ftl_skey* y, struct __ftl_string* a, long d) {
  if (x->k != y->k) return x->k < y->k ? -1 : 1;
  if (x->rem != y->rem || x->rem < 9) return (int)x->rem - (int)y->rem;
  struct __ftl_string* s = a + x->idx;
  struct __ftl_string* t = a + y->idx;
  return __ftl_cmp_bytes(__ftl_sdata(s) + d + 8, __ftl_slen(s) - d - 8, __ftl_sdata(t) + d + 8, __ftl_slen(t) - d - 8);
}
static void __ftl_skey_sift(struct __ftl_skey* e, long i, long n, struct __ftl_string* a, long d) {
  struct __ftl_skey v = e[i];
  for (long c; (c = 2 * i + 1) < n; i = c) {
    if (c + 1 < n && __ftl_skey_cmp(&e[c], &e[c + 1], a, d) < 0) c++;
    if (__ftl_skey_cmp(&v, &e[c], a, d) >= 0) break;
    e[i] = e[c];
  }
  e[i] = v;
}
static void __ftl_mkqs(struct __ftl_skey* e, long n, long d, int fresh, int budget, struct __ftl_string* a) {
  while (n > 1) {
    if (fresh)
      for (long i = 0; i < n; i++) __ftl_skey_load(&e[i], a, d);
    if (n <= 16 || budget-- == 0) {
      if (n <= 16) {
        for (long i = 1; i < n; i++) {
          struct __ftl_skey v = e[i];
          long k = i - 1;
          while (k >= 0 && __ftl_skey_cmp(&v, &e[k], a, d) < 0) { e[k + 1] = e[k]; k--; }
          e[k + 1] = v;
        }
      } else {
        for (long i = n / 2; i-- > 0;) __ftl_skey_sift(e, i, n, a, d);
        for (long m = n - 1; m > 0; m--) {
          struct __ftl_skey t = e[0]; e[0] = e[m]; e[m] = t;
          __ftl_skey_sift(e, 0, m, a, d);
        }
      }
      return;
    }
    struct __ftl_skey* x = &e[n / 4];
    struct __ftl_skey* y = &e[n / 2];
    struct __ftl_skey* z = &e[n - 1 - n / 4];
#define FTL_SKLT(p, q) ((p)->k < (q)->k || ((p)->k == (q)->k && (p)->rem < (q)->rem))
    struct __ftl_skey* m = FTL_SKLT(x, y) ? (FTL_SKLT(y, z) ? y : FTL_SKLT(x, z) ? z : x)
                                          : (FTL_SKLT(x, z) ? x : FTL_SKLT(y, z) ? z : y);
    unsigned long pk = m->k;
    unsigned pr = m->rem;
    long lt = 0, i = 0, gt = n;
    while (i < gt) {
      unsigned long k = e[i].k;
      int c = k < pk ? -1 : k > pk ? 1 : e[i].rem < pr ? -1 : e[i].rem > pr;
      if (c < 0) {
        struct __ftl_skey t = e[i]; e[i] = e[lt]; e[lt] = t;
        lt++, i++;
      } else if (c > 0) {
        gt--;
        struct __ftl_skey t = e[i]; e[i] = e[gt]; e[gt] = t;
      } else {
        i++;
      }
    }
#undef FTL_SKLT
    long nl = lt, ne = gt - lt, ng = n - gt;
    int deeper = pr == 9;
    if (!deeper) ne = 0;
    if (nl >= ne && nl >= ng) {
      __ftl_mkqs(e + lt, ne, d + 8, 1, budget + 1, a);
      __ftl_mkqs(e + gt, ng, d, 0, budget, a);
      fresh = 0;
    } else if (ng >= ne) {
      __ftl_mkqs(e, nl, d, 0, budget, a);
      __ftl_mkqs(e + lt, ne, d + 8, 1, budget + 1, a);
      e += gt, n = ng, fresh = 0;
    } else {
      __ftl_mkqs(e, nl, d, 0, budget, a);
      __ftl_mkqs(e + gt, ng, d, 0, budget, a);
      e += lt, n = ne, d += 8, fresh = 1, budget++;
    }
    if (nl >= ne && nl >= ng) n = nl;
  }
}
void __ftl_sort_str(struct __ftl_string* a, long n) {
  if (n < 64 || n > 0xffffffffL) { __ftl_qsort_str(a, n); return; }
  struct __ftl_skey* e = (struct __ftl_skey*)malloc((unsigned long)n * sizeof(struct __ftl_skey));
  struct __ftl_string* t = e ? (struct __ftl_string*)malloc((unsigned long)n * sizeof(struct __ftl_string)) : 0;
  if (!t) {
    free(e);
    __ftl_qsort_str(a, n);
    return;
  }
  for (long i = 0; i < n; i++) e[i].idx = (unsigned)i;
  int budget = 2 * (64 - __builtin_clzll((unsigned long)n)) + 64;
  __ftl_mkqs(e, n, 0, 1, budget, a);
  for (long i = 0; i < n; i++) t[i] = a[e[i].idx];
  memcpy(a, t, (unsigned long)n * sizeof(struct __ftl_string));
  free(t);
  free(e);
}
#endif
