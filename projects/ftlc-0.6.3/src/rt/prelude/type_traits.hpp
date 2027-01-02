// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section locale iomanip
inline bool (*__ftl_loc_put_time)(ostream& os, const tm* t, const char* fmt);
//@section iomanip
struct __ftl_put_time {
  const tm* t;
  const char* fmt;
};
inline __ftl_put_time put_time(const tm* t, const char* fmt) { return __ftl_put_time{t, fmt}; }
inline ostream& operator<<(ostream& os, const __ftl_put_time& p) {
  if (__ftl_loc_put_time && __ftl_loc_put_time(os, p.t, p.fmt)) return os;
  char buf[512];
  unsigned long n = strftime(buf, sizeof buf, p.fmt, p.t);
  if (n || !*p.fmt) return os.write(buf, (long)n);
  for (string b(1024, 0); b.size() <= 65536; b.resize(b.size() * 2))
    if ((n = strftime(&b[0], b.size(), p.fmt, p.t))) return os.write(b.data(), (long)n);
  return os;
}
//@section iomanip filesystem
struct __ftl_quoted {
  string text;
  char delim, esc;
};
template <class S> struct __ftl_quoted_in : __ftl_quoted {
  S* target;
};
template <class C> requires(is_same_v<C, char>) __ftl_quoted quoted(const C* s, C delim = '"', C esc = '\\') {
  return __ftl_quoted{s, delim, esc};
}
template <class C, class Tr, class A> requires(is_same_v<C, char>)
__ftl_quoted quoted(const basic_string<C, Tr, A>& s, C delim = '"', C esc = '\\') {
  return __ftl_quoted{string(s.data(), s.size()), delim, esc};
}
template <class C, class Tr, class A> requires(is_same_v<C, char>)
__ftl_quoted_in<basic_string<C, Tr, A>> quoted(basic_string<C, Tr, A>& s, C delim = '"', C esc = '\\') {
  return {{string(s.data(), s.size()), delim, esc}, &s};
}
template <class SV> requires(is_same_v<SV, string_view>) __ftl_quoted quoted(SV s, char delim = '"', char esc = '\\') {
  return __ftl_quoted{string(s.data(), s.size()), delim, esc};
}
inline ostream& operator<<(ostream& os, const __ftl_quoted& q) {
  string r;
  r += q.delim;
  for (char c : q.text) {
    if (c == q.delim || c == q.esc) r += q.esc;
    r += c;
  }
  r += q.delim;
  return os << r;
}
template <class S> ostream& operator<<(ostream& os, const __ftl_quoted_in<S>& q) {
  return os << __ftl_quoted{string(q.target->data(), q.target->size()), q.delim, q.esc};
}
template <class Q> requires is_same_v<Q, __ftl_quoted> istream& operator>>(istream& is, const Q&) {
  static_assert(sizeof(Q) == 0, "std::quoted: reading needs a modifiable std::string, not a const string or a string_view");
  return is;
}
template <class S> istream& operator>>(istream& is, const __ftl_quoted_in<S>& q) {
  char c;
  if (!(is >> c)) return is;
  if (c != q.delim) {
    is.unget();
    return is >> *q.target;
  }
  q.target->clear();
  while (is.get(c)) {
    if (c == q.esc ? !is.get(c) : c == q.delim) break;
    q.target->push_back(c);
  }
  return is;
}
//@section *
template <class T, T v> struct integral_constant {
  static constexpr T value = v;
  using value_type = T;
  using type = integral_constant;
  constexpr operator T() const { return v; }
  constexpr T operator()() const { return v; }
};
using true_type = integral_constant<bool, true>;
using false_type = integral_constant<bool, false>;
template <bool B> using bool_constant = integral_constant<bool, B>;
template <class T> struct is_integral : bool_constant<is_integral_v<T>> {};
template <class T> struct is_floating_point : bool_constant<is_floating_point_v<T>> {};
template <class T> struct is_arithmetic : bool_constant<is_arithmetic_v<T>> {};
template <class T> struct is_pointer : bool_constant<is_pointer_v<T>> {};
template <class T> struct is_class : bool_constant<is_class_v<T>> {};
template <class T> struct is_signed : bool_constant<is_signed_v<T>> {};
template <class T> struct is_unsigned : bool_constant<is_unsigned_v<T>> {};
template <class T> struct is_void : bool_constant<is_void_v<T>> {};
template <class T> struct is_enum : bool_constant<is_enum_v<T>> {};
template <class It> concept __ftl_iter_arg = requires(It i) { *i; ++i; i != i; };
template <class T> struct is_reference : bool_constant<is_reference_v<T>> {};
template <class T> struct is_array : bool_constant<is_array_v<T>> {};
template <class T> struct is_const : bool_constant<is_const_v<T>> {};
template <class T> struct is_fundamental : bool_constant<is_fundamental_v<T>> {};
template <class T> struct is_scalar : bool_constant<is_scalar_v<T>> {};
template <class T> struct is_lvalue_reference : bool_constant<is_lvalue_reference_v<T>> {};
template <class T> struct is_rvalue_reference : bool_constant<is_rvalue_reference_v<T>> {};
template <class T> struct is_trivially_copyable : bool_constant<is_trivially_copyable_v<T>> {};
template <class T> struct is_trivially_copy_constructible : bool_constant<is_trivially_copy_constructible_v<T>> {};
template <class T> struct is_trivially_move_constructible : bool_constant<is_trivially_move_constructible_v<T>> {};
template <class T> struct is_trivially_copy_assignable : bool_constant<is_trivially_copy_assignable_v<T>> {};
template <class T> struct is_trivially_move_assignable : bool_constant<is_trivially_move_assignable_v<T>> {};
template <class T> struct is_trivial : bool_constant<is_trivial_v<T>> {};
template <class T> struct is_trivially_destructible : bool_constant<is_trivially_destructible_v<T>> {};
template <class T> struct is_trivially_default_constructible : bool_constant<is_trivially_default_constructible_v<T>> {};
template <class T> struct is_nothrow_move_constructible : bool_constant<is_nothrow_move_constructible_v<T>> {};
template <class T> struct is_nothrow_copy_constructible : bool_constant<is_nothrow_copy_constructible_v<T>> {};
template <class T> struct is_nothrow_default_constructible : bool_constant<is_nothrow_default_constructible_v<T>> {};
template <class T> struct is_nothrow_destructible : bool_constant<is_nothrow_destructible_v<T>> {};
template <class T> struct is_nothrow_move_assignable : bool_constant<is_nothrow_move_assignable_v<T>> {};
template <class T> struct is_nothrow_copy_assignable : bool_constant<is_nothrow_copy_assignable_v<T>> {};
template <class T> struct is_default_constructible : bool_constant<is_default_constructible_v<T>> {};
template <class T> struct is_copy_constructible : bool_constant<is_copy_constructible_v<T>> {};
template <class T> struct is_move_constructible : bool_constant<is_move_constructible_v<T>> {};
template <class T> struct is_destructible : bool_constant<is_destructible_v<T>> {};
template <class T> struct is_copy_assignable : bool_constant<is_copy_assignable_v<T>> {};
template <class T> struct is_move_assignable : bool_constant<is_move_assignable_v<T>> {};
template <class T> struct is_empty : bool_constant<is_empty_v<T>> {};
template <class T> struct is_polymorphic : bool_constant<is_polymorphic_v<T>> {};
template <class T> struct is_union : bool_constant<is_union_v<T>> {};
template <class T> struct is_object : bool_constant<is_object_v<T>> {};
template <class T> struct is_member_pointer : bool_constant<is_member_pointer_v<T>> {};
template <class T> struct is_member_object_pointer : bool_constant<is_member_object_pointer_v<T>> {};
template <class T> struct is_member_function_pointer : bool_constant<is_member_function_pointer_v<T>> {};
template <class T> struct is_function : bool_constant<is_function_v<T>> {};
template <class T> struct is_standard_layout : bool_constant<is_standard_layout_v<T>> {};
template <class T> inline constexpr bool is_pod_v = __is_pod(T);
template <class T> struct is_pod : bool_constant<is_pod_v<T>> {};
template <class T> struct is_final : bool_constant<is_final_v<T>> {};
template <class T> struct is_abstract : bool_constant<is_abstract_v<T>> {};
template <class T> struct is_null_pointer : bool_constant<is_null_pointer_v<T>> {};
template <class T> struct is_compound : bool_constant<is_compound_v<T>> {};
template <class T> struct is_bounded_array : bool_constant<is_bounded_array_v<T>> {};
template <class T> struct is_unbounded_array : bool_constant<is_unbounded_array_v<T>> {};
template <class T> struct is_volatile : bool_constant<is_volatile_v<T>> {};
template <class T> struct has_unique_object_representations : bool_constant<has_unique_object_representations_v<T>> {};
template <class T> struct has_virtual_destructor : bool_constant<has_virtual_destructor_v<T>> {};
template <class T> struct is_aggregate : bool_constant<is_aggregate_v<T>> {};
template <class T> struct is_scoped_enum : bool_constant<is_scoped_enum_v<T>> {};
template <class T> struct is_implicit_lifetime : bool_constant<is_implicit_lifetime_v<T>> {};
template <class T, class U> struct is_same : bool_constant<is_same_v<T, U>> {};
template <class T, class U> struct is_base_of : bool_constant<is_base_of_v<T, U>> {};
template <class T, class U> struct is_convertible : bool_constant<is_convertible_v<T, U>> {};
template <class T, class U> struct is_assignable : bool_constant<is_assignable_v<T, U>> {};
template <class T, class U> struct is_nothrow_assignable : bool_constant<is_nothrow_assignable_v<T, U>> {};
template <class T, class... A> struct is_constructible : bool_constant<is_constructible_v<T, A...>> {};
template <class T, class... A> struct is_nothrow_constructible : bool_constant<is_nothrow_constructible_v<T, A...>> {};
template <bool B, class T = void> struct enable_if {};
template <class T> struct enable_if<true, T> { using type = T; };
template <bool B, class T = void> using enable_if_t = typename enable_if<B, T>::type;
template <bool B, class T, class F> struct conditional { using type = T; };
template <class T, class F> struct conditional<false, T, F> { using type = F; };
template <bool B, class T, class F> using conditional_t = typename conditional<B, T, F>::type;
template <class T> using remove_reference_t = typename remove_reference<T>::type;
template <class T> struct remove_const { using type = T; };
template <class T> struct remove_const<const T> { using type = T; };
template <class T> struct remove_volatile { using type = T; };
template <class T> struct remove_volatile<volatile T> { using type = T; };
template <class T> struct remove_cv { using type = T; };
template <class T> struct remove_cv<const T> { using type = T; };
template <class T> struct remove_cv<volatile T> { using type = T; };
template <class T> struct remove_cv<const volatile T> { using type = T; };
template <class T> using remove_cv_t = typename remove_cv<T>::type;
template <class T> using remove_const_t = typename remove_const<T>::type;
template <class T> using remove_volatile_t = typename remove_volatile<T>::type;
template <class T> struct remove_cvref : remove_cv<T> {};
template <class T> struct remove_cvref<T&> : remove_cv<T> {};
template <class T> struct remove_cvref<T&&> : remove_cv<T> {};
template <class T> using remove_cvref_t = typename remove_cvref<T>::type;
template <class T> struct add_const { using type = const T; };
template <class T> struct add_volatile { using type = volatile T; };
template <class T> struct add_cv { using type = const volatile T; };
template <class T> using add_volatile_t = volatile T;
template <class T> using add_cv_t = const volatile T;
template <class T> struct type_identity { using type = T; };
template <class T> using type_identity_t = typename type_identity<T>::type;
template <class T> struct __ftl_decay { using type = typename remove_cv<T>::type; };
template <class T, unsigned long N> struct __ftl_decay<T[N]> { using type = T*; };
template <class T> struct __ftl_decay<T[]> { using type = T*; };
template <class R, class... A> struct __ftl_decay<R(A...)> { using type = R (*)(A...); };
template <class R, class... A> struct __ftl_decay<R(A...) noexcept> { using type = R (*)(A...) noexcept; };
template <class R, class... A> struct __ftl_decay<R(A..., ...)> { using type = R (*)(A..., ...); };
template <class R, class... A> struct __ftl_decay<R(A..., ...) noexcept> { using type = R (*)(A..., ...) noexcept; };
template <class T> struct decay { using type = typename __ftl_decay<typename remove_reference<T>::type>::type; };
template <class T> using decay_t = typename decay<T>::type;
template <class...> using void_t = void;
template <class T> constexpr bool __ftl_zero_default_v = false;
template <class T, class = void> struct __ftl_add_ptr { using type = T; };
template <class T> struct __ftl_add_ptr<T, void_t<T*>> { using type = T*; };
template <class T> struct add_pointer : __ftl_add_ptr<typename remove_reference<T>::type> {};
template <class T> using add_pointer_t = typename add_pointer<T>::type;
template <class T, class = void> struct __ftl_add_lref { using type = T; };
template <class T> requires(!is_void_v<T>) struct __ftl_add_lref<T, void_t<T&>> { using type = T&; };
template <class T, class = void> struct __ftl_add_rref { using type = T; };
template <class T> requires(!is_void_v<T>) struct __ftl_add_rref<T, void_t<T&&>> { using type = T&&; };
template <class T> struct add_lvalue_reference : __ftl_add_lref<T> {};
template <class T> struct add_rvalue_reference : __ftl_add_rref<T> {};
template <class T> using add_lvalue_reference_t = typename __ftl_add_lref<T>::type;
template <class T> using add_rvalue_reference_t = typename __ftl_add_rref<T>::type;
template <class T> using add_const_t = const T;
template <class T> struct remove_pointer { using type = T; };
template <class T> struct remove_pointer<T*> { using type = T; };
template <class T> struct remove_pointer<T* const> { using type = T; };
template <class T> struct remove_pointer<T* volatile> { using type = T; };
template <class T> struct remove_pointer<T* const volatile> { using type = T; };
template <class T> using remove_pointer_t = typename remove_pointer<T>::type;
template <class T> struct remove_extent { using type = T; };
template <class T, unsigned long N> struct remove_extent<T[N]> { using type = T; };
template <class T> struct remove_extent<T[]> { using type = T; };
template <class T> using remove_extent_t = typename remove_extent<T>::type;
template <unsigned long Len, unsigned long Align = 16> struct aligned_storage {
  struct type { alignas(Align) unsigned char __data[Len]; };
};
template <unsigned long Len, unsigned long Align = 16> using aligned_storage_t = typename aligned_storage<Len, Align>::type;
template <unsigned long Len, class... T> struct aligned_union {
  static constexpr unsigned long __size() { unsigned long m = Len; ((m = sizeof(T) > m ? sizeof(T) : m), ...); return m; }
  static constexpr unsigned long __align() { unsigned long a = 1; ((a = alignof(T) > a ? alignof(T) : a), ...); return a; }
  static constexpr unsigned long alignment_value = __align();
  struct type { alignas(alignment_value) unsigned char __data[__size()]; };
};
template <unsigned long Len, class... T> using aligned_union_t = typename aligned_union<Len, T...>::type;
template <class T> struct remove_all_extents { using type = T; };
template <class T> struct remove_all_extents<T[]> { using type = typename remove_all_extents<T>::type; };
template <class T, unsigned long N> struct remove_all_extents<T[N]> { using type = typename remove_all_extents<T>::type; };
template <class T> using remove_all_extents_t = typename remove_all_extents<T>::type;
template <class T> struct rank : integral_constant<unsigned long, 0> {};
template <class T> struct rank<T[]> : integral_constant<unsigned long, rank<T>::value + 1> {};
template <class T, unsigned long N> struct rank<T[N]> : integral_constant<unsigned long, rank<T>::value + 1> {};
template <class T> inline constexpr unsigned long rank_v = rank<T>::value;
template <class T, unsigned I = 0> struct extent : integral_constant<unsigned long, 0> {};
template <class T> struct extent<T[], 0> : integral_constant<unsigned long, 0> {};
template <class T, unsigned I> struct extent<T[], I> : extent<T, I - 1> {};
template <class T, unsigned long N> struct extent<T[N], 0> : integral_constant<unsigned long, N> {};
template <class T, unsigned long N, unsigned I> struct extent<T[N], I> : extent<T, I - 1> {};
template <class T, unsigned I = 0> inline constexpr unsigned long extent_v = extent<T, I>::value;
template <class T> struct alignment_of : integral_constant<unsigned long, alignof(T)> {};
template <class T> inline constexpr unsigned long alignment_of_v = alignof(T);
template <class... B> struct conjunction : true_type {};
template <class B> struct conjunction<B> : B {};
template <bool Go, class B, template <class...> class J, class... R> struct __ftl_junc { using type = B; };
template <class B, template <class...> class J, class... R> struct __ftl_junc<true, B, J, R...> { using type = J<R...>; };
template <class B, class... R> struct conjunction<B, R...> : __ftl_junc<bool(B::value), B, conjunction, R...>::type {};
template <class... B> inline constexpr bool conjunction_v = conjunction<B...>::value;
template <class... B> struct disjunction : false_type {};
template <class B> struct disjunction<B> : B {};
template <class B, class... R> struct disjunction<B, R...> : __ftl_junc<!bool(B::value), B, disjunction, R...>::type {};
template <class... B> inline constexpr bool disjunction_v = disjunction<B...>::value;
template <class B> struct negation : bool_constant<!bool(B::value)> {};
template <class B> inline constexpr bool negation_v = !bool(B::value);
template <class T, bool = is_enum_v<T>> struct __ftl_mk_sign { using type = T; };
template <class T> struct make_signed : __ftl_mk_sign<T> {};
template <> struct make_signed<char> { using type = signed char; };
template <> struct make_signed<unsigned char> { using type = signed char; };
template <> struct make_signed<unsigned short> { using type = short; };
template <> struct make_signed<unsigned int> { using type = int; };
template <> struct make_signed<unsigned long> { using type = long; };
template <> struct make_signed<unsigned long long> { using type = long long; };
template <> struct make_signed<unsigned __int128> { using type = __int128; };
template <> struct make_signed<wchar_t> { using type = int; };
template <> struct make_signed<char8_t> { using type = signed char; };
template <> struct make_signed<char16_t> { using type = short; };
template <> struct make_signed<char32_t> { using type = int; };
template <class T> struct make_signed<const T> { using type = const typename make_signed<T>::type; };
template <class T> struct make_signed<volatile T> { using type = volatile typename make_signed<T>::type; };
template <class T> struct make_signed<const volatile T> { using type = const volatile typename make_signed<T>::type; };
template <class T> using make_signed_t = typename make_signed<T>::type;
template <class T, bool = is_enum_v<T>> struct __ftl_mk_unsign { using type = T; };
template <class T> struct make_unsigned : __ftl_mk_unsign<T> {};
template <> struct make_unsigned<char> { using type = unsigned char; };
template <> struct make_unsigned<signed char> { using type = unsigned char; };
template <> struct make_unsigned<short> { using type = unsigned short; };
template <> struct make_unsigned<int> { using type = unsigned int; };
template <> struct make_unsigned<long> { using type = unsigned long; };
template <> struct make_unsigned<long long> { using type = unsigned long long; };
template <> struct make_unsigned<__int128> { using type = unsigned __int128; };
template <> struct make_unsigned<wchar_t> { using type = unsigned int; };
template <> struct make_unsigned<char8_t> { using type = unsigned char; };
template <> struct make_unsigned<char16_t> { using type = unsigned short; };
template <> struct make_unsigned<char32_t> { using type = unsigned int; };
template <class T> struct make_unsigned<const T> { using type = const typename make_unsigned<T>::type; };
template <class T> struct make_unsigned<volatile T> { using type = volatile typename make_unsigned<T>::type; };
template <class T> struct make_unsigned<const volatile T> { using type = const volatile typename make_unsigned<T>::type; };
template <class T> using make_unsigned_t = typename make_unsigned<T>::type;
template <unsigned long N> using __ftl_int_of = conditional_t<N == 1, signed char, conditional_t<N == 2, short, conditional_t<N == 4, int, conditional_t<N == 8, long, __int128>>>>;
template <class T> struct __ftl_mk_sign<T, true> { using type = typename make_signed<__ftl_int_of<sizeof(T)>>::type; };
template <class T> struct __ftl_mk_unsign<T, true> { using type = typename make_unsigned<__ftl_int_of<sizeof(T)>>::type; };
template <class T> add_rvalue_reference_t<T> declval() noexcept {
  if constexpr (!is_void_v<T>) return static_cast<T&&>(*(typename remove_reference<T>::type*)nullptr);
}
template <class... T> struct common_type {};
template <class T> struct common_type<T> : common_type<T, T> {};
template <class X, class Y> auto __ftl_cond_res_f() -> decltype(false ? declval<X (&)()>()() : declval<Y (&)()>()());
template <class F> struct __ftl_fn_ret {};
template <class R> struct __ftl_fn_ret<R()> { using type = R; };
template <class X, class Y> using __ftl_cond_res = typename __ftl_fn_ret<decltype(__ftl_cond_res_f<X, Y>)>::type;
template <class A, class B> struct __ftl_ct3 {};
template <class A, class B> requires requires { typename __ftl_cond_res<const A&, const B&>; }
struct __ftl_ct3<A, B> { using type = decay_t<__ftl_cond_res<const A&, const B&>>; };
template <class A, class B> struct __ftl_ct2 : __ftl_ct3<A, B> {};
template <class A, class B> requires requires { false ? declval<A>() : declval<B>(); }
struct __ftl_ct2<A, B> { using type = decay_t<decltype(false ? declval<A>() : declval<B>())>; };
template <class A, class B> struct common_type<A, B>
    : conditional_t<is_same_v<A, decay_t<A>> && is_same_v<B, decay_t<B>>, __ftl_ct2<A, B>, common_type<decay_t<A>, decay_t<B>>> {};
