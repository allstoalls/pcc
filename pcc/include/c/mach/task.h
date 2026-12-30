#ifndef _FAKE_MACH_TASK_H
#define _FAKE_MACH_TASK_H

#include "mach.h"

typedef int sync_policy_t;
#define SYNC_POLICY_FIFO 0
#define SYNC_POLICY_FIXED_PRIORITY 1

kern_return_t semaphore_create(task_t task, semaphore_t *sem, sync_policy_t policy, int value);
kern_return_t semaphore_destroy(task_t task, semaphore_t sem);

#endif
