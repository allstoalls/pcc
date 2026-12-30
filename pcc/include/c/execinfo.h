#ifndef _FAKE_EXECINFO_H
#define _FAKE_EXECINFO_H

/* Declared only where the platform C library provides the functions. */
#ifdef __APPLE__
int backtrace(void **buffer, int size);
char **backtrace_symbols(void *const *buffer, int size);
void backtrace_symbols_fd(void *const *buffer, int size, int descriptor);
#endif

#endif
