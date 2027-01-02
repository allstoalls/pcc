// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __FTL_WPATH 2100
#define __FTL_WAIT_FOREVER (~0u)
static long __ftl_win_errno(unsigned e) {
  for (unsigned i = 0; i < sizeof __ftl_win_errors / sizeof *__ftl_win_errors; i++)
    if (__ftl_win_errors[i][0] == e) return -(long)__ftl_win_errors[i][1];
  return -5;
}
static long __ftl_win_fail(void) { return __ftl_win_errno(__k32_GetLastError()); }
static long __ftl_win_ok(int ok) { return ok ? 0 : __ftl_win_fail(); }
static int __ftl_win_wide(const char* s, __ftl_u16* w, int n) { return __k32_MultiByteToWideChar(65001, 8, s, -1, w, n); }
static int __ftl_win_utf8(const __ftl_u16* w, int wn, char* s, int n) { return __k32_WideCharToMultiByte(65001, 0, w, wn, s, n, 0, 0); }
static unsigned __ftl_win_wlen(const __ftl_u16* w) { unsigned n = 0; while (w[n]) n++; return n; }
static void* __ftl_win_alloc(unsigned long n) { return __k32_VirtualAlloc(0, n, 0x3000, 4); }
#define __FTL_WIN_EPOCH 116444736000000000L
static struct timespec __ftl_win_time(const unsigned* f) {
  long t = (long)((unsigned long)f[1] << 32 | f[0]) - __FTL_WIN_EPOCH;
  struct timespec s = {t / 10000000, t % 10000000 * 100};
  if (s.tv_nsec < 0) s.tv_sec--, s.tv_nsec += 1000000000;
  return s;
}
static long __ftl_win_path_out(const __ftl_u16* w, char* p, long n) {
  int verbatim = w[0] == '\\' && w[1] == '\\' && w[2] == '?' && w[3] == '\\', share = verbatim && w[4] == 'U' && w[7] == '\\';
  char b[3 * __FTL_WPATH];
  int k = __ftl_win_utf8(w + (share ? 6 : verbatim ? 4 : 0), -1, b, sizeof b);
  if (share) b[0] = '\\';
  if (k <= 0) return __ftl_win_fail();
  if (k > n) return -34;
  for (int i = 0; i < k; i++) p[i] = b[i] == '\\' ? '/' : b[i];
  return k - 1;
}

enum { __FTL_FREE, __FTL_FILE, __FTL_DIR, __FTL_PIPE, __FTL_CONSOLE, __FTL_NUL, __FTL_ZERO, __FTL_RANDOM, __FTL_SOCKET };
struct __ftl_win_fd { void* h; int kind, flags, cloexec, started; };
#define __FTL_FDS 2048
static struct __ftl_win_fd __ftl_win_fds[__FTL_FDS];
static int __ftl_win_fd_lock;
static int __ftl_win_fd_end;
static int __ftl_win_sockets;
#define __FTL_IS_SOCKET(k) (__builtin_ftl_written(__ftl_win_sockets) && (k) == __FTL_SOCKET)
#define __FTL_LOCKS 64
static struct { void* h; unsigned long file[2], off, end; int exclusive; } __ftl_win_locks[__FTL_LOCKS];
static struct __ftl_win_fd* __ftl_win_of(long fd) {
  return (unsigned long)fd < __FTL_FDS && __ftl_win_fds[fd].kind ? &__ftl_win_fds[fd] : 0;
}
static int __ftl_win_kind(void* h) {
  unsigned m, t = __k32_GetFileType(h) & 0xff;
  return t == 1 ? __FTL_FILE : t == 3 ? __FTL_PIPE : __k32_GetConsoleMode(h, &m) ? __FTL_CONSOLE : __FTL_NUL;
}
static long __ftl_win_new_fd(void* h, int kind, int flags, long from) {
  __ftl_spin_lock(&__ftl_win_fd_lock);
  long fd = from;
  while (fd < __FTL_FDS && __ftl_win_fds[fd].kind) fd++;
  if (fd < __FTL_FDS) __ftl_win_fds[fd] = (struct __ftl_win_fd){h, kind, flags & ~02000000, (flags & 02000000) != 0, 0};
  if (fd >= __ftl_win_fd_end && fd < __FTL_FDS) __ftl_win_fd_end = (int)fd + 1;
  __ftl_spin_unlock(&__ftl_win_fd_lock);
  return fd < __FTL_FDS ? fd : -24;
}
static void __ftl_win_drop(void* h, int kind) {
  if (__builtin_ftl_written(__ftl_win_sockets) && kind == __FTL_SOCKET) __ws2_closesocket((unsigned long)h);
  else __k32_CloseHandle(h);
}
static long __ftl_win_replace(long fd, const struct __ftl_win_fd* now) {
  __ftl_spin_lock(&__ftl_win_fd_lock);
  struct __ftl_win_fd was = __ftl_win_fds[fd];
  int others = 0;
  if (now) __ftl_win_fds[fd] = *now;
  else __ftl_win_fds[fd].kind = 0;
  if (now && fd >= __ftl_win_fd_end) __ftl_win_fd_end = (int)fd + 1;
  for (int i = 0; was.kind && i < __ftl_win_fd_end; i++) others |= __ftl_win_fds[i].kind && __ftl_win_fds[i].h == was.h;
  for (int i = 0; was.kind && !others && i < __FTL_LOCKS; i++)
    if (__ftl_win_locks[i].h == was.h) __ftl_win_locks[i].off = __ftl_win_locks[i].end = 0, __ftl_win_locks[i].h = 0;
  __ftl_spin_unlock(&__ftl_win_fd_lock);
  if (was.kind && !others) __ftl_win_drop(was.h, was.kind);
  return 0;
}
long __FTL_NR_close(long fd, long, long, long, long, long) { return __ftl_win_of(fd) ? __ftl_win_replace(fd, 0) : -9; }
long __FTL_NR_close_range(long fd, long last, long, long, long, long) {
  for (; fd <= last && fd < __ftl_win_fd_end; fd++) __FTL_NR_close(fd, 0, 0, 0, 0, 0);
  return 0;
}

static unsigned __ftl_win_temp(__ftl_u16* w) { return __k32_GetTempPathW(__FTL_WPATH - 300, w); }
static int __ftl_win_device(const char* p) { return !strcmp(p, "/dev/zero") ? __FTL_ZERO : !strcmp(p, "/dev/urandom") || !strcmp(p, "/dev/random") ? __FTL_RANDOM : 0; }
static long __ftl_win_path(long d, long path, __ftl_u16* w) {
  const char* p = (const char*)path;
  unsigned at = 0;
  if (!p) return -14;
  if (!*p) return -2;
  if (strlen(p) > 4096) return -36;
  for (const char* q = p; (q = strchr(q + 1, ':'));)
    if (q - p >= 2 && (q[-2] == '/' || q[-2] == '\\') && (q[-1] | 32) >= 'a' && (q[-1] | 32) <= 'z' && (!q[1] || q[1] == '/' || q[1] == '\\'))
      p = q - 1;
  if (!strcmp(p, "/dev/null") || __ftl_win_device(p)) p = "NUL";
  else if (!strcmp(p, "/dev/tty")) p = "CONIN$";
  else if (!strcmp(p, "/proc/self/exe")) return __k32_GetModuleFileNameW(0, w, __FTL_WPATH) ? 0 : __ftl_win_fail();
  else if (!strncmp(p, "/tmp", 4) && (!p[4] || p[4] == '/')) at = __ftl_win_temp(w), p += p[4] ? 5 : 4;
  else if (!strncmp(p, "/dev/shm/", 9) && !strchr(p + 9, '/')) {
    at = __ftl_win_temp(w), p += 9;
    for (const char* s = "ftlc-shm."; *s; s++) w[at++] = (__ftl_u16)*s;
  } else if ((int)d != -100 && p[0] != '/' && p[0] != '\\' && p[1] != ':') {
    struct __ftl_win_fd* f = __ftl_win_of(d);
    if (!f) return -9;
    if (f->kind != __FTL_DIR) return -20;
    at = __k32_GetFinalPathNameByHandleW(f->h, w, __FTL_WPATH - 300, 0);
    if (!at) return __ftl_win_fail();
    if (w[at - 1] != '\\') w[at++] = '\\';
  }
  while (at && *p == '/') p++;
  int n = __ftl_win_wide(p, w + at, (int)(__FTL_WPATH - at));
  if (n <= 0) return __k32_GetLastError() == 122 ? -36 : __ftl_win_fail();
  int verbatim = w[0] == '\\' && w[1] == '\\' && w[2] == '?', dots = 0;
  unsigned len = at + (unsigned)n - 1, slash = n > 2 && (w[len - 1] == '/' || (n > 3 && w[len - 1] == '.' && w[len - 2] == '/'));
  for (unsigned i = 0; i < len; i++) {
    if (w[i] == '/') w[i] = '\\';
    dots |= w[i] == '.' && (!i || w[i - 1] == '\\');
  }
  while (len > 1 && w[len - 1] == '\\' && w[len - 2] != ':') w[--len] = 0;
  if (slash) {
    unsigned a = __k32_GetFileAttributesW(w);
    if (a != ~0u && !(a & 0x10)) return -20;
  }
  if (len < 240 && !(verbatim && dots)) return 0;
  __ftl_u16 full[__FTL_WPATH];
  if (verbatim) w += 4, len -= 4;
  unsigned k = __k32_GetFullPathNameW(w, __FTL_WPATH - 4, full, 0);
  if (!k) return __ftl_win_fail();
  if (verbatim) w -= 4;
  if (k > __FTL_WPATH - 8) return -36;
  w[0] = w[1] = w[3] = '\\', w[2] = '?';
  memcpy(w + 4, full, (k + 1) * 2);
  return 0;
}
static int __ftl_win_is_dir(const __ftl_u16* w) { unsigned a = __k32_GetFileAttributesW(w); return a != ~0u && (a & 0x10); }
static long __ftl_win_path_fail(const __ftl_u16* w) {
  unsigned e = __k32_GetLastError();
  __ftl_u16 up[__FTL_WPATH];
  unsigned n = __ftl_win_wlen(w), a = ~0u;
  memcpy(up, w, (n + 1) * 2);
  while (e == 3 && a == ~0u && n) {
    while (n && up[n] != '\\') n--;
    up[n] = 0, a = n ? __k32_GetFileAttributesW(up) : ~0u;
  }
  return a != ~0u && !(a & 0x10) ? -20 : __ftl_win_errno(e);
}

