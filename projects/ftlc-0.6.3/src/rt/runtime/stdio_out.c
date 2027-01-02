// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#ifndef __FTL_TTY_CHECK
#define __FTL_TTY_CHECK(fd, buf) __builtin_syscall(__FTL_NR_ioctl, fd, 21505, (long)(buf))
#endif
#define __FTL_OBUF_SIZE 65536
char __ftl_obuf[__FTL_OBUF_SIZE];
long __ftl_olen;
int __ftl_tty = -1;
void* memchr(const void* s, int c, unsigned long n);
int __ftl_obuf_mode = 3;

int __ftl_stdout_is_tty(void) {
  if (__ftl_tty < 0) {
    char t[64];
    __ftl_tty = __FTL_TTY_CHECK(1, t) == 0;
  }
  return __ftl_tty;
}
__attribute__((noinline)) int __ftl_obuf_line(const char* s, long n) {
  if (__ftl_obuf_mode == 2) return 1;
  while (n > 0 && s[n - 1] != '\n') n--;
  if (n && __ftl_obuf_mode == 3) __ftl_obuf_mode = __ftl_stdout_is_tty();
  return n && __ftl_obuf_mode == 1;
}
int __ftl_threaded;
int __ftl_out_mu;
void __ftl_mutex_lock(int* m);
void __ftl_mutex_unlock(int* m);
extern __thread int __ftl_out_held;
#define __FTL_OUT_LOCKED(raw)                                     \
  if (__builtin_ftl_threads_used() && __ftl_threaded && !__ftl_out_held) { \
    __ftl_mutex_lock(&__ftl_out_mu);                              \
    raw();                                                        \
    __ftl_mutex_unlock(&__ftl_out_mu);                            \
  } else {                                                        \
    raw();                                                        \
  }
void __ftl_flush_raw(void);
void (*__ftl_osb_hook)(int);
#define __FTL_OSB(op) (__builtin_expect(__ftl_osb_hook != 0, 0) ? __ftl_osb_hook(op) : (void)0)
void __ftl_osb_take(void) { __FTL_OSB(0); }
static void __ftl_before_stderr_raw(void) {
  if (!__ftl_olen || !__ftl_stdout_is_tty()) return;
  long k = __ftl_olen;
  while (k > 0 && __ftl_obuf[k - 1] != '\n') k--;
  if (!k) return;
  long rest = __ftl_olen - k;
  __ftl_olen = k;
  __ftl_flush_raw();
  for (long i = 0; i < rest; i++) __ftl_obuf[i] = __ftl_obuf[k + i];
  __ftl_olen = rest;
}
void __ftl_before_stderr(void) {
  if (__ftl_olen && __ftl_stdout_is_tty()) __FTL_OUT_LOCKED(__ftl_before_stderr_raw)
}
int isatty(int fd) {
  char t[64];
  long r = __FTL_TTY_CHECK(fd, t);
  if (r < 0) errno = (int)-r;
  return r == 0;
}
long __ftl_osynced;
long __ftl_oflushed;
long __ftl_write_fd(long fd, const char* p, long n) {
  long off = 0;
  while (off < n) {
    long r = __builtin_syscall(__FTL_NR_write, fd, (long)(p + off), n - off);
    if (r == -4) continue;
    if (r <= 0) {
      if (r < 0) errno = (int)-r;
      break;
    }
    off += r;
  }
  return off;
}
int __ftl_std_err;
const char* __ftl_obase = __ftl_obuf;
void __ftl_flush_raw(void) {
  long off = 0;
  while (off < __ftl_olen) {
    long r = __builtin_syscall(__FTL_NR_write, 1, (long)(__ftl_obase + off), __ftl_olen - off);
    if (r <= 0) {
      __ftl_std_err |= 2;
      if (r < 0) errno = (int)-r;
      break;
    }
    off += r;
  }
  __ftl_oflushed += off;
  __ftl_olen = 0;
  __ftl_osynced = 0;
}
void __ftl_flush(void) {
  __FTL_OSB(0);
  __FTL_OUT_LOCKED(__ftl_flush_raw)
}

