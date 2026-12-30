#include "_fake_defines.h"
#include "_fake_typedefs.h"

/* C11 7.3. Only functions with a provider on the target are declared:
 * Linux has PCC-owned complex providers, and macOS links libSystem. */
#ifndef __cplusplus
#ifndef complex
#define complex _Complex
#endif
#define _Complex_I (__builtin_complex(0.0f, 1.0f))
#define I _Complex_I
#define CMPLXF(x, y) __builtin_complex((float)(x), (float)(y))
#define CMPLX(x, y) __builtin_complex((double)(x), (double)(y))
#define CMPLXL(x, y) __builtin_complex((long double)(x), (long double)(y))
#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__))
#if defined(__x86_64__)
#define __PCC_COMPLEX_LONG(declaration) declaration
#else
/* binary128 long double has no owned complex functions. */
#define __PCC_COMPLEX_LONG(declaration)
#endif
#define __PCC_COMPLEX_TO_REAL(name) \
    double name(double complex value); \
    float name##f(float complex value); \
    __PCC_COMPLEX_LONG(long double name##l(long double complex value);)
#define __PCC_COMPLEX_TO_COMPLEX(name) \
    double complex name(double complex value); \
    float complex name##f(float complex value); \
    __PCC_COMPLEX_LONG(long double complex name##l(long double complex value);)
__PCC_COMPLEX_TO_REAL(cimag)
__PCC_COMPLEX_TO_REAL(creal)
__PCC_COMPLEX_TO_COMPLEX(ccos)
__PCC_COMPLEX_TO_COMPLEX(ccosh)
__PCC_COMPLEX_TO_COMPLEX(conj)
__PCC_COMPLEX_TO_COMPLEX(csin)
__PCC_COMPLEX_TO_COMPLEX(csinh)
__PCC_COMPLEX_TO_COMPLEX(ctan)
__PCC_COMPLEX_TO_COMPLEX(ctanh)
#undef __PCC_COMPLEX_LONG
#undef __PCC_COMPLEX_TO_REAL
#undef __PCC_COMPLEX_TO_COMPLEX
#elif defined(__APPLE__)
#define __PCC_COMPLEX_TO_REAL(name) \
    double name(double complex value); \
    float name##f(float complex value); \
    long double name##l(long double complex value);
#define __PCC_COMPLEX_TO_COMPLEX(name) \
    double complex name(double complex value); \
    float complex name##f(float complex value); \
    long double complex name##l(long double complex value);
__PCC_COMPLEX_TO_REAL(cabs)
__PCC_COMPLEX_TO_REAL(carg)
__PCC_COMPLEX_TO_REAL(cimag)
__PCC_COMPLEX_TO_REAL(creal)
__PCC_COMPLEX_TO_COMPLEX(cacos)
__PCC_COMPLEX_TO_COMPLEX(casin)
__PCC_COMPLEX_TO_COMPLEX(catan)
__PCC_COMPLEX_TO_COMPLEX(ccos)
__PCC_COMPLEX_TO_COMPLEX(csin)
__PCC_COMPLEX_TO_COMPLEX(ctan)
__PCC_COMPLEX_TO_COMPLEX(cacosh)
__PCC_COMPLEX_TO_COMPLEX(casinh)
__PCC_COMPLEX_TO_COMPLEX(catanh)
__PCC_COMPLEX_TO_COMPLEX(ccosh)
__PCC_COMPLEX_TO_COMPLEX(csinh)
__PCC_COMPLEX_TO_COMPLEX(ctanh)
__PCC_COMPLEX_TO_COMPLEX(cexp)
__PCC_COMPLEX_TO_COMPLEX(clog)
__PCC_COMPLEX_TO_COMPLEX(conj)
__PCC_COMPLEX_TO_COMPLEX(cproj)
__PCC_COMPLEX_TO_COMPLEX(csqrt)
#undef __PCC_COMPLEX_TO_REAL
#undef __PCC_COMPLEX_TO_COMPLEX
double complex cpow(double complex base, double complex exponent);
float complex cpowf(float complex base, float complex exponent);
long double complex cpowl(long double complex base, long double complex exponent);
#endif
#endif