static int __ftl_win_umask = 022;
#define __FTL_SHARE_ALL 7u
#define __FTL_OPEN_DIRS 0x02000000u
#define __FTL_OPEN_LINK 0x00200000u
long __FTL_NR_openat(long d, long path, long flags, long mode, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  const char* dev = path && !strncmp((const char*)path, "/dev/", 5) ? (const char*)path + 5 : "";
  long std = !strcmp(dev, "stdin") ? 0 : !strcmp(dev, "stdout") ? 1 : !strcmp(dev, "stderr") ? 2 : -1;
  if (std >= 0) return __FTL_NR_fcntl(std, flags & 02000000 ? 1030 : 0, 0, 0, 0, 0);
  long r = __ftl_win_path(d, !strcmp(dev, "tty") && (flags & 3) == 1 ? (long)"CONOUT$" : path, w);
  if (r < 0) return r;
  unsigned access = (flags & 010000000) ? 0 : (flags & 3) == 0 ? 0x80000000u : (flags & 3) == 1 ? 0x40000000u : 0xC0000000u;
  unsigned how = 3, extra = __FTL_OPEN_DIRS | (flags & 0400000 ? __FTL_OPEN_LINK : 0);
  if ((flags & 020200000) == 020200000) {
    unsigned long id;
    unsigned n = __ftl_win_wlen(w);
    if (!__ftl_win_is_dir(w)) return -20;
    if (n > __FTL_WPATH - 40) return -36;
    __adv_SystemFunction036(&id, 8);
    w[n++] = '\\';
    for (const char* s = ".ftl-tmp-"; *s; s++) w[n++] = (__ftl_u16)*s;
    for (int k = 0; k < 16; k++) w[n++] = "0123456789abcdef"[id >> (4 * k) & 15];
    w[n] = 0, how = 1, access |= 0x10000, extra |= 0x04000100, flags &= ~020200000L;
  } else if (flags & 0100) how = flags & 0200 ? 1 : 4;
  if (how != 3 && !((mode & ~__ftl_win_umask) & 0200)) extra |= 1;
  if (flags & 010000) extra |= 0x80000000u;
  void* h = __k32_CreateFileW(w, access, __FTL_SHARE_ALL, 0, how, extra, 0);
  if (h == (void*)-1L) {
    unsigned e = __k32_GetLastError(), a = __k32_GetFileAttributesW(w);
    if (e == 80 || e == 183) return -17;
    if (a != ~0u && (a & 0x10)) return how == 1 ? -17 : (flags & 3) || how == 4 ? -21 : __ftl_win_errno(e);
    return e == 3 ? __ftl_win_path_fail(w) : __ftl_win_errno(e);
  }
  unsigned attr[2];
  int kind = __ftl_win_kind(h);
  if (kind == __FTL_FILE && __k32_GetFileInformationByHandleEx(h, 9, attr, 8)) {
    if (attr[0] & 0x10) kind = __FTL_DIR;
    r = (flags & 0400000) && (attr[0] & 0x400) && !(flags & 010000000) ? -40 : (flags & 0200000) && kind != __FTL_DIR ? -20 : 0;
    if (kind == __FTL_DIR && ((flags & 0100) || ((flags & 3) && !(flags & 010000000))) && !r) r = -21;
    if (!r && (flags & 01000) && (flags & 3) && kind == __FTL_FILE) {
      long zero = 0;
      r = __ftl_win_ok(__k32_SetFileInformationByHandle(h, 6, &zero, 8));
    }
  }
  if (kind == __FTL_NUL && *dev && __ftl_win_device((const char*)path)) kind = __ftl_win_device((const char*)path);
  if (!r) r = __ftl_win_new_fd(h, kind, (int)flags, 0);
  if (r < 0) __k32_CloseHandle(h);
  return r;
}
long __FTL_NR_memfd_create(long, long flags, long, long, long, long) {
  return __FTL_NR_openat(-100, (long)"/tmp", 020200002 | (flags & 1 ? 02000000 : 0), 0600, 0, 0);
}
static int __ftl_win_lazy;
static void __ftl_win_touch(long p, unsigned long n) {
  if (__ftl_win_lazy && p)
    for (unsigned long i = 0; i < n + 4095; i += 4096) (void)*(volatile char*)(p + (long)(i < n ? i : n ? n - 1 : 0));
}
static long __ftl_win_recv(struct __ftl_win_fd* f, long p, long n, long flags, unsigned char* a, int* an);
static long __ftl_win_send(struct __ftl_win_fd* f, long p, long n, long flags, const unsigned char* a, int an);
static char __ftl_win_line[3 * 1024];
static int __ftl_win_line_at;
static int __ftl_win_line_len;
static int __ftl_win_keeps_cr;
static int __ftl_win_deliver(void);
static long __ftl_win_read_console(void* h, char* p, long n) {
  if (__ftl_win_line_at == __ftl_win_line_len) {
    __ftl_u16 w[1024];
    unsigned got = 0, k = 0;
    if (!__k32_ReadConsoleW(h, w, 1024, &got, 0)) return __ftl_win_fail();
    if (!got && __k32_GetLastError() == 995) return __k32_Sleep(20), __ftl_win_deliver(), -4;
    if (got && w[0] == 26) return 0;
    for (unsigned i = 0; i < got; i++)
      if (w[i] != '\r' || i + 1 == got || w[i + 1] != '\n') w[k++] = w[i] == '\r' && !__ftl_win_keeps_cr ? '\n' : w[i];
    __ftl_win_line_len = k ? __ftl_win_utf8(w, (int)k, __ftl_win_line, sizeof __ftl_win_line) : 0, __ftl_win_line_at = 0;
  }
  long k = __ftl_win_line_len - __ftl_win_line_at;
  k = k < n ? k : n;
  memcpy(p, __ftl_win_line + __ftl_win_line_at, (unsigned long)k);
  __ftl_win_line_at += (int)k;
  return k;
}
static unsigned __ftl_win_len(long n) { return (unsigned long)n > 0x7ffff000UL ? 0x7ffff000u : (unsigned)n; }
static long __ftl_win_read(long fd, long p, long n, long off) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  unsigned got = 0;
  if (!f || (f->flags & 3) == 1 || (f->flags & 010000000)) return -9;
  if (f->kind == __FTL_DIR) return -21;
  if (__FTL_IS_SOCKET(f->kind)) return __ftl_win_recv(f, p, n, 0, 0, 0);
  if (!n) return 0;
  if (f->kind == __FTL_CONSOLE) return __ftl_win_read_console(f->h, (char*)p, n);
  if (f->kind == __FTL_ZERO) return memset((void*)p, 0, (unsigned long)n), n;
  if (f->kind == __FTL_RANDOM) return __FTL_NR_getrandom(p, n, 0, 0, 0, 0);
  __ftl_win_touch(p, (unsigned long)n);
  if (f->kind == __FTL_PIPE && (f->flags & 04000)) {
    unsigned avail = 0;
    if (!__k32_PeekNamedPipe(f->h, 0, 0, 0, &avail, 0)) return __k32_GetLastError() == 109 ? 0 : __ftl_win_fail();
    if (!avail) return -11;
  }
  struct __ftl_win_overlapped o = {0, 0, off, 0};
  long was = 0;
  if (off >= 0 && !__k32_SetFilePointerEx(f->h, 0, &was, 1)) return -29;
  int ok = __k32_ReadFile(f->h, (void*)p, __ftl_win_len(n), &got, off >= 0 ? &o : 0);
  unsigned e = ok ? 0 : __k32_GetLastError();
  if (off >= 0) __k32_SetFilePointerEx(f->h, was, 0, 0);
  return ok || e == 109 || e == 38 ? (long)got : e == 5 ? -9 : __ftl_win_errno(e);
}
static long __ftl_win_write(long fd, long p, long n, long off) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  unsigned put = 0;
  if (!f || !(f->flags & 3) || f->kind == __FTL_DIR) return -9;
  if (__FTL_IS_SOCKET(f->kind)) return __ftl_win_send(f, p, n, 0, 0, 0);
  if (!n) return 0;
  __ftl_win_touch(p, (unsigned long)n);
  int append = off < 0 && (f->flags & 02000) && f->kind == __FTL_FILE;
  struct __ftl_win_overlapped o = {0, 0, off, 0};
  long was = 0;
  if (off >= 0 && !__k32_SetFilePointerEx(f->h, 0, &was, 1)) return -29;
  int ok = __k32_WriteFile(f->h, (const void*)p, __ftl_win_len(n), &put, off >= 0 || append ? &o : 0);
  if (f->kind == __FTL_PIPE)
    for (long part = n > 65536 ? 65536 : n / 2; ok && !put && part >= 4096; part /= 2) ok = __k32_WriteFile(f->h, (const void*)p, (unsigned)part, &put, 0);
  if (ok) {
    if (off >= 0) __k32_SetFilePointerEx(f->h, was, 0, 0);
    return put || f->kind != __FTL_PIPE ? (long)put : -11;
  }
  unsigned e = __k32_GetLastError();
  if (off >= 0) __k32_SetFilePointerEx(f->h, was, 0, 0);
  if (f->kind == __FTL_PIPE && (e == 109 || e == 232 || e == 233)) return raise(13), -32;
  return e == 5 ? -9 : __ftl_win_errno(e);
}
long __FTL_NR_read(long fd, long p, long n, long, long, long) { return __ftl_win_read(fd, p, n, -1); }
long __FTL_NR_write(long fd, long p, long n, long, long, long) { return __ftl_win_write(fd, p, n, -1); }
long __FTL_NR_pread64(long fd, long p, long n, long off, long, long) { return off < 0 ? -22 : __ftl_win_read(fd, p, n, off); }
long __FTL_NR_pwrite64(long fd, long p, long n, long off, long, long) { return off < 0 ? -22 : __ftl_win_write(fd, p, n, off); }
static long __ftl_win_vec(long fd, const struct iovec* v, long n, long (*io)(long, long, long, long)) {
  long sum = 0;
  if (n < 0 || n > 1024) return -22;
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (f && n > 1 && __FTL_IS_SOCKET(f->kind)) {
    struct msghdr m;
    memset(&m, 0, sizeof m), m.msg_iov = (struct iovec*)v, m.msg_iovlen = (unsigned long)n;
    return io == __ftl_win_read ? __FTL_NR_recvmsg(fd, (long)&m, 0, 0, 0, 0) : __FTL_NR_sendmsg(fd, (long)&m, 0, 0, 0, 0);
  }
  if (f && n > 1 && io == __ftl_win_write) {
    char own[8192];
    unsigned long all = 0;
    for (long i = 0; i < n && all <= sizeof own; i++) all += v[i].iov_len > sizeof own ? sizeof own + 1 : v[i].iov_len;
    if (all <= sizeof own) {
      all = 0;
      for (long i = 0; i < n; i++) memcpy(own + all, v[i].iov_base, v[i].iov_len), all += v[i].iov_len;
      return io(fd, (long)own, (long)all, -1);
    }
  }
  for (long i = 0; i < n; i++) {
    if (!v[i].iov_len) continue;
    long r = io(fd, (long)v[i].iov_base, (long)v[i].iov_len, -1);
    if (r < 0) return sum ? sum : r;
    sum += r;
    if ((unsigned long)r < v[i].iov_len) break;
    unsigned more = 1;
    if (io == __ftl_win_read && f && f->kind == __FTL_PIPE && (!__k32_PeekNamedPipe(f->h, 0, 0, 0, &more, 0) || !more)) break;
    if (io == __ftl_win_read && f && f->kind == __FTL_CONSOLE && __ftl_win_line_at == __ftl_win_line_len) break;
  }
  return sum;
}
long __FTL_NR_readv(long fd, long v, long n, long, long, long) { return __ftl_win_vec(fd, (const struct iovec*)v, n, __ftl_win_read); }
long __FTL_NR_writev(long fd, long v, long n, long, long, long) { return __ftl_win_vec(fd, (const struct iovec*)v, n, __ftl_win_write); }
long __FTL_NR_lseek(long fd, long off, long whence, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  long to = 0, size;
  if (!f) return -9;
  if (f->kind == __FTL_DIR) return f->started = 0, 0;
  if (f->kind == __FTL_NUL) return 0;
  if (f->kind != __FTL_FILE) return -29;
  if (whence == 3 || whence == 4) {
    if (!__k32_GetFileSizeEx(f->h, &size)) return __ftl_win_fail();
    if (off < 0 || off >= size) return -6;
    if (whence == 4) off = size;
    whence = 0;
  }
  if ((unsigned long)whence > 2) return -22;
  return __k32_SetFilePointerEx(f->h, off, &to, (unsigned)whence) ? to : __ftl_win_fail();
}
long __FTL_NR_fsync(long fd, long, long, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (!f) return -9;
  if (f->kind != __FTL_FILE && f->kind != __FTL_DIR) return -22;
  if (f->kind == __FTL_FILE && (f->flags & 3)) return __ftl_win_ok(__k32_FlushFileBuffers(f->h));
  return 0;
}
long __FTL_NR_fdatasync(long fd, long, long, long, long, long) { return __FTL_NR_fsync(fd, 0, 0, 0, 0, 0); }
long __FTL_NR_sync(long, long, long, long, long, long) { return 0; }
long __FTL_NR_ftruncate(long fd, long n, long, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (!f) return -9;
  if (n < 0 || f->kind != __FTL_FILE || !(f->flags & 3)) return -22;
  return __ftl_win_ok(__k32_SetFileInformationByHandle(f->h, 6, &n, 8));
}
long __FTL_NR_truncate(long p, long n, long, long, long, long) {
  if (n < 0) return -22;
  long fd = __FTL_NR_openat(-100, p, 02000001, 0, 0, 0);
  if (fd < 0) return fd;
  long r = __FTL_NR_ftruncate(fd, n, 0, 0, 0, 0);
  return __FTL_NR_close(fd, 0, 0, 0, 0, 0), r;
}
long __FTL_NR_fadvise64(long fd, long, long, long advice, long, long) { return !__ftl_win_of(fd) ? -9 : (unsigned long)advice > 5 ? -22 : 0; }
long __FTL_NR_readahead(long, long, long, long, long, long) { return 0; }
long __FTL_NR_fallocate(long fd, long mode, long off, long len, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  long size;
  if (!f || !(f->flags & 3)) return -9;
  if (mode) return -95;
  if (off < 0 || len <= 0) return -22;
  if (f->kind != __FTL_FILE) return -29;
  if (!__k32_GetFileSizeEx(f->h, &size)) return __ftl_win_fail();
  return size < off + len ? __FTL_NR_ftruncate(fd, off + len, 0, 0, 0, 0) : 0;
}
static int __ftl_win_runs(const __ftl_u16* w) {
  unsigned n = w ? __ftl_win_wlen(w) : 0;
  if (n < 4 || w[n - 4] != '.') return 0;
  char e[4] = {(char)(w[n - 3] | 32), (char)(w[n - 2] | 32), (char)(w[n - 1] | 32), 0};
  return !strcmp(e, "exe") || !strcmp(e, "com") || !strcmp(e, "bat") || !strcmp(e, "cmd");
}
static unsigned __ftl_win_tag(void* h) {
  unsigned t[2] = {0, 0};
  return __k32_GetFileInformationByHandleEx(h, 9, t, 8) && (t[0] & 0x400) ? t[1] : 0;
}
static long __ftl_win_stat(void* h, int kind, const __ftl_u16* name, int link, struct stat* st) {
  struct __ftl_win_file_info i;
  memset(st, 0, sizeof *st);
  st->st_nlink = 1, st->st_uid = st->st_gid = 1000, st->st_blksize = 4096;
  if (kind != __FTL_FILE && kind != __FTL_DIR) {
    st->st_mode = kind == __FTL_PIPE ? 0010600 : kind == __FTL_SOCKET ? 0140777 : kind == __FTL_CONSOLE ? 0020620 : 0020666;
    st->st_rdev = kind == __FTL_CONSOLE ? 0x8800 : kind == __FTL_NUL ? 0x103 : 0, st->st_ino = (unsigned long)h;
    return 0;
  }
  if (!__k32_GetFileInformationByHandle(h, &i)) return __ftl_win_fail();
  unsigned tag = link ? __ftl_win_tag(h) : 0;
  st->st_dev = i.volume, st->st_ino = (unsigned long)i.index_hi << 32 | i.index_lo, st->st_nlink = i.attr & 0x10 ? 2 : i.links;
  st->st_mode = tag == 0xA000000Cu || tag == 0xA0000003u ? 0120777 : i.attr & 0x10 ? 0040755 : __ftl_win_runs(name) ? 0100755 : 0100644;
  if ((i.attr & 1) && !(i.attr & 0x10)) st->st_mode &= ~0222u;
  st->st_size = i.attr & 0x10 ? 4096 : (long)((unsigned long)i.size_hi << 32 | i.size_lo);
  st->st_blocks = (st->st_size + 511) / 512;
  st->st_atim = __ftl_win_time(i.access), st->st_mtim = st->st_ctim = __ftl_win_time(i.write);
  return 0;
}
long __FTL_NR_fstat(long fd, long st, long, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  __ftl_u16 w[__FTL_WPATH];
  int named = f && f->kind == __FTL_FILE && st && __k32_GetFinalPathNameByHandleW(f->h, w, __FTL_WPATH, 0);
  return f ? __ftl_win_stat(f->h, f->kind, named ? w : 0, 0, (struct stat*)st) : -9;
}
static void* __ftl_win_open_meta(const __ftl_u16* w, int link, unsigned access) {
  return __k32_CreateFileW(w, access, __FTL_SHARE_ALL, 0, 3, __FTL_OPEN_DIRS | (link ? __FTL_OPEN_LINK : 0), 0);
}
long __FTL_NR_newfstatat(long d, long path, long st, long flags, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  if ((flags & 0x1000) && !*(const char*)path) return __FTL_NR_fstat(d, st, 0, 0, 0, 0);
  long r = __ftl_win_path(d, path, w);
  if (r < 0) return r;
  void* h = __ftl_win_open_meta(w, (flags & 0x100) != 0, 0x80);
  if (h == (void*)-1L) return __ftl_win_path_fail(w);
  r = __ftl_win_stat(h, __ftl_win_kind(h), w, (flags & 0x100) != 0, (struct stat*)st);
  __k32_CloseHandle(h);
  return r;
}
long __FTL_NR_faccessat(long d, long p, long mode, long, long, long) {
  struct stat st;
  long r = __FTL_NR_newfstatat(d, p, (long)&st, 0, 0, 0);
  if (r < 0) return r;
  return ((mode & 2) && !(st.st_mode & 0222)) || ((mode & 1) && !(st.st_mode & 0111)) ? -13 : 0;
}
static long __ftl_win_remove(const __ftl_u16* w, int dir) {
  unsigned flags = 0x13;
  void* h = __ftl_win_open_meta(w, 1, 0x10000);
  if (h == (void*)-1L) return __ftl_win_fail();
  int ok = __k32_SetFileInformationByHandle(h, 21, &flags, 4);
  unsigned e = ok ? 0 : __k32_GetLastError();
  __k32_CloseHandle(h);
  if (ok || e == 145) return ok ? 0 : -39;
  if (!dir) __k32_SetFileAttributesW(w, 0x80);
  return __ftl_win_ok(dir ? __k32_RemoveDirectoryW(w) : __k32_DeleteFileW(w));
}
long __FTL_NR_unlinkat(long d, long path, long flags, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  long r = __ftl_win_path(d, path, w);
  if (r < 0) return r;
  unsigned a = __k32_GetFileAttributesW(w);
  if (a == ~0u) return __ftl_win_path_fail(w);
  int dir = (a & 0x10) != 0, link = (a & 0x400) != 0;
  if (flags & 0x200 ? !dir || link : dir && !link) return flags & 0x200 ? -20 : -21;
  if ((flags & 0x200) && *(const char*)path == '.' && !((const char*)path)[1]) return -22;
  return __ftl_win_remove(w, dir);
}
long __FTL_NR_mkdirat(long d, long p, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  long r = __ftl_win_path(d, p, w);
  return r < 0 ? r : __k32_CreateDirectoryW(w, 0) ? 0 : __ftl_win_path_fail(w);
}
long __FTL_NR_mknodat(long, long, long, long, long, long) { return -1; }
long __FTL_NR_linkat(long d, long p, long e, long q, long, long) {
  __ftl_u16 a[__FTL_WPATH], b[__FTL_WPATH];
  long r = __ftl_win_path(d, p, a), s = __ftl_win_path(e, q, b);
  return r < 0 ? r : s < 0 ? s : __ftl_win_is_dir(a) ? -1 : __ftl_win_ok(__k32_CreateHardLinkW(b, a, 0));
}
long __FTL_NR_symlinkat(long target, long d, long p, long, long, long) {
  __ftl_u16 t[__FTL_WPATH], w[__FTL_WPATH], full[2 * __FTL_WPATH];
  long r = __ftl_win_path(d, p, w);
  if (r < 0) return r;
  if (!*(const char*)target) return -2;
  if (__ftl_win_wide((const char*)target, t, __FTL_WPATH) <= 0) return __ftl_win_fail();
  unsigned n = __ftl_win_wlen(w), k = 0;
  for (__ftl_u16* c = t; *c; c++)
    if (*c == '/') *c = '\\';
  if (t[0] != '\\' && t[1] != ':') {
    while (n && w[n - 1] != '\\') n--;
    memcpy(full, w, n * 2), k = n;
  }
  memcpy(full + k, t, (__ftl_win_wlen(t) + 1) * 2);
  if (__k32_GetFileAttributesW(w) != ~0u) return -17;
  return __ftl_win_ok(__k32_CreateSymbolicLinkW(w, t, (__ftl_win_is_dir(full) ? 1 : 0) | 2));
}
long __FTL_NR_readlinkat(long d, long path, long p, long n, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  char out[3 * __FTL_WPATH];
  long r = __ftl_win_path(d, path, w), k;
  if (r < 0) return r;
  if (!strcmp((const char*)path, "/proc/self/exe")) k = __ftl_win_path_out(w, out, sizeof out);
  else {
    unsigned char b[16384];
    unsigned got = 0;
    void* h = __ftl_win_open_meta(w, 1, 0x80);
    if (h == (void*)-1L) return __ftl_win_fail();
    int ok = __k32_DeviceIoControl(h, 0x900A8, 0, 0, b, sizeof b, &got, 0);
    __k32_CloseHandle(h);
    unsigned tag = ok ? *(unsigned*)b : 0;
    if (tag != 0xA000000Cu && tag != 0xA0000003u) return -22;
    const __ftl_u16* f = (const __ftl_u16*)(b + 8);
    const unsigned char* text = b + (tag == 0xA000000Cu ? 20 : 16);
    unsigned at = f[3] ? f[2] : f[0], len = f[3] ? f[3] : f[1];
    if (len > sizeof w - 2) return -36;
    memcpy(w, text + at, len), w[len / 2] = 0;
    k = __ftl_win_path_out(w, out, sizeof out);
  }
  if (k < 0) return k;
  memcpy((void*)p, out, (unsigned long)(k = k < n ? k : n));
  return k;
}
long __FTL_NR_renameat2(long d, long p, long e, long q, long flags, long) {
  __ftl_u16 a[__FTL_WPATH], b[__FTL_WPATH];
  long r = __ftl_win_path(d, p, a), s = __ftl_win_path(e, q, b);
  if (r < 0 || s < 0) return r < 0 ? r : s;
  if (flags & ~1L) return -22;
  unsigned from = __k32_GetFileAttributesW(a), to = __k32_GetFileAttributesW(b);
  if (from == ~0u) return -2;
  if (to != ~0u) {
    if (flags & 1) return -17;
    if ((from & 0x10) && !(to & 0x10)) return -20;
    if (!(from & 0x10) && (to & 0x10)) return -21;
  }
  struct { unsigned flags; void* root; unsigned len; __ftl_u16 name[__FTL_WPATH]; } i = {0x43, 0, 0, {0}};
  void* h = __ftl_win_open_meta(a, 1, 0x10000);
  if (h != (void*)-1L) {
    i.len = 2 * __k32_GetFullPathNameW(b, __FTL_WPATH, i.name, 0);
    int ok = __k32_SetFileInformationByHandle(h, 22, &i, sizeof i);
    __k32_CloseHandle(h);
    if (ok) return 0;
  }
  if (to != ~0u && (to & 0x10) && !__k32_RemoveDirectoryW(b)) return __ftl_win_fail();
  if (__k32_MoveFileExW(a, b, 1)) return 0;
  unsigned err = __k32_GetLastError(), k = err == 32 && (from & 0x10) ? __k32_GetFullPathNameW(a, __FTL_WPATH, i.name, 0) : 0;
  unsigned kb = k && k < __FTL_WPATH ? __k32_GetFullPathNameW(b, __FTL_WPATH, a, 0) : 0;
  return kb > k && kb < __FTL_WPATH && a[k] == '\\' && !memcmp(a, i.name, 2UL * k) ? -22 : __ftl_win_errno(err);
}
static long __ftl_win_chmod(const __ftl_u16* w, long mode) {
  unsigned a = __k32_GetFileAttributesW(w);
  if (a == ~0u) return __ftl_win_fail();
  if (a & 0x10) return 0;
  return __ftl_win_ok(__k32_SetFileAttributesW(w, mode & 0200 ? (a & ~1u ? a & ~1u : 0x80) : a | 1));
}
long __FTL_NR_fchmodat(long d, long p, long mode, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  long r = __ftl_win_path(d, p, w);
  return r < 0 ? r : __ftl_win_chmod(w, mode);
}
long __FTL_NR_fchmod(long fd, long mode, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  return !f ? -9 : __k32_GetFinalPathNameByHandleW(f->h, w, __FTL_WPATH, 0) ? __ftl_win_chmod(w, mode) : 0;
}
long __FTL_NR_fchown(long fd, long, long, long, long, long) { return __ftl_win_of(fd) ? 0 : -9; }
long __FTL_NR_fchownat(long d, long p, long, long, long, long) { return __FTL_NR_faccessat(d, p, 0, 0, 0, 0); }
long __FTL_NR_utimensat(long d, long p, long times, long flags, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  const struct timespec* t = (const struct timespec*)times;
  long now, f[2];
  struct __ftl_win_fd* of = p ? 0 : __ftl_win_of(d);
  if (!p && !of) return -9;
  __k32_GetSystemTimePreciseAsFileTime(&now);
  for (int i = 0; i < 2; i++) {
    long ns = t ? t[i].tv_nsec : 0x3fffffff;
    if (ns != 0x3fffffff && ns != 0x3ffffffe && (unsigned long)ns > 999999999) return -22;
    f[i] = ns == 0x3fffffff ? now : ns == 0x3ffffffe ? -1 : t[i].tv_sec * 10000000 + ns / 100 + __FTL_WIN_EPOCH;
  }
  long r = p ? __ftl_win_path(d, p, w) : 0;
  if (r < 0) return r;
  if (!p && !__k32_GetFinalPathNameByHandleW(of->h, w, __FTL_WPATH, 0)) return __ftl_win_fail();
  void* h = __ftl_win_open_meta(w, (flags & 0x100) != 0, 0x100);
  if (h == (void*)-1L) return __ftl_win_fail();
  r = __ftl_win_ok(__k32_SetFileTime(h, 0, f[0] == -1 ? 0 : &f[0], f[1] == -1 ? 0 : &f[1]));
  return __k32_CloseHandle(h), r;
}
long __FTL_NR_getdents64(long fd, long p, long n, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  long in[1024], out = 0;
  if (!f) return -9;
  if (f->kind != __FTL_DIR) return -20;
  unsigned room = n / 2 < (long)sizeof in ? (unsigned)(n / 2) & ~7u : (unsigned)sizeof in;
  if (!__k32_GetFileInformationByHandleEx(f->h, f->started ? 10 : 11, in, room))
    return __k32_GetLastError() == 18 ? 0 : __ftl_win_fail();
  f->started = 1;
  for (const char* e = (const char*)in;;) {
    const struct __ftl_win_dir_entry* i = (const struct __ftl_win_dir_entry*)e;
    char* o = (char*)p + out;
    int k = __ftl_win_utf8(i->name, (int)i->name_len / 2, o + 19, (int)(n - out - 20));
    if (k <= 0) return out ? out : -22;
    o[19 + k] = 0;
    unsigned short len = (unsigned short)((20 + k + 7) & ~7);
    ((long*)o)[0] = i->id ? i->id : 1, ((long*)o)[1] = out + len;
    memcpy(o + 16, &len, 2), o[18] = (i->attr & 0x400) && (i->ea == 0xA000000Cu || i->ea == 0xA0000003u) ? 10 : i->attr & 0x10 ? 4 : 8;
    out += len;
    if (!i->next) return out;
    e += i->next;
  }
}
static long __ftl_win_statfs(__ftl_u16* w, long out) {
  unsigned long avail, total, free;
  if (__k32_GetFileAttributesW(w) == ~0u) return __ftl_win_fail();
  if (!__ftl_win_is_dir(w))
    for (unsigned n = __ftl_win_wlen(w); n && w[n - 1] != '\\' && w[n - 1] != ':';) w[--n] = 0;
  if (!__k32_GetDiskFreeSpaceExW(*w ? w : 0, &avail, &total, &free)) return __ftl_win_fail();
  struct statfs* s = (struct statfs*)out;
  memset(s, 0, sizeof *s);
  s->f_type = 0x5346544e, s->f_bsize = s->f_frsize = 4096, s->f_namelen = 255;
  s->f_blocks = total / 4096, s->f_bfree = free / 4096, s->f_bavail = avail / 4096;
  return 0;
}
long __FTL_NR_statfs(long path, long out, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  long r = __ftl_win_path(-100, path, w);
  return r < 0 ? r : __ftl_win_statfs(w, out);
}
long __FTL_NR_fstatfs(long fd, long out, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  return !f ? -9 : __k32_GetFinalPathNameByHandleW(f->h, w, __FTL_WPATH, 0) ? __ftl_win_statfs(w, out) : __ftl_win_fail();
}
long __FTL_NR_dup(long fd, long, long, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  return f ? __ftl_win_new_fd(f->h, f->kind, f->flags, 0) : -9;
}
long __FTL_NR_dup3(long fd, long to, long flags, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (!f || (unsigned long)to >= __FTL_FDS) return -9;
  if (fd == to) return -22;
  struct __ftl_win_fd now = {f->h, f->kind, f->flags, (flags & 02000000) != 0, f->started};
  return __ftl_win_replace(to, &now), to;
}
static void __ftl_win_nonblock(struct __ftl_win_fd* f, int on) {
  unsigned v = on != 0, mode = on ? 1 : 0;
  if (__FTL_IS_SOCKET(f->kind)) __ws2_ioctlsocket((unsigned long)f->h, (int)0x8004667e, &v);
  else if (f->kind == __FTL_PIPE && (f->flags & 3) == 1) __k32_SetNamedPipeHandleState(f->h, &mode, 0, 0);
}
static void __ftl_win_status_flags(struct __ftl_win_fd* f, long flags) {
  void* h = f->h;
  __ftl_win_nonblock(f, (flags & 04000) != 0);
  for (int i = 0; i < __ftl_win_fd_end; i++)
    if (__ftl_win_fds[i].kind && __ftl_win_fds[i].h == h) __ftl_win_fds[i].flags = (__ftl_win_fds[i].flags & ~06000) | (int)(flags & 06000);
}
long __FTL_NR_pipe2(long fds, long flags, long, long, long, long) {
  void *r, *w;
  int* out = (int*)fds;
  if (!__k32_CreatePipe(&r, &w, 0, 65536)) return __ftl_win_fail();
  long a = __ftl_win_new_fd(r, __FTL_PIPE, (int)flags, 0), b = __ftl_win_new_fd(w, __FTL_PIPE, (int)flags | 1, 0);
  if (a < 0 || b < 0) {
    if (a >= 0) __ftl_win_fds[a].kind = 0;
    if (b >= 0) __ftl_win_fds[b].kind = 0;
    return __k32_CloseHandle(r), __k32_CloseHandle(w), -24;
  }
  if (flags & 04000) __ftl_win_nonblock(&__ftl_win_fds[b], 1);
  return out[0] = (int)a, out[1] = (int)b, 0;
}
static long __ftl_win_locked(void* h, int unlock, int exclusive, int wait, unsigned long off, unsigned long end) {
  struct __ftl_win_overlapped o = {0, 0, (long)off, 0};
  unsigned lo = (unsigned)(end - off), hi = (unsigned)((end - off) >> 32);
  int ok = unlock ? __k32_UnlockFileEx(h, 0, lo, hi, &o)
                  : __k32_LockFileEx(h, (exclusive ? 2u : 0u) | (wait ? 0u : 1u), 0, lo, hi, &o);
  return ok || unlock ? 0 : __ftl_win_fail();
}
static long __ftl_win_hold(void* h, const unsigned long* file, int exclusive, int wait, unsigned long off, unsigned long end) {
  int i = 0;
  if (off >= end) return 0;
  while (i < __FTL_LOCKS && !__sync_bool_compare_and_swap(&__ftl_win_locks[i].h, (void*)0, h)) i++;
  if (i == __FTL_LOCKS) return -37;
  long r = __ftl_win_locked(h, 0, exclusive, wait, off, end);
  if (r) return __ftl_win_locks[i].h = 0, r;
  __ftl_win_locks[i].file[0] = file[0], __ftl_win_locks[i].file[1] = file[1], __ftl_win_locks[i].exclusive = exclusive;
  return __ftl_win_locks[i].off = off, __ftl_win_locks[i].end = end, 0;
}
static int __ftl_win_holds(int i, const unsigned long* file, unsigned long off, unsigned long end) {
  return __ftl_win_locks[i].h && __ftl_win_locks[i].off < end && __ftl_win_locks[i].end > off
      && __ftl_win_locks[i].file[0] == file[0] && __ftl_win_locks[i].file[1] == file[1];
}
static long __ftl_win_range(void* h, const unsigned long* file, int type, int wait, unsigned long off, unsigned long end) {
  struct { void* h; int exclusive; unsigned long off, end; } was[__FTL_LOCKS];
  int n = 0;
  for (int i = 0; i < __FTL_LOCKS; i++) {
    if (!__ftl_win_holds(i, file, off, end)) continue;
    was[n].h = __ftl_win_locks[i].h, was[n].exclusive = __ftl_win_locks[i].exclusive;
    was[n].off = __ftl_win_locks[i].off, was[n].end = __ftl_win_locks[i].end;
    if (type != 2 && was[n].off == off && was[n].end == end) {
      if (was[n].exclusive == type) return 0;
      if (!type && !__ftl_win_locked(was[n].h, 0, 0, 0, off, end))
        return __ftl_win_locks[i].exclusive = 0, __ftl_win_locked(was[n].h, 1, 0, 0, off, end);
    }
    __ftl_win_locked(was[n].h, 1, 0, 0, was[n].off, was[n].end), n++;
    __ftl_win_locks[i].off = __ftl_win_locks[i].end = 0, __ftl_win_locks[i].h = 0;
  }
  long r = type == 2 ? 0 : __ftl_win_hold(h, file, type == 1, wait, off, end);
  for (int i = 0; i < n; i++)
    if (r) __ftl_win_hold(was[i].h, file, was[i].exclusive, 0, was[i].off, was[i].end);
    else {
      __ftl_win_hold(was[i].h, file, was[i].exclusive, 0, was[i].off, off);
      __ftl_win_hold(was[i].h, file, was[i].exclusive, 0, end, was[i].end);
    }
  return r;
}
long __FTL_NR_flock(long fd, long op, long, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (!f) return -9;
  if ((op & ~4) != 1 && (op & ~4) != 2 && (op & ~4) != 8) return -22;
  unsigned long at = 1UL << 62;
  __ftl_win_locked(f->h, 1, 0, 0, at, at + 1);
  return op & 8 ? 0 : __ftl_win_locked(f->h, 0, (op & 2) != 0, !(op & 4), at, at + 1);
}
long __FTL_NR_fcntl(long fd, long cmd, long arg, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  struct flock* l = (struct flock*)arg;
  if (!f) return -9;
  switch (cmd) {
    case 0: case 1030:
      return (unsigned long)arg >= __FTL_FDS ? -22 : __ftl_win_new_fd(f->h, f->kind, f->flags | (cmd ? 02000000 : 0), arg);
    case 1: return f->cloexec;
    case 2: return f->cloexec = (int)arg & 1, 0;
    case 3: return f->flags & ~01700 & 07777777777L;
    case 4: return __ftl_win_status_flags(f, arg), 0;
    case 5: case 6: case 7: {
      long base = l->l_whence == 1 ? __FTL_NR_lseek(fd, 0, 1, 0, 0, 0) : 0;
      if (l->l_whence == 2 && !__k32_GetFileSizeEx(f->h, &base)) return __ftl_win_fail();
      base += l->l_start;
      if (base < 0 || (unsigned)l->l_type > 2 || base + l->l_len < 0) return -22;
      unsigned long off = (unsigned long)(l->l_len < 0 ? base + l->l_len : base), end = (unsigned long)(l->l_len > 0 ? base + l->l_len : l->l_len ? base : 1L << 62);
      struct __ftl_win_file_info info;
      if (!__k32_GetFileInformationByHandle(f->h, &info)) return __ftl_win_fail();
      unsigned long file[2] = {info.volume, (unsigned long)info.index_hi << 32 | info.index_lo};
      if (cmd != 5) return __ftl_win_range(f->h, file, l->l_type, cmd == 7, off, end);
      for (int i = 0; i < __FTL_LOCKS; i++)
        if (__ftl_win_holds(i, file, off, end)) return l->l_type = 2, 0;
      l->l_pid = -1;
      for (int kind = l->l_type; kind >= 0; kind--)
        if (__ftl_win_locked(f->h, 0, kind, 0, off, end) == 0)
          return __ftl_win_locked(f->h, 1, 0, 0, off, end), l->l_type = kind == l->l_type ? 2 : 0, 0;
      return l->l_type = 1, 0;
    }
  }
  return -22;
}
long __FTL_NR_chdir(long p, long, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  long r = __ftl_win_path(-100, p, w);
  if (r < 0) return r;
  if (__k32_GetFileAttributesW(w) != ~0u && !__ftl_win_is_dir(w)) return -20;
  return __ftl_win_ok(__k32_SetCurrentDirectoryW(w));
}
long __FTL_NR_fchdir(long fd, long, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  if (!f) return -9;
  if (f->kind != __FTL_DIR) return -20;
  return __ftl_win_ok(__k32_GetFinalPathNameByHandleW(f->h, w, __FTL_WPATH, 0) && __k32_SetCurrentDirectoryW(w + 4));
}
long __FTL_NR_getcwd(long p, long n, long, long, long, long) {
  __ftl_u16 w[__FTL_WPATH];
  if (!__k32_GetCurrentDirectoryW(__FTL_WPATH, w)) return __ftl_win_fail();
  long r = __ftl_win_path_out(w, (char*)p, n);
  return r < 0 ? r : r + 1;
}
long __FTL_NR_umask(long m, long, long, long, long, long) { long old = __ftl_win_umask; return __ftl_win_umask = (int)m & 0777, old; }
char* realpath(const char* path, char* out) {
  __ftl_u16 w[__FTL_WPATH];
  char b[4096];
  long r = path ? __ftl_win_path(-100, (long)path, w) : -22;
  void* h = r < 0 ? 0 : __ftl_win_open_meta(w, 0, 0x80);
  if (h == (void*)-1L) r = __ftl_win_path_fail(w);
  else if (h) r = __k32_GetFinalPathNameByHandleW(h, w, __FTL_WPATH, 0) ? __ftl_win_path_out(w, b, sizeof b) : __ftl_win_fail(), __k32_CloseHandle(h);
  if (r < 0) return errno = (int)-r, (char*)0;
  if (!out && !(out = (char*)malloc((unsigned long)r + 1))) return 0;
  return (char*)memcpy(out, b, (unsigned long)r + 1);
}

