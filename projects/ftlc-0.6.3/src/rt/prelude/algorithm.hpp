// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section *
template <class T> struct __ftl_contig_iter;
template <class I> struct __ftl_storage { using type = I; };
template <class T> struct __ftl_storage<__ftl_contig_iter<T>> { using type = T*; };
template <class I> using __ftl_elem_t = remove_pointer_t<typename __ftl_storage<I>::type>;
template <class I> constexpr bool __ftl_direct_v = is_pointer_v<I>;
template <class T> constexpr bool __ftl_direct_v<__ftl_contig_iter<T>> = true;
template <class I> constexpr auto __ftl_raw_it(I i) {
  if constexpr (is_pointer_v<I>) return i;
  else return i.p;
}
template <class I> constexpr bool __ftl_wrapped_v = __ftl_direct_v<I> && !is_pointer_v<I>;
template <class I> constexpr auto __ftl_unwrap(I i) {
  if constexpr (__ftl_wrapped_v<I>) return i.p;
  else return i;
}
//@cuda
//@section algorithm numeric iterator functional string string_view vector deque list forward_list map set unordered_map unordered_set array span bitset queue stack iostream sstream fstream istream ostream memory chrono format print ranges random regex thread future complex valarray flat_map flat_set cxxabi.h
//@else
//@section algorithm numeric iterator functional string string_view vector deque list forward_list map set unordered_map unordered_set array span bitset queue stack iostream sstream fstream istream ostream memory chrono format print ranges random regex thread future complex valarray flat_map flat_set
//@end-cuda
[[ftl::hooks(lib_sv_eq = __ftl_sv_eq)]];
[[ftl::hooks(lib_to_string = to_string)]];
template <class T> requires((is_arithmetic_v<T> && !is_same_v<T, __int128> && !is_same_v<T, unsigned __int128>) || (is_enum_v<T> && !is_scoped_enum_v<T>)) string to_string(T v) {
  string s;
  __ftl_string* p = (__ftl_string*)(void*)&s;
  if constexpr (is_same_v<T, long double> && __builtin_ftl_x87_ld()) __ftl_str_from_ld(p, v);
  else if constexpr (is_floating_point_v<T>) __ftl_str_from_f64(p, v);
  else if constexpr (is_unsigned_v<T> && sizeof(T) >= sizeof(int)) __ftl_str_from_u64(p, v);
  else __ftl_str_from_i64(p, (long)v);
  return s;
}
int __ftl_ts_arg(int);
unsigned __ftl_ts_arg(unsigned);
long __ftl_ts_arg(long);
unsigned long __ftl_ts_arg(unsigned long);
long long __ftl_ts_arg(long long);
unsigned long long __ftl_ts_arg(unsigned long long);
float __ftl_ts_arg(float);
double __ftl_ts_arg(double);
long double __ftl_ts_arg(long double);
template <class T> requires(is_class_v<T> && requires(const T& v) { __ftl_ts_arg(v); })
string to_string(const T& v) { return to_string(static_cast<decltype(__ftl_ts_arg(v))>(v)); }
[[ftl::hooks(lib_sort = sort, lib_reverse = reverse)]];
template <class It> void sort(It first, It last) { sort(first, last); }
template <class It, class C> void sort(It first, It last, C cmp) { sort(first, last, cmp); }
template <class It> void reverse(It first, It last) { reverse(first, last); }
template <class It, class O = It> constexpr bool __ftl_flat_v = __ftl_direct_v<It> && __ftl_direct_v<O> &&
    is_same_v<remove_const_t<__ftl_elem_t<It>>, __ftl_elem_t<O>> && is_trivially_copyable_v<__ftl_elem_t<O>>;
template <class I, class O, bool Move = false> constexpr bool __ftl_bulk_assign_v =
    __ftl_flat_v<I, O> && !is_volatile_v<__ftl_elem_t<O>> &&
    is_trivially_assignable_v<__ftl_elem_t<O>&, conditional_t<Move, __ftl_elem_t<I>&&, __ftl_elem_t<I>&>>;
