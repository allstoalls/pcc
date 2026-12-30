#ifndef _FAKE_SETJMP_H
#define _FAKE_SETJMP_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

/*
 * Keep jmp_buf as an opaque storage buffer instead of collapsing it to
 * a scalar. We only need enough size/alignment for codegen and runtime
 * interop with the host setjmp/longjmp implementation.
 */
/* Match platform jmp_buf size for correct struct layouts */
#if defined(__PCC_LINUX_GNU__) && defined(__x86_64__)
/* glibc LP64: machine state, saved-mask flag, and signal set = 200 B. */
typedef long jmp_buf[25];
typedef jmp_buf sigjmp_buf;
#elif defined(__PCC_LINUX_GNU__) && defined(__aarch64__)
/* glibc AArch64 LP64: machine state and saved mask = 312 B. */
typedef long jmp_buf[39];
typedef jmp_buf sigjmp_buf;
#elif defined(_WIN32)
/* _JBTYPE[_JBLEN] of the Windows C library: _JUMP_BUFFER, 256 bytes. */
typedef struct { _Alignas(16) unsigned long long _Part[2]; } _JBTYPE;
typedef _JBTYPE jmp_buf[16];
#elif defined(__aarch64__) || defined(__arm64__)
/* macOS arm64: int[(14+8+2)*2] = int[48] = 192 bytes */
typedef int jmp_buf[48];
typedef int sigjmp_buf[49];
#else
/* x86_64 / generic: conservative estimate */
typedef long jmp_buf[25];
typedef long sigjmp_buf[26];
#endif

int setjmp(jmp_buf env);
void longjmp(jmp_buf env, int val);
int _setjmp(jmp_buf env);
void _longjmp(jmp_buf env, int val);
#if defined(__PCC_LINUX_GNU__) && (defined(__x86_64__) || defined(__aarch64__))
/* glibc's API is a macro, not an exported sigsetjmp function. A wrapper
 * would capture the wrapper's frame rather than the caller's frame. */
int __sigsetjmp(sigjmp_buf env, int savemask);
#define sigsetjmp(env, savemask) __sigsetjmp((env), (savemask))
#else
#if !defined(_WIN32)
int sigsetjmp(sigjmp_buf env, int savemask);
#endif
#endif
#if !defined(_WIN32)
void siglongjmp(sigjmp_buf env, int val);
#endif

#endif