static int __ftl_win_input_mode(void* h, unsigned* k, int set) {
  unsigned m;
  if (!__k32_GetConsoleMode(h, &m)) return 0;
  if (set) return __ftl_win_keeps_cr = !(k[0] & 0400), __k32_SetConsoleMode(h, (m & ~0x207u) | (k[3] & 1 ? 1 : 0) | (k[3] & 2 ? (k[3] & 8 ? 6 : 2) : 0x200));
  k[3] = (m & 1 ? 1 : 0) | (m & 2 ? 2 : 0) | (m & 4 ? 8 : 0);
  return 1;
}
long __FTL_NR_ioctl(long fd, long req, long arg, long, long, long) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  struct __ftl_win_screen s;
  if (!f) return -9;
  if (req == 0x5421) return __ftl_win_status_flags(f, (f->flags & 02000) | (*(int*)arg ? 04000 : 0)), 0;
  if (req == 0x541B) {
    unsigned n = 0;
    if (__FTL_IS_SOCKET(f->kind)) return __ws2_ioctlsocket((unsigned long)f->h, 0x4004667f, (unsigned*)arg) ? __ftl_win_errno((unsigned)__ws2_WSAGetLastError()) : 0;
    if (f->kind == __FTL_FILE) {
      long size = 0;
      __k32_GetFileSizeEx(f->h, &size);
      return *(int*)arg = (int)(size - __FTL_NR_lseek(fd, 0, 1, 0, 0, 0)), 0;
    }
    if (f->kind == __FTL_PIPE) return __k32_PeekNamedPipe(f->h, 0, 0, 0, &n, 0), *(unsigned*)arg = n, 0;
  }
  if (f->kind != __FTL_CONSOLE) return -25;
  switch (req) {
    case 0x5401:
      memset((void*)arg, 0, 36);
      ((unsigned*)arg)[0] = __ftl_win_keeps_cr ? 0 : 0400, ((unsigned*)arg)[1] = 5, ((unsigned*)arg)[2] = 0277, ((unsigned*)arg)[3] = 013;
      return __ftl_win_input_mode(f->h, (unsigned*)arg, 0), 0;
    case 0x5402: case 0x5403: case 0x5404: return __ftl_win_input_mode(f->h, (unsigned*)arg, 1), 0;
    case 0x5413:
      if (!__k32_GetConsoleScreenBufferInfo(f->h, &s) && !__k32_GetConsoleScreenBufferInfo(__k32_GetStdHandle((unsigned)-11), &s)) return -25;
      ((unsigned short*)arg)[0] = (unsigned short)(s.window[3] - s.window[1] + 1), ((unsigned short*)arg)[1] = (unsigned short)(s.window[2] - s.window[0] + 1);
      return ((unsigned*)arg)[1] = 0, 0;
    case 0x540F: return *(int*)arg = (int)__k32_GetCurrentProcessId(), 0;
    case 0x5409: case 0x540B: return 0;
  }
  return -22;
}
int ttyname_r(int fd, char* buf, unsigned long n) { return !isatty(fd) ? errno : n < 9 ? 34 : (memcpy(buf, "/dev/tty", 9), 0); }

