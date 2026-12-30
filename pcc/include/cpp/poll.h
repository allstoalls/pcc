// POSIX <poll.h>.
#ifndef _PCC_CXX_POLL_H
#define _PCC_CXX_POLL_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <poll.h> has no C library ABI for this target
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
#else
#define POLLWRNORM 0x100
#define POLLWRBAND 0x200
#define POLLRDHUP 0x2000
#endif
#ifdef __APPLE__
using nfds_t = unsigned int;
#else
using nfds_t = unsigned long;
#endif
struct pollfd {
    int fd;
    short events;
    short revents;
};
extern "C" int poll(struct pollfd *, nfds_t, int);
#endif
