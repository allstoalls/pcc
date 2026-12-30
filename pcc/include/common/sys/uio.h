/* POSIX <sys/uio.h>: vectored reads and writes. */
#ifndef _PCC_SYS_UIO_H
#define _PCC_SYS_UIO_H
#include <__pcc_declarations.h>
#include <sys/types.h>
#ifdef __linux__
#define UIO_MAXIOV 1024
#endif
struct iovec {
    void *iov_base;
    size_t iov_len;
};
__PCC_BEGIN_C
ssize_t readv(int, const struct iovec *, int);
ssize_t writev(int, const struct iovec *, int);
__PCC_END_C
#endif
