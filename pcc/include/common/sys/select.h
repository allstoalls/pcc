/* POSIX <sys/select.h>: sets of descriptors. */
#ifndef _PCC_SYS_SELECT_H
#define _PCC_SYS_SELECT_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/select.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/time.h>
#include <time.h>
#ifdef __cplusplus
#include <signal.h>
#ifdef __APPLE__
typedef int fd_mask;
#else
typedef long fd_mask;
#endif
#endif

#if defined(__linux__) || defined(__APPLE__)
#include <__pcc_fd_set.h>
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

__PCC_BEGIN_C
int select(int, fd_set *, fd_set *, fd_set *, struct timeval *);
int pselect(int, fd_set *, fd_set *, fd_set *, const struct timespec *, const sigset_t *);
__PCC_END_C

#endif
