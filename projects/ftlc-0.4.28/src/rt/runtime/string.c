// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

long __ftl_str_usable(char* p) {
  long hc = __ftl_hl_class(p);
  return hc ? hc << 4 : *(long*)(p - 16) & 0xffffffffffffL;
}
int __builtin_is_constant_evaluated(void);
static inline long __ftl_str_usable_for(char* p, long c) {
  return c <= 1024 && !__builtin_is_constant_evaluated() ? (c + 15) & ~15L : __ftl_str_usable(p);
}
long __ftl_um_str_usable_for(char* p, long c) {
  return __builtin_is_constant_evaluated() ? __ftl_str_usable(p) : c;
}
void __ftl_str_reserve(struct __ftl_string* s, long need) {
  long cap = __ftl_scap(s);
  if (need <= cap) return;
  long c = (cap + 1) * 2;
  if (c < need + 1) c = need + 1;
  if (c < 32) c = 32;
  long len = __ftl_slen(s);
  char* p = (char*)malloc((unsigned long)c);
  if (!p) __ftl_out_of_memory();
  memcpy(p, __ftl_sdata(s), (unsigned long)len);
  p[len] = 0;
  if (s->cap < 0) __ftl_free_later(s->p);
  s->p = p;
  s->n = len;
  s->cap = c | (long)0x8000000000000000UL;
}
void __ftl_str_free(struct __ftl_string* s) {
  if (((signed char*)s)[23] < 0) free(s->p);
  s->p = 0;
#if __SIZEOF_POINTER__ == 4
  ((unsigned*)s)[1] = 0;
#endif
  s->n = 0;
  s->cap = 0;
}
__attribute__((noinline)) void __ftl_str_set_slow(struct __ftl_string* s, const char* p, long n) {
  long cap = __ftl_scap(s);
  if (n <= cap) {
    char* d = __ftl_sdata(s);
    memmove(d, p, (unsigned long)n);
    __ftl_ssetlen(s, n);
    return;
  }
  long c = (cap + 1) * 2;
  if (c <= n) c = n + 1;
  if (c < 32) c = 32;
  char* d = (char*)malloc((unsigned long)c);
  if (!d) __ftl_out_of_memory();
  memcpy(d, p, (unsigned long)n);
  d[n] = 0;
  if (s->cap < 0) __ftl_free_later(s->p);
  s->p = d;
  s->n = n;
  s->cap = __ftl_str_usable_for(d, c) | (long)0x8000000000000000UL;
}
void __ftl_str_set(struct __ftl_string* s, const char* p, long n) {
  if (((signed char*)s)[23] < 0) {
    if (n < (s->cap & 0x7fffffffffffffffL)) {
      char* d = s->p;
      memmove(d, p, (unsigned long)n);
      d[n] = 0;
      s->n = n;
      return;
    }
  } else if (n <= 22) {
    if (n < ((unsigned char*)s)[23]) {
      __ftl_str_set_slow(s, p, n);
      return;
    }
    memmove((char*)s, p, (unsigned long)n);
    ((char*)s)[n] = 0;
    ((unsigned char*)s)[23] = (unsigned char)n;
    return;
  }
  __ftl_str_set_slow(s, p, n);
}
void __ftl_str_set_cstr(struct __ftl_string* s, const char* p) { __ftl_str_set(s, p, strlen(p)); }
void __ftl_str_set_char(struct __ftl_string* s, int c) {
  char b[1];
  b[0] = (char)c;
  __ftl_str_set(s, b, 1);
}
__attribute__((noinline)) void __ftl_str_copy_slow(struct __ftl_string* d, struct __ftl_string* s) {
  __ftl_str_set(d, __ftl_sdata(s), __ftl_slen(s));
}
void __ftl_str_copy(struct __ftl_string* d, struct __ftl_string* s) {
  if (d == s) return;
  if (((signed char*)s)[23] >= 0 && ((signed char*)d)[23] >= 0) {
    d->p = s->p;
#if __SIZEOF_POINTER__ == 4
    ((unsigned*)d)[1] = ((unsigned*)s)[1];
#endif
    d->n = s->n;
    d->cap = s->cap;
    return;
  }
  __ftl_str_copy_slow(d, s);
}
__attribute__((noinline)) void __ftl_str_append_slow(struct __ftl_string* s, const char* p, long n) {
  long len = __ftl_slen(s), need = len + n;
  long cap = s->cap, c;
  char* o = 0;
  if (cap < 0) {
    o = s->p;
    long have = cap & 0x7fffffffffffffffL;
    if (need < have) {
      memmove(o + len, p, (unsigned long)n);
      o[need] = 0;
      s->n = need;
      return;
    }
    c = have * 2;
    if (c <= need) c = need + 1;
  } else {
    if (need <= 22) {
      memmove((char*)s + len, p, (unsigned long)n);
      ((char*)s)[need] = 0;
      ((unsigned char*)s)[23] = (unsigned char)need;
      return;
    }
    c = need < 46 ? 46 : need + 1;
  }
  if (o && len >= 1048576) {
    long at = (unsigned long)(p - o) <= (unsigned long)len ? p - o : -1;
    char* g = (char*)realloc(o, (unsigned long)c);
    if (!g) __ftl_out_of_memory();
    memcpy(g + len, at >= 0 ? g + at : p, (unsigned long)n);
    g[need] = 0;
    s->p = g;
    s->n = need;
    s->cap = __ftl_str_usable_for(g, c) | (long)0x8000000000000000UL;
    return;
  }
  char* d = (char*)malloc((unsigned long)c);
  if (!d) __ftl_out_of_memory();
  if (o) memcpy(d, o, (unsigned long)len);
  else memcpy(d, (char*)s, 24);
  memcpy(d + len, p, (unsigned long)n);
  d[need] = 0;
  if (o) __ftl_free_later(o);
  s->p = d;
  s->n = need;
  s->cap = __ftl_str_usable_for(d, c) | (long)0x8000000000000000UL;
}
void __ftl_str_append_raw(struct __ftl_string* s, const char* p, long n) {
  if (((signed char*)s)[23] < 0) {
    long cap = s->cap;
    long len = s->n;
    if ((long)((unsigned long)cap - (unsigned long)(len + n) - 1) < 0) {
      char* d = s->p + len;
      d[n] = 0;
      s->n = len + n;
      memcpy(d, p, (unsigned long)n);
      return;
    }
  } else {
    long len = ((unsigned char*)s)[23];
    if (len + n <= 22) {
      char* d = (char*)s + len;
      d[n] = 0;
      ((unsigned char*)s)[23] = (unsigned char)(len + n);
      if (n == 1) d[0] = p[0];
      else memcpy(d, p, (unsigned long)n);
      return;
    }
  }
  __ftl_str_append_slow(s, p, n);
}
__attribute__((noinline)) void __ftl_str_cat_slow(struct __ftl_string* s, const char* a, long na, const char* b, long nb) {
  long n = na + nb;
  if (n > __ftl_scap(s)) {
    long c = n + 1 < 32 ? 32 : n + 1;
    char* p = (char*)malloc((unsigned long)c);
    if (!p) __ftl_out_of_memory();
    if (s->cap < 0) free(s->p);
    s->p = p;
    s->cap = __ftl_str_usable_for(p, c) | (long)0x8000000000000000UL;
  }
  char* d = __ftl_sdata(s);
  memcpy(d, a, (unsigned long)na);
  memcpy(d + na, b, (unsigned long)nb);
  __ftl_ssetlen(s, n);
}
void __ftl_str_cat(struct __ftl_string* s, const char* a, long na, const char* b, long nb) {
  long n = na + nb;
  if (n <= 22 && ((signed char*)s)[23] >= 0) {
    unsigned long* w = (unsigned long*)s;
    const unsigned long* x = (const unsigned long*)a;
    const unsigned long* m = __FTL_SMASK(na);
    unsigned long w0 = x[0] & m[0], w1 = x[1] & m[1], w2 = x[2] & m[2];
    w[0] = w0;
    w[1] = w1;
    w[2] = w2 & 0x00ffffffffffffffUL;
    memcpy((char*)s + na, b, (unsigned long)nb);
    ((unsigned char*)s)[23] = (unsigned char)n;
    return;
  }
  __ftl_str_cat_slow(s, a, na, b, nb);
}
void __ftl_str_append(struct __ftl_string* d, struct __ftl_string* s) {
  __ftl_str_append_raw(d, __ftl_sdata(s), __ftl_slen(s));
}
__attribute__((always_inline)) void __ftl_str_append_sub(struct __ftl_string* d, struct __ftl_string* s, long pos, long n) {
  long sn = __ftl_slen(s);
  if (pos > sn) pos = sn;
  if (n < 0 || n > sn - pos) n = sn - pos;
  __ftl_str_append_raw(d, __ftl_sdata(s) + pos, n);
}
void __ftl_str_append_cstr(struct __ftl_string* d, const char* p) { __ftl_str_append_raw(d, p, strlen(p)); }
__attribute__((noinline)) void __ftl_str_push_slow(struct __ftl_string* s, int c) {
  char b[1];
  b[0] = (char)c;
  __ftl_str_append_slow(s, b, 1);
}
__attribute__((always_inline)) void __ftl_str_push(struct __ftl_string* s, int c) {
  if (((signed char*)s)[23] < 0) {
    long cap = s->cap;
    long k = s->n;
    if ((long)((unsigned long)cap - (unsigned long)(k + 2)) < 0) {
      char* d = s->p;
      d[k] = (char)c;
      d[k + 1] = 0;
      s->n = k + 1;
      return;
    }
  } else {
    long k = ((unsigned char*)s)[23];
    if (k < 22) {
      ((char*)s)[k] = (char)c;
      ((char*)s)[k + 1] = 0;
      ((unsigned char*)s)[23] = (unsigned char)(k + 1);
      return;
    }
  }
  __ftl_str_push_slow(s, c);
}
void __ftl_str_fill(struct __ftl_string* s, long n, int c) {
  __ftl_str_reserve(s, n);
  char* d = __ftl_sdata(s);
  for (long i = 0; i < n; i++) d[i] = (char)c;
  __ftl_ssetlen(s, n);
}
void __ftl_str_resize_zeroed(struct __ftl_string* s, long n) {
  long len = __ftl_slen(s);
  if (n > len) {
    __ftl_str_reserve(s, n);
    char* d = __ftl_sdata(s);
    for (long i = len; i < n; i++) d[i] = 0;
  }
  __ftl_ssetlen(s, n);
}
long __ftl_str_capacity(struct __ftl_string* s) { return __ftl_scap(s); }
void __ftl_str_shrink(struct __ftl_string* s) {
  if (s->cap >= 0) return;
  long n = s->n;
  char* p = s->p;
  if (n > 22) {
    if ((s->cap & 0x7fffffffffffffffL) <= n + 16) return;
    char* q = (char*)malloc((unsigned long)n + 1);
    if (!q) return;
    memcpy(q, p, (unsigned long)n + 1);
    free(p);
    s->p = q;
    s->cap = __ftl_str_usable_for(q, n + 1) | (long)0x8000000000000000UL;
    return;
  }
  __ftl_sinit(s);
  memcpy((char*)s, p, (unsigned long)n);
  free(p);
  __ftl_ssetlen(s, n);
}
const char* __ftl_str_cstr(struct __ftl_string* s) { return __ftl_sdata(s); }
long __ftl_mismatch_words(const char* x, const char* y, long n);
long __ftl_mismatch(const char* x, const char* y, long n) {
  if ((__builtin_ftl_isa() & 256) && n >= 32) return __ftl_mismatch32(x, y, n);
  return __ftl_mismatch_words(x, y, n);
}
long __ftl_mismatch_words(const char* x, const char* y, long n) {
  long i = 0;
  unsigned long d;
  for (; i + 8 <= n; i += 8) {
    d = *(const unsigned long*)(x + i) ^ *(const unsigned long*)(y + i);
    if (d) return i + (__builtin_ctzll(d) >> 3);
  }
  if (i < n && n >= 8) {
    i = n - 8;
    d = *(const unsigned long*)(x + i) ^ *(const unsigned long*)(y + i);
    return d ? i + (__builtin_ctzll(d) >> 3) : n;
  }
  for (; i < n; i++)
    if (x[i] != y[i]) return i;
  return n;
}
long __ftl_mismatch16(const char* x, const char* y, long n);
#if defined(__aarch64__)
int __ftl_cmp_result(int d, long k, long m) { return m == 1 || (m == 3 && k == 2) ? d : d < 0 ? -1 : 1; }
#define __FTL_CMP_RESULT(a, b, k, m) __ftl_cmp_result((int)(a) - (int)(b), k, m)
#else
#define __FTL_CMP_RESULT(a, b, k, m) (int)a - (int)b
#endif
int __ftl_len_diff(long d) { return d > 2147483647L ? 2147483647 : d < -2147483648L ? (int)-2147483648L : (int)d; }
__attribute__((noinline)) int __ftl_cmp_bytes_long(const char* ap, long an, const char* p, long n) {
  long m = an < n ? an : n;
  long k = __ftl_mismatch(ap, p, m);
  if (k < m) return (int)(unsigned char)ap[k] - (int)(unsigned char)p[k];
  return __ftl_len_diff(an - n);
}
inline int __ftl_cmp_bytes(const char* ap, long an, const char* p, long n) {
  long m = an < n ? an : n;
  if ((__builtin_ftl_isa() & 256) && m >= 32) return __ftl_cmp_bytes_long(ap, an, p, n);
  long k = __ftl_mismatch_words(ap, p, m);
  if (k < m) return __FTL_CMP_RESULT((unsigned char)ap[k], (unsigned char)p[k], k, m);
  return __ftl_len_diff(an - n);
}
int __ftl_str_cmp_raw(struct __ftl_string* a, const char* p, long n) { return __ftl_cmp_bytes(__ftl_sdata(a), __ftl_slen(a), p, n); }
__attribute__((always_inline)) int __ftl_str_cmp_lit(struct __ftl_string* a, const char* p, long n) {
  if (n > 8) return __ftl_str_cmp_raw(a, p, n);
  const unsigned char* x = (const unsigned char*)__ftl_sdata(a);
  long an = __ftl_slen(a);
  long m = an < n ? an : n;
  unsigned long w = *(const unsigned long*)x, y = 0;
  memcpy(&y, p, (unsigned long)n);
  unsigned long d = w ^ y;
  if (n < 8 || m < 8) d &= (1UL << (m * 8)) - 1;
  if (d) {
    long k = __builtin_ctzll(d) >> 3;
    return __FTL_CMP_RESULT((unsigned char)(w >> (k * 8)), (unsigned char)(y >> (k * 8)), k, m);
  }
  return __ftl_len_diff(an - n);
}
int __ftl_str_cmp(struct __ftl_string* a, struct __ftl_string* b) {
  const unsigned char* x = (const unsigned char*)__ftl_sdata(a);
  const unsigned char* y = (const unsigned char*)__ftl_sdata(b);
  long an = __ftl_slen(a), bn = __ftl_slen(b);
  long m = an < bn ? an : bn;
  unsigned long d = *(const unsigned long*)x ^ *(const unsigned long*)y;
  long k = 0;
  if (d) {
    k = __builtin_ctzll(d) >> 3;
    if (k < m) return __FTL_CMP_RESULT(x[k], y[k], k, m);
  } else if ((__builtin_ftl_isa() & 256) && m >= 40) {
    return __ftl_cmp_bytes_long((const char*)x + 8, an - 8, (const char*)y + 8, bn - 8);
  } else if (m > 8) {
    long i = 8;
    for (; i + 8 <= m; i += 8) {
      d = *(const unsigned long*)(x + i) ^ *(const unsigned long*)(y + i);
      if (d) break;
    }
    if (!d && i < m) {
      i = m - 8;
      d = *(const unsigned long*)(x + i) ^ *(const unsigned long*)(y + i);
    }
    if (d) {
      k = i + (__builtin_ctzll(d) >> 3);
      return __FTL_CMP_RESULT(x[k], y[k], k, m);
    }
  }
  return __ftl_len_diff(an - bn);
}
__attribute__((noinline)) int __ftl_str_lt_heap(struct __ftl_string* a, struct __ftl_string* b) { return __ftl_str_cmp(a, b) < 0; }
int __ftl_str_lt(struct __ftl_string* a, struct __ftl_string* b) {
  if ((((signed char*)a)[23] | ((signed char*)b)[23]) >= 0) {
    const unsigned long* x = (const unsigned long*)a;
    const unsigned long* y = (const unsigned long*)b;
    unsigned long p = x[0], q = y[0];
    if (p == q) {
      p = x[1], q = y[1];
      if (p == q) p = x[2], q = y[2];
    }
    return __builtin_bswap64(p) < __builtin_bswap64(q);
  }
  return __ftl_str_lt_heap(a, b);
}
int __ftl_str_cmp_sub(struct __ftl_string* a, long pos, long len, const char* p, long n) {
  long an = __ftl_slen(a);
  if ((unsigned long)pos > (unsigned long)an) pos = an;
  if ((unsigned long)len > (unsigned long)(an - pos)) len = an - pos;
  return __ftl_cmp_bytes(__ftl_sdata(a) + pos, len, p, n);
}
int __ftl_str_cmp_cstr(struct __ftl_string* a, const char* p) { return __ftl_str_cmp_raw(a, p, strlen(p)); }
__attribute__((noinline)) int __ftl_memeq_long(const char* x, const char* y, long n) {
  long i = 0;
  for (; i + 8 <= n; i += 8)
    if (*(const long*)(x + i) != *(const long*)(y + i)) return 0;
  return i == n || *(const long*)(x + n - 8) == *(const long*)(y + n - 8);
}
int __ftl_memeq(const char* x, const char* y, long n) {
  if (n >= 8) return __ftl_memeq_long(x, y, n);
  if (n >= 4) return ((*(const unsigned*)x ^ *(const unsigned*)y) | (*(const unsigned*)(x + n - 4) ^ *(const unsigned*)(y + n - 4))) == 0;
  for (long i = 0; i < n; i++)
    if (x[i] != y[i]) return 0;
  return 1;
}
__attribute__((noinline)) int __ftl_str_eq_heap(struct __ftl_string* a, struct __ftl_string* b) {
  long n = __ftl_slen(a);
  if (n != __ftl_slen(b)) return 0;
  const char* x = __ftl_sdata(a);
  const char* y = __ftl_sdata(b);
  if (n <= 16) return __ftl_mismatch16(x, y, n) == n;
  if ((__builtin_ftl_isa() & 256) && n >= 32) return __ftl_memeq32(x, y, n);
  return __ftl_memeq(x, y, n);
}
int __ftl_str_eq(struct __ftl_string* a, struct __ftl_string* b) {
  if ((((signed char*)a)[23] | ((signed char*)b)[23]) >= 0) {
    const unsigned long* x = (const unsigned long*)a;
    const unsigned long* y = (const unsigned long*)b;
    return ((x[0] ^ y[0]) | (x[1] ^ y[1]) | (x[2] ^ y[2])) == 0;
  }
  return __ftl_str_eq_heap(a, b);
}
unsigned long __ftl_mum(unsigned long a, unsigned long b) { return a * b ^ __builtin_ftl_mulhi_u64(a, b); }
unsigned long __ftl_shash3(unsigned long w0, unsigned long w1, unsigned long w2) {
  return __ftl_mum(w0 ^ 0xa0761d6478bd642fUL, w1 ^ 0xe7037ed1a0b428dbUL)
       ^ __ftl_mum(w2 ^ 0x8ebc6af09c88c6e3UL, 0x589965cc75374cc3UL);
}
__attribute__((noinline)) unsigned long __ftl_hash_long(const char* p, long n) {
  unsigned long h = (unsigned long)n * 0x9e3779b97f4a7c15UL;
  long i = 0;
  for (; i + 16 < n; i += 16)
    h = __ftl_mum(*(const unsigned long*)(p + i) ^ h ^ 0xa0761d6478bd642fUL, *(const unsigned long*)(p + i + 8) ^ 0xe7037ed1a0b428dbUL);
  return __ftl_mum(*(const unsigned long*)(p + n - 16) ^ h ^ 0x8ebc6af09c88c6e3UL, *(const unsigned long*)(p + n - 8) ^ 0x589965cc75374cc3UL);
}
unsigned long __ftl_hash_short(const char* p, long n) {
  unsigned long w0, w1, w2;
  if (n > 0 && ((unsigned long)p & 4095) <= 4096 - 24) {
    w0 = *(const unsigned long*)p;
    w1 = *(const unsigned long*)(p + 8);
    w2 = *(const unsigned long*)(p + 16);
  } else {
    unsigned long b[3] = {0, 0, 0};
    memcpy(b, p, (unsigned long)n);
    w0 = b[0], w1 = b[1], w2 = b[2];
  }
  const unsigned long* m = __FTL_SMASK(n);
  return __ftl_shash3(w0 & m[0], w1 & m[1], (w2 & m[2]) | (unsigned long)n << 56);
}
unsigned long __ftl_hash_str(const char* p, long n) {
  if (n <= 22) return __ftl_hash_short(p, n);
  return __ftl_hash_long(p, n);
}
__attribute__((noinline)) unsigned long __ftl_hash_heap(struct __ftl_string* s) {
  long n = s->n;
  if (n > 22) return __ftl_hash_long(s->p, n);
  unsigned long b[3] = {0, 0, 0};
  memcpy(b, s->p, (unsigned long)n);
  return __ftl_shash3(b[0], b[1], b[2] | (unsigned long)n << 56);
}
__attribute__((noinline)) unsigned long __ftl_str_hash(struct __ftl_string* s) {
  if (((signed char*)s)[23] >= 0) {
    const unsigned long* w = (const unsigned long*)s;
    return __ftl_shash3(w[0], w[1], w[2]);
  }
  return __ftl_hash_heap(s);
}
__attribute__((always_inline)) int __ftl_str_eq_raw(struct __ftl_string* a, const char* p, long n) {
  return __ftl_slen(a) == n && __ftl_memeq(__ftl_sdata(a), p, n);
}
void __ftl_str_splice(struct __ftl_string* s, long pos, long cut, const char* p, long k) {
  long len = __ftl_slen(s);
  if (pos > len) pos = len;
  if (cut < 0 || cut > len - pos) cut = len - pos;
  char buf[256];
  char* heap = 0;
  const char* d0 = __ftl_sdata(s);
  if (k > 0 && p + k > d0 && p < d0 + len + 1 + 23) {
    char* c = k <= 256 ? buf : (heap = (char*)malloc((unsigned long)k));
    memcpy(c, p, (unsigned long)k);
    p = c;
  }
  long nl = len - cut + k;
  if (nl > len) __ftl_str_reserve(s, nl);
  char* d = __ftl_sdata(s);
  long tail = len - pos - cut;
  if (tail > 0 && k != cut) memmove(d + pos + k, d + pos + cut, (unsigned long)tail);
  if (k > 0) memcpy(d + pos, p, (unsigned long)k);
  __ftl_ssetlen(s, nl);
  if (heap) free(heap);
}
void __ftl_str_substr(struct __ftl_string* d, struct __ftl_string* s, long pos, long n) {
  long sn = __ftl_slen(s);
  if (pos > sn) pos = sn;
  if (n < 0 || n > sn - pos) n = sn - pos;
  const char* p = __ftl_sdata(s) + pos;
  if (n <= 22 && ((signed char*)d)[23] >= 0 && d != s) {
    unsigned long q = (unsigned long)p;
    if ((q & 4095) <= 4096 - 24) {
      const unsigned long* m = __FTL_SMASK(n);
      unsigned long w0 = *(const unsigned long*)p & m[0], w1 = *(const unsigned long*)(p + 8) & m[1];
      unsigned long w2 = (*(const unsigned long*)(p + 16) & m[2]) | (unsigned long)n << 56;
#if __SIZEOF_POINTER__ == 4
      *(unsigned long*)d = w0;
#else
      d->p = (char*)w0;
#endif
      d->n = (long)w1;
      d->cap = (long)w2;
      return;
    }
    memcpy((char*)d, p, (unsigned long)n);
    __ftl_spad(d, n);
    return;
  }
  __ftl_str_set(d, p, n);
}
void* __ftl_memchr_long(const void* s, int c, unsigned long n);
void* memrchr(const void* s, int c, unsigned long n);
__attribute__((pure)) int strverscmp(const char* l0, const char* r0) {
  const unsigned char* a = (const unsigned char*)l0;
  const unsigned char* b = (const unsigned char*)r0;
  unsigned long i = 0;
  while (a[i] == b[i]) {
    if (!a[i]) return 0;
    i++;
  }
  unsigned long run = i;
  while (run && a[run - 1] - '0' < 10u) run--;
  int da = a[i] - '0' < 10u, db = b[i] - '0' < 10u;
  int diff = (int)a[i] - (int)b[i];
  if (run == i) {
    if (!da || !db || a[i] == '0' || b[i] == '0') return diff;
  } else if (a[run] == '0') {
    unsigned long k = run;
    while (k < i && a[k] == '0') k++;
    if (k < i || da == db) return diff;
    return da ? -1 : 1;
  }
  if (da != db) return da ? 1 : -1;
  if (!da) return diff;
  for (unsigned long k = i + 1;; k++) {
    int ea = a[k] - '0' < 10u, eb = b[k] - '0' < 10u;
    if (ea != eb) return ea ? 1 : -1;
    if (!ea) return diff;
  }
}
__attribute__((pure)) void* rawmemchr(const void* s, int c) {
  return memchr(s, c, ~0UL);
}
long __ftl_count_bytes(const void* s, int c, unsigned long n);
long __ftl_index_of(const char* h, long from, long n, int ch) {
  if (from >= n) return -1;
  const char* r = (const char*)__ftl_memchr_long(h + from, ch, (unsigned long)(n - from));
  return r ? r - h : -1;
}
long __ftl_str_find_char(struct __ftl_string* s, int c, long from) {
  long n = __ftl_slen(s);
  if ((unsigned long)from >= (unsigned long)n) return -1;
  return __ftl_index_of(__ftl_sdata(s), from, n, c);
}
int __ftl_memeq_mid(const char* x, const char* y, long k) {
  if (k > 8) return __ftl_memeq_long(x, y, k);
  if (k >= 4) return *(const unsigned*)x == *(const unsigned*)y && *(const unsigned*)(x + k - 4) == *(const unsigned*)(y + k - 4);
  if (k >= 2) return *(const unsigned short*)x == *(const unsigned short*)y && *(const unsigned short*)(x + k - 2) == *(const unsigned short*)(y + k - 2);
  return k == 0 || *x == *y;
}
long __ftl_find_swar(const char* h, const char* p, long n, long from, long last);
__attribute__((noinline)) long __ftl_find_linear(const char* h, const char* p, long n, long from, long last) {
  unsigned long hp = 0, hh = 0, pw = 1, B = 0x100000001b3UL;
  for (long i = 0; i < n; i++) hp = hp * B + (unsigned char)p[i], hh = hh * B + (unsigned char)h[from + i], pw *= B;
  for (long i = from;; i++) {
    if (hh == hp && !memcmp(h + i, p, (unsigned long)n)) return i;
    if (i == last) return -1;
    hh = hh * B + (unsigned char)h[i + n] - pw * (unsigned char)h[i];
  }
}
long __ftl_find_raw(const char* h, long hn, const char* p, long n, long from) {
  if ((unsigned long)from > (unsigned long)hn) return -1;
  if (n <= 1) return n == 0 ? from : __ftl_index_of(h, from, hn, p[0]);
  long last = hn - n;
  if (from > last) return -1;
  if (n == 2) return __ftl_find_swar(h, p, 2, from, last);
  return __ftl_find_swar(h, p, n, from, last);
}
long __ftl_str_find_cstr(struct __ftl_string* s, const char* p, long from) {
  return __ftl_find_raw(__ftl_sdata(s), __ftl_slen(s), p, strlen(p), from);
}
long __ftl_str_find_raw(struct __ftl_string* s, const char* p, long n, long from) {
  return __ftl_find_raw(__ftl_sdata(s), __ftl_slen(s), p, n, from);
}
void __ftl_str_from_digits(struct __ftl_string* d, const char* p, long n) {
  __ftl_sinit(d);
  memcpy((char*)d, p, (unsigned long)n);
  ((unsigned char*)d)[23] = (unsigned char)n;
}
static unsigned long __ftl_swar8(unsigned x) {
  unsigned long w = x / 10000u | (unsigned long)(x % 10000u) << 32;
  unsigned long q = (w * 5243u) >> 19 & 0x0000007F0000007FUL;
  w = q | (w - q * 100u) << 16;
  q = (w * 103u) >> 10 & 0x000F000F000F000FUL;
  return q | (w - q * 10u) << 8;
}
static void __ftl_str_from_dec(struct __ftl_string* d, unsigned long u, int neg) {
  unsigned long w0, w1 = 0;
  long n;
  if (u < 100) {
    unsigned q = (unsigned)u / 10;
    w0 = q ? (unsigned long)(q + '0') | (unsigned long)(u - q * 10 + '0') << 8 : (unsigned long)(u + '0');
    n = q ? 2 : 1;
  } else if (u < 100000000UL) {
    unsigned long g = __ftl_swar8((unsigned)u);
    int lz = __builtin_ctzl(g) >> 3;
    w0 = (g | 0x3030303030303030UL) >> (lz * 8);
    n = 8 - lz;
  } else if (u < 10000000000000000UL) {
    unsigned long hi = u / 100000000UL;
    unsigned long g = __ftl_swar8((unsigned)hi), lo = __ftl_swar8((unsigned)(u - hi * 100000000UL)) | 0x3030303030303030UL;
    int lz = __builtin_ctzl(g) >> 3, nh = 8 - lz;
    w0 = (g | 0x3030303030303030UL) >> (lz * 8);
    if (nh == 8) {
      w1 = lo;
    } else {
      w0 |= lo << (nh * 8);
      w1 = lo >> (64 - nh * 8);
    }
    n = 8 + nh;
  } else {
    char b[24];
    int i = __ftl_fmt_u64(b, u);
    if (neg) b[--i] = '-';
    __ftl_str_from_digits(d, b + i, 24 - i);
    return;
  }
  unsigned long w2 = 0;
  if (neg) {
    w2 = w1 >> 56;
    w1 = w1 << 8 | w0 >> 56;
    w0 = w0 << 8 | '-';
    n++;
  }
  unsigned long* o = (unsigned long*)d;
  o[0] = w0;
  o[1] = w1;
  o[2] = w2 | (unsigned long)n << 56;
}
void __ftl_str_from_i64(struct __ftl_string* d, long v) {
  __ftl_str_from_dec(d, v < 0 ? 0UL - (unsigned long)v : (unsigned long)v, v < 0);
}
void __ftl_str_from_u64(struct __ftl_string* d, unsigned long u) { __ftl_str_from_dec(d, u, 0); }
void __ftl_str_from_f64(struct __ftl_string* d, double v) {
  char b[400];
  int n = __ftl_fmt_f_short(b, v, 6);
  if (n >= 0) goto done;
  n = 0;
  if (*(long*)&v < 0) { b[n++] = '-'; v = -v; }
  if (v != v || v > 1.7976931348623157e308) { memcpy(b + n, v != v ? "nan" : "inf", 3); n += 3; }
  else {
    char* ds;
    int rm = fegetround(), X;
    __ftl_fmt_rmode = !rm ? 0 : rm == (n ? __FTL_FE_DOWNWARD : __FTL_FE_UPWARD) ? 1 : 2;
    int nd = __ftl_gen_f64(v, 1, 6, &X, &ds);
    __ftl_fmt_rmode = 0;
    n += __ftl_layout(b + n, ds, nd, X, 0, 6, 0, 0);
  }
done:
  __ftl_sinit(d);
  __ftl_str_set(d, b, n);
}
