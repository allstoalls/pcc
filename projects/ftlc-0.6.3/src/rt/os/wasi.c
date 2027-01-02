// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_WASI(name) __attribute__((import_module("wasi_snapshot_preview1"), import_name(#name)))
__FTL_WASI(args_get) uint32_t __wasi_args_get(uint32_t argv, uint32_t buf);
__FTL_WASI(args_sizes_get) uint32_t __wasi_args_sizes_get(uint32_t argc, uint32_t size);
__FTL_WASI(environ_get) uint32_t __wasi_environ_get(uint32_t env, uint32_t buf);
__FTL_WASI(environ_sizes_get) uint32_t __wasi_environ_sizes_get(uint32_t count, uint32_t size);
__FTL_WASI(clock_res_get) uint32_t __wasi_clock_res_get(uint32_t id, uint32_t res);
__FTL_WASI(clock_time_get) uint32_t __wasi_clock_time_get(uint32_t id, uint64_t precision, uint32_t time);
__FTL_WASI(fd_advise) uint32_t __wasi_fd_advise(uint32_t fd, uint64_t off, uint64_t len, uint32_t advice);
__FTL_WASI(fd_allocate) uint32_t __wasi_fd_allocate(uint32_t fd, uint64_t off, uint64_t len);
__FTL_WASI(fd_close) uint32_t __wasi_fd_close(uint32_t fd);
__FTL_WASI(fd_datasync) uint32_t __wasi_fd_datasync(uint32_t fd);
__FTL_WASI(fd_fdstat_get) uint32_t __wasi_fd_fdstat_get(uint32_t fd, uint32_t stat);
__FTL_WASI(fd_fdstat_set_flags) uint32_t __wasi_fd_fdstat_set_flags(uint32_t fd, uint32_t flags);
__FTL_WASI(fd_filestat_get) uint32_t __wasi_fd_filestat_get(uint32_t fd, uint32_t stat);
__FTL_WASI(fd_filestat_set_size) uint32_t __wasi_fd_filestat_set_size(uint32_t fd, uint64_t size);
__FTL_WASI(fd_filestat_set_times) uint32_t __wasi_fd_filestat_set_times(uint32_t fd, uint64_t atim, uint64_t mtim, uint32_t flags);
__FTL_WASI(fd_pread) uint32_t __wasi_fd_pread(uint32_t fd, uint32_t iovs, uint32_t n, uint64_t off, uint32_t nread);
__FTL_WASI(fd_prestat_get) uint32_t __wasi_fd_prestat_get(uint32_t fd, uint32_t prestat);
__FTL_WASI(fd_prestat_dir_name) uint32_t __wasi_fd_prestat_dir_name(uint32_t fd, uint32_t path, uint32_t len);
__FTL_WASI(fd_pwrite) uint32_t __wasi_fd_pwrite(uint32_t fd, uint32_t iovs, uint32_t n, uint64_t off, uint32_t nwritten);
__FTL_WASI(fd_read) uint32_t __wasi_fd_read(uint32_t fd, uint32_t iovs, uint32_t n, uint32_t nread);
__FTL_WASI(fd_readdir) uint32_t __wasi_fd_readdir(uint32_t fd, uint32_t buf, uint32_t len, uint64_t cookie, uint32_t used);
__FTL_WASI(fd_renumber) uint32_t __wasi_fd_renumber(uint32_t fd, uint32_t to);
__FTL_WASI(fd_seek) uint32_t __wasi_fd_seek(uint32_t fd, uint64_t off, uint32_t whence, uint32_t newoff);
__FTL_WASI(fd_sync) uint32_t __wasi_fd_sync(uint32_t fd);
__FTL_WASI(fd_write) uint32_t __wasi_fd_write(uint32_t fd, uint32_t iovs, uint32_t n, uint32_t nwritten);
__FTL_WASI(path_create_directory) uint32_t __wasi_path_create_directory(uint32_t fd, uint32_t path, uint32_t len);
__FTL_WASI(path_filestat_get)
uint32_t __wasi_path_filestat_get(uint32_t fd, uint32_t lookup, uint32_t path, uint32_t len, uint32_t stat);
__FTL_WASI(path_filestat_set_times)
uint32_t __wasi_path_filestat_set_times(uint32_t fd, uint32_t lookup, uint32_t path, uint32_t len, uint64_t atim,
                                        uint64_t mtim, uint32_t flags);
__FTL_WASI(path_link)
uint32_t __wasi_path_link(uint32_t fd, uint32_t lookup, uint32_t path, uint32_t len, uint32_t fd2, uint32_t path2,
                          uint32_t len2);
__FTL_WASI(path_open)
uint32_t __wasi_path_open(uint32_t fd, uint32_t lookup, uint32_t path, uint32_t len, uint32_t oflags, uint64_t rights,
                          uint64_t inheriting, uint32_t fdflags, uint32_t fd_out);
__FTL_WASI(path_readlink)
uint32_t __wasi_path_readlink(uint32_t fd, uint32_t path, uint32_t len, uint32_t buf, uint32_t buflen, uint32_t used);
__FTL_WASI(path_remove_directory) uint32_t __wasi_path_remove_directory(uint32_t fd, uint32_t path, uint32_t len);
__FTL_WASI(path_rename)
uint32_t __wasi_path_rename(uint32_t fd, uint32_t path, uint32_t len, uint32_t fd2, uint32_t path2, uint32_t len2);
__FTL_WASI(path_symlink)
uint32_t __wasi_path_symlink(uint32_t target, uint32_t tlen, uint32_t fd, uint32_t path, uint32_t len);
__FTL_WASI(path_unlink_file) uint32_t __wasi_path_unlink_file(uint32_t fd, uint32_t path, uint32_t len);
__FTL_WASI(poll_oneoff) uint32_t __wasi_poll_oneoff(uint32_t in, uint32_t out, uint32_t n, uint32_t nevents);
__FTL_WASI(proc_exit) _Noreturn void __wasi_proc_exit(uint32_t code);
__FTL_WASI(random_get) uint32_t __wasi_random_get(uint32_t buf, uint32_t len);
__FTL_WASI(sched_yield) uint32_t __wasi_sched_yield(void);

struct __wasi_iovec { uint32_t buf, len; };
struct __wasi_fdstat { uint8_t filetype; uint8_t pad0; uint16_t flags; uint32_t pad1; uint64_t rights, inheriting; };
struct __wasi_filestat {
  uint64_t dev, ino;
  uint8_t filetype;
  uint8_t pad[7];
  uint64_t nlink, size, atim, mtim, ctim;
};
struct __wasi_prestat { uint8_t tag; uint8_t pad[3]; uint32_t name_len; };
struct __wasi_dirent { uint64_t next, ino; uint32_t namlen; uint8_t type; uint8_t pad[3]; };
struct __wasi_subscription {
  uint64_t userdata;
  uint8_t tag;
  uint8_t pad0[7];
  uint32_t clock_id;
  uint32_t pad1;
  uint64_t timeout, precision;
  uint16_t flags;
  uint8_t pad2[6];
};
struct __wasi_event {
  uint64_t userdata;
  uint16_t error;
  uint8_t type;
  uint8_t pad0[5];
  uint64_t nbytes;
  uint16_t flags;
  uint8_t pad1[6];
};

__attribute__((cold, noinline)) static void __ftl_wasi_high(void) { __builtin_trap(); }
static uint32_t __ftl_wasi_lo(void* p, uint64_t n) {
  uint64_t a = (uint64_t)(uintptr_t)p;
  if (a >= 0x100000000ULL || n > 0x100000000ULL - a) __ftl_wasi_high();
  return (uint32_t)a;
}
static int __ftl_wasi_is_low(const void* p, uint64_t n) {
  uint64_t a = (uint64_t)(uintptr_t)p;
  return a < 0x100000000ULL && n <= 0x100000000ULL - a;
}
#define __FTL_WASI_BOUNCE 65536
static char __ftl_wasi_bounce[__FTL_WASI_BOUNCE];
static long __ftl_wasi_random(void* p, unsigned long n);
#define __FTL_PATH_MAX 8192
static char __ftl_wasi_path1[__FTL_PATH_MAX];
static char __ftl_wasi_path2[__FTL_PATH_MAX];

static const unsigned char __ftl_wasi_errnos[77] = {
  0, 7, 13, 98, 99, 97, 11, 114, 9, 74, 16, 125, 10, 103, 111, 104, 35, 89, 33, 122, 17, 14, 27, 113, 43, 84, 115,
  4, 22, 5, 106, 21, 40, 24, 31, 90, 72, 36, 100, 102, 101, 23, 105, 19, 2, 8, 37, 67, 12, 42, 92, 28, 38, 107,
  20, 39, 131, 88, 95, 25, 6, 75, 130, 1, 32, 71, 93, 91, 34, 30, 29, 3, 116, 110, 26, 18, 13};
static long __ftl_wasi_err(uint32_t e) { return e < 77 ? -(long)__ftl_wasi_errnos[e] : -5; }

#define __FTL_WASI_UID 1000
#define __FTL_WASI_FDS 1024
static unsigned char __ftl_wasi_fdmode[__FTL_WASI_FDS];
static unsigned char __ftl_wasi_cloexec[__FTL_WASI_FDS];
static uint64_t __ftl_wasi_cookie[__FTL_WASI_FDS];
static char* __ftl_wasi_dirpath[__FTL_WASI_FDS];
static struct { int fd; uint32_t used, at; uint64_t cookie; } __ftl_wasi_dircache = {-1, 0, 0, 0};
static unsigned char __ftl_wasi_dev[__FTL_WASI_FDS];
static long __ftl_wasi_dev_rw(int dev, void* p, unsigned long n, int write) {
  if (write) return dev == 3 ? -28 : (long)n;
  if (dev == 1) return 0;
  memset(p, 0, n);
  return (long)n;
}
static void __ftl_wasi_dev_stat(int dev, struct stat* st) {
  memset(st, 0, sizeof *st);
  st->st_mode = 0020666;
  st->st_rdev = dev == 1 ? 0x103 : dev == 2 ? 0x105 : 0x107;
  st->st_nlink = 1;
  st->st_blksize = 4096;
}
static int __ftl_wasi_filetype(int fd, struct __wasi_fdstat* st) {
  if (__wasi_fd_fdstat_get((uint32_t)fd, __ftl_wasi_lo(st, sizeof *st))) return -1;
  return st->filetype;
}

static long __ftl_wasi_rw(int fd, void* p, unsigned long n, long off, int write) {
  struct __wasi_iovec v;
  struct __wasi_fdstat st;
  uint32_t done = 0, e;
  if (n > 0x7ffff000UL) n = 0x7ffff000UL;
  if (n && (uintptr_t)p < 65536) return -14;
  if (fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dev[fd])
    return __ftl_wasi_fdmode[fd] == (write ? 1 : 2) ? -9 : __ftl_wasi_dev_rw(__ftl_wasi_dev[fd], p, n, write);
  if (__ftl_wasi_is_low(p, n)) {
    v.buf = (uint32_t)(uintptr_t)p, v.len = (uint32_t)n;
    uint32_t iv = __ftl_wasi_lo(&v, sizeof v), out = __ftl_wasi_lo(&done, 4);
    e = off < 0 ? (write ? __wasi_fd_write(fd, iv, 1, out) : __wasi_fd_read(fd, iv, 1, out))
                : (write ? __wasi_fd_pwrite(fd, iv, 1, (uint64_t)off, out) : __wasi_fd_pread(fd, iv, 1, (uint64_t)off, out));
    if (e && __ftl_wasi_filetype(fd, &st) == 3) return -21;
    return e ? __ftl_wasi_err(e) : (long)done;
  }
  long total = 0;
  while ((unsigned long)total < n) {
    uint32_t k = n - total < __FTL_WASI_BOUNCE ? (uint32_t)(n - total) : __FTL_WASI_BOUNCE;
    if (write) memcpy(__ftl_wasi_bounce, (char*)p + total, k);
    v.buf = __ftl_wasi_lo(__ftl_wasi_bounce, k), v.len = k;
    uint32_t iv = __ftl_wasi_lo(&v, sizeof v), out = __ftl_wasi_lo(&done, 4);
    e = off < 0 ? (write ? __wasi_fd_write(fd, iv, 1, out) : __wasi_fd_read(fd, iv, 1, out))
                : (write ? __wasi_fd_pwrite(fd, iv, 1, (uint64_t)(off + total), out)
                         : __wasi_fd_pread(fd, iv, 1, (uint64_t)(off + total), out));
    if (e) return total ? total : __ftl_wasi_err(e);
    if (!write) memcpy((char*)p + total, __ftl_wasi_bounce, done);
    total += done;
    if (done < k) break;
  }
  return total;
}

