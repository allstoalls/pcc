// POSIX <arpa/inet.h>: addresses as text.
#ifndef _PCC_CXX_ARPA_INET_H
#define _PCC_CXX_ARPA_INET_H
#include <netinet/in.h>
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
extern "C" {
in_addr_t inet_addr(const char *) _PCC_LIBC_NOEXCEPT;
int inet_aton(const char *, struct in_addr *) _PCC_LIBC_NOEXCEPT;
char *inet_ntoa(struct in_addr) _PCC_LIBC_NOEXCEPT;
const char *inet_ntop(int, const void *, char *, socklen_t) _PCC_LIBC_NOEXCEPT;
int inet_pton(int, const char *, void *) _PCC_LIBC_NOEXCEPT;
}
#undef _PCC_LIBC_NOEXCEPT
#endif
