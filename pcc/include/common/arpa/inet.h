/* POSIX <arpa/inet.h>: addresses as text. */
#ifndef _PCC_ARPA_INET_H
#define _PCC_ARPA_INET_H
#include <__pcc_declarations.h>
#include <netinet/in.h>
__PCC_BEGIN_C
in_addr_t inet_addr(const char *) __PCC_NOTHROW;
int inet_aton(const char *, struct in_addr *) __PCC_NOTHROW;
char *inet_ntoa(struct in_addr) __PCC_NOTHROW;
const char *inet_ntop(int, const void *, char *, socklen_t) __PCC_NOTHROW;
int inet_pton(int, const char *, void *) __PCC_NOTHROW;
__PCC_END_C
#endif
