// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <float.h>
#include <math.h>
#include <stdio.h>
int main(int argc, char** argv) {
    double x = 0.75 * argc, y = 2.5;
    float fx = (float)x;
    double r = sin(x) + cos(x) + tan(x) + asin(x / 2) + acos(x / 2) + atan(x) + atan2(x, y) + sinh(x) + cosh(x) + tanh(x)
               + exp(x) + exp2(x) + expm1(x) + log(y) + log10(y) + log2(y) + log1p(x) + pow(x, y) + sqrt(y) + cbrt(y)
               + hypot(x, y) + fabs(-x) + floor(y) + ceil(x) + round(x) + trunc(y) + fmod(y, x) + remainder(y, x)
               + fmin(x, y) + fmax(x, y) + copysign(x, -1) + ldexp(x, 3) + nextafter(x, y) + erf(x) + erfc(x)
               + tgamma(y) + lgamma(y) + rint(x) + nearbyint(x) + (double)lround(y) + (double)llrint(x);
    int e;
    r += frexp(y, &e) + modf(y, &y) + (double)e + (double)ilogb(x) + logb(x) + scalbn(x, 2) + fma(x, y, 1.0);
    float rf = sinf(fx) + cosf(fx) + expf(fx) + logf(fx + 1) + powf(fx, 2.0f) + sqrtf(fx) + fabsf(fx) + floorf(fx)
               + atan2f(fx, 1.0f) + tanhf(fx) + roundf(fx) + fmodf(fx, 0.3f) + hypotf(fx, 1.0f) + exp2f(fx) + log2f(fx + 1);
    long double lx = (long double)x;
    long double rl = sinl(lx) + cosl(lx) + expl(lx) + logl(lx + 1) + powl(lx, 2.0L) + sqrtl(lx) + fabsl(lx) + floorl(lx);
    printf("%.6f %.6f %.6Lf %d %d %d %g\n", r, (double)rf, rl, isnan(r), isinf(r), signbit(-x), DBL_EPSILON);
    return argv[0][0] == 0;
}
