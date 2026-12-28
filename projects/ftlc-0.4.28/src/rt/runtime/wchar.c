// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

unsigned long wcslen(const int* s) { unsigned long n = 0; while (s[n]) n++; return n; }
int* wcscpy(int* d, const int* s) { long i = 0; while ((d[i] = s[i])) i++; return d; }
int* wcsncpy(int* d, const int* s, unsigned long n) { unsigned long i = 0; for (; i < n && s[i]; i++) d[i] = s[i]; for (; i < n; i++) d[i] = 0; return d; }
int* wcscat(int* d, const int* s) { wcscpy(d + wcslen(d), s); return d; }
int wcscmp(const int* a, const int* b) { while (*a && *a == *b) { a++; b++; } return (wchar_t)*a < (wchar_t)*b ? -1 : *a != *b; }
int wcsncmp(const int* a, const int* b, unsigned long n) { for (; n; n--, a++, b++) { if (*a != *b) return (wchar_t)*a < (wchar_t)*b ? -1 : 1; if (!*a) return 0; } return 0; }
int* wcschr(const int* s, int c) { for (;; s++) { if (*s == c) return (int*)s; if (!*s) return 0; } }
int* wcsrchr(const int* s, int c) { const int* r = 0; for (;; s++) { if (*s == c) r = s; if (!*s) return (int*)r; } }
int* wcsstr(const int* h, const int* n) { unsigned long m = wcslen(n); for (; *h; h++) if (!wcsncmp(h, n, m)) return (int*)h; return m ? 0 : (int*)h; }
int* wmemset(int* d, int c, unsigned long n) { for (unsigned long i = 0; i < n; i++) d[i] = c; return d; }
int* wmemcpy(int* d, const int* s, unsigned long n) { return (int*)memcpy(d, s, n * 4); }
static int __ftl_wide(wint_t c, wint_t lo) { return __ftl_utf8_loc && c >= lo && (int)c >= 0; }
int iswalpha(wint_t c) { return (c | 32) - 'a' < 26 || __ftl_wide(c, 0xc0); }
int iswdigit(wint_t c) { return c - '0' < 10; }
int iswspace(wint_t c) { return c == ' ' || c - 9 < 5; }
int iswupper(wint_t c) { return c - 'A' < 26; }
int iswlower(wint_t c) { return c - 'a' < 26; }
int iswalnum(wint_t c) { return iswalpha(c) || iswdigit(c); }
int iswpunct(wint_t c) { return c - 33 < 94 && !iswalnum(c); }
wint_t towupper(wint_t c) { return c - 'a' < 26 ? c - 32 : c; }
wint_t towlower(wint_t c) { return c - 'A' < 26 ? c + 32 : c; }
int iswprint(wint_t c) { return c - 32 < 95 || __ftl_wide(c, 0x80); }
int iswgraph(wint_t c) { return iswprint(c) && c != ' '; }
int iswcntrl(wint_t c) { return c < 32 || c == 127; }
int iswxdigit(wint_t c) { return iswdigit(c) || (c | 32) - 'a' < 6; }
int iswblank(wint_t c) { return c == ' ' || c == '\t'; }
static const char* const __ftl_wctype_names[] = {"alnum", "alpha", "blank", "cntrl", "digit", "graph", "lower",
    "print", "punct", "space", "upper", "xdigit"};
