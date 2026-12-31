/* C11 5.2.4.2.1 and POSIX <limits.h>. Widths and the sign of plain char follow the
 * target's predefines, never the host. Each macro has its type after promotion.
 * MB_LEN_MAX is a capacity, not a statement about locales. */
#ifndef _PCC_LIMITS_H
#define _PCC_LIMITS_H
#ifndef __cplusplus
#include <sys/types.h>
#endif
#define CHAR_BIT __CHAR_BIT__
#define SCHAR_MAX __SCHAR_MAX__
#define SCHAR_MIN (-SCHAR_MAX - 1)
#define UCHAR_MAX (2 * SCHAR_MAX + 1)
#ifdef __CHAR_UNSIGNED__
#define CHAR_MIN 0
#define CHAR_MAX UCHAR_MAX
#else
#define CHAR_MIN SCHAR_MIN
#define CHAR_MAX SCHAR_MAX
#endif
#define MB_LEN_MAX 16
#define SHRT_MAX __SHRT_MAX__
#define SHRT_MIN (-SHRT_MAX - 1)
#define USHRT_MAX (2 * SHRT_MAX + 1)
#define INT_MAX __INT_MAX__
#define INT_MIN (-INT_MAX - 1)
#define UINT_MAX (2U * INT_MAX + 1U)
#define LONG_MAX __LONG_MAX__
#define LONG_MIN (-LONG_MAX - 1L)
#define ULONG_MAX (2UL * LONG_MAX + 1UL)
#define LLONG_MAX __LONG_LONG_MAX__
#define LLONG_MIN (-LLONG_MAX - 1LL)
#define ULLONG_MAX (2ULL * LLONG_MAX + 1ULL)
#define SSIZE_MAX __PTRDIFF_MAX__
/* The X/Open widths. Windows does not have them. */
#ifndef _WIN32
#define WORD_BIT (__SIZEOF_INT__ * __CHAR_BIT__)
#define LONG_BIT (__SIZEOF_LONG__ * __CHAR_BIT__)
#endif
/* Fixed limits of the kernel, and the C library's for names and lines. */
#if defined(__linux__)
#define NGROUPS_MAX 65536
#define NAME_MAX 255
#define PATH_MAX 4096
#define PIPE_BUF 4096
#define IOV_MAX 1024
#define HOST_NAME_MAX 64
#ifdef __aarch64__
#define PTHREAD_STACK_MIN 131072
#else
#define PTHREAD_STACK_MIN 16384
#endif
#define LOGIN_NAME_MAX 256
#define LINE_MAX 2048
#elif defined(__APPLE__)
#define NGROUPS_MAX 16
#define NAME_MAX 255
#define PATH_MAX 1024
#define PIPE_BUF 512
#ifdef __aarch64__
#define PTHREAD_STACK_MIN 16384
#else
#define PTHREAD_STACK_MIN 8192
#endif
#define IOV_MAX 1024
#define LINE_MAX 2048
#endif
#ifndef __cplusplus
#ifndef MB_CUR_MAX
#define MB_CUR_MAX 16
#endif
#endif
#endif
