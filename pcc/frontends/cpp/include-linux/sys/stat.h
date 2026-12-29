// Bounded owned Linux <sys/stat.h> for C++17: the kernel's own LP64 record, the
// mode bits and the calls that take a path or a descriptor.
#ifndef _PCC_CXX_LINUX_SYS_STAT_H
#define _PCC_CXX_LINUX_SYS_STAT_H
#include <sys/types.h>
#include <time.h>
using dev_t = unsigned long;
using ino_t = unsigned long;
using mode_t = unsigned int;
using uid_t = unsigned int;
using gid_t = unsigned int;
using blkcnt_t = long;
#if defined(__x86_64__) || defined(__wasm64__)
using nlink_t = unsigned long;
using blksize_t = long;
#else
using nlink_t = unsigned int;
using blksize_t = int;
#endif
struct stat {
    dev_t st_dev;
    ino_t st_ino;
#if defined(__x86_64__) || defined(__wasm64__)
    nlink_t st_nlink;
    mode_t st_mode;
    uid_t st_uid;
    gid_t st_gid;
    int __pad0;
    dev_t st_rdev;
#else
    mode_t st_mode;
    nlink_t st_nlink;
    uid_t st_uid;
    gid_t st_gid;
    dev_t st_rdev;
    dev_t __pad1;
#endif
    off_t st_size;
    blksize_t st_blksize;
#if !defined(__x86_64__) && !defined(__wasm64__)
    int __pad2;
#endif
    blkcnt_t st_blocks;
    timespec st_atim;
    timespec st_mtim;
    timespec st_ctim;
#if defined(__x86_64__) || defined(__wasm64__)
    long __reserved[3];
#else
    int __reserved[2];
#endif
};
#define st_atime st_atim.tv_sec
#define st_mtime st_mtim.tv_sec
#define st_ctime st_ctim.tv_sec
#define S_IFMT 0170000
#define S_IFIFO 0010000
#define S_IFCHR 0020000
#define S_IFDIR 0040000
#define S_IFBLK 0060000
#define S_IFREG 0100000
#define S_IFLNK 0120000
#define S_IFSOCK 0140000
#define S_ISUID 0004000
#define S_ISGID 0002000
#define S_ISVTX 0001000
#define S_IRWXU 0000700
#define S_IRUSR 0000400
#define S_IWUSR 0000200
#define S_IXUSR 0000100
#define S_IRWXG 0000070
#define S_IRGRP 0000040
#define S_IWGRP 0000020
#define S_IXGRP 0000010
#define S_IRWXO 0000007
#define S_IROTH 0000004
#define S_IWOTH 0000002
#define S_IXOTH 0000001
#define S_ISBLK(mode) (((mode) & S_IFMT) == S_IFBLK)
#define S_ISCHR(mode) (((mode) & S_IFMT) == S_IFCHR)
#define S_ISDIR(mode) (((mode) & S_IFMT) == S_IFDIR)
#define S_ISFIFO(mode) (((mode) & S_IFMT) == S_IFIFO)
#define S_ISREG(mode) (((mode) & S_IFMT) == S_IFREG)
#define S_ISLNK(mode) (((mode) & S_IFMT) == S_IFLNK)
#define S_ISSOCK(mode) (((mode) & S_IFMT) == S_IFSOCK)
extern "C" int stat(const char*, struct stat*);
extern "C" int lstat(const char*, struct stat*);
extern "C" int fstat(int, struct stat*);
extern "C" int chmod(const char*, mode_t);
extern "C" int fchmod(int, mode_t);
extern "C" int mkdir(const char*, mode_t);
extern "C" mode_t umask(mode_t);
#endif
