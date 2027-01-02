// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section random algorithm
template <class G> concept uniform_random_bit_generator = invocable<G&> && unsigned_integral<invoke_result_t<G&>>
    && requires { { G::min() } -> same_as<invoke_result_t<G&>>; { G::max() } -> same_as<invoke_result_t<G&>>;
                  requires bool_constant<(G::min() < G::max())>::value; };
//@section random
unsigned int __ftl_getrandom32();
template <class Q> concept __ftl_seed_seq = requires(Q& q, unsigned int* p) { q.generate(p, p); };
class seed_seq {
 public:
  using result_type = unsigned int;
  vector<unsigned int> __v;
  seed_seq() noexcept {}
  seed_seq(const seed_seq&) = delete;
  seed_seq& operator=(const seed_seq&) = delete;
  seed_seq(initializer_list<unsigned int> il) : seed_seq(il.begin(), il.end()) {}
  template <class T> requires is_integral_v<T> seed_seq(initializer_list<T> il) : seed_seq(il.begin(), il.end()) {}
  template <class It> seed_seq(It first, It last) {
    for (; first != last; ++first) __v.push_back((unsigned int)*first);
  }
  unsigned long size() const { return __v.size(); }
  template <class It> void param(It out) const {
    for (long i = 0; i < (long)__v.size(); i++) *out++ = __v[i];
  }
  template <class It> void generate(It begin, It end) const {
    long n = end - begin;
    if (n == 0) return;
    for (long i = 0; i < n; i++) begin[i] = 0x8b8b8b8bu;
    long s = (long)__v.size();
    long t = n >= 623 ? 11 : n >= 68 ? 7 : n >= 39 ? 5 : n >= 7 ? 3 : (n - 1) / 2;
    long p = (n - t) / 2, q = p + t;
    long m = s + 1 > n ? s + 1 : n;
    for (long k = 0; k < m; k++) {
      unsigned int x = (unsigned int)begin[k % n] ^ (unsigned int)begin[(k + p) % n] ^ (unsigned int)begin[(k - 1 + n) % n];
      unsigned int r1 = 1664525u * (x ^ (x >> 27));
      unsigned int r2 = r1 + (k == 0 ? (unsigned int)s : k <= s ? (unsigned int)(k % n) + __v[k - 1] : (unsigned int)(k % n));
      begin[(k + p) % n] = (unsigned int)begin[(k + p) % n] + r1;
      begin[(k + q) % n] = (unsigned int)begin[(k + q) % n] + r2;
      begin[k % n] = r2;
    }
    for (long k = m; k < m + n; k++) {
      unsigned int x = (unsigned int)begin[k % n] + (unsigned int)begin[(k + p) % n] + (unsigned int)begin[(k - 1 + n) % n];
      unsigned int r3 = 1566083941u * (x ^ (x >> 27));
      unsigned int r4 = r3 - (unsigned int)(k % n);
      begin[(k + p) % n] = (unsigned int)begin[(k + p) % n] ^ r3;
      begin[(k + q) % n] = (unsigned int)begin[(k + q) % n] ^ r4;
      begin[k % n] = r4;
    }
  }
};

template <class U, unsigned long w, unsigned long n, unsigned long m, unsigned long r, U a, unsigned long u, U d,
          unsigned long s, U b, unsigned long t, U c, unsigned long l, U f>
class mersenne_twister_engine {
 public:
  using result_type = U;
  static constexpr unsigned long word_size = w, state_size = n, shift_size = m, mask_bits = r;
  static constexpr U xor_mask = a, tempering_d = d, tempering_b = b, tempering_c = c, initialization_multiplier = f;
  static constexpr unsigned long tempering_u = u, tempering_s = s, tempering_t = t, tempering_l = l;
  static constexpr U default_seed = 5489u;
  static constexpr U __wmask = U(U(~U()) >> (__ftl_numeric_limits<U>::digits - w));
  unsigned long __x[n], __p;
  static constexpr U min() { return 0; }
  static constexpr U max() { return __wmask; }
  mersenne_twister_engine() { seed(default_seed); }
  explicit mersenne_twister_engine(U v) { seed(v); }
  template <__ftl_seed_seq Q> explicit mersenne_twister_engine(Q& q) { seed(q); }
  void seed(U v = default_seed) {
    __x[0] = v & __wmask;
    for (unsigned long i = 1; i < n; i++)
      __x[i] = U((unsigned long)f * (__x[i - 1] ^ (__x[i - 1] >> (w - 2))) + i) & __wmask;
    __p = n;
  }
  template <__ftl_seed_seq Q> void seed(Q& q) {
    constexpr unsigned long k = (w + 31) / 32;
    unsigned int arr[n * k];
    q.generate(arr + 0, arr + n * k);
    bool zero = true;
    for (unsigned long i = 0; i < n; i++) {
      U sum = 0;
      for (unsigned long j = 0; j < k; j++) sum |= U((unsigned long)arr[k * i + j] << (32 * j));
      __x[i] = sum & __wmask;
      if (zero) {
        if (i == 0) {
          if ((__x[0] & U(~U() << r)) != 0) zero = false;
        } else if (__x[i] != 0) zero = false;
      }
    }
    if (zero) __x[0] = U(U(1) << (w - 1));
    __p = n;
  }
  void __gen() {
    constexpr U up = U(~U() << r), lo = U(~up);
    unsigned long k = 0;
    for (; k < n - m; k++) {
      U y = (__x[k] & up) | (__x[k + 1] & lo);
      __x[k] = __x[k + m] ^ U(y >> 1) ^ ((y & 1) ? a : U(0));
    }
    for (; k < n - 1; k++) {
      U y = (__x[k] & up) | (__x[k + 1] & lo);
      __x[k] = __x[k + m - n] ^ U(y >> 1) ^ ((y & 1) ? a : U(0));
    }
    U y = (__x[n - 1] & up) | (__x[0] & lo);
    __x[n - 1] = __x[m - 1] ^ U(y >> 1) ^ ((y & 1) ? a : U(0));
    __p = 0;
  }
  U operator()() {
    if (__p >= n) __gen();
    U z = __x[__p++];
    z ^= (z >> u) & d;
    z ^= U(z << s) & b;
    z ^= U(z << t) & c;
    z ^= U(z >> l);
    return z;
  }
  void discard(unsigned long long j) {
    for (; j > n - __p; __gen()) j -= n - __p;
    __p += j;
  }
  friend bool operator==(const mersenne_twister_engine& x, const mersenne_twister_engine& y) {
    for (unsigned long i = 0; i < n; i++)
      if (x.__x[i] != y.__x[i]) return false;
    return x.__p == y.__p;
  }
};
using __ftl_mt32 = mersenne_twister_engine<unsigned long, 32, 624, 397, 31, 0x9908b0dfUL, 11, 0xffffffffUL, 7,
                                           0x9d2c5680UL, 15, 0xefc60000UL, 18, 1812433253UL>;
using __ftl_mt64 = mersenne_twister_engine<unsigned long, 64, 312, 156, 31, 0xb5026f5aa96619e9UL, 29,
                                           0x5555555555555555UL, 17, 0x71d67fffeda60000UL, 37, 0xfff7eee000000000UL,
                                           43, 6364136223846793005UL>;

template <bool W> class __ftl_pcg {
 public:
  using result_type = unsigned long;
  static constexpr unsigned long default_seed = 5489u;
  unsigned long __s;
  static constexpr unsigned long min() { return 0; }
  static constexpr unsigned long max() {
    if constexpr (W) return ~0UL;
    else return 0xffffffffUL;
  }
  __ftl_pcg() { seed(5489u); }
  explicit __ftl_pcg(unsigned long s) { seed(s); }
  template <__ftl_seed_seq Q> explicit __ftl_pcg(Q& q) { seed(q); }
  void seed(unsigned long s = 5489u) {
    __s = 0;
    (*this)();
    __s += s;
    (*this)();
  }
  template <__ftl_seed_seq Q> void seed(Q& q) {
    unsigned int a[2];
    q.generate(a, a + 2);
    seed((unsigned long)a[0] | ((unsigned long)a[1] << 32));
  }
  unsigned long operator()() {
    unsigned long old = __s;
    __s = old * 6364136223846793005UL + 1442695040888963407UL;
    if constexpr (W) {
      unsigned long w = ((old >> ((old >> 59) + 5)) ^ old) * 12605985483714917081UL;
      return (w >> 43) ^ w;
    } else {
      unsigned int xs = (unsigned int)(((old >> 18) ^ old) >> 27);
      unsigned int rot = (unsigned int)(old >> 59);
      return (xs >> rot) | (xs << ((32 - rot) & 31));
    }
  }
  void discard(unsigned long long n) {
    unsigned long m = 6364136223846793005UL, c = 1442695040888963407UL, am = 1, ac = 0;
    for (; n; n >>= 1) {
      if (n & 1) {
        am *= m;
        ac = ac * m + c;
      }
      c = (m + 1) * c;
      m *= m;
    }
    __s = am * __s + ac;
  }
  bool operator==(const __ftl_pcg& o) const { return __s == o.__s; }
};
using __ftl_pcg32 = __ftl_pcg<false>;
using __ftl_pcg64 = __ftl_pcg<true>;

