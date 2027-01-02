// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

static long __ftl_mac_errno(int e) { return (unsigned)e < 108 ? __ftl_mac_errnos[e] : 5; }
long __ftl_mac_ret(long r) { return r != -1 ? r : -__ftl_mac_errno(*__darwin___error()); }
static unsigned __ftl_mac_bits(const struct __ftl_mac_bit* t, unsigned v, int out) {
  unsigned r = 0;
  for (; t->linux_; t++)
    if (((out ? t->darwin : t->linux_) & v) == (out ? t->darwin : t->linux_)) r |= out ? t->linux_ : t->darwin;
  return r;
}
static int __ftl_mac_map(const short (*t)[2], int v, int out) {
  for (; t[0][0] >= 0; t++)
    if (t[0][out] == v) return t[0][!out];
  return -1;
}
static int __ftl_mac_sig(long s) { return s >= 0 && s < 32 ? __ftl_mac_sigs[s] : 255; }
static int __ftl_mac_sig_out(int s) {
  for (int i = 1; i < 32; i++)
    if (__ftl_mac_sigs[i] == s) return i;
  return 0;
}
static unsigned __ftl_mac_mask(unsigned long m) {
  unsigned r = 0;
  for (int i = 1; i < 32; i++)
    if (m >> (i - 1) & 1) r |= 1u << (__ftl_mac_sigs[i] - 1);
  return r;
}
static unsigned long __ftl_mac_mask_out(unsigned m) {
  unsigned long r = 0;
  for (int i = 1; i < 32; i++)
    if (m >> (__ftl_mac_sigs[i] - 1) & 1) r |= 1UL << (i - 1);
  return r;
}
static int __ftl_mac_dir(long d) { return (int)d == -100 ? -2 : (int)d; }
#define __FTL_MAC_PATH 1200
static const char* __ftl_mac_path(long path, char* buf) {
  const char* p = (const char*)path;
  if (!p || p[0] != '/') return p;
  if (!strcmp(p, "/proc/self/exe")) {
    unsigned n = __FTL_MAC_PATH;
    return __darwin__NSGetExecutablePath(buf, &n) ? p : buf;
  }
  if (strncmp(p, "/dev/shm/", 9) || strchr(p + 9, '/') || strlen(p) > 1000) return p;
  memcpy(buf, "/tmp/ftlc-shm.", 14);
  memcpy(buf + 14, p + 9, strlen(p) - 8);
  return buf;
}

