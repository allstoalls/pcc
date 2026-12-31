/* POSIX <sys/time.h>: the time of day, interval timers and file times. */
#ifndef _PCC_SYS_TIME_H
#define _PCC_SYS_TIME_H
#include <__pcc_declarations.h>
#include <sys/types.h>
#ifdef __cplusplus
#include <time.h>
#endif
struct timeval {
    time_t tv_sec;
    suseconds_t tv_usec;
};
struct timezone {
    int tz_minuteswest;
    int tz_dsttime;
};
struct itimerval {
    struct timeval it_interval;
    struct timeval it_value;
};
#define ITIMER_REAL 0
#define ITIMER_VIRTUAL 1
#define ITIMER_PROF 2
#define timerisset(a) ((a)->tv_sec || (a)->tv_usec)
#define timerclear(a) ((a)->tv_sec = 0, (a)->tv_usec = 0)
__PCC_BEGIN_C
int gettimeofday(struct timeval *, void *) __PCC_NOTHROW;
int settimeofday(const struct timeval *, const void *) __PCC_NOTHROW;
int setitimer(int, const struct itimerval *, struct itimerval *) __PCC_NOTHROW;
int utimes(const char *, const struct timeval *) __PCC_NOTHROW;
int futimes(int, const struct timeval *) __PCC_NOTHROW;
#ifdef __APPLE__
int lutimes(const char *, const struct timeval *);
#endif
__PCC_END_C
#endif
