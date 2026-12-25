// POSIX <dlfcn.h> with dladdr, for macOS and Linux.
#ifndef _PCC_CXX_DLFCN_H
#define _PCC_CXX_DLFCN_H
#define RTLD_LAZY 1
#define RTLD_NOW 2
#if defined(__APPLE__)
#define RTLD_LOCAL 4
#define RTLD_GLOBAL 8
#define RTLD_NOLOAD 16
#define RTLD_NODELETE 128
#define RTLD_DEFAULT (reinterpret_cast<void *>(-2))
#define RTLD_NEXT (reinterpret_cast<void *>(-1))
#elif defined(__linux__)
#define RTLD_LOCAL 0
#define RTLD_GLOBAL 256
#define RTLD_NOLOAD 4
#define RTLD_NODELETE 4096
#define RTLD_DEFAULT (static_cast<void *>(0))
#define RTLD_NEXT (reinterpret_cast<void *>(-1))
#else
#error "pcc: this platform has no <dlfcn.h>"
#endif
// Mangled names contain the tag, which macOS has.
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
extern "C" {
void *dlopen(const char *, int);
void *dlsym(void *, const char *);
int dlclose(void *);
char *dlerror();
int dladdr(const void *, Dl_info *);
}
#endif
