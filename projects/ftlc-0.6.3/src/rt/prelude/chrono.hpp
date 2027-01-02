// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section chrono ratio filesystem thread mutex condition_variable stop_token shared_mutex future semaphore latch barrier
template <long A, long B> struct __ftl_rgcd { static constexpr long value = __ftl_rgcd<B, A % B>::value; };
template <long A> struct __ftl_rgcd<A, 0> { static constexpr long value = A < 0 ? -A : A; };
template <long N, long D = 1> struct ratio {
  static_assert(D != 0 && N >= -__LONG_MAX__ && D >= -__LONG_MAX__, "ratio: zero denominator or value out of range");
  static constexpr long num = (D < 0 ? -N : N) / __ftl_rgcd<N, D>::value;
  static constexpr long den = (D < 0 ? -D : D) / __ftl_rgcd<N, D>::value;
  using type = ratio<(D < 0 ? -N : N) / __ftl_rgcd<N, D>::value, (D < 0 ? -D : D) / __ftl_rgcd<N, D>::value>;
};
template <class T> constexpr bool __ftl_is_ratio = false;
template <long N, long D> constexpr bool __ftl_is_ratio<ratio<N, D>> = true;
template <class T> concept __ftl_ratio = __ftl_is_ratio<T>;
typedef ratio<1, 1000000000> nano;
typedef ratio<1, 1000000> micro;
typedef ratio<1, 1000> milli;
typedef ratio<1, 100> centi;
typedef ratio<1, 10> deci;
typedef ratio<10, 1> deca;
typedef ratio<100, 1> hecto;
typedef ratio<1000, 1> kilo;
typedef ratio<1000000, 1> mega;
typedef ratio<1000000000, 1> giga;
typedef ratio<1, 1000000000000000000> atto;
typedef ratio<1, 1000000000000000> femto;
typedef ratio<1, 1000000000000> pico;
typedef ratio<1000000000000, 1> tera;
typedef ratio<1000000000000000, 1> peta;
typedef ratio<1000000000000000000, 1> exa;
template <__ftl_ratio A, __ftl_ratio B, long G = __ftl_rgcd<A::den, B::den>::value>
using ratio_add = typename ratio<A::num * (B::den / G) + B::num * (A::den / G), A::den / G * B::den>::type;
template <__ftl_ratio A, __ftl_ratio B> using ratio_subtract = ratio_add<A, ratio<-B::num, B::den>>;
template <__ftl_ratio A, __ftl_ratio B, long G = __ftl_rgcd<A::num, B::den>::value, long H = __ftl_rgcd<B::num, A::den>::value>
using ratio_multiply = typename ratio<A::num / G * (B::num / H), A::den / H * (B::den / G)>::type;
template <__ftl_ratio A, __ftl_ratio B> using ratio_divide = ratio_multiply<A, ratio<B::den, B::num>>;
template <__ftl_ratio A, __ftl_ratio B> constexpr bool ratio_equal_v = (A::num == B::num) && (A::den == B::den);
template <__ftl_ratio A, __ftl_ratio B> constexpr bool ratio_less_v = (__int128)A::num * B::den < (__int128)B::num * A::den;
template <class A, class B> constexpr bool ratio_not_equal_v = !ratio_equal_v<A, B>;
template <class A, class B> constexpr bool ratio_less_equal_v = !ratio_less_v<B, A>;
template <class A, class B> constexpr bool ratio_greater_v = ratio_less_v<B, A>;
template <class A, class B> constexpr bool ratio_greater_equal_v = !ratio_less_v<A, B>;
template <class A, class B> struct ratio_equal : bool_constant<ratio_equal_v<A, B>> {};
template <class A, class B> struct ratio_not_equal : bool_constant<ratio_not_equal_v<A, B>> {};
template <class A, class B> struct ratio_less : bool_constant<ratio_less_v<A, B>> {};
template <class A, class B> struct ratio_less_equal : bool_constant<ratio_less_equal_v<A, B>> {};
template <class A, class B> struct ratio_greater : bool_constant<ratio_greater_v<A, B>> {};
template <class A, class B> struct ratio_greater_equal : bool_constant<ratio_greater_equal_v<A, B>> {};
//@section chrono filesystem thread mutex condition_variable stop_token shared_mutex future semaphore latch barrier
namespace chrono {
constexpr long __ftl_gcd_c(long a, long b) { return b == 0 ? (a < 0 ? -a : a) : __ftl_gcd_c(b, a % b); }
template <class ToRep, class ToP, class R, class P> ToRep __ftl_dconv(R c) {
  constexpr long g = __ftl_gcd_c(P::num, ToP::num), h = __ftl_gcd_c(P::den, ToP::den);
  constexpr long n = (P::num / g) * (ToP::den / h), d = (P::den / h) * (ToP::num / g);
  using CR = common_type_t<ToRep, R, long>;
  if constexpr (d == 1) return (ToRep)((CR)c * (CR)n);
  else if constexpr (n == 1) return (ToRep)((CR)c / (CR)d);
  else return (ToRep)((CR)c * (CR)n / (CR)d);
}
template <class R> struct duration_values {
  static constexpr R zero() noexcept { return R(0); }
  static constexpr R min() noexcept {
    if constexpr (numeric_limits<R>::is_specialized) return numeric_limits<R>::lowest();
    else return R();
  }
  static constexpr R max() noexcept {
    if constexpr (numeric_limits<R>::is_specialized) return numeric_limits<R>::max();
    else return R();
  }
};
template <class Rep, class P> struct duration;
template <class R> struct treat_as_floating_point;
template <class Rep, class P, class R2, class P2> constexpr bool __ftl_exact_conv() {
  constexpr long a = P2::num / __ftl_gcd_c(P2::num, P::num), b = P::den / __ftl_gcd_c(P::den, P2::den);
  if constexpr (a > 0x7fffffffffffffffL / b) return false;
  else if constexpr (treat_as_floating_point<Rep>::value) return true;
  else if constexpr (treat_as_floating_point<R2>::value) return false;
  else return P::num / __ftl_gcd_c(P2::num, P::num) == 1 && P2::den / __ftl_gcd_c(P::den, P2::den) == 1;
}
template <class T> struct __ftl_is_duration : false_type {};
template <class R, class P> struct __ftl_is_duration<duration<R, P>> : true_type {};
template <class Rep, class P = ratio<1>> struct duration {
  using __ftl_lazy_members = void;
  static_assert(!__ftl_is_duration<Rep>::value, "duration: Rep cannot be a duration");
  static_assert(__ftl_is_ratio<P> && P::num > 0, "duration: Period must be a positive std::ratio");
  typedef Rep rep;
  typedef typename P::type period;
  template <class D2> using __ftl_dur_common = duration<common_type_t<Rep, typename D2::rep>,
      typename ratio<__ftl_gcd_c(P::num, D2::period::num), P::den / __ftl_gcd_c(P::den, D2::period::den) * D2::period::den>::type>;
  Rep __r;
  duration() = default;
  template <class R2> requires(is_same_v<R2, Rep> || (is_convertible_v<const R2&, Rep>
      && (treat_as_floating_point<Rep>::value || !treat_as_floating_point<R2>::value)))
  explicit duration(const R2& r) : __r(r) {}
  template <class R2, class P2> requires(is_convertible_v<const R2&, Rep> && __ftl_exact_conv<Rep, P, R2, P2>())
  duration(const duration<R2, P2>& o) : __r(__ftl_dconv<Rep, P, R2, P2>(o.__r)) {}
  Rep count() const { return __r; }
  static string __ftl_unit() {
    long pn = P::num, pd = P::den;
    if (pd == 1) {
      if (pn == 1) return "s";
      if (pn == 60) return "min";
      if (pn == 3600) return "h";
      if (pn == 86400) return "d";
      if (pn == 10) return "das";
      if (pn == 100) return "hs";
      if (pn == 1000) return "ks";
      if (pn == 1000000) return "Ms";
      if (pn == 1000000000) return "Gs";
      if (pn == 1000000000000) return "Ts";
      if (pn == 1000000000000000) return "Ps";
      if (pn == 1000000000000000000) return "Es";
      return "[" + to_string(pn) + "]s";
    }
    if (pn == 1) {
      if (pd == 1000) return "ms";
      if (pd == 1000000) return "us";
      if (pd == 1000000000) return "ns";
      if (pd == 100) return "cs";
      if (pd == 10) return "ds";
      if (pd == 1000000000000) return "ps";
      if (pd == 1000000000000000) return "fs";
      if (pd == 1000000000000000000) return "as";
    }
    return "[" + to_string(pn) + "/" + to_string(pd) + "]s";
  }
  static duration zero() noexcept { return duration(duration_values<Rep>::zero()); }
  static duration min() noexcept { return duration(duration_values<Rep>::min()); }
  static duration max() noexcept { return duration(duration_values<Rep>::max()); }
  duration<Rep, typename P::type> operator+() const { return duration<Rep, typename P::type>(__r); }
  duration<Rep, typename P::type> operator-() const { return duration<Rep, typename P::type>(-__r); }
  duration& operator+=(const duration& o) {
    __r += o.__r;
    return *this;
  }
  duration& operator-=(const duration& o) {
    __r -= o.__r;
    return *this;
  }
  duration& operator*=(Rep k) {
    __r *= k;
    return *this;
  }
  duration& operator/=(Rep k) {
    __r /= k;
    return *this;
  }
  duration& operator%=(const Rep& k) requires(!is_floating_point_v<Rep>) {
    __r %= k;
    return *this;
  }
  duration& operator%=(const duration& o) requires(!is_floating_point_v<Rep>) {
    __r %= o.__r;
    return *this;
  }
  duration& operator++() {
    ++__r;
    return *this;
  }
  duration& operator--() {
    --__r;
    return *this;
  }
  duration operator++(int) { return duration(__r++); }
  duration operator--(int) { return duration(__r--); }
  template <class R2> requires(is_convertible_v<const R2&, common_type_t<Rep, R2>>) auto operator*(const R2& k) const {
    using C = common_type_t<Rep, R2>;
    return chrono::duration<C, P>((C)__r * (C)k);
  }
  template <class R2> requires(!__ftl_is_duration<R2>::value && is_convertible_v<const R2&, common_type_t<Rep, R2>>)
  auto operator/(const R2& k) const {
    using C = common_type_t<Rep, R2>;
    return chrono::duration<C, P>((C)__r / (C)k);
  }
  template <class R2> requires(!__ftl_is_duration<R2>::value && is_convertible_v<const R2&, common_type_t<Rep, R2>>)
  duration<common_type_t<Rep, R2>, P> operator%(const R2& k) const {
    using C = common_type_t<Rep, R2>;
    return chrono::duration<C, P>((C)__r % (C)k);
  }
  Rep operator/(const duration& o) const { return __r / o.__r; }
  duration operator%(const duration& o) const { return duration(__r % o.__r); }
};
template <class R1, class P1, class R2, class P2> using __ftl_dcommon =
    duration<common_type_t<R1, R2>,
             typename ratio<__ftl_gcd_c(P1::num, P2::num), P1::den / __ftl_gcd_c(P1::den, P2::den) * P2::den>::type>;
template <class R1, class P1, class R2, class P2> auto operator+(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(C(a).__r + C(b).__r);
}
template <class R1, class P1, class R2, class P2> auto operator-(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(C(a).__r - C(b).__r);
}
template <class R1, class P1, class R2, class P2> auto operator/(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(a).__r / C(b).__r;
}
template <class R1, class P1, class R2, class P2> __ftl_dcommon<R1, P1, R2, P2> operator%(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(C(a).__r % C(b).__r);
}
template <class R1, class P1, class R2, class P2> bool operator==(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(a).__r == C(b).__r;
}
template <class R1, class P1, class R2, class P2> bool operator<(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(a).__r < C(b).__r;
}
template <class R1, class P1, class R2, class P2> bool operator>(const duration<R1, P1>& a, const duration<R2, P2>& b) { return b < a; }
template <class R1, class P1, class R2, class P2> bool operator<=(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  if constexpr (three_way_comparable<common_type_t<R1, R2>>) return C(a).__r <= C(b).__r;
  else return !(b < a);
}
template <class R1, class P1, class R2, class P2> bool operator>=(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  if constexpr (three_way_comparable<common_type_t<R1, R2>>) return C(a).__r >= C(b).__r;
  else return !(a < b);
}
template <class R1, class P1, class R2, class P2> requires three_way_comparable<common_type_t<R1, R2>>
auto operator<=>(const duration<R1, P1>& a, const duration<R2, P2>& b) {
  using C = __ftl_dcommon<R1, P1, R2, P2>;
  return C(a).__r <=> C(b).__r;
}
template <class R2, class R, class P> requires(is_convertible_v<const R2&, common_type_t<R, R2>>) auto operator*(const R2& k, const duration<R, P>& d) {
  return d * k;
}
template <class R, class P> requires(numeric_limits<R>::is_signed) duration<R, P> abs(const duration<R, P>& d) { return d.__r < 0 ? duration<R, P>(-d.__r) : d; }
template <class R> struct treat_as_floating_point : is_floating_point<R> {};
template <class R> constexpr bool treat_as_floating_point_v = treat_as_floating_point<R>::value;
typedef duration<long, nano> nanoseconds;
typedef duration<long, micro> microseconds;
typedef duration<long, milli> milliseconds;
typedef duration<long> seconds;
typedef duration<long, ratio<60>> minutes;
typedef duration<long, ratio<3600>> hours;
typedef duration<long, ratio<86400>> days;
typedef duration<long, ratio<604800>> weeks;
typedef duration<long, ratio<2629746>> months;
typedef duration<long, ratio<31556952>> years;
template <class D, class R, class P> requires __ftl_is_duration<D>::value D duration_cast(const duration<R, P>& d) {
  return D(__ftl_dconv<typename D::rep, typename D::period, R, P>(d.__r));
}
template <class D, class R, class P> requires __ftl_is_duration<D>::value D floor(const duration<R, P>& d) {
  D t = duration_cast<D>(d);
  if (d < t) t.__r -= 1;
  return t;
}
template <class D, class R, class P> requires __ftl_is_duration<D>::value D ceil(const duration<R, P>& d) {
  D t = duration_cast<D>(d);
  if (t < d) t.__r += 1;
  return t;
}
template <class D, class R, class P> requires __ftl_is_duration<D>::value D round(const duration<R, P>& d) {
  D lo = floor<D>(d);
  D hi = lo;
  hi.__r += 1;
  auto a = d - lo, b = hi - d;
  return (a < b) | (!(b < a) & (lo.__r % 2 == 0)) ? lo : hi;
}
template <class Clock, class Dur = typename Clock::duration> struct time_point;
struct steady_clock {
  static constexpr bool is_steady = true;
  typedef nanoseconds duration;
  typedef long rep;
  typedef nano period;
  typedef chrono::time_point<steady_clock, nanoseconds> time_point;
  static time_point now() noexcept;
};
typedef steady_clock high_resolution_clock;
struct system_clock {
  static constexpr bool is_steady = false;
  typedef nanoseconds duration;
  typedef long rep;
  typedef nano period;
  typedef chrono::time_point<system_clock, nanoseconds> time_point;
  static long to_time_t(const time_point& t) noexcept;
  static time_point from_time_t(long s) noexcept;
  static time_point now() noexcept;
};
struct file_clock {
  static constexpr bool is_steady = false;
  typedef nanoseconds duration;
  typedef long rep;
  typedef nano period;
  typedef chrono::time_point<file_clock, nanoseconds> time_point;
  static time_point now() noexcept;
  template <class D> static chrono::time_point<system_clock, D> to_sys(const chrono::time_point<file_clock, D>& t) {
    return chrono::time_point<system_clock, D>(t.__d);
  }
  template <class D> static chrono::time_point<file_clock, D> from_sys(const chrono::time_point<system_clock, D>& t) {
    return chrono::time_point<file_clock, D>(t.__d);
  }
};
inline bool is_am(const hours& h) { return h.count() >= 0 && h.count() <= 11; }
inline bool is_pm(const hours& h) { return h.count() >= 12 && h.count() <= 23; }
inline hours make12(const hours& h) { return hours(h.count() % 12 == 0 ? 12 : h.count() % 12); }
inline hours make24(const hours& h, bool pm) { return hours(h.count() % 12 + (pm ? 12 : 0)); }
template <class T> struct is_clock : bool_constant<requires {
  typename T::rep;
  typename T::period;
  typename T::duration;
  typename T::time_point;
  T::is_steady;
  T::now();
}> {};
template <class T> inline constexpr bool is_clock_v = is_clock<T>::value;
template <class R, class P> string __ftl_dur_text(const chrono::duration<R, P>& d, int fl, int prec) {
  string t(64, 0);
  int n;
  if constexpr (is_floating_point_v<R>) {
    auto put = [&] { return __ftl_od_fmt_float(&t[0], (int)t.size(), d.__r, d.__r, sizeof(R) > 8, fl, prec); };
    if ((n = put()) >= 64) t.resize(n + 1), put();
  } else {
    bool dec10 = (fl & ios_base::basefield) != ios_base::oct && (fl & ios_base::basefield) != ios_base::hex;
    bool neg = dec10 && d.__r < 0;
    unsigned long u = neg ? 0UL - (unsigned long)d.__r : (unsigned long)(make_unsigned_t<R>)d.__r;
    n = __ftl_fmt_uint(&t[0], u, neg, is_signed_v<R> && dec10 ? fl : fl & ~ios_base::showpos);
  }
  t.resize(n);
  return t + chrono::duration<R, P>::__ftl_unit();
}
template <class R> constexpr bool __ftl_dur_num = is_arithmetic_v<R> && sizeof(R) > 1 && !is_same_v<R, wchar_t>;
template <class C, class Tr, class R, class P>
basic_string<C, Tr> __ftl_dur_str(basic_ostream<C, Tr>& os, const chrono::duration<R, P>& d) {
  basic_ostringstream<C, Tr> s;
  s.flags(os.flags()), s.imbue(os.getloc()), s.precision(os.precision());
  if constexpr (is_integral_v<R>) s << +d.__r;
  else s << d.__r;
  s << chrono::duration<R, P>::__ftl_unit().c_str();
  return s.str();
}
template <class Tr, class R, class P>
basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const chrono::duration<R, P>& d) {
  if (os.width() != 0) {
    if constexpr (__ftl_dur_num<R>) return os << __ftl_dur_text(d, os.flags(), os.precision());
    else return os << __ftl_dur_str(os, d);
  }
  if constexpr (is_integral_v<R>) return os << +d.__r << chrono::duration<R, P>::__ftl_unit();
  else return os << d.__r << chrono::duration<R, P>::__ftl_unit();
}
}
inline chrono::hours operator""h(unsigned long long v) { return chrono::hours((long)v); }
inline chrono::minutes operator""min(unsigned long long v) { return chrono::minutes((long)v); }
inline chrono::seconds operator""s(unsigned long long v) { return chrono::seconds((long)v); }
inline chrono::milliseconds operator""ms(unsigned long long v) { return chrono::milliseconds((long)v); }
inline chrono::microseconds operator""us(unsigned long long v) { return chrono::microseconds((long)v); }
inline chrono::nanoseconds operator""ns(unsigned long long v) { return chrono::nanoseconds((long)v); }
inline chrono::duration<double, ratio<3600>> operator""h(long double v) { return chrono::duration<double, ratio<3600>>((double)v); }
inline chrono::duration<double, ratio<60>> operator""min(long double v) { return chrono::duration<double, ratio<60>>((double)v); }
inline chrono::duration<double> operator""s(long double v) { return chrono::duration<double>((double)v); }
inline chrono::duration<double, milli> operator""ms(long double v) { return chrono::duration<double, milli>((double)v); }
inline chrono::duration<double, micro> operator""us(long double v) { return chrono::duration<double, micro>((double)v); }
inline chrono::duration<double, nano> operator""ns(long double v) { return chrono::duration<double, nano>((double)v); }
namespace chrono {
template <class Clock, class Dur> struct time_point {
  using clock = Clock;
  using duration = Dur;
  template <class T2> using __ftl_tp_common = time_point<Clock, typename common_type<Dur, typename T2::duration>::type>;
  using rep = typename Dur::rep;
  using period = typename Dur::period;
  Dur __d;
  time_point() : __d(Dur::zero()) {}
  explicit time_point(const Dur& d) : __d(d) {}
  template <class D2> requires is_convertible_v<D2, Dur> time_point(const time_point<Clock, D2>& o) : __d(o.__d) {}
  static time_point min() noexcept { return time_point(Dur::min()); }
  static time_point max() noexcept { return time_point(Dur::max()); }
  Dur time_since_epoch() const { return __d; }
  time_point& operator+=(const Dur& d) { __d += d; return *this; }
  time_point& operator-=(const Dur& d) { __d -= d; return *this; }
  time_point& operator++() { ++__d; return *this; }
  time_point& operator--() { --__d; return *this; }
  time_point operator++(int) { return time_point(__d++); }
  time_point operator--(int) { return time_point(__d--); }
};
template <class D> using sys_time = time_point<system_clock, D>;
typedef sys_time<seconds> sys_seconds;
typedef sys_time<days> sys_days;
struct local_t {};
template <class D> using local_time = time_point<local_t, D>;
typedef local_time<seconds> local_seconds;
typedef local_time<days> local_days;
inline steady_clock::time_point steady_clock::now() noexcept {
  long ts[2];
#if defined(__APPLE__)
  __ftl_clock_gettime(4, ts);
#else
  __ftl_clock_gettime(1, ts);
#endif
  return time_point(nanoseconds(ts[0] * 1000000000 + ts[1]));
}
inline system_clock::time_point system_clock::now() noexcept {
  long ts[2];
  __ftl_clock_gettime(0, ts);
  return time_point(nanoseconds(ts[0] * 1000000000 + ts[1]));
}
inline file_clock::time_point file_clock::now() noexcept { return time_point(system_clock::now().__d); }
inline long system_clock::to_time_t(const time_point& t) noexcept { return t.__d.count() / 1000000000; }
inline system_clock::time_point system_clock::from_time_t(long s) noexcept { return time_point(nanoseconds(s * 1000000000)); }
template <class C, class D1, class R2, class P2> auto operator+(const chrono::duration<R2, P2>& d, const time_point<C, D1>& t) { return t + d; }
template <class C, class D1, class R2, class P2> auto operator+(const time_point<C, D1>& t, const chrono::duration<R2, P2>& d) {
  auto s = t.__d + d;
  return time_point<C, decltype(s)>(s);
}
template <class C, class D1, class R2, class P2> auto operator-(const time_point<C, D1>& t, const chrono::duration<R2, P2>& d) {
  auto s = t.__d - d;
  return time_point<C, decltype(s)>(s);
}
template <class C, class D1, class D2> auto operator-(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d - b.__d; }
template <class C, class D1, class D2> bool operator==(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d == b.__d; }
template <class C, class D1, class D2> requires three_way_comparable_with<D1, D2>
auto operator<=>(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d <=> b.__d; }
template <class C, class D1, class D2> bool operator<(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d < b.__d; }
template <class C, class D1, class D2> bool operator>(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d > b.__d; }
template <class C, class D1, class D2> bool operator<=(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d <= b.__d; }
template <class C, class D1, class D2> bool operator>=(const time_point<C, D1>& a, const time_point<C, D2>& b) { return a.__d >= b.__d; }
template <class D> using file_time = time_point<file_clock, D>;
template <class D, class C, class D1> requires __ftl_is_duration<D>::value auto floor(const time_point<C, D1>& t) {
  return time_point<C, D>(floor<D>(t.__d));
}
template <class D, class C, class D1> requires __ftl_is_duration<D>::value auto ceil(const time_point<C, D1>& t) {
  return time_point<C, D>(ceil<D>(t.__d));
}
template <class D, class C, class D1> requires __ftl_is_duration<D>::value auto round(const time_point<C, D1>& t) {
  return time_point<C, D>(round<D>(t.__d));
}
template <class D, class C, class D1> time_point<C, D> time_point_cast(const time_point<C, D1>& t) {
  return time_point<C, D>(duration_cast<D>(t.__d));
}
}
//@section chrono
namespace chrono {
inline long __ftl_days_from_civil_wide(long y, unsigned m, unsigned d) {
  y -= m <= 2;
  long era = (y >= 0 ? y : y - 399) / 400;
  unsigned yoe = (unsigned)(y - era * 400);
  unsigned doy = (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1;
  unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + (long)doe - 719468;
}
inline long __ftl_days_from_civil(long y, unsigned m, unsigned d) {
  if ((unsigned long)y + 32799 > 1032799) return __ftl_days_from_civil_wide(y, m, d);
  unsigned j = m <= 2;
  unsigned Y = (unsigned)(y + 32800) - j, M = j ? m + 12 : m, C = Y / 100;
  unsigned n = 1461 * Y / 4 - C + C / 4 + (979 * M - 2919) / 32 + d - 1;
  return (long)n - 12699422;
}
inline void __ftl_civil_from_days_wide(long z, int* yy, unsigned* mm, unsigned* dd) {
  z += 719468;
  long era = (z >= 0 ? z : z - 146096) / 146097;
  unsigned doe = (unsigned)(z - era * 146097);
  unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  long y = (long)yoe + era * 400;
  unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  unsigned mp = (5 * doy + 2) / 153;
  unsigned d = doy - (153 * mp + 2) / 5 + 1;
  unsigned m = mp < 10 ? mp + 3 : mp - 9;
  *yy = (int)(y + (m <= 2));
  *mm = m;
  *dd = d;
}
inline void __ftl_civil_from_days(long z, int* yy, unsigned* mm, unsigned* dd) {
  if ((unsigned long)z + 12699422 > 1012699422) return __ftl_civil_from_days_wide(z, yy, mm, dd);
  unsigned n = (unsigned)(z + 12699422);
  unsigned n1 = 4 * n + 3, c = n1 / 146097, nc = n1 % 146097 / 4;
  unsigned long p2 = 2939745UL * (4 * nc + 3);
  unsigned zy = (unsigned)(p2 >> 32), ny = (unsigned)p2 / 2939745 / 4;
  unsigned n3 = 2141 * ny + 197913, j = ny >= 306;
  *yy = (int)(100 * c + zy) - 32800 + (int)j;
  *mm = j ? (n3 >> 16) - 12 : n3 >> 16;
  *dd = (n3 & 0xFFFF) / 2141 + 1;
}
struct last_spec {};
const last_spec last{};
struct day {
  unsigned __d;
  day() = default;
  explicit day(unsigned d) noexcept : __d(d) {}
  explicit operator unsigned() const noexcept { return __d; }
  bool ok() const noexcept { return __d >= 1 && __d <= 31; }
  day& operator++() noexcept { ++__d; return *this; }
  day& operator--() noexcept { --__d; return *this; }
  day operator++(int) noexcept { day t = *this; ++__d; return t; }
  day operator--(int) noexcept { day t = *this; --__d; return t; }
  strong_ordering operator<=>(const day& o) const noexcept { return __d <=> o.__d; }
  day& operator+=(const days& n) noexcept { __d += (unsigned)n.count(); return *this; }
  day& operator-=(const days& n) noexcept { __d -= (unsigned)n.count(); return *this; }
  bool operator==(const day& o) const noexcept { return __d == o.__d; }
  day operator+(const days& n) const noexcept { return day(__d + (unsigned)n.count()); }
  day operator-(const days& n) const noexcept { return day(__d - (unsigned)n.count()); }
  days operator-(const day& o) const noexcept { return days((long)__d - (long)o.__d); }
};
struct month {
  unsigned __m;
  month() = default;
  constexpr explicit month(unsigned m) noexcept : __m(m) {}
  explicit operator unsigned() const noexcept { return __m; }
  bool ok() const noexcept { return __m >= 1 && __m <= 12; }
  month operator+(const months& n) const noexcept {
    long dm = (long)__m - 1 + n.count();
    long dy = (dm >= 0 ? dm : dm - 11) / 12;
    return month((unsigned)(dm - dy * 12 + 1));
  }
  month operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  months operator-(const month& o) const noexcept {
    long d = (long)__m - (long)o.__m;
    return months(d < 0 ? d + 12 : d);
  }
  month& operator+=(const months& n) noexcept { *this = *this + n; return *this; }
  month& operator-=(const months& n) noexcept { *this = *this - n; return *this; }
  month& operator++() noexcept { *this = *this + months(1); return *this; }
  month& operator--() noexcept { *this = *this - months(1); return *this; }
  month operator++(int) noexcept { month t = *this; ++*this; return t; }
  month operator--(int) noexcept { month t = *this; --*this; return t; }
  strong_ordering operator<=>(const month& o) const noexcept { return __m <=> o.__m; }
  bool operator==(const month& o) const noexcept { return __m == o.__m; }
};
struct year {
  int __y;
  year() = default;
  explicit year(int y) noexcept : __y(y) {}
  explicit operator int() const noexcept { return __y; }
  bool ok() const noexcept { return __y >= -32767 && __y <= 32767; }
  bool is_leap() const noexcept { return __y % 4 == 0 && (__y % 100 != 0 || __y % 400 == 0); }
  static year min() noexcept { return year(-32767); }
  static year max() noexcept { return year(32767); }
  year operator+(const years& n) const noexcept { return year(__y + (int)n.count()); }
  year operator-(const years& n) const noexcept { return year(__y - (int)n.count()); }
  years operator-(const year& o) const noexcept { return years(__y - o.__y); }
  year& operator+=(const years& n) noexcept { __y += (int)n.count(); return *this; }
  year& operator-=(const years& n) noexcept { __y -= (int)n.count(); return *this; }
  year& operator++() noexcept { ++__y; return *this; }
  year& operator--() noexcept { --__y; return *this; }
  year operator++(int) noexcept { year t = *this; ++__y; return t; }
  year operator--(int) noexcept { year t = *this; --__y; return t; }
  year operator+() const noexcept { return *this; }
  strong_ordering operator<=>(const year& o) const noexcept { return __y <=> o.__y; }
  year operator-() const noexcept { return year(-__y); }
  bool operator==(const year& o) const noexcept { return __y == o.__y; }
};
struct weekday_indexed;
struct weekday_last;
constexpr long __ftl_weekday_from_days(long z) { return (z + 4ul - (z < 0 ? 261 : 0)) % 7; }
struct weekday {
  unsigned __w;
  weekday() = default;
  constexpr explicit weekday(unsigned w) noexcept : __w(w == 7 ? 0 : w) {}
  weekday(const sys_days& d) noexcept {
    long z = d.__d.count();
    __w = (unsigned)__ftl_weekday_from_days(z);
  }
  explicit weekday(const local_days& d) noexcept : weekday(sys_days(d.__d)) {}
  unsigned c_encoding() const noexcept { return __w; }
  unsigned iso_encoding() const noexcept { return __w == 0 ? 7 : __w; }
  bool ok() const noexcept { return __w <= 6; }
  auto operator[](unsigned i) const noexcept { return weekday_indexed(*this, i); }
  auto operator[](last_spec) const noexcept { return weekday_last(*this); }
  weekday operator+(const days& n) const noexcept {
    long w = ((long)__w + n.count()) % 7;
    return weekday((unsigned)(w < 0 ? w + 7 : w));
  }
  weekday operator-(const days& n) const noexcept { return *this + days(-n.count()); }
  days operator-(const weekday& o) const noexcept {
    long d = ((long)__w - (long)o.__w) % 7;
    return days(d < 0 ? d + 7 : d);
  }
  weekday& operator+=(const days& n) noexcept { *this = *this + n; return *this; }
  weekday& operator-=(const days& n) noexcept { *this = *this - n; return *this; }
  weekday& operator++() noexcept { *this = *this + days(1); return *this; }
  weekday& operator--() noexcept { *this = *this - days(1); return *this; }
  weekday operator++(int) noexcept { weekday t = *this; ++*this; return t; }
  weekday operator--(int) noexcept { weekday t = *this; --*this; return t; }
  bool operator==(const weekday& o) const noexcept { return __w == o.__w; }
};
struct weekday_indexed {
  weekday __wd;
  unsigned __i;
  weekday_indexed() = default;
  weekday_indexed(const weekday& w, unsigned i) noexcept : __wd(w), __i(i) {}
  weekday weekday() const noexcept { return __wd; }
  unsigned index() const noexcept { return __i; }
  bool ok() const noexcept { return __wd.ok() && __i >= 1 && __i <= 5; }
  bool operator==(const weekday_indexed& o) const noexcept { return __wd == o.__wd && __i == o.__i; }
};
struct weekday_last {
  weekday __wd;
  explicit weekday_last(const weekday& w) noexcept : __wd(w) {}
  weekday weekday() const noexcept { return __wd; }
  bool ok() const noexcept { return __wd.ok(); }
  bool operator==(const weekday_last& o) const noexcept { return __wd == o.__wd; }
};
inline unsigned __ftl_last_day(int y, unsigned m) noexcept {
  static constexpr unsigned char k[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  if (m == 2 && y % 4 == 0 && (y % 100 != 0 || y % 400 == 0)) return 29;
  return m >= 1 && m <= 12 ? k[m - 1] : 0;
}
struct month_day {
  month __m;
  day __d;
  month_day() = default;
  month_day(const month& m, const day& d) noexcept : __m(m), __d(d) {}
  month month() const noexcept { return __m; }
  day day() const noexcept { return __d; }
  bool ok() const noexcept { return __m.ok() && __d.__d >= 1 && __d.__d <= (__m.__m == 2 ? 29 : __ftl_last_day(2001, __m.__m)); }
  bool operator==(const month_day& o) const noexcept { return __m == o.__m && __d == o.__d; }
  strong_ordering operator<=>(const month_day& o) const noexcept { return __m != o.__m ? __m <=> o.__m : __d <=> o.__d; }
};
struct month_day_last {
  month __m;
  explicit month_day_last(const month& m) noexcept : __m(m) {}
  month month() const noexcept { return __m; }
  bool ok() const noexcept { return __m.ok(); }
  bool operator==(const month_day_last& o) const noexcept { return __m == o.__m; }
  strong_ordering operator<=>(const month_day_last& o) const noexcept { return __m <=> o.__m; }
};
struct month_weekday {
  month __m;
  weekday_indexed __wdi;
  month_weekday(const month& m, const weekday_indexed& w) noexcept : __m(m), __wdi(w) {}
  month month() const noexcept { return __m; }
  weekday_indexed weekday_indexed() const noexcept { return __wdi; }
  bool ok() const noexcept { return __m.ok() && __wdi.ok(); }
  bool operator==(const month_weekday& o) const noexcept { return __m == o.__m && __wdi.__wd == o.__wdi.__wd && __wdi.__i == o.__wdi.__i; }
};
struct month_weekday_last {
  month __m;
  weekday_last __wdl;
  month_weekday_last(const month& m, const weekday_last& w) noexcept : __m(m), __wdl(w) {}
  month month() const noexcept { return __m; }
  weekday_last weekday_last() const noexcept { return __wdl; }
  bool ok() const noexcept { return __m.ok() && __wdl.ok(); }
  bool operator==(const month_weekday_last& o) const noexcept { return __m == o.__m && __wdl.__wd == o.__wdl.__wd; }
};
struct year_month {
  year __y;
  month __m;
  year_month() = default;
  year_month(const year& y, const month& m) noexcept : __y(y), __m(m) {}
  year year() const noexcept { return __y; }
  month month() const noexcept { return __m; }
  bool ok() const noexcept { return __y.ok() && __m.ok(); }
  year_month operator+(const months& n) const noexcept {
    long dm = (long)__m.__m - 1 + n.count();
    long dy = (dm >= 0 ? dm : dm - 11) / 12;
    return year_month(chrono::year(__y.__y + (int)dy), chrono::month((unsigned)(dm - dy * 12 + 1)));
  }
  year_month operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  year_month operator+(const years& n) const noexcept { return year_month(__y + n, __m); }
  year_month operator-(const years& n) const noexcept { return year_month(__y - n, __m); }
  months operator-(const year_month& o) const noexcept { return months(((long)__y.__y - o.__y.__y) * 12 + ((long)__m.__m - (long)o.__m.__m)); }
  year_month& operator+=(const months& n) noexcept { *this = *this + n; return *this; }
  year_month& operator-=(const months& n) noexcept { *this = *this - n; return *this; }
  year_month& operator+=(const years& n) noexcept { __y += n; return *this; }
  year_month& operator-=(const years& n) noexcept { __y -= n; return *this; }
  bool operator==(const year_month& o) const noexcept { return __y == o.__y && __m == o.__m; }
  strong_ordering operator<=>(const year_month& o) const noexcept { return __y != o.__y ? __y <=> o.__y : __m <=> o.__m; }
};
#define __FTL_YMD_OPS(X)                                                                                               \
  X& operator+=(const months& n) noexcept { *this = *this + n; return *this; }                                         \
  X& operator-=(const months& n) noexcept { *this = *this - n; return *this; }                                         \
  X& operator+=(const years& n) noexcept { *this = *this + n; return *this; }                                          \
  X& operator-=(const years& n) noexcept { *this = *this - n; return *this; }                                          \
  operator sys_days() const noexcept { return sys_days(days(__ftl_sysdays())); }                                       \
  explicit operator local_days() const noexcept { return local_days(days(__ftl_sysdays())); }
struct year_month_day {
  year __y;
  month __m;
  day __d;
  year_month_day() = default;
  year_month_day(const year& y, const month& m, const day& d) noexcept : __y(y), __m(m), __d(d) {}
  explicit year_month_day(const local_days& s) noexcept : year_month_day(sys_days(s.__d)) {}
  year_month_day(const sys_days& s) noexcept {
    int y;
    unsigned m, d;
    __ftl_civil_from_days(s.__d.count(), &y, &m, &d);
    __y = chrono::year(y);
    __m = chrono::month(m);
    __d = chrono::day(d);
  }
  year year() const noexcept { return __y; }
  month month() const noexcept { return __m; }
  day day() const noexcept { return __d; }
  bool ok() const noexcept { return __y.ok() && __m.ok() && __d.__d >= 1 && __d.__d <= __ftl_last_day(__y.__y, __m.__m); }
  year_month_day operator+(const months& n) const noexcept {
    year_month ym = year_month(__y, __m) + n;
    return year_month_day(ym.__y, ym.__m, __d);
  }
  year_month_day operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  year_month_day operator+(const years& n) const noexcept { return year_month_day(__y + n, __m, __d); }
  year_month_day operator-(const years& n) const noexcept { return year_month_day(__y - n, __m, __d); }
  long __key() const noexcept { return ((long)__y.__y * 256 + __m.__m) * 256 + __d.__d; }
  long __ftl_sysdays() const noexcept { return __ftl_days_from_civil(__y.__y, __m.__m, __d.__d); }
  __FTL_YMD_OPS(year_month_day)
  bool operator==(const year_month_day& o) const noexcept { return __key() == o.__key(); }
  strong_ordering operator<=>(const year_month_day& o) const noexcept { return __key() <=> o.__key(); }
};
struct year_month_day_last {
  year __y;
  month_day_last __mdl;
  year_month_day_last(const year& y, const month_day_last& mdl) noexcept : __y(y), __mdl(mdl) {}
  year year() const noexcept { return __y; }
  month month() const noexcept { return __mdl.__m; }
  month_day_last month_day_last() const noexcept { return __mdl; }
  day day() const noexcept { return chrono::day(__ftl_last_day(__y.__y, __mdl.__m.__m)); }
  bool ok() const noexcept { return __y.ok() && __mdl.ok(); }
  operator year_month_day() const noexcept { return year_month_day(__y, __mdl.__m, day()); }
  year_month_day_last operator+(const months& n) const noexcept {
    year_month ym = year_month(__y, __mdl.__m) + n;
    return year_month_day_last(ym.__y, chrono::month_day_last(ym.__m));
  }
  year_month_day_last operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  year_month_day_last operator+(const years& n) const noexcept { return year_month_day_last(__y + n, __mdl); }
  year_month_day_last operator-(const years& n) const noexcept { return year_month_day_last(__y - n, __mdl); }
  bool operator==(const year_month_day_last& o) const noexcept { return __y == o.__y && __mdl.__m == o.__mdl.__m; }
  strong_ordering operator<=>(const year_month_day_last& o) const noexcept { return __y != o.__y ? __y <=> o.__y : __mdl.__m <=> o.__mdl.__m; }
  long __ftl_sysdays() const noexcept { return __ftl_days_from_civil(__y.__y, __mdl.__m.__m, __ftl_last_day(__y.__y, __mdl.__m.__m)); }
  __FTL_YMD_OPS(year_month_day_last)
};
struct year_month_weekday {
  year __y;
  month __m;
  weekday_indexed __wdi;
  year_month_weekday() = default;
  year_month_weekday(const year& y, const month& m, const weekday_indexed& w) noexcept : __y(y), __m(m), __wdi(w) {}
  explicit year_month_weekday(const local_days& s) noexcept : year_month_weekday(sys_days(s.__d)) {}
  year_month_weekday(const sys_days& s) noexcept {
    int y;
    unsigned m, d;
    __ftl_civil_from_days(s.__d.count(), &y, &m, &d);
    __y = chrono::year(y);
    __m = chrono::month(m);
    __wdi = chrono::weekday_indexed(chrono::weekday(s), (d - 1) / 7 + 1);
  }
  year year() const noexcept { return __y; }
  month month() const noexcept { return __m; }
  weekday weekday() const noexcept { return __wdi.__wd; }
  unsigned index() const noexcept { return __wdi.__i; }
  weekday_indexed weekday_indexed() const noexcept { return __wdi; }
  bool ok() const noexcept {
    if (!__y.ok() || !__m.ok() || !__wdi.__wd.ok() || __wdi.__i < 1 || __wdi.__i > 5) return false;
    if (__wdi.__i < 5) return true;
    long first = __ftl_days_from_civil(__y.__y, __m.__m, 1);
    long w1 = __ftl_weekday_from_days(first);
    return ((long)__wdi.__wd.__w - w1 + 7) % 7 + 29 <= (long)__ftl_last_day(__y.__y, __m.__m);
  }
  year_month_weekday operator+(const months& n) const noexcept {
    year_month ym = year_month(__y, __m) + n;
    return year_month_weekday(ym.__y, ym.__m, __wdi);
  }
  year_month_weekday operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  year_month_weekday operator+(const years& n) const noexcept { return year_month_weekday(__y + n, __m, __wdi); }
  year_month_weekday operator-(const years& n) const noexcept { return year_month_weekday(__y - n, __m, __wdi); }
  bool operator==(const year_month_weekday& o) const noexcept { return __y == o.__y && __m == o.__m && __wdi == o.__wdi; }
  long __ftl_sysdays() const noexcept {
    long first = __ftl_days_from_civil(__y.__y, __m.__m, 1);
    long w1 = __ftl_weekday_from_days(first);
    long off = ((long)__wdi.__wd.__w - w1 + 7) % 7;
    return first + off + 7 * ((long)__wdi.__i - 1);
  }
  __FTL_YMD_OPS(year_month_weekday)
};
struct year_month_weekday_last {
  year __y;
  month __m;
  weekday_last __wdl;
  year_month_weekday_last(const year& y, const month& m, const weekday_last& w) noexcept : __y(y), __m(m), __wdl(w) {}
  year year() const noexcept { return __y; }
  month month() const noexcept { return __m; }
  weekday weekday() const noexcept { return __wdl.__wd; }
  weekday_last weekday_last() const noexcept { return __wdl; }
  bool ok() const noexcept { return __y.ok() && __m.ok() && __wdl.ok(); }
  year_month_weekday_last operator+(const months& n) const noexcept {
    year_month ym = year_month(__y, __m) + n;
    return year_month_weekday_last(ym.__y, ym.__m, __wdl);
  }
  year_month_weekday_last operator-(const months& n) const noexcept { return *this + months(-n.count()); }
  year_month_weekday_last operator+(const years& n) const noexcept { return year_month_weekday_last(__y + n, __m, __wdl); }
  year_month_weekday_last operator-(const years& n) const noexcept { return year_month_weekday_last(__y - n, __m, __wdl); }
  bool operator==(const year_month_weekday_last& o) const noexcept { return __y == o.__y && __m == o.__m && __wdl == o.__wdl; }
  long __ftl_sysdays() const noexcept {
    long lastd = __ftl_days_from_civil(__y.__y, __m.__m, __ftl_last_day(__y.__y, __m.__m));
    long wl = __ftl_weekday_from_days(lastd);
    return lastd - ((wl - (long)__wdl.__wd.__w + 7) % 7);
  }
  __FTL_YMD_OPS(year_month_weekday_last)
};
inline year_month operator/(const year& y, const month& m) noexcept { return year_month(y, m); }
inline year_month operator/(const year& y, int m) noexcept { return year_month(y, month((unsigned)m)); }
inline year_month_day operator/(const year_month& ym, const day& d) noexcept { return year_month_day(ym.__y, ym.__m, d); }
inline year_month_day operator/(const year_month& ym, int d) noexcept { return year_month_day(ym.__y, ym.__m, day((unsigned)d)); }
inline year_month_day_last operator/(const year_month& ym, last_spec) noexcept { return year_month_day_last(ym.__y, month_day_last(ym.__m)); }
inline year_month_weekday operator/(const year_month& ym, const weekday_indexed& w) noexcept { return year_month_weekday(ym.__y, ym.__m, w); }
inline year_month_weekday_last operator/(const year_month& ym, const weekday_last& w) noexcept { return year_month_weekday_last(ym.__y, ym.__m, w); }
inline month_day operator/(const month& m, const day& d) noexcept { return month_day(m, d); }
inline month_day operator/(const month& m, int d) noexcept { return month_day(m, day((unsigned)d)); }
inline month_day operator/(const day& d, const month& m) noexcept { return month_day(m, d); }
inline month_day operator/(const day& d, int m) noexcept { return month_day(month((unsigned)m), d); }
inline month_day_last operator/(const month& m, last_spec) noexcept { return month_day_last(m); }
inline month_day_last operator/(int m, last_spec) noexcept { return month_day_last(month((unsigned)m)); }
inline month_day_last operator/(last_spec, const month& m) noexcept { return month_day_last(m); }
inline month_day_last operator/(last_spec, int m) noexcept { return month_day_last(month((unsigned)m)); }
inline month_weekday operator/(const month& m, const weekday_indexed& w) noexcept { return month_weekday(m, w); }
inline month_weekday operator/(int m, const weekday_indexed& w) noexcept { return month_weekday(month((unsigned)m), w); }
inline month_weekday operator/(const weekday_indexed& w, const month& m) noexcept { return month_weekday(m, w); }
inline month_weekday operator/(const weekday_indexed& w, int m) noexcept { return month_weekday(month((unsigned)m), w); }
inline month_weekday_last operator/(const month& m, const weekday_last& w) noexcept { return month_weekday_last(m, w); }
inline month_weekday_last operator/(int m, const weekday_last& w) noexcept { return month_weekday_last(month((unsigned)m), w); }
inline month_weekday_last operator/(const weekday_last& w, const month& m) noexcept { return month_weekday_last(m, w); }
inline month_weekday_last operator/(const weekday_last& w, int m) noexcept { return month_weekday_last(month((unsigned)m), w); }
inline year_month_weekday operator/(const month_weekday& mw, const year& y) noexcept { return year_month_weekday(y, mw.__m, mw.__wdi); }
inline year_month_weekday operator/(const month_weekday& mw, int y) noexcept { return year_month_weekday(year(y), mw.__m, mw.__wdi); }
inline year_month_weekday operator/(const year& y, const month_weekday& mw) noexcept { return year_month_weekday(y, mw.__m, mw.__wdi); }
inline year_month_weekday operator/(int y, const month_weekday& mw) noexcept { return year_month_weekday(year(y), mw.__m, mw.__wdi); }
inline year_month_weekday_last operator/(const month_weekday_last& mw, const year& y) noexcept { return year_month_weekday_last(y, mw.__m, mw.__wdl); }
inline year_month_weekday_last operator/(const month_weekday_last& mw, int y) noexcept { return year_month_weekday_last(year(y), mw.__m, mw.__wdl); }
inline year_month_weekday_last operator/(const year& y, const month_weekday_last& mw) noexcept { return year_month_weekday_last(y, mw.__m, mw.__wdl); }
inline year_month_weekday_last operator/(int y, const month_weekday_last& mw) noexcept { return year_month_weekday_last(year(y), mw.__m, mw.__wdl); }
inline year_month_day operator/(const month_day& md, const year& y) noexcept { return year_month_day(y, md.__m, md.__d); }
inline year_month_day operator/(const month_day& md, int y) noexcept { return year_month_day(year(y), md.__m, md.__d); }
inline year_month_day operator/(const year& y, const month_day& md) noexcept { return year_month_day(y, md.__m, md.__d); }
inline year_month_day_last operator/(const year& y, const month_day_last& mdl) noexcept { return year_month_day_last(y, mdl); }
inline year_month_day_last operator/(const month_day_last& mdl, const year& y) noexcept { return year_month_day_last(y, mdl); }
inline year_month_day_last operator/(const month_day_last& mdl, int y) noexcept { return year_month_day_last(year(y), mdl); }
inline year_month_day_last operator/(int y, const month_day_last& mdl) noexcept { return year_month_day_last(year(y), mdl); }
inline year_month_day operator/(int y, const month_day& md) noexcept { return year_month_day(year(y), md.__m, md.__d); }
template <class N, class C> requires((is_same_v<N, days> || is_same_v<N, months> || is_same_v<N, years>) && !requires { typename C::period; } && requires(const C& c, const N& n) { { c + n } noexcept -> same_as<C>; })
C operator+(const N& n, const C& c) noexcept { return c + n; }
inline month_day operator/(int m, const day& d) noexcept { return month_day(month((unsigned)m), d); }
inline constexpr month January{1};
inline constexpr month February{2};
inline constexpr month March{3};
inline constexpr month April{4};
inline constexpr month May{5};
inline constexpr month June{6};
inline constexpr month July{7};
inline constexpr month August{8};
inline constexpr month September{9};
inline constexpr month October{10};
inline constexpr month November{11};
inline constexpr month December{12};
inline constexpr weekday Sunday{0};
inline constexpr weekday Monday{1};
inline constexpr weekday Tuesday{2};
inline constexpr weekday Wednesday{3};
inline constexpr weekday Thursday{4};
inline constexpr weekday Friday{5};
inline constexpr weekday Saturday{6};
inline long __ftl_leap_second_at(long i) {
  static const long at[] = {78796800,  94694400,  126230400, 157766400, 189302400, 220924800, 252460800,  283996800,  315532800,
                            362793600, 394329600, 425865600, 489024000, 567993600, 631152000, 662688000,  709948800,  741484800,
                            773020800, 820454400, 867715200, 915148800, 1136073600, 1230768000, 1341100800, 1435708800, 1483228800};
  return at[i];
}
inline long __ftl_leap_seconds(long s, bool utc) {
  long n = 0;
  while (n < 27 && s >= __ftl_leap_second_at(n) + (utc ? n + 1 : 0)) ++n;
  return n;
}
struct utc_clock {
  typedef nanoseconds duration;
  typedef long rep;
  typedef nano period;
  typedef chrono::time_point<utc_clock, nanoseconds> time_point;
  static constexpr bool is_steady = false;
  template <class D> static auto to_sys(const chrono::time_point<utc_clock, D>& t) {
    long s = floor<seconds>(t.__d).count(), n = __ftl_leap_seconds(s, true);
    auto d = t.__d - seconds(n);
    if (n < 27 && s == __ftl_leap_second_at(n) + n) d = decltype(d)(seconds(__ftl_leap_second_at(n))) - decltype(d)(1);
    return chrono::time_point<system_clock, decltype(d)>(d);
  }
  template <class D> static auto from_sys(const chrono::time_point<system_clock, D>& t) {
    auto d = t.__d + seconds(__ftl_leap_seconds(floor<seconds>(t.__d).count(), false));
    return chrono::time_point<utc_clock, decltype(d)>(d);
  }
  static chrono::time_point<utc_clock, nanoseconds> now() { return from_sys(chrono::time_point<system_clock, nanoseconds>(nanoseconds(system_clock::now().time_since_epoch()))); }
};
//@expand
#define __FTL_UTC_OFFSET_CLOCK(CLK, OFF)                                                                             \
struct CLK {                                                                                                         \
  typedef nanoseconds duration;                                                                                      \
  typedef long rep;                                                                                                  \
  typedef nano period;                                                                                               \
  typedef chrono::time_point<CLK, nanoseconds> time_point;                                                           \
  static constexpr bool is_steady = false;                                                                           \
  static constexpr long __off = OFF;                                                                                 \
  template <class D> static auto to_utc(const chrono::time_point<CLK, D>& t) {                                       \
    auto d = t.__d - seconds(__off);                                                                                 \
    return chrono::time_point<utc_clock, decltype(d)>(d);                                                            \
  }                                                                                                                  \
  template <class D> static auto from_utc(const chrono::time_point<utc_clock, D>& t) {                               \
    auto d = t.__d + seconds(__off);                                                                                 \
    return chrono::time_point<CLK, decltype(d)>(d);                                                                  \
  }                                                                                                                  \
  static chrono::time_point<CLK, nanoseconds> now() { return from_utc(utc_clock::now()); }                           \
};
__FTL_UTC_OFFSET_CLOCK(tai_clock, 378691210)
__FTL_UTC_OFFSET_CLOCK(gps_clock, -315964809)
template <class D> using utc_time = time_point<utc_clock, D>;
struct leap_second_info {
  bool is_leap_second;
  seconds elapsed;
};
template <class D> leap_second_info get_leap_second_info(const utc_time<D>& ut) {
  long s = floor<seconds>(ut.__d).count(), n = __ftl_leap_seconds(s, true);
  bool leap = n < 27 && s == __ftl_leap_second_at(n) + n;
  return {leap, seconds(n + leap)};
}
template <class D> using tai_time = time_point<tai_clock, D>;
template <class D> using gps_time = time_point<gps_clock, D>;
typedef utc_time<seconds> utc_seconds;
typedef tai_time<seconds> tai_seconds;
typedef gps_time<seconds> gps_seconds;
template <class Dest, class Src> struct clock_time_conversion {};
template <class C> struct clock_time_conversion<C, C> {
  template <class D> time_point<C, D> operator()(const time_point<C, D>& t) const { return t; }
};
template <> struct clock_time_conversion<system_clock, system_clock> {
  template <class D> sys_time<D> operator()(const sys_time<D>& t) const { return t; }
};
template <> struct clock_time_conversion<utc_clock, utc_clock> {
  template <class D> utc_time<D> operator()(const utc_time<D>& t) const { return t; }
};
template <> struct clock_time_conversion<utc_clock, system_clock> {
  template <class D> auto operator()(const sys_time<D>& t) const { return utc_clock::from_sys(t); }
};
template <> struct clock_time_conversion<system_clock, utc_clock> {
  template <class D> auto operator()(const utc_time<D>& t) const { return utc_clock::to_sys(t); }
};
template <class S> struct clock_time_conversion<system_clock, S> {
  template <class D> auto operator()(const time_point<S, D>& t) const -> decltype(S::to_sys(t)) { return S::to_sys(t); }
};
template <class C> struct clock_time_conversion<C, system_clock> {
  template <class D> auto operator()(const sys_time<D>& t) const -> decltype(C::from_sys(t)) { return C::from_sys(t); }
};
template <class S> struct clock_time_conversion<utc_clock, S> {
  template <class D> auto operator()(const time_point<S, D>& t) const -> decltype(S::to_utc(t)) { return S::to_utc(t); }
};
template <class C> struct clock_time_conversion<C, utc_clock> {
  template <class D> auto operator()(const utc_time<D>& t) const -> decltype(C::from_utc(t)) { return C::from_utc(t); }
};
template <class Dest, class Src, class D> auto clock_cast(const time_point<Src, D>& t) {
  using DS = clock_time_conversion<Dest, system_clock>;
  using DU = clock_time_conversion<Dest, utc_clock>;
  using SS = clock_time_conversion<system_clock, Src>;
  using US = clock_time_conversion<utc_clock, Src>;
  if constexpr (requires { clock_time_conversion<Dest, Src>{}(t); }) return clock_time_conversion<Dest, Src>{}(t);
  else if constexpr (requires { DS{}(SS{}(t)); }) return DS{}(SS{}(t));
  else if constexpr (requires { DU{}(US{}(t)); }) return DU{}(US{}(t));
  else if constexpr (requires { DU{}(clock_time_conversion<utc_clock, system_clock>{}(SS{}(t))); })
    return DU{}(clock_time_conversion<utc_clock, system_clock>{}(SS{}(t)));
  else return DS{}(clock_time_conversion<system_clock, utc_clock>{}(US{}(t)));
}
template <class Dur> struct hh_mm_ss {
  static constexpr unsigned __fwc() {
    unsigned long den = Dur::period::den, p = 1;
    for (unsigned n = 0; n <= 18; ++n, p *= 10)
      if (p % den == 0) return n;
    return 6;
  }
  static constexpr long __pow10(unsigned n) { return n == 0 ? 1 : 10 * __pow10(n - 1); }
  static constexpr unsigned fractional_width = __fwc();
  using precision = duration<common_type_t<typename Dur::rep, chrono::seconds::rep>, ratio<1, __pow10(fractional_width)>>;
  bool __neg;
  chrono::hours __h;
  chrono::minutes __m;
  chrono::seconds __s;
  precision __sub;
  hh_mm_ss() noexcept : hh_mm_ss(Dur::zero()) {}
  explicit hh_mm_ss(Dur d) : __neg(d < Dur::zero()) {
    Dur a = __neg ? Dur(-d) : d;
    __h = duration_cast<chrono::hours>(a);
    __m = duration_cast<chrono::minutes>(a - __h);
    __s = duration_cast<chrono::seconds>(a - __h - __m);
    __sub = duration_cast<precision>(a - __h - __m - __s);
  }
  bool is_negative() const noexcept { return __neg; }
  chrono::hours hours() const noexcept { return __h; }
  chrono::minutes minutes() const noexcept { return __m; }
  chrono::seconds seconds() const noexcept { return __s; }
  precision subseconds() const noexcept { return __sub; }
  precision to_duration() const noexcept {
    precision d = precision(__h + __m + __s + __sub);
    return __neg ? precision(-d) : d;
  }
  explicit operator precision() const noexcept { return to_duration(); }
  static constexpr unsigned __fw() { return fractional_width; }
};
template <class R, class P> hh_mm_ss(duration<R, P>) -> hh_mm_ss<duration<R, P>>;
}
inline chrono::year operator""y(unsigned long long v) { return chrono::year((int)v); }
inline chrono::day operator""d(unsigned long long v) { return chrono::day((unsigned)v); }
inline int __ftl_cal_put(char* b, const chrono::day& d) { return snprintf(b, 32, "%02u%s", d.__d, d.ok() ? "" : " is not a valid day"); }
inline int __ftl_cal_put(char* b, const chrono::month& m) {
  return m.ok() ? snprintf(b, 32, "%.3s", __ftl_mon_name[m.__m - 1]) : snprintf(b, 32, "%u is not a valid month", m.__m);
}
inline int __ftl_cal_put(char* b, const chrono::year& y) {
  return snprintf(b, 40, "%s%04ld%s", y.__y < 0 ? "-" : "", y.__y < 0 ? -(long)y.__y : (long)y.__y, y.ok() ? "" : " is not a valid year");
}
inline int __ftl_cal_put(char* b, const chrono::weekday& w) {
  return w.ok() ? snprintf(b, 32, "%.3s", __ftl_wday_name[w.__w]) : snprintf(b, 32, "%u is not a valid weekday", w.__w);
}
inline int __ftl_cal_put(char* b, const chrono::year_month_day& d) {
  int y = d.__y.__y;
  return snprintf(b, 64, "%s%04d-%02u-%02u%s", y < 0 ? "-" : "", y < 0 ? -y : y, d.__m.__m, d.__d.__d,
                  d.ok() ? "" : " is not a valid date");
}
template <class A, class B> int __ftl_cal_put2(char* b, const A& x, const char* sep, const B& y) {
  int n = __ftl_cal_put(b, x);
  n += snprintf(b + n, 8, "%s", sep);
  return n + __ftl_cal_put(b + n, y);
}
inline int __ftl_cal_put(char* b, const chrono::year_month& ym) { return __ftl_cal_put2(b, ym.__y, "/", ym.__m); }
inline int __ftl_cal_put(char* b, const chrono::month_day& md) { return __ftl_cal_put2(b, md.__m, "/", md.__d); }
inline int __ftl_cal_put(char* b, const chrono::month_day_last& m) {
  int n = __ftl_cal_put(b, m.__m);
  return n + snprintf(b + n, 8, "/last");
}
template <class D> long __ftl_subsec(const chrono::hh_mm_ss<D>& t) {
  using P = typename chrono::hh_mm_ss<D>::precision;
  if constexpr (!chrono::treat_as_floating_point_v<typename P::rep>) return (long)t.__sub.count();
  else {
    char b[40];
    snprintf(b, 40, "%.*f", (int)t.__fw(), (double)(t.__sub.count() / (typename P::rep)t.__pow10(t.__fw())));
    return strtol(b + 2, nullptr, 10);
  }
}
template <class D> int __ftl_cal_put(char* b, const chrono::hh_mm_ss<D>& t) {
  int n = snprintf(b, 72, "%s%02ld:%02ld:%02ld", t.__neg ? "-" : "", (long)t.__h.count(), (long)t.__m.count(),
                   (long)t.__s.count());
  unsigned w = chrono::hh_mm_ss<D>::__fw();
  return w ? n + snprintf(b + n, 24, ".%0*ld", (int)w, __ftl_subsec(t)) : n;
}
template <class D> int __ftl_cal_put(char* b, const chrono::time_point<chrono::system_clock, D>& t) {
  chrono::sys_days dp(chrono::floor<chrono::days>(t.__d));
  if constexpr (!chrono::treat_as_floating_point_v<typename D::rep> && ratio_less_equal_v<ratio<86400>, typename D::period>)
    return __ftl_cal_put(b, chrono::year_month_day(dp));
  else return __ftl_cal_put2(b, chrono::year_month_day(dp), " ", chrono::hh_mm_ss<D>(D(t.__d - dp.__d)));
}
template <class D> int __ftl_cal_put(char* b, const chrono::utc_time<D>& t) {
  bool leap = chrono::get_leap_second_info(t).is_leap_second;
  int n = __ftl_cal_put(b, chrono::utc_clock::to_sys(t - chrono::seconds(leap)));
  if (leap) memcpy(b + 17, "60", 2);
  return n;
}
template <class D> auto __ftl_as_sys(const chrono::time_point<chrono::tai_clock, D>& t) {
  auto d = t.__d - chrono::seconds(378691200);
  return chrono::time_point<chrono::system_clock, decltype(d)>(d);
}
template <class D> auto __ftl_as_sys(const chrono::time_point<chrono::local_t, D>& t) { return chrono::sys_time<D>(t.__d); }
template <class D> auto __ftl_as_sys(const chrono::time_point<chrono::file_clock, D>& t) {
  return chrono::sys_time<common_type_t<D, chrono::seconds>>(t.__d);
}
template <class D> auto __ftl_as_sys(const chrono::time_point<chrono::gps_clock, D>& t) {
  auto d = t.__d + chrono::seconds(315964800);
  return chrono::time_point<chrono::system_clock, decltype(d)>(d);
}
template <class C, class D> int __ftl_cal_put(char* b, const chrono::time_point<C, D>& t) requires requires { __ftl_as_sys(t); } {
  return __ftl_cal_put(b, __ftl_as_sys(t));
}
inline int __ftl_cal_put(char* b, const chrono::weekday_indexed& w) {
  int n = __ftl_cal_put(b, w.__wd);
  return n + snprintf(b + n, 40, "[%u%s]", w.__i, w.__i >= 1 && w.__i <= 5 ? "" : " is not a valid index");
}
inline int __ftl_cal_put(char* b, const chrono::weekday_last& w) {
  int n = __ftl_cal_put(b, w.__wd);
  return n + snprintf(b + n, 8, "[last]");
}
inline int __ftl_cal_put(char* b, const chrono::month_weekday& d) { return __ftl_cal_put2(b, d.__m, "/", d.__wdi); }
inline int __ftl_cal_put(char* b, const chrono::month_weekday_last& d) { return __ftl_cal_put2(b, d.__m, "/", d.__wdl); }
inline int __ftl_cal_put(char* b, const chrono::year_month_day_last& d) { return __ftl_cal_put2(b, d.__y, "/", d.__mdl); }
inline int __ftl_cal_put(char* b, const chrono::year_month_weekday& d) {
  return __ftl_cal_put2(b, chrono::year_month(d.__y, d.__m), "/", d.__wdi);
}
inline int __ftl_cal_put(char* b, const chrono::year_month_weekday_last& d) {
  return __ftl_cal_put2(b, chrono::year_month(d.__y, d.__m), "/", d.__wdl);
}
template <class T> ostream& __ftl_cal_out(ostream& os, const T& v) {
  char b[160];
  return os << string_view(b, __ftl_cal_put(b, v));
}
namespace chrono {
template <class Tr, class T> basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const T& v) requires requires(char* b) { __ftl_cal_put(b, v); } {
  return __ftl_cal_out(os, v);
}
template <class D> struct __ftl_with_seconds;
template <class R, class P> struct __ftl_with_seconds<duration<R, P>> { using type = duration<decltype(R() + 0L), typename ratio<1, P::den>::type>; };
struct sys_info {
  sys_seconds begin, end;
  seconds offset;
  minutes save;
  string abbrev;
};
enum class choose { earliest, latest };
struct local_info {
  static constexpr int unique = 0, nonexistent = 1, ambiguous = 2;
  int result;
  sys_info first, second;
};
template <class C, class D> string __ftl_tp_text(const time_point<C, D>& t) {
  char b[160];
  return string(b, __ftl_cal_put(b, t));
}
template <class D> string __ftl_nonexistent_msg(const local_time<D>& tp, const local_info& i) {
  return __ftl_tp_text(tp) + " is in a gap between\n" + __ftl_tp_text(i.first.end + i.first.offset) + ' ' + i.first.abbrev +
         " and\n" + __ftl_tp_text(i.second.begin + i.second.offset) + ' ' + i.second.abbrev +
         " which are both equivalent to\n" + __ftl_tp_text(i.first.end) + " UTC";
}
template <class D> string __ftl_ambiguous_msg(const local_time<D>& tp, const local_info& i) {
  string t = __ftl_tp_text(tp);
  return t + " is ambiguous.  It could be\n" + t + ' ' + i.first.abbrev + " == " + __ftl_tp_text(tp - i.first.offset) +
         " UTC or\n" + t + ' ' + i.second.abbrev + " == " + __ftl_tp_text(tp - i.second.offset) + " UTC";
}
class nonexistent_local_time : public runtime_error {
 public:
  template <class D> nonexistent_local_time(const local_time<D>& tp, const local_info& i) : runtime_error(__ftl_nonexistent_msg(tp, i)) {}
};
class ambiguous_local_time : public runtime_error {
 public:
  template <class D> ambiguous_local_time(const local_time<D>& tp, const local_info& i) : runtime_error(__ftl_ambiguous_msg(tp, i)) {}
};
class time_zone {
 public:
  string_view name() const noexcept { return "UTC"; }
  template <class D> sys_info get_info(const sys_time<D>&) const {
    return {sys_seconds(seconds::min()), sys_seconds(seconds::max()), seconds(0), minutes(0), "UTC"};
  }
  template <class D> sys_time<typename __ftl_with_seconds<D>::type> to_sys(const local_time<D>& t, choose = choose::earliest) const {
    return sys_time<typename __ftl_with_seconds<D>::type>(t.__d);
  }
  template <class D> local_time<typename __ftl_with_seconds<D>::type> to_local(const sys_time<D>& t) const {
    return local_time<typename __ftl_with_seconds<D>::type>(t.__d);
  }
  template <class D> local_info get_info(const local_time<D>&) const {
    return {local_info::unique, get_info(sys_seconds()), sys_info{}};
  }
  bool operator==(const time_zone&) const noexcept { return true; }
};
inline const time_zone* current_zone() {
  static const time_zone utc;
  return &utc;
}
inline const time_zone* locate_zone(string_view n) {
  for (const char* k : {"UTC", "Etc/UTC", "GMT", "Etc/GMT", "UCT", "Etc/UCT", "Zulu", "Etc/Zulu", "Universal", "Etc/Universal",
                        "GMT0", "GMT+0", "GMT-0", "Etc/GMT0", "Etc/GMT+0", "Etc/GMT-0", "Greenwich", "Etc/Greenwich"})
    if (n == k) return current_zone();
  throw runtime_error("FTLC does not support time zones other than UTC (\"" + string(n) + "\")");
}
template <class T> struct zoned_traits {};
template <> struct zoned_traits<const time_zone*> {
  static const time_zone* default_zone() { return locate_zone("UTC"); }
  static const time_zone* locate_zone(string_view n) { return chrono::locate_zone(n); }
};
template <class D, class TZ = const time_zone*> class zoned_time {
  using __tr = zoned_traits<TZ>;

 public:
  using duration = typename __ftl_with_seconds<D>::type;
  TZ __z;
  sys_time<duration> __t;
  zoned_time() requires requires { __tr::default_zone(); } : __z(__tr::default_zone()) {}
  zoned_time(const zoned_time&) = default;
  zoned_time& operator=(const zoned_time&) = default;
  zoned_time(const sys_time<D>& t) requires requires { __tr::default_zone(); } : __z(__tr::default_zone()), __t(t) {}
  explicit zoned_time(TZ z) : __z(std::move(z)) {}
  explicit zoned_time(string_view n) requires requires(string_view s) { __tr::locate_zone(s); } : __z(__tr::locate_zone(n)) {}
  template <class D2> requires(is_convertible_v<sys_time<D2>, sys_time<D>>)
  zoned_time(const zoned_time<D2, TZ>& o) : __z(o.__z), __t(o.__t) {}
  zoned_time(TZ z, const sys_time<D>& t) : __z(std::move(z)), __t(t) {}
  zoned_time(string_view n, const sys_time<D>& t) requires requires(string_view s) { __tr::locate_zone(s); } : zoned_time(__tr::locate_zone(n), t) {}
  zoned_time(TZ z, const local_time<D>& t) requires requires(TZ y) { { y->to_sys(t) } -> convertible_to<sys_time<duration>>; }
      : __z(std::move(z)), __t(__z->to_sys(t)) {}
  zoned_time(string_view n, const local_time<D>& t)
    requires requires(string_view s, TZ z) { __tr::locate_zone(s); { z->to_sys(t) } -> convertible_to<sys_time<duration>>; }
      : zoned_time(__tr::locate_zone(n), t) {}
  zoned_time(TZ z, const local_time<D>& t, choose c) requires requires(TZ y) { { y->to_sys(t, c) } -> convertible_to<sys_time<duration>>; }
      : __z(std::move(z)), __t(__z->to_sys(t, c)) {}
  zoned_time(string_view n, const local_time<D>& t, choose c)
    requires requires(string_view s, TZ z) { __tr::locate_zone(s); { z->to_sys(t, c) } -> convertible_to<sys_time<duration>>; }
      : zoned_time(__tr::locate_zone(n), t, c) {}
  template <class D2, class TZ2> requires is_convertible_v<sys_time<D2>, sys_time<D>>
  zoned_time(TZ z, const zoned_time<D2, TZ2>& o) : __z(std::move(z)), __t(o.__t) {}
  template <class D2, class TZ2> requires is_convertible_v<sys_time<D2>, sys_time<D>>
  zoned_time(TZ z, const zoned_time<D2, TZ2>& o, choose) : __z(std::move(z)), __t(o.__t) {}
  template <class D2, class TZ2> requires is_convertible_v<sys_time<D2>, sys_time<D>>
  zoned_time(string_view n, const zoned_time<D2, TZ2>& o) requires requires(string_view s) { __tr::locate_zone(s); } : __z(__tr::locate_zone(n)), __t(o.__t) {}
  template <class D2, class TZ2> requires is_convertible_v<sys_time<D2>, sys_time<D>>
  zoned_time(string_view n, const zoned_time<D2, TZ2>& o, choose) requires requires(string_view s) { __tr::locate_zone(s); } : __z(__tr::locate_zone(n)), __t(o.__t) {}
  zoned_time& operator=(const sys_time<D>& t) {
    __t = t;
    return *this;
  }
  zoned_time& operator=(const local_time<D>& t) {
    __t = __z->to_sys(t);
    return *this;
  }
  operator sys_time<duration>() const { return __t; }
  explicit operator local_time<duration>() const { return get_local_time(); }
  TZ get_time_zone() const { return __z; }
  sys_time<duration> get_sys_time() const { return __t; }
  local_time<duration> get_local_time() const { return __z->to_local(__t); }
  sys_info get_info() const { return __z->get_info(__t); }
};
template <class D1, class D2, class TZ> bool operator==(const zoned_time<D1, TZ>& a, const zoned_time<D2, TZ>& b) {
  return a.__z == b.__z && a.__t == b.__t;
}
template <class T> using __ftl_tz_rep = conditional_t<is_convertible_v<T, string_view>, const time_zone*, remove_cvref_t<T>>;
zoned_time() -> zoned_time<seconds>;
template <class D> zoned_time(sys_time<D>) -> zoned_time<common_type_t<D, seconds>>;
template <class T> zoned_time(T&&) -> zoned_time<seconds, __ftl_tz_rep<T>>;
template <class T, class D> zoned_time(T&&, sys_time<D>) -> zoned_time<common_type_t<D, seconds>, __ftl_tz_rep<T>>;
template <class T, class D> zoned_time(T&&, local_time<D>, choose = choose::earliest) -> zoned_time<common_type_t<D, seconds>, __ftl_tz_rep<T>>;
template <class D, class T, class TZ2> zoned_time(T&&, zoned_time<D, TZ2>, choose = choose::earliest) -> zoned_time<common_type_t<D, seconds>, __ftl_tz_rep<T>>;
using zoned_seconds = zoned_time<seconds>;
template <class Tr, class D, class TZ> basic_ostream<char, Tr>& operator<<(basic_ostream<char, Tr>& os, const chrono::zoned_time<D, TZ>& t) {
  return os << __ftl_tp_text(t.get_local_time()) + ' ' + t.get_info().abbrev;
}
}
struct __ftl_chrono_t {
  bool yset = false, centset = false;
  long sunw = -1, monw = -1;
  const char* zone = "UTC";
  long y = -32768, m = -1, d = -1, wd = -1, yday = -1, h = -1, mi = -1, sec = -1, sub = 0;
  long cent = -1, yy = -1;
  long isoy = -1, isow = -1;
  int subw = 0;
  bool neg = false;
  const char* dflt = nullptr;
  string cnt, unit;
  string text;
  void invalid(long v, int w, const char* what) {
    char b[48];
    snprintf(b, 48, "%s%0*ld", v < 0 ? "-" : "", w, v < 0 ? -v : v);
    text = b, text += " is not a valid ", text += what;
  }
  void date(const chrono::year_month_day& v) {
    y = v.__y.__y, m = v.__m.__m, d = v.__d.__d;
    chrono::sys_days s(v);
    wd = chrono::weekday(s).__w;
    yday = (s.__d - chrono::sys_days(chrono::year_month_day(v.__y, chrono::month(1), chrono::day(1))).__d).count() + 1;
  }
  template <class D> void hms(const chrono::hh_mm_ss<D>& t) {
    h = t.__h.count(), mi = t.__m.count(), sec = t.__s.count(), neg = t.__neg;
    subw = (int)chrono::hh_mm_ss<D>::__fw();
    if (subw) sub = __ftl_subsec(t);
  }
};
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year_month_day& v) {
  __ftl_chrono_t c;
  c.date(v), c.dflt = v.ok() ? "%F" : "%F is not a valid date";
  return c;
}
template <class D> __ftl_chrono_t __ftl_chrono_parts(const chrono::time_point<chrono::system_clock, D>& t) {
  __ftl_chrono_t c;
  chrono::sys_days dp(chrono::floor<chrono::days>(t.__d));
  c.date(chrono::year_month_day(dp));
  c.dflt = "%F";
  if constexpr (D::period::den != 1 || D::period::num % 86400) c.hms(chrono::hh_mm_ss<D>(D(t.__d - dp.__d))), c.dflt = "%F %T";
  else c.h = c.mi = c.sec = 0;
  return c;
}
template <class C, class D> __ftl_chrono_t __ftl_chrono_parts(const chrono::time_point<C, D>& t) requires requires { __ftl_as_sys(t); } {
  __ftl_chrono_t c = __ftl_chrono_parts(__ftl_as_sys(t));
  if constexpr (is_same_v<C, chrono::tai_clock>) c.zone = "TAI";
  else if constexpr (is_same_v<C, chrono::gps_clock>) c.zone = "GPS";
  return c;
}
template <class D> __ftl_chrono_t __ftl_chrono_parts(const chrono::utc_time<D>& t) {
  bool leap = chrono::get_leap_second_info(t).is_leap_second;
  __ftl_chrono_t c = __ftl_chrono_parts(chrono::utc_clock::to_sys(t - chrono::seconds(leap)));
  c.sec += leap;
  return c;
}
template <class D, class TZ> __ftl_chrono_t __ftl_chrono_parts(const chrono::zoned_time<D, TZ>& t) {
  __ftl_chrono_t c = __ftl_chrono_parts(t.get_sys_time());
  c.dflt = "%F %T %Z";
  return c;
}
template <class D> __ftl_chrono_t __ftl_chrono_parts(const chrono::hh_mm_ss<D>& t) {
  __ftl_chrono_t c;
  c.hms(t), c.dflt = "%T";
  return c;
}
template <class R, class P> __ftl_chrono_t __ftl_chrono_parts(const chrono::duration<R, P>& d) {
  __ftl_chrono_t c;
  c.hms(chrono::hh_mm_ss<chrono::duration<R, P>>(d));
  c.cnt = __ftl_fmt_one(d.count() < 0 ? -d.count() : d.count(), __ftl_fmt_spec{}), c.unit = chrono::duration<R, P>::__ftl_unit();
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::weekday& w) {
  __ftl_chrono_t c;
  c.wd = w.__w, c.dflt = "%a";
  if (!w.ok()) c.invalid(w.__w, 0, "weekday");
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::month& m) {
  __ftl_chrono_t c;
  c.m = m.__m, c.dflt = "%b";
  if (!m.ok()) c.invalid(m.__m, 0, "month");
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year& y) {
  __ftl_chrono_t c;
  c.y = y.__y, c.dflt = "%Y";
  if (!y.ok()) c.invalid(y.__y, 4, "year");
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::day& d) {
  __ftl_chrono_t c;
  c.d = d.__d, c.dflt = "%d";
  if (!d.ok()) c.invalid(d.__d, 2, "day");
  return c;
}
inline void __ftl_chrono_format(const __ftl_chrono_t& c, const char* p, const char* e, string& out);
template <class F> string __ftl_cal_s(const F& f) {
  auto c = __ftl_chrono_parts(f);
  if (!c.text.empty()) return c.text;
  string r;
  __ftl_chrono_format(c, c.dflt, c.dflt + strlen(c.dflt), r);
  return r;
}
inline string __ftl_cal_s(const chrono::weekday_indexed& v) {
  string i = to_string(v.__i);
  return __ftl_cal_s(v.__wd) + '[' + (v.__i >= 1 && v.__i <= 5 ? i : i + " is not a valid index") + ']';
}
inline string __ftl_cal_s(const chrono::weekday_last& v) { return __ftl_cal_s(v.__wd) + "[last]"; }
inline const char* __ftl_chrono_wdi_spec(unsigned i, bool m, bool y) {
  static const char* const t[3][6] = {{"%a[?]", "%a[1]", "%a[2]", "%a[3]", "%a[4]", "%a[5]"},
                                      {"%b/%a[?]", "%b/%a[1]", "%b/%a[2]", "%b/%a[3]", "%b/%a[4]", "%b/%a[5]"},
                                      {"%Y/%b/%a[?]", "%Y/%b/%a[1]", "%Y/%b/%a[2]", "%Y/%b/%a[3]", "%Y/%b/%a[4]", "%Y/%b/%a[5]"}};
  return t[y ? 2 : m ? 1 : 0][i <= 5 ? i : 0];
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::month_day& v) {
  __ftl_chrono_t c;
  c.m = v.__m.__m, c.d = v.__d.__d, c.dflt = "%b/%d";
  if (!v.ok()) c.text = __ftl_cal_s(v.__m) + '/' + __ftl_cal_s(v.__d);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::month_day_last& v) {
  __ftl_chrono_t c;
  c.m = v.__m.__m, c.dflt = "%b/last";
  if (!v.ok()) c.text = __ftl_cal_s(v.__m) + "/last";
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year_month& v) {
  __ftl_chrono_t c;
  c.y = v.__y.__y, c.m = v.__m.__m, c.dflt = "%Y/%b";
  if (!v.ok()) c.text = __ftl_cal_s(v.__y) + '/' + __ftl_cal_s(v.__m);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::weekday_indexed& v) {
  __ftl_chrono_t c;
  c.wd = v.__wd.__w, c.dflt = __ftl_chrono_wdi_spec(v.__i, false, false);
  if (!v.ok()) c.text = __ftl_cal_s(v);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::weekday_last& v) {
  __ftl_chrono_t c;
  c.wd = v.__wd.__w, c.dflt = "%a[last]";
  if (!v.ok()) c.text = __ftl_cal_s(v);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::month_weekday& v) {
  __ftl_chrono_t c;
  c.m = v.__m.__m, c.wd = v.__wdi.__wd.__w, c.dflt = __ftl_chrono_wdi_spec(v.__wdi.__i, true, false);
  if (!v.ok()) c.text = __ftl_cal_s(v.__m) + '/' + __ftl_cal_s(v.__wdi);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::month_weekday_last& v) {
  __ftl_chrono_t c;
  c.m = v.__m.__m, c.wd = v.__wdl.__wd.__w, c.dflt = "%b/%a[last]";
  if (!v.ok()) c.text = __ftl_cal_s(v.__m) + '/' + __ftl_cal_s(v.__wdl);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year_month_day_last& v) {
  __ftl_chrono_t c;
  c.date(chrono::year_month_day(chrono::sys_days(v))), c.dflt = "%Y/%b/last";
  if (!v.ok()) c.text = __ftl_cal_s(v.__y) + '/' + __ftl_cal_s(v.__mdl.__m) + "/last";
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year_month_weekday& v) {
  __ftl_chrono_t c;
  c.date(chrono::year_month_day(chrono::sys_days(v))), c.dflt = __ftl_chrono_wdi_spec(v.__wdi.__i, true, true);
  c.wd = v.__wdi.__wd.__w;
  if (!v.ok()) c.text = __ftl_cal_s(v.__y) + '/' + __ftl_cal_s(v.__m) + '/' + __ftl_cal_s(v.__wdi);
  return c;
}
inline __ftl_chrono_t __ftl_chrono_parts(const chrono::year_month_weekday_last& v) {
  __ftl_chrono_t c;
  c.date(chrono::year_month_day(chrono::sys_days(v))), c.dflt = "%Y/%b/%a[last]";
  if (!v.ok()) c.text = __ftl_cal_s(v.__y) + '/' + __ftl_cal_s(v.__m) + '/' + __ftl_cal_s(v.__wdl);
  return c;
}
inline void __ftl_chrono_format(const __ftl_chrono_t& c, const char* p, const char* e, string& out) {
  const char* const *days = __ftl_wday_name, *const *months = __ftl_mon_name;
  auto num = [&](long v, int w, char pad = '0') {
    char b[32];
    snprintf(b, 32, pad == '0' ? "%0*ld" : "%*ld", w, v);
    out += b;
  };
  auto name = [&](const char* const* t, long i, long n, bool abbr) {
    if (i < 0 || i >= n) throw format_error("format error: format argument does not contain the information required by the chrono-specs");
    else if (abbr) out.append(t[i], 3);
    else out += t[i];
  };
  auto sub = [&](const char* f) { __ftl_chrono_format(c, f, f + strlen(f), out); };
  for (; p != e; ++p) {
    if (*p != '%' || p + 1 == e) {
      out += *p;
      continue;
    }
    char k = *++p, mod = 0;
    if ((k == 'E' || k == 'O') && p + 1 != e) mod = k, k = *++p;
    switch (k) {
      case 'Y': if (c.y < 0) out += '-'; num(c.y < 0 ? -c.y : c.y, 4); break;
      case 'y': num((c.y < 0 ? -c.y : c.y) % 100, 2); break;
      case 'C': { long cy = c.y < 0 ? -((99 - c.y) / 100) : c.y / 100; num(cy, cy < 0 ? 3 : 2); break; }
      case 'm': num(c.m, 2); break;
      case 'd': num(c.d, 2); break;
      case 'e': num(c.d, 2, ' '); break;
      case 'b': case 'h': name(months, c.m - 1, 12, true); break;
      case 'B': name(months, c.m - 1, 12, false); break;
      case 'a': name(days, c.wd, 7, true); break;
      case 'A': name(days, c.wd, 7, false); break;
      case 'u': num(c.wd == 0 ? 7 : c.wd, 1); break;
      case 'w': num(c.wd, 1); break;
      case 'j': c.yday >= 0 ? num(c.yday, 3) : num(c.h / 24, 1); break;
      case 'U': num((c.yday + 6 - c.wd) / 7, 2); break;
      case 'W': num((c.yday + 6 - (c.wd + 6) % 7) / 7, 2); break;
      case 'V': case 'G': case 'g': {
        auto len = [](long y) { return 365 + (y % 4 == 0 && (y % 100 != 0 || y % 400 == 0)); };
        long y = c.y, t = c.yday - 1 + 3 - (c.wd + 6) % 7;
        if (t < 0) t += len(--y);
        else if (t >= len(y)) t -= len(y), ++y;
        if (k == 'V') num(t / 7 + 1, 2);
        else if (k == 'G') { if (y < 0) out += '-'; num(y < 0 ? -y : y, 4); }
        else num((y < 0 ? -y : y) % 100, 2);
        break;
      }
      case 'Q': out += c.cnt; break;
      case 'q': out += c.unit; break;
      case 'F': sub("%Y-%m-%d"); break;
      case 'D': case 'x': sub("%m/%d/%y"); break;
      case 'H': num(c.h, 2); break;
      case 'I': num(c.h % 12 == 0 ? 12 : c.h % 12, 2); break;
      case 'M': num(c.mi, 2); break;
      case 'S':
        num(c.sec, 2);
        if (c.subw) out += '.', num(c.sub, c.subw);
        break;
      case 'p': out += c.h % 24 < 12 ? "AM" : "PM"; break;
      case 'R': sub("%H:%M"); break;
      case 'T': sub("%H:%M:%S"); break;
      case 'X': sub("%H:%M:"), num(c.sec, 2); break;
      case 'r': sub("%I:%M:"), num(c.sec, 2), sub(" %p"); break;
      case 'c': sub("%a %b %e %H:%M:"), num(c.sec, 2), sub(" %Y"); break;
      case 'Z': out += c.zone; break;
      case 'z': out += mod ? "+00:00" : "+0000"; break;
      case 'n': out += '\n'; break;
      case 't': out += '\t'; break;
      default: out += k; break;
    }
  }
}
//@section chrono
struct locale;
template <class C> struct numpunct;
template <class F> const F& use_facet(const locale& l);
template <class S, class C = typename S::char_type> int __ftl_chrono_point(S& is) {
  if constexpr (requires { sizeof(numpunct<C>); }) {
    const auto l = is.getloc();
    if (l.__r) return use_facet<numpunct<C>>(l).decimal_point() & (sizeof(C) == 1 ? 255 : -1);
  }
  return '.';
}
template <class S>
bool __ftl_chrono_parse(S& is, const char* p, const char* e, __ftl_chrono_t& c, int frac, long& off, string* abbrev) {
  const char* const *days = __ftl_wday_name, *const *months = __ftl_mon_name;
  int w = 0, got = 0;
  auto num = [&](int maxd, long& out) {
    long v = 0;
    int n = 0;
    while (n < maxd && is.peek() >= '0' && is.peek() <= '9') v = v * 10 + (is.get() - '0'), ++n;
    out = v, got = n;
    return n > 0;
  };
  auto unsigned_num = [&](int d, long& out) {
    if (is.peek() == '-' || is.peek() == '+') is.get();
    return num(w ? w : d, out);
  };
  auto name = [&](const char* const* t, int cnt, long& out) {
    string w;
    auto find = [&](bool part) {
      for (out = 0; out < cnt; ++out)
        if (!strncasecmp(w.c_str(), t[out], w.size()) && (part || w.size() == 3 || !t[out][w.size()])) return true;
      return false;
    };
    for (; isalpha(is.peek()); is.get())
      if (w += (char)is.peek(); !find(true)) { w.pop_back(); break; }
    return find(false);
  };
  auto sub = [&](const char* f) { return __ftl_chrono_parse(is, f, f + strlen(f), c, frac, off, abbrev); };
  for (; p != e; ++p) {
    if (isspace((unsigned char)*p)) {
      while (isspace(is.peek())) is.get();
      continue;
    }
    if (*p != '%' || p + 1 == e) {
      if (is.peek() != (unsigned char)*p) return false;
      is.get();
      continue;
    }
    w = 0;
    while (p + 2 != e && p[1] >= '0' && p[1] <= '9') w = w * 10 + (*++p - '0');
    char k = *++p, mod = 0;
    if ((k == 'E' || k == 'O') && p + 1 != e) mod = k, k = *++p;
    auto W = [&](int d) { return w ? w : d; };
    long v = 0;
    bool ok = true;
    switch (k) {
      case 'Y': ok = c.yset = num(W(4), c.y); break;
      case 'y': ok = num(W(2), v), c.yy = v, c.y = v + (v < 69 ? 2000 : 1900), c.yset = true; break;
      case 'C': ok = c.centset = unsigned_num(2, c.cent); break;
      case 'm': ok = num(W(2), v) && v >= 1 && v <= 12, c.m = v; break;
      case 'd': case 'e': ok = num(W(2), v) && v >= 1 && v <= 31, c.d = v; break;
      case 'j': ok = num(W(3), v), c.yday = v; break;
      case 'u': ok = num(W(1), v) && v >= 1 && v <= 7, c.wd = v % 7; break;
      case 'w': ok = num(W(1), v) && v <= 6, c.wd = v; break;
      case 'G': ok = num(W(4), v), c.isoy = v; break;
      case 'g': ok = num(W(2), v), c.isoy = v + (v < 69 ? 2000 : 1900); break;
      case 'U': ok = num(W(2), v) && v <= 53, c.sunw = v; break;
      case 'W': ok = num(W(2), v) && v <= 53, c.monw = v; break;
      case 'V': ok = num(W(2), v) && v >= 1 && v <= 53, c.isow = v; break;
      case 'H': ok = num(W(2), v) && v <= 23, c.h = v; break;
      case 'I': ok = num(W(2), v) && v >= 1 && v <= 12, c.h = (c.h >= 12 ? 12 : 0) + v % 12; break;
      case 'M': ok = num(W(2), v) && v <= 59, c.mi = v; break;
      case 'S':
        ok = num(W(2), v) && v <= 60, c.sec = v;
        if (w && frac) frac = got < w ? w - got - 1 : 0;
        if (ok && frac && is.peek() == __ftl_chrono_point(is)) {
          is.get();
          long scale = 100000000;
          for (c.sub = 0; frac-- && is.peek() >= '0' && is.peek() <= '9'; scale /= 10) c.sub += (is.get() - '0') * scale;
        }
        break;
      case 'p': {
        string w;
        while (isalpha(is.peek())) w += (char)tolower(is.get());
        ok = w == "am" || w == "pm";
        if (c.h < 0) c.h = 0;
        c.h = c.h % 12 + (w == "pm" ? 12 : 0);
        break;
      }
      case 'b': case 'B': case 'h': ok = name(months, 12, v), c.m = v + 1; break;
      case 'a': case 'A': ok = name(days, 7, v), c.wd = v; break;
      case 'F': ok = c.yset = unsigned_num(4, c.y); ok = ok && sub("-%m-%d"); break;
      case 'c': ok = sub("%a %b %e %H:%M:%S %Y"); break;
      case 'D': case 'x': ok = sub("%m/%d/%y"); break;
      case 'T': case 'X': ok = sub("%H:%M:%S"); break;
      case 'r': ok = sub("%I:%M:%S %p"); break;
      case 'R': ok = sub("%H:%M"); break;
      case 'z': {
        bool neg = is.peek() == '-';
        long hh = 0, mm = 0;
        if (neg || is.peek() == '+') is.get();
        ok = num(2, hh);
        if (!mod) num(2, mm);
        else if (!is.eof() && is.peek() == ':') is.get(), ok = ok && num(2, mm);
        off = (neg ? -1 : 1) * (hh * 60 + mm);
        break;
      }
      case 'Z': {
        string w;
        for (int ch; (ch = is.peek()) != -1 && (isalnum(ch) || ch == '+' || ch == '-' || ch == '_' || ch == '/');)
          w += (char)is.get();
        ok = !w.empty();
        if (abbrev) *abbrev = w;
        break;
      }
      case 'n': ok = isspace(is.peek()) && (is.get(), true); break;
      case 't': if (isspace(is.peek())) is.get(); break;
      default: ok = is.peek() == (unsigned char)k && (is.get(), true); break;
    }
    if (!ok) return false;
  }
  return true;
}
namespace chrono {
inline long __ftl_iso_week1(long y) {
  long j4 = sys_days(year_month_day(year((int)y), month(1), day(4))).__d.count();
  return j4 - ((j4 + 3) % 7 + 7) % 7;
}
inline bool __ftl_parsed_days(const __ftl_chrono_t& c, long& out) {
  if (c.y != -32768 && c.m >= 0 && c.d >= 0) {
    year_month_day d(year((int)c.y), month((unsigned)c.m), day((unsigned)c.d));
    if (!d.ok()) return false;
    out = sys_days(d).__d.count();
  } else if (c.y != -32768 && c.yday >= 1 && c.yday <= 366) {
    year_month_day j(year((int)c.y), month(1), day(1));
    out = sys_days(j).__d.count() + c.yday - 1;
    if (c.yday > (j.year().is_leap() ? 366 : 365)) return false;
  } else if (c.yset && c.wd >= 0 && (c.sunw >= 0 || c.monw >= 0)) {
    const sys_days j = year_month_day(year((int)c.y), month(1), day(1));
    const long mon = c.sunw < 0, first = (7 + mon - (long)weekday(j).c_encoding()) % 7;
    const long n = first + ((mon ? c.monw : c.sunw) - 1) * 7 + (c.wd + 7 - mon) % 7;
    if (n < 0 || n > 364 + year((int)c.y).is_leap()) return false;
    out = j.__d.count() + n;
  } else if (c.isoy != -1 && c.isow >= 1 && c.wd >= 0) {
    out = __ftl_iso_week1(c.isoy) + (c.isow - 1) * 7 + (c.wd + 6) % 7;
    if (c.isow == 53 && __ftl_iso_week1(c.isoy + 1) <= out) return false;
  } else {
    return false;
  }
  return true;
}
inline long __ftl_parsed_secs(const __ftl_chrono_t& c) { return (c.h < 0 ? 0 : c.h) * 3600 + (c.mi < 0 ? 0 : c.mi) * 60 + (c.sec < 0 ? 0 : c.sec); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, year_month_day& x) {
  long z;
  if (!__ftl_parsed_days(c, z)) return false;
  x = year_month_day(sys_days(days(z)));
  return true;
}
template <class D> bool __ftl_parse_store(const __ftl_chrono_t& c, long off, time_point<system_clock, D>& x) {
  if (c.sec == 60) return false;
  long z;
  if (!__ftl_parsed_days(c, z)) return false;
  x = time_point<system_clock, D>(floor<D>(seconds(z * 86400 + __ftl_parsed_secs(c) - off * 60)) + floor<D>(nanoseconds(c.sub)));
  return true;
}
template <class D> bool __ftl_parse_store(const __ftl_chrono_t& c, long, time_point<local_t, D>& x) {
  sys_time<D> t;
  if (!__ftl_parse_store(c, 0, t)) return false;
  x = local_time<D>(t.__d);
  return true;
}
template <class R, class P> bool __ftl_parse_store(const __ftl_chrono_t& c, long, duration<R, P>& x) {
  if (c.h < 0 && c.mi < 0 && c.sec < 0 && c.yday < 0) return false;
  x = duration_cast<duration<R, P>>(seconds(__ftl_parsed_secs(c) + (c.yday < 0 ? 0 : c.yday * 86400))) + duration_cast<duration<R, P>>(nanoseconds(c.sub));
  return true;
}
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, year& x) { return c.y != -32768 && (x = year((int)c.y), true); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, month& x) { return c.m >= 0 && (x = month((unsigned)c.m), true); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, day& x) { return c.d >= 0 && (x = day((unsigned)c.d), true); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, weekday& x) { return c.wd >= 0 && (x = weekday((unsigned)c.wd), true); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, year_month& x) { return c.y != -32768 && c.m >= 0 && (x = year_month(year((int)c.y), month((unsigned)c.m)), true); }
inline bool __ftl_parse_store(const __ftl_chrono_t& c, long, month_day& x) {
  return c.m >= 0 && c.d >= 0 && month_day(month((unsigned)c.m), day((unsigned)c.d)).ok()
      && (x = month_day(month((unsigned)c.m), day((unsigned)c.d)), true);
}
template <class S, class T> bool __ftl_chrono_read(S& is, const char* f, T& x, string* abbrev, minutes* offset) {
  __ftl_chrono_t c;
  long off = 0;
  string ab;
  int frac = 0;
  if constexpr (requires { typename T::period; }) {
    frac = (int)hh_mm_ss<duration<typename T::rep, typename T::period>>::fractional_width;
    if (!frac && treat_as_floating_point_v<typename T::rep>) frac = -1;
  }
  if (!__ftl_chrono_parse(is, f, f + strlen(f), c, frac, off, &ab)) return false;
  if (c.centset && c.yy >= 0) c.y = c.cent * 100 + c.yy, c.yset = true;
  if (!__ftl_parse_store(c, off, x)) return false;
  if (abbrev) *abbrev = ab;
  if (offset) *offset = minutes(off);
  return true;
}
template <class T> requires requires(const __ftl_chrono_t& c, T& x) { __ftl_parse_store(c, 0L, x); }
istream& from_stream(istream& is, const char* f, T& x, string* abbrev = nullptr, minutes* offset = nullptr) {
  if (!__ftl_chrono_read(is, f, x, abbrev, offset)) is.setstate(ios_base::failbit);
  return is;
}
template <class T> struct __ftl_parse_manip {
  string __f;
  T* __x;
  string* __abbrev;
  minutes* __off;
  friend istream& operator>>(istream& is, const __ftl_parse_manip& m) {
    from_stream(is, m.__f.c_str(), *m.__x, m.__abbrev, m.__off);
    return is;
  }
};
template <class T> __ftl_parse_manip<T> parse(const string& f, T& x) { return __ftl_parse_manip<T>{f, &x, nullptr, nullptr}; }
template <class T> __ftl_parse_manip<T> parse(const string& f, T& x, string& abbrev) { return __ftl_parse_manip<T>{f, &x, &abbrev, nullptr}; }
template <class T> __ftl_parse_manip<T> parse(const string& f, T& x, minutes& off) { return __ftl_parse_manip<T>{f, &x, nullptr, &off}; }
template <class T> __ftl_parse_manip<T> parse(const string& f, T& x, string& abbrev, minutes& off) { return __ftl_parse_manip<T>{f, &x, &abbrev, &off}; }
#define __FTL_CH_DATE "aAbBCdDeFgGhjmuUVwWxyY"
#define __FTL_CH_TIME "HIMSpRTrX"
template <class R, class P> const char* __ftl_chrono_specs(const duration<R, P>*) { return __FTL_CH_TIME "Qqj"; }
template <class D> const char* __ftl_chrono_specs(const sys_time<D>*) { return __FTL_CH_DATE __FTL_CH_TIME "cZz"; }
template <class D> const char* __ftl_chrono_specs(const local_time<D>*) { return __FTL_CH_DATE __FTL_CH_TIME "c"; }
inline const char* __ftl_chrono_specs(const year_month_day*) { return __FTL_CH_DATE; }
inline const char* __ftl_chrono_specs(const weekday*) { return "aAuw"; }
inline const char* __ftl_chrono_specs(const month*) { return "bBhm"; }
inline const char* __ftl_chrono_specs(const day*) { return "de"; }
inline const char* __ftl_chrono_specs(const year*) { return "CyY"; }
inline const char* __ftl_chrono_specs(const month_day*) { return "bBdehm"; }
inline const char* __ftl_chrono_specs(const month_day_last*) { return "bBhm"; }
inline const char* __ftl_chrono_specs(const year_month*) { return "bBChmyY"; }
inline const char* __ftl_chrono_specs(const weekday_indexed*) { return "aAuw"; }
inline const char* __ftl_chrono_specs(const weekday_last*) { return "aAuw"; }
inline const char* __ftl_chrono_specs(const month_weekday*) { return "aAbBhmuw"; }
inline const char* __ftl_chrono_specs(const month_weekday_last*) { return "aAbBhmuw"; }
template <class D> const char* __ftl_chrono_specs(const hh_mm_ss<D>*) { return __FTL_CH_TIME "j"; }
#undef __FTL_CH_DATE
#undef __FTL_CH_TIME
}
