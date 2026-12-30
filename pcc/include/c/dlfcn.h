#ifndef _FAKE_DLFCN_H
#define _FAKE_DLFCN_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__)
#define RTLD_LOCAL 0
#define RTLD_NOLOAD 4
#define RTLD_DEEPBIND 8
#define RTLD_GLOBAL 0x100
#define RTLD_NODELETE 0x1000
#endif

#ifndef RTLD_LAZY
#define RTLD_LAZY 1
#endif
#ifndef RTLD_NOW
#define RTLD_NOW 2
#endif
#ifndef RTLD_LOCAL
#define RTLD_LOCAL 4
#endif
#ifndef RTLD_GLOBAL
#define RTLD_GLOBAL 8
#endif

void *dlopen(const char *path, int mode);
int dlclose(void *handle);
void *dlsym(void *handle, const char *symbol);
char *dlerror(void);

#if defined(__APPLE__) || defined(__linux__)
typedef struct {
    const char *dli_fname;
    void *dli_fbase;
    const char *dli_sname;
    void *dli_saddr;
} Dl_info;
#endif
#ifdef __APPLE__
int dladdr(const void *address, Dl_info *info);
#endif

#endif
