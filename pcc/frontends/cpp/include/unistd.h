// Bounded owned POSIX/Linux interface: seek on the real signed 64-bit
// freestanding_linux_libc lseek export. Other POSIX functions remain absent.
#ifndef _PCC_CXX_LINUX_UNISTD_H
#define _PCC_CXX_LINUX_UNISTD_H
#include <sys/types.h>
#ifndef SEEK_SET
#define SEEK_SET 0
#endif
#ifndef SEEK_CUR
#define SEEK_CUR 1
#endif
#ifndef SEEK_END
#define SEEK_END 2
#endif
extern "C" off_t lseek(int, off_t, int);
#endif