static void __ftl_flush_synced_raw(void) {
  long n = __ftl_osynced < __ftl_olen ? __ftl_osynced : __ftl_olen;
  if (n <= 0) return;
  long rest = __ftl_olen - n;
  __ftl_olen = n;
  __ftl_flush_raw();
  for (long i = 0; i < rest; i++) __ftl_obuf[i] = __ftl_obuf[n + i];
  __ftl_olen = rest;
}
void __ftl_flush_synced(void) { __FTL_OUT_LOCKED(__ftl_flush_synced_raw) }
int __ftl_sync_eager(void) { return __ftl_threaded || __ftl_stdout_is_tty(); }
//@cuda
//@else
int __ftl_ofile = -1;
int __ftl_endl_lazy(void) {
  if (__ftl_ofile < 0) __ftl_ofile = __builtin_syscall(__FTL_NR_lseek, 1, 0, 1) >= 0;
  return __ftl_ofile;
}
//@end-cuda
void (*__ftl_atexit_hook)(void);
int (*__ftl_fflush_hook)(void);
void (*__ftl_statics_hook)(void);
long* __ftl_static_seq_p;
void __ftl_statics_register(long* seq, void (*fn)(void)) {
  __ftl_static_seq_p = seq;
  __ftl_statics_hook = fn;
}
unsigned long long* __ftl_prof_live;
int __ftl_prof_lock;
static unsigned long long __ftl_prof_enter(void) {
  unsigned long long all = ~0ull, old = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&all, (long)&old, 8);
  __ftl_spin_lock(&__ftl_prof_lock);
  return old;
}
static void __ftl_prof_leave(unsigned long long old) {
  __ftl_spin_unlock(&__ftl_prof_lock);
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&old, 0, 8);
}
void __ftl_prof_thread(unsigned long long* c, long n) {
  unsigned long long mask = __ftl_prof_enter();
  c[n] = (unsigned long)__ftl_prof_live;
  __ftl_prof_live = c;
  __ftl_prof_leave(mask);
}
void __ftl_prof_thread_exit(unsigned long long* c, unsigned long long* total, long n) {
  unsigned long long mask = __ftl_prof_enter();
  for (long i = 0; i < n; i++) total[i] += c[i], c[i] = 0;
  for (unsigned long long** p = &__ftl_prof_live; *p; p = (unsigned long long**)&(*p)[n])
    if (*p == c) {
      *p = (unsigned long long*)(unsigned long)c[n];
      break;
    }
  __ftl_prof_leave(mask);
}
unsigned long __ftl_auxval(unsigned long type);
void __ftl_prof_write(const char* desc, long d, unsigned long long* total, long n, const char* path) {
  const char* env = getenv("FTLC_PROFILE");
  if (env && *env && !__ftl_auxval(23)) path = env;
  long size = d + n * 8, got = 0, k, pl = strlen(path), fd, atomic = 0;
  char* buf = (char*)__builtin_syscall(__FTL_NR_mmap, 0, size + 1, 3, 0x22, -1, 0);
  char tmp[4096 + 32];
  if ((long)buf < 0) return;
#ifdef __linux__
  for (;;) {
    long whole[4] = {1, 0, 0, 0}, st[32], now[32];
    while ((fd = __builtin_syscall(__FTL_NR_openat, -100, path, 0102 | 02000000, 0644)) == -4) {}
    if (fd < 0) return;
    while (__builtin_syscall(__FTL_NR_fcntl, fd, 38, (long)whole) == -4) {}
    if (__builtin_syscall(__FTL_NR_fstat, fd, (long)st) != 0 || (((unsigned*)st)[__FTL_STAT_MODE_WORD] & 0170000) != 0100000) break;
    k = __builtin_syscall(__FTL_NR_newfstatat, -100, (long)path, (long)now, 0x100);
    if (k == 0 && (((unsigned*)now)[__FTL_STAT_MODE_WORD] & 0170000) == 0120000) break;
    if (k == 0 && now[0] == st[0] && now[1] == st[1]) {
      atomic = pl <= 4096;
      break;
    }
    __builtin_syscall(__FTL_NR_close, fd);
  }
#else
  fd = __builtin_syscall(__FTL_NR_openat, -100, path, 0102 | 02000000, 0644);
  if (fd < 0) return;
#endif
  while (got <= size && ((k = __builtin_syscall(__FTL_NR_read, fd, buf + got, size + 1 - got)) > 0 || k == -4)) got += k > 0 ? k : 0;
  int same = got == size && memcmp(buf, desc, d) == 0;
  unsigned long long* c = (unsigned long long*)(buf + d);
  memcpy(buf, desc, d);
  for (long i = 0; i < n; i++) c[i] = (same ? c[i] : 0) + total[i];
  for (unsigned long long* t = __ftl_prof_live; t; t = (unsigned long long*)(unsigned long)t[n])
    for (long i = 0; i < n; i++) c[i] += t[i];
  long out = fd;
  if (atomic) {
    memcpy(tmp, path, pl);
    memcpy(tmp + pl, ".tmp", 5);
    out = __builtin_syscall(__FTL_NR_openat, -100, tmp, 01101 | 02000000, 0644);
    if (out < 0) atomic = 0, out = fd;
  }
  if (!atomic) {
    if (!same) __builtin_syscall(__FTL_NR_ftruncate, fd, 0);
    __builtin_syscall(__FTL_NR_lseek, fd, 0, 0);
  }
  for (got = 0; got < size && ((k = __builtin_syscall(__FTL_NR_write, out, buf + got, size - got)) > 0 || k == -4);) got += k > 0 ? k : 0;
  if (atomic) {
    __builtin_syscall(__FTL_NR_close, out);
    if (got != size || __builtin_syscall(__FTL_NR_renameat2, -100, tmp, -100, path, 0) != 0)
      __builtin_syscall(__FTL_NR_unlinkat, -100, tmp, 0);
  }
  __builtin_syscall(__FTL_NR_close, fd);
}
void __ftl_prof_flush(const char* desc, long d, unsigned long long* total, long n, const char* path) {
  unsigned long long mask = __ftl_prof_enter();
  for (unsigned long long* t = __ftl_prof_live; t; t = (unsigned long long*)(unsigned long)t[n])
    for (long i = 0; i < n; i++) total[i] += t[i], t[i] = 0;
  const char* env = getenv("FTLC_PROFILE");
  if (env && *env && !__ftl_auxval(23)) path = env;
  long fd = __builtin_syscall(__FTL_NR_openat, -100, path, 0101 | 02000000, 0644);
  if (fd >= 0) {
    __builtin_syscall(__FTL_NR_close, fd);
    __ftl_prof_write(desc, d, total, n, path);
  } else {
    const char* part[] = {"ftlc: cannot write the profile ", path, ": ", strerror((int)-fd), "\n"};
    for (int i = 0; i < 5; i++) __builtin_syscall(__FTL_NR_write, 2, part[i], strlen(part[i]));
  }
  for (long i = 0; i < n; i++) total[i] = 0;
  __ftl_prof_leave(mask);
}
void __ftl_prof_fork(unsigned long long* c, unsigned long long* total, long n, int child) {
  if (!child) return;
  __ftl_prof_lock = 0;
  __ftl_prof_live = c;
  for (long i = 0; i < n; i++) total[i] = c[i] = 0;
  c[n] = 0;
}
#if defined(__APPLE__)
int __ftl_dl_opened;
void __darwin_exit(int);
#endif
void __ftl_exit(int code) {
  if (__ftl_statics_hook) {
    __ftl_statics_hook();
    __ftl_statics_hook = 0;
  }
  if (__ftl_atexit_hook) __ftl_atexit_hook();
  if (__ftl_fflush_hook) __ftl_fflush_hook();
  __ftl_flush();
#if defined(__APPLE__)
  if (__builtin_ftl_written(__ftl_dl_opened) && __ftl_dl_opened) __darwin_exit(code);
#endif
  __builtin_syscall(__FTL_NR_exit_group, code);
}
void exit(int code) {
  if (__builtin_ftl_glibc_bridge()) __builtin_ftl_glibc_bridge_exit(code);
  __ftl_exit(code);
}

void __ftl_str_push(struct __ftl_string* s, int c);
void __ftl_str_append_raw(struct __ftl_string* s, const char* p, long n);
__thread struct __ftl_string* __ftl_cap;
__thread struct __ftl_string** __ftl_cap_stack;
__thread int __ftl_cap_room;
__thread int __ftl_cap_depth;
static __thread int __ftl_fmt_fail;
__thread struct __ftl_string* __ftl_sink_cap;
__thread char* __ftl_sink_p;
__thread unsigned long __ftl_sink_room;
__thread long __ftl_sink_n;
__attribute__((noinline)) void __ftl_sink_put(const char* s, long n) {
  unsigned long k = (unsigned long)n < __ftl_sink_room ? (unsigned long)n : __ftl_sink_room;
  char* p = __ftl_sink_p;
  if (k > 16) {
    __ftl_sink_p = p + k, __ftl_sink_room -= k, __ftl_sink_n += n;
    memcpy(p, s, k);
    return;
  }
  if (k >= 8) {
    unsigned long a, b;
    memcpy(&a, s, 8), memcpy(&b, s + k - 8, 8);
    memcpy(p, &a, 8), memcpy(p + k - 8, &b, 8);
  } else if (k >= 4) {
    unsigned a, b;
    memcpy(&a, s, 4), memcpy(&b, s + k - 4, 4);
    memcpy(p, &a, 4), memcpy(p + k - 4, &b, 4);
  } else if (k) {
    char a = s[0], b = s[k >> 1], c = s[k - 1];
    p[0] = a, p[k >> 1] = b, p[k - 1] = c;
  }
  __ftl_sink_p = p + k, __ftl_sink_room -= k, __ftl_sink_n += n;
}
void __ftl_cap_begin(struct __ftl_string* s) {
  int d = __ftl_cap_depth++;
  if (d == __ftl_cap_room) {
    __ftl_cap_room = d ? d * 2 : 16;
    __ftl_cap_stack = (struct __ftl_string**)realloc(__ftl_cap_stack, sizeof(void*) * (unsigned long)__ftl_cap_room);
  }
  __ftl_cap_stack[d] = __ftl_cap;
  __ftl_cap = s;
}
void __ftl_cap_end(void) { __ftl_cap = __ftl_cap_stack[--__ftl_cap_depth]; }
int __ftl_cap_level(void) { return __ftl_cap_depth; }
void __ftl_cap_unwind(int level) {
  while (__ftl_cap_depth > level) __ftl_cap_end();
}

