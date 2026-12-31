/* <sys/ioctl.h>: the requests for descriptors and the size of a terminal. */
#ifndef _PCC_SYS_IOCTL_H
#define _PCC_SYS_IOCTL_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/ioctl.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#ifndef __cplusplus
#include <sys/types.h>
#endif
#ifdef __APPLE__
#define FIOCLEX 0x20006601UL
#define FIONCLEX 0x20006602UL
#define FIONREAD 0x4004667fUL
#define FIONBIO 0x8004667eUL
#define FIOASYNC 0x8004667dUL
#define TIOCGWINSZ 0x40087468UL
#define TIOCSWINSZ 0x80087467UL
#define TIOCSCTTY 0x20007461UL
#define TIOCNOTTY 0x20007471UL
#define TIOCGPGRP 0x40047477UL
#define TIOCSPGRP 0x80047476UL
#define TIOCOUTQ 0x40047473UL
#define TIOCSTI 0x80017472UL
#define TIOCPTYGNAME 0x40807453UL
#else
#define FIOCLEX 0x5451
#define FIONCLEX 0x5450
#define FIONREAD 0x541b
#define FIONBIO 0x5421
#define FIOASYNC 0x5452
#define TIOCGWINSZ 0x5413
#define TIOCSWINSZ 0x5414
#define TIOCSCTTY 0x540e
#define TIOCGPGRP 0x540f
#define TIOCSPGRP 0x5410
#define TCGETS 0x5401
#define TCSETS 0x5402
#endif
#ifdef __linux__
/* The older terminal records of the kernel, the same on x86-64 and AArch64. */
#define TCGETA 0x5405
#define TCSETA 0x5406
#define TCSETAW 0x5407
#define TCSETAF 0x5408
#define TCXONC 0x540a
#define NCC 8
struct termio {
    unsigned short c_iflag;
    unsigned short c_oflag;
    unsigned short c_cflag;
    unsigned short c_lflag;
    unsigned char c_line;
    unsigned char c_cc[NCC];
};
#endif
struct winsize {
    unsigned short ws_row;
    unsigned short ws_col;
    unsigned short ws_xpixel;
    unsigned short ws_ypixel;
};
__PCC_BEGIN_C
int ioctl(int, unsigned long, ...) __PCC_NOTHROW;
__PCC_END_C
#endif
