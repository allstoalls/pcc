#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__) && !defined(__PCC_MAX_ALIGN_T_DEFINED)
#define __PCC_MAX_ALIGN_T_DEFINED
typedef struct { long long __integer; long double __floating; } max_align_t;
#endif

#ifndef offsetof
#define offsetof(type, member) ((size_t)&(((type *)0)->member))
#endif
