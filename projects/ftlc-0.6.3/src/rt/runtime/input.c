// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

char __ftl_ibuf[65536];
__thread char* __ftl_isrc;
__thread long __ftl_ipos;
__thread long __ftl_ilen;
__thread int __ftl_ieof;
__thread long __ftl_idrop;

__thread long __ftl_eof_hits;
__thread struct __ftl_stream* __ftl_ifile;
int __ftl_frefill(void);
#define __FTL_THREADS_ON (__builtin_ftl_threads_used() && __ftl_threaded)
#define __FTL_SIN_IN(l) if (__FTL_THREADS_ON) l = __ftl_sin_take()
#define __FTL_SIN_OUT(l) if (__FTL_THREADS_ON) __ftl_sin_give(l)
#define __FTL_SIN_DO(stmt) { struct __ftl_flock* l_ = 0; __FTL_SIN_IN(l_); stmt; __FTL_SIN_OUT(l_); }
#define __FTL_SIN_RETURN(T, e) { struct __ftl_flock* l_ = 0; __FTL_SIN_IN(l_); T v_ = e; __FTL_SIN_OUT(l_); return v_; }
struct __ftl_flock* __ftl_sin_take(void);
void __ftl_sin_give(struct __ftl_flock* l);
int __ftl_getc(void) {
  if (__ftl_ipos == __ftl_ilen) {
    if (__ftl_ieof) {
      __ftl_eof_hits++;
      return -1;
    }
    if (__ftl_ifile) return __ftl_frefill();
    if (__ftl_olen && __ftl_stdout_is_tty()) __ftl_flush();
    else if (__ftl_osynced) __ftl_flush_synced();
    char last = __ftl_ilen ? __ftl_ibuf[__ftl_ilen - 1] : 0;
    long r;
    do r = __builtin_syscall(__FTL_NR_read, 0, (long)__ftl_ibuf + 1, 65535);
    while (r == -4);
    if (r <= 0) {
      extern int __ftl_std_err;
      if (r < 0) __ftl_std_err |= 1, errno = (int)-r;
      else __ftl_ieof = 1;
      __ftl_eof_hits++;
      return -1;
    }
    __ftl_ibuf[0] = last;
    __ftl_idrop += __ftl_ilen - 1;
    __ftl_ilen = r + 1;
    __ftl_ipos = 1;
  }
  if (__ftl_isrc) return (unsigned char)__ftl_isrc[__ftl_ipos++];
  return (unsigned char)__ftl_ibuf[__ftl_ipos++];
}
int __ftl_peekc(void) {
  int c = __ftl_getc();
  if (c >= 0) __ftl_ipos--;
  return c;
}
int __ftl_isspace(int c) { return c == ' ' || (unsigned)c - '\t' < 5; }
int __ftl_skipws(void) {
  int c = __ftl_peekc();
  while (c >= 0 && __ftl_isspace(c)) {
    __ftl_ipos++;
    c = __ftl_peekc();
  }
  return c;
}
__attribute__((noinline)) static int __ftl_in_refill(long p) {
  __ftl_ipos = p;
  return __ftl_peekc();
}
__attribute__((noinline)) static int __ftl_read_dec(unsigned long* mag, int* neg, int* ovf) {
  const char* b = __ftl_isrc ? __ftl_isrc : __ftl_ibuf;
  long p = __ftl_ipos, e = __ftl_ilen;
  int c;
#define __FTL_RD_CHAR()                                                         \
  (p < e ? (c = (unsigned char)b[p])                                            \
         : (c = __ftl_in_refill(p), b = __ftl_isrc ? __ftl_isrc : __ftl_ibuf, p = __ftl_ipos, e = __ftl_ilen, c))
  while (__FTL_RD_CHAR() >= 0 && __ftl_isspace(c)) p++;
  if (c < 0) {
    __ftl_ipos = p;
    return -1;
  }
  int ng = c == '-';
  if (ng || c == '+') p++, __FTL_RD_CHAR();
  unsigned long v = 0;
  int any = 0, o = 0;
  unsigned d;
  while ((d = (unsigned)(c - '0')) < 10 && v < 1844674407370955161UL) {
    v = v * 10 + d, any = 1, p++;
    __FTL_RD_CHAR();
  }
  while ((d = (unsigned)(c - '0')) < 10) {
    if (v > 1844674407370955161UL || d > 5) o = 1;
    v = v * 10 + d, p++;
    __FTL_RD_CHAR();
  }
#undef __FTL_RD_CHAR
  __ftl_ipos = p;
  if (!any) return 0;
  *mag = o ? ~0UL : v, *neg = ng, *ovf = o;
  return 1;
}
int __ftl_read_i64(long* out) {
  unsigned long m;
  int neg, ovf, r = __ftl_read_dec(&m, &neg, &ovf);
  if (r != 1) return r;
  if (m > 9223372036854775807UL + (unsigned long)neg) errno = 34;
  if (neg) *out = m > 9223372036854775808UL ? (long)9223372036854775808UL : (long)(0UL - m);
  else *out = m > 9223372036854775807UL ? 9223372036854775807L : (long)m;
  return 1;
}
float strtof(const char* s, char** end);
double strtod(const char* s, char** end);
static char* __ftl_lex_float(char* sbuf, int k0, int width) {
  char* buf = sbuf;
  int k = 0, c, hex = 0, word = 0, sk = 0, dot = 0, ex = 0, cap = 128, hd = 0;
  while (k < width && (c = k < k0 ? (unsigned char)buf[k] : __ftl_peekc()) >= 0) {
    if (k + 1 >= cap) {
      char* nb = (char*)malloc((unsigned long)cap * 2);
      if (!nb) break;
      memcpy(nb, buf, (unsigned long)k);
      if (buf != sbuf) free(buf);
      buf = nb;
      cap *= 2;
    }
    int lc = c | 32, pv = k > sk ? buf[k - 1] | 32 : 0, ok;
    if (k == sk && !word && (c == '-' || c == '+') && k == 0) { ok = 1; sk = 1; }
    else if (word) {
      const char* w = (buf[sk] | 32) == 'i' ? "infinity" : "nan";
      ok = lc == w[k - sk];
    } else if (k == sk && (lc == 'i' || lc == 'n')) ok = word = 1;
    else if (k == sk + 1 && lc == 'x' && buf[sk] == '0') ok = hex = 1, hd = 0;
    else if (c >= '0' && c <= '9') ok = 1, hd += !ex;
    else if (c == '.') ok = dot = !dot && !ex;
    else if (hex && !ex && lc >= 'a' && lc <= 'f') ok = 1, hd++;
    else if (c == '-' || c == '+') ok = pv == (hex ? 'p' : 'e');
    else ok = ex = lc == (hex ? 'p' : 'e') && !ex && hd;
    if (!ok) break;
    if (k >= k0) {
      buf[k] = (char)c;
      __ftl_ipos++;
    }
    k++;
  }
  buf[k] = 0;
  if ((hex && !hd) || (ex && (buf[k - 1] < '0' || buf[k - 1] > '9'))) buf[0] = 0;
  if (word && (buf[sk] | 32) == 'i' && k - sk > 3 && k - sk < 8) buf[0] = 0;
  return buf;
}
__attribute__((noinline)) static int __ftl_read_f64_lex(double* out, const char* text, unsigned tn, int fl) {
  char sbuf[128];
  memcpy(sbuf, text, tn);
  char* buf = __ftl_lex_float(sbuf, (int)tn, 0x7fffffff);
  char* end;
  double v = fl ? strtof(buf, &end) : strtod(buf, &end);
  int none = end == buf;
  if (buf != sbuf) free(buf);
  if (none) return 0;
  *out = v;
  return 1;
}
const char* __ftl_dec_parse(const char* p, const char* l, int neg, int fl, double* v);
static int __ftl_read_f64(double* out, int fl) {
  int c = __ftl_skipws();
  if (c < 0) return -1;
  char text[128];
  unsigned tn = 0;
  const char* rb = __ftl_isrc ? __ftl_isrc : __ftl_ibuf;
  long rp = __ftl_ipos, re = __ftl_ilen;
#define __FTL_RF_TAKE()                                         \
  do {                                                          \
    if (tn == sizeof text - 1) goto lex;                        \
    text[tn++] = (char)c;                                       \
    if (++rp < re) {                                            \
      c = (unsigned char)rb[rp];                                \
    } else {                                                    \
      c = __ftl_in_refill(rp);                                    \
      rb = __ftl_isrc ? __ftl_isrc : __ftl_ibuf;                \
      rp = __ftl_ipos, re = __ftl_ilen;                         \
    }                                                           \
  } while (0)
  int neg = c == '-';
  if (neg || c == '+') __FTL_RF_TAKE();
  unsigned sk = tn;
  if ((unsigned)(c - '0') > 9 && ((c | 32) == 'i' || (c | 32) == 'n')) goto lex;
  int any = 0;
  while ((unsigned)(c - '0') < 10) { any = 1; __FTL_RF_TAKE(); }
  if ((c | 32) == 'x' && tn == sk + 1 && text[sk] == '0') goto lex;
  if (c == '.') {
    __FTL_RF_TAKE();
    while ((unsigned)(c - '0') < 10) { any = 1; __FTL_RF_TAKE(); }
  }
  if (any && (c | 32) == 'e') {
    __FTL_RF_TAKE();
    if (c == '-' || c == '+') __FTL_RF_TAKE();
    if ((unsigned)(c - '0') > 9) any = 0;
    while ((unsigned)(c - '0') < 10) __FTL_RF_TAKE();
  }
  __ftl_ipos = rp;
  if (!any) return 0;
#undef __FTL_RF_TAKE
  __ftl_dec_parse(text + sk, text + tn, neg, fl, out);
  return 1;
lex:
  __ftl_ipos = rp;
  return __ftl_read_f64_lex(out, text, tn, fl);
}

