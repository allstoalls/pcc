// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section *
inline ldiv_t div(long a, long b) { return ldiv(a, b); }
inline lldiv_t div(long long a, long long b) { return lldiv(a, b); }
struct input_iterator_tag {};
struct output_iterator_tag {};
struct forward_iterator_tag : input_iterator_tag {};
struct bidirectional_iterator_tag : forward_iterator_tag {};
struct random_access_iterator_tag : bidirectional_iterator_tag {};
struct contiguous_iterator_tag : random_access_iterator_tag {};
template <class T, unsigned long B, bool C> struct __ftl_deque_iter;
template <class It> constexpr bool __ftl_seg_v = false;
template <class T, unsigned long B, bool C> constexpr bool __ftl_seg_v<__ftl_deque_iter<T, B, C>> = true;
template <class It> constexpr bool __ftl_seg_out_v = false;
template <class T, unsigned long B> constexpr bool __ftl_seg_out_v<__ftl_deque_iter<T, B, false>> = true;
enum float_round_style { round_indeterminate = -1, round_toward_zero = 0, round_to_nearest = 1,
                         round_toward_infinity = 2, round_toward_neg_infinity = 3 };
enum float_denorm_style { denorm_indeterminate = -1, denorm_absent = 0, denorm_present = 1 };
template <class T> struct numeric_limits {
  using __ftl_lazy_members = void;
  static constexpr bool is_specialized = __ftl_numeric_limits<T>::is_specialized;
  static constexpr bool is_signed = __ftl_numeric_limits<T>::is_signed;
  static constexpr bool is_integer = __ftl_numeric_limits<T>::is_integer;
  static constexpr bool is_exact = __ftl_numeric_limits<T>::is_exact;
  static constexpr bool has_infinity = __ftl_numeric_limits<T>::has_infinity;
  static constexpr bool has_quiet_NaN = __ftl_numeric_limits<T>::has_quiet_NaN;
  static constexpr bool has_signaling_NaN = __ftl_numeric_limits<T>::has_signaling_NaN;
  static constexpr bool is_iec559 = __ftl_numeric_limits<T>::is_iec559;
  static constexpr bool is_bounded = __ftl_numeric_limits<T>::is_bounded;
  static constexpr bool is_modulo = __ftl_numeric_limits<T>::is_modulo;
  static constexpr int digits = __ftl_numeric_limits<T>::digits;
  static constexpr int digits10 = __ftl_numeric_limits<T>::digits10;
  static constexpr int max_digits10 = __ftl_numeric_limits<T>::max_digits10;
  static constexpr int radix = __ftl_numeric_limits<T>::radix;
  static constexpr int min_exponent = __ftl_numeric_limits<T>::min_exponent;
  static constexpr int min_exponent10 = __ftl_numeric_limits<T>::min_exponent10;
  static constexpr int max_exponent = __ftl_numeric_limits<T>::max_exponent;
  static constexpr int max_exponent10 = __ftl_numeric_limits<T>::max_exponent10;
  static constexpr float_round_style round_style = (float_round_style)__ftl_numeric_limits<T>::round_style;
  static constexpr float_denorm_style has_denorm = (float_denorm_style)__ftl_numeric_limits<T>::has_denorm;
  static constexpr bool has_denorm_loss = __ftl_numeric_limits<T>::has_denorm_loss;
  static constexpr bool tinyness_before = __ftl_numeric_limits<T>::tinyness_before;
  static constexpr bool traps = __ftl_numeric_limits<T>::traps;
  static constexpr T min() noexcept { return __ftl_numeric_limits<T>::min(); }
  static constexpr T max() noexcept { return __ftl_numeric_limits<T>::max(); }
  static constexpr T lowest() noexcept { return __ftl_numeric_limits<T>::lowest(); }
  static constexpr T epsilon() noexcept { return __ftl_numeric_limits<T>::epsilon(); }
  static constexpr T round_error() noexcept { return __ftl_numeric_limits<T>::round_error(); }
  static constexpr T infinity() noexcept { return __ftl_numeric_limits<T>::infinity(); }
  static constexpr T quiet_NaN() noexcept { return __ftl_numeric_limits<T>::quiet_NaN(); }
  static constexpr T signaling_NaN() noexcept { return __ftl_numeric_limits<T>::signaling_NaN(); }
  static constexpr T denorm_min() noexcept { return __ftl_numeric_limits<T>::denorm_min(); }
};
template <class T> requires(is_const_v<T> || is_volatile_v<T>) struct numeric_limits<T> : numeric_limits<remove_cv_t<T>> {};
struct compare_three_way {
  using is_transparent = void;
  template <class A, class B> requires(!is_array_v<A> && !is_array_v<B>) auto operator()(const A& a, const B& b) const { return a <=> b; }
};
template <class F> inline auto __ftl_total_key(F d) {
  using I = conditional_t<sizeof(F) == 2, short, conditional_t<sizeof(F) == 4, int, conditional_t<sizeof(F) == 8, long, __int128>>>;
  I i;
  __builtin_memcpy(&i, &d, sizeof d);
  return i < 0 ? (I)(i ^ (I)((I)1 << (sizeof i * 8 - 1)) ^ (I)-1) : i;
}
template <class A, class T = remove_cvref_t<A>> struct __ftl_ordbox {
  A&& r;
  operator A&&() const { return static_cast<A&&>(r); }
};
template <class T> constexpr bool __ftl_is_ordbox = false;
template <class A, class T> constexpr bool __ftl_is_ordbox<__ftl_ordbox<A, T>> = true;
template <class A, class B> concept __ftl_adl_strong = requires(const __ftl_ordbox<A>& a, const __ftl_ordbox<B>& b) { strong_order(a, b); };
template <class A, class B> concept __ftl_adl_weak = requires(const __ftl_ordbox<A>& a, const __ftl_ordbox<B>& b) { weak_order(a, b); };
template <class A, class B> concept __ftl_adl_partial = requires(const __ftl_ordbox<A>& a, const __ftl_ordbox<B>& b) { partial_order(a, b); };
template <class C> void __ftl_ord_conv(C);
template <class T, class C> concept __ftl_3way_to = requires(const T& a) { __ftl_ord_conv<C>(a <=> a); };
template <class A, class B, class T = remove_cvref_t<A>> requires(is_same_v<T, remove_cvref_t<B>> && !__ftl_is_ordbox<T>
                                     && (__ftl_adl_strong<A, B> || is_floating_point_v<T> || __ftl_3way_to<T, strong_ordering>))