static unsigned __ftl_win_prot(long p) { return p & 4 ? (p & 2 ? 0x40u : p & 1 ? 0x20u : 0x10u) : p & 2 ? 4u : p & 1 ? 2u : 1u; }
#define __FTL_LAZY 4096
static struct { unsigned long lo, hi, next, step; } __ftl_win_lazies[__FTL_LAZY];
static int __ftl_win_lazy_lock;
static int __ftl_win_shares;
static int __ftl_win_commit(unsigned long a) {
  for (int i = 0; i < __ftl_win_lazy && i < __FTL_LAZY; i++) {
    if (a < __ftl_win_lazies[i].lo || a >= __ftl_win_lazies[i].hi) continue;
    struct __ftl_win_region r;
    if (!__k32_VirtualQuery((void*)a, &r, sizeof r)) return 0;
    if (r.state != 0x2000) return r.state == 0x1000 && (r.prot & 0xCC);
    unsigned long from = a & ~65535UL, end = (unsigned long)r.base + r.size, step = 65536;
    if (from == __ftl_win_lazies[i].next) step = __ftl_win_lazies[i].step < 1UL << 22 ? 2 * __ftl_win_lazies[i].step : 1UL << 22;
    if (from < (unsigned long)r.base) from = (unsigned long)r.base;
    if (from < __ftl_win_lazies[i].lo) from = __ftl_win_lazies[i].lo;
    if (end > __ftl_win_lazies[i].hi) end = __ftl_win_lazies[i].hi;
    if (end > from + step) end = from + step;
    __ftl_win_lazies[i].next = end, __ftl_win_lazies[i].step = step;
    return __k32_VirtualAlloc((void*)from, end - from, 0x1000, 4) != 0;
  }
  return 0;
}
static long __ftl_win_each(unsigned long a, unsigned long n, long (*f)(struct __ftl_win_region*, unsigned long, unsigned long, long), long arg) {
  unsigned long end = a + ((n + 4095) & ~4095UL);
  while (a < end) {
    struct __ftl_win_region r;
    if (!__k32_VirtualQuery((void*)a, &r, sizeof r)) return -22;
    unsigned long to = (unsigned long)r.base + r.size;
    if (to > end) to = end;
    long e = f(&r, a, to, arg);
    if (e) return e;
    a = to;
  }
  return 0;
}
static long __ftl_win_unlazy(unsigned long a, unsigned long end) {
  long r = 0;
  __ftl_spin_lock(&__ftl_win_lazy_lock);
  for (int i = 0; i < __ftl_win_lazy && i < __FTL_LAZY; i++) {
    unsigned long lo = __ftl_win_lazies[i].lo, hi = __ftl_win_lazies[i].hi;
    if (hi <= lo || hi <= a || lo >= end) continue;
    if (lo >= a) {
      __ftl_win_lazies[i].lo = end;
      continue;
    }
    if (hi > end) {
      int j = 0;
      while (j < __FTL_LAZY && __ftl_win_lazies[j].hi > __ftl_win_lazies[j].lo) j++;
      if (j == __FTL_LAZY) {
        r = -12;
        break;
      }
      __ftl_win_lazies[j].hi = 0, __ftl_win_lazies[j].lo = end, __ftl_win_lazies[j].next = 0, __ftl_win_lazies[j].hi = hi;
      if (__ftl_win_lazy <= j) __ftl_win_lazy = j + 1;
    }
    __ftl_win_lazies[i].hi = a;
  }
  __ftl_spin_unlock(&__ftl_win_lazy_lock);
  return r;
}
long __FTL_NR_munmap(long a, long n, long, long, long, long) {
  if ((a & 4095) || n <= 0) return -22;
  unsigned long end = (unsigned long)a + (((unsigned long)n + 4095) & ~4095UL);
  __ftl_win_unlazy((unsigned long)a, end);
  for (unsigned long at = (unsigned long)a; at < end;) {
    struct __ftl_win_region r, s;
    if (!__k32_VirtualQuery((void*)at, &r, sizeof r)) return -22;
    unsigned long whole = (unsigned long)r.allocation, to = (unsigned long)r.base + r.size;
    if (r.state != 0x10000 && (whole == at || r.type == 0x40000)) {
      while (__k32_VirtualQuery((void*)to, &s, sizeof s) && s.state != 0x10000 && (unsigned long)s.allocation == whole) to = (unsigned long)s.base + s.size;
      if (r.type == 0x40000) __k32_UnmapViewOfFile((void*)whole);
      else if (to <= end) __k32_VirtualFree((void*)at, 0, 0x8000);
      else __k32_VirtualFree((void*)at, end - at, 0x4000);
    } else if (r.state == 0x1000) __k32_VirtualFree((void*)at, (to < end ? to : end) - at, 0x4000);
    at = to;
  }
  return 0;
}
static long __ftl_win_protect(struct __ftl_win_region* r, unsigned long a, unsigned long to, long prot) {
  unsigned old;
  if (r->state == 0x10000) return -12;
  if (r->state == 0x2000) return !prot || __k32_VirtualAlloc((void*)a, to - a, 0x1000, __ftl_win_prot(prot)) ? 0 : __ftl_win_fail();
  unsigned p = __ftl_win_prot(prot);
  if (r->type == 0x40000 && (r->alloc_prot & 0x88) && (p == 4 || p == 0x40)) p *= 2;
  return __ftl_win_ok(__k32_VirtualProtect((void*)a, to - a, p, &old));
}
long __FTL_NR_mprotect(long a, long n, long prot, long, long, long) {
  if (!(a & 4095) && !prot && n > 0 && __ftl_win_lazy) {
    long e = __ftl_win_unlazy((unsigned long)a, (unsigned long)a + (((unsigned long)n + 4095) & ~4095UL));
    if (e) return e;
  }
  return a & 4095 ? -22 : __ftl_win_each((unsigned long)a, (unsigned long)n, __ftl_win_protect, prot);
}
static long __ftl_win_map_file(long a, long n, long prot, long flags, long fd, long off) {
  struct __ftl_win_fd* f = __ftl_win_of(fd);
  int shared = (flags & 0xf) != 2, write = (prot & 2) != 0;
  long size, base = off & -65536L;
  if (!f) return -9;
  if (f->kind != __FTL_FILE) return -19;
  if (shared && write && (f->flags & 3) != 2) return -13;
  if (!__k32_GetFileSizeEx(f->h, &size)) return __ftl_win_fail();
  if (!(flags & 0x10) && off < size && (shared || off == base)) {
    unsigned x = prot & 4 ? 0x10u : 1u, page = shared && write ? 4 : write ? 8 : 2;
    void* m = __k32_CreateFileMappingW(f->h, 0, page * x, 0, 0, 0);
    if (m) {
      unsigned long len = (unsigned long)(off + n) >= (unsigned long)size ? 0 : (unsigned long)(off - base + n);
      char* p = (char*)__k32_MapViewOfFile(m, (shared && write ? 6u : write ? 1u : 4u) | (x > 1 ? 0x20u : 0), (unsigned)(base >> 32), (unsigned)base, len);
      __k32_CloseHandle(m);
      if (p) return __ftl_win_shares |= shared, (long)p + (off - base);
    }
    if (shared) return __ftl_win_fail();
  }
  if (shared) return off >= size ? -6 : -22;
  long r = __FTL_NR_mmap(a, n, 3, (flags & 0x10) | 0x22, -1, 0);
  if (r < 0 && r > -4096) return r;
  for (long at = 0; at < n;) {
    long k = __ftl_win_read(fd, r + at, n - at, off + at);
    if (k <= 0) break;
    at += k;
  }
  if (prot != 3) __FTL_NR_mprotect(r, n, prot, 0, 0, 0);
  return r;
}
long __FTL_NR_mmap(long a, long n, long prot, long flags, long fd, long off) {
  if (n <= 0 || (off & 4095)) return -22;
  if (!(flags & 0x20)) return __ftl_win_map_file(a, n, prot, flags, fd, off);
  unsigned long size = ((unsigned long)n + 4095) & ~4095UL;
  int fixed = (flags & 0x100010) != 0, lazy = prot && ((flags & 0x4000) || size >= 1UL << 28);
  if (fixed) {
    struct __ftl_win_region r;
    if ((a & 4095) || !__k32_VirtualQuery((void*)a, &r, sizeof r)) return -22;
    if (r.state != 0x10000) {
      if (flags & 0x100000) return -17;
      if (r.type == 0x40000) return -22;
      __k32_VirtualFree((void*)a, size, 0x4000);
      if (!prot) return a;
      return __k32_VirtualAlloc((void*)a, size, 0x1000, __ftl_win_prot(prot)) ? a : __ftl_win_fail();
    }
  }
  if (size > 1UL << 32 && prot && !(flags & 0x4000)) {
    struct __ftl_win_memory m = {sizeof m};
    if (__k32_GlobalMemoryStatusEx(&m) && size > m.page_total) return -12;
  }
  if (lazy) {
    __ftl_spin_lock(&__ftl_win_lazy_lock);
    int i = 0;
    while (i < __FTL_LAZY && __ftl_win_lazies[i].hi > __ftl_win_lazies[i].lo) i++;
    char* p = i < __FTL_LAZY ? (char*)__k32_VirtualAlloc(fixed ? (void*)a : 0, size, 0x2000, 4) : 0;
    if (p) {
      __ftl_win_lazies[i].lo = (unsigned long)p, __ftl_win_lazies[i].hi = (unsigned long)p + size, __ftl_win_lazies[i].next = 0;
      if (__ftl_win_lazy <= i) __ftl_win_lazy = i + 1;
    }
    __ftl_spin_unlock(&__ftl_win_lazy_lock);
    if (p) return (long)p;
  }
  void* p = __k32_VirtualAlloc(fixed ? (void*)a : 0, size, prot ? 0x3000 : 0x2000, __ftl_win_prot(prot));
  return p ? (long)p : __ftl_win_fail();
}
long __FTL_NR_mlock(long a, long n, long, long, long, long) { return __k32_VirtualLock((void*)a, (unsigned long)n) ? 0 : -12; }
long __FTL_NR_munlock(long a, long n, long, long, long, long) { return __k32_VirtualUnlock((void*)a, (unsigned long)n), 0; }
long __FTL_NR_msync(long a, long n, long, long, long, long) {
  struct __ftl_win_region r;
  if ((a & 4095) || !__k32_VirtualQuery((void*)a, &r, sizeof r) || r.state == 0x10000) return -12;
  return r.type == 0x40000 ? __ftl_win_ok(__k32_FlushViewOfFile((void*)a, (unsigned long)n)) : 0;
}
static long __ftl_win_renew(struct __ftl_win_region* r, unsigned long a, unsigned long to, long) {
  if (r->state != 0x1000 || r->type != 0x20000) return 0;
  __k32_VirtualFree((void*)a, to - a, 0x4000);
  return __k32_VirtualAlloc((void*)a, to - a, 0x1000, r->prot) ? 0 : __ftl_win_fail();
}
long __FTL_NR_madvise(long a, long n, long advice, long, long, long) {
  if (a & 4095) return -22;
  return advice == 4 && n > 0 ? __ftl_win_each((unsigned long)a, (unsigned long)n, __ftl_win_renew, 0) : 0;
}
long __FTL_NR_mremap(long a, long old, long n, long flags, long, long) {
  long have = (old + 4095) & -4096L, want = (n + 4095) & -4096L;
  if (want < have) __FTL_NR_munmap(a + want, have - want, 0, 0, 0, 0);
  if (want <= have) return a;
  if (!(flags & 1)) return -12;
  long r = __FTL_NR_mmap(0, want, 3, 0x22, -1, 0);
  if (r < 0 && r > -4096) return r;
  memcpy((void*)r, (void*)a, (unsigned long)old);
  __FTL_NR_munmap(a, have, 0, 0, 0, 0);
  return r;
}

static long __ftl_win_ticks;
static long __ftl_win_monotonic(void) {
  long c;
  if (!__ftl_win_ticks) __k32_QueryPerformanceFrequency(&__ftl_win_ticks);
  __k32_QueryPerformanceCounter(&c);
  return c / __ftl_win_ticks * 1000000000 + c % __ftl_win_ticks * 1000000000 / __ftl_win_ticks;
}
static unsigned __ftl_win_main_id;
static long __ftl_win_cpu_time(void* thread, long* user, long* kernel) {
  long t[4] = {0, 0, 0, 0};
  if (thread) __k32_GetThreadTimes(thread, &t[0], &t[1], &t[2], &t[3]);
  else __k32_GetProcessTimes(__k32_GetCurrentProcess(), &t[0], &t[1], &t[2], &t[3]);
  if (user) *user = t[3], *kernel = t[2];
  return t[2] + t[3];
}
long __ftl_clock_gettime(long id, long* ts) {
  long t = 0;
  switch ((int)id) {
    case 0: case 5: case 11: __k32_GetSystemTimePreciseAsFileTime(&t), t = (t - __FTL_WIN_EPOCH) * 100; break;
    case 1: case 4: case 6: case 7: t = __ftl_win_monotonic(); break;
    case 2: case -6: t = __ftl_win_cpu_time(0, 0, 0) * 100; break;
    default: {
      unsigned tid = id < 0 ? ~(unsigned)((int)id >> 3) : 0;
      void* h = tid ? __k32_OpenThread(0x800, 0, tid == __k32_GetCurrentProcessId() ? __ftl_win_main_id : tid) : 0;
      if ((id >= 0 && id != 3) || (tid && !h)) return -22;
      t = __ftl_win_cpu_time(h ? h : __k32_GetCurrentThread(), 0, 0) * 100;
      if (h) __k32_CloseHandle(h);
    }
  }
  ts[0] = t / 1000000000, ts[1] = t % 1000000000;
  return 0;
}
long __FTL_NR_clock_gettime(long id, long ts, long, long, long, long) { return __ftl_clock_gettime(id, (long*)ts); }
long __FTL_NR_clock_getres(long id, long ts, long, long, long, long) {
  if (id > 7 && id != 11) return -22;
  if (ts) ((long*)ts)[0] = 0, ((long*)ts)[1] = 100;
  return 0;
}
static long __ftl_win_sleep(long ns);
long __FTL_NR_nanosleep(long req, long rem, long, long, long, long) {
  const long* t = (const long*)req;
  if ((unsigned long)t[1] > 999999999 || t[0] < 0) return -22;
  long end = __ftl_win_monotonic() + t[0] * 1000000000 + t[1], r = __ftl_win_sleep(t[0] > 9000000000 ? 9000000000000000000 : t[0] * 1000000000 + t[1]);
  long left = end - __ftl_win_monotonic();
  if (r < 0 && rem) left = left > 0 ? left : 0, ((long*)rem)[0] = left / 1000000000, ((long*)rem)[1] = left % 1000000000;
  return r;
}
long __FTL_NR_clock_nanosleep(long id, long flags, long t, long rem, long, long) {
  const long* at = (const long*)t;
  long now[2];
  if (!(flags & 1)) return __FTL_NR_nanosleep(t, rem, 0, 0, 0, 0);
  if ((unsigned long)at[1] > 999999999 || at[0] < 0) return -22;
  for (;;) {
    long r = __ftl_clock_gettime(id, now), d = (at[0] - now[0]) * 1000000000 + at[1] - now[1];
    if (r < 0 || d <= 0) return r;
    if ((r = __ftl_win_sleep(d)) < 0) return r;
  }
}
long __FTL_NR_gettimeofday(long tv, long tz, long, long, long, long) {
  long ts[2];
  __ftl_clock_gettime(0, ts);
  if (tv) ((long*)tv)[0] = ts[0], ((long*)tv)[1] = ts[1] / 1000;
  if (tz) *(long*)tz = 0;
  return 0;
}
long __FTL_NR_times(long t, long, long, long, long, long) {
  long u, k;
  __ftl_win_cpu_time(0, &u, &k);
  if (t) ((long*)t)[0] = u / 100000, ((long*)t)[1] = k / 100000, ((long*)t)[2] = ((long*)t)[3] = 0;
  return __ftl_win_monotonic() / 10000000;
}

