// Bounded owned POSIX type identities for C++17 on 64-bit targets.
// No host/fake-libc header is imported; unrelated POSIX types are not invented.
#ifndef _PCC_CXX_SYS_TYPES_H
#define _PCC_CXX_SYS_TYPES_H
#if !defined(_WIN32) && (__SIZEOF_LONG__ != 8 || !(defined(__linux__) || (defined(__APPLE__) && defined(__aarch64__))))
#error "PCC C++ sys/types.h requires an owned Linux LP64, macOS arm64 or Windows ABI"
#endif
#include <stddef.h>
// Both are 64 bits wide, but overloads and mangled names tell them apart.
#ifdef __APPLE__
using off_t = long long;
using mode_t = unsigned short;
#elif defined(_WIN32)
using off_t = long long;
using mode_t = unsigned int;
#else
using off_t = long;
using mode_t = unsigned int;
#endif
using ssize_t = __PTRDIFF_TYPE__;
using pid_t = int;
using uid_t = unsigned int;
using gid_t = unsigned int;
#endif