template <class A, class B> requires is_same_v<remove_cv_t<A>, remove_cv_t<B>> struct common_type<A*, B*> {
  using __c = conditional_t<is_const_v<A> || is_const_v<B>, const remove_cv_t<A>, remove_cv_t<A>>;
  using type = conditional_t<is_volatile_v<A> || is_volatile_v<B>, volatile __c, __c>*;
};
template <class A, class B, class C, class... R> requires requires { typename common_type<A, B>::type; }
struct common_type<A, B, C, R...> : common_type<typename common_type<A, B>::type, C, R...> {};
template <class... T> using common_type_t = typename common_type<T...>::type;
//@section chrono ratio filesystem
template <class A, class B> constexpr bool __ftl_same_tmpl = false;
template <template <class...> class T, class... X, class... Y> constexpr bool __ftl_same_tmpl<T<X...>, T<Y...>> = true;
template <class A, class B> requires __ftl_same_tmpl<A, typename A::template __ftl_dur_common<A>>
  && __ftl_same_tmpl<B, typename A::template __ftl_dur_common<B>>
struct common_type<A, B> { using type = typename A::template __ftl_dur_common<B>; };
template <class A, class B> requires __ftl_same_tmpl<A, typename A::template __ftl_tp_common<A>>
  && __ftl_same_tmpl<B, typename A::template __ftl_tp_common<B>> && is_same_v<typename A::clock, typename B::clock>
struct common_type<A, B> { using type = typename A::template __ftl_tp_common<B>; };
//@section *
template <class T> inline constexpr bool __ftl_tuple_like = false;
template <class T> inline constexpr bool __ftl_tuple_like<const T> = __ftl_tuple_like<T>;
template <class T> inline constexpr bool __ftl_tuple_like<volatile T> = __ftl_tuple_like<T>;
template <class T> inline constexpr bool __ftl_tuple_like<const volatile T> = __ftl_tuple_like<T>;
template <class... Ts> inline constexpr bool __ftl_tuple_like<tuple<Ts...>> = true;
template <class A, class B> inline constexpr bool __ftl_tuple_like<pair<A, B>> = true;
template <class T, unsigned long N> struct array;
template <class T, unsigned long N> inline constexpr bool __ftl_tuple_like<array<T, N>> = true;
template <class T> requires requires { typename T::__ftl_subrange; } inline constexpr bool __ftl_tuple_like<T> = true;
template <class T> struct tuple_size;
template <class T> requires __ftl_tuple_like<T> struct tuple_size<T> : integral_constant<unsigned long, __ftl_tuple_size<T>> {};
template <class T> requires((is_const_v<T> || is_volatile_v<T>) && !__ftl_tuple_like<T> && requires { tuple_size<remove_cv_t<T>>::value; })
struct tuple_size<T> : integral_constant<unsigned long, tuple_size<remove_cv_t<T>>::value> {};
template <unsigned long I, class T> struct tuple_element {};
template <unsigned long I, class T> requires requires { typename T::__ftl_subrange; }
struct tuple_element<I, T> { using type = remove_cvref_t<decltype(get<I>(declval<T&>()))>; };
template <unsigned long I, class T> struct tuple_element<I, const T> { using type = const typename tuple_element<I, T>::type; };
template <unsigned long I, class T> struct tuple_element<I, volatile T> { using type = volatile typename tuple_element<I, T>::type; };
template <unsigned long I, class T> struct tuple_element<I, const volatile T> { using type = const volatile typename tuple_element<I, T>::type; };
template <unsigned long I, class T> requires requires { typename T::__ftl_subrange; } struct tuple_element<I, const T> { using type = typename tuple_element<I, T>::type; };
template <unsigned long I, class... Ts> struct tuple_element<I, tuple<Ts...>> { using type = typename __ftl_nth<I, Ts...>::type; };
template <unsigned long I, class T, unsigned long N> struct tuple_element<I, array<T, N>> { using type = T; };
template <class A, class B> struct tuple_element<0, pair<A, B>> { using type = A; };
template <class A, class B> struct tuple_element<1, pair<A, B>> { using type = B; };
template <unsigned long I, class T> using tuple_element_t = typename tuple_element<I, T>::type;
template <class T, T... I> struct integer_sequence {
  using value_type = T;
  static constexpr unsigned long size() { return sizeof...(I); }
};
template <unsigned long... I> using index_sequence = integer_sequence<unsigned long, I...>;
template <class T, T N> struct __ftl_make_seq {};
template <class T, T N> using make_integer_sequence = typename __ftl_make_seq<T, N>::type;
template <unsigned long N> using make_index_sequence = typename __ftl_make_seq<unsigned long, N>::type;
template <class... Ts> using index_sequence_for = typename __ftl_make_seq<unsigned long, sizeof...(Ts)>::type;
template <class F, class Tup, unsigned long... I> constexpr decltype(auto) __ftl_apply(F&& f, Tup&& t, index_sequence<I...>)
    noexcept(noexcept(invoke(static_cast<F&&>(f), std::get<I>(static_cast<Tup&&>(t))...))) {
  return invoke(static_cast<F&&>(f), std::get<I>(static_cast<Tup&&>(t))...);
}
template <class F, class Tup> constexpr decltype(auto) apply(F&& f, Tup&& t)
    noexcept(noexcept(__ftl_apply(static_cast<F&&>(f), static_cast<Tup&&>(t), make_index_sequence<tuple_size_v<remove_cvref_t<Tup>>>{}))) {
  return __ftl_apply(static_cast<F&&>(f), static_cast<Tup&&>(t), make_index_sequence<tuple_size_v<remove_cvref_t<Tup>>>{});
}
template <class T, class Tup, unsigned long... I> T __ftl_from_tuple(Tup&& t, index_sequence<I...>) {
  return T(std::get<I>(static_cast<Tup&&>(t))...);
}
template <class... Ts, unsigned long... I> tuple<remove_cvref_t<Ts>...> __ftl_tup_val(const tuple<Ts...>& t, index_sequence<I...>) {
  return tuple<remove_cvref_t<Ts>...>{get<I>(t)...};
}
template <class V, class... Ts, unsigned long... I> void __ftl_tup_put(V& v, tuple<Ts...> t, index_sequence<I...>) {
  ((void)(get<I>(t) = std::move(get<I>(v))), ...);
}
template <class... Ts> index_sequence_for<Ts...> __ftl_tup_seq(const tuple<Ts...>&) { return {}; }
template <class It, class C> void __ftl_sort_tup(It first, It last, C c) {
  using Q = decltype(__ftl_tup_seq(*first));
  vector<decltype(__ftl_tup_val(*first, Q{}))> tmp;
  for (It i = first; i != last; ++i) tmp.push_back(__ftl_tup_val(*i, Q{}));
  std::sort(tmp.begin(), tmp.end(), c);
  long k = 0;
  for (It i = first; i != last; ++i) __ftl_tup_put(tmp[k++], *i, Q{});
}
template <unsigned long I, class... Ts> decltype(auto) __ftl_tfwd(tuple<Ts...>& t) {
  return static_cast<typename __ftl_nth<I, Ts...>::type&&>(__builtin_ftl_field<I>(t));
}
template <class T, class Tup, unsigned long... I> T __ftl_from_tuple_fwd(Tup& t, index_sequence<I...>) {
  return T(__ftl_tfwd<I>(t)...);
}
template <class T, class Tup> T make_from_tuple(Tup&& t) {
  return __ftl_from_tuple<T>(static_cast<Tup&&>(t), make_index_sequence<tuple_size_v<remove_cvref_t<Tup>>>{});
}
template <class... T> tuple<T&&...> forward_as_tuple(T&&... a) { return tuple<T&&...>{static_cast<T&&>(a)...}; }
template <class T> constexpr void destroy_at(T* p) {
  if constexpr (is_array_v<T>) for (unsigned long i = 0; i < sizeof(T) / sizeof((*p)[0]); ++i) std::destroy_at(*p + i);
  else p->~T();
}
template <class T, class... A>
  requires(!is_function_v<T>
           && (is_class_v<T> ? is_constructible_v<T, A...> || (!is_destructible_v<T> && requires(void* q, A&&... a) { ::new (q) T(static_cast<A&&>(a)...); })
               : is_array_v<T> ? sizeof...(A) <= 1 : requires(void* q, A&&... a) { ::new (q) T(static_cast<A&&>(a)...); }))
constexpr T* construct_at(T* p, A&&... a) { return ::new ((void*)p) T(static_cast<A&&>(a)...); }
template <class It> constexpr void destroy(It first, It last) {
  for (; first != last; ++first) std::destroy_at(&*first);
}
template <class It, class N> constexpr It destroy_n(It first, N n) {
  for (; n > 0; (void)++first, (void)--n) std::destroy_at(&*first);
  return first;
}
//@section *
struct __ftl_add {
  template <class A, class B> auto operator()(A&& a, B&& b) const -> decltype(static_cast<A&&>(a) + static_cast<B&&>(b)) {
    return static_cast<A&&>(a) + static_cast<B&&>(b);
  }
};
struct __ftl_mul {
  template <class A, class B> auto operator()(A&& a, B&& b) const -> decltype(static_cast<A&&>(a) * static_cast<B&&>(b)) {
    return static_cast<A&&>(a) * static_cast<B&&>(b);
  }
};
template <class Op, class T> constexpr int __ftl_int_op_v = 0;
template <class T> constexpr int __ftl_int_op_v<__ftl_add, T> = 2;
template <class T> constexpr int __ftl_int_op_v<__ftl_mul, T> = 2;
template <class T> constexpr int __ftl_int_op_v<plus<>, T> = 2;
template <class T> constexpr int __ftl_int_op_v<multiplies<>, T> = 2;
template <class T> constexpr int __ftl_int_op_v<plus<T>, T> = 2;
template <class T> constexpr int __ftl_int_op_v<multiplies<T>, T> = 2;
template <class T> constexpr int __ftl_int_op_v<bit_and<>, T> = 1;
template <class T> constexpr int __ftl_int_op_v<bit_or<>, T> = 1;
template <class T> constexpr int __ftl_int_op_v<bit_xor<>, T> = 1;
template <class T> constexpr int __ftl_int_op_v<bit_and<T>, T> = 1;
template <class T> constexpr int __ftl_int_op_v<bit_or<T>, T> = 1;
template <class T> constexpr int __ftl_int_op_v<bit_xor<T>, T> = 1;
template <class T, class Op, class X> constexpr bool __ftl_fold_any() {
  if constexpr (is_integral_v<T> && !is_same_v<T, bool> && __ftl_int_op_v<Op, T> != 0
                && requires(Op& op, T& t) { op(declval<X>(), declval<X>()); op(t, declval<X>()); }) {
    using P = remove_cvref_t<decltype(declval<Op&>()(declval<X>(), declval<X>()))>;
    if constexpr (!is_same_v<remove_cvref_t<decltype(declval<Op&>()(declval<T&>(), declval<X>()))>, T>) return false;
    else return is_same_v<P, T> || (__ftl_int_op_v<Op, T> == 2 && is_integral_v<P> && (is_signed_v<P> || sizeof(P) >= sizeof(T)));
  } else return false;
}
template <class It, class T, class Op, class U> T __ftl_transform_reduce(It first, It last, T& init, Op& op, U& u) {
  if constexpr (requires(It i) { i[3]; i - i; i += 4; }
                && !__ftl_fold_any<T, Op, decltype(u(*first))>()) {
    for (; last - first >= 4; first += 4) {
      T v1 = op(u(first[0]), u(first[1]));
      T v2 = op(u(first[2]), u(first[3]));
      T v3 = op(v1, v2);
      init = op(init, v3);
    }
  }
  for (; first != last; ++first) init = op(init, u(*first));
  return static_cast<T&&>(init);
}
template <class I1, class I2, class T, class Op, class M> T __ftl_transform_reduce2(I1 f1, I1 l1, I2 f2, T& init, Op& op, M& m) {
  if constexpr (requires(I1 i, I2 j) { i[3]; j[3]; i - i; i += 4; j += 4; }
                && !__ftl_fold_any<T, Op, decltype(m(*f1, *f2))>()) {
    for (; l1 - f1 >= 4; f1 += 4, f2 += 4) {
      T v1 = op(m(f1[0], f2[0]), m(f1[1], f2[1]));
      T v2 = op(m(f1[2], f2[2]), m(f1[3], f2[3]));
      T v3 = op(v1, v2);
      init = op(init, v3);
    }
  }
  for (; f1 != l1; ++f1, (void)++f2) init = op(init, m(*f1, *f2));
  return static_cast<T&&>(init);
}
struct __ftl_ident { template <class A> A&& operator()(A&& a) const { return static_cast<A&&>(a); } };
template <class It, class T, class Op> T reduce(It first, It last, T init, Op op) {
  __ftl_ident u;
  return __ftl_transform_reduce(first, last, init, op, u);
}
template <class It> auto reduce(It first, It last) {
  __ftl_add op;
  return reduce(first, last, typename iterator_traits<It>::value_type{}, op);
}
template <class I1, class I2, class T> T transform_reduce(I1 f1, I1 l1, I2 f2, T init) {
  __ftl_add op;
  __ftl_mul m;
  T t(static_cast<T&&>(init));
  return __ftl_transform_reduce2(f1, l1, f2, t, op, m);
}
template <class It, class O, class Op, class T> O inclusive_scan(It first, It last, O out, Op op, T init) {
  for (; first != last; ++first) *out++ = init = op(init, *first);
  return out;
}
template <class It, class O, class Op> O inclusive_scan(It first, It last, O out, Op op) {
  if (first != last) {
    typename iterator_traits<It>::value_type init = *first;
    *out++ = init;
    ++first;
    if (first != last) out = inclusive_scan(first, last, out, op, static_cast<decltype(init)&&>(init));
  }
  return out;
}
template <class It, class O> O inclusive_scan(It first, It last, O out) { return inclusive_scan(first, last, out, __ftl_add()); }
template <class It, class O, class T, class Op> O exclusive_scan(It first, It last, O out, T init, Op op) {
  while (first != last) {
    T v = static_cast<T&&>(init);
    init = op(v, *first);
    ++first;
    *out++ = static_cast<T&&>(v);
  }
  return out;
}
template <class It, class O, class T> O exclusive_scan(It first, It last, O out, T init) {
  return exclusive_scan(first, last, out, static_cast<T&&>(init), __ftl_add());
}
template <class It, class O, class R, class U, class T> O transform_inclusive_scan(It first, It last, O out, R op, U tr, T init) {
  for (; first != last; ++first) *out++ = init = op(init, tr(*first));
  return out;
}
template <class It, class O, class R, class U> O transform_inclusive_scan(It first, It last, O out, R op, U tr) {
  if (first != last) {
    auto init = tr(*first);
    *out++ = init;
    ++first;
    if (first != last) out = transform_inclusive_scan(first, last, out, op, tr, static_cast<decltype(init)&&>(init));
  }
  return out;
}
template <class It, class O, class T, class R, class U> O transform_exclusive_scan(It first, It last, O out, T init, R op, U tr) {
  while (first != last) {
    T v = static_cast<T&&>(init);
    init = op(v, tr(*first));
    ++first;
    *out++ = static_cast<T&&>(v);
  }
  return out;
}
template <class It, class N, class F> It for_each_n(It first, N n, F f) {
  if constexpr (!is_integral_v<N>) return for_each_n(first, static_cast<long>(n), f);
  else {
    for (N i = 0; i < n; ++i, (void)++first) f(*first);
    return first;
  }
}
enum class byte : unsigned char {};
template <class I> requires is_integral_v<I> constexpr I to_integer(byte b) { return I((unsigned char)b); }
constexpr byte operator|(byte a, byte b) { return byte((unsigned char)a | (unsigned char)b); }
constexpr byte operator&(byte a, byte b) { return byte((unsigned char)a & (unsigned char)b); }
constexpr byte operator^(byte a, byte b) { return byte((unsigned char)a ^ (unsigned char)b); }
constexpr byte operator~(byte a) { return byte((unsigned char)~(unsigned char)a); }
template <class I> requires is_integral_v<I> constexpr byte operator<<(byte a, I s) { return byte((unsigned char)((unsigned char)a << s)); }
template <class I> requires is_integral_v<I> constexpr byte operator>>(byte a, I s) { return byte((unsigned char)a >> s); }
constexpr byte& operator|=(byte& a, byte b) { return a = a | b; }
constexpr byte& operator&=(byte& a, byte b) { return a = a & b; }
constexpr byte& operator^=(byte& a, byte b) { return a = a ^ b; }
template <class I> requires is_integral_v<I> constexpr byte& operator<<=(byte& a, I s) { return a = a << s; }
template <class I> requires is_integral_v<I> constexpr byte& operator>>=(byte& a, I s) { return a = a >> s; }
template <class T> T* launder(T* p) { return p; }
template <class T> T* __builtin_launder(T* p) { return p; }
template <class T> constexpr T* addressof(T& x) { return (T*)&reinterpret_cast<char&>(x); }
template <class T> const T* addressof(const T&&) = delete;
template <class T> constexpr T* __builtin_addressof(T& x) { return (T*)&reinterpret_cast<char&>(x); }
inline constexpr bool is_constant_evaluated() noexcept { return __builtin_is_constant_evaluated(); }
enum class align_val_t : unsigned long {};
struct default_sentinel_t {};
constexpr default_sentinel_t default_sentinel{};
struct unreachable_sentinel_t {
  template <class I> requires weakly_incrementable<I>
  friend constexpr bool operator==(unreachable_sentinel_t, const I&) noexcept { return false; }
};
constexpr unreachable_sentinel_t unreachable_sentinel{};
template <class T, class U> concept __ftl_same_as = is_same_v<T, U>;
template <class T, class U> concept same_as = __ftl_same_as<T, U> && __ftl_same_as<U, T>;
template <class T> concept integral = is_integral_v<T>;
template <class T> concept signed_integral = integral<T> && is_signed_v<T>;
template <class T> concept unsigned_integral = integral<T> && !signed_integral<T>;
template <class T> concept floating_point = is_floating_point_v<T>;
template <class F, class T> concept convertible_to = is_convertible_v<F, T> && (!is_class_v<T> || is_constructible_v<T, F>);
template <class D, class B>
concept derived_from = is_base_of_v<B, D> && is_convertible_v<const volatile D*, const volatile B*>;
template <class... T> struct common_reference;
template <class T, class U> concept __ftl_crw =
    requires { typename common_reference<T, U>::type; typename common_reference<U, T>::type; }
    && same_as<typename common_reference<T, U>::type, typename common_reference<U, T>::type>
    && convertible_to<T, typename common_reference<T, U>::type> && convertible_to<U, typename common_reference<T, U>::type>;
