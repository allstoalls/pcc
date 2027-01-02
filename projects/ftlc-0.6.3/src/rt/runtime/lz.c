// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_seq {
  unsigned int lit, len, off;
};
struct __ftl_lz {
  unsigned int *head, *chain, done, window, rep[3];
  int head_log, chain_log, depth, enough, lazy, reps;
  struct __ftl_prices* prices;
};
struct __ftl_hit {
  unsigned int len, off;
  int gain;
};
static unsigned int __ftl_load4(const unsigned char* p) {
  unsigned int w;
  memcpy(&w, p, 4);
  return w;
}
static unsigned int __ftl_lz_hash(const unsigned char* p, int log) {
  return __ftl_load4(p) * 0x9E3779B1u >> (32 - log);
}
static unsigned long __ftl_same(const unsigned char* a, const unsigned char* b, const unsigned char* end) {
  const unsigned char* start = a;
  unsigned long x, y;
  for (; a + 8 <= end; a += 8, b += 8) {
    memcpy(&x, a, 8), memcpy(&y, b, 8);
    if (x != y) return a - start + (__builtin_ctzl(x ^ y) >> 3);
  }
  while (a < end && *a == *b) ++a, ++b;
  return a - start;
}
static struct __ftl_hit __ftl_lz_find(struct __ftl_lz* z, const unsigned char* b, unsigned int at,
                                      const unsigned char* end) {
  unsigned int mask = (1u << z->chain_log) - 1, low = at > z->window ? at - z->window : 0, c, r = z->rep[0], len;
  struct __ftl_hit h = {3, 0, 0};
  if (at > z->done + 1024) z->done = at - 256;
  for (; z->done <= at; ++z->done) {
    unsigned int* head = z->head + __ftl_lz_hash(b + z->done, z->head_log);
    z->chain[z->done & mask] = *head, *head = z->done;
  }
  if (z->reps && r && r <= at && __ftl_load4(b + at) == __ftl_load4(b + at - r))
    h.len = __ftl_same(b + at, b + at - r, end), h.off = r, h.gain = 4 * h.len + 1;
  c = z->chain[at & mask];
  for (int left = z->depth; left && c < at && c >= low; --left) {
    if (__ftl_load4(b + c + h.len - 3) == __ftl_load4(b + at + h.len - 3)
        && (len = __ftl_same(b + at, b + c, end)) > h.len) {
      int gain = 4 * len - (31 - __builtin_clz(at - c));
      if (gain > h.gain) h.len = len, h.off = at - c, h.gain = gain;
      if (len >= (unsigned)z->enough || b + at + len == end) break;
    }
    unsigned int before = z->chain[c & mask];
    if (before >= c) break;
    c = before;
  }
  return h;
}
static unsigned int __ftl_lz_hash8(const unsigned char* p, int log, int bytes) {
  unsigned long w;
  memcpy(&w, p, 8);
  return (w << (64 - 8 * bytes)) * 0x9E3779B185EBCA87UL >> (64 - log);
}
static long __ftl_lz_quick(struct __ftl_lz* z, const unsigned char* b, unsigned int from, unsigned int to,
                           struct __ftl_seq* s) {
  unsigned int at = from, lit = from, last = to - from > 16 ? to - 12 : from, r = z->rep[0], r2 = z->rep[1],
               window = z->window;
  unsigned int *far = z->head, *near = z->chain;
  int far_log = z->head_log, near_log = z->chain_log;
  const unsigned char* end = b + to;
  long k = 0;
  while (at < last) {
    unsigned int *f = far + __ftl_lz_hash8(b + at, far_log, 8), *q = near + __ftl_lz_hash8(b + at, near_log, 5), c = *f,
                 d = *q, len, off;
    *f = *q = at;
    if (r && r <= at && __ftl_load4(b + at + 1) == __ftl_load4(b + at + 1 - r)) {
      ++at, off = r, len = __ftl_same(b + at, b + at - r, end);
    } else {
      if (c < at && at - c <= window && !memcmp(b + c, b + at, 8)) {
        off = at - c;
      } else if (d < at && at - d <= window && __ftl_load4(b + d) == __ftl_load4(b + at)) {
        off = at - d;
        f = far + __ftl_lz_hash8(b + at + 1, far_log, 8), c = *f, *f = at + 1;
        if (c < at + 1 && at + 1 - c <= window && !memcmp(b + c, b + at + 1, 8)) ++at, off = at - c;
      } else {
        at += 1 + ((at - lit) >> 8);
        continue;
      }
      len = __ftl_same(b + at, b + at - off, end);
      while (at > lit && at > off && b[at - 1] == b[at - 1 - off]) --at, ++len;
      r2 = r, r = off;
    }
    s[k++] = (struct __ftl_seq){at - lit, len, off};
    unsigned int mid = at + 2;
    at += len, lit = at;
    if (at >= last) break;
    far[__ftl_lz_hash8(b + mid, far_log, 8)] = near[__ftl_lz_hash8(b + mid, near_log, 5)] = mid;
    far[__ftl_lz_hash8(b + at - 2, far_log, 8)] = near[__ftl_lz_hash8(b + at - 1, near_log, 5)] = at - 2;
    while (at < last && r2 && r2 <= at && __ftl_load4(b + at) == __ftl_load4(b + at - r2)) {
      off = r2, r2 = r, r = off, len = __ftl_same(b + at, b + at - off, end);
      far[__ftl_lz_hash8(b + at, far_log, 8)] = near[__ftl_lz_hash8(b + at, near_log, 5)] = at;
      s[k++] = (struct __ftl_seq){0, len, off};
      at += len, lit = at;
    }
  }
  s[k++] = (struct __ftl_seq){to - lit, 0, 0};
  return k;
}
static int __ftl_top(unsigned int x) { return 31 - __builtin_clz(x); }
static const unsigned short __ftl_length_base[29] = {3,  4,  5,  6,  7,  8,  9,  10, 11,  13,  15,  17,  19,  23, 27,
                                                     31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258};
