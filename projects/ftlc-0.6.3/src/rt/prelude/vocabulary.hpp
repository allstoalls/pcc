// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section bitset
[[gnu::cold, gnu::noinline]] inline void __ftl_bitset_range_fail(const char* what, long i, long n) {
  __ftl_oor_fail(what, ": __position", " (which is ", (unsigned long)i, ") >= _Nb (which is ", (unsigned long)n);
}
template <unsigned long N>
class bitset {
 public:
  unsigned long __w[N > 0 ? (N + 63) / 64 : 1];
  class reference {
   public:
    bitset* __s;
    unsigned long __i;
//@cuda
    constexpr reference& operator=(bool v) noexcept {
//@else
    constexpr reference& operator=(bool v) {
//@end-cuda
      __s->__set(__i, v);
      return *this;
    }
//@cuda
    constexpr reference& operator=(const reference& o) noexcept {
//@else
    constexpr reference& operator=(const reference& o) {
//@end-cuda
      __s->__set(__i, o.__s->__get(o.__i));
      return *this;
    }
//@cuda
    constexpr operator bool() const noexcept { return __s->__get(__i); }
    constexpr bool operator~() const noexcept { return !__s->__get(__i); }
    constexpr reference& flip() noexcept {
//@else
    constexpr operator bool() const { return __s->__get(__i); }
    constexpr bool operator~() const { return !__s->__get(__i); }
    constexpr reference& flip() {
//@end-cuda
      __s->__w[__i / 64] ^= 1UL << (__i % 64);
      return *this;
    }
  };
  static constexpr unsigned long __nw() { return N > 0 ? (N + 63) / 64 : 1; }
  constexpr void __trim() {
    if (N == 0) __w[0] = 0;
    else if (N % 64) __w[__nw() - 1] &= (1UL << (N % 64)) - 1;
  }
  constexpr bool __get(unsigned long i) const { return (__w[(unsigned long)i / 64] >> ((unsigned long)i % 64)) & 1; }
  constexpr void __set(unsigned long i, bool v) {
    if (v) __w[(unsigned long)i / 64] |= 1UL << ((unsigned long)i % 64);
    else __w[(unsigned long)i / 64] &= ~(1UL << ((unsigned long)i % 64));
  }
  constexpr void __check(long i, const char* what) const {
    if ((unsigned long)i >= (unsigned long)N) __ftl_bitset_range_fail(what, i, N);
  }
  template <class Tr, class C> constexpr void __from(const C* s, long n, C zero, C one) {
    reset();
    long m = n < N ? n : N;
    for (long i = 0; i < m; i++) {
      C c = s[i];
      if (Tr::eq(c, one)) __w[(m - 1 - i) / 64] |= 1UL << ((m - 1 - i) % 64);
      else if (!Tr::eq(c, zero)) throw invalid_argument("bitset::_M_copy_from_ptr");
    }
  }
  constexpr bitset() noexcept { reset(); }
  constexpr unsigned long _Find_first() const { return _Find_next((unsigned long)-1); }
  constexpr unsigned long _Find_next(unsigned long i) const {
    if (++i >= N) return N;
    unsigned long k = i / 64, w = __w[k] & (~0UL << (i % 64));
    while (!w && ++k < __nw()) w = __w[k];
    return w ? k * 64 + (unsigned long)__builtin_ctzl(w) : N;
  }
  constexpr bitset(unsigned long long v) noexcept {
    reset();
    __w[0] = v;
    __trim();
  }
  template <class C, class Tr, class A>
  explicit constexpr bitset(const basic_string<C, Tr, A>& s, unsigned long pos = 0, unsigned long n = (unsigned long)-1,
                            C zero = C('0'), C one = C('1')) {
    if (pos > s.size())
      throw out_of_range("bitset::bitset: __position (which is " + std::to_string(pos) +
                         ") > __s.size() (which is " + std::to_string(s.size()) + ")");
    unsigned long r = s.size() - pos;
    __from<Tr>(s.data() + pos, (long)(n < r ? n : r), zero, one);
  }
  template <class C>
  explicit constexpr bitset(const C* s, unsigned long n = (unsigned long)-1, C zero = C('0'), C one = C('1')) {
    unsigned long len = 0;
    if (n != (unsigned long)-1) len = n;
    else
      while (s[len] != C()) len++;
    __from<char_traits<C>>(s, (long)len, zero, one);
  }
  constexpr reference operator[](unsigned long i) {
    reference r;
    r.__s = this;
    r.__i = i;
    return r;
  }
  constexpr bool operator[](unsigned long i) const { return (__w[(unsigned long)i / 64] >> ((unsigned long)i % 64)) & 1; }
  constexpr bool test(long i) const {
    __check(i, "bitset::test");
    return __get((unsigned long)i);
  }
  constexpr bitset& set() {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] = ~0UL;
    __trim();
    return *this;
  }
  constexpr bitset& set(long i, bool v = true) {
    __check(i, "bitset::set");
    __set((unsigned long)i, v);
    return *this;
  }
  constexpr bitset& reset() {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] = 0;
    return *this;
  }
  constexpr bitset& reset(long i) {
    __check(i, "bitset::reset");
    __set((unsigned long)i, false);
    return *this;
  }
  constexpr bitset& flip() {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] = ~__w[i];
    __trim();
    return *this;
  }
  constexpr bitset& flip(long i) {
    __check(i, "bitset::flip");
    __w[(unsigned long)i / 64] ^= 1UL << ((unsigned long)i % 64);
    return *this;
  }
  constexpr unsigned long count() const {
    unsigned long c = 0;
    for (unsigned long i = 0; i < __nw(); i++) c += __builtin_popcountll(__w[i]);
    return c;
  }
  constexpr unsigned long size() const { return N; }
  constexpr bool any() const {
    if constexpr (__nw() <= 8) {
      unsigned long d = 0;
      for (unsigned long i = 0; i < __nw(); i++) d |= __w[i];
      return d != 0;
    }
    for (unsigned long i = 0; i < __nw(); i++)
      if (__w[i]) return true;
    return false;
  }
  constexpr bool none() const { return !any(); }
  constexpr bool all() const {
    for (unsigned long i = 0; i < N / 64; i++)
      if (__w[i] != ~0UL) return false;
    return N % 64 == 0 || __w[N / 64] == (1UL << (N % 64)) - 1;
  }
  constexpr unsigned long to_ulong() const {
    for (unsigned long i = 1; i < __nw(); i++)
      if (__w[i]) throw overflow_error("_Base_bitset::_M_do_to_ulong");
    return __w[0];
  }
  constexpr unsigned long long to_ullong() const { return to_ulong(); }
  template <class C = char, class Tr = char_traits<C>, class A = allocator<C>>
  constexpr basic_string<C, Tr, A> to_string(C zero = C('0'), C one = C('1')) const {
    basic_string<C, Tr, A> s(N, zero);
    for (unsigned long i = 0; i < __nw(); i++)
      for (unsigned long w = __w[i]; w; w &= w - 1) s[N - 1 - i * 64 - __builtin_ctzl(w)] = one;
    return s;
  }
  constexpr bitset& operator&=(const bitset& o) {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] &= o.__w[i];
    return *this;
  }
  constexpr bitset& operator|=(const bitset& o) {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] |= o.__w[i];
    return *this;
  }
  constexpr bitset& operator^=(const bitset& o) {
    for (unsigned long i = 0; i < __nw(); i++) __w[i] ^= o.__w[i];
    return *this;
  }
  static constexpr void __shl(unsigned long* d, const unsigned long* s, unsigned long k) {
    long n = __nw(), ws = (long)(k / 64);
    unsigned bs = (unsigned)(k % 64);
    if (bs == 0)
      for (long i = n - 1; i >= ws; i--) d[i] = s[i - ws];
    else {
      for (long i = n - 1; i > ws; i--) d[i] = (s[i - ws] << bs) | (s[i - ws - 1] >> (64 - bs));
      d[ws] = s[0] << bs;
    }
    for (long i = 0; i < ws; i++) d[i] = 0;
  }
  static constexpr void __shl_up(unsigned long* d, const unsigned long* s, unsigned long k) {
    long n = __nw(), ws = (long)(k / 64);
    unsigned bs = (unsigned)(k % 64);
    for (long i = 0; i < ws; i++) d[i] = 0;
    if (bs == 0)
      for (long i = ws; i < n; i++) d[i] = s[i - ws];
    else {
      d[ws] = s[0] << bs;
      for (long i = ws + 1; i < n; i++) d[i] = (s[i - ws] << bs) | (s[i - ws - 1] >> (64 - bs));
    }
  }
  static constexpr void __shr(unsigned long* d, const unsigned long* s, unsigned long k) {
    long n = __nw(), ws = (long)(k / 64);
    unsigned bs = (unsigned)(k % 64);
    if (bs == 0)
      for (long i = 0; i < n - ws; i++) d[i] = s[i + ws];
    else {
      for (long i = 0; i < n - ws - 1; i++) d[i] = (s[i + ws] >> bs) | (s[i + ws + 1] << (64 - bs));
      d[n - ws - 1] = s[n - 1] >> bs;
    }
    for (long i = n - ws; i < n; i++) d[i] = 0;
  }
  struct __uninit {};
  constexpr explicit bitset(__uninit) {}
  constexpr bitset& operator<<=(unsigned long k) {
    if (k >= N) return reset();
    __shl(__w, __w, k);
    __trim();
    return *this;
  }
  constexpr bitset& operator>>=(unsigned long k) {
    if (k >= N) return reset();
    __shr(__w, __w, k);
    return *this;
  }
  constexpr bitset operator~() const { bitset r(*this); r.flip(); return r; }
  constexpr bitset operator<<(unsigned long k) const {
    if (k >= N) return bitset();
    bitset r{__uninit{}};
    __shl_up(r.__w, __w, k);
    r.__trim();
    return r;
  }
  constexpr bitset operator>>(unsigned long k) const {
    if (k >= N) return bitset();
    bitset r{__uninit{}};
    __shr(r.__w, __w, k);
    return r;
  }
  constexpr bool operator==(const bitset& o) const {
    if constexpr (__nw() <= 8) {
      unsigned long d = 0;
      for (unsigned long i = 0; i < __nw(); i++) d |= __w[i] ^ o.__w[i];
      return d == 0;
    }
    for (unsigned long i = 0; i < __nw(); i++)
      if (__w[i] != o.__w[i]) return false;
    return true;
  }
};
template <unsigned long N> bitset<N> operator&(const bitset<N>& a, const bitset<N>& b) {
  bitset<N> r{typename bitset<N>::__uninit{}};
  for (unsigned long i = 0; i < bitset<N>::__nw(); i++) r.__w[i] = a.__w[i] & b.__w[i];
  return r;
}
template <unsigned long N> bitset<N> operator|(const bitset<N>& a, const bitset<N>& b) {
  bitset<N> r{typename bitset<N>::__uninit{}};
  for (unsigned long i = 0; i < bitset<N>::__nw(); i++) r.__w[i] = a.__w[i] | b.__w[i];
  return r;
}
template <unsigned long N> bitset<N> operator^(const bitset<N>& a, const bitset<N>& b) {
  bitset<N> r{typename bitset<N>::__uninit{}};
  for (unsigned long i = 0; i < bitset<N>::__nw(); i++) r.__w[i] = a.__w[i] ^ b.__w[i];
  return r;
}
template <class C, class Tr, unsigned long N>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const bitset<N>& b) {
  return os << b.to_string<C, Tr, allocator<C>>(os.widen('0'), os.widen('1'));
}
template <class C, class Tr, unsigned long N>
basic_istream<C, Tr>& operator>>(basic_istream<C, Tr>& is, bitset<N>& b) {
  string s;
  int state = 0;
  if (typename basic_istream<C, Tr>::sentry ready(is); ready) {
    const C zero = is.widen('0'), one = is.widen('1');
    auto* from = is.rdbuf();
    while (s.size() < N) {
      typename Tr::int_type c = from->sgetc();
      if (Tr::eq_int_type(c, Tr::eof())) {
        state |= 2;
        break;
      }
      bool on = Tr::eq(Tr::to_char_type(c), one);
      if (!on && !Tr::eq(Tr::to_char_type(c), zero)) break;
      s += on ? '1' : '0';
      from->sbumpc();
    }
    if (s.empty() && N) state |= 4;
    else b = bitset<N>(s);
  }
  if (state) is.setstate((ios_base::iostate)state);
  return is;
}
template <unsigned long N> unsigned long __ftl_hash(const bitset<N>& b) noexcept {
  unsigned long h = 0xcbf29ce484222325UL;
  for (int i = 0; i < b.__nw(); i++) h = (h ^ b.__w[i]) * 0x100000001b3UL;
  return h;
}
//@section variant generator ranges regex
[[ftl::hooks(lib_bad_variant = __ftl_bad_variant, lib_bad_visit = __ftl_bad_visit, lib_visitn = __ftl_visitn)]];
class bad_variant_access : public exception {
 public:
  const char* __m = "bad variant access";
  bad_variant_access() noexcept {}
  explicit bad_variant_access(const char* m) noexcept : __m(m) {}
  const char* what() const noexcept override { return __m; }
};
//@section variant chrono filesystem format generator iomanip print ranges regex stacktrace thread
struct monostate {
  bool operator==(const monostate&) const { return true; }
  bool operator<(const monostate&) const { return false; }
  constexpr strong_ordering operator<=>(const monostate&) const noexcept { return strong_ordering::equal; }
};
inline unsigned long __ftl_hash(monostate) { return (unsigned long)-7777; }
//@section variant generator ranges regex
template <unsigned long N, class V> struct variant_alternative;
template <class T> constexpr bool __ftl_is_in_place = false;
template <class T> constexpr bool __ftl_is_in_place<in_place_type_t<T>> = true;
template <unsigned long I> constexpr bool __ftl_is_in_place<in_place_index_t<I>> = true;
template <class T> constexpr int __ftl_fp_rank = sizeof(T) == 4 ? 1 : sizeof(T) == 8 ? 2 : 3;
template <class Ti, class T> constexpr bool __ftl_arith_narrows() {
  using F = remove_cvref_t<T>;
  using To = remove_cv_t<Ti>;
  if constexpr (is_floating_point_v<F>) return !is_floating_point_v<To> || __ftl_fp_rank<To> < __ftl_fp_rank<F>;
  else if constexpr (is_same_v<F, bool> || is_same_v<To, bool>) return is_floating_point_v<To>;
  else if constexpr (is_floating_point_v<To>) return true;
  else return is_signed_v<F> ? !is_signed_v<To> || sizeof(To) < sizeof(F)
                             : sizeof(To) < sizeof(F) + is_signed_v<To>;
}
template <class Ti, class T> constexpr bool __ftl_vnarrow_ok = !__ftl_arith_narrows<Ti, T>();
template <class Ti, class T, bool = is_arithmetic_v<Ti> && is_arithmetic_v<remove_cvref_t<T>>>
constexpr bool __ftl_vcand =
    !is_same_v<remove_cv_t<Ti>, bool> ? !is_arithmetic_v<Ti> || requires { new Ti[1]{declval<T>()}; }
    : (!is_pointer_v<decay_t<T>> && !is_member_pointer_v<decay_t<T>> && !is_null_pointer_v<decay_t<T>>
        && !is_enum_v<remove_cvref_t<T>> && is_convertible_v<T, bool>
        && !(is_class_v<remove_cvref_t<T>> && is_convertible_v<T, const volatile void*>
             && !requires { declval<T>().operator bool(); }));
