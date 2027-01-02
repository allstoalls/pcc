// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_NEEDS_INPUT 0
#define __FTL_NEEDS_ROOM 1
#define __FTL_FINISHED 2
#define __FTL_DAMAGED 3
#define __FTL_INFLATE_ROOM 300
static const unsigned char __ftl_code_order[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};

static unsigned int __ftl_turned(unsigned int x, int n) {
  x = (x >> 1 & 0x5555) | (x & 0x5555) << 1;
  x = (x >> 2 & 0x3333) | (x & 0x3333) << 2;
  x = (x >> 4 & 0x0F0F) | (x & 0x0F0F) << 4;
  return ((x >> 8 & 0xFF) | (x & 0xFF) << 8) >> (16 - n);
}

#define __FTL_LITERAL 0x8000u
#define __FTL_SPECIAL 0x4000u
#define __FTL_SUBTABLE 0x2000u
#define __FTL_NO_CODE __FTL_SPECIAL
#define __FTL_LIT_BITS 11
#define __FTL_DIST_BITS 9
struct __ftl_inflater {
  unsigned int lit[2048 + 143 * 16], dist[512 + 15 * 64];
  unsigned long made, stored;
  int bit, mode, last;
};
static unsigned int __ftl_inflate_entry(int kind, int s) {
  if (!kind) return (unsigned)s << 16;
  if (kind == 2) return s < 30 ? (unsigned)__ftl_distance_base(s) << 16 | __ftl_distance_extra(s) : __FTL_NO_CODE;
  if (s < 256) return (unsigned)s << 16 | __FTL_LITERAL;
  if (s == 256) return 1u << 16 | __FTL_SPECIAL;
  return s < 286 ? (unsigned)__ftl_length_base[s - 257] << 16 | __ftl_length_extra[s - 257] : __FTL_NO_CODE;
}
int __ftl_inflate_table(unsigned int* t, int bits, const unsigned char* lens, int n, int kind) {
  int count[16] = {0}, next[17], left = 1, most = 0, end = 1 << bits;
  for (int i = 0; i < n; ++i) ++count[lens[i]];
  next[1] = 0;
  for (int l = 1; l < 16; ++l) {
    left = 2 * left - count[l];
    if (left < 0) return 0;
    if (count[l]) most = l;
    next[l + 1] = (next[l] + count[l]) << 1;
  }
  if (left && (!kind || most > 1)) return 0;
  if (left)
    for (int i = 0; i < end; ++i) t[i] = __FTL_NO_CODE;
  int sub = most - bits;
  for (int l = 1, prefix = -1, at = 0; l <= most; ++l)
    for (int s = 0; count[l] && s < n; ++s) {
      if (lens[s] != l) continue;
      --count[l];
      unsigned int code = __ftl_turned(next[l]++, l), e = __ftl_inflate_entry(kind, s);
      e = (e & 0xE000) == __FTL_NO_CODE && !(e >> 16) ? e : e + (l << 8 | l);
      if (l <= bits) {
        for (int i = code; i < 1 << bits; i += 1 << l) t[i] = e;
        continue;
      }
      if ((int)(code & ((1 << bits) - 1)) != prefix) {
        prefix = code & ((1 << bits) - 1), at = end, end += 1 << sub;
        t[prefix] = (unsigned)at << 16 | __FTL_SPECIAL | __FTL_SUBTABLE | sub << 8 | bits;
      }
      for (int i = code >> bits; i < 1 << sub; i += 1 << (l - bits)) t[at + i] = e;
    }
  return 1;
}
void __ftl_inflate_init(struct __ftl_inflater* s) { s->made = s->stored = 0, s->bit = s->mode = s->last = 0; }
#define __FTL_FILL() \
  do { \
    unsigned long w = 0; \
    if (at + 8 <= n) memcpy(&w, in + at, 8); \
    else if (at < n) memcpy(&w, in + at, n - at); \
    buf |= w << have, at += (63 - have) >> 3, have |= 56; \
  } while (0)
