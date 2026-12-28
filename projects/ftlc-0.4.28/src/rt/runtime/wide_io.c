// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static long __ftl_uenc(char* s, unsigned c) {
  if (c < 0x80) return s[0] = (char)c, 1;
  long k = 2;
  while (k < 7 && c >> (5 * k + 1)) k++;
  for (long i = k - 1; i > 0; i--, c >>= 6) s[i] = (char)(0x80 | (c & 63));
  s[0] = (char)(0xff00 >> k | c);
  return k;
}
unsigned __ftl_udec(const char** p) {
  unsigned long v = (unsigned char)*(*p)++;
  int k = 1;
  for (unsigned lead = (unsigned)v; k < 7 && (lead << k & 0x80) && (**p & 0xc0) == 0x80; k++)
    v = v << 6 | (*(*p)++ & 63);
  return (unsigned)(k == 1 ? v : v & ((1UL << (5 * k + 1)) - 1));
}
static char* __ftl_wcs_to_utf8(const int* w) {
  char *s = (char*)malloc(wcslen(w) * 7 + 1), *p = s;
  while (*w) p += __ftl_uenc(p, (unsigned)*w++);
  *p = 0;
  return s;
}
long __ftl_u8_wide(int* out, unsigned long cap, const char* p, long n) {
  unsigned long k = 0;
  for (const char* e = p + n; p < e; k++) {
    unsigned u = __ftl_udec(&p);
    if (k + 1 < cap) out[k] = (int)u;
  }
  if (cap) out[k < cap ? k : cap - 1] = 0;
  return (long)k;
}

