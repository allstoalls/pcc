// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

long __ftl_tls_info[5] = {1, 1, 1, 64, 1};
void __ftl_ssp_init(void) {
  const unsigned char* r = (const unsigned char*)__ftl_auxval(25);
  unsigned long c = 0;
  for (int i = 1; r && i < 8; i++) c |= (unsigned long)r[i] << (8 * i);
  ((unsigned long*)__ftl_tls_info[2])[5] = c;
}
long __ftl_futex_wait(volatile void* a, int v);
long __ftl_futex_wait_ns(volatile void* a, int v, long ns);
void __ftl_futex_wake(volatile void* a, int n);
long __ftl_now_ns(void) {
  long ts[2];
#if defined(__APPLE__)
  __ftl_clock_gettime(4, ts);
#else
  __ftl_clock_gettime(1, ts);
#endif
  return ts[0] * 1000000000 + ts[1];
}
void* __ftl_self_tp(void) {
  if (__builtin_ftl_glibc_bridge()) return __builtin_ftl_glibc_bridge_self();
  return (void*)__builtin_ftl_asm(19);
}
int sched_yield(void);
void __ftl_mutex_lock_slow(int* m) {
  for (int spin = 0; spin < 100; spin++) {
    if (__FTL_LOAD4(m) == 0 && __FTL_LOCK4(m) == 0) return;
    __builtin_ftl_asm(5);
  }
  while (__FTL_XCHG4(m, 2)) __ftl_futex_wait(m, 2);
}
void __ftl_mutex_lock(int* m) { if (__FTL_LOCK4(m) != 0) __ftl_mutex_lock_slow(m); }
int __ftl_mutex_trylock(int* m) { return __FTL_LOCK4(m) == 0; }
void __ftl_mutex_unlock(int* m) { if (__FTL_UNLOCK4(m) == 2) __ftl_futex_wake(m, 1); }
typedef struct __ftl_cw { struct __ftl_cw* next; struct __ftl_cw* prev; int state, pad; } __ftl_cw;
void __ftl_cond_enter(long* c, long* node) {
  __ftl_cw* n = (__ftl_cw*)node;
  n->next = 0;
  n->state = 0;
  __ftl_mutex_lock((int*)c);
  n->prev = (__ftl_cw*)c[2];
  if (n->prev) n->prev->next = n;
  else c[1] = (long)n;
  c[2] = (long)n;
  __ftl_mutex_unlock((int*)c);
}
long __ftl_cond_sleep(long* c, long* node, long ns) {
  __ftl_cw* n = (__ftl_cw*)node;
  int* w = &n->state;
  long end = ns > 0 ? __ftl_now_ns() + ns : 0;
  int v;
  while ((v = __FTL_LOAD4(w)) != 1) {
    long left = ns > 0 ? end - __ftl_now_ns() : 0;
    if (v == 2 || (!v && ns < 0)) __ftl_futex_wait(w, v);
    else if (!v && left > 0) __ftl_futex_wait_ns(w, v, left);
    else {
      __ftl_mutex_lock((int*)c);
      int state = __FTL_LOAD4(w);
      if (state == 0 || state == 3) {
        if (n->prev) n->prev->next = n->next;
        else c[1] = (long)n->next;
        if (n->next) n->next->prev = n->prev;
        else c[2] = (long)n->prev;
      }
      __ftl_mutex_unlock((int*)c);
      if (state == 3) return -125;
      if (state == 0) return -110;
    }
  }
  return 0;
}
long __ftl_cond_wait_ns(long* c, int* m, long ns) {
  long node[3];
  __ftl_cond_enter(c, node);
  __ftl_mutex_unlock(m);
  long r = __ftl_cond_sleep(c, node, ns);
  while (__FTL_XCHG4(m, 2)) __ftl_futex_wait(m, 2);
  return r;
}
void __ftl_cond_notify(long* c, int all) {
  if (!__FTL_LOAD8(c + 1)) return;
  __ftl_mutex_lock((int*)c);
  __ftl_cw* n = (__ftl_cw*)c[1];
  __ftl_cw* last = all ? (__ftl_cw*)c[2] : n;
  if (n) {
    c[1] = (long)last->next;
    if (last->next) last->next->prev = 0;
    else c[2] = 0;
    for (__ftl_cw* p = n;; p = p->next) {
      __FTL_STORE4(&p->state, 2);
      if (p == last) break;
    }
  }
  __ftl_mutex_unlock((int*)c);
  while (n) {
    __ftl_cw* next = n == last ? 0 : n->next;
    int* w = &n->state;
    __FTL_XCHG4(w, 1);
    __ftl_futex_wake(w, 1);
    n = next;
  }
}
long __ftl_pcond_wait_ns(int* c, int* m, long ns) {
  __FTL_XADD4(c + 1, 1);
  int s = __FTL_LOAD4(c);
  __ftl_mutex_unlock(m);
  long r = -110;
  if (ns < 0) r = __ftl_futex_wait(c, s);
  else if (ns > 0) r = __ftl_futex_wait_ns(c, s, ns);
  __FTL_XADD4(c + 1, -1);
  while (__FTL_XCHG4(m, 2)) __ftl_futex_wait(m, 2);
  return r;
}
void __ftl_pcond_notify(int* c, int all) {
  __FTL_XADD4(c, 1);
  if (__FTL_LOAD4(c + 1)) __ftl_futex_wake(c, all ? 0x7fffffff : 1);
}
int __ftl_wait_seq[64][2];
int* __ftl_wait_slot(const volatile void* p) { return __ftl_wait_seq[((unsigned long)p >> 4) & 63]; }
#if defined(__aarch64__)
#define __FTL_WAIT_LOAD(T, p) ((T)__builtin_ftl_asm(11 | sizeof(T) << 8, 0, (p)))
#else
#define __FTL_WAIT_LOAD(T, p) (*(volatile T*)(p))
#endif
void __ftl_atomic_wait(const volatile void* p, long old, long w) {
  int* q = __ftl_wait_slot(p);
  for (;;) {
    __FTL_XADD4(q + 1, 1);
    int s = __FTL_LOAD4(q);
    if (w != 1 && w != 2 && w != 4 && w != 8) {
      __ftl_futex_wait_ns(q, s, 1000000);
      __FTL_XADD4(q + 1, -1);
      return;
    }
    long v = w == 1 ? (long)__FTL_WAIT_LOAD(unsigned char, p)
        : w == 2   ? (long)__FTL_WAIT_LOAD(unsigned short, p)
        : w == 4   ? (long)__FTL_WAIT_LOAD(unsigned int, p)
                   : __FTL_WAIT_LOAD(long, p);
    long o = w == 1 ? (long)(unsigned char)old : w == 2 ? (long)(unsigned short)old : w == 4 ? (long)(unsigned int)old : old;
    if (v != o) {
      __FTL_XADD4(q + 1, -1);
      return;
    }
    __ftl_futex_wait(q, s);
    __FTL_XADD4(q + 1, -1);
  }
}
void __ftl_atomic_wait_ns(const volatile void* p, long old, long ns) {
  int* q = __ftl_wait_slot(p);
  __FTL_XADD4(q + 1, 1);
  int s = __FTL_LOAD4(q);
  if (__FTL_WAIT_LOAD(unsigned int, p) == (unsigned int)old && ns > 0) __ftl_futex_wait_ns(q, s, ns);
  __FTL_XADD4(q + 1, -1);
}
void __ftl_atomic_notify(const volatile void* p) {
  int* q = __ftl_wait_slot(p);
  __FTL_XADD4(q, 1);
  if (__FTL_LOAD4(q + 1)) __ftl_futex_wake(q, 0x7fffffff);
}
int __ftl_guard_waiters;
int __ftl_gettid(void);
void __ftl_guard_abort(long* g) {
  __FTL_XCHG8(g, 0);
  if (__FTL_LOAD4(&__ftl_guard_waiters)) __ftl_futex_wake(g, 0x7fffffff);
}
int __ftl_guard_acquire(long* g) {
  long me = -1 - (long)__ftl_gettid();
  for (;;) {
    long v = __FTL_CAS8(g, 0, me);
    if (v == 0 || v == me) return 1;
    if (v > 0) return 0;
    __FTL_XADD4(&__ftl_guard_waiters, 1);
    if (__FTL_LOAD8(g) == v) __ftl_futex_wait_ns(g, (int)v, 1000000);
    __FTL_XADD4(&__ftl_guard_waiters, -1);
  }
}
void __ftl_guard_release(long* g, long* seq) {
  long s = __FTL_XADD8(seq, 1) + 1;
  __FTL_XCHG8(g, s);
  if (__FTL_LOAD4(&__ftl_guard_waiters)) __ftl_futex_wake(g, 0x7fffffff);
}
struct __ftl_thread {
  int tid;
  int detached;
  void* (*fn)(void*);
  void* arg;
  void* result;
  char* map;
  long map_size;
  struct __ftl_thread* next_dead;
  unsigned long sigmask;
#if defined(__linux__)
  long stack_top, stack_size;
  int cancel_lock, cancel_pending;
  int* cancel_wait;
#endif
};
__thread struct __ftl_thread* __ftl_self_thread;
struct __ftl_thread __ftl_main_thread = {-1};
#define __FTL_HANDLE(t) ((t) ? (t) : &__ftl_main_thread)
__thread int __ftl_tid;
void __ftl_thread_main(struct __ftl_thread* t);
void __ftl_tls_fini(void);
void __ftl_thread_exit(void* r);
void __ftl_tls_init(void);
long __ftl_thread_stack = 8388608;
struct __ftl_thread* __ftl_detached;
int __ftl_detached_lock;
struct __ftl_thread* __ftl_thread_create(void* (*fn)(void*), void* arg, long stack, unsigned long* out);
void* __ftl_thread_join(struct __ftl_thread* t);
void __ftl_thread_detach(struct __ftl_thread* t) {
  if (t == &__ftl_main_thread) return;
  __ftl_spin_lock(&__ftl_detached_lock);
  if (t->detached) {
    __ftl_spin_unlock(&__ftl_detached_lock);
    return;
  }
  t->detached = 1;
  t->next_dead = __ftl_detached;
  __ftl_detached = t;
  __ftl_spin_unlock(&__ftl_detached_lock);
}
unsigned __ftl_hw_threads(void) {
  unsigned long set[16];
  long n = __builtin_syscall(__FTL_NR_sched_getaffinity, 0, (long)sizeof set, (long)set);
  if (n <= 0) return 1;
  unsigned c = 0;
  for (long i = 0; i < n / 8; i++)
    for (unsigned long w = set[i]; w; w &= w - 1) c++;
  return c ? c : 1;
}
typedef struct { void (*fn)(void*, long); void* ctx; int n, next, done, pad; } __ftl_par_job;
static int __ftl_par_lock;
static int __ftl_par_workers = -1;
static int __ftl_par_gen;
static int __ftl_par_users;
static __ftl_par_job* __ftl_par_cur;
static __thread int __ftl_par_inside;
char* getenv(const char* name);
static void __ftl_par_take(__ftl_par_job* j) {
  __ftl_par_inside = 1;
  for (int i; (i = __FTL_XADD4(&j->next, 1)) < j->n;)
    if (j->fn(j->ctx, i), __FTL_XADD4(&j->done, 1) == j->n - 1) __ftl_futex_wake(&j->done, 1);
  __ftl_par_inside = 0;
}
static void* __ftl_par_worker(void* p) {
  for (int g = (int)(long)p;;) {
    while (__FTL_LOAD4(&__ftl_par_gen) == g) __ftl_futex_wait(&__ftl_par_gen, g);
    g = __FTL_LOAD4(&__ftl_par_gen);
    __FTL_XADD4(&__ftl_par_users, 1);
    __ftl_par_job* j = (__ftl_par_job*)__FTL_LOADP(&__ftl_par_cur);
    if (j) __ftl_par_take(j);
    __FTL_XADD4(&__ftl_par_users, -1);
  }
  return 0;
}
int __ftl_par_threads(void) {
  if (__ftl_par_inside) return 1;
  if (__FTL_LOAD4(&__ftl_par_workers) < 0) {
    __ftl_mutex_lock(&__ftl_par_lock);
    if (__ftl_par_workers < 0) {
      long n = __ftl_hw_threads();
      const char* e = getenv("FTLC_THREADS");
      long cap = e ? atol(e) : 0;
      if (cap > 0 && cap < n) n = cap;
      int w = 0;
      while (w < n - 1 && w < 255 && __ftl_thread_create(__ftl_par_worker, (void*)(long)__ftl_par_gen, 0, 0)) w++;
      extern int __ftl_live_threads;
      __FTL_XADD4(&__ftl_live_threads, -w);
      __FTL_STORE4(&__ftl_par_workers, w);
    }
    __ftl_mutex_unlock(&__ftl_par_lock);
  }
  return __ftl_par_workers + 1;
}
void __ftl_par_run(void (*fn)(void*, long), void* ctx, long n) {
  __ftl_par_job j = {fn, ctx, (int)n, 0, 0, 0};
  if (n < 2 || __ftl_par_threads() < 2 || !__ftl_mutex_trylock(&__ftl_par_lock)) {
    int in = __ftl_par_inside;
    __ftl_par_inside = 1;
    for (long i = 0; i < n; i++) fn(ctx, i);
    __ftl_par_inside = in;
    return;
  }
  __FTL_XCHGP(&__ftl_par_cur, (long)&j);
  __FTL_XADD4(&__ftl_par_gen, 1);
  __ftl_futex_wake(&__ftl_par_gen, 0x7fffffff);
  __ftl_par_take(&j);
  for (int d; (d = __FTL_LOAD4(&j.done)) != j.n;) __ftl_futex_wait(&j.done, d);
  __FTL_XCHGP(&__ftl_par_cur, 0);
  while (__FTL_LOAD4(&__ftl_par_users)) sched_yield();
  __ftl_mutex_unlock(&__ftl_par_lock);
}
typedef unsigned long pthread_t;
typedef struct { int __lock; int __kind; long __owner; int __count; int __pad; long __r[2]; } pthread_mutex_t;
typedef struct { long __c[3]; long __clock; long __r[2]; } pthread_cond_t;
typedef struct { int __detach; int __inherit; long __stack; long __r[5]; } pthread_attr_t;
typedef int pthread_mutexattr_t;
typedef int pthread_condattr_t;
typedef int pthread_once_t;
typedef unsigned int pthread_key_t;
typedef struct { pthread_mutex_t __m; pthread_cond_t __c; int __readers; int __writer; int __wwait; int __prefer_writer; } pthread_rwlock_t;
typedef int pthread_rwlockattr_t;
typedef struct { pthread_mutex_t __m; pthread_cond_t __c; unsigned __count; unsigned __left; unsigned __phase; int __inside; } pthread_barrier_t;
typedef int pthread_barrierattr_t;
typedef int pthread_spinlock_t;
void (*__ftl_key_dtors[1024])(void*);
int __ftl_key_used[1024];
unsigned int __ftl_key_cur[1024];
unsigned int __ftl_key_seq[1024];
__thread void* __ftl_key_vals[1024];
__thread unsigned int __ftl_key_of[1024];
int __ftl_key_end;
int pthread_key_create(pthread_key_t* k, void (*d)(void*)) {
  for (unsigned n = 0; n < 1024; n++) {
    if (__FTL_LOAD4(&__ftl_key_used[n]) || __FTL_CAS4(&__ftl_key_used[n], 0, 1) != 0) continue;
    unsigned seq = ++__ftl_key_seq[n] & 0x3fffff;
    if (!seq) seq = __ftl_key_seq[n] = 1;
    __ftl_key_dtors[n] = d;
    for (int e; (e = __FTL_LOAD4(&__ftl_key_end)) <= (int)n && __FTL_CAS4(&__ftl_key_end, e, (int)n + 1) != e;) {}
    __FTL_XCHG4((int*)&__ftl_key_cur[n], (int)(n | seq << 10));
    *k = n | seq << 10;
    return 0;
  }
  return 11;
}
int pthread_key_delete(pthread_key_t k) {
  unsigned n = k & 1023;
  if (!k || __ftl_key_cur[n] != k) return 22;
  __FTL_XCHG4((int*)&__ftl_key_cur[n], 0);
  __FTL_XCHG4(&__ftl_key_used[n], 0);
  return 0;
}
int pthread_setspecific(pthread_key_t k, const void* v) {
  unsigned n = k & 1023;
  if (!k || __ftl_key_cur[n] != k) return 22;
  __ftl_key_vals[n] = (void*)v;
  __ftl_key_of[n] = k;
  return 0;
}
void* pthread_getspecific(pthread_key_t k) {
  unsigned n = k & 1023;
  return k && __ftl_key_of[n] == k ? __ftl_key_vals[n] : 0;
}
void __ftl_tls_dtors(void) {
  for (int round = 0; round < 4; round++) {
    int any = 0;
    for (int n = 0, end = __FTL_LOAD4(&__ftl_key_end); n < end; n++) {
      void* v = __ftl_key_vals[n];
      unsigned k = __ftl_key_of[n];
      if (v && k && __FTL_LOAD4((int*)&__ftl_key_cur[n]) == (int)k && __ftl_key_dtors[n]) {
        __ftl_key_vals[n] = 0;
        __ftl_key_dtors[n](v);
        any = 1;
      }
    }
    if (!any) break;
  }
}
struct __ftl_atfork_rec { void (*pre)(void); void (*parent)(void); void (*child)(void); };
struct __ftl_atfork_rec* __ftl_atfork_recs;
int __ftl_atfork_n;
int __ftl_atfork_cap;
int __ftl_atfork_mu;
extern int __ftl_tz_mu;
int pthread_atfork(void (*pre)(void), void (*parent)(void), void (*child)(void)) {
  __ftl_mutex_lock(&__ftl_atfork_mu);
  if (__ftl_atfork_n == __ftl_atfork_cap) {
    int cap = __ftl_atfork_cap ? 2 * __ftl_atfork_cap : 8;
    struct __ftl_atfork_rec* r = (struct __ftl_atfork_rec*)realloc(__ftl_atfork_recs, cap * sizeof *r);
    if (!r) {
      __ftl_mutex_unlock(&__ftl_atfork_mu);
      return 12;
    }
    __ftl_atfork_recs = r;
    __ftl_atfork_cap = cap;
  }
  __ftl_atfork_recs[__ftl_atfork_n].pre = pre;
  __ftl_atfork_recs[__ftl_atfork_n].parent = parent;
  __ftl_atfork_recs[__ftl_atfork_n].child = child;
  __ftl_atfork_n++;
  __ftl_mutex_unlock(&__ftl_atfork_mu);
  return 0;
}
void __ftl_fork_prepare(void) {
  __ftl_mutex_lock(&__ftl_atfork_mu);
  for (int i = __ftl_atfork_n; i-- > 0;)
    if (__ftl_atfork_recs[i].pre) __ftl_atfork_recs[i].pre();
  __ftl_mutex_lock(&__ftl_out_mu);
  __ftl_mutex_lock(&__ftl_tz_mu);
  __ftl_spin_lock(&__ftl_detached_lock);
  __FTL_SPARE_LOCK();
}
void __ftl_fork_after(int child) {
  __FTL_SPARE_UNLOCK();
  __ftl_spin_unlock(&__ftl_detached_lock);
  if (child) {
    extern int __ftl_live_threads;
    __ftl_live_threads = 1;
    __ftl_tz_mu = 0;
    __ftl_out_mu = 0;
    __ftl_tid = 0;
    __ftl_par_workers = -1, __ftl_par_users = 0, __ftl_par_lock = 0, __ftl_par_cur = 0;
//@cuda
    extern struct __ftl_flock { _Alignas(64) int owner; int depth, waiters; } __ftl_flocks[__FTL_STREAMS + 1];
//@else
    extern struct __ftl_flock { int owner, depth, waiters; } __ftl_flocks[__FTL_STREAMS + 1];
//@end-cuda
    memset(__ftl_flocks, 0, sizeof __ftl_flocks);
    if (__ftl_threaded)
      for (int i = 0; i < __FTL_STREAMS; i++) __ftl_files[i].wmu = 0;
    __ftl_exit_mu = 0;
  } else {
    __ftl_mutex_unlock(&__ftl_tz_mu);
    __ftl_mutex_unlock(&__ftl_out_mu);
  }
  int n = __ftl_atfork_n;
  if (child) __ftl_atfork_mu = 0;
  else __ftl_mutex_unlock(&__ftl_atfork_mu);
  for (int i = 0; i < n; i++) {
    void (*f)(void) = child ? __ftl_atfork_recs[i].child : __ftl_atfork_recs[i].parent;
    if (f) f();
  }
}
#if defined(__linux__)
struct __ftl_thread* __ftl_thread_create_stack(void* (*fn)(void*), void* arg, long stack, unsigned long* out, long top);
#endif
extern pthread_attr_t __ftl_default_attr;
int pthread_create(pthread_t* t, const pthread_attr_t* a, void* (*f)(void*), void* arg) {
  if (a && (unsigned long)a->__stack > (1UL << 62)) return 22;
  long stack = a && a->__stack ? a->__stack : __ftl_default_attr.__stack;
  struct __ftl_thread* h;
#if defined(__linux__)
  if (a && a->__r[1]) h = __ftl_thread_create_stack(f, arg, stack, t, a->__r[1]);
  else
#endif
    h = __ftl_thread_create(f, arg, stack, t);
  if (!h) return 11;
  if (a && a->__detach) __ftl_thread_detach(h);
  return 0;
}
int pthread_join(pthread_t t, void** res) {
  if (t == pthread_self()) return 35;
  void* r = __ftl_thread_join((struct __ftl_thread*)t);
  if (res) *res = r;
  return 0;
}
int pthread_detach(pthread_t t) {
  if (((struct __ftl_thread*)t)->detached) return 22;
  __ftl_thread_detach((struct __ftl_thread*)t);
  return 0;
}
pthread_t pthread_self(void) { return (pthread_t)__FTL_HANDLE(__ftl_self_thread); }
int pthread_equal(pthread_t a, pthread_t b) { return a == b; }
void __ftl_cleanup_unwind(void);
void pthread_exit(void* r) {
  __ftl_cleanup_unwind();
  __ftl_thread_exit(r);
}
#define __FTL_ATTR_BITS(T, name, shift, width, max) \
  int pthread_##T##_set##name(pthread_##T##_t* a, int v) { \
    if ((unsigned)v > max) return 22; \
    *a = (*a & ~(((1 << width) - 1) << shift)) | v << shift; \
    return 0; \
  } \
  int pthread_##T##_get##name(const pthread_##T##_t* a, int* v) { \
    *v = (*a >> shift) & ((1 << width) - 1); \
    return 0; \
  }