template <class It> constexpr bool __ftl_scalar_ptr_v = __ftl_direct_v<It> && (is_integral_v<remove_cv_t<__ftl_elem_t<It>>> || is_pointer_v<remove_cv_t<__ftl_elem_t<It>>>);
template <class I, class O> O __ftl_flat_copy(I f, I l, O out) {
  using T = __ftl_elem_t<O>;
  if constexpr (is_class_v<T> && is_copy_assignable_v<T>)
    if (l - f == 1) return *out = *f, out + 1;
  memmove(__ftl_raw_it(out), __ftl_raw_it(f), (unsigned long)(l - f) * sizeof(T));
  return out + (l - f);
}
template <class T> void __ftl_flat_fill(T* f, long n, const T& v) {
  if (sizeof(T) == 1 && !__builtin_is_constant_evaluated()) {
    unsigned char b;
    __builtin_memcpy(&b, &v, 1);
    memset(f, b, (unsigned long)n);
    return;
  }
  constexpr long block = sizeof(T) < 256 ? 256 / sizeof(T) : 1;
  long m = n < block ? n : block;
  for (long i = 0; i < m; i++) f[i] = v;
  for (long k = m; k < n; k *= 2) __builtin_memcpy(f + k, f, (unsigned long)(k < n - k ? k : n - k) * sizeof(T));
}
inline bool __ftl_sv_eq(const char* a, long an, const char* b, long bn);
template <class I, class J> bool __ftl_flat_eq(I f, I l, J f2) {
  long n = (l - f) * sizeof(*f);
  return __ftl_sv_eq((const char*)__ftl_raw_it(f), n, (const char*)__ftl_raw_it(f2), n);
}
template <class T, class E> constexpr bool __ftl_fill_once = is_same_v<remove_cv_t<T>, E> || (is_scalar_v<T> && is_scalar_v<E>);
template <class It, class T> void fill(It first, It last, const T& v) {
  if constexpr (__ftl_seg_out_v<It>) return __ftl_seg_fill(first, last, v);
  if constexpr (__ftl_flat_v<It> && is_convertible_v<const T&, __ftl_elem_t<It>> && __ftl_fill_once<T, __ftl_elem_t<It>>) {
    if (last - first > 0) __ftl_flat_fill(__ftl_raw_it(first), last - first, (__ftl_elem_t<It>)v);
  } else {
    for (; first != last; ++first) *first = v;
  }
}
template <class It, class O> O copy(It first, It last, O out) {
  if constexpr (__ftl_bulk_assign_v<It, O>) return __ftl_flat_copy(first, last, out);
  if constexpr (__ftl_seg_v<It> || __ftl_seg_out_v<O>) return __ftl_seg_copy(first, last, out);
  for (; first != last; ++first, (void)++out) *out = *first;
  return out;
}
template <class It, class N, class T> It fill_n(It first, N n, const T& v) {
  if constexpr (!is_integral_v<N>) {
    return std::fill_n(first, static_cast<long>(n), v);
  } else {
    if constexpr (__ftl_flat_v<It> && is_convertible_v<const T&, __ftl_elem_t<It>>
                  && __ftl_fill_once<T, __ftl_elem_t<It>>) {
      if (n <= 0) return first;
      __ftl_flat_fill(__ftl_raw_it(first), (long)n, (__ftl_elem_t<It>)v);
      return first + n;
    }
    if constexpr (__ftl_seg_out_v<It>) {
      if (n <= 0) return first;
      It e = first + (long)n;
      std::fill(first, e, v);
      return e;
    }
    for (N i = 0; i < n; i++, (void)++first) *first = v;
    return first;
  }
}
template <class It, class N, class O> O copy_n(It first, N n, O out) {
  if constexpr (!is_integral_v<N>) {
    return std::copy_n(first, static_cast<long>(n), out);
  } else {
    if constexpr (__ftl_bulk_assign_v<It, O>) return n > 0 ? __ftl_flat_copy(first, first + n, out) : out;
    if constexpr (__ftl_seg_v<It> || (__ftl_direct_v<It> && __ftl_seg_out_v<O>)) return n > 0 ? std::copy(first, first + (long)n, out) : out;
    if (n > 0)
      for (;;) {
        *out = *first;
        ++out;
        if (--n > 0) ++first;
        else break;
      }
    return out;
  }
}
template <class O> void __ftl_undo(O s, O e) {
  using T = remove_cvref_t<decltype(*s)>;
  if constexpr (!is_trivially_destructible_v<T>)
    for (; s != e; ++s) (&*s)->~T();
}
template <class I, class O> O uninitialized_copy(I first, I last, O out) {
  if constexpr (__ftl_flat_v<I, O>) return __ftl_flat_copy(first, last, out);
  O s = out;
  try {
    for (; first != last; ++first, (void)++out) ::new ((void*)&*out) remove_cvref_t<decltype(*out)>(*first);
  } catch (...) {
    __ftl_undo(s, out);
    throw;
  }
  return out;
}
template <class I, class N, class O> O uninitialized_copy_n(I first, N n, O out) {
  if constexpr (__ftl_flat_v<I, O> && is_integral_v<N>) return n > 0 ? __ftl_flat_copy(first, first + n, out) : out;
  O s = out;
  try {
    for (; n > 0; ++first, (void)++out, (void)--n) ::new ((void*)&*out) remove_cvref_t<decltype(*out)>(*first);
  } catch (...) {
    __ftl_undo(s, out);
    throw;
  }
  return out;
}
template <class I, class O> O uninitialized_move(I first, I last, O out) {
  if constexpr (__ftl_flat_v<I, O>) return __ftl_flat_copy(first, last, out);
  O s = out;
  try {
    for (; first != last; ++first, (void)++out) ::new ((void*)&*out) remove_cvref_t<decltype(*out)>(static_cast<remove_cvref_t<decltype(*first)>&&>(*first));
  } catch (...) {
    __ftl_undo(s, out);
    throw;
  }
  return out;
}
template <class O, class T> void uninitialized_fill(O first, O last, const T& v) {
  if constexpr (__ftl_flat_v<O> && is_convertible_v<const T&, __ftl_elem_t<O>> && __ftl_fill_once<T, __ftl_elem_t<O>>
                && is_copy_assignable_v<__ftl_elem_t<O>>) {
    if (last - first > 0) __ftl_flat_fill(__ftl_raw_it(first), last - first, (__ftl_elem_t<O>)v);
  } else {
    O s = first;
    try {
      for (; first != last; ++first) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>(v);
    } catch (...) {
      __ftl_undo(s, first);
      throw;
    }
  }
}
template <class O, class N, class T> O uninitialized_fill_n(O first, N n, const T& v) {
  if constexpr (__ftl_flat_v<O> && is_convertible_v<const T&, __ftl_elem_t<O>>
                && __ftl_fill_once<T, __ftl_elem_t<O>> && is_integral_v<N> && is_copy_assignable_v<__ftl_elem_t<O>>) {
    if (n <= 0) return first;
    __ftl_flat_fill(__ftl_raw_it(first), (long)n, (__ftl_elem_t<O>)v);
    return first + n;
  }
  O s = first;
  try {
    for (; n > 0; ++first, (void)--n) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>(v);
  } catch (...) {
    __ftl_undo(s, first);
    throw;
  }
  return first;
}
struct __ftl_iswap_generic {};
template <class I1, class I2> requires(is_copy_constructible_v<I1> && is_copy_constructible_v<I2>)
__ftl_iswap_generic iter_swap(I1 a, I2 b) { __ftl_iswap_deref(a, b); return {}; }
template <class = void> unsigned long __ftl_rand_below(unsigned long m) {
  const unsigned long span = 2147483648UL;
  unsigned long top = span, r;
  if (m > span) {
    top = span * span;
    do r = (unsigned long)rand() * span + (unsigned long)rand();
    while (r >= top - top % m);
  } else {
    do r = (unsigned long)rand();
    while (r >= top - top % m);
  }
  return r % m;
}
template <class It> void random_shuffle(It first, It last) {
  for (long i = (long)(last - first) - 1; i > 0; i--) {
    long j = (long)__ftl_rand_below((unsigned long)i + 1);
    if (j != i) std::iter_swap(first + i, first + j);
  }
}
template <class It, class R> void random_shuffle(It first, It last, R&& r) {
  for (long i = (long)(last - first) - 1; i > 0; i--) {
    long j = (long)r(i + 1);
    if (j != i) std::iter_swap(first + i, first + j);
  }
}
//@section *
template <class I> decltype(auto) __ftl_deref_move(I&& i) {
  if constexpr (__builtin_ftl_lvalue(*i)) return static_cast<remove_reference_t<decltype(*i)>&&>(*i);
  else return *i;
}
template <class I> concept __ftl_adl_imove = (is_class_v<remove_cvref_t<I>> || is_enum_v<remove_cvref_t<I>>) && requires(I&& i) { iter_move(static_cast<I&&>(i)); };
template <class I> constexpr bool __ftl_imove_nx() {
  if constexpr (__ftl_adl_imove<I>) return noexcept(iter_move(declval<I>()));
  else return noexcept(*declval<I&>());
}
template <class I> decltype(auto) __ftl_imove(I&& i) noexcept(__ftl_imove_nx<I>()) {
  if constexpr (__ftl_adl_imove<I>) return iter_move(static_cast<I&&>(i));
  else return __ftl_deref_move(i);
}
template <class T, unsigned long N> T&& __ftl_imove(T (&a)[N]) noexcept { return static_cast<T&&>(*a); }
template <class I> using iter_rvalue_reference_t =
    conditional_t<__builtin_ftl_xvalue(__ftl_imove(declval<I&>())),
                  conditional_t<__builtin_ftl_const_obj(__ftl_imove(declval<I&>())),
                                conditional_t<__builtin_ftl_vol_obj(__ftl_imove(declval<I&>())),
                                              const volatile remove_cvref_t<decltype(__ftl_imove(declval<I&>()))>&&,
                                              const remove_cvref_t<decltype(__ftl_imove(declval<I&>()))>&&>,
                                conditional_t<__builtin_ftl_vol_obj(__ftl_imove(declval<I&>())),
                                              volatile remove_cvref_t<decltype(__ftl_imove(declval<I&>()))>&&,
                                              remove_reference_t<decltype(__ftl_imove(declval<I&>()))>&&>>,
                  conditional_t<__builtin_ftl_lvalue(__ftl_imove(declval<I&>())),
                                remove_reference_t<decltype(__ftl_imove(declval<I&>()))>&,
                                decltype(__ftl_imove(declval<I&>()))>>;
