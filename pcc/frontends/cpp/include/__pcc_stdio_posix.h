// PCC-owned POSIX additions to <stdio.h>. Every supported C library also
// declares them through <cstdio>, and programs rely on that.
#ifndef _PCC_CXX_STDIO_POSIX
#define _PCC_CXX_STDIO_POSIX
extern "C" {
FILE* fdopen(int, const char*);
int fileno(FILE*);
}
#if __SIZEOF_LONG__ == 8 && (defined(__linux__) || (defined(__APPLE__) && defined(__aarch64__)))
#include <sys/types.h>
// long has the 64 bits of off_t here, so these are the standard functions.
extern "C" inline int fseeko(FILE* __file, off_t __offset, int __whence) {
    return ::fseek(__file, static_cast<long>(__offset), __whence);
}
extern "C" inline off_t ftello(FILE* __file) { return ::ftell(__file); }
#endif
#endif
