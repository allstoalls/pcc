#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__APPLE__) || defined(__linux__)
#define TCP_NODELAY 1
#endif
