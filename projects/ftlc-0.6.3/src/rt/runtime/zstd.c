// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_ZSTD_BLOCK (1u << 17)
#define __FTL_ZSTD_ROOM (__FTL_ZSTD_BLOCK + 64)
static const signed char __ftl_zstd_known[3][53] = {
    {4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1},
    {1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1},
    {1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
     1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1}};
static const unsigned char __ftl_zstd_known_log[3] = {6, 5, 6};
static const unsigned char __ftl_zstd_known_n[3] = {36, 29, 53};
static const unsigned char __ftl_zstd_most[3] = {36, 32, 53};
static const unsigned char __ftl_zstd_most_log[3] = {9, 8, 9};

struct __ftl_back {
  const unsigned char* in;
  unsigned long at, w;
  unsigned int used;
};
static int __ftl_back_open(struct __ftl_back* r, const unsigned char* in, unsigned long n) {
  unsigned long w = 0, part = n < 8 ? n : 8;
  if (!n || !in[n - 1]) return 0;
  memcpy(&w, in + n - part, part);
  *r = (struct __ftl_back){in, n - part, w, 8 - __ftl_top(in[n - 1]) + 8 * (8 - (unsigned)part)};
  return 1;
}
__attribute__((always_inline)) static void __ftl_back_fill(struct __ftl_back* r) {
  unsigned long k = r->used >> 3;
  if (k > r->at) k = r->at;
  if (!k) return;
  r->at -= k, r->used -= 8 * k;
  memcpy(&r->w, r->in + r->at, 8);
}
__attribute__((always_inline)) static unsigned long __ftl_back_read(struct __ftl_back* r, int n) {
  unsigned long v = r->w << (r->used & 63) >> 1 >> (~n & 63);
  r->used += n;
  return v;
}

static void __ftl_fse_spread(const signed short* share, int n, int log, unsigned char* sym) {
  int size = 1 << log, high = size - 1, at = 0, step = (size >> 1) + (size >> 3) + 3;
  for (int s = 0; s < n; ++s)
    if (share[s] == -1) sym[high--] = s;
  for (int s = 0; s < n; ++s)
    for (int i = 0; i < share[s]; ++i) {
      sym[at] = s;
      do at = (at + step) & (size - 1); while (at > high);
    }
}
#define __FTL_FSE_EXTRA(e) ((e) & 255)
#define __FTL_FSE_BITS(e) ((e) >> 8 & 255)
#define __FTL_FSE_NEXT(e) ((e) >> 16 & 0xFFFF)
#define __FTL_FSE_VALUE(e) ((e) >> 32)
static unsigned long __ftl_fse_value(int kind, int s) {
  if (kind == 0) return (unsigned long)__ftl_ll_base[s] << 32 | __ftl_ll_extra[s];
  if (kind == 1) return 1UL << s << 32 | s;
  if (kind == 2) return (unsigned long)__ftl_ml_base[s] << 32 | __ftl_ml_extra[s];
  return (unsigned long)s << 32;
}
static void __ftl_fse_table(unsigned long* t, const signed short* share, int n, int log, int kind) {
  unsigned char sym[512];
  unsigned short next[256];
  __ftl_fse_spread(share, n, log, sym);
  for (int s = 0; s < n; ++s) next[s] = share[s] == -1 ? 1 : share[s];
  for (int i = 0; i < 1 << log; ++i) {
    int x = next[sym[i]]++, bits = log - __ftl_top(x);
    t[i] = __ftl_fse_value(kind, sym[i]) | (unsigned long)((x << bits) - (1 << log)) << 16 | (unsigned long)bits << 8;
  }
}
static unsigned int __ftl_fse_next(struct __ftl_back* r, unsigned long e) {
  return __FTL_FSE_NEXT(e) + (unsigned)__ftl_back_read(r, (int)__FTL_FSE_BITS(e));
}
static long __ftl_fse_read(const unsigned char* in, unsigned long size, signed short* share, int* n, int* log,
                           int most_log) {
  unsigned long pos = 4;
  int left, s = 0;
  if (!size || (*log = (in[0] & 15) + 5) > most_log) return 0;
  for (left = 1 << *log; left > 0 && s < *n;) {
    unsigned int w = 0, bits = __ftl_top(left + 1) + 1, low = (1u << (bits - 1)) - 1, few = (1u << bits) - 2 - left, v;
    unsigned long at = pos >> 3;
    if (at >= size) return 0;
    memcpy(&w, in + at, size - at < 4 ? size - at : 4);
    w >>= pos & 7;
    v = w & (2 * low + 1), pos += bits;
    if ((v & low) < few) v &= low, --pos;
    else if (v > low) v -= few;
    share[s++] = (int)v - 1, left -= v ? (int)v - 1 : 1;
    if (v != 1) continue;
    for (int more = 3; more == 3; pos += 2) {
      if (pos >> 3 >= size) return 0;
      w = in[pos >> 3] | (pos / 8 + 1 < size ? in[pos / 8 + 1] << 8 : 0), more = w >> (pos & 7) & 3;
      for (int i = 0; i < more; ++i) {
        if (s >= *n) return 0;
        share[s++] = 0;
      }
    }
  }
  *n = s;
  return left || pos > 8 * size ? 0 : (long)(pos + 7) >> 3;
}