//@section algorithm numeric iterator functional string string_view vector deque list forward_list map set unordered_map unordered_set array span bitset queue stack iostream sstream fstream istream ostream memory chrono format print ranges random regex thread future complex valarray flat_map flat_set
template <class A, class B> constexpr bool __ftl_iswap_lv = __builtin_ftl_lvalue(*declval<A&>()) && __builtin_ftl_lvalue(*declval<B&>())
    && is_same_v<remove_reference_t<decltype(*declval<A&>())>, remove_reference_t<decltype(*declval<B&>())>>;
template <class A, class B> constexpr void __ftl_iswap_deref(const A& a, const B& b) {
  if constexpr (__ftl_iswap_lv<A, B>) {
    swap(*a, *b);
  } else if constexpr (requires { __ftl_own_swap(*a, *b); }) {
    __ftl_own_swap(*a, *b);
  } else if constexpr (requires { (*a).swap(*b); }) {
    (*a).swap(*b);
  } else {
    iter_value_t<B> old(__ftl_imove(b));
    *b = __ftl_imove(a);
    *a = static_cast<iter_value_t<B>&&>(old);
  }
}
template <class A, class B> constexpr void __ftl_iswap(A&& a, B&& b) {
  using X = remove_cvref_t<A>;
  using Y = remove_cvref_t<B>;
  if constexpr ((is_class_v<X> || is_enum_v<X> || is_class_v<Y> || is_enum_v<Y>) && requires { iter_swap(static_cast<A&&>(a), static_cast<B&&>(b)); })
    iter_swap(static_cast<A&&>(a), static_cast<B&&>(b));
  else __ftl_iswap_deref(a, b);
}
template <class I1, class I2> I2 swap_ranges(I1 f1, I1 l1, I2 f2) {
  for (; f1 != l1; ++f1, (void)++f2) swap(*f1, *f2);
  return f2;
}
template <class A, class B> constexpr bool __ftl_same_scalar_v = __ftl_scalar_ptr_v<A> && __ftl_direct_v<B> &&
    is_same_v<remove_cv_t<__ftl_elem_t<A>>, remove_cv_t<__ftl_elem_t<B>>> &&
    !is_volatile_v<__ftl_elem_t<A>> && !is_volatile_v<__ftl_elem_t<B>>;
template <class A, class B> constexpr bool __ftl_bytes_v = __ftl_same_scalar_v<A, B> && sizeof(__ftl_elem_t<A>) == 1;
template <class I1, class I2> pair<I1, I2> mismatch(I1 f1, I1 l1, I2 f2) {
  if constexpr (__ftl_bytes_v<I1, I2>) if (!__builtin_is_constant_evaluated()) {
    long k = __ftl_mismatch((const char*)__ftl_raw_it(f1), (const char*)__ftl_raw_it(f2), l1 - f1);
    return pair<I1, I2>(f1 + k, f2 + k);
  }
  while (f1 != l1 && *f1 == *f2) { ++f1; ++f2; }
  return pair<I1, I2>(f1, f2);
}
template <class I1, class I2> pair<I1, I2> mismatch(I1 f1, I1 l1, I2 f2, I2 l2) {
  if constexpr (__ftl_bytes_v<I1, I2>) if (!__builtin_is_constant_evaluated()) {
    long k = __ftl_mismatch((const char*)__ftl_raw_it(f1), (const char*)__ftl_raw_it(f2), l1 - f1 < l2 - f2 ? l1 - f1 : l2 - f2);
    return pair<I1, I2>(f1 + k, f2 + k);
  }
  while (f1 != l1 && f2 != l2 && *f1 == *f2) { ++f1; ++f2; }
  return pair<I1, I2>(f1, f2);
}
template <class I1, class I2, class P> pair<I1, I2> mismatch(I1 f1, I1 l1, I2 f2, P p) requires (!is_same_v<I2, P>) {
  while (f1 != l1 && p(*f1, *f2)) { ++f1; ++f2; }
  return pair<I1, I2>(f1, f2);
}
template <class I1, class I2, class P> pair<I1, I2> mismatch(I1 f1, I1 l1, I2 f2, I2 l2, P p) {
  while (f1 != l1 && f2 != l2 && p(*f1, *f2)) { ++f1; ++f2; }
  return pair<I1, I2>(f1, f2);
}
template <class It, class O> O copy_backward(It first, It last, O out) {
  if constexpr (__ftl_bulk_assign_v<It, O>) return __ftl_flat_copy(first, last, out - (last - first)) - (last - first);
  if constexpr (__ftl_seg_v<It> || __ftl_seg_out_v<O>) return __ftl_seg_copy_backward(first, last, out);
  while (first != last) *--out = *--last;
  return out;
}
template <class It, class O> O move(It f, It l, O out) {
  if constexpr (__ftl_bulk_assign_v<It, O, true>)
    if (!is_class_v<__ftl_elem_t<O>> || l - f != 1) return __ftl_flat_copy(f, l, out);
  if constexpr (__ftl_seg_v<It> || __ftl_seg_out_v<O>) return __ftl_seg_move(f, l, out);
  for (; f != l; ++f, (void)++out) *out = std::move(*f);
  return out;
}
template <class It, class O> O move_backward(It f, It l, O out) {
  if constexpr (__ftl_bulk_assign_v<It, O, true>)
    if (!is_class_v<__ftl_elem_t<O>> || l - f != 1) return __ftl_flat_copy(f, l, out - (l - f)) - (l - f);
  if constexpr (__ftl_seg_v<It> || __ftl_seg_out_v<O>) return __ftl_seg_move_backward(f, l, out);
  while (f != l) *--out = std::move(*--l);
  return out;
}
template <class A, class B> bool lexicographical_compare(A f1, A l1, B f2, B l2) {
  if constexpr (__ftl_bytes_v<A, B> && is_unsigned_v<remove_cv_t<__ftl_elem_t<B>>>)
    return __ftl_cmp_bytes((const char*)__ftl_raw_it(f1), l1 - f1, (const char*)__ftl_raw_it(f2), l2 - f2) < 0;
  for (; f1 != l1 && f2 != l2; ++f1, (void)++f2) {
    if (*f1 < *f2) return true;
    if (*f2 < *f1) return false;
  }
  return f1 == l1 && f2 != l2;
}
template <class A, class B, class C> bool lexicographical_compare(A f1, A l1, B f2, B l2, C comp) {
  for (; f1 != l1 && f2 != l2; ++f1, (void)++f2) {
    if (comp(*f1, *f2)) return true;
    if (comp(*f2, *f1)) return false;
  }
  return f1 == l1 && f2 != l2;
}
template <class A, class B, class P> bool equal(A f1, A l1, B f2, P p) requires (!is_same_v<B, P>) {
  for (; f1 != l1; ++f1, (void)++f2)
    if (!p(*f1, *f2)) return false;
  return true;
}
template <class I> concept __ftl_ra_cat =
    requires { requires is_base_of_v<random_access_iterator_tag, typename iterator_traits<I>::iterator_category>; };
