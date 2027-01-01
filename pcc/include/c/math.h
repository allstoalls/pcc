#include "_fake_defines.h"
#include "_fake_typedefs.h"
#include <__pcc_math_constants.h>

/* C99 7.12: the evaluation types. FLT_EVAL_METHOD == 0 on arm64/x86_64
 * darwin, so they are plain float/double. */
typedef float float_t;
typedef double double_t;

/* C99 <math.h> floating-point constants and classification macros.
 * pcc's C frontend lowers the matching __builtin_* forms directly
 * (see pcc/frontends/c/codegen/c_codegen.py), so map the standard names onto them
 * instead of leaving them undeclared. */
#ifndef INFINITY
#define INFINITY (__builtin_inff())
#endif
#ifndef NAN
#define NAN (__builtin_nanf(""))
#endif
#ifndef HUGE_VAL
#define HUGE_VAL (__builtin_huge_val())
#endif
#ifndef HUGE_VALF
#define HUGE_VALF (__builtin_huge_valf())
#endif

#ifndef isnan
#define isnan(x) __builtin_isnan(x)
#endif
#ifndef isinf
#define isinf(x) __builtin_isinf(x)
#endif
#ifndef isfinite
#define isfinite(x) __builtin_isfinite(x)
#endif
#ifndef signbit
#define signbit(x) __builtin_signbit(x)
#endif
#ifndef isunordered
#define isgreater(x, y) __builtin_isgreater(x, y)
#define isgreaterequal(x, y) __builtin_isgreaterequal(x, y)
#define isless(x, y) __builtin_isless(x, y)
#define islessequal(x, y) __builtin_islessequal(x, y)
#define islessgreater(x, y) __builtin_islessgreater(x, y)
#define isunordered(x, y) __builtin_isunordered(x, y)
#endif

/* ldexp's siblings; a missing prototype sends the call through the
 * implicit-int path and the double result comes back bit-cast from an
 * integer register (see BUG-P1-CC-SCALBN-RETURNS-INT-PARAM). */
double ldexp(double x, int n);
double scalbn(double x, int n);
float scalbnf(float x, int n);
double scalbln(double x, long n);

/* Binary64 C ABI functions supplied by the owned numeric runtime. */
double trunc(double x);
double frexp(double x, int *exponent);
double modf(double x, double *integral);
double copysign(double x, double y);
float copysignf(float x, float y);
float floorf(float x);
float logf(float x);
float acosf(float x);
float asinf(float x);
float asinhf(float x);
float atanf(float x);
float atanhf(float x);
float atan2f(float y, float x);
float acoshf(float x);
float rintf(float x);
float log2f(float x);
float log1pf(float x);
float fmodf(float x, float y);
float modff(float x, float *integral);
float sqrtf(float x);
/* AArch64 Linux has no binary128 functions yet. */
#if !defined(__linux__) || !defined(__aarch64__)
long double copysignl(long double x, long double y);
long double acoshl(long double x);
long double acosl(long double x);
long double asinl(long double x);
long double atanl(long double x);
long double logl(long double x);
long double log2l(long double x);
long double rintl(long double x);
long double atan2l(long double y, long double x);
long double sqrtl(long double x);
long double floorl(long double x);
long double fmodl(long double x, long double y);
long double modfl(long double x, long double *integral);
#endif
double nextafter(double x, double y);

/* Existing owned freestanding_libc_numeric binary64 exports. Keep their
 * real standard prototypes rather than letting C fall through implicit-int.
 * Unimplemented real or complex functions are not declared here. */
double sin(double x);
double cos(double x);
double tan(double x);
double fabs(double x);
double floor(double x);
double ceil(double x);
double sqrt(double x);
double log10(double x);
double log(double x);
double log1p(double x);
double exp(double x);
double exp2(double x);
double expm1(double x);
double sinh(double x);
double cosh(double x);
double tanh(double x);
double rint(double x);
double log2(double x);
double fmod(double x, double y);
double pow(double x, double y);
double hypot(double x, double y);
double atan2(double y, double x);

/* Shared owned inverse-trigonometric binary64 kernel. */
double atan(double x);
double asin(double x);
double acos(double x);
double acosh(double x);
double asinh(double x);
double atanh(double x);

/* Owned normalized binary64 cube root. */
double cbrt(double x);