template <class T, class U> inline constexpr bool __ftl_crw_v = __ftl_crw<T, U>;
template <class T> inline constexpr bool __ftl_crw_v<T&, T&> = true;
template <class T> requires(!is_const_v<T> && !is_function_v<T>) inline constexpr bool __ftl_crw_v<const T&, T&> = true;
template <class T> requires(!is_const_v<T> && !is_function_v<T>) inline constexpr bool __ftl_crw_v<T&, const T&> = true;
template <class T, class U> concept common_reference_with = __ftl_crw_v<T, U>;
template <class T, class U> concept __ftl_cw =
    requires { typename common_type<T, U>::type; typename common_type<U, T>::type; }
    && same_as<typename common_type<T, U>::type, typename common_type<U, T>::type>
    && requires {
         static_cast<typename common_type<T, U>::type>(declval<T>());
         static_cast<typename common_type<T, U>::type>(declval<U>());
       }
    && common_reference_with<add_lvalue_reference_t<const T>, add_lvalue_reference_t<const U>>
    && common_reference_with<add_lvalue_reference_t<typename common_type<T, U>::type>,
                             typename common_reference<add_lvalue_reference_t<const T>, add_lvalue_reference_t<const U>>::type>;
template <class T, class U> inline constexpr bool __ftl_cw_v = __ftl_cw<T, U>;
template <class T, class U> concept common_with = __ftl_cw_v<T, U>;
template <class T> concept destructible = is_nothrow_destructible_v<T>;
template <class T, class... A> concept constructible_from = destructible<T> && is_constructible_v<T, A...>;
template <class T> concept default_initializable = constructible_from<T> && requires { T{}; } && requires { ::new T; };
template <class T> inline constexpr bool __ftl_conv_self_v = is_convertible_v<T, T>;
template <class T> concept move_constructible = constructible_from<T, T> && __ftl_conv_self_v<T>;
template <class T> inline constexpr bool __ftl_copy_ctor_rest_v = is_constructible_v<T, T&> && is_convertible_v<T&, T>
    && is_convertible_v<const T&, T> && is_constructible_v<T, const T> && is_convertible_v<const T, T>;
template <class T> concept copy_constructible = move_constructible<T> && constructible_from<T, const T&> && __ftl_copy_ctor_rest_v<T>;
template <class L, class R> concept assignable_from = is_lvalue_reference_v<L>
    && common_reference_with<const remove_reference_t<L>&, const remove_reference_t<R>&>
    && requires(L l, R&& r) { { l = static_cast<R&&>(r) } -> same_as<L>; };
template <class T> concept __ftl_pair_swap = requires { typename T::__ftl_pair_self; }
    && is_swappable_v<remove_reference_t<decltype((declval<T&>().first))>> && is_swappable_v<remove_reference_t<decltype((declval<T&>().second))>>;
template <class T> inline constexpr bool __ftl_swappable_v = requires(T& a, T& b) { __ftl_own_swap(a, b); }
    || (is_move_constructible_v<T> && is_move_assignable_v<T>) || __ftl_pair_swap<T>;
template <class T, unsigned long N> inline constexpr bool __ftl_swappable_v<T[N]> = __ftl_swappable_v<T>;
template <class T> concept swappable = __ftl_swappable_v<remove_reference_t<T>>;
template <class T> concept __ftl_std_swappable = requires(T& a, T& b) { __ftl_own_swap(a, b); }
    || (!is_unbounded_array_v<T> && __ftl_swappable_v<remove_reference_t<T>> && requires(T& a, T& b) { swap(a, b); });
template <class T, class U> concept __ftl_rswap = requires(T&& a, U&& b) { __ftl_own_swap(static_cast<T&&>(a), static_cast<U&&>(b)); }
    || (is_lvalue_reference_v<T> && is_lvalue_reference_v<U> && is_same_v<T, U> && swappable<T>);
template <class T, class U> concept swappable_with = common_reference_with<T, U>
    && __ftl_rswap<T, T> && __ftl_rswap<U, U> && __ftl_rswap<T, U> && __ftl_rswap<U, T>;
template <class T> concept movable = is_object_v<T> && move_constructible<T> && assignable_from<T&, T>;
template <class T> concept copyable = copy_constructible<T> && movable<T> && assignable_from<T&, T&>
    && assignable_from<T&, const T&> && assignable_from<T&, const T>;
template <class T> concept semiregular = copyable<T> && default_initializable<T>;
template <class T> concept __ftl_boolean_testable =
    convertible_to<T, bool> && requires(T&& t) { { !static_cast<T&&>(t) } -> convertible_to<bool>; };
template <class T> concept equality_comparable = requires(const remove_reference_t<T>& a, const remove_reference_t<T>& b) {
  { a == b } -> __ftl_boolean_testable;
  { a != b } -> __ftl_boolean_testable;
};
template <class T, class U> concept __ftl_weq_with = requires(const remove_reference_t<T>& t, const remove_reference_t<U>& u) {
  { t == u } -> __ftl_boolean_testable;
  { t != u } -> __ftl_boolean_testable;
  { u == t } -> __ftl_boolean_testable;
  { u != t } -> __ftl_boolean_testable;
};
template <class T, class U, class C>
concept __ftl_cmp_common_with = same_as<C, typename common_reference<const U&, const T&>::type>
    && (convertible_to<const T&, const C&> || convertible_to<T, const C&>)
    && (convertible_to<const U&, const C&> || convertible_to<U, const C&>);
template <class T, class U> concept __ftl_eqw_common =
    requires { typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type; }
    && requires { typename common_reference<const remove_cvref_t<T>&, const remove_cvref_t<U>&>::type; }
    && __ftl_cmp_common_with<remove_cvref_t<T>, remove_cvref_t<U>,
                             typename common_reference<const remove_cvref_t<T>&, const remove_cvref_t<U>&>::type>
    && equality_comparable<typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type>;
template <class T, class U> inline constexpr bool __ftl_eqw_common_v = __ftl_eqw_common<T, U>;
template <class T, class U> concept equality_comparable_with = equality_comparable<T> && equality_comparable<U>
    && __ftl_eqw_common_v<T, U> && __ftl_weq_with<T, U>;
template <class T> concept totally_ordered = equality_comparable<T>
    && requires(const remove_reference_t<T>& a, const remove_reference_t<T>& b) {
         { a < b } -> __ftl_boolean_testable;
         { a > b } -> __ftl_boolean_testable;
         { a <= b } -> __ftl_boolean_testable;
         { a >= b } -> __ftl_boolean_testable;
       };
template <class T, class U> concept __ftl_pord_with = requires(const remove_reference_t<T>& t, const remove_reference_t<U>& u) {
  { t < u } -> __ftl_boolean_testable;
  { t > u } -> __ftl_boolean_testable;
  { t <= u } -> __ftl_boolean_testable;
  { t >= u } -> __ftl_boolean_testable;
  { u < t } -> __ftl_boolean_testable;
  { u > t } -> __ftl_boolean_testable;
  { u <= t } -> __ftl_boolean_testable;
  { u >= t } -> __ftl_boolean_testable;
};
template <class T, class U> inline constexpr bool __ftl_tow_common_v =
    totally_ordered<typename common_reference<const remove_reference_t<T>&, const remove_reference_t<U>&>::type>;
template <class T, class U> concept totally_ordered_with = totally_ordered<T> && totally_ordered<U> && equality_comparable_with<T, U>
    && __ftl_tow_common_v<T, U> && __ftl_pord_with<T, U>;
template <class T> concept regular = semiregular<T> && equality_comparable<T>;
template <class T> constexpr bool __ftl_is_refwrap = false;
template <class T> constexpr bool __ftl_is_refwrap<reference_wrapper<T>> = true;
template <class F> using __ftl_callee_t = conditional_t<is_function_v<F>, F*, F>;
template <class M, class O, class... A> concept __ftl_memptr_call =
    (is_member_function_pointer_v<M> && (requires { (declval<O>().*declval<M>())(declval<A>()...); }
        || requires { ((*declval<O>()).*declval<M>())(declval<A>()...); }
        || (__ftl_is_refwrap<remove_cvref_t<O>> && requires { (declval<O>().get().*declval<M>())(declval<A>()...); })))
    || (is_member_object_pointer_v<M> && sizeof...(A) == 0 && (requires { declval<O>().*declval<M>(); }
        || requires { (*declval<O>()).*declval<M>(); } || (__ftl_is_refwrap<remove_cvref_t<O>> && requires { declval<O>().get().*declval<M>(); })));
template <class F, class... A> struct __ftl_memptr_inv : false_type {};
template <class F, class O, class... A> struct __ftl_memptr_inv<F, O, A...>
    : bool_constant<__ftl_memptr_call<remove_cvref_t<F>, O, A...>> {};
template <class F, class... A> concept invocable = (!is_void_v<A> && ...) &&
    ((!is_member_pointer_v<remove_cvref_t<F>> && requires { declval<__ftl_callee_t<F>>()(declval<A>()...); })
    || (is_member_pointer_v<remove_cvref_t<F>> && __ftl_memptr_inv<F, A...>::value));
template <class D, bool C, bool V, int K> struct __ftl_ref_res { using type = D; };
template <class D> struct __ftl_ref_res<D, false, false, 1> { using type = remove_reference_t<D>&; };
template <class D> struct __ftl_ref_res<D, true, false, 1> { using type = const remove_cvref_t<D>&; };
template <class D> struct __ftl_ref_res<D, false, true, 1> { using type = volatile remove_reference_t<D>&; };
template <class D> struct __ftl_ref_res<D, true, true, 1> { using type = const volatile remove_cvref_t<D>&; };
template <class D> struct __ftl_ref_res<D, false, false, 2> { using type = remove_reference_t<D>&&; };
template <class D> struct __ftl_ref_res<D, true, false, 2> { using type = const remove_cvref_t<D>&&; };
template <class D> struct __ftl_ref_res<D, false, true, 2> { using type = volatile remove_reference_t<D>&&; };
template <class D> struct __ftl_ref_res<D, true, true, 2> { using type = const volatile remove_cvref_t<D>&&; };
template <class D, bool C, bool V, int K> using __ftl_ref_res_t = typename __ftl_ref_res<D, C, V, K>::type;
template <class V, class F, class... A> struct __ftl_invoke_res_mp {};
template <class F, class... A> struct __ftl_invoke_res_mp<void_t<decltype(invoke(declval<F>(), declval<A>()...))>, F, A...> {
  using type = __ftl_ref_res_t<decltype(invoke(declval<F>(), declval<A>()...)), __builtin_ftl_const_obj(invoke(declval<F>(), declval<A>()...)),
                               __builtin_ftl_vol_obj(invoke(declval<F>(), declval<A>()...)),
                               __builtin_ftl_lvalue(invoke(declval<F>(), declval<A>()...)) ? 1
                               : __builtin_ftl_xvalue(invoke(declval<F>(), declval<A>()...)) ? 2 : 0>;
};
template <class F, class... A> struct invoke_result : __ftl_invoke_res_mp<void, F, A...> {};
template <class F, class... A> using invoke_result_t = typename invoke_result<F, A...>::type;
template <class S> struct result_of;
template <class F, class... A> struct result_of<F(A...)> : invoke_result<F, A...> {};
template <class S> using result_of_t = typename result_of<S>::type;
template <class F, class... A> constexpr bool is_invocable_v = invocable<F, A...>;
template <class F, class... A> struct is_invocable : bool_constant<is_invocable_v<F, A...>> {};
template <class F, class... A> struct __ftl_invoke_nothrow_mp : bool_constant<noexcept(invoke(declval<F>(), declval<A>()...))> {};
template <class V, class F, class... A> struct __ftl_invoke_nothrow : __ftl_invoke_nothrow_mp<remove_cvref_t<F>, A...> {};
template <class F, class... A>
struct __ftl_invoke_nothrow<void_t<decltype(declval<__ftl_callee_t<F>>()(declval<A>()...))>, F, A...>
    : bool_constant<noexcept(declval<__ftl_callee_t<F>>()(declval<A>()...))> {};
template <bool, class F, class... A> struct __ftl_invoke_nothrow_if : false_type {};
template <class F, class... A> struct __ftl_invoke_nothrow_if<true, F, A...> : __ftl_invoke_nothrow<void, F, A...> {};
template <class F, class... A>
constexpr bool is_nothrow_invocable_v = __ftl_invoke_nothrow_if<is_invocable_v<F, A...>, F, A...>::value;
template <class F, class... A> struct is_nothrow_invocable : bool_constant<is_nothrow_invocable_v<F, A...>> {};
template <class T, class U> constexpr bool __ftl_conv_xref_v = false;
template <class T, class U> constexpr bool __ftl_binds_direct_f() {
  if constexpr (is_class_v<remove_reference_t<U>>)
    return (is_constructible_v<const volatile remove_reference_t<T>&, add_lvalue_reference_t<U>> || __ftl_conv_xref_v<T, U>)
        && (is_reference_v<U> || !is_base_of_v<remove_cvref_t<T>, U>);
  else if constexpr (is_reference_v<U>) return is_convertible_v<remove_reference_t<U>*, remove_reference_t<T>*>;
  else return false;
}
template <class T, class U> inline constexpr bool __ftl_binds_direct = __ftl_binds_direct_f<T, U>();
template <class T, class U> inline constexpr bool reference_constructs_from_temporary_v =
    is_reference_v<T> && is_constructible_v<T, U> && (is_rvalue_reference_v<T> || is_const_v<remove_reference_t<T>>)
    && !__ftl_binds_direct<T, U>;
template <class T, class U> struct reference_constructs_from_temporary : bool_constant<reference_constructs_from_temporary_v<T, U>> {};
template <class T, class U> inline constexpr bool reference_converts_from_temporary_v = reference_constructs_from_temporary_v<T, U> && is_convertible_v<U, T>;
template <class T, class U> struct reference_converts_from_temporary : bool_constant<reference_converts_from_temporary_v<T, U>> {};
template <class T, class R> constexpr bool __ftl_r_elides = !is_reference_v<T> && is_same_v<remove_cv_t<T>, remove_cv_t<R>>;
template <bool, class R, class F, class... A> struct __ftl_invoke_r : false_type {};
template <class R, class F, class... A>
struct __ftl_invoke_r<true, R, F, A...>
    : bool_constant<is_void_v<R> || __ftl_r_elides<invoke_result_t<F, A...>, R>
                    || (is_convertible_v<invoke_result_t<F, A...>, R>
                        && !reference_converts_from_temporary_v<R, invoke_result_t<F, A...>>)> {};
template <class R, class F, class... A> struct is_invocable_r : __ftl_invoke_r<is_invocable_v<F, A...>, R, F, A...> {};
template <class R, class F, class... A> constexpr bool is_invocable_r_v = is_invocable_r<R, F, A...>::value;
template <class F, class... A> concept regular_invocable = invocable<F, A...>;
template <class F, class... A> concept predicate =
    regular_invocable<F, A...> && __ftl_boolean_testable<invoke_result_t<F, A...>>;
template <class R, class T, class U> concept relation = predicate<R, T, T> && predicate<R, U, U> && predicate<R, T, U> && predicate<R, U, T>;
template <class R, class T, class U> concept equivalence_relation = relation<R, T, U>;
template <class R, class T, class U> concept strict_weak_order = relation<R, T, U>;
template <class T> inline constexpr bool is_swappable_v = __ftl_std_swappable<T>;
template <class T> struct is_swappable : bool_constant<__ftl_std_swappable<T>> {};
template <class T, class U> concept __ftl_swap_with =
    requires { swap(declval<T>(), declval<U>()); } && (is_same_v<T, U> || requires { swap(declval<U>(), declval<T>()); });
template <class T, class U> inline constexpr bool is_swappable_with_v = __ftl_swap_with<T, U>;
template <class T, class U> struct is_swappable_with : bool_constant<__ftl_swap_with<T, U>> {};
template <class T, class U, bool = __ftl_swap_with<T, U>> struct __ftl_nothrow_swap_with : false_type {};
template <class T, class U>
struct __ftl_nothrow_swap_with<T, U, true> : bool_constant<noexcept(swap(declval<T>(), declval<U>())) && noexcept(swap(declval<U>(), declval<T>()))> {};
template <class T, class U> inline constexpr bool is_nothrow_swappable_with_v = __ftl_nothrow_swap_with<T, U>::value;
template <class T, class U> struct is_nothrow_swappable_with : bool_constant<__ftl_nothrow_swap_with<T, U>::value> {};
template <class T> inline constexpr bool is_nothrow_swappable_v = is_swappable_v<T> && __ftl_nothrow_swap_with<T&, T&>::value;
template <class T> struct is_nothrow_swappable : bool_constant<is_nothrow_swappable_v<T>> {};
template <class T> void __ftl_conv_to(T) noexcept;
template <class F, class T, bool = is_convertible_v<F, T> && !is_void_v<T>>
struct __ftl_nothrow_conv : bool_constant<is_void_v<F> && is_void_v<T>> {};
template <class F, class T>
struct __ftl_nothrow_conv<F, T, true>
    : bool_constant<noexcept(__ftl_conv_to<T>(declval<F>()))> {};
template <class F, class T> inline constexpr bool is_nothrow_convertible_v = __ftl_nothrow_conv<F, T>::value;
template <class F, class T> struct is_nothrow_convertible : bool_constant<__ftl_nothrow_conv<F, T>::value> {};
template <bool, class R, class F, class... A> struct __ftl_nothrow_r : false_type {};
template <class R, class F, class... A>
struct __ftl_nothrow_r<true, R, F, A...>
    : bool_constant<is_nothrow_invocable_v<F, A...>
                    && (is_void_v<R> || __ftl_r_elides<invoke_result_t<F, A...>, R>
                        || __ftl_nothrow_conv<invoke_result_t<F, A...>, R>::value)> {};
template <class R, class F, class... A> inline constexpr bool is_nothrow_invocable_r_v =
    __ftl_nothrow_r<is_invocable_r_v<R, F, A...>, R, F, A...>::value;
template <class R, class F, class... A> struct is_nothrow_invocable_r : bool_constant<is_nothrow_invocable_r_v<R, F, A...>> {};
template <class T, class... A> inline constexpr bool is_trivially_constructible_v = __is_trivially_constructible(T, A...);
template <class T, class... A> struct is_trivially_constructible : bool_constant<is_trivially_constructible_v<T, A...>> {};
template <class T, class U> inline constexpr bool is_trivially_assignable_v = __is_trivially_assignable(T, U);
template <class T, class U> struct is_trivially_assignable : bool_constant<is_trivially_assignable_v<T, U>> {};
template <class B, class D>
inline constexpr bool is_pointer_interconvertible_base_of_v =
    is_base_of_v<B, D> && (is_standard_layout_v<D> || is_same_v<remove_cv_t<B>, remove_cv_t<D>>);
