// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

typedef long time_t;
typedef long clock_t;
struct tm { int tm_sec; int tm_min; int tm_hour; int tm_mday; int tm_mon; int tm_year; int tm_wday; int tm_yday; int tm_isdst; long tm_gmtoff; const char* tm_zone; };
struct timespec { long tv_sec; long tv_nsec; };
long clock(void);
int timespec_get(struct timespec* ts, int base) {
  if (base != 1) return 0;
  __ftl_clock_gettime(0, (long*)ts);
  return base;
}
int mtx_timedlock(mtx_t* m, const struct timespec* ts) {
  int r = pthread_mutex_timedlock(m, ts);
  return __ftl_thrd_res(r);
}
int clock_gettime(int id, struct timespec* ts) { return (int)__ftl_sysret(__ftl_clock_gettime(id, (long*)ts)); }
struct timeval { long tv_sec; long tv_usec; };
struct timezone { int tz_minuteswest; int tz_dsttime; };
struct itimerval { struct timeval it_interval; struct timeval it_value; };
enum { ITIMER_REAL = 0, ITIMER_VIRTUAL = 1, ITIMER_PROF = 2 };
struct stat {
#if defined(__x86_64__)
  unsigned long st_dev; unsigned long st_ino; unsigned long st_nlink; unsigned st_mode; unsigned st_uid;
  unsigned st_gid; int __pad0; unsigned long st_rdev; long st_size; long st_blksize; long st_blocks;
#else
  unsigned long st_dev; unsigned long st_ino; unsigned st_mode; unsigned st_nlink; unsigned st_uid;
  unsigned st_gid; unsigned long st_rdev; unsigned long __pad1; long st_size; int st_blksize; int __pad2;
  long st_blocks;
#endif
  union { struct timespec st_atim; long st_atime; };
  union { struct timespec st_mtim; long st_mtime; };
  union { struct timespec st_ctim; long st_ctime; };
#if defined(__APPLE__)
  struct timespec st_birthtimespec;
#endif
#if defined(__x86_64__)
  long __unused[3];
#else
  unsigned __unused[2];
#endif
};
int fstat(int fd, struct stat* st);
int S_ISREG(unsigned m) { return (m & 0170000) == 0100000; }
int S_ISDIR(unsigned m) { return (m & 0170000) == 0040000; }
double difftime(long a, long b) {
  return a >= b ? (double)((unsigned long)a - (unsigned long)b) : -(double)((unsigned long)b - (unsigned long)a);
}
long __ftl_days_from_civil(long y, long m, long d) {
  y -= m <= 2;
  long era = (y >= 0 ? y : y - 399) / 400;
  long yoe = y - era * 400;
  long doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + doe - 719468;
}
__thread struct tm __ftl_tm_buf;
struct tm* gmtime_r(const long* t, struct tm* r) {
  long s = *t;
  if (s > 67768036191676799L || s < -67768040609740800L) { errno = 75; return 0; }
  long days = s / 86400, rem = s % 86400;
  if (rem < 0) { rem += 86400; days--; }
  r->tm_hour = (int)(rem / 3600);
  r->tm_min = (int)(rem / 60 % 60);
  r->tm_sec = (int)(rem % 60);
  long w = (days + 4) % 7;
  r->tm_wday = (int)(w < 0 ? w + 7 : w);
  long z = days + 719468;
  long era = (z >= 0 ? z : z - 146096) / 146097;
  long doe = z - era * 146097;
  long yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  long y = yoe + era * 400;
  long doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  long mp = (5 * doy + 2) / 153;
  long d = doy - (153 * mp + 2) / 5 + 1;
  long m = mp < 10 ? mp + 3 : mp - 9;
  y += m <= 2;
  r->tm_year = (int)(y - 1900);
  r->tm_mon = (int)(m - 1);
  r->tm_mday = (int)d;
  r->tm_yday = (int)(days - __ftl_days_from_civil(y, 1, 1));
  r->tm_isdst = 0;
  r->tm_gmtoff = 0;
  r->tm_zone = "GMT";
  return r;
}
struct tm* gmtime(const long* t) { return gmtime_r(t, &__ftl_tm_buf); }
char* getenv(const char* name);
int open(const char* path, int flags, ...);
int close(int fd);
int __ftl_tz_state;
long __ftl_tz_n;
long* __ftl_tz_when;
unsigned char* __ftl_tz_idx;
int __ftl_tz_ntypes;
long __ftl_tz_off[256];
int __ftl_tz_dst[256];
char __ftl_tz_abbr[256][16];
unsigned long __ftl_tz_be(const unsigned char* p, int n) {
  unsigned long v = 0;
  for (int i = 0; i < n; i++) v = v << 8 | p[i];
  return v;
}
static const char* __ftl_tz_phms(const char* s, long* secs) {
  long v[3] = {0, 0, 0};
  int neg = *s == '-';
  if (*s == '-' || *s == '+') s++;
  if (*s < '0' || *s > '9') return 0;
  for (int i = 0; i < 3; i++) {
    while (*s >= '0' && *s <= '9') v[i] = v[i] * 10 + (*s++ - '0');
    if (*s != ':') break;
    s++;
  }
  *secs = (v[0] * 3600 + v[1] * 60 + v[2]) * (neg ? -1 : 1);
  return s;
}
static int __ftl_tz_posix_at(const char* s, int base, long after) {
  long off[2] = {0, 0}, at[2] = {7200, 7200};
  int rule[2][3] = {{3, 2, 0}, {11, 1, 0}};
  int kind[2] = {'M', 'M'};
  for (int k = 0; k < 2 && s && *s && *s != ','; k++) {
    int n = 0;
    if (*s == '<') {
      for (s++; *s && *s != '>'; s++) if (n < 15) __ftl_tz_abbr[base + k][n++] = *s;
      if (*s == '>') s++;
    } else {
      for (; (*s | 32) >= 'a' && (*s | 32) <= 'z'; s++) if (n < 15) __ftl_tz_abbr[base + k][n++] = *s;
    }
    __ftl_tz_abbr[base + k][n] = 0;
    if (n < 3) return 2;
    off[k] = off[0] - 3600;
    if (k == 0 || (*s && *s != ',')) s = __ftl_tz_phms(s, &off[k]);
    __ftl_tz_off[base + k] = -off[k];
    __ftl_tz_dst[base + k] = k;
    __ftl_tz_ntypes = base + k + 1;
  }
  if (!s || __ftl_tz_ntypes <= base) return 2;
  for (int r = 0; r < 2 && *s; r++) {
    if (s[0] != ',') return __ftl_tz_ntypes = base + 1, 1;
    kind[r] = s[1] == 'M' || s[1] == 'J' ? s[1] : 'n';
    s += 1 + (kind[r] != 'n');
    for (int i = 0; i < (kind[r] == 'M' ? 3 : 1); i++) {
      rule[r][i] = 0;
      if (*s < '0' || *s > '9') return __ftl_tz_ntypes = base + 1, 1;
      while (*s >= '0' && *s <= '9') rule[r][i] = rule[r][i] * 10 + (*s++ - '0');
      if (i < 2 && kind[r] == 'M' && *s++ != '.') return __ftl_tz_ntypes = base + 1, 1;
    }
    if (kind[r] == 'M' ? rule[r][0] < 1 || rule[r][0] > 12 || rule[r][1] < 1 || rule[r][1] > 5 || rule[r][2] > 6
                       : rule[r][0] < (kind[r] == 'J') || rule[r][0] > 365)
      return __ftl_tz_ntypes = base + 1, 1;
    if (*s == '/' && !(s = __ftl_tz_phms(s + 1, &at[r]))) return __ftl_tz_ntypes = base + 1, 1;
  }
  if (__ftl_tz_ntypes < base + 2) return 1;
  __ftl_tz_when = (long*)realloc(__ftl_tz_when, sizeof(long) * (unsigned long)(__ftl_tz_n + 600));
  __ftl_tz_idx = (unsigned char*)realloc(__ftl_tz_idx, (unsigned long)(__ftl_tz_n + 600));
  for (long y = 1900; y < 2200; y++) {
    long when[2];
    for (int r = 0; r < 2; r++) {
      if (kind[r] != 'M') {
        long jan1 = __ftl_days_from_civil(y, 1, 1), leap = __ftl_days_from_civil(y, 3, 1) - jan1 == 60;
        long doy = kind[r] == 'J' ? rule[r][0] - 1 + (leap && rule[r][0] >= 60) : rule[r][0];
        when[r] = (jan1 + doy) * 86400 + at[r] + off[r];
        continue;
      }
      long first = __ftl_days_from_civil(y, rule[r][0], 1);
      long next = rule[r][0] == 12 ? __ftl_days_from_civil(y + 1, 1, 1) : __ftl_days_from_civil(y, rule[r][0] + 1, 1);
      long day = first + (rule[r][2] - ((first + 4) % 7 + 7) % 7 + 7) % 7 + 7 * (rule[r][1] - 1);
      when[r] = (day >= next ? day - 7 : day) * 86400 + at[r] + off[r];
    }
    int south = when[1] < when[0];
    for (int h = 0; h < 2; h++) {
      if (when[h ^ south] <= after) continue;
      __ftl_tz_when[__ftl_tz_n] = when[h ^ south];
      __ftl_tz_idx[__ftl_tz_n++] = (unsigned char)(base + (h ^ !south));
    }
  }
  return 1;
}
static int __ftl_tz_posix(const char* s) {
  __ftl_tz_n = 0;
  __ftl_tz_ntypes = 0;
  return __ftl_tz_posix_at(s, 0, -0x7fffffffffffffffL - 1);
}
static char __ftl_tz_seen[256];
static int __ftl_tz_key(char* k) {
  const char* tz = getenv("TZ");
  unsigned long n = tz ? strlen(tz) : 0;
  if (n + 2 > sizeof __ftl_tz_seen) return 0;
  k[0] = tz ? '=' : '-';
  memcpy(k + 1, tz ? tz : "", n + 1);
  return 1;
}
#if defined(__ftl_windows__)
int __ftl_win_zone(char* rule);
#endif
int __ftl_tz_read(void) {
  if (!__ftl_tz_key(__ftl_tz_seen)) __ftl_tz_seen[0] = 0;
  const char* tz = getenv("TZ");
  char path[512];
  if (tz && !*tz) return 2;
  if (tz && *tz == ':') tz++;
  int dotdot = 0;
  for (const char* q = tz; q && *q && !dotdot; q++) dotdot = q[0] == '.' && q[1] == '.' && q[2] == '/';
  if (tz && __ftl_auxval(23) && ((*tz == '/' && strcmp(tz, "/etc/localtime")) || dotdot)) return __ftl_tz_posix(tz);
  const char* dir = tz && *tz == '/' ? "" : tz && *tz ? "/usr/share/zoneinfo/" : "/etc/localtime";
  unsigned long k = 0;
  for (; *dir; dir++) path[k++] = *dir;
  for (const char* q = tz && *tz ? tz : ""; *q && k < sizeof path - 1; q++) path[k++] = *q;
  path[k] = 0;
#if defined(__ftl_windows__)
  int fd = tz ? open(path, 0) : -1;
  char zone[96];
  if (fd < 0 && (!tz || (strchr(tz, '/') && !strchr(tz, ',')))) return __ftl_win_zone(zone) ? __ftl_tz_posix(zone) : 2;
#else
  int fd = open(path, 0);
#endif
  if (fd < 0) return __ftl_tz_posix(tz);
  unsigned long cap = 1 << 16, n = 0;
  unsigned char* b = (unsigned char*)malloc(cap);
  for (;;) {
    if (b && n == cap) {
      unsigned char* g = cap < (1ul << 18) ? (unsigned char*)realloc(b, cap *= 2) : 0;
      if (!g) free(b);
      b = g;
    }
    if (!b) {
      close(fd);
      return 2;
    }
    long r = read(fd, b + n, cap - n);
    if (r <= 0) break;
    n += (unsigned long)r;
    if (n >= 4 && memcmp(b, "TZif", 4) != 0) break;
  }
  close(fd);
  if (n < 44 || memcmp(b, "TZif", 4) != 0) {
    free(b);
    return 2;
  }
  unsigned long p = 0;
  int tsize = 4;
  for (int pass = 0; pass < 2; pass++) {
    unsigned long isut = __ftl_tz_be(b + p + 20, 4), isstd = __ftl_tz_be(b + p + 24, 4), leap = __ftl_tz_be(b + p + 28, 4);
    unsigned long tcnt = __ftl_tz_be(b + p + 32, 4), ycnt = __ftl_tz_be(b + p + 36, 4), ccnt = __ftl_tz_be(b + p + 40, 4);
    unsigned long body = p + 44;
    unsigned long size = tcnt * tsize + tcnt + ycnt * 6 + ccnt + leap * (tsize + 4) + isstd + isut;
    if (body + size > n || ycnt == 0 || ycnt > 256) {
      free(b);
      return 2;
    }
    if (pass == 0 && b[4] >= '2') {
      p = body + size;
      tsize = 8;
      if (p + 44 > n || memcmp(b + p, "TZif", 4) != 0) {
        free(b);
        return 2;
      }
      continue;
    }
    __ftl_tz_n = (long)tcnt;
    __ftl_tz_when = (long*)malloc(sizeof(long) * (tcnt + 1));
    __ftl_tz_idx = (unsigned char*)malloc(tcnt + 1);
    for (unsigned long i = 0; i < tcnt; i++) {
      unsigned long v = __ftl_tz_be(b + body + i * tsize, tsize);
      __ftl_tz_when[i] = tsize == 4 ? (long)(int)(unsigned)v : (long)v;
      __ftl_tz_idx[i] = b[body + tcnt * tsize + i];
    }
    unsigned long q = body + tcnt * tsize + tcnt, chars = q + ycnt * 6;
    __ftl_tz_ntypes = (int)ycnt;
    for (unsigned long i = 0; i < ycnt; i++) {
      __ftl_tz_off[i] = (long)(int)(unsigned)__ftl_tz_be(b + q + i * 6, 4);
      __ftl_tz_dst[i] = b[q + i * 6 + 4];
      unsigned ai = b[q + i * 6 + 5];
      int k = 0;
      for (; k < 15 && ai + k < ccnt && b[chars + ai + k]; k++) __ftl_tz_abbr[i][k] = (char)b[chars + ai + k];
      __ftl_tz_abbr[i][k] = 0;
    }
    for (unsigned long i = 0; i < tcnt; i++)
      if (__ftl_tz_idx[i] >= ycnt) __ftl_tz_idx[i] = 0;
    unsigned long f = body + size;
    if (tsize == 8 && f < n && b[f] == '\n' && ycnt <= 254 && tcnt) {
      char rule[128];
      unsigned long k = 0;
      for (f++; k < sizeof rule - 1 && f < n && b[f] != '\n'; f++) rule[k++] = (char)b[f];
      rule[k] = 0;
      if (k) __ftl_tz_posix_at(rule, (int)ycnt, __ftl_tz_when[tcnt - 1]);
      if (__ftl_tz_ntypes < (int)ycnt) __ftl_tz_ntypes = (int)ycnt;
    }
    free(b);
    return 1;
  }
  free(b);
  return 2;
}
int __ftl_tz_mu;
__attribute__((noinline)) int __ftl_tz_type(long t) {
  long lo = 0, hi = __ftl_tz_n;
  while (lo < hi) {
    long mid = (lo + hi) / 2;
    if (__ftl_tz_when[mid] <= t) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0) return __ftl_tz_idx[lo - 1];
  for (int i = 0; i < __ftl_tz_ntypes; i++)
    if (!__ftl_tz_dst[i]) return i;
  return 0;
}
long timezone;
int daylight;
char* tzname[2] = {"GMT", "GMT"};
static void __ftl_tz_set(void) {
  free(__ftl_tz_when);
  free(__ftl_tz_idx);
  __ftl_tz_when = 0;
  __ftl_tz_idx = 0;
  __ftl_tz_n = 0;
  __FTL_STORE4(&__ftl_tz_state, __ftl_tz_read());
  timezone = 0, daylight = 0, tzname[0] = tzname[1] = "UTC";
  for (int i = 0; __ftl_tz_state == 1 && i < __ftl_tz_ntypes; i++)
    if (__ftl_tz_dst[i]) daylight = 1, tzname[1] = __ftl_tz_abbr[i];
    else timezone = -__ftl_tz_off[i], tzname[0] = __ftl_tz_abbr[i];
  if (!daylight) tzname[1] = tzname[0];
}
void tzset(void) {
  char now[sizeof __ftl_tz_seen];
  __ftl_mutex_lock(&__ftl_tz_mu);
  if (!(__ftl_tz_state && __ftl_tz_key(now) && now[0] == '=' && !strcmp(now, __ftl_tz_seen))) __ftl_tz_set();
  __ftl_mutex_unlock(&__ftl_tz_mu);
}
void __ftl_tz_load(void) {
  if (__FTL_LOAD4(&__ftl_tz_state)) return;
  __ftl_mutex_lock(&__ftl_tz_mu);
  if (!__ftl_tz_state) __ftl_tz_set();
  __ftl_mutex_unlock(&__ftl_tz_mu);
}
static void __ftl_tz_hold(int on) {
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    if (on) __ftl_mutex_lock(&__ftl_tz_mu);
    else __ftl_mutex_unlock(&__ftl_tz_mu);
  }
}
struct tm* localtime_r(const long* t, struct tm* r) {
  __ftl_tz_load();
  if (__ftl_tz_state != 1) {
    if (!gmtime_r(t, r)) return 0;
    r->tm_zone = "UTC";
    return r;
  }
  __ftl_tz_hold(1);
  int ty = __ftl_tz_type(*t);
  long lt = *t + __ftl_tz_off[ty];
  if (gmtime_r(&lt, r)) r->tm_isdst = __ftl_tz_dst[ty], r->tm_gmtoff = __ftl_tz_off[ty], r->tm_zone = __ftl_tz_abbr[ty];
  else r = 0;
  __ftl_tz_hold(0);
  return r;
}
static void __ftl_tz_follow(void) {
  char now[sizeof __ftl_tz_seen];
  if (__FTL_LOAD4(&__ftl_tz_state) && __ftl_tz_key(now) && strcmp(now, __ftl_tz_seen)) tzset();
}
struct tm* localtime(const long* t) {
  __ftl_tz_follow();
  return localtime_r(t, &__ftl_tm_buf);
}
static long __ftl_tm_seconds(const struct tm* tm) {
  long mon = tm->tm_mon, y = tm->tm_year + 1900L;
  y += mon / 12;
  mon %= 12;
  if (mon < 0) { mon += 12; y--; }
  return (__ftl_days_from_civil(y, mon + 1, 1) + tm->tm_mday - 1) * 86400 + tm->tm_hour * 3600L + tm->tm_min * 60L + tm->tm_sec;
}
long timegm(struct tm* tm) {
  long t = __ftl_tm_seconds(tm);
  return gmtime_r(&t, tm) ? t : -1;
}
static int __ftl_tz_fits(long guess, int ty) { return __ftl_tz_off[__ftl_tz_type(guess - __ftl_tz_off[ty])] == __ftl_tz_off[ty]; }
static long __ftl_mktime_off;
long mktime(struct tm* tm) {
  int isdst = tm->tm_isdst;
  long guess = __ftl_tm_seconds(tm);
  __ftl_tz_follow();
  __ftl_tz_load();
  if (__ftl_tz_state != 1) return localtime_r(&guess, tm) ? guess : -1;
  __ftl_tz_hold(1);
  int a = __ftl_tz_type(guess - 86400), b = __ftl_tz_type(guess + 86400), fa = __ftl_tz_fits(guess, a);
  long da = __ftl_tz_off[a] - __ftl_mktime_off, db = __ftl_tz_off[b] - __ftl_mktime_off;
  int ty = !__ftl_tz_fits(guess, b) || (fa && (da < 0 ? -da : da) < (db < 0 ? -db : db)) ? a : b;
  if (isdst >= 0 && (__ftl_tz_dst[ty] != 0) != (isdst > 0)) {
    int want = isdst > 0, found = -1;
    if ((__ftl_tz_dst[a] != 0) == want && __ftl_tz_fits(guess, a)) found = a;
    for (long k = 0; found < 0 && k <= 60; k++)
      for (int sgn = -1; sgn <= 1 && found < 0; sgn += 2) {
        int c = __ftl_tz_type(guess + sgn * k * 7 * 86400);
        if ((__ftl_tz_dst[c] != 0) == want) found = c;
      }
    if (found >= 0) ty = found;
  }
  long t = guess - __ftl_tz_off[ty];
  __ftl_mktime_off = __ftl_tz_off[ty];
  __ftl_tz_hold(0);
  return localtime_r(&t, tm) ? t : -1;
}
const char* __ftl_wday_name[7] = {"Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"};
const char* __ftl_mon_name[12] = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"};
int __ftl_fmt_u64(char* b, unsigned long v);
static char* __ftl_tf(char* p, const char* pat, long v0, long v1, long v2) {
  long v[3] = {v0, v1, v2};
  int k = 0;
  for (; *pat; pat++) {
    int w = *pat == 'Z' || *pat == 'z' || *pat == 'B' ? 2 : *pat == 'T' ? 3 : *pat == 'D' ? 0 : -1;
    if (w < 0) {
      *p++ = *pat;
      continue;
    }
    long x = v[k++];
    char t[24], *e = t + 24, *d = t + __ftl_fmt_u64(t, x < 0 ? 0UL - (unsigned long)x : (unsigned long)x);
    long len = (e - d) + (x < 0 && *pat != 'z');
    if (*pat != 'Z' && *pat != 'z') for (; len < w; len++) *p++ = ' ';
    if (x < 0) *p++ = '-';
    for (; len < w; len++) *p++ = '0';
    while (d < e) *p++ = *d++;
  }
  *p = 0;
  return p;
}
static char* __ftl_tf3(char* p, const char* s) {
  for (int k = 0; k < 3 && s[k]; k++) *p++ = s[k];
  *p = 0;
  return p;
}
static const char* __ftl_day_s(int d, const char* bad) { return (unsigned)d < 7 ? __ftl_wday_name[d] : bad; }
static const char* __ftl_mon_s(int m, const char* bad) { return (unsigned)m < 12 ? __ftl_mon_name[m] : bad; }
unsigned long strftime(char* out, unsigned long max, const char* f, const struct tm* t) {
  char buf[96];
  unsigned long n = 0;
#define __FTL_PUT(c) do { if (n + 1 >= max) return 0; out[n++] = (char)(c); } while (0)
#define __FTL_NUM(v, w, p) (isnum = 1, nv = (v), nw = (w), np = (p))
  for (; *f; f++) {
    if (*f != '%') {
      __FTL_PUT(*f);
      continue;
    }
    const char* pct = f++;
    int flag = 0, up = 0, swap = 0;
    long width = -1;
    for (;; f++)
      if (*f == '-' || *f == '_' || *f == '0') flag = *f;
      else if (*f == '^') up = 1;
      else if (*f == '#') swap = 1;
      else break;
    if (*f >= '1' && *f <= '9')
      for (width = 0; *f >= '0' && *f <= '9'; f++) width = width < 100000 ? width * 10 + (*f - '0') : width;
    if (*f == 'E' || *f == 'O') f++;
    const char* s = buf;
    buf[0] = 0;
    int isnum = 0, nw = 2, np = '0';
    long nv = 0, y = t->tm_year + 1900L;
    int h12 = t->tm_hour % 12 == 0 ? 12 : t->tm_hour % 12;
    int wd = t->tm_wday, yd = t->tm_yday;
    switch (*f) {
      case 'Y': __FTL_NUM(y, 1, '0'); break;
      case 'C': __FTL_NUM(y >= 0 ? y / 100 : -((99 - y) / 100), 1, '0'); break;
      case 'y': __FTL_NUM((y % 100 + 100) % 100, 2, '0'); break;
      case 'm': __FTL_NUM(t->tm_mon + 1, 2, '0'); break;
      case 'd': __FTL_NUM(t->tm_mday, 2, '0'); break;
      case 'e': __FTL_NUM(t->tm_mday, 2, ' '); break;
      case 'H': __FTL_NUM(t->tm_hour, 2, '0'); break;
      case 'k': __FTL_NUM(t->tm_hour, 2, ' '); break;
      case 'I': __FTL_NUM(h12, 2, '0'); break;
      case 'l': __FTL_NUM(h12, 2, ' '); break;
      case 'M': __FTL_NUM(t->tm_min, 2, '0'); break;
      case 'S': __FTL_NUM(t->tm_sec, 2, '0'); break;
      case 'j': __FTL_NUM(yd + 1, 3, '0'); break;
      case 'u': __FTL_NUM(((long)wd + 6) % 7 + 1, 1, '0'); break;
      case 'w': __FTL_NUM(wd, 1, '0'); break;
      case 'U': __FTL_NUM((yd + 7 - wd) / 7, 2, '0'); break;
      case 'W': __FTL_NUM((yd + 7 - (wd + 6) % 7) / 7, 2, '0'); break;
      case 'p': s = t->tm_hour < 12 ? "AM" : "PM"; break;
      case 'P': s = t->tm_hour < 12 ? "am" : "pm"; up = 0; break;
      case 'a': __ftl_tf3(buf, __ftl_day_s(wd, "?")); break;
      case 'A': s = __ftl_day_s(wd, "?"); break;
      case 'b': case 'h': __ftl_tf3(buf, __ftl_mon_s(t->tm_mon, "?")); break;
      case 'B': s = __ftl_mon_s(t->tm_mon, "?"); break;
      case 'G': case 'g': case 'V': {
        long wy = y, back = ((long)wd + 6) % 7;
        if (back < 0) back += 7;
        long thu = (long)yd - back + 3;
        if (thu < 0) {
          wy--;
          thu += (wy % 4 == 0 && (wy % 100 != 0 || wy % 400 == 0)) ? 366 : 365;
        } else {
          long len = (wy % 4 == 0 && (wy % 100 != 0 || wy % 400 == 0)) ? 366 : 365;
          if (thu >= len) thu -= len, wy++;
        }
        if (*f == 'G') __FTL_NUM(wy, 1, '0');
        else if (*f == 'g') __FTL_NUM((wy % 100 + 100) % 100, 2, '0');
        else __FTL_NUM(thu / 7 + 1, 2, '0');
        break;
      }
      case 'F': __ftl_tf(buf, "D-Z-Z", y, t->tm_mon + 1, t->tm_mday); break;
      case 'T': case 'X': __ftl_tf(buf, "Z:Z:Z", t->tm_hour, t->tm_min, t->tm_sec); break;
      case 'R': __ftl_tf(buf, "Z:Z", t->tm_hour, t->tm_min, 0); break;
      case 'r': __ftl_tf(buf, t->tm_hour < 12 ? "Z:Z:Z AM" : "Z:Z:Z PM", h12, t->tm_min, t->tm_sec); break;
      case 'D': case 'x': __ftl_tf(buf, "Z/Z/Z", t->tm_mon + 1, t->tm_mday, (y % 100 + 100) % 100); break;
      case 'c':
      {
        char* p = __ftl_tf3(buf, __ftl_day_s(wd, "?"));
        *p++ = ' ';
        p = __ftl_tf3(p, __ftl_mon_s(t->tm_mon, "?"));
        __ftl_tf(__ftl_tf(p, " B Z:Z", t->tm_mday, t->tm_hour, t->tm_min), ":Z D", t->tm_sec, y, 0);
      }
        break;
      case 'Z':
        s = t->tm_zone && *t->tm_zone ? t->tm_zone : (tzset(), t->tm_isdst < 0 ? "" : t->tm_isdst > 1 ? "?" : tzname[t->tm_isdst]);
        break;
      case 'z': {
        long g = t->tm_gmtoff, a = g < 0 ? -g : g;
        __ftl_tf(buf, g < 0 ? "-ZZ" : "+ZZ", a / 3600, a / 60 % 60, 0);
        break;
      }
      case 's': {
        struct tm c = *t;
        __FTL_NUM(mktime(&c), 1, '0');
        break;
      }
      case 'n': s = "\n"; break;
      case 't': s = "\t"; break;
      case '%': s = "%"; break;
      default: {
        long len = (*f ? f + 1 : f) - pct;
        for (; len < width; len++) __FTL_PUT(' ');
        for (const char* q = pct; q < f; q++) __FTL_PUT(*q);
        if (*f) __FTL_PUT(*f);
        else f--;
        continue;
      }
    }
    if (isnum) {
      char d[24];
      int at = __ftl_fmt_u64(d, nv < 0 ? 0UL - (unsigned long)nv : (unsigned long)nv);
      int pad = flag == '_' || flag == '-' ? ' ' : flag == '0' ? '0' : np;
      long w = width >= 0 ? width : flag == '-' ? 0 : nw, len = 24 - at + (nv < 0);
      if (pad == ' ') for (; len < w; len++) __FTL_PUT(' ');
      if (nv < 0) __FTL_PUT('-');
      for (; len < w; len++) __FTL_PUT('0');
      for (; at < 24; at++) __FTL_PUT(d[at]);
      continue;
    }
    int lower = swap && (*f == 'p' || *f == 'Z');
    up |= swap && !lower && (*f == 'a' || *f == 'A' || *f == 'b' || *f == 'B' || *f == 'h');
    for (long len = (long)strlen(s); len < width; len++) __FTL_PUT(flag == '0' ? '0' : ' ');
    for (; *s; s++) __FTL_PUT(up && *s >= 'a' && *s <= 'z' ? *s - 32 : lower && *s >= 'A' && *s <= 'Z' ? *s + 32 : *s);
  }
#undef __FTL_PUT
#undef __FTL_NUM
  if (n < max) out[n] = 0;
  return n;
}
__thread char __ftl_asctime_buf[72];
char* asctime(const struct tm* t) {
  char* b = __ftl_asctime_buf;
  if (!t || t->tm_year > 2147483647 - 1900) {
    errno = t ? 75 : 22;
    return 0;
  }
  __ftl_tf3(b, __ftl_day_s(t->tm_wday, "???"));
  b[3] = ' ';
  __ftl_tf3(b + 4, __ftl_mon_s(t->tm_mon, "???"));
  b = __ftl_tf(b + 7, "T z:z", t->tm_mday, t->tm_hour, t->tm_min);
  __ftl_tf(b, ":z D\n", t->tm_sec, t->tm_year + 1900, 0);
  return __ftl_asctime_buf;
}
char* ctime(const long* t) { return asctime(localtime(t)); }
char* asctime_r(const struct tm* t, char* buf) {
  const char* s = asctime(t);
  if (!s) return 0;
  if (strlen(s) >= 26) {
    memcpy(buf, s, 25);
    buf[25] = 0;
    errno = 75;
    return 0;
  }
  return strcpy(buf, s);
}
char* ctime_r(const long* t, char* buf) {
  struct tm l;
  return asctime_r(localtime_r(t, &l), buf);
}
