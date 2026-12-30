/* <sys/file.h>: advisory locks on whole files. */
#ifndef _PCC_SYS_FILE_H
#define _PCC_SYS_FILE_H
#include <__pcc_declarations.h>
#include <fcntl.h>
#define LOCK_SH 1
#define LOCK_EX 2
#define LOCK_NB 4
#define LOCK_UN 8
__PCC_BEGIN_C
int flock(int __descriptor, int __operation) __PCC_NOTHROW;
__PCC_END_C
#endif
