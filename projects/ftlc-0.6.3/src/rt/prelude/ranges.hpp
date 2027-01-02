// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section iterator concepts ranges algorithm numeric functional ?ranges ?views
enum class __ranges_subrange_kind : bool { unsized, sized };
template <bool> struct __ftl_sub_sz {};
template <> struct __ftl_sub_sz<true> { long __sz = 0; };
template <class I, class S> constexpr __ranges_subrange_kind __ftl_sub_k() {
  if constexpr (sized_sentinel_for<S, I>)
    return __ranges_subrange_kind::sized;
  else return __ranges_subrange_kind::unsized;
}
template <class T> inline constexpr bool __ranges_disable_sized_range = false;
template <class I, class S> requires(input_or_output_iterator<I> && sentinel_for<S, I> && !sized_sentinel_for<S, I>)
constexpr iter_difference_t<I> __ranges_distance(I b, S e) { iter_difference_t<I> n = 0; for (; b != e; ++b) ++n; return n; }
template <class I, class S> requires sized_sentinel_for<S, decay_t<I>>
constexpr iter_difference_t<decay_t<I>> __ranges_distance(I&& b, S e) {
  const decay_t<I>& i = b;
  return e - i;
}
template <class T> concept __ftl_sz_int = is_integral_v<remove_cvref_t<T>> && !is_same_v<remove_cvref_t<T>, bool>;
template <class R> concept __ftl_sz_adl = requires(R& r) { { size(r) } -> __ftl_sz_int; }
    && !requires(const remove_reference_t<R>& c) { requires is_same_v<decltype(size(declval<R&>())), decltype(c.size())>; };
template <class R> requires requires(R& x) { begin(x); end(x); } constexpr auto __ranges_distance(R&& r) {
  using D = iter_difference_t<decltype(begin(r))>;
  if constexpr (requires { { r.size() } -> __ftl_sz_int; } && !__ranges_disable_sized_range<remove_cvref_t<R>>) return static_cast<D>(r.size());
  else if constexpr (__ftl_sz_adl<R> && !__ranges_disable_sized_range<remove_cvref_t<R>>) return static_cast<D>(size(r));
  else return __ranges_distance(begin(r), end(r));
}
template <class I> requires input_or_output_iterator<I> constexpr I __ranges_next(I i) { ++i; return i; }
template <class I> constexpr bool __ftl_lazy_end_v = requires { requires I::__ftl_lazy_v; };
template <class I> constexpr bool __ftl_lazy_end_v<move_iterator<I>> = __ftl_lazy_end_v<I>;
template <class I> constexpr bool __ftl_lazy_end_v<basic_const_iterator<I>> = __ftl_lazy_end_v<I>;
template <class I> constexpr bool __ftl_lazy_end_v<counted_iterator<I>> = __ftl_lazy_end_v<I>;
template <class I> concept __ftl_lazy_end = __ftl_lazy_end_v<I>;
template <class I> concept __ftl_back_ok = requires(I i) { --i; *i; } && !__ftl_lazy_end<I>;
template <class I> requires input_or_output_iterator<I> constexpr void __ranges_advance(I& i, iter_difference_t<I> n) {
  if constexpr (random_access_iterator<I>) i += n;
  else {
    for (; n > 0; n--) ++i;
    if constexpr (bidirectional_iterator<I>)
      for (; n < 0; n++) --i;
  }
}
template <class I> requires input_or_output_iterator<I> constexpr I __ranges_next(I i, iter_difference_t<I> n) { __ranges_advance(i, n); return i; }
template <class I, class S> requires(input_or_output_iterator<I> && sentinel_for<S, I>) constexpr void __ranges_advance(I& i, S bound) {
  if constexpr (assignable_from<I&, S> && !__ftl_lazy_end<I>) i = static_cast<S&&>(bound);
  else if constexpr (sized_sentinel_for<S, I>) __ranges_advance(i, bound - i);
  else while (!(i == bound)) ++i;
}
template <class I, class S> requires(input_or_output_iterator<I> && sentinel_for<S, I>)
constexpr iter_difference_t<I> __ranges_advance(I& i, iter_difference_t<I> n, S bound) {
  if constexpr (sized_sentinel_for<S, I>) {
    const iter_difference_t<I> m = bound - i;
    if ((n < 0 && n <= m) || (n > 0 && n >= m)) {
      __ranges_advance(i, static_cast<S&&>(bound));
      return n - m;
    }
    if (n != 0) __ranges_advance(i, n);
    return 0;
  } else {
    for (; n > 0 && !(i == bound); n--) ++i;
    if constexpr (bidirectional_iterator<I> && same_as<I, S>)
      for (; n < 0 && !(i == bound); n++) --i;
    return n;
  }
}
template <class I, class S> requires(input_or_output_iterator<I> && sentinel_for<S, I>) constexpr I __ranges_next(I i, S bound) {
  __ranges_advance(i, bound);
  return i;
}
template <class I, class S> requires(input_or_output_iterator<I> && sentinel_for<S, I>)
constexpr I __ranges_next(I i, iter_difference_t<I> n, S bound) { __ranges_advance(i, n, bound); return i; }
template <class I> requires bidirectional_iterator<I> constexpr I __ranges_prev(I i) { --i; return i; }
template <class I> requires bidirectional_iterator<I> constexpr I __ranges_prev(I i, iter_difference_t<I> n) { __ranges_advance(i, -n); return i; }
template <class I> requires(is_class_v<remove_cvref_t<I>> || is_enum_v<remove_cvref_t<I>> || requires(I&& i) { *i; })
decltype(auto) __ranges_iter_move(I&& i) noexcept(noexcept(__ftl_imove(static_cast<I&&>(i)))) { return __ftl_imove(static_cast<I&&>(i)); }
template <class T, unsigned long N> T&& __ranges_iter_move(T (&a)[N]) noexcept { return static_cast<T&&>(*a); }
template <class A, class B> constexpr bool __ftl_iswap_nx() {
  if constexpr (requires { iter_swap(declval<const A>(), declval<const B>()); }) {
    if constexpr (!is_same_v<decltype(iter_swap(declval<const A>(), declval<const B>())), __ftl_iswap_generic>)
      return noexcept(iter_swap(declval<const A>(), declval<const B>()));
  }
  if constexpr (__ftl_iswap_lv<A, B> || (!__builtin_ftl_lvalue(*declval<A&>()) && requires(const A& a, const B& b) { swap(*a, *b); }))
    return noexcept(swap(*declval<const A&>(), *declval<const B&>()));
  else return is_nothrow_constructible_v<iter_value_t<B>, iter_rvalue_reference_t<B>>
              && is_nothrow_assignable_v<iter_reference_t<B>, iter_rvalue_reference_t<A>>
              && is_nothrow_assignable_v<iter_reference_t<A>, iter_value_t<B>&&>;
}
template <class A, class B> requires __ftl_iswap_ok<remove_cvref_t<A>, remove_cvref_t<B>>
constexpr void __ranges_iter_swap(A&& a, B&& b) noexcept(__ftl_iswap_nx<A&&, B&&>()) { __ftl_iswap(static_cast<A&&>(a), static_cast<B&&>(b)); }
template <class A, class B> constexpr bool __ftl_rswap_nx() {
  using X = remove_reference_t<A>;
  using Y = remove_reference_t<B>;
  if constexpr (is_array_v<X> && is_array_v<Y>) return __ftl_rswap_nx<remove_extent_t<X>&, remove_extent_t<Y>&>();
  else if constexpr (requires { swap(declval<A>(), declval<B>()); }) return noexcept(swap(declval<A>(), declval<B>()));
  else return noexcept(std::swap(declval<X&>(), declval<X&>()));
}
template <class A, class B> requires __ftl_rswap<A, B>
constexpr void __ranges_swap(A&& a, B&& b) noexcept(__ftl_rswap_nx<A, B>()) {
  using X = remove_reference_t<A>;
  if constexpr (is_array_v<X> && is_array_v<remove_reference_t<B>> && !requires { __ftl_own_swap(a, b); })
    for (size_t i = 0; i < extent_v<X>; ++i) __ranges_swap(a[i], b[i]);
  else if constexpr (requires { swap(static_cast<A&&>(a), static_cast<B&&>(b)); }) swap(static_cast<A&&>(a), static_cast<B&&>(b));
  else std::swap(a, b);
}
template <class I> requires bidirectional_iterator<I> constexpr I __ranges_prev(I i, iter_difference_t<I> n, I bound) { __ranges_advance(i, -n, bound); return i; }
struct __ranges_obj_swap_t {
  template <class... A> requires requires(A&&... a) { __ranges_swap(static_cast<A&&>(a)...); }
  void operator()(A&&... a) const noexcept(noexcept(__ranges_swap(declval<A>()...))) { __ranges_swap(static_cast<A&&>(a)...); }
};
inline constexpr __ranges_obj_swap_t __ranges_obj_swap{};
template <class In, class Out> concept indirectly_movable = indirectly_readable<In> && indirectly_writable<Out, iter_rvalue_reference_t<In>>;
template <class In, class Out> concept indirectly_movable_storable = indirectly_movable<In, Out>
    && indirectly_writable<Out, iter_value_t<In>> && movable<iter_value_t<In>>
    && constructible_from<iter_value_t<In>, iter_rvalue_reference_t<In>> && assignable_from<iter_value_t<In>&, iter_rvalue_reference_t<In>>;
template <class In, class Out> concept indirectly_copyable = indirectly_readable<In> && indirectly_writable<Out, iter_reference_t<In>>;
template <class In, class Out> concept indirectly_copyable_storable = indirectly_copyable<In, Out>
    && indirectly_writable<Out, iter_value_t<In>&> && indirectly_writable<Out, const iter_value_t<In>&>
    && indirectly_writable<Out, iter_value_t<In>&&> && indirectly_writable<Out, const iter_value_t<In>&&> && copyable<iter_value_t<In>>
    && constructible_from<iter_value_t<In>, iter_reference_t<In>> && assignable_from<iter_value_t<In>&, iter_reference_t<In>>;
template <class F, class... I> requires(indirectly_readable<I> && ...)
using indirect_result_t = invoke_result_t<F, iter_reference_t<I>...>;
template <class F, class I> concept indirectly_unary_invocable = indirectly_readable<I> && copy_constructible<F>
    && invocable<F&, iter_value_t<I>&> && invocable<F&, iter_reference_t<I>>
    && common_reference_with<invoke_result_t<F&, iter_value_t<I>&>, invoke_result_t<F&, iter_reference_t<I>>>;
template <class F, class I> concept indirectly_regular_unary_invocable = indirectly_unary_invocable<F, I>;
template <class F, class I> concept indirect_unary_predicate = indirectly_readable<I> && copy_constructible<F>
    && predicate<F&, iter_value_t<I>&> && predicate<F&, iter_reference_t<I>>;
template <class F, class A, class B = A> concept indirect_equivalence_relation = indirectly_readable<A> && indirectly_readable<B>
    && copy_constructible<F> && equivalence_relation<F&, iter_value_t<A>&, iter_value_t<B>&>
    && equivalence_relation<F&, iter_reference_t<A>, iter_reference_t<B>>;
template <class F, class A, class B = A> concept indirect_strict_weak_order = indirectly_readable<A> && indirectly_readable<B>
    && copy_constructible<F> && strict_weak_order<F&, iter_value_t<A>&, iter_value_t<B>&>
    && strict_weak_order<F&, iter_reference_t<A>, iter_reference_t<B>>;
struct identity {
  using is_transparent = void;
  template <class T> constexpr T&& operator()(T&& t) const noexcept { return static_cast<T&&>(t); }
};
template <class I, class P> struct __ftl_projected {
  using value_type = remove_cvref_t<indirect_result_t<P&, I>>;
  indirect_result_t<P&, I> operator*() const;
};
template <class I, class P> requires weakly_incrementable<I> struct __ftl_projected<I, P> {
  using value_type = remove_cvref_t<indirect_result_t<P&, I>>;
  using difference_type = iter_difference_t<I>;
  indirect_result_t<P&, I> operator*() const;
};
template <class I> struct __ftl_projected<I, identity> {
  using value_type = remove_cvref_t<iter_reference_t<I>>;
  iter_reference_t<I>&& operator*() const;
};
template <class I> requires weakly_incrementable<I> struct __ftl_projected<I, identity> {
  using value_type = remove_cvref_t<iter_reference_t<I>>;
  using difference_type = iter_difference_t<I>;
  iter_reference_t<I>&& operator*() const;
};
template <class I, class P> struct __ftl_projected_t {};
template <class I, class P> requires(!is_same_v<P, identity>) && indirectly_readable<I> && indirectly_regular_unary_invocable<P, I>
struct __ftl_projected_t<I, P> { using type = __ftl_projected<I, P>; };
template <class I> requires indirectly_readable<I>
struct __ftl_projected_t<I, identity> { using type = __ftl_projected<I, identity>; };
template <class I, class P> using projected = typename __ftl_projected_t<I, P>::type;
template <class I, class P> struct __ftl_pj_t : __ftl_projected_t<I, P> {};
template <class T> requires is_object_v<T> struct __ftl_pj_t<T*, identity> { using type = T*; };
template <class I, class P> using __ftl_pj = typename __ftl_pj_t<I, P>::type;
//@section ranges algorithm numeric functional
template <class I> concept __ftl_lv_it = __builtin_ftl_lvalue(*declval<I&>());
template <class I> using __ftl_iref = iter_reference_t<I>;
template <class I> constexpr bool __ftl_ra_f() {
  if constexpr (requires { I::__ftl_ra_v; }) return I::__ftl_ra_v;
  else if constexpr (requires(I a, long n) { a - a; a += n; }) return true;
  else return false;
}
template <class I> concept __ftl_ra = __ftl_ra_f<I>();
template <class I, class S> long __ftl_dist(const I& b, const S& e) {
  if constexpr ((is_same_v<I, S> && __ftl_ra<I>) || sized_sentinel_for<S, I>) return (long)(e - b);
  else {
    long n = 0;
    for (I i = b; i != e; ++i) ++n;
    return n;
  }
}
template <class I> I __ftl_adv(I i, long n) {
  if constexpr (__ftl_ra<I>) return i += n;
  else {
    for (; n > 0; --n) ++i;
    return i;
  }
}
//@section ranges ?ranges ?views
#define __FTL_REL_FROM_LT(T, ...)                                                                      \
  bool operator>(const T& o) const __VA_ARGS__ { return o < *this; }                                   \
  bool operator<=(const T& o) const __VA_ARGS__ { return !(o < *this); }                               \
  bool operator>=(const T& o) const __VA_ARGS__ { return !(*this < o); }
#define __FTL_REL_FROM_LT_F(T, ...)                                                                    \
  friend constexpr bool operator>(const T& x, const T& y) __VA_ARGS__ { return y < x; }                \
  friend constexpr bool operator<=(const T& x, const T& y) __VA_ARGS__ { return !(y < x); }            \
  friend constexpr bool operator>=(const T& x, const T& y) __VA_ARGS__ { return !(x < y); }
template <class T> concept __ftl_rg = requires(remove_reference_t<T>& t) { begin(t); };
template <class A, class B> struct __ftl_pipe_ad {
  using __ftl_ad = typename B::__ftl_ad;
  using __ftl_pipe_a = A;
  using __ftl_pipe_b = B;
  A a;
  B b;
  template <class R> auto operator()(R&& r) & { return (static_cast<R&&>(r) | a) | b; }
  template <class R> auto operator()(R&& r) const& { return (static_cast<R&&>(r) | a) | b; }
  template <class R> auto operator()(R&& r) && { return (static_cast<R&&>(r) | static_cast<A&&>(a)) | static_cast<B&&>(b); }
};
template <class P, class M> using __ftl_like = conditional_t<is_lvalue_reference_v<P>, conditional_t<is_const_v<remove_reference_t<P>>, const M&, M&>, M&&>;
template <class A, class B> requires requires { typename A::__ftl_ad; typename B::__ftl_ad; } __ftl_pipe_ad<A, B> operator|(A a, B b) { return __ftl_pipe_ad<A, B>{static_cast<A&&>(a), static_cast<B&&>(b)}; }
template <class T> constexpr bool __ftl_is_il = false;
template <class E> constexpr bool __ftl_is_il<initializer_list<E>> = true;
template <class T> concept __ftl_owned_container = !is_reference_v<T> && !is_const_v<T> && !requires { typename T::__ftl_dyn; } && !requires { typename T::__ftl_borrows; }
    && (requires { typename T::iterator; typename T::const_iterator; typename T::size_type; } || requires { typename T::__ftl_single_pass; });
template <class T> constexpr bool __ftl_owned_view_f();
template <class T> constexpr bool __ftl_tw_v = false;
template <class T> concept __ftl_owned_view = !is_reference_v<T> && !is_const_v<T> && __ftl_owned_view_f<T>();
template <class T> constexpr bool __ftl_lv_view_f();
template <class T> concept __ftl_lv_view = is_lvalue_reference_v<T> && __ftl_lv_view_f<remove_cvref_t<T>>();
template <class T> concept __ftl_owner = __ftl_owned_container<T> || __ftl_owned_view<T> || __ftl_lv_view<T>;
template <class R> concept __ftl_refable = requires(R& r) { begin(r); end(r); } && is_object_v<R>;
template <class R> requires __ftl_refable<R> struct __ranges_ref_view;
template <class C> constexpr decltype(auto) __ftl_held(C& c) {
  if constexpr (__ftl_lv_view<C&>) return __ranges_ref_view<C>(c);
  else return (c);
}
template <class C, class Ad> struct __ftl_owning;
template <class T> constexpr bool __ftl_owning_v = false;
template <class C, class Ad> constexpr bool __ftl_owning_v<__ftl_owning<C, Ad>> = true;
template <class R> concept __ftl_moved_src = __ftl_owned_container<R> || (!is_reference_v<R> && __ftl_owning_v<R>);
template <class R> using __ftl_src_t = conditional_t<__ftl_moved_src<R> || __ftl_owner<R>, R&&, R&>;
struct __ranges_view_base;
template <class T> constexpr bool __ftl_vbase_v = is_base_of_v<__ranges_view_base, T> || requires { typename T::__ftl_vi_tag; };
template <class R> concept __ftl_pview = __ftl_vbase_v<remove_cvref_t<R>> && !requires { typename remove_cvref_t<R>::__ftl_single_pass; };
template <class R, class P, class A = typename remove_cvref_t<P>::__ftl_pipe_a, class B = typename remove_cvref_t<P>::__ftl_pipe_b>
  requires(__ftl_rg<R> && !(__ftl_owner<R> && is_void_v<typename B::__ftl_ad>))
auto operator|(R&& r, P&& p) { return (static_cast<R&&>(r) | static_cast<__ftl_like<P&&, A>>(p.a)) | static_cast<__ftl_like<P&&, B>>(p.b); }
template <class C, class Ad> struct __ftl_owning {
  C c;
  Ad ad;
  using __V = decltype(__ftl_held(declval<C&>()) | declval<const Ad&>());
  mutable __ftl_np_cache<__V> __cv;
  __ftl_owning() requires default_initializable<C> = default;
  __ftl_owning(__ftl_owning&&) = default;
  __ftl_owning& operator=(__ftl_owning&&) = default;
  __ftl_owning(const __ftl_owning&) requires((__ftl_pview<C> || __ftl_tw_v<C>) && copy_constructible<C>) = default;
  __ftl_owning& operator=(const __ftl_owning&) requires((__ftl_pview<C> || __ftl_tw_v<C>) && copyable<C>) = default;
  constexpr __ftl_owning(C&& c0, Ad a) : c(static_cast<C&&>(c0)), ad(a) {}
  constexpr __ftl_owning(C&& c0) requires is_default_constructible_v<Ad> : c(static_cast<C&&>(c0)), ad() {}
  __V& __v() {
    if (!__cv.has) __cv.set(__ftl_held(c) | ad);
    return __cv.it;
  }
  decltype(auto) __v() const {
    if constexpr (__ftl_owned_container<C>) return c | ad;
    else return const_cast<__ftl_owning*>(this)->__v();
  }
  auto begin(this auto&& s) { return s.__v().begin(); }
  auto end(this auto&& s) { return s.__v().end(); }
  bool empty(this auto&& s) { return s.begin() == s.end(); }
  explicit operator bool(this auto&& s) { return !s.empty(); }
  unsigned long size(this auto&& s) requires requires { s.__v().size(); } { return s.__v().size(); }
  decltype(auto) front(this auto& s) { return *s.begin(); }
  decltype(auto) back(this auto& s) { return s.__v().back(); }
  decltype(auto) operator[](this auto& s, long i) { return s.__v()[i]; }
  C& base() & { return c; }
  const C& base() const& { return c; }
  C base() && { return static_cast<C&&>(c); }
};
template <class C, class Ad> requires requires { typename C::__ftl_single_pass; } struct __ftl_owning<C, Ad> {
  using __ftl_sp_owned = void;
  using __V = decltype(declval<C&>() | declval<const Ad&>());
  C c;
  Ad ad;
  __V* __v = nullptr;
  __ftl_owning(C&& c0, Ad a) : c(static_cast<C&&>(c0)), ad(a) {}
  __ftl_owning(__ftl_owning&& o) : c(static_cast<C&&>(o.c)), ad(o.ad), __v(o.__v) { o.__v = nullptr; }
  ~__ftl_owning() { delete __v; }
  __V& __view() {
    if (!__v) __v = new __V(c | ad);
    return *__v;
  }
  auto begin() { return __view().begin(); }
  auto end() { return __view().end(); }
  C& base() { return c; }
};
template <class I> struct __range_view;
template <class T, unsigned long N, class Ad> requires requires(__range_view<T*> v, Ad ad) { typename Ad::__ftl_ad; static_cast<__range_view<T*>&&>(v) | ad; }
auto operator|(T (&a)[N], Ad ad) {
  return __range_view<T*>{a, a + N} | ad;
}
template <class T, unsigned long N, class Ad> requires requires { typename Ad::__ftl_ad; } void operator|(T (&&a)[N], Ad ad) = delete;
template <class E, class Ad> requires requires { typename Ad::__ftl_ad; } void operator|(initializer_list<E>&&, Ad) = delete;
template <class Ad> concept __ftl_view_ad = requires { typename Ad::__ftl_ad; } && is_void_v<typename Ad::__ftl_ad>;
template <class R> concept __ftl_sp = requires { typename remove_cvref_t<R>::__ftl_single_pass; } || requires { typename remove_cvref_t<R>::__ftl_sp_owned; };
template <class R, class Ad> concept __ftl_named_ad = requires { typename Ad::__ftl_named; } && !__ftl_sp<R>;
template <class R, class Ad> requires(__ftl_owner<R> && !__ftl_is_il<R> && move_constructible<R> && __ftl_view_ad<Ad> && !__ftl_named_ad<R, Ad> && (__ftl_owned_container<R> || !requires { typename Ad::__ftl_user_closure; }))
auto operator|(R&& r, Ad a) {
  if constexpr (requires { typename Ad::__ftl_user_closure; }) return a(static_cast<R&&>(r));
  else if constexpr (requires { typename Ad::__ftl_pipe_a; }) return a(static_cast<R&&>(r));
  else if constexpr (is_lvalue_reference_v<R>) return remove_cvref_t<R>(r) | a;
  else {
    using V = decltype(__ftl_held(r) | a);
    if constexpr (!__ftl_owned_container<V>) return __ftl_owning<R, Ad>{static_cast<R&&>(r), a};
    else return __ftl_held(r) | a;
  }
}
template <class C, class A, class Ad> requires(__ftl_view_ad<Ad> && !__ftl_named_ad<C, Ad>) auto operator|(__ftl_owning<C, A>&& o, Ad a) {
  if constexpr (is_same_v<A, __all_ad>) return static_cast<C&&>(o.c) | a;
  else if constexpr (requires { typename Ad::__ftl_user_closure; }) return a(static_cast<__ftl_owning<C, A>&&>(o));
  else {
    using V = decltype(__ftl_held(o.c) | __ftl_pipe_ad<A, Ad>{o.ad, a});
    if constexpr (!__ftl_owned_container<V>) return __ftl_owning<C, __ftl_pipe_ad<A, Ad>>{static_cast<C&&>(o.c), __ftl_pipe_ad<A, Ad>{o.ad, a}};
    else if constexpr (requires { typename Ad::__ftl_pipe_a; } && __ftl_sp<V>) return a(static_cast<__ftl_owning<C, A>&&>(o));
    else return __ftl_held(o.c) | __ftl_pipe_ad<A, Ad>{o.ad, a};
  }
}
template <class T> struct __ftl_mbox_d : T {
  __ftl_mbox_d() = default;
  template <class... A> requires(sizeof...(A) > 0 && is_constructible_v<T, A...>)
  constexpr __ftl_mbox_d(A&&... a) : T(static_cast<A&&>(a)...) {}
  __ftl_mbox_d(const __ftl_mbox_d&) = default;
  __ftl_mbox_d(__ftl_mbox_d&&) = default;
  constexpr __ftl_mbox_d& operator=(const __ftl_mbox_d& o) requires is_copy_constructible_v<T> {
    if (this != &o) static_cast<T*>(this)->~T(), new (static_cast<T*>(this)) T(static_cast<const T&>(o));
    return *this;
  }
  constexpr __ftl_mbox_d& operator=(__ftl_mbox_d&& o) {
    if (this != &o) static_cast<T*>(this)->~T(), new (static_cast<T*>(this)) T(static_cast<T&&>(o));
    return *this;
  }
};
template <class T, bool = is_class_v<T> && !is_final_v<T> && is_move_constructible_v<T>
    && !(is_copy_assignable_v<T> && is_move_assignable_v<T>)> struct __ftl_mbox_s { using type = remove_const_t<T>; };
template <class T> struct __ftl_mbox_s<T, true> { using type = __ftl_mbox_d<T>; };
template <class T> using __ftl_mbox = typename __ftl_mbox_s<T>::type;
template <class I> constexpr bool __ftl_single_pass_it_f() {
  if constexpr (!is_copy_constructible_v<I>) return true;
  else if constexpr (requires { I::__ftl_in1_v; }) return I::__ftl_in1_v;
  else if constexpr (requires { typename I::iterator_concept; }) return is_same_v<typename I::iterator_concept, input_iterator_tag>;
  else if constexpr (requires { typename I::iterator_category; }) return is_same_v<typename I::iterator_category, input_iterator_tag>;
  else return false;
}
template <class I> concept __ftl_single_pass_it = __ftl_single_pass_it_f<I>();
template <class I> constexpr bool __ftl_unsized_it_f() {
  if constexpr (requires { typename I::__ftl_unsz_it; }) return true;
  else if constexpr (requires { I::__ftl_unsz_v; }) return I::__ftl_unsz_v;
  else return false;
}
template <class I> concept __ftl_unsized_it = __ftl_unsized_it_f<I>();
void __ftl_flush();
void __ftl_err_puts(const char* s);
[[noreturn, gnu::cold, gnu::noinline]] inline void __ftl_unresolved_end() {
  __ftl_flush();
  __ftl_err_puts("ftlc runtime: decrementing the end of a range whose end is not an iterator: use ranges::next(begin, end)\n");
  __builtin_trap();
}
template <class I, class P> struct __filter_it { using __ftl_unsz_it = void; static constexpr bool __ftl_lazy_v = __ftl_lazy_end<I>; using value_type = iter_value_t<I>;
  using difference_type = long;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur, last;
  __ftl_mbox<P> pred;
  void skip() { while (cur != last && !invoke(pred, *cur)) ++cur; }
  __ftl_iref<I> operator*() const { return *cur; }
  I operator->() const requires(is_pointer_v<I> || requires(const I& i) { i.operator->(); }) { return cur; }
  constexpr const I& base() const& noexcept { return cur; }
  __filter_it& operator++() { ++cur; skip(); return *this; }
  __filter_it& operator--() requires __ftl_bidi_iter<I> { --cur; while (!invoke(pred, *cur)) --cur; return *this; }
  __filter_it operator++(int) { __filter_it o = *this; ++*this; return o; }
  __filter_it operator--(int) requires __ftl_bidi_iter<I> { __filter_it o = *this; --*this; return o; }
  bool operator!=(const __filter_it& o) const { return cur != o.cur; }
  bool operator==(const __filter_it& o) const { return cur == o.cur; }
  friend constexpr decltype(auto) iter_move(const __filter_it& i) noexcept(noexcept(__ranges_iter_move(declval<const I&>()))) {
    return __ranges_iter_move(i.cur);
  }
  friend constexpr void iter_swap(const __filter_it& x, const __filter_it& y) noexcept(__ftl_iswap_nx<I, I>())
    requires indirectly_swappable<I> { __ranges_iter_swap(x.cur, y.cur); }
};
template <class I> struct __ftl_np_cache {
  static constexpr bool prop = __ftl_ra<I>;
  union { I it; };
  bool has = false;
  long off = -1;
  __ftl_np_cache() noexcept {}
  __ftl_np_cache(const __ftl_np_cache& o) noexcept : off(o.off) {}
  __ftl_np_cache(__ftl_np_cache&& o) noexcept : off(o.off) { o.reset(); }
  __ftl_np_cache& operator=(const __ftl_np_cache& o) noexcept {
    if (this != &o) reset(), off = o.off;
    return *this;
  }
  __ftl_np_cache& operator=(__ftl_np_cache&& o) noexcept {
    long k = o.off;
    reset();
    o.reset();
    off = k;
    return *this;
  }
  ~__ftl_np_cache() { reset(); }
  void reset() {
    if (has) it.~I();
    has = false;
    off = -1;
  }
  template <class B> bool hit(const B& base) {
    if (has) return true;
    if constexpr (prop)
      if (off >= 0) return set(base + off, base), true;
    return false;
  }
  template <class J, class B> void set(J&& i, const B& base) {
    if constexpr (prop) off = long(i - base);
    put(static_cast<J&&>(i));
  }
  template <class J> void set(J&& i) { off = -1, put(static_cast<J&&>(i)); }
  template <class J> void put(J&& i) {
    if (has) it.~I();
    new (&it) I(static_cast<J&&>(i));
    has = true;
  }
};
template <class I, class P> struct __filter_view {
  I b, e;
  mutable P pred;
  mutable __ftl_np_cache<I> __first;
  __filter_it<I, P> begin() const {
    if (!__first.hit(b)) {
      I c = b;
      while (c != e && !invoke(pred, *c)) ++c;
      __first.set(c, b);
    }
    return __filter_it<I, P>{__first.it, e, pred};
  }
  __filter_it<I, P> end() const { return __filter_it<I, P>{e, e, pred}; }
  decltype(auto) front() const { return *begin(); }
  decltype(auto) back() const requires __ftl_back_ok<I> { return *--end(); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
};
template <class I, class F> struct __transform_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>; using __ftl_vt_deref = void;
  using difference_type = long;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur;
  __ftl_mbox<F> f;
  decltype(auto) operator*() const { return invoke(f, *cur); }
  constexpr const I& base() const& noexcept { return cur; }
  __transform_it& operator++() { ++cur; return *this; }
  __transform_it& operator--() requires __ftl_bidi_iter<I> { --cur; return *this; }
  __transform_it operator++(int) { __transform_it o = *this; ++cur; return o; }
  __transform_it operator--(int) requires __ftl_bidi_iter<I> { __transform_it o = *this; --cur; return o; }
  __transform_it& operator+=(long n) { cur += n; return *this; }
  __transform_it& operator-=(long n) { cur -= n; return *this; }
  __transform_it operator+(long n) const { return __transform_it{cur + n, f}; }
  friend __transform_it operator+(long n, const __transform_it& __i) { return __i + n; }
  __transform_it operator-(long n) const { return __transform_it{cur - n, f}; }
  long operator-(const __transform_it& o) const requires __ftl_ra<I> { return cur - o.cur; }
  decltype(auto) operator[](long n) const { return invoke(f, cur[n]); }
  bool operator!=(const __transform_it& o) const { return cur != o.cur; }
  bool operator==(const __transform_it& o) const { return cur == o.cur; }
  bool operator<(const __transform_it& o) const { return cur < o.cur; }
  __FTL_REL_FROM_LT(__transform_it)
};
template <class I, class F> struct __transform_view {
  I b, e;
  __ftl_mbox<F> f;
  __range_view<I> base() const { return {b, e}; }
  __transform_it<I, F> begin() const { return __transform_it<I, F>{b, f}; }
  __transform_it<I, F> end() const { return __transform_it<I, F>{e, f}; }
  unsigned long size() const requires(!__ftl_single_pass_it<I>) { return __ftl_dist(b, e); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return b != e; }
  decltype(auto) front() const { return invoke(f, *b); }
  decltype(auto) back() const requires __ftl_back_ok<I> { I t = e; --t; return invoke(f, *t); }
  decltype(auto) operator[](long n) const { return invoke(f, *__ftl_adv(b, n)); }
};
template <class I> struct __ftl_steal : I {
  __ftl_steal(const I& i) : I(static_cast<I&&>(const_cast<I&>(i))) {}
  __ftl_steal(const __ftl_steal& o) : I(static_cast<I&&>(const_cast<__ftl_steal&>(o))) {}
  __ftl_steal(__ftl_steal&&) = default;
  __ftl_steal& operator=(const __ftl_steal& o) {
    I::operator=(static_cast<I&&>(const_cast<__ftl_steal&>(o)));
    return *this;
  }
  __ftl_steal& operator=(__ftl_steal&&) = default;
};
template <class I, bool = is_class_v<I> && !is_copy_constructible_v<I>> struct __ftl_steal_t { using type = I; };
template <class I> struct __ftl_steal_t<I, true> { using type = __ftl_steal<I>; };
template <class S> struct __counted_end { S e; };
template <class I> struct __counted_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>;
  using iterator_category = conditional_t<__ftl_fwd17<I>(), forward_iterator_tag, input_iterator_tag>;
  using iterator_concept = conditional_t<__ftl_single_pass_it<I> || !forward_iterator<I>, input_iterator_tag,
                                         conditional_t<bidirectional_iterator<I>, bidirectional_iterator_tag, forward_iterator_tag>>;
  using value_type = iter_value_t<I>;
  using difference_type = iter_difference_t<I>;
  typename __ftl_steal_t<I>::type cur;
  long left;
  __ftl_iref<I> operator*() const { return *cur; }
  constexpr difference_type count() const noexcept { return left; }
  constexpr const I& base() const& noexcept { return cur; }
  __counted_it& operator++() { ++cur; --left; return *this; }
  __counted_it& operator--() requires bidirectional_iterator<I> { --cur; ++left; return *this; }
  __counted_it operator--(int) requires bidirectional_iterator<I> { __counted_it o = *this; --*this; return o; }
  auto operator++(int) {
    if constexpr (copyable<I>) { __counted_it o = *this; ++*this; return o; }
    else ++*this;
  }
  bool operator!=(const __counted_it& o) const {
    if constexpr (requires { cur != o.cur; }) return left != o.left && cur != o.cur;
    else return left != o.left;
  }
  bool operator==(const __counted_it& o) const { return !(*this != o); }
  template <class S> bool operator!=(const __counted_end<S>& o) const { return left != 0 && cur != o.e; }
  template <class S> bool operator==(const __counted_end<S>& o) const { return !(*this != o); }
  friend difference_type operator-(const __counted_it& x, const __counted_it& y) { return y.left - x.left; }
  friend difference_type operator-(const __counted_it& x, default_sentinel_t) { return -x.left; }
  friend difference_type operator-(default_sentinel_t, const __counted_it& y) { return y.left; }
  friend bool operator==(const __counted_it& x, default_sentinel_t) { return x.left == 0; }
};
template <class I, class S = I> struct __take_view {
  typename __ftl_steal_t<I>::type b;
  S e;
  long n;
  unsigned long size() const requires(is_same_v<I, S> || sized_sentinel_for<S, I> || requires(const I& i, const S& s) { requires forward_iterator<I> && !__ftl_single_pass_it<I>; i.left; s.e; }) {
    long d = 0;
    if constexpr (!sized_sentinel_for<S, I>) for (I i = b; d < n && i != e; ++i) ++d;
    else d = __ftl_dist(b, e);
    return d < n ? d : n;
  }
  bool empty() const { return n == 0 || b == e; }
  explicit operator bool() const { return !empty(); }
  __ftl_iref<I> front() const { return *b; }
  __ftl_iref<I> back() const { return *__ftl_adv(b, size() - 1); }
  __ftl_iref<I> operator[](long k) const { return *__ftl_adv(b, k); }
  __counted_it<I> begin() const { return __counted_it<I>{b, n}; }
  __counted_end<S> end() const { return __counted_end<S>{e}; }
};
struct __ftl_no_len {
  constexpr __ftl_no_len(long = -1) {}
  constexpr operator long() const { return -1; }
};
template <class I> struct __range_view {
  I b, e;
  __ftl_no_unique_address conditional_t<__ftl_ra<I>, __ftl_no_len, long> n = -1;
  I begin() const { return b; }
  I end() const { return e; }
  unsigned long size() const { return n >= 0 ? (long)n : __ftl_dist(b, e); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return !empty(); }
  __ftl_iref<I> front() const { return *b; }
  __ftl_iref<I> back() const requires __ftl_back_ok<I> { I t = e; --t; return *t; }
  __ftl_iref<I> operator[](long k) const { return *__ftl_adv(b, k); }
};
template <class I> struct __rev_view_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>; using value_type = iter_value_t<I>;
  using difference_type = long;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur;
  I base() const { return cur; }
  __ftl_iref<I> operator*() const { I t = cur; --t; return *t; }
  I operator->() const requires(is_pointer_v<I> || requires(const I& i) { i.operator->(); }) { I t = cur; --t; return t; }
  __rev_view_it& operator++() { --cur; return *this; }
  __rev_view_it operator++(int) { __rev_view_it o = *this; --cur; return o; }
  __rev_view_it& operator--() { ++cur; return *this; }
  __rev_view_it operator--(int) { __rev_view_it o = *this; ++cur; return o; }
  __rev_view_it& operator+=(long n) requires __ftl_ra<I> { cur -= n; return *this; }
  __rev_view_it& operator-=(long n) requires __ftl_ra<I> { cur += n; return *this; }
  __rev_view_it operator+(long n) const requires __ftl_ra<I> { return __rev_view_it{cur - n}; }
  friend __rev_view_it operator+(long n, const __rev_view_it& __i) requires __ftl_ra<I> { return __i + n; }
  __rev_view_it operator-(long n) const requires __ftl_ra<I> { return __rev_view_it{cur + n}; }
  long operator-(const __rev_view_it& o) const requires __ftl_ra<I> { return (long)(o.cur - cur); }
  __ftl_iref<I> operator[](long n) const requires __ftl_ra<I> { return *(*this + n); }
  bool operator<(const __rev_view_it& o) const requires __ftl_ra<I> { return o.cur < cur; }
  __FTL_REL_FROM_LT(__rev_view_it, requires __ftl_ra<I>)
  bool operator!=(const __rev_view_it& o) const { return cur != o.cur; }
  bool operator==(const __rev_view_it& o) const { return cur == o.cur; }
};
template <class I> struct __reverse_view {
  I b, e;
  __rev_view_it<I> begin() const { return __rev_view_it<I>{e}; }
  __rev_view_it<I> end() const { return __rev_view_it<I>{b}; }
  unsigned long size() const { return __ftl_dist(b, e); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return !empty(); }
  __range_view<I> base() const { return __range_view<I>{b, e}; }
  __ftl_iref<I> front() const { I t = e; --t; return *t; }
  __ftl_iref<I> back() const { return *b; }
  __ftl_iref<I> operator[](long k) const { return *__ftl_adv(b, size() - 1 - k); }
};
template <class T> long __iota_dist(T hi, T lo) {
  if constexpr (is_integral_v<T> && sizeof(T) < sizeof(long)) return (long)hi - (long)lo;
  else if constexpr (is_integral_v<T>) return (long)((unsigned long)hi - (unsigned long)lo);
  else return (long)(hi - lo);
}
template <class T> struct __iota_it { using __ftl_vt_deref = void;
  using difference_type = conditional_t<is_integral_v<T> && sizeof(T) < sizeof(int), int, long>;
  static constexpr bool __ftl_ra_v = requires(T a, long n) { a - a; a + n; };
  static constexpr bool __ftl_in1_v = false;
  using value_type = T;
  using iterator_concept = conditional_t<__ftl_ra_v, random_access_iterator_tag,
                                         conditional_t<requires(T t) { --t; }, bidirectional_iterator_tag, forward_iterator_tag>>;
  T v;
  T operator*() const { return v; }
  __iota_it operator++(int) { __iota_it o = *this; ++v; return o; }
  __iota_it& operator+=(long n) { v = (T)(v + n); return *this; }
  __iota_it& operator-=(long n) { v = (T)(v - n); return *this; }
  __iota_it operator+(long n) const { return __iota_it{(T)(v + n)}; }
  friend __iota_it operator+(long n, const __iota_it& __i) { return __i + n; }
  __iota_it operator-(long n) const { return __iota_it{(T)(v - n)}; }
  difference_type operator-(const __iota_it& o) const requires requires(const T& a) { a - a; } { return (difference_type)__iota_dist(v, o.v); }
  T operator[](long n) const { return (T)(v + n); }
  bool operator<(const __iota_it& o) const { return v < o.v; }
  __iota_it& operator++() { ++v; return *this; }
  __iota_it& operator--() requires requires(T t) { --t; } { --v; return *this; }
  __iota_it operator--(int) requires requires(T t) { --t; } { __iota_it __t = *this; --*this; return __t; }
  bool operator!=(const __iota_it& o) const { return v != o.v; }
  bool operator==(const __iota_it& o) const { return v == o.v; }
};
template <class T> struct __iota_view {
  T lo, hi;
  __iota_it<T> begin() const { return __iota_it<T>{lo}; }
  __iota_it<T> end() const { return __iota_it<T>{hi}; }
  auto size() const requires requires(const T& a) { a - a; } {
    if constexpr (is_integral_v<T>) return (make_unsigned_t<decltype(hi - lo)>)__iota_dist(hi, lo);
    else return __iota_dist(hi, lo);
  }
  bool empty() const { return lo == hi; }
  explicit operator bool() const { return lo != hi; }
  T front() const { return lo; }
  T back() const { return (T)(hi - 1); }
  T operator[](long k) const { return (T)(lo + k); }
};
template <class P> using __ftl_ad_arg = conditional_t<is_lvalue_reference_v<P> && is_class_v<remove_reference_t<P>>
                                                          && __ftl_rg<P>, P, decay_t<P>>;
template <template <class> class Ad, bool Fwd = false> struct __ftl_ad_fn {
  template <class P> requires constructible_from<decay_t<P>, P> constexpr auto operator()(P&& p) const { return Ad<decay_t<P>>{static_cast<P&&>(p)}; }
  template <class R, class P> requires constructible_from<decay_t<P>, P> && requires(R&& r, P&& p) { static_cast<R&&>(r) | Ad<__ftl_ad_arg<P>>{static_cast<P&&>(p)}; static_cast<__ftl_src_t<R>>(r) | Ad<__ftl_ad_arg<P>>{static_cast<P&&>(p)}; }
  constexpr auto operator()(R&& r, P&& p) const {
    if constexpr (Fwd) return static_cast<R&&>(r) | Ad<__ftl_ad_arg<P>>{static_cast<P&&>(p)};
    else return static_cast<__ftl_src_t<R>>(r) | Ad<__ftl_ad_arg<P>>{static_cast<P&&>(p)};
  }
};
template <class T> struct __ftl_is_view;
template <class X> concept __ftl_prog_fwd =
    is_class_v<X> && !__ftl_is_view<X>::value && requires(const X& c) { c.begin(); c.end(); }
    && is_same_v<decltype(declval<const X&>().begin()), decltype(declval<const X&>().end())> && forward_iterator<decltype(declval<const X&>().begin())>;
template <class R> concept __ftl_live_ctr = is_lvalue_reference_v<R> && requires(remove_cvref_t<R>& c) { c.clear(); { c.begin() } -> same_as<decltype(c.end())>; };
template <class R> concept __ftl_live_src = __ftl_live_ctr<R> || (is_lvalue_reference_v<R> && __ftl_prog_fwd<remove_cvref_t<R>>);
template <class R, class Ad> struct __ftl_live;
template <class P> struct __filter_ad { using __ftl_ad = void; using __ftl_named = void; P pred;
  template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; }
};
template <class F> struct __transform_ad { using __ftl_ad = void; using __ftl_named = void; F f;
  template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; }
};
struct __take_ad { using __ftl_ad = void; long n; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
struct __drop_ad { using __ftl_ad = void; long n; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R> concept __ftl_bidi_rg = __ftl_bidi_iter<decltype(begin(declval<R&>()))>;
struct __reverse_ad { using __ftl_ad = void;
  int unused;
  template <class R> requires __ftl_bidi_rg<R> && (is_lvalue_reference_v<R> || !is_array_v<remove_reference_t<R>>) constexpr auto operator()(R&& r) const {
    if constexpr (__ftl_pview<R> || __ftl_moved_src<R> || __ftl_lv_view<R> || requires { typename remove_cvref_t<R>::__ftl_subrange; }) return static_cast<R&&>(r) | *this;
    else if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __reverse_ad>(r, *this);
    else if constexpr (is_array_v<remove_reference_t<R>>) return __mk_reverse(r + 0, r + extent_v<remove_reference_t<R>>);
    else if constexpr (!is_lvalue_reference_v<R>) return static_cast<R&&>(r) | *this;
    else return __ftl_rev_of(r);
  }
};
template <class I, unsigned long N> struct __elements_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>; using __ftl_vt_deref = void;
  using difference_type = long;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur;
  using __R = conditional_t<__ftl_lv_it<I>, remove_reference_t<decltype(get<N>(*declval<I&>()))>&,
                            remove_cvref_t<decltype(get<N>(*declval<I&>()))>>;
  __R operator*() const { return get<N>(*cur); }
  __elements_it& operator++() { ++cur; return *this; }
  __elements_it& operator--() requires __ftl_bidi_iter<I> { --cur; return *this; }
  __elements_it operator--(int) requires __ftl_bidi_iter<I> { __elements_it __t = *this; --*this; return __t; }
  __elements_it operator++(int) { __elements_it o = *this; ++cur; return o; }
  __elements_it& operator+=(long n) { cur += n; return *this; }
  __elements_it& operator-=(long n) { cur -= n; return *this; }
  __elements_it operator+(long n) const { return __elements_it{cur + n}; }
  friend __elements_it operator+(long n, const __elements_it& __i) { return __i + n; }
  __elements_it operator-(long n) const { return __elements_it{cur - n}; }
  long operator-(const __elements_it& o) const requires __ftl_ra<I> { return cur - o.cur; }
  __R operator[](long n) const requires __ftl_ra<I> { return get<N>(cur[n]); }
  bool operator==(const __elements_it& o) const { return cur == o.cur; }
  bool operator!=(const __elements_it& o) const { return cur != o.cur; }
  bool operator<(const __elements_it& o) const { return cur < o.cur; }
};
template <class I, unsigned long N> struct __elements_view {
  I b, e;
  __elements_it<I, N> begin() const { return __elements_it<I, N>{b}; }
  __elements_it<I, N> end() const { return __elements_it<I, N>{e}; }
  unsigned long size() const { return __ftl_dist(b, e); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return !empty(); }
  auto front() const { return *begin(); }
  auto operator[](long k) const { return *__elements_it<I, N>{__ftl_adv(b, k)}; }
};
template <unsigned long N, class R> auto __mk_elements(R&& r) {
  return __elements_view<decltype(begin(r)), N>{begin(r), end(r)};
}
template <class I, class S, bool Bidi = true> struct __ftl_common_it {
  static constexpr bool __ftl_lazy_v = Bidi && bidirectional_iterator<I>; static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I> || !sized_sentinel_for<S, I>; using __ftl_vt_deref = void;
  using difference_type = long;
  using iterator_category = conditional_t<forward_iterator<I> && is_reference_v<iter_reference_t<I>>, forward_iterator_tag, input_iterator_tag>;
  using iterator_concept = conditional_t<__ftl_lazy_v, bidirectional_iterator_tag, conditional_t<forward_iterator<I>, forward_iterator_tag, input_iterator_tag>>;
  using value_type = iter_value_t<I>;
  using reference = __ftl_iref<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  typename __ftl_steal_t<I>::type it;
  S s;
  bool at_end;
  __ftl_iref<I> operator*() const { return *it; }
  auto operator->() const requires copyable<I> && (is_pointer_v<I> || requires(const I& i) { i.operator->(); }
                                                  || is_reference_v<iter_reference_t<I>> || constructible_from<value_type, iter_reference_t<I>>) {
    struct P { value_type v; const value_type* operator->() const { return std::addressof(v); } };
    if constexpr (is_pointer_v<I> || requires(const I& i) { i.operator->(); }) return it;
    else if constexpr (is_reference_v<iter_reference_t<I>>) return std::addressof(*it);
    else return P{*it};
  }
  __ftl_common_it& operator++() { ++it; return *this; }
  __ftl_common_it& operator--() requires __ftl_lazy_v { if (at_end) __ftl_unresolved_end(); --it; return *this; }
  __ftl_common_it operator--(int) requires __ftl_lazy_v { __ftl_common_it o = *this; --*this; return o; }
  auto operator++(int) {
    if constexpr (forward_iterator<I>) { __ftl_common_it o = *this; ++it; return o; }
    else ++it;
  }
  bool operator==(const __ftl_common_it& o) const {
    if (at_end != o.at_end) return at_end ? o.it == s : it == o.s;
    if constexpr (requires { it == o.it; }) return at_end || it == o.it;
    else return at_end;
  }
  bool operator!=(const __ftl_common_it& o) const { return !(*this == o); }
  friend constexpr decltype(auto) iter_move(const __ftl_common_it& i) noexcept(noexcept(__ranges_iter_move(declval<const I&>()))) {
    return __ranges_iter_move(i.it);
  }
  friend constexpr void iter_swap(const __ftl_common_it& x, const __ftl_common_it& y) noexcept(__ftl_iswap_nx<I, I>())
    requires indirectly_swappable<I> { __ranges_iter_swap(x.it, y.it); }
};
template <class R> concept __ftl_sent_r = !is_same_v<decltype(begin(declval<R&>())), decltype(end(declval<R&>()))>;
template <bool Bidi = true, class R> auto __ftl_cmn(R& r) {
  using I = decltype(begin(r));
  using S = decltype(end(r));
  I b = begin(r);
  S e = end(r);
  if constexpr (random_access_iterator<I> && sized_sentinel_for<S, I>) return __range_view<I>{b, b + (e - b)};
  else return __range_view<__ftl_common_it<I, S, Bidi>>{{b, e, false}, {b, e, true}};
}
template <class I, class P> __filter_view<I, P> __mk_filter(I b, I e, P p) { return __filter_view<I, P>{b, e, static_cast<P&&>(p)}; }
template <class I, class F> __transform_view<I, F> __mk_transform(I b, I e, F f) { return __transform_view<I, F>{b, e, static_cast<F&&>(f)}; }
template <class I, class S> auto __mk_take(I b, S e, long n) {
  if constexpr (__ftl_ra<I> && (is_same_v<I, S> || sized_sentinel_for<S, I>)) {
    long d = (long)(e - b);
    return __range_view<I>{b, b + (d < n ? d : n)};
  } else return __take_view<I, S>{b, e, n};
}
template <class I> __range_view<I> __mk_drop(I b, I e, long n) {
  if constexpr (__ftl_ra<I>) {
    long d = (long)(e - b);
    b += n < d ? n : d;
  } else {
    for (long i = 0; i < n && b != e; i++) ++b;
  }
  return __range_view<I>{b, e};
}
template <class I> __reverse_view<I> __mk_reverse(I b, I e) { return __reverse_view<I>{b, e}; }
template <class I> __range_view<I> __ftl_rev_of(const __reverse_view<I>& r) { return __range_view<I>{r.b, r.e}; }
template <class T> constexpr bool __ftl_is_std_array = false;
template <class T, unsigned long N> constexpr bool __ftl_is_std_array<array<T, N>> = true;
template <class R> concept __ftl_container = requires(R& r) { typename R::iterator; r.clear(); } || __ftl_is_std_array<R>;
template <class T> constexpr bool __ftl_named_src_v = __ftl_container<T>;
template <class C, class A> constexpr bool __ftl_named_src_v<__ftl_owning<C, A>> = true;
template <class R> concept __ftl_named_src = __ftl_named_src_v<remove_cvref_t<R>>;
template <class R> concept __ftl_tk_named = (__ftl_named_src<R> || __ftl_live_src<R> || __ftl_pview<R> || __ftl_owned_view<R>) && !__ftl_owned_container<R> && !__ftl_sp<R>
    && !requires { typename remove_cvref_t<R>::__ftl_dyn; } && !requires { typename remove_cvref_t<R>::__ftl_unsized; }
    && ((__ftl_ra<decltype(begin(declval<R&>()))> && !__ftl_sent_r<R>) || __ftl_live_src<R> || __ftl_pview<R> || __ftl_owned_view<R> || __ftl_lv_view<R>)
    || (is_lvalue_reference_v<R> && __ranges_disable_sized_range<remove_cvref_t<R>>);
template <class R> concept __ftl_tk_lib = !__ftl_tk_named<const R&>;
template <class R> __ranges_ref_view<R> operator|(__ftl_live<R, __reverse_ad> r, __reverse_ad) { return __ranges_ref_view<R>(*r.__r); }
template <class R> constexpr auto& __ftl_iterable(const R& r) {
  if constexpr (requires { r.begin(); }) return r;
  else return const_cast<R&>(r);
}
template <class R> auto __ftl_rev_of(const R& r) {
  if constexpr (__ftl_container<R>) return __ftl_live<const R, __reverse_ad>(r, {});
  else if constexpr (auto& x = __ftl_iterable(r); !is_same_v<decltype(x.begin()), decltype(x.end())> || __ftl_lazy_end<decltype(x.begin())>) {
    auto b = x.begin();
    return __mk_reverse(b, __ranges_next(b, x.end()));
  } else return __mk_reverse(__ftl_iterable(r).begin(), __ftl_iterable(r).end());
}
template <class I, class S, class P> auto __mk_filter(I b, S e, P p) requires (!is_same_v<I, S>) {
  using C = __ftl_common_it<I, S>;
  return __filter_view<C, P>{C{b, e, false}, C{b, e, true}, p};
}
template <class I, class S, class F> auto __mk_transform(I b, S e, F f) requires (!is_same_v<I, S>) {
  using C = __ftl_common_it<I, S>;
  return __transform_view<C, F>{C{b, e, false}, C{b, e, true}, f};
}
template <class I, class S> auto __mk_drop(I b, S e, long n) requires (!is_same_v<I, S>) {
  using C = __ftl_common_it<I, S>;
  for (long i = 0; i < n && !(b == e); i++) ++b;
  return __range_view<C>{C{b, e, false}, C{b, e, true}};
}
template <class R, class F> struct __ftl_tr_ref {
  const R* r;
  __ftl_mbox<F> f;
  using __V = __transform_view<decltype(declval<const R&>().begin()), F>;
  __V __v() const { return __V{r->begin(), r->end(), f}; }
  auto begin() const { return __v().begin(); }
  auto end() const { return __v().end(); }
  unsigned long size() const requires requires(const R& x) { x.size(); } { return r->size(); }
  bool empty() const { return r->begin() == r->end(); }
  explicit operator bool() const { return !empty(); }
  decltype(auto) front() const { return __v().front(); }
  decltype(auto) back() const { return __v().back(); }
  decltype(auto) operator[](long n) const { return __v()[n]; }
  __ranges_ref_view<R> base() const { return __ranges_ref_view<R>(*const_cast<R*>(r)); }
};
template <class R, class F> requires __ftl_rg<R> auto __ftl_lib_transform(R& r, F f) {
  using X = remove_const_t<R>;
  if constexpr (requires(X& c) { typename X::iterator; c.clear(); c.size(); } || __ftl_prog_fwd<X>)
    return __ftl_tr_ref<X, F>{&r, static_cast<F&&>(f)};
  else return __mk_transform(r.begin(), r.end(), static_cast<F&&>(f));
}
template <class R, class F> requires(__ftl_rg<R> && __ftl_sp<R>) auto operator|(const R& r, __transform_ad<F> a) { return __mk_transform(const_cast<R&>(r).begin(), const_cast<R&>(r).end(), a.f); }
template <class R, class P> requires(__ftl_rg<R> && __ftl_sp<R>) auto operator|(const R& r, __filter_ad<P> a) { return __mk_filter(const_cast<R&>(r).begin(), const_cast<R&>(r).end(), a.pred); }
template <class R> requires(__ftl_rg<R> && __ftl_tk_lib<R>) auto operator|(const R& r, __take_ad a) { return __mk_take(const_cast<R&>(r).begin(), const_cast<R&>(r).end(), a.n); }
template <class R> requires(__ftl_rg<R> && __ftl_tk_lib<R>) auto operator|(const R& r, __drop_ad a) { return __mk_drop(const_cast<R&>(r).begin(), const_cast<R&>(r).end(), a.n); }
inline string_view operator|(string_view s, __take_ad a) { return s.substr(0, a.n < 0 ? 0 : (unsigned long)a.n); }
inline string_view operator|(string_view s, __drop_ad a) { return s.substr(a.n < 0 ? 0 : a.n < (long)s.size() ? (unsigned long)a.n : s.size()); }
template <class S> concept __ftl_is_span = requires { typename S::__ftl_dyn; };
template <class R> concept __ftl_nonconst_it = !is_const_v<R> && !__ftl_is_span<R>
    && (!requires(const R& c) { c.begin(); } || !is_same_v<decltype(declval<R&>().begin()), decltype(declval<const R&>().begin())>);
template <class R> requires(__ftl_rg<R> && __ftl_nonconst_it<R> && !__ftl_tk_named<R&>) auto operator|(R& r, __take_ad a) {
  return __mk_take(r.begin(), r.end(), a.n);
}
template <class R> requires(__ftl_rg<R> && __ftl_nonconst_it<R> && !__ftl_tk_named<R&>) auto operator|(R& r, __drop_ad a) {
  return __mk_drop(r.begin(), r.end(), a.n);
}
template <class S> requires(__ftl_rg<S> && __ftl_tk_lib<S> && __ftl_is_span<S>) auto operator|(const S& s, __take_ad a) {
  return typename S::__ftl_dyn(s.data(), a.n < 0 ? 0 : a.n < (long)s.size() ? a.n : (long)s.size());
}
template <class S> requires(__ftl_rg<S> && __ftl_tk_lib<S> && __ftl_is_span<S>) auto operator|(const S& s, __drop_ad a) {
  long k = a.n < 0 ? 0 : a.n < (long)s.size() ? a.n : (long)s.size();
  return typename S::__ftl_dyn(s.data() + k, (long)s.size() - k);
}
template <class R> constexpr bool __ftl_rev_named_f();
template <class R> requires(__ftl_rg<R> && __ftl_bidi_rg<R> && !__ftl_rev_named_f<const R&>() && !__ftl_owner<const R&>) auto operator|(const R& r, __reverse_ad a) { return __ftl_rev_of(r); }
template <class R> requires(__ftl_rg<R> && __ftl_container<R> && __ftl_bidi_rg<R> && __ftl_nonconst_it<R> && !__ftl_rev_named_f<const R&>())
auto operator|(R& r, __reverse_ad a) { return __ftl_live<R, __reverse_ad>(r, a); }
__take_ad __views_take(long n) { return __take_ad{n}; }
__drop_ad __views_drop(long n) { return __drop_ad{n}; }
template <class I, bool Sz = false> struct __subrange_view;
template <class I, bool Chunk = false> struct __stride_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>; using value_type = conditional_t<Chunk, __subrange_view<I>, iter_value_t<I>>;
  using difference_type = long;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur, last;
  long n, miss;
  const I& base() const { return cur; }
  template <class J> requires(!is_same_v<J, I> && is_convertible_v<I, J>) operator __stride_it<J, Chunk>() const { return {cur, last, n, miss}; }
  I __next() const {
    if constexpr (__ftl_ra<I>) {
      long d = (long)(last - cur);
      return cur + (n < d ? n : d);
    } else {
      I i = cur;
      for (long k = 0; k < n && i != last; ++k) ++i;
      return i;
    }
  }
  using __ref = conditional_t<Chunk, __subrange_view<I>, __ftl_iref<I>>;
  __ref operator*() const {
    if constexpr (Chunk) return __subrange_view<I>{cur, __next()};
    else return *cur;
  }
  friend decltype(auto) iter_move(const __stride_it& i) requires(!Chunk) { return __ftl_imove(i.cur); }
  friend void iter_swap(const __stride_it& a, const __stride_it& b) requires(!Chunk && indirectly_swappable<I>) { __ranges_iter_swap(a.cur, b.cur); }
  __stride_it& operator++() {
    if constexpr (__ftl_ra<I>) {
      long left = (long)(last - cur);
      if (left < n) cur = last, miss = n - left;
      else cur += n, miss = 0;
    } else {
      long k = 0;
      for (; k < n && cur != last; ++k) ++cur;
      miss = n - k;
    }
    return *this;
  }
  __stride_it operator++(int) { __stride_it o = *this; ++*this; return o; }
  __stride_it& operator--() requires __ftl_bidi_iter<I> {
    if constexpr (__ftl_lazy_end<I>) if (miss < 0) __ftl_unresolved_end();
    if constexpr (__ftl_ra<I>) cur -= n - miss;
    else for (long k = miss; k < n; ++k) --cur;
    miss = 0;
    return *this;
  }
  __stride_it operator--(int) requires __ftl_bidi_iter<I> { __stride_it o = *this; --*this; return o; }
  __stride_it& operator+=(long k) requires __ftl_ra<I> {
    if (k > 0) {
      long left = (long)(last - cur);
      if (left < k * n) cur = last, miss = k * n - left;
      else cur += k * n, miss = 0;
    } else if (k < 0) cur += k * n + miss, miss = 0;
    return *this;
  }
  __stride_it& operator-=(long k) requires __ftl_ra<I> { return *this += -k; }
  __stride_it operator+(long k) const requires __ftl_ra<I> { __stride_it t = *this; t += k; return t; }
  friend __stride_it operator+(long k, const __stride_it& __i) requires __ftl_ra<I> { return __i + k; }
  __stride_it operator-(long k) const requires __ftl_ra<I> { __stride_it t = *this; t += -k; return t; }
  long operator-(const __stride_it& o) const requires __ftl_ra<I> { return ((long)(cur - o.cur) + miss - o.miss) / n; }
  __ref operator[](long k) const requires __ftl_ra<I> { return *(*this + k); }
  bool operator<(const __stride_it& o) const requires __ftl_ra<I> { return cur < o.cur; }
  __FTL_REL_FROM_LT(__stride_it, requires __ftl_ra<I>)
  bool operator!=(const __stride_it& o) const { return cur != o.cur; }
  bool operator==(const __stride_it& o) const { return cur == o.cur; }
};
template <class I> using __chunk_it = __stride_it<I, true>;
template <class I> struct __stride_view {
  I b, e;
  long n;
  __stride_it<I> begin() const { return __stride_it<I>{b, e, n, 0}; }
  __stride_it<I> end() const {
    if constexpr (__ftl_bidi_iter<I> && !__ftl_lazy_end<I>) return __stride_it<I>{e, e, n, (n - __ftl_dist(b, e) % n) % n};
    else return __stride_it<I>{e, e, n, -1};
  }
  unsigned long size() const { long d = __ftl_dist(b, e); return d / n + (d % n != 0); }
  decltype(auto) front() const { return *begin(); }
  decltype(auto) back() const requires __ftl_back_ok<I> { return *--end(); }
  decltype(auto) operator[](long k) const requires __ftl_ra<I> { return begin()[k]; }
  bool empty() const { return b == e; }
  explicit operator bool() const { return b != e; }
  long stride() const { return n; }
};
struct __stride_ad { using __ftl_ad = void; long n; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R> requires(__ftl_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __stride_ad a) {
  if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __stride_ad>(r, a);
  else if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r) | a;
  else return __stride_view<decltype(begin(r))>{begin(r), end(r), a.n};
}
__stride_ad __views_stride(long n) { return __stride_ad{n}; }
constexpr __reverse_ad __views_reverse = {};
template <class T> requires weakly_incrementable<T> && copyable<T> __iota_view<T> __ftl_iota(T lo, T hi) { return __iota_view<T>{lo, hi}; }
template <class T> struct __iota_unb_int : __iota_view<T> {
  using __ftl_unsized = void;
  using __ftl_uncommon = void;
};
template <class T> struct __iota_take : __range_view<__iota_it<T>> {
  using __ftl_unsized = void;
  using __ftl_uncommon = void;
  __range_view<__iota_it<T>> __ftl_common() const { return *this; }
};
template <class T> __iota_take<T> operator|(const __iota_unb_int<T>& r, __take_ad a) {
  long d = r.size();
  return __iota_take<T>{{r.begin(), r.begin() + (a.n < 0 ? 0 : a.n < d ? a.n : d)}};
}
template <class T> requires weakly_incrementable<T> && copyable<T> auto __ftl_iota(T lo) {
  if constexpr (is_integral_v<T> && is_signed_v<T> && sizeof(T) >= sizeof(int)) {
    T mx = T(((unsigned long)1 << (sizeof(T) * 8 - 1)) - 1);
    unsigned long room = (unsigned long)mx - (unsigned long)lo, lim = ~0ul >> 1;
    return __iota_unb_int<T>{{lo, T((unsigned long)lo + (room < lim ? room : lim))}};
  } else return __ranges_iota_view<T>(lo);
}
template <class T, class U> requires(!is_same_v<T, U> && is_same_v<U, unreachable_sentinel_t>)
auto __ftl_iota(T lo, U) { return __ftl_iota(lo); }
template <class T, class U> requires(!is_same_v<T, U> && !is_same_v<U, unreachable_sentinel_t> && requires(T t, U u) { __ranges_iota_view(t, u); })
auto __ftl_iota(T lo, U hi) { return __ranges_iota_view(lo, hi); }
struct __views_iota_fn {
  template <class... A> requires requires(A... a) { __ftl_iota(a...); } constexpr auto operator()(A... a) const { return __ftl_iota(a...); }
};
inline constexpr __views_iota_fn __views_iota{};
template <class R> concept __ftl_vrng = requires(R& r) { begin(r); };
template <class I, bool Sz> struct __subrange_view {
  static constexpr bool __st = Sz;
  I b, e;
  I begin() const { return b; }
  I end() const { return e; }
  bool empty() const { return b == e; }
  explicit operator bool() const { return b != e; }
  unsigned long size() const { return __ftl_dist(b, e); }
  __ftl_iref<I> front() const { return *b; }
  __ftl_iref<I> back() const requires __ftl_back_ok<I> { I t = e; --t; return *t; }
  __ftl_iref<I> operator[](long k) const { return *__ftl_adv(b, k); }
  auto data() const {
    if constexpr (is_pointer_v<I>) return b;
    else return &*b;
  }
  explicit operator string_view() const requires is_convertible_v<I, const char*> { return string_view(b, e); }
};
template <class I> __subrange_view<I> __ftl_mk_sv(I b, I e) { return __subrange_view<I>{b, e}; }
template <class I, class P, class S = I> struct __take_while_end {
  S e;
  const P* pred = nullptr;
  friend bool operator==(const I& i, const __take_while_end& s) { return i == s.e || !invoke(*s.pred, *i); }
  friend bool operator==(const __take_while_end& s, const I& i) { return i == s; }
  friend bool operator!=(const I& i, const __take_while_end& s) { return !(i == s); }
  friend bool operator!=(const __take_while_end& s, const I& i) { return !(i == s); }
};
template <class I, class P, class S = I> struct __take_while_view {
  I b;
  S e;
  __ftl_mbox<P> __p;
  const P& pred() const { return __p; }
  I begin() const { return b; }
  __take_while_end<I, P, S> end() const { return __take_while_end<I, P, S>{e, &__p}; }
  decltype(auto) front() const { return *b; }
  I data() const requires is_pointer_v<I> { return b; }
  bool empty() const { return b == e || !invoke(__p, *b); }
  explicit operator bool() const { return !empty(); }
};
template <class P> struct __take_while_ad { using __ftl_ad = void; P pred; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class I, class P> auto __mk_take_while(I b, I e, P p) { return __take_while_view<I, P>{b, e, p}; }
template <class I, class S, class P> auto __mk_take_while(I b, S e, P p) requires (!is_same_v<I, S>) {
  using C = __ftl_common_it<I, S>;
  if constexpr (forward_iterator<I>) return __take_while_view<I, P, S>{b, e, p};
  else return __take_while_view<C, P>{C{b, e, false}, C{b, e, true}, p};
}
template <class R, class P> auto __ftl_tw_named(R& r, P p);
template <class R, class P> requires(__ftl_rg<R> && !__ftl_owner<R> && requires(const P& f, R& x) { invoke(f, *begin(x)); })
auto operator|(R&& r, __take_while_ad<P> a) {
  if constexpr (__ftl_live_src<R>) return __ftl_tw_named(r, a.pred);
  else return __mk_take_while(begin(r), end(r), a.pred);
}
inline constexpr __ftl_ad_fn<__take_while_ad> __views_take_while{};
template <class P> struct __drop_while_ad { using __ftl_ad = void; P pred; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R, class P> auto __ftl_dw_named(R&& r, P p);
template <class R, class P> requires(__ftl_rg<R> && !__ftl_owner<R> && requires(const P& f, R& x) { invoke(f, *begin(x)); })
auto operator|(R&& r, __drop_while_ad<P> a) {
  if constexpr (__ftl_live_src<R>) return __ftl_dw_named(r, a.pred);
  else if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r) | a;
  else if constexpr (__ftl_single_pass_it<decltype(begin(r))> && !__ftl_sp<R>) return __ftl_dw_named(static_cast<R&&>(r), a.pred);
  else {
    auto b = begin(r), e = end(r);
    while (b != e && invoke(a.pred, *b)) ++b;
    return __ftl_mk_sv(b, e);
  }
}
inline constexpr __ftl_ad_fn<__drop_while_ad> __views_drop_while{};
inline constexpr __ftl_ad_fn<__filter_ad, true> __views_filter{};
inline constexpr __ftl_ad_fn<__transform_ad, true> __views_transform{};
template <class R> auto __views_take(R&& r, long n) requires __ftl_vrng<R> {
  if constexpr (__ftl_moved_src<R>) return static_cast<R&&>(r) | __take_ad{n};
  else if constexpr (is_same_v<remove_cvref_t<R>, string_view> || __ftl_is_span<remove_cvref_t<R>>
                     || requires { typename remove_cvref_t<R>::__ftl_unsized; })
    return r | __take_ad{n};
  else if constexpr (__ftl_tk_named<R>) return static_cast<R&&>(r) | __take_ad{n};
  else return __mk_take(begin(r), end(r), n);
}
template <class T, class S> struct __istream_it {
  using iterator_concept = input_iterator_tag;
  using value_type = T;
  using difference_type = long;
  S* s = nullptr;
  mutable T v{};
  T& operator*() const { return v; }
  __istream_it& operator++() {
    *s >> v;
    return *this;
  }
  void operator++(int) { ++*this; }
  bool __at_end() const { return !s || s->fail(); }
  bool operator==(const __istream_it& o) const { return __at_end() == o.__at_end(); }
  bool operator!=(const __istream_it& o) const { return __at_end() != o.__at_end(); }
  bool operator==(default_sentinel_t) const { return __at_end(); }
};
template <class V, class C, class Tr = char_traits<C>>
  requires movable<V> && default_initializable<V> && requires(basic_istream<C, Tr>& s, V& v) { s >> v; }
struct __ranges_basic_istream_view {
  static constexpr bool __ftl_const_exact = true;
  using __ftl_uncommon = void;
  using __b = __istream_it<V, basic_istream<C, Tr>>;
  struct __it : __b {
    __it(__b&& b) : __b(static_cast<__b&&>(b)) {}
    __it(__it&&) = default;
    __it& operator=(__it&&) = default;
    __it& operator++() { __b::operator++(); return *this; }
    void operator++(int) { __b::operator++(); }
  };
  basic_istream<C, Tr>* __st;
  constexpr explicit __ranges_basic_istream_view(basic_istream<C, Tr>& s) : __st(&s) {}
  __it begin() {
    __b it{__st};
    *__st >> it.v;
    return it;
  }
  default_sentinel_t end() const noexcept { return {}; }
};
template <class V> using __ranges_istream_view = __ranges_basic_istream_view<V, char>;
template <class V> using __ranges_wistream_view = __ranges_basic_istream_view<V, wchar_t>;
template <class T> struct __views_istream_fn {
  template <class S> requires(!is_const_v<S>) auto operator()(S& s) const {
    return __ranges_basic_istream_view<T, typename S::char_type, typename S::traits_type>(s);
  }
};
template <class T> inline constexpr __views_istream_fn<T> __views_istream{};
template <class R> auto __views_drop(R&& r, long n) requires __ftl_vrng<R> {
  if constexpr (__ftl_moved_src<R>) return static_cast<R&&>(r) | __drop_ad{n};
  else if constexpr (is_same_v<remove_cvref_t<R>, string_view> || __ftl_is_span<remove_cvref_t<R>>) return r | __drop_ad{n};
  else if constexpr (__ftl_tk_named<R>) return static_cast<R&&>(r) | __drop_ad{n};
  else return __mk_drop(begin(r), end(r), n);
}
template <class R> auto __views_stride(R&& r, long n) requires __ftl_vrng<R> { return static_cast<__ftl_src_t<R>>(r) | __stride_ad{n}; }
template <class I, bool K = true> struct __enumerate_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = !K || __ftl_lazy_end<I>;
  using D = iter_difference_t<I>;
  using value_type = tuple<D, iter_value_t<I>>;
  friend auto iter_move(const __enumerate_it& x) { return tuple<D, iter_rvalue_reference_t<I>>(x.i, __ftl_imove(x.cur)); }
  D index() const { return i; }
  template <class J> requires(!is_same_v<J, I> && is_convertible_v<I, J>) operator __enumerate_it<J, K>() const { return {cur, i}; }
  using difference_type = D;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur;
  D i;
  auto operator*() const { return tuple<D, __ftl_iref<I>>{i, *cur}; }
  __enumerate_it& operator++() { ++cur; ++i; return *this; }
  __enumerate_it operator++(int) { __enumerate_it o = *this; ++cur; ++i; return o; }
  __enumerate_it& operator--() requires __ftl_bidi_iter<I> { if constexpr (!K) if (i < 0) __ftl_unresolved_end(); --cur; --i; return *this; }
  __enumerate_it operator--(int) requires __ftl_bidi_iter<I> { __enumerate_it o = *this; --*this; return o; }
  __enumerate_it& operator+=(long n) requires __ftl_ra<I> { cur += n; i += n; return *this; }
  __enumerate_it& operator-=(long n) requires __ftl_ra<I> { cur -= n; i -= n; return *this; }
  __enumerate_it operator+(long n) const requires __ftl_ra<I> { return __enumerate_it{cur + n, (D)(i + n)}; }
  friend __enumerate_it operator+(long n, const __enumerate_it& __i) requires __ftl_ra<I> { return __i + n; }
  __enumerate_it operator-(long n) const requires __ftl_ra<I> { return __enumerate_it{cur - n, (D)(i - n)}; }
  D operator-(const __enumerate_it& o) const requires __ftl_ra<I> { return (D)(cur - o.cur); }
  auto operator[](long n) const requires __ftl_ra<I> { return *(*this + n); }
  bool operator<(const __enumerate_it& o) const requires __ftl_ra<I> { return cur < o.cur; }
  __FTL_REL_FROM_LT(__enumerate_it, requires __ftl_ra<I>)
  bool operator==(const __enumerate_it& o) const { return cur == o.cur; }
  bool operator!=(const __enumerate_it& o) const { return !(cur == o.cur); }
};
template <class I, bool K = true> struct __enumerate_view {
  I b, e;
  long n = -1;
  __enumerate_it<I, K> begin() const { return __enumerate_it<I, K>{b, 0}; }
  __enumerate_it<I, K> end() const {
    if constexpr (__ftl_ra<I>) return __enumerate_it<I, K>{e, (iter_difference_t<I>)(e - b)};
    else return __enumerate_it<I, K>{e, (iter_difference_t<I>)n};
  }
  auto operator[](long k) const requires __ftl_ra<I> { return *(begin() + k); }
  unsigned long size() const { return __ftl_dist(b, e); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return !empty(); }
  decltype(auto) front() const { return *begin(); }
  decltype(auto) back() const requires(K && __ftl_back_ok<I>) { return *--end(); }
};
template <class R> auto __ftl_mk_enumerate(R& r) {
  using I = decltype(begin(r));
  if constexpr (!__ftl_ra<I> && !__ftl_lazy_end<I> && requires(I i) { --i; (long)r.size(); }) return __enumerate_view<I>{begin(r), end(r), (long)r.size()};
  else return __enumerate_view<I, __ftl_ra<I> || !__ftl_bidi_iter<I>>{begin(r), end(r)};
}
struct __enumerate_ad { using __ftl_ad = void;
  template <class R> auto operator()(R&& r) const {
    if constexpr (__ftl_moved_src<R> || __ftl_owner<R>) return static_cast<R&&>(r) | *this;
    else if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __enumerate_ad>(r, *this);
    else if constexpr (__ftl_sent_r<R>) { auto c = __ftl_cmn(r); return __ftl_mk_enumerate(c); }
    else return __ftl_mk_enumerate(r);
  }
};
template <class R> requires(__ftl_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __enumerate_ad a) { return a(r); }
constexpr __enumerate_ad __views_enumerate;
template <class... I, unsigned long... K> auto __ftl_tup_imove(const tuple<I...>& c, index_sequence<K...>) { return tuple<iter_rvalue_reference_t<I>...>(__ftl_imove(get<K>(c))...); }
template <class... I, unsigned long... K> void __ftl_tup_iswap(const tuple<I...>& a, const tuple<I...>& b, index_sequence<K...>) { (__ranges_iter_swap(get<K>(a), get<K>(b)), ...); }
#define __FTL_TUP_IMOVE(T)                                                                                     \
  using value_type = tuple<iter_value_t<I>...>;                                                                \
  friend auto iter_move(const T& i) { return __ftl_tup_imove(i.c, make_index_sequence<sizeof...(I)>{}); }      \
  friend void iter_swap(const T& a, const T& b) requires(indirectly_swappable<I> && ...) {                       \
    __ftl_tup_iswap(a.c, b.c, make_index_sequence<sizeof...(I)>{});                                           \
  }
template <class... I> struct __zip_it { __FTL_TUP_IMOVE(__zip_it) static constexpr bool __ftl_unsz_v = (false || ... || __ftl_unsized_it<I>);
  using difference_type = long;
  static constexpr bool __ftl_ra_v = (true && ... && __ftl_ra<I>);
  static constexpr bool __ftl_lazy_v = (false || ... || __ftl_lazy_end<I>) || (sizeof...(I) > 1 && !__ftl_ra_v);
  static constexpr bool __ftl_in1_v = (false || ... || __ftl_single_pass_it<I>);
  tuple<I...> c, e;
  template <unsigned long... K> auto __deref(index_sequence<K...>) const { return tuple<__ftl_iref<I>...>{*get<K>(c)...}; }
  template <unsigned long... K> void __inc(index_sequence<K...>) { ((void)++get<K>(c), ...); }
  template <unsigned long... K> void __dec(index_sequence<K...>) { ((void)--get<K>(c), ...); }
  template <unsigned long... K> void __add(long n, index_sequence<K...>) { ((void)(get<K>(c) += n), ...); }
  __zip_it& operator--() requires(true && ... && __ftl_bidi_iter<I>) { __dec(make_index_sequence<sizeof...(I)>{}); return *this; }
  __zip_it operator--(int) requires(true && ... && __ftl_bidi_iter<I>) { __zip_it o = *this; --*this; return o; }
  __zip_it operator++(int) { __zip_it o = *this; ++*this; return o; }
  __zip_it& operator+=(long n) requires __ftl_ra_v { __add(n, make_index_sequence<sizeof...(I)>{}); return *this; }
  __zip_it& operator-=(long n) requires __ftl_ra_v { __add(-n, make_index_sequence<sizeof...(I)>{}); return *this; }
  __zip_it operator+(long n) const requires __ftl_ra_v { __zip_it t = *this; t += n; return t; }
  friend __zip_it operator+(long n, const __zip_it& __i) requires __ftl_ra_v { return __i + n; }
  __zip_it operator-(long n) const requires __ftl_ra_v { __zip_it t = *this; t += -n; return t; }
  long operator-(const __zip_it& o) const requires __ftl_ra_v {
    if constexpr (sizeof...(I) == 0) return 0;
    else return (long)(get<0>(c) - get<0>(o.c));
  }
  auto operator[](long n) const requires __ftl_ra_v { return *(*this + n); }
  bool operator<(const __zip_it& o) const requires __ftl_ra_v { return get<0>(c) < get<0>(o.c); }
  __FTL_REL_FROM_LT(__zip_it, requires __ftl_ra_v)
  template <unsigned long... K> bool __eq(const __zip_it& o, index_sequence<K...>) const { return sizeof...(K) == 0 || (false || ... || (get<K>(c) == get<K>(o.c))); }
  auto operator*() const { return __deref(make_index_sequence<sizeof...(I)>{}); }
  __zip_it& operator++() { __inc(make_index_sequence<sizeof...(I)>{}); return *this; }
  bool operator==(const __zip_it& o) const {
    if constexpr (__ftl_ra_v && sizeof...(I) > 0) return get<0>(c) == get<0>(o.c);
    else return __eq(o, make_index_sequence<sizeof...(I)>{});
  }
  bool operator!=(const __zip_it& o) const { return !(*this == o); }
};
template <class... I> struct __zip_view {
  static constexpr bool __ftl_uncommon_v =
      sizeof...(I) > 1 && (true && ... && __ftl_bidi_iter<I>) && !(true && ... && __ftl_ra<I>);
  tuple<I...> b, e;
  template <unsigned long... K> long __size(index_sequence<K...>) const {
    long n = -1;
    auto least = [&](long d) { if (n < 0 || d < n) n = d; };
    (least(__ftl_dist(get<K>(b), get<K>(e))), ...);
    return n < 0 ? 0 : n;
  }
  template <unsigned long... K> auto __at(long k, index_sequence<K...>) const { return *__zip_it<I...>{tuple<I...>{__ftl_adv(get<K>(b), k)...}, e}; }
  __zip_it<I...> begin() const { return __zip_it<I...>{b, e}; }
  __zip_it<I...> end() const {
    if constexpr ((true && ... && __ftl_ra<I>)) return begin() + size();
    else return __zip_it<I...>{e, e};
  }
  unsigned long size() const { return __size(make_index_sequence<sizeof...(I)>{}); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
  auto front() const { return *begin(); }
  auto back() const requires((true && ... && __ftl_ra<I>) || (sizeof...(I) == 1 && (true && ... && __ftl_bidi_iter<I>))) {
    return *--end();
  }
  auto operator[](long k) const { return __at(k, make_index_sequence<sizeof...(I)>{}); }
};
template <class... I> __zip_view<I...> __ftl_mk_zip(tuple<I...> b, decltype(b) e) { return __zip_view<I...>{b, e}; }
template <class R> auto __ftl_cmn_if(R& r) {
  if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r);
  else return __range_view<decltype(begin(r))>{begin(r), end(r)};
}
template <class... V> auto __ftl_zip_vs(V... v) { return __ftl_mk_zip(make_tuple(begin(v)...), make_tuple(end(v)...)); }
template <class... R> auto __ftl_zip_lib(R&&... r) { return __ftl_zip_vs(__ftl_cmn_if(r)...); }
template <class F, class T, class = make_index_sequence<tuple_size_v<remove_cvref_t<T>>>> constexpr bool __ftl_appl_v = false;
template <class F, class T, unsigned long... K>
constexpr bool __ftl_appl_v<F, T, index_sequence<K...>> = is_invocable_v<F, decltype(get<K>(declval<T>()))...>;
template <class F> struct __ftl_zt_fn {
  using __ftl_zt = void;
  __ftl_mbox<F> f;
  template <class T> requires __ftl_appl_v<F&, T> constexpr decltype(auto) operator()(T&& t) { return apply(f, static_cast<T&&>(t)); }
  template <class T> requires __ftl_appl_v<const F&, T>
  constexpr decltype(auto) operator()(T&& t) const { return apply(f, static_cast<T&&>(t)); }
};
template <class... I> struct __cprod_it { __FTL_TUP_IMOVE(__cprod_it) static constexpr bool __ftl_unsz_v = (false || ... || __ftl_unsized_it<I>), __ftl_lazy_v = __ftl_lazy_end<tuple_element_t<0, tuple<I...>>>;
  static constexpr bool __bidi = (true && ... && __ftl_bidi_iter<I>) && (0 + ... + __ftl_lazy_end<I>) == __ftl_lazy_v;
  using difference_type = long;
  tuple<I...> c, b, e;
  template <unsigned long... K> auto __deref(index_sequence<K...>) const { return tuple<__ftl_iref<I>...>{*get<K>(c)...}; }
  template <unsigned long K> void __inc() {
    ++get<K>(c);
    if constexpr (K > 0) {
      if (get<K>(c) == get<K>(e)) {
        get<K>(c) = get<K>(b);
        __inc<K - 1>();
      }
    }
  }
  template <unsigned long... K> bool __eq(const __cprod_it& o, index_sequence<K...>) const { return (true && ... && (get<K>(c) == get<K>(o.c))); }
  auto operator*() const { return __deref(make_index_sequence<sizeof...(I)>{}); }
  __cprod_it& operator++() { __inc<sizeof...(I) - 1>(); return *this; }
  template <unsigned long K> void __dec() {
    if constexpr (K > 0) {
      if (get<K>(c) == get<K>(b)) {
        get<K>(c) = get<K>(e);
        --get<K>(c);
        __dec<K - 1>();
        return;
      }
    }
    --get<K>(c);
  }
  static constexpr bool __ftl_ra_v = (true && ... && __ftl_ra<I>);
  static constexpr bool __ftl_in1_v = (false || ... || __ftl_single_pass_it<I>);
  template <unsigned long K> long __index() const {
    long d = (long)(get<K>(c) - get<K>(b));
    if constexpr (K == 0) return d;
    else return __index<K - 1>() * (long)(get<K>(e) - get<K>(b)) + d;
  }
  template <unsigned long K> void __seek(long k) {
    if constexpr (K > 0) {
      long n = (long)(get<K>(e) - get<K>(b));
      get<K>(c) = get<K>(b) + k % n;
      __seek<K - 1>(k / n);
    } else get<0>(c) = get<0>(b) + k;
  }
  __cprod_it operator++(int) { __cprod_it o = *this; ++*this; return o; }
  __cprod_it& operator--() requires __bidi { __dec<sizeof...(I) - 1>(); return *this; }
  __cprod_it operator--(int) requires __bidi { __cprod_it o = *this; --*this; return o; }
  __cprod_it& operator+=(long n) requires __ftl_ra_v {
    if (n) __seek<sizeof...(I) - 1>(__index<sizeof...(I) - 1>() + n);
    return *this;
  }
  __cprod_it& operator-=(long n) requires __ftl_ra_v { return *this += -n; }
  __cprod_it operator+(long n) const requires __ftl_ra_v { __cprod_it t = *this; t += n; return t; }
  friend __cprod_it operator+(long n, const __cprod_it& __i) requires __ftl_ra_v { return __i + n; }
  __cprod_it operator-(long n) const requires __ftl_ra_v { __cprod_it t = *this; t += -n; return t; }
  long operator-(const __cprod_it& o) const requires __ftl_ra_v { return __index<sizeof...(I) - 1>() - o.template __index<sizeof...(I) - 1>(); }
  auto operator[](long n) const requires __ftl_ra_v { return *(*this + n); }
  bool operator<(const __cprod_it& o) const requires __ftl_ra_v { return *this - o < 0; }
  __FTL_REL_FROM_LT(__cprod_it, requires __ftl_ra_v)
  bool operator==(const __cprod_it& o) const {
    return get<0>(c) == get<0>(o.c) && (get<0>(c) == get<0>(e) || __eq(o, make_index_sequence<sizeof...(I)>{}));
  }
  bool operator!=(const __cprod_it& o) const { return !(*this == o); }
};
template <class... I> struct __cprod_view {
  tuple<I...> b, e;
  template <unsigned long... K> bool __any_empty(index_sequence<K...>) const { return (false || ... || (get<K>(b) == get<K>(e))); }
  template <unsigned long... K> unsigned long __size(index_sequence<K...>) const { return (1UL * ... * (unsigned long)__ftl_dist(get<K>(b), get<K>(e))); }
  __cprod_it<I...> begin() const {
    __cprod_it<I...> r{b, b, e};
    if (__any_empty(make_index_sequence<sizeof...(I)>{})) get<0>(r.c) = get<0>(e);
    return r;
  }
  __cprod_it<I...> end() const { __cprod_it<I...> r{b, b, e}; get<0>(r.c) = get<0>(e); return r; }
  unsigned long size() const { return __size(make_index_sequence<sizeof...(I)>{}); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
  decltype(auto) back() const requires(__cprod_it<I...>::__bidi && !__cprod_it<I...>::__ftl_lazy_v) { return *--end(); }
  template <unsigned long K> void __at(tuple<I...>& t, long& k) const {
    if constexpr (K > 0) {
      long n = __ftl_dist(get<K>(b), get<K>(e));
      get<K>(t) = __ftl_adv(get<K>(b), k % n);
      k /= n;
      __at<K - 1>(t, k);
    } else get<0>(t) = __ftl_adv(get<0>(b), k);
  }
  auto operator[](long k) const {
    __cprod_it<I...> r{b, b, e};
    __at<sizeof...(I) - 1>(r.c, k);
    return *r;
  }
};
template <class... I> __cprod_view<I...> __ftl_mk_cprod(tuple<I...> b, decltype(b) e) { return __cprod_view<I...>{b, e}; }
template <class... R> auto __views_cartesian_product(R&&... r) {
  return [](auto... v) { return __ftl_mk_cprod(make_tuple(begin(v)...), make_tuple(end(v)...)); }(__ftl_cmn_if(r)...);
}
template <class T, class S> struct __ftl_rep_tuple;
template <class T, unsigned long... K> struct __ftl_rep_tuple<T, index_sequence<K...>> {
  template <unsigned long> using __el = T;
  using type = tuple<__el<K>...>;
};
template <class I, unsigned long N> struct __adjacent_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>;
  template <class T> using __tup = typename __ftl_rep_tuple<T, make_index_sequence<N>>::type;
  using value_type = __tup<iter_value_t<I>>;
  template <unsigned long... K> auto __mv(index_sequence<K...>) const { return __tup<iter_rvalue_reference_t<I>>(__ftl_imove(it[K])...); }
  friend auto iter_move(const __adjacent_it& a) { return a.__mv(make_index_sequence<N>{}); }
  friend void iter_swap(const __adjacent_it& a, const __adjacent_it& b) requires indirectly_swappable<I> { for (unsigned long k = 0; k < N; ++k) __ranges_iter_swap(a.it[k], b.it[k]); }
  using difference_type = long;
  I it[N];
  template <class J> requires(!is_same_v<J, I> && is_convertible_v<I, J>) operator __adjacent_it<J, N>() const {
    __adjacent_it<J, N> o;
    for (unsigned long k = 0; k < N; ++k) o.it[k] = it[k];
    return o;
  }
  using __ref = __tup<__ftl_iref<I>>;
  template <unsigned long... K> __ref __deref(index_sequence<K...>) const { return __ref(*it[K]...); }
  template <class F, unsigned long... K> void __each(F f, index_sequence<K...>) { (f(it[K]), ...); }
  auto operator*() const { return __deref(make_index_sequence<N>{}); }
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  __adjacent_it& operator++() {
    __each([](I& i) { ++i; }, make_index_sequence<N>{});
    return *this;
  }
  __adjacent_it operator++(int) { __adjacent_it o = *this; ++*this; return o; }
  __adjacent_it& operator--() requires __ftl_bidi_iter<I> {
    __each([](I& i) { --i; }, make_index_sequence<N>{});
    return *this;
  }
  __adjacent_it operator--(int) requires __ftl_bidi_iter<I> { __adjacent_it o = *this; --*this; return o; }
  __adjacent_it& operator+=(long n) requires __ftl_ra_v {
    __each([n](I& i) { i += n; }, make_index_sequence<N>{});
    return *this;
  }
  __adjacent_it& operator-=(long n) requires __ftl_ra_v { return *this += -n; }
  __adjacent_it operator+(long n) const requires __ftl_ra_v { __adjacent_it t = *this; t += n; return t; }
  friend __adjacent_it operator+(long n, const __adjacent_it& a) requires __ftl_ra_v { return a + n; }
  __adjacent_it operator-(long n) const requires __ftl_ra_v { __adjacent_it t = *this; t += -n; return t; }
  long operator-(const __adjacent_it& o) const requires __ftl_ra_v { return (long)(it[N - 1] - o.it[N - 1]); }
  auto operator[](long n) const requires __ftl_ra_v { return *(*this + n); }
  bool operator<(const __adjacent_it& o) const requires __ftl_ra_v { return it[N - 1] < o.it[N - 1]; }
  __FTL_REL_FROM_LT(__adjacent_it, requires __ftl_ra_v)
  bool operator==(const __adjacent_it& o) const { return it[N - 1] == o.it[N - 1]; }
  bool operator!=(const __adjacent_it& o) const { return !(it[N - 1] == o.it[N - 1]); }
};
template <class I, unsigned long N> struct __adjacent_view {
  I b, e;
  __adjacent_it<I, N> begin() const {
    __adjacent_it<I, N> r;
    I n = b;
    [&]<unsigned long... K>(index_sequence<K...>) {
      ((K > 0 && n != e ? (void)++n : (void)0, (void)(r.it[K] = n)), ...);
    }(make_index_sequence<N>{});
    return r;
  }
  __adjacent_it<I, N> end() const {
    __adjacent_it<I, N> r;
    I n = e;
    auto back = [&] {
      if constexpr (__ftl_bidi_iter<I> && !__ftl_lazy_end<I>)
        if (n != b) --n;
    };
    [&]<unsigned long... K>(index_sequence<K...>) {
      (((void)(r.it[N - 1 - K] = n), back()), ...);
    }(make_index_sequence<N>{});
    return r;
  }
  unsigned long size() const {
    long d = __ftl_dist(b, e) - (long)(N - 1);
    return d < 0 ? 0 : d;
  }
  decltype(auto) front() const { return *begin(); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
  auto back() const requires __ftl_back_ok<I> { return *--end(); }
  auto operator[](long n) const requires __ftl_ra<I> { return begin()[n]; }
};
template <class R> concept __ftl_fwd_rg = __ftl_rg<R> && forward_iterator<decltype(begin(declval<remove_reference_t<R>&>()))>;
template <unsigned long N> struct __adjacent_ad { using __ftl_ad = void;
  template <class R> requires __ftl_fwd_rg<R> auto operator()(R&& r) const {
    if constexpr (N == 0) return __empty_view<tuple<>>{};
    else if constexpr (__ftl_moved_src<R> || __ftl_owner<R>) return static_cast<R&&>(r) | *this;
    else if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __adjacent_ad>(r, *this);
    else {
    auto v = __ftl_cmn_if(r);
    return __adjacent_view<decltype(begin(v)), N>{begin(v), end(v)};
    }
  }
};
template <class R, unsigned long N> requires(__ftl_fwd_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __adjacent_ad<N> a) { return a(r); }
template <unsigned long N> constexpr __adjacent_ad<N> __views_adjacent{};
__adjacent_ad<2> __views_pairwise;
template <unsigned long N, class F> struct __adjacent_tr_ad { using __ftl_ad = void; F f; };
template <class F> __adjacent_tr_ad<2, F> __views_pairwise_transform(F f) { return __adjacent_tr_ad<2, F>{static_cast<F&&>(f)}; }
template <class R, class F> auto __views_pairwise_transform(R&& r, F f) { return static_cast<__ftl_src_t<R>>(r) | __adjacent_tr_ad<2, F>{static_cast<F&&>(f)}; }
template <unsigned long N> struct __adjacent_tr_fn {
  template <class F> __adjacent_tr_ad<N, F> operator()(F f) const { return __adjacent_tr_ad<N, F>{static_cast<F&&>(f)}; }
  template <class R, class F> auto operator()(R&& r, F f) const { return static_cast<__ftl_src_t<R>>(r) | __adjacent_tr_ad<N, F>{static_cast<F&&>(f)}; }
};
template <unsigned long N> constexpr __adjacent_tr_fn<N> __views_adjacent_transform{};
template <class I> struct __chunk_view {
  I b, e;
  long n;
  __chunk_it<I> begin() const { return __chunk_it<I>{b, e, n, 0}; }
  __chunk_it<I> end() const {
    if constexpr (__ftl_bidi_iter<I> && !__ftl_lazy_end<I>) return __chunk_it<I>{e, e, n, (n - __ftl_dist(b, e) % n) % n};
    else return __chunk_it<I>{e, e, n, -1};
  }
  unsigned long size() const { long d = __ftl_dist(b, e); return d / n + (d % n != 0); }
  bool empty() const { return b == e; }
  explicit operator bool() const { return b != e; }
  __subrange_view<I> operator[](long k) const { return *__chunk_it<I>{__ftl_adv(b, k * n), e, n, 0}; }
  __subrange_view<I> front() const { return *begin(); }
  __subrange_view<I> back() const requires __ftl_back_ok<I> { return *--end(); }
};
template <class I, class S, class D> struct __ftl_in_box {
  I cur;
  S last;
  D d;
  long rem;
  long refs;
  bool trailing;
};
template <class B> struct __ftl_in_ref {
  B* p = nullptr;
  __ftl_in_ref() = default;
  explicit __ftl_in_ref(B* b) : p(b) {}
  __ftl_in_ref(const __ftl_in_ref& o) : p(o.p) { if (p) ++p->refs; }
  __ftl_in_ref& operator=(const __ftl_in_ref& o) {
    if (o.p) ++o.p->refs;
    drop();
    p = o.p;
    return *this;
  }
  ~__ftl_in_ref() { drop(); }
  void drop() {
    if (p && --p->refs == 0) delete p;
    p = nullptr;
  }
  B* operator->() const { return p; }
};
template <class B, class I, bool Split> struct __ftl_in_inner_it { using __ftl_unsz_it = void;
  using iterator_concept = input_iterator_tag;
  using value_type = remove_cvref_t<decltype(*declval<I&>())>;
  using difference_type = long;
  __ftl_in_ref<B> h;
  bool e;
  decltype(auto) operator*() const { return *h->cur; }
  __ftl_in_inner_it& operator++() {
    ++h->cur;
    if constexpr (!Split) {
      if (h->cur == h->last) h->rem = 0;
      else --h->rem;
    }
    return *this;
  }
  void operator++(int) { ++*this; }
  bool __done() const {
    if constexpr (Split) return h->cur == h->last || *h->cur == h->d;
    else return h->rem == 0;
  }
  bool operator==(const __ftl_in_inner_it& o) const { return (e ? o.e || o.__done() : o.e ? __done() : true); }
  bool operator!=(const __ftl_in_inner_it& o) const { return !(*this == o); }
};
template <class B, class I, bool Split> struct __ftl_in_inner {
  __ftl_in_ref<B> h;
  __ftl_in_inner_it<B, I, Split> begin() const { return {h, false}; }
  __ftl_in_inner_it<B, I, Split> end() const { return {h, true}; }
};
template <class B, class I, bool Split> struct __ftl_in_outer_it { using __ftl_unsz_it = void;
  using iterator_concept = input_iterator_tag;
  using value_type = __ftl_in_inner<B, I, Split>;
  using difference_type = long;
  __ftl_in_ref<B> h;
  bool e;
  value_type operator*() const { return value_type{h}; }
  __ftl_in_outer_it& operator++() {
    if constexpr (Split) {
      if (h->cur == h->last) {
        h->trailing = false;
        return *this;
      }
      while (h->cur != h->last && !(*h->cur == h->d)) ++h->cur;
      if (h->cur != h->last) {
        ++h->cur;
        if (h->cur == h->last) h->trailing = true;
      }
    } else {
      for (; h->rem > 0 && h->cur != h->last; --h->rem) ++h->cur;
      h->rem = h->d;
    }
    return *this;
  }
  void operator++(int) { ++*this; }
  bool __done() const {
    if constexpr (Split) return h->cur == h->last && !h->trailing;
    else return h->cur == h->last && h->rem != 0;
  }
  bool operator==(const __ftl_in_outer_it& o) const { return (e ? o.e || o.__done() : o.e ? __done() : true); }
  bool operator!=(const __ftl_in_outer_it& o) const { return !(*this == o); }
};
template <class I, class S, class D, bool Split> struct __ftl_in_view {
  using B = __ftl_in_box<I, S, D>;
  I b;
  S e;
  D d;
  __ftl_in_outer_it<B, I, Split> begin() {
    long rem = 0;
    if constexpr (!Split) rem = d;
    if constexpr (is_copy_constructible_v<I>) return {__ftl_in_ref<B>(new B{b, e, d, rem, 1, false}), false};
    else return {__ftl_in_ref<B>(new B{static_cast<I&&>(b), e, d, rem, 1, false}), false};
  }
  __ftl_in_outer_it<B, I, Split> end() { return {__ftl_in_ref<B>(), true}; }
};
struct __chunk_ad { using __ftl_ad = void; long n; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R> requires(__ftl_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __chunk_ad a) {
  if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __chunk_ad>(r, a);
  else if constexpr (__ftl_single_pass_it<decltype(begin(r))>) return __ftl_in_view<decltype(begin(r)), decltype(end(r)), long, false>{begin(r), end(r), a.n};
  else if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r) | a;
  else return __chunk_view<decltype(begin(r))>{begin(r), end(r), a.n};
}
__chunk_ad __views_chunk(long n) { return __chunk_ad{n}; }
template <class R> auto __views_chunk(R&& r, long n) { return static_cast<__ftl_src_t<R>>(r) | __chunk_ad{n}; }
template <class I> struct __slide_it { static constexpr bool __ftl_unsz_v = __ftl_unsized_it<I>, __ftl_lazy_v = __ftl_lazy_end<I>; using __ftl_vt_deref = void;
  using difference_type = long;
  static constexpr bool __ftl_ra_v = __ftl_ra<I>;
  static constexpr bool __ftl_in1_v = __ftl_single_pass_it<I>;
  I cur, hi;
  long n;
  static I __nx(I i) { ++i; return i; }
  auto operator*() const {
    if constexpr (requires { requires is_same_v<I, __ftl_common_it<decltype(cur.it), decltype(cur.s)>>; }) return __subrange_view<decltype(cur.it), true>{cur.it, __nx(hi).it};
    else if constexpr (__ftl_ra<I> && !__ftl_lazy_end<I>) return __subrange_view<I, __ftl_unsized_it<I>>{cur, cur + n};
    else return __subrange_view<I, __ftl_unsized_it<I>>{cur, __nx(hi)};
  }
  __slide_it& operator++() { ++cur; ++hi; return *this; }
  __slide_it operator++(int) { __slide_it o = *this; ++cur; ++hi; return o; }
  __slide_it& operator--() requires __ftl_bidi_iter<I> { --cur; --hi; return *this; }
  __slide_it operator--(int) requires __ftl_bidi_iter<I> { __slide_it o = *this; --*this; return o; }
  __slide_it& operator+=(long k) requires __ftl_ra<I> { cur += k; hi = cur + (n - 1); return *this; }
  __slide_it& operator-=(long k) requires __ftl_ra<I> { cur -= k; hi = cur + (n - 1); return *this; }
  __slide_it operator+(long k) const requires __ftl_ra<I> { return __slide_it{cur + k, cur + k + (n - 1), n}; }
  friend __slide_it operator+(long k, const __slide_it& __i) requires __ftl_ra<I> { return __i + k; }
  __slide_it operator-(long k) const requires __ftl_ra<I> { return __slide_it{cur - k, cur - k + (n - 1), n}; }
  long operator-(const __slide_it& o) const requires __ftl_ra<I> { return (long)(cur - o.cur); }
  __subrange_view<I> operator[](long k) const requires __ftl_ra<I> { return __subrange_view<I>{cur + k, cur + k + n}; }
  bool operator<(const __slide_it& o) const requires __ftl_ra<I> { return cur < o.cur; }
  template <class J> requires(!is_same_v<J, I> && is_convertible_v<I, J>) operator __slide_it<J>() const { return {cur, hi, n}; }
  bool operator==(const __slide_it& o) const { if constexpr (__ftl_lazy_end<I>) return hi == o.hi; else return cur == o.cur; }
  bool operator!=(const __slide_it& o) const { return !(*this == o); }
};
template <class I> struct __slide_view {
  I b, e;
  long n;
  __slide_it<I> begin() const {
    if constexpr (__ftl_ra<I> && !__ftl_lazy_end<I>) return __ftl_dist(b, e) < n ? end() : __slide_it<I>{b, b + (n - 1), n};
    I h = b;
    long k = 1;
    if (h == e) return end();
    for (; k < n; ++k) {
      ++h;
      if (h == e) return end();
    }
    return __slide_it<I>{b, h, n};
  }
  __slide_it<I> end() const {
    if constexpr (__ftl_lazy_end<I>) return __slide_it<I>{e, e, n};
    long len = __ftl_dist(b, e);
    return __slide_it<I>{len >= n ? __ftl_adv(b, len - n + 1) : b, e, n};
  }
  unsigned long size() const {
    long len = __ftl_dist(b, e);
    return len >= n ? len - n + 1 : 0;
  }
  bool empty() const { return size() == 0; }
  __subrange_view<I> operator[](long k) const { I f = __ftl_adv(b, k); return __subrange_view<I>{f, __ftl_adv(f, n)}; }
  decltype(auto) front() const { return *begin(); }
  decltype(auto) back() const requires __ftl_back_ok<I> { return *--end(); }
  explicit operator bool() const { return size() != 0; }
};
struct __slide_ad { using __ftl_ad = void; long n; template <class R> requires __ftl_fwd_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; }
  template <class R> requires(__ftl_fwd_rg<R> && !__ftl_moved_src<R> && !__ftl_owner<R>) friend auto operator|(R&& r, __slide_ad a) {
  if constexpr (__ftl_live_src<R>) return __ftl_live<remove_reference_t<R>, __slide_ad>(r, a);
  else if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r) | a; else return __slide_view<decltype(begin(r))>{begin(r), end(r), a.n}; }
};
__slide_ad __views_slide(long n) { return __slide_ad{n}; }
template <class R> auto __views_slide(R&& r, long n) { return static_cast<__ftl_src_t<R>>(r) | __slide_ad{n}; }
template <class I, class P> struct __chunk_by_it { using __ftl_unsz_it = void; static constexpr bool __ftl_lazy_v = __ftl_lazy_end<I>; using __ftl_vt_deref = void;
  using difference_type = long;
  I cur, last, first;
  __ftl_mbox<P> pred;
  I nxt;
  I __next() const {
    if (cur == last) return cur;
    I p = cur, i = cur;
    for (++i; i != last; ++i, (void)++p)
      if (!invoke(pred, *p, *i)) break;
    return i;
  }
  __subrange_view<I> operator*() const { return __subrange_view<I>{cur, nxt}; }
  __chunk_by_it& operator++() { cur = nxt; nxt = __next(); return *this; }
  __chunk_by_it operator++(int) { __chunk_by_it o = *this; ++*this; return o; }
  __chunk_by_it& operator--() requires __ftl_bidi_iter<I> {
    I i = cur;
    --i;
    while (i != first) {
      I p = i;
      --p;
      if (!invoke(pred, *p, *i)) break;
      i = p;
    }
    nxt = cur;
    cur = i;
    return *this;
  }
  __chunk_by_it operator--(int) requires __ftl_bidi_iter<I> { __chunk_by_it o = *this; --*this; return o; }
  bool operator==(const __chunk_by_it& o) const { return cur == o.cur; }
  bool operator!=(const __chunk_by_it& o) const { return !(cur == o.cur); }
};
template <class I, class P> struct __chunk_by_view {
  I b, e;
  __ftl_mbox<P> pred;
  __chunk_by_it<I, P> begin() const {
    __chunk_by_it<I, P> i{b, e, b, pred, b};
    i.nxt = i.__next();
    return i;
  }
  __chunk_by_it<I, P> end() const { return __chunk_by_it<I, P>{e, e, b, pred, e}; }
  decltype(auto) front() const { return *begin(); }
  decltype(auto) back() const requires __ftl_back_ok<I> { return *--end(); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
};
template <class P> struct __chunk_by_ad { using __ftl_ad = void; P pred; template <class R> requires __ftl_fwd_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R, class P> auto __ftl_cb_named(R& r, P p);
template <class R, class P> requires(__ftl_fwd_rg<R> && !__ftl_owner<R> && requires(const P& f, R& x) { invoke(f, *begin(x), *begin(x)); })
auto operator|(R&& r, __chunk_by_ad<P> a) {
  if constexpr (__ftl_live_src<R>) return __ftl_cb_named(r, a.pred);
  else if constexpr (__ftl_sent_r<R>) return __ftl_cmn(r) | a; else return __chunk_by_view<decltype(begin(r)), P>{begin(r), end(r), a.pred}; }
inline constexpr __ftl_ad_fn<__chunk_by_ad> __views_chunk_by{};
template <class T> struct __ftl_one_pat { T v; };
template <class P> constexpr bool __ftl_one_pat_v = false;
template <class T> constexpr bool __ftl_one_pat_v<__ftl_one_pat<T>> = true;
template <class I, class P> struct __split_it { using __ftl_unsz_it = void; using __ftl_vt_deref = void;
  using difference_type = long;
  I cur, seg, last;
  P pat;
  long plen;
  bool trailing;
  bool __match(I i, I* after) const {
    auto p = __ftl_pat_begin(pat);
    for (long k = 0; k < plen; ++k, (void)++i, ++p)
      if (i == last || !(*i == *p)) return false;
    *after = i;
    return true;
  }
  I __find(I from) const {
    if constexpr (__ftl_one_pat_v<P>) {
      while (from != last && !(*from == pat.v)) ++from;
      return from;
    }
    if (plen == 0) return from == last ? last : ++from;
    I a = from;
    for (; from != last; ++from)
      if (__match(from, &a)) return from;
    return last;
  }
  __subrange_view<I> operator*() const { return __subrange_view<I>{cur, seg}; }
  __split_it operator++(int) { __split_it o = *this; ++*this; return o; }
  __split_it& operator++() {
    if (seg == last) {
      if (trailing) trailing = false;
      cur = last;
      return *this;
    }
    I a = seg;
    if constexpr (__ftl_one_pat_v<P>) ++a;
    else __match(seg, &a);
    cur = a;
    if (cur == last) {
      trailing = true;
      seg = last;
      return *this;
    }
    seg = __find(cur);
    return *this;
  }
  bool operator==(const __split_it& o) const { return cur == o.cur && trailing == o.trailing; }
  bool operator!=(const __split_it& o) const { return !(*this == o); }
};
template <class T> const T* __ftl_pat_begin(const __ftl_one_pat<T>& p) { return &p.v; }
template <class R> auto __ftl_pat_begin(const R& r) { return r.begin(); }
template <class I, class P> struct __split_view {
  I b, e;
  P pat;
  long plen;
  __ftl_np_cache<I> __c;
  __split_it<I, P> begin() {
    if (b == e) return end();
    __split_it<I, P> it{b, b, e, pat, plen, false};
    if (!__c.hit(b)) __c.set(it.__find(b), b);
    it.seg = __c.it;
    return it;
  }
  __split_it<I, P> end() { return __split_it<I, P>{e, e, e, pat, plen, false}; }
  decltype(auto) front() { return *begin(); }
  bool empty() { return begin() == end(); }
  explicit operator bool() { return !empty(); }
};
template <class R, class D> struct __ftl_pat_t { using type = __ranges_single_view<remove_cvref_t<decltype(*begin(declval<R&>()))>>; };
template <class R, class D> requires requires(R& r, D& d) { typename __ftl_all_t<D>; *begin(r) == *begin(d); } struct __ftl_pat_t<R, D> { using type = __ftl_all_t<D>; };
template <class D> struct __split_ad { using __ftl_ad = void; D d; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R, class D> requires(__ftl_rg<R> && (!__ftl_owner<R> || __ftl_lv_view<R>)) auto operator|(R&& r, __split_ad<D> a) {
  if constexpr (is_arithmetic_v<D> && __ftl_single_pass_it<decltype(begin(r))>) {
    return __ftl_in_view<decltype(begin(r)), decltype(end(r)), D, true>{begin(r), end(r), a.d};
  } else if constexpr (__ftl_single_pass_it<decltype(begin(r))> && requires { __ranges_lazy_split_view<__ftl_all_t<R>, __ftl_all_t<D>>(static_cast<R&&>(r), a.d); }) {
    return __ranges_lazy_split_view<__ftl_all_t<R>, __ftl_all_t<D>>(static_cast<R&&>(r), a.d);
  } else if constexpr ((__ftl_pview<R> || __ftl_live_src<R> || is_reference_v<D> || __ftl_sent_r<R>) && requires { __ranges_split_view<__ftl_all_t<R>, typename __ftl_pat_t<R, D>::type>(static_cast<R&&>(r), a.d); }) {
    return __ranges_split_view<__ftl_all_t<R>, typename __ftl_pat_t<R, D>::type>(static_cast<R&&>(r), a.d);
  } else if constexpr (__ftl_sent_r<R>) {
    return __ftl_cmn(r) | a;
  } else if constexpr (requires { *begin(r) == a.d; } && !requires { *begin(r) == *begin(a.d); }) {
    __ftl_one_pat<D> p{a.d};
    return __split_view<decltype(begin(r)), __ftl_one_pat<D>>{begin(r), end(r), p, 1};
  } else if constexpr (is_convertible_v<const D&, string_view> && !is_same_v<D, string>) {
    string_view p(a.d);
    return __split_view<decltype(begin(r)), string_view>{begin(r), end(r), p, (long)p.size()};
  } else {
    long n = 0;
    for (auto i = a.d.begin(); i != a.d.end(); ++i) ++n;
    return __split_view<decltype(begin(r)), D>{begin(r), end(r), a.d, n};
  }
}
inline constexpr __ftl_ad_fn<__split_ad> __views_split{};
template <class D> struct __lazy_split_ad { using __ftl_ad = void; D d; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class R, class D> requires(__ftl_rg<R> && (!__ftl_owner<R> || __ftl_lv_view<R>)) auto operator|(R&& r, __lazy_split_ad<D> a) {
  if constexpr (requires { __ranges_lazy_split_view<__ftl_all_t<R>, typename __ftl_pat_t<R, D>::type>(static_cast<R&&>(r), a.d); })
    return __ranges_lazy_split_view<__ftl_all_t<R>, typename __ftl_pat_t<R, D>::type>(static_cast<R&&>(r), a.d);
  else return static_cast<R&&>(r) | __split_ad<D>{a.d};
}
inline constexpr __ftl_ad_fn<__lazy_split_ad> __views_lazy_split{};
template <class O> struct __join_it { using __ftl_unsz_it = void;
  using difference_type = long;
  using __In = decltype(begin(*declval<O&>()));
  using value_type = iter_value_t<__In>;
  O o, oe;
  __In i{};
  void settle() {
    for (; o != oe; ++o)
      if ((i = begin(*o)) != end(*o)) return;
  }
  __ftl_iref<__In> operator*() const { return *i; }
  __In operator->() const requires(is_pointer_v<__In> || requires(const __In& x) { x.operator->(); }) { return i; }
  __join_it& operator++() {
    if (++i == end(*o)) ++o, settle();
    return *this;
  }
  __join_it operator++(int) {
    __join_it t = *this;
    ++*this;
    return t;
  }
  __join_it& operator--() requires requires(O x, __In y) { --x; --y; } {
    if (o == oe || i == begin(*o))
      do {
        --o;
        i = end(*o);
      } while (i == begin(*o));
    --i;
    return *this;
  }
  __join_it operator--(int) requires requires(O x, __In y) { --x; --y; } { __join_it __t = *this; --*this; return __t; }
  bool operator==(const __join_it& x) const { return o == x.o && (o == oe || i == x.i); }
  bool operator!=(const __join_it& x) const { return !(*this == x); }
  friend constexpr decltype(auto) iter_move(const __join_it& x) noexcept(noexcept(__ranges_iter_move(declval<const __In&>()))) {
    return __ranges_iter_move(x.i);
  }
  friend constexpr void iter_swap(const __join_it& x, const __join_it& y) noexcept(__ftl_iswap_nx<__In, __In>())
    requires indirectly_swappable<__In> { __ranges_iter_swap(x.i, y.i); }
};
template <class O> requires forward_iterator<O> && random_access_iterator<typename __join_it<O>::__In>
    && sized_sentinel_for<decltype(end(*declval<O&>())), typename __join_it<O>::__In>
constexpr long __ranges_distance(__join_it<O> first, __join_it<O> last) {
  if (first.o == last.o) return first.o == first.oe ? 0 : (long)(last.i - first.i);
  long count = (long)(end(*first.o) - first.i);
  for (++first.o; first.o != last.o; ++first.o) count += __ranges_distance(*first.o);
  if (last.o != first.oe) count += (long)(last.i - begin(*last.o));
  return count;
}
template <class R> __join_it<decltype(begin(declval<R&>()))> __ftl_join_at(R& r, bool at_end) {
  __join_it<decltype(begin(r))> it{at_end ? end(r) : begin(r), end(r)};
  if (!at_end) it.settle();
  return it;
}
template <class R> struct __join_view {
  R* r;
  auto begin() const { return __ftl_join_at(*r, false); }
  auto end() const { return __ftl_join_at(*r, true); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
  decltype(auto) front() const { return *begin(); }
};
template <class V> struct __join_val {
  mutable V v;
  auto begin() const { return __ftl_join_at(v, false); }
  auto end() const { return __ftl_join_at(v, true); }
  bool empty() const { return begin() == end(); }
  decltype(auto) front() const { return *begin(); }
};
template <class V> constexpr bool __ftl_join_by_val = false;
template <class I> constexpr bool __ftl_join_by_val<__range_view<I>> = true;
template <class V> constexpr bool __ftl_join_by_val<__join_val<V>> = true;
template <class R> constexpr bool __ftl_join_by_val<__join_view<R>> = true;
template <class I, bool Sz> constexpr bool __ftl_join_by_val<__subrange_view<I, Sz>> = true;
template <class R> struct __ftl_join_named;
template <class R> concept __ftl_not_mo_lview =
    !(is_lvalue_reference_v<R> && __ftl_is_view<remove_cvref_t<R>>::value && !is_copy_constructible_v<remove_cvref_t<R>>);
struct __join_ad { using __ftl_ad = void;
  template <class R> requires __ftl_not_mo_lview<R> auto operator()(R&& r) const {
    if constexpr ((is_lvalue_reference_v<R> || __ftl_join_by_val<remove_cvref_t<R>>) && is_lvalue_reference_v<decltype((*begin(r)))>
                  && !__ftl_sent_r<R> && !__ftl_sent_r<decltype(*begin(r))>
                  && is_default_constructible_v<decltype(begin(declval<decltype((*begin(r)))&>()))>) {
      if constexpr (!is_lvalue_reference_v<R> || __ftl_is_view<remove_cvref_t<R>>::value) return __join_val<remove_cvref_t<R>>{r};
      else return __join_view<remove_reference_t<R>>{&r};
    }
    else if constexpr (__ftl_join_named<R>::value || requires { __ranges_join_view<__ftl_all_t<R>>(static_cast<R&&>(r)); })
      return __ranges_join_view<__ftl_all_t<R>>(static_cast<R&&>(r));
    else return __materialize(r);
  }
  template <class R> auto __materialize(R&& r) const {
    vector<remove_cvref_t<decltype(*begin(declval<remove_cvref_t<decltype(*begin(r))>&>()))>> out;
    for (auto i = begin(r), e = end(r); i != e; ++i) {
      auto&& x = *i;
      for (auto j = begin(x), je = end(x); j != je; ++j) out.push_back(*j);
    }
    return out;
  }
};
template <class R> requires(__ftl_rg<R> && !__ftl_owned_container<R> && __ftl_not_mo_lview<R>) auto operator|(R&& r, __join_ad a) {
  return a(static_cast<R&&>(r));
}
constexpr __join_ad __views_join;
template <class D> struct __join_with_ad { using __ftl_ad = void; D d; template <class R> requires __ftl_rg<R> constexpr auto operator()(R&& r) const { return static_cast<R&&>(r) | *this; } };
template <class A, class B> concept __ftl_same_or_cref = is_same_v<A, B> || requires { typename common_reference_t<A, B>; };
template <class R, class D> concept __ftl_jw_viewable = is_lvalue_reference_v<R> && __ftl_container<remove_cvref_t<R>>
    && is_lvalue_reference_v<decltype((*begin(declval<R&>())))>
    && requires(D& x) { end(x); requires __ftl_same_or_cref<decltype((*begin(*begin(declval<R&>())))), decltype((*begin(x)))>; };
template <class R, class P, bool Own> struct __join_with_view;
template <class T> requires(move_constructible<T> && is_object_v<T>) struct __ranges_single_view;
template <class R, class D> auto __ftl_join_with_vec(R& r, const D& d) {
  using __In = remove_cvref_t<decltype(*begin(r))>;
  using __E = remove_cvref_t<decltype(*begin(declval<__In&>()))>;
  conditional_t<is_same_v<__E, char>, string, vector<__E>> out;
  bool first = true;
  for (auto i = begin(r), e = end(r); i != e; ++i) {
    if (!first) __ftl_join_delim(out, d);
    first = false;
    auto&& x = *i;
    for (auto j = begin(x), je = end(x); j != je; ++j) out.push_back(*j);
  }
  return out;
}
template <class V, class D> void __ftl_join_delim(V& out, const D& d) {
  if constexpr (is_arithmetic_v<D> || is_convertible_v<const D&, remove_cvref_t<typename V::value_type>>) out.push_back(d);
  else if constexpr (is_convertible_v<const D&, string_view>) {
    string_view s(d);
    for (char c : s) out.push_back(c);
  } else
    for (auto i = begin(d), e = end(d); i != e; ++i) out.push_back(*i);
}
template <class R, class D> requires(__ftl_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __join_with_ad<D> a) {
  if constexpr (__ftl_jw_viewable<R, D>) return __join_with_view<remove_reference_t<R>, D, true>{&r, a.d};
  else if constexpr (__ftl_jw_viewable<R, __ranges_single_view<D>>) {
    using E = remove_cvref_t<decltype(*begin(*begin(r)))>;
    return __join_with_view<remove_reference_t<R>, __ranges_single_view<E>, true>{&r, __ranges_single_view<E>(a.d)};
  }
  else return __ftl_join_with_vec(r, a.d);
}
template <class R, class D> requires(__ftl_rg<R> && __ftl_owner<R>) auto operator|(R&& r, __join_with_ad<D> a) {
  return __ftl_join_with_vec(r, a.d);
}
template <class D> __join_with_ad<D> __views_join_with(D d) { return __join_with_ad<D>{d}; }
template <class O, class P> struct __join_with_it { using __ftl_unsz_it = void;
  using difference_type = long;
  using __In = decltype(begin(*declval<O&>()));
  using __Pi = decltype(begin(declval<P&>()));
  using reference = common_reference_t<__ftl_iref<__In>, __ftl_iref<__Pi>>;
  using value_type = remove_cvref_t<reference>;
  static constexpr bool __common = is_same_v<__In, decltype(end(*declval<O&>()))>;
  static constexpr bool __bidi = requires(O x, __In y, __Pi z) { --x; --y; --z; } && __common && is_same_v<__Pi, decltype(end(declval<P&>()))>;
  using iterator_concept = conditional_t<__bidi, bidirectional_iterator_tag, forward_iterator_tag>;
  using iterator_category = iterator_concept;
  O o, oe;
  P* p;
  __In i{};
  __Pi pi{};
  bool inp = false;
  void settle() {
    while (o != oe) {
      if (inp) {
        if (pi != end(*p)) return;
        ++o, inp = false, i = begin(*o);
      } else {
        if (i != end(*o)) return;
        O n = o;
        if (++n == oe) o = oe;
        else inp = true, pi = begin(*p);
      }
    }
  }
  reference operator*() const {
    if (inp) return *pi;
    return *i;
  }
  struct __sent {
    friend bool operator==(const __join_with_it& i, __sent) { return i.o == i.oe; }
  };
  friend constexpr common_reference_t<iter_rvalue_reference_t<__In>, iter_rvalue_reference_t<__Pi>> iter_move(const __join_with_it& x) {
    if (x.inp) return __ranges_iter_move(x.pi);
    return __ranges_iter_move(x.i);
  }
  __join_with_it& operator++() {
    if (inp) ++pi;
    else ++i;
    settle();
    return *this;
  }
  __join_with_it operator++(int) { __join_with_it t = *this; ++*this; return t; }
  __join_with_it& operator--() requires __bidi {
    if (o == oe) --o, inp = false, i = end(*o);
    for (;;) {
      if (inp) {
        if (pi != begin(*p)) { --pi; return *this; }
        inp = false, i = end(*o);
      } else {
        if (i != begin(*o)) { --i; return *this; }
        --o, inp = true, pi = end(*p);
      }
    }
  }
  __join_with_it operator--(int) requires __bidi { __join_with_it t = *this; --*this; return t; }
  bool operator==(const __join_with_it& x) const { return o == x.o && (o == oe || (inp == x.inp && (inp ? pi == x.pi : i == x.i))); }
  bool operator!=(const __join_with_it& x) const { return !(*this == x); }
};
template <class R, class P, bool Own = false> struct __join_with_view {
  R* r;
  conditional_t<Own, P, P*> p;
  using O = decltype(std::begin(declval<R&>()));
  template <class Q> __join_with_it<O, Q> __b(Q* q) const {
    __join_with_it<O, Q> it{std::begin(*r), std::end(*r), q};
    if (it.o != it.oe) it.i = std::begin(*it.o), it.settle();
    return it;
  }
  template <class Q> auto __e(Q* q) const {
    if constexpr (__join_with_it<O, Q>::__common) return __join_with_it<O, Q>{std::end(*r), std::end(*r), q};
    else return typename __join_with_it<O, Q>::__sent{};
  }
  P* __pat() {
    if constexpr (Own) return &p;
    else return p;
  }
  auto __cpat() const {
    if constexpr (Own) return &p;
    else return p;
  }
  auto begin() { return __b(__pat()); }
  auto begin() const { return __b(__cpat()); }
  auto end() { return __e(__pat()); }
  auto end() const { return __e(__cpat()); }
  bool empty() const { return begin() == end(); }
  explicit operator bool() const { return !empty(); }
  decltype(auto) front() const { return *begin(); }
};
template <class R, class D> auto __views_join_with(R&& r, D&& d) {
  if constexpr (is_lvalue_reference_v<D> && __ftl_jw_viewable<R, remove_reference_t<D>>)
    return __join_with_view<remove_reference_t<R>, remove_reference_t<D>>{&r, &d};
  else return static_cast<__ftl_src_t<R>>(r) | __join_with_ad<decay_t<D>>{d};
}
template <class R, unsigned long N> concept __ftl_elem_src = requires { requires N < tuple_size<remove_cvref_t<decltype(*begin(declval<remove_reference_t<R>&>()))>>::value; };
template <unsigned long N> struct __elements_ad { using __ftl_ad = void;
  template <class R> requires __ftl_rg<R> && __ftl_elem_src<R, N> constexpr auto operator()(R&& r) const;
};
template <unsigned long N> constexpr __elements_ad<N> __views_elements{};
constexpr __elements_ad<0> __views_keys{};
constexpr __elements_ad<1> __views_values{};
template <class R, class I = decltype(__ftl_rb(declval<R&>()))> struct __ftl_ccit { using type = I; };
template <class R, class I>
  requires requires { typename R::const_iterator; } && is_same_v<decltype(declval<R&>().begin()), decltype(declval<R&>().end())>
struct __ftl_ccit<const R, I> {
  using type = typename R::const_iterator;
};
template <class R> __ranges_ref_view(R&) -> __ranges_ref_view<R>;
template <class T> constexpr bool __ftl_is_ref_view = false;
template <class R> constexpr bool __ftl_is_ref_view<__ranges_ref_view<R>> = true;
struct __all_ad { using __ftl_ad = void;
  template <class R>
    requires(is_lvalue_reference_v<R> && (!__ftl_is_view<remove_cvref_t<R>>::value || is_copy_constructible_v<remove_cvref_t<R>>))
      || (!is_lvalue_reference_v<R> && (__ftl_is_view<remove_cvref_t<R>>::value || (movable<remove_reference_t<R>> && !__ftl_is_il<remove_cvref_t<R>>)))
  auto operator()(R&& r) const {
    using C = remove_cvref_t<R>;
    if constexpr (__ftl_owned_container<R>) return __ftl_owning<R, __all_ad>{static_cast<R&&>(r), *this};
    else if constexpr (__ftl_container<remove_cvref_t<R>>) return __ranges_ref_view<remove_reference_t<R>>(r);
    else if constexpr (__ftl_is_ref_view<C>) return C(r);
    else if constexpr (!is_lvalue_reference_v<R> && (!is_same_v<decltype(begin(r)), decltype(end(r))> || __ftl_is_view<C>::value))
      return C(static_cast<R&&>(r));
    else if constexpr (__ftl_is_view<C>::value && is_copy_constructible_v<C>) return C(r);
    else if constexpr (!is_same_v<decltype(begin(r)), decltype(end(r))> && requires { r.begin(); r.end(); })
      return __ranges_ref_view<remove_reference_t<R>>(r);
    else if constexpr (!__ftl_is_view<C>::value && is_object_v<C> && requires { r.begin(); r.end(); }) {
      if constexpr (is_lvalue_reference_v<R>) return __ranges_ref_view<remove_reference_t<R>>(r);
      else if constexpr (!is_const_v<remove_reference_t<R>> && is_move_constructible_v<C>) return __ftl_owning<C, __all_ad>(static_cast<C&&>(r), *this);
      else return __range_view<decltype(begin(r))>{begin(r), end(r)};
    }
    else if constexpr (is_lvalue_reference_v<R> && !__ftl_is_view<C>::value && is_object_v<C>)
      return __ranges_ref_view<remove_reference_t<R>>(r);
    else return __range_view<decltype(begin(r))>{begin(r), end(r)};
  }
};
template <class R> requires(__ftl_rg<R> && !__ftl_owned_container<R>) auto operator|(R&& r, __all_ad a) { return a(static_cast<R&&>(r)); }
constexpr __all_ad __views_all;
template <class C> using __ranges_owning_view = __ftl_owning<C, __all_ad>;
template <class C> requires(!is_reference_v<C>) __ftl_owning(C&&) -> __ftl_owning<C, __all_ad>;
struct __ftl_view_base { using __ftl_borrows = void; };
struct __ranges_view_base {};
template <class D> struct __ftl_view_iface {
  static constexpr bool __ftl_const_exact = true;
  const D& __d() const { return static_cast<const D&>(*this); }
  D& __d() { return static_cast<D&>(*this); }
  template <class X = D> requires requires(X& x) { x.begin() == x.end(); }
  constexpr bool empty() { return __d().begin() == __d().end(); }
  template <class X = D> requires requires(const X& x) { x.begin() == x.end(); }
  constexpr bool empty() const { return __d().begin() == __d().end(); }
  template <class X = D> requires requires(X& x) { x.begin() == x.end(); }
  constexpr explicit operator bool() { return !empty(); }
  template <class X = D> requires requires(const X& x) { x.begin() == x.end(); }
  constexpr explicit operator bool() const { return !empty(); }
  template <class X = D> requires requires(X& x) { *x.begin(); }
  constexpr decltype(auto) front() { return *__d().begin(); }
  template <class X = D> requires requires(const X& x) { *x.begin(); }
  constexpr decltype(auto) front() const { return *__d().begin(); }
  template <class X = D> requires requires(X& x) { x.end() - x.begin(); }
  constexpr unsigned long size() { return (unsigned long)(__d().end() - __d().begin()); }
  template <class X = D> requires requires(const X& x) { x.end() - x.begin(); }
  constexpr unsigned long size() const { return (unsigned long)(__d().end() - __d().begin()); }
  template <class X = D> requires contiguous_iterator<decltype(declval<X&>().begin())>
  constexpr auto data() { return std::to_address(__d().begin()); }
  template <class X = D> requires contiguous_iterator<decltype(declval<const X&>().begin())>
  constexpr auto data() const { return std::to_address(__d().begin()); }
  template <class X = D> requires __ftl_back_ok<decltype(declval<X&>().end())>
  constexpr decltype(auto) back() { auto e = __d().end(); --e; return *e; }
  template <class X = D> requires __ftl_back_ok<decltype(declval<const X&>().end())>
  constexpr decltype(auto) back() const { auto e = __d().end(); --e; return *e; }
  template <class X = D> requires requires(X& x) { x.begin()[0]; }
  constexpr decltype(auto) operator[](long n) { return __d().begin()[n]; }
  template <class X = D> requires requires(const X& x) { x.begin()[0]; }
  constexpr decltype(auto) operator[](long n) const { return __d().begin()[n]; }
};
template <class D> struct __ranges_view_interface : __ftl_view_iface<D> { using __ftl_vi_tag = void; };
template <class R, class Ad> struct __ftl_live : __ftl_view_base, __ranges_view_interface<__ftl_live<R, Ad>> {
  using I = decltype(declval<R&>().begin());
  static constexpr bool __sized = !__ftl_ra<I> && !__ranges_disable_sized_range<remove_cvref_t<R>> && requires(R& r) { { r.size() } -> __ftl_sz_int; };
  static constexpr bool __sized_steps = (is_same_v<Ad, __stride_ad> || is_same_v<Ad, __chunk_ad>) && __sized;
  R* __r;
  Ad __a;
  __ftl_live(R& r, Ad a) : __r(&r), __a(a) {}
  auto __v() const {
    long n = -1;
    if constexpr (__sized) n = (long)__r->size();
    return __a(__range_view<I>{__r->begin(), __r->end(), n});
  }
  auto begin() const {
    if constexpr (is_same_v<Ad, __reverse_ad> && requires { __r->rbegin(); }) return __r->rbegin();
    else return __v().begin();
  }
  auto end() const {
    if constexpr (is_same_v<Ad, __reverse_ad> && requires { __r->rend(); }) return __r->rend();
    else if constexpr (__sized_steps && __ftl_bidi_iter<I> && !__ftl_lazy_end<I>) {
      auto last = __r->end();
      const long remainder = (long)__r->size() % __a.n;
      return __stride_it<I, is_same_v<Ad, __chunk_ad>>{last, last, __a.n, remainder ? __a.n - remainder : 0};
    } else return __v().end();
  }
  auto base() const { return __ranges_ref_view<R>(*__r); }
  template <class X = __ftl_live> requires requires(const X& x) { x.__v().size(); } auto size() const {
    if constexpr (__sized_steps) {
      const unsigned long count = __r->size();
      return count / __a.n + (count % __a.n != 0);
    } else return __v().size();
  }
  template <class X = __ftl_live> requires requires(const X& x) { x.__v().stride(); } auto stride() const { return __v().stride(); }
};
template <class T> struct __ftl_is_view
    : bool_constant<is_base_of_v<__ftl_view_base, T> || __ftl_vbase_v<T> || is_same_v<T, string_view>
                    || (!is_const_v<T> && requires { typename T::__ftl_dyn; })> {};
template <class D> struct __ranges_range_adaptor_closure { using __ftl_ad = void; using __ftl_user_closure = void; };
template <class R, class Ad> requires(__ftl_rg<R> && !__ftl_owned_container<R> && requires { typename remove_cvref_t<Ad>::__ftl_user_closure; })
auto operator|(R&& r, Ad&& a) { return static_cast<Ad&&>(a)(static_cast<R&&>(r)); }
template <class I> struct __ftl_is_view<__range_view<I>> : true_type {};
template <class R> struct __ftl_is_view<__ranges_ref_view<R>> : true_type {};
template <class C, class Ad> struct __ftl_is_view<__ftl_owning<C, Ad>> : true_type {};
template <class I, class P> struct __ftl_is_view<__filter_view<I, P>> : true_type {};
template <class I, class F> struct __ftl_is_view<__transform_view<I, F>> : true_type {};
template <class R, class F> struct __ftl_is_view<__ftl_tr_ref<R, F>> : true_type {};
template <class I, class S> struct __ftl_is_view<__take_view<I, S>> : true_type {};
template <class I> struct __ftl_is_view<__reverse_view<I>> : true_type {};
template <class T> struct __ftl_is_view<__iota_view<T>> : true_type {};
template <class T> struct __ftl_is_view<__iota_unb_int<T>> : true_type {};
template <class T> struct __ftl_is_view<__iota_take<T>> : true_type {};
template <class I, unsigned long N> struct __ftl_is_view<__elements_view<I, N>> : true_type {};
template <class I> struct __ftl_is_view<__stride_view<I>> : true_type {};
template <class I, bool Sz> struct __ftl_is_view<__subrange_view<I, Sz>> : true_type {};
template <class I, class P, class S> struct __ftl_is_view<__take_while_view<I, P, S>> : true_type {};
template <class V, class C, class Tr> struct __ftl_is_view<__ranges_basic_istream_view<V, C, Tr>> : true_type {};
template <class I, bool K> struct __ftl_is_view<__enumerate_view<I, K>> : true_type {};
template <class... I> struct __ftl_is_view<__zip_view<I...>> : true_type {};
template <class... I> struct __ftl_is_view<__cprod_view<I...>> : true_type {};
template <class I, unsigned long N> struct __ftl_is_view<__adjacent_view<I, N>> : true_type {};
template <class I> struct __ftl_is_view<__chunk_view<I>> : true_type {};
template <class I, class S, class D, bool Sp> struct __ftl_is_view<__ftl_in_view<I, S, D, Sp>> : true_type {};
template <class I> struct __ftl_is_view<__slide_view<I>> : true_type {};
template <class I, class P> struct __ftl_is_view<__chunk_by_view<I, P>> : true_type {};
template <class I, class P> struct __ftl_is_view<__split_view<I, P>> : true_type {};
template <class R> struct __ftl_is_view<__join_view<R>> : true_type {};
template <class T> concept __ranges_range = requires(T& t) { begin(t); end(t); }
    && (requires { declval<T&>().begin(); declval<T&>().end(); } || !requires { declval<remove_cvref_t<T>&>().begin(); })
    && sentinel_for<decltype(end(declval<T&>())), decltype(begin(declval<T&>()))>;
template <class I, class S, __ranges_subrange_kind K>
  requires sentinel_for<S, I> && (K == __ranges_subrange_kind::sized || __ftl_sub_k<I, S>() == __ranges_subrange_kind::unsized)
struct __ranges_subrange;
template <class I, class S, __ranges_subrange_kind K> struct __ftl_is_view<__ranges_subrange<I, S, K>> : true_type {};
template <class T, class = void> struct __ftl_unsized_t : false_type {};
template <class T> struct __ftl_unsized_t<T, void_t<typename T::__ftl_unsized>> : true_type {};
template <class T> constexpr bool __ftl_uncommon_f() {
  if constexpr (requires { typename T::__ftl_uncommon; }) return true;
  else if constexpr (requires { T::__ftl_uncommon_v; }) return T::__ftl_uncommon_v;
  else return false;
}
template <class R> concept __ftl_sz_mem = !is_array_v<remove_reference_t<R>> && !__ranges_disable_sized_range<remove_cvref_t<R>> && requires { { declval<R&>().size() } -> __ftl_sz_int; };
template <class R> concept __ftl_sz_free = !is_array_v<remove_reference_t<R>> && !__ranges_disable_sized_range<remove_cvref_t<R>>
    && !__ftl_sz_mem<R> && __ftl_sz_adl<R>;
template <class R> concept __ftl_sz_diff = !is_array_v<remove_reference_t<R>> && requires { begin(declval<R&>()); end(declval<R&>()); }
    && forward_iterator<decltype(begin(declval<R&>()))> && sized_sentinel_for<decltype(end(declval<R&>())), decltype(begin(declval<R&>()))>;
template <class R> requires(is_bounded_array_v<remove_reference_t<R>> || __ftl_sz_mem<R> || __ftl_sz_free<R> || __ftl_sz_diff<R>)
constexpr auto __ranges_size(R&& r) {
  if constexpr (is_bounded_array_v<remove_reference_t<R>>) return (unsigned long)extent_v<remove_reference_t<R>>;
  else if constexpr (__ftl_sz_mem<R>) return r.size();
  else if constexpr (__ftl_sz_free<R>) return size(r);
  else return (make_unsigned_t<decltype(end(r) - begin(r))>)(end(r) - begin(r));
}
template <class R> requires requires(R&& r) { __ranges_size(static_cast<R&&>(r)); }
constexpr auto __ranges_ssize(R&& r) {
  using T = make_signed_t<decltype(__ranges_size(static_cast<R&&>(r)))>;
  return (conditional_t<(sizeof(T) < sizeof(long)), long, T>)__ranges_size(static_cast<R&&>(r));
}
template <class R> constexpr bool __ftl_empty_nx() {
  if constexpr (requires { bool(declval<R&>().empty()); }) return noexcept(bool(declval<R&>().empty()));
  else if constexpr (requires { __ranges_size(declval<R>()); }) return noexcept(__ranges_size(declval<R>()) == 0);
  else return noexcept(bool(begin(declval<R&>()) == end(declval<R&>())));
}
template <class R> requires(!is_array_v<remove_reference_t<R>> || is_bounded_array_v<remove_reference_t<R>>)
    && (requires { bool(declval<R&>().empty()); } || requires(R&& r) { __ranges_size(static_cast<R&&>(r)); } || requires { { begin(declval<R&>()) } -> forward_iterator; end(declval<R&>()); })
constexpr bool __ranges_empty(R&& r) noexcept(__ftl_empty_nx<R>()) {
  if constexpr (requires { bool(declval<R&>().empty()); }) return bool(r.empty());
  else if constexpr (requires { __ranges_size(static_cast<R&&>(r)); }) return __ranges_size(static_cast<R&&>(r)) == 0;
  else return bool(begin(r) == end(r));
}
template <class T> concept __ranges_sized_range =
    __ranges_range<T> && !__ftl_unsized_t<remove_cvref_t<T>>::value
    && (!__ftl_unsized_it<decltype(begin(declval<T&>()))> || requires { requires remove_cvref_t<T>::__st; })
    && requires(T& t) { __ranges_size(t); };
template <class T> concept __ranges_input_range = __ranges_range<T> && input_iterator<decltype(begin(declval<T&>()))>;
template <class R, class T> concept __ftl_compat_range = __ranges_input_range<R> && is_convertible_v<decltype(*begin(declval<R&>())), T>;
template <class T> concept __ranges_forward_range = __ranges_input_range<T> && forward_iterator<decltype(begin(declval<T&>()))>;
template <class T> concept __ranges_bidirectional_range = __ranges_forward_range<T> && bidirectional_iterator<decltype(begin(declval<T&>()))>;
template <class T> concept __ranges_random_access_range = __ranges_bidirectional_range<T> && random_access_iterator<decltype(begin(declval<T&>()))>;
template <class T> concept __ftl_data_obj = requires(T& t) { t.data(); } && is_pointer_v<decltype(declval<T&>().data())>
    && is_object_v<remove_pointer_t<decltype(declval<T&>().data())>>;
template <class T> constexpr bool __ftl_data_elems() {
  if constexpr (__ftl_data_obj<T>) return is_same_v<decltype(declval<T&>().data()), add_pointer_t<iter_reference_t<decltype(begin(declval<T&>()))>>>;
  else return true;
}
template <class T> concept __ranges_contiguous_range =
    __ranges_random_access_range<T> && contiguous_iterator<decltype(begin(declval<T&>()))> && __ftl_data_elems<T>();
template <class T> concept __ranges_common_range = __ranges_range<T> && !__ftl_uncommon_f<remove_cvref_t<T>>() && is_same_v<decltype(begin(declval<T&>())), decltype(end(declval<T&>()))>;
template <class R> requires __ftl_refable<R>
struct __ranges_ref_view : __ranges_view_interface<__ranges_ref_view<R>> {
  using __ftl_borrows = void;
  R* __r;
  static void __fun(R&);
  static void __fun(R&&) = delete;
  template <class T> requires(!is_same_v<remove_cvref_t<T>, __ranges_ref_view> && is_convertible_v<T, R&> && requires { __fun(declval<T>()); })
  constexpr __ranges_ref_view(T&& t) : __r(std::addressof(static_cast<R&>(static_cast<T&&>(t)))) {}
  constexpr R& base() const { return *__r; }
  constexpr typename __ftl_ccit<R>::type begin() const { return __ftl_rb(*__r); }
  constexpr typename __ftl_ccit<R, decltype(__ftl_re(declval<R&>()))>::type end() const { return __ftl_re(*__r); }
  constexpr bool empty() const requires requires(R& x) { __ranges_empty(x); } { return __ranges_empty(*__r); }
  constexpr auto size() const requires __ranges_sized_range<R> { return __ranges_size(*__r); }
  template <class X = R> requires __ranges_contiguous_range<X> constexpr auto data() const { return std::to_address(__ftl_rb(*__r)); }
};
template <class T> inline constexpr bool __ranges_enable_view = __ftl_is_view<T>::value
    || requires { typename T::__ftl_single_pass; } || requires { typename T::__ftl_opt_view; };
template <class T> concept __ranges_view =
    __ranges_range<T> && !is_reference_v<T> && !is_const_v<T> && __ranges_enable_view<remove_cv_t<T>> && move_constructible<T>;
template <class T> concept __ranges_viewable_range = __ranges_range<T>
    && ((__ranges_view<remove_cvref_t<T>> && constructible_from<remove_cvref_t<T>, T>)
        || (!__ranges_view<remove_cvref_t<T>> && (is_lvalue_reference_v<T> || (!is_const_v<remove_reference_t<T>> && movable<remove_reference_t<T>> && !__ftl_is_il<remove_cvref_t<T>>))));
template <class I, class T> constexpr bool __ftl_out_it() {
  if constexpr (!requires(I i, T&& t) { *i = static_cast<T&&>(t); *i++ = static_cast<T&&>(t); }) return false;
  else if constexpr (__builtin_ftl_lvalue(*declval<I&>())) return !__builtin_ftl_const_obj(*declval<I&>());
  else return is_class_v<remove_cvref_t<decltype(*declval<I&>())>>;
}
template <class R, class T> concept __ranges_output_range = __ranges_range<R> && __ftl_out_it<decltype(begin(declval<R&>())), T>()
    && indirectly_writable<decltype(begin(declval<R&>())), T>;
template <class I, class S, __ranges_subrange_kind K> inline constexpr bool __ranges_enable_borrowed_range<__ranges_subrange<I, S, K>> = true;
template <class I> inline constexpr bool __ranges_enable_borrowed_range<__range_view<I>> = true;
template <class I, class P, class S> constexpr bool __ftl_tw_v<__take_while_view<I, P, S>> = true;
template <class T> constexpr bool __ftl_owned_view_f() {
  if constexpr (__ftl_tw_v<T>) return true;
  else if constexpr (__ftl_vbase_v<T>) return !__ranges_enable_borrowed_range<T> && !__ftl_sp<T>;
  else return is_class_v<T> && !__ftl_owned_container<T> && __ranges_range<T> && !__ranges_enable_view<T> && !__ranges_enable_borrowed_range<T> && !__ftl_sp<T>;
}
template <class T> constexpr bool __ftl_lv_view_f() { return (__ftl_vbase_v<T> || __ftl_owning_v<T> || __ftl_tw_v<T>) && copy_constructible<T> && !__ranges_enable_borrowed_range<T> && !__ftl_sp<T>; }
template <class R> inline constexpr bool __ranges_enable_borrowed_range<__ranges_ref_view<R>> = true;
template <class T> inline constexpr bool __ranges_enable_borrowed_range<__iota_view<T>> = true;
template <class T> inline constexpr bool __ranges_enable_borrowed_range<__iota_unb_int<T>> = true;
template <class T> inline constexpr bool __ranges_enable_borrowed_range<__iota_take<T>> = true;
template <class I> inline constexpr bool __ranges_enable_borrowed_range<__reverse_view<I>> = true;
template <class I, bool Sz> inline constexpr bool __ranges_enable_borrowed_range<__subrange_view<I, Sz>> = true;
template <class I, bool K> inline constexpr bool __ranges_enable_borrowed_range<__enumerate_view<I, K>> = true;
template <class I, unsigned long N> inline constexpr bool __ranges_enable_borrowed_range<__adjacent_view<I, N>> = true;
template <class I> inline constexpr bool __ranges_enable_borrowed_range<__slide_view<I>> = true;
template <class I> inline constexpr bool __ranges_enable_borrowed_range<__chunk_view<I>> = true;
template <class I> inline constexpr bool __ranges_enable_borrowed_range<__stride_view<I>> = true;
template <class I, class S> inline constexpr bool __ranges_enable_borrowed_range<__take_view<I, S>> = forward_iterator<I>;
template <class T> concept __ranges_borrowed_range =
    __ranges_range<T> && (is_lvalue_reference_v<T> || __ranges_enable_borrowed_range<remove_cvref_t<T>>
                          || requires { typename remove_cvref_t<T>::__ftl_borrows; });
template <class R> using __ranges_iterator_t = decltype(begin(declval<R&>()));
template <class R> using __ranges_sentinel_t = decltype(end(declval<R&>()));
template <class R> using __ranges_range_value_t = iter_value_t<__ranges_iterator_t<R>>;
template <class R> using __ranges_range_reference_t = iter_reference_t<__ranges_iterator_t<R>>;
template <class R> using __ranges_range_const_reference_t = iter_const_reference_t<__ranges_iterator_t<R>>;
template <class R> using __ranges_range_rvalue_reference_t = iter_rvalue_reference_t<__ranges_iterator_t<R>>;
template <class R> using __ranges_const_iterator_t = decltype(__ranges_cbegin(declval<R&>()));
template <class R> using __ranges_const_sentinel_t = decltype(__ranges_cend(declval<R&>()));
template <class T> concept __ranges_constant_range = __ranges_input_range<T>
    && same_as<iter_const_reference_t<__ranges_iterator_t<T>>, iter_reference_t<__ranges_iterator_t<T>>>;
template <class R> struct __ftl_rdt {};
template <class R> requires __ranges_range<R> struct __ftl_rdt<R> { using type = iter_difference_t<__ranges_iterator_t<R>>; };
template <class R> using __ranges_range_difference_t = typename __ftl_rdt<R>::type;
template <class R> struct __ftl_rst {};
template <class R> requires __ranges_sized_range<R> && requires(R& r) { r.size(); }
struct __ftl_rst<R> { using type = decltype(declval<R&>().size()); };
template <class R> requires __ranges_sized_range<R> && (!requires(R& r) { r.size(); })
struct __ftl_rst<R> { using type = make_unsigned_t<decltype(end(declval<R&>()) - begin(declval<R&>()))>; };
template <class R> using __ranges_range_size_t = typename __ftl_rst<R>::type;
template <class R> constexpr auto __ftl_common_of(R&& r);
template <class R> concept __ftl_common_ok = __ftl_rg<R> && requires(remove_reference_t<R>& r) { requires is_same_v<decltype(begin(r)), decltype(end(r))> || copyable<decltype(begin(r))>; };
struct __common_ad { using __ftl_ad = void;
  template <class R> requires __ftl_common_ok<R> constexpr auto operator()(R&& r) const {
    if constexpr (__ftl_moved_src<R>) return static_cast<R&&>(r) | *this;
    else return __ftl_common_of(static_cast<R&&>(r));
  }
  template <class R> static auto __lib(R& r) {
    using I = decltype(begin(r));
    using S = decltype(end(r));
    if constexpr (is_same_v<I, S>) {
      if constexpr (requires { r.__ftl_common(); }) return r.__ftl_common();
      else return __all_ad{}(r);
    }
    else return __ftl_cmn<false>(r);
  }
  template <class R> requires(__ftl_common_ok<R> && !__ftl_moved_src<R> && (is_lvalue_reference_v<R> || !is_array_v<remove_reference_t<R>>)) friend constexpr auto operator|(R&& r, __common_ad a) { return a(static_cast<R&&>(r)); }
};
constexpr __common_ad __views_common;
template <class R> concept __ftl_lv_or_viewable = is_lvalue_reference_v<R> || __ranges_viewable_range<R>;
struct __as_const_ad { using __ftl_ad = void;
  template <class R> requires __ftl_lv_or_viewable<R> auto operator()(R&& r) const {
    using S = remove_cvref_t<R>;
    if constexpr (__ftl_moved_src<R> || __ftl_owner<R>) return static_cast<R&&>(r) | *this;
    else if constexpr (__ftl_is_span<S>) return span<const typename S::element_type, S::extent>(r.data(), r.size());
    else if constexpr (is_lvalue_reference_v<R> && !__ranges_view<S> && __ranges_constant_range<const S>) return __ranges_ref_view<const S>(r);
    else if constexpr (__ranges_view<S> && __ranges_constant_range<S> && is_constructible_v<S, R>) return __all_ad{}(static_cast<R&&>(r));
    else if constexpr (__ftl_live_src<R> && (__ftl_container<S> || is_const_v<remove_reference_t<R>> || !__ranges_constant_range<const S>))
      return __ftl_live<remove_reference_t<R>, __as_const_ad>(r, *this);
    else if constexpr (__ftl_sent_r<R>) return (*this)(__ftl_cmn(r));
    else return __range_view<const_iterator<decltype(begin(r))>>{begin(r), end(r)};
  }
};
template <class R> requires(__ftl_rg<R> && !__ftl_owner<R> && __ftl_lv_or_viewable<R>) auto operator|(R&& r, __as_const_ad a) { return a(r); }
constexpr __as_const_ad __views_as_const;
template <class R> constexpr auto __ftl_as_rvalue_of(R&& r);
struct __as_rvalue_ad { using __ftl_ad = void;
  template <class R> requires(__ftl_rg<R> && (is_lvalue_reference_v<R> || !is_array_v<remove_reference_t<R>>))
  constexpr auto operator()(R&& r) const {
    if constexpr (__ftl_moved_src<R>) return static_cast<R&&>(r) | *this;
    else return __ftl_as_rvalue_of(static_cast<R&&>(r));
  }
};
constexpr __as_rvalue_ad __views_as_rvalue;
template <class W, class B> struct __ranges_repeat_view;
template <class T, class N> constexpr auto __views_repeat(T&& v, N n) { return __ranges_repeat_view<decay_t<T>, N>(static_cast<T&&>(v), n); }
template <class T> constexpr auto __views_repeat(T&& v) { return __ranges_repeat_view<decay_t<T>>(static_cast<T&&>(v)); }
template <class T> requires is_object_v<T> struct __empty_view : __ranges_view_interface<__empty_view<T>> {
  using __ftl_borrows = void;
  static constexpr T* begin() noexcept { return nullptr; }
  static constexpr T* end() noexcept { return nullptr; }
  static constexpr unsigned long size() noexcept { return 0; }
  static constexpr bool empty() noexcept { return true; }
  static constexpr T* data() noexcept { return nullptr; }
};
template <class T> constexpr __empty_view<T> __views_empty{};
template <class T> using __ranges_empty_view = __empty_view<T>;
template <class T> requires(move_constructible<T> && is_object_v<T>) struct __ranges_single_view : __ranges_view_base {
  __ftl_mbox<T> __v;
  template <class X = T> requires default_initializable<X> constexpr __ranges_single_view() : __v() {}
  constexpr explicit __ranges_single_view(const T& t) requires copy_constructible<T> : __v(t) {}
  constexpr explicit __ranges_single_view(T&& t) : __v(static_cast<T&&>(t)) {}
  template <class... A> requires constructible_from<T, A...>
  constexpr explicit __ranges_single_view(in_place_t, A&&... a) : __v(static_cast<A&&>(a)...) {}
  constexpr T* begin() noexcept { return &__v; }
  constexpr const T* begin() const noexcept { return &__v; }
  constexpr T* end() noexcept { return &__v + 1; }
  constexpr const T* end() const noexcept { return &__v + 1; }
  static constexpr bool empty() noexcept { return false; }
  static constexpr unsigned long size() noexcept { return 1; }
  constexpr T* data() noexcept { return &__v; }
  constexpr const T* data() const noexcept { return &__v; }
  constexpr T& operator[](long) { return __v; }
  constexpr const T& operator[](long) const { return __v; }
  constexpr T& front() { return __v; }
  constexpr const T& front() const { return __v; }
  constexpr T& back() { return __v; }
  constexpr const T& back() const { return __v; }
  constexpr explicit operator bool() const { return true; }
};
template <class T> __ranges_single_view(T) -> __ranges_single_view<T>;
struct __single_fn {
  template <class T> requires constructible_from<decay_t<T>, T&&>
  constexpr __ranges_single_view<decay_t<T>> operator()(T&& t) const {
    if constexpr (is_function_v<remove_reference_t<T>>) return __ranges_single_view<decay_t<T>>(&t);
    else return __ranges_single_view<decay_t<T>>(static_cast<T&&>(t));
  }
};
inline constexpr __single_fn __views_single{};
template <class = void> constexpr auto __views_cartesian_product() { return __views_single(tuple<>()); }
template <class... V> struct __ftl_cprod_own : __ranges_view_interface<__ftl_cprod_own<V...>> {
  using __prod = decltype(__views_cartesian_product(declval<V&>()...));
  static constexpr bool __in1 = (false || ... || __ftl_single_pass_it<decltype(begin(declval<V&>()))>);
  tuple<V...> v;
  __ftl_no_unique_address conditional_t<__in1, __ftl_np_cache<__prod>, tuple<>> __p{};
  auto& __once() {
    if (!__p.hit(0)) __p.set(__mk());
    return __p.it;
  }
  auto __mk() const { return apply([](const auto&... x) { return __views_cartesian_product(x...); }, v); }
  auto __mk() { return apply([](auto&... x) { return __views_cartesian_product(x...); }, v); }
  auto begin() { if constexpr (__in1) return __once().begin(); else return __mk().begin(); }
  auto end() { if constexpr (__in1) return __once().end(); else return __mk().end(); }
  auto begin() const { return __mk().begin(); }
  auto end() const { return __mk().end(); }
  auto size() const requires requires(const __ftl_cprod_own& o) { o.__mk().size(); } { return __mk().size(); }
};
template <class... R> requires((__ftl_moved_src<R> || (__ftl_owner<R> && !__ftl_lv_view<R>) || __ftl_live_ctr<R>) || ...) auto __views_cartesian_product(R&&... r) {
  return __ftl_cprod_own<__ftl_all_t<R>...>{{}, {__views_all(static_cast<R&&>(r))...}};
}
template <class B> using __ftl_rep_diff = conditional_t<is_signed_v<B>, B,
    conditional_t<sizeof(B) == 1, short, conditional_t<sizeof(B) == 2, int, conditional_t<sizeof(B) == 4, long, __int128>>>>;
template <class W, class B> struct __ftl_rep_it {
  using __idx = conditional_t<is_same_v<B, unreachable_sentinel_t>, long, B>;
  using iterator_concept = random_access_iterator_tag;
  using iterator_category = random_access_iterator_tag;
  using value_type = W;
  using difference_type = conditional_t<is_same_v<B, unreachable_sentinel_t>, long, __ftl_rep_diff<__idx>>;
  const W* __v = nullptr;
  __idx __i = __idx();
  constexpr const W& operator*() const noexcept { return *__v; }
  constexpr const W& operator[](difference_type) const noexcept { return *__v; }
  constexpr __ftl_rep_it& operator++() { ++__i; return *this; }
  constexpr __ftl_rep_it operator++(int) { auto t = *this; ++__i; return t; }
  constexpr __ftl_rep_it& operator--() { --__i; return *this; }
  constexpr __ftl_rep_it operator--(int) { auto t = *this; --__i; return t; }
  constexpr __ftl_rep_it& operator+=(difference_type n) { __i = (__idx)(__i + n); return *this; }
  constexpr __ftl_rep_it& operator-=(difference_type n) { __i = (__idx)(__i - n); return *this; }
  friend constexpr bool operator==(const __ftl_rep_it& a, const __ftl_rep_it& b) { return a.__i == b.__i; }
  friend constexpr auto operator<=>(const __ftl_rep_it& a, const __ftl_rep_it& b) { return a.__i <=> b.__i; }
  friend constexpr __ftl_rep_it operator+(__ftl_rep_it i, difference_type n) { i += n; return i; }
  friend constexpr __ftl_rep_it operator+(difference_type n, __ftl_rep_it i) { i += n; return i; }
  friend constexpr __ftl_rep_it operator-(__ftl_rep_it i, difference_type n) { i -= n; return i; }
  friend constexpr difference_type operator-(const __ftl_rep_it& a, const __ftl_rep_it& b) {
    return (difference_type)a.__i - (difference_type)b.__i;
  }
};
template <class W, class B = unreachable_sentinel_t> struct __ranges_repeat_view : __ranges_view_base {
  __ftl_mbox<W> __v;
  B __n = B();
  template <class X = W> requires default_initializable<X> constexpr __ranges_repeat_view() : __v() {}
  constexpr explicit __ranges_repeat_view(const W& v, B n = B()) requires copy_constructible<W> : __v(v), __n(n) {}
  constexpr explicit __ranges_repeat_view(W&& v, B n = B()) : __v(static_cast<W&&>(v)), __n(n) {}
  template <class... WA, class... BA> requires constructible_from<W, WA...> && constructible_from<B, BA...>
  constexpr explicit __ranges_repeat_view(piecewise_construct_t, tuple<WA...> w, tuple<BA...> b = tuple<>{})
      : __v(make_from_tuple<W>(static_cast<tuple<WA...>&&>(w))), __n(make_from_tuple<B>(static_cast<tuple<BA...>&&>(b))) {}
  constexpr __ftl_rep_it<W, B> begin() const { return __ftl_rep_it<W, B>{&__v, {}}; }
  constexpr auto end() const {
    if constexpr (is_same_v<B, unreachable_sentinel_t>) return unreachable_sentinel;
    else return __ftl_rep_it<W, B>{&__v, __n};
  }
  constexpr auto size() const requires (!is_same_v<B, unreachable_sentinel_t>) { return (make_unsigned_t<B>)__n; }
  constexpr const W& operator[](long) const { return __v; }
  constexpr const W& front() const { return __v; }
  constexpr const W& back() const requires (!is_same_v<B, unreachable_sentinel_t>) { return __v; }
  constexpr bool empty() const { if constexpr (is_same_v<B, unreachable_sentinel_t>) return false; else return __n == 0; }
  constexpr explicit operator bool() const { return !empty(); }
};
template <class W, class B = unreachable_sentinel_t> __ranges_repeat_view(W, B = B()) -> __ranges_repeat_view<W, B>;
template <class T> struct __ftl_is_view<__empty_view<T>> : true_type {};
template <class T> inline constexpr bool __ranges_enable_borrowed_range<__empty_view<T>> = true;
template <class C> struct __to_ad { using __ftl_ad = int;};
template <class C, class U> concept __ftl_pushable = requires(C& c, U&& x) { c.push_back(static_cast<U&&>(x)); };
template <class C, class U> concept __ftl_insertable = requires(C& c, U&& x) { c.insert(static_cast<U&&>(x)); };
template <class C, class R> requires (__ftl_rg<R> && !__ranges_view<C>) C __ranges_to(R&& r);
template <class C, class E> concept __ftl_to_nested = requires { typename C::value_type; } && __ftl_rg<E>
    && !is_convertible_v<const E&, typename C::value_type>;
template <class C, class U> void __ftl_to_add(C& c, U&& x) {
  using V = remove_cvref_t<U>;
  if constexpr (__ftl_to_nested<C, V>)
    __ftl_to_add(c, __ranges_to<typename C::value_type>(x));
  else if constexpr (requires { c.emplace_back(static_cast<U&&>(x)); }) c.emplace_back(static_cast<U&&>(x));
  else if constexpr (__ftl_pushable<C, U>) c.push_back(static_cast<U&&>(x));
  else if constexpr (requires { c.emplace(c.end(), static_cast<U&&>(x)); }) c.emplace(c.end(), static_cast<U&&>(x));
  else if constexpr (requires { c.insert(c.end(), static_cast<U&&>(x)); }) c.insert(c.end(), static_cast<U&&>(x));
  else if constexpr (__ftl_insertable<C, U>) c.insert(static_cast<U&&>(x));
  else if constexpr (requires { typename C::mapped_type; }) c.insert({get<0>(x), get<1>(x)});
  else c.insert(c.end(), static_cast<U&&>(x));
}
template <class T> struct __ftl_to_elem {
  template <class E> constexpr T operator()(E&& e) const { return __ranges_to<T>(static_cast<E&&>(e)); }
};
template <class C> concept __ftl_reservable = requires(C& c) { __ranges_size(c); }
    && requires(C& c, decltype(__ranges_size(declval<C&>())) n) {
         c.reserve(n); { c.capacity() } -> same_as<decltype(n)>; { c.max_size() } -> same_as<decltype(n)>; };
template <class I> struct __ftl_to_cat { using type = void; };
template <class I> requires requires { typename iterator_traits<I>::iterator_category; }
struct __ftl_to_cat<I> { using type = typename iterator_traits<I>::iterator_category; };
template <class C, class R, class... A> C __ftl_to_build(R&& r, A&&... a) {
  using I = decltype(begin(r));
  constexpr bool nested = __ftl_to_nested<C, remove_cvref_t<decltype(*begin(r))>>;
  if constexpr (nested) {
    __ftl_to_elem<typename C::value_type> f;
    if constexpr (is_lvalue_reference_v<R>) return __ftl_to_build<C>(__views_transform(__ranges_ref_view<remove_reference_t<R>>(r), f), static_cast<A&&>(a)...);
    else return __ftl_to_build<C>(__views_transform(static_cast<R&&>(r), f), static_cast<A&&>(a)...);
  } else if constexpr (requires { C(static_cast<R&&>(r), static_cast<A&&>(a)...); }) return C(static_cast<R&&>(r), static_cast<A&&>(a)...);
  else if constexpr (!nested && requires { C(from_range, static_cast<R&&>(r), static_cast<A&&>(a)...); })
    return C(from_range, static_cast<R&&>(r), static_cast<A&&>(a)...);
  else if constexpr (!nested && is_same_v<I, decltype(end(r))> && requires { C(begin(r), end(r), static_cast<A&&>(a)...); }
                     && derived_from<typename __ftl_to_cat<I>::type, input_iterator_tag>)
    return C(begin(r), end(r), static_cast<A&&>(a)...);
  else {
    C c(static_cast<A&&>(a)...);
    if constexpr (requires { r.size(); } && __ftl_reservable<C>)
      c.reserve(static_cast<decltype(__ranges_size(c))>(r.size()));
    for (auto i = begin(r), e = end(r); i != e; ++i) __ftl_to_add(c, *i);
    return c;
  }
}
template <class C, class R> requires (__ftl_rg<R> && !__ranges_view<C>) C __ranges_to(R&& r) { return __ftl_to_build<C>(static_cast<R&&>(r)); }
template <class C> __to_ad<C> __ranges_to() { return __to_ad<C>{}; }
template <class R, class C> requires __ftl_rg<R> C operator|(R&& r, __to_ad<C> a) { return __ranges_to<C>(static_cast<R&&>(r)); }
template <class C, class R, class A0, class... A> requires (__ftl_rg<R> && !__ranges_view<C>) C __ranges_to(R&& r, A0&& a0, A&&... a) {
  return __ftl_to_build<C>(static_cast<R&&>(r), static_cast<A0&&>(a0), static_cast<A&&>(a)...);
}
template <class C, class... A> struct __to_ad_args { using __ftl_ad = int; tuple<A...> a; };
template <class C, class A0, class... A> requires(!__ftl_rg<A0>) __to_ad_args<C, decay_t<A0>, decay_t<A>...> __ranges_to(A0&& a0, A&&... a) {
  return __to_ad_args<C, decay_t<A0>, decay_t<A>...>{{static_cast<A0&&>(a0), static_cast<A&&>(a)...}};
}
template <class R, class C, class... A> requires __ftl_rg<R> C operator|(R&& r, const __to_ad_args<C, A...>& a) {
  return apply([&](const A&... x) { return __ranges_to<C>(static_cast<R&&>(r), x...); }, a.a);
}
template <class R, class C, class... A> requires __ftl_rg<R> C operator|(R&& r, __to_ad_args<C, A...>&& a) {
  return apply([&](A&... x) { return __ranges_to<C>(static_cast<R&&>(r), static_cast<A&&>(x)...); }, a.a);
}
template <template <class...> class C, class R, class... A> auto __ftl_to_deduce() {
  if constexpr (requires { C(declval<R>(), declval<A>()...); }) return type_identity<decltype(C(declval<R>(), declval<A>()...))>{};
  else if constexpr (requires { C(from_range, declval<R>(), declval<A>()...); })
    return type_identity<decltype(C(from_range, declval<R>(), declval<A>()...))>{};
  else return type_identity<decltype(C(begin(declval<R&>()), begin(declval<R&>()), declval<A>()...))>{};
}
template <template <class...> class C, class R, class... A> requires __ftl_rg<R> auto __ranges_to(R&& r, A&&... a) {
  return __ranges_to<typename decltype(__ftl_to_deduce<C, R, A...>())::type>(static_cast<R&&>(r), static_cast<A&&>(a)...);
}
template <template <class...> class C, class... A> struct __to_tmpl_ad { using __ftl_ad = int; tuple<A...> a; };
template <template <class...> class C> __to_tmpl_ad<C> __ranges_to() { return {}; }
template <template <class...> class C, class A0, class... A> requires(!__ftl_rg<A0>)
__to_tmpl_ad<C, decay_t<A0>, decay_t<A>...> __ranges_to(A0&& a0, A&&... a) { return {{static_cast<A0&&>(a0), static_cast<A&&>(a)...}}; }
template <class R, template <class...> class C, class... A> requires __ftl_rg<R> auto operator|(R&& r, const __to_tmpl_ad<C, A...>& a) {
  return apply([&](const A&... x) { return __ranges_to<C>(static_cast<R&&>(r), x...); }, a.a);
}
template <class R, template <class...> class C, class... A> requires __ftl_rg<R> auto operator|(R&& r, __to_tmpl_ad<C, A...>&& a) {
  return apply([&](A&... x) { return __ranges_to<C>(static_cast<R&&>(r), static_cast<A&&>(x)...); }, a.a);
}
template <class R> auto __ftl_to_val(R&& r) -> iter_value_t<decltype(begin(r))>;
#define __FTL_RANGES_TO_TT(N, KV, XA)                                                                                 \
  struct __to_tt_##N {                                                                                              \
    using __ftl_ad = int;                                                                                           \
    template <class R> requires __ftl_rg<R> auto operator()(R&& r) const;                                           \
  };                                                                                                                \
  template <class... A> struct __to_tt_args_##N {                                                                   \
    using __ftl_ad = int;                                                                                           \
    tuple<A...> a;                                                                                                  \
    template <class R> requires __ftl_rg<R> auto operator()(R&& r) const;                                           \
  };                                                                                                                \
  template <class R, class... A> auto __ranges_to_##N(R&& r, A&&... a) requires __ftl_rg<R> {                         \
    using T = decltype(__ftl_to_val(r));                                                                            \
    using X = decay_t<__ftl_first_or_void_t<A...>>;                                                                 \
    if constexpr (KV) {                                                                                             \
      using K = remove_const_t<tuple_element_t<0, T>>;                                                              \
      using M = tuple_element_t<1, T>;                                                                              \
      if constexpr (XA && is_class_v<X>) return __ranges_to<N<K, M, X>>(static_cast<R&&>(r), static_cast<A&&>(a)...); \
      else return __ranges_to<N<K, M>>(static_cast<R&&>(r), static_cast<A&&>(a)...);                               \
    } else if constexpr (XA && is_class_v<X>) return __ranges_to<N<T, X>>(static_cast<R&&>(r), static_cast<A&&>(a)...); \
    else return __ranges_to<N<T>>(static_cast<R&&>(r), static_cast<A&&>(a)...);                                    \
  }                                                                                                                 \
  inline __to_tt_##N __ranges_to_##N() { return __to_tt_##N{}; }                                                    \
  template <class A0, class... A> requires(!__ftl_rg<A0>)                                                           \
  __to_tt_args_##N<decay_t<A0>, decay_t<A>...> __ranges_to_##N(A0&& a0, A&&... a) {                                 \
    return {{static_cast<A0&&>(a0), static_cast<A&&>(a)...}};                                                       \
  }                                                                                                                 \
  template <class R> requires __ftl_rg<R> auto operator|(R&& r, __to_tt_##N a) {                                    \
    return __ranges_to_##N(static_cast<R&&>(r));                                                                    \
  }                                                                                                                 \
  template <class R, class... A> requires __ftl_rg<R> auto operator|(R&& r, const __to_tt_args_##N<A...>& a) {      \
    return apply([&](const A&... x) { return __ranges_to_##N(static_cast<R&&>(r), x...); }, a.a);                   \
  }                                                                                                                 \
  template <class R, class... A> requires __ftl_rg<R> auto operator|(R&& r, __to_tt_args_##N<A...>&& a) {           \
    return apply([&](A&... x) { return __ranges_to_##N(static_cast<R&&>(r), static_cast<A&&>(x)...); }, a.a);       \
  }                                                                                                                 \
  template <class R> requires __ftl_rg<R>                                                                           \
  auto __to_tt_##N::operator()(R&& r) const { return static_cast<R&&>(r) | *this; }                                 \
  template <class... A> template <class R> requires __ftl_rg<R>                                                     \
  auto __to_tt_args_##N<A...>::operator()(R&& r) const { return static_cast<R&&>(r) | *this; }
template <class... A> struct __ftl_first_or_void { using type = void; };
template <class A0, class... A> struct __ftl_first_or_void<A0, A...> { using type = A0; };
template <class... A> using __ftl_first_or_void_t = typename __ftl_first_or_void<A...>::type;
__FTL_RANGES_TO_TT(vector, false, true)
__FTL_RANGES_TO_TT(deque, false, true)
__FTL_RANGES_TO_TT(list, false, true)
__FTL_RANGES_TO_TT(set, false, true)
__FTL_RANGES_TO_TT(multiset, false, true)
__FTL_RANGES_TO_TT(unordered_set, false, false)
__FTL_RANGES_TO_TT(map, true, true)
__FTL_RANGES_TO_TT(multimap, true, true)
__FTL_RANGES_TO_TT(unordered_map, true, false)
#undef __FTL_RANGES_TO_TT
template <class W> constexpr auto __ftl_iota_diff_f() {
  if constexpr (!is_integral_v<W>) return iter_difference_t<W>();
  else if constexpr (sizeof(iter_difference_t<W>) > sizeof(W)) return iter_difference_t<W>();
  else if constexpr (sizeof(W) < sizeof(short)) return short();
  else if constexpr (sizeof(W) < sizeof(int)) return int();
  else if constexpr (sizeof(W) < sizeof(long)) return long();
  else return (long long)0;
}
template <class W> using __ftl_iota_diff = decltype(__ftl_iota_diff_f<W>());
template <class W> concept __ftl_decrementable = incrementable<W> && requires(W i) { { --i } -> same_as<W&>; { i-- } -> same_as<W>; };
template <class W> concept __ftl_advanceable = __ftl_decrementable<W> && totally_ordered<W>
    && requires(W i, const W j, const __ftl_iota_diff<W> n) { { i += n } -> same_as<W&>; { i -= n } -> same_as<W&>; W(j + n); W(n + j); W(j - n); { j - j } -> convertible_to<__ftl_iota_diff<W>>; };
template <class W> concept __ftl_int_like = is_integral_v<W> && !is_same_v<W, bool>;
template <class W> struct __ftl_iota_cat {};
template <class W> requires incrementable<W> struct __ftl_iota_cat<W> { using iterator_category = input_iterator_tag; };
template <class W> struct __ftl_iota_iter : __ftl_iota_cat<W> {
  using iterator_concept = conditional_t<__ftl_advanceable<W>, random_access_iterator_tag,
      conditional_t<__ftl_decrementable<W>, bidirectional_iterator_tag, conditional_t<incrementable<W>, forward_iterator_tag, input_iterator_tag>>>;
  using value_type = W;
  using difference_type = __ftl_iota_diff<W>;
  W __v = W();
  __ftl_iota_iter() requires default_initializable<W> = default;
  constexpr explicit __ftl_iota_iter(W v) : __v(v) {}
  constexpr W operator*() const noexcept(is_nothrow_copy_constructible_v<W>) { return __v; }
  constexpr __ftl_iota_iter& operator++() { ++__v; return *this; }
  constexpr auto operator++(int) {
    if constexpr (incrementable<W>) { auto t = *this; ++*this; return t; }
    else ++*this;
  }
  constexpr __ftl_iota_iter& operator--() requires __ftl_decrementable<W> { --__v; return *this; }
  constexpr __ftl_iota_iter operator--(int) requires __ftl_decrementable<W> { auto t = *this; --*this; return t; }
  constexpr __ftl_iota_iter& operator+=(difference_type n) requires __ftl_advanceable<W> {
    if constexpr (__ftl_int_like<W> && !is_signed_v<W>) { if (n >= difference_type(0)) __v += static_cast<W>(n); else __v -= static_cast<W>(-n); }
    else __v += n;
    return *this;
  }
  constexpr __ftl_iota_iter& operator-=(difference_type n) requires __ftl_advanceable<W> {
    if constexpr (__ftl_int_like<W> && !is_signed_v<W>) { if (n >= difference_type(0)) __v -= static_cast<W>(n); else __v += static_cast<W>(-n); }
    else __v -= n;
    return *this;
  }
  constexpr W operator[](difference_type n) const requires __ftl_advanceable<W> { return W(__v + n); }
  friend constexpr bool operator==(const __ftl_iota_iter& x, const __ftl_iota_iter& y) requires equality_comparable<W> { return x.__v == y.__v; }
  friend constexpr bool operator<(const __ftl_iota_iter& x, const __ftl_iota_iter& y) requires totally_ordered<W> { return x.__v < y.__v; }
  __FTL_REL_FROM_LT_F(__ftl_iota_iter, requires totally_ordered<W>)
  friend constexpr auto operator<=>(const __ftl_iota_iter& x, const __ftl_iota_iter& y) requires totally_ordered<W> && three_way_comparable<W> { return x.__v <=> y.__v; }
  friend constexpr __ftl_iota_iter operator+(__ftl_iota_iter i, difference_type n) requires __ftl_advanceable<W> { i += n; return i; }
  friend constexpr __ftl_iota_iter operator+(difference_type n, __ftl_iota_iter i) requires __ftl_advanceable<W> { i += n; return i; }
  friend constexpr __ftl_iota_iter operator-(__ftl_iota_iter i, difference_type n) requires __ftl_advanceable<W> { i -= n; return i; }
  friend constexpr difference_type operator-(const __ftl_iota_iter& x, const __ftl_iota_iter& y) requires __ftl_advanceable<W> {
    using D = difference_type;
    if constexpr (__ftl_int_like<W>) {
      if constexpr (is_signed_v<W>) return D(D(x.__v) - D(y.__v));
      else return y.__v > x.__v ? D(-D(y.__v - x.__v)) : D(x.__v - y.__v);
    } else return x.__v - y.__v;
  }
};
template <class W, class B> struct __ftl_iota_sent {
  B __b = B();
  __ftl_iota_sent() = default;
  constexpr explicit __ftl_iota_sent(B b) : __b(b) {}
  friend constexpr bool operator==(const __ftl_iota_iter<W>& x, const __ftl_iota_sent& y) { return x.__v == y.__b; }
  friend constexpr iter_difference_t<W> operator-(const __ftl_iota_iter<W>& x, const __ftl_iota_sent& y) requires sized_sentinel_for<B, W> { return x.__v - y.__b; }
  friend constexpr iter_difference_t<W> operator-(const __ftl_iota_sent& x, const __ftl_iota_iter<W>& y) requires sized_sentinel_for<B, W> { return -(y - x); }
};
template <class W, class B = unreachable_sentinel_t>
  requires weakly_incrementable<W> && semiregular<B> && copyable<W> && requires(const W& w, const B& b) { w == b; w != b; }
struct __ranges_iota_view : __ranges_view_interface<__ranges_iota_view<W, B>> {
  using __it = __ftl_iota_iter<W>;
  using __se = conditional_t<is_same_v<W, B>, __it, conditional_t<is_same_v<B, unreachable_sentinel_t>, B, __ftl_iota_sent<W, B>>>;
  W __v = W();
  B __b = B();
  __ranges_iota_view() requires default_initializable<W> = default;
  constexpr explicit __ranges_iota_view(W v) : __v(v) {}
  constexpr explicit __ranges_iota_view(type_identity_t<W> v, type_identity_t<B> b) : __v(v), __b(b) {}
  constexpr explicit __ranges_iota_view(__it f, __se l) : __v(f.__v) {
    if constexpr (is_same_v<W, B>) __b = l.__v;
    else if constexpr (!is_same_v<B, unreachable_sentinel_t>) __b = l.__b;
  }
  template <class X = W> requires is_same_v<X, B>
  constexpr __ranges_iota_view(const __iota_view<X>& o) : __v(o.lo), __b(o.hi) {}
  constexpr __it begin() const { return __it(__v); }
  constexpr __se end() const {
    if constexpr (is_same_v<W, B>) return __it(__b);
    else if constexpr (is_same_v<B, unreachable_sentinel_t>) return unreachable_sentinel;
    else return __ftl_iota_sent<W, B>(__b);
  }
  constexpr bool empty() const { return __v == __b; }
  constexpr auto size() const requires(is_same_v<W, B> && __ftl_advanceable<W>) || (__ftl_int_like<W> && __ftl_int_like<B>) || sized_sentinel_for<B, W> {
    if constexpr (__ftl_int_like<W> && __ftl_int_like<B>)
      return __v < 0 ? (__b < 0 ? make_unsigned_t<common_type_t<W, B>>(-__v) - make_unsigned_t<common_type_t<W, B>>(-__b)
                                : make_unsigned_t<common_type_t<W, B>>(__b) + make_unsigned_t<common_type_t<W, B>>(-__v))
                     : make_unsigned_t<common_type_t<W, B>>(__b) - make_unsigned_t<common_type_t<W, B>>(__v);
    else return make_unsigned_t<decltype(__b - __v)>(__b - __v);
  }
};
template <class W, class B> requires(!__ftl_int_like<W> || !__ftl_int_like<B> || (is_signed_v<W> == is_signed_v<B>))
__ranges_iota_view(W, B) -> __ranges_iota_view<W, B>;
template <class W, class B> inline constexpr bool __ranges_enable_borrowed_range<__ranges_iota_view<W, B>> = true;
template <class R> struct __ftl_all_s {};
template <class R> requires __ranges_range<remove_reference_t<R>>
    && (__ranges_view<remove_cvref_t<R>> || is_lvalue_reference_v<R> || !is_const_v<remove_reference_t<R>>)
struct __ftl_all_s<R> {
  using type = conditional_t<__ranges_view<remove_cvref_t<R>>, remove_cvref_t<R>,
                             conditional_t<is_lvalue_reference_v<R>, __ranges_ref_view<remove_reference_t<R>>, __ranges_owning_view<remove_cvref_t<R>>>>;
};
template <class R> using __ftl_all_t = typename __ftl_all_s<R>::type;
template <class R> using __views_all_t = __ftl_all_t<R>;
template <class X> concept __ftl_crange = __ranges_range<X>;
template <class X> concept __ftl_csized =
    __ranges_sized_range<X> && (requires { declval<X&>().size(); } || !requires { declval<remove_cv_t<X>&>().size(); });
template <class V> constexpr auto __ftl_vsize(V& v) {
  if constexpr (requires { v.size(); }) return v.size();
  else return (unsigned long)(std::end(v) - std::begin(v));
}
template <class C> requires(!requires { typename C::__ftl_single_pass; })
struct __ftl_owning<C, __all_ad> : __ranges_view_interface<__ftl_owning<C, __all_ad>> {
  C c = C();
  __ftl_owning() requires default_initializable<C> = default;
  constexpr __ftl_owning(C&& c0) : c(static_cast<C&&>(c0)) {}
  constexpr __ftl_owning(C&& c0, __all_ad) : c(static_cast<C&&>(c0)) {}
  __ftl_owning(__ftl_owning&&) = default;
  __ftl_owning& operator=(__ftl_owning&&) = default;
  constexpr C& base() & noexcept { return c; }
  constexpr const C& base() const& noexcept { return c; }
  constexpr C&& base() && noexcept { return static_cast<C&&>(c); }
  constexpr const C&& base() const&& noexcept { return static_cast<const C&&>(c); }
  constexpr auto begin() { return std::begin(c); }
  template <class X = const C> requires __ftl_crange<X> constexpr auto begin() const { return std::begin(c); }
  constexpr auto end() { return std::end(c); }
  template <class X = const C> requires __ftl_crange<X> constexpr auto end() const { return std::end(c); }
  constexpr auto size() requires __ftl_csized<C> { return __ftl_vsize(c); }
  template <class X = const C> requires __ftl_csized<X> constexpr auto size() const { return __ftl_vsize(c); }
  constexpr auto data() requires __ranges_contiguous_range<C> { return std::to_address(std::begin(c)); }
  template <class X = const C> requires __ranges_contiguous_range<X> constexpr auto data() const { return std::to_address(std::begin(c)); }
  constexpr bool empty() requires requires(C& x) { __ranges_empty(x); } { return __ranges_empty(c); }
  template <class X = const C> requires requires(X& x) { __ranges_empty(x); } constexpr bool empty() const { return __ranges_empty(c); }
};
template <class C> inline constexpr bool __ranges_enable_borrowed_range<__ftl_owning<C, __all_ad>> = __ranges_borrowed_range<C>;
//@expand
#define __FTL_VIEW_BASE(M)                                                                                             \
  constexpr V base() const& requires copy_constructible<V> { return M; }                                               \
  constexpr V base() && { return static_cast<V&&>(M); }
//@expand
#define __FTL_VIEW_SIZE(M)                                                                                             \
  constexpr auto size() requires __ftl_csized<V> { return __ftl_vsize(M); }                                            \
  template <class X = const V> requires __ftl_csized<X> constexpr auto size() const { return __ftl_vsize(M); }
template <class V> struct __ranges_reverse_view : __ranges_view_interface<__ranges_reverse_view<V>> {
  using I = __ranges_iterator_t<V>;
  V __v = V();
  __ftl_np_cache<I> __c;
  __ranges_reverse_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_reverse_view(V v) : __v(static_cast<V&&>(v)) {}
  __FTL_VIEW_BASE(__v)
  constexpr reverse_iterator<I> begin() {
    if constexpr (__ranges_common_range<V> && !__ftl_lazy_end<I>) return reverse_iterator<I>(std::end(__v));
    else {
      if (auto b = std::begin(__v); !__c.hit(b)) __c.set(__ranges_next(b, std::end(__v)), b);
      return reverse_iterator<I>(__c.it);
    }
  }
  template <class X = const V> requires __ranges_common_range<X>
  constexpr auto begin() const { return reverse_iterator<__ranges_iterator_t<X>>(std::end(__v)); }
  constexpr reverse_iterator<I> end() { return reverse_iterator<I>(std::begin(__v)); }
  template <class X = const V> requires __ranges_common_range<X>
  constexpr auto end() const { return reverse_iterator<__ranges_iterator_t<X>>(std::begin(__v)); }
  __FTL_VIEW_SIZE(__v)
};
template <class R> __ranges_reverse_view(R&&) -> __ranges_reverse_view<__ftl_all_t<R>>;
template <class V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_reverse_view<V>> = __ranges_enable_borrowed_range<V>;
template <class V> struct __ranges_common_view : __ranges_view_interface<__ranges_common_view<V>> {
  V __v = V();
  __ranges_common_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_common_view(V v) : __v(static_cast<V&&>(v)) {}
  __FTL_VIEW_BASE(__v)
  template <class W> static constexpr auto __b(W& v) {
    using I = __ranges_iterator_t<W>;
    using S = __ranges_sentinel_t<W>;
    if constexpr (__ftl_ra<I> && __ranges_sized_range<W>) return std::begin(v);
    else return common_iterator<I, S>(std::begin(v));
  }
  template <class W> static constexpr auto __e(W& v) {
    using I = __ranges_iterator_t<W>;
    using S = __ranges_sentinel_t<W>;
    if constexpr (__ftl_ra<I> && __ranges_sized_range<W>) return std::begin(v) + (long)__ftl_vsize(v);
    else return common_iterator<I, S>(std::end(v));
  }
  constexpr auto begin() { return __b(__v); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto begin() const { return __b(__v); }
  constexpr auto end() { return __e(__v); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto end() const { return __e(__v); }
  __FTL_VIEW_SIZE(__v)
};
template <class R> __ranges_common_view(R&&) -> __ranges_common_view<__ftl_all_t<R>>;
template <class V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_common_view<V>> = __ranges_enable_borrowed_range<V>;
template <class R> constexpr auto __ftl_common_of(R&& r) {
  if constexpr ((__ftl_pview<R> || (__ftl_sent_r<R> && __ranges_sized_range<R>)) && requires { __ftl_all_t<R>(static_cast<R&&>(r)); }) {
    if constexpr (is_same_v<decltype(begin(r)), decltype(end(r))>) return __ftl_all_t<R>(static_cast<R&&>(r));
    else return __ranges_common_view<__ftl_all_t<R>>(static_cast<R&&>(r));
  } else return __common_ad::__lib(r);
}
template <class T> constexpr bool __ftl_is_rev_view = false;
template <class V> constexpr bool __ftl_is_rev_view<__ranges_reverse_view<V>> = true;
template <class R> constexpr bool __ftl_rev_named_f() {
  if constexpr (__ftl_pview<R>) return __ranges_bidirectional_range<remove_reference_t<R>> && requires(R&& r) { __ranges_reverse_view(static_cast<R&&>(r)); };
  else return false;
}
template <class R> requires(__ftl_rg<R> && __ftl_rev_named_f<R>()) constexpr auto operator|(R&& r, __reverse_ad) {
  if constexpr (__ftl_is_rev_view<remove_cvref_t<R>>) return static_cast<R&&>(r).base();
  else return __ranges_reverse_view(static_cast<R&&>(r));
}
template <class I, __ranges_subrange_kind K>
constexpr auto operator|(const __ranges_subrange<reverse_iterator<I>, reverse_iterator<I>, K>& r, __reverse_ad) {
  if constexpr (K == __ranges_subrange_kind::sized) return __ranges_subrange<I, I, K>(r.end().base(), r.begin().base(), r.size());
  else return __ranges_subrange<I, I, K>(r.end().base(), r.begin().base());
}
template <class I> constexpr auto __ftl_mv_it(I i) { return move_iterator<I>(static_cast<I&&>(i)); }
template <class I> constexpr auto __ftl_mv_it(move_iterator<I> i) { return i; }
template <class V> concept __ftl_simple_view = __ranges_view<V> && __ranges_range<const V>
    && is_same_v<__ranges_iterator_t<V>, __ranges_iterator_t<const V>> && is_same_v<__ranges_sentinel_t<V>, __ranges_sentinel_t<const V>>;
template <class V> requires __ranges_view<V> && is_same_v<V, remove_cvref_t<V>> && __ranges_input_range<V>
struct __ranges_as_rvalue_view : __ranges_view_interface<__ranges_as_rvalue_view<V>> {
  V __v = V();
  __ranges_as_rvalue_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_as_rvalue_view(V v) : __v(static_cast<V&&>(v)) {}
  __FTL_VIEW_BASE(__v)
  template <class W> static constexpr auto __e(W& v) {
    if constexpr (__ranges_common_range<W>) return __ftl_mv_it(std::end(v));
    else return move_sentinel<__ranges_sentinel_t<W>>(std::end(v));
  }
  constexpr auto begin() requires(!__ftl_simple_view<V>) { return __ftl_mv_it(std::begin(__v)); }
  template <class X = const V> requires __ftl_crange<X>
  constexpr auto begin() const { return __ftl_mv_it(std::begin(__v)); }
  constexpr auto end() requires(!__ftl_simple_view<V>) { return __e(__v); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto end() const { return __e(__v); }
  __FTL_VIEW_SIZE(__v)
};
template <class R> __ranges_as_rvalue_view(R&&) -> __ranges_as_rvalue_view<__ftl_all_t<R>>;
template <class V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_as_rvalue_view<V>> = __ranges_enable_borrowed_range<V>;
template <class V> concept __ftl_view_param = __ranges_view<V> && is_same_v<V, remove_cvref_t<V>>;
template <bool C, class T> using __ftl_maybe_const = conditional_t<C, const T, T>;
template <class V, bool C> struct __ftl_take_sent {
  using B = conditional_t<C, const V, V>;
  using S = __ranges_sentinel_t<B>;
  using I = __ranges_iterator_t<B>;
  S __e = S();
  __ftl_take_sent() = default;
  constexpr explicit __ftl_take_sent(S e) : __e(e) {}
  template <class X = V> requires C && convertible_to<__ranges_sentinel_t<X>, S>
  constexpr __ftl_take_sent(__ftl_take_sent<X, false> o) : __e(o.__e) {}
  constexpr S base() const { return __e; }
  friend constexpr bool operator==(const counted_iterator<I>& y, const __ftl_take_sent& x) { return y.count() == 0 || y.base() == x.__e; }
  template <class J, class O = conditional_t<C, V, const V>>
    requires(__ranges_range<O> && is_same_v<J, __ranges_iterator_t<O>> && !is_same_v<J, I> && sentinel_for<S, J>)
  friend constexpr bool operator==(const counted_iterator<J>& y, const __ftl_take_sent& x) { return y.count() == 0 || y.base() == x.__e; }
};
template <class V> requires __ftl_view_param<V> struct __ranges_take_view : __ranges_view_interface<__ranges_take_view<V>> {
  using D = __ranges_range_difference_t<V>;
  V __v = V();
  D __n = 0;
  __ranges_take_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_take_view(V v, D n) : __v(static_cast<V&&>(v)), __n(n) {}
  __FTL_VIEW_BASE(__v)
  template <class W> static constexpr auto __b(W& v, D n) {
    using I = __ranges_iterator_t<W>;
    if constexpr (__ranges_sized_range<W>) {
      if constexpr (__ranges_random_access_range<W>) return std::begin(v);
      else return counted_iterator<I>(std::begin(v), D(__ftl_vsize(v)) < n ? D(__ftl_vsize(v)) : n);
    } else if constexpr (sized_sentinel_for<__ranges_sentinel_t<W>, I>) {
      I it = std::begin(v);
      D k = std::end(v) - it;
      return counted_iterator<I>(static_cast<I&&>(it), k < n ? k : n);
    } else return counted_iterator<I>(std::begin(v), n);
  }
  template <bool C, class W> static constexpr auto __e(W& v, D n) {
    if constexpr (__ranges_sized_range<W>) {
      D k = D(__ftl_vsize(v)) < n ? D(__ftl_vsize(v)) : n;
      if constexpr (__ranges_random_access_range<W>) return std::begin(v) + k;
      else return default_sentinel;
    } else if constexpr (sized_sentinel_for<__ranges_sentinel_t<W>, __ranges_iterator_t<W>>) return default_sentinel;
    else return __ftl_take_sent<V, C>(std::end(v));
  }
  constexpr auto begin() { return __b(__v, __n); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto begin() const { return __b(__v, __n); }
  constexpr auto end() { return __e<false>(__v, __n); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto end() const { return __e<true>(__v, __n); }
  template <class W> static constexpr auto __sz(W& v, D n) {
    auto s = __ftl_vsize(v);
    return s < static_cast<decltype(s)>(n) ? s : static_cast<decltype(s)>(n);
  }
  constexpr auto size() requires __ftl_csized<V> { return __sz(__v, __n); }
  template <class X = const V> requires __ftl_csized<X> constexpr auto size() const { return __sz(__v, __n); }
};
template <class R> __ranges_take_view(R&&, __ranges_range_difference_t<R>) -> __ranges_take_view<__ftl_all_t<R>>;
template <class V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_take_view<V>> = __ranges_borrowed_range<V>;
template <class V> requires __ftl_view_param<V> struct __ranges_drop_view : __ranges_view_interface<__ranges_drop_view<V>> {
  using D = __ranges_range_difference_t<V>;
  using I = __ranges_iterator_t<V>;
  V __v = V();
  D __n = 0;
  __ftl_np_cache<I> __c;
  __ranges_drop_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_drop_view(V v, D n) : __v(static_cast<V&&>(v)), __n(n) {}
  __FTL_VIEW_BASE(__v)
  template <class W> static constexpr auto __b(W& v, D n) {
    auto it = std::begin(v);
    if constexpr (__ranges_random_access_range<W> && __ranges_sized_range<W>) {
      D k = D(__ftl_vsize(v));
      return it + (n < k ? n : k);
    } else {
      auto e = std::end(v);
      for (D i = 0; i < n && !(it == e); ++i) ++it;
      return it;
    }
  }
  template <class X = V> requires(!(__ftl_simple_view<X> && __ranges_random_access_range<const X> && __ftl_csized<const X>))
  constexpr auto begin() {
    if constexpr (__ranges_forward_range<V> && !(__ranges_random_access_range<V> && __ranges_sized_range<V>)) {
      if (auto b = std::begin(__v); !__c.hit(b)) __c.set(__b(__v, __n), b);
      return __c.it;
    } else return __b(__v, __n);
  }
  template <class X = const V> requires __ranges_random_access_range<X> && __ftl_csized<X>
  constexpr auto begin() const { return __b(__v, __n); }
  constexpr auto end() { return std::end(__v); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto end() const { return std::end(__v); }
  template <class W> static constexpr auto __sz(W& v, D n) {
    auto s = __ftl_vsize(v);
    auto c = static_cast<decltype(s)>(n);
    return s < c ? decltype(s)(0) : s - c;
  }
  constexpr auto size() requires __ftl_csized<V> { return __sz(__v, __n); }
  template <class X = const V> requires __ftl_csized<X> constexpr auto size() const { return __sz(__v, __n); }
};
template <class R> __ranges_drop_view(R&&, __ranges_range_difference_t<R>) -> __ranges_drop_view<__ftl_all_t<R>>;
template <class V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_drop_view<V>> = __ranges_borrowed_range<V>;
template <class V> constexpr bool __ftl_named_src_v<__ranges_take_view<V>> = true;
template <class V> constexpr bool __ftl_named_src_v<__ranges_drop_view<V>> = true;
template <class T> constexpr bool __ftl_is_rep_view = false;
template <class W, class B> constexpr bool __ftl_is_rep_view<__ranges_repeat_view<W, B>> = true;
template <class R> concept __ftl_tk_named_rv = __ftl_tk_named<R> || (!is_lvalue_reference_v<R> && __ftl_live_src<const R&> && __ftl_tk_named<const R&>);
template <class R> requires(__ftl_rg<R> && __ftl_tk_named_rv<R> && !__ftl_is_rep_view<remove_cvref_t<R>>) constexpr auto operator|(R&& r, __take_ad a) {
  return __ranges_take_view(static_cast<R&&>(r), static_cast<__ranges_range_difference_t<R>>(a.n));
}
template <class R> requires(__ftl_rg<R> && __ftl_tk_named_rv<R> && !__ftl_is_rep_view<remove_cvref_t<R>>) constexpr auto operator|(R&& r, __drop_ad a) {
  return __ranges_drop_view(static_cast<R&&>(r), static_cast<__ranges_range_difference_t<R>>(a.n));
}
template <class R, class X = remove_cvref_t<R>> requires __ftl_is_rep_view<X> constexpr auto operator|(R&& r, __take_ad a) {
  long n = a.n;
  if constexpr (!is_same_v<remove_cvref_t<decltype(r.__n)>, unreachable_sentinel_t>) n = (long)r.__n < n ? (long)r.__n : n;
  return __ranges_repeat_view<remove_cvref_t<decltype(r.__v)>, long>(static_cast<__ftl_like<R&&, remove_cvref_t<decltype(r.__v)>>>(r.__v), n);
}
template <class R, class X = remove_cvref_t<R>> requires __ftl_is_rep_view<X> constexpr auto operator|(R&& r, __drop_ad a) {
  if constexpr (is_same_v<remove_cvref_t<decltype(r.__n)>, unreachable_sentinel_t>) return X(static_cast<R&&>(r));
  else return X(static_cast<__ftl_like<R&&, remove_cvref_t<decltype(r.__v)>>>(r.__v), (long)r.__n - (a.n < (long)r.__n ? a.n : (long)r.__n));
}
template <class V, class F> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<F>
    && regular_invocable<F&, __ranges_range_reference_t<V>>
struct __ranges_transform_view;
template <class F, class X> requires(!is_member_pointer_v<remove_cv_t<F>>)
constexpr auto __ftl_tr_call(F& f, X&& x) noexcept(noexcept(f(static_cast<X&&>(x))))
    -> decltype(f(static_cast<X&&>(x))) {
  return f(static_cast<X&&>(x));
}
template <class F, class X> requires is_member_pointer_v<remove_cv_t<F>>
constexpr decltype(auto) __ftl_tr_call(F& f, X&& x) { return std::invoke(f, static_cast<X&&>(x)); }
template <class B, class F> struct __ftl_tr_c17 { using type = typename iterator_traits<__ranges_iterator_t<B>>::iterator_category; };
template <class B, class F> requires requires { typename remove_cv_t<F>::__ftl_zt; typename __ranges_iterator_t<B>::__ftl_zt_cat; }
struct __ftl_tr_c17<B, F> { using type = typename __ranges_iterator_t<B>::__ftl_zt_cat; };
template <class B, class F, bool = __ranges_forward_range<B>> struct __ftl_tr_cat {};
template <class B, class F> struct __ftl_tr_cat<B, F, true> {
  using __c = typename __ftl_tr_c17<B, F>::type;
  using iterator_category = conditional_t<__builtin_ftl_lvalue(std::invoke(declval<F&>(), *declval<__ranges_iterator_t<B>&>()))
                                          || __builtin_ftl_xvalue(std::invoke(declval<F&>(), *declval<__ranges_iterator_t<B>&>())),
      conditional_t<is_base_of_v<contiguous_iterator_tag, __c>, random_access_iterator_tag, __c>, input_iterator_tag>;
};
template <class V, class F, bool C> struct __ftl_tr_it
    : __ftl_tr_cat<__ftl_maybe_const<C, V>, __ftl_maybe_const<C, F>> {
  using Parent = __ftl_maybe_const<C, __ranges_transform_view<V, F>>;
  using Base = __ftl_maybe_const<C, V>;
  static constexpr bool __ftl_lazy_v = __ftl_lazy_end<__ranges_iterator_t<Base>>;
  using B = __ranges_iterator_t<Base>;
  using iterator_concept = conditional_t<__ranges_random_access_range<Base>, random_access_iterator_tag,
      conditional_t<__ranges_bidirectional_range<Base>, bidirectional_iterator_tag,
                    conditional_t<__ranges_forward_range<Base>, forward_iterator_tag, input_iterator_tag>>>;
  using value_type = remove_cvref_t<invoke_result_t<__ftl_maybe_const<C, F>&, __ranges_range_reference_t<Base>>>;
  using difference_type = __ranges_range_difference_t<Base>;
  B __i = B();
  Parent* __p = nullptr;
  __ftl_tr_it() requires default_initializable<B> = default;
  constexpr __ftl_tr_it(Parent& p, B i) : __i(static_cast<B&&>(i)), __p(&p) {}
  template <bool O = C> requires O && convertible_to<__ranges_iterator_t<V>, B>
  constexpr __ftl_tr_it(__ftl_tr_it<V, F, !O> o) : __i(static_cast<__ranges_iterator_t<V>&&>(o.__i)), __p(o.__p) {}
  constexpr const B& base() const& noexcept { return __i; }
  constexpr B base() && { return static_cast<B&&>(__i); }
  constexpr decltype(auto) operator*() const noexcept(noexcept(__ftl_tr_call(__p->__f, *__i))) { return __ftl_tr_call(__p->__f, *__i); }
  constexpr __ftl_tr_it& operator++() { ++__i; return *this; }
  constexpr auto operator++(int) {
    if constexpr (__ranges_forward_range<Base>) { __ftl_tr_it t = *this; ++*this; return t; }
    else ++__i;
  }
  constexpr __ftl_tr_it& operator--() requires __ranges_bidirectional_range<Base> { --__i; return *this; }
  constexpr __ftl_tr_it operator--(int) requires __ranges_bidirectional_range<Base> { __ftl_tr_it t = *this; --__i; return t; }
  constexpr __ftl_tr_it& operator+=(difference_type n) requires __ranges_random_access_range<Base> { __i += n; return *this; }
  constexpr __ftl_tr_it& operator-=(difference_type n) requires __ranges_random_access_range<Base> { __i -= n; return *this; }
  constexpr decltype(auto) operator[](difference_type n) const noexcept(false) requires __ranges_random_access_range<Base> { return std::invoke(__p->__f, __i[n]); }
  friend constexpr bool operator==(const __ftl_tr_it& x, const __ftl_tr_it& y) requires equality_comparable<B> { return x.__i == y.__i; }
  friend constexpr bool operator<(const __ftl_tr_it& x, const __ftl_tr_it& y) requires __ranges_random_access_range<Base> { return x.__i < y.__i; }
  __FTL_REL_FROM_LT_F(__ftl_tr_it, requires __ranges_random_access_range<Base>)
  friend constexpr auto operator<=>(const __ftl_tr_it& x, const __ftl_tr_it& y)
      requires __ranges_random_access_range<Base> && three_way_comparable<B> { return x.__i <=> y.__i; }
  friend constexpr __ftl_tr_it operator+(__ftl_tr_it x, difference_type n) requires __ranges_random_access_range<Base> { x += n; return x; }
  friend constexpr __ftl_tr_it operator+(difference_type n, __ftl_tr_it x) requires __ranges_random_access_range<Base> { x += n; return x; }
  friend constexpr __ftl_tr_it operator-(__ftl_tr_it x, difference_type n) requires __ranges_random_access_range<Base> { x -= n; return x; }
  friend constexpr difference_type operator-(const __ftl_tr_it& x, const __ftl_tr_it& y) requires sized_sentinel_for<B, B> { return x.__i - y.__i; }
};
template <class V, class F, bool C> struct __ftl_tr_sent {
  using Base = __ftl_maybe_const<C, V>;
  using S = __ranges_sentinel_t<Base>;
  S __e = S();
  __ftl_tr_sent() = default;
  constexpr explicit __ftl_tr_sent(S e) : __e(e) {}
  template <bool O = C> requires O && convertible_to<__ranges_sentinel_t<V>, S>
  constexpr __ftl_tr_sent(__ftl_tr_sent<V, F, !O> o) : __e(o.__e) {}
  constexpr S base() const { return __e; }
  template <bool O> requires sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<O, V>>>
  friend constexpr bool operator==(const __ftl_tr_it<V, F, O>& x, const __ftl_tr_sent& y) { return x.__i == y.__e; }
  template <bool O> requires sized_sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<O, V>>>
  friend constexpr auto operator-(const __ftl_tr_it<V, F, O>& x, const __ftl_tr_sent& y) { return x.__i - y.__e; }
  template <bool O> requires sized_sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<O, V>>>
  friend constexpr auto operator-(const __ftl_tr_sent& y, const __ftl_tr_it<V, F, O>& x) { return y.__e - x.__i; }
};
template <class V, class F> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<F>
    && regular_invocable<F&, __ranges_range_reference_t<V>>
struct __ranges_transform_view : __ranges_view_interface<__ranges_transform_view<V, F>> {
  V __v = V();
  __ftl_mbox<F> __f = F();
  __ranges_transform_view() requires default_initializable<V> && default_initializable<F> = default;
  constexpr explicit __ranges_transform_view(V v, F f) : __v(static_cast<V&&>(v)), __f(static_cast<F&&>(f)) {}
  __FTL_VIEW_BASE(__v)
  constexpr __ftl_tr_it<V, F, false> begin() { return {*this, std::begin(__v)}; }
  template <class X = const V> requires __ftl_crange<X> && regular_invocable<const F&, __ranges_range_reference_t<X>>
  constexpr __ftl_tr_it<V, F, true> begin() const { return {*this, std::begin(__v)}; }
  constexpr auto end() {
    if constexpr (__ranges_common_range<V>) return __ftl_tr_it<V, F, false>{*this, std::end(__v)};
    else return __ftl_tr_sent<V, F, false>{std::end(__v)};
  }
  template <class X = const V> requires __ftl_crange<X> && regular_invocable<const F&, __ranges_range_reference_t<X>>
  constexpr auto end() const {
    if constexpr (__ranges_common_range<X>) return __ftl_tr_it<V, F, true>{*this, std::end(__v)};
    else return __ftl_tr_sent<V, F, true>{std::end(__v)};
  }
  __FTL_VIEW_SIZE(__v)
};
template <class R, class F> __ranges_transform_view(R&&, F) -> __ranges_transform_view<__ftl_all_t<R>, F>;
template <class R, unsigned long N, class F> requires(__ftl_fwd_rg<R> && !__ftl_owner<R>) auto operator|(R&& r, __adjacent_tr_ad<N, F> a) {
  return __ranges_transform_view(__adjacent_ad<N>{}(r), __ftl_zt_fn<F>{static_cast<F&&>(a.f)});
}
template <class V, class F> constexpr bool __ftl_named_src_v<__ranges_transform_view<V, F>> = true;
template <class R> concept __ftl_std_adapts = (__ftl_named_src<R> || __ftl_live_src<R> || __ftl_pview<R> || __ftl_owned_view<R>);
template <class I, class C = typename I::iterator_category> concept __ftl_prog_tag = !is_same_v<C, input_iterator_tag>
    && !is_same_v<C, forward_iterator_tag> && !is_same_v<C, bidirectional_iterator_tag> && !is_same_v<C, random_access_iterator_tag>;
template <class R, class F> requires(__ftl_rg<R> && !__ftl_sp<R>
                                     && (requires(F& f, R& x) { invoke(f, *begin(x)); } || requires(F& f, __ftl_all_t<R>& x) { invoke(f, *begin(x)); }))
constexpr auto operator|(R&& r, __transform_ad<F> a) {
  if constexpr ((__ftl_std_adapts<R> || !is_copy_constructible_v<F> || __ftl_prog_tag<decltype(begin(r))>)
                && requires { __ranges_transform_view(static_cast<R&&>(r), static_cast<F&&>(a.f)); })
    return __ranges_transform_view(static_cast<R&&>(r), static_cast<F&&>(a.f));
  else return __ftl_lib_transform(r, static_cast<F&&>(a.f));
}
template <class V, class P> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<P>
    && requires(P& p, __ranges_range_reference_t<V> r) { { std::invoke(p, r) } -> convertible_to<bool>; }
struct __ranges_filter_view;
template <class V, bool = __ranges_forward_range<V>> struct __ftl_flt_cat {};
template <class V> struct __ftl_flt_cat<V, true> {
  using __c = typename iterator_traits<__ranges_iterator_t<V>>::iterator_category;
  using iterator_category = conditional_t<is_base_of_v<bidirectional_iterator_tag, __c>, bidirectional_iterator_tag,
                                          conditional_t<is_base_of_v<forward_iterator_tag, __c>, forward_iterator_tag, __c>>;
};
template <class V, class P> struct __ftl_flt_it : __ftl_flt_cat<V> { using __ftl_unsz_it = void;
  using B = __ranges_iterator_t<V>;
  static constexpr bool __ftl_lazy_v = __ftl_lazy_end<B>;
  using iterator_concept = conditional_t<__ranges_bidirectional_range<V>, bidirectional_iterator_tag,
                                         conditional_t<__ranges_forward_range<V>, forward_iterator_tag, input_iterator_tag>>;
  using value_type = __ranges_range_value_t<V>;
  using difference_type = __ranges_range_difference_t<V>;
  B __i = B();
  __ranges_filter_view<V, P>* __p = nullptr;
  __ftl_flt_it() requires default_initializable<B> = default;
  constexpr __ftl_flt_it(__ranges_filter_view<V, P>& p, B i) : __i(static_cast<B&&>(i)), __p(&p) {}
  constexpr const B& base() const& noexcept { return __i; }
  constexpr B base() && { return static_cast<B&&>(__i); }
  constexpr decltype(auto) operator*() const { return *__i; }
  constexpr B operator->() const requires(is_pointer_v<B> || requires(const B& b) { b.operator->(); }) && copyable<B> { return __i; }
  constexpr __ftl_flt_it& operator++() {
    auto e = std::end(__p->__v);
    for (++__i; !(__i == e) && !std::invoke(__p->__p, *__i); ++__i) {}
    return *this;
  }
  constexpr auto operator++(int) {
    if constexpr (__ranges_forward_range<V>) { __ftl_flt_it t = *this; ++*this; return t; }
    else ++*this;
  }
  constexpr __ftl_flt_it& operator--() requires __ranges_bidirectional_range<V> {
    do --__i; while (!std::invoke(__p->__p, *__i));
    return *this;
  }
  constexpr __ftl_flt_it operator--(int) requires __ranges_bidirectional_range<V> { __ftl_flt_it t = *this; --*this; return t; }
  friend constexpr bool operator==(const __ftl_flt_it& x, const __ftl_flt_it& y) requires equality_comparable<B> { return x.__i == y.__i; }
  friend constexpr decltype(auto) iter_move(const __ftl_flt_it& i) noexcept(noexcept(__ranges_iter_move(declval<const B&>()))) { return __ranges_iter_move(i.__i); }
  friend constexpr void iter_swap(const __ftl_flt_it& x, const __ftl_flt_it& y) noexcept(__ftl_iswap_nx<B, B>()) requires indirectly_swappable<B> { __ranges_iter_swap(x.__i, y.__i); }
};
template <class V, class P> struct __ftl_flt_sent {
  using S = __ranges_sentinel_t<V>;
  S __e = S();
  __ftl_flt_sent() = default;
  constexpr explicit __ftl_flt_sent(__ranges_filter_view<V, P>& p) : __e(std::end(p.__v)) {}
  constexpr S base() const { return __e; }
  friend constexpr bool operator==(const __ftl_flt_it<V, P>& x, const __ftl_flt_sent& y) { return x.__i == y.__e; }
};
template <class V, class P> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<P>
    && requires(P& p, __ranges_range_reference_t<V> r) { { std::invoke(p, r) } -> convertible_to<bool>; }
struct __ranges_filter_view : __ranges_view_interface<__ranges_filter_view<V, P>> {
  using I = __ranges_iterator_t<V>;
  V __v = V();
  __ftl_mbox<P> __p = P();
  __ftl_np_cache<I> __c;
  __ranges_filter_view() requires default_initializable<V> && default_initializable<P> = default;
  constexpr explicit __ranges_filter_view(V v, P p) : __v(static_cast<V&&>(v)), __p(static_cast<P&&>(p)) {}
  __FTL_VIEW_BASE(__v)
  constexpr const P& pred() const { return __p; }
  constexpr I __first() {
    I i = std::begin(__v);
    auto e = std::end(__v);
    while (!(i == e) && !std::invoke(__p, *i)) ++i;
    return i;
  }
  constexpr __ftl_flt_it<V, P> begin() {
    if constexpr (__ranges_forward_range<V>) {
      if (auto b = std::begin(__v); !__c.hit(b)) __c.set(__first(), b);
      return {*this, __c.it};
    } else return {*this, __first()};
  }
  constexpr auto end() {
    if constexpr (__ranges_common_range<V>) return __ftl_flt_it<V, P>{*this, std::end(__v)};
    else return __ftl_flt_sent<V, P>{*this};
  }
};
template <class R, class P> __ranges_filter_view(R&&, P) -> __ranges_filter_view<__ftl_all_t<R>, P>;
template <class V, class P> constexpr bool __ftl_named_src_v<__ranges_filter_view<V, P>> = true;
template <class R, class P> requires(__ftl_rg<R> && !__ftl_sp<R> && requires(P& f, R& x) { invoke(f, *begin(x)); })
constexpr auto operator|(R&& r, __filter_ad<P> a) {
  if constexpr ((__ftl_std_adapts<R> || __ftl_is_span<remove_cvref_t<R>> || __ftl_sent_r<R>) && requires { __ranges_filter_view(static_cast<R&&>(r), static_cast<P&&>(a.pred)); })
    return __ranges_filter_view(static_cast<R&&>(r), static_cast<P&&>(a.pred));
  else return __mk_filter(begin(r), end(r), static_cast<P&&>(a.pred));
}
template <class V, class P> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<P>
    && indirect_unary_predicate<const P, __ranges_iterator_t<V>>
struct __ranges_drop_while_view : __ranges_view_interface<__ranges_drop_while_view<V, P>> {
  using I = __ranges_iterator_t<V>;
  V __v;
  __ftl_mbox<P> __p;
  __ftl_np_cache<I> __c;
  constexpr __ranges_drop_while_view() requires default_initializable<V> && default_initializable<P> : __v(), __p() {}
  constexpr explicit __ranges_drop_while_view(V v, P p) : __v(static_cast<V&&>(v)), __p(static_cast<P&&>(p)) {}
  __FTL_VIEW_BASE(__v)
  constexpr const P& pred() const { return __p; }
  constexpr I begin() {
    if constexpr (forward_iterator<I>) {
      I b = std::begin(__v);
      if (__c.hit(b)) return __c.it;
      __c.set(__skip(b), b);
      return __c.it;
    } else return __skip(std::begin(__v));
  }
  constexpr I __skip(I i) {
    auto e = std::end(__v);
    while (!(i == e) && std::invoke(static_cast<const P&>(__p), *i)) ++i;
    return i;
  }
  constexpr auto end() { return std::end(__v); }
};
template <class R, class P> __ranges_drop_while_view(R&&, P) -> __ranges_drop_while_view<__ftl_all_t<R>, P>;
template <class R, class P> auto __ftl_dw_named(R&& r, P p) { return __ranges_drop_while_view<__ftl_all_t<R>, P>(static_cast<R&&>(r), static_cast<P&&>(p)); }
template <class V, class P> inline constexpr bool __ranges_enable_borrowed_range<__ranges_drop_while_view<V, P>> = __ranges_enable_borrowed_range<V>;
template <class V, class P, bool C> struct __ftl_tw_sent {
  using B = conditional_t<C, const V, V>;
  using S = __ranges_sentinel_t<B>;
  S __e = S();
  const P* __p = nullptr;
  __ftl_tw_sent() = default;
  constexpr explicit __ftl_tw_sent(S e, const P* p) : __e(e), __p(p) {}
  template <bool C2> requires(C && !C2 && is_convertible_v<__ranges_sentinel_t<V>, S>)
  constexpr __ftl_tw_sent(__ftl_tw_sent<V, P, C2> s) : __e(static_cast<S>(s.__e)), __p(s.__p) {}
  constexpr S base() const { return __e; }
  template <class It> requires requires(const It& x, const S& e) { x == e; }
  friend constexpr bool operator==(const It& x, const __ftl_tw_sent& y) { return x == y.__e || !invoke(*y.__p, *x); }
  friend constexpr bool operator==(const __ranges_iterator_t<B>& x, const __ftl_tw_sent& y) {
    return x == y.__e || !invoke(*y.__p, *x);
  }
};
template <class V, class P> requires __ftl_view_param<V> && __ranges_input_range<V> && is_object_v<P>
    && indirect_unary_predicate<const P, __ranges_iterator_t<V>>
struct __ranges_take_while_view : __ranges_view_interface<__ranges_take_while_view<V, P>> {
  V __v;
  __ftl_mbox<P> __p;
  constexpr __ranges_take_while_view() requires default_initializable<V> && default_initializable<P> : __v(), __p() {}
  constexpr explicit __ranges_take_while_view(V v, P p) : __v(static_cast<V&&>(v)), __p(static_cast<P&&>(p)) {}
  __FTL_VIEW_BASE(__v)
  constexpr const P& pred() const { return __p; }
  constexpr auto begin() requires(!__ftl_simple_view<V>) { return std::begin(__v); }
  template <class X = const V> requires __ftl_crange<X> && is_invocable_v<const P&, __ranges_range_reference_t<X>>
  constexpr auto begin() const { return std::begin(__v); }
  constexpr auto end() requires(!__ftl_simple_view<V>) { return __ftl_tw_sent<V, P, false>(std::end(__v), &__p); }
  template <class X = const V> requires __ftl_crange<X> && is_invocable_v<const P&, __ranges_range_reference_t<X>>
  constexpr auto end() const { return __ftl_tw_sent<V, P, true>(std::end(__v), &__p); }
};
template <class R, class P> __ranges_take_while_view(R&&, P) -> __ranges_take_while_view<__ftl_all_t<R>, P>;
template <class R, class P> auto __ftl_tw_named(R& r, P p) { return __ranges_take_while_view<__ftl_all_t<R&>, P>(r, static_cast<P&&>(p)); }
template <class T, unsigned long N> concept __ftl_has_tuple_elem = requires(T t) {
  typename tuple_size<T>::type;
  requires N < tuple_size_v<T>;
  typename tuple_element_t<N, T>;
  { std::get<N>(t) } -> convertible_to<const tuple_element_t<N, T>&>;
};
template <class V, unsigned long N> concept __ftl_elem_ok = __ranges_input_range<V> && __ftl_view_param<V>
    && __ftl_has_tuple_elem<__ranges_range_value_t<V>, N> && __ftl_has_tuple_elem<remove_reference_t<__ranges_range_reference_t<V>>, N>
    && (is_reference_v<__ranges_range_reference_t<V>> || move_constructible<tuple_element_t<N, __ranges_range_reference_t<V>>>);
template <class B, unsigned long N, bool = __ranges_forward_range<B>> struct __ftl_elem_cat {};
template <class B, unsigned long N> struct __ftl_elem_cat<B, N, true> {
  using __c = typename iterator_traits<__ranges_iterator_t<B>>::iterator_category;
  using iterator_category = conditional_t<!__builtin_ftl_lvalue(std::get<N>(*declval<__ranges_iterator_t<B>&>())), input_iterator_tag,
                                          conditional_t<is_base_of_v<random_access_iterator_tag, __c>, random_access_iterator_tag, __c>>;
};
template <class V, unsigned long N, bool C> struct __ftl_elem_it : __ftl_elem_cat<__ftl_maybe_const<C, V>, N> {
  using Base = __ftl_maybe_const<C, V>;
  using B = __ranges_iterator_t<Base>;
  static constexpr bool __ftl_lazy_v = __ftl_lazy_end<B>;
  B __i = B();
  using iterator_concept = conditional_t<__ranges_random_access_range<Base>, random_access_iterator_tag,
      conditional_t<__ranges_bidirectional_range<Base>, bidirectional_iterator_tag, conditional_t<__ranges_forward_range<Base>, forward_iterator_tag, input_iterator_tag>>>;
  using difference_type = __ranges_range_difference_t<Base>;
  using value_type = remove_cvref_t<tuple_element_t<N, __ranges_range_value_t<Base>>>;
  using D = difference_type;
  __ftl_elem_it() requires default_initializable<B> = default;
  constexpr explicit __ftl_elem_it(B i) : __i(static_cast<B&&>(i)) {}
  template <bool C2> requires(C && !C2 && convertible_to<__ranges_iterator_t<V>, B>)
  constexpr __ftl_elem_it(__ftl_elem_it<V, N, C2> o) : __i(static_cast<__ranges_iterator_t<V>&&>(o.__i)) {}
  constexpr const B& base() const& noexcept { return __i; }
  constexpr B base() && { return static_cast<B&&>(__i); }
  using __R = __ranges_range_reference_t<Base>;
  static constexpr bool __gv = (__builtin_ftl_lvalue(std::get<N>(*declval<B&>())) || __builtin_ftl_xvalue(std::get<N>(*declval<B&>())));
  constexpr auto&& operator*() const requires(is_reference_v<__R> && __gv) { return std::get<N>(*__i); }
  constexpr auto operator*() const requires(is_reference_v<__R> && !__gv) { return std::get<N>(*__i); }
  constexpr remove_cv_t<tuple_element_t<N, __R>> operator*() const requires(!is_reference_v<__R>) {
    return static_cast<remove_cv_t<tuple_element_t<N, __R>>>(std::get<N>(*__i));
  }
  constexpr __ftl_elem_it& operator++() { ++__i; return *this; }
  constexpr auto operator++(int) {
    if constexpr (__ranges_forward_range<Base>) { __ftl_elem_it t = *this; ++__i; return t; }
    else ++__i;
  }
  constexpr __ftl_elem_it& operator--() requires __ranges_bidirectional_range<Base> { --__i; return *this; }
  constexpr __ftl_elem_it operator--(int) requires __ranges_bidirectional_range<Base> { __ftl_elem_it t = *this; --__i; return t; }
  constexpr __ftl_elem_it& operator+=(D n) requires __ranges_random_access_range<Base> { __i += n; return *this; }
  constexpr __ftl_elem_it& operator-=(D n) requires __ranges_random_access_range<Base> { __i -= n; return *this; }
  constexpr decltype(auto) operator[](D n) const requires __ranges_random_access_range<Base> { return *(*this + n); }
  friend constexpr bool operator==(const __ftl_elem_it& x, const __ftl_elem_it& y) requires equality_comparable<B> { return x.__i == y.__i; }
  friend constexpr bool operator<(const __ftl_elem_it& x, const __ftl_elem_it& y) requires __ranges_random_access_range<Base> { return x.__i < y.__i; }
  __FTL_REL_FROM_LT_F(__ftl_elem_it, requires __ranges_random_access_range<Base>)
  friend constexpr auto operator<=>(const __ftl_elem_it& x, const __ftl_elem_it& y) requires __ranges_random_access_range<Base> && three_way_comparable<B> { return x.__i <=> y.__i; }
  friend constexpr __ftl_elem_it operator+(__ftl_elem_it x, D n) requires __ranges_random_access_range<Base> { x += n; return x; }
  friend constexpr __ftl_elem_it operator+(D n, __ftl_elem_it x) requires __ranges_random_access_range<Base> { x += n; return x; }
  friend constexpr __ftl_elem_it operator-(__ftl_elem_it x, D n) requires __ranges_random_access_range<Base> { x -= n; return x; }
  friend constexpr D operator-(const __ftl_elem_it& x, const __ftl_elem_it& y) requires sized_sentinel_for<B, B> { return x.__i - y.__i; }
};
template <class V, unsigned long N, bool C> struct __ftl_elem_sent {
  using Base = __ftl_maybe_const<C, V>;
  using S = __ranges_sentinel_t<Base>;
  S __e = S();
  __ftl_elem_sent() = default;
  constexpr explicit __ftl_elem_sent(S e) : __e(static_cast<S&&>(e)) {}
  template <bool C2> requires(C && !C2 && convertible_to<__ranges_sentinel_t<V>, S>)
  constexpr __ftl_elem_sent(__ftl_elem_sent<V, N, C2> o) : __e(static_cast<__ranges_sentinel_t<V>&&>(o.__e)) {}
  constexpr S base() const { return __e; }
  template <bool C2> requires sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<C2, V>>>
  friend constexpr bool operator==(const __ftl_elem_it<V, N, C2>& x, const __ftl_elem_sent& y) { return x.__i == y.__e; }
  template <bool C2> requires sized_sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<C2, V>>>
  friend constexpr auto operator-(const __ftl_elem_it<V, N, C2>& x, const __ftl_elem_sent& y) { return x.__i - y.__e; }
  template <bool C2> requires sized_sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<C2, V>>>
  friend constexpr auto operator-(const __ftl_elem_sent& y, const __ftl_elem_it<V, N, C2>& x) { return y.__e - x.__i; }
};
template <class V, unsigned long N> requires __ftl_elem_ok<V, N>
struct __ranges_elements_view : __ranges_view_interface<__ranges_elements_view<V, N>> {
  V __v = V();
  __ranges_elements_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_elements_view(V v) : __v(static_cast<V&&>(v)) {}
  __FTL_VIEW_BASE(__v)
  template <bool C, class W> static constexpr auto __e(W& v) {
    if constexpr (__ranges_common_range<W>) return __ftl_elem_it<V, N, C>(std::end(v));
    else return __ftl_elem_sent<V, N, C>(std::end(v));
  }
  constexpr auto begin() requires(!__ftl_simple_view<V>) { return __ftl_elem_it<V, N, false>(std::begin(__v)); }
  template <class X = const V> requires __ftl_crange<X>
  constexpr auto begin() const { return __ftl_elem_it<V, N, true>(std::begin(__v)); }
  constexpr auto end() requires(!__ftl_simple_view<V>) { return __e<false>(__v); }
  template <class X = const V> requires __ftl_crange<X> constexpr auto end() const { return __e<true>(__v); }
  __FTL_VIEW_SIZE(__v)
};
template <class V, unsigned long N> inline constexpr bool __ranges_enable_borrowed_range<__ranges_elements_view<V, N>> = __ranges_enable_borrowed_range<V>;
template <class V> using __ranges_keys_view = __ranges_elements_view<V, 0>;
template <class V> using __ranges_values_view = __ranges_elements_view<V, 1>;
template <class R> concept __ftl_view_cls = is_base_of_v<__ftl_view_base, remove_cvref_t<R>> || __ftl_vbase_v<remove_cvref_t<R>>;
template <class R> concept __ftl_named_ok = !__ftl_sp<R> && requires { typename __ftl_all_t<R>; }
    && (__ranges_enable_borrowed_range<__ftl_all_t<R>> || __ftl_named_src<R> || __ftl_owned_view<R> || is_base_of_v<__ftl_view_base, remove_cvref_t<R>> || __ftl_vbase_v<remove_cvref_t<R>>);
template <class R, unsigned long N> concept __ftl_elem_named = !__ftl_owned_container<R> && __ftl_named_ok<R> && __ftl_elem_ok<__ftl_all_t<R>, N>;
template <unsigned long N> template <class R> requires __ftl_rg<R> && __ftl_elem_src<R, N>
constexpr auto __elements_ad<N>::operator()(R&& r) const {
  if constexpr (__ftl_moved_src<R>) return static_cast<R&&>(r) | *this;
  else if constexpr (__ftl_elem_named<R, N>) return __ranges_elements_view<__ftl_all_t<R>, N>(static_cast<R&&>(r));
  else if constexpr (__ftl_sent_r<R>) return __mk_elements<N>(__ftl_cmn(r));
  else return __mk_elements<N>(r);
}
template <class R, unsigned long N> requires(__ftl_rg<R> && !__ftl_owned_container<R> && __ftl_elem_src<R, N>)
constexpr auto operator|(R&& r, __elements_ad<N> a) { return a(static_cast<R&&>(r)); }
template <class R> constexpr auto __ftl_as_rvalue_of(R&& r) {
  if constexpr (same_as<iter_rvalue_reference_t<decltype(begin(r))>, iter_reference_t<decltype(begin(r))>>) {
    if constexpr (__ftl_named_ok<R> && requires { __ftl_all_t<R>(static_cast<R&&>(r)); }) return __ftl_all_t<R>(static_cast<R&&>(r));
    else return __all_ad{}(static_cast<R&&>(r));
  } else if constexpr (__ftl_named_ok<R> && (__ftl_view_cls<R> || __ftl_live_src<R>) && requires { __ranges_as_rvalue_view(static_cast<R&&>(r)); }) return __ranges_as_rvalue_view(static_cast<R&&>(r));
  else if constexpr (__ftl_sent_r<R>) return __ftl_as_rvalue_of(__ftl_cmn(r));
  else return __range_view<move_iterator<decltype(begin(r))>>{move_iterator(begin(r)), move_iterator(end(r))};
}
template <class R> requires(__ftl_rg<R> && !__ftl_owned_container<R> && (is_lvalue_reference_v<R> || !is_array_v<remove_reference_t<R>>))
constexpr auto operator|(R&& r, __as_rvalue_ad a) { return a(static_cast<R&&>(r)); }
template <auto> struct __ftl_req_const;
template <class R> concept __ftl_tiny_range = __ranges_sized_range<R> && requires { typename __ftl_req_const<remove_reference_t<R>::size()>; }
    && (remove_reference_t<R>::size() <= 1);
template <class V, class P> requires __ranges_input_range<V> && __ranges_forward_range<P> && __ranges_view<V> && __ranges_view<P>
    && indirectly_comparable<__ranges_iterator_t<V>, __ranges_iterator_t<P>, __ranges_equal_to>
    && (__ranges_forward_range<V> || __ftl_tiny_range<P>)
struct __ranges_lazy_split_view;
template <class V, class P, bool C> struct __ftl_lsp_inner;
template <class R> struct __ftl_rvt { using type = __ranges_range_value_t<R>; };
template <class V, class P, bool C> struct __ftl_lsp_outer;
struct __ftl_no_pos {};
template <class B, bool = __ranges_forward_range<B>> struct __ftl_lsp_ocat {};
template <class B> struct __ftl_lsp_ocat<B, true> { using iterator_category = input_iterator_tag; };
template <class V, class P, bool C> struct __ftl_lsp_value : __ranges_view_interface<__ftl_lsp_value<V, P, C>> {
  __ftl_lsp_outer<V, P, C> __i = __ftl_lsp_outer<V, P, C>();
  __ftl_lsp_value() = default;
  constexpr explicit __ftl_lsp_value(__ftl_lsp_outer<V, P, C> i) : __i(static_cast<__ftl_lsp_outer<V, P, C>&&>(i)) {}
  constexpr __ftl_lsp_inner<V, P, C> begin() const { return __ftl_lsp_inner<V, P, C>(__i); }
  constexpr default_sentinel_t end() const noexcept { return default_sentinel; }
};
template <class V, class P, bool C> struct __ftl_lsp_outer : __ftl_lsp_ocat<__ftl_maybe_const<C, V>> {
  using Parent = __ftl_maybe_const<C, __ranges_lazy_split_view<V, P>>;
  using Base = __ftl_maybe_const<C, V>;
  using I = __ranges_iterator_t<Base>;
  static constexpr bool fwd = __ranges_forward_range<V>;
  Parent* __p = nullptr;
  conditional_t<fwd, I, __ftl_no_pos> __c = {};
  bool __te = false;
  using iterator_concept = conditional_t<__ranges_forward_range<Base>, forward_iterator_tag, input_iterator_tag>;
  using value_type = __ftl_lsp_value<V, P, C>;
  using difference_type = iter_difference_t<I>;
  __ftl_lsp_outer() = default;
  constexpr explicit __ftl_lsp_outer(Parent& p) requires(!__ranges_forward_range<Base>) : __p(&p) {}
  constexpr __ftl_lsp_outer(Parent& p, I c) requires __ranges_forward_range<Base> : __p(&p), __c(static_cast<I&&>(c)) {}
  template <bool C2> requires(C && !C2 && convertible_to<__ranges_iterator_t<V>, I>)
  constexpr __ftl_lsp_outer(__ftl_lsp_outer<V, P, C2> o) : __p(o.__p), __te(o.__te) {
    if constexpr (fwd) __c = static_cast<I>(static_cast<__ranges_iterator_t<V>&&>(o.__c));
  }
  constexpr I& __cur() { if constexpr (fwd) return __c; else return __p->__cur.it; }
  constexpr const I& __cur() const { if constexpr (fwd) return __c; else return __p->__cur.it; }
  constexpr value_type operator*() const { return value_type(*this); }
  constexpr __ftl_lsp_outer& operator++() {
    const auto e = std::end(__p->__b);
    I& c = __cur();
    if (c == e) { __te = false; return *this; }
    auto pb = std::begin(__p->__pat);
    auto pe = std::end(__p->__pat);
    if (pb == pe) ++c;
    else if constexpr (__ftl_tiny_range<P>) {
      while (!(c == e) && !(*c == *pb)) ++c;
      if (!(c == e)) { ++c; if (c == e) __te = true; }
    } else {
      do {
        auto b = c;
        auto p = pb;
        while (!(b == e) && !(p == pe) && *b == *p) ++b, ++p;
        if (p == pe) { c = b; if (c == e) __te = true; break; }
      } while (!(++c == e));
    }
    return *this;
  }
  constexpr decltype(auto) operator++(int) {
    if constexpr (__ranges_forward_range<Base>) { auto t = *this; ++*this; return t; }
    else ++*this;
  }
  friend constexpr bool operator==(const __ftl_lsp_outer& x, const __ftl_lsp_outer& y) requires __ranges_forward_range<Base> {
    return x.__c == y.__c && x.__te == y.__te;
  }
  friend constexpr bool operator==(const __ftl_lsp_outer& x, default_sentinel_t) {
    return x.__cur() == std::end(x.__p->__b) && !x.__te;
  }
};
template <class B, bool = __ranges_forward_range<B>> struct __ftl_lsp_icat {};
template <class B> struct __ftl_lsp_icat<B, true> {
  using __c = typename iterator_traits<__ranges_iterator_t<B>>::iterator_category;
  using iterator_category = conditional_t<is_base_of_v<forward_iterator_tag, __c>, forward_iterator_tag, __c>;
};
template <class V, class P, bool C> struct __ftl_lsp_inner : __ftl_lsp_icat<__ftl_maybe_const<C, V>> {
  using Base = __ftl_maybe_const<C, V>;
  using I = __ranges_iterator_t<Base>;
  __ftl_lsp_outer<V, P, C> __i = __ftl_lsp_outer<V, P, C>();
  bool __inc = false;
  using iterator_concept = typename __ftl_lsp_outer<V, P, C>::iterator_concept;
  using value_type = iter_value_t<I>;
  using difference_type = iter_difference_t<I>;
  __ftl_lsp_inner() = default;
  constexpr explicit __ftl_lsp_inner(__ftl_lsp_outer<V, P, C> i) : __i(static_cast<__ftl_lsp_outer<V, P, C>&&>(i)) {}
  constexpr const I& base() const& noexcept { return __i.__cur(); }
  constexpr I base() && requires __ranges_forward_range<V> { return static_cast<I&&>(__i.__cur()); }
  constexpr decltype(auto) operator*() const { return *__i.__cur(); }
  constexpr __ftl_lsp_inner& operator++() {
    __inc = true;
    if constexpr (!__ranges_forward_range<Base>)
      if constexpr (P::size() == 0) return *this;
    ++__i.__cur();
    return *this;
  }
  constexpr decltype(auto) operator++(int) {
    if constexpr (__ranges_forward_range<Base>) { auto t = *this; ++*this; return t; }
    else ++*this;
  }
  friend constexpr bool operator==(const __ftl_lsp_inner& x, const __ftl_lsp_inner& y) requires __ranges_forward_range<Base> {
    return x.__i.__cur() == y.__i.__cur();
  }
  friend constexpr bool operator==(const __ftl_lsp_inner& x, default_sentinel_t) {
    auto pc = std::begin(x.__i.__p->__pat);
    auto pe = std::end(x.__i.__p->__pat);
    auto e = std::end(x.__i.__p->__b);
    if constexpr (__ftl_tiny_range<P>) {
      const auto& c = x.__i.__cur();
      if (c == e) return true;
      if (pc == pe) return x.__inc;
      return *c == *pc;
    } else {
      auto c = x.__i.__cur();
      if (c == e) return true;
      if (pc == pe) return x.__inc;
      do {
        if (!(*c == *pc)) return false;
        if (++pc == pe) return true;
      } while (!(++c == e));
      return false;
    }
  }
  friend constexpr decltype(auto) iter_move(const __ftl_lsp_inner& i) noexcept(noexcept(__ranges_iter_move(declval<const I&>()))) {
    return __ranges_iter_move(i.__i.__cur());
  }
  friend constexpr void iter_swap(const __ftl_lsp_inner& x, const __ftl_lsp_inner& y) noexcept(__ftl_iswap_nx<I, I>())
    requires indirectly_swappable<I> {
    __ftl_iswap(x.__i.__cur(), y.__i.__cur());
  }
};
template <class V, class P> requires __ranges_input_range<V> && __ranges_forward_range<P> && __ranges_view<V> && __ranges_view<P>
    && indirectly_comparable<__ranges_iterator_t<V>, __ranges_iterator_t<P>, __ranges_equal_to>
    && (__ranges_forward_range<V> || __ftl_tiny_range<P>)
struct __ranges_lazy_split_view : __ranges_view_interface<__ranges_lazy_split_view<V, P>> {
  V __b = V();
  P __pat = P();
  __ftl_np_cache<__ranges_iterator_t<V>> __cur;
  static constexpr bool __simple = __ftl_simple_view<V> && __ftl_simple_view<P>;
  __ranges_lazy_split_view() requires default_initializable<V> && default_initializable<P> = default;
  constexpr explicit __ranges_lazy_split_view(V b, P p) : __b(static_cast<V&&>(b)), __pat(static_cast<P&&>(p)) {}
  template <class R> requires __ranges_input_range<R> && constructible_from<__ftl_all_t<R>, R> && constructible_from<V, __ftl_all_t<R>>
      && constructible_from<P, __ranges_single_view<__ranges_range_value_t<R>>>
  constexpr explicit __ranges_lazy_split_view(R&& r, typename __ftl_rvt<R>::type e)
      : __b(__ftl_all_t<R>(static_cast<R&&>(r))), __pat(__ranges_single_view<__ranges_range_value_t<R>>(static_cast<__ranges_range_value_t<R>&&>(e))) {}
  __FTL_VIEW_BASE(__b)
  constexpr auto begin() {
    if constexpr (__ranges_forward_range<V>) return __ftl_lsp_outer<V, P, __simple>(*this, std::begin(__b));
    else { __cur.set(std::begin(__b)); return __ftl_lsp_outer<V, P, false>(*this); }
  }
  template <class X = const V> requires __ranges_forward_range<V> && __ranges_forward_range<X>
  constexpr auto begin() const { return __ftl_lsp_outer<V, P, true>(*this, std::begin(__b)); }
  constexpr auto end() requires __ranges_forward_range<V> && __ranges_common_range<V> {
    return __ftl_lsp_outer<V, P, __simple>(*this, std::end(__b));
  }
  constexpr auto end() const {
    if constexpr (__ranges_forward_range<V> && __ranges_forward_range<const V> && __ranges_common_range<const V>)
      return __ftl_lsp_outer<V, P, true>(*this, std::end(__b));
    else return default_sentinel;
  }
};
template <class R, class P> __ranges_lazy_split_view(R&&, P&&) -> __ranges_lazy_split_view<__ftl_all_t<R>, __ftl_all_t<P>>;
template <class R> requires __ranges_input_range<R>
__ranges_lazy_split_view(R&&, typename __ftl_rvt<R>::type) -> __ranges_lazy_split_view<__ftl_all_t<R>, __ranges_single_view<__ranges_range_value_t<R>>>;
//@section ranges algorithm numeric functional ?ranges ?views
struct __ranges_dangling {
  constexpr __ranges_dangling() noexcept = default;
  template <class... A> constexpr __ranges_dangling(A&&...) noexcept {}
};
template <class R, class T = remove_cvref_t<R>> concept __ftl_borrowed = is_lvalue_reference_v<R> || requires { typename T::__ftl_borrows; }
    || requires { requires __ranges_enable_borrowed_range<T>; }
    || requires { requires __ftl_is_view<T>::value && !__ftl_vbase_v<T> && is_trivially_copy_constructible_v<T>
                           && is_trivially_destructible_v<T>; };
template <class R> using __ranges_borrowed_iterator_t = conditional_t<__ftl_borrowed<R>, decltype(begin(declval<R&>())), __ranges_dangling>;
template <class R> using __ranges_borrowed_subrange_t = conditional_t<__ftl_borrowed<R>, __ranges_subrange<decltype(begin(declval<R&>())), decltype(begin(declval<R&>()))>, __ranges_dangling>;
template <class R, class A> constexpr bool __ftl_dngp() {
  if constexpr (is_void_v<R> || __ftl_borrowed<R>) return false;
  else if constexpr (is_same_v<A, decltype(begin(declval<R&>()))>) return true;
  else if constexpr (!copyable<decltype(begin(declval<R&>()))>) return false;
  else return is_same_v<A, __ranges_borrowed_subrange_t<R&>>;
}
template <class R, class A> using __ftl_dng1 = conditional_t<__ftl_dngp<R, A>(), __ranges_dangling, A>;
template <class X, class R1, class R2> struct __ftl_dngt { using type = X; };
template <template <class...> class T, class A, class R1, class R2> struct __ftl_dngt<T<A>, R1, R2> { using type = T<__ftl_dng1<R1, A>>; };
template <template <class...> class T, class A, class B, class... C, class R1, class R2>
struct __ftl_dngt<T<A, B, C...>, R1, R2> { using type = T<__ftl_dng1<R1, A>, __ftl_dng1<R2, B>, C...>; };
template <class R1, class R2 = void, class F> constexpr auto __ftl_dng(F f) {
  using X = decltype(f());
  if constexpr ((is_void_v<R1> || __ftl_borrowed<R1>) && (is_void_v<R2> || __ftl_borrowed<R2>)) return f();
  else if constexpr (__ftl_dngp<R1, X>()) return (void)f(), __ranges_dangling{};
  else return static_cast<typename __ftl_dngt<X, R1, R2>::type>(f());
}
template <class A, class B> concept __ftl_eq_with = equality_comparable_with<A, B>;
template <class A, class B> concept __ftl_ord_with = totally_ordered_with<A, B>;
//@expand
#define __FTL_RCMP(N, C, E)                                                                                           \
struct __ranges_##N {                                                                                                \
  using is_transparent = void;                                                                                       \
  template <class A, class B> requires C<A, B>                                                                       \
  constexpr bool operator()(A&& a, B&& b) const { return E; }                                                        \
};
__FTL_RCMP(less, __ftl_ord_with, static_cast<A&&>(a) < static_cast<B&&>(b))
template <class I, class R = __ranges_less, class P = identity> concept sortable =
    permutable<I> && indirect_strict_weak_order<R, projected<I, P>>;
__FTL_RCMP(greater, __ftl_ord_with, static_cast<B&&>(b) < static_cast<A&&>(a))
__FTL_RCMP(less_equal, __ftl_ord_with, !(static_cast<B&&>(b) < static_cast<A&&>(a)))
__FTL_RCMP(greater_equal, __ftl_ord_with, !(static_cast<A&&>(a) < static_cast<B&&>(b)))
__FTL_RCMP(equal_to, __ftl_eq_with, static_cast<A&&>(a) == static_cast<B&&>(b))
__FTL_RCMP(not_equal_to, __ftl_eq_with, !(static_cast<A&&>(a) == static_cast<B&&>(b)))
using __ranges_identity = identity;
template <class R> using __ftl_it_t = decltype(begin(declval<R&>()));
template <class R> concept __ftl_rng = !is_pointer_v<R> && requires { typename __ftl_it_t<R>; };
template <class S, class I> concept __ftl_sent = requires(const I& i, const S& s) { i == s; };
template <class I, class S> concept __ftl_in_it = (!__ftl_rng<I> || same_as<I, S>) && input_iterator<I> && sentinel_for<S, I>;
template <class R> using __ftl_se_t = decltype(end(declval<R&>()));
template <class R> concept __ftl_in_rng = __ftl_rng<R> && __ftl_in_it<__ftl_it_t<R>, __ftl_se_t<R>>;
template <class F, class I, class P> concept __ftl_ipred = indirect_unary_predicate<F, __ftl_pj<I, P>>;
template <class I, class S> concept __ftl_fw_it = !__ftl_rng<I> && forward_iterator<I> && sentinel_for<S, I>;
template <class R> concept __ftl_fw_rng = __ftl_rng<R> && __ftl_fw_it<__ftl_it_t<R>, __ftl_se_t<R>>;
template <class F, class I1, class P1, class I2, class P2> concept __ftl_ibpred = copy_constructible<F>
    && requires(F& f, P1& p1, P2& p2, I1 i, I2 j) { { invoke(f, invoke(p1, *i), invoke(p2, *j)) } -> __ftl_boolean_testable; };
template <class I, class P> using __ftl_proj_t = remove_reference_t<decltype(invoke(declval<P&>(), *declval<I&>()))>;
template <class I, class O> concept __ftl_icopy = indirectly_readable<I> && indirectly_writable<O, iter_reference_t<I>>;
template <class I, class O> concept __ftl_imove = indirectly_readable<I> && indirectly_writable<O, iter_rvalue_reference_t<I>>;
template <class I, class S, class O> concept __ftl_copy_it = __ftl_in_it<I, S> && weakly_incrementable<O> && __ftl_icopy<I, O>;
template <class R, class O> concept __ftl_copy_rng = __ftl_in_rng<R> && weakly_incrementable<O> && __ftl_icopy<__ftl_it_t<R>, O>;
template <class C, class I, class P, class T> concept __ftl_vcmp = indirect_strict_weak_order<C, const T*, __ftl_pj<I, P>>;
template <class I, class P, class T> concept __ftl_ieq =
    __ftl_eq_with<__ftl_proj_t<I, P>, const T&>;
template <class C, class P> struct __ftl_pcmp {
  C c;
  P p;
  template <class A, class B> bool operator()(A&& a, B&& b) const { return invoke(c, invoke(p, a), invoke(p, b)); }
};
template <class F, class P> struct __ftl_ppred {
  F f;
  P p;
  template <class A> bool operator()(A&& a) const { return invoke(f, invoke(p, a)); }
};
template <class C, class P> __ftl_pcmp<C, P> __ftl_mk_pcmp(C c, P p) { return __ftl_pcmp<C, P>{c, p}; }
template <class F, class P> __ftl_ppred<F, P> __ftl_mk_ppred(F f, P p) { return __ftl_ppred<F, P>{f, p}; }
template <class F, class T> concept __ftl_noslice = convertible_to<F, T>
    && !(is_pointer_v<decay_t<F>> && is_pointer_v<T> && !convertible_to<remove_pointer_t<decay_t<F>> (*)[], remove_pointer_t<T> (*)[]>);
template <class I, class S = I, __ranges_subrange_kind K = __ftl_sub_k<I, S>()>
  requires sentinel_for<S, I> && (K == __ranges_subrange_kind::sized || __ftl_sub_k<I, S>() == __ranges_subrange_kind::unsized)
struct __ranges_subrange
    : __ftl_sub_sz<K == __ranges_subrange_kind::sized && __ftl_sub_k<I, S>() == __ranges_subrange_kind::unsized> {
  static constexpr bool __st = K == __ranges_subrange_kind::sized && __ftl_sub_k<I, S>() == __ranges_subrange_kind::unsized;
  using __ftl_subrange = void;
  using __ftl_borrows = void;
  I __b;
  S __e;
  constexpr __ranges_subrange() requires default_initializable<I> : __b(), __e() {}
  template <__ftl_noslice<I> I2> constexpr __ranges_subrange(I2 b, S e) requires(!__st) : __b(static_cast<I2&&>(b)), __e(static_cast<S&&>(e)) {}
  template <__ftl_noslice<I> I2> constexpr __ranges_subrange(I2 b, S e, make_unsigned_t<iter_difference_t<I>> n) requires(K == __ranges_subrange_kind::sized)
      : __b(static_cast<I2&&>(b)), __e(static_cast<S&&>(e)) {
    if constexpr (__st) this->__sz = (long)n;
  }
  template <class R> requires __ftl_rng<R> && __ranges_borrowed_range<R> && __ftl_noslice<__ranges_iterator_t<R>, I>
    && convertible_to<__ranges_sentinel_t<R>, S> && (!__st || __ranges_sized_range<R>)
  constexpr __ranges_subrange(R&& r) : __b(__ranges_begin(r)), __e(__ranges_end(r)) {
    if constexpr (__st) this->__sz = (long)__ranges_size(r);
  }
  template <class R> requires __ftl_rng<R> && __ranges_borrowed_range<R>
  constexpr __ranges_subrange(R&& r, make_unsigned_t<iter_difference_t<I>> n) requires(K == __ranges_subrange_kind::sized)
      : __ranges_subrange(__ranges_begin(r), __ranges_end(r), n) {}
  I begin() const requires copyable<I> { return __b; }
  I begin() requires (!copyable<I>) { return static_cast<I&&>(__b); }
  S end() const { return __e; }
  constexpr auto cbegin() const requires copyable<I> { return __ranges_cbegin(*this); }
  constexpr auto cend() const requires copyable<I> { return __ranges_cend(*this); }
  bool empty() const { return __b == __e; }
  explicit operator bool() const { return __b != __e; }
  constexpr make_unsigned_t<iter_difference_t<I>> size() const requires(K == __ranges_subrange_kind::sized) {
    if constexpr (__st) return this->__sz;
    else return __e - __b;
  }
  __ftl_iref<I> front() const { return *__b; }
  __ftl_iref<I> back() const requires(bidirectional_iterator<I> && same_as<I, S>) { I t = __e; --t; return *t; }
  __ftl_iref<I> operator[](long k) const requires random_access_iterator<I> { return *__ftl_adv(__b, k); }
  __ranges_subrange& advance(long n) {
    if (n < 0) {
      __ranges_advance(__b, n);
      if constexpr (__st) this->__sz -= n;
    } else if constexpr (is_same_v<I, S> && __ftl_ra<I>) __b += n < (long)(__e - __b) ? n : (long)(__e - __b);
    else if constexpr (__st) this->__sz -= n - __ranges_advance(__b, n, __e);
    else __ranges_advance(__b, n, __e);
    return *this;
  }
  __ranges_subrange next(long n = 1) const& requires forward_iterator<I> { __ranges_subrange t = *this; t.advance(n); return t; }
  __ranges_subrange next(long n = 1) && { advance(n); return static_cast<__ranges_subrange&&>(*this); }
  __ranges_subrange prev(long n = 1) const requires bidirectional_iterator<I> { __ranges_subrange t = *this; t.advance(-n); return t; }
  auto data() const requires contiguous_iterator<I> { return std::to_address(__b); }
  explicit operator string_view() const requires is_convertible_v<I, const char*> { return string_view(__b, __e); }
  template <class P> requires(__ftl_tup2<P> || requires { requires is_same_v<P, pair<typename P::first_type, typename P::second_type>>; })
    && constructible_from<P, const I&, const S&>
    && __ftl_noslice<const I&, tuple_element_t<0, P>> && convertible_to<const S&, tuple_element_t<1, P>>
  constexpr operator P() const { return P(__b, __e); }
};
template <unsigned long N, class I, class S, __ranges_subrange_kind K> requires((N == 0 && copyable<I>) || N == 1)
constexpr conditional_t<N == 0, I, S> get(const __ranges_subrange<I, S, K>& r) {
  if constexpr (N == 0) return r.__b;
  else return r.__e;
}
template <unsigned long N, class I, class S, __ranges_subrange_kind K> requires(N < 2) constexpr conditional_t<N == 0, I, S> get(__ranges_subrange<I, S, K>&& r) {
  if constexpr (N == 0) return static_cast<I&&>(r.__b);
  else return r.__e;
}
//@cuda
template <class T> struct __ftl_tc_el;
//@end-cuda
template <class I, class S, __ranges_subrange_kind K> struct __ftl_tc_el<__ranges_subrange<I, S, K>> { using type = __ftl_tc_list<I, S>; };
template <input_or_output_iterator I, sentinel_for<I> S> __ranges_subrange(I, S) -> __ranges_subrange<I, S>;
template <input_or_output_iterator I, sentinel_for<I> S> __ranges_subrange(I, S, make_unsigned_t<iter_difference_t<I>>) -> __ranges_subrange<I, S, __ranges_subrange_kind::sized>;
template <class E, class F, class T = decay_t<E>> requires input_or_output_iterator<T> && convertible_to<F, iter_difference_t<T>>
constexpr auto __views_counted(E&& e, F&& f) {
  iter_difference_t<T> n = static_cast<iter_difference_t<T>>(static_cast<F&&>(f));
  if constexpr (contiguous_iterator<T>) return span(std::to_address(e), static_cast<size_t>(n));
  else if constexpr (random_access_iterator<T>) return __ranges_subrange(e, e + n);
  else return __ranges_subrange(counted_iterator(static_cast<E&&>(e), n), default_sentinel);
}
template <class R, bool = __ftl_rng<R>> struct __ftl_sub_of { using type = void; };
template <class R> struct __ftl_sub_of<R, true> {
  using type = __ranges_subrange<__ranges_iterator_t<R>, __ranges_sentinel_t<R>,
                                 __ranges_sized_range<R> ? __ranges_subrange_kind::sized
                                                         : __ftl_sub_k<__ranges_iterator_t<R>, __ranges_sentinel_t<R>>()>;
  using sized = __ranges_subrange<__ranges_iterator_t<R>, __ranges_sentinel_t<R>, __ranges_subrange_kind::sized>;
  using n = make_unsigned_t<__ranges_range_difference_t<R>>;
};
template <class R> requires __ftl_rng<R> __ranges_subrange(R&&) -> typename __ftl_sub_of<R>::type;
template <class R> requires __ftl_rng<R> __ranges_subrange(R&&, typename __ftl_sub_of<R>::n) -> typename __ftl_sub_of<R>::sized;
template <class I> __ranges_subrange<I> __ftl_mk_sub(I b, I e) { return __ranges_subrange<I>{b, e}; }
//@section ranges ?ranges ?views
template <class V, class P> requires __ranges_forward_range<V> && __ranges_forward_range<P> && __ranges_view<V> && __ranges_view<P>
    && indirectly_comparable<__ranges_iterator_t<V>, __ranges_iterator_t<P>, __ranges_equal_to>
struct __ranges_split_view;
template <class V, class P> struct __ftl_spl_it { using __ftl_unsz_it = void;
  using I = __ranges_iterator_t<V>;
  __ranges_split_view<V, P>* __p = nullptr;
  I __c = I();
  __ranges_subrange<I, I> __n = __ranges_subrange<I, I>();
  bool __te = false;
  using iterator_concept = forward_iterator_tag;
  using iterator_category = input_iterator_tag;
  using value_type = __ranges_subrange<I, I>;
  using difference_type = iter_difference_t<I>;
  __ftl_spl_it() = default;
  constexpr __ftl_spl_it(__ranges_split_view<V, P>& p, I c, __ranges_subrange<I, I> n) : __p(&p), __c(static_cast<I&&>(c)), __n(n) {}
  constexpr I base() const { return __c; }
  constexpr value_type operator*() const { return value_type(__c, __n.begin()); }
  constexpr __ftl_spl_it& operator++() {
    __c = __n.begin();
    if (!(__c == std::end(__p->__b))) {
      __c = __n.end();
      if (__c == std::end(__p->__b)) { __te = true; __n = value_type(__c, __c); }
      else __n = __p->__next(__c);
    } else __te = false;
    return *this;
  }
  constexpr __ftl_spl_it operator++(int) { auto t = *this; ++*this; return t; }
  friend constexpr bool operator==(const __ftl_spl_it& x, const __ftl_spl_it& y) { return x.__c == y.__c && x.__te == y.__te; }
};
template <class V, class P> struct __ftl_spl_sent {
  using S = __ranges_sentinel_t<V>;
  S __e = S();
  __ftl_spl_sent() = default;
  constexpr explicit __ftl_spl_sent(__ranges_split_view<V, P>& p) : __e(std::end(p.__b)) {}
  friend constexpr bool operator==(const __ftl_spl_it<V, P>& x, const __ftl_spl_sent& y) { return x.__c == y.__e && !x.__te; }
};
template <class V, class P> requires __ranges_forward_range<V> && __ranges_forward_range<P> && __ranges_view<V> && __ranges_view<P>
    && indirectly_comparable<__ranges_iterator_t<V>, __ranges_iterator_t<P>, __ranges_equal_to>
struct __ranges_split_view : __ranges_view_interface<__ranges_split_view<V, P>> {
  using I = __ranges_iterator_t<V>;
  V __b = V();
  P __pat = P();
  __ftl_np_cache<__ranges_subrange<I, I>> __first;
  __ranges_split_view() requires default_initializable<V> && default_initializable<P> = default;
  constexpr explicit __ranges_split_view(V b, P p) : __b(static_cast<V&&>(b)), __pat(static_cast<P&&>(p)) {}
  template <class R> requires __ranges_forward_range<R> && constructible_from<__ftl_all_t<R>, R> && constructible_from<V, __ftl_all_t<R>>
      && constructible_from<P, __ranges_single_view<__ranges_range_value_t<R>>>
  constexpr explicit __ranges_split_view(R&& r, typename __ftl_rvt<R>::type e)
      : __b(__ftl_all_t<R>(static_cast<R&&>(r))), __pat(__ranges_single_view<__ranges_range_value_t<R>>(static_cast<__ranges_range_value_t<R>&&>(e))) {}
  __FTL_VIEW_BASE(__b)
  constexpr __ranges_subrange<I, I> __next(I it) {
    auto e = std::end(__b);
    auto pb = std::begin(__pat);
    auto pe = std::end(__pat);
    for (;; ++it) {
      I i = it;
      auto p = pb;
      while (true) {
        if (p == pe) {
          if (pb == pe && !(it == e)) { ++it; i = it; }
          return __ranges_subrange<I, I>(it, i);
        }
        if (i == e) return __ranges_subrange<I, I>(i, i);
        if (!(*i == *p)) break;
        ++i, ++p;
      }
    }
  }
  constexpr __ftl_spl_it<V, P> begin() {
    if (!__first.has) __first.set(__next(std::begin(__b)));
    return __ftl_spl_it<V, P>(*this, std::begin(__b), __first.it);
  }
  constexpr auto end() {
    if constexpr (__ranges_common_range<V>) return __ftl_spl_it<V, P>(*this, std::end(__b), __ranges_subrange<I, I>());
    else return __ftl_spl_sent<V, P>(*this);
  }
};
template <class R, class P> __ranges_split_view(R&&, P&&) -> __ranges_split_view<__ftl_all_t<R>, __ftl_all_t<P>>;
template <class R> requires __ranges_forward_range<R>
__ranges_split_view(R&&, typename __ftl_rvt<R>::type) -> __ranges_split_view<__ftl_all_t<R>, __ranges_single_view<__ranges_range_value_t<R>>>;
template <class V, class F> requires __ranges_forward_range<V> && indirect_binary_predicate<const F, __ranges_iterator_t<V>, __ranges_iterator_t<V>>
    && __ranges_view<V> && is_object_v<F>
struct __ranges_chunk_by_view;
template <class V, class F> struct __ftl_cby_it { using __ftl_unsz_it = void;
  using I = __ranges_iterator_t<V>;
  __ranges_chunk_by_view<V, F>* __p = nullptr;
  I __c = I(), __n = I();
  using value_type = __ranges_subrange<I, I>;
  using difference_type = iter_difference_t<I>;
  using iterator_category = input_iterator_tag;
  using iterator_concept = conditional_t<__ranges_bidirectional_range<V>, bidirectional_iterator_tag, forward_iterator_tag>;
  __ftl_cby_it() = default;
  constexpr __ftl_cby_it(__ranges_chunk_by_view<V, F>& p, I c, I n) : __p(&p), __c(static_cast<I&&>(c)), __n(static_cast<I&&>(n)) {}
  constexpr value_type operator*() const { return value_type(__c, __n); }
  constexpr __ftl_cby_it& operator++() { __c = __n; __n = __p->__next(__c); return *this; }
  constexpr __ftl_cby_it operator++(int) { auto t = *this; ++*this; return t; }
  constexpr __ftl_cby_it& operator--() requires __ranges_bidirectional_range<V> { __n = __c; __c = __p->__prev(__n); return *this; }
  constexpr __ftl_cby_it operator--(int) requires __ranges_bidirectional_range<V> { auto t = *this; --*this; return t; }
  friend constexpr bool operator==(const __ftl_cby_it& x, const __ftl_cby_it& y) { return x.__c == y.__c; }
  friend constexpr bool operator==(const __ftl_cby_it& x, default_sentinel_t) { return x.__c == x.__n; }
};
template <class V, class F> requires __ranges_forward_range<V> && indirect_binary_predicate<const F, __ranges_iterator_t<V>, __ranges_iterator_t<V>>
    && __ranges_view<V> && is_object_v<F>
struct __ranges_chunk_by_view : __ranges_view_interface<__ranges_chunk_by_view<V, F>> {
  using I = __ranges_iterator_t<V>;
  V __b = V();
  __ftl_mbox<F> __f = F();
  __ftl_np_cache<I> __first;
  __ranges_chunk_by_view() requires default_initializable<V> && default_initializable<F> = default;
  constexpr explicit __ranges_chunk_by_view(V b, F f) : __b(static_cast<V&&>(b)), __f(static_cast<F&&>(f)) {}
  __FTL_VIEW_BASE(__b)
  constexpr const F& pred() const { return __f; }
  constexpr I __next(I i) {
    auto e = std::end(__b);
    if (i == e) return i;
    I j = __ranges_next(i);
    for (; !(j == e); i = j, ++j)
      if (!static_cast<F&>(__f)(*i, *j)) return j;
    return j;
  }
  constexpr I __prev(I i) requires __ranges_bidirectional_range<V> {
    auto b = std::begin(__b);
    I j = i;
    --j;
    while (!(j == b)) {
      I k = j;
      --k;
      if (!static_cast<F&>(__f)(*k, *j)) return j;
      j = k;
    }
    return b;
  }
  constexpr __ftl_cby_it<V, F> begin() {
    if (auto b = std::begin(__b); !__first.hit(b)) __first.set(__next(b), b);
    return __ftl_cby_it<V, F>(*this, std::begin(__b), __first.it);
  }
  constexpr auto end() {
    if constexpr (__ranges_common_range<V>) return __ftl_cby_it<V, F>(*this, std::end(__b), std::end(__b));
    else return default_sentinel;
  }
};
template <class R, class F> __ranges_chunk_by_view(R&&, F) -> __ranges_chunk_by_view<__ftl_all_t<R>, F>;
template <class R, class P> auto __ftl_cb_named(R& r, P p) { return __ranges_chunk_by_view<__ftl_all_t<R&>, P>(r, static_cast<P&&>(p)); }
template <class... V> concept __ftl_zip_common = (sizeof...(V) == 1 && (__ranges_common_range<V> && ...))
    || (!(__ranges_bidirectional_range<V> && ...) && (__ranges_common_range<V> && ...))
    || ((__ranges_random_access_range<V> && ...) && (__ranges_sized_range<V> && ...));
template <class F, class T, unsigned long... K> constexpr auto __ftl_ttf(F&& f, T& t, index_sequence<K...>) {
  return tuple<decltype(f(std::get<K>(t)))...>(f(std::get<K>(t))...);
}
template <class F, class T, unsigned long... K> constexpr void __ftl_tfe(F&& f, T& t, index_sequence<K...>) { ((void)f(std::get<K>(t)), ...); }
template <bool C, class... V> struct __ftl_zip_cat {};
template <bool C, class... V> requires(__ranges_forward_range<__ftl_maybe_const<C, V>> && ...)
struct __ftl_zip_cat<C, V...> { using iterator_category = input_iterator_tag; };
template <bool C, class... V> struct __ftl_zip_it : __ftl_zip_cat<C, V...> {
  using T = tuple<__ranges_iterator_t<__ftl_maybe_const<C, V>>...>;
  using Seq = make_index_sequence<sizeof...(V)>;
  static constexpr bool ra = (__ranges_random_access_range<__ftl_maybe_const<C, V>> && ...);
  static constexpr bool __ftl_lazy_v = (__ftl_lazy_end<__ranges_iterator_t<__ftl_maybe_const<C, V>>> || ...);
  static constexpr bool bidi = (__ranges_bidirectional_range<__ftl_maybe_const<C, V>> && ...);
  static constexpr bool fwd = (__ranges_forward_range<__ftl_maybe_const<C, V>> && ...);
  T __c;
  using iterator_concept = conditional_t<ra, random_access_iterator_tag,
      conditional_t<bidi, bidirectional_iterator_tag, conditional_t<fwd, forward_iterator_tag, input_iterator_tag>>>;
  using value_type = tuple<__ranges_range_value_t<__ftl_maybe_const<C, V>>...>;
  using __ftl_zt_cat = common_type_t<typename iterator_traits<__ranges_iterator_t<__ftl_maybe_const<C, V>>>::iterator_category...>;
  using difference_type = common_type_t<iter_difference_t<__ranges_iterator_t<__ftl_maybe_const<C, V>>>...>;
  __ftl_zip_it() requires(default_initializable<__ranges_iterator_t<__ftl_maybe_const<C, V>>> && ...) = default;
  constexpr explicit __ftl_zip_it(T c) : __c(static_cast<T&&>(c)) {}
  template <bool C2> requires(C && !C2 && (convertible_to<__ranges_iterator_t<V>, __ranges_iterator_t<const V>> && ...))
  constexpr __ftl_zip_it(__ftl_zip_it<C2, V...> i) : __c(static_cast<typename __ftl_zip_it<C2, V...>::T&&>(i.__c)) {}
  template <unsigned long... K> constexpr auto __deref(index_sequence<K...>) const {
    return tuple<iter_reference_t<tuple_element_t<K, T>>...>(*std::get<K>(__c)...);
  }
  constexpr auto operator*() const { return __deref(Seq{}); }
  constexpr __ftl_zip_it& operator++() { __ftl_tfe([](auto& i) { ++i; }, __c, Seq{}); return *this; }
  constexpr auto operator++(int) {
    if constexpr (fwd) { auto t = *this; ++*this; return t; }
    else ++*this;
  }
  constexpr __ftl_zip_it& operator--() requires bidi { __ftl_tfe([](auto& i) { --i; }, __c, Seq{}); return *this; }
  constexpr __ftl_zip_it operator--(int) requires bidi { auto t = *this; --*this; return t; }
  constexpr __ftl_zip_it& operator+=(difference_type n) requires ra {
    __ftl_tfe([&](auto& i) { i += iter_difference_t<remove_cvref_t<decltype(i)>>(n); }, __c, Seq{});
    return *this;
  }
  constexpr __ftl_zip_it& operator-=(difference_type n) requires ra {
    __ftl_tfe([&](auto& i) { i -= iter_difference_t<remove_cvref_t<decltype(i)>>(n); }, __c, Seq{});
    return *this;
  }
  constexpr auto operator[](difference_type n) const requires ra { return (*this + n).__deref(Seq{}); }
  template <unsigned long... K> constexpr bool __any_eq(const T& o, index_sequence<K...>) const {
    return ((std::get<K>(__c) == std::get<K>(o)) || ...);
  }
  friend constexpr bool operator==(const __ftl_zip_it& x, const __ftl_zip_it& y)
    requires(equality_comparable<__ranges_iterator_t<__ftl_maybe_const<C, V>>> && ...) {
    if constexpr (sizeof...(V) == 0) return true;
    else if constexpr (bidi) return bool(std::get<0>(x.__c) == std::get<0>(y.__c));
    else return x.__any_eq(y.__c, Seq{});
  }
  friend constexpr bool operator<(const __ftl_zip_it& x, const __ftl_zip_it& y) requires ra { return x.__c < y.__c; }
  friend constexpr bool operator>(const __ftl_zip_it& x, const __ftl_zip_it& y) requires ra { return y.__c < x.__c; }
  friend constexpr bool operator<=(const __ftl_zip_it& x, const __ftl_zip_it& y) requires ra { return !(y.__c < x.__c); }
  friend constexpr bool operator>=(const __ftl_zip_it& x, const __ftl_zip_it& y) requires ra { return !(x.__c < y.__c); }
  friend constexpr __ftl_zip_it operator+(__ftl_zip_it x, difference_type n) requires ra { x += n; return x; }
  friend constexpr __ftl_zip_it operator+(difference_type n, __ftl_zip_it x) requires ra { x += n; return x; }
  friend constexpr __ftl_zip_it operator-(__ftl_zip_it x, difference_type n) requires ra { x -= n; return x; }
  template <class O, unsigned long... K> constexpr difference_type __min_dist(const O& o, index_sequence<K...>) const {
    difference_type d[] = {difference_type(std::get<K>(__c) - std::get<K>(o))...};
    difference_type m = d[0];
    for (difference_type x : d)
      if ((x < 0 ? -x : x) < (m < 0 ? -m : m)) m = x;
    return m;
  }
  friend constexpr difference_type operator-(const __ftl_zip_it& x, const __ftl_zip_it& y)
    requires(sized_sentinel_for<__ranges_iterator_t<__ftl_maybe_const<C, V>>, __ranges_iterator_t<__ftl_maybe_const<C, V>>> && ...) {
    return x.__min_dist(y.__c, Seq{});
  }
  template <unsigned long... K> constexpr auto __move(index_sequence<K...>) const {
    return tuple<iter_rvalue_reference_t<tuple_element_t<K, T>>...>(__ftl_imove(std::get<K>(__c))...);
  }
  friend constexpr auto iter_move(const __ftl_zip_it& i) { return i.__move(Seq{}); }
  template <unsigned long... K> static constexpr void __swap(const T& a, const T& b, index_sequence<K...>) {
    ((void)__ftl_iswap(std::get<K>(a), std::get<K>(b)), ...);
  }
  friend constexpr void iter_swap(const __ftl_zip_it& x, const __ftl_zip_it& y)
    requires(indirectly_swappable<__ranges_iterator_t<__ftl_maybe_const<C, V>>> && ...) {
    __ftl_zip_it::__swap(x.__c, y.__c, Seq{});
  }
};
template <bool C, class... V> struct __ftl_zip_sent {
  using T = tuple<__ranges_sentinel_t<__ftl_maybe_const<C, V>>...>;
  using Seq = make_index_sequence<sizeof...(V)>;
  static constexpr bool __unb = (__ftl_unsized_t<V>::value || ...);
  T __e;
  __ftl_zip_sent() = default;
  constexpr explicit __ftl_zip_sent(T e) : __e(static_cast<T&&>(e)) {}
  template <bool C2> requires(C && !C2 && (convertible_to<__ranges_sentinel_t<V>, __ranges_sentinel_t<const V>> && ...))
  constexpr __ftl_zip_sent(__ftl_zip_sent<C2, V...> s) : __e(static_cast<typename __ftl_zip_sent<C2, V...>::T&&>(s.__e)) {}
  template <bool OC, unsigned long... K> constexpr bool __hit(const __ftl_zip_it<OC, V...>& x, index_sequence<K...>) const {
    return ((std::get<K>(x.__c) == std::get<K>(__e)) || ...);
  }
  template <bool OC> requires(sentinel_for<__ranges_sentinel_t<__ftl_maybe_const<C, V>>, __ranges_iterator_t<__ftl_maybe_const<OC, V>>> && ...)
  friend constexpr bool operator==(const __ftl_zip_it<OC, V...>& x, const __ftl_zip_sent& y) { return y.__hit(x, Seq{}); }
  template <bool OC> requires(!__unb) && (sized_sentinel_for<__ranges_sentinel_t<__ftl_maybe_const<C, V>>, __ranges_iterator_t<__ftl_maybe_const<OC, V>>> && ...)
  friend constexpr auto operator-(const __ftl_zip_it<OC, V...>& x, const __ftl_zip_sent& y) { return x.__min_dist(y.__e, Seq{}); }
  template <bool OC> requires(!__unb) && (sized_sentinel_for<__ranges_sentinel_t<__ftl_maybe_const<C, V>>, __ranges_iterator_t<__ftl_maybe_const<OC, V>>> && ...)
  friend constexpr auto operator-(const __ftl_zip_sent& y, const __ftl_zip_it<OC, V...>& x) { return -x.__min_dist(y.__e, Seq{}); }
};
template <class... V> requires(sizeof...(V) > 0) && (__ranges_input_range<V> && ...) && (__ranges_view<V> && ...)
struct __ranges_zip_view : __ranges_view_interface<__ranges_zip_view<V...>> {
  using Seq = make_index_sequence<sizeof...(V)>;
  tuple<V...> __v;
  static constexpr bool __simple = (__ftl_simple_view<V> && ...);
  __ranges_zip_view() requires(default_initializable<V> && ...) = default;
  constexpr explicit __ranges_zip_view(V... v) : __v(static_cast<V&&>(v)...) {}
  template <bool C, class Tup> static constexpr auto __b(Tup& t) {
    return __ftl_zip_it<C, V...>(__ftl_ttf([](auto& r) { return std::begin(r); }, t, Seq{}));
  }
  template <bool C, class Tup> static constexpr auto __e(Tup& t) {
    using It = __ftl_zip_it<C, V...>;
    if constexpr (!__ftl_zip_common<__ftl_maybe_const<C, V>...>)
      return __ftl_zip_sent<C, V...>(__ftl_ttf([](auto& r) { return std::end(r); }, t, Seq{}));
    else if constexpr ((__ranges_random_access_range<__ftl_maybe_const<C, V>> && ...))
      return __b<C>(t) + typename It::difference_type(__sz(t, Seq{}));
    else return It(__ftl_ttf([](auto& r) { return std::end(r); }, t, Seq{}));
  }
  template <class Tup, unsigned long... K> static constexpr auto __sz(Tup& t, index_sequence<K...>) {
    using U = make_unsigned_t<common_type_t<decltype(__ftl_vsize(std::get<K>(t)))...>>;
    U s[] = {U(__ftl_vsize(std::get<K>(t)))...};
    U m = s[0];
    for (U x : s) m = x < m ? x : m;
    return m;
  }
  constexpr auto begin() requires(!__simple) { return __b<false>(__v); }
  template <class X = void> requires(__ranges_range<const V> && ...)
  constexpr auto begin() const { return __b<true>(__v); }
  constexpr auto end() requires(!__simple) { return __e<false>(__v); }
  template <class X = void> requires(__ranges_range<const V> && ...)
  constexpr auto end() const { return __e<true>(__v); }
  constexpr auto size() requires(__ftl_csized<V> && ...) { return __sz(__v, Seq{}); }
  template <class X = void> requires(__ftl_csized<const V> && ...)
  constexpr auto size() const { return __sz(__v, Seq{}); }
};
template <class... R> __ranges_zip_view(R&&...) -> __ranges_zip_view<__ftl_all_t<R>...>;
template <class... V> inline constexpr bool __ranges_enable_borrowed_range<__ranges_zip_view<V...>> = (__ranges_enable_borrowed_range<V> && ...);
template <class... V> constexpr bool __ftl_named_src_v<__ranges_zip_view<V...>> = true;
struct __ftl_zip_fn {
  template <class... R> requires(__ftl_rg<R> && ...) constexpr auto operator()(R&&... r) const {
    if constexpr (sizeof...(R) == 0) return __empty_view<tuple<>>{};
    else if constexpr ((__ftl_named_ok<R> && ...) && requires { __ranges_zip_view<__ftl_all_t<R>...>(static_cast<R&&>(r)...); })
      return __ranges_zip_view<__ftl_all_t<R>...>(static_cast<R&&>(r)...);
    else return __ftl_zip_lib(r...);
  }
};
inline constexpr __ftl_zip_fn __views_zip{};
template <class F, class... R> auto __views_zip_transform(F f, R&&... r) { return __views_zip(static_cast<R&&>(r)...) | __transform_ad<__ftl_zt_fn<F>>{{static_cast<F&&>(f)}}; }
template <class... V> struct __ranges_concat_view;
template <class... R> struct __ftl_concat_bidi;
template <class R> struct __ftl_concat_bidi<R> : true_type {};
template <class R, class... S> struct __ftl_concat_bidi<R, S...>
    : bool_constant<__ranges_common_range<R> && __ftl_concat_bidi<S...>::value> {};
template <unsigned long N, unsigned long I = 0, class F> constexpr decltype(auto) __ftl_concat_at(unsigned long k, F&& f) {
  if constexpr (I + 1 < N)
    if (k != I) return __ftl_concat_at<N, I + 1>(k, f);
  return f(integral_constant<unsigned long, I>{});
}
template <bool C, class... V> struct __ftl_concat_it {
  using __P = __ftl_maybe_const<C, __ranges_concat_view<V...>>;
  static constexpr unsigned long N = sizeof...(V);
  static constexpr bool __bidi = (__ranges_bidirectional_range<__ftl_maybe_const<C, V>> && ...)
      && __ftl_concat_bidi<__ftl_maybe_const<C, V>...>::value;
  static constexpr bool __ra = __bidi && (__ranges_random_access_range<__ftl_maybe_const<C, V>> && ...)
      && (__ranges_sized_range<__ftl_maybe_const<C, V>> && ...);
  using reference = common_reference_t<__ranges_range_reference_t<__ftl_maybe_const<C, V>>...>;
  using value_type = common_type_t<__ranges_range_value_t<__ftl_maybe_const<C, V>>...>;
  using difference_type = common_type_t<__ranges_range_difference_t<__ftl_maybe_const<C, V>>...>;
  using iterator_concept = conditional_t<__ra, random_access_iterator_tag, conditional_t<__bidi, bidirectional_iterator_tag,
      conditional_t<(__ranges_forward_range<__ftl_maybe_const<C, V>> && ...), forward_iterator_tag, input_iterator_tag>>>;
  using iterator_category = conditional_t<is_reference_v<reference>, iterator_concept, input_iterator_tag>;
  __P* p = nullptr;
  unsigned long k = 0;
  tuple<__ranges_iterator_t<__ftl_maybe_const<C, V>>...> it;
  constexpr __ftl_concat_it() = default;
  constexpr __ftl_concat_it(__P* q, unsigned long n) : __ftl_concat_it(q, n, make_index_sequence<N>{}) {}
  template <unsigned long... I>
  constexpr __ftl_concat_it(__P* q, unsigned long n, index_sequence<I...>) : p(q), k(n), it(std::begin(std::get<I>(q->__v))...) {}
  template <unsigned long I> constexpr auto& __r() const { return std::get<I>(p->__v); }
  constexpr void __skip() {
    while (k + 1 < N && __ftl_concat_at<N>(k, [&](auto i) { return std::get<i>(it) == std::end(__r<i>()); })) {
      ++k;
      __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) = std::begin(__r<i>()); });
    }
  }
  constexpr reference operator*() const {
    return __ftl_concat_at<N>(k, [&](auto i) -> reference { return *std::get<i>(it); });
  }
  constexpr __ftl_concat_it& operator++() {
    __ftl_concat_at<N>(k, [&](auto i) { ++std::get<i>(it); });
    __skip();
    return *this;
  }
  constexpr __ftl_concat_it operator++(int) {
    __ftl_concat_it t = *this;
    ++*this;
    return t;
  }
  constexpr __ftl_concat_it& operator--() requires __bidi {
    while (__ftl_concat_at<N>(k, [&](auto i) { return std::get<i>(it) == std::begin(__r<i>()); })) {
      --k;
      __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) = std::end(__r<i>()); });
    }
    __ftl_concat_at<N>(k, [&](auto i) { --std::get<i>(it); });
    return *this;
  }
  constexpr __ftl_concat_it operator--(int) requires __bidi {
    __ftl_concat_it t = *this;
    --*this;
    return t;
  }
  constexpr __ftl_concat_it& operator+=(difference_type n) requires __ra {
    while (n > 0) {
      difference_type rest = __ftl_concat_at<N>(k, [&](auto i) { return difference_type(std::end(__r<i>()) - std::get<i>(it)); });
      if (n < rest || k + 1 == N) {
        __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) += n; });
        break;
      }
      n -= rest, ++k;
      __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) = std::begin(__r<i>()); });
    }
    while (n < 0) {
      difference_type done = __ftl_concat_at<N>(k, [&](auto i) { return difference_type(std::get<i>(it) - std::begin(__r<i>())); });
      if (-n <= done || k == 0) {
        __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) += n; });
        break;
      }
      n += done, --k;
      __ftl_concat_at<N>(k, [&](auto i) { std::get<i>(it) = std::end(__r<i>()); });
    }
    __skip();
    return *this;
  }
  constexpr __ftl_concat_it& operator-=(difference_type n) requires __ra { return *this += -n; }
  constexpr __ftl_concat_it operator+(difference_type n) const requires __ra { auto t = *this; return t += n; }
  friend constexpr __ftl_concat_it operator+(difference_type n, const __ftl_concat_it& i) requires __ra { return i + n; }
  constexpr __ftl_concat_it operator-(difference_type n) const requires __ra { auto t = *this; return t += -n; }
  constexpr reference operator[](difference_type n) const requires __ra { return *(*this + n); }
  constexpr difference_type __pos() const {
    difference_type d = __ftl_concat_at<N>(k, [&](auto i) { return difference_type(std::get<i>(it) - std::begin(__r<i>())); });
    for (unsigned long j = 0; j < k; ++j) d += __ftl_concat_at<N>(j, [&](auto i) { return difference_type(__ftl_vsize(__r<i>())); });
    return d;
  }
  friend constexpr difference_type operator-(const __ftl_concat_it& a, const __ftl_concat_it& b) requires __ra { return a.__pos() - b.__pos(); }
  friend constexpr bool operator==(const __ftl_concat_it& a, const __ftl_concat_it& b) {
    return a.k == b.k && __ftl_concat_at<N>(a.k, [&](auto i) { return std::get<i>(a.it) == std::get<i>(b.it); });
  }
  friend constexpr auto operator<=>(const __ftl_concat_it& a, const __ftl_concat_it& b) requires __ra { return a.__pos() <=> b.__pos(); }
  friend constexpr bool operator==(const __ftl_concat_it& a, default_sentinel_t) {
    constexpr unsigned long L = N - 1;
    return a.k == L && std::get<L>(a.it) == std::end(std::get<L>(a.p->__v));
  }
};
template <class... V> struct __ranges_concat_view : __ranges_view_interface<__ranges_concat_view<V...>> {
  tuple<V...> __v;
  __ranges_concat_view() = default;
  constexpr explicit __ranges_concat_view(V... v) : __v(static_cast<V&&>(v)...) {}
  template <bool C> constexpr auto __b() const {
    using It = __ftl_concat_it<C, V...>;
    It i(const_cast<typename It::__P*>(this), 0);
    i.__skip();
    return i;
  }
  template <bool C> constexpr auto __e() const {
    using It = __ftl_concat_it<C, V...>;
    using L = __ftl_maybe_const<C, typename tuple_element<sizeof...(V) - 1, tuple<V...>>::type>;
    if constexpr (__ranges_common_range<L>) {
      It i(const_cast<typename It::__P*>(this), sizeof...(V) - 1);
      std::get<sizeof...(V) - 1>(i.it) = std::end(std::get<sizeof...(V) - 1>(i.p->__v));
      return i;
    } else return default_sentinel;
  }
  constexpr auto begin() { return __b<false>(); }
  template <class X = void> requires(__ranges_range<const V> && ...) constexpr auto begin() const { return __b<true>(); }
  constexpr auto end() { return __e<false>(); }
  template <class X = void> requires(__ranges_range<const V> && ...) constexpr auto end() const { return __e<true>(); }
  constexpr auto size() requires(__ftl_csized<V> && ...) {
    return apply([](auto&... r) { return (make_unsigned_t<common_type_t<decltype(__ftl_vsize(r))...>>(__ftl_vsize(r)) + ...); }, __v);
  }
  template <class X = void> requires(__ftl_csized<const V> && ...) constexpr auto size() const {
    return apply([](auto&... r) { return (make_unsigned_t<common_type_t<decltype(__ftl_vsize(r))...>>(__ftl_vsize(r)) + ...); }, __v);
  }
};
template <class... R> __ranges_concat_view(R&&...) -> __ranges_concat_view<__ftl_all_t<R>...>;
struct __ftl_concat_fn {
  template <class... R> requires(sizeof...(R) > 0 && (__ftl_rg<R> && ...)
                                 && requires { typename common_reference_t<__ranges_range_reference_t<R>...>; })
  constexpr auto operator()(R&&... r) const {
    if constexpr (sizeof...(R) == 1) return __ftl_all_t<R...>(static_cast<R&&>(r)...);
    else return __ranges_concat_view<__ftl_all_t<R>...>(static_cast<R&&>(r)...);
  }
};
inline constexpr __ftl_concat_fn __views_concat{};
template <class T> requires(is_integral_v<T> && !is_same_v<T, bool>)
constexpr auto __views_indices(T n) { return __views_iota(T(0), n); }
template <class V> requires __ranges_input_range<V> && __ranges_view<V> && __ranges_input_range<__ranges_range_reference_t<V>>
struct __ranges_join_view;
template <class B, bool = is_reference_v<__ranges_range_reference_t<B>> && __ranges_forward_range<B>
                          && __ranges_forward_range<__ranges_range_reference_t<B>>>
struct __ftl_join_cat {};
template <class B> struct __ftl_join_cat<B, true> {
  using __oc = typename iterator_traits<__ranges_iterator_t<B>>::iterator_category;
  using __ic = typename iterator_traits<__ranges_iterator_t<__ranges_range_reference_t<B>>>::iterator_category;
  using iterator_category = conditional_t<is_base_of_v<bidirectional_iterator_tag, __oc> && is_base_of_v<bidirectional_iterator_tag, __ic>
                                              && __ranges_common_range<__ranges_range_reference_t<B>>, bidirectional_iterator_tag,
                                          conditional_t<is_base_of_v<forward_iterator_tag, __oc> && is_base_of_v<forward_iterator_tag, __ic>,
                                                        forward_iterator_tag, input_iterator_tag>>;
};
template <class V, bool C> struct __ftl_join_it : __ftl_join_cat<__ftl_maybe_const<C, V>> { using __ftl_unsz_it = void;
  using Parent = __ftl_maybe_const<C, __ranges_join_view<V>>;
  using Base = __ftl_maybe_const<C, V>;
  using O = __ranges_iterator_t<Base>;
  using IR = __ranges_range_reference_t<Base>;
  using In = __ranges_iterator_t<IR>;
  static constexpr bool glv = is_reference_v<IR>;
  static constexpr bool fwd = __ranges_forward_range<Base>;
  static constexpr bool bidi = glv && __ranges_bidirectional_range<Base> && __ranges_bidirectional_range<IR> && __ranges_common_range<IR>;
  conditional_t<fwd, O, __ftl_no_pos> __o = {};
  optional<In> __i;
  Parent* __p = nullptr;
  using iterator_concept = conditional_t<bidi, bidirectional_iterator_tag,
      conditional_t<glv && fwd && __ranges_forward_range<IR>, forward_iterator_tag, input_iterator_tag>>;
  using value_type = __ranges_range_value_t<IR>;
  using difference_type = common_type_t<iter_difference_t<O>, iter_difference_t<In>>;
  constexpr O& __out() { if constexpr (fwd) return __o; else return __p->__oc.it; }
  constexpr const O& __out() const { if constexpr (fwd) return __o; else return __p->__oc.it; }
  template <class T> static constexpr T& __lv(T&& x) { return static_cast<T&>(x); }
  constexpr decltype(auto) __inner_of(const O& x) {
    if constexpr (glv) return *x;
    else { __p->__ic.set(*x); return (__p->__ic.it); }
  }
  constexpr void __satisfy() {
    for (; !(__out() == std::end(__p->__b)); ++__out()) {
      auto&& r = __inner_of(__out());
      __i = std::begin(r);
      if (!(*__i == std::end(r))) return;
    }
    if constexpr (glv) __i.reset();
  }
  __ftl_join_it() = default;
  constexpr __ftl_join_it(Parent& p, O o) requires fwd : __o(static_cast<O&&>(o)), __p(&p) { __satisfy(); }
  constexpr explicit __ftl_join_it(Parent& p) requires(!fwd) : __p(&p) { __satisfy(); }
  template <bool C2> requires(C && !C2 && convertible_to<__ranges_iterator_t<V>, O>
                              && convertible_to<__ranges_iterator_t<__ranges_range_reference_t<V>>, In>)
  constexpr __ftl_join_it(__ftl_join_it<V, C2> j) : __o(static_cast<O>(j.__o)), __p(j.__p) {
    if (j.__i) __i = static_cast<In>(*j.__i);
  }
  constexpr decltype(auto) operator*() const { return **__i; }
  constexpr In operator->() const requires(is_pointer_v<In> || requires(In& x) { x.operator->(); }) && copyable<In> { return *__i; }
  constexpr __ftl_join_it& operator++() {
    if constexpr (glv) {
      if (++*__i == std::end(__lv(*__out()))) { ++__out(); __satisfy(); }
    } else {
      if (++*__i == std::end(__p->__ic.it)) { ++__out(); __satisfy(); }
    }
    return *this;
  }
  constexpr auto operator++(int) {
    if constexpr (glv && fwd && __ranges_forward_range<IR>) { auto t = *this; ++*this; return t; }
    else ++*this;
  }
  constexpr __ftl_join_it& operator--() requires bidi {
    if (__o == std::end(__p->__b)) __i = std::end(__lv(*--__o));
    while (*__i == std::begin(__lv(*__o))) __i = std::end(__lv(*--__o));
    --*__i;
    return *this;
  }
  constexpr __ftl_join_it operator--(int) requires bidi { auto t = *this; --*this; return t; }
  friend constexpr bool operator==(const __ftl_join_it& x, const __ftl_join_it& y) requires glv && fwd && equality_comparable<In> {
    return x.__o == y.__o && x.__i == y.__i;
  }
  friend constexpr decltype(auto) iter_move(const __ftl_join_it& i) noexcept(noexcept(__ftl_imove(*i.__i))) { return __ftl_imove(*i.__i); }
  friend constexpr void iter_swap(const __ftl_join_it& x, const __ftl_join_it& y) requires indirectly_swappable<In> {
    __ftl_iswap(*x.__i, *y.__i);
  }
};
template <class V, bool C> struct __ftl_join_sent {
  using Base = __ftl_maybe_const<C, V>;
  using S = __ranges_sentinel_t<Base>;
  S __e = S();
  __ftl_join_sent() = default;
  constexpr explicit __ftl_join_sent(__ftl_maybe_const<C, __ranges_join_view<V>>& p) : __e(std::end(p.__b)) {}
  template <bool C2> requires(C && !C2 && convertible_to<__ranges_sentinel_t<V>, S>)
  constexpr __ftl_join_sent(__ftl_join_sent<V, C2> s) : __e(static_cast<S>(s.__e)) {}
  template <bool OC> requires sentinel_for<S, __ranges_iterator_t<__ftl_maybe_const<OC, V>>>
  friend constexpr bool operator==(const __ftl_join_it<V, OC>& x, const __ftl_join_sent& y) { return x.__out() == y.__e; }
};
template <class V> requires __ranges_input_range<V> && __ranges_view<V> && __ranges_input_range<__ranges_range_reference_t<V>>
struct __ranges_join_view : __ranges_view_interface<__ranges_join_view<V>> {
  using IR = __ranges_range_reference_t<V>;
  V __b = V();
  __ftl_np_cache<__ranges_iterator_t<V>> __oc;
  __ftl_np_cache<conditional_t<is_reference_v<IR>, char, remove_cv_t<IR>>> __ic;
  __ranges_join_view() requires default_initializable<V> = default;
  constexpr explicit __ranges_join_view(V b) : __b(static_cast<V&&>(b)) {}
  __FTL_VIEW_BASE(__b)
  constexpr auto begin() {
    if constexpr (__ranges_forward_range<V>) return __ftl_join_it<V, __ftl_simple_view<V> && is_reference_v<IR>>(*this, std::begin(__b));
    else { __oc.set(std::begin(__b)); return __ftl_join_it<V, false>(*this); }
  }
  template <class X = const V> requires __ranges_forward_range<X> && is_reference_v<__ranges_range_reference_t<X>>
      && __ranges_input_range<__ranges_range_reference_t<X>>
  constexpr auto begin() const { return __ftl_join_it<V, true>(*this, std::begin(__b)); }
  constexpr auto end() {
    if constexpr (__ranges_forward_range<V> && is_reference_v<IR> && __ranges_forward_range<IR> && __ranges_common_range<V> && __ranges_common_range<IR>)
      return __ftl_join_it<V, __ftl_simple_view<V>>(*this, std::end(__b));
    else return __ftl_join_sent<V, __ftl_simple_view<V>>(*this);
  }
  template <class X = const V> requires __ranges_forward_range<X> && is_reference_v<__ranges_range_reference_t<X>>
      && __ranges_input_range<__ranges_range_reference_t<X>>
  constexpr auto end() const {
    using CI = __ranges_range_reference_t<X>;
    if constexpr (__ranges_forward_range<CI> && __ranges_common_range<X> && __ranges_common_range<CI>) return __ftl_join_it<V, true>(*this, std::end(__b));
    else return __ftl_join_sent<V, true>(*this);
  }
};
template <class R> explicit __ranges_join_view(R&&) -> __ranges_join_view<__ftl_all_t<R>>;
template <class R> struct __ftl_join_named
    : bool_constant<!is_lvalue_reference_v<R> && __ftl_view_cls<R> && !__ftl_named_src<R> && is_lvalue_reference_v<__ranges_range_reference_t<R>>
                    && requires(R&& r) { __ranges_join_view<__ftl_all_t<R>>(static_cast<R&&>(r)); }> {};
//@section ranges algorithm numeric functional ?ranges ?views
//@expand
#define __FTL_RESULT2(N, X, Y, x, y)                                                                                 \
template <class X, class Y> struct N {                                                                               \
  __ftl_no_unique_address X x; __ftl_no_unique_address Y y;                                                          \
  template <class X##2, class Y##2> requires convertible_to<const X&, X##2> && convertible_to<const Y&, Y##2> constexpr operator N<X##2, Y##2>() const& { return {x, y}; } \
  template <class X##2, class Y##2> requires convertible_to<X, X##2> && convertible_to<Y, Y##2> constexpr operator N<X##2, Y##2>() && { return {static_cast<X&&>(x), static_cast<Y&&>(y)}; } \
};
__FTL_RESULT2(__ranges_in_out_result, I, O, in, out)
__FTL_RESULT2(__ranges_in_fun_result, I, F, in, fun)
template <class T> struct __ranges_min_max_result {
  __ftl_no_unique_address T min; __ftl_no_unique_address T max;
  template <class T2> requires convertible_to<const T&, T2> constexpr operator __ranges_min_max_result<T2>() const& { return {min, max}; }
  template <class T2> requires convertible_to<T, T2> constexpr operator __ranges_min_max_result<T2>() && { return {static_cast<T&&>(min), static_cast<T&&>(max)}; }
};
__FTL_RESULT2(__ranges_in_in_result, I1, I2, in1, in2)
template <class I1, class I2, class O> struct __ranges_in_in_out_result {
  __ftl_no_unique_address I1 in1; __ftl_no_unique_address I2 in2; __ftl_no_unique_address O out;
  template <class I12, class I22, class O2> requires convertible_to<const I1&, I12> && convertible_to<const I2&, I22> && convertible_to<const O&, O2> constexpr operator __ranges_in_in_out_result<I12, I22, O2>() const& { return {in1, in2, out}; }
  template <class I12, class I22, class O2> requires convertible_to<I1, I12> && convertible_to<I2, I22> && convertible_to<O, O2> constexpr operator __ranges_in_in_out_result<I12, I22, O2>() && { return {static_cast<I1&&>(in1), static_cast<I2&&>(in2), static_cast<O&&>(out)}; }
};
template <class I, class O1, class O2> struct __ranges_in_out_out_result {
  __ftl_no_unique_address I in; __ftl_no_unique_address O1 out1; __ftl_no_unique_address O2 out2;
  template <class I2, class O12, class O22> requires convertible_to<const I&, I2> && convertible_to<const O1&, O12> && convertible_to<const O2&, O22> constexpr operator __ranges_in_out_out_result<I2, O12, O22>() const& { return {in, out1, out2}; }
  template <class I2, class O12, class O22> requires convertible_to<I, I2> && convertible_to<O1, O12> && convertible_to<O2, O22> constexpr operator __ranges_in_out_out_result<I2, O12, O22>() && { return {static_cast<I&&>(in), static_cast<O1&&>(out1), static_cast<O2&&>(out2)}; }
};
__FTL_RESULT2(__ranges_in_value_result, I, T, in, value)
template <class I> struct __ranges_in_found_result {
  __ftl_no_unique_address I in; __ftl_no_unique_address bool found;
  template <class I2> requires convertible_to<const I&, I2> constexpr operator __ranges_in_found_result<I2>() const& { return {in, found}; }
  template <class I2> requires convertible_to<I, I2> constexpr operator __ranges_in_found_result<I2>() && { return {static_cast<I&&>(in), found}; }
};
__FTL_RESULT2(__ranges_out_value_result, O, T, out, value)
template <class I, class F> using __ranges_for_each_result = __ranges_in_fun_result<I, F>;
template <class I, class F> using __ranges_for_each_n_result = __ranges_in_fun_result<I, F>;
template <class I1, class I2> using __ranges_mismatch_result = __ranges_in_in_result<I1, I2>;
template <class I1, class I2> using __ranges_swap_ranges_result = __ranges_in_in_result<I1, I2>;
template <class I, class O> using __ranges_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_copy_n_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_copy_if_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_copy_backward_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_move_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_move_backward_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_unary_transform_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_replace_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_replace_copy_if_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_remove_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_remove_copy_if_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_unique_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_reverse_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_rotate_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_partial_sort_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_set_difference_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_uninitialized_copy_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_uninitialized_copy_n_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_uninitialized_move_result = __ranges_in_out_result<I, O>;
template <class I, class O> using __ranges_uninitialized_move_n_result = __ranges_in_out_result<I, O>;
template <class I1, class I2, class O> using __ranges_binary_transform_result = __ranges_in_in_out_result<I1, I2, O>;
template <class I1, class I2, class O> using __ranges_merge_result = __ranges_in_in_out_result<I1, I2, O>;
template <class I1, class I2, class O> using __ranges_set_union_result = __ranges_in_in_out_result<I1, I2, O>;
template <class I1, class I2, class O> using __ranges_set_intersection_result = __ranges_in_in_out_result<I1, I2, O>;
template <class I1, class I2, class O> using __ranges_set_symmetric_difference_result = __ranges_in_in_out_result<I1, I2, O>;
template <class I, class O1, class O2> using __ranges_partition_copy_result = __ranges_in_out_out_result<I, O1, O2>;
template <class T> using __ranges_minmax_result = __ranges_min_max_result<T>;
template <class T> using __ranges_minmax_element_result = __ranges_min_max_result<T>;
template <class I> using __ranges_next_permutation_result = __ranges_in_found_result<I>;
template <class I> using __ranges_prev_permutation_result = __ranges_in_found_result<I>;
template <class I, class T> using __ranges_fold_left_with_iter_result = __ranges_in_value_result<I, T>;
template <class I, class T> using __ranges_fold_left_first_with_iter_result = __ranges_in_value_result<I, T>;
template <class O, class T> using __ranges_iota_result = __ranges_out_value_result<O, T>;
template <class I, class O> __ranges_in_out_result<I, O> __ftl_mk_io(I& i, O& o) { return __ranges_in_out_result<I, O>{static_cast<I&&>(i), static_cast<O&&>(o)}; }
template <class T> concept __ftl_borrowable = is_lvalue_reference_v<T> || __ranges_enable_borrowed_range<remove_cvref_t<T>>;
#define __FTL_ACC(n, C)                                                                                              \
  template <class R> concept __ftl_m##n = requires(R& r) { { auto(r.n()) } -> C; };                              \
  template <class R> concept __ftl_a##n = is_class_v<remove_cvref_t<R>> && !__ftl_m##n<R> && requires(R& r) { { auto(n(r)) } -> C; };
__FTL_ACC(begin, input_or_output_iterator)
template <class R> requires(__ftl_borrowable<R> && (is_array_v<remove_reference_t<R>> || __ftl_mbegin<R> || __ftl_abegin<R>))
constexpr auto __ranges_begin(R&& r) {
  if constexpr (is_array_v<remove_reference_t<R>>) return r + 0;
  else if constexpr (__ftl_mbegin<R>) return std::begin(r);
  else return begin(r);
}
template <class R> using __ftl_beg_t = decltype(__ranges_begin(declval<R&>()));
__FTL_ACC(end, sentinel_for<__ftl_beg_t<R>>)
template <class R> requires(__ftl_borrowable<R> && (is_bounded_array_v<remove_reference_t<R>> || __ftl_mend<R> || __ftl_aend<R>))
constexpr auto __ranges_end(R&& r) {
  if constexpr (is_array_v<remove_reference_t<R>>) return r + extent_v<remove_reference_t<R>>;
  else if constexpr (__ftl_mend<R>) return std::end(r);
  else return end(r);
}
template <class R> concept __ftl_revable = requires(R& r) {
  { __ranges_begin(r) } -> bidirectional_iterator; { __ranges_end(r) } -> same_as<decltype(__ranges_begin(r))>; };
__FTL_ACC(rbegin, input_or_output_iterator)
template <class R> requires(__ftl_borrowable<R> && (__ftl_mrbegin<R> || __ftl_arbegin<R> || __ftl_revable<R>))
constexpr auto __ranges_rbegin(R&& r) {
  if constexpr (__ftl_mrbegin<R>) return r.rbegin();
  else if constexpr (__ftl_arbegin<R>) return rbegin(r);
  else return reverse_iterator<__ftl_beg_t<R>>(__ranges_end(r));
}
__FTL_ACC(rend, sentinel_for<decltype(__ranges_rbegin(declval<R&>()))>)
template <class R> requires(__ftl_borrowable<R> && (__ftl_mrend<R> || __ftl_arend<R> || __ftl_revable<R>))
constexpr auto __ranges_rend(R&& r) {
  if constexpr (__ftl_mrend<R>) return r.rend();
  else if constexpr (__ftl_arend<R>) return rend(r);
  else return reverse_iterator<__ftl_beg_t<R>>(__ranges_begin(r));
}
#undef __FTL_ACC
template <class R> constexpr auto& __ftl_pconst(R& r) {
  if constexpr (__ranges_input_range<const R>) return const_cast<const R&>(r);
  else return r;
}
#define __FTL_CACC(n, K)                                                                                               \
  template <class R> requires(__ftl_borrowable<R> && __ranges_input_range<R>) constexpr auto __ranges_c##n(R&& r) {   \
    auto i = __ranges_##n(__ftl_pconst(r));                                                                            \
    return K<decltype(i)>(static_cast<decltype(i)&&>(i));                                                              \
  }
__FTL_CACC(begin, const_iterator) __FTL_CACC(end, const_sentinel) __FTL_CACC(rbegin, const_iterator) __FTL_CACC(rend, const_sentinel)
#undef __FTL_CACC
template <unsigned long N, class R> constexpr auto __ranges_get(R&& r) { return get<N>(static_cast<R&&>(r)); }
template <class R> concept __ftl_mdata = requires(R& r) {
  requires is_pointer_v<decay_t<decltype(r.data())>> && is_object_v<remove_pointer_t<decay_t<decltype(r.data())>>>;
};
template <class R> requires(__ftl_borrowable<R> && (__ftl_mdata<R> || requires(R& r) { requires contiguous_iterator<decltype(__ranges_begin(r))>; }))
constexpr auto __ranges_data(R&& r) {
  if constexpr (__ftl_mdata<R>) return r.data();
  else return to_address(__ranges_begin(r));
}
template <class R> requires __ftl_borrowable<R> auto __ranges_cdata(R&& r) { return static_cast<add_const_t<remove_pointer_t<decltype(__ranges_data(__ftl_pconst(r)))>>*>(__ranges_data(__ftl_pconst(r))); }
template <class I, class S, class P> constexpr bool __ranges_flat_v =
    is_same_v<I, S> && is_same_v<P, identity> && __ftl_scalar_ptr_v<I> && !is_volatile_v<__ftl_elem_t<I>>;
template <class I, class S, class T, class P = identity> I __ranges_find(I b, S e, const T& v, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ieq<I, P, T>) {
  if constexpr (__ranges_flat_v<I, S, P>)
    if (!__builtin_is_constant_evaluated()) return std::find(b, e, v);
  for (; b != e; ++b)
    if (invoke(p, *b) == v) break;
  return b;
}
template <class R, class T, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_find(R&& r, const T& v, P p = {}) requires (__ftl_in_rng<R> && __ftl_ieq<__ftl_it_t<R>, P, T>) { return __ranges_find(begin(r), end(r), v, p); }
template <class I, class S, class F, class P = identity> I __ranges_find_if(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) {
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) break;
  return b;
}
template <class R, class F, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_find_if(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ranges_find_if(begin(r), end(r), f, p); }
template <class I, class S, class F, class P = identity> I __ranges_find_if_not(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) {
  for (; b != e; ++b)
    if (!invoke(f, invoke(p, *b))) break;
  return b;
}
template <class R, class F, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_find_if_not(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ranges_find_if_not(begin(r), end(r), f, p); }
template <class I, class S, class F, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ipred<F, I, P>)
auto __ranges_find_last_if(I b, S e, F f, P p = {}) {
  if constexpr (bidirectional_iterator<I>) {
    I last = b;
    if constexpr (is_same_v<I, S> && !__ftl_lazy_end<I>) last = e;
    else if constexpr (random_access_iterator<I> && sized_sentinel_for<S, I>) last += e - b;
    else while (last != e) ++last;
    for (I i = last; i != b;)
      if (invoke(f, invoke(p, *--i))) return __ftl_mk_sub(i, last);
    return __ftl_mk_sub(last, last);
  } else {
    I hit = b;
    bool found = false;
    for (; b != e; ++b)
      if (invoke(f, invoke(p, *b))) hit = b, found = true;
    return found ? __ftl_mk_sub(hit, b) : __ftl_mk_sub(b, b);
  }
}
template <class R, class F, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) auto __ranges_find_last_if(R&& r, F f, P p = {}) {
  return __ftl_dng<R>([&] { return __ranges_find_last_if(begin(r), end(r), f, p); });
}
template <class I, class S, class F, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ipred<F, I, P>)
auto __ranges_find_last_if_not(I b, S e, F f, P p = {}) {
  return __ranges_find_last_if(b, e, [&](auto&& x) -> bool { return !invoke(f, static_cast<decltype(x)&&>(x)); }, p);
}
template <class R, class F, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) auto __ranges_find_last_if_not(R&& r, F f, P p = {}) {
  return __ftl_dng<R>([&] { return __ranges_find_last_if_not(begin(r), end(r), f, p); });
}
template <class T> struct __ftl_eq_val {
  const T* v;
  template <class X> bool operator()(const X& x) const { return x == *v; }
};
template <class I, class S, class T, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ieq<I, P, T>)
auto __ranges_find_last(I b, S e, const T& v, P p = {}) {
  return __ranges_find_last_if(b, e, __ftl_eq_val<T>{&v}, p);
}
template <class R, class T, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ieq<__ftl_it_t<R>, P, T>) auto __ranges_find_last(R&& r, const T& v, P p = {}) {
  return __ftl_dng<R>([&] { return __ranges_find_last(begin(r), end(r), v, p); });
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
  requires (__ftl_in_it<I1, S1> && __ftl_fw_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
I1 __ranges_find_first_of(I1 b, S1 e, I2 sb, S2 se, F f = {}, P1 p1 = {}, P2 p2 = {}) {
  for (; b != e; ++b)
    for (auto x = sb; x != se; ++x)
      if (invoke(f, invoke(p1, *b), invoke(p2, *x))) return b;
  return b;
}
template <class R, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
__ranges_borrowed_iterator_t<R> __ranges_find_first_of(R&& r, R2&& s, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R> && __ftl_fw_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R>, P1, __ftl_it_t<R2>, P2>) {
  return __ranges_find_first_of(begin(r), end(r), begin(s), end(s), f, p1, p2);
}
template <class I, class S, class F = __ranges_equal_to, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ibpred<F, I, P, I, P>)
I __ranges_adjacent_find(I b, S e, F f = {}, P p = {}) {
  if (b == e) return b;
  I n = b;
  for (++n; n != e; ++b, (void)++n)
    if (invoke(f, invoke(p, *b), invoke(p, *n))) return b;
  return n;
}
template <class R, class F = __ranges_equal_to, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ibpred<F, __ftl_it_t<R>, P, __ftl_it_t<R>, P>)
__ranges_borrowed_iterator_t<R> __ranges_adjacent_find(R&& r, F f = {}, P p = {}) {
  return __ranges_adjacent_find(begin(r), end(r), f, p);
}
template <class I, class S, class T, class P = identity> iter_difference_t<I> __ranges_count(I b, S e, const T& v, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ieq<I, P, T>) {
  if constexpr (__ranges_flat_v<I, S, P>)
    if (!__builtin_is_constant_evaluated()) return std::count(b, e, v);
  iter_difference_t<I> n = 0;
  for (; b != e; ++b)
    if (invoke(p, *b) == v) ++n;
  return n;
}
template <class R, class T, class P = identity> iter_difference_t<__ftl_it_t<R>> __ranges_count(R&& r, const T& v, P p = {}) requires (__ftl_in_rng<R> && __ftl_ieq<__ftl_it_t<R>, P, T>) { return __ranges_count(begin(r), end(r), v, p); }
template <class I, class S, class F, class P = identity> iter_difference_t<I> __ranges_count_if(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) {
  iter_difference_t<I> n = 0;
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) ++n;
  return n;
}
template <class R, class F, class P = identity> iter_difference_t<__ftl_it_t<R>> __ranges_count_if(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ranges_count_if(begin(r), end(r), f, p); }
template <class I, class S, class F, class P = identity> bool __ranges_all_of(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) {
  for (; b != e; ++b)
    if (!invoke(f, invoke(p, *b))) return false;
  return true;
}
template <class R, class F, class P = identity> bool __ranges_all_of(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ranges_all_of(begin(r), end(r), f, p); }
template <class I, class S, class F, class P = identity> bool __ranges_any_of(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) {
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) return true;
  return false;
}
template <class R, class F, class P = identity> bool __ranges_any_of(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ranges_any_of(begin(r), end(r), f, p); }
template <class I, class S, class F, class P = identity> bool __ranges_none_of(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>) { return !__ranges_any_of(static_cast<I&&>(b), static_cast<S&&>(e), f, p); }
template <class R, class F, class P = identity> bool __ranges_none_of(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return !__ranges_any_of(begin(r), end(r), f, p); }
template <class I, class S, class T, class P = identity> bool __ranges_contains(I b, S e, const T& v, P p = {}) requires (__ftl_in_it<I, S> && __ftl_ieq<I, P, T>) {
  if constexpr (__ranges_flat_v<I, S, P>)
    if (!__builtin_is_constant_evaluated()) return std::find(b, e, v) != e;
  for (; b != e; ++b)
    if (invoke(p, *b) == v) return true;
  return false;
}
template <class R, class T, class P = identity> bool __ranges_contains(R&& r, const T& v, P p = {}) requires (__ftl_in_rng<R> && __ftl_ieq<__ftl_it_t<R>, P, T>) {
  return __ranges_contains(begin(r), end(r), v, p);
}
template <class I, class S, class F, class P = identity> auto __ranges_for_each(I b, S e, F f, P p = {}) requires (__ftl_in_it<I, S> && indirectly_unary_invocable<F, __ftl_pj<I, P>>) {
  for (; b != e; ++b) {
    if constexpr (is_same_v<P, identity>) invoke(f, *b);
    else invoke(f, invoke(p, *b));
  }
  return __ranges_in_fun_result<I, F>{static_cast<I&&>(b), static_cast<F&&>(f)};
}
template <class R, class F, class P = identity> auto __ranges_for_each(R&& r, F f, P p = {}) requires (__ftl_in_rng<R> && indirectly_unary_invocable<F, __ftl_pj<__ftl_it_t<R>, P>>) { return __ftl_dng<R>([&] { return __ranges_for_each(begin(r), end(r), static_cast<F&&>(f), static_cast<P&&>(p)); }); }
template <class I, class F, class P = identity> requires (input_iterator<I> && indirectly_unary_invocable<F, __ftl_pj<I, P>>) auto __ranges_for_each_n(I b, long n, F f, P p = {}) {
  for (; n > 0; --n, (void)++b) {
    if constexpr (is_same_v<P, identity>) invoke(f, *b);
    else invoke(f, invoke(p, *b));
  }
  return __ranges_in_fun_result<I, F>{static_cast<I&&>(b), static_cast<F&&>(f)};
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_equal(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  if constexpr (sized_sentinel_for<S1, I1> && sized_sentinel_for<S2, I2>)
    if (ie - i != je - j) return false;
  if constexpr (__ranges_flat_v<I1, S1, P1> && __ranges_flat_v<I2, S2, P2> && is_same_v<F, __ranges_equal_to>)
    if (!__builtin_is_constant_evaluated()) return std::equal(i, ie, j, je);
  for (; i != ie && j != je; ++i, (void)++j)
    if (!invoke(f, invoke(p1, *i), invoke(p2, *j))) return false;
  return i == ie && j == je;
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_equal(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_equal(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
__ranges_in_in_result<I1, I2> __ranges_mismatch(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  if constexpr (__ranges_flat_v<I1, S1, P1> && __ranges_flat_v<I2, S2, P2> && is_same_v<F, __ranges_equal_to>
                && __ftl_bytes_v<I1, I2>)
    if (!__builtin_is_constant_evaluated()) {
      auto m = std::mismatch(i, ie, j, je);
      return __ranges_in_in_result<I1, I2>{m.first, m.second};
    }
  for (; i != ie && j != je; ++i, (void)++j)
    if (!invoke(f, invoke(p1, *i), invoke(p2, *j))) break;
  return __ranges_in_in_result<I1, I2>{static_cast<I1&&>(i), static_cast<I2&&>(j)};
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
auto __ranges_mismatch(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_mismatch(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class C = __ranges_less, class P1 = identity, class P2 = identity>
bool __ranges_lexicographical_compare(I1 i, S1 ie, I2 j, S2 je, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && __ftl_ibpred<C, I1, P1, I2, P2> && __ftl_ibpred<C, I2, P2, I1, P1>)
{
  if constexpr (__ranges_flat_v<I1, S1, P1> && __ranges_flat_v<I2, S2, P2> && is_same_v<C, __ranges_less>
                && __ftl_bytes_v<I1, I2> && is_unsigned_v<remove_cv_t<__ftl_elem_t<I1>>>)
    if (!__builtin_is_constant_evaluated()) return std::lexicographical_compare(i, ie, j, je);
  for (; i != ie && j != je; ++i, (void)++j) {
    if (invoke(c, invoke(p1, *i), invoke(p2, *j))) return true;
    if (invoke(c, invoke(p2, *j), invoke(p1, *i))) return false;
  }
  return i == ie && j != je;
}
template <class R1, class R2, class C = __ranges_less, class P1 = identity, class P2 = identity>
bool __ranges_lexicographical_compare(R1&& a, R2&& b, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && __ftl_ibpred<C, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>
            && __ftl_ibpred<C, __ftl_it_t<R2>, P2, __ftl_it_t<R1>, P1>)
{
  return __ranges_lexicographical_compare(begin(a), end(a), begin(b), end(b), c, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
__ranges_subrange<I1> __ranges_search(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_it<I1, S1> && __ftl_fw_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  for (;; ++i) {
    I1 x = i;
    I2 y = j;
    for (; y != je && x != ie; ++x, (void)++y)
      if (!invoke(f, invoke(p1, *x), invoke(p2, *y))) break;
    if (y == je) return __ftl_mk_sub(i, x);
    if (x == ie) return __ftl_mk_sub(x, x);
  }
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
auto __ranges_search(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_rng<R1> && __ftl_fw_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ftl_dng<R1>([&] { return __ranges_search(begin(a), end(a), begin(b), end(b), f, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_contains_subrange(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_it<I1, S1> && __ftl_fw_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  return j == je || !__ranges_search(static_cast<I1&&>(i), ie, static_cast<I2&&>(j), je, f, p1, p2).empty();
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_contains_subrange(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_rng<R1> && __ftl_fw_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_contains_subrange(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_starts_with(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  for (; j != je; ++i, (void)++j)
    if (i == ie || !invoke(f, invoke(p1, *i), invoke(p2, *j))) return false;
  return true;
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_starts_with(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_starts_with(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_ends_with(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && (forward_iterator<I1> || sized_sentinel_for<S1, I1>)
            && (forward_iterator<I2> || sized_sentinel_for<S2, I2>) && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  long na, nb;
  if constexpr (sized_sentinel_for<S1, I1>) na = ie - i;
  else na = __ftl_dist(i, ie);
  if constexpr (sized_sentinel_for<S2, I2>) nb = je - j;
  else nb = __ftl_dist(j, je);
  if (nb > na) return false;
  __ranges_advance(i, (iter_difference_t<I1>)(na - nb));
  for (; j != je; ++i, (void)++j)
    if (!invoke(f, invoke(p1, *i), invoke(p2, *j))) return false;
  return true;
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_ends_with(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && (forward_iterator<__ftl_it_t<R1>> || requires(R1& r) { size(r); })
            && (forward_iterator<__ftl_it_t<R2>> || requires(R2& r) { size(r); })
            && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_ends_with(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_is_permutation(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_it<I1, S1> && __ftl_fw_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  if (__ftl_dist(i, ie) != __ftl_dist(j, je)) return false;
  for (; i != ie && invoke(f, invoke(p1, *i), invoke(p2, *j)); ++i, (void)++j) {}
  for (I1 x = i; x != ie; ++x) {
    bool seen = false;
    for (I1 k = i; k != x && !seen; ++k) seen = invoke(f, invoke(p1, *k), invoke(p1, *x));
    if (seen) continue;
    long na = 0, nb = 0;
    for (I1 k = i; k != ie; ++k) na += invoke(f, invoke(p1, *k), invoke(p1, *x));
    for (I2 k = j; k != je; ++k) nb += invoke(f, invoke(p1, *x), invoke(p2, *k));
    if (na != nb) return false;
  }
  return true;
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
bool __ranges_is_permutation(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_rng<R1> && __ftl_fw_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ranges_is_permutation(begin(a), end(a), begin(b), end(b), f, p1, p2);
}
template <class I1, class S1, class I2, class S2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
__ranges_subrange<I1> __ranges_find_end(I1 i, S1 ie, I2 j, S2 je, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_it<I1, S1> && __ftl_fw_it<I2, S2> && __ftl_ibpred<F, I1, P1, I2, P2>)
{
  if (j == je) {
    while (i != ie) ++i;
    return __ftl_mk_sub(i, i);
  }
  if constexpr (random_access_iterator<I1> && random_access_iterator<I2> && is_same_v<I1, S1> && is_same_v<I2, S2>) {
    I1 at = std::find_end(i, ie, j, je, [&](auto&& x, auto&& y) -> bool {
      return invoke(f, invoke(p1, static_cast<decltype(x)&&>(x)), invoke(p2, static_cast<decltype(y)&&>(y)));
    });
    return __ftl_mk_sub(at, at == ie ? ie : at + (iter_difference_t<I1>)(je - j));
  }
  I1 best = i, bend = i;
  bool found = false;
  for (;; ++i) {
    I1 x = i;
    I2 y = j;
    for (; x != ie && y != je && invoke(f, invoke(p1, *x), invoke(p2, *y)); ++x, (void)++y) {}
    if (x == ie) {
      if (y == je) return __ftl_mk_sub(i, x);
      if (!found) best = bend = x;
      break;
    }
    if (y == je) best = i, bend = x, found = true;
  }
  return __ftl_mk_sub(best, bend);
}
template <class R1, class R2, class F = __ranges_equal_to, class P1 = identity, class P2 = identity>
auto __ranges_find_end(R1&& a, R2&& b, F f = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_fw_rng<R1> && __ftl_fw_rng<R2> && __ftl_ibpred<F, __ftl_it_t<R1>, P1, __ftl_it_t<R2>, P2>)
{
  return __ftl_dng<R1>([&] { return __ranges_find_end(begin(a), end(a), begin(b), end(b), f, p1, p2); });
}
template <class R, class C, class P> concept __ftl_rng_cmp = __ftl_in_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>
    && copy_constructible<remove_cvref_t<decltype(*begin(declval<R&>()))>>;
template <class T, class C, class P> concept __ftl_val_cmp =
    requires(const T& a, C& c, P& p) { invoke(c, invoke(p, a), invoke(p, a)); };
template <class T, class C = __ranges_less, class P = identity> const T& __ranges_max(const T& a, const T& b, C c = {}, P p = {}) requires __ftl_val_cmp<T, C, P> {
  return invoke(c, invoke(p, a), invoke(p, b)) ? b : a;
}
template <class T, class C = __ranges_less, class P = identity> const T& __ranges_min(const T& a, const T& b, C c = {}, P p = {}) requires __ftl_val_cmp<T, C, P> {
  return invoke(c, invoke(p, b), invoke(p, a)) ? b : a;
}
template <class R, class C = __ranges_less, class P = identity> auto __ranges_max(R&& r, C c = {}, P p = {}) requires __ftl_rng_cmp<R, C, P> {
  auto b = begin(r), e = end(r);
  iter_value_t<decltype(b)> best = *b;
  for (++b; b != e; ++b) {
    auto&& t = *b;
    if (invoke(c, invoke(p, best), invoke(p, t))) best = static_cast<decltype(t)&&>(t);
  }
  return best;
}
template <class R, class C = __ranges_less, class P = identity> auto __ranges_min(R&& r, C c = {}, P p = {}) requires __ftl_rng_cmp<R, C, P> {
  auto b = begin(r), e = end(r);
  iter_value_t<decltype(b)> best = *b;
  for (++b; b != e; ++b) {
    auto&& t = *b;
    if (invoke(c, invoke(p, t), invoke(p, best))) best = static_cast<decltype(t)&&>(t);
  }
  return best;
}
template <class T, class C = __ranges_less, class P = identity> requires (copyable<T> && __ftl_ibpred<C, const T*, P, const T*, P>)
T __ranges_max(initializer_list<T> r, C c = {}, P p = {}) {
  const T* b = r.begin();
  T best = *b;
  for (++b; b != r.end(); ++b)
    if (invoke(c, invoke(p, best), invoke(p, *b))) best = *b;
  return best;
}
template <class T, class C = __ranges_less, class P = identity> requires (copyable<T> && __ftl_ibpred<C, const T*, P, const T*, P>)
T __ranges_min(initializer_list<T> r, C c = {}, P p = {}) {
  const T* b = r.begin();
  T best = *b;
  for (++b; b != r.end(); ++b)
    if (invoke(c, invoke(p, *b), invoke(p, best))) best = *b;
  return best;
}
template <class R, class C = __ranges_less, class P = identity> auto __ranges_minmax(R&& r, C c = {}, P p = {}) requires __ftl_rng_cmp<R, C, P> {
  using V = iter_value_t<decltype(begin(r))>;
  auto b = begin(r);
  auto e = end(r);
  V v0 = *b;
  __ranges_min_max_result<V> m{v0, static_cast<V&&>(v0)};
  auto lt = [&](auto&& x, auto&& y) -> bool { return invoke(c, invoke(p, x), invoke(p, y)); };
  if (++b == e) return m;
  using X = decltype(*b);
  if (X x = *b; lt(x, m.min)) m.min = static_cast<X&&>(x);
  else m.max = static_cast<X&&>(x);
  while (++b != e) {
    V i = *b;
    if (++b == e) {
      if (lt(i, m.min)) m.min = static_cast<V&&>(i);
      else if (!lt(i, m.max)) m.max = static_cast<V&&>(i);
      return m;
    }
    X x = *b;
    if (lt(x, i)) {
      if (lt(x, m.min)) m.min = static_cast<X&&>(x);
      if (!lt(i, m.max)) m.max = static_cast<V&&>(i);
    } else {
      if (lt(i, m.min)) m.min = static_cast<V&&>(i);
      if (!lt(x, m.max)) m.max = static_cast<X&&>(x);
    }
  }
  return m;
}
template <class T, class C = __ranges_less, class P = identity> requires (copyable<T> && __ftl_ibpred<C, const T*, P, const T*, P>)
__ranges_min_max_result<T> __ranges_minmax(initializer_list<T> r, C c = {}, P p = {}) {
  return __ranges_minmax(__ftl_mk_sub(r.begin(), r.end()), c, p);
}
template <class T, class C = __ranges_less, class P = identity> auto __ranges_minmax(const T& a, const T& b, C c = {}, P p = {}) requires __ftl_val_cmp<T, C, P> {
  if (invoke(c, invoke(p, b), invoke(p, a))) return __ranges_min_max_result<const T&>{b, a};
  return __ranges_min_max_result<const T&>{a, b};
}
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_max_element(I b, S e, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_ibpred<C, I, P, I, P>) {
  if constexpr (is_same_v<I, S> && is_same_v<C, __ranges_less> && is_same_v<P, identity>) return std::max_element(b, e);
  I best = b;
  if (b == e) return best;
  if constexpr (is_arithmetic_v<__ftl_proj_t<I, P>> && (is_same_v<P, identity> || is_member_object_pointer_v<P>)) {
    auto k = invoke(p, *best);
    for (++b; b != e; ++b)
      if (auto x = invoke(p, *b); invoke(c, k, x)) best = b, k = x;
    return best;
  }
  for (++b; b != e; ++b)
    if (invoke(c, invoke(p, *best), invoke(p, *b))) best = b;
  return best;
}
template <class R, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_max_element(R&& r, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>) { return __ranges_max_element(begin(r), end(r), c, p); }
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_min_element(I b, S e, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_ibpred<C, I, P, I, P>) {
  if constexpr (is_same_v<I, S> && is_same_v<C, __ranges_less> && is_same_v<P, identity>) return std::min_element(b, e);
  I best = b;
  if (b == e) return best;
  if constexpr (is_arithmetic_v<__ftl_proj_t<I, P>> && (is_same_v<P, identity> || is_member_object_pointer_v<P>)) {
    auto k = invoke(p, *best);
    for (++b; b != e; ++b)
      if (auto x = invoke(p, *b); invoke(c, x, k)) best = b, k = x;
    return best;
  }
  for (++b; b != e; ++b)
    if (invoke(c, invoke(p, *b), invoke(p, *best))) best = b;
  return best;
}
template <class R, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_min_element(R&& r, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>) { return __ranges_min_element(begin(r), end(r), c, p); }
template <class I, class S, class C = __ranges_less, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ibpred<C, I, P, I, P>)
auto __ranges_minmax_element(I b, S e, C c = {}, P p = {}) {
  I lo = b, hi = b;
  using Res = __ranges_min_max_result<decltype(lo)>;
  auto lt = [&](const auto& x, const auto& y) -> bool { return invoke(c, invoke(p, *x), invoke(p, *y)); };
  if (b == e || ++b == e) return Res{lo, hi};
  if (lt(b, lo)) lo = b;
  else hi = b;
  while (++b != e) {
    auto i = b;
    if (++b == e) {
      if (lt(i, lo)) lo = i;
      else if (!lt(i, hi)) hi = i;
      break;
    }
    if (lt(b, i)) {
      if (lt(b, lo)) lo = b;
      if (!lt(i, hi)) hi = i;
    } else {
      if (lt(i, lo)) lo = i;
      if (!lt(b, hi)) hi = b;
    }
  }
  return Res{lo, hi};
}
template <class R, class C = __ranges_less, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>)
auto __ranges_minmax_element(R&& r, C c = {}, P p = {}) {
  return __ftl_dng<R>([&] { return __ranges_minmax_element(begin(r), end(r), c, p); });
}
template <class T, class C = __ranges_less, class P = identity> requires indirect_strict_weak_order<C, __ftl_pj<const T*, P>> const T& __ranges_clamp(const T& v, const T& lo, const T& hi, C c = {}, P p = {}) {
  auto&& pv = invoke(p, v);
  if (invoke(c, pv, invoke(p, lo))) return lo;
  if (invoke(c, invoke(p, hi), pv)) return hi;
  return v;
}
template <class I, class S> I __ftl_last(I b, S e) {
  if constexpr (is_same_v<I, S> && !__ftl_lazy_end<I>) return e;
  else if constexpr (random_access_iterator<I> && sized_sentinel_for<S, I>) return b + (e - b);
  else {
    while (b != e) ++b;
    return b;
  }
}
template <class I, class S, class C, class P> concept __ftl_sort_it =
    !__ftl_rng<I> && random_access_iterator<I> && sentinel_for<S, I> && sortable<I, C, P>;
template <class R, class C, class P> concept __ftl_sort_rng = __ftl_rng<R>
    && __ftl_sort_it<__ftl_it_t<R>, __ftl_se_t<R>, C, P>;
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_sort(I b, S s, C c = {}, P p = {}) requires __ftl_sort_it<I, S, C, P> {
  I e = __ftl_last(b, s);
  if constexpr (is_same_v<P, identity> && is_same_v<C, __ranges_less>) std::sort(b, e);
  else if constexpr (is_same_v<P, identity> && !is_member_pointer_v<C>) std::sort(b, e, c);
  else std::sort(b, e, __ftl_mk_pcmp(c, p));
  return e;
}
template <class R, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_sort(R&& r, C c = {}, P p = {}) requires __ftl_sort_rng<R, C, P> { return __ranges_sort(begin(r), end(r), c, p); }
template <class I, class C, class P> bool __ftl_ssort_im(I b, I e, C& c, P& p);
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_stable_sort(I b, S s, C c = {}, P p = {}) requires __ftl_sort_it<I, S, C, P> {
  I e = __ftl_last(b, s);
  if constexpr (__builtin_ftl_user_class(b))
    if (__ftl_ssort_im(b, e, c, p)) return e;
  if constexpr (is_same_v<P, identity> && is_same_v<C, __ranges_less>) std::stable_sort(b, e);
  else if constexpr (is_same_v<P, identity> && !is_member_pointer_v<C>) std::stable_sort(b, e, c);
  else std::stable_sort(b, e, __ftl_mk_pcmp(c, p));
  return e;
}
template <class R, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_stable_sort(R&& r, C c = {}, P p = {}) requires __ftl_sort_rng<R, C, P> { return __ranges_stable_sort(begin(r), end(r), c, p); }
template <class I, class C, class P> bool __ftl_ssort_im(I b, I e, C& c, P& p) {
  if constexpr (__ftl_adl_imove<I> && !__ftl_is_tup<remove_cvref_t<decltype(*b)>>)
    if (e - b > 1) __ftl_staged<true>(b, e, [&](auto* x, auto* y) { __ranges_stable_sort(x, y, c, p); });
  return __ftl_adl_imove<I> && !__ftl_is_tup<remove_cvref_t<decltype(*b)>>;
}
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_partial_sort(I b, I mid, S s, C c = {}, P p = {}) requires __ftl_sort_it<I, S, C, P> {
  I e = __ftl_last(b, s);
  if (b == mid) return e;
  auto pc = __ftl_mk_pcmp(c, p);
  std::make_heap(b, mid, pc);
  for (I i = mid; i != e; ++i)
    if (pc(*i, *b)) {
      std::pop_heap(b, mid, pc);
      __ftl_iswap(mid - 1, i);
      std::push_heap(b, mid, pc);
    }
  std::sort_heap(b, mid, pc);
  return e;
}
template <class R, class C = __ranges_less, class P = identity> requires __ftl_sort_rng<R, C, P>
__ranges_borrowed_iterator_t<R> __ranges_partial_sort(R&& r, decltype(begin(declval<R&>())) mid, C c = {}, P p = {}) {
  return __ranges_partial_sort(begin(r), mid, end(r), c, p);
}
template <class I, class S, class C = __ranges_less, class P = identity> I __ranges_nth_element(I b, I nth, S s, C c = {}, P p = {}) requires __ftl_sort_it<I, S, C, P> {
  I e = __ftl_last(b, s);
  std::nth_element(b, nth, e, __ftl_mk_pcmp(c, p));
  return e;
}
template <class R, class C = __ranges_less, class P = identity> requires __ftl_sort_rng<R, C, P>
__ranges_borrowed_iterator_t<R> __ranges_nth_element(R&& r, decltype(begin(declval<R&>())) nth, C c = {}, P p = {}) {
  return __ranges_nth_element(begin(r), nth, end(r), c, p);
}
template <class I, class S, class C = __ranges_less, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ibpred<C, I, P, I, P>)
I __ranges_is_sorted_until(I b, S e, C c = {}, P p = {}) {
  if (b == e) return b;
  I n = b;
  for (++n; n != e; ++b, (void)++n)
    if (invoke(c, invoke(p, *n), invoke(p, *b))) return n;
  return n;
}
template <class R, class C = __ranges_less, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>)
__ranges_borrowed_iterator_t<R> __ranges_is_sorted_until(R&& r, C c = {}, P p = {}) {
  return __ranges_is_sorted_until(begin(r), end(r), c, p);
}
template <class I, class S, class C = __ranges_less, class P = identity> requires (__ftl_fw_it<I, S> && __ftl_ibpred<C, I, P, I, P>)
bool __ranges_is_sorted(I b, S e, C c = {}, P p = {}) {
  return __ranges_is_sorted_until(b, e, c, p) == e;
}
template <class R, class C = __ranges_less, class P = identity> requires (__ftl_fw_rng<R> && __ftl_ibpred<C, __ftl_it_t<R>, P, __ftl_it_t<R>, P>)
bool __ranges_is_sorted(R&& r, C c = {}, P p = {}) {
  return __ranges_is_sorted_until(begin(r), end(r), c, p) == end(r);
}
template <class R, class I = __ftl_it_t<R>, class S = __ftl_se_t<R>> auto __ftl_sized_end(R& r) {
  if constexpr (!is_same_v<I, S> && random_access_iterator<I> && !sized_sentinel_for<S, I>) return I(begin(r) + __ranges_distance(r));
  else return end(r);
}
template <class I, class S, class F, class P = identity> I __ranges_partition_point(I b, S e, F f, P p = {}) requires (!__ftl_rng<I> && forward_iterator<I> && sentinel_for<S, I> && __ftl_ipred<F, I, P>) {
  long n = __ftl_dist(b, e);
  while (n > 0) {
    long h = n >> 1;
    I m = b;
    __ranges_advance(m, (iter_difference_t<I>)h);
    if (invoke(f, invoke(p, *m))) {
      b = m;
      ++b;
      n = n - h - 1;
    } else n = h;
  }
  return b;
}
template <class I, class S, class T, class C = __ranges_less, class P = identity> I __ranges_lower_bound(I b, S e, const T& v, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_vcmp<C, I, P, T>) {
  if constexpr (__ftl_direct_v<I> && is_same_v<I, S> && is_same_v<P, identity> && __ftl_cheap_cmp<remove_cvref_t<decltype(*b)>, C>)
    return __ftl_bound_flat<false>(b, e, v, c);
  else
    return __ranges_partition_point(b, e, [&](auto&& x) -> bool { return invoke(c, static_cast<decltype(x)&&>(x), v); }, p);
}
template <class R, class T, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_lower_bound(R&& r, const T& v, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_vcmp<C, __ftl_it_t<R>, P, T>) { return __ranges_lower_bound(begin(r), __ftl_sized_end(r), v, c, p); }
template <class I, class S, class T, class C = __ranges_less, class P = identity> I __ranges_upper_bound(I b, S e, const T& v, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_vcmp<C, I, P, T>) {
  if constexpr (__ftl_direct_v<I> && is_same_v<I, S> && is_same_v<P, identity> && __ftl_cheap_cmp<remove_cvref_t<decltype(*b)>, C>)
    return __ftl_bound_flat<true>(b, e, v, c);
  else
    return __ranges_partition_point(b, e, [&](auto&& x) -> bool { return !invoke(c, v, static_cast<decltype(x)&&>(x)); }, p);
}
template <class R, class T, class C = __ranges_less, class P = identity> __ranges_borrowed_iterator_t<R> __ranges_upper_bound(R&& r, const T& v, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_vcmp<C, __ftl_it_t<R>, P, T>) { return __ranges_upper_bound(begin(r), __ftl_sized_end(r), v, c, p); }
template <class I, class S, class T, class C = __ranges_less, class P = identity> auto __ranges_equal_range(I b, S e, const T& v, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_vcmp<C, I, P, T>) {
  b = __ranges_lower_bound(b, e, v, c, p);
  return __ftl_mk_sub(b, __ranges_upper_bound(b, e, v, c, p));
}
template <class R, class T, class C = __ranges_less, class P = identity> auto __ranges_equal_range(R&& r, const T& v, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_vcmp<C, __ftl_it_t<R>, P, T>) {
  return __ftl_dng<R>([&] { return __ranges_equal_range(begin(r), __ftl_sized_end(r), v, c, p); });
}
template <class I, class S, class T, class C = __ranges_less, class P = identity> bool __ranges_binary_search(I b, S e, const T& v, C c = {}, P p = {}) requires (__ftl_fw_it<I, S> && __ftl_vcmp<C, I, P, T>) {
  I i = __ranges_lower_bound(b, e, v, c, p);
  return !(i == e) && !invoke(c, v, invoke(p, *i));
}
template <class R, class T, class C = __ranges_less, class P = identity> bool __ranges_binary_search(R&& r, const T& v, C c = {}, P p = {}) requires (__ftl_fw_rng<R> && __ftl_vcmp<C, __ftl_it_t<R>, P, T>) { return __ranges_binary_search(begin(r), __ftl_sized_end(r), v, c, p); }
template <class I, class S, class O, bool Move = false> constexpr bool __ftl_flat_rng_v =
    is_same_v<I, S> && __ftl_bulk_assign_v<I, O, Move>;
template <class I, class S, class O> requires __ftl_copy_it<I, S, O> __ranges_in_out_result<I, O> __ranges_copy(I b, S e, O o) {
  if constexpr (__ftl_flat_rng_v<I, S, O>) return {e, std::copy(b, e, o)};
  for (; b != e; ++b, (void)++o) *o = *b;
  return __ftl_mk_io(b, o);
}
template <class R, class O> requires __ftl_copy_rng<R, O> auto __ranges_copy(R&& r, O o) { return __ftl_dng<R>([&] { return __ranges_copy(begin(r), end(r), static_cast<O&&>(o)); }); }
template <class I, class O> requires (input_iterator<I> && weakly_incrementable<O> && __ftl_icopy<I, O>)
__ranges_in_out_result<I, O> __ranges_copy_n(I b, iter_difference_t<I> n, O o) {
  if constexpr (__ftl_flat_rng_v<I, I, O>) return __ranges_copy(b, n > 0 ? b + n : b, o);
  for (; n > 0; --n, (void)++b, ++o) *o = *b;
  return __ftl_mk_io(b, o);
}
template <class I, class S, class O, class F, class P = identity> requires (__ftl_copy_it<I, S, O> && __ftl_ipred<F, I, P>)
__ranges_in_out_result<I, O> __ranges_copy_if(I b, S e, O o, F f, P p = {}) {
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) {
      *o = *b;
      ++o;
    }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class F, class P = identity> requires (__ftl_copy_rng<R, O> && __ftl_ipred<F, __ftl_it_t<R>, P>)
auto __ranges_copy_if(R&& r, O o, F f, P p = {}) { return __ftl_dng<R>([&] { return __ranges_copy_if(begin(r), end(r), static_cast<O&&>(o), f, p); }); }
template <class I, class S, class O> requires (bidirectional_iterator<I> && sentinel_for<S, I> && bidirectional_iterator<O> && __ftl_icopy<I, O>)
__ranges_in_out_result<I, O> __ranges_copy_backward(I b, S e, O o) {
  if constexpr (__ftl_flat_rng_v<I, S, O>) return {e, std::copy_backward(b, e, o)};
  I last = __ftl_last(b, e), i = last;
  while (i != b) *--o = *--i;
  return __ftl_mk_io(last, o);
}
template <class R, class O> requires (__ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>> && bidirectional_iterator<O> && __ftl_icopy<__ftl_it_t<R>, O>)
auto __ranges_copy_backward(R&& r, O o) { return __ftl_dng<R>([&] { return __ranges_copy_backward(begin(r), end(r), static_cast<O&&>(o)); }); }
template <class I, class S, class O> requires (__ftl_in_it<I, S> && weakly_incrementable<O> && __ftl_imove<I, O>)
__ranges_in_out_result<I, O> __ranges_move(I b, S e, O o) {
  if constexpr (__ftl_flat_rng_v<I, S, O, true>) return {e, std::move(b, e, o)};
  for (; b != e; ++b, (void)++o) *o = __ranges_iter_move(b);
  return __ftl_mk_io(b, o);
}
template <class R, class O> requires (__ftl_in_rng<R> && weakly_incrementable<O> && __ftl_imove<__ftl_it_t<R>, O>)
auto __ranges_move(R&& r, O o) { return __ftl_dng<R>([&] { return __ranges_move(begin(r), end(r), static_cast<O&&>(o)); }); }
template <class I, class S, class O> requires (bidirectional_iterator<I> && sentinel_for<S, I> && bidirectional_iterator<O> && __ftl_imove<I, O>)
__ranges_in_out_result<I, O> __ranges_move_backward(I b, S e, O o) {
  if constexpr (__ftl_flat_rng_v<I, S, O, true>) return {e, std::move_backward(b, e, o)};
  I last = __ftl_last(b, e), i = last;
  while (i != b) {
    --i;
    *--o = __ranges_iter_move(i);
  }
  return __ftl_mk_io(last, o);
}
template <class R, class O> requires (__ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>> && bidirectional_iterator<O> && __ftl_imove<__ftl_it_t<R>, O>)
auto __ranges_move_backward(R&& r, O o) { return __ftl_dng<R>([&] { return __ranges_move_backward(begin(r), end(r), static_cast<O&&>(o)); }); }
template <class I, class S, class O> requires (bidirectional_iterator<I> && sentinel_for<S, I> && weakly_incrementable<O> && __ftl_icopy<I, O>)
__ranges_in_out_result<I, O> __ranges_reverse_copy(I b, S e, O o) {
  I last = __ftl_last(b, e), i = last;
  while (i != b) {
    --i;
    *o = *i;
    ++o;
  }
  return __ftl_mk_io(last, o);
}
template <class R, class O> requires (__ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>> && weakly_incrementable<O> && __ftl_icopy<__ftl_it_t<R>, O>)
auto __ranges_reverse_copy(R&& r, O o) { return __ftl_dng<R>([&] { return __ranges_reverse_copy(begin(r), end(r), static_cast<O&&>(o)); }); }
template <class I, class S, class O, class F, class P = identity> auto __ranges_transform(I b, S e, O o, F f, P p = {})
  requires (__ftl_in_it<I, S> && weakly_incrementable<O> && copy_constructible<F> && requires(F& g, P& q, I i, O w) { *w = invoke(g, invoke(q, *i)); }) {
  for (; b != e; ++b, (void)++o) {
    if constexpr (is_same_v<P, identity>) *o = invoke(f, *b);
    else *o = invoke(f, invoke(p, *b));
  }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class F, class P = identity> auto __ranges_transform(R&& r, O o, F f, P p = {})
  requires (__ftl_in_rng<R> && weakly_incrementable<O> && copy_constructible<F> && requires(F& g, P& q, __ftl_it_t<R> i, O w) { *w = invoke(g, invoke(q, *i)); }) {
  return __ftl_dng<R>([&] { return __ranges_transform(begin(r), end(r), static_cast<O&&>(o), f, p); });
}
template <class I1, class S1, class I2, class S2, class O, class F, class P1 = identity, class P2 = identity>
auto __ranges_transform(I1 i, S1 ie, I2 j, S2 je, O o, F f, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_it<I1, S1> && __ftl_in_it<I2, S2> && weakly_incrementable<O> && copy_constructible<F>
            && requires(F& g, P1& q1, P2& q2, I1 x, I2 y, O w) { *w = invoke(g, invoke(q1, *x), invoke(q2, *y)); }) {
  for (; i != ie && j != je; ++i, (void)++j, ++o) {
    if constexpr (is_same_v<P1, identity> && is_same_v<P2, identity>) *o = invoke(f, *i, *j);
    else *o = invoke(f, invoke(p1, *i), invoke(p2, *j));
  }
  return __ranges_in_in_out_result<I1, I2, O>{static_cast<I1&&>(i), static_cast<I2&&>(j), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class F, class P1 = identity, class P2 = identity>
auto __ranges_transform(R1&& a, R2&& b, O o, F f, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_in_rng<R1> && __ftl_in_rng<R2> && weakly_incrementable<O> && copy_constructible<F>
            && requires(F& g, P1& q1, P2& q2, __ftl_it_t<R1> x, __ftl_it_t<R2> y, O w) { *w = invoke(g, invoke(q1, *x), invoke(q2, *y)); }) {
  return __ftl_dng<R1, R2>([&] { return __ranges_transform(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), f, p1, p2); });
}
template <class O, class S, class T> requires (output_iterator<O, const T&> && sentinel_for<S, O>) O __ranges_fill(O b, S e, const T& v) {
  if constexpr (__ranges_flat_v<O, S, identity> && is_scalar_v<T>)
    if (!__builtin_is_constant_evaluated()) return std::fill(b, e, v), e;
  for (; b != e; ++b) *b = v;
  return b;
}
template <class R, class T> requires (__ftl_rng<R> && output_iterator<__ftl_it_t<R>, const T&> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>>)
__ranges_borrowed_iterator_t<R> __ranges_fill(R&& r, const T& v) { return __ranges_fill(begin(r), end(r), v); }
template <class O, class T> requires output_iterator<O, const T&> O __ranges_fill_n(O o, iter_difference_t<O> n, const T& v) {
  for (; n > 0; --n, (void)++o) *o = v;
  return o;
}
template <class F, class O> concept __ftl_gen = copy_constructible<F> && requires(F& f, O o) { *o = invoke(f); };
template <class O, class S, class F> requires (input_or_output_iterator<O> && sentinel_for<S, O> && __ftl_gen<F, O>)
O __ranges_generate(O b, S e, F f) {
  for (; b != e; ++b) *b = invoke(f);
  return b;
}
template <class R, class F> requires (__ftl_rng<R> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && __ftl_gen<F, __ftl_it_t<R>>)
__ranges_borrowed_iterator_t<R> __ranges_generate(R&& r, F f) { return __ranges_generate(begin(r), end(r), f); }
template <class O, class F> requires (input_or_output_iterator<O> && __ftl_gen<F, O>) O __ranges_generate_n(O o, iter_difference_t<O> n, F f) {
  for (; n > 0; --n, (void)++o) *o = invoke(f);
  return o;
}
template <class I, class S, class O, class T, class U, class P = identity>
  requires (__ftl_in_it<I, S> && output_iterator<O, const U&> && __ftl_icopy<I, O> && __ftl_ieq<I, P, T>)
__ranges_in_out_result<I, O> __ranges_replace_copy(I b, S e, O o, const T& a, const U& v, P p = {}) {
  for (; b != e; ++b, (void)++o) {
    if (invoke(p, *b) == a) *o = v;
    else *o = *b;
  }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class T, class U, class P = identity>
  requires (__ftl_in_rng<R> && output_iterator<O, const U&> && __ftl_icopy<__ftl_it_t<R>, O> && __ftl_ieq<__ftl_it_t<R>, P, T>)
auto __ranges_replace_copy(R&& r, O o, const T& a, const U& v, P p = {}) { return __ftl_dng<R>([&] { return __ranges_replace_copy(begin(r), end(r), static_cast<O&&>(o), a, v, p); }); }
template <class I, class S, class O, class F, class U, class P = identity>
  requires (__ftl_in_it<I, S> && output_iterator<O, const U&> && __ftl_icopy<I, O> && __ftl_ipred<F, I, P>)
__ranges_in_out_result<I, O> __ranges_replace_copy_if(I b, S e, O o, F f, const U& v, P p = {}) {
  for (; b != e; ++b, (void)++o) {
    if (invoke(f, invoke(p, *b))) *o = v;
    else *o = *b;
  }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class F, class U, class P = identity>
  requires (__ftl_in_rng<R> && output_iterator<O, const U&> && __ftl_icopy<__ftl_it_t<R>, O> && __ftl_ipred<F, __ftl_it_t<R>, P>)
auto __ranges_replace_copy_if(R&& r, O o, F f, const U& v, P p = {}) { return __ftl_dng<R>([&] { return __ranges_replace_copy_if(begin(r), end(r), static_cast<O&&>(o), f, v, p); }); }
template <class I, class S, class T, class U, class P = identity>
  requires (__ftl_in_it<I, S> && indirectly_writable<I, const U&> && __ftl_ieq<I, P, T>)
I __ranges_replace(I b, S e, const T& a, const U& v, P p = {}) {
  for (; b != e; ++b)
    if (invoke(p, *b) == a) *b = v;
  return b;
}
template <class R, class T, class U, class P = identity>
  requires (__ftl_in_rng<R> && indirectly_writable<__ftl_it_t<R>, const U&> && __ftl_ieq<__ftl_it_t<R>, P, T>)
__ranges_borrowed_iterator_t<R> __ranges_replace(R&& r, const T& a, const U& v, P p = {}) { return __ranges_replace(begin(r), end(r), a, v, p); }
template <class I, class S, class F, class U, class P = identity>
  requires (__ftl_in_it<I, S> && indirectly_writable<I, const U&> && __ftl_ipred<F, I, P>)
I __ranges_replace_if(I b, S e, F f, const U& v, P p = {}) {
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) *b = v;
  return b;
}
template <class R, class F, class U, class P = identity>
  requires (__ftl_in_rng<R> && indirectly_writable<__ftl_it_t<R>, const U&> && __ftl_ipred<F, __ftl_it_t<R>, P>)
__ranges_borrowed_iterator_t<R> __ranges_replace_if(R&& r, F f, const U& v, P p = {}) { return __ranges_replace_if(begin(r), end(r), f, v, p); }
template <class I, class S, class F, class P = identity> auto __ranges_remove_if(I b, S e, F f, P p = {}) requires (permutable<I> && sentinel_for<S, I> && __ftl_ipred<F, I, P>) {
  b = __ranges_find_if(b, e, f, p);
  I o = b;
  if (!(b == e))
    for (++b; b != e; ++b)
      if (!invoke(f, invoke(p, *b))) {
        *o = __ftl_imove(b);
        ++o;
      }
  return __ftl_mk_sub(o, b);
}
template <class R, class F, class P = identity> auto __ranges_remove_if(R&& r, F f, P p = {}) requires (__ftl_rng<R> && permutable<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && __ftl_ipred<F, __ftl_it_t<R>, P>) { return __ftl_dng<R>([&] { return __ranges_remove_if(begin(r), end(r), f, p); }); }
template <class I, class S, class T, class P = identity> auto __ranges_remove(I b, S e, const T& v, P p = {}) requires (permutable<I> && sentinel_for<S, I> && __ftl_ieq<I, P, T>) {
  b = __ranges_find(b, e, v, p);
  I o = b;
  if (!(b == e))
    for (++b; b != e; ++b)
      if (!(invoke(p, *b) == v)) {
        *o = __ftl_imove(b);
        ++o;
      }
  return __ftl_mk_sub(o, b);
}
template <class R, class T, class P = identity> auto __ranges_remove(R&& r, const T& v, P p = {}) requires (__ftl_rng<R> && permutable<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && __ftl_ieq<__ftl_it_t<R>, P, T>) { return __ftl_dng<R>([&] { return __ranges_remove(begin(r), end(r), v, p); }); }
template <class I, class S, class F = __ranges_equal_to, class P = identity> auto __ranges_unique(I b, S e, F f = {}, P p = {}) requires (permutable<I> && sentinel_for<S, I> && __ftl_ibpred<F, I, P, I, P>) {
  if (b == e) return __ftl_mk_sub(b, b);
  I o = b;
  I i = b;
  for (++i; i != e; ++i)
    if (!invoke(f, invoke(p, *o), invoke(p, *i))) {
      ++o;
      if (!(o == i)) *o = __ftl_imove(i);
    }
  ++o;
  return __ftl_mk_sub(o, i);
}
template <class R, class F = __ranges_equal_to, class P = identity> auto __ranges_unique(R&& r, F f = {}, P p = {}) requires (__ftl_rng<R> && permutable<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && __ftl_ibpred<F, __ftl_it_t<R>, P, __ftl_it_t<R>, P>) { return __ftl_dng<R>([&] { return __ranges_unique(begin(r), end(r), f, p); }); }
template <class I, class S> I __ranges_reverse(I b, S e) requires (bidirectional_iterator<I> && sentinel_for<S, I> && permutable<I>) {
  I last = __ftl_last(b, e);
  if constexpr (__ftl_direct_v<I> && (is_pointer_v<I> || is_arithmetic_v<__ftl_elem_t<I>>)) std::reverse(__ftl_raw_it(b), __ftl_raw_it(last));
  else for (I l = last; b != l && b != --l; ++b) __ftl_iswap(b, l);
  return last;
}
template <class R> __ranges_borrowed_iterator_t<R> __ranges_reverse(R&& r) requires (__ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && permutable<__ftl_it_t<R>>) { return __ranges_reverse(begin(r), end(r)); }
template <class I, class S> requires(permutable<I> && sentinel_for<S, I>) auto __ranges_rotate(I b, I mid, S e) {
  I last = __ftl_last(mid, e);
  return __ftl_mk_sub(std::rotate(b, mid, last), last);
}
template <class R> requires(__ftl_rng<R> && permutable<__ftl_it_t<R>>) auto __ranges_rotate(R&& r, __ftl_it_t<R> mid) {
  return __ftl_dng<R>([&] { return __ranges_rotate(begin(r), mid, end(r)); });
}
template <class I> auto __ranges_shift_left(I b, I e, long n) requires (!__ftl_rng<I>) { return __ftl_mk_sub(b, shift_left(b, e, n)); }
template <class R> auto __ranges_shift_left(R&& r, long n) requires __ftl_rng<R> { return __ftl_dng<R>([&] { return __ranges_shift_left(begin(r), end(r), n); }); }
template <class I> auto __ranges_shift_right(I b, I e, long n) requires (!__ftl_rng<I>) { return __ftl_mk_sub(shift_right(b, e, n), e); }
template <class R> auto __ranges_shift_right(R&& r, long n) requires __ftl_rng<R> { return __ftl_dng<R>([&] { return __ranges_shift_right(begin(r), end(r), n); }); }
template <class I, class S, class G> requires(!__ftl_rng<I> && random_access_iterator<I> && permutable<I> && sentinel_for<S, I> && uniform_random_bit_generator<remove_reference_t<G>>)
I __ranges_shuffle(I b, S s, G&& g) {
  I e = __ranges_next(b, s);
  shuffle(b, e, g);
  return e;
}
template <class R, class G> requires(__ftl_rng<R> && random_access_iterator<__ftl_it_t<R>> && permutable<__ftl_it_t<R>> && uniform_random_bit_generator<remove_reference_t<G>>)
auto __ranges_shuffle(R&& r, G&& g) { return __ftl_dng<R>([&] { return __ranges_shuffle(begin(r), end(r), g); }); }
template <class I1, class S1, class I2, class S2> requires (!__ftl_rng<I1> && sentinel_for<S1, I1> && sentinel_for<S2, I2> && indirectly_swappable<I1, I2>) auto __ranges_swap_ranges(I1 i, S1 ie, I2 j, S2 je) {
  for (; i != ie && j != je; ++i, (void)++j) __ranges_iter_swap(i, j);
  return __ranges_in_in_result<I1, I2>{static_cast<I1&&>(i), static_cast<I2&&>(j)};
}
template <class R, class O> requires(__ftl_rng<R> && indirectly_swappable<__ftl_it_t<R>, __ftl_it_t<O>>) auto __ranges_swap_ranges(R&& a, O&& b) { return __ftl_dng<R, O>([&] { return __ranges_swap_ranges(begin(a), end(a), begin(b), end(b)); }); }
template <class I, class S, class F, class P> concept __ftl_part_it =
    !__ftl_rng<I> && permutable<I> && sentinel_for<S, I> && __ftl_ipred<F, I, P>;
template <class R, class F, class P> concept __ftl_part_rng =
    __ftl_rng<R> && __ftl_part_it<decltype(begin(declval<R&>())), decltype(end(declval<R&>())), F, P>;
template <class I, class S, class F, class P = identity> requires __ftl_part_it<I, S, F, P> auto __ranges_partition(I b, S s, F f, P p = {}) {
  I e = __ftl_last(b, s);
  I m = std::partition(b, e, __ftl_mk_ppred(f, p));
  return __ftl_mk_sub(m, e);
}
template <class R, class F, class P = identity> requires __ftl_part_rng<R, F, P> auto __ranges_partition(R&& r, F f, P p = {}) { return __ftl_dng<R>([&] { return __ranges_partition(begin(r), end(r), f, p); }); }
template <class I, class S, class F, class P = identity> requires(__ftl_part_it<I, S, F, P> && bidirectional_iterator<I>)
auto __ranges_stable_partition(I b, S s, F f, P p = {}) {
  I e = __ftl_last(b, s);
  I m = stable_partition(b, e, __ftl_mk_ppred(f, p));
  return __ftl_mk_sub(m, e);
}
template <class R, class F, class P> concept __ftl_spart_rng = __ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>>
    && __ftl_part_it<__ftl_it_t<R>, __ftl_se_t<R>, F, P>;
template <class R, class F, class P = identity> requires __ftl_spart_rng<R, F, P>
auto __ranges_stable_partition(R&& r, F f, P p = {}) {
  auto b = begin(r);
  auto e = __ftl_last(b, end(r));
  auto m = stable_partition(b, e, __ftl_mk_ppred(f, p));
  return __ftl_dng<R>([&] { return __ftl_mk_sub(m, e); });
}
template <class I, class S, class F, class P = identity> requires (__ftl_in_it<I, S> && __ftl_ipred<F, I, P>)
bool __ranges_is_partitioned(I b, S e, F f, P p = {}) {
  for (; b != e; ++b)
    if (!invoke(f, invoke(p, *b))) break;
  if (b == e) return true;
  for (++b; b != e; ++b)
    if (invoke(f, invoke(p, *b))) return false;
  return true;
}
template <class R, class F, class P = identity> requires (__ftl_in_rng<R> && __ftl_ipred<F, __ftl_it_t<R>, P>)
bool __ranges_is_partitioned(R&& r, F f, P p = {}) {
  return __ranges_is_partitioned(begin(r), end(r), f, p);
}
template <class R, class F, class P = identity> auto __ranges_partition_point(R&& r, F f, P p = {})
  requires(__ftl_rng<R> && forward_iterator<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>>
           && __ftl_ipred<F, __ftl_it_t<R>, P>) {
  return __ftl_dng<R>([&] { return __ranges_partition_point(begin(r), __ftl_sized_end(r), f, p); });
}
template <class I1, class S1, class I2, class S2, class C, class P1, class P2> concept __ftl_ord2_it = __ftl_in_it<I1, S1>
    && __ftl_in_it<I2, S2> && indirect_strict_weak_order<C, __ftl_pj<I1, P1>, __ftl_pj<I2, P2>>;
template <class I1, class S1, class I2, class S2, class O, class C, class P1, class P2> concept __ftl_merge_it =
    __ftl_ord2_it<I1, S1, I2, S2, C, P1, P2> && weakly_incrementable<O> && __ftl_icopy<I1, O> && __ftl_icopy<I2, O>;
template <class R1, class R2, class C, class P1, class P2> concept __ftl_ord2_rng = __ftl_rng<R1> && __ftl_rng<R2>
    && __ftl_ord2_it<__ftl_it_t<R1>, __ftl_se_t<R1>, __ftl_it_t<R2>, __ftl_se_t<R2>, C, P1, P2>;
template <class R1, class R2, class O, class C, class P1, class P2> concept __ftl_merge_rng = __ftl_rng<R1> && __ftl_rng<R2>
    && __ftl_merge_it<__ftl_it_t<R1>, __ftl_se_t<R1>, __ftl_it_t<R2>, __ftl_se_t<R2>, O, C, P1, P2>;
template <class I1, class S1, class I2, class S2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_merge(I1 i, S1 ie, I2 j, S2 je, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_it<I1, S1, I2, S2, O, C, P1, P2> {
  while (i != ie && j != je) {
    if (invoke(c, invoke(p2, *j), invoke(p1, *i))) { *o = *j; ++j; }
    else { *o = *i; ++i; }
    ++o;
  }
  for (; i != ie; ++i, (void)++o) *o = *i;
  for (; j != je; ++j, (void)++o) *o = *j;
  return __ranges_in_in_out_result<I1, I2, O>{static_cast<I1&&>(i), static_cast<I2&&>(j), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_merge(R1&& a, R2&& b, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_rng<R1, R2, O, C, P1, P2> {
  return __ftl_dng<R1, R2>([&] { return __ranges_merge(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), c, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class C = __ranges_less, class P1 = identity, class P2 = identity> bool __ranges_includes(I1 i, S1 ie, I2 j, S2 je, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_ord2_it<I1, S1, I2, S2, C, P1, P2> {
  for (; j != je; ++i) {
    if (i == ie || invoke(c, invoke(p2, *j), invoke(p1, *i))) return false;
    if (!invoke(c, invoke(p1, *i), invoke(p2, *j))) ++j;
  }
  return true;
}
template <class R1, class R2, class C = __ranges_less, class P1 = identity, class P2 = identity> bool __ranges_includes(R1&& a, R2&& b, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_ord2_rng<R1, R2, C, P1, P2> {
  return __ranges_includes(begin(a), end(a), begin(b), end(b), c, p1, p2);
}
template <class I1, class S1, class I2, class S2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_union(I1 i, S1 ie, I2 j, S2 je, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_it<I1, S1, I2, S2, O, C, P1, P2> {
  while (i != ie && j != je) {
    if (invoke(c, invoke(p1, *i), invoke(p2, *j))) { *o = *i; ++i; }
    else if (invoke(c, invoke(p2, *j), invoke(p1, *i))) { *o = *j; ++j; }
    else { *o = *i; ++i; ++j; }
    ++o;
  }
  for (; i != ie; ++i, (void)++o) *o = *i;
  for (; j != je; ++j, (void)++o) *o = *j;
  return __ranges_in_in_out_result<I1, I2, O>{static_cast<I1&&>(i), static_cast<I2&&>(j), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_union(R1&& a, R2&& b, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_rng<R1, R2, O, C, P1, P2> {
  return __ftl_dng<R1, R2>([&] { return __ranges_set_union(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), c, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_intersection(I1 i, S1 ie, I2 j, S2 je, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_it<I1, S1, I2, S2, O, C, P1, P2> {
  while (i != ie && j != je) {
    if (invoke(c, invoke(p1, *i), invoke(p2, *j))) ++i;
    else if (invoke(c, invoke(p2, *j), invoke(p1, *i))) ++j;
    else { *o = *i; ++o; ++i; ++j; }
  }
  i = __ftl_last(static_cast<I1&&>(i), ie);
  j = __ftl_last(static_cast<I2&&>(j), je);
  return __ranges_in_in_out_result<I1, I2, O>{static_cast<I1&&>(i), static_cast<I2&&>(j), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_intersection(R1&& a, R2&& b, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_rng<R1, R2, O, C, P1, P2> {
  return __ftl_dng<R1, R2>([&] { return __ranges_set_intersection(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), c, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_difference(I1 i, S1 ie, I2 j, S2 je, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_it<I1, S1, I2, S2, O, C, P1, P2> {
  while (i != ie && j != je) {
    if (invoke(c, invoke(p1, *i), invoke(p2, *j))) { *o = *i; ++o; ++i; }
    else if (invoke(c, invoke(p2, *j), invoke(p1, *i))) ++j;
    else { ++i; ++j; }
  }
  for (; i != ie; ++i, (void)++o) *o = *i;
  return __ranges_in_out_result<I1, O>{static_cast<I1&&>(i), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_difference(R1&& a, R2&& b, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_rng<R1, R2, O, C, P1, P2> {
  return __ftl_dng<R1>([&] { return __ranges_set_difference(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), c, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_symmetric_difference(I1 i, S1 ie, I2 j, S2 je, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_it<I1, S1, I2, S2, O, C, P1, P2> {
  while (i != ie && j != je) {
    if (invoke(c, invoke(p1, *i), invoke(p2, *j))) { *o = *i; ++o; ++i; }
    else if (invoke(c, invoke(p2, *j), invoke(p1, *i))) { *o = *j; ++o; ++j; }
    else { ++i; ++j; }
  }
  for (; i != ie; ++i, (void)++o) *o = *i;
  for (; j != je; ++j, (void)++o) *o = *j;
  return __ranges_in_in_out_result<I1, I2, O>{static_cast<I1&&>(i), static_cast<I2&&>(j), static_cast<O&&>(o)};
}
template <class R1, class R2, class O, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_set_symmetric_difference(R1&& a, R2&& b, O o, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires __ftl_merge_rng<R1, R2, O, C, P1, P2> {
  return __ftl_dng<R1, R2>([&] { return __ranges_set_symmetric_difference(begin(a), end(a), begin(b), end(b), static_cast<O&&>(o), c, p1, p2); });
}
template <class I1, class S1, class I2, class S2, class C, class P1, class P2> concept __ftl_psc_it = __ftl_in_it<I1, S1>
    && random_access_iterator<I2> && sentinel_for<S2, I2> && __ftl_icopy<I1, I2> && sortable<I2, C, P2> && __ftl_ibpred<C, I1, P1, I2, P2>;
template <class I1, class S1, class I2, class S2, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_partial_sort_copy(I1 i, S1 ie, I2 rb, S2 re, C c = {}, P1 p1 = {}, P2 p2 = {}) requires __ftl_psc_it<I1, S1, I2, S2, C, P1, P2> {
  I2 rl = rb;
  for (; i != ie && rl != re; ++i, (void)++rl) *rl = *i;
  if (rl == rb) return __ranges_in_out_result<I1, I2>{__ftl_last(static_cast<I1&&>(i), ie), static_cast<I2&&>(rl)};
  auto hc = __ftl_mk_pcmp(c, p2);
  std::make_heap(rb, rl, hc);
  for (; i != ie; ++i)
    if (invoke(c, invoke(p1, *i), invoke(p2, *rb))) {
      std::pop_heap(rb, rl, hc);
      *(rl - 1) = *i;
      std::push_heap(rb, rl, hc);
    }
  std::sort_heap(rb, rl, hc);
  return __ftl_mk_io(i, rl);
}
template <class R1, class R2, class C = __ranges_less, class P1 = identity, class P2 = identity> auto __ranges_partial_sort_copy(R1&& a, R2&& r, C c = {}, P1 p1 = {}, P2 p2 = {})
  requires (__ftl_rng<R1> && __ftl_rng<R2> && __ftl_psc_it<__ftl_it_t<R1>, decltype(end(declval<R1&>())), __ftl_it_t<R2>, decltype(end(declval<R2&>())), C, P1, P2>) {
  return __ftl_dng<R1, R2>([&] { return __ranges_partial_sort_copy(begin(a), end(a), begin(r), end(r), c, p1, p2); });
}
template <class I, class S, class C, class P> concept __ftl_perm_it =
    !__ftl_rng<I> && bidirectional_iterator<I> && sentinel_for<S, I> && sortable<I, C, P>;
template <class R, class C, class P> concept __ftl_perm_rng = __ftl_rng<R>
    && __ftl_perm_it<__ftl_it_t<R>, __ftl_se_t<R>, C, P>;
//@expand
#define __FTL_RANGES_PERM(op)                                                                                        \
template <class I, class S, class C = __ranges_less, class P = identity> requires __ftl_perm_it<I, S, C, P>         \
__ranges_in_found_result<I> __ranges_##op(I b, S s, C c = {}, P p = {}) {                                           \
  I e = __ftl_last(b, s);                                                                                            \
  bool f = op(b, e, __ftl_mk_pcmp(c, p));                                                                            \
  return {e, f};                                                                                                     \
}                                                                                                                    \
template <class R, class C = __ranges_less, class P = identity> requires __ftl_perm_rng<R, C, P>                    \
__ranges_in_found_result<__ranges_borrowed_iterator_t<R>> __ranges_##op(R&& r, C c = {}, P p = {}) {                \
  return __ranges_##op(begin(r), end(r), c, p);                                                                      \
}
__FTL_RANGES_PERM(next_permutation)
__FTL_RANGES_PERM(prev_permutation)
#define __FTL_RANGES_HEAP(op)                                                                                  \
  template <class I, class S, class C = __ranges_less, class P = identity> requires __ftl_sort_it<I, S, C, P>  \
  I __ranges_##op(I b, S s, C c = {}, P p = {}) {                                                             \
    I e = __ftl_last(b, s);                                                                                  \
    op(b, e, __ftl_mk_pcmp(c, p));                                                                             \
    return e;                                                                                                  \
  }                                                                                                            \
  template <class R, class C = __ranges_less, class P = identity> requires __ftl_sort_rng<R, C, P>            \
  __ranges_borrowed_iterator_t<R> __ranges_##op(R&& r, C c = {}, P p = {}) {                                   \
    return __ranges_##op(begin(r), end(r), c, p);                                                              \
  }
__FTL_RANGES_HEAP(push_heap)
__FTL_RANGES_HEAP(pop_heap)
__FTL_RANGES_HEAP(make_heap)
__FTL_RANGES_HEAP(sort_heap)
#undef __FTL_RANGES_HEAP
template <class I, class S, class C, class P> concept __ftl_heap_test_it = !__ftl_rng<I> && random_access_iterator<I>
    && sentinel_for<S, I> && copy_constructible<C> && __ftl_sort_cmp_ok<I, C, P>();
template <class R, class C, class P> concept __ftl_heap_test_rng = __ftl_rng<R>
    && __ftl_heap_test_it<__ftl_it_t<R>, __ftl_se_t<R>, C, P>;
template <class I, class S, class C = __ranges_less, class P = identity> requires __ftl_heap_test_it<I, S, C, P>
I __ranges_is_heap_until(I b, S s, C c = {}, P p = {}) { return is_heap_until(b, __ftl_last(b, s), __ftl_mk_pcmp(c, p)); }
template <class I, class S, class C = __ranges_less, class P = identity> requires __ftl_heap_test_it<I, S, C, P>
bool __ranges_is_heap(I b, S s, C c = {}, P p = {}) { I e = __ftl_last(b, s); return is_heap_until(b, e, __ftl_mk_pcmp(c, p)) == e; }
template <class R, class C = __ranges_less, class P = identity> requires __ftl_heap_test_rng<R, C, P>
__ranges_borrowed_iterator_t<R> __ranges_is_heap_until(R&& r, C c = {}, P p = {}) { return __ranges_is_heap_until(begin(r), end(r), c, p); }
template <class R, class C = __ranges_less, class P = identity> requires __ftl_heap_test_rng<R, C, P>
bool __ranges_is_heap(R&& r, C c = {}, P p = {}) { return __ranges_is_heap(begin(r), end(r), c, p); }
template <class I, class S, class O, class T, class P = identity> requires (__ftl_copy_it<I, S, O> && __ftl_ieq<I, P, T>)
__ranges_in_out_result<I, O> __ranges_remove_copy(I b, S e, O o, const T& v, P p = {}) {
  for (; b != e; ++b)
    if (!(invoke(p, *b) == v)) { *o = *b; ++o; }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class T, class P = identity> requires (__ftl_copy_rng<R, O> && __ftl_ieq<__ftl_it_t<R>, P, T>)
auto __ranges_remove_copy(R&& r, O o, const T& v, P p = {}) { return __ftl_dng<R>([&] { return __ranges_remove_copy(begin(r), end(r), static_cast<O&&>(o), v, p); }); }
template <class I, class S, class O, class F, class P = identity> requires (__ftl_copy_it<I, S, O> && __ftl_ipred<F, I, P>)
__ranges_in_out_result<I, O> __ranges_remove_copy_if(I b, S e, O o, F f, P p = {}) {
  for (; b != e; ++b)
    if (!invoke(f, invoke(p, *b))) { *o = *b; ++o; }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class F, class P = identity> requires (__ftl_copy_rng<R, O> && __ftl_ipred<F, __ftl_it_t<R>, P>)
auto __ranges_remove_copy_if(R&& r, O o, F f, P p = {}) { return __ftl_dng<R>([&] { return __ranges_remove_copy_if(begin(r), end(r), static_cast<O&&>(o), f, p); }); }
template <class I, class S, class O> requires (__ftl_fw_it<I, S> && weakly_incrementable<O> && __ftl_icopy<I, O>)
__ranges_in_out_result<I, O> __ranges_rotate_copy(I b, I mid, S e, O o) {
  auto t = __ranges_copy(mid, e, static_cast<O&&>(o));
  return {static_cast<I&&>(t.in), __ranges_copy(b, mid, static_cast<O&&>(t.out)).out};
}
template <class R, class O> requires (__ftl_fw_rng<R> && weakly_incrementable<O> && __ftl_icopy<__ftl_it_t<R>, O>)
auto __ranges_rotate_copy(R&& r, __ftl_it_t<R> mid, O o) { return __ftl_dng<R>([&] { return __ranges_rotate_copy(begin(r), mid, end(r), static_cast<O&&>(o)); }); }
template <class I, class S, class O, class F = __ranges_equal_to, class P = identity>
  requires (__ftl_copy_it<I, S, O> && __ftl_ibpred<F, I, P, I, P>
            && (forward_iterator<I> || (input_iterator<O> && requires { requires same_as<iter_value_t<I>, iter_value_t<O>>; })
                || indirectly_copyable_storable<I, O>))
__ranges_in_out_result<I, O> __ranges_unique_copy(I b, S e, O o, F f = {}, P p = {}) {
  if (b == e) return __ftl_mk_io(b, o);
  if constexpr (forward_iterator<I>) {
    I last = b;
    *o = *b;
    ++o;
    for (++b; b != e; ++b)
      if (!invoke(f, invoke(p, *last), invoke(p, *b))) { *o = *b; ++o; last = b; }
  } else if constexpr (input_iterator<O> && requires { requires same_as<iter_value_t<I>, iter_value_t<O>>; }) {
    *o = *b;
    for (++b; b != e; ++b)
      if (!invoke(f, invoke(p, *o), invoke(p, *b))) *++o = *b;
    ++o;
  } else {
    iter_value_t<I> last = *b;
    *o = last;
    ++o;
    for (++b; b != e; ++b)
      if (!invoke(f, invoke(p, last), invoke(p, *b))) { last = *b; *o = last; ++o; }
  }
  return __ftl_mk_io(b, o);
}
template <class R, class O, class F = __ranges_equal_to, class P = identity>
  requires (__ftl_copy_rng<R, O> && __ftl_ibpred<F, __ftl_it_t<R>, P, __ftl_it_t<R>, P>)
auto __ranges_unique_copy(R&& r, O o, F f = {}, P p = {}) { return __ftl_dng<R>([&] { return __ranges_unique_copy(begin(r), end(r), static_cast<O&&>(o), f, p); }); }
template <class I, class S, class O1, class O2, class F, class P = identity>
  requires (__ftl_in_it<I, S> && weakly_incrementable<O1> && weakly_incrementable<O2> && __ftl_icopy<I, O1> && __ftl_icopy<I, O2>
            && __ftl_ipred<F, I, P>)
__ranges_in_out_out_result<I, O1, O2> __ranges_partition_copy(I b, S e, O1 t, O2 u, F f, P p = {}) {
  for (; b != e; ++b)
    if (invoke(f, invoke(p, *b))) { *t = *b; ++t; } else { *u = *b; ++u; }
  return {static_cast<I&&>(b), static_cast<O1&&>(t), static_cast<O2&&>(u)};
}
template <class R, class O1, class O2, class F, class P = identity>
  requires (__ftl_in_rng<R> && weakly_incrementable<O1> && weakly_incrementable<O2> && __ftl_icopy<__ftl_it_t<R>, O1>
            && __ftl_icopy<__ftl_it_t<R>, O2> && __ftl_ipred<F, __ftl_it_t<R>, P>)
auto __ranges_partition_copy(R&& r, O1 t, O2 u, F f, P p = {}) {
  return __ftl_dng<R>([&] { return __ranges_partition_copy(begin(r), end(r), static_cast<O1&&>(t), static_cast<O2&&>(u), f, p); });
}
template <class I, class S, class C = __ranges_less, class P = identity>
  requires (bidirectional_iterator<I> && sentinel_for<S, I> && sortable<I, C, P>)
I __ranges_inplace_merge(I b, I mid, S e, C c = {}, P p = {}) {
  I last = __ftl_last(b, e);
  std::inplace_merge(b, mid, last, __ftl_mk_pcmp(c, p));
  return last;
}
template <class R, class C = __ranges_less, class P = identity>
  requires (__ftl_rng<R> && bidirectional_iterator<__ftl_it_t<R>> && sentinel_for<__ftl_se_t<R>, __ftl_it_t<R>> && sortable<__ftl_it_t<R>, C, P>)
__ranges_borrowed_iterator_t<R> __ranges_inplace_merge(R&& r, __ftl_it_t<R> mid, C c = {}, P p = {}) {
  return __ranges_inplace_merge(begin(r), mid, end(r), c, p);
}
template <class I, class S, class T, class F = __ranges_equal_to, class P = identity>
__ranges_subrange<I> __ranges_search_n(I b, S e, iter_difference_t<I> n, const T& v, F f = {}, P p = {})
  requires (__ftl_fw_it<I, S> && __ftl_ibpred<F, I, P, const T*, identity>)
{
  if (n <= 0) return __ftl_mk_sub(b, b);
  for (; b != e; ++b) {
    if (!invoke(f, invoke(p, *b), v)) continue;
    I s = b;
    long k = 1;
    for (++b; k < n && b != e && invoke(f, invoke(p, *b), v); ++b) ++k;
    if (k == n) return __ftl_mk_sub(s, b);
    if (b == e) break;
  }
  return __ftl_mk_sub(b, b);
}
template <class R, class T, class F = __ranges_equal_to, class P = identity>
auto __ranges_search_n(R&& r, long n, const T& v, F f = {}, P p = {})
  requires (__ftl_fw_rng<R> && __ftl_ibpred<F, __ftl_it_t<R>, P, const T*, identity>)
{
  return __ftl_dng<R>([&] { return __ranges_search_n(begin(r), end(r), n, v, f, p); });
}
template <class F, class T, class I, class U> concept __ftl_lfold_impl = movable<T> && movable<U> && convertible_to<T, U>
    && invocable<F&, U, iter_reference_t<I>> && assignable_from<U&, invoke_result_t<F&, U, iter_reference_t<I>>>;
template <class F, class T, class I> concept __ftl_lfold = copy_constructible<F> && indirectly_readable<I>
    && invocable<F&, T, iter_reference_t<I>>
    && convertible_to<invoke_result_t<F&, T, iter_reference_t<I>>, decay_t<invoke_result_t<F&, T, iter_reference_t<I>>>>
    && __ftl_lfold_impl<F, T, I, decay_t<invoke_result_t<F&, T, iter_reference_t<I>>>>;
template <class F> struct __ftl_flipped {
  template <class T, class U> invoke_result_t<F&, U, T> operator()(T&&, U&&);
};
template <class F, class T, class I> concept __ftl_rfold = __ftl_lfold<__ftl_flipped<F>, T, I>;
template <class R> using __ftl_rit = decltype(begin(declval<R&>()));
template <class I, class S, class T, class F> auto __ftl_fold_left_wi(I first, S last, T init, F& f) {
  using U = decay_t<decltype(invoke(f, static_cast<T&&>(init), *first))>;
  using Ret = __ranges_in_value_result<I, U>;
  if (first == last) return Ret{static_cast<I&&>(first), U(static_cast<T&&>(init))};
  U accum = invoke(f, static_cast<T&&>(init), *first);
  for (++first; first != last; ++first) accum = invoke(f, static_cast<U&&>(accum), *first);
  return Ret{static_cast<I&&>(first), static_cast<U&&>(accum)};
}
template <class I, class S, class F> auto __ftl_fold_left_first_wi(I first, S last, F& f) {
  using V = iter_value_t<I>;
  using U = decay_t<decltype(invoke(f, declval<V>(), *first))>;
  using Ret = __ranges_in_value_result<I, optional<U>>;
  if (first == last) return Ret{static_cast<I&&>(first), optional<U>()};
  optional<U> init(in_place, *first);
  for (++first; first != last; ++first) *init = invoke(f, static_cast<U&&>(*init), *first);
  return Ret{static_cast<I&&>(first), static_cast<optional<U>&&>(init)};
}
template <class I, class S, class T, class F> auto __ftl_fold_right(I first, S last, T& init, F& f) {
  using U = decay_t<decltype(invoke(f, *first, static_cast<T&&>(init)))>;
  if (first == last) return U(static_cast<T&&>(init));
  I tail = first;
  if constexpr (is_same_v<I, S>) tail = last;
  else
    while (tail != last) ++tail;
  U accum = invoke(f, *--tail, static_cast<T&&>(init));
  while (first != tail) accum = invoke(f, *--tail, static_cast<U&&>(accum));
  return accum;
}
template <class I, class S, class T, class F> auto __ranges_fold_left_with_iter(I b, S e, T init, F f) requires (!__ftl_rng<I> && input_iterator<I> && sentinel_for<S, I> && __ftl_lfold<F, T, I>) {
  return __ftl_fold_left_wi(static_cast<I&&>(b), e, static_cast<T&&>(init), f);
}
template <class R, class T, class F> auto __ranges_fold_left_with_iter(R&& r, T init, F f) requires __ftl_rng<R> && input_iterator<__ftl_rit<R>> && __ftl_lfold<F, T, __ftl_rit<R>> {
  return __ftl_dng<R>([&] { return __ftl_fold_left_wi(begin(r), end(r), static_cast<T&&>(init), f); });
}
template <class I, class S, class T, class F> auto __ranges_fold_left(I b, S e, T init, F f) requires (!__ftl_rng<I> && input_iterator<I> && sentinel_for<S, I> && __ftl_lfold<F, T, I>) {
  auto r = __ranges_fold_left_with_iter(static_cast<I&&>(b), e, static_cast<T&&>(init), f);
  return static_cast<decltype(r.value)&&>(r.value);
}
template <class R, class T, class F> auto __ranges_fold_left(R&& r, T init, F f) requires __ftl_rng<R> && input_iterator<__ftl_rit<R>> && __ftl_lfold<F, T, __ftl_rit<R>> {
  return __ranges_fold_left(begin(r), end(r), static_cast<T&&>(init), f);
}
template <class I, class S, class F> auto __ranges_fold_left_first_with_iter(I b, S e, F f) requires (!__ftl_rng<I> && __ftl_sent<S, I>) {
  return __ftl_fold_left_first_wi(static_cast<I&&>(b), e, f);
}
template <class R, class F> auto __ranges_fold_left_first_with_iter(R&& r, F f) requires __ftl_rng<R> {
  return __ftl_dng<R>([&] { return __ftl_fold_left_first_wi(begin(r), end(r), f); });
}
template <class I, class S, class F> auto __ranges_fold_left_first(I b, S e, F f) requires (!__ftl_rng<I> && __ftl_sent<S, I>) {
  auto r = __ftl_fold_left_first_wi(static_cast<I&&>(b), e, f);
  return static_cast<decltype(r.value)&&>(r.value);
}
template <class R, class F> auto __ranges_fold_left_first(R&& r, F f) requires __ftl_rng<R> {
  return __ranges_fold_left_first(begin(r), end(r), f);
}
template <class I, class S, class T, class F> auto __ranges_fold_right(I b, S e, T init, F f) requires (!__ftl_rng<I> && input_iterator<I> && sentinel_for<S, I> && __ftl_rfold<F, T, I>) {
  return __ftl_fold_right(static_cast<I&&>(b), e, init, f);
}
template <class R, class T, class F> auto __ranges_fold_right(R&& r, T init, F f) requires __ftl_rng<R> && input_iterator<__ftl_rit<R>> && __ftl_rfold<F, T, __ftl_rit<R>> {
  return __ranges_fold_right(begin(r), end(r), static_cast<T&&>(init), f);
}
template <class I, class S, class F> auto __ranges_fold_right_last(I first, S last, F f) requires (!__ftl_rng<I> && __ftl_sent<S, I>) {
  using V = iter_value_t<I>;
  using U = decay_t<decltype(invoke(f, *first, declval<V>()))>;
  if (first == last) return optional<U>();
  I tail = first;
  if constexpr (is_same_v<I, S>) tail = last;
  else
    while (tail != last) ++tail;
  --tail;
  V init(*tail);
  return optional<U>(in_place, __ftl_fold_right(static_cast<I&&>(first), tail, init, f));
}
template <class R, class F> auto __ranges_fold_right_last(R&& r, F f) requires __ftl_rng<R> {
  return __ranges_fold_right_last(begin(r), end(r), f);
}
template <class I, class O, class G> concept __ftl_sample_ok = input_iterator<I> && weakly_incrementable<O> && indirectly_writable<O, iter_reference_t<I>>
    && (forward_iterator<I> || random_access_iterator<O>) && uniform_random_bit_generator<remove_reference_t<G>>;
template <class R, class O, class G> O __ranges_sample(R&& r, O o, long n, G&& g) requires(__ftl_rng<R> && __ftl_sample_ok<decltype(begin(r)), O, G>) { return __ftl_sample(begin(r), end(r), static_cast<O&&>(o), n, g); }
template <class I, class S, class O, class G> O __ranges_sample(I b, S e, O o, long n, G&& g) requires(!__ftl_rng<I> && sentinel_for<S, I> && __ftl_sample_ok<I, O, G>) { return __ftl_sample(b, e, o, n, g); }
template <class O, class S, class T> requires(input_or_output_iterator<O> && sentinel_for<S, O> && weakly_incrementable<T> && indirectly_writable<O, const T&>)
constexpr __ranges_out_value_result<O, T> __ranges_iota(O b, S e, T v) {
  for (; b != e; ++b, (void)++v) *b = as_const(v);
  return {static_cast<O&&>(b), static_cast<T&&>(v)};
}
template <class R, class T> requires __ftl_rng<R> auto __ranges_iota(R&& r, T v) { return __ftl_dng<R>([&] { return __ranges_iota(begin(r), end(r), v); }); }
#define __FTL_RG_OBJ(n)                                                                                                \
  struct __ranges_obj_##n##_t {                                                                                        \
    template <class... A> requires requires(A&&... a) { __ranges_##n(static_cast<A&&>(a)...); }                         \
    decltype(auto) operator()(A&&... a) const noexcept(noexcept(__ranges_##n(declval<A>()...))) {                   \
      return __ranges_##n(static_cast<A&&>(a)...);                                                                     \
    }                                                                                                                  \
  };                                                                                                                   \
  inline constexpr __ranges_obj_##n##_t __ranges_obj_##n{};
__FTL_RG_OBJ(lexicographical_compare) __FTL_RG_OBJ(equal) __FTL_RG_OBJ(is_permutation) __FTL_RG_OBJ(includes)
__FTL_RG_OBJ(all_of) __FTL_RG_OBJ(any_of) __FTL_RG_OBJ(none_of) __FTL_RG_OBJ(count) __FTL_RG_OBJ(count_if)
__FTL_RG_OBJ(find) __FTL_RG_OBJ(find_if) __FTL_RG_OBJ(contains) __FTL_RG_OBJ(is_sorted) __FTL_RG_OBJ(min)
__FTL_RG_OBJ(max) __FTL_RG_OBJ(minmax) __FTL_RG_OBJ(clamp) __FTL_RG_OBJ(min_element) __FTL_RG_OBJ(max_element)
__FTL_RG_OBJ(minmax_element) __FTL_RG_OBJ(sort) __FTL_RG_OBJ(stable_sort) __FTL_RG_OBJ(reverse)
__FTL_RG_OBJ(fold_left) __FTL_RG_OBJ(fold_right) __FTL_RG_OBJ(for_each) __FTL_RG_OBJ(distance) __FTL_RG_OBJ(size)
__FTL_RG_OBJ(ssize) __FTL_RG_OBJ(empty) __FTL_RG_OBJ(begin) __FTL_RG_OBJ(end) __FTL_RG_OBJ(cbegin)
__FTL_RG_OBJ(cend) __FTL_RG_OBJ(rbegin) __FTL_RG_OBJ(rend) __FTL_RG_OBJ(crbegin) __FTL_RG_OBJ(crend) __FTL_RG_OBJ(data)
__FTL_RG_OBJ(cdata) __FTL_RG_OBJ(set_union) __FTL_RG_OBJ(set_intersection) __FTL_RG_OBJ(set_difference)
__FTL_RG_OBJ(set_symmetric_difference) __FTL_RG_OBJ(merge)
__FTL_RG_OBJ(next) __FTL_RG_OBJ(prev) __FTL_RG_OBJ(iter_swap) __FTL_RG_OBJ(iter_move)
//@section memory ranges algorithm numeric functional ?ranges ?views
template <class O> using __ftl_uval = remove_cvref_t<decltype(*declval<O&>())>;
template <class I, class S> requires is_nothrow_destructible_v<__ftl_uval<I>> I __ranges_destroy(I b, S e) { for (; b != e; ++b) std::destroy_at(std::addressof(*b)); return b; }
template <class R> requires __ftl_rng<R> __ranges_borrowed_iterator_t<R> __ranges_destroy(R&& r) { return __ranges_destroy(begin(r), end(r)); }
template <class I, class N> requires is_nothrow_destructible_v<__ftl_uval<I>> I __ranges_destroy_n(I b, N n) { for (; n > 0; ++b, (void)--n) std::destroy_at(std::addressof(*b)); return b; }
template <class T> requires is_nothrow_destructible_v<T> constexpr void __ranges_destroy_at(T* p) { std::destroy_at(p); }
template <class T, class... A> requires(!is_function_v<T> && requires(void* p, A&&... a) { ::new (p) T(static_cast<A&&>(a)...); })
constexpr T* __ranges_construct_at(T* p, A&&... a) { return std::construct_at(p, static_cast<A&&>(a)...); }
#define __FTL_UNINIT(cond, step, make)                                                                                 \
  O s = o;                                                                                                             \
  try {                                                                                                                \
    for (; cond; step) ::new ((void*)std::addressof(*o)) __ftl_uval<O> make;                                          \
  } catch (...) {                                                                                                      \
    __ranges_destroy(s, o);                                                                                            \
    throw;                                                                                                             \
  }
template <class I, class S, class O, class S2> requires (!__ftl_rng<I> && constructible_from<__ftl_uval<O>, decltype(*declval<I&>())>) auto __ranges_uninitialized_copy(I i, S e, O o, S2 oe) {
  __FTL_UNINIT(i != e && o != oe, (++i, (void)++o), (*i))
  return __ranges_in_out_result<I, O>{static_cast<I&&>(i), static_cast<O&&>(o)};
}
template <class R, class R2> requires __ftl_rng<R> && __ftl_rng<R2>
auto __ranges_uninitialized_copy(R&& r, R2&& r2) -> __ranges_in_out_result<__ranges_borrowed_iterator_t<R>, __ranges_borrowed_iterator_t<R2>> {
  auto x = __ranges_uninitialized_copy(begin(r), end(r), begin(r2), end(r2));
  return {static_cast<decltype(x.in)&&>(x.in), static_cast<decltype(x.out)&&>(x.out)};
}
template <class I, class N, class O, class S2> requires constructible_from<__ftl_uval<O>, decltype(*declval<I&>())> auto __ranges_uninitialized_copy_n(I i, N n, O o, S2 oe) {
  __FTL_UNINIT(n > 0 && o != oe, (++i, (void)++o, (void)--n), (*i))
  return __ranges_in_out_result<I, O>{static_cast<I&&>(i), static_cast<O&&>(o)};
}
template <class I, class S, class O, class S2> requires (!__ftl_rng<I> && constructible_from<__ftl_uval<O>, decltype(__ranges_iter_move(declval<I&>()))>) auto __ranges_uninitialized_move(I i, S e, O o, S2 oe) {
  __FTL_UNINIT(i != e && o != oe, (++i, (void)++o), (__ranges_iter_move(i)))
  return __ranges_in_out_result<I, O>{static_cast<I&&>(i), static_cast<O&&>(o)};
}
template <class R, class R2> requires __ftl_rng<R> && __ftl_rng<R2>
auto __ranges_uninitialized_move(R&& r, R2&& r2) -> __ranges_in_out_result<__ranges_borrowed_iterator_t<R>, __ranges_borrowed_iterator_t<R2>> {
  auto x = __ranges_uninitialized_move(begin(r), end(r), begin(r2), end(r2));
  return {static_cast<decltype(x.in)&&>(x.in), static_cast<decltype(x.out)&&>(x.out)};
}
template <class I, class N, class O, class S2> requires constructible_from<__ftl_uval<O>, decltype(__ranges_iter_move(declval<I&>()))> auto __ranges_uninitialized_move_n(I i, N n, O o, S2 oe) {
  __FTL_UNINIT(n > 0 && o != oe, (++i, (void)++o, (void)--n), (__ranges_iter_move(i)))
  return __ranges_in_out_result<I, O>{static_cast<I&&>(i), static_cast<O&&>(o)};
}
template <class O, class S, class T> requires (!__ftl_rng<O> && constructible_from<__ftl_uval<O>, const T&>) O __ranges_uninitialized_fill(O o, S e, const T& v) {
  __FTL_UNINIT(o != e, ++o, (v))
  return o;
}
template <class R, class T> requires __ftl_rng<R> __ranges_borrowed_iterator_t<R> __ranges_uninitialized_fill(R&& r, const T& v) { return __ranges_uninitialized_fill(begin(r), end(r), v); }
template <class O, class N, class T> requires constructible_from<__ftl_uval<O>, const T&> O __ranges_uninitialized_fill_n(O o, N n, const T& v) {
  __FTL_UNINIT(n > 0, (++o, (void)--n), (v))
  return o;
}
template <class O, class S> requires (!__ftl_rng<O> && default_initializable<__ftl_uval<O>>) O __ranges_uninitialized_default_construct(O o, S e) {
  __FTL_UNINIT(o != e, ++o, )
  return o;
}
template <class R> requires __ftl_rng<R> __ranges_borrowed_iterator_t<R> __ranges_uninitialized_default_construct(R&& r) { return __ranges_uninitialized_default_construct(begin(r), end(r)); }
template <class O, class N> requires default_initializable<__ftl_uval<O>> O __ranges_uninitialized_default_construct_n(O o, N n) {
  __FTL_UNINIT(n > 0, (++o, (void)--n), )
  return o;
}
template <class O, class S> requires (!__ftl_rng<O> && default_initializable<__ftl_uval<O>>) O __ranges_uninitialized_value_construct(O o, S e) {
  __FTL_UNINIT(o != e, ++o, ())
  return o;
}
template <class R> requires __ftl_rng<R> __ranges_borrowed_iterator_t<R> __ranges_uninitialized_value_construct(R&& r) { return __ranges_uninitialized_value_construct(begin(r), end(r)); }
template <class O, class N> requires default_initializable<__ftl_uval<O>> O __ranges_uninitialized_value_construct_n(O o, N n) {
  __FTL_UNINIT(n > 0, (++o, (void)--n), ())
  return o;
}
#undef __FTL_UNINIT
#undef __FTL_RG_OBJ
#define __FTL_RG_OBJ(n)                                                                                                \
  struct __ranges_obj_##n##_t {                                                                                        \
    template <class... A> requires requires(A&&... a) { __ranges_##n(static_cast<A&&>(a)...); }                         \
    decltype(auto) operator()(A&&... a) const { return __ranges_##n(static_cast<A&&>(a)...); }                           \
  };                                                                                                                   \
  inline constexpr __ranges_obj_##n##_t __ranges_obj_##n{};
__FTL_RG_OBJ(destroy) __FTL_RG_OBJ(destroy_n) __FTL_RG_OBJ(destroy_at) __FTL_RG_OBJ(construct_at)
__FTL_RG_OBJ(uninitialized_copy) __FTL_RG_OBJ(uninitialized_copy_n) __FTL_RG_OBJ(uninitialized_move)
__FTL_RG_OBJ(uninitialized_move_n) __FTL_RG_OBJ(uninitialized_fill) __FTL_RG_OBJ(uninitialized_fill_n)
__FTL_RG_OBJ(uninitialized_default_construct) __FTL_RG_OBJ(uninitialized_default_construct_n)
__FTL_RG_OBJ(uninitialized_value_construct) __FTL_RG_OBJ(uninitialized_value_construct_n)
#undef __FTL_RG_OBJ