template <class Ti, class T> constexpr bool __ftl_vcand<Ti, T, true> =
    is_same_v<remove_cv_t<Ti>, bool> ? is_same_v<remove_cvref_t<T>, bool> : __ftl_vnarrow_ok<Ti, T>;
template <unsigned long I, class Ti, class T, bool = __ftl_vcand<Ti, T>> struct __ftl_vsel1 {
  static integral_constant<unsigned long, I> __f(Ti);
};
template <unsigned long I, class Ti, class T> struct __ftl_vsel1<I, Ti, T, false> {
  static void __f();
};
template <class S, class T, class... Ts> struct __ftl_vsel_impl;
template <unsigned long... I, class T, class... Ts>
struct __ftl_vsel_impl<index_sequence<I...>, T, Ts...> : __ftl_vsel1<I, Ts, T>... {
  using __ftl_vsel1<I, Ts, T>::__f...;
};
template <class T, class... Ts> struct __ftl_vsel_r {
  using type = decltype(__ftl_vsel_impl<make_index_sequence<sizeof...(Ts)>, T, Ts...>::__f(declval<T>()));
};
template <class... Ts> struct variant;
[[ftl::hooks(lib_visit = visit)]];
template <class... T> void __ftl_as_variant(const variant<T...>&);
template <class V> concept __ftl_visitable = requires(V&& v) { __ftl_as_variant(v); };
//@cuda
template <class F, class... V>
requires((__ftl_visitable<V> && ...) && (sizeof...(V) != 0 || requires(F&& f) { static_cast<F&&>(f)(); }))
constexpr decltype(auto) visit(F&& f, V&&... v) {
//@else
template <class F, class... V> requires(__ftl_visitable<V> && ...) constexpr decltype(auto) visit(F&& f, V&&... v) {
//@end-cuda
  return visit([&f](auto&&... x) -> decltype(auto) { return invoke(static_cast<F&&>(f), static_cast<decltype(x)&&>(x)...); },
               static_cast<V&&>(v)...);
}
void __ftl_bad_visit_r();
template <class R, class F, class... V> requires(__ftl_visitable<V> && ...) constexpr R visit(F&& f, V&&... v) {
  if ((v.valueless_by_exception() || ...)) __ftl_bad_visit_r();
  return visit([&f](auto&&... x) -> R {
    if constexpr (is_void_v<R>) invoke(static_cast<F&&>(f), static_cast<decltype(x)&&>(x)...);
    else return invoke(static_cast<F&&>(f), static_cast<decltype(x)&&>(x)...);
  }, static_cast<V&&>(v)...);
}
template <class T, class V> constexpr bool __ftl_vsel_ok = false;
template <class T, class... Ts> constexpr bool __ftl_vsel_ok<T, variant<Ts...>> =
    requires { __ftl_vsel_impl<make_index_sequence<sizeof...(Ts)>, T, Ts...>::__f(declval<T>()); };
template <class T, class... Ts> constexpr unsigned long __ftl_vsel() {
  return __ftl_vsel_r<T, Ts...>::type::value;
}
template <class U, class... Ts> constexpr bool __ftl_vasg() {
  if constexpr (!__ftl_vsel_ok<U, variant<Ts...>>) return false;
  else {
    using A = typename __ftl_nth<__ftl_vsel<U, Ts...>(), Ts...>::type;
    return is_assignable_v<A&, U> && is_constructible_v<A, U>;
  }
}
template <class T, class... Ts> constexpr unsigned long __ftl_vidx() {
  unsigned long i = 0, r = -1;
  ((r = r == (unsigned long)-1 && is_same_v<T, Ts> ? i : r, ++i), ...);
  return r;
}
template <bool Assign, class T, class... Ts> constexpr bool __ftl_vsel_nx() {
  if constexpr (is_same_v<remove_cvref_t<T>, variant<Ts...>> || __ftl_is_in_place<remove_cvref_t<T>>) return false;
  else {
    using A = typename __ftl_nth<__ftl_vsel<T, Ts...>(), Ts...>::type;
    return is_nothrow_constructible_v<A, T> && (!Assign || is_nothrow_assignable_v<A&, T>);
  }
}
template <class... Ts> struct __ftl_vmk {
  template <unsigned long Ix, class... Args> static constexpr bool ok() {
    if constexpr (Ix < sizeof...(Ts)) return is_constructible_v<typename __ftl_nth<Ix, Ts...>::type, Args...>;
    else return false;
  }
};
template <class T, class... Ts> constexpr bool __ftl_vonce = ((is_same_v<T, Ts> ? 1 : 0) + ... + 0) == 1;
template <class T> constexpr bool __ftl_never_valueless = is_trivially_copyable_v<T> && is_move_constructible_v<T> && sizeof(T) <= 256;
template <> constexpr bool __ftl_never_valueless<string> = true;
template <class T> constexpr bool __ftl_never_valueless<vector<T>> = true;
template <unsigned long N, class V> using variant_alternative_t = typename variant_alternative<N, V>::type;
template <class... Ts> constexpr bool __ftl_all_tcc = (is_trivially_copy_constructible_v<Ts> && ...);
template <class... Ts> constexpr bool __ftl_all_tmc = (is_trivially_move_constructible_v<Ts> && ...);
template <class... Ts> constexpr bool __ftl_all_td = (is_trivially_destructible_v<Ts> && ...);
template <class... Ts> constexpr bool __ftl_all_tca =
    ((is_trivially_copy_constructible_v<Ts> && is_trivially_copy_assignable_v<Ts> && is_trivially_destructible_v<Ts>) && ...);
template <class... Ts> constexpr bool __ftl_all_tma =
    ((is_trivially_move_constructible_v<Ts> && is_trivially_move_assignable_v<Ts> && is_trivially_destructible_v<Ts>) && ...);
template <class T> constexpr bool __ftl_var_cm = !is_nothrow_copy_constructible_v<T> && is_nothrow_move_constructible_v<T>;
template <class... Ts> struct variant {
  static_assert(sizeof...(Ts) > 0, "variant must have at least one alternative");
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
  using __ftl_member_swap = void;
  union {
    Ts... __;
  };
  conditional_t<(sizeof...(Ts) < 127), signed char, short> __i;
  using __T0 = typename __ftl_nth<0, Ts..., void>::type;
  constexpr variant() noexcept(is_nothrow_default_constructible_v<__T0>) requires is_default_constructible_v<__T0> : __i(0) { new (&__ftl_alt<0>(*this)) __T0(); }
  template <class T>
    requires(!is_same_v<remove_cvref_t<T>, variant> && !__ftl_is_in_place<remove_cvref_t<T>> && __ftl_vsel_ok<T, variant>)
  constexpr variant(T&& v) noexcept(__ftl_vsel_nx<false, T, Ts...>()) : __i(-1) {
    __make_at<__ftl_vsel<T, Ts...>()>(static_cast<T&&>(v));
  }
  template <class T, class... Args> requires(__ftl_vonce<T, Ts...> && is_constructible_v<T, Args...>)
  constexpr explicit variant(in_place_type_t<T>, Args&&... a) : __i(-1) { __make<T>(static_cast<Args&&>(a)...); }
  template <unsigned long Ix, class... Args> requires (__ftl_vmk<Ts...>::template ok<Ix, Args...>())
  constexpr explicit variant(in_place_index_t<Ix>, Args&&... a) : __i(-1) { __make_at<Ix>(static_cast<Args&&>(a)...); }
  template <class T, class U, class... Args> requires(__ftl_vonce<T, Ts...> && is_constructible_v<T, initializer_list<U>&, Args...>)
  constexpr explicit variant(in_place_type_t<T>, initializer_list<U> il, Args&&... a)
    : __i(-1) { __make<T, initializer_list<U>&, Args...>(il, static_cast<Args&&>(a)...); }
  template <unsigned long Ix, class U, class... Args> requires (__ftl_vmk<Ts...>::template ok<Ix, initializer_list<U>&, Args...>())
  constexpr explicit variant(in_place_index_t<Ix>, initializer_list<U> il, Args&&... a)
    : __i(-1) { __make_at<Ix, initializer_list<U>&, Args...>(il, static_cast<Args&&>(a)...); }
  constexpr variant(const variant&) requires __ftl_all_tcc<Ts...> = default;
  constexpr variant(const variant& o) requires(!__ftl_all_tcc<Ts...> && (is_copy_constructible_v<Ts> && ...)) { __copy(o, __ix{}); }
  constexpr variant(variant&&) requires __ftl_all_tmc<Ts...> = default;
  constexpr variant(variant&& o) noexcept((is_nothrow_move_constructible_v<Ts> && ...))
    requires(!__ftl_all_tmc<Ts...> && (is_move_constructible_v<Ts> && ...)) {
    __move(o, __ix{});
  }
  constexpr ~variant() requires __ftl_all_td<Ts...> = default;
  constexpr ~variant() requires(!__ftl_all_td<Ts...>) { __destroy(__ix{}); }
  template <class T, class... Args> constexpr void __make(Args&&... a) {
    __make_at<__ftl_vidx<T, Ts...>()>(static_cast<Args&&>(a)...);
  }
  template <unsigned long Ix, class... Args> constexpr void __make_at(Args&&... a) {
    using T = typename __ftl_nth<Ix, Ts...>::type;
    new (&__ftl_alt<Ix>(*this)) T(static_cast<Args&&>(a)...);
    __i = Ix;
  }
  using __ix = make_index_sequence<sizeof...(Ts)>;
  template <class T> static constexpr void __kill(T& x) { x.~T(); }
  template <unsigned long... I> constexpr void __destroy(index_sequence<I...>) {
    ((__i == I && (__kill(__ftl_alt<I>(*this)), true)) || ...);
    __i = -1;
  }
  template <unsigned long... I> constexpr void __copy(const variant& o, index_sequence<I...>) {
    __i = -1;
    ((o.__i == I && (__make_at<I>(__ftl_alt<I>(o)), true)) || ...);
  }
  template <unsigned long... I> constexpr void __move(variant& o, index_sequence<I...>) {
    __i = -1;
    ((o.__i == I && (__make_at<I>(static_cast<typename __ftl_nth<I, Ts...>::type&&>(__ftl_alt<I>(o))), true)) || ...);
  }
  template <unsigned long... I> constexpr void __copy_assign(const variant& o, index_sequence<I...>) {
    ((__i == I && (void(__ftl_alt<I>(*this) = __ftl_alt<I>(o)), true)) || ...);
  }
  template <unsigned long... I> constexpr void __move_assign(variant& o, index_sequence<I...>) {
    ((__i == I && (void(__ftl_alt<I>(*this) = static_cast<typename __ftl_nth<I, Ts...>::type&&>(__ftl_alt<I>(o))), true)) || ...);
  }
  constexpr variant& operator=(const variant&) requires __ftl_all_tca<Ts...> = default;
  constexpr variant& operator=(const variant& o) requires(!__ftl_all_tca<Ts...> && ((is_copy_constructible_v<Ts> && is_copy_assignable_v<Ts>) && ...)) {
    if (__i == o.__i) {
      __copy_assign(o, __ix{});
      return *this;
    }
    constexpr bool via_move[] = {__ftl_var_cm<Ts>...};
    if (o.__i >= 0 && via_move[o.__i]) {
      variant t(o);
      return *this = static_cast<variant&&>(t);
    }
    __destroy(__ix{});
    __copy(o, __ix{});
    return *this;
  }
  constexpr variant& operator=(variant&&) requires __ftl_all_tma<Ts...> = default;
  constexpr variant& operator=(variant&& o) noexcept(((is_nothrow_move_constructible_v<Ts> && is_nothrow_move_assignable_v<Ts>) && ...))
    requires(!__ftl_all_tma<Ts...> && ((is_move_constructible_v<Ts> && is_move_assignable_v<Ts>) && ...)) {
    if (__i == o.__i) {
      __move_assign(o, __ix{});
      return *this;
    }
    __destroy(__ix{});
    __move(o, __ix{});
    return *this;
  }
  template <class U>
    requires(!is_same_v<remove_cvref_t<U>, variant> && __ftl_vasg<U, Ts...>())
  constexpr variant& operator=(U&& v) noexcept(__ftl_vsel_nx<true, U, Ts...>()) {
    return __assign<__ftl_vsel<U, Ts...>()>(static_cast<U&&>(v));
  }
  template <unsigned long K, class T> constexpr variant& __assign(T&& v) {
    using A = typename __ftl_nth<K, Ts...>::type;
    if constexpr (__ftl_all_td<Ts...> && is_trivially_copyable_v<A> && is_same_v<remove_cvref_t<T>, A>) {
      A t(static_cast<T&&>(v));
      __make_at<K>(static_cast<A&&>(t));
    } else if (__i == K) __ftl_alt<K>(*this) = static_cast<T&&>(v);
    else if constexpr (is_nothrow_constructible_v<A, T&&> || !is_nothrow_move_constructible_v<A>) {
      __destroy(__ix{});
      __make_at<K>(static_cast<T&&>(v));
    } else {
      A t(static_cast<T&&>(v));
      __destroy(__ix{});
      __make_at<K>(static_cast<A&&>(t));
    }
    return *this;
  }
  constexpr unsigned long index() const { return (long)__i; }
  constexpr bool valueless_by_exception() const { return __i < 0; }
  template <class T, class... Args> requires(__ftl_vonce<T, Ts...> && is_constructible_v<T, Args...>)
  constexpr T& emplace(Args&&... a) {
    return emplace<__ftl_vidx<T, Ts...>()>(static_cast<Args&&>(a)...);
  }
  template <class T, class U, class... Args> requires(__ftl_vonce<T, Ts...> && is_constructible_v<T, initializer_list<U>&, Args...>)
  constexpr T& emplace(initializer_list<U> il, Args&&... a) {
    return emplace<__ftl_vidx<T, Ts...>(), initializer_list<U>&, Args...>(il, static_cast<Args&&>(a)...);
  }
  template <unsigned long Ix, class U, class... Args> requires (__ftl_vmk<Ts...>::template ok<Ix, initializer_list<U>&, Args...>())
  constexpr variant_alternative_t<Ix, variant>& emplace(initializer_list<U> il, Args&&... a) {
    return emplace<Ix, initializer_list<U>&, Args...>(il, static_cast<Args&&>(a)...);
  }
  template <unsigned long Ix, class... Args> requires (__ftl_vmk<Ts...>::template ok<Ix, Args...>())
  constexpr variant_alternative_t<Ix, variant>& emplace(Args&&... a) {
    using T = typename __ftl_nth<Ix, Ts...>::type;
    if constexpr (__ftl_never_valueless<T>) {
      T t(static_cast<Args&&>(a)...);
      __destroy(__ix{});
      __make_at<Ix>(static_cast<T&&>(t));
    } else {
      __destroy(__ix{});
      __make_at<Ix>(static_cast<Args&&>(a)...);
    }
    return __ftl_alt<Ix>(*this);
  }
  template <unsigned long... I> void __swap_same(variant& o, index_sequence<I...>) {
    ((__i == I && (__ftl_adl_swap(__ftl_alt<I>(*this), __ftl_alt<I>(o)), true)) || ...);
  }
  template <class F> constexpr auto visit(F&& f) & -> decltype(auto) { return ::visit(static_cast<F&&>(f), *this); }
  template <class F> constexpr auto visit(F&& f) const& -> decltype(auto) { return ::visit(static_cast<F&&>(f), *this); }
  template <class F> constexpr auto visit(F&& f) && -> decltype(auto) { return ::visit(static_cast<F&&>(f), static_cast<variant&&>(*this)); }
  void swap(variant& o) noexcept(((is_nothrow_move_constructible_v<Ts> && is_nothrow_swappable_v<Ts>) && ...)) {
    if (o.__i < 0) {
      if (__i >= 0) o.swap(*this);
      return;
    }
    if (__i == o.__i) return __swap_same(o, __ix{});
    variant t(static_cast<variant&&>(o));
    if (__i >= 0) o.__destroy(__ix{}), o.__move(*this, __ix{});
#ifndef __FTL_STRICT_STD
    else o.__destroy(__ix{});
#endif
    __destroy(__ix{}), __move(t, __ix{});
  }
  template <unsigned long I, int Op> bool __rel(const variant& o) const {
    if constexpr (I == sizeof...(Ts)) return Op >= 2 && Op <= 4;
    else if (__i == I) {
      if constexpr (Op == 0) return __ftl_alt<I>(*this) < __ftl_alt<I>(o);
      else if constexpr (Op == 1) return __ftl_alt<I>(*this) > __ftl_alt<I>(o);
      else if constexpr (Op == 2) return __ftl_alt<I>(*this) <= __ftl_alt<I>(o);
      else if constexpr (Op == 3) return __ftl_alt<I>(*this) >= __ftl_alt<I>(o);
      else if constexpr (Op == 4) return __ftl_alt<I>(*this) == __ftl_alt<I>(o);
      else return __ftl_alt<I>(*this) != __ftl_alt<I>(o);
    } else return __rel<I + 1, Op>(o);
  }
  template <unsigned long I, class R> R __cmp(const variant& o) const {
    if constexpr (I == sizeof...(Ts)) return R(strong_ordering::equal);
    else if (__i == I) return __ftl_alt<I>(*this) <=> __ftl_alt<I>(o);
    else return __cmp<I + 1, R>(o);
  }
};
template <class... Ts> requires(__ftl_eq_ok<Ts, Ts> && ...) constexpr bool operator==(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i == b.__i && a.template __rel<0, 4>(b);
}
template <class... Ts> constexpr bool operator!=(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i != b.__i || a.template __rel<0, 5>(b);
}
template <class... Ts> constexpr bool operator<(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i != b.__i ? a.__i < b.__i : a.template __rel<0, 0>(b);
}
template <class... Ts> constexpr bool operator>(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i != b.__i ? a.__i > b.__i : a.template __rel<0, 1>(b);
}
template <class... Ts> constexpr bool operator<=(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i != b.__i ? a.__i < b.__i : a.template __rel<0, 2>(b);
}
template <class... Ts> constexpr bool operator>=(const variant<Ts...>& a, const variant<Ts...>& b) {
  return a.__i != b.__i ? a.__i > b.__i : a.template __rel<0, 3>(b);
}
template <class... Ts> requires(three_way_comparable<Ts> && ...)
constexpr common_comparison_category_t<compare_three_way_result_t<Ts>...> operator<=>(const variant<Ts...>& a, const variant<Ts...>& b) {
  using R = common_comparison_category_t<compare_three_way_result_t<Ts>...>;
  return a.__i != b.__i ? R(a.__i <=> b.__i) : a.template __cmp<0, R>(b);
}
template <class V> struct variant_size;
template <class... Ts> struct variant_size<variant<Ts...>> : integral_constant<unsigned long, sizeof...(Ts)> {};
template <class V> requires(is_const_v<V> || is_volatile_v<V>) struct variant_size<V> : variant_size<remove_cv_t<V>> {};
template <class V> constexpr unsigned long variant_size_v = variant_size<V>::value;
template <unsigned long Ix, class... Ts> struct variant_alternative<Ix, variant<Ts...>> { using type = typename __ftl_nth<Ix, Ts...>::type; };
template <unsigned long Ix, class V> struct variant_alternative<Ix, const V> { using type = const typename variant_alternative<Ix, V>::type; };
template <unsigned long Ix, class V> struct variant_alternative<Ix, volatile V> { using type = volatile typename variant_alternative<Ix, V>::type; };
template <unsigned long Ix, class V> struct variant_alternative<Ix, const volatile V> {
  using type = const volatile typename variant_alternative<Ix, V>::type;
};
template <unsigned long I, class... Ts> constexpr variant_alternative_t<I, variant<Ts...>>& get(variant<Ts...>& v) { return std::get<I>(v); }
template <unsigned long I, class... Ts> constexpr const variant_alternative_t<I, variant<Ts...>>& get(const variant<Ts...>& v) { return std::get<I>(v); }
template <unsigned long I, class... Ts>
constexpr variant_alternative_t<I, variant<Ts...>>&& get(variant<Ts...>&& v) { return std::get<I>(static_cast<variant<Ts...>&&>(v)); }
template <unsigned long I, class... Ts>
constexpr const variant_alternative_t<I, variant<Ts...>>&& get(const variant<Ts...>&& v) { return std::get<I>(static_cast<const variant<Ts...>&&>(v)); }
template <class T, class... Ts> constexpr T& get(variant<Ts...>& v) { return std::get<T>(v); }
template <class T, class... Ts> constexpr const T& get(const variant<Ts...>& v) { return std::get<T>(v); }
template <class T, class... Ts> constexpr T&& get(variant<Ts...>&& v) { return std::get<T>(static_cast<variant<Ts...>&&>(v)); }
template <class T, class... Ts> constexpr const T&& get(const variant<Ts...>&& v) { return std::get<T>(static_cast<const variant<Ts...>&&>(v)); }
[[ftl::hooks(lib_holds_alternative = holds_alternative, lib_get_if = get_if)]];
template <class T, class... Ts> constexpr bool holds_alternative(const variant<Ts...>& v) noexcept { return holds_alternative<T>(v); }
template <unsigned long I, class... Ts> constexpr variant_alternative_t<I, variant<Ts...>>* get_if(variant<Ts...>* p) noexcept {
  return get_if<I>(p);
}
template <unsigned long I, class... Ts>
constexpr const variant_alternative_t<I, variant<Ts...>>* get_if(const variant<Ts...>* p) noexcept {
  return get_if<I>(p);
}
template <class T, class... Ts> constexpr T* get_if(variant<Ts...>* p) noexcept { return get_if<T>(p); }
template <class T, class... Ts> constexpr const T* get_if(const variant<Ts...>* p) noexcept { return get_if<T>(p); }
inline constexpr unsigned long variant_npos = -1;
template <class... Ts> requires(is_invocable_v<hash<remove_const_t<Ts>>, const Ts&> && ...)
unsigned long __ftl_hash(const variant<Ts...>& v) noexcept((noexcept(hash<remove_const_t<Ts>>()(declval<const Ts&>())) && ...)) {
  if (v.valueless_by_exception()) return variant_npos;
  return visit([](const auto& x) { return (unsigned long)hash<remove_cvref_t<decltype(x)>>{}(x); }, v) + v.index();
}
void __ftl_bad_variant() { throw bad_variant_access("std::get: wrong index for variant"); }
void __ftl_bad_visit() { throw bad_variant_access("std::visit: variant is valueless"); }
void __ftl_bad_visit_r() { throw bad_variant_access("std::visit<R>: variant is valueless"); }
template <class _Fp> decltype(auto) __ftl_visitn(_Fp&& f) { return static_cast<_Fp&&>(f)(); }
template <class _Fp, class _Vp, class... _Vs> decltype(auto) __ftl_visitn(_Fp&& f, _Vp&& v, _Vs&&... vs) {
  return visit([&]<class _Xp>(_Xp&& a) -> decltype(auto) {
    using _Ap = conditional_t<is_lvalue_reference_v<_Vp>, remove_reference_t<_Xp>&, remove_reference_t<_Xp>&&>;
    return __ftl_visitn([&]<class... _Rp>(_Rp&&... r) -> decltype(auto) {
      return static_cast<_Fp&&>(f)(static_cast<_Ap>(a), static_cast<_Rp&&>(r)...);
    }, static_cast<_Vs&&>(vs)...);
  }, static_cast<_Vp&&>(v));
}
//@section typeinfo typeindex any functional cxxabi.h
class type_info {
 public:
  const char* __n;
  const char* name() const { return __n; }
  bool operator==(const type_info& o) const { return this == &o; }
  bool operator!=(const type_info& o) const { return this != &o; }
  bool before(const type_info& o) const {
    int c = strcmp(__n, o.__n);
    return c < 0 || (c == 0 && this < &o);
  }
  unsigned long hash_code() const { return (unsigned long)(void*)this; }
};
class type_index {
 public:
  const type_info* __t;
  type_index(const type_info& t) noexcept : __t(&t) {}
  const char* name() const { return __t->name(); }
  unsigned long hash_code() const noexcept { return __t->hash_code(); }
  bool operator==(const type_index& o) const { return __t == o.__t; }
  bool operator!=(const type_index& o) const { return __t != o.__t; }
  bool operator<(const type_index& o) const { return __t->before(*o.__t); }
  bool operator>(const type_index& o) const { return o.__t->before(*__t); }
  bool operator<=(const type_index& o) const { return !o.__t->before(*__t); }
  bool operator>=(const type_index& o) const { return !__t->before(*o.__t); }
  strong_ordering operator<=>(const type_index& o) const {
    return __t == o.__t ? strong_ordering::equal : __t->before(*o.__t) ? strong_ordering::less : strong_ordering::greater;
  }
};
inline unsigned long __ftl_hash(const type_index& t) noexcept { return t.hash_code(); }
//@section any
template <class T> constexpr bool __ftl_any_in_place = false;
template <class T> constexpr bool __ftl_any_in_place<in_place_type_t<T>> = true;
class bad_any_cast : public bad_cast {
 public:
  const char* what() const noexcept override { return "bad any_cast"; }
};
template <class T> void __ftl_any_del(void* p) { delete (T*)p; }
template <class T> void* __ftl_any_copy(const void* p) { return new T(*(const T*)p); }
class any {
  using __ftl_relocatable = void;
 public:
  void* __p = nullptr;
  void (*__del)(void*) = nullptr;
  void* (*__copy)(const void*) = nullptr;
  const type_info* __t = nullptr;
  any() noexcept {}
  void* __get() const {
    void* p;
    __builtin_memcpy(&p, &__p, sizeof p);
    return p;
  }
  void __put(void* p) { __builtin_memcpy(&__p, &p, sizeof p); }
  any(const any& o) : __del(o.__del), __copy(o.__copy), __t(o.__t) { __put(o.__copy ? o.__copy(o.__get()) : o.__get()); }
  any(any&& o) noexcept : __del(o.__del), __copy(o.__copy), __t(o.__t) {
    __put(o.__get());
    o.__put(nullptr); o.__del = nullptr; o.__copy = nullptr; o.__t = nullptr;
  }
  template <class V> requires(!is_same_v<remove_cvref_t<V>, any> && !__ftl_any_in_place<decay_t<V>> && is_copy_constructible_v<decay_t<V>>)
  any(V&& v) { emplace<decay_t<V>>(static_cast<V&&>(v)); }
  template <class T, class... A> requires(is_copy_constructible_v<decay_t<T>> && is_constructible_v<decay_t<T>, A...>)
  explicit any(in_place_type_t<T>, A&&... a) { emplace<T>(static_cast<A&&>(a)...); }
  template <class T, class U, class... A>
    requires(is_copy_constructible_v<decay_t<T>> && is_constructible_v<decay_t<T>, initializer_list<U>&, A...>)
  explicit any(in_place_type_t<T>, initializer_list<U> il, A&&... a) {
    emplace<T>(il, static_cast<A&&>(a)...);
  }
  ~any() { reset(); }
  any& operator=(const any& o) {
    if (this != &o) { any t(o); swap(t); }
    return *this;
  }
  any& operator=(any&& o) noexcept {
    if (this != &o) { reset(); swap(o); }
    return *this;
  }
  template <class V> requires(!is_same_v<remove_cvref_t<V>, any> && is_copy_constructible_v<decay_t<V>>) any& operator=(V&& v) {
    any t(static_cast<V&&>(v));
    reset();
    swap(t);
    return *this;
  }
  template <class T> static constexpr bool __small = sizeof(T) <= sizeof(void*) && alignof(T) <= alignof(void*) && is_trivially_copyable_v<T>;
  template <class T, class U, class... A> requires(is_copy_constructible_v<decay_t<T>> && is_constructible_v<decay_t<T>, initializer_list<U>&, A...>)
  decay_t<T>& emplace(initializer_list<U> il, A&&... a) {
    return emplace<T, initializer_list<U>&, A...>(il, static_cast<A&&>(a)...);
  }
  template <class T0, class... A> requires(is_copy_constructible_v<decay_t<T0>> && is_constructible_v<decay_t<T0>, A...>)
  decay_t<T0>& emplace(A&&... a) {
    using T = decay_t<T0>;
    reset();
    T* p;
    if constexpr (__small<T>) {
      p = new (&__p) T(static_cast<A&&>(a)...);
    } else {
      p = new T(static_cast<A&&>(a)...);
      __put(p);
      __copy = &__ftl_any_copy<T>;
    }
    __del = &__ftl_any_del<T>;
    __t = &typeid(T);
    return *p;
  }
  void reset() {
    if (__copy) __del(__get());
    __put(nullptr);
    __del = nullptr;
    __copy = nullptr;
    __t = nullptr;
  }
  const type_info& type() const noexcept { return __del ? *__t : typeid(void); }
  void swap(any& o) {
    const type_info* t = __t; __t = o.__t; o.__t = t;
    void* p = __get(); __put(o.__get()); o.__put(p);
    void (*d)(void*) = __del; __del = o.__del; o.__del = d;
    void* (*c)(const void*) = __copy; __copy = o.__copy; o.__copy = c;
  }
  bool has_value() const { return __del != nullptr; }
};
inline void swap(any& a, any& b) { a.swap(b); }
template <class T, class... A> any make_any(A&&... a) { return any(in_place_type<T>, static_cast<A&&>(a)...); }
template <class T, class U, class... A> any make_any(initializer_list<U> il, A&&... a) {
  return any(in_place_type<T>, il, static_cast<A&&>(a)...);
}
template <class T> const T* any_cast(const any* a) noexcept {
  using U = remove_cvref_t<T>;
  if (!a || a->__del != &__ftl_any_del<U>) return nullptr;
  return a->__copy ? (const U*)a->__get() : (const U*)(const void*)&a->__p;
}
template <class T> T* any_cast(any* a) noexcept {
  using U = remove_cvref_t<T>;
  if (!a || a->__del != &__ftl_any_del<U>) return nullptr;
  return a->__copy ? (U*)a->__get() : (U*)(void*)&a->__p;
}
template <class T> T any_cast(const any& a) noexcept(false) {
  auto p = any_cast<remove_cvref_t<T>>(&a);
  if (!p) throw bad_any_cast();
  return *p;
}
template <class T> T any_cast(any& a) noexcept(false) {
  auto p = any_cast<remove_cvref_t<T>>(&a);
  if (!p) throw bad_any_cast();
  return *p;
}
template <class T> T any_cast(any&& a) noexcept(false) {
  auto p = any_cast<remove_cvref_t<T>>(&a);
  if (!p) throw bad_any_cast();
  return static_cast<T>(static_cast<remove_cvref_t<T>&&>(*p));
}
//@section expected
template <class E> class bad_expected_access;
template <> class bad_expected_access<void> : public exception {
 public:
  const char* what() const noexcept override { return "bad access to std::expected without expected value"; }
};
template <class E> class bad_expected_access : public bad_expected_access<void> {
 public:
  E __e;
  explicit bad_expected_access(E e) : __e(static_cast<E&&>(e)) {}
  const E& error() const& noexcept { return __e; }
  E& error() & noexcept { return __e; }
  E&& error() && noexcept { return static_cast<E&&>(__e); }
  const E&& error() const&& noexcept { return static_cast<const E&&>(__e); }
};
template <class E> constexpr bool __ftl_exp_err = is_object_v<E> && !is_array_v<E> && is_same_v<E, remove_cv_t<E>>;
template <class E> class unexpected {
  static_assert(__ftl_exp_err<E>, "the type of unexpected must be an object type without const or volatile");
 public:
  E __e;
  unexpected(const unexpected&) requires is_copy_constructible_v<E> = default;
  unexpected(unexpected&&) requires is_move_constructible_v<E> = default;
  template <class Err = E>
    requires(!is_same_v<remove_cvref_t<Err>, unexpected> && !is_same_v<remove_cvref_t<Err>, in_place_t>
             && is_constructible_v<E, Err>)
  explicit unexpected(Err&& e) : __e(static_cast<Err&&>(e)) {}
  template <class... A> requires is_constructible_v<E, A...>
  explicit unexpected(in_place_t, A&&... a) : __e(static_cast<A&&>(a)...) {}
  template <class U, class... A> requires is_constructible_v<E, initializer_list<U>&, A...>
  explicit unexpected(in_place_t, initializer_list<U> il, A&&... a) : __e(il, static_cast<A&&>(a)...) {}
  unexpected& operator=(const unexpected&) requires is_copy_assignable_v<E> = default;
  unexpected& operator=(unexpected&&) requires is_move_assignable_v<E> = default;
  const E& error() const& noexcept { return __e; }
  E& error() & noexcept { return __e; }
  E&& error() && noexcept { return static_cast<E&&>(__e); }
  const E&& error() const&& noexcept { return static_cast<const E&&>(__e); }
  void swap(unexpected& o) noexcept(is_nothrow_swappable_v<E>) requires is_swappable_v<E> { __ftl_adl_swap(__e, o.__e); }
  friend void swap(unexpected& x, unexpected& y) noexcept(noexcept(x.swap(y))) requires is_swappable_v<E> { x.swap(y); }
  template <class E2> friend bool operator==(const unexpected& x, const unexpected<E2>& y) { return x.__e == y.error(); }
};
template <class E> unexpected(E) -> unexpected<E>;
template <class T> constexpr bool __ftl_is_unexpected = false;
template <class T, class E> class expected;
template <class T> constexpr bool __ftl_is_expected = false;
template <class T, class E> constexpr bool __ftl_is_expected<expected<T, E>> = true;
template <class E> constexpr bool __ftl_is_unexpected<unexpected<E>> = true;
struct unexpect_t { explicit unexpect_t() = default; };
inline constexpr unexpect_t unexpect{};
struct __ftl_exp_val_fn {};
struct __ftl_exp_err_fn {};
template <class T, class E> concept __ftl_exp_tcc = is_trivially_copy_constructible_v<T> && is_trivially_copy_constructible_v<E>;
template <class T, class E> concept __ftl_exp_tmc = is_trivially_move_constructible_v<T> && is_trivially_move_constructible_v<E>;
template <class T, class E> concept __ftl_exp_triv = is_trivially_copyable_v<T> && is_trivially_copyable_v<E>
    && is_copy_assignable_v<T> && is_copy_assignable_v<E> && is_copy_constructible_v<T> && is_copy_constructible_v<E>
    && is_trivially_destructible_v<T> && is_trivially_destructible_v<E>;
template <class N, class O, class... A> void __ftl_reinit(N* nw, O* old, A&&... a) {
  if constexpr (is_nothrow_constructible_v<N, A...>) {
    old->~O();
    new (nw) N(static_cast<A&&>(a)...);
  } else if constexpr (is_nothrow_move_constructible_v<N>) {
    N t(static_cast<A&&>(a)...);
    old->~O();
    new (nw) N(static_cast<N&&>(t));
  } else {
    O t(static_cast<O&&>(*old));
    old->~O();
    try {
      new (nw) N(static_cast<A&&>(a)...);
    } catch (...) {
      new (old) O(static_cast<O&&>(t));
      throw;
    }
  }
}
template <class T> void __ftl_exp_swap(T& a, T& b) {
  if constexpr (requires { __ftl_own_swap(a, b); }) __ftl_own_swap(a, b);
  else swap(a, b);
}
template <class T, class W> constexpr bool __ftl_exp_from_any = is_constructible_v<T, W&> || is_constructible_v<T, W&&>
    || is_constructible_v<T, const W&> || is_constructible_v<T, const W&&> || is_convertible_v<W&, T>
    || is_convertible_v<W&&, T> || is_convertible_v<const W&, T> || is_convertible_v<const W&&, T>;
template <class T, class E, class W>
constexpr bool __ftl_exp_not_from = (is_same_v<remove_cv_t<T>, bool> || !__ftl_exp_from_any<T, W>)
    && !is_constructible_v<unexpected<E>, W&> && !is_constructible_v<unexpected<E>, W>
    && !is_constructible_v<unexpected<E>, const W&> && !is_constructible_v<unexpected<E>, const W>;
template <class T, class E> class expected {
  static_assert(__ftl_exp_err<E>, "the error type of expected must be an object type without const or volatile");
  static_assert(!is_reference_v<T> && !is_same_v<remove_cv_t<T>, in_place_t> && !is_same_v<remove_cv_t<T>, unexpect_t>
                && !__ftl_is_unexpected<remove_cv_t<T>>, "invalid value type of expected");
 public:
  using value_type = T;
  using error_type = E;
  using unexpected_type = unexpected<E>;
  template <class U> using rebind = expected<U, E>;
  using __ftl_member_swap = void;
  bool __has;
  union {
    char __none;
    T __v;
    E __e;
  };
  expected() noexcept(is_nothrow_default_constructible_v<T>) requires is_default_constructible_v<T> : __has(true) {
    new (&__v) T();
  }
  explicit(!is_convertible_v<const T&, T>) expected(const T& v) requires is_copy_constructible_v<T> : __has(true) { new (&__v) T(v); }
  explicit(!is_convertible_v<T, T>) expected(T&& v) requires is_move_constructible_v<T> : __has(true) { new (&__v) T(static_cast<T&&>(v)); }
  template <class U>
    requires(!is_same_v<remove_cvref_t<U>, T> && !is_same_v<remove_cvref_t<U>, expected>
             && !is_same_v<remove_cvref_t<U>, in_place_t> && !is_same_v<remove_cvref_t<U>, unexpect_t>
             && !__ftl_is_unexpected<remove_cvref_t<U>> && is_constructible_v<T, U>
             && !(is_same_v<remove_cv_t<T>, bool> && __ftl_is_expected<remove_cvref_t<U>>))
  explicit(!is_convertible_v<U, T>) expected(U&& v) : __has(true) {
    if constexpr (is_scalar_v<T>) new (&__v) T(static_cast<T>(static_cast<U&&>(v)));
    else new (&__v) T(static_cast<U&&>(v));
  }
  template <class G> requires is_constructible_v<E, const G&>
  explicit(!is_convertible_v<const G&, E>) expected(const unexpected<G>& u) : __has(false) { new (&__e) E(u.__e); }
  template <class G> requires is_constructible_v<E, G>
  explicit(!is_convertible_v<G, E>) expected(unexpected<G>&& u) : __has(false) { new (&__e) E(static_cast<G&&>(u.__e)); }
  template <class... A> requires is_constructible_v<E, A...>
  explicit expected(unexpect_t, A&&... a) noexcept(is_nothrow_constructible_v<E, A...>) : __has(false) { new (&__e) E(static_cast<A&&>(a)...); }
  template <class U, class... A> requires is_constructible_v<E, initializer_list<U>&, A...>
  explicit expected(unexpect_t, initializer_list<U> il, A&&... a) : __has(false) { new (&__e) E(il, static_cast<A&&>(a)...); }
  template <class... A> requires is_constructible_v<T, A...>
  explicit expected(in_place_t, A&&... a) noexcept(is_nothrow_constructible_v<T, A...>) : __has(true) { new (&__v) T(static_cast<A&&>(a)...); }
  template <class U, class... A> requires is_constructible_v<T, initializer_list<U>&, A...>
  explicit expected(in_place_t, initializer_list<U> il, A&&... a) : __has(true) { new (&__v) T(il, static_cast<A&&>(a)...); }
  template <class F> expected(__ftl_exp_val_fn, F&& f) : __has(true) { new (&__v) T(f()); }
  template <class F> expected(__ftl_exp_err_fn, F&& f) : __has(false) { new (&__e) E(f()); }
  template <class U, class G>
    requires(!is_same_v<U, T> || !is_same_v<G, E>) && is_constructible_v<T, const U&> && is_constructible_v<E, const G&>
             && __ftl_exp_not_from<T, E, expected<U, G>>
  explicit(!is_convertible_v<const U&, T> || !is_convertible_v<const G&, E>) expected(const expected<U, G>& o)
      : __has(o.__has) {
    if (__has) new (&__v) T(o.__v);
    else new (&__e) E(o.__e);
  }
  template <class U, class G>
    requires(!is_same_v<U, T> || !is_same_v<G, E>) && is_constructible_v<T, U> && is_constructible_v<E, G>
             && __ftl_exp_not_from<T, E, expected<U, G>>
  explicit(!is_convertible_v<U, T> || !is_convertible_v<G, E>) expected(expected<U, G>&& o) : __has(o.__has) {
    if (__has) new (&__v) T(static_cast<U&&>(o.__v));
    else new (&__e) E(static_cast<G&&>(o.__e));
  }
  void swap(expected& o) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_swappable_v<T>
                                  && is_nothrow_move_constructible_v<E> && is_nothrow_swappable_v<E>)
    requires(is_swappable_v<T> && is_swappable_v<E> && is_move_constructible_v<T> && is_move_constructible_v<E>
             && (is_nothrow_move_constructible_v<T> || is_nothrow_move_constructible_v<E>))
  {
    if (__has && o.__has) return __ftl_exp_swap(__v, o.__v);
    if (!__has && !o.__has) return __ftl_exp_swap(__e, o.__e);
    expected& a = __has ? o : *this;
    expected& b = __has ? *this : o;
    if constexpr (is_nothrow_move_constructible_v<E>) {
      E t(static_cast<E&&>(a.__e));
      a.__e.~E();
      try {
        new (&a.__v) T(static_cast<T&&>(b.__v));
      } catch (...) {
        new (&a.__e) E(static_cast<E&&>(t));
        throw;
      }
      b.__v.~T();
      new (&b.__e) E(static_cast<E&&>(t));
    } else {
      T t(static_cast<T&&>(b.__v));
      b.__v.~T();
      try {
        new (&b.__e) E(static_cast<E&&>(a.__e));
      } catch (...) {
        new (&b.__v) T(static_cast<T&&>(t));
        throw;
      }
      a.__e.~E();
      new (&a.__v) T(static_cast<T&&>(t));
    }
    a.__has = true;
    b.__has = false;
  }
  friend void swap(expected& x, expected& y) noexcept(noexcept(x.swap(y))) requires requires { x.swap(y); } { x.swap(y); }
  expected(const expected&) requires(__ftl_exp_tcc<T, E>) = default;
  expected(const expected& o) noexcept(is_nothrow_copy_constructible_v<T> && is_nothrow_copy_constructible_v<E>)
    requires(!__ftl_exp_tcc<T, E> && is_copy_constructible_v<T> && is_copy_constructible_v<E>)
      : __has(o.__has) {
    if (__has) new (&__v) T(o.__v);
    else new (&__e) E(o.__e);
  }
  expected(expected&&) requires(__ftl_exp_tmc<T, E>) = default;
  expected(expected&& o) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_move_constructible_v<E>)
    requires(!__ftl_exp_tmc<T, E> && is_move_constructible_v<T> && is_move_constructible_v<E>)
      : __has(o.__has) {
    if (__has) new (&__v) T(static_cast<T&&>(o.__v));
    else new (&__e) E(static_cast<E&&>(o.__e));
  }
  ~expected() requires(is_trivially_destructible_v<T> && is_trivially_destructible_v<E>) = default;
  ~expected() requires(!is_trivially_destructible_v<T> || !is_trivially_destructible_v<E>) { __destroy(); }
  void __destroy() {
    if (__has) __v.~T();
    else __e.~E();
  }
  template <class U> void __set_value(U&& u) {
    if (__has) __v = static_cast<U&&>(u);
    else __ftl_reinit(&__v, &__e, static_cast<U&&>(u)), __has = true;
  }
  template <class G> void __set_error(G&& g) {
    if (!__has) __e = static_cast<G&&>(g);
    else __ftl_reinit(&__e, &__v, static_cast<G&&>(g)), __has = false;
  }
  expected& operator=(const expected&) requires(__ftl_exp_triv<T, E>) = default;
  expected& operator=(expected&&) requires(__ftl_exp_triv<T, E>) = default;
  expected& operator=(const expected& o) noexcept(is_nothrow_copy_constructible_v<T> && is_nothrow_copy_constructible_v<E>
                                                  && is_nothrow_copy_assignable_v<T> && is_nothrow_copy_assignable_v<E>)
    requires(!__ftl_exp_triv<T, E> && is_copy_constructible_v<T> && is_copy_assignable_v<T> && is_copy_constructible_v<E> && is_copy_assignable_v<E>
             && (is_nothrow_move_constructible_v<T> || is_nothrow_move_constructible_v<E>))
  {
    if (o.__has) __set_value(o.__v);
    else __set_error(o.__e);
    return *this;
  }
  expected& operator=(expected&& o) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_move_constructible_v<E>
                                             && is_nothrow_move_assignable_v<T> && is_nothrow_move_assignable_v<E>)
    requires(!__ftl_exp_triv<T, E> && is_move_constructible_v<T> && is_move_assignable_v<T> && is_move_constructible_v<E> && is_move_assignable_v<E>
             && (is_nothrow_move_constructible_v<T> || is_nothrow_move_constructible_v<E>))
  {
    if (o.__has) __set_value(static_cast<T&&>(o.__v));
    else __set_error(static_cast<E&&>(o.__e));
    return *this;
  }
  template <class G>
    requires(is_constructible_v<E, const G&> && is_assignable_v<E&, const G&>
             && (is_nothrow_constructible_v<E, const G&> || is_nothrow_move_constructible_v<T>
                 || is_nothrow_move_constructible_v<E>))
  expected& operator=(const unexpected<G>& u) {
    __set_error(u.__e);
    return *this;
  }
  template <class G>
    requires(is_constructible_v<E, G> && is_assignable_v<E&, G>
             && (is_nothrow_constructible_v<E, G> || is_nothrow_move_constructible_v<T> || is_nothrow_move_constructible_v<E>))
  expected& operator=(unexpected<G>&& u) {
    __set_error(static_cast<G&&>(u.__e));
    return *this;
  }
  template <class U = T>
    requires(!is_same_v<expected, remove_cvref_t<U>> && !__ftl_is_unexpected<remove_cvref_t<U>>
             && is_constructible_v<T, U> && is_assignable_v<T&, U>
             && (is_nothrow_constructible_v<T, U> || is_nothrow_move_constructible_v<T> || is_nothrow_move_constructible_v<E>))
  expected& operator=(U&& v) {
    __set_value(static_cast<U&&>(v));
    return *this;
  }
  bool has_value() const { return __has; }
  explicit operator bool() const { return __has; }
  T& value() & {
    if (!__has) throw bad_expected_access<E>(static_cast<const E&>(__e));
    return __v;
  }
  const T& value() const& {
    if (!__has) throw bad_expected_access<E>(__e);
    return __v;
  }
  T&& value() && {
    if (!__has) throw bad_expected_access<E>(static_cast<E&&>(__e));
    return static_cast<T&&>(__v);
  }
  const T&& value() const&& {
    if (!__has) throw bad_expected_access<E>(static_cast<const E&&>(__e));
    return static_cast<const T&&>(__v);
  }
  E& error() & noexcept { return __e; }
  const E& error() const& noexcept { return __e; }
  E&& error() && noexcept { return static_cast<E&&>(__e); }
  const E&& error() const&& noexcept { return static_cast<const E&&>(__e); }
  T& operator*() & { return __v; }
  const T& operator*() const& { return __v; }
  T&& operator*() && { return static_cast<T&&>(__v); }
  const T&& operator*() const&& { return static_cast<const T&&>(__v); }
  T* operator->() { return &__v; }
  const T* operator->() const { return &__v; }
  template <class U = remove_cv_t<T>> T value_or(U&& d) const& {
    static_assert(is_convertible_v<U, T>);
    if (__has) return __v;
    return static_cast<T>(static_cast<U&&>(d));
  }
  template <class U = remove_cv_t<T>> T value_or(U&& d) && {
    static_assert(is_convertible_v<U, T>);
    if (__has) return static_cast<T&&>(__v);
    return static_cast<T>(static_cast<U&&>(d));
  }
  template <class U = E> E error_or(U&& d) const& { static_assert(is_convertible_v<U, E>); return __has ? static_cast<E>(static_cast<U&&>(d)) : __e; }
  template <class U = E> E error_or(U&& d) && { static_assert(is_convertible_v<U, E>); return __has ? static_cast<E>(static_cast<U&&>(d)) : static_cast<E&&>(__e); }
  template <class... A> requires is_nothrow_constructible_v<T, A...> T& emplace(A&&... a) noexcept {
    if (__has) __v.~T(), new (&__v) T(static_cast<A&&>(a)...);
    else __ftl_reinit(&__v, &__e, static_cast<A&&>(a)...), __has = true;
    return __v;
  }
  template <class U, class... A> requires is_nothrow_constructible_v<T, initializer_list<U>&, A...>
  T& emplace(initializer_list<U> il, A&&... a) noexcept {
    return emplace<initializer_list<U>&, A...>(il, static_cast<A&&>(a)...);
  }