struct __ftl_zstd_reader {
  unsigned long made, window, size, left;
  unsigned int rep[3];
  int mode, last, sized, summed, logs[3], known[3], huff_log;
  struct __ftl_xxh64 sum;
  unsigned long seq[3][512];
  unsigned int huff[2048];
  unsigned char lits[__FTL_ZSTD_BLOCK + 32];
};
void __ftl_unzstd_init(struct __ftl_zstd_reader* s) { s->mode = 0, s->made = 0; }
static long __ftl_unzstd_huff(struct __ftl_zstd_reader* s, const unsigned char* in, unsigned long n) {
  unsigned char w[256];
  int count[13] = {0}, k = 0, log = 6, syms = 13, bits;
  unsigned long size = n ? in[0] : 0, sum = 0;
  if (!n) return 0;
  if (size >= 128) {
    k = size - 127, size = (k + 1) / 2;
    if (size >= n) return 0;
    for (int i = 0; i < k; ++i) w[i] = i & 1 ? in[1 + i / 2] & 15 : in[1 + i / 2] >> 4;
  } else {
    signed short share[13];
    unsigned long t[64];
    struct __ftl_back r;
    unsigned int a[2];
    if (size >= n) return 0;
    long head = __ftl_fse_read(in + 1, size, share, &syms, &log, 6);
    if (!head || !__ftl_back_open(&r, in + 1 + head, size - head)) return 0;
    __ftl_fse_table(t, share, syms, log, 3);
    a[0] = __ftl_back_read(&r, log), a[1] = __ftl_back_read(&r, log);
    for (int i = 0;; i ^= 1) {
      __ftl_back_fill(&r);
      if (r.used > 64 || k > 253) return 0;
      w[k++] = (unsigned char)__FTL_FSE_VALUE(t[a[i]]);
      if (r.used + __FTL_FSE_BITS(t[a[i]]) > 64) {
        w[k++] = (unsigned char)__FTL_FSE_VALUE(t[a[i ^ 1]]);
        break;
      }
      a[i] = __ftl_fse_next(&r, t[a[i]]);
    }
  }
  for (int i = 0; i < k; ++i) {
    if (w[i] > 11) return 0;
    ++count[w[i]], sum += 1UL << w[i] >> 1;
  }
  if (!sum || (bits = __ftl_top(sum) + 1) > 11) return 0;
  unsigned long rest = (1UL << bits) - sum;
  if (rest & (rest - 1)) return 0;
  w[k] = __ftl_top(rest) + 1, ++count[w[k++]];
  if (count[1] < 2 || count[1] & 1) return 0;
  s->huff_log = bits;
  for (int l = 1, at = 0; l <= bits; ++l)
    for (int i = 0; count[l] && i < k; ++i)
      if (w[i] == l)
        for (int j = 0; j < 1 << (l - 1); ++j) s->huff[at++] = bits + 1 - l | 1 << 8 | i << 16;
  return size + 1;
}
static int __ftl_unzstd_stream(const struct __ftl_zstd_reader* s, struct __ftl_back* r, unsigned char* out,
                               unsigned long n) {
  const unsigned int* t = s->huff;
  int shift = 64 - s->huff_log;
  for (unsigned long i = 0; i < n; ++i) {
    if (i % 5 == 0) __ftl_back_fill(r);
    unsigned int e = t[r->w << (r->used & 63) >> shift];
    r->used += e & 255, out[i] = e >> 16;
  }
  __ftl_back_fill(r);
  return r->at == 0 && r->used == 64;
}
#define __FTL_HUFF_PAIR(x, r, to) \
  do { \
    unsigned int e = pair[(x) >> shift]; \
    unsigned short both = e >> 16; \
    __builtin_memcpy(to, &both, 2); \
    (x) <<= e & 63, (r).used += e & 255, (to) += e >> 8 & 255; \
  } while (0)