strong_ordering strong_order(A&& a, B&& b) {
  if constexpr (__ftl_adl_strong<A, B>)
    return strong_order(__ftl_ordbox<A>{static_cast<A&&>(a)}, __ftl_ordbox<B>{static_cast<B&&>(b)});
  else if constexpr (is_same_v<T, long double>) {
    unsigned long ma, mb;
    unsigned short ea, eb;
    __builtin_memcpy(&ma, &a, 8), __builtin_memcpy(&ea, (const char*)&a + 8, 2);
    __builtin_memcpy(&mb, &b, 8), __builtin_memcpy(&eb, (const char*)&b + 8, 2);
    if ((ea ^ eb) >> 15) return eb >> 15 <=> ea >> 15;
    if (ea >> 15) return ea != eb ? eb <=> ea : mb <=> ma;
    return ea != eb ? ea <=> eb : ma <=> mb;
  } else if constexpr (is_floating_point_v<T>) return __ftl_total_key(a) <=> __ftl_total_key(b);
  else return a <=> b;
}
template <class T> concept __ftl_strong_ok = requires(const T& a) { strong_order(a, a); };
template <class A, class B, class T = remove_cvref_t<A>> requires(is_same_v<T, remove_cvref_t<B>> && !__ftl_is_ordbox<T>
                                     && (__ftl_adl_weak<A, B> || is_floating_point_v<T> || __ftl_3way_to<T, weak_ordering> || __ftl_strong_ok<T>))
weak_ordering weak_order(A&& a, B&& b) {
  if constexpr (__ftl_adl_weak<A, B>)
    return weak_order(__ftl_ordbox<A>{static_cast<A&&>(a)}, __ftl_ordbox<B>{static_cast<B&&>(b)});
  else if constexpr (is_floating_point_v<T>) {
    int ka = a != a ? (__builtin_signbit(a) ? -1 : 1) : 0, kb = b != b ? (__builtin_signbit(b) ? -1 : 1) : 0;
    if (ka || kb) return ka <=> kb;
    return (a > b) - (a < b) <=> 0;
  } else if constexpr (__ftl_3way_to<T, weak_ordering>) return a <=> b;
  else return strong_order(a, b);
}
template <class T> concept __ftl_weak_ok = requires(const T& a) { weak_order(a, a); };
template <class T> constexpr int __ftl_cmp_rank = 3;
template <> constexpr int __ftl_cmp_rank<strong_ordering> = 0;
template <> constexpr int __ftl_cmp_rank<weak_ordering> = 1;
template <> constexpr int __ftl_cmp_rank<partial_ordering> = 2;
template <class... Ts> constexpr int __ftl_cmp_max() {
  int r = 0;
  ((r = __ftl_cmp_rank<Ts> > r ? __ftl_cmp_rank<Ts> : r), ...);
  return r;
}
//@section compare string vector functional utility iostream istream ostream sstream fstream tuple array map set optional variant iterator memory string_view algorithm ranges chrono list forward_list deque stack queue unordered_map unordered_set format print span regex thread future mutex bitset filesystem spanstream random system_error stdexcept coroutine stacktrace complex valarray cmath
constexpr bool is_eq(partial_ordering c) noexcept { return c == 0; }
constexpr bool is_neq(partial_ordering c) noexcept { return c != 0; }
constexpr bool is_lt(partial_ordering c) noexcept { return c < 0; }
constexpr bool is_lteq(partial_ordering c) noexcept { return c <= 0; }
constexpr bool is_gt(partial_ordering c) noexcept { return c > 0; }
constexpr bool is_gteq(partial_ordering c) noexcept { return c >= 0; }
template <int N> struct __ftl_cmp_cat { using type = void; };
template <> struct __ftl_cmp_cat<0> { using type = strong_ordering; };
template <> struct __ftl_cmp_cat<1> { using type = weak_ordering; };
template <> struct __ftl_cmp_cat<2> { using type = partial_ordering; };
template <class A, class B, class T = remove_cvref_t<A>> requires(is_same_v<T, remove_cvref_t<B>> && !__ftl_is_ordbox<T>
                                     && (__ftl_adl_partial<A, B> || __ftl_3way_to<T, partial_ordering> || __ftl_weak_ok<T>))
