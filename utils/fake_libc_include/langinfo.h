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
#endif

#ifndef CODESET
#define CODESET 1
#endif

char *nl_langinfo(nl_item item);

#endif