template <class B, class D> struct is_pointer_interconvertible_base_of : bool_constant<is_pointer_interconvertible_base_of_v<B, D>> {};
template <class S, class M> constexpr bool is_pointer_interconvertible_with_class(M S::*m) noexcept {
  return __builtin_is_pointer_interconvertible_with_class(m);
}
template <class S1, class S2, class M1, class M2>
constexpr bool is_corresponding_member(M1 S1::*m1, M2 S2::*m2) noexcept {
  return __builtin_is_corresponding_member(m1, m2);
}
template <class... T> struct common_reference {};
template <class T> struct common_reference<T> { using type = T; };
template <class F, class T> using __ftl_copycv = conditional_t<is_const_v<F>, conditional_t<is_volatile_v<F>, const volatile T, const T>,
                                                               conditional_t<is_volatile_v<F>, volatile T, T>>;
template <class A> struct __ftl_xref { template <class U> using __q = __ftl_copycv<A, U>; };
template <class A> struct __ftl_xref<A&> { template <class U> using __q = __ftl_copycv<A, U>&; };
template <class A> struct __ftl_xref<A&&> { template <class U> using __q = __ftl_copycv<A, U>&&; };
template <class A, class B> struct __ftl_cref {};
template <class X, class Y> requires(!is_same_v<remove_cv_t<X>, remove_cv_t<Y>>)
    && requires { typename __ftl_cond_res<__ftl_copycv<X, Y>&, __ftl_copycv<Y, X>&>; }
    && is_reference_v<__ftl_cond_res<__ftl_copycv<X, Y>&, __ftl_copycv<Y, X>&>>
struct __ftl_cref<X&, Y&> { using type = __ftl_cond_res<__ftl_copycv<X, Y>&, __ftl_copycv<Y, X>&>; };
template <class X, class Y> requires is_same_v<remove_cv_t<X>, remove_cv_t<Y>>
struct __ftl_cref<X&, Y&> { using type = __ftl_copycv<X, __ftl_copycv<Y, remove_cv_t<X>>>&; };
template <class X, class Y> requires requires { typename __ftl_cref<X&, Y&>::type; }
    && is_convertible_v<X&&, remove_reference_t<typename __ftl_cref<X&, Y&>::type>&&>
    && is_convertible_v<Y&&, remove_reference_t<typename __ftl_cref<X&, Y&>::type>&&>
struct __ftl_cref<X&&, Y&&> { using type = remove_reference_t<typename __ftl_cref<X&, Y&>::type>&&; };
template <class X, class Y> requires requires { typename __ftl_cref<const X&, Y&>::type; }
    && is_convertible_v<X&&, typename __ftl_cref<const X&, Y&>::type>
struct __ftl_cref<X&&, Y&> { using type = typename __ftl_cref<const X&, Y&>::type; };
template <class X, class Y> requires requires { typename __ftl_cref<Y&&, X&>::type; }
struct __ftl_cref<X&, Y&&> { using type = typename __ftl_cref<Y&&, X&>::type; };
template <class T, class U, template <class> class TQ, template <class> class UQ> struct basic_common_reference {};
template <class A, class B> struct __ftl_cref3 : common_type<A, B> {};
template <class A, class B> requires requires { typename __ftl_cond_res<A, B>; }
struct __ftl_cref3<A, B> { using type = __ftl_cond_res<A, B>; };
template <class A, class B> struct __ftl_cref2 : __ftl_cref3<A, B> {};
template <class A, class B> requires requires {
  typename basic_common_reference<remove_cvref_t<A>, remove_cvref_t<B>, __ftl_xref<A>::template __q, __ftl_xref<B>::template __q>::type;
}
struct __ftl_cref2<A, B> {
  using type = typename basic_common_reference<remove_cvref_t<A>, remove_cvref_t<B>, __ftl_xref<A>::template __q,
                                               __ftl_xref<B>::template __q>::type;
};
template <class A, class B> struct __ftl_cref1 : __ftl_cref2<A, B> {};
template <class A, class B> requires is_reference_v<A> && is_reference_v<B> && requires { typename __ftl_cref<A, B>::type; }
    && is_convertible_v<add_pointer_t<A>, add_pointer_t<typename __ftl_cref<A, B>::type>>
    && is_convertible_v<add_pointer_t<B>, add_pointer_t<typename __ftl_cref<A, B>::type>>
struct __ftl_cref1<A, B> { using type = typename __ftl_cref<A, B>::type; };
template <class A, class B> struct common_reference<A, B> : __ftl_cref1<A, B> {};
template <class A, class B, class C, class... R> requires requires { typename common_reference<A, B>::type; }
struct common_reference<A, B, C, R...> : common_reference<typename common_reference<A, B>::type, C, R...> {};
template <class... T> using common_reference_t = typename common_reference<T...>::type;
template <class T> using __ftl_same_q = T;
template <class A, class B, template <class> class AQ, template <class> class BQ>
  requires is_same_v<typename A::__ftl_pair_self, A> && is_same_v<typename B::__ftl_pair_self, B>
struct basic_common_reference<A, B, AQ, BQ> { using type = typename A::template __ftl_pair_with<common_reference, B, AQ, BQ>; };
template <class A, class B> requires is_same_v<typename A::__ftl_pair_self, A> && is_same_v<typename B::__ftl_pair_self, B>
struct common_type<A, B> { using type = typename A::template __ftl_pair_with<common_type, B, __ftl_same_q, __ftl_same_q>; };
//@section tuple functional memory memory_resource scoped_allocator map unordered_map ranges mutex thread future
template <class T, class U> concept __ftl_tuple_pair = __ftl_tuple_like<T> && __ftl_tuple_like<U>
    && is_same_v<T, decay_t<T>> && is_same_v<U, decay_t<U>> && tuple_size_v<T> == tuple_size_v<U>;
template <class T, class U, template <class> class TQ, template <class> class UQ, class I = make_index_sequence<tuple_size_v<T>>>
struct __ftl_tuple_cref {};
template <class T, class U, template <class> class TQ, template <class> class UQ, unsigned long... I>
  requires requires { typename tuple<common_reference_t<TQ<tuple_element_t<I, T>>, UQ<tuple_element_t<I, U>>>...>; }
struct __ftl_tuple_cref<T, U, TQ, UQ, index_sequence<I...>> {
  using type = tuple<common_reference_t<TQ<tuple_element_t<I, T>>, UQ<tuple_element_t<I, U>>>...>;
};
template <class T, class U, class I = make_index_sequence<tuple_size_v<T>>> struct __ftl_tuple_ctype {};
template <class T, class U, unsigned long... I> requires requires { typename tuple<common_type_t<tuple_element_t<I, T>, tuple_element_t<I, U>>...>; }
struct __ftl_tuple_ctype<T, U, index_sequence<I...>> { using type = tuple<common_type_t<tuple_element_t<I, T>, tuple_element_t<I, U>>...>; };
#define __FTL_TUPLE_COMMON(TA, UA, ...)                                                                                \
  template <__VA_ARGS__, template <class> class TQ, template <class> class UQ> requires __ftl_tuple_pair<TA, UA>         \
  struct basic_common_reference<TA, UA, TQ, UQ> : __ftl_tuple_cref<TA, UA, TQ, UQ> {};                                 \
  template <__VA_ARGS__> requires __ftl_tuple_pair<TA, UA> struct common_type<TA, UA> : __ftl_tuple_ctype<TA, UA> {};
__FTL_TUPLE_COMMON(tuple<Ts...>, U, class... Ts, class U)
__FTL_TUPLE_COMMON(T, tuple<Us...>, class T, class... Us)
__FTL_TUPLE_COMMON(tuple<Ts...>, tuple<Us...>, class... Ts, class... Us)
#undef __FTL_TUPLE_COMMON
//@section functional barrier chrono condition_variable execution filesystem future generator memory queue ranges regex stack stop_token thread
template <class R, class T, template <class> class RQ, template <class> class TQ>
concept __ftl_refwrap_cref = requires { typename common_reference_t<typename R::type&, TQ<T>>; }
    && is_reference_v<common_reference_t<typename R::type&, TQ<T>>> && is_convertible_v<RQ<R>, common_reference_t<typename R::type&, TQ<T>>>;
template <class X, class T, template <class> class RQ, template <class> class TQ>
  requires(!__ftl_is_refwrap<T>) && __ftl_refwrap_cref<reference_wrapper<X>, T, RQ, TQ>
struct basic_common_reference<reference_wrapper<X>, T, RQ, TQ> { using type = common_reference_t<X&, TQ<T>>; };
template <class T, class X, template <class> class TQ, template <class> class RQ>
  requires(!__ftl_is_refwrap<T>) && __ftl_refwrap_cref<reference_wrapper<X>, T, RQ, TQ>
struct basic_common_reference<T, reference_wrapper<X>, TQ, RQ> { using type = common_reference_t<X&, TQ<T>>; };
//@section *
template <class T> concept range = __ranges_range<T>;
template <class T> concept sized_range = __ranges_sized_range<T>;
template <class T> concept input_range = __ranges_input_range<T>;
template <class T> concept forward_range = __ranges_forward_range<T>;
template <class T> concept bidirectional_range = __ranges_bidirectional_range<T>;
template <class T> concept random_access_range = __ranges_random_access_range<T>;
template <class T> concept contiguous_range = __ranges_contiguous_range<T>;
template <class I> using iter_reference_t =
    __ftl_ref_res_t<decltype(*declval<I&>()), __builtin_ftl_const_obj(*declval<I&>()), __builtin_ftl_vol_obj(*declval<I&>()),
                    __builtin_ftl_lvalue(*declval<I&>()) ? 1 : __builtin_ftl_xvalue(*declval<I&>()) ? 2 : 0>;
template <class I> struct __ftl_ivt_d {};
template <class I> requires(is_pointer_v<I> && is_object_v<remove_pointer_t<I>>) || is_array_v<I>
    || requires { typename I::__ftl_vt_deref; }
struct __ftl_ivt_d<I> { using type = remove_cvref_t<decltype(*declval<I&>())>; };
template <class I> struct __ftl_ivt : __ftl_ivt_d<I> {};
template <class I> concept __ftl_vt_et_differ = requires { typename I::value_type; typename I::element_type; }
    && !is_same_v<remove_cv_t<typename I::value_type>, remove_cv_t<typename I::element_type>>;
template <class I> requires(is_class_v<I> && requires { typename I::value_type; } && is_object_v<typename I::value_type>
                            && !__ftl_vt_et_differ<I>)
struct __ftl_ivt<I> { using type = remove_cv_t<typename I::value_type>; };
template <class I> requires(is_class_v<I> && __ftl_vt_et_differ<I>) struct __ftl_ivt<I> {};
template <class I> requires(is_class_v<I> && !requires { typename I::value_type; } && requires { typename I::element_type; }
                            && is_object_v<typename I::element_type>)
struct __ftl_ivt<I> { using type = remove_cv_t<typename I::element_type>; };
template <class I> struct __ftl_irt {};
template <class I> requires requires { typename __ftl_ivt<I>::type; } struct __ftl_irt<I> { using value_type = typename __ftl_ivt<I>::type; };
template <class I> struct indirectly_readable_traits : __ftl_irt<I> {};
template <class I> struct indirectly_readable_traits<const I> : indirectly_readable_traits<I> {};
template <class I> using iter_value_t = typename indirectly_readable_traits<remove_cvref_t<I>>::value_type;
template <class I> using iter_common_reference_t = common_reference_t<iter_reference_t<I>, iter_value_t<I>&>;
template <class I> struct __ftl_iter_diff_sub {};
template <class I> requires is_integral_v<decltype(declval<const I&>() - declval<const I&>())>
struct __ftl_iter_diff_sub<I> {
  using difference_type = make_signed_t<decltype(declval<const I&>() - declval<const I&>())>;
};
template <class I> struct incrementable_traits : __ftl_iter_diff_sub<I> {};
template <class T> requires is_object_v<T> struct incrementable_traits<T*> { using difference_type = long; };
template <class I> struct incrementable_traits<const I> : incrementable_traits<I> {};
template <class I> requires(!is_const_v<I> && requires { typename I::difference_type; })
struct incrementable_traits<I> { using difference_type = typename I::difference_type; };
template <class I> using iter_difference_t = typename incrementable_traits<remove_cvref_t<I>>::difference_type;
template <class I> struct __ftl_iter_ptr_m { using type = typename I::pointer; };
template <class I> struct __ftl_iter_ref_m { using type = typename I::reference; };
template <class I> struct __ftl_iter_arrow { using type = void; };
template <class I> requires requires(I& i) { i.operator->(); }
struct __ftl_iter_arrow<I> { using type = decltype(declval<I&>().operator->()); };
template <class T> concept __ftl_can_ref = requires { typename type_identity<T&>::type; } && !is_void_v<T>;
template <class I> concept __ftl_cpp17_iter = copyable<I> && requires(I i) {
  { *i } -> __ftl_can_ref; { ++i } -> same_as<I&>; { *i++ } -> __ftl_can_ref; };
template <class I> concept __ftl_cpp17_in = __ftl_cpp17_iter<I> && equality_comparable<I> && requires {
  typename incrementable_traits<I>::difference_type; typename indirectly_readable_traits<I>::value_type;
  typename common_reference_t<iter_reference_t<I>&&, typename indirectly_readable_traits<I>::value_type&>;
  requires signed_integral<typename incrementable_traits<I>::difference_type> || is_same_v<typename incrementable_traits<I>::difference_type, __int128>; };
template <class I> concept __ftl_cpp17_fwd = __ftl_cpp17_in<I> && constructible_from<I> && is_reference_v<iter_reference_t<I>>
    && same_as<remove_cvref_t<iter_reference_t<I>>, typename indirectly_readable_traits<I>::value_type>
    && requires(I i) { { i++ } -> convertible_to<const I&>; *i++; };
template <class I> concept __ftl_cpp17_bidi = __ftl_cpp17_fwd<I>
    && requires(I i) { { --i } -> same_as<I&>; { i-- } -> convertible_to<const I&>; *i--; };
template <class I> concept __ftl_cpp17_ra = __ftl_cpp17_bidi<I> && totally_ordered<I>
    && requires(I i, typename incrementable_traits<I>::difference_type n) {
         { i += n } -> same_as<I&>; { i -= n } -> same_as<I&>; { i + n } -> same_as<I>; { n + i } -> same_as<I>;
         { i - n } -> same_as<I>; { i - i } -> same_as<decltype(n)>; { i[n] } -> convertible_to<iter_reference_t<I>>; };
template <class I> struct __ftl_iter_cat { using type = typename I::iterator_category; };
template <class I> struct __ftl_iter_dt { using type = typename incrementable_traits<I>::difference_type; };
template <class I> struct __ftl_iter_cat_deduced {
  using type = conditional_t<__ftl_cpp17_ra<I>, random_access_iterator_tag, conditional_t<__ftl_cpp17_bidi<I>,
      bidirectional_iterator_tag, conditional_t<__ftl_cpp17_fwd<I>, forward_iterator_tag, input_iterator_tag>>>;
};
template <class I> struct __ftl_iter_traits_deduced {};
template <class I> requires __ftl_cpp17_iter<I> struct __ftl_iter_traits_deduced<I> {
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = typename conditional_t<requires { typename incrementable_traits<I>::difference_type; },
      __ftl_iter_dt<I>, type_identity<void>>::type;
  using pointer = void;
  using reference = void;
};
template <class I> requires __ftl_cpp17_in<I> struct __ftl_iter_traits_deduced<I> {
  using iterator_category = typename conditional_t<requires { typename I::iterator_category; }, __ftl_iter_cat<I>,
                                                   __ftl_iter_cat_deduced<I>>::type;
  using value_type = typename indirectly_readable_traits<I>::value_type;
  using difference_type = typename incrementable_traits<I>::difference_type;
  using pointer = typename conditional_t<requires { typename I::pointer; }, __ftl_iter_ptr_m<I>, __ftl_iter_arrow<I>>::type;
  using reference = typename conditional_t<requires { typename I::reference; }, __ftl_iter_ref_m<I>,
                                           type_identity<iter_reference_t<I>>>::type;
};
template <class I, class = void> struct __ftl_iter_traits : __ftl_iter_traits_deduced<I> {};

template <class I>
struct __ftl_iter_traits<I, void_t<typename I::iterator_category, typename I::value_type, typename I::difference_type,
                                  typename I::reference>> {
  using iterator_category = typename I::iterator_category;
  using value_type = typename I::value_type;
  using difference_type = typename I::difference_type;
  using pointer = typename conditional_t<requires { typename I::pointer; }, __ftl_iter_ptr_m<I>, type_identity<void>>::type;
  using reference = typename I::reference;
};
template <class I> struct iterator_traits : __ftl_iter_traits<I> {};
template <class T> requires is_object_v<T> struct iterator_traits<T*> {
  using iterator_concept = contiguous_iterator_tag;
  using iterator_category = random_access_iterator_tag;
  using value_type = remove_cv_t<T>;
  using difference_type = long;
  using pointer = T*;
  using reference = T&;
};
template <class It> requires (__ftl_iter_arg<It>) vector(It, It) -> vector<typename iterator_traits<It>::value_type>;
//@section vector
template <class R> vector(from_range_t, R&&) -> vector<__ftl_rv_t<R>>;
template <class R, class A> requires __ftl_alloc_like<A> vector(from_range_t, R&&, A) -> vector<__ftl_rv_t<R>, A>;
template <class It, class A> requires(__ftl_iter_arg<It> && __ftl_alloc_like<A>)
vector(It, It, A) -> vector<typename iterator_traits<It>::value_type, A>;
//@section *
template <class D> concept __ftl_signed_int_like = (is_integral_v<D> && is_signed_v<D>) || is_same_v<D, __int128>;
template <class I> concept weakly_incrementable =
    movable<I> && __ftl_signed_int_like<iter_difference_t<I>> && requires(I i) { { ++i } -> same_as<I&>; i++; };
template <class I> concept input_or_output_iterator =
    weakly_incrementable<I> && requires(I i) { *i; requires !is_void_v<decltype(*i)>; };
template <class I> concept incrementable = regular<I> && weakly_incrementable<I> && requires(I i) { { i++ } -> same_as<I>; };
struct __ftl_no_tag {};
struct __ftl_no_iter { using iterator_concept = void; };
template <class I, class = void> struct __ftl_iter_tag { using type = __ftl_no_tag; };
template <class I> struct __ftl_iter_tag<I, void_t<typename I::iterator_category>> { using type = typename I::iterator_category; };
template <class I> requires(!requires { typename I::iterator_category; } && I::__ftl_in1_v)
struct __ftl_iter_tag<I, void> { using type = input_iterator_tag; };
template <class I, class = void> struct __ftl_iter_concept : __ftl_iter_tag<I> {};
template <class I> struct __ftl_iter_concept<I, void_t<typename I::iterator_concept>> { using type = typename I::iterator_concept; };
template <class I, class Tag> concept __ftl_iter_is =
    is_same_v<typename __ftl_iter_concept<I>::type, __ftl_no_tag> || is_base_of_v<Tag, typename __ftl_iter_concept<I>::type>;
template <class I> concept __ftl_bidi_iter = requires(I i) { *i; ++i; --i; } && __ftl_iter_is<I, bidirectional_iterator_tag>;
template <class I> concept __ftl_tagged = is_class_v<I> && (requires { typename I::iterator_concept; } || requires { typename I::iterator_category; });
template <class I> concept __ftl_void_value = requires { typename I::value_type; } && is_void_v<typename I::value_type>;
template <class I> concept __ftl_rvref_ok = !__builtin_ftl_user_class(*static_cast<I*>(nullptr)) || !__ftl_adl_imove<I>
    || (common_reference_with<iter_reference_t<I>&&, iter_rvalue_reference_t<I>&&>
        && common_reference_with<iter_rvalue_reference_t<I>&&, const iter_value_t<I>&>
        && same_as<iter_rvalue_reference_t<const I>, iter_rvalue_reference_t<I>>);
