// POSIX <sys/un.h>: the address of a local socket.
#ifndef _PCC_CXX_SYS_UN_H
#define _PCC_CXX_SYS_UN_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/un.h> has no C library ABI for this target
#endif
#include <sys/socket.h>
struct sockaddr_un {
#ifdef __APPLE__
    unsigned char sun_len;
    sa_family_t sun_family;
    char sun_path[104];
#else
    sa_family_t sun_family;
    char sun_path[108];
#endif
};
#endif
