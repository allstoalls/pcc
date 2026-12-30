#include "_fake_defines.h"
#include "_fake_typedefs.h"

/* The functions are in pcc/runtime/py/freestanding_internet_text.py. */
#ifndef __PCC_FAKE_LIBC_ARPA_INET_DEFINED
#define __PCC_FAKE_LIBC_ARPA_INET_DEFINED
#include <netinet/in.h>

in_addr_t inet_addr(const char *text);
int inet_aton(const char *text, struct in_addr *address);
char *inet_ntoa(struct in_addr address);
const char *inet_ntop(int family, const void *address, char *text, unsigned int size);
int inet_pton(int family, const char *text, void *address);
#endif