template <class I> inline constexpr bool __ftl_ind_read_v = !__ftl_void_value<remove_cvref_t<I>> && requires(const I i) { *i; }
    && is_same_v<iter_reference_t<const remove_cvref_t<I>>, iter_reference_t<remove_cvref_t<I>>>
    && (!__ftl_tagged<remove_cvref_t<I>> || requires { typename remove_cvref_t<I>::value_type; }
        || requires { typename remove_cvref_t<I>::element_type; })
    && requires { typename iter_value_t<I>; }
    && common_reference_with<iter_reference_t<remove_cvref_t<I>>&&, iter_value_t<I>&>;
template <class T> requires is_object_v<T> inline constexpr bool __ftl_ind_read_v<T*> = true;
template <class I> concept indirectly_readable = __ftl_ind_read_v<I>;
template <class I> concept input_iterator =
    input_or_output_iterator<I> && indirectly_readable<I> && __ftl_iter_is<I, input_iterator_tag>;
template <class I> concept forward_iterator =
    input_iterator<I> && __ftl_iter_is<I, forward_iterator_tag> && is_default_constructible_v<I>
    && requires(I i) { i == i; { i++ } -> same_as<I>; };
template <class I> concept bidirectional_iterator =
    forward_iterator<I> && __ftl_iter_is<I, bidirectional_iterator_tag> && requires(I i) { { --i } -> same_as<I&>; { i-- } -> same_as<I>; };
template <class I> concept random_access_iterator = bidirectional_iterator<I> && __ftl_iter_is<I, random_access_iterator_tag>
    && sized_sentinel_for<I, I>
    && requires(I i, const I j, const iter_difference_t<I> n) { { j[n] } -> same_as<iter_reference_t<I>>;
         { i += n } -> same_as<I&>; { j + n } -> same_as<I>; { n + j } -> same_as<I>; { i -= n } -> same_as<I&>; { j - n } -> same_as<I>; i - i; }
    && (!__builtin_ftl_user_class(declval<I&>()) || requires(const I j) { j < j; j > j; j <= j; j >= j; });
template <class I> concept contiguous_iterator = random_access_iterator<I> && is_lvalue_reference_v<iter_reference_t<I>>
    && same_as<iter_value_t<I>, remove_cvref_t<iter_reference_t<I>>>
    && requires(const I& i) { { std::to_address(i) } -> same_as<add_pointer_t<iter_reference_t<I>>>; }
                                                 && (is_pointer_v<I> || is_base_of_v<contiguous_iterator_tag, typename __ftl_iter_concept<I>::type>
                                                     || (is_same_v<typename __ftl_iter_concept<I>::type, __ftl_no_tag>
                                                         && is_base_of_v<contiguous_iterator_tag, typename __ftl_iter_concept<iterator_traits<I>>::type>));
template <class I> concept __ftl_contiguous_tr = random_access_iterator<I> && is_lvalue_reference_v<iter_reference_t<I>>
    && same_as<iter_value_t<I>, remove_cvref_t<iter_reference_t<I>>>
    && requires(const I& i) { { std::to_address(i) } -> same_as<add_pointer_t<iter_reference_t<I>>>; }
    && __ftl_iter_is<I, contiguous_iterator_tag>;
template <class O, class T> inline constexpr bool __ftl_ind_write_v = requires(O&& o, T&& t) {
  *o = static_cast<T&&>(t);
  *static_cast<O&&>(o) = static_cast<T&&>(t);
  const_cast<const iter_reference_t<O>&&>(*o) = static_cast<T&&>(t);
  const_cast<const iter_reference_t<O>&&>(*static_cast<O&&>(o)) = static_cast<T&&>(t);
} && is_assignable_v<iter_reference_t<O>, T&&>;
template <class O, class T> requires is_object_v<O> inline constexpr bool __ftl_ind_write_v<O*, T> = is_assignable_v<O&, T&&>;
template <class O, class T> concept indirectly_writable = __ftl_ind_write_v<O, T>;
template <class I, class T> concept output_iterator =
    input_or_output_iterator<I> && indirectly_writable<I, T> && requires(I i, T&& t) { *i++ = static_cast<T&&>(t); };
template <class S> constexpr bool __ftl_in1_it() {
  if constexpr (requires { S::__ftl_in1_v; }) return S::__ftl_in1_v;
  else if constexpr (requires(const S& s) { s.base(); }) return __ftl_in1_it<remove_cvref_t<decltype(declval<const S&>().base())>>();
  else return false;
}
template <class S, class I> concept sentinel_for = input_or_output_iterator<I> && __ftl_weq_with<S, I>
    && requires { requires semiregular<S> || (is_same_v<S, I> && copy_constructible<S> && __ftl_in1_it<S>()); };
template <class S, class I> inline constexpr bool disable_sized_sentinel_for = false;
template <class S, class I> concept sized_sentinel_for = sentinel_for<S, I> && !disable_sized_sentinel_for<remove_cv_t<S>, remove_cv_t<I>>
    && requires(const S& s, const I& i) { { s - i } -> same_as<iter_difference_t<I>>; { i - s } -> same_as<iter_difference_t<I>>; };
template <class X, class Y> inline constexpr bool __ftl_lv_same = is_lvalue_reference_v<X> && is_same_v<X, Y>;
template <class A, class B> concept __ftl_ind_swap =
    (__ftl_lv_same<iter_reference_t<A>, iter_reference_t<B>> && swappable<remove_reference_t<iter_reference_t<A>>>)
    || (!__ftl_lv_same<iter_reference_t<A>, iter_reference_t<B>> && __ftl_rswap<iter_reference_t<A>, iter_reference_t<B>>
        && !(is_lvalue_reference_v<iter_reference_t<A>> && is_lvalue_reference_v<iter_reference_t<B>>));
struct __ftl_iswap_generic;
template <class A, class B> concept __ftl_iswap_ok = __ftl_ind_swap<A, B>
    || (indirectly_movable_storable<A, B> && indirectly_movable_storable<B, A>)
    || requires(const A& a, const B& b) { requires !is_same_v<decltype(iter_swap(a, b)), __ftl_iswap_generic>; };
template <class A, class B = A> concept indirectly_swappable = indirectly_readable<A> && indirectly_readable<B>
    && __ftl_iswap_ok<A, A> && __ftl_iswap_ok<B, B> && __ftl_iswap_ok<A, B> && __ftl_iswap_ok<B, A>;
template <class I> concept permutable = forward_iterator<I> && indirectly_movable_storable<I, I> && indirectly_swappable<I, I>;
template <class I, class R, class P> constexpr bool __ftl_sort_cmp_ok() {
  if constexpr (is_void_v<P>) return requires(I i, R& r) { { invoke(r, *i, *i) } -> convertible_to<bool>; };
  else return requires(I i, R& r, P& p) { { invoke(r, invoke(p, *i), invoke(p, *i)) } -> convertible_to<bool>; };
}
template <class X, class P> struct __ftl_proj_r { using type = invoke_result_t<P&, iter_reference_t<X>>; };
template <class X> struct __ftl_proj_r<X, void> { using type = iter_reference_t<X>; };
template <class X, class P> using __ftl_proj_ref = typename __ftl_proj_r<X, P>::type;
template <class F, class A, class B> concept indirect_binary_predicate =
    indirectly_readable<A> && indirectly_readable<B> && copy_constructible<F> && predicate<F&, iter_reference_t<A>, iter_reference_t<B>>;
template <class A, class B, class R, class P1 = void, class P2 = void> concept indirectly_comparable =
    indirectly_readable<A> && indirectly_readable<B> && copy_constructible<R> && predicate<R&, __ftl_proj_ref<A, P1>, __ftl_proj_ref<B, P2>>;
template <class A, class B, class O, class R = less<>, class P1 = identity, class P2 = identity> concept mergeable =
    input_iterator<A> && input_iterator<B> && weakly_incrementable<O> && indirectly_writable<O, iter_reference_t<A>>
    && indirectly_writable<O, iter_reference_t<B>> && indirect_strict_weak_order<R, projected<A, P1>, projected<B, P2>>;
