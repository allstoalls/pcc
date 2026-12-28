// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

/* sinf, cosf, sincosf, expf, exp2f, logf, log2f, powf: the algorithms, tables and polynomials of Arm's
   optimized-routines (math/sinf.c, cosf.c, sincosf.c, sincosf_data.c, expf.c, exp2f.c, exp2f_data.c, logf.c,
   logf_data.c, log2f.c, log2f_data.c, powf.c, powf_log2_data.c), re-expressed for FTLC; see math_exp_log.c. The rest
   of this file is FTLC's. Copyright (c) 2017-2026, Arm Limited.
   SPDX-License-Identifier: MIT OR Apache-2.0 WITH LLVM-exception */
float sqrtf(float x) { return (float)sqrt((double)x); }
float fabsf(float x) {
  unsigned u = *(unsigned*)&x & 0x7fffffffu;
  return *(float*)&u;
}
struct __ftl_sincos_t { double sign[4], hpi_inv, hpi, c0, c1, c2, c3, c4, s1, s2, s3; };
static const struct __ftl_sincos_t __ftl_sincosf_tab[2] = {
  {{1.0, -1.0, -1.0, 1.0}, 0x1.45f306dc9c883p+23, 0x1.921fb54442d18p+0, 0x1p0, -0x1.ffffffd0c621cp-2,
   0x1.55553e1068f19p-5, -0x1.6c087e89a359dp-10, 0x1.99343027bf8c3p-16, -0x1.555545995a603p-3,
   0x1.1107605230bc4p-7, -0x1.994eb3774cf24p-13},
  {{1.0, -1.0, -1.0, 1.0}, 0x1.45f306dc9c883p+23, 0x1.921fb54442d18p+0, -0x1p0, 0x1.ffffffd0c621cp-2,
   -0x1.55553e1068f19p-5, 0x1.6c087e89a359dp-10, -0x1.99343027bf8c3p-16, -0x1.555545995a603p-3,
   0x1.1107605230bc4p-7, -0x1.994eb3774cf24p-13}};
static unsigned __ftl_f2u(float f) {
  union { float f; unsigned u; } v = {f};
  return v.u;
}
static double __ftl_reduce_largef(unsigned xi, int* n) {
  static const unsigned __ftl_inv_pio4[24] = {
    0xa2,       0xa2f9,     0xa2f983,   0xa2f9836e, 0xf9836e4e, 0x836e4e44, 0x6e4e4415, 0x4e441529,
    0x441529fc, 0x1529fc27, 0x29fc2757, 0xfc2757d1, 0x2757d1f5, 0x57d1f534, 0xd1f534dd, 0xf534ddc0,
    0x34ddc0db, 0xddc0db62, 0xc0db6295, 0xdb629599, 0x6295993c, 0x95993c43, 0x993c4390, 0x3c439041};
  const unsigned* arr = &__ftl_inv_pio4[(xi >> 26) & 15];
  int shift = (xi >> 23) & 7;
  xi = (xi & 0xffffff) | 0x800000;
  xi <<= shift;
  unsigned long long res0 = xi * arr[0], res1 = (unsigned long long)xi * arr[4];
  unsigned long long res2 = (unsigned long long)xi * arr[8];
  res0 = (res2 >> 32) | (res0 << 32);
  res0 += res1;
  unsigned long long q = (res0 + (1ULL << 61)) >> 62;
  res0 -= q << 62;
  *n = (int)q;
  return (double)(long long)res0 * 0x1.921FB54442D18p-62;
}
#define __FTL_SINCOSF_POLY(FMA, x, x2, p, n)                                                        \
  (((n) & 1) == 0 ? FMA((x) * (x2) * (x2), FMA(x2, (p)->s3, (p)->s2), FMA((x) * (x2), (p)->s1, x)) \
                  : FMA((x2) * (x2) * (x2), FMA(x2, (p)->c4, (p)->c3),                              \
                        FMA((x2) * (x2), (p)->c2, FMA(x2, (p)->c1, (p)->c0))))
//@expand
#define __FTL_SINCOSF_CORE(name, FMA)                                                                  \
  static unsigned long long name(float y) {                                                            \
    double x = y;                                                                                      \
    int n, sign = 0;                                                                                   \
    float s, c;                                                                                        \
    const struct __ftl_sincos_t* p = &__ftl_sincosf_tab[0];                                          \
    unsigned top = (__ftl_f2u(y) >> 20) & 0x7ff;                                                       \
    if (top < 0x3f4) { \
      if (top < 0x398) { \
        s = y;                                                                                         \
        c = 1.0f;                                                                                      \
      } else {                                                                                         \
        double x2 = x * x;                                                                             \
        s = (float)__FTL_SINCOSF_POLY(FMA, x, x2, p, 0);                                               \
        c = (float)__FTL_SINCOSF_POLY(FMA, x, x2, p, 1);                                               \
      }                                                                                                \
      return (unsigned long long)__ftl_f2u(c) << 32 | __ftl_f2u(s);                                    \
    }                                                                                                  \
    if (top < 0x42f) { \
      double r = x * p->hpi_inv;                                                                       \
      n = ((int)r + 0x800000) >> 24;                                                                   \
      x = FMA(-(double)n, p->hpi, x);                                                                  \
    } else if (top < 0x7f8) {                                                                          \
      sign = __ftl_f2u(y) >> 31;                                                                       \
      x = __ftl_reduce_largef(__ftl_f2u(y), &n);                                                       \
    } else {                                                                                           \
      s = (y - y) / (y - y);                                                                           \
      return (unsigned long long)__ftl_f2u(s) << 32 | __ftl_f2u(s);                                    \
    }                                                                                                  \
    double sg = p->sign[(n + sign) & 3];                                                               \
    if ((n + sign) & 2) p = &__ftl_sincosf_tab[1];                                                   \
    double xs = x * sg, x2 = x * x;                                                                    \
    \
    s = (float)__FTL_SINCOSF_POLY(FMA, xs, x2, p, 0);                                                  \
    c = (float)__FTL_SINCOSF_POLY(FMA, xs, x2, p, 1);                                                  \
    unsigned long long v = (unsigned long long)__ftl_f2u(c) << 32 | __ftl_f2u(s);                      \
    int k = (n & 1) << 5;                                                                              \
    return v << k | v >> ((64 - k) & 63);                                                              \
  }