template <class A, class B> bool equal(A f1, A l1, B f2, B l2) {
  if constexpr (__ftl_same_scalar_v<A, B>)
    return l1 - f1 == l2 - f2 && __ftl_flat_eq(f1, l1, f2);
  if constexpr (__ftl_ra_cat<A> && __ftl_ra_cat<B>)
    if (l1 - f1 != l2 - f2) return false;
  if constexpr ((__ftl_seg_v<A> && (__ftl_direct_v<B> || __ftl_seg_v<B>)) || (__ftl_direct_v<A> && __ftl_seg_v<B>)) return std::equal(f1, l1, f2);
  for (; f1 != l1 && f2 != l2; ++f1, (void)++f2)
    if (!(*f1 == *f2)) return false;
  return f1 == l1 && f2 == l2;
}
template <class A, class B, class P> bool equal(A f1, A l1, B f2, B l2, P p) {
  if constexpr (__ftl_ra_cat<A> && __ftl_ra_cat<B>)
    if (l1 - f1 != l2 - f2) return false;
  for (; f1 != l1 && f2 != l2; ++f1, (void)++f2)
    if (!p(*f1, *f2)) return false;
  return f1 == l1 && f2 == l2;
}
template <class A, class B> bool equal(A f1, A l1, B f2) {
  if constexpr (__ftl_same_scalar_v<A, B>) return __ftl_flat_eq(f1, l1, f2);
  if constexpr ((__ftl_seg_v<A> && (__ftl_direct_v<B> || __ftl_seg_v<B>)) || (__ftl_direct_v<A> && __ftl_seg_v<B>)) return __ftl_seg_equal(f1, l1, f2);
  for (; f1 != l1; ++f1, (void)++f2)
    if (!(*f1 == *f2)) return false;
  return true;
}
//@section algorithm numeric iterator functional flat_map flat_set ranges
template <class It, class T> It find(It first, It last, const T& v) {
  if constexpr (__ftl_seg_v<It>) return __ftl_seg_find(first, last, v);
  if constexpr (__ftl_scalar_ptr_v<It> && is_integral_v<T> && sizeof(*first) == 4
                && !is_volatile_v<remove_reference_t<decltype(*first)>>) {
    if ((__builtin_ftl_isa() & 256) && last - first >= 64) {
      auto e = (remove_cvref_t<decltype(*first)>)v;
      if (!(e == v)) return last;
      return It((__ftl_elem_t<It>*)__ftl_find_u32((const unsigned*)__ftl_raw_it(first), (const unsigned*)__ftl_raw_it(last), (unsigned)e));
    }
  }
#if defined(__aarch64__)
  if constexpr (__ftl_scalar_ptr_v<It> && (is_integral_v<T> || (is_pointer_v<T> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, remove_cv_t<T>>))
                && sizeof(*first) <= 8 && sizeof(*first) != 2 && !is_volatile_v<remove_reference_t<decltype(*first)>>) {
    if (!__builtin_is_constant_evaluated() && last - first >= 16) {
      auto e = (remove_cvref_t<decltype(*first)>)v;
      if (!(e == v)) return last;
      if constexpr (sizeof(*first) == 1) {
        const void* r = memchr((const void*)__ftl_raw_it(first), (int)(unsigned char)e, (unsigned long)(last - first));
        return r ? It((__ftl_elem_t<It>*)r) : last;
      } else if constexpr (sizeof(*first) == 4)
        return It((__ftl_elem_t<It>*)__ftl_find_u32((const unsigned*)__ftl_raw_it(first), (const unsigned*)__ftl_raw_it(last), (unsigned)e));
      else
        return It((__ftl_elem_t<It>*)__ftl_find_u64((const unsigned long*)__ftl_raw_it(first), (const unsigned long*)__ftl_raw_it(last), (unsigned long)e));
    }
  }
#endif
  if constexpr (__ftl_scalar_ptr_v<It> && is_arithmetic_v<T>) {
    for (It e = first + ((last - first) & ~3L); first != e; first += 4)
      if (first[0] == v || first[1] == v || first[2] == v || first[3] == v) break;
  }
  while (first != last && !(*first == v)) ++first;
  return first;
}
template <class It, class P> It find_if(It first, It last, P p) {
  if constexpr (__ftl_scalar_ptr_v<It>) {
    for (It e = first + ((last - first) & ~3L); first != e; first += 4) {
      if (p(first[0])) return first;
      if (p(first[1])) return first + 1;
      if (p(first[2])) return first + 2;
      if (p(first[3])) return first + 3;
    }
  }
  while (first != last && !p(*first)) ++first;
  return first;
}
template <class It> struct __ftl_itd;
template <class It, class T> typename __ftl_itd<It>::type count(It first, It last, const T& v) {
  long n = 0;
  if constexpr (__ftl_seg_v<It>) return __ftl_seg_count(first, last, v);
  if constexpr (__ftl_scalar_ptr_v<It> && is_integral_v<T> && sizeof(*first) == 1
                && !is_volatile_v<remove_reference_t<decltype(*first)>>) {
    auto e = (remove_cvref_t<decltype(*first)>)v;
    if (!__builtin_is_constant_evaluated())
      return e == v ? __ftl_count_bytes(__ftl_raw_it(first), (unsigned char)e, (unsigned long)(last - first)) : 0;
  }
  if constexpr (__ftl_scalar_ptr_v<It> && is_arithmetic_v<T>) {
    const T w = v;
    for (; first != last; ++first) n += *first == w;
    return n;
  }
  for (; first != last; ++first)
    if (*first == v) n++;
  return n;
}
template <class It, class P> typename __ftl_itd<It>::type count_if(It first, It last, P p) {
  long n = 0;
  if constexpr (__ftl_scalar_ptr_v<It>) {
    for (; first != last; ++first) n += static_cast<bool>(p(*first));
    return n;
  }
  for (; first != last; ++first)
    if (p(*first)) n++;
  return n;
}
template <class It, class P> bool all_of(It first, It last, P p) {
  if constexpr (__ftl_scalar_ptr_v<It>) {
    for (It e = first + ((last - first) & ~3L); first != e; first += 4)
      if (!p(first[0]) || !p(first[1]) || !p(first[2]) || !p(first[3])) return false;
  }
  for (; first != last; ++first)
    if (!p(*first)) return false;
  return true;
}
template <class It, class P> bool any_of(It first, It last, P p) {
  if constexpr (__ftl_scalar_ptr_v<It>) {
    for (It e = first + ((last - first) & ~3L); first != e; first += 4)
      if (p(first[0]) || p(first[1]) || p(first[2]) || p(first[3])) return true;
  }
  for (; first != last; ++first)
    if (p(*first)) return true;
  return false;
}
template <class It, class P> bool none_of(It first, It last, P p) { return !std::any_of(first, last, p); }
template <class It, class F> F for_each(It first, It last, F f) {
  for (; first != last; ++first) f(*first);
  return f;
}
template <class It, class T> T accumulate(It first, It last, T init) {
  if constexpr (__ftl_seg_v<It>) return __ftl_seg_accumulate(first, last, static_cast<T&&>(init));
  for (; first != last; ++first) init = static_cast<T&&>(init) + *first;
  return init;
}
template <class It, class T, class Op> T accumulate(It first, It last, T init, Op op) {
  for (; first != last; ++first) init = op(static_cast<T&&>(init), *first);
  return init;
}
template <class It> constexpr bool __ftl_arith_ptr_v = __ftl_direct_v<It> && (is_arithmetic_v<__ftl_elem_t<It>> || is_pointer_v<__ftl_elem_t<It>>)
                                                      && !is_volatile_v<__ftl_elem_t<It>>;
