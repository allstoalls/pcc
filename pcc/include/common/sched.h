/* POSIX <sched.h>: the yield, and the policies that a thread can report. Processor sets are not provided. */
#ifndef _PCC_SCHED_H
#define _PCC_SCHED_H
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
__PCC_BEGIN_C
#if defined(__APPLE__)
#define SCHED_OTHER 1
#define SCHED_RR 2
#define SCHED_FIFO 4
struct sched_param { int sched_priority; char __opaque[4]; };
int sched_get_priority_max(int);
int sched_get_priority_min(int);
#elif defined(__linux__)
#define SCHED_OTHER 0
#define SCHED_FIFO 1
#define SCHED_RR 2
struct sched_param { int sched_priority; };
#endif
int sched_yield(void);
__PCC_END_C
#endif
