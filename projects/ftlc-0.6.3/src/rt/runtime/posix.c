// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static void __ftl_stream_open(long fd, long at, int readable, int append) {
  struct __ftl_stream* r = &__ftl_files[fd];
  __ftl_fbuf_free(r);
  r->pos = r->boff = at;
  r->eof = r->err = r->wmode = r->orient = 0;
  r->wn = 0;
  r->used = 1;
  r->readable = readable;
  r->twin = 0;
  r->append = append;
  r->kown = !readable;
  r->noseek = -1;
  if (append && !readable) r->pos = __builtin_syscall(__FTL_NR_lseek, fd, 0, 2);
}
static int __ftl_noseek(struct __ftl_stream* r) {
  if (r->noseek < 0) r->noseek = __builtin_syscall(__FTL_NR_lseek, r - __ftl_files, 0, 1) < 0;
  return r->noseek;
}
static FILE* __ftl_no_stream(long fd) {
  __builtin_syscall(__FTL_NR_close, fd);
  errno = 24;
  return (FILE*)0;
}
static long __ftl_above_std(long fd, int cloexec) {
  if (fd < 0 || fd > 2) return fd;
  long n = __builtin_syscall(__FTL_NR_fcntl, fd, cloexec ? 1030 : 0, 3);
  if (n < 0) return fd;
  __builtin_syscall(__FTL_NR_close, fd);
  return n;
}
static long __ftl_open_flags(const char* mode) {
  long flags = 0;
  if (mode[0] == 'w') flags = 1 | 64 | 512;
  else if (mode[0] == 'a') flags = 1 | 64 | 1024;
  for (const char* m = mode; *m && *m != ','; m++) {
    if (*m == '+') flags = (flags & ~3) | 2;
    if (*m == 'x' && mode[0] == 'w') flags |= 128;
    if (*m == 'e') flags |= 0x80000;
  }
  return flags;
}
FILE* fopen(const char* path, const char* mode) {
  if (mode[0] != 'r' && mode[0] != 'w' && mode[0] != 'a') { errno = 22; return (FILE*)0; }
  long flags = __ftl_open_flags(mode);
  long fd = __builtin_syscall(__FTL_NR_openat, -100L, (long)path, flags, 0666);
  if (fd < 0) { errno = (int)-fd; return (FILE*)0; }
  int readable = mode[0] == 'r' || (flags & 3) == 2;
  if (fd <= 2 && (flags & 3) != (fd ? 1 : 0)) fd = __ftl_above_std(fd, (flags & 0x80000) != 0);
  if (fd >= __FTL_STREAMS) return readable ? __ftl_no_stream(fd) : (FILE*)(fd + 1);
  __ftl_stream_open(fd, 0, readable, mode[0] == 'a');
  return (FILE*)(fd + 1);
}
FILE* fdopen(int fd, const char* mode) {
  long fl = fd < 0 ? -9 : __builtin_syscall(__FTL_NR_fcntl, fd, 3);
  if (fl < 0) { errno = 9; return (FILE*)0; }
  if (mode[0] != 'r' && mode[0] != 'w' && mode[0] != 'a') { errno = 22; return (FILE*)0; }
  if (mode[0] == 'a' && !(fl & 1024)) __builtin_syscall(__FTL_NR_fcntl, fd, 4, fl | 1024);
  int readable = mode[0] == 'r' || strchr(mode, '+') != 0;
  if (fd >= __FTL_STREAMS && readable) { errno = 24; return (FILE*)0; }
  if (fd > 2 && fd < __FTL_STREAMS && __ftl_files[fd].used) {
    long n = __builtin_syscall(__FTL_NR_fcntl, fd, 1030, 3);
    if (n < 0) { errno = (int)-n; return (FILE*)0; }
    if (n >= __FTL_STREAMS) return __ftl_no_stream(n);
    long at = __builtin_syscall(__FTL_NR_lseek, n, 0, 1);
    __ftl_stream_open(n, at > 0 ? at : 0, readable, mode[0] == 'a');
    __ftl_files[n].twin = fd + 1, __ftl_files[fd].twin = (int)n + 1;
    return (FILE*)(n + 1);
  }
  if (fd > 2 && fd < __FTL_STREAMS) {
    long at = mode[0] != 'a' ? __builtin_syscall(__FTL_NR_lseek, fd, 0, 1) : 0;
    __ftl_stream_open(fd, at > 0 ? at : 0, readable, mode[0] == 'a');
  }
  return (FILE*)((long)fd + 1);
}
static int __ftl_mktemp(char* tmpl, int dir, int flags);
FILE* tmpfile(void) {
  long fd = __builtin_syscall(__FTL_NR_openat, -100L, (long)"/tmp", 020000002 | __FTL_O_DIRECTORY, 0600);
  if (fd == -2) fd = __builtin_syscall(__FTL_NR_openat, -100L, (long)".", 020000002 | __FTL_O_DIRECTORY, 0600);
  if (fd == -95 || fd == -21 || fd == -22) {
    char path[] = "/tmp/tmpfXXXXXX";
    if ((fd = __ftl_mktemp(path, 0, 0)) < 0) return (FILE*)0;
    __builtin_syscall(__FTL_NR_unlinkat, -100L, (long)path, 0);
  }
  if (fd < 0) { errno = (int)-fd; return (FILE*)0; }
  fd = __ftl_above_std(fd, 0);
  if (fd >= __FTL_STREAMS) return __ftl_no_stream(fd);
  __ftl_stream_open(fd, 0, 1, 0);
  return (FILE*)(fd + 1);
}
static int __ftl_wflush_of(FILE* fp);
static int __ftl_fclose(FILE* fp, int keep) {
  long fd = (long)fp - 1;
  if (fd <= 2) {
    int err = fd == 1 ? __ftl_wflush_of(fp) : (__ftl_before_stderr(), 0);
    long c = fd < 0 ? 0 : __builtin_syscall(__FTL_NR_close, fd);
    if (c < 0 && !err) errno = (int)-c;
    return c == 0 && !err ? 0 : -1;
  }
  int full = __ftl_mstream_hook && fd < __FTL_STREAMS && __ftl_mstream_hook(fd, 1);
  int err = full ? (errno = 28, -1) : 0;
  if (fd < __FTL_STREAMS && __ftl_files[fd].used) {
    if (__ftl_files[fd].wn) err |= __ftl_wflush(fd, &__ftl_files[fd]);
    __ftl_fsync_input(fd);
    __ftl_files[fd].used = 0;
    __ftl_fbuf_free(&__ftl_files[fd]);
    if (__ftl_files[fd].wbuf) free(__ftl_files[fd].wbuf);
    __ftl_files[fd].wbuf = 0;
  }
  int t = fd < __FTL_STREAMS ? __ftl_files[fd].twin - 1 : -1;
  if (t >= 0) __ftl_files[fd].twin = 0;
  long c = keep ? 0 : __builtin_syscall(__FTL_NR_close, fd);
  if (t >= 0 && __ftl_files[t].twin == fd + 1) {
    __ftl_files[t].twin = 0;
    __builtin_syscall(__FTL_NR_close, t);
  }
  if (c < 0 && !err) errno = (int)-c;
  return c == 0 && !err ? 0 : -1;
}
int fclose(FILE* fp) { return __ftl_fclose(fp, 0); }
static void __ftl_fd_onto(long nfd, long fd, const char* mode) {
  int e = strchr(mode, 'e') != 0;
  if (nfd != fd) __builtin_syscall(__FTL_NR_dup3, nfd, fd, e ? 0x80000 : 0), __builtin_syscall(__FTL_NR_close, nfd);
  else if (!e) __builtin_syscall(__FTL_NR_fcntl, fd, 2, 0);
}
long __ftl_out_mark;
FILE* freopen(const char* path, const char* mode, FILE* fp) {
  if (fp && (long)fp <= __FTL_STREAMS) {
    struct __ftl_stream* r = &__ftl_files[(long)fp - 1];
    r->orient = (long)fp == 2 ? 0 : 2, r->wmode &= 3;
    if ((long)fp == 2) __ftl_flush(), __ftl_out_mark = __ftl_oflushed;
  }
  if (!path) {
    if (mode[0] != 'w' || (long)fp <= 3 || (long)fp > __FTL_STREAMS || !__ftl_files[(long)fp - 1].used) return fp;
    long fd = (long)fp - 1, plus = strchr(mode, '+') != 0, fl = __builtin_syscall(__FTL_NR_fcntl, fd, 3);
    if (fl < 0 || ((fl & 3) != 2 && (plus || (fl & 3) != 1))) return fclose(fp), errno = 9, (FILE*)0;
    __ftl_fclose(fp, 1);
    __builtin_syscall(__FTL_NR_ftruncate, fd, 0);
    __builtin_syscall(__FTL_NR_lseek, fd, 0, 0);
    __ftl_stream_open(fd, 0, (int)plus, 0);
    return fp;
  }
  if (fp && !__ftl_rf(fp) && mode[0] != 'r') {
    fflush(fp);
    int flags = (mode[0] == 'a' ? 1024 : 512) | 64 | (strchr(mode, '+') ? 2 : 1);
    if (mode[0] == 'w' && strchr(mode, 'x')) flags |= 128;
    long nfd = __builtin_syscall(__FTL_NR_openat, -100L, (long)path, flags | 02000000, 0666);
    if (nfd < 0) { errno = (int)-nfd; return 0; }
    int fd = (int)((long)fp - 1);
    __ftl_fd_onto(nfd, fd, mode);
    if (fd <= 2) __ftl_std_err &= ~(1 << fd);
//@cuda
    if (fd == 1) __ftl_tty = -1;
//@else
    if (fd == 1) __ftl_tty = __ftl_ofile = -1;
//@end-cuda
    return fp;
  }
  if ((long)fp >= 1 && (long)fp <= 3) {
    long nfd = __builtin_syscall(__FTL_NR_openat, -100L, (long)path, (strchr(mode, '+') ? 2 : 0) | 02000000, 0);
    if (nfd < 0) { errno = (int)-nfd; return 0; }
    int fd = (int)((long)fp - 1);
    __ftl_fd_onto(nfd, fd, mode);
    __ftl_std_err &= ~(1 << fd);
//@cuda
    if (fd == 1) __ftl_tty = -1;
//@else
    if (fd == 1) __ftl_tty = __ftl_ofile = -1;
//@end-cuda
    if (fd == 0 && !__ftl_isrc && !__ftl_ifile)
      __FTL_SIN_DO(__ftl_idrop += __ftl_ilen + 2; __ftl_ipos = __ftl_ilen = __ftl_ieof = 0)
    return fp;
  }
  if ((long)fp > 3 && (long)fp <= __FTL_STREAMS && __ftl_files[(long)fp - 1].used
      && (mode[0] == 'r' || mode[0] == 'w' || mode[0] == 'a')) {
    long at = (long)fp - 1, flags = __ftl_open_flags(mode);
    __ftl_fclose(fp, 1);
    long nfd = __builtin_syscall(__FTL_NR_openat, -100L, (long)path, flags, 0666);
    if (nfd < 0) __builtin_syscall(__FTL_NR_close, at);
    if (nfd == -24) {
      nfd = __builtin_syscall(__FTL_NR_openat, -100L, (long)path, flags, 0666);
      if (nfd >= 0 && nfd != at) __builtin_syscall(__FTL_NR_close, nfd), nfd = -24;
    }
    if (nfd < 0) return errno = (int)-nfd, (FILE*)0;
    if (nfd != at) {
      __builtin_syscall(__FTL_NR_dup3, nfd, at, flags & 0x80000);
      __builtin_syscall(__FTL_NR_close, nfd);
    }
    __ftl_stream_open(at, 0, (flags & 3) != 1, mode[0] == 'a');
    return fp;
  }
  if (fp) fclose(fp);
  FILE* n = fopen(path, mode);
  long fd = (long)fp - 1, nfd = (long)n - 1;
  if (!n || fd < 3 || fd >= __FTL_STREAMS || nfd == fd) return n;
  __builtin_syscall(__FTL_NR_dup3, nfd, fd, strchr(mode, 'e') ? 0x80000 : 0);
  fclose(n);
  return fdopen((int)fd, mode);
}
static int __ftl_wflush_of(FILE* fp) {
  long fd = (long)fp - 1;
  if (fd == 1) {
    int e = __ftl_std_err & 2;
    __ftl_std_err &= ~2;
    __ftl_flush();
    int bad = __ftl_std_err & 2;
    __ftl_std_err |= e;
    return bad ? -1 : 0;
  }
  return fd >= 3 && fd < __FTL_STREAMS && __ftl_files[fd].used && __ftl_files[fd].wn ? __ftl_wflush(fd, &__ftl_files[fd]) : 0;
}
static int __ftl_is_sin(FILE* fp) { return fp == (FILE*)1 && !__ftl_isrc && !__ftl_ifile; }
long ftell(FILE* fp) {
  if (fp != (FILE*)2 && __ftl_wflush_of(fp)) return -1;
  struct __ftl_stream* r = __ftl_rf(fp);
  if (r && !__ftl_noseek(r) && r->kown == 1) {
    long p = __ftl_sysret(__builtin_syscall(__FTL_NR_lseek, (long)fp - 1, 0, 1));
    if (p >= 0) r->pos = p;
    return p;
  }
  if (r && !__ftl_noseek(r)) return r->wmode & 8 ? r->pos / 4 : r->pos;
  if (r) return errno = 29, -1;
  long p = __ftl_sysret(__builtin_syscall(__FTL_NR_lseek, (long)fp - 1, 0, 1));
  return p < 0 ? p : p - (__ftl_is_sin(fp) ? __ftl_ilen - __ftl_ipos : 0) + (fp == (FILE*)2 ? __ftl_olen : 0);
}
long (*__ftl_mstream_size)(long fd);
int fseek(FILE* fp, long off, int whence) {
  if (__ftl_wflush_of(fp)) return -1;
  struct __ftl_stream* r = __ftl_rf(fp);
  if (!r) {
    if (whence == 1 && __ftl_is_sin(fp)) off -= __ftl_ilen - __ftl_ipos;
    if (__ftl_sysret(__builtin_syscall(__FTL_NR_lseek, (long)fp - 1, off, whence)) < 0) return -1;
    if (__ftl_is_sin(fp))
      __FTL_SIN_DO(__ftl_idrop += __ftl_ilen + 2; __ftl_ipos = __ftl_ilen = __ftl_ieof = 0)
    return 0;
  }
  if (__ftl_noseek(r)) return errno = 29, -1;
  if (whence && r->kown == 1) r->pos = __builtin_syscall(__FTL_NR_lseek, (long)fp - 1, 0, 1), r->kown = 2;
  long np = whence == 0 ? off : whence == 1 ? r->pos + off : __builtin_syscall(__FTL_NR_lseek, (long)fp - 1, 0, 2) + off;
  long cap = -1;
  if (__ftl_mstream_size) {
    __ftl_mstream_hook((long)fp - 1, 0);
    cap = __ftl_mstream_size((long)fp - 1);
    if (r->wmode & 8) np += 3 * off;
  }
  if (np < 0 || whence < 0 || whence > 2 || (cap >= 0 && np > cap)) { errno = 22; return -1; }
  r->pos = np;
  if (r->kown) r->kown = 2;
  if (cap < 0) __builtin_syscall(__FTL_NR_lseek, (long)fp - 1, np, 0);
  r->eof = 0;
  if (r->ungot) r->len = 0;
  return 0;
}
long ftello(FILE* fp) { return ftell(fp); }
int fseeko(FILE* fp, long off, int whence) { return fseek(fp, off, whence); }
long ftello64(FILE* fp) { return ftell(fp); }
int fseeko64(FILE* fp, long off, int whence) { return fseek(fp, off, whence); }
FILE* fopen64(const char* path, const char* mode) { return fopen(path, mode); }
typedef struct { long __pos; } fpos_t;
int fgetpos(FILE* fp, fpos_t* p) {
  long v = ftell(fp);
  if (v < 0) return -1;
  p->__pos = v;
  return 0;
}
int fsetpos(FILE* fp, const fpos_t* p) { return fseek(fp, p->__pos, 0); }
char* tmpnam(char* buf) {
  static char own[20];
  static long n;
  char* b = buf ? buf : own;
  for (int tries = 0; tries < 238328; tries++) {
    long v = __builtin_syscall(__FTL_NR_getpid) * 238328 + n++ % 238328;
    char d[24];
    int k = 0;
    do { d[k++] = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"[v % 62]; v /= 62; } while (v);
    char* q = b;
    for (const char* p = "/tmp/ftlc"; *p; p++) *q++ = *p;
    while (k) *q++ = d[--k];
    *q = 0;
    if (access(b, 0) != 0) return b;
  }
  return 0;
}
char* tempnam(const char* dir, const char* pfx) {
  const char* t = getenv("TMPDIR");
  const char* d = t && *t && access(t, 3) == 0 ? t : dir && *dir && access(dir, 3) == 0 ? dir : "/tmp";
  unsigned long size = strlen(d) + 16;
  for (int tries = 0; tries < 100; tries++) {
    unsigned r;
    getrandom(&r, sizeof r, 0);
    char* s = (char*)malloc(size);
    if (!s) return 0;
    snprintf(s, size, "%s/%.5s%06x", d, pfx ? pfx : "file", r & 0xffffff);
    if (access(s, 0) != 0) return s;
    free(s);
  }
  return 0;
}
unsigned arc4random(void) {
  unsigned v;
  getrandom(&v, sizeof v, 0);
  return v;
}
void arc4random_buf(void* p, unsigned long n) {
  for (char* q = (char*)p; n;) {
    long r = getrandom(q, n, 0);
    if (r > 0) q += r, n -= (unsigned long)r;
    else if (errno != 4) abort();
  }
}
unsigned arc4random_uniform(unsigned n) {
  if (n < 2) return 0;
  unsigned r, min = -n % n;
  do r = arc4random(); while (r < min);
  return r % n;
}
void rewind(FILE* fp) {
  fseek(fp, 0, 0);
  clearerr(fp);
}
int fileno(FILE* fp) { return (int)((long)fp - 1); }
int fileno_unlocked(FILE* fp) { return fileno(fp); }
int remove(const char* path) {
  long r = __builtin_syscall(__FTL_NR_unlinkat, -100L, (long)path, 0);
  if (r == -21) r = __builtin_syscall(__FTL_NR_unlinkat, -100L, (long)path, 0x200);
  return (int)__ftl_sysret(r);
}
int setvbuf(FILE* fp, char* buf, int mode, unsigned long size) {
  if (mode < 0 || mode > 2) return -1;
  if (fileno(fp) == 1) {
    __ftl_flush();
    __ftl_obuf_mode = mode;
    __FTL_OSB(1);
  }
  struct __ftl_stream* r = __ftl_rf(fp);
  if (r) {
    r->wmode = (r->wmode & 12) | (mode == 1 ? 16 : 0) | (mode == 2 ? 2 : (r->wmode & 3) == 2 ? 0 : r->wmode & 3);
    if (!r->ungot) __ftl_fbuf_free(r);
    r->bufsz = mode == 2 ? 1 : mode == 0 && buf && size ? (long)(size < 1048576 ? size : 1048576) : 0;
  }
  return 0;
}
void setbuf(FILE* fp, char* buf) { setvbuf(fp, buf, buf ? 0 : 2, 8192); }
unsigned long fread(void* p, unsigned long sz, unsigned long n, FILE* fp) {
  if (!sz || !n) return 0;
  struct __ftl_stream* rf = __ftl_rf(fp);
  if (rf) {
    struct __ftl_fsave s;
    __ftl_fpush(fp, rf, &s);
    unsigned long k = __ftl_stdin_fread(p, sz, n, fp);
    __ftl_fpop(rf, &s);
    return k;
  }
  long fd = (long)fp - 1;
  long want = (long)(sz * n), got = 0;
  if (fd == 0) {
    struct __ftl_flock* l = 0;
    __FTL_SIN_IN(l);
    if (want > 0) got = (long)__ftl_stdin_fread(p, 1, (unsigned long)want, fp);
    __FTL_SIN_OUT(l);
  } else {
    while (got < want) {
      long r = __builtin_syscall(__FTL_NR_read, fd, (long)((char*)p + got), want - got);
      if (r == -4) continue;
      if (r <= 0) break;
      got += r;
    }
  }
  return (unsigned long)got / sz;
}
unsigned long fread_unlocked(void* p, unsigned long sz, unsigned long n, FILE* fp) { return fread(p, sz, n, fp); }
char** environ;
long __ftl_sysret(long r) {
  if (r < 0 && r > -4096) { errno = (int)-r; return -1; }
  return r;
}
char* getenv(const char* name) {
  long nl = strlen(name);
  for (char** e = environ; e && *e; e++)
    if (**e == *name && strncmp(*e, name, nl) == 0 && (*e)[nl] == '=') return *e + nl + 1;
  return 0;
}
//@cuda
unsigned long __ftl_auxval(unsigned long type);
#if defined(__linux__)
char* secure_getenv(const char* name) { return __ftl_auxval(23) ? 0 : getenv(name); }
#endif
//@end-cuda
char** __ftl_env_owned;
static void env_drop(const char* name, long nl) {
  long n = 0;
  for (char** e = environ; e && *e; e++) {
    if (strncmp(*e, name, nl) == 0 && (*e)[nl] == '=') continue;
    environ[n++] = *e;
  }
  if (environ) environ[n] = 0;
}
int unsetenv(const char* name) {
  const char* end = strchrnul(name, '=');
  if (end == name || *end) { errno = 22; return -1; }
  env_drop(name, end - name);
  return 0;
}
static int env_put(char* entry, long nl) {
  long n = 0;
  for (; environ && environ[n]; n++)
    if (strncmp(environ[n], entry, nl + 1) == 0) { environ[n] = entry; return 0; }
  char** grown = (char**)malloc((n + 2) * sizeof(char*));
  if (!grown) { errno = 12; return -1; }
  for (long i = 0; i < n; i++) grown[i] = environ[i];
  grown[n] = entry;
  grown[n + 1] = 0;
  if (__ftl_env_owned == environ) free(environ);
  environ = __ftl_env_owned = grown;
  return 0;
}
int setenv(const char* name, const char* value, int overwrite) {
  const char* end = strchrnul(name, '=');
  if (end == name || *end) { errno = 22; return -1; }
  if (!overwrite && getenv(name)) return 0;
  long nl = end - name, vl = strlen(value);
  char* entry = (char*)malloc(nl + vl + 2);
  if (!entry) { errno = 12; return -1; }
  memcpy(entry, name, nl);
  entry[nl] = '=';
  memcpy(entry + nl + 1, value, vl + 1);
  return env_put(entry, nl);
}
int putenv(char* entry) {
  char* eq = strchr(entry, '=');
  if (!eq) return unsetenv(entry);
  if (eq == entry) { errno = 22; return -1; }
  return env_put(entry, eq - entry);
}
int creat(const char* path, int mode) { return open(path, 1 | 64 | 512, mode); }
int pipe(int* fds);
int pipe2(int* fds, int flags);
int dup2(int fd, int to);
int stat(const char* path, struct stat* st);
int S_ISLNK(unsigned m) { return (m & 0170000) == 0120000; }
int S_ISCHR(unsigned m) { return (m & 0170000) == 0020000; }
int S_ISBLK(unsigned m) { return (m & 0170000) == 0060000; }
int S_ISFIFO(unsigned m) { return (m & 0170000) == 0010000; }
int S_ISSOCK(unsigned m) { return (m & 0170000) == 0140000; }
int mkdir(const char* path, unsigned mode);
int rmdir(const char* path);
int unlink(const char* path);
int link(const char* from, const char* to);
int fork(void);
int execve(const char* path, char* const* argv, char* const* envp);
int execv(const char* path, char* const* argv) { return execve(path, argv, environ); }
static const char __ftl_cs_path[] = "/bin:/usr/bin";
static const char* __ftl_path_next(const char* d, const char* file, char* buf) {
#if defined(__ftl_windows__)
  const char* end = strchr(d, ';');
#else
  const char* end = strchr(d, ':');
#endif
  long dl = end ? end - d : (long)strlen(d);
  if (snprintf(buf, 4096, "%.*s%s%s", (int)dl, d, dl ? "/" : "", file) >= 4096) *buf = 0;
  return end ? end + 1 : 0;
}
static void __ftl_exec(const char* path, char* const* argv, char* const* envp) {
  execve(path, argv, envp);
  if (errno != 8) return;
  long n = 0;
  while (argv[n]) n++;
  char* a[n + 3];
  a[0] = (char*)"/bin/sh", a[1] = (char*)path, a[2] = 0;
  for (long i = 1; i <= n; i++) a[i + 1] = argv[i];
  execve(a[0], a, envp);
}
int execvpe(const char* file, char* const* argv, char* const* envp) {
  if (!*file) return errno = 2, -1;
  if (strchr(file, '/')) return __ftl_exec(file, argv, envp), -1;
  const char* d = getenv("PATH");
  char buf[4096];
  int seen = 0;
  for (d = d ? d : __ftl_cs_path; d;) {
    d = __ftl_path_next(d, file, buf);
    __ftl_exec(buf, argv, envp);
    if (errno == 13) seen = 1;
    else if (errno != 2 && errno != 20 && errno != 116 && errno != 19 && errno != 110) return -1;
  }
  if (seen) errno = 13;
  return -1;
}
int execvp(const char* file, char* const* argv) { return execvpe(file, argv, environ); }
int utimensat(int dir, const char* path, const struct timespec* times, int flags);
struct utimbuf { long actime; long modtime; };
int utime(const char* path, const struct utimbuf* t) {
  struct timespec ts[2] = {{t ? t->actime : 0, t ? 0 : (1L << 30) - 1}, {t ? t->modtime : 0, t ? 0 : (1L << 30) - 1}};
  return utimensat(-100, path, ts, 0);
}
int utimes(const char* path, const struct timeval* tv) {
  struct timespec ts[2];
  if (tv) ts[0].tv_sec = tv[0].tv_sec, ts[0].tv_nsec = tv[0].tv_usec * 1000, ts[1].tv_sec = tv[1].tv_sec, ts[1].tv_nsec = tv[1].tv_usec * 1000;
  return utimensat(-100, path, tv ? ts : 0, 0);
}
int futimens(int fd, const struct timespec* times);
static int __ftl_utimes_at(int dir, const char* path, const struct timeval* tv, int flags) {
  struct timespec ts[2];
  if (tv) ts[0].tv_sec = tv[0].tv_sec, ts[0].tv_nsec = tv[0].tv_usec * 1000, ts[1].tv_sec = tv[1].tv_sec, ts[1].tv_nsec = tv[1].tv_usec * 1000;
  return path ? utimensat(dir, path, tv ? ts : 0, flags) : futimens(dir, tv ? ts : 0);
}
int lutimes(const char* path, const struct timeval* tv) { return __ftl_utimes_at(-100, path, tv, 0x100); }
int futimes(int fd, const struct timeval* tv) { return __ftl_utimes_at(fd, 0, tv, 0); }
int futimesat(int dir, const char* path, const struct timeval* tv) { return __ftl_utimes_at(dir, path, tv, 0); }
unsigned major(unsigned long dev) { return (unsigned)(((dev >> 8) & 0xfff) | ((dev >> 32) & ~0xfffUL)); }
unsigned minor(unsigned long dev) { return (unsigned)((dev & 0xff) | ((dev >> 12) & ~0xffUL)); }
unsigned long makedev(unsigned ma, unsigned mi) {
  return ((unsigned long)(ma & 0xfff) << 8) | ((unsigned long)(ma & ~0xfffU) << 32) | (mi & 0xff) | ((unsigned long)(mi & ~0xffU) << 12);
}
char* gcvt(double x, int nd, char* buf) {
  if (nd > 17) nd = 17;
  sprintf(buf, "%.*g", nd, x);
  return buf;
}
static int __ftl_execl(int kind, const char* path, const char* arg, va_list ap) {
  va_list c;
  va_copy(c, ap);
  long n = 1;
  for (const char* a = arg; a; n++) a = va_arg(c, const char*);
  va_end(c);
  char* argv[n];
  argv[0] = (char*)arg;
  for (long i = 1; i < n; i++) argv[i] = va_arg(ap, char*);
  if (kind == 1) return execve(path, argv, va_arg(ap, char* const*));
  return kind ? execvp(path, argv) : execv(path, argv);
}
int execl(const char* path, const char* arg, ...) {
  va_list ap;
  va_start(ap, arg);
  int r = __ftl_execl(0, path, arg, ap);
  va_end(ap);
  return r;
}
int execle(const char* path, const char* arg, ...) {
  va_list ap;
  va_start(ap, arg);
  int r = __ftl_execl(1, path, arg, ap);
  va_end(ap);
  return r;
}
int execlp(const char* file, const char* arg, ...) {
  va_list ap;
  va_start(ap, arg);
  int r = __ftl_execl(2, file, arg, ap);
  va_end(ap);
  return r;
}
int waitpid(int pid, int* status, int options);
int wait(int* status) { return waitpid(-1, status, 0); }
int WIFEXITED(int s) { return (s & 0x7f) == 0; }
int WEXITSTATUS(int s) { return (s >> 8) & 0xff; }
int WIFSIGNALED(int s) { return (s & 0x7f) != 0x7f && (s & 0x7f) != 0; }
int WTERMSIG(int s) { return s & 0x7f; }
int WIFSTOPPED(int s) { return (s & 0xff) == 0x7f; }
int WSTOPSIG(int s) { return (s >> 8) & 0xff; }
int WIFCONTINUED(int s) { return s == 0xffff; }
int fcntl(int fd, int cmd, ...);
long syscall(long n, ...);
struct pollfd { int fd; short events; short revents; };
typedef unsigned long nfds_t;
int poll(struct pollfd* fds, unsigned long n, int timeout);
typedef unsigned int socklen_t;
typedef unsigned char u_char;
typedef unsigned short u_short;
typedef unsigned int u_int;
typedef unsigned long u_long;
typedef unsigned int uint;
typedef unsigned short ushort;
typedef unsigned long ulong;
typedef unsigned char u_int8_t;
typedef unsigned short u_int16_t;
typedef unsigned int u_int32_t;
typedef unsigned long u_int64_t;
typedef long quad_t;
typedef unsigned long u_quad_t;
typedef long register_t;
typedef long loff_t;
typedef int daddr_t;
typedef int key_t;
typedef unsigned long fsblkcnt_t;
typedef unsigned long fsfilcnt_t;
struct timeb { long time; unsigned short millitm; short timezone, dstflag; };
int ftime(struct timeb* t) {
  struct timespec ts;
  clock_gettime(0, &ts);
  t->time = ts.tv_sec, t->millitm = (unsigned short)(ts.tv_nsec / 1000000), t->timezone = t->dstflag = 0;
  return 0;
}
typedef char* caddr_t;
#if defined(__APPLE__)
#define __FTL_APPLE(field) field
typedef unsigned char sa_family_t;
#else
#define __FTL_APPLE(field)
typedef unsigned short sa_family_t;
#endif
typedef unsigned short in_port_t;
typedef unsigned int in_addr_t;
struct sockaddr { __FTL_APPLE(unsigned char sa_len;) sa_family_t sa_family; char sa_data[14]; };
struct sockaddr_storage { __FTL_APPLE(unsigned char ss_len;) sa_family_t ss_family; char __ss_padding[118]; unsigned long __ss_align; };
struct in_addr { in_addr_t s_addr; };
struct ip_mreq { struct in_addr imr_multiaddr; struct in_addr imr_interface; };
struct sockaddr_in { __FTL_APPLE(unsigned char sin_len;) sa_family_t sin_family; in_port_t sin_port; struct in_addr sin_addr; unsigned char sin_zero[8]; };
struct in6_addr {
  union { unsigned char s6_addr[16]; unsigned short s6_addr16[8]; unsigned int s6_addr32[4];
    union { unsigned char __u6_addr8[16]; unsigned short __u6_addr16[8]; unsigned int __u6_addr32[4]; } __in6_u; };
};
struct ipv6_mreq { struct in6_addr ipv6mr_multiaddr; unsigned int ipv6mr_interface; };
const struct in6_addr in6addr_any = {{0}};
const struct in6_addr in6addr_loopback = {{0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1}};
int IN6_IS_ADDR_UNSPECIFIED(const struct in6_addr* a) { static const unsigned char z[16]; return !memcmp(a, z, 16); }
int IN6_IS_ADDR_LOOPBACK(const struct in6_addr* a) {
  static const unsigned char l[16] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1};
  return !memcmp(a, l, 16);
}
int IN6_IS_ADDR_LINKLOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xfe && (a->s6_addr[1] & 0xc0) == 0x80; }
int IN6_IS_ADDR_SITELOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xfe && (a->s6_addr[1] & 0xc0) == 0xc0; }
int IN6_IS_ADDR_MULTICAST(const struct in6_addr* a) { return a->s6_addr[0] == 0xff; }
int IN6_IS_ADDR_MC_NODELOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xff && (a->s6_addr[1] & 15) == 1; }
int IN6_IS_ADDR_MC_LINKLOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xff && (a->s6_addr[1] & 15) == 2; }
int IN6_IS_ADDR_MC_SITELOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xff && (a->s6_addr[1] & 15) == 5; }
int IN6_IS_ADDR_MC_ORGLOCAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xff && (a->s6_addr[1] & 15) == 8; }
int IN6_IS_ADDR_MC_GLOBAL(const struct in6_addr* a) { return a->s6_addr[0] == 0xff && (a->s6_addr[1] & 15) == 14; }
int IN6_IS_ADDR_V4COMPAT(const struct in6_addr* a) {
  static const unsigned char z[12];
  return !memcmp(a, z, 12) && (a->s6_addr[12] | a->s6_addr[13] | a->s6_addr[14] || a->s6_addr[15] > 1);
}
int IN6_IS_ADDR_V4MAPPED(const struct in6_addr* a) {
  static const unsigned char m[12] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff};
  return !memcmp(a, m, 12);
}
struct sockaddr_in6 {
  __FTL_APPLE(unsigned char sin6_len;) sa_family_t sin6_family; in_port_t sin6_port; unsigned int sin6_flowinfo; struct in6_addr sin6_addr;
  unsigned int sin6_scope_id;
};
struct sockaddr_un { __FTL_APPLE(unsigned char sun_len;) sa_family_t sun_family; char sun_path[108]; };
//@cuda
unsigned long SUN_LEN(const struct sockaddr_un* p) { return __builtin_offsetof(struct sockaddr_un, sun_path) + strlen(p->sun_path); }
//@end-cuda
struct linger { int l_onoff; int l_linger; };
struct iovec { void* iov_base; unsigned long iov_len; };
struct msghdr {
  void* msg_name; socklen_t msg_namelen; struct iovec* msg_iov; unsigned long msg_iovlen; void* msg_control;
  unsigned long msg_controllen; int msg_flags;
};
struct mmsghdr { struct msghdr msg_hdr; unsigned int msg_len; };
struct cmsghdr { unsigned long cmsg_len; int cmsg_level; int cmsg_type; };
struct in_pktinfo { int ipi_ifindex; struct in_addr ipi_spec_dst; struct in_addr ipi_addr; };
struct in6_pktinfo { struct in6_addr ipi6_addr; unsigned int ipi6_ifindex; };
struct cmsghdr* __ftl_cmsg_nxthdr(struct msghdr* m, struct cmsghdr* c) {
  unsigned char* end = (unsigned char*)m->msg_control + m->msg_controllen;
  if (c->cmsg_len < sizeof(struct cmsghdr)) return 0;
  c = (struct cmsghdr*)((unsigned char*)c + ((c->cmsg_len + 7) & ~7ul));
  if ((unsigned char*)(c + 1) > end || (unsigned char*)c + ((c->cmsg_len + 7) & ~7ul) > end) return 0;
  return c;
}
struct ucred { int pid; unsigned int uid; unsigned int gid; };
struct ifaddrs {
  struct ifaddrs* ifa_next; char* ifa_name; unsigned int ifa_flags; struct sockaddr* ifa_addr;
  struct sockaddr* ifa_netmask;
  union { struct sockaddr *ifa_broadaddr, *ifa_dstaddr, *ifa_ifu; };
  void* ifa_data;
};
int getifaddrs(struct ifaddrs** out) { *out = 0; errno = 38; return -1; }
void freeifaddrs(struct ifaddrs* a) { (void)a; }
struct ifmap { unsigned long mem_start, mem_end; unsigned short base_addr; unsigned char irq, dma, port; };
struct ifreq {
  union { char ifr_name[16]; };
  union {
    struct sockaddr ifr_addr, ifr_dstaddr, ifr_broadaddr, ifr_netmask, ifr_hwaddr;
    short ifr_flags;
    int ifr_metric, ifr_ifindex, ifr_bandwidth, ifr_qlen, ifr_mtu;
    struct ifmap ifr_map;
    char ifr_slave[16], ifr_newname[16];
    char* ifr_data;
  };
};
struct ifconf { int ifc_len; union { char* ifc_buf; struct ifreq* ifc_req; }; };
static long __ftl_ifreq(unsigned long req, char name[16], int* index) {
  struct { char name[16]; int index; char rest[20]; } r = {{0}, *index, {0}};
  for (int i = 0; i < 16 && name[i]; ++i) r.name[i] = name[i];
  long fd = __builtin_syscall(__FTL_NR_socket, 2, 2 | 524288, 0);
  if (fd < 0) return fd;
  long rc = __builtin_syscall(__FTL_NR_ioctl, fd, req, (long)&r);
  __builtin_syscall(__FTL_NR_close, fd);
  for (int i = 0; i < 16; ++i) name[i] = r.name[i];
  *index = r.index;
  return rc;
}
unsigned int if_nametoindex(const char* name) {
  char n[16] = {0};
  int index = 0;
  for (int i = 0; name[i]; ++i) {
    if (i == 15) return errno = 19, 0u;
    n[i] = name[i];
  }
  long rc = __ftl_ifreq(0x8933, n, &index);
  return rc < 0 ? (errno = (int)-rc, 0u) : (unsigned int)index;
}
char* if_indextoname(unsigned int index, char* name) {
  char n[16] = {0};
  int i = (int)index;
  long rc = __ftl_ifreq(0x8910, n, &i);
  if (rc < 0) return errno = rc == -19 ? 6 : (int)-rc, (char*)0;
  for (int k = 0; k < 16; ++k) name[k] = n[k];
  return name;
}
int res_init(void) { return 0; }
struct addrinfo {
  int ai_flags; int ai_family; int ai_socktype; int ai_protocol; socklen_t ai_addrlen; struct sockaddr* ai_addr;
  char* ai_canonname; struct addrinfo* ai_next;
};
int socket(int domain, int type, int protocol);
long sendto(int fd, const void* p, unsigned long n, int flags, const struct sockaddr* a, socklen_t an);
long recvfrom(int fd, void* p, unsigned long n, int flags, struct sockaddr* a, socklen_t* an);
long send(int fd, const void* p, unsigned long n, int flags) { return sendto(fd, p, n, flags, 0, 0); }
long recv(int fd, void* p, unsigned long n, int flags) { return recvfrom(fd, p, n, flags, 0, 0); }
unsigned short htons(unsigned short v) { return (unsigned short)(v << 8 | v >> 8); }
unsigned short ntohs(unsigned short v) { return (unsigned short)(v << 8 | v >> 8); }
unsigned int htonl(unsigned int v) { return __builtin_bswap32(v); }
unsigned int ntohl(unsigned int v) { return __builtin_bswap32(v); }
unsigned short bswap_16(unsigned short v) { return __builtin_bswap16(v); }
unsigned int bswap_32(unsigned int v) { return __builtin_bswap32(v); }
unsigned long bswap_64(unsigned long v) { return __builtin_bswap64(v); }
int __ftl_pton4(const char* s, unsigned char* out) {
  for (int i = 0; i < 4; i++) {
    if (*s < '0' || *s > '9') return 0;
    int v = 0, k = 0;
    for (; *s >= '0' && *s <= '9' && k < 4; s++, k++) v = v * 10 + (*s - '0');
    if (v > 255 || k > 3 || (k > 1 && s[-k] == '0')) return 0;
    out[i] = (unsigned char)v;
    if (i < 3 && *s++ != '.') return 0;
  }
  return *s == 0;
}
int __ftl_pton6(const char* s, unsigned char* out) {
  unsigned short w[8];
  int n = 0, gap = -1;
  if (s[0] == ':' && s[1] == ':') {
    gap = 0;
    s += 2;
    if (!*s) goto done;
  } else if (*s == ':') {
    return 0;
  }
  for (;;) {
    if (n >= 8) return 0;
    const char* t = s;
    int v = 0, k = 0;
    while (k < 4 && __ftl_hexval(*s) >= 0) v = v * 16 + __ftl_hexval(*s++), k++;
    if (*s == '.' && n <= 6) {
      unsigned char v4[4];
      if (!__ftl_pton4(t, v4)) return 0;
      w[n++] = (unsigned short)(v4[0] << 8 | v4[1]);
      w[n++] = (unsigned short)(v4[2] << 8 | v4[3]);
      break;
    }
    if (!k) return 0;
    w[n++] = (unsigned short)v;
    if (!*s) break;
    if (*s++ != ':') return 0;
    if (*s == ':') {
      if (gap >= 0) return 0;
      gap = n;
      if (!*++s) break;
    }
  }
done:
  if (gap < 0 ? n != 8 : n > 7) return 0;
  for (int i = 0, j = 0; i < 8; i++) {
    int v = 0;
    if (gap >= 0 && i >= gap && i < gap + 8 - n) v = 0;
    else v = w[j++];
    out[2 * i] = (unsigned char)(v >> 8);
    out[2 * i + 1] = (unsigned char)v;
  }
  return 1;
}
int inet_pton(int af, const char* s, void* dst) {
  if (af == 2) return __ftl_pton4(s, (unsigned char*)dst);
  if (af == 10) return __ftl_pton6(s, (unsigned char*)dst);
  errno = 97;
  return -1;
}
const char* inet_ntop(int af, const void* src, char* dst, socklen_t n) {
  const unsigned char* b = (const unsigned char*)src;
  char buf[48];
  int k = 0;
  if (af == 2) {
    k = snprintf(buf, sizeof buf, "%d.%d.%d.%d", b[0], b[1], b[2], b[3]);
  } else if (af == 10) {
    int best = -1, blen = 0;
    for (int i = 0; i < 8;) {
      int j = i;
      while (j < 8 && !b[2 * j] && !b[2 * j + 1]) j++;
      if (j - i > blen && j - i >= 2) best = i, blen = j - i;
      i = j > i ? j : i + 1;
    }
    for (int i = 0; i < 8; i++) {
      if (i == best) {
        k += snprintf(buf + k, sizeof buf - k, "::");
        i += blen - 1;
        continue;
      }
      if (i == 6 && best == 0 && (blen == 6 || (blen == 5 && b[10] == 0xff && b[11] == 0xff))) {
        k += snprintf(buf + k, sizeof buf - k, "%s%d.%d.%d.%d", blen == 5 ? ":" : "", b[12], b[13], b[14], b[15]);
        break;
      }
      if (i && i != best + blen) buf[k++] = ':';
      k += snprintf(buf + k, sizeof buf - k, "%x", b[2 * i] << 8 | b[2 * i + 1]);
    }
    buf[k] = 0;
  } else {
    errno = 97;
    return 0;
  }
  if ((unsigned)k >= n) {
    errno = 28;
    return 0;
  }
  memcpy(dst, buf, (unsigned long)k + 1);
  return dst;
}
int inet_aton(const char* s, struct in_addr* a) {
  unsigned long part[4], v;
  int n = 0;
  for (;; s++) {
    if (*s < '0' || *s > '9') return 0;
    int base = *s != '0' ? 10 : s[1] == 'x' || s[1] == 'X' ? 16 : 8;
    s += base == 16 ? 2 : base == 8;
    if (base == 16 && !isxdigit((unsigned char)*s)) return 0;
    for (v = 0;; s++) {
      int d = *s >= '0' && *s <= '9' ? *s - '0' : (*s | 32) >= 'a' && (*s | 32) <= 'f' && base == 16 ? (*s | 32) - 'a' + 10 : 99;
      if (d >= base) break;
      if ((v = v * base + d) > 0xffffffffUL) return 0;
    }
    if (*s != '.') break;
    if (n == 3 || v > 255) return 0;
    part[n++] = v;
  }
  if (*s && *s != ' ' && (unsigned)(*s - '\t') > 4) return 0;
  if (v > 0xffffffffUL >> 8 * n) return 0;
  for (int i = 0; i < n; i++) v |= part[i] << (24 - 8 * i);
  if (a) a->s_addr = __builtin_bswap32((unsigned)v);
  return 1;
}
in_addr_t inet_addr(const char* s) {
  struct in_addr a;
  return inet_aton(s, &a) ? a.s_addr : 0xffffffffu;
}
static int __ftl_numeric(const char* s, unsigned char* out, unsigned* scope) {
  struct in_addr a;
  char text[48], *end;
  unsigned long k = strcspn(s, "%"), v;
  *scope = 0;
  if (!s[strcspn(s, " \t\n\v\f\r")] && inet_aton(s, &a)) return memcpy(out, &a, 4), 2;
  if (k >= sizeof text) return 0;
  memcpy(text, s, k), text[k] = 0;
  if (!__ftl_pton6(text, out)) return 0;
  if (!s[k]) return 10;
  if (isdigit((unsigned char)s[k + 1])) {
    v = strtoul(s + k + 1, &end, 10);
    return *end || v > 0xffffffffUL ? 0 : (*scope = (unsigned)v, 10);
  }
  if ((out[0] == 0xfe && (out[1] & 0xc0) == 0x80) || (out[0] == 0xff && (out[1] & 15) == 2)) *scope = if_nametoindex(s + k + 1);
  return *scope ? 10 : 0;
}
static char* __ftl_etc_file(const char* path, long* len) {
  int fd = open(path, 02000000);
  char* buf = fd >= 0 ? (char*)malloc(65536) : 0;
  long n = 0, r;
  while (buf && n < 65535 && (r = read(fd, buf + n, (unsigned long)(65535 - n))) > 0) n += r;
  if (fd >= 0) close(fd);
  if (buf) buf[n] = 0;
  *len = n;
  return buf;
}
static char* __ftl_etc_word(char** at) {
  char* p = *at;
  while (*p == ' ' || *p == '\t' || *p == '\r') p++;
  if (!*p || *p == '#') return 0;
  char* t = p;
  while (*p && *p != ' ' && *p != '\t' && *p != '\r' && *p != '#') p++;
  if (*p == '#') *p = 0;
  else if (*p) *p++ = 0;
  *at = p;
  return t;
}
int __ftl_find_service(const char* name, int port, const char* proto, char* name_out, char* proto_out) {
  static const char known[8][7] = {"ftp", "ssh", "telnet", "smtp", "domain", "http", "pop3", "https"};
  static const short ports[8] = {21, 22, 23, 25, 53, 80, 110, 443};
  long len;
  int found = -1;
#if defined(__linux__)
  char* buf = __ftl_etc_file("/etc/services", &len);
  for (char* line = buf; buf && line < buf + len && found < 0;) {
    char* eol = strchr(line, '\n');
    if (!eol) eol = buf + len;
    *eol = 0;
    char *at = line, *official = __ftl_etc_word(&at), *num = official ? __ftl_etc_word(&at) : 0;
    char* slash = num ? strchr(num, '/') : 0;
    if (slash && (!proto || !strcmp(slash + 1, proto))) {
      int here = atoi(num), hit = name ? !strcmp(official, name) : here == port;
      for (char* alias; name && !hit && (alias = __ftl_etc_word(&at));) hit = !strcmp(alias, name);
      if (hit) {
        snprintf(name_out, 64, "%s", official);
        snprintf(proto_out, 16, "%s", slash + 1);
        found = here;
      }
    }
    line = eol + 1;
  }
  free(buf);
#endif
  for (int i = 0; i < 8 && found < 0; i++)
    if ((name ? !strcmp(name, known[i]) : port == ports[i])
        && (!proto || !strcmp(proto, "tcp") || (!strcmp(proto, "udp") && (i == 4 || i == 7)))) {
      snprintf(name_out, 64, "%s", known[i]);
      snprintf(proto_out, 16, "%s", proto ? proto : "tcp");
      found = ports[i];
    }
  return found;
}
static __thread char __ftl_hosts_name[256];
static int __ftl_hosts_reverse(const void* addr, int family) {
  int hit = 0;
#if defined(__linux__)
  long len;
  char* buf = __ftl_etc_file("/etc/hosts", &len);
  for (char* line = buf; buf && line < buf + len && !hit;) {
    char* eol = strchr(line, '\n');
    if (!eol) eol = buf + len;
    *eol = 0;
    unsigned char a[16] = {0};
    char *at = line, *num = __ftl_etc_word(&at), *official = num ? __ftl_etc_word(&at) : 0;
    int fam = !official ? 0 : __ftl_pton4(num, a) ? 2 : __ftl_pton6(num, a) ? 10 : 0;
    if (fam == family && !memcmp(a, addr, fam == 2 ? 4 : 16))
      hit = 1, snprintf(__ftl_hosts_name, sizeof __ftl_hosts_name, "%s", official);
    line = eol + 1;
  }
  free(buf);
#endif
  return hit;
}
int getnameinfo(const struct sockaddr* sa, socklen_t len, char* host, socklen_t hl, char* serv, socklen_t sl, int flags) {
  const struct sockaddr_in* a4 = (const struct sockaddr_in*)sa;
  const struct sockaddr_in6* a6 = (const struct sockaddr_in6*)sa;
  if (sa->sa_family != 2 && sa->sa_family != 10) return -6;
  const void* addr = sa->sa_family == 2 ? (const void*)&a4->sin_addr : (const void*)&a6->sin6_addr;
  if (host && hl && !(flags & 1) && __ftl_hosts_reverse(addr, sa->sa_family)) {
    if (snprintf(host, hl, "%s", __ftl_hosts_name) >= (int)hl) return -12;
  } else {
    if (flags & 8) return -2;
    char zone[16];
    int link = sa->sa_family == 10 && ((a6->sin6_addr.s6_addr[0] == 0xfe && (a6->sin6_addr.s6_addr[1] & 0xc0) == 0x80)
                                       || (a6->sin6_addr.s6_addr[0] == 0xff && (a6->sin6_addr.s6_addr[1] & 15) == 2));
    unsigned scope = sa->sa_family == 10 ? a6->sin6_scope_id : 0;
    if (host && hl && !inet_ntop(sa->sa_family, addr, host, hl)) return -12;
    unsigned long at = host && hl ? strlen(host) : 0;
    if (at && scope) {
      if (!link || flags & 256 || !if_indextoname(scope, zone)) snprintf(zone, sizeof zone, "%u", scope);
      if (snprintf(host + at, hl - at, "%%%s", zone) >= (int)(hl - at)) return -12;
    }
  }
  unsigned short port = sa->sa_family == 2 ? a4->sin_port : a6->sin6_port;
  int p = (port >> 8 | port << 8) & 0xffff;
  char name[64], proto[16];
  if (serv && sl && !(flags & 2) && __ftl_find_service(0, p, flags & 16 ? "udp" : "tcp", name, proto) >= 0)
    return snprintf(serv, sl, "%s", name) >= (int)sl ? -12 : 0;
  if (serv && sl && snprintf(serv, sl, "%d", p) >= (int)sl) return -12;
  return 0;
}
#if defined(__ftl_host_os__)
int __ftl_hosts(const char* name, int family, unsigned char (*out)[16], int* fams, int max);
#else
static int __ftl_hosts(const char* name, int family, unsigned char (*out)[16], int* fams, int max) {
  int n = 0, fd = open("/etc/hosts", 02000000);
  char* buf = fd >= 0 ? (char*)malloc(65536) : 0;
  long len = 0, r;
  while (buf && len < 65535 && (r = read(fd, buf + len, (unsigned long)(65535 - len))) > 0) len += r;
  if (fd >= 0) close(fd);
  for (char* line = buf; buf && line < buf + len && n < max;) {
    char* eol = line;
    while (eol < buf + len && *eol != '\n') eol++;
    *eol = 0;
    char* hash = strchr(line, '#');
    if (hash) *hash = 0;
    char *tok[2] = {0, 0}, *official = 0;
    unsigned char a[16];
    int fam = 0;
    for (char* p = line; *p;) {
      while (*p == ' ' || *p == '\t' || *p == '\r') *p++ = 0;
      if (!*p) break;
      char* t = p;
      while (*p && *p != ' ' && *p != '\t' && *p != '\r') p++;
      if (*p) *p++ = 0;
      if (!tok[0]) {
        tok[0] = t;
        memset(a, 0, 16);
        fam = __ftl_pton4(t, a) ? 2 : __ftl_pton6(t, a) ? 10 : 0;
      } else if (!official) official = t;
      if (t == tok[0]) continue;
      if (fam && (!family || family == fam) && !strcasecmp(t, name)) {
        if (!n) snprintf(__ftl_hosts_name, sizeof __ftl_hosts_name, "%s", official);
        memcpy(out[n], a, 16), fams[n++] = fam;
        break;
      }
    }
    line = eol + 1;
  }
  free(buf);
  if (!n && !strcasecmp(name, "localhost"))
    for (int f = 2; f <= 10 && n < max; f += 8)
      if (!family || family == f) {
        memset(out[n], 0, 16);
        if (f == 2) out[n][0] = 127, out[n][3] = 1;
        else out[n][15] = 1;
        fams[n++] = f;
      }
  return n;
}
#endif
#if defined(__linux__) && !defined(__ftl_host_os__)
int __ftl_dns(const char* name, int family, int config, unsigned char (*out)[16], int* fams, int max, char* canon, long until);
#endif
static int __ftl_lookup(const char* name, int family, int config, unsigned char (*out)[16], int* fams, int max, long until) {
  int n = __ftl_hosts(name, family, out, fams, max);
#if defined(__linux__) && !defined(__ftl_host_os__)
  if (!n && !strchr(name, ':')) n = __ftl_dns(name, family, config, out, fams, max, __ftl_hosts_name, until);
#endif
  return n ? n : -2;
}
void freeaddrinfo(struct addrinfo* ai);
__attribute__((noinline)) static void __ftl_service(const char* s, int socktype, long* p) {
  char name[64], proto[16];
  p[0] = socktype == 0 || socktype == 1 ? __ftl_find_service(s, 0, "tcp", name, proto) : -1;
  p[1] = socktype == 0 || socktype == 2 ? __ftl_find_service(s, 0, "udp", name, proto) : -1;
}
int __ftl_addrinfo(const char* node, const char* service, const struct addrinfo* hints, struct addrinfo** res, long until) {
  int family = hints ? hints->ai_family : 0;
  if (!node && !service) return -2;
  if (family && family != 2 && family != 10) return -6;
  int socktype = hints ? hints->ai_socktype : 0, nt = socktype ? 1 : 3;
  int types[3] = {socktype ? socktype : 1, 2, 3};
  long ports[3] = {0, 0, 0};
  if (service) {
    char* end;
    long port = strtol(service, &end, 10);
    if ((end == service || *end) && hints && hints->ai_flags & 0x400) return -2;
    if (end != service && !*end) {
      if (port < 0 || port > 65535) return -8;
      ports[0] = ports[1] = ports[2] = port;
    } else {
      long p[2];
      __ftl_service(service, socktype, p);
      nt = 0;
      for (int t = 1; t <= 2; t++)
        if (p[t - 1] >= 0 && p[t - 1] <= 65535) types[nt] = t, ports[nt++] = p[t - 1];
      if (!nt) return -8;
    }
  }
  unsigned char addrs[48][16];
  unsigned scope = 0;
  int fams[48], n = 0;
  int canon = hints && hints->ai_flags & 2;
  if (canon && !node) return -1;
  int gflags = hints ? hints->ai_flags : 0;
  memset(addrs, 0, sizeof addrs);
  if (!node) {
    for (int k = 0; k < 2; k++) {
      int f = (k == 0) == !!(gflags & 1) ? 2 : 10;
      if (family && f != family) continue;
      if (!(gflags & 1)) addrs[n][f == 2 ? 3 : 15] = 1;
      if (!(gflags & 1) && f == 2) addrs[n][0] = 127;
      fams[n++] = f;
    }
  } else {
    snprintf(__ftl_hosts_name, sizeof __ftl_hosts_name, "%s", node);
    int fam = __ftl_numeric(node, addrs[0], &scope), v4 = family == 10 && gflags & 8;
    if (fam && family && fam != family && !(v4 && fam == 2)) return -9;
    if (fam) fams[n++] = fam;
    else if (gflags & 4) return -2;
    else n = __ftl_lookup(node, family, gflags & 32, addrs, fams, 48, until);
    if (v4 && !fam && (n < 0 || gflags & 16)) {
      int k = n < 0 ? 0 : n, more = k < 48 ? __ftl_lookup(node, 2, 0, addrs + k, fams + k, 48 - k, until) : 0;
      n = more > 0 ? k + more : n;
    }
    if (n < 0) return n;
    for (int k = 0; v4 && k < n; k++)
      if (fams[k] == 2) {
        memcpy(addrs[k] + 12, addrs[k], 4), memset(addrs[k], 0, 12);
        addrs[k][10] = addrs[k][11] = 0xff, fams[k] = 10;
      }
  }
  if (!n) return -2;
  struct addrinfo* head = 0;
  for (int j = n * nt; j-- > 0;) {
    int i = j / nt, type = types[j % nt];
    unsigned short port = (unsigned short)ports[j % nt];
    struct addrinfo* ai = (struct addrinfo*)calloc(1, sizeof(struct addrinfo) + sizeof(struct sockaddr_in6));
    if (!ai) {
      freeaddrinfo(head);
      return -10;
    }
    struct sockaddr* sa = (struct sockaddr*)(ai + 1);
    struct sockaddr_in* s4 = (struct sockaddr_in*)sa;
    struct sockaddr_in6* s6 = (struct sockaddr_in6*)sa;
    if (fams[i] == 2) {
      s4->sin_family = 2;
      __FTL_APPLE(s4->sin_len = sizeof *s4;)
      s4->sin_port = htons(port);
      memcpy(&s4->sin_addr, addrs[i], 4);
      ai->ai_addrlen = sizeof(struct sockaddr_in);
    } else {
      s6->sin6_family = 10;
      __FTL_APPLE(s6->sin6_len = sizeof *s6;)
      s6->sin6_port = htons(port);
      memcpy(s6->sin6_addr.s6_addr, addrs[i], 16);
      s6->sin6_scope_id = scope;
      ai->ai_addrlen = sizeof(struct sockaddr_in6);
    }
    ai->ai_family = fams[i];
    ai->ai_socktype = type;
    ai->ai_protocol = hints && hints->ai_protocol ? hints->ai_protocol : type == 1 ? 6 : type == 2 ? 17 : 0;
    ai->ai_addr = sa;
    ai->ai_next = head;
    head = ai;
  }
  if (canon && !(head->ai_canonname = strdup(__ftl_hosts_name))) {
    freeaddrinfo(head);
    return -10;
  }
  *res = head;
  return 0;
}
int getaddrinfo(const char* node, const char* service, const struct addrinfo* hints, struct addrinfo** res) {
  return __ftl_addrinfo(node, service, hints, res, 0);
}
struct hostent { char* h_name; char** h_aliases; int h_addrtype; int h_length; char** h_addr_list; };
int h_errno;
struct hostent* gethostbyname(const char* name) {
  static struct hostent h;
  static unsigned char addrs[48][16];
  static char* list[49];
  static char* aliases[1];
  static char host[256];
  unsigned scope;
  int fams[48], n;
  snprintf(__ftl_hosts_name, sizeof __ftl_hosts_name, "%s", name);
  if ((n = __ftl_numeric(name, addrs[0], &scope)) != 0) n = n == 2 ? 1 : -2;
  else n = __ftl_lookup(name, 2, 0, addrs, fams, 48, 0);
  if (n < 0) {
    h_errno = n == -3 ? 2 : n == -5 ? 4 : n == -2 ? 1 : 3;
    return 0;
  }
  for (int i = 0; i < n; i++) list[i] = (char*)addrs[i];
  list[n] = 0;
  snprintf(host, sizeof host, "%s", __ftl_hosts_name);
  h.h_name = host, h.h_aliases = aliases, h.h_addrtype = 2, h.h_length = 4, h.h_addr_list = list;
  return &h;
}
const char* hstrerror(int e) {
  static const char* const text[] = {"Resolver Error 0 (no error)", "Unknown host", "Host name lookup failure",
                                     "Unknown server error", "No address associated with name"};
  return e < 0 ? "Resolver internal error" : e < 5 ? text[e] : "Unknown resolver error";
}
struct hostent* gethostbyaddr(const void* addr, unsigned len, int type) {
  static struct hostent h;
  static unsigned char bytes[16];
  static char *list[2], *aliases[1], host[256];
  struct sockaddr_in6 a6;
  struct sockaddr_in* a4 = (struct sockaddr_in*)&a6;
  memset(&a6, 0, sizeof a6);
  if (!(type == 2 && len == 4) && !(type == 10 && len == 16)) {
    h_errno = 3;
    return 0;
  }
  a6.sin6_family = (sa_family_t)type;
  memcpy(type == 2 ? (void*)&a4->sin_addr : (void*)&a6.sin6_addr, addr, len);
  if (getnameinfo((const struct sockaddr*)&a6, type == 2 ? sizeof *a4 : sizeof a6, host, sizeof host, 0, 0, 8)) {
    h_errno = 1;
    return 0;
  }
  memcpy(bytes, addr, len);
  list[0] = (char*)bytes, list[1] = 0;
  h.h_name = host, h.h_aliases = aliases, h.h_addrtype = type, h.h_length = (int)len, h.h_addr_list = list;
  return &h;
}
void freeaddrinfo(struct addrinfo* ai) {
  while (ai) {
    struct addrinfo* n = ai->ai_next;
    free(ai->ai_canonname);
    free(ai);
    ai = n;
  }
}
const char* gai_strerror(int e) {
  static const char* const text[] = {"Success", "Bad value for ai_flags", "Name or service not known",
      "Temporary failure in name resolution", "Non-recoverable failure in name resolution",
      "No address associated with hostname", "ai_family not supported", "ai_socktype not supported",
      "Servname not supported for ai_socktype", "Address family for hostname not supported", "Memory allocation failure",
      "System error", "Result too large for supplied buffer"};
  return e <= 0 && e >= -12 ? text[-e] : "Unknown error";
}
typedef union epoll_data { void* ptr; int fd; unsigned int u32; unsigned long u64; } epoll_data_t;
#if defined(__x86_64__)
struct epoll_event { __ftl_packed unsigned int events; epoll_data_t data; };
#else
struct epoll_event { unsigned int events; epoll_data_t data; };
#endif
int epoll_pwait(int ep, struct epoll_event* evs, int n, int timeout, const void* sigmask);
int epoll_wait(int ep, struct epoll_event* evs, int n, int timeout) { return epoll_pwait(ep, evs, n, timeout, 0); }
typedef unsigned long eventfd_t;
int eventfd(unsigned int count, int flags);
int eventfd_read(int fd, eventfd_t* v) { return read(fd, v, 8) == 8 ? 0 : -1; }
int eventfd_write(int fd, eventfd_t v) { return write(fd, &v, 8) == 8 ? 0 : -1; }
int ioctl(int fd, unsigned long req, ...);
int memfd_create(const char* name, unsigned flags);
struct flock { short l_type, l_whence; long l_start, l_len; int l_pid; };
struct inotify_event { int wd; unsigned mask, cookie, len; char name[0]; };
struct rusage {
  struct timeval ru_utime, ru_stime;
  long ru_maxrss, ru_ixrss, ru_idrss, ru_isrss, ru_minflt, ru_majflt, ru_nswap, ru_inblock, ru_oublock, ru_msgsnd,
      ru_msgrcv, ru_nsignals, ru_nvcsw, ru_nivcsw;
};
typedef struct { unsigned long __bits[16]; } cpu_set_t;
int sched_getaffinity(int pid, unsigned long size, cpu_set_t* set);
void CPU_ZERO(cpu_set_t* s) { for (int i = 0; i < 16; i++) s->__bits[i] = 0; }
unsigned long CPU_ALLOC_SIZE(int n) { return (n + 63UL) / 64 * 8; }
cpu_set_t* CPU_ALLOC(int n) { return calloc(1, CPU_ALLOC_SIZE(n)); }
void CPU_FREE(cpu_set_t* s) { free(s); }
void CPU_ZERO_S(unsigned long size, cpu_set_t* s) { memset(s, 0, size); }
void CPU_SET_S(int c, unsigned long size, cpu_set_t* s) {
  if ((unsigned long)c / 8 < size) s->__bits[(unsigned)c / 64] |= 1UL << (c % 64);
}
void CPU_CLR_S(int c, unsigned long size, cpu_set_t* s) {
  if ((unsigned long)c / 8 < size) s->__bits[(unsigned)c / 64] &= ~(1UL << (c % 64));
}
int CPU_ISSET_S(int c, unsigned long size, const cpu_set_t* s) {
  return (unsigned long)c / 8 < size ? (int)(s->__bits[(unsigned)c / 64] >> (c % 64) & 1) : 0;
}
void CPU_SET(int c, cpu_set_t* s) { CPU_SET_S(c, sizeof *s, s); }
void CPU_CLR(int c, cpu_set_t* s) { CPU_CLR_S(c, sizeof *s, s); }
int CPU_ISSET(int c, const cpu_set_t* s) { return CPU_ISSET_S(c, sizeof *s, s); }
int CPU_EQUAL(const cpu_set_t* a, const cpu_set_t* b) { return memcmp(a, b, sizeof *a) == 0; }
int CPU_COUNT_S(unsigned long size, const cpu_set_t* s) {
  int c = 0;
  for (unsigned long i = 0; i < size / 8; i++) c += __builtin_popcountl(s->__bits[i]);
  return c;
}
int CPU_COUNT(const cpu_set_t* s) { return CPU_COUNT_S(sizeof *s, s); }
long __ftl_phys_pages(int avail);
//@cuda
//@else
unsigned long __ftl_auxval(unsigned long type);
//@end-cuda
int __ftl_page_size(void);
long sysconf(int name) {
  switch (name) {
    case 85: case 86: return __ftl_phys_pages(name == 86);
#if defined(__APPLE__)
    case 30: return 16384;
#elif defined(__aarch64__) && defined(__linux__)
    case 30: return __ftl_page_size();
#else
    case 30: return 4096;
#endif
    case 249: case 250: {
      long m = (long)__ftl_auxval(51);
      if (name == 249) return m ? m : MINSIGSTKSZ;
      if (m < MINSIGSTKSZ) m = MINSIGSTKSZ;
      return 4 * m > SIGSTKSZ ? 4 * m : SIGSTKSZ;
    }
    case 2: return 100;
    case 4: {
      unsigned long l[2];
      return __builtin_syscall(__FTL_NR_getrlimit, 7, (long)l) == 0 ? (long)l[0] : 256;
    }
    case 0: return 2097152;
    case 69: case 70: return 1024;
    case 75: return PTHREAD_STACK_MIN;
    case 173: return -1;
    case 83: case 84: {
      cpu_set_t set;
      return sched_getaffinity(0, sizeof set, &set) == 0 ? CPU_COUNT(&set) : 1;
    }
    default: errno = 22; return -1;
  }
}
struct statfs {
  long f_type, f_bsize;
  unsigned long f_blocks, f_bfree, f_bavail, f_files, f_ffree;
  struct { int __val[2]; } f_fsid;
  long f_namelen, f_frsize, f_flags, f_spare[4];
#if defined(__APPLE__)
  char f_fstypename[16], f_mntonname[1024], f_mntfromname[1024];
#endif
};
int statfs(const char* path, struct statfs* buf);
int fstatfs(int fd, struct statfs* buf);
struct statvfs {
  unsigned long f_bsize, f_frsize, f_blocks, f_bfree, f_bavail, f_files, f_ffree, f_favail, f_fsid, f_flag, f_namemax;
  int __f_spare[6];
};
static long __ftl_pathconf(int r, const struct statfs* s, int name) {
  switch (name) {
    case 0:
      if (r < 0) return -1;
      return s->f_type == 0xEF53 ? 65000 : s->f_type == 0x9123683E ? 65535 : s->f_type == 0x58465342 ? 2147483647 : 127;
    case 1: case 2: return 255;
    case 3: return r < 0 ? -1 : s->f_namelen;
    case 4: case 5: return 4096;
    case 6: case 7: return 1;
    case 8: return 0;
    case 16: return r < 0 ? -1 : s->f_bsize;
    default: errno = 22; return -1;
  }
}
long pathconf(const char* path, int name) {
  struct statfs s;
  return __ftl_pathconf(statfs(path, &s), &s, name);
}
long fpathconf(int fd, int name) {
  struct statfs s;
  return __ftl_pathconf(fstatfs(fd, &s), &s, name);
}
unsigned long confstr(int name, char* buf, unsigned long n) {
  if (name != 0) return errno = 22, 0;
  if (n) {
    unsigned long k = n < sizeof __ftl_cs_path ? n - 1 : sizeof __ftl_cs_path - 1;
    memcpy(buf, __ftl_cs_path, k);
    buf[k] = 0;
  }
  return sizeof __ftl_cs_path;
}
int lockf(int fd, int cmd, long len) {
  struct flock l = {cmd == 0 ? 2 : 1, 1, 0, len, 0};
  if (cmd == 3) {
    l.l_type = 0;
    if (fcntl(fd, 5, &l) < 0) return -1;
    if (l.l_type == 2 || l.l_pid == getpid()) return 0;
    return errno = 13, -1;
  }
  if ((unsigned)cmd > 2) return errno = 22, -1;
  return fcntl(fd, cmd == 1 ? 7 : 6, &l);
}
static int __ftl_statvfs_of(int r, const struct statfs* s, struct statvfs* v) {
  if (r != 0) return r;
  v->f_bsize = (unsigned long)s->f_bsize, v->f_frsize = (unsigned long)(s->f_frsize ? s->f_frsize : s->f_bsize);
  v->f_blocks = s->f_blocks, v->f_bfree = s->f_bfree, v->f_bavail = s->f_bavail;
  v->f_files = s->f_files, v->f_ffree = s->f_ffree, v->f_favail = s->f_ffree;
  v->f_fsid = (unsigned long)(unsigned)s->f_fsid.__val[0] | (unsigned long)(unsigned)s->f_fsid.__val[1] << 32;
  v->f_flag = (unsigned long)s->f_flags & ~32UL, v->f_namemax = (unsigned long)s->f_namelen;
  return 0;
}
int statvfs(const char* path, struct statvfs* buf) { struct statfs s; return __ftl_statvfs_of(statfs(path, &s), &s, buf); }
int fstatvfs(int fd, struct statvfs* buf) { struct statfs s; return __ftl_statvfs_of(fstatfs(fd, &s), &s, buf); }
struct stat64 {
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
#if defined(__x86_64__)
  long __unused[3];
#else
  unsigned __unused[2];
#endif
};
struct statfs64 {
  long f_type, f_bsize;
  unsigned long f_blocks, f_bfree, f_bavail, f_files, f_ffree;
  struct { int __val[2]; } f_fsid;
  long f_namelen, f_frsize, f_flags, f_spare[4];
};
long lseek(int fd, long off, int whence);
int ftruncate(int fd, long n);
int truncate(const char* path, long n);
long pread(int fd, void* p, unsigned long n, long off);
long pwrite(int fd, const void* p, unsigned long n, long off);
int openat(int dir, const char* path, int flags, ...);
int fstatat(int dir, const char* path, struct stat* st, int flags);
int fchmodat(int dir, const char* path, unsigned mode, int flags);
long lseek64(int fd, long off, int whence) { return lseek(fd, off, whence); }
int ftruncate64(int fd, long n) { return ftruncate(fd, n); }
int truncate64(const char* path, long n) { return truncate(path, n); }
long pread64(int fd, void* p, unsigned long n, long off) { return pread(fd, p, n, off); }
long pwrite64(int fd, const void* p, unsigned long n, long off) { return pwrite(fd, p, n, off); }
void* mmap64(void* a, unsigned long n, int prot, int flags, int fd, long off) { return mmap(a, n, prot, flags, fd, off); }
int open64(const char* path, int flags, ...) {
  va_list ap;
  va_start(ap, flags);
  int mode = va_arg(ap, int);
  va_end(ap);
  return open(path, flags, mode);
}
int openat64(int dir, const char* path, int flags, ...) {
  va_list ap;
  va_start(ap, flags);
  int mode = va_arg(ap, int);
  va_end(ap);
  return openat(dir, path, flags, mode);
}
int stat64(const char* path, struct stat64* st) { return stat(path, (struct stat*)st); }
int lstat64(const char* path, struct stat64* st) { return lstat(path, (struct stat*)st); }
int fstat64(int fd, struct stat64* st) { return fstat(fd, (struct stat*)st); }
int fstatat64(int dir, const char* path, struct stat64* st, int flags) { return fstatat(dir, path, (struct stat*)st, flags); }
static int __ftl_statfs64(int r, const struct statfs* s, struct statfs64* out) {
  if (!r) memcpy(out, s, sizeof *out);
  return r;
}
int statfs64(const char* path, struct statfs64* buf) { struct statfs s; return __ftl_statfs64(statfs(path, &s), &s, buf); }
int fstatfs64(int fd, struct statfs64* buf) { struct statfs s; return __ftl_statfs64(fstatfs(fd, &s), &s, buf); }
int lchmod(const char* path, unsigned mode) { return fchmodat(-100, path, mode, 0x100); }
typedef struct { unsigned long fds_bits[16]; } fd_set;
void FD_ZERO(fd_set* s) { for (int i = 0; i < 16; i++) s->fds_bits[i] = 0; }
void FD_SET(int fd, fd_set* s) { s->fds_bits[fd / 64] |= 1UL << (fd % 64); }
void FD_CLR(int fd, fd_set* s) { s->fds_bits[fd / 64] &= ~(1UL << (fd % 64)); }
int FD_ISSET(int fd, const fd_set* s) { return (int)(s->fds_bits[fd / 64] >> (fd % 64) & 1); }
struct winsize { unsigned short ws_row, ws_col, ws_xpixel, ws_ypixel; };
int lstat(const char* path, struct stat* st);
static int __ftl_mktemps(char* tmpl, int suffix, int dir, int flags) {
  unsigned long n = strlen(tmpl);
  if (suffix < 0 || n < 6 + (unsigned long)suffix || memcmp(tmpl + (n -= (unsigned long)suffix) - 6, "XXXXXX", 6)) {
    errno = 22;
    return -1;
  }
  static const char chars[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  for (int attempt = 0; attempt < 100; attempt++) {
    for (int i = 0; i < 6; i++) tmpl[n - 6 + i] = chars[__ftl_getrandom32() % 62];
    struct stat st;
    int fd = dir == 2 ? (lstat(tmpl, &st) < 0 && errno == 2 ? 0 : (errno = 17, -1))
             : dir ? mkdir(tmpl, 0700) : open(tmpl, 2 | 64 | 128 | (flags & ~3), 0600);
    if (fd >= 0 || errno != 17) return fd;
  }
  return -1;
}
static int __ftl_mktemp(char* tmpl, int dir, int flags) { return __ftl_mktemps(tmpl, 0, dir, flags); }
char* mkdtemp(char* tmpl) { return __ftl_mktemp(tmpl, 1, 0) ? 0 : tmpl; }
int mkstemp(char* tmpl) { return __ftl_mktemp(tmpl, 0, 0); }
char* mktemp(char* tmpl) {
  if (__ftl_mktemp(tmpl, 2, 0) < 0) *tmpl = 0;
  return tmpl;
}
int mkostemp(char* tmpl, int flags) { return __ftl_mktemp(tmpl, 0, flags); }
int mkstemps(char* tmpl, int suffix) { return __ftl_mktemps(tmpl, suffix, 0, 0); }
int mkostemps(char* tmpl, int suffix, int flags) { return __ftl_mktemps(tmpl, suffix, 0, flags); }
int getsubopt(char** opt, char* const* tokens, char** value) {
  char *s = *opt, *end = s;
  if (!*s) return -1;
  while (*end && *end != ',') end++;
  char* eq = (char*)memchr(s, '=', (unsigned long)(end - s));
  unsigned long n = (unsigned long)((eq ? eq : end) - s);
  int r = -1;
  for (int i = 0; tokens[i] && r < 0; i++)
    if (!strncmp(tokens[i], s, n) && !tokens[i][n]) r = i;
  *value = r < 0 ? s : eq ? eq + 1 : 0;
  if (*end) *end++ = 0;
  *opt = end;
  return r;
}
typedef struct { unsigned long __bits[16]; } sigset_t;
int sigaltstack(const struct stack_t* ss, struct stack_t* old);
int sigemptyset(sigset_t* s) { memset(s, 0, sizeof *s); return 0; }
int sigfillset(sigset_t* s) {
  memset(s, 0xff, sizeof *s);
  s->__bits[0] &= ~(3UL << 31);
  return 0;
}
int sigaddset(sigset_t* s, int sig) {
  if (sig < 1 || sig > 64 || sig == 32 || sig == 33) { errno = 22; return -1; }
  s->__bits[(sig - 1) / 64] |= 1UL << ((sig - 1) % 64);
  return 0;
}
int sigdelset(sigset_t* s, int sig) {
  if (sig < 1 || sig > 64 || sig == 32 || sig == 33) { errno = 22; return -1; }
  s->__bits[(sig - 1) / 64] &= ~(1UL << ((sig - 1) % 64));
  return 0;
}
int sigismember(const sigset_t* s, int sig) {
  if (sig < 1 || sig > 64) { errno = 22; return -1; }
  return (int)(s->__bits[(sig - 1) / 64] >> ((sig - 1) % 64) & 1);
}
union sigval { int sival_int; void* sival_ptr; };
typedef struct {
  int si_signo, si_errno, si_code, __pad0;
  union {
    int __pad[28];
    struct {
      int si_pid; unsigned si_uid;
      union { int si_status; union sigval si_value; int si_int; void* si_ptr; };
      long si_utime, si_stime;
    };
    struct { long si_band; int si_fd; };
    struct { int si_timerid, si_overrun; };
    void* si_addr;
  };
} siginfo_t;
struct sigaction {
  union {
    __sighandler_t sa_handler;
    void (*sa_sigaction)(int, siginfo_t*, void*);
  };
  sigset_t sa_mask;
  int sa_flags;
  void (*sa_restorer)(void);
};
void (*__ftl_sig_actions[65])(int, void*, void*);
void* __ftl_sig_infos[65];
void __ftl_sig_info(int sig, void* info, void* uc) { ((void (*)(int, siginfo_t*, void*))__ftl_sig_infos[sig])(sig, info, uc); }
//@cuda
__attribute__((noinline)) void __ftl_sig_deliver(int sig, void* info, void* uc) {
//@else
__attribute__((noinline)) void __ftl_sig_dispatch(int sig, void* info, void* uc) {
//@end-cuda
  if (sig < 1 || sig > 64) return;
  int saved = errno;
  int flags = __ftl_sig_flags[sig];
  if (flags & 0x80000000) __ftl_sig_flags[sig] = 0;
  if (flags & 4) {
    void (*f)(int, void*, void*) = __ftl_sig_actions[sig];
    if (f) f(sig, info, uc);
  } else {
    __sighandler_t h = __ftl_sig_handlers[sig];
    if (h != SIG_DFL && h != SIG_IGN) h(sig);
  }
  errno = saved;
}
//@cuda
unsigned long (*__ftl_sig_home)(void);
__attribute__((noinline)) void __ftl_sig_dispatch(int sig, void* info, void* uc) {
#if defined(__x86_64__) && !defined(__ftl_host_os__)
  unsigned long here = 0, home = __ftl_sig_home ? __ftl_sig_home() : 0;
  if (home) __asm__("mov %%fs:0, %0" : "=r"(here));
  if (home != here) {
    __builtin_syscall(158 , 0x1002 , home);
    __ftl_sig_deliver(sig, info, uc);
    __builtin_syscall(158, 0x1002, here);
    return;
  }
#endif
  __ftl_sig_deliver(sig, info, uc);
}
//@end-cuda
int sigaction(int sig, const struct sigaction* act, struct sigaction* old);
int pause(void);
int kill(int pid, int sig) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_kill, pid, sig)); }
int killpg(int pgrp, int sig) { return pgrp < 0 ? (errno = 22, -1) : kill(-pgrp, sig); }
#if defined(__aarch64__)
#define __FTL_SIGJMP_SAVE 22
#else
#define __FTL_SIGJMP_SAVE 8
#endif
typedef jmp_buf sigjmp_buf;
int sigsetjmp(long* env, int savemask);
void siglongjmp(long* env, int v);
struct __ftl_spawn_action { int kind; int fd; int to; int mode; char* path; };
typedef struct { int __n; struct __ftl_spawn_action* __a; } posix_spawn_file_actions_t;
typedef struct { int __flags; int __pgroup; sigset_t __sigdef; sigset_t __sigmask; } posix_spawnattr_t;
int posix_spawn_file_actions_init(posix_spawn_file_actions_t* fa) { fa->__n = 0; fa->__a = 0; return 0; }
int posix_spawn_file_actions_destroy(posix_spawn_file_actions_t* fa) {
  for (int i = 0; i < fa->__n; i++) free(fa->__a[i].path);
  free(fa->__a);
  fa->__n = 0;
  fa->__a = 0;
  return 0;
}
int __ftl_spawn_add(posix_spawn_file_actions_t* fa, int kind, int fd, int to, const char* path) {
  unsigned long bytes = sizeof(struct __ftl_spawn_action) * (unsigned long)(fa->__n + 1);
  struct __ftl_spawn_action* a = (struct __ftl_spawn_action*)realloc(fa->__a, bytes);
  if (!a) return 12;
  fa->__a = a;
  a[fa->__n].kind = kind;
  a[fa->__n].fd = fd;
  a[fa->__n].to = to;
  a[fa->__n].mode = 0;
  a[fa->__n].path = path ? strdup(path) : 0;
  if (path && !a[fa->__n].path) return 12;
  fa->__n++;
  return 0;
}
int posix_spawn_file_actions_adddup2(posix_spawn_file_actions_t* fa, int fd, int to) { return __ftl_spawn_add(fa, 0, fd, to, 0); }
int posix_spawn_file_actions_addclose(posix_spawn_file_actions_t* fa, int fd) { return __ftl_spawn_add(fa, 1, fd, 0, 0); }
int posix_spawn_file_actions_addchdir_np(posix_spawn_file_actions_t* fa, const char* path) { return __ftl_spawn_add(fa, 2, 0, 0, path); }
int posix_spawn_file_actions_addclosefrom_np(posix_spawn_file_actions_t* fa, int from) { return from < 0 ? 9 : __ftl_spawn_add(fa, 4, from, 0, 0); }
int posix_spawn_file_actions_addopen(posix_spawn_file_actions_t* fa, int fd, const char* path, int flags, int mode) {
  int r = __ftl_spawn_add(fa, 3, fd, flags, path);
  if (!r) fa->__a[fa->__n - 1].mode = mode;
  return r;
}
int posix_spawnattr_init(posix_spawnattr_t* at) { memset(at, 0, sizeof *at); return 0; }
int posix_spawnattr_destroy(posix_spawnattr_t* at) { return 0; }
int posix_spawnattr_setflags(posix_spawnattr_t* at, short flags) { return flags & ~0x1ff ? 22 : (at->__flags = flags, 0); }
int posix_spawnattr_getflags(const posix_spawnattr_t* at, short* flags) { *flags = (short)at->__flags; return 0; }
int posix_spawnattr_setpgroup(posix_spawnattr_t* at, int pg) { at->__pgroup = pg; return 0; }
int posix_spawnattr_setsigdefault(posix_spawnattr_t* at, const sigset_t* s) { at->__sigdef = *s; return 0; }
int posix_spawnattr_setsigmask(posix_spawnattr_t* at, const sigset_t* s) { at->__sigmask = *s; return 0; }
struct __ftl_spawn_args {
  const char* path;
  const posix_spawn_file_actions_t* fa;
  const posix_spawnattr_t* at;
  char* const* argv;
  char* const* envp;
  unsigned long mask;
  int err;
  int (*fn)(void*);
  void* fn_arg;
};
void __ftl_spawn_child(struct __ftl_spawn_args* a);
int __ftl_spawn(int* pid, const char* path, const posix_spawn_file_actions_t* fa, const posix_spawnattr_t* at, char* const* argv, char* const* envp, int search);
int posix_spawn(int* pid, const char* path, const posix_spawn_file_actions_t* fa, const posix_spawnattr_t* at,
                char* const* argv, char* const* envp) {
  return __ftl_spawn(pid, path, fa, at, argv, envp, 0);
}
int posix_spawnp(int* pid, const char* file, const posix_spawn_file_actions_t* fa, const posix_spawnattr_t* at,
                 char* const* argv, char* const* envp) {
  return __ftl_spawn(pid, file, fa, at, argv, envp, 1);
}
int system(const char* command) {
  if (!command) return 1;
#if defined(__ftl_windows__)
  char* argv[] = {(char*)"sh", (char*)"-c", (char*)command, 0};
  int pid = -1, e = __ftl_spawn(&pid, "/bin/sh", 0, 0, argv, environ, 0);
  if (e) errno = e;
#else
  static int __ftl_sys_mu, __ftl_sys_users;
  static struct sigaction __ftl_sys_int, __ftl_sys_quit;
  struct sigaction ign = {0};
  ign.sa_handler = SIG_IGN;
  __ftl_mutex_lock(&__ftl_sys_mu);
  if (__ftl_sys_users++ == 0) {
    sigaction(2, &ign, &__ftl_sys_int);
    sigaction(3, &ign, &__ftl_sys_quit);
  }
  __ftl_mutex_unlock(&__ftl_sys_mu);
  unsigned long chld = 1ul << 16, old_mask = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 0, (long)&chld, (long)&old_mask, 8);
  int pid = fork();
  if (pid == 0) {
    sigaction(2, &__ftl_sys_int, 0);
    sigaction(3, &__ftl_sys_quit, 0);
    __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&old_mask, 0, 8);
    char* argv[] = {(char*)"sh", (char*)"-c", (char*)command, 0};
    execve("/bin/sh", argv, environ);
    _exit(127);
  }
