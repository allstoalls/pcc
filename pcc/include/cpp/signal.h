// PCC-owned <signal.h>: C11 7.14 and the part of POSIX that installs and masks
// handlers, with the layout and the numbers of Darwin and of 64-bit Linux,
// which the owned Windows library shares.
// Every function is the target C library's.
#ifndef _PCC_CXX_SIGNAL_H
#define _PCC_CXX_SIGNAL_H
#include <sys/types.h>
#include <__pcc_pthread_t.h>
using sig_atomic_t = int;
using __pcc_signal_handler = void (*)(int);
#define SIG_DFL ((__pcc_signal_handler)0)
#define SIG_IGN ((__pcc_signal_handler)1)
#define SIG_ERR ((__pcc_signal_handler)-1)
#define SIGHUP 1
#define SIGINT 2
#define SIGQUIT 3
#define SIGILL 4
#define SIGTRAP 5
#define SIGABRT 6
#define SIGFPE 8
#define SIGKILL 9
#define SIGSEGV 11
#define SIGPIPE 13
#define SIGALRM 14
#define SIGTERM 15
#define SIGTTIN 21
#define SIGTTOU 22
#define SIGXCPU 24
#define SIGXFSZ 25
#define SIGVTALRM 26
#define SIGPROF 27
#define SIGWINCH 28
#if defined(__APPLE__)
#define SIGBUS 10
#define SIGSYS 12
#define SIGURG 16
#define SIGSTOP 17
#define SIGTSTP 18
#define SIGCONT 19
#define SIGCHLD 20
#define SIGIO 23
#define SIGUSR1 30
#define SIGUSR2 31
#define SA_ONSTACK 0x1
#define SA_RESTART 0x2
#define SA_RESETHAND 0x4
#define SA_NOCLDSTOP 0x8
#define SA_NODEFER 0x10
#define SA_NOCLDWAIT 0x20
#define SA_SIGINFO 0x40
#define SIG_BLOCK 1
#define SIG_UNBLOCK 2
#define SIG_SETMASK 3
#define SS_ONSTACK 0x1
#define SS_DISABLE 0x4
#define MINSIGSTKSZ 32768
#define SIGSTKSZ 131072
using sigset_t = unsigned int;
struct __darwin_sigaltstack {
    void *ss_sp;
    size_t ss_size;
    int ss_flags;
};
using stack_t = struct __darwin_sigaltstack;
union sigval {
    int sival_int;
    void *sival_ptr;
};
struct siginfo_t {
    int si_signo;
    int si_errno;
    int si_code;
    pid_t si_pid;
    uid_t si_uid;
    int si_status;
    void *si_addr;
    union sigval si_value;
    long si_band;
    unsigned long __pad[7];
};
struct sigaction {
    union {
        void (*__sa_handler)(int);
        void (*__sa_sigaction)(int, siginfo_t *, void *);
    } __sigaction_u;
    sigset_t sa_mask;
    int sa_flags;
};
#define sa_handler __sigaction_u.__sa_handler
#define sa_sigaction __sigaction_u.__sa_sigaction
#define _PCC_SIGNAL_NOEXCEPT
#elif defined(__linux__) && defined(__LP64__) || defined(_WIN32)
#define SIGBUS 7
#define SIGUSR1 10
#define SIGUSR2 12
#define SIGCHLD 17
#define SIGCONT 18
#define SIGSTOP 19
#define SIGTSTP 20
#define SIGURG 23
#define SIGIO 29
#define SIGSYS 31
#define SA_NOCLDSTOP 0x1
#define SA_NOCLDWAIT 0x2
#define SA_SIGINFO 0x4
#define SA_ONSTACK 0x08000000
#define SA_RESTART 0x10000000
#define SA_NODEFER 0x40000000
#define SA_RESETHAND 0x80000000
#define SIG_BLOCK 0
#define SIG_UNBLOCK 1
#define SIG_SETMASK 2
struct stack_t {
    void *ss_sp;
    int ss_flags;
    size_t ss_size;
};
struct sigset_t {
    unsigned long long __bits[16];
};
union sigval {
    int sival_int;
    void *sival_ptr;
};
struct siginfo_t {
    int si_signo;
    int si_errno;
    int si_code;
    int __pad;
    union {
        struct {
            pid_t __pid;
            uid_t __uid;
            union {
                int __status;
                union sigval __value;
            } __second;
        } __sender;
        void *__address;
        long __band;
        int __size[28];
    } __fields;
};
#define si_pid __fields.__sender.__pid
#define si_uid __fields.__sender.__uid
#define si_status __fields.__sender.__second.__status
#define si_value __fields.__sender.__second.__value
#define si_addr __fields.__address
#define si_band __fields.__band
struct sigaction {
    union {
        void (*__sa_handler)(int);
        void (*__sa_sigaction)(int, siginfo_t *, void *);
    } __sigaction_handler;
    sigset_t sa_mask;
    int sa_flags;
    void (*sa_restorer)();
};
#define sa_handler __sigaction_handler.__sa_handler
#define sa_sigaction __sigaction_handler.__sa_sigaction
#define _PCC_SIGNAL_NOEXCEPT noexcept
#else
#error owned C++ <signal.h> has no C library signal ABI for this target
#endif
extern "C" {
__pcc_signal_handler signal(int, __pcc_signal_handler) _PCC_SIGNAL_NOEXCEPT;
int raise(int) _PCC_SIGNAL_NOEXCEPT;
int kill(pid_t, int) _PCC_SIGNAL_NOEXCEPT;
int sigaction(int, const struct sigaction *, struct sigaction *) _PCC_SIGNAL_NOEXCEPT;
int sigemptyset(sigset_t *) _PCC_SIGNAL_NOEXCEPT;
int sigfillset(sigset_t *) _PCC_SIGNAL_NOEXCEPT;
int sigaddset(sigset_t *, int) _PCC_SIGNAL_NOEXCEPT;
int sigdelset(sigset_t *, int) _PCC_SIGNAL_NOEXCEPT;
int sigismember(const sigset_t *, int) _PCC_SIGNAL_NOEXCEPT;
int sigprocmask(int, const sigset_t *, sigset_t *) _PCC_SIGNAL_NOEXCEPT;
int pthread_sigmask(int, const sigset_t *, sigset_t *) _PCC_SIGNAL_NOEXCEPT;
#ifndef _WIN32
int pthread_kill(pthread_t, int) _PCC_SIGNAL_NOEXCEPT;
#endif
int sigpending(sigset_t *) _PCC_SIGNAL_NOEXCEPT;
#ifdef __APPLE__
int sigaltstack(const stack_t *, stack_t *);
#endif
}
#undef _PCC_SIGNAL_NOEXCEPT
#endif