static const unsigned char __ftl_length_extra[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2,
                                                     2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
static int __ftl_distance_extra(int code) { return code < 4 ? 0 : code / 2 - 1; }
static int __ftl_distance_base(int code) { return code < 4 ? code + 1 : ((2 + code % 2) << (code / 2 - 1)) + 1; }
static int __ftl_length_code(unsigned int len) {
  if (len < 11) return len - 3;
  if (len == 258) return 28;
  int top = 31 - __builtin_clz(len - 3);
  return 4 * (top - 1) + ((len - 3) >> (top - 2) & 3);
}
static int __ftl_distance_code(unsigned int far) {
  if (far < 5) return far - 1;
  int top = 31 - __builtin_clz(far - 1);
  return 2 * top + ((far - 1) >> (top - 1) & 1);
}
static const unsigned int __ftl_ll_base[36] = {0,  1,  2,   3,   4,   5,    6,    7,    8,    9,     10,    11,
                                               12, 13, 14,  15,  16,  18,   20,   22,   24,   28,    32,    40,
                                               48, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536};
static const unsigned char __ftl_ll_extra[36] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,  0,  0,  1,  1,
                                                 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16};
static const unsigned int __ftl_ml_base[53] = {
    3,  4,  5,  6,  7,  8,  9,  10,  11,  12,  13,   14,   15,   16,   17,    18,    19,   20,
    21, 22, 23, 24, 25, 26, 27, 28,  29,  30,  31,   32,   33,   34,   35,    37,    39,   41,
    43, 47, 51, 59, 67, 83, 99, 131, 259, 515, 1027, 2051, 4099, 8195, 16387, 32771, 65539};
static const unsigned char __ftl_ml_extra[53] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,  0,  0,  0,  0,  0,  0, 0,
                                                 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,  0,  0,  0,  1,  1,  1, 1,
                                                 2, 2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16};
static int __ftl_ll_code(unsigned int x) {
  if (x < 16) return x;
  if (x >= 64) return __ftl_top(x) + 19;
  return x < 24 ? 16 + (x - 16) / 2 : x < 32 ? 20 + (x - 24) / 4 : x < 48 ? 22 + (x - 32) / 8 : 24;
}
static int __ftl_ml_code(unsigned int len) {
  unsigned int x = len - 3;
  if (x < 32) return x;
  if (x >= 128) return __ftl_top(x) + 36;
  return x < 40   ? 32 + (x - 32) / 2
         : x < 48 ? 36 + (x - 40) / 4
         : x < 64 ? 38 + (x - 48) / 8
         : x < 96 ? 40 + (x - 64) / 16
                  : 42;
}
static unsigned int __ftl_zstd_offset(unsigned int* rep, unsigned int v, int no_literals) {
  unsigned int off = v - 3, k = v - 1 + no_literals;
  if (v <= 3) {
    if (!k) return rep[0];
    off = k == 3 ? rep[0] - 1 : rep[k];
    if (k == 1) {
      rep[1] = rep[0];
      return rep[0] = off;
    }
  }
  rep[2] = rep[1], rep[1] = rep[0];
  return rep[0] = off;
}
static int __ftl_log2(unsigned int x) {
  int top = __ftl_top(x);
  return 256 * top + (int)(((unsigned long)x << 8 >> top) - 256);
}