#endif
  int status = -1;
  if (pid >= 0) {
    status = 0;
    while (waitpid(pid, &status, 0) < 0)
      if (errno != 4) {
        status = -1;
        break;
      }
  }
#if !defined(__ftl_windows__)
  int e = errno;
  __ftl_mutex_lock(&__ftl_sys_mu);
  if (--__ftl_sys_users == 0) {
    sigaction(2, &__ftl_sys_int, 0);
    sigaction(3, &__ftl_sys_quit, 0);
  }
  __ftl_mutex_unlock(&__ftl_sys_mu);
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&old_mask, 0, 8);
  errno = e;
#endif
  return status;
}
int __ftl_popen_pid[__FTL_STREAMS];
FILE* popen(const char* command, const char* mode) {
  int reading = 0, writing = 0, cloexec = 0;
  for (const char* m = mode; *m; m++)
    if (*m == 'r') reading = 1;
    else if (*m == 'w') writing = 1;
    else if (*m == 'e') cloexec = 1;
    else return errno = 22, (FILE*)0;
  if (reading == writing) return errno = 22, (FILE*)0;
  int fds[2];
#if defined(__ftl_windows__)
  int ce = 0;
  if (pipe(fds) < 0) return 0;
#else
  int ce = 1;
  if (pipe2(fds, 02000000) < 0) return 0;
#endif
  for (int i = 0; i < 2; i++) fds[i] = (int)__ftl_above_std(fds[i], ce);
#if defined(__ftl_windows__)
  char* argv[] = {(char*)"sh", (char*)"-c", (char*)command, 0};
  struct __ftl_spawn_action ends[3 + __FTL_STREAMS] = {{0, reading ? fds[1] : fds[0], reading ? 1 : 0, 0, 0}, {1, fds[0], 0, 0, 0}, {1, fds[1], 0, 0, 0}};
  posix_spawn_file_actions_t fa = {3, ends};
  for (int i = 3; i < __FTL_STREAMS; i++)
    if (__ftl_popen_pid[i]) ends[fa.__n++] = (struct __ftl_spawn_action){1, i, 0, 0, 0};
  int pid = -1, e = __ftl_spawn(&pid, "/bin/sh", &fa, 0, argv, environ, 0);
  if (e) errno = e;
#else
  int pid = fork();
  if (pid == 0) {
    for (int i = 0; i < __FTL_STREAMS; i++)
      if (__ftl_popen_pid[i] && i != fds[0] && i != fds[1]) close(i);
    dup2(reading ? fds[1] : fds[0], reading ? 1 : 0);
    close(fds[0]);
    close(fds[1]);
    char* argv[] = {(char*)"sh", (char*)"-c", (char*)command, 0};
    execve("/bin/sh", argv, environ);
    _exit(127);
  }
#endif
  close(reading ? fds[1] : fds[0]);
  int fd = reading ? fds[0] : fds[1];
  if (ce || cloexec)
    __builtin_syscall(__FTL_NR_fcntl, fd, 2, cloexec);
  if (pid < 0) { close(fd); return 0; }
  if (fd >= __FTL_STREAMS) {
    __ftl_no_stream(fd);
    waitpid(pid, 0, 0);
    errno = 24;
    return 0;
  }
  __ftl_popen_pid[fd] = pid;
  if (fd >= 3) __ftl_stream_open(fd, 0, reading, 0);
  return (FILE*)(long)(fd + 1);
}
long __ftl_group_list(const char* user, unsigned gid, unsigned** out) {
  unsigned long n = 1, cap = 32, ul = strlen(user);
  unsigned* g = (unsigned*)malloc(cap * sizeof *g);
  if (!g) return errno = 12, -1;
  g[0] = gid;
  FILE* fp = fopen("/etc/group", "re");
  char* line = 0;
  unsigned long lcap = 0;
  while (fp && getdelim(&line, &lcap, '\n', fp) > 0) {
    char* c1 = strchr(line, ':');
    char* c2 = c1 ? strchr(c1 + 1, ':') : 0;
    char* c3 = c2 ? strchr(c2 + 1, ':') : 0;
    if (!c3 || c3 == c2 + 1) continue;
    unsigned id = 0;
    for (char* s = c2 + 1; *s >= '0' && *s <= '9'; s++) id = id * 10 + (unsigned)(*s - '0');
    for (char* s = c3 + 1;;) {
      char* e = s + strcspn(s, ",\n");
      if ((unsigned long)(e - s) == ul && !memcmp(s, user, ul)) {
        unsigned long k = 0;
        while (k < n && g[k] != id) k++;
        if (k < n) break;
        if (n == cap) {
          unsigned* m = (unsigned*)realloc(g, (cap *= 2) * sizeof *g);
          if (!m) { free(g), free(line), fclose(fp); return errno = 12, -1; }
          g = m;
        }
        g[n++] = id;
        break;
      }
      if (*e != ',') break;
      s = e + 1;
    }
  }
  free(line);
  if (fp) fclose(fp);
  *out = g;
  return (long)n;
}
int pclose(FILE* fp) {
  int fd = (int)((long)fp - 1), status = 0;
  if (!fp) return errno = 22, -1;
  int pid = fd >= 0 && fd < __FTL_STREAMS ? __ftl_popen_pid[fd] : -1;
  fclose(fp);
  if (pid > 0) __FTL_CAS4(&__ftl_popen_pid[fd], pid, 0);
  if (pid <= 0) return 0;
  while (waitpid(pid, &status, 0) < 0)
    if (errno != 4) return -1;
  return status;
}
struct dirent { unsigned long d_ino; long d_off; unsigned short d_reclen; __FTL_APPLE(unsigned short d_namlen;) unsigned char d_type; char d_name[256]; };
typedef struct { int fd; long pos, len; char buf[8192]; struct dirent entry; } DIR;
int closedir(DIR* d) {
  int r = close(d->fd);
  free(d);
  return r;
}
void rewinddir(DIR* d) {
  __builtin_syscall(__FTL_NR_lseek, d->fd, 0, 0);
  d->pos = d->len = 0;
}
DIR* opendir(const char* path);
struct dirent* readdir(DIR* d);
struct dirent64 { unsigned long d_ino; long d_off; unsigned short d_reclen; __FTL_APPLE(unsigned short d_namlen;) unsigned char d_type; char d_name[256]; };
struct dirent64* readdir64(DIR* d) { return (struct dirent64*)readdir(d); }
int __ftl_scandir_cmp(const void* a, const void* b, void* f) {
  return (*(int (**)(const struct dirent**, const struct dirent**))f)(a, b);
}
int scandir(const char* path, struct dirent*** list, int (*filter)(const struct dirent*),
            int (*compar)(const struct dirent**, const struct dirent**)) {
  DIR* d = opendir(path);
  if (!d) return -1;
  struct dirent **v = 0, *e;
  unsigned long n = 0, cap = 0;
  int saved = errno;
  errno = 0;
  while ((e = readdir(d))) {
    if (filter && !filter(e)) { errno = 0; continue; }
    unsigned long len = ((unsigned long)(e->d_name - (char*)e) + strlen(e->d_name) + 8) & ~7UL;
    struct dirent** nv = n < cap ? v : (struct dirent**)realloc(v, (cap = cap ? cap * 2 : 16) * sizeof *v);
    struct dirent* c = nv ? (struct dirent*)malloc(len) : 0;
    if (nv) v = nv;
    if (!c) { errno = 12; break; }
    memcpy(c, e, len);
    v[n++] = c;
    errno = 0;
  }
  if (errno) {
    int err = errno;
    while (n) free(v[--n]);
    free(v);
    closedir(d);
    errno = err;
    return -1;
  }
  closedir(d);
  if (compar && n > 1) qsort_r(v, n, sizeof *v, __ftl_scandir_cmp, &compar);
  errno = saved;
  *list = v;
  return (int)n;
}
int alphasort(const struct dirent** a, const struct dirent** b) { return strcoll((*a)->d_name, (*b)->d_name); }
int versionsort(const struct dirent** a, const struct dirent** b) { return strverscmp((*a)->d_name, (*b)->d_name); }