#define __FTL_BACK_FILL(r) ((r).at -= (r).used >> 3, (r).used &= 7, __builtin_memcpy(&(r).w, (r).in + (r).at, 8))
static int __ftl_unzstd_four(const struct __ftl_zstd_reader* s, const unsigned char* in, unsigned long n,
                             unsigned char* out, unsigned long size) {
  int log = s->huff_log, shift = 64 - log;
  unsigned long part = (size + 3) / 4, at = 6;
  struct __ftl_back r[4];
  if (n < 10 || 3 * part > size) return 0;
  for (int k = 0; k < 4; ++k) {
    unsigned long len = k < 3 ? in[2 * k] | (unsigned long)in[2 * k + 1] << 8 : n - at;
    if (len > n - at || !__ftl_back_open(&r[k], in + at, len)) return 0;
    at += len;
  }
  unsigned char *a = out, *b = a + part, *c = b + part, *d = c + part, *b0 = b, *c0 = c, *d0 = d, *end = out + size;
  if (size >= 256) {
    unsigned int pairs[2048];
    const unsigned int* pair = s->huff;
    if (size >= 8192) {
      for (int i = 0; i < 1 << log; ++i) {
        unsigned int e = s->huff[i], f = s->huff[i << (e & 63) & ((1 << log) - 1)], both = (e & 255) + (f & 255);
        pairs[i] = both <= (unsigned)log ? both | 2 << 8 | e >> 16 << 16 | f >> 16 << 24 : e;
      }
      pair = pairs;
    }
    struct __ftl_back p = r[0], q = r[1], u = r[2], v = r[3];
    while (p.at >= 8 && q.at >= 8 && u.at >= 8 && v.at >= 8 && b0 - a >= 10 && c0 - b >= 10
           && d0 - c >= 10 && end - d >= 10) {
      unsigned long x, y, z, w;
      __FTL_BACK_FILL(p), __FTL_BACK_FILL(q), __FTL_BACK_FILL(u), __FTL_BACK_FILL(v);
      x = p.w << p.used, y = q.w << q.used, z = u.w << u.used, w = v.w << v.used;
      for (int j = 0; j < 5; ++j) {
        __FTL_HUFF_PAIR(x, p, a);
        __FTL_HUFF_PAIR(y, q, b);
        __FTL_HUFF_PAIR(z, u, c);
        __FTL_HUFF_PAIR(w, v, d);
      }
    }
    r[0] = p, r[1] = q, r[2] = u, r[3] = v;
  }
  return __ftl_unzstd_stream(s, &r[0], a, b0 - a) && __ftl_unzstd_stream(s, &r[1], b, c0 - b)
         && __ftl_unzstd_stream(s, &r[2], c, d0 - c) && __ftl_unzstd_stream(s, &r[3], d, end - d);
}
static long __ftl_unzstd_literals(struct __ftl_zstd_reader* s, const unsigned char* in, unsigned long n,
                                  unsigned long* count) {
  unsigned long h = 0, size, packed, head;
  if (n < 2) return 0;
  memcpy(&h, in, n < 8 ? n : 8);
  int kind = h & 3, form = h >> 2 & 3;
  if (kind < 2) {
    head = form == 1 ? 2 : form == 3 ? 3 : 1, size = head == 1 ? h >> 3 & 31 : h >> 4 & (head == 2 ? 0xFFF : 0xFFFFF);
    packed = kind ? 1 : size;
    if (size > __FTL_ZSTD_BLOCK || head + packed > n) return 0;
    if (kind) memset(s->lits, in[head], size);
    else memcpy(s->lits, in + head, size);
    *count = size;
    return head + packed;
  }
  int bits = form < 2 ? 10 : form == 2 ? 14 : 18;
  head = form < 2 ? 3 : form + 2, size = h >> 4 & ((1UL << bits) - 1), packed = h >> (4 + bits) & ((1UL << bits) - 1);
  if (size > __FTL_ZSTD_BLOCK || head + packed > n || !size) return 0;
  in += head, *count = size, head += packed;
  if (kind == 2) {
    long tree = __ftl_unzstd_huff(s, in, packed);
    if (!tree) return s->huff_log = 0;
    in += tree, packed -= tree;
  } else if (!s->huff_log) return 0;
  struct __ftl_back r;
  if (form) return __ftl_unzstd_four(s, in, packed, s->lits, size) ? head : 0;
  return __ftl_back_open(&r, in, packed) && __ftl_unzstd_stream(s, &r, s->lits, size) ? head : 0;
}
static int __ftl_unzstd_block(struct __ftl_zstd_reader* s, const unsigned char* in, unsigned long n, unsigned char* out,
                              unsigned long* to) {
  unsigned long lits, o = *to, most = o + (s->window < __FTL_ZSTD_BLOCK ? s->window : __FTL_ZSTD_BLOCK), count,
                      made = s->made - o;
  long k = __ftl_unzstd_literals(s, in, n, &lits);
  if (!k || (unsigned long)k >= n || lits > most - o) return 0;
  const unsigned char *lit = s->lits, *lit_end = lit + lits, *end = in + n;
  in += k, count = *in++;
  if (count > 127) {
    if (end - in < (count == 255 ? 2 : 1)) return 0;
    if (count == 255) count = 0x7F00 + in[0] + ((unsigned long)in[1] << 8), in += 2;
    else count = (count - 128) << 8 | *in++;
  }
  if (count) {
    if (in == end || *in & 3) return 0;
    unsigned int modes = *in++, state[3];
    for (int i = 0; i < 3; ++i) {
      int mode = modes >> (6 - 2 * i) & 3, syms = __ftl_zstd_most[i];
      signed short share[53];
      if (mode == 3) {
        if (!s->known[i]) return 0;
        continue;
      }
      s->known[i] = 0;
      if (mode == 1) {
        if (in == end || *in >= syms) return 0;
        s->seq[i][0] = __ftl_fse_value(i, *in++), s->logs[i] = 0;
      } else {
        if (mode) {
          if (!(k = __ftl_fse_read(in, end - in, share, &syms, &s->logs[i], __ftl_zstd_most_log[i]))) return 0;
          in += k;
        } else {
          syms = __ftl_zstd_known_n[i], s->logs[i] = __ftl_zstd_known_log[i];
          for (int j = 0; j < syms; ++j) share[j] = __ftl_zstd_known[i][j];
        }
        __ftl_fse_table(s->seq[i], share, syms, s->logs[i], i);
      }
      s->known[i] = 1;
    }
    struct __ftl_back start;
    if (!__ftl_back_open(&start, in, end - in)) return 0;
    struct __ftl_back r = start;
    for (int i = 0; i < 3; ++i) state[i] = __ftl_back_read(&r, s->logs[i]);
#define __FTL_LAST_BITS(n) (now = t, t >>= (n) & 63, now - (t << ((n) & 63)))
    unsigned int r0 = s->rep[0], r1 = s->rep[1], r2 = s->rep[2];
    unsigned long sure = made + o < s->window ? made + o : s->window, all = 0, now;
    __ftl_back_fill(&r);
    for (; count; --count) {
      unsigned long l = s->seq[0][state[0]], f = s->seq[1][state[1]], m = s->seq[2][state[2]];
      unsigned long run = __FTL_FSE_VALUE(l), off = __FTL_FSE_VALUE(f), len = __FTL_FSE_VALUE(m);
      all = l + f + m;
      if (__FTL_FSE_EXTRA(all) > 30) {
        off += __ftl_back_read(&r, __FTL_FSE_EXTRA(f)), __ftl_back_fill(&r);
        len += __ftl_back_read(&r, __FTL_FSE_EXTRA(m)), run += __ftl_back_read(&r, __FTL_FSE_EXTRA(l));
        __ftl_back_fill(&r);
        l &= ~255UL, f &= ~255UL, m &= ~255UL, all &= ~255UL;
      }
      unsigned long t = __ftl_back_read(&r, __FTL_FSE_EXTRA(all) + __FTL_FSE_BITS(all));
      state[1] = __FTL_FSE_NEXT(f) + __FTL_LAST_BITS(f >> 8), state[2] = __FTL_FSE_NEXT(m) + __FTL_LAST_BITS(m >> 8);
      state[0] = __FTL_FSE_NEXT(l) + __FTL_LAST_BITS(l >> 8);
      run += __FTL_LAST_BITS(l), len += __FTL_LAST_BITS(m), off += t;
      if (r.at >= 8) __FTL_BACK_FILL(r);
      else __ftl_back_fill(&r);
      if (off > 3) {
        off -= 3, r2 = r1, r1 = r0, r0 = (unsigned)off;
      } else {
        unsigned int rep[3] = {r0, r1, r2};
        off = __ftl_zstd_offset(rep, (unsigned)off, !run), r0 = rep[0], r1 = rep[1], r2 = rep[2];
      }
      if (run > (unsigned long)(lit_end - lit) || run + len > most - o) return 0;
      if (off - 1 >= sure && (!off || off > made + o + run || off > s->window)) return 0;
      __ftl_copy_far(out + o, lit, run), o += run, lit += run;
      __ftl_copy_match(out + o, off, len), o += len;
    }
    s->rep[0] = r0, s->rep[1] = r1, s->rep[2] = r2;
    r.used -= (unsigned)__FTL_FSE_BITS(all);
    __ftl_back_fill(&r);
    if (r.at || r.used != 64) return 0;
  } else if (in != end) return 0;
  k = lit_end - lit;
  if ((unsigned long)k > most - o) return 0;
  memcpy(out + o, lit, k);
  *to = o + k;
  return 1;
}
int __ftl_unzstd(struct __ftl_zstd_reader* s, const unsigned char* in, unsigned long n, unsigned long* used,
                 unsigned char* out, unsigned long* to, unsigned long room, unsigned long most_window) {
  unsigned long at = 0, o = *to, start = o;
  int why = __FTL_NEEDS_INPUT;
  for (;;) {
    unsigned long here = n - at;
    const unsigned char* p = in + at;
    if (s->mode == 0) {
      if (here < 5) break;
      unsigned int magic = __ftl_load4(p), d = p[4];
      if (magic >> 4 == 0x184D2A5) {
        if (here < 8) break;
        s->left = __ftl_load4(p + 4), s->mode = 3, at += 8;
        continue;
      }
      if (magic != 0xFD2FB528 || d & 8) return __FTL_DAMAGED;
      int single = d >> 5 & 1, id = (1 << (d & 3)) >> 1, field = d >> 6 ? 1 << (d >> 6) : single;
      unsigned long head = 5 + !single + id + field, size = 0;
      if (here < head) break;
      s->window = single ? 0 : (8UL + (p[5] & 7)) << (7 + (p[5] >> 3));
      p += 5 + !single;
      for (int i = 0; i < id; ++i)
        if (p[i]) return __FTL_DAMAGED;
      memcpy(&size, p + id, field);
      s->size = field == 2 ? size + 256 : size, s->sized = field > 0;
      if (single) s->window = s->size;
      if (s->window > most_window) return __FTL_DAMAGED;
      s->summed = d >> 2 & 1, s->rep[0] = 1, s->rep[1] = 4, s->rep[2] = 8, s->huff_log = 0;
      s->known[0] = s->known[1] = s->known[2] = 0, s->made = 0, s->mode = 1, at += head;
      __ftl_xxh64_init(&s->sum);
    } else if (s->mode == 1) {
      if (here < 3) break;
      unsigned long h = p[0] | p[1] << 8 | (unsigned long)p[2] << 16, kind = h >> 1 & 3, size = h >> 3, before = o;
      unsigned long packed = kind == 1 ? 1 : size;
      if (kind == 3 || size > __FTL_ZSTD_BLOCK || size > s->window) return __FTL_DAMAGED;
      if (room - o < __FTL_ZSTD_ROOM) {
        why = __FTL_NEEDS_ROOM;
        break;
      }
      if (here < 3 + packed) break;
      if (kind == 2) {
        if (!__ftl_unzstd_block(s, p + 3, size, out, &o)) return __FTL_DAMAGED;
      } else {
        if (kind) memset(out + o, p[3], size);
        else memcpy(out + o, p + 3, size);
        o += size;
      }
      s->made += o - before, at += 3 + packed;
      if (s->summed) __ftl_xxh64_update(&s->sum, out + before, o - before);
      if (s->sized && (s->made > s->size || (h & 1 && s->made != s->size))) return __FTL_DAMAGED;
      if (h & 1) s->mode = 2;
    } else if (s->mode == 2) {
      if (s->summed) {
        if (here < 4) break;
        if (__ftl_load4(p) != (unsigned)__ftl_xxh64_final(&s->sum)) return __FTL_DAMAGED;
        at += 4;
      }
      s->mode = 0, why = __FTL_FINISHED;
      break;
    } else {
      unsigned long k = here < s->left ? here : s->left;
      s->left -= k, at += k;
      if (s->left) break;
      s->mode = 0, why = __FTL_FINISHED;
      break;
    }
  }
  *used = at, *to = o;
  return why;
}