long __FTL_NR_openat(long d, long path, long flags, long mode, long, long) {
  char buf[__FTL_MAC_PATH];
  const char* p = __ftl_mac_path(path, buf);
  if ((flags & 020040000) == 020040000) {
    unsigned long n = strlen(p), r;
    if (n > 1000) return -36;
    if (p != buf) memcpy(buf, p, n);
    memcpy(buf + n, "/.ftl-tmp-", 10);
    __darwin_arc4random_buf(&r, 8);
    for (int k = 0; k < 16; k++) buf[n + 10 + k] = "0123456789abcdef"[r >> (4 * k) & 15];
    buf[n + 26] = 0;
    int fd = __darwin_openat(__ftl_mac_dir(d), buf, (int)__ftl_mac_bits(__ftl_mac_oflags, (unsigned)flags & ~020040000u, 0) | 0xA00,
                             0, 0, 0, 0, 0, mode);
    if (fd >= 0) __darwin_unlinkat(__ftl_mac_dir(d), buf, 0);
    return __ftl_mac_ret(fd);
  }
  return __ftl_mac_ret(__darwin_openat(__ftl_mac_dir(d), p, (int)__ftl_mac_bits(__ftl_mac_oflags, (unsigned)flags, 0), 0, 0, 0, 0, 0, mode));
}
long __FTL_NR_memfd_create(long, long flags, long, long, long, long) {
  return __FTL_NR_openat(-100, (long)"/tmp", 020040002 | (flags & 1 ? 02000000 : 0), 0600, 0, 0);
}
long __FTL_NR_close_range(long fd, long last, long, long, long, long) {
  unsigned long l[2];
  if (__darwin_getrlimit(8, l) || l[0] > 65536) l[0] = 65536;
  for (long i = fd; i <= last && i < (long)l[0]; i++) __darwin_close((int)i);
  return 0;
}
static unsigned long __ftl_mac_len(long n) { return (unsigned long)n > 0x7ffff000UL ? 0x7ffff000UL : (unsigned long)n; }
long __FTL_NR_read(long fd, long p, long n, long, long, long) { return __ftl_mac_ret(__darwin_read((int)fd, (void*)p, __ftl_mac_len(n))); }
long __FTL_NR_write(long fd, long p, long n, long, long, long) { return __ftl_mac_ret(__darwin_write((int)fd, (void*)p, __ftl_mac_len(n))); }
long __FTL_NR_pread64(long fd, long p, long n, long off, long, long) { return __ftl_mac_ret(__darwin_pread((int)fd, (void*)p, __ftl_mac_len(n), off)); }
long __FTL_NR_pwrite64(long fd, long p, long n, long off, long, long) { return __ftl_mac_ret(__darwin_pwrite((int)fd, (void*)p, __ftl_mac_len(n), off)); }
long __FTL_NR_lseek(long fd, long off, long whence, long, long, long) {
  return __ftl_mac_ret(__darwin_lseek((int)fd, off, whence == 3 || whence == 4 ? 7 - (int)whence : (int)whence));
}
long __FTL_NR_fdatasync(long fd, long, long, long, long, long) { return __ftl_mac_ret(__darwin_fsync((int)fd)); }
long __FTL_NR_sync(long, long, long, long, long, long) { return __darwin_sync(), 0; }
long __FTL_NR_fadvise64(long, long, long, long, long, long) { return 0; }
long __FTL_NR_readahead(long, long, long, long, long, long) { return 0; }
long __FTL_NR_fallocate(long fd, long mode, long off, long len, long, long) {
  long end = off + len, size = __darwin_lseek((int)fd, 0, 1);
  if (mode) return -95;
  if (off < 0 || len <= 0) return -22;
  if (size < 0) return __ftl_mac_ret(-1);
  if (!(__darwin_fcntl((int)fd, 3, 0, 0, 0, 0, 0, 0, 0) & 3)) return -9;
  long at = size;
  size = __darwin_lseek((int)fd, 0, 2);
  __darwin_lseek((int)fd, at, 0);
  return size < end ? __ftl_mac_ret(__darwin_ftruncate((int)fd, end)) : 0;
}
static long __ftl_mac_stat_out(int r, const struct __ftl_mac_stat* m, struct stat* st) {
  if (r) return __ftl_mac_ret(-1);
  memset(st, 0, sizeof *st);
  st->st_dev = (unsigned)m->dev, st->st_ino = m->ino, st->st_mode = m->mode, st->st_nlink = m->nlink;
  st->st_uid = m->uid, st->st_gid = m->gid, st->st_rdev = (unsigned)m->rdev, st->st_size = m->size;
  st->st_blksize = m->blksize, st->st_blocks = m->blocks;
  memcpy(&st->st_atim, m->atim, 16), memcpy(&st->st_mtim, m->mtim, 16), memcpy(&st->st_ctim, m->ctim, 16), memcpy(&st->st_birthtimespec, m->birth, 16);
  return 0;
}
static int __ftl_mac_at(long flags) {
  return (flags & 0x100 ? 0x20 : 0) | (flags & 0x400 ? 0x40 : 0);
}
long __FTL_NR_fstat(long fd, long st, long, long, long, long) {
  struct __ftl_mac_stat m;
  return __ftl_mac_stat_out(__darwin_fstat((int)fd, &m), &m, (struct stat*)st);
}
long __FTL_NR_newfstatat(long d, long path, long st, long flags, long, long) {
  struct __ftl_mac_stat m;
  char buf[__FTL_MAC_PATH];
  if ((flags & 0x1000) && !*(const char*)path) return __FTL_NR_fstat(d, st, 0, 0, 0, 0);
  return __ftl_mac_stat_out(__darwin_fstatat(__ftl_mac_dir(d), __ftl_mac_path(path, buf), &m, __ftl_mac_at(flags)), &m, (struct stat*)st);
}
long __FTL_NR_faccessat2(long d, long p, long mode, long flags, long, long) {
  char buf[__FTL_MAC_PATH];
  return __ftl_mac_ret(__darwin_faccessat(__ftl_mac_dir(d), __ftl_mac_path(p, buf), (int)mode, __ftl_mac_at(flags) | (flags & 0x200 ? 0x10 : 0)));
}
long __FTL_NR_faccessat(long d, long p, long mode, long, long, long) { return __FTL_NR_faccessat2(d, p, mode, 0, 0, 0); }
long __FTL_NR_unlinkat(long d, long path, long flags, long, long, long) {
  char buf[__FTL_MAC_PATH];
  const char* p = __ftl_mac_path(path, buf);
  long r = __ftl_mac_ret(__darwin_unlinkat(__ftl_mac_dir(d), p, flags & 0x200 ? 0x80 : 0));
  struct __ftl_mac_stat m;
  return r == -1 && !(flags & 0x200) && !__darwin_fstatat(__ftl_mac_dir(d), p, &m, 0x20) && (m.mode & 0170000) == 0040000 ? -21 : r;
}
long __FTL_NR_mkdirat(long d, long p, long mode, long, long, long) { return __ftl_mac_ret(__darwin_mkdirat(__ftl_mac_dir(d), (const char*)p, (unsigned short)mode)); }
long __FTL_NR_mknodat(long d, long p, long mode, long, long, long) {
  return d == -100 && (mode & 0170000) == 0010000 ? __ftl_mac_ret(__darwin_mkfifo((const char*)p, (unsigned short)(mode & 07777))) : -38;
}
long __FTL_NR_linkat(long d, long p, long e, long q, long flags, long) {
  char a[__FTL_MAC_PATH], b[__FTL_MAC_PATH];
  return __ftl_mac_ret(__darwin_linkat(__ftl_mac_dir(d), __ftl_mac_path(p, a), __ftl_mac_dir(e), __ftl_mac_path(q, b), __ftl_mac_at(flags)));
}
long __FTL_NR_symlinkat(long t, long d, long p, long, long, long) { return __ftl_mac_ret(__darwin_symlinkat((const char*)t, __ftl_mac_dir(d), (const char*)p)); }
long __FTL_NR_readlinkat(long d, long path, long p, long n, long, long) {
  char buf[__FTL_MAC_PATH];
  const char* q = __ftl_mac_path(path, buf);
  if (q != buf) return __ftl_mac_ret(__darwin_readlinkat(__ftl_mac_dir(d), q, (char*)p, (unsigned long)n));
  char real[1024];
  const char* s = __darwin_realpath(q, real);
  if (!s) return __ftl_mac_ret(-1);
  long len = (long)strlen(s);
  memcpy((void*)p, s, (unsigned long)(len = len < n ? len : n));
  return len;
}
long __FTL_NR_renameat2(long d, long p, long e, long q, long flags, long) {
  return __ftl_mac_ret(__darwin_renameatx_np(__ftl_mac_dir(d), (const char*)p, __ftl_mac_dir(e), (const char*)q,
                                             flags & 1 ? 4u : flags & 2 ? 2u : 0u));
}
long __FTL_NR_fchmodat(long d, long p, long mode, long, long, long) { return __ftl_mac_ret(__darwin_fchmodat(__ftl_mac_dir(d), (const char*)p, (unsigned short)mode, 0)); }
long __FTL_NR_fchownat(long d, long p, long u, long g, long flags, long) {
  return __ftl_mac_ret(__darwin_fchownat(__ftl_mac_dir(d), (const char*)p, (unsigned)u, (unsigned)g, __ftl_mac_at(flags)));
}
long __FTL_NR_utimensat(long d, long p, long times, long flags, long, long) {
  struct timespec t[2];
  if (times) {
    memcpy(t, (void*)times, sizeof t);
    for (int i = 0; i < 2; i++)
      if ((unsigned long)t[i].tv_nsec > 999999999) {
        if (t[i].tv_nsec != 0x3fffffff && t[i].tv_nsec != 0x3ffffffe) return -22;
        t[i].tv_nsec = t[i].tv_nsec == 0x3fffffff ? -1 : -2;
      }
  }
  return __ftl_mac_ret(p ? __darwin_utimensat(__ftl_mac_dir(d), (const char*)p, times ? t : 0, __ftl_mac_at(flags))
                         : __darwin_futimens((int)d, times ? t : 0));
}
long __FTL_NR_getdents64(long fd, long p, long n, long, long, long) {
  long base = 0, out = 0;
  char* b = (char*)p;
  long got = __darwin___getdirentries64((int)fd, b, (unsigned long)n, &base);
  if (got < 0) return __ftl_mac_ret(-1);
  for (long at = 0; at < got;) {
    char* e = b + at;
    unsigned short len = *(unsigned short*)(e + 16);
    at += len;
    if (!*(unsigned long*)e) continue;
    __builtin_memmove(b + out, e, len);
    out += len;
  }
  return got && !out ? __FTL_NR_getdents64(fd, p, n, 0, 0, 0) : out;
}
long __FTL_NR_statfs(long path, long out, long fd, long by_fd, long room, long) {
  struct __ftl_mac_statfs m;
  if (by_fd ? __darwin_fstatfs((int)fd, &m) : __darwin_statfs((const char*)path, &m)) return __ftl_mac_ret(-1);
  struct statfs* s = (struct statfs*)out;
  memset(s, 0, room ? (unsigned long)room : sizeof *s);
  s->f_type = m.type, s->f_bsize = m.iosize, s->f_frsize = m.bsize, s->f_blocks = m.blocks, s->f_bfree = m.bfree;
  s->f_bavail = m.bavail, s->f_files = m.files, s->f_ffree = m.ffree, s->f_namelen = 255;
  s->f_fsid.__val[0] = m.fsid[0], s->f_fsid.__val[1] = m.fsid[1];
  s->f_flags = m.flags & 0x1001 | (m.flags & 8 ? 2 : 0) | (m.flags & 4 ? 8 : 0);
  if (room) return 0;
  memcpy(s->f_fstypename, m.fstype, sizeof m.fstype), memcpy(s->f_mntonname, m.on, sizeof m.on);
  memcpy(s->f_mntfromname, m.from, sizeof m.from);
  return 0;
}
long __FTL_NR_fstatfs(long fd, long out, long, long, long, long) { return __FTL_NR_statfs(0, out, fd, 1, 0, 0); }
static long __ftl_mac_fd_flags(long fd, long flags) {
  if (fd >= 0 && (flags & 02000000)) __darwin_fcntl((int)fd, 2, 0, 0, 0, 0, 0, 0, 1);
  if (fd >= 0 && (flags & 04000)) __darwin_fcntl((int)fd, 4, 0, 0, 0, 0, 0, 0, __darwin_fcntl((int)fd, 3, 0, 0, 0, 0, 0, 0, 0) | 4);
  return fd;
}
long __FTL_NR_dup3(long fd, long to, long flags, long, long, long) {
  return fd == to ? -22 : __ftl_mac_fd_flags(__ftl_mac_ret(__darwin_dup2((int)fd, (int)to)), flags);
}
long __FTL_NR_pipe2(long fds, long flags, long, long, long, long) {
  long r = __ftl_mac_ret(__darwin_pipe((int*)fds));
  if (!r) __ftl_mac_fd_flags(((int*)fds)[0], flags), __ftl_mac_fd_flags(((int*)fds)[1], flags);
  return r;
}
long __FTL_NR_fcntl(long fd, long cmd, long arg, long, long, long) {
  struct __ftl_mac_flock l;
  struct flock* f = (struct flock*)arg;
  int c = cmd == 1030 ? 67 : cmd == 8 ? 6 : cmd == 9 ? 5 : (int)cmd;
  if (cmd >= 5 && cmd <= 7) {
    l.start = f->l_start, l.len = f->l_len, l.pid = f->l_pid, l.whence = f->l_whence;
    l.type = f->l_type == 0 ? 1 : f->l_type == 1 ? 3 : 2;
    int r = __darwin_fcntl((int)fd, (int)cmd + 2, 0, 0, 0, 0, 0, 0, (long)&l);
    if (r != -1 && cmd == 5)
      f->l_start = l.start, f->l_len = l.len, f->l_pid = l.pid, f->l_whence = l.whence, f->l_type = l.type == 1 ? 0 : l.type == 3 ? 1 : 2;
    return __ftl_mac_ret(r);
  }
  if (cmd >= 10 && cmd < 40 || cmd > 1000 && cmd != 1030) return -22;
  if (cmd == 4) arg = __ftl_mac_bits(__ftl_mac_oflags, (unsigned)arg, 0);
  long r = __ftl_mac_ret(__darwin_fcntl((int)fd, c, 0, 0, 0, 0, 0, 0, arg));
  return cmd == 3 && r >= 0 ? __ftl_mac_bits(__ftl_mac_oflags, (unsigned)r, 1) : r;
}
long __FTL_NR_getcwd(long p, long n, long, long, long, long) { return __darwin_getcwd((char*)p, (unsigned long)n) ? (long)strlen((char*)p) + 1 : __ftl_mac_ret(-1); }
long __FTL_NR_umask(long m, long, long, long, long, long) { return __darwin_umask((unsigned short)m); }
char* realpath(const char* path, char* out) {
  char buf[1024];
  if (!path) return errno = 22, (char*)0;
  if (!__darwin_realpath(path, buf)) return errno = (int)__ftl_mac_errno(*__darwin___error()), (char*)0;
  unsigned long n = strlen(buf) + 1;
  if (!out && !(out = (char*)malloc(n))) return 0;
  return (char*)memcpy(out, buf, n);
}

