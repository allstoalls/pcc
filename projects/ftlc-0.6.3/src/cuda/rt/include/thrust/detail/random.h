// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "thrust.h"

namespace thrust {

template <class S, class T> void __ftl_put(S& s, const char*& gap, const T& v) {
  if constexpr (std::is_array_v<T>) for (const auto& x : v) thrust::__ftl_put(s, gap, x);
  else s << gap << v, gap = " ";
}
template <class S, class T> void __ftl_take(S& s, T& v) {
  if constexpr (std::is_array_v<T>) for (auto& x : v) s >> x;
  else s >> v;
}
#define __FTL_T_STATE(NAME, ...) \
  friend __FTL_T_HD bool operator==(const NAME&, const NAME&) = default; \
  template <class C, class R> \
  friend std::basic_ostream<C, R>& operator<<(std::basic_ostream<C, R>& o, const NAME& s) { \
    const auto flags = o.flags(std::ios_base::dec | std::ios_base::fixed | std::ios_base::left); \
    const char* gap = ""; \
    [&](const auto&... v) { (thrust::__ftl_put(o, gap, v), ...); }(__VA_ARGS__); \
    return o.flags(flags), o; \
  } \
  template <class C, class R> friend std::basic_istream<C, R>& operator>>(std::basic_istream<C, R>& i, NAME& s) { \
    const auto flags = i.flags(std::ios_base::dec | std::ios_base::skipws); \
    [&](auto&... v) { (thrust::__ftl_take(i, v), ...); }(__VA_ARGS__); \
    return i.flags(flags), i; \
  }

template <class U, U A, U C, U M> class linear_congruential_engine {
  U state_;

 public:
  using result_type = U;
  static constexpr U default_seed = 1, min = C == 0 ? 1 : 0, max = M - 1;
  __FTL_T_HD explicit linear_congruential_engine(U value = default_seed) { seed(value); }
  __FTL_T_HD void seed(U value = default_seed) {
    state_ = value % M;
    if (C == 0 && state_ == 0) state_ = 1;
  }
  __FTL_T_HD U operator()() { return state_ = (U)(((unsigned long long)state_ * A + C) % M); }
  __FTL_T_HD void discard(unsigned long long n) {
    unsigned long long a = A, c = C, ra = 1, rc = 0;
    for (; n; n >>= 1) {
      if (n & 1) rc = (rc * a + c) % M, ra = ra * a % M;
      c = (a * c + c) % M, a = a * a % M;
    }
    state_ = (U)((ra * state_ + rc) % M);
  }
  __FTL_T_STATE(linear_congruential_engine, s.state_)
};
typedef linear_congruential_engine<unsigned, 16807u, 0u, 2147483647u> minstd_rand0;
typedef linear_congruential_engine<unsigned, 48271u, 0u, 2147483647u> minstd_rand;
typedef minstd_rand default_random_engine;

template <class U, size_t W, size_t K, size_t Q, size_t S> class linear_feedback_shift_engine {
  U state_;

 public:
  using result_type = U;
  static constexpr U default_seed = 341, min = 0, max = (U)~(U)0 >> (sizeof(U) * 8 - W);
  __FTL_T_HD explicit linear_feedback_shift_engine(U value = default_seed) { seed(value); }
  __FTL_T_HD void seed(U value = default_seed) { state_ = value & max; }
  __FTL_T_HD U operator()() {
    const U low = (((state_ << Q) ^ state_) & max) >> (K - S);
    return state_ = (((state_ & (max << (W - K))) << S) ^ low) & max;
  }
  __FTL_T_HD void discard(unsigned long long n) { while (n--) (*this)(); }
  __FTL_T_STATE(linear_feedback_shift_engine, s.state_)
};
template <class A, size_t S, class B, size_t R = 0> class xor_combine_engine {
  A first_;
  B second_;

 public:
  using result_type = std::common_type_t<typename A::result_type, typename B::result_type>;
  static constexpr result_type min = 0, max = ((result_type)A::max << S) | ((result_type)B::max << R);
  xor_combine_engine() = default;
  __FTL_T_HD explicit xor_combine_engine(result_type s) : first_(s), second_(s) {}
  __FTL_T_HD void seed() { first_.seed(), second_.seed(); }
  __FTL_T_HD void seed(result_type s) { first_.seed(s), second_.seed(s); }
  __FTL_T_HD result_type operator()() { return ((result_type)first_() << S) ^ ((result_type)second_() << R); }
  __FTL_T_HD void discard(unsigned long long n) { while (n--) (*this)(); }
  __FTL_T_STATE(xor_combine_engine, s.first_, s.second_)
};
template <class U, size_t W, size_t S, size_t R> class subtract_with_carry_engine {
  U words_[R], carry_;
  unsigned next_;

 public:
  using result_type = U;
  static constexpr U default_seed = 19780503, min = 0, max = ((U)1 << W) - 1;
  __FTL_T_HD explicit subtract_with_carry_engine(U s = default_seed) { seed(s); }
  __FTL_T_HD void seed(U s = default_seed) {
    constexpr unsigned modulus = 2147483563u;
    linear_congruential_engine<unsigned, 40014u, 0u, modulus> g((unsigned)((s ? s : default_seed) % modulus));
    for (U& x : words_) x = g() & max;
    carry_ = words_[R - 1] == 0, next_ = 0;
  }
  __FTL_T_HD U operator()() {
    U& x = words_[next_];
    const U a = words_[next_ < S ? next_ + R - S : next_ - S], b = x + carry_;
    carry_ = a < b, x = (a - b) & max;
    next_ = next_ + 1 == R ? 0 : next_ + 1;
    return x;
  }
  __FTL_T_HD void discard(unsigned long long n) { while (n--) (*this)(); }
  friend __FTL_T_HD bool operator==(const subtract_with_carry_engine& a, const subtract_with_carry_engine& b) {
    const auto x = a.from_oldest(), y = b.from_oldest();
    for (size_t i = 0; i < R; i++)
      if (x.words_[i] != y.words_[i]) return false;
    return x.carry_ == y.carry_;
  }
  template <class C, class Q>
  friend std::basic_ostream<C, Q>& operator<<(std::basic_ostream<C, Q>& o, const subtract_with_carry_engine& s) {
    const auto t = s.from_oldest();
    const char* gap = "";
    thrust::__ftl_put(o, gap, t.words_);
    thrust::__ftl_put(o, gap, t.carry_);
    return o;
  }
  template <class C, class Q>
  friend std::basic_istream<C, Q>& operator>>(std::basic_istream<C, Q>& i, subtract_with_carry_engine& s) {
    s.next_ = 0;
    thrust::__ftl_take(i, s.words_);
    thrust::__ftl_take(i, s.carry_);
    return i;
  }

 private:
  __FTL_T_HD subtract_with_carry_engine from_oldest() const {
    subtract_with_carry_engine t = *this;
    for (unsigned i = 0; i < R; i++) t.words_[i] = words_[(next_ + i) % R];
    return t.next_ = 0, t;
  }
};
template <class E, size_t P, size_t R> class discard_block_engine {
  E engine_;
  unsigned used_ = 0;

 public:
  using result_type = typename E::result_type;
  static constexpr result_type min = E::min, max = E::max;
  discard_block_engine() = default;
  __FTL_T_HD explicit discard_block_engine(result_type s) : engine_(s) {}
  __FTL_T_HD void seed() { engine_.seed(), used_ = 0; }
  __FTL_T_HD void seed(result_type s) { engine_.seed(s), used_ = 0; }
  __FTL_T_HD result_type operator()() {
    if (used_ == R) engine_.discard(P - R), used_ = 0;
    return ++used_, engine_();
  }
  __FTL_T_HD void discard(unsigned long long n) { while (n--) (*this)(); }
  __FTL_T_STATE(discard_block_engine, s.engine_, s.used_)
};
typedef subtract_with_carry_engine<unsigned, 24, 10, 24> ranlux24_base;
typedef subtract_with_carry_engine<unsigned long long, 48, 5, 12> ranlux48_base;
typedef discard_block_engine<ranlux24_base, 223, 23> ranlux24;
typedef discard_block_engine<ranlux48_base, 389, 11> ranlux48;
typedef xor_combine_engine<
    linear_feedback_shift_engine<unsigned, 32, 31, 13, 12>, 0,
    xor_combine_engine<linear_feedback_shift_engine<unsigned, 32, 29, 2, 4>, 0,
                       linear_feedback_shift_engine<unsigned, 32, 28, 3, 17>, 0>, 0> taus88;

#define __FTL_T_DISTRIBUTION(NAME, FIRST, SECOND) \
  using param_type = thrust::pair<T, T>; \
  __FTL_T_HD explicit NAME(const param_type& parameters) : NAME(parameters.first, parameters.second) {} \
  __FTL_T_HD param_type param() const { return {FIRST, SECOND}; } \
  __FTL_T_HD void param(const param_type& parameters) { \
    FIRST = parameters.first; \
    SECOND = parameters.second; \
  } \
  __FTL_T_HD void reset() {} \
  template <class Engine> __FTL_T_HD T operator()(Engine& engine, const param_type& parameters) { \
    return NAME(parameters)(engine); \
  } \
  __FTL_T_STATE(NAME, s.FIRST, s.SECOND)

template <class T = double> class uniform_real_distribution {
  T a_, b_;

 public:
  using result_type = T;
  __FTL_T_HD explicit uniform_real_distribution(T a = 0, T b = 1) : a_(a), b_(b) {}
  template <class G> __FTL_T_HD T operator()(G& g) const {
    T u = (T)(g() - G::min) / (T)((double)(G::max - G::min) + 1.0);
    return a_ + u * (b_ - a_);
  }
  __FTL_T_HD T a() const { return a_; }
  __FTL_T_HD T b() const { return b_; }
  __FTL_T_HD T min() const { return a_; }
  __FTL_T_HD T max() const { return b_; }
  __FTL_T_DISTRIBUTION(uniform_real_distribution, a_, b_)
};
template <class T = int> class uniform_int_distribution {
  T a_, b_;

 public:
  using result_type = T;
  __FTL_T_HD explicit uniform_int_distribution(T a = 0, T b = std::numeric_limits<T>::max()) : a_(a), b_(b) {}
  template <class G> __FTL_T_HD T operator()(G& g) const {
    const double fraction = static_cast<double>(g() - G::min) / (static_cast<double>(G::max - G::min) + 1.0);
    const double draw = a_ + fraction * (static_cast<double>(b_) + 1.0 - a_);
    constexpr T least = std::numeric_limits<T>::min(), most = std::numeric_limits<T>::max();
    const T value = draw >= static_cast<double>(most)    ? most
                    : draw <= static_cast<double>(least) ? least
                                                         : static_cast<T>(draw);
    const T low = b_ < a_ ? b_ : a_, high = b_ < a_ ? a_ : b_;
    return value < low ? low : value > high ? high : value;
  }
  __FTL_T_HD T a() const { return a_; }
  __FTL_T_HD T b() const { return b_; }
  __FTL_T_HD T min() const { return a_; }
  __FTL_T_HD T max() const { return b_; }
  __FTL_T_DISTRIBUTION(uniform_int_distribution, a_, b_)
};
template <class T = double> class normal_distribution {
  T mean_, stddev_;

 public:
  using result_type = T;
  __FTL_T_HD explicit normal_distribution(T m = 0, T s = 1) : mean_(m), stddev_(s) {}
  template <class G> __FTL_T_HD T operator()(G& g) {
    double u = ((double)(g() - G::min) + 0.5) / ((double)(G::max - G::min) + 1.0);
    return mean_ + stddev_ * (T)::normcdfinv(u);
  }
  __FTL_T_HD T mean() const { return mean_; }
  __FTL_T_HD T stddev() const { return stddev_; }
  __FTL_T_HD T min() const { return -max(); }
  __FTL_T_HD T max() const { return std::numeric_limits<T>::max(); }
  __FTL_T_DISTRIBUTION(normal_distribution, mean_, stddev_)
};
#undef __FTL_T_DISTRIBUTION
#undef __FTL_T_STATE

namespace __ftl_host {
template <class G> double __ftl_fraction(G& g) {
  const double u = (double)(g() - G::min) / ((double)(G::max - G::min) + 1.0);
  if constexpr (sizeof(typename G::result_type) > 4) return u < 1.0 ? u : 0x1.fffffffffffffp-1;
  return u;
}
template <class I, class G> void shuffle(I a, I b, G& g) {
  for (ptrdiff_t n = b - a; n > 1; --n) {
    const ptrdiff_t k = (ptrdiff_t)(__ftl_fraction(g) * (double)n);
    iterator_value_t<I> t = a[n - 1];
    a[n - 1] = a[k], a[k] = t;
  }
}
template <class I, class O, class G> O shuffle_copy(I a, I b, O o, G& g) {
  const ptrdiff_t n = b - a;
  for (ptrdiff_t i = 0; i < n; ++i) {
    const ptrdiff_t k = (ptrdiff_t)(__ftl_fraction(g) * (double)(i + 1));
    if (k != i) o[i] = o[k];
    o[k] = a[i];
  }
  return o + n;
}
}
namespace __ftl_dev {
struct permutation {
  enum { ROUNDS = 12 };
  u64 n, key[ROUNDS];
  int bits = 6;
  template <class G> permutation(u64 items, G& g) : n(items) {
    while (n >> bits) ++bits;
    for (u64& k : key) {
      k = g();
      k = mix(k << 32 ^ g());
    }
  }
  __FTL_T_HD static u64 mix(u64 x) {
    constexpr u64 factor = 0xd6e8feb86659fd93;
    x = (x ^ x >> 32) * factor;
    x = (x ^ x >> 32) * factor;
    return x ^ x >> 32;
  }
  __device__ u64 operator()(u64 i) const {
    const int half = bits / 2;
    const u64 low_mask = (1ull << half) - 1, high_mask = (1ull << (bits - half)) - 1;
    do {
      u64 low = i & low_mask, high = i >> half;
      #pragma unroll
      for (int round = 0; round < ROUNDS; round += 2) {
        low ^= mix(high ^ key[round]) & low_mask;
        high ^= mix(low ^ key[round + 1]) & high_mask;
      }
      i = high << half | low;
    } while (i >= n);
    return i;
  }
};
template <class I, class O, class G> O shuffle_copy(const run& c, I a, I b, O o, G& g) {
  const u64 n = b - a;
  auto p = raw(a);
  auto q = raw(o);
  const permutation from(n, g);
  return each(c, n, [=] __device__(u64 i) mutable { q[i] = p[from(i)]; }), o + n;
}
template <class I, class G> void shuffle(const run& c, I a, I b, G& g) {
  typedef value_t<I> V;
  const u64 n = b - a;
  scratch t(c, n * sizeof(V));
  V* items = (V*)t.data;
  __ftl_dev::copy(c, a, b, items);
  __ftl_dev::shuffle_copy(c, items, items + n, a, g);
  c.sync();
}
}
template <class P, class I, class G> void __ftl_shuffle(I a, I b, G& g, const auto&... policy) {
  if constexpr (__ftl_dev::use_kernels<__ftl_dev::needs<>, P, I>())
    __ftl_dev::shuffle(__ftl_dev::run(policy...), a, b, g);
  else __ftl_loop<P>([](auto&&... x) { __ftl_host::shuffle(x...); }, a, b, g);
}
template <class P, class I, class O, class G> O __ftl_shuffle_copy(I a, I b, O o, G& g, const auto&... policy) {
  if constexpr (__ftl_dev::use_kernels<__ftl_dev::needs<>, P, I, O>())
    return __ftl_dev::shuffle_copy(__ftl_dev::run(policy...), a, b, o, g);
  else return __ftl_loop<P>([](auto&&... x) { return __ftl_host::shuffle_copy(x...); }, a, b, o, g);
}
template <__ftl_not_policy I, class G> void shuffle(I a, I b, G&& g) { __ftl_shuffle<void>(a, b, g); }
template <__ftl_is_policy P, class I, class G>
void shuffle(const P& p, I a, I b, G&& g) { __ftl_shuffle<P>(a, b, g, p); }
template <__ftl_not_policy I, class O, class G>
O shuffle_copy(I a, I b, O o, G&& g) { return __ftl_shuffle_copy<void>(a, b, o, g); }
template <__ftl_is_policy P, class I, class O, class G>
O shuffle_copy(const P& p, I a, I b, O o, G&& g) { return __ftl_shuffle_copy<P>(a, b, o, g, p); }
namespace random {
using thrust::default_random_engine;
using thrust::discard_block_engine;
using thrust::linear_congruential_engine;
using thrust::linear_feedback_shift_engine;
using thrust::minstd_rand;
using thrust::minstd_rand0;
using thrust::ranlux24;
using thrust::ranlux24_base;
using thrust::ranlux48;
using thrust::ranlux48_base;
using thrust::subtract_with_carry_engine;
using thrust::taus88;
using thrust::xor_combine_engine;
using thrust::normal_distribution;
using thrust::uniform_int_distribution;
using thrust::uniform_real_distribution;
}

}