struct __ftl_win_action { unsigned long handler, flags, restorer, mask; };
static struct __ftl_win_action __ftl_win_actions[65];
static __thread unsigned long __ftl_win_mask;
static unsigned long __ftl_win_main_mask;
static unsigned long __ftl_win_pending;
static int __ftl_win_sig_lock;
static int __ftl_win_waiting;
static int __ftl_win_restart;
int __ftl_win_caught;
static struct { unsigned tid; int sig; } __ftl_win_directed[64];
static void* __ftl_win_sig_event;
static unsigned __ftl_win_code_page;
static char* __ftl_win_main_stack;
static int __ftl_win_is_main(void) { return __k32_GetCurrentThreadId() == __ftl_win_main_id; }
static void __ftl_win_set_mask(unsigned long m) {
  __ftl_win_mask = m & ~(1UL << 8 | 1UL << 18);
  if (__ftl_win_is_main()) __ftl_win_main_mask = __ftl_win_mask;
}
static void __ftl_win_console_back(void) {
  if (__ftl_win_code_page) __k32_SetConsoleOutputCP(__ftl_win_code_page);
}
static unsigned __ftl_win_sig_code(int sig) {
  return sig == 11 ? 0xC0000005u : sig == 8 ? 0xC0000094u : sig == 4 ? 0xC000001Du : sig == 2 ? 0xC000013Au : 0xC0F70080u + (unsigned)sig;
}
static void __ftl_win_die(int sig) { __ftl_win_console_back(), __k32_TerminateProcess(__k32_GetCurrentProcess(), __ftl_win_sig_code(sig)); }
static int __ftl_win_ignored(int sig) {
  unsigned long h = __ftl_win_actions[sig].handler;
  return h == 1 || (!h && (sig == 17 || sig == 18 || sig == 23 || sig == 28));
}
long __ftl_sig_tramp(long) { return 2; }
static int __ftl_win_run(int sig, siginfo_t* info, void* uc) {
  struct __ftl_win_action a = __ftl_win_actions[sig];
  siginfo_t own;
  long none[128];
  if (__ftl_win_ignored(sig)) return 0;
  if (!a.handler) return __ftl_win_die(sig), 0;
  if (!info) memset(&own, 0, sizeof own), own.si_signo = sig, own.si_pid = (int)__k32_GetCurrentProcessId(), own.si_uid = 1000, info = &own;
  if (!uc) memset(none, 0, sizeof none), uc = none;
  if (a.flags & 0x80000000UL) __ftl_win_actions[sig].handler = 0;
  unsigned long was = __ftl_win_mask;
  __ftl_win_set_mask(was | a.mask | (a.flags & 0x40000000UL ? 0 : 1UL << (sig - 1)));
  __ftl_sig_dispatch(sig, info, uc);
  __ftl_win_set_mask(was);
  __ftl_win_restart = (a.flags & 0x10000000UL) != 0;
  return 1;
}
static int __ftl_win_ours(unsigned long pc) { return pc - 0x400000 < *(unsigned*)(0x400000UL + *(unsigned*)0x40003CUL + 24 + 56); }
static int __ftl_win_take(unsigned long set) {
  unsigned me = __k32_GetCurrentThreadId();
  __ftl_spin_lock(&__ftl_win_sig_lock);
  unsigned long p = __ftl_win_pending & set & (me == __ftl_win_main_id ? ~0UL : __ftl_win_main_mask);
  int sig = p ? __builtin_ctzl(p) + 1 : 0;
  if (sig) __ftl_win_pending &= ~(1UL << (sig - 1));
  for (int i = 0; i < 64 && !sig; i++)
    if (__ftl_win_directed[i].tid == me && (set >> (__ftl_win_directed[i].sig - 1) & 1)) sig = __ftl_win_directed[i].sig, __ftl_win_directed[i].tid = 0;
  __ftl_spin_unlock(&__ftl_win_sig_lock);
  return sig;
}
static int __ftl_win_deliver(void) {
  int ran = 0;
  for (int sig; (sig = __ftl_win_take(~__ftl_win_mask));) ran |= __ftl_win_run(sig, 0, 0);
  return ran;
}
__attribute__((noinline)) long __ftl_host_interrupt(long) { return __ftl_win_deliver(); }
long __ftl_host_entry(long which);
static void __ftl_win_poke(unsigned tid) {
  void* h = __k32_OpenThread(0x1A, 0, tid);
  _Alignas(16) unsigned long c[154];
  for (int done = !h, i = 0; !done && i < 100; i++) {
    if (tid == __ftl_win_main_id && __FTL_LOAD4(&__ftl_win_waiting)) { __k32_SetEvent(__ftl_win_sig_event); break; }
    if (__k32_SuspendThread(h) == ~0u) break;
    c[6] = 0x100001;
    if (__k32_GetThreadContext(h, c) && __ftl_win_ours(c[31]) && (c[19] & 4095) >= 8 && !__FTL_LOAD4(&__ftl_win_sig_lock)
        && !__FTL_LOAD4(&__ftl_win_fd_lock) && !__FTL_LOAD4(&__ftl_win_lazy_lock) && !__FTL_LOAD4(&__ftl_win_child_lock)) {
      *(unsigned long*)(c[19] -= 8) = c[31], c[31] = (unsigned long)__ftl_host_entry(4);
      done = __k32_SetThreadContext(h, c);
    }
    __k32_ResumeThread(h);
    if (!done) __k32_Sleep(1);
  }
  if (h) __k32_CloseHandle(h);
}
static void __ftl_win_arrive(int sig) {
  if (__ftl_win_ignored(sig)) return;
  int blocked = (int)(__ftl_win_main_mask >> (sig - 1) & 1);
  if (!blocked && !__ftl_win_actions[sig].handler) __ftl_win_die(sig);
  if (!blocked && __ftl_win_is_main()) { __ftl_win_run(sig, 0, 0); return; }
  __ftl_spin_lock(&__ftl_win_sig_lock);
  __ftl_win_pending |= 1UL << (sig - 1);
  __ftl_spin_unlock(&__ftl_win_sig_lock);
  __k32_SetEvent(__ftl_win_sig_event);
  if (__builtin_ftl_written(__ftl_win_caught) && !blocked) __ftl_win_poke(__ftl_win_main_id);
}
static long __ftl_win_wait(unsigned n, void* const* h, unsigned ms, unsigned long for_signals) {
  void* all[65];
  int here = __ftl_win_is_main();
  if (n > 63) n = 63;
  memcpy(all, h, n * sizeof *h);
  all[n] = __ftl_win_sig_event;
  for (;;) {
    if (here) {
      __ftl_spin_lock(&__ftl_win_sig_lock);
      __ftl_win_waiting = 1;
      __ftl_spin_unlock(&__ftl_win_sig_lock);
    }
    int now = here && (__ftl_win_pending & (~__ftl_win_mask | for_signals));
    unsigned r = now ? n : __k32_WaitForMultipleObjects(n + (here ? 1 : 0), all, 0, ms);
    if (here) {
      __ftl_spin_lock(&__ftl_win_sig_lock);
      __ftl_win_waiting = 0;
      __ftl_spin_unlock(&__ftl_win_sig_lock);
      if (__ftl_win_pending & for_signals) return -4;
    }
    if (__ftl_win_deliver()) return -4;
    if (r < n) return (long)r;
    if (r == 0x102) return -110;
    if (r != n) return __ftl_win_fail();
  }
}
static long __ftl_win_sleep(long ns) {
  long due = -(ns / 100 + (ns % 100 != 0));
  void* t = __k32_CreateWaitableTimerExW(0, 0, 2, 0x1F0003);
  if (!t) t = __k32_CreateWaitableTimerExW(0, 0, 0, 0x1F0003);
  if (!t) return __ftl_win_fail();
  if (ns <= 0) due = -1;
  __k32_SetWaitableTimer(t, &due, 0, 0, 0, 0);
  long r = __ftl_win_wait(1, &t, __FTL_WAIT_FOREVER, 0);
  return __k32_CloseHandle(t), r < 0 ? r : 0;
}
long __FTL_NR_rt_sigprocmask(long how, long set, long old, long, long, long) {
  unsigned long was = __ftl_win_mask;
  if (set) {
    unsigned long m = *(unsigned long*)set;
    if ((unsigned long)how > 2) return -22;
    __ftl_win_set_mask(how == 0 ? was | m : how == 1 ? was & ~m : m);
    __ftl_win_deliver();
  }
  if (old) *(unsigned long*)old = was;
  return 0;
}
long __FTL_NR_rt_sigaction(long sig, long act, long old, long, long, long) {
  if (sig < 1 || sig > 64 || (act && (sig == 9 || sig == 19))) return -22;
  struct __ftl_win_action was = __ftl_win_actions[sig];
  if (act) {
    memcpy(&__ftl_win_actions[sig], (void*)act, sizeof was);
    __ftl_win_actions[sig].flags &= ~0x04000000UL;
    static int console;
    if ((sig == 1 || sig == 2 || sig == 3 || sig == 15) && !console) console = 1, __k32_SetConsoleCtrlHandler(__ftl_host_entry(2), 1);
  }
  if (old) memcpy((void*)old, &was, sizeof was);
  return 0;
}
long __FTL_NR_rt_sigpending(long set, long, long, long, long, long) { return *(unsigned long*)set = __ftl_win_pending, 0; }
long __FTL_NR_rt_sigsuspend(long set, long, long, long, long, long) {
  unsigned long was = __ftl_win_mask;
  __ftl_win_set_mask(*(unsigned long*)set);
  while (__ftl_win_wait(0, 0, __ftl_win_is_main() ? __FTL_WAIT_FOREVER : 100, 0) != -4) {}
  __ftl_win_set_mask(was);
  return -4;
}
long __FTL_NR_rt_sigtimedwait(long set, long info, long ts, long, long, long) {
  unsigned long s = *(unsigned long*)set;
  long end = ts ? __ftl_win_monotonic() + ((long*)ts)[0] * 1000000000 + ((long*)ts)[1] : 0;
  for (;;) {
    int sig = __ftl_win_take(s);
    if (sig) {
      if (info) memset((void*)info, 0, sizeof(siginfo_t)), ((siginfo_t*)info)->si_signo = sig;
      return sig;
    }
    long left = ts ? end - __ftl_win_monotonic() : 0;
    if (ts && left <= 0) return -11;
    long ms = ts ? left / 1000000 + 1 : 100;
    if (__ftl_win_is_main()) {
      if (__ftl_win_wait(0, 0, ts ? (unsigned)ms : __FTL_WAIT_FOREVER, s) == -4 && !(__ftl_win_pending & s)) return -4;
    } else __k32_Sleep(ms < 10 ? (unsigned)ms : 10);
  }
}
long __FTL_NR_sigaltstack(long ss, long old, long, long, long, long) {
  static __thread stack_t own;
  if (old) memcpy((void*)old, &own, sizeof own), ((stack_t*)old)->ss_flags = own.ss_sp ? 0 : 2;
  if (ss) {
    if (!(((stack_t*)ss)->ss_flags & 2) && ((stack_t*)ss)->ss_size < 2048) return -12;
    memcpy(&own, (void*)ss, sizeof own);
    if (own.ss_flags & 2) own.ss_sp = 0;
  }
  return 0;
}
__attribute__((noinline)) void __ftl_host_sigmask(long* env) { __FTL_NR_rt_sigprocmask(0, 0, (long)&env[__FTL_SIGJMP_SAVE + 1], 0, 0, 0); }
__attribute__((noinline)) int sigsetjmp(long* env, int savemask) {
  int never = (int)__k32_GetCurrentProcessId();
  if (never == -1) __ftl_host_sigmask(env);
  return never & 0;
}
__attribute__((noinline)) long __ftl_host_fault(long p) {
  static const unsigned char order[18] = {23, 24, 25, 26, 27, 28, 29, 30, 22, 21, 20, 18, 17, 15, 16, 19, 31, 0};
  struct __ftl_win_record* e = *(struct __ftl_win_record**)p;
  unsigned long* c = ((unsigned long**)p)[1];
  int sig = 0, code = 1;
  switch (e->code) {
    case 0xC0000005u:
      if (__ftl_win_lazy && e->n > 1 && __ftl_win_commit(e->info[1])) return -1;
      sig = 11;
      break;
    case 0xC0000006u: sig = 7, code = 2; break;
    case 0x80000002u: sig = 7; break;
    case 0xC00000FDu: sig = 11; break;
    case 0xC000001Du: case 0xC0000096u: sig = 4, code = 2; break;
    case 0xC0000094u: sig = 8; break;
    case 0xC0000095u: sig = 8, code = 1; break;
    case 0xC000008Eu: case 0xC000008Fu: case 0xC0000090u: case 0xC0000091u: case 0xC0000093u: sig = 8, code = 7; break;
    case 0x80000003u: sig = 5; break;
    default: return 0;
  }
  struct __ftl_win_region at;
  if (!__ftl_win_ours((unsigned long)e->addr) && __k32_VirtualQuery(e->addr, &at, sizeof at) && at.type == 0x1000000) return 0;
  siginfo_t s;
  unsigned long u[117];
  memset(&s, 0, sizeof s), memset(u, 0, sizeof u);
  s.si_signo = sig, s.si_code = code, s.si_addr = sig == 11 || sig == 7 ? (void*)(e->n > 1 ? e->info[1] : 0) : e->addr;
  if (sig == 11 && e->n > 1) {
    struct __ftl_win_region r;
    s.si_code = __k32_VirtualQuery((void*)e->info[1], &r, sizeof r) && r.state == 0x1000 ? 2 : 1;
    if (e->info[1] == ~0UL) s.si_code = 128, s.si_addr = 0;
  }
  for (int i = 0; i < 17; i++) u[5 + i] = c[order[i]];
  u[22] = ((unsigned*)c)[17], u[27] = (unsigned long)s.si_addr, u[25] = sig == 11 ? 14 : 0, u[37] = __ftl_win_mask;
  if (__ftl_win_ignored(sig) || (__ftl_win_mask >> (sig - 1) & 1)) __ftl_win_die(sig);
  __ftl_win_run(sig, &s, u);
  for (int i = 0; i < 17; i++) c[order[i]] = u[5 + i];
  return -1;
}
__attribute__((noinline)) long __ftl_host_console(long type) {
  int sig = type == 0 ? 2 : type == 1 ? 3 : 1;
  if (!__ftl_win_actions[sig].handler) return 0;
  return __ftl_win_arrive(sig), 1;
}
static struct { long next, interval; int turn; } __ftl_win_timers[3];
__attribute__((noinline)) long __ftl_host_timer(long arg) {
  int which = (int)arg & 3, turn = (int)(arg >> 2);
  static const unsigned char sigs[3] = {14, 26, 27};
  for (;;) {
    long left = __ftl_win_timers[which].next - __ftl_win_monotonic();
    if (__FTL_LOAD4(&__ftl_win_timers[which].turn) != turn) return 0;
    if (left > 0) {
      __ftl_win_sleep(left < 50000000 ? left : 50000000);
      continue;
    }
    long every = __ftl_win_timers[which].interval;
    __ftl_win_timers[which].next = every ? (left < -every ? __ftl_win_monotonic() : __ftl_win_timers[which].next) + every : 0;
    __ftl_win_arrive(sigs[which]);
    if (!every) return 0;
  }
}
long __FTL_NR_getitimer(long which, long v, long, long, long, long) {
  if ((unsigned long)which > 2) return -22;
  long* o = (long*)v;
  long left = __ftl_win_timers[which].next ? __ftl_win_timers[which].next - __ftl_win_monotonic() : 0, every = __ftl_win_timers[which].interval;
  if (__ftl_win_timers[which].next && left < 1000) left = 1000;
  o[0] = every / 1000000000, o[1] = every % 1000000000 / 1000, o[2] = left / 1000000000, o[3] = left % 1000000000 / 1000;
  return 0;
}
long __FTL_NR_setitimer(long which, long v, long old, long, long, long) {
  const long* n = (const long*)v;
  if ((unsigned long)which > 2 || (n && ((unsigned long)n[1] > 999999 || (unsigned long)n[3] > 999999))) return -22;
  if (old) __FTL_NR_getitimer(which, old, 0, 0, 0, 0);
  long left = n ? n[2] * 1000000000 + n[3] * 1000 : 0;
  int turn = __FTL_XADD4(&__ftl_win_timers[which].turn, 1) + 1;
  __ftl_win_timers[which].interval = n && left ? n[0] * 1000000000 + n[1] * 1000 : 0;
  __ftl_win_timers[which].next = left ? __ftl_win_monotonic() + left : 0;
  if (!left) return 0;
  void* t = __k32_CreateThread(0, 1 << 20, __ftl_host_entry(3), (void*)((long)turn << 2 | which), 0x10000, 0);
  return t ? (__k32_CloseHandle(t), 0) : __ftl_win_fail();
}