long __ftl_mac_tty(long fd) { return __ftl_mac_ret(__darwin_isatty((int)fd) - 1); }
static long __ftl_mac_tcget(int fd, unsigned* k) {
  struct __ftl_mac_termios m;
  if (__darwin_tcgetattr(fd, &m)) return __ftl_mac_ret(-1);
  unsigned char* cc = (unsigned char*)(k + 4) + 1;
  memset(k, 0, 36);
  k[0] = __ftl_mac_bits(__ftl_mac_iflags, (unsigned)m.iflag, 1), k[1] = __ftl_mac_bits(__ftl_mac_outflags, (unsigned)m.oflag, 1);
  k[2] = __ftl_mac_bits(__ftl_mac_cflags, (unsigned)m.cflag, 1), k[3] = __ftl_mac_bits(__ftl_mac_lflags, (unsigned)m.lflag, 1);
  for (int i = 0; i < 19; i++)
    if (__ftl_mac_speeds[i][1] == m.ospeed) k[2] |= __ftl_mac_speeds[i][0];
  for (int i = 0; i < 17; i++)
    if (__ftl_mac_cc[i] >= 0) cc[i] = m.cc[__ftl_mac_cc[i]];
  return 0;
}
static long __ftl_mac_tcset(int fd, int how, const unsigned* k) {
  struct __ftl_mac_termios m;
  if (__darwin_tcgetattr(fd, &m)) return __ftl_mac_ret(-1);
  const unsigned char* cc = (const unsigned char*)(k + 4) + 1;
  m.iflag = __ftl_mac_bits(__ftl_mac_iflags, k[0], 0), m.oflag = __ftl_mac_bits(__ftl_mac_outflags, k[1], 0) | (m.oflag & 4);
  m.cflag = __ftl_mac_bits(__ftl_mac_cflags, k[2], 0), m.lflag = __ftl_mac_bits(__ftl_mac_lflags, k[3], 0);
  for (int i = 0; i < 19; i++)
    if (__ftl_mac_speeds[i][0] == (k[2] & 010017)) m.ispeed = m.ospeed = __ftl_mac_speeds[i][1];
  for (int i = 0; i < 17; i++)
    if (__ftl_mac_cc[i] >= 0) m.cc[__ftl_mac_cc[i]] = cc[i];
  return __ftl_mac_ret(__darwin_tcsetattr(fd, how, &m));
}
long __FTL_NR_ioctl(long fd, long req, long arg, long, long, long) {
  int f = (int)fd;
  unsigned long r;
  switch ((unsigned)req) {
    case 0x5401: return __ftl_mac_tcget(f, (unsigned*)arg);
    case 0x5402: case 0x5403: case 0x5404: return __ftl_mac_tcset(f, (int)req - 0x5402, (const unsigned*)arg);
    case 0x5409: return __ftl_mac_ret(arg ? __darwin_tcdrain(f) : __darwin_tcsendbreak(f, 0));
    case 0x540A: return __ftl_mac_ret(__darwin_tcflow(f, (int)arg + 1));
    case 0x540B: return __ftl_mac_ret(__darwin_tcflush(f, (int)arg + 1));
    case 0x5429: r = (unsigned long)__ftl_mac_ret(__darwin_tcgetsid(f));
      return (long)r < 0 ? (long)r : (*(int*)arg = (int)r, 0);
    case 0x540E: r = 0x20007461; break;  case 0x540F: r = 0x40047477; break;  case 0x5410: r = 0x80047476; break;
    case 0x5412: r = 0x80017472; break;  case 0x5413: r = 0x40087468; break;  case 0x5414: r = 0x80087467; break;
    case 0x541B: r = 0x4004667f; break;  case 0x5421: r = 0x8004667e; break;  case 0x5422: r = 0x20007471; break;
    case 0x8933:
      r = __darwin_if_nametoindex((const char*)arg);
      return r ? (*(int*)(arg + 16) = (int)r, 0) : -19;
    case 0x8910: return __darwin_if_indextoname(*(unsigned*)(arg + 16), (char*)arg) ? 0 : -19;
    case 0x80045430: return *(int*)arg = 0, 0;
    case 0x40045431:
      if (__darwin_ioctl(f, 0x20007454, 0, 0, 0, 0, 0, 0, 0)) return __ftl_mac_ret(-1);
      r = 0x20007452;
      break;
    case 0x40807453: r = (unsigned)req; break;
    default: return -25;
  }
  return __ftl_mac_ret(__darwin_ioctl(f, r, 0, 0, 0, 0, 0, 0, arg));
}
int ttyname_r(int fd, char* buf, unsigned long n) { return (int)__ftl_mac_errno(__darwin_ttyname_r(fd, buf, n)); }