template <class It, class C = typename iterator_traits<It>::iterator_category> struct __ftl_rev_cat {
  using type = conditional_t<is_base_of_v<random_access_iterator_tag, C>, random_access_iterator_tag, C>;
};
template <class It> struct __ftl_rit_ref { using type = void; using rv = void; };
template <class It> requires requires(It& i) { *i; } struct __ftl_rit_ref<It> {
  using type = iter_reference_t<It>;
  using rv = iter_rvalue_reference_t<It>;
};
template <class It> class reverse_iterator {
 protected:
  It current;
 public:
  template <class I, bool = __ftl_direct_v<I>> struct __ftl_ty {
    using k = conditional_t<random_access_iterator<I>, random_access_iterator_tag, bidirectional_iterator_tag>;
    using c = typename __ftl_rev_cat<I>::type;
    using v = iter_value_t<I>;
    using d = iter_difference_t<I>;
    using p = typename iterator_traits<I>::pointer;
    using r = typename __ftl_rit_ref<I>::type;
  };
  template <class I> struct __ftl_ty<I, true> {
    using k = random_access_iterator_tag;
    using c = random_access_iterator_tag;
    using v = remove_cv_t<__ftl_elem_t<I>>;
    using d = long;
    using p = __ftl_elem_t<I>*;
    using r = __ftl_elem_t<I>&;
  };
  static constexpr bool __ftl_const_exact = true;
  using iterator_type = It;
  using iterator_concept = typename __ftl_ty<It>::k;
  static constexpr bool __ftl_ra_v = is_same_v<iterator_concept, random_access_iterator_tag>;
  using iterator_category = typename __ftl_ty<It>::c;
  using value_type = typename __ftl_ty<It>::v;
  using difference_type = typename __ftl_ty<It>::d;
  using pointer = typename __ftl_ty<It>::p;
  using reference = typename __ftl_ty<It>::r;
  constexpr reverse_iterator() : current() {}
  constexpr explicit reverse_iterator(It x) : current(x) {}
  constexpr reverse_iterator(const reverse_iterator&) = default;
  constexpr reverse_iterator& operator=(const reverse_iterator&) = default;
  template <class U> requires(!is_same_v<U, It> && convertible_to<const U&, It>)
  constexpr reverse_iterator(const reverse_iterator<U>& o) : current(o.base()) {}
  template <class U> requires(!is_same_v<U, It> && convertible_to<const U&, It> && assignable_from<It&, const U&>)
  constexpr reverse_iterator& operator=(const reverse_iterator<U>& o) { current = o.base(); return *this; }
  constexpr It base() const { return current; }
  static constexpr It __ftl_at(const It& i, difference_type n) {
    if constexpr (__ftl_wrapped_v<It>) return It(i.p + n);
    else return i + n;
  }
  static constexpr void __ftl_step(It& i, int n) {
    if constexpr (__ftl_wrapped_v<It>) i.p += n;
    else if (n > 0) ++i;
    else --i;
  }
  constexpr reference operator*() const {
    if constexpr (__ftl_wrapped_v<It>) return current.p[-1];
    else { It t = current; --t; return *t; }
  }
  constexpr pointer operator->() const requires(is_pointer_v<It> || requires(const It i) { i.operator->(); }) {
    if constexpr (__ftl_wrapped_v<It>) return current.p - 1;
    else {
      It t = current;
      --t;
      if constexpr (is_pointer_v<It>) return t;
      else return t.operator->();
    }
  }
  constexpr reverse_iterator& operator++() { __ftl_step(current, -1); return *this; }
  constexpr reverse_iterator operator++(int) { reverse_iterator o = *this; __ftl_step(current, -1); return o; }
  constexpr reverse_iterator& operator--() { __ftl_step(current, 1); return *this; }
  constexpr reverse_iterator operator--(int) { reverse_iterator o = *this; __ftl_step(current, 1); return o; }
  constexpr reverse_iterator operator+(difference_type n) const {
    if constexpr (__ftl_wrapped_v<It>) return reverse_iterator(It(current.p - n));
    else return reverse_iterator(current - n);
  }
  constexpr reverse_iterator operator-(difference_type n) const { return reverse_iterator(__ftl_at(current, n)); }
  constexpr reverse_iterator& operator+=(difference_type n) {
    if constexpr (__ftl_wrapped_v<It>) current.p -= n;
    else current -= n;
    return *this;
  }
  constexpr reverse_iterator& operator-=(difference_type n) {
    if constexpr (__ftl_wrapped_v<It>) current.p += n;
    else current += n;
    return *this;
  }
  constexpr decltype(auto) operator[](difference_type n) const {
    if constexpr (__ftl_wrapped_v<It>) return current.p[-n - 1];
    else return current[-n - 1];
  }
  friend constexpr decltype(auto) iter_move(const reverse_iterator& i)
    noexcept(is_nothrow_copy_constructible_v<It> && noexcept(__ftl_imove(--declval<It&>()))) {
    It t = i.current;
    return __ftl_imove(--t);
  }
  template <class It2> requires indirectly_swappable<It2, It>
  friend constexpr void iter_swap(const reverse_iterator& x, const reverse_iterator<It2>& y)
    noexcept(is_nothrow_copy_constructible_v<It> && is_nothrow_copy_constructible_v<It2>
             && noexcept(__ranges_iter_swap(--declval<It&>(), --declval<It2&>()))) {
    It a = x.current;
    It2 b = y.base();
    __ranges_iter_swap(--a, --b);
  }
};
template <class A, class B> requires requires(const A& x, const B& y) { { x == y } -> convertible_to<bool>; }
constexpr bool operator==(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p == b.base().p;
  else return a.base() == b.base();
}
template <class A, class B> requires requires(const A& x, const B& y) { { x != y } -> convertible_to<bool>; }
constexpr bool operator!=(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p != b.base().p;
  else return a.base() != b.base();
}
template <class A, class B> requires requires(const A& x, const B& y) { { x > y } -> convertible_to<bool>; }
constexpr bool operator<(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p > b.base().p;
  else return a.base() > b.base();
}
template <class A, class B> requires requires(const A& x, const B& y) { { x < y } -> convertible_to<bool>; }
constexpr bool operator>(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p < b.base().p;
  else return a.base() < b.base();
}
template <class A, class B> requires requires(const A& x, const B& y) { { x >= y } -> convertible_to<bool>; }
constexpr bool operator<=(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p >= b.base().p;
  else return a.base() >= b.base();
}
template <class A, class B> requires requires(const A& x, const B& y) { { x <= y } -> convertible_to<bool>; }
constexpr bool operator>=(const reverse_iterator<A>& a, const reverse_iterator<B>& b) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return a.base().p <= b.base().p;
  else return a.base() <= b.base();
}
template <class A, class B>
constexpr auto operator-(const reverse_iterator<A>& a, const reverse_iterator<B>& b) -> decltype(b.base() - a.base()) {
  if constexpr (__ftl_wrapped_v<A> && __ftl_wrapped_v<B>) return b.base().p - a.base().p;
  else return b.base() - a.base();
}
template <class A, class B> requires three_way_comparable_with<A, B>
constexpr compare_three_way_result_t<A, B> operator<=>(const reverse_iterator<A>& a, const reverse_iterator<B>& b) { return b.base() <=> a.base(); }
template <class It> constexpr reverse_iterator<It> operator+(typename reverse_iterator<It>::difference_type n, const reverse_iterator<It>& r) { return r + n; }
template <class A, class B> requires(!sized_sentinel_for<A, B>)
inline constexpr bool disable_sized_sentinel_for<reverse_iterator<A>, reverse_iterator<B>> = true;
template <class It> constexpr reverse_iterator<It> make_reverse_iterator(It i) { return reverse_iterator<It>(i); }
template <class P> struct pointer_traits;
template <class T> constexpr T* to_address(T* p) noexcept { return p; }
template <class P> constexpr auto to_address(const P& p) noexcept {
  if constexpr (requires { pointer_traits<P>::to_address(p); }) return pointer_traits<P>::to_address(p);
  else if constexpr (requires { p.operator->(); }) return to_address(p.operator->());
  else return &*p;
}
template <class It> struct __ftl_move_cat {};
template <class It> requires requires { typename iterator_traits<It>::iterator_category; }
struct __ftl_move_cat<It> {
  using iterator_category = conditional_t<is_base_of_v<random_access_iterator_tag, typename iterator_traits<It>::iterator_category>,
                                          random_access_iterator_tag, typename iterator_traits<It>::iterator_category>;
};
template <class S> requires semiregular<S> class move_sentinel;
template <class It> struct move_iterator : __ftl_move_cat<It> {
  static constexpr bool __ftl_const_exact = true;
  using iterator_type = It;
  using iterator_concept = conditional_t<random_access_iterator<It>, random_access_iterator_tag,
                           conditional_t<bidirectional_iterator<It>, bidirectional_iterator_tag,
                           conditional_t<forward_iterator<It>, forward_iterator_tag, input_iterator_tag>>>;
  static constexpr bool __ftl_ra_v = is_same_v<iterator_concept, random_access_iterator_tag>;
  using value_type = iter_value_t<It>;
  using difference_type = iter_difference_t<It>;
  using pointer = It;
  using reference = typename __ftl_rit_ref<It>::rv;
  It __i;
  constexpr move_iterator() : __i() {}
  constexpr explicit move_iterator(It i) : __i(static_cast<It&&>(i)) {}
  template <class U> requires(!is_same_v<U, It> && convertible_to<const U&, It>)
  constexpr move_iterator(const move_iterator<U>& u) : __i(u.base()) {}
  template <class U> requires(!is_same_v<U, It> && convertible_to<const U&, It> && assignable_from<It&, const U&>)
  constexpr move_iterator& operator=(const move_iterator<U>& u) { __i = u.base(); return *this; }
  constexpr const It& base() const& noexcept { return __i; }
  constexpr It base() && { return static_cast<It&&>(__i); }
  constexpr reference operator*() const { return __ftl_imove(__i); }
  constexpr pointer operator->() const { return __i; }
  constexpr reference operator[](difference_type n) const { return __ftl_imove(__i + n); }
  constexpr move_iterator& operator++() { ++__i; return *this; }
  constexpr auto operator++(int) {
    if constexpr (forward_iterator<It>) { move_iterator t = *this; ++__i; return t; }
    else ++__i;
  }
  constexpr move_iterator& operator--() requires requires(It& i) { --i; } { --__i; return *this; }
  constexpr move_iterator operator--(int) requires requires(It& i) { --i; } { move_iterator t = *this; --__i; return t; }
  constexpr move_iterator operator+(difference_type n) const { return move_iterator(__i + n); }
  constexpr move_iterator operator-(difference_type n) const { return move_iterator(__i - n); }
  constexpr move_iterator& operator+=(difference_type n) { __i += n; return *this; }
  constexpr move_iterator& operator-=(difference_type n) { __i -= n; return *this; }
  template <class S> requires sentinel_for<S, It>
  friend constexpr bool operator==(const move_iterator& x, const move_sentinel<S>& y) { return x.base() == y.base(); }
  template <class S> requires sized_sentinel_for<S, It>
  friend constexpr difference_type operator-(const move_sentinel<S>& x, const move_iterator& y) { return x.base() - y.base(); }
  template <class S> requires sized_sentinel_for<S, It>
  friend constexpr difference_type operator-(const move_iterator& x, const move_sentinel<S>& y) { return x.base() - y.base(); }
  friend constexpr reference iter_move(const move_iterator& i) noexcept(noexcept(__ftl_imove(i.__i))) { return __ftl_imove(i.__i); }
  template <class It2> requires indirectly_swappable<It, It2>
  friend constexpr void iter_swap(const move_iterator& x, const move_iterator<It2>& y) noexcept(noexcept(__ranges_iter_swap(x.__i, y.__i))) {
    __ranges_iter_swap(x.__i, y.__i);
  }
};
template <class A, class B> requires requires(const A& a, const B& b) { { a == b } -> convertible_to<bool>; }
constexpr bool operator==(const move_iterator<A>& x, const move_iterator<B>& y) { return x.base() == y.base(); }
template <class A, class B> requires requires(const A& a, const B& b) { { a < b } -> convertible_to<bool>; }
constexpr bool operator<(const move_iterator<A>& x, const move_iterator<B>& y) { return x.base() < y.base(); }
template <class A, class B> requires requires(const A& a, const B& b) { { b < a } -> convertible_to<bool>; }
constexpr bool operator>(const move_iterator<A>& x, const move_iterator<B>& y) { return y.base() < x.base(); }
template <class A, class B> requires requires(const A& a, const B& b) { { b < a } -> convertible_to<bool>; }
constexpr bool operator<=(const move_iterator<A>& x, const move_iterator<B>& y) { return !(y.base() < x.base()); }
template <class A, class B> requires requires(const A& a, const B& b) { { a < b } -> convertible_to<bool>; }
constexpr bool operator>=(const move_iterator<A>& x, const move_iterator<B>& y) { return !(x.base() < y.base()); }
template <class A, class B> requires three_way_comparable_with<A, B>
constexpr compare_three_way_result_t<A, B> operator<=>(const move_iterator<A>& x, const move_iterator<B>& y) { return x.base() <=> y.base(); }
template <class A, class B> requires(!sized_sentinel_for<A, B>)
inline constexpr bool disable_sized_sentinel_for<move_iterator<A>, move_iterator<B>> = true;
template <class A, class B>
constexpr auto operator-(const move_iterator<A>& x, const move_iterator<B>& y) -> decltype(x.base() - y.base()) { return x.base() - y.base(); }
template <class It> requires requires(const It& i, iter_difference_t<It> n) { i + n; }
constexpr move_iterator<It> operator+(iter_difference_t<It> n, const move_iterator<It>& x) { return x + n; }
template <class It> constexpr move_iterator<It> make_move_iterator(It i) { return move_iterator<It>(static_cast<It&&>(i)); }
template <class S> requires semiregular<S> class move_sentinel {
  S __s = S();
 public:
  constexpr move_sentinel() = default;
  constexpr explicit move_sentinel(S s) : __s(static_cast<S&&>(s)) {}
  template <class S2> requires convertible_to<const S2&, S>
  constexpr move_sentinel(const move_sentinel<S2>& s) : __s(s.base()) {}
  template <class S2> requires assignable_from<S&, const S2&>
  constexpr move_sentinel& operator=(const move_sentinel<S2>& s) { __s = s.base(); return *this; }
  constexpr S base() const { return __s; }
};
template <class It> struct __ftl_counted_vt {};
template <class It> requires indirectly_readable<It> struct __ftl_counted_vt<It> { using value_type = iter_value_t<It>; };
template <class It> struct __ftl_counted_ic {};
template <class It> requires requires { typename It::iterator_concept; }
struct __ftl_counted_ic<It> { using iterator_concept = typename It::iterator_concept; };
template <class It> struct __ftl_counted_cat {};
template <class It> requires requires { typename It::iterator_category; }
struct __ftl_counted_cat<It> { using iterator_category = typename It::iterator_category; };
template <class It>
struct counted_iterator : __ftl_counted_vt<It>, __ftl_counted_ic<It>, __ftl_counted_cat<It> {
  static constexpr bool __ftl_const_exact = true;
  using iterator_type = It;
  using difference_type = iter_difference_t<It>;
  It __i = It();
  difference_type __n = 0;
  constexpr counted_iterator() requires default_initializable<It> = default;
  constexpr counted_iterator(It i, difference_type n) : __i(static_cast<It&&>(i)), __n(n) {}
  template <class I2> requires convertible_to<const I2&, It>
  constexpr counted_iterator(const counted_iterator<I2>& x) : __i(x.__i), __n(x.__n) {}
  template <class I2> requires assignable_from<It&, const I2&>
  constexpr counted_iterator& operator=(const counted_iterator<I2>& x) { __i = x.__i; __n = x.__n; return *this; }
  constexpr const It& base() const& noexcept { return __i; }
  constexpr It base() && { return static_cast<It&&>(__i); }
  constexpr difference_type count() const noexcept { return __n; }
  constexpr decltype(auto) operator*() { return *__i; }
  constexpr decltype(auto) operator*() const requires requires(const It& i) { *i; } { return *__i; }
  constexpr auto operator->() const noexcept requires contiguous_iterator<It> { return to_address(__i); }
  constexpr decltype(auto) operator[](difference_type n) const requires random_access_iterator<It> { return __i[n]; }
  constexpr counted_iterator& operator++() { ++__i; --__n; return *this; }
  constexpr decltype(auto) operator++(int) { --__n; try { return __i++; } catch (...) { ++__n; throw; } }
  constexpr counted_iterator operator++(int) requires forward_iterator<It> { counted_iterator t = *this; ++*this; return t; }
  constexpr counted_iterator& operator--() requires bidirectional_iterator<It> { --__i; ++__n; return *this; }
  constexpr counted_iterator operator--(int) requires bidirectional_iterator<It> { counted_iterator t = *this; --*this; return t; }
  constexpr counted_iterator operator+(difference_type n) const requires random_access_iterator<It> { return counted_iterator(__i + n, __n - n); }
  friend constexpr counted_iterator operator+(difference_type n, const counted_iterator& x) requires random_access_iterator<It> { return x + n; }
  constexpr counted_iterator& operator+=(difference_type n) requires random_access_iterator<It> { __i += n; __n -= n; return *this; }
  constexpr counted_iterator operator-(difference_type n) const requires random_access_iterator<It> { return counted_iterator(__i - n, __n + n); }
  constexpr counted_iterator& operator-=(difference_type n) requires random_access_iterator<It> { __i -= n; __n += n; return *this; }
  template <class I2> requires common_with<I2, It>
  friend constexpr iter_difference_t<I2> operator-(const counted_iterator& x, const counted_iterator<I2>& y) { return y.__n - x.__n; }
  friend constexpr difference_type operator-(const counted_iterator& x, default_sentinel_t) { return -x.__n; }
  friend constexpr difference_type operator-(default_sentinel_t, const counted_iterator& y) { return y.__n; }
  template <class I2> requires common_with<I2, It>
  friend constexpr bool operator==(const counted_iterator& x, const counted_iterator<I2>& y) { return x.__n == y.__n; }
  friend constexpr bool operator==(const counted_iterator& x, default_sentinel_t) { return x.__n == 0; }
  template <class I2> requires common_with<I2, It>
  friend constexpr strong_ordering operator<=>(const counted_iterator& x, const counted_iterator<I2>& y) { return y.__n <=> x.__n; }
  friend constexpr decltype(auto) iter_move(const counted_iterator& i) noexcept(noexcept(__ftl_imove(i.__i)))
    requires input_iterator<It> { return __ftl_imove(i.__i); }
  template <class I2> requires indirectly_swappable<I2, It>
  friend constexpr void iter_swap(const counted_iterator& x, const counted_iterator<I2>& y)
    noexcept(noexcept(__ranges_iter_swap(x.__i, y.__i))) { __ranges_iter_swap(x.__i, y.__i); }
  template <class Self> requires is_same_v<Self, counted_iterator> && input_iterator<It>
  struct __ftl_traits : iterator_traits<It> {
    using pointer = conditional_t<contiguous_iterator<It>, add_pointer_t<iter_reference_t<It>>, void>;
  };
};
template <class I> requires requires { typename I::template __ftl_traits<I>; }
struct iterator_traits<I> : I::template __ftl_traits<I> {};
//@section iterator ranges
template <class It> using iter_const_reference_t = common_reference_t<const iter_value_t<It>&&, iter_reference_t<It>>;
template <class It> concept __ftl_constant_it = input_iterator<It> && same_as<iter_const_reference_t<It>, iter_reference_t<It>>;
template <class It> struct basic_const_iterator;
template <class T> constexpr bool __ftl_is_bci = false;
template <class It> constexpr bool __ftl_is_bci<basic_const_iterator<It>> = true;
template <class T> concept __ftl_not_bci = !__ftl_is_bci<T>;
template <class It> struct __ftl_bci_cat {};
template <class It> requires forward_iterator<It> struct __ftl_bci_cat<It> { using iterator_category = typename iterator_traits<It>::iterator_category; };
template <class It> struct basic_const_iterator : __ftl_bci_cat<It> {
  static constexpr bool __ftl_const_exact = true;
  using __ref = iter_const_reference_t<It>;
  using __rref = common_reference_t<const iter_value_t<It>&&, iter_rvalue_reference_t<It>>;
  using iterator_concept = conditional_t<contiguous_iterator<It>, contiguous_iterator_tag,
                           conditional_t<random_access_iterator<It>, random_access_iterator_tag,
                           conditional_t<bidirectional_iterator<It>, bidirectional_iterator_tag,
                           conditional_t<forward_iterator<It>, forward_iterator_tag, input_iterator_tag>>>>;
  using value_type = iter_value_t<It>;
  using difference_type = iter_difference_t<It>;
  It __i = It();
  constexpr basic_const_iterator() requires default_initializable<It> = default;
  constexpr basic_const_iterator(It i) : __i(static_cast<It&&>(i)) {}
  template <class U> requires(!is_same_v<U, It> && convertible_to<U, It>)
  constexpr basic_const_iterator(basic_const_iterator<U> c) : __i(static_cast<U&&>(c.__i)) {}
  template <class T> requires(!is_same_v<remove_cvref_t<T>, basic_const_iterator> && !is_same_v<remove_cvref_t<T>, It> && convertible_to<T, It>)
  constexpr basic_const_iterator(T&& c) : __i(static_cast<T&&>(c)) {}
  constexpr const It& base() const& noexcept { return __i; }
  constexpr It base() && { return static_cast<It&&>(__i); }
  constexpr __ref operator*() const { return static_cast<__ref>(*__i); }
  constexpr const auto* operator->() const
    requires(is_lvalue_reference_v<iter_reference_t<It>> && same_as<remove_cvref_t<iter_reference_t<It>>, value_type>) {
    if constexpr (contiguous_iterator<It>) return to_address(__i);
    else return std::addressof(*__i);
  }
  constexpr basic_const_iterator& operator++() { ++__i; return *this; }
  constexpr void operator++(int) { ++__i; }
  constexpr basic_const_iterator operator++(int) requires forward_iterator<It> { basic_const_iterator t = *this; ++__i; return t; }
  constexpr basic_const_iterator& operator--() requires bidirectional_iterator<It> { --__i; return *this; }
  constexpr basic_const_iterator operator--(int) requires bidirectional_iterator<It> { basic_const_iterator t = *this; --__i; return t; }
  constexpr basic_const_iterator& operator+=(difference_type n) requires random_access_iterator<It> { __i += n; return *this; }
  constexpr basic_const_iterator& operator-=(difference_type n) requires random_access_iterator<It> { __i -= n; return *this; }
  constexpr __ref operator[](difference_type n) const requires random_access_iterator<It> { return static_cast<__ref>(__i[n]); }
  constexpr bool operator==(const basic_const_iterator& o) const requires sentinel_for<It, It> { return __i == o.__i; }
  template <class S> requires(!is_same_v<S, basic_const_iterator> && sentinel_for<S, It>)
  constexpr bool operator==(const S& s) const { return __i == s; }
  template <class C> requires(__ftl_not_bci<C> && __ftl_constant_it<C> && convertible_to<const It&, C>)
  constexpr operator C() const& { return __i; }
  template <class C> requires(__ftl_not_bci<C> && __ftl_constant_it<C> && convertible_to<It, C>)
  constexpr operator C() && { return static_cast<It&&>(__i); }
  constexpr bool operator<(const basic_const_iterator& o) const requires random_access_iterator<It> { return __i < o.__i; }
  constexpr bool operator>(const basic_const_iterator& o) const requires random_access_iterator<It> { return __i > o.__i; }
  constexpr bool operator<=(const basic_const_iterator& o) const requires random_access_iterator<It> { return __i <= o.__i; }
  constexpr bool operator>=(const basic_const_iterator& o) const requires random_access_iterator<It> { return __i >= o.__i; }
  constexpr auto operator<=>(const basic_const_iterator& o) const requires(random_access_iterator<It> && three_way_comparable<It>) { return __i <=> o.__i; }
  template <class I> requires(!is_same_v<I, basic_const_iterator> && random_access_iterator<It> && totally_ordered_with<It, I>)
  constexpr bool operator<(const I& o) const { return __i < o; }
  template <class I> requires(!is_same_v<I, basic_const_iterator> && random_access_iterator<It> && totally_ordered_with<It, I>)
  constexpr bool operator>(const I& o) const { return __i > o; }
  template <class I> requires(!is_same_v<I, basic_const_iterator> && random_access_iterator<It> && totally_ordered_with<It, I>)
  constexpr bool operator<=(const I& o) const { return __i <= o; }
  template <class I> requires(!is_same_v<I, basic_const_iterator> && random_access_iterator<It> && totally_ordered_with<It, I>)
  constexpr bool operator>=(const I& o) const { return __i >= o; }
  template <class I> requires(!is_same_v<I, basic_const_iterator> && random_access_iterator<It> && totally_ordered_with<It, I> && three_way_comparable_with<It, I>)
  constexpr auto operator<=>(const I& o) const { return __i <=> o; }
  template <class I> requires(__ftl_not_bci<I> && random_access_iterator<It> && totally_ordered_with<It, I>)
  friend constexpr bool operator<(const I& x, const basic_const_iterator& y) { return x < y.__i; }
  template <class I> requires(__ftl_not_bci<I> && random_access_iterator<It> && totally_ordered_with<It, I>)
  friend constexpr bool operator>(const I& x, const basic_const_iterator& y) { return x > y.__i; }
  template <class I> requires(__ftl_not_bci<I> && random_access_iterator<It> && totally_ordered_with<It, I>)
  friend constexpr bool operator<=(const I& x, const basic_const_iterator& y) { return x <= y.__i; }
  template <class I> requires(__ftl_not_bci<I> && random_access_iterator<It> && totally_ordered_with<It, I>)
  friend constexpr bool operator>=(const I& x, const basic_const_iterator& y) { return x >= y.__i; }
  friend constexpr basic_const_iterator operator+(const basic_const_iterator& i, difference_type n) requires random_access_iterator<It> { return basic_const_iterator(i.__i + n); }
  friend constexpr basic_const_iterator operator+(difference_type n, const basic_const_iterator& i) requires random_access_iterator<It> { return basic_const_iterator(i.__i + n); }
  friend constexpr basic_const_iterator operator-(const basic_const_iterator& i, difference_type n) requires random_access_iterator<It> { return basic_const_iterator(i.__i - n); }
  template <class S> requires sized_sentinel_for<S, It>
  constexpr difference_type operator-(const S& y) const { return __i - y; }
  constexpr difference_type operator-(const basic_const_iterator& y) const requires sized_sentinel_for<It, It> { return __i - y.__i; }
  template <class S> requires(__ftl_not_bci<S> && sized_sentinel_for<S, It>)
  friend constexpr difference_type operator-(const S& x, const basic_const_iterator& y) { return x - y.__i; }
  friend constexpr __rref iter_move(const basic_const_iterator& i) noexcept(noexcept(static_cast<__rref>(__ftl_imove(i.__i)))) {
    return static_cast<__rref>(__ftl_imove(i.__i));
  }
};
template <class It> struct __ftl_cit { using type = It; };
template <class It> requires(input_iterator<It> && !__ftl_constant_it<It>) struct __ftl_cit<It> { using type = basic_const_iterator<It>; };
template <class It> using const_iterator = typename __ftl_cit<It>::type;
template <class S> using const_sentinel = typename __ftl_cit<S>::type;
template <class It> requires input_iterator<It> constexpr const_iterator<It> make_const_iterator(It i) { return i; }
template <class S> requires semiregular<S> constexpr const_sentinel<S> make_const_sentinel(S s) { return s; }
template <class It, class S>
  requires(input_or_output_iterator<It> && sentinel_for<S, It> && !is_same_v<It, S> && copyable<It>)
