#ifndef _FAKE_MACH_SEMAPHORE_H
#define _FAKE_MACH_SEMAPHORE_H

#include "mach.h"

typedef int clock_res_t;
typedef struct mach_timespec {
    unsigned int tv_sec;
    clock_res_t tv_nsec;
} mach_timespec_t;

kern_return_t semaphore_signal(semaphore_t sem);
kern_return_t semaphore_signal_all(semaphore_t sem);
kern_return_t semaphore_wait(semaphore_t sem);
kern_return_t semaphore_timedwait(semaphore_t sem, mach_timespec_t timeout);
kern_return_t semaphore_wait_signal(semaphore_t wait_sem, semaphore_t signal_sem);
kern_return_t semaphore_timedwait_signal(semaphore_t wait_sem, semaphore_t signal_sem, mach_timespec_t timeout);

#endif
