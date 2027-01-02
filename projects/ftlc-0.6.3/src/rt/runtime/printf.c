// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

FILE* stdin = (FILE*)1;
FILE* stdout = (FILE*)2;
FILE* stderr = (FILE*)3;
void __ftl_x87_put_fmt(const char* ap, int width, int flags, int prec, int c);
char* strerror(int e);
static __thread int __ftl_fmt_direct;
static __thread long __ftl_fmt_base;
char* __ftl_msg_put(char* p, const char* s, unsigned long v, int num);
__attribute__((noinline)) static void __ftl_put_unknown_spec(int flags, int width, int prec, int c) {
  char t[40], *w = t;
  *w++ = '%';
  if (flags & 256) *w++ = '#';
  if (flags & 1 << 20) *w++ = '\'';
  if (flags & 12) *w++ = flags & 4 ? '+' : ' ';
  if (flags & 1) *w++ = '-';
  else if (flags & 2) *w++ = '0';
  if (width) w = __ftl_msg_put(w, "", (unsigned long)width, 1);
  if (prec >= 0) w = __ftl_msg_put(w, ".", (unsigned long)prec, 1);
  *w++ = (char)c;
  __ftl_put_str(t, w - t);
}
__thread void* __ftl_fmtw;
#define __FTL_FMTW(...) ((long (*)(const char*, int, int, int, int, int))__ftl_fmtw)(__VA_ARGS__)
static int __ftl_fmt_count(long n) {
  if (n <= 0x7fffffff && !__ftl_fmt_fail) return (int)n;
  errno = __ftl_fmt_fail ? __ftl_fmt_fail : 75;
  __ftl_fmt_fail = 0;
  return -1;
}
__attribute__((noinline)) static int __ftl_width_past_int(const char* p) {
  long w = 0;
  for (; *p >= '0' && *p <= '9' && w <= 0x7fffffff; p++) w = w * 10 + (*p - '0');
  return w > 0x7fffffff;
}
static char* __ftl_pos_arg(const char* p, char* base, const char** f) {
  long n = 0;
  for (; **f >= '0' && **f <= '9'; ++*f) n = n <= 0x7fffffff ? n * 10 + (**f - '0') : n;
  if (n < 1 || n > 4096) {
    __ftl_fmt_fail = n > 0x7fffffff ? 75 : 22;
    return 0;
  }
  long off = 8L * (n - 1);
  unsigned long seen[64] = {0};
  while (__builtin_ftl_x87_ld_used() && (p = strchr(p, '%'))) {
    long k = 0;
    for (p++; *p >= '0' && *p <= '9'; p++) k = k < n ? k * 10 + (*p - '0') : k;
    if (*p != '$') { p += *p == '%'; continue; }
    for (p++; *p && strchr("-+ #'.*$0123456789", *p); p++) {}
    if (*p == 'L' && p[1] && strchr("aAeEfFgG", p[1]) && k < n && !(seen[k >> 6] >> (k & 63) & 1))
      seen[k >> 6] |= 1UL << (k & 63), off += 8;
  }
  return base + off;
}
void __ftl_vformat_out(const char* f, char* ap) {
  __ftl_fmt_fail = 0;
  const char* f0 = f;
  char *base = ap, *seq = 0;
  while (*f) {
    if (seq) ap = seq, seq = 0;
    if (*f != '%') {
      const char* q = strchrnul(f, '%');
      __ftl_put_str(f, q - f);
      f = q;
      continue;
    }
    f++;
    if (*f == '%') { __ftl_put_char('%'); f++; continue; }
    if (*f >= '1' && *f <= '9') {
      const char* q = f;
      while (*q >= '0' && *q <= '9') q++;
      if (*q == '$') {
        seq = ap, ap = __ftl_pos_arg(f0, base, &f), f++;
        if (!ap) break;
      }
    }
    if (__builtin_ftl_written(__ftl_fmtw) && __ftl_fmtw) goto spec;
    {
      const char* q = f;
      int l = 0;
      if (*q == 'z' || *q == 'l') l = 1, q += q[0] == 'l' && q[1] == 'l' ? 2 : 1;
      char c = *q;
      if (c == 'd' || c == 'i' || c == 'u') {
        long v = *(long*)ap;
        ap += 8;
        if (!l) v = c == 'u' ? (long)(unsigned)v : (long)(int)v;
        __ftl_put_fmt_int(v, 0, c == 'u' ? 16 : 0, -1);
        f = q + 1;
        continue;
      }
      if (c == 's' && !l) {
        const char* v = *(const char**)ap;
        ap += 8;
        if (!v) v = "(null)";
        __ftl_put_str(v, strlen(v));
        f = q + 1;
        continue;
      }
    }
  spec:;
    int flags = 0;
    {
      const char* q = f;
      while (*q == '-' || *q == '0' || *q == '+' || *q == ' ' || *q == '#' || *q == '\'' || *q == '.' || (*q >= '0' && *q <= '9')) q++;
      if (*q == '%') { __ftl_put_char('%'); f = q + 1; continue; }
    }
    for (;; f++) {
      if (*f == '-') flags |= 1;
      else if (*f == '0') flags |= 2;
      else if (*f == '+') flags |= 4;
      else if (*f == ' ') flags |= 8;
      else if (*f == '#') flags |= 256;
      else if (*f == '\'' || *f == 'I') flags |= 1 << 20;
      else break;
    }
    int width = 0;
    if (*f == '*') {
      f++;
      if (seq) {
        const char* w = __ftl_pos_arg(f0, base, &f);
        if (*f == '$') f++;
        if (!w) break;
        width = *(int*)w;
      } else {
        width = *(int*)ap; ap += 8;
      }
      if (width < 0) {
        if (width == -2147483647 - 1) { __ftl_fmt_fail = 75; break; }
        flags |= 1;
        width = -width;
      }
    } else {
      const char* w0 = f;
      while (*f >= '0' && *f <= '9') width = width * 10 + (*f++ - '0');
      if (f - w0 > 9 && __ftl_width_past_int(w0)) { __ftl_fmt_fail = 75; break; }
    }
    int prec = -1;
    if (*f == '.') {
      f++;
      prec = 0;
      if (*f == '*' && seq) {
        f++;
        const char* w = __ftl_pos_arg(f0, base, &f);
        if (*f == '$') f++;
        if (!w) break;
        prec = *(int*)w;
        if (prec < 0) prec = -1;
      } else if (*f == '*') { prec = *(int*)ap; ap += 8; f++; if (prec < 0) prec = -1; }
      else {
        const char* p0 = f;
        while (*f >= '0' && *f <= '9') prec = prec * 10 + (*f++ - '0');
        if (f - p0 > 9 && __ftl_width_past_int(p0)) { __ftl_fmt_fail = 75; break; }
      }
    }
    int len = 0;
    int bigL = 0;
    if (*f == 'h') len = f[1] == 'h' ? (f++, 2) : 1, f++;
    else if (*f == 'l') len = 3, f += f[1] == 'l' ? 2 : 1;
    else if (*f == 'z' || *f == 'Z' || *f == 'j' || *f == 't' || *f == 'L' || *f == 'q') len = 3, bigL = *f++ == 'L';
    else if (*f == 'w') {
      const char* q = f + 1;
      int fast = *q == 'f';
      q += fast;
      int bits = 0;
      while (*q >= '0' && *q <= '9') bits = bits * 10 + (*q++ - '0');
      len = bits == 8 ? 2 : bits == 64 || (fast && bits > 8) ? 3 : bits == 16 ? 1 : 0;
      f = q;
    }
    char c = *f++;
    if (!c) break;
    if (c == 'C' || c == 'S') c += 32, len = 3;
    if (__builtin_ftl_written(__ftl_fmtw) && __ftl_fmtw && (c == 's' || c == 'c')) {
      __FTL_FMTW(ap, c, len == 3, width, flags, prec);
      ap += 8;
      if (__ftl_fmt_fail) break;
      continue;
    }
    if (c == 'd' || c == 'i') {
      long v = *(long*)ap; ap += 8;
      if (len == 0) v = (int)v; else if (len == 1) v = (short)v; else if (len == 2) v = (signed char)v;
      __ftl_put_fmt_int(v, width, flags, prec);
    } else if (c == 'u' || c == 'x' || c == 'X' || c == 'o' || c == 'b' || c == 'B') {
      unsigned long v = *(unsigned long*)ap; ap += 8;
      if (len == 0) v = (unsigned int)v; else if (len == 1) v = (unsigned short)v; else if (len == 2) v = (unsigned char)v;
      int fl = (flags & ~12) | 16 | (c == 'x' ? 32 : c == 'X' ? 32 | 64 : c == 'o' ? 128 : c == 'b' ? 2048 : c == 'B' ? 2048 | 64 : 0);
      __ftl_put_fmt_int((long)v, width, fl, prec);
    } else if (len == 3 && (c == 's' || (c == 'c' && *(unsigned*)ap >= 0x80))) {
      int one[2] = {*(int*)ap, 0};
      __ftl_put_fmt_wstr(c == 'c' ? one : *(const int**)ap, width, flags, c == 'c' ? -1 : prec);
      ap += 8;
      if (__ftl_fmt_fail) break;
    } else if (c == 'c') {
      int v = *(int*)ap; ap += 8;
      __ftl_put_fmt_char(v, width, flags);
    } else if (c == 's') {
      const char* v = *(const char**)ap; ap += 8;
      __ftl_put_fmt_str(v, width, flags, prec);
    } else if (c == 'm') {
      __ftl_put_fmt_str(strerror(errno), width, flags, prec);
    } else if (c == 'p') {
      long v = *(long*)ap; ap += 8;
      if (!v) __ftl_put_fmt_str("(nil)", width, flags, -1);
      else __ftl_put_fmt_int(v, width, flags | 16 | 32 | 256, prec);
    } else if (__builtin_ftl_x87_ld_used() && bigL
               && (c == 'f' || c == 'F' || c == 'e' || c == 'E' || c == 'g' || c == 'G' || c == 'a' || c == 'A')) {
      __ftl_x87_put_fmt(ap, width, flags, prec, c);
      ap += 16;
    } else if (c == 'f' || c == 'F' || c == 'e' || c == 'E' || c == 'g' || c == 'G') {
      double v = *(double*)ap; ap += 8;
      int fl = flags | ((c >= 'A' && c <= 'Z') ? 64 : 0);
      __ftl_put_fmt_f64(v, width, fl, prec, c | 32);
    } else if (c == 'a' || c == 'A') {
      double v = *(double*)ap; ap += 8;
      __ftl_put_fmt_hexf(v, width, flags, prec, c == 'A');
    } else if (c == 'n') {
      void* np = *(void**)ap;
      ap += 8;
      if (np && (__ftl_cap || __ftl_fmt_direct)) {
        long k = !__ftl_cap ? __ftl_oflushed + __ftl_olen - __ftl_fmt_base
               : __ftl_cap == __ftl_sink_cap ? __ftl_sink_n : (long)__ftl_slen(__ftl_cap);
        if (__builtin_ftl_written(__ftl_fmtw) && __ftl_fmtw) k = __FTL_FMTW(ap, c, 0, 0, 0, 0);
        if (len == 2) *(signed char*)np = (signed char)k;
        else if (len == 1) *(short*)np = (short)k;
        else if (len == 3) *(long*)np = k;
        else *(int*)np = (int)k;
      }
    } else {
      __ftl_put_unknown_spec(flags, width, prec, c);
    }
  }
}
void __ftl_str_free(struct __ftl_string* s);
struct __ftl_string __ftl_vformat_str(const char* f, char* ap) {
  struct __ftl_string t;
  __ftl_sinit(&t);
  struct __ftl_string* saved = __ftl_cap;
  __ftl_cap = &t;
  __ftl_vformat_out(f, ap);
  __ftl_cap = saved;
  return t;
}
int vprintf(const char* f, va_list ap) {
  if (!__ftl_cap && !__ftl_threaded && !__ftl_fmt_direct) {
    __FTL_OSB(0);
    long base = __ftl_oflushed + __ftl_olen;
    __ftl_fmt_base = base;
    __ftl_fmt_direct = 1;
    __ftl_vformat_out(f, ap);
    __ftl_fmt_direct = 0;
    if (__ftl_fmt_fail == 84) __ftl_olen = base > __ftl_oflushed ? base - __ftl_oflushed : 0;
    long n = __ftl_oflushed + __ftl_olen - base;
    return n < 0 ? -1 : __ftl_fmt_count(n);
  }
  struct __ftl_string t = __ftl_vformat_str(f, ap);
  long n = __ftl_slen(&t);
  __ftl_put_str(__ftl_sdata(&t), n);
  __ftl_str_free(&t);
  return __ftl_fmt_count(n);
}
int __ftl_printf(const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vprintf(f, ap);
}
struct __ftl_sink_save {
  struct __ftl_string t;
  struct __ftl_string *cap, *sink;
  char* p;
  unsigned long room;
  long n;
  unsigned long size;
};
__attribute__((noinline)) void __ftl_sink_open(void* save, char* buf, unsigned long n) {
  struct __ftl_sink_save* s = save;
  __ftl_fmt_fail = 0;
  __ftl_sinit(&s->t);
  s->cap = __ftl_cap, s->sink = __ftl_sink_cap, s->p = __ftl_sink_p, s->room = __ftl_sink_room, s->n = __ftl_sink_n;
  s->size = n;
  __ftl_cap = __ftl_sink_cap = &s->t;
  __ftl_sink_p = buf;
  __ftl_sink_room = n ? n - 1 : 0;
  __ftl_sink_n = 0;
}
__attribute__((noinline)) int __ftl_sink_close(void* save) {
  struct __ftl_sink_save* s = save;
  if (s->size) *__ftl_sink_p = 0;
  long len = __ftl_sink_n;
  __ftl_cap = s->cap, __ftl_sink_cap = s->sink, __ftl_sink_p = s->p, __ftl_sink_room = s->room, __ftl_sink_n = s->n;
  return __ftl_fmt_count(len);
}
__attribute__((noinline)) void __ftl_sink_open_n(void* save, char* buf, long n) {
  __ftl_sink_open(save, buf, 0);
  __ftl_sink_room = n < 0 ? 0 : (unsigned long)n;
}
__attribute__((noinline)) long __ftl_sink_end(void* save) {
  long len = __ftl_sink_n;
  __ftl_sink_close(save);
  return len;
}
int vsnprintf(char* buf, unsigned long n, const char* f, va_list ap) {
  struct __ftl_sink_save s;
  __ftl_sink_open(&s, buf, n);
  __ftl_vformat_out(f, ap);
  return __ftl_sink_close(&s);
}
int vsprintf(char* buf, const char* f, va_list ap) { return vsnprintf(buf, 0x7fffffffUL, f, ap); }
int snprintf(char* buf, unsigned long n, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vsnprintf(buf, n, f, ap);
}
int sprintf(char* buf, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  if (f[0] == '%' && f[1] == 's' && !f[2]) {
    const char* s = va_arg(ap, const char*);
    va_end(ap);
    if (!s) s = "(null)";
    unsigned long n = strlen(s);
    memcpy(buf, s, n + 1);
    return (int)n;
  }
  return vsnprintf(buf, 0x7fffffffUL, f, ap);
}
#define __FTL_WBUF_SIZE 16384
#if defined(__ftl_windows__) || defined(__wasm__)
#define __FTL_STREAMS 256
#else
#define __FTL_STREAMS 1024
#endif
struct __ftl_stream {
//@cuda
  _Alignas(128) int wmu;
//@else
  int wmu;
//@end-cuda
  int orient;
  char *data, *base;
  long len, pos, boff, cap, bufsz;
  int eof, used, readable, append, ungot, err, noseek;
  int kown;
  int wmode;
  int twin;
  long wn;
  char* wbuf;
};
struct __ftl_stream __ftl_files[__FTL_STREAMS];
static void __ftl_wseek(long fd, struct __ftl_stream* rf) {
  if (rf->append || rf->kown == 1) return;
  __builtin_syscall(__FTL_NR_lseek, fd, rf->pos, 0);
  if (rf->kown) rf->kown = 1;
}
int __ftl_wflush(long fd, struct __ftl_stream* rf) {
  int locked = __builtin_ftl_threads_used() && __ftl_threaded;
  if (locked) __ftl_mutex_lock(&rf->wmu);
  long n = rf->wn, off = n;
  rf->wn = 0;
  if (n) {
    __ftl_wseek(fd, rf);
    off = __ftl_write_fd(fd, rf->wbuf, n);
    rf->pos = rf->append ? __builtin_syscall(__FTL_NR_lseek, fd, 0, 1) : rf->pos + off;
  }
  if (off != n) rf->err = 1;
  if (locked) __ftl_mutex_unlock(&rf->wmu);
  return off == n ? 0 : -1;
}
int __ftl_fflush_all(void) {
  int r = 0;
  for (long fd = 3; fd < __FTL_STREAMS; fd++)
    if (__ftl_files[fd].used && __ftl_files[fd].wn) r |= __ftl_wflush(fd, &__ftl_files[fd]);
  return r;
}
__attribute__((noinline)) int __ftl_fbuf_write_locked(long fd, struct __ftl_stream* rf, const char* p, long n) {
  __ftl_mutex_lock(&rf->wmu);
  if (!rf->wbuf) {
    rf->wbuf = (char*)malloc(__FTL_WBUF_SIZE);
    if (!rf->wbuf) {
      __ftl_mutex_unlock(&rf->wmu);
      return 0;
    }
    __ftl_fflush_hook = __ftl_fflush_all;
  }
  while (rf->wn + n > __FTL_WBUF_SIZE) {
    __ftl_mutex_unlock(&rf->wmu);
    if (__ftl_wflush(fd, rf)) return 0;
    __ftl_mutex_lock(&rf->wmu);
  }
  memcpy(rf->wbuf + rf->wn, p, (unsigned long)n);
  rf->wn += n;
  rf->len = 0;
  __ftl_mutex_unlock(&rf->wmu);
  return 1;
}
static int __ftl_fbuf_write_line(long fd, struct __ftl_stream* rf, const char* p, long n) {
  long k = n;
  while (k > 0 && p[k - 1] != '\n') k--;
  if (!__ftl_fbuf_write_locked(fd, rf, p, k)) return 0;
  if (k && __ftl_wflush(fd, rf)) return -1;
  if (k < n) __ftl_fbuf_write_locked(fd, rf, p + k, n - k);
  return 1;
}
int __ftl_fbuf_write(long fd, const char* p, long n) {
  if (fd < 3 || fd >= __FTL_STREAMS || n >= __FTL_WBUF_SIZE) return 0;
  struct __ftl_stream* rf = &__ftl_files[fd];
  if (!rf->used) return 0;
  if (!(rf->wmode & ~16)) {
    unsigned st[36];
    unsigned type = __builtin_syscall(__FTL_NR_fstat, fd, (long)st) == 0 ? st[__FTL_STAT_MODE_WORD] & 0170000 : 0;
    int w = type == 0100000 || type == 0010000 || type == 0140000 ? 1 : 2;
    if (type == 0020000) w = __FTL_TTY_CHECK(fd, st) ? 1 : 1 | 16;
    if ((__builtin_syscall(__FTL_NR_fcntl, fd, 3L) & 3) == 0) w = 2;
    rf->wmode |= w;
  }
  if ((rf->wmode & ~16) != 1) return 0;
  if (rf->wmode & 16) return __ftl_fbuf_write_line(fd, rf, p, n);
  if (__builtin_ftl_threads_used() && __ftl_threaded) return __ftl_fbuf_write_locked(fd, rf, p, n);
  if (!rf->wbuf) {
    rf->wbuf = (char*)malloc(__FTL_WBUF_SIZE);
    if (!rf->wbuf) return 0;
    __ftl_fflush_hook = __ftl_fflush_all;
  }
  if (rf->wn + n > __FTL_WBUF_SIZE && __ftl_wflush(fd, rf)) return 0;
  memcpy(rf->wbuf + rf->wn, p, (unsigned long)n);
  rf->wn += n;
  rf->len = 0;
  return 1;
}
struct __ftl_stream* __ftl_rf(FILE* fp);
long __ftl_sysret(long r);
extern int __ftl_std_err;
long __ftl_fd_write(FILE* fp, const char* p, long n) {
  long fd = (long)fp - 1;
  if (fd == 1) {
    if (__ftl_cap || __ftl_threaded) return __ftl_put_str(p, n), n;
    long base = __ftl_oflushed + __ftl_olen;
    __ftl_put_str(p, n);
    long w = __ftl_oflushed + __ftl_olen - base;
    if (w >= n) return n;
    __ftl_std_err |= 2;
    return w > 0 ? w : 0;
  }
  int t = __ftl_fbuf_write(fd, p, n);
  if (t) return t > 0 ? n : 0;
  __ftl_before_stderr();
  struct __ftl_stream* rf = __ftl_rf(fp);
  if (rf) {
    if (rf->wmode & 4) return 0;
    if (!rf->orient) rf->orient = -1;
    if (__ftl_threaded) __ftl_mutex_lock(&rf->wmu);
    __ftl_wseek(fd, rf);
    long off = 0;
    while (off < n) {
      long r = __ftl_sysret(__builtin_syscall(__FTL_NR_write, fd, (long)(p + off), n - off));
      if (r <= 0) break;
      off += r;
    }
    rf->pos = rf->append ? __builtin_syscall(__FTL_NR_lseek, fd, 0, 1) : rf->pos + off;
    rf->len = 0;
    if (off < n) rf->err = 1;
    if (__ftl_threaded) __ftl_mutex_unlock(&rf->wmu);
    return off;
  }
  long off = 0;
  while (off < n) {
    long r = __ftl_sysret(__builtin_syscall(__FTL_NR_write, fd, (long)(p + off), n - off));
    if (r <= 0) break;
    off += r;
  }
  if (off < n && fd == 2) __ftl_std_err |= 4;
  return off;
}
int fputc(int c, FILE* fp);
int __ftl_fd_write_nl(FILE* fp, const char* s, long n) {
  if (!__ftl_threaded) return __ftl_fd_write(fp, s, n) == n && fputc('\n', fp) >= 0;
  char b[256], *p = n < 256 ? b : (char*)malloc((unsigned long)n + 1);
  if (!p) return 0;
  memcpy(p, s, (unsigned long)n);
  p[n] = '\n';
  long w = __ftl_fd_write(fp, p, n + 1);
  if (p != b) free(p);
  return w == n + 1;
}
int vsnprintf(char* buf, unsigned long n, const char* f, va_list ap);
struct __ftl_fprint_save {
  struct __ftl_string t;
  struct __ftl_string* cap;
};
__attribute__((noinline)) void __ftl_fprint_open(void* save) {
  struct __ftl_fprint_save* s = save;
  __ftl_fmt_fail = 0;
  __ftl_sinit(&s->t);
  s->cap = __ftl_cap;
  __ftl_cap = &s->t;
}
__attribute__((noinline)) int __ftl_fprint_close(void* save, FILE* fp) {
  struct __ftl_fprint_save* s = save;
  __ftl_cap = s->cap;
  long n = __ftl_slen(&s->t);
  int r = __ftl_fmt_count(n);
  long w = r < 0 ? n : __ftl_fd_write(fp, __ftl_sdata(&s->t), n);
  __ftl_str_free(&s->t);
  return w < n ? -1 : r;
}
__attribute__((noinline)) int __ftl_vfprintf(FILE* fp, const char* f, va_list ap) {
  long fd = (long)fp - 1;
  if (fd >= 3 && fd < __FTL_STREAMS && !__ftl_threaded) {
    struct __ftl_stream* rf = &__ftl_files[fd];
    if (rf->used && rf->wbuf && rf->wmode == 1) {
      long room = __FTL_WBUF_SIZE - rf->wn;
      int n = vsnprintf(rf->wbuf + rf->wn, (unsigned long)room, f, ap);
      if (n >= 0 && n < room) {
        rf->wn += n;
        rf->len = 0;
        return n;
      }
    }
  }
  long save[4];
  __ftl_fprint_open(save);
  __ftl_vformat_out(f, ap);
  return __ftl_fprint_close(save, fp);
}
int vfprintf(FILE* fp, const char* f, va_list ap) { return __ftl_vfprintf(fp, f, ap); }
int vasprintf(char** out, const char* f, va_list ap) {
  struct __ftl_string t = __ftl_vformat_str(f, ap);
  long n = __ftl_slen(&t);
  char* r = __ftl_fmt_count(n) < 0 ? 0 : (char*)malloc(n + 1);
  if (!r) {
    __ftl_str_free(&t);
    return -1;
  }
  memcpy(r, __ftl_sdata(&t), n);
  r[n] = 0;
  __ftl_str_free(&t);
  *out = r;
  return (int)n;
}
int asprintf(char** out, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vasprintf(out, f, ap);
}
long __ftl_write_fd(long fd, const char* p, long n);
int vdprintf(int fd, const char* f, va_list ap) {
  struct __ftl_string t = __ftl_vformat_str(f, ap);
  if (fd == 1 || fd == 2) __ftl_before_stderr();
  long n = __ftl_slen(&t);
  int r = __ftl_fmt_count(n);
  long w = r < 0 ? 0 : __ftl_write_fd(fd, __ftl_sdata(&t), n);
  __ftl_str_free(&t);
  return w == n ? r : -1;
}
int dprintf(int fd, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vdprintf(fd, f, ap);
}
__attribute__((noinline)) int __ftl_fprint_s(FILE* fp, const char* s, int nl) {
  if (!s) s = "(null)";
  long n = (long)strlen(s);
  if (nl && __builtin_ftl_threads_used() && __ftl_threaded) return __ftl_fd_write_nl(fp, s, n) ? (int)n + 1 : -1;
  if (__ftl_fd_write(fp, s, n) < n) return -1;
  if (nl && fputc('\n', fp) < 0) return -1;
  return (int)n + nl;
}
int fprintf(FILE* fp, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  if (f[0] == '%' && f[1] == 's' && (!f[2] || (f[2] == '\n' && !f[3]))) {
    const char* s = va_arg(ap, const char*);
    va_end(ap);
    return __ftl_fprint_s(fp, s, f[2] != 0);
  }
  return __ftl_vfprintf(fp, f, ap);
}
int fputs(const char* s, FILE* fp) {
  long n = (long)strlen(s);
  return __ftl_fd_write(fp, s, n) == n ? 1 : -1;
}
int fputc(int c, FILE* fp) {
  long fd = (long)fp - 1;
  if (fd >= 3 && fd < __FTL_STREAMS) {
    struct __ftl_stream* rf = &__ftl_files[fd];
    if (rf->wbuf && rf->wn < __FTL_WBUF_SIZE && rf->wmode == 1 && rf->used && !__ftl_threaded) {
      rf->wbuf[rf->wn++] = (char)c;
      rf->len = 0;
      return (unsigned char)c;
    }
  }
  char b[1];
  b[0] = (char)c;
  return __ftl_fd_write(fp, b, 1) == 1 ? (unsigned char)c : -1;
}
int putc(int c, FILE* fp) { return fputc(c, fp); }
int (*__ftl_mstream_hook)(long fd, int closing);
void __ftl_fsync_input(long fd);
int fflush(FILE* fp) {
  long fd = (long)fp - 1;
  int r = 0;
  if (fp) __ftl_fsync_input(fd);
  if (fp && fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used && __ftl_files[fd].wn) r = __ftl_wflush(fd, &__ftl_files[fd]);
  int e = errno;
  if (!fp && __ftl_fflush_hook && __ftl_fflush_hook()) r = -1;
  int err = __ftl_std_err & 2;
  __ftl_std_err &= ~2;
  if (!fp || fd == 1) __ftl_flush();
  else __ftl_before_stderr();
  if (fp && fd != 1) errno = e;
  if ((__ftl_std_err & 2) && (!fp || fd == 1)) r = -1;
  __ftl_std_err |= err;
  if (__ftl_mstream_hook) __ftl_mstream_hook(fp ? fd : -1, 0);
  return r ? -1 : 0;
}
unsigned long fwrite(const void* p, unsigned long sz, unsigned long n, FILE* fp) {
  if (!sz || !n) return 0;
  return (unsigned long)__ftl_fd_write(fp, (const char*)p, (long)(sz * n)) / sz;
}
int fflush_unlocked(FILE* fp) { return fflush(fp); }
unsigned long fwrite_unlocked(const void* p, unsigned long sz, unsigned long n, FILE* fp) { return fwrite(p, sz, n, fp); }
int fputs_unlocked(const char* s, FILE* fp) { return fputs(s, fp); }
int fputc_unlocked(int c, FILE* fp) { return fputc(c, fp); }
int putc_unlocked(int c, FILE* fp) { return fputc(c, fp); }
int putchar_unlocked(int c) { return fputc(c, (FILE*)2); }
int __fwriting(FILE* fp) {
  long fd = (long)fp - 1;
  return fd == 1 || fd == 2 || (fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used && (__ftl_files[fd].wn || !__ftl_files[fd].readable));
}
unsigned long __fpending(FILE* fp) {
  long fd = (long)fp - 1;
  if (fd == 1) return (unsigned long)__ftl_olen;
  return fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used ? (unsigned long)__ftl_files[fd].wn : 0;
}
__thread char __ftl_strerror_buf[32];
void __ftl_before_stderr(void);
void __ftl_err_puts(const char* s);
char* strerror(int e) {
  static const char* const msg[134] = {
    "Success", "Operation not permitted", "No such file or directory", "No such process", "Interrupted system call",
    "Input/output error", "No such device or address", "Argument list too long", "Exec format error",
    "Bad file descriptor", "No child processes", "Resource temporarily unavailable", "Cannot allocate memory",
    "Permission denied", "Bad address", "Block device required", "Device or resource busy", "File exists",
    "Invalid cross-device link", "No such device", "Not a directory", "Is a directory", "Invalid argument",
    "Too many open files in system", "Too many open files", "Inappropriate ioctl for device", "Text file busy",
    "File too large", "No space left on device", "Illegal seek", "Read-only file system", "Too many links",
    "Broken pipe", "Numerical argument out of domain", "Numerical result out of range", "Resource deadlock avoided",
    "File name too long", "No locks available", "Function not implemented", "Directory not empty",
    "Too many levels of symbolic links", 0, "No message of desired type", "Identifier removed",
    "Channel number out of range", "Level 2 not synchronized", "Level 3 halted", "Level 3 reset",
    "Link number out of range", "Protocol driver not attached", "No CSI structure available", "Level 2 halted",
    "Invalid exchange", "Invalid request descriptor", "Exchange full", "No anode", "Invalid request code",
    "Invalid slot", 0, "Bad font file format", "Device not a stream", "No data available", "Timer expired",
    "Out of streams resources", "Machine is not on the network", "Package not installed", "Object is remote",
    "Link has been severed", "Advertise error", "Srmount error", "Communication error on send", "Protocol error",
    "Multihop attempted", "RFS specific error", "Bad message", "Value too large for defined data type",
    "Name not unique on network", "File descriptor in bad state", "Remote address changed",
    "Can not access a needed shared library", "Accessing a corrupted shared library",
    ".lib section in a.out corrupted", "Attempting to link in too many shared libraries",
    "Cannot exec a shared library directly", "Invalid or incomplete multibyte or wide character",
    "Interrupted system call should be restarted", "Streams pipe error", "Too many users",
    "Socket operation on non-socket", "Destination address required", "Message too long",
    "Protocol wrong type for socket", "Protocol not available", "Protocol not supported", "Socket type not supported",
    "Operation not supported", "Protocol family not supported", "Address family not supported by protocol",
    "Address already in use", "Cannot assign requested address", "Network is down", "Network is unreachable",
    "Network dropped connection on reset", "Software caused connection abort", "Connection reset by peer",
    "No buffer space available", "Transport endpoint is already connected", "Transport endpoint is not connected",
    "Cannot send after transport endpoint shutdown", "Too many references: cannot splice", "Connection timed out",
    "Connection refused", "Host is down", "No route to host", "Operation already in progress",
    "Operation now in progress", "Stale file handle", "Structure needs cleaning", "Not a XENIX named type file",
    "No XENIX semaphores available", "Is a named type file", "Remote I/O error", "Disk quota exceeded",
    "No medium found", "Wrong medium type", "Operation canceled", "Required key not available", "Key has expired",
    "Key has been revoked", "Key was rejected by service", "Owner died", "State not recoverable",
    "Operation not possible due to RF-kill", "Memory page has hardware error",
  };
  if (e >= 0 && e < 134 && msg[e]) return (char*)msg[e];
  __ftl_msg_put(__ftl_strerror_buf, "Unknown error ", (unsigned long)(long)e, 2);
  return __ftl_strerror_buf;
}
void perror(const char* s) {
  const char* m = strerror(errno);
  __ftl_before_stderr();
  if (s && *s) {
    __ftl_err_puts(s);
    __ftl_err_puts(": ");
  }
  __ftl_err_puts(m);
  __ftl_err_puts("\n");
}

