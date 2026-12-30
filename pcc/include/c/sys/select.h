#ifndef _FAKE_SYS_SELECT_H
#define _FAKE_SYS_SELECT_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"
#include <sys/time.h>
#include <time.h>

#if defined(__linux__) || defined(__APPLE__)
#define FD_SETSIZE 1024
#if defined(__APPLE__)
#define NFDBITS 32
#else
#define NFDBITS 64
#endif

typedef struct {
    fd_mask fds_bits[FD_SETSIZE / NFDBITS];
} fd_set;

#define __PCC_FD_WORD(fd, set) ((set)->fds_bits[(fd) / NFDBITS])
#define __PCC_FD_BIT(fd) ((fd_mask)(1UL << ((fd) % NFDBITS)))
#define FD_ZERO(set) \
    do { \
        fd_set *__pcc_set = (set); \
        int __pcc_word; \
        for (__pcc_word = 0; __pcc_word < FD_SETSIZE / NFDBITS; __pcc_word++) \
            __pcc_set->fds_bits[__pcc_word] = 0; \
    } while (0)
#define FD_SET(fd, set) ((void)(__PCC_FD_WORD(fd, set) |= __PCC_FD_BIT(fd)))
#define FD_CLR(fd, set) ((void)(__PCC_FD_WORD(fd, set) &= ~__PCC_FD_BIT(fd)))
#define FD_ISSET(fd, set) ((__PCC_FD_WORD(fd, set) & __PCC_FD_BIT(fd)) != 0)
#else
#ifndef FD_SETSIZE
#define FD_SETSIZE 32
#endif

typedef struct fd_set {
    int fds_bits[1];
} fd_set;

#define FD_ZERO(fdsetp) ((void)((fdsetp)->fds_bits[0] = 0))
#define FD_SET(fd, fdsetp) ((void)((fdsetp)->fds_bits[0] |= (1 << (fd))))
#define FD_CLR(fd, fdsetp) ((void)((fdsetp)->fds_bits[0] &= ~(1 << (fd))))
#define FD_ISSET(fd, fdsetp) (((fdsetp)->fds_bits[0] & (1 << (fd))) != 0)
#endif

int select(int nfds, fd_set *readfds, fd_set *writefds, fd_set *exceptfds, struct timeval *timeout);
int pselect(
    int nfds,
    fd_set *readfds,
    fd_set *writefds,
    fd_set *exceptfds,
    const struct timespec *timeout,
    const sigset_t *sigmask
);

#endif
