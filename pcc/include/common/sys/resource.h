/* POSIX <sys/resource.h>: limits, usage and priority. */
#ifndef _PCC_SYS_RESOURCE_H
#define _PCC_SYS_RESOURCE_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/resource.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/time.h>
#include <time.h>
#define RLIMIT_CPU 0
#define RLIMIT_FSIZE 1
#define RLIMIT_DATA 2
#define RLIMIT_STACK 3
#define RLIMIT_CORE 4
#define RUSAGE_SELF 0
#define RUSAGE_CHILDREN (-1)
#define PRIO_PROCESS 0
#define PRIO_PGRP 1
#define PRIO_USER 2
#ifdef __APPLE__
#define RLIMIT_AS 5
#define RLIMIT_RSS RLIMIT_AS
#define RLIMIT_MEMLOCK 6
#define RLIMIT_NPROC 7
#define RLIMIT_NOFILE 8
#define RLIM_INFINITY ((rlim_t)0x7fffffffffffffff)
#else
#define RLIMIT_AS 9
#define RLIMIT_RSS 5
#define RLIMIT_MEMLOCK 8
#define RLIMIT_NPROC 6
#define RLIMIT_NOFILE 7
#define RLIM_INFINITY ((rlim_t)-1)
#define RUSAGE_THREAD 1
#endif
#ifdef __cplusplus
#ifdef __APPLE__
typedef unsigned long long rlim_t;
#else
typedef unsigned long rlim_t;
#endif
#endif
struct rlimit {
    rlim_t rlim_cur;
    rlim_t rlim_max;
};
/* ru_maxrss is in bytes on macOS and in KiB on Linux. */
struct rusage {
    struct timeval ru_utime;
    struct timeval ru_stime;
    long ru_maxrss;
    long ru_ixrss;
    long ru_idrss;
    long ru_isrss;
    long ru_minflt;
    long ru_majflt;
    long ru_nswap;
    long ru_inblock;
    long ru_oublock;
    long ru_msgsnd;
    long ru_msgrcv;
    long ru_nsignals;
    long ru_nvcsw;
    long ru_nivcsw;
};
__PCC_BEGIN_C
int getrlimit(int, struct rlimit *) __PCC_NOTHROW;
int setrlimit(int, const struct rlimit *) __PCC_NOTHROW;
int getrusage(int, struct rusage *) __PCC_NOTHROW;
int getpriority(int, unsigned int) __PCC_NOTHROW;
int setpriority(int, unsigned int, int) __PCC_NOTHROW;
__PCC_END_C
#endif
