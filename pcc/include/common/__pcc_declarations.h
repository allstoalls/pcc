/* How a header of both languages declares functions of the C library. */
#ifndef __PCC_DECLARATIONS_H
#define __PCC_DECLARATIONS_H
#ifdef __cplusplus
#define __PCC_BEGIN_C extern "C" {
#define __PCC_END_C }
#else
#define __PCC_BEGIN_C
#define __PCC_END_C
#endif
/* glibc says of most functions that they do not throw, the macOS SDK does not. */
#if defined(__cplusplus) && !defined(__APPLE__)
#define __PCC_NOTHROW noexcept
#else
#define __PCC_NOTHROW
#endif
#endif
