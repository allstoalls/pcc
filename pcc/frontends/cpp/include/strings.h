// POSIX <strings.h>.
#ifndef _PCC_CXX_STRINGS_H
#define _PCC_CXX_STRINGS_H
#include <stddef.h>
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
extern "C" {
int strcasecmp(const char *, const char *) _PCC_LIBC_NOEXCEPT;
int strncasecmp(const char *, const char *, size_t) _PCC_LIBC_NOEXCEPT;
int bcmp(const void *, const void *, size_t) _PCC_LIBC_NOEXCEPT;
void bcopy(const void *, void *, size_t) _PCC_LIBC_NOEXCEPT;
void bzero(void *, size_t) _PCC_LIBC_NOEXCEPT;
inline int ffs(int value) _PCC_LIBC_NOEXCEPT { return value == 0 ? 0 : __builtin_ctz(value) + 1; }
}
#undef _PCC_LIBC_NOEXCEPT
#endif
