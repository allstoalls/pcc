/* POSIX <sched.h>: the yield. Scheduling policies and processor sets are not provided. */
#ifndef _PCC_SCHED_H
#define _PCC_SCHED_H
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
__PCC_BEGIN_C
int sched_yield(void);
__PCC_END_C
#endif
