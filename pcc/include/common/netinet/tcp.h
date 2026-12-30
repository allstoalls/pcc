/* <netinet/tcp.h>: the options of a TCP socket. */
#ifndef _PCC_NETINET_TCP_H
#define _PCC_NETINET_TCP_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <netinet/tcp.h> has no C library ABI for this target
#endif
#ifndef __cplusplus
#include <sys/types.h>
#endif
#define TCP_NODELAY 1
#define TCP_MAXSEG 2
#ifdef __APPLE__
#define TCP_NOPUSH 4
#define TCP_KEEPALIVE 0x10
#define TCP_CONNECTIONTIMEOUT 0x20
#define TCP_KEEPINTVL 0x101
#define TCP_KEEPCNT 0x102
#define TCP_FASTOPEN 0x105
#define TCP_NOTSENT_LOWAT 0x201
#else
#define TCP_KEEPINTVL 5
#define TCP_KEEPCNT 6
#define TCP_FASTOPEN 23
#define TCP_NOTSENT_LOWAT 25
#define TCP_CORK 3
#define TCP_KEEPIDLE 4
#define TCP_DEFER_ACCEPT 9
#define TCP_INFO 11
#define TCP_QUICKACK 12
#define TCP_CONGESTION 13
#define TCP_USER_TIMEOUT 18
#endif
#endif
