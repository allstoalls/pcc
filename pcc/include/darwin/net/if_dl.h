// <net/if_dl.h> of macOS: the address of an interface on its link.
#ifndef _PCC_NET_IF_DL_H
#define _PCC_NET_IF_DL_H
#include <stddef.h>
#include <sys/socket.h>
#include <sys/types.h>
struct sockaddr_dl {
    unsigned char sdl_len;
    unsigned char sdl_family;
    unsigned short sdl_index;
    unsigned char sdl_type;
    unsigned char sdl_nlen;
    unsigned char sdl_alen;
    unsigned char sdl_slen;
    char sdl_data[12];
};
#define LLADDR(s) ((char *)(s) + offsetof(struct sockaddr_dl, sdl_data) + (s)->sdl_nlen)
#endif
