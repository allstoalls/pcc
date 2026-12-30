/* <execinfo.h> of macOS and Linux with glibc. Frames of functions without a frame record are left out. */
#ifndef _PCC_EXECINFO_H
#define _PCC_EXECINFO_H
#include <__pcc_declarations.h>
/* A C program for Linux links the owned library, which does not have them. */
#if defined(__cplusplus) || defined(__APPLE__)
__PCC_BEGIN_C
int backtrace(void **, int);
char **backtrace_symbols(void *const *, int);
void backtrace_symbols_fd(void *const *, int, int);
__PCC_END_C
#endif
#endif
