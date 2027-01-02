// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

__thread char* __ftl_heap;
__thread long __ftl_heap_left;
__thread char* __ftl_free_lists[106];
__thread long __ftl_mem_live;
#define __FTL_TAG(p) (~(long)(p))
//@cuda
#define __FTL_SIZE(w) ((w) & 0xfffffffffff0L)
#define __FTL_SHIFT(w) (((w) & 15) << 12)
//@else
#define __FTL_SIZE(w) ((w) & 0xffffffffffffL)
//@end-cuda
#define __FTL_HARD __builtin_ftl_hardened()
long __ftl_heap_key;
__attribute__((noinline, noreturn, cold)) void __ftl_heap_die(const char* m, long n) {
  __builtin_syscall(__FTL_NR_write, 2, (long)m, n);
  void abort(void);
  abort();
  __builtin_unreachable();
}
__attribute__((noinline, noreturn, cold)) void __ftl_hard_index_die(void) { __ftl_heap_die("FTLC: index out of range (-fhardened)\n", 38); }
long __ftl_hard_index(long i, long n) {
  if ((unsigned long)i >= (unsigned long)n) __ftl_hard_index_die();
  return i;
}
static inline char* __ftl_reveal(char* p) {
  char* n = (char*)(*(unsigned long*)p ^ ((unsigned long)p >> 12));
  if ((unsigned long)n & 15) __ftl_heap_die("malloc(): unaligned tcache chunk detected\n", 42);
  return n;
}
__attribute__((noinline)) void __ftl_heap_key_init(void) {
  long k = 0;
  __builtin_syscall(__FTL_NR_getrandom, &k, 8, 0);
  __ftl_heap_key = (k ^ (long)&k) | 1;
}
static inline void __ftl_protect(char* c, char* h) {
  *(unsigned long*)c = (unsigned long)h ^ (unsigned long)c >> 12;
  ((long*)c)[1] = __ftl_heap_key;
}
static inline void __ftl_pop(char** head, char* p) {
  *head = __ftl_reveal(p);
  ((long*)p)[1] = 0;
}
__attribute__((noinline)) void __ftl_double_free_check(char* c, char* list) {
  for (char* q = list; q; q = __ftl_reveal(q))
    if (q == c) __ftl_heap_die("free(): double free detected\n", 29);
}
void* memset(void* d, int c, unsigned long n);
char* __ftl_mmap_raw(long n) {
  long r = __builtin_syscall(__FTL_NR_mmap, 0, n, 3, 34, -1, 0);
  if (r < 0 && r > -4096) return 0;
  return (char*)r;
}
#if defined(__APPLE__) || (defined(__aarch64__) && defined(__linux__))
int __ftl_page_size(void);
#define __FTL_PAGE_MASK ((unsigned long)__ftl_page_size() - 1)
#else
#define __FTL_PAGE_MASK 4095UL
#endif
//@cuda
#if defined(__linux__)
extern char** environ;
__attribute__((noinline)) static int __ftl_starts(const char* s, const char* start) {
  while (*start && *s == *start) s++, start++;
  return !*start;
}
__attribute__((noinline)) int __ftl_huge_off(void) {
  static int off = -1;
  if (off < 0) {
    off = 0;
    for (char** e = environ; e && *e; e++)
      if (__ftl_starts(*e, "GLIBC_TUNABLES="))
        for (const char* s = *e; *s; s++) off |= __ftl_starts(s, "glibc.malloc.hugetlb=0");
  }
  return off;
}
#else
static inline int __ftl_huge_off(void) { return 0; }
#endif
void __ftl_huge(char* p, long n) {
  if (!__ftl_huge_off()) __builtin_syscall(__FTL_NR_madvise, (long)p, n, 14);
}
//@else
void __ftl_huge(char* p, long n) { __builtin_syscall(__FTL_NR_madvise, (long)p, n, 14); }
//@end-cuda
__thread char* __ftl_dirty_end;
void __ftl_zero_dirty(char* p, long n) {
  if (p < __ftl_dirty_end) memset(p, 0, (unsigned long)(__ftl_dirty_end - p < n ? __ftl_dirty_end - p : n));
}
__thread char* __ftl_gap;
__thread long __ftl_gap_left;
void __ftl_leave_chunk(void) {
  __ftl_zero_dirty(__ftl_gap, __ftl_gap_left);
  __ftl_dirty_end = 0;
}
#define __FTL_HL_MAX 64
unsigned char* __ftl_cls_map[8192];
static inline long __ftl_hl_class(const char* p) {
  unsigned char* m = __ftl_cls_map[((unsigned long)p >> 34) & 8191];
  return m ? m[((unsigned long)p >> 10) & 16777215] : 0;
}
__thread char* __ftl_run_next[__FTL_HL_MAX + 1];
__thread char* __ftl_run_end[__FTL_HL_MAX + 1];
char* __ftl_spare_runs[__FTL_HL_MAX + 1];
__thread long __ftl_chunks_taken;
long __ftl_chunks_all;
struct __ftl_spare { struct __ftl_spare* next; long left; };
struct __ftl_spare* __ftl_spare_chunks;
char* __ftl_spare_lists[106];
int __ftl_spare_lock;
void __ftl_mutex_lock_slow(int* m);
void __ftl_futex_wake(volatile void* a, int n);
#define __FTL_SPARE_LOCK() do { if (__FTL_LOCK4(&__ftl_spare_lock) != 0) __ftl_mutex_lock_slow(&__ftl_spare_lock); } while (0)
#define __FTL_SPARE_UNLOCK() do { if (__FTL_UNLOCK4(&__ftl_spare_lock) == 2) __ftl_futex_wake(&__ftl_spare_lock, 1); } while (0)
#define __FTL_PURGE_CLASS 81
void __ftl_spare_note(long c, char* p);
void __ftl_spare_put_all_at_exit(void) {
  struct __ftl_spare* s = __ftl_heap_left >= 1048576 ? (struct __ftl_spare*)__ftl_heap : 0;
  if (s) __ftl_zero_dirty(__ftl_heap, __ftl_heap_left), s->left = __ftl_heap_left;
  __ftl_dirty_end = 0;
  __ftl_heap_left = 0;
  for (int c = __FTL_PURGE_CLASS; c < 105; c++)
    if (__ftl_free_lists[c]) __ftl_spare_note(c, __ftl_free_lists[c]);
  __FTL_SPARE_LOCK();
  if (s) {
    s->next = __ftl_spare_chunks;
    __ftl_spare_chunks = s;
  }
  for (int c = 1; c < 106; c++) {
    char* p = __ftl_free_lists[c];
    if (!p) continue;
    *(char**)(p + 8) = __ftl_spare_lists[c];
    __ftl_spare_lists[c] = p;
    __ftl_free_lists[c] = 0;
  }
  for (int c = 1; c <= __FTL_HL_MAX; c++) {
    char* p = __ftl_run_next[c];
    if (!p || p + (c << 4) > __ftl_run_end[c]) continue;
    ((char**)p)[0] = __ftl_spare_runs[c];
    ((char**)p)[1] = __ftl_run_end[c];
    __ftl_spare_runs[c] = p;
    __ftl_run_next[c] = __ftl_run_end[c] = 0;
  }
  __FTL_SPARE_UNLOCK();
}
#define __FTL_SHARED_CLASS 65
extern int __ftl_threaded;
__thread long __ftl_hoard[105 - __FTL_SHARED_CLASS];
#define __FTL_PURGE_BYTES 16777216
__thread long __ftl_purgeable;
long __ftl_spare_dirty;
long __ftl_purge_list(char* p, int drop) {
  long bytes = 0;
  while (p && *(long*)(p - 8) != 1) {
    long sz = __FTL_SIZE(*(long*)(p - 16));
    bytes += sz;
    char* next = __FTL_HARD ? __ftl_reveal(p) : *(char**)p;
    if (drop) {
#if !defined(__wasm__)
      unsigned long a = ((unsigned long)p + 32 + __FTL_PAGE_MASK) & ~__FTL_PAGE_MASK, e = ((unsigned long)p + sz) & ~__FTL_PAGE_MASK;
      if (e > a) __builtin_syscall(__FTL_NR_madvise, (long)a, (long)(e - a), 4);
#endif
      *(long*)(p - 8) = 1;
    }
    p = next;
  }
  return bytes;
}
__thread int __ftl_purge_shift;
__thread long __ftl_given;
__thread long __ftl_refaulted;
__thread int __ftl_cycling;
static void __ftl_check_cycling(long at) {
  if (__ftl_given >= at / 2) {
    __ftl_cycling = __ftl_refaulted >= __ftl_given / 2;
    __ftl_given = __ftl_refaulted = 0;
  }
}
void __ftl_spare_note(long c, char* p) {
  if (c < __FTL_PURGE_CLASS) return;
  long b = __ftl_purge_list(p, 0);
  __ftl_purgeable -= b;
  __ftl_check_cycling((long)__FTL_PURGE_BYTES << __ftl_purge_shift);
  if (b && __FTL_XADD8(&__ftl_spare_dirty, b) + b > __FTL_PURGE_BYTES && !__ftl_cycling) {
    __ftl_purge_list(p, 1);
    __FTL_XADD8(&__ftl_spare_dirty, -b);
    b = 0;
  }
  *(long*)(p + 16) = b;
}
__attribute__((noinline)) void __ftl_spare_give_list(long c) {
  char* p = __ftl_free_lists[c];
  __ftl_free_lists[c] = 0;
  __ftl_hoard[c - __FTL_SHARED_CLASS] = 0;
  __ftl_spare_note(c, p);
  __FTL_SPARE_LOCK();
  *(char**)(p + 8) = __ftl_spare_lists[c];
  __ftl_spare_lists[c] = p;
  __FTL_SPARE_UNLOCK();
}
char* __ftl_spare_take_list(long c) {
  __FTL_SPARE_LOCK();
  char* p = __ftl_spare_lists[c];
  if (p) __ftl_spare_lists[c] = *(char**)(p + 8);
  __FTL_SPARE_UNLOCK();
  if (p && c >= __FTL_PURGE_CLASS) {
    long b = *(long*)(p + 16);
    __ftl_purgeable += b;
    __FTL_XADD8(&__ftl_spare_dirty, -b);
  }
  return p;
}
char* __ftl_spare_take_chunk(long* size) {
  __FTL_SPARE_LOCK();
  struct __ftl_spare* s = __ftl_spare_chunks;
  if (s) __ftl_spare_chunks = s->next;
  __FTL_SPARE_UNLOCK();
  if (!s) return 0;
  *size = s->left;
  s->next = 0;
  s->left = 0;
  return (char*)s;
}
struct __ftl_owner {
  char* remote;
  struct __ftl_owner* next;
  int dead;
};
struct __ftl_owner** __ftl_owner_map[8192];
__thread struct __ftl_owner* __ftl_me;
struct __ftl_owner* __ftl_dead_owners;
struct __ftl_owner* __ftl_owner_block;
long __ftl_owner_block_left;
int __ftl_orphans;
struct __ftl_owner* __ftl_me_get(void) {
  if (__ftl_me) return __ftl_me;
  __FTL_SPARE_LOCK();
  struct __ftl_owner* o = __ftl_dead_owners;
  if (o) {
    __ftl_dead_owners = o->next;
    o->next = 0;
    __FTL_XCHG4(&o->dead, 0);
  } else {
    if (!__ftl_owner_block_left) {
      __ftl_owner_block = (struct __ftl_owner*)__ftl_mmap_raw(65536);
      __ftl_owner_block_left = __ftl_owner_block ? 65536 / (long)sizeof(struct __ftl_owner) : 0;
    }
    if (__ftl_owner_block_left) o = __ftl_owner_block++, __ftl_owner_block_left--;
  }
  __FTL_SPARE_UNLOCK();
  __ftl_me = o;
  return o;
}
void __ftl_own(char* p, long n) {
  struct __ftl_owner* o = __ftl_me_get();
  for (unsigned long a = (unsigned long)p & ~4194303UL; a < (unsigned long)p + (unsigned long)n; a += 4194304) {
    struct __ftl_owner*** top = &__ftl_owner_map[(a >> 34) & 8191];
    if (!*top) {
      char* m = __ftl_mmap_raw(4096 * (long)sizeof(void*));
      if (!m) return;
      if (__FTL_CASP(top, 0, (long)m) != 0) __builtin_syscall(__FTL_NR_munmap, (long)m, 4096 * (long)sizeof(void*));
    }
    (*top)[(a >> 22) & 4095] = o;
  }
}
static inline struct __ftl_owner* __ftl_owner_of(char* p) {
  struct __ftl_owner** m = __ftl_owner_map[((unsigned long)p >> 34) & 8191];
  return m ? m[((unsigned long)p >> 22) & 4095] : 0;
}
__thread long __ftl_orphan_freed[__FTL_HL_MAX + 1];
__attribute__((noinline)) void __ftl_free_orphan(char* c) {
  long hc = __ftl_hl_class(c);
  char* h = __ftl_free_lists[hc];
  if (h == c) __ftl_heap_die("free(): double free detected\n", 29);
  if (__FTL_HARD) __ftl_protect(c, h);
  else *(char**)c = h;
  __ftl_free_lists[hc] = c;
  if ((__ftl_orphan_freed[hc] += hc << 4) > 524288) {
    __ftl_orphan_freed[hc] = 0;
    __FTL_SPARE_LOCK();
    *(char**)(c + 8) = __ftl_spare_lists[hc];
    __ftl_spare_lists[hc] = c;
    __FTL_SPARE_UNLOCK();
    __ftl_free_lists[hc] = 0;
  }
}
__attribute__((noinline)) void __ftl_free_remote(struct __ftl_owner* o, char* c) {
  if (__FTL_LOAD4(&o->dead)) {
    __ftl_free_orphan(c);
    return;
  }
  long head = __FTL_LOADP(&o->remote);
  for (;;) {
    *(char**)c = (char*)head;
    long seen = __FTL_CASP(&o->remote, head, (long)c);
    if (seen == head) break;
    head = seen;
  }
  if (__FTL_LOAD4(&o->dead)) __FTL_XCHG4(&__ftl_orphans, 1);
}
void __ftl_take_remote(struct __ftl_owner* o) {
  char* p = (char*)__FTL_XCHGP(&o->remote, 0);
  while (p) {
    char* next = *(char**)p;
    long cls = __ftl_hl_class(p);
    if (__FTL_HARD) __ftl_protect(p, __ftl_free_lists[cls]);
    else *(char**)p = __ftl_free_lists[cls];
    __ftl_free_lists[cls] = p;
    p = next;
  }
}
__attribute__((noinline)) char* __ftl_remote_block(long c) {
  struct __ftl_owner* me = __ftl_me;
  if (me && __FTL_LOADP(&me->remote)) __ftl_take_remote(me);
  if (!__ftl_free_lists[c] && __FTL_LOAD4(&__ftl_orphans)) {
    __FTL_XCHG4(&__ftl_orphans, 0);
    __FTL_SPARE_LOCK();
    for (struct __ftl_owner* o = __ftl_dead_owners; o; o = o->next)
      if (__FTL_LOADP(&o->remote)) __ftl_take_remote(o);
    __FTL_SPARE_UNLOCK();
  }
  return __ftl_free_lists[c];
}
void __ftl_owner_exit(void) {
  struct __ftl_owner* o = __ftl_me;
  if (!o) return;
  __ftl_take_remote(o);
  __FTL_SPARE_LOCK();
  __FTL_XCHG4(&o->dead, 1);
  o->next = __ftl_dead_owners;
  __ftl_dead_owners = o;
  __FTL_SPARE_UNLOCK();
  if (__FTL_LOADP(&o->remote)) __FTL_XCHG4(&__ftl_orphans, 1);
  __ftl_me = 0;
}
char* __ftl_mmap_aligned(long len, long al, long flags) {
#if defined(__ftl_windows__)
  for (int tries = 0; tries < 8; tries++) {
    long p = __builtin_syscall(__FTL_NR_mmap, 0, len + al, 0, 34, -1, 0);
    if (p < 0 && p > -4096) return 0;
    __builtin_syscall(__FTL_NR_munmap, p, len + al);
    p = __builtin_syscall(__FTL_NR_mmap, (p + al - 1) & ~(al - 1), len, 3, flags | 0x100000, -1, 0);
    if (p >= 0 || p <= -4096) return (char*)p;
  }
#endif
  long r = __builtin_syscall(__FTL_NR_mmap, 0, len + al, 3, flags, -1, 0);
  if (r < 0 && r > -4096) return 0;
  char* a = (char*)((r + al - 1) & ~(al - 1));
  if (a > (char*)r) __builtin_syscall(__FTL_NR_munmap, r, (long)a - r);
  __builtin_syscall(__FTL_NR_munmap, (long)(a + len), r + len + al - (long)(a + len));
  return a;
}
char* __ftl_new_chunk(long* size) {
  if (__ftl_spare_chunks) {
    char* s = __ftl_spare_take_chunk(size);
    if (s) {
      if (__builtin_ftl_threads_used()) __ftl_own(s, *size);
      return s;
    }
  }
  char* a = 0;
  if (__ftl_chunks_taken++ >= 2 || __ftl_chunks_all >= 16) {
    *size = 33554432;
    a = __ftl_mmap_aligned(33554432, 4194304, 34);
    if (a) __ftl_huge(a, 33554432);
  }
  if (!a) {
    *size = 4194304;
    a = __ftl_mmap_aligned(4194304, 4194304, 34);
  }
  if (__builtin_ftl_threads_used() && a) __ftl_own(a, *size);
  return a;
}
char* __ftl_chunk(long n) {
  if (n > 262144) {
    long pm = (long)__FTL_PAGE_MASK;
    return __ftl_mmap_raw((n + pm) & ~pm);
  }
  if (n > __ftl_heap_left) {
    long size;
    char* c = __ftl_new_chunk(&size);
    if (!c) return 0;
    __ftl_leave_chunk();
    __ftl_heap = c;
    __ftl_heap_left = size;
  }
  char* p = __ftl_heap;
  __ftl_zero_dirty(p, n);
  __ftl_heap += n;
  __ftl_heap_left -= n;
  return p;
}
__thread unsigned char __ftl_run_shift[__FTL_HL_MAX + 1];
__attribute__((noinline)) char* __ftl_run_carve(long c, long sz) {
  if (__ftl_spare_runs[c]) {
    __FTL_SPARE_LOCK();
    char* q = __ftl_spare_runs[c];
    if (q) __ftl_spare_runs[c] = *(char**)q;
    __FTL_SPARE_UNLOCK();
    if (q) {
      __ftl_run_end[c] = ((char**)q)[1];
      ((char**)q)[0] = 0;
      ((char**)q)[1] = 0;
      __ftl_run_next[c] = q + sz;
      __ftl_mem_live += sz;
      return q;
    }
  }
  long k = __ftl_run_shift[c], len = 1024L << k;
  char* p = (char*)(((unsigned long)__ftl_heap + 1023) & ~1023UL);
  if (!__ftl_heap || p + len > __ftl_heap + __ftl_heap_left) {
    long size;
    char* ch = __ftl_new_chunk(&size);
    if (!ch) return 0;
    if (__ftl_heap_left > __ftl_gap_left) {
      __ftl_gap = __ftl_heap;
      __ftl_gap_left = __ftl_heap_left;
    }
    __ftl_leave_chunk();
    __ftl_heap = ch;
    __ftl_heap_left = size;
    p = (char*)(((unsigned long)ch + 1023) & ~1023UL);
    if (p + len > ch + size) return 0;
  }
  long skip = p - __ftl_heap;
  if (skip > __ftl_gap_left) {
    __ftl_gap = __ftl_heap;
    __ftl_gap_left = skip;
  }
  __ftl_zero_dirty(p, len);
  __ftl_heap = p + len;
  __ftl_heap_left -= skip + len;
  for (char* u = p; u < p + len;) {
    unsigned char** top = &__ftl_cls_map[((unsigned long)u >> 34) & 8191];
    if (!*top) {
      char* m = __ftl_mmap_raw(16777216);
      if (!m) return 0;
      if (__FTL_CASP(top, 0, (long)m) != 0) __builtin_syscall(__FTL_NR_munmap, (long)m, 16777216);
    }
    unsigned long first = ((unsigned long)u >> 10) & 16777215, n = (unsigned long)(p + len - u) >> 10;
    if (n > 16777216 - first) n = 16777216 - first;
    memset(*top + first, (int)c, n);
    u += n << 10;
  }
  if (k < 4) __ftl_run_shift[c] = (unsigned char)(k + 1);
  __ftl_run_next[c] = p + sz;
  __ftl_run_end[c] = p + len;
  __ftl_mem_live += sz;
  return p;
}
int __builtin_clzll(unsigned long x);
__thread int __ftl_last_block_zeroed;
long __ftl_class_of(unsigned long n) {
  int b = 63 - __builtin_clzll(n - 1);
  long sub = (long)((n - 1) >> (b - 2)) & 3;
  return 64 + (b - 10) * 4 + sub + 1;
}
long __ftl_class_size(long c) {
  if (c <= 64) return c << 4;
  long k = c - 65;
  return (4 + (k & 3) + 1) << (10 + k / 4 - 2);
}
//@cuda
__thread char* __ftl_big_cache[64];
__thread int __ftl_big_count;
__thread long __ftl_big_kept;
__thread int __ftl_big_doubled;
__thread long __ftl_big_dropped;
__thread long __ftl_big_blocks;
long __ftl_big_size(char* b) { return __FTL_SIZE(*(long*)(b - 16)); }
char* __ftl_big_remove(int k) {
  char* b = __ftl_big_cache[k];
  __ftl_big_kept -= __ftl_big_size(b);
  __ftl_big_count--;
  for (; k < __ftl_big_count; k++) __ftl_big_cache[k] = __ftl_big_cache[k + 1];
  return b;
}
void __ftl_big_unmap(char* b) {
  long shift = __FTL_SHIFT(*(long*)(b - 16));
  __builtin_syscall(__FTL_NR_munmap, (long)(b - 16) - shift, __ftl_big_size(b) + 16 + shift);
}
//@else
__thread char* __ftl_big_cache[2];
//@end-cuda
#define __FTL_BIG_KEEP (8388608L - 16)
//@cuda
//@else
long __ftl_big_size(char* b) { return b ? __FTL_SIZE(*(long*)(b - 16)) : 0; }
//@end-cuda
#define __FTL_BIG_SHARED 4
char* __ftl_big_shared[__FTL_BIG_SHARED];
unsigned __ftl_big_turn;
//@cuda
//@else
void __ftl_big_unmap(char* b) { __builtin_syscall(__FTL_NR_munmap, (long)(b - 16), __ftl_big_size(b) + 16); }
//@end-cuda
__attribute__((noinline)) char* __ftl_big_take(long n) {
  for (int k = 0; k < __FTL_BIG_SHARED; k++) {
    if (!__FTL_LOADP(&__ftl_big_shared[k])) continue;
    char* b = (char*)__FTL_XCHGP(&__ftl_big_shared[k], 0);
    if (!b) continue;
    long sz = __ftl_big_size(b);
    if (sz >= n && sz / 2 <= n) return b;
    if (__FTL_CASP(&__ftl_big_shared[k], 0, (long)b) != 0) __ftl_big_unmap(b);
  }
  return 0;
}
__attribute__((noinline)) void __ftl_big_give(char* b) {
  for (int k = 0; k < __FTL_BIG_SHARED; k++)
    if (!__FTL_LOADP(&__ftl_big_shared[k]) && __FTL_CASP(&__ftl_big_shared[k], 0, (long)b) == 0) return;
  b = (char*)__FTL_XCHGP(&__ftl_big_shared[(unsigned)__FTL_XADD4(&__ftl_big_turn, 1) % __FTL_BIG_SHARED], (long)b);
  if (b) __ftl_big_unmap(b);
}
//@cuda
void __ftl_big_drop(char* b) {
  long sz = __ftl_big_size(b);
  __ftl_big_dropped += sz;
  if (__builtin_ftl_threads_used() && __ftl_threaded && sz <= 67108864
      && (sz <= __FTL_BIG_KEEP || !__builtin_syscall(__FTL_NR_madvise, (long)(b + __FTL_BIG_KEEP), sz - __FTL_BIG_KEEP, 4)))
    __ftl_big_give(b);
  else __ftl_big_unmap(b);
}
//@end-cuda
__attribute__((noinline)) void* __ftl_malloc_slow(unsigned long n) {
  if (__FTL_HARD && !__ftl_heap_key) __ftl_heap_key_init();
  if (n > 1048576) {
    if (n > 0x7fffffffffffL) { errno = 12; return 0; }
//@cuda
    int best = -1;
    for (int k = __ftl_big_count - 1; k >= 0; k--) {
      long sz = __ftl_big_size(__ftl_big_cache[k]);
      if (sz >= (long)n && (best < 0 || sz < __ftl_big_size(__ftl_big_cache[best]))) best = k;
    }
//@else
    long s0 = __ftl_big_size(__ftl_big_cache[0]), s1 = __ftl_big_size(__ftl_big_cache[1]);
    int k = s0 >= s1 ? 0 : 1;
    if ((k ? s1 : s0) < (long)n) k = -1;
//@end-cuda
    char* b = 0;
//@cuda
    if (best >= 0) b = __ftl_big_remove(best);
    else if (__builtin_ftl_threads_used() && __ftl_threaded) b = __ftl_big_take((long)n);
//@else
    if (k >= 0) {
      b = __ftl_big_cache[k];
      __ftl_big_cache[k] = 0;
    } else if (__builtin_ftl_threads_used() && __ftl_threaded) {
      b = __ftl_big_take((long)n);
    }
//@end-cuda
    if (b) {
      __ftl_mem_live += __ftl_big_size(b);
      *(long*)(b - 8) = __FTL_TAG(b);
      __ftl_last_block_zeroed = 0;
      return b;
    }
//@cuda
    if (__ftl_big_dropped >= (long)n && __ftl_big_doubled < 2) __ftl_big_doubled++, __ftl_big_dropped = 0;
    long pages = n >= 2097152 ? __ftl_big_blocks++ & 15 : 0, shift = __FTL_SHIFT(pages);
//@end-cuda
    long pm = (long)__FTL_PAGE_MASK;
//@cuda
    long len = ((long)n + shift + 16 + pm) & ~pm;
//@else
    long len = ((long)n + 16 + pm) & ~pm;
//@end-cuda
    long up = (len + 2097151) & ~2097151L;
    if (up - len <= len / 16) len = up;
    else if (len >= 2097152) len = (len + 65535) & ~65535L;
    char* h = len >= 2097152 ? __ftl_mmap_aligned(len, 2097152, 34) : __ftl_mmap_raw(len);
    if (!h) { errno = 12; return 0; }
    if (len >= 2097152) __ftl_huge(h, len);
//@cuda
    h += shift;
    *(long*)h = (len - shift - 16) | pages | (255L << 48);
//@else
    *(long*)h = (len - 16) | (255L << 48);
//@end-cuda
    *(long*)(h + 8) = __FTL_TAG(h + 16);
//@cuda
    __ftl_mem_live += len - shift - 16;
//@else
    __ftl_mem_live += len - 16;
//@end-cuda
    __ftl_last_block_zeroed = 1;
    return h + 16;
  }
  long c, sz;
  if (n <= 1024) {
    c = (long)((n + 15) >> 4);
    if (c == 0) c = 1;
    sz = c << 4;
    char* r = __ftl_run_next[c];
    if (!__ftl_free_lists[c] && r && r + sz <= __ftl_run_end[c]) {
      __ftl_last_block_zeroed = 1;
      __ftl_run_next[c] = r + sz;
      __ftl_mem_live += sz;
      return r;
    }
  } else {
    c = __ftl_class_of(n);
    sz = __ftl_class_size(c);
  }
  char* p = __ftl_free_lists[c];
  if (__builtin_ftl_threads_used() && !p && __ftl_threaded) p = __ftl_remote_block(c);
  if (!p && __ftl_spare_lists[c]) p = __ftl_spare_take_list(c);
  __ftl_last_block_zeroed = p == 0;
  if (p) {
    if (__FTL_HARD) __ftl_pop(&__ftl_free_lists[c], p);
    else __ftl_free_lists[c] = *(char**)p;
    if (__builtin_ftl_threads_used() && __ftl_threaded && c >= __FTL_SHARED_CLASS && __ftl_hoard[c - __FTL_SHARED_CLASS] > 0) __ftl_hoard[c - __FTL_SHARED_CLASS] -= sz;
    if (c >= __FTL_PURGE_CLASS) {
      __ftl_given += sz;
      if (*(long*)(p - 8) != 1) __ftl_purgeable -= sz;
      else __ftl_refaulted += sz;
    }
  } else if (c <= __FTL_HL_MAX) {
    p = __ftl_run_carve(c, sz);
    if (!p) { errno = 12; return 0; }
    return p;
  } else {
    char* h;
    if (sz + 16 <= __ftl_gap_left) {
      h = __ftl_gap;
      __ftl_gap += sz + 16;
      __ftl_gap_left -= sz + 16;
      if (h < __ftl_dirty_end) __ftl_last_block_zeroed = 0;
    } else if (sz + 16 <= __ftl_heap_left) {
      h = __ftl_heap;
      __ftl_heap += sz + 16;
      __ftl_heap_left -= sz + 16;
      if (h < __ftl_dirty_end) __ftl_last_block_zeroed = 0;
    } else {
      h = __ftl_chunk(sz + 16);
      if (!h) { errno = 12; return 0; }
    }
    __ftl_mem_live += sz;
    *(long*)h = sz | (c << 48);
    p = h + 16;
  }
  if (c > __FTL_HL_MAX) *(long*)(p - 8) = __FTL_TAG(p);
  return p;
}
void* malloc(unsigned long n) {
  if (n <= 1024) {
    long c = (long)((n + 15) >> 4);
    char* p = __ftl_free_lists[c];
    if (p) {
      if (__FTL_HARD) __ftl_pop(&__ftl_free_lists[c], p);
      else __ftl_free_lists[c] = *(char**)p;
      return p;
    }
  }
  return __ftl_malloc_slow(n);
}
__thread char* __ftl_grown;
__attribute__((noinline)) int __ftl_grow_in_place(char* p, long w, unsigned long n) {
  long cls = w >> 48, have = __FTL_SIZE(w);
  if ((long)n <= have) return cls < 105 || cls == 255;
  if (cls >= 105 || p + have != __ftl_heap || n > 1048576) return 0;
  long c = __ftl_class_of(n), sz = __ftl_class_size(c);
  char* l = __ftl_free_lists[c];
  if (sz - have > __ftl_heap_left || (l && (__FTL_HARD || *(char**)l))) return 0;
  __ftl_heap += sz - have;
  __ftl_heap_left -= sz - have;
  __ftl_mem_live += sz - have;
  __ftl_grown = p;
  *(long*)(p - 16) = sz | (c << 48);
  return 1;
}
__thread char* __ftl_purge_next;
__attribute__((noinline)) void __ftl_purge_lists(void) {
  __ftl_purgeable = 0;
  for (long k = __FTL_PURGE_CLASS; k < 105; k++)
    for (char* p = __ftl_free_lists[k]; p && *(long*)(p - 8) != 1; p = *(char**)p) {
      long sz = __FTL_SIZE(*(long*)(p - 16));
      unsigned long a = ((unsigned long)p + 16 + __FTL_PAGE_MASK) & ~__FTL_PAGE_MASK, e = ((unsigned long)p + sz) & ~__FTL_PAGE_MASK;
      if (e > a) __builtin_syscall(__FTL_NR_madvise, (long)a, (long)(e - a), 4);
      *(long*)(p - 8) = 1;
      if (__FTL_HARD) {
        __ftl_purge_next = __ftl_reveal(p);
        p = (char*)&__ftl_purge_next;
      }
    }
}
void __ftl_purge_note(long sz) {
  long at = (long)__FTL_PURGE_BYTES << __ftl_purge_shift;
  if ((__ftl_purgeable += sz) <= at) return;
  __ftl_check_cycling(at);
  if (__ftl_cycling && __ftl_purge_shift < 2) {
    __ftl_purge_shift++;
    return;
  }
  if (!__ftl_cycling && __ftl_purge_shift > 0) __ftl_purge_shift--;
  __ftl_purge_lists();
}
void __ftl_free_slow(char* c, long w) {
  long cls = w >> 48;
  long sz = __FTL_SIZE(w);
  if (cls == 255) {
    __ftl_mem_live -= sz;
//@cuda
    long most = (long)__FTL_PURGE_BYTES << __ftl_big_doubled;
    if (sz > most) return __ftl_big_drop(c);
    while (__ftl_big_kept + sz > most) __ftl_big_drop(__ftl_big_remove(0));
    __ftl_big_cache[__ftl_big_count++] = c;
    __ftl_big_kept += sz;
//@else
    if (sz <= 67108864) {
      int k = __ftl_big_size(__ftl_big_cache[0]) <= __ftl_big_size(__ftl_big_cache[1]) ? 0 : 1;
      char* e = __ftl_big_cache[k];
      int own = __ftl_big_size(e) < sz, share = __builtin_ftl_threads_used() && __ftl_threaded;
      if ((own || share) &&
          (sz <= __FTL_BIG_KEEP || !__builtin_syscall(__FTL_NR_madvise, (long)(c + __FTL_BIG_KEEP), sz - __FTL_BIG_KEEP, 4))) {
        if (own) {
          __ftl_big_cache[k] = c;
          if (!e) return;
          c = e;
          sz = __ftl_big_size(e);
        }
        if (share) {
          __ftl_big_give(c);
          return;
        }
      }
    }
    __builtin_syscall(__FTL_NR_munmap, (long)(c - 16), sz + 16);
//@end-cuda
  } else if (cls == 254) {
    void free(void* p);
    free(c - sz);
  }
}
__attribute__((noinline)) void __ftl_free_dead(char* c) {
  long cls = *(long*)(c - 16) >> 48;
  if (cls < 105 && ((long*)c)[1] == __ftl_heap_key) __ftl_double_free_check(c, __ftl_free_lists[cls]);
//@cuda
  for (int k = 0; cls == 255 && k < __ftl_big_count; k++)
    if (c == __ftl_big_cache[k]) __ftl_double_free_check(c, c);
//@else
  if (cls == 255 && (c == __ftl_big_cache[0] || c == __ftl_big_cache[1])) __ftl_double_free_check(c, c);
//@end-cuda
  if (__builtin_ftl_threads_used() && cls == 255)
    for (int k = 0; k < __FTL_BIG_SHARED; k++)
      if (c == (char*)__FTL_LOADP(&__ftl_big_shared[k])) __ftl_double_free_check(c, c);
}
__attribute__((noinline)) void __ftl_free_hdr(char* c) {
  if (__FTL_HARD && *(long*)(c - 8) != (__FTL_TAG(c))) __ftl_free_dead(c);
  if (*(long*)(c - 8) != (__FTL_TAG(c))) return;
  *(long*)(c - 8) = 0;
  long w = *(long*)(c - 16);
  long cls = w >> 48;
  if (cls < 105) {
    if (c == __ftl_grown && c + __FTL_SIZE(w) == __ftl_heap && !__FTL_HARD) {
      if (__ftl_dirty_end < __ftl_heap) __ftl_dirty_end = __ftl_heap;
      __ftl_heap_left += __ftl_heap - c + 16;
      __ftl_heap = c - 16;
      return;
    }
    if (__FTL_HARD) __ftl_protect(c, __ftl_free_lists[cls]);
    else *(char**)c = __ftl_free_lists[cls];
    __ftl_free_lists[cls] = c;
    if (__builtin_ftl_threads_used() && __ftl_threaded) {
      long h = __ftl_hoard[cls - __FTL_SHARED_CLASS] += __FTL_SIZE(w);
      if (h > 524288 && h >= 2 * __FTL_SIZE(w)) __ftl_spare_give_list(cls);
    }
    if (cls >= __FTL_PURGE_CLASS) __ftl_purge_note(__FTL_SIZE(w));
    return;
  }
  __ftl_free_slow(c, w);
}
void free(void* p) {
  if (!p) return;
  char* c = (char*)p;
  long hc = __ftl_hl_class(c);
  if (!hc) {
    __ftl_free_hdr(c);
    return;
  }
  if (__FTL_HARD && ((long*)c)[1] == __ftl_heap_key) __ftl_double_free_check(c, __ftl_free_lists[hc]);
  if (__builtin_ftl_threads_used() && __ftl_threaded) {
    struct __ftl_owner* o = __ftl_owner_of(c);
    if (o && o != __ftl_me) {
      __ftl_free_remote(o, c);
      return;
    }
  }
  char* h = __ftl_free_lists[hc];
  if (h == c) __ftl_heap_die("free(): double free detected\n", 29);
  if (__FTL_HARD) __ftl_protect(c, h);
  else *(char**)c = h;
  __ftl_free_lists[hc] = c;
}
char* __ftl_alloc(long n) {
  if ((unsigned long)n <= 1024) {
    long c = (n + 15) >> 4;
    char* p = __ftl_free_lists[c];
    if (p) {
      if (__FTL_HARD) __ftl_free_lists[c] = __ftl_reveal(p);
      else __ftl_free_lists[c] = *(char**)p;
      long* q = (long*)p;
      if (c <= 4) {
        q[0] = 0; q[1] = 0;
        q[c * 2 - 2] = 0; q[c * 2 - 1] = 0;
        if (c > 2) { q[2] = 0; q[3] = 0; q[4] = 0; q[5] = 0; }
      } else {
        memset(p, 0, (unsigned long)(c << 4));
      }
      return p;
    }
  }
  char* p = (char*)__ftl_malloc_slow((unsigned long)n);
  if (!p) __ftl_out_of_memory();
//@cuda
  if (!__ftl_last_block_zeroed) memset(p, 0, (unsigned long)n);
//@else
  if (!__ftl_last_block_zeroed) memset(p, 0, (unsigned long)(n < __FTL_BIG_KEEP ? n : __FTL_BIG_KEEP));
//@end-cuda
  return p;
}
char* __ftl_alloc_raw(long n) {
  char* p = (char*)malloc((unsigned long)n + !n);
  if (!p) __ftl_out_of_memory();
  return p;
}
void* __ftl_operator_new(unsigned long n) { return __ftl_alloc_raw((long)n); }
void __ftl_operator_delete(void* p) { free(p); }
__thread long __ftl_node_freed[__FTL_HL_MAX + 1];
char* __ftl_node_take(long n) {
  if ((unsigned long)n <= 1024) {
    long c = n > 0 ? (n + 15) >> 4 : 1;
    char* p = __ftl_free_lists[c];
    if (p) {
      if (__FTL_HARD) __ftl_pop(&__ftl_free_lists[c], p);
      else __ftl_free_lists[c] = *(char**)p;
      return p;
    }
    p = __ftl_run_next[c];
    if (p && p + (c << 4) <= __ftl_run_end[c]) {
      __ftl_run_next[c] = p + (c << 4);
      __ftl_mem_live += c << 4;
      return p;
    }
  }
  return __ftl_alloc(n);
}
__attribute__((noinline)) char* __ftl_node_alloc(long n) {
  if ((unsigned long)(n - 1) < 1024) {
    long c = (n + 15) >> 4;
    char* p = __ftl_run_next[c];
    if (!__ftl_free_lists[c] && p && p + (c << 4) <= __ftl_run_end[c]) {
      __ftl_run_next[c] = p + (c << 4);
      __ftl_mem_live += c << 4;
      return p;
    }
  }
  return __ftl_alloc(n);
}
void __ftl_node_free(char* p, long n) {
  if (!p) return;
  if ((unsigned long)(n - 1) >= 1024) {
    free(p);
    return;
  }
  long c = (n + 15) >> 4;
  if (__FTL_HARD) __ftl_protect(p, __ftl_free_lists[c]);
  else *(char**)p = __ftl_free_lists[c];
  __ftl_free_lists[c] = p;
  if (__builtin_ftl_threads_used() && __ftl_threaded && (__ftl_node_freed[c] += c << 4) > 524288) {
    __ftl_node_freed[c] = 0;
    __FTL_SPARE_LOCK();
    *(char**)(p + 8) = __ftl_spare_lists[c];
    __ftl_spare_lists[c] = p;
    __FTL_SPARE_UNLOCK();
    __ftl_free_lists[c] = 0;
  }
}
unsigned long malloc_usable_size(void* p) {
  if (!p) return 0;
  long hc = __ftl_hl_class((char*)p);
  if (hc) return (unsigned long)(hc << 4);
  long w = *(long*)((char*)p - 16), sz = __FTL_SIZE(w);
  if ((w >> 48) == 254) return (unsigned long)(__FTL_SIZE(*(long*)((char*)p - sz - 16)) - sz);
  return (unsigned long)sz;
}
#if defined(__linux__)
int mallopt(int option, int value) { return 1; }
int malloc_trim(unsigned long pad) { return 0; }
#endif
void* calloc(unsigned long n, unsigned long m) {
  unsigned long t = n * m;
  if ((m && t / m != n) || t > 0x7fffffffffffUL) { errno = 12; return 0; }
  if (t <= 1024 && __ftl_free_lists[(t + 15) >> 4]) return __ftl_alloc((long)t);
  char* p = (char*)__ftl_malloc_slow(t);
  if (!p) { errno = 12; return 0; }
//@cuda
  if (!__ftl_last_block_zeroed) memset(p, 0, t);
//@else
  if (!__ftl_last_block_zeroed) memset(p, 0, t < __FTL_BIG_KEEP ? t : __FTL_BIG_KEEP);
//@end-cuda
  return p;
}
_Alignas(16) char __ftl_exc_spare[4][512];
int __ftl_exc_turn;
char* __ftl_alloc_exc(long n) {
  if ((unsigned long)n <= 1024 && __ftl_free_lists[(n + 15) >> 4]) return __ftl_alloc(n);
  char* p = (char*)__ftl_malloc_slow((unsigned long)n);
  if (p) return __ftl_last_block_zeroed ? p : (char*)memset(p, 0, (unsigned long)n);
  if (n > 496) __ftl_out_of_memory();
  p = __ftl_exc_spare[__FTL_XADD4(&__ftl_exc_turn, 1) & 3] + 16;
  return (char*)memset(p, 0, 496);
}
char* __ftl_um_alloc(long n) {
  char* u = n < 0 ? 0 : (char*)malloc((unsigned long)(n ? n : 1));
  if (!u) __ftl_out_of_memory();
  return (char*)memset(u, 0, (unsigned long)n);
}
void __ftl_um_node_free(char* p, long n) { (void)n, free(p); }
void* __ftl_um_calloc(unsigned long n, unsigned long m) {
  unsigned long t = n * m;
  if ((m && t / m != n) || t > 0x7fffffffffffUL) { errno = 12; return 0; }
  void* p = malloc(t ? t : 1);
  return p ? memset(p, 0, t) : 0;
}
char* __ftl_um_alloc_exc(long n) {
  char* u = (char*)malloc((unsigned long)n);
  if (u) return (char*)memset(u, 0, (unsigned long)n);
  if (n > 496) __ftl_out_of_memory();
  u = __ftl_exc_spare[__FTL_XADD4(&__ftl_exc_turn, 1) & 3] + 16;
  return (char*)memset(u, 0, 496);
}
void* memcpy(void* d, const void* s, unsigned long n);
void* realloc(void* p, unsigned long n) {
  if (!p) return malloc(n);
  if (!n) {
    free(p);
    return 0;
  }
  if (n > 0x7fffffffffffUL) { errno = 12; return 0; }
  char* c = (char*)p;
  long hc = __ftl_hl_class(c);
  if (hc) {
    long old = hc << 4;
    if ((long)n <= old && (old <= 128 || (long)n > old / 2)) return p;
    void* q = malloc(n);
    if (!q) return (long)n <= old ? p : 0;
    memcpy(q, p, (unsigned long)(old < (long)n ? old : (long)n));
    free(p);
    return q;
  }
  if (*(long*)(c - 8) != (__FTL_TAG(c))) return 0;
  long w = *(long*)(c - 16);
  long old = __FTL_SIZE(w);
  if ((w >> 48) == 254) old = __FTL_SIZE(*(long*)(c - old - 16)) - old;
  long cls = w >> 48;
  if ((long)n <= old && (cls == 254 || (long)n >= old / (cls >= __FTL_PURGE_CLASS && cls != 255 ? 4 : 2))) return p;
  if ((long)n > old && cls < 105 && __ftl_grow_in_place(c, w, n)) return p;
  if (cls == 255 && n > 1048576) {
    if ((long)n <= old && ((long)n >= old / 2 || old - (long)n <= 8388608)) return p;
//@cuda
    long pages = w & 15, shift = __FTL_SHIFT(w), base = (long)(c - 16) - shift, had = old + 16 + shift;
//@end-cuda
    long pm = (long)__FTL_PAGE_MASK;
//@cuda
    long len = ((long)n + shift + 16 + pm) & ~pm, exact = len;
//@else
    long len = ((long)n + 16 + pm) & ~pm, exact = len;
//@end-cuda
#if !defined(__wasm__)
    if ((long)n > old) len += len / 8 & ~pm;
#endif
//@cuda
    long r = __builtin_syscall(__FTL_NR_mremap, base, had, len, 1);
    if (r == -14) __ftl_huge((char*)base, had);
//@else
    long r = __builtin_syscall(__FTL_NR_mremap, (long)(c - 16), old + 16, len, 1);
    if (r == -14) __ftl_huge(c - 16, old + 16);
//@end-cuda
    if (r < 0 && r > -4096)
//@cuda
      r = __builtin_syscall(__FTL_NR_mremap, base, had, len = exact, 1);
//@else
      r = __builtin_syscall(__FTL_NR_mremap, (long)(c - 16), old + 16, len = exact, 1);
//@end-cuda
    if (r < 0 && r > -4096) goto copy;
    char* h = (char*)r;
//@cuda
    if (len >= 2097152 && had < 2097152) __ftl_huge(h, len);
    h += shift;
    *(long*)h = (len - shift - 16) | pages | (255L << 48);
//@else
    if (len >= 2097152 && old + 16 < 2097152) __ftl_huge(h, len);
    *(long*)h = (len - 16) | (255L << 48);
//@end-cuda
    *(long*)(h + 8) = __FTL_TAG(h + 16);
//@cuda
    __ftl_mem_live += len - shift - 16 - old;
//@else
    __ftl_mem_live += len - 16 - old;
//@end-cuda
    return h + 16;
  }
copy:;
  void* q = malloc(n);
  if (!q) return (long)n <= old ? p : 0;
  memcpy(q, p, (unsigned long)(old < (long)n ? old : (long)n));
  free(p);
  return q;
}
__attribute__((noinline)) static void* __ftl_bt_page(unsigned long sv) {
  unsigned long* g = (unsigned long*)__ftl_node_take(512);
  for (int i = 0; i < 31; i++) g[i] = sv;
  g[31] = g[61] = g[62] = g[63] = 0;
  return g;
}
long __ftl_bt_index(void* g, void* c) {
  void** p = (void**)g + 32;
  long j = 0;
  while (p[j] != c) j++;
  return j;
}
static int __ftl_bt_big(void** g) {
  void** up = (void**)g[63];
  return up && (up = (void**)up[63]) && up[63];
}
static void __ftl_bt_prefetch(void** g, int dir) {
  void** nx = (void**)g[dir];
  if (nx && __ftl_bt_big(g)) {
    __builtin_prefetch(nx[dir]);
    for (long j = 0, m = ((unsigned char*)nx)[248]; j < m; j++) __builtin_prefetch(nx[32 + j]);
  }
}
__attribute__((noinline)) void* __ftl_bt_inc(void* x, unsigned long* w) {
  void** g = (void**)((void**)x)[0];
  unsigned long a = *w & ((1ul << 59) - 1), i = (*w >> 59) - 1, n = ((unsigned char*)g)[248];
  if (i >= n || g[32 + i] != x) i = (unsigned long)__ftl_bt_index(g, x);
  if (++i < n) {
    *w = a | (i + 1) << 59;
    return g[32 + i];
  }
  g = (void**)g[62];
  if (!g) {
    *w = a;
    return 0;
  }
  *w = a | 1ul << 59;
  __ftl_bt_prefetch(g, 62);
  return g[32];
}
__attribute__((noinline)) void* __ftl_bt_dec(void* x, unsigned long* w) {
  void** g = (void**)((void**)x)[0];
  unsigned long i = (*w >> 59) - 1;
  if (i >= ((unsigned char*)g)[248] || g[32 + i] != x) i = (unsigned long)__ftl_bt_index(g, x);
  if (!i) {
    g = (void**)g[61];
    if (!g) return 0;
    i = ((unsigned char*)g)[248];
    __ftl_bt_prefetch(g, 61);
  }
  *w = (*w & ((1ul << 59) - 1)) | i << 59;
  return g[32 + i - 1];
}
__attribute__((noinline)) static void __ftl_bt_put(void* h, void* g, long i, unsigned long key, void* x, int leaf,
                                                  int append, unsigned long sv) {
  long bo = leaf ? 0 : 63, cap = leaf ? 29 : 31;
  long n = ((unsigned char*)g)[248];
  void *l = g, *r = 0;
  if (n == cap) {
    long cut = append ? cap : (cap + 1) / 2;
    r = __ftl_bt_page(sv);
    if (leaf)
      for (long y = cut; y < cap; y++) __builtin_prefetch(((void**)g)[32 + y], 1);
    for (long y = cut; y < cap; y++) {
      void* c = ((void**)g)[32 + y];
      ((unsigned long*)r)[y - cut] = ((unsigned long*)g)[y];
      ((void**)r)[32 + y - cut] = c;
      ((void**)c)[bo] = r;
      ((unsigned long*)g)[y] = sv;
    }
    ((unsigned char*)g)[248] = (unsigned char)cut;
    ((unsigned char*)r)[248] = (unsigned char)(cap - cut);
    if (leaf) {
      void* nx = ((void**)g)[62];
      ((void**)r)[61] = g;
      ((void**)r)[62] = nx;
      ((void**)(nx ? (char*)nx + 488 : (char*)h + 16))[0] = r;
      ((void**)g)[62] = r;
    }
    if (i > cut || append) {
      g = r;
      i -= cut;
    }
    n = ((unsigned char*)g)[248];
  }
  unsigned long* k = (unsigned long*)g;
  void** p = (void**)g + 32;
  for (long y = n; y > i; y--) {
    k[y] = k[y - 1];
    p[y] = p[y - 1];
  }
  k[i] = key;
  p[i] = x;
  ((unsigned char*)g)[248] = (unsigned char)(n + 1);
  ((void**)x)[bo] = g;
  if (!r) return;
  void* P = ((void**)l)[63];
  if (!P) {
    P = __ftl_bt_page(sv);
    ((unsigned long*)P)[0] = ((unsigned long*)l)[0];
    ((void**)P)[32] = l;
    ((unsigned char*)P)[248] = 1;
    ((void**)l)[63] = P;
    ((void**)h)[0] = P;
    ((int*)h)[8]++;
  }
  long j = __ftl_bt_index(P, l) + 1;
  __ftl_bt_put(h, P, j, ((unsigned long*)r)[0], r, 0, append && j == ((unsigned char*)P)[248], sv);
}
__attribute__((noinline)) void __ftl_bt_link(void* h, void* g, long i, void* nd, unsigned long key,
                                              unsigned long sv) {
  if (!g) {
    g = __ftl_bt_page(sv);
    ((void**)h)[0] = ((void**)h)[1] = ((void**)h)[2] = g;
    ((int*)h)[8] = 1;
  }
  ((long*)h)[3]++;
  long n = ((unsigned char*)g)[248];
  if (n == 29) {
    __ftl_bt_put(h, g, i, key, nd, 1, i == 29 && !((void**)g)[62], sv);
    return;
  }
  unsigned long* k = (unsigned long*)g;
  void** p = (void**)g + 32;
  for (long y = n; y > i; y--) {
    k[y] = k[y - 1];
    p[y] = p[y - 1];
  }
  k[i] = key;
  p[i] = nd;
  ((unsigned char*)g)[248] = (unsigned char)(n + 1);
  ((void**)nd)[0] = g;
}
unsigned long* __ftl_bt_lowsep(void* g) {
  void* P;
  while ((P = ((void**)g)[63]) && ((void**)P)[32] == g) g = P;
  return P ? (unsigned long*)P + __ftl_bt_index(P, g) : 0;
}
void* __ftl_bt_unlink(void* h, void* nd) {
  ((long*)h)[3]--;
  void *g = ((void**)nd)[0], *x = nd, *nx;
  unsigned long sv = ((unsigned long*)g)[30];
  for (;;) {
    long n = ((unsigned char*)g)[248], i = __ftl_bt_index(g, x);
    unsigned long* k = (unsigned long*)g;
    void** p = (void**)g + 32;
    for (long y = i; y < n - 1; y++) {
      k[y] = k[y + 1];
      p[y] = p[y + 1];
    }
    k[n - 1] = sv;
    ((unsigned char*)g)[248] = (unsigned char)(n - 1);
    if (x == nd) {
      void *pv = p[29], *nl = p[30];
      nx = i < n - 1 ? p[i] : nl ? ((void**)nl)[32] : 0;
      if (n == 1) {
        ((void**)(pv ? (char*)pv + 496 : (char*)h + 8))[0] = nl;
        ((void**)(nl ? (char*)nl + 488 : (char*)h + 16))[0] = pv;
      }
    }
    if (n > 1) break;
    void* P = ((void**)g)[63];
    __ftl_node_free((char*)g, 512);
    if (!P) {
      ((void**)h)[0] = 0;
      ((int*)h)[8] = 0;
      return nx;
    }
    x = g;
    g = P;
  }
  while (((int*)h)[8] > 1 && ((unsigned char*)((void**)h)[0])[248] == 1) {
    void* c = ((void**)((void**)h)[0])[32];
    __ftl_node_free((char*)((void**)h)[0], 512);
    ((void**)h)[0] = c;
    ((void**)c)[63] = 0;
    ((int*)h)[8]--;
  }
  return nx;
}
static void __ftl_bt_free_pages(void* g, int height) {
  if (height > 1)
    for (long i = 0; i < ((unsigned char*)g)[248]; i++) __ftl_bt_free_pages(((void**)g)[32 + i], height - 1);
  __ftl_node_free((char*)g, 512);
}
void __ftl_bt_free(void* h) {
  if (((void**)h)[0]) __ftl_bt_free_pages(((void**)h)[0], ((int*)h)[8]);
  ((void**)h)[0] = 0;
  ((int*)h)[8] = 0;
}
__attribute__((noinline)) long __ftl_mismatch32(const char* x, const char* y, long n);
__attribute__((noinline)) int __ftl_memeq32(const char* x, const char* y, long n) { return __ftl_mismatch32(x, y, n) == n; }
const unsigned* __ftl_find_u32(const unsigned* p, const unsigned* e, unsigned v);
#if defined(__aarch64__)
const unsigned long* __ftl_find_u64(const unsigned long* p, const unsigned long* e, unsigned long v);
#endif