partial_ordering partial_order(A&& a, B&& b) {
  if constexpr (__ftl_adl_partial<A, B>)
    return partial_order(__ftl_ordbox<A>{static_cast<A&&>(a)}, __ftl_ordbox<B>{static_cast<B&&>(b)});
  else if constexpr (__ftl_3way_to<T, partial_ordering>) return a <=> b;
  else return weak_order(a, b);
}
template <class T> concept __ftl_partial_ok = requires(const T& a) { partial_order(a, a); };
template <class T> concept __ftl_eq_lt = requires(const T& a) { __ftl_ord_conv<bool>(a == a); __ftl_ord_conv<bool>(a < a); };
template <class T> requires(__ftl_strong_ok<T> || __ftl_eq_lt<T>) strong_ordering compare_strong_order_fallback(const T& a, const T& b) {
  if constexpr (__ftl_strong_ok<T>) return strong_order(a, b);
  else return a == b ? strong_ordering::equal : a < b ? strong_ordering::less : strong_ordering::greater;
}
template <class T> requires(__ftl_weak_ok<T> || __ftl_eq_lt<T>) weak_ordering compare_weak_order_fallback(const T& a, const T& b) {
  if constexpr (__ftl_weak_ok<T>) return weak_order(a, b);
  else return a == b ? weak_ordering::equivalent : a < b ? weak_ordering::less : weak_ordering::greater;
}
template <class T> requires(__ftl_partial_ok<T> || __ftl_eq_lt<T>) partial_ordering compare_partial_order_fallback(const T& a, const T& b) {
  if constexpr (__ftl_partial_ok<T>) return partial_order(a, b);
  else return a == b ? partial_ordering::equivalent : a < b ? partial_ordering::less : b < a ? partial_ordering::greater : partial_ordering::unordered;
}
template <class T> concept __ftl_lt_el = requires(const T& x) { x < x; };
template <class... Ts> struct common_comparison_category : __ftl_cmp_cat<__ftl_cmp_max<Ts...>()> {};
template <class... Ts> using common_comparison_category_t = typename common_comparison_category<Ts...>::type;
template <class T, class U, class = void> struct __ftl_cmp3_res {};
template <class T, class U>
struct __ftl_cmp3_res<T, U, void_t<decltype(declval<const remove_reference_t<T>&>() <=> declval<const remove_reference_t<U>&>())>> {
  using type = decltype(declval<const remove_reference_t<T>&>() <=> declval<const remove_reference_t<U>&>());
};
template <class T, class U = T> struct compare_three_way_result : __ftl_cmp3_res<T, U> {};
template <class T, class U = T> using compare_three_way_result_t = typename compare_three_way_result<T, U>::type;
template <class T, class Cat> concept __ftl_compares_as = same_as<common_comparison_category_t<T, Cat>, Cat>;
template <class T, class Cat = partial_ordering> concept three_way_comparable = __ftl_weq_with<T, T> && __ftl_pord_with<T, T>
    && requires(const remove_reference_t<T>& a, const remove_reference_t<T>& b) { { a <=> b } -> __ftl_compares_as<Cat>; };
template <class T, class U, class Cat> concept __ftl_3wcw_common =
    requires { typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type; }
    && __ftl_cmp_common_with<remove_cvref_t<T>, remove_cvref_t<U>,
                             typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type>
    && three_way_comparable<typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type, Cat>;
template <class T, class U, class Cat> inline constexpr bool __ftl_3wcw_common_v = __ftl_3wcw_common<T, U, Cat>;
template <class T, class U, class Cat = partial_ordering> concept three_way_comparable_with =
    three_way_comparable<T, Cat> && three_way_comparable<U, Cat> && __ftl_3wcw_common_v<T, U, Cat> && __ftl_weq_with<T, U>
    && __ftl_pord_with<T, U> && requires(const remove_reference_t<T>& t, const remove_reference_t<U>& u) {
         { t <=> u } -> __ftl_compares_as<Cat>;
         { u <=> t } -> __ftl_compares_as<Cat>;
       };
//@section *
struct in_place_t { explicit in_place_t() = default; };
inline constexpr in_place_t in_place{};
template <class T> struct in_place_type_t { explicit in_place_type_t() = default; };
template <class T> inline constexpr in_place_type_t<T> in_place_type{};
template <class T, class... A> T __ftl_in_place_make(in_place_type_t<T>, A&&... a) { return T(static_cast<A&&>(a)...); }
template <class T, class U, class... A> T __ftl_in_place_make(in_place_type_t<T>, initializer_list<U> l, A&&... a) { return T(l, static_cast<A&&>(a)...); }
template <unsigned long I> struct in_place_index_t { explicit in_place_index_t() = default; };
template <unsigned long I> inline constexpr in_place_index_t<I> in_place_index{};
[[ftl::hooks(lib_less = less, lib_greater = greater)]];
#define __FTL_TRANSPARENT2(N, OP) template <> struct N<void> { using is_transparent = void; \
  template <class A, class B> constexpr auto operator()(A&& a, B&& b) const -> decltype(static_cast<A&&>(a) OP static_cast<B&&>(b)) { \
    return static_cast<A&&>(a) OP static_cast<B&&>(b); } };
#define __FTL_TRANSPARENT1(N, OP) template <> struct N<void> { using is_transparent = void; \
  template <class A> constexpr auto operator()(A&& a) const -> decltype(OP static_cast<A&&>(a)) { return OP static_cast<A&&>(a); } };
