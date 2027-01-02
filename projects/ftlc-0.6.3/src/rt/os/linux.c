// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#if !defined(__ftl_host_os__)
long __ftl_sig_tramp(long which) {
  if (which == 99) __ftl_sig_dispatch(0, 0, 0);
  return __builtin_syscall(__FTL_NR_getpid);
}
#endif
__attribute__((noinline)) int setjmp(long* env) { return (int)__builtin_syscall(__FTL_NR_getpid) & 0; }
__attribute__((noinline)) void longjmp(long* env, int v) { __builtin_syscall(__FTL_NR_getpid); }
#if !defined(__ftl_host_os__)
int sigsetjmp(long* env, int savemask) { return (int)__builtin_syscall(__FTL_NR_getpid) & 0; }
long __ftl_vdso_call(long id, long* ts, long fn) { return __builtin_syscall(__FTL_NR_clock_gettime, id, (long)ts, fn); }
#endif
__attribute__((noinline, cold)) long __ftl_fnptr_raw_wide(long id) { return __builtin_syscall(__FTL_NR_getpid, id); }
__attribute__((noinline, cold)) long __ftl_fnptr_raw(long id) { return __builtin_syscall(__FTL_NR_getpid, id); }
void _Exit(int code) { __builtin_syscall(__FTL_NR_exit_group, code); }
void _exit(int code) { __builtin_syscall(__FTL_NR_exit_group, code); }
long __ftl_sig_set(int sig, __sighandler_t h, int flags, unsigned long mask, unsigned long* old_kernel, int* old_flags,
                   unsigned long* old_mask) {
  if (sig < 1 || sig > 64 || sig == 32 || sig == 33) return -22;
  unsigned long k[4], o[4] = {0, 0, 0, 0};
  k[0] = h == SIG_DFL ? 0 : h == SIG_IGN ? 1 : (unsigned long)__ftl_sig_tramp(0);
  k[1] = (unsigned long)(unsigned)flags | 0x04000000UL | 4;
  k[2] = (unsigned long)__ftl_sig_tramp(1);
  k[3] = mask;
  int prev = __ftl_sig_flags[sig];
  __sighandler_t prev_h = __ftl_sig_handlers[sig];
  if (h != SIG_DFL && h != SIG_IGN) __ftl_sig_handlers[sig] = h;
#if defined(__ftl_windows__)
  __ftl_win_caught = 1;
#endif
  __ftl_sig_flags[sig] = flags;
  long r = __builtin_syscall(__FTL_NR_rt_sigaction, sig, (long)k, (long)o, 8);
  if (r < 0) {
    __ftl_sig_handlers[sig] = prev_h, __ftl_sig_flags[sig] = prev;
    return r;
  }
  if (old_kernel) *old_kernel = o[0];
  if (old_flags) *old_flags = prev;
  if (old_mask) *old_mask = o[3];
  return 0;
}
int raise(int sig) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_tgkill, getpid(), __builtin_syscall(__FTL_NR_gettid), sig));
}
int getpid(void) { return (int)__builtin_syscall(__FTL_NR_getpid); }
unsigned int sleep(unsigned int s) {
  long ts[2], rem[2] = {0, 0};
  ts[0] = s;
  ts[1] = 0;
  if (__builtin_syscall(__FTL_NR_nanosleep, (long)ts, (long)rem) == -4) return (unsigned int)(rem[0] + (rem[1] >= 500000000));
  return 0;
}
void __ftl_sleep_ns(long ns) {
  long ts[2];
  if (ns <= 0) return;
  ts[0] = ns / 1000000000;
  ts[1] = ns % 1000000000;
  while (__builtin_syscall(__FTL_NR_nanosleep, (long)ts, (long)ts) == -4) {}
}
int nanosleep(const long* req, long* rem) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_nanosleep, (long)req, (long)rem));
}
int usleep(unsigned int us) {
  long ts[2];
  ts[0] = us / 1000000;
  ts[1] = (long)(us % 1000000) * 1000;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_nanosleep, (long)ts, 0));
}
int fsync(int fd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fsync, fd)); }
int fdatasync(int fd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fdatasync, fd)); }
long getrandom(void* p, unsigned long n, unsigned flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_getrandom, (long)p, (long)n, flags)); }
int getentropy(void* p, unsigned long n) {
  if (n > 256) { errno = 5; return -1; }
  long r;
  do r = __builtin_syscall(__FTL_NR_getrandom, (long)p, (long)n, 0);
  while (r == -4);
  return __ftl_sysret(r) == (long)n ? 0 : -1;
}
int gethostname(char* name, unsigned long len) {
  char u[6 * 65];
  if (__builtin_syscall(__FTL_NR_uname, (long)u) < 0) return -1;
  unsigned long n = strlen(u + 65);
  if (n + 1 > len) { errno = 36; return -1; }
  memcpy(name, u + 65, n + 1);
  return 0;
}
#if !defined(__ftl_host_os__)
static long __ftl_vdso_getcpu;
static void __ftl_vdso_init(void) {
  __ftl_vdso_gettime = 1;
  unsigned char* base = (unsigned char*)__ftl_auxval(33);
  if (!base) return;
  unsigned long* ph = (unsigned long*)(base + *(unsigned long*)(base + 32));
  unsigned phnum = *(unsigned short*)(base + 56);
  unsigned long bias = 0, *dyn = 0;
  for (unsigned i = 0; i < phnum; i++, ph += 7) {
    unsigned type = (unsigned)ph[0];
    if (type == 1) bias = (unsigned long)base + ph[1] - ph[2];
    if (type == 2) dyn = (unsigned long*)(base + ph[1]);
  }
  if (!dyn) return;
  unsigned char* symtab = 0;
  const char* strtab = 0;
  unsigned* hash = 0, *gnu = 0;
  for (; dyn[0]; dyn += 2) {
    if (dyn[0] == 4) hash = (unsigned*)(bias + dyn[1]);
    if (dyn[0] == 5) strtab = (const char*)(bias + dyn[1]);
    if (dyn[0] == 6) symtab = (unsigned char*)(bias + dyn[1]);
    if (dyn[0] == 0x6ffffef5) gnu = (unsigned*)(bias + dyn[1]);
  }
  if (!symtab || !strtab) return;
  unsigned long nsym = 0;
  if (hash) nsym = hash[1];
  else if (gnu) {
    unsigned* buckets = gnu + 4 + gnu[2] * 2, *chain = buckets + gnu[0];
    for (unsigned i = 0; i < gnu[0]; i++)
      if (buckets[i] > nsym) nsym = buckets[i];
    if (nsym >= gnu[1])
      while (!(chain[nsym++ - gnu[1]] & 1)) {}
  }
  for (unsigned long i = 0; i < nsym; i++) {
    unsigned char* sym = symtab + i * 24;
#if defined(__x86_64__)
    if (*(unsigned short*)(sym + 6) && !strcmp(strtab + *(unsigned*)sym, "__vdso_getcpu"))
      __ftl_vdso_getcpu = (long)(bias + *(unsigned long*)(sym + 8));
    if (*(unsigned short*)(sym + 6) && !strcmp(strtab + *(unsigned*)sym, "__vdso_clock_gettime"))
#else
    if (*(unsigned short*)(sym + 6) && !strcmp(strtab + *(unsigned*)sym, "__kernel_clock_gettime"))
#endif
      __ftl_vdso_gettime = (long)(bias + *(unsigned long*)(sym + 8));
  }
}
long __ftl_clock_gettime(long id, long* ts) {
  if (!__ftl_vdso_gettime) __ftl_vdso_init();
  if (__ftl_vdso_gettime == 1) return __builtin_syscall(__FTL_NR_clock_gettime, id, (long)ts);
  return (int)__ftl_vdso_call(id, ts, __ftl_vdso_gettime);
}
#endif
int getrlimit(int r, struct rlimit* l) { return __ftl_sysret(__builtin_syscall(__FTL_NR_getrlimit, r, (long)l)); }
int setrlimit(int r, const struct rlimit* l) { return __ftl_sysret(__builtin_syscall(__FTL_NR_setrlimit, r, (long)l)); }
void* mmap(void* a, unsigned long n, int prot, int flags, int fd, long off) {
  return (void*)__ftl_sysret(__builtin_syscall(__FTL_NR_mmap, (long)a, (long)n, prot, flags, fd, off));
}
int munmap(void* a, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_munmap, (long)a, (long)n)); }
int msync(void* a, unsigned long n, int f) { return __ftl_sysret(__builtin_syscall(__FTL_NR_msync, (long)a, (long)n, f)); }
int mprotect(void* a, unsigned long n, int prot) { return __ftl_sysret(__builtin_syscall(__FTL_NR_mprotect, (long)a, (long)n, prot)); }
#if !defined(__APPLE__)
int madvise(void* a, unsigned long n, int advice) { return __ftl_sysret(__builtin_syscall(__FTL_NR_madvise, (long)a, (long)n, advice)); }
#endif
int mincore(void* a, unsigned long n, unsigned char* vec) { return __ftl_sysret(__builtin_syscall(__FTL_NR_mincore, (long)a, (long)n, (long)vec)); }
//@cuda
#if defined(__linux__)
int getcpu(unsigned* cpu, unsigned* node) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_getcpu, (long)cpu, (long)node, 0));
}
#endif
//@end-cuda
int sched_getcpu(void) {
  unsigned cpu = 0;
#if defined(__x86_64__) && !defined(__ftl_host_os__)
  if (!__ftl_vdso_gettime) __ftl_vdso_init();
  if (__ftl_vdso_getcpu) return (int)__ftl_vdso_call((long)&cpu, 0, __ftl_vdso_getcpu) < 0 ? -1 : (int)cpu;
#endif
  return __builtin_syscall(__FTL_NR_getcpu, (long)&cpu, 0, 0) < 0 ? -1 : (int)cpu;
}
int mlock(const void* a, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_mlock, (long)a, (long)n)); }
int munlock(const void* a, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_munlock, (long)a, (long)n)); }
#if defined(__APPLE__) || (defined(__aarch64__) && defined(__linux__))
int __ftl_page_size(void);
#define __FTL_PAGE ((unsigned long)__ftl_page_size())
#else
#define __FTL_PAGE 4096UL
#endif
long __ftl_phys_pages(int avail) {
  unsigned long si[16];
  if (__ftl_sysret(__builtin_syscall(__FTL_NR_sysinfo, (long)si)) < 0) return -1;
  return (long)(si[avail ? 5 : 4] * (unsigned)si[13] / __FTL_PAGE);
}
void* mremap(void* a, unsigned long n, unsigned long m, int flags, ...) {
  va_list ap;
  va_start(ap, flags);
  void* dst = (flags & 2) ? va_arg(ap, void*) : 0;
  va_end(ap);
  return (void*)__ftl_sysret(__builtin_syscall(__FTL_NR_mremap, (long)a, (long)n, (long)m, flags, (long)dst));
}
long __ftl_futex_wait(volatile void* a, int v) { return __builtin_syscall(__FTL_NR_futex, (long)a, 0, v, 0, 0, 0); }
long __ftl_futex_wait_ns(volatile void* a, int v, long ns) {
  long ts[2];
  ts[0] = ns / 1000000000;
  ts[1] = ns % 1000000000;
  return __builtin_syscall(__FTL_NR_futex, (long)a, 0, v, (long)ts, 0, 0);
}
void __ftl_futex_wake(volatile void* a, int n) { __builtin_syscall(__FTL_NR_futex, (long)a, 1, n); }
int sched_yield(void) { return (int)__builtin_syscall(__FTL_NR_sched_yield); }
int __ftl_gettid(void) {
  if (!__ftl_tid) __ftl_tid = (int)__builtin_syscall(__FTL_NR_gettid);
  return __ftl_tid;
}
int __ftl_live_threads = 1;
__thread void (*__ftl_exit_notes_run)(void);
void __ftl_thread_exit(void* r) {
  struct __ftl_thread* t = __ftl_self_thread;
  __FTL_HANDLE(t)->result = r;
  __ftl_tls_fini();
  __ftl_tls_dtors();
  if (__ftl_exit_notes_run) __ftl_exit_notes_run();
  __ftl_free_later(0);
  if (__FTL_XADD4(&__ftl_live_threads, -1) == 1) exit(0);
  if (!t) {
    __builtin_syscall(__FTL_NR_set_tid_address, (long)&__ftl_main_thread.tid);
    if (__builtin_ftl_glibc_bridge()) __builtin_ftl_glibc_bridge_leave(t, r);
    for (;;) __builtin_syscall(__FTL_NR_exit, 0);
  }
  if (__ftl_alloca_base)
    __builtin_syscall(__FTL_NR_munmap, (long)__ftl_alloca_base, __ftl_alloca_cap);
  __ftl_owner_exit();
  __ftl_spare_put_all_at_exit();
//@cuda
  for (int k = 0; k < __ftl_big_count; k++) __ftl_big_unmap(__ftl_big_cache[k]);
//@else
  for (int k = 0; k < 2; k++)
    if (__ftl_big_cache[k]) __builtin_syscall(__FTL_NR_munmap, (long)(__ftl_big_cache[k] - 16), __ftl_big_size(__ftl_big_cache[k]) + 16);
//@end-cuda
  if (__builtin_ftl_glibc_bridge()) __builtin_ftl_glibc_bridge_leave(t, r);
  for (;;) __builtin_syscall(__FTL_NR_exit, 0);
}
void __ftl_thread_main(struct __ftl_thread* t) {
  __ftl_self_thread = t;
  __ftl_tid = (int)__builtin_syscall(__FTL_NR_gettid);
  __ftl_tls_init();
  if (__FTL_LOADP(&__ftl_dead_owners)) __ftl_me_get();
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&t->sigmask, 0, 8);
  __ftl_thread_exit(t->fn(t->arg));
}
#if !defined(__ftl_host_os__)
long __ftl_clone(long flags, char* stack, int* ptid, int* ctid, char* tls, struct __ftl_thread* t) {
  if (!flags) __ftl_thread_main(t);
  return __builtin_syscall(__FTL_NR_clone, flags, (long)stack, (long)ptid, (long)ctid, (long)tls);
}
#endif
static struct __ftl_thread* __ftl_stack_cache;
static long __ftl_stack_cache_bytes;
static int __ftl_stack_cache_n;
static void __ftl_stack_release(struct __ftl_thread* t) {
  if (__builtin_ftl_glibc_bridge()) {
    __builtin_ftl_glibc_bridge_release(t);
    return;
  }
  if (__ftl_stack_cache_n == 16 || __ftl_stack_cache_bytes + t->map_size > (64L << 20)) {
    __builtin_syscall(__FTL_NR_munmap, (long)t->map, t->map_size);
    return;
  }
  __ftl_stack_cache_bytes += t->map_size;
  __ftl_stack_cache_n++;
  t->next_dead = __ftl_stack_cache;
  __ftl_stack_cache = t;
}
static char* __ftl_stack_reuse(long size) {
  char* map = 0;
  __ftl_spin_lock(&__ftl_detached_lock);
  for (struct __ftl_thread** p = &__ftl_stack_cache; *p; p = &(*p)->next_dead)
    if ((*p)->map_size == size) {
      map = (*p)->map;
      *p = (*p)->next_dead;
      __ftl_stack_cache_bytes -= size;
      __ftl_stack_cache_n--;
      break;
    }
  __ftl_spin_unlock(&__ftl_detached_lock);
  return map;
}
static int __ftl_reap_wait;
static void __ftl_reap_detached(void) {
  if (__FTL_LOAD4(&__ftl_reap_wait) > 0 && __FTL_XADD4(&__ftl_reap_wait, -1) > 0) return;
  int live = 0;
  __ftl_spin_lock(&__ftl_detached_lock);
  for (struct __ftl_thread** p = &__ftl_detached; *p;) {
    struct __ftl_thread* t = *p;
    if (__FTL_LOAD4(&t->tid)) {
      p = &t->next_dead;
      live++;
      continue;
    }
    *p = t->next_dead;
    __ftl_stack_release(t);
  }
  __FTL_STORE4(&__ftl_reap_wait, live / 8);
  __ftl_spin_unlock(&__ftl_detached_lock);
}
#if defined(__linux__)
char __libc_single_threaded = 1;
#endif
#define __FTL_THREAD_ROOM (((long)(sizeof(struct __ftl_thread) + 64 + 127) & ~127L) - 64)
struct __ftl_thread* __ftl_thread_create_stack(void* (*fn)(void*), void* arg, long stack, unsigned long* out, long top) {
  long tls = __ftl_tls_info[1];
  if (__ftl_detached) __ftl_reap_detached();
  if (__ftl_fflush_hook) __ftl_fflush_hook();
  if (!__ftl_threaded) __FTL_OSB(1), __ftl_sin_share();
  __ftl_threaded = 1;
  if (!stack) stack = __ftl_thread_stack;
  if (__builtin_ftl_glibc_bridge()) return __builtin_ftl_glibc_bridge_create(fn, arg, stack, out, top);
  long align = __ftl_tls_info[3];
  long g = (long)__FTL_PAGE, pm = g - 1;
#if defined(__ftl_host_os__)
  long flags = stack, size = (tls + 128 + align + pm) & ~pm;
#else
  long flags = 0x3d0f00;
  long size = (g + (top ? 0 : stack) + tls + __FTL_THREAD_ROOM + 64 + align + pm) & ~pm;
#endif
  char* map = __ftl_stack_reuse(size);
  int reused = map != 0;
  if (!reused) {
    long r = __builtin_syscall(__FTL_NR_mmap, 0, size, 3, 0x20022, -1, 0);
    if (r < 0 && r > -4096) return 0;
    map = (char*)r;
#if !defined(__ftl_host_os__)
    __builtin_syscall(__FTL_NR_mprotect, (long)map, g, 0);
#endif
  }
  struct __ftl_thread* t = (struct __ftl_thread*)(map + size - __FTL_THREAD_ROOM);
  char* tcb = (char*)(((long)t - 64) & -align);
  void* memset(void* d, int c, unsigned long n);
  if (reused) {
    char *z = tcb - tls, *a = (char*)(((long)z + pm) & ~pm), *b = (char*)((long)tcb & ~pm);
    if (b - a < 65536 || __builtin_syscall(__FTL_NR_madvise, (long)a, b - a, 4) < 0) a = b = z;
    memset(z, 0, (unsigned long)(a - z));
    memset(b, 0, (unsigned long)(map + size - b));
  }
  *(char**)tcb = tcb;
  if (__builtin_ftl_stack_protector()) ((long*)tcb)[5] = ((long*)__ftl_tls_info[2])[5];
  char* block = tcb - tls;
  void* memcpy(void* d, const void* s, unsigned long n);
  long init = __ftl_tls_info[4];
  if (init) memcpy(block + tls - init, (char*)__ftl_tls_info[0] + tls - init, (unsigned long)init);
  t->fn = fn;
  t->arg = arg;
  t->map = map;
  t->map_size = size;
  if (out) *out = (unsigned long)t;
#if defined(__linux__)
  t->stack_top = top;
  t->stack_size = stack;
  __libc_single_threaded = 0;
#endif
  char* sp = (char*)((top ? top : (long)block) & ~15L);
  __FTL_XADD4(&__ftl_live_threads, 1);
  unsigned long all = ~0UL, saved = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&all, (long)&saved, 8);
  t->sigmask = saved;
  long c = __ftl_clone(flags, sp, &t->tid, &t->tid, tcb, t);
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&saved, 0, 8);
  if (c < 0) {
    __FTL_XADD4(&__ftl_live_threads, -1);
    __builtin_syscall(__FTL_NR_munmap, (long)map, size);
    return 0;
  }
  return t;
}
struct __ftl_thread* __ftl_thread_create(void* (*fn)(void*), void* arg, long stack, unsigned long* out) {
  return __ftl_thread_create_stack(fn, arg, stack, out, 0);
}
void* __ftl_thread_join(struct __ftl_thread* t) {
  int tid;
  while ((tid = __FTL_LOAD4(&t->tid)) != 0) __builtin_syscall(__FTL_NR_futex, (long)&t->tid, 0, tid, 0, 0, 0);
  void* r = t->result;
  if (t == &__ftl_main_thread) return r;
  __ftl_spin_lock(&__ftl_detached_lock);
  __ftl_stack_release(t);
  __ftl_spin_unlock(&__ftl_detached_lock);
  return r;
}
int pthread_kill(pthread_t t, int sig) {
  int tid = __ftl_thread_tid(t);
  if (!tid) return 3;
  long r = __builtin_syscall(__FTL_NR_tgkill, __builtin_syscall(__FTL_NR_getpid), tid, sig);
  return r < 0 ? (int)-r : 0;
}
int thrd_sleep(const void* d, void* rem) {
  long r = __builtin_syscall(__FTL_NR_nanosleep, (long)d, (long)rem);
  return r == 0 ? 0 : r == -4 ? -1 : -2;
}
long clock(void) {
  struct timespec ts;
  __builtin_syscall(__FTL_NR_clock_gettime, 2, (long)&ts);
  return ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}