void __ftl_put_buf(const char* s, long n);
__thread int __ftl_out_held;
void __ftl_put_shared(const char* s, long n) {
  if (__ftl_out_held) {
    __ftl_put_buf(s, n);
    return;
  }
  __ftl_mutex_lock(&__ftl_out_mu);
  __ftl_put_buf(s, n);
  __ftl_mutex_unlock(&__ftl_out_mu);
}
__attribute__((noinline)) void __ftl_out_begin(void) {
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    if (__ftl_out_held++) return;
    __ftl_mutex_lock(&__ftl_out_mu);
  }
}
__attribute__((noinline)) void __ftl_out_end(void) {
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    if (--__ftl_out_held) return;
    if (__ftl_obuf_mode && __ftl_olen && __ftl_obuf_line(__ftl_obuf, __ftl_olen)) __ftl_flush_raw();
    __ftl_mutex_unlock(&__ftl_out_mu);
  }
}
void __ftl_put_char(int c) {
  if (__builtin_ftl_written(__ftl_cap) && __ftl_cap) {
    if (__ftl_cap == __ftl_sink_cap) {
      if (__ftl_sink_room) *__ftl_sink_p++ = (char)c, __ftl_sink_room--;
      __ftl_sink_n++;
    } else {
      __ftl_str_push(__ftl_cap, c);
    }
    return;
  }
  __FTL_OSB(0);
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    char b = (char)c;
    __ftl_put_shared(&b, 1);
    return;
  }
  if (__ftl_olen == __FTL_OBUF_SIZE) __ftl_flush();
  __ftl_obuf[__ftl_olen++] = (char)c;
  if (__ftl_obuf_mode && __ftl_obuf_line(__ftl_obuf + __ftl_olen - 1, 1)) __ftl_flush();
}
__attribute__((noinline)) void __ftl_put_str(const char* s, long n) {
  if (__builtin_ftl_written(__ftl_cap) && __ftl_cap) {
    if (__ftl_cap == __ftl_sink_cap) __ftl_sink_put(s, n);
    else __ftl_str_append_raw(__ftl_cap, s, n);
    return;
  }
  __FTL_OSB(0);
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    __ftl_put_shared(s, n);
    return;
  }
  if (n > __FTL_OBUF_SIZE - __ftl_olen) {
    __ftl_flush();
    if (n > __FTL_OBUF_SIZE) {
      __ftl_obase = s, __ftl_olen = n;
      __ftl_flush_raw();
      __ftl_obase = __ftl_obuf;
      return;
    }
  }
  memcpy(__ftl_obuf + __ftl_olen, s, (unsigned long)n);
  __ftl_olen += n;
  if (__ftl_obuf_mode && __ftl_obuf_line(s, n)) __ftl_flush();
}
void __ftl_put_buf(const char* s, long n) {
  if (n > __FTL_OBUF_SIZE - __ftl_olen) {
    __ftl_flush_raw();
    if (n > __FTL_OBUF_SIZE) {
      long w = __ftl_write_fd(1, s, n);
      __ftl_oflushed += w;
      if (w < n) __ftl_std_err |= 2;
      return;
    }
  }
  memcpy(__ftl_obuf + __ftl_olen, s, (unsigned long)n);
  __ftl_olen += n;
  if (__ftl_obuf_mode && !__ftl_out_held && __ftl_obuf_line(s, n)) __ftl_flush_raw();
}
unsigned long strlen(const char* s);
void __ftl_put_fmt_cstr(const char* s) { s = s ? s : "(null)"; __ftl_put_str(s, strlen(s)); }
void __ftl_pad(int c, long n) {
  const char* run = c == '0' ? "00000000000000000000000000000000" : "                                ";
  if (c != '0' && c != ' ') {
    while (n-- > 0) __ftl_put_char(c);
    return;
  }
  for (; n > 0; n -= 32) __ftl_put_str(run, n < 32 ? n : 32);
}
static const char __ftl_dig2[201] =
    "00010203040506070809101112131415161718192021222324252627282930313233343536373839"
    "40414243444546474849505152535455565758596061626364656667686970717273747576777879"
    "8081828384858687888990919293949596979899";
