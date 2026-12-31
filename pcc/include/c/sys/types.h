#include "_fake_defines.h"
#include "_fake_typedefs.h"
#if defined(__linux__) || defined(__APPLE__)
#include <__pcc_fd_set.h>
#endif
#if defined(__APPLE__) && !defined(NBBY)
#define NBBY 8
#endif
