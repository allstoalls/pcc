// <sys/filio.h> of macOS: the requests of ioctl(2) that every descriptor takes.
#ifndef _PCC_SYS_FILIO_H
#define _PCC_SYS_FILIO_H
#include <sys/ioctl.h>
#define FIOSETOWN 0x8004667cUL
#define FIOGETOWN 0x4004667bUL
#define FIODTYPE 0x4004667aUL
#endif