#define __FTL_TAKE(k) (buf >>= (k), have -= (k))
#define __FTL_USED() (8 * at - have)
static void __ftl_copy_far(unsigned char* to, const unsigned char* from, unsigned long len) {
  unsigned char* end = to + len;
  do {
    __builtin_memcpy(to, from, 16), __builtin_memcpy(to + 16, from + 16, 16);
    to += 32, from += 32;
  } while (to < end);
}
static void __ftl_copy_match(unsigned char* to, unsigned long dist, unsigned long len) {
  if (dist >= 16) {
    __ftl_copy_far(to, to - dist, len);
    return;
  }
  for (int i = 0; i < 16; ++i) to[i] = to[i - (long)dist];
  unsigned char* end = to + len;
  unsigned long w[2], step = 16 - 16 % dist;
  for (to += step; to < end; to += step) __builtin_memcpy(w, to - step, 16), __builtin_memcpy(to, w, 16);
}
static int __ftl_inflate_header(struct __ftl_inflater* s, const unsigned char* in, unsigned long n,
                                unsigned long* pos) {
  unsigned long at = *pos >> 3, buf = 0;
  int have = 0, kind, nlen, ndist, ncode, i, sym;
  unsigned char lens[320] = {0};
  __FTL_FILL();
  __FTL_TAKE(*pos & 7);
  s->last = buf & 1, kind = buf >> 1 & 3;
  __FTL_TAKE(3);
  if (__FTL_USED() > 8 * n) return __FTL_NEEDS_INPUT;
  if (kind == 3) return __FTL_DAMAGED;
  if (!kind) {
    __FTL_TAKE(have & 7);
    unsigned int len = buf & 0xFFFF, inv = buf >> 16 & 0xFFFF;
    __FTL_TAKE(32);
    if (__FTL_USED() > 8 * n) return __FTL_NEEDS_INPUT;
    if ((len ^ inv) != 0xFFFF) return __FTL_DAMAGED;
    s->stored = len, s->mode = 1, *pos = __FTL_USED();
    return __FTL_FINISHED;
  }
  if (kind == 1) {
    for (i = 0; i < 288; ++i) lens[i] = i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8;
    __ftl_inflate_table(s->lit, __FTL_LIT_BITS, lens, 288, 1);
    for (i = 0; i < 32; ++i) lens[i] = 5;
    __ftl_inflate_table(s->dist, __FTL_DIST_BITS, lens, 32, 2);
    s->mode = 2, *pos = __FTL_USED();
    return __FTL_FINISHED;
  }
  nlen = (buf & 31) + 257, ndist = (buf >> 5 & 31) + 1, ncode = (buf >> 10 & 15) + 4;
  __FTL_TAKE(14);
  if (__FTL_USED() > 8 * n) return __FTL_NEEDS_INPUT;
  if (nlen > 286 || ndist > 30) return __FTL_DAMAGED;
  for (i = 0; i < ncode; ++i) {
    __FTL_FILL();
    lens[__ftl_code_order[i]] = buf & 7;
    __FTL_TAKE(3);
  }
  if (__FTL_USED() > 8 * n) return __FTL_NEEDS_INPUT;
  unsigned int codes[128];
  if (!__ftl_inflate_table(codes, 7, lens, 19, 0)) return __FTL_DAMAGED;
  for (i = 0; i < 19; ++i) lens[i] = 0;
  for (i = 0; i < nlen + ndist;) {
    __FTL_FILL();
    unsigned int e = codes[buf & 127], len = 0;
    int times = 1;
    __FTL_TAKE(e & 63);
    sym = e >> 16;
    if (sym < 16) len = sym;
    else if (sym == 16) len = i ? lens[i - 1] : 0, times = 3 + (buf & 3), __FTL_TAKE(2);
    else if (sym == 17) times = 3 + (buf & 7), __FTL_TAKE(3);
    else times = 11 + (buf & 127), __FTL_TAKE(7);
    if (__FTL_USED() > 8 * n) return __FTL_NEEDS_INPUT;
    if (i + times > nlen + ndist || (sym == 16 && !i)) return __FTL_DAMAGED;
    while (times--) lens[i++] = len;
  }
  if (!lens[256] || !__ftl_inflate_table(s->lit, __FTL_LIT_BITS, lens, nlen, 1)
      || !__ftl_inflate_table(s->dist, __FTL_DIST_BITS, lens + nlen, ndist, 2))
    return __FTL_DAMAGED;
  s->mode = 2, *pos = __FTL_USED();
  return __FTL_FINISHED;
}
int __ftl_inflate(struct __ftl_inflater* s, const unsigned char* in, unsigned long n, unsigned long* used,
                  unsigned char* out, unsigned long* to, unsigned long room) {
  unsigned long pos = s->bit, o = *to, start = o, at, buf;
  int why = __FTL_NEEDS_INPUT, have;
  while (s->mode != 3) {
    if (!s->mode) {
      if ((why = __ftl_inflate_header(s, in, n, &pos)) != __FTL_FINISHED) break;
    } else if (s->mode == 1) {
      unsigned long k = s->stored, here = n - pos / 8;
      if (k > here) k = here;
      if (k > room - o) k = room - o;
      memcpy(out + o, in + pos / 8, k);
      o += k, pos += 8 * k, s->stored -= k;
      if (!s->stored) s->mode = s->last ? 3 : 0;
      else {
        why = o == room ? __FTL_NEEDS_ROOM : __FTL_NEEDS_INPUT;
        break;
      }
    } else {
      const unsigned int *lit = s->lit, *dist = s->dist;
      unsigned long made = s->made - start, mark, back;
      at = pos >> 3, buf = 0, have = 0;
      __FTL_FILL();
      __FTL_TAKE(pos & 7);
      for (;;) {
        mark = __FTL_USED(), back = o;
        if (room - o < __FTL_INFLATE_ROOM) {
          why = __FTL_NEEDS_ROOM;
          break;
        }
        __FTL_FILL();
        unsigned int e = lit[buf & 2047];
        if (e & __FTL_LITERAL) {
          out[o++] = e >> 16;
          __FTL_TAKE(e & 63);
          e = lit[buf & 2047];
          if (e & __FTL_LITERAL) {
            out[o++] = e >> 16;
            __FTL_TAKE(e & 63);
            e = lit[buf & 2047];
          }
        }
        if (e & __FTL_SUBTABLE) e = lit[(e >> 16) + (buf >> __FTL_LIT_BITS & ((1u << (e >> 8 & 31)) - 1))];
        unsigned int now = e & 63, d;
        unsigned long len = (e >> 16) + ((buf & ((1UL << now) - 1)) >> (e >> 8 & 31)), far;
        __FTL_TAKE(now);
        if (e & __FTL_LITERAL) {
          out[o++] = e >> 16;
          if (at >= n && __FTL_USED() > 8 * n) {
            why = __FTL_NEEDS_INPUT;
            break;
          }
          continue;
        }
        if (e & __FTL_SPECIAL) {
          if (__FTL_USED() > 8 * n) {
            why = __FTL_NEEDS_INPUT;
            break;
          }
          if (!(e >> 16)) return __FTL_DAMAGED;
          mark = __FTL_USED(), back = o, s->mode = s->last ? 3 : 0, why = __FTL_FINISHED;
          break;
        }
        __FTL_FILL();
        d = dist[buf & 511];
        if (d & __FTL_SUBTABLE) d = dist[(d >> 16) + (buf >> __FTL_DIST_BITS & ((1u << (d >> 8 & 31)) - 1))];
        now = d & 63, far = (d >> 16) + ((buf & ((1UL << now) - 1)) >> (d >> 8 & 31));
        __FTL_TAKE(now);
        if (at >= n && __FTL_USED() > 8 * n) {
          why = __FTL_NEEDS_INPUT;
          break;
        }
        if (d & __FTL_SPECIAL || far > made + o) return __FTL_DAMAGED;
        __ftl_copy_match(out + o, far, len), o += len;
      }
      pos = mark, o = back;
      if (why != __FTL_FINISHED) break;
    }
  }
  if (s->mode == 3) why = __FTL_FINISHED, pos = (pos + 7) & ~7UL;
  if (why != __FTL_DAMAGED) s->made += o - start, s->bit = pos & 7, *used = pos >> 3, *to = o;
  return why;
}

