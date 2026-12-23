#ifndef _FAKE_SYS_IOCTL_H
#define _FAKE_SYS_IOCTL_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))
/* Linux asm-generic legacy terminal ioctl ABI (also used by x86-64). */
#define NCC 8
struct termio {
    unsigned short c_iflag;
    unsigned short c_oflag;
    unsigned short c_cflag;
    unsigned short c_lflag;
    unsigned char c_line;
    unsigned char c_cc[NCC];
};

#define TCGETA 0x5405
#define TCSETA 0x5406
#define TCSETAW 0x5407
#define TCSETAF 0x5408
#define TCXONC 0x540a

#define TCGETS 0x5401
#define TCSETS 0x5402
#define TIOCSCTTY 0x540e
#define TIOCGPGRP 0x540f
#define TIOCSPGRP 0x5410
#define TIOCGWINSZ 0x5413
#define TIOCSWINSZ 0x5414
#define FIONREAD 0x541b
#define FIONBIO 0x5421
#define FIONCLEX 0x5450
#define FIOCLEX 0x5451

struct winsize {
    unsigned short ws_row;
    unsigned short ws_col;
    unsigned short ws_xpixel;
    unsigned short ws_ypixel;
};
#endif

int ioctl(int fd, unsigned long request, ...);

#endif
