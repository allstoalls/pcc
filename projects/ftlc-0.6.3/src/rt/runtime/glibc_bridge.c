// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

long __ftl_glibc_bridge_dlsym;

__attribute__((noinline)) long __ftl_glibc_bridge_call(long a, long b, long c, long d, long fn) {
  return __builtin_syscall(__FTL_NR_getpid, a, b, c, d, fn);
}
void* __ftl_glibc_bridge_thread_main(void* thread);
__attribute__((noinline)) long __ftl_glibc_bridge_entry(long which) {
  if (which == 99) __ftl_glibc_bridge_thread_main(0);
  return __builtin_syscall(__FTL_NR_getpid);
}
__attribute__((noinline)) long __ftl_glibc_bridge_main_entry(long which) { return __builtin_syscall(__FTL_NR_getpid, which); }
__attribute__((noinline)) long __ftl_glibc_bridge_start_main(long main, long argc, long argv, long fn) {
  return __builtin_syscall(__FTL_NR_getpid, main, argc, argv, fn);
}

static _Alignas(4096) struct {
  long dlsym, dlerror, dlopen, dlclose, dladdr, exit, pthread_join, pthread_getattr_np, pthread_attr_getstack,
    pthread_attr_destroy, pthread_attr_init, pthread_attr_setstack, pthread_attr_setstacksize, pthread_create,
    pthread_self, pthread_key_create, pthread_setspecific, pthread_exit, fork, __errno_location, __cxa_atexit,
    __libc_start_main;
  long rtld_fini;
  long pad[512 - 23];
} __ftl_glibc_bridge_slots;
#define __FTL_GLIBC_BRIDGE(name, a, b, c, d) \
  __ftl_glibc_bridge_call((long)(a), (long)(b), (long)(c), (long)(d), __ftl_glibc_bridge_slots.name)

static void __ftl_glibc_bridge_segv(int sig, siginfo_t* info, void* uc) {
  unsigned long at = (unsigned long)info->si_addr;
#if defined(__x86_64__)
  unsigned long pc = ((unsigned long*)uc)[21];
#else
  unsigned long pc = ((unsigned long*)uc)[55];
#endif
  if (at == pc && at < 0x10000)
    __ftl_dl_say("ftlc: a library called the program through a function pointer FTLC did not convert for it (one in a "
                 "struct, such as sa_sigaction): pass it through __builtin_ftl_callback\n");
  struct sigaction dfl = {0};
  sigaction(11, &dfl, 0);
}
static int __ftl_glibc_bridge_guarded;
static void __ftl_glibc_bridge_guard(void) {
  if (__ftl_glibc_bridge_guarded) return;
  __ftl_glibc_bridge_guarded = 1;
  struct sigaction old, act = {0};
  if (sigaction(11, 0, &old) || old.sa_handler) return;
  act.sa_sigaction = __ftl_glibc_bridge_segv;
  act.sa_flags = 4;
  sigaction(11, &act, 0);
}

void* __ftl_glibc_bridge_open(const char* file, int mode) {
  __ftl_glibc_bridge_guard();
  return (void*)__FTL_GLIBC_BRIDGE(dlopen, file, mode, 0, 0);
}
void* __ftl_glibc_bridge_sym(void* handle, const char* name) {
  __ftl_glibc_bridge_guard();
  return (void*)__FTL_GLIBC_BRIDGE(dlsym, handle, name, 0, 0);
}
int __ftl_glibc_bridge_close(void* handle) { return (int)__FTL_GLIBC_BRIDGE(dlclose, handle, 0, 0, 0); }
char* __ftl_glibc_bridge_error(void) { return (char*)__FTL_GLIBC_BRIDGE(dlerror, 0, 0, 0, 0); }
int __ftl_glibc_bridge_addr(const void* addr, void* info) { return (int)__FTL_GLIBC_BRIDGE(dladdr, addr, info, 0, 0); }

static int __ftl_glibc_bridge_exiting;
static void __ftl_glibc_bridge_at_exit(long which);
void __ftl_glibc_bridge_exit(int code) {
  if (__ftl_glibc_bridge_exiting) __ftl_glibc_bridge_at_exit(1);
  __FTL_GLIBC_BRIDGE(exit, code, 0, 0, 0);
}
static void __ftl_glibc_bridge_at_exit(long which) {
  if (which == 1) {
    __ftl_glibc_bridge_exiting = 1;
    if (__ftl_statics_hook) {
      __ftl_statics_hook();
      __ftl_statics_hook = 0;
    }
    if (__ftl_atexit_hook) __ftl_atexit_hook();
  } else if (__ftl_glibc_bridge_slots.rtld_fini) {
    __FTL_GLIBC_BRIDGE(rtld_fini, 0, 0, 0, 0);
  }
  if (__ftl_fflush_hook) __ftl_fflush_hook();
  __ftl_flush();
}

