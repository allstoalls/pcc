// The overloads of std::abs, which <cmath> and <cstdlib> both declare ([c.math.abs]).
#ifndef _PCC_CXX_ABS
#define _PCC_CXX_ABS
extern "C" {
int abs(int);
long labs(long);
long long llabs(long long);
double fabs(double);
float fabsf(float);
long double fabsl(long double);
}
#ifdef __PCC_CXX_NO_EXTERNAL_ODR
#define __PCC_ABS(function, type) type abs(type);
#else
#define __PCC_ABS(function, type) inline type abs(type x) { return ::function(x); }
#endif
// A target whose long double is binary128 keeps the declaration.
#if __LDBL_MANT_DIG__ == 53 || __LDBL_MANT_DIG__ == 64
#define __PCC_ABS_LONG __PCC_ABS
#else
#define __PCC_ABS_LONG(function, type) type abs(type);
#endif
namespace std {
using ::abs;
__PCC_ABS(labs, long)
__PCC_ABS(llabs, long long)
__PCC_ABS(fabsf, float)
__PCC_ABS(fabs, double)
__PCC_ABS_LONG(fabsl, long double)
}
#undef __PCC_ABS
#undef __PCC_ABS_LONG
#endif
