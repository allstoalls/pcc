/* The sets of descriptors of <sys/select.h>. <sys/types.h> gives them too, as on macOS and with glibc. */
#ifndef _PCC_FD_SET_H
#define _PCC_FD_SET_H
#if defined(__APPLE__)
typedef int __pcc_fd_mask;
/* macOS lets a program choose the size before the first use. */
#ifndef FD_SETSIZE
#define FD_SETSIZE 1024
#endif
#define NFDBITS 32
#else
typedef long __pcc_fd_mask;
#define FD_SETSIZE 1024
#define NFDBITS 64
#endif

typedef struct fd_set {
    __pcc_fd_mask fds_bits[FD_SETSIZE / NFDBITS];
} fd_set;

#define __PCC_FD_WORD(fd, set) ((set)->fds_bits[(fd) / NFDBITS])
#define __PCC_FD_BIT(fd) ((__pcc_fd_mask)(1UL << ((fd) % NFDBITS)))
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
#endif
