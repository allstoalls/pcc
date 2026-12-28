// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

/* exp, exp2, exp10, log, log2, pow (and math.c's 2^(k/128) table; math_float.c's sinf, cosf, expf, exp2f, logf,
   log2f, powf): the algorithms, tables and polynomials of Arm's optimized-routines (math/scalar/ha/exp.c, exp2.c,
   exp10.c, log.c, log2.c, pow.c, ../exp_data.c, log_data.c, log2_data.c, pow_log_data.c; sinf.c, cosf.c,
   sincosf.c, ../sincosf_data.c, expf.c, exp2f.c, exp2f_data.c, logf.c, logf_data.c, log2f.c, log2f_data.c,
   powf.c, powf_log2_data.c), re-expressed for FTLC. Copyright (c) 2017-2026, Arm Limited.
   SPDX-License-Identifier: MIT OR Apache-2.0 WITH LLVM-exception */
static void __ftl_force_underflow(void) { __ftl_force_eval(__ftl_opaque(0x1p-1022) * 0x1p-1022); }
static double __ftl_exp_uflow(double tmp, unsigned long long sbits) {
  union { unsigned long long u; double d; } s;
  s.u = sbits + (1022ull << 52);
  double scale = s.d, y = scale + scale * tmp;
  if (y < 1.0) {
    double lo = scale - y + scale * tmp, hi = 1.0 + y;
    lo = 1.0 - hi + y + lo;
    y = (hi + lo) - 1.0;
    if (y == 0.0) y = 0.0;
    __ftl_force_underflow();
  }
  return 0x1p-1022 * y;
}
static double __ftl_exp_special(double tmp, unsigned long long sbits, unsigned long long ki, int two) {
  if ((ki & 0x80000000) == 0) {
    union { unsigned long long u; double d; } s;
    s.u = sbits - ((two ? 1ull : 1009ull) << 52);
    return two ? 2 * (s.d + s.d * tmp) : 0x1p1009 * fma(s.d, tmp, s.d);
  }
  return __ftl_exp_uflow(tmp, sbits);
}
//@expand
#define __FTL_EXP_CORE(name, FMA)                                                              \
  static double name(double x) {                                                                    \
    union { double d; unsigned long long u; } b = {x}, kb, tl, sc;                                  \
    unsigned abstop = (unsigned)(b.u >> 52) & 0x7ff;                                                 \
    if (abstop - 0x3c9 >= 0x408 - 0x3c9) {                                                           \
      if (abstop - 0x3c9 >= 0x80000000) return 1.0 + x;                                              \
      if (abstop >= 0x409) {                                                                         \
        if (b.u == 0xfff0000000000000ull) return 0.0;                                                \
        if (abstop >= 0x7ff) return 1.0 + x;                                                         \
        return b.u >> 63 ? __ftl_uflow(0) : __ftl_oflow(0);                                          \
      }                                                                                              \
      abstop = 0;                                                                                    \
    }                                                                                                \
    double kd = FMA(0x1.71547652b82fep0 * 128, x, 0x1.8p52);                                         \
    kb.d = kd;                                                                                       \
    kd -= 0x1.8p52;                                                                                  \
    double r = FMA(kd, -0x1.cf79abc9e3b3ap-47, FMA(kd, -0x1.62e42fefa0000p-8, x));                   \
    const unsigned long long* T = __ftl_exp_tab();                                                   \
    unsigned long long idx = 2 * (kb.u % 128), sbits = T[idx + 1] + (kb.u << 45);                    \
    tl.u = T[idx];                                                                                   \
    double r2 = r * r;                                                                               \
    double tmp = FMA(r2 * r2, FMA(r, 0x1.1111167a4d017p-7, 0x1.55555cf172b91p-5),                     \
                     FMA(r2, FMA(r, 0x1.555555555543cp-3, 0x1.ffffffffffdbdp-2), tl.d + r));          \
    if (abstop == 0) return __ftl_exp_special(tmp, sbits, kb.u, 0);                                   \
    sc.u = sbits;                                                                                    \
    return FMA(sc.d, tmp, sc.d);                                                                     \
  }
__FTL_EXP_CORE(__ftl_exp_hw, __builtin_ftl_fma)
__FTL_EXP_CORE(__ftl_exp_sw, __FTL_SW_FMA)
double exp2(double x) {
  union { double d; unsigned long long u; } b = {x}, kb, tl, sc;
  unsigned abstop = (unsigned)(b.u >> 52) & 0x7ff;
  if (abstop - 0x3c9 >= 0x408 - 0x3c9) {
    if (abstop - 0x3c9 >= 0x80000000) return 1.0 + x;
    if (abstop >= 0x409) {
      if (b.u == 0xfff0000000000000ull) return 0.0;
      if (abstop >= 0x7ff) return 1.0 + x;
      if (!(b.u >> 63)) return __ftl_oflow(0);
      if (b.u >= 0xc090cc0000000000ull) return __ftl_uflow(0);
    }
    if (2 * b.u > 2 * 0x408d000000000000ull) abstop = 0;
  }
  double kd = x + 0x1.8p52 / 128;
  kb.d = kd;
  kd -= 0x1.8p52 / 128;
  double r = x - kd;
  const unsigned long long* T = __ftl_exp_tab();
  unsigned long long idx = 2 * (kb.u % 128), sbits = T[idx + 1] + (kb.u << 45);
  tl.u = T[idx];
  double r2 = r * r;
  double tmp = tl.d + r * 0x1.62e42fefa39efp-1 + r2 * (0x1.ebfbdff82c424p-3 + r * 0x1.c6b08d70cf4b5p-5) +
               r2 * r2 * (0x1.3b2abd24650ccp-7 + r * 0x1.5d7e09b4e3a84p-10);
  if (abstop == 0) return __ftl_exp_special(tmp, sbits, kb.u, 1);
  sc.u = sbits;
  return sc.d + sc.d * tmp;
}
//@expand
#define __FTL_LOG_CORE(name, FMA)                                                                \
  static double name(double x) {                                                                    \
    union { double d; unsigned long long u; } b = {x}, zb;                                          \
    unsigned long long ix = b.u;                                                                    \
    unsigned top = (unsigned)(ix >> 48);                                                            \
    if (ix - 0x3fee000000000000ull < 0x3ff1090000000000ull - 0x3fee000000000000ull) {               \
      if (ix == 0x3ff0000000000000ull) return 0;                                                    \
      double r = x - 1.0, r2 = r * r, r3 = r * r2;                                                  \
      double y = FMA(r3, FMA(r3, FMA(r3, -0x1.5521375d145cdp-4, FMA(r2, 0x1.78182f7afd085p-4,   \
                 FMA(r, -0x1.999eb43b068ffp-4, 0x1.c7184282ad6cap-4))), FMA(r2, -0x1.fffffa4423d65p-4,   \
                 FMA(r, 0x1.24924a344de3p-3, -0x1.55555556745a7p-3))), FMA(r2, 0x1.999999995dd0cp-3,     \
                 FMA(r, -0x1.ffffffffffdcbp-3, 0x1.5555555555577p-2)));                              \
      double rhi = r + r * 0x1p27 - r * 0x1p27, rlo = r - rhi, rr = rhi * rhi;                      \
      double hi = FMA(rr, -0x1p-1, r), lo = FMA(rr, -0x1p-1, r - hi);                               \
      lo = FMA(-0x1p-1 * rlo, rhi + r, lo);                                                         \
      return FMA(r3, y, lo) + hi;                                                                   \
    }                                                                                               \
    if (top - 0x0010 >= 0x7ff0 - 0x0010) {                                                          \
      if (ix * 2 == 0) return -1.0 / __ftl_opaque(0.0);                                             \
      if (ix == 0x7ff0000000000000ull) return x;                                                    \
      if ((top & 0x8000) || (top & 0x7ff0) == 0x7ff0) return x != x ? x + x : (x - x) / (x - x);   \
      b.d = x * 0x1p52;                                                                             \
      ix = b.u - (52ULL << 52);                                                                     \
    }                                                                                               \
    const double* T = __ftl_log_tab();                                                              \
    unsigned long long tmp = ix - 0x3fe6000000000000ull;                                            \
    int i = (int)((tmp >> 45) % 128);                                                               \
    double kd = (double)((long long)tmp >> 52);                                                     \
    zb.u = ix - (tmp & 0xfffULL << 52);                                                             \
    double r = FMA(zb.d, T[2 * i], -1.0);                                                           \
    double w = FMA(kd, 0x1.62e42fefa3800p-1, T[2 * i + 1]), hi = w + r;                             \
    double lo = FMA(kd, 0x1.ef35793c76730p-45, w - hi + r), r2 = r * r;                             \
    double p = FMA(r2, FMA(r, -0x1.55575e506c89fp-3, 0x1.999b324f10111p-3), FMA(r, -0x1.fffffffeb459p-3, 0x1.555555551305bp-2)); \
    return FMA(r * r2, p, FMA(r2, -0x1.0000000000001p-1, lo)) + hi;                                 \
  }
