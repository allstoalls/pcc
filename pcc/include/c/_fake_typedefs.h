#ifndef _FAKE_TYPEDEFS_H
#define _FAKE_TYPEDEFS_H

typedef __SIZE_TYPE__ size_t;
#include "__pcc_builtin_va_list.h"
typedef __builtin_va_list __gnuc_va_list;
typedef __builtin_va_list va_list;
typedef __builtin_va_list __darwin_va_list;
typedef signed char __int8_t;
typedef unsigned char __uint8_t;
typedef short __int16_t;
typedef unsigned short __uint16_t;
typedef short __int_least16_t;
typedef unsigned short __uint_least16_t;
typedef int __int32_t;
typedef unsigned int __uint32_t;
typedef __INT64_TYPE__ __int64_t;
typedef __UINT64_TYPE__ __uint64_t;
typedef int __int_least32_t;
typedef unsigned int __uint_least32_t;
typedef int _LOCK_T;
typedef int _LOCK_RECURSIVE_T;
typedef int _off_t;
typedef int _off64_t;
typedef int _fpos_t;
typedef __PTRDIFF_TYPE__ _ssize_t;
typedef __WINT_TYPE__ wint_t;
typedef int _mbstate_t;
typedef int _flock_t;
typedef int _iconv_t;
typedef int __ULong;
typedef char __FILE;
typedef __PTRDIFF_TYPE__ ptrdiff_t;
typedef __WCHAR_TYPE__ wchar_t;
typedef int __pid_t;
typedef unsigned char u_char;
typedef unsigned short u_short;
typedef unsigned int u_int;
typedef unsigned long u_long;
typedef unsigned short ushort;
typedef unsigned int uint;
#if defined(__LP64__) || defined(_LP64) || defined(__x86_64__) || defined(__aarch64__)
typedef long clock_t;
#if defined(_WIN64)
typedef long long time_t;
#else
typedef long time_t;
#endif
#else
typedef int clock_t;
typedef int time_t;
#endif
typedef int daddr_t;
typedef unsigned long ino_t;
#if defined(_WIN32)
/* pcc's own C library, with files over 2 GiB although long has 32 bits. */
typedef long long off_t;
#else
typedef long off_t;
#endif
typedef int pid_t;
typedef int key_t;
typedef __PTRDIFF_TYPE__ ssize_t;
typedef long blkcnt_t;
typedef int _types_fd_set;
typedef int clockid_t;
typedef int cookie_read_function_t;
typedef int cookie_write_function_t;
typedef int cookie_seek_function_t;
typedef int cookie_close_function_t;
typedef int cookie_io_functions_t;
#if defined(__linux__) || defined(_WIN32)
/* Layout shared by the owned signal adapters; kernel conversion is internal. */
typedef struct { unsigned long long __pcc_signal_bits[16]; } sigset_t;
typedef sigset_t __sigset_t;
#else
typedef int sigset_t;
typedef int __sigset_t;
#endif
typedef int _sig_func_ptr;
typedef int sig_atomic_t;
typedef int __tzrule_type;
typedef int __tzinfo_type;
#if defined(__linux__) || defined(_WIN32) || defined(__APPLE__)
/* Darwin's pthread handle and the pcc-owned runtime handles are pointers. */
typedef void *pthread_t;
#else
typedef int pthread_t;
#endif
#if defined(__APPLE__)
typedef struct { long __sig; char __opaque[8]; } pthread_once_t;
#else
typedef int pthread_once_t;
#endif
typedef int pthread_spinlock_t;
typedef int z_stream;

typedef struct { int quot; int rem; } div_t;
typedef struct { long quot; long rem; } ldiv_t;
typedef struct { long long quot; long long rem; } lldiv_t;

#if defined(__linux__)
/* glibc's LP64 types. Programs embed them in struct stat, struct timeval,
 * struct flock and their own records, and the kernel reads some of those, so
 * their size and alignment belong to the ABI. The two machines differ only in
 * the types that follow their kernels' struct stat and in the size of three
 * pthread objects. */
