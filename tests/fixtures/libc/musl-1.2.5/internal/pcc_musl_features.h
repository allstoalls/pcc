/* pcc local shim for musl's src/internal/features.h.
 *
 * musl marks internal symbols with `hidden` (an ELF visibility attribute).
 * pcc's C frontend has no visibility attribute, and these vendored objects
 * are archived (not exported through a dylib), so the qualifier is a no-op.
 */
#ifndef PCC_VENDOR_MUSL_FEATURES_H
#define PCC_VENDOR_MUSL_FEATURES_H
#undef errno
/* The fake libc's `extern int errno` would add a fresh libc import, so use
 * the function that owns errno on each platform. */
#ifdef __linux__
int *__errno_location(void);
#define errno (*__errno_location())
#else
int *__error(void);
#define errno (*__error())
#endif

#define hidden
#define weak
#define weak_alias(old, new) extern __typeof(old) new
#endif