int __ftl_fmt_u64(char* b, unsigned long v) {
  const char* d2 = __ftl_dig2;
  int i = 24;
  while (v >= 100) {
    unsigned long q = v / 100;
    long r = (long)(v - q * 100) * 2;
    i -= 2;
    b[i] = d2[r];
    b[i + 1] = d2[r + 1];
    v = q;
  }
  if (v >= 10) {
    i -= 2;
    b[i] = d2[v * 2];
    b[i + 1] = d2[v * 2 + 1];
  } else {
    b[--i] = (char)('0' + v);
  }
  return i;
}
static void __ftl_put_dec(unsigned long u, int neg) {
  char b[48];
  int i = __ftl_fmt_u64(b, u);
  if (neg) b[--i] = '-';
  if (!__ftl_cap) __FTL_OSB(0);
  if (!__ftl_cap && !__ftl_threaded && !__ftl_obuf_mode && __ftl_olen <= __FTL_OBUF_SIZE - 24) {
    memcpy(__ftl_obuf + __ftl_olen, b + i, 24);
    __ftl_olen += 24 - i;
    return;
  }
  __ftl_put_str(b + i, 24 - i);
}
void __ftl_put_u64(unsigned long v) { __ftl_put_dec(v, 0); }
void __ftl_put_i64(long v) { __ftl_put_dec(v < 0 ? 0UL - (unsigned long)v : (unsigned long)v, v < 0); }
__attribute__((noinline)) void __ftl_put_i32(int v) { __ftl_put_dec(v < 0 ? 0U - (unsigned)v : (unsigned)v, v < 0); }
void __ftl_emit_padded(const char* prefix, long plen, const char* body, long blen, int width, int flags, int zeroOk) {
  long len = plen + blen;
  if (!(flags & 1) && !((flags & 2) && zeroOk)) __ftl_pad(' ', width - len);
  if (plen) __ftl_put_str(prefix, plen);
  if (!(flags & 1) && (flags & 2) && zeroOk) __ftl_pad('0', width - len);
  __ftl_put_str(body, blen);
  if (flags & 1) __ftl_pad(' ', width - len);
}
static int __ftl_fmt_sign(char* pre, int neg, int flags) {
  if (neg) pre[0] = '-';
  else if (flags & 4) pre[0] = '+';
  else if (flags & 8) pre[0] = ' ';
  else return 0;
  return 1;
}
static void __ftl_fmt_nonfinite(const char* pre, int plen, int nan, int width, int flags) {
  const char* s = nan ? ((flags & 64) ? "NAN" : "nan") : ((flags & 64) ? "INF" : "inf");
  __ftl_emit_padded(pre, plen, s, 3, width, flags, 0);
}
__attribute__((noinline)) static void __ftl_put_fmt_int_w(long v, int width, int flags) {
  char t[48];
  unsigned long u = (unsigned long)v;
  int neg = !(flags & 16) && v < 0, i = 28, e = 48;
  if (neg) u = 0UL - u;
  if (flags & 32) {
    const char* digs = (flags & 64) ? "0123456789ABCDEF" : "0123456789abcdef";
    i = 48;
    do t[--i] = digs[u & 15], u >>= 4;
    while (u);
  } else {
    e = 28 + __ftl_u64_dec(u, t + 28);
  }
  int z = flags & 2, s;
  if (neg && !z) t[--i] = '-';
  memcpy(t + i - 24, z ? "000000000000000000000000" : "                        ", 24);
  s = e - width < i ? e - width : i;
  if (neg && z) t[s = s < i ? s : i - 1] = '-';
  __ftl_put_str(t + s, e - s);
}
int __ftl_u64_dec(unsigned long v, char* p);
void __ftl_put_fmt_int(long v, int width, int flags, int prec) {
  if (!width && prec < 0 && !(flags & (4 | 8 | 32 | 128 | 2048))) {
    char t[24];
    int k = 0;
    unsigned long u = (unsigned long)v;
    if (!(flags & 16) && v < 0) {
      t[k++] = '-';
      u = 0UL - u;
    }
    k += __ftl_u64_dec(u, t + k);
    __ftl_put_str(t, k);
    return;
  }
  if (prec < 0 && (unsigned)width <= 24 && !(flags & (1 | 4 | 8 | 128 | 256 | 2048))) {
    __ftl_put_fmt_int_w(v, width, flags);
    return;
  }
  char sb[80];
  if (prec > 2147483647 - 72) { errno = __ftl_fmt_fail = 75; return; }
  int cap = prec > 70 ? prec + 72 : 80;
  char* b = cap > 80 ? (char*)malloc((unsigned long)cap) : sb;
  if (!b) { errno = __ftl_fmt_fail = 12; return; }
  char pre[4];
  int plen = 0;
  int i = cap;
  unsigned long u;
  int neg = 0;
  if (flags & 16) {
    u = (unsigned long)v;
  } else if (v < 0) {
    neg = 1;
    u = 0UL - (unsigned long)v;
  } else {
    u = (unsigned long)v;
  }
  unsigned long base = (flags & 32) ? 16 : (flags & 128) ? 8 : (flags & 2048) ? 2 : 10;
  const char* digs = (flags & 64) ? "0123456789ABCDEF" : "0123456789abcdef";
  int isZero = u == 0;
  if (!(prec == 0 && u == 0)) {
    if (base == 10) {
      char t[24];
      int k = __ftl_u64_dec(u, t);
      i -= k;
      memcpy(b + i, t, (unsigned long)k);
    } else {
      int sh = base == 16 ? 4 : base == 8 ? 3 : 1;
      do {
        b[--i] = digs[u & (base - 1)];
        u >>= sh;
      } while (u);
    }
  }
  while (cap - i < prec) b[--i] = '0';
  plen += __ftl_fmt_sign(pre + plen, neg, flags);
  if ((flags & 256) && base == 16 && !isZero) {
    pre[plen++] = '0';
    pre[plen++] = (flags & 64) ? 'X' : 'x';
  }
  if ((flags & 256) && base == 2 && !isZero) {
    pre[plen++] = '0';
    pre[plen++] = (flags & 64) ? 'B' : 'b';
  }
  if ((flags & 256) && base == 8 && (i == cap || b[i] != '0')) b[--i] = '0';
  __ftl_emit_padded(pre, plen, b + i, cap - i, width, flags, prec < 0);
  if (b != sb) free(b);
}
__attribute__((noinline)) void __ftl_put_fmt_i32(int v, int width, int flags, int prec) {
  __ftl_put_fmt_int(v, width, flags, prec);
}
void __ftl_put_fmt_char(int c, int width, int flags) {
  char b[1];
  b[0] = (char)c;
  __ftl_emit_padded("", 0, b, 1, width, flags & 1, 0);
}
__attribute__((noinline)) const char* __ftl_null_str(int prec) { return prec < 0 || prec >= 6 ? "(null)" : ""; }
__attribute__((noinline)) static long __ftl_prec_len(const char* s, long prec) {
  long n = 0;
  while (n < prec && n < 32 && s[n]) n++;
  if (n == 32 && n < prec) n += (long)strnlen(s + 32, (unsigned long)(prec - 32));
  return n;
}
void __ftl_put_fmt_str(const char* s, int width, int flags, int prec) {
  if (!s) s = __ftl_null_str(prec);
  long n = prec < 0 ? (long)strlen(s) : __ftl_prec_len(s, prec);
  __ftl_emit_padded("", 0, s, n, width, flags & 1, 0);
}

static const double __ftl_p10[23] = {1e0, 1e1, 1e2, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8, 1e9, 1e10, 1e11, 1e12, 1e13, 1e14,
    1e15, 1e16, 1e17, 1e18, 1e19, 1e20, 1e21, 1e22};
__thread char __ftl_dg[1500];
__thread unsigned int __ftl_big[130];
static void __ftl_big_mul(unsigned int* b, int* n, unsigned int m) {
  unsigned long carry = 0;
  for (int i = 0; i < *n; i++) {
    unsigned long t = (unsigned long)b[i] * m + carry;
    b[i] = (unsigned int)(t % 1000000000UL);
    carry = t / 1000000000UL;
  }
  while (carry) {
    b[(*n)++] = (unsigned int)(carry % 1000000000UL);
    carry /= 1000000000UL;
  }
}
static int __ftl_big_set(unsigned int* b, unsigned long v) {
  int n = 0;
  while (v) {
    b[n++] = (unsigned int)(v % 1000000000UL);
    v /= 1000000000UL;
  }
  return n;
}
static int __ftl_big_to_decimal(const unsigned int* limbs, int nlimbs, char* out, int min_width) {
  int n = 0;
  for (int i = nlimbs - 1; i >= 0; i--) {
    unsigned int l = limbs[i];
    char d[9];
    for (int k = 8; k >= 0; k--) {
      d[k] = (char)('0' + l % 10);
      l /= 10;
    }
    for (int k = 0; k < 9; k++)
      if (n || d[k] != '0') out[n++] = d[k];
  }
  if (n < min_width) {
    for (int k = n - 1; k >= 0; k--) out[k + min_width - n] = out[k];
    for (int k = 0; k < min_width - n; k++) out[k] = '0';
    n = min_width;
  }
  return n;
}
static int __ftl_dec_expand(unsigned int* b, char* dg, int* dint, unsigned long m, int e2) {
  int bn, dn;
  if (e2 >= 0) {
    bn = __ftl_big_set(b, m);
    int k = e2;
    while (k >= 29) { __ftl_big_mul(b, &bn, 536870912U); k -= 29; }
    if (k) __ftl_big_mul(b, &bn, 1U << k);
    return *dint = __ftl_big_to_decimal(b, bn, dg, 1);
  }
  int k = -e2;
  unsigned long ip = k >= 64 ? 0 : m >> k;
  unsigned long fr = k >= 64 ? m : m & ((1UL << k) - 1);
  bn = __ftl_big_set(b, ip);
  dn = *dint = __ftl_big_to_decimal(b, bn, dg, 1);
  if (fr == 0) {
    for (int i = 0; i < k; i++) dg[dn++] = '0';
    return dn;
  }
  bn = __ftl_big_set(b, fr);
  int r = k;
  while (r >= 13) { __ftl_big_mul(b, &bn, 1220703125U); r -= 13; }
  unsigned int p5 = 1;
  while (r-- > 0) p5 *= 5;
  if (p5 > 1) __ftl_big_mul(b, &bn, p5);
  return dn + __ftl_big_to_decimal(b, bn, dg + dn, k);
}
static __thread int __ftl_fmt_rmode;
static int __ftl_dec_round(char* dg, int* dn, int keep, int rmode) {
  if (keep >= *dn) {
    while (*dn < keep) dg[(*dn)++] = '0';
    return 0;
  }
  if (keep < 0) return 0;
  int up = 0;
  char c = dg[keep];
  if (rmode) {
    for (int i = keep; i < *dn && rmode == 1; i++)
      if (dg[i] != '0') { up = 1; break; }
  } else if (c > '5') up = 1;
  else if (c == '5') {
    int rest = 0;
    for (int i = keep + 1; i < *dn; i++)
      if (dg[i] != '0') { rest = 1; break; }
    if (rest) up = 1;
    else up = keep > 0 ? (dg[keep - 1] - '0') & 1 : 0;
  }
  *dn = keep;
  if (!up) return 0;
  for (int i = keep - 1; i >= 0; i--) {
    if (dg[i] == '9') dg[i] = '0';
    else { dg[i]++; return 0; }
  }
  return 1;
}
static const unsigned long __ftl_p10x[20] = {1UL, 10UL, 100UL, 1000UL, 10000UL, 100000UL, 1000000UL, 10000000UL,
    100000000UL, 1000000000UL, 10000000000UL, 100000000000UL, 1000000000000UL, 10000000000000UL, 100000000000000UL,
    1000000000000000UL, 10000000000000000UL, 100000000000000000UL, 1000000000000000000UL, 10000000000000000000UL};