#define __FTL_ATTR_INIT(T) \
  int pthread_##T##_init(pthread_##T##_t* a) { \
    *a = 0; \
    return 0; \
  } \
  int pthread_##T##_destroy(pthread_##T##_t* a) { return 0; }
#define __FTL_ATTR_FIELD(name, V, field) \
  int pthread_attr_set##name(pthread_attr_t* a, V v) { \
    a->field = (long)v; \
    return 0; \
  } \
  int pthread_attr_get##name(const pthread_attr_t* a, V* v) { \
    *v = (V)a->field; \
    return 0; \
  }
int pthread_attr_init(pthread_attr_t* a) {
  a->__detach = 0;
  a->__inherit = 0;
  a->__stack = 0;
  for (int i = 1; i < 5; i++) a->__r[i] = 0;
  a->__r[0] = 4096;
  return 0;
}
int pthread_attr_destroy(pthread_attr_t* a) { return 0; }
int pthread_attr_setdetachstate(pthread_attr_t* a, int v) {
  if ((unsigned)v > 1) return 22;
  a->__detach = v;
  return 0;
}
int pthread_attr_getdetachstate(const pthread_attr_t* a, int* v) {
  *v = a->__detach;
  return 0;
}
int pthread_attr_setstacksize(pthread_attr_t* a, unsigned long n) {
#if defined(__aarch64__) && !defined(__APPLE__)
  if (n < 131072) return 22;
#else
  if (n < 16384) return 22;
#endif
  a->__stack = (long)n;
  return 0;
}
int pthread_attr_getstacksize(const pthread_attr_t* a, unsigned long* n) {
  *n = (unsigned long)(a->__stack ? a->__stack : __ftl_thread_stack);
  return 0;
}
int pthread_attr_setstack(pthread_attr_t* a, void* addr, unsigned long n) {
  int e = pthread_attr_setstacksize(a, n);
  if (!e) a->__r[1] = (long)addr + (long)n;
  return e;
}
int pthread_attr_getstack(const pthread_attr_t* a, void** addr, unsigned long* n) {
  *addr = (void*)(a->__r[1] - a->__stack);
  *n = (unsigned long)a->__stack;
  return 0;
}
__FTL_ATTR_FIELD(guardsize, unsigned long, __r[0])
__FTL_ATTR_FIELD(inheritsched, int, __inherit)
__FTL_ATTR_FIELD(schedpolicy, int, __r[2])
int pthread_attr_setscope(pthread_attr_t* a, int v) {
  if (v != 0) return v == 1 ? 95 : 22;
  a->__r[3] = v;
  return 0;
}
int pthread_attr_getscope(const pthread_attr_t* a, int* v) {
  *v = (int)a->__r[3];
  return 0;
}
struct sched_param { int sched_priority; };
int pthread_attr_setschedparam(pthread_attr_t* a, const struct sched_param* p) {
  a->__r[4] = p->sched_priority;
  return 0;
}
int pthread_attr_getschedparam(const pthread_attr_t* a, struct sched_param* p) {
  p->sched_priority = (int)a->__r[4];
  return 0;
}
int pthread_getschedparam(pthread_t t, int* policy, struct sched_param* p) {
  *policy = 0;
  p->sched_priority = 0;
  return 0;
}
int pthread_setschedparam(pthread_t t, int policy, const struct sched_param* p) {
  return policy == 0 && p->sched_priority == 0 ? 0 : 1;
}
int pthread_setschedprio(pthread_t t, int prio) { return prio == 0 ? 0 : 22; }
int __ftl_hexval(int c);
int open(const char* path, int flags, ...);
long read(int fd, void* b, unsigned long n);
int close(int fd);
#if !defined(__ftl_host_os__)
static void __ftl_main_stack(long* lo, long* hi) {
  int fd = open("/proc/self/maps", 0);
  if (fd < 0) return;
  char buf[4096];
  long n = 0, prev = 0, here = __ftl_envp ? (long)__ftl_envp : (long)&buf, got;
  for (;;) {
    got = read(fd, buf + n, sizeof buf - 1 - (unsigned long)n);
    if (got <= 0) break;
    n += got;
    buf[n] = 0;
    char* line = buf;
    for (char* nl; (nl = __builtin_strchr(line, '\n')); line = nl + 1) {
      unsigned long a = 0, b = 0;
      char* c = line;
      for (; *c != '-'; c++) a = a * 16 + (unsigned long)__ftl_hexval(*c);
      for (c++; *c != ' '; c++) b = b * 16 + (unsigned long)__ftl_hexval(*c);
      if ((long)a <= here && here < (long)b) {
        unsigned long l[2] = {8388608, 8388608};
        __builtin_syscall(__FTL_NR_getrlimit, 3, (long)l);
        long size = l[0] > (1UL << 40) ? (long)b - prev : (long)l[0];
        *hi = (long)b;
        *lo = (long)b - size < prev ? prev : (long)b - size;
        close(fd);
        return;
      }
      prev = (long)b;
    }
    n = buf + n - line;
    __builtin_memmove(buf, line, (unsigned long)n);
  }
  close(fd);
}
int pthread_getattr_np(pthread_t t, pthread_attr_t* a) {
  struct __ftl_thread* h = __FTL_HANDLE((struct __ftl_thread*)t);
  pthread_attr_init(a);
  long lo = 0, hi = 0;
  if (h == &__ftl_main_thread) {
    a->__r[0] = 0;
    __ftl_main_stack(&lo, &hi);
  }
#if defined(__linux__)
  else if (h->stack_top) {
    a->__r[0] = 0;
    a->__r[1] = h->stack_top;
    a->__stack = h->stack_size;
    return 0;
  }
#endif
  else if (__builtin_ftl_glibc_bridge()) __builtin_ftl_glibc_bridge_stack(h, &lo, &hi);
  else lo = (long)h->map + 4096, hi = (long)h->map + h->map_size;
  a->__stack = hi > lo ? hi - lo : __ftl_thread_stack;
  a->__r[1] = lo + a->__stack;
  return 0;
}
#endif
pthread_attr_t __ftl_default_attr;
int pthread_getattr_default_np(pthread_attr_t* a) {
  *a = __ftl_default_attr;
  return 0;
}
int pthread_setattr_default_np(const pthread_attr_t* a) {
  __ftl_default_attr = *a;
  return 0;
}
int __ftl_concurrency;
int pthread_getconcurrency(void) { return __ftl_concurrency; }
int pthread_setconcurrency(int n) {
  if (n < 0) return 22;
  __ftl_concurrency = n;
  return 0;
}
int pthread_cancel(pthread_t t) {
#if defined(__linux__)
  struct __ftl_thread* h = (struct __ftl_thread*)t;
  if (!h) return 3;
  __ftl_mutex_lock(&h->cancel_lock);
  __FTL_STORE4(&h->cancel_pending, 1);
  if (h->cancel_wait && __FTL_CAS4(h->cancel_wait, 0, 3) == 0)
    __ftl_futex_wake(h->cancel_wait, 1);
  __ftl_mutex_unlock(&h->cancel_lock);
  return 0;
#else
  return 38;
#endif
}
__thread int __ftl_cancel_state;
__thread int __ftl_cancel_type;
int pthread_setcancelstate(int s, int* old) {
  if ((unsigned)s > 1) return 22;
  if (old) *old = __ftl_cancel_state;
  __ftl_cancel_state = s;
  return 0;
}
int pthread_setcanceltype(int s, int* old) {
  if ((unsigned)s > 1) return 22;
  if (old) *old = __ftl_cancel_type;
  __ftl_cancel_type = s;
  return 0;
}
void pthread_testcancel(void) {
#if defined(__linux__)
  struct __ftl_thread* h = __FTL_HANDLE(__ftl_self_thread);
  if (!__ftl_cancel_state && __FTL_LOAD4(&h->cancel_pending)) {
    __ftl_cancel_state = 1;
    pthread_exit((void*)-1L);
  }
#endif
}
typedef struct { void (*__f)(void*); void* __a; } __ftl_cleanup_t;
__thread __ftl_cleanup_t __ftl_cleanups[32];
__thread int __ftl_cleanup_n;
__ftl_cleanup_t __ftl_cleanup_push(void (*f)(void*), void* a) {
  __ftl_cleanup_t c = {f, a};
  if (__ftl_cleanup_n < 32) __ftl_cleanups[__ftl_cleanup_n] = c;
  __ftl_cleanup_n++;
  return c;
}
void __ftl_cleanup_pop(__ftl_cleanup_t* c, int run) {
  if (__ftl_cleanup_n > 0) __ftl_cleanup_n--;
  if (run) c->__f(c->__a);
}
void __ftl_cleanup_unwind(void) {
  while (__ftl_cleanup_n > 0)
    if (--__ftl_cleanup_n < 32) __ftl_cleanups[__ftl_cleanup_n].__f(__ftl_cleanups[__ftl_cleanup_n].__a);
}
int pthread_yield(void) { return sched_yield(); }
int __ftl_thread_tid(pthread_t t) {
  if (__builtin_ftl_glibc_bridge() && t != (pthread_t)&__ftl_main_thread) return __builtin_ftl_glibc_bridge_tid((struct __ftl_thread*)t);
  if (t != (pthread_t)&__ftl_main_thread) return ((struct __ftl_thread*)t)->tid;
  return __FTL_LOAD4(&__ftl_main_thread.tid) ? (int)__builtin_syscall(__FTL_NR_getpid) : 0;
}
int pthread_tryjoin_np(pthread_t t, void** res) {
  if (__FTL_LOAD4(&((struct __ftl_thread*)t)->tid)) return 16;
  return pthread_join(t, res);
}
int pthread_clockjoin_np(pthread_t t, void** res, int clk, const void* abstime) {
  const long* ts = (const long*)abstime;
  struct __ftl_thread* h = (struct __ftl_thread*)t;
  if (t == pthread_self()) return 35;
  for (int tid; (tid = __FTL_LOAD4(&h->tid));) {
    long ns = __ftl_clock_rel_ns(clk, ts[0], ts[1]);
    if (ns <= 0) return ns ? 22 : 110;
    __ftl_futex_wait_ns(&h->tid, tid, ns);
  }
  return pthread_join(t, res);
}
int pthread_timedjoin_np(pthread_t t, void** res, const void* abstime) {
  return pthread_clockjoin_np(t, res, 0, abstime);
}
int pthread_getcpuclockid(pthread_t t, int* clk) {
  *clk = (int)((~(unsigned)__ftl_thread_tid(t)) << 3) | 6;
  return 0;
}
#if !defined(__ftl_host_os__)
int __ftl_comm_path(pthread_t t, char* buf) {
  const char* p = "/proc/self/task/";
  int n = 0;
  while (*p) buf[n++] = *p++;
  char d[16];
  int k = 0;
  for (unsigned v = (unsigned)__ftl_thread_tid(t); k == 0 || v; v /= 10) d[k++] = (char)('0' + v % 10);
  while (k) buf[n++] = d[--k];
  p = "/comm";
  while (*p) buf[n++] = *p++;
  buf[n] = 0;
  return n;
}
int pthread_setname_np(pthread_t t, const char* name) {
  unsigned long n = 0;
  while (name[n]) n++;
  if (n > 15) return 34;
  char path[64];
  __ftl_comm_path(t, path);
  int fd = open(path, 1);
  if (fd < 0) return errno;
  long w = write(fd, name, n);
  close(fd);
  return w == (long)n ? 0 : w < 0 ? errno : 5;
}
int pthread_getname_np(pthread_t t, char* buf, unsigned long size) {
  if (size < 16) return 34;
  char path[64];
  __ftl_comm_path(t, path);
  int fd = open(path, 0);
  if (fd < 0) return errno;
  char tmp[32];
  long r = read(fd, tmp, sizeof tmp);
  close(fd);
  if (r <= 0) return r < 0 ? errno : 5;
  if (tmp[r - 1] == '\n') r--;
  if ((unsigned long)r >= size) return 34;
  for (long i = 0; i < r; i++) buf[i] = tmp[i];
  buf[r] = 0;
  return 0;
}
#endif
__FTL_ATTR_INIT(mutexattr)
__FTL_ATTR_BITS(mutexattr, type, 0, 2, 3)
__FTL_ATTR_BITS(mutexattr, pshared, 8, 1, 1)
__FTL_ATTR_BITS(mutexattr, robust, 9, 1, 1)
__FTL_ATTR_BITS(mutexattr, protocol, 10, 2, 2)
int pthread_mutexattr_setprioceiling(pthread_mutexattr_t* a, int c) { return 0; }
int pthread_mutexattr_getprioceiling(const pthread_mutexattr_t* a, int* c) {
  *c = 0;
  return 0;
}
int pthread_mutex_init(pthread_mutex_t* m, const pthread_mutexattr_t* a) {
  m->__lock = 0;
  m->__kind = a ? *a & 3 : 0;
  if (m->__kind == 3) m->__kind = 0;
  m->__owner = 0;
  m->__count = 0;
  return 0;
}
int pthread_mutex_lock(pthread_mutex_t* m) {
  if (m->__kind) {
    long me = (long)__ftl_gettid();
    if (m->__owner == me) {
      if (m->__kind == 2) return 35;
      m->__count++;
      return 0;
    }
    __ftl_mutex_lock(&m->__lock);
    m->__owner = me;
    m->__count = 1;
    return 0;
  }
  __ftl_mutex_lock(&m->__lock);
  return 0;
}
int pthread_mutex_trylock(pthread_mutex_t* m) {
  if (m->__kind) {
    long me = (long)__ftl_gettid();
    if (m->__owner == me) {
      if (m->__kind == 2) return 16;
      m->__count++;
      return 0;
    }
    if (!__ftl_mutex_trylock(&m->__lock)) return 16;
    m->__owner = me;
    m->__count = 1;
    return 0;
  }
  return __ftl_mutex_trylock(&m->__lock) ? 0 : 16;
}
int pthread_mutex_unlock(pthread_mutex_t* m) {
  if (m->__kind) {
    if (m->__owner != (long)__ftl_gettid()) return 1;
    if (--m->__count) return 0;
    m->__owner = 0;
  }
  __ftl_mutex_unlock(&m->__lock);
  return 0;
}
int pthread_mutex_destroy(pthread_mutex_t* m) { return m->__lock ? 16 : 0; }
int pthread_mutex_clocklock(pthread_mutex_t* m, int clk, const void* abstime) {
  const long* t = (const long*)abstime;
  if (m->__kind == 2 && m->__owner == (long)__ftl_gettid()) return 35;
  int r = pthread_mutex_trylock(m);
  if (r != 16) return r;
  for (;;) {
    if (__FTL_XCHG4(&m->__lock, 2) == 0) {
      if (m->__kind) {
        m->__owner = (long)__ftl_gettid();
        m->__count = 1;
      }
      return 0;
    }
    long ns = __ftl_clock_rel_ns(clk, t[0], t[1]);
    if (ns <= 0) return ns ? 22 : 110;
    __ftl_futex_wait_ns(&m->__lock, 2, ns);
  }
}
int pthread_mutex_timedlock(pthread_mutex_t* m, const void* abstime) {
  return pthread_mutex_clocklock(m, 0, abstime);
}
int pthread_mutex_consistent(pthread_mutex_t* m) { return 22; }
int pthread_mutex_getprioceiling(const pthread_mutex_t* m, int* c) { return 22; }
int pthread_mutex_setprioceiling(pthread_mutex_t* m, int c, int* old) { return 22; }
__FTL_ATTR_INIT(condattr)
__FTL_ATTR_BITS(condattr, clock, 0, 8, 1)
__FTL_ATTR_BITS(condattr, pshared, 8, 1, 1)
int pthread_cond_init(pthread_cond_t* c, const pthread_condattr_t* a) {
  c->__c[0] = c->__c[1] = c->__c[2] = 0;
  c->__clock = a ? (*a & 0x1ff) : 0;
  c->__r[0] = 0;
  return 0;
}
int pthread_cond_signal(pthread_cond_t* c) {
  if (c->__clock & 256) __ftl_pcond_notify((int*)c->__r, 0);
  else __ftl_cond_notify(c->__c, 0);
  return 0;
}
int pthread_cond_broadcast(pthread_cond_t* c) {
  if (c->__clock & 256) __ftl_pcond_notify((int*)c->__r, 1);
  else __ftl_cond_notify(c->__c, 1);
  return 0;
}
static long __ftl_pthread_cond_wait_ns(pthread_cond_t* c, pthread_mutex_t* m, long ns, int cancelable) {
#if defined(__linux__)
  if (cancelable) pthread_testcancel();
#endif
  long owner = m->__owner;
  int count = m->__count;
  m->__owner = 0;
  long r;
#if defined(__linux__)
  if (cancelable && !__ftl_cancel_state && !(c->__clock & 256)) {
    struct __ftl_thread* h = __FTL_HANDLE(__ftl_self_thread);
    long node[3];
    __ftl_cond_enter(c->__c, node);
    __ftl_mutex_lock(&h->cancel_lock);
    h->cancel_wait = &((__ftl_cw*)node)->state;
    if (__FTL_LOAD4(&h->cancel_pending)) __FTL_CAS4(h->cancel_wait, 0, 3);
    __ftl_mutex_unlock(&h->cancel_lock);
    __ftl_mutex_unlock(&m->__lock);
    r = __ftl_cond_sleep(c->__c, node, ns);
    __ftl_mutex_lock(&h->cancel_lock);
    h->cancel_wait = 0;
    __ftl_mutex_unlock(&h->cancel_lock);
    __ftl_mutex_lock(&m->__lock);
  } else
#endif
    r = c->__clock & 256 ? __ftl_pcond_wait_ns((int*)c->__r, &m->__lock, ns)
                          : __ftl_cond_wait_ns(c->__c, &m->__lock, ns);
  m->__owner = owner;
  m->__count = count;
  if (r == -125) pthread_testcancel();
  return r;
}
int pthread_cond_wait(pthread_cond_t* c, pthread_mutex_t* m) {
  __ftl_pthread_cond_wait_ns(c, m, -1, 1);
  return 0;
}
long __ftl_clock_rel_ns(long clk, long sec, long nsec) {
  if (clk != 0 && clk != 1) return -1;
  if ((unsigned long)nsec >= 1000000000) return -1;
  long ts[2];
  __ftl_clock_gettime(clk, ts);
  if (sec < ts[0]) return 0;
  if (sec - ts[0] > 4000000000L) return 4000000000L * 1000000000;
  long d = (sec - ts[0]) * 1000000000 + (nsec - ts[1]);
  return d > 0 ? d : 0;
}
static int __ftl_cond_clockwait(pthread_cond_t* c, pthread_mutex_t* m, int clk, const void* abstime, int cancelable) {
  const long* t = (const long*)abstime;
  long ns = __ftl_clock_rel_ns(clk, t[0], t[1]);
  if (ns < 0) return 22;
  return __ftl_pthread_cond_wait_ns(c, m, ns, cancelable) == -110 ? 110 : 0;
}
int pthread_cond_clockwait(pthread_cond_t* c, pthread_mutex_t* m, int clk, const void* abstime) {
  return __ftl_cond_clockwait(c, m, clk, abstime, 1);
}
int pthread_cond_timedwait(pthread_cond_t* c, pthread_mutex_t* m, const void* abstime) {
  return pthread_cond_clockwait(c, m, (int)c->__clock & 0xff, abstime);
}
int pthread_cond_destroy(pthread_cond_t* c) { return 0; }
int pthread_once(pthread_once_t* f, void (*fn)(void)) {
  if (__FTL_LOAD4(f) == 2) return 0;
  if (__FTL_CAS4(f, 0, 1) == 0) {
    fn();
    __FTL_XCHG4(f, 2);
    __ftl_futex_wake(f, 0x7fffffff);
    return 0;
  }
  int v;
  while ((v = __FTL_LOAD4(f)) != 2) __ftl_futex_wait(f, v);
  return 0;
}
int pthread_spin_init(pthread_spinlock_t* l, int shared) {
  *l = 0;
  return 0;
}
int pthread_spin_destroy(pthread_spinlock_t* l) { return 0; }
int pthread_spin_lock(pthread_spinlock_t* l) {
  __ftl_spin_lock(l);
  return 0;
}
int pthread_spin_trylock(pthread_spinlock_t* l) { return __ftl_spin_try_lock(l) ? 0 : 16; }
int pthread_spin_unlock(pthread_spinlock_t* l) {
  __ftl_spin_unlock(l);
  return 0;
}
int pthread_rwlock_init(pthread_rwlock_t* l, const pthread_rwlockattr_t* a) {
  pthread_mutex_init(&l->__m, 0);
  pthread_condattr_t ca = a ? *a & 256 : 0;
  pthread_cond_init(&l->__c, &ca);
  l->__readers = l->__writer = l->__wwait = 0;
  l->__prefer_writer = a && (*a & 255) == 2;
  return 0;
}
int pthread_rwlock_destroy(pthread_rwlock_t* l) { return 0; }
#define __FTL_RD_BLOCKED(l) ((l)->__writer || ((l)->__wwait && (l)->__prefer_writer))
__attribute__((noinline, cold)) static int __ftl_rw_self(pthread_rwlock_t* l) { return l->__writer == __ftl_gettid(); }
#define __FTL_RW_SELF_TIMED(l, clk, t) (__ftl_rw_self(l) ? (t) && __ftl_clock_rel_ns(clk, (t)[0], (t)[1]) < 0 ? 22 : 35 : 0)
__FTL_ATTR_INIT(rwlockattr)
__FTL_ATTR_BITS(rwlockattr, pshared, 8, 1, 1)
__FTL_ATTR_BITS(rwlockattr, kind_np, 0, 8, 2)
int pthread_rwlock_rdlock(pthread_rwlock_t* l) {
  pthread_mutex_lock(&l->__m);
  while (__FTL_RD_BLOCKED(l)) {
    if (__ftl_rw_self(l)) return pthread_mutex_unlock(&l->__m), 35;
    __ftl_pthread_cond_wait_ns(&l->__c, &l->__m, -1, 0);
  }
  l->__readers++;
  pthread_mutex_unlock(&l->__m);
  return 0;
}
int pthread_rwlock_wrlock(pthread_rwlock_t* l) {
  pthread_mutex_lock(&l->__m);
  l->__wwait++;
  while (l->__writer || l->__readers) {
    if (__ftl_rw_self(l)) return l->__wwait--, pthread_mutex_unlock(&l->__m), 35;
    __ftl_pthread_cond_wait_ns(&l->__c, &l->__m, -1, 0);
  }
  l->__wwait--;
  l->__writer = __ftl_gettid();
  pthread_mutex_unlock(&l->__m);
  return 0;
}
int pthread_rwlock_clockrdlock(pthread_rwlock_t* l, int clk, const void* abstime) {
  int r = 0;
  pthread_mutex_lock(&l->__m);
  while (__FTL_RD_BLOCKED(l) && r == 0)
    if (!(r = __FTL_RW_SELF_TIMED(l, clk, (const long*)abstime))) r = __ftl_cond_clockwait(&l->__c, &l->__m, clk, abstime, 0);
  if (!__FTL_RD_BLOCKED(l)) l->__readers++, r = 0;
  pthread_mutex_unlock(&l->__m);
  return r;
}
int pthread_rwlock_clockwrlock(pthread_rwlock_t* l, int clk, const void* abstime) {
  int r = 0;
  pthread_mutex_lock(&l->__m);
  l->__wwait++;
  while ((l->__writer || l->__readers) && r == 0)
    if (!(r = __FTL_RW_SELF_TIMED(l, clk, (const long*)abstime))) r = __ftl_cond_clockwait(&l->__c, &l->__m, clk, abstime, 0);
  l->__wwait--;
  if (!l->__writer && !l->__readers) l->__writer = __ftl_gettid(), r = 0;
  pthread_mutex_unlock(&l->__m);
  if (r) pthread_cond_broadcast(&l->__c);
  return r;
}
int pthread_rwlock_timedrdlock(pthread_rwlock_t* l, const void* abstime) {
  return pthread_rwlock_clockrdlock(l, 0, abstime);
}
int pthread_rwlock_timedwrlock(pthread_rwlock_t* l, const void* abstime) {
  return pthread_rwlock_clockwrlock(l, 0, abstime);
}
int pthread_rwlock_tryrdlock(pthread_rwlock_t* l) {
  pthread_mutex_lock(&l->__m);
  int ok = !__FTL_RD_BLOCKED(l);
  if (ok) l->__readers++;
  pthread_mutex_unlock(&l->__m);
  return ok ? 0 : 16;
}
int pthread_rwlock_trywrlock(pthread_rwlock_t* l) {
  pthread_mutex_lock(&l->__m);
  int ok = !l->__writer && !l->__readers;
  if (ok) l->__writer = __ftl_gettid();
  pthread_mutex_unlock(&l->__m);
  return ok ? 0 : 16;
}
int pthread_rwlock_unlock(pthread_rwlock_t* l) {
  pthread_mutex_lock(&l->__m);
  if (l->__writer) l->__writer = 0;
  else l->__readers--;
  if (!l->__readers) pthread_cond_broadcast(&l->__c);
  pthread_mutex_unlock(&l->__m);
  return 0;
}
int pthread_barrier_init(pthread_barrier_t* b, const pthread_barrierattr_t* a, unsigned n) {
  if (!n) return 22;
  pthread_condattr_t ca = a && (*a & 1) ? 256 : 0;
  pthread_mutex_init(&b->__m, 0);
  pthread_cond_init(&b->__c, &ca);
  b->__count = b->__left = n;
  b->__phase = 0;
  b->__inside = 0;
  return 0;
}
int pthread_barrier_destroy(pthread_barrier_t* b) {
  while (__FTL_LOAD4(&b->__inside)) sched_yield();
  return 0;
}
__FTL_ATTR_INIT(barrierattr)
__FTL_ATTR_BITS(barrierattr, pshared, 0, 1, 1)
int pthread_barrier_wait(pthread_barrier_t* b) {
  __FTL_XADD4(&b->__inside, 1);
  pthread_mutex_lock(&b->__m);
  unsigned ph = b->__phase;
  if (--b->__left == 0) {
    b->__left = b->__count;
    b->__phase++;
    pthread_mutex_unlock(&b->__m);
    pthread_cond_broadcast(&b->__c);
    __FTL_XADD4(&b->__inside, -1);
    return -1;
  }
  while (ph == b->__phase) __ftl_pthread_cond_wait_ns(&b->__c, &b->__m, -1, 0);
  pthread_mutex_unlock(&b->__m);
  __FTL_XADD4(&b->__inside, -1);
  return 0;
}
typedef unsigned long thrd_t;
typedef pthread_mutex_t mtx_t;
typedef pthread_cond_t cnd_t;
#ifndef __cplusplus
typedef int once_flag;
#endif
typedef unsigned int tss_t;
typedef int (*thrd_start_t)(void*);
typedef void (*tss_dtor_t)(void*);
struct __ftl_thrd_start { int (*f)(void*); void* arg; };
void* __ftl_thrd_tramp(void* p) {
  struct __ftl_thrd_start s = *(struct __ftl_thrd_start*)p;
  free(p);
  return (void*)(long)s.f(s.arg);
}
int thrd_create(thrd_t* t, int (*f)(void*), void* arg) {
  struct __ftl_thrd_start* s = (struct __ftl_thrd_start*)malloc(sizeof *s);
  if (!s) return 3;
  s->f = f;
  s->arg = arg;
  if (!__ftl_thread_create(__ftl_thrd_tramp, s, 0, t)) {
    free(s);
    return 3;
  }
  return 0;
}
int thrd_join(thrd_t t, int* res) {
  void* r;
  if (pthread_join(t, &r)) return 2;
  if (res) *res = (int)(long)r;
  return 0;
}
int thrd_detach(thrd_t t) {
  __ftl_thread_detach((struct __ftl_thread*)t);
  return 0;
}
thrd_t thrd_current(void) { return (thrd_t)__FTL_HANDLE(__ftl_self_thread); }
int thrd_equal(thrd_t a, thrd_t b) { return a == b; }
void thrd_yield(void) { sched_yield(); }
void thrd_exit(int r) { pthread_exit((void*)(long)r); }
int mtx_init(mtx_t* m, int type) {
  int k = (type & 1) ? 1 : 0;
  return pthread_mutex_init(m, &k);
}
static int __ftl_thrd_res(int e) { return !e ? 0 : e == 110 ? 4 : e == 16 ? 1 : e == 12 ? 3 : 2; }
int mtx_lock(mtx_t* m) { return __ftl_thrd_res(pthread_mutex_lock(m)); }
int mtx_trylock(mtx_t* m) { return pthread_mutex_trylock(m) ? 1 : 0; }
int mtx_unlock(mtx_t* m) { return __ftl_thrd_res(pthread_mutex_unlock(m)); }
void mtx_destroy(mtx_t* m) {}
int cnd_init(cnd_t* c) { return pthread_cond_init(c, 0); }
int cnd_signal(cnd_t* c) { return pthread_cond_signal(c); }
int cnd_broadcast(cnd_t* c) { return pthread_cond_broadcast(c); }
int cnd_wait(cnd_t* c, mtx_t* m) { return __ftl_thrd_res(pthread_cond_wait(c, m)); }
int cnd_timedwait(cnd_t* c, mtx_t* m, const void* ts) { return __ftl_thrd_res(pthread_cond_timedwait(c, m, ts)); }
void cnd_destroy(cnd_t* c) {}
int tss_create(tss_t* k, void (*d)(void*)) { return pthread_key_create(k, d) ? 2 : 0; }
void tss_delete(tss_t k) { pthread_key_delete(k); }
int tss_set(tss_t k, void* v) { return pthread_setspecific(k, v) ? 2 : 0; }
void* tss_get(tss_t k) { return pthread_getspecific(k); }
#ifndef __cplusplus
void call_once(once_flag* f, void (*fn)(void)) { pthread_once(f, fn); }
#endif
