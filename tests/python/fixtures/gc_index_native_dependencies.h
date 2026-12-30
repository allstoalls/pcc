#ifndef PCC_TEST_GC_INDEX_NATIVE_DEPENDENCIES_H
#define PCC_TEST_GC_INDEX_NATIVE_DEPENDENCIES_H

#include <stdint.h>

/* Exact raw ABI required by the isolated, real freestanding index object. */
_Noreturn void pcc_platform_abort(void);

#endif