__thread int __ftl_scan_n;
__thread int __ftl_scan_stop;
long __ftl_scan_begin(void) {
  struct __ftl_flock* l = 0;
  __ftl_scan_n = 0;
  __ftl_scan_stop = 0;
  __FTL_SIN_IN(l);
  return (long)l;
}
int __ftl_scan_end(long l) {
  __FTL_SIN_OUT((struct __ftl_flock*)l);
  return __ftl_scan_n;
}
void __ftl_scan_result(int r) {
  if (r == 1) __ftl_scan_n++;
  else {
    __ftl_scan_stop = 1;
    if (r < 0 && __ftl_scan_n == 0) __ftl_scan_n = -1;
  }
}
void __ftl_scan_i32(int* p) {
  if (__ftl_scan_stop) return;
  long v;
  int r = __ftl_read_i64(&v);
  if (r == 1) *p = (int)v;
  __ftl_scan_result(r);
}
void __ftl_scan_i64(long* p) {
  if (__ftl_scan_stop) return;
  long v;
  int r = __ftl_read_i64(&v);
  if (r == 1) *p = v;
  __ftl_scan_result(r);
}
void __ftl_scan_f64(double* p) {
  if (__ftl_scan_stop) return;
  double v;
  int r = __ftl_read_f64(&v, 0);
  if (r == 1) *p = v;
  __ftl_scan_result(r);
}
#ifdef __FTL_X87_LONG_DOUBLE
struct __ftl_ld __ftl_x87_strtold(const char* s, char** end);
int __ftl_x87_scan_text(const char* buf, void* dst) {
  char* end;
  struct __ftl_ld lv = __ftl_x87_strtold(buf, &end);
  if (end == buf) return 0;
  if (dst) *(struct __ftl_ld*)dst = lv;
  return 1;
}
void __ftl_scan_ld(struct __ftl_ld* p) {
  if (__ftl_scan_stop) return;
  if (__ftl_skipws() < 0) { __ftl_scan_result(-1); return; }
  char sbuf[128];
  char* buf = __ftl_lex_float(sbuf, 0, 0x7fffffff);
  int r = __ftl_x87_scan_text(buf, p);
  if (buf != sbuf) free(buf);
  __ftl_scan_result(r);
}
#endif
void __ftl_scan_char(char* p) {
  if (__ftl_scan_stop) return;
  int c = __ftl_getc();
  if (c >= 0) *p = (char)c;
  __ftl_scan_result(c < 0 ? -1 : 1);
}
void __ftl_scan_word(char* p) {
  if (__ftl_scan_stop) return;
  int c = __ftl_skipws(), n = 0;
  for (; c >= 0 && !__ftl_isspace(c); c = __ftl_peekc()) p[n++] = (char)c, __ftl_ipos++;
  if (n) p[n] = 0;
  __ftl_scan_result(n ? 1 : -1);
}
void __ftl_scan_ws(void) { if (!__ftl_scan_stop) __ftl_skipws(); }
void __ftl_scan_lit(int ch) {
  if (__ftl_scan_stop) return;
  int c = __ftl_peekc();
  if (c == ch) __ftl_ipos++;
  else if (c < 0) __ftl_scan_result(-1);
  else __ftl_scan_stop = 1;
}

