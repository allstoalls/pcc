// <sys/sysctl.h> of macOS: values of the kernel by number and by name.
#ifndef _PCC_SYS_SYSCTL_H
#define _PCC_SYS_SYSCTL_H
#include <__pcc_declarations.h>
#include <sys/types.h>
#define CTL_KERN 1
#define CTL_VM 2
#define CTL_VFS 3
#define CTL_NET 4
#define CTL_HW 6
#define CTL_MACHDEP 7
#define KERN_OSTYPE 1
#define KERN_OSRELEASE 2
#define KERN_VERSION 4
#define KERN_MAXPROC 6
#define KERN_MAXFILES 7
#define KERN_ARGMAX 8
#define KERN_HOSTNAME 10
#define KERN_PROC 14
#define KERN_PROC_PID 1
#define KERN_BOOTTIME 21
#define KERN_MAXFILESPERPROC 29
#define KERN_PROCARGS2 49
#define VM_LOADAVG 2
#define HW_MACHINE 1
#define HW_MODEL 2
#define HW_NCPU 3
#define HW_PAGESIZE 7
#define HW_MEMSIZE 24
struct loadavg {
    unsigned int ldavg[3];
    long fscale;
};
__PCC_BEGIN_C
int sysctl(int *, unsigned int, void *, size_t *, void *, size_t);
int sysctlbyname(const char *, void *, size_t *, void *, size_t);
__PCC_END_C
#endif
