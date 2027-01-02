// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section execution
class __ftl_par_policy {};
namespace execution {
class sequenced_policy {};
class parallel_policy : public __ftl_par_policy {};
class parallel_unsequenced_policy : public __ftl_par_policy {};
class unsequenced_policy {};
inline constexpr sequenced_policy seq{};
inline constexpr parallel_policy par{};
inline constexpr parallel_unsequenced_policy par_unseq{};
inline constexpr unsequenced_policy unseq{};
}
template <class T> struct is_execution_policy : false_type {};
template <> struct is_execution_policy<execution::sequenced_policy> : true_type {};
template <> struct is_execution_policy<execution::parallel_policy> : true_type {};
template <> struct is_execution_policy<execution::parallel_unsequenced_policy> : true_type {};
template <> struct is_execution_policy<execution::unsequenced_policy> : true_type {};
template <class T> inline constexpr bool is_execution_policy_v = is_execution_policy<T>::value;

//@section execution ?par ?par_unseq
template <class It> inline constexpr bool __ftl_par_ra = is_base_of_v<random_access_iterator_tag, typename iterator_traits<It>::iterator_category>;
inline long __ftl_par_k(long n, long g) { return n < 2 * g ? 1 : n / g < 128 ? n / g : 128; }
template <class F> decltype(auto) __ftl_par_seq(F f) noexcept {
  try {
    return f();
  } catch (...) {
    terminate();
  }
}
template <class F> void __ftl_par_thunk(void* f, long i) noexcept { __ftl_par_seq([&] { (*static_cast<F*>(f))(i); }); }
template <class F> void __ftl_par_for(long n, long k, F f) {
  auto c = [&](long i) { f(n * i / k, n * (i + 1) / k, i); };
  __ftl_par_run(&__ftl_par_thunk<decltype(c)>, &c, k);
}
inline constexpr long __ftl_par_grain_fn = 32, __ftl_par_grain_mem = 4096;
template <class T> struct __ftl_par_slots {
  T* __p;
  long __k, __n = 0;
  explicit __ftl_par_slots(long k) : __p(allocator<T>().allocate(k)), __k(k) {}
  T& operator[](long i) { return __p[i]; }
  ~__ftl_par_slots() {
    for (long i = 0; i < __n; ++i) __p[i].~T();
    allocator<T>().deallocate(__p, __k);
  }
};
template <class It, class Fn> void for_each(const __ftl_par_policy&, It f, It l, Fn fn) {
  if constexpr (__ftl_par_ra<It>) {
    long n = l - f;
    __ftl_par_for(n, __ftl_par_k(n, __ftl_par_grain_fn), [&](long lo, long hi, long) { for (It p = f + lo, e = f + hi; p != e; ++p) fn(*p); });
  } else {
    __ftl_par_seq([&] { std::for_each(f, l, fn); });
  }
}
template <class It, class S, class Fn> It for_each_n(const __ftl_par_policy& p, It f, S n, Fn fn) {
  if constexpr (__ftl_par_ra<It>) {
    if (n <= 0) return f;
    std::for_each(p, f, f + n, fn);
    return f + n;
  } else {
    return __ftl_par_seq([&] { for (; n > 0; --n) { fn(*f); ++f; } return f; });
  }
}
template <class I, class O, class Op> O transform(const __ftl_par_policy&, I f, I l, O o, Op op) {
  if constexpr (__ftl_par_ra<I> && __ftl_par_ra<O>) {
    long n = l - f;
    __ftl_par_for(n, __ftl_par_k(n, __ftl_par_grain_fn), [&](long lo, long hi, long) {
      O q = o + lo;
      for (I p = f + lo, e = f + hi; p != e; ++p) { *q = op(*p); ++q; }
    });
    return o + n;
  } else {
    return __ftl_par_seq([&] { return std::transform(f, l, o, op); });
  }
}
template <class I1, class I2, class O, class Op> O transform(const __ftl_par_policy&, I1 f1, I1 l1, I2 f2, O o, Op op) {
  if constexpr (__ftl_par_ra<I1> && __ftl_par_ra<I2> && __ftl_par_ra<O>) {
    long n = l1 - f1;
    __ftl_par_for(n, __ftl_par_k(n, __ftl_par_grain_fn), [&](long lo, long hi, long) {
      I2 p2 = f2 + lo;
      O q = o + lo;
      for (I1 p = f1 + lo, e = f1 + hi; p != e; ++p) { *q = op(*p, *p2); ++p2; ++q; }
    });
    return o + n;
  } else {
    return __ftl_par_seq([&] { return std::transform(f1, l1, f2, o, op); });
  }
}
template <class T, class R, class U> T __ftl_par_treduce(long n, long g, T init, R& r, U u) {
  long k = __ftl_par_k(n, g);
  if (k < 2) return __ftl_par_seq([&] { for (long i = 0; i < n; ++i) init = r(static_cast<T&&>(init), u(i)); return static_cast<T&&>(init); });
  __ftl_par_slots<T> s(k);
  __ftl_par_for(n, k, [&](long lo, long hi, long i) {
    ::new (static_cast<void*>(&s[i])) T(u(lo));
    for (long j = lo + 1; j < hi; ++j) s[i] = r(static_cast<T&&>(s[i]), u(j));
  });
  s.__n = k;
  for (long i = 0; i < k; ++i) init = r(static_cast<T&&>(init), static_cast<T&&>(s[i]));
  return init;
}
template <class It, class T, class R, class U> T transform_reduce(const __ftl_par_policy&, It f, It l, T init, R r, U u) {
  if constexpr (__ftl_par_ra<It>) return __ftl_par_treduce(l - f, __ftl_par_grain_fn, static_cast<T&&>(init), r, [&](long i) { return u(f[i]); });
  else return __ftl_par_seq([&] { return transform_reduce(f, l, static_cast<T&&>(init), r, u); });
}
template <class I1, class I2, class T, class R, class M> T transform_reduce(const __ftl_par_policy&, I1 f1, I1 l1, I2 f2, T init, R r, M m) {
  if constexpr (__ftl_par_ra<I1> && __ftl_par_ra<I2>) return __ftl_par_treduce(l1 - f1, __ftl_par_grain_fn, static_cast<T&&>(init), r, [&](long i) { return m(f1[i], f2[i]); });
  else return __ftl_par_seq([&] { return transform_reduce(f1, l1, f2, static_cast<T&&>(init), r, m); });
}
template <class I1, class I2, class T> T transform_reduce(const __ftl_par_policy& p, I1 f1, I1 l1, I2 f2, T init) {
  return transform_reduce(p, f1, l1, f2, static_cast<T&&>(init), __ftl_add(), __ftl_mul());
}
template <class It, class T, class R> T reduce(const __ftl_par_policy& p, It f, It l, T init, R r) {
  return transform_reduce(p, f, l, static_cast<T&&>(init), r, __ftl_ident());
}
template <class It, class T> T reduce(const __ftl_par_policy& p, It f, It l, T init) {
  return transform_reduce(p, f, l, static_cast<T&&>(init), __ftl_add(), __ftl_ident());
}
template <class It> typename iterator_traits<It>::value_type reduce(const __ftl_par_policy& p, It f, It l) {
  return reduce(p, f, l, typename iterator_traits<It>::value_type{});
}
template <class It, class Pr> long count_if(const __ftl_par_policy&, It f, It l, Pr pr) {
  if constexpr (__ftl_par_ra<It>) {
    long n = l - f, k = __ftl_par_k(n, __ftl_par_grain_mem), c[128];
    __ftl_par_for(n, k, [&](long lo, long hi, long i) { c[i] = std::count_if(f + lo, f + hi, pr); });
    long t = 0;
    for (long i = 0; i < k; ++i) t += c[i];
    return t;
  } else {
    return __ftl_par_seq([&] { return std::count_if(f, l, pr); });
  }
}
template <class It, class T> long count(const __ftl_par_policy& p, It f, It l, const T& v) {
  return std::count_if(p, f, l, [&](const auto& x) { return x == v; });
}
template <class It, class Pr> It find_if(const __ftl_par_policy&, It f, It l, Pr pr) {
  if constexpr (__ftl_par_ra<It>) {
    long n = l - f, k = __ftl_par_k(n, __ftl_par_grain_mem), at[128];
    __ftl_par_for(n, k, [&](long lo, long hi, long i) { at[i] = std::find_if(f + lo, f + hi, pr) - f; });
    for (long i = 0; i < k; ++i)
      if (at[i] != n * (i + 1) / k) return f + at[i];
    return l;
  } else {
    return __ftl_par_seq([&] { return std::find_if(f, l, pr); });
  }
}
template <class It, class Pr> It find_if_not(const __ftl_par_policy& p, It f, It l, Pr pr) {
  return std::find_if(p, f, l, [&](const auto& x) { return !pr(x); });
}
template <class It, class T> It find(const __ftl_par_policy& p, It f, It l, const T& v) {
  return std::find_if(p, f, l, [&](const auto& x) { return x == v; });
}
template <class It, class Pr> bool any_of(const __ftl_par_policy& p, It f, It l, Pr pr) { return std::find_if(p, f, l, pr) != l; }
template <class It, class Pr> bool none_of(const __ftl_par_policy& p, It f, It l, Pr pr) { return std::find_if(p, f, l, pr) == l; }
template <class It, class Pr> bool all_of(const __ftl_par_policy& p, It f, It l, Pr pr) { return std::find_if_not(p, f, l, pr) == l; }
template <class It, class T> void fill(const __ftl_par_policy&, It f, It l, const T& v) {
  if constexpr (__ftl_par_ra<It>) {
    long n = l - f;
    __ftl_par_for(n, __ftl_par_k(n, __ftl_par_grain_mem), [&](long lo, long hi, long) { std::fill(f + lo, f + hi, v); });
  } else {
    __ftl_par_seq([&] { std::fill(f, l, v); });
  }
}
template <class I, class O> O copy(const __ftl_par_policy&, I f, I l, O o) {
  if constexpr (__ftl_par_ra<I> && __ftl_par_ra<O>) {
    long n = l - f;
    __ftl_par_for(n, __ftl_par_k(n, __ftl_par_grain_mem), [&](long lo, long hi, long) { std::copy(f + lo, f + hi, o + lo); });
    return o + n;
  } else {
    return __ftl_par_seq([&] { return std::copy(f, l, o); });
  }
}
template <class S, class D, class C> void __ftl_par_merge(S a, S ae, S b, S be, D o, C& c) {
  while (a != ae && b != be) {
    if (c(*b, *a)) { *o = std::move(*b); ++b; }
    else { *o = std::move(*a); ++a; }
    ++o;
  }
  for (; a != ae; ++a, (void)++o) *o = std::move(*a);
  for (; b != be; ++b, (void)++o) *o = std::move(*b);
}
template <bool Stable, class It, class C> void __ftl_par_sort(It f, It l, C& c) {
  using T = typename iterator_traits<It>::value_type;
  long n = l - f, t = __ftl_par_threads(), k = 1;
  while (k < t && n / (2 * k) >= __ftl_par_grain_mem) k *= 2;
  __ftl_par_for(n, k, [&](long lo, long hi, long) {
    if constexpr (Stable) std::stable_sort(f + lo, f + hi, c);
    else std::sort(f + lo, f + hi, c);
  });
  if (k < 2) return;
  T* buf = allocator<T>().allocate(n);
  __ftl_par_for(n, k, [&](long lo, long hi, long) { for (long i = lo; i < hi; ++i) ::new (static_cast<void*>(buf + i)) T(static_cast<T&&>(f[i])); });
  bool in_buf = true;
  for (long w = 1; w < k; w *= 2, in_buf = !in_buf)
    __ftl_par_for(k / (2 * w), k / (2 * w), [&](long j, long, long) {
      long a = n * (2 * w * j) / k, m = n * (2 * w * j + w) / k, e = n * (2 * w * j + 2 * w) / k;
      if (in_buf) __ftl_par_merge(buf + a, buf + m, buf + m, buf + e, f + a, c);
      else __ftl_par_merge(f + a, f + m, f + m, f + e, buf + a, c);
    });
  __ftl_par_for(n, k, [&](long lo, long hi, long) {
    for (long i = lo; i < hi; ++i) {
      if (in_buf) f[i] = static_cast<T&&>(buf[i]);
      buf[i].~T();
    }
  });
  allocator<T>().deallocate(buf, n);
}
template <class It, class C> void sort(const __ftl_par_policy&, It f, It l, C c) {
  if constexpr (__ftl_par_ra<It>) __ftl_par_sort<false>(f, l, c);
  else __ftl_par_seq([&] { std::sort(f, l, c); });
}
template <class It> void sort(const __ftl_par_policy& p, It f, It l) { sort(p, f, l, less<>()); }
template <class It, class C> void stable_sort(const __ftl_par_policy&, It f, It l, C c) {
  if constexpr (__ftl_par_ra<It>) __ftl_par_sort<true>(f, l, c);
  else __ftl_par_seq([&] { std::stable_sort(f, l, c); });
}
template <class It> void stable_sort(const __ftl_par_policy& p, It f, It l) { stable_sort(p, f, l, less<>()); }