#define __FTL_EXP_OPS(Q, X, P)                                                                                         \
  template <class F> auto and_then(F&& f) Q { return __ftl_exp##P##_and_then(X, static_cast<F&&>(f)); }                \
  template <class F> auto transform(F&& f) Q { return __ftl_exp##P##_transform(X, static_cast<F&&>(f)); }              \
  template <class F> auto or_else(F&& f) Q { return __ftl_exp##P##_or_else(X, static_cast<F&&>(f)); }                  \
  template <class F> auto transform_error(F&& f) Q { return __ftl_exp##P##_transform_error(X, static_cast<F&&>(f)); }
  __FTL_EXP_OPS(&, *this, )
  __FTL_EXP_OPS(const&, *this, )
  __FTL_EXP_OPS(&&, static_cast<expected&&>(*this), )
  __FTL_EXP_OPS(const&&, static_cast<const expected&&>(*this), )
  template <class T2, class E2> requires(!is_void_v<T2>)
  friend bool operator==(const expected& x, const expected<T2, E2>& y) {
    return x.__has != y.__has ? false : x.__has ? static_cast<bool>(x.__v == y.__v) : static_cast<bool>(x.__e == y.__e);
  }
  template <class T2> requires(!__ftl_is_expected<T2>)
  friend bool operator==(const expected& x, const T2& v) {
    return x.__has ? static_cast<bool>(x.__v == v) : false;
  }
  template <class G> friend bool operator==(const expected& x, const unexpected<G>& u) { return x.__has ? false : static_cast<bool>(x.__e == u.__e); }
};
template <class X, class F> auto __ftl_exp_and_then(X&& x, F&& f) {
  using R = remove_cvref_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__v))>;
  static_assert(is_same_v<typename R::error_type, typename remove_cvref_t<X>::error_type>, "and_then must keep the error type");
  if (x.__has) return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__v);
  return R(unexpect, static_cast<X&&>(x).__e);
}
template <class X, class F> auto __ftl_exp_transform(X&& x, F&& f) {
  using E = remove_cvref_t<decltype(x.__e)>;
  using R = remove_cv_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__v))>;
  static_assert(!is_reference_v<R>, "transform must not return a reference");
  if constexpr (is_void_v<R>) {
    if (x.__has) {
      invoke(static_cast<F&&>(f), static_cast<X&&>(x).__v);
      return expected<void, E>();
    }
    return expected<void, E>(unexpect, static_cast<X&&>(x).__e);
  } else {
    if (x.__has) return expected<R, E>(__ftl_exp_val_fn{}, [&]() -> decltype(auto) { return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__v); });
    return expected<R, E>(unexpect, static_cast<X&&>(x).__e);
  }
}
template <class X, class F> auto __ftl_exp_or_else(X&& x, F&& f) {
  using R = remove_cvref_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e))>;
  static_assert(is_same_v<typename R::value_type, typename remove_cvref_t<X>::value_type>, "or_else must keep the value type");
  if (x.__has) return R(in_place, static_cast<X&&>(x).__v);
  return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e);
}
template <class X, class F> auto __ftl_exp_transform_error(X&& x, F&& f) {
  using T = typename remove_cvref_t<X>::value_type;
  using G = remove_cv_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e))>;
  static_assert(!is_reference_v<G>, "transform_error must not return a reference");
  if (x.__has) return expected<T, G>(in_place, static_cast<X&&>(x).__v);
  return expected<T, G>(__ftl_exp_err_fn{}, [&]() -> decltype(auto) { return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e); });
}
template <class E> class expected<void, E> {
  static_assert(__ftl_exp_err<E>, "the error type of expected must be an object type without const or volatile");
 public:
  using value_type = void;
  using error_type = E;
  using unexpected_type = unexpected<E>;
  template <class U> using rebind = expected<U, E>;
  using __ftl_member_swap = void;
  bool __has;
  union {
    char __none;
    E __e;
  };
  expected() noexcept : __has(true) {}
  explicit expected(in_place_t) noexcept : __has(true) {}
  template <class F> expected(__ftl_exp_err_fn, F&& f) : __has(false) { new (&__e) E(f()); }
  template <class G> requires is_constructible_v<E, const G&>
  explicit(!is_convertible_v<const G&, E>) expected(const unexpected<G>& u) : __has(false) { new (&__e) E(u.__e); }
  template <class G> requires is_constructible_v<E, G>
  explicit(!is_convertible_v<G, E>) expected(unexpected<G>&& u) : __has(false) { new (&__e) E(static_cast<G&&>(u.__e)); }
  template <class... A> requires is_constructible_v<E, A...>
  explicit expected(unexpect_t, A&&... a) noexcept(is_nothrow_constructible_v<E, A...>) : __has(false) { new (&__e) E(static_cast<A&&>(a)...); }
  template <class U, class... A> requires is_constructible_v<E, initializer_list<U>&, A...>
  explicit expected(unexpect_t, initializer_list<U> il, A&&... a) : __has(false) { new (&__e) E(il, static_cast<A&&>(a)...); }
  template <class U, class G>
    requires(is_void_v<U> && !is_same_v<G, E> && is_constructible_v<E, const G&>
             && !is_constructible_v<unexpected<E>, expected<U, G>&> && !is_constructible_v<unexpected<E>, expected<U, G>>
             && !is_constructible_v<unexpected<E>, const expected<U, G>&>
             && !is_constructible_v<unexpected<E>, const expected<U, G>>)
  explicit(!is_convertible_v<const G&, E>) expected(const expected<U, G>& o) : __has(o.__has) {
    if (!__has) new (&__e) E(o.__e);
  }
  template <class U, class G>
    requires(is_void_v<U> && !is_same_v<G, E> && is_constructible_v<E, G>
             && !is_constructible_v<unexpected<E>, expected<U, G>&> && !is_constructible_v<unexpected<E>, expected<U, G>>
             && !is_constructible_v<unexpected<E>, const expected<U, G>&>
             && !is_constructible_v<unexpected<E>, const expected<U, G>>)
  explicit(!is_convertible_v<G, E>) expected(expected<U, G>&& o) : __has(o.__has) {
    if (!__has) new (&__e) E(static_cast<G&&>(o.__e));
  }
  expected(const expected&) requires(is_trivially_copy_constructible_v<E>) = default;
  expected(const expected& o) noexcept(is_nothrow_copy_constructible_v<E>)
    requires(!is_trivially_copy_constructible_v<E> && is_copy_constructible_v<E>) : __has(o.__has) {
    if (!__has) new (&__e) E(o.__e);
  }
  expected(expected&&) requires(is_trivially_move_constructible_v<E>) = default;
  expected(expected&& o) noexcept(is_nothrow_move_constructible_v<E>)
    requires(!is_trivially_move_constructible_v<E> && is_move_constructible_v<E>) : __has(o.__has) {
    if (!__has) new (&__e) E(static_cast<E&&>(o.__e));
  }
  ~expected() requires(is_trivially_destructible_v<E>) = default;
  ~expected() requires(!is_trivially_destructible_v<E>) {
    if (!__has) __e.~E();
  }
  template <class G> void __set_error(G&& g) {
    if (!__has) __e = static_cast<G&&>(g);
    else new (&__e) E(static_cast<G&&>(g)), __has = false;
  }
  expected& operator=(const expected&) requires(__ftl_exp_triv<int, E>) = default;
  expected& operator=(expected&&) requires(__ftl_exp_triv<int, E>) = default;
  expected& operator=(const expected& o) noexcept(is_nothrow_copy_constructible_v<E> && is_nothrow_copy_assignable_v<E>)
    requires(!__ftl_exp_triv<int, E> && is_copy_constructible_v<E> && is_copy_assignable_v<E>)
  {
    if (!o.__has) __set_error(o.__e);
    else emplace();
    return *this;
  }
  expected& operator=(expected&& o) noexcept(is_nothrow_move_constructible_v<E> && is_nothrow_move_assignable_v<E>)
    requires(!__ftl_exp_triv<int, E> && is_move_constructible_v<E> && is_move_assignable_v<E>)
  {
    if (!o.__has) __set_error(static_cast<E&&>(o.__e));
    else emplace();
    return *this;
  }
  template <class G> requires(is_constructible_v<E, const G&> && is_assignable_v<E&, const G&>)
  expected& operator=(const unexpected<G>& u) {
    __set_error(u.__e);
    return *this;
  }
  template <class G> requires(is_constructible_v<E, G> && is_assignable_v<E&, G>)
  expected& operator=(unexpected<G>&& u) {
    __set_error(static_cast<G&&>(u.__e));
    return *this;
  }
  bool has_value() const { return __has; }
  explicit operator bool() const { return __has; }
  void value() const& {
    if (!__has) throw bad_expected_access<E>(__e);
  }
  void value() && {
    if (!__has) throw bad_expected_access<E>(static_cast<E&&>(__e));
  }
  void operator*() const {}
  E& error() & noexcept { return __e; }
  const E& error() const& noexcept { return __e; }
  E&& error() && noexcept { return static_cast<E&&>(__e); }
  const E&& error() const&& noexcept { return static_cast<const E&&>(__e); }
  void swap(expected& o) noexcept(is_nothrow_move_constructible_v<E> && is_nothrow_swappable_v<E>)
    requires(is_swappable_v<E> && is_move_constructible_v<E>)
  {
    if (!__has && !o.__has) return __ftl_exp_swap(__e, o.__e);
    if (__has == o.__has) return;
    expected& a = __has ? o : *this;
    expected& b = __has ? *this : o;
    new (&b.__e) E(static_cast<E&&>(a.__e));
    a.__e.~E();
    a.__has = true;
    b.__has = false;
  }
  friend void swap(expected& x, expected& y) noexcept(noexcept(x.swap(y))) requires requires { x.swap(y); } { x.swap(y); }
  template <class U = E> E error_or(U&& d) const& { static_assert(is_convertible_v<U, E>); return __has ? static_cast<E>(static_cast<U&&>(d)) : __e; }
  template <class U = E> E error_or(U&& d) && { static_assert(is_convertible_v<U, E>); return __has ? static_cast<E>(static_cast<U&&>(d)) : static_cast<E&&>(__e); }
  void emplace() noexcept {
    if (!__has) __e.~E();
    __has = true;
  }
  __FTL_EXP_OPS(&, *this, v)
  __FTL_EXP_OPS(const&, *this, v)
  __FTL_EXP_OPS(&&, static_cast<expected&&>(*this), v)
  __FTL_EXP_OPS(const&&, static_cast<const expected&&>(*this), v)
#undef __FTL_EXP_OPS
  template <class T2, class E2> requires is_void_v<T2>
  friend bool operator==(const expected& x, const expected<T2, E2>& y) {
    return x.__has != y.__has ? false : x.__has ? true : static_cast<bool>(x.__e == y.__e);
  }
  template <class G> friend bool operator==(const expected& x, const unexpected<G>& u) { return x.__has ? false : static_cast<bool>(x.__e == u.__e); }
};
template <class X, class F> auto __ftl_expv_and_then(X&& x, F&& f) {
  using R = remove_cvref_t<decltype(invoke(static_cast<F&&>(f)))>;
  static_assert(is_same_v<typename R::error_type, typename remove_cvref_t<X>::error_type>, "and_then must keep the error type");
  if (x.__has) return invoke(static_cast<F&&>(f));
  return R(unexpect, static_cast<X&&>(x).__e);
}
template <class X, class F> auto __ftl_expv_transform(X&& x, F&& f) {
  using E = remove_cvref_t<decltype(x.__e)>;
  using U = remove_cv_t<decltype(invoke(static_cast<F&&>(f)))>;
  if constexpr (is_void_v<U>) {
    if (x.__has) {
      invoke(static_cast<F&&>(f));
      return expected<void, E>();
    }
    return expected<void, E>(unexpect, static_cast<X&&>(x).__e);
  } else {
    if (x.__has) return expected<U, E>(__ftl_exp_val_fn{}, [&]() -> decltype(auto) { return invoke(static_cast<F&&>(f)); });
    return expected<U, E>(unexpect, static_cast<X&&>(x).__e);
  }
}
template <class X, class F> auto __ftl_expv_or_else(X&& x, F&& f) {
  using G = remove_cvref_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e))>;
  static_assert(is_same_v<typename G::value_type, typename remove_cvref_t<X>::value_type>, "or_else must keep the value type");
  if (x.__has) return G();
  return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e);
}
template <class X, class F> auto __ftl_expv_transform_error(X&& x, F&& f) {
  using G = remove_cv_t<decltype(invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e))>;
  if (x.__has) return expected<void, G>();
  return expected<void, G>(__ftl_exp_err_fn{}, [&]() -> decltype(auto) { return invoke(static_cast<F&&>(f), static_cast<X&&>(x).__e); });
}
//@section *
template <class E, bool = is_enum_v<E>> struct __ftl_underlying {};
template <class E> struct __ftl_underlying<E, true> { using type = __underlying_type(E); };
template <class E> struct underlying_type : __ftl_underlying<E> {};
template <class E> using underlying_type_t = __underlying_type(E);
template <class E> requires is_enum_v<E> constexpr auto to_underlying(E e) { return static_cast<__underlying_type(E)>(e); }
//@section type_traits functional
template <class T> struct reference_wrapper;
template <class T> struct unwrap_reference { using type = T; };
template <class T> struct unwrap_reference<reference_wrapper<T>> { using type = T&; };
template <class T> using unwrap_reference_t = typename unwrap_reference<T>::type;
template <class T> struct unwrap_ref_decay : unwrap_reference<decay_t<T>> {};
template <class T> using unwrap_ref_decay_t = unwrap_reference_t<decay_t<T>>;
//@section functional
template <bool Back, class F, class T, class... X> struct __ftl_bfb_r;
template <class F, class... A, class... X> struct __ftl_bfb_r<false, F, tuple<A...>, X...> { using type = invoke_result_t<F, A..., X...>; };
template <class F, class... A, class... X> struct __ftl_bfb_r<true, F, tuple<A...>, X...> { using type = invoke_result_t<F, X..., A...>; };
template <bool Back, class F, class T, class... X> constexpr bool __ftl_bfb_ok = false;
template <class F, class... A, class... X> constexpr bool __ftl_bfb_ok<false, F, tuple<A...>, X...> = is_invocable_v<F, A..., X...>;
template <class F, class... A, class... X> constexpr bool __ftl_bfb_ok<true, F, tuple<A...>, X...> = is_invocable_v<F, X..., A...>;
template <bool Back, class F, class T, class... X> constexpr bool __ftl_bfb_nx = false;
template <class F, class... A, class... X> constexpr bool __ftl_bfb_nx<false, F, tuple<A...>, X...> = is_nothrow_invocable_v<F, A..., X...>;
template <class F, class... A, class... X> constexpr bool __ftl_bfb_nx<true, F, tuple<A...>, X...> = is_nothrow_invocable_v<F, X..., A...>;
template <bool Back, class F, class... A> struct __ftl_bindfb {
  F f;
  tuple<A...> a;
  template <class S, unsigned long... I, class... X>
  static constexpr decltype(auto) __call(S&& s, index_sequence<I...>, X&&... x) {
    if constexpr (Back) return invoke(static_cast<S&&>(s).f, static_cast<X&&>(x)..., std::get<I>(static_cast<S&&>(s).a)...);
    else return invoke(static_cast<S&&>(s).f, std::get<I>(static_cast<S&&>(s).a)..., static_cast<X&&>(x)...);
  }
#define __FTL_BINDFB_CALL(Q)                                                                                          \
  template <class... X> requires(__ftl_bfb_ok<Back, F Q, tuple<A Q...>, X...>)                                      \
  constexpr typename __ftl_bfb_r<Back, F Q, tuple<A Q...>, X...>::type operator()(X&&... x) Q                        \
      noexcept(__ftl_bfb_nx<Back, F Q, tuple<A Q...>, X...>) {                                                       \
    return __call(static_cast<__ftl_bindfb Q>(*this), index_sequence_for<A...>{}, static_cast<X&&>(x)...);           \
  }                                                                                                                   \
  template <class... X> requires(!__ftl_bfb_ok<Back, F Q, tuple<A Q...>, X...>)                                     \
  void operator()(X&&... x) Q = delete;
  __FTL_BINDFB_CALL(&)
  __FTL_BINDFB_CALL(const&)
  __FTL_BINDFB_CALL(&&)
  __FTL_BINDFB_CALL(const&&)
#undef __FTL_BINDFB_CALL
};
template <class F, class... A> __ftl_bindfb<false, decay_t<F>, decay_t<A>...> bind_front(F&& f, A&&... a) {
  return __ftl_bindfb<false, decay_t<F>, decay_t<A>...>{static_cast<F&&>(f), tuple<decay_t<A>...>(static_cast<A&&>(a)...)};
}
template <class F, class... A> __ftl_bindfb<true, decay_t<F>, decay_t<A>...> bind_back(F&& f, A&&... a) {
  return __ftl_bindfb<true, decay_t<F>, decay_t<A>...>{static_cast<F&&>(f), tuple<decay_t<A>...>(static_cast<A&&>(a)...)};
}
#define __FTL_NOTFN_CALL(Q, FQ)                                                                                     \
  template <class... X>                                                                                              \
  constexpr auto operator()(X&&... x) Q noexcept(noexcept(!invoke(declval<FQ>(), declval<X>()...)))                \
      -> decltype(!invoke(declval<FQ>(), declval<X>()...)) {                                                         \
    return !invoke(static_cast<FQ>(f), static_cast<X&&>(x)...);                                                      \
  }                                                                                                                  \
  template <class... X> requires(!is_invocable_v<FQ, X...>) void operator()(X&&...) Q = delete;