typedef __ftl_mt32 mt19937;
typedef __ftl_mt64 mt19937_64;
namespace ftl {
using pcg32 = __ftl_pcg32;
using pcg64 = __ftl_pcg64;
}

template <class U, unsigned long A, unsigned long C, unsigned long M>
class linear_congruential_engine {
 public:
  using result_type = U;
  static_assert(M == 0 || (A < M && C < M), "multiplier and increment must be less than the modulus");
  static constexpr U multiplier = A;
  static constexpr U increment = C;
  static constexpr U modulus = M;
  static constexpr U default_seed = 1u;
  unsigned long __x;
  static constexpr U min() { return (M == 0 ? C : C % M) == 0u ? 1u : 0u; }
  static constexpr U max() { return M == 0 ? (U)~(U)0 : (U)(M - 1u); }
  linear_congruential_engine() { seed(1u); }
  explicit linear_congruential_engine(U s) { seed(s); }
  template <__ftl_seed_seq Q> explicit linear_congruential_engine(Q& q) { seed(q); }
  static unsigned long __mod(unsigned long v) {
    if constexpr (M == 0) return (U)v;
    else return v % M;
  }
  void seed(U s = 1u) {
    if (__mod(C) == 0 && __mod(s) == 0) __x = 1;
    else __x = __mod(s);
  }
  template <__ftl_seed_seq Q> void seed(Q& q) {
    constexpr int bits = M == 0 ? (int)sizeof(U) * 8 : 64 - __builtin_clzl((M - 1) | 1);
    constexpr int k = (bits + 31) / 32;
    unsigned int a[k + 3];
    q.generate(a, a + k + 3);
    unsigned long sum = 0;
    for (int j = 0; j < k; ++j) sum += (unsigned long)a[j + 3] << (32 * j);
    seed(sum);
  }
  U operator()() {
    if constexpr (M == 0) __x = (U)(A * __x + C);
    else if constexpr (M - 1 <= (~0UL - C % M) / (A % M == 0 ? 1 : A % M)) __x = ((A % M) * __x + C % M) % M;
    else __x = (unsigned long)(((unsigned __int128)(A % M) * __x + C % M) % M);
    return (U)__x;
  }
  void discard(unsigned long long n) {
    auto step = [](unsigned long scale, unsigned long input, unsigned long offset) {
      if constexpr (M <= 0x100000000UL) return __mod(scale * input + offset);
      else return static_cast<unsigned long>((static_cast<unsigned __int128>(scale) * input + offset) % M);
    };
    unsigned long scale = __mod(A), offset = __mod(C);
    while (n) {
      if (n & 1) __x = step(scale, __x, offset);
      if (!(n >>= 1)) break;
      offset = step(scale, offset, offset);
      scale = step(scale, scale, 0);
    }
  }
  bool operator==(const linear_congruential_engine& o) const { return __x == o.__x; }
};
typedef linear_congruential_engine<unsigned long, 16807UL, 0UL, 2147483647UL> minstd_rand0;
typedef linear_congruential_engine<unsigned long, 48271UL, 0UL, 2147483647UL> minstd_rand;
typedef minstd_rand0 default_random_engine;

class random_device {
 public:
  using result_type = unsigned int;
  random_device() {}
  random_device(const random_device&) = delete;
  random_device& operator=(const random_device&) = delete;
  explicit random_device(const string&) {}
  static constexpr unsigned int min() { return 0; }
  static constexpr unsigned int max() { return 0xffffffffu; }
  unsigned int operator()() { return __ftl_getrandom32(); }
  double entropy() const { return 32.0; }
};

template <class R, class V, class G> R __ftl_canonical_any(G& g, unsigned d, unsigned w) {
  auto wrap = [&](V v) { return w >= sizeof(V) * 8 ? v : v & ((V(1) << w) - 1); };
  V lo = g.min(), r = V(g.max() - g.min()) + 1, rd = V(1) << d, fp = 1;
  unsigned fl = 0;
  if (r <= rd)
    for (V v = rd; fl == 0 || v >= r;) v /= r, ++fl, fp *= r;
  unsigned k = fl + (rd > fp);
  V x = (k > fl ? wrap(fp * r) : fp) / rd;
  for (R inv = R(1) / R(rd);;) {
    V ri = 1, sum = g() - lo;
    for (unsigned i = k - 1; i > 0; --i) ri = wrap(ri * r), sum = wrap(sum + wrap(V(g() - lo) * ri));
    R ret = R(sum / x) * inv;
    if (ret < R(1)) return ret;
  }
}
template <class R, class G> R __ftl_canonical_lib(G& g, unsigned long bits) {
  using U = unsigned __int128;
  unsigned long lo = g.min(), range = g.max() - g.min();
  unsigned d = bits < (unsigned long)__ftl_numeric_limits<R>::digits ? (unsigned)bits : __ftl_numeric_limits<R>::digits;
  auto width = [](unsigned s) { return s <= 32 ? 32u : s <= 64 ? 64u : 128u; };
  if constexpr (is_same_v<R, double> && (G::max() - G::min() == 0xffffffffUL || G::max() - G::min() == ~0UL))
    if (d > 32)
      for (;;) {
        unsigned long v = g() - G::min();
        if constexpr (G::max() - G::min() == 0xffffffffUL) v |= (unsigned long)(g() - G::min()) << 32;
        R ret = ((double)(long)(v >> 32) * 0x1p32 + (double)(long)(v & 0xffffffff)) * 0x1p-64;
        if (ret < 1) return ret;
      }
  if (((range + 1) & range) == 0) {
    unsigned log2r = (unsigned)__builtin_popcountl(range), w = width(d), k = (d + log2r - 1) / log2r;
    unsigned log2rk = k * log2r < w ? k * log2r : w;
    R inv = R(1) / (R(1UL << (log2rk - 1)) * R(2));
    for (;;) {
      unsigned long sum = g() - lo;
      for (unsigned i = k - 1, sh = 0; i > 0; --i) {
        sh += log2r;
        unsigned long v = g() - lo;
        if (sh < w) sum |= v << sh;
      }
      R ret = R(w == 32 ? sum & 0xffffffffUL : sum) * inv;
      if (ret < R(1)) return ret;
    }
  }
  unsigned log2r = 63 - (unsigned)__builtin_clzl(range + 1), l = (d + log2r - 1) / log2r, w = width((log2r + 1) * l);
  return w <= 64 ? __ftl_canonical_any<R, unsigned long>(g, d, w) : __ftl_canonical_any<R, U>(g, d, w);
}
template <class G> double __ftl_canonical(G& g) {
#ifndef __FTL_STRICT_STD
  constexpr unsigned long range = G::max() - G::min();
  if constexpr (range == ~0UL) return (double)(g() >> 11) * 1.1102230246251565e-16;
  else if constexpr (range == 0xffffffffUL) {
    unsigned long a = g(), b = g();
    return (double)(((b << 32) | a) >> 11) * 1.1102230246251565e-16;
  } else
#endif
  return __ftl_canonical_lib<double>(g, 53);
}
template <class R, class G> double __ftl_canonical_for(G& g) {
  double c = __ftl_canonical(g);
  if constexpr (sizeof(R) < 8)
    if ((R)c >= R(1)) c = 1 - __ftl_numeric_limits<R>::epsilon() / 2;
  return c;
}
template <class R, unsigned long B, class G> R generate_canonical(G& g) {
  if constexpr (sizeof(R) == 2) {
    constexpr int d = __ftl_numeric_limits<R>::digits;
    for (;;)
      if (R r = (R)__ftl_canonical_lib<float>(g, B < d ? B : d); r < R(1)) return r;
  } else
    return __ftl_canonical_lib<R>(g, B);
}

