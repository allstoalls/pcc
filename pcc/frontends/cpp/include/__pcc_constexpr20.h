// Library functions that C++20 made constexpr are plain inline functions before.
#ifndef _PCC_CXX_CONSTEXPR20
#define _PCC_CXX_CONSTEXPR20
#if __cplusplus >= 202002L
#define _PCC_CONSTEXPR20 constexpr
#else
#define _PCC_CONSTEXPR20 inline
#endif
#endif
