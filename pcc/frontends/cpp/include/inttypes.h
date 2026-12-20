// C++17 [cinttypes.syn], [depr.c.headers] and C11 7.8.
// The typedefs in <stdint.h> select the widths for both formatting and
// scanning. Narrow integers are promoted by printf, but scanf takes pointers.
#ifndef _PCC_CXX_INTTYPES_H
#define _PCC_CXX_INTTYPES_H
#include "stdint.h"

#if defined(_WIN64) || defined(__APPLE__)
#define __PCC_PRI64 "ll"
#else
#define __PCC_PRI64 "l"
#endif
#ifdef _WIN64
#define __PCC_PRIMAX "ll"
#else
#define __PCC_PRIMAX "l"
#endif

#define PRId8 "d"
#define PRIi8 "i"
#define PRIo8 "o"
#define PRIu8 "u"
#define PRIx8 "x"
#define PRIX8 "X"

#define PRId16 "d"
#define PRIi16 "i"
#define PRIo16 "o"
#define PRIu16 "u"
#define PRIx16 "x"
#define PRIX16 "X"

#define PRId32 "d"
#define PRIi32 "i"
#define PRIo32 "o"
#define PRIu32 "u"
#define PRIx32 "x"
#define PRIX32 "X"

#define PRId64 __PCC_PRI64 "d"
#define PRIi64 __PCC_PRI64 "i"
#define PRIo64 __PCC_PRI64 "o"
#define PRIu64 __PCC_PRI64 "u"
#define PRIx64 __PCC_PRI64 "x"
#define PRIX64 __PCC_PRI64 "X"

#define PRIdMAX __PCC_PRIMAX "d"
#define PRIiMAX __PCC_PRIMAX "i"
#define PRIoMAX __PCC_PRIMAX "o"
#define PRIuMAX __PCC_PRIMAX "u"
#define PRIxMAX __PCC_PRIMAX "x"
#define PRIXMAX __PCC_PRIMAX "X"

#define PRIdPTR __PCC_PRIMAX "d"
#define PRIiPTR __PCC_PRIMAX "i"
#define PRIoPTR __PCC_PRIMAX "o"
#define PRIuPTR __PCC_PRIMAX "u"
#define PRIxPTR __PCC_PRIMAX "x"
#define PRIXPTR __PCC_PRIMAX "X"

#define SCNd8 "hhd"
#define SCNi8 "hhi"
#define SCNo8 "hho"
#define SCNu8 "hhu"
#define SCNx8 "hhx"

#define SCNd16 "hd"
#define SCNi16 "hi"
#define SCNo16 "ho"
#define SCNu16 "hu"
#define SCNx16 "hx"

#define SCNd32 "d"
#define SCNi32 "i"
#define SCNo32 "o"
#define SCNu32 "u"
#define SCNx32 "x"

#define SCNd64 __PCC_PRI64 "d"
#define SCNi64 __PCC_PRI64 "i"
#define SCNo64 __PCC_PRI64 "o"
#define SCNu64 __PCC_PRI64 "u"
#define SCNx64 __PCC_PRI64 "x"

#define SCNdMAX __PCC_PRIMAX "d"
#define SCNiMAX __PCC_PRIMAX "i"
#define SCNoMAX __PCC_PRIMAX "o"
#define SCNuMAX __PCC_PRIMAX "u"
#define SCNxMAX __PCC_PRIMAX "x"

#define SCNdPTR __PCC_PRIMAX "d"
#define SCNiPTR __PCC_PRIMAX "i"
#define SCNoPTR __PCC_PRIMAX "o"
#define SCNuPTR __PCC_PRIMAX "u"
#define SCNxPTR __PCC_PRIMAX "x"

// The owned least and fast types use the corresponding exact-width types.

#define PRIdLEAST8 PRId8
#define PRIiLEAST8 PRIi8
#define PRIoLEAST8 PRIo8
#define PRIuLEAST8 PRIu8
#define PRIxLEAST8 PRIx8
#define PRIXLEAST8 PRIX8

