#include "_fake_defines.h"
#include "_fake_typedefs.h"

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

typedef unsigned int socklen_t;

struct sockaddr {
    unsigned short sa_family;
    char sa_data[14];
};

struct addrinfo {
    int ai_flags;
    int ai_family;
    int ai_socktype;
    int ai_protocol;
    socklen_t ai_addrlen;
    char *ai_canonname;
    struct sockaddr *ai_addr;
    struct addrinfo *ai_next;
};

int getaddrinfo(const char *node, const char *service,
                const struct addrinfo *hints, struct addrinfo **res);
void freeaddrinfo(struct addrinfo *res);

#endif
