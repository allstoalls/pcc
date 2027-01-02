// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section *
[[ftl::hooks(lib_move = move, lib_forward = forward)]];
template <class T> struct remove_reference { using type = T; };
template <class T> struct remove_reference<T&> { using type = T; };
template <class T> struct remove_reference<T&&> { using type = T; };
template <class T> [[nodiscard]] constexpr typename remove_reference<T>::type&& move(T&& t) noexcept {
  return static_cast<typename remove_reference<T>::type&&>(t);
}
template <class T> [[nodiscard]] constexpr T&& forward(typename remove_reference<T>::type& t) noexcept { return static_cast<T&&>(t); }
template <class T> [[nodiscard]] constexpr T&& forward(typename remove_reference<T>::type&& t) noexcept { return static_cast<T&&>(t); }
[[ftl::hooks(lib_invoke = invoke)]];
//@cuda
template <class F, class... A>
requires requires(F&& f, A&&... a) { invoke(static_cast<F&&>(f), static_cast<A&&>(a)...); }
constexpr decltype(auto) invoke(F&& f, A&&... a) {
//@else
template <class F, class... A> constexpr decltype(auto) invoke(F&& f, A&&... a) {
//@end-cuda
  return invoke(static_cast<F&&>(f), static_cast<A&&>(a)...);
}
[[ftl::hooks(lib_vector = vector, lib_basic_string = basic_string, lib_char_traits = char_traits)]];
//@cuda
template <class F> using __ftl_function_t = function<F>;
template <class F> using __ftl_move_only_function_t = move_only_function<F>;
//@end-cuda
template <class T, class A = allocator<T>> class vector;
template <class C, class Tr = char_traits<C>, class A = allocator<C>> class basic_string;
typedef basic_string<char> string;
template <class T>
struct initializer_list {
  using value_type = T;
  using reference = const T&;
  using const_reference = const T&;
  using size_type = unsigned long;
  using iterator = const T*;
  using const_iterator = const T*;
  const T* b = nullptr;
  long n = 0;
  const T* begin() const { return b; }
  const T* end() const { return b + n; }
  unsigned long size() const { return n; }
};
[[ftl::hooks(lib_max = max, lib_min = min)]];
template <class T, class... C> constexpr const T& max(const T& a, const T& b, C... c) {
  if constexpr (sizeof...(C) != 0) return (c(a, b), ...) ? b : a;
  else return a < b ? b : a;
}
template <class T, class... C> constexpr T max(initializer_list<T> l, C... c) {
#if defined(__aarch64__)
  if constexpr (sizeof...(C) == 0 && is_arithmetic_v<T>) {
    T r = l.b[0];
    for (long k = 1; k < l.n; k++) {
      T x = l.b[k];
      r = r < x ? x : r;
    }
    return r;
  }
#endif
  const T* m = l.begin();
  for (const T* p = m; ++p < l.end();)
    if constexpr (sizeof...(C) != 0) m = (c(*m, *p), ...) ? p : m;
    else m = *m < *p ? p : m;
  return *m;
}
template <class T, class... C> constexpr const T& min(const T& a, const T& b, C... c) {
  if constexpr (sizeof...(C) != 0) return (c(b, a), ...) ? b : a;
  else return b < a ? b : a;
}
template <class T, class... C> constexpr T min(initializer_list<T> l, C... c) {
#if defined(__aarch64__)
  if constexpr (sizeof...(C) == 0 && is_arithmetic_v<T>) {
    T r = l.b[0];
    for (long k = 1; k < l.n; k++) {
      T x = l.b[k];
      r = x < r ? x : r;
    }
    return r;
  }
#endif
  const T* m = l.begin();
  for (const T* p = m; ++p < l.end();)
    if constexpr (sizeof...(C) != 0) m = (c(*p, *m), ...) ? p : m;
    else m = *p < *m ? p : m;
  return *m;
}
template <unsigned long N> struct __ftl_uint_n { using type = unsigned long; };
template <> struct __ftl_uint_n<1> { using type = unsigned char; };
template <> struct __ftl_uint_n<2> { using type = unsigned short; };
template <> struct __ftl_uint_n<4> { using type = unsigned int; };
template <class T> long __ftl_tobits(const T& v) {
  if constexpr (is_integral_v<T> || is_enum_v<T> || is_pointer_v<T>) return (long)v;
  else {
    typename __ftl_uint_n<sizeof(T)>::type u = 0;
    memcpy(&u, &v, sizeof(T) < 8 ? sizeof(T) : 8);
    return (long)u;
  }
}
template <class T> T __ftl_frombits(long b) {
  using U = typename __ftl_uint_n<sizeof(T)>::type;
  if constexpr (is_same_v<T, bool>) return (U)b != 0;
  else if constexpr (is_integral_v<T> || is_enum_v<T>) return (T)(U)b;
  else if constexpr (is_pointer_v<T>) return (T)b;
  else return __builtin_bit_cast(T, (U)b);
}
template <class T> constexpr bool __ftl_lock_free = sizeof(T) == 1 || sizeof(T) == 2 || sizeof(T) == 4 || sizeof(T) == 8;
template <class T> bool __ftl_aeq(const T& a, const T& b) {
  if constexpr (__ftl_lock_free<T>) {
    using U = typename __ftl_uint_n<sizeof(T)>::type;
    return (U)__ftl_tobits(a) == (U)__ftl_tobits(b);
  } else return memcmp(&a, &b, sizeof(T)) == 0;
}
//@cuda
#if defined(__aarch64__) || defined(__x86_64__)
//@else
#if defined(__aarch64__)
//@end-cuda
#define __FTL_ORDER(...) , __VA_ARGS__
//@cuda
#define __FTL_ORDER_OR_5(m) (m)
//@end-cuda
#else
#define __FTL_ORDER(...)
//@cuda
#define __FTL_ORDER_OR_5(m) 5
//@end-cuda
#endif
template <class T> T __ftl_aload(const T* p __FTL_ORDER(int m = 5)) {
  if constexpr (__ftl_lock_free<T>) return __ftl_frombits<T>(__builtin_ftl_asm(11 | sizeof(T) << 8, 0, p __FTL_ORDER(m)));
  else if constexpr (sizeof(T) == 16) {
    alignas(16) unsigned char b[16];
//@cuda
    __ftl_atomic_load16(p, b, __FTL_ORDER_OR_5(m));
//@else
    __ftl_atomic_load16(p, b);
//@end-cuda
    return *(T*)b;
  } else {
    __ftl_atomic_lock(p);
    T v = *p;
    __ftl_atomic_unlock(p);
    return v;
  }
}
template <class T> void __ftl_astore(T* p, T v, int o) {
  if constexpr (__ftl_lock_free<T>) {
#if defined(__aarch64__)
    __builtin_ftl_asm(12 | sizeof(T) << 8, 0, p, __ftl_tobits(v), o);
#else
//@cuda
    if (o == 5) __builtin_ftl_asm(13 | sizeof(T) << 8, 0, p, __ftl_tobits(v) __FTL_ORDER(o));
    else __builtin_ftl_asm(12 | sizeof(T) << 8, 0, p, __ftl_tobits(v) __FTL_ORDER(o));
//@else
    if (o == 5) __builtin_ftl_asm(13 | sizeof(T) << 8, 0, p, __ftl_tobits(v));
    else __builtin_ftl_asm(12 | sizeof(T) << 8, 0, p, __ftl_tobits(v));
//@end-cuda
#endif
//@cuda
  } else if constexpr (sizeof(T) == 16) __ftl_atomic_rmw16(p, &v, nullptr, 6, o);
//@else
  } else if constexpr (sizeof(T) == 16) __ftl_atomic_rmw16(p, &v, nullptr, 6);
//@end-cuda
  else {
    __ftl_atomic_lock(p);
    *p = v;
    __ftl_atomic_unlock(p);
  }
}
template <class T> T __ftl_axchg(T* p, T v __FTL_ORDER(int m = 5)) {
  if constexpr (__ftl_lock_free<T>) return __ftl_frombits<T>(__builtin_ftl_asm(13 | sizeof(T) << 8, 0, p, __ftl_tobits(v) __FTL_ORDER(m)));
  else if constexpr (sizeof(T) == 16) {
    alignas(16) unsigned char b[16];
//@cuda
    __ftl_atomic_rmw16(p, &v, b, 6, __FTL_ORDER_OR_5(m));
//@else
    __ftl_atomic_rmw16(p, &v, b, 6);
//@end-cuda
    return *(T*)b;
  } else {
    __ftl_atomic_lock(p);
    T o = *p;
    *p = v;
    __ftl_atomic_unlock(p);
    return o;
  }
}
template <class T> bool __ftl_acas(T* p, T& e, T d __FTL_ORDER(int m = 5, int f = 0)) {
  if constexpr (__ftl_lock_free<T>) {
    using U = typename __ftl_uint_n<sizeof(T)>::type;
    long eb = __ftl_tobits(e);
    long o = __builtin_ftl_asm(15 | sizeof(T) << 8, eb, p, __ftl_tobits(d) __FTL_ORDER(m | f << 3));
    if ((U)o == (U)eb) return true;
    e = __ftl_frombits<T>(o);
    return false;
//@cuda
  } else if constexpr (sizeof(T) == 16) return __ftl_atomic_cas16(p, &e, &d, __FTL_ORDER_OR_5(m > f ? m : f));
//@else
  } else if constexpr (sizeof(T) == 16) return __ftl_atomic_cas16(p, &e, &d);
