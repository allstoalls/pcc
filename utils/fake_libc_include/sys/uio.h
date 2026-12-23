#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__)
#ifndef _FAKE_SYS_UIO_H
#define _FAKE_SYS_UIO_H
#define UIO_MAXIOV 1024

struct iovec {
    void *iov_base;
    size_t iov_len;
};
#endif
#endif
