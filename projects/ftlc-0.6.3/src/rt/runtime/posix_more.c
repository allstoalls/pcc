// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

struct __ftl_mstream { char** bufp; unsigned long* sizep; char* buf; unsigned long size; int own, writable, wide; };
struct __ftl_mstream* __ftl_mstreams[__FTL_STREAMS];
int __ftl_mstream_sync(long fd, int closing) {
  if (fd < 0) {
    for (long i = 3; i < __FTL_STREAMS; i++) if (__ftl_mstreams[i]) __ftl_mstream_sync(i, 0);
    return 0;
  }
  struct __ftl_mstream* m = fd < __FTL_STREAMS ? __ftl_mstreams[fd] : 0;
  if (!m) return 0;
  int full = 0;
  struct __ftl_stream* r = &__ftl_files[fd];
  if (r->wn) __ftl_wflush(fd, r);
  long len = __builtin_syscall(__FTL_NR_lseek, fd, 0, 2);
  if (len < 0) len = 0;
  if (m->bufp) {
    char* d = (char*)malloc((unsigned long)len + 4);
    long k = len ? __builtin_syscall(__FTL_NR_pread64, fd, (long)d, len, 0) : 0, n = r->pos < len ? r->pos : len;
    memset(d + (k > 0 ? k : 0), 0, 4);
    free(m->buf);
    m->buf = *m->bufp = d;
    *m->sizep = (unsigned long)(m->wide ? n / 4 : n);
    if (closing) memset(d + n, 0, m->wide ? 4 : 1);
  } else if (m->writable && m->size) {
    long n = len < (long)m->size ? len : (long)m->size;
    full = len > (long)m->size;
    long k = n ? __builtin_syscall(__FTL_NR_pread64, fd, (long)m->buf, n, 0) : 0;
    if (k >= 0 && k < (long)m->size) m->buf[k] = 0;
    else if (k == (long)m->size && m->writable == 2 && m->buf[k - 1]) m->buf[k - 1] = 0;
  }
  if (closing) {
    if (m->own) free(m->buf);
    free(m);
    __ftl_mstreams[fd] = 0;
  }
  return full;
}
extern long (*__ftl_mstream_size)(long fd);
static long __ftl_mstream_cap(long fd) {
  struct __ftl_mstream* m = fd >= 0 && fd < __FTL_STREAMS ? __ftl_mstreams[fd] : 0;
  return m && !m->bufp ? (long)m->size : -1;
}
FILE* __ftl_mstream_open(struct __ftl_mstream* m, const char* init, long n, int readable) {
  long fd = __ftl_above_std(__builtin_syscall(__FTL_NR_memfd_create, (long)"memstream", 1), 1);
  if (fd >= __FTL_STREAMS) __builtin_syscall(__FTL_NR_close, fd);
  if (fd < 0 || fd >= __FTL_STREAMS) {
    errno = fd < 0 ? (int)-fd : 24;
    if (m->own) free(m->buf);
    free(m);
    return 0;
  }
  __ftl_write_fd(fd, init, n);
  struct __ftl_stream* r = &__ftl_files[fd];
  __ftl_fbuf_free(r);
  memset(r, 0, sizeof *r);
  r->used = 1;
  r->readable = readable;
  __ftl_mstreams[fd] = m;
  __ftl_mstream_hook = __ftl_mstream_sync;
  __ftl_mstream_size = __ftl_mstream_cap;
  return (FILE*)(fd + 1);
}
FILE* fmemopen(void* buf, unsigned long size, const char* mode) {
  struct __ftl_mstream* m = (struct __ftl_mstream*)calloc(1, sizeof(struct __ftl_mstream));
  m->buf = (char*)buf;
  m->size = size;
  m->writable = mode[0] == 'w' ? 2 : mode[0] != 'r' || strchr(mode, '+') != 0;
  if (!buf) {
    m->buf = (char*)calloc(1, size + 1);
    m->own = 1;
  }
  long n = mode[0] == 'r' ? (long)size : mode[0] == 'a' ? (long)strnlen(m->buf, size) : 0;
  if (mode[0] == 'w' && size) m->buf[0] = 0;
  FILE* f = __ftl_mstream_open(m, m->buf, n, mode[0] == 'r' || strchr(mode, '+') != 0);
  if (f && mode[0] == 'a') {
    __ftl_files[(long)f - 1].pos = n;
    __ftl_files[(long)f - 1].append = 1;
    __builtin_syscall(__FTL_NR_fcntl, (long)f - 1, 4, 1024);
  }
  return f;
}
static FILE* __ftl_memstream(char** bufp, unsigned long* sizep, int wide) {
  struct __ftl_mstream* m = (struct __ftl_mstream*)calloc(1, sizeof(struct __ftl_mstream));
  m->bufp = bufp;
  m->sizep = sizep;
  m->wide = wide;
  m->buf = *bufp = (char*)calloc(1, 4);
  *sizep = 0;
  return __ftl_mstream_open(m, 0, 0, 0);
}
FILE* open_memstream(char** bufp, unsigned long* sizep) { return __ftl_memstream(bufp, sizep, 0); }
FILE* open_wmemstream(int** bufp, unsigned long* sizep) {
  FILE* f = __ftl_memstream((char**)bufp, sizep, 1);
  if (f) __ftl_files[(long)f - 1].orient = 1, __ftl_files[(long)f - 1].wmode = 4 | 8;
  return f;
}
int clearenv(void) {
  environ = 0;
  return 0;
}
char* inet_ntoa(struct in_addr a) {
  static char buf[16];
  return (char*)inet_ntop(2, &a, buf, sizeof buf);
}
struct __ftl_qelem { struct __ftl_qelem *next, *prev; };
void insque(void* e, void* pred) {
  struct __ftl_qelem *q = (struct __ftl_qelem*)e, *p = (struct __ftl_qelem*)pred;
  if (!p) {
    q->next = q->prev = 0;
    return;
  }
  q->next = p->next;
  q->prev = p;
  p->next = q;
  if (q->next) q->next->prev = q;
}
void remque(void* e) {
  struct __ftl_qelem* q = (struct __ftl_qelem*)e;
  if (q->next) q->next->prev = q->prev;
  if (q->prev) q->prev->next = q->next;
}
struct mntent { char *mnt_fsname, *mnt_dir, *mnt_type, *mnt_opts; int mnt_freq, mnt_passno; };
FILE* setmntent(const char* path, const char* mode) { return fopen(path, mode); }
int endmntent(FILE* f) {
  if (f) fclose(f);
  return 1;
}
static char* __ftl_mnt_field(char** s) {
  char *p = *s, *f, *o;
  while (*p == ' ' || *p == '\t') p++;
  for (f = o = p; *p && *p != ' ' && *p != '\t'; p++)
    if (p[0] == '\\' && p[1] >= '0' && p[1] <= '3' && p[2] >= '0' && p[2] <= '7' && p[3] >= '0' && p[3] <= '7') {
      *o++ = (char)((p[1] - '0') << 6 | (p[2] - '0') << 3 | (p[3] - '0'));
      p += 3;
    } else *o++ = *p;
  if (*p) p++;
  *o = 0;
  *s = p;
  return f;
}
struct mntent* getmntent_r(FILE* f, struct mntent* m, char* buf, int n) {
  while (fgets(buf, n, f)) {
    char* s = buf;
    buf[strcspn(buf, "\n")] = 0;
    while (*s == ' ' || *s == '\t') s++;
    if (!*s || *s == '#') continue;
    m->mnt_fsname = __ftl_mnt_field(&s);
    m->mnt_dir = __ftl_mnt_field(&s);
    m->mnt_type = __ftl_mnt_field(&s);
    m->mnt_opts = __ftl_mnt_field(&s);
    m->mnt_freq = (int)strtol(s, &s, 10);
    m->mnt_passno = (int)strtol(s, &s, 10);
    return m;
  }
  return 0;
}
struct mntent* getmntent(FILE* f) {
  static struct mntent m;
  static char buf[4096];
  return getmntent_r(f, &m, buf, sizeof buf);
}
int addmntent(FILE* f, const struct mntent* m) {
  fseek(f, 0, 2);
  const char* fields[4] = {m->mnt_fsname, m->mnt_dir, m->mnt_type, m->mnt_opts};
  for (int i = 0; i < 4; i++) {
    for (const char* p = fields[i]; *p; p++)
      if (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\\') fprintf(f, "\\%03o", *p);
      else fputc(*p, f);
    fputc(' ', f);
  }
  return fprintf(f, "%d %d\n", m->mnt_freq, m->mnt_passno) < 0;
}
char* hasmntopt(const struct mntent* m, const char* opt) {
  unsigned long n = strlen(opt);
  for (char* p = m->mnt_opts; p && *p;) {
    if (!strncmp(p, opt, n) && (p[n] == 0 || p[n] == ',' || p[n] == '=')) return p;
    p = strchr(p, ',');
    if (p) p++;
  }
  return 0;
}
struct __ftl_flock __ftl_flocks[__FTL_STREAMS + 1];
static int __ftl_flock_slot(FILE* f) { long i = (long)f; return i > 0 && i <= __FTL_STREAMS ? (int)i : 0; }
int ftrylockfile(FILE* f) {
  int i = __ftl_flock_slot(f), me = __ftl_gettid();
  if (__FTL_LOAD4(&__ftl_flocks[i].owner) == me) return __ftl_flocks[i].depth++, 0;
  if (__FTL_CAS4(&__ftl_flocks[i].owner, 0, me) != 0) return -1;
  __ftl_flocks[i].depth = 1;
  return 0;
}
void flockfile(FILE* f) {
  int i = __ftl_flock_slot(f);
  for (int o; ftrylockfile(f);) {
    __FTL_XADD4(&__ftl_flocks[i].waiters, 1);
    if ((o = __FTL_LOAD4(&__ftl_flocks[i].owner))) __ftl_futex_wait(&__ftl_flocks[i].owner, o);
    __FTL_XADD4(&__ftl_flocks[i].waiters, -1);
  }
}
void funlockfile(FILE* f) {
  int i = __ftl_flock_slot(f);
  if (__FTL_LOAD4(&__ftl_flocks[i].owner) != __ftl_gettid() || --__ftl_flocks[i].depth) return;
  __FTL_XCHG4(&__ftl_flocks[i].owner, 0);
  if (__FTL_LOAD4(&__ftl_flocks[i].waiters)) __ftl_futex_wake(&__ftl_flocks[i].owner, 0x7fffffff);
}
typedef int VISIT;
struct __ftl_tsnode { const void* key; struct __ftl_tsnode* l; struct __ftl_tsnode* r; int h; };
static int __ftl_ts_h(struct __ftl_tsnode* n) { return n ? n->h : 0; }
static void __ftl_ts_upd(struct __ftl_tsnode* n) {
  int a = __ftl_ts_h(n->l), b = __ftl_ts_h(n->r);
  n->h = (a > b ? a : b) + 1;
}
static struct __ftl_tsnode* __ftl_ts_rot(struct __ftl_tsnode* n, int right) {
  struct __ftl_tsnode* c = right ? n->l : n->r;
  if (right) { n->l = c->r; c->r = n; }
  else { n->r = c->l; c->l = n; }
  __ftl_ts_upd(n);
  __ftl_ts_upd(c);
  return c;
}
static struct __ftl_tsnode* __ftl_ts_balance(struct __ftl_tsnode* n) {
  int a = __ftl_ts_h(n->l), b = __ftl_ts_h(n->r);
  if (a > b + 1) {
    if (__ftl_ts_h(n->l->r) > __ftl_ts_h(n->l->l)) n->l = __ftl_ts_rot(n->l, 0);
    return __ftl_ts_rot(n, 1);
  }
  if (b > a + 1) {
    if (__ftl_ts_h(n->r->l) > __ftl_ts_h(n->r->r)) n->r = __ftl_ts_rot(n->r, 1);
    return __ftl_ts_rot(n, 0);
  }
  __ftl_ts_upd(n);
  return n;
}
static struct __ftl_tsnode* __ftl_ts_ins(struct __ftl_tsnode* n, const void* key, int (*cmp)(const void*, const void*), struct __ftl_tsnode** got) {
  if (!n) {
    n = (struct __ftl_tsnode*)malloc(sizeof(struct __ftl_tsnode));
    *got = n;
    if (!n) return 0;
    n->key = key;
    n->l = n->r = 0;
    n->h = 1;
    return n;
  }
  int c = cmp(key, n->key);
  if (!c) { *got = n; return n; }
  if (c < 0) {
    struct __ftl_tsnode* t = __ftl_ts_ins(n->l, key, cmp, got);
    if (t) n->l = t;
  } else {
    struct __ftl_tsnode* t = __ftl_ts_ins(n->r, key, cmp, got);
    if (t) n->r = t;
  }
  return __ftl_ts_balance(n);
}
void* tsearch(const void* key, void** rootp, int (*cmp)(const void*, const void*)) {
  if (!rootp) return 0;
  struct __ftl_tsnode* got = 0;
  struct __ftl_tsnode* t = __ftl_ts_ins((struct __ftl_tsnode*)*rootp, key, cmp, &got);
  if (t) *rootp = t;
  return got;
}
void* tfind(const void* key, void* const* rootp, int (*cmp)(const void*, const void*)) {
  struct __ftl_tsnode* n = rootp ? (struct __ftl_tsnode*)*rootp : 0;
  while (n) {
    int c = cmp(key, n->key);
    if (!c) return n;
    n = c < 0 ? n->l : n->r;
  }
  return 0;
}
static struct __ftl_tsnode* __ftl_ts_delmin(struct __ftl_tsnode* n, const void** key) {
  if (!n->l) {
    struct __ftl_tsnode* r = n->r;
    *key = n->key;
    free(n);
    return r;
  }
  n->l = __ftl_ts_delmin(n->l, key);
  return __ftl_ts_balance(n);
}
static struct __ftl_tsnode* __ftl_ts_del(struct __ftl_tsnode* n, const void* key, int (*cmp)(const void*, const void*), struct __ftl_tsnode* parent, void** ret) {
  if (!n) return 0;
  int c = cmp(key, n->key);
  if (c < 0) n->l = __ftl_ts_del(n->l, key, cmp, n, ret);
  else if (c > 0) n->r = __ftl_ts_del(n->r, key, cmp, n, ret);
  else {
    *ret = parent ? (void*)parent : (void*)n;
    if (!n->l || !n->r) {
      struct __ftl_tsnode* t = n->l ? n->l : n->r;
      if (!parent) *ret = t;
      free(n);
      return t;
    }
    n->r = __ftl_ts_delmin(n->r, &n->key);
  }
  return __ftl_ts_balance(n);
}
void* tdelete(const void* key, void** rootp, int (*cmp)(const void*, const void*)) {
  if (!rootp || !*rootp) return 0;
  void* ret = 0;
  *rootp = __ftl_ts_del((struct __ftl_tsnode*)*rootp, key, cmp, 0, &ret);
  return ret ? ret : *rootp ? 0 : (void*)rootp;
}
static void __ftl_ts_walk(const struct __ftl_tsnode* n, void (*f)(const void*, VISIT, int), int d) {
  if (!n->l && !n->r) {
    f(n, 3, d);
    return;
  }
  f(n, 0, d);
  if (n->l) __ftl_ts_walk(n->l, f, d + 1);
  f(n, 1, d);
  if (n->r) __ftl_ts_walk(n->r, f, d + 1);
  f(n, 2, d);
}
void twalk(const void* root, void (*f)(const void*, VISIT, int)) {
  if (root && f) __ftl_ts_walk((const struct __ftl_tsnode*)root, f, 0);
}
void tdestroy(void* root, void (*freefn)(void*)) {
  struct __ftl_tsnode* n = (struct __ftl_tsnode*)root;
  if (!n) return;
  tdestroy(n->l, freefn);
  tdestroy(n->r, freefn);
  freefn((void*)n->key);
  free(n);
}
typedef struct { char* key; void* data; } ENTRY;
typedef int ACTION;
ENTRY* __ftl_hs_tab;
unsigned long __ftl_hs_size;
unsigned long __ftl_hs_used;
int hcreate(unsigned long n) {
  if (__ftl_hs_tab) return 0;
  if (n >= ~0UL / sizeof(ENTRY)) {
    errno = 12;
    return 0;
  }
  n = n < 3 ? 3 : n | 1;
  for (;; n += 2) {
    unsigned long d = 3;
    while (d * d <= n && n % d) d += 2;
    if (d * d > n) break;
  }
  __ftl_hs_tab = (ENTRY*)calloc(n, sizeof(ENTRY));
  if (!__ftl_hs_tab) return 0;
  __ftl_hs_size = n;
  __ftl_hs_used = 0;
  return 1;
}
void hdestroy(void) {
  free(__ftl_hs_tab);
  __ftl_hs_tab = 0;
}
ENTRY* hsearch(ENTRY item, ACTION act) {
  if (!__ftl_hs_tab) { errno = 3; return 0; }
  unsigned long h = 5381;
  for (const char* p = item.key; *p; p++) h = h * 33 + (unsigned char)*p;
  unsigned long i = h % __ftl_hs_size;
  for (unsigned long k = 0; k < __ftl_hs_size; k++, i = i + 1 == __ftl_hs_size ? 0 : i + 1) {
    ENTRY* e = &__ftl_hs_tab[i];
    if (!e->key) break;
    if (!strcmp(e->key, item.key)) return e;
  }
  if (act == 0 || __ftl_hs_used == __ftl_hs_size) { errno = act == 0 ? 3 : 12; return 0; }
  __ftl_hs_used++;
  __ftl_hs_tab[i] = item;
  return &__ftl_hs_tab[i];
}
void* lfind(const void* key, const void* base, unsigned long* n, unsigned long size, int (*cmp)(const void*, const void*)) {
  const char* p = (const char*)base;
  for (unsigned long i = 0; i < *n; i++, p += size)
    if (!cmp(key, p)) return (void*)p;
  return 0;
}
void* lsearch(const void* key, void* base, unsigned long* n, unsigned long size, int (*cmp)(const void*, const void*)) {
  void* r = lfind(key, base, n, size, cmp);
  if (r) return r;
  r = (char*)base + *n * size;
  memcpy(r, key, size);
  ++*n;
  return r;
}
typedef int regoff_t;
typedef struct { regoff_t rm_so; regoff_t rm_eo; } regmatch_t;
typedef struct {
  void* __prog;
  unsigned long __allocated, __used, __syntax;
  char* __fastmap;
  unsigned char* __translate;
  unsigned long re_nsub;
  int __cflags, __pad;
} regex_t;
static int __ftl_re_interval(const char** pp, int ere, char** qq) {
  const char* p = *pp;
  const char* e = p;
  while (*e && !(ere ? *e == '}' : e[0] == '\\' && e[1] == '}'))
    e += e[0] == '\\' && e[1] ? 2 : 1;
  if (!*e) return 9;
  long m = -1, n = -1;
  int comma = 0;
  for (; *p >= '0' && *p <= '9'; p++) m = (m < 0 ? 0 : m > 100000 ? 100000 : m * 10) + (*p - '0');
  if (*p == ',') {
    comma = 1;
    for (p++; *p >= '0' && *p <= '9'; p++) n = (n < 0 ? 0 : n > 100000 ? 100000 : n * 10) + (*p - '0');
  }
  if (p != e || (m < 0 && !comma)) return 10;
  if (m < 0) m = 0;
  if (!comma) n = m;
  if (n >= 0 && n < m) return 10;
  if (m > 32767 || n > 32767) return 15;
  char* q = *qq;
  *q++ = '{';
  for (int k = 0; k < 2; k++) {
    long v = k ? n : m;
    if (k) *q++ = ',';
    if (v < 0) continue;
    char d[8];
    int nd = 0;
    do d[nd++] = (char)('0' + v % 10); while (v /= 10);
    while (nd) *q++ = d[--nd];
  }
  *q++ = '}';
  *qq = q;
  *pp = ere ? e : e + 1;
  return 0;
}
static char* __ftl_re_fold_range(char* q, int lo, int hi) {
  for (int c = 1; c < 256; c++) {
    int u = c >= 'a' && c <= 'z' ? c - 32 : c, b = c;
    if (u < lo || u > hi) continue;
    for (; b + 1 < 256; b++) {
      int w = b + 1 >= 'a' && b + 1 <= 'z' ? b + 1 - 32 : b + 1;
      if (w < lo || w > hi) break;
    }
    for (int k = 0; k < 2; k++) {
      int x = k ? b : c;
      if (k && b == c) break;
      if (k) *q++ = '-';
      if (!isalnum(x)) *q++ = '\\';
      *q++ = (char)x;
    }
    c = b;
  }
  return q;
}
//@cuda
#define __FTL_RE_PLAIN_ESC 16
#define __FTL_RE_NL_ALT 32
//@end-cuda
static char* __ftl_re_posix(const char* p, int cf, int* err) {
  char* o = (char*)malloc(strlen(p) * 8 + 32);
  char* q = o;
//@cuda
  int ere = cf & 1, nl = cf & 4, plain = cf & __FTL_RE_PLAIN_ESC, start = 1, lead = 1, quant = 0, depth = 0, r;
//@else
  int ere = cf & 1, nl = cf & 4, start = 1, lead = 1, quant = 0, depth = 0, r;
//@end-cuda
  for (; *p; p++) {
    int c = (unsigned char)*p, st = 0, ld = 0, was = quant;
    quant = 0;
    if (c == '[') {
      *q++ = '[';
      p++;
      if (*p == '^') {
        *q++ = *p++;
        if (nl) { *q++ = '\\'; *q++ = 'n'; }
      }
      int pk = 0, lo = 0;
      char* qs = q;
      if (*p == ']') { *q++ = '\\'; *q++ = *p++; pk = 1; lo = ']'; }
      for (;; p++) {
        if (!*p) { *err = 7; free(o); return 0; }
        if (*p == ']') break;
        int v = (unsigned char)*p;
        const char* ce = 0;
        if (*p == '[' && (p[1] == ':' || p[1] == '.' || p[1] == '=')) {
          const char* e = p + 2;
          while (*e && !(e[0] == p[1] && e[1] == ']')) e++;
          if (!*e) { *err = 7; free(o); return 0; }
          if (p[1] != ':' && e != p + 3) { *err = 3; free(o); return 0; }
          if (p[1] != '.') {
            if (pk == 3) { *err = 11; free(o); return 0; }
            if (p[1] == ':') { memcpy(q, p, (unsigned long)(e + 2 - p)); q += e + 2 - p; }
            else { if (!isalnum((unsigned char)p[2])) *q++ = '\\'; *q++ = p[2]; }
            pk = 2;
            p = e + 1;
            continue;
          }
          v = (unsigned char)p[2];
          ce = e + 1;
        }
        int u = (cf & 2) && v >= 'a' && v <= 'z' ? v - 32 : v;
        if (pk == 3) {
          if (u < lo) { *err = 11; free(o); return 0; }
          pk = 2;
          if (cf & 2) { q = __ftl_re_fold_range(qs, lo, u); if (ce) p = ce; continue; }
        } else if (!ce && v == '-' && pk && p[1] != ']') {
          if (pk == 2) { *err = 11; free(o); return 0; }
          pk = 3;
        } else pk = 1, lo = u, qs = q;
        if (ce) { if (!isalnum(v)) *q++ = '\\'; *q++ = (char)v; p = ce; continue; }
        if (*p == '\\') *q++ = '\\';
        *q++ = *p;
      }
      *q++ = ']';
    } else if (c == '\\') {
      int k = (unsigned char)*++p;
      if (!k) { *err = 5; free(o); return 0; }
      if (!ere && k == '{') {
        if (start || was) { *err = 13; free(o); return 0; }
        p++;
        if ((r = __ftl_re_interval(&p, 0, &q))) { *err = r; free(o); return 0; }
        quant = 1;
      } else if (!ere && (k == '+' || k == '?') && start) { *q++ = '\\'; *q++ = (char)k; }
      else if (!ere && k == '?' && was) { memcpy(q, "{0,1}", 5); q += 5; quant = 1; }
      else if (!ere && strchr("(){}|+?", k)) {
        *q++ = (char)k;
        st = ld = k == '(' || k == '|';
        quant = k == '+' || k == '?';
      }
//@cuda
      else if (!plain && strchr("<>`'", k)) {
//@else
      else if (strchr("<>`'", k)) {
//@end-cuda
        *q++ = '\\', *q++ = (char)k;
        st = 1;
//@cuda
      } else if ((k >= '1' && k <= '9' && !(plain && ere)) || (!plain && strchr("wWsSbB", k))) {
//@else
      } else if ((k >= '1' && k <= '9') || strchr("wWsSbB", k)) {
//@end-cuda
        *q++ = '\\', *q++ = (char)k;
        st = k == 'b' || k == 'B';
        if (k <= '9' && p[1] >= '0' && p[1] <= '9') memcpy(q, "(?:)", 4), q += 4;
      }
      else {
        if (strchr("^$\\.*+?()[]{}|/-", k)) *q++ = '\\';
        *q++ = (char)k;
      }
//@cuda
    } else if (c == '\n' && (cf & __FTL_RE_NL_ALT)) { *q++ = '|'; st = ld = 1; }
    else if (c == '.') {
//@else
    } else if (c == '.') {
//@end-cuda
      const char* a = nl ? "[^\\n]" : "[\\s\\S]";
      while (*a) *q++ = *a++;
    } else if (ere && start && strchr("*+?{", c)) { *err = 13; free(o); return 0; }
    else if (!ere && strchr("(){}|+?", c)) { *q++ = '\\'; *q++ = (char)c; }
    else if (!ere && c == '*' && start) { *q++ = '\\'; *q++ = '*'; }
    else if (!ere && c == '*' && was) { *err = 13; free(o); return 0; }
    else if (ere && c == '?' && was) { memcpy(q, "{0,1}", 5); q += 5; quant = 1; }
    else if (ere && c == '{') {
      p++;
      if ((r = __ftl_re_interval(&p, 1, &q))) { *err = r; free(o); return 0; }
      quant = 1;
    }
    else if (ere && c == ')' && !depth) { *q++ = '\\'; *q++ = ')'; }
    else if (!ere && c == '^') {
      if (!lead) *q++ = '\\';
      *q++ = '^';
      st = lead;
    } else if (!ere && c == '$' && p[1] && !(p[1] == '\\' && (p[2] == ')' || p[2] == '|'))) { *q++ = '\\'; *q++ = '$'; }
    else {
      *q++ = (char)c;
      quant = c == '*' || (ere && (c == '+' || c == '?'));
      depth += ere && c == '(' ? 1 : ere && c == ')' ? -1 : 0;
      st = ere && (c == '(' || c == '|' || c == '^' || c == '$');
    }
    start = st;
    lead = ld;
  }
  *q = 0;
  return o;
}
//@cuda
int __ftl_rx_compile_posix(const char* pat, int cf, void** out, int* ngroups) {
  int err = 0;
//@else
int regcomp(regex_t* re, const char* pat, int cf) {
  int err = 0, ng = 0;
//@end-cuda
  char* t = __ftl_re_posix(pat, cf, &err);
  if (!t) return err;
//@cuda
  int e = __ftl_rx_compile(t, (long)strlen(t), ((cf & 2) ? 1 : 0) | ((cf & 4) ? 2 : 0) | 4, out, ngroups);
  free(t);
  return !e ? 0 : e == 1 ? 4 : e + 2;
}
int regcomp(regex_t* re, const char* pat, int cf) {
  int ng = 0;
//@end-cuda
  void* prog = 0;
//@cuda
  int e = __ftl_rx_compile_posix(pat, cf & 15, &prog, &ng);
  if (e) return e;
//@else
  int e = __ftl_rx_compile(t, (long)strlen(t), ((cf & 2) ? 1 : 0) | ((cf & 4) ? 2 : 0) | 4, &prog, &ng);
  free(t);
  if (e) return e == 1 ? 4 : e + 2;
//@end-cuda
  memset(re, 0, sizeof(regex_t));
  re->__prog = prog;
  re->re_nsub = (unsigned long)(ng - 1);
  re->__cflags = cf;
  return 0;
}
int regexec(const regex_t* re, const char* s, unsigned long nm, regmatch_t* m, int ef) {
  long cs[20];
  long ng = (long)re->re_nsub + 1;
  long* caps = ng <= 10 ? cs : (long*)malloc((unsigned long)ng * 16);
  const char* b = (ef & 4) ? s + m[0].rm_so : s;
  const char* e = (ef & 4) ? s + m[0].rm_eo : s + strlen(s);
  for (long i = 0; i < ng * 2; i++) caps[i] = -1;
  int r = __ftl_rx_exec_posix(re->__prog, b, b, e, 256 | ((ef & 1) ? 8 : 0) | ((ef & 2) ? 16 : 0) | (nm && m && !(re->__cflags & 8) ? 0 : 512), caps);
  if (r == 1 && !(re->__cflags & 8) && m)
    for (unsigned long i = 0; i < nm; i++) {
      int set = (long)i < ng && caps[2 * i] >= 0;
      m[i].rm_so = set ? (regoff_t)(caps[2 * i] + (b - s)) : -1;
      m[i].rm_eo = set ? (regoff_t)(caps[2 * i + 1] + (b - s)) : -1;
    }
  if (caps != cs) free(caps);
  return r == 1 ? 0 : r == 0 ? 1 : 12;
}
void regfree(regex_t* re) {
  __ftl_rx_free(re->__prog);
  re->__prog = 0;
}
unsigned long regerror(int e, const regex_t* re, char* buf, unsigned long n) {
  static const char* const msg[] = {"Success", "No match", "Invalid regular expression", "Invalid collation character",
    "Invalid character class name", "Trailing backslash", "Invalid back reference", "Unmatched [, [^, [:, [., or [=",
    "Unmatched ( or \\(", "Unmatched \\{", "Invalid content of \\{\\}", "Invalid range end", "Memory exhausted",
    "Invalid preceding regular expression", "Premature end of regular expression", "Regular expression too big",
    "Unmatched ) or \\)"};
  (void)re;
  const char* s = e >= 0 && e < 17 ? msg[e] : "Unknown error";
  unsigned long len = strlen(s) + 1;
  if (n) {
    unsigned long k = len < n ? len - 1 : n - 1;
    memcpy(buf, s, k);
    buf[k] = 0;
  }
  return len;
}
static regex_t __ftl_re_comp_buf;
static int __ftl_re_comp_set;
char* re_comp(const char* s) {
  static char msg[64];
  if (!s) return __ftl_re_comp_set ? 0 : (char*)"No previous regular expression";
  if (__ftl_re_comp_set) regfree(&__ftl_re_comp_buf), __ftl_re_comp_set = 0;
  char* t = (char*)malloc(strlen(s) * 2 + 1);
  char* q = t;
  for (const char* p = s; *p; p++) {
    if (*p == '[') {
      const char* e = p + 1 + (p[1] == '^');
      e += *e == ']';
      while (*e && *e != ']') e++;
      if (!*e) e--;
      while (p <= e) *q++ = *p++;
      p--;
    } else if (*p == '\\' && p[1]) {
      p++;
      if (!strchr("{}+?", *p)) *q++ = '\\';
      *q++ = *p;
    } else {
      if ((*p == '+' || *p == '?') && p != s) *q++ = '\\';
      *q++ = *p;
    }
  }
  *q = 0;
  int e = regcomp(&__ftl_re_comp_buf, t, 8);
  free(t);
  if (!e) return __ftl_re_comp_set = 1, (char*)0;
  regerror(e, 0, msg, sizeof msg);
  return msg;
}
int re_exec(const char* s) { return __ftl_re_comp_set ? regexec(&__ftl_re_comp_buf, s, 0, 0, 0) == 0 : -1; }
typedef void* nl_catd;
typedef int nl_item;
nl_catd catopen(const char* name, int flag) {
  (void)name, (void)flag;
  errno = 2;
  return (nl_catd)-1;
}
char* catgets(nl_catd cat, int set, int num, const char* s) {
  (void)cat, (void)set, (void)num;
  errno = 9;
  return (char*)s;
}
int catclose(nl_catd cat) {
  (void)cat;
  errno = 9;
  return -1;
}
typedef struct { int __val; int __waiters; long __pad[3]; } sem_t;
int sem_init(sem_t* s, int pshared, unsigned v) {
  (void)pshared;
  if (v > 0x7fffffffu) return errno = 22, -1;
  s->__val = (int)v;
  s->__waiters = 0;
  return 0;
}
int sem_destroy(sem_t* s) { (void)s; return 0; }
int linkat(int d1, const char* from, int d2, const char* to, int flags);
int fchmod(int fd, unsigned mode);
long write(int fd, const void* p, unsigned long n);
static struct { unsigned long dev, ino; sem_t* s; int refs; } __ftl_sems[64];
static int __ftl_sems_lock;
static int __ftl_sem_path(char* path, const char* name) {
  while (*name == '/') name++;
  unsigned long n = strlen(name);
  if (!n || n > 240 || strchr(name, '/')) return errno = 22, -1;
  memcpy(path, "/dev/shm/sem.", 13);
  memcpy(path + 13, name, n + 1);
  return 0;
}
sem_t* sem_open(const char* name, int flags, ...) {
  char path[256];
  if (__ftl_sem_path(path, name) < 0) return 0;
  int fd = -1;
  for (;;) {
    if (!(flags & 0200) || !(flags & 0100)) {
      if ((fd = open(path, 02000002)) >= 0) break;
      if (errno != 2 || !(flags & 0100)) return 0;
    }
    va_list ap;
    va_start(ap, flags);
    unsigned mode = va_arg(ap, unsigned), v = va_arg(ap, unsigned);
    va_end(ap);
    if (v > 0x7fffffffu) return errno = 22, (sem_t*)0;
    char tmp[] = "/dev/shm/sem.XXXXXX";
    int se = errno;
    if (__ftl_mktemp(tmp, 2, 0) < 0) return 0;
    errno = se;
    if ((fd = open(tmp, 02000302, mode & 0777)) < 0) return 0;
    sem_t init;
    memset(&init, 0, sizeof init);
    init.__val = (int)v;
    int ok = write(fd, &init, sizeof init) == (long)sizeof init;
    ok = ok && linkat(-100, tmp, -100, path, 0) == 0;
    int e = errno;
    unlink(tmp);
    if (ok) break;
    close(fd);
    if (e != 17 || (flags & 0200)) return errno = e, (sem_t*)0;
  }
  struct stat st;
  fstat(fd, &st);
  sem_t* s = 0;
  __ftl_spin_lock(&__ftl_sems_lock);
  for (int i = 0; i < 64 && !s; i++)
    if (__ftl_sems[i].s && __ftl_sems[i].dev == st.st_dev && __ftl_sems[i].ino == st.st_ino) s = __ftl_sems[i].s, __ftl_sems[i].refs++;
  if (!s) {
    void* m = mmap(0, sizeof(sem_t), 3, 1, fd, 0);
    for (int i = 0; i < 64 && !s && m != (void*)-1; i++)
      if (!__ftl_sems[i].s) __ftl_sems[i].dev = st.st_dev, __ftl_sems[i].ino = st.st_ino, __ftl_sems[i].refs = 1, s = __ftl_sems[i].s = (sem_t*)m;
    if (!s && m != (void*)-1) munmap(m, sizeof(sem_t)), errno = 24;
  }
  __ftl_spin_unlock(&__ftl_sems_lock);
  close(fd);
  return s;
}
int sem_close(sem_t* s) {
  int r = -1;
  __ftl_spin_lock(&__ftl_sems_lock);
  for (int i = 0; i < 64; i++)
    if (__ftl_sems[i].s == s) {
      if (!--__ftl_sems[i].refs) munmap(s, sizeof(sem_t)), __ftl_sems[i].s = 0;
      r = 0;
      break;
    }
  __ftl_spin_unlock(&__ftl_sems_lock);
  if (r) errno = 22;
  return r;
}
int sem_unlink(const char* name) {
  char path[256];
  return __ftl_sem_path(path, name) < 0 ? -1 : unlink(path);
}
int sem_getvalue(sem_t* s, int* v) { *v = __FTL_LOAD4(&s->__val); return 0; }
int sem_post(sem_t* s) {
  if (__FTL_XADD8((void*)s, 1) >> 32) __ftl_futex_wake(&s->__val, 1);
  return 0;
}
int sem_trywait(sem_t* s) {
  int v = __FTL_LOAD4(&s->__val);
  while (v > 0) {
    int o = __FTL_CAS4(&s->__val, v, v - 1);
    if (o == v) return 0;
    v = o;
  }
  errno = 11;
  return -1;
}
int sem_timedwait(sem_t* s, const void* abstime) {
  const long* t = (const long*)abstime;
  if (t && (unsigned long)t[1] >= 1000000000) {
    errno = 22;
    return -1;
  }
  for (;;) {
    if (sem_trywait(s) == 0) return 0;
    long r = 0;
    __FTL_XADD4(&s->__waiters, 1);
    if (__FTL_LOAD4(&s->__val) <= 0) {
      if (!t) r = __ftl_futex_wait(&s->__val, 0);
      else {
        long ns = __ftl_clock_rel_ns(0, t[0], t[1]);
        r = ns ? __ftl_futex_wait_ns(&s->__val, 0, ns) : -110;
      }
    }
    __FTL_XADD4(&s->__waiters, -1);
    if (r == -4) {
      errno = 4;
      return -1;
    }
    if (r == -110) {
      if (sem_trywait(s) == 0) return 0;
      errno = 110;
      return -1;
    }
  }
}
int sem_wait(sem_t* s) { return sem_timedwait(s, 0); }
static const char* __ftl_sp_num(const char* s, int w, int lo, int hi, int* out) {
  while (isspace((unsigned char)*s)) s++;
  int v = 0, k = 0;
  while (k < w && *s >= '0' && *s <= '9') { v = v * 10 + (*s++ - '0'); k++; }
  if (!k || v < lo || v > hi) return 0;
  *out = v;
  return s;
}
static const char* __ftl_sp_name(const char* s, const char* const* names, int n, int* out) {
  for (int i = 0; i < n; i++) {
    unsigned long l = strlen(names[i]);
    if (!strncasecmp(s, names[i], l)) { *out = i; return s + l; }
    if (!strncasecmp(s, names[i], 3)) { *out = i; return s + 3; }
  }
  return 0;
}
char* strptime(const char* s, const char* f, struct tm* tm) {
  int v, have_ymd = 0, pm = -1, have_i = 0, century = -1, yy = -1;
  for (; *f && s; f++) {
    if (isspace((unsigned char)*f)) {
      while (isspace((unsigned char)*s)) s++;
      continue;
    }
    if (*f != '%') {
      if (*s++ != *f) return 0;
      continue;
    }
    int c = *++f;
    if (c == 'E' || c == 'O') c = *++f;
    switch (c) {
      case '%': if (*s++ != '%') return 0; break;
      case 'n': case 't': while (isspace((unsigned char)*s)) s++; break;
      case 'Y': if ((s = __ftl_sp_num(s, 4, 0, 9999, &v))) { tm->tm_year = v - 1900; have_ymd |= 1; } break;
      case 'C': if ((s = __ftl_sp_num(s, 2, 0, 99, &v))) century = v; break;
      case 'y': if ((s = __ftl_sp_num(s, 2, 0, 99, &v))) { yy = v; tm->tm_year = v < 69 ? v + 100 : v; have_ymd |= 1; } break;
      case 'm': if ((s = __ftl_sp_num(s, 2, 1, 12, &v))) { tm->tm_mon = v - 1; have_ymd |= 2; } break;
      case 'd': case 'e': if ((s = __ftl_sp_num(s, 2, 1, 31, &v))) { tm->tm_mday = v; have_ymd |= 4; } break;
      case 'H': case 'k': if ((s = __ftl_sp_num(s, 2, 0, 23, &v))) { tm->tm_hour = v; have_i = 0; } break;
      case 'I': case 'l': if ((s = __ftl_sp_num(s, 2, 1, 12, &v))) { tm->tm_hour = v % 12; have_i = 1; } break;
      case 'M': if ((s = __ftl_sp_num(s, 2, 0, 59, &v))) tm->tm_min = v; break;
      case 'S': if ((s = __ftl_sp_num(s, 2, 0, 61, &v))) tm->tm_sec = v; break;
      case 'j': if ((s = __ftl_sp_num(s, 3, 1, 366, &v))) { tm->tm_yday = v - 1; have_ymd |= 8; } break;
      case 'w': if ((s = __ftl_sp_num(s, 1, 0, 6, &v))) tm->tm_wday = v; break;
      case 'u': if ((s = __ftl_sp_num(s, 1, 1, 7, &v))) tm->tm_wday = v % 7; break;
      case 'U': case 'W': case 'V': case 'g': s = __ftl_sp_num(s, 2, 0, 99, &v); break;
      case 'G': s = __ftl_sp_num(s, 4, 0, 9999, &v); break;
      case 'b': case 'B': case 'h': if ((s = __ftl_sp_name(s, __ftl_mon_name, 12, &v))) { tm->tm_mon = v; have_ymd |= 2; } break;
      case 'a': case 'A': if ((s = __ftl_sp_name(s, __ftl_wday_name, 7, &v))) tm->tm_wday = v; break;
      case 'p':
        if (!strncasecmp(s, "AM", 2) || !strncasecmp(s, "PM", 2)) { pm = (s[0] | 32) == 'p'; s += 2; }
        else return 0;
        break;
      case 'D': case 'x': s = strptime(s, "%m/%d/%y", tm); have_ymd = 7; break;
      case 'T': case 'X': s = strptime(s, "%H:%M:%S", tm); break;
      case 'R': s = strptime(s, "%H:%M", tm); break;
      case 'r': s = strptime(s, "%I:%M:%S %p", tm); break;
      case 'F': s = strptime(s, "%Y-%m-%d", tm); have_ymd = 7; break;
      case 'c': s = strptime(s, "%a %b %e %H:%M:%S %Y", tm); have_ymd = 7; break;
      case 's': {
        long t = 0;
        while (isspace((unsigned char)*s)) s++;
        if (*s < '0' || *s > '9') return 0;
        while (*s >= '0' && *s <= '9') t = t * 10 + (*s++ - '0');
        localtime_r(&t, tm);
        break;
      }
      case 'z': {
        while (isspace((unsigned char)*s)) s++;
        if (*s == 'Z') { s++; tm->tm_gmtoff = 0; break; }
        int sg = *s == '-' ? -1 : 1, h = 0, mi = 0;
        if (*s != '+' && *s != '-') return 0;
        s++;
        if (!(s = __ftl_sp_num(s, 2, 0, 24, &h))) return 0;
        if (*s == ':') s++;
        if (*s >= '0' && *s <= '9' && !(s = __ftl_sp_num(s, 2, 0, 59, &mi))) return 0;
        tm->tm_gmtoff = sg * (h * 3600L + mi * 60L);
        break;
      }
      case 'Z': while (*s && !isspace((unsigned char)*s)) s++; break;
      default: return 0;
    }
  }
  if (!s) return 0;
  if (century >= 0) tm->tm_year = century * 100 + (yy >= 0 ? yy : 0) - 1900;
  if (have_i && pm == 1) tm->tm_hour += 12;
  if ((have_ymd & 9) == 9 && (have_ymd & 6) != 6) {
    long y = tm->tm_year + 1900L, d = __ftl_days_from_civil(y, 1, 1) + tm->tm_yday;
    int m = 0;
    while (m < 11 && __ftl_days_from_civil(y, m + 2, 1) <= d) m++;
    if (!(have_ymd & 2)) tm->tm_mon = m;
    if (!(have_ymd & 4)) tm->tm_mday = (int)(d - __ftl_days_from_civil(y, m + 1, 1) + 1);
    have_ymd |= 6;
  }
  if ((have_ymd & 7) == 7) {
    long y = tm->tm_year + 1900L;
    long d = __ftl_days_from_civil(y, tm->tm_mon + 1, tm->tm_mday);
    tm->tm_wday = (int)(((d % 7) + 11) % 7);
    if (!(have_ymd & 8)) tm->tm_yday = (int)(d - __ftl_days_from_civil(y, 1, 1));
  }
  return (char*)s;
}
static const char* __ftl_log_ident;
static int __ftl_log_opt;
static int __ftl_log_fac = 8;
static int __ftl_log_mask = 0xff;
static int __ftl_log_fd = -1;
void openlog(const char* ident, int opt, int fac) {
  __ftl_log_ident = ident, __ftl_log_opt = opt;
  if (fac) __ftl_log_fac = fac;
}
void closelog(void) {
  if (__ftl_log_fd >= 0) close(__ftl_log_fd);
  __ftl_log_fd = -1;
}
int setlogmask(int mask) {
  int old = __ftl_log_mask;
  if (mask) __ftl_log_mask = mask;
  return old;
}
void vsyslog(int pri, const char* f, va_list ap) {
  if (!(__ftl_log_mask >> (pri & 7) & 1)) return;
  char buf[1024];
  int n = snprintf(buf, sizeof buf, __ftl_log_opt & 1 ? "<%d>%s[%d]: " : "<%d>%s: ",
                   pri & ~7 ? pri : pri | __ftl_log_fac,
                   __ftl_log_ident ? __ftl_log_ident : program_invocation_short_name, getpid());
  if (n < 0) n = 0, buf[0] = 0;
  if (n >= (int)sizeof buf) n = sizeof buf - 1;
  int m = vsnprintf(buf + n, sizeof buf - (unsigned long)n, f, ap);
  if (m < 0) buf[n] = 0;
  else n += m;
  if (n >= (int)sizeof buf) n = sizeof buf - 1;
  if (__ftl_log_fd < 0) __ftl_log_fd = socket(1, 2 | 0x80000, 0);
  struct sockaddr_un a = {.sun_family = 1, .sun_path = "/dev/log"};
  if (__ftl_log_fd >= 0) sendto(__ftl_log_fd, buf, (unsigned long)n, 0x4000, (struct sockaddr*)&a, sizeof a);
  if (__ftl_log_opt & 0x20) {
    const char* gt = strchr(buf, '>');
    fprintf(stderr, "%s%s", gt ? gt + 1 : buf, n && buf[n - 1] == '\n' ? "" : "\n");
  }
}
void syslog(int pri, const char* f, ...) {
  va_list ap;
  va_start(ap, f);
  vsyslog(pri, f, ap);
  va_end(ap);
}
#if !defined(__x86_64__)
void* memset(void* d, int c, unsigned long n) {
  unsigned char* p = (unsigned char*)d;
  unsigned long w = (unsigned long)(unsigned char)c * 0x0101010101010101UL, i = 0;
  for (; i + 8 <= n; i += 8) __builtin_memcpy(p + i, &w, 8);
  for (; i < n; i++) p[i] = (unsigned char)c;
  return d;
}
void* memcpy(void* d, const void* s, unsigned long n) {
  unsigned char* a = (unsigned char*)d;
  const unsigned char* b = (const unsigned char*)s;
  unsigned long i = 0;
  for (; i + 8 <= n; i += 8) {
    unsigned long x;
    __builtin_memcpy(&x, b + i, 8);
    __builtin_memcpy(a + i, &x, 8);
  }
  for (; i < n; i++) a[i] = b[i];
  return d;
}
void* __ftl_memchr_long(const void* s, int c, unsigned long n) { return memchr(s, c, n); }
static inline unsigned long __ftl_zeros(unsigned long w) {
  return (w - 0x0101010101010101UL) & ~w & 0x8080808080808080UL;
}
static inline unsigned long __ftl_word(const void* p) {
  unsigned long w;
  __builtin_memcpy(&w, p, 8);
  return w;
}
#if !defined(__aarch64__)
__attribute__((pure)) unsigned long strlen(const char* s) {
  const char* p = s;
  for (; (unsigned long)p & 7; p++)
    if (!*p) return (unsigned long)(p - s);
  while (!__ftl_zeros(__ftl_word(p))) p += 8;
  while (*p) p++;
  return (unsigned long)(p - s);
}
__attribute__((pure)) void* memchr(const void* s, int c, unsigned long n) {
  const unsigned char* p = (const unsigned char*)s;
  unsigned long cc = (unsigned char)c * 0x0101010101010101UL;
  for (; n && ((unsigned long)p & 7); n--, p++)
    if (*p == (unsigned char)c) return (void*)p;
  for (; n >= 8 && !__ftl_zeros(__ftl_word(p) ^ cc); n -= 8) p += 8;
  for (; n; n--, p++)
    if (*p == (unsigned char)c) return (void*)p;
  return 0;
}
__attribute__((pure)) void* memrchr(const void* s, int c, unsigned long n) {
  const unsigned char* p = (const unsigned char*)s;
  while (n--)
    if (p[n] == (unsigned char)c) return (void*)(p + n);
  return 0;
}
long __ftl_count_bytes(const void* s, int c, unsigned long n) {
  const unsigned char* p = (const unsigned char*)s;
  unsigned long cc = (unsigned char)c * 0x0101010101010101UL, i = 0;
  long k = 0;
  for (; i + 8 <= n; i += 8) {
    unsigned long x = __ftl_word(p + i) ^ cc, t = ((x & 0x7f7f7f7f7f7f7f7fUL) + 0x7f7f7f7f7f7f7f7fUL) | x;
    k += __builtin_popcountl(~t & 0x8080808080808080UL);
  }
  for (; i < n; i++) k += p[i] == (unsigned char)c;
  return k;
}
char* strchrnul(const char* s, int c) {
  unsigned long cc = (unsigned char)c * 0x0101010101010101UL;
  for (; (unsigned long)s & 7; s++)
    if (!*s || *s == (char)c) return (char*)s;
  for (unsigned long w = __ftl_word(s); !__ftl_zeros(w) && !__ftl_zeros(w ^ cc); w = __ftl_word(s)) s += 8;
  while (*s && *s != (char)c) s++;
  return (char*)s;
}
__attribute__((pure)) char* strrchr(const char* s, int c) {
  const char* r = 0;
  for (;; s++) {
    if (*s == (char)c) r = s;
    if (!*s) return (char*)r;
  }
}
long __ftl_mismatch32(const char* x, const char* y, long n) {
  long i = 0;
  while (i + 8 <= n && __ftl_word(x + i) == __ftl_word(y + i)) i += 8;
  while (i < n && x[i] == y[i]) i++;
  return i;
}
const unsigned* __ftl_find_u32(const unsigned* p, const unsigned* e, unsigned v) {
  while (p != e && *p != v) p++;
  return p;
}
#else
long __ftl_find_any4(const char* h, long pos, long n, unsigned set);
long __ftl_rfind_any4(const char* h, long pos, unsigned set);
long __ftl_find_pair(const char* h, long i, long last, int c0, int c1, const char* t);
static unsigned __ftl_set4(const char* set, long m) {
  return (unsigned char)set[0] | (unsigned)(unsigned char)set[m > 1] << 8 | (unsigned)(unsigned char)set[m > 2 ? 2 : 0] << 16
       | (unsigned)(unsigned char)set[m - 1] << 24;
}
#endif
long __ftl_mismatch16(const char* x, const char* y, long n) { return __ftl_mismatch32(x, y, n); }
long __ftl_strdiff16(const char* a, const char* b) {
  for (int h = 0; h < 16; h += 8) {
    unsigned long x, y;
    __builtin_memcpy(&x, a + h, 8);
    __builtin_memcpy(&y, b + h, 8);
    unsigned long e = (x ^ y) | ((x - 0x0101010101010101UL) & ~x & 0x8080808080808080UL);
    if (e) return 1L << (h + (__builtin_ctzll(e) >> 3));
  }
  return 0;
}
static int __ftl_in_set(char c, const char* set, long m) {
  for (long k = 0; k < m; k++)
    if (set[k] == c) return 1;
  return 0;
}
long __ftl_find_any32(const char* h, long pos, long n, const char* set, long m) {
#if defined(__aarch64__)
  if (m <= 4) return __ftl_find_any4(h, pos, n, __ftl_set4(set, m));
#endif
  for (; pos < n; pos++)
    if (__ftl_in_set(h[pos], set, m)) return pos;
  return -1;
}
long __ftl_rfind_any32(const char* h, long pos, const char* set, long m) {
#if defined(__aarch64__)
  if (m <= 4) return __ftl_rfind_any4(h, pos, __ftl_set4(set, m));
#endif
  for (; pos >= 0; pos--)
    if (__ftl_in_set(h[pos], set, m)) return pos;
  return -1;
}
long __ftl_find_linear(const char* h, const char* p, long n, long from, long last);
long __ftl_find_swar(const char* h, const char* p, long n, long from, long last) {
  long work = 0, i = from;
#if defined(__aarch64__)
  if (last >= 15)
    for (;; i++) {
      i = i > last ? -1 : __ftl_find_pair(h, i, last, p[0], p[n - 1], h + n - 1);
      if (i < 0) return -1;
      long k = n <= 2 ? n : __ftl_mismatch32(h + i, p, n);
      if (k == n) return i;
      if ((work += k) > 256 * (i - from) + 1048576 && i < last) return __ftl_find_linear(h, p, n, i + 1, last);
    }
#endif
  unsigned long c0 = (unsigned char)p[0] * 0x0101010101010101UL, c1 = (unsigned char)p[n - 1] * 0x0101010101010101UL;
  for (; i + 7 <= last; i += 8) {
    unsigned long m = __ftl_zeros(__ftl_word(h + i) ^ c0) & __ftl_zeros(__ftl_word(h + i + n - 1) ^ c1);
    for (; m; m &= m - 1) {
      long j = i + __builtin_ctzl(m) / 8, k = 0;
      while (k < n && h[j + k] == p[k]) k++;
      if (k == n) return j;
      if ((work += k) > 256 * (j - from) + 1048576 && j < last) return __ftl_find_linear(h, p, n, j + 1, last);
    }
  }
  for (; i <= last; i++) {
    long k = 0;
    while (k < n && h[i + k] == p[k]) k++;
    if (k == n) return i;
  }
  return -1;
}
unsigned long __ftl_span(const char* s, const char* a, int in) {
  unsigned long set[4] = {0, 0, 0, 0};
  for (; *a; a++) set[(unsigned char)*a >> 6] |= 1UL << ((unsigned char)*a & 63);
  if (!in) set[0] |= 1;
  for (unsigned long n = 0;; n++) {
    unsigned char c = (unsigned char)s[n];
    if ((int)(set[c >> 6] >> (c & 63) & 1) != in) return n;
  }
}
long __ftl_reverse16(char* lo, char* hi, long esz) { return 0; }
void __builtin_ftl_vprefetch(const void* p, long hint) {}
#endif
int __ftl_main_argc(void) { long n; __ftl_main_argv_n(&n); return (int)n; }
char** __ftl_main_argv(void) { long n; return __ftl_main_argv_n(&n); }
char** __ftl_main_envp(void) {
#if __SIZEOF_POINTER__ == 4
  long n;
  return __ftl_main_argv_n(&n) + n + 1;
#else
  return (char**)__ftl_envp;
#endif
}
char* program_invocation_name;
char* program_invocation_short_name;
void __ftl_progname_init(void) {
  if (program_invocation_short_name) return;
  long argc;
  char** argv = __ftl_main_argv_n(&argc);
  char* name = argc ? argv[0] : (char*)"";
  if (!program_invocation_name) program_invocation_name = name;
  char* s = strrchr(program_invocation_name, '/');
  program_invocation_short_name = s ? s + 1 : program_invocation_name;
}
#if !defined(__APPLE__) && !defined(__ftl_host_os__)
int getlogin_r(char* buf, unsigned long len) {
  char id[16], line[1024];
  int fd = open("/proc/self/loginuid", 0);
  long n = fd < 0 ? -1 : read(fd, id, sizeof id - 1);
  if (fd >= 0) close(fd);
  if (n <= 0) return 6;
  id[n] = 0;
  unsigned long uid = strtoul(id, 0, 10);
  FILE* f = uid == 0xffffffffUL ? 0 : fopen("/etc/passwd", "re");
  if (!f) return 6;
  int r = 6;
  while (r == 6 && fgets(line, sizeof line, f)) {
    char* name_end = strchr(line, ':');
    char* uid_at = name_end ? strchr(name_end + 1, ':') : 0;
    if (!uid_at || strtoul(uid_at + 1, 0, 10) != uid) continue;
    *name_end = 0;
    unsigned long need = (unsigned long)(name_end - line) + 1;
    r = need > len ? 34 : 0;
    if (!r) memcpy(buf, line, need);
  }
  fclose(f);
  return r;
}
#endif
