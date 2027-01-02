#include "_fake_defines.h"
#include "_fake_typedefs.h"

/* C11 Annex K bounded-clear support types. Declared locally (not in
 * _fake_typedefs.h) so string.h stays self-contained for secure-clear tests. */
#ifndef __rsize_t_defined
#define __rsize_t_defined
typedef size_t rsize_t;
#endif
#ifndef __errno_t_defined
#define __errno_t_defined
typedef int errno_t;
#endif

void *memset(void *s, int c, size_t n);
void *memcpy(void *dest, const void *src, size_t n);
void *memmove(void *dest, const void *src, size_t n);
void *memccpy(void *restrict dest, const void *restrict src, int c, size_t n);
char *strncat(char *restrict dst, const char *restrict src, size_t n);
int strcmp(const char *s1, const char *s2);
/* Secret-clearing / sensitive-data scrub APIs (CWE-14): the compiler lowers
 * these to volatile llvm.memset operations so dead-store elimination cannot
 * remove the fill of a buffer that is about to die. memset_s is bounded by
 * smax and reports a non-zero errno_t on n > smax. */
void explicit_bzero(void *s, size_t n);
errno_t memset_s(void *s, rsize_t smax, int c, rsize_t n);
char *strdup(const char *text);
char *strndup(const char *text, size_t count);
size_t strnlen(const char *text, size_t count);
size_t strxfrm(char *restrict target, const char *restrict source, size_t count);
char *stpcpy(char *restrict target, const char *restrict source);
char *stpncpy(char *restrict target, const char *restrict source, size_t count);
char *strsep(char **restrict rest, const char *restrict separators);
char *strtok_r(char *restrict text, const char *restrict separators, char **restrict rest);
char *strcasestr(const char *text, const char *part);
void *memmem(const void *data, size_t size, const void *part, size_t part_size);
#if defined(__APPLE__)
int strerror_r(int number, char *buffer, size_t size);
#else
char *strerror_r(int number, char *buffer, size_t size);
#endif
