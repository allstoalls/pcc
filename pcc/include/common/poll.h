/* POSIX <poll.h>. */
#ifndef _PCC_POLL_H
#define _PCC_POLL_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <poll.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
#define POLLIN 0x1
#define POLLPRI 0x2
#define POLLOUT 0x4
#define POLLERR 0x8
#define POLLHUP 0x10
#define POLLNVAL 0x20
#define POLLRDNORM 0x40
#define POLLRDBAND 0x80
#ifdef __APPLE__
#define POLLWRNORM POLLOUT
#define POLLWRBAND 0x100
typedef unsigned int nfds_t;
#else
#define POLLWRNORM 0x100
#define POLLWRBAND 0x200
#define POLLMSG 0x400
#define POLLRDHUP 0x2000
typedef unsigned long nfds_t;
#endif
struct pollfd {
    int fd;
    short events;
    short revents;
};
__PCC_BEGIN_C
int poll(struct pollfd *, nfds_t, int);
__PCC_END_C
#endif
