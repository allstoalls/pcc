/* <setjmp.h>: nonlocal jumps. A buffer has the size and alignment of the target's C library. */
#ifndef _PCC_SETJMP_H
#define _PCC_SETJMP_H
#include <__pcc_declarations.h>
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <setjmp.h> has no C library ABI for this target
#endif
#ifdef __cplusplus
#define __PCC_NORETURN [[noreturn]]
#else
#define __PCC_NORETURN
#endif
#if defined(__cplusplus) && defined(__linux__) || defined(__PCC_LINUX_GNU__)
/* glibc's machine state, the flag of the saved mask and the signal set. */
struct __jmp_buf_tag {
#if defined(__x86_64__)
    long __state[8];
#else
    unsigned long long __state[22];
#endif
    int __mask_was_saved;
    unsigned long __saved_mask[16];
};
typedef struct __jmp_buf_tag jmp_buf[1];
typedef struct __jmp_buf_tag sigjmp_buf[1];
#elif defined(_WIN32)
/* _JBTYPE[_JBLEN] of the Windows C library: _JUMP_BUFFER, 256 bytes. */
typedef struct { _Alignas(16) unsigned long long _Part[2]; } _JBTYPE;
typedef _JBTYPE jmp_buf[16];
#elif defined(__aarch64__) || defined(__arm64__)
/* macOS arm64: int[(14 + 8 + 2) * 2]. */
typedef int jmp_buf[48];
typedef int sigjmp_buf[49];
#else
typedef long jmp_buf[25];
typedef long sigjmp_buf[26];
#endif
__PCC_BEGIN_C
int setjmp(jmp_buf) __PCC_NOTHROW;
int _setjmp(jmp_buf) __PCC_NOTHROW;
__PCC_NORETURN void longjmp(jmp_buf, int) __PCC_NOTHROW;
__PCC_NORETURN void _longjmp(jmp_buf, int) __PCC_NOTHROW;
#if defined(__cplusplus) && defined(__linux__) || defined(__PCC_LINUX_GNU__)
/* glibc has a macro instead of a sigsetjmp function: a wrapper would save its own frame. */
int __sigsetjmp(sigjmp_buf, int) __PCC_NOTHROW;
#define sigsetjmp(env, savemask) __sigsetjmp((env), (savemask))
#elif !defined(_WIN32)
int sigsetjmp(sigjmp_buf, int);
#endif
#ifndef _WIN32
__PCC_NORETURN void siglongjmp(sigjmp_buf, int) __PCC_NOTHROW;
#endif
__PCC_END_C
#undef __PCC_NORETURN
#ifdef __cplusplus
#define setjmp(env) setjmp(env) /* [csetjmp.syn]: setjmp is a macro. */
#endif
#endif
