// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

[[ftl::hooks(rt_alloc = __ftl_alloc, rt_exc_alloc = __ftl_alloc_exc, rt_alloca = __ftl_alloca,
             rt_alloca_mark = __ftl_alloca_mark,
             rt_alloca_release = __ftl_alloca_release, rt_assert_fail = __ftl_assert_fail, rt_ubsan = __ftl_ubsan,
             rt_atomic_cas16 = __ftl_atomic_cas16, rt_atomic_load16 = __ftl_atomic_load16,
             rt_atomic_lock = __ftl_atomic_lock, rt_atomic_rmw16 = __ftl_atomic_rmw16,
             rt_atomic_unlock = __ftl_atomic_unlock, rt_bitg = __ftl_bitg,
             rt_cap_level = __ftl_cap_level, rt_cap_unwind = __ftl_cap_unwind, rt_cmp_bytes = __ftl_cmp_bytes,
             rt_exit = __ftl_exit, rt_fmt_capture_begin = __ftl_fmt_capture_begin, rt_fmt_end = __ftl_fmt_end,
             rt_fmt_str = __ftl_fmt_str, rt_fpclassifyf = __ftl_fpclassifyf, rt_guard_acquire = __ftl_guard_acquire,
             rt_isinf_sign = __ftl_isinf_sign, rt_isnormalf = __ftl_isnormalf, rt_issubnormalf = __ftl_issubnormalf,
             rt_mb_cur_max = __ftl_mb_cur_max, rt_ovf = __ftl_ovf, rt_printf = __ftl_printf,
             rt_put_char = __ftl_put_char, rt_put_fmt_cstr = __ftl_put_fmt_cstr, rt_put_i64 = __ftl_put_i64,
             rt_put_str = __ftl_put_str, rt_put_u64 = __ftl_put_u64, rt_reverse = __ftl_reverse,
             rt_run_atexit_after = __ftl_run_atexit_after, rt_scan_begin = __ftl_scan_begin,
             rt_scan_end = __ftl_scan_end, rt_scan_lit = __ftl_scan_lit, rt_scan_ws = __ftl_scan_ws,
             rt_scanf = __ftl_scanf, rt_sincos2 = __ftl_sincos2, rt_sincosf2 = __ftl_sincosf2,
             rt_statics_register = __ftl_statics_register,
             rt_stdc = __ftl_stdc, rt_str_append_raw = __ftl_str_append_raw, rt_str_capacity = __ftl_str_capacity,
             rt_str_cmp = __ftl_str_cmp, rt_str_lt = __ftl_str_lt, rt_str_cmp_cstr = __ftl_str_cmp_cstr,
             rt_str_cmp_lit = __ftl_str_cmp_lit, rt_str_cstr = __ftl_str_cstr,
             rt_str_eq = __ftl_str_eq, rt_str_eq_raw = __ftl_str_eq_raw, rt_str_fill = __ftl_str_fill,
             rt_str_free = __ftl_str_free,
             rt_str_from_f64 = __ftl_str_from_f64, rt_str_from_i64 = __ftl_str_from_i64,
             rt_str_from_u64 = __ftl_str_from_u64, rt_str_push = __ftl_str_push, rt_str_set = __ftl_str_set,
             rt_str_copy = __ftl_str_copy, rt_str_set_char = __ftl_str_set_char,
             rt_str_set_cstr = __ftl_str_set_cstr, rt_str_append = __ftl_str_append,
             rt_str_append_cstr = __ftl_str_append_cstr, rt_str_cat = __ftl_str_cat,
             rt_str_from_ld = __ftl_str_from_ld,
             rt_str_setlen = __ftl_str_resize_zeroed,
             rt_str_substr = __ftl_str_substr, rt_tls_fini = __ftl_tls_fini,
             rt_tls_init = __ftl_tls_init, rt_vec_copy = __ftl_vec_copy, rt_vec_fill_copy = __ftl_vec_fill_copy,
             rt_vec_free = __ftl_vec_free, rt_vec_grow = __ftl_vec_push_slot,
             rt_vec_regrow = __ftl_vec_set_capacity, rt_vec_reserve = __ftl_vec_reserve,
             rt_vec_resize = __ftl_vec_resize, rt_vec_resize_uninit = __ftl_vec_resize_uninit,
             rt_vecx_finish = __ftl_vecx_finish, rt_vecx_slot = __ftl_vecx_slot, rt_x87_fabsl = __ftl_x87_fabsl,
             rt_x87_isinf_sign = __ftl_x87_isinf_sign, rt_x87_sqrtl = __ftl_x87_sqrtl)]];