template <class F> struct __ftl_not_fn {
  static constexpr bool __ftl_const_exact = true;
  F f;
  __FTL_NOTFN_CALL(&, F&)
  __FTL_NOTFN_CALL(const&, const F&)
  __FTL_NOTFN_CALL(&&, F&&)
  __FTL_NOTFN_CALL(const&&, const F&&)
};
#undef __FTL_NOTFN_CALL
template <class F> __ftl_not_fn<decay_t<F>> not_fn(F&& f) { return __ftl_not_fn<decay_t<F>>{static_cast<F&&>(f)}; }
//@section functional barrier chrono condition_variable execution filesystem future generator memory queue ranges regex stack stop_token thread
template <class T> class reference_wrapper {
 public:
  using type = T;
  T* __p;
  static void __fun(T&) noexcept;
  static void __fun(T&&) requires(!is_function_v<T>) = delete;
  template <class U> requires(!is_same_v<remove_cvref_t<U>, reference_wrapper> && requires { __fun(declval<U>()); })
  reference_wrapper(U&& r) noexcept(noexcept(__fun(declval<U>()))) {
    T& x = static_cast<U&&>(r);
    __p = std::addressof(x);
  }
  operator T&() const { return *__p; }
  T& get() const { return *__p; }
  template <class... A> requires is_invocable_v<T&, A...> decltype(auto) operator()(A&&... a) const noexcept(is_nothrow_invocable_v<T&, A...>) {
    return invoke(*__p, static_cast<A&&>(a)...);
  }
};
template <class T> reference_wrapper(T&) -> reference_wrapper<T>;
template <class T> reference_wrapper<T> ref(T& t) { return reference_wrapper<T>(t); }
template <class T> reference_wrapper<T> ref(reference_wrapper<T> t) { return t; }
template <class T> reference_wrapper<const T> cref(const T& t) { return reference_wrapper<const T>(t); }
template <class T> void ref(const T&&) = delete;
template <class T> void cref(const T&&) = delete;
template <class T> reference_wrapper<const T> cref(reference_wrapper<T> t) { return reference_wrapper<const T>(t.get()); }
//@section functional
template <class R, class F, class... A> requires is_invocable_r_v<R, F, A...>
constexpr R invoke_r(F&& f, A&&... a) noexcept(is_nothrow_invocable_r_v<R, F, A...>) {
  if constexpr (is_void_v<R>) invoke(static_cast<F&&>(f), static_cast<A&&>(a)...);
  else return invoke(static_cast<F&&>(f), static_cast<A&&>(a)...);
}
template <class D, bool C, bool NE, class R, class... A> class __ftl_fref {
  void* __o;
  R (*__f)(void*, A...);
  template <class G> static constexpr bool __ok = NE ? is_nothrow_invocable_r_v<R, G, A...> : is_invocable_r_v<R, G, A...>;
 public:
  template <class F> requires(is_function_v<F> && __ok<F*>)
  __ftl_fref(F* f) noexcept : __o((void*)f), __f([](void* p, A... a) -> R { return invoke_r<R>((F*)p, static_cast<A&&>(a)...); }) {}
  template <class F, class T = remove_reference_t<F>, class Q = conditional_t<C, const T, T>>
  requires(!is_same_v<remove_cv_t<T>, D> && !is_member_pointer_v<T> && !is_function_v<T> && __ok<Q&>)
  __ftl_fref(F&& f) noexcept
      : __o((void*)std::addressof(f)), __f([](void* p, A... a) -> R { return invoke_r<R>(*(Q*)p, static_cast<A&&>(a)...); }) {}
  R operator()(A... a) const noexcept(NE) { return __f(__o, static_cast<A&&>(a)...); }
};
template <class S> class function_ref;
#define __FTL_FREF(Q, C, NE)                                                                      \
  template <class R, class... A> class function_ref<R(A...) Q> : public __ftl_fref<function_ref<R(A...) Q>, C, NE, R, A...> { \
   public:                                                                                        \
    using __ftl_fref<function_ref, C, NE, R, A...>::__ftl_fref;                                   \
  };