//@section random algorithm
inline unsigned long __ftl_mulhi64(unsigned long a, unsigned long b, unsigned long* lo) {
  *lo = a * b;
  return __builtin_ftl_mulhi_u64(a, b);
}
template <class G> unsigned long __ftl_draw0(G& g) { return (unsigned long)(g() - G::min()); }
template <class Acc, class G> unsigned long __ftl_uniform_digits_in(G& g, unsigned long span, Acc whole, unsigned digits) {
  constexpr Acc base = (Acc)(G::max() - G::min()) + 1;
  const Acc per = whole / ((Acc)span + 1), usable = per * ((Acc)span + 1);
  for (;;) {
    Acc value = 0;
    for (unsigned d = 0; d < digits; ++d) value = value * base + __ftl_draw0(g);
    if (value < usable) return (unsigned long)(value / per);
  }
}
template <class G> unsigned long __ftl_uniform_digits(G& g, unsigned long span) {
  constexpr unsigned __int128 base = (unsigned __int128)(G::max() - G::min()) + 1;
  unsigned __int128 whole = base;
  unsigned digits = 1;
  for (; whole <= span; ++digits) whole *= base;
  if (!(whole >> 64)) return __ftl_uniform_digits_in<unsigned long>(g, span, (unsigned long)whole, digits);
  return __ftl_uniform_digits_in<unsigned __int128>(g, span, whole, digits);
}
template <class G> unsigned long __ftl_uniform_u(G& g, unsigned long span) {
  constexpr unsigned long own = (unsigned long)(G::max() - G::min());
  if (span == own) return __ftl_draw0(g);
  if constexpr (own == ~0UL || own == 0xffffffffUL) {
    if (own == 0xffffffffUL && span < own) {
      const unsigned long n = span + 1;
      unsigned long product = __ftl_draw0(g) * n;
      if ((product & 0xffffffffUL) < n) {
        const unsigned long cut = ((1UL << 32) - n) % n;
        while ((product & 0xffffffffUL) < cut) product = __ftl_draw0(g) * n;
      }
      return product >> 32;
    }
    unsigned long word, bottom, top;
    if constexpr (own == ~0UL) word = __ftl_draw0(g);
    else word = __ftl_draw0(g) << 32, word |= __ftl_draw0(g);
    if (span == ~0UL) return word;
    const unsigned long n = span + 1;
    top = __ftl_mulhi64(word, n, &bottom);
    if (bottom < n) {
      const unsigned long cut = (0 - n) % n;
      while (bottom < cut) {
        if constexpr (own == ~0UL) word = __ftl_draw0(g);
        else word = __ftl_draw0(g) << 32, word |= __ftl_draw0(g);
        top = __ftl_mulhi64(word, n, &bottom);
      }
    }
    return top;
  } else {
    if (span > own) return __ftl_uniform_digits(g, span);
    const unsigned long per = (own + 1) / (span + 1), usable = per * (span + 1);
    for (;;)
      if (unsigned long v = __ftl_draw0(g); v < usable) return v / per;
  }
}
//@section random
template <class G> unsigned long __ftl_word64(G& g) {
  constexpr unsigned long own = (unsigned long)(G::max() - G::min());
  if constexpr (own == ~0UL) return __ftl_draw0(g);
  else {
    unsigned long high = __ftl_uniform_u(g, 0xffffffffUL);
    return high << 32 | __ftl_uniform_u(g, 0xffffffffUL);
  }
}
template <class G> unsigned __int128 __ftl_uniform_u128(G& g, unsigned __int128 span) {
  if (!(span >> 64)) return __ftl_uniform_u(g, (unsigned long)span);
  for (;;) {
    unsigned __int128 word = (unsigned __int128)__ftl_word64(g) << 64;
    word |= __ftl_word64(g);
    if (span == ~(unsigned __int128)0) return word;
    const unsigned __int128 n = span + 1;
    if (word >= (0 - n) % n) return word % n;
  }
}
template <class T, class O, class... A> O& __ftl_dist_put(O& os, const A&... a) {
  auto fl = os.flags(ios_base::scientific | ios_base::left);
  auto fi = os.fill(os.widen(' '));
  auto pr = os.precision(numeric_limits<conditional_t<is_floating_point_v<T>, T, double>>::max_digits10);
  int i = 0;
  ((i++ ? os << ' ' << a : os << a), ...);
  os.flags(fl), os.fill(fi), os.precision(pr);
  return os;
}
template <class I, class... A> bool __ftl_dist_get(I& is, A&&... a) {
  auto fl = is.flags(ios_base::dec | ios_base::skipws);
  bool ok = (bool)(is >> ... >> a);
  is.flags(fl);
  return ok;
}
template <class T> struct __ftl_nd_text {
  T m = 0, s = 1;
  bool has = false;
  T saved = 0;
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const __ftl_nd_text& n) {
    return n.has ? __ftl_dist_put<T>(os, n.m, n.s, n.has, n.saved) : __ftl_dist_put<T>(os, n.m, n.s, n.has);
  }
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, __ftl_nd_text& n) {
    if (is >> n.m >> n.s >> n.has && n.has) is >> n.saved;
    return is;
  }
};

template <class T = int>
class uniform_int_distribution {
 public:
  using result_type = T;
  using __U = conditional_t<(sizeof(T) > 8), unsigned __int128, unsigned long>;
  static constexpr T __tmax() { return (T)-1 < 0 ? (T)(~(__U)0 >> (8 * (sizeof(__U) - sizeof(T)) + 1)) : (T)~(__U)0; }
  struct param_type {
    using distribution_type = uniform_int_distribution;
    T __a, __b;
    param_type(T a = 0, T b = __tmax()) : __a(a), __b(b) {}
    T a() const { return __a; }
    T b() const { return __b; }
    bool operator==(const param_type&) const = default;
  };
  T __a, __b;
  uniform_int_distribution() : __a(0), __b(__tmax()) {}
  explicit uniform_int_distribution(T a, T b = __tmax()) : __a(a), __b(b) {}
  explicit uniform_int_distribution(const param_type& p) : __a(p.__a), __b(p.__b) {}
  T a() const { return __a; }
  T b() const { return __b; }
  T min() const { return __a; }
  T max() const { return __b; }
  void reset() {}
  param_type param() const { return param_type(__a, __b); }
  void param(const param_type& p) {
    __a = p.__a;
    __b = p.__b;
  }
  template <class G> static T __draw(G& g, T a, T b) {
    if constexpr (sizeof(T) > 8) return (T)((__U)a + __ftl_uniform_u128(g, (__U)b - (__U)a));
    else return (T)((__U)a + __ftl_uniform_u(g, (__U)b - (__U)a));
  }
  template <class G> T operator()(G& g) { return __draw(g, __a, __b); }
  template <class G> T operator()(G& g, const param_type& p) { return __draw(g, p.__a, p.__b); }
  bool operator==(const uniform_int_distribution& o) const { return __a == o.__a && __b == o.__b; }
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const uniform_int_distribution& d) {
    return __ftl_dist_put<T>(os, d.__a, d.__b);
  }
  template <class C, class Tr>
  friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, uniform_int_distribution& d) {
    T a, b;
    if (__ftl_dist_get(is, a, b)) d.param(param_type(a, b));
    return is;
  }
};

template <class T = double>
class uniform_real_distribution {
 public:
  using result_type = T;
  struct param_type {
    using distribution_type = uniform_real_distribution;
    T __a, __b;
    param_type(T a = 0, T b = 1) : __a(a), __b(b) {}
    T a() const { return __a; }
    T b() const { return __b; }
    bool operator==(const param_type&) const = default;
  };
  T __a, __b;
  uniform_real_distribution() : __a(0), __b(1) {}
  explicit uniform_real_distribution(T a, T b = 1) : __a(a), __b(b) {}
  explicit uniform_real_distribution(const param_type& p) : __a(p.__a), __b(p.__b) {}
  param_type param() const { return param_type(__a, __b); }
  void param(const param_type& p) { __a = p.__a; __b = p.__b; }
  bool operator==(const uniform_real_distribution& o) const { return __a == o.__a && __b == o.__b; }
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const uniform_real_distribution& d) {
    return __ftl_dist_put<T>(os, d.__a, d.__b);
  }
  template <class C, class Tr>
  friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, uniform_real_distribution& d) {
    T a, b;
    if (__ftl_dist_get(is, a, b)) d.param(param_type(a, b));
    return is;
  }
  T a() const { return __a; }
  T b() const { return __b; }
  T min() const { return __a; }
  T max() const { return __b; }
  void reset() {}
  template <class G> T operator()(G& g) {
#ifdef __FTL_STRICT_STD
    if constexpr (is_same_v<T, float>) return __ftl_canonical_lib<float>(g, 24) * (__b - __a) + __a;
#endif
    return (T)(__ftl_canonical_for<T>(g) * (__b - __a) + __a);
  }
  template <class G> T operator()(G& g, const param_type& p) {
#ifdef __FTL_STRICT_STD
    if constexpr (is_same_v<T, float>) return __ftl_canonical_lib<float>(g, 24) * (p.__b - p.__a) + p.__a;
#endif
    return (T)(__ftl_canonical_for<T>(g) * (p.__b - p.__a) + p.__a);
  }
};