#define __FTL_CHILDREN 1024
static struct { void* h; int pid; } __ftl_win_children[__FTL_CHILDREN];
static int __ftl_win_child_lock;
static __ftl_u16* __ftl_win_quote(__ftl_u16* o, const __ftl_u16* a) {
  int plain = *a != 0;
  for (const __ftl_u16* c = a; *c; c++) plain &= *c > ' ' && !strchr("\"&|<>^()%!,;=", *c < 128 ? *c : 'a');
  if (!plain) *o++ = '"';
  for (long back = 0; *a; a++) {
    if (*a == '\\') back++;
    else {
      if (*a == '"')
        while (back-- >= 0) *o++ = '\\';
      back = 0;
    }
    *o++ = *a;
    if (!plain && !a[1])
      while (back-- > 0) *o++ = '\\';
  }
  if (!plain) *o++ = '"';
  return o;
}
static __ftl_u16* __ftl_win_block(char* const* v, int sep, const char* first) {
  unsigned long n = 2;
  for (long i = 0; v[i]; i++) n += 2 * strlen(i ? v[i] : first) + 4;
  __ftl_u16 *b = (__ftl_u16*)malloc(4 * n), *o = b, *t = b + n;
  if (!b) return 0;
  for (long i = 0; v[i]; i++) {
    __ftl_win_wide(i ? v[i] : first, t, (int)n);
    if (sep) o = __ftl_win_quote(o, t), *o++ = (__ftl_u16)sep;
    else memcpy(o, t, 2 * (__ftl_win_wlen(t) + 1)), o += __ftl_win_wlen(t) + 1;
  }
  if (sep && o > b) o--;
  o[0] = o[1] = 0;
  return b;
}
int __ftl_spawn(int* pid, const char* path, const posix_spawn_file_actions_t* fa, const posix_spawnattr_t*,
                char* const* argv, char* const* envp, int search) {
  __ftl_u16 app[__FTL_WPATH], w[__FTL_WPATH], dir[__FTL_WPATH];
  enum { max = 256 };
  struct __ftl_win_fd fds[max];
  void* opened[max];
  int n_opened = 0, n = 0, moved = 0;
  long r = 0;
  if (!*path) return 2;
  __ftl_flush();
  int shell = !strcmp(path, "/bin/sh") && argv[0] && argv[1] && !strcmp(argv[1], "-c") && argv[2];
  static const __ftl_u16 exe[] = {'.', 'e', 'x', 'e', 0};
  if (shell) {
    const char* spec = getenv("ComSpec");
    unsigned k = spec && spec[0] && spec[1] == ':' ? (unsigned)__ftl_win_wide(spec, app, __FTL_WPATH) : 0;
    if (!k && (k = __k32_GetSystemDirectoryW(app, __FTL_WPATH - 9)))
      for (const char* s = "\\cmd.exe"; (app[k] = (__ftl_u16)*s); s++) k++;
    r = k ? 0 : -2;
  } else if (search && !strchr(path, '/') && !strchr(path, '\\')) {
    if (__ftl_win_wide(path, w, __FTL_WPATH) <= 0) return 22;
    const char* dirs = getenv("PATH");
    unsigned long dn = dirs ? strlen(dirs) + 1 : 0;
    __ftl_u16* wd = dn ? (__ftl_u16*)malloc(2 * dn) : 0;
    if (wd && __ftl_win_wide(dirs, wd, (int)dn) <= 0) *wd = 0;
    for (unsigned long i = 0; wd && wd[i]; i++)
      if (wd[i] == '/') wd[i] = '\\';
    unsigned found = __k32_SearchPathW(wd, w, exe, __FTL_WPATH, app, 0);
    free(wd);
    if (!found) return 2;
  } else if (!(r = __ftl_win_path(-100, (long)path, app)) && __k32_GetFileAttributesW(app) == ~0u) memcpy(app + __ftl_win_wlen(app), exe, sizeof exe);
  if (r < 0) return (int)-r;
  if (__k32_GetFileAttributesW(app) == ~0u) return 2;
  if (__ftl_win_is_dir(app)) return 13;
  memcpy(fds, __ftl_win_fds, sizeof fds);
  for (int i = 0; fa && i < fa->__n && !r; i++) {
    struct __ftl_spawn_action* x = &fa->__a[i];
    struct __ftl_win_fd* from = (unsigned)x->fd < max ? &fds[x->fd] : x->kind == 0 ? __ftl_win_of(x->fd) : 0;
    if (x->kind == 4)
      for (int j = x->fd; j < max; j++) fds[j].kind = 0;
    else if (x->kind != 2 && ((unsigned)x->fd >= (x->kind < 2 ? __FTL_FDS : max) || (x->kind == 0 && (unsigned)x->to >= max))) r = -9;
    else if (x->kind == 0) from && from->kind ? (void)(fds[x->to] = *from, fds[x->to].cloexec = 0) : (void)(r = -9);
    else if (x->kind == 1 && from) from->kind = 0;
    else if (x->kind == 2) r = __ftl_win_path(-100, (long)x->path, dir), moved = 1;
    else {
      long fd = __FTL_NR_openat(-100, (long)x->path, x->to, x->mode, 0, 0);
      if (fd < 0) r = fd;
      else fds[x->fd] = __ftl_win_fds[fd], opened[n_opened++] = (void*)fd;
    }
  }
  unsigned char block[4 + max * 9];
  void *give[max], *self = __k32_GetCurrentProcess();
  int n_give = 0;
  for (int i = 0; i < max; i++)
    if (fds[i].kind && !fds[i].cloexec && fds[i].kind != __FTL_DIR) n = i + 1;
  memset(block, 0, sizeof block), memcpy(block, &n, 4);
  struct { struct __ftl_win_startup si; } x;
  memset(&x, 0, sizeof x);
  for (int i = 0; i < n && !r; i++) {
    void* h = (void*)-1L;
    if (fds[i].kind && !fds[i].cloexec && fds[i].kind != __FTL_DIR
        && __k32_DuplicateHandle(self, fds[i].h, self, &h, 0, 1, 2)) {
      give[n_give++] = h;
      block[4 + i] = 1 | (fds[i].flags & 02000 ? 0x20 : 0) | (fds[i].kind == __FTL_PIPE ? 8 : fds[i].kind == __FTL_FILE ? 0 : 0x40);
      if (i < 3) x.si.std[i] = h;
    }
    memcpy(block + 4 + n + 8 * i, &h, 8);
  }
  char batch[3 * __FTL_WPATH];
  int in_batch = !shell && __ftl_win_runs(app) && (app[__ftl_win_wlen(app) - 1] | 32) != 'e' && (app[__ftl_win_wlen(app) - 1] | 32) != 'm';
  if (in_batch) __ftl_win_utf8(app, -1, batch, sizeof batch);
  for (long i = 1; in_batch && !r && argv[0] && argv[i]; i++)
    if (strpbrk(argv[i], "\"%\r\n")) r = -22;
  __ftl_u16 *line = 0, *env = 0;
  if (!r && shell) {
    unsigned long len = strlen(argv[2]);
    char* text = (char*)malloc(len + 32);
    line = (__ftl_u16*)malloc(2 * len + 64);
    if (text && line) memcpy(text, "cmd /d /s /c \"", 14), memcpy(text + 14, argv[2], len), memcpy(text + 14 + len, "\"", 2), __ftl_win_wide(text, line, (int)len + 32);
    free(text);
  } else if (!r) line = __ftl_win_block(argv, ' ', in_batch ? batch : argv[0]);
  if (!r) env = __ftl_win_block(envp ? envp : environ, 0, *(envp ? envp : environ));
  if (!r && line && env) {
    unsigned long size = 0;
    char list[256];
    __k32_InitializeProcThreadAttributeList(0, 1, 0, &size);
    x.si.cb = sizeof x.si, x.si.flags = 0x100, x.si.reserved2 = block, x.si.reserved2_len = (__ftl_u16)(4 + 9 * n);
    int listed = n_give && size <= sizeof list && __k32_InitializeProcThreadAttributeList(list, 1, 0, &size)
        && __k32_UpdateProcThreadAttribute(list, 0, 0x20002, give, 8UL * (unsigned)n_give, 0, 0);
    if (listed) x.si.attributes = list;
    else x.si.cb -= 8;
    struct __ftl_win_process p;
    if (!__k32_CreateProcessW(app, line, 0, 0, 1, 0x400u | (listed ? 0x80000u : 0), env, moved ? dir : 0, &x, &p)) r = __ftl_win_fail();
    else {
      __k32_CloseHandle(p.thread);
      __ftl_spin_lock(&__ftl_win_child_lock);
      int i = 0;
      while (i < __FTL_CHILDREN - 1 && __ftl_win_children[i].h) i++;
      __ftl_win_children[i].h = p.process, __ftl_win_children[i].pid = (int)p.pid;
      __ftl_spin_unlock(&__ftl_win_child_lock);
      if (pid) *pid = (int)p.pid;
    }
    if (listed) __k32_DeleteProcThreadAttributeList(list);
  } else if (!r) r = -12;
  free(line), free(env);
  for (int i = 0; i < n_give; i++) __k32_CloseHandle(give[i]);
  for (int i = 0; i < n_opened; i++) __FTL_NR_close((long)opened[i], 0, 0, 0, 0, 0);
  return (int)-r;
}
static int __ftl_win_status(unsigned code) {
  switch (code) {
    case 0xC0000005u: case 0xC00000FDu: return 11;
    case 0xC0000094u: return 8;
    case 0xC000001Du: return 4;
    case 0xC000013Au: return 2;
    case 0xC0000409u: return 6;
  }
  if (code > 0xff && !(code & 0xff)) code = 0xff;
  return (code & 0xFFFFFF80u) == 0xC0F70080u ? (int)(code & 127) : (int)(code & 0xff) << 8;
}
long __FTL_NR_clone(long, long, long, long, long, long) { return -38; }
long __FTL_NR_wait4(long pid, long st, long options, long ru, long, long) {
  void* h[__FTL_CHILDREN];
  int at[__FTL_CHILDREN], got = 0;
  unsigned code = 0;
  while (!got) {
    unsigned n = 0;
    __ftl_spin_lock(&__ftl_win_child_lock);
    for (int i = 0; i < __FTL_CHILDREN; i++)
      if (__ftl_win_children[i].h && (pid <= 0 || __ftl_win_children[i].pid == (int)pid)) at[n] = i, h[n++] = __ftl_win_children[i].h;
    __ftl_spin_unlock(&__ftl_win_child_lock);
    if (!n) return -10;
    long r = -110;
    for (unsigned g = 0; g < n && r == -110; g += 63)
      if ((r = __ftl_win_wait(n - g < 63 ? n - g : 63, h + g, n <= 63 && !(options & 1) ? __FTL_WAIT_FOREVER : 0, 0)) >= 0) r += g;
    if (r == -110 && n > 63 && !(options & 1)) r = __ftl_win_wait(63, h, 10, 0);
    if (r == -110 && (options & 1)) return 0;
    if (r == -110) continue;
    if (r < 0) return r;
    __ftl_spin_lock(&__ftl_win_child_lock);
    if (__ftl_win_children[at[r]].h == h[r] && __k32_WaitForSingleObject(h[r], 0) == 0) {
      __k32_GetExitCodeProcess(h[r], &code);
      __k32_CloseHandle(h[r]);
      got = __ftl_win_children[at[r]].pid, __ftl_win_children[at[r]].h = 0;
    }
    __ftl_spin_unlock(&__ftl_win_child_lock);
  }
  if (st) *(int*)st = __ftl_win_status(code);
  if (ru) memset((void*)ru, 0, sizeof(struct rusage));
  return got;
}
long __FTL_NR_execve(long p, long argv, long envp, long, long, long) {
  int pid;
  int e = __ftl_spawn(&pid, (const char*)p, 0, 0, (char* const*)argv, (char* const*)envp, 0);
  if (e) return -e;
  for (int i = 0; i < __ftl_win_fd_end; i++)
    if (__ftl_win_fds[i].kind && __ftl_win_fds[i].cloexec) __FTL_NR_close(i, 0, 0, 0, 0, 0);
  unsigned code = 1;
  for (int i = 0; i < __FTL_CHILDREN; i++)
    if (__ftl_win_children[i].h && __ftl_win_children[i].pid == pid)
      __k32_WaitForSingleObject(__ftl_win_children[i].h, __FTL_WAIT_FOREVER), __k32_GetExitCodeProcess(__ftl_win_children[i].h, &code);
  __ftl_win_console_back(), __k32_TerminateProcess(__k32_GetCurrentProcess(), code);
  return 0;
}
long __FTL_NR_exit_group(long code, long, long, long, long, long) {
  __ftl_win_console_back();
  return __k32_ExitProcess((unsigned)code & 0xff), 0;
}
long __FTL_NR_kill(long pid, long sig, long, long, long, long) {
  if ((unsigned long)sig > 64) return -22;
  if (pid == (long)__k32_GetCurrentProcessId() || pid == 0) return sig ? (__ftl_win_arrive((int)sig), 0) : 0;
  void *child = 0, *h;
  for (int i = 0; i < __FTL_CHILDREN; i++)
    if (__ftl_win_children[i].h && __ftl_win_children[i].pid == (int)pid) child = __ftl_win_children[i].h;
  h = child || pid < 0 ? child : __k32_OpenProcess(0x100001, 0, (unsigned)pid);
  if (!h) return pid > 0 && __k32_GetLastError() == 5 ? -1 : -3;
  long r = __k32_WaitForSingleObject(h, 0) != 0x102 ? child ? 0 : -3 : sig ? __ftl_win_ok(__k32_TerminateProcess(h, __ftl_win_sig_code((int)sig))) : 0;
  if (!child) __k32_CloseHandle(h);
  return r;
}
long __FTL_NR_getpid(long, long, long, long, long, long) { return __k32_GetCurrentProcessId(); }
long __FTL_NR_getppid(long, long, long, long, long, long) { return 1; }
long __FTL_NR_getuid(long, long, long, long, long, long) { return 1000; }
long __FTL_NR_geteuid(long, long, long, long, long, long) { return 1000; }
long __FTL_NR_getgid(long, long, long, long, long, long) { return 1000; }
long __FTL_NR_getegid(long, long, long, long, long, long) { return 1000; }
long __FTL_NR_getgroups(long n, long g, long, long, long, long) { return n ? *(unsigned*)g = 1000 : 0, 1; }
long __FTL_NR_getpgid(long, long, long, long, long, long) { return __k32_GetCurrentProcessId(); }
long __FTL_NR_setpgid(long, long, long, long, long, long) { return 0; }
long __FTL_NR_getsid(long, long, long, long, long, long) { return __k32_GetCurrentProcessId(); }
long __FTL_NR_setsid(long, long, long, long, long, long) { return -1; }
long __FTL_NR_getpriority(long, long, long, long, long, long) { return 20; }
long __FTL_NR_setpriority(long, long, long, long, long, long) { return 0; }
static unsigned long __ftl_win_limits[16][2];
long __FTL_NR_getrlimit(long r, long l, long, long, long, long) {
  if ((unsigned long)r > 15) return -22;
  for (int i = 0; i < 2; i++) {
    unsigned long own = __ftl_win_limits[r][i];
    ((unsigned long*)l)[i] = own ? own - 1 : r == 3 ? 8UL << 20 : r == 7 ? __FTL_FDS : r == 4 ? 0 : ~0UL;
  }
  return 0;
}
long __FTL_NR_setrlimit(long r, long l, long, long, long, long) {
  const unsigned long* v = (const unsigned long*)l;
  if ((unsigned long)r > 15 || v[0] > v[1]) return -22;
  for (int i = 0; i < 2; i++) __ftl_win_limits[r][i] = v[i] + 1;
  return 0;
}
long __FTL_NR_getrusage(long who, long ru, long, long, long, long) {
  struct rusage* u = (struct rusage*)ru;
  struct __ftl_win_usage m;
  long user = 0, kernel = 0;
  if (who < -1 || who > 1) return -22;
  memset(u, 0, sizeof *u);
  if (who == -1) return 0;
  __ftl_win_cpu_time(who == 1 ? __k32_GetCurrentThread() : 0, &user, &kernel);
  u->ru_utime.tv_sec = user / 10000000, u->ru_utime.tv_usec = user % 10000000 / 10;
  u->ru_stime.tv_sec = kernel / 10000000, u->ru_stime.tv_usec = kernel % 10000000 / 10;
  if (__k32_K32GetProcessMemoryInfo(__k32_GetCurrentProcess(), &m, sizeof m)) u->ru_maxrss = (long)(m.peak / 1024), u->ru_minflt = m.faults;
  return 0;
}

long __FTL_NR_uname(long p, long, long, long, long, long) {
  struct __ftl_win_version v;
  __ftl_u16 w[64];
  unsigned n = 64;
  char* u = (char*)p;
  memset(u, 0, 390);
  memset(&v, 0, sizeof v), v.size = sizeof v;
  __nt_RtlGetVersion(&v);
  memcpy(u, "Windows", 8);
  if (__k32_GetComputerNameW(w, &n)) __ftl_win_utf8(w, -1, u + 65, 65);
  snprintf(u + 130, 65, "%u.%u.%u", v.major, v.minor, v.build);
  memcpy(u + 195, "FTLC", 5), memcpy(u + 260, "x86_64", 7);
  return 0;
}
long __FTL_NR_getrandom(long p, long n, long, long, long, long) {
  __ftl_win_touch(p, (unsigned long)n);
  for (long at = 0; at < n; at += 1L << 30)
    if (!__adv_SystemFunction036((char*)p + at, (unsigned)(n - at < 1L << 30 ? n - at : 1L << 30))) return -5;
  return n;
}
long __FTL_NR_sched_yield(long, long, long, long, long, long) { return __k32_SwitchToThread(), 0; }
long __FTL_NR_sched_get_priority_max(long p, long, long, long, long, long) { return p == 1 || p == 2 ? 99 : p ? -22 : 0; }
long __FTL_NR_sched_get_priority_min(long p, long, long, long, long, long) { return p == 1 || p == 2 ? 1 : p ? -22 : 0; }
long __FTL_NR_getcpu(long cpu, long, long, long, long, long) { return *(unsigned*)cpu = __k32_GetCurrentProcessorNumber(), 0; }
static long __ftl_win_cpus(void) { return __k32_GetActiveProcessorCount(0xffff); }
static void* __ftl_win_thread(long tid) {
  return __k32_OpenThread(0x60, 0, !tid ? __k32_GetCurrentThreadId() : tid == __k32_GetCurrentProcessId() ? __ftl_win_main_id : (unsigned)tid);
}
long __FTL_NR_sched_getaffinity(long tid, long n, long set, long, long, long) {
  long cpus = __ftl_win_cpus();
  unsigned long own[2];
  void* h = __ftl_win_thread(tid);
  if (!h) return -3;
  int ok = n >= 8 && cpus <= 64 && __k32_GetThreadGroupAffinity(h, own);
  __k32_CloseHandle(h);
  memset((void*)set, 0, (unsigned long)n);
  for (long i = 0; i < cpus && i < n * 8; i++) ((unsigned char*)set)[i / 8] |= (unsigned char)(1 << i % 8);
  if (ok) *(unsigned long*)set = own[0];
  return n < 128 ? n : 128;
}
long __FTL_NR_sched_setaffinity(long tid, long n, long set, long, long, long) {
  long cpus = __ftl_win_cpus();
  unsigned long want = n >= 8 ? *(unsigned long*)set & (cpus < 64 ? (1UL << cpus) - 1 : ~0UL) : 0;
  if (cpus > 64) return 0;
  void* h = want ? __ftl_win_thread(tid) : 0;
  if (!h) return want ? -3 : -22;
  int ok = __k32_SetThreadAffinityMask(h, want) != 0;
  return __k32_CloseHandle(h), ok ? 0 : -22;
}
long __ftl_phys_pages(int avail) {
  struct __ftl_win_memory m;
  m.size = sizeof m;
  return __k32_GlobalMemoryStatusEx(&m) ? (long)((avail ? m.avail : m.total) / 4096) : -1;
}
int getloadavg(double[], int) { return -1; }
int __ftl_win_zone(char* rule) {
  static const char* const names[][3] = {{"Eastern Standard", "EST", "EDT"}, {"Central Standard", "CST", "CDT"},
    {"Mountain Standard", "MST", "MDT"}, {"Pacific Standard", "PST", "PDT"}, {"GMT Standard", "GMT", "BST"}, {"UTC", "UTC", "UTC"},
    {"W. Europe", "CET", "CEST"}, {"Central Europe", "CET", "CEST"}, {"Romance", "CET", "CEST"}, {"India", "IST", "IST"}, {"Tokyo", "JST", "JST"}, {"AUS Eastern", "AEST", "AEDT"}};
  struct __ftl_win_zone_info z;
  char key[128], *out = rule;
  if (__k32_GetDynamicTimeZoneInformation(&z) == ~0u) return 0;
  int k = 0, twice = z.std.month && z.dst.month && !z.std.year && !z.dst.year && !z.fixed;
  for (; k < 127 && z.key[k]; k++) key[k] = (char)z.key[k];
  key[k] = 0;
  for (int i = 0; i <= twice; i++) {
    int west = z.bias + (i ? z.dst_bias : z.std_bias), at = west < 0 ? -west : west;
    const char* name = 0;
    for (unsigned n = 0; n < sizeof names / sizeof *names; n++) if (!strncmp(key, names[n][0], strlen(names[n][0]))) name = names[n][1 + i];
    if (name) out += sprintf(out, "%s", name);
    else out += sprintf(out, at % 60 ? "<%c%02d%02d>" : "<%c%02d>", west > 0 ? '-' : '+', at / 60, at % 60);
    out += sprintf(out, "%s%d:%02d", west < 0 ? "-" : "", at / 60, at % 60);
  }
  for (int i = 0; twice && i < 2; i++) {
    struct __ftl_win_date* d = i ? &z.std : &z.dst;
    int s = d->hour * 3600 + d->minute * 60 + d->second + (d->ms > 500);
    out += sprintf(out, ",M%d.%d.%d/%d:%02d:%02d", d->month, d->week, d->weekday, s / 3600, s / 60 % 60, s % 60);
  }
  return 1;
}
char* __ftl_host_db_find(int groups, const char* name, unsigned id) {
  const char *user = getenv("USERNAME"), *home = getenv("USERPROFILE");
  user = user ? user : "user", home = home ? home : "/";
  if (name ? strcmp(name, groups ? "users" : user) != 0 : id != 1000) return 0;
  unsigned long n = strlen(user) + strlen(home) + 64;
  char* line = (char*)malloc(n);
  if (!line) return 0;
  if (groups) snprintf(line, n, "users:x:1000:%s\n", user);
  else {
    unsigned long at = (unsigned long)snprintf(line, n, "%s:x:1000:1000::", user);
    for (const char* h = home; *h; h++) line[at++] = *h == '\\' ? '/' : *h;
    snprintf(line + at, n - at, ":cmd.exe\n");
  }
  return line;
}