//@section mdspan
template <class I, unsigned long... E> class extents {
  static constexpr unsigned long __st[sizeof...(E) + 1] = {E..., 0};
  static constexpr unsigned long __dyn_index(unsigned long r) {
    unsigned long n = 0;
    for (unsigned long i = 0; i < r; ++i) n += __st[i] == dynamic_extent;
    return n;
  }
  static constexpr unsigned long __ndyn() { return __dyn_index(sizeof...(E)); }
  I __d[__ndyn() ? __ndyn() : 1] = {};

 public:
  using index_type = I;
  using size_type = make_unsigned_t<I>;
  using rank_type = unsigned long;
  static constexpr rank_type rank() noexcept { return sizeof...(E); }
  static constexpr rank_type rank_dynamic() noexcept { return __ndyn(); }
  static constexpr unsigned long static_extent(rank_type r) noexcept { return __st[r]; }
  constexpr index_type extent(rank_type r) const noexcept {
    return __st[r] == dynamic_extent ? __d[__dyn_index(r)] : index_type(__st[r]);
  }
  template <unsigned long R> constexpr index_type __ext() const noexcept {
    if constexpr (static_extent(R) != dynamic_extent) return index_type(static_extent(R));
    else {
      constexpr unsigned long i = __dyn_index(R);
      return __d[i];
    }
  }
  constexpr extents() noexcept = default;
  template <class... J>
    requires(sizeof...(J) > 0 && (is_convertible_v<J, I> && ...) && (sizeof...(J) == sizeof...(E) || sizeof...(J) == __ndyn()))
  constexpr explicit(sizeof...(J) != __ndyn()) extents(J... js) noexcept {
    I v[] = {I(js)...};
    if constexpr (sizeof...(J) == __ndyn()) {
      for (unsigned long i = 0; i < sizeof...(J); ++i) __d[i] = v[i];
    } else {
      for (unsigned long r = 0, k = 0; r < sizeof...(E); ++r)
        if (__st[r] == dynamic_extent) __d[k++] = v[r];
    }
  }
  template <class J, unsigned long N> requires(N == __ndyn() || N == sizeof...(E))
  constexpr explicit(N != __ndyn()) extents(span<J, N> a) noexcept {
    for (unsigned long r = 0, k = 0; r < sizeof...(E); ++r)
      if (__st[r] == dynamic_extent) __d[k++] = I(a[N == __ndyn() ? k : r]);
  }
  template <class J, unsigned long N> requires(N == __ndyn() || N == sizeof...(E))
  constexpr explicit(N != __ndyn()) extents(const array<J, N>& a) noexcept : extents(span<const J, N>(a)) {}
  template <class J, unsigned long... F>
    requires(sizeof...(F) == sizeof...(E) && ((F == dynamic_extent || E == dynamic_extent || F == E) && ...))
  constexpr explicit(((E != dynamic_extent && F == dynamic_extent) || ...) || numeric_limits<I>::max() < numeric_limits<J>::max())
  extents(const extents<J, F...>& o) noexcept {
    for (unsigned long r = 0, k = 0; r < sizeof...(E); ++r)
      if (__st[r] == dynamic_extent) __d[k++] = I(o.extent(r));
  }
  template <class J, unsigned long... F> friend constexpr bool operator==(const extents& a, const extents<J, F...>& b) noexcept {
    if constexpr (sizeof...(F) != sizeof...(E)) return false;
    else {
      for (unsigned long r = 0; r < sizeof...(E); ++r)
        if ((unsigned long)a.extent(r) != (unsigned long)b.extent(r)) return false;
      return true;
    }
  }
  constexpr unsigned long __product(rank_type from, rank_type to) const noexcept {
    unsigned long p = 1;
    for (rank_type r = from; r < to; ++r) p *= (unsigned long)extent(r);
    return p;
  }
};
template <class I, unsigned long R, unsigned long... E> struct __ftl_dext : __ftl_dext<I, R - 1, dynamic_extent, E...> {};
template <class I, unsigned long... E> struct __ftl_dext<I, 0, E...> { using type = extents<I, E...>; };
template <class I, unsigned long R> using dextents = typename __ftl_dext<I, R>::type;
template <unsigned long R, class I = unsigned long> using dims = dextents<I, R>;
template <class J> constexpr unsigned long __ftl_static_ext = dynamic_extent;
template <class J> requires(__builtin_ftl_cxx26() && requires { typename integral_constant<unsigned long, J::value>; } && !is_same_v<remove_cv_t<decltype(J::value)>, bool>)
constexpr unsigned long __ftl_static_ext<J> = J::value;
template <class... I> extents(I...) -> extents<unsigned long, __ftl_static_ext<I>...>;

struct layout_right;
struct layout_left;
struct layout_stride;
template <class M, class L, class X> concept __ftl_map_from = !is_same_v<typename M::layout_type, L>
    && (is_same_v<typename M::layout_type, layout_right> || is_same_v<typename M::layout_type, layout_left> || is_same_v<typename M::layout_type, layout_stride>)
    && is_constructible_v<X, typename M::extents_type> && (X::rank() <= 1 || is_same_v<typename M::layout_type, layout_stride> || is_same_v<L, layout_stride>);
template <class M, class L, class X> constexpr bool __ftl_map_explicit =
    is_same_v<typename M::layout_type, layout_stride> && !is_same_v<L, layout_stride> ? X::rank() > 0 : !is_convertible_v<typename M::extents_type, X>;
#define __FTL_EXHAUSTIVE_MAPPING(L)                                                                                    \
    X __e;                                                                                                             \
   public:                                                                                                             \
    using extents_type = X;                                                                                            \
    using index_type = typename X::index_type;                                                                         \
    using size_type = typename X::size_type;                                                                           \
    using rank_type = typename X::rank_type;                                                                           \
    using layout_type = L;                                                                                             \
    constexpr mapping() noexcept = default;                                                                            \
    constexpr mapping(const X& e) noexcept : __e(e) {}                                                                 \
    template <class X2> requires is_constructible_v<X, X2>                                                             \
    constexpr explicit(!is_convertible_v<X2, X>) mapping(const mapping<X2>& o) noexcept : __e(o.extents()) {}          \
    template <class M> requires __ftl_map_from<M, L, X>                                                                \
    constexpr explicit(__ftl_map_explicit<M, L, X>) mapping(const M& m) noexcept : __e(m.extents()) {}                 \
    template <class X2> requires(X2::rank() == X::rank())                                                              \
    friend constexpr bool operator==(const mapping& a, const mapping<X2>& b) noexcept { return a.__e == b.extents(); } \
    constexpr const X& extents() const noexcept { return __e; }                                                        \
    constexpr index_type required_span_size() const noexcept { return index_type(__e.__product(0, X::rank())); }       \
    static constexpr bool is_always_unique() noexcept { return true; }                                                 \
    static constexpr bool is_always_exhaustive() noexcept { return true; }                                             \
    static constexpr bool is_always_strided() noexcept { return true; }                                                \
    static constexpr bool is_unique() noexcept { return true; }                                                        \
    static constexpr bool is_exhaustive() noexcept { return true; }                                                    \
    static constexpr bool is_strided() noexcept { return true; }                                                       \
    friend constexpr bool operator==(const mapping& a, const mapping& b) noexcept { return a.__e == b.__e; }