#define PRIdLEAST16 PRId16
#define PRIiLEAST16 PRIi16
#define PRIoLEAST16 PRIo16
#define PRIuLEAST16 PRIu16
#define PRIxLEAST16 PRIx16
#define PRIXLEAST16 PRIX16

#define PRIdLEAST32 PRId32
#define PRIiLEAST32 PRIi32
#define PRIoLEAST32 PRIo32
#define PRIuLEAST32 PRIu32
#define PRIxLEAST32 PRIx32
#define PRIXLEAST32 PRIX32

#define PRIdLEAST64 PRId64
#define PRIiLEAST64 PRIi64
#define PRIoLEAST64 PRIo64
#define PRIuLEAST64 PRIu64
#define PRIxLEAST64 PRIx64
#define PRIXLEAST64 PRIX64

#define PRIdFAST8 PRId8
#define PRIiFAST8 PRIi8
#define PRIoFAST8 PRIo8
#define PRIuFAST8 PRIu8
#define PRIxFAST8 PRIx8
#define PRIXFAST8 PRIX8

#define PRIdFAST16 PRId16
#define PRIiFAST16 PRIi16
#define PRIoFAST16 PRIo16
#define PRIuFAST16 PRIu16
#define PRIxFAST16 PRIx16
#define PRIXFAST16 PRIX16

#define PRIdFAST32 PRId32
#define PRIiFAST32 PRIi32
#define PRIoFAST32 PRIo32
#define PRIuFAST32 PRIu32
#define PRIxFAST32 PRIx32
#define PRIXFAST32 PRIX32

#define PRIdFAST64 PRId64
#define PRIiFAST64 PRIi64
#define PRIoFAST64 PRIo64
#define PRIuFAST64 PRIu64
#define PRIxFAST64 PRIx64
#define PRIXFAST64 PRIX64

#define SCNdLEAST8 SCNd8
#define SCNiLEAST8 SCNi8
#define SCNoLEAST8 SCNo8
#define SCNuLEAST8 SCNu8
#define SCNxLEAST8 SCNx8

#define SCNdLEAST16 SCNd16
#define SCNiLEAST16 SCNi16
#define SCNoLEAST16 SCNo16
#define SCNuLEAST16 SCNu16
#define SCNxLEAST16 SCNx16

#define SCNdLEAST32 SCNd32
#define SCNiLEAST32 SCNi32
#define SCNoLEAST32 SCNo32
#define SCNuLEAST32 SCNu32
#define SCNxLEAST32 SCNx32

#define SCNdLEAST64 SCNd64
#define SCNiLEAST64 SCNi64
#define SCNoLEAST64 SCNo64
#define SCNuLEAST64 SCNu64
#define SCNxLEAST64 SCNx64

#define SCNdFAST8 SCNd8
#define SCNiFAST8 SCNi8
#define SCNoFAST8 SCNo8
#define SCNuFAST8 SCNu8
#define SCNxFAST8 SCNx8

#define SCNdFAST16 SCNd16
#define SCNiFAST16 SCNi16
#define SCNoFAST16 SCNo16
#define SCNuFAST16 SCNu16
#define SCNxFAST16 SCNx16

#define SCNdFAST32 SCNd32
#define SCNiFAST32 SCNi32
#define SCNoFAST32 SCNo32
#define SCNuFAST32 SCNu32
#define SCNxFAST32 SCNx32

#define SCNdFAST64 SCNd64
#define SCNiFAST64 SCNi64
#define SCNoFAST64 SCNo64
#define SCNuFAST64 SCNu64
#define SCNxFAST64 SCNx64

struct __pcc_imaxdiv_result { intmax_t quot; intmax_t rem; };
using imaxdiv_t = __pcc_imaxdiv_result;
extern "C" {
intmax_t imaxabs(intmax_t);
imaxdiv_t imaxdiv(intmax_t, intmax_t);
intmax_t strtoimax(const char*, char**, int);
uintmax_t strtoumax(const char*, char**, int);
intmax_t wcstoimax(const wchar_t*, wchar_t**, int);
uintmax_t wcstoumax(const wchar_t*, wchar_t**, int);
}
#endif