template <class T = void> struct less {
  using __ftl_primary = void;
  bool operator()(const T& a, const T& b) const { return a < b; }
};
__FTL_TRANSPARENT2(less, <)
template <class T = void> struct greater {
  using __ftl_primary = void;
  bool operator()(const T& a, const T& b) const { return a > b; }
};
__FTL_TRANSPARENT2(greater, >)
template <class T = void> struct less_equal {
  bool operator()(const T& a, const T& b) const { return a <= b; }
};
__FTL_TRANSPARENT2(less_equal, <=)
template <class T = void> struct greater_equal {
  bool operator()(const T& a, const T& b) const { return a >= b; }
};
__FTL_TRANSPARENT2(greater_equal, >=)
template <class T = void> struct equal_to {
  using __ftl_primary = void;
  bool operator()(const T& a, const T& b) const { return a == b; }
};
__FTL_TRANSPARENT2(equal_to, ==)
template <class T = void> struct plus {
  T operator()(const T& a, const T& b) const { return a + b; }
};
__FTL_TRANSPARENT2(plus, +)
template <class T = void> struct minus {
  T operator()(const T& a, const T& b) const { return a - b; }
};
__FTL_TRANSPARENT2(minus, -)
template <class T = void> struct multiplies {
  T operator()(const T& a, const T& b) const { return a * b; }
};
__FTL_TRANSPARENT2(multiplies, *)
template <class T = void> struct divides {
  T operator()(const T& a, const T& b) const { return a / b; }
};
__FTL_TRANSPARENT2(divides, /)
template <class T = void> struct modulus {
  T operator()(const T& a, const T& b) const { return a % b; }
};
__FTL_TRANSPARENT2(modulus, %)
template <class T = void> struct negate {
  T operator()(const T& a) const { return -a; }
};
__FTL_TRANSPARENT1(negate, -)
template <class T = void> struct not_equal_to {
  bool operator()(const T& a, const T& b) const { return a != b; }
};
__FTL_TRANSPARENT2(not_equal_to, !=)
template <class T = void> struct logical_and {
//@cuda
  bool operator()(const T& a, const T& b) const { return a && b; }
//@else
  template <class A, class B> bool operator()(const A& a, const B& b) const { return a && b; }
//@end-cuda
};
__FTL_TRANSPARENT2(logical_and, &&)
template <class T = void> struct logical_or {
//@cuda
  bool operator()(const T& a, const T& b) const { return a || b; }
//@else
  template <class A, class B> bool operator()(const A& a, const B& b) const { return a || b; }
//@end-cuda
};
__FTL_TRANSPARENT2(logical_or, ||)
template <class T = void> struct logical_not {
//@cuda
  bool operator()(const T& a) const { return !a; }
//@else
  template <class A> bool operator()(const A& a) const { return !a; }
//@end-cuda
};
__FTL_TRANSPARENT1(logical_not, !)
template <class T = void> struct bit_and {
//@cuda
  T operator()(const T& a, const T& b) const { return a & b; }
//@else
  template <class A, class B> auto operator()(const A& a, const B& b) const { return T(a & b); }
//@end-cuda
};
__FTL_TRANSPARENT2(bit_and, &)
template <class T = void> struct bit_or {
//@cuda
  T operator()(const T& a, const T& b) const { return a | b; }
//@else
  template <class A, class B> auto operator()(const A& a, const B& b) const { return T(a | b); }
//@end-cuda
};
__FTL_TRANSPARENT2(bit_or, |)
template <class T = void> struct bit_xor {
//@cuda
  T operator()(const T& a, const T& b) const { return a ^ b; }
//@else
  template <class A, class B> auto operator()(const A& a, const B& b) const { return T(a ^ b); }
//@end-cuda
};
__FTL_TRANSPARENT2(bit_xor, ^)
template <class T = void> struct bit_not {
//@cuda
  T operator()(const T& a) const { return ~a; }
//@else
  template <class A> auto operator()(const A& a) const { return T(~a); }
//@end-cuda
};
__FTL_TRANSPARENT1(bit_not, ~)
#undef __FTL_TRANSPARENT2
#undef __FTL_TRANSPARENT1

struct piecewise_construct_t { explicit piecewise_construct_t() = default; };
inline constexpr piecewise_construct_t piecewise_construct{};
struct from_range_t { explicit from_range_t() = default; };
inline constexpr from_range_t from_range{};
template <class R> auto __ftl_rb(R& r) { return begin(r); }
template <class R> auto __ftl_re(R& r) { return end(r); }
struct nothrow_t {};
inline constexpr nothrow_t nothrow{};
struct destroying_delete_t { explicit destroying_delete_t() = default; };
inline constexpr destroying_delete_t destroying_delete{};
template <class... Ts> struct tuple;
template <class T> constexpr bool __ftl_tup2 = false;
template <class X, class Y> constexpr bool __ftl_tup2<tuple<X, Y>> = true;
template <class T> constexpr bool __ftl_tup2<array<T, 2>> = true;
template <class T> struct __ftl_val_of { using type = T; };
template <class... Ts> struct __ftl_val_of<tuple<Ts...>> { using type = tuple<remove_cvref_t<Ts>...>; };
template <class R, class V> constexpr bool __ftl_lproxy = is_class_v<R> && !is_same_v<R, V> && !is_base_of_v<V, R>
    && is_convertible_v<R&, V> && is_assignable_v<R&, V>;
template <class I> auto __ftl_val_pick() {
  if constexpr (requires { typename I::value_type; } && !__builtin_ftl_lvalue(*declval<I&>()))
    return static_cast<typename I::value_type*>(nullptr);
  else if constexpr (requires { requires __ftl_lproxy<remove_cvref_t<decltype(*declval<I&>())>, remove_cv_t<typename I::value_type>>; })
    return static_cast<remove_cv_t<typename I::value_type>*>(nullptr);
  else return static_cast<typename __ftl_val_of<remove_cvref_t<decltype(*declval<I&>())>>::type*>(nullptr);
}
template <class I> using __ftl_val_t = remove_pointer_t<decltype(__ftl_val_pick<I>())>;
template <class R> using __ftl_rv_t = __ftl_val_t<decltype(__ftl_rb(declval<R&>()))>;
template <class R> using __ftl_rk_t = remove_cvref_t<decltype(__builtin_ftl_field<0>(declval<__ftl_rv_t<R>&>()))>;
template <class R> using __ftl_rm_t = remove_cvref_t<decltype(__builtin_ftl_field<1>(declval<__ftl_rv_t<R>&>()))>;
template <class A> concept __ftl_alloc_like = requires(A& a) { typename A::value_type; a.allocate(0ul); };
template <class T, class A> inline constexpr bool __ftl_uses_alloc =
    requires { typename T::allocator_type; requires is_convertible_v<const A&, typename T::allocator_type>; };
