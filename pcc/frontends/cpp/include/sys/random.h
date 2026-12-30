// <sys/random.h>: random bytes from the kernel.
#ifndef _PCC_CXX_SYS_RANDOM_H
#define _PCC_CXX_SYS_RANDOM_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <sys/random.h> has no C library ABI for this target
#endif
#include <sys/types.h>
extern "C" int getentropy(void *, size_t);
#ifdef __linux__
#define GRND_NONBLOCK 1
#define GRND_RANDOM 2
extern "C" ssize_t getrandom(void *, size_t, unsigned int);
#endif
#endif
