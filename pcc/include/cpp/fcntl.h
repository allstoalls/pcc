// POSIX <fcntl.h> for macOS arm64 and 64-bit Linux: open, creat and fcntl.
// Record locks need struct flock, which is not provided.
#ifndef _PCC_CXX_FCNTL_H
#define _PCC_CXX_FCNTL_H
#include <sys/types.h>
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_ACCMODE 3
#if defined(__APPLE__)
#define O_NONBLOCK 0x4
#define O_APPEND 0x8
#define O_SYNC 0x80
#define O_NOFOLLOW 0x100
#define O_CREAT 0x200
#define O_TRUNC 0x400
#define O_EXCL 0x800
#define O_NOCTTY 0x20000
#define O_DIRECTORY 0x100000
#define O_CLOEXEC 0x1000000
#define F_DUPFD_CLOEXEC 67
#define AT_FDCWD (-2)
#else
#define O_CREAT 0100
#define O_EXCL 0200
#define O_NOCTTY 0400
#define O_TRUNC 01000
#define O_APPEND 02000
#define O_NONBLOCK 04000
#if defined(__aarch64__)
#define O_DIRECTORY 040000
#define O_NOFOLLOW 0100000
#else
#define O_DIRECTORY 0200000
#define O_NOFOLLOW 0400000
#endif
#define O_CLOEXEC 02000000
#define O_SYNC 04010000
#define F_DUPFD_CLOEXEC 1030
#define AT_FDCWD (-100)
#endif
#define F_DUPFD 0
#define F_GETFD 1
#define F_SETFD 2
#define F_GETFL 3
#define F_SETFL 4
#define FD_CLOEXEC 1
extern "C" {
int open(const char *, int, ...);
int creat(const char *, mode_t);
int fcntl(int, int, ...);
}
#endif
