// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __builtin_syscall(...) __FTL_SYSCALL7(__VA_ARGS__, 0, 0, 0, 0, 0, 0, 0)
#define __FTL_SYSCALL7(n, a, b, c, d, e, f, ...) \
  __ftl_syscall((long)(n), (long)(a), (long)(b), (long)(c), (long)(d), (long)(e), (long)(f))
long __ftl_syscall(long nr, long a, long b, long c, long d, long e, long f);
#define __FTL_STAT_MODE_WORD 4
#define __FTL_O_DIRECTORY 0200000
#define __FTL_NR_read              0
#define __FTL_NR_write             1
#define __FTL_NR_close             3
#define __FTL_NR_fstat             5
#define __FTL_NR_lseek             8
#define __FTL_NR_mmap              9
#define __FTL_NR_mprotect          10
#define __FTL_NR_munmap            11
#define __FTL_NR_rt_sigaction      13
#define __FTL_NR_rt_sigprocmask    14
#define __FTL_NR_ioctl             16
#define __FTL_NR_pread64           17
#define __FTL_NR_pwrite64          18
#define __FTL_NR_sched_yield       24
#define __FTL_NR_mremap            25
#define __FTL_NR_madvise           28
#define __FTL_NR_getpid            39
#define __FTL_NR_socket            41
#define __FTL_NR_exit              60
#define __FTL_NR_kill              62
#define __FTL_NR_fcntl             72
#define __FTL_NR_truncate          76
#define __FTL_NR_ftruncate         77
#define __FTL_NR_getrlimit         97
#define __FTL_NR_statfs            137
#define __FTL_NR_sched_getaffinity 204
#define __FTL_NR_getdents64        217
#define __FTL_NR_clock_gettime     228
#define __FTL_NR_exit_group        231
#define __FTL_NR_unlinkat          263
#define __FTL_NR_openat            257
#define __FTL_NR_dup3              292
#define __FTL_NR_getrandom         318
#define __FTL_NR_memfd_create      319
#define __FTL_NR_renameat2         316