static long __ftl_win_sock_err(void) { return __ftl_win_errno((unsigned)__ws2_WSAGetLastError()); }
static int __ftl_win_start_sockets(void) {
  char data[512];
  if (!__ftl_win_sockets) __ftl_win_sockets = __ws2_WSAStartup(0x202, data) == 0;
  return __ftl_win_sockets;
}
static int __ftl_win_family(int f) { return f == 10 ? 23 : f; }
static int __ftl_win_addr(long a, long n, unsigned char* b) {
  if (!a) return 0;
  n = n < 0 ? 0 : n > 128 ? 128 : n;
  memcpy(b, (void*)a, (unsigned long)n);
  if (n >= 2) *(unsigned short*)b = (unsigned short)__ftl_win_family(*(unsigned short*)b);
  return (int)n;
}
static void __ftl_win_addr_out(unsigned char* b, int got, long a, long n) {
  if (!a || !n) return;
  if (*(unsigned short*)b == 23) *(unsigned short*)b = 10;
  int room = *(int*)n;
  memcpy((void*)a, b, (unsigned long)(got < room ? got : room));
  *(int*)n = got;
}
#define __FTL_SOCK(fd) \
  struct __ftl_win_fd* f = __ftl_win_of(fd); \
  if (!f) return -9; \
  if (f->kind != __FTL_SOCKET) return -88; \
  unsigned long s = (unsigned long)f->h
long __FTL_NR_socket(long d, long t, long p, long, long, long) {
  if (!__ftl_win_start_sockets()) return -97;
  if (d != 1 && d != 2 && d != 10) return -97;
  unsigned long s = __ws2_WSASocketW(__ftl_win_family((int)d), (int)t & 0xf, (int)p, 0, 0, 0x81);
  if (s == ~0UL) return __ftl_win_sock_err();
  unsigned off = 0, got;
  if (d == 10) __ws2_setsockopt(s, 41, 27, (const char*)&off, 4);
  if ((t & 0xf) == 2) __ws2_WSAIoctl(s, 0x9800000Cu, &off, 4, 0, 0, &got, 0, 0);
  long fd = __ftl_win_new_fd((void*)s, __FTL_SOCKET, 2 | (int)(t & 02004000), 0);
  if (fd < 0) return __ws2_closesocket(s), fd;
  if (t & 04000) __ftl_win_nonblock(&__ftl_win_fds[fd], 1);
  return fd;
}
long __FTL_NR_bind(long fd, long a, long n, long, long, long) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = __ftl_win_addr(a, n, b);
  return __ws2_bind(s, b, k) ? __ftl_win_sock_err() : 0;
}
long __FTL_NR_connect(long fd, long a, long n, long, long, long) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = __ftl_win_addr(a, n, b);
  if (!__ws2_connect(s, b, k)) return 0;
  long e = __ftl_win_sock_err();
  return e == -11 ? -115 : e;
}
long __FTL_NR_listen(long fd, long n, long, long, long, long) { __FTL_SOCK(fd); return __ws2_listen(s, (int)n) ? __ftl_win_sock_err() : 0; }
long __FTL_NR_accept4(long fd, long a, long n, long flags, long, long) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = sizeof b;
  unsigned long c = __ws2_accept(s, b, &k);
  if (c == ~0UL) return __ftl_win_sock_err();
  long r = __ftl_win_new_fd((void*)c, __FTL_SOCKET, 2 | (int)(flags & 02004000), 0);
  if (r < 0) return __ws2_closesocket(c), r;
  __ftl_win_nonblock(&__ftl_win_fds[r], (flags & 04000) != 0);
  __ftl_win_addr_out(b, k, a, n);
  return r;
}
long __FTL_NR_accept(long fd, long a, long n, long, long, long) { return __FTL_NR_accept4(fd, a, n, 0, 0, 0); }
long __FTL_NR_shutdown(long fd, long how, long, long, long, long) { __FTL_SOCK(fd); return __ws2_shutdown(s, (int)how) ? __ftl_win_sock_err() : 0; }
long __FTL_NR_getsockname(long fd, long a, long n, long, long, long) {
  __FTL_SOCK(fd);
  unsigned char b[128] = {0};
  int k = sizeof b;
  if (__ws2_getsockname(s, b, &k)) return __ftl_win_sock_err();
  return __ftl_win_addr_out(b, k, a, n), 0;
}
long __FTL_NR_getpeername(long fd, long a, long n, long, long, long) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = sizeof b;
  if (__ws2_getpeername(s, b, &k)) return __ftl_win_sock_err();
  return __ftl_win_addr_out(b, k, a, n), 0;
}
static int __ftl_win_msg(long flags) { return (int)(flags & 7) | (flags & 0x100 ? 8 : 0); }
static long __ftl_win_recv(struct __ftl_win_fd* f, long p, long n, long flags, unsigned char* a, int* an) {
  int now = (flags & 0x40) && !(f->flags & 04000);
  __ftl_win_touch(p, (unsigned long)n);
  if (now) __ftl_win_nonblock(f, 1);
  int r = __ws2_recvfrom((unsigned long)f->h, (char*)p, (int)__ftl_win_len(n), __ftl_win_msg(flags), a, an);
  int e = r < 0 ? __ws2_WSAGetLastError() : 0;
  if (now) __ftl_win_nonblock(f, 0);
  if (e == 10060) return -11;
  return r >= 0 ? r : e == 10058 ? 0 : e == 10040 ? n : __ftl_win_errno((unsigned)e);
}
static long __ftl_win_send(struct __ftl_win_fd* f, long p, long n, long flags, const unsigned char* a, int an) {
  int now = (flags & 0x40) && !(f->flags & 04000);
  if (now) __ftl_win_nonblock(f, 1);
  int r = __ws2_sendto((unsigned long)f->h, (const char*)p, (int)__ftl_win_len(n), __ftl_win_msg(flags) & ~2, a, an);
  long e = r < 0 ? __ftl_win_sock_err() : 0;
  if (now) __ftl_win_nonblock(f, 0);
  if (e == -32 || e == -103) return flags & 0x4000 ? 0 : raise(13), -32;
  return r >= 0 ? r : e == -110 ? -11 : e;
}
long __FTL_NR_sendto(long fd, long p, long n, long flags, long a, long an) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = __ftl_win_addr(a, an, b);
  (void)s;
  return __ftl_win_send(f, p, n, flags, a ? b : 0, k);
}
long __FTL_NR_recvfrom(long fd, long p, long n, long flags, long a, long an) {
  __FTL_SOCK(fd);
  unsigned char b[128];
  int k = sizeof b;
  (void)s;
  long r = __ftl_win_recv(f, p, n, flags, a ? b : 0, a ? &k : 0);
  if (r >= 0) __ftl_win_addr_out(b, k, a, an);
  return r;
}
static int __ftl_win_option(long level, long name) {
  for (unsigned i = 0; i < sizeof __ftl_win_so / sizeof *__ftl_win_so; i++)
    if (__ftl_win_so[i][0] == level && __ftl_win_so[i][1] == name) return __ftl_win_so[i][2];
  return -1;
}
long __FTL_NR_setsockopt(long fd, long level, long name, long v, long n, long) {
  __FTL_SOCK(fd);
  int o = __ftl_win_option(level, name);
  unsigned value = n >= 4 ? *(unsigned*)v : 0;
  unsigned short linger[2];
  const void* p = &value;
  int k = 4;
  if (level == 1 && (name == 2 || name == 15)) return 0;
  if (o < 0) return -92;
  if (level == 1 && name == 13) linger[0] = (unsigned short)value, linger[1] = (unsigned short)((unsigned*)v)[1], p = linger;
  if (level == 1 && (name == 20 || name == 21)) {
    long ms = ((long*)v)[0] * 1000 + (((long*)v)[1] + 999) / 1000;
    value = (unsigned)ms;
  }
  return __ws2_setsockopt(s, level == 1 ? 0xffff : (int)level, o, (const char*)p, k) ? __ftl_win_sock_err() : 0;
}
long __FTL_NR_getsockopt(long fd, long level, long name, long v, long n, long) {
  __FTL_SOCK(fd);
  int o = __ftl_win_option(level, name);
  long value = 0;
  int k = 4, room = *(int*)n;
  if (level == 1 && (name == 2 || name == 15)) o = 4;
  if (o < 0) return -92;
  if (__ws2_getsockopt(s, level == 1 ? 0xffff : (int)level, o, (char*)&value, &k)) return __ftl_win_sock_err();
  long out[2] = {(int)value, 0};
  k = 4;
  if (level == 1 && name == 4 && value) out[0] = -__ftl_win_errno((unsigned)value);
  if (level == 1 && name == 13) ((int*)out)[0] = (int)value & 0xffff, ((int*)out)[1] = (int)(value >> 16) & 0xffff, k = 8;
  if (level == 1 && (name == 20 || name == 21)) out[0] = value / 1000, out[1] = value % 1000 * 1000, k = 16;
  memcpy((void*)v, out, (unsigned long)(k < room ? k : room));
  return *(int*)n = k < room ? k : room, 0;
}
long __FTL_NR_socketpair(long d, long t, long, long fds, long, long) {
  struct sockaddr_in a;
  int k = sizeof a, *out = (int*)fds;
  if (d != 1 || ((t & 0xf) != 1 && (t & 0xf) != 2)) return -95;
  memset(&a, 0, sizeof a), a.sin_family = 2, a.sin_addr.s_addr = 0x0100007f;
  long l = __FTL_NR_socket(2, 1, 0, 0, 0, 0), c = l < 0 ? l : __FTL_NR_socket(2, 1 | (t & 02000000), 0, 0, 0, 0), r = c < 0 ? c : 0, one = 1;
  if (!r) r = __FTL_NR_bind(l, (long)&a, sizeof a, 0, 0, 0);
  if (!r) r = __FTL_NR_listen(l, 1, 0, 0, 0, 0);
  if (!r) r = __FTL_NR_getsockname(l, (long)&a, (long)&k, 0, 0, 0);
  if (!r) r = __FTL_NR_connect(c, (long)&a, sizeof a, 0, 0, 0);
  if (!r) r = __FTL_NR_accept4(l, 0, 0, t & 02004000, 0, 0);
  if (l >= 0) __FTL_NR_close(l, 0, 0, 0, 0, 0);
  if (r < 0) return c >= 0 ? __FTL_NR_close(c, 0, 0, 0, 0, 0) : 0, r;
  for (int i = 0; i < 2; i++) __FTL_NR_setsockopt(i ? r : c, 6, 1, (long)&one, 4, 0);
  if (t & 04000) __ftl_win_status_flags(&__ftl_win_fds[c], 04000);
  return out[0] = (int)c, out[1] = (int)r, 0;
}
static long __ftl_win_gather(const struct msghdr* m, char** b, char* own, unsigned long room) {
  unsigned long n = 0;
  for (unsigned long i = 0; i < m->msg_iovlen; i++) n += m->msg_iov[i].iov_len;
  *b = m->msg_iovlen == 1 ? (char*)m->msg_iov[0].iov_base : n <= room ? own : (char*)malloc(n);
  return *b || !n ? (long)n : -12;
}
long __FTL_NR_sendmsg(long fd, long msg, long flags, long, long, long) {
  const struct msghdr* m = (const struct msghdr*)msg;
  char own[4096], *b;
  long n = __ftl_win_gather(m, &b, own, sizeof own), at = 0;
  if (n < 0) return n;
  if (m->msg_control && m->msg_controllen) return -95;
  for (unsigned long i = 0; m->msg_iovlen != 1 && i < m->msg_iovlen; i++) memcpy(b + at, m->msg_iov[i].iov_base, m->msg_iov[i].iov_len), at += (long)m->msg_iov[i].iov_len;
  long r = __FTL_NR_sendto(fd, (long)b, n, flags, (long)m->msg_name, m->msg_namelen);
  if (m->msg_iovlen != 1 && b != own) free(b);
  return r;
}
long __FTL_NR_recvmsg(long fd, long msg, long flags, long, long, long) {
  struct msghdr* m = (struct msghdr*)msg;
  char own[4096], *b;
  long n = __ftl_win_gather(m, &b, own, sizeof own);
  if (n < 0) return n;
  long r = __FTL_NR_recvfrom(fd, (long)b, n, flags, (long)m->msg_name, m->msg_name ? (long)&m->msg_namelen : 0), at = 0;
  for (unsigned long i = 0; m->msg_iovlen != 1 && at < r; i++) {
    unsigned long k = m->msg_iov[i].iov_len < (unsigned long)(r - at) ? m->msg_iov[i].iov_len : (unsigned long)(r - at);
    memcpy(m->msg_iov[i].iov_base, b + at, k), at += (long)k;
  }
  if (m->msg_iovlen != 1 && b != own) free(b);
  m->msg_controllen = 0, m->msg_flags = 0;
  return r;
}
int __ftl_hosts(const char* name, int family, unsigned char (*out)[16], int* fams, int max) {
  struct __ftl_win_addrinfo hints = {0, __ftl_win_family(family), 1, 0, 0, 0, 0, 0}, *list = 0;
  int n = 0;
  if (!__ftl_win_start_sockets() || __ws2_getaddrinfo(name, 0, &hints, &list)) return 0;
  for (struct __ftl_win_addrinfo* a = list; a && n < max; a = a->next) {
    if (a->family != 2 && a->family != 23) continue;
    fams[n] = a->family == 2 ? 2 : 10;
    memcpy(out[n++], a->addr + (a->family == 2 ? 4 : 8), a->family == 2 ? 4 : 16);
  }
  __ws2_freeaddrinfo(list);
  return n;
}
static int __ftl_win_ready(struct __ftl_win_fd* f, int want) {
  unsigned n = 0;
  if (f->kind == __FTL_PIPE) {
    if ((f->flags & 3) == 1) return want & 4;
    if (!__k32_PeekNamedPipe(f->h, 0, 0, 0, &n, 0)) return 16;
    return n ? want & 1 : 0;
  }
  if (f->kind == __FTL_CONSOLE && (want & 1) && __ftl_win_line_at == __ftl_win_line_len) return (want & 4) | (__k32_WaitForSingleObject(f->h, 0) == 0);
  return want & 5;
}
long __FTL_NR_ppoll(long fds, long n, long ts, long mask, long, long) {
  struct pollfd* p = (struct pollfd*)fds;
  struct __ftl_win_poll s[__FTL_FDS];
  long end = ts ? __ftl_win_monotonic() + ((long*)ts)[0] * 1000000000 + ((long*)ts)[1] : 0, nap = 100000, ready;
  unsigned long was = __ftl_win_mask;
  if ((unsigned long)n > __FTL_FDS) return -22;
  if (mask) __ftl_win_set_mask(*(unsigned long*)mask);
  for (;;) {
    unsigned sockets = 0;
    int other = 0;
    ready = 0;
    for (long i = 0; i < n; i++) {
      struct __ftl_win_fd* f = p[i].fd < 0 ? 0 : __ftl_win_of(p[i].fd);
      p[i].revents = 0;
      if (f && __FTL_IS_SOCKET(f->kind)) s[sockets++] = (struct __ftl_win_poll){(unsigned long)f->h, (short)((p[i].events & 1 ? 0x100 : 0) | (p[i].events & 2 ? 0x200 : 0) | (p[i].events & 4 ? 0x10 : 0)), 0};
      else if (p[i].fd >= 0) other = 1, p[i].revents = (short)(f ? __ftl_win_ready(f, p[i].events) : 32), ready += p[i].revents != 0;
    }
    long left = ts ? end - __ftl_win_monotonic() : 50000000;
    if (__builtin_ftl_written(__ftl_win_sockets) && sockets) {
      long wait = ready || other || left <= 0 ? 0 : left < 50000000 ? (left + 999999) / 1000000 : 50;
      if (__ws2_WSAPoll(s, sockets, (int)wait) > 0)
        for (long i = 0, k = 0; i < n; i++) {
          struct __ftl_win_fd* f = p[i].fd < 0 ? 0 : __ftl_win_of(p[i].fd);
          if (!f || f->kind != __FTL_SOCKET || k == sockets) continue;
          int r = s[k++].revents;
          p[i].revents = (short)((r & 0x100 ? 1 : 0) | (r & 0x200 ? 2 : 0) | (r & 0x10 ? 4 : 0) | (r & 1 ? 8 : 0) | (r & 2 ? 16 | (p[i].events & 1) : 0) | (r & 4 ? 32 : 0));
          ready += p[i].revents != 0;
        }
      if (!ready && __ftl_win_deliver()) ready = -4;
    }
    if (ready || left <= 0) break;
    if ((other || !sockets) && (ready = __ftl_win_sleep(left < nap ? left : nap)) < 0) break;
    if (nap < 2000000) nap *= 2;
  }
  if (mask) __ftl_win_set_mask(was);
  return ready;
}
long __FTL_NR_poll(long fds, long n, long ms, long, long, long) {
  long ts[2] = {ms / 1000, ms % 1000 * 1000000};
  return __FTL_NR_ppoll(fds, n, ms < 0 ? 0 : (long)ts, 0, 0, 0);
}
long __FTL_NR_pselect6(long n, long r, long w, long e, long ts, long) {
  struct pollfd p[1024];
  unsigned long* set[3] = {(unsigned long*)r, (unsigned long*)w, (unsigned long*)e};
  static const short bits[3] = {1, 4, 2};
  long k = 0, count = 0;
  if (n < 0 || n > 1024 || (ts && (((long*)ts)[0] < 0 || ((long*)ts)[1] < 0))) return -22;
  for (int fd = 0; fd < n; fd++) {
    short want = 0;
    for (int i = 0; i < 3; i++)
      if (set[i] && set[i][fd / 64] >> (fd % 64) & 1) want |= bits[i];
    if (want && !__ftl_win_of(fd)) return -9;
    if (want) p[k++] = (struct pollfd){fd, want, 0};
  }
  long start = __ftl_win_monotonic(), got = __FTL_NR_ppoll((long)p, k, ts, 0, 0, 0);
  if (ts) {
    long left = ((long*)ts)[0] * 1000000000 + ((long*)ts)[1] - (__ftl_win_monotonic() - start);
    left = left > 0 ? left : 0, ((long*)ts)[0] = left / 1000000000, ((long*)ts)[1] = left % 1000000000;
  }
  if (got < 0) return got;
  for (int i = 0; i < 3; i++)
    if (set[i]) memset(set[i], 0, (unsigned long)(n + 63) / 64 * 8);
  for (long j = 0; j < k; j++)
    for (int i = 0; i < 3; i++)
      if ((p[j].events & bits[i]) && (p[j].revents & (bits[i] | (i < 2 ? 24 : 0)))) set[i][p[j].fd / 64] |= 1UL << (p[j].fd % 64), count++;
  return count;
}