template <class It> constexpr bool __ftl_int_ptr_v = __ftl_direct_v<It> && is_integral_v<__ftl_elem_t<It>>
                                                    && !is_same_v<remove_cv_t<__ftl_elem_t<It>>, bool>
                                                    && sizeof(__ftl_elem_t<It>) <= 8
                                                    && !is_volatile_v<__ftl_elem_t<It>>;
template <bool Max, class It> It __ftl_extreme_element(It first, It last) {
  It best = first;
  if (first == last) return best;
  if constexpr (__ftl_int_ptr_v<It>) {
    if (last - first >= 16) {
      decltype(+*first) bv = *first;
      for (It p = first + 1; p != last; ++p) bv = (Max ? bv < *p : *p < bv) ? *p : bv;
      return find(first, last, bv);
    }
  }
  if constexpr (__ftl_arith_ptr_v<It>) {
    auto bv = *first;
    while (++first != last)
      if (auto x = *first; Max ? bv < x : x < bv) bv = x, best = first;
  } else {
    while (++first != last)
      if (Max ? *best < *first : *first < *best) best = first;
  }
  return best;
}
template <class It> It max_element(It first, It last) { return __ftl_extreme_element<true>(first, last); }
template <class It> It min_element(It first, It last) { return __ftl_extreme_element<false>(first, last); }
template <class It, class C> It max_element(It first, It last, C c) {
  It best = first;
  if (first == last) return best;
  while (++first != last)
    if (c(*best, *first)) best = first;
  return best;
}
template <class It, class C> It min_element(It first, It last, C c) {
  It best = first;
  if (first == last) return best;
  while (++first != last)
    if (c(*first, *best)) best = first;
  return best;
}
template <class It, class T> void iota(It first, It last, T v) {
  for (; first != last; ++first) { *first = v; ++v; }
}
template <class It, class O, class F> O transform(It first, It last, O out, F f) {
  for (; first != last; ++first, (void)++out) *out = f(*first);
  return out;
}
struct __ranges_less;
struct __ranges_greater;
template <class E, class C> inline constexpr bool __ftl_cheap_cmp = (is_arithmetic_v<E> || is_pointer_v<E>)
    && (is_same_v<C, less<E>> || is_same_v<C, less<void>> || is_same_v<C, greater<E>> || is_same_v<C, greater<void>>
        || is_same_v<C, __ranges_less> || is_same_v<C, __ranges_greater>);
