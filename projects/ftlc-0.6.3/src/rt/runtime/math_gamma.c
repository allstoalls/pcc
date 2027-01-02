// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

int signgam;
static double __ftl_g_dd(double t, double m, double c, double cl, double* lo) {
  static const double b[] = {
      -0x1.5815e8fa27048p-5, 0x1.5512320b43fbep-3, -0x1.59af103c34092p-5, -0x1.3b4af28483e21p-7,
      0x1.d919c527f60b2p-8, -0x1.317112ce3a2a8p-10, -0x1.c364fe6f1563dp-13, 0x1.0c8a78cd9f9d2p-13,
      -0x1.51ce8af47eabep-16, -0x1.4fad41fc34fbbp-20, 0x1.302509dbc0de3p-20, -0x1.b9986666c225dp-23,
      0x1.a44b7ba22d629p-28, 0x1.57bc3fc384334p-28, -0x1.44b4cedca388fp-30, 0x1.cae7675c18607p-34,
      0x1.11d065bfaf067p-37, -0x1.0423bac8ca3fbp-38, 0x1.1f20151323cdp-41, -0x1.72cb88ea5ae6ep-46,
      -0x1.815f72a05f16fp-48};
  double r = b[20];
  for (int i = 19; i >= 0; i--) r = __builtin_fma(r, t, b[i]);
  double ph = t * r, sh = -0x1.4fcf4026afa2ep-1 + ph;
  double sl = (-0x1.4fcf4026afa2ep-1 - sh) + ph + __builtin_fma(t, r, -ph);
  double mh = m * sh, ml = __builtin_fma(m, sh, -mh) + m * sl, h = c + mh;
  double v = h - c;
  *lo = ((c - (h - v)) + (mh - v)) + ml + cl;
  return h;
}
static double __ftl_g_q2(double t, double* lo) {
  double cl, c = __ftl_g_dd(t, t, 0x1.2788cfc6fb619p-1, -0x1.6cb90701fbfabp-58, &cl), h = t * c;
  *lo = __builtin_fma(t, c, -h) + t * cl;
  return h;
}
static double __ftl_g_q(double t) {
  double l, h = __ftl_g_q2(t, &l);
  return h + l;
}
static double __ftl_g_pos(double x, double* l) {
  double n = __builtin_round(x), t = x - n, ql, q = __ftl_g_q2(t, &ql), dh = 1 + q, dl = ((1 - dh) + q) + ql;
  double ph = 1, pl = 0;
  if (n == 0) {
    double h = x * dh;
    dl = __builtin_fma(x, dh, -h) + x * dl, dh = h;
  }
  if (n > 160) ph = 0x1p-128;
  for (double j = 1; j < n; j++) {
    double f = t + j, h = ph * f, e = __builtin_fma(ph, f, -h) + pl * f;
    ph = h + e, pl = e - (ph - h);
  }
  double r = ph / dh, e = (__builtin_fma(-r, dh, ph) + pl - r * dl) / dh, h = r + e;
  *l = e - (h - r);
  return h;
}
static double __ftl_g_sinpi(double x) {
  double y = __builtin_fabs(x), s = x < 0 ? -1 : 1;
  y -= 2 * __builtin_floor(y * 0.5);
  if (y >= 1) y -= 1, s = -s;
  if (y > 0.5) y = 1 - y;
  double c = y > 0.25, u = c ? 0.5 - y : y, a = u * 0x1.921fb54442d18p+1;
  a += __builtin_fma(u, 0x1.921fb54442d18p+1, -a) + u * 0x1.1a62633145c07p-53;
  return s * (c ? cos(a) : sin(a));
}
double tgamma(double x) {
  if (x != x) return x + x;
  if (x == 0) return errno = 34, 1 / x;
  if ((x == __builtin_floor(x) && x < 0) || x == -__builtin_inf()) return errno = 33, __ftl_qnan_invalid();
  if (x >= 171.625) return x == __builtin_inf() ? x : (errno = 34, __ftl_oflow(0));
  if (__builtin_fabs(x) < 0x1p-54) {
    double r = 1 / x;
    if (isinf(r)) errno = 34;
    return r;
  }
  double l, h;
  if (x > 0) {
    h = __ftl_g_pos(x, &l);
    if (__builtin_round(x) > 160) h = (h + l) * 0x1p128, l = 0;
    if (h > 0x1.fffffffffffffp1023) errno = 34;
    return h + l;
  }
  double s = __ftl_g_sinpi(x), r;
  double w = -x;
  if (x > -184) {
    h = __ftl_g_pos(w, &l);
    double mh = h * w, ml = __builtin_fma(h, w, -mh) + l * w, d = s * mh, dl = __builtin_fma(s, mh, -d) + s * ml;
    r = 0x1.921fb54442d18p+1 / d;
    r += (__builtin_fma(-r, d, 0x1.921fb54442d18p+1) + 0x1.1a62633145c07p-53 - r * dl) / d;
    if (__builtin_round(w) > 160) r *= 0x1p-128;
  } else {
    r = __builtin_copysign(exp(0x1.250d048e7a1bdp+0 - log(__builtin_fabs(s)) - log(w) - __ftl_g_lpos(w)), s);
  }
  if (r == 0) errno = 34;
  return r;
}
static double __ftl_g_lpos(double x) {
  if (x >= 0.5 && x <= 1.625) {
    double ql, q = __ftl_g_q2(x - 1, &ql);
    return 0 - (log1p(q) + ql / (1 + q));
  }
  if (x > 1.625 && x <= 2.75) {
    double s = x - 2, ql, q = __ftl_g_q2(s, &ql), cl;
    double c = __ftl_g_dd(s, -s, 0x1.b0ee6072093cep-2, 0x1.6cb90701fbfabp-58, &cl);
    double rh = s * c, rl = __builtin_fma(s, c, -rh) + s * cl, dh = 1 + q, dl = ((1 - dh) + q) + ql, uh = rh / dh;
    double ul = (__builtin_fma(-uh, dh, rh) + rl - uh * dl) / dh;
    return log1p(uh) + ul / (1 + uh);
  }
  if (x < 0.5) return -log(x) - log1p(__ftl_g_q(x));
  if (x < 12) {
    double l, h = __ftl_g_pos(x, &l);
    return log(h) + l / h;
  }
  double z = x < 0x1p30 ? 1 / x : 0, z2 = z * z;
  double s = z * (0x1.5555555555555p-4 + z2 * (-0x1.6c16c16c16c17p-9 + z2 * (0x1.a01a01a01a01ap-11 +
             z2 * (-0x1.3813813813814p-11 + z2 * (0x1.b951e2b18ff23p-11 + z2 * (-0x1.f6ab0d9993c7dp-10 +
             z2 * (0x1.a41a41a41a41ap-8 - z2 * 0x1.e4cf4cf4cf4cfp-6)))))));
  double a = x - 0.5, b = log(x) - 1, h = a * b;
  if (isinf(h)) return errno = 34, h;
  return h + (__builtin_fma(a, b, -h) + (0x1.acfe390c97d69p-2 + s));
}
static double __ftl_g_lneg(double x, int* sg) {
  static const double b[] = {
      0x1.2788cfc6fb619p-1, -0x1.6cb90701fbfabp-58, -0x1.4fcf4026afa2ep-1, 0x1.8a3db7a90c41fp-56,
      -0x1.5815e8fa27048p-5, 0x1.b85ea59bc35d7p-60, 0x1.5512320b43fbep-3, 0x1.77e9bfd84d106p-57,
      -0x1.59af103c34092p-5, -0x1.ef8da0241c462p-59, -0x1.3b4af28483e21p-7, -0x1.38dbcf40c13d3p-61,
      0x1.d919c527f60b2p-8, -0x1.a91714b116102p-62, -0x1.317112ce3a2a8p-10, 0x1.0b48922be53d2p-64,
      -0x1.c364fe6f1563dp-13, 0x1.6707f71f86ce4p-69, 0x1.0c8a78cd9f9d2p-13, -0x1.6193e5e682973p-67,
      -0x1.51ce8af47eabep-16, 0x1.26de8c501c5d2p-75, -0x1.4fad41fc34fbbp-20, -0x1.01776ab160aabp-75,
      0x1.302509dbc0de3p-20, -0x1.bf09003481d8ap-75, -0x1.b9986666c225dp-23, -0x1.d12e45de5b6dbp-79,
      0x1.a44b7ba22d629p-28, -0x1.4d6f19c8p-82, 0x1.57bc3fc384334p-28, -0x1.30a82208p-86,
      -0x1.44b4cedca388fp-30, -0x1.f1c4c0ce1e1e2p-84, 0x1.cae7675c18607p-34, -0x1.d04082c71c71cp-89,
      0x1.11d065bfaf067p-37, 0x1.16b58d79435e5p-91, -0x1.0423bac8ca3fbp-38, 0x1.56e661999999ap-92,
      0x1.1f20151323cdp-41, 0x1.c8f6861861862p-96, -0x1.72cb88ea5ae6ep-46, -0x1.de95d1745d174p-100,
      -0x1.815f72a05f16fp-48, -0x1.a4c8590b21643p-103, 0x1.6198491a83bcdp-50, -0x1.076aaaaaaaaabp-104,
      -0x1.10613dde57a89p-53, 0x1.0a8f5c28f5c29p-107, 0x1.5e3fee81de0eap-60, -0x1.89d89d89d89d9p-115,
      0x1.a0dc770fb8a4ap-60, -0x1.a12f684bda12fp-114, -0x1.0f635344a29eap-62, 0x1.2492492492492p-117,
      0x1.43d79a4b90ce8p-66, -0x1.1a7b9611a7b96p-120, 0x1.435a100c6799ap-73, -0x1.999999999999ap-127,
      -0x1.f0aee5efb2f7cp-73, 0x1.0842108421084p-128, 0x1.089cd2aab38p-75, 0x0p+0, -0x1.0c11b581f83e1p-79,
      0x1.f07c1f07c1f08p-137, -0x1.d3919adc3c3c4p-86, 0x1.e1e1e1e1e1e1ep-141};
  double m = __builtin_floor(1.5 - x), t = x + m - 1, sh = 0, sl = 0;
  for (int i = 66; i >= 0; i -= 2) {
    double ph = sh * t, pl = __builtin_fma(sh, t, -ph) + sl * t, h = b[i] + ph, v = h - b[i];
    double e = (b[i] - (h - v)) + (ph - v) + pl + b[i + 1];
    sh = h + e, sl = e - (sh - h);
  }
  double qh = sh * t, ql = __builtin_fma(sh, t, -qh) + sl * t, dh = 1 + qh, dl = ((1 - dh) + qh) + ql, ph = 1, pl = 0;
  for (double j = 0; j < m; j++) {
    double f = x + j, h = ph * f, e = __builtin_fma(ph, f, -h) + pl * f;
    ph = h + e, pl = e - (ph - h);
  }
  if (ph < 0) *sg = -1, ph = -ph, pl = -pl;
  double h = ph * dh, l = __builtin_fma(ph, dh, -h) + ph * dl + pl * dh;
  if (h > 0.5 && h < 2) {
    double v = (h - 1) + l, vl = l - (v - (h - 1));
    return 0 - (log1p(v) + vl / (1 + v));
  }
  return -(log(h) + l / h);
}
double lgamma_r(double x, int* sg) {
  *sg = 1;
  if (x != x) return x + x;
  if (isinf(x)) return __builtin_fabs(x);
  if (x == __builtin_floor(x) && x <= 0) {
    if (x == 0 && __builtin_signbit(x)) *sg = -1;
    return errno = 34, 1 / __builtin_fabs(x - x);
  }
  if (__builtin_fabs(x) < 0x1p-54) return *sg = x < 0 ? -1 : 1, -log(__builtin_fabs(x));
  if (x > 0) return __ftl_g_lpos(x);
  if (x > -50) return __ftl_g_lneg(x, sg);
  double s = __ftl_g_sinpi(x);
  if (s < 0) *sg = -1;
  double w = -x, g = w < 0.5 ? __ftl_g_lpos(1 - x) : log(w) + __ftl_g_lpos(w);
  return 0x1.250d048e7a1bdp+0 - log(__builtin_fabs(s)) - g;
}
double lgamma(double x) { return lgamma_r(x, &signgam); }
float tgammaf(float x) {
  double d = tgamma((double)x);
  float r = (float)d;
  if ((isinf(r) && !isinf(d)) || (r == 0 && d != 0)) errno = 34;
  return r;
}
float lgammaf_r(float x, int* sg) {
  double d = lgamma_r((double)x, sg);
  float r = (float)d;
  if (isinf(r) && !isinf(d)) errno = 34;
  return r;
}
float lgammaf(float x) { return lgammaf_r(x, &signgam); }
