#ifndef _FAKE_DLFCN_H
#define _FAKE_DLFCN_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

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

#ifdef __APPLE__
typedef struct {
    const char *dli_fname;
    void *dli_fbase;
    const char *dli_sname;
    void *dli_saddr;
} Dl_info;
int dladdr(const void *address, Dl_info *info);
#endif

#endif
