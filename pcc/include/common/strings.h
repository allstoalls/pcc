/* POSIX <strings.h>. */
#ifndef _PCC_STRINGS_H
#define _PCC_STRINGS_H
#include <__pcc_declarations.h>
#include <stddef.h>
__PCC_BEGIN_C
int strcasecmp(const char *, const char *) __PCC_NOTHROW;
int strncasecmp(const char *, const char *, size_t) __PCC_NOTHROW;
int bcmp(const void *, const void *, size_t) __PCC_NOTHROW;
void bcopy(const void *, void *, size_t) __PCC_NOTHROW;
void bzero(void *, size_t) __PCC_NOTHROW;
#ifdef __cplusplus
inline int ffs(int value) __PCC_NOTHROW { return value == 0 ? 0 : __builtin_ctz(value) + 1; }
#endif
__PCC_END_C
#ifndef __cplusplus
#include <string.h>
char *index(const char *, int);
char *rindex(const char *, int);
#endif
#endif