struct layout_right {
  template <class X> class mapping {
    __FTL_EXHAUSTIVE_MAPPING(layout_right)
    template <class... J> constexpr index_type operator()(J... js) const noexcept {
      return [&]<unsigned long... R>(index_sequence<R...>) {
        index_type off = 0;
        ((off = off * __e.template __ext<R>() + index_type(js)), ...);
        return off;
      }(make_index_sequence<X::rank()>());
    }
    constexpr index_type stride(rank_type r) const noexcept { return index_type(__e.__product(r + 1, X::rank())); }
  };
};
struct layout_left {
  template <class X> class mapping {
    __FTL_EXHAUSTIVE_MAPPING(layout_left)
    template <class... J> constexpr index_type operator()(J... js) const noexcept {
      return [&]<unsigned long... R>(index_sequence<R...>) {
        index_type off = 0, m = 1;
        ((off += index_type(js) * m, m *= __e.template __ext<R>()), ...);
        return off;
      }(make_index_sequence<X::rank()>());
    }
    constexpr index_type stride(rank_type r) const noexcept { return index_type(__e.__product(0, r)); }
  };
};
struct layout_stride {
  template <class X> class mapping {
    X __e;
    array<typename X::index_type, X::rank() ? X::rank() : 1> __s{};

   public:
    using extents_type = X;
    using index_type = typename X::index_type;
    using size_type = typename X::size_type;
    using rank_type = typename X::rank_type;
    using layout_type = layout_stride;
    constexpr mapping() noexcept : mapping(layout_right::mapping<X>()) {}
    template <class J> requires is_convertible_v<const J&, index_type>
    constexpr mapping(const X& e, span<J, X::rank()> s) noexcept : __e(e) {
      for (rank_type r = 0; r < X::rank(); ++r) __s[r] = index_type(s[r]);
    }
    template <class J> constexpr mapping(const X& e, const array<J, X::rank()>& s) noexcept : mapping(e, span<const J, X::rank()>(s)) {}
    template <class M> requires(__ftl_map_from<M, layout_stride, X> || (is_same_v<typename M::layout_type, layout_stride> && is_constructible_v<X, typename M::extents_type>))
    constexpr explicit(!is_convertible_v<typename M::extents_type, X>) mapping(const M& m) noexcept : __e(m.extents()) {
      for (rank_type r = 0; r < X::rank(); ++r) __s[r] = index_type(m.stride(r));
    }
    template <class M> requires(M::extents_type::rank() == X::rank() && M::is_always_strided())
    friend constexpr bool operator==(const mapping& a, const M& b) noexcept {
      if (!(a.__e == b.extents())) return false;
      for (rank_type r = 0; r < X::rank(); ++r)
        if (a.__s[r] != index_type(b.stride(r))) return false;
      return true;
    }
    constexpr const X& extents() const noexcept { return __e; }
    constexpr array<index_type, X::rank()> strides() const noexcept {
      array<index_type, X::rank()> a{};
      for (rank_type r = 0; r < X::rank(); ++r) a[r] = __s[r];
      return a;
    }
    constexpr index_type required_span_size() const noexcept {
      index_type n = 1;
      for (rank_type r = 0; r < X::rank(); ++r) {
        if (__e.extent(r) == 0) return 0;
        n += (__e.extent(r) - 1) * __s[r];
      }
      return n;
    }
    template <class... J> constexpr index_type operator()(J... js) const noexcept {
      index_type off = 0;
      rank_type r = 0;
      ((off += index_type(js) * __s[r++]), ...);
      return off;
    }
    static constexpr bool is_always_unique() noexcept { return true; }
    static constexpr bool is_always_exhaustive() noexcept {
#ifndef __FTL_STRICT_STD
      if (!__builtin_ftl_cxx26()) return false;
#endif
      for (rank_type r = 0; r < X::rank(); ++r)
        if (X::static_extent(r) == 0) return true;
      return X::rank() == 0;
    }
    static constexpr bool is_always_strided() noexcept { return true; }
    static constexpr bool is_unique() noexcept { return true; }
    constexpr bool is_exhaustive() const noexcept {
#ifdef __FTL_STRICT_STD
      const index_type m = index_type(__e.__product(0, X::rank()));
      return m == 0 || required_span_size() == m;
#endif
      if (__builtin_ftl_cxx26() && __e.__product(0, X::rank()) == 0) return true;
      bool used[X::rank() + 1] = {};
      unsigned long want = 1;
      for (rank_type n = 0, k; n < X::rank(); ++n, used[k] = true, want *= __e.extent(k)) {
        k = X::rank();
        for (rank_type r = 0; r < X::rank(); ++r)
          if (!used[r] && (unsigned long)__s[r] == want && (k == X::rank() || __e.extent(r) == 1)) k = r;
        if (k == X::rank()) return false;
      }
      return true;
    }
    static constexpr bool is_strided() noexcept { return true; }
    constexpr index_type stride(rank_type r) const noexcept { return __s[r]; }
  };
};
template <class T> struct default_accessor {
  constexpr default_accessor() noexcept = default;
  template <class U> requires is_convertible_v<U (*)[], T (*)[]> constexpr default_accessor(default_accessor<U>) noexcept {}
  using offset_policy = default_accessor;
  using element_type = T;
  using reference = T&;
  using data_handle_type = T*;
  constexpr reference access(data_handle_type p, unsigned long i) const noexcept { return p[i]; }
  constexpr data_handle_type offset(data_handle_type p, unsigned long i) const noexcept { return p + i; }
};
//@cuda
template <class T> inline constexpr bool __mdspan_call = false;
//@end-cuda
template <class T, class X, class L = layout_right, class A = default_accessor<T>> class mdspan {
 public:
  using extents_type = X;
  using layout_type = L;
  using accessor_type = A;
  using mapping_type = typename L::template mapping<X>;
  using element_type = T;
  using value_type = remove_cv_t<T>;
  using index_type = typename X::index_type;
  using size_type = typename X::size_type;
  using rank_type = typename X::rank_type;
  using data_handle_type = typename A::data_handle_type;
  using reference = typename A::reference;

 private:
  data_handle_type __p = nullptr;
  mapping_type __m;
  A __a;

 public:
  static constexpr rank_type rank() noexcept { return X::rank(); }
  static constexpr rank_type rank_dynamic() noexcept { return X::rank_dynamic(); }
  static constexpr unsigned long static_extent(rank_type r) noexcept { return X::static_extent(r); }
  constexpr index_type extent(rank_type r) const noexcept { return __m.extents().extent(r); }
  constexpr mdspan() requires(X::rank_dynamic() > 0) = default;
  template <class... J>
    requires((is_convertible_v<J, index_type> && ...) && (sizeof...(J) == X::rank() || sizeof...(J) == X::rank_dynamic()))
  constexpr explicit mdspan(data_handle_type p, J... js) : __p(p), __m(X(index_type(js)...)) {}
  template <class J, unsigned long N> constexpr mdspan(data_handle_type p, const array<J, N>& e) : __p(p), __m(X(e)) {}
  constexpr mdspan(data_handle_type p, const X& e) : __p(p), __m(e) {}
  constexpr mdspan(data_handle_type p, const mapping_type& m) : __p(p), __m(m) {}
  constexpr mdspan(data_handle_type p, const mapping_type& m, const A& a) : __p(p), __m(m), __a(a) {}
  template <class T2, class X2, class L2, class A2>
    requires is_constructible_v<mapping_type, const typename L2::template mapping<X2>&> && is_constructible_v<A, const A2&>
  constexpr explicit(!is_convertible_v<const typename L2::template mapping<X2>&, mapping_type> || !is_convertible_v<const A2&, A>)
  mdspan(const mdspan<T2, X2, L2, A2>& o) : __p(o.data_handle()), __m(o.mapping()), __a(o.accessor()) {}
  template <class... J> requires(sizeof...(J) == X::rank()) constexpr reference operator[](J... js) const {
    return __a.access(__p, (unsigned long)__m(index_type(js)...));
  }
//@cuda
  template <class... J> requires(__mdspan_call<T*>)
  constexpr auto operator()(J... js) const -> decltype((*this)[js...]) { return (*this)[js...]; }
//@end-cuda
  template <class J> constexpr reference operator[](const array<J, X::rank()>& i) const {
    return __at(i, make_index_sequence<X::rank()>());
  }
  template <class J> constexpr reference operator[](span<J, X::rank()> i) const {
    return __at(i, make_index_sequence<X::rank()>());
  }
  template <class C, unsigned long... K> constexpr reference __at(const C& i, index_sequence<K...>) const {
    return __a.access(__p, (unsigned long)__m(index_type(i[K])...));
  }
  constexpr size_type size() const noexcept { return size_type(__m.extents().__product(0, X::rank())); }
  constexpr bool empty() const noexcept { return size() == 0; }
  constexpr const X& extents() const noexcept { return __m.extents(); }
  constexpr const data_handle_type& data_handle() const noexcept { return __p; }
  constexpr const mapping_type& mapping() const noexcept { return __m; }
  constexpr const A& accessor() const noexcept { return __a; }
  static constexpr bool is_always_unique() { return mapping_type::is_always_unique(); }
  static constexpr bool is_always_exhaustive() { return mapping_type::is_always_exhaustive(); }
  static constexpr bool is_always_strided() { return mapping_type::is_always_strided(); }
  constexpr bool is_unique() const { return __m.is_unique(); }
  constexpr bool is_exhaustive() const { return __m.is_exhaustive(); }
  constexpr bool is_strided() const { return __m.is_strided(); }
  constexpr index_type stride(rank_type r) const { return __m.stride(r); }
};
template <class T, class... J> requires((is_convertible_v<J, unsigned long> && ...) && sizeof...(J) > 0)
explicit mdspan(T*, J...) -> mdspan<T, extents<unsigned long, __ftl_static_ext<J>...>>;
template <class T, class J, unsigned long N> mdspan(T*, const array<J, N>&) -> mdspan<T, dextents<unsigned long, N>>;
template <class T, class I, unsigned long... E> mdspan(T*, const extents<I, E...>&) -> mdspan<T, extents<I, E...>>;
template <class T, class M> mdspan(T*, const M&) -> mdspan<T, typename M::extents_type, typename M::layout_type>;
template <class C> requires(is_array_v<C> && rank_v<C> == 1) mdspan(C&) -> mdspan<remove_all_extents_t<C>, extents<unsigned long, extent_v<C, 0>>>;
template <class P> requires(is_pointer_v<remove_reference_t<P>>) mdspan(P&&) -> mdspan<remove_pointer_t<remove_reference_t<P>>, extents<unsigned long>>;
struct full_extent_t {
  explicit full_extent_t() = default;
};
inline constexpr full_extent_t full_extent{};
template <class O, class E, class S> struct extent_slice {
  using offset_type = O;
  using extent_type = E;
  using stride_type = S;
  __ftl_no_unique_address O offset{};
  __ftl_no_unique_address E extent{};
  __ftl_no_unique_address S stride{};
};
template <class F, class L, class S = integral_constant<unsigned long, 1>> struct range_slice {
  __ftl_no_unique_address F first{};
  __ftl_no_unique_address L last{};
  __ftl_no_unique_address S stride{};
};
template <class E, unsigned long R, class X, class... S> struct __ftl_sub_ext { using type = E; };
template <class I, unsigned long... K, unsigned long R, class X, class S, class... T>
struct __ftl_sub_ext<extents<I, K...>, R, X, S, T...>
    : __ftl_sub_ext<conditional_t<is_convertible_v<S, unsigned long>, extents<I, K...>,
                                  extents<I, K..., is_same_v<S, full_extent_t> ? X::static_extent(R) : dynamic_extent>>,
                    R + 1, X, T...> {};
template <class S> constexpr unsigned long __ftl_sub_first(const S& s) {
  if constexpr (is_convertible_v<S, unsigned long>) return (unsigned long)s;
  else if constexpr (is_same_v<S, full_extent_t>) return 0;
  else if constexpr (requires { s.offset; }) return (unsigned long)s.offset;
  else if constexpr (requires { s.last; }) return (unsigned long)s.first;
  else return (unsigned long)get<0>(s);
}
template <class S> constexpr bool __ftl_sub_unit = !is_convertible_v<S, unsigned long>;
template <class S> requires requires(S s) { s.stride; }
constexpr bool __ftl_sub_unit<S> = __ftl_static_ext<decltype(S::stride)> == 1;
template <class L, class... S> constexpr bool __ftl_sub_keeps(unsigned long rank) {
  constexpr bool right = is_same_v<L, layout_right>;
  const bool full[] = {(is_same_v<S, full_extent_t>)..., false}, unit[] = {__ftl_sub_unit<S>..., false};
  for (unsigned long i = 0; i < rank; ++i) {
    unsigned long r = right ? sizeof...(S) - 1 - i : i;
    if (!(i + 1 < rank ? full[r] : unit[r])) return false;
  }
  return right || is_same_v<L, layout_left>;
}
template <class T, class X, class L, class A, class... S, unsigned long... K>
constexpr auto __ftl_submdspan(const mdspan<T, X, L, A>& m, index_sequence<K...>, const S&... s) {
  using E = typename __ftl_sub_ext<extents<typename X::index_type>, 0, X, S...>::type;
  using I = typename X::index_type;
  array<I, E::rank()> ext{}, str{};
  unsigned long k = 0;
  auto one = [&](unsigned long r, const auto& t) {
    using U = remove_cvref_t<decltype(t)>;
    if constexpr (!is_convertible_v<U, unsigned long>) {
      I n, st = m.stride(r);
      if constexpr (is_same_v<U, full_extent_t>) n = m.extent(r);
      else if constexpr (requires { t.offset; }) n = I(t.extent), st *= n > 1 ? I(t.stride) : 1;
      else if constexpr (requires { t.last; }) {
        I span = I(t.last) - I(t.first);
        n = span > 0 ? 1 + (span - 1) / I(t.stride) : 0, st *= n > 1 ? I(t.stride) : 1;
      }
      else n = I(get<1>(t)) - I(get<0>(t));
      ext[k] = n, str[k++] = st;
    }
  };
  (one(K, s), ...);
  bool past = ((!is_convertible_v<S, unsigned long> && __ftl_sub_first(s) == (unsigned long)m.extent(K)) || ...);
  unsigned long off = past ? (unsigned long)m.mapping().required_span_size() : (unsigned long)m.mapping()(I(__ftl_sub_first(s))...);
  using Acc = typename A::offset_policy;
  if constexpr (__ftl_sub_keeps<L, S...>(E::rank()))
    return mdspan<T, E, L, Acc>(m.accessor().offset(m.data_handle(), off), typename L::template mapping<E>(E(ext)), Acc(m.accessor()));
  else return mdspan<T, E, layout_stride, Acc>(m.accessor().offset(m.data_handle(), off),
                                          typename layout_stride::template mapping<E>(E(ext), str), Acc(m.accessor()));
}
template <class T, class X, class L, class A, class... S> requires(sizeof...(S) == X::rank())
constexpr auto submdspan(const mdspan<T, X, L, A>& m, S... s) {
  return __ftl_submdspan(m, make_index_sequence<sizeof...(S)>(), s...);
}

