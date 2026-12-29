// <sys/syscall.h>: the numbers of a few system calls, for syscall() of
// <unistd.h>. The names that are not here are diagnosed.
#ifndef _PCC_CXX_SYS_SYSCALL_H
#define _PCC_CXX_SYS_SYSCALL_H
#if defined(__APPLE__)
#define SYS_exit 1
#define SYS_read 3
#define SYS_write 4
#define SYS_close 6
#define SYS_getpid 20
#define SYS_gettid 286
#define SYS_thread_selfid 372
#elif defined(__linux__) && (defined(__x86_64__) || defined(__wasm64__))
#define SYS_read 0
#define SYS_write 1
#define SYS_close 3
#define SYS_getpid 39
#define SYS_exit 60
#define SYS_gettid 186
#define SYS_futex 202
#elif defined(__linux__) && defined(__aarch64__)
#define SYS_close 57
#define SYS_read 63
#define SYS_write 64
#define SYS_exit 93
#define SYS_futex 98
#define SYS_getpid 172
#define SYS_gettid 178
#else
#error "PCC C++ <sys/syscall.h> requires macOS arm64 or 64-bit Linux"
#endif
#endif