template <class T = double>
class normal_distribution {
 public:
  using result_type = T;
  struct param_type {
    using distribution_type = normal_distribution;
    T __m, __s;
    param_type(T m = 0, T s = 1) : __m(m), __s(s) {}
    T mean() const { return __m; }
    T stddev() const { return __s; }
    bool operator==(const param_type&) const = default;
  };
  T __m, __s;
  double __saved = 0;
  bool __has = false;
  normal_distribution() : __m(0), __s(1) {}
  explicit normal_distribution(T m, T s = 1) : __m(m), __s(s) {}
  explicit normal_distribution(const param_type& p) : __m(p.__m), __s(p.__s) {}
  param_type param() const { return param_type(__m, __s); }
  void param(const param_type& p) { __m = p.__m; __s = p.__s; }
  T mean() const { return __m; }
  T stddev() const { return __s; }
  void reset() { __has = false; }
  using __R = conditional_t<is_same_v<T, float>, float, double>;
  template <class G> static __R __unit(G& g) {
    if constexpr (is_same_v<__R, float>) return __ftl_canonical_lib<float>(g, 24);
    else return __ftl_canonical(g);
  }
  template <class G> __R __std(G& g) {
    if (__has) {
      __has = false;
      return (__R)__saved;
    }
    __R x, y, r2;
    do {
      x = __R(2) * __unit(g) - __R(1);
      y = __R(2) * __unit(g) - __R(1);
      r2 = x * x + y * y;
    } while (r2 > 1 || r2 == 0);
    __R mult = is_same_v<__R, float> ? sqrtf(-2 * logf(r2) / r2) : sqrt(-2 * log(r2) / r2);
    __saved = x * mult;
    __has = true;
    return y * mult;
  }
  template <class G> T operator()(G& g) { return (T)(__std(g) * __s + __m); }
  template <class G> T operator()(G& g, const param_type& p) { return (T)(__std(g) * p.__s + p.__m); }
  result_type min() const { return numeric_limits<result_type>::lowest(); }
  result_type max() const { return numeric_limits<result_type>::max(); }
  bool __same_state(const normal_distribution& o) const { return __has == o.__has && (!__has || __saved == o.__saved); }
  bool operator==(const normal_distribution& o) const { return __m == o.__m && __s == o.__s && __same_state(o); }
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const normal_distribution& d) {
    return os << __ftl_nd_text<T>{d.__m, d.__s, d.__has, (T)d.__saved};
  }
  template <class C, class Tr>
  friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, normal_distribution& d) {
    __ftl_nd_text<T> n;
    if (__ftl_dist_get(is, n)) d.param(param_type(n.m, n.s)), d.__has = n.has, d.__saved = n.saved;
    return is;
  }
};

template <class D> bool __ftl_same_normals(const D& a, const D& b) {
  if constexpr (requires { a.__nd; })
    if (!a.__nd.__same_state(b.__nd)) return false;
  if constexpr (requires { a.__gd; })
    if (!__ftl_same_normals(a.__gd, b.__gd)) return false;
  if constexpr (requires { a.__gx; }) return __ftl_same_normals(a.__gx, b.__gx) && __ftl_same_normals(a.__gy, b.__gy);
  else return true;
}
#define __FTL_DIST_PARAM1(D, T1, a1, d1, lo, hi, ...)  \
  struct param_type {                                                                                            \
    using distribution_type = D;                                                                                 \
    T1 __1;                                                                                                      \
    param_type() : __1(d1) {}                                                                                    \
    explicit param_type(T1 a) : __1(a) {}                                                                        \
    T1 a1() const { return __1; }                                                                                \
    bool operator==(const param_type&) const = default;                                                          \
  };                                                                                                             \
  explicit D(const param_type& p) : D(p.__1) {}                                                                  \
  param_type param() const { return param_type(a1()); }                                                          \
  void param(const param_type& p) { *this = D(p.__1); }                                                          \
  template <class G> result_type operator()(G& g, const param_type& p) { D d(p.__1); return d(g); }              \
  bool operator==(const D& o) const { return param() == o.param() && __ftl_same_normals(*this, o); }             \
  result_type min() const { return lo; }                                                                         \
  result_type max() const { return hi; }                                                                         \
  template <class C, class Tr> friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const D& d) {  \
    return __ftl_dist_put<result_type>(os, d.a1() __VA_OPT__(, ) __VA_ARGS__);                                   \
  }                                                                                                              \
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, D& x) {        \
    T1 a;                                                                                                        \
    if (__ftl_dist_get(is, a))                                                                                   \
      if (D d(a); __ftl_dist_get(is __VA_OPT__(, ) __VA_ARGS__)) x = d; \
    return is;                                                                                                   \
  }
#define __FTL_DIST_PARAM2(D, T1, a1, d1, T2, a2, d2, lo, hi, ...)                                               \
  struct param_type {                                                                                            \
    using distribution_type = D;                                                                                 \
    T1 __1;                                                                                                      \
    T2 __2;                                                                                                      \
    param_type() : __1(d1), __2(d2) {}                                                                           \
    explicit param_type(T1 a, T2 b = d2) : __1(a), __2(b) {}                                                     \
    T1 a1() const { return __1; }                                                                                \
    T2 a2() const { return __2; }                                                                                \
    bool operator==(const param_type&) const = default;                                                          \
  };                                                                                                             \
  explicit D(const param_type& p) : D(p.__1, p.__2) {}                                                           \
  param_type param() const { return param_type(a1(), a2()); }                                                    \
  void param(const param_type& p) { *this = D(p.__1, p.__2); }                                                   \
  template <class G> result_type operator()(G& g, const param_type& p) { D d(p.__1, p.__2); return d(g); }       \
  bool operator==(const D& o) const { return param() == o.param() && __ftl_same_normals(*this, o); }             \
  result_type min() const { return lo; }                                                                         \
  result_type max() const { return hi; }                                                                         \
  template <class C, class Tr> friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const D& d) {  \
    return __ftl_dist_put<result_type>(os, d.a1(), d.a2() __VA_OPT__(, ) __VA_ARGS__);                           \
  }                                                                                                              \
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, D& x) {        \
    T1 a;                                                                                                        \
    T2 b;                                                                                                        \
    if (__ftl_dist_get(is, a, b))                                                                                \
      if (D d(a, b); __ftl_dist_get(is __VA_OPT__(, ) __VA_ARGS__)) x = d;                                       \
    return is;                                                                                                   \
  }
#define __FTL_DIST_AB(D, a0)                                                                                          \
  using result_type = T;                                                                                              \
  T __a, __b;                                                                                                         \
  D() : D(a0) {}                                                                                                      \
  explicit D(T a, T b = 1) : __a(a), __b(b) {}                                                                        \
  T a() const { return __a; }                                                                                         \
  T b() const { return __b; }                                                                                         \
  void reset() {}
class bernoulli_distribution {
 public:
  using result_type = bool;
  double __p;
  bernoulli_distribution() : __p(0.5) {}
  explicit bernoulli_distribution(double p) : __p(p) {}
  double p() const { return __p; }
  void reset() {}
  template <class G> bool operator()(G& g) {
    if (__p == 1.0) return true;
    return __ftl_canonical(g) < __p;
  }
  __FTL_DIST_PARAM1(bernoulli_distribution, double, p, 0.5, false, true)
};

template <class T = double>
class exponential_distribution {
 public:
  using result_type = T;
  T __l;
  exponential_distribution() : __l(1) {}
  explicit exponential_distribution(T l) : __l(l) {}
  T lambda() const { return __l; }
  void reset() {}
  template <class G> T operator()(G& g) { return (T)(-log(1.0 - __ftl_canonical(g)) / __l); }
  __FTL_DIST_PARAM1(exponential_distribution, T, lambda, 1, 0, numeric_limits<T>::max())
};

template <class T = int>
class poisson_distribution {
 public:
  using result_type = T;
  double __mean, __lm;
  poisson_distribution() : __mean(1.0), __lm(exp(-1.0)) {}
  explicit poisson_distribution(double m) : __mean(m), __lm(exp(-m)) {}
  double mean() const { return __mean; }
  void reset() {}
  template <class G> T operator()(G& g) {
    if (__mean < 15) {
      for (;;) {
        double left = __ftl_canonical(g), mass = __lm;
        for (unsigned k = 0; k <= 256; ++k) {
          if (left < mass) return (T)k;
          left -= mass;
          mass *= __mean / (k + 1);
        }
      }
    }
    const double spread = 0.931 + 2.53 * sqrt(__mean), skew = -0.059 + 0.02483 * spread;
    const double hat_scale = 1.1239 + 1.1328 / (spread - 3.4), box = 0.9277 - 3.6224 / (spread - 2);
    const double log_mean = log(__mean), top = (double)numeric_limits<T>::max();
    for (;;) {
      double centered = __ftl_canonical(g) - 0.5, height = __ftl_canonical(g);
      double edge = 0.5 - (centered < 0 ? -centered : centered);
      double k = floor((2 * skew / edge + spread) * centered + __mean + 0.43);
      if (edge >= 0.07 && height <= box) return (T)k;
      if (k < 0 || k > top || (edge < 0.013 && height > edge)) continue;
      double lhs = log(height * hat_scale / (skew / (edge * edge) + spread));
      if (lhs <= k * log_mean - __mean - lgamma(k + 1)) return (T)k;
    }
  }
  __FTL_DIST_PARAM1(poisson_distribution, double, mean, 1.0, 0, numeric_limits<T>::max(), __ftl_nd_text<double>{})
};

