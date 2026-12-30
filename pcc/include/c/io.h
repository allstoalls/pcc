#ifndef _FAKE_IO_H
#define _FAKE_IO_H

#if !defined(_WIN32)
#error "the owned io.h declarations require a Windows target"
#endif

#include "_fake_typedefs.h"

/* Windows CRT declarations, not POSIX aliases. In particular _read and
 * _write take a 32-bit unsigned count and return a signed 32-bit int;
 * _lseeki64 has a signed 64-bit offset and return value on LLP64. */
int _open(const char *path, int oflag, ...);
int _wopen(const wchar_t *path, int oflag, ...);
int _read(int fd, void *buf, unsigned int count);
int _write(int fd, const void *buf, unsigned int count);
int _close(int fd);
long long _lseeki64(int fd, long long offset, int origin);
int _isatty(int fd);
int _fileno(FILE *stream);

#endif
