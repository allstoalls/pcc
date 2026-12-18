#ifndef _PCC_STDALIGN_H
#define _PCC_STDALIGN_H

/* C11 7.15. alignas/alignof are keywords in C++. */
#ifndef __cplusplus
#define alignas _Alignas
#define alignof _Alignof
#define __alignas_is_defined 1
#define __alignof_is_defined 1
#endif

#endif
