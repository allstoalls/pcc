// POSIX <sys/mman.h> for macOS arm64 and 64-bit Linux, with madvise.
#ifndef _PCC_CXX_SYS_MMAN_H
#define _PCC_CXX_SYS_MMAN_H
#include <sys/types.h>
#define PROT_NONE 0
#define PROT_READ 1
#define PROT_WRITE 2
#define PROT_EXEC 4
#define MAP_SHARED 1
#define MAP_PRIVATE 2
#define MAP_FIXED 0x10
#define MAP_FILE 0
#define MAP_FAILED (reinterpret_cast<void *>(-1))
#define MADV_NORMAL 0
#define MADV_RANDOM 1
#define MADV_SEQUENTIAL 2
#define MADV_WILLNEED 3
#define MADV_DONTNEED 4
#define MS_ASYNC 1
#define MS_INVALIDATE 2
#if defined(__APPLE__)
#define MAP_NORESERVE 0x40
#define MAP_ANON 0x1000
#define MADV_FREE 5
#define MS_SYNC 0x10
#else
#define MAP_ANON 0x20
#define MAP_NORESERVE 0x4000
#define MAP_POPULATE 0x8000
#define MADV_FREE 8
#define MADV_HUGEPAGE 14
#define MADV_NOHUGEPAGE 15
#define MS_SYNC 4
#endif
#define MAP_ANONYMOUS MAP_ANON
extern "C" {
void *mmap(void *, size_t, int, int, int, off_t);
int munmap(void *, size_t);
int mprotect(void *, size_t, int);
int msync(void *, size_t, int);
int madvise(void *, size_t, int);
}
#endif
