// POSIX <sys/socket.h> with the layouts and numbers of macOS arm64 and 64-bit Linux.
// The functions are those of the C library.
#ifndef _PCC_CXX_SYS_SOCKET_H
#define _PCC_CXX_SYS_SOCKET_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/socket.h> has no C library ABI for this target
#endif
#include <sys/types.h>
#include <sys/uio.h>
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
#define AF_UNSPEC 0
#define AF_UNIX 1
#define AF_LOCAL AF_UNIX
#define AF_INET 2
#define PF_UNSPEC AF_UNSPEC
#define PF_UNIX AF_UNIX
#define PF_LOCAL AF_LOCAL
#define PF_INET AF_INET
#define PF_INET6 AF_INET6
#define SOCK_STREAM 1
#define SOCK_DGRAM 2
#define SOCK_RAW 3
#define SOCK_SEQPACKET 5
#define MSG_OOB 0x1
#define MSG_PEEK 0x2
#define MSG_DONTROUTE 0x4
#define SCM_RIGHTS 1
#define SHUT_RD 0
#define SHUT_WR 1
#define SHUT_RDWR 2
#ifdef __APPLE__
#define AF_INET6 30
#define SOL_SOCKET 0xffff
#define SO_DEBUG 0x0001
#define SO_ACCEPTCONN 0x0002
#define SO_REUSEADDR 0x0004
#define SO_KEEPALIVE 0x0008
#define SO_DONTROUTE 0x0010
#define SO_BROADCAST 0x0020
#define SO_LINGER 0x0080
#define SO_OOBINLINE 0x0100
#define SO_REUSEPORT 0x0200
#define SO_TIMESTAMP 0x0400
#define SO_SNDBUF 0x1001
#define SO_RCVBUF 0x1002
#define SO_SNDLOWAT 0x1003
#define SO_RCVLOWAT 0x1004
#define SO_SNDTIMEO 0x1005
#define SO_RCVTIMEO 0x1006
#define SO_ERROR 0x1007
#define SO_TYPE 0x1008
#define SO_NREAD 0x1020
#define SO_NOSIGPIPE 0x1022
#define SO_NWRITE 0x1024
#define SO_LINGER_SEC 0x1080
#define SOMAXCONN 128
#define MSG_EOR 0x8
#define MSG_TRUNC 0x10
#define MSG_CTRUNC 0x20
#define MSG_WAITALL 0x40
#define MSG_DONTWAIT 0x80
#define MSG_NOSIGNAL 0x80000
#else
#define AF_INET6 10
#define SOCK_NONBLOCK 0x800
#define SOCK_CLOEXEC 0x80000
#define SOL_SOCKET 1
#define SO_DEBUG 1
#define SO_ACCEPTCONN 30
#define SO_REUSEADDR 2
#define SO_KEEPALIVE 9
#define SO_DONTROUTE 5
#define SO_BROADCAST 6
#define SO_LINGER 13
#define SO_OOBINLINE 10
#define SO_REUSEPORT 15
#define SO_TIMESTAMP 29
#define SO_SNDBUF 7
#define SO_RCVBUF 8
#define SO_SNDLOWAT 19
#define SO_RCVLOWAT 18
#define SO_SNDTIMEO 21
#define SO_RCVTIMEO 20
#define SO_ERROR 4
#define SO_TYPE 3
#define SO_PEERCRED 17
#define SO_TIMESTAMPING 37
#define SO_PROTOCOL 38
#define SO_DOMAIN 39
#define SO_ZEROCOPY 60
#define SCM_TIMESTAMPING SO_TIMESTAMPING
#define SOMAXCONN 4096
#define MSG_EOR 0x80
#define MSG_TRUNC 0x20
#define MSG_CTRUNC 0x8
#define MSG_WAITALL 0x100
#define MSG_DONTWAIT 0x40
#define MSG_NOSIGNAL 0x4000
#define MSG_ERRQUEUE 0x2000
#define MSG_MORE 0x8000
#define MSG_ZEROCOPY 0x4000000
#define MSG_CMSG_CLOEXEC 0x40000000
#endif
using socklen_t = unsigned int;
#ifdef __APPLE__
using sa_family_t = unsigned char;
struct sockaddr {
    unsigned char sa_len;
    sa_family_t sa_family;
    char sa_data[14];
};
struct sockaddr_storage {
    unsigned char ss_len;
    sa_family_t ss_family;
    char __ss_pad1[6];
    long long __ss_align;
    char __ss_pad2[112];
};
struct msghdr {
    void *msg_name;
    socklen_t msg_namelen;
    struct iovec *msg_iov;
    int msg_iovlen;
    void *msg_control;
    socklen_t msg_controllen;
    int msg_flags;
};
struct cmsghdr {
    socklen_t cmsg_len;
    int cmsg_level;
    int cmsg_type;
};
#define __PCC_CMSG_ALIGN(n) (((n) + 3) & ~(size_t)3)
#else
using sa_family_t = unsigned short;
struct sockaddr {
    sa_family_t sa_family;
    char sa_data[14];
};
struct sockaddr_storage {
    sa_family_t ss_family;
    char __ss_padding[118];
    unsigned long __ss_align;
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
struct ucred {
    pid_t pid;
    uid_t uid;
    gid_t gid;
};
#define __PCC_CMSG_ALIGN(n) (((n) + 7) & ~(size_t)7)
#endif
struct linger {
    int l_onoff;
    int l_linger;
};
#define CMSG_LEN(n) (__PCC_CMSG_ALIGN(sizeof(struct cmsghdr)) + (n))
#define CMSG_SPACE(n) (__PCC_CMSG_ALIGN(sizeof(struct cmsghdr)) + __PCC_CMSG_ALIGN(n))
#define CMSG_DATA(c) ((unsigned char *)(c) + __PCC_CMSG_ALIGN(sizeof(struct cmsghdr)))
#define CMSG_FIRSTHDR(m) ((m)->msg_controllen >= sizeof(struct cmsghdr) ? (struct cmsghdr *)(m)->msg_control : (struct cmsghdr *)0)
#define CMSG_NXTHDR(m, c) __pcc_next_cmsghdr((m), (c))
inline struct cmsghdr *__pcc_next_cmsghdr(const struct msghdr *message, const struct cmsghdr *item) {
    if (item == nullptr) return CMSG_FIRSTHDR(message);
    unsigned char *next = (unsigned char *)item + __PCC_CMSG_ALIGN(item->cmsg_len);
    unsigned char *end = (unsigned char *)message->msg_control + message->msg_controllen;
    return item->cmsg_len < sizeof(struct cmsghdr) || next + sizeof(struct cmsghdr) > end ? nullptr : (struct cmsghdr *)next;
}
extern "C" {
int socket(int, int, int) _PCC_LIBC_NOEXCEPT;
int socketpair(int, int, int, int *) _PCC_LIBC_NOEXCEPT;
int bind(int, const struct sockaddr *, socklen_t) _PCC_LIBC_NOEXCEPT;
int listen(int, int) _PCC_LIBC_NOEXCEPT;
int accept(int, struct sockaddr *, socklen_t *);
int connect(int, const struct sockaddr *, socklen_t);
int shutdown(int, int) _PCC_LIBC_NOEXCEPT;
int getsockname(int, struct sockaddr *, socklen_t *) _PCC_LIBC_NOEXCEPT;
int getpeername(int, struct sockaddr *, socklen_t *) _PCC_LIBC_NOEXCEPT;
int getsockopt(int, int, int, void *, socklen_t *) _PCC_LIBC_NOEXCEPT;
int setsockopt(int, int, int, const void *, socklen_t) _PCC_LIBC_NOEXCEPT;
ssize_t send(int, const void *, size_t, int);
ssize_t sendto(int, const void *, size_t, int, const struct sockaddr *, socklen_t);
ssize_t sendmsg(int, const struct msghdr *, int);
ssize_t recv(int, void *, size_t, int);
ssize_t recvfrom(int, void *, size_t, int, struct sockaddr *, socklen_t *);
ssize_t recvmsg(int, struct msghdr *, int);
#ifdef __linux__
int accept4(int, struct sockaddr *, socklen_t *, int);
#endif
}
#undef _PCC_LIBC_NOEXCEPT
#endif