template <bool U, class It, class T, class C> It __ftl_bound_flat(It first, It last, const T& v, C& c) {
  if (first == last) return first;
  unsigned long n = (unsigned long)(last - first), h;
  if constexpr (__ftl_direct_v<It>)
    for (constexpr unsigned long lim = 262144 / sizeof(*first); n > lim; n -= h) {
      h = n >> 1;
      unsigned long g = (n - h) >> 1;
      __builtin_prefetch(__ftl_raw_it(first) + g);
      __builtin_prefetch(__ftl_raw_it(first) + h + g);
      first = (U ? !c(v, first[h]) : c(first[h], v)) ? first + h : first;
    }
  for (; n > 1; n -= h) {
    h = n >> 1;
    first = (U ? !c(v, first[h]) : c(first[h], v)) ? first + h : first;
  }
  return first + (long)(U ? !c(v, *first) : c(*first, v));
}
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream thread flat_map flat_set
template <class It> concept __ftl_rand_it = requires(It a, It b) { a - b; a[0]; };
template <class It, class P> It __ftl_bound_search(It first, It last, P&& below) {
  long n = 0;
  if constexpr (__ftl_rand_it<It>) n = last - first;
  else for (It i = first; i != last; ++i) n++;
  while (n > 0) {
    long h = n / 2;
    It mid = first;
    if constexpr (__ftl_rand_it<It>) mid += h;
    else for (long k = 0; k < h; k++) ++mid;
    if (below(*mid)) { first = ++mid; n = n - h - 1; }
    else n = h;
  }
  return first;
}
//@section algorithm numeric iterator functional flat_map flat_set
template <class It, class T> It lower_bound(It first, It last, const T& v) {
  if constexpr (__ftl_rand_it<It> && is_arithmetic_v<remove_cvref_t<decltype(*first)>> && is_arithmetic_v<T>) {
    less<> c;
    return __ftl_bound_flat<false>(first, last, v, c);
  } else return __ftl_bound_search(first, last, [&](const auto& x) { return x < v; });
}
template <class It, class T> It upper_bound(It first, It last, const T& v) {
  if constexpr (__ftl_rand_it<It> && is_arithmetic_v<remove_cvref_t<decltype(*first)>> && is_arithmetic_v<T>) {
    less<> c;
    return __ftl_bound_flat<true>(first, last, v, c);
  } else return __ftl_bound_search(first, last, [&](const auto& x) { return !(v < x); });
}
template <class It, class T> bool binary_search(It first, It last, const T& v) {
  It p = std::lower_bound(first, last, v);
  return p != last && !(v < *p);
}
template <class It, class T, class C> It lower_bound(It first, It last, const T& v, C cmp) {
  if constexpr (__ftl_rand_it<It> && __ftl_cheap_cmp<remove_cvref_t<decltype(*first)>, C>) return __ftl_bound_flat<false>(first, last, v, cmp);
  else return __ftl_bound_search(first, last, [&](const auto& x) { return cmp(x, v); });
}
template <class It, class T, class C> It upper_bound(It first, It last, const T& v, C cmp) {
  if constexpr (__ftl_rand_it<It> && __ftl_cheap_cmp<remove_cvref_t<decltype(*first)>, C>) return __ftl_bound_flat<true>(first, last, v, cmp);
  else return __ftl_bound_search(first, last, [&](const auto& x) { return !cmp(v, x); });
}
template <class It, class T, class C> bool binary_search(It first, It last, const T& v, C cmp) {
  It p = std::lower_bound(first, last, v, cmp);
  return p != last && !cmp(v, *p);
}
struct __ftl_lt { template <class A, class B> bool operator()(const A& a, const B& b) const { return a < b; } };
template <class I1, class I2, class O, class C> O merge(I1 f1, I1 l1, I2 f2, I2 l2, O out, C cmp) {
  while (f1 != l1 && f2 != l2) {
    if (cmp(*f2, *f1)) { *out = *f2; ++f2; }
    else { *out = *f1; ++f1; }
    ++out;
  }
  for (; f1 != l1; ++f1, (void)++out) *out = *f1;
  for (; f2 != l2; ++f2, (void)++out) *out = *f2;
  return out;
}
template <class I1, class I2, class O> O merge(I1 f1, I1 l1, I2 f2, I2 l2, O out) { return merge(f1, l1, f2, l2, out, __ftl_lt()); }
template <class It, class C> void inplace_merge(It first, It mid, It last, C cmp) {
  using T = typename iterator_traits<It>::value_type;
  if (mid == last) return;
  while (first != mid && !cmp(*mid, *first)) ++first;
  if (first == mid) return;
  vector<T> buf;
  buf.reserve((unsigned long)std::distance(first, mid));
  for (It i = first; i != mid; ++i) buf.push_back(static_cast<T&&>(*i));
  auto b = buf.begin(), be = buf.end();
  It r = mid;
  *first = static_cast<T&&>(*r), ++r, ++first;
  for (; b != be && r != last; ++first)
    if (cmp(*r, *b)) *first = static_cast<T&&>(*r), ++r;
    else *first = static_cast<T&&>(*b), ++b;
  for (; b != be; ++b, (void)++first) *first = static_cast<T&&>(*b);
}
template <class It> void inplace_merge(It first, It mid, It last) { inplace_merge(first, mid, last, __ftl_lt()); }
template <class I1, class I2, class C> bool includes(I1 f1, I1 l1, I2 f2, I2 l2, C cmp) {
  for (; f2 != l2; ++f1) {
    if (f1 == l1 || cmp(*f2, *f1)) return false;
    if (!cmp(*f1, *f2)) ++f2;
  }
  return true;
}
template <class I1, class I2> bool includes(I1 f1, I1 l1, I2 f2, I2 l2) { return includes(f1, l1, f2, l2, __ftl_lt()); }
template <class It, class P, class T> void replace_if(It first, It last, P p, const T& v) {
  for (; first != last; ++first)
    if (p(*first)) *first = v;
}
template <class It, class F> void generate(It first, It last, F f) {
  for (; first != last; ++first) *first = f();
}
template <class It, class N, class F> It generate_n(It first, N n, F f) {
  if constexpr (!is_integral_v<N>) {
    return generate_n(first, static_cast<long>(n), f);
  } else {
    for (N i = 0; i < n; i++, (void)++first) *first = f();
    return first;
  }
}
struct __ftl_eq_pred { template <class A, class B> bool operator()(const A& a, const B& b) const { return a == b; } };
template <class It, class P = __ftl_eq_pred> It adjacent_find(It first, It last, P p = P()) {
  if (first == last) return last;
  It nx = first;
  for (++nx; nx != last; ++first, (void)++nx)
    if (p(*first, *nx)) return first;
  return last;
}
template <class I1, class I2, class P = __ftl_eq_pred> I1 search(I1 f1, I1 l1, I2 f2, I2 l2, P p = P()) {
  if (f2 == l2) return f1;
  for (;; ++f1) {
    while (f1 != l1 && !p(*f1, *f2)) ++f1;
    if (f1 == l1) return l1;
    I1 a = f1;
    I2 b = f2;
    for (;;) {
      if (++b == l2) return f1;
      if (++a == l1) return l1;
      if (!p(*a, *b)) break;
    }
  }
}
template <class It, class O, class F = minus<>> O adjacent_difference(It first, It last, O out, F op = F()) {
  if (first == last) return out;
  typename iterator_traits<It>::value_type prev = *first;
  *out = prev;
  for (++first, (void)++out; first != last; ++first, (void)++out) {
    decltype(prev) cur = *first;
    *out = op(cur, static_cast<decltype(prev)&&>(prev));
    prev = static_cast<decltype(cur)&&>(cur);
  }
  return out;
}
template <class It, class O, class T> O remove_copy(It first, It last, O out, const T& v) {
  for (; first != last; ++first)
    if (!(*first == v)) { *out = *first; ++out; }
  return out;
}
template <class It, class O, class P> O remove_copy_if(It first, It last, O out, P p) {
  for (; first != last; ++first)
    if (!p(*first)) { *out = *first; ++out; }
  return out;
}
template <class It, class O> O reverse_copy(It first, It last, O out) {
  while (first != last) { --last; *out = *last; ++out; }
  return out;
}
template <class It, class O> O rotate_copy(It first, It mid, It last, O out) {
  for (It i = mid; i != last; ++i, (void)++out) *out = *i;
  for (It i = first; i != mid; ++i, (void)++out) *out = *i;
  return out;
}
template <class It, class O, class P = __ftl_eq_pred> O unique_copy(It first, It last, O out, P pred = P()) {
  if (first == last) return out;
  if constexpr (is_base_of_v<forward_iterator_tag, typename iterator_traits<It>::iterator_category>) {
    It kept = first;
    *out = *first;
    for (++out; ++first != last;)
      if (!pred(*kept, *first)) { kept = first; *out = *first; ++out; }
  } else if constexpr (requires { requires is_base_of_v<forward_iterator_tag, typename iterator_traits<O>::iterator_category>
                                      && is_same_v<typename iterator_traits<O>::value_type, typename iterator_traits<It>::value_type>; }) {
    *out = *first;
    while (++first != last)
      if (!pred(*out, *first)) *++out = *first;
    ++out;
  } else {
    typename iterator_traits<It>::value_type prev = *first;
    *out = prev;
    for (++out; ++first != last;)
      if (!pred(prev, *first)) { prev = *first; *out = prev; ++out; }
  }
  return out;
}
template <class It, class C = __ftl_lt> It is_sorted_until(It first, It last, C comp = C()) {
  if (first == last) return last;
  It nx = first;
  for (++nx; nx != last; ++first, (void)++nx)
    if (comp(*nx, *first)) return nx;
  return last;
}
template <class I> long __ftl_span_len(I f, I l) {
  if constexpr (requires { l - f; }) return (long)(l - f);
  else {
    long n = 0;
    for (; f != l; ++f) n++;
    return n;
  }
}
template <class I1, class I2, class P> bool __ftl_same_counts(I1 f1, I1 l1, I2 f2, I2 l2, P& p) {
  for (I1 cur = f1; cur != l1; ++cur) {
    bool counted = false;
    for (I1 e = f1; e != cur; ++e)
      if (p(*e, *cur)) {
        counted = true;
        break;
      }
    if (counted) continue;
    long there = 0;
    for (I2 k = f2; k != l2; ++k)
      there += p(*cur, *k) ? 1 : 0;
    if (there == 0) return false;
    long here = 1;
    I1 k = cur;
    for (++k; k != l1; ++k)
      here += p(*cur, *k) ? 1 : 0;
    if (here != there) return false;
  }
  return true;
}
template <class I1, class I2, class P> bool is_permutation(I1 f1, I1 l1, I2 f2, P p) {
  for (; f1 != l1 && p(*f1, *f2); ++f1) ++f2;
  if (f1 == l1) return true;
  I2 l2 = f2;
  for (I1 i = f1; i != l1; ++i) ++l2;
  return __ftl_same_counts(f1, l1, f2, l2, p);
}
template <class I1, class I2, class P> bool is_permutation(I1 f1, I1 l1, I2 f2, I2 l2, P p) {
  if constexpr (requires { l1 - f1; l2 - f2; })
    if (l1 - f1 != l2 - f2) return false;
  for (; f1 != l1 && f2 != l2 && p(*f1, *f2); ++f1) ++f2;
  if (__ftl_span_len(f1, l1) != __ftl_span_len(f2, l2)) return false;
  return __ftl_same_counts(f1, l1, f2, l2, p);
}
template <class I1, class I2> bool is_permutation(I1 f1, I1 l1, I2 f2, I2 l2) {
  return is_permutation(f1, l1, f2, l2, __ftl_eq_pred());
}
template <class I1, class I2> bool is_permutation(I1 f1, I1 l1, I2 f2) { return is_permutation(f1, l1, f2, __ftl_eq_pred()); }
template <class P, class Pr = equal_to<>> struct default_searcher {
  P __b, __e;
  Pr __p;
  default_searcher(P b, P e, Pr p = Pr()) : __b(b), __e(e), __p(p) {}
  template <class I> pair<I, I> operator()(I f, I l) const {
    I r = std::search(f, l, __b, __e, __p);
    I e = r;
    if (r != l) for (P k = __b; k != __e; ++k) ++e;
    return pair<I, I>(r, e);
  }
};
template <class P, class Pr> struct __ftl_skip_searcher : default_searcher<P, Pr> {
  using V = typename iterator_traits<P>::value_type;
  static constexpr bool __ok = __ftl_rand_it<P> && is_integral_v<V> && (is_same_v<Pr, equal_to<>> || is_same_v<Pr, equal_to<V>>);
  unsigned __skip[__ok ? 256 : 1];
  __ftl_skip_searcher(P b, P e, Pr p) : default_searcher<P, Pr>(b, e, p) {
    if constexpr (__ok) {
      long m = e - b, top = 0x7fffffff;
      for (unsigned& s : __skip) s = (unsigned)min(m, top);
      for (; m > 1; ++b) __skip[(unsigned char)*b] = (unsigned)min(--m, top);
    }
  }
  template <class I> pair<I, I> operator()(I f, I l) const {
    if constexpr (__ok && __ftl_rand_it<I> && is_same_v<typename iterator_traits<I>::value_type, V>) {
      long m = this->__e - this->__b;
      if (m > 1) {
        const V z = this->__b[m - 1];
        long w = 0;
        for (long n = l - f; n >= m;) {
          const V c = f[m - 1];
          if (c == z) {
            long i = 0;
            while (i < m - 1 && f[i] == this->__b[i]) ++i;
            if (i == m - 1) return pair<I, I>(f, f + m);
            if ((w += i) > 4 * m + 64) return default_searcher<P, Pr>::operator()(f, l);
          }
          long d = __skip[(unsigned char)c];
          if (d == m) f += m, n -= m;
          else f += d, n -= d, w += 8 - 4 * d;
        }
        return pair<I, I>(l, l);
      }
    }
    return default_searcher<P, Pr>::operator()(f, l);
  }
};
template <class P, class H = hash<typename iterator_traits<P>::value_type>, class Pr = equal_to<>> struct boyer_moore_searcher : __ftl_skip_searcher<P, Pr> {
  boyer_moore_searcher(P b, P e, H = H(), Pr p = Pr()) : __ftl_skip_searcher<P, Pr>(b, e, p) {}
};
template <class P, class H = hash<typename iterator_traits<P>::value_type>, class Pr = equal_to<>> struct boyer_moore_horspool_searcher : __ftl_skip_searcher<P, Pr> {
  boyer_moore_horspool_searcher(P b, P e, H = H(), Pr p = Pr()) : __ftl_skip_searcher<P, Pr>(b, e, p) {}
};
template <class P> default_searcher(P, P) -> default_searcher<P>;
template <class P, class Pr> default_searcher(P, P, Pr) -> default_searcher<P, Pr>;
template <class P> boyer_moore_searcher(P, P) -> boyer_moore_searcher<P>;
template <class P, class H> boyer_moore_searcher(P, P, H) -> boyer_moore_searcher<P, H>;
template <class P, class H, class Pr> boyer_moore_searcher(P, P, H, Pr) -> boyer_moore_searcher<P, H, Pr>;
template <class P> boyer_moore_horspool_searcher(P, P) -> boyer_moore_horspool_searcher<P>;
template <class P, class H> boyer_moore_horspool_searcher(P, P, H) -> boyer_moore_horspool_searcher<P, H>;
template <class P, class H, class Pr> boyer_moore_horspool_searcher(P, P, H, Pr) -> boyer_moore_horspool_searcher<P, H, Pr>;
template <class I, class S> I search(I f, I l, const S& s) requires requires(I i) { { s(i, i).first } -> convertible_to<I>; } {
  return s(f, l).first;
}
template <class I1, class I2> auto lexicographical_compare_three_way(I1 b1, I1 e1, I2 b2, I2 e2) {
  using R = decltype(*b1 <=> *b2);
  for (; b1 != e1 && b2 != e2; ++b1, (void)++b2) {
    R c = *b1 <=> *b2;
    if (c != 0) return c;
  }
  return b1 != e1 ? R(strong_ordering::greater) : b2 != e2 ? R(strong_ordering::less) : R(strong_ordering::equal);
}
template <class I1, class I2, class C> auto lexicographical_compare_three_way(I1 b1, I1 e1, I2 b2, I2 e2, C comp) {
  using R = decltype(comp(*b1, *b2));
  for (; b1 != e1 && b2 != e2; ++b1, (void)++b2) {
    R c = comp(*b1, *b2);
    if (c != 0) return c;
  }
  return b1 != e1 ? R(strong_ordering::greater) : b2 != e2 ? R(strong_ordering::less) : R(strong_ordering::equal);
}
template <class T> pair<const T&, const T&> minmax(const T& a, const T& b) {
  return b < a ? pair<const T&, const T&>(b, a) : pair<const T&, const T&>(a, b);
}
template <class T, class C> pair<const T&, const T&> minmax(const T& a, const T& b, C c) {
  return c(b, a) ? pair<const T&, const T&>(b, a) : pair<const T&, const T&>(a, b);
}
template <class T, class C> pair<T, T> minmax(initializer_list<T> l, C c) {
  const T* p = l.begin();
  const T* e = l.end();
  const T* lo = p;
  const T* hi = p;
  for (++p; p != e; p += 2) {
    if (p + 1 == e) {
      if (c(*p, *lo)) lo = p;
      else if (!c(*p, *hi)) hi = p;
      break;
    }
    const T* a = p;
    const T* b = p + 1;
    if (c(*b, *a)) a = b, b = p;
    if (c(*a, *lo)) lo = a;
    if (!c(*b, *hi)) hi = b;
  }
  return pair<T, T>(*lo, *hi);
}
template <class T> pair<T, T> minmax(initializer_list<T> l) { return minmax(l, __ftl_lt()); }
//@section algorithm numeric iterator functional utility charconv system_error filesystem fstream flat_map flat_set
template <class It, class C = __ftl_lt> void make_heap(It first, It last, C c = C()) {
  __ftl_heap_build<__ftl_val_t<It>>(first, last - first, c);
}
template <class T, class C = __ftl_lt> void push_heap(T* first, T* last, C c = C()) {
  __ftl_heap_grow<T>(first, last - first, c);
}
template <class It, class C = __ftl_lt> void pop_heap(It first, It last, C c = C()) {
  long n = last - first;
  if (n > 1) __ftl_heap_take_top<__ftl_val_t<It>>(first, n - 1, first + (n - 1), c);
}
template <class It, class C = __ftl_lt> void sort_heap(It first, It last, C c = C()) {
  __ftl_heap_drain<__ftl_val_t<It>>(first, last - first, c);
}
template <class It, class C = __ftl_lt> bool is_heap(It first, It last, C c = C()) {
  return __ftl_heap_extent(first, last - first, c) == last - first;
}
//@section algorithm numeric iterator functional flat_map flat_set
template <class It, class T> pair<It, It> equal_range(It first, It last, const T& v) {
  first = std::lower_bound(first, last, v);
  return pair<It, It>(first, std::upper_bound(first, last, v));
}
template <class It, class T, class C> pair<It, It> equal_range(It first, It last, const T& v, C cmp) {
  first = std::lower_bound(first, last, v, cmp);
  return pair<It, It>(first, std::upper_bound(first, last, v, cmp));
}
template <class It, class P = __ftl_eq_pred> It unique(It first, It last, P pred = P()) {
  first = std::adjacent_find(first, last, pred);
  if (first == last) return last;
  It out = first;
  ++first;
  while (++first != last)
    if (!pred(*out, *first)) *++out = static_cast<remove_cvref_t<decltype(*first)>&&>(*first);
  return ++out;
}
template <class It> void __ftl_flip(It a, It b) {
  while (a != b) {
    if (a == --b) break;
    std::iter_swap(a, b);
    ++a;
  }
}
template <bool next, class It, class C> bool __ftl_permute(It first, It last, C& c) {
  auto before = [&](It x, It y) -> bool { return next ? bool(c(*x, *y)) : bool(c(*y, *x)); };
  if (first == last) return false;
  It head = last;
  --head;
  while (head != first) {
    It pivot = head;
    --pivot;
    if (before(pivot, head)) {
      It succ = last;
      do --succ;
      while (!before(pivot, succ));
      std::iter_swap(pivot, succ);
      __ftl_flip(head, last);
      return true;
    }
    head = pivot;
  }
  __ftl_flip(first, last);
  return false;
}
template <class It, class C = __ftl_lt> bool next_permutation(It first, It last, C c = C()) { return __ftl_permute<true>(first, last, c); }
template <class It, class C = __ftl_lt> bool prev_permutation(It first, It last, C c = C()) { return __ftl_permute<false>(first, last, c); }
template <class T> constexpr bool __ftl_num_int = is_integral_v<T> && !is_same_v<remove_cv_t<T>, bool>;
template <class M, class N> constexpr decltype(true ? M() : N()) gcd(M m, N n) {
  static_assert(__ftl_num_int<M> && __ftl_num_int<N>, "std::gcd and std::lcm need integer types other than bool");
  using T = decltype(true ? M() : N());
  T a = m < 0 ? T(-T(m)) : T(m), b = n < 0 ? T(-T(n)) : T(n);
  while (b) { T t = a % b; a = b; b = t; }
  return a;
}
template <class T> constexpr T __gcd(T m, T n) {
  while (n != 0) { T t = m % n; m = n; n = t; }
  return m;
}
template <class M, class N> constexpr decltype(true ? M() : N()) lcm(M m, N n) {
  static_assert(__ftl_num_int<M> && __ftl_num_int<N>, "std::gcd and std::lcm need integer types other than bool");
  using T = decltype(true ? M() : N());
  if (m == 0 || n == 0) return 0;
  T a = m < 0 ? T(-T(m)) : T(m), b = n < 0 ? T(-T(n)) : T(n);
  return a / gcd(a, b) * b;
}