typedef unsigned long dev_t;
typedef unsigned int uid_t;
typedef unsigned int gid_t;
typedef unsigned int id_t;
typedef unsigned int mode_t;
#if defined(__x86_64__) || defined(__wasm64__)
typedef unsigned long nlink_t;
typedef long blksize_t;
#else
typedef unsigned int nlink_t;
typedef int blksize_t;
#endif
typedef long loff_t;
typedef unsigned long fsblkcnt_t;
typedef unsigned long fsfilcnt_t;
typedef unsigned int useconds_t;
typedef long suseconds_t;
typedef unsigned long rlim_t;
typedef long fd_mask;
typedef void *timer_t;
typedef char *caddr_t;
typedef dev_t __dev_t;
typedef uid_t __uid_t;
typedef gid_t __gid_t;
typedef long __off_t;
typedef long __loff_t;

/* Opaque: only the C library looks inside. */
typedef struct _IO_FILE FILE;
struct _IO_FILE { long __opaque[27]; };
typedef struct {
    int __count;
    union { unsigned int __wch; char __wchb[4]; } __value;
} mbstate_t;
typedef struct { long __pos; mbstate_t __state; } fpos_t;
typedef unsigned long wctype_t;
typedef const int *wctrans_t;

typedef struct { void *ss_sp; int ss_flags; size_t ss_size; } stack_t;
union sigval { int sival_int; void *sival_ptr; };
/* <signal.h> names the members of __fields. */
typedef struct {
    int si_signo;
    int si_errno;
    int si_code;
    union {
        int __size[28];
        struct { pid_t __pid; uid_t __uid; int __status; clock_t __utime; clock_t __stime; } __child;
        struct { pid_t __pid; uid_t __uid; union sigval __value; } __queued;
        struct { int __identifier; int __overrun; union sigval __value; } __timer;
        struct { void *__address; } __fault;
        struct { long __band; int __descriptor; } __poll;
    } __fields;
} siginfo_t;

