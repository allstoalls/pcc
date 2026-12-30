#ifndef _FAKE_LANGINFO_H
#define _FAKE_LANGINFO_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

typedef int nl_item;

#if defined(__linux__)
/* The category in the high half, the item's index in the low half. */
#define CODESET 14
#define RADIXCHAR 0x10000
#define THOUSEP 0x10001
#define ABDAY_1 0x20000
#define DAY_1 0x20007
#define ABMON_1 0x2000e
#define MON_1 0x2001a
#define AM_STR 0x20026
#define PM_STR 0x20027
#define D_T_FMT 0x20028
#define D_FMT 0x20029
#define T_FMT 0x2002a
#define T_FMT_AMPM 0x2002b
#define ERA 0x2002c
#define CRNCYSTR 0x4000f
#define YESEXPR 0x50000
#define NOEXPR 0x50001
#elif defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define CODESET 0
#define D_T_FMT 1
#define D_FMT 2
#define T_FMT 3
#define T_FMT_AMPM 4
#define AM_STR 5
#define PM_STR 6
#define DAY_1 7
#define ABDAY_1 14
#define MON_1 21
#define ABMON_1 33
#define ERA 45
#define ERA_D_FMT 46
#define ERA_D_T_FMT 47
#define ERA_T_FMT 48
#define ALT_DIGITS 49
#define RADIXCHAR 50
#define THOUSEP 51
#define YESEXPR 52
#define NOEXPR 53
#define CRNCYSTR 56
#endif

#ifndef CODESET
#define CODESET 1
#endif

char *nl_langinfo(nl_item item);

#endif