unsigned long __ftl_mul128(unsigned long a, unsigned long b, unsigned long* lo) {
  *lo = a * b;
  return __builtin_ftl_mulhi_u64(a, b);
}
static int __ftl_round_shift(unsigned long hi, unsigned long lo, int k, unsigned long* q) {
  unsigned long qq, rh, rl, hh, hl;
  if (k < 64) {
    if (hi >> k) return 0;
    qq = (lo >> k) | (hi << (63 - k) << 1);
    rh = 0;
    rl = lo & ((1UL << k) - 1);
    hh = 0;
    hl = 1UL << (k - 1);
  } else {
    int s = k - 64;
    qq = s ? hi >> s : hi;
    rh = s ? hi & ((1UL << s) - 1) : 0;
    rl = lo;
    hh = s ? 1UL << (s - 1) : 0;
    hl = s ? 0 : 1UL << 63;
  }
  int c = rh != hh ? (rh > hh ? 1 : -1) : rl != hl ? (rl > hl ? 1 : -1) : 0;
  if (c > 0 || (c == 0 && (qq & 1))) {
    if (qq == ~0UL) return 0;
    qq++;
  }
  *q = qq;
  return 1;
}
static int __ftl_scaled_round(unsigned long mant, int e2, int j, unsigned long* r) {
  if (j >= 0) {
    if (j > 19) return 0;
    if (e2 >= 0) {
      if (e2 > 10) return 0;
      unsigned long hi, lo;
      hi = __ftl_mul128(mant << e2, __ftl_p10x[j], &lo);
      if (hi) return 0;
      *r = lo;
      return 1;
    }
    if (-e2 >= 128) return *r = 0, 1;
    unsigned long hi, lo;
    hi = __ftl_mul128(mant, __ftl_p10x[j], &lo);
    return __ftl_round_shift(hi, lo, -e2, r);
  }
  if (-j > 19 || e2 > 10) return 0;
  unsigned long D = __ftl_p10x[-j], I;
  int frac = 0;
  if (e2 >= 0) I = mant << e2;
  else if (-e2 >= 64) I = 0, frac = mant != 0;
  else I = mant >> -e2, frac = (mant & ((1UL << -e2) - 1)) != 0;
  unsigned long q = I / D, rem = I - q * D;
  if (rem * 2 > D || (rem * 2 == D && (frac || (q & 1)))) q++;
  *r = q;
  return 1;
}
__attribute__((always_inline)) static int __ftl_mul_pow10(unsigned long c, int ec, int j, unsigned long* r) {
  static const union { char s[545]; unsigned long w[68]; } tb = {
  "\xd0\x38\x82\x47\x97\xb8\x00\xfd\xb4\x22\x55\x95\x98\xb0\x20\x89\xca\xc6\x9a\xc7\x17\xfe\x70\xab\x06\xf4\xaa\x48\x0a\x63\xbd\x6d"
  "\xc9\x22\x5c\x8f\x24\xad\x58\xe8\x68\xff\x9c\x8f\x0f\x40\xb3\xd1\xb5\xc9\xa6\xad\x8f\xac\x71\x9d\xa9\xb4\x3d\x60\xc3\x3f\x77\x6f"
  "\xd6\xe1\x32\xcf\xcd\x5f\x60\xd5\x64\x0a\x88\x90\x9a\x4a\x1e\xfb\x4f\x98\x48\x38\x6f\xea\x96\x90\x21\x76\xef\x5d\xc8\xd2\xf0\x3f"
  "\xfc\x60\xbd\x77\xaa\x90\xf4\xc3\x9c\x8a\x06\x11\x44\xfc\xdb\xbe\x3b\x3f\xc6\xd2\xdf\xd4\xc8\x84\x73\xe0\x41\x00\xf4\xd9\xec\x29"
  "\x93\xa0\x73\xdb\x93\xe0\xf4\xb3\x56\x0f\x69\x65\x67\x21\xed\x59\x26\xf1\xc3\xde\x93\xf8\xe2\xf3\xfa\xcc\xef\xc3\xa3\xdb\x89\x5a"
  "\xfe\xb8\xed\x1e\xfe\x94\x43\xa5\x28\x88\x65\xee\xb4\x4e\x97\xc2\xbd\x7e\x29\x70\x24\x77\xf9\xdf\xf7\x56\xbc\x93\x2b\x7e\x78\x59"
  "\xa5\x19\x09\x6b\xba\x60\xc5\x97\x1a\xd4\x67\xc9\x9f\x87\xcd\xdc\xb6\x31\x31\x65\x55\x25\xb0\xcd\x4d\x79\x06\xcb\x12\xf4\x92\x37"
  "\xc6\xe2\xbc\xba\x3b\x31\x61\x8b\x15\xa0\x3d\x3b\x4b\xac\x23\x23\xea\x1a\x11\x92\x64\x08\xe5\xbc\x84\xf5\xbc\xa6\x1c\xbb\xf4\x88"
  "\x00\x00\x00\x00\x00\x00\x00\x80\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x62\xac\xc5\xeb\x78\xad\x00\x00\x00\x00\x00\x00\x00\x00"
  "\xfd\x25\xe5\x1a\x8e\x4f\x19\xeb\x00\x00\x00\x00\x08\xab\xcf\x5d\x45\x22\x9a\x17\x26\x27\x4f\x9f\x90\x65\x94\x2c\x42\x62\xd7\x01"
  "\xfb\xf7\xda\x87\x8f\x7a\xe7\xd7\x06\xe9\x7b\xc9\x5e\x74\x33\xdc\x58\xe7\x1b\xa6\x2c\x69\x4d\x92\x56\x9c\x5f\x70\x26\x26\x3c\x59"
  "\x1d\x51\xa1\x01\x35\xd6\x46\xc6\xb8\x01\x15\x54\xfd\xe1\x81\xb2\xc2\xc5\x9b\x5b\x92\x86\x5b\x86\xb2\xa9\x45\xba\x92\x23\x8a\x0b"
  "\xaa\x17\xe6\x7f\x2b\xa1\x16\xb6\x09\x60\x4d\x31\x6b\x98\x7b\x57\x5b\x9f\x98\xa3\x72\x9a\xc6\xf6\x45\x3d\x27\x57\x9e\x54\xad\x8a"
  "\x6c\xd1\x12\xbb\xbe\xc6\x38\xa7\xdb\x61\x65\x01\xac\xf8\x28\xb4\x3a\x30\x1f\x97\xdc\xb5\xa0\xe2\x1d\xd6\x0f\x84\x64\xae\x44\x2e"
  "\x65\x17\xbf\xd6\xf3\xa6\x91\x99\x29\xef\xa8\xe0\xa1\x6d\xca\xac\x2c\x84\x57\xa6\x10\xef\x1f\xd0\x85\x2d\x43\xb0\x69\x75\x2b\x2d"
  "\xb2\x7e\x63\x55\x34\xe3\x07\x8d\xe8\xe1\x23\x64\x7b\x48\x0b\xdb\x2c\xdd\xac\x03\x40\xe4\x21\xbf\xc3\x56\xbd\xe6\x63\x0a\x47\xe0"
  "\x75\xe3\xcc\xf2\x29\x2f\x84\x81\x40\x66\xd4\x00\x83\x15\xa1\xe6\x6a\xee\xf0\x9b\x3b\x02\x87\xaf\xb4\x80\x86\x7f\x7c\xad\x8f\xeb"};
  unsigned i = (unsigned)(j + 320) / 20, k = (unsigned)(j + 320) - i * 20;
  unsigned long f = __ftl_p10x[k], h0, h1, w1, w2, a;
  int z = __builtin_clzll(f);
  f <<= z;
  if (i == 16) w2 = __ftl_mul128(c, f >> 1, &w1);
  else {
    h1 = __ftl_mul128(tb.w[2 * i], f, &h0);
    a = __builtin_ftl_mulhi_u64(tb.w[2 * i + 1], f);
    h0 += a, h1 += h0 < a;
    w2 = __ftl_mul128(c, h1, &w1);
    a = __builtin_ftl_mulhi_u64(c, h0);
    w1 += a, w2 += w1 < a;
  }
  w1 += 2, w2 += w1 < 2;
  int s = z - 65 - ec - ((((int)i * 20 - 320) * 217706) >> 16);
  a = w2 >> (s - 1);
  *r = (a + 1) >> 1;
  if (w1 > 2 || (w2 & ((1UL << (s - 1)) - 1)) || !(a & 1)) return 1;
  *r &= ~1UL;
  return j >= -22 && j <= 26;
}
__attribute__((noinline)) static unsigned long __ftl_fast_digits(double x, int P, int* ex) {
  unsigned long bits = *(unsigned long*)&x, c = bits << 11;
  int be = (int)(bits >> 52);
  if (be >= 2047 || P < 1 || P > 18 || __ftl_fmt_rmode) return 0;
  if (be) c |= 1UL << 63, be -= 1023;
  else {
    if (!c) return 0;
    int z = __builtin_clzll(c);
    c <<= z, be = -1022 - z;
  }
  long l = ((long)be << 20) + (long)(c << 1 >> 44);
  int X = (int)((l * (1292913986L + (l < 0))) >> 52);
  unsigned long v;
  for (;; X++) {
    if (!__ftl_mul_pow10(c, be - 63, P - 1 - X, &v)) return 0;
    if (v < __ftl_p10x[P]) break;
  }
  *ex = X;
  return v;
}
static int __ftl_exp_out(char* buf, int n, int x, int upper) {
  buf[n++] = upper ? 'E' : 'e';
  buf[n++] = x < 0 ? '-' : '+';
  int a = x < 0 ? -x : x;
  if (a >= 1000) buf[n++] = (char)('0' + a / 1000);
  if (a >= 100) buf[n++] = (char)('0' + a / 100 % 10);
  buf[n++] = (char)('0' + a / 10 % 10);
  buf[n++] = (char)('0' + a % 10);
  return n;
}
static __thread char __ftl_ldg[22000];
static __thread unsigned int __ftl_lbig[2500];
#define __FTL_LD_PREC 16510
static int __ftl_mulhi_128(const unsigned long* a, const unsigned long* b, unsigned long* r) {
  unsigned long l, h = __ftl_mul128(a[0], b[0], &l);
  unsigned long x = __builtin_ftl_mulhi_u64(a[0], b[1]), y = __builtin_ftl_mulhi_u64(a[1], b[0]);
  l += x, h += l < x;
  l += y, h += l < y;
  int z = !(h >> 63);
  r[0] = h << z | (l >> 63 & (unsigned long)z), r[1] = l << z;
  return z;
}
static int __ftl_ld_pow10(int q, unsigned long* g) {
  static const unsigned long coarse[24][2] = {
    {11470498431835514044UL, 17139446556816932568UL}, {13395185797904429922UL, 13680578861542713059UL},
    {15642825255298684824UL, 12172666691698088780UL}, {18267606411707362315UL, 5787944831801041715UL},
    {10666405798403203685UL, 5426243050445487622UL}, {12456170785822824913UL, 17024100792902734033UL},
    {14546248621894116172UL, 5137266535116401280UL}, {16987030172288948933UL, 1375117128819910938UL},
    {9918680808189048078UL, 7819283672493662453UL}, {11582981601483942177UL, 7935200802038852296UL},
    {13526543032773672749UL, 7875289095414864909UL}, {15796223521069679172UL, 9567444198680456828UL},
    {9223372036854775808UL, 0UL}, {10771003792996955091UL, 12099655457766806583UL},
    {12578319756070083561UL, 9730745556445007669UL}, {14688893526229184641UL, 13742729710737984311UL},
    {17153610117183879308UL, 3260730320187665276UL}, {10015946385850402121UL, 2176409716387047111UL},
    {11696567815043613180UL, 17338427607494047961UL}, {13659188396334284141UL, 6226056361651926556UL},
    {15951126056533488631UL, 10784451562526769944UL}, {9313819206846331861UL, 17450973772354206882UL},
    {10876627507095459665UL, 9839409379426382903UL}, {12701666555986589159UL, 6411153208814839495UL},
  };
  static const unsigned long mid[16][2] = {
    {9223372036854775808UL, 0UL}, {9313225746154785156UL, 4611686018427387904UL},
    {9403954806578300063UL, 13833071299956122020UL}, {9495567745759798747UL, 8729779031470891258UL},
    {9588073174409622174UL, 280014188641050032UL}, {9681479787123295682UL, 831516194300602802UL},
    {9775796363198734982UL, 10447019433382447171UL}, {9871031767461413346UL, 4908902581746016003UL},
    {9967194951097567535UL, 9420804127960246896UL}, {10064294952495520794UL, 1932195658189984910UL},
    {10162340898095201970UL, 15783789013848285672UL}, {10261342003245940623UL, 6273243709394548296UL},
    {10361307573072618726UL, 2394313059052595122UL}, {10462247003350260393UL, 3174449349275028492UL},
    {10564169781387141817UL, 2031245877620465631UL}, {10667085486916504429UL, 2667597439137445775UL},
  };
  int n = q + 5376, f = n % 28, i = n / 28 % 16;
  const unsigned long* c = coarse[n / 448];
  g[0] = c[0], g[1] = c[1];
  if (i) __ftl_mulhi_128(c, mid[i], g);
  if (f) {
    unsigned long p[2] = {1, 0};
    for (int k = 0; k < f; k++) p[0] *= 5;
    p[0] <<= __builtin_clzl(p[0]);
    __ftl_mulhi_128(g, p, g);
  }
  return (int)((q * 3652498566964L) >> 40);
}
unsigned long __ftl_div128(unsigned long n1, unsigned long n0, unsigned long d, unsigned long* r);
static int __ftl_ld_scale(unsigned long m, int e2, unsigned long* hl, unsigned long* half) {
  unsigned long g[2], l, h;
  int K = 36 - (int)(((e2 + 63) * 330985980542L) >> 40), s = 63 - e2 - __ftl_ld_pow10(K, g);
  h = __ftl_mul128(m, g[0], &l);
  unsigned long x = __builtin_ftl_mulhi_u64(m, g[1]);
  l += x, h += l < x;
  if (s) l = l >> s | h << (64 - s), h >>= s;
  *half = g[0] >> (1 + s);
  hl[0] = __ftl_div128(h, l, 10000000000000000000UL, &hl[1]);
  return K;
}
__attribute__((noinline)) static int __ftl_gen_exact(unsigned long m, int e2, int fix, int P, int ld, int* X,
                                                     char** ds) {
  if (!ld && !__ftl_fmt_rmode && fix && P && P <= 19 && e2 < 0 && e2 >= -52) {
    unsigned long ip = m >> -e2, r, lo, hi = __ftl_mul128(m & ((1UL << -e2) - 1), __ftl_p10x[P], &lo);
    __ftl_round_shift(hi, lo, -e2, &r);
    if (r >= __ftl_p10x[P]) r = 0, ip++;
    int n = __ftl_u64_dec(ip, __ftl_dg);
    *X = n - 1;
    for (int i = n + P; i-- > n; r /= 10) __ftl_dg[i] = (char)('0' + r % 10);
    return n + P;
  }
  char* dg = __ftl_dg;
  unsigned int* big = __ftl_big;
  if (P > (ld ? __FTL_LD_PREC : 1100)) P = ld ? __FTL_LD_PREC : 1100;
  if (__builtin_ftl_x87_ld_used() && ld) *ds = dg = __ftl_ldg, big = __ftl_lbig;
  int dint, dn = __ftl_dec_expand(big, dg, &dint, m, e2), z = 0;
  if (!fix)
    while (dg[z] == '0') z++;
  if (__ftl_dec_round(dg, &dn, fix ? dint + P : z + P, __ftl_fmt_rmode)) {
    dg[0] = '1';
    *X = dint;
    return 1;
  }
  for (z = 0; z < dn && dg[z] == '0'; z++) {}
  if (z == dn) return 0;
  *X = dint - 1 - z;
  *ds = dg + z;
  return fix || dn - z < P ? dn - z : P;
}
__attribute__((always_inline)) static int __ftl_gen(double x, unsigned long m, int e2, int fix, int P, int ld, int* X,
                                                    char** ds) {
  unsigned long r;
  *X = 0;
  *ds = __ftl_dg;
  if (!m) return 0;
  if (!ld && !__ftl_fmt_rmode && (fix ? P <= 19 && __ftl_scaled_round(m, e2, P, &r) : (r = __ftl_fast_digits(x, P, X)) != 0)) {
    int n = r ? __ftl_u64_dec(r, __ftl_dg) : 0;
    if (fix) *X = n - 1 - P;
    return n;
  }
  return __ftl_gen_exact(m, e2, fix, P, ld, X, ds);
}
static int __ftl_layout(char* b, const char* ds, int nd, int X, int sci, int fd, int alt, int upper) {
  int n = 0, i = X + 1, e, c;
  if (sci) b[n++] = nd ? ds[0] : '0', i = 1;
  else if (X < 0) b[n++] = '0';
  else {
    for (c = i < nd ? i : nd; n < c; n++) b[n] = ds[n];
    for (; n < i; n++) b[n] = '0';
  }
  if (fd || alt) b[n++] = '.';
  e = i + fd;
  for (c = e < 0 ? e : 0; i < c; i++) b[n++] = '0';
  for (c = e < nd ? e : nd; i < c; i++) b[n++] = ds[i];
  for (; i < e; i++) b[n++] = '0';
  return sci ? __ftl_exp_out(b, n, X, upper) : n;
}
static int __ftl_gen_f64(double a, int fix, int P, int* X, char** ds) {
  unsigned long bits = *(unsigned long*)&a, m = bits & 4503599627370495UL;
  int be = (int)(bits >> 52);
  if (be) m |= 4503599627370496UL;
  return __ftl_gen(a, m, (be ? be : 1) - 1075, fix, P, 0, X, ds);
}
int fegetround(void);
__thread char __ftl_fmt_long[4096];
__attribute__((always_inline)) static void __ftl_put_fmt_real(double v, const struct __ftl_ld* ld, int isld, int width,
                                                              int flags, int prec, int mode) {
  unsigned long bits = *(unsigned long*)&v, m = bits & 4503599627370495UL;
  int be = (int)(bits >> 52 & 2047), neg = (int)(bits >> 63), e2 = (be ? be : 1) - 1075, nan = m != 0, inf = be == 2047;
  if (be) m |= 4503599627370496UL;
  if (isld) {
    be = (int)(ld->se & 0x7fff), m = ld->m, neg = (int)(ld->se >> 15 & 1), e2 = (be ? be : 1) - 16446;
    inf = be == 0x7fff, nan = m << 1 != 0;
  }
  char pre[2], sb[400], *ds;
  int plen = __ftl_fmt_sign(pre, neg, flags), X, nd, sci = mode == 'e', fd = prec < 0 ? 6 : prec;
  if (inf) {
    __ftl_fmt_nonfinite(pre, plen, nan, width, flags);
    return;
  }
  if (neg) v = -v;
  int rm = fegetround();
  __ftl_fmt_rmode = !rm ? 0 : rm == (neg ? __FTL_FE_DOWNWARD : __FTL_FE_UPWARD) ? 1 : 2;
  int P = mode != 'g' ? fd + sci : fd ? fd : 1;
  nd = __ftl_gen(v, m, e2, mode == 'f', P, isld, &X, &ds);
  if (mode == 'g') {
    sci = X >= P || X < -4;
    int i = 1, rm0 = __ftl_fmt_rmode, Xt;
    while (i < nd && ds[i] == '0') i++;
    if ((flags & (256 | 512)) == 256 && X == P && i == nd && ds[0] == '1') {
      __ftl_fmt_rmode = 2;
      __ftl_gen(v, m, e2, 1, 0, isld, &Xt, &ds);
      __ftl_fmt_rmode = rm0, ds = (char*)"1", nd = 1;
      if (Xt < X) P = 1;
    }
    if (!(flags & 256)) {
      while (nd && ds[nd - 1] == '0') nd--;
      P = nd;
    }
    fd = P - 1 - (sci ? 0 : X);
    if (fd < 0) fd = 0;
  }
  __ftl_fmt_rmode = 0;
  long need = (sci ? 8 : X > 0 ? X + 2 : 2) + (long)fd;
  if (need > 2147483647 - 64) { errno = __ftl_fmt_fail = 75; return; }
  char* b = need <= 400 ? sb : need <= 4096 ? __ftl_fmt_long : 0;
  if (!b) {
    long r = __builtin_syscall(__FTL_NR_mmap, 0, need, 3, 34, -1, 0);
    if (r < 0 && r > -4096) { errno = __ftl_fmt_fail = 12; return; }
    b = (char*)r;
  }
  int n = __ftl_layout(b, ds, nd, X, sci, fd, (flags & (256 | 1024)) != 0, flags & 64);
  __ftl_emit_padded(pre, plen, b, n, width, flags, 1);
  if (need > 4096) __builtin_syscall(__FTL_NR_munmap, (long)b, need);
}
__attribute__((always_inline)) int __ftl_od_g_short(char* out, double v, int prec, int upper) {
  int neg = (int)(*(unsigned long*)&v >> 63), e = upper & 1, P = (int)((unsigned)prec + (unsigned)e), X;
  unsigned long r;
  if (!P) P = 1;
  if (neg) v = -v, *out++ = '-';
  if (v == 0 && !e) return *out = '0', neg + 1;
  if (P > 18 || fegetround() || !(r = __ftl_fast_digits(v, P, &X))) return -1;
  int sci = e || X >= P || X < -4;
  if (!e) {
    if (P > 8 && r % 100000000UL == 0) r /= 100000000UL, P -= 8;
    while (P > 1 && r % 10 == 0) r /= 10, P--;
  }
  if (sci) {
    __ftl_u64_dec(r, out + 1);
    out[0] = out[1];
    if (P > 1) out[1] = '.';
    return neg + __ftl_exp_out(out, P > 1 ? P + 1 : 1, X, upper & ~1);
  }
  if (X >= 0) {
    __ftl_u64_dec(r, out);
    if (X >= P - 1) {
      for (int i = P; i <= X; i++) out[i] = '0';
      return neg + X + 1;
    }
    for (int i = P; i > X + 1; i--) out[i] = out[i - 1];
    out[X + 1] = '.';
    return neg + P + 1;
  }
  char ds[24];
  __ftl_u64_dec(r, ds);
  return neg + __ftl_layout(out, ds, P, X, 0, P - 1 - X, 0, upper);
}
static void __ftl_put_hex(int neg, unsigned long lead, unsigned long frac, int nd, int e, int width, int flags,
                          int prec, int upper) {
  char sb[96], pre[4];
  const char* hx = upper ? "0123456789ABCDEF" : "0123456789abcdef";
  int plen = __ftl_fmt_sign(pre, neg, flags), n = 0, k = nd;
  if (!(flags & 512)) pre[plen++] = '0', pre[plen++] = upper ? 'X' : 'x';
  if (prec >= 0 && prec < nd) {
    int sh = (nd - prec) * 4;
    unsigned long keep = frac >> sh, rest = frac & ((1UL << sh) - 1), half = 1UL << (sh - 1);
    if ((rest > half || (rest == half && ((prec ? keep : lead) & 1))) && ++keep >> (prec * 4)) keep = 0, lead++;
    if (lead > 15) lead = 1, e += 4;
    frac = keep, k = prec;
  } else if (prec < 0)
    while (k && !(frac & 15)) frac >>= 4, k--;
  int nz = prec > nd ? prec - nd : 0;
  if (nz > 2147483647 - 64) { errno = __ftl_fmt_fail = 75; return; }
  char* b = sb;
  b[n++] = hx[lead];
  if (k || nz || (flags & 256)) b[n++] = '.';
  while (k) b[n++] = hx[frac >> (--k * 4) & 15];
  int z = nz > 60 ? 0 : nz, t = n;
  while (z--) b[n++] = '0';
  b[n++] = upper ? 'P' : 'p';
  b[n++] = e < 0 ? '-' : '+';
  n += __ftl_u64_dec((unsigned long)(e < 0 ? -e : e), b + n);
  if (nz <= 60) {
    __ftl_emit_padded(pre, plen, b, n, width, flags, 1);
    return;
  }
  long len = plen + n + (long)nz;
  if (!(flags & 3)) __ftl_pad(' ', width - len);
  if (plen) __ftl_put_str(pre, plen);
  if ((flags & 3) == 2) __ftl_pad('0', width - len);
  __ftl_put_str(b, t);
  __ftl_pad('0', nz);
  __ftl_put_str(b + t, n - t);
  if (flags & 1) __ftl_pad(' ', width - len);
}
void __ftl_put_fmt_hexf(double v, int width, int flags, int prec, int upper) {
  unsigned long b = *(unsigned long*)&v, m = b & 0xfffffffffffffUL, lead = 1;
  int e = (int)(b >> 52 & 0x7ff);
  if (e == 0x7ff) {
    char pre[2];
    __ftl_fmt_nonfinite(pre, __ftl_fmt_sign(pre, (int)(b >> 63), flags), m != 0, width, flags | (upper ? 64 : 0));
    return;
  }
  if ((flags & 4096) && prec >= 0 && e && e < 1023 - 126) {
    m = ((1UL << 52) | m) >> (1023 - 126 - e);
    lead = 0, e = -126;
  } else if (e == 0 && m && (flags & 512) && prec < 0) {
    e = -1022;
    while (!(m >> 52)) m <<= 1, e--;
    m &= 0xfffffffffffffUL;
  } else if (e == 0) lead = 0, e = m ? -1022 : 0;
  else e -= 1023;
  __ftl_put_hex((int)(b >> 63), lead, m, 13, e, width, flags, prec, upper);
}
static int __ftl_fmt_f_short(char* out, double v, int prec) {
  unsigned long bits = *(unsigned long*)&v, q;
  int neg = (int)(bits >> 63), be = (int)(bits >> 52 & 2047), n;
  if (be < 1023 || be == 2047 || prec > 19 || fegetround()
      || !__ftl_scaled_round((bits & 4503599627370495UL) | 4503599627370496UL, be - 1075, prec, &q))
    return -1;
  if (neg) *out++ = '-';
  n = __ftl_u64_dec(q, out);
  if (prec) {
    for (int i = n; i > n - prec; i--) out[i] = out[i - 1];
    out[n - prec] = '.';
  }
  return neg + n + (prec != 0);
}
__attribute__((noinline)) void __ftl_put_fmt_f64(double v, int width, int flags, int prec, int mode) {
  char b[48];
  int n = -1;
  if (!width && !(flags & ~(64 | 512)))
    n = mode == 'f' ? __ftl_fmt_f_short(b, v, prec < 0 ? 6 : prec)
                    : __ftl_od_g_short(b, v, prec < 0 ? 6 : prec, (flags & 64) | (mode == 'e'));
  if (n >= 0) __ftl_put_str(b, n);
  else __ftl_put_fmt_real(v, 0, 0, width, flags, prec, mode);
}
#ifdef __FTL_X87_LONG_DOUBLE
void __ftl_put_fmt_ld(struct __ftl_ld v, int width, int flags, int prec, int mode) {
  __ftl_put_fmt_real(0, &v, 1, width, flags, prec, mode);
}
void __ftl_put_fmt_lda(struct __ftl_ld v, int width, int flags, int prec, int upper) {
  int neg = (int)(v.se >> 15 & 1), ex = (int)(v.se & 0x7fff), e = v.m ? (ex ? ex : 1) - 16383 - 3 : 0;
  unsigned long m = v.m;
  if (ex == 0x7fff) {
    char pre[2];
    __ftl_fmt_nonfinite(pre, __ftl_fmt_sign(pre, neg, flags), m << 1 != 0, width, (flags & ~64) | (upper ? 64 : 0));
    return;
  }
  if (!ex && m && (flags & 512) && prec < 0) {
    int lz = __builtin_clzll(m);
    m <<= lz, e -= lz;
  }
  __ftl_put_hex(neg, m >> 60, m & 0xfffffffffffffffUL, 15, e, width, flags, prec, upper);
}
void __ftl_x87_put_fmt(const char* ap, int width, int flags, int prec, int c) {
  struct __ftl_ld v;
  v.m = *(const unsigned long*)ap;
  v.se = *(const unsigned long*)(ap + 8);
  if (c == 'a' || c == 'A') __ftl_put_fmt_lda(v, width, flags, prec, c == 'A');
  else __ftl_put_fmt_ld(v, width, flags | ((c >= 'A' && c <= 'Z') ? 64 : 0), prec, c | 32);
}
#endif