__FTL_FREF(, false, false)
__FTL_FREF(const, true, false)
__FTL_FREF(noexcept, false, true)
__FTL_FREF(const noexcept, true, true)
#undef __FTL_FREF
template <class F> requires is_function_v<F> function_ref(F*) -> function_ref<F>;
template <int N> struct __ftl_ph {};
namespace placeholders {
inline constexpr __ftl_ph<1> _1;
inline constexpr __ftl_ph<2> _2;
inline constexpr __ftl_ph<3> _3;
inline constexpr __ftl_ph<4> _4;
inline constexpr __ftl_ph<5> _5;
inline constexpr __ftl_ph<6> _6;
inline constexpr __ftl_ph<7> _7;
inline constexpr __ftl_ph<8> _8;
inline constexpr __ftl_ph<9> _9;
inline constexpr __ftl_ph<10> _10;
}
template <class T> struct is_placeholder : integral_constant<int, 0> {};
template <int N> struct is_placeholder<__ftl_ph<N>> : integral_constant<int, N> {};
template <class T> struct is_placeholder<const T> : is_placeholder<T> {};
template <class T> inline constexpr int is_placeholder_v = is_placeholder<T>::value;
struct __ftl_bind_auto;
template <class R, class F, class... B> struct __ftl_bind_t;
template <class T> struct is_bind_expression : false_type {};
template <class R, class F, class... B> struct is_bind_expression<__ftl_bind_t<R, F, B...>> : true_type {};
template <class T> struct is_bind_expression<const T> : is_bind_expression<T> {};
template <class T> inline constexpr bool is_bind_expression_v = is_bind_expression<T>::value;
template <unsigned long I, class X0, class... X> constexpr decltype(auto) __ftl_nth_arg(X0&& x0, X&&... x) {
  if constexpr (I == 0) return static_cast<X0&&>(x0);
  else return __ftl_nth_arg<I - 1>(static_cast<X&&>(x)...);
}
template <class B, class... X> constexpr decltype(auto) __ftl_bind_arg(B& b, X&&... x) {
  using D = remove_cv_t<B>;
  if constexpr (is_bind_expression<D>::value) return b(static_cast<X&&>(x)...);
  else if constexpr (is_placeholder<D>::value > 0) return __ftl_nth_arg<is_placeholder<D>::value - 1>(static_cast<X&&>(x)...);
  else if constexpr (__ftl_is_refwrap<D>) return b.get();
  else return (b);
}
template <class R, class F, class... B> struct __ftl_bind_t {
  F __f;
  tuple<B...> __b;
  template <class S, unsigned long... I, class... X>
  static constexpr decltype(auto) __call(S& s, index_sequence<I...>, X&&... x) {
    if constexpr (is_same_v<R, __ftl_bind_auto>)
      return invoke(s.__f, __ftl_bind_arg(std::get<I>(s.__b), static_cast<X&&>(x)...)...);
    else return invoke_r<R>(s.__f, __ftl_bind_arg(std::get<I>(s.__b), static_cast<X&&>(x)...)...);
  }
  template <class... X> requires is_invocable_v<F&, decltype(__ftl_bind_arg(declval<B&>(), declval<X>()...))...>
  constexpr decltype(auto) operator()(X&&... x) {
    return __call(*this, index_sequence_for<B...>{}, static_cast<X&&>(x)...);
  }
  template <class... X> requires is_invocable_v<const F&, decltype(__ftl_bind_arg(declval<const B&>(), declval<X>()...))...>
  constexpr decltype(auto) operator()(X&&... x) const {
    return __call(*this, index_sequence_for<B...>{}, static_cast<X&&>(x)...);
  }
};
template <class F, class... A> constexpr __ftl_bind_t<__ftl_bind_auto, decay_t<F>, decay_t<A>...> __ftl_std_bind(F&& f, A&&... a) {
  return {static_cast<F&&>(f), tuple<decay_t<A>...>(static_cast<A&&>(a)...)};
}
template <class R, class F, class... A> constexpr __ftl_bind_t<R, decay_t<F>, decay_t<A>...> __ftl_std_bind(F&& f, A&&... a) {
  return {static_cast<F&&>(f), tuple<decay_t<A>...>(static_cast<A&&>(a)...)};
}
//@section experimental/propagate_const
template <class T> class __ftl_propagate_const;
template <class T> inline constexpr bool __ftl_is_pc = false;
template <class T> inline constexpr bool __ftl_is_pc<__ftl_propagate_const<T>> = true;
template <class T> class __ftl_propagate_const {
  template <class U> friend class __ftl_propagate_const;
  T __t;
  template <class U> static constexpr auto __get(U& u) {
    if constexpr (is_pointer_v<U>) return u;
    else return u.get();
  }
 public:
  using element_type = remove_reference_t<decltype(*declval<T&>())>;
  constexpr __ftl_propagate_const() = default;
  __ftl_propagate_const(const __ftl_propagate_const&) = delete;
  constexpr __ftl_propagate_const(__ftl_propagate_const&&) = default;
  template <class U> requires is_constructible_v<T, U&&>
  constexpr explicit(!is_convertible_v<U&&, T>) __ftl_propagate_const(__ftl_propagate_const<U>&& pu) : __t(static_cast<U&&>(pu.__t)) {}
  template <class U> requires(is_constructible_v<T, U&&> && !__ftl_is_pc<decay_t<U>>)
  constexpr explicit(!is_convertible_v<U&&, T>) __ftl_propagate_const(U&& u) : __t(static_cast<U&&>(u)) {}
  __ftl_propagate_const& operator=(const __ftl_propagate_const&) = delete;
  constexpr __ftl_propagate_const& operator=(__ftl_propagate_const&&) = default;
  template <class U> requires is_convertible_v<U&&, T>
  constexpr __ftl_propagate_const& operator=(__ftl_propagate_const<U>&& pu) { __t = static_cast<U&&>(pu.__t); return *this; }
  template <class U> requires(is_convertible_v<U&&, T> && !__ftl_is_pc<decay_t<U>>)
  constexpr __ftl_propagate_const& operator=(U&& u) { __t = static_cast<U&&>(u); return *this; }
  constexpr explicit operator bool() const { return bool(__t); }
  constexpr const element_type* get() const { return __get(__t); }
  constexpr element_type* get() { return __get(__t); }
  constexpr const element_type* operator->() const { return get(); }
  constexpr element_type* operator->() { return get(); }
  constexpr const element_type& operator*() const { return *get(); }
  constexpr element_type& operator*() { return *get(); }
  template <class X = T> requires(is_pointer_v<X> || is_convertible_v<const X, const element_type*>)
  constexpr operator const element_type*() const { return get(); }
  template <class X = T> requires(is_pointer_v<X> || is_convertible_v<X, element_type*>)
  constexpr operator element_type*() { return get(); }
  constexpr void swap(__ftl_propagate_const& o) noexcept(is_nothrow_swappable_v<T>) {
    using std::swap;
    swap(__t, o.__t);
  }
  constexpr T& __u() { return __t; }
  constexpr const T& __u() const { return __t; }
};
template <class T> constexpr const T& get_underlying(const __ftl_propagate_const<T>& p) noexcept { return p.__u(); }
template <class T> constexpr T& get_underlying(__ftl_propagate_const<T>& p) noexcept { return p.__u(); }
template <class T> constexpr bool operator==(const __ftl_propagate_const<T>& p, nullptr_t) { return get_underlying(p) == nullptr; }
template <class T> constexpr bool operator==(nullptr_t, const __ftl_propagate_const<T>& p) { return nullptr == get_underlying(p); }
template <class T> constexpr bool operator!=(const __ftl_propagate_const<T>& p, nullptr_t) { return get_underlying(p) != nullptr; }
template <class T> constexpr bool operator!=(nullptr_t, const __ftl_propagate_const<T>& p) { return nullptr != get_underlying(p); }
#define __FTL_PC_CMP(op)                                                                                       \
  template <class T, class U>                                                                                  \
  constexpr bool operator op(const __ftl_propagate_const<T>& a, const __ftl_propagate_const<U>& b) {           \
    return get_underlying(a) op get_underlying(b);                                                             \
  }                                                                                                            \
  template <class T, class U> requires(!__ftl_is_pc<U>)                                                        \
  constexpr bool operator op(const __ftl_propagate_const<T>& a, const U& b) { return get_underlying(a) op b; }  \
  template <class T, class U> requires(!__ftl_is_pc<T>)                                                        \
  constexpr bool operator op(const T& a, const __ftl_propagate_const<U>& b) { return a op get_underlying(b); }
