/* POSIX <netinet/in.h>: Internet addresses and the order of bytes on the network.
 * On macOS the options of RFC 3542 need __APPLE_USE_RFC_3542 in the SDK and are not here. */
#ifndef _PCC_NETINET_IN_H
#define _PCC_NETINET_IN_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <netinet/in.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/socket.h>
#include <stdint.h>
typedef uint32_t in_addr_t;
typedef uint16_t in_port_t;
#define IPPROTO_IP 0
#define IPPROTO_ICMP 1
#define IPPROTO_TCP 6
#define IPPROTO_UDP 17
#define IPPROTO_IPV6 41
#define IPPROTO_ICMPV6 58
#define IPPROTO_RAW 255
#define IPPORT_RESERVED 1024
#define INET_ADDRSTRLEN 16
#define INET6_ADDRSTRLEN 46
#define INADDR_ANY ((in_addr_t)0x00000000)
#define INADDR_LOOPBACK ((in_addr_t)0x7f000001)
#define INADDR_BROADCAST ((in_addr_t)0xffffffff)
#define INADDR_NONE ((in_addr_t)0xffffffff)
#ifndef __linux__
#define IP_TOS 3
#define IP_TTL 4
#define IP_MULTICAST_IF 9
#define IP_MULTICAST_TTL 10
#define IP_MULTICAST_LOOP 11
#define IP_ADD_MEMBERSHIP 12
#define IP_DROP_MEMBERSHIP 13
#define IP_PKTINFO 26
#define IP_ADD_SOURCE_MEMBERSHIP 70
#define IP_DROP_SOURCE_MEMBERSHIP 71
#define IP_BLOCK_SOURCE 72
#define IP_UNBLOCK_SOURCE 73
#define MCAST_JOIN_GROUP 80
#define MCAST_LEAVE_GROUP 81
#define MCAST_JOIN_SOURCE_GROUP 82
#define MCAST_LEAVE_SOURCE_GROUP 83
#define MCAST_BLOCK_SOURCE 84
#define MCAST_UNBLOCK_SOURCE 85
#define IPV6_UNICAST_HOPS 4
#define IPV6_MULTICAST_IF 9
#define IPV6_MULTICAST_HOPS 10
#define IPV6_MULTICAST_LOOP 11
#define IPV6_JOIN_GROUP 12
#define IPV6_LEAVE_GROUP 13
#define IPV6_V6ONLY 27
#define IPV6_TCLASS 36
#else
#define IP_TOS 1
#define IP_TTL 2
#define IP_MULTICAST_IF 32
#define IP_MULTICAST_TTL 33
#define IP_MULTICAST_LOOP 34
#define IP_ADD_MEMBERSHIP 35
#define IP_DROP_MEMBERSHIP 36
#define IP_PKTINFO 8
#define IP_RECVERR 11
#define IP_UNBLOCK_SOURCE 37
#define IP_BLOCK_SOURCE 38
#define IP_ADD_SOURCE_MEMBERSHIP 39
#define IP_DROP_SOURCE_MEMBERSHIP 40
#define MCAST_JOIN_GROUP 42
#define MCAST_BLOCK_SOURCE 43
#define MCAST_UNBLOCK_SOURCE 44
#define MCAST_LEAVE_GROUP 45
#define MCAST_JOIN_SOURCE_GROUP 46
#define MCAST_LEAVE_SOURCE_GROUP 47
#define IPV6_UNICAST_HOPS 16
#define IPV6_MULTICAST_IF 17
#define IPV6_MULTICAST_HOPS 18
#define IPV6_MULTICAST_LOOP 19
#define IPV6_JOIN_GROUP 20
#define IPV6_LEAVE_GROUP 21
#define IPV6_V6ONLY 26
#define IPV6_TCLASS 67
#define IPV6_RECVERR 25
#define IPV6_RECVPKTINFO 49
#define IPV6_PKTINFO 50
#endif
struct in_addr {
    in_addr_t s_addr;
};
struct in6_addr {
    union {
        uint8_t __u6_addr8[16];
        uint16_t __u6_addr16[8];
        uint32_t __u6_addr32[4];
    } __u6_addr;
};
#define s6_addr __u6_addr.__u6_addr8
#ifdef __linux__
#define s6_addr16 __u6_addr.__u6_addr16
#define s6_addr32 __u6_addr.__u6_addr32
#endif
#define IN6ADDR_ANY_INIT {{{0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}}}
#define IN6ADDR_LOOPBACK_INIT {{{0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1}}}
struct sockaddr_in {
#ifndef __linux__
    uint8_t sin_len;
#endif
    sa_family_t sin_family;
    in_port_t sin_port;
    struct in_addr sin_addr;
    char sin_zero[8];
};
struct sockaddr_in6 {
#ifndef __linux__
    uint8_t sin6_len;
#endif
    sa_family_t sin6_family;
    in_port_t sin6_port;
    uint32_t sin6_flowinfo;
    struct in6_addr sin6_addr;
    uint32_t sin6_scope_id;
};
struct ip_mreq {
    struct in_addr imr_multiaddr;
    struct in_addr imr_interface;
};
struct ip_mreq_source {
    struct in_addr imr_multiaddr;
#ifndef __linux__
    struct in_addr imr_sourceaddr;
    struct in_addr imr_interface;
#else
    struct in_addr imr_interface;
    struct in_addr imr_sourceaddr;
#endif
};
#ifndef __linux__
#pragma pack(4)
#endif
struct group_req {
    uint32_t gr_interface;
    struct sockaddr_storage gr_group;
};
struct group_source_req {
    uint32_t gsr_interface;
    struct sockaddr_storage gsr_group;
    struct sockaddr_storage gsr_source;
};
#ifndef __linux__
#pragma pack()
#endif
struct ipv6_mreq {
    struct in6_addr ipv6mr_multiaddr;
    unsigned int ipv6mr_interface;
};
struct in_pktinfo {
#ifndef __linux__
    unsigned int ipi_ifindex;
#else
    int ipi_ifindex;
#endif
    struct in_addr ipi_spec_dst;
    struct in_addr ipi_addr;
};
#ifdef __linux__
struct in6_pktinfo {
    struct in6_addr ipi6_addr;
    unsigned int ipi6_ifindex;
};
#endif
__PCC_BEGIN_C
extern const struct in6_addr in6addr_any;
extern const struct in6_addr in6addr_loopback;
/* Every target is little-endian. */
#ifdef __cplusplus
inline uint16_t htons(uint16_t value) { return __builtin_bswap16(value); }
inline uint16_t ntohs(uint16_t value) { return __builtin_bswap16(value); }
inline uint32_t htonl(uint32_t value) { return __builtin_bswap32(value); }
inline uint32_t ntohl(uint32_t value) { return __builtin_bswap32(value); }
#elif defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
/* They are macros in the SDK too: the system library has no such functions. */
#define htons(value) ((uint16_t)__builtin_bswap16(value))
#define ntohs(value) ((uint16_t)__builtin_bswap16(value))
#define htonl(value) ((uint32_t)__builtin_bswap32(value))
#define ntohl(value) ((uint32_t)__builtin_bswap32(value))
#else
uint16_t htons(uint16_t);
uint16_t ntohs(uint16_t);
uint32_t htonl(uint32_t);
uint32_t ntohl(uint32_t);
#endif
__PCC_END_C
#define IN6_IS_ADDR_UNSPECIFIED(a) ((a)->__u6_addr.__u6_addr32[0] == 0 && (a)->__u6_addr.__u6_addr32[1] == 0 \
    && (a)->__u6_addr.__u6_addr32[2] == 0 && (a)->__u6_addr.__u6_addr32[3] == 0)