class common_iterator {
  struct __proxy {
    iter_value_t<It> __v;
    constexpr const iter_value_t<It>* operator->() const noexcept { return std::addressof(__v); }
  };
  struct __postfix {
    iter_value_t<It> __v;
    constexpr const iter_value_t<It>& operator*() const noexcept { return __v; }
  };
 public:
  static constexpr bool __ftl_const_exact = true;
  using difference_type = iter_difference_t<It>;
  union { It __i; S __s; };
  unsigned char __k;
  constexpr common_iterator() requires default_initializable<It> : __i(), __k(0) {}
  constexpr common_iterator(It i) : __i(static_cast<It&&>(i)), __k(0) {}
  constexpr common_iterator(S s) : __s(static_cast<S&&>(s)), __k(1) {}
  template <class I2, class S2> requires(convertible_to<const I2&, It> && convertible_to<const S2&, S>)
  constexpr common_iterator(const common_iterator<I2, S2>& o) : __k(o.__k) {
    if (__k) std::construct_at(std::addressof(__s), o.__s);
    else construct_at(std::addressof(__i), o.__i);
  }
  constexpr common_iterator(const common_iterator& o) : __k(o.__k) {
    if (__k) std::construct_at(std::addressof(__s), o.__s);
    else construct_at(std::addressof(__i), o.__i);
  }
  template <class I2, class S2>
    requires(convertible_to<const I2&, It> && convertible_to<const S2&, S> && assignable_from<It&, const I2&>
             && assignable_from<S&, const S2&>)
  constexpr common_iterator& operator=(const common_iterator<I2, S2>& o) { __assign(o); return *this; }
  constexpr common_iterator& operator=(const common_iterator& o) { __assign(o); return *this; }
  template <class O> constexpr void __assign(const O& o) {
    if (__k == o.__k) {
      if (__k) __s = o.__s;
      else __i = o.__i;
      return;
    }
    __destroy();
    __k = o.__k;
    if (__k) std::construct_at(std::addressof(__s), o.__s);
    else construct_at(std::addressof(__i), o.__i);
  }
  constexpr void __destroy() {
    if (__k) std::destroy_at(std::addressof(__s));
    else destroy_at(std::addressof(__i));
  }
  constexpr ~common_iterator() { __destroy(); }
  constexpr decltype(auto) operator*() { return *__i; }
  constexpr decltype(auto) operator*() const requires requires(const It& i) { *i; } { return *__i; }
  constexpr auto operator->() const
    requires(indirectly_readable<const It>
             && (requires(const It& i) { i.operator->(); } || is_reference_v<iter_reference_t<It>>
                 || constructible_from<iter_value_t<It>, iter_reference_t<It>>))
  {
    if constexpr (is_pointer_v<It> || requires(const It& i) { i.operator->(); }) return __i;
    else if constexpr (is_reference_v<iter_reference_t<It>>) { auto&& t = *__i; return std::addressof(t); }
    else return __proxy{*__i};
  }
  constexpr common_iterator& operator++() { ++__i; return *this; }
  constexpr decltype(auto) operator++(int) {
    if constexpr (forward_iterator<It>) { common_iterator t = *this; ++__i; return t; }
    else if constexpr (requires(It& i) { *i++; requires !is_void_v<decltype(*i++)>; }
                       || !(constructible_from<iter_value_t<It>, iter_reference_t<It>> && move_constructible<iter_value_t<It>>))
      return __i++;
    else {
      __postfix p{*__i};
      ++__i;
      return p;
    }
  }
  template <class I2, class S2> requires(sentinel_for<S2, It> && sentinel_for<S, I2>)
  friend constexpr bool operator==(const common_iterator& x, const common_iterator<I2, S2>& y) {
    if (x.__k && y.__k) return true;
    if (x.__k) return y.__i == x.__s;
    if (y.__k) return x.__i == y.__s;
    if constexpr (equality_comparable_with<It, I2> && equality_comparable<It> && equality_comparable<I2>) return x.__i == y.__i;
    else return true;
  }
  template <class I2, class S2> requires(sized_sentinel_for<I2, It> && sized_sentinel_for<S2, It> && sized_sentinel_for<S, I2>)
  friend constexpr iter_difference_t<I2> operator-(const common_iterator& x, const common_iterator<I2, S2>& y) {
    if (x.__k && y.__k) return 0;
    if (x.__k) return x.__s - y.__i;
    if (y.__k) return x.__i - y.__s;
    return x.__i - y.__i;
  }
  friend constexpr decltype(auto) iter_move(const common_iterator& i) noexcept(noexcept(__ftl_imove(i.__i)))
    requires input_iterator<It> { return __ftl_imove(i.__i); }
  template <class I2, class S2> requires indirectly_swappable<I2, It>
  friend constexpr void iter_swap(const common_iterator& x, const common_iterator<I2, S2>& y)
    noexcept(noexcept(__ranges_iter_swap(declval<const It&>(), declval<const I2&>()))) { __ranges_iter_swap(x.__i, y.__i); }
};
template <class C> struct __ftl_ci_ptr { using type = void; };
template <class C> requires requires(const C& c) { c.operator->(); }
struct __ftl_ci_ptr<C> { using type = decltype(declval<const C&>().operator->()); };
template <class It, class S> requires(!input_iterator<It>) struct iterator_traits<common_iterator<It, S>> {
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = iter_difference_t<It>;
  using pointer = void;
  using reference = void;
};
template <class It, class S> requires input_iterator<It> struct indirectly_readable_traits<common_iterator<It, S>> {
  using value_type = iter_value_t<It>;
};
template <class It, class S> requires input_iterator<It> struct iterator_traits<common_iterator<It, S>> {
  using iterator_concept = conditional_t<forward_iterator<It>, forward_iterator_tag, input_iterator_tag>;
  using iterator_category = conditional_t<is_base_of_v<forward_iterator_tag, typename __ftl_iter_tag<iterator_traits<It>>::type>,
                                          forward_iterator_tag, input_iterator_tag>;
  using value_type = iter_value_t<It>;
  using difference_type = iter_difference_t<It>;
  using pointer = typename __ftl_ci_ptr<common_iterator<It, S>>::type;
  using reference = iter_reference_t<It>;
};
//@section *
template <class M> struct __ftl_mem_fn {
  M __pm;
  template <class O, class... A> requires is_invocable_v<const M&, O, A...> decltype(auto) operator()(O&& o, A&&... a) const
      noexcept(noexcept(invoke(declval<const M&>(), declval<O>(), declval<A>()...))) {
    return invoke(__pm, static_cast<O&&>(o), static_cast<A&&>(a)...);
  }
};
template <class R, class T> __ftl_mem_fn<R T::*> mem_fn(R T::* pm) { return __ftl_mem_fn<R T::*>{pm}; }
template <class M> requires is_class_v<M> __ftl_mem_fn<M> mem_fn(M pm) { return __ftl_mem_fn<M>{pm}; }
template <class P> struct __ftl_fp_call {
  P __ftl_target;
  template <class... A> decltype(auto) operator()(A&&... a) const { return invoke(__ftl_target, static_cast<A&&>(a)...); }
};
template <class P> __ftl_fp_call<P> __ftl_fp_wrap(P p) { return __ftl_fp_call<P>{p}; }
template <class P, class S = unsigned long> struct allocation_result {
  P ptr;
  S count;
};
template <class T> struct allocator {
  using __ftl_lazy_members = void;
  using value_type = T;
  using size_type = unsigned long;
  using difference_type = long;
  using propagate_on_container_move_assignment = true_type;
  using is_always_equal = true_type;
  constexpr allocator() noexcept {}
  template <class U> constexpr allocator(const allocator<U>&) noexcept {}
  T* allocate(unsigned long n) {
    if (n > ~0ul / sizeof(T)) throw bad_array_new_length();
    if constexpr (alignof(T) > 16) return static_cast<T*>(::operator new(n * sizeof(T), align_val_t(alignof(T))));
    else return static_cast<T*>(::operator new(n * sizeof(T)));
  }
  allocation_result<T*> allocate_at_least(unsigned long n) { return {allocate(n), n}; }
  void deallocate(T* p, unsigned long) {
    if constexpr (alignof(T) > 16) ::operator delete(p, align_val_t(alignof(T)));
    else ::operator delete(p);
  }
};
[[ftl::hooks(lib_owning_rev = __ftl_owning_rev)]];
template <class T> struct __ftl_owning_rev {
  using reverse_iterator = std::reverse_iterator<__ftl_contig_iter<T>>;
  using const_reverse_iterator = std::reverse_iterator<__ftl_contig_iter<const T>>;
};
[[ftl::hooks(lib_owning_ops = __ftl_owning_ops)]];
template <class T, class Self> struct __ftl_owning_ops {
  using __ftl_lazy_members = void;
  using value_type = T;
  using allocator_type = allocator<T>;
  using size_type = unsigned long;
  using difference_type = long;
  using reference = T&;
  using const_reference = conditional_t<is_same_v<T, bool>, bool, const T&>;
  using pointer = T*;
  using const_pointer = const T*;
  using iterator = __ftl_contig_iter<T>;
  using const_iterator = __ftl_contig_iter<const T>;
  unsigned long size() const noexcept;
  unsigned long capacity() const noexcept;
  bool empty() const noexcept;
  void clear() noexcept;
  void pop_back() noexcept;
  void shrink_to_fit();
  void swap(Self&) noexcept;
  T& front() noexcept;
  T& back() noexcept;
  const T& front() const noexcept;
  const T& back() const noexcept;
  T& operator[](unsigned long) noexcept;
  const T& operator[](unsigned long) const noexcept;
  T& at(unsigned long);
  const T& at(unsigned long) const;
  T* data() noexcept;
  const T* data() const noexcept;
  Self& __self() { return *(Self*)(void*)this; }
  const Self& __self() const { return *(const Self*)(const void*)this; }
  iterator begin() noexcept { return iterator(__self().data()); }
  iterator end() noexcept { return iterator(__self().data() + __self().size()); }
  const_iterator begin() const noexcept { return const_iterator(__self().data()); }
  const_iterator end() const noexcept { return const_iterator(__self().data() + __self().size()); }
  const_iterator cbegin() const noexcept { return begin(); }
  const_iterator cend() const noexcept { return end(); }
  std::reverse_iterator<iterator> rbegin() noexcept { return std::reverse_iterator<iterator>(end()); }
  std::reverse_iterator<iterator> rend() noexcept { return std::reverse_iterator<iterator>(begin()); }
  std::reverse_iterator<const_iterator> rbegin() const noexcept { return std::reverse_iterator<const_iterator>(end()); }
  std::reverse_iterator<const_iterator> rend() const noexcept { return std::reverse_iterator<const_iterator>(begin()); }
  std::reverse_iterator<const_iterator> crbegin() const noexcept { return rbegin(); }
  std::reverse_iterator<const_iterator> crend() const noexcept { return rend(); }
};
[[ftl::hooks(lib_vec_members = __ftl_vec_members)]];
template <class T> struct __ftl_vec_members {
  using __ftl_lazy_members = void;
  void push_back(const T&) requires (!is_same_v<T, bool>);
  void push_back(T&&) requires (!is_same_v<T, bool>);
  void push_back(bool) requires is_same_v<T, bool>;
  static void swap(bool&, bool&) requires is_same_v<T, bool>;
  T* __p;
  long __n, __cap;
  void flip() requires is_same_v<T, bool> {
    for (long k = 0; k < __n; k++) __p[k] = !__p[k];
  }
  unsigned long max_size() const noexcept { return 0x7fffffffffffffffUL / sizeof(T); }
  allocator<T> get_allocator() const noexcept { return allocator<T>(); }
  void assign(unsigned long n, const T& x) {
    if (n > max_size()) throw length_error("cannot create std::vector larger than max_size()");
    if ((long)n > __cap && n > (1UL << 30) / sizeof(T)) __ftl_alloc_guard((long)n, (long)sizeof(T));
    if constexpr (is_scalar_v<T> && sizeof(T) <= 16) {
      T c = x;
      __ftl_vec_assign_fill((__ftl_vec*)this, (long)n, (const char*)&c, (long)sizeof(T));
    } else {
      __ftl_vec_assign_n(*(vector<T>*)this, n, x);
    }
  }
  template <class It> requires (__ftl_iter_arg<It>) void assign(It f, It l) { __ftl_vec_assign(*(vector<T>*)this, f, l); }
  void assign(initializer_list<T> il) { __ftl_vec_assign(*(vector<T>*)this, il.begin(), il.end()); }
  static T* __block(long n) {
    if constexpr (alignof(T) > 16) return (T*)__ftl_alloc_aligned(alignof(T), n * sizeof(T));
    else return (T*)malloc(n * sizeof(T));
  }
  static T* __realloc(T* s, long n, T* d, bool release = true, T* x = nullptr, long k = 0) {
    if constexpr (is_nothrow_move_constructible_v<T>) {
      for (long j = 0; j < n; j++) {
        new (d + j) T(static_cast<T&&>(s[j]));
        s[j].~T();
      }
    } else {
      long i = 0;
      try {
        for (; i < n; i++)
          if constexpr (is_copy_constructible_v<T>) new (d + i) T(static_cast<const T&>(s[i]));
          else new (d + i) T(static_cast<T&&>(s[i]));
      } catch (...) {
        __ftl_destroy_fwd(d, i);
        __ftl_destroy_fwd(x, k);
        ::free(d);
        throw;
      }
      for (long j = 0; j < n; j++) s[j].~T();
    }
    if (release) ::free(s);
    return d;
  }
  void reserve(unsigned long n) {
    if (n > max_size()) throw length_error("vector::reserve");
    if ((long)n > __cap && n > (1UL << 30) / sizeof(T)) __ftl_alloc_guard((long)n, (long)sizeof(T));
    if constexpr (is_trivially_relocatable_v<T>) {
      if ((long)n > __cap) __ftl_vec_set_capacity((__ftl_vec*)this, (long)n, (long)sizeof(T));
    } else if ((long)n > __cap) {
      __p = __realloc(__p, __n, __block((long)n));
      __cap = (long)n;
    }
  }
  void __resize_uninit(long n) requires is_trivially_relocatable_v<T> {
    __ftl_vec_resize_uninit((__ftl_vec*)this, n, (long)sizeof(T));
  }
  void __fresh(unsigned long n) {
    if ((long)n <= __cap) return;
    if (n > max_size()) throw length_error("cannot create std::vector larger than max_size()");
    if (n > (1UL << 30) / sizeof(T)) __ftl_alloc_guard((long)n, (long)sizeof(T));
    ::free(__p);
    __p = nullptr, __cap = 0;
    __p = __block((long)n);
    __cap = (long)n;
  }
  using I = __ftl_contig_iter<T>;
  using CI = __ftl_contig_iter<const T>;
  I erase(CI f, CI l) {
    long at = f.p - __p, n = l.p - f.p;
    if constexpr (!is_trivially_relocatable_v<T>) {
      __ftl_vec_erase_mv(__p, __n, at, n);
      __n -= n;
    } else {
      if constexpr (!is_trivially_destructible_v<T>)
        __ftl_destroy_nx(__p + at, n);
      __ftl_vec_erase((__ftl_vec*)this, at, n, (long)sizeof(T));
    }
    return I(__p + at);
  }
  I erase(CI pos) {
    if constexpr (is_nothrow_destructible_v<T>) return erase(pos, CI(pos.p + 1));
    long at = pos.p - __p;
    for (long k = at; k + 1 < __n; k++) __p[k] = static_cast<T&&>(__p[k + 1]);
    __p[--__n].~T();
    return I(__p + at);
  }
  I insert(CI pos, const T& x) {
    if constexpr (!is_trivially_relocatable_v<T>)
      return I(__ftl_vec_insert_obs<T>(this, pos.p - __p, &x));
    T c(x);
    return I(__put(pos.p - __p, c));
  }
  I insert(CI pos, T&& x) {
    if constexpr (!is_trivially_relocatable_v<T>)
      return I(__ftl_vec_insert_obs<T>(this, pos.p - __p, &x));
    T c(static_cast<T&&>(x));
    return I(__put(pos.p - __p, c));
  }
  T* __put(long at, T& c) {
    T* s = (T*)__ftl_vec_insert_gap((__ftl_vec*)this, at, 1, (long)sizeof(T));
    if constexpr (is_class_v<T> && is_trivially_copyable_v<T>) __builtin_memcpy((void*)s, (const void*)&c, sizeof(T));
    else ::new ((void*)s) T(static_cast<T&&>(c));
    return s;
  }
  I insert(CI pos, unsigned long n, const T& x) {
    if (n > max_size() - (unsigned long)__n) throw length_error("vector::_M_fill_insert");
    long at = pos.p - __p;
    if constexpr (!is_trivially_relocatable_v<T>) {
      if (n && __n + (long)n > __cap) {
        long len = __n + (__n > (long)n ? __n : (long)n);
        T* d = __block(len);
        if constexpr (__make_nothrow<true>) {
          __make<true>(d + at, (long)n, &x);
        } else {
          try {
            __make<true>(d + at, (long)n, &x);
          } catch (...) {
            ::free(d);
            throw;
          }
        }
        long i = 0;
        constexpr bool mv = is_nothrow_move_constructible_v<T> || !is_copy_constructible_v<T>;
        try {
          for (; i < __n; i++)
            if constexpr (mv) new (d + (i < at ? i : i + (long)n)) T(static_cast<T&&>(__p[i]));
            else new (d + (i < at ? i : i + (long)n)) T(static_cast<const T&>(__p[i]));
        } catch (...) {
          for (long j = 0; j < i; j++) d[j < at ? j : j + (long)n].~T();
          __ftl_destroy_fwd(d + at, (long)n);
          ::free(d);
          throw;
        }
        __ftl_destroy_fwd(__p, __n);
        ::free(__p);
        __p = d;
        __n += (long)n;
        __cap = len;
        return I(__p + at);
      }
    }
    __ftl_insert_n(*(vector<T>*)this, at, (long)n, x);
    return I(__p + at);
  }
  template <class It> requires (__ftl_iter_arg<It>) I insert(CI pos, It f, It l) {
    long at = pos.p - __p;
    __ftl_insert_range(*(vector<T>*)this, at, f, l);
    return I(__p + at);
  }
  I insert(CI pos, initializer_list<T> il) { return insert(pos, il.begin(), il.end()); }
  template <class R> I insert_range(CI pos, R&& r) { return __insert_range(pos, r, false_type()); }
  template <class R, class End> I __insert_range(CI pos, R& r, End) {
    long at = pos.p - __p;
    if constexpr (is_same_v<decltype(__ftl_rb(r)), decltype(__ftl_re(r))>) {
      __ftl_insert_range<End::value>(*(vector<T>*)this, at, __ftl_rb(r), __ftl_re(r));
    } else {
      vector<T> t;
      for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) t.emplace_back(*i);
      if (t.size()) __ftl_insert_k<End::value>(*(vector<T>*)this, at, (long)t.size(), __ftl_mv_ptr<T>{t.data()});
    }
    return I(__p + at);
  }
  template <class R, enable_if_t<is_convertible_v<decltype(*__ftl_rb(declval<R&>())), T>, int> = 0> void append_range(R&& r) {
    __insert_range(CI(__p + __n), r, true_type());
  }
  template <class R> void assign_range(R&& r) {
    if constexpr (is_same_v<decltype(__ftl_rb(r)), decltype(__ftl_re(r))>) {
      __ftl_vec_assign<T, decltype(__ftl_rb(r)), true>(*(vector<T>*)this, __ftl_rb(r), __ftl_re(r));
    } else {
      ((vector<T>*)this)->clear();
      insert_range(CI(__p), r);
    }
  }
  void resize(unsigned long n) {
    static_assert(is_default_constructible_v<T> && is_move_constructible_v<T>, "vector::resize: T is not DefaultInsertable and MoveInsertable");
    if (n > max_size()) throw length_error("vector::_M_default_append");
    if ((long)n > __cap && n > (1UL << 30) / sizeof(T)) __ftl_alloc_guard((long)n, (long)sizeof(T));
    __resize<false>((long)n, nullptr);
  }
  void resize(unsigned long n, const T& x) {
    if (n > max_size()) throw length_error("vector::_M_fill_append");
    if ((long)n > __cap && n > (1UL << 30) / sizeof(T)) __ftl_alloc_guard((long)n, (long)sizeof(T));
    __resize<true>((long)n, &x);
  }
  template <bool Fill> void __resize(long n, const T* x) {
    long o = __n;
    if constexpr (!is_trivially_relocatable_v<T>) {
      if (n > __cap) {
        long cap = n < 2 * o ? 2 * o : n;
        T* d = __block(cap);
        if constexpr (__make_nothrow<Fill>) {
          __make<Fill>(d + o, n - o, x);
        } else {
          try {
            __make<Fill>(d + o, n - o, x);
          } catch (...) {
            ::free(d);
            throw;
          }
        }
        __p = __realloc(__p, o, d, true, d + o, n - o);
        __n = n;
        __cap = cap;
        return;
      }
    }
    if constexpr (!is_trivially_destructible_v<T>)
      if (n < o) __ftl_destroy_nx(__p + n, o - n);
    if constexpr (Fill) {
      if (n > o && n <= __cap) {
        __ftl_vec_resize_uninit((__ftl_vec*)this, n, (long)sizeof(T));
        __make_at<true>(o, n, x);
        return;
      }
      if (n > o) {
        T c(*x);
        __ftl_vec_resize_uninit((__ftl_vec*)this, n, (long)sizeof(T));
        __make_at<true>(o, n, &c);
        return;
      }
    }
    __ftl_vec_resize((__ftl_vec*)this, n, (long)sizeof(T));
    if constexpr (!Fill && !is_trivially_default_constructible_v<T> && !__ftl_zero_default_v<T>)
      __make_at<false>(o, n, nullptr);
  }
  template <bool Fill> void __make_at(long o, long n, const T* x) {
    if constexpr (__make_nothrow<Fill>) {
      __make<Fill>(__p + o, n - o, x);
    } else {
      try {
        __make<Fill>(__p + o, n - o, x);
      } catch (...) {
        __n = o;
        throw;
      }
    }
  }
  template <bool Fill> static constexpr bool __make_nothrow =
      Fill ? is_nothrow_copy_constructible_v<T> : is_nothrow_default_constructible_v<T>;
  template <bool Fill> static void __make(T* d, long k, const T* x) {
    long i = 0;
    if constexpr (Fill && is_scalar_v<T>) {
      for (const T v = *x; i < k; i++) d[i] = v;
    } else if constexpr (__make_nothrow<Fill>) {
      for (; i < k; i++)
        if constexpr (Fill) ::new ((void*)(d + i)) T(*x);
        else ::new ((void*)(d + i)) T();
    } else {
      try {
        for (; i < k; i++)
          if constexpr (Fill) ::new ((void*)(d + i)) T(*x);
          else ::new ((void*)(d + i)) T();
      } catch (...) {
        __ftl_destroy_fwd(d, i);
        throw;
      }
    }
  }
  void clear() noexcept {
    __ftl_destroy_nx(__p, __n);
    __n = 0;
  }
  void pop_back() noexcept { __ftl_destroy_nx(__p + --__n, 1); }
  void __ftl_shrink(long n) {
    __ftl_destroy_fwd(__p + n, __n - n);
    __n = n;
  }
  template <class... A> T& emplace_back(A&&... a) {
    if constexpr (is_trivially_relocatable_v<T>) {
      if constexpr (!is_scalar_v<T> && sizeof(T) <= 65536)
        if (__n == __cap && __n) {
          alignas(T) unsigned char t[sizeof(T)];
          ::new ((void*)t) T(static_cast<A&&>(a)...);
          T* s = (T*)__ftl_vec_push_slot((__ftl_vec*)this, (long)sizeof(T));
          __builtin_memcpy((void*)s, (const void*)t, sizeof(T));
          return *s;
        }
      T* s = (T*)__ftl_vec_push_slot((__ftl_vec*)this, (long)sizeof(T));
      --__n;
      ::new ((void*)s) T(static_cast<A&&>(a)...);
      ++__n;
      return *s;
    } else {
      char* np;
      T* s = (T*)__ftl_vecx_slot((__ftl_vec*)this, (long)sizeof(T), &np);
      if constexpr (is_nothrow_constructible_v<T, A&&...>) {
        ::new ((void*)s) T(static_cast<A&&>(a)...);
      } else {
        try {
          ::new ((void*)s) T(static_cast<A&&>(a)...);
        } catch (...) {
          if (np) ::free(np);
          throw;
        }
      }
      if (np) __realloc(__p, __n, (T*)np, false, s, 1);
      __ftl_vecx_finish((__ftl_vec*)this, np);
      return *s;
    }
  }
  template <class... A> I emplace(CI pos, A&&... a) {
    if (pos.p == __p + __n && __n < __cap) {
      ::new ((void*)(__p + __n)) T(static_cast<A&&>(a)...);
      return I(__p + __n++);
    }
    if constexpr (!is_trivially_relocatable_v<T>)
      if (__n == __cap)
        return I(__ftl_vec_insert_obs<T>(this, pos.p - __p, (T*)nullptr,
                                         [&](T* s) { ::new ((void*)s) T(static_cast<A&&>(a)...); }));
    if constexpr (sizeof...(A) == 1 && (is_same_v<remove_cvref_t<A>, T> && ...)) {
      return insert(pos, static_cast<A&&>(a)...);
    } else {
      T t(static_cast<A&&>(a)...);
      return insert(pos, static_cast<T&&>(t));
    }
  }
  void shrink_to_fit() {
    vector<T>& v = *(vector<T>*)this;
    if (v.capacity() == v.size()) return;
    try {
      vector<T> t;
      t.reserve(v.size());
      for (T& x : v)
        if constexpr (is_nothrow_move_constructible_v<T> || !is_copy_constructible_v<T>) t.push_back(static_cast<T&&>(x));
        else t.push_back(static_cast<const T&>(x));
      v.swap(t);
    } catch (...) {
    }
  }
};
template <class T, class U> bool operator==(const allocator<T>&, const allocator<U>&) { return true; }
template <class A, class U> using __ftl_rebind0 = A;
template <class A, class U> struct __ftl_rebind_of {
  using type = __ftl_rebind0<A, U>;
};
template <class A, class U> requires requires { typename A::template rebind<U>::other; }
struct __ftl_rebind_of<A, U> {
  using type = typename A::template rebind<U>::other;
};
template <class A, class U> using __ftl_rebind = typename __ftl_rebind_of<A, U>::type;
#define __FTL_MEMBER_TYPE(M)                                                                                           \
  template <class X, class L> struct __ftl_mt_##M { using type = typename L::type; };                                 \
  template <class X, class L> requires requires { typename X::M; }                                                     \
  struct __ftl_mt_##M<X, L> { using type = typename X::M; };
