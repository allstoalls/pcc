// <sys/sysctl.h> of macOS: values of the kernel by number and by name.
#ifndef _PCC_SYS_SYSCTL_H
#define _PCC_SYS_SYSCTL_H
#include <__pcc_declarations.h>
#include <sys/types.h>
#define CTL_KERN 1
#define CTL_HW 6
#define KERN_OSRELEASE 2
#define KERN_PROC 14
#define KERN_PROC_PID 1
#define HW_NCPU 3
#define HW_PAGESIZE 7
#define HW_MEMSIZE 24
__PCC_BEGIN_C
int sysctl(int *, unsigned int, void *, size_t *, void *, size_t);
int sysctlbyname(const char *, void *, size_t *, void *, size_t);
__PCC_END_C
#endif
