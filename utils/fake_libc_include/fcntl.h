#ifndef _FAKE_FCNTL_H
#define _FAKE_FCNTL_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__)
/* The asm-generic numbers. AArch64 exchanges the bits of O_DIRECT,
 * O_DIRECTORY and O_NOFOLLOW. */
#define O_ACCMODE 3
#define O_APPEND 0x400
#define O_NONBLOCK 0x800
#define O_NOCTTY 0x100
#define O_DSYNC 0x1000
#define O_ASYNC 0x2000
#define O_NOATIME 0x40000
#define O_PATH 0x200000
#define O_SYNC 0x101000
#define O_RSYNC O_SYNC
#if defined(__aarch64__)
#define O_DIRECT 0x10000
#define O_DIRECTORY 0x4000
#define O_NOFOLLOW 0x8000
#else
#define O_DIRECT 0x4000
#define O_DIRECTORY 0x10000
#define O_NOFOLLOW 0x20000
#endif
#define O_TMPFILE (0x400000 | O_DIRECTORY)
#define F_GETLK 5
#define F_SETLK 6
#define F_SETLKW 7
#define F_SETOWN 8
#define F_GETOWN 9
#define F_SETSIG 10
#define F_GETSIG 11
#define F_SETLEASE 1024
#define F_GETLEASE 1025
#define F_NOTIFY 1026
#define F_DUPFD_CLOEXEC 1030
#define F_SETPIPE_SZ 1031
#define F_GETPIPE_SZ 1032
#define F_ADD_SEALS 1033
#define F_GET_SEALS 1034
#define F_RDLCK 0
#define F_WRLCK 1
#define AT_FDCWD (-100)
#define AT_SYMLINK_NOFOLLOW 0x100
#define AT_EACCESS 0x200
#define AT_REMOVEDIR 0x200
#define AT_SYMLINK_FOLLOW 0x400
#define AT_EMPTY_PATH 0x1000
#endif

#ifndef O_RDONLY
#define O_RDONLY 0
#endif

#ifndef O_WRONLY
#define O_WRONLY 1
#endif

#ifndef O_RDWR
#define O_RDWR 2
#endif

#ifndef O_APPEND
#define O_APPEND 8
#endif

#ifndef O_CREAT
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define O_CREAT 512
#else
#define O_CREAT 64
#endif
#endif

#ifndef O_TRUNC
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define O_TRUNC 1024
#else
#define O_TRUNC 512
#endif
#endif

#ifndef O_EXCL
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define O_EXCL 2048
#else
#define O_EXCL 128
#endif
#endif

#ifndef O_CLOEXEC
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define O_CLOEXEC 0x1000000
#else
#define O_CLOEXEC 0x80000
#endif
#endif

#if !defined(O_BINARY) && !defined(__linux__)
#define O_BINARY 0
#endif

#ifndef O_NONBLOCK
#define O_NONBLOCK 4
#endif

#ifndef O_NDELAY
#define O_NDELAY O_NONBLOCK
#endif

#ifndef O_NOFOLLOW
#define O_NOFOLLOW 0
#endif

#ifndef O_LARGEFILE
#define O_LARGEFILE 0
#endif

#ifndef F_DUPFD
#define F_DUPFD 0
#endif

#ifndef F_GETFD
#define F_GETFD 1
#endif

#ifndef F_SETFD
#define F_SETFD 2
#endif

#ifndef F_GETFL
#define F_GETFL 3
#endif

#ifndef F_SETFL
#define F_SETFL 4
#endif

#ifndef F_GETLK
#define F_GETLK 7
#endif

#ifndef F_SETLK
#define F_SETLK 8
#endif

#ifndef F_SETLKW
#define F_SETLKW 9
#endif

#if !defined(F_FULLFSYNC) && !defined(__linux__)
#define F_FULLFSYNC 51
#endif

#ifndef FD_CLOEXEC
#define FD_CLOEXEC 1
#endif

#ifndef F_RDLCK
#define F_RDLCK 1
#endif

#ifndef F_UNLCK
#define F_UNLCK 2
#endif

#ifndef F_WRLCK
#define F_WRLCK 3
#endif

#if defined(__linux__)
struct flock {
    short l_type;
    short l_whence;
    off_t l_start;
    off_t l_len;
    pid_t l_pid;
};
#else
struct flock {
    off_t l_start;
    off_t l_len;
    pid_t l_pid;
    short l_type;
    short l_whence;
};
#endif

int open(const char *path, int oflag, ...);
int fcntl(int fd, int cmd, ...);

#endif
