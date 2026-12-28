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
  __ftl_sink_room = n < 0 ? ~0UL : (unsigned long)n;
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
struct __ftl_stream {
  int wmu;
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
struct __ftl_stream __ftl_files[256];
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
  for (long fd = 3; fd < 256; fd++)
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
  if (fd < 3 || fd >= 256 || n >= __FTL_WBUF_SIZE) return 0;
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
  if (fd >= 3 && fd < 256 && !__ftl_threaded) {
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
  if (fd >= 3 && fd < 256) {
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
void (*__ftl_mstream_hook)(long fd, int closing);
void __ftl_fsync_input(long fd);
int fflush(FILE* fp) {
  long fd = (long)fp - 1;
  int r = 0;
  if (fp) __ftl_fsync_input(fd);
  if (fp && fd >= 3 && fd < 256 && __ftl_files[fd].used && __ftl_files[fd].wn) r = __ftl_wflush(fd, &__ftl_files[fd]);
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
  return fd == 1 || fd == 2 || (fd >= 3 && fd < 256 && __ftl_files[fd].used && (__ftl_files[fd].wn || !__ftl_files[fd].readable));
}
unsigned long __fpending(FILE* fp) {
  long fd = (long)fp - 1;
  if (fd == 1) return (unsigned long)__ftl_olen;
  return fd >= 3 && fd < 256 && __ftl_files[fd].used ? (unsigned long)__ftl_files[fd].wn : 0;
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
void __ftl_fmt_esc(const char* p, long n, int q) {
  static const unsigned np[] = {0, 0x1f, 0x7f, 0xa0, 0xad, 0xad, 0x600, 0x605, 0x61c, 0x61c, 0x6dd, 0x6dd, 0x70f,
      0x70f, 0x890, 0x891, 0x8e2, 0x8e2, 0x1680, 0x1680, 0x180e, 0x180e, 0x2000, 0x200f, 0x2028, 0x202f, 0x205f,
      0x2064, 0x2066, 0x206f, 0x3000, 0x3000, 0xe000, 0xf8ff, 0xfeff, 0xfeff, 0xfff9, 0xfffb, 0x110bd, 0x110bd,
      0x110cd, 0x110cd, 0x13430, 0x1343f, 0x1bca0, 0x1bca3, 0x1d173, 0x1d17a, 0xe0001, 0xe0001, 0xe0020, 0xe007f,
      0xf0000, 0x10ffff};
  int esc = 1;
  __ftl_put_char(q);
  for (long i = 0; i < n;) {
    unsigned c;
    int good, len = __ftl_utf8_at(p, i, n, &c, &good);
    const char* nm = c == '\t' ? "\\t" : c == '\n' ? "\\n" : c == '\r' ? "\\r" : 0;
    int bad = !good || (esc && __ftl_fmt_cp_width(c) == 0);
    for (unsigned long r = 0; r < sizeof np / sizeof *np && np[r] <= c && !bad && !nm; r += 2) bad = c <= np[r + 1];
    if (!good) for (int j = 0; j < len; j++) __ftl_esc_hex('x', (unsigned char)p[i + j]);
    else if (nm) __ftl_put_str(nm, 2);
    else if (c == (unsigned)q || c == '\\') __ftl_put_char('\\'), __ftl_put_char((int)c);
    else if (bad) __ftl_esc_hex('u', c);
    else __ftl_put_str(p + i, len);
    esc = bad || nm || c == (unsigned)q || c == '\\';
    i += len;
  }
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
