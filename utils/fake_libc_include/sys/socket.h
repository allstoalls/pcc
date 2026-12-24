#include "_fake_defines.h"
#include "_fake_typedefs.h"
#if defined(__linux__)
#include <sys/uio.h>
#endif

/* These constants become part of the generated object. Use the target ABI. */
#ifndef __PCC_FAKE_LIBC_SOCKET_DEFINED
#define __PCC_FAKE_LIBC_SOCKET_DEFINED

#define AF_UNSPEC 0
#define AF_INET 2
#define SOCK_STREAM 1
#define SOCK_DGRAM 2

#if defined(__linux__)
/* The asm-generic numbers, shared by x86-64 and AArch64. */
#define AF_UNIX 1
#define AF_LOCAL AF_UNIX
#define AF_INET6 10
#define PF_UNSPEC AF_UNSPEC
#define PF_UNIX AF_UNIX
#define PF_LOCAL AF_UNIX
#define PF_INET AF_INET
#define PF_INET6 AF_INET6
#define SOCK_RAW 3
#define SOCK_SEQPACKET 5
#define SOCK_NONBLOCK 0x800
#define SOCK_CLOEXEC 0x80000
#define SOL_SOCKET 1
#define SO_REUSEADDR 2
#define SO_TYPE 3
#define SO_ERROR 4
#define SO_DONTROUTE 5
#define SO_BROADCAST 6
#define SO_SNDBUF 7
#define SO_RCVBUF 8
#define SO_KEEPALIVE 9
#define SO_OOBINLINE 10
#define SO_LINGER 13
#define SO_REUSEPORT 15
#define SO_PEERCRED 17
#define SO_RCVLOWAT 18
#define SO_SNDLOWAT 19
#define SO_RCVTIMEO 20
#define SO_SNDTIMEO 21
#define SO_ACCEPTCONN 30
#define SO_PROTOCOL 38
#define SO_DOMAIN 39
#define SOMAXCONN 4096
#define MSG_OOB 0x01
#define MSG_PEEK 0x02
#define MSG_DONTROUTE 0x04
#define MSG_CTRUNC 0x08
#define MSG_TRUNC 0x20
#define MSG_DONTWAIT 0x40
#define MSG_EOR 0x80
#define MSG_WAITALL 0x100
#define MSG_NOSIGNAL 0x4000
#define SCM_RIGHTS 1
#else
#define AF_INET6 30
#define SOL_SOCKET 0xffff
#define SO_REUSEADDR 0x0004
#define SO_REUSEPORT 0x0200
#define SO_NOSIGPIPE 0x1022
/* py_asyncio_io.c reads it with getsockopt to complete a non-blocking
 * connect(); its absence blocked the pcc-C runtime archive build. */
#define SO_ERROR 0x1007
#endif

#if defined(__APPLE__)
#define SO_KEEPALIVE 0x0008
#define SO_TYPE 0x1008
#define SO_RCVBUF 0x1002
#define SO_RCVTIMEO 0x1006
#define SO_SNDTIMEO 0x1005
#define SOMAXCONN 128
#define MSG_PEEK 0x02
#define MSG_NOSIGNAL 0x80000
#endif

#define SHUT_RD 0
#define SHUT_WR 1
#define SHUT_RDWR 2

/* netdb.h includes sys/socket.h via the platform header chain; declare
 * ``struct sockaddr`` here as well in case sys/socket.h is included
 * without netdb.h. The matching ``addrinfo`` shape lives in netdb.h. */
#ifndef __PCC_FAKE_LIBC_SOCKADDR_DEFINED
#define __PCC_FAKE_LIBC_SOCKADDR_DEFINED
typedef unsigned int socklen_t;
struct sockaddr {
    unsigned short sa_family;
    char sa_data[14];
};
#endif

/* 128 bytes, 8-byte aligned, used as a generic address buffer (e.g.
 * py_asyncio_io.c accept/getpeername). Darwin records start with their length. */
#ifndef __PCC_FAKE_LIBC_SOCKADDR_STORAGE_DEFINED
#define __PCC_FAKE_LIBC_SOCKADDR_STORAGE_DEFINED
#if defined(__linux__)
typedef unsigned short sa_family_t;
struct sockaddr_storage {
    sa_family_t ss_family;
    char __ss_pad[118];
    unsigned long __ss_align;
};

struct linger {
    int l_onoff;
    int l_linger;
};

struct msghdr {
    void *msg_name;
    socklen_t msg_namelen;
    struct iovec *msg_iov;
    size_t msg_iovlen;
    void *msg_control;
    size_t msg_controllen;
    int msg_flags;
};

struct cmsghdr {
    size_t cmsg_len;
    int cmsg_level;
    int cmsg_type;
};

int socket(int family, int type, int protocol);
int bind(int fd, const struct sockaddr *address, socklen_t length);
int listen(int fd, int backlog);
int accept(int fd, struct sockaddr *address, socklen_t *length);
int connect(int fd, const struct sockaddr *address, socklen_t length);
int shutdown(int fd, int how);
int getsockname(int fd, struct sockaddr *address, socklen_t *length);
int getpeername(int fd, struct sockaddr *address, socklen_t *length);
int getsockopt(int fd, int level, int option, void *value, socklen_t *length);
int setsockopt(int fd, int level, int option, const void *value, socklen_t length);
ssize_t send(int fd, const void *data, size_t size, int flags);
ssize_t recv(int fd, void *data, size_t size, int flags);
#else
struct sockaddr_storage {
    __uint8_t ss_len;
    __uint8_t ss_family;
    char      __ss_pad1[6];
    long long __ss_align;
    char      __ss_pad2[112];
};
#endif
#endif

int socket(int domain, int type, int protocol);
int connect(int fd, const struct sockaddr *addr, socklen_t addrlen);
ssize_t send(int fd, const void *buf, size_t len, int flags);
ssize_t recv(int fd, void *buf, size_t len, int flags);

#endif