struct __ftl_node {
  unsigned int price, len, off, run, to, rep[3];
};
#define __FTL_NODES 4096
struct __ftl_prices {
  int lit[256], run[36], off[32], len[53], known;
  struct __ftl_node node[__FTL_NODES + 1100];
};
static int __ftl_lz_tree(struct __ftl_lz* z, const unsigned char* b, unsigned int at, const unsigned char* end,
                         struct __ftl_hit* h) {
  unsigned int mask = (1u << (z->chain_log - 1)) - 1, *head = z->head + __ftl_lz_hash(b + at, z->head_log), c = *head;
  unsigned int *below = z->chain + 2 * (at & mask), *above = below + 1, low = at > z->window ? at - z->window : 0;
  unsigned int len_below = 0, len_above = 0, best = 3;
  int k = 0;
  *head = at;
  for (int left = z->depth; left && c && c < at && c >= low && at - c <= mask; --left) {
    unsigned int *next = z->chain + 2 * (c & mask), len = len_below < len_above ? len_below : len_above, before = c;
    len += __ftl_same(b + at + len, b + c + len, end);
    if (len > best && !memcmp(b + at, b + c, len)) best = len, h[k++] = (struct __ftl_hit){len, at - c, 0};
    if (b + at + len == end || len >= 4096) break;
    if (b[c + len] < b[at + len]) *below = c, len_below = len, below = next + 1, c = *below;
    else *above = c, len_above = len, above = next, c = *above;
    if (c >= before) break;
  }
  *below = *above = 0;
  return k;
}
static void __ftl_price(const unsigned int* count, int n, int* price) {
  unsigned int total = n;
  for (int i = 0; i < n; ++i) total += 2 * count[i];
  for (int i = 0; i < n; ++i) price[i] = __ftl_log2(total) - __ftl_log2(2 * count[i] + 1);
}
static int __ftl_run_price(const struct __ftl_lz* z, unsigned int n) {
  int c = __ftl_ll_code(n);
  return z->reps ? z->prices->run[c] + 256 * __ftl_ll_extra[c] : 0;
}
static int __ftl_len_price(const struct __ftl_lz* z, unsigned int n) {
  int c = z->reps ? __ftl_ml_code(n) : __ftl_length_code(n);
  return z->prices->len[c] + 256 * (z->reps ? __ftl_ml_extra[c] : __ftl_length_extra[c]);
}
static int __ftl_off_price(const struct __ftl_lz* z, unsigned int off) {
  int c = z->reps ? __ftl_top(off) : __ftl_distance_code(off);
  return z->prices->off[c] + 256 * (z->reps ? c : __ftl_distance_extra(c));
}
static unsigned int __ftl_rep_number(const unsigned int* rep, unsigned int off, int none) {
  for (int j = 1; j < 4; ++j)
    if ((j - 1 + none < 3 ? rep[j - 1 + none] : rep[0] - 1) == off) return j;
  return off + 3;
}
static void __ftl_lz_offer(struct __ftl_node* v, unsigned int* most, unsigned int to, unsigned int price,
                           unsigned int len, unsigned int off) {
  while (*most < to) v[++*most].price = ~0u;
  if (price < v[to].price) v[to].price = price, v[to].len = len, v[to].off = off;
}
static long __ftl_lz_smallest(struct __ftl_lz* z, const unsigned char* b, unsigned int from, unsigned int to,
                              struct __ftl_seq* s) {
  struct __ftl_prices* p = z->prices;
  struct __ftl_node* v = p->node;
  struct __ftl_hit hits[128];
  unsigned int at = from, lit = from, last = to - from > 16 ? to - 12 : from, count[4][256] = {{0}}, rep[3];
  const unsigned char* end = b + to;
  long k = 0;
  if (!p->known) {
    for (unsigned int i = from; i < to; ++i) ++count[0][b[i]];
    __ftl_price(count[0], 256, p->lit), memset(count, 0, sizeof count);
    for (int i = 0; i < 53; ++i) p->len[i] = 1024 + 24 * i;
    for (int i = 0; i < 36; ++i) p->run[i] = 512 + 96 * i;
    for (int i = 0; i < 32; ++i) p->off[i] = 1280;
  }
  memcpy(rep, z->rep, sizeof rep);
  while (at < last) {
    unsigned int most = 0, i = 0, len = 0, off = 0, none = 0;
    v[0].price = v[0].len = v[0].to = 0, v[0].run = at - lit;
    memcpy(v[0].rep, rep, sizeof rep);
    for (;;) {
      struct __ftl_node* q = v + i;
      if (i) {
        unsigned int price =
            q[-1].price + p->lit[b[at + i - 1]] + __ftl_run_price(z, q[-1].run + 1) - __ftl_run_price(z, q[-1].run);
        q->to = 0;
        if (price <= q->price) {
          q->price = price, q->len = 0, q->run = q[-1].run + 1;
          memcpy(q->rep, q[-1].rep, sizeof rep);
        } else {
          const struct __ftl_node* start = q - q->len;
          q->run = 0;
          memcpy(q->rep, start->rep, sizeof rep);
          __ftl_zstd_offset(q->rep, __ftl_rep_number(q->rep, q->off, !start->run), !start->run);
        }
      }
      if (at + i >= last || i >= __FTL_NODES) break;
      unsigned int here = q->price + __ftl_run_price(z, 0), l = 4;
      for (int j = !q->run; z->reps && j < 3 + !q->run; ++j) {
        unsigned int r = j < 3 ? q->rep[j] : q->rep[0] - 1, n;
        if (!r || r > at + i || __ftl_load4(b + at + i) != __ftl_load4(b + at + i - r)) continue;
        n = __ftl_same(b + at + i, b + at + i - r, end);
        if (n >= (unsigned)z->enough && n > len) len = n, off = r;
        for (n = n < 256 ? n : 256; n > 3; --n)
          __ftl_lz_offer(v, &most, i + n, here + __ftl_off_price(z, j + !!q->run) + __ftl_len_price(z, n), n, r);
      }
      int n = __ftl_lz_tree(z, b, at + i, end, hits);
      if (n && hits[n - 1].len >= (unsigned)z->enough && hits[n - 1].len > len)
        len = hits[n - 1].len, off = hits[n - 1].off;
      if (len) break;
      for (int j = 0; j < n; ++j)
        for (int o = __ftl_off_price(z, hits[j].off + 3 * z->reps); l <= hits[j].len; ++l)
          __ftl_lz_offer(v, &most, i + l, here + o + __ftl_len_price(z, l), l, hits[j].off);
      if (none = i == most) break;
      ++i;
    }
    for (unsigned int j = i; j;)
      if (v[j].len) v[j - v[j].len].to = j, j -= v[j].len;
      else --j;
    for (unsigned int j = 0; j < i;) {
      unsigned int next = v[j].to;
      if (!next) ++j;
      else s[k++] = (struct __ftl_seq){at + j - lit, next - j, v[next].off}, j = next, lit = at + j;
    }
    memcpy(rep, v[i].rep, sizeof rep), at += i + none;
    if (len) {
      __ftl_zstd_offset(rep, __ftl_rep_number(rep, off, at == lit), at == lit);
      for (unsigned int j = 1; j < len && j < 256 && at + j < last; ++j) __ftl_lz_tree(z, b, at + j, end, hits);
      s[k++] = (struct __ftl_seq){at - lit, len, off}, at += len, lit = at;
    }
  }
  s[k++] = (struct __ftl_seq){to - lit, 0, 0};
  memcpy(rep, z->rep, sizeof rep), at = from;
  for (long i = 0; i < k; ++i) {
    struct __ftl_seq q = s[i];
    for (unsigned int j = 0; j < q.lit; ++j) ++count[0][b[at + j]];
    at += q.lit + q.len;
    if (!q.len) break;
    unsigned int o = z->reps ? __ftl_rep_number(rep, q.off, !q.lit) : q.off;
    if (z->reps) __ftl_zstd_offset(rep, o, !q.lit);
    ++count[1][__ftl_ll_code(q.lit)], ++count[2][z->reps ? __ftl_top(o) : __ftl_distance_code(o)];
    ++count[3][z->reps ? __ftl_ml_code(q.len) : __ftl_length_code(q.len < 258 ? q.len : 258)];
  }
  __ftl_price(count[0], 256, p->lit), __ftl_price(count[1], 36, p->run), __ftl_price(count[2], 32, p->off);
  __ftl_price(count[3], 53, p->len), p->known = 1;
  return k;
}
static long __ftl_lz_parse(struct __ftl_lz* z, const unsigned char* b, unsigned int from, unsigned int to,
                           struct __ftl_seq* s) {
  if (!z->depth) return __ftl_lz_quick(z, b, from, to, s);
  if (z->prices) {
    if (!z->prices->known) {
      __ftl_lz_smallest(z, b, from, to, s);
      memset(z->head, 0, 4L << z->head_log);
    }
    return __ftl_lz_smallest(z, b, from, to, s);
  }
  unsigned int at = from, lit = from, last = to - from > 16 ? to - 12 : from;
  long k = 0;
  while (at < last) {
    struct __ftl_hit h = __ftl_lz_find(z, b, at, b + to), g;
    if (!h.off) {
      at += 1 + ((at - lit) >> 8);
      continue;
    }
    for (int step = 1; step <= z->lazy && at + step < last && h.len < (unsigned)z->enough; ++step) {
      g = __ftl_lz_find(z, b, at + step, b + to);
      if (g.off && g.gain > h.gain + 3 * step) at += step, h = g, step = 0;
    }
    s[k++] = (struct __ftl_seq){at - lit, h.len, h.off};
    z->rep[0] = h.off, at += h.len, lit = at;
  }
  s[k++] = (struct __ftl_seq){to - lit, 0, 0};
  return k;
}
static void __ftl_lz_moved(struct __ftl_lz* z, unsigned int by) {
  for (long i = 0; i < 1L << z->head_log; ++i) z->head[i] = z->head[i] > by ? z->head[i] - by : 0;
  for (long i = 0; i < 1L << z->chain_log; ++i) z->chain[i] = z->chain[i] > by ? z->chain[i] - by : 0;
  z->done = z->done > by ? z->done - by : 0;
}