__FTL_SINCOSF_CORE(__ftl_sincosf_hw, __builtin_ftl_fma)
__FTL_SINCOSF_CORE(__ftl_sincosf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(unsigned long long, __ftl_sincosf2, (float x), (x), __ftl_sincosf_hw(x), __ftl_sincosf_sw(x))
static float __ftl_u2f(unsigned u) {
  union { unsigned u; float f; } v = {u};
  return v.f;
}
float sinf(float x) { return __ftl_u2f((unsigned)__ftl_sincosf2(x)); }
float cosf(float x) { return __ftl_u2f((unsigned)(__ftl_sincosf2(x) >> 32)); }
void sincosf(float x, float* s, float* c) {
  unsigned long long r = __ftl_sincosf2(x);
  *s = __ftl_u2f((unsigned)r);
  *c = __ftl_u2f((unsigned)(r >> 32));
}
static const unsigned long long __ftl_exp2f_tab[32] = {
  0x3ff0000000000000, 0x3fefd9b0d3158574, 0x3fefb5586cf9890f, 0x3fef9301d0125b51, 0x3fef72b83c7d517b,
  0x3fef54873168b9aa, 0x3fef387a6e756238, 0x3fef1e9df51fdee1, 0x3fef06fe0a31b715, 0x3feef1a7373aa9cb,
  0x3feedea64c123422, 0x3feece086061892d, 0x3feebfdad5362a27, 0x3feeb42b569d4f82, 0x3feeab07dd485429,
  0x3feea47eb03a5585, 0x3feea09e667f3bcd, 0x3fee9f75e8ec5f74, 0x3feea11473eb0187, 0x3feea589994cce13,
  0x3feeace5422aa0db, 0x3feeb737b0cdc5e5, 0x3feec49182a3f090, 0x3feed503b23e255d, 0x3feee89f995ad3ad,
  0x3feeff76f2fb5e47, 0x3fef199bdd85529c, 0x3fef3720dcef9069, 0x3fef5818dcfba487, 0x3fef7c97337b9b5f,
  0x3fefa4afa2a490da, 0x3fefd0765b6e4540};
//@expand
#define __FTL_EXPF_CORE(name, FMA)                                                                  \
  static float name(float x, int two) {                                                             \
    unsigned ux = __ftl_f2u(x), abstop = (ux >> 20) & 0x7ff;                                        \
    if (abstop >= (two ? 0x430u : 0x42bu)) { \
      if (ux == 0xff800000u) return 0.0f;                                                           \
      if (abstop >= 0x7f8) return x + x;                                                            \
      if (two ? x > 0.0f : x > 0x1.62e42ep6f) return __ftl_oflowf(0);                               \
      if (two ? x <= -150.0f : x < -0x1.9fe368p6f) return __ftl_uflowf(0);                          \
    }                                                                                               \
    double z = two ? (double)x : 0x1.71547652b82fep+5 * (double)x, shift = two ? 0x1.8p+47 : 0x1.8p+52; \
    double kd = z + shift;                                                                          \
    union { double d; unsigned long long u; } k = {kd}, t;                                          \
    kd -= shift;                                                                                    \
    double r = z - kd;                                                                              \
    t.u = __ftl_exp2f_tab[k.u % 32] + (k.u << 47);                                                  \
    double c0 = two ? 0x1.c6af84b912394p-5 : 0x1.c6af84b912394p-20,                                \
           c1 = two ? 0x1.ebfce50fac4f3p-3 : 0x1.ebfce50fac4f3p-13, c2 = two ? 0x1.62e42ff0c52d6p-1 : 0x1.62e42ff0c52d6p-6; \
    double y = FMA(FMA(c0, r, c1), r * r, FMA(c2, r, 1.0));                                        \
    return (float)(y * t.d);                                                                        \
  }
__FTL_EXPF_CORE(__ftl_expf_hw, __builtin_ftl_fma)
__FTL_EXPF_CORE(__ftl_expf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(float, expf, (float x), (x), __ftl_expf_hw(x, 0), __ftl_expf_sw(x, 0))
__FTL_FMA_DISPATCH(float, exp2f, (float x), (x), __ftl_expf_hw(x, 1), __ftl_expf_sw(x, 1))
static const struct { double invc, logc, log2c; } __ftl_logf_tab[16] = {
  {0x1.661ec79f8f3bep+0, -0x1.57bf7808caadep-2, -0x1.efec65b963019p-2},
  {0x1.571ed4aaf883dp+0, -0x1.2bef0a7c06ddbp-2, -0x1.b0b6832d4fca4p-2},
  {0x1.49539f0f010b0p+0, -0x1.01eae7f513a67p-2, -0x1.7418b0a1fb77bp-2},
  {0x1.3c995b0b80385p+0, -0x1.b31d8a68224e9p-3, -0x1.39de91a6dcf7bp-2},
  {0x1.30d190c8864a5p+0, -0x1.6574f0ac07758p-3, -0x1.01d9bf3f2b631p-2},
  {0x1.25e227b0b8ea0p+0, -0x1.1aa2bc79c8100p-3, -0x1.97c1d1b3b7af0p-3},
  {0x1.1bb4a4a1a343fp+0, -0x1.a4e76ce8c0e5ep-4, -0x1.2f9e393af3c9fp-3},
  {0x1.12358f08ae5bap+0, -0x1.1973c5a611cccp-4, -0x1.960cbbf788d5cp-4},
  {0x1.0953f419900a7p+0, -0x1.252f438e10c1ep-5, -0x1.a6f9db6475fcep-5},
  {0x1.0000000000000p+0, 0x0.0p+0, 0x0.0p+0},
  {0x1.e608cfd9a47acp-1, 0x1.aa5aa5df25984p-5, 0x1.338ca9f24f53dp-4},
  {0x1.ca4b31f026aa0p-1, 0x1.c5e53aa362eb4p-4, 0x1.476a9543891bap-3},
  {0x1.b2036576afce6p-1, 0x1.526e57720db08p-3, 0x1.e840b4ac4e4d2p-3},
  {0x1.9c2d163a1aa2dp-1, 0x1.bc2860d224770p-3, 0x1.40645f0c6651cp-2},
  {0x1.886e6037841edp-1, 0x1.1058bc8a07ee1p-2, 0x1.88e9c2c1b9ff8p-2},
  {0x1.767dcf5534862p-1, 0x1.4043057b6ee09p-2, 0x1.ce0a44eb17bccp-2}};
//@expand
#define __FTL_LOGF_CORE(name, FMA)                                                                 \
  static float name(float x, int two) {                                                            \
    unsigned ix = __ftl_f2u(x);                                                                    \
    if (ix == 0x3f800000) return 0;                                                                \
    if (ix - 0x00800000 >= 0x7f800000 - 0x00800000) {                                              \
      if (ix * 2 == 0) return -1.0f / __ftl_opaquef(0.0f);                                         \
      if (ix == 0x7f800000) return x;                                                              \
      if ((ix & 0x80000000) || ix * 2 >= 0xff000000) return (x - x) / (x - x);                     \
      ix = __ftl_f2u(x * 0x1p23f) - (23 << 23); \
    }                                                                                              \
    unsigned tmp = ix - 0x3f330000;                                                                \
    int i = (tmp >> 19) % 16, k = (int)tmp >> 23;                                                  \
    double z = (double)__ftl_u2f(ix - (tmp & 0xff800000u));                                        \
    double r = FMA(z, __ftl_logf_tab[i].invc, -1.0), r2 = r * r;                                   \
    if (two) {                                                                                     \
      double y = FMA(-0x1.712b6f70a7e4dp-2, r2, FMA(0x1.ecabf496832ep-2, r, -0x1.715479ffae3dep-1)); \
      return (float)FMA(y, r2, FMA(0x1.715475f35c8b8p0, r, __ftl_logf_tab[i].log2c + (double)k));  \
    }                                                                                              \
    double y0 = FMA((double)k, 0x1.62e42fefa39efp-1, __ftl_logf_tab[i].logc);                      \
    double y = FMA(-0x1.00ea348b88334p-2, r2, FMA(0x1.5575b0be00b6ap-2, r, -0x1.ffffef20a4123p-2)); \
    return (float)FMA(y, r2, y0 + r);                                                              \
  }
__FTL_LOGF_CORE(__ftl_logf_hw, __builtin_ftl_fma)
__FTL_LOGF_CORE(__ftl_logf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(float, logf, (float x), (x), __ftl_logf_hw(x, 0), __ftl_logf_sw(x, 0))
__FTL_FMA_DISPATCH(float, log2f, (float x), (x), __ftl_logf_hw(x, 1), __ftl_logf_sw(x, 1))
double expm1(double x);
double sinh(double x);
double cosh(double x);
double tanh(double x);
double asinh(double x);
double acosh(double x);
double atanh(double x);
double log1p(double x);
double erf(double x);
double erfc(double x);
float sinhf(float x) { return __ftl_tinyf((float)sinh((double)x)); }
float coshf(float x) { return (float)cosh((double)x); }
float tanhf(float x) { return __ftl_tinyf((float)tanh((double)x)); }
float expm1f(float x) { return __ftl_tinyf((float)expm1((double)x)); }
__attribute__((always_inline)) static const double* __ftl_atanf_tab(int i) {
  static const double t[17][8] = {
    {0, 0.99999999999999922, 0, -0.33333333330750392,
     0, 0.19999986773552578, 0, -0.14264036715421777},
    {0.062418809995956934, 0.99610894941634176, -0.062014564930512835, -0.32559657441970324,
     0.061292467220988675, 0.18849228251647038, -0.060145972636880568, -0.12750185005267475},
    {0.12435499454676073, 0.98461538461538434, -0.1211834319297611, -0.30326930661973184,
     0.11564759814262492, 0.15638841716154298, -0.10779982105840739, -0.087114083977632067},
    {0.18534794999569398, 0.96603773584905672, -0.17498042005310693, -0.26881688015599992,
     0.15755575444618164, 0.11015088240004112, -0.13451145464618039, -0.034191894468350748},
    {0.24497866312686351, 0.94117647058823561, -0.22145328717612262, -0.22579550852646427,
     0.18390573595073742, 0.058272970188393856, -0.13806689358927624, 0.016489522511759492},
    {0.30288486837497103, 0.9110320284697514, -0.25936854901733991, -0.17820434592121426,
     0.19424796014762361, 0.0089269122507502213, -0.12210250609620121, 0.053707078804502678},
    {0.35877067027057208, 0.87671232876712368, -0.28823419027498237, -0.12985893505649834,
     0.19038923320658918, -0.031840534712479669, -0.093792102182924122, 0.072702946124478293},
    {0.41241044159738738, 0.8393442622950823, -0.30821822091061085, -0.083923899660825405,
     0.1755775440583674, -0.060894319279351426, -0.060996915309224617, 0.074811181407095292},
    {0.46364760900080632, 0.80000000000000016, -0.32000000000639406, -0.042666666671540412,
     0.15360003274407177, -0.077823975048381427, -0.030091007686913609, 0.06502701312484746},
    {0.51238946031073795, 0.75964391691394662, -0.3245956202916192, -0.007420143864815482,
     0.12804452263907454, -0.084159386541570791, -0.0049764258907919988, 0.049255380815737521},
    {0.55859931534356266, 0.7191011235955056, -0.32319151623024622, 0.021304010059936374,
     0.10184147589770075, -0.082426143774744873, 0.01285623829195234, 0.032398792494765127},
    {0.60228734613496437, 0.67904509283819625, -0.3170077887051504, 0.043623288665646534,
     0.077083449922596831, -0.075350751856999118, 0.023681317555624141, 0.0175787049004009},
    {0.64350110879328448, 0.6399999999999999, -0.30720000000442754, 0.060074666669725135,
     0.055050262668603765, -0.065347271980417621, 0.028752563724276679, 0.0062088814518416096},
    {0.68231655487474818, 0.60235294117647054, -0.29479861591977025, 0.071427525886325477,
     0.03635021385244136, -0.054279105978344948, 0.029653999736037214, -0.0015236293350020004},
    {0.71882999962162453, 0.5663716814159292, -0.28067977132269101, 0.078538292525043296,
     0.021102097266601592, -0.043421405209103626, 0.027883761648511411, -0.0061170131020443974},
    {0.75315128096219441, 0.53222453222453214, -0.26555901815836835, 0.082250296038740928,
     0.009109042041636508, -0.033537463042371055, 0.024652732160680726, -0.008330473388371399},
    {0.78539816339744828, 0.5, -0.25000000000000139, 0.083333333334142404,
     6.5483601722521725e-12, -0.025000004142186359, 0.020833325137696482, -0.0089217860210731841},
  };
  return t[i];
}
__attribute__((always_inline)) static const double* __ftl_tanf_tab(void) {
  static const double t[8] = {1, -0.13333333333333333, 0.0034188034188034188, -1.776001776001776e-05,
    -0.46666666666666667, 0.02564102564102564, -0.0003108003108003108, 4.9333382666715999e-07};
  return t;
}
static int __ftl_round_unsure(double r) {
  union { double d; unsigned long long u; } v = {r};
  return ((v.u + 0x800) & 0xfffffff) <= 0x1000;
}
__attribute__((noinline)) static float __ftl_atanf_slow(float x) { return __ftl_tinyf((float)atan((double)x)); }
__attribute__((noinline)) static float __ftl_atan2f_slow(float y, float x) {
  return __ftl_tinyf((float)atan2((double)y, (double)x));
}
__attribute__((noinline)) static float __ftl_tanf_slow(float x) { return __ftl_tinyf((float)tan((double)x)); }
#define __FTL_MADD(a, b, c) ((a) * (b) + (c))
//@expand
#define __FTL_ATANF_CORE(name, FMA)                                                                    \
  \
  __attribute__((always_inline)) static double name##_eval(double q) {                                 \
    int i = (int)(q * 16.0 + 0.5);                                                                     \
    double h = q - (double)i * 0.0625, h2 = h * h;                                                     \
    const double* c = __ftl_atanf_tab(i);                                                              \
    double u = FMA(h2, FMA(h, c[7], c[6]), FMA(h, c[5], c[4]));                                        \
    double w = FMA(h2, u, FMA(h, c[3], c[2]));                                                         \
    return FMA(h2, w, FMA(h, c[1], c[0]));                                                             \
  }                                                                                                    \
  static float name(float x) {                                                                         \
    unsigned xb = __ftl_f2u(x), xa = xb & 0x7fffffff;                                                  \
    if (__builtin_expect(xa - 0x33000000u >= 0x4c800000u, 0)) return __ftl_atanf_slow(x); \
    double ax = (double)__ftl_u2f(xa);                                                                 \
    int inv = ax > 1.0;                                                                                \
    double q = name##_eval((inv ? 1.0 : ax) / (inv ? ax : 1.0));                                       \
    double r = inv ? 1.5707963267948966 - q : q;                                                       \
    if (__builtin_expect(__ftl_round_unsure(r), 0)) return __ftl_atanf_slow(x);                        \
    return (float)(xb >> 31 ? -r : r);                                                                 \
  }                                                                                                    \
  static float name##2(float y, float x) {                                                             \
    static const double base[4] = {0.0, 1.5707963267948966, 3.1415926535897931, 1.5707963267948966};  \
    unsigned xb = __ftl_f2u(x), yb = __ftl_f2u(y), xa = xb & 0x7fffffff, ya = yb & 0x7fffffff;         \
    if (__builtin_expect(xa - 1 >= 0x7f7fffffu || ya - 1 >= 0x7f7fffffu, 0)) \
      return __ftl_atan2f_slow(y, x);                                                                  \
    int inv = xa < ya, k = (int)(xb >> 31) * 2 + inv;                                                  \
    double dx = (double)__ftl_u2f(xa), dy = (double)__ftl_u2f(ya);                                     \
    double q = name##_eval((inv ? dx : dy) / (inv ? dy : dx));                                         \
    double r = base[k] + ((k + 1) & 2 ? -q : q);                                                       \
    if (__builtin_expect(r < 0x1p-126 || __ftl_round_unsure(r), 0)) return __ftl_atan2f_slow(y, x);    \
    return (float)(yb >> 31 ? -r : r);                                                                 \
  }
//@expand
#define __FTL_TANF_CORE(name, FMA, MADD)                                                               \
  \
  static float name(float x) {                                                                         \
    unsigned xb = __ftl_f2u(x), xa = xb & 0x7fffffff;                                                  \
    if (__builtin_expect(xa - 0x33000000u >= 0x1c000000u, 0)) return __ftl_tanf_slow(x); \
    const double* c = __ftl_tanf_tab();                                                                \
    double ax = (double)__ftl_u2f(xa);                                                                 \
    int n = (int)(ax * 0.63661977236758138 + 0.5);                                                     \
    double k = (double)n, t = FMA(k, -6.123233995736766e-17, FMA(k, -1.5707963267948966, ax)), s = t * t; \
    double a = t * MADD(s, MADD(s, MADD(s, c[3], c[2]), c[1]), c[0]);                                  \
    double b = MADD(s * s, MADD(s, MADD(s, c[7], c[6]), c[5]), MADD(s, c[4], 1.0));                    \
    double r = (n & 1 ? b : a) / (n & 1 ? -a : b);                                                     \
    if (__builtin_expect(__ftl_round_unsure(r), 0)) return __ftl_tanf_slow(x);                         \
    return (float)(xb >> 31 ? -r : r);                                                                 \
  }
__FTL_ATANF_CORE(__ftl_atanf_hw, __builtin_ftl_fma)
__FTL_ATANF_CORE(__ftl_atanf_sw, __FTL_MADD)
__FTL_TANF_CORE(__ftl_tanf_hw, __builtin_ftl_fma, __builtin_ftl_fma)
__FTL_TANF_CORE(__ftl_tanf_sw, __FTL_SW_FMA, __FTL_MADD)
__FTL_FMA_DISPATCH(float, atanf, (float x), (x), __ftl_atanf_hw(x), __ftl_atanf_sw(x))
__FTL_FMA_DISPATCH(float, atan2f, (float y, float x), (y, x), __ftl_atanf_hw2(y, x), __ftl_atanf_sw2(y, x))
__FTL_FMA_DISPATCH(float, tanf, (float x), (x), __ftl_tanf_hw(x), __ftl_tanf_sw(x))
float log1pf(float x) { return __ftl_tinyf((float)log1p((double)x)); }
float log10f(float x) { return (float)log10((double)x); }
float asinhf(float x) { return __ftl_tinyf((float)asinh((double)x)); }
float acoshf(float x) { return (float)acosh((double)x); }
float atanhf(float x) { return __ftl_tinyf((float)atanh((double)x)); }
float exp10f(float x) { return (float)exp10((double)x); }
float erff(float x) { return __ftl_tinyf((float)erf((double)x)); }
float erfcf(float x) { return (float)erfc((double)x); }
static int __ftl_powf_checkint(unsigned iy) {
  int e = iy >> 23 & 0xff;
  if (e < 0x7f) return 0;
  if (e > 0x7f + 23) return 2;
  if (iy & ((1u << (0x7f + 23 - e)) - 1)) return 0;
  if (iy & (1u << (0x7f + 23 - e))) return 1;
  return 2;
}
//@expand
#define __FTL_POWF_CORE(name, FMA)                                                                  \
  static float name(float x, float y) {                                                             \
    unsigned long long sign_bias = 0;                                                               \
    unsigned ix = __ftl_f2u(x), iy = __ftl_f2u(y);                                                  \
    if (ix - 0x00800000 >= 0x7f800000 - 0x00800000 || 2 * iy - 1 >= 2u * 0x7f800000 - 1) {         \
      if (2 * iy - 1 >= 2u * 0x7f800000 - 1) {                                                      \
        \
        if (2 * iy == 0) return 2 * ix > 2u * 0x7f800000 && !(ix >> 22 & 1) ? x + y : 1.0f;         \
        if (ix == 0x3f800000) return 2 * iy > 2u * 0x7f800000 && !(iy >> 22 & 1) ? x + y : 1.0f;    \
        if (2 * ix > 2u * 0x7f800000 || 2 * iy > 2u * 0x7f800000) return x + y;                     \
        if (2 * ix == 2 * 0x3f800000) return 1.0f;                                                  \
        if ((2 * ix < 2 * 0x3f800000) == !(iy & 0x80000000)) return 0.0f;                           \
        return y * y;                                                                               \
      }                                                                                             \
      if (2 * ix - 1 >= 2u * 0x7f800000 - 1) {                                                      \
        float x2 = x * x;                                                                           \
        if (ix & 0x80000000 && __ftl_powf_checkint(iy) == 1) x2 = -x2;                              \
        return iy & 0x80000000 ? 1 / x2 : x2;                                                       \
      }                                                                                             \
      if (ix & 0x80000000) {                                                                        \
        int yint = __ftl_powf_checkint(iy);                                                         \
        if (yint == 0) return (x - x) / (x - x);                                                    \
        if (yint == 1) sign_bias = 1ULL << 16;                                                      \
        ix &= 0x7fffffff;                                                                           \
      }                                                                                             \
      if (ix < 0x00800000) {                                                                        \
        ix = __ftl_f2u(x * 0x1p23f) & 0x7fffffff;                                                   \
        ix -= 23 << 23;                                                                             \
      }                                                                                             \
    }                                                                                               \
    unsigned tmp = ix - 0x3f330000;                                                                 \
    int i = (tmp >> 19) % 16, k = (int)(tmp & 0xff800000) >> 23;                                   \
    double z = (double)__ftl_u2f(ix - (tmp & 0xff800000));                                          \
    double r = FMA(z, __ftl_logf_tab[i].invc, -1.0), y0 = __ftl_logf_tab[i].log2c + (double)k;      \
    double r2 = r * r, p = FMA(0x1.ec70a6ca7baddp-2, r, -0x1.7154748bef6c8p-1), r4 = r2 * r2;       \
    double q = FMA(p, r2, FMA(0x1.71547652ab82bp0, r, y0));                                         \
    double ylogx = (double)y * FMA(FMA(0x1.27616c9496e0bp-2, r, -0x1.71969a075c67ap-2), r4, q);     \
    union { double d; unsigned long long u; } b = {ylogx};                                          \
    if ((b.u >> 47 & 0xffff) >= 0x80bf) { \
      if (ylogx > 0x1.fffffffd1d571p+6) return __ftl_oflowf(sign_bias != 0);                        \
      if (ylogx <= -150.0) return __ftl_uflowf(sign_bias != 0);                                     \
    }                                                                                               \
    double kd = ylogx + 0x1.8p+47;                                                                  \
    union { double d; unsigned long long u; } kk = {kd}, t;                                         \
    kd -= 0x1.8p+47;                                                                                \
    r = ylogx - kd;                                                                                 \
    t.u = __ftl_exp2f_tab[kk.u % 32] + ((kk.u + sign_bias) << 47);                                  \
    double e = FMA(FMA(0x1.c6af84b912394p-5, r, 0x1.ebfce50fac4f3p-3), r * r, FMA(0x1.62e42ff0c52d6p-1, r, 1.0)); \
    return (float)(e * t.d);                                                                        \
  }
__FTL_POWF_CORE(__ftl_powf_hw, __builtin_ftl_fma)
__FTL_POWF_CORE(__ftl_powf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(float, powf, (float x, float y), (x, y), __ftl_powf_hw(x, y), __ftl_powf_sw(x, y))
float floorf(float x) { return (float)floor((double)x); }
float ceilf(float x) { return (float)ceil((double)x); }
float roundf(float x) { return (float)round((double)x); }
float truncf(float x) { return (float)trunc((double)x); }
float fmodf(float x, float y) { return (float)fmod(x, y); }
float hypotf(float x, float y) {
  if ((isinf(x) || isinf(y)) && !__ftl_issignalingf(x) && !__ftl_issignalingf(y)) return __builtin_inff();
  if (x != x || y != y) return x + y;
  return (float)sqrt((double)x * (double)x + (double)y * (double)y);
}
float fminf(float x, float y) { return y != y || (x == x && x <= y) ? x : y; }
float fmaxf(float x, float y) { return y != y || (x == x && x >= y) ? x : y; }
float copysignf(float x, float y) { return __ftl_u2f((__ftl_f2u(x) & 0x7fffffffu) | (__ftl_f2u(y) & 0x80000000u)); }
long lroundf(float x) { return (long)round(x); }
static const double __ftl_erf_coeffs[13] = {
  0x1.ce2f21a042be2p-4, -0x1.b82ce31288b51p-6, 0x1.565bcd0e6a53fp-8, -0x1.c02db40040b86p-11, 0x1.f9a326f9b89b7p-14,
  -0x1.f4d25c3e0c2ebp-17, 0x1.b9e6c9dc651a3p-20, -0x1.5f742ec43e71ap-23, 0x1.fcc5720624c1cp-27,
  -0x1.51d7181c5d36dp-30, 0x1.9e6ad5e55a73p-34, -0x1.d8453cb0c46eap-38, 0x1.f683ae4a97007p-42};
static const double __ftl_erfc_coeffs[251] = {
  0x1.038d54ea3d834p-1, -0x1.f11428dd1400ep-55, -0x1.78cdd551ee51ap-4, 0x1.8e0cd487f499bp-59, 0x1.d90093ae10933p-7,
  -0x1.09e77d40e01cep-9, 0x1.1192f5bd677fbp-12, -0x1.054d68296d29cp-15, 0x1.d43a7c7cbfe37p-19, -0x1.8c97dd23c96d2p-22,
  0x1.3f818800ddc58p-25, -0x1.ec0d2933a826p-29, 0x1.6b99337ea74e2p-32, -0x1.02a04a2715382p-35, 0x1.63103f6f7b4f3p-39,
  -0x1.e412eea900ec3p-43, 0x1.421f4305f1b02p-46, 0x1.78a692138767ap-2, -0x1.8854efd7ed91p-62, -0x1.abaacdbfa8b07p-5,
  0x1.6d503450b5564p-59, 0x1.b56f45eef7e3ep-8, -0x1.9b635ac6248a1p-11, 0x1.68a25a6648449p-14, -0x1.299636d70600ap-17,
  0x1.d1b69597dcfbap-21, -0x1.5b8bc8e518ce4p-24, 0x1.f0fe8a9775ccdp-28, -0x1.55c0d27540dbep-31, 0x1.c55c8cee260d6p-35,
  -0x1.22d71c53eadb9p-38, 0x1.713748dd2b33cp-42, -0x1.c55f2c9eae1b6p-46, 0x1.23cfc2f1dc7ep-2, 0x1.32b3f65e42d2fp-57,
  -0x1.0c3d538446446p-5, 0x1.c6d602c4bf4a6p-61, 0x1.c8d0cef0f8117p-9, -0x1.6cb52fe48aa6bp-12, 0x1.13648a11ff297p-15,
  -0x1.8bf716a368522p-19, 0x1.106bd5bfcdafep-22, -0x1.683891bab116p-26, 0x1.cb4c6e80d8ce2p-30, -0x1.1b21384960903p-33,
  0x1.526d2769b448dp-37, -0x1.8f3ef5cb2323p-41, 0x1.c24ad82d16666p-45, 0x1.d94446d627932p-3, -0x1.b322a58ed2ea4p-58,
  -0x1.6a70d2bb3741p-6, -0x1.be7560caf926cp-60, 0x1.0615670e25a83p-9, -0x1.6883f9919a8bdp-13, 0x1.da595561f4417p-17,
  -0x1.2bd251b95e397p-20, 0x1.6d7743d8b4ebcp-24, -0x1.aed7f201f456p-28, 0x1.ec7737aac460cp-32, -0x1.11753917249f4p-35,
  0x1.27aea36b65ba5p-39, -0x1.3bdb442b6da2fp-43, 0x1.4399ab3436e33p-47, 0x1.8c9eb68ff27d7p-3, -0x1.bf2cff73fa566p-57,
  -0x1.0305781330099p-6, 0x1.ed3981555bbdp-61, 0x1.43b98bac8382fp-10, -0x1.84e9ab30e6d7bp-14, 0x1.c2c72fd721caep-18,
  -0x1.f99e41eb4cfc3p-22, 0x1.131bb16a464cfp-25, -0x1.2312b4ba67011p-29, 0x1.2bfb4d0d86e5ap-33,
  -0x1.2d9f3406eca3ap-37, 0x1.286045129bc84p-41, -0x1.1ff8cd0bad98ap-45, 0x1.0aff0a3b47a94p-49, 0x1.54a7a08d4bb45p-3,
  -0x1.53a95afea9b5ap-60, -0x1.82a8522b868a1p-7, 0x1.1f0c8efcb3711p-63, 0x1.a7eddc9ee64b5p-11, -0x1.c24b49c479988p-15,
  0x1.d0858579aefa3p-19, -0x1.d25ebba47d4f8p-23, 0x1.c882f1e3c9207p-27, -0x1.b45cfd8e3422p-31, 0x1.97da1877e72dbp-35,
  -0x1.753f95b98f71fp-39, 0x1.51bfdba1e5adbp-43, -0x1.27213df0143bcp-47, 0x1.2a2af19c1492fp-3, 0x1.fab585f9b69cap-57,
  -0x1.2aa6503acda11p-7, -0x1.343d6379c32fcp-62, 0x1.22f0664f3cc1ep-11, -0x1.1434ae0586c48p-15, 0x1.fff032a0a80cep-20,
  -0x1.cfcdea1fb1c0dp-24, 0x1.9b50d1bfd269cp-28, -0x1.657781aa414a7p-32, 0x1.30c130ede352cp-36,
  -0x1.fe4d40dc264aap-41, 0x1.a6ed2f8eb987ap-45, -0x1.50037331e8bep-49, 0x1.08e62ce8c89adp-3, -0x1.dde3a53b45a08p-57,
  -0x1.da39533524979p-8, -0x1.a087351df0562p-62, 0x1.9ef71691a5536p-12, -0x1.6373226ed3b01p-16, 0x1.2a660fdeb25acp-20,
  -0x1.eb88e16b3bca1p-25, 0x1.8d8e59eda8b14p-29, -0x1.3c064ca43838bp-33, 0x1.ee3177a0afb92p-38,
  -0x1.7ea8f7623a1d3p-42, 0x1.22127267fee36p-46, 0x1.dc603a3e77e9bp-4, -0x1.d9405323a07bdp-59, -0x1.81149bc4a104ep-8,
  -0x1.684b8fe0a96dp-62, 0x1.317c144f8b428p-12, -0x1.dc1af8839b35p-17, 0x1.6cc10c16172eap-21, -0x1.12f17468af00bp-25,
  0x1.9818c106e2c03p-30, -0x1.2a618cfca0c91p-34, 0x1.ae1e44d7402aap-39, -0x1.335dafdfc82adp-43, 0x1.af6454370e058p-48,
  0x1.b096face146fep-4, 0x1.942da0f0d918dp-59, -0x1.3e981b3b13591p-8, -0x1.0ff4ac2029569p-62, 0x1.cdeae2116163ap-13,
  -0x1.49d492a39bb9bp-17, 0x1.d03e19a9ff0ccp-22, -0x1.4230e3ee557f2p-26, 0x1.b93f47a1fc10cp-31,
  -0x1.2a42ba904ca9cp-35, 0x1.8e360d862a54cp-40, -0x1.07d4048c661b7p-44, 0x1.584d0fbcf212ep-49, 0x1.8c14049cd551ep-4,
  -0x1.091f4d3f31719p-59, -0x1.0bc46cdc18fe7p-8, 0x1.aa12a584530cbp-63, 0x1.6535040e2c86cp-13, -0x1.d662fda6d2af8p-18,
  0x1.31dddbe428ad8p-22, -0x1.8900e0d7a5455p-27, 0x1.f31a32e8abffep-32, -0x1.395b678d6cbfdp-36, 0x1.852f9116c3a1dp-41,
  -0x1.e02526ac20295p-46, 0x1.249595fa394cdp-50, 0x1.46dc6bf900f68p-4, -0x1.a5d3868942776p-59, -0x1.6e4b45246f922p-7,
  -0x1.06c8f7ab800f8p-61, 0x1.96a3de47d5b23p-10, -0x1.bf5070ee17744p-13, 0x1.e7af6eeff3024p-16,
  -0x1.078bfe3721819p-18, 0x1.1a6f6b7d5c33fp-21, -0x1.2c2db72deba4bp-24, 0x1.3c768a2d75651p-27,
  -0x1.4b0186f0e4041p-30, 0x1.578a2464de402p-33, -0x1.6150757d3c99fp-36, 0x1.693597e6c5e8cp-39,
  -0x1.85ab0b294a752p-42, 0x1.890120343005ap-45, 0x1.cbe831f997124p-5, -0x1.fb07876e7b552p-60, -0x1.6c55c82b4b6b8p-7,
  0x1.b39b6b54d5c8p-61, 0x1.1f3df0de32f5p-9, -0x1.c2c9072e92e1ep-12, 0x1.60131845d3ee8p-14, -0x1.11b748baf3643p-16,
  0x1.a7aa39fb39a82p-19, -0x1.4669c8755529p-21, 0x1.f4bff33b99babp-24, -0x1.7e6cb4f6a3555p-26, 0x1.22cc9f2ed6981p-28,
  -0x1.b8618d6933237p-31, 0x1.4c2d60e91a08ap-33, -0x1.f2aba3f4d6527p-36, 0x1.70c1eb8732874p-38, -0x1.141fbbdb463p-40,
  0x1.e0af784b9b5f9p-43, -0x1.5877afdd4012dp-45, 0x1.494bb2ce2924fp-5, 0x1.4b962e20fb3f7p-59, -0x1.76711f8b6cf4dp-8,
  0x1.b2d9c3e90b0ebp-62, 0x1.a8b73429cebf8p-11, -0x1.e08bef3ab55aap-14, 0x1.0f30b59c0a7fap-16, -0x1.3156aeb7c51d1p-19,
  0x1.56f43e640be35p-22, -0x1.8046e7d4f8fb5p-25, 0x1.ad8ce48c15adcp-28, -0x1.df04be83983ffp-31, 0x1.0a7971af9653cp-33,
  -0x1.27c9a6ec23388p-36, 0x1.46b050f31d40dp-39, -0x1.6832d1f00dafcp-42, 0x1.ae71f35790076p-45,
  -0x1.e507143b06d2fp-48, 0x1.cd9bc89b73548p-6, -0x1.b3f41135fedfcp-65, -0x1.705e8c068804fp-8, 0x1.fbb59099157b4p-66,
  0x1.259993494e452p-10, -0x1.d36fe3dd9033fp-13, 0x1.73a4ded445a9dp-15, -0x1.271eee80f2af6p-17, 0x1.d42321ee139afp-20,
  -0x1.72d795ab2e2cp-22, 0x1.2569beeae4d2cp-24, -0x1.cfbdd566dcdb2p-27, 0x1.6e076026937f5p-29, -0x1.2090bcdb4de09p-31,
  0x1.c6b34beb65d8dp-34, -0x1.6587530a3ae59p-36, 0x1.14cc1a9584cf8p-38, -0x1.b3d98f1b0d8bap-41, 0x1.9b0b9d288c84ep-43,
  -0x1.3c73a531f9b15p-45, 0x1.49ebde7878139p-6, -0x1.06bd96336916dp-61, -0x1.7892d6052da5cp-9, 0x1.494455fd27482p-65,
  0x1.ad8ccfc089fdfp-12, -0x1.e9ab4c8d1c678p-15, 0x1.16ecc5114e061p-17, -0x1.3d8fbf0484ed9p-20, 0x1.69529195e3461p-23,
  -0x1.9adb10fc9b8dfp-26, 0x1.d2e2def64b2eep-29, -0x1.091ce02d09771p-31, 0x1.2ce7f38c3a561p-34,
  -0x1.555211feba2e9p-37, 0x1.81c75754488bap-40, -0x1.b449a20e61579p-43, 0x1.0cf6f4d1019fcp-45, -0x1.36384071000dep-48};
static const unsigned char __ftl_erfc_off[17] = {0, 17, 33, 48, 63, 78, 92, 106, 119, 132, 145, 158, 175, 195, 213, 233, 251};
static double __ftl_erf_near0(double x, double* lo) {
  const double c0h = 0x1.20dd750429b6dp+0, c0l = 0x1.1ae3a914fed86p-56;
  const double c1h = -0x1.812746b0379e7p-2, c1l = 0x1.ee12e49cab6fcp-57;
  double sh = c0h, sl = c0l;
  if (__builtin_fabs(x) >= 0x1p-260) {
    double y = x * x, ye = __builtin_fma(x, x, -y), p = __ftl_erf_coeffs[12];
    for (int i = 11; i >= 0; i--) p = __builtin_fma(p, y, __ftl_erf_coeffs[i]);
    double m = c1h * y, me = __builtin_fma(c1h, y, -m);
    sh = c0h + m, sl = ((c0h - sh) + m) + (c0l + me + c1h * ye + c1l * y + y * y * p);
  }
  double h = x * sh;
  *lo = __builtin_fma(x, sh, -h) + x * sl;
  return h;
}
static double __ftl_erfc_dd(double x, int* k, double* lo) {
  int i;
  double mid, ih;
  if (x < 6) i = (int)(x * 2) - 1, mid = i * 0.5 + 0.75, ih = 4;
  else if (x < 8) i = 11, mid = 7, ih = 1;
  else if (x < 12) i = 12, mid = 10, ih = 0.5;
  else if (x < 16) i = 13, mid = 14, ih = 0.5;
  else if (x < 24) i = 14, mid = 20, ih = 0.25;
  else i = 15, mid = 28, ih = 0.25;
  const double* c = __ftl_erfc_coeffs + __ftl_erfc_off[i];
  int n = __ftl_erfc_off[i + 1] - __ftl_erfc_off[i] - 4;
  double t = (x - mid) * ih, p = c[4 + n - 1];
  for (int j = n - 2; j >= 0; j--) p = __builtin_fma(p, t, c[4 + j]);
  double m = c[2] * t, me = __builtin_fma(c[2], t, -m), fh = c[0] + m, v = fh - c[0];
  double fl = ((c[0] - (fh - v)) + (m - v)) + (c[1] + me + c[3] * t + t * t * p);
  double q = x * x, qe = __builtin_fma(x, x, -q), el, eh = __ftl_hy_exp(-q, -qe, k, &el);
  double h = eh * fh;
  *lo = __builtin_fma(eh, fh, -h) + (eh * fl + el * fh);
  return h;
}
double erf(double x) {
  double ax = __builtin_fabs(x), s = __builtin_copysign(1.0, x), l, h;
  if (x != x) return x + x;
  if (x == 0) return x;
  if (ax < 0x1p-900) {
    h = __ftl_erf_near0(x * 0x1p128, &l);
    return __ftl_hy_round_scaled(h, l, -128);
  }
  if (ax < 0.5) return h = __ftl_erf_near0(x, &l), h + l;
  if (ax == __builtin_inf()) return s;
  if (ax >= 6) return s - s * __ftl_opaque(0x1p-60);
  int k;
  h = __ftl_erfc_dd(ax, &k, &l);
  h = __ftl_hy_ldexp(h, k), l = __ftl_hy_ldexp(l, k);
  double r = 1 - h, rl = ((1 - r) - h) - l;
  return s * r + s * rl;
}
double erfc(double x) {
  double ax = __builtin_fabs(x), l, h;
  if (x != x) return x + x;
  if (ax < 0x1p-60) return 1 - x;
  if (ax < 0.5) {
    h = __ftl_erf_near0(x, &l);
    double r = 1 - h;
    return r + (((1 - r) - h) - l);
  }
  if (ax == __builtin_inf()) return x > 0 ? 0 : 2;
  if (x <= -6) return 2 - __ftl_opaque(0x1p-60);
  if (x >= 0x1.b39dc41e48bfdp+4) return errno = 34, __ftl_uflow(0);
  int k;
  h = __ftl_erfc_dd(ax, &k, &l);
  if (x < 0) {
    h = __ftl_hy_ldexp(h, k), l = __ftl_hy_ldexp(l, k);
    double r = 2 - h;
    return r + (((2 - r) - h) - l);
  }
  double r = __ftl_hy_round_scaled(h, l, k);
  if (r < 0x1p-1022) errno = 34;
  return r;
}