//@end-cuda
  else {
    __ftl_atomic_lock(p);
    bool ok = memcmp(p, &e, sizeof(T)) == 0;
    if (ok) *p = d;
    else e = *p;
    __ftl_atomic_unlock(p);
    return ok;
  }
}
template <class T> consteval bool __ftl_padded() {
  if constexpr (!is_integral_v<T> && !is_enum_v<T> && !is_pointer_v<T>) {
    unsigned char b[sizeof(T)];
    for (unsigned char& c : b) c = 0xff;
    __builtin_clear_padding((T*)b);
    for (unsigned char c : b)
      if (c != 0xff) return true;
  }
  return false;
}
template <class T> bool __ftl_aveq(const void* a, const void* b) {
  alignas(T) unsigned char x[sizeof(T)], y[sizeof(T)];
  memcpy(x, a, sizeof(T)), memcpy(y, b, sizeof(T));
  __builtin_clear_padding((T*)x), __builtin_clear_padding((T*)y);
  return memcmp(x, y, sizeof(T)) == 0;
}
template <class T> bool __ftl_acasv(T* p, T& e, T d __FTL_ORDER(int m = 5, int f = 0)) {
  if constexpr (!__ftl_padded<T>()) return __ftl_acas(p, e, d __FTL_ORDER(m, f));
  else if constexpr (__ftl_lock_free<T> || sizeof(T) == 16) {
    conditional_t<sizeof(T) == 16, unsigned __int128, typename __ftl_uint_n<sizeof(T)>::type> x, n;
    memcpy(&x, &e, sizeof(T)), memcpy(&n, &d, sizeof(T));
    while (!__ftl_acas((decltype(x)*)p, x, n __FTL_ORDER(m, f)))
      if (!__ftl_aveq<T>(&x, &e)) return memcpy(&e, &x, sizeof(T)), false;
    return true;
  } else {
    __ftl_atomic_lock(p);
    bool ok = __ftl_aveq<T>(p, &e);
    if (ok) *p = d;
    else e = *p;
    __ftl_atomic_unlock(p);
    return ok;
  }
}
template <int Op, class T, class D> T __ftl_afetch(T* p, D d __FTL_ORDER(int m = 5)) {
  if constexpr (__ftl_lock_free<T> && (is_pointer_v<T> || (is_integral_v<T> && !is_same_v<T, bool>))) {
    long v;
    if constexpr (is_pointer_v<T>) v = (long)d * (long)sizeof(**p);
    else v = (long)(T)d;
    if constexpr (Op == 0) return __ftl_frombits<T>(__builtin_ftl_asm(14 | sizeof(T) << 8, 0, p, v __FTL_ORDER(m)));
    else if constexpr (Op == 1) return __ftl_frombits<T>(__builtin_ftl_asm(14 | sizeof(T) << 8, 0, p, -v __FTL_ORDER(m)));
    else if constexpr (Op == 2) return __ftl_frombits<T>(__builtin_ftl_asm(16 | sizeof(T) << 8, 0, p, v __FTL_ORDER(m)));
    else if constexpr (Op == 3) return __ftl_frombits<T>(__builtin_ftl_asm(17 | sizeof(T) << 8, 0, p, v __FTL_ORDER(m)));
    else return __ftl_frombits<T>(__builtin_ftl_asm(18 | sizeof(T) << 8, 0, p, v __FTL_ORDER(m)));
  } else {
//@cuda
    T o = __ftl_aload(p __FTL_ORDER(0));
//@else
    T o = __ftl_aload(p);
//@end-cuda
    for (;;) {
      T n;
      if constexpr (Op == 0) n = (T)(o + d);
      else if constexpr (Op == 1) n = (T)(o - d);
      else if constexpr (Op == 2) n = (T)(o & d);
      else if constexpr (Op == 3) n = (T)(o | d);
      else n = (T)(o ^ d);
      if (__ftl_acas(p, o, n __FTL_ORDER(m))) return o;
    }
  }
}
inline void* __ftl_cas_null(void** p, void* d) { return (void*)__builtin_ftl_asm(15 | sizeof(void*) << 8, 0, p, (long)d); }
template <class T> T __atomic_load_n(const T* p, int m) { return __ftl_aload(p __FTL_ORDER(m)); }
template <class T, class U> void __atomic_load(const volatile T* p, U* r, int m) { *(T*)r = __ftl_aload((const T*)p __FTL_ORDER(m)); }
template <class T, class U> void __atomic_store_n(T* p, U v, int o) {
  using N = remove_volatile_t<T>;
  __ftl_astore((N*)p, (N)v, o);
}
template <class T, class U> void __atomic_store(volatile T* p, U* v, int o) { __ftl_astore((T*)p, *(T*)v, o); }
template <class T, class U> T __atomic_exchange_n(T* p, U v, int m) {
  using N = remove_volatile_t<T>;
  return __ftl_axchg((N*)p, (N)v __FTL_ORDER(m));
}
template <class T, class U, class V> void __atomic_exchange(volatile T* p, U* v, V* r, int m) {
  *(T*)r = __ftl_axchg((T*)p, *(T*)v __FTL_ORDER(m));
}
template <class T, class E, class U> bool __atomic_compare_exchange_n(T* p, E* e, U d, bool, int m, int f) {
  using N = remove_volatile_t<T>;
  return __ftl_acas((N*)p, *(N*)e, (N)d __FTL_ORDER(m, f));
}
template <class T, class U, class V> bool __atomic_compare_exchange(volatile T* p, U* e, V* d, bool, int m, int f) {
  return __ftl_acas((T*)p, *(T*)e, *(T*)d __FTL_ORDER(m, f));
}
template <int Op, bool New = false, class T, class U> T __ftl_abyte(T* p, U v __FTL_ORDER(int m = 5)) {
  if constexpr (is_pointer_v<T>) {
    unsigned long o = __ftl_afetch<Op>((unsigned long*)p, (unsigned long)v __FTL_ORDER(m));
    return (T)(New ? (Op ? o - v : o + v) : o);
  } else {
    auto o = __ftl_afetch<Op>(p, v __FTL_ORDER(m));
    if constexpr (New && is_integral_v<T> && sizeof(T) <= 8)
      return (T)(Op ? (unsigned long)o - (unsigned long)(T)v : (unsigned long)o + (unsigned long)(T)v);
    else return New ? (T)(Op ? o - v : o + v) : o;
  }
}
template <class T, class U> T __atomic_fetch_add(T* p, U v, int m) { return __ftl_abyte<0>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_fetch_sub(T* p, U v, int m) { return __ftl_abyte<1>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_fetch_and(T* p, U v, int m) { return __ftl_afetch<2>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_fetch_or(T* p, U v, int m) { return __ftl_afetch<3>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_fetch_xor(T* p, U v, int m) { return __ftl_afetch<4>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_add_fetch(T* p, U v, int m) { return __ftl_abyte<0, true>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_sub_fetch(T* p, U v, int m) { return __ftl_abyte<1, true>(p, v __FTL_ORDER(m)); }
template <class T, class U> T __atomic_and_fetch(T* p, U v, int m) { return (T)(__ftl_afetch<2>(p, v __FTL_ORDER(m)) & v); }
template <class T, class U> T __atomic_or_fetch(T* p, U v, int m) { return (T)(__ftl_afetch<3>(p, v __FTL_ORDER(m)) | v); }
template <class T, class U> T __atomic_xor_fetch(T* p, U v, int m) { return (T)(__ftl_afetch<4>(p, v __FTL_ORDER(m)) ^ v); }
template <class T> bool __atomic_test_and_set(T* p, int m) { return __ftl_axchg((bool*)p, true __FTL_ORDER(m)); }
template <class T> void __atomic_clear(T* p, int o) { __ftl_astore((bool*)p, false, o); }
inline void __atomic_thread_fence(int o) {
#if defined(__aarch64__)
  if (o == 1 || o == 2) __builtin_ftl_asm(6 | 1 << 8);
  else if (o) __builtin_ftl_asm(6);
#else
  if (o == 5) __builtin_ftl_asm(6 | 1 << 8);
#endif
//@cuda
  else __builtin_ftl_asm(10 __FTL_ORDER(o));
//@else
  else __builtin_ftl_asm(10);
//@end-cuda
}
inline void __atomic_signal_fence(int) { __builtin_ftl_asm(10); }
constexpr bool __atomic_always_lock_free(unsigned long n, const volatile void*) { return n == 1 || n == 2 || n == 4 || n == 8; }
constexpr bool __atomic_is_lock_free(unsigned long n, const volatile void*) { return n <= 8; }
template <class T, class U> T __sync_fetch_and_add(T* p, U v) { return __ftl_abyte<0>(p, v); }
template <class T, class U> T __sync_fetch_and_sub(T* p, U v) { return __ftl_abyte<1>(p, v); }
template <class T, class U> T __sync_fetch_and_and(T* p, U v) { return __ftl_afetch<2>(p, v); }
template <class T, class U> T __sync_fetch_and_or(T* p, U v) { return __ftl_afetch<3>(p, v); }
template <class T, class U> T __sync_fetch_and_xor(T* p, U v) { return __ftl_afetch<4>(p, v); }
template <class T, class U> T __sync_add_and_fetch(T* p, U v) { return __ftl_abyte<0, true>(p, v); }
template <class T, class U> T __sync_sub_and_fetch(T* p, U v) { return __ftl_abyte<1, true>(p, v); }
template <class T, class U> T __sync_and_and_fetch(T* p, U v) { return (T)(__ftl_afetch<2>(p, v) & v); }
template <class T, class U> T __sync_or_and_fetch(T* p, U v) { return (T)(__ftl_afetch<3>(p, v) | v); }
template <class T, class U> T __sync_xor_and_fetch(T* p, U v) { return (T)(__ftl_afetch<4>(p, v) ^ v); }
template <class T, class U> T __ftl_afetch_nand(T* p, U v) {
  using N = remove_volatile_t<T>;
  N* q = (N*)p;
  N o = __ftl_aload(q);
  while (!__ftl_acas(q, o, (N)~(o & (N)v))) {}
  return o;
}
template <class T, class U> T __sync_fetch_and_nand(T* p, U v) { return __ftl_afetch_nand(p, v); }
template <class T, class U> T __sync_nand_and_fetch(T* p, U v) { return (T)~(__ftl_afetch_nand(p, v) & (T)v); }
template <class T, class U> T __atomic_fetch_nand(T* p, U v, int) { return __ftl_afetch_nand(p, v); }
template <class T, class U> T __atomic_nand_fetch(T* p, U v, int) { return (T)~(__ftl_afetch_nand(p, v) & (T)v); }
template <class T, class U, class V> T __sync_val_compare_and_swap(T* p, U o, V n) {
  using N = remove_volatile_t<T>;
  N e = (N)o;
  __ftl_acas((N*)p, e, (N)n);
  return e;
}
template <class T, class U, class V> bool __sync_bool_compare_and_swap(T* p, U o, V n) {
  using N = remove_volatile_t<T>;
  N e = (N)o;
  return __ftl_acas((N*)p, e, (N)n);
}
template <class T, class U> T __sync_lock_test_and_set(T* p, U v) {
  using N = remove_volatile_t<T>;
  return __ftl_axchg((N*)p, (N)v);
}
template <class T> void __sync_lock_release(T* p) {
  using N = remove_volatile_t<T>;
  __ftl_astore((N*)p, (N)0, 3);
}
inline void __sync_synchronize() { __atomic_thread_fence(5); }

//@section locale
inline bool __ftl_env_locale(int) { return __ftl_env_utf8(); }
//@section iterator locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
inline bool __ftl_env_locale(long) { return false; }
struct locale {
  class facet {
   public:
    long __rc = 0, __keep;
    facet(const facet&) = delete;

   protected:
    explicit facet(unsigned long refs = 0) : __keep((long)refs) {}
    virtual ~facet() {}
    friend struct locale;
  };
  class id {
   public:
    mutable long __i = 0;
    id() {}
    long __slot() const {
      static long n = 0;
      long i = __ftl_aload(&__i);
      if (i) return i;
      long e = 0;
      i = __ftl_afetch<0>(&n, 1L) + 1;
      return __ftl_acas(&__i, e, i) ? i : e;
    }
  };
  struct __rep {
    long rc, n;
    const char* name;
    bool utf8;
    facet* f[1];
  };
  typedef int category;
  static constexpr category none = 0;
  static constexpr category collate = 1;
  static constexpr category ctype = 2;
  static constexpr category monetary = 4;
  static constexpr category numeric = 8;
  static constexpr category time = 16;
  static constexpr category messages = 32;
  static constexpr category all = 63;
  __rep* __r = nullptr;
  static inline __rep* __global = nullptr;
  struct __classic {};
  locale(__classic) noexcept {}
  locale() noexcept : __r(__global) {
    __share();
  }
  locale(const locale& o, const char* n, category c) : locale(o) {
    bool u = __check(n);
    if ((c & ctype) && u != __utf8()) *this = locale(o, n, u, c == all);
  }
  locale(const locale& o, const string& n, category c) : locale(o, n.c_str(), c) {}
  explicit locale(const char* n) : locale(__classic()) {
    if (__check(n)) *this = locale(*this, n, true, true);
  }
  explicit locale(const string& n) : locale(n.c_str()) {}
  locale(const locale& o, const char* n, bool utf8, bool whole) : locale(o, (facet*)nullptr, 0) {
    __r->utf8 = utf8;
    if (whole) __r->name = !utf8 ? "C" : !strcmp(n, "C.utf8") ? "C.utf8" : "C.UTF-8";
  }
  bool __utf8() const { return __r && __r->utf8; }
  static bool __check(const char* n) {
    if (!n) throw runtime_error("locale::locale: null name");
    if (!n[0]) return __ftl_env_locale(0);
    if (!strcmp(n, "C.UTF-8") || !strcmp(n, "C.utf8")) return true;
    if (strcmp(n, "C") && strcmp(n, "POSIX"))
      throw runtime_error(string("FTLC does not support named locales (\"") + n + "\")");
    return false;
  }
  locale(const locale& o) noexcept : __r(o.__r) {
    __share();
  }
  template <class F> locale(const locale& o, F* f) : locale(o, f, F::id.__slot()) {}
  locale(const locale& o, facet* f, long slot) {
    long n = o.__r && o.__r->n > slot ? o.__r->n : slot + 1;
    __r = (__rep*)calloc(1, sizeof(__rep) + sizeof(facet*) * (unsigned long)n);
    __r->rc = 1, __r->n = n, __r->utf8 = o.__utf8();
    for (long i = 0; o.__r && i < o.__r->n; i++) __r->f[i] = o.__r->f[i];
    if (f) __r->f[slot] = f;
    for (long i = 0; i < n; i++)
      if (__r->f[i]) __add(__r->f[i]->__rc, 1);
  }
  ~locale() { __drop(); }
  locale& operator=(const locale& o) noexcept {
    o.__share();
    __drop();
    __r = o.__r;
    return *this;
  }
  static long __add(long& n, long d) { return __builtin_ftl_asm(14 | sizeof(long) << 8, 0, &n, d); }
  void __share() const {
    if (__r) __add(__r->rc, 1);
  }
  void __drop() {
    if (!__r || __add(__r->rc, -1) != 1) return;
    for (long i = 0; i < __r->n; i++) {
      facet* f = __r->f[i];
      if (f && __add(f->__rc, -1) == 1 && !f->__keep) delete f;
    }
    free(__r);
  }
  const facet* __find(const id& i) const {
    long slot = i.__slot();
    return __r && slot < __r->n ? __r->f[slot] : nullptr;
  }
  template <class F> locale combine(const locale& o) const {
    const facet* f = o.__find(F::id);
    if (!f && !requires { requires is_same_v<typename F::__ftl_std_facet, F>; })
      throw runtime_error("locale::combine: locale does not have the facet");
    locale r(*this, (F*)const_cast<facet*>(f));
    if (facet*& s = r.__r->f[F::id.__slot()]; !f && s) __add(s->__rc, -1), s = nullptr;
    if constexpr (requires { requires is_same_v<typename F::intern_type, wchar_t> && is_same_v<typename F::extern_type, char>; })
      if (!f) r.__r->utf8 = o.__utf8();
    return r;
  }
  static const locale& classic() {
    static locale c{__classic()};
    return c;
  }
  static locale global(const locale& l) {
    locale old;
    l.__share();
    __global = l.__r;
    old.__drop();
    if (!l.__r || l.__r->name) __ftl_set_ctype(l.__utf8());
    return old;
  }
  template <class S> bool operator()(const S& a, const S& b) const { return a < b; }
  string name() const { return !__r ? "C" : __r->name ? __r->name : "*"; }
  bool operator==(const locale& o) const {
    return __r == o.__r || (__r && o.__r && __r->name && o.__r->name && !strcmp(__r->name, o.__r->name));
  }
  bool operator!=(const locale& o) const { return !(*this == o); }
};