struct __ftl_fse_coder {
  unsigned short table[512];
  int find[53], bits[53], log;
};
static void __ftl_fse_code(struct __ftl_fse_coder* c, const signed short* share, int n, int log) {
  unsigned char sym[512];
  int first[54], total = 0;
  __ftl_fse_spread(share, n, log, sym);
  c->log = log;
  for (int s = 0; s < n; ++s) {
    int x = share[s] < 0 ? 1 : share[s], most = x > 1 ? log - __ftl_top(x - 1) : log;
    first[s] = total, c->find[s] = total - x, c->bits[s] = (most << 16) - (x << most), total += x;
  }
  for (int i = 0; i < 1 << log; ++i) c->table[first[sym[i]]++] = (1 << log) + i;
}
static unsigned int __ftl_fse_first(const struct __ftl_fse_coder* c, int s) {
  unsigned int bits = (c->bits[s] + (1 << 15)) >> 16, x = (bits << 16) - c->bits[s];
  return c->table[(x >> bits) + c->find[s]];
}
static unsigned int __ftl_fse_put(const struct __ftl_fse_coder* c, struct __ftl_bit_writer* w, unsigned int state,
                                  int s) {
  unsigned int bits = (state + c->bits[s]) >> 16;
  __ftl_put(w, state & ((1u << bits) - 1), bits);
  return c->table[(state >> bits) + c->find[s]];
}
static void __ftl_fse_shares(const unsigned int* count, int n, unsigned long total, int log, signed short* share) {
  int left = 1 << log, big = 0;
  for (int s = 0; s < n; ++s) {
    unsigned long x = ((unsigned long)count[s] << log) + total / 2;
    share[s] = !count[s] ? 0 : x < total ? -1 : (int)(x / total);
    left -= share[s] < 0 ? 1 : share[s];
    if (count[s] > count[big]) big = s;
  }
  while (left < 0 && share[big] + left < share[big] / 2 + 1) {
    int at = big;
    for (int s = 0; s < n; ++s)
      if (share[s] > share[at]) at = s;
    --share[at], ++left;
  }
  share[big] += left;
}
static void __ftl_fse_write(struct __ftl_bit_writer* w, const signed short* share, int n, int log) {
  __ftl_put(w, log - 5, 4);
  for (int s = 0, left = 1 << log; left > 0;) {
    int bits = __ftl_top(left + 1) + 1, few = (1 << bits) - 2 - left, v = share[s] + 1, half = 1 << (bits - 1);
    if (v < few) __ftl_put(w, v, bits - 1);
    else __ftl_put(w, v < half ? v : v + few, bits);
    left -= v ? v - 1 : 1, ++s;
    if (v == 1) {
      int run = 0;
      while (s + run < n && !share[s + run]) ++run;
      for (s += run; run >= 3; run -= 3) __ftl_put(w, 3, 2), __ftl_put_out(w);
      __ftl_put(w, run, 2);
    }
    __ftl_put_out(w);
  }
}
static void __ftl_whole_byte(struct __ftl_bit_writer* w) {
  w->have += -w->have & 7;
  __ftl_put_out(w);
}
struct __ftl_zstd {
  struct __ftl_lz lz;
  struct __ftl_bit_writer w;
  struct __ftl_xxh64 sum;
  unsigned int rep[3];
  struct __ftl_seq seqs[__FTL_ZSTD_BLOCK / 4 + 2];
  unsigned char codes[3][__FTL_ZSTD_BLOCK / 4 + 2], lits[__FTL_ZSTD_BLOCK + 8];
};
static long __ftl_zstd_tree(const unsigned char* weight, int n, unsigned char* out) {
  unsigned int count[13] = {0};
  int most = 0, kinds = 0;
  for (int i = 0; i < n; ++i) most = weight[i] > most ? weight[i] : most, ++count[weight[i]];
  for (int i = 0; i <= most; ++i) kinds += count[i] > 0;
  long size = 0;
  if (n > 2 && kinds > 1) {
    signed short share[13];
    struct __ftl_fse_coder c;
    struct __ftl_bit_writer w = {out + 1, 0, 0};
    unsigned int a, b;
    int i = n;
    __ftl_fse_shares(count, most + 1, n, 6, share);
    __ftl_fse_write(&w, share, most + 1, 6), __ftl_whole_byte(&w);
    __ftl_fse_code(&c, share, most + 1, 6);
    if (n & 1)
      a = __ftl_fse_first(&c, weight[--i]), b = __ftl_fse_first(&c, weight[--i]),
      a = __ftl_fse_put(&c, &w, a, weight[--i]);
    else b = __ftl_fse_first(&c, weight[--i]), a = __ftl_fse_first(&c, weight[--i]);
    while (i > 0) {
      b = __ftl_fse_put(&c, &w, b, weight[--i]), a = __ftl_fse_put(&c, &w, a, weight[--i]);
      __ftl_put_out(&w);
    }
    __ftl_put(&w, b & 63, 6), __ftl_put(&w, a & 63, 6), __ftl_put(&w, 1, 1), __ftl_put_out(&w), __ftl_whole_byte(&w);
    size = w.at - out;
    if (size - 1 < 128 && (n > 128 || size <= 1 + (n + 1) / 2)) {
      out[0] = size - 1;
      return size;
    }
  }
  if (n > 128) return 0;
  out[0] = 127 + n;
  for (int i = 0; i < n; i += 2) out[1 + i / 2] = weight[i] << 4 | (i + 1 < n ? weight[i + 1] : 0);
  return 1 + (n + 1) / 2;
}
static unsigned char* __ftl_zstd_plain_literals(const unsigned char* lits, unsigned long n, int same,
                                                unsigned char* out) {
  unsigned long form = n < 32 ? 0 : n < 4096 ? 1 : 3, h = same | form << 2 | n << (form ? 4 : 3), k = same ? 1 : n;
  memcpy(out, &h, 3), out += form == 3 ? 3 : form + 1;
  memcpy(out, lits, k);
  return out + k;
}
static unsigned char* __ftl_zstd_literals(const unsigned char* lits, unsigned long n, unsigned char* out) {
  unsigned int freq[256] = {0};
  unsigned char lens[256], weight[256];
  unsigned short code[256];
  int syms = 256, most = 0, one = n < 1024, next = 0;
  long bits = 0;
  if (n < 32) return __ftl_zstd_plain_literals(lits, n, 0, out);
  for (unsigned long i = 0; i < n; ++i) ++freq[lits[i]];
  if (freq[lits[0]] == n) return __ftl_zstd_plain_literals(lits, n, 1, out);
  while (!freq[syms - 1]) --syms;
  __ftl_code_lengths(freq, syms, 11, lens);
  for (int i = 0; i < syms; ++i) most = lens[i] > most ? lens[i] : most, bits += (long)freq[i] * lens[i];
  for (int l = most; l; --l, next >>= 1)
    for (int i = 0; i < syms; ++i)
      if (lens[i] == l) code[i] = next++;
  for (int i = 0; i < syms; ++i) weight[i] = lens[i] ? most + 1 - lens[i] : 0;
  unsigned long head = one         ? 3
                       : n < 16384 ? 4
                                   : 5,
                width = one         ? 10
                        : n < 16384 ? 14
                                    : 18,
                part = one ? n : (n + 3) / 4;
  unsigned char *at = out + head, *sizes;
  long tree = bits / 8 + 20 < (long)n ? __ftl_zstd_tree(weight, syms - 1, at) : 0;
  if (!tree) return __ftl_zstd_plain_literals(lits, n, 0, out);
  sizes = at += tree;
  if (!one) at += 6;
  for (int k = 0; k < (one ? 1 : 4); ++k) {
    struct __ftl_bit_writer w = {at, 0, 0};
    const unsigned char *from = lits + k * part, *p = k == 3 || one ? lits + n : from + part;
    for (; p - from >= 4; p -= 4) {
      for (int j = 1; j < 5; ++j) __ftl_put(&w, code[p[-j]], lens[p[-j]]);
      __ftl_put_out(&w);
    }
    while (p > from) --p, __ftl_put(&w, code[*p], lens[*p]);
    __ftl_put(&w, 1, 1), __ftl_put_out(&w), __ftl_whole_byte(&w);
    if (k < 3 && !one) sizes[2 * k] = w.at - at, sizes[2 * k + 1] = (w.at - at) >> 8;
    at = w.at;
  }
  unsigned long packed = at - out - head, h = 2 | (one ? 0 : head - 2) << 2 | n << 4 | packed << (4 + width);
  if (packed + head >= n) return __ftl_zstd_plain_literals(lits, n, 0, out);
  memcpy(out, &h, head);
  return at;
}
static int __ftl_zstd_shares(struct __ftl_fse_coder* c, int kind, const unsigned char* codes, long n,
                             struct __ftl_bit_writer* w) {
  unsigned int count[53] = {0};
  signed short share[53], known[53];
  int syms = 0, kinds = 0, log = __ftl_zstd_known_log[kind];
  long cost = 0, plain = 0;
  for (long i = 0; i < n; ++i) ++count[codes[i]];
  for (int s = 0; s < 53; ++s)
    if (count[s]) syms = s + 1, ++kinds;
  if (kinds == 1) {
    share[syms - 1] = 1;
    for (int s = 0; s < syms - 1; ++s) share[s] = 0;
    __ftl_fse_code(c, share, syms, 0);
    __ftl_put(w, syms - 1, 8), __ftl_put_out(w);
    return 1;
  }
  int fine = __ftl_top((unsigned)n) - 1, most = __ftl_zstd_most_log[kind];
  if (fine > most) fine = most;
  if (fine < 5) fine = 5;
  while (1 << fine < 2 * kinds && fine < most) ++fine;
  for (int s = 0; s < 53; ++s) known[s] = __ftl_zstd_known[kind][s];
  __ftl_fse_shares(count, syms, n, fine, share);
  for (int s = 0; s < syms; ++s) {
    if (!count[s]) continue;
    cost += (long)count[s] * (256 * fine - __ftl_log2(share[s] < 0 ? 1 : share[s]));
    plain += s < __ftl_zstd_known_n[kind] ? (long)count[s] * (256 * log - __ftl_log2(known[s] < 0 ? 1 : known[s]))
                                          : 1L << 40;
  }
  if (plain <= cost + 256 * 5 * kinds) {
    __ftl_fse_code(c, known, __ftl_zstd_known_n[kind], log);
    return 0;
  }
  __ftl_fse_write(w, share, syms, fine), __ftl_whole_byte(w);
  __ftl_fse_code(c, share, syms, fine);
  return 2;
}
void __ftl_zstd_begin(struct __ftl_zstd* z, unsigned long size, int sized) {
  unsigned char h[18] = {0x28, 0xB5, 0x2F, 0xFD};
  unsigned long n = 5, single = sized && size <= z->lz.window;
  int field = !sized ? 0 : size < 256 && single ? 1 : size < 256 ? 4 : size < 65792 ? 2 : size >> 32 ? 8 : 4;
  h[4] = (field == 8 ? 3 : field == 4 ? 2 : field == 2) << 6 | single << 5 | 4;
  if (!single) h[n++] = (__ftl_top(z->lz.window) - 10) << 3;
  if (field == 2) size -= 256;
  memcpy(h + n, &size, field), n += field;
  memcpy(z->w.at, h, n), z->w.at += n;
  z->rep[0] = 1, z->rep[1] = 4, z->rep[2] = 8;
  __ftl_xxh64_init(&z->sum);
}
static unsigned long __ftl_zstd_packed(struct __ftl_zstd* z, const unsigned char* b, unsigned int from, unsigned int n,
                                       unsigned char* out) {
  unsigned int rep[3] = {z->rep[0], z->rep[1], z->rep[2]}, state[3];
  unsigned char* lit = z->lits;
  const unsigned char* p = b + from;
  memcpy(z->lz.rep, rep, sizeof rep);
  long k = __ftl_lz_parse(&z->lz, b, from, from + n, z->seqs) - 1;
  for (long i = 0; i <= k; ++i) {
    struct __ftl_seq* q = &z->seqs[i];
    memcpy(lit, p, q->lit), lit += q->lit, p += q->lit + q->len;
    if (i == k) break;
    q->off = __ftl_rep_number(rep, q->off, !q->lit);
    __ftl_zstd_offset(rep, q->off, !q->lit);
    z->codes[0][i] = __ftl_ll_code(q->lit), z->codes[1][i] = __ftl_top(q->off), z->codes[2][i] = __ftl_ml_code(q->len);
  }
  struct __ftl_bit_writer w = {__ftl_zstd_literals(z->lits, lit - z->lits, out), 0, 0};
  if (k < 128) *w.at++ = k;
  else if (k < 0x7F00) *w.at++ = (k >> 8) + 128, *w.at++ = k;
  else *w.at++ = 255, *w.at++ = k - 0x7F00, *w.at++ = (k - 0x7F00) >> 8;
  if (k) {
    struct __ftl_fse_coder c[3];
    unsigned char *modes = w.at++, mode = 0;
    for (int i = 0; i < 3; ++i) mode |= __ftl_zstd_shares(&c[i], i, z->codes[i], k, &w) << (6 - 2 * i);
    *modes = mode;
    for (int i = 0; i < 3; ++i) state[i] = __ftl_fse_first(&c[i], z->codes[i][k - 1]);
    for (long i = k - 1; i >= 0; --i) {
      struct __ftl_seq q = z->seqs[i];
      int l = z->codes[0][i], f = z->codes[1][i], m = z->codes[2][i];
      if (i < k - 1) {
        state[1] = __ftl_fse_put(&c[1], &w, state[1], f), state[2] = __ftl_fse_put(&c[2], &w, state[2], m);
        state[0] = __ftl_fse_put(&c[0], &w, state[0], l), __ftl_put_out(&w);
      }
      __ftl_put(&w, q.lit - __ftl_ll_base[l], __ftl_ll_extra[l]),
          __ftl_put(&w, q.len - __ftl_ml_base[m], __ftl_ml_extra[m]);
      __ftl_put_out(&w), __ftl_put(&w, q.off - (1u << f), f), __ftl_put_out(&w);
      if ((unsigned long)(w.at - out) >= n) return 0;
    }
    for (int i = 2; i >= 0; --i) __ftl_put(&w, state[i] & ((1u << c[i].log) - 1), c[i].log);
    __ftl_put(&w, 1, 1), __ftl_put_out(&w), __ftl_whole_byte(&w);
  }
  if ((unsigned long)(w.at - out) >= n) return 0;
  memcpy(z->rep, rep, sizeof rep);
  return w.at - out;
}
void __ftl_zstd_block(struct __ftl_zstd* z, const unsigned char* b, unsigned int from, unsigned int to, int last) {
  unsigned int n = to - from, same = 1, h;
  unsigned char tmp[__FTL_ZSTD_BLOCK + 1024], *at = z->w.at;
  const unsigned char* p = b + from;
  __ftl_xxh64_update(&z->sum, p, n);
  while (same < n && p[same] == p[0]) ++same;
  unsigned long packed = n < 16 || same == n ? 0 : __ftl_zstd_packed(z, b, from, n, tmp);
  h = packed ? 4 | packed << 3 : (n && same == n) << 1 | n << 3;
  if (!packed) packed = n && same == n ? 1 : n;
  else p = tmp;
  h |= last, memcpy(at, &h, 3), memcpy(at + 3, p, packed), at += 3 + packed;
  if (last) h = __ftl_xxh64_final(&z->sum), memcpy(at, &h, 4), at += 4;
  z->w.at = at;
}