/* The C99 real functions, whether the owned runtime or the platform's
 * library supplies them. Without a prototype a call would go through the
 * implicit-int path and lose its result; a function that nobody supplies
 * fails at link time instead. The long double forms need libSystem, or a
 * target whose long double is double. */
#if defined(__APPLE__) || defined(__wasm64__) || defined(_WIN32)
#define __PCC_MATH_LONG(...) __VA_ARGS__
#else
#define __PCC_MATH_LONG(...)
#endif
#define __PCC_MATH_REAL1(name) \
    double name(double x); float name##f(float x); \
    __PCC_MATH_LONG(long double name##l(long double x);)
#define __PCC_MATH_REAL2(name) \
    double name(double x, double y); float name##f(float x, float y); \
    __PCC_MATH_LONG(long double name##l(long double x, long double y);)
#define __PCC_MATH_INTEGER(type, name) \
    type name(double x); type name##f(float x); \
    __PCC_MATH_LONG(type name##l(long double x);)
__PCC_MATH_REAL1(acos)
__PCC_MATH_REAL1(asin)
__PCC_MATH_REAL1(atan)
__PCC_MATH_REAL1(cos)
__PCC_MATH_REAL1(sin)
__PCC_MATH_REAL1(tan)
__PCC_MATH_REAL1(acosh)
__PCC_MATH_REAL1(asinh)
__PCC_MATH_REAL1(atanh)
__PCC_MATH_REAL1(cosh)
__PCC_MATH_REAL1(sinh)
__PCC_MATH_REAL1(tanh)
__PCC_MATH_REAL1(exp)
__PCC_MATH_REAL1(exp2)
__PCC_MATH_REAL1(expm1)
__PCC_MATH_REAL1(log)
__PCC_MATH_REAL1(log10)
__PCC_MATH_REAL1(log1p)
__PCC_MATH_REAL1(log2)
__PCC_MATH_REAL1(logb)
__PCC_MATH_REAL1(cbrt)
__PCC_MATH_REAL1(fabs)
__PCC_MATH_REAL1(sqrt)
__PCC_MATH_REAL1(erf)
__PCC_MATH_REAL1(erfc)
__PCC_MATH_REAL1(lgamma)
__PCC_MATH_REAL1(tgamma)
__PCC_MATH_REAL1(ceil)
__PCC_MATH_REAL1(floor)
__PCC_MATH_REAL1(nearbyint)
__PCC_MATH_REAL1(rint)
__PCC_MATH_REAL1(round)
__PCC_MATH_REAL1(trunc)
__PCC_MATH_REAL2(atan2)
__PCC_MATH_REAL2(hypot)
__PCC_MATH_REAL2(pow)
__PCC_MATH_REAL2(fmod)
__PCC_MATH_REAL2(remainder)
__PCC_MATH_REAL2(copysign)
__PCC_MATH_REAL2(nextafter)
__PCC_MATH_REAL2(fdim)
__PCC_MATH_REAL2(fmax)
__PCC_MATH_REAL2(fmin)
__PCC_MATH_INTEGER(int, ilogb)
__PCC_MATH_INTEGER(long, lrint)
__PCC_MATH_INTEGER(long, lround)
__PCC_MATH_INTEGER(long long, llrint)
__PCC_MATH_INTEGER(long long, llround)
#undef __PCC_MATH_REAL1
#undef __PCC_MATH_REAL2
#undef __PCC_MATH_INTEGER
#undef __PCC_MATH_LONG
float frexpf(float x, int *exponent);
float ldexpf(float x, int n);
float modff(float x, float *integral);
float scalblnf(float x, long n);
double remquo(double x, double y, int *quotient);
float remquof(float x, float y, int *quotient);
double nan(const char *payload);
float nanf(const char *payload);
double fma(double x, double y, double z);
float fmaf(float x, float y, float z);
#if defined(__APPLE__) || defined(__wasm64__) || defined(_WIN32)
long double frexpl(long double x, int *exponent);
long double ldexpl(long double x, int n);
long double modfl(long double x, long double *integral);
long double scalbnl(long double x, int n);
long double scalblnl(long double x, long n);
long double remquol(long double x, long double y, int *quotient);
long double nanl(const char *payload);
double nexttoward(double x, long double y);
float nexttowardf(float x, long double y);
long double nexttowardl(long double x, long double y);
long double fmal(long double x, long double y, long double z);
#endif
