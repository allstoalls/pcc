// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

typedef struct { const char* dli_fname; void* dli_fbase; const char* dli_sname; void* dli_saddr; } Dl_info;
static void __ftl_dl_say(const char* s) {
  long n = 0;
  while (s[n]) n++;
  __builtin_syscall(__FTL_NR_write, 2, (long)s, n);
}
__attribute__((noinline, cold)) void __ftl_foreign_bad_call(long fn) {
  if ((unsigned long)fn < 0x10000) return;
  __ftl_dl_say("ftlc: a call to a loaded library's function whose type FTLC cannot pass to other compilers' code\n");
  abort();
}
void __ftl_callback_prepare(long fn) {
  if (__ftl_threaded || (unsigned long)fn < 16) return;
#if defined(__linux__)
  __FTL_OSB(1), __ftl_sin_share();
#endif
  __ftl_threaded = 1;
}
long __ftl_callback_other(long fn) {
  if ((unsigned long)fn < 16 || (unsigned long)fn >= 0x10000) return fn;
  __ftl_dl_say("ftlc: a library was given a function that it cannot call, because of the function's type\n");
  abort();
}
void __ftl_visitor_gone(void) {
  __ftl_tls_fini();
  __ftl_tls_dtors();
  if (__ftl_exit_notes_run) __ftl_exit_notes_run();
  __ftl_free_later(0);
  if (__ftl_alloca_base) __builtin_syscall(__FTL_NR_munmap, (long)__ftl_alloca_base, __ftl_alloca_cap);
  __ftl_owner_exit();
  __ftl_spare_put_all_at_exit();
//@cuda
  for (int k = 0; k < __ftl_big_count; k++) __ftl_big_unmap(__ftl_big_cache[k]);
//@else
  for (int k = 0; k < 2; k++)
    if (__ftl_big_cache[k]) __builtin_syscall(__FTL_NR_munmap, (long)(__ftl_big_cache[k] - 16), __ftl_big_size(__ftl_big_cache[k]) + 16);
//@end-cuda
}
void __ftl_glibc_bridge_enter(void);
#if defined(__APPLE__) || defined(__ftl_windows__)
static __thread struct __ftl_thread __ftl_visitor;
static __thread int __ftl_visitor_known;
static unsigned long __ftl_visitor_key;
static int __ftl_visitor_key_lock;
static int __ftl_visitor_key_made;
#if defined(__APPLE__)
long __ftl_clone(long stack, char*, int* ptid, int*, char*, struct __ftl_thread* t);
void* __darwin_pthread_getspecific(unsigned long); int __darwin_munmap(void*, unsigned long); int __darwin_pthread_main_np(void);
static long __ftl_visitor_block(long align) { return (__ftl_tls_info[1] + 128 + 3 * align + 16383) & ~16383L; }
static void __ftl_visitor_attach(void) {
  if (__darwin_pthread_getspecific(__ftl_tls_key)) return;
  if (__FTL_LOAD4(&__ftl_visitor_key_made) > 0) {
    void* tcb = __darwin_pthread_getspecific(__ftl_visitor_key);
    if (tcb) return (void)__darwin_pthread_setspecific(__ftl_tls_key, tcb);
  }
  long align = __ftl_tls_info[3], tls = __ftl_tls_info[1], init = __ftl_tls_info[4];
  char* map = (char*)__darwin_mmap(0, (unsigned long)__ftl_visitor_block(align), 3, 0x1002, -1, 0);
  if (map == (char*)-1L) __darwin__exit(134);
  if (map == (char*)-1L) __ftl_clone(0, 0, 0, 0, 0, 0);
  char* tcb = (char*)(((long)map + tls + 2 * align) & -align);
  *(char**)tcb = tcb;
  ((char**)tcb)[1] = map;
  if (init) __builtin_memcpy(tcb - init, (char*)__ftl_tls_info[0] + tls - init, (unsigned long)init);
  __darwin_pthread_setspecific(__ftl_tls_key, tcb);
}
static int __ftl_visitor_key_new(void* gone) { return __darwin_pthread_key_create(&__ftl_visitor_key, gone); }
static void __ftl_visitor_key_set(void* v) { (void)v, __darwin_pthread_setspecific(__ftl_visitor_key, __darwin_pthread_getspecific(__ftl_tls_key)); }
static void __ftl_visitor_back(void* tcb) { __darwin_pthread_setspecific(__ftl_tls_key, tcb); }
static void __ftl_visitor_free(void) {
  char* tcb = (char*)__darwin_pthread_getspecific(__ftl_tls_key);
  __darwin_pthread_setspecific(__ftl_tls_key, 0);
  __darwin_munmap(((char**)tcb)[1], (unsigned long)__ftl_visitor_block(__ftl_tls_info[3]));
}
#else
unsigned __k32_FlsAlloc(void*); int __k32_FlsSetValue(unsigned, void*); void* __k32_TlsGetValue(unsigned); int __k32_VirtualFree(void*, unsigned long, unsigned);
int __k32_TlsSetValue(unsigned, void*); unsigned long __k32_VirtualQuery(const void*, void*, unsigned long);
static void __ftl_visitor_attach(void) {}
static void __ftl_visitor_back(void* v) { (void)v; }
static int __ftl_visitor_key_new(void* gone) { return (__ftl_visitor_key = __k32_FlsAlloc(gone)) == 0xffffffffUL; }
static void __ftl_visitor_key_set(void* v) { __k32_FlsSetValue((unsigned)__ftl_visitor_key, v); }
static void __ftl_visitor_free(void) {
  char* tcb = (char*)__builtin_ftl_asm(19);
  void* m[6];
  if (!__k32_VirtualQuery(tcb, m, sizeof m)) return;
  __k32_TlsSetValue(47, 0);
  __k32_VirtualFree(m[1], 0, 0x8000);
}
#endif
static void __ftl_visitor_end(void* v) {
  if (!v) return;
  __ftl_visitor_back(v);
  __ftl_visitor_gone();
  __ftl_visitor_free();
}
__attribute__((noinline)) void __ftl_callback_enter(void) {
  __ftl_visitor_attach();
  if (__ftl_visitor_known) return;
  __ftl_visitor_known = 1;
  long tid = __builtin_syscall(__FTL_NR_gettid);
#if defined(__APPLE__)
  if (__ftl_self_thread || __darwin_pthread_main_np()) return;
#else
  if (__ftl_self_thread || tid == __builtin_syscall(__FTL_NR_getpid)) return;
#endif
  __ftl_visitor.tid = __ftl_tid = (int)tid;
  __ftl_self_thread = &__ftl_visitor;
  __ftl_spin_lock(&__ftl_visitor_key_lock);
  if (!__ftl_visitor_key_made) __FTL_STORE4(&__ftl_visitor_key_made, __ftl_visitor_key_new((void*)__builtin_ftl_callback(__ftl_visitor_end)) ? -1 : 1);
  __ftl_spin_unlock(&__ftl_visitor_key_lock);
  if (__ftl_visitor_key_made > 0) __ftl_visitor_key_set(&__ftl_visitor);
  __ftl_tls_init();
}
#else
void __ftl_callback_enter(void) {
  if (__builtin_ftl_glibc_bridge()) __ftl_glibc_bridge_enter();
}
#endif
#if defined(__APPLE__)
void* __darwin_dlopen(const char*, int); void* __darwin_dlsym(void*, const char*); int __darwin_dlclose(void*);
char* __darwin_dlerror(void); int __darwin_dladdr(const void*, void*);
void* dlopen(const char* file, int mode) {
  __ftl_dl_opened = 1;
  return __darwin_dlopen(file, (mode & 3) | (mode & 0x100 ? 8 : 4) | (mode & 4 ? 0x10 : 0) | (mode & 0x1000 ? 0x80 : 0));
}
void* dlsym(void* handle, const char* name) { return __darwin_dlsym(handle ? handle : (void*)-2L, name); }
int dlclose(void* handle) { return __darwin_dlclose(handle); }
char* dlerror(void) { return __darwin_dlerror(); }
int dladdr(const void* addr, Dl_info* info) { return __darwin_dladdr(addr, info); }
#elif defined(__ftl_windows__)
void* __k32_LoadLibraryExW(const __ftl_u16*, void*, unsigned); void* __k32_GetProcAddress(void*, const char*);
int __k32_FreeLibrary(void*); int __k32_GetModuleHandleExW(unsigned, const __ftl_u16*, void**);
unsigned __k32_FormatMessageW(unsigned, const void*, unsigned, unsigned, __ftl_u16*, unsigned, void*);
int __k32_K32EnumProcessModules(void*, void**, unsigned, unsigned*); int __k32_SetThreadErrorMode(unsigned, unsigned*);
static long __ftl_win_path(long d, long path, __ftl_u16* w);
static int __ftl_win_wide(const char* s, __ftl_u16* w, int n);
static int __ftl_win_utf8(const __ftl_u16* w, int wn, char* s, int n);
static __thread char __ftl_dl_text[1024];
static __thread int __ftl_dl_failed;
__attribute__((cold)) static int __ftl_dl_put(int at, int end, const char* s) {
  for (const unsigned char* u = (const unsigned char*)s; *u;) {
    int n = *u < 0xc0 ? 1 : *u < 0xe0 ? 2 : *u < 0xf0 ? 3 : 4;
    for (int i = 1; i < n; i++)
      if (!u[i]) n = i;
    if (at + n > end) break;
    while (n--) __ftl_dl_text[at++] = (char)*u++;
  }
  return __ftl_dl_text[at] = 0, at;
}
__attribute__((cold)) static int __ftl_dl_put_wide(int at, int end, const __ftl_u16* w, unsigned n) {
  for (unsigned i = 0; i < n; i++) {
    unsigned c = w[i];
    if (c >= 0xd800 && c < 0xdc00 && i + 1 < n && w[i + 1] >= 0xdc00 && w[i + 1] < 0xe000) c = 0x10000 + ((c - 0xd800) << 10) + (w[++i] - 0xdc00);
    else if (c >= 0xd800 && c < 0xe000) c = 0xfffd;
    int k = c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
    if (at + k > end) break;
    if (k == 1) __ftl_dl_text[at++] = (char)c;
    else {
      __ftl_dl_text[at++] = (char)((k == 2 ? 0xc0 : k == 3 ? 0xe0 : 0xf0) | (c >> (6 * (k - 1))));
      for (int j = k - 2; j >= 0; j--) __ftl_dl_text[at++] = (char)(0x80 | ((c >> (6 * j)) & 0x3f));
    }
  }
  return __ftl_dl_text[at] = 0, at;
}
__attribute__((noinline, cold)) static void* __ftl_dl_fail_as(const char* what, const char* text) {
  int end = (int)sizeof __ftl_dl_text - 1, at = __ftl_dl_put(0, 300, what ? what : "");
  if (text) __ftl_dl_put(__ftl_dl_put(at, end, ": "), end, text);
  else {
    unsigned e = __k32_GetLastError();
    __ftl_u16 w[1024];
    unsigned n = __k32_FormatMessageW(0x12ff, 0, e, 0, w, 1024, 0);
    while (n && w[n - 1] <= ' ') n--;
    char num[32];
    snprintf(num, sizeof num, ": error %u%s", e, n ? ": " : "");
    __ftl_dl_put_wide(__ftl_dl_put(at, end, num), end, w, n);
  }
  __ftl_dl_failed = 1;
  return 0;
}
static void* __ftl_dl_fail(const char* what) { return __ftl_dl_fail_as(what, 0); }
void* dlopen(const char* file, int mode) {
  void* h = 0;
  if (!file) return __k32_GetModuleHandleExW(0, 0, &h) ? h : __ftl_dl_fail("dlopen");
  __ftl_u16 w[2100];
  int path = strchr(file, '/') || strchr(file, '\\');
  if (path) {
    __ftl_u16 full[2100];
    long r = __ftl_win_path(-100, (long)file, full);
    if (r) return __ftl_dl_fail_as(file, r == -36 ? "the path is too long" : "the path is not valid");
    unsigned k = __k32_GetFullPathNameW(full, 2100 - 4, w + 4, 0);
    if (!k) return __ftl_dl_fail(file);
    if (k >= 2100 - 4) return __ftl_dl_fail_as(file, "the path is too long");
    int verbatim = w[4] == '\\' && w[5] == '\\' && (w[6] == '?' || w[6] == '.') && w[7] == '\\';
    if (k < 260 || verbatim)
      for (unsigned i = 0; i <= k; i++) w[i] = w[i + 4];
    else if (w[4] == '\\' && w[5] == '\\') {
      if (k + 7 >= 2100) return __ftl_dl_fail_as(file, "the path is too long");
      for (unsigned i = k + 4; i >= 6; i--) w[i + 2] = w[i];
      const char* unc = "\\\\?\\UNC\\";
      for (int i = 0; i < 8; i++) w[i] = (__ftl_u16)unc[i];
    } else w[0] = w[1] = w[3] = '\\', w[2] = '?';
  } else if (__ftl_win_wide(file, w, 2100) <= 0) return __ftl_dl_fail(file);
  if (mode & 4) return __k32_GetModuleHandleExW(0, w, &h) ? h : __ftl_dl_fail(file);
  unsigned was;
  __k32_SetThreadErrorMode(1, &was);
  h = __k32_LoadLibraryExW(w, 0, path ? 8 : 0x1000);
  if (!h) __ftl_dl_fail(file);
  __k32_SetThreadErrorMode(was, 0);
  return h;
}
void* dlsym(void* handle, const char* name) {
  void* f = 0;
  if (handle && handle != (void*)-1L) f = __k32_GetProcAddress(handle, name);
  else {
    void* all[512];
    unsigned n = 0;
    if (!__k32_K32EnumProcessModules((void*)-1L, all, sizeof all, &n)) return __ftl_dl_fail(name);
    for (unsigned k = 0; !f && k < n / 8 && k < 512; k++) f = __k32_GetProcAddress(all[k], name);
  }
  return f ? f : __ftl_dl_fail(name);
}
int dlclose(void* handle) { return __k32_FreeLibrary(handle) ? 0 : (__ftl_dl_fail("dlclose"), -1); }
char* dlerror(void) {
  int failed = __ftl_dl_failed;
  __ftl_dl_failed = 0;
  return failed ? __ftl_dl_text : 0;
}
int dladdr(const void* addr, Dl_info* info) {
  static __thread char file[1024];
  __ftl_u16 w[1024];
  void* h;
  if (!__k32_GetModuleHandleExW(6, (const __ftl_u16*)addr, &h) || !__k32_GetModuleFileNameW(h, w, 1024)) return 0;
  if (__ftl_win_utf8(w, -1, file, sizeof file) <= 0) return 0;
  return *info = (Dl_info){file, h, 0, 0}, 1;
}
#else
static int __ftl_dl_failed;
//@cuda
void* (*__ftl_dl_own)(const char* file, const char* name) = 0;
static int __ftl_dl_is_own(void* handle) { return __ftl_dl_own && handle && handle == __ftl_dl_own("libcuda.so.1", 0); }
//@end-cuda
void* __ftl_glibc_bridge_open(const char* file, int mode); void* __ftl_glibc_bridge_sym(void* handle, const char* name);
int __ftl_glibc_bridge_close(void* handle); char* __ftl_glibc_bridge_error(void);
int __ftl_glibc_bridge_addr(const void* addr, void* info);
void* dlopen(const char* file, int mode) {
//@cuda
  void* r = __ftl_dl_own ? __ftl_dl_own(file, 0) : 0;
  if (!r && __builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_open(file, mode);
  return __ftl_dl_failed = !r, r;
//@else
  if (__builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_open(file, mode);
  return __ftl_dl_failed = 1, (void*)0;
//@end-cuda
}
void* dlsym(void* handle, const char* name) {
//@cuda
  void* r = __ftl_dl_own && handle ? __ftl_dl_own(0, name) : 0;
  if (!r && __builtin_ftl_glibc_bridge() && !__ftl_dl_is_own(handle)) return __ftl_glibc_bridge_sym(handle, name);
  return __ftl_dl_failed = !r, r;
//@else
  if (__builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_sym(handle, name);
  return __ftl_dl_failed = 1, (void*)0;
//@end-cuda
}
int dlclose(void* handle) {
//@cuda
  if (__ftl_dl_is_own(handle)) return 0;
//@end-cuda
  if (__builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_close(handle);
//@cuda
  return __ftl_dl_own ? 0 : (__ftl_dl_failed = 1, -1);
//@else
  return __ftl_dl_failed = 1, -1;
//@end-cuda
}
char* dlerror(void) {
//@cuda
//@else
  if (__builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_error();
//@end-cuda
  int failed = __ftl_dl_failed;
  __ftl_dl_failed = 0;
//@cuda
  if (__builtin_ftl_glibc_bridge()) return failed ? "undefined symbol in libcuda.so.1" : __ftl_glibc_bridge_error();
//@end-cuda
#if defined(__linux__)
  return failed ? "FTLC loads shared libraries only in a program built with -fdlopen" : 0;
#else
  return failed ? "FTLC does not support dynamic loading" : 0;
#endif
}
int dladdr(const void* addr, Dl_info* info) {
  if (__builtin_ftl_glibc_bridge()) return __ftl_glibc_bridge_addr(addr, info);
  return 0;
}
#endif
