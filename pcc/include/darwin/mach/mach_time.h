// <mach/mach_time.h> of macOS: the clock that counts ticks since the machine started.
#ifndef _PCC_MACH_MACH_TIME_H
#define _PCC_MACH_MACH_TIME_H
#include <__pcc_declarations.h>
#include <stdint.h>
struct mach_timebase_info {
    uint32_t numer;
    uint32_t denom;
};
typedef struct mach_timebase_info *mach_timebase_info_t;
typedef struct mach_timebase_info mach_timebase_info_data_t;
__PCC_BEGIN_C
int mach_timebase_info(mach_timebase_info_t);
int mach_wait_until(uint64_t);
uint64_t mach_absolute_time(void);
uint64_t mach_approximate_time(void);
uint64_t mach_continuous_time(void);
uint64_t mach_continuous_approximate_time(void);
__PCC_END_C
#endif