int __ftl_mac_shares;
long __FTL_NR_mmap(long a, long n, long prot, long flags, long fd, long off) {
  if ((flags & 1) && (prot & 2)) __ftl_mac_shares = 1;
  int f = (int)(flags & 0x13) | (flags & 0x20 ? 0x1000 : 0) | (flags & 0x4000 ? 0x40 : 0);
  long r = __darwin_mmap((void*)a, (unsigned long)n, (int)prot, f, (int)fd, off);
  if (r != -1 && (flags & 0x100000) && r != a) return __darwin_munmap((void*)r, (unsigned long)n), -17;
  return __ftl_mac_ret(r);
}
long __FTL_NR_msync(long a, long n, long flags, long, long, long) {
  return __ftl_mac_ret(__darwin_msync((void*)a, (unsigned long)n, (int)(flags & 3) | (flags & 4 ? 0x10 : 0)));
}
long __FTL_NR_madvise(long a, long n, long advice, long, long, long) {
  if (a & 4095) return -22;
  if (advice >= 1 && advice <= 3) return __ftl_mac_ret(__darwin_madvise((void*)a, (unsigned long)n, (int)advice));
  if (advice == 8) return __ftl_mac_ret(__darwin_madvise((void*)a, (unsigned long)n, 5));
  if (advice != 4) return 0;
  long lo = (a + 16383) & -16384L, hi = (a + n) & -16384L;
  if (hi <= lo) return memset((void*)a, 0, (unsigned long)n), 0;
  memset((void*)a, 0, (unsigned long)(lo - a));
  memset((void*)hi, 0, (unsigned long)(a + n - hi));
  long r = __darwin_mmap((void*)lo, (unsigned long)(hi - lo), 3, 0x1012, -1, 0);
  return r == lo ? 0 : (memset((void*)lo, 0, (unsigned long)(hi - lo)), 0);
}
int madvise(void* a, unsigned long n, int advice) {
  return (int)__ftl_sysret(advice == 4 ? __ftl_mac_ret(__darwin_madvise(a, n, 4)) : __FTL_NR_madvise((long)a, (long)n, advice, 0, 0, 0));
}
long __FTL_NR_mremap(long a, long old, long n, long flags, long, long) {
  long have = (old + 16383) & -16384L, want = (n + 16383) & -16384L;
  if (want < have) __darwin_munmap((void*)(a + want), (unsigned long)(have - want));
  if (want <= have) return a;
  if (!(flags & 1)) return -12;
  long tail = __darwin_mmap((void*)(a + have), (unsigned long)(want - have), 3, 0x1002, -1, 0);
  if (tail == a + have) return a;
  if (tail != -1) __darwin_munmap((void*)tail, (unsigned long)(want - have));
  long r = __FTL_NR_mmap(0, want, 3, 0x22, -1, 0);
  if (r < 0) return r;
  memcpy((void*)r, (void*)a, (unsigned long)old);
  __darwin_munmap((void*)a, (unsigned long)have);
  return r;
}

long __FTL_NR_clock_gettime(long id, long ts, long, long, long, long) {
  return id < 0 || id > 7 ? -22 : __ftl_mac_ret(__darwin_clock_gettime(__ftl_mac_clocks[id], (void*)ts));
}
long __ftl_clock_gettime(long id, long* ts) { return __FTL_NR_clock_gettime((int)id, (long)ts, 0, 0, 0, 0); }
long __FTL_NR_clock_getres(long id, long ts, long, long, long, long) {
  long t[2];
  return id < 0 || id > 7 ? -22 : __ftl_mac_ret(__darwin_clock_getres(__ftl_mac_clocks[id], ts ? (void*)ts : t));
}
long __FTL_NR_clock_nanosleep(long id, long flags, long t, long rem, long, long) {
  const long* at = (const long*)t;
  long now[2], d[2];
  if ((unsigned long)at[1] > 999999999 || at[0] < 0) return -22;
  if (!(flags & 1)) return __FTL_NR_nanosleep(t, rem, 0, 0, 0, 0);
  for (;;) {
    long r = __FTL_NR_clock_gettime(id == -6 ? 2 : id, (long)now, 0, 0, 0, 0);
    if (r < 0) return r;
    d[0] = at[0] - now[0], d[1] = at[1] - now[1];
    if (d[1] < 0) d[0]--, d[1] += 1000000000;
    if (d[0] < 0 || (!d[0] && !d[1])) return 0;
    if ((r = __FTL_NR_nanosleep((long)d, 0, 0, 0, 0, 0)) < 0) return r;
  }
}
static void __ftl_mac_timevals(long v, int n) {
  for (int i = 0; i < n; i++) ((struct timeval*)v)[i].tv_usec = (int)((struct timeval*)v)[i].tv_usec;
}
long __FTL_NR_gettimeofday(long tv, long tz, long, long, long, long) {
  long ts[2];
  long r = __FTL_NR_clock_gettime(0, (long)ts, 0, 0, 0, 0);
  if (tv) ((long*)tv)[0] = ts[0], ((long*)tv)[1] = ts[1] / 1000;
  if (tz) ((int*)tz)[0] = ((int*)tz)[1] = 0;
  return r;
}
long __FTL_NR_setitimer(long which, long v, long old, long, long, long) {
  long r = __ftl_mac_ret(__darwin_setitimer((int)which, (void*)v, (void*)old));
  if (!r && old) __ftl_mac_timevals(old, 2);
  return r;
}
long __FTL_NR_getitimer(long which, long v, long, long, long, long) {
  long r = __ftl_mac_ret(__darwin_getitimer((int)which, (void*)v));
  if (!r) __ftl_mac_timevals(v, 2);
  return r;
}
long __FTL_NR_times(long t, long, long, long, long, long) { long b[4]; return __ftl_mac_ret((long)__darwin_times(t ? (void*)t : b)); }

long __FTL_NR_rt_sigprocmask(long how, long set, long old, long, long, long) {
  unsigned s = set ? __ftl_mac_mask(*(unsigned long*)set) : 0, o = 0;
  int e = __darwin_pthread_sigmask((int)how + 1, set ? &s : 0, &o);
  if (e) return -__ftl_mac_errno(e);
  if (old) *(unsigned long*)old = __ftl_mac_mask_out(o);
  return 0;
}
long __FTL_NR_rt_sigsuspend(long set, long, long, long, long, long) {
  unsigned s = __ftl_mac_mask(*(unsigned long*)set);
  return __ftl_mac_ret(__darwin_sigsuspend(&s));
}
long __FTL_NR_rt_sigpending(long set, long, long, long, long, long) {
  unsigned s = 0;
  long r = __ftl_mac_ret(__darwin_sigpending(&s));
  *(unsigned long*)set = __ftl_mac_mask_out(s);
  return r;
}
long __FTL_NR_rt_sigtimedwait(long set, long info, long ts, long, long, long) {
  unsigned s = __ftl_mac_mask(*(unsigned long*)set), pending = 0;
  long tick[2] = {0, 1000000}, end = ts ? __ftl_now_ns() + ((long*)ts)[0] * 1000000000 + ((long*)ts)[1] : 0;
  int sig = 0;
  while (ts && !(__darwin_sigpending(&pending), pending & s)) {
    if (__ftl_now_ns() >= end) return -11;
    __darwin_nanosleep(tick, 0);
  }
  int e = __darwin_sigwait(&s, &sig);
  if (e) return -__ftl_mac_errno(e);
  sig = __ftl_mac_sig_out(sig);
  if (info) memset((void*)info, 0, sizeof(siginfo_t)), *(int*)info = sig;
  return sig;
}
long __FTL_NR_rt_sigaction(long sig, long act, long old, long, long, long) {
  struct __ftl_mac_sigaction a, o;
  if (act) {
    const unsigned long* k = (const unsigned long*)act;
    a.h = k[0], a.mask = __ftl_mac_mask(k[3]), a.flags = (int)__ftl_mac_bits(__ftl_mac_saflags, (unsigned)k[1], 0);
  }
  if (sig > 31 && sig < 65) {
    if (old) memset((void*)old, 0, 32);
    return act ? -22 : 0;
  }
  if (__darwin_sigaction(__ftl_mac_sig(sig), act ? &a : 0, &o)) return __ftl_mac_ret(-1);
  if (old) {
    unsigned long* k = (unsigned long*)old;
    k[0] = o.h, k[1] = __ftl_mac_bits(__ftl_mac_saflags, (unsigned)o.flags, 1), k[2] = 0, k[3] = __ftl_mac_mask_out(o.mask);
  }
  return 0;
}
void __ftl_host_signal(int sig, void* info, void* uc);
void __ftl_host_thread(struct __ftl_thread* t);
__attribute__((noinline)) long __ftl_host_entry(long which) {
  long never = __darwin_getpid();
  if (never == -1) __ftl_host_signal((int)which, (void*)which, (void*)which);
  return never + which;
}
long __ftl_sig_tramp(long which) { return which ? 0 : __ftl_host_entry(0); }
__attribute__((noinline)) void __ftl_host_signal(int sig, void* info, void* uc) {
  const struct __ftl_mac_siginfo* m = (const struct __ftl_mac_siginfo*)info;
  siginfo_t s;
  unsigned long u[592];
  static const unsigned char fpe[9] = {0, 3, 4, 5, 6, 7, 8, 1, 2};
  unsigned long* regs = *(unsigned long**)((char*)uc + 48);
  memset(&s, 0, sizeof s);
  sig = __ftl_mac_sig_out(sig);
  s.si_signo = sig, s.si_errno = (int)__ftl_mac_errno(m->err);
  s.si_code = m->code == 0x10001 ? 0 : m->code == 0x10002 ? -1 : sig == 8 && (unsigned)m->code < 9 ? fpe[m->code] : m->code;
  if (sig == 4 || sig == 5 || sig == 7 || sig == 8 || sig == 11) s.si_addr = m->addr;
  else {
    s.si_pid = m->pid, s.si_uid = m->uid;
    if (sig == 17) s.si_status = m->code == 1 ? m->status : __ftl_mac_sig_out(m->status);
    else s.si_ptr = m->value;
  }
  memset(u, 0, sizeof u);
  u[5] = __ftl_mac_mask_out(*(unsigned*)((char*)uc + 4));
  u[22] = regs[0];
  memcpy(u + 23, regs + 2, 34 * 8);
  __ftl_sig_dispatch(sig, &s, u);
  memcpy(regs + 2, u + 23, 33 * 8);
}
long __FTL_NR_sigaltstack(long ss, long old, long, long, long, long) {
  struct __ftl_mac_stack s, o;
  const stack_t* a = (const stack_t*)ss;
  stack_t* b = (stack_t*)old;
  if (a) s.sp = a->ss_sp, s.size = a->ss_size, s.flags = a->ss_flags & 2 ? 4 : 0;
  if (__darwin_sigaltstack(a ? &s : 0, &o)) return __ftl_mac_ret(-1);
  if (b) b->ss_sp = o.sp, b->ss_size = o.size, b->ss_flags = o.flags & 4 ? 2 : o.flags & 1;
  return 0;
}
__attribute__((noinline)) void __ftl_host_sigmask(long* env) { __FTL_NR_rt_sigprocmask(0, 0, (long)&env[__FTL_SIGJMP_SAVE + 1], 0, 0, 0); }
__attribute__((noinline)) int sigsetjmp(long* env, int savemask) {
  int never = __darwin_getpid();
  if (never == -1) __ftl_host_sigmask(env);
  return never & 0;
}
long __FTL_NR_kill(long pid, long sig, long, long, long, long) { return __ftl_mac_ret(__darwin_kill((int)pid, __ftl_mac_sig(sig))); }

