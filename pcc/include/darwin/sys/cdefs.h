/* <sys/cdefs.h> of macOS: the macros that its own headers and sources from BSD use. */
#ifndef _PCC_SYS_CDEFS_H
#define _PCC_SYS_CDEFS_H
#ifdef __cplusplus
#define __BEGIN_DECLS extern "C" {
#define __END_DECLS }
#else
#define __BEGIN_DECLS
#define __END_DECLS
#endif
#define __P(protos) protos
#define __CONCAT(x, y) x##y
#define __STRING(x) #x
#define __dead2 __attribute__((__noreturn__))
#define __pure2 __attribute__((__const__))
#define __unused __attribute__((__unused__))
#define __used __attribute__((__used__))
#define __deprecated __attribute__((__deprecated__))
#define __deprecated_msg(text) __attribute__((__deprecated__(text)))
#define __printflike(format, first) __attribute__((__format__(__printf__, format, first)))
#define __scanflike(format, first) __attribute__((__format__(__scanf__, format, first)))
#endif
