/* POSIX <dlfcn.h> with dladdr, for macOS and Linux. */
#ifndef _PCC_DLFCN_H
#define _PCC_DLFCN_H
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
#define RTLD_LAZY 1
#define RTLD_NOW 2
#if defined(__linux__)
#define RTLD_LOCAL 0
#define RTLD_GLOBAL 256
#define RTLD_NOLOAD 4
#define RTLD_DEEPBIND 8
#define RTLD_NODELETE 4096
#define RTLD_DEFAULT ((void *)0)
#define RTLD_NEXT ((void *)-1)
#elif defined(__APPLE__) || !defined(__cplusplus)
#define RTLD_LOCAL 4
#define RTLD_GLOBAL 8
#define RTLD_NOLOAD 16
#define RTLD_NODELETE 128
#define RTLD_DEFAULT ((void *)-2)
#define RTLD_NEXT ((void *)-1)
#else
#error "pcc: this platform has no <dlfcn.h>"
#endif
/* Mangled names contain the tag, which macOS has. */
#ifdef __APPLE__
typedef struct dl_info {
#else
typedef struct {
#endif
    const char *dli_fname;
    void *dli_fbase;
    const char *dli_sname;
    void *dli_saddr;
} Dl_info;
__PCC_BEGIN_C
void *dlopen(const char *, int);
void *dlsym(void *, const char *);
int dlclose(void *);
char *dlerror(void);
int dladdr(const void *, Dl_info *);
__PCC_END_C
#endif