void __ftl_glibc_bridge_enter(void);
void __ftl_glibc_bridge_start(long argc, char** argv, long rtld_fini) {
  long* slot = (long*)&__ftl_glibc_bridge_slots;
  const char* name = "dlsym\0dlerror\0dlopen\0dlclose\0dladdr\0exit\0pthread_join\0pthread_getattr_np\0pthread_attr_getstack\0pthread_attr_destroy\0pthread_attr_init\0pthread_attr_setstack\0pthread_attr_setstacksize\0pthread_create\0pthread_self\0pthread_key_create\0pthread_setspecific\0pthread_exit\0fork\0__errno_location\0__cxa_atexit\0__libc_start_main\0";
  slot[0] = __ftl_glibc_bridge_dlsym;
  for (int i = 1; name += __builtin_strlen(name) + 1, *name; i++) {
    slot[i] = __ftl_glibc_bridge_call(0, (long)name, 0, 0, slot[0]);
    if (!slot[i]) {
      __ftl_dl_say("ftlc: the system's C library has no ");
      __ftl_dl_say(name);
      __ftl_dl_say("\n");
      abort();
    }
  }
  __ftl_glibc_bridge_slots.rtld_fini = rtld_fini;
  __FTL_XADD4(&__ftl_live_threads, 1);
  __builtin_syscall(__FTL_NR_mprotect, (long)slot, 4096, 1);
  long h = __ftl_glibc_bridge_entry(0);
  __FTL_GLIBC_BRIDGE(__cxa_atexit, h, 2, 0, 0);
  __FTL_GLIBC_BRIDGE(__cxa_atexit, h, 1, 0, 0);
  __ftl_glibc_bridge_start_main(__ftl_glibc_bridge_main_entry(0), argc, (long)argv, __ftl_glibc_bridge_slots.__libc_start_main);
  abort();
}