//@section flat_map flat_set
struct sorted_unique_t {
  explicit sorted_unique_t() = default;
};
inline constexpr sorted_unique_t sorted_unique{};
struct sorted_equivalent_t {
  explicit sorted_equivalent_t() = default;
};
inline constexpr sorted_equivalent_t sorted_equivalent{};
template <class K, class C, class Q> long __ftl_flat_bound(const vector<K>& ks, const C& c, const Q& k, bool upper) {
  if constexpr (__ftl_cheap_cmp<K, C> && is_arithmetic_v<Q>) {
    C cc = c;
    const K* b = ks.data();
    return (upper ? __ftl_bound_flat<true>(b, b + ks.size(), k, cc) : __ftl_bound_flat<false>(b, b + ks.size(), k, cc)) - b;
  } else {
    long lo = 0, hi = (long)ks.size();
    while (lo < hi) {
      long mid = lo + (hi - lo) / 2;
      if (upper ? !c(k, ks[mid]) : c(ks[mid], k)) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
}
template <bool U, class K, class C> bool __ftl_flat_sorted(const vector<K>& ks, const C& c) {
  for (long i = 1, n = (long)ks.size(); i < n; ++i)
    if (U ? !c(ks[i - 1], ks[i]) : c(ks[i], ks[i - 1])) return false;
  return true;
}
template <class K, class C> inline constexpr int __ftl_flat_dir = !is_integral_v<K> || sizeof(K) > 8 ? 0
    : is_same_v<C, less<K>> || is_same_v<C, less<void>> ? 1 : is_same_v<C, greater<K>> || is_same_v<C, greater<void>> ? -1 : 0;
template <bool U, class K, class C> void __ftl_flat_sort(vector<K>& ks, const C& c) {
  if (__ftl_flat_sorted<U>(ks, c)) return;
  K *b = ks.data(), *e = b + ks.size();
  if constexpr (__ftl_flat_dir<K, C> != 0) {
    std::stable_sort(b, e);
    if (__ftl_flat_dir<K, C> < 0) std::reverse(b, e);
  } else {
    std::stable_sort(b, e, [&](const K& x, const K& y) { return c(x, y); });
  }
  if constexpr (U) {
    K* w = b;
    for (K* i = b + 1; i != e; ++i)
      if (c(*w, *i) && ++w != i) *w = static_cast<K&&>(*i);
    ks.erase(ks.begin() + (w + 1 - b), ks.end());
  }
}
template <bool U, class K, class V, class C> void __ftl_flat_sort(vector<K>& ks, vector<V>& vs, const C& c) {
  if (__ftl_flat_sorted<U>(ks, c)) return;
  const long n = (long)ks.size();
  vector<K> ok;
  vector<V> ov;
  ok.reserve((unsigned long)n), ov.reserve((unsigned long)n);
  auto put = [&](K& k, long j) {
    if (U && !ok.empty() && !c(ok.back(), k)) return;
    ok.push_back(static_cast<K&&>(k)), ov.push_back(static_cast<V&&>(vs[j]));
  };
  if constexpr (__ftl_flat_dir<K, C> != 0) {
    K lo = ks[0], hi = ks[0];
    for (long i = 1; i < n; ++i) lo = ks[i] < lo ? ks[i] : lo, hi = hi < ks[i] ? ks[i] : hi;
    const int b = 64 - __builtin_clzl((unsigned long)n);
    if (((unsigned long)hi - (unsigned long)lo) >> (64 - b) == 0) {
      const bool up = __ftl_flat_dir<K, C> > 0;
      const unsigned long base = up ? (unsigned long)lo : (unsigned long)hi;
      vector<unsigned long> t((unsigned long)n);
      for (long i = 0; i < n; ++i) t[i] = (up ? (unsigned long)ks[i] - base : base - (unsigned long)ks[i]) << b | (unsigned long)i;
      std::sort(t.data(), t.data() + n);
      for (long i = 0; i < n; ++i) {
        K k = (K)(up ? base + (t[i] >> b) : base - (t[i] >> b));
        put(k, (long)(t[i] & ((1UL << b) - 1)));
      }
      ks.swap(ok), vs.swap(ov);
      return;
    }
  }
  if constexpr (__ftl_cheap_cmp<K, C>) {
    struct E {
      K k;
      long i;
    };
    vector<E> t;
    t.reserve((unsigned long)n);
    for (long i = 0; i < n; ++i) t.push_back(E{ks[i], i});
    std::stable_sort(t.data(), t.data() + n, [&](const E& x, const E& y) { return c(x.k, y.k); });
    for (E& x : t) put(x.k, x.i);
  } else {
    vector<long> t((unsigned long)n);
    for (long i = 0; i < n; ++i) t[i] = i;
    std::stable_sort(t.data(), t.data() + n, [&](long x, long y) { return c(ks[x], ks[y]); });
    for (long i : t) put(ks[i], i);
  }
  ks.swap(ok), vs.swap(ov);
}
template <bool U, class K, class C, class P> vector<long> __ftl_flat_slots(const vector<K>& ks, vector<K>& add, const C& c, P moved) {
  const long n = (long)ks.size(), m = (long)add.size();
  vector<long> at;
  at.reserve((unsigned long)m);
  long p = 0;
  for (long i = 0; i < m; ++i) {
    auto before = [&](long j) { return U ? c(ks[j], add[i]) : !c(add[i], ks[j]); };
    long h = 1;
    while (p + h <= n && before(p + h - 1)) p += h, h *= 2;
    for (long e = p + h - 1 < n ? p + h - 1 : n; p < e;) {
      long mid = p + (e - p) / 2;
      if (before(mid)) p = mid + 1;
      else e = mid;
    }
    if (U && p < n && !c(add[i], ks[p])) continue;
    long w = (long)at.size();
    if (w != i) add[w] = static_cast<K&&>(add[i]), moved(w, i);
    at.push_back(p);
  }
  return at;
}
template <class T> void __ftl_flat_grow(vector<T>& d, unsigned long m) {
  if (d.size() + m > d.capacity()) d.reserve(d.size() + (d.size() > m ? d.size() : m));
}
template <class T> void __ftl_flat_weave(vector<T>& d, vector<T>& add, const vector<long>& at) {
  const long n = (long)d.size(), m = (long)at.size();
  if constexpr (is_trivially_relocatable_v<T>) {
    T* p = d.data();
    for (long i = m, e = n; i-- > 0; e = at[i]) {
      if (e != at[i]) memmove((void*)(p + at[i] + i + 1), (const void*)(p + at[i]), (unsigned long)(e - at[i]) * sizeof(T));
      __builtin_memcpy((void*)(p + at[i] + i), (const void*)(add.data() + i), sizeof(T));
    }
    ((__ftl_vec*)&d)->n = n + m;
    ((__ftl_vec*)&add)->n = 0;
  } else if (at[0] == n) {
    for (long i = 0; i < m; ++i) d.push_back(static_cast<T&&>(add[i]));
  } else {
    vector<T> t;
    t.reserve((unsigned long)(n + m > 2 * n ? n + m : 2 * n));
    long j = 0;
    for (long i = 0; i < m; ++i) {
      for (; j < at[i]; ++j) t.push_back(static_cast<T&&>(d[j]));
      t.push_back(static_cast<T&&>(add[i]));
    }
    for (; j < n; ++j) t.push_back(static_cast<T&&>(d[j]));
    d.swap(t);
  }
}
template <class It, class S> bool __ftl_flat_few(It f, S l, unsigned long n) {
  if constexpr (requires { (long)(l - f); }) {
    const long k = (long)(l - f);
    return k == 1 || (k <= 8 && (unsigned long)k * n <= 2048);
  } else return false;
}
template <bool U, class K, class C, class It, class S> void __ftl_flat_insert(vector<K>& ks, const C& c, It f, S l) {
  auto take = [&](vector<K>& k) {
    if constexpr (requires { (long)(l - f); }) k.reserve((unsigned long)(l - f));
    for (; f != l; ++f) k.emplace_back(*f);
    __ftl_flat_sort<U>(k, c);
  };
  vector<K> k;
  vector<long> at;
  const bool fresh = ks.empty();
  if (!fresh) {
    take(k);
    at = __ftl_flat_slots<U>(ks, k, c, [](long, long) {});
    if (at.empty()) return;
    k.erase(k.begin() + (long)at.size(), k.end());
    __ftl_flat_grow(ks, at.size());
  }
  try {
    if (fresh) take(ks);
    else __ftl_flat_weave(ks, k, at);
  } catch (...) {
    ks.clear();
    throw;
  }
}
template <bool U, class K, class V, class C, class It, class S>
void __ftl_flat_insert(vector<K>& ks, vector<V>& vs, const C& c, It f, S l) {
  auto take = [&](vector<K>& k, vector<V>& v) {
    if constexpr (requires { (long)(l - f); }) k.reserve((unsigned long)(l - f)), v.reserve((unsigned long)(l - f));
    for (; f != l; ++f) {
      pair<K, V> p(*f);
      k.push_back(static_cast<K&&>(p.first)), v.push_back(static_cast<V&&>(p.second));
    }
    __ftl_flat_sort<U>(k, v, c);
  };
  vector<K> k;
  vector<V> v;
  vector<long> at;
  const bool fresh = ks.empty();
  if (!fresh) {
    take(k, v);
    at = __ftl_flat_slots<U>(ks, k, c, [&](long w, long i) { v[w] = static_cast<V&&>(v[i]); });
    if (at.empty()) return;
    k.erase(k.begin() + (long)at.size(), k.end()), v.erase(v.begin() + (long)at.size(), v.end());
    __ftl_flat_grow(ks, at.size()), __ftl_flat_grow(vs, at.size());
  }
  try {
    if (fresh) take(ks, vs);
    else __ftl_flat_weave(ks, k, at), __ftl_flat_weave(vs, v, at);
  } catch (...) {
    ks.clear(), vs.clear();
    throw;
  }
}
template <class K, class V, class X> void __ftl_flat_put(vector<K>& ks, vector<V>& vs, long i, X&& k, V&& v) {
  const unsigned long n = vs.size();
  try {
    if (i == (long)n) ks.push_back(static_cast<X&&>(k));
    else ks.insert(ks.begin() + i, static_cast<X&&>(k));
    if (i == (long)n) vs.push_back(static_cast<V&&>(v));
    else vs.insert(vs.begin() + i, static_cast<V&&>(v));
  } catch (...) {
    if (is_nothrow_move_assignable_v<K> && is_nothrow_move_constructible_v<K> && ks.size() > n && vs.size() == n) ks.erase(ks.begin() + i);
    else if (ks.size() != n || vs.size() != n || !is_nothrow_move_constructible_v<K> || !is_nothrow_move_constructible_v<V>
             || !is_nothrow_move_assignable_v<K> || !is_nothrow_move_assignable_v<V>)
      ks.clear(), vs.clear();
    throw;
  }
}
template <class K, class C, class Q> decltype(auto) __ftl_flat_key(const Q& q) {
  if constexpr (requires { typename C::is_transparent; } || is_convertible_v<const Q*, const K*> || !is_convertible_v<const Q&, K>) return (q);
  else return static_cast<K>(q);
}
template <class K, class V, class C = less<K>> class flat_map {
 public:
  using key_type = K;
  using mapped_type = V;
  using value_type = pair<K, V>;
  using key_compare = C;
  using reference = pair<const K&, V&>;
  using const_reference = pair<const K&, const V&>;
  using size_type = unsigned long;
  using difference_type = long;
  using key_container_type = vector<K>;
  using mapped_container_type = vector<V>;
  struct containers {
    vector<K> keys;
    vector<V> values;
  };
  struct value_compare {
    C __c;
    bool operator()(const_reference a, const_reference b) const { return __c(a.first, b.first); }
  };
  template <bool Const> struct __iter {
    using M = conditional_t<Const, const flat_map, flat_map>;
    using iterator_category = random_access_iterator_tag;
    using value_type = pair<K, V>;
    using difference_type = long;
    using reference = conditional_t<Const, pair<const K&, const V&>, pair<const K&, V&>>;
    struct pointer {
      reference __r;
      const reference* operator->() const { return &__r; }
    };
    M* __m = nullptr;
    long __i = 0;
    __iter() = default;
    __iter(M* m, long i) : __m(m), __i(i) {}
    template <bool C2> requires(Const && !C2) __iter(const __iter<C2>& o) : __m(o.__m), __i(o.__i) {}
    reference operator*() const { return reference(__m->__c.keys[__i], __m->__c.values[__i]); }
    pointer operator->() const { return pointer{**this}; }
    reference operator[](long n) const { return *(*this + n); }
    __iter& operator++() { ++__i; return *this; }
    __iter operator++(int) { __iter t = *this; ++__i; return t; }
    __iter& operator--() { --__i; return *this; }
    __iter operator--(int) { __iter t = *this; --__i; return t; }
    __iter& operator+=(long n) { __i += n; return *this; }
    __iter& operator-=(long n) { __i -= n; return *this; }
    friend __iter operator+(__iter a, long n) { return a += n; }
    friend __iter operator+(long n, __iter a) { return a += n; }
    friend __iter operator-(__iter a, long n) { return a -= n; }
    friend long operator-(const __iter& a, const __iter& b) { return a.__i - b.__i; }
    friend bool operator==(const __iter& a, const __iter& b) { return a.__i == b.__i; }
    friend auto operator<=>(const __iter& a, const __iter& b) { return a.__i <=> b.__i; }
  };
  using iterator = __iter<false>;
  using const_iterator = __iter<true>;
  using reverse_iterator = std::reverse_iterator<iterator>;
  using const_reverse_iterator = std::reverse_iterator<const_iterator>;
  containers __c;
  C __cmp;

  template <bool U = true> void __sort_unique() { __ftl_flat_sort<U>(__c.keys, __c.values, __cmp); }

 public:
  flat_map() = default;
  explicit flat_map(const C& c) : __cmp(c) {}
  flat_map(vector<K> keys, vector<V> values, const C& c = C()) : __cmp(c) {
    __c.keys = static_cast<vector<K>&&>(keys);
    __c.values = static_cast<vector<V>&&>(values);
    __sort_unique();
  }
  flat_map(sorted_unique_t, vector<K> keys, vector<V> values, const C& c = C()) : __cmp(c) {
    __c.keys = static_cast<vector<K>&&>(keys);
    __c.values = static_cast<vector<V>&&>(values);
  }
  template <class It> flat_map(It first, It last, const C& c = C()) : __cmp(c) { insert(first, last); }
  flat_map(initializer_list<pair<K, V>> il, const C& c = C()) : __cmp(c) { insert(il.begin(), il.end()); }
  flat_map(sorted_unique_t, initializer_list<pair<K, V>> il, const C& c = C()) : __cmp(c) {
    for (const auto& p : il) __c.keys.push_back(p.first), __c.values.push_back(p.second);
  }
  flat_map& operator=(initializer_list<pair<K, V>> il) {
    clear();
    insert(il.begin(), il.end());
    return *this;
  }
  iterator begin() noexcept { return iterator(this, 0); }
  iterator end() noexcept { return iterator(this, (long)__c.keys.size()); }
  const_iterator begin() const noexcept { return const_iterator(this, 0); }
  const_iterator end() const noexcept { return const_iterator(this, (long)__c.keys.size()); }
  const_iterator cbegin() const noexcept { return begin(); }
  const_iterator cend() const noexcept { return end(); }
  reverse_iterator rbegin() noexcept { return reverse_iterator(end()); }
  reverse_iterator rend() noexcept { return reverse_iterator(begin()); }
  const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
  const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
  bool empty() const noexcept { return __c.keys.empty(); }
  size_type size() const noexcept { return __c.keys.size(); }
  size_type max_size() const noexcept { return __c.keys.max_size(); }
  const vector<K>& keys() const noexcept { return __c.keys; }
  const vector<V>& values() const noexcept { return __c.values; }
  key_compare key_comp() const { return __cmp; }
  containers extract() && {
    containers out = static_cast<containers&&>(__c);
    __c.keys.clear();
    __c.values.clear();
    return out;
  }
  void replace(vector<K>&& keys, vector<V>&& values) {
    __c.keys = static_cast<vector<K>&&>(keys);
    __c.values = static_cast<vector<V>&&>(values);
  }
  void clear() noexcept {
    __c.keys.clear();
    __c.values.clear();
  }
  void swap(flat_map& o) noexcept(is_nothrow_swappable_v<C>) { __ftl_adl_swap(__cmp, o.__cmp), __c.keys.swap(o.__c.keys), __c.values.swap(o.__c.values); }
  template <class Q> iterator lower_bound(const Q& k) { return iterator(this, __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), false)); }
  template <class Q> const_iterator lower_bound(const Q& k) const { return const_iterator(this, __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), false)); }
  template <class Q> iterator upper_bound(const Q& k) { return iterator(this, __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), true)); }
  template <class Q> const_iterator upper_bound(const Q& k) const { return const_iterator(this, __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), true)); }
  template <class Q> pair<iterator, iterator> equal_range(const Q& k) { return {lower_bound(k), upper_bound(k)}; }
  template <class Q> pair<const_iterator, const_iterator> equal_range(const Q& k) const { return {lower_bound(k), upper_bound(k)}; }
  template <class Q> iterator find(const Q& k) {
    const auto& q = __ftl_flat_key<K, C>(k);
    long i = __ftl_flat_bound(__c.keys, __cmp, q, false);
    return i < (long)__c.keys.size() && !__cmp(q, __c.keys[i]) ? iterator(this, i) : end();
  }
  template <class Q> const_iterator find(const Q& k) const {
    const auto& q = __ftl_flat_key<K, C>(k);
    long i = __ftl_flat_bound(__c.keys, __cmp, q, false);
    return i < (long)__c.keys.size() && !__cmp(q, __c.keys[i]) ? const_iterator(this, i) : end();
  }
  template <class Q> bool contains(const Q& k) const { return find(k) != end(); }
  template <class Q> size_type count(const Q& k) const {
    if constexpr (is_same_v<Q, K> || !requires { typename C::is_transparent; }) return contains(k) ? 1 : 0;
    else return __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), true) - __ftl_flat_bound(__c.keys, __cmp, __ftl_flat_key<K, C>(k), false);
  }
  template <class X, class... A> pair<iterator, bool> __try_emplace(X&& k, A&&... a) {
    const long n = (long)__c.keys.size();
    long i = n;
    if (n && !__cmp(__c.keys[n - 1], k)) {
      i = __ftl_flat_bound(__c.keys, __cmp, k, false);
      if (!__cmp(k, __c.keys[i])) return {iterator(this, i), false};
    }
    __ftl_flat_put(__c.keys, __c.values, i, static_cast<X&&>(k), V(static_cast<A&&>(a)...));
    return {iterator(this, i), true};
  }
  template <class... A> pair<iterator, bool> try_emplace(const K& k, A&&... a) { return __try_emplace(k, static_cast<A&&>(a)...); }
  template <class... A> pair<iterator, bool> try_emplace(K&& k, A&&... a) { return __try_emplace(static_cast<K&&>(k), static_cast<A&&>(a)...); }
  template <class X, class M> pair<iterator, bool> __insert_or_assign(X&& k, M&& m) {
    auto r = try_emplace(static_cast<X&&>(k), static_cast<M&&>(m));
    if (!r.second) __c.values[r.first.__i] = static_cast<M&&>(m);
    return r;
  }
  template <class M> pair<iterator, bool> insert_or_assign(const K& k, M&& m) { return __insert_or_assign(k, static_cast<M&&>(m)); }
  pair<iterator, bool> insert(const pair<K, V>& p) { return try_emplace(p.first, p.second); }
  pair<iterator, bool> insert(pair<K, V>&& p) { return try_emplace(static_cast<K&&>(p.first), static_cast<V&&>(p.second)); }
  template <class It> void insert(It first, It last) {
    if (!__ftl_flat_few(first, last, size())) return __ftl_flat_insert<true>(__c.keys, __c.values, __cmp, first, last);
    for (; first != last; ++first) insert(pair<K, V>(*first));
  }
  void insert(initializer_list<pair<K, V>> il) { insert(il.begin(), il.end()); }
  template <class It> void insert(sorted_unique_t, It first, It last) { insert(first, last); }
  void insert(sorted_unique_t, initializer_list<pair<K, V>> il) { insert(il.begin(), il.end()); }
  template <class R> void insert_range(R&& r) {
    if (!__ftl_flat_few(__ftl_rb(r), __ftl_re(r), size())) return __ftl_flat_insert<true>(__c.keys, __c.values, __cmp, __ftl_rb(r), __ftl_re(r));
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) insert(pair<K, V>(*i));
  }
  template <class R> flat_map(from_range_t, R&& r, const C& c = C()) : __cmp(c) { insert_range(r); }
  iterator insert(const_iterator, const pair<K, V>& p) { return insert(p).first; }
  iterator insert(const_iterator, pair<K, V>&& p) { return insert(static_cast<pair<K, V>&&>(p)).first; }
  template <class... A> iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...).first; }
  template <class... A> iterator try_emplace(const_iterator, const K& k, A&&... a) { return try_emplace(k, static_cast<A&&>(a)...).first; }
  template <class... A> iterator try_emplace(const_iterator, K&& k, A&&... a) {
    return try_emplace(static_cast<K&&>(k), static_cast<A&&>(a)...).first;
  }
  template <class M> pair<iterator, bool> insert_or_assign(K&& k, M&& m) { return __insert_or_assign(static_cast<K&&>(k), static_cast<M&&>(m)); }
  template <class M> iterator insert_or_assign(const_iterator, const K& k, M&& m) { return insert_or_assign(k, static_cast<M&&>(m)).first; }
  template <class M> iterator insert_or_assign(const_iterator, K&& k, M&& m) {
    return insert_or_assign(static_cast<K&&>(k), static_cast<M&&>(m)).first;
  }
  value_compare value_comp() const { return value_compare{__cmp}; }
  template <class... A> pair<iterator, bool> emplace(A&&... a) { return insert(pair<K, V>(static_cast<A&&>(a)...)); }
  V& operator[](const K& k) { return __c.values[try_emplace(k).first.__i]; }
  V& operator[](K&& k) { return __c.values[try_emplace(static_cast<K&&>(k)).first.__i]; }
  template <class Q> V& at(const Q& k) {
    auto it = find(k);
    if (it == end()) throw out_of_range("flat_map::at");
    return __c.values[it.__i];
  }
  template <class Q> const V& at(const Q& k) const {
    auto it = find(k);
    if (it == end()) throw out_of_range("flat_map::at");
    return __c.values[it.__i];
  }
  template <class F> void __together(F change) {
    if constexpr (is_nothrow_move_assignable_v<K> && is_nothrow_move_assignable_v<V>) change();
    else try {
        change();
      } catch (...) {
        clear();
        throw;
      }
  }
  iterator erase(const_iterator pos) {
    __together([&] {
      __c.keys.erase(__c.keys.begin() + pos.__i);
      __c.values.erase(__c.values.begin() + pos.__i);
    });
    return iterator(this, pos.__i);
  }
  iterator erase(iterator pos) { return erase(const_iterator(pos)); }
  iterator erase(const_iterator first, const_iterator last) {
    __together([&] {
      __c.keys.erase(__c.keys.begin() + first.__i, __c.keys.begin() + last.__i);
      __c.values.erase(__c.values.begin() + first.__i, __c.values.begin() + last.__i);
    });
    return iterator(this, first.__i);
  }
  size_type erase(const K& k) {
    auto it = find(k);
    if (it == end()) return 0;
    erase(it);
    return 1;
  }
  friend bool operator==(const flat_map& a, const flat_map& b) { return a.__c.keys == b.__c.keys && a.__c.values == b.__c.values; }
  friend auto operator<=>(const flat_map& a, const flat_map& b) {
    return lexicographical_compare_three_way(a.begin(), a.end(), b.begin(), b.end());
  }
  template <class P> size_type __erase_if(P pred) {
    const long n = (long)__c.keys.size();
    long w = 0, i = 0;
    auto keep = [&] {
      if (w != i) __c.keys[w] = static_cast<K&&>(__c.keys[i]), __c.values[w] = static_cast<V&&>(__c.values[i]);
      ++w;
    };
    auto cut = [&] {
      __c.keys.erase(__c.keys.begin() + w, __c.keys.end());
      __c.values.erase(__c.values.begin() + w, __c.values.end());
    };
    try {
      for (; i < n; ++i)
        if (!pred(const_reference(__c.keys[i], __c.values[i]))) keep();
    } catch (...) {
      if constexpr (is_nothrow_move_assignable_v<K> && is_nothrow_move_assignable_v<V>) {
        for (; i < n; ++i) keep();
        cut();
      } else {
        clear();
      }
      throw;
    }
    cut();
    return (size_type)(n - w);
  }
};
template <class K, class C = less<K>> class flat_set {
 public:
  using key_type = K;
  using value_type = K;
  using key_compare = C;
  using value_compare = C;
  using reference = K&;
  using const_reference = const K&;
  using size_type = unsigned long;
  using difference_type = long;
  using container_type = vector<K>;
  using iterator = typename vector<K>::const_iterator;
  using const_iterator = typename vector<K>::const_iterator;
  using reverse_iterator = std::reverse_iterator<const_iterator>;
  using const_reverse_iterator = std::reverse_iterator<const_iterator>;
  vector<K> __k;
  C __cmp;

  void __sort_unique() { __ftl_flat_sort<true>(__k, __cmp); }

 public:
  flat_set() = default;
  explicit flat_set(const C& c) : __cmp(c) {}
  explicit flat_set(vector<K> k, const C& c = C()) : __k(static_cast<vector<K>&&>(k)), __cmp(c) { __sort_unique(); }
  flat_set(sorted_unique_t, vector<K> k, const C& c = C()) : __k(static_cast<vector<K>&&>(k)), __cmp(c) {}
  template <class It> flat_set(It first, It last, const C& c = C()) : __cmp(c) {
    for (; first != last; ++first) __k.push_back(*first);
    __sort_unique();
  }
  flat_set(initializer_list<K> il, const C& c = C()) : __cmp(c) {
    for (const K& x : il) __k.push_back(x);
    __sort_unique();
  }
  flat_set& operator=(initializer_list<K> il) {
    __k.clear();
    for (const K& x : il) __k.push_back(x);
    __sort_unique();
    return *this;
  }
  const_iterator begin() const noexcept { return __k.begin(); }
  const_iterator end() const noexcept { return __k.end(); }
  const_iterator cbegin() const noexcept { return __k.begin(); }
  const_iterator cend() const noexcept { return __k.end(); }
  const_reverse_iterator rbegin() const noexcept { return const_reverse_iterator(end()); }
  const_reverse_iterator rend() const noexcept { return const_reverse_iterator(begin()); }
  bool empty() const noexcept { return __k.empty(); }
  size_type size() const noexcept { return __k.size(); }
  size_type max_size() const noexcept { return __k.max_size(); }
  key_compare key_comp() const { return __cmp; }
  value_compare value_comp() const { return __cmp; }
  vector<K> extract() && {
    vector<K> out = static_cast<vector<K>&&>(__k);
    __k.clear();
    return out;
  }
  void replace(vector<K>&& k) { __k = static_cast<vector<K>&&>(k); }
  void clear() noexcept { __k.clear(); }
  void swap(flat_set& o) noexcept(is_nothrow_swappable_v<C>) { __ftl_adl_swap(__cmp, o.__cmp), __k.swap(o.__k); }
  template <class Q> const_iterator lower_bound(const Q& k) const { return __k.begin() + __ftl_flat_bound(__k, __cmp, __ftl_flat_key<K, C>(k), false); }
  template <class Q> const_iterator upper_bound(const Q& k) const { return __k.begin() + __ftl_flat_bound(__k, __cmp, __ftl_flat_key<K, C>(k), true); }
  template <class Q> pair<const_iterator, const_iterator> equal_range(const Q& k) const { return {lower_bound(k), upper_bound(k)}; }
  template <class Q> const_iterator find(const Q& k) const {
    const auto& q = __ftl_flat_key<K, C>(k);
    long i = __ftl_flat_bound(__k, __cmp, q, false);
    return i < (long)__k.size() && !__cmp(q, __k[i]) ? __k.begin() + i : __k.end();
  }
  template <class Q> bool contains(const Q& k) const { return find(k) != end(); }
  template <class Q> size_type count(const Q& k) const {
    if constexpr (is_same_v<Q, K> || !requires { typename C::is_transparent; }) return contains(k) ? 1 : 0;
    else return __ftl_flat_bound(__k, __cmp, __ftl_flat_key<K, C>(k), true) - __ftl_flat_bound(__k, __cmp, __ftl_flat_key<K, C>(k), false);
  }
  template <class X> pair<const_iterator, bool> __insert(X&& x) {
    if constexpr (is_nothrow_move_constructible_v<K> && is_nothrow_move_assignable_v<K>) return __insert_at(static_cast<X&&>(x));
    else try {
        return __insert_at(static_cast<X&&>(x));
      } catch (...) {
        __k.clear();
        throw;
      }
  }
  template <class X> pair<const_iterator, bool> __insert_at(X&& x) {
    const long n = (long)__k.size();
    if (!n || __cmp(__k[n - 1], x)) {
      __k.push_back(static_cast<X&&>(x));
      return {__k.begin() + n, true};
    }
    long i = __ftl_flat_bound(__k, __cmp, x, false);
    if (!__cmp(x, __k[i])) return {__k.begin() + i, false};
    __k.insert(__k.begin() + i, static_cast<X&&>(x));
    return {__k.begin() + i, true};
  }
  pair<const_iterator, bool> insert(const K& x) { return __insert(x); }
  pair<const_iterator, bool> insert(K&& x) { return __insert(static_cast<K&&>(x)); }
  template <class It> void insert(It first, It last) {
    if (!__ftl_flat_few(first, last, size())) return __ftl_flat_insert<true>(__k, __cmp, first, last);
    for (; first != last; ++first) insert(K(*first));
  }
  void insert(initializer_list<K> il) { insert(il.begin(), il.end()); }
  template <class It> void insert(sorted_unique_t, It first, It last) { insert(first, last); }
  void insert(sorted_unique_t, initializer_list<K> il) { insert(il.begin(), il.end()); }
  flat_set(sorted_unique_t, initializer_list<K> il, const C& c = C()) : __cmp(c) {
    for (const K& x : il) __k.push_back(x);
  }
  template <class R> void insert_range(R&& r) {
    if (!__ftl_flat_few(__ftl_rb(r), __ftl_re(r), size())) return __ftl_flat_insert<true>(__k, __cmp, __ftl_rb(r), __ftl_re(r));
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) insert(K(*i));
  }
  template <class R> flat_set(from_range_t, R&& r, const C& c = C()) : __cmp(c) { insert_range(r); }
  const_iterator insert(const_iterator, const K& x) { return insert(x).first; }
  const_iterator insert(const_iterator, K&& x) { return insert(static_cast<K&&>(x)).first; }
  template <class... A> const_iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...).first; }
  template <class... A> pair<const_iterator, bool> emplace(A&&... a) { return insert(K(static_cast<A&&>(a)...)); }
  const_iterator erase(const_iterator pos) {
    long i = pos - __k.begin();
    __k.erase(__k.begin() + i);
    return __k.begin() + i;
  }
  const_iterator erase(const_iterator first, const_iterator last) {
    long i = first - __k.begin(), j = last - __k.begin();
    __k.erase(__k.begin() + i, __k.begin() + j);
    return __k.begin() + i;
  }
  size_type erase(const K& x) {
    auto it = find(x);
    if (it == end()) return 0;
    erase(it);
    return 1;
  }
  friend bool operator==(const flat_set& a, const flat_set& b) { return a.__k == b.__k; }
  friend auto operator<=>(const flat_set& a, const flat_set& b) {
    return lexicographical_compare_three_way(a.__k.begin(), a.__k.end(), b.__k.begin(), b.__k.end());
  }
  template <class P> size_type __erase_if(P pred) {
    const long n = (long)__k.size();
    long w = 0, i = 0;
    auto keep = [&] {
      if (w != i) __k[w] = static_cast<K&&>(__k[i]);
      ++w;
    };
    try {
      for (; i < n; ++i)
        if (!pred(static_cast<const K&>(__k[i]))) keep();
    } catch (...) {
      if constexpr (is_nothrow_move_assignable_v<K>) {
        for (; i < n; ++i) keep();
        __k.erase(__k.begin() + w, __k.end());
      } else {
        __k.clear();
      }
      throw;
    }
    __k.erase(__k.begin() + w, __k.end());
    return (size_type)(n - w);
  }
};
template <class K, class V, class C = less<K>> class flat_multimap : public flat_map<K, V, C> {
  using B = flat_map<K, V, C>;
  void __sort() { this->template __sort_unique<false>(); }
 public:
  using iterator = typename B::iterator;
  using const_iterator = typename B::const_iterator;
  using size_type = unsigned long;
  flat_multimap() = default;
  explicit flat_multimap(const C& c) : B(c) {}
  flat_multimap(vector<K> keys, vector<V> values, const C& c = C()) : B(c) {
    this->__c.keys = static_cast<vector<K>&&>(keys);
    this->__c.values = static_cast<vector<V>&&>(values);
    __sort();
  }
  flat_multimap(sorted_equivalent_t, vector<K> keys, vector<V> values, const C& c = C()) : B(c) {
    this->__c.keys = static_cast<vector<K>&&>(keys);
    this->__c.values = static_cast<vector<V>&&>(values);
  }
  template <class It> flat_multimap(It first, It last, const C& c = C()) : B(c) { insert(first, last); }
  flat_multimap(initializer_list<pair<K, V>> il, const C& c = C()) : B(c) { insert(il.begin(), il.end()); }
  flat_multimap(sorted_equivalent_t, initializer_list<pair<K, V>> il, const C& c = C()) : B(c) {
    for (const auto& p : il) this->__c.keys.push_back(p.first), this->__c.values.push_back(p.second);
  }
  template <class R> flat_multimap(from_range_t, R&& r, const C& c = C()) : B(c) { insert_range(r); }
  flat_multimap& operator=(initializer_list<pair<K, V>> il) {
    this->clear();
    insert(il.begin(), il.end());
    return *this;
  }
  iterator insert(const pair<K, V>& p) {
    return insert(pair<K, V>(p));
  }
  iterator insert(pair<K, V>&& p) {
    const long n = (long)this->__c.keys.size();
    long i = n && this->__cmp(p.first, this->__c.keys[n - 1]) ? __ftl_flat_bound(this->__c.keys, this->__cmp, p.first, true) : n;
    __ftl_flat_put(this->__c.keys, this->__c.values, i, static_cast<K&&>(p.first), static_cast<V&&>(p.second));
    return iterator(this, i);
  }
  iterator insert(const_iterator, const pair<K, V>& p) { return insert(p); }
  iterator insert(const_iterator, pair<K, V>&& p) { return insert(static_cast<pair<K, V>&&>(p)); }
  template <class It> void insert(It first, It last) {
    if (!__ftl_flat_few(first, last, this->size())) return __ftl_flat_insert<false>(this->__c.keys, this->__c.values, this->__cmp, first, last);
    for (; first != last; ++first) insert(pair<K, V>(*first));
  }
  template <class It> void insert(sorted_equivalent_t, It first, It last) { insert(first, last); }
  void insert(initializer_list<pair<K, V>> il) { insert(il.begin(), il.end()); }
  void insert(sorted_equivalent_t, initializer_list<pair<K, V>> il) { insert(il.begin(), il.end()); }
  template <class R> void insert_range(R&& r) {
    if (!__ftl_flat_few(__ftl_rb(r), __ftl_re(r), this->size())) return __ftl_flat_insert<false>(this->__c.keys, this->__c.values, this->__cmp, __ftl_rb(r), __ftl_re(r));
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) insert(pair<K, V>(*i));
  }
  template <class... A> iterator emplace(A&&... a) { return insert(pair<K, V>(static_cast<A&&>(a)...)); }
  template <class... A> iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...); }
  template <class Q> size_type count(const Q& k) const {
    return __ftl_flat_bound(this->__c.keys, this->__cmp, __ftl_flat_key<K, C>(k), true) - __ftl_flat_bound(this->__c.keys, this->__cmp, __ftl_flat_key<K, C>(k), false);
  }
  using B::erase;
  size_type erase(const K& k) {
    long i = __ftl_flat_bound(this->__c.keys, this->__cmp, k, false), j = __ftl_flat_bound(this->__c.keys, this->__cmp, k, true);
    B::erase(const_iterator(this, i), const_iterator(this, j));
    return (size_type)(j - i);
  }
  void swap(flat_multimap& o) noexcept { B::swap(o); }
};
template <class K, class C = less<K>> class flat_multiset : public flat_set<K, C> {
  using B = flat_set<K, C>;
  void __sort() { __ftl_flat_sort<false>(this->__k, this->__cmp); }
 public:
  using iterator = typename B::iterator;
  using const_iterator = typename B::const_iterator;
  using size_type = unsigned long;
  flat_multiset() = default;
  explicit flat_multiset(const C& c) : B(c) {}
  explicit flat_multiset(vector<K> k, const C& c = C()) : B(sorted_unique, static_cast<vector<K>&&>(k), c) { __sort(); }
  flat_multiset(sorted_equivalent_t, vector<K> k, const C& c = C()) : B(sorted_unique, static_cast<vector<K>&&>(k), c) {}
  template <class It> flat_multiset(It first, It last, const C& c = C()) : B(c) {
    for (; first != last; ++first) this->__k.push_back(*first);
    __sort();
  }
  flat_multiset(initializer_list<K> il, const C& c = C()) : B(c) {
    for (const K& x : il) this->__k.push_back(x);
    __sort();
  }
  flat_multiset(sorted_equivalent_t, initializer_list<K> il, const C& c = C()) : B(c) {
    for (const K& x : il) this->__k.push_back(x);
  }
  template <class R> flat_multiset(from_range_t, R&& r, const C& c = C()) : B(c) { insert_range(r); }
  flat_multiset& operator=(initializer_list<K> il) {
    this->clear();
    insert(il.begin(), il.end());
    return *this;
  }
  const_iterator insert(const K& x) {
    long i = __ftl_flat_bound(this->__k, this->__cmp, x, true);
    this->__k.insert(this->__k.begin() + i, x);
    return this->__k.begin() + i;
  }
  const_iterator insert(K&& x) {
    long i = __ftl_flat_bound(this->__k, this->__cmp, x, true);
    this->__k.insert(this->__k.begin() + i, static_cast<K&&>(x));
    return this->__k.begin() + i;
  }
  const_iterator insert(const_iterator, const K& x) { return insert(x); }
  const_iterator insert(const_iterator, K&& x) { return insert(static_cast<K&&>(x)); }
  template <class It> void insert(It first, It last) {
    if (!__ftl_flat_few(first, last, this->size())) return __ftl_flat_insert<false>(this->__k, this->__cmp, first, last);
    for (; first != last; ++first) insert(K(*first));
  }
  template <class It> void insert(sorted_equivalent_t, It first, It last) { insert(first, last); }
  void insert(initializer_list<K> il) { insert(il.begin(), il.end()); }
  void insert(sorted_equivalent_t, initializer_list<K> il) { insert(il.begin(), il.end()); }
  template <class R> void insert_range(R&& r) {
    if (!__ftl_flat_few(__ftl_rb(r), __ftl_re(r), this->size())) return __ftl_flat_insert<false>(this->__k, this->__cmp, __ftl_rb(r), __ftl_re(r));
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) insert(K(*i));
  }
  template <class... A> const_iterator emplace(A&&... a) { return insert(K(static_cast<A&&>(a)...)); }
  template <class... A> const_iterator emplace_hint(const_iterator, A&&... a) { return emplace(static_cast<A&&>(a)...); }
  template <class Q> size_type count(const Q& k) const {
    return __ftl_flat_bound(this->__k, this->__cmp, __ftl_flat_key<K, C>(k), true) - __ftl_flat_bound(this->__k, this->__cmp, __ftl_flat_key<K, C>(k), false);
  }
  using B::erase;
  size_type erase(const K& x) {
    long i = __ftl_flat_bound(this->__k, this->__cmp, x, false), j = __ftl_flat_bound(this->__k, this->__cmp, x, true);
    this->__k.erase(this->__k.begin() + i, this->__k.begin() + j);
    return (size_type)(j - i);
  }
  void swap(flat_multiset& o) noexcept { B::swap(o); }
};
template <class K, class V, class C, class P> unsigned long erase_if(flat_map<K, V, C>& m, P pred) { return m.__erase_if(pred); }
template <class K, class V, class C, class P> unsigned long erase_if(flat_multimap<K, V, C>& m, P pred) { return m.__erase_if(pred); }
template <class K, class C, class P> unsigned long erase_if(flat_multiset<K, C>& s, P pred) { return s.__erase_if(pred); }
template <class K, class C, class P> unsigned long erase_if(flat_set<K, C>& s, P pred) { return s.__erase_if(pred); }
#define __FTL_FLAT_GUIDES(M, S)                                                                                         \
template <class It> requires(input_iterator<It>) S(It, It) -> S<iter_value_t<It>>;                                      \
template <class It> requires(input_iterator<It>)                                                                        \
M(It, It) -> M<remove_const_t<typename iter_value_t<It>::first_type>, typename iter_value_t<It>::second_type>;          \
template <class It, class C> requires(input_iterator<It> && !__ftl_alloc_like<C>) S(It, It, C) -> S<iter_value_t<It>, C>; \
template <class It, class C> requires(input_iterator<It> && !__ftl_alloc_like<C>)                                       \
M(It, It, C) -> M<remove_const_t<typename iter_value_t<It>::first_type>, typename iter_value_t<It>::second_type, C>;    \
template <class R> S(from_range_t, R&&) -> S<__ftl_rv_t<R>>;                                                            \
template <class R, class C> requires(!__ftl_alloc_like<C>) S(from_range_t, R&&, C) -> S<__ftl_rv_t<R>, C>;              \
template <class R> requires requires(R& r) { begin(r); end(r); } M(from_range_t, R&&) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>>; \
template <class R, class C> requires(!__ftl_alloc_like<C>) M(from_range_t, R&&, C) -> M<__ftl_rk_t<R>, __ftl_rm_t<R>, C>; \
template <class K, class V> M(initializer_list<pair<K, V>>) -> M<K, V>;                                                 \
template <class K> S(initializer_list<K>) -> S<K>;                                                                     \
template <class K, class V, class C> requires(!__ftl_alloc_like<C>) M(initializer_list<pair<K, V>>, C) -> M<K, V, C>;
__FTL_FLAT_GUIDES(flat_map, flat_set)
__FTL_FLAT_GUIDES(flat_multimap, flat_multiset)
#undef __FTL_FLAT_GUIDES
//@section inplace_vector
template <class T> void __ftl_iv_reverse(T* a, T* b) {
  while (a < --b) {
    T t(static_cast<T&&>(*a));
    *a++ = static_cast<T&&>(*b);
    *b = static_cast<T&&>(t);
  }
}
template <class I, class S> unsigned long __ftl_iv_count(I b, S e) {
  if constexpr (requires { e - b; }) return e - b;
  else {
    unsigned long n = 0;
    for (; b != e; ++b) ++n;
    return n;
  }
}
template <class T> constexpr bool __ftl_iv_triv = is_trivially_copy_constructible_v<T> && is_trivially_move_constructible_v<T>
    && is_trivially_copy_assignable_v<T> && is_trivially_move_assignable_v<T> && is_trivially_destructible_v<T>;