static void* __ftl_wide_osb_next;
static void __ftl_wide_cut(void) {
  long extra = __ftl_oflushed + __ftl_olen - __ftl_out_mark;
  if (__ftl_files[1].orient == 1 && extra > 0) __ftl_olen = extra < __ftl_olen ? __ftl_olen - extra : 0;
}
static void __ftl_wide_osb(int op) {
  if (__ftl_wide_osb_next) ((void (*)(int))__ftl_wide_osb_next)(op);
  if (__ftl_files[1].orient == 1) __FTL_OUT_LOCKED(__ftl_wide_cut)
}
int fwide(FILE* fp, int mode) {
  unsigned long fd = (unsigned long)fp - 1;
  if (fd > 255) return mode;
  struct __ftl_stream* r = &__ftl_files[fd];
  struct __ftl_flock* l = 0;
  if (__FTL_THREADS_ON) l = __ftl_flock_take(fp);
  if (!r->orient) {
    if (fd == 1) __FTL_OSB(0);
    if (fd == 0 ? __ftl_ilen || __ftl_ieof : fd == 1 ? __ftl_oflushed + __ftl_olen != __ftl_out_mark
        : r->base || (r->wmode & ~16) == 1) r->orient = -1;
  }
  if (mode && (r->orient & 1) == 0) {
    r->orient = mode > 0 ? 1 : -1;
    if (mode > 0) r->wmode |= 4;
    if (mode > 0 && fd == 1) {
      __ftl_out_mark = __ftl_oflushed + __ftl_olen;
      if (__ftl_osb_hook != __ftl_wide_osb)
        __ftl_wide_osb_next = (void*)__ftl_osb_hook, __ftl_osb_hook = __ftl_wide_osb;
    }
  }
  int o = r->orient;
  __ftl_flock_drop(l);
  return o == 2 ? 0 : o;
}
long __ftl_fputwn(const int* s, long n, FILE* fp) {
  unsigned long fd = (unsigned long)fp - 1;
  struct __ftl_flock* l = 0;
  if (__FTL_THREADS_ON) l = __ftl_flock_take(fp);
  struct __ftl_stream* r = fd > 2 && fd < 256 ? &__ftl_files[fd] : 0;
  char b[1024], *p = b;
  long k = 0, done = -1;
  if (fwide(fp, 1) <= 0) goto out;
  if (r && r->wmode & 8) p = (char*)s, k = n * 4;
  else {
    if (n > 256 && !(p = (char*)malloc((unsigned long)n * 4))) goto out;
    for (long i = 0; i < n; i++) {
      long e = __ftl_mbenc(p + k, (unsigned)s[i]);
      if (e < 0) p[k] = '?', e = 1;
      k += e;
    }
  }
  if (r) {
    int keep = r->wmode & 12;
    r->wmode &= ~12;
    done = __ftl_fd_write(fp, p, k);
    r->wmode |= keep;
  } else if (fd == 1) {
    __FTL_OSB(0);
    __ftl_out_begin();
    __ftl_out_mark = 0x7fffffffffffffff;
    done = __ftl_fd_write(fp, p, k);
    __ftl_out_mark = __ftl_oflushed + __ftl_olen;
    __ftl_out_end();
  } else done = __ftl_fd_write(fp, p, k);
  done = done == k ? n : 0;
  if (p != b && p != (char*)s) free(p);
out:
  __ftl_flock_drop(l);
  return done;
}
void __ftl_put_wide(const char* p, long n) {
  struct __ftl_stream* r = &__ftl_files[1];
  __FTL_OSB(0);
  __ftl_out_begin();
  if (!r->orient && __ftl_oflushed + __ftl_olen == __ftl_out_mark) r->orient = 1, r->wmode |= 4;
  long mark = __ftl_out_mark;
  __ftl_out_mark = 0x7fffffffffffffff;
  __ftl_put_str(p, n);
  __ftl_out_mark = r->orient == 1 ? __ftl_oflushed + __ftl_olen : mark;
  __ftl_out_end();
}
void __ftl_wide_stdin(void) {
  struct __ftl_stream* r = &__ftl_files[0];
  if (!r->orient && !__ftl_ilen && !__ftl_ieof) r->orient = 1, r->wmode |= 4;
}
wint_t fputwc(int c, FILE* fp) {
  unsigned long fd = (unsigned long)fp - 1;
  if (fd < 256 && (unsigned)c < 0x80 && !__ftl_threaded) {
    struct __ftl_stream* r = &__ftl_files[fd];
    if (r->wmode == (1 | 4) && r->wbuf && r->wn < __FTL_WBUF_SIZE) {
      r->wbuf[r->wn++] = (char)c;
      r->len = 0;
      return (wint_t)c;
    }
  }
  return __ftl_fputwn(&c, 1, fp) == 1 ? (wint_t)c : (wint_t)-1;
}
wint_t putwc(int c, FILE* fp) { return fputwc(c, fp); }
wint_t putwchar(int c) { return fputwc(c, (FILE*)2); }
int fputws(const int* s, FILE* fp) {
  long n = (long)wcslen(s);
  return __ftl_fputwn(s, n, fp) == n ? 1 : -1;
}
wint_t fputwc_unlocked(int c, FILE* fp) { return fputwc(c, fp); }
wint_t putwc_unlocked(int c, FILE* fp) { return fputwc(c, fp); }
wint_t putwchar_unlocked(int c) { return fputwc(c, (FILE*)2); }
int fputws_unlocked(const int* s, FILE* fp) { return fputws(s, fp); }

