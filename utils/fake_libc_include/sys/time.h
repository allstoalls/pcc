#ifndef _FAKE_SYS_TIME_H
#define _FAKE_SYS_TIME_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

struct timeval {
    time_t tv_sec;
    suseconds_t tv_usec;
};

struct itimerval {
    struct timeval it_interval;
    struct timeval it_value;
};

#define ITIMER_REAL 0
#define ITIMER_VIRTUAL 1
#define ITIMER_PROF 2

int setitimer(int which, const struct itimerval *restrict value,
              struct itimerval *restrict previous);
int gettimeofday(struct timeval *restrict tp, void *restrict tzp);
int settimeofday(const struct timeval *tp, const void *tzp);
int utimes(const char *path, const struct timeval times[2]);
int futimes(int fd, const struct timeval times[2]);

#endif