static int __ftl_mac_status(int s) {
  int low = s & 127;
  if (low == 127) return (s & 0xff) | __ftl_mac_sig_out(s >> 8 & 0xff) << 8;
  return low ? (s & ~127) | __ftl_mac_sig_out(low) : s;
}
static void __ftl_mac_rusage(struct rusage* ru) {
  __ftl_mac_timevals((long)ru, 2);
  ru->ru_maxrss /= 1024;
}
long __FTL_NR_wait4(long pid, long st, long o, long ru, long, long) {
  int s = 0;
  long r = __ftl_mac_ret(__darwin_wait4((int)pid, &s, (int)(o & 3) | (o & 8 ? 0x10 : 0), (void*)ru));
  if (r > 0 && st) *(int*)st = s == 0x137f ? 0xffff : __ftl_mac_status(s);
  if (r > 0 && ru) __ftl_mac_rusage((struct rusage*)ru);
  return r;
}
long __FTL_NR_getrusage(long who, long ru, long, long, long, long) {
  long r = __ftl_mac_ret(__darwin_getrusage(who == 1 ? 0 : (int)who, (void*)ru));
  if (!r) __ftl_mac_rusage((struct rusage*)ru);
  return r;
}
long __FTL_NR_clone(long, long, long, long, long, long) { return __ftl_mac_ret(__darwin_fork()); }
long __FTL_NR_execve(long p, long argv, long envp, long, long, long) {
  char buf[__FTL_MAC_PATH];
  return __ftl_mac_ret(__darwin_execve(__ftl_mac_path(p, buf), (char* const*)argv, (char* const*)envp));
}
long __ftl_spawn_clone(long, char*, int*, int*, char*, struct __ftl_spawn_args* a) {
  int fds[2];
  long m = __darwin_mmap(0, sizeof *a, 3, 0x1001, -1, 0);
  if (m == -1) return __ftl_mac_ret(-1);
  long r = __FTL_NR_pipe2((long)fds, 02000000, 0, 0, 0, 0);
  if (r < 0) return __darwin_munmap((void*)m, sizeof *a), r;
  memcpy((void*)m, a, sizeof *a);
  r = __ftl_mac_ret(__darwin_fork());
  if (!r) __ftl_spawn_child((struct __ftl_spawn_args*)m);
  __darwin_close(fds[1]);
  char c;
  while (r > 0 && __darwin_read(fds[0], &c, 1) == -1 && *__darwin___error() == 4) {}
  __darwin_close(fds[0]);
  a->err = ((struct __ftl_spawn_args*)m)->err;
  __darwin_munmap((void*)m, sizeof *a);
  return r;
}
long __FTL_NR_exit_group(long code, long, long, long, long, long) { return __darwin__exit((int)code), 0; }
long __FTL_NR_setresuid(long, long e, long, long, long, long) { return __ftl_mac_ret(__darwin_seteuid((unsigned)e)); }
long __FTL_NR_setresgid(long, long e, long, long, long, long) { return __ftl_mac_ret(__darwin_setegid((unsigned)e)); }
long __FTL_NR_setpriority(long w, long who, long p, long, long, long) { return __ftl_mac_ret(__darwin_setpriority((int)w, (unsigned)who, (int)p)); }
long __FTL_NR_getpriority(long w, long who, long, long, long, long) {
  *__darwin___error() = 0;
  int p = __darwin_getpriority((int)w, (unsigned)who);
  return p == -1 && *__darwin___error() ? __ftl_mac_ret(-1) : 20 - p;
}
long __FTL_NR_getrlimit(long r, long l, long, long, long, long) {
  unsigned long* v = (unsigned long*)l;
  if (r < 0 || r > 9) return -22;
  if (__darwin_getrlimit(__ftl_mac_limits[r], v)) return __ftl_mac_ret(-1);
  for (int i = 0; i < 2; i++)
    if (v[i] == ~0UL >> 1) v[i] = ~0UL;
  return 0;
}
long __FTL_NR_setrlimit(long r, long l, long, long, long, long) {
  const unsigned long* w = (const unsigned long*)l;
  unsigned long v[2] = {w[0] > ~0UL >> 1 ? ~0UL >> 1 : w[0], w[1] > ~0UL >> 1 ? ~0UL >> 1 : w[1]};
  return r < 0 || r > 9 ? -22 : __ftl_mac_ret(__darwin_setrlimit(__ftl_mac_limits[r], v));
}

