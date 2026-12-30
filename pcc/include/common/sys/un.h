/* POSIX <sys/un.h>: the address of a local socket. */
#ifndef _PCC_SYS_UN_H
#define _PCC_SYS_UN_H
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
