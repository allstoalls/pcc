#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__APPLE__) || defined(__linux__)
#define TCP_NODELAY 1
#endif
#if defined(__linux__)
#define TCP_MAXSEG 2
#define TCP_CORK 3
#define TCP_KEEPIDLE 4
#define TCP_KEEPINTVL 5
#define TCP_KEEPCNT 6
#define TCP_DEFER_ACCEPT 9
#define TCP_QUICKACK 12
#define TCP_USER_TIMEOUT 18
#define TCP_FASTOPEN 23
#endif