static long __ftl_put_fmtw(const char* ap, int c, int wide, int width, int flags, int prec) {
  char b[8];
  unsigned u;
  long n = 0, r;
  if (c == 'n') return __ftl_u8_wide(0, 0, __ftl_sdata(__ftl_cap), __ftl_slen(__ftl_cap));
  if (c == 'c') {
    u = *(const unsigned*)ap;
    r = __ftl_uenc(b, wide ? u : btowc((int)(u & 255)));
    __ftl_emit_padded("", 0, b, r, width + (int)r - 1, flags & 1, 0);
    return 0;
  }
  const char* s = *(const char* const*)ap;
  const int* w = (const int*)s;
  if (!s) s = __ftl_null_str(prec), wide = 0;
  struct __ftl_string t;
  __ftl_sinit(&t);
  for (; prec < 0 || n < prec; n++) {
    if (wide) u = (unsigned)*w++;
    else if ((r = __ftl_mbdec(&u, s, 8)) >= 0) s += r;
    else {
      __ftl_fmt_fail = 84;
      break;
    }
    if (!u) break;
    __ftl_str_append_raw(&t, b, __ftl_uenc(b, u));
  }
  r = __ftl_slen(&t);
  __ftl_emit_padded("", 0, __ftl_sdata(&t), r, width + (int)(r - n), flags & 1, 0);
  __ftl_str_free(&t);
  return 0;
}
static struct __ftl_string __ftl_vwformat(const int* f, va_list ap) {
  char* g = __ftl_wcs_to_utf8(f);
  void* outer = __ftl_fmtw;
  __ftl_fmtw = (void*)__ftl_put_fmtw;
  struct __ftl_string t = __ftl_vformat_str(g, ap);
  __ftl_fmtw = outer;
  free(g);
  return t;
}
int vswprintf(int* out, unsigned long n, const int* f, va_list ap) {
  struct __ftl_string t = __ftl_vwformat(f, ap);
  long k = __ftl_u8_wide(out, n, __ftl_sdata(&t), __ftl_slen(&t));
  __ftl_str_free(&t);
  int r = __ftl_fmt_count(k);
  if (r < 0 || (unsigned long)r < n) return r;
  errno = 7;
  return -1;
}
int vfwprintf(FILE* fp, const int* f, va_list ap) {
  struct __ftl_string t = __ftl_vwformat(f, ap);
  long n = __ftl_slen(&t);
  int* w = (int*)malloc((unsigned long)(n + 1) * 4);
  if (w) n = __ftl_u8_wide(w, (unsigned long)n + 1, __ftl_sdata(&t), n);
  __ftl_str_free(&t);
  int r = __ftl_fmt_count(n);
  if (!w || (r >= 0 && __ftl_fputwn(w, n, fp) < n)) r = -1;
  free(w);
  return r;
}
int vwprintf(const int* f, va_list ap) { return vfwprintf((FILE*)2, f, ap); }
int swprintf(int* out, unsigned long n, const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vswprintf(out, n, f, ap);
}
int fwprintf(FILE* fp, const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vfwprintf(fp, f, ap);
}
int wprintf(const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vfwprintf((FILE*)2, f, ap);
}