#ifdef __cplusplus
[[ftl::hooks(str_layout = __ftl_string, str_data = p, str_size = n, str_cap = cap)]]
#endif
struct __ftl_string { char* p; long n; long cap; };
#ifdef __cplusplus
[[ftl::hooks(str_inline = __ftl_string_inline, str_inline_len = len)]]
struct __ftl_string_inline { char c[23]; unsigned char len; };
#endif
char* __ftl_sdata(struct __ftl_string* s) {
  char* p = s->p;
  return ((signed char*)s)[23] < 0 ? p : (char*)s;
}
long __ftl_slen(struct __ftl_string* s) {
  long n = s->n;
  long b = ((unsigned char*)s)[23];
  return b >= 128 ? n : b;
}
long __ftl_scap(struct __ftl_string* s) { return s->cap < 0 ? (s->cap & 0x7fffffffffffffffL) - 1 : 22; }
const char __ftl_sones[48] = "\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377\377";
#define __FTL_SMASK(n) ((const unsigned long*)(__ftl_sones + 23 - (n)))
void __ftl_spad(struct __ftl_string* s, long n) {
  unsigned long* w = (unsigned long*)s;
  const unsigned long* m = __FTL_SMASK(n);
  w[0] &= m[0];
  w[1] &= m[1];
  w[2] = (w[2] & m[2]) | (unsigned long)n << 56;
}
void __ftl_ssetlen(struct __ftl_string* s, long n) {
  if (((signed char*)s)[23] < 0) {
    s->n = n;
    s->p[n] = 0;
  } else {
    unsigned long* w = (unsigned long*)s;
    const unsigned long* m = __FTL_SMASK(n);
    w[0] &= m[0];
    w[1] &= m[1];
    w[2] = (w[2] & m[2]) | (unsigned long)n << 56;
  }
}
void __ftl_sinit(struct __ftl_string* s) {
  s->p = 0;
#if __SIZEOF_POINTER__ == 4
  ((unsigned*)s)[1] = 0;
#endif
  s->n = 0;
  s->cap = 0;
}

