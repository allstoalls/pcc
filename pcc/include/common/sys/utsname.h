/* POSIX <sys/utsname.h>: the name of the running system. */
#ifndef _PCC_SYS_UTSNAME_H
#define _PCC_SYS_UTSNAME_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/utsname.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
#ifdef __APPLE__
#define __PCC_UTSNAME_LENGTH 256
#else
#define __PCC_UTSNAME_LENGTH 65
#endif
struct utsname {
    char sysname[__PCC_UTSNAME_LENGTH];
    char nodename[__PCC_UTSNAME_LENGTH];
    char release[__PCC_UTSNAME_LENGTH];
    char version[__PCC_UTSNAME_LENGTH];
    char machine[__PCC_UTSNAME_LENGTH];
#ifdef __linux__
    char domainname[__PCC_UTSNAME_LENGTH];
#endif
};
__PCC_BEGIN_C
int uname(struct utsname *) __PCC_NOTHROW;
__PCC_END_C
#endif
