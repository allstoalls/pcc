// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

unsigned long strnlen(const char* s, unsigned long n);
long __ftl_strdiff16(const char* a, const char* b);
long __ftl_strdiff32(const char* a, const char* b);
__attribute__((noinline, pure)) int __ftl_strcmp_rest(const char* a, const char* b);
__attribute__((pure)) int strcmp(const char* a, const char* b) {
  int x, y;
#define __FTL_STRCMP_BYTE(k) if (x = (unsigned char)a[k], y = (unsigned char)b[k], !x || x != y) return x - y;
#if defined(__aarch64__)
  __FTL_STRCMP_BYTE(0) __FTL_STRCMP_BYTE(1)
  return __ftl_strcmp_rest(a, b);
#else
  __FTL_STRCMP_BYTE(0) __FTL_STRCMP_BYTE(1) __FTL_STRCMP_BYTE(2) __FTL_STRCMP_BYTE(3)
  __FTL_STRCMP_BYTE(4) __FTL_STRCMP_BYTE(5) __FTL_STRCMP_BYTE(6) __FTL_STRCMP_BYTE(7)
  return __ftl_strcmp_rest(a + 8, b + 8);
#endif
}
#if !defined(__aarch64__)
__attribute__((noinline, pure)) int __ftl_strcmp_rest(const char* a, const char* b) {
  for (;;)
//@cuda
    if (!__builtin_ftl_device() && (__builtin_ftl_isa() & 256) && ((unsigned long)a & 4095) <= 4064 && ((unsigned long)b & 4095) <= 4064) {
//@else
    if ((__builtin_ftl_isa() & 256) && ((unsigned long)a & 4095) <= 4064 && ((unsigned long)b & 4095) <= 4064) {
//@end-cuda
      long m = __ftl_strdiff32(a, b);
      if (m) {
        unsigned k = (unsigned)__builtin_ctz((unsigned)m);
        return (unsigned char)a[k] - (unsigned char)b[k];
      }
      a += 32, b += 32;
//@cuda
    } else if (!__builtin_ftl_device() && (((unsigned long)a | (unsigned long)b) & 4095) <= 4080) {
//@else
    } else if ((((unsigned long)a | (unsigned long)b) & 4095) <= 4080) {
//@end-cuda
      long m = __ftl_strdiff16(a, b);
      if (m) {
        unsigned k = (unsigned)__builtin_ctz((unsigned)m);
        return (unsigned char)a[k] - (unsigned char)b[k];
      }
      a += 16, b += 16;
    } else {
      if (!*a || *a != *b) return (unsigned char)*a - (unsigned char)*b;
      a++, b++;
    }
}
__attribute__((noinline, pure)) int strncmp(const char* a, const char* b, unsigned long n) {
  while (n) {
//@cuda
    if (!__builtin_ftl_device() && (((unsigned long)a | (unsigned long)b) & 4095) <= 4080) {
//@else
    if ((((unsigned long)a | (unsigned long)b) & 4095) <= 4080) {
//@end-cuda
      long m = __ftl_strdiff16(a, b);
      if (m) {
        unsigned long k = (unsigned long)__builtin_ctz((unsigned)m);
        return k < n ? (unsigned char)a[k] - (unsigned char)b[k] : 0;
      }
      if (n <= 16) return 0;
      a += 16, b += 16, n -= 16;
    } else {
      if (!*a || *a != *b) return (unsigned char)*a - (unsigned char)*b;
      a++, b++, n--;
    }
  }
  return 0;
}
#endif
char* stpcpy(char* d, const char* s) {
  unsigned long k = strlen(s);
  memcpy(d, s, k + 1);
  return d + k;
}
char* strcpy(char* d, const char* s) {
  stpcpy(d, s);
  return d;
}
char* strcat(char* d, const char* s) {
  memcpy(d + strlen(d), s, (unsigned long)strlen(s) + 1);
  return d;
}
char* stpncpy(char* d, const char* s, unsigned long n) {
  unsigned long k = strnlen(s, n);
  memcpy(d, s, k);
  memset(d + k, 0, n - k);
  return d + k;
}
char* strncpy(char* d, const char* s, unsigned long n) {
  stpncpy(d, s, n);
  return d;
}
char* strncat(char* d, const char* s, unsigned long n) {
  char* e = d + strlen(d);
  unsigned long k = strnlen(s, n);
  memcpy(e, s, k);
  e[k] = 0;
  return d;
}
__attribute__((noinline)) char* strchrnul(const char* s, int c);
__attribute__((pure)) char* strchr(const char* s, int c) {
  char* r = strchrnul(s, c);
  return *r == (char)c ? r : 0;
}
__attribute__((noinline)) char* strrchr(const char* s, int c);
char* strstr(const char* h, const char* n) {
  if (!n[0]) return (char*)h;
  if (!n[1]) return strchr(h, n[0]);
  long nn = (long)strlen(n), w = nn > 64 ? nn : 64;
  for (;;) {
    long k = (long)strnlen(h, (unsigned long)(w + nn));
    long i = __ftl_find_raw(h, k, n, nn, 0);
    if (i >= 0) return (char*)h + i;
    if (k < w + nn) return 0;
    h += w + 1;
    if (w < (1L << 20)) w *= 2;
  }
}
void* memmem(const void* h, unsigned long hn, const void* n, unsigned long nn) {
  long i = __ftl_find_raw((const char*)h, (long)hn, (const char*)n, (long)nn, 0);
  return i < 0 ? 0 : (char*)h + i;
}
__attribute__((noinline)) unsigned long __ftl_span(const char* s, const char* a, int in);
unsigned long strspn(const char* s, const char* a) { return __ftl_span(s, a, 1); }
unsigned long strcspn(const char* s, const char* a) { return __ftl_span(s, a, 0); }
char* strpbrk(const char* s, const char* a) {
  s += __ftl_span(s, a, 0);
  return *s ? (char*)s : 0;
}
__thread char* __ftl_strtok_save;
char* strtok_r(char* s, const char* delim, char** save) {
  if (!s) s = *save;
  if (!s) return 0;
  s += strspn(s, delim);
  if (!*s) {
    *save = s;
    return 0;
  }
  char* e = s + strcspn(s, delim);
  if (*e) *e++ = 0;
  *save = e;
  return s;
}
char* strtok(char* s, const char* delim) { return strtok_r(s, delim, &__ftl_strtok_save); }
char* strdup(const char* s) {
  long n = strlen(s);
  char* d = (char*)malloc((unsigned long)n + 1);
  if (!d) return 0;
  memcpy(d, s, (unsigned long)n + 1);
  return d;
}
char* strndup(const char* s, unsigned long n) {
  unsigned long k = strnlen(s, n);
  char* d = (char*)malloc(k + 1);
  if (!d) return 0;
  memcpy(d, s, k);
  d[k] = 0;
  return d;
}
#if defined(__aarch64__)
int __ftl_cmp_diff(const unsigned char* x, const unsigned char* y, unsigned long d) {
  long k = __builtin_ctzll(d) >> 3;
  return x[k] < y[k] ? -1 : 1;
}
#define __FTL_CMP_DIFF2(x, y, d, n) (n == 3 ? (int)x[2] - (int)y[2] : __ftl_cmp_diff(x + n - 2, y + n - 2, d))
#else
int __ftl_cmp_diff(const unsigned char* x, const unsigned char* y, unsigned long d) {
  long k = __builtin_ctzll(d) >> 3;
  return (int)x[k] - (int)y[k];
}
#define __FTL_CMP_DIFF2(x, y, d, n) __ftl_cmp_diff(x + n - 2, y + n - 2, d)
#endif
__attribute__((pure)) int memcmp(const void* a, const void* b, unsigned long n) {
  const unsigned char* x = (const unsigned char*)a;
  const unsigned char* y = (const unsigned char*)b;
//@cuda
  if (__builtin_ftl_device() && (((unsigned long)x | (unsigned long)y | n) & 7)) {
    for (; n; n--, x++, y++)
      if (*x != *y) return (int)*x - (int)*y;
    return 0;
  }
//@end-cuda
  if (n >= 8) {
    unsigned long d = *(const unsigned long*)x ^ *(const unsigned long*)y;
    if (d) return __ftl_cmp_diff(x, y, d);
#if defined(__aarch64__)
    if (n >= 48) {
      unsigned long k = (unsigned long)__ftl_mismatch32((const char*)x, (const char*)y, (long)n);
      return k == n ? 0 : x[k] < y[k] ? -1 : 1;
    }
#else
    if (n >= 64 && (__builtin_ftl_isa() & 256)) return __ftl_cmp_bytes_long((const char*)x, (long)n, (const char*)y, (long)n);
#endif
    unsigned long i = 8;
    for (; i + 8 < n; i += 8) {
      d = *(const unsigned long*)(x + i) ^ *(const unsigned long*)(y + i);
      if (d) return __ftl_cmp_diff(x + i, y + i, d);
    }
    d = *(const unsigned long*)(x + n - 8) ^ *(const unsigned long*)(y + n - 8);
    return d ? __ftl_cmp_diff(x + n - 8, y + n - 8, d) : 0;
  }
  if (n >= 4) {
    unsigned long d = *(const unsigned*)x ^ *(const unsigned*)y;
    if (d) return __ftl_cmp_diff(x, y, d);
    d = *(const unsigned*)(x + n - 4) ^ *(const unsigned*)(y + n - 4);
    return d ? __ftl_cmp_diff(x + n - 4, y + n - 4, d) : 0;
  }
  if (n >= 2) {
    unsigned long d = (unsigned long)(*(const unsigned short*)x ^ *(const unsigned short*)y);
    if (d) return __ftl_cmp_diff(x, y, d);
    d = (unsigned long)(*(const unsigned short*)(x + n - 2) ^ *(const unsigned short*)(y + n - 2));
    return d ? __FTL_CMP_DIFF2(x, y, d, n) : 0;
  }
  return n ? (int)x[0] - (int)y[0] : 0;
}
void* memmove(void* d, const void* s, unsigned long n) {
  char* a = (char*)d;
  const char* b = (const char*)s;
  if ((unsigned long)(a - b) >= n)
    for (unsigned long i = 0; i < n; i++) a[i] = b[i];
  else
    while (n--) a[n] = b[n];
  return d;
}
struct __ftl_exit_rec { void (*f)(void); long seq; };
struct __ftl_exit_rec* __ftl_atexit_recs;
struct __ftl_exit_rec* __ftl_qexit_recs;
int __ftl_atexit_n;
int __ftl_atexit_cap;
int __ftl_qexit_n;
int __ftl_qexit_cap;
static int __ftl_exit_mu;
static int __ftl_exit_push(struct __ftl_exit_rec** recs, int* n, int* cap, void (*f)(void), long seq) {
  int locked = __builtin_ftl_threads_used() && __ftl_threaded, e = 0;
  if (locked) __ftl_mutex_lock(&__ftl_exit_mu);
  if (*n == *cap) {
    int c = *cap ? 2 * *cap : 32;
    struct __ftl_exit_rec* r = (struct __ftl_exit_rec*)realloc(*recs, (unsigned long)c * sizeof *r);
    if (r) *recs = r, *cap = c;
    else e = -1;
  }
  if (!e) (*recs)[*n].f = f, (*recs)[(*n)++].seq = seq;
  if (locked) __ftl_mutex_unlock(&__ftl_exit_mu);
  return e;
}
__attribute__((noinline)) static int __ftl_run_atexit_from(long k) {
  long *p = __ftl_static_seq_p, s = p ? *p : 0;
  do __ftl_atexit_recs[--__ftl_atexit_n].f();
  while (__ftl_atexit_n > 0 && __ftl_atexit_recs[__ftl_atexit_n - 1].seq >= k && (!p || *p == s));
  return p && *p != s;
}
int __ftl_run_atexit_after(long k) {
  return __ftl_atexit_n > 0 && __ftl_atexit_recs[__ftl_atexit_n - 1].seq >= k && __ftl_run_atexit_from(k);
}
void __ftl_run_atexit(void) { __ftl_run_atexit_after(0); }
int atexit(void (*f)(void)) {
  if (__ftl_exit_push(&__ftl_atexit_recs, &__ftl_atexit_n, &__ftl_atexit_cap, f,
                      __ftl_static_seq_p ? *__ftl_static_seq_p : 0))
    return -1;
  __ftl_atexit_hook = __ftl_run_atexit;
  return 0;
}
int at_quick_exit(void (*f)(void)) { return __ftl_exit_push(&__ftl_qexit_recs, &__ftl_qexit_n, &__ftl_qexit_cap, f, 0); }
void quick_exit(int code) {
  while (__ftl_qexit_n > 0) __ftl_qexit_recs[--__ftl_qexit_n].f();
  __builtin_syscall(__FTL_NR_exit_group, code);
}
void _Exit(int code);
void _exit(int code);
typedef int sig_atomic_t;
typedef void (*__sighandler_t)(int);
typedef void (*sighandler_t)(int);
typedef void (*sig_t)(int);
__sighandler_t __ftl_sig_handlers[65];
int __ftl_sig_flags[65];
void __ftl_sig_dispatch(int sig, void* info, void* uc);
long __ftl_sig_tramp(long which);
long __ftl_sig_set(int sig, __sighandler_t h, int flags, unsigned long mask, unsigned long* old_kernel, int* old_flags, unsigned long* old_mask);
__sighandler_t __ftl_sig_seen(int sig, unsigned long kernel, __sighandler_t installed) {
  return kernel == 0 ? SIG_DFL : kernel == 1 ? SIG_IGN : installed;
}
__sighandler_t signal(int sig, __sighandler_t h) {
  __sighandler_t prev = sig >= 1 && sig <= 64 ? __ftl_sig_handlers[sig] : SIG_ERR;
  unsigned long old;
  long r = __ftl_sig_set(sig, h, 0x10000000, 0, &old, 0, 0);
  if (r < 0) {
    errno = 22;
    return SIG_ERR;
  }
  return __ftl_sig_seen(sig, old, prev);
}
int getpid(void);
int raise(int sig);
long write(int fd, const void* p, unsigned long n);
long read(int fd, void* p, unsigned long n);
unsigned int sleep(unsigned int s);
struct lconv { char* decimal_point; char* thousands_sep; char* grouping; char* int_curr_symbol; char* currency_symbol;
               char* mon_decimal_point; char* mon_thousands_sep; char* mon_grouping; char* positive_sign; char* negative_sign;
               char int_frac_digits; char frac_digits; char p_cs_precedes; char p_sep_by_space; char n_cs_precedes;
               char n_sep_by_space; char p_sign_posn; char n_sign_posn;
               char int_p_cs_precedes, int_p_sep_by_space, int_n_cs_precedes, int_n_sep_by_space, int_p_sign_posn,
                   int_n_sign_posn; };
struct lconv __ftl_lconv;
int __ftl_utf8_loc;
int __ftl_env_utf8(void) {
  const char* v = getenv("LC_ALL");
  if (!v || !*v) v = getenv("LC_CTYPE");
  if (!v || !*v) v = getenv("LANG");
  v = v ? strchr(v, '.') : 0;
  return v && !strncasecmp(v + 1, "utf", 3) && v[v[4] == '-' ? 5 : 4] == '8';
}
void __ftl_set_ctype(int utf8) {
  __ftl_utf8_loc = utf8;
  if (utf8) __ftl_mbtext = 1;
}
char* setlocale(int cat, const char* loc) {
  if (!loc) return (char*)(__ftl_utf8_loc ? "C.UTF-8" : "C");
  if (!*loc && __ftl_env_utf8()) loc = "C.UTF-8";
  if (!strcmp(loc, "C.UTF-8") || !strcmp(loc, "C.utf8")) {
    if (cat == 6 || cat == 0) __ftl_set_ctype(1);
    return (char*)(loc[2] == 'u' ? "C.utf8" : "C.UTF-8");
  }
  if (!*loc || (loc[0] == 'C' && !loc[1]) || !strcmp(loc, "POSIX")) {
    if (cat == 6 || cat == 0) __ftl_set_ctype(0);
    return (char*)"C";
  }
  return 0;
}
#ifdef __CHAR_UNSIGNED__
#define __FTL_CHAR_MAX 255
#else
#define __FTL_CHAR_MAX 127
#endif
struct lconv* localeconv(void) {
  __ftl_lconv.decimal_point = (char*)".";
  __ftl_lconv.thousands_sep = (char*)"";
  __ftl_lconv.grouping = (char*)"";
  __ftl_lconv.int_curr_symbol = (char*)"";
  __ftl_lconv.currency_symbol = (char*)"";
  __ftl_lconv.mon_decimal_point = (char*)"";
  __ftl_lconv.mon_thousands_sep = (char*)"";
  __ftl_lconv.mon_grouping = (char*)"";
  __ftl_lconv.positive_sign = (char*)"";
  __ftl_lconv.negative_sign = (char*)"";
  __ftl_lconv.int_frac_digits = __ftl_lconv.frac_digits = __ftl_lconv.p_cs_precedes = __ftl_lconv.p_sep_by_space = __FTL_CHAR_MAX;
  __ftl_lconv.n_cs_precedes = __ftl_lconv.n_sep_by_space = __ftl_lconv.p_sign_posn = __ftl_lconv.n_sign_posn = __FTL_CHAR_MAX;
  __ftl_lconv.int_p_cs_precedes = __ftl_lconv.int_p_sep_by_space = __ftl_lconv.int_n_cs_precedes = __FTL_CHAR_MAX;
  __ftl_lconv.int_n_sep_by_space = __ftl_lconv.int_p_sign_posn = __ftl_lconv.int_n_sign_posn = __FTL_CHAR_MAX;
  return &__ftl_lconv;
}
struct __locale_struct { int c; };
struct __locale_struct __ftl_c_locale;
locale_t __ftl_cur_locale = (locale_t)-1L;
locale_t newlocale(int mask, const char* loc, locale_t base) {
  (void)mask, (void)base;
  if (!*loc || (loc[0] == 'C' && !loc[1]) || !strcmp(loc, "POSIX") || !strcmp(loc, "C.UTF-8") || !strcmp(loc, "C.utf8"))
    return &__ftl_c_locale;
  errno = 2;
  return 0;
}
locale_t duplocale(locale_t l) { return l == (locale_t)-1L ? &__ftl_c_locale : l; }
void freelocale(locale_t l) { (void)l; }
locale_t uselocale(locale_t l) {
  locale_t old = __ftl_cur_locale;
  if (l) __ftl_cur_locale = l;
  return old;
}
typedef int nl_item;
extern const char* __ftl_wday_name[7];
extern const char* __ftl_mon_name[12];
char* nl_langinfo(nl_item item) {
  static const char* const time_text[] = {"AM", "PM", "%a %b %e %H:%M:%S %Y", "%m/%d/%y", "%H:%M:%S", "%I:%M:%S %p"};
  static const char ab[] = "Sun\0Mon\0Tue\0Wed\0Thu\0Fri\0Sat\0Jan\0Feb\0Mar\0Apr\0May\0Jun\0Jul\0Aug\0Sep\0Oct\0Nov\0Dec";
  unsigned t = (unsigned)item - 131072;
  if (t < 44)
    return (char*)(t < 7 ? ab + 4 * t : t < 14 ? __ftl_wday_name[t - 7] : t < 26 ? ab + 4 * (t - 7)
                   : t < 38 ? __ftl_mon_name[t - 26] : time_text[t - 38]);
  switch (item) {
    case 14: return (char*)(__ftl_utf8_loc ? "UTF-8" : "ANSI_X3.4-1968");
    case 65536: return (char*)".";
    case 327680: return (char*)"^[yY]";
    case 327681: return (char*)"^[nN]";
    default: return (char*)"";
  }
}
struct option { const char* name; int has_arg; int* flag; int val; };
char* optarg;
int optind = 1;
int opterr = 1;
int optopt = '?';
struct __ftl_getopt_scan {
  char* cluster;
  int started;
  int order;
  int parked;
  int taken;
  int last_opt;
};
static struct __ftl_getopt_scan __ftl_getopt_state;
static void __ftl_getopt_swap_runs(char** v, int a, int m, int e) {
  int spans[3][2] = {{a, m - 1}, {m, e - 1}, {a, e - 1}};
  for (int k = 0; k < 3; k++)
    for (int i = spans[k][0], j = spans[k][1]; i < j; i++, j--) {
      char* t = v[i];
      v[i] = v[j];
      v[j] = t;
    }
}
static int __ftl_getopt_long_word(int argc, char** argv, const char* text, const char* shown, const struct option* lo,
                                  int* li, int loud, int colon, int consume, int every) {
  struct __ftl_getopt_scan* s = &__ftl_getopt_state;
  unsigned long len = 0;
  while (text[len] && text[len] != '=') len++;
  int pick = -1, exact = 0, clash = 0;
  for (int i = 0; lo[i].name; i++) {
    if (strncmp(lo[i].name, text, len)) continue;
    if (!lo[i].name[len]) {
      pick = i, exact = 1;
      break;
    }
    if (pick < 0)
      pick = i;
    else if (every || lo[i].has_arg != lo[pick].has_arg || lo[i].flag != lo[pick].flag || lo[i].val != lo[pick].val)
      clash = 1;
  }
  if (pick < 0 && consume == 2) return -2;
  if (consume) optind++;
  if (clash && !exact) {
    if (loud) {
      fprintf(stderr, "%s: option '%s%s' is ambiguous; possibilities:", argv[0], shown, text);
      const struct option* first = &lo[pick];
      fprintf(stderr, " '%s%s'", shown, first->name);
      for (int i = pick + 1; lo[i].name; i++)
        if (!strncmp(lo[i].name, text, len) &&
            (every || lo[i].has_arg != first->has_arg || lo[i].flag != first->flag || lo[i].val != first->val))
          fprintf(stderr, " '%s%s'", shown, lo[i].name);
      fputs("\n", stderr);
    }
    s->last_opt = 0;
    return '?';
  }
  if (pick < 0) {
    if (loud) fprintf(stderr, "%s: unrecognized option '%s%s'\n", argv[0], shown, text);
    s->last_opt = 0;
    return '?';
  }
  const struct option* o = &lo[pick];
  if (text[len] == '=') {
    if (!o->has_arg) {
      if (loud) fprintf(stderr, "%s: option '%s%s' doesn't allow an argument\n", argv[0], shown, o->name);
      s->last_opt = o->val;
      return '?';
    }
    optarg = (char*)text + len + 1;
  } else if (o->has_arg == 1) {
    if (optind >= argc) {
      if (loud) fprintf(stderr, "%s: option '%s%s' requires an argument\n", argv[0], shown, o->name);
      s->last_opt = o->val;
      return colon ? ':' : '?';
    }
    optarg = argv[optind++];
  }
  if (li) *li = pick;
  if (o->flag) {
    *o->flag = o->val;
    return 0;
  }
  return o->val;
}
static int __ftl_getopt_next(int argc, char** argv, const char* spec, const struct option* lo, int* li, int long_only) {
  struct __ftl_getopt_scan* s = &__ftl_getopt_state;
  if (optind == 0 || !s->started) {
    if (optind == 0) optind = 1;
    s->started = 1;
    s->cluster = 0;
    s->parked = 0;
    s->taken = optind;
    s->order = *spec == '+' || *spec == '-' ? *spec : getenv("POSIXLY_CORRECT") ? '+' : 0;
  }
  int order = s->order;
  if (*spec == '+' || *spec == '-') spec++;
  int colon = *spec == ':';
  int loud = opterr && !colon;
  optarg = 0;
  if (!s->cluster || !*s->cluster) {
    s->cluster = 0;
    if (optind < s->taken || s->taken - s->parked < 1) s->parked = 0, s->taken = optind;
    if (s->parked && s->taken < optind) __ftl_getopt_swap_runs(argv, s->taken - s->parked, s->taken, optind);
    s->taken = optind;
    if (order == 0)
      while (optind < argc && (argv[optind][0] != '-' || !argv[optind][1])) optind++, s->parked++, s->taken = optind;
    int done = optind >= argc;
    if (!done && !strcmp(argv[optind], "--")) {
      optind++;
      if (s->parked) __ftl_getopt_swap_runs(argv, s->taken - s->parked, s->taken, optind);
      done = 1;
    }
    if (done) {
      optind -= s->parked;
      s->parked = 0;
      s->taken = optind;
      optopt = s->last_opt;
      return -1;
    }
    char* word = argv[optind];
    if (word[0] != '-' || !word[1]) {
      optopt = s->last_opt;
      if (order == '+') return -1;
      optarg = word;
      s->taken = ++optind;
      return 1;
    }
    if (lo && (word[1] == '-' || (long_only && (word[2] || !strchr(spec, word[1]))))) {
      int dashes = word[1] == '-' ? 2 : 1;
      int r = __ftl_getopt_long_word(argc, argv, word + dashes, dashes == 2 ? "--" : "-", lo, li, loud, colon,
                                     dashes == 1 && strchr(spec, word[1]) ? 2 : 1, long_only);
      if (r != -2) {
        optopt = s->last_opt;
        return r;
      }
    }
    s->cluster = word + 1;
  }
  int c = (unsigned char)*s->cluster++;
  const char* at = c == ':' || c == ';' ? 0 : strchr(spec, c);
  if (!*s->cluster) optind++;
  if (!at) {
    if (loud) fprintf(stderr, "%s: invalid option -- '%c'\n", argv[0], c);
    optopt = s->last_opt = c;
    return '?';
  }
  int wants = at[1] == ':' ? (at[2] == ':' ? 2 : 1) : lo && c == 'W' && at[1] == ';' ? 3 : 0;
  if (wants) {
    char* rest = s->cluster;
    s->cluster = 0;
    if (*rest) {
      optarg = rest;
      optind++;
    } else if (wants != 2) {
      if (optind >= argc) {
        if (loud) fprintf(stderr, "%s: option requires an argument -- '%c'\n", argv[0], c);
        optopt = s->last_opt = c;
        return colon ? ':' : '?';
      }
      optarg = argv[optind++];
    }
    if (wants == 3) {
      const char* text = optarg;
      optarg = 0;
      int r = __ftl_getopt_long_word(argc, argv, text, "-W ", lo, li, loud, colon, 0, 0);
      optopt = s->last_opt;
      return r;
    }
  }
  optopt = s->last_opt;
  return c;
}
int getopt(int argc, char** argv, const char* spec) { return __ftl_getopt_next(argc, argv, spec, 0, 0, 0); }
int getopt_long(int argc, char** argv, const char* spec, const struct option* lo, int* li) {
  return __ftl_getopt_next(argc, argv, spec, lo, li, 0);
}
int getopt_long_only(int argc, char** argv, const char* spec, const struct option* lo, int* li) {
  return __ftl_getopt_next(argc, argv, spec, lo, li, 1);
}
void bzero(void* p, unsigned long n) { memset(p, 0, n); }
void explicit_bzero(void* p, unsigned long n) { memset(p, 0, n); __builtin_ftl_asm(10, 0, p); }
void* memset_explicit(void* p, int c, unsigned long n) {
  memset(p, c, n);
  __builtin_ftl_asm(10, 0, p);
  return p;
}
void bcopy(const void* s, void* d, unsigned long n) { memmove(d, s, n); }
__attribute__((pure)) int bcmp(const void* a, const void* b, unsigned long n) { return memcmp(a, b, n); }
char* index(const char* s, int c) { return strchr(s, c); }
char* rindex(const char* s, int c) { return strrchr(s, c); }
int ffs(int x) { return x ? __builtin_ctzll((unsigned long)(unsigned)x) + 1 : 0; }
int ffsl(long x) { return x ? __builtin_ctzll((unsigned long)x) + 1 : 0; }
int ffsll(long long x) { return x ? __builtin_ctzll((unsigned long)x) + 1 : 0; }
char* basename(const char* p) {
  const char* s = strrchr(p, '/');
  return (char*)(s ? s + 1 : p);
}
char* __xpg_basename(char* p) {
  if (!p || !*p) return (char*)".";
  unsigned long n = strlen(p);
  while (n > 1 && p[n - 1] == '/') p[--n] = 0;
  char* s = strrchr(p, '/');
  return s && s[1] ? s + 1 : p;
}
char* dirname(char* p) {
  unsigned long n = p ? strlen(p) : 0;
  while (n > 1 && p[n - 1] == '/') n--;
  while (n > 0 && p[n - 1] != '/') n--;
  if (!n) return (char*)".";
  while (n > 1 && p[n - 1] == '/') n--;
  p[n] = 0;
  return p;
}
static int __ftl_hcmp(const char* x, const char* y, int (*c2)(const void*, const void*),
                      int (*c3)(const void*, const void*, void*), void* arg) {
  return c3 ? c3(x, y, arg) : c2(x, y);
}
static void __ftl_hswap(char* x, char* y, unsigned long sz) {
  if (sz == 4 || sz == 8) {
    long t = 0;
    memcpy(&t, x, sz);
    memcpy(x, y, sz);
    memcpy(y, &t, sz);
    return;
  }
  for (unsigned long i = 0; i < sz; i++) {
    char t = x[i];
    x[i] = y[i];
    y[i] = t;
  }
}
static void __ftl_qheapsort(char* a, unsigned long n, unsigned long sz, int (*c2)(const void*, const void*),
                           int (*c3)(const void*, const void*, void*), void* arg) {
  for (unsigned long m = n, i = n / 2;;) {
    unsigned long r;
    if (i > 0) r = --i;
    else if (--m > 0) __ftl_hswap(a, a + m * sz, sz), r = 0;
    else return;
    for (unsigned long c; (c = 2 * r + 1) < m; r = c) {
      if (c + 1 < m && __ftl_hcmp(a + c * sz, a + (c + 1) * sz, c2, c3, arg) < 0) c++;
      if (__ftl_hcmp(a + r * sz, a + c * sz, c2, c3, arg) >= 0) break;
      __ftl_hswap(a + r * sz, a + c * sz, sz);
    }
  }
}
wctype_t wctype(const char* name);
int iswctype(wint_t c, wctype_t t);
static int __ftl_fnmatch(const char* p, const char* s, int fl) {
  const char* s0 = s;
  for (; *p; p++, s++) {
    int c = (unsigned char)*p, sc = (unsigned char)*s;
    int lead = (fl & 4) && sc == '.' && (s == s0 ? !(fl & 1 << 16) : (fl & 1) && s[-1] == '/');
    if (c == '*') {
      while (p[1] == '*') p++;
      if (lead) return 1;
      c = (unsigned char)p[1];
      int lit = c && c != '?' && c != '[' && c != '\\' && !(fl & 16);
      for (;; s++) {
        int r = lit && c != (unsigned char)*s ? 1 : __ftl_fnmatch(p + 1, s, fl | 1 << 16);
        if (r != 1) return r;
        if (!*s || ((fl & 1) && *s == '/')) return 2;
      }
    }
    if (!sc) return 1;
    if (c == '?') {
      if (lead || ((fl & 1) && sc == '/')) return 1;
      continue;
    }
    if (c == '[') {
      const char* q = p + 1;
      int neg = *q == '!' || *q == '^', hit = 0, k = (fl & 16) ? tolower(sc) : sc;
      if (neg) q++;
      const char* first = q;
      for (; *q && (*q != ']' || q == first); q++) {
        int lo = (unsigned char)*q, hi;
        if (lo == '[' && (q[1] == ':' || q[1] == '.' || q[1] == '=')) {
          const char* e = q + 2;
          while (*e && !(e[0] == q[1] && e[1] == ']')) e++;
          if (*e == ':') {
            char name[8];
            long n = e - (q + 2);
            wctype_t t = 0;
            if (n < 8) memcpy(name, q + 2, (unsigned long)n), name[n] = 0, t = wctype(name);
            if (!t) return 1;
            if (sc < 128 && iswctype(sc, t)) hit = 1;
            q = e + 1;
            continue;
          }
          if (*e && e == q + 3) {
            if (((fl & 16) ? tolower((unsigned char)q[2]) : (unsigned char)q[2]) == k) hit = 1;
            q = e + 1;
            continue;
          }
        }
        if (lo == '\\' && !(fl & 2) && q[1]) lo = (unsigned char)*++q;
        hi = lo;
        if (q[1] == '-' && q[2] && q[2] != ']') {
          q += 2;
          hi = (unsigned char)*q;
          if (hi == '\\' && !(fl & 2) && q[1]) hi = (unsigned char)*++q;
        }
        if (fl & 16) lo = tolower(lo), hi = tolower(hi);
        if (k >= lo && k <= hi) hit = 1;
      }
      if (*q == ']') {
        if (hit == neg || lead || ((fl & 1) && sc == '/')) return 1;
        p = q;
        continue;
      }
    }
    if (c == '\\' && !(fl & 2)) {
      if (!p[1]) return 1;
      c = (unsigned char)*++p;
    }
    if ((fl & 16) ? tolower(c) != tolower(sc) : c != sc) return 1;
  }
  return *s && !((fl & 8) && *s == '/');
}
int fnmatch(const char* p, const char* s, int fl) { return __ftl_fnmatch(p, s, fl & ~(1 << 16)) != 0; }
char* __ftl_msg_put(char* p, const char* s, unsigned long v, int num);
char* strsignal(int sig) {
  static const char* const names[] = {"Unknown signal 0", "Hangup", "Interrupt", "Quit", "Illegal instruction",
    "Trace/breakpoint trap", "Aborted", "Bus error", "Floating point exception", "Killed", "User defined signal 1",
    "Segmentation fault", "User defined signal 2", "Broken pipe", "Alarm clock", "Terminated", "Stack fault",
    "Child exited", "Continued", "Stopped (signal)", "Stopped", "Stopped (tty input)", "Stopped (tty output)",
    "Urgent I/O condition", "CPU time limit exceeded", "File size limit exceeded", "Virtual timer expired",
    "Profiling timer expired", "Window changed", "I/O possible", "Power failure", "Bad system call"};
  static char buf[40];
  if (sig >= 0 && sig < 32) return (char*)names[sig];
  if (sig >= 34 && sig <= 64) __ftl_msg_put(buf, "Real-time signal ", (unsigned long)(sig - 34), 1);
  else __ftl_msg_put(buf, "Unknown signal ", (unsigned long)(long)sig, 2);
  return buf;
}
#if defined(__APPLE__)
int __ftl_page_size(void) { return 16384; }
#elif defined(__aarch64__) && defined(__linux__)
unsigned long __ftl_auxval(unsigned long type);
int __ftl_page_size(void) {
  static int n;
  if (!n) n = (int)__ftl_auxval(6);
  return n ? n : 4096;
}
#else
int __ftl_page_size(void) { return 4096; }
#endif
int getpagesize(void) { return __ftl_page_size(); }
long getrandom(void* p, unsigned long n, unsigned flags);
__attribute__((pure)) unsigned long strnlen(const char* s, unsigned long n) {
  const char* e = (const char*)memchr(s, 0, n);
  return e ? (unsigned long)(e - s) : n;
}
char* strsep(char** sp, const char* delim) {
  char* s = *sp;
  if (!s) return 0;
  char* e = s + strcspn(s, delim);
  if (*e) *e++ = 0;
  else e = 0;
  *sp = e;
  return s;
}
void* memccpy(void* d, const void* s, int c, unsigned long n) {
  const char* e = (const char*)memchr(s, c, n);
  unsigned long k = e ? (unsigned long)(e - (const char*)s) + 1 : n;
  memcpy(d, s, k);
  return e ? (char*)d + k : 0;
}
void* mempcpy(void* d, const void* s, unsigned long n) { return (char*)memcpy(d, s, n) + n; }
unsigned long strlcpy(char* d, const char* s, unsigned long n) {
  unsigned long len = strlen(s);
  if (n) {
    unsigned long k = len < n - 1 ? len : n - 1;
    memcpy(d, s, k);
    d[k] = 0;
  }
  return len;
}
unsigned long strlcat(char* d, const char* s, unsigned long n) {
  unsigned long dl = strnlen(d, n);
  if (dl == n) return n + strlen(s);
  return dl + strlcpy(d + dl, s, n - dl);
}
static unsigned long __ftl_lower8(unsigned long w) {
  unsigned long o = ~0UL / 255, l = w & 127 * o;
  return w + (((l + 63 * o) & ~(l + 37 * o) & ~w & 128 * o) >> 2);
}
int strncasecmp(const char* a, const char* b, unsigned long n) {
  for (; n; n--, a++, b++) {
    for (; n >= 8 && ((unsigned long)a & 4095) <= 4088 && ((unsigned long)b & 4095) <= 4088; n -= 8, a += 8, b += 8) {
      unsigned long x = __ftl_lower8(*(const unsigned long*)a), y = __ftl_lower8(*(const unsigned long*)b);
      unsigned long m = (x ^ y) | ((x - ~0UL / 255) & ~x & 128 * (~0UL / 255));
      if (m) return m = __builtin_ctzl(m) & 56, (int)(x >> m & 255) - (int)(y >> m & 255);
    }
    if (!n) return 0;
    int x = *a >= 'A' && *a <= 'Z' ? *a + 32 : (unsigned char)*a;
    int y = *b >= 'A' && *b <= 'Z' ? *b + 32 : (unsigned char)*b;
    if (x != y || !x) return x - y;
  }
  return 0;
}
static char* __ftl_casestr_linear(const char* h, const char* n, unsigned long k) {
  unsigned long hn = 0, hh = 0, pw = 1, B = 0x100000001b3UL;
  for (unsigned long i = 0; i < k; i++) {
    if (!h[i]) return 0;
    hn = hn * B + tolower((unsigned char)n[i]), hh = hh * B + tolower((unsigned char)h[i]), pw *= B;
  }
  for (;; h++) {
    if (hh == hn && !strncasecmp(h, n, k)) return (char*)h;
    if (!h[k]) return 0;
    hh = hh * B + tolower((unsigned char)h[k]) - pw * tolower((unsigned char)h[0]);
  }
}
char* strcasestr(const char* h, const char* n) {
  unsigned long k = strlen(n);
  if (!k) return (char*)h;
  char first[3] = {(char)tolower((unsigned char)n[0]), (char)toupper((unsigned char)n[0]), 0};
  const char* h0 = h;
  for (unsigned long work = 0;; h++) {
    h += __ftl_span(h, first, 0);
    if (!*h) return 0;
    if (!strncasecmp(h, n, k)) return (char*)h;
    if ((work += k) > 256 * (unsigned long)(h - h0) + 1048576) return __ftl_casestr_linear(h + 1, n, k);
  }
}
int strcoll(const char* a, const char* b) { return strcmp(a, b); }
unsigned long strxfrm(char* d, const char* s, unsigned long n) {
  unsigned long len = strlen(s);
  if (len < n) memcpy(d, s, len + 1);
  return len;
}
extern __thread char __ftl_strerror_buf[32];
#ifdef __cplusplus
char* strerror_r(int e, char* buf, unsigned long n) {
  char* m = strerror(e);
  if (m != __ftl_strerror_buf) return m;
  strlcpy(buf, m, n);
  return buf;
}
#else
int strerror_r(int e, char* buf, unsigned long n) {
  char* m = strerror(e);
  unsigned long len = strlcpy(buf, m, n);
  return m == __ftl_strerror_buf ? 22 : len >= n ? 34 : 0;
}
#endif
#ifndef __cplusplus
char* __ftl_strerror_gnu(int e, char* buf, unsigned long n) {
  char* m = strerror(e);
  if (m != __ftl_strerror_buf) return m;
  strlcpy(buf, m, n);
  return buf;
}
int __ftl_strerror_xsi(int e, char* buf, unsigned long n) {
  char* m = strerror(e);
  unsigned long len = strlcpy(buf, m, n);
  return m == __ftl_strerror_buf ? 22 : len >= n ? 34 : 0;
}
#endif
const char* strerrordesc_np(int e) {
  const char* m = strerror(e);
  return m == __ftl_strerror_buf ? 0 : m;
}
const char* strerrorname_np(int e) {
  static const char* const name[134] = {
    "0", "EPERM", "ENOENT", "ESRCH", "EINTR", "EIO", "ENXIO", "E2BIG", "ENOEXEC", "EBADF", "ECHILD", "EAGAIN",
    "ENOMEM", "EACCES", "EFAULT", "ENOTBLK", "EBUSY", "EEXIST", "EXDEV", "ENODEV", "ENOTDIR", "EISDIR", "EINVAL",
    "ENFILE", "EMFILE", "ENOTTY", "ETXTBSY", "EFBIG", "ENOSPC", "ESPIPE", "EROFS", "EMLINK", "EPIPE", "EDOM",
    "ERANGE", "EDEADLK", "ENAMETOOLONG", "ENOLCK", "ENOSYS", "ENOTEMPTY", "ELOOP", 0, "ENOMSG", "EIDRM", "ECHRNG",
    "EL2NSYNC", "EL3HLT", "EL3RST", "ELNRNG", "EUNATCH", "ENOCSI", "EL2HLT", "EBADE", "EBADR", "EXFULL", "ENOANO",
    "EBADRQC", "EBADSLT", 0, "EBFONT", "ENOSTR", "ENODATA", "ETIME", "ENOSR", "ENONET", "ENOPKG", "EREMOTE",
    "ENOLINK", "EADV", "ESRMNT", "ECOMM", "EPROTO", "EMULTIHOP", "EDOTDOT", "EBADMSG", "EOVERFLOW", "ENOTUNIQ",
    "EBADFD", "EREMCHG", "ELIBACC", "ELIBBAD", "ELIBSCN", "ELIBMAX", "ELIBEXEC", "EILSEQ", "ERESTART", "ESTRPIPE",
    "EUSERS", "ENOTSOCK", "EDESTADDRREQ", "EMSGSIZE", "EPROTOTYPE", "ENOPROTOOPT", "EPROTONOSUPPORT",
    "ESOCKTNOSUPPORT", "EOPNOTSUPP", "EPFNOSUPPORT", "EAFNOSUPPORT", "EADDRINUSE", "EADDRNOTAVAIL", "ENETDOWN",
    "ENETUNREACH", "ENETRESET", "ECONNABORTED", "ECONNRESET", "ENOBUFS", "EISCONN", "ENOTCONN", "ESHUTDOWN",
    "ETOOMANYREFS", "ETIMEDOUT", "ECONNREFUSED", "EHOSTDOWN", "EHOSTUNREACH", "EALREADY", "EINPROGRESS", "ESTALE",
    "EUCLEAN", "ENOTNAM", "ENAVAIL", "EISNAM", "EREMOTEIO", "EDQUOT", "ENOMEDIUM", "EMEDIUMTYPE", "ECANCELED",
    "ENOKEY", "EKEYEXPIRED", "EKEYREVOKED", "EKEYREJECTED", "EOWNERDEAD", "ENOTRECOVERABLE", "ERFKILL",
    "EHWPOISON",
  };
  return e >= 0 && e < 134 ? name[e] : 0;
}
void* __ftl_aligned(unsigned long al, unsigned long n) {
  if (al <= 16) return malloc(n);
  if (n > 0x7fffffffffffUL || al > 0x7fffffffffffUL) { errno = 12; return 0; }
  unsigned long r = (n + al - 1) & ~(al - 1);
  if (r <= 1024 && al <= 1024) return malloc(r ? r : al);
  char* p = (char*)malloc(n + al + 16 > 1040 ? n + al + 16 : 1040);
  if (!p) return 0;
  char* q = (char*)(((unsigned long)p + 16 + al - 1) & ~(al - 1));
  *(long*)(q - 16) = (long)(q - p) | (254L << 48);
  *(long*)(q - 8) = __FTL_TAG(q);
  return q;
}
void* __ftl_um_aligned(unsigned long al, unsigned long n) {
  if (al <= 16) return malloc(n);
  if (n > 0x7fffffffffffUL || al > 0x7fffffffffffUL) { errno = 12; return 0; }
  unsigned long r = (n + al - 1) & ~(al - 1);
  void* u = malloc(r ? r : al);
  if (!((unsigned long)u & (al - 1))) return u;
  free(u);
  char* p = (char*)__ftl_malloc_slow(r <= 1024 && al <= 1024 ? (r ? r : al) : n + al + 16 > 1040 ? n + al + 16 : 1040);
  __ftl_last_block_zeroed = 0;
  if (r <= 1024 && al <= 1024) return p;
  if (!p) return 0;
  char* q = (char*)(((unsigned long)p + 16 + al - 1) & ~(al - 1));
  *(long*)(q - 16) = (long)(q - p) | (254L << 48);
  *(long*)(q - 8) = __FTL_TAG(q);
  return q;
}
void* aligned_alloc(unsigned long al, unsigned long n) {
  if (!al || al & (al - 1)) { errno = 22; return 0; }
  return __ftl_aligned(al, n);
}
void free_sized(void* p, unsigned long n) { (void)n, free(p); }
void free_aligned_sized(void* p, unsigned long al, unsigned long n) { (void)al, (void)n, free(p); }
unsigned long memalignment(const void* p) { return (unsigned long)p & -(unsigned long)p; }
void* __ftl_alloc_aligned(unsigned long al, unsigned long n) {
  void* p = __ftl_aligned(al, n);
  if (!p) __ftl_out_of_memory();
  return p;
}
void* __ftl_um_alloc_aligned(unsigned long al, unsigned long n) {
  void* p = aligned_alloc(al, n);
  if (!p) __ftl_out_of_memory();
  return p;
}
void* memalign(unsigned long al, unsigned long n) {
  if (al > ~0UL / 2 + 1) { errno = 22; return 0; }
  while (al & (al - 1)) al = (al | (al - 1)) + 1;
  return __ftl_aligned(al, n);
}
int posix_memalign(void** out, unsigned long al, unsigned long n) {
  if (!al || (al & (al - 1)) || al % sizeof(void*)) return 22;
  void* p = __ftl_aligned(al, n);
  if (!p) return 12;
  *out = p;
  return 0;
}
void* reallocarray(void* p, unsigned long n, unsigned long m) {
  if (m && n > 0xffffffffffffffffUL / m) { errno = 12; return 0; }
  return realloc(p, n * m);
}
int toascii(int c) { return c & 127; }
int rand_r(unsigned int* seed) {
  unsigned int state = *seed, result = 0;
  for (int step = 0; step < 3; step++) {
    state = state * 1103515245u + 12345u;
    int width = step == 0 ? 11 : 10;
    result = (result << width) | ((state >> 16) & ((1u << width) - 1));
  }
  *seed = state;
  return (int)result;
}
unsigned long __ftl_rand48;
unsigned long __ftl_rand48_step(void) {
  __ftl_rand48 = (__ftl_rand48 * 0x5DEECE66DUL + 0xB) & 0xffffffffffffUL;
  return __ftl_rand48;
}
void srand48(long seed) { __ftl_rand48 = (((unsigned long)seed & 0xffffffffUL) << 16) | 0x330E; }
double drand48(void) { return (double)__ftl_rand48_step() / 281474976710656.0; }
long lrand48(void) { return (long)(__ftl_rand48_step() >> 17); }
long mrand48(void) { return (long)(int)(unsigned int)(__ftl_rand48_step() >> 16); }
unsigned long __ftl_rand48_xstep(unsigned short* x) {
  unsigned long v = (unsigned long)x[0] | (unsigned long)x[1] << 16 | (unsigned long)x[2] << 32;
  v = (v * 0x5DEECE66DUL + 0xB) & 0xffffffffffffUL;
  x[0] = (unsigned short)v, x[1] = (unsigned short)(v >> 16), x[2] = (unsigned short)(v >> 32);
  return v;
}
double erand48(unsigned short* x) { return (double)__ftl_rand48_xstep(x) / 281474976710656.0; }
long nrand48(unsigned short* x) { return (long)(__ftl_rand48_xstep(x) >> 17); }
long jrand48(unsigned short* x) { return (long)(int)(unsigned int)(__ftl_rand48_xstep(x) >> 16); }
unsigned short __ftl_seed48_old[3];
unsigned short* seed48(unsigned short* s) {
  __ftl_seed48_old[0] = (unsigned short)__ftl_rand48, __ftl_seed48_old[1] = (unsigned short)(__ftl_rand48 >> 16);
  __ftl_seed48_old[2] = (unsigned short)(__ftl_rand48 >> 32);
  __ftl_rand48 = (unsigned long)s[0] | (unsigned long)s[1] << 16 | (unsigned long)s[2] << 32;
  return __ftl_seed48_old;
}
int strcasecmp(const char* a, const char* b) { return strncasecmp(a, b, (unsigned long)-1); }
const unsigned char __ftl_ctype[256] =
    "\x00\x00\x00\x00\x00\x00\x00\x00\x00\x08\x08\x08\x08\x08\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
    "\x00\x00\x00\x00\x00\x00\x00\x00\x08\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10\x10"
    "\x24\x24\x24\x24\x24\x24\x24\x24\x24\x24\x10\x10\x10\x10\x10\x10\x10\x21\x21\x21\x21\x21\x21\x01"
    "\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x01\x10\x10\x10\x10\x10"
    "\x10\x22\x22\x22\x22\x22\x22\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02\x02"
    "\x02\x02\x02\x10\x10\x10\x10\x00";
int __ftl_ctype_is(int c, int bits) { return __ftl_ctype[c & 255] & bits; }
int isdigit(int c) { return (unsigned)c - '0' < 10 ? 2048 : 0; }
int isalpha(int c) { return __ftl_ctype_is(c, 3) ? 1024 : 0; }
int isalnum(int c) { return __ftl_ctype_is(c, 7) ? 8 : 0; }
int isspace(int c) { return __ftl_ctype_is(c, 8) ? 8192 : 0; }
int isupper(int c) { return (unsigned)c - 'A' < 26 ? 256 : 0; }
int islower(int c) { return (unsigned)c - 'a' < 26 ? 512 : 0; }
int ispunct(int c) { return __ftl_ctype_is(c, 16) ? 4 : 0; }
int toupper(int c) { return c - (int)(((unsigned)c - 'a' < 26) << 5); }
int tolower(int c) { return c + (int)(((unsigned)c - 'A' < 26) << 5); }
int isxdigit(int c) { return __ftl_ctype_is(c, 32) ? 4096 : 0; }
int iscntrl(int c) { return (c >= 0 && c < 32) || c == 127 ? 2 : 0; }
int isprint(int c) { return c >= 32 && c < 127 ? 16384 : 0; }
int isgraph(int c) { return c > 32 && c < 127 ? 32768 : 0; }
int isblank(int c) { return c == ' ' || c == '\t' ? 1 : 0; }
int isascii(int c) { return c >= 0 && c < 128; }
int isalnum_l(int c, locale_t l) { return (void)l, isalnum(c); }
int isalpha_l(int c, locale_t l) { return (void)l, isalpha(c); }
int isblank_l(int c, locale_t l) { return (void)l, isblank(c); }
int iscntrl_l(int c, locale_t l) { return (void)l, iscntrl(c); }
int isdigit_l(int c, locale_t l) { return (void)l, isdigit(c); }
int isgraph_l(int c, locale_t l) { return (void)l, isgraph(c); }
int islower_l(int c, locale_t l) { return (void)l, islower(c); }
int isprint_l(int c, locale_t l) { return (void)l, isprint(c); }
int ispunct_l(int c, locale_t l) { return (void)l, ispunct(c); }
int isspace_l(int c, locale_t l) { return (void)l, isspace(c); }
int isupper_l(int c, locale_t l) { return (void)l, isupper(c); }
int isxdigit_l(int c, locale_t l) { return (void)l, isxdigit(c); }
int tolower_l(int c, locale_t l) { return (void)l, tolower(c); }
int toupper_l(int c, locale_t l) { return (void)l, toupper(c); }
int strcoll_l(const char* a, const char* b, locale_t l) { return (void)l, strcmp(a, b); }
unsigned long strxfrm_l(char* d, const char* s, unsigned long n, locale_t l) { return (void)l, strxfrm(d, s, n); }
int strcasecmp_l(const char* a, const char* b, locale_t l) { return (void)l, strcasecmp(a, b); }
int strncasecmp_l(const char* a, const char* b, unsigned long n, locale_t l) { return (void)l, strncasecmp(a, b, n); }
char* strerror_l(int e, locale_t l) { return (void)l, strerror(e); }
unsigned long __ftl_strtou(const char* s, char** end, int base, int* neg, int* ok) {
  const char* p = s;
  if (base < 0 || base == 1 || base > 36) {
    errno = 22;
    *neg = 0;
    *ok = 1;
    if (end) *end = (char*)s;
    return 0;
  }
  while (__ftl_isspace(*p)) p++;
  *neg = 0;
  if (*p == '-' || *p == '+') { *neg = *p == '-'; p++; }
  if ((base == 0 || base == 16) && p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) {
    int c = p[2];
    if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) { p += 2; base = 16; }
  }
  if ((base == 0 || base == 2) && p[0] == '0' && (p[1] == 'b' || p[1] == 'B') && (p[2] == '0' || p[2] == '1')) {
    p += 2;
    base = 2;
  }
  if (base == 0) base = *p == '0' ? 8 : 10;
  unsigned long v = 0, lim = ~0UL / (unsigned long)base;
  int any = 0, over = 0;
  if (base == 10) {
    const char* q = p;
    unsigned d;
    while (q - p < 19 && (d = (unsigned)(unsigned char)*q - '0') < 10) v = v * 10 + d, q++;
    any = q > p;
    p = q;
  }
  for (;; p++) {
    int d = __ftl_digit36(*p);
    if (d >= base) break;
    if (v > lim || v * (unsigned long)base > ~0UL - (unsigned long)d) over = 1;
    v = v * (unsigned long)base + (unsigned long)d;
    any = 1;
  }
  if (end) *end = (char*)(any ? p : s);
  *ok = !over;
  return over ? ~0UL : v;
}
long strtol(const char* s, char** end, int base) {
  int neg, ok;
  unsigned long v = __ftl_strtou(s, end, base, &neg, &ok);
  if (!neg && (!ok || v > 9223372036854775807UL)) { errno = 34; return 9223372036854775807L; }
  if (neg && (!ok || v > 9223372036854775808UL)) { errno = 34; return (long)9223372036854775808UL; }
  return neg ? (long)(0UL - v) : (long)v;
}
long long strtoll(const char* s, char** end, int base) { return strtol(s, end, base); }
long strtoimax(const char* s, char** end, int base) { return strtol(s, end, base); }
unsigned long strtoul(const char* s, char** end, int base) {
  int neg, ok;
  unsigned long v = __ftl_strtou(s, end, base, &neg, &ok);
  if (!ok) { errno = 34; return ~0UL; }
  return neg ? 0UL - v : v;
}
unsigned long strtoumax(const char* s, char** end, int base) { return strtoul(s, end, base); }
unsigned long long strtoull(const char* s, char** end, int base) { return strtoul(s, end, base); }
long atol(const char* s) { return strtol(s, 0, 10); }
long long atoll(const char* s) { return strtol(s, 0, 10); }
int atoi(const char* s) { return (int)strtol(s, 0, 10); }

int __ftl_bn_mul(unsigned* a, int n, unsigned mul, unsigned add) {
  unsigned long c = add;
  for (int i = 0; i < n; i++) {
    c += (unsigned long)a[i] * mul;
    a[i] = (unsigned)c;
    c >>= 32;
  }
  if (c) a[n++] = (unsigned)c;
  return n;
}
unsigned long __ftl_div128(unsigned long n1, unsigned long n0, unsigned long d, unsigned long* r) {
  unsigned long b = 1UL << 32, d1 = d >> 32, d0 = d & 0xffffffffUL, n01 = n0 >> 32, n00 = n0 & 0xffffffffUL;
  unsigned long q1 = n1 / d1, rhat = n1 - q1 * d1;
  while (q1 >= b || q1 * d0 > (rhat << 32 | n01)) {
    q1--;
    rhat += d1;
    if (rhat >= b) break;
  }
  unsigned long n21 = (n1 << 32 | n01) - q1 * d;
  unsigned long q0 = n21 / d1;
  rhat = n21 - q0 * d1;
  while (q0 >= b || q0 * d0 > (rhat << 32 | n00)) {
    q0--;
    rhat += d1;
    if (rhat >= b) break;
  }
  *r = (n21 << 32 | n00) - q0 * d;
  return q1 << 32 | q0;
}
double __ftl_strtod_word(unsigned long m, int e, int fl) {
  unsigned long p = 1, q, sticky = 0;
  for (int i = e < 0 ? -e : e; i > 0; i--) p *= 5;
  int ex;
  if (e >= 0) {
    unsigned long hi = __builtin_ftl_mulhi_u64(m, p), lo = m * p;
    if (hi) {
      int z = __builtin_clzll(hi);
      q = z ? hi << z | lo >> (64 - z) : hi;
      if (lo << z) sticky = 1;
      ex = e + 64 - z;
    } else {
      int z = __builtin_clzll(lo);
      q = lo << z;
      ex = e - z;
    }
  } else {
    int zm = __builtin_clzll(m), zp = __builtin_clzll(p);
    unsigned long mm = m << zm, r;
    q = __ftl_div128(mm >> 1, mm << 63, p << zp, &r);
    if (r) sticky = 1;
    ex = e - 63 + zp - zm;
    if (!(q >> 63)) q <<= 1, ex--;
  }
  int drop = fl ? 40 : 11;
  unsigned long mant = q >> drop, rem = q & ((1UL << drop) - 1), half = 1UL << (drop - 1);
  if (rem > half || (rem == half && (sticky || (mant & 1)))) mant++;
  return __ftl_ldexp((double)mant, ex + drop);
}
int __ftl_strtod_cmp_mid(const char* ds, const char* de, int x, unsigned long ma, int ea) {
  unsigned l[260], r[260];
  int ln = 1, rn, nd = 0, frac = 0, more = 0;
  unsigned chunk = 0, mul = 1;
  l[0] = 0;
  for (const char* p = ds; p < de; p++) {
    if (*p == '.') { frac = 1; continue; }
    if (nd < 800) {
      chunk = chunk * 10 + (unsigned)(*p - '0');
      mul *= 10;
      if (mul == 1000000000u) { ln = __ftl_bn_mul(l, ln, mul, chunk); chunk = 0; mul = 1; }
      if (nd || *p != '0') nd++;
      if (frac) x--;
    } else {
      if (*p != '0') more = 1;
      if (!frac) x++;
    }
  }
  if (more) { chunk = chunk * 10 + 1; mul *= 10; x--; }
  ln = __ftl_bn_mul(l, ln, mul, chunk);
  unsigned long mid = 2 * ma + 1;
  r[0] = (unsigned)mid;
  r[1] = (unsigned)(mid >> 32);
  rn = r[1] ? 2 : 1;
  for (int k = x < 0 ? -x : x; k > 0;) {
    int st = k > 9 ? 9 : k;
    unsigned pw = 1;
    for (int i = 0; i < st; i++) pw *= 10;
    if (x >= 0) ln = __ftl_bn_mul(l, ln, pw, 0);
    else rn = __ftl_bn_mul(r, rn, pw, 0);
    k -= st;
  }
  int e2 = ea - 1;
  for (int k = e2 < 0 ? -e2 : e2; k > 0;) {
    int st = k > 31 ? 31 : k;
    if (e2 < 0) ln = __ftl_bn_mul(l, ln, 1u << st, 0);
    else rn = __ftl_bn_mul(r, rn, 1u << st, 0);
    k -= st;
  }
  if (ln != rn) return ln < rn ? -1 : 1;
  for (int i = ln - 1; i >= 0; i--)
    if (l[i] != r[i]) return l[i] < r[i] ? -1 : 1;
  return 0;
}
void __ftl_strtod_parts(double v, int fl, unsigned long* ma, int* ea) {
  if (fl) {
    float f = (float)v;
    unsigned u = *(unsigned*)&f;
    *ma = u & 0x7fffffu, *ea = -149;
    if (u >> 23) *ma |= 1u << 23, *ea = (int)(u >> 23) - 150;
  } else {
    unsigned long u = *(unsigned long*)&v;
    *ma = u & ((1UL << 52) - 1), *ea = -1074;
    if (u >> 52) *ma |= 1UL << 52, *ea = (int)(u >> 52) - 1075;
  }
}
double __ftl_strtod_step(double v, int fl, int up) {
  if (fl) {
    float f = (float)v;
    unsigned u = *(unsigned*)&f;
    u = up ? u + 1 : u - 1;
    return (double)*(float*)&u;
  }
  unsigned long u = *(unsigned long*)&v;
  u = up ? u + 1 : u - 1;
  return *(double*)&u;
}
__attribute__((noinline)) double __ftl_strtod_settle(double g, const char* ds, const char* de, int x, int fl) {
  unsigned long ma;
  int ea, dir = 0;
  if (g > (fl ? 3.4028234663852886e38 : 1.7976931348623157e308)) g = fl ? 3.4028234663852886e38 : 1.7976931348623157e308;
  for (;;) {
    if (dir >= 0) {
      __ftl_strtod_parts(g, fl, &ma, &ea);
      int c = __ftl_strtod_cmp_mid(ds, de, x, ma, ea);
      if (c > 0 || (c == 0 && (ma & 1))) {
        g = __ftl_strtod_step(g, fl, 1);
        if (c == 0 || g > (fl ? 3.4028234663852886e38 : 1.7976931348623157e308)) return g;
        dir = 1;
        continue;
      }
      if (c == 0 || dir > 0 || g == 0) return g;
    }
    double lo = __ftl_strtod_step(g, fl, 0);
    __ftl_strtod_parts(lo, fl, &ma, &ea);
    int c = __ftl_strtod_cmp_mid(ds, de, x, ma, ea);
    if (c > 0 || (c == 0 && (ma & 1))) return g;
    g = lo;
    if (c == 0 || g == 0) return g;
    dir = -1;
  }
}
double __ftl_strtod_far(unsigned long m, int e, const char* ds, const char* de, int x, int fl) {
  if (e > 310) return 1.0 / 0.0;
  if (e < -344) return 0.0;
  unsigned long p = 1UL << 63, q;
  int pe = -63;
  for (int k = e < 0 ? -e : e; k > 0;) {
    int st = k > 27 ? 27 : k;
    unsigned long c = 1;
    for (int i = 0; i < st; i++) c *= 5;
    int zc = __builtin_clzll(c);
    p = __builtin_ftl_mulhi_u64(p, c << zc);
    pe += 64 - zc + st;
    if (!(p >> 63)) p <<= 1, pe--;
    k -= st;
  }
  int zm = __builtin_clzll(m), ex;
  unsigned long mm = m << zm;
  if (e >= 0) {
    q = __builtin_ftl_mulhi_u64(mm, p);
    ex = pe - zm + 64;
  } else {
    unsigned long r;
    q = __ftl_div128(mm >> 1, mm << 63, p, &r);
    ex = -pe - zm - 63;
  }
  if (!(q >> 63)) q <<= 1, ex--;
  int top = ex + 63;
  if (top > (fl ? 129 : 1025)) return fl ? 1e39 : 1.0 / 0.0;
  if (top < (fl ? -155 : -1080)) return 0.0;
  int drop = fl ? 40 : 11;
  unsigned long mant = q >> drop, rem = q & ((1UL << drop) - 1), half = 1UL << (drop - 1);
  unsigned long away = rem > half ? rem - half : half - rem;
  if (away > 192 && top >= (fl ? -126 : -1022) && top <= (fl ? 127 : 1023)) return __ftl_ldexp((double)(mant + (rem > half)), ex + drop);
  double g = __ftl_ldexp((double)(q >> 11), ex + 11);
  if (fl) g = (double)(float)g;
  return __ftl_strtod_settle(g, ds, de, x, fl);
}
const char* __ftl_dec_special(const char* p, const char* l, int neg, int fl, double* v);
const char* __ftl_dec_parse(const char* p, const char* l, int neg, int fl, double* v);
double __ftl_strtod_p(const char* s, char** end, int fl);
double strtod(const char* s, char** end) { return __ftl_strtod_p(s, end, 0); }
float strtof(const char* s, char** end) {
  return (float)__ftl_strtod_p(s, end, 1);
}
double strtod_l(const char* s, char** end, locale_t l) { return (void)l, __ftl_strtod_p(s, end, 0); }
float strtof_l(const char* s, char** end, locale_t l) { return (void)l, (float)__ftl_strtod_p(s, end, 1); }
__attribute__((noinline)) double __ftl_strtod_p(const char* s, char** end, int fl) {
  const char* p = s;
  while (__ftl_isspace(*p)) p++;
  int neg = 0;
  if (*p == '-' || *p == '+') { neg = *p == '-'; p++; }
  const char *l = (const char*)(~0UL >> 1), *q;
  double v;
  if ((q = __ftl_dec_special(p, l, neg, fl, &v))) {
    if (end) *end = (char*)q;
    return v;
  }
  if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) {
    q = p + 2;
    unsigned long hm = 0;
    int hx = 0, hany = 0, hsticky = 0;
    for (int dot = 0;; q++) {
      int d = __ftl_hexval(*q);
      if (d < 0) {
        if (*q == '.' && !dot) { dot = 1; continue; }
        break;
      }
      hany = 1;
      if (hm >> 56) { if (d) hsticky = 1; if (!dot) hx += 4; }
      else { hm = hm * 16 + (unsigned long)d; if (dot) hx -= 4; }
    }
    if (hany) {
      if (*q == 'p' || *q == 'P') {
        const char* r = q + 1;
        int en = 0, x = 0;
        if (*r == '-' || *r == '+') { en = *r == '-'; r++; }
        if (*r >= '0' && *r <= '9') {
          while (*r >= '0' && *r <= '9') { if (x < 100000000) x = x * 10 + (*r - '0'); r++; }
          hx += en ? -x : x;
          q = r;
        }
      }
      if (end) *end = (char*)q;
      v = 0;
      if (hm) {
        int b = 63;
        while (!(hm >> b)) b--;
        int e2 = hx + b;
        int fb = fl ? 23 : 52, emin = fl ? -126 : -1022;
        int keep = e2 < emin ? fb - (emin - e2) : fb;
        if (keep < -1) { v = 0; errno = 34; }
        else {
          int drop = b - keep;
          unsigned long q2 = hm, rem = 0, half = 0;
          if (drop > 0) {
            q2 = drop >= 64 ? 0 : hm >> drop;
            rem = drop >= 64 ? hm : hm & ((1UL << drop) - 1);
            half = 1UL << (drop - 1);
            if (rem > half || (rem == half && (hsticky || (q2 & 1)))) q2++;
          } else {
            q2 = hm << -drop;
          }
          v = __ftl_ldexp((double)q2, e2 - keep);
          int inexact = rem != 0 || hsticky;
          if (v > (fl ? 3.4028234663852886e38 : 1.7976931348623157e308) || (e2 < emin && inexact)) errno = 34;
        }
      }
      return neg ? -v : v;
    }
  }
  q = __ftl_dec_parse(p, l, neg, fl, &v);
  if (end) *end = (char*)(q ? q : s);
  return q ? v : 0;
}
double atof(const char* s) { return strtod(s, 0); }
long labs(long x) { return x < 0 ? -x : x; }
struct __ftl_div { int quot; int rem; };
typedef struct __ftl_div div_t;
div_t div(int a, int b) { div_t r = {a / b, a % b}; return r; }
struct __ftl_ldiv { long quot; long rem; };
typedef struct __ftl_ldiv ldiv_t;
struct __ftl_lldiv { long long quot; long long rem; };
typedef struct __ftl_lldiv lldiv_t;
typedef struct __ftl_ldiv imaxdiv_t;
ldiv_t ldiv(long a, long b) { ldiv_t r = {a / b, a % b}; return r; }
lldiv_t lldiv(long long a, long long b) { lldiv_t r = {a / b, a % b}; return r; }
imaxdiv_t imaxdiv(long a, long b) { return ldiv(a, b); }
long imaxabs(long x) { return x < 0 ? -x : x; }
void __ftl_qmove(char* d, const char* s, unsigned long sz) {
  if (sz == 8) *(long*)d = *(const long*)s;
  else if (sz == 4) *(int*)d = *(const int*)s;
  else memcpy(d, s, sz);
}
static void __ftl_msort2(char* a, char* tmp, unsigned long n, unsigned long sz,
                         int (*cmp)(const void*, const void*)) {
  for (unsigned long lo = 0; lo < n; lo += 8) {
    char *r = a + lo * sz, *e = a + (lo + 8 < n ? lo + 8 : n) * sz;
    for (char* p = r + sz; p < e; p += sz) {
      char* q = p - sz;
      if (cmp(q, p) <= 0) continue;
      while (q > r && cmp(q - sz, p) > 0) q -= sz;
      __ftl_qmove(tmp, p, sz);
      for (char* m = p; m > q; m -= sz) __ftl_qmove(m, m - sz, sz);
      __ftl_qmove(q, tmp, sz);
    }
  }
  for (unsigned long w = 8; w < n; w *= 2)
    for (unsigned long lo = 0; lo + w < n; lo += 2 * w) {
      unsigned long mid = lo + w, hi = mid + w < n ? mid + w : n;
      char *pi = a + lo * sz, *pm = a + mid * sz, *pj = pm, *ph = a + hi * sz, *pk = tmp;
      if (cmp(pm - sz, pm) <= 0) continue;
      while (pi < pm && pj < ph) {
//@cuda
        if (cmp(pi, pj) > 0) __ftl_qmove(pk, pj, sz), pj += sz;
//@else
        if (cmp(pj, pi) < 0) __ftl_qmove(pk, pj, sz), pj += sz;
//@end-cuda
        else __ftl_qmove(pk, pi, sz), pi += sz;
        pk += sz;
      }
      memcpy(pk, pi, (unsigned long)(pm - pi));
      memcpy(a + lo * sz, tmp, (unsigned long)(pk - tmp) + (unsigned long)(pm - pi));
    }
}
static void __ftl_msort3(char* a, char* tmp, unsigned long n, unsigned long sz,
                         int (*cmp)(const void*, const void*, void*), void* arg) {
  for (unsigned long lo = 0; lo < n; lo += 8) {
    char *r = a + lo * sz, *e = a + (lo + 8 < n ? lo + 8 : n) * sz;
    for (char* p = r + sz; p < e; p += sz) {
      char* q = p - sz;
      if (cmp(q, p, arg) <= 0) continue;
      while (q > r && cmp(q - sz, p, arg) > 0) q -= sz;
      __ftl_qmove(tmp, p, sz);
      for (char* m = p; m > q; m -= sz) __ftl_qmove(m, m - sz, sz);
      __ftl_qmove(q, tmp, sz);
    }
  }
  for (unsigned long w = 8; w < n; w *= 2)
    for (unsigned long lo = 0; lo + w < n; lo += 2 * w) {
      unsigned long mid = lo + w, hi = mid + w < n ? mid + w : n;
      char *pi = a + lo * sz, *pm = a + mid * sz, *pj = pm, *ph = a + hi * sz, *pk = tmp;
      if (cmp(pm - sz, pm, arg) <= 0) continue;
      while (pi < pm && pj < ph) {
//@cuda
        if (cmp(pi, pj, arg) > 0) __ftl_qmove(pk, pj, sz), pj += sz;
//@else
        if (cmp(pj, pi, arg) < 0) __ftl_qmove(pk, pj, sz), pj += sz;
//@end-cuda
        else __ftl_qmove(pk, pi, sz), pi += sz;
        pk += sz;
      }
      memcpy(pk, pi, (unsigned long)(pm - pi));
      memcpy(a + lo * sz, tmp, (unsigned long)(pk - tmp) + (unsigned long)(pm - pi));
    }
}
typedef int (*__compar_fn_t)(const void*, const void*);
typedef __compar_fn_t comparison_fn_t;
typedef int (*__compar_d_fn_t)(const void*, const void*, void*);
static void __ftl_qsort(char* base, unsigned long n, unsigned long sz, int (*c2)(const void*, const void*),
                        int (*c3)(const void*, const void*, void*), void* arg) {
  if (n < 2) return;
  char sb[1024];
  char* tmp = n * sz <= sizeof sb && sz <= sizeof sb ? sb : sz && n > ~0UL / sz ? 0 : (char*)malloc(n * sz);
  if (!tmp) { __ftl_qheapsort(base, n, sz, c2, c3, arg); return; }
  if (c2) __ftl_msort2(base, tmp, n, sz, c2);
  else __ftl_msort3(base, tmp, n, sz, c3, arg);
  if (tmp != sb) free(tmp);
}
void qsort(void* base, unsigned long n, unsigned long sz, int (*cmp)(const void*, const void*)) {
  __ftl_qsort((char*)base, n, sz, cmp, 0, 0);
}
void qsort_r(void* base, unsigned long n, unsigned long sz, int (*cmp)(const void*, const void*, void*), void* arg) {
  __ftl_qsort((char*)base, n, sz, 0, cmp, arg);
}
void* bsearch(const void* key, const void* base, unsigned long n, unsigned long sz, int (*cmp)(const void*, const void*)) {
  unsigned long lo = 0, hi = n;
  while (lo < hi) {
    unsigned long mid = (lo + hi) / 2;
    const char* p = (const char*)base + mid * sz;
    int c = cmp(key, p);
    if (c < 0) hi = mid;
    else if (c > 0) lo = mid + 1;
    else return (void*)p;
  }
  return 0;
}
#if defined(__aarch64__)
typedef long jmp_buf[24];
#else
typedef long jmp_buf[10];
#endif
int setjmp(long* env);
void longjmp(long* env, int v);
int __builtin_is_constant_evaluated(void) { return 0; }
#if __SIZEOF_POINTER__ == 4
#define __FTL_CO_PAD(k) int __pad##k;
#else
#define __FTL_CO_PAD(k)
#endif
struct __ftl_co_hdr {
  void (*resume)(void*);
  __FTL_CO_PAD(0)
  void (*dtor)(void*);
  __FTL_CO_PAD(1)
  void (*release)(void*);
  __FTL_CO_PAD(2)
  int state;
  char done;
  char noop;
  char heap;
  char spare;
  void* (*req_fn)(struct __ftl_co_hdr*);
  __FTL_CO_PAD(3)
  void* req_aw;
  __FTL_CO_PAD(4)
};
__thread int __ftl_co_pending;
__thread struct __ftl_co_hdr* __ftl_co_ramp;
__thread int __ftl_co_escaped;
__attribute__((noinline, noreturn, cold)) static void __ftl_co_bad(const char* what, int n) {
  __builtin_syscall(__FTL_NR_write, 2, (long)what, n);
  __builtin_syscall(__FTL_NR_exit_group, 134);
  __builtin_unreachable();
}
void __ftl_co_suspend_point(void* p) { __ftl_co_bad("ftlc runtime: coroutine suspend point outside its coroutine\n", 60); }
unsigned long __ftl_co_frame_size(unsigned long base) {
  __ftl_co_bad("ftlc runtime: coroutine frame size not computed\n", 48);
}
void* __ftl_co_alloc(long size) {
  void* p = malloc((unsigned long)size);
  if (!p) __ftl_out_of_memory();
  return p;
}
static void __ftl_co_free_frame(struct __ftl_co_hdr* h) {
  if (h->heap) h->release(h);
  else free(h);
}
static void* __ftl_co_exit_fn(struct __ftl_co_hdr* h) {
  __ftl_co_free_frame(h);
  return 0;
}
void __ftl_co_discard(void* p) { free(p); }
static void __ftl_co_go(struct __ftl_co_hdr* h) {
  for (;;) {
    h->resume(h);
    if (!__ftl_co_pending) break;
    __ftl_co_pending = 0;
    struct __ftl_co_hdr* ramp = __ftl_co_ramp;
    if (ramp == h) __ftl_co_ramp = 0;
    struct __ftl_co_hdr* n = (struct __ftl_co_hdr*)h->req_fn(h);
    if (n == h) __ftl_co_ramp = ramp;
    if (!(h = n)) break;
  }
}
void __ftl_co_begin(void* p) {
  _Static_assert(sizeof(struct __ftl_co_hdr) == 48, "coroutine.hpp's __ftl_co_poff: the promise at offset 48");
  _Static_assert(__builtin_offsetof(struct __ftl_co_hdr, state) == 24, "coroutines.cpp's state_offset");
  struct __ftl_co_hdr* saved = __ftl_co_ramp;
  __ftl_co_ramp = (struct __ftl_co_hdr*)p;
  __ftl_co_go((struct __ftl_co_hdr*)p);
  __ftl_co_ramp = saved;
}
void __ftl_co_resume(void* p, int any) {
  struct __ftl_co_hdr* h = (struct __ftl_co_hdr*)p;
  if (any && h->noop) return;
  __ftl_co_go(h);
}
void __ftl_co_destroy(void* p) {
  struct __ftl_co_hdr* h = (struct __ftl_co_hdr*)p;
  if (h->noop) return;
  if ((!h->done || h->spare == 3) && h->spare != 2) {
    h->spare = 2;
    h->resume(h);
  }
  h->dtor(p);
  __ftl_co_free_frame(h);
}
void __ftl_co_exit(void* p) {
  struct __ftl_co_hdr* h = (struct __ftl_co_hdr*)p;
  h->dtor(p);
  h->req_fn = __ftl_co_exit_fn;
  __ftl_co_pending = 1;
}
void __ftl_flush_synced(void);
void __ftl_before_stderr(void);
void __ftl_err_puts(const char* s) { __builtin_syscall(__FTL_NR_write, 2, (long)s, (long)strlen(s)); }
char* __ftl_msg_put(char* p, const char* s, unsigned long v, int num) {
  while (*s) *p++ = *s++;
  if (num) {
    if (num == 2 && (long)v < 0) *p++ = '-', v = 0UL - v;
    char t[24];
    for (int i = __ftl_fmt_u64(t, v); i < 24; i++) *p++ = t[i];
  }
  *p = 0;
  return p;
}
void __ftl_terminate_msg(const char* name, const char* what) {
  __ftl_before_stderr();
  if (!name) {
    __ftl_err_puts("terminate called without an active exception\n");
    return;
  }
  __ftl_err_puts("terminate called after throwing an instance of '");
  __ftl_err_puts(name);
  __ftl_err_puts("'\n");
  if (what) {
    __ftl_err_puts("  what():  ");
    __ftl_err_puts(what);
    __ftl_err_puts("\n");
  }
}
void abort(void) {
  __ftl_flush_synced();
  unsigned long m = 1UL << 5;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 1, (long)&m, 0, 8);
  raise(6);
  unsigned long k[4] = {0, 0x04000000UL, (unsigned long)__ftl_sig_tramp(1), 0};
  __builtin_syscall(__FTL_NR_rt_sigaction, 6, (long)k, 0, 8);
  raise(6);
  __builtin_syscall(__FTL_NR_exit_group, 134);
}
__attribute__((noreturn, cold, noinline)) void __ftl_pure_virtual(void) {
  static const char m[] = "pure virtual method called\nterminate called without an active exception\n";
  __builtin_syscall(__FTL_NR_write, 2, (long)m, (long)sizeof m - 1);
  __builtin_syscall(__FTL_NR_kill, __builtin_syscall(__FTL_NR_getpid), 6L);
  __builtin_syscall(__FTL_NR_exit_group, 134);
}
__attribute__((noreturn, cold, noinline)) void __chk_fail(void) {
  __ftl_err_puts("*** buffer overflow detected ***: terminated\n");
  abort();
  __builtin_unreachable();
}
__attribute__((noreturn, cold, noinline)) void __stack_chk_fail(void) {
  __ftl_err_puts("*** stack smashing detected ***: terminated\n");
  abort();
  __builtin_unreachable();
}
void* __memcpy_chk(void* d, const void* s, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return memcpy(d, s, n);
}
void* __memmove_chk(void* d, const void* s, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return memmove(d, s, n);
}
void* __mempcpy_chk(void* d, const void* s, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return (char*)memcpy(d, s, n) + n;
}
void* __memset_chk(void* d, int c, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return memset(d, c, n);
}
char* __stpcpy_chk(char* d, const char* s, unsigned long os) {
  unsigned long n = strlen(s);
  if (n >= os) __chk_fail();
  memcpy(d, s, n + 1);
  return d + n;
}
char* __strcpy_chk(char* d, const char* s, unsigned long os) { __stpcpy_chk(d, s, os); return d; }
char* __strncpy_chk(char* d, const char* s, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return strncpy(d, s, n);
}
char* __stpncpy_chk(char* d, const char* s, unsigned long n, unsigned long os) {
  if (n > os) __chk_fail();
  return stpncpy(d, s, n);
}
char* __strcat_chk(char* d, const char* s, unsigned long os) {
  unsigned long dn = strlen(d), sn = strlen(s);
  if (dn + sn >= os) __chk_fail();
  memcpy(d + dn, s, sn + 1);
  return d;
}
char* __strncat_chk(char* d, const char* s, unsigned long n, unsigned long os) {
  unsigned long dn = strlen(d), sn = strnlen(s, n);
  if (dn + sn >= os) __chk_fail();
  memcpy(d + dn, s, sn);
  d[dn + sn] = 0;
  return d;
}
int __vsnprintf_chk(char* s, unsigned long n, int flag, unsigned long os, const char* f, va_list ap) {
  (void)flag;
  if (n > os) __chk_fail();
  return vsnprintf(s, n, f, ap);
}
int __snprintf_chk(char* s, unsigned long n, int flag, unsigned long os, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return __vsnprintf_chk(s, n, flag, os, f, ap);
}
int __vsprintf_chk(char* s, int flag, unsigned long os, const char* f, va_list ap) {
  (void)flag;
  if (os == 0) __chk_fail();
  if (os > 0x7fffffffUL) return vsprintf(s, f, ap);
  int r = vsnprintf(s, os, f, ap);
  if (r >= 0 && (unsigned long)r >= os) __chk_fail();
  return r;
}
int __sprintf_chk(char* s, int flag, unsigned long os, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return __vsprintf_chk(s, flag, os, f, ap);
}
int __vprintf_chk(int flag, const char* f, va_list ap) {
  (void)flag;
  return vprintf(f, ap);
}
int __printf_chk(int flag, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return __vprintf_chk(flag, f, ap);
}
int __vfprintf_chk(FILE* fp, int flag, const char* f, va_list ap) {
  (void)flag;
  return vfprintf(fp, f, ap);
}
int __fprintf_chk(FILE* fp, int flag, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  return __vfprintf_chk(fp, flag, f, ap);
}
extern unsigned long* __ftl_envp;
char** __ftl_main_argv_n(long* argc) {
#if __SIZEOF_POINTER__ == 4 || defined(__ftl_host_os__)
  extern int __ftl_argc;
  extern char** __ftl_argv;
  return *argc = __ftl_argc, __ftl_argv;
#else
  unsigned long* p = __ftl_envp ? __ftl_envp - 1 : 0;
  for (unsigned long n = 0; p && n < 1000000; n++)
    if (p[-1 - (long)n] == n) return *argc = (long)n, (char**)(p - n);
  return *argc = 0, (char**)0;
#endif
}
int __ftl_assert_fail(const char* expr, const char* file, int line) {
  const char* func = file + strlen(file) + 1;
  char b[24];
  long argc;
  char** argv = __ftl_main_argv_n(&argc);
  const char* prog = argc ? argv[0] : "";
  for (const char* q = prog; *q; q++)
    if (*q == '/') prog = q + 1;
  __ftl_flush_synced();
  __ftl_before_stderr();
  if (*prog) {
    __ftl_err_puts(prog);
    __ftl_err_puts(": ");
  }
  __ftl_err_puts(file);
  __ftl_err_puts(":");
  __ftl_msg_put(b, "", (unsigned long)line, 1);
  __ftl_err_puts(b);
  __ftl_err_puts(": ");
  if (*func) {
    __ftl_err_puts(func);
    __ftl_err_puts(": ");
  }
  __ftl_err_puts("Assertion `");
  __ftl_err_puts(expr);
  __ftl_err_puts("' failed.\n");
  abort();
  return 0;
}
static void __ftl_ubsan_num(char** o, long v, int u) { *o = __ftl_msg_put(*o, "", (unsigned long)v, u ? 1 : 2); }
static void __ftl_ubsan_str(char** o, const char* s) { while (*s && *s != '\x1f') *(*o)++ = *s++; }
static void __ftl_ubsan_ty(char** o, const char* pre, const char* ty) {
  __ftl_ubsan_str(o, pre);
  __ftl_ubsan_str(o, ty);
  *(*o)++ = '\'';
}
__attribute__((cold, noinline)) void __ftl_ubsan(long how, const char* site, long a, long b) {
  static const char* __ftl_ubsan_seen[1024];
  int kind = (int)(how & 0xff), u = (how & 0x200) != 0, bits = (int)(how >> 16);
  if (how & 0x400) __builtin_trap();
  unsigned long h = ((unsigned long)site >> 3) % 1024;
  for (int k = 0; k < 1024; ++k, h = (h + 1) % 1024) {
    if (__ftl_ubsan_seen[h] == site) {
      if (how & 0x100) _exit(1);
      return;
    }
    if (!__ftl_ubsan_seen[h]) {
      __ftl_ubsan_seen[h] = site;
      break;
    }
  }
  const char* ty = site;
  while (*ty && *ty != '\x1f') ++ty;
  if (*ty) ++ty;
  char buf[(ty - site) + 1024], *o = buf;
  __ftl_ubsan_str(&o, site);
  __ftl_ubsan_str(&o, ": runtime error: ");
  switch (kind) {
    case 0: case 1: case 2:
      __ftl_ubsan_str(&o, "signed integer overflow: ");
      __ftl_ubsan_num(&o, a, u);
      __ftl_ubsan_str(&o, kind == 0 ? " + " : kind == 1 ? " - " : " * ");
      __ftl_ubsan_num(&o, b, u);
      __ftl_ubsan_ty(&o, " cannot be represented in type '", ty);
      break;
    case 3:
      __ftl_ubsan_str(&o, "negation of ");
      __ftl_ubsan_num(&o, a, u);
      __ftl_ubsan_str(&o, " cannot be represented in type '");
      __ftl_ubsan_str(&o, ty);
      __ftl_ubsan_str(&o, "'; cast to an unsigned type to negate this value to itself");
      break;
    case 4: __ftl_ubsan_str(&o, "division by zero"); break;
    case 5:
      __ftl_ubsan_str(&o, "division of ");
      __ftl_ubsan_num(&o, a, u);
      __ftl_ubsan_ty(&o, " by -1 cannot be represented in type '", ty);
      break;
    case 6:
      __ftl_ubsan_str(&o, "shift exponent ");
      __ftl_ubsan_num(&o, b, (how & 0x800) != 0);
      if (!(how & 0x800) && b < 0) {
        __ftl_ubsan_str(&o, " is negative");
        break;
      }
      __ftl_ubsan_str(&o, " is too large for ");
      __ftl_ubsan_num(&o, bits, 1);
      __ftl_ubsan_ty(&o, "-bit type '", ty);
      break;
    case 7:
      __ftl_ubsan_str(&o, "left shift of negative value ");
      __ftl_ubsan_num(&o, a, 0);
      break;
    case 8:
      __ftl_ubsan_str(&o, "left shift of ");
      __ftl_ubsan_num(&o, a, u);
      __ftl_ubsan_str(&o, " by ");
      __ftl_ubsan_num(&o, b, 1);
      __ftl_ubsan_ty(&o, " places cannot be represented in type '", ty);
      break;
    case 9: case 10: case 11: case 26:
      __ftl_ubsan_ty(&o, kind == 9 ? "load of null pointer of type '" : kind == 10 ? "store to null pointer of type '"
                         : kind == 26 ? "reference binding to null pointer of type '"
                                      : "member access within null pointer of type '", ty);
      break;
    case 12:
      __ftl_ubsan_str(&o, "index ");
      __ftl_ubsan_num(&o, a, u);
      __ftl_ubsan_ty(&o, " out of bounds for type '", ty);
      break;
    case 13:
      __ftl_ubsan_str(&o, "variable length array bound evaluates to non-positive value ");
      __ftl_ubsan_num(&o, a, u);
      break;
    case 14: __ftl_ubsan_str(&o, "execution reached the end of a value-returning function without returning a value"); break;
    case 15: __ftl_ubsan_str(&o, "execution reached an unreachable program point"); break;
    case 16: case 22:
      __ftl_ubsan_str(&o, "load of value ");
      __ftl_ubsan_num(&o, a, kind == 16 || u);
      __ftl_ubsan_ty(&o, ", which is not a valid value for type '", ty);
      break;
    case 17: __ftl_ubsan_str(&o, how & 0x800 ? "passing zero to clz(), which is not a valid argument"
                                             : "passing zero to ctz(), which is not a valid argument"); break;
    case 18: {
      double d;
      __builtin_memcpy(&d, &a, 8);
      o += snprintf(o, 64, "%g", d);
      __ftl_ubsan_ty(&o, " is outside the range of representable values of type '", ty);
      break;
    }
    case 19:
      if (b == 0 && a != 0)
        o += snprintf(o, 120, "applying non-zero offset to non-null pointer 0x%012lx produced null pointer", a);
      else
        o += snprintf(o, 120, "pointer index expression with base 0x%012lx overflowed to 0x%012lx", a, b);
      break;
    case 20:
      __ftl_ubsan_str(&o, "null pointer passed as argument ");
      __ftl_ubsan_num(&o, a, 1);
      __ftl_ubsan_str(&o, ", which is declared to never be null");
      break;
    case 21: __ftl_ubsan_str(&o, "null pointer returned from function declared to never return null"); break;
    case 23: case 24: case 25: {
      o += snprintf(o, 120, "%s misaligned address 0x%012lx for type '",
                    kind == 23 ? "load of" : kind == 24 ? "store to" : "member access within", a);
      __ftl_ubsan_str(&o, ty);
      o += snprintf(o, 120, "', which requires %ld byte alignment\n0x%012lx: note: pointer points here\n", b, a);
      unsigned long lo = (unsigned long)a - 4, size = (unsigned long)__ftl_page_size(), page = (unsigned long)a & -size;
#ifdef __FTL_NR_mincore
      unsigned char mv;
      if (__builtin_syscall(__FTL_NR_mincore, (long)page, (long)size, (long)&mv) == -12) {
        o += snprintf(o, 40, "<memory cannot be printed>");
        break;
      }
#endif
      for (unsigned long q = lo; q != lo + 32; ++q) {
        if (q < page || q >= page + size) break;
        if (q % 8 == 0) *o++ = ' ';
        o += snprintf(o, 8, " %02x", *(const unsigned char*)q);
      }
      *o++ = '\n';
      for (unsigned long q = lo; q <= (unsigned long)a; ++q) {
        if (q % 8 == 0) *o++ = ' ';
        *o++ = ' ';
        *o++ = q == (unsigned long)a ? '^' : ' ';
        *o++ = ' ';
      }
      break;
    }
    default: break;
  }
  *o++ = '\n';
  write(2, buf, (unsigned long)(o - buf));
  if (how & 0x100) _exit(1);
}
__attribute__((noinline)) int __builtin_ftl_avx2(void) { return 0; }
__attribute__((noinline)) int __builtin_ftl_gfni(void) { return 0; }
unsigned long __builtin_ftl_mulhi_u64(unsigned long a, unsigned long b) {
  unsigned long a0 = a & 0xffffffffUL, a1 = a >> 32, b0 = b & 0xffffffffUL, b1 = b >> 32;
  unsigned long p00 = a0 * b0, p01 = a0 * b1, p10 = a1 * b0, p11 = a1 * b1;
  unsigned long mid = (p00 >> 32) + (p01 & 0xffffffffUL) + (p10 & 0xffffffffUL);
  return p11 + (p01 >> 32) + (p10 >> 32) + (mid >> 32);
}
long __builtin_ftl_mulhi_s64(long a, long b) {
  unsigned long h = __builtin_ftl_mulhi_u64((unsigned long)a, (unsigned long)b);
  if (a < 0) h -= (unsigned long)b;
  if (b < 0) h -= (unsigned long)a;
  return (long)h;
}