typedef unsigned long size_t;
typedef long ssize_t;
typedef long off64_t;
typedef struct __locale_struct* locale_t;
typedef long ptrdiff_t;
typedef int pid_t;
typedef unsigned uid_t;
typedef unsigned gid_t;
typedef unsigned id_t;
typedef unsigned mode_t;
typedef long off_t;
typedef unsigned long ino_t;
typedef unsigned long dev_t;
#if defined(__x86_64__)
typedef unsigned long nlink_t; typedef long blksize_t;
#else
typedef unsigned nlink_t; typedef int blksize_t;
#endif
typedef long blkcnt_t;
typedef unsigned useconds_t;
typedef long suseconds_t;
typedef int clockid_t;
typedef long          intptr_t;       typedef unsigned long  uintptr_t;
typedef signed char   int8_t;         typedef short          int16_t;
typedef int           int32_t;        typedef long           int64_t;
typedef unsigned char uint8_t;        typedef unsigned short uint16_t;
typedef unsigned int  uint32_t;       typedef unsigned long  uint64_t;
typedef signed char   int_least8_t;   typedef short          int_least16_t;
typedef int           int_least32_t;  typedef long           int_least64_t;
typedef unsigned char uint_least8_t;  typedef unsigned short uint_least16_t;
typedef unsigned int  uint_least32_t; typedef unsigned long  uint_least64_t;
typedef signed char   int_fast8_t;    typedef long           int_fast16_t;
typedef long          int_fast32_t;   typedef long           int_fast64_t;
typedef unsigned char uint_fast8_t;   typedef unsigned long  uint_fast16_t;
typedef unsigned long uint_fast32_t;  typedef unsigned long  uint_fast64_t;
typedef long          intmax_t;       typedef unsigned long  uintmax_t;
typedef signed char   __int8_t;       typedef short          __int16_t;
typedef int           __int32_t;      typedef long           __int64_t;
typedef unsigned char __uint8_t;      typedef unsigned short __uint16_t;
typedef unsigned int  __uint32_t;     typedef unsigned long  __uint64_t;
typedef char* va_list;
typedef char* __builtin_va_list;
struct __ftl_i128 { _Alignas(16) unsigned long lo; long hi; };
struct __ftl_u128 { _Alignas(16) unsigned long lo; unsigned long hi; };
struct __ftl_ld { _Alignas(16) unsigned long m; unsigned long se; };
struct __ftl_f128 { _Alignas(16) unsigned long lo; unsigned long hi; };
struct __ftl_f16 { unsigned short v; };
struct __ftl_bf16 { unsigned short v; };
struct __ftl_FILE { int fd; };
#if defined(__aarch64__)
#define __FTL_WIDE_MEM 1
#else
#define __FTL_WIDE_MEM (__builtin_ftl_isa() & 256)
#endif
typedef struct __ftl_FILE FILE;
typedef __WCHAR_TYPE__ wchar_t;
typedef unsigned int wint_t;
typedef unsigned long wctype_t;
typedef const int* wctrans_t;
typedef unsigned char char8_t;
typedef unsigned short char16_t;
typedef unsigned int char32_t;
typedef struct { int __count; unsigned int __value; } mbstate_t;
#if defined(__aarch64__)
#define __FTL_FE_DOWNWARD 0x800000
#define __FTL_FE_UPWARD 0x400000
#define __FTL_FE_TOWARDZERO 0xc00000
#define __FTL_FE_ALL_EXCEPT 0x1f
#define __FTL_FE_DIVBYZERO 2
#define __FTL_FE_OVERFLOW 4
#define __FTL_FE_UNDERFLOW 8
#define __FTL_FE_INEXACT 0x10
#else
#define __FTL_FE_DOWNWARD 0x400
#define __FTL_FE_UPWARD 0x800
#define __FTL_FE_TOWARDZERO 0xc00
#define __FTL_FE_ALL_EXCEPT 0x3d
#define __FTL_FE_DIVBYZERO 4
#define __FTL_FE_OVERFLOW 8
#define __FTL_FE_UNDERFLOW 0x10
#define __FTL_FE_INEXACT 0x20
#endif
#define __FTL_FE_INVALID 1
#ifndef __cplusplus
typedef __typeof__(nullptr) nullptr_t;
#if defined(__APPLE__)
typedef long double max_align_t;
#else
typedef struct { long long __ll; _Alignas(16) long double __ld; } max_align_t;
#endif
typedef _Atomic _Bool         atomic_bool;         typedef _Atomic char               atomic_char;
typedef _Atomic signed char   atomic_schar;        typedef _Atomic unsigned char      atomic_uchar;
typedef _Atomic short         atomic_short;        typedef _Atomic unsigned short     atomic_ushort;
typedef _Atomic unsigned char atomic_char8_t;      typedef _Atomic unsigned short     atomic_char16_t;
typedef _Atomic unsigned int  atomic_char32_t;     typedef _Atomic __WCHAR_TYPE__     atomic_wchar_t;
typedef _Atomic int           atomic_int;          typedef _Atomic unsigned int       atomic_uint;
typedef _Atomic long          atomic_long;         typedef _Atomic unsigned long      atomic_ulong;
typedef _Atomic long long     atomic_llong;        typedef _Atomic unsigned long long atomic_ullong;
typedef _Atomic long          atomic_intptr_t;     typedef _Atomic unsigned long      atomic_uintptr_t;
typedef _Atomic unsigned long atomic_size_t;       typedef _Atomic long               atomic_ptrdiff_t;
typedef _Atomic long          atomic_intmax_t;     typedef _Atomic unsigned long      atomic_uintmax_t;
typedef _Atomic long          atomic_int_fast32_t; typedef _Atomic _Bool              atomic_flag;
typedef int memory_order;
#endif