static int __ftl_in_extend(void) {
  struct __ftl_stream* r = __ftl_ifile;
  long m = __ftl_ilen - __ftl_ipos, fd = r ? r - __ftl_files : 0;
  if (__ftl_ieof || (__ftl_isrc && !r)) return 0;
  char* to = r ? r->base + __FTL_UNGET_ROOM : __ftl_ibuf + 1 + m;
  memmove(to - m, (r ? __ftl_isrc : __ftl_ibuf) + __ftl_ipos, (unsigned long)m);
  __ftl_idrop += __ftl_ipos - !r;
  if (r) {
    r->boff += __ftl_ipos;
    r->data = __ftl_isrc = to - m;
    __builtin_syscall(__FTL_NR_lseek, fd, r->boff + m, 0);
  }
  long n;
  do n = __builtin_syscall(__FTL_NR_read, fd, (long)to, r ? r->cap : 65535 - m);
  while (n == -4);
  if (n <= 0) {
    if (n < 0) errno = (int)-n;
    if (n < 0 && r) r->err = 1;
    else if (n < 0) __ftl_std_err |= 1;
    __ftl_ieof = r || !n;
    n = 0;
  }
  __ftl_ipos = !r;
  __ftl_ilen = __ftl_ipos + m + n;
  if (r) r->len = m + n, to[n] = 0;
  return n > 0;
}
int __ftl_inwc(unsigned* u, int from) {
  int c = __ftl_peekc();
  if (c < 0x80) return *u = (unsigned)c, c >= 0;
  if (from == 2) {
    const char *p = __ftl_isrc + __ftl_ipos, *q = p;
    *u = __ftl_udec(&q);
    return (int)(q - p);
  }
  long r;
  do r = __ftl_mbdec(u, (__ftl_isrc ? __ftl_isrc : __ftl_ibuf) + __ftl_ipos, (unsigned long)(__ftl_ilen - __ftl_ipos));
  while (r == -2 && __ftl_in_extend());
  if (r == -2 && from) {
    __ftl_ipos = __ftl_ilen;
    __ftl_eof_hits++;
    return 0;
  }
  if (r > 0) return (int)r;
  errno = 84;
  if (from && __ftl_ifile) __ftl_ifile->err = 1;
  else if (from) __ftl_std_err |= 1;
  return -1;
}
static int __ftl_win(FILE* fp, struct __ftl_stream** r, struct __ftl_fsave* s) {
  if (fwide(fp, 1) <= 0) return 0;
  *r = __ftl_rf(fp);
  if (*r) __ftl_fpush(fp, *r, s);
  else __FTL_SIN_IN(s->lock);
  return 1;
}
wint_t fgetwc(FILE* fp) {
  unsigned long fd = (unsigned long)fp - 1;
  if (fd < 256 && !__ftl_threaded) {
    struct __ftl_stream* b = &__ftl_files[fd];
    unsigned long i = (unsigned long)(b->pos - b->boff);
    if (i < (unsigned long)b->len && b->orient == 1 && !b->wn && (signed char)b->data[i] >= 0) {
      b->pos++;
      return (wint_t)b->data[i];
    }
  }
  struct __ftl_stream* r;
  struct __ftl_fsave s;
  unsigned u;
  if (!__ftl_win(fp, &r, &s)) return (wint_t)-1;
  int k = __ftl_inwc(&u, 1);
  if (k > 0) __ftl_ipos += k;
  __FTL_POP(r, &s);
  return k > 0 ? u : (wint_t)-1;
}
int* fgetws(int* s, int n, FILE* fp) {
  struct __ftl_stream* r;
  struct __ftl_fsave v;
  if (n < 1 || !__ftl_win(fp, &r, &v)) return 0;
  int k = 0, got = 1;
  for (unsigned u = 0; k < n - 1 && u != '\n';) {
    const char* b = __ftl_isrc ? __ftl_isrc : __ftl_ibuf;
    long p = __ftl_ipos, e = __ftl_ilen;
    for (; p < e && k < n - 1 && u != '\n' && (signed char)b[p] >= 0; p++) s[k++] = (int)(u = (unsigned)b[p]);
    if (p > __ftl_ipos) { __ftl_ipos = p; continue; }
    if ((got = __ftl_inwc(&u, 1)) <= 0) break;
    __ftl_ipos += got, s[k++] = (int)u;
  }
  __FTL_POP(r, &v);
  if (got < 0 || (!k && n > 1)) return 0;
  s[k] = 0;
  return s;
}
wint_t getwc(FILE* fp) { return fgetwc(fp); }
wint_t getwchar(void) { return fgetwc((FILE*)1); }
wint_t fgetwc_unlocked(FILE* fp) { return fgetwc(fp); }
wint_t getwc_unlocked(FILE* fp) { return fgetwc(fp); }
wint_t getwchar_unlocked(void) { return fgetwc((FILE*)1); }
int* fgetws_unlocked(int* s, int n, FILE* fp) { return fgetws(s, n, fp); }
wint_t ungetwc(wint_t c, FILE* fp) {
  char b[8];
  long k = c == (wint_t)-1 || fwide(fp, 1) <= 0 ? -1 : __ftl_mbenc(b, c);
  if (k < 0) return (wint_t)-1;
  struct __ftl_flock* l = 0;
  if (__FTL_THREADS_ON) l = __ftl_flock_take(fp);
  while (k > 0 && ungetc(b[k - 1], fp) >= 0) k--;
  __ftl_flock_drop(l);
  return k ? (wint_t)-1 : c;
}