typedef union { char __size[32]; long __align; } sem_t;
#if defined(__x86_64__) || defined(__wasm64__)
typedef union { char __size[56]; long __align; } pthread_attr_t;
typedef union { char __size[40]; long __align; } pthread_mutex_t;
typedef union { char __size[4]; int __align; } pthread_mutexattr_t;
typedef union { char __size[4]; int __align; } pthread_condattr_t;
typedef union { char __size[4]; int __align; } pthread_barrierattr_t;
#else
typedef union { char __size[64]; long __align; } pthread_attr_t;
typedef union { char __size[48]; long __align; } pthread_mutex_t;
typedef union { char __size[8]; int __align; } pthread_mutexattr_t;
typedef union { char __size[8]; int __align; } pthread_condattr_t;
typedef union { char __size[8]; int __align; } pthread_barrierattr_t;
#endif
typedef union { char __size[48]; long long __align; } pthread_cond_t;
typedef union { char __size[56]; long __align; } pthread_rwlock_t;
typedef union { char __size[8]; long __align; } pthread_rwlockattr_t;
typedef union { char __size[32]; long __align; } pthread_barrier_t;
typedef unsigned int pthread_key_t;
#else
typedef int dev_t;
typedef int uid_t;
typedef int gid_t;
typedef unsigned short mode_t;
typedef unsigned short nlink_t;
typedef int blksize_t;
typedef int useconds_t;
typedef int suseconds_t;
typedef int fd_mask;
typedef int timer_t;
typedef int __dev_t;
typedef int __uid_t;
typedef int __gid_t;
typedef int __off_t;
typedef int __loff_t;
typedef char FILE;
typedef int sem_t;
#if defined(__APPLE__)
/* libSystem and the kernel write whole objects, so these are the SDK's sizes. */
typedef unsigned long long rlim_t;
typedef char *caddr_t;
typedef union { char __mbstate8[128]; long long _mbstateL; } mbstate_t;
typedef long long fpos_t;
typedef unsigned int wctype_t;
typedef int wctrans_t;
typedef struct { void *ss_sp; size_t ss_size; int ss_flags; } stack_t;
union sigval { int sival_int; void *sival_ptr; };
typedef struct {
    int si_signo;
    int si_errno;
    int si_code;
    pid_t si_pid;
    unsigned int si_uid;
    int si_status;
    void *si_addr;
    union sigval si_value;
    long si_band;
    unsigned long __pad[7];
} siginfo_t;
typedef struct { long __sig; char __opaque[56]; } pthread_attr_t;
typedef struct { long __sig; char __opaque[56]; } pthread_mutex_t;
typedef struct { long __sig; char __opaque[8]; } pthread_mutexattr_t;
typedef struct { long __sig; char __opaque[40]; } pthread_cond_t;
typedef struct { long __sig; char __opaque[8]; } pthread_condattr_t;
typedef struct { long __sig; char __opaque[192]; } pthread_rwlock_t;
typedef struct { long __sig; char __opaque[16]; } pthread_rwlockattr_t;
typedef unsigned long pthread_key_t;
#else
typedef int rlim_t;
typedef int caddr_t;
/* The two words and the offset that the owned C library stores. */
typedef struct {
    int __count;
    union { unsigned int __wch; char __wchb[4]; } __value;
} mbstate_t;
typedef long long fpos_t;
typedef int wctype_t;
typedef int stack_t;
typedef int siginfo_t;
typedef int pthread_attr_t;
#if defined(_WIN32)
typedef struct { void *__pcc_lock; } pthread_mutex_t;
typedef struct { void *__pcc_condition; } pthread_cond_t;
#else
typedef int pthread_mutex_t;
typedef int pthread_cond_t;
#endif
typedef int pthread_mutexattr_t;
typedef int pthread_condattr_t;
typedef int pthread_key_t;
#if defined(_WIN32)
typedef struct { void *__pcc_lock; void *__pcc_written; } pthread_rwlock_t;
#else
typedef int pthread_rwlock_t;
#endif
typedef int pthread_rwlockattr_t;
#endif
typedef int pthread_barrier_t;
typedef int pthread_barrierattr_t;
#endif

/* C99 exact-width integer types */
typedef signed char int8_t;
typedef unsigned char uint8_t;
typedef short int16_t;
typedef unsigned short uint16_t;
typedef int int32_t;
typedef unsigned int uint32_t;
typedef __INT64_TYPE__ int64_t;
typedef __UINT64_TYPE__ uint64_t;

/* C99 minimum-width integer types */
typedef signed char int_least8_t;
typedef unsigned char uint_least8_t;
typedef short int_least16_t;
typedef unsigned short uint_least16_t;
typedef int int_least32_t;
typedef unsigned int uint_least32_t;
typedef __INT_LEAST64_TYPE__ int_least64_t;
typedef __UINT_LEAST64_TYPE__ uint_least64_t;

/* C99 fastest minimum-width integer types */
typedef signed char int_fast8_t;
typedef unsigned char uint_fast8_t;
#if defined(__linux__)
/* glibc uses the machine word on 64-bit targets. */
typedef long int_fast16_t;
typedef unsigned long uint_fast16_t;
typedef long int_fast32_t;
typedef unsigned long uint_fast32_t;
#else
typedef short int_fast16_t;
typedef unsigned short uint_fast16_t;
typedef int int_fast32_t;
typedef unsigned int uint_fast32_t;
#endif
typedef __INT_FAST64_TYPE__ int_fast64_t;
typedef __UINT_FAST64_TYPE__ uint_fast64_t;

/* C99 integer types capable of holding object pointers */
typedef __INTPTR_TYPE__ intptr_t;
typedef __UINTPTR_TYPE__ uintptr_t;

/* C99 greatest-width integer types */
typedef __INTMAX_TYPE__ intmax_t;
typedef __UINTMAX_TYPE__ uintmax_t;

/* C99 stdbool.h bool type. _Bool is built-in in C99 */
typedef _Bool bool;

#endif
