// The part of POSIX <dirent.h> that lists a directory, with the layout of
// Darwin (64-bit inode numbers) and of 64-bit Linux.
#ifndef _PCC_CXX_DIRENT_H
#define _PCC_CXX_DIRENT_H
#include <sys/types.h>
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <dirent.h> has no C library directory ABI for this target
#endif
struct dirent {
    unsigned long d_ino;
#ifdef __APPLE__
    unsigned long d_seekoff;
    unsigned short d_reclen;
    unsigned short d_namlen;
    unsigned char d_type;
    char d_name[1024];
#else
    long d_off;
    unsigned short d_reclen;
    unsigned char d_type;
    char d_name[256];
#endif
};
struct __pcc_directory;
using DIR = __pcc_directory;
#define DT_UNKNOWN 0
#define DT_FIFO 1
#define DT_CHR 2
#define DT_DIR 4
#define DT_BLK 6
#define DT_REG 8
#define DT_LNK 10
#define DT_SOCK 12
extern "C" {
DIR *opendir(const char *);
dirent *readdir(DIR *);
void rewinddir(DIR *);
int closedir(DIR *);
int dirfd(DIR *);
}
#endif