static const double* __ftl_log_tab(void) {
  static const double t[256] = {
    0x1.734f0c3e0de9fp+0, -0x1.7cc7f79e69000p-2, 0x1.713786a2ce91fp+0, -0x1.76feec20d0000p-2,
    0x1.6f26008fab5a0p+0, -0x1.713e31351e000p-2, 0x1.6d1a61f138c7dp+0, -0x1.6b85b38287800p-2,
    0x1.6b1490bc5b4d1p+0, -0x1.65d5590807800p-2, 0x1.69147332f0cbap+0, -0x1.602d076180000p-2,
    0x1.6719f18224223p+0, -0x1.5a8ca86909000p-2, 0x1.6524f99a51ed9p+0, -0x1.54f4356035000p-2,
    0x1.63356aa8f24c4p+0, -0x1.4f637c36b4000p-2, 0x1.614b36b9ddc14p+0, -0x1.49da7fda85000p-2,
    0x1.5f66452c65c4cp+0, -0x1.445923989a800p-2, 0x1.5d867b5912c4fp+0, -0x1.3edf439b0b800p-2,
    0x1.5babccb5b90dep+0, -0x1.396ce448f7000p-2, 0x1.59d61f2d91a78p+0, -0x1.3401e17bda000p-2,
    0x1.5805612465687p+0, -0x1.2e9e2ef468000p-2, 0x1.56397cee76bd3p+0, -0x1.2941b3830e000p-2,
    0x1.54725e2a77f93p+0, -0x1.23ec58cda8800p-2, 0x1.52aff42064583p+0, -0x1.1e9e129279000p-2,
    0x1.50f22dbb2bddfp+0, -0x1.1956d2b48f800p-2, 0x1.4f38f4734ded7p+0, -0x1.141679ab9f800p-2,
    0x1.4d843cfde2840p+0, -0x1.0edd094ef9800p-2, 0x1.4bd3ec078a3c8p+0, -0x1.09aa518db1000p-2,
    0x1.4a27fc3e0258ap+0, -0x1.047e65263b800p-2, 0x1.4880524d48434p+0, -0x1.feb224586f000p-3,
    0x1.46dce1b192d0bp+0, -0x1.f474a7517b000p-3, 0x1.453d9d3391854p+0, -0x1.ea4443d103000p-3,
    0x1.43a2744b4845ap+0, -0x1.e020d44e9b000p-3, 0x1.420b54115f8fbp+0, -0x1.d60a22977f000p-3,
    0x1.40782da3ef4b1p+0, -0x1.cc00104959000p-3, 0x1.3ee8f5d57fe8fp+0, -0x1.c202956891000p-3,
    0x1.3d5d9a00b4ce9p+0, -0x1.b81178d811000p-3, 0x1.3bd60c010c12bp+0, -0x1.ae2c9ccd3d000p-3,
    0x1.3a5242b75dab8p+0, -0x1.a45402e129000p-3, 0x1.38d22cd9fd002p+0, -0x1.9a877681df000p-3,
    0x1.3755bc5847a1cp+0, -0x1.90c6d69483000p-3, 0x1.35dce49ad36e2p+0, -0x1.87120a645c000p-3,
    0x1.34679984dd440p+0, -0x1.7d68fb4143000p-3, 0x1.32f5cceffcb24p+0, -0x1.73cb83c627000p-3,
    0x1.3187775a10d49p+0, -0x1.6a39a9b376000p-3, 0x1.301c8373e3990p+0, -0x1.60b3154b7a000p-3,
    0x1.2eb4ebb95f841p+0, -0x1.5737d76243000p-3, 0x1.2d50a0219a9d1p+0, -0x1.4dc7b8fc23000p-3,
    0x1.2bef9a8b7fd2ap+0, -0x1.4462c51d20000p-3, 0x1.2a91c7a0c1babp+0, -0x1.3b08abc830000p-3,
    0x1.293726014b530p+0, -0x1.31b996b490000p-3, 0x1.27dfa5757a1f5p+0, -0x1.2875490a44000p-3,
    0x1.268b39b1d3bbfp+0, -0x1.1f3b9f879a000p-3, 0x1.2539d838ff5bdp+0, -0x1.160c8252ca000p-3,
    0x1.23eb7aac9083bp+0, -0x1.0ce7f57f72000p-3, 0x1.22a012ba940b6p+0, -0x1.03cdc49fea000p-3,
    0x1.2157996cc4132p+0, -0x1.f57bdbc4b8000p-4, 0x1.201201dd2fc9bp+0, -0x1.e370896404000p-4,
    0x1.1ecf4494d480bp+0, -0x1.d17983ef94000p-4, 0x1.1d8f5528f6569p+0, -0x1.bf9674ed8a000p-4,
    0x1.1c52311577e7cp+0, -0x1.adc79202f6000p-4, 0x1.1b17c74cb26e9p+0, -0x1.9c0c3e7288000p-4,
    0x1.19e010c2c1ab6p+0, -0x1.8a646b372c000p-4, 0x1.18ab07bb670bdp+0, -0x1.78d01b3ac0000p-4,
    0x1.1778a25efbcb6p+0, -0x1.674f145380000p-4, 0x1.1648d354c31dap+0, -0x1.55e0e6d878000p-4,
    0x1.151b990275fddp+0, -0x1.4485cdea1e000p-4, 0x1.13f0ea432d24cp+0, -0x1.333d94d6aa000p-4,
    0x1.12c8b7210f9dap+0, -0x1.22079f8c56000p-4, 0x1.11a3028ecb531p+0, -0x1.10e4698622000p-4,
    0x1.107fbda8434afp+0, -0x1.ffa6c6ad20000p-5, 0x1.0f5ee0f4e6bb3p+0, -0x1.dda8d4a774000p-5,
    0x1.0e4065d2a9fcep+0, -0x1.bbcece4850000p-5, 0x1.0d244632ca521p+0, -0x1.9a1894012c000p-5,
    0x1.0c0a77ce2981ap+0, -0x1.788583302c000p-5, 0x1.0af2f83c636d1p+0, -0x1.5715e67d68000p-5,
    0x1.09ddb98a01339p+0, -0x1.35c8a49658000p-5, 0x1.08cabaf52e7dfp+0, -0x1.149e364154000p-5,
    0x1.07b9f2f4e28fbp+0, -0x1.e72c082eb8000p-6, 0x1.06ab58c358f19p+0, -0x1.a55f152528000p-6,
    0x1.059eea5ecf92cp+0, -0x1.63d62cf818000p-6, 0x1.04949cdd12c90p+0, -0x1.228fb8caa0000p-6,
    0x1.038c6c6f0ada9p+0, -0x1.c317b20f90000p-7, 0x1.02865137932a9p+0, -0x1.419355daa0000p-7,
    0x1.0182427ea7348p+0, -0x1.81203c2ec0000p-8, 0x1.008040614b195p+0, -0x1.0040979240000p-9,
    0x1.fe01ff726fa1ap-1, 0x1.feff384900000p-9, 0x1.fa11cc261ea74p-1, 0x1.7dc41353d0000p-7,
    0x1.f6310b081992ep-1, 0x1.3cea3c4c28000p-6, 0x1.f25f63ceeadcdp-1, 0x1.b9fc114890000p-6,
    0x1.ee9c8039113e7p-1, 0x1.1b0d8ce110000p-5, 0x1.eae8078cbb1abp-1, 0x1.58a5bd001c000p-5,
    0x1.e741aa29d0c9bp-1, 0x1.95c8340d88000p-5, 0x1.e3a91830a99b5p-1, 0x1.d276aef578000p-5,
    0x1.e01e009609a56p-1, 0x1.07598e598c000p-4, 0x1.dca01e577bb98p-1, 0x1.253f5e30d2000p-4,
    0x1.d92f20b7c9103p-1, 0x1.42edd8b380000p-4, 0x1.d5cac66fb5ccep-1, 0x1.606598757c000p-4,
    0x1.d272caa5ede9dp-1, 0x1.7da76356a0000p-4, 0x1.cf26e3e6b2ccdp-1, 0x1.9ab434e1c6000p-4,
    0x1.cbe6da2a77902p-1, 0x1.b78c7bb0d6000p-4, 0x1.c8b266d37086dp-1, 0x1.d431332e72000p-4,
    0x1.c5894bd5d5804p-1, 0x1.f0a3171de6000p-4, 0x1.c26b533bb9f8cp-1, 0x1.067152b914000p-3,
    0x1.bf583eeece73fp-1, 0x1.147858292b000p-3, 0x1.bc4fd75db96c1p-1, 0x1.2266ecdca3000p-3,
    0x1.b951e0c864a28p-1, 0x1.303d7a6c55000p-3, 0x1.b65e2c5ef3e2cp-1, 0x1.3dfc33c331000p-3,
    0x1.b374867c9888bp-1, 0x1.4ba366b7a8000p-3, 0x1.b094b211d304ap-1, 0x1.5933928d1f000p-3,
    0x1.adbe885f2ef7ep-1, 0x1.66acd2418f000p-3, 0x1.aaf1d31603da2p-1, 0x1.740f8ec669000p-3,
    0x1.a82e63fd358a7p-1, 0x1.815c0f51af000p-3, 0x1.a5740ef09738bp-1, 0x1.8e92954f68000p-3,
    0x1.a2c2a90ab4b27p-1, 0x1.9bb3602f84000p-3, 0x1.a01a01393f2d1p-1, 0x1.a8bed1c2c0000p-3,
    0x1.9d79f24db3c1bp-1, 0x1.b5b515c01d000p-3, 0x1.9ae2505c7b190p-1, 0x1.c2967ccbcc000p-3,
    0x1.9852ef297ce2fp-1, 0x1.cf635d5486000p-3, 0x1.95cbaeea44b75p-1, 0x1.dc1bd3446c000p-3,
    0x1.934c69de74838p-1, 0x1.e8c01b8cfe000p-3, 0x1.90d4f2f6752e6p-1, 0x1.f5509c0179000p-3,
    0x1.8e6528effd79dp-1, 0x1.00e6c121fb800p-2, 0x1.8bfce9fcc007cp-1, 0x1.071b80e93d000p-2,
    0x1.899c0dabec30ep-1, 0x1.0d46b9e867000p-2, 0x1.87427aa2317fbp-1, 0x1.13687334bd000p-2,
    0x1.84f00acb39a08p-1, 0x1.1980d67234800p-2, 0x1.82a49e8653e55p-1, 0x1.1f8ffe0cc8000p-2,
    0x1.8060195f40260p-1, 0x1.2595fd7636800p-2, 0x1.7e22563e0a329p-1, 0x1.2b9300914a800p-2,
    0x1.7beb377dcb5adp-1, 0x1.3187210436000p-2, 0x1.79baa679725c2p-1, 0x1.377266dec1800p-2,
    0x1.77907f2170657p-1, 0x1.3d54ffbaf3000p-2, 0x1.756cadbd6130cp-1, 0x1.432eee32fe000p-2,
  };
  return t;
}
__FTL_LOG_CORE(__ftl_log_hw, __builtin_ftl_fma)
__FTL_LOG_CORE(__ftl_log_sw, __FTL_SW_FMA)
static const double* __ftl_log2_tab(void) {
  static const double t[128] = {
    0x1.724286bb1acf8p+0, -0x1.1095feecdb000p-1, 0x1.6e1f766d2cca1p+0, -0x1.08494bd76d000p-1,
    0x1.6a13d0e30d48ap+0, -0x1.00143aee8f800p-1, 0x1.661ec32d06c85p+0, -0x1.efec5360b4000p-2,
    0x1.623fa951198f8p+0, -0x1.dfdd91ab7e000p-2, 0x1.5e75ba4cf026cp+0, -0x1.cffae0cc79000p-2,
    0x1.5ac055a214fb8p+0, -0x1.c043811fda000p-2, 0x1.571ed0f166e1ep+0, -0x1.b0b67323ae000p-2,
    0x1.53909590bf835p+0, -0x1.a152f5a2db000p-2, 0x1.5014fed61adddp+0, -0x1.9217f5af86000p-2,
    0x1.4cab88e487bd0p+0, -0x1.8304db0719000p-2, 0x1.49539b4334feep+0, -0x1.74189f9a9e000p-2,
    0x1.460cbdfafd569p+0, -0x1.6552bb5199000p-2, 0x1.42d664ee4b953p+0, -0x1.56b23a29b1000p-2,
    0x1.3fb01111dd8a6p+0, -0x1.483650f5fa000p-2, 0x1.3c995b70c5836p+0, -0x1.39de937f6a000p-2,
    0x1.3991c4ab6fd4ap+0, -0x1.2baa1538d6000p-2, 0x1.3698e0ce099b5p+0, -0x1.1d98340ca4000p-2,
    0x1.33ae48213e7b2p+0, -0x1.0fa853a40e000p-2, 0x1.30d191985bdb1p+0, -0x1.01d9c32e73000p-2,
    0x1.2e025cab271d7p+0, -0x1.e857da2fa6000p-3, 0x1.2b404cf13cd82p+0, -0x1.cd3c8633d8000p-3,
    0x1.288b02c7ccb50p+0, -0x1.b26034c14a000p-3, 0x1.25e2263944de5p+0, -0x1.97c1c2f4fe000p-3,
    0x1.234563d8615b1p+0, -0x1.7d6023f800000p-3, 0x1.20b46e33eaf38p+0, -0x1.633a71a05e000p-3,
    0x1.1e2eefdcda3ddp+0, -0x1.494f5e9570000p-3, 0x1.1bb4a580b3930p+0, -0x1.2f9e424e0a000p-3,
    0x1.19453847f2200p+0, -0x1.162595afdc000p-3, 0x1.16e06c0d5d73cp+0, -0x1.f9c9a75bd8000p-4,
    0x1.1485f47b7e4c2p+0, -0x1.c7b575bf9c000p-4, 0x1.12358ad0085d1p+0, -0x1.960c60ff48000p-4,
    0x1.0fef00f532227p+0, -0x1.64ce247b60000p-4, 0x1.0db2077d03a8fp+0, -0x1.33f78b2014000p-4,
    0x1.0b7e6d65980d9p+0, -0x1.0387d1a42c000p-4, 0x1.0953efe7b408dp+0, -0x1.a6f9208b50000p-5,
    0x1.07325cac53b83p+0, -0x1.47a954f770000p-5, 0x1.05197e40d1b5cp+0, -0x1.d23a8c50c0000p-6,
    0x1.03091c1208ea2p+0, -0x1.16a2629780000p-6, 0x1.0101025b37e21p+0, -0x1.720f8d8e80000p-8,
    0x1.fc07ef9caa76bp-1, 0x1.6fe53b1500000p-7, 0x1.f4465d3f6f184p-1, 0x1.11ccce10f8000p-5,
    0x1.ecc079f84107fp-1, 0x1.c4dfc8c8b8000p-5, 0x1.e573a99975ae8p-1, 0x1.3aa321e574000p-4,
    0x1.de5d6f0bd3de6p-1, 0x1.918a0d08b8000p-4, 0x1.d77b681ff38b3p-1, 0x1.e72e9da044000p-4,
    0x1.d0cb5724de943p-1, 0x1.1dcd2507f6000p-3, 0x1.ca4b2dc0e7563p-1, 0x1.476ab03dea000p-3,
    0x1.c3f8ee8d6cb51p-1, 0x1.7074377e22000p-3, 0x1.bdd2b4f020c4cp-1, 0x1.98ede8ba94000p-3,
    0x1.b7d6c006015cap-1, 0x1.c0db86ad2e000p-3, 0x1.b20366e2e338fp-1, 0x1.e840aafcee000p-3,
    0x1.ac57026295039p-1, 0x1.0790ab4678000p-2, 0x1.a6d01bc2731ddp-1, 0x1.1ac056801c000p-2,
    0x1.a16d3bc3ff18bp-1, 0x1.2db11d4fee000p-2, 0x1.9c2d14967feadp-1, 0x1.406464ec58000p-2,
    0x1.970e4f47c9902p-1, 0x1.52dbe093af000p-2, 0x1.920fb3982bcf2p-1, 0x1.651902050d000p-2,
    0x1.8d30187f759f1p-1, 0x1.771d2cdeaf000p-2, 0x1.886e5ebb9f66dp-1, 0x1.88e9c857d9000p-2,
    0x1.83c97b658b994p-1, 0x1.9a80155e16000p-2, 0x1.7f405ffc61022p-1, 0x1.abe186ed3d000p-2,
    0x1.7ad22181415cap-1, 0x1.bd0f2aea0e000p-2, 0x1.767dcf99eff8cp-1, 0x1.ce0a43dbf4000p-2,
  };
  return t;
}
//@expand
#define __FTL_LOG2_CORE(name, FMA)                                                                  \
  static double name(double x) {                                                                    \
    union { double d; unsigned long long u; } b = {x}, zb;                                          \
    unsigned long long ix = b.u;                                                                    \
    unsigned top = (unsigned)(ix >> 48);                                                            \
    if (ix - 0x3feea4af00000000ull < 0x3ff0b55900000000ull - 0x3feea4af00000000ull) {                                                                     \
      if (ix == 0x3ff0000000000000ull) return 0;                                                    \
      double r = x - 1.0, hi = 0x1.7154765200000p+0 * r;                                            \
      double lo = FMA(0x1.705fc2eefa200p-33, r, FMA(0x1.7154765200000p+0, r, -hi));                 \
      double r2 = r * r, r4 = r2 * r2, p0 = FMA(0x1.ec709dc3a03f7p-2, r, -0x1.71547652b82fep-1);    \
      double y = FMA(p0, r2, hi);                                                                   \
      lo = FMA(p0, r2, hi - y) + lo;                                                                \
      double p = FMA(FMA(FMA(0x1.0b32f285aee66p-3, r, -0x1.289e4a72c383cp-3), r2,                    \
                         FMA(0x1.484d154f01b4ap-3, r, -0x1.7153fbc64a79bp-3)), r4,                    \
                     FMA(FMA(0x1.a61761ec4e736p-3, r, -0x1.ec709dd768fe5p-3), r2,                     \
                         FMA(0x1.2776c50f05be4p-2, r, -0x1.71547652b7c3fp-2)));                       \
      return y + FMA(p, r4, lo);                                                                    \
    }                                                                                               \
    if (top - 0x0010 >= 0x7ff0 - 0x0010) {                                                          \
      if (ix * 2 == 0) return -1.0 / __ftl_opaque(0.0);                                             \
      if (ix == 0x7ff0000000000000ull) return x;                                                    \
      if ((top & 0x8000) || (top & 0x7ff0) == 0x7ff0) return x != x ? x + x : (x - x) / (x - x);   \
      b.d = x * 0x1p52;                                                                             \
      ix = b.u - (52ULL << 52);                                                                     \
    }                                                                                               \
    const double* T = __ftl_log2_tab();                                                             \
    unsigned long long tmp = ix - 0x3fe6000000000000ull;                                            \
    int i = (int)((tmp >> 46) % 64);                                                                \
    double kd = (double)((long long)tmp >> 52);                                                     \
    zb.u = ix - (tmp & 0xfffULL << 52);                                                             \
    double r = FMA(zb.d, T[2 * i], -1.0), t1 = 0x1.7154765200000p+0 * r;                            \
    double t2 = FMA(0x1.705fc2eefa200p-33, r, FMA(0x1.7154765200000p+0, r, -t1));                   \
    double t3 = T[2 * i + 1] + kd, hi = t1 + t3, lo = ((t3 - hi) + t1) + t2;                        \
    double r2 = r * r, r4 = r2 * r2;                                                                \
    double p = FMA(FMA(0x1.a6225e117f92ep-3, r, -0x1.ec7b328ea92bcp-3), r4,                          \
                   FMA(FMA(0x1.2776c50034c48p-2, r, -0x1.7154764702ffbp-2), r2,                       \
                       FMA(0x1.ec709dc3a04bep-2, r, -0x1.71547652b8339p-1)));                         \
    return FMA(r2, p, lo) + hi;                                                                     \
  }
