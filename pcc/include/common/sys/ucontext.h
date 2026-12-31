/* <sys/ucontext.h>: what a signal handler gets as its third argument. */
#ifndef _PCC_SYS_UCONTEXT_H
#define _PCC_SYS_UCONTEXT_H
#include <signal.h>
#include <stddef.h>
#if defined(__APPLE__) && defined(__aarch64__)
struct __darwin_arm_exception_state64 {
    unsigned long long __far;
    unsigned int __esr;
    unsigned int __exception;
};
struct __darwin_arm_thread_state64 {
    unsigned long long __x[29];
    unsigned long long __fp;
    unsigned long long __lr;
    unsigned long long __sp;
    unsigned long long __pc;
    unsigned int __cpsr;
    unsigned int __pad;
};
struct __darwin_arm_neon_state64 {
    unsigned __int128 __v[32];
    unsigned int __fpsr;
    unsigned int __fpcr;
};
struct __darwin_mcontext64 {
    struct __darwin_arm_exception_state64 __es;
    struct __darwin_arm_thread_state64 __ss;
    struct __darwin_arm_neon_state64 __ns;
};
typedef struct __darwin_mcontext64 *mcontext_t;
struct __darwin_ucontext {
    int uc_onstack;
    sigset_t uc_sigmask;
    stack_t uc_stack;
    struct __darwin_ucontext *uc_link;
    size_t uc_mcsize;
    struct __darwin_mcontext64 *uc_mcontext;
#ifdef _XOPEN_SOURCE
    struct __darwin_mcontext64 __mcontext_data;
#endif
};
typedef struct __darwin_ucontext ucontext_t;
#define __darwin_arm_thread_state64_get_pc(state) ((state).__pc)
#define __darwin_arm_thread_state64_get_lr(state) ((state).__lr)
#define __darwin_arm_thread_state64_get_sp(state) ((state).__sp)
#define __darwin_arm_thread_state64_get_fp(state) ((state).__fp)
#elif defined(__linux__) && defined(__x86_64__) && defined(__LP64__)
typedef long long greg_t;
typedef greg_t gregset_t[23];
enum {
    REG_R8, REG_R9, REG_R10, REG_R11, REG_R12, REG_R13, REG_R14, REG_R15, REG_RDI, REG_RSI, REG_RBP, REG_RBX,
    REG_RDX, REG_RAX, REG_RCX, REG_RSP, REG_RIP, REG_EFL, REG_CSGSFS, REG_ERR, REG_TRAPNO, REG_OLDMASK, REG_CR2
};
struct _libc_fpxreg {
    unsigned short significand[4];
    unsigned short exponent;
    unsigned short __reserved[3];
};
struct _libc_xmmreg {
    unsigned int element[4];
};
struct _libc_fpstate {
    unsigned short cwd, swd, ftw, fop;
    unsigned long long rip, rdp;
    unsigned int mxcsr, mxcr_mask;
    struct _libc_fpxreg _st[8];
    struct _libc_xmmreg _xmm[16];
    unsigned int __reserved[24];
};
typedef struct _libc_fpstate *fpregset_t;
typedef struct {
    gregset_t gregs;
    fpregset_t fpregs;
    unsigned long long __reserved[8];
} mcontext_t;
typedef struct ucontext_t {
    unsigned long uc_flags;
    struct ucontext_t *uc_link;
    stack_t uc_stack;
    mcontext_t uc_mcontext;
    sigset_t uc_sigmask;
    struct _libc_fpstate __fpregs_mem;
    unsigned long long __ssp[4];
} ucontext_t;
#elif defined(__linux__) && defined(__aarch64__) && defined(__LP64__)
typedef struct {
    unsigned long long fault_address;
    unsigned long long regs[31];
    unsigned long long sp;
    unsigned long long pc;
    unsigned long long pstate;
#ifdef __cplusplus
    alignas(16) unsigned char __reserved[4096];
#else
    _Alignas(16) unsigned char __reserved[4096];
#endif
} mcontext_t;
typedef struct ucontext_t {
    unsigned long uc_flags;
    struct ucontext_t *uc_link;
    stack_t uc_stack;
    sigset_t uc_sigmask;
    mcontext_t uc_mcontext;
} ucontext_t;
#else
#error owned <sys/ucontext.h> has no context layout for this target
#endif
#endif
