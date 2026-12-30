/* POSIX <net/if.h>: names, numbers and flags of network interfaces. */
#ifndef _PCC_NET_IF_H
#define _PCC_NET_IF_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <net/if.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
#define IF_NAMESIZE 16
#define IFNAMSIZ IF_NAMESIZE
#define IFF_UP 0x1
#define IFF_BROADCAST 0x2
#define IFF_LOOPBACK 0x8
#define IFF_POINTOPOINT 0x10
#define IFF_RUNNING 0x40
#ifdef __APPLE__
#define IFF_MULTICAST 0x8000
#else
#define IFF_MULTICAST 0x1000
#endif
struct if_nameindex {
    unsigned int if_index;
    char *if_name;
};
__PCC_BEGIN_C
unsigned int if_nametoindex(const char *) __PCC_NOTHROW;
char *if_indextoname(unsigned int, char *) __PCC_NOTHROW;
struct if_nameindex *if_nameindex(void) __PCC_NOTHROW;
void if_freenameindex(struct if_nameindex *) __PCC_NOTHROW;
__PCC_END_C
#endif
