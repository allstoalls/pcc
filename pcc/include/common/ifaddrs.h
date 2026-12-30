/* <ifaddrs.h>: the addresses of the network interfaces. */
#ifndef _PCC_IFADDRS_H
#define _PCC_IFADDRS_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <ifaddrs.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/socket.h>
struct ifaddrs {
    struct ifaddrs *ifa_next;
    char *ifa_name;
    unsigned int ifa_flags;
    struct sockaddr *ifa_addr;
    struct sockaddr *ifa_netmask;
#ifdef __APPLE__
    struct sockaddr *ifa_dstaddr;
#define ifa_broadaddr ifa_dstaddr
#else
    union {
        struct sockaddr *ifu_broadaddr;
        struct sockaddr *ifu_dstaddr;
    } ifa_ifu;
#define ifa_broadaddr ifa_ifu.ifu_broadaddr
#define ifa_dstaddr ifa_ifu.ifu_dstaddr
#endif
    void *ifa_data;
};
__PCC_BEGIN_C
int getifaddrs(struct ifaddrs **) __PCC_NOTHROW;
void freeifaddrs(struct ifaddrs *) __PCC_NOTHROW;
__PCC_END_C
#endif
