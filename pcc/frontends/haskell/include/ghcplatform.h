/* The names of GHC for the machine and the system that C code is compiled for. */
#ifndef PCC_GHCPLATFORM_H
#define PCC_GHCPLATFORM_H
#if defined(__aarch64__)
#define aarch64_HOST_ARCH 1
#elif defined(__x86_64__)
#define x86_64_HOST_ARCH 1
#endif
#if defined(__APPLE__)
#define darwin_HOST_OS 1
#elif defined(_WIN32)
#define mingw32_HOST_OS 1
#else
#define linux_HOST_OS 1
#endif
#endif