long __FTL_NR_uname(long u, long, long, long, long, long) {
  char m[1280], *o = (char*)u;
  if (__darwin_uname(m)) return __ftl_mac_ret(-1);
  memset(o, 0, 390);
  for (int f = 0; f < 5; f++)
    for (int i = 0; i < 64 && m[256 * f + i]; i++) o[65 * f + i] = m[256 * f + i];
  return 0;
}
long __FTL_NR_getrandom(long p, long n, long, long, long, long) { return __darwin_arc4random_buf((void*)p, (unsigned long)n), n; }
static int __ftl_mac_policy(long p) { return p == 1 ? 4 : p == 2 ? 2 : p == 0 ? 1 : -1; }
long __FTL_NR_sched_get_priority_max(long p, long, long, long, long, long) { return __ftl_mac_policy(p) < 0 ? -22 : p ? __darwin_sched_get_priority_max(__ftl_mac_policy(p)) : 0; }
long __FTL_NR_sched_get_priority_min(long p, long, long, long, long, long) { return __ftl_mac_policy(p) < 0 ? -22 : p ? __darwin_sched_get_priority_min(__ftl_mac_policy(p)) : 0; }
long __FTL_NR_sched_getaffinity(long, long n, long set, long, long, long) {
  long cpus = __darwin_sysconf(58);
  memset((void*)set, 0, (unsigned long)n);
  for (long i = 0; i < cpus && i < n * 8; i++) ((unsigned char*)set)[i / 8] |= (unsigned char)(1 << i % 8);
  return n;
}
static unsigned long __ftl_mac_sysctl(const char* name) {
  unsigned long v = 0, n = sizeof v;
  return __darwin_sysctlbyname(name, &v, &n, 0, 0) ? 0 : v;
}
long __ftl_phys_pages(int avail) {
  return avail ? (long)__ftl_mac_sysctl("vm.page_free_count") : (long)(__ftl_mac_sysctl("hw.memsize") / 16384);
}
int getloadavg(double loadavg[], int nelem) { return __darwin_getloadavg(loadavg, nelem); }
char* __ftl_host_db_find(int groups, const char* name, unsigned id) {
  struct __ftl_mac_passwd* p;
  struct __ftl_mac_group* g;
  unsigned long n = 128, at;
  char* line;
  if (!groups) {
    p = (struct __ftl_mac_passwd*)(name ? __darwin_getpwnam(name) : __darwin_getpwuid(id));
    if (!p) return 0;
    n += strlen(p->name) + strlen(p->gecos) + strlen(p->dir) + strlen(p->shell);
    if ((line = (char*)malloc(n)))
      snprintf(line, n, "%s:x:%u:%u:%s:%s:%s\n", p->name, p->uid, p->gid, p->gecos, p->dir, p->shell);
    return line;
  }
  g = (struct __ftl_mac_group*)(name ? __darwin_getgrnam(name) : __darwin_getgrgid(id));
  if (!g) return 0;
  n += strlen(g->name);
  for (const char** m = g->mem; *m; m++) n += strlen(*m) + 1;
  if (!(line = (char*)malloc(n))) return 0;
  at = (unsigned long)snprintf(line, n, "%s:x:%u:", g->name, g->gid);
  for (const char** m = g->mem; *m; m++) at += (unsigned long)snprintf(line + at, n - at, "%s%s", m == g->mem ? "" : ",", *m);
  return line;
}

