// Bounded owned POSIX/Linux LP64 type identities for C++17.
// No host/fake-libc header is imported; unrelated POSIX types are not invented.
#ifndef _PCC_CXX_LINUX_SYS_TYPES_H
#define _PCC_CXX_LINUX_SYS_TYPES_H
#if !defined(__linux__) || __SIZEOF_LONG__ != 8
#error "PCC C++ sys/types.h requires an owned Linux LP64 ABI"
#endif
#include <stddef.h>
using off_t = long;
using ssize_t = __PTRDIFF_TYPE__;
#endif