static int __ftl_win_in_view(long a) {
  struct __ftl_win_region r;
  return __ftl_win_shares && __k32_VirtualQuery((void*)a, &r, sizeof r) && r.type == 0x40000;
}
long __FTL_NR_futex(long a, long op, long v, long ts, long, long) {
  if (op & 1) return v > 1 ? __sync_WakeByAddressAll((void*)a) : __sync_WakeByAddressSingle((void*)a), 1;
  const long* t = (const long*)ts;
  long ms = !t ? -1 : t[0] > 2000000 ? 2000000000 : t[0] * 1000 + (t[1] + 999999) / 1000000;
  int is = (int)v, look = __ftl_win_caught && __ftl_win_is_main(), often = look || __ftl_win_in_view(a);
  int cut = (t && t[0] > 2000000) || (often && (ms < 0 || ms > 10));
  if (t && ms <= 0) return -110;
  int woken = __sync_WaitOnAddress((volatile void*)a, &is, 4, cut && often ? 10 : ms < 0 ? __FTL_WAIT_FOREVER : (unsigned)ms);
  unsigned e = woken ? 0 : __k32_GetLastError();
  if (look && __ftl_win_deliver()) return __ftl_win_restart ? 0 : -4;
  return woken || cut || e != 1460 ? 0 : -110;
}
#define __FTL_TEB_CANARY 46
#define __FTL_TEB_TCB 47
static void __ftl_win_set_tcb(char* tcb) { __k32_TlsSetValue(__FTL_TEB_CANARY, (void*)((long*)tcb)[5]), __k32_TlsSetValue(__FTL_TEB_TCB, tcb); }
long __FTL_NR_gettid(long, long, long, long, long, long) {
  return __ftl_win_is_main() ? __k32_GetCurrentProcessId() : __k32_GetCurrentThreadId();
}
long __FTL_NR_tgkill(long, long tid, long sig, long, long, long) {
  if ((unsigned long)sig > 64) return -22;
  if (!sig) return 0;
  if (tid != __FTL_NR_gettid(0, 0, 0, 0, 0, 0)) {
    if (tid == (long)__k32_GetCurrentProcessId()) return __ftl_win_arrive((int)sig), 0;
    if (__ftl_win_ignored((int)sig)) return 0;
    __ftl_spin_lock(&__ftl_win_sig_lock);
    int i = 0;
    while (i < 64 && __ftl_win_directed[i].tid) i++;
    if (i < 64) __ftl_win_directed[i].tid = (unsigned)tid, __ftl_win_directed[i].sig = (int)sig;
    __ftl_spin_unlock(&__ftl_win_sig_lock);
    if (__builtin_ftl_written(__ftl_win_caught) && i < 64) __ftl_win_poke((unsigned)tid);
    return i < 64 ? 0 : -11;
  }
  if (__ftl_win_mask >> (sig - 1) & 1) {
    __ftl_spin_lock(&__ftl_win_sig_lock);
    __ftl_win_pending |= 1UL << (sig - 1);
    return __ftl_spin_unlock(&__ftl_win_sig_lock), 0;
  }
  siginfo_t s;
  memset(&s, 0, sizeof s);
  s.si_signo = (int)sig, s.si_code = -6, s.si_pid = (int)__k32_GetCurrentProcessId(), s.si_uid = 1000;
  return __ftl_win_run((int)sig, &s, 0), 0;
}
__attribute__((noinline)) void __ftl_host_thread(struct __ftl_thread* t) {
  unsigned guarantee = 65536;
  __ftl_win_set_tcb((char*)(((long)t - 64) & -__ftl_tls_info[3]));
  unsigned* fp = (unsigned*)&t->result;
  __asm__ volatile("fldcw %0" : : "m"(fp[0]));
  __asm__ volatile("ldmxcsr %0" : : "m"(fp[1]));
  __k32_SetThreadStackGuarantee(&guarantee);
  __FTL_CAS4(&t->tid, -1, (int)__k32_GetCurrentThreadId());
}
__attribute__((noinline)) void __ftl_host_attach(void) {
  long align = __ftl_tls_info[3], tls = __ftl_tls_info[1], init = __ftl_tls_info[4], size = (tls + 128 + 2 * align + 4095) & ~4095L;
  if (!__builtin_ftl_threads_used()) return;
  char* map = (char*)__ftl_win_alloc((unsigned long)size);
  if (!map) __k32_ExitProcess(134);
  char* tcb = (char*)(((long)map + size - 128) & -align);
  *(char**)tcb = tcb, ((long*)tcb)[5] = ((long*)__ftl_tls_info[2])[5];
  if (init) memcpy(tcb - init, (char*)__ftl_tls_info[0] + tls - init, (unsigned long)init);
  __ftl_threaded = 1;
  __asm__ volatile("fninit");
  __ftl_win_set_tcb(tcb);
  if (__builtin_ftl_threads_used() && map == (char*)-1L) __ftl_clone(0, 0, 0, 0, 0, 0);
}
__attribute__((noinline)) long __ftl_host_entry(long which) {
  long never = (int)__k32_GetCurrentProcessId();
  if (never == -1) __ftl_host_fault(which), __ftl_host_console(which), __ftl_host_timer(which), __ftl_host_attach();
  if (__builtin_ftl_written(__ftl_win_caught) && never == -1) __ftl_host_interrupt(which);
  return never + which;
}
__attribute__((noinline)) long __ftl_clone(long stack, char*, int* ptid, int*, char*, struct __ftl_thread* t) {
  unsigned id, *fp = (unsigned*)&t->result;
  __asm__ volatile("fnstcw %0" : "=m"(fp[0]));
  __asm__ volatile("stmxcsr %0" : "=m"(fp[1]));
  *ptid = -1;
  void* h = __k32_CreateThread(0, (unsigned long)stack, __ftl_host_entry(1), t, 0x10000, &id);
  if (h == (void*)-1L) __ftl_host_thread(t), __ftl_thread_main(t);
  if (!h) return *ptid = 0, __ftl_win_fail();
  __k32_CloseHandle(h);
  while (__FTL_LOAD4(ptid) == -1) __k32_SwitchToThread();
  return 1;
}
long __FTL_NR_set_tid_address(long, long, long, long, long, long) { return 0; }
long __FTL_NR_exit(long code, long, long, long, long, long) {
  if (code) __k32_ExitProcess((unsigned)code);
  int* tid = &__FTL_HANDLE(__ftl_self_thread)->tid;
  __FTL_XCHG4(tid, 0);
  __sync_WakeByAddressAll(tid);
  __k32_ExitThread(0);
  return 0;
}
int pthread_getattr_np(pthread_t t, pthread_attr_t* a) {
  struct __ftl_win_region r, s;
  pthread_attr_init(a);
  int main_one = __FTL_HANDLE((struct __ftl_thread*)t) == &__ftl_main_thread;
  if (!main_one && !pthread_equal(t, pthread_self())) return 38;
  __k32_VirtualQuery(main_one ? __ftl_win_main_stack : (char*)&r, &r, sizeof r);
  char* top = (char*)r.base + r.size;
  while (__k32_VirtualQuery(top, &s, sizeof s) && s.allocation == r.allocation) top = (char*)s.base + s.size;
  a->__stack = top - r.allocation, a->__r[1] = (long)top;
  if (main_one) a->__r[0] = 0;
  return 0;
}
static __thread char __ftl_win_name[16];
int pthread_setname_np(pthread_t t, const char* name) {
  __ftl_u16 w[16];
  if (strlen(name) > 15) return 34;
  if (!pthread_equal(t, pthread_self())) return 0;
  strcpy(__ftl_win_name, name);
  if (__ftl_win_wide(name, w, 16) > 0) __k32_SetThreadDescription(__k32_GetCurrentThread(), w);
  return 0;
}
int pthread_getname_np(pthread_t t, char* buf, unsigned long n) {
  if (n < 16) return 34;
  return strcpy(buf, pthread_equal(t, pthread_self()) ? __ftl_win_name : ""), 0;
}

int __ftl_argc;
char** __ftl_argv;
static char** __ftl_win_args(const __ftl_u16* w, int* argc) {
  unsigned len = __ftl_win_wlen(w), n = 0;
  __ftl_u16* t = (__ftl_u16*)__ftl_win_alloc(2UL * len + 4096);
  char *text = (char*)__ftl_win_alloc(3UL * len + 4096), **v = (char**)__ftl_win_alloc(4UL * len + 4096);
  for (int program = 1;; program = 0) {
    while (*w == ' ' || *w == '\t') w++;
    if (!*w && !program) break;
    __ftl_u16* o = t;
    for (int quoted = 0; *w && (quoted || (*w != ' ' && *w != '\t'));) {
      unsigned back = 0;
      while (!program && w[back] == '\\') back++;
      if (w[back] == '"') {
        for (unsigned i = 0; i < back / 2; i++) *o++ = '\\';
        w += back;
        if (back & 1) *o++ = *w++;
        else if (quoted && !program && w[1] == '"') *o++ = '"', w += 2;
        else quoted = !quoted, w++;
      } else {
        for (unsigned i = 0; i < back; i++) *o++ = '\\';
        w += back;
        if (!back) *o++ = *w++;
      }
    }
    *o = 0;
    v[n++] = text;
    text += __ftl_win_utf8(t, -1, text, (int)(3 * len + 4000));
  }
  *argc = (int)n;
  return v;
}
long* __ftl_host_init(char* tcb) {
  static long start[3];
  unsigned slot[64], n = 0, guarantee = 65536;
  unsigned long held = 0;
  while (n < 64 && (slot[n] = __k32_TlsAlloc()) < 63) held |= 1UL << slot[n++];
  if (slot[n] == 63) held |= 1UL << 63;
  else if (n < 64 && slot[n] != ~0u) __k32_TlsFree(slot[n]);
  for (unsigned i = 0; i < n; i++)
    if (slot[i] < __FTL_TEB_CANARY) __k32_TlsFree(slot[i]);
  if (held >> __FTL_TEB_CANARY != (1UL << (64 - __FTL_TEB_CANARY)) - 1) __k32_ExitProcess(134);
  __k32_TlsSetValue(__FTL_TEB_TCB, tcb);
  __ftl_win_main_id = __k32_GetCurrentThreadId(), __ftl_win_main_stack = (char*)&held;
  __ftl_win_sig_event = __k32_CreateEventW(0, 0, 0, 0);
  __k32_SetThreadStackGuarantee(&guarantee);
  __k32_AddVectoredExceptionHandler(1, __ftl_host_entry(0));
  if ((__ftl_win_code_page = __k32_GetConsoleOutputCP()) == 65001 || !__k32_SetConsoleOutputCP(65001)) __ftl_win_code_page = 0;
  struct __ftl_win_startup si;
  __k32_GetStartupInfoW(&si);
  unsigned char* given = (unsigned char*)si.reserved2;
  int count = si.reserved2_len >= 4 && given ? *(int*)given : 0;
  if (count < 0 || count > 256 || 4 + 9 * count > si.reserved2_len) count = 0;
  for (int i = 0; i < count || i < 3; i++) {
    void* h = i < 3 ? __k32_GetStdHandle((unsigned)(-10 - i)) : 0;
    if (i >= 3 && (given[4 + i] & 1)) memcpy(&h, given + 4 + count + 8 * i, 8);
    if (!h || h == (void*)-1L || !(__k32_GetFileType(h) & 0xff)) {
      static const __ftl_u16 nul[] = {'N', 'U', 'L', 0};
      if (i >= 3 || (h = __k32_CreateFileW(nul, 0xC0000000u, __FTL_SHARE_ALL, 0, 3, 0, 0)) == (void*)-1L) continue;
    }
    int kind = __ftl_win_kind(h), access = kind == __FTL_PIPE ? (i == 0 ? 0 : i < 3 ? 1 : 2) : 2;
    unsigned mode;
    if (kind == __FTL_CONSOLE && i && __k32_GetConsoleMode(h, &mode)) __k32_SetConsoleMode(h, mode | 5);
    __ftl_win_fd_end = i + 1;
    __ftl_win_fds[i] = (struct __ftl_win_fd){h, kind, access | (i < count && (given[4 + i] & 0x20) ? 02000 : 0), 0, 0};
  }
  __ftl_argv = __ftl_win_args(__k32_GetCommandLineW(), &__ftl_argc);
  __ftl_u16 *env = __k32_GetEnvironmentStringsW(), *e;
  unsigned long bytes = 0, vars = 0;
  for (e = env; *e; e += __ftl_win_wlen(e) + 1) bytes += 3UL * __ftl_win_wlen(e) + 1, vars++;
  unsigned long args = (unsigned long)__ftl_argc + 1;
  char **v = (char**)__ftl_win_alloc((args + vars + 3) * 8 + 2 * bytes + 8), *text = (char*)(v + args + vars + 3), *home = 0;
  __ftl_argv = (char**)memcpy(v, __ftl_argv, args * 8);
  v += args, vars = 0;
  for (e = env; *e; e += __ftl_win_wlen(e) + 1)
    if (*e != '=') v[vars++] = text, text += __ftl_win_utf8(e, -1, text, (int)(3 * __ftl_win_wlen(e) + 1));
  __k32_FreeEnvironmentStringsW(env);
  for (unsigned long i = 0; i < vars; i++)
    if ((v[i][0] | 32) == 'p' && (v[i][1] | 32) == 'a' && (v[i][2] | 32) == 't' && (v[i][3] | 32) == 'h' && v[i][4] == '=') memcpy(v[i], "PATH", 4);
  for (unsigned long i = 0; i < vars; i++)
    if (!strncmp(v[i], "HOME=", 5)) home = 0, i = vars;
    else if (!strncmp(v[i], "USERPROFILE=", 12)) home = v[i] + 7;
  if (home) {
    v[vars++] = memcpy(text, "HOME=", 5);
    for (text += 5, home += 5; *home; home++) *text++ = *home == '\\' ? '/' : *home;
  }
  environ = v, __ftl_envp = (unsigned long*)v;
  if (__builtin_ftl_stack_protector()) __FTL_NR_getrandom((long)(tcb + 41), 7, 0, 0, 0, 0), __ftl_win_set_tcb(tcb);
  return start[0] = __ftl_argc, start[1] = (long)__ftl_argv, start[2] = (long)v, start;
}