struct __ftl_glibc_bridge_thread {
  struct __ftl_thread t;
  long handle;
  long env[32];
};
void* __ftl_glibc_bridge_self(void) {
  return __ftl_self_thread ? (char*)__ftl_self_thread - 64 : (char*)__builtin_ftl_asm(19);
}
static __thread int __ftl_glibc_bridge_entered;
void* __ftl_glibc_bridge_thread_main(void* thread) {
  if ((unsigned long)thread < 16) {
    __ftl_glibc_bridge_enter();
    __ftl_glibc_bridge_at_exit((long)thread);
    return 0;
  }
  struct __ftl_glibc_bridge_thread* d = (struct __ftl_glibc_bridge_thread*)thread;
  if (!d->t.fn) {
    if (!d->env[0]) {
      __ftl_visitor_gone();
      __FTL_XADD4(&__ftl_live_threads, -1);
    }
    __ftl_self_thread = 0;
    __ftl_glibc_bridge_entered = 0;
    __builtin_syscall(__FTL_NR_munmap, (long)d, 4096);
    return 0;
  }
  __FTL_STORE4(&d->t.tid, (int)__builtin_syscall(__FTL_NR_gettid));
  if (!setjmp(d->env)) __ftl_thread_main(&d->t);
  __FTL_STORE4(&d->t.tid, 0);
  __ftl_futex_wake(&d->t.tid, 0x7fffffff);
  return 0;
}
void __ftl_glibc_bridge_leave(struct __ftl_thread* t, void* r) {
  struct __ftl_glibc_bridge_thread* d = (struct __ftl_glibc_bridge_thread*)t;
  if (d && d->t.fn) longjmp(d->env, 1);
  if (d) d->env[0] = 1;
  __FTL_GLIBC_BRIDGE(pthread_exit, r, 0, 0, 0);
  for (;;) __builtin_syscall(__FTL_NR_exit, 0);
}
void __ftl_glibc_bridge_release(struct __ftl_thread* t) {
  __FTL_GLIBC_BRIDGE(pthread_join, ((struct __ftl_glibc_bridge_thread*)t)->handle, 0, 0, 0);
  __builtin_syscall(__FTL_NR_munmap, (long)t, 4096);
}
int __ftl_glibc_bridge_tid(struct __ftl_thread* t) {
  while (__FTL_LOAD4(&t->tid) == -1) sched_yield();
  return t->tid;
}
void __ftl_glibc_bridge_stack(struct __ftl_thread* t, long* lo, long* hi) {
  long attr[8], size = 0;
  if (__FTL_GLIBC_BRIDGE(pthread_getattr_np, ((struct __ftl_glibc_bridge_thread*)t)->handle, attr, 0, 0)) return;
  __FTL_GLIBC_BRIDGE(pthread_attr_getstack, attr, lo, &size, 0);
  __FTL_GLIBC_BRIDGE(pthread_attr_destroy, attr, 0, 0, 0);
  *hi = (*lo + size - __ftl_tls_info[1]) & ~15L;
}
struct __ftl_thread* __ftl_glibc_bridge_create(void* (*fn)(void*), void* arg, long stack, unsigned long* out, long top) {
  long r = __builtin_syscall(__FTL_NR_mmap, 0, 4096, 3, 0x22, -1, 0);
  if (r < 0 && r > -4096) return 0;
  struct __ftl_glibc_bridge_thread* d = (struct __ftl_glibc_bridge_thread*)r;
  d->t.tid = -1;
  d->t.fn = fn;
  d->t.arg = arg;
  d->t.stack_top = top;
  d->t.stack_size = stack;
  if (out) *out = (unsigned long)d;
  long attr[8];
  __FTL_GLIBC_BRIDGE(pthread_attr_init, attr, 0, 0, 0);
  if (top) __FTL_GLIBC_BRIDGE(pthread_attr_setstack, attr, top - stack, stack, 0);
  else __FTL_GLIBC_BRIDGE(pthread_attr_setstacksize, attr, (stack + __ftl_tls_info[1] + 4095) & ~4095L, 0, 0);
  __FTL_XADD4(&__ftl_live_threads, 1);
  unsigned long all = ~0UL;
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&all, (long)&d->t.sigmask, 8);
  unsigned long mask = d->t.sigmask;
  int e = (int)__FTL_GLIBC_BRIDGE(pthread_create, &d->handle, attr, __ftl_glibc_bridge_entry(0), d);
  __builtin_syscall(__FTL_NR_rt_sigprocmask, 2, (long)&mask, 0, 8);
  __FTL_GLIBC_BRIDGE(pthread_attr_destroy, attr, 0, 0, 0);
  if (!e) return &d->t;
  __FTL_XADD4(&__ftl_live_threads, -1);
  __builtin_syscall(__FTL_NR_munmap, (long)d, 4096);
  return 0;
}

static unsigned __ftl_glibc_bridge_key;
static int __ftl_glibc_bridge_key_lock;
static int __ftl_glibc_bridge_key_made;
void __ftl_glibc_bridge_enter(void) {
  if (__ftl_glibc_bridge_entered) return;
  __ftl_glibc_bridge_entered = 1;
  long tid = __builtin_syscall(__FTL_NR_gettid);
  if (__ftl_self_thread || tid == __builtin_syscall(__FTL_NR_getpid)) return;
  long r = __builtin_syscall(__FTL_NR_mmap, 0, 4096, 3, 0x22, -1, 0);
  if (r < 0 && r > -4096) abort();
  struct __ftl_glibc_bridge_thread* d = (struct __ftl_glibc_bridge_thread*)r;
  d->t.tid = (int)tid;
  d->handle = __FTL_GLIBC_BRIDGE(pthread_self, 0, 0, 0, 0);
  __ftl_self_thread = &d->t;
  __ftl_tid = (int)tid;
  __FTL_XADD4(&__ftl_live_threads, 1);
  __ftl_spin_lock(&__ftl_glibc_bridge_key_lock);
  if (!__ftl_glibc_bridge_key_made) {
    __FTL_GLIBC_BRIDGE(pthread_key_create, &__ftl_glibc_bridge_key, __ftl_glibc_bridge_entry(0), 0, 0);
    __ftl_glibc_bridge_key_made = 1;
  }
  __ftl_spin_unlock(&__ftl_glibc_bridge_key_lock);
  __FTL_GLIBC_BRIDGE(pthread_setspecific, __ftl_glibc_bridge_key, d, 0, 0);
  __ftl_tls_init();
}
long __ftl_glibc_bridge_fork(long sig) {
  if (sig != 17) return __builtin_syscall(__FTL_NR_clone, sig, 0, 0, 0, 0);
  long r = (int)__FTL_GLIBC_BRIDGE(fork, 0, 0, 0, 0);
  return r < 0 ? -(long)*(int*)__FTL_GLIBC_BRIDGE(__errno_location, 0, 0, 0, 0) : r;
}
