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
/* Darwin, whose mode words have the size of a pointer. */
typedef unsigned long tcflag_t;
typedef unsigned char cc_t;
typedef unsigned long speed_t;

#define NCCS 20
struct termios {
    tcflag_t c_iflag;
    tcflag_t c_oflag;
    tcflag_t c_cflag;
    tcflag_t c_lflag;
    cc_t c_cc[NCCS];
    speed_t c_ispeed;
    speed_t c_ospeed;
};

#define VEOF 0
#define VEOL 1
#define VEOL2 2
#define VERASE 3
#define VWERASE 4
#define VKILL 5
#define VREPRINT 6
#define VINTR 8
#define VQUIT 9
#define VSUSP 10
#define VDSUSP 11
#define VSTART 12
#define VSTOP 13
#define VLNEXT 14
#define VDISCARD 15
#define VMIN 16
#define VTIME 17
#define VSTATUS 18
#define IGNBRK 0x00000001UL
#define BRKINT 0x00000002UL
#define IGNPAR 0x00000004UL
#define PARMRK 0x00000008UL
#define INPCK 0x00000010UL
#define ISTRIP 0x00000020UL
#define INLCR 0x00000040UL
#define IGNCR 0x00000080UL
#define ICRNL 0x00000100UL
#define IXON 0x00000200UL
#define IXOFF 0x00000400UL
#define IXANY 0x00000800UL
#define IMAXBEL 0x00002000UL
#define IUTF8 0x00004000UL
#define OPOST 0x00000001UL
#define ONLCR 0x00000002UL
#define OXTABS 0x00000004UL
#define ONOEOT 0x00000008UL
#define OCRNL 0x00000010UL
#define ONOCR 0x00000020UL
#define ONLRET 0x00000040UL
#define OFILL 0x00000080UL
#define NLDLY 0x00000300UL
#define TABDLY 0x00000c04UL
#define CRDLY 0x00003000UL
#define FFDLY 0x00004000UL
#define BSDLY 0x00008000UL
#define VTDLY 0x00010000UL
#define OFDEL 0x00020000UL
#define NL0 0x00000000UL
#define NL1 0x00000100UL
#define NL2 0x00000200UL
#define NL3 0x00000300UL
#define TAB0 0x00000000UL
#define TAB1 0x00000400UL
#define TAB2 0x00000800UL
#define TAB3 0x00000004UL
#define CR0 0x00000000UL
#define CR1 0x00001000UL
#define CR2 0x00002000UL
#define CR3 0x00003000UL
#define FF0 0x00000000UL
#define FF1 0x00004000UL
#define BS0 0x00000000UL
#define BS1 0x00008000UL
#define VT0 0x00000000UL
#define VT1 0x00010000UL
#define CIGNORE 0x00000001UL
#define CSIZE 0x00000300UL
#define CS5 0x00000000UL
#define CS6 0x00000100UL
#define CS7 0x00000200UL
#define CS8 0x00000300UL
#define CSTOPB 0x00000400UL
#define CREAD 0x00000800UL
#define PARENB 0x00001000UL
#define PARODD 0x00002000UL
#define HUPCL 0x00004000UL
#define CLOCAL 0x00008000UL
#define CRTSCTS 0x00030000UL
#define MDMBUF 0x00100000UL
#define ECHOKE 0x00000001UL
#define ECHOE 0x00000002UL
#define ECHOK 0x00000004UL
#define ECHO 0x00000008UL
#define ECHONL 0x00000010UL
#define ECHOPRT 0x00000020UL
#define ECHOCTL 0x00000040UL
#define ISIG 0x00000080UL
#define ICANON 0x00000100UL
#define ALTWERASE 0x00000200UL
#define IEXTEN 0x00000400UL
#define EXTPROC 0x00000800UL
#define TOSTOP 0x00400000UL
#define FLUSHO 0x00800000UL
#define NOKERNINFO 0x02000000UL
#define PENDIN 0x20000000UL
#define NOFLSH 0x80000000UL
#define TCSANOW 0
#define TCSADRAIN 1
#define TCSAFLUSH 2
#define TCSASOFT 16
#define B0 0
#define B50 50
#define B75 75
#define B110 110
#define B134 134
#define B150 150
#define B200 200
#define B300 300
#define B600 600
#define B1200 1200
#define B1800 1800
#define B2400 2400
#define B4800 4800
#define B9600 9600
#define B19200 19200
#define B38400 38400
#define B7200 7200
#define B14400 14400
#define B28800 28800
#define B57600 57600
#define B76800 76800
#define B115200 115200
#define B230400 230400
#define EXTA 19200
#define EXTB 38400
#define TCIFLUSH 1
#define TCOFLUSH 2
#define TCIOFLUSH 3
#define TCOOFF 1
#define TCOON 2
#define TCIOFF 3
#define TCION 4

#ifndef _POSIX_VDISABLE
#define _POSIX_VDISABLE 0xff
#endif

#endif

int tcdrain(int fd);
int tcflow(int fd, int action);
int tcflush(int fd, int queue);
int tcsendbreak(int fd, int duration);
speed_t cfgetispeed(const struct termios *termios_p);
speed_t cfgetospeed(const struct termios *termios_p);
int cfsetispeed(struct termios *termios_p, speed_t speed);
int cfsetospeed(struct termios *termios_p, speed_t speed);
void cfmakeraw(struct termios *termios_p);
int tcgetattr(int fd, struct termios *termios_p);
int tcsetattr(int fd, int optional_actions, const struct termios *termios_p);

#endif