int timespec_getres(struct timespec* ts, int base) {
  if (base != 1) return 0;
  if (ts) __builtin_syscall(__FTL_NR_clock_getres, 0, (long)ts);
  return base;
}
int gettimeofday(struct timeval* tv, void* tz) {
  if (tz) return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_gettimeofday, (long)tv, (long)tz));
  if (!tv) return 0;
  long ts[2];
  __ftl_clock_gettime(0, ts);
  tv->tv_sec = ts[0];
  tv->tv_usec = ts[1] / 1000;
  return 0;
}
int setitimer(int which, const struct itimerval* v, struct itimerval* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setitimer, which, (long)v, (long)old));
}
int getitimer(int which, struct itimerval* v) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getitimer, which, (long)v));
}
int ftruncate(int fd, long n) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ftruncate, fd, n));
}
int truncate(const char* path, long n) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_truncate, (long)path, n));
}
int fstat(int fd, struct stat* st) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fstat, fd, (long)st)); }
int rename(const char* a, const char* b) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_renameat2, -100L, (long)a, -100L, (long)b, 0L)); }
int renameat(int d1, const char* a, int d2, const char* b) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_renameat2, d1, (long)a, d2, (long)b, 0L)); }
int renameat2(int d1, const char* a, int d2, const char* b, unsigned flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_renameat2, d1, (long)a, d2, (long)b, (long)flags));
}
int chmod(const char* path, unsigned mode) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchmodat, -100L, (long)path, (long)mode)); }
int fchmodat(int dir, const char* path, unsigned mode, int flags) {
  if (flags & ~0x1100) return errno = 22, -1;
  if (flags) {
#if !defined(__ftl_host_os__)
    long r = __builtin_syscall(__FTL_NR_fchmodat2, dir, (long)path, (long)mode, flags);
    if (r != -38) return (int)__ftl_sysret(r);
#endif
    struct stat st;
    if (__ftl_sysret(__builtin_syscall(__FTL_NR_newfstatat, dir, (long)path, (long)&st, flags))) return -1;
    if ((flags & 0x100) && (st.st_mode & 0170000) == 0120000) return errno = 95, -1;
    if ((flags & 0x1000) && !*path) return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchmod, dir, (long)mode));
  }
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchmodat, dir, (long)path, (long)mode));
}
int fchmod(int fd, unsigned mode) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchmod, fd, (long)mode)); }
int posix_fadvise(int fd, long off, long len, int advice) {
  return (int)-__builtin_syscall(__FTL_NR_fadvise64, fd, off, len, (long)advice);
}
int fallocate(int fd, int mode, long off, long len) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fallocate, fd, mode, off, len)); }
long readahead(int fd, long off, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_readahead, fd, off, (long)n)); }
int posix_madvise(void* a, unsigned long n, int advice) {
  return advice == 4 ? 0 : (int)-__builtin_syscall(__FTL_NR_madvise, (long)a, (long)n, advice);
}
int sched_setscheduler(int pid, int policy, const void* p) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_setscheduler, pid, policy, (long)p)); }
int posix_fallocate(int fd, long off, long len) {
  return (int)-__builtin_syscall(__FTL_NR_fallocate, fd, 0L, off, len);
}
long readv(int fd, const struct iovec* v, int n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_readv, fd, (long)v, n)); }
long writev(int fd, const struct iovec* v, int n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_writev, fd, (long)v, n)); }
int flock(int fd, int op) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_flock, fd, op)); }
int getpgid(int pid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getpgid, pid)); }
int sync_file_range(int fd, long off, long n, unsigned flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sync_file_range, fd, off, n, (long)flags));
}
int setsid(void) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setsid)); }
unsigned umask(unsigned mask) { return (unsigned)__builtin_syscall(__FTL_NR_umask, (long)mask); }
int open(const char* path, int flags, ...) {
  va_list ap;
  va_start(ap, flags);
  int mode = va_arg(ap, int);
  va_end(ap);
  int tmp = 020000000 | __FTL_O_DIRECTORY;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_openat, -100L, (long)path, flags,
                                             (flags & 64) || (flags & tmp) == tmp ? mode : 0));
}
long read(int fd, void* p, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_read, fd, (long)p, (long)n)); }
long write(int fd, const void* p, unsigned long n) {
  if (fd == 1 || fd == 2) __ftl_before_stderr();
  return __ftl_sysret(__builtin_syscall(__FTL_NR_write, fd, (long)p, (long)n));
}
long pread(int fd, void* p, unsigned long n, long off) { return __ftl_sysret(__builtin_syscall(__FTL_NR_pread64, fd, (long)p, (long)n, off)); }
long pwrite(int fd, const void* p, unsigned long n, long off) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_pwrite64, fd, (long)p, (long)n, off));
}
#if defined(__ftl_host_os__)
static long __ftl_prwv(int fd, const struct iovec* v, int n, long off, int write) {
  long total = 0;
  if (n < 0 || n > 1024 || off < 0) return errno = 22, -1;
  for (int k = 0; k < n; k++) {
    long r = !v[k].iov_len ? 0 : write ? pwrite(fd, v[k].iov_base, v[k].iov_len, off + total)
                                       : pread(fd, v[k].iov_base, v[k].iov_len, off + total);
    if (r < 0) return total ? total : -1;
    total += r;
    if ((unsigned long)r < v[k].iov_len) break;
  }
  return total;
}
long preadv(int fd, const struct iovec* v, int n, long off) { return __ftl_prwv(fd, v, n, off, 0); }
long pwritev(int fd, const struct iovec* v, int n, long off) { return __ftl_prwv(fd, v, n, off, 1); }
#else
long preadv(int fd, const struct iovec* v, int n, long off) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_preadv, fd, (long)v, n, off, 0L));
}
long pwritev(int fd, const struct iovec* v, int n, long off) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_pwritev, fd, (long)v, n, off, 0L));
}
#endif
int close(int fd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_close, fd)); }
long lseek(int fd, long off, int whence) { return __ftl_sysret(__builtin_syscall(__FTL_NR_lseek, fd, off, whence)); }
int pipe(int* fds) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_pipe2, (long)fds, 0)); }
int dup(int fd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_dup, fd)); }
int dup2(int fd, int to) {
  if (to == 1 || to == 2) __ftl_flush();
  if (fd == to) return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fcntl, fd, 1, 0)) < 0 ? -1 : fd;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_dup3, fd, to, 0));
}
int dup3(int fd, int to, int flags) {
  if (flags & ~02000000) return errno = 22, -1;
  if (to == 1 || to == 2) __ftl_flush();
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_dup3, fd, to, flags));
}
int access(const char* path, int mode) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_faccessat, -100L, (long)path, mode)); }
int stat(const char* path, struct stat* st) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_newfstatat, -100L, (long)path, (long)st, 0)); }
int lstat(const char* path, struct stat* st) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_newfstatat, -100L, (long)path, (long)st, 0x100)); }
int utimensat(int dirfd, const char* path, const struct timespec* times, int flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_utimensat, dirfd, (long)path, (long)times, flags));
}
int mkdir(const char* path, unsigned mode) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mkdirat, -100L, (long)path, (long)mode)); }
int mkdirat(int dir, const char* path, unsigned mode) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mkdirat, dir, (long)path, (long)mode)); }
int mkfifo(const char* path, unsigned mode) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mknodat, -100L, (long)path, (long)(0010000 | mode), 0L));
}
int mknodat(int dir, const char* path, unsigned mode, unsigned long dev) {
  if (dev != (unsigned)dev) return errno = 22, -1;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mknodat, dir, (long)path, (long)mode, (long)dev));
}
int mknod(const char* path, unsigned mode, unsigned long dev) { return mknodat(-100, path, mode, dev); }
int rmdir(const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_unlinkat, -100L, (long)path, 0x200)); }
int unlink(const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_unlinkat, -100L, (long)path, 0)); }
static int __ftl_shm_path(const char* name, char* path) {
  while (*name == '/') ++name;
  unsigned long n = strlen(name);
  if (n == 0 || n > 255 || strchr(name, '/') || (name[0] == '.' && (n == 1 || (n == 2 && name[1] == '.')))) {
    errno = 22;
    return -1;
  }
  memcpy(path, "/dev/shm/", 9);
  memcpy(path + 9, name, n + 1);
  return 0;
}
int shm_open(const char* name, int flags, unsigned mode) {
  char path[266];
  return __ftl_shm_path(name, path) ? -1 : open(path, flags | (__FTL_O_DIRECTORY << 1) | 02000000, mode);
}
int shm_unlink(const char* name) {
  char path[266];
  return __ftl_shm_path(name, path) ? -1 : unlink(path);
}
int link(const char* from, const char* to) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_linkat, -100L, (long)from, -100L, (long)to, 0)); }
int symlink(const char* target, const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_symlinkat, (long)target, -100L, (long)path)); }
long readlinkat(int dir, const char* path, char* buf, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_readlinkat, dir, (long)path, (long)buf, (long)n)); }
long readlink(const char* path, char* buf, unsigned long n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_readlinkat, -100L, (long)path, (long)buf, (long)n)); }
int chdir(const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_chdir, (long)path)); }
int chown(const char* path, unsigned uid, unsigned gid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchownat, -100L, (long)path, (long)uid, (long)gid, 0L)); }
int setuid(unsigned uid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setuid, (long)uid)); }
int setgid(unsigned gid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setgid, (long)gid)); }
int setgroups(unsigned long n, const unsigned* gids) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setgroups, (long)n, (long)gids)); }
long __ftl_group_list(const char* user, unsigned gid, unsigned** out);
int initgroups(const char* user, unsigned gid) {
  unsigned* g;
  long n = __ftl_group_list(user, gid, &g);
  if (n < 0) return -1;
  int r = setgroups((unsigned long)(n > 65536 ? 65536 : n), g);
  free(g);
  return r;
}
long sendmsg(int fd, const struct msghdr* m, int flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_sendmsg, fd, (long)m, flags)); }
long recvmsg(int fd, struct msghdr* m, int flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_recvmsg, fd, (long)m, flags)); }
int sendmmsg(int fd, struct mmsghdr* v, unsigned n, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sendmmsg, fd, (long)v, (long)n, flags)); }
int recvmmsg(int fd, struct mmsghdr* v, unsigned n, int flags, struct timespec* t) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_recvmmsg, fd, (long)v, (long)n, flags, (long)t)); }
int lchown(const char* path, unsigned uid, unsigned gid) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchownat, -100L, (long)path, (long)uid, (long)gid, 0x100L));
}
int fchown(int fd, unsigned uid, unsigned gid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchown, fd, (long)uid, (long)gid)); }
int fchdir(int fd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchdir, fd)); }
int unlinkat(int dir, const char* path, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_unlinkat, dir, (long)path, flags)); }
int openat(int dir, const char* path, int flags, ...) {
  va_list ap;
  va_start(ap, flags);
  int mode = va_arg(ap, int);
  va_end(ap);
  int tmp = 020000000 | __FTL_O_DIRECTORY;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_openat, dir, (long)path, flags,
                                             (flags & 64) || (flags & tmp) == tmp ? mode : 0));
}
int fstatat(int dir, const char* path, struct stat* st, int flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_newfstatat, dir, (long)path, (long)st, flags));
}
char* getcwd(char* buf, unsigned long n) {
  char* own = 0;
  if (buf && !n) { errno = 22; return 0; }
  if (!buf) {
    n = n ? n : 4096;
    buf = own = (char*)malloc(n);
    if (!buf) { errno = 12; return 0; }
  }
  if (__ftl_sysret(__builtin_syscall(__FTL_NR_getcwd, (long)buf, (long)n)) >= 0) return buf;
  free(own);
  return 0;
}
#if !defined(__ftl_host_os__)
char* realpath(const char* path, char* out) {
  int fd = (int)__ftl_sysret(__builtin_syscall(__FTL_NR_openat, -100L, (long)path, 010000000 | 02000000, 0));
  if (fd < 0) return 0;
  char proc[40];
  __ftl_msg_put(proc, "/proc/self/fd/", (unsigned long)fd, 1);
  char buf[4097];
  long n = __builtin_syscall(__FTL_NR_readlinkat, -100L, (long)proc, (long)buf, 4096);
  __builtin_syscall(__FTL_NR_close, fd);
  if (n < 0 || n > 4095) { errno = n < 0 ? (int)-n : 36; return 0; }
  buf[n] = 0;
  if (!out && !(out = (char*)malloc(n + 1))) return 0;
  memcpy(out, buf, n + 1);
  return out;
}
#endif
int getppid(void) { return (int)__builtin_syscall(__FTL_NR_getppid); }
int gettid(void) { return (int)__builtin_syscall(__FTL_NR_gettid); }
int getuid(void) { return (int)__builtin_syscall(__FTL_NR_getuid); }
int geteuid(void) { return (int)__builtin_syscall(__FTL_NR_geteuid); }
int getgid(void) { return (int)__builtin_syscall(__FTL_NR_getgid); }
int getegid(void) { return (int)__builtin_syscall(__FTL_NR_getegid); }
int setpgid(int pid, int pgid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setpgid, pid, pgid)); }
int getpgrp(void) { return (int)__builtin_syscall(__FTL_NR_getpgid, 0); }
void __ftl_fork_prepare(void);
void __ftl_fork_after(int child);
static int __ftl_fork_signal(long sig) {
  int e = errno;
  if (__ftl_fflush_hook) __ftl_fflush_hook();
  __ftl_flush();
  errno = e;
  __ftl_fork_prepare();
  long r;
  if (__builtin_ftl_glibc_bridge()) r = __builtin_ftl_glibc_bridge_fork(sig);
  else r = __builtin_syscall(__FTL_NR_clone, sig, 0, 0, 0, 0);
  __ftl_fork_after(r == 0);
  return (int)__ftl_sysret(r);
}
int fork(void) { return __ftl_fork_signal(17); }
#if !defined(__ftl_host_os__)
#endif
int execve(const char* path, char* const* argv, char* const* envp) {
  __ftl_flush();
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_execve, (long)path, (long)argv, (long)envp));
}
int waitpid(int pid, int* status, int options) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_wait4, pid, (long)status, options, 0));
}
int vfork(void) { return fork(); }
int fcntl(int fd, int cmd, ...) {
  va_list ap;
  va_start(ap, cmd);
  long arg = va_arg(ap, long);
  va_end(ap);
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fcntl, fd, cmd, arg));
}
int pipe2(int* fds, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_pipe2, (long)fds, flags)); }
#if !defined(__ftl_host_os__)
long syscall(long n, ...) {
  va_list ap;
  va_start(ap, n);
  long a = va_arg(ap, long), b = va_arg(ap, long), c = va_arg(ap, long);
  long d = va_arg(ap, long), e = va_arg(ap, long), f = va_arg(ap, long);
  va_end(ap);
  return __ftl_sysret(__builtin_syscall(n, a, b, c, d, e, f));
}
#endif
int poll(struct pollfd* fds, unsigned long n, int timeout) {
  long ts[2] = {timeout / 1000, timeout % 1000 * 1000000L};
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ppoll, (long)fds, (long)n, timeout < 0 ? 0L : (long)ts, 0L, 8L));
}
int ppoll(struct pollfd* fds, unsigned long n, const struct timespec* timeout, const sigset_t* sigmask) {
  struct timespec ts;
  if (timeout) ts = *timeout;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ppoll, (long)fds, (long)n, timeout ? (long)&ts : 0L, (long)sigmask, 8L));
}
int socket(int domain, int type, int protocol) { return __ftl_sysret(__builtin_syscall(__FTL_NR_socket, domain, type, protocol)); }
int socketpair(int domain, int type, int protocol, int* fds) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_socketpair, domain, type, protocol, (long)fds));
}
int connect(int fd, const struct sockaddr* a, socklen_t n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_connect, fd, (long)a, n)); }
int bind(int fd, const struct sockaddr* a, socklen_t n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_bind, fd, (long)a, n)); }
int sockatmark(int fd) { int at; return __ftl_sysret(__builtin_syscall(__FTL_NR_ioctl, fd, 0x8905, (long)&at)) < 0 ? -1 : at; }
int listen(int fd, int backlog) { return __ftl_sysret(__builtin_syscall(__FTL_NR_listen, fd, backlog)); }
int accept(int fd, struct sockaddr* a, socklen_t* n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_accept, fd, (long)a, (long)n)); }
int accept4(int fd, struct sockaddr* a, socklen_t* n, int flags) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_accept4, fd, (long)a, (long)n, flags));
}
int shutdown(int fd, int how) { return __ftl_sysret(__builtin_syscall(__FTL_NR_shutdown, fd, how)); }
long sendto(int fd, const void* p, unsigned long n, int flags, const struct sockaddr* a, socklen_t an) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_sendto, fd, (long)p, (long)n, flags, (long)a, an));
}
long recvfrom(int fd, void* p, unsigned long n, int flags, struct sockaddr* a, socklen_t* an) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_recvfrom, fd, (long)p, (long)n, flags, (long)a, (long)an));
}
int setsockopt(int fd, int level, int name, const void* v, socklen_t n) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_setsockopt, fd, level, name, (long)v, n));
}
int getsockopt(int fd, int level, int name, void* v, socklen_t* n) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_getsockopt, fd, level, name, (long)v, (long)n));
}
int getsockname(int fd, struct sockaddr* a, socklen_t* n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_getsockname, fd, (long)a, (long)n)); }
int getpeername(int fd, struct sockaddr* a, socklen_t* n) { return __ftl_sysret(__builtin_syscall(__FTL_NR_getpeername, fd, (long)a, (long)n)); }
int epoll_create1(int flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_epoll_create1, flags)); }
int epoll_create(int size) { return size <= 0 ? __ftl_sysret(-22) : __ftl_sysret(__builtin_syscall(__FTL_NR_epoll_create1, 0)); }
int epoll_ctl(int ep, int op, int fd, struct epoll_event* ev) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_epoll_ctl, ep, op, fd, (long)ev));
}
int epoll_pwait(int ep, struct epoll_event* evs, int n, int timeout, const void* sigmask) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_epoll_pwait, ep, (long)evs, n, timeout, (long)sigmask, 8));
}
int eventfd(unsigned int count, int flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_eventfd2, count, flags)); }
int ioctl(int fd, unsigned long req, ...) {
  va_list ap;
  va_start(ap, req);
  long arg = va_arg(ap, long);
  va_end(ap);
  return __ftl_sysret(__builtin_syscall(__FTL_NR_ioctl, fd, (long)req, arg));
}
#if !defined(__ftl_host_os__)
int getloadavg(double loadavg[], int nelem) {
  unsigned long si[16];
  if (__ftl_sysret(__builtin_syscall(__FTL_NR_sysinfo, (long)si)) < 0) return -1;
  int i = 0;
  for (; i < nelem && i < 3; i++) loadavg[i] = si[i + 1] / 65536.0;
  return i;
}
int prctl(int option, ...) {
  va_list ap;
  va_start(ap, option);
  unsigned long a2 = va_arg(ap, unsigned long), a3 = va_arg(ap, unsigned long), a4 = va_arg(ap, unsigned long),
                a5 = va_arg(ap, unsigned long);
  va_end(ap);
  return __ftl_sysret(__builtin_syscall(__FTL_NR_prctl, option, (long)a2, (long)a3, (long)a4, (long)a5));
}
#endif
int sigaltstack(const struct stack_t* ss, struct stack_t* old) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sigaltstack, (long)ss, (long)old)); }
int personality(unsigned long persona) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_personality, (long)persona)); }
int memfd_create(const char* name, unsigned flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_memfd_create, (long)name, flags)); }
int inotify_init(void) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_inotify_init1, 0)); }
int inotify_init1(int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_inotify_init1, flags)); }
int inotify_add_watch(int fd, const char* path, unsigned mask) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_inotify_add_watch, fd, (long)path, mask));
}
int inotify_rm_watch(int fd, int wd) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_inotify_rm_watch, fd, wd)); }
int getrusage(int who, struct rusage* ru) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getrusage, who, (long)ru)); }
int wait3(int* status, int options, struct rusage* ru) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_wait4, -1L, (long)status, options, (long)ru));
}
struct tms { clock_t tms_utime, tms_stime, tms_cutime, tms_cstime; };
struct landlock_ruleset_attr { unsigned long long handled_access_fs, handled_access_net, scoped; };
struct landlock_path_beneath_attr { __ftl_packed unsigned long long allowed_access; int parent_fd; };
struct landlock_net_port_attr { unsigned long long allowed_access, port; };
typedef unsigned char __u8;
typedef unsigned short __u16;
typedef unsigned int __u32;
typedef unsigned long long __u64;
typedef int __s32;
typedef long long __s64;
struct perf_event_attr {
  __u32 type;
  __u32 size;
  __u64 config;
  union { __u64 sample_period; __u64 sample_freq; };
  __u64 sample_type;
  __u64 read_format;
  __u64 disabled : 1, inherit : 1, pinned : 1, exclusive : 1, exclude_user : 1, exclude_kernel : 1, exclude_hv : 1,
      exclude_idle : 1, mmap : 1, comm : 1, freq : 1, inherit_stat : 1, enable_on_exec : 1, task : 1, watermark : 1,
      precise_ip : 2, mmap_data : 1, sample_id_all : 1, exclude_host : 1, exclude_guest : 1,
      exclude_callchain_kernel : 1, exclude_callchain_user : 1, mmap2 : 1, comm_exec : 1, use_clockid : 1,
      context_switch : 1, write_backward : 1, namespaces : 1, ksymbol : 1, bpf_event : 1, aux_output : 1, cgroup : 1,
      text_poke : 1, build_id : 1, inherit_thread : 1, remove_on_exec : 1, sigtrap : 1, __reserved_1 : 26;
  union { __u32 wakeup_events; __u32 wakeup_watermark; };
  __u32 bp_type;
  union { __u64 bp_addr; __u64 kprobe_func; __u64 uprobe_path; __u64 config1; };
  union { __u64 bp_len; __u64 kprobe_addr; __u64 probe_offset; __u64 config2; };
  __u64 branch_sample_type;
  __u64 sample_regs_user;
  __u32 sample_stack_user;
  __s32 clockid;
  __u64 sample_regs_intr;
  __u32 aux_watermark;
  __u16 sample_max_stack;
  __u16 __reserved_2;
  __u32 aux_sample_size;
  __u32 __reserved_3;
  __u64 sig_data;
  __u64 config3;
};
struct open_how { __u64 flags, mode, resolve; };
typedef long __kernel_long_t;
typedef unsigned long __kernel_ulong_t;
typedef unsigned long __kernel_size_t;
typedef long __kernel_ssize_t;
typedef signed char __s8;
typedef short __s16;
typedef __u16 __le16;
typedef __u16 __be16;
typedef __u32 __le32;
typedef __u32 __be32;
typedef __u64 __le64;
typedef __u64 __be64;
struct sockaddr_nl { sa_family_t nl_family; unsigned short nl_pad; __u32 nl_pid, nl_groups; };
struct sockaddr_alg { __u16 salg_family; __u8 salg_type[14]; __u32 salg_feat, salg_mask; __u8 salg_name[64]; };
struct sockaddr_alg_new { __u16 salg_family; __u8 salg_type[14]; __u32 salg_feat, salg_mask; __u8 salg_name[]; };
struct af_alg_iv { __u32 ivlen; __u8 iv[]; };
struct nlmsghdr { __u32 nlmsg_len; __u16 nlmsg_type, nlmsg_flags; __u32 nlmsg_seq, nlmsg_pid; };
struct nlmsgerr { int error; struct nlmsghdr msg; };
struct nl_pktinfo { __u32 group; };
struct nlattr { __u16 nla_len, nla_type; };
struct nla_bitfield32 { __u32 value, selector; };
struct rtattr { unsigned short rta_len, rta_type; };
struct rtmsg {
  unsigned char rtm_family, rtm_dst_len, rtm_src_len, rtm_tos, rtm_table, rtm_protocol, rtm_scope, rtm_type;
  unsigned rtm_flags;
};
struct rtnexthop { unsigned short rtnh_len; unsigned char rtnh_flags, rtnh_hops; int rtnh_ifindex; };
struct rta_cacheinfo { __u32 rta_clntref, rta_lastuse; __s32 rta_expires; __u32 rta_error, rta_used, rta_id, rta_ts, rta_tsage; };
struct rtgenmsg { unsigned char rtgen_family; };
struct ifinfomsg { unsigned char ifi_family, __ifi_pad; unsigned short ifi_type; int ifi_index; unsigned ifi_flags, ifi_change; };
struct tcmsg { unsigned char tcm_family, tcm__pad1; unsigned short tcm__pad2; int tcm_ifindex; __u32 tcm_handle, tcm_parent, tcm_info; };
struct ifaddrmsg { __u8 ifa_family, ifa_prefixlen, ifa_flags, ifa_scope; __u32 ifa_index; };
struct ifa_cacheinfo { __u32 ifa_prefered, ifa_valid, cstamp, tstamp; };
struct ndmsg { __u8 ndm_family, ndm_pad1; __u16 ndm_pad2; __s32 ndm_ifindex; __u16 ndm_state; __u8 ndm_flags, ndm_type; };
struct nda_cacheinfo { __u32 ndm_confirmed, ndm_used, ndm_updated, ndm_refcnt; };
struct input_event {
  union { struct timeval time; struct { long input_event_sec, input_event_usec; }; };
  __u16 type, code;
  __s32 value;
};
struct input_id { __u16 bustype, vendor, product, version; };
struct input_absinfo { __s32 value, minimum, maximum, fuzz, flat, resolution; };
struct input_keymap_entry { __u8 flags, len; __u16 index; __u32 keycode; __u8 scancode[32]; };
struct input_mask { __u32 type, codes_size; __u64 codes_ptr; };
struct ff_replay { __u16 length, delay; };
struct ff_trigger { __u16 button, interval; };
struct ff_envelope { __u16 attack_length, attack_level, fade_length, fade_level; };
struct ff_constant_effect { __s16 level; struct ff_envelope envelope; };
struct ff_ramp_effect { __s16 start_level, end_level; struct ff_envelope envelope; };
struct ff_condition_effect { __u16 right_saturation, left_saturation; __s16 right_coeff, left_coeff; __u16 deadband; __s16 center; };
struct ff_periodic_effect {
  __u16 waveform, period;
  __s16 magnitude, offset;
  __u16 phase;
  struct ff_envelope envelope;
  __u32 custom_len;
  __s16* custom_data;
};
struct ff_rumble_effect { __u16 strong_magnitude, weak_magnitude; };
struct ff_effect {
  __u16 type;
  __s16 id;
  __u16 direction;
  struct ff_trigger trigger;
  struct ff_replay replay;
  union {
    struct ff_constant_effect constant;
    struct ff_ramp_effect ramp;
    struct ff_periodic_effect periodic;
    struct ff_condition_effect condition[2];
    struct ff_rumble_effect rumble;
  } u;
};
struct hidraw_report_descriptor { __u32 size; __u8 value[4096]; };
struct hidraw_devinfo { __u32 bustype; __s16 vendor, product; };
struct js_event { __u32 time; __s16 value; __u8 type, number; };
struct js_corr { __s32 coef[8]; __s16 prec; __u16 type; };
typedef unsigned long aio_context_t;
struct io_event { __u64 data, obj; __s64 res, res2; };
struct iocb {
  __u64 aio_data;
  __u32 aio_key;
  int aio_rw_flags;
  __u16 aio_lio_opcode;
  __s16 aio_reqprio;
  __u32 aio_fildes;
  __u64 aio_buf, aio_nbytes;
  __s64 aio_offset;
  __u64 aio_reserved2;
  __u32 aio_flags, aio_resfd;
};
struct __user_cap_header_struct { __u32 version; int pid; };
typedef struct __user_cap_header_struct* cap_user_header_t;
struct __user_cap_data_struct { __u32 effective, permitted, inheritable; };
typedef struct __user_cap_data_struct* cap_user_data_t;
struct fiemap_extent { __u64 fe_logical, fe_physical, fe_length, fe_reserved64[2]; __u32 fe_flags, fe_reserved[3]; };
struct fiemap {
  __u64 fm_start, fm_length;
  __u32 fm_flags, fm_mapped_extents, fm_extent_count, fm_reserved;
  struct fiemap_extent fm_extents[];
};
struct taskstats {
  __u16 version;
  __u32 ac_exitcode;
  __u8 ac_flag, ac_nice;
  __u64 cpu_count, cpu_delay_total, cpu_delay_max, cpu_delay_min;
  __u64 blkio_count, blkio_delay_total, blkio_delay_max, blkio_delay_min;
  __u64 swapin_count, swapin_delay_total, swapin_delay_max, swapin_delay_min;
  __u64 cpu_run_real_total, cpu_run_virtual_total;
  char ac_comm[32];
  __u8 ac_sched, ac_pad[3];
  __u32 __ftl_pad;
  __u32 ac_uid, ac_gid, ac_pid, ac_ppid, ac_btime;
  __u64 ac_etime, ac_utime, ac_stime, ac_minflt, ac_majflt, coremem, virtmem, hiwater_rss, hiwater_vm;
  __u64 read_char, write_char, read_syscalls, write_syscalls, read_bytes, write_bytes, cancelled_write_bytes;
  __u64 nvcsw, nivcsw, ac_utimescaled, ac_stimescaled, cpu_scaled_run_real_total;
  __u64 freepages_count, freepages_delay_total, freepages_delay_max, freepages_delay_min;
  __u64 thrashing_count, thrashing_delay_total, thrashing_delay_max, thrashing_delay_min, ac_btime64;
  __u64 compact_count, compact_delay_total, compact_delay_max, compact_delay_min;
  __u32 ac_tgid;
  __u64 ac_tgetime, ac_exe_dev, ac_exe_inode, wpcopy_count, wpcopy_delay_total, wpcopy_delay_max, wpcopy_delay_min;
  __u64 irq_count, irq_delay_total, irq_delay_max, irq_delay_min;
};
clock_t times(struct tms* t) { return __ftl_sysret(__builtin_syscall(__FTL_NR_times, (long)t)); }
long tee(int in, int out, unsigned long len, unsigned flags) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_tee, in, out, (long)len, (long)flags));
}
#if !defined(__ftl_host_os__)
long splice(int in, long* in_off, int out, long* out_off, unsigned long len, unsigned flags) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_splice, in, (long)in_off, out, (long)out_off, (long)len, (long)flags));
}
long vmsplice(int fd, const struct iovec* v, unsigned long n, unsigned flags) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_vmsplice, fd, (long)v, (long)n, (long)flags));
}
long sendfile(int out, int in, long* off, unsigned long n) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_sendfile, out, in, (long)off, (long)n));
}
int getresuid(unsigned* r, unsigned* e, unsigned* s) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getresuid, (long)r, (long)e, (long)s)); }
int getresgid(unsigned* r, unsigned* e, unsigned* s) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getresgid, (long)r, (long)e, (long)s)); }
int sched_getparam(int pid, struct sched_param* p) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_getparam, pid, (long)p)); }
int sched_setparam(int pid, const struct sched_param* p) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_setparam, pid, (long)p)); }
long sendfile64(int out, int in, long* off, unsigned long n) { return sendfile(out, in, off, n); }
long copy_file_range(int in, long* in_off, int out, long* out_off, unsigned long len, unsigned flags) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(326, 285), in, (long)in_off, out, (long)out_off, (long)len, (long)flags));
}
long preadv2(int fd, const struct iovec* v, int n, long off, int flags) {
  long r = __builtin_syscall(__FTL_NR_ARCH(327, 286), fd, (long)v, n, off, 0L, flags);
  if (r == -38 && !flags) return off == -1 ? readv(fd, v, n) : preadv(fd, v, n, off);
  return __ftl_sysret(r);
}
long pwritev2(int fd, const struct iovec* v, int n, long off, int flags) {
  long r = __builtin_syscall(__FTL_NR_ARCH(328, 287), fd, (long)v, n, off, 0L, flags);
  if (r == -38 && !flags) return off == -1 ? writev(fd, v, n) : pwritev(fd, v, n, off);
  return __ftl_sysret(r);
}
typedef int idtype_t;
int waitid(idtype_t type, unsigned id, siginfo_t* info, int options) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(247, 95), (long)type, (long)id, (long)info, options, 0L));
}
int setns(int fd, int type) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(308, 268), fd, type)); }
int mount(const char* source, const char* target, const char* type, unsigned long flags, const void* data) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(165, 40), (long)source, (long)target, (long)type, (long)flags, (long)data));
}
int umount2(const char* target, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(166, 39), (long)target, flags)); }
int umount(const char* target) { return umount2(target, 0); }
int unshare(int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(272, 97), flags)); }
int settimeofday(const struct timeval* tv, const struct timezone* tz) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(164, 170), (long)tv, (long)tz));
}
int setxattr(const char* p, const char* n, const void* v, unsigned long z, int f) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(188, 5), (long)p, (long)n, (long)v, (long)z, f));
}
int lsetxattr(const char* p, const char* n, const void* v, unsigned long z, int f) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(189, 6), (long)p, (long)n, (long)v, (long)z, f));
}
int fsetxattr(int fd, const char* n, const void* v, unsigned long z, int f) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(190, 7), fd, (long)n, (long)v, (long)z, f));
}
long getxattr(const char* p, const char* n, void* v, unsigned long z) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(191, 8), (long)p, (long)n, (long)v, (long)z));
}
long lgetxattr(const char* p, const char* n, void* v, unsigned long z) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(192, 9), (long)p, (long)n, (long)v, (long)z));
}
long fgetxattr(int fd, const char* n, void* v, unsigned long z) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(193, 10), fd, (long)n, (long)v, (long)z));
}
long listxattr(const char* p, char* v, unsigned long z) { return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(194, 11), (long)p, (long)v, (long)z)); }
long llistxattr(const char* p, char* v, unsigned long z) { return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(195, 12), (long)p, (long)v, (long)z)); }
long flistxattr(int fd, char* v, unsigned long z) { return __ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(196, 13), fd, (long)v, (long)z)); }
int removexattr(const char* p, const char* n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(197, 14), (long)p, (long)n)); }
int lremovexattr(const char* p, const char* n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(198, 15), (long)p, (long)n)); }
int fremovexattr(int fd, const char* n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_ARCH(199, 16), fd, (long)n)); }
#endif
int faccessat(int dirfd, const char* path, int mode, int flags) {
  return (int)__ftl_sysret(flags ? __builtin_syscall(__FTL_NR_faccessat2, dirfd, (long)path, mode, flags)
                                 : __builtin_syscall(__FTL_NR_faccessat, dirfd, (long)path, mode));
}
int wait4(int pid, int* status, int options, struct rusage* ru) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_wait4, pid, (long)status, options, (long)ru));
}
int setpriority(int which, unsigned who, int prio) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setpriority, which, who, prio)); }
int getpriority(int which, unsigned who) {
  long r = __ftl_sysret(__builtin_syscall(__FTL_NR_getpriority, which, who));
  return r < 0 ? -1 : 20 - (int)r;
}
int sched_getaffinity(int pid, unsigned long size, cpu_set_t* set) {
  long n = __ftl_sysret(__builtin_syscall(__FTL_NR_sched_getaffinity, pid, (long)size, (long)set));
  if (n < 0) return -1;
  for (unsigned long i = (unsigned long)n; i < size; i++) ((char*)set)[i] = 0;
  return 0;
}
//@cuda
void _exit(int status);
int clone(int (*fn)(void*), void* stack, int flags, void* arg, ...) {
  if (flags & 0x100) return errno = ENOSYS, -1;
  long pid = __builtin_syscall(__FTL_NR_clone, flags & 0xff, 0, 0, 0, 0);
  if (!pid) _exit(fn(arg));
  return (int)__ftl_sysret(pid);
}
//@end-cuda
int sched_setaffinity(int pid, unsigned long size, const cpu_set_t* set) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_setaffinity, pid, (long)size, (long)set));
}
int pthread_getaffinity_np(pthread_t t, unsigned long size, cpu_set_t* set) {
  long n = __builtin_syscall(__FTL_NR_sched_getaffinity, __ftl_thread_tid(t), (long)size, (long)set);
  if (n < 0) return (int)-n;
  for (unsigned long i = (unsigned long)n; i < size; i++) ((char*)set)[i] = 0;
  return 0;
}
int pthread_setaffinity_np(pthread_t t, unsigned long size, const cpu_set_t* set) {
  long r = __builtin_syscall(__FTL_NR_sched_setaffinity, __ftl_thread_tid(t), (long)size, (long)set);
  return r < 0 ? (int)-r : 0;
}
int futimens(int fd, const struct timespec* times) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_utimensat, fd, 0, (long)times, 0));
}
int statfs(const char* path, struct statfs* buf) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_statfs, (long)path, (long)buf)); }
int fstatfs(int fd, struct statfs* buf) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fstatfs, fd, (long)buf)); }
int select(int n, fd_set* r, fd_set* w, fd_set* e, struct timeval* tv) {
  if (!tv) return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_pselect6, n, (long)r, (long)w, (long)e, 0L, 0L));
  long ts[2] = {tv->tv_sec + tv->tv_usec / 1000000, tv->tv_usec % 1000000 * 1000};
  long k = __builtin_syscall(__FTL_NR_pselect6, n, (long)r, (long)w, (long)e, (long)ts, 0L);
  tv->tv_sec = ts[0], tv->tv_usec = ts[1] / 1000;
  return (int)__ftl_sysret(k);
}
int pidfd_open(int pid, unsigned flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_pidfd_open, pid, flags)); }
int prlimit(int pid, int resource, const struct rlimit* limit, struct rlimit* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_prlimit64, pid, resource, (long)limit, (long)old));
}
int sigprocmask(int how, const sigset_t* set, sigset_t* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_rt_sigprocmask, how, (long)set, (long)old, 8));
}
int pthread_sigmask(int how, const sigset_t* set, sigset_t* old) {
  long r = __builtin_syscall(__FTL_NR_rt_sigprocmask, how, (long)set, (long)old, 8);
  return r < 0 ? (int)-r : 0;
}
int sigaction(int sig, const struct sigaction* act, struct sigaction* old) {
  if (sig < 1 || sig > 64 || sig == 32 || sig == 33 || (act && (sig == 9 || sig == 19))) {
    errno = 22;
    return -1;
  }
  __sighandler_t prev_h = __ftl_sig_handlers[sig];
  void (*prev_a)(int, siginfo_t*, void*) = (void (*)(int, siginfo_t*, void*))__ftl_sig_infos[sig];
  int prev_flags = __ftl_sig_flags[sig];
  unsigned long kernel[4] = {0, 0, 0, 0};
  if (act) {
    __sighandler_t h = act->sa_handler;
    if ((act->sa_flags & 4) && h != SIG_DFL && h != SIG_IGN) {
      __ftl_sig_infos[sig] = (void*)act->sa_sigaction, __ftl_sig_actions[sig] = __ftl_sig_info;
      h = (__sighandler_t)1L;
    }
    long r = __ftl_sig_set(sig, h, act->sa_flags, act->sa_mask.__bits[0], &kernel[0], 0, &kernel[3]);
    if (r < 0) {
      errno = (int)-r;
      return -1;
    }
    if (act->sa_flags & 4) __ftl_sig_handlers[sig] = act->sa_handler;
  } else {
    long r = __builtin_syscall(__FTL_NR_rt_sigaction, sig, 0, (long)kernel, 8);
    if (r < 0) {
      errno = (int)-r;
      return -1;
    }
  }
  if (old) {
    memset(old, 0, sizeof *old);
    if (kernel[0] > 1 && (prev_flags & 4)) old->sa_sigaction = prev_a;
    else old->sa_handler = __ftl_sig_seen(sig, kernel[0], prev_h);
    old->sa_flags = kernel[0] > 1 || act ? prev_flags : (int)(kernel[1] & ~0x04000004UL) | (prev_flags & 4);
    old->sa_mask.__bits[0] = kernel[3];
  }
  return 0;
}
int sigsuspend(const sigset_t* mask) {
  long r = __builtin_syscall(__FTL_NR_rt_sigsuspend, (long)mask, 8);
  errno = (int)-r;
  return -1;
}
int sigpending(sigset_t* set) {
  memset(set, 0, sizeof *set);
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_rt_sigpending, (long)set, 8));
}
int sigtimedwait(const sigset_t* set, siginfo_t* info, const struct timespec* timeout) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_rt_sigtimedwait, (long)set, (long)info, (long)timeout, 8));
}
int sigwaitinfo(const sigset_t* set, siginfo_t* info) { return sigtimedwait(set, info, 0); }
int sigwait(const sigset_t* set, int* sig) {
  long r;
  do r = __builtin_syscall(__FTL_NR_rt_sigtimedwait, (long)set, 0L, 0L, 8);
  while (r == -4);
  if (r < 0) return (int)-r;
  *sig = (int)r;
  return 0;
}
struct signalfd_siginfo {
  unsigned ssi_signo; int ssi_errno, ssi_code; unsigned ssi_pid, ssi_uid; int ssi_fd; unsigned ssi_tid, ssi_band,
      ssi_overrun, ssi_trapno; int ssi_status, ssi_int; unsigned long ssi_ptr, ssi_utime, ssi_stime, ssi_addr;
  unsigned short ssi_addr_lsb, __pad2; int ssi_syscall; unsigned long ssi_call_addr; unsigned ssi_arch;
  unsigned char __pad[28];
};
int signalfd(int fd, const sigset_t* mask, int flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_signalfd4, fd, (long)mask, 8, flags));
}
int pause(void) {
  unsigned long mask = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 0, 0L, (long)&mask, 8);
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_rt_sigsuspend, (long)&mask, 8));
}
unsigned int alarm(unsigned int seconds) {
  long t[4] = {0, 0, (long)seconds, 0}, old[4] = {0, 0, 0, 0};
  __builtin_syscall(__FTL_NR_setitimer, 0, (long)t, (long)old);
  return (unsigned int)(old[2] + (old[3] >= 500000 || (!old[2] && old[3])));
}
struct sigevent {
  union sigval sigev_value;
  int sigev_signo, sigev_notify;
  union {
    int _pad[12];
    int _tid;
    struct { void (*sigev_notify_function)(union sigval); void* sigev_notify_attributes; };
    union { int _pad[12], _tid; struct { void (*_function)(union sigval); void* _attribute; } _sigev_thread; } _sigev_un;
  };
};
typedef void* timer_t;
struct itimerspec { struct timespec it_interval, it_value; };
struct __ftl_tthread {
  void (*fn)(union sigval);
  union sigval v;
  int tid, kid;
  volatile int stop;
  struct __ftl_tthread* next;
};
static struct __ftl_tthread* __ftl_tthreads;
static int __ftl_tthreads_lock;
static void* __ftl_timer_helper(void* p) {
  struct __ftl_tthread* r = (struct __ftl_tthread*)p;
  unsigned long set = 1UL << 31;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 0, (long)&set, 0, 8);
  __FTL_XCHG4(&r->tid, __ftl_gettid());
  __ftl_futex_wake(&r->tid, 1);
  for (;;) {
    siginfo_t info;
    long s = __builtin_syscall(__FTL_NR_rt_sigtimedwait, (long)&set, (long)&info, 0, 8);
    if (r->stop) break;
    if (s == 32) r->fn(r->v);
  }
  free(r);
  return 0;
}
int timer_create(int clock, struct sigevent* ev, timer_t* t) {
  struct sigevent own;
  struct __ftl_tthread* r = 0;
  if (ev && ev->sigev_notify == 2) {
    r = (struct __ftl_tthread*)calloc(1, sizeof *r);
    struct __ftl_thread* h = r ? __ftl_thread_create(__ftl_timer_helper, r, 0, 0) : 0;
    if (!h) return free(r), errno = 11, -1;
    __ftl_thread_detach(h);
    while (!__FTL_LOAD4(&r->tid)) __ftl_futex_wait(&r->tid, 0);
    r->fn = ev->sigev_notify_function, r->v = ev->sigev_value;
    memset(&own, 0, sizeof own);
    own.sigev_signo = 32, own.sigev_notify = 4, own._tid = r->tid;
    ev = &own;
  }
  int id;
  if (__ftl_sysret(__builtin_syscall(__FTL_NR_timer_create, clock, (long)ev, (long)&id)) < 0) {
    if (r) r->stop = 1, __builtin_syscall(__FTL_NR_tgkill, __builtin_syscall(__FTL_NR_getpid), r->tid, 32);
    return -1;
  }
  if (r) {
    r->kid = id;
    __ftl_spin_lock(&__ftl_tthreads_lock);
    r->next = __ftl_tthreads;
    __ftl_tthreads = r;
    __ftl_spin_unlock(&__ftl_tthreads_lock);
  }
  *t = (timer_t)(long)id;
  return 0;
}
int timer_settime(timer_t t, int flags, const struct itimerspec* v, struct itimerspec* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timer_settime, (long)t, flags, (long)v, (long)old));
}
int timer_gettime(timer_t t, struct itimerspec* v) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timer_gettime, (long)t, (long)v)); }
int timer_getoverrun(timer_t t) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timer_getoverrun, (long)t)); }
int timerfd_create(int clock, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timerfd_create, clock, flags)); }
int timerfd_settime(int fd, int flags, const struct itimerspec* v, struct itimerspec* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timerfd_settime, fd, flags, (long)v, (long)old));
}
int timerfd_gettime(int fd, struct itimerspec* v) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timerfd_gettime, fd, (long)v)); }
int timer_delete(timer_t t) {
  int r = (int)__ftl_sysret(__builtin_syscall(__FTL_NR_timer_delete, (long)t));
  __ftl_spin_lock(&__ftl_tthreads_lock);
  for (struct __ftl_tthread** p = &__ftl_tthreads; *p; p = &(*p)->next)
    if ((*p)->kid == (int)(long)t) {
      struct __ftl_tthread* h = *p;
      *p = h->next;
      h->stop = 1;
      __builtin_syscall(__FTL_NR_tgkill, __builtin_syscall(__FTL_NR_getpid), h->tid, 32);
      break;
    }
  __ftl_spin_unlock(&__ftl_tthreads_lock);
  return r;
}
struct ipc_perm { int __key; unsigned uid, gid, cuid, cgid; unsigned short mode, __pad1, __seq, __pad2; unsigned long __unused1, __unused2; };
struct msqid_ds {
  struct ipc_perm msg_perm;
  long msg_stime, msg_rtime, msg_ctime;
  unsigned long __msg_cbytes, msg_qnum, msg_qbytes;
  int msg_lspid, msg_lrpid;
  unsigned long __unused4, __unused5;
};
#if defined(__x86_64__)
struct semid_ds { struct ipc_perm sem_perm; long sem_otime; unsigned long __unused1; long sem_ctime; unsigned long __unused2, sem_nsems, __unused3, __unused4; };
#else
struct semid_ds { struct ipc_perm sem_perm; long sem_otime, sem_ctime; unsigned long sem_nsems, __unused3, __unused4; };
#endif
struct shmid_ds {
  struct ipc_perm shm_perm;
  unsigned long shm_segsz;
  long shm_atime, shm_dtime, shm_ctime;
  int shm_cpid, shm_lpid;
  unsigned long shm_nattch, __unused4, __unused5;
};
struct sembuf { unsigned short sem_num; short sem_op, sem_flg; };
int ftok(const char* path, int id) {
  struct stat st;
  if (stat(path, &st) < 0) return -1;
  return (int)((st.st_ino & 0xffff) | ((st.st_dev & 0xff) << 16) | ((unsigned)(id & 0xff) << 24));
}
int msgget(int key, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_msgget, key, flags)); }
int msgsnd(int id, const void* m, unsigned long n, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_msgsnd, id, (long)m, (long)n, flags)); }
long msgrcv(int id, void* m, unsigned long n, long type, int flags) { return __ftl_sysret(__builtin_syscall(__FTL_NR_msgrcv, id, (long)m, (long)n, type, flags)); }
int msgctl(int id, int cmd, struct msqid_ds* b) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_msgctl, id, cmd, (long)b)); }
int semget(int key, int n, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_semget, key, n, flags)); }
int semop(int id, struct sembuf* ops, unsigned long n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_semop, id, (long)ops, (long)n)); }
int semctl(int id, int num, int cmd, ...) {
  va_list ap;
  va_start(ap, cmd);
  long arg = cmd == 0 || cmd == 11 || cmd == 12 || cmd == 14 || cmd == 15 ? 0 : va_arg(ap, long);
  va_end(ap);
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_semctl, id, num, cmd, arg));
}
int shmget(int key, unsigned long n, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_shmget, key, (long)n, flags)); }
void* shmat(int id, const void* at, int flags) { return (void*)__ftl_sysret(__builtin_syscall(__FTL_NR_shmat, id, (long)at, flags)); }
int shmdt(const void* at) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_shmdt, (long)at)); }
int shmctl(int id, int cmd, struct shmid_ds* b) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_shmctl, id, cmd, (long)b)); }
typedef int mqd_t;
struct mq_attr { long mq_flags, mq_maxmsg, mq_msgsize, mq_curmsgs, __pad[4]; };
mqd_t mq_open(const char* name, int flags, ...) {
  if (*name != '/') return errno = 22, -1;
  va_list ap;
  va_start(ap, flags);
  long mode = flags & 0100 ? va_arg(ap, int) : 0;
  long attr = flags & 0100 ? (long)va_arg(ap, struct mq_attr*) : 0;
  va_end(ap);
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_open, (long)(name + 1), flags | 02000000, mode, attr));
}
int mq_close(mqd_t q) { return close(q); }
int mq_unlink(const char* name) {
  if (*name != '/') return errno = 22, -1;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_unlink, (long)(name + 1)));
}
int mq_timedsend(mqd_t q, const char* m, unsigned long n, unsigned prio, const struct timespec* t) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_timedsend, q, (long)m, (long)n, prio, (long)t));
}
long mq_timedreceive(mqd_t q, char* m, unsigned long n, unsigned* prio, const struct timespec* t) {
  return __ftl_sysret(__builtin_syscall(__FTL_NR_mq_timedreceive, q, (long)m, (long)n, (long)prio, (long)t));
}
int mq_send(mqd_t q, const char* m, unsigned long n, unsigned prio) { return mq_timedsend(q, m, n, prio, 0); }
long mq_receive(mqd_t q, char* m, unsigned long n, unsigned* prio) { return mq_timedreceive(q, m, n, prio, 0); }
int mq_notify(mqd_t q, const struct sigevent* ev) {
  if (ev && ev->sigev_notify == 2) return errno = 22, -1;
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_notify, q, (long)ev));
}
int mq_getattr(mqd_t q, struct mq_attr* a) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_getsetattr, q, 0, (long)a)); }
int mq_setattr(mqd_t q, const struct mq_attr* a, struct mq_attr* old) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_mq_getsetattr, q, (long)a, (long)old));
}
int clock_getres(int id, struct timespec* ts) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_clock_getres, id, (long)ts)); }
int clock_nanosleep(int id, int flags, const struct timespec* t, struct timespec* rem) {
  if (id == 3) return 22;
  if (id == 2) id = -6;
  return (int)-__builtin_syscall(__FTL_NR_clock_nanosleep, id, flags, (long)t, (long)rem);
}
int sched_get_priority_max(int policy) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_get_priority_max, policy)); }
int sched_get_priority_min(int policy) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_get_priority_min, policy)); }
int sched_getscheduler(int pid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_getscheduler, pid)); }
int sched_rr_get_interval(int pid, struct timespec* t) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sched_rr_get_interval, pid, (long)t)); }
int getsid(int pid) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getsid, pid)); }
int getgroups(int n, unsigned* list) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_getgroups, n, (long)list)); }
int setreuid(unsigned r, unsigned e) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setreuid, (long)(int)r, (long)(int)e)); }
int setregid(unsigned r, unsigned e) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setregid, (long)(int)r, (long)(int)e)); }
int seteuid(unsigned e) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setresuid, -1L, (long)(int)e, -1L)); }
int setegid(unsigned e) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setresgid, -1L, (long)(int)e, -1L)); }
int setpgrp(void) { return setpgid(0, 0); }
int chroot(const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_chroot, (long)path)); }
void sync(void) { __builtin_syscall(__FTL_NR_sync); }
int sethostname(const char* name, unsigned long n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_sethostname, (long)name, (long)n)); }
int setdomainname(const char* name, unsigned long n) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_setdomainname, (long)name, (long)n)); }
int linkat(int d1, const char* from, int d2, const char* to, int flags) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_linkat, d1, (long)from, d2, (long)to, flags)); }
int symlinkat(const char* target, int dir, const char* path) { return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_symlinkat, (long)target, dir, (long)path)); }
int fchownat(int dir, const char* path, unsigned uid, unsigned gid, int flags) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_fchownat, dir, (long)path, (long)uid, (long)gid, flags));
}
int fexecve(int fd, char* const* argv, char* const* envp) {
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_execveat, fd, (long)"", (long)argv, (long)envp, 0x1000));
}
void closefrom(int fd) { __builtin_syscall(__FTL_NR_close_range, fd, ~0UL >> 32, 0); }
int close_range(unsigned first, unsigned last, int flags) {
#if defined(__ftl_host_os__)
  if (flags || first > last) return errno = 22, -1;
#endif
  return (int)__ftl_sysret(__builtin_syscall(__FTL_NR_close_range, (long)first, (long)last, flags));
}
void* sbrk(long inc) {
  long cur = __builtin_syscall(__FTL_NR_brk, 0);
  if (inc && __builtin_syscall(__FTL_NR_brk, cur + inc) != cur + inc) return errno = 12, (void*)-1;
  return (void*)cur;
}
int brk(void* a) { return __builtin_syscall(__FTL_NR_brk, (long)a) == (long)a ? 0 : (errno = 12, -1); }
int getdtablesize(void) {
  struct rlimit l;
  return getrlimit(7, &l) == 0 && l.rlim_cur < 0x7fffffff ? (int)l.rlim_cur : 0x7fffffff;
}
int nice(int inc) {
  int n = 20 - (int)__builtin_syscall(__FTL_NR_getpriority, 0, 0) + inc;
  n = n < -20 ? -20 : n > 19 ? 19 : n;
  long r = __builtin_syscall(__FTL_NR_setpriority, 0, 0, n);
  return r < 0 ? (int)__ftl_sysret(r == -13 ? -1 : r) : n;
}
int tcgetpgrp(int fd) {
  int p;
  return ioctl(fd, 0x540F, &p) < 0 ? -1 : p;
}
int tcsetpgrp(int fd, int pgrp) { return ioctl(fd, 0x5410, &pgrp); }
#if !defined(__ftl_host_os__)
int ttyname_r(int fd, char* buf, unsigned long n) {
  if (!isatty(fd)) return errno;
  char path[32] = "/proc/self/fd/";
  __ftl_msg_put(path + 14, "", (unsigned long)fd, 1);
  long k = readlink(path, buf, n);
  if (k < 0) return errno;
  if ((unsigned long)k >= n) return 34;
  buf[k] = 0;
  return 0;
}
#endif
char* ttyname(int fd) {
  static char buf[128];
  int e = ttyname_r(fd, buf, sizeof buf);
  if (e) errno = e;
  return e ? 0 : buf;
}
unsigned ualarm(unsigned usec, unsigned interval) {
  long t[4] = {interval / 1000000, interval % 1000000, usec / 1000000, usec % 1000000}, old[4] = {0, 0, 0, 0};
  __builtin_syscall(__FTL_NR_setitimer, 0, (long)t, (long)old);
  return (unsigned)(old[2] * 1000000 + old[3]);
}
int daemon(int nochdir, int noclose) {
  int pid = fork();
  if (pid < 0) return -1;
  if (pid) _exit(0);
  if (setsid() < 0) return -1;
  if (!nochdir) chdir("/");
  if (!noclose) {
    int fd = open("/dev/null", 2);
    if (fd < 0) return -1;
    dup2(fd, 0), dup2(fd, 1), dup2(fd, 2);
    if (fd > 2) close(fd);
  }
  return 0;
}
void psignal(int sig, const char* s) {
  int p = s && *s;
  fprintf(stderr, "%s%s%s\n", p ? s : "", p ? ": " : "", strsignal(sig));
}
int siginterrupt(int sig, int flag) {
  struct sigaction a;
  if (sigaction(sig, 0, &a) < 0) return -1;
  a.sa_flags = flag ? a.sa_flags & ~0x10000000 : a.sa_flags | 0x10000000;
  return sigaction(sig, &a, 0);
}
int sigsetmask(int m) {
  unsigned long n = (unsigned)m, o = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&n, (long)&o, 8);
  return (int)o;
}
int sigblock(int m) {
  unsigned long n = (unsigned)m, o = 0;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 0, (long)&n, (long)&o, 8);
  return (int)o;
}
int siggetmask(void) { return sigblock(0); }
void siglongjmp(long* env, int v) {
  if (env[__FTL_SIGJMP_SAVE]) __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&env[__FTL_SIGJMP_SAVE + 1], 0, 8);
  longjmp(env, v);
}
static int __ftl_clone_forked(void* p) {
  struct __ftl_spawn_args* a = (struct __ftl_spawn_args*)p;
  __ftl_fork_after(1);
  int rc = ((int (*)(void*))a->at)((void*)a->path);
  _exit(rc);
}
void __ftl_spawn_child(struct __ftl_spawn_args* a) {
  if (a->fn) {
    int rc = a->fn(a->fn_arg);
    for (;;) __builtin_syscall(__FTL_NR_exit, rc);
  }
  const posix_spawnattr_t* at = a->at;
  long r = 0;
  int flags = at ? at->__flags : 0;
  for (int sig = 1; sig < 65; sig++) {
    unsigned long kact[4] = {0, 0, 0, 0}, old[4] = {0, 0, 0, 0};
    if (sig == 9 || sig == 19) continue;
    if (!((flags & 4) && (at->__sigdef.__bits[0] >> (sig - 1) & 1))) __builtin_syscall(__FTL_NR_rt_sigaction, sig, 0, (long)old, 8);
    else old[0] = 2;
    if (old[0] > 1) __builtin_syscall(__FTL_NR_rt_sigaction, sig, (long)kact, 0, 8);
  }
  if (flags & 2) r = __builtin_syscall(__FTL_NR_setpgid, 0, at->__pgroup);
  if (r >= 0 && (flags & 0x80)) r = __builtin_syscall(__FTL_NR_setsid);
#if !defined(__ftl_windows__)
  if (r >= 0 && (flags & 1)) r = __builtin_syscall(__FTL_NR_setresgid, -1L, __builtin_syscall(__FTL_NR_getgid), -1L);
  if (r >= 0 && (flags & 1)) r = __builtin_syscall(__FTL_NR_setresuid, -1L, __builtin_syscall(__FTL_NR_getuid), -1L);
#endif
  const posix_spawn_file_actions_t* fa = a->fa;
  for (int i = 0; r >= 0 && fa && i < fa->__n; i++) {
    struct __ftl_spawn_action* x = &fa->__a[i];
    if (x->kind == 0) r = x->fd == x->to ? __builtin_syscall(__FTL_NR_fcntl, x->fd, 2, 0) : __builtin_syscall(__FTL_NR_dup3, x->fd, x->to, 0);
    else if (x->kind == 1) r = __builtin_syscall(__FTL_NR_close, x->fd) == -9 && x->fd < 0 ? -9 : 0;
    else if (x->kind == 2) r = __builtin_syscall(__FTL_NR_chdir, (long)x->path);
    else if (x->kind == 4) r = __builtin_syscall(__FTL_NR_close_range, x->fd, (long)~0U, 0);
    else {
      r = __builtin_syscall(__FTL_NR_openat, -100L, (long)x->path, x->to, x->mode);
      if (r >= 0 && r != x->fd) {
        long fd = r;
        r = __builtin_syscall(__FTL_NR_dup3, fd, x->fd, 0);
        __builtin_syscall(__FTL_NR_close, fd);
      }
    }
  }
  if (r >= 0) {
    unsigned long mask = (flags & 8) ? at->__sigmask.__bits[0] : a->mask;
    __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&mask, 0, 8);
    r = __builtin_syscall(__FTL_NR_execve, (long)a->path, (long)a->argv, (long)a->envp);
  }
  a->err = (int)-r;
  for (;;) __builtin_syscall(__FTL_NR_exit, 127);
}
#if !defined(__ftl_host_os__)
long __ftl_spawn_clone(long flags, char* stack, int* ptid, int* ctid, char* tls, struct __ftl_spawn_args* a) {
  if (!flags) __ftl_spawn_child(a);
  return __builtin_syscall(__FTL_NR_clone, flags, (long)stack, (long)ptid, (long)ctid, (long)tls);
}
#endif
#if !defined(__ftl_host_os__)
int clone(int (*fn)(void*), void* stack, int flags, void* arg, ...) {
  if (!fn || !stack) {
    errno = 22;
    return -1;
  }
  va_list ap;
  va_start(ap, arg);
  int* ptid = flags & 0x101000 ? va_arg(ap, int*) : (int*)0;
  if (!ptid && (flags & 0x1280000)) (void)va_arg(ap, int*);
  char* tls = flags & 0x80000 ? va_arg(ap, char*) : (char*)0;
  if (!tls && (flags & 0x1200000)) (void)va_arg(ap, char*);
  int* ctid = flags & 0x1200000 ? va_arg(ap, int*) : (int*)0;
  va_end(ap);
  int shares = flags & 0x100;
  if (!shares) {
    if (__ftl_fflush_hook) __ftl_fflush_hook();
    __ftl_flush();
    __ftl_fork_prepare();
  }
  struct __ftl_spawn_args* a = (struct __ftl_spawn_args*)(((long)stack - (long)sizeof(struct __ftl_spawn_args)) & ~63L);
  a->fn = fn, a->fn_arg = arg;
  if (!shares) a->fn = __ftl_clone_forked, a->fn_arg = a, a->at = (const posix_spawnattr_t*)fn, a->path = (const char*)arg;
  long r = __ftl_spawn_clone(flags, (char*)a, ptid, ctid, tls, a);
  if (!shares) __ftl_fork_after(0);
  return (int)__ftl_sysret(r);
}
#endif
#if !defined(__ftl_windows__)
int __ftl_spawn(int* pid, const char* path, const posix_spawn_file_actions_t* fa, const posix_spawnattr_t* at,
                char* const* argv, char* const* envp, int search) {
  char found[4096];
  if (search && !*path) return 2;
  if (search && !strchr(path, '/')) {
    const char* d = getenv("PATH");
    int ok = 0, seen = 0;
    for (d = d ? d : __ftl_cs_path; d && !ok;) {
      d = __ftl_path_next(d, path, found);
      struct stat st;
      if (stat(found, &st) == 0) {
        seen = 1;
        ok = (st.st_mode & 0170000) == 0100000 && access(found, 1) == 0;
      }
    }
    if (!ok) return seen ? 13 : 2;
    path = found;
  }
  struct __ftl_spawn_args a;
  a.fn = 0;
  a.path = path;
  a.fa = fa;
  a.at = at;
  a.argv = argv;
  a.envp = envp ? envp : environ;
  a.err = 0;
  long size = 65536;
  long m = __builtin_syscall(__FTL_NR_mmap, 0, size, 3, 0x22, -1, 0);
  if (m < 0 && m > -4096) return (int)-m;
  unsigned long all = ~0UL;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&all, (long)&a.mask, 8);
  long child = __ftl_spawn_clone(0x4000 | 0x100 | 17, (char*)m + size - 64, 0, 0, 0, &a);
  if (child > 0 && a.err) __builtin_syscall(__FTL_NR_wait4, child, 0, 0, 0);
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&a.mask, 0, 8);
  __builtin_syscall(__FTL_NR_munmap, m, size);
  if (child < 0) return (int)-child;
  if (a.err) return a.err;
  if (pid) *pid = (int)child;
  return 0;
}
#endif
DIR* fdopendir(int fd) {
  struct stat st;
  if (fstat(fd, &st) < 0) return 0;
  if ((st.st_mode & 0170000) != 0040000) { errno = 20; return 0; }
  DIR* d = (DIR*)malloc(sizeof(DIR));
  if (!d) {
    errno = 12;
    return 0;
  }
  d->fd = fd;
  d->pos = d->len = 0;
  return d;
}
DIR* opendir(const char* path) {
  int fd = (int)__ftl_sysret(__builtin_syscall(__FTL_NR_openat, -100L, (long)path, __FTL_O_DIRECTORY | 02000000, 0));
  if (fd < 0) return 0;
  DIR* d = fdopendir(fd);
  if (!d) __builtin_syscall(__FTL_NR_close, fd);
  return d;
}
int dirfd(DIR* d) { return d->fd; }
struct dirent* readdir(DIR* d) {
  if (d->pos >= d->len) {
    long n = __builtin_syscall(__FTL_NR_getdents64, d->fd, (long)d->buf, sizeof d->buf);
    if (n <= 0) { if (n < 0 && n != -2) errno = (int)-n; return 0; }
    d->len = n;
    d->pos = 0;
  }
  char* rec = d->buf + d->pos;
  unsigned short reclen = *(unsigned short*)(rec + 16);
  d->pos += reclen;
  memcpy(&d->entry, rec, reclen < sizeof d->entry ? reclen : sizeof d->entry);
  d->entry.d_name[255] = 0;
  return &d->entry;
}
