/* struct timespec for the headers of C mode that need it without <time.h>. */
#ifndef __PCC_TIMESPEC_H
#define __PCC_TIMESPEC_H
#include "_fake_typedefs.h"
struct timespec {
    time_t tv_sec;
    long tv_nsec;
};
#endif