template <class V> struct __ftl_vec_text {
  vector<V>& v;
  unsigned long n;
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const __ftl_vec_text& t) {
    for (unsigned long i = 0; i < t.v.size(); i++) __ftl_dist_put<V>(os << (i ? " " : ""), t.v[i]);
    return os;
  }
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, __ftl_vec_text& t) {
    t.v.resize(t.n);
    for (unsigned long i = 0; i < t.n && is >> t.v[i]; i++) {}
    return is;
  }
};
inline unsigned long __ftl_cp_index(const vector<double>& cp, double p) {
  unsigned long lo = 0, n = cp.size();
  while (n > 0) {
    unsigned long h = n / 2;
    if (cp[lo + h] < p) lo += h + 1, n -= h + 1;
    else n = h;
  }
  return lo;
}
template <class T = int>
class discrete_distribution {
 public:
  using result_type = T;
  vector<double> __cp;
  vector<double> __pr;
  void __init() {
    if (__pr.size() < 2) {
      __pr.clear();
      return;
    }
    double sum = 0;
    for (long i = 0; i < (long)__pr.size(); i++) sum += __pr[i];
    double acc = 0;
    __cp.reserve(__pr.size());
    for (long i = 0; i < (long)__pr.size(); i++) {
      __pr[i] /= sum;
      acc += __pr[i];
      __cp.push_back(acc);
    }
    if (!__cp.empty()) __cp[__cp.size() - 1] = 1.0;
  }
  discrete_distribution() {}
  discrete_distribution(initializer_list<double> il) {
    __pr.reserve(il.size());
    for (const double* p = il.begin(); p != il.end(); ++p) __pr.push_back(*p);
    __init();
  }
  template <class It> discrete_distribution(It f, It l) {
    if constexpr (forward_iterator<It>) __pr.reserve((unsigned long)std::distance(f, l));
    for (; f != l; ++f) __pr.push_back((double)*f);
    __init();
  }
  template <class F> static vector<double> __ftl_wf(unsigned long nw, double xmin, double xmax, F fw) {
    vector<double> w;
    if (!nw) return w.push_back(1.0), w;
    double delta = (xmax - xmin) / (double)nw;
    for (unsigned long k = 0; k < nw; k++) w.push_back((double)fw(xmin + (double)k * delta + delta / 2));
    return w;
  }
  template <class F> discrete_distribution(unsigned long nw, double xmin, double xmax, F fw) {
    __pr = __ftl_wf(nw, xmin, xmax, fw);
    __init();
  }
  struct param_type {
    using distribution_type = discrete_distribution;
    vector<double> __w;
    param_type() {}
    param_type(initializer_list<double> il) : __w(il) {}
    template <class It> param_type(It f, It l) : __w(f, l) {}
    template <class F> param_type(unsigned long nw, double xmin, double xmax, F fw) : __w(__ftl_wf(nw, xmin, xmax, fw)) {}
    vector<double> probabilities() const { return discrete_distribution(*this).probabilities(); }
    bool operator==(const param_type& o) const { return probabilities() == o.probabilities(); }
  };
  explicit discrete_distribution(const param_type& p) : discrete_distribution(p.__w.begin(), p.__w.end()) {}
  param_type param() const { vector<double> w = probabilities(); return param_type(w.begin(), w.end()); }
  void param(const param_type& p) { *this = discrete_distribution(p); }
  template <class G> T operator()(G& g, const param_type& p) { discrete_distribution d(p); return d(g); }
  T min() const { return 0; }
  T max() const { return __pr.empty() ? 0 : (T)(__pr.size() - 1); }
  bool operator==(const discrete_distribution& o) const { return probabilities() == o.probabilities(); }
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const discrete_distribution& d) {
    vector<double> p = d.probabilities();
    return __ftl_dist_put<double>(os, p.size(), __ftl_vec_text<double>{p, 0});
  }
  template <class C, class Tr>
  friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, discrete_distribution& d) {
    unsigned long n;
    vector<double> p;
    if (__ftl_dist_get(is, n) && __ftl_dist_get(is, __ftl_vec_text<double>{p, n})) d = discrete_distribution(p.begin(), p.end());
    return is;
  }
  vector<double> probabilities() const {
    if (__pr.empty()) {
      vector<double> one;
      one.push_back(1.0);
      return one;
    }
    return __pr;
  }
  void reset() {}
  template <class G> T operator()(G& g) {
    if (__cp.empty()) return 0;
    return (T)__ftl_cp_index(__cp, __ftl_canonical(g));
  }
};

template <class T>
struct __ftl_pwc {
  vector<T> __int;
  vector<double> __den, __cp;
  void __init() {
    if (__int.size() < 2) {
      __int.clear(), __den.clear();
      return;
    }
    double sum = 0;
    for (double d : __den) sum += d;
    for (unsigned long k = 0; k < __den.size(); ++k) {
      __den[k] /= sum;
      __cp.push_back((k ? __cp[k - 1] : 0.0) + __den[k]);
      __den[k] /= __int[k + 1] - __int[k];
    }
    __cp.back() = 1.0;
  }
  __ftl_pwc() {}
  template <class IB, class IW> __ftl_pwc(IB bf, IB bl, IW wf) {
    for (; bf != bl; ++bf) {
      if (!__int.empty()) __den.push_back((double)*wf), ++wf;
      __int.push_back(*bf);
    }
    __init();
  }
  template <class F> __ftl_pwc(initializer_list<T> bl, F fw) {
    for (const T* b = bl.begin(); b != bl.end(); ++b) {
      if (!__int.empty()) __den.push_back((double)fw(0.5 * (__int.back() + *b)));
      __int.push_back(*b);
    }
    __init();
  }
  template <class F> __ftl_pwc(unsigned long nw, T xmin, T xmax, F fw) {
    unsigned long n = nw ? nw : 1;
    T delta = (xmax - xmin) / n;
    for (unsigned long k = 0; k < n; ++k) __int.push_back(xmin + k * delta), __den.push_back((double)fw(__int[k] + 0.5 * delta));
    __int.push_back(xmax);
    __init();
  }
  vector<T> intervals() const { return __int.empty() ? vector<T>{T(0), T(1)} : __int; }
  vector<double> densities() const { return __den.empty() ? vector<double>(1, 1.0) : __den; }
  T min() const { return __int.empty() ? T(0) : __int.front(); }
  T max() const { return __int.empty() ? T(1) : __int.back(); }
  template <class G> T __draw(G& g) const {
    double p = __ftl_canonical(g);
    if (__cp.empty()) return (T)p;
    unsigned long i = __ftl_cp_index(__cp, p);
    return (T)(__int[i] + (p - (i ? __cp[i - 1] : 0.0)) / __den[i]);
  }
  bool operator==(const __ftl_pwc& o) const { return intervals() == o.intervals() && densities() == o.densities(); }
};
template <class T>
struct __ftl_pwl {
  vector<T> __cuts;
  vector<double> __h, __acc;
  void __setup() {
    if (__cuts.size() < 2) {
      __cuts.clear(), __h.clear(), __acc.clear();
      return;
    }
    double area = 0;
    for (unsigned long k = 0; k + 1 < __cuts.size(); ++k) {
      area += 0.5 * (__h[k] + __h[k + 1]) * (double)(__cuts[k + 1] - __cuts[k]);
      __acc.push_back(area);
    }
    for (double& y : __h) y /= area;
    for (double& s : __acc) s /= area;
    __acc.back() = 1.0;
  }
  __ftl_pwl() {}
  template <class IB, class IW> __ftl_pwl(IB bf, IB bl, IW wf) {
    for (; bf != bl; ++bf, ++wf) __cuts.push_back(*bf), __h.push_back((double)*wf);
    __setup();
  }
  template <class F> __ftl_pwl(initializer_list<T> bl, F fw) {
    for (const T& b : bl) __cuts.push_back(b), __h.push_back((double)fw(b));
    __setup();
  }
  template <class F> __ftl_pwl(unsigned long nw, T xmin, T xmax, F fw) {
    unsigned long n = nw ? nw : 1;
    T step = (xmax - xmin) / n;
    for (unsigned long k = 0; k <= n; ++k) {
      T b = k == n ? xmax : xmin + k * step;
      __cuts.push_back(b), __h.push_back((double)fw(b));
    }
    __setup();
  }
  vector<T> intervals() const { return __cuts.empty() ? vector<T>{T(0), T(1)} : __cuts; }
  vector<double> densities() const { return __cuts.empty() ? vector<double>(2, 1.0) : __h; }
  T min() const { return __cuts.empty() ? T(0) : __cuts.front(); }
  T max() const { return __cuts.empty() ? T(1) : __cuts.back(); }
  template <class G> T __draw(G& g) const {
    double pick = __ftl_canonical(g), u = __ftl_canonical(g);
    if (__cuts.empty()) return (T)u;
    unsigned long lo = 0, hi = __acc.size() - 1;
    while (lo < hi) {
      unsigned long mid = (lo + hi) / 2;
      if (__acc[mid] > pick) hi = mid;
      else lo = mid + 1;
    }
    double a = __h[lo], c = __h[lo + 1], t = u;
    if (a != c) {
      double root = a + __builtin_sqrt(a * a + u * (c * c - a * a));
      t = root > 0 ? u * (a + c) / root : 0.0;
    }
    return (T)(__cuts[lo] + t * (double)(__cuts[lo + 1] - __cuts[lo]));
  }
  bool operator==(const __ftl_pwl& o) const { return intervals() == o.intervals() && densities() == o.densities(); }
};

