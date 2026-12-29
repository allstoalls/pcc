// Byte-order constants for the owned Linux C++ targets. This header does not
// identify a libc version or provide byte-swap functions.
#ifndef _PCC_LINUX_ENDIAN_H
#define _PCC_LINUX_ENDIAN_H
#if !defined(__linux__) || !(defined(__x86_64__) || defined(__AARCH64EL__) || defined(__wasm64__))
#error endian.h requires an owned little-endian Linux target
#endif

#define __LITTLE_ENDIAN __ORDER_LITTLE_ENDIAN__
#define __BIG_ENDIAN __ORDER_BIG_ENDIAN__
#define __PDP_ENDIAN 3412
#define __BYTE_ORDER __BYTE_ORDER__

#define LITTLE_ENDIAN __LITTLE_ENDIAN
#define BIG_ENDIAN __BIG_ENDIAN
#define PDP_ENDIAN __PDP_ENDIAN
#define BYTE_ORDER __BYTE_ORDER
#endif