static int __ftl_scanset_has(const char* s, const char* end, unsigned u) {
  while (s < end) {
    unsigned a = __ftl_udec(&s), b = a;
    if (*s == '-' && s + 1 < end) {
      const char* q = s + 1;
      b = __ftl_udec(&q);
      if (b >= a) s++;
      else b = a;
    }
    if (u >= a && u <= b) return 1;
  }
  return 0;
}
int __ftl_scan_text(const char** fp, int wide, int width, int alloc, char* p) {
  char cv = **fp == '[' ? '[' : (char)(**fp | 32), b[8];
  const char *set = *fp + 1, *end = set;
  int neg = 0, n = 0, r = 1, bad = 0;
  if (cv == '[') {
    if (*set == '^') neg = 1, set++;
    for (end = set + (*set == ']'); *end && *end != ']'; end++) {}
    if (!*end) return 0;
    *fp = end;
  }
  char** out = alloc ? (char**)p : 0;
  long cap = 64, k = 0;
  if (out) p = (char*)malloc((unsigned long)cap);
  for (; n < width; n++) {
    unsigned u;
    if ((r = __ftl_inwc(&u, __ftl_scanw)) <= 0) break;
    if (cv == 's' ? __ftl_isspace((int)u) : cv == '[' && __ftl_scanset_has(set, end, u) == neg) break;
    long e = 4;
    if (wide) memcpy(b, &u, 4);
    else if (p && (e = __ftl_mbenc(b, u)) < 0) {
      errno = 84, bad = 1;
      break;
    }
    if (out && k + 12 > cap) p = (char*)realloc(p, (unsigned long)(cap *= 2));
    if (p) memcpy(p + k, b, (unsigned long)e);
    k += e;
    __ftl_ipos += r, __ftl_scan_extra += r - 1;
  }
  if (r < 0 && __ftl_scanw != 1) bad = 1;
  if (bad || !n) {
    if (out) free(p);
    return bad || r > 0 ? 0 : -1;
  }
  if (p && cv != 'c') memset(p + k, 0, wide ? 4 : 1);
  if (out) *out = p;
  return 1;
}
static int __ftl_vwscan(const int* text, const int* f, va_list ap) {
  char *g = __ftl_wcs_to_utf8(f), *t = text ? __ftl_wcs_to_utf8(text) : 0;
  int outer = __ftl_scanw;
  __ftl_mbtext = 1;
  __ftl_scanw = text ? 2 : 1;
  __ftl_scan_extra = 0;
  int r = text ? vsscanf(t, g, ap) : __ftl_vscan(g, (char*)ap);
  __ftl_scanw = outer;
  free(g), free(t);
  return r;
}
int vswscanf(const int* s, const int* f, va_list ap) { return __ftl_vwscan(s, f, ap); }
int vfwscanf(FILE* fp, const int* f, va_list ap) {
  struct __ftl_stream* r;
  struct __ftl_fsave s;
  if (!__ftl_win(fp, &r, &s)) return -1;
  int n = __ftl_vwscan(0, f, ap);
  __FTL_POP(r, &s);
  return n;
}
int vwscanf(const int* f, va_list ap) { return vfwscanf((FILE*)1, f, ap); }
int swscanf(const int* s, const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return __ftl_vwscan(s, f, ap);
}
int fwscanf(FILE* fp, const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vfwscanf(fp, f, ap);
}
int wscanf(const int* f, ...) {
  va_list ap;
  va_start(ap, f);
  return vfwscanf((FILE*)1, f, ap);
}
unsigned long wcsftime(int* out, unsigned long max, const int* f, const struct tm* t) {
  char *g = __ftl_wcs_to_utf8(f), *b = 0;
  unsigned long len = strlen(g), cap = 256, n = 0;
  g = (char*)realloc(g, len + 2);
  memmove(g + 1, g, len + 1);
  g[0] = '.';
  do b = (char*)realloc(b, cap *= 2);
  while (!(n = strftime(b, cap, g, t)) && cap / 7 <= max);
  if (n) n = (unsigned long)__ftl_u8_wide(out, max, b + 1, (long)n - 1);
  free(g), free(b);
  return n < max ? n : 0;
}
unsigned long wcsftime_l(int* out, unsigned long max, const int* f, const struct tm* t, locale_t l) {
  return (void)l, wcsftime(out, max, f, t);
}
