/* <sys/random.h>: random bytes from the kernel. */
#ifndef _PCC_SYS_RANDOM_H
#define _PCC_SYS_RANDOM_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/random.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/types.h>
__PCC_BEGIN_C
int getentropy(void *, size_t);
#ifdef __linux__
#define GRND_NONBLOCK 1
#define GRND_RANDOM 2
ssize_t getrandom(void *, size_t, unsigned int);
#endif
__PCC_END_C
#endif