template <class T, class U> concept __ftl_synth3_ok = requires(const T& a, const U& b) {
  { a < b } -> __ftl_boolean_testable;
  { b < a } -> __ftl_boolean_testable;
};
template <class T> constexpr bool __ftl_movable_v = is_move_constructible_v<T> && is_move_assignable_v<T>;
template <class T, class U> concept __ftl_eq_ok = requires(const T& a, const U& b) { { a == b } -> __ftl_boolean_testable; };
template <class T> void __ftl_tup_imp(const T&);
template <class T> concept __ftl_tup_impdef = is_default_constructible_v<T> && (is_scalar_v<T> || requires { __ftl_tup_imp<T>({}); });
template <class P, unsigned long I> using __ftl_pl_elem = decltype((__builtin_ftl_field<I>(declval<P>())));
template <class A, class B, class P, bool = __ftl_tup2<remove_cvref_t<P>>> constexpr bool __ftl_pl_explicit = false;
template <class A, class B, class P>
constexpr bool __ftl_pl_explicit<A, B, P, true> = !is_convertible_v<__ftl_pl_elem<P, 0>, A> || !is_convertible_v<__ftl_pl_elem<P, 1>, B>;
template <class A, class B>
struct pair {
  using __ftl_lazy_members = void;
  typedef A first_type;
  typedef B second_type;
  using __ftl_pair_self = pair;
  template <template <class...> class Tr, class P, template <class> class AQ, template <class> class PQ>
  using __ftl_pair_with = pair<typename Tr<AQ<A>, PQ<typename P::first_type>>::type, typename Tr<AQ<B>, PQ<typename P::second_type>>::type>;
  using __ftl_member_swap = void;
  A first;
  B second;
  explicit(!(__ftl_tup_impdef<A> && __ftl_tup_impdef<B>)) pair() noexcept(is_nothrow_default_constructible_v<A> && is_nothrow_default_constructible_v<B>)
    requires(is_default_constructible_v<A> && is_default_constructible_v<B>) : first(), second() {}
  explicit(!is_convertible_v<const A&, A> || !is_convertible_v<const B&, B>) pair(const A& a, const B& b)
    requires(is_copy_constructible_v<A> && is_copy_constructible_v<B>)
      : first(a), second(b) {}
  template <class U1 = A, class U2 = B>
    requires(is_constructible_v<A, U1&&> && is_constructible_v<B, U2&&>)
  explicit(!is_convertible_v<U1&&, A> || !is_convertible_v<U2&&, B>) pair(U1&& a, U2&& b)
      : first(static_cast<U1&&>(a)), second(static_cast<U2&&>(b)) {}
  template <class U1, class U2>
    requires(is_constructible_v<A, const U1&> && is_constructible_v<B, const U2&>)
  explicit(!is_convertible_v<const U1&, A> || !is_convertible_v<const U2&, B>) pair(const pair<U1, U2>& p)
      : first(p.first), second(p.second) {}
  template <class U1, class U2>
    requires(is_constructible_v<A, U1&&> && is_constructible_v<B, U2&&>)
  explicit(!is_convertible_v<U1&&, A> || !is_convertible_v<U2&&, B>) pair(pair<U1, U2>&& p)
      : first(static_cast<U1&&>(p.first)), second(static_cast<U2&&>(p.second)) {}
  template <class U1, class U2>
    requires(is_constructible_v<A, U1&> && is_constructible_v<B, U2&>)
  explicit(!is_convertible_v<U1&, A> || !is_convertible_v<U2&, B>) pair(pair<U1, U2>& p)
      : first(p.first), second(p.second) {}
  template <class U1, class U2>
    requires(is_constructible_v<A, const U1&&> && is_constructible_v<B, const U2&&>)
  explicit(!is_convertible_v<const U1&&, A> || !is_convertible_v<const U2&&, B>) pair(const pair<U1, U2>&& p)
      : first(static_cast<const U1&&>(p.first)), second(static_cast<const U2&&>(p.second)) {}
  template <class P>
    requires(__ftl_tup2<remove_cvref_t<P>> && is_constructible_v<A, __ftl_pl_elem<P, 0>> && is_constructible_v<B, __ftl_pl_elem<P, 1>>)
  explicit(__ftl_pl_explicit<A, B, P>)
  pair(P&& p) : first(__builtin_ftl_field<0>(static_cast<P&&>(p))), second(__builtin_ftl_field<1>(static_cast<P&&>(p))) {}
  template <class U1, class U2> requires(is_assignable_v<A&, const U1&> && is_assignable_v<B&, const U2&>)
  pair& operator=(const pair<U1, U2>& p) {
    first = p.first;
    second = p.second;
    return *this;
  }
  template <class U1, class U2> requires(is_assignable_v<A&, U1&&> && is_assignable_v<B&, U2&&>)
  pair& operator=(pair<U1, U2>&& p) {
    first = static_cast<U1&&>(p.first);
    second = static_cast<U2&&>(p.second);
    return *this;
  }
  template <class P>
    requires(__ftl_tup2<remove_cvref_t<P>> && is_assignable_v<A&, __ftl_pl_elem<P, 0>> && is_assignable_v<B&, __ftl_pl_elem<P, 1>>)
  pair& operator=(P&& p) {
    first = __builtin_ftl_field<0>(static_cast<P&&>(p));
    second = __builtin_ftl_field<1>(static_cast<P&&>(p));
    return *this;
  }
  template <class P>
    requires(__ftl_tup2<remove_cvref_t<P>> && is_assignable_v<const A&, __ftl_pl_elem<P, 0>> && is_assignable_v<const B&, __ftl_pl_elem<P, 1>>)
  const pair& operator=(P&& p) const {
    first = __builtin_ftl_field<0>(static_cast<P&&>(p));
    second = __builtin_ftl_field<1>(static_cast<P&&>(p));
    return *this;
  }
  template <class U1, class U2> requires(is_assignable_v<const A&, const U1&> && is_assignable_v<const B&, const U2&>)
  const pair& operator=(const pair<U1, U2>& p) const {
    first = p.first;
    second = p.second;
    return *this;
  }
  template <class U1, class U2> requires(is_assignable_v<const A&, U1&&> && is_assignable_v<const B&, U2&&>)
  const pair& operator=(pair<U1, U2>&& p) const {
    first = static_cast<U1&&>(p.first);
    second = static_cast<U2&&>(p.second);
    return *this;
  }
  template <class TA, class TB>
  pair(piecewise_construct_t, TA ta, TB tb)
      : first(__ftl_from_tuple_fwd<A>(ta, make_index_sequence<__ftl_tuple_size<TA>>{})),
        second(__ftl_from_tuple_fwd<B>(tb, make_index_sequence<__ftl_tuple_size<TB>>{})) {}
  void swap(pair& o) noexcept(is_nothrow_swappable_v<A> && is_nothrow_swappable_v<B>) requires(is_swappable_v<A> && is_swappable_v<B>) {
    __ftl_adl_swap(first, o.first);
    __ftl_adl_swap(second, o.second);
  }
  friend void swap(pair& x, pair& y) noexcept(is_nothrow_swappable_v<A> && is_nothrow_swappable_v<B>)
    requires(!(__ftl_movable_v<A> && __ftl_movable_v<B>) && is_swappable_v<A> && is_swappable_v<B>) { x.swap(y); }
  void swap(const pair& o) const noexcept(is_nothrow_swappable_v<const A> && is_nothrow_swappable_v<const B>)
    requires(is_swappable_v<const A> && is_swappable_v<const B>) {
    __ftl_adl_swap(first, o.first);
    __ftl_adl_swap(second, o.second);
  }
  friend void swap(const pair& x, const pair& y) noexcept(is_nothrow_swappable_v<const A> && is_nothrow_swappable_v<const B>)
    requires(is_swappable_v<const A> && is_swappable_v<const B>) {
    x.swap(y);
  }
  template <class P> requires(is_base_of_v<pair, P> && __ftl_eq_ok<A, A> && __ftl_eq_ok<B, B>) bool operator==(const P& o) const { return first == o.first && second == o.second; }
  template <class P> requires(is_base_of_v<pair, P> && __ftl_synth3_ok<A, A> && __ftl_synth3_ok<B, B>) bool operator<(const P& o) const {
    if (int c = __ftl_lt_step(first, o.first)) return c < 0;
    return second < o.second;
  }
  template <class C, class D> requires(!is_same_v<pair, pair<C, D>> && __ftl_eq_ok<A, C> && __ftl_eq_ok<B, D>)
  friend bool operator==(const pair& x, const pair<C, D>& y) {
    return x.first == y.first && x.second == y.second;
  }
  template <class P> requires(is_base_of_v<pair, P> && __ftl_synth3_ok<A, A> && __ftl_synth3_ok<B, B>)
  auto operator<=>(const P& o) const { return __ftl_pair3w(*this, o); }
};
template <class P, class Q> auto __ftl_pair3w(const P& x, const Q& y) {
  using CA = decltype(__ftl_tup3w(x.first, y.first));
  using CB = decltype(__ftl_tup3w(x.second, y.second));
  constexpr int k = __ftl_cmp_max<CA, CB>();
  using R = conditional_t<k == 0, strong_ordering, conditional_t<k == 1, weak_ordering, partial_ordering>>;
  if (R c = __ftl_tup3w(x.first, y.first); c != 0) return c;
  return R(__ftl_tup3w(x.second, y.second));
}
template <class A, class B, class C, class D>
  requires(!is_same_v<pair<A, B>, pair<C, D>> && __ftl_synth3_ok<A, C> && __ftl_synth3_ok<B, D>)
