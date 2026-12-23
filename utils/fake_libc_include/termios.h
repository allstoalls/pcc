#ifndef _FAKE_TERMIOS_H
#define _FAKE_TERMIOS_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__)
/* Linux libc ABI, not the smaller kernel TCGETS struct termios. */
#if !defined(__x86_64__) && !defined(__aarch64__)
#error termios.h: unsupported Linux target ABI
#endif

typedef unsigned int tcflag_t;
typedef unsigned char cc_t;
typedef unsigned int speed_t;

#define NCCS 32
struct termios {
    tcflag_t c_iflag;
    tcflag_t c_oflag;
    tcflag_t c_cflag;
    tcflag_t c_lflag;
    cc_t c_line;
    cc_t c_cc[NCCS];
    speed_t c_ispeed;
    speed_t c_ospeed;
};

#define VINTR 0
#define VQUIT 1
#define VERASE 2
#define VKILL 3
#define VEOF 4
#define VTIME 5
#define VMIN 6
#define VSWTC 7
#define VSTART 8
#define VSTOP 9
#define VSUSP 10
#define VEOL 11
#define VREPRINT 12
#define VDISCARD 13
#define VWERASE 14
#define VLNEXT 15
#define VEOL2 16

/* Terminal mode bits shared by the termio and termios interfaces. */
#define INPCK 0x0010
#define ISTRIP 0x0020
#define INLCR 0x0040
#define ICRNL 0x0100
#define IXON 0x0400
#define IXANY 0x0800
#define OPOST 0x0001
#define ONLCR 0x0004
#define CSIZE 0x0030
#define CS8 0x0030
#define ISIG 0x0001
#define ICANON 0x0002
#define ECHO 0x0008
#define ECHOCTL 0x0200
#define FLUSHO 0x1000

#define IGNBRK 0x0001
#define BRKINT 0x0002
#define IGNPAR 0x0004
#define PARMRK 0x0008
#define IGNCR 0x0080
#define IXOFF 0x1000
#define IMAXBEL 0x2000
#define IUTF8 0x4000
#define OLCUC 0x0002
#define OCRNL 0x0008
#define ONOCR 0x0010
#define ONLRET 0x0020
#define CS5 0x0000
#define CS6 0x0010
#define CS7 0x0020
#define CSTOPB 0x0040
#define CREAD 0x0080
#define PARENB 0x0100
#define PARODD 0x0200
#define HUPCL 0x0400
#define CLOCAL 0x0800
#define ECHOE 0x0010
#define ECHOK 0x0020
#define ECHONL 0x0040
#define NOFLSH 0x0080
#define TOSTOP 0x0100
#define ECHOPRT 0x0400
#define ECHOKE 0x0800
#define PENDIN 0x4000
#define IEXTEN 0x8000
#define B9600 13
#define B38400 15
#define B115200 0x1002

#define TCSANOW 0
#define TCSADRAIN 1
#define TCSAFLUSH 2
#define TCIFLUSH 0
#define TCOFLUSH 1
#define TCIOFLUSH 2
#define TCOOFF 0
#define TCOON 1
#define TCIOFF 2
#define TCION 3

#else
typedef unsigned int tcflag_t;
typedef unsigned char cc_t;
typedef unsigned long speed_t;

#ifndef NCCS
#define NCCS 20
#endif

struct termios {
    tcflag_t c_iflag;
    tcflag_t c_oflag;
    tcflag_t c_cflag;
    tcflag_t c_lflag;
    cc_t c_cc[NCCS];
    speed_t c_ispeed;
    speed_t c_ospeed;
};

#define VINTR 0
#define VQUIT 1
#define VERASE 2
#define VKILL 3
#define VEOF 4
#define VEOL 5
#define VEOL2 6
#define VWERASE 7
#define VREPRINT 8
#define VSUSP 9
#define VDSUSP 10
#define VSTART 11
#define VSTOP 12
#define VLNEXT 13
#define VDISCARD 14
#define VSTATUS 15
#define VMIN 16
#define VTIME 17

#ifndef _POSIX_VDISABLE
#define _POSIX_VDISABLE 0xff
#endif

#define ECHO 0x0008
#define TCSANOW 0
#define TCSADRAIN 1
#define TCOOFF 0
#define TCOON 1

#endif

int tcdrain(int fd);
int tcflow(int fd, int action);
int tcgetattr(int fd, struct termios *termios_p);
int tcsetattr(int fd, int optional_actions, const struct termios *termios_p);

#endif
