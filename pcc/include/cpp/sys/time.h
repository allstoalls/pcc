// The part of POSIX <sys/time.h> that reads the time of day, for LP64 targets.
#ifndef _PCC_CXX_SYS_TIME_H
#define _PCC_CXX_SYS_TIME_H
#include <sys/types.h>
#include <time.h>
#ifdef __APPLE__
using suseconds_t = int;
#else
using suseconds_t = long;
#endif
struct timeval {
    time_t tv_sec;
    suseconds_t tv_usec;
};
struct timezone {
    int tz_minuteswest;
    int tz_dsttime;
};
#ifdef __APPLE__
extern "C" int gettimeofday(timeval *, void *);
#else
extern "C" int gettimeofday(timeval *, void *) noexcept;
#endif
#define timerisset(a) ((a)->tv_sec || (a)->tv_usec)
#define timerclear(a) ((a)->tv_sec = 0, (a)->tv_usec = 0)
#endif