void __ftl_fmt_end(void) { __ftl_cap_end(); }
static void __ftl_fmt_fill(int fill, long count) {
  if (fill < 0x80) {
    __ftl_pad(fill, count);
    return;
  }
  char u[4];
  int len = fill < 0x800 ? 2 : fill < 0x10000 ? 3 : 4;
  for (int k = len - 1; k > 0; k--, fill >>= 6) u[k] = (char)(0x80 | (fill & 0x3f));
  u[0] = (char)((0xf00 >> len) | fill);
  for (long i = 0; i < count; i++) __ftl_put_str(u, len);
}
void __ftl_fmt_pad(const char* p, long n, int fill, int align, int width, int defRight) {
  long pad = width > n ? width - n : 0;
  if (!align) align = defRight ? '>' : '<';
  long left = align == '>' ? pad : align == '^' ? pad / 2 : 0;
  __ftl_fmt_fill(fill, left);
  __ftl_put_str(p, n);
  __ftl_fmt_fill(fill, pad - left);
}
void __ftl_fmt_capture_begin(struct __ftl_string* t) {
  __ftl_sinit(t);
  __ftl_cap_begin(t);
}
static void __ftl_fmt_zpad(struct __ftl_string* t, int zero, int fill, int align, int width, int num) {
  const char* p = __ftl_sdata(t);
  long n = __ftl_slen(t);
  if (zero && !align && width > n) {
    long pre = n && (p[0] == '-' || p[0] == '+' || p[0] == ' ');
    if (n > pre + 1 && p[pre] == '0' && ((p[pre + 1] | 32) == 'x' || (p[pre + 1] | 32) == 'b')) pre += 2;
    __ftl_put_str(p, pre);
    __ftl_pad('0', width - n);
    __ftl_put_str(p + pre, n - pre);
  } else __ftl_fmt_pad(p, n, fill, align, width, num);
  __ftl_str_free(t);
}
void __ftl_fmt_int(long v, int uns, int fill, int align, int sign, int alt, int zero, int width, int type) {
  if ((type == 0 || type == 'd') && !sign && width <= 0) {
    char b[24];
    int i = __ftl_fmt_u64(b, uns || v >= 0 ? (unsigned long)v : 0UL - (unsigned long)v);
    if (!uns && v < 0) b[--i] = '-';
    __ftl_put_str(b + i, 24 - i);
    return;
  }
  struct __ftl_string t;
  if (width > 0) __ftl_fmt_capture_begin(&t);
  if (type == 'c') {
    __ftl_put_char((int)v);
  } else {
    int fl = (sign == '+' ? 4 : sign == ' ' ? 8 : 0) | (alt ? 256 : 0);
    fl |= type == 'x' ? 32 : type == 'X' ? 32 | 64 : type == 'o' ? 128 : type == 'b' || type == 'B' ? 2048 : 0;
    if (uns) fl |= 16;
    else if (fl & (32 | 128 | 2048)) {
      if (v < 0) { __ftl_put_char('-'); v = (long)(0UL - (unsigned long)v); fl &= ~(4 | 8); }
      fl |= 16;
    }
    if (alt && (fl & (32 | 2048))) {
      if (fl & 4) __ftl_put_char('+');
      else if (fl & 8) __ftl_put_char(' ');
      char prefix[2] = {'0', (char)type};
      __ftl_put_str(prefix, 2);
      fl &= ~(4 | 8 | 256);
    }
    __ftl_put_fmt_int(v, 0, fl, -1);
  }
  if (width <= 0) return;
  __ftl_fmt_end();
  __ftl_fmt_zpad(&t, zero && type != 'c', fill, align, width, type != 'c');
}
int __ftl_shortest_ld(const void* lv, int fmt, char* p);
void __ftl_put_fmt_ld(struct __ftl_ld v, int width, int flags, int prec, int mode);
void __ftl_put_fmt_lda(struct __ftl_ld v, int width, int flags, int prec, int upper);
static void __ftl_fmt_real(double v, int isf, const struct __ftl_ld* ld, int fill, int align, int sign, int alt, int zero,
                           int width, int prec, int type) {
  struct __ftl_string t;
  int fl = (sign == '+' ? 4 : sign == ' ' ? 8 : 0) | (alt ? 256 : 0), finite = v - v == 0, mode = type | 32;
  if (__builtin_ftl_x87_ld_used() && ld) finite = (ld->se & 0x7fff) != 0x7fff;
  if (width > 0) __ftl_fmt_capture_begin(&t);
  if (type == 0 && prec < 0) {
    char b[80];
    int n;
    if (__builtin_ftl_x87_ld_used() && ld) n = __ftl_shortest_ld(ld, alt << 8, b);
    else n = isf ? __ftl_shortest_f32(v, alt << 8, b) : __ftl_shortest_f64(v, alt << 8, b);
    if (sign && b[0] != '-') __ftl_put_char(sign);
    __ftl_put_str(b, n);
  } else if (type == 'a' || type == 'A') {
    if (__builtin_ftl_x87_ld_used() && ld) __ftl_put_fmt_lda(*ld, 0, fl | 512, prec, type == 'A');
    else __ftl_put_fmt_hexf(v, 0, fl | 512 | (isf ? 4096 : 0), prec, type == 'A');
  } else {
    if (type == 0) mode = 'g';
    if (type >= 'A' && type <= 'Z') fl |= 64;
    if (type == 0 && alt) fl = (fl & ~256) | 1024;
    if (__builtin_ftl_x87_ld_used() && ld) __ftl_put_fmt_ld(*ld, 0, fl | 512, prec < 0 ? 6 : prec, mode);
    else __ftl_put_fmt_f64(v, 0, fl | 512, prec < 0 ? 6 : prec, mode);
  }
  if (width <= 0) return;
  __ftl_fmt_end();
  __ftl_fmt_zpad(&t, zero && finite, fill, align, width, 1);
}
void __ftl_fmt_ldp(const void* lv, int fill, int align, int sign, int alt, int zero, int width, int prec, int type) {
  if (__builtin_ftl_x87_ld_used())
    __ftl_fmt_real(0, 0, (const struct __ftl_ld*)lv, fill, align, sign, alt, zero, width, prec, type);
  else __ftl_fmt_real(*(const double*)lv, 0, 0, fill, align, sign, alt, zero, width, prec, type);
}
#ifdef __FTL_X87_LONG_DOUBLE
void __ftl_fmt_ld(struct __ftl_ld v, int fill, int align, int sign, int alt, int zero, int width, int prec, int type) {
  __ftl_fmt_ldp(&v, fill, align, sign, alt, zero, width, prec, type);
}
#endif
void __ftl_fmt_f64(double v, int fill, int align, int sign, int alt, int zero, int width, int prec, int type) {
  __ftl_fmt_real(v, 0, 0, fill, align, sign, alt, zero, width, prec, type);
}
void __ftl_fmt_f64_plain(double v) {
  char b[64];
  __ftl_put_str(b, __ftl_shortest_f64(v, 0, b));
}
void __ftl_fmt_f32(double v, int fill, int align, int sign, int alt, int zero, int width, int prec, int type) {
  __ftl_fmt_real(v, 1, 0, fill, align, sign, alt, zero, width, prec, type);
}
static int __ftl_fmt_cp_width(unsigned c) {
  if (c < 0x300) return 1;
  if (c <= 0x36F || c == 0x200D || (c >= 0xFE00 && c <= 0xFE0F) || (c >= 0x1AB0 && c <= 0x1AFF)
      || (c >= 0x1DC0 && c <= 0x1DFF) || (c >= 0x20D0 && c <= 0x20FF) || (c >= 0xFE20 && c <= 0xFE2F))
    return 0;
  if ((c >= 0x1100 && c <= 0x115F) || (c >= 0x2329 && c <= 0x232A) || (c >= 0x2E80 && c <= 0x303E)
      || (c >= 0x3040 && c <= 0xA4CF) || (c >= 0xAC00 && c <= 0xD7A3) || (c >= 0xF900 && c <= 0xFAFF)
      || (c >= 0xFE10 && c <= 0xFE19) || (c >= 0xFE30 && c <= 0xFE6F) || (c >= 0xFF00 && c <= 0xFF60)
      || (c >= 0xFFE0 && c <= 0xFFE6) || (c >= 0x1F300 && c <= 0x1F64F) || (c >= 0x1F900 && c <= 0x1F9FF)
      || (c >= 0x20000 && c <= 0x2FFFD) || (c >= 0x30000 && c <= 0x3FFFD))
    return 2;
  return 1;
}
static int __ftl_utf8_at(const char* p, long i, long n, unsigned* cp, int* good) {
  unsigned u = (unsigned char)p[i];
  int len = u < 0x80 ? 1 : u < 0xc2 ? 0 : u < 0xe0 ? 2 : u < 0xf0 ? 3 : u < 0xf5 ? 4 : 0;
  *good = len > 0;
  if (!len) len = 1;
  for (int j = 1; j < len; j++) {
    unsigned b = i + j < n ? (unsigned char)p[i + j] : 0;
    unsigned lo = j > 1 ? 0x80 : u == 0xe0 ? 0xa0 : u == 0xf0 ? 0x90 : 0x80;
    unsigned hi = j > 1 ? 0xbf : u == 0xed ? 0x9f : u == 0xf4 ? 0x8f : 0xbf;
    if (b < lo || b > hi) { len = j, *good = 0; break; }
  }
  unsigned c = len == 1 ? u : u & (0x7fu >> len);
  for (int j = 1; j < len; j++) c = c << 6 | ((unsigned char)p[i + j] & 0x3f);
  *cp = c;
  return len;
}
static void __ftl_esc_hex(char k, unsigned v) {
  char b[16];
  int i = 16;
  b[--i] = '}';
  do b[--i] = "0123456789abcdef"[v & 15]; while (v >>= 4);
  b[--i] = '{', b[--i] = k, b[--i] = '\\';
  __ftl_put_str(b + i, 16 - i);
}
__attribute__((noinline)) static int __ftl_in_ends(unsigned c, const unsigned short* ends, const unsigned short* plane,
                                                  const unsigned char* low) {
  unsigned lo = plane[c >> 16], hi = plane[(c >> 16) + 1], x = c & 0xffff;
  if (c < 0x800) {
    for (lo = low[c >> 8]; lo < hi && ends[lo] <= x;) lo++;
    return lo & 1;
  }
  while (lo < hi) {
    unsigned mid = (lo + hi) / 2;
    if (ends[mid] <= x) lo = mid + 1;
    else hi = mid;
  }
  return lo & 1;
}
void __ftl_fmt_esc(const char* p, long n, int q) {
  static const unsigned short np[] = {
      0, 32, 127, 161, 173, 174, 888, 890, 896, 900, 907, 908, 909, 910, 930, 931,
      1328, 1329, 1367, 1369, 1419, 1421, 1424, 1425, 1480, 1488, 1515, 1519, 1525, 1542, 1564, 1565,
      1757, 1758, 1806, 1808, 1867, 1869, 1970, 1984, 2043, 2045, 2094, 2096, 2111, 2112, 2140, 2142,
      2143, 2144, 2155, 2160, 2191, 2200, 2274, 2275, 2436, 2437, 2445, 2447, 2449, 2451, 2473, 2474,
      2481, 2482, 2483, 2486, 2490, 2492, 2501, 2503, 2505, 2507, 2511, 2519, 2520, 2524, 2526, 2527,
      2532, 2534, 2559, 2561, 2564, 2565, 2571, 2575, 2577, 2579, 2601, 2602, 2609, 2610, 2612, 2613,
      2615, 2616, 2618, 2620, 2621, 2622, 2627, 2631, 2633, 2635, 2638, 2641, 2642, 2649, 2653, 2654,
      2655, 2662, 2679, 2689, 2692, 2693, 2702, 2703, 2706, 2707, 2729, 2730, 2737, 2738, 2740, 2741,
      2746, 2748, 2758, 2759, 2762, 2763, 2766, 2768, 2769, 2784, 2788, 2790, 2802, 2809, 2816, 2817,
      2820, 2821, 2829, 2831, 2833, 2835, 2857, 2858, 2865, 2866, 2868, 2869, 2874, 2876, 2885, 2887,
      2889, 2891, 2894, 2901, 2904, 2908, 2910, 2911, 2916, 2918, 2936, 2946, 2948, 2949, 2955, 2958,
      2961, 2962, 2966, 2969, 2971, 2972, 2973, 2974, 2976, 2979, 2981, 2984, 2987, 2990, 3002, 3006,
      3011, 3014, 3017, 3018, 3022, 3024, 3025, 3031, 3032, 3046, 3067, 3072, 3085, 3086, 3089, 3090,
      3113, 3114, 3130, 3132, 3141, 3142, 3145, 3146, 3150, 3157, 3159, 3160, 3163, 3165, 3166, 3168,
      3172, 3174, 3184, 3191, 3213, 3214, 3217, 3218, 3241, 3242, 3252, 3253, 3258, 3260, 3269, 3270,
      3273, 3274, 3278, 3285, 3287, 3293, 3295, 3296, 3300, 3302, 3312, 3313, 3316, 3328, 3341, 3342,
      3345, 3346, 3397, 3398, 3401, 3402, 3408, 3412, 3428, 3430, 3456, 3457, 3460, 3461, 3479, 3482,
      3506, 3507, 3516, 3517, 3518, 3520, 3527, 3530, 3531, 3535, 3541, 3542, 3543, 3544, 3552, 3558,
      3568, 3570, 3573, 3585, 3643, 3647, 3676, 3713, 3715, 3716, 3717, 3718, 3723, 3724, 3748, 3749,
      3750, 3751, 3774, 3776, 3781, 3782, 3783, 3784, 3791, 3792, 3802, 3804, 3808, 3840, 3912, 3913,
      3949, 3953, 3992, 3993, 4029, 4030, 4045, 4046, 4059, 4096, 4294, 4295, 4296, 4301, 4302, 4304,
      4681, 4682, 4686, 4688, 4695, 4696, 4697, 4698, 4702, 4704, 4745, 4746, 4750, 4752, 4785, 4786,
      4790, 4792, 4799, 4800, 4801, 4802, 4806, 4808, 4823, 4824, 4881, 4882, 4886, 4888, 4955, 4957,
      4989, 4992, 5018, 5024, 5110, 5112, 5118, 5120, 5760, 5761, 5789, 5792, 5881, 5888, 5910, 5919,
      5943, 5952, 5972, 5984, 5997, 5998, 6001, 6002, 6004, 6016, 6110, 6112, 6122, 6128, 6138, 6144,
      6158, 6159, 6170, 6176, 6265, 6272, 6315, 6320, 6390, 6400, 6431, 6432, 6444, 6448, 6460, 6464,
      6465, 6468, 6510, 6512, 6517, 6528, 6572, 6576, 6602, 6608, 6619, 6622, 6684, 6686, 6751, 6752,
      6781, 6783, 6794, 6800, 6810, 6816, 6830, 6832, 6863, 6912, 6989, 6992, 7039, 7040, 7156, 7164,
      7224, 7227, 7242, 7245, 7305, 7312, 7355, 7357, 7368, 7376, 7419, 7424, 7958, 7960, 7966, 7968,
      8006, 8008, 8014, 8016, 8024, 8025, 8026, 8027, 8028, 8029, 8030, 8031, 8062, 8064, 8117, 8118,
      8133, 8134, 8148, 8150, 8156, 8157, 8176, 8178, 8181, 8182, 8191, 8208, 8232, 8240, 8287, 8304,
      8306, 8308, 8335, 8336, 8349, 8352, 8385, 8400, 8433, 8448, 8588, 8592, 9255, 9280, 9291, 9312,
      11124, 11126, 11158, 11159, 11508, 11513, 11558, 11559, 11560, 11565, 11566, 11568, 11624, 11631, 11633, 11647,
      11671, 11680, 11687, 11688, 11695, 11696, 11703, 11704, 11711, 11712, 11719, 11720, 11727, 11728, 11735, 11736,
      11743, 11744, 11870, 11904, 11930, 11931, 12020, 12032, 12246, 12272, 12284, 12289, 12352, 12353, 12439, 12441,
      12544, 12549, 12592, 12593, 12687, 12688, 12772, 12784, 12831, 12832, 42125, 42128, 42183, 42192, 42540, 42560,
      42744, 42752, 42955, 42960, 42962, 42963, 42964, 42965, 42970, 42994, 43053, 43056, 43066, 43072, 43128, 43136,
      43206, 43214, 43226, 43232, 43348, 43359, 43389, 43392, 43470, 43471, 43482, 43486, 43519, 43520, 43575, 43584,
      43598, 43600, 43610, 43612, 43715, 43739, 43767, 43777, 43783, 43785, 43791, 43793, 43799, 43808, 43815, 43816,
      43823, 43824, 43884, 43888, 44014, 44016, 44026, 44032, 55204, 55216, 55239, 55243, 55292, 63744, 64110, 64112,
      64218, 64256, 64263, 64275, 64280, 64285, 64311, 64312, 64317, 64318, 64319, 64320, 64322, 64323, 64325, 64326,
      64451, 64467, 64912, 64914, 64968, 64975, 64976, 65008, 65050, 65056, 65107, 65108, 65127, 65128, 65132, 65136,
      65141, 65142, 65277, 65281, 65471, 65474, 65480, 65482, 65488, 65490, 65496, 65498, 65501, 65504, 65511, 65512,
      65519, 65532, 65534, 0, 12, 13, 39, 40, 59, 60, 62, 63, 78, 80, 94, 128,
      251, 256, 259, 263, 308, 311, 399, 400, 413, 416, 417, 464, 510, 640, 669, 672,
      721, 736, 764, 768, 804, 813, 843, 848, 891, 896, 926, 927, 964, 968, 982, 1024,
      1182, 1184, 1194, 1200, 1236, 1240, 1276, 1280, 1320, 1328, 1380, 1391, 1403, 1404, 1419, 1420,
      1427, 1428, 1430, 1431, 1442, 1443, 1458, 1459, 1466, 1467, 1469, 1536, 1847, 1856, 1878, 1888,
      1896, 1920, 1926, 1927, 1969, 1970, 1979, 2048, 2054, 2056, 2057, 2058, 2102, 2103, 2105, 2108,
      2109, 2111, 2134, 2135, 2207, 2215, 2224, 2272, 2291, 2292, 2294, 2299, 2332, 2335, 2362, 2367,
      2368, 2432, 2488, 2492, 2512, 2514, 2564, 2565, 2567, 2572, 2580, 2581, 2584, 2585, 2614, 2616,
      2619, 2623, 2633, 2640, 2649, 2656, 2720, 2752, 2791, 2795, 2807, 2816, 2870, 2873, 2902, 2904,
      2931, 2936, 2962, 2969, 2973, 2985, 2992, 3072, 3145, 3200, 3251, 3264, 3315, 3322, 3368, 3376,
      3386, 3680, 3711, 3712, 3754, 3755, 3758, 3760, 3762, 3837, 3880, 3888, 3930, 3952, 3978, 4016,
      4044, 4064, 4087, 4096, 4174, 4178, 4214, 4223, 4285, 4286, 4291, 4304, 4329, 4336, 4346, 4352,
      4405, 4406, 4424, 4432, 4471, 4480, 4576, 4577, 4597, 4608, 4626, 4627, 4674, 4736, 4743, 4744,
      4745, 4746, 4750, 4751, 4766, 4767, 4778, 4784, 4843, 4848, 4858, 4864, 4868, 4869, 4877, 4879,
      4881, 4883, 4905, 4906, 4913, 4914, 4916, 4917, 4922, 4923, 4933, 4935, 4937, 4939, 4942, 4944,
      4945, 4951, 4952, 4957, 4964, 4966, 4973, 4976, 4981, 5120, 5212, 5213, 5218, 5248, 5320, 5328,
      5338, 5504, 5558, 5560, 5598, 5632, 5701, 5712, 5722, 5728, 5741, 5760, 5818, 5824, 5834, 5888,
      5915, 5917, 5932, 5936, 5959, 6144, 6204, 6304, 6387, 6399, 6407, 6409, 6410, 6412, 6420, 6421,
      6423, 6424, 6454, 6455, 6457, 6459, 6471, 6480, 6490, 6560, 6568, 6570, 6616, 6618, 6629, 6656,
      6728, 6736, 6819, 6832, 6905, 6912, 6922, 7168, 7177, 7178, 7223, 7224, 7238, 7248, 7277, 7280,
      7312, 7314, 7336, 7337, 7351, 7424, 7431, 7432, 7434, 7435, 7479, 7482, 7483, 7484, 7486, 7487,
      7496, 7504, 7514, 7520, 7526, 7527, 7529, 7530, 7567, 7568, 7570, 7571, 7577, 7584, 7594, 7904,
      7929, 7936, 7953, 7954, 7995, 7998, 8026, 8112, 8113, 8128, 8178, 8191, 9114, 9216, 9327, 9328,
      9333, 9344, 9540, 12176, 12275, 12288, 13360, 13376, 13398, 17408, 17991, 26624, 27193, 27200, 27231, 27232,
      27242, 27246, 27327, 27328, 27338, 27344, 27374, 27376, 27382, 27392, 27462, 27472, 27482, 27483, 27490, 27491,
      27512, 27517, 27536, 28224, 28315, 28416, 28491, 28495, 28552, 28559, 28576, 28640, 28645, 28656, 28658, 28672,
      34808, 34816, 36054, 36096, 36105, 45040, 45044, 45045, 45052, 45053, 45055, 45056, 45347, 45362, 45363, 45392,
      45395, 45397, 45398, 45412, 45416, 45424, 45820, 48128, 48235, 48240, 48253, 48256, 48265, 48272, 48282, 48284,
      48288, 52992, 53038, 53040, 53063, 53072, 53188, 53248, 53494, 53504, 53543, 53545, 53619, 53627, 53739, 53760,
      53830, 53952, 53972, 53984, 54004, 54016, 54103, 54112, 54137, 54272, 54357, 54358, 54429, 54430, 54432, 54434,
      54435, 54437, 54439, 54441, 54445, 54446, 54458, 54459, 54460, 54461, 54468, 54469, 54534, 54535, 54539, 54541,
      54549, 54550, 54557, 54558, 54586, 54587, 54591, 54592, 54597, 54598, 54599, 54602, 54609, 54610, 54950, 54952,
      55244, 55246, 55948, 55963, 55968, 55969, 55984, 57088, 57119, 57125, 57131, 57344, 57351, 57352, 57369, 57371,
      57378, 57379, 57381, 57382, 57387, 57392, 57454, 57487, 57488, 57600, 57645, 57648, 57662, 57664, 57674, 57678,
      57680, 58000, 58031, 58048, 58106, 58111, 58112, 58576, 58618, 59360, 59367, 59368, 59372, 59373, 59375, 59376,
      59391, 59392, 59589, 59591, 59607, 59648, 59724, 59728, 59738, 59742, 59744, 60529, 60597, 60673, 60734, 60928,
      60932, 60933, 60960, 60961, 60963, 60964, 60965, 60967, 60968, 60969, 60979, 60980, 60984, 60985, 60986, 60987,
      60988, 60994, 60995, 60999, 61000, 61001, 61002, 61003, 61004, 61005, 61008, 61009, 61011, 61012, 61013, 61015,
      61016, 61017, 61018, 61019, 61020, 61021, 61022, 61023, 61024, 61025, 61027, 61028, 61029, 61031, 61035, 61036,
      61043, 61044, 61048, 61049, 61053, 61054, 61055, 61056, 61066, 61067, 61084, 61089, 61092, 61093, 61098, 61099,
      61116, 61168, 61170, 61440, 61484, 61488, 61588, 61600, 61615, 61617, 61632, 61633, 61648, 61649, 61686, 61696,
      61870, 61926, 61955, 61968, 62012, 62016, 62025, 62032, 62034, 62048, 62054, 62208, 63192, 63196, 63213, 63216,
      63229, 63232, 63351, 63355, 63450, 63456, 63468, 63472, 63473, 63488, 63500, 63504, 63560, 63568, 63578, 63584,
      63624, 63632, 63662, 63664, 63666, 63744, 64084, 64096, 64110, 64112, 64125, 64128, 64137, 64144, 64190, 64191,
      64198, 64206, 64220, 64224, 64233, 64240, 64249, 64256, 64403, 64404, 64459, 64496, 64506, 0, 42720, 42752,
      46906, 46912, 47134, 47136, 52898, 52912, 60385, 63488, 64030, 0, 4939, 4944, 9136, 9135, 9135, 9134,
      9134, 9133, 9133, 9132, 9132, 9131, 9131, 9130, 9130, 9129, 9129, 9128, 9128, 9127, 9127, 9126,
      9126, 256, 496,
  };
  static const unsigned short np_plane[] = {0, 691, 1405, 1417, 1421, 1423, 1425, 1427, 1429, 1431, 1433, 1435, 1437, 1439, 1441, 1443, 1443, 1443};
  static const unsigned short extend[] = {
      768, 880, 1155, 1162, 1425, 1470, 1471, 1472, 1473, 1475, 1476, 1478, 1479, 1480, 1552, 1563,
      1611, 1632, 1648, 1649, 1750, 1757, 1759, 1765, 1767, 1769, 1770, 1774, 1809, 1810, 1840, 1867,
      1958, 1969, 2027, 2036, 2045, 2046, 2070, 2074, 2075, 2084, 2085, 2088, 2089, 2094, 2137, 2140,
      2200, 2208, 2250, 2274, 2275, 2307, 2362, 2363, 2364, 2365, 2369, 2377, 2381, 2382, 2385, 2392,
      2402, 2404, 2433, 2434, 2492, 2493, 2494, 2495, 2497, 2501, 2509, 2510, 2519, 2520, 2530, 2532,
      2558, 2559, 2561, 2563, 2620, 2621, 2625, 2627, 2631, 2633, 2635, 2638, 2641, 2642, 2672, 2674,
      2677, 2678, 2689, 2691, 2748, 2749, 2753, 2758, 2759, 2761, 2765, 2766, 2786, 2788, 2810, 2816,
      2817, 2818, 2876, 2877, 2878, 2880, 2881, 2885, 2893, 2894, 2901, 2904, 2914, 2916, 2946, 2947,
      3006, 3007, 3008, 3009, 3021, 3022, 3031, 3032, 3072, 3073, 3076, 3077, 3132, 3133, 3134, 3137,
      3142, 3145, 3146, 3150, 3157, 3159, 3170, 3172, 3201, 3202, 3260, 3261, 3263, 3264, 3266, 3267,
      3270, 3271, 3276, 3278, 3285, 3287, 3298, 3300, 3328, 3330, 3387, 3389, 3390, 3391, 3393, 3397,
      3405, 3406, 3415, 3416, 3426, 3428, 3457, 3458, 3530, 3531, 3535, 3536, 3538, 3541, 3542, 3543,
      3551, 3552, 3633, 3634, 3636, 3643, 3655, 3663, 3761, 3762, 3764, 3773, 3784, 3791, 3864, 3866,
      3893, 3894, 3895, 3896, 3897, 3898, 3953, 3967, 3968, 3973, 3974, 3976, 3981, 3992, 3993, 4029,
      4038, 4039, 4141, 4145, 4146, 4152, 4153, 4155, 4157, 4159, 4184, 4186, 4190, 4193, 4209, 4213,
      4226, 4227, 4229, 4231, 4237, 4238, 4253, 4254, 4957, 4960, 5906, 5909, 5938, 5940, 5970, 5972,
      6002, 6004, 6068, 6070, 6071, 6078, 6086, 6087, 6089, 6100, 6109, 6110, 6155, 6158, 6159, 6160,
      6277, 6279, 6313, 6314, 6432, 6435, 6439, 6441, 6450, 6451, 6457, 6460, 6679, 6681, 6683, 6684,
      6742, 6743, 6744, 6751, 6752, 6753, 6754, 6755, 6757, 6765, 6771, 6781, 6783, 6784, 6832, 6863,
      6912, 6916, 6964, 6971, 6972, 6973, 6978, 6979, 7019, 7028, 7040, 7042, 7074, 7078, 7080, 7082,
      7083, 7086, 7142, 7143, 7144, 7146, 7149, 7150, 7151, 7154, 7212, 7220, 7222, 7224, 7376, 7379,
      7380, 7393, 7394, 7401, 7405, 7406, 7412, 7413, 7416, 7418, 7616, 7680, 8204, 8205, 8400, 8433,
      11503, 11506, 11647, 11648, 11744, 11776, 12330, 12336, 12441, 12443, 42607, 42611, 42612, 42622, 42654, 42656,
      42736, 42738, 43010, 43011, 43014, 43015, 43019, 43020, 43045, 43047, 43052, 43053, 43204, 43206, 43232, 43250,
      43263, 43264, 43302, 43310, 43335, 43346, 43392, 43395, 43443, 43444, 43446, 43450, 43452, 43454, 43493, 43494,
      43561, 43567, 43569, 43571, 43573, 43575, 43587, 43588, 43596, 43597, 43644, 43645, 43696, 43697, 43698, 43701,
      43703, 43705, 43710, 43712, 43713, 43714, 43756, 43758, 43766, 43767, 44005, 44006, 44008, 44009, 44013, 44014,
      64286, 64287, 65024, 65040, 65056, 65072, 65438, 65440, 509, 510, 736, 737, 886, 891, 2561, 2564,
      2565, 2567, 2572, 2576, 2616, 2619, 2623, 2624, 2789, 2791, 3364, 3368, 3755, 3757, 3837, 3840,
      3910, 3921, 3970, 3974, 4097, 4098, 4152, 4167, 4208, 4209, 4211, 4213, 4223, 4226, 4275, 4279,
      4281, 4283, 4290, 4291, 4352, 4355, 4391, 4396, 4397, 4405, 4467, 4468, 4480, 4482, 4534, 4543,
      4553, 4557, 4559, 4560, 4655, 4658, 4660, 4661, 4662, 4664, 4670, 4671, 4673, 4674, 4831, 4832,
      4835, 4843, 4864, 4866, 4923, 4925, 4926, 4927, 4928, 4929, 4951, 4952, 4966, 4973, 4976, 4981,
      5176, 5184, 5186, 5189, 5190, 5191, 5214, 5215, 5296, 5297, 5299, 5305, 5306, 5307, 5309, 5310,
      5311, 5313, 5314, 5316, 5551, 5552, 5554, 5558, 5564, 5566, 5567, 5569, 5596, 5598, 5683, 5691,
      5693, 5694, 5695, 5697, 5803, 5804, 5805, 5806, 5808, 5814, 5815, 5816, 5917, 5920, 5922, 5926,
      5927, 5932, 6191, 6200, 6201, 6203, 6448, 6449, 6459, 6461, 6462, 6463, 6467, 6468, 6612, 6616,
      6618, 6620, 6624, 6625, 6657, 6667, 6707, 6713, 6715, 6719, 6727, 6728, 6737, 6743, 6745, 6748,
      6794, 6807, 6808, 6810, 7216, 7223, 7224, 7230, 7231, 7232, 7314, 7336, 7338, 7345, 7346, 7348,
      7349, 7351, 7473, 7479, 7482, 7483, 7484, 7486, 7487, 7494, 7495, 7496, 7568, 7570, 7573, 7574,
      7575, 7576, 7923, 7925, 7936, 7938, 7990, 7995, 8000, 8001, 8002, 8003, 13376, 13377, 13383, 13398,
      27376, 27381, 27440, 27447, 28495, 28496, 28559, 28563, 28644, 28645, 48285, 48287, 52992, 53038, 53040, 53063,
      53605, 53606, 53607, 53610, 53614, 53619, 53627, 53635, 53637, 53644, 53674, 53678, 53826, 53829, 55808, 55863,
      55867, 55917, 55925, 55926, 55940, 55941, 55963, 55968, 55969, 55984, 57344, 57351, 57352, 57369, 57371, 57378,
      57379, 57381, 57382, 57387, 57487, 57488, 57648, 57655, 58030, 58031, 58092, 58096, 58604, 58608, 59600, 59607,
      59716, 59723, 59722, 59722, 59721, 59721, 59720, 59720, 59719, 59719, 59718, 59718, 59717, 59717, 59716, 59716,
      59715, 59715, 59714, 59714, 59713, 59713, 59712, 59712, 59711, 59711, 32, 128, 256, 496,
  };
  static const unsigned short extend_plane[] = {0, 440, 722, 724, 726, 728, 730, 732, 734, 736, 738, 740, 742, 744, 746, 750, 750, 750};
  static const unsigned char np_low[] = {0, 6, 6, 6, 16, 16, 29, 34}, extend_low[] = {0, 0, 0, 0, 2, 4, 14, 28};
  int esc = 1;
  long from = 0;
  __ftl_put_char(q);
  for (long i = 0; i < n;) {
    unsigned c;
    int good, len = __ftl_utf8_at(p, i, n, &c, &good);
    const char* nm = c == '\t' ? "\\t" : c == '\n' ? "\\n" : c == '\r' ? "\\r" : 0;
    int bad = !good || c < 32 || c == 127;
    if (c > 127 && !bad)
      bad = __ftl_in_ends(c, np, np_plane, np_low) || (esc && __ftl_in_ends(c, extend, extend_plane, extend_low));
    esc = bad || nm || c == (unsigned)q || c == '\\';
    if (!esc) {
      i += len;
      continue;
    }
    if (i > from) __ftl_put_str(p + from, i - from);
    if (!good) for (int j = 0; j < len; j++) __ftl_esc_hex('x', (unsigned char)p[i + j]);
    else if (nm) __ftl_put_str(nm, 2);
    else if (c == (unsigned)q || c == '\\') __ftl_put_char('\\'), __ftl_put_char((int)c);
    else __ftl_esc_hex('u', c);
    i += len, from = i;
  }
  if (n > from) __ftl_put_str(p + from, n - from);
  __ftl_put_char(q);
}
void __ftl_fmt_str(const char* p, long n, int fill, int align, int width, int prec) {
  if (width <= 0 && prec < 0) {
    __ftl_put_str(p, n);
    return;
  }
  long k = 0, lim = prec >= 0 && n > prec ? prec + 1L : n;
  while (k < lim && !((unsigned char)p[k] & 0x80)) k++;
  if (k == lim) {
    if (prec >= 0 && n > prec) n = prec;
    __ftl_fmt_pad(p, n, fill, align, width, 0);
    return;
  }
  long cols = 0, i = 0;
  while (i < n) {
    unsigned c;
    int good, len = __ftl_utf8_at(p, i, n, &c, &good);
    int w = good ? __ftl_fmt_cp_width(c) : 1;
    if (prec >= 0 && cols + w > prec) break;
    cols += w;
    i += len;
  }
  long pad = width > cols ? width - cols : 0;
  long left = align == '>' ? pad : align == '^' ? pad / 2 : 0;
  __ftl_fmt_fill(fill, left);
  __ftl_put_str(p, i);
  __ftl_fmt_fill(fill, pad - left);
}