auto operator<=>(const pair<A, B>& x, const pair<C, D>& y) { return __ftl_pair3w(x, y); }
[[ftl::hooks(lib_pair = pair, lib_get = get)]];
template <unsigned long I, class P> struct __ftl_pel {};
template <class A, class B> struct __ftl_pel<0, pair<A, B>> { using type = A; };
template <class A, class B> struct __ftl_pel<1, pair<A, B>> { using type = B; };
template <unsigned long I, class A, class B> constexpr typename __ftl_pel<I, pair<A, B>>::type& get(pair<A, B>& p) noexcept { return __builtin_ftl_field<I>(p); }
template <unsigned long I, class A, class B>
constexpr const typename __ftl_pel<I, pair<A, B>>::type& get(const pair<A, B>& p) noexcept { return __builtin_ftl_field<I>(p); }
template <unsigned long I, class A, class B>
constexpr typename __ftl_pel<I, pair<A, B>>::type&& get(pair<A, B>&& p) noexcept { return __builtin_ftl_field<I>(static_cast<pair<A, B>&&>(p)); }
template <unsigned long I, class A, class B>
constexpr const typename __ftl_pel<I, pair<A, B>>::type&& get(const pair<A, B>&& p) noexcept {
  return __builtin_ftl_field<I>(static_cast<const pair<A, B>&&>(p));
}
template <class T, class U> constexpr T& get(pair<T, U>& p) noexcept { return std::get<T>(p); }
template <class T, class U> constexpr const T& get(const pair<T, U>& p) noexcept { return std::get<T>(p); }
template <class T, class U> constexpr T&& get(pair<T, U>&& p) noexcept { return std::get<T>(static_cast<pair<T, U>&&>(p)); }
template <class T, class U> constexpr const T&& get(const pair<T, U>&& p) noexcept { return std::get<T>(static_cast<const pair<T, U>&&>(p)); }
template <class T, class U> constexpr T& get(pair<U, T>& p) noexcept { return std::get<T>(p); }
template <class T, class U> constexpr const T& get(const pair<U, T>& p) noexcept { return std::get<T>(p); }
template <class T, class U> constexpr T&& get(pair<U, T>&& p) noexcept { return std::get<T>(static_cast<pair<U, T>&&>(p)); }
template <class T, class U> constexpr const T&& get(const pair<U, T>&& p) noexcept { return std::get<T>(static_cast<const pair<U, T>&&>(p)); }
template <class T> struct reference_wrapper;
template <class T> struct __ftl_mkp { typedef T type; };
template <class T> struct __ftl_mkp<reference_wrapper<T>> { typedef T& type; };
template <class A, class B, class P = pair<typename __ftl_mkp<decay_t<A>>::type, typename __ftl_mkp<decay_t<B>>::type>>
P make_pair(A&& a, B&& b) {
  return P(static_cast<A&&>(a), static_cast<B&&>(b));
}
[[ftl::hooks(lib_swap = swap)]];
template <class T> requires(is_move_constructible_v<T> && is_move_assignable_v<T>)
constexpr void swap(T& a, T& b) noexcept(is_nothrow_move_constructible_v<T> && is_nothrow_move_assignable_v<T>) {
  swap(a, b);
}
template <class T, unsigned long N> constexpr void swap(T (&a)[N], T (&b)[N]) noexcept(noexcept(swap(*a, *b))) { swap(a, b); }
template <class T> void __ftl_adl_swap(T& a, T& b) { swap(a, b); }
template <class A> void __ftl_swap_arr(A& a, A& b) noexcept(noexcept(swap(a[0], b[0]))) {
  for (unsigned long i = 0; i < sizeof(A) / sizeof(a[0]); ++i) swap(a[i], b[i]);
}
template <class T> conditional_t<!is_nothrow_move_constructible_v<T> && is_copy_constructible_v<T>, const T&, T&&>
move_if_noexcept(T& x) noexcept {
  return static_cast<conditional_t<!is_nothrow_move_constructible_v<T> && is_copy_constructible_v<T>, const T&, T&&>>(x);
}

