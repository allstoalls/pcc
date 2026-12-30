#include "_fake_defines.h"
#include "_fake_typedefs.h"
#if defined(__linux__)
#include <netinet/in.h>
#endif

#ifndef __PCC_FAKE_LIBC_ADDRINFO_DEFINED
#define __PCC_FAKE_LIBC_ADDRINFO_DEFINED

#ifndef AI_PASSIVE
#define AI_PASSIVE 0x00000001
#endif
#if defined(__APPLE__)
#define AI_NUMERICHOST 0x00000004
#define AI_ADDRCONFIG 0x00000400
#define NI_NUMERICHOST 0x00000002
#define NI_NUMERICSERV 0x00000008
#define NI_MAXHOST 1025
#define NI_MAXSERV 32
extern int h_errno;
struct hostent {
    char *h_name;
    char **h_aliases;
    int h_addrtype;
    int h_length;
    char **h_addr_list;
};
struct servent {
    char *s_name;
    char **s_aliases;
    int s_port;
    char *s_proto;
};
struct hostent *gethostbyname(const char *);
struct servent *getservbyname(const char *, const char *);
const char *gai_strerror(int);
#endif

#if defined(__linux__)
#define AI_CANONNAME 0x0002
#define AI_NUMERICHOST 0x0004
#define AI_V4MAPPED 0x0008
#define AI_ALL 0x0010
#define AI_ADDRCONFIG 0x0020
#define AI_NUMERICSERV 0x0400
#define NI_NUMERICHOST 1
#define NI_NUMERICSERV 2
#define NI_NOFQDN 4
#define NI_NAMEREQD 8
#define NI_DGRAM 16
#define NI_MAXHOST 1025
#define NI_MAXSERV 32
#define EAI_BADFLAGS (-1)
#define EAI_NONAME (-2)
#define EAI_AGAIN (-3)
#define EAI_FAIL (-4)
#define EAI_FAMILY (-6)
#define EAI_SOCKTYPE (-7)
#define EAI_SERVICE (-8)
#define EAI_MEMORY (-10)
#define EAI_SYSTEM (-11)
#define EAI_OVERFLOW (-12)
#else
typedef unsigned int socklen_t;

struct sockaddr {
    unsigned short sa_family;
    char sa_data[14];
};
#endif

struct addrinfo {
    int ai_flags;
    int ai_family;
    int ai_socktype;
    int ai_protocol;
    socklen_t ai_addrlen;
#if defined(__linux__)
    struct sockaddr *ai_addr;
    char *ai_canonname;
#else
    char *ai_canonname;
    struct sockaddr *ai_addr;
#endif
    struct addrinfo *ai_next;
};

int getaddrinfo(const char *node, const char *service,
                const struct addrinfo *hints, struct addrinfo **res);
void freeaddrinfo(struct addrinfo *res);

#endif