__thread int errno;
__attribute__((noinline, cold, noreturn)) void __ftl_null_call(void) {
  *(volatile int*)0 = 0;
  __builtin_trap();
}
__attribute__((noinline, noreturn)) void __ftl_out_of_memory(void) {
  __builtin_syscall(__FTL_NR_write, 2, (long)"ftlc runtime: out of memory\n", 28);
  __builtin_syscall(__FTL_NR_exit_group, 134);
  __builtin_unreachable();
}
#define __FTL_LOAD4(p) ((int)__builtin_ftl_asm(11 | 4 << 8, 0, (p)))
#define __FTL_STORE4(p, v) __builtin_ftl_asm(12 | 4 << 8, 0, (p), (v))
#define __FTL_XCHG4(p, v) ((int)__builtin_ftl_asm(13 | 4 << 8, 0, (p), (v)))
#define __FTL_XADD4(p, v) ((int)__builtin_ftl_asm(14 | 4 << 8, 0, (p), (v)))
#define __FTL_CAS4(p, e, d) ((int)__builtin_ftl_asm(15 | 4 << 8, (e), (p), (d)))
#if defined(__aarch64__)
#define __FTL_LOCK4(p) ((int)__builtin_ftl_asm(15 | 4 << 8, 0, (p), 1, 2))
#define __FTL_UNLOCK4(p) ((int)__builtin_ftl_asm(13 | 4 << 8, 0, (p), 0, 3))
#else
#define __FTL_LOCK4(p) __FTL_CAS4(p, 0, 1)
#define __FTL_UNLOCK4(p) __FTL_XCHG4(p, 0)
#endif
#define __FTL_LOAD8(p) __builtin_ftl_asm(11 | 8 << 8, 0, (p))
#define __FTL_XCHG8(p, v) __builtin_ftl_asm(13 | 8 << 8, 0, (p), (v))
#define __FTL_XADD8(p, v) __builtin_ftl_asm(14 | 8 << 8, 0, (p), (v))
#define __FTL_CAS8(p, e, d) __builtin_ftl_asm(15 | 8 << 8, (e), (p), (d))
#define __FTL_LOADP(p) __builtin_ftl_asm(11 | sizeof(void*) << 8, 0, (p))
#define __FTL_XCHGP(p, v) __builtin_ftl_asm(13 | sizeof(void*) << 8, 0, (p), (v))
#define __FTL_CASP(p, e, d) __builtin_ftl_asm(15 | sizeof(void*) << 8, (e), (p), (d))
static inline void __ftl_spin_lock(int* l) {
  for (unsigned int spins = 0;;) {
    if (!__FTL_LOAD4(l) && !__FTL_XCHG4(l, 1)) return;
    while (__FTL_LOAD4(l)) {
      if (spins++ < 64) __builtin_ftl_asm(5);
      else __builtin_syscall(__FTL_NR_sched_yield);
    }
  }
}
static inline int __ftl_spin_try_lock(int* l) { return !__FTL_LOAD4(l) && !__FTL_XCHG4(l, 1); }
static inline void __ftl_spin_unlock(int* l) { __FTL_UNLOCK4(l); }