template <class T, class C>
void __ftl_merge_sort(T* a, long n, C& cmp, T* tmp, bool into_tmp = false) {
  if (n <= 16) {
    for (long i = 1; i < n; i++) {
      if (!cmp(a[i], a[i - 1])) continue;
      T x = static_cast<T&&>(a[i]);
      long j = i;
      do { a[j] = static_cast<T&&>(a[j - 1]); j--; } while (j > 0 && cmp(x, a[j - 1]));
      a[j] = static_cast<T&&>(x);
    }
    if (into_tmp)
      for (long m = 0; m < n; m++) tmp[m] = static_cast<T&&>(a[m]);
    return;
  }
  long h = n / 2;
  __ftl_merge_sort(a, h, cmp, tmp, !into_tmp);
  __ftl_merge_sort(a + h, n - h, cmp, tmp + h, !into_tmp);
  T* s = into_tmp ? a : tmp;
  T* d = into_tmp ? tmp : a;
  T *i = s, *m = s + h, *j = m, *e = s + n;
  if (!cmp(*m, m[-1])) {
    for (; i < e; i++) *d++ = static_cast<T&&>(*i);
    return;
  }
  if (cmp(e[-1], *s)) {
    for (; j < e; j++) *d++ = static_cast<T&&>(*j);
    for (; i < m; i++) *d++ = static_cast<T&&>(*i);
    return;
  }
  while (i < m && j < e) {
    if (cmp(*j, *i)) *d++ = static_cast<T&&>(*j++);
    else *d++ = static_cast<T&&>(*i++);
  }
  for (; i < m; i++) *d++ = static_cast<T&&>(*i);
  for (; j < e; j++) *d++ = static_cast<T&&>(*j);
}
template <class T> inline constexpr bool __ftl_radix_pair = false;
template <class A, class B>
inline constexpr bool __ftl_radix_pair<pair<A, B>> = is_integral_v<A> && is_integral_v<B> && !is_same_v<A, bool>
    && !is_same_v<B, bool> && sizeof(pair<A, B>) == 8;
template <class T, class C> void __ftl_sort_cmp(T* first, T* last, C cmp);
template <class T, class C>
void __ftl_stable_sort_cmp(T* first, T* last, C cmp) {
  if constexpr (__ftl_radix_pair<T> && (is_same_v<C, less<T>> || is_same_v<C, less<void>>
                    || is_same_v<C, greater<T>> || is_same_v<C, greater<void>>)) {
    __ftl_sort_cmp(first, last, cmp);
    return;
  }
  long n = last - first;
  if (n <= 16) {
    __ftl_merge_sort(first, n, cmp, (T*)nullptr);
    return;
  }
  T* tmp = (T*)(alignof(T) > 16 ? __ftl_alloc_aligned(alignof(T), n * sizeof(T)) : __ftl_alloc_raw(n * sizeof(T)));
  struct G {
    T* t;
    long k;
    ~G() {
      for (long i = 0; i < k; i++) t[i].~T();
      ::free(t);
    }
  } g{tmp, 0};
  if constexpr (is_trivially_copyable_v<T>) {
    __ftl_merge_sort(first, n, cmp, tmp);
  } else {
    for (; g.k < n; g.k++) ::new ((void*)(tmp + g.k)) T(static_cast<T&&>(first[g.k]));
    __ftl_merge_sort(tmp, n, cmp, first, true);
  }
}
template <class T>
void __ftl_stable_sort_lt(T* first, T* last) {
  if constexpr (is_integral_v<T>) std::sort(first, last);
  else __ftl_stable_sort_cmp(first, last, less<T>());
}

