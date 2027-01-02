// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if defined(__x86_64__)
unsigned long __ftl_wscan(const int* s, int c, int d, unsigned long n);
unsigned long __ftl_wcopy(int* d, const int* s, unsigned long n);
long __ftl_wcsdiff16(const int* a, const int* b);
unsigned long wcslen(const int* s) { return __ftl_wscan(s, 0, 0, ~0UL); }
unsigned long wcsnlen(const int* s, unsigned long m) { return __ftl_wscan(s, 0, 0, m); }
int* wcschr(const int* s, int c) { s += __ftl_wscan(s, c, 0, ~0UL); return *s == c ? (int*)s : 0; }
int* wmemchr(const int* s, int c, unsigned long n) { unsigned long i = __ftl_wscan(s, c, c, n); return i < n ? (int*)s + i : 0; }
int* wcscpy(int* d, const int* s) {
//@cuda
  unsigned long i = __builtin_ftl_device() ? 0 : __ftl_wcopy(d, s, 32);
//@else
  unsigned long i = __ftl_wcopy(d, s, 32);
//@end-cuda
  if (i == 32) return memcpy(d + i, s + i, wcslen(s + i) * 4 + 4), d;
  while ((d[i] = s[i])) i++;
  return d;
}
int* wcsncpy(int* d, const int* s, unsigned long n) {
//@cuda
  unsigned long i = __builtin_ftl_device() ? 0 : __ftl_wcopy(d, s, n < 32 ? n : 32);
//@else
  unsigned long i = __ftl_wcopy(d, s, n < 32 ? n : 32);
//@end-cuda
  if (i == 32) {
    unsigned long k = wcsnlen(s + i, n - i);
    memcpy(d + i, s + i, k * 4);
    i += k;
  }
  for (; i < n && s[i]; i++) d[i] = s[i];
  for (; i < n; i++) d[i] = 0;
  return d;
}
int wcscmp(const int* a, const int* b) {
  for (;; a++, b++) {
//@cuda
    while (!__builtin_ftl_device() && ((unsigned long)a & 4095) <= 4080 && ((unsigned long)b & 4095) <= 4080) {
//@else
    while (((unsigned long)a & 4095) <= 4080 && ((unsigned long)b & 4095) <= 4080) {
//@end-cuda
      long m = __ftl_wcsdiff16(a, b), k = m ? __builtin_ctz((unsigned)m) >> 2 : 4;
      a += k, b += k;
      if (m) break;
    }
    if (!*a || *a != *b) return (wchar_t)*a < (wchar_t)*b ? -1 : *a != *b;
  }
}
#else
unsigned long wcslen(const int* s) { unsigned long n = 0; while (s[n]) n++; return n; }
unsigned long wcsnlen(const int* s, unsigned long m) { unsigned long n = 0; while (n < m && s[n]) n++; return n; }
int* wcschr(const int* s, int c) { for (;; s++) { if (*s == c) return (int*)s; if (!*s) return 0; } }
int* wmemchr(const int* s, int c, unsigned long n) {
#if defined(__aarch64__)
  const unsigned* e = (const unsigned*)s + n;
  const unsigned* p = __ftl_find_u32((const unsigned*)s, e, (unsigned)c);
  return p == e ? 0 : (int*)p;
#endif
  for (unsigned long i = 0; i < n; i++) if (s[i] == c) return (int*)(s + i);
  return 0;
}
int* wcscpy(int* d, const int* s) { long i = 0; while ((d[i] = s[i])) i++; return d; }
int* wcsncpy(int* d, const int* s, unsigned long n) { unsigned long i = 0; for (; i < n && s[i]; i++) d[i] = s[i]; for (; i < n; i++) d[i] = 0; return d; }
int wcscmp(const int* a, const int* b) { while (*a && *a == *b) { a++; b++; } return (wchar_t)*a < (wchar_t)*b ? -1 : *a != *b; }
#endif
int* wcscat(int* d, const int* s) { wcscpy(d + wcslen(d), s); return d; }
int wcsncmp(const int* a, const int* b, unsigned long n) { for (; n; n--, a++, b++) { if (*a != *b) return (wchar_t)*a < (wchar_t)*b ? -1 : 1; if (!*a) return 0; } return 0; }
int* wcsrchr(const int* s, int c) { const int* r = 0; for (;; s++) { if (*s == c) r = s; if (!*s) return (int*)r; } }
int* wcsstr(const int* h, const int* n) {
  long m = (long)wcslen(n), b = m * 4, w = m > 64 ? m : 64;
  if (!m) return (int*)h;
  while (!((const char*)n)[b - 1]) b--;
  for (;;) {
    long k = (long)wcsnlen(h, (unsigned long)(w + m));
    for (long i = -1; (i = __ftl_find_raw((const char*)h, k * 4, (const char*)n, b, i + 1)) >= 0;)
      if (!(i & 3) && h[i / 4 + m - 1] == n[m - 1]) return (int*)h + i / 4;
    if (k < w + m) return 0;
    h += w + 1;
    if (w < (1L << 20)) w *= 2;
  }
}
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
    case 1: return iswalnum(c);   case 2: return iswalpha(c);   case 3: return iswblank(c);
    case 4: return iswcntrl(c);   case 5: return iswdigit(c);   case 6: return iswgraph(c);
    case 7: return iswlower(c);   case 8: return iswprint(c);   case 9: return iswpunct(c);
    case 10: return iswspace(c);  case 11: return iswupper(c);  case 12: return iswxdigit(c);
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
  if (!s || !*s) return 0;
  unsigned v;
  long r = __ftl_mbdec(&v, s, n);
  if (r < 0) { errno = 84; return -1; }
  return (int)r;
}
int mbtowc(int* pwc, const char* s, unsigned long n) {
  if (!s) return 0;
  if (!*s) {
    if (pwc) *pwc = 0;
    return 0;
  }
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
static unsigned __ftl_wcw_nib(const unsigned* w, unsigned* i) {
  unsigned v = 0, s = 0, x;
  do x = w[*i >> 3] >> (*i & 7) * 4, ++*i, v |= (x & 7) << s, s += 3; while (x & 8);
  return v;
}
int wcwidth(int c) {
  static const unsigned __ftl_wcw_index[75] = {
    0x0, 0x2e001d, 0x389037, 0x430050, 0x4c986a, 0x500880, 0x527095, 0x55e0ab, 0x5878bf,
    0x5b20d5, 0x5e50ec, 0x625102, 0x65e917, 0x69e92e, 0x6e5945, 0x74615c, 0x7a4973, 0x82d18b,
    0x9301a5, 0xa001c0, 0xbea1dc, 0xc999f5, 0xd31a0d, 0xdba225, 0xe5ea3d, 0xfaea56, 0x103a26f,
    0x132a290, 0x1394aaa, 0x1696ac6, 0x174d2e0, 0x1898af7, 0x5380313, 0x547932d, 0x5519b48, 0x5580b60,
    0x6bfe37a, 0x7ee7b98, 0x7fb0baf, 0x80403c8, 0x81c03e6, 0x82ddc03, 0x847a422, 0x851fc3a, 0x867d459,
    0x8800478, 0x8896491, 0x891fcac, 0x89954c4, 0x8a204da, 0x8aef4f3, 0x8b9350c, 0x8ca2526, 0x8d4bd40,
    0x8e5a559, 0x8eb556e, 0x8fd8587, 0xb5685af, 0xb7f25cc, 0xd8005e4, 0xde4e5fc, 0xe922e1a, 0xea86e38,
    0xed50e54, 0xf04866b, 0xf3f8688, 0xf71a6a5, 0xf7326b7, 0xf858ed2, 0xf9336ec, 0xfabdf09, 0xfbf6724,
    0xfd4073f, 0x15370759, 0x191d877c};
  static const unsigned __ftl_wcw_runs[485] = {
    0x5ff3e300, 0xdf4e8848, 0xf33b14b1, 0x01ab0703, 0xabb61e88, 0x9b12bb01, 0x5c001f13, 0x04141404, 0x3b31df73,
    0x41a1881a, 0x882c2f80, 0x1866ac01, 0x8b341185, 0xf8001802, 0x5cc133a1, 0x2dc1d71a, 0x80013f18, 0x2418431c,
    0xc07f1344, 0x0071321c, 0xb01ff45f, 0xf2d87051, 0x03bc3f42, 0x02872804, 0xec15861c, 0x14b01b01, 0x01bb011b,
    0x12b2703f, 0xb1332800, 0x77701811, 0x311c01b3, 0x01301c81, 0xb33b0710, 0x3f01bb11, 0xb01b01b0, 0x1c030011,
    0x01310331, 0x63002302, 0x1586702b, 0x1019701c, 0x01f04f07, 0xb03f01bb, 0x00012f01, 0x71003428, 0xe7130180,
    0x6b131181, 0xb0003546, 0x1b014b01, 0x03f01bb1, 0x0012f01b, 0xb1334018, 0x06301811, 0x1c01b371, 0x919b1301,
    0x23b07001, 0x1b22b01f, 0x1b21b070, 0x836b21f2, 0x01f21b01, 0x7571301c, 0x0041af1d, 0x1f04b01c, 0x18b01bf0,
    0x02b24001, 0x63300320, 0x711f0310, 0x5b131181, 0xf05f0586, 0x5b01bf01, 0x180012f0, 0x1b0002f0, 0x1b631180,
    0x311801b5, 0x1b1f05b1, 0x01f05f10, 0x332812cc, 0xb01c01f0, 0xb1317831, 0x01b0001d, 0x01cb219b, 0x23f1704f,
    0x321c3300, 0x54b03000, 0x81b1f15b, 0x33618038, 0xb4c6f748, 0x002f0701, 0x580701cb, 0xf1718180, 0x03600702,
    0x83f2b15b, 0x401dc11c, 0xab07b040, 0x4441d032, 0x0031a2c1, 0xb048034b, 0xec4c6f03, 0x18145432, 0x28011cc1,
    0x06c31882, 0x7c038118, 0x74702cb0, 0x01bf38a1, 0xb04cf2bf, 0xb0703f12, 0x2b02cf12, 0x12b028f1, 0x12b0703f,
    0xb03cf07f, 0x20149f12, 0x51db21ef, 0x013b15bb, 0x5cf259ef, 0x18721986, 0x181f119c, 0xf1b31198, 0x31001f06,
    0x6413a81b, 0x01a18048, 0x55b1304c, 0x5b45c55b, 0x12c65cf5, 0xbb470298, 0x001ff194, 0x831f1282, 0x73323801,
    0xa2f12db2, 0x1db32eb1, 0x13cc25f5, 0x3c813018, 0x40003640, 0x93871800, 0x55b00131, 0xe017b55b, 0x88306833,
    0x2c044403, 0x81dc25b0, 0x81005f01, 0x24118328, 0x1c1403c8, 0x8871b240, 0xf2311873, 0xdf63eb27, 0x42075f12,
    0x8028641c, 0x84711c03, 0x9bb7f1c8, 0x2bb13b12, 0x704b13b1, 0xff070070, 0x7f03af11, 0xf03b17b0, 0x4f01f119,
    0x11cb45c0, 0x03438c40, 0xdf11b190, 0x28f26f01, 0x1e34801e, 0x8da318eb, 0xbfa16e13, 0x01a01e31, 0xc5f3839f,
    0xae139ee2, 0x01b39a11, 0x019e02de, 0x8e14a06e, 0x04a12e11, 0xe01ae02e, 0xa02a0613, 0x12a03e01, 0x029e01ea,
    0xe0622a06, 0xa01ca23e, 0xe16dde07, 0xfb02a039, 0xc8028b11, 0xef41b22d, 0xcb174702, 0x001d1b63, 0x03f181bf,
    0x3f03f03f, 0xf03f03f0, 0x3f003f03, 0x392495fb, 0xb31b8203, 0x3933ad21, 0x28230792, 0x131ad207, 0x431cc210,
    0xd20035a2, 0x1ab2031b, 0x035f21a3, 0x23799dc2, 0xeb1836e2, 0x32fc2b2d, 0x81288194, 0xdf73b158, 0x0701b41c,
    0x01882f2f, 0xcc02801c, 0xb2302c11, 0xa873cb55, 0x056b7314, 0x2b806c29, 0x1b1a1cc7, 0x0233c61a, 0x31803882,
    0xf018b118, 0x1cf03c35, 0x11852cc0, 0x1c183118, 0x5b170480, 0x39c02881, 0x2c118240, 0x8c2f7041, 0x19304811,
    0x3b13b13b, 0x03f03f18, 0x07ac33eb, 0x13028018, 0xdecb255b, 0x32e01b32, 0x88b36803, 0xdd6a88a4, 0x31d92135,
    0x2f1b3f4d, 0xf01cb044, 0xb01b0702, 0xf1f7ef01, 0x63bb13be, 0x1f1883f7, 0x1f053192, 0x2a2034a2, 0x2f333203,
    0x00118bf0, 0xfb1bf203, 0x13b13b25, 0x6221f13b, 0x20193f03, 0xdb06b11b, 0x1b019f01, 0x497b17f0, 0xf31f47df,
    0xf05cb22e, 0x2ec5e726, 0x1ef28930, 0x001e38f2, 0x82ab31df, 0x2b841fb1, 0x01fb0434, 0x597b32af, 0x55b119fb,
    0x32ab32ab, 0xa3ab72cb, 0xf07f06b1, 0x05f01b03, 0x1b03f07f, 0x82bbf18a, 0x4b191bb1, 0x2db03b2f, 0x3b18c4f0,
    0xb02eb071, 0x01bf1721, 0x5f4f74cb, 0xf41b019f, 0x741df228, 0xab33cb7f, 0x0322fc11, 0x2b304310, 0x11ef01f0,
    0x4f003320, 0xf48b64f6, 0xb3312ac3, 0xf23bb186, 0xb41df11e, 0xf1b2b61d, 0xe4cf19f3, 0x9f1c39f6, 0x7332d863,
    0x1ff4cd5b, 0x71002db0, 0x2019a1b1, 0xa1b872cb, 0x1982d4f1, 0x1eb4d2b3, 0x0181bf2b, 0xf1e3b804, 0x1801f833,
    0x8c201871, 0x03c11833, 0x1cf17193, 0xa82055b6, 0x9b037442, 0x1f029c71, 0x83a81018, 0xb0183581, 0x1a1ab018,
    0x21e8019b, 0x03814018, 0x3f7d3018, 0x7f02b070, 0x02fc55f0, 0x55b4371c, 0x14b01b10, 0x001bb11b, 0x2f01b03f,
    0x2b01c100, 0x711f11b1, 0x6013f475, 0x29a34023, 0x421873c8, 0xf0401af0, 0x4539c3d1, 0x2b141280, 0x982cd5b7,
    0x41281333, 0x93011dc1, 0x018739c4, 0x5b1a2b14, 0x2dc2a6f5, 0x04518040, 0xf6d5b51b, 0x3182011d, 0x81bf3344,
    0x4182fc2f, 0x59f1cb71, 0xb1714b1b, 0x1fb01b04, 0x041011b0, 0x181f0028, 0x14b18d5b, 0x101332d8, 0x43a2b028,
    0x1852c819, 0x54730483, 0x1c2f8218, 0xcf1c4f14, 0xf3ed5b64, 0x0362b804, 0x193b0450, 0x128b21ef, 0x464032d0,
    0x19831401, 0xb801b03f, 0x03002352, 0x04600310, 0x03b55b73, 0x02af001b, 0x40180310, 0x4ed5b670, 0x062b119c,
    0x42a807f1, 0xf0401823, 0xe701ad1b, 0xdf1c39b1, 0x6ff1cd79, 0xcab1a2f0, 0x69f599b1, 0x818b881c, 0xd931e382,
    0xf84cbf7e, 0x64bcf28e, 0xf35b01ff, 0xfb55b058, 0x81974011, 0xb197f638, 0x1af03f05, 0x1adf19f4, 0xdf1cc5df,
    0x63cb0034, 0x327f6f30, 0x3121a300, 0x1bfef21d, 0x32bad273, 0xce318259, 0x2033229b, 0x00312036, 0x21e34ca2,
    0x13223c30, 0x3321d302, 0x8b369b27, 0x6f46df4c, 0x015b64f2, 0x9bb33414, 0x0135d019, 0x7ab1832e, 0x191fbb7b,
    0x23f812bf, 0x86181f4c, 0x2c3ef31f, 0x1f972498, 0x1ab1b1ab, 0xf185bf1b, 0x5af28e1c, 0x11b04bf0, 0x02b11b17,
    0x03f0706b, 0x012b048f, 0xeb03f04b, 0x02f02b01, 0xdab03f27, 0x812aab12, 0x9286e4b9, 0xf0780486, 0x003401e3,
    0x299f31e0, 0xac3b51ff, 0x28003603, 0x10036013, 0xfb434003, 0xf3000483, 0x6022ef1d, 0x1b35b13f, 0x301f84ff,
    0x5b32e828, 0x1e879f74, 0xf1bcd5b3, 0x01b02b03, 0x11caf07f, 0xa858364c, 0xb35b3764, 0x4ab1ca81, 0x893ef19b,
    0x01df02b3, 0xb071701b, 0x70702b05, 0x70707375, 0x701b01f0, 0x70707071, 0x1701b070, 0x2b03f02b, 0x5b0702b0,
    0x01f418f0, 0x6b18f02f, 0x02a49d1b, 0xb6ab32bf, 0xa07f17f1, 0x92af0307, 0x1a018fa1, 0xa6f19f19, 0xb21c321d,
    0x63182335, 0x0521d312, 0xa4822b93, 0x618d6186, 0x2a5a6a2d, 0x01e286a4, 0x60618e1e, 0xe7e1a2fa, 0x19a2f636,
    0x6e11da00, 0xa1ac5ba0, 0x03a18d38, 0x3321a21e, 0xa2315e32, 0x7bf23182, 0x1b255ff3, 0xb1e30233, 0x5b73cb36,
    0x1fb72cb5, 0x6a19d1b1, 0xf861965e, 0x7b1b5ab2, 0x82231c21, 0x035d2631, 0x31d27362, 0x82631823, 0x0199f631,
    0xd5b4c3bf, 0xbbbf2288, 0xf923f31a, 0xbd253188, 0xba892133, 0xce821d31, 0xdd21e31e, 0x24ec9319, 0xfc9318bd,
    0x319d9a22, 0x0189bf24, 0x2dde9a83, 0xbf03d300, 0xdf01ff31, 0x1ff89f33, 0xb17ffffb, 0x0017ffff,
  };
  static const unsigned char __ftl_wcw_blocks[256] = {
    0x40, 0x55, 0x55, 0x43, 0x45, 0x00, 0x10, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0xf2, 0x01, 0x00, 0x55, 0x55, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xd5, 0x55, 0x00,
    0x00, 0x45, 0x55, 0x14, 0x50, 0x15, 0x00, 0x40, 0x55, 0x55, 0x55, 0x40, 0x15, 0x00, 0x01, 0x2a,
    0x80, 0x08, 0xa8, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0x0a, 0x55, 0x00, 0x15, 0x10, 0x00, 0x00, 0x10, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa,
    0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0xaa, 0x0a, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55,
    0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0xaa, 0x22, 0x10, 0x55, 0x05, 0x10, 0x00};
  unsigned u = (unsigned)c, g = 0;
  if (u < 0x80) return u - 0x20 < 0x5F ? 1 : u ? -1 : 0;
  if (u > 0x10FFFF || (u >= 0x80 && !__ftl_utf8_loc)) return -1;
  if (u < 0x10000) {
    unsigned k = __ftl_wcw_blocks[u >> 8] >> (u >> 6 & 3) * 2 & 3;
    if (k) return k == 3 ? 0 : (int)k;
  }
  for (unsigned hi = 75, m; hi - g > 1;) m = (g + hi) / 2, __ftl_wcw_index[m] >> 11 <= u ? (g = m) : (hi = m);
  unsigned p = __ftl_wcw_index[g] >> 11, i = (__ftl_wcw_index[g] & 2047) * 2;
  for (;;) {
    unsigned t = __ftl_wcw_nib(__ftl_wcw_runs, &i);
    if (u < (p += t >> 2)) return 1;
    if (u <= (p += __ftl_wcw_nib(__ftl_wcw_runs, &i))) return (t & 3) == 3 ? -1 : (int)(t & 3);
    p++;
  }
}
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
  int* p = d;
  while (p - d < 8 && *p) p++;
  if (p - d == 8) p += wcslen(p);
  if (n <= 8) {
    while (n-- && *s) *p++ = *s++;
  } else {
    const unsigned long k = wcsnlen(s, n);
    wmemcpy(p, s, k);
    p += k;
  }
  *p = 0;
  return d;
}
int* wcsdup(const int* s) {
  unsigned long n = wcslen(s) + 1;
  int* d = (int*)malloc(n * 4);
  if (d) wmemcpy(d, s, n);
  return d;
}
int wmemcmp(const int* a, const int* b, unsigned long n) {
  unsigned long i = (unsigned long)__ftl_mismatch((const char*)a, (const char*)b, (long)n * 4) / 4;
  return i == n ? 0 : (wchar_t)a[i] < (wchar_t)b[i] ? -1 : 1;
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
int iswalnum_l(wint_t c, locale_t l) { return (void)l, iswalnum(c); }
int iswalpha_l(wint_t c, locale_t l) { return (void)l, iswalpha(c); }
int iswblank_l(wint_t c, locale_t l) { return (void)l, iswblank(c); }
int iswcntrl_l(wint_t c, locale_t l) { return (void)l, iswcntrl(c); }
int iswdigit_l(wint_t c, locale_t l) { return (void)l, iswdigit(c); }
int iswgraph_l(wint_t c, locale_t l) { return (void)l, iswgraph(c); }
int iswlower_l(wint_t c, locale_t l) { return (void)l, iswlower(c); }
int iswprint_l(wint_t c, locale_t l) { return (void)l, iswprint(c); }
int iswpunct_l(wint_t c, locale_t l) { return (void)l, iswpunct(c); }
int iswspace_l(wint_t c, locale_t l) { return (void)l, iswspace(c); }
int iswupper_l(wint_t c, locale_t l) { return (void)l, iswupper(c); }
int iswxdigit_l(wint_t c, locale_t l) { return (void)l, iswxdigit(c); }
wint_t towlower_l(wint_t c, locale_t l) { return (void)l, towlower(c); }
wint_t towupper_l(wint_t c, locale_t l) { return (void)l, towupper(c); }
wctype_t wctype_l(const char* name, locale_t l) { return (void)l, wctype(name); }
int iswctype_l(wint_t c, wctype_t t, locale_t l) { return (void)l, iswctype(c, t); }
wctrans_t wctrans_l(const char* name, locale_t l) { return (void)l, wctrans(name); }
wint_t towctrans_l(wint_t c, wctrans_t t, locale_t l) { return (void)l, towctrans(c, t); }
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
