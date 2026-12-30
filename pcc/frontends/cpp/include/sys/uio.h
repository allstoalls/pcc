// POSIX <sys/uio.h>: vectored reads and writes.
#ifndef _PCC_CXX_SYS_UIO_H
#define _PCC_CXX_SYS_UIO_H
#include <sys/types.h>
#ifdef __linux__
#define UIO_MAXIOV 1024
#endif
struct iovec {
    void *iov_base;
    size_t iov_len;
};
extern "C" {
ssize_t readv(int, const struct iovec *, int);
ssize_t writev(int, const struct iovec *, int);
}
#endif
