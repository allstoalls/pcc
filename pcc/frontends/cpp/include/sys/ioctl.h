// <sys/ioctl.h>: the requests for descriptors and the size of a terminal.
#ifndef _PCC_CXX_SYS_IOCTL_H
#define _PCC_CXX_SYS_IOCTL_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/ioctl.h> has no C library ABI for this target
#endif
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
#ifdef __APPLE__
#define FIOCLEX 0x20006601UL
#define FIONCLEX 0x20006602UL
#define FIONREAD 0x4004667fUL
#define FIONBIO 0x8004667eUL
#define FIOASYNC 0x8004667dUL
#define TIOCGWINSZ 0x40087468UL
#define TIOCSWINSZ 0x80087467UL
#else
#define FIOCLEX 0x5451
#define FIONCLEX 0x5450
#define FIONREAD 0x541b
#define FIONBIO 0x5421
#define FIOASYNC 0x5452
#define TIOCGWINSZ 0x5413
#define TIOCSWINSZ 0x5414
#endif
struct winsize {
    unsigned short ws_row;
    unsigned short ws_col;
    unsigned short ws_xpixel;
    unsigned short ws_ypixel;
};
extern "C" int ioctl(int, unsigned long, ...) _PCC_LIBC_NOEXCEPT;
#undef _PCC_LIBC_NOEXCEPT
#endif
