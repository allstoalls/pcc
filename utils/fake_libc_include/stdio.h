#ifndef _FAKE_STDIO_H
#define _FAKE_STDIO_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

/* setvbuf modes (C11 7.21.1p3); the values match glibc, musl and Darwin. */
#define _IOFBF 0
#define _IOLBF 1
#define _IONBF 2

#ifdef __APPLE__
extern FILE *__stdinp;
extern FILE *__stdoutp;
extern FILE *__stderrp;
#define stdin __stdinp
#define stdout __stdoutp
#define stderr __stderrp
#elif defined(_WIN32)
/* As Microsoft's library gives them, so that a program links with either. */
FILE *__acrt_iob_func(unsigned index);
#define stdin __acrt_iob_func(0)
#define stdout __acrt_iob_func(1)
#define stderr __acrt_iob_func(2)
#else
extern FILE *stdin;
extern FILE *stdout;
extern FILE *stderr;
#endif

int getc_unlocked(FILE *stream);
void flockfile(FILE *stream);
void funlockfile(FILE *stream);
int printf(const char *restrict format, ...);
int fprintf(FILE *restrict stream, const char *restrict format, ...);
int vprintf(const char *restrict format, va_list ap);
int vfprintf(FILE *restrict stream, const char *restrict format, va_list ap);
int vsprintf(char *restrict buffer, const char *restrict format, va_list ap);
int vsnprintf(char *restrict buffer, size_t size, const char *restrict format,
              va_list ap);
int fflush(FILE *stream);
int fileno(FILE *stream);
int fseeko(FILE *stream, off_t offset, int whence);
off_t ftello(FILE *stream);
FILE *fdopen(int descriptor, const char *mode);
FILE *tmpfile(void);
FILE *freopen(const char *restrict, const char *restrict, FILE *restrict);
char *tmpnam(char *);
FILE *popen(const char *command, const char *mode);
int pclose(FILE *stream);
FILE *open_memstream(char **bufp, size_t *sizep);

#if defined(__linux__)
int fgetpos(FILE *restrict stream, fpos_t *restrict position);
int fsetpos(FILE *stream, const fpos_t *position);
void setbuf(FILE *restrict stream, char *restrict buffer);
int vscanf(const char *restrict format, va_list ap);
int vfscanf(FILE *restrict stream, const char *restrict format, va_list ap);
int vsscanf(const char *restrict text, const char *restrict format, va_list ap);
ssize_t getdelim(char **restrict line, size_t *restrict capacity, int delimiter, FILE *restrict stream);
int dprintf(int descriptor, const char *restrict format, ...);
#endif

#endif