template <class V, class I, class C> void __ftl_heap_up(I base, long at, V&& v, C& cmp) {
  while (at > 0) {
    long parent = (at - 1) / 2;
    if (!cmp(base[parent], v)) break;
    *(base + at) = static_cast<V&&>(base[parent]);
    at = parent;
  }
  base[at] = static_cast<V&&>(v);
}
template <class V, class I, class C> void __ftl_heap_down(I base, long at, long n, V&& v, C& cmp) {
  for (long kid = 2 * at + 1; kid < n; kid = 2 * at + 1) {
    if (kid + 1 < n && cmp(*(base + kid), *(base + kid + 1))) kid++;
    if (!cmp(v, base[kid])) break;
    *(base + at) = static_cast<V&&>(base[kid]);
    at = kid;
  }
  base[at] = static_cast<V&&>(v);
}
template <class V, class I, class C> void __ftl_heap_build(I base, long n, C& cmp) {
  for (long k = n / 2 - 1; k >= 0; k--) {
    V v = static_cast<V&&>(base[k]);
    __ftl_heap_down<V>(base, k, n, static_cast<V&&>(v), cmp);
  }
}
template <class V, class I, class C> void __ftl_heap_grow(I base, long n, C& cmp) {
  if (n < 2) return;
  V v = static_cast<V&&>(base[n - 1]);
  __ftl_heap_up<V>(base, n - 1, static_cast<V&&>(v), cmp);
}
template <class V, class I, class C> void __ftl_heap_take_top(I base, long n, I out, C& cmp) {
  V v = static_cast<V&&>(*out);
  *out = static_cast<V&&>(base[0]);
  __ftl_heap_down<V>(base, 0, n, static_cast<V&&>(v), cmp);
}
template <class V, class I, class C> void __ftl_heap_drain(I base, long n, C& cmp) {
  for (; n > 1; n--) __ftl_heap_take_top<V>(base, n - 1, base + (n - 1), cmp);
}
template <class I, class C> long __ftl_heap_extent(I base, long n, C& cmp) {
  for (long k = 1; k < n; k++)
    if (cmp(*(base + (k - 1) / 2), *(base + k))) return k;
  return n;
}
inline constexpr long __ftl_sort_cut = 24;
template <class T, class C> void __ftl_insert_sort(T* lo, T* hi, C& cmp) {
  for (T* cur = lo + 1; cur < hi; ++cur) {
    if (!cmp(*cur, cur[-1])) continue;
    T v = static_cast<T&&>(*cur);
    T* gap = cur;
    do {
      *gap = static_cast<T&&>(gap[-1]);
      --gap;
    } while (gap != lo && cmp(v, gap[-1]));
    *gap = static_cast<T&&>(v);
  }
}
template <class T, class C> void __ftl_order3(T* a, T* b, T* c, C& cmp) {
  if (cmp(*b, *a)) __ftl_adl_swap(*a, *b);
  if (cmp(*c, *b)) {
    __ftl_adl_swap(*b, *c);
    if (cmp(*b, *a)) __ftl_adl_swap(*a, *b);
  }
}
template <class T, class C> void __ftl_place_pivot(T* lo, T* hi, C& cmp) {
  long n = hi - lo;
  T* mid = lo + n / 2;
  T* below = lo + n / 4;
  T* above = hi - 1 - n / 4;
  if (n >= 128) {
    long s = n / 16;
    __ftl_order3(below - s, below, below + s, cmp);
    __ftl_order3(mid - s, mid, mid + s, cmp);
    __ftl_order3(above - s, above, above + s, cmp);
  }
  __ftl_order3(below, mid, above, cmp);
  __ftl_adl_swap(*above, hi[-1]);
  __ftl_adl_swap(*below, lo[1]);
  __ftl_adl_swap(*mid, *lo);
}
template <class T, class P, class C> T* __ftl_hoare_split(T* lo, T* hi, P& pv, C& cmp) {
  T* up = lo + 1;
  T* down = hi - 1;
  for (;;) {
    do ++up; while (cmp(*up, pv));
    do --down; while (cmp(pv, *down));
    if (up >= down) break;
    __ftl_adl_swap(*up, *down);
  }
  __ftl_adl_swap(*lo, *down);
  return down;
}
template <class T, class C> T* __ftl_partition_step(T* lo, T* hi, C& cmp) {
  __ftl_place_pivot(lo, hi, cmp);
  if constexpr (is_trivially_copyable_v<T> && is_trivially_copy_constructible_v<T> && sizeof(T) <= 16) {
    T pv = *lo;
    return __ftl_hoare_split(lo, hi, pv, cmp);
  } else {
    return __ftl_hoare_split(lo, hi, *lo, cmp);
  }
}
template <class T, class C> void __ftl_intro_sort(T* lo, T* hi, long budget, C& cmp) {
  while (hi - lo > __ftl_sort_cut) {
    if (budget-- == 0) {
      __ftl_heap_build<T>(lo, hi - lo, cmp);
      __ftl_heap_drain<T>(lo, hi - lo, cmp);
      return;
    }
    T* p = __ftl_partition_step(lo, hi, cmp);
    if (p - lo < hi - p) {
      __ftl_intro_sort(lo, p, budget, cmp);
      lo = p + 1;
    } else {
      __ftl_intro_sort(p + 1, hi, budget, cmp);
      hi = p;
    }
  }
  __ftl_insert_sort(lo, hi, cmp);
}
template <class A, class B> void __ftl_sort_pairs(pair<A, B>* a, long n, bool desc) {
  typedef make_unsigned_t<A> UA;
  typedef make_unsigned_t<B> UB;
  constexpr int bb = 8 * (int)sizeof(B);
  constexpr unsigned long sa = is_signed_v<A> ? 1UL << (8 * sizeof(A) - 1) : 0;
  constexpr unsigned long sb = is_signed_v<B> ? 1UL << (bb - 1) : 0;
  unsigned long* k = (unsigned long*)(void*)a;
  for (long i = 0; i < n; i++) {
    unsigned long x = (((unsigned long)(UA)a[i].first ^ sa) << bb) | ((unsigned long)(UB)a[i].second ^ sb);
    memcpy(k + i, &x, 8);
  }
  if (!__ftl_radix11_u64(k, n)) __ftl_qsort_u64(k, n);
  if (desc)
    for (long i = 0, j = n - 1; i < j; i++, (void)j--) {
      unsigned long x, y;
      memcpy(&x, k + i, 8);
      memcpy(&y, k + j, 8);
      memcpy(k + i, &y, 8);
      memcpy(k + j, &x, 8);
    }
  for (long i = 0; i < n; i++) {
    unsigned long x;
    memcpy(&x, k + i, 8);
    a[i].second = (B)(UB)(x ^ sb);
    a[i].first = (A)(UA)((x >> bb) ^ sa);
  }
}
template <class T, class C>
void __ftl_sort_cmp(T* first, T* last, C cmp) {
  long n = last - first;
  if (n < 2) return;
  if constexpr (__ftl_radix_pair<T>) {
    constexpr bool lt = is_same_v<C, less<T>> || is_same_v<C, less<void>>;
    constexpr bool gt = is_same_v<C, greater<T>> || is_same_v<C, greater<void>>;
    if constexpr (lt || gt) {
      if (n >= 2048) {
        __ftl_sort_pairs(first, n, gt);
        return;
      }
    }
  }
  long lg = 63 - __builtin_clzl((unsigned long)n);
  __ftl_intro_sort(first, last, 2 * lg, cmp);
}
template <class T>
void __ftl_sort_lt(T* first, T* last) { __ftl_sort_cmp(first, last, less<T>()); }