static void __ftl_code_lengths(const unsigned int* freq, int n, int most, unsigned char* lens) {
  struct { unsigned int f, s; } a[288], t;
  int k = 0, count[33] = {0};
  for (int i = 0; i < n; ++i)
    if (lens[i] = 0, freq[i]) a[k].f = freq[i], a[k++].s = i;
  if (k < 2) {
    if (k) lens[a[0].s] = 1;
    return;
  }
  for (int gap = k / 2; gap; gap = gap == 2 ? 1 : gap * 5 / 11)
    for (int i = gap, j; i < k; ++i) {
      for (t = a[i], j = i; j >= gap && (a[j - gap].f > t.f || (a[j - gap].f == t.f && a[j - gap].s > t.s)); j -= gap)
        a[j] = a[j - gap];
      a[j] = t;
    }
  int root = 0, leaf = 2, next, depth = 0, open = 1, used = 0;
  a[0].f += a[1].f;
  for (next = 1; next < k - 1; ++next) {
    unsigned int sum = 0;
    for (int i = 0; i < 2; ++i)
      if (leaf >= k || (root < next && a[root].f < a[leaf].f)) sum += a[root].f, a[root++].f = next;
      else sum += a[leaf++].f;
    a[next].f = sum;
  }
  a[k - 2].f = 0;
  for (next = k - 3; next >= 0; --next) a[next].f = a[a[next].f].f + 1;
  for (root = k - 2, next = k - 1; open > 0; open = 2 * used, ++depth, used = 0) {
    while (root >= 0 && (int)a[root].f == depth) ++used, --root;
    for (; open > used; --open, --next) ++count[depth > most ? most : depth];
  }
  long total = 0;
  for (int l = 1; l <= most; ++l) total += (long)count[l] << (most - l);
  while (total-- > 1L << most) {
    --count[most];
    for (int l = most - 1; l; --l)
      if (count[l]) {
        --count[l], count[l + 1] += 2;
        break;
      }
  }
  for (int l = 1, i = k; l <= most; ++l)
    for (int c = count[l]; c; --c) lens[a[--i].s] = l;
}
struct __ftl_bit_writer {
  unsigned char* at;
  unsigned long buf;
  int have;
};
static void __ftl_put(struct __ftl_bit_writer* w, unsigned long bits, int n) {
  w->buf |= bits << w->have, w->have += n;
}
static void __ftl_put_out(struct __ftl_bit_writer* w) {
  memcpy(w->at, &w->buf, 8);
  w->at += w->have >> 3, w->buf >>= w->have & 56, w->have &= 7;
}