#define __FTL_WASI_PREOPENS 64
static struct { int fd; int len; char* name; } __ftl_wasi_pre[__FTL_WASI_PREOPENS];
static int __ftl_wasi_npre;
static char __ftl_wasi_names[4096];
static char __ftl_wasi_cwd[__FTL_PATH_MAX] = "/";

static long __ftl_wasi_absolute(const char* base, const char* in, char* out) {
  long n = 0;
  for (int pass = in[0] == '/'; pass < 2; pass++) {
    const char* s = pass ? in : base;
    while (*s) {
      while (*s == '/') s++;
      const char* c = s;
      while (*s && *s != '/') s++;
      long len = s - c;
      if (!len || (len == 1 && c[0] == '.')) continue;
      if (len == 2 && c[0] == '.' && c[1] == '.') {
        while (n > 0 && out[--n] != '/') {}
        continue;
      }
      if (n + 1 + len >= __FTL_PATH_MAX) return -36;
      out[n++] = '/';
      memcpy(out + n, c, len);
      n += len;
      out[n] = 0;
    }
  }
  if (!n) out[n++] = '/';
  out[n] = 0;
  return n;
}

static int __ftl_wasi_device(int dir, const char* path) {
  char abs[__FTL_PATH_MAX];
  if ((path[0] != '/' && dir != -100) || __ftl_wasi_absolute(__ftl_wasi_cwd, path, abs) != 9 || strncmp(abs, "/dev/", 5)) return 0;
  return !strcmp(abs + 5, "null") ? 1 : !strcmp(abs + 5, "zero") ? 2 : !strcmp(abs + 5, "full") ? 3 : 0;
}
static long __ftl_wasi_path(int dir, const char* path, char* out, uint32_t* fd) {
  if (!*path) return -2;
  if (path[0] != '/' && dir != -100) {
    if (dir >= 0 && dir < __FTL_WASI_FDS && __ftl_wasi_dev[dir]) return -20;
    unsigned long n = strlen(path);
    if (n >= __FTL_PATH_MAX) return -36;
    memcpy(out, path, n + 1);
    *fd = (uint32_t)dir;
    return (long)n;
  }
  char abs[__FTL_PATH_MAX];
  long n = __ftl_wasi_absolute(__ftl_wasi_cwd, path, abs);
  if (n < 0) return n;
  int best = -1, best_len = -1;
  for (int k = 0; k < __ftl_wasi_npre; k++) {
    int len = __ftl_wasi_pre[k].len;
    const char* name = __ftl_wasi_pre[k].name;
    if (len == 1) len = 0;
    if (len > best_len && !strncmp(abs, name, len) && (abs[len] == '/' || !abs[len])) best = k, best_len = len;
  }
  if (best < 0) return -2;
  const char* rest = abs + best_len;
  while (*rest == '/') rest++;
  if (!*rest) rest = ".";
  n = (long)strlen(rest);
  memcpy(out, rest, n + 1);
  unsigned long pl = strlen(path);
  if ((path[pl - 1] == '/' || (path[pl - 1] == '.' && (pl == 1 || path[pl - 2] == '/'))) && strcmp(rest, "."))
    out[n++] = '/', out[n] = 0;
  *fd = (uint32_t)__ftl_wasi_pre[best].fd;
  return n;
}

static void __ftl_wasi_preopens(void) {
  char* at = __ftl_wasi_names;
  for (int fd = 3; __ftl_wasi_npre < __FTL_WASI_PREOPENS; fd++) {
    struct __wasi_prestat p;
    if (__wasi_fd_prestat_get((uint32_t)fd, __ftl_wasi_lo(&p, sizeof p)) || p.tag != 0) break;
    char raw[__FTL_PATH_MAX];
    if (p.name_len >= sizeof raw || __wasi_fd_prestat_dir_name((uint32_t)fd, __ftl_wasi_lo(raw, p.name_len), p.name_len)) continue;
    raw[p.name_len] = 0;
    char norm[__FTL_PATH_MAX];
    long n = __ftl_wasi_absolute("/", raw, norm);
    if (n < 0 || at + n + 1 > __ftl_wasi_names + sizeof __ftl_wasi_names) continue;
    memcpy(at, norm, n + 1);
    __ftl_wasi_pre[__ftl_wasi_npre].fd = fd;
    __ftl_wasi_pre[__ftl_wasi_npre].len = (int)n;
    __ftl_wasi_pre[__ftl_wasi_npre++].name = at;
    at += n + 1;
  }
}