template <class Data, class Self> struct __ftl_pwdist {
  using result_type = decltype(declval<Data&>().min());
  using T = result_type;
  struct param_type : Data {
    using distribution_type = Self;
    param_type() {}
    template <class IB, class IW> param_type(IB bf, IB bl, IW wf) : Data(bf, bl, wf) {}
    template <class F> param_type(initializer_list<T> bl, F fw) : Data(bl, fw) {}
    template <class F> param_type(unsigned long nw, T xmin, T xmax, F fw) : Data(nw, xmin, xmax, fw) {}
  };
  param_type __p;
  __ftl_pwdist() {}
  template <class IB, class IW> __ftl_pwdist(IB bf, IB bl, IW wf) : __p(bf, bl, wf) {}
  template <class F> __ftl_pwdist(initializer_list<T> bl, F fw) : __p(bl, fw) {}
  template <class F> __ftl_pwdist(unsigned long nw, T xmin, T xmax, F fw) : __p(nw, xmin, xmax, fw) {}
  explicit __ftl_pwdist(const param_type& p) : __p(p) {}
  param_type param() const { return __p; }
  void param(const param_type& p) { __p = p; }
  vector<T> intervals() const { return __p.intervals(); }
  vector<double> densities() const { return __p.densities(); }
  T min() const { return __p.min(); }
  T max() const { return __p.max(); }
  void reset() {}
  template <class G> T operator()(G& g) { return __p.__draw(g); }
  template <class G> T operator()(G& g, const param_type& p) { return p.__draw(g); }
  friend bool operator==(const Self& a, const Self& b) { return a.__p == b.__p; }
  template <class C, class Tr>
  friend basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const Self& d) {
    vector<T> b = d.intervals();
    vector<double> w = d.densities();
    return __ftl_dist_put<T>(os, b.size() - 1, __ftl_vec_text<T>{b, 0}, __ftl_vec_text<double>{w, 0});
  }
  template <class C, class Tr> friend basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, Self& d) {
    unsigned long n;
    vector<T> b;
    vector<double> w;
    if (__ftl_dist_get(is, n) && __ftl_dist_get(is, __ftl_vec_text<T>{b, n + 1}, __ftl_vec_text<double>{w, n + is_same_v<Data, __ftl_pwl<T>>}))
      d = Self(b.begin(), b.end(), w.begin());
    return is;
  }
};
template <class T = double> class piecewise_constant_distribution
    : public __ftl_pwdist<__ftl_pwc<T>, piecewise_constant_distribution<T>> {
 public:
  using __ftl_pwdist<__ftl_pwc<T>, piecewise_constant_distribution<T>>::__ftl_pwdist;
};
template <class T = double> class piecewise_linear_distribution
    : public __ftl_pwdist<__ftl_pwl<T>, piecewise_linear_distribution<T>> {
 public:
  using __ftl_pwdist<__ftl_pwl<T>, piecewise_linear_distribution<T>>::__ftl_pwdist;
};

