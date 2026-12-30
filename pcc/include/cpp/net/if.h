// POSIX <net/if.h>: names, numbers and flags of network interfaces.
#ifndef _PCC_CXX_NET_IF_H
#define _PCC_CXX_NET_IF_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <net/if.h> has no C library ABI for this target
#endif
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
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
extern "C" {
unsigned int if_nametoindex(const char *) _PCC_LIBC_NOEXCEPT;
char *if_indextoname(unsigned int, char *) _PCC_LIBC_NOEXCEPT;
struct if_nameindex *if_nameindex() _PCC_LIBC_NOEXCEPT;
void if_freenameindex(struct if_nameindex *) _PCC_LIBC_NOEXCEPT;
}
#undef _PCC_LIBC_NOEXCEPT
#endif