static uint32_t __ftl_wasi_held[__FTL_WASI_FDS];
static uint32_t __ftl_wasi_lowest(uint32_t fd) {
  static char dot[2] = ".";
  uint32_t k = 0, held = 0, p;
  struct __wasi_fdstat st;
  while (k < fd && k < __FTL_WASI_FDS && (__ftl_wasi_fdmode[k] || !__wasi_fd_fdstat_get(k, __ftl_wasi_lo(&st, sizeof st))))
    k++;
  if (k >= fd || k >= __FTL_WASI_FDS || !__ftl_wasi_npre) return fd;
  while (held < __FTL_WASI_FDS && !__wasi_path_open((uint32_t)__ftl_wasi_pre[0].fd, 0, __ftl_wasi_lo(dot, 1), 1, 2, 0,
                                                    0, 0, __ftl_wasi_lo(&p, 4))) {
    if (p == k) {
      if (!__wasi_fd_renumber(fd, k)) fd = k;
      else __wasi_fd_close(p);
      break;
    }
    __ftl_wasi_held[held++] = p;
    if (p > fd) break;
  }
  for (uint32_t i = 0; i < held; i++) __wasi_fd_close(__ftl_wasi_held[i]);
  return fd;
}
#define __FTL_WASI_ALL_RIGHTS 0x3fffffffUL
static const char* __ftl_wasi_dir_name(int fd) {
  if (fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dirpath[fd]) return __ftl_wasi_dirpath[fd];
  for (int k = 0; k < __ftl_wasi_npre; k++)
    if (__ftl_wasi_pre[k].fd == fd) return __ftl_wasi_pre[k].name;
  return 0;
}
static void __ftl_wasi_note_dir(uint32_t fd, int dir, const char* path) {
  struct __wasi_fdstat st;
  char abs[__FTL_PATH_MAX];
  const char* base = path[0] == '/' || dir == -100 ? __ftl_wasi_cwd : __ftl_wasi_dir_name(dir);
  free(__ftl_wasi_dirpath[fd]), __ftl_wasi_dirpath[fd] = 0;
  if (!base || __ftl_wasi_filetype((int)fd, &st) != 3) return;
  long n = __ftl_wasi_absolute(base, path, abs);
  if (n > 0 && (__ftl_wasi_dirpath[fd] = (char*)malloc((unsigned long)n + 1))) memcpy(__ftl_wasi_dirpath[fd], abs, n + 1);
}
static long __ftl_wasi_openat(int dir, const char* path, int flags) {
  uint32_t dfd, fd = 0;
  int dev = __ftl_wasi_device(dir, path);
  if (dev) {
    if (!__ftl_wasi_npre) return -2;
    memcpy(__ftl_wasi_path1, ".", 2);
    uint32_t e = __wasi_path_open((uint32_t)__ftl_wasi_pre[0].fd, 0, __ftl_wasi_lo(__ftl_wasi_path1, 1), 1, 2, 0, 0, 0,
                                  __ftl_wasi_lo(&fd, 4));
    if (e) return __ftl_wasi_err(e);
    fd = __ftl_wasi_lowest(fd);
    if (fd >= __FTL_WASI_FDS) return __wasi_fd_close(fd), -24;
    __ftl_wasi_fdmode[fd] = (unsigned char)((flags & 3) + 1), __ftl_wasi_dev[fd] = (unsigned char)dev;
    __ftl_wasi_cloexec[fd] = (flags & 02000000) != 0;
    return fd;
  }
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  int tmp = (flags & 020200000) == 020200000;
  if (tmp) {
    unsigned char r[8];
    if (n + 26 >= __FTL_PATH_MAX) return -36;
    memcpy(__ftl_wasi_path1 + n, "/.ftl-tmp-", 10);
    __ftl_wasi_random(r, 8);
    for (int k = 0; k < 16; k++) __ftl_wasi_path1[n + 10 + k] = "0123456789abcdef"[r[k / 2] >> (k % 2 * 4) & 15];
    n += 26;
    __ftl_wasi_path1[n] = 0;
    flags = (flags & ~020200000) | 0300;
  }
  uint32_t oflags = (flags & 0100 ? 1 : 0) | (flags & 0200000 ? 2 : 0) | (flags & 0200 ? 4 : 0) | (flags & 01000 ? 8 : 0);
  uint32_t fdflags = (flags & 02000 ? 1 : 0) | (flags & 010000 ? 2 : 0) | (flags & 04000 ? 4 : 0) | (flags & 04000000 ? 16 : 0);
  struct __wasi_fdstat dst;
  uint64_t inherit = __ftl_wasi_filetype((int)dfd, &dst) < 0 ? __FTL_WASI_ALL_RIGHTS : dst.inheriting, rights = inherit;
  int acc = flags & 3;
  if (acc == 0) rights &= ~((1UL << 0) | (1UL << 6) | (1UL << 8) | (1UL << 22));
  if (acc == 1) rights &= ~((1UL << 1) | (1UL << 14));
  uint32_t e = __wasi_path_open(dfd, flags & 0400000 ? 0 : 1, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n, oflags,
                                rights, inherit, fdflags, __ftl_wasi_lo(&fd, 4));
  if (tmp && !e) __wasi_path_unlink_file(dfd, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n);
  if (e) return __ftl_wasi_err(e);
  fd = __ftl_wasi_lowest(fd);
  if (fd < __FTL_WASI_FDS)
    __ftl_wasi_fdmode[fd] = (unsigned char)(acc + 1), __ftl_wasi_cookie[fd] = 0, __ftl_wasi_dev[fd] = 0,
    __ftl_wasi_cloexec[fd] = (flags & 02000000) != 0;
  if (fd < __FTL_WASI_FDS && acc == 0) __ftl_wasi_note_dir(fd, dir, path);
  return fd;
}
static long __ftl_wasi_memfd(void) {
  long fd = __ftl_wasi_openat(-100, "/tmp", 020200002);
  return fd >= 0 ? fd : __ftl_wasi_openat(-100, ".", 020200002);
}
static long __ftl_wasi_close(int fd) {
  uint32_t e = __wasi_fd_close((uint32_t)fd);
  if (!e && fd >= 0 && fd < __FTL_WASI_FDS)
    __ftl_wasi_fdmode[fd] = __ftl_wasi_dev[fd] = 0, free(__ftl_wasi_dirpath[fd]), __ftl_wasi_dirpath[fd] = 0;
  if (__ftl_wasi_dircache.fd == fd) __ftl_wasi_dircache.fd = -1;
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_lseek(int fd, long off, int whence) {
  struct __wasi_fdstat st;
  if (whence < 0 || whence > 2) return -22;
  if (fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dev[fd]) return 0;
  if (__ftl_wasi_filetype(fd, &st) == 3) {
    if (whence != 0 || off < 0 || fd >= __FTL_WASI_FDS) return -22;
    __ftl_wasi_cookie[fd] = (uint64_t)off;
    return off;
  }
  uint64_t at = 0;
  uint32_t e = __wasi_fd_seek((uint32_t)fd, (uint64_t)off, (uint32_t)whence, __ftl_wasi_lo(&at, 8));
  return e ? __ftl_wasi_err(e) : (long)at;
}
static unsigned __ftl_wasi_mode(uint8_t filetype) {
  static const unsigned modes[8] = {0, 0060644, 0020666, 0040755, 0100644, 0140755, 0140755, 0120777};
  return filetype < 8 ? modes[filetype] : 0;
}
static void __ftl_wasi_stat_out(const struct __wasi_filestat* w, struct stat* st) {
  memset(st, 0, sizeof *st);
  st->st_dev = w->dev;
  st->st_ino = w->ino;
  st->st_mode = __ftl_wasi_mode(w->filetype);
  st->st_nlink = (unsigned)w->nlink;
  st->st_uid = st->st_gid = __FTL_WASI_UID;
  st->st_size = (long)w->size;
  st->st_blksize = 4096;
  st->st_blocks = ((long)w->size + 511) / 512;
  st->st_atim.tv_sec = (long)(w->atim / 1000000000), st->st_atim.tv_nsec = (long)(w->atim % 1000000000);
  st->st_mtim.tv_sec = (long)(w->mtim / 1000000000), st->st_mtim.tv_nsec = (long)(w->mtim % 1000000000);
  st->st_ctim.tv_sec = (long)(w->ctim / 1000000000), st->st_ctim.tv_nsec = (long)(w->ctim % 1000000000);
}
static long __ftl_wasi_fstat(int fd, struct stat* st) {
  struct __wasi_filestat w;
  if (fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dev[fd]) return __ftl_wasi_dev_stat(__ftl_wasi_dev[fd], st), 0;
  uint32_t e = __wasi_fd_filestat_get((uint32_t)fd, __ftl_wasi_lo(&w, sizeof w));
  if (e) return __ftl_wasi_err(e);
  __ftl_wasi_stat_out(&w, st);
  return 0;
}
static long __ftl_wasi_fstatat(int dir, const char* path, struct stat* st, int flags) {
  uint32_t dfd;
  int dev = __ftl_wasi_device(dir, path);
  struct __wasi_filestat w;
  if (!*path && (flags & 0x1000)) return __ftl_wasi_fstat(dir, st);
  if (dev) return __ftl_wasi_dev_stat(dev, st), 0;
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  uint32_t e = __wasi_path_filestat_get(dfd, flags & 0x100 ? 0 : 1, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n,
                                        __ftl_wasi_lo(&w, sizeof w));
  if (e) return __ftl_wasi_err(e);
  __ftl_wasi_stat_out(&w, st);
  return 0;
}
static long __ftl_wasi_unlinkat(int dir, const char* path, int flags) {
  uint32_t dfd;
  if (flags & 0x200) {
    unsigned long len = strlen(path);
    while (len > 1 && path[len - 1] == '/') len--;
    unsigned long last = len;
    while (last > 0 && path[last - 1] != '/') last--;
    if (len - last == 1 && path[last] == '.') return -22;
    if (len - last == 2 && path[last] == '.' && path[last + 1] == '.') return -39;
  }
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  if (flags & 0x200 && n > 1 && __ftl_wasi_path1[n - 1] == '/') n--;
  uint32_t p = __ftl_wasi_lo(__ftl_wasi_path1, n);
  uint32_t e = flags & 0x200 ? __wasi_path_remove_directory(dfd, p, (uint32_t)n) : __wasi_path_unlink_file(dfd, p, (uint32_t)n);
  if (e && !(flags & 0x200)) {
    struct __wasi_filestat w;
    if (!__wasi_path_filestat_get(dfd, 0, p, (uint32_t)n, __ftl_wasi_lo(&w, sizeof w)) && w.filetype == 3) return -21;
  }
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_mkdirat(int dir, const char* path) {
  uint32_t dfd;
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  uint32_t e = __wasi_path_create_directory(dfd, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n);
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_renameat(int d1, const char* p1, int d2, const char* p2, int flags) {
  uint32_t f1, f2;
  if (flags) return -22;
  long n1 = __ftl_wasi_path(d1, p1, __ftl_wasi_path1, &f1);
  if (n1 < 0) return n1;
  long n2 = __ftl_wasi_path(d2, p2, __ftl_wasi_path2, &f2);
  if (n2 < 0) return n2;
  uint32_t e = __wasi_path_rename(f1, __ftl_wasi_lo(__ftl_wasi_path1, n1), (uint32_t)n1, f2,
                                  __ftl_wasi_lo(__ftl_wasi_path2, n2), (uint32_t)n2);
  if (e && f1 != f2) {
    struct __wasi_filestat w;
    if (__wasi_path_filestat_get(f1, 0, __ftl_wasi_lo(__ftl_wasi_path1, n1), (uint32_t)n1, __ftl_wasi_lo(&w, sizeof w))) return -2;
  }
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_linkat(int d1, const char* p1, int d2, const char* p2, int flags) {
  uint32_t f1, f2;
  long n1 = __ftl_wasi_path(d1, p1, __ftl_wasi_path1, &f1);
  if (n1 < 0) return n1;
  long n2 = __ftl_wasi_path(d2, p2, __ftl_wasi_path2, &f2);
  if (n2 < 0) return n2;
  uint32_t e = __wasi_path_link(f1, flags & 0x400 ? 1 : 0, __ftl_wasi_lo(__ftl_wasi_path1, n1), (uint32_t)n1, f2,
                                __ftl_wasi_lo(__ftl_wasi_path2, n2), (uint32_t)n2);
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_symlinkat(const char* target, int dir, const char* path) {
  uint32_t dfd;
  unsigned long tn = strlen(target);
  if (tn >= __FTL_PATH_MAX) return -36;
  memcpy(__ftl_wasi_path2, target, tn + 1);
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  uint32_t e = __wasi_path_symlink(__ftl_wasi_lo(__ftl_wasi_path2, tn), (uint32_t)tn, dfd,
                                   __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n);
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_readlinkat(int dir, const char* path, char* buf, unsigned long size) {
  uint32_t dfd, used = 0;
  if (!size) return -22;
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return n;
  uint32_t e = __wasi_path_readlink(dfd, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n,
                                    __ftl_wasi_lo(__ftl_wasi_path2, __FTL_PATH_MAX), __FTL_PATH_MAX, __ftl_wasi_lo(&used, 4));
  if (e) return __ftl_wasi_err(e);
  if (used > size) used = (uint32_t)size;
  memcpy(buf, __ftl_wasi_path2, used);
  return used;
}
static long __ftl_wasi_ftruncate(int fd, long size) {
  if (size < 0 || (fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dev[fd])) return -22;
  uint32_t e = __wasi_fd_filestat_set_size((uint32_t)fd, (uint64_t)size);
  return e ? __ftl_wasi_err(e) : 0;
}
static long __ftl_wasi_truncate(const char* path, long size) {
  long fd = __ftl_wasi_openat(-100, path, 1);
  if (fd < 0) return fd;
  long r = __ftl_wasi_ftruncate((int)fd, size);
  __ftl_wasi_close((int)fd);
  return r;
}
#define __FTL_WASI_DIRBUF 262144
static char __ftl_wasi_dirbuf[__FTL_WASI_DIRBUF];
static long __ftl_wasi_getdents(int fd, char* out, unsigned long size) {
  static const unsigned char dtypes[8] = {0, 6, 2, 4, 8, 12, 12, 10};
  if (fd < 0 || fd >= __FTL_WASI_FDS) return -9;
  if (__ftl_wasi_dircache.fd != fd || __ftl_wasi_dircache.cookie != __ftl_wasi_cookie[fd]) {
    uint32_t e = 0, used = 0;
    __ftl_wasi_dircache.fd = -1;
    for (int tries = 0; tries < 16; tries++) {
      e = __wasi_fd_readdir((uint32_t)fd, __ftl_wasi_lo(__ftl_wasi_dirbuf, sizeof __ftl_wasi_dirbuf),
                            sizeof __ftl_wasi_dirbuf, __ftl_wasi_cookie[fd], __ftl_wasi_lo(&used, 4));
      if (e != 44) break;
    }
    if (e) return __ftl_wasi_err(e);
    __ftl_wasi_dircache.fd = fd, __ftl_wasi_dircache.used = used, __ftl_wasi_dircache.at = 0;
    __ftl_wasi_dircache.cookie = __ftl_wasi_cookie[fd];
  }
  unsigned long at = __ftl_wasi_dircache.at, used = __ftl_wasi_dircache.used, put = 0;
  while (at + sizeof(struct __wasi_dirent) <= used) {
    struct __wasi_dirent d;
    memcpy(&d, __ftl_wasi_dirbuf + at, sizeof d);
    if (at + sizeof d + d.namlen > used) break;
    unsigned long reclen = (19 + d.namlen + 1 + 7) & ~7UL;
    if (put + reclen > size) {
      if (!put) return -22;
      break;
    }
    char* r = out + put;
    memcpy(r, &d.ino, 8);
    memcpy(r + 8, &d.next, 8);
    unsigned short rl = (unsigned short)reclen;
    memcpy(r + 16, &rl, 2);
    r[18] = (char)(d.type < 8 ? dtypes[d.type] : 0);
    memcpy(r + 19, __ftl_wasi_dirbuf + at + sizeof d, d.namlen);
    memset(r + 19 + d.namlen, 0, reclen - 19 - d.namlen);
    put += reclen;
    at += sizeof d + d.namlen;
    __ftl_wasi_cookie[fd] = d.next;
  }
  __ftl_wasi_dircache.at = (uint32_t)at, __ftl_wasi_dircache.cookie = __ftl_wasi_cookie[fd];
  if (!put && used == sizeof __ftl_wasi_dirbuf) {
    __ftl_wasi_dircache.fd = -1;
    return __ftl_wasi_getdents(fd, out, size);
  }
  return (long)put;
}
static long __ftl_wasi_fcntl(int fd, int cmd, long arg) {
  struct __wasi_fdstat st;
  if (__ftl_wasi_filetype(fd, &st) < 0) return -9;
  switch (cmd) {
  case 1: return fd < __FTL_WASI_FDS ? __ftl_wasi_cloexec[fd] : 0;
  case 2:
    if (fd < __FTL_WASI_FDS) __ftl_wasi_cloexec[fd] = (unsigned char)(arg & 1);
    return 0;
  case 3: {
    int acc = fd < __FTL_WASI_FDS && __ftl_wasi_fdmode[fd] ? __ftl_wasi_fdmode[fd] - 1
            : (st.rights & 2) && (st.rights & 64) ? 2 : st.rights & 64 ? 1 : 0;
    return acc | (st.flags & 1 ? 02000 : 0) | (st.flags & 4 ? 04000 : 0);
  }
  case 4: {
    uint32_t e = __wasi_fd_fdstat_set_flags((uint32_t)fd, (st.flags & ~5u) | (arg & 02000 ? 1 : 0) | (arg & 04000 ? 4 : 0));
    return e ? __ftl_wasi_err(e) : 0;
  }
  }
  return -22;
}

static long __ftl_wasi_clock_id(long id) {
  static const signed char base[12] = {0, 1, 2, 3, 1, 0, 1, 1, 0, 1, -1, 0};
  return id >= 0 && id < 12 ? base[id] : -1;
}
static long __ftl_wasi_clock(long id, long* ts) {
  uint64_t t = 0;
  long c = __ftl_wasi_clock_id(id);
  if (c < 0) return -22;
  uint32_t e = __wasi_clock_time_get((uint32_t)c, 1, __ftl_wasi_lo(&t, 8));
  if (e && c >= 2) e = __wasi_clock_time_get(1, 1, __ftl_wasi_lo(&t, 8));
  if (e) return __ftl_wasi_err(e);
  ts[0] = (long)(t / 1000000000), ts[1] = (long)(t % 1000000000);
  return 0;
}
static long __ftl_wasi_clock_res(long id, long* ts) {
  uint64_t t = 0;
  long c = __ftl_wasi_clock_id(id);
  if (c < 0) return -22;
  uint32_t e = __wasi_clock_res_get((uint32_t)c, __ftl_wasi_lo(&t, 8));
  if (e) return __ftl_wasi_err(e);
  if (ts) ts[0] = (long)(t / 1000000000), ts[1] = (long)(t % 1000000000);
  return 0;
}
static long __ftl_wasi_sleep(int64_t ns) {
  struct __wasi_subscription s;
  struct __wasi_event ev;
  uint32_t n = 0;
  uint64_t now = 0, end;
  if (ns <= 0) return 0;
  if (__wasi_clock_time_get(1, 1, __ftl_wasi_lo(&now, 8))) now = 0;
  end = now + (uint64_t)ns;
  memset(&s, 0, sizeof s);
  s.clock_id = 1;
  for (uint64_t left = (uint64_t)ns; left;) {
    s.timeout = left;
    uint32_t e = __wasi_poll_oneoff(__ftl_wasi_lo(&s, sizeof s), __ftl_wasi_lo(&ev, sizeof ev), 1, __ftl_wasi_lo(&n, 4));
    if (e) return __ftl_wasi_err(e);
    if (!now || __wasi_clock_time_get(1, 1, __ftl_wasi_lo(&now, 8))) break;
    left = now < end ? end - now : 0;
  }
  return 0;
}
static long __ftl_wasi_nanosleep(const long* req, long* rem) {
  if (req[1] < 0 || req[1] > 999999999 || req[0] < 0) return -22;
  if (rem) rem[0] = rem[1] = 0;
  return __ftl_wasi_sleep(req[0] > 9000000000LL ? (int64_t)9000000000LL * 1000000000 : (int64_t)req[0] * 1000000000 + req[1]);
}
static long __ftl_wasi_random(void* p, unsigned long n) {
  if (n && (uintptr_t)p < 65536) return -14;
  for (unsigned long got = 0; got < n;) {
    uint32_t k = n - got < __FTL_WASI_BOUNCE ? (uint32_t)(n - got) : __FTL_WASI_BOUNCE;
    uint32_t e = __wasi_random_get(__ftl_wasi_lo(__ftl_wasi_bounce, k), k);
    if (e) return got ? (long)got : __ftl_wasi_err(e);
    memcpy((char*)p + got, __ftl_wasi_bounce, k);
    got += k;
  }
  return (long)n;
}

unsigned long __ftl_wasm_memory_size(void);
long __ftl_wasm_memory_grow(unsigned long pages);
char* __ftl_wasm_heap_base(void);
#define __FTL_WASI_RUNS 1024
static struct { unsigned long at, len; } __ftl_wasi_runs[__FTL_WASI_RUNS];
static int __ftl_wasi_nruns;
static unsigned long __ftl_wasi_top(void);
static void __ftl_wasi_free_run(unsigned long at, unsigned long len) {
  unsigned long end = at + len < __ftl_wasi_top() ? at + len : __ftl_wasi_top();
  unsigned long base = ((uintptr_t)__ftl_wasm_heap_base() + 4095) & ~4095UL;
  if (at < base) at = base;
  int k = 0;
  while (k < __ftl_wasi_nruns && __ftl_wasi_runs[k].at < at) k++;
  if (k > 0 && __ftl_wasi_runs[k - 1].at + __ftl_wasi_runs[k - 1].len > at)
    at = __ftl_wasi_runs[k - 1].at + __ftl_wasi_runs[k - 1].len;
  if (k < __ftl_wasi_nruns && __ftl_wasi_runs[k].at < end) {
    unsigned long hi = __ftl_wasi_runs[k].at + __ftl_wasi_runs[k].len;
    if (end > hi) __ftl_wasi_free_run(hi, end - hi);
    end = __ftl_wasi_runs[k].at;
  }
  if (at >= end) return;
  len = end - at;
  if (k > 0 && __ftl_wasi_runs[k - 1].at + __ftl_wasi_runs[k - 1].len == at) {
    __ftl_wasi_runs[k - 1].len += len;
    if (k < __ftl_wasi_nruns && at + len == __ftl_wasi_runs[k].at) {
      __ftl_wasi_runs[k - 1].len += __ftl_wasi_runs[k].len;
      memmove(&__ftl_wasi_runs[k], &__ftl_wasi_runs[k + 1], (__ftl_wasi_nruns - k - 1) * sizeof __ftl_wasi_runs[0]);
      __ftl_wasi_nruns--;
    }
    return;
  }
  if (k < __ftl_wasi_nruns && at + len == __ftl_wasi_runs[k].at) {
    __ftl_wasi_runs[k].at = at, __ftl_wasi_runs[k].len += len;
    return;
  }
  if (__ftl_wasi_nruns == __FTL_WASI_RUNS) return;
  memmove(&__ftl_wasi_runs[k + 1], &__ftl_wasi_runs[k], (__ftl_wasi_nruns - k) * sizeof __ftl_wasi_runs[0]);
  __ftl_wasi_runs[k].at = at, __ftl_wasi_runs[k].len = len;
  __ftl_wasi_nruns++;
}
static unsigned long __ftl_wasi_top(void) { return (unsigned long)__ftl_wasm_memory_size() * 65536; }
static unsigned long __ftl_wasi_limits[16][2];
#if __SIZEOF_POINTER__ == 4
#define __FTL_WASI_MEMORY_MAX 0xffff0000UL
#else
#define __FTL_WASI_MEMORY_MAX (1UL << 36)
#endif
static unsigned long __ftl_wasi_grow_pages(unsigned long pages) {
  unsigned long limit = __ftl_wasi_limits[9][0] ? __ftl_wasi_limits[9][0] - 1 : __FTL_WASI_MEMORY_MAX;
  if (__ftl_wasi_top() + pages * 65536 > limit) return 0;
  unsigned long old = (unsigned long)__ftl_wasm_memory_grow(pages);
  return old >= 0xffffffffUL ? 0 : old * 65536;
}
static unsigned long __ftl_wasi_grow(unsigned long n) {
  unsigned long pages = (n + 65535) / 65536, more = __ftl_wasi_top() / 8 / 65536;
  unsigned long at = more > pages ? __ftl_wasi_grow_pages(more) : 0;
  if (at) pages = more;
  else if (!(at = __ftl_wasi_grow_pages(pages))) return 0;
  __ftl_wasi_free_run(at + n, pages * 65536 - n);
  return at;
}
static unsigned long __ftl_wasi_clean;
static void __ftl_wasi_fresh(unsigned long at, unsigned long n) {
  if (at < __ftl_wasi_clean) memset((void*)at, 0, n < __ftl_wasi_clean - at ? n : __ftl_wasi_clean - at);
  if (at + n > __ftl_wasi_clean) __ftl_wasi_clean = at + n;
}
static void __ftl_wasi_memory_init(void) {
  unsigned long base = ((uintptr_t)__ftl_wasm_heap_base() + 4095) & ~4095UL, top = __ftl_wasi_top();
  __ftl_wasi_clean = base;
  if (base < top) __ftl_wasi_free_run(base, top - base);
}
static long __ftl_wasi_mmap(unsigned long n, int flags, int fd) {
  if (!(flags & 0x20) || fd != -1) return -19;
  if (flags & 0x10) return -22;
  if (!n) return -22;
  if (n > (1UL << 47)) return -12;
  n = (n + 4095) & ~4095UL;
  for (int k = 0; k < __ftl_wasi_nruns; k++)
    if (__ftl_wasi_runs[k].len >= n) {
      unsigned long at = __ftl_wasi_runs[k].at;
      __ftl_wasi_runs[k].at += n, __ftl_wasi_runs[k].len -= n;
      if (!__ftl_wasi_runs[k].len) {
        memmove(&__ftl_wasi_runs[k], &__ftl_wasi_runs[k + 1], (__ftl_wasi_nruns - k - 1) * sizeof __ftl_wasi_runs[0]);
        __ftl_wasi_nruns--;
      }
      __ftl_wasi_fresh(at, n);
      return (long)at;
    }
  int last = __ftl_wasi_nruns - 1;
  if (last >= 0 && __ftl_wasi_runs[last].at + __ftl_wasi_runs[last].len == __ftl_wasi_top()) {
    unsigned long at = __ftl_wasi_runs[last].at, have = __ftl_wasi_runs[last].len;
    __ftl_wasi_nruns--;
    if (!__ftl_wasi_grow(n - have)) {
      __ftl_wasi_free_run(at, have);
      return -12;
    }
    __ftl_wasi_fresh(at, n);
    return (long)at;
  }
  unsigned long at = __ftl_wasi_grow(n);
  if (at) __ftl_wasi_fresh(at, n);
  return at ? (long)at : -12;
}
static long __ftl_wasi_munmap(unsigned long at, unsigned long n) {
  if (at & 4095 || !n) return -22;
  __ftl_wasi_free_run(at, (n + 4095) & ~4095UL);
  return 0;
}
static long __ftl_wasi_mremap(unsigned long at, unsigned long old, unsigned long n, int flags) {
  if (at & 4095 || !n) return -22;
  old = (old + 4095) & ~4095UL, n = (n + 4095) & ~4095UL;
  if (n <= old) {
    __ftl_wasi_free_run(at + n, old - n);
    return (long)at;
  }
  for (int k = 0; k < __ftl_wasi_nruns; k++)
    if (__ftl_wasi_runs[k].at == at + old && __ftl_wasi_runs[k].len >= n - old) {
      __ftl_wasi_runs[k].at += n - old, __ftl_wasi_runs[k].len -= n - old;
      if (!__ftl_wasi_runs[k].len) {
        memmove(&__ftl_wasi_runs[k], &__ftl_wasi_runs[k + 1], (__ftl_wasi_nruns - k - 1) * sizeof __ftl_wasi_runs[0]);
        __ftl_wasi_nruns--;
      }
      __ftl_wasi_fresh(at + old, n - old);
      return (long)at;
    }
  if (at + old == __ftl_wasi_top() && __ftl_wasi_grow(n - old)) {
    __ftl_wasi_fresh(at + old, n - old);
    return (long)at;
  }
  if (!(flags & 1)) return -12;
  long to = __ftl_wasi_mmap(n, 0x22, -1);
  if (to < 0) return to;
  memcpy((void*)to, (void*)at, old);
  __ftl_wasi_free_run(at, old);
  return to;
}
static long __ftl_wasi_madvise(unsigned long at, unsigned long n, int advice) {
  if (at & 4095) return -22;
  if (advice == 4) memset((void*)at, 0, (n + 4095) & ~4095UL);
  return 0;
}

__attribute__((noreturn)) static void __ftl_wasi_exit(int code) { __wasi_proc_exit((uint32_t)code & 255); }
static int __ftl_wasi_pid = 1;
static unsigned char __ftl_wasi_sigstate[65];
__attribute__((noinline, noreturn)) static void __ftl_wasi_signal_death(void) { __builtin_trap(); }
static long __ftl_wasi_raise(int sig) {
  if (sig < 0 || sig > 64) return -22;
  if (!sig || __ftl_wasi_sigstate[sig] == 1) return 0;
  if (__ftl_wasi_sigstate[sig] == 2) {
    int flags = __ftl_sig_flags[sig];
    if (flags & 0x80000000) __ftl_wasi_sigstate[sig] = 0;
    siginfo_t si;
    memset(&si, 0, sizeof si);
    si.si_signo = sig, si.si_code = -6, si.si_pid = __ftl_wasi_pid;
    __ftl_sig_dispatch(sig, &si, 0);
    return 0;
  }
  if (sig == 17 || sig == 18 || sig == 23 || sig == 28) return 0;
  __ftl_wasi_signal_death();
}
static long __ftl_wasi_getrlimit(int r, unsigned long* l) {
  if (r < 0 || r >= 16) return -22;
  unsigned long v = ~0UL;
  if (r == 9) v = __FTL_WASI_MEMORY_MAX;
  if (r == 3) v = 8UL << 20;
  if (r == 7) v = __FTL_WASI_FDS;
  l[0] = __ftl_wasi_limits[r][0] ? __ftl_wasi_limits[r][0] - 1 : v;
  l[1] = __ftl_wasi_limits[r][1] ? __ftl_wasi_limits[r][1] - 1 : v;
  return 0;
}
int setrlimit(int r, const struct rlimit* l) {
  unsigned long cur[2];
  if (__ftl_wasi_getrlimit(r, cur) < 0 || l->rlim_cur > l->rlim_max) return (int)__ftl_sysret(-22);
  if (l->rlim_max > cur[1]) return (int)__ftl_sysret(-1);
  __ftl_wasi_limits[r][0] = l->rlim_cur + 1, __ftl_wasi_limits[r][1] = l->rlim_max + 1;
  return 0;
}

long __ftl_futex_wait(volatile void* a, int v);
long __ftl_futex_wait_ns(volatile void* a, int v, long ns);
long __ftl_syscall(long nr, long a, long b, long c, long d, long e, long f) {
  switch (nr) {
  case __FTL_NR_read: return __ftl_wasi_rw((int)a, (void*)b, (unsigned long)c, -1, 0);
  case __FTL_NR_write: return __ftl_wasi_rw((int)a, (void*)b, (unsigned long)c, -1, 1);
  case __FTL_NR_pread64: return d < 0 ? -22 : __ftl_wasi_rw((int)a, (void*)b, (unsigned long)c, d, 0);
  case __FTL_NR_pwrite64: return d < 0 ? -22 : __ftl_wasi_rw((int)a, (void*)b, (unsigned long)c, d, 1);
  case __FTL_NR_close: return __ftl_wasi_close((int)a);
  case __FTL_NR_fstat: return __ftl_wasi_fstat((int)a, (struct stat*)b);
  case __FTL_NR_lseek: return __ftl_wasi_lseek((int)a, b, (int)c);
  case __FTL_NR_openat: return __ftl_wasi_openat((int)a, (const char*)b, (int)c);
  case __FTL_NR_unlinkat: return __ftl_wasi_unlinkat((int)a, (const char*)b, (int)c);
  case __FTL_NR_renameat2: return __ftl_wasi_renameat((int)a, (const char*)b, (int)c, (const char*)d, (int)e);
  case __FTL_NR_getdents64: return __ftl_wasi_getdents((int)a, (char*)b, (unsigned long)c);
  case __FTL_NR_fcntl: return __ftl_wasi_fcntl((int)a, (int)b, c);
  case __FTL_NR_ftruncate: return __ftl_wasi_ftruncate((int)a, b);
  case __FTL_NR_truncate: return __ftl_wasi_truncate((const char*)a, b);
  case __FTL_NR_dup3: {
    uint32_t r = __wasi_fd_renumber((uint32_t)a, (uint32_t)b);
    if (__ftl_wasi_dircache.fd == a || __ftl_wasi_dircache.fd == b) __ftl_wasi_dircache.fd = -1;
    if (!r && b >= 0 && b < __FTL_WASI_FDS && a >= 0 && a < __FTL_WASI_FDS) {
      __ftl_wasi_fdmode[b] = __ftl_wasi_fdmode[a], __ftl_wasi_cloexec[b] = (c & 0x80000) != 0;
      free(__ftl_wasi_dirpath[b]), __ftl_wasi_dirpath[b] = __ftl_wasi_dirpath[a], __ftl_wasi_dirpath[a] = 0;
      __ftl_wasi_dev[b] = __ftl_wasi_dev[a], __ftl_wasi_cookie[b] = __ftl_wasi_cookie[a];
      __ftl_wasi_fdmode[a] = __ftl_wasi_dev[a] = __ftl_wasi_cloexec[a] = 0, __ftl_wasi_cookie[a] = 0;
    }
    return r ? __ftl_wasi_err(r) : b;
  }
  case __FTL_NR_ioctl: {
    struct __wasi_fdstat st;
    int t = __ftl_wasi_filetype((int)a, &st);
    if (t < 0) return -9;
    return b == 0x5401 && t == 2 && !(st.rights & (4 | 32)) ? 0 : -25;
  }
  case __FTL_NR_mmap: return __ftl_wasi_mmap((unsigned long)b, (int)d, (int)e);
  case __FTL_NR_munmap: return __ftl_wasi_munmap((unsigned long)a, (unsigned long)b);
  case __FTL_NR_mremap: return __ftl_wasi_mremap((unsigned long)a, (unsigned long)b, (unsigned long)c, (int)d);
  case __FTL_NR_madvise: return __ftl_wasi_madvise((unsigned long)a, (unsigned long)b, (int)c);
  case __FTL_NR_clock_gettime: return __ftl_wasi_clock(a, (long*)b);
  case __FTL_NR_getrandom: return __ftl_wasi_random((void*)a, (unsigned long)b);
  case __FTL_NR_getrlimit: return __ftl_wasi_getrlimit((int)a, (unsigned long*)b);
  case __FTL_NR_sched_yield: return __wasi_sched_yield() ? -38 : 0;
  case __FTL_NR_sched_getaffinity: {
    if ((unsigned long)b < 8) return -22;
    memset((void*)c, 0, (unsigned long)b);
    *(unsigned char*)c = 1;
    return 8;
  }
  case __FTL_NR_memfd_create: return __ftl_wasi_memfd();
  case __FTL_NR_getpid: return __ftl_wasi_pid;
  case 186: return __ftl_wasi_pid;
  case 202:
    if ((b & 127) == 1) return 0;
    if ((b & 127) != 0) return -38;
    return d ? __ftl_futex_wait_ns((volatile void*)a, (int)c, ((long*)d)[0] * 1000000000 + ((long*)d)[1])
             : __ftl_futex_wait((volatile void*)a, (int)c);
  case 309:
    if (a) *(unsigned*)a = 0;
    if (b) *(unsigned*)b = 0;
    return 0;
  case 203:
    return (unsigned long)b >= 1 && (*(unsigned char*)c & 1) ? 0 : -22;
  case 99: {
    long ts[2];
    unsigned long* w = (unsigned long*)a;
    memset(w, 0, 112);
    __ftl_wasi_clock(1, ts);
    w[0] = (unsigned long)ts[0];
    w[4] = __FTL_WASI_MEMORY_MAX, w[5] = __FTL_WASI_MEMORY_MAX - __ftl_wasi_top();
    *(unsigned short*)((char*)a + 80) = 1;
    *(unsigned*)((char*)a + 104) = 1;
    return 0;
  }
  case 63: {
#if __SIZEOF_POINTER__ == 4
    static const char* const f[6] = {"WASI", "localhost", "preview1", "wasm32-wasi", "wasm32", "(none)"};
#else
    static const char* const f[6] = {"WASI", "localhost", "preview1", "wasm64-wasi", "wasm64", "(none)"};
#endif
    memset((void*)a, 0, 6 * 65);
    for (int k = 0; k < 6; k++) memcpy((char*)a + 65 * k, f[k], strlen(f[k]));
    return 0;
  }
  case __FTL_NR_kill: return a == 0 || a == __ftl_wasi_pid ? __ftl_wasi_raise((int)b) : -3;
  case __FTL_NR_rt_sigaction:
    if (b && a >= 1 && a <= 64) __ftl_wasi_sigstate[a] = ((unsigned long*)b)[0] == 0 ? 0 : ((unsigned long*)b)[0] == 1 ? 1 : 2;
    return 0;
  case __FTL_NR_rt_sigprocmask: return 0;
  case __FTL_NR_exit:
  case __FTL_NR_exit_group: __ftl_wasi_exit((int)a);
  }
  return -38;
}

int __ftl_argc;
char** __ftl_argv;
void __ftl_wasi_init(void) {
  static int started;
  if (started++) __builtin_trap();
  uint32_t argc = 0, argn = 0, envc = 0, envn = 0;
  __ftl_wasi_memory_init();
  __ftl_wasi_preopens();
  if (__wasi_args_sizes_get(__ftl_wasi_lo(&argc, 4), __ftl_wasi_lo(&argn, 4)) ||
      __wasi_environ_sizes_get(__ftl_wasi_lo(&envc, 4), __ftl_wasi_lo(&envn, 4)))
    argc = argn = envc = envn = 0;
  unsigned long words = 1 + argc + 1 + envc + 1 + 22, size = words * sizeof(unsigned long) + 16 + (argc + 1 + envc + 1) * 4UL + argn + envn;
  long m = __ftl_wasi_mmap(size, 0x22, -1);
  if (m < 0) __ftl_wasi_exit(134);
  unsigned long* v = (unsigned long*)m;
  uint32_t* argp = (uint32_t*)((char*)(v + words) + 16);
  uint32_t* envp = argp + argc + 1;
  char* argb = (char*)(envp + envc + 1);
  char* envb = argb + argn;
  if (argc && __wasi_args_get(__ftl_wasi_lo(argp, argc * 4UL), __ftl_wasi_lo(argb, argn))) argc = 0;
  if (envc && __wasi_environ_get(__ftl_wasi_lo(envp, envc * 4UL), __ftl_wasi_lo(envb, envn))) envc = 0;
  v[0] = argc;
  for (uint32_t k = 0; k < argc; k++) v[1 + k] = argp[k];
  v[1 + argc] = 0;
  for (uint32_t k = 0; k < envc; k++) v[2 + argc + k] = envp[k];
  v[2 + argc + envc] = 0;
  unsigned char* rnd = (unsigned char*)(v + words);
  __ftl_wasi_random(rnd, 16);
  unsigned pid_bits = 0;
  __ftl_wasi_random(&pid_bits, sizeof pid_bits);
  __ftl_wasi_pid = 2 + (int)(pid_bits % 4194302);
  unsigned long aux[] = {6, 4096, 17, 100, 11, 1000, 12, 1000, 13, 1000, 14, 1000, 16, 0, 23, 0, 25, (unsigned long)rnd, 31, v[1]};
  memcpy(v + 3 + argc + envc, aux, sizeof aux);
  __ftl_argc = (int)argc;
#if __SIZEOF_POINTER__ == 4
  __ftl_argv = (char**)argp;
  environ = (char**)envp;
#else
  __ftl_argv = (char**)(v + 1);
  environ = (char**)(v + 2 + argc);
#endif
  __ftl_envp = v + 2 + argc;
  for (uint32_t k = 0; k < envc; k++) {
    const char* e = (const char*)(unsigned long)envp[k];
    char norm[__FTL_PATH_MAX];
    long n = strncmp(e, "PWD=/", 5) ? -1 : __ftl_wasi_absolute("/", e + 4, norm);
    for (int p = 0; n > 1 && p < __ftl_wasi_npre; p++) {
      int len = __ftl_wasi_pre[p].len;
      if (len > 1 && !strncmp(norm, __ftl_wasi_pre[p].name, len) && (norm[len] == '/' || !norm[len])) {
        memcpy(__ftl_wasi_cwd, norm, n + 1);
        break;
      }
    }
  }
}

long __ftl_clock_gettime(long id, long* ts) { return __ftl_wasi_clock(id, ts); }
int clock_getres(int id, struct timespec* ts) { return (int)__ftl_sysret(__ftl_wasi_clock_res(id, (long*)ts)); }
long clock(void) {
  long ts[2];
  __ftl_wasi_clock(2, ts);
  return ts[0] * 1000000 + ts[1] / 1000;
}
int timespec_getres(struct timespec* ts, int base) {
  if (base != 1) return 0;
  if (ts) __ftl_wasi_clock_res(0, (long*)ts);
  return base;
}
int gettimeofday(struct timeval* tv, void* tz) {
  long ts[2];
  if (tz) memset(tz, 0, 8);
  if (!tv) return 0;
  __ftl_wasi_clock(0, ts);
  tv->tv_sec = ts[0];
  tv->tv_usec = ts[1] / 1000;
  return 0;
}
int nanosleep(const long* req, long* rem) { return (int)__ftl_sysret(__ftl_wasi_nanosleep(req, rem)); }
int clock_nanosleep(int id, int flags, const long* req, long* rem) {
  if (__ftl_wasi_clock_id(id) < 0 || id == 3) return 22;
  long ts[2], r[2] = {req[0], req[1]};
  if (flags & 1) {
    __ftl_wasi_clock(id, ts);
    r[0] -= ts[0], r[1] -= ts[1];
    if (r[1] < 0) r[1] += 1000000000, r[0]--;
    if (r[0] < 0) return 0;
  }
  return (int)-__ftl_wasi_nanosleep(r, flags & 1 ? 0 : rem);
}
int thrd_sleep(const void* d, void* rem) {
  long r = __ftl_wasi_nanosleep((const long*)d, (long*)rem);
  return r == 0 ? 0 : r == -4 ? -1 : -2;
}
unsigned int sleep(unsigned int s) {
  __ftl_wasi_sleep((int64_t)s * 1000000000);
  return 0;
}
int usleep(unsigned int us) { return (int)__ftl_sysret(__ftl_wasi_sleep((long)us * 1000)); }
void __ftl_sleep_ns(long ns) { __ftl_wasi_sleep(ns); }
int sched_yield(void) { return __wasi_sched_yield() ? -1 : 0; }
long getrandom(void* p, unsigned long n, unsigned flags) { return __ftl_sysret(__ftl_wasi_random(p, n)); }
int getentropy(void* p, unsigned long n) {
  if (n > 256) { errno = 5; return -1; }
  return __ftl_sysret(__ftl_wasi_random(p, n)) == (long)n ? 0 : -1;
}
void _Exit(int code) { __ftl_wasi_exit(code); }
void _exit(int code) { __ftl_wasi_exit(code); }
int getpid(void) { return __ftl_wasi_pid; }
int getppid(void) { return 0; }
int gettid(void) { return __ftl_wasi_pid; }
int getuid(void) { return __FTL_WASI_UID; }
int geteuid(void) { return __FTL_WASI_UID; }
int getgid(void) { return __FTL_WASI_UID; }
int getegid(void) { return __FTL_WASI_UID; }
int getresuid(unsigned* r, unsigned* e, unsigned* s) { return *r = *e = *s = __FTL_WASI_UID, 0; }
int getresgid(unsigned* r, unsigned* e, unsigned* s) { return *r = *e = *s = __FTL_WASI_UID, 0; }
int raise(int sig) { return (int)__ftl_sysret(__ftl_wasi_raise(sig)); }
long __ftl_sig_tramp(long which) { return 0; }
__attribute__((noinline, cold)) long __ftl_fnptr_raw(long id) { __builtin_trap(); }
long __ftl_sig_set(int sig, __sighandler_t h, int flags, unsigned long mask, unsigned long* old_kernel, int* old_flags,
                   unsigned long* old_mask) {
  if (sig < 1 || sig > 64 || sig == 9 || sig == 19 || sig == 32 || sig == 33) return -22;
  int prev = __ftl_sig_flags[sig];
  unsigned long old = __ftl_wasi_sigstate[sig];
  __ftl_wasi_sigstate[sig] = h == SIG_DFL ? 0 : h == SIG_IGN ? 1 : 2;
  if (h != SIG_DFL && h != SIG_IGN) __ftl_sig_handlers[sig] = h;
  __ftl_sig_flags[sig] = flags;
  if (old_kernel) *old_kernel = old;
  if (old_flags) *old_flags = prev;
  if (old_mask) *old_mask = 0;
  return 0;
}
int sigaction(int sig, const struct sigaction* act, struct sigaction* old) {
  if (sig < 1 || sig > 64 || sig == 32 || sig == 33 || (act && (sig == 9 || sig == 19))) {
    errno = 22;
    return -1;
  }
  __sighandler_t prev_h = __ftl_sig_handlers[sig];
  void (*prev_a)(int, siginfo_t*, void*) = (void (*)(int, siginfo_t*, void*))__ftl_sig_infos[sig];
  int prev_flags = __ftl_sig_flags[sig];
  unsigned long state = __ftl_wasi_sigstate[sig];
  if (act) {
    __sighandler_t h = act->sa_handler;
    if ((act->sa_flags & 4) && h != SIG_DFL && h != SIG_IGN) {
      __ftl_sig_infos[sig] = (void*)act->sa_sigaction, __ftl_sig_actions[sig] = __ftl_sig_info;
      h = (__sighandler_t)1L;
    }
    __ftl_sig_set(sig, h, act->sa_flags, 0, &state, 0, 0);
    if (act->sa_flags & 4) __ftl_sig_handlers[sig] = act->sa_handler;
  }
  if (old) {
    memset(old, 0, sizeof *old);
    if (state > 1 && (prev_flags & 4)) old->sa_sigaction = prev_a;
    else old->sa_handler = __ftl_sig_seen(sig, state, prev_h);
    old->sa_flags = prev_flags;
  }
  return 0;
}
int sigprocmask(int how, const sigset_t* set, sigset_t* old) {
  if (old) memset(old, 0, sizeof *old);
  return 0;
}
int pthread_sigmask(int how, const sigset_t* set, sigset_t* old) { return sigprocmask(how, set, old); }
int sigpending(sigset_t* set) {
  memset(set, 0, sizeof *set);
  return 0;
}
int gethostname(char* name, unsigned long len) {
  if (len < 10) { errno = 36; return -1; }
  memcpy(name, "localhost", 10);
  return 0;
}
int pthread_kill(pthread_t t, int sig) {
  if (t) return 3;
  long r = __ftl_wasi_raise(sig);
  return r < 0 ? (int)-r : 0;
}
int memfd_create(const char* name, unsigned flags) { return (int)__ftl_sysret(__ftl_wasi_memfd()); }
int sched_getcpu(void) { return 0; }
int sched_setaffinity(int pid, unsigned long size, const cpu_set_t* set) {
  return (int)__ftl_sysret(__ftl_syscall(203, pid, (long)size, (long)set, 0, 0, 0));
}
static long __ftl_wasi_sched_pid(int pid) { return pid < 0 ? -22 : pid && pid != __ftl_wasi_pid ? -3 : 0; }
int sched_getscheduler(int pid) { return (int)__ftl_sysret(__ftl_wasi_sched_pid(pid)); }
int sched_setscheduler(int pid, int policy, const void* p) {
  long r = __ftl_wasi_sched_pid(pid);
  return (int)__ftl_sysret(r ? r : policy ? -1 : 0);
}
int sched_getparam(int pid, struct sched_param* p) {
  long r = __ftl_wasi_sched_pid(pid);
  if (!r) p->sched_priority = 0;
  return (int)__ftl_sysret(r);
}
int sched_setparam(int pid, const struct sched_param* p) {
  long r = __ftl_wasi_sched_pid(pid);
  return (int)__ftl_sysret(r ? r : p->sched_priority ? -22 : 0);
}
int sched_get_priority_max(int policy) { return policy == 1 || policy == 2 ? 99 : 0; }
int sched_get_priority_min(int policy) { return policy == 1 || policy == 2 ? 1 : 0; }
int sched_rr_get_interval(int pid, struct timespec* t) {
  t->tv_sec = 0, t->tv_nsec = 100000000;
  return 0;
}
int getpriority(int which, unsigned who) { return 0; }
int setpriority(int which, unsigned who, int prio) { return prio < 0 ? (int)__ftl_sysret(-13) : 0; }
int getloadavg(double* loads, int n) {
  if (n < 0) return -1;
  if (n > 3) n = 3;
  for (int k = 0; k < n; k++) loads[k] = 0;
  return n;
}
static char __ftl_wasi_comm[16] = "main";
int prctl(int option, ...) {
  va_list ap;
  va_start(ap, option);
  char* s = va_arg(ap, char*);
  va_end(ap);
  if (option == 3) return 1;
  if (option == 4) return 0;
  if (option == 31 || option == 32) return 0;
  if (option == 15) strncpy(__ftl_wasi_comm, s, 15);
  else if (option == 16) memcpy(s, __ftl_wasi_comm, 16);
  else return (int)__ftl_sysret(-22);
  return 0;
}
int statfs(const char* path, struct statfs* buf) { return (int)__ftl_sysret(-38); }
int fstatfs(int fd, struct statfs* buf) { return (int)__ftl_sysret(-38); }
int getrlimit(int r, struct rlimit* l) { return (int)__ftl_sysret(__ftl_wasi_getrlimit(r, (unsigned long*)l)); }
int prlimit(int pid, int r, const struct rlimit* limit, struct rlimit* old) {
  struct rlimit was;
  if (pid != 0 && pid != __ftl_wasi_pid) return (int)__ftl_sysret(-3);
  if (getrlimit(r, &was) || (limit && setrlimit(r, limit))) return -1;
  if (old) *old = was;
  return 0;
}
void* mmap(void* a, unsigned long n, int prot, int flags, int fd, long off) {
  if (fd >= 0 && !(flags & 0x20) && (flags & 3) == 2) {
    if (off < 0 || (off & 4095)) return (void*)__ftl_sysret(-22);
    long at = __ftl_wasi_mmap(n, flags | 0x20, -1);
    for (unsigned long done = 0; at >= 0 && done < n;) {
      long got = __ftl_wasi_rw(fd, (char*)at + done, n - done, off + (long)done, 0);
      if (got < 0) __ftl_wasi_munmap((unsigned long)at, n), at = got;
      if (got <= 0) break;
      done += (unsigned long)got;
    }
    return (void*)__ftl_sysret(at);
  }
  return (void*)__ftl_sysret(__ftl_wasi_mmap(n, flags, fd));
}
int munmap(void* a, unsigned long n) { return (int)__ftl_sysret(__ftl_wasi_munmap((unsigned long)a, n)); }
static unsigned long __ftl_wasi_brk_at;
static unsigned long __ftl_wasi_brk;
static unsigned long __ftl_wasi_brk_end;
void* sbrk(long inc) {
  if (!__ftl_wasi_brk_end) __ftl_wasi_brk_at = __ftl_wasi_brk = __ftl_wasi_brk_end = __ftl_wasi_top();
  unsigned long at = __ftl_wasi_brk;
  if (inc < 0 ? (unsigned long)-inc > at - __ftl_wasi_brk_at : at + (unsigned long)inc > __ftl_wasi_brk_end) {
    unsigned long more = inc < 0 ? 0 : (at + (unsigned long)inc - __ftl_wasi_brk_end + 65535) / 65536;
    if (more && __ftl_wasi_brk_end != __ftl_wasi_top()) {
      at = __ftl_wasi_brk_at = __ftl_wasi_brk = __ftl_wasi_brk_end = __ftl_wasi_top();
      more = ((unsigned long)inc + 65535) / 65536;
    }
    if (!more || !__ftl_wasi_grow_pages(more)) return errno = 12, (void*)-1;
    __ftl_wasi_brk_end += more * 65536;
  }
  __ftl_wasi_brk = at + (unsigned long)inc;
  return (void*)at;
}
int msync(void* a, unsigned long n, int flags) { return (unsigned long)a & 4095 ? (int)__ftl_sysret(-22) : 0; }
void* mremap(void* a, unsigned long n, unsigned long m, int flags, ...) {
  return (void*)__ftl_sysret(__ftl_wasi_mremap((unsigned long)a, n, m, flags));
}
int madvise(void* a, unsigned long n, int advice) { return (int)__ftl_sysret(__ftl_wasi_madvise((unsigned long)a, n, advice)); }
int posix_madvise(void* a, unsigned long n, int advice) { return 0; }
long __ftl_phys_pages(int avail) { return (long)((__FTL_WASI_MEMORY_MAX - (avail ? __ftl_wasi_top() : 0)) / 4096); }

int open(const char* path, int flags, ...) { return (int)__ftl_sysret(__ftl_wasi_openat(-100, path, flags)); }
int openat(int dir, const char* path, int flags, ...) { return (int)__ftl_sysret(__ftl_wasi_openat(dir, path, flags)); }
int creat(const char* path, unsigned mode) { return open(path, 01101, mode); }
long read(int fd, void* p, unsigned long n) { return __ftl_sysret(__ftl_wasi_rw(fd, p, n, -1, 0)); }
long write(int fd, const void* p, unsigned long n) {
  if (fd == 1 || fd == 2) __ftl_before_stderr();
  return __ftl_sysret(__ftl_wasi_rw(fd, (void*)p, n, -1, 1));
}
static long __ftl_wasi_rwv(int fd, const struct iovec* v, int n, long off, int write) {
  long total = 0;
  if (n < 0 || n > 1024) return -22;
  for (int k = 0; k < n; k++) {
    long r = v[k].iov_len ? __ftl_wasi_rw(fd, v[k].iov_base, v[k].iov_len, off < 0 ? -1 : off + total, write) : 0;
    if (r < 0) return total ? total : r;
    total += r;
    if ((unsigned long)r < v[k].iov_len) break;
  }
  return total;
}
long readv(int fd, const struct iovec* v, int n) { return __ftl_sysret(__ftl_wasi_rwv(fd, v, n, -1, 0)); }
long writev(int fd, const struct iovec* v, int n) {
  if (fd == 1 || fd == 2) __ftl_before_stderr();
  return __ftl_sysret(__ftl_wasi_rwv(fd, v, n, -1, 1));
}
long preadv(int fd, const struct iovec* v, int n, long off) { return __ftl_sysret(off < 0 ? -22 : __ftl_wasi_rwv(fd, v, n, off, 0)); }
long pwritev(int fd, const struct iovec* v, int n, long off) { return __ftl_sysret(off < 0 ? -22 : __ftl_wasi_rwv(fd, v, n, off, 1)); }
int posix_fallocate(int fd, long off, long len) {
  if (off < 0 || len <= 0) return 22;
  uint32_t e = __wasi_fd_allocate((uint32_t)fd, (uint64_t)off, (uint64_t)len);
  return e ? (int)-__ftl_wasi_err(e) : 0;
}
long pread(int fd, void* p, unsigned long n, long off) { return __ftl_sysret(__ftl_syscall(__FTL_NR_pread64, fd, (long)p, (long)n, off, 0, 0)); }
long pwrite(int fd, const void* p, unsigned long n, long off) {
  return __ftl_sysret(__ftl_syscall(__FTL_NR_pwrite64, fd, (long)p, (long)n, off, 0, 0));
}
int close(int fd) { return (int)__ftl_sysret(__ftl_wasi_close(fd)); }
long lseek(int fd, long off, int whence) { return __ftl_sysret(__ftl_wasi_lseek(fd, off, whence)); }
int fstat(int fd, struct stat* st) { return (int)__ftl_sysret(__ftl_wasi_fstat(fd, st)); }
int stat(const char* path, struct stat* st) { return (int)__ftl_sysret(__ftl_wasi_fstatat(-100, path, st, 0)); }
int lstat(const char* path, struct stat* st) { return (int)__ftl_sysret(__ftl_wasi_fstatat(-100, path, st, 0x100)); }
int fstatat(int dir, const char* path, struct stat* st, int flags) { return (int)__ftl_sysret(__ftl_wasi_fstatat(dir, path, st, flags)); }
int access(const char* path, int mode) {
  struct stat st;
  return (int)__ftl_sysret(__ftl_wasi_fstatat(-100, path, &st, 0));
}
int faccessat(int dir, const char* path, int mode, int flags) {
  struct stat st;
  return (int)__ftl_sysret(__ftl_wasi_fstatat(dir, path, &st, flags & 0x100));
}
int unlink(const char* path) { return (int)__ftl_sysret(__ftl_wasi_unlinkat(-100, path, 0)); }
int unlinkat(int dir, const char* path, int flags) { return (int)__ftl_sysret(__ftl_wasi_unlinkat(dir, path, flags)); }
int rmdir(const char* path) { return (int)__ftl_sysret(__ftl_wasi_unlinkat(-100, path, 0x200)); }
int mkdir(const char* path, unsigned mode) { return (int)__ftl_sysret(__ftl_wasi_mkdirat(-100, path)); }
int mkdirat(int dir, const char* path, unsigned mode) { return (int)__ftl_sysret(__ftl_wasi_mkdirat(dir, path)); }
int rename(const char* a, const char* b) { return (int)__ftl_sysret(__ftl_wasi_renameat(-100, a, -100, b, 0)); }
int renameat(int d1, const char* a, int d2, const char* b) { return (int)__ftl_sysret(__ftl_wasi_renameat(d1, a, d2, b, 0)); }
int link(const char* from, const char* to) { return (int)__ftl_sysret(__ftl_wasi_linkat(-100, from, -100, to, 0)); }
int linkat(int d1, const char* from, int d2, const char* to, int flags) {
  return (int)__ftl_sysret(__ftl_wasi_linkat(d1, from, d2, to, flags));
}
int symlink(const char* target, const char* path) { return (int)__ftl_sysret(__ftl_wasi_symlinkat(target, -100, path)); }
int symlinkat(const char* target, int dir, const char* path) { return (int)__ftl_sysret(__ftl_wasi_symlinkat(target, dir, path)); }
long readlink(const char* path, char* buf, unsigned long n) { return __ftl_sysret(__ftl_wasi_readlinkat(-100, path, buf, n)); }
long readlinkat(int dir, const char* path, char* buf, unsigned long n) { return __ftl_sysret(__ftl_wasi_readlinkat(dir, path, buf, n)); }
int ftruncate(int fd, long n) { return (int)__ftl_sysret(__ftl_wasi_ftruncate(fd, n)); }
int truncate(const char* path, long n) { return (int)__ftl_sysret(__ftl_wasi_truncate(path, n)); }
int fsync(int fd) {
  uint32_t e = __wasi_fd_sync((uint32_t)fd);
  return (int)__ftl_sysret(e ? __ftl_wasi_err(e) : 0);
}
int fdatasync(int fd) {
  uint32_t e = __wasi_fd_datasync((uint32_t)fd);
  return (int)__ftl_sysret(e ? __ftl_wasi_err(e) : 0);
}
int sync_file_range(int fd, long off, long n, unsigned flags) { return fdatasync(fd); }
int posix_fadvise(int fd, long off, long len, int advice) {
  if (off < 0 || len < 0 || advice < 0 || advice > 5) return 22;
  uint32_t e = __wasi_fd_advise((uint32_t)fd, (uint64_t)off, (uint64_t)len, (uint32_t)advice);
  return e ? (int)-__ftl_wasi_err(e) : 0;
}
long readahead(int fd, long off, unsigned long n) {
  struct __wasi_fdstat st;
  int t = __ftl_wasi_filetype(fd, &st);
  return __ftl_sysret(t < 0 ? -9 : t != 4 ? -22 : -posix_fadvise(fd, off, (long)n, 3));
}
int fallocate(int fd, int mode, long off, long len) {
  if (mode == 1) return (int)readahead(fd, off, (unsigned long)len);
  int e = mode ? 95 : posix_fallocate(fd, off, len);
  return e ? (errno = e, -1) : 0;
}
int fcntl(int fd, int cmd, ...) {
  va_list ap;
  va_start(ap, cmd);
  long arg = va_arg(ap, long);
  va_end(ap);
  return (int)__ftl_sysret(__ftl_wasi_fcntl(fd, cmd, arg));
}
int ioctl(int fd, unsigned long req, ...) { return (int)__ftl_sysret(__ftl_syscall(__FTL_NR_ioctl, fd, (long)req, 0, 0, 0, 0)); }
char* getcwd(char* buf, unsigned long n) {
  unsigned long len = strlen(__ftl_wasi_cwd) + 1;
  if (buf && !n) { errno = 22; return 0; }
  if (n && n < len) { errno = 34; return 0; }
  if (!buf && !(buf = (char*)malloc(n > len ? n : len))) { errno = 12; return 0; }
  memcpy(buf, __ftl_wasi_cwd, len);
  return buf;
}
int chdir(const char* path) {
  if (!*path) return (int)__ftl_sysret(-2);
  char abs[__FTL_PATH_MAX];
  struct stat st;
  long n = __ftl_wasi_absolute(__ftl_wasi_cwd, path, abs);
  if (n < 0) return (int)__ftl_sysret(n);
  long r = __ftl_wasi_fstatat(-100, abs, &st, 0);
  if (r < 0) return (int)__ftl_sysret(r);
  if ((st.st_mode & 0170000) != 0040000) return (int)__ftl_sysret(-20);
  memcpy(__ftl_wasi_cwd, abs, n + 1);
  return 0;
}
int fchdir(int fd) {
  struct __wasi_fdstat st;
  struct __wasi_filestat was, now;
  uint32_t dfd;
  int t = fd >= 0 && fd < __FTL_WASI_FDS && __ftl_wasi_dev[fd] ? 2 : __ftl_wasi_filetype(fd, &st);
  const char* name = t == 3 ? __ftl_wasi_dir_name(fd) : 0;
  if (!name) return (int)__ftl_sysret(t < 0 ? -9 : t != 3 ? -20 : -95);
  long n = __ftl_wasi_path(-100, name, __ftl_wasi_path1, &dfd);
  if (n < 0) return (int)__ftl_sysret(n);
  if (__wasi_fd_filestat_get((uint32_t)fd, __ftl_wasi_lo(&was, sizeof was))
      || __wasi_path_filestat_get(dfd, 1, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n, __ftl_wasi_lo(&now, sizeof now))
      || was.dev != now.dev || was.ino != now.ino)
    return (int)__ftl_sysret(-2);
  return chdir(name);
}
static long __ftl_wasi_in_memory(const void* a, unsigned long n) {
  unsigned long at = (unsigned long)(uintptr_t)a;
  return at + n < at || at + n > __ftl_wasi_top() ? -12 : 0;
}
int mprotect(void* a, unsigned long n, int prot) {
  long r = (uintptr_t)a & 4095 ? -22 : __ftl_wasi_in_memory(a, n);
  return (int)__ftl_sysret(r ? r : prot != 3 ? -95 : 0);
}
int mlock(const void* a, unsigned long n) { return (int)__ftl_sysret(__ftl_wasi_in_memory(a, n)); }
int munlock(const void* a, unsigned long n) { return (int)__ftl_sysret(__ftl_wasi_in_memory(a, n)); }
static long __ftl_wasi_chown(long found, unsigned uid, unsigned gid) {
  if (found < 0) return __ftl_sysret(found);
  return __ftl_sysret((uid == ~0u || uid == __FTL_WASI_UID) && (gid == ~0u || gid == __FTL_WASI_UID) ? 0 : -1);
}
int fchownat(int dir, const char* path, unsigned uid, unsigned gid, int flags) {
  struct stat st;
  if (flags & ~0x1100) return (int)__ftl_sysret(-22);
  return (int)__ftl_wasi_chown(__ftl_wasi_fstatat(dir, path, &st, flags), uid, gid);
}
int chown(const char* path, unsigned uid, unsigned gid) { return fchownat(-100, path, uid, gid, 0); }
int lchown(const char* path, unsigned uid, unsigned gid) { return fchownat(-100, path, uid, gid, 0x100); }
int fchown(int fd, unsigned uid, unsigned gid) {
  struct stat st;
  return (int)__ftl_wasi_chown(__ftl_wasi_fstat(fd, &st), uid, gid);
}
static long __ftl_wasi_resolve(const char* path, char* abs) {
  char link[__FTL_PATH_MAX], next[__FTL_PATH_MAX];
  long n = __ftl_wasi_absolute(__ftl_wasi_cwd, path, abs);
  for (int hops = 0, again = 1; n > 0 && again;) {
    long at = 1, r;
    again = 0;
    while (at < n) {
      long end = at;
      while (end < n && abs[end] != '/') end++;
      char save = abs[end];
      abs[end] = 0;
      r = __ftl_wasi_readlinkat(-100, abs, link, sizeof link - 1);
      abs[end] = save;
      if (r >= 0) {
        if (++hops > 40) return -40;
        link[r] = 0;
        long base = end - 1;
        while (base > 0 && abs[base] != '/') base--;
        if (link[0] == '/') next[0] = 0;
        else memcpy(next, abs, base), next[base] = 0;
        if (strlen(next) + 1 + r + (n - end) >= __FTL_PATH_MAX) return -36;
        strcat(next, "/"), strcat(next, link), strcat(next, abs + end);
        n = __ftl_wasi_absolute("/", next, abs);
        again = 1;
        break;
      }
      if (r != -22) return r;
      at = end + 1;
    }
  }
  return n;
}
char* realpath(const char* path, char* out) {
  char abs[__FTL_PATH_MAX];
  struct stat st;
  if (!*path) { errno = 2; return 0; }
  long n = __ftl_wasi_resolve(path, abs);
  if (n < 0 || (n = __ftl_wasi_fstatat(-100, abs, &st, 0)) < 0) { errno = (int)-n; return 0; }
  if (path[strlen(path) - 1] == '/' && (st.st_mode & 0170000) != 0040000) { errno = 20; return 0; }
  n = (long)strlen(abs);
  if (n >= 4096) { errno = 36; return 0; }
  if (!out && !(out = (char*)malloc(n + 1))) return 0;
  memcpy(out, abs, n + 1);
  return out;
}
DIR* fdopendir(int fd) {
  struct stat st;
  if (fstat(fd, &st) < 0) return 0;
  if ((st.st_mode & 0170000) != 0040000) { errno = 20; return 0; }
  DIR* d = (DIR*)malloc(sizeof(DIR));
  if (!d) { errno = 12; return 0; }
  d->fd = fd;
  d->pos = d->len = 0;
  return d;
}
DIR* opendir(const char* path) {
  int fd = open(path, __FTL_O_DIRECTORY);
  if (fd < 0) return 0;
  DIR* d = fdopendir(fd);
  if (!d) __ftl_wasi_close(fd);
  return d;
}
int dirfd(DIR* d) { return d->fd; }
struct dirent* readdir(DIR* d) {
  if (d->pos >= d->len) {
    long n = __ftl_wasi_getdents(d->fd, d->buf, sizeof d->buf);
    if (n <= 0) { if (n < 0) errno = (int)-n; return 0; }
    d->len = n;
    d->pos = 0;
  }
  char* rec = d->buf + d->pos;
  unsigned short reclen;
  memcpy(&reclen, rec + 16, 2);
  d->pos += reclen;
  memcpy(&d->entry, rec, reclen < sizeof d->entry ? reclen : sizeof d->entry);
  d->entry.d_name[255] = 0;
  return &d->entry;
}

int chmod(const char* path, unsigned mode) {
  struct stat st;
  return (int)__ftl_sysret(__ftl_wasi_fstatat(-100, path, &st, 0));
}
int fchmod(int fd, unsigned mode) {
  struct stat st;
  return (int)__ftl_sysret(__ftl_wasi_fstat(fd, &st));
}
int fchmodat(int dir, const char* path, unsigned mode, int flags) {
  struct stat st;
  long r = flags & ~0x100 ? -22 : __ftl_wasi_fstatat(dir, path, &st, flags);
  return (int)__ftl_sysret(r ? r : (flags & 0x100) && (st.st_mode & 0170000) == 0120000 ? -95 : 0);
}
static unsigned __ftl_wasi_umask = 022;
unsigned umask(unsigned mask) {
  unsigned old = __ftl_wasi_umask;
  __ftl_wasi_umask = mask & 0777;
  return old;
}
static uint32_t __ftl_wasi_times(const struct timespec* ts, uint64_t* a, uint64_t* m) {
  *a = *m = 0;
  if (!ts) return 2 | 8;
  uint32_t fl = 0;
  for (int k = 0; k < 2; k++) {
    long ns = ts[k].tv_nsec;
    if (ns == (1L << 30) - 2) continue;
    if (ns != (1L << 30) - 1 && (unsigned long)ns >= 1000000000) return ~0u;
    if (ns == (1L << 30) - 1) fl |= k ? 8 : 2;
    else {
      fl |= k ? 4 : 1;
      *(k ? m : a) = (uint64_t)ts[k].tv_sec * 1000000000 + (uint64_t)ns;
    }
  }
  return fl;
}
int utimensat(int dir, const char* path, const struct timespec* times, int flags) {
  uint32_t dfd;
  uint64_t a, m;
  long n = __ftl_wasi_path(dir, path, __ftl_wasi_path1, &dfd);
  if (n < 0) return (int)__ftl_sysret(n);
  uint32_t fl = __ftl_wasi_times(times, &a, &m);
  uint32_t e = fl == ~0u ? 28 : __wasi_path_filestat_set_times(dfd, flags & 0x100 ? 0 : 1, __ftl_wasi_lo(__ftl_wasi_path1, n), (uint32_t)n, a, m, fl);
  return (int)__ftl_sysret(e ? __ftl_wasi_err(e) : 0);
}
int futimens(int fd, const struct timespec* times) {
  uint64_t a, m;
  uint32_t fl = __ftl_wasi_times(times, &a, &m);
  uint32_t e = fl == ~0u ? 28 : __wasi_fd_filestat_set_times((uint32_t)fd, a, m, fl);
  return (int)__ftl_sysret(e ? __ftl_wasi_err(e) : 0);
}
struct tms { clock_t tms_utime, tms_stime, tms_cutime, tms_cstime; };
clock_t times(struct tms* t) {
  long cpu[2], mono[2];
  __ftl_wasi_clock(2, cpu);
  __ftl_wasi_clock(1, mono);
  if (t) t->tms_utime = cpu[0] * 100 + cpu[1] / 10000000, t->tms_stime = t->tms_cutime = t->tms_cstime = 0;
  return mono[0] * 100 + mono[1] / 10000000;
}
int getrusage(int who, struct rusage* ru) {
  long cpu[2];
  memset(ru, 0, sizeof *ru);
  if (who == 0) {
    __ftl_wasi_clock(2, cpu);
    ru->ru_utime.tv_sec = cpu[0], ru->ru_utime.tv_usec = cpu[1] / 1000;
    ru->ru_maxrss = (long)(__ftl_wasi_top() >> 10);
  }
  return 0;
}
long syscall(long n, ...) {
  va_list ap;
  va_start(ap, n);
  long a = va_arg(ap, long), b = va_arg(ap, long), c = va_arg(ap, long);
  long d = va_arg(ap, long), e = va_arg(ap, long), f = va_arg(ap, long);
  va_end(ap);
  return __ftl_sysret(__ftl_syscall(n, a, b, c, d, e, f));
}
int sched_getaffinity(int pid, unsigned long size, cpu_set_t* set) {
  return (int)__ftl_sysret(__ftl_syscall(__FTL_NR_sched_getaffinity, pid, (long)size, (long)set, 0, 0, 0));
}
int pthread_getaffinity_np(pthread_t t, unsigned long size, cpu_set_t* set) {
  return sched_getaffinity(0, size, set) ? errno : 0;
}
int pthread_setaffinity_np(pthread_t t, unsigned long size, const cpu_set_t* set) {
  return sched_setaffinity(0, size, set) ? errno : 0;
}

__attribute__((noreturn)) void __ftl_wasm_longjmp(long* env, int v);
static volatile int __ftl_wasi_setjmp_zero;
__attribute__((noinline)) int setjmp(long* env) { return __ftl_wasi_setjmp_zero; }
__attribute__((noinline)) int sigsetjmp(long* env, int savemask) { return __ftl_wasi_setjmp_zero; }
__attribute__((noreturn, noinline)) void longjmp(long* env, int v) { __ftl_wasm_longjmp(env, v ? v : 1); }
__attribute__((noreturn)) void siglongjmp(long* env, int v) { longjmp(env, v); }
struct __ftl_thread* __ftl_thread_create(void* (*fn)(void*), void* arg, long stack, unsigned long* out) {
  errno = 11;
  return 0;
}
void* __ftl_thread_join(struct __ftl_thread* t) { return 0; }
int __ftl_live_threads = 1;
__thread void (*__ftl_exit_notes_run)(void);
void __ftl_thread_exit(void* r) {
  if (__ftl_exit_notes_run) __ftl_exit_notes_run();
  exit(0);
}
int __ftl_gettid(void) { return __ftl_wasi_pid; }
long __ftl_futex_wait(volatile void* a, int v) {
  if (*(volatile int*)a != v) return -11;
  __ftl_err_puts("ftlc runtime: deadlock: the program waits for another thread, and WebAssembly has only one\n");
  __builtin_trap();
}
long __ftl_futex_wait_ns(volatile void* a, int v, long ns) {
  if (*(volatile int*)a != v) return -11;
  __ftl_wasi_sleep(ns);
  return -110;
}
void __ftl_futex_wake(volatile void* a, int n) {}