template <class U, unsigned long W, unsigned long S, unsigned long R> class subtract_with_carry_engine {
 public:
  using result_type = U;
  static_assert(0 < S && S < R && 0 < W && W <= sizeof(U) * 8,
                "subtract_with_carry_engine needs 0 < s < r and 0 < w <= digits of UIntType");
  static constexpr unsigned long word_size = W, short_lag = S, long_lag = R;
  static constexpr unsigned default_seed = 19780503u;
  unsigned long __x[R], __carry, __p;
  static constexpr U __mask = W >= sizeof(U) * 8 ? ~(U)0 : (((U)1 << W) - 1);
  static constexpr U min() { return 0; }
  static constexpr U max() { return __mask; }
  subtract_with_carry_engine() { seed(default_seed); }
  explicit subtract_with_carry_engine(result_type s) { seed(s); }
  template <__ftl_seed_seq Q> explicit subtract_with_carry_engine(Q& q) { seed(q); }
  void seed(result_type s = default_seed) {
    linear_congruential_engine<unsigned long, 40014UL, 0UL, 2147483563UL> lcg(s == 0u ? default_seed : s);
    const unsigned long n = (W + 31) / 32;
    for (unsigned long i = 0; i < R; i++) {
      U sum = 0, factor = 1;
      for (unsigned long j = 0; j < n; j++) {
        sum += (U)(lcg() & 0xffffffffUL) * factor;
        factor = W > 32 ? (U)(factor << 32) : (U)0;
      }
      __x[i] = sum & __mask;
    }
    __carry = __x[R - 1] == 0 ? 1 : 0;
    __p = 0;
  }
  template <__ftl_seed_seq Q> void seed(Q& q) {
    const unsigned long k = (W + 31) / 32;
    unsigned a[R * ((W + 31) / 32)];
    q.generate(a + 0, a + R * k);
    for (unsigned long i = 0; i < R; i++) {
      U sum = 0, factor = 1;
      for (unsigned long j = 0; j < k; j++) {
        sum += (U)a[k * i + j] * factor;
        factor = W > 32 ? (U)(factor << 32) : (U)0;
      }
      __x[i] = sum & __mask;
    }
    __carry = __x[R - 1] == 0 ? 1 : 0;
    __p = 0;
  }
  U operator()() {
    long ps = (long)__p - (long)S;
    if (ps < 0) ps += (long)R;
    U xi, xs = U(__x[ps]), xp = U(__x[__p]), c = U(__carry);
    if constexpr (W < 63) {
      const unsigned long diff = __x[ps] - __x[__p] - __carry;
      xi = U(diff & __mask), __carry = diff >> 63;
    } else if (xs >= xp + c) {
      xi = xs - xp - c;
      __carry = 0;
    } else {
      xi = (__mask - xp - c + xs + 1) & __mask;
      __carry = 1;
    }
    __x[__p] = xi;
    if (++__p >= R) __p = 0;
    return xi;
  }
  void discard(unsigned long long z) {
    for (; z != 0; --z) (*this)();
  }
  bool operator==(const subtract_with_carry_engine& o) const {
    for (unsigned long i = 0; i < R; i++)
      if (__x[(__p + i) % R] != o.__x[(o.__p + i) % R]) return false;
    return __carry == o.__carry;
  }
};
template <class E, unsigned long P, unsigned long Rr> class discard_block_engine {
 public:
  using result_type = typename E::result_type;
  static_assert(0 < Rr && Rr <= P, "discard_block_engine needs 0 < r <= p");
  static constexpr unsigned long block_size = P, used_block = Rr;
  E __b;
  unsigned long __n = 0;
  static constexpr result_type min() { return E::min(); }
  static constexpr result_type max() { return E::max(); }
  discard_block_engine() {}
  explicit discard_block_engine(result_type s) : __b(s) {}
  template <__ftl_seed_seq Q> explicit discard_block_engine(Q& q) : __b(q) {}
  explicit discard_block_engine(const E& e) : __b(e) {}
  explicit discard_block_engine(E&& e) : __b(static_cast<E&&>(e)) {}
  void seed() { __b.seed(); __n = 0; }
  void seed(result_type s) { __b.seed(s); __n = 0; }
  template <__ftl_seed_seq Q> void seed(Q& q) { __b.seed(q); __n = 0; }
  const E& base() const { return __b; }
  result_type operator()() {
    if (__n >= used_block) {
      __b.discard(block_size - __n);
      __n = 0;
    }
    ++__n;
    return __b();
  }
  void discard(unsigned long long z) {
    for (; z != 0; --z) (*this)();
  }
  bool operator==(const discard_block_engine& o) const { return __b == o.__b && __n == o.__n; }
};
template <class E, unsigned long K> class shuffle_order_engine {
 public:
  using result_type = typename E::result_type;
  static_assert(K > 0, "shuffle_order_engine needs a table");
  static constexpr unsigned long table_size = K;
  E __b;
  unsigned long __v[K], __y;
  static constexpr result_type min() { return E::min(); }
  static constexpr result_type max() { return E::max(); }
  shuffle_order_engine() { __init(); }
  explicit shuffle_order_engine(result_type s) : __b(s) { __init(); }
  template <__ftl_seed_seq Q> explicit shuffle_order_engine(Q& q) : __b(q) { __init(); }
  explicit shuffle_order_engine(const E& e) : __b(e) { __init(); }
  explicit shuffle_order_engine(E&& e) : __b(static_cast<E&&>(e)) { __init(); }
  void __init() {
    for (unsigned long i = 0; i < K; i++) __v[i] = __b();
    __y = __b();
  }
  void seed() { __b.seed(); __init(); }
  void seed(result_type s) { __b.seed(s); __init(); }
  template <__ftl_seed_seq Q> void seed(Q& q) { __b.seed(q); __init(); }
  const E& base() const { return __b; }
  result_type operator()() {
    using W = unsigned __int128;
    unsigned long j = (unsigned long)((W)K * (__y - E::min()) / ((W)(E::max() - E::min()) + 1));
    __y = __v[j];
    __v[j] = __b();
    return __y;
  }
  void discard(unsigned long long z) {
    for (; z != 0; --z) (*this)();
  }
  bool operator==(const shuffle_order_engine& o) const {
    if (!(__b == o.__b) || __y != o.__y) return false;
    for (unsigned long i = 0; i < K; i++)
      if (__v[i] != o.__v[i]) return false;
    return true;
  }
};
template <class E, unsigned long W, class U> class independent_bits_engine {
 public:
  static_assert(0 < W && W <= sizeof(U) * 8, "independent_bits_engine needs 0 < w <= digits of UIntType");
  using result_type = U;
  E __b;
  static constexpr U min() { return 0; }
  static constexpr U max() { return W >= sizeof(U) * 8 ? ~(U)0 : (U)(((U)1 << W) - 1); }
  independent_bits_engine() {}
  explicit independent_bits_engine(result_type s) : __b(s) {}
  template <__ftl_seed_seq Q> explicit independent_bits_engine(Q& q) : __b(q) {}
  explicit independent_bits_engine(const E& e) : __b(e) {}
  explicit independent_bits_engine(E&& e) : __b(static_cast<E&&>(e)) {}
  void seed() { __b.seed(); }
  void seed(result_type s) { __b.seed(s); }
  template <__ftl_seed_seq Q> void seed(Q& q) { __b.seed(q); }
  const E& base() const { return __b; }
  U operator()() {
    using EU = typename E::result_type;
    using C = unsigned long;
    const EU r = (EU)(E::max() - E::min()) < numeric_limits<EU>::max() ? (EU)(E::max() - E::min() + 1) : (EU)0;
    const unsigned edig = numeric_limits<EU>::digits;
    unsigned m = edig;
    if (r) {
      m = 0;
      for (EU t = r; t > 1; t >>= 1) m++;
    }
    unsigned n = 0, n0 = 0, w0 = 0;
    C s0 = 0, s1 = 0, y0 = 0, y1 = 0;
    for (unsigned long i = 0; i < 2; i++) {
      n = (unsigned)((W + m - 1) / m + i);
      n0 = (unsigned)(n - W % n);
      w0 = (unsigned)(W / n);
      s0 = 0;
      s1 = 0;
      if (w0 < 64) {
        s0 = (C)1 << w0;
        s1 = s0 << 1;
      }
      y0 = 0;
      y1 = 0;
      if (r) {
        y0 = s0 * ((C)r / s0);
        if (s1) y1 = s1 * ((C)r / s1);
        if ((C)r - y0 <= y0 / n) break;
      } else {
        break;
      }
    }
    U sum = 0;
    for (unsigned long k = 0; k < n0; k++) {
      C u;
      do u = (C)(__b() - E::min());
      while (y0 && u >= y0);
      sum = (U)(s0 * sum + (s0 ? u % s0 : u));
    }
    for (unsigned long k = n0; k < n; k++) {
      C u;
      do u = (C)(__b() - E::min());
      while (y1 && u >= y1);
      sum = (U)(s1 * sum + (s1 ? u % s1 : u));
    }
    return sum;
  }
  void discard(unsigned long long z) {
    for (; z != 0; --z) (*this)();
  }
  bool operator==(const independent_bits_engine& o) const { return __b == o.__b; }
};
typedef subtract_with_carry_engine<unsigned long, 24, 10, 24> ranlux24_base;
typedef subtract_with_carry_engine<unsigned long, 48, 5, 12> ranlux48_base;
typedef discard_block_engine<ranlux24_base, 223, 23> ranlux24;
typedef discard_block_engine<ranlux48_base, 389, 11> ranlux48;
typedef shuffle_order_engine<minstd_rand0, 256> knuth_b;
template <class T = int> class geometric_distribution {
 public:
  using result_type = T;
  double __p, __log_q;
  geometric_distribution() : geometric_distribution(0.5) {}
  explicit geometric_distribution(double p) : __p(p), __log_q(log1p(-p)) {}
  double p() const { return __p; }
  void reset() {}
  template <class G> T operator()(G& g) {
    constexpr T most = numeric_limits<T>::max();
    for (int tries = 0; tries < 64; ++tries) {
      const double k = floor(log(1 - __ftl_canonical(g)) / __log_q);
      if (numeric_limits<T>::digits <= 53 ? k <= (double)most : k < (double)most) return (T)k;
    }
    return most;
  }
  __FTL_DIST_PARAM1(geometric_distribution, double, p, 0.5, 0, numeric_limits<T>::max())

};
template <class T = double> class lognormal_distribution {
 public:
  using result_type = T;
  T __m, __s;
  normal_distribution<T> __nd;
  lognormal_distribution() : lognormal_distribution(0) {}
  explicit lognormal_distribution(T m, T s = 1) : __m(m), __s(s) {}
  T m() const { return __m; }
  T s() const { return __s; }
  void reset() { __nd.reset(); }
  template <class G> T operator()(G& g) { return exp(__s * __nd(g) + __m); }
  __FTL_DIST_PARAM2(lognormal_distribution, T, m, 0, T, s, 1, 0, numeric_limits<T>::max(), d.__nd)
};
template <class T = double> class gamma_distribution {
 public:
  using result_type = T;
  T __alpha, __beta;
  double __d, __c;
  normal_distribution<T> __nd;
  gamma_distribution() : gamma_distribution(1) {}
  explicit gamma_distribution(T a, T b = 1) : __alpha(a), __beta(b) {
    __d = (a < 1 ? (double)a + 1 : (double)a) - 1.0 / 3;
    __c = 1 / sqrt(9 * __d);
  }
  T alpha() const { return __alpha; }
  T beta() const { return __beta; }
  void reset() { __nd.reset(); }
  template <class G> T operator()(G& g) {
    double draw;
    for (;;) {
      const double x = (double)__nd(g), root = 1 + __c * x;
      if (root <= 0) continue;
      const double cube = root * root * root, x2 = x * x, u = 1 - __ftl_canonical(g);
      draw = __d * cube;
      if (u < 1 - 0.0331 * (x2 * x2)) break;
      if (log(u) < x2 / 2 + __d * (1 - cube + log(cube))) break;
    }
    if (__alpha < 1) draw *= pow(1 - __ftl_canonical(g), 1 / (double)__alpha);
    return (T)(draw * __beta);
  }
  __FTL_DIST_PARAM2(gamma_distribution, T, alpha, 1, T, beta, 1, 0, numeric_limits<T>::max(), d.__nd)
};
template <class T = int> class binomial_distribution {
 public:
  using result_type = T;
  static constexpr int __steps = 4;
  static constexpr int __regions = 2 * __steps + 2;
  static constexpr double __from = 24;
  T __t;
  double __p;
  bool __hat = false;
  double __n, __pp, __m, __w, __lodds, __drift, __rest_m;
  double __sum[__regions], __top[__regions], __low[2 * __steps], __ratio[2];
  binomial_distribution() : binomial_distribution(1) {}
  explicit binomial_distribution(T t, double p = 0.5) : __t(t), __p(p) {
    __n = (double)t, __pp = p > 0.5 ? 1 - p : p;
    const double q = 1 - __pp, odds = __pp / q;
    __m = floor((__n + 1) * __pp);
    __w = fmax(1, floor(sqrt(__n * __pp * q) / 2 + 0.5));
    if (!(__n * __pp >= __from) || __m < __steps * __w + 1) {
      __low[0] = exp(__n * log1p(-__pp)), __top[0] = odds;
      return;
    }
    __hat = true;
    __lodds = log(odds), __drift = log((__n - __m) * __pp / (__m * q)), __rest_m = __rest(__m) + __rest(__n - __m);
    auto up = [&](double k) { return (__n - k) / (k + 1) * odds; };
    auto down = [&](double k) { return k / (__n - k + 1) / odds; };
    double right = 1, left = down(__m), total = 0;
    for (int i = 0; i < __steps; ++i) {
      const double far_r = __m + (i + 1) * __w - 1, far_l = __m - (i + 1) * __w;
      __top[2 * i] = right, __low[2 * i] = exp(__log_ratio(far_r)), right = __low[2 * i] * up(far_r);
      __top[2 * i + 1] = left, __low[2 * i + 1] = exp(__log_ratio(far_l)), left = __low[2 * i + 1] * down(far_l);
    }
    const double start_r = __m + __steps * __w, start_l = __m - __steps * __w - 1, rr = up(start_r), rl = down(start_l);
    __top[2 * __steps] = right, __ratio[0] = log(rr);
    __top[2 * __steps + 1] = left, __ratio[1] = log(rl);
    for (int r = 0; r < __regions; ++r) {
      total += r < 2 * __steps ? __w * __top[r] : __top[r] / (1 - (r == 2 * __steps ? rr : rl));
      __sum[r] = total;
    }
  }
  T t() const { return __t; }
  double p() const { return __p; }
  void reset() {}
  static double __rest(double x) {
    constexpr double b2 = 1.0 / 6, b4 = -1.0 / 30, b6 = 1.0 / 42, b8 = -1.0 / 30;
    const double r = 1 / x, r2 = r * r;
    return r * (b2 / 2 + r2 * (b4 / 12 + r2 * (b6 / 30 + r2 * (b8 / 56))));
  }
  double __log_ratio(double k) const {
    const double j = k - __m, rest = __n - k;
    if (k < 16 || rest < 16)
      return lgamma(__m + 1) - lgamma(k + 1) + lgamma(__n - __m + 1) - lgamma(rest + 1) + j * __lodds;
    return j * __drift - (k + 0.5) * log1p(j / __m) - (rest + 0.5) * log1p(-j / (__n - __m)) + __rest_m - __rest(k)
           - __rest(rest);
  }
  template <class G> double __search(G& g) const {
    if (__n == 0 || __pp == 0) return 0;
    for (;;) {
      double left = __ftl_canonical(g), mass = __low[0];
      for (double k = 0; k <= __n; ++k) {
        if (left < mass) return k;
        left -= mass;
        mass *= (__n - k) / (k + 1) * __top[0];
      }
    }
  }
  template <class G> double __reject(G& g) const {
    for (;;) {
      const double pick = __ftl_canonical(g) * __sum[__regions - 1];
      int r = 0;
      while (r < __regions - 1 && pick >= __sum[r]) ++r;
      const double u = __ftl_canonical(g);
      if (r < 2 * __steps) {
        const double from = r ? __sum[r - 1] : 0, at = fmin(floor((pick - from) / (__sum[r] - from) * __w), __w - 1);
        const double out = (r >> 1) * __w + at, k = r & 1 ? __m - 1 - out : __m + out;
        const double h = u * __top[r];
        if (h < __low[r] || h < exp(__log_ratio(k))) return k;
      } else {
        const int side = r - 2 * __steps;
        const double j = floor(log(1 - __ftl_canonical(g)) / __ratio[side]);
        const double k = side ? __m - __steps * __w - 1 - j : __m + __steps * __w + j;
        if (k < 0 || k > __n) continue;
        if (log(u * __top[r]) + j * __ratio[side] < __log_ratio(k)) return k;
      }
    }
  }
  template <class G> T operator()(G& g) {
    const bool flip = __p > 0.5;
    const double count = __hat ? __reject(g) : __search(g);
    return (T)(flip ? (double)__t - count : count);
  }
  __FTL_DIST_PARAM2(binomial_distribution, T, t, 1, double, p, 0.5, 0, __t, __ftl_nd_text<double>{})
};
template <class T = double> class chi_squared_distribution {
 public:
  using result_type = T;
  T __n;
  gamma_distribution<T> __gd;
  chi_squared_distribution() : chi_squared_distribution(1) {}
  explicit chi_squared_distribution(T n) : __n(n), __gd(n / 2) {}
  T n() const { return __n; }
  void reset() { __gd.reset(); }
  template <class G> T operator()(G& g) { return 2 * __gd(g); }
  __FTL_DIST_PARAM1(chi_squared_distribution, T, n, 1, 0, numeric_limits<T>::max(), d.__gd)
};
template <class T = double> class cauchy_distribution {
 public:
  __FTL_DIST_AB(cauchy_distribution, 0)
  template <class G> T operator()(G& g) {
    T u;
    do u = __ftl_canonical(g);
    while (u == 0.5);
    return __a + __b * tan(3.1415926535897932384626433832795029 * u);
  }
  __FTL_DIST_PARAM2(cauchy_distribution, T, a, 0, T, b, 1, numeric_limits<T>::lowest(), numeric_limits<T>::max())
};
template <class T = double> class student_t_distribution {
 public:
  using result_type = T;
  T __n;
  normal_distribution<T> __nd;
  gamma_distribution<T> __gd;
  student_t_distribution() : student_t_distribution(1) {}
  explicit student_t_distribution(T n) : __n(n), __gd(n / 2, 2) {}
  T n() const { return __n; }
  void reset() { __nd.reset(); __gd.reset(); }
  template <class G> T operator()(G& g) {
    T z = __nd(g);
    return z * sqrt(__n / __gd(g));
  }
  __FTL_DIST_PARAM1(student_t_distribution, T, n, 1, numeric_limits<T>::lowest(), numeric_limits<T>::max(),
                    d.__nd, d.__gd)
};
template <class T = double> class fisher_f_distribution {
 public:
  using result_type = T;
  T __m, __n;
  gamma_distribution<T> __gx, __gy;
  fisher_f_distribution() : fisher_f_distribution(1) {}
  explicit fisher_f_distribution(T m, T n = 1) : __m(m), __n(n), __gx(m / 2), __gy(n / 2) {}
  T m() const { return __m; }
  T n() const { return __n; }
  void reset() { __gx.reset(); __gy.reset(); }
  template <class G> T operator()(G& g) {
    T x = __gx(g) * __n;
    return x / (__gy(g) * __m);
  }
  __FTL_DIST_PARAM2(fisher_f_distribution, T, m, 1, T, n, 1, 0, numeric_limits<T>::max(), d.__gx, d.__gy)
};
template <class T = double> class weibull_distribution {
 public:
  __FTL_DIST_AB(weibull_distribution, 1)
  template <class G> T operator()(G& g) { return __b * pow(-log(1 - __ftl_canonical(g)), 1 / __a); }
  __FTL_DIST_PARAM2(weibull_distribution, T, a, 1, T, b, 1, 0, numeric_limits<T>::max())
};
template <class T = double> class extreme_value_distribution {
 public:
  __FTL_DIST_AB(extreme_value_distribution, 0)
  template <class G> T operator()(G& g) { return __a - __b * log(-log(1 - __ftl_canonical(g))); }
  __FTL_DIST_PARAM2(extreme_value_distribution, T, a, 0, T, b, 1, numeric_limits<T>::lowest(),
                    numeric_limits<T>::max())
};
template <class T = int> class negative_binomial_distribution {
 public:
  using result_type = T;
  T __k;
  double __p;
  gamma_distribution<double> __gd;
  negative_binomial_distribution() : negative_binomial_distribution(1) {}
  explicit negative_binomial_distribution(T k, double p = 0.5) : __k(k), __p(p), __gd(k, (1.0 - p) / p) {}
  T k() const { return __k; }
  double p() const { return __p; }
  void reset() { __gd.reset(); }
  template <class G> T operator()(G& g) {
    double y = __gd(g);
    poisson_distribution<T> pd(y);
    return pd(g);
  }
  __FTL_DIST_PARAM2(negative_binomial_distribution, T, k, 1, double, p, 0.5, 0, numeric_limits<T>::max(), d.__gd)
};
//@section random algorithm
template <class It, class G> void shuffle(It first, It last, G&& g) {
  auto left = last - first;
  if (left < 2) return;
  for (--left; left > 0; --left)
    std::iter_swap(first + left, first + (decltype(left))__ftl_uniform_u(g, (unsigned long)left));
}
//@section random
template <class R>
concept __ftl_rand_state = is_trivially_copyable_v<R> && requires(R& r) { r.discard(1ull); };
template <class C, class Tr, __ftl_rand_state R>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const R& r) {
  auto fl = os.flags(ios_base::dec | ios_base::left);
  auto fi = os.fill(os.widen(' '));
  for (unsigned long i = 0; i < sizeof(R); i += 8) {
    unsigned long w = 0;
    memcpy(&w, (const char*)&r + i, sizeof(R) - i < 8 ? sizeof(R) - i : 8);
    if (i) os << ' ';
    os << w;
  }
  os.flags(fl), os.fill(fi);
  return os;
}
template <class C, class Tr, __ftl_rand_state R> basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, R& r) {
  auto fl = is.flags(ios_base::dec | ios_base::skipws);
  char buf[sizeof(R) + 8];
  for (unsigned long i = 0; i < sizeof(R); i += 8) {
    unsigned long w = 0;
    if (!(is >> w)) return is.flags(fl), is;
    memcpy(buf + i, &w, 8);
  }
  memcpy((char*)&r, buf, sizeof(R));
  is.flags(fl);
  return is;
}
#undef __FTL_DIST_PARAM1
#undef __FTL_DIST_PARAM2
#undef __FTL_DIST_AB
