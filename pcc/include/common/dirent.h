/* The part of POSIX <dirent.h> that lists a directory, with the layout of
 * Darwin (64-bit inode numbers) and of 64-bit Linux. */
#ifndef _PCC_DIRENT_H
#define _PCC_DIRENT_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <dirent.h> has no C library directory ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/types.h>
struct dirent {
    ino_t d_ino;
#ifdef __APPLE__
    unsigned long d_seekoff;
    unsigned short d_reclen;
    unsigned short d_namlen;
    unsigned char d_type;
    char d_name[1024];
#else
    off_t d_off;
    unsigned short d_reclen;
    unsigned char d_type;
    char d_name[256];
#endif
};
struct __pcc_directory;
typedef struct __pcc_directory DIR;
#define DT_UNKNOWN 0
#define DT_FIFO 1
#define DT_CHR 2
#define DT_DIR 4
#define DT_BLK 6
#define DT_REG 8
#define DT_LNK 10
#define DT_SOCK 12
__PCC_BEGIN_C
DIR *opendir(const char *);
DIR *fdopendir(int);
struct dirent *readdir(DIR *);
void rewinddir(DIR *);
int closedir(DIR *);
int dirfd(DIR *);
int scandir(const char *, struct dirent ***, int (*)(const struct dirent *),
            int (*)(const struct dirent **, const struct dirent **));
int alphasort(const struct dirent **, const struct dirent **);
__PCC_END_C
#endif