static int __ftl_mac_family(int f) { return f == 10 ? 30 : f <= 2 ? f : -1; }
int __ftl_hosts(const char* name, int family, unsigned char (*out)[16], int* fams, int max) {
  struct __ftl_mac_addrinfo hints = {0, __ftl_mac_family(family), 1, 0, 0, 0, 0, 0}, *list = 0;
  int n = 0;
  if (__darwin_getaddrinfo(name, 0, &hints, &list)) return 0;
  for (struct __ftl_mac_addrinfo* a = list; a && n < max; a = a->next) {
    if (a->family != 2 && a->family != 30) continue;
    fams[n] = a->family == 2 ? 2 : 10;
    memcpy(out[n++], a->addr + (a->family == 2 ? 4 : 8), a->family == 2 ? 4 : 16);
  }
  __darwin_freeaddrinfo(list);
  return n;
}
static unsigned __ftl_mac_addr(long a, long n, unsigned char* b) {
  if (!a) return 0;
  n = n < 0 ? 0 : n > 128 ? 128 : n;
  memcpy(b, (void*)a, (unsigned long)n);
  int f = ((unsigned char*)a)[1];
  if (f == 1 && n > 106) {
    const unsigned char* end = (const unsigned char*)memchr(b + 2, 0, (unsigned long)n - 2);
    if ((end ? end - b : n) > 106) return ~0u;
    n = 106;
  }
  b[0] = (unsigned char)n, b[1] = (unsigned char)__ftl_mac_family(f);
  return (unsigned)n;
}
static void __ftl_mac_addr_out(const unsigned char* b, unsigned got, long a, long n) {
  if (!a || !n) return;
  unsigned room = *(unsigned*)n, k = got < room ? got : room;
  memcpy((void*)a, b, k);
  if (k > 1 && b[1] == 30) ((unsigned char*)a)[1] = 10;
  *(unsigned*)n = got;
}
static int __ftl_mac_opt(long level, long name) {
  return level == 1 ? __ftl_mac_map(__ftl_mac_so, (int)name, 0) : level == 0 ? __ftl_mac_map(__ftl_mac_ip, (int)name, 0)
       : level == 41 ? __ftl_mac_map(__ftl_mac_ip6, (int)name, 0) : level == 6 ? __ftl_mac_map(__ftl_mac_tcp, (int)name, 0) : -1;
}
long __FTL_NR_socket(long d, long t, long p, long, long, long) {
  return __ftl_mac_fd_flags(__ftl_mac_ret(__darwin_socket(__ftl_mac_family((int)d), (int)t & 0xf, (int)p)), t);
}
long __FTL_NR_socketpair(long d, long t, long p, long fds, long, long) {
  long r = __ftl_mac_ret(__darwin_socketpair(__ftl_mac_family((int)d), (int)t & 0xf, (int)p, (int*)fds));
  if (!r) __ftl_mac_fd_flags(((int*)fds)[0], t), __ftl_mac_fd_flags(((int*)fds)[1], t);
  return r;
}
long __FTL_NR_bind(long fd, long a, long n, long, long, long) {
  unsigned char b[128];
  unsigned k = __ftl_mac_addr(a, n, b);
  if (k == ~0u) return -36;
  return __ftl_mac_ret(__darwin_bind((int)fd, b, k));
}
long __FTL_NR_connect(long fd, long a, long n, long, long, long) {
  unsigned char b[128];
  unsigned k = __ftl_mac_addr(a, n, b);
  if (k == ~0u) return -36;
  return __ftl_mac_ret(__darwin_connect((int)fd, b, k));
}
long __FTL_NR_accept4(long fd, long a, long n, long flags, long, long) {
  unsigned char b[128];
  unsigned k = sizeof b;
  long r = __ftl_mac_ret(__darwin_accept((int)fd, b, &k));
  if (r < 0) return r;
  __ftl_mac_addr_out(b, k, a, n);
  __darwin_fcntl((int)r, 4, 0, 0, 0, 0, 0, 0, 2);
  return __ftl_mac_fd_flags(r, flags);
}
long __FTL_NR_accept(long fd, long a, long n, long, long, long) { return __FTL_NR_accept4(fd, a, n, 0, 0, 0); }
long __FTL_NR_getsockname(long fd, long a, long n, long, long, long) {
  unsigned char b[128];
  unsigned k = sizeof b;
  long r = __ftl_mac_ret(__darwin_getsockname((int)fd, b, &k));
  if (!r) __ftl_mac_addr_out(b, k, a, n);
  return r;
}
long __FTL_NR_getpeername(long fd, long a, long n, long, long, long) {
  unsigned char b[128];
  unsigned k = sizeof b;
  long r = __ftl_mac_ret(__darwin_getpeername((int)fd, b, &k));
  if (!r) __ftl_mac_addr_out(b, k, a, n);
  return r;
}
long __FTL_NR_sendto(long fd, long p, long n, long flags, long a, long an) {
  unsigned char b[128];
  unsigned k = __ftl_mac_addr(a, an, b);
  if (k == ~0u) return -36;
  return __ftl_mac_ret(__darwin_sendto((int)fd, (void*)p, (unsigned long)n, (int)__ftl_mac_bits(__ftl_mac_msgs, (unsigned)flags, 0), a ? b : 0, k));
}
long __FTL_NR_recvfrom(long fd, long p, long n, long flags, long a, long an) {
  unsigned char b[128];
  unsigned k = sizeof b;
  long r = __ftl_mac_ret(__darwin_recvfrom((int)fd, (void*)p, (unsigned long)n, (int)__ftl_mac_bits(__ftl_mac_msgs, (unsigned)flags, 0), a ? b : 0, a ? &k : 0));
  if (r >= 0) __ftl_mac_addr_out(b, k, a, an);
  return r;
}
__attribute__((noinline, cold)) static long __ftl_mac_group(const unsigned* v, long* n, long size, unsigned* b) {
  if (*n < size) return *n = 0;
  *n = size -= 4;
  if (!v) return 0;
  b[0] = v[0];
  for (long i = 1; i < size / 4; i++) {
    b[i] = v[i + 1];
    if (i % 32 == 1) b[i] = (b[i] & 0xffff0000) | ((b[i] >> 8 & 255) == 2 ? 0x0210 : (b[i] >> 8 & 255) == 10 ? 0x1e1c : 0xff1c);
  }
  return (long)b;
}
long __FTL_NR_setsockopt(long fd, long level, long name, long v, long n, long) {
  int o = __ftl_mac_opt(level, name);
  unsigned b[65];
  if (name >= 42 && name <= 47 && (level == 0 || level == 41)) v = __ftl_mac_group((const unsigned*)v, &n, o <= 81 ? 136 : 264, b);
  return o < 0 ? -92 : __ftl_mac_ret(__darwin_setsockopt((int)fd, level == 1 ? 0xffff : (int)level, o, (void*)v, (unsigned)n));
}
long __FTL_NR_getsockopt(long fd, long level, long name, long v, long n, long) {
  int o = __ftl_mac_opt(level, name);
  if (o < 0) return -92;
  long r = __ftl_mac_ret(__darwin_getsockopt((int)fd, level == 1 ? 0xffff : (int)level, o, (void*)v, (unsigned*)n));
  if (!r && level == 1 && name == 4) *(int*)v = (int)__ftl_mac_errno(*(int*)v);
  if (!r && level == 1 && (name == 20 || name == 21)) __ftl_mac_timevals(v, 1);
  return r;
}
long __FTL_NR_sendmsg(long fd, long msg, long flags, long, long, long) {
  const struct msghdr* m = (const struct msghdr*)msg;
  unsigned char b[128], c[1024];
  unsigned k = __ftl_mac_addr((long)m->msg_name, m->msg_namelen, b), n = 0;
  if (k == ~0u) return -36;
  const unsigned char* p = (const unsigned char*)m->msg_control;
  for (unsigned long at = 0; p && at + 16 <= m->msg_controllen;) {
    const struct cmsghdr* h = (const struct cmsghdr*)(p + at);
    unsigned data = (unsigned)h->cmsg_len - 16;
    if (h->cmsg_len < 16 || h->cmsg_len > m->msg_controllen - at || n + 12 + data > sizeof c) return -22;
    if (h->cmsg_level != 1 || h->cmsg_type != 1) return -22;
    unsigned w[3] = {12 + data, 0xffff, 1};
    memcpy(c + n, w, 12), memcpy(c + n + 12, h + 1, data);
    n += (12 + data + 3) & ~3u;
    at += (h->cmsg_len + 7) & ~7UL;
  }
  struct __ftl_mac_msghdr d = {k ? b : 0, k, m->msg_iov, (int)m->msg_iovlen, n ? c : 0, n, 0};
  return __ftl_mac_ret(__darwin_sendmsg((int)fd, &d, (int)__ftl_mac_bits(__ftl_mac_msgs, (unsigned)flags, 0)));
}
long __FTL_NR_recvmsg(long fd, long msg, long flags, long, long, long) {
  struct msghdr* m = (struct msghdr*)msg;
  unsigned char b[128], c[1024];
  unsigned room = m->msg_control ? (m->msg_controllen < sizeof c ? (unsigned)m->msg_controllen : (unsigned)sizeof c) : 0;
  struct __ftl_mac_msghdr d = {m->msg_name ? b : 0, m->msg_name ? 128u : 0, m->msg_iov, (int)m->msg_iovlen, room ? c : 0, room, 0};
  long r = __ftl_mac_ret(__darwin_recvmsg((int)fd, &d, (int)__ftl_mac_bits(__ftl_mac_msgs, (unsigned)flags, 0)));
  if (r < 0) return r;
  if (m->msg_name) __ftl_mac_addr_out(b, d.namelen, (long)m->msg_name, (long)&m->msg_namelen);
  m->msg_flags = (int)__ftl_mac_bits(__ftl_mac_msgs, (unsigned)d.flags, 1);
  unsigned long out = 0;
  for (unsigned at = 0; at + 12 <= d.controllen;) {
    unsigned w[3];
    memcpy(w, c + at, 12);
    if (w[0] < 12 || w[0] > d.controllen - at) break;
    unsigned long len = 16 + (w[0] - 12), next = out + ((len + 7) & ~7UL);
    if (out + len > m->msg_controllen) { m->msg_flags |= 8; break; }
    struct cmsghdr h = {len, w[1] == 0xffff ? 1 : (int)w[1], (int)w[2]};
    memcpy((char*)m->msg_control + out, &h, 16), memcpy((char*)m->msg_control + out + 16, c + at + 12, w[0] - 12);
    if (flags & 0x40000000 && h.cmsg_level == 1 && h.cmsg_type == 1)
      for (unsigned i = 12; i + 4 <= w[0]; i += 4) __ftl_mac_fd_flags(*(int*)(c + at + i), 02000000);
    out = next > m->msg_controllen ? m->msg_controllen : next;
    at += (w[0] + 3) & ~3u;
  }
  m->msg_controllen = out;
  return r;
}
long __FTL_NR_ppoll(long fds, long n, long ts, long mask, long, long) {
  const long* t = (const long*)ts;
  long old, ms = t ? (t[0] > 2000000 ? 2000000000 : t[0] * 1000 + (t[1] + 999999) / 1000000) : -1;
  if (mask) __FTL_NR_rt_sigprocmask(2, mask, (long)&old, 0, 0, 0);
  long r = __ftl_mac_ret(__darwin_poll((void*)fds, (unsigned)n, (int)ms));
  if (mask) __FTL_NR_rt_sigprocmask(2, (long)&old, 0, 0, 0, 0);
  return r;
}
long __FTL_NR_pselect6(long n, long r, long w, long e, long ts, long) { return __ftl_mac_ret(__darwin_pselect((int)n, (void*)r, (void*)w, (void*)e, (void*)ts, 0)); }