wctype_t wctype(const char* name) {
  for (unsigned long i = 0; i < 12; i++)
    if (!strcmp(name, __ftl_wctype_names[i])) return i + 1;
  return 0;
}
int iswctype(wint_t c, wctype_t t) {
  switch (t) {
    case 1: return iswalnum(c);
    case 2: return iswalpha(c);
    case 3: return iswblank(c);
    case 4: return iswcntrl(c);
    case 5: return iswdigit(c);
    case 6: return iswgraph(c);
    case 7: return iswlower(c);
    case 8: return iswprint(c);
    case 9: return iswpunct(c);
    case 10: return iswspace(c);
    case 11: return iswupper(c);
    case 12: return iswxdigit(c);
    default: return 0;
  }
}
static const int __ftl_wctrans_up = 1;
static const int __ftl_wctrans_lo = 2;
wctrans_t wctrans(const char* name) {
  return !strcmp(name, "toupper") ? &__ftl_wctrans_up : !strcmp(name, "tolower") ? &__ftl_wctrans_lo : 0;
}
int wcsncasecmp(const int* a, const int* b, unsigned long n) {
  for (; n; n--, a++, b++) { int x = towlower(*a), y = towlower(*b); if (x != y) return x < y ? -1 : 1; if (!x) return 0; }
  return 0;
}
int wcscasecmp(const int* a, const int* b) { return wcsncasecmp(a, b, (unsigned long)-1); }
wint_t towctrans(wint_t c, wctrans_t t) { return t == &__ftl_wctrans_up ? towupper(c) : t == &__ftl_wctrans_lo ? towlower(c) : c; }
void __ftl_put_fmt_ptr(long v, int width, int flags) {
  if (!v) __ftl_put_fmt_str("(nil)", width, flags, -1);
  else __ftl_put_fmt_int(v, width, flags | 16 | 32 | 256, -1);
}
long __ftl_mbenc(char* s, unsigned c);
void __ftl_put_fmt_wstr(const int* w, int width, int flags, int prec) {
  if (!w) {
    __ftl_put_fmt_str(0, width, flags, prec);
    return;
  }
  struct __ftl_string t;
  __ftl_sinit(&t);
  char b[8];
  long n = 0;
  for (long k; (prec < 0 || n < prec) && *w; n += k) {
    if ((k = __ftl_mbenc(b, (unsigned)*w++)) < 0) {
      __ftl_fmt_fail = 84;
      break;
    }
    if (prec >= 0 && n + k > prec) break;
    __ftl_str_append_raw(&t, b, k);
  }
  __ftl_put_fmt_str(__ftl_sdata(&t), width, flags, (int)n);
  __ftl_str_free(&t);
}
unsigned long __ftl_mb_cur_max(void) { return __ftl_utf8_loc ? 6 : 1; }
long __ftl_mbdec(unsigned* out, const char* s, unsigned long n) {
  if (!n) return -2;
  unsigned c = (unsigned char)s[0];
  if (c < 0x80) { *out = c; return c ? 1 : 0; }
  if (!__ftl_utf8_loc) return -1;
  long len = c >= 0xf0 && c < 0xf5 ? 4 : c >= 0xe0 ? (c < 0xf0 ? 3 : 0) : c >= 0xc2 ? 2 : 0;
  if (!len) return -1;
  unsigned v = c & (len == 2 ? 0x1f : len == 3 ? 0x0f : 0x07);
  for (long i = 1; i < len; i++) {
    if ((unsigned long)i >= n) return -2;
    unsigned d = (unsigned char)s[i];
    if ((d & 0xc0) != 0x80) return -1;
    v = v << 6 | (d & 0x3f);
    if (i == 1 && ((len == 3 && v < 0x20) || (len == 3 && v >= 0x360 && v < 0x380) || (len == 4 && (v < 0x10 || v > 0x10f))))
      return -1;
  }
  *out = v;
  return len;
}
long __ftl_mbenc(char* s, unsigned c) {
  if (c < 0x80) { s[0] = (char)c; return 1; }
  if (!__ftl_utf8_loc || c > 0x10ffff || (c >= 0xd800 && c < 0xe000)) return -1;
  if (c < 0x800) { s[0] = (char)(0xc0 | c >> 6); s[1] = (char)(0x80 | (c & 63)); return 2; }
  if (c < 0x10000) { s[0] = (char)(0xe0 | c >> 12); s[1] = (char)(0x80 | (c >> 6 & 63)); s[2] = (char)(0x80 | (c & 63)); return 3; }
  s[0] = (char)(0xf0 | c >> 18); s[1] = (char)(0x80 | (c >> 12 & 63)); s[2] = (char)(0x80 | (c >> 6 & 63)); s[3] = (char)(0x80 | (c & 63));
  return 4;
}
unsigned long mbrtowc(int* pwc, const char* s, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  if (s && n && (unsigned char)*s < 0x80 && !st->__count) {
    if (pwc) *pwc = *s;
    return *s != 0;
  }
  if (!s) { if (!st->__count) return 0; errno = 84; return (unsigned long)-1; }
  unsigned v;
  char tmp[8];
  int have = st->__count > 0 && st->__count < 4 ? st->__count : 0;
  for (int i = 0; i < have; i++) tmp[i] = (char)(st->__value >> (8 * i));
  unsigned long take = n < 4 ? n : 4;
  if (have) memcpy(tmp + have, s, take);
  long r = have ? __ftl_mbdec(&v, tmp, (unsigned long)have + take) : __ftl_mbdec(&v, s, n);
  if (r == -1) { errno = 84; return (unsigned long)-1; }
  if (r == -2) {
    if (have + n < 4) {
      for (unsigned long i = 0; i < n; i++) st->__value |= (unsigned)(unsigned char)s[i] << (8 * (have + i));
      st->__count = have + (int)n;
    }
    return (unsigned long)-2;
  }
  st->__count = 0;
  st->__value = 0;
  if (pwc) *pwc = (int)v;
  return r > have ? (unsigned long)(r - have) : (unsigned long)r;
}
unsigned long mbrlen(const char* s, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  return mbrtowc(0, s, n, st ? st : &own);
}
int mbsinit(const mbstate_t* st) { return !st || !st->__count; }
unsigned long wcrtomb(char* s, int wc, mbstate_t* st) {
  char tmp[8];
  long r = __ftl_mbenc(s ? s : tmp, s ? (unsigned)wc : 0);
  if (r < 0) { errno = 84; return (unsigned long)-1; }
  return (unsigned long)r;
}
int mblen(const char* s, unsigned long n) {
  if (!s) return 0;
  unsigned v;
  long r = __ftl_mbdec(&v, s, n);
  if (r < 0) { errno = 84; return -1; }
  return (int)r;
}
int mbtowc(int* pwc, const char* s, unsigned long n) {
  if (!s) return 0;
  unsigned v;
  long r = __ftl_mbdec(&v, s, n);
  if (r < 0) { errno = 84; return -1; }
  if (pwc) *pwc = (int)v;
  return (int)r;
}
int wctomb(char* s, int wc) {
  if (!s) return 0;
  long r = __ftl_mbenc(s, (unsigned)wc);
  if (r < 0) { errno = 84; return -1; }
  return (int)r;
}
wint_t btowc(int c) { return c >= 0 && c < 0x80 ? c : -1; }
int wctob(wint_t c) { return c < 0x80 ? (int)c : -1; }
unsigned long mbsrtowcs(int* d, const char** src, unsigned long n, mbstate_t* st) {
  const char* s = *src;
  unsigned long k = 0;
  mbstate_t tmp;
  if (!d && st) tmp = *st, st = &tmp;
  if (st && st->__count > 0 && st->__count < 4 && (!d || n)) {
    int wc;
    unsigned long r = mbrtowc(&wc, s, strnlen(s, 3) + 1, st);
    if (r + 2 <= 1) { errno = 84; if (d) *src = s; return (unsigned long)-1; }
    if (d) d[k] = wc;
    s += r;
    k++;
  }
  while (!d || k < n) {
    unsigned v;
    long r = __ftl_mbdec(&v, s, 8);
    if (r < 0) { errno = 84; if (d) *src = s; return (unsigned long)-1; }
    if (d) d[k] = (int)v;
    if (!r) { if (d) *src = 0; return k; }
    s += r;
    k++;
  }
  *src = s;
  return k;
}
unsigned long mbstowcs(int* d, const char* s, unsigned long n) { return mbsrtowcs(d, &s, n, 0); }
unsigned long wcsrtombs(char* d, const int** src, unsigned long n, mbstate_t* st) {
  return wcsnrtombs(d, src, (unsigned long)-1, n, st);
}
unsigned long wcstombs(char* d, const int* w, unsigned long n) { return wcsrtombs(d, &w, n, 0); }
unsigned long mbsnrtowcs(int* d, const char** src, unsigned long in, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  mbstate_t tmp;
  if (!d) tmp = *st, st = &tmp;
  const char* s = *src;
  unsigned long k = 0;
  while ((!d || k < n) && in) {
    int w;
    unsigned long r = mbrtowc(&w, s, in, st);
    if (r == (unsigned long)-1) { if (d) *src = s; return r; }
    if (r == (unsigned long)-2) { s += in; break; }
    if (d) d[k] = w;
    if (!r) { if (d) *src = 0; return k; }
    s += r, in -= r, k++;
  }
  if (d) *src = s;
  return k;
}
unsigned long wcsnrtombs(char* d, const int** src, unsigned long in, unsigned long n, mbstate_t* st) {
  const int* w = *src;
  unsigned long k = 0;
  for (; in && !(d && k == n); w++, in--) {
    char tmp[8];
    long r = __ftl_mbenc(tmp, (unsigned)*w);
    if (r < 0) { errno = 84; if (d) *src = w; return (unsigned long)-1; }
    if (!*w) { if (d) d[k] = 0, *src = 0; return k; }
    if (d && k + (unsigned long)r > n) break;
    if (d) for (long i = 0; i < r; i++) d[k + i] = tmp[i];
    k += (unsigned long)r;
  }
  if (d) *src = w;
  return k;
}
int wcwidth(int c) { return !c ? 0 : iswprint(c) ? 1 : -1; }
int wcswidth(const int* s, unsigned long n) {
  int k = 0;
  for (; n && *s; s++, n--) {
    int w = wcwidth(*s);
    if (w < 0) return -1;
    k += w;
  }
  return k;
}
unsigned long mbrtoc32(char32_t* pc, const char* s, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  if (s && n && (unsigned char)*s < 0x80 && !(st ? st : &own)->__count) return pc ? *pc = (char32_t)*s : 0, *s != 0;
  return mbrtowc((int*)pc, s, n, st ? st : &own);
}
unsigned long c32rtomb(char* s, char32_t c, mbstate_t* st) { return wcrtomb(s, (int)c, st); }
unsigned long mbrtoc8(char8_t* pc, const char* s, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  if (st->__count > 0x400) {
    if (pc) *pc = (char8_t)st->__value;
    st->__value >>= 8;
    if (--st->__count == 0x400) st->__count = 0;
    return (unsigned long)-3;
  }
  if (!s) return mbrtowc(0, 0, 0, st);
  int w;
  unsigned long r = mbrtowc(&w, s, n, st);
  if ((long)r < 0) return r;
  char b[8];
  long k = __ftl_mbenc(b, (unsigned)w);
  if (pc) *pc = (char8_t)b[0];
  if (k > 1) {
    st->__count = 0x400 + (int)k - 1;
    for (long i = k - 1; i; i--) st->__value = st->__value << 8 | (unsigned char)b[i];
  }
  return r;
}
unsigned long c8rtomb(char* s, char8_t c, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  if (!s) c = 0;
  int have = st->__count > 0x800 ? st->__count - 0x800 : 0, good;
  char b[4];
  for (int i = 0; i < have; i++) b[i] = (char)(st->__value >> 8 * i);
  b[have] = (char)c;
  unsigned cp;
  int k = __ftl_utf8_at(b, 0, have + 1, &cp, &good), lead = (unsigned char)b[0];
  if (!good && (k <= have || lead < 0xc2 || lead > 0xf4)) return errno = 84, (unsigned long)-1;
  if (!good) {
    st->__value = (have ? st->__value : 0) | (unsigned)c << 8 * have;
    st->__count = 0x801 + have;
    return 0;
  }
  st->__count = 0, st->__value = 0;
  return wcrtomb(s, (int)cp, st);
}
unsigned long mbrtoc16(char16_t* pc, const char* s, unsigned long n, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  if (st->__count == 0x100) {
    if (pc) *pc = (char16_t)st->__value;
    st->__count = 0, st->__value = 0;
    return (unsigned long)-3;
  }
  if (!s) return mbrtowc(0, 0, 0, st);
  int w;
  unsigned long r = mbrtowc(&w, s, n, st);
  if ((long)r < 0) return r;
  if (w >= 0x10000) {
    if (pc) *pc = (char16_t)(0xd800 + ((w - 0x10000) >> 10));
    st->__count = 0x100;
    st->__value = 0xdc00 + ((w - 0x10000) & 0x3ff);
  } else if (pc) *pc = (char16_t)w;
  return r;
}
unsigned long c16rtomb(char* s, char16_t c, mbstate_t* st) {
  static mbstate_t own;
  if (!st) st = &own;
  if (!s) return st->__count = 0, 1;
  unsigned v = c;
  if (st->__count == 0x200) {
    st->__count = 0;
    if (c < 0xdc00 || c >= 0xe000) { errno = 84; return (unsigned long)-1; }
    v = 0x10000 + ((st->__value - 0xd800) << 10) + (c - 0xdc00);
  } else if (c >= 0xd800 && c < 0xdc00) {
    st->__count = 0x200;
    st->__value = c;
    return 0;
  }
  return wcrtomb(s, (int)v, st);
}
static char* __ftl_wcs_narrow(char* buf, const int* s, long* skip) {
  long w = 0, n = 0;
  while (s[w] == ' ' || (s[w] >= '\t' && s[w] <= '\r')) w++;
  for (unsigned c = (unsigned)s[w]; c - '0' < 10 || (c | 32) - 'a' < 26 || (c && c < 0x80 && strchr(".+-()_", (int)c));
       c = (unsigned)s[w + ++n]) {}
  char* d = n < 512 ? buf : (char*)malloc((unsigned long)n + 1);
  if (!d) d = buf, n = 511;
  for (long i = 0; i < n; i++) d[i] = (char)s[w + i];
  d[n] = 0;
  *skip = w;
  return d;
}
static double __ftl_wcs_fp(const int* s, int** end, int f) {
  long w;
  char buf[512], *e, *t = __ftl_wcs_narrow(buf, s, &w);
  double v = f ? strtof(t, &e) : strtod(t, &e);
  if (end) *end = (int*)(e == t ? s : s + w + (e - t));
  if (t != buf) free(t);
  return v;
}
double wcstod(const int* s, int** end) { return __ftl_wcs_fp(s, end, 0); }
static unsigned long __ftl_wcs_int(const int* s, int** end, int base, int uns) {
  long w;
  char buf[512], *e, *t = __ftl_wcs_narrow(buf, s, &w);
  unsigned long v = uns ? strtoul(t, &e, base) : (unsigned long)strtol(t, &e, base);
  if (end) *end = (int*)(e == t ? s : s + w + (e - t));
  if (t != buf) free(t);
  return v;
}
long wcstol(const int* s, int** end, int base) { return (long)__ftl_wcs_int(s, end, base, 0); }
unsigned long wcstoul(const int* s, int** end, int base) { return __ftl_wcs_int(s, end, base, 1); }
float wcstof(const int* s, int** end) { return (float)__ftl_wcs_fp(s, end, 1); }
long double wcstold(const int* s, int** end) {
  long w;
  char buf[512], *e, *t = __ftl_wcs_narrow(buf, s, &w);
  long double v = strtold(t, &e);
  if (end) *end = (int*)(e == t ? s : s + w + (e - t));
  if (t != buf) free(t);
  return v;
}
long long wcstoll(const int* s, int** end, int base) { return wcstol(s, end, base); }
unsigned long long wcstoull(const int* s, int** end, int base) { return wcstoul(s, end, base); }
long wcstoimax(const int* s, int** end, int base) { return wcstol(s, end, base); }
unsigned long wcstoumax(const int* s, int** end, int base) { return wcstoul(s, end, base); }
int wcscoll(const int* a, const int* b) { return wcscmp(a, b); }
unsigned long wcsxfrm(int* d, const int* s, unsigned long n) {
  unsigned long len = 0;
  while (s[len]) len++;
  if (len < n) for (unsigned long i = 0; i <= len; i++) d[i] = s[i];
  return len;
}
unsigned long wcsspn(const int* s, const int* a) {
  unsigned long n = 0;
  for (; s[n]; n++) if (!wcschr(a, s[n])) break;
  return n;
}
unsigned long wcscspn(const int* s, const int* r) {
  unsigned long n = 0;
  for (; s[n]; n++) if (wcschr(r, s[n])) break;
  return n;
}
int* wcspbrk(const int* s, const int* a) { s += wcscspn(s, a); return *s ? (int*)s : 0; }
int* wcstok(int* s, const int* delim, int** save) {
  if (!s && !(s = *save)) { errno = 22; return 0; }
  s += wcsspn(s, delim);
  if (!*s) { *save = 0; return 0; }
  int* e = s + wcscspn(s, delim);
  if (*e) *e++ = 0;
  else e = 0;
  *save = e;
  return s;
}
int* wcsncat(int* d, const int* s, unsigned long n) {
  int* p = d + wcslen(d);
  unsigned long i = 0;
  for (; i < n && s[i]; i++) p[i] = s[i];
  p[i] = 0;
  return d;
}
int* wcsdup(const int* s) {
  unsigned long n = wcslen(s) + 1;
  int* d = (int*)malloc(n * 4);
  if (d) wmemcpy(d, s, n);
  return d;
}
unsigned long wcsnlen(const int* s, unsigned long m) { unsigned long n = 0; while (n < m && s[n]) n++; return n; }
int wmemcmp(const int* a, const int* b, unsigned long n) {
  for (unsigned long i = 0; i < n; i++) if (a[i] != b[i]) return (wchar_t)a[i] < (wchar_t)b[i] ? -1 : 1;
  return 0;
}
int* wmemchr(const int* s, int c, unsigned long n) {
  for (unsigned long i = 0; i < n; i++) if (s[i] == c) return (int*)(s + i);
  return 0;
}
int* wmemmove(int* d, const int* s, unsigned long n) { memmove(d, s, n * 4); return d; }
int* wmempcpy(int* d, const int* s, unsigned long n) { return wmemcpy(d, s, n) + n; }
int* wcpcpy(int* d, const int* s) { return wcscpy(d, s) + wcslen(s); }
int* wcpncpy(int* d, const int* s, unsigned long n) { return wcsncpy(d, s, n) + wcsnlen(s, n); }
int* wcschrnul(const int* s, int c) { while (*s && *s != c) s++; return (int*)s; }
int* wcswcs(const int* h, const int* n) { return wcsstr(h, n); }
unsigned long wcslcpy(int* d, const int* s, unsigned long n) {
  unsigned long len = wcslen(s), k = len < n ? len : n - 1;
  if (n) wmemcpy(d, s, k), d[k] = 0;
  return len;
}
unsigned long wcslcat(int* d, const int* s, unsigned long n) {
  unsigned long k = wcsnlen(d, n);
  return k + wcslcpy(d + k, s, n - k);
}
long long wcstoq(const int* s, int** end, int base) { return wcstol(s, end, base); }
unsigned long long wcstouq(const int* s, int** end, int base) { return wcstoul(s, end, base); }
int wcscoll_l(const int* a, const int* b, locale_t l) { return (void)l, wcscmp(a, b); }
unsigned long wcsxfrm_l(int* d, const int* s, unsigned long n, locale_t l) { return (void)l, wcsxfrm(d, s, n); }
int wcscasecmp_l(const int* a, const int* b, locale_t l) { return (void)l, wcscasecmp(a, b); }
int wcsncasecmp_l(const int* a, const int* b, unsigned long n, locale_t l) { return (void)l, wcsncasecmp(a, b, n); }
double wcstod_l(const int* s, int** end, locale_t l) { return (void)l, wcstod(s, end); }
float wcstof_l(const int* s, int** end, locale_t l) { return (void)l, wcstof(s, end); }
long wcstol_l(const int* s, int** end, int base, locale_t l) { return (void)l, wcstol(s, end, base); }
unsigned long wcstoul_l(const int* s, int** end, int base, locale_t l) { return (void)l, wcstoul(s, end, base); }
long long wcstoll_l(const int* s, int** end, int base, locale_t l) { return (void)l, wcstol(s, end, base); }
unsigned long long wcstoull_l(const int* s, int** end, int base, locale_t l) { return (void)l, wcstoul(s, end, base); }
int strfromd(char* s, unsigned long n, const char* f, double v) { return snprintf(s, n, f, v); }
int strfromf(char* s, unsigned long n, const char* f, float v) { return snprintf(s, n, f, (double)v); }
int strfroml(char* s, unsigned long n, const char* f, long double v) {
  char g[48];
  unsigned long k = strlen(f);
  if (!k || k > sizeof g - 2) return snprintf(s, n, f, (double)v);
  memcpy(g, f, k - 1);
  g[k - 1] = 'L';
  g[k] = f[k - 1];
  g[k + 1] = 0;
  return snprintf(s, n, g, v);
}