#define IN6_IS_ADDR_LOOPBACK(a) ((a)->__u6_addr.__u6_addr32[0] == 0 && (a)->__u6_addr.__u6_addr32[1] == 0 \
    && (a)->__u6_addr.__u6_addr32[2] == 0 && (a)->__u6_addr.__u6_addr32[3] == ntohl(1))
#define IN6_IS_ADDR_V4MAPPED(a) ((a)->__u6_addr.__u6_addr32[0] == 0 && (a)->__u6_addr.__u6_addr32[1] == 0 \
    && (a)->__u6_addr.__u6_addr32[2] == ntohl(0xffff))
/* The addresses :: and ::1 are not IPv4-compatible ones. */
#define IN6_IS_ADDR_V4COMPAT(a) ((a)->__u6_addr.__u6_addr32[0] == 0 && (a)->__u6_addr.__u6_addr32[1] == 0 \
    && (a)->__u6_addr.__u6_addr32[2] == 0 && ntohl((a)->__u6_addr.__u6_addr32[3]) > 1)
#define IN6_IS_ADDR_LINKLOCAL(a) ((a)->s6_addr[0] == 0xfe && ((a)->s6_addr[1] & 0xc0) == 0x80)
#define IN6_IS_ADDR_SITELOCAL(a) ((a)->s6_addr[0] == 0xfe && ((a)->s6_addr[1] & 0xc0) == 0xc0)
#define IN6_IS_ADDR_MULTICAST(a) ((a)->s6_addr[0] == 0xff)
#define __PCC_IN6_MC_SCOPE(a, scope) (IN6_IS_ADDR_MULTICAST(a) && ((a)->s6_addr[1] & 0x0f) == (scope))
#define IN6_IS_ADDR_MC_NODELOCAL(a) __PCC_IN6_MC_SCOPE(a, 0x01)
#ifdef __APPLE__
/* macOS leaves out the unicast-based addresses of RFC 3306. */
#define IN6_IS_ADDR_MC_LINKLOCAL(a) (__PCC_IN6_MC_SCOPE(a, 0x02) && ((a)->s6_addr[1] & 0xf0) != 0x30)
#else
#define IN6_IS_ADDR_MC_LINKLOCAL(a) __PCC_IN6_MC_SCOPE(a, 0x02)
#endif
#define IN6_IS_ADDR_MC_SITELOCAL(a) __PCC_IN6_MC_SCOPE(a, 0x05)
#define IN6_IS_ADDR_MC_ORGLOCAL(a) __PCC_IN6_MC_SCOPE(a, 0x08)
#define IN6_IS_ADDR_MC_GLOBAL(a) __PCC_IN6_MC_SCOPE(a, 0x0e)
#endif