__FTL_MEMBER_TYPE(element_type)                            __FTL_MEMBER_TYPE(difference_type)
__FTL_MEMBER_TYPE(pointer)                                 __FTL_MEMBER_TYPE(const_pointer)
__FTL_MEMBER_TYPE(void_pointer)                            __FTL_MEMBER_TYPE(const_void_pointer)
__FTL_MEMBER_TYPE(size_type)                               __FTL_MEMBER_TYPE(propagate_on_container_copy_assignment)
__FTL_MEMBER_TYPE(propagate_on_container_move_assignment)  __FTL_MEMBER_TYPE(propagate_on_container_swap)
__FTL_MEMBER_TYPE(is_always_equal)
#undef __FTL_MEMBER_TYPE
template <class A>
constexpr bool __ftl_move_assign_nx =
    __ftl_mt_propagate_on_container_move_assignment<A, type_identity<false_type>>::type::value ||
    __ftl_mt_is_always_equal<A, is_empty<A>>::type::value;
template <class P> struct __ftl_ptr_first {};
template <template <class, class...> class P, class T, class... R> struct __ftl_ptr_first<P<T, R...>> {
  using type = T;
  template <class U> using rebind = P<U, R...>;
};
template <class P, class U> struct __ftl_ptr_rebind { using type = typename __ftl_ptr_first<P>::template rebind<U>; };
template <class P, class U> requires requires { typename P::template rebind<U>; }
struct __ftl_ptr_rebind<P, U> { using type = typename P::template rebind<U>; };
template <class T, class U> struct __ftl_ptr_rebind<T*, U> { using type = U*; };
template <class P> struct __ftl_ptr_traits {};
template <class P> requires(requires { typename P::element_type; } || requires { typename __ftl_ptr_first<P>::type; })
struct __ftl_ptr_traits<P> {
  using pointer = P;
  using element_type = typename __ftl_mt_element_type<P, __ftl_ptr_first<P>>::type;
  using difference_type = typename __ftl_mt_difference_type<P, type_identity<long>>::type;
  template <class U> using rebind = typename __ftl_ptr_rebind<P, U>::type;
  static P pointer_to(conditional_t<is_void_v<element_type>, char, element_type>& r) { return P::pointer_to(r); }
};
template <class P> struct pointer_traits : __ftl_ptr_traits<P> {};
template <class T> struct pointer_traits<T*> {
  using pointer = T*;
  using element_type = T;
  using difference_type = long;
  template <class U> using rebind = U*;
  static constexpr T* pointer_to(conditional_t<is_void_v<T>, char, T>& r) noexcept { return __builtin_addressof(r); }
};
template <class P> struct __ftl_ptr_diff { using type = typename pointer_traits<P>::difference_type; };
template <class A> struct allocator_traits {
  using allocator_type = A;
  using value_type = typename A::value_type;
  using pointer = typename __ftl_mt_pointer<A, type_identity<value_type*>>::type;
  using const_pointer = typename __ftl_mt_const_pointer<A, __ftl_ptr_rebind<pointer, const value_type>>::type;
  using void_pointer = typename __ftl_mt_void_pointer<A, __ftl_ptr_rebind<pointer, void>>::type;
  using const_void_pointer = typename __ftl_mt_const_void_pointer<A, __ftl_ptr_rebind<pointer, const void>>::type;
  using difference_type = typename __ftl_mt_difference_type<A, __ftl_ptr_diff<pointer>>::type;
  using size_type = typename __ftl_mt_size_type<A, make_unsigned<difference_type>>::type;
  using propagate_on_container_copy_assignment =
      typename __ftl_mt_propagate_on_container_copy_assignment<A, type_identity<false_type>>::type;
  using propagate_on_container_move_assignment =
      typename __ftl_mt_propagate_on_container_move_assignment<A, type_identity<false_type>>::type;
  using propagate_on_container_swap = typename __ftl_mt_propagate_on_container_swap<A, type_identity<false_type>>::type;
  using is_always_equal = typename __ftl_mt_is_always_equal<A, is_empty<A>>::type;
  template <class U> using rebind_alloc = __ftl_rebind<A, U>;
  template <class U> using rebind_traits = allocator_traits<__ftl_rebind<A, U>>;
  static pointer allocate(A& a, size_type n) { return a.allocate(n); }
  static pointer allocate(A& a, size_type n, const_void_pointer h) {
    if constexpr (requires { a.allocate(n, h); }) return a.allocate(n, h);
    else return a.allocate(n);
  }
  static void deallocate(A& a, pointer p, size_type n) { a.deallocate(p, n); }
  static value_type* __alloc(A& a, size_type n) {
    if constexpr (is_same_v<pointer, value_type*>) return a.allocate(n);
    else return to_address(a.allocate(n));
  }
  static void __dealloc(A& a, value_type* p, size_type n) {
    if constexpr (is_same_v<pointer, value_type*>) a.deallocate(p, n);
    else a.deallocate(pointer_traits<pointer>::pointer_to(*p), n);
  }
  static allocation_result<pointer> allocate_at_least(A& a, size_type n) {
    if constexpr (requires { a.allocate_at_least(n); }) return a.allocate_at_least(n);
    else return {a.allocate(n), n};
  }
  template <class T, class... Args> static void construct(A& a, T* p, Args&&... args) {
    if constexpr (requires { a.construct(p, static_cast<Args&&>(args)...); }) a.construct(p, static_cast<Args&&>(args)...);
    else ::new ((void*)p) T(static_cast<Args&&>(args)...);
  }
  template <class T> static void destroy(A& a, T* p) {
    if constexpr (requires { a.destroy(p); }) a.destroy(p);
    else p->~T();
  }
  static size_type max_size(const A& a) {
    if constexpr (requires { a.max_size(); }) return a.max_size();
    else return ~size_type() / sizeof(value_type);
  }
  static A select_on_container_copy_construction(const A& a) {
    if constexpr (requires { a.select_on_container_copy_construction(); }) return a.select_on_container_copy_construction();
    else return a;
  }
};
template <class C> struct __ftl_ct_int { using type = int; };
template <> struct __ftl_ct_int<wchar_t> { using type = wint_t; };
template <> struct __ftl_ct_int<char8_t> { using type = unsigned int; };
template <> struct __ftl_ct_int<char16_t> { using type = unsigned short; };
template <> struct __ftl_ct_int<char32_t> { using type = unsigned int; };
template <class C> struct char_traits {
  using __ftl_lazy_members = void;
  using char_type = C;
  using int_type = typename __ftl_ct_int<C>::type;
  using off_type = streamoff;
  using pos_type = streampos;
  using state_type = mbstate_t;
  using comparison_category = strong_ordering;
  static constexpr bool __ftl_bytes = is_same_v<C, char> || is_same_v<C, char8_t>;
  static unsigned long length(const C* s) {
    if constexpr (__ftl_bytes) return strlen((const char*)s);
    unsigned long n = 0;
    while (s[n]) ++n;
    return n;
  }
  static int compare(const C* a, const C* b, unsigned long n) {
    if constexpr (__ftl_bytes) {
      int r = n ? memcmp(a, b, n) : 0;
      return r < 0 ? -1 : r > 0;
    }
    for (unsigned long i = 0; i < n; ++i)
      if (a[i] != b[i]) return lt(a[i], b[i]) ? -1 : 1;
    return 0;
  }
  static C* copy(C* d, const C* s, unsigned long n) {
    if constexpr (__ftl_bytes) {
      if (n) memcpy(d, s, n);
      return d;
    }
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return d;
  }
  static C* move(C* d, const C* s, unsigned long n) {
    if constexpr (__ftl_bytes) {
      if (n) memmove(d, s, n);
      return d;
    }
    if (d < s)
      for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    else
      for (unsigned long i = n; i > 0; --i) d[i - 1] = s[i - 1];
    return d;
  }
  static bool eq(C a, C b) { return a == b; }
  static bool lt(C a, C b) {
    if constexpr (is_same_v<C, char>) return (unsigned char)a < (unsigned char)b;
    else return a < b;
  }
  static void assign(C& a, const C& b) { a = b; }
  static C* assign(C* p, unsigned long n, C c) {
    if constexpr (__ftl_bytes) {
      if (n) memset(p, (unsigned char)c, n);
      return p;
    }
    for (unsigned long i = 0; i < n; ++i) p[i] = c;
    return p;
  }
  static const C* find(const C* p, unsigned long n, const C& c) {
    if constexpr (__ftl_bytes) return n ? (const C*)memchr(p, (unsigned char)c, n) : nullptr;
    for (unsigned long i = 0; i < n; ++i)
      if (p[i] == c) return p + i;
    return nullptr;
  }
  static constexpr int_type eof() { return (int_type)-1; }
  static constexpr int_type not_eof(int_type c) { return c == eof() ? 0 : c; }
  static constexpr C to_char_type(int_type c) { return (C)c; }
  static constexpr int_type to_int_type(C c) { return sizeof(C) == 1 ? (int_type)(unsigned char)c : (int_type)c; }
  static constexpr bool eq_int_type(int_type a, int_type b) { return a == b; }
};
template <class C> using __ftl_m_begin = decltype(declval<C&>().begin());
template <class C> using __ftl_m_end = decltype(declval<C&>().end());
template <class C> using __ftl_m_rbegin = decltype(declval<C&>().rbegin());
template <class C> using __ftl_m_rend = decltype(declval<C&>().rend());
template <class C> using __ftl_m_size = decltype(declval<C&>().size());
template <class C> using __ftl_m_empty = decltype(declval<C&>().empty());
template <class C> using __ftl_m_data = decltype(declval<C&>().data());
template <class C> constexpr auto begin(C& c) noexcept(noexcept(c.begin())) -> __ftl_m_begin<C> { return c.begin(); }
template <class C> constexpr auto begin(const C& c) noexcept(noexcept(c.begin())) -> __ftl_m_begin<const C> { return c.begin(); }
template <class C> constexpr auto end(C& c) noexcept(noexcept(c.end())) -> __ftl_m_end<C> { return c.end(); }
template <class C> constexpr auto end(const C& c) noexcept(noexcept(c.end())) -> __ftl_m_end<const C> { return c.end(); }
template <class T, unsigned long N> constexpr T* begin(T (&a)[N]) noexcept { return a; }
template <class T, unsigned long N> constexpr T* end(T (&a)[N]) noexcept { return a + N; }
template <class E> constexpr const E* begin(initializer_list<E> il) noexcept { return il.begin(); }
template <class E> constexpr const E* end(initializer_list<E> il) noexcept { return il.end(); }
template <class C> constexpr auto cbegin(const C& c) noexcept(noexcept(std::begin(c))) -> decltype(std::begin(c)) { return std::begin(c); }
template <class C> constexpr auto cend(const C& c) noexcept(noexcept(std::end(c))) -> decltype(std::end(c)) { return std::end(c); }
template <class C> constexpr auto rbegin(C& c) noexcept(noexcept(c.rbegin())) -> __ftl_m_rbegin<C> { return c.rbegin(); }
template <class C> constexpr auto rbegin(const C& c) noexcept(noexcept(c.rbegin())) -> __ftl_m_rbegin<const C> { return c.rbegin(); }
template <class C> constexpr auto rend(C& c) noexcept(noexcept(c.rend())) -> __ftl_m_rend<C> { return c.rend(); }
template <class C> constexpr auto rend(const C& c) noexcept(noexcept(c.rend())) -> __ftl_m_rend<const C> { return c.rend(); }
template <class T, unsigned long N> constexpr __ftl_rev<T> rbegin(T (&a)[N]) noexcept { return __ftl_make_rev(a + N); }
template <class T, unsigned long N> constexpr __ftl_rev<T> rend(T (&a)[N]) noexcept { return __ftl_make_rev(a); }
template <class E> constexpr __ftl_rev<const E> rbegin(initializer_list<E> il) noexcept { return __ftl_make_rev(il.end()); }
template <class E> constexpr __ftl_rev<const E> rend(initializer_list<E> il) noexcept { return __ftl_make_rev(il.begin()); }
template <class C> constexpr auto crbegin(const C& c) noexcept(noexcept(std::rbegin(c))) -> decltype(std::rbegin(c)) { return std::rbegin(c); }
template <class C> constexpr auto crend(const C& c) noexcept(noexcept(std::rend(c))) -> decltype(std::rend(c)) { return std::rend(c); }
template <class C> constexpr auto size(const C& c) noexcept(noexcept(c.size())) -> __ftl_m_size<const C> { return c.size(); }
template <class T, unsigned long N> constexpr unsigned long size(const T (&)[N]) noexcept { return N; }
template <class C> constexpr auto ssize(const C& c) noexcept(noexcept(c.size())) -> common_type_t<long, make_signed_t<__ftl_m_size<const C>>> {
  return static_cast<common_type_t<long, make_signed_t<decltype(c.size())>>>(c.size());
}
template <class T, long N> constexpr long ssize(const T (&)[N]) noexcept { return N; }
template <class C> constexpr auto empty(const C& c) noexcept(noexcept(c.empty())) -> __ftl_m_empty<const C> { return c.empty(); }
template <class T, unsigned long N> constexpr bool empty(const T (&)[N]) noexcept { return false; }
template <class E> constexpr bool empty(initializer_list<E> il) noexcept { return il.size() == 0; }
template <class C> constexpr auto data(C& c) noexcept(noexcept(c.data())) -> __ftl_m_data<C> { return c.data(); }
template <class C> constexpr auto data(const C& c) noexcept(noexcept(c.data())) -> __ftl_m_data<const C> { return c.data(); }
template <class T, unsigned long N> constexpr T* data(T (&a)[N]) noexcept { return a; }
template <class E> constexpr const E* data(initializer_list<E> il) noexcept { return il.begin(); }
//@section experimental/type_traits experimental/utility experimental/iterator
struct __ftl_nonesuch_base {};
struct __ftl_nonesuch : private __ftl_nonesuch_base {
  ~__ftl_nonesuch() = delete;
  __ftl_nonesuch(const __ftl_nonesuch&) = delete;
  void operator=(const __ftl_nonesuch&) = delete;
};
struct __ftl_erased_type {};
template <class D, class, template <class...> class Op, class... A> struct __ftl_detector {
  using value_t = false_type;
  using type = D;
};
template <class D, template <class...> class Op, class... A> struct __ftl_detector<D, void_t<Op<A...>>, Op, A...> {
  using value_t = true_type;
  using type = Op<A...>;
};
template <class D, class C = char, class Tr = char_traits<C>> class __ftl_ostream_joiner {
  basic_ostream<C, Tr>* __o;
  D __d;
  bool __first = true;
public:
  using char_type = C;
  using traits_type = Tr;
  using ostream_type = basic_ostream<C, Tr>;
  using iterator_category = output_iterator_tag;
  using value_type = void;
  using difference_type = void;
  using pointer = void;
  using reference = void;
  __ftl_ostream_joiner(basic_ostream<C, Tr>& o, const D& d) : __o(&o), __d(d) {}
  __ftl_ostream_joiner(basic_ostream<C, Tr>& o, D&& d) : __o(&o), __d(static_cast<D&&>(d)) {}
  template <class T> __ftl_ostream_joiner& operator=(const T& v) {
    if (!__first) *__o << __d;
    __first = false;
    *__o << v;
    return *this;
  }
  __ftl_ostream_joiner& operator*() noexcept { return *this; }
  __ftl_ostream_joiner& operator++() noexcept { return *this; }
  __ftl_ostream_joiner& operator++(int) noexcept { return *this; }
};
namespace experimental {
inline namespace fundamentals_v2 {
using nonesuch = __ftl_nonesuch;
using erased_type = __ftl_erased_type;
template <template <class...> class Op, class... A> using is_detected = typename __ftl_detector<nonesuch, void, Op, A...>::value_t;
template <template <class...> class Op, class... A> constexpr bool is_detected_v = is_detected<Op, A...>::value;
template <template <class...> class Op, class... A> using detected_t = typename __ftl_detector<nonesuch, void, Op, A...>::type;
template <class D, template <class...> class Op, class... A> using detected_or = __ftl_detector<D, void, Op, A...>;
template <class D, template <class...> class Op, class... A> using detected_or_t = typename detected_or<D, Op, A...>::type;
template <class E, template <class...> class Op, class... A> using is_detected_exact = is_same<E, detected_t<Op, A...>>;
template <class E, template <class...> class Op, class... A> constexpr bool is_detected_exact_v = is_detected_exact<E, Op, A...>::value;
template <class T, template <class...> class Op, class... A>
using is_detected_convertible = is_convertible<detected_t<Op, A...>, T>;
template <class T, template <class...> class Op, class... A>
constexpr bool is_detected_convertible_v = is_detected_convertible<T, Op, A...>::value;
template <class D, class C = char, class Tr = char_traits<C>> using ostream_joiner = __ftl_ostream_joiner<D, C, Tr>;
template <class C, class Tr, class D>
__ftl_ostream_joiner<decay_t<D>, C, Tr> make_ostream_joiner(basic_ostream<C, Tr>& o, D&& d) {
  return __ftl_ostream_joiner<decay_t<D>, C, Tr>(o, static_cast<D&&>(d));
}
}
}
