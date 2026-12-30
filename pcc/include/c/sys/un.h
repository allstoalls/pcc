#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__)
#ifndef _FAKE_SYS_UN_H
#define _FAKE_SYS_UN_H
#include <sys/socket.h>

struct sockaddr_un {
    sa_family_t sun_family;
    char sun_path[108];
};
#endif
#endif