struct __ftl_deflate {
  struct __ftl_lz lz;
  struct __ftl_seq seqs[(1 << 17) / 4 + 2];
  struct __ftl_bit_writer w;
};
#define __FTL_DEFLATE_BLOCK (1u << 17)
static void __ftl_codes(const unsigned char* lens, int n, unsigned short* codes) {
  int next[17] = {0}, count[17] = {0};
  for (int i = 0; i < n; ++i) ++count[lens[i]];
  count[0] = 0;
  for (int l = 1; l < 17; ++l) next[l] = (next[l - 1] + count[l - 1]) << 1;
  for (int i = 0; i < n; ++i) codes[i] = lens[i] ? __ftl_turned(next[lens[i]]++, lens[i]) : 0;
}
static int __ftl_deflate_runs(const unsigned char* lens, int n, unsigned short* out) {
  int k = 0;
  for (int i = 0, run; i < n; i += run) {
    for (run = 1; i + run < n && lens[i + run] == lens[i];) ++run;
    if (!lens[i] && run > 2)
      run = run < 138 ? run : 138, out[k++] = run < 11 ? 17 | (run - 3) << 8 : 18 | (run - 11) << 8;
    else if (i && lens[i] == lens[i - 1] && run > 2) run = run < 6 ? run : 6, out[k++] = 16 | (run - 3) << 8;
    else run = 1, out[k++] = lens[i];
  }
  return k;
}
void __ftl_deflate_block(struct __ftl_deflate* z, const unsigned char* b, unsigned int from, unsigned int to,
                         int last) {
  static const unsigned char run_extra[3] = {2, 3, 7};
  unsigned int lit_freq[288] = {0}, dist_freq[30] = {0}, code_freq[19] = {0};
  unsigned char lit_len[288], dist_len[32], code_len[19], all[320];
  unsigned short lit_code[288], dist_code[32], code_code[19], runs[320];
  long k = __ftl_lz_parse(&z->lz, b, from, to, z->seqs), extra = 0, fixed = 3, dynamic, n = to - from;
  const unsigned char* p = b + from;
  for (long i = 0; i < k; ++i) {
    struct __ftl_seq q = z->seqs[i];
    for (unsigned int j = 0; j < q.lit; ++j) ++lit_freq[p[j]];
    p += q.lit + q.len;
    if (!q.len) continue;
    int d = __ftl_distance_code(q.off);
    for (unsigned int len = q.len, part; len; len -= part) {
      part = len > 260 ? 258 : len > 258 ? len - 3 : len;
      int c = __ftl_length_code(part);
      ++lit_freq[257 + c], ++dist_freq[d], extra += __ftl_length_extra[c] + __ftl_distance_extra(d);
    }
  }
  lit_freq[256] = 1;
  __ftl_code_lengths(lit_freq, 286, 15, lit_len);
  __ftl_code_lengths(dist_freq, 30, 15, dist_len);
  int nlen = 286, ndist = 30, ncode = 19, nruns;
  while (nlen > 257 && !lit_len[nlen - 1]) --nlen;
  while (ndist > 1 && !dist_len[ndist - 1]) --ndist;
  memcpy(all, lit_len, nlen), memcpy(all + nlen, dist_len, ndist);
  nruns = __ftl_deflate_runs(all, nlen + ndist, runs);
  for (int i = 0; i < nruns; ++i) ++code_freq[runs[i] & 255];
  __ftl_code_lengths(code_freq, 19, 7, code_len);
  while (ncode > 4 && !code_len[__ftl_code_order[ncode - 1]]) --ncode;
  dynamic = 3 + 14 + 3 * ncode;
  for (int i = 0; i < nruns; ++i)
    dynamic += code_len[runs[i] & 255] + ((runs[i] & 255) > 15 ? run_extra[(runs[i] & 255) - 16] : 0);
  for (int i = 0; i < 286; ++i)
    dynamic += (long)lit_freq[i] * lit_len[i],
        fixed += (long)lit_freq[i] * (i < 144 || i >= 280 ? 8 : i < 256 ? 9 : 7);
  for (int i = 0; i < 30; ++i) dynamic += (long)dist_freq[i] * dist_len[i], fixed += 5L * dist_freq[i];
  struct __ftl_bit_writer w = z->w;
  if (8 * n + 40 * (n / 65535 + 1) <= (fixed < dynamic ? fixed : dynamic) + extra) {
    for (p = b + from;; p += 65535, n -= 65535) {
      unsigned int part = n > 65535 ? 65535 : n;
      __ftl_put(&w, last && part == n, 3), __ftl_put_out(&w);
      __ftl_put(&w, 0, -w.have & 7), __ftl_put(&w, part | (unsigned long)(part ^ 0xFFFF) << 16, 32), __ftl_put_out(&w);
      memcpy(w.at, p, part), w.at += part;
      if (part == n) break;
    }
    z->w = w;
    return;
  }
  __ftl_put(&w, last | (fixed <= dynamic ? 1 : 2) << 1, 3);
  if (fixed <= dynamic) {
    for (int i = 0; i < 288; ++i) lit_len[i] = i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8;
    for (int i = 0; i < 30; ++i) dist_len[i] = 5;
    __ftl_put_out(&w);
  } else {
    __ftl_codes(code_len, 19, code_code);
    __ftl_put(&w, nlen - 257 | (ndist - 1) << 5 | (ncode - 4) << 10, 14), __ftl_put_out(&w);
    for (int i = 0; i < ncode; ++i) __ftl_put(&w, code_len[__ftl_code_order[i]], 3), __ftl_put_out(&w);
    for (int i = 0, s; i < nruns; ++i) {
      s = runs[i] & 255, __ftl_put(&w, code_code[s], code_len[s]);
      if (s > 15) __ftl_put(&w, runs[i] >> 8, run_extra[s - 16]);
      __ftl_put_out(&w);
    }
  }
  __ftl_codes(lit_len, fixed <= dynamic ? 288 : 286, lit_code), __ftl_codes(dist_len, 30, dist_code);
  p = b + from;
  for (long i = 0; i < k; ++i) {
    struct __ftl_seq q = z->seqs[i];
    for (; q.lit >= 3; q.lit -= 3, p += 3) {
      for (int j = 0; j < 3; ++j) __ftl_put(&w, lit_code[p[j]], lit_len[p[j]]);
      __ftl_put_out(&w);
    }
    for (; q.lit; --q.lit, ++p) __ftl_put(&w, lit_code[*p], lit_len[*p]);
    __ftl_put_out(&w);
    p += q.len;
    if (!q.len) continue;
    int d = __ftl_distance_code(q.off);
    for (unsigned int len = q.len, part; len; len -= part) {
      part = len > 260 ? 258 : len > 258 ? len - 3 : len;
      int c = __ftl_length_code(part);
      __ftl_put(&w, lit_code[257 + c], lit_len[257 + c]),
          __ftl_put(&w, part - __ftl_length_base[c], __ftl_length_extra[c]);
      __ftl_put(&w, dist_code[d], dist_len[d]), __ftl_put(&w, q.off - __ftl_distance_base(d), __ftl_distance_extra(d));
      __ftl_put_out(&w);
    }
  }
  __ftl_put(&w, lit_code[256], lit_len[256]), __ftl_put_out(&w);
  z->w = w;
}