__FTL_PC_CMP(==)
__FTL_PC_CMP(!=)
__FTL_PC_CMP(<)
__FTL_PC_CMP(>)
__FTL_PC_CMP(<=)
__FTL_PC_CMP(>=)
#undef __FTL_PC_CMP
template <class T> constexpr void swap(__ftl_propagate_const<T>& a, __ftl_propagate_const<T>& b) noexcept(is_nothrow_swappable_v<T>) { a.swap(b); }
namespace experimental {
inline namespace fundamentals_v2 {
template <class T> using propagate_const = __ftl_propagate_const<T>;
using ::get_underlying;
}
}
template <class T> struct hash<__ftl_propagate_const<T>> {
  unsigned long operator()(const __ftl_propagate_const<T>& p) const { return hash<T>()(get_underlying(p)); }
};
#define __FTL_PC_FN(fn)                                                                                        \
  template <class T> struct fn<__ftl_propagate_const<T>> {                                                     \
    constexpr bool operator()(const __ftl_propagate_const<T>& a, const __ftl_propagate_const<T>& b) const {    \
      return fn<T>()(get_underlying(a), get_underlying(b));                                                    \
    }                                                                                                          \
  };
__FTL_PC_FN(equal_to)
__FTL_PC_FN(not_equal_to)
__FTL_PC_FN(less)
__FTL_PC_FN(greater)
__FTL_PC_FN(less_equal)
__FTL_PC_FN(greater_equal)
#undef __FTL_PC_FN
//@section iterator
template <class C, class T, class D = long, class P = T*, class R = T&> struct iterator {
  using iterator_category = C;
  using value_type = T;
  using difference_type = D;
  using pointer = P;
  using reference = R;
};