__FTL_LOG2_CORE(__ftl_log2_hw, __builtin_ftl_fma)
__FTL_LOG2_CORE(__ftl_log2_sw, __FTL_SW_FMA)
static const double* __ftl_pow_tab(void) {
  static const double t[384] = {
    0x1.6a00000000000p+0, -0x1.62c82f2b9c800p-2, 0x1.ab42428375680p-48,
    0x1.6800000000000p+0, -0x1.5d1bdbf580800p-2, -0x1.ca508d8e0f720p-46,
    0x1.6600000000000p+0, -0x1.5767717455800p-2, -0x1.362a4d5b6506dp-45,
    0x1.6400000000000p+0, -0x1.51aad872df800p-2, -0x1.684e49eb067d5p-49,
    0x1.6200000000000p+0, -0x1.4be5f95777800p-2, -0x1.41b6993293ee0p-47,
    0x1.6000000000000p+0, -0x1.4618bc21c6000p-2, 0x1.3d82f484c84ccp-46,
    0x1.5e00000000000p+0, -0x1.404308686a800p-2, 0x1.c42f3ed820b3ap-50,
    0x1.5c00000000000p+0, -0x1.3a64c55694800p-2, 0x1.0b1c686519460p-45,
    0x1.5a00000000000p+0, -0x1.347dd9a988000p-2, 0x1.5594dd4c58092p-45,
    0x1.5800000000000p+0, -0x1.2e8e2bae12000p-2, 0x1.67b1e99b72bd8p-45,
    0x1.5600000000000p+0, -0x1.2895a13de8800p-2, 0x1.5ca14b6cfb03fp-46,
    0x1.5600000000000p+0, -0x1.2895a13de8800p-2, 0x1.5ca14b6cfb03fp-46,
    0x1.5400000000000p+0, -0x1.22941fbcf7800p-2, -0x1.65a242853da76p-46,
    0x1.5200000000000p+0, -0x1.1c898c1699800p-2, -0x1.fafbc68e75404p-46,
    0x1.5000000000000p+0, -0x1.1675cababa800p-2, 0x1.f1fc63382a8f0p-46,
    0x1.4e00000000000p+0, -0x1.1058bf9ae4800p-2, -0x1.6a8c4fd055a66p-45,
    0x1.4c00000000000p+0, -0x1.0a324e2739000p-2, -0x1.c6bee7ef4030ep-47,
    0x1.4a00000000000p+0, -0x1.0402594b4d000p-2, -0x1.036b89ef42d7fp-48,
    0x1.4a00000000000p+0, -0x1.0402594b4d000p-2, -0x1.036b89ef42d7fp-48,
    0x1.4800000000000p+0, -0x1.fb9186d5e4000p-3, 0x1.d572aab993c87p-47,
    0x1.4600000000000p+0, -0x1.ef0adcbdc6000p-3, 0x1.b26b79c86af24p-45,
    0x1.4400000000000p+0, -0x1.e27076e2af000p-3, -0x1.72f4f543fff10p-46,
    0x1.4200000000000p+0, -0x1.d5c216b4fc000p-3, 0x1.1ba91bbca681bp-45,
    0x1.4000000000000p+0, -0x1.c8ff7c79aa000p-3, 0x1.7794f689f8434p-45,
    0x1.4000000000000p+0, -0x1.c8ff7c79aa000p-3, 0x1.7794f689f8434p-45,
    0x1.3e00000000000p+0, -0x1.bc286742d9000p-3, 0x1.94eb0318bb78fp-46,
    0x1.3c00000000000p+0, -0x1.af3c94e80c000p-3, 0x1.a4e633fcd9066p-52,
    0x1.3a00000000000p+0, -0x1.a23bc1fe2b000p-3, -0x1.58c64dc46c1eap-45,
    0x1.3a00000000000p+0, -0x1.a23bc1fe2b000p-3, -0x1.58c64dc46c1eap-45,
    0x1.3800000000000p+0, -0x1.9525a9cf45000p-3, -0x1.ad1d904c1d4e3p-45,
    0x1.3600000000000p+0, -0x1.87fa06520d000p-3, 0x1.bbdbf7fdbfa09p-45,
    0x1.3400000000000p+0, -0x1.7ab890210e000p-3, 0x1.bdb9072534a58p-45,
    0x1.3400000000000p+0, -0x1.7ab890210e000p-3, 0x1.bdb9072534a58p-45,
    0x1.3200000000000p+0, -0x1.6d60fe719d000p-3, -0x1.0e46aa3b2e266p-46,
    0x1.3000000000000p+0, -0x1.5ff3070a79000p-3, -0x1.e9e439f105039p-46,
    0x1.3000000000000p+0, -0x1.5ff3070a79000p-3, -0x1.e9e439f105039p-46,
    0x1.2e00000000000p+0, -0x1.526e5e3a1b000p-3, -0x1.0de8b90075b8fp-45,
    0x1.2c00000000000p+0, -0x1.44d2b6ccb8000p-3, 0x1.70cc16135783cp-46,
    0x1.2c00000000000p+0, -0x1.44d2b6ccb8000p-3, 0x1.70cc16135783cp-46,
    0x1.2a00000000000p+0, -0x1.371fc201e9000p-3, 0x1.178864d27543ap-48,
    0x1.2800000000000p+0, -0x1.29552f81ff000p-3, -0x1.48d301771c408p-45,
    0x1.2600000000000p+0, -0x1.1b72ad52f6000p-3, -0x1.e80a41811a396p-45,
    0x1.2600000000000p+0, -0x1.1b72ad52f6000p-3, -0x1.e80a41811a396p-45,
    0x1.2400000000000p+0, -0x1.0d77e7cd09000p-3, 0x1.a699688e85bf4p-47,
    0x1.2400000000000p+0, -0x1.0d77e7cd09000p-3, 0x1.a699688e85bf4p-47,
    0x1.2200000000000p+0, -0x1.fec9131dbe000p-4, -0x1.575545ca333f2p-45,
    0x1.2000000000000p+0, -0x1.e27076e2b0000p-4, 0x1.a342c2af0003cp-45,
    0x1.2000000000000p+0, -0x1.e27076e2b0000p-4, 0x1.a342c2af0003cp-45,
    0x1.1e00000000000p+0, -0x1.c5e548f5bc000p-4, -0x1.d0c57585fbe06p-46,
    0x1.1c00000000000p+0, -0x1.a926d3a4ae000p-4, 0x1.53935e85baac8p-45,
    0x1.1c00000000000p+0, -0x1.a926d3a4ae000p-4, 0x1.53935e85baac8p-45,
    0x1.1a00000000000p+0, -0x1.8c345d631a000p-4, 0x1.37c294d2f5668p-46,
    0x1.1a00000000000p+0, -0x1.8c345d631a000p-4, 0x1.37c294d2f5668p-46,
    0x1.1800000000000p+0, -0x1.6f0d28ae56000p-4, -0x1.69737c93373dap-45,
    0x1.1600000000000p+0, -0x1.51b073f062000p-4, 0x1.f025b61c65e57p-46,
    0x1.1600000000000p+0, -0x1.51b073f062000p-4, 0x1.f025b61c65e57p-46,
    0x1.1400000000000p+0, -0x1.341d7961be000p-4, 0x1.c5edaccf913dfp-45,
    0x1.1400000000000p+0, -0x1.341d7961be000p-4, 0x1.c5edaccf913dfp-45,
    0x1.1200000000000p+0, -0x1.16536eea38000p-4, 0x1.47c5e768fa309p-46,
    0x1.1000000000000p+0, -0x1.f0a30c0118000p-5, 0x1.d599e83368e91p-45,
    0x1.1000000000000p+0, -0x1.f0a30c0118000p-5, 0x1.d599e83368e91p-45,
    0x1.0e00000000000p+0, -0x1.b42dd71198000p-5, 0x1.c827ae5d6704cp-46,
    0x1.0e00000000000p+0, -0x1.b42dd71198000p-5, 0x1.c827ae5d6704cp-46,
    0x1.0c00000000000p+0, -0x1.77458f632c000p-5, -0x1.cfc4634f2a1eep-45,
    0x1.0c00000000000p+0, -0x1.77458f632c000p-5, -0x1.cfc4634f2a1eep-45,
    0x1.0a00000000000p+0, -0x1.39e87b9fec000p-5, 0x1.502b7f526feaap-48,
    0x1.0a00000000000p+0, -0x1.39e87b9fec000p-5, 0x1.502b7f526feaap-48,
    0x1.0800000000000p+0, -0x1.f829b0e780000p-6, -0x1.980267c7e09e4p-45,
    0x1.0800000000000p+0, -0x1.f829b0e780000p-6, -0x1.980267c7e09e4p-45,
    0x1.0600000000000p+0, -0x1.7b91b07d58000p-6, -0x1.88d5493faa639p-45,
    0x1.0400000000000p+0, -0x1.fc0a8b0fc0000p-7, -0x1.f1e7cf6d3a69cp-50,
    0x1.0400000000000p+0, -0x1.fc0a8b0fc0000p-7, -0x1.f1e7cf6d3a69cp-50,
    0x1.0200000000000p+0, -0x1.fe02a6b100000p-8, -0x1.9e23f0dda40e4p-46,
    0x1.0200000000000p+0, -0x1.fe02a6b100000p-8, -0x1.9e23f0dda40e4p-46,
    0x1.0000000000000p+0, 0x0.0000000000000p+0, 0x0.0000000000000p+0,
    0x1.0000000000000p+0, 0x0.0000000000000p+0, 0x0.0000000000000p+0,
    0x1.fc00000000000p-1, 0x1.0101575890000p-7, -0x1.0c76b999d2be8p-46,
    0x1.f800000000000p-1, 0x1.0205658938000p-6, -0x1.3dc5b06e2f7d2p-45,
    0x1.f400000000000p-1, 0x1.8492528c90000p-6, -0x1.aa0ba325a0c34p-45,
    0x1.f000000000000p-1, 0x1.0415d89e74000p-5, 0x1.111c05cf1d753p-47,
    0x1.ec00000000000p-1, 0x1.466aed42e0000p-5, -0x1.c167375bdfd28p-45,
    0x1.e800000000000p-1, 0x1.894aa149fc000p-5, -0x1.97995d05a267dp-46,
    0x1.e400000000000p-1, 0x1.ccb73cdddc000p-5, -0x1.a68f247d82807p-46,
    0x1.e200000000000p-1, 0x1.eea31c006c000p-5, -0x1.e113e4fc93b7bp-47,
    0x1.de00000000000p-1, 0x1.1973bd1466000p-4, -0x1.5325d560d9e9bp-45,
    0x1.da00000000000p-1, 0x1.3bdf5a7d1e000p-4, 0x1.cc85ea5db4ed7p-45,
    0x1.d600000000000p-1, 0x1.5e95a4d97a000p-4, -0x1.c69063c5d1d1ep-45,
    0x1.d400000000000p-1, 0x1.700d30aeac000p-4, 0x1.c1e8da99ded32p-49,
    0x1.d000000000000p-1, 0x1.9335e5d594000p-4, 0x1.3115c3abd47dap-45,
    0x1.cc00000000000p-1, 0x1.b6ac88dad6000p-4, -0x1.390802bf768e5p-46,
    0x1.ca00000000000p-1, 0x1.c885801bc4000p-4, 0x1.646d1c65aacd3p-45,
    0x1.c600000000000p-1, 0x1.ec739830a2000p-4, -0x1.dc068afe645e0p-45,
    0x1.c400000000000p-1, 0x1.fe89139dbe000p-4, -0x1.534d64fa10afdp-45,
    0x1.c000000000000p-1, 0x1.1178e8227e000p-3, 0x1.1ef78ce2d07f2p-45,
    0x1.be00000000000p-1, 0x1.1aa2b7e23f000p-3, 0x1.ca78e44389934p-45,
    0x1.ba00000000000p-1, 0x1.2d1610c868000p-3, 0x1.39d6ccb81b4a1p-47,
    0x1.b800000000000p-1, 0x1.365fcb0159000p-3, 0x1.62fa8234b7289p-51,
    0x1.b400000000000p-1, 0x1.4913d8333b000p-3, 0x1.5837954fdb678p-45,
    0x1.b200000000000p-1, 0x1.527e5e4a1b000p-3, 0x1.633e8e5697dc7p-45,
    0x1.ae00000000000p-1, 0x1.6574ebe8c1000p-3, 0x1.9cf8b2c3c2e78p-46,
    0x1.ac00000000000p-1, 0x1.6f0128b757000p-3, -0x1.5118de59c21e1p-45,
    0x1.aa00000000000p-1, 0x1.7898d85445000p-3, -0x1.c661070914305p-46,
    0x1.a600000000000p-1, 0x1.8beafeb390000p-3, -0x1.73d54aae92cd1p-47,
    0x1.a400000000000p-1, 0x1.95a5adcf70000p-3, 0x1.7f22858a0ff6fp-47,
    0x1.a000000000000p-1, 0x1.a93ed3c8ae000p-3, -0x1.8724350562169p-45,
    0x1.9e00000000000p-1, 0x1.b31d8575bd000p-3, -0x1.c358d4eace1aap-47,
    0x1.9c00000000000p-1, 0x1.bd087383be000p-3, -0x1.d4bc4595412b6p-45,
    0x1.9a00000000000p-1, 0x1.c6ffbc6f01000p-3, -0x1.1ec72c5962bd2p-48,
    0x1.9600000000000p-1, 0x1.db13db0d49000p-3, -0x1.aff2af715b035p-45,
    0x1.9400000000000p-1, 0x1.e530effe71000p-3, 0x1.212276041f430p-51,
    0x1.9200000000000p-1, 0x1.ef5ade4dd0000p-3, -0x1.a211565bb8e11p-51,
    0x1.9000000000000p-1, 0x1.f991c6cb3b000p-3, 0x1.bcbecca0cdf30p-46,
    0x1.8c00000000000p-1, 0x1.07138604d5800p-2, 0x1.89cdb16ed4e91p-48,
    0x1.8a00000000000p-1, 0x1.0c42d67616000p-2, 0x1.7188b163ceae9p-45,
    0x1.8800000000000p-1, 0x1.1178e8227e800p-2, -0x1.c210e63a5f01cp-45,
    0x1.8600000000000p-1, 0x1.16b5ccbacf800p-2, 0x1.b9acdf7a51681p-45,
    0x1.8400000000000p-1, 0x1.1bf99635a6800p-2, 0x1.ca6ed5147bdb7p-45,
    0x1.8200000000000p-1, 0x1.214456d0eb800p-2, 0x1.a87deba46baeap-47,
    0x1.7e00000000000p-1, 0x1.2bef07cdc9000p-2, 0x1.a9cfa4a5004f4p-45,
    0x1.7c00000000000p-1, 0x1.314f1e1d36000p-2, -0x1.8e27ad3213cb8p-45,
    0x1.7a00000000000p-1, 0x1.36b6776be1000p-2, 0x1.16ecdb0f177c8p-46,
    0x1.7800000000000p-1, 0x1.3c25277333000p-2, 0x1.83b54b606bd5cp-46,
    0x1.7600000000000p-1, 0x1.419b423d5e800p-2, 0x1.8e436ec90e09dp-47,
    0x1.7400000000000p-1, 0x1.4718dc271c800p-2, -0x1.f27ce0967d675p-45,
    0x1.7200000000000p-1, 0x1.4c9e09e173000p-2, -0x1.e20891b0ad8a4p-45,
    0x1.7000000000000p-1, 0x1.522ae0738a000p-2, 0x1.ebe708164c759p-45,
    0x1.6e00000000000p-1, 0x1.57bf753c8d000p-2, 0x1.fadedee5d40efp-46,
    0x1.6c00000000000p-1, 0x1.5d5bddf596000p-2, -0x1.a0b2a08a465dcp-47,
  };
  return t;
}
static int __ftl_pow_checkint(unsigned long long iy) {
  int e = iy >> 52 & 0x7ff;
  if (e < 0x3ff) return 0;
  if (e > 0x3ff + 52) return 2;
  if (iy & ((1ULL << (0x3ff + 52 - e)) - 1)) return 0;
  if (iy & (1ULL << (0x3ff + 52 - e))) return 1;
  return 2;
}
static double __ftl_pow_special(double tmp, unsigned long long sbits, unsigned long long ki) {
  union { unsigned long long u; double d; } s;
  if ((ki & 0x80000000) == 0) {
    s.u = sbits - (1009ull << 52);
    return 0x1p1009 * fma(tmp, s.d, s.d);
  }
  s.u = sbits + (1022ull << 52);
  double scale = s.d, st = tmp * scale, y = scale + st;
  if (fabs(y) < 1.0) {
    double one = y < 0.0 ? -1.0 : 1.0, lo = st + (scale - y), hi = y + one;
    lo = lo + (y + (one - hi));
    y = (hi + lo) - one;
    if (y == 0.0) {
      s.u &= 0x8000000000000000ull;
      y = s.d;
    }
    __ftl_force_underflow();
  }
  return 0x1p-1022 * y;
}
//@expand
#define __FTL_POW_CORE(name, FMA)                                                                   \
  static double name(double y, unsigned long long ix, unsigned long long sign_bias) {               \
    const double* L = __ftl_pow_tab();                                                              \
    unsigned long long tmp = ix - 0x3fe6955500000000ull;                                            \
    int i = (int)((tmp >> 45) % 128);                                                               \
    double kd = (double)((long long)tmp >> 52);                                                     \
    union { unsigned long long u; double d; } zb = {ix - (tmp & 0xfffULL << 52)}, kb, tl, sc;       \
    double r = FMA(zb.d, L[3 * i], -1.0);                                                           \
    double t1 = FMA(kd, 0x1.62e42fefa3800p-1, L[3 * i + 1]), t2 = r + t1;                           \
    double lo1 = FMA(kd, 0x1.ef35793c76730p-45, L[3 * i + 2]), lo2 = r + (t1 - t2);                 \
    double ar = r * -0x1p-1, ar2 = r * ar, ar3 = r * ar2, hi = t2 + ar2;                             \
    double lo3 = FMA(r, ar, -ar2), lo4 = ar2 + (t2 - hi);                                           \
    double p = FMA(ar2, FMA(ar2, FMA(r, -0x1.0002b8b263fc3p-3 * -8, 0x1.2495b9b4845e9p-3 * -8),      \
                            FMA(r, -0x1.555555529a47ap-3 * 4, 0x1.999999959554ep-3 * 4)),             \
                   FMA(r, -0x1.0000000000006p-2 * -2, 0x1.555555555556p-2 * -2));                    \
    double lo = FMA(ar3, p, lo4 + (lo3 + (lo1 + lo2))), lh = hi + lo, ltail = lo + (hi - lh);        \
    double ehi = y * lh, elo = FMA(y, ltail, FMA(y, lh, -ehi));                                     \
    union { double d; unsigned long long u; } eb = {ehi};                                           \
    unsigned abstop = (unsigned)(eb.u >> 52) & 0x7ff;                                               \
    if (abstop - 0x3c9 >= 0x408 - 0x3c9) {                                                          \
      if (abstop - 0x3c9 >= 0x80000000) {                                                           \
        double one = 1.0 + ehi;                                                                     \
        return sign_bias ? -one : one;                                                              \
      }                                                                                             \
      if (abstop >= 0x409) {                                                                        \
        \
        return eb.u >> 63 ? __ftl_uflow(sign_bias != 0) : __ftl_oflow(sign_bias != 0);              \
      }                                                                                             \
      abstop = 0;                                                                                   \
    }                                                                                               \
    kd = FMA(ehi, 0x1.71547652b82fep0 * 128, 0x1.8p52);                                             \
    kb.d = kd;                                                                                      \
    kd -= 0x1.8p52;                                                                                 \
    r = elo + FMA(kd, -0x1.cf79abc9e3b3ap-47, FMA(kd, -0x1.62e42fefa0000p-8, ehi));                 \
    const unsigned long long* T = __ftl_exp_tab();                                                  \
    unsigned long long idx = 2 * (kb.u % 128), sbits = T[idx + 1] + ((kb.u + sign_bias) << 45);     \
    tl.u = T[idx];                                                                                  \
    double r2 = r * r;                                                                              \
    double t = FMA(r2 * r2, FMA(r, 0x1.1111167a4d017p-7, 0x1.55555cf172b91p-5),                      \
                   FMA(r2, FMA(r, 0x1.555555555543cp-3, 0x1.ffffffffffdbdp-2), r + tl.d));            \
    if (abstop == 0) return __ftl_pow_special(t, sbits, kb.u);                                      \
    sc.u = sbits;                                                                                   \
    return FMA(t, sc.d, sc.d);                                                                      \
  }
