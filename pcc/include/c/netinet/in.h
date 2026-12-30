#include "_fake_defines.h"
#include "_fake_typedefs.h"
#if defined(__linux__)
#include <sys/socket.h>
#endif

#ifndef INET_ADDRSTRLEN
#define INET_ADDRSTRLEN 16
#endif
#ifndef INET6_ADDRSTRLEN
#define INET6_ADDRSTRLEN 46
#endif

/* IPv4/IPv6 address structs so pcc can lower sources that
 * traffic in socket addresses (e.g. pcc/runtime/src/py_asyncio_io.c).
 * Field order and size match the target system. Darwin's records start with
 * their length. */
#ifndef __PCC_FAKE_LIBC_IN_ADDR_DEFINED
#define __PCC_FAKE_LIBC_IN_ADDR_DEFINED

typedef __uint32_t in_addr_t;
typedef __uint16_t in_port_t;
#if !defined(__linux__)
typedef __uint8_t  sa_family_t;
#endif

struct in_addr {
    in_addr_t s_addr;
};

struct sockaddr_in {
#if !defined(__linux__)
    __uint8_t      sin_len;
#endif
    sa_family_t    sin_family;
    in_port_t      sin_port;
    struct in_addr sin_addr;
    char           sin_zero[8];
};

/* ponytail: flat 16-byte array matches Darwin in6_addr size/bytes and gives
 * s6_addr directly; the real header's __u6_addr union is unused by runtime. */
#if defined(__linux__)
struct in6_addr {
    union {
        __uint8_t __bytes[16];
        __uint16_t __halves[8];
        __uint32_t __words[4];
    } __address;
};
#define s6_addr __address.__bytes
#define s6_addr16 __address.__halves
#define s6_addr32 __address.__words
#else
struct in6_addr {
    __uint8_t s6_addr[16];
};
#endif

struct sockaddr_in6 {
#if !defined(__linux__)
    __uint8_t       sin6_len;
#endif
    sa_family_t     sin6_family;
    in_port_t       sin6_port;
    __uint32_t      sin6_flowinfo;
    struct in6_addr sin6_addr;
    __uint32_t      sin6_scope_id;
};

#endif

#if defined(__APPLE__)
#define IPPROTO_IP 0
#define IPPROTO_TCP 6
#define IPPROTO_UDP 17
#define IPPROTO_IPV6 41
#define IPV6_V6ONLY 27
#define INADDR_ANY 0x00000000U
#define INADDR_LOOPBACK 0x7f000001U
#elif defined(__linux__)
#define IPPROTO_IP 0
#define IPPROTO_ICMP 1
#define IPPROTO_TCP 6
#define IPPROTO_UDP 17
#define IPPROTO_IPV6 41
#define IPPROTO_RAW 255
#define IPV6_V6ONLY 26
#define INADDR_ANY 0x00000000U
#define INADDR_LOOPBACK 0x7f000001U
#define INADDR_BROADCAST 0xffffffffU
#define INADDR_NONE 0xffffffffU

__uint16_t htons(__uint16_t value);
__uint16_t ntohs(__uint16_t value);
__uint32_t htonl(__uint32_t value);
__uint32_t ntohl(__uint32_t value);
#endif
