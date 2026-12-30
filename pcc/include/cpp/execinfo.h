// <execinfo.h> of macOS and Linux with glibc. Frames of functions without a frame record are left out.
#ifndef _PCC_CXX_EXECINFO_H
#define _PCC_CXX_EXECINFO_H
extern "C" {
int backtrace(void **, int);
char **backtrace_symbols(void *const *, int);
void backtrace_symbols_fd(void *const *, int, int);
}
#endif