#define __FTL_ULOCK 0x01000001u
long __FTL_NR_futex(long a, long op, long v, long ts, long, long) {
  if (op & 1) {
    int r;
    while ((r = __darwin___ulock_wake(__FTL_ULOCK | (v > 1 ? 0x100 : 0), (volatile void*)a, 0)) == -4) {}
    return r >= 0;
  }
  const long* t = (const long*)ts;
  long us = !t ? 0 : t[0] > 4000 ? 4000000000 : t[0] * 1000000 + (t[1] + 999) / 1000;
  int cut = t && t[0] > 4000;
  if (t && us <= 0) return -110;
  if (__ftl_mac_shares && (!t || us > 10000)) us = 10000, cut = 1;
  int r = __darwin___ulock_wait(__FTL_ULOCK, (volatile void*)a, (unsigned)v, (unsigned)us);
  if (r == -60) return cut ? 0 : -110;
  return r >= 0 || r == -14 ? 0 : -__ftl_mac_errno(-r);
}
long __FTL_NR_gettid(long, long, long, long, long, long) {
  return __darwin_pthread_main_np() ? __darwin_getpid() : (long)__darwin_pthread_mach_thread_np(__darwin_pthread_self());
}
static long __ftl_mac_pthread(int tid) { return tid == __darwin_getpid() ? __darwin_pthread_main_thread_np() : __darwin_pthread_from_mach_thread_np((unsigned)tid); }
long __FTL_NR_tgkill(long, long tid, long sig, long, long, long) {
  long t = __ftl_mac_pthread((int)tid);
  return t ? -__ftl_mac_errno(__darwin_pthread_kill(t, __ftl_mac_sig(sig))) : -3;
}
volatile long __ftl_tls_slot;
unsigned long __ftl_tls_key;
int __ftl_argc;
char** __ftl_argv;
void __ftl_host_init(char* tcb, int argc, char** argv) {
  __ftl_argc = argc, __ftl_argv = argv;
  if (__builtin_ftl_threads_used()) {
    if (__darwin_pthread_key_create(&__ftl_tls_key, 0) || __darwin_pthread_setspecific(__ftl_tls_key, tcb)) __darwin__exit(134);
    __ftl_tls_slot = (long)__ftl_tls_key * 8;
  }
}
__attribute__((noinline)) void __ftl_host_thread(struct __ftl_thread* t) {
  __darwin_pthread_setspecific(__ftl_tls_key, (char*)(((long)t - 64) & -__ftl_tls_info[3]));
  __FTL_CAS4(&t->tid, -1, (int)__darwin_pthread_mach_thread_np(__darwin_pthread_self()));
}
__attribute__((noinline)) long __ftl_clone(long stack, char*, int* ptid, int*, char*, struct __ftl_thread* t) {
  long attr[8], th;
  unsigned long size = ((unsigned long)stack + 16383) & ~16383UL;
  __darwin_pthread_attr_init(attr);
  __darwin_pthread_attr_setdetachstate(attr, 2);
  int e = __darwin_pthread_attr_setstacksize(attr, size);
  *ptid = -1;
  if (!e) e = __darwin_pthread_create(&th, attr, __ftl_host_entry(1), t);
  __darwin_pthread_attr_destroy(attr);
  if (e == -1) __ftl_host_thread(t), __ftl_thread_main(t);
  if (e) return *ptid = 0, -__ftl_mac_errno(e);
  while (__FTL_LOAD4(ptid) == -1) __darwin_sched_yield();
  return 1;
}
long __FTL_NR_set_tid_address(long, long, long, long, long, long) { return 0; }
long __FTL_NR_exit(long code, long, long, long, long, long) {
  if (code) __darwin__exit((int)code);
  int* tid = &__FTL_HANDLE(__ftl_self_thread)->tid;
  unsigned all = ~0u;
  __darwin_pthread_sigmask(3, &all, 0);
  __FTL_XCHG4(tid, 0);
  __FTL_NR_futex((long)tid, 1, 0x7fffffff, 0, 0, 0);
  __darwin_pthread_exit(0);
}
static long __ftl_mac_thread_handle(pthread_t t) {
  return t == pthread_self() ? __darwin_pthread_self() : __ftl_mac_pthread(__ftl_thread_tid(t));
}
void* pthread_get_stackaddr_np(pthread_t t) {
  long h = __ftl_mac_thread_handle(t);
  return h ? __darwin_pthread_get_stackaddr_np(h) : 0;
}
unsigned long pthread_get_stacksize_np(pthread_t t) {
  long h = __ftl_mac_thread_handle(t);
  return h ? __darwin_pthread_get_stacksize_np(h) : 0;
}
int pthread_getattr_np(pthread_t t, pthread_attr_t* a) {
  long h = __ftl_mac_pthread(__ftl_thread_tid(t));
  pthread_attr_init(a);
  if (!h) return 3;
  a->__stack = (long)__darwin_pthread_get_stacksize_np(h);
  a->__r[1] = (long)__darwin_pthread_get_stackaddr_np(h);
  return 0;
}
unsigned pthread_mach_thread_np(pthread_t t) {
  long h = __ftl_mac_pthread(__ftl_thread_tid(t));
  return h ? __darwin_pthread_mach_thread_np(h) : 0;
}
int backtrace(void** buf, int n) { return __darwin_backtrace(buf, n); }
char** backtrace_symbols(void* const* buf, int n) {
  char** sys = n > 0 ? __darwin_backtrace_symbols(buf, n) : 0;
  if (!sys) return 0;
  unsigned long size = (unsigned long)n * sizeof *sys;
  for (int i = 0; i < n; i++) size += strlen(sys[i]) + 1;
  char** r = (char**)malloc(size);
  char* p = (char*)(r + n);
  for (int i = 0; r && i < n; i++) p = stpcpy(r[i] = p, sys[i]) + 1;
  __darwin_free(sys);
  return r;
}
int pthread_setname_np(const char* name) { return (int)__ftl_mac_errno(__darwin_pthread_setname_np(name)); }
int pthread_getname_np(pthread_t t, char* buf, unsigned long n) { return (int)__ftl_mac_errno(__darwin_pthread_getname_np(__ftl_mac_pthread(__ftl_thread_tid(t)), buf, n)); }

int _NSGetExecutablePath(char* buf, unsigned* n) { return __darwin__NSGetExecutablePath(buf, n); }
unsigned long mach_absolute_time(void) { return __darwin_mach_absolute_time(); }
int pthread_threadid_np(pthread_t t, unsigned long* id) {
  return (int)__ftl_mac_errno(__darwin_pthread_threadid_np(t ? __ftl_mac_pthread(__ftl_thread_tid(t)) : 0, id));
}
int kqueue(void) { return (int)__ftl_sysret(__ftl_mac_ret(__darwin_kqueue())); }
int __ftl_mac_kevent(int kq, const void* in, int n, void* out, int room, const void* wait) {
  unsigned long *c = 0, *e = (unsigned long*)out;
  for (int i = 0; i < n; i++) {
    if ((short)((const unsigned long*)in)[4 * i + 1] != -6) continue;
    if (!c) {
      if (!(c = (unsigned long*)malloc(32UL * (unsigned long)n))) return -1;
      in = memcpy(c, in, 32UL * (unsigned long)n);
    }
    c[4 * i] = (unsigned long)__ftl_mac_sig((long)c[4 * i]);
  }
  int r = (int)__ftl_sysret(__ftl_mac_ret(__darwin_kevent(kq, in, n, out, room, wait)));
  free(c);
  for (int i = 0; i < r; i++, e += 4) {
    if (e[1] >> 16 & 0x4000) e[2] = (unsigned long)__ftl_mac_errno((int)e[2]);
    if ((short)e[1] == -6) e[0] = (unsigned long)__ftl_mac_sig_out((int)e[0]);
  }
  return r;
}
int pthread_set_qos_class_self_np(unsigned c, int priority) { return (int)__ftl_mac_errno(__darwin_pthread_set_qos_class_self_np(c, priority)); }
int pthread_cond_timedwait_relative_np(pthread_cond_t* c, pthread_mutex_t* m, const struct timespec* wait) {
  struct timespec t;
  clock_gettime(0, &t);
  t.tv_sec += wait->tv_sec, t.tv_nsec += wait->tv_nsec;
  if (t.tv_nsec >= 1000000000) t.tv_sec++, t.tv_nsec -= 1000000000;
  return pthread_cond_timedwait(c, m, &t);
}
static const char* __ftl_mac_progname;
void setprogname(const char* name);
const char* getprogname(void) {
  if (!__ftl_mac_progname) setprogname(__ftl_argv[0] ? __ftl_argv[0] : "");
  return __ftl_mac_progname;
}
void setprogname(const char* name) {
  const char* slash = strrchr(name, '/');
  __ftl_mac_progname = slash ? slash + 1 : name;
}
int* _NSGetArgc(void) { return &__ftl_argc; }
char*** _NSGetArgv(void) { return &__ftl_argv; }
typedef unsigned char uuid_t[16];
int gethostuuid(uuid_t id, const struct timespec* wait) { return (int)__ftl_sysret(__ftl_mac_ret(__darwin_gethostuuid(id, wait))); }
int fsctl(const char* path, unsigned long what, void* arg, unsigned flags) {
  return (int)__ftl_sysret(__ftl_mac_ret(__darwin_fsctl(path, what, arg, flags)));
}
void srandomdev(void) {
  unsigned seed;
  arc4random_buf(&seed, sizeof seed), srandom(seed);
}
int sysctl(int* mib, unsigned words, void* old, unsigned long* n, void* v, unsigned long vn) {
  return (int)__ftl_sysret(__ftl_mac_ret(__darwin_sysctl(mib, words, old, n, v, vn)));
}
int sysctlbyname(const char* name, void* old, unsigned long* n, void* v, unsigned long vn) {
  return (int)__ftl_sysret(__ftl_mac_ret(__darwin_sysctlbyname(name, old, n, v, vn)));
}
