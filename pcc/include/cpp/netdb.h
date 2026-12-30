// POSIX <netdb.h>: names of hosts and services.
#ifndef _PCC_CXX_NETDB_H
#define _PCC_CXX_NETDB_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <netdb.h> has no C library ABI for this target
#endif
#include <netinet/in.h>
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
#define AI_PASSIVE 0x1
#define AI_CANONNAME 0x2
#define AI_NUMERICHOST 0x4
#define NI_MAXHOST 1025
#define NI_MAXSERV 32
#define HOST_NOT_FOUND 1
#define TRY_AGAIN 2
#define NO_RECOVERY 3
#define NO_DATA 4
#define NO_ADDRESS NO_DATA
#ifdef __APPLE__
#define AI_NUMERICSERV 0x1000
#define AI_ALL 0x100
#define AI_V4MAPPED 0x800
#define AI_ADDRCONFIG 0x400
#define NI_NOFQDN 0x1
#define NI_NUMERICHOST 0x2
#define NI_NAMEREQD 0x4
#define NI_NUMERICSERV 0x8
#define NI_DGRAM 0x10
#define EAI_AGAIN 2
#define EAI_BADFLAGS 3
#define EAI_FAIL 4
#define EAI_FAMILY 5
#define EAI_MEMORY 6
#define EAI_NODATA 7
#define EAI_NONAME 8
#define EAI_SERVICE 9
#define EAI_SOCKTYPE 10
#define EAI_SYSTEM 11
#define EAI_OVERFLOW 14
#else
#define AI_NUMERICSERV 0x400
#define AI_ALL 0x10
#define AI_V4MAPPED 0x8
#define AI_ADDRCONFIG 0x20
#define NI_NOFQDN 4
#define NI_NUMERICHOST 1
#define NI_NAMEREQD 8
#define NI_NUMERICSERV 2
#define NI_DGRAM 16
#define EAI_AGAIN -3
#define EAI_BADFLAGS -1
#define EAI_FAIL -4
#define EAI_FAMILY -6
#define EAI_MEMORY -10
#define EAI_NODATA -5
#define EAI_NONAME -2
#define EAI_SERVICE -8
#define EAI_SOCKTYPE -7
#define EAI_SYSTEM -11
#define EAI_OVERFLOW -12
#endif
struct hostent {
    char *h_name;
    char **h_aliases;
    int h_addrtype;
    int h_length;
    char **h_addr_list;
};
#define h_addr h_addr_list[0]
struct servent {
    char *s_name;
    char **s_aliases;
    int s_port;
    char *s_proto;
};
struct addrinfo {
    int ai_flags;
    int ai_family;
    int ai_socktype;
    int ai_protocol;
    socklen_t ai_addrlen;
#ifdef __APPLE__
    char *ai_canonname;
    struct sockaddr *ai_addr;
#else
    struct sockaddr *ai_addr;
    char *ai_canonname;
#endif
    struct addrinfo *ai_next;
};
extern "C" {
#ifdef __APPLE__
extern int h_errno;
int getnameinfo(const struct sockaddr *, socklen_t, char *, socklen_t, char *, socklen_t, int);
#else
int *__h_errno_location() noexcept;
#define h_errno (*__h_errno_location())
int getnameinfo(const struct sockaddr *, socklen_t, char *, socklen_t, char *, socklen_t, int);
#endif
int getaddrinfo(const char *, const char *, const struct addrinfo *, struct addrinfo **);
void freeaddrinfo(struct addrinfo *) _PCC_LIBC_NOEXCEPT;
const char *gai_strerror(int) _PCC_LIBC_NOEXCEPT;
struct hostent *gethostbyname(const char *);
struct hostent *gethostbyaddr(const void *, socklen_t, int);
struct servent *getservbyname(const char *, const char *);
struct servent *getservbyport(int, const char *);
}
#undef _PCC_LIBC_NOEXCEPT
#endif