struct __ftl_fsave { char* src; struct __ftl_stream* file; long pos, len, hits; int eof; struct __ftl_flock* lock; };
//@cuda
struct __ftl_flock { _Alignas(64) int owner; int depth, waiters; };
//@else
struct __ftl_flock { int owner, depth, waiters; };
//@end-cuda
extern struct __ftl_flock __ftl_flocks[__FTL_STREAMS + 1];
extern __thread int __ftl_tid;
__attribute__((always_inline)) static struct __ftl_flock* __ftl_flock_take(FILE* fp) {
  struct __ftl_flock* l = &__ftl_flocks[(unsigned long)fp <= __FTL_STREAMS ? (unsigned long)fp : 0];
  int me = __ftl_tid ? __ftl_tid : __ftl_gettid();
  if (__FTL_LOAD4(&l->owner) == me) return 0;
  if (__FTL_CAS4(&l->owner, 0, me) != 0) flockfile(fp);
  l->depth = 1;
  return l;
}
__attribute__((always_inline)) static void __ftl_flock_drop(struct __ftl_flock* l) {
  if (!l) return;
  l->depth = 0;
  __FTL_XCHG4(&l->owner, 0);
  if (__FTL_LOAD4(&l->waiters)) __ftl_futex_wake(&l->owner, 0x7fffffff);
}
long __ftl_sin_pos;
long __ftl_sin_len;
long __ftl_sin_seq;
int __ftl_sin_eof;
__thread long __ftl_sin_gen;
struct __ftl_flock* __ftl_sin_take(void) {
  struct __ftl_flock* l = __ftl_flock_take((FILE*)1);
  if (__ftl_sin_gen != __ftl_sin_seq) {
    __ftl_ipos = __ftl_sin_pos, __ftl_ilen = __ftl_sin_len, __ftl_ieof = __ftl_sin_eof;
    __ftl_sin_gen = ++__ftl_sin_seq;
  }
  return l;
}
void __ftl_sin_give(struct __ftl_flock* l) {
  __ftl_sin_pos = __ftl_ipos, __ftl_sin_len = __ftl_ilen, __ftl_sin_eof = __ftl_ieof;
  __ftl_flock_drop(l);
}
void __ftl_sin_share(void) {
  __ftl_sin_pos = __ftl_ipos, __ftl_sin_len = __ftl_ilen, __ftl_sin_eof = __ftl_ieof;
  __ftl_sin_gen = __ftl_sin_seq = 1;
}
#define __FTL_UNGET_ROOM 64
struct __ftl_stream* __ftl_rf(FILE* fp) {
  long fd = (long)fp - 1;
  if (fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used) {
    if (__ftl_files[fd].wn) {
      int e = errno;
      __ftl_wflush(fd, &__ftl_files[fd]);
      errno = e;
    }
    return &__ftl_files[fd];
  }
  return 0;
}
void __ftl_fbuf_alloc(long fd, struct __ftl_stream* r) {
  unsigned long st[18];
  long cap = 65536;
  if (r->bufsz) cap = r->bufsz;
  else if (__builtin_syscall(__FTL_NR_fstat, fd, (long)st) == 0 && (((unsigned*)st)[__FTL_STAT_MODE_WORD] & 0170000) == 0100000 && (long)st[6] + 1 < cap)
    cap = (long)st[6] + 1 < 4096 ? 4096 : (long)st[6] + 1;
  r->base = (char*)malloc((unsigned long)(__FTL_UNGET_ROOM + cap + 1));
  r->data = r->base + __FTL_UNGET_ROOM;
  r->cap = cap;
  r->len = 0;
  r->boff = r->pos;
}
void __ftl_fbuf_free(struct __ftl_stream* r) {
  free(r->base);
  r->base = r->data = 0;
  r->len = r->cap = r->bufsz = 0;
  r->ungot = 0;
}
int __ftl_frefill(void) {
  struct __ftl_stream* r = __ftl_ifile;
  long fd = r - __ftl_files, at = r->boff + __ftl_ilen;
  __builtin_syscall(__FTL_NR_lseek, fd, at, 0);
  long n;
  do n = __builtin_syscall(__FTL_NR_read, fd, (long)(r->base + __FTL_UNGET_ROOM), r->cap);
  while (n == -4);
  if (n <= 0) {
    if (n < 0) r->err = 1, errno = (int)-n;
    else __ftl_ieof = 1, __ftl_eof_hits++;
    return -1;
  }
  r->data = r->base + __FTL_UNGET_ROOM;
  r->data[n] = 0;
  r->boff = at;
  r->len = n;
  r->ungot = 0;
  __ftl_isrc = r->data;
  __ftl_idrop += __ftl_ilen;
  __ftl_ilen = n;
  __ftl_ipos = 1;
  return (unsigned char)r->data[0];
}
void __ftl_fsync_input(long fd) {
  if (fd < 3 || fd >= __FTL_STREAMS || !__ftl_files[fd].used || !__ftl_files[fd].len) return;
  struct __ftl_stream* r = &__ftl_files[fd];
  if (__builtin_syscall(__FTL_NR_lseek, fd, r->pos, 0) >= 0) r->len = 0;
}
void __ftl_fpush(FILE* fp, struct __ftl_stream* r, struct __ftl_fsave* s) {
  if (__builtin_ftl_threads_used() && __ftl_threaded) s->lock = __ftl_flock_take(fp);
  if (!r->base) __ftl_fbuf_alloc((long)fp - 1, r);
  if (r->pos < r->boff || r->pos > r->boff + r->len) {
    r->data = r->base + __FTL_UNGET_ROOM;
    r->len = 0;
    r->boff = r->pos;
    r->ungot = 0;
  }
  s->src = __ftl_isrc;
  s->file = __ftl_ifile;
  s->pos = __ftl_ipos;
  s->len = __ftl_ilen;
  s->eof = __ftl_ieof;
  s->hits = __ftl_eof_hits;
  __ftl_isrc = r->data;
  __ftl_ifile = r;
  __ftl_ipos = r->pos - r->boff;
  __ftl_ilen = r->len;
  __ftl_ieof = r->eof;
}
void __ftl_fpop(struct __ftl_stream* r, struct __ftl_fsave* s) {
  r->pos = r->boff + __ftl_ipos;
  if (__ftl_eof_hits != s->hits) r->eof = 1;
  __ftl_isrc = s->src;
  __ftl_ifile = s->file;
  __ftl_ipos = s->pos;
  __ftl_ilen = s->len;
  __ftl_ieof = s->eof;
  __ftl_eof_hits = s->hits;
  if (__builtin_ftl_threads_used() && __ftl_threaded) __ftl_flock_drop(s->lock);
}
char* __ftl_stdin_fgets(char* buf, int n);
int __ftl_vscan(const char* f, char* ap);
char* fgets(char* buf, int n, FILE* fp) {
  struct __ftl_stream* r = __ftl_rf(fp);
  if (!r) __FTL_SIN_RETURN(char*, __ftl_stdin_fgets(buf, n))
  struct __ftl_fsave s;
  __ftl_fpush(fp, r, &s);
  char* res = __ftl_stdin_fgets(buf, n);
  __ftl_fpop(r, &s);
  return res;
}
long __ftl_in_avail(const char** p) {
  if (__ftl_ipos == __ftl_ilen) {
    if (__ftl_getc() < 0) return 0;
    __ftl_ipos--;
  }
  *p = (__ftl_isrc ? __ftl_isrc : __ftl_ibuf) + __ftl_ipos;
  return __ftl_ilen - __ftl_ipos;
}
char* __ftl_stdin_fgets(char* buf, int n) {
  if (n <= 1) {
    if (n == 1) buf[0] = 0;
    return n == 1 ? buf : 0;
  }
  long i = 0;
  while (i < n - 1) {
    const char* p;
    long k = __ftl_in_avail(&p);
    if (!k) break;
    if (k > n - 1 - i) k = n - 1 - i;
    const char* nl = (const char*)memchr(p, '\n', (unsigned long)k);
    if (nl) k = nl - p + 1;
    memcpy(buf + i, p, (unsigned long)k);
    i += k;
    __ftl_ipos += k;
    if (nl) break;
  }
  if (i == 0) return 0;
  buf[i] = 0;
  return buf;
}
int getc_unlocked(FILE* fp) {
  unsigned long fd = (unsigned long)fp - 1;
  if (fd - 3 < 253) {
    struct __ftl_stream* b = &__ftl_files[fd];
    unsigned long i = (unsigned long)(b->pos - b->boff);
    if (i < (unsigned long)b->len && b->used && !b->wn) {
      b->pos++;
      return (unsigned char)b->data[i];
    }
  }
  if (__FTL_THREADS_ON && (long)fp == 1) {
    struct __ftl_flock* l = __ftl_sin_take();
    int c = __ftl_ipos < __ftl_ilen ? (unsigned char)__ftl_ibuf[__ftl_ipos++] : __ftl_getc();
    __ftl_sin_give(l);
    return c;
  }
  struct __ftl_stream* r = __ftl_rf(fp);
  if (!r) return __ftl_getc();
  struct __ftl_fsave s;
  __ftl_fpush(fp, r, &s);
  int c = __ftl_getc();
  __ftl_fpop(r, &s);
  return c;
}
unsigned long __ftl_stdin_fread(void* p, unsigned long sz, unsigned long n, FILE* fp) {
  char* d = (char*)p;
  unsigned long total = sz * n, k = 0;
  while (k < total) {
    if (__ftl_ipos == __ftl_ilen) {
      struct __ftl_stream* r = __ftl_ifile;
      if (r && !__ftl_ieof && total - k >= (unsigned long)r->cap) {
        long fd = r - __ftl_files, at = r->boff + __ftl_ilen, got;
        __builtin_syscall(__FTL_NR_lseek, fd, at, 0);
        do got = __builtin_syscall(__FTL_NR_read, fd, (long)(d + k), (long)(total - k));
        while (got == -4);
        if (got <= 0) {
          if (got < 0) r->err = 1, errno = (int)-got;
          else __ftl_ieof = 1, __ftl_eof_hits++;
          break;
        }
        r->data = r->base + __FTL_UNGET_ROOM;
        r->boff = at + got;
        r->len = 0;
        r->ungot = 0;
        __ftl_isrc = r->data;
        __ftl_idrop += __ftl_ilen;
        __ftl_ilen = __ftl_ipos = 0;
        k += (unsigned long)got;
        continue;
      }
      int c = __ftl_getc();
      if (c < 0) break;
      d[k++] = (char)c;
      continue;
    }
    unsigned long m = (unsigned long)(__ftl_ilen - __ftl_ipos);
    if (m > total - k) m = total - k;
    memcpy(d + k, (__ftl_isrc ? __ftl_isrc : __ftl_ibuf) + __ftl_ipos, m);
    __ftl_ipos += (long)m;
    k += m;
  }
  return sz ? k / sz : 0;
}
int getc(FILE* fp) { return fgetc(fp); }
int fgetc(FILE* fp) {
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    if ((long)fp == 1) return getc_unlocked(fp);
    struct __ftl_flock* l = __ftl_flock_take(fp);
    int c = getc_unlocked(fp);
    __ftl_flock_drop(l);
    return c;
  }
  return getc_unlocked(fp);
}
int ungetc(int c, FILE* fp) {
  if (c == -1) return -1;
  c = (unsigned char)c;
  struct __ftl_stream* r = __ftl_rf(fp);
  if (r) {
    r->eof = 0;
    if (!r->base) __ftl_fbuf_alloc((long)fp - 1, r);
    long i = r->pos - r->boff;
    if (i > 0 && i <= r->len) {
      if (r->data[i - 1] != (char)c) {
        r->data[i - 1] = (char)c;
        r->ungot = 1;
      }
      r->pos--;
      return c;
    }
    if (i != 0) {
      r->data = r->base + __FTL_UNGET_ROOM;
      r->len = 0;
      r->boff = r->pos;
    }
    if (r->data == r->base) return -1;
    *--r->data = (char)c;
    r->len++;
    r->boff--;
    r->pos--;
    r->ungot = 1;
    return c;
  }
  struct __ftl_flock* l = 0;
  __FTL_SIN_IN(l);
  if (__ftl_ipos > 0) __ftl_ibuf[--__ftl_ipos] = (char)c;
  else if (__ftl_ilen < (long)sizeof __ftl_ibuf) {
    memmove(__ftl_ibuf + 1, __ftl_ibuf, (unsigned long)__ftl_ilen);
    __ftl_ibuf[0] = (char)c;
    __ftl_ilen++;
  } else c = -1;
  if (c >= 0) __ftl_ieof = 0;
  __FTL_SIN_OUT(l);
  return c;
}
static struct __ftl_stream* __ftl_rf_noflush(FILE* fp) {
  long fd = (long)fp - 1;
  return fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used ? &__ftl_files[fd] : 0;
}
int feof(FILE* fp) {
  struct __ftl_stream* r = __ftl_rf_noflush(fp);
  if (r || (long)fp != 1) return r && r->eof;
  __FTL_SIN_RETURN(int, __ftl_ieof && __ftl_ipos >= __ftl_ilen)
}
int feof_unlocked(FILE* fp) { return feof(fp); }
extern int __ftl_std_err;
int ferror(FILE* fp) {
  struct __ftl_stream* r = __ftl_rf_noflush(fp);
  long fd = (long)fp - 1;
  return r ? r->err : fd >= 0 && fd < 3 ? __ftl_std_err >> fd & 1 : 0;
}
int ferror_unlocked(FILE* fp) { return ferror(fp); }
void clearerr(FILE* fp) {
  struct __ftl_stream* r = __ftl_rf_noflush(fp);
  long fd = (long)fp - 1;
  if (fd >= 0 && fd < 3) __ftl_std_err &= ~(1 << fd);
  if (r) r->eof = r->err = 0;
  else if ((long)fp == 1) __FTL_SIN_DO(if (__ftl_ipos >= __ftl_ilen) __ftl_ieof = 0)
}
void clearerr_unlocked(FILE* fp) { clearerr(fp); }
#define __FTL_POP(r, s) if (r) __ftl_fpop(r, s); else __FTL_SIN_OUT((s)->lock)
long getdelim(char** line, unsigned long* cap, int delim, FILE* fp) {
  struct __ftl_stream* r = __ftl_rf(fp);
  int locked = 0;
  if (__FTL_THREADS_ON) locked = 1;
  if (r && r->base && *line && !locked) {
    unsigned long i = (unsigned long)(r->pos - r->boff);
    if (i < (unsigned long)r->len) {
      const char* p = r->data + i;
      const char* d = (const char*)memchr(p, delim, (unsigned long)r->len - i);
      if (d && (unsigned long)(d - p + 2) <= *cap) {
        long k = d - p + 1;
        memcpy(*line, p, (unsigned long)k);
        (*line)[k] = 0;
        r->pos += k;
        return k;
      }
    }
  }
  struct __ftl_fsave s;
  if (r) __ftl_fpush(fp, r, &s);
  else __FTL_SIN_IN(s.lock);
  long n = 0, fresh = !*line || *cap < 2;
  if (fresh) {
    char* b = (char*)realloc(*line, 128);
    if (!b) {
      __FTL_POP(r, &s);
      errno = 12;
      return -1;
    }
    *line = b;
    *cap = 128;
  }
  for (;;) {
    const char* p;
    long k = __ftl_in_avail(&p);
    if (!k) break;
    const char* d = (const char*)memchr(p, delim, (unsigned long)k);
    if (d) k = d - p + 1;
    if ((unsigned long)(n + k + 1) > *cap) {
      unsigned long nc = *cap;
      while ((unsigned long)(n + k + 1) > nc) nc *= 2;
      char* b = (char*)realloc(*line, nc);
      if (!b) {
        (*line)[n] = 0;
        __FTL_POP(r, &s);
        errno = 12;
        return -1;
      }
      *line = b;
      *cap = nc;
    }
    memcpy(*line + n, p, (unsigned long)k);
    n += k;
    __ftl_ipos += k;
    if (d) break;
  }
  if (n || fresh) (*line)[n] = 0;
  __FTL_POP(r, &s);
  return n == 0 ? -1 : n;
}
long getline(char** line, unsigned long* cap, FILE* fp) { return getdelim(line, cap, '\n', fp); }
int __ftl_x87_scan_text(const char* buf, void* dst);
static inline int __ftl_digit36(int c) {
  return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'z' ? c - 'a' + 10 : c >= 'A' && c <= 'Z' ? c - 'A' + 10 : 99;
}
int __ftl_hexval(int c) {
  return c >= '0' && c <= '9' ? c - '0' : (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10 : -1;
}
static int __ftl_vscan_rare(const char* f, char* ap, int n, long start);
int __ftl_mbtext;
__thread int __ftl_scanw;
__thread long __ftl_scan_extra;
int __ftl_inwc(unsigned* u, int from);
int __ftl_scan_text(const char** fp, int wide, int width, int alloc, char* p);
unsigned __ftl_udec(const char** p);
static int __ftl_vscan_at(const char* f, char* ap, long start) {
  int n = 0;
  for (; *f; f++) {
    if (__ftl_isspace(*f)) { __ftl_skipws(); continue; }
    if (__builtin_ftl_written(__ftl_mbtext) && __ftl_scanw && (unsigned char)*f >= 0x80) {
      unsigned u, want = __ftl_udec(&f);
      int k = __ftl_inwc(&u, __ftl_scanw);
      if (k <= 0) return n ? n : -1;
      if (u != want) return n;
      __ftl_ipos += k, __ftl_scan_extra += k - 1, f--;
      continue;
    }
    if (*f != '%' || f[1] == '%') {
      int c = *f == '%' ? (f++, __ftl_skipws()) : __ftl_peekc();
      if (c < 0) return n ? n : -1;
      if (c != (unsigned char)*f) return n;
      __ftl_ipos++;
      continue;
    }
    f++;
    int skip = 0;
    for (; *f == '*' || *f == '\'' || *f == 'I'; f++) skip |= *f == '*';
    int width = 0;
    while (*f >= '0' && *f <= '9') width = width * 10 + (*f++ - '0');
    int alloc = 0;
    if (*f == 'm') { alloc = 1; f++; }
    int len = 0;
    int bigL = 0;
    for (;; f++) {
      if (*f == 'h') len = len == 1 ? 2 : 1;
      else if (*f == 'l') len = len == 3 ? 4 : 3;
      else if (*f == 'L' || *f == 'z' || *f == 'j' || *f == 't' || *f == 'q') len = 4, bigL = *f == 'L';
      else break;
    }
    char cv = *f;
    if (cv == '$' || cv == 'w') return __ftl_vscan_rare(f, ap, n, start);
    if (cv == 'n') {
      if (!skip) {
        char* p = *(char**)ap; ap += 8;
        long v = __ftl_ipos + __ftl_idrop - start;
        if (__builtin_ftl_written(__ftl_mbtext) && __ftl_scanw) v -= __ftl_scan_extra;
        if (len == 2) *(char*)p = (char)v; else if (len == 1) *(short*)p = (short)v; else if (len >= 3) *(long*)p = v; else *(int*)p = (int)v;
      }
      continue;
    }
    if (cv == 'p' || cv == 'S' || cv == 'C') { cv = cv == 'p' ? 'x' : cv + 32; len = 3; }
#if __SIZEOF_POINTER__ == 4
    if (*f == 'p') len = 0;
#endif
    if (cv != 'c' && cv != '[') {
      int c = __ftl_skipws();
      if (c < 0) return n ? n : -1;
    }
    if (width <= 0) width = cv == 'c' ? 1 : 0x7fffffff;
    if (__builtin_ftl_written(__ftl_mbtext) && __ftl_mbtext && (len == 3 || __ftl_scanw)
        && (cv == 'c' || cv == 's' || cv == '[')) {
      int got = __ftl_scan_text(&f, len == 3, width, alloc, skip ? 0 : *(char**)ap);
      if (got <= 0) return n || !got ? n : -1;
      if (!skip) ap += 8, n++;
      continue;
    }
    if ((cv == 'd' || cv == 'u') && width == 0x7fffffff) {
      unsigned long m;
      int ng, o;
      if (__ftl_read_dec(&m, &ng, &o) != 1) return n;
      unsigned long v = cv == 'u' ? (o ? ~0UL : ng ? 0UL - m : m)
                        : ng ? (m > 1UL << 63 ? 1UL << 63 : 0UL - m) : (m > (1UL << 63) - 1 ? (1UL << 63) - 1 : m);
      if (cv == 'u' ? o : m > (1UL << 63) - 1 + (unsigned long)ng) errno = 34;
      if (!skip) {
        char* p = *(char**)ap; ap += 8;
        if (len == 2) *(char*)p = (char)v; else if (len == 1) *(short*)p = (short)v; else if (len >= 3) *(long*)p = (long)v; else *(int*)p = (int)v;
        n++;
      }
    } else if (cv == 'd' || cv == 'i' || cv == 'u' || cv == 'o' || cv == 'x' || cv == 'X' || cv == 'b') {
      int base = cv == 'o' ? 8 : (cv == 'x' || cv == 'X') ? 16 : cv == 'i' ? 0 : cv == 'b' ? 2 : 10;
      int neg = 0, w = 0, c = __ftl_peekc(), digits = 0, ovf = 0, pfx = 0;
      if (*f == 'p' && c == '(' && width >= 5) {
        for (const char* q = "(nil)"; *q; q++, __ftl_ipos++)
          if (__ftl_peekc() != *q) return n;
        digits = 1, width = 0;
      }
      if ((c == '-' || c == '+') && w < width) { neg = c == '-'; __ftl_ipos++; w++; c = __ftl_peekc(); }
      if ((base == 0 || base == 16 || base == 2) && c == '0' && w < width) {
        __ftl_ipos++;
        w++;
        digits = 1;
        int c2 = __ftl_peekc();
        if ((c2 == 'x' || c2 == 'X') && w < width && base != 2) { __ftl_ipos++; w++; base = 16; pfx = 1; }
        else if ((c2 == 'b' || c2 == 'B') && w < width && base != 16) { __ftl_ipos++; w++; base = 2; pfx = 1; }
        else if (base == 0) base = 8;
        c = __ftl_peekc();
      }
      if (base == 0) base = 10;
      unsigned long v = 0;
      while (w < width) {
        int d = __ftl_digit36(c);
        if (d >= base) break;
        if (v >> 58 && v > (~0UL - (unsigned long)d) / (unsigned long)base) ovf = 1;
        v = v * (unsigned long)base + (unsigned long)d;
        digits++;
        w++;
        __ftl_ipos++;
        c = __ftl_peekc();
      }
      if (!digits || (pfx && digits == 1)) return n;
      if (cv == 'd' || cv == 'i') {
        if (ovf || v > (neg ? 1UL << 63 : (1UL << 63) - 1)) v = neg ? 1UL << 63 : (1UL << 63) - 1, neg = 0, errno = 34;
      } else if (ovf) {
        v = ~0UL, neg = 0, errno = 34;
      }
      if (neg) v = 0UL - v;
      if (!skip) {
        char* p = *(char**)ap; ap += 8;
        if (len == 2) *(char*)p = (char)v; else if (len == 1) *(short*)p = (short)v; else if (len >= 3) *(long*)p = (long)v; else *(int*)p = (int)v;
        n++;
      }
    } else if (cv == 'f' || cv == 'e' || cv == 'g' || cv == 'E' || cv == 'G' || cv == 'a' || cv == 'F' || cv == 'A') {
      int x87 = 0;
      if (__builtin_ftl_x87_ld_used() && bigL) x87 = 1;
      if (width == 0x7fffffff && !x87) {
        double v;
        if (__ftl_read_f64(&v, len < 3) != 1) return n;
        if (!skip) {
          char* p = *(char**)ap; ap += 8;
          if (len >= 3) *(double*)p = v; else *(float*)p = (float)v;
          n++;
        }
        continue;
      }
      char sbuf[128];
      char* buf = __ftl_lex_float(sbuf, 0, width);
      char* end;
      if (__builtin_ftl_x87_ld_used() && bigL) {
        int got = __ftl_x87_scan_text(buf, skip ? 0 : *(void**)ap);
        if (buf != sbuf) free(buf);
        if (!got) return n;
        if (!skip) { ap += 8; n++; }
        continue;
      }
      double v = 0;
      float fv = 0;
      if (len >= 3) v = strtod(buf, &end);
      else fv = strtof(buf, &end);
      int none = end == buf;
      if (buf != sbuf) free(buf);
      if (none) return n;
      if (!skip) {
        char* p = *(char**)ap; ap += 8;
        if (len >= 3) *(double*)p = v; else *(float*)p = fv;
        n++;
      }
    } else if (cv == 'c') {
      char* p = skip ? 0 : *(char**)ap;
      if (!skip) ap += 8;
      if (p && alloc) { char* q = (char*)malloc((unsigned long)width << (len == 3) * 2); *(char**)p = q; p = q; }
      int k = 0;
      while (k < width) {
        int c = __ftl_peekc();
        if (c < 0) {
          if (!k) return n ? n : -1;
          break;
        }
        if (len == 3 && c >= 0x80) return errno = 84, n;
        if (p && len == 3) ((int*)p)[k] = c;
        else if (p) p[k] = (char)c;
        k++;
        __ftl_ipos++;
      }
      if (p) n++;
    } else if (cv == 's' || cv == '[') {
      unsigned char in[256];
      memset(in, 0, sizeof in);
      int neg = cv == 's' || f[1] == '^';
      if (cv == 's') {
        memset(in + '\t', 1, 5);
        in[' '] = 1;
      } else {
        f += 1 + neg;
        const char* set = f;
        if (*f == ']') f++;
        while (*f && *f != ']') f++;
        if (!*f) return n;
        for (const char* q = set; q < f; q++) {
          unsigned char a = (unsigned char)*q;
          if (q[1] == '-' && q + 2 < f && a <= (unsigned char)q[2]) {
            for (int ch = a; ch <= (unsigned char)q[2]; ch++) in[ch] = 1;
            q++;
          } else {
            in[a] = 1;
          }
        }
      }
      char* p = skip ? 0 : *(char**)ap;
      if (!skip) ap += 8;
      char** ap_out = 0;
      int cap = 0, wide = len == 3;
      if (p && alloc) { ap_out = (char**)p; cap = 64; p = (char*)malloc((unsigned long)cap << wide * 2); }
      int k = 0, c = __ftl_peekc();
      while (k < width && c >= 0) {
        if (in[c] == neg) break;
        if (!wide && !ap_out) {
          const char* src = (__ftl_isrc ? __ftl_isrc : __ftl_ibuf) + __ftl_ipos;
          long avail = __ftl_ilen - __ftl_ipos;
          int limit = avail < width - k ? (int)avail : width - k, m = 1;
          while (m < limit && src[m] && in[(unsigned char)src[m]] != neg) m++;
          if (p) memcpy(p + k, src, m);
          __ftl_ipos += m;
          k += m;
          if (k < width) c = __ftl_peekc();
          continue;
        }
        if (wide && c >= 0x80) { if (ap_out) free(p); return errno = 84, n; }
        if (ap_out && k + 1 >= cap) p = (char*)realloc(p, (unsigned long)(cap *= 2) << wide * 2);
        if (p && wide) ((int*)p)[k] = c;
        else if (p) p[k] = (char)c;
        __ftl_ipos++;
        if (++k < width) c = __ftl_peekc();
      }
      if (!k) { if (ap_out) free(p); return n || c >= 0 ? n : -1; }
      if (p && wide) { ((int*)p)[k] = 0; n++; }
      else if (p) { p[k] = 0; n++; }
      if (ap_out) *ap_out = p;
    } else {
      return n;
    }
  }
  return n;
}
static int __ftl_vscan_rare(const char* f, char* ap, int n, long start) {
  while (*--f != '%') {}
  unsigned long size = strlen(f) + 1;
  char* g = (char*)malloc(size);
  char* slots = (char*)malloc(size * 8);
  char* o = g;
  int k = 0, seq = 0;
  while (*f) {
    if (*f != '%' || f[1] == '%') {
      if (*f == '%') *o++ = *f++;
      *o++ = *f++;
      continue;
    }
    *o++ = *f++;
    const char* d = f;
    int at = 0;
    while (*d >= '0' && *d <= '9') at = at * 10 + (*d++ - '0');
    if (*d == '$' && at > 0) f = d + 1; else at = 0;
    int skip = *f == '*';
    while (*f == '*' || *f == 'm' || *f == '\'' || *f == 'I' || (*f >= '0' && *f <= '9')) *o++ = *f++;
    while (*f == 'h' || *f == 'l' || *f == 'L' || *f == 'z' || *f == 'j' || *f == 't' || *f == 'q' || *f == 'w') {
      if (*f != 'w') { *o++ = *f++; continue; }
      int fast = f[1] == 'f', bits = 0;
      f += 1 + fast;
      while (*f >= '0' && *f <= '9') bits = bits * 10 + (*f++ - '0');
      const char* len = bits == 8 ? "hh" : bits == 64 || (fast && bits > 8) ? "l" : bits == 16 ? "h" : "";
      while (*len) *o++ = *len++;
    }
    if (!*f) break;
    if (*f == '[') {
      *o++ = *f++;
      if (*f == '^') *o++ = *f++;
      if (*f == ']') *o++ = *f++;
      while (*f && *f != ']') *o++ = *f++;
      if (!*f) break;
    }
    *o++ = *f++;
    if (!skip) __builtin_memcpy(slots + 8 * k++, ap + 8 * (at ? at - 1 : seq++), 8);
  }
  *o = 0;
  int r = __ftl_vscan_at(g, slots, start);
  free(g);
  free(slots);
  return r < 0 ? (n ? n : r) : n + r;
}
int __ftl_vscan(const char* f, char* ap) { return __ftl_vscan_at(f, ap, __ftl_ipos + __ftl_idrop); }
static int __ftl_sscan_one(const char* s, const char* f, char* ap) {
  int len = 0;
  for (f++; *f == 'l' || *f == 'h' || *f == 'z' || *f == 'j' || *f == 't' || *f == 'q'; f++)
    len = *f == 'h' ? (len == 1 ? 2 : 1) : *f == 'l' && len == 3 ? 4 : *f == 'l' ? 3 : 4;
  char cv = *f;
  if (!(cv == 'd' || cv == 'u' || cv == 'x' || cv == 'X' || cv == 'f' || cv == 'e' || cv == 'g') || f[1]) return -2;
  while (__ftl_isspace((unsigned char)*s)) s++;
  if (!*s) return -1;
  const char* p = s + (*s == '-' || *s == '+');
  int base = cv == 'x' || cv == 'X' ? 16 : 10, real = base == 10 && cv != 'd' && cv != 'u';
  if (real) {
    const char* q = p;
    while (*q >= '0' && *q <= '9') q++;
    if (*q == '.') for (q++; *q >= '0' && *q <= '9'; q++) {}
    if (q == p + (*p == '.') || (*q | 32) == 'e' || (*q | 32) == 'x' || *q == '.') return -2;
    double v;
    __ftl_dec_parse(p, q, *s == '-', len < 3, &v);
    if (len >= 3) **(double**)ap = v;
    else **(float**)ap = (float)v;
    return 1;
  }
  if (base == 16 && *p == '0' && (p[1] | 32) == 'x') return -2;
  unsigned long v = 0;
  const char* q = p;
  if (base == 10)
    for (unsigned d; (d = (unsigned char)*q - (unsigned)'0') < 10; q++) {
      if (v >> 59) return -2;
      v = v * 10 + d;
    }
  else
    for (int d; (d = __ftl_digit36((unsigned char)*q)) < base; q++) {
      if (v >> 59) return -2;
      v = v * (unsigned long)base + (unsigned long)d;
    }
  if (q == p) return 0;
  if (*s == '-') v = 0UL - v;
  void* o = *(void**)ap;
  if (len == 2) *(char*)o = (char)v; else if (len == 1) *(short*)o = (short)v; else if (len >= 3) *(long*)o = (long)v; else *(int*)o = (int)v;
  return 1;
}
int vsscanf(const char* s, const char* f, va_list ap) {
  if (f[0] == '%') {
    int r = __ftl_sscan_one(s, f, (char*)ap);
    if (r != -2) return r;
  }
  char* src = __ftl_isrc;
  long pos = __ftl_ipos, len = __ftl_ilen;
  int eof = __ftl_ieof;
  long hits = __ftl_eof_hits;
  __ftl_isrc = (char*)s;
  __ftl_ipos = 0;
  __ftl_ilen = strlen(s);
  __ftl_ieof = 1;
  int r = __ftl_vscan(f, ap);
  __ftl_eof_hits = hits;
  __ftl_isrc = src;
  __ftl_ipos = pos;
  __ftl_ilen = len;
  __ftl_ieof = eof;
  return r;
}
int sscanf(const char* s, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vsscanf(s, f, ap);
}
int vscanf(const char* f, va_list ap) {
  __FTL_SIN_RETURN(int, __ftl_vscan(f, ap))
}
int __ftl_scanf(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vscanf(f, ap);
}
int vfscanf(FILE* fp, const char* f, va_list ap) {
  struct __ftl_stream* r = __ftl_rf(fp);
  if (!r) return vscanf(f, ap);
  struct __ftl_fsave s;
  __ftl_fpush(fp, r, &s);
  int res = __ftl_vscan(f, ap);
  __ftl_fpop(r, &s);
  return res;
}
int fscanf(FILE* fp, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vfscanf(fp, f, ap);
}
int getchar(void) {
  if (__FTL_THREADS_ON) return getc_unlocked((FILE*)1);
  return __ftl_getc();
}
int getchar_unlocked(void) { return getchar(); }
int putchar(int c) {
  __ftl_put_char(c);
  return (unsigned char)c;
}
void __ftl_out_begin(void);
void __ftl_out_end(void);
int puts(const char* s) {
  unsigned long n = strlen(s);
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    if (__builtin_ftl_written(__ftl_cap) && __ftl_cap) {
      __ftl_put_str(s, (long)n);
      __ftl_put_char('\n');
    } else {
      __FTL_OSB(0);
      __ftl_out_begin();
      __ftl_put_buf(s, (long)n);
      __ftl_put_buf("\n", 1);
      __ftl_out_end();
    }
  } else {
    __ftl_put_str(s, (long)n);
    __ftl_put_char('\n');
  }
  return n < 0x7fffffffUL ? (int)n + 1 : 0x7fffffff;
}

__thread char* __ftl_pending_free;
void __ftl_free_later(char* p) {
  char* q = __ftl_pending_free;
  __ftl_pending_free = p;
  if (q) free(q);
}