__FTL_POW_CORE(__ftl_pow_hw, __builtin_ftl_fma)
__FTL_POW_CORE(__ftl_pow_sw, __FTL_SW_FMA)
__attribute__((const)) double pow(double x, double y) {
  unsigned long long sign_bias = 0;
  union { double d; unsigned long long u; } bx = {x}, by = {y};
  unsigned long long ix = bx.u, iy = by.u;
  unsigned topx = (unsigned)(ix >> 52), topy = (unsigned)(iy >> 52);
  if (topx - 0x001 >= 0x7ff - 0x001 || (topy & 0x7ff) - 0x3be >= 0x43e - 0x3be) {
    if (2 * iy - 1 >= 2 * 0x7ff0000000000000ull - 1) {
      if (2 * iy == 0) return 2 * ix > 2 * 0x7ff0000000000000ull && !(ix >> 51 & 1) ? x + y : 1.0;
      if (ix == 0x3ff0000000000000ull) return 2 * iy > 2 * 0x7ff0000000000000ull && !(iy >> 51 & 1) ? x + y : 1.0;
      if (2 * ix > 2 * 0x7ff0000000000000ull || 2 * iy > 2 * 0x7ff0000000000000ull) return x + y;
      if (2 * ix == 2 * 0x3ff0000000000000ull) return 1.0;
      if ((2 * ix < 2 * 0x3ff0000000000000ull) == !(iy >> 63)) return 0.0;
      return y * y;
    }
    if (2 * ix - 1 >= 2 * 0x7ff0000000000000ull - 1) {
      double x2 = x * x;
      if (ix >> 63 && __ftl_pow_checkint(iy) == 1) x2 = -x2;
      return iy >> 63 ? 1 / x2 : x2;
    }
    if (ix >> 63) {
      int yint = __ftl_pow_checkint(iy);
      if (yint == 0) return (x - x) / (x - x);
      if (yint == 1) sign_bias = 0x800 << 7;
      ix &= 0x7fffffffffffffffull;
      topx &= 0x7ff;
    }
    if ((topy & 0x7ff) - 0x3be >= 0x43e - 0x3be) {
      if (ix == 0x3ff0000000000000ull) return 1.0;
      if ((topy & 0x7ff) < 0x3be) return ix > 0x3ff0000000000000ull ? 1.0 + y : 1.0 - y;
      return (ix > 0x3ff0000000000000ull) == (topy < 0x800) ? __ftl_oflow(0) : __ftl_uflow(0);
    }
    if (topx == 0) {
      bx.d = x * 0x1p52;
      ix = (bx.u & 0x7fffffffffffffffull) - (52ULL << 52);
    }
  }
#if defined(__x86_64__) || defined(__aarch64__)
  return __FTL_IF_FMA(__ftl_pow_hw(y, ix, sign_bias),
                      !(__builtin_ftl_isa() & 512) && __ftl_fma_hw != 2 && (__ftl_fma_hw || __ftl_fma_check() != 2)
                          ? __ftl_pow_sw(y, ix, sign_bias)
                          : __ftl_pow_hw(y, ix, sign_bias));
#else
  if (!(__builtin_ftl_isa() & 512) && __ftl_fma_hw != 2 && (__ftl_fma_hw || __ftl_fma_check() != 2))
    return __ftl_pow_sw(y, ix, sign_bias);
  return __ftl_pow_hw(y, ix, sign_bias);
#endif
}
__FTL_FMA_DISPATCH(double, exp, (double x), (x), __ftl_exp_hw(x), __ftl_exp_sw(x))
__FTL_FMA_DISPATCH(double, log, (double x), (x), __ftl_log_hw(x), __ftl_log_sw(x))
__FTL_FMA_DISPATCH(double, log2, (double x), (x), __ftl_log2_hw(x), __ftl_log2_sw(x))
float remainderf(float x, float y) { return (float)remainder(x, y); }
float fmaf(float a, float b, float c) {
  double p = (double)a * (double)b, s = p + (double)c;
  union { double d; unsigned long long u; } v = {s};
  if ((~v.u & 0x7ff0000000000000ULL) == 0 || s == 0) return (float)s;
  double z = s - p, e = (p - (s - z)) + ((double)c - z);
  if (e != 0 && !(v.u & 1)) {
    if ((e > 0) == (s > 0)) v.u++;
    else v.u--;
  }
  return (float)v.d;
}
float scalbnf(float x, int n) { return (float)__ftl_ldexp(x, n); }
float ldexpf(float x, int n) { return (float)__ftl_ldexp(x, n); }
float frexpf(float x, int* e) { return (float)frexp(x, e); }
float modff(float x, float* ip) { double d; double f = modf(x, &d); *ip = (float)d; return (float)f; }
float rintf(float x) { return (float)rint(x); }
float nearbyintf(float x) { return (float)nearbyint(x); }
float fdimf(float x, float y) { return x != x || y != y ? x + y : x > y ? x - y : 0; }
long lround(double x) { return (long)round(x); }
long long llround(double x) { return (long)round(x); }
long lrint(double x) { return (long)rint(x); }
long long llrint(double x) { return (long)rint(x); }
long lrintf(float x) { return (long)rint(x); }
long long llrintf(float x) { return (long)rint(x); }
long long llroundf(float x) { return (long)round(x); }
float nexttowardf(float x, long double y) {
  if (x != x || y != y) return (float)(x + y);
  if ((long double)x == y) return (float)y;
  return nextafterf(x, (long double)x < y ? __builtin_inff() : -__builtin_inff());
}
long double nexttowardl(long double x, long double y) { return nextafter(__FTL_LDD x, __FTL_LDD y); }
long double exp10l(long double x) { return exp10(__FTL_LDD x); }
int ilogbl(long double x) { return ilogb(__FTL_LDD x); }
long lrintl(long double x) { return lrint(__FTL_LDD x); }
long long llrintl(long double x) { return lrint(__FTL_LDD x); }
long double remquol(long double x, long double y, int* quo) { return remquo(__FTL_LDD x, __FTL_LDD y, quo); }
float scalblnf(float x, long n) { return (float)scalbln(x, n); }
long double scalbnl(long double x, int n) { return scalbn(__FTL_LDD x, n); }
long double scalblnl(long double x, long n) { return scalbln(__FTL_LDD x, n); }
int ilogbf(float x) { return ilogb(x); }
float logbf(float x) { return (float)logb(x); }
double __ftl_nan_tag(const char* s, int fl);
float nanf(const char* s) { return (float)__ftl_nan_tag(s, 1); }
float remquof(float x, float y, int* q) { return (float)remquo(x, y, q); }
double exp10(double x) {
  union { double d; unsigned long long u; } b = {x}, tl, sc;
  unsigned abstop = (unsigned)(b.u >> 52) & 0x7ff;
  if (abstop - 0x3c6 >= 0x41) {
    if (abstop - 0x3c6 >= 0x80000000) return x + 1;
    if (abstop == 0x7ff) return b.u == 0xfff0000000000000ull ? 0.0 : x + 1.0;
    if (x >= 0x1.34413509f79ffp8) return __ftl_oflow(0);
    if (x < -0x1.5ep+8) return __ftl_uflow(0);
    abstop = 0;
  }
  double kd = 0x1.a934f0979a371p1 * 128 * x + 0x1.8p52;
  kd -= 0x1.8p52;
  long long ki = (long long)kd;
  double r = -0x1.3441350ap-2 / 128 * kd + x;
  r = 0x1.0c0219dc1da99p-39 / 128 * kd + r;
  const unsigned long long* T = __ftl_exp_tab();
  unsigned long long i = (unsigned long long)(ki & 127) * 2, sbits = T[i + 1] + ((unsigned long long)ki << 45);
  tl.u = T[i];
  double r2 = r * r, p = 0x1.26bb1bbb55516p1 + r * 0x1.53524c73ce9fep1;
  double y = 0x1.0470591ce4b26p1 + r * 0x1.2bd76577fe684p0;
  y = y + r2 * 0x1.1446eeccd0efbp-1;
  y = p + r2 * y;
  y = tl.d + y * r;
  if (abstop == 0) return __ftl_exp_special(y, sbits, (unsigned long long)ki, 1);
  sc.u = sbits;
  return sc.d * y + sc.d;
}
double drem(double x, double y) { return remainder(x, y); }
float dremf(float x, float y) { return remainderf(x, y); }
double scalb(double x, double n) {
  if (x != x || n != n) return x + n;
  if (n == INFINITY) return x * n;
  if (n == -INFINITY) return x / -n;
  if (trunc(n) != n) {
    double u = (n - trunc(n)) + 0x1p60;
    return (u - u) / (u - u);
  }
  int k = n >= 2200 ? 2200 : n <= -2200 ? -2200 : (int)n;
  return scalbn(x, k);
}
float scalbf(float x, float n) {
  if (x != x || n != n) return x + n;
  if (n == INFINITY) return x * n;
  if (n == -INFINITY) return x / -n;
  if (truncf(n) != n) {
    float u = (n - truncf(n)) + 0x1p30f;
    return (u - u) / (u - u);
  }
  int k = n >= 400 ? 400 : n <= -400 ? -400 : (int)n;
  return scalbnf(x, k);
}
double significand(double x) { return scalbln(x, -(long)ilogb(x)); }
double fdim(double x, double y) { return x != x || y != y ? x + y : x > y ? x - y : 0; }