template <class T, unsigned long N> class inplace_vector {
  using __ftl_lazy_members = void;
  union {
    T __e[N ? N : 1];
  };
  conditional_t<N <= 255, unsigned char, conditional_t<N <= 65535, unsigned short, conditional_t<N <= 4294967295u, unsigned, unsigned long>>> __n = 0;
  T* __rotate(unsigned long at, unsigned long from) {
    __ftl_iv_reverse(__e + at, __e + from), __ftl_iv_reverse(__e + from, __e + __n), __ftl_iv_reverse(__e + at, __e + __n);
    return __e + at;
  }
  template <class F> void __append_all(F append) {
    unsigned long from = __n;
    try {
      append();
    } catch (...) {
      while (__n > from) pop_back();
      throw;
    }
  }
  template <class F> T* __insert(const T* pos, F append) {
    unsigned long at = pos - __e, from = __n;
    __append_all(append);
    return __rotate(at, from);
  }
 public:
  using value_type = T;
  using size_type = unsigned long;
  using difference_type = long;
  using reference = T&;
  using const_reference = const T&;
  using pointer = T*;
  using const_pointer = const T*;
  using iterator = T*;
  using const_iterator = const T*;
  using reverse_iterator = __ftl_rev<T>;
  using const_reverse_iterator = __ftl_rev<const T>;
  inplace_vector() noexcept {}
  explicit inplace_vector(size_type n) : inplace_vector() { resize(n); }
  inplace_vector(size_type n, const T& v) : inplace_vector() { assign(n, v); }
  template <class I> requires(!is_integral_v<I>) inplace_vector(I f, I l) : inplace_vector() { assign(f, l); }
  template <class R> inplace_vector(from_range_t, R&& r) : inplace_vector() { append_range(r); }
  inplace_vector(initializer_list<T> il) : inplace_vector() { assign(il.begin(), il.end()); }
  inplace_vector(const inplace_vector&) requires __ftl_iv_triv<T> = default;
  inplace_vector(const inplace_vector& o) requires(!__ftl_iv_triv<T>) : inplace_vector() {
    for (const T& x : o) unchecked_emplace_back(x);
  }
  inplace_vector(inplace_vector&&) requires __ftl_iv_triv<T> = default;
  inplace_vector(inplace_vector&& o) noexcept(is_nothrow_move_constructible_v<T>) requires(!__ftl_iv_triv<T>) : inplace_vector() {
    for (T& x : o) unchecked_emplace_back(static_cast<T&&>(x));
  }
  ~inplace_vector() requires is_trivially_destructible_v<T> = default;
  ~inplace_vector() requires(!is_trivially_destructible_v<T>) { clear(); }
  inplace_vector& operator=(const inplace_vector&) requires __ftl_iv_triv<T> = default;
  inplace_vector& operator=(inplace_vector&&) requires __ftl_iv_triv<T> = default;
  inplace_vector& operator=(const inplace_vector& o) requires(!__ftl_iv_triv<T>) {
    if (this != &o) assign(o.begin(), o.end());
    return *this;
  }
  inplace_vector& operator=(inplace_vector&& o) requires(!__ftl_iv_triv<T>) {
    if (this != &o) {
      clear();
      for (T& x : o) unchecked_emplace_back(static_cast<T&&>(x));
    }
    return *this;
  }
  inplace_vector& operator=(initializer_list<T> il) {
    assign(il.begin(), il.end());
    return *this;
  }
  template <class I> requires(!is_integral_v<I>) void assign(I f, I l) {
    clear();
    for (; f != l; ++f) emplace_back(*f);
  }
  void assign(size_type n, const T& v) {
    if (n > N) throw bad_alloc();
    clear();
    while (__n < n) unchecked_emplace_back(v);
  }
  void assign(initializer_list<T> il) { assign(il.begin(), il.end()); }
  template <class R> void assign_range(R&& r) {
    clear();
    append_range(r);
  }
  T* begin() noexcept { return __e; }
  const T* begin() const noexcept { return __e; }
  T* end() noexcept { return __e + __n; }
  const T* end() const noexcept { return __e + __n; }
  const T* cbegin() const noexcept { return __e; }
  const T* cend() const noexcept { return __e + __n; }
  __ftl_rev<T> rbegin() noexcept { return __ftl_make_rev(end()); }
  __ftl_rev<const T> rbegin() const noexcept { return __ftl_make_rev(end()); }
  __ftl_rev<T> rend() noexcept { return __ftl_make_rev(begin()); }
  __ftl_rev<const T> rend() const noexcept { return __ftl_make_rev(begin()); }
  __ftl_rev<const T> crbegin() const noexcept { return __ftl_make_rev(end()); }
  __ftl_rev<const T> crend() const noexcept { return __ftl_make_rev(begin()); }
  bool empty() const noexcept { return __n == 0; }
  size_type size() const noexcept { return __n; }
  static constexpr size_type max_size() noexcept { return N; }
  static constexpr size_type capacity() noexcept { return N; }
  void resize(size_type n) {
    if (n > N) throw bad_alloc();
    while (__n > n) pop_back();
    while (__n < n) unchecked_emplace_back();
  }
  void resize(size_type n, const T& v) {
    if (n > N) throw bad_alloc();
    while (__n > n) pop_back();
    while (__n < n) unchecked_emplace_back(v);
  }
  static void reserve(size_type n) {
    if (n > N) throw bad_alloc();
  }
  static void shrink_to_fit() noexcept {}
  T& operator[](size_type i) { return __e[i]; }
  const T& operator[](size_type i) const { return __e[i]; }
  const T& at(size_type i) const {
    if (i >= __n) __ftl_sv_range("inplace_vector::at: __n (which is %lu) >= size() (which is %lu)", i, __n);
    return __e[i];
  }
  T& at(size_type i) { return const_cast<T&>(static_cast<const inplace_vector*>(this)->at(i)); }
  T& front() { return __e[0]; }
  const T& front() const { return __e[0]; }
  T& back() { return __e[__n - 1]; }
  const T& back() const { return __e[__n - 1]; }
  T* data() noexcept { return __e; }
  const T* data() const noexcept { return __e; }
  template <class... A> T& unchecked_emplace_back(A&&... a) {
    T* p = new (__e + __n) T(static_cast<A&&>(a)...);
    ++__n;
    return *p;
  }
  template <class... A> T& emplace_back(A&&... a) {
    if (__n == N) throw bad_alloc();
    return unchecked_emplace_back(static_cast<A&&>(a)...);
  }
  T& push_back(const T& v) { return emplace_back(v); }
  T& push_back(T&& v) { return emplace_back(static_cast<T&&>(v)); }
  template <class... A> optional<T&> try_emplace_back(A&&... a) {
    if (__n == N) return nullopt;
    return optional<T&>(in_place, unchecked_emplace_back(static_cast<A&&>(a)...));
  }
  optional<T&> try_push_back(const T& v) { return try_emplace_back(v); }
  optional<T&> try_push_back(T&& v) { return try_emplace_back(static_cast<T&&>(v)); }
  T& unchecked_push_back(const T& v) { return unchecked_emplace_back(v); }
  T& unchecked_push_back(T&& v) { return unchecked_emplace_back(static_cast<T&&>(v)); }
  template <class R> void append_range(R&& r) {
    auto all = [&] { for (auto&& x : r) emplace_back(static_cast<decltype(x)&&>(x)); };
    if constexpr (forward_iterator<decltype(__ftl_rb(r))>) {
      if (__ftl_iv_count(__ftl_rb(r), __ftl_re(r)) > N - __n) throw bad_alloc();
      __append_all(all);
    } else {
      all();
    }
  }
  void pop_back() { __e[--__n].~T(); }
  template <class... A> T* emplace(const T* pos, A&&... a) {
    unsigned long at = pos - __e;
    emplace_back(static_cast<A&&>(a)...);
    return __rotate(at, __n - 1);
  }
  T* insert(const T* pos, const T& v) { return emplace(pos, v); }
  T* insert(const T* pos, T&& v) { return emplace(pos, static_cast<T&&>(v)); }
  T* insert(const T* pos, size_type n, const T& v) {
    if (n > N - __n) throw bad_alloc();
    return __insert(pos, [&] { while (n--) unchecked_emplace_back(v); });
  }
  template <class I> requires(!is_integral_v<I>) T* insert(const T* pos, I f, I l) {
    if constexpr (forward_iterator<I>)
      if (__ftl_iv_count(f, l) > N - __n) throw bad_alloc();
    return __insert(pos, [&] { for (; f != l; ++f) emplace_back(*f); });
  }
  T* insert(const T* pos, initializer_list<T> il) { return insert(pos, il.begin(), il.end()); }
  template <class R> T* insert_range(const T* pos, R&& r) {
    return __insert(pos, [&] { append_range(r); });
  }
  T* erase(const T* pos) { return erase(pos, pos + 1); }
  T* erase(const T* f, const T* l) {
    T *d = __e + (f - __e), *s = __e + (l - __e);
    if (d != s) {
      for (T* e = end(); s != e;) *d++ = static_cast<T&&>(*s++);
      while (end() != d) pop_back();
    }
    return __e + (f - __e);
  }
  void clear() noexcept {
    while (__n) pop_back();
  }
  void swap(inplace_vector& o) noexcept(N == 0 || (is_nothrow_swappable_v<T> && is_nothrow_move_constructible_v<T>)) {
    inplace_vector t = static_cast<inplace_vector&&>(o);
    o = static_cast<inplace_vector&&>(*this);
    *this = static_cast<inplace_vector&&>(t);
  }
  friend void swap(inplace_vector& a, inplace_vector& b) { a.swap(b); }
  friend bool operator==(const inplace_vector& a, const inplace_vector& b) {
    if (a.__n != b.__n) return false;
    for (unsigned long i = 0; i < a.__n; ++i)
      if (!(a.__e[i] == b.__e[i])) return false;
    return true;
  }
  friend auto operator<=>(const inplace_vector& a, const inplace_vector& b) {
    if constexpr (requires(const T& x) { x <=> x; }) {
      using C = decltype(declval<const T&>() <=> declval<const T&>());
      for (unsigned long i = 0; i < a.__n && i < b.__n; ++i)
        if (C c = a.__e[i] <=> b.__e[i]; c != 0) return c;
      return C(a.__n <=> b.__n);
    } else {
      for (unsigned long i = 0; i < a.__n && i < b.__n; ++i)
        if (a.__e[i] < b.__e[i]) return weak_ordering::less;
        else if (b.__e[i] < a.__e[i]) return weak_ordering::greater;
      return weak_ordering(a.__n <=> b.__n);
    }
  }
};
template <class T, unsigned long N, class U> unsigned long erase(inplace_vector<T, N>& c, const U& v) {
  unsigned long n = c.size();
  T* d = c.begin();
  for (T& x : c)
    if (!(x == v)) {
      if (d != &x) *d = static_cast<T&&>(x);
      ++d;
    }
  c.erase(d, c.end());
  return n - c.size();
}
template <class T, unsigned long N, class P> unsigned long erase_if(inplace_vector<T, N>& c, P p) {
  unsigned long n = c.size();
  T* d = c.begin();
  for (T& x : c)
    if (!p(x)) {
      if (d != &x) *d = static_cast<T&&>(x);
      ++d;
    }
  c.erase(d, c.end());
  return n - c.size();
}
