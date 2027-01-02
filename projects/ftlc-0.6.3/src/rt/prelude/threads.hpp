// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section atomic stdatomic.h thread mutex condition_variable stop_token shared_mutex future semaphore latch barrier
//@cuda
#if defined(__aarch64__) || defined(__x86_64__)
//@else
#if defined(__aarch64__)
//@end-cuda
#define __FTL_ORDER(...) , __VA_ARGS__
#else
#define __FTL_ORDER(...)
#endif
enum class memory_order : int { relaxed, consume, acquire, release, acq_rel, seq_cst };
inline constexpr memory_order memory_order_relaxed = memory_order::relaxed;
inline constexpr memory_order memory_order_consume = memory_order::consume;
inline constexpr memory_order memory_order_acquire = memory_order::acquire;
inline constexpr memory_order memory_order_release = memory_order::release;
inline constexpr memory_order memory_order_acq_rel = memory_order::acq_rel;
inline constexpr memory_order memory_order_seq_cst = memory_order::seq_cst;
//@cuda
inline void atomic_thread_fence(memory_order o) { __atomic_thread_fence((int)o); }
//@else
inline void atomic_thread_fence(memory_order o) {
#if defined(__aarch64__)
  __atomic_thread_fence((int)o);
#else
  if (o == memory_order_seq_cst) __builtin_ftl_asm(6 | 1 << 8);
  else __builtin_ftl_asm(10);
#endif
}
//@end-cuda
inline void atomic_signal_fence(memory_order) { __builtin_ftl_asm(10); }
template <class T> concept __ftl_aint = is_integral_v<T> && !is_same_v<T, bool>;
template <class T> concept __ftl_aarith = __ftl_aint<T> || is_floating_point_v<T> || is_pointer_v<T>;
template <class T> struct __ftl_atomic_dt {};
template <__ftl_aarith T> struct __ftl_atomic_dt<T> { using difference_type = conditional_t<is_pointer_v<T>, ptrdiff_t, T>; };
template <bool Sub, class T, class D> T __ftl_awrap(T o, D d) {
  if constexpr (is_integral_v<T>) {
    using U = conditional_t<(sizeof(T) > 8), unsigned __int128, unsigned long>;
    return (T)(Sub ? (U)o - (U)(T)d : (U)o + (U)(T)d);
  } else if constexpr (is_pointer_v<T>) return Sub ? o - d : o + d;
  else return Sub ? o - (T)d : o + (T)d;
}
template <class T> struct atomic : __ftl_atomic_dt<T> {
  using __ftl_lazy_members = void;
  static constexpr bool __lf = sizeof(T) == 1 || sizeof(T) == 2 || sizeof(T) == 4 || sizeof(T) == 8;
  alignas(__lf || sizeof(T) == 16 ? sizeof(T) : alignof(T)) T __v;
  using value_type = T;
  atomic() noexcept(is_nothrow_default_constructible_v<T>) : __v() {}
  constexpr atomic(T v) noexcept : __v(v) {}
  atomic(const atomic&) = delete;
  atomic& operator=(const atomic&) = delete;
  atomic& operator=(const atomic&) volatile = delete;
  static constexpr bool is_always_lock_free = __lf;
  bool is_lock_free() const noexcept { return __lf; }
  T load(memory_order o = memory_order_seq_cst) const noexcept { return __ftl_aload(&__v __FTL_ORDER((int)o)); }
  void store(T v, memory_order o = memory_order_seq_cst) noexcept { __ftl_astore(&__v, v, (int)o); }
  T exchange(T v, memory_order o = memory_order_seq_cst) noexcept { return __ftl_axchg(&__v, v __FTL_ORDER((int)o)); }
  bool compare_exchange_strong(T& e, T d, memory_order o = memory_order_seq_cst) noexcept { return __ftl_acasv(&__v, e, d __FTL_ORDER((int)o)); }
  bool compare_exchange_weak(T& e, T d, memory_order o = memory_order_seq_cst) noexcept { return __ftl_acasv(&__v, e, d __FTL_ORDER((int)o)); }
  bool compare_exchange_strong(T& e, T d, memory_order o, memory_order f) noexcept { return __ftl_acasv(&__v, e, d __FTL_ORDER((int)o, (int)f)); }
  bool compare_exchange_weak(T& e, T d, memory_order o, memory_order f) noexcept { return __ftl_acasv(&__v, e, d __FTL_ORDER((int)o, (int)f)); }
  template <class D> requires __ftl_aarith<T> T fetch_add(D d, memory_order o = memory_order_seq_cst) noexcept { return __ftl_afetch<0>(&__v, (typename atomic::difference_type)d __FTL_ORDER((int)o)); }
  template <class D> requires __ftl_aarith<T> T fetch_sub(D d, memory_order o = memory_order_seq_cst) noexcept { return __ftl_afetch<1>(&__v, (typename atomic::difference_type)d __FTL_ORDER((int)o)); }
  T fetch_max(T d, memory_order = memory_order_seq_cst) noexcept requires __ftl_aarith<T> {
    T o = load();
    while (o < d && !compare_exchange_weak(o, d)) {}
    return o;
  }
  T fetch_min(T d, memory_order = memory_order_seq_cst) noexcept requires __ftl_aarith<T> {
    T o = load();
    while (d < o && !compare_exchange_weak(o, d)) {}
    return o;
  }
  T fetch_and(T d, memory_order o = memory_order_seq_cst) noexcept requires __ftl_aint<T> { return __ftl_afetch<2>(&__v, d __FTL_ORDER((int)o)); }
  T fetch_or(T d, memory_order o = memory_order_seq_cst) noexcept requires __ftl_aint<T> { return __ftl_afetch<3>(&__v, d __FTL_ORDER((int)o)); }
  T fetch_xor(T d, memory_order o = memory_order_seq_cst) noexcept requires __ftl_aint<T> { return __ftl_afetch<4>(&__v, d __FTL_ORDER((int)o)); }
  operator T() const noexcept { return load(); }
  operator T() const volatile noexcept { return const_cast<const atomic*>(this)->load(); }
  T operator=(T v) noexcept {
    store(v);
    return v;
  }
  T operator=(T v) volatile noexcept { return *const_cast<atomic*>(this) = v; }
  T operator++() noexcept requires(__ftl_aint<T> || is_pointer_v<T>) { return __ftl_awrap<0>(__ftl_afetch<0>(&__v, 1), 1); }
  T operator--() noexcept requires(__ftl_aint<T> || is_pointer_v<T>) { return __ftl_awrap<1>(__ftl_afetch<1>(&__v, 1), 1); }
  T operator++(int) noexcept requires(__ftl_aint<T> || is_pointer_v<T>) { return __ftl_afetch<0>(&__v, 1); }
  T operator--(int) noexcept requires(__ftl_aint<T> || is_pointer_v<T>) { return __ftl_afetch<1>(&__v, 1); }
  template <class D> requires(__ftl_aarith<T> && !is_class_v<D>) T operator+=(D d) noexcept {
    typename atomic::difference_type e = d;
    return __ftl_awrap<0>(__ftl_afetch<0>(&__v, e), e);
  }
  template <class D> requires(__ftl_aarith<T> && !is_class_v<D>) T operator-=(D d) noexcept {
    typename atomic::difference_type e = d;
    return __ftl_awrap<1>(__ftl_afetch<1>(&__v, e), e);
  }
  template <class D> requires(__ftl_aarith<T> && is_class_v<D>) T operator+=(const D& d) noexcept { return *this += static_cast<T>(d); }
  template <class D> requires(__ftl_aarith<T> && is_class_v<D>) T operator-=(const D& d) noexcept { return *this -= static_cast<T>(d); }
  T operator&=(T d) noexcept requires __ftl_aint<T> { return __ftl_afetch<2>(&__v, d) & d; }
  T operator|=(T d) noexcept requires __ftl_aint<T> { return __ftl_afetch<3>(&__v, d) | d; }
  T operator^=(T d) noexcept requires __ftl_aint<T> { return __ftl_afetch<4>(&__v, d) ^ d; }
  void wait(T old, memory_order = memory_order_seq_cst) const noexcept {
    while (__ftl_aeq(load(), old)) __ftl_atomic_wait(&__v, __ftl_tobits(old), __lf ? (long)sizeof(T) : 0);
  }
  void notify_one() noexcept { __ftl_atomic_notify(&__v); }
  void notify_all() noexcept { __ftl_atomic_notify(&__v); }
};
template <class T> atomic(T) -> atomic<T>;
template <class T> class shared_ptr;
template <class T> class weak_ptr;
inline int __ftl_sp_locks[16];
struct __ftl_sp_guard {
  int* l;
  explicit __ftl_sp_guard(int* p) : l(p) {
    while (__ftl_axchg(l, 1)) __builtin_ftl_asm(10);
  }
  explicit __ftl_sp_guard(const void* p)
      : __ftl_sp_guard(&__ftl_sp_locks[(reinterpret_cast<unsigned long>(p) >> 4) & 15]) {}
  ~__ftl_sp_guard() { __ftl_astore(l, 0, (int)memory_order_release); }
};
template <class L, class P> bool __ftl_sp_cas(L l, P& cur, P& e, P& d) {
  P old;
  __ftl_sp_guard g(l);
  if (cur.__p == e.__p && !cur.owner_before(e) && !e.owner_before(cur)) {
    old = std::move(cur);
    cur = std::move(d);
    return true;
  }
  old = std::move(e);
  e = cur;
  return false;
}
template <class P> struct __ftl_atomic_sp {
  using value_type = P;
  mutable P __v;
  mutable int __l = 0;
  static constexpr bool is_always_lock_free = false;
  bool is_lock_free() const { return false; }
  constexpr __ftl_atomic_sp() {}
  constexpr __ftl_atomic_sp(nullptr_t) requires is_constructible_v<P, nullptr_t> {}
  __ftl_atomic_sp(P v) : __v(std::move(v)) {}
  __ftl_atomic_sp(const __ftl_atomic_sp&) = delete;
  P load(memory_order = memory_order_seq_cst) const {
    __ftl_sp_guard g(&__l);
    return __v;
  }
  operator P() const { return load(); }
  void store(P v, memory_order = memory_order_seq_cst) {
    __ftl_sp_guard g(&__l);
    __v.swap(v);
  }
  void operator=(P v) { store(std::move(v)); }
  P exchange(P v, memory_order = memory_order_seq_cst) {
    __ftl_sp_guard g(&__l);
    __v.swap(v);
    return v;
  }
  bool compare_exchange_strong(P& e, P d, memory_order = memory_order_seq_cst) { return __ftl_sp_cas(&__l, __v, e, d); }
  bool compare_exchange_strong(P& e, P d, memory_order, memory_order) {
    return compare_exchange_strong(e, std::move(d));
  }
  bool compare_exchange_weak(P& e, P d, memory_order = memory_order_seq_cst) {
    return compare_exchange_strong(e, std::move(d));
  }
  bool compare_exchange_weak(P& e, P d, memory_order, memory_order) {
    return compare_exchange_strong(e, std::move(d));
  }
  mutable int __gen = 0;
  void wait(P old, memory_order = memory_order_seq_cst) const {
    for (;;) {
      int g = __ftl_aload(&__gen);
      {
        __ftl_sp_guard l(&__l);
        if (__v.__p != old.__p || __v.owner_before(old) || old.owner_before(__v)) return;
      }
      __ftl_atomic_wait(&__gen, g, 4);
    }
  }
  void notify_one() noexcept { notify_all(); }
  void notify_all() noexcept {
    __ftl_afetch<0>(&__gen, 1);
    __ftl_atomic_notify(&__gen);
  }
};
template <class T> struct atomic<shared_ptr<T>> : __ftl_atomic_sp<shared_ptr<T>> {
  using __ftl_atomic_sp<shared_ptr<T>>::__ftl_atomic_sp;
  using __ftl_atomic_sp<shared_ptr<T>>::operator=;
};
template <class T> struct atomic<weak_ptr<T>> : __ftl_atomic_sp<weak_ptr<T>> {
  using __ftl_atomic_sp<weak_ptr<T>>::__ftl_atomic_sp;
  using __ftl_atomic_sp<weak_ptr<T>>::operator=;
};
template <class T> bool atomic_is_lock_free(const shared_ptr<T>*) { return false; }
template <class T> shared_ptr<T> atomic_load(const shared_ptr<T>* p) {
  __ftl_sp_guard g(p);
  return *p;
}
template <class T> shared_ptr<T> atomic_load_explicit(const shared_ptr<T>* p, memory_order) { return atomic_load(p); }
template <class T> void atomic_store(shared_ptr<T>* p, shared_ptr<T> r) {
  __ftl_sp_guard g(p);
  p->swap(r);
}
template <class T> void atomic_store_explicit(shared_ptr<T>* p, shared_ptr<T> r, memory_order) { atomic_store(p, std::move(r)); }
template <class T> shared_ptr<T> atomic_exchange(shared_ptr<T>* p, shared_ptr<T> r) {
  __ftl_sp_guard g(p);
  p->swap(r);
  return r;
}
template <class T> shared_ptr<T> atomic_exchange_explicit(shared_ptr<T>* p, shared_ptr<T> r, memory_order) {
  return atomic_exchange(p, std::move(r));
}
template <class T> bool atomic_compare_exchange_strong(shared_ptr<T>* p, shared_ptr<T>* v, shared_ptr<T> w) {
  return __ftl_sp_cas(p, *p, *v, w);
}
template <class T> bool atomic_compare_exchange_weak(shared_ptr<T>* p, shared_ptr<T>* v, shared_ptr<T> w) {
  return atomic_compare_exchange_strong(p, v, std::move(w));
}
template <class T>
bool atomic_compare_exchange_strong_explicit(shared_ptr<T>* p, shared_ptr<T>* v, shared_ptr<T> w, memory_order, memory_order) {
  return atomic_compare_exchange_strong(p, v, std::move(w));
}
template <class T>
bool atomic_compare_exchange_weak_explicit(shared_ptr<T>* p, shared_ptr<T>* v, shared_ptr<T> w, memory_order, memory_order) {
  return atomic_compare_exchange_strong(p, v, std::move(w));
}
struct atomic_flag {
  bool __v = false;
  atomic_flag() noexcept {}
  constexpr atomic_flag(int) noexcept {}
  atomic_flag(const atomic_flag&) = delete;
  atomic_flag& operator=(const atomic_flag&) = delete;
  bool test_and_set(memory_order o = memory_order_seq_cst) noexcept { return __ftl_axchg(&__v, true __FTL_ORDER((int)o)); }
  bool test(memory_order o = memory_order_seq_cst) const noexcept { return __ftl_aload(&__v __FTL_ORDER((int)o)); }
  void clear(memory_order o = memory_order_seq_cst) noexcept { __ftl_astore(&__v, false, (int)o); }
  void wait(bool old, memory_order = memory_order_seq_cst) const noexcept {
    while (__ftl_aload(&__v) == old) __ftl_atomic_wait(&__v, old, 1);
  }
  void notify_one() noexcept { __ftl_atomic_notify(&__v); }
  void notify_all() noexcept { __ftl_atomic_notify(&__v); }
};
inline bool atomic_flag_test_and_set(atomic_flag* f) { return f->test_and_set(); }
inline bool atomic_flag_test_and_set_explicit(atomic_flag* f, memory_order o) { return f->test_and_set(o); }
inline void atomic_flag_clear(atomic_flag* f) { f->clear(); }
inline void atomic_flag_clear_explicit(atomic_flag* f, memory_order o) { f->clear(o); }
inline bool atomic_flag_test(const atomic_flag* f) noexcept { return f->test(); }
inline bool atomic_flag_test_explicit(const atomic_flag* f, memory_order o) noexcept { return f->test(o); }
inline void atomic_flag_wait(const atomic_flag* f, bool old) noexcept { f->wait(old); }
inline void atomic_flag_wait_explicit(const atomic_flag* f, bool old, memory_order o) noexcept { f->wait(old, o); }
inline void atomic_flag_notify_one(atomic_flag* f) noexcept { f->notify_one(); }
inline void atomic_flag_notify_all(atomic_flag* f) noexcept { f->notify_all(); }
template <class T> struct atomic_ref {
  static constexpr bool __lf = sizeof(T) == 1 || sizeof(T) == 2 || sizeof(T) == 4 || sizeof(T) == 8;
  static constexpr bool __ftl_int = is_integral_v<T> && !is_same_v<remove_cv_t<T>, bool>;
  T* __p;
  using value_type = T;
  using difference_type = conditional_t<is_pointer_v<T>, ptrdiff_t, T>;
  explicit atomic_ref(T& v) noexcept : __p(&v) {}
  atomic_ref(const atomic_ref&) noexcept = default;
  atomic_ref& operator=(const atomic_ref&) = delete;
  static constexpr bool is_always_lock_free = __lf;
  static constexpr unsigned long required_alignment = __lf || sizeof(T) == 16 ? sizeof(T) : alignof(T);
  bool is_lock_free() const noexcept { return __lf; }
  T load(memory_order o = memory_order_seq_cst) const noexcept { return __ftl_aload(__p __FTL_ORDER((int)o)); }
  void store(T v, memory_order o = memory_order_seq_cst) const noexcept { __ftl_astore(__p, v, (int)o); }
  operator T() const noexcept { return load(); }
  T operator=(T v) const noexcept {
    store(v);
    return v;
  }
  T exchange(T v, memory_order o = memory_order_seq_cst) const noexcept { return __ftl_axchg(__p, v __FTL_ORDER((int)o)); }
  bool compare_exchange_strong(T& e, T d, memory_order o = memory_order_seq_cst) const noexcept { return __ftl_acasv(__p, e, d __FTL_ORDER((int)o)); }
  bool compare_exchange_strong(T& e, T d, memory_order o, memory_order f) const noexcept { return __ftl_acasv(__p, e, d __FTL_ORDER((int)o, (int)f)); }
  bool compare_exchange_weak(T& e, T d, memory_order o = memory_order_seq_cst) const noexcept { return __ftl_acasv(__p, e, d __FTL_ORDER((int)o)); }
  bool compare_exchange_weak(T& e, T d, memory_order o, memory_order f) const noexcept { return __ftl_acasv(__p, e, d __FTL_ORDER((int)o, (int)f)); }
  template <class D> T fetch_add(D d, memory_order o = memory_order_seq_cst) const noexcept { return __ftl_afetch<0>(__p, (difference_type)d __FTL_ORDER((int)o)); }
  template <class D> T fetch_sub(D d, memory_order o = memory_order_seq_cst) const noexcept { return __ftl_afetch<1>(__p, (difference_type)d __FTL_ORDER((int)o)); }
  T fetch_and(T d, memory_order o = memory_order_seq_cst) const noexcept requires __ftl_int { return __ftl_afetch<2>(__p, d __FTL_ORDER((int)o)); }
  T fetch_or(T d, memory_order o = memory_order_seq_cst) const noexcept requires __ftl_int { return __ftl_afetch<3>(__p, d __FTL_ORDER((int)o)); }
  T fetch_xor(T d, memory_order o = memory_order_seq_cst) const noexcept requires __ftl_int { return __ftl_afetch<4>(__p, d __FTL_ORDER((int)o)); }
  T operator++() const noexcept { return __ftl_awrap<0>(__ftl_afetch<0>(__p, 1), 1); }
  T operator--() const noexcept { return __ftl_awrap<1>(__ftl_afetch<1>(__p, 1), 1); }
  T operator++(int) const noexcept { return __ftl_afetch<0>(__p, 1); }
  T operator--(int) const noexcept { return __ftl_afetch<1>(__p, 1); }
  template <class D> T operator+=(D d) const noexcept {
    difference_type e = d;
    return __ftl_awrap<0>(__ftl_afetch<0>(__p, e), e);
  }
  template <class D> T operator-=(D d) const noexcept {
    difference_type e = d;
    return __ftl_awrap<1>(__ftl_afetch<1>(__p, e), e);
  }
  T operator&=(T d) const noexcept requires __ftl_int { return __ftl_afetch<2>(__p, d) & d; }
  T operator|=(T d) const noexcept requires __ftl_int { return __ftl_afetch<3>(__p, d) | d; }
  T operator^=(T d) const noexcept requires __ftl_int { return __ftl_afetch<4>(__p, d) ^ d; }
  void wait(T old, memory_order = memory_order_seq_cst) const noexcept {
    while (__ftl_aeq(load(), old)) __ftl_atomic_wait(__p, __ftl_tobits(old), __lf ? (long)sizeof(T) : 0);
  }
  void notify_one() const noexcept { __ftl_atomic_notify(__p); }
  void notify_all() const noexcept { __ftl_atomic_notify(__p); }
};
#define __FTL_AFREE(R, name, C, call, ...)                                                                    \
  template <class T> R name(C atomic<T>* a __VA_OPT__(,) __VA_ARGS__) noexcept { return a->call; }            \
  template <class T> R name(C volatile atomic<T>* a __VA_OPT__(,) __VA_ARGS__) noexcept {                     \
    return const_cast<C atomic<T>*>(a)->call;                                                                   \
  }
#define __FTL_AV typename atomic<T>::value_type
#define __FTL_AD typename atomic<T>::difference_type
__FTL_AFREE(bool, atomic_is_lock_free, const, is_lock_free())
__FTL_AFREE(T, atomic_load, const, load())
__FTL_AFREE(T, atomic_load_explicit, const, load(o), memory_order o)
__FTL_AFREE(void, atomic_store, , store(v), __FTL_AV v)
__FTL_AFREE(void, atomic_store_explicit, , store(v, o), __FTL_AV v, memory_order o)
__FTL_AFREE(void, atomic_init, , store(v, memory_order_relaxed), __FTL_AV v)
__FTL_AFREE(T, atomic_exchange, , exchange(v), __FTL_AV v)
__FTL_AFREE(T, atomic_exchange_explicit, , exchange(v, o), __FTL_AV v, memory_order o)
__FTL_AFREE(T, atomic_fetch_add, , fetch_add(v), __FTL_AD v)
__FTL_AFREE(T, atomic_fetch_add_explicit, , fetch_add(v, o), __FTL_AD v, memory_order o)
__FTL_AFREE(T, atomic_fetch_sub, , fetch_sub(v), __FTL_AD v)
__FTL_AFREE(T, atomic_fetch_sub_explicit, , fetch_sub(v, o), __FTL_AD v, memory_order o)
__FTL_AFREE(T, atomic_fetch_and, , fetch_and(v), __FTL_AV v)
__FTL_AFREE(T, atomic_fetch_and_explicit, , fetch_and(v, o), __FTL_AV v, memory_order o)
__FTL_AFREE(T, atomic_fetch_or, , fetch_or(v), __FTL_AV v)
__FTL_AFREE(T, atomic_fetch_or_explicit, , fetch_or(v, o), __FTL_AV v, memory_order o)
__FTL_AFREE(T, atomic_fetch_xor, , fetch_xor(v), __FTL_AV v)
__FTL_AFREE(T, atomic_fetch_xor_explicit, , fetch_xor(v, o), __FTL_AV v, memory_order o)
__FTL_AFREE(bool, atomic_compare_exchange_strong, , compare_exchange_strong(*e, d), __FTL_AV* e, __FTL_AV d)
__FTL_AFREE(bool, atomic_compare_exchange_weak, , compare_exchange_weak(*e, d), __FTL_AV* e, __FTL_AV d)
__FTL_AFREE(bool, atomic_compare_exchange_strong_explicit, , compare_exchange_strong(*e, d, s, f), __FTL_AV* e, __FTL_AV d,
            memory_order s, memory_order f)
__FTL_AFREE(bool, atomic_compare_exchange_weak_explicit, , compare_exchange_weak(*e, d, s, f), __FTL_AV* e, __FTL_AV d,
            memory_order s, memory_order f)
__FTL_AFREE(void, atomic_wait, const, wait(old), __FTL_AV old)
__FTL_AFREE(void, atomic_wait_explicit, const, wait(old, o), __FTL_AV old, memory_order o)
__FTL_AFREE(void, atomic_notify_one, , notify_one())
__FTL_AFREE(void, atomic_notify_all, , notify_all())
#undef __FTL_AFREE
#undef __FTL_AV
#undef __FTL_AD
template <class T> T kill_dependency(T y) noexcept { return y; }
using atomic_bool = atomic<bool>;
using atomic_char = atomic<char>;
using atomic_int = atomic<int>;
using atomic_uint = atomic<unsigned>;
using atomic_long = atomic<long>;
using atomic_ulong = atomic<unsigned long>;
using atomic_llong = atomic<long long>;
using atomic_ullong = atomic<unsigned long long>;
using atomic_size_t = atomic<unsigned long>;
using atomic_int64_t = atomic<long>;
using atomic_uint64_t = atomic<unsigned long>;
using atomic_int32_t = atomic<int>;
using atomic_uint32_t = atomic<unsigned>;
using atomic_signed_lock_free = atomic<int>;
using atomic_unsigned_lock_free = atomic<unsigned>;
using atomic_schar = atomic<signed char>;
using atomic_uchar = atomic<unsigned char>;
using atomic_short = atomic<short>;
using atomic_ushort = atomic<unsigned short>;
using atomic_wchar_t = atomic<wchar_t>;
using atomic_char8_t = atomic<char8_t>;
using atomic_char16_t = atomic<char16_t>;
using atomic_char32_t = atomic<char32_t>;
using atomic_int8_t = atomic<signed char>;
using atomic_uint8_t = atomic<unsigned char>;
using atomic_int16_t = atomic<short>;
using atomic_uint16_t = atomic<unsigned short>;
using atomic_int_least8_t = atomic<signed char>;
using atomic_uint_least8_t = atomic<unsigned char>;
using atomic_int_least16_t = atomic<short>;
using atomic_uint_least16_t = atomic<unsigned short>;
using atomic_int_least32_t = atomic<int>;
using atomic_uint_least32_t = atomic<unsigned>;
using atomic_int_least64_t = atomic<long>;
using atomic_uint_least64_t = atomic<unsigned long>;
using atomic_int_fast8_t = atomic<signed char>;
using atomic_uint_fast8_t = atomic<unsigned char>;
using atomic_int_fast16_t = atomic<long>;
using atomic_uint_fast16_t = atomic<unsigned long>;
using atomic_int_fast32_t = atomic<long>;
using atomic_uint_fast32_t = atomic<unsigned long>;
using atomic_int_fast64_t = atomic<long>;
using atomic_uint_fast64_t = atomic<unsigned long>;
using atomic_intptr_t = atomic<long>;
using atomic_uintptr_t = atomic<unsigned long>;
using atomic_ptrdiff_t = atomic<long>;
using atomic_intmax_t = atomic<long>;
using atomic_uintmax_t = atomic<unsigned long>;
//@section chrono ratio filesystem mutex condition_variable thread stop_token shared_mutex future semaphore latch barrier
template <class D> long __ftl_dur_ns(const D& d) {
  double ns = (double)d.count() * (D::period::num * (1e9 / D::period::den));
  return !(ns > 0) ? 0 : ns > 9e18 ? 9000000000000000000L : (long)ns;
}
namespace this_thread {
template <class D> void sleep_for(const D& d) { __ftl_sleep_ns(__ftl_dur_ns(d)); }
}
//@section mutex condition_variable thread stop_token shared_mutex future semaphore latch barrier
#if defined(__aarch64__)
#define __FTL_ORDER(...) , __VA_ARGS__
#else
#define __FTL_ORDER(...)
#endif
template <class R, class P> __int128 __ftl_abs_ns(R c) {
  if constexpr (is_floating_point_v<R>) {
    double ns = (double)c * P::num / P::den * 1e9;
    if (!(ns > -1e30)) return -((__int128)1 << 100);
    __int128 r = ns > 1e30 ? (__int128)1 << 100 : (__int128)ns;
    return r + (ns > (double)r);
  } else {
    __int128 v = (__int128)c * P::num * 1000000000, q = v / P::den;
    return q + (v % P::den > 0);
  }
}
template <class T> long __ftl_until_ns(const T& t) {
  using C = typename T::clock;
  __int128 d = __ftl_abs_ns<typename T::rep, typename T::period>(t.time_since_epoch().count())
               - __ftl_abs_ns<typename C::rep, typename C::period>(C::now().time_since_epoch().count());
  return d <= 0 ? 0 : d > 9000000000000000000L ? 9000000000000000000L : (long)d;
}
struct defer_lock_t { explicit defer_lock_t() = default; };
struct try_to_lock_t { explicit try_to_lock_t() = default; };
struct adopt_lock_t { explicit adopt_lock_t() = default; };
inline constexpr defer_lock_t defer_lock{};
inline constexpr try_to_lock_t try_to_lock{};
inline constexpr adopt_lock_t adopt_lock{};
namespace this_thread {
inline void yield() { sched_yield(); }
template <class T> void sleep_until(const T& t) { __ftl_sleep_ns(__ftl_until_ns(t)); }
}
struct mutex {
  int __s = 0;
  mutex() noexcept {}
  mutex(const mutex&) = delete;
  mutex& operator=(const mutex&) = delete;
  void lock() {
    if (__builtin_expect(!__ftl_threaded && !__s, 1)) __s = 1;
    else __ftl_mutex_lock(&__s);
  }
  bool try_lock() { return __ftl_mutex_trylock(&__s); }
  void unlock() {
    if (__builtin_expect(!__ftl_threaded && __s == 1, 1)) __s = 0;
    else __ftl_mutex_unlock(&__s);
  }
};
inline bool __ftl_mutex_lock_ns(int* m, long ns) {
  if (__ftl_mutex_trylock(m)) return true;
  long end = __ftl_now_ns() + ns;
  while (__builtin_ftl_asm(13 | 4 << 8, 0, m, 2) != 0) {
    long left = end - __ftl_now_ns();
    if (left <= 0) return false;
    __ftl_futex_wait_ns(m, 2, left);
  }
  return true;
}
struct timed_mutex : mutex {
  bool __ftl_lock_ns(long ns) { return __ftl_mutex_lock_ns(&__s, ns); }
  template <class D> bool try_lock_for(const D& d) { return __ftl_lock_ns(__ftl_dur_ns(d)); }
  template <class T> bool try_lock_until(const T& t) { return __ftl_lock_ns(__ftl_until_ns(t)); }
};
struct recursive_mutex {
  int __s = 0;
  void* __owner = nullptr;
  long __n = 0;
  recursive_mutex() {}
  recursive_mutex(const recursive_mutex&) = delete;
  recursive_mutex& operator=(const recursive_mutex&) = delete;
  void lock() {
    void* me = __ftl_self_tp();
    if (__ftl_aload(&__owner) != me) {
      __ftl_mutex_lock(&__s);
      __ftl_astore(&__owner, me, 3);
    }
    ++__n;
  }
  bool try_lock() {
    void* me = __ftl_self_tp();
    if (__ftl_aload(&__owner) != me) {
      if (!__ftl_mutex_trylock(&__s)) return false;
      __ftl_astore(&__owner, me, 3);
    }
    ++__n;
    return true;
  }
  void unlock() {
    if (--__n == 0) {
      __ftl_astore(&__owner, (void*)nullptr, 3);
      __ftl_mutex_unlock(&__s);
    }
  }
};
struct recursive_timed_mutex : recursive_mutex {
  bool __ftl_lock_ns(long ns) {
    void* me = __ftl_self_tp();
    if (__ftl_aload(&__owner) != me) {
      if (!__ftl_mutex_lock_ns(&__s, ns)) return false;
      __ftl_astore(&__owner, me, 3);
    }
    ++__n;
    return true;
  }
  template <class D> bool try_lock_for(const D& d) { return __ftl_lock_ns(__ftl_dur_ns(d)); }
  template <class T> bool try_lock_until(const T& t) { return __ftl_lock_ns(__ftl_until_ns(t)); }
};
template <class L1> int try_lock(L1& a) { return a.try_lock() ? -1 : 0; }
template <class L1, class L2, class... L> int try_lock(L1& a, L2& b, L&... r) {
  if (!a.try_lock()) return 0;
  int k;
  try {
    k = try_lock(b, r...);
  } catch (...) {
    a.unlock();
    throw;
  }
  if (k == -1) return -1;
  a.unlock();
  return k + 1;
}
template <class M> struct __ftl_lockops {
  static void __lock(void* p) { ((M*)p)->lock(); }
  static bool __try(void* p) { return ((M*)p)->try_lock(); }
  static void __unlock(void* p) { ((M*)p)->unlock(); }
};
template <class L1> void lock(L1& a) { a.lock(); }
template <class L1, class L2, class... L> void lock(L1& a, L2& b, L&... r) {
  constexpr unsigned long n = 2 + sizeof...(L);
  void* p[n] = {std::addressof(a), std::addressof(b), std::addressof(r)...};
  void (*lk[n])(void*) = {&__ftl_lockops<L1>::__lock, &__ftl_lockops<L2>::__lock, &__ftl_lockops<L>::__lock...};
  bool (*tl[n])(void*) = {&__ftl_lockops<L1>::__try, &__ftl_lockops<L2>::__try, &__ftl_lockops<L>::__try...};
  void (*ul[n])(void*) = {&__ftl_lockops<L1>::__unlock, &__ftl_lockops<L2>::__unlock, &__ftl_lockops<L>::__unlock...};
  for (unsigned long first = 0;;) {
    lk[first](p[first]);
    unsigned long i = 1, busy = n;
    try {
      for (; i < n; ++i)
        if (unsigned long k = (first + i) % n; !tl[k](p[k])) {
          busy = k;
          break;
        }
    } catch (...) {
      for (unsigned long j = 0; j < i; ++j) ul[(first + j) % n](p[(first + j) % n]);
      throw;
    }
    if (busy == n) return;
    for (unsigned long j = 0; j < i; ++j) ul[(first + j) % n](p[(first + j) % n]);
    first = busy;
    sched_yield();
  }
}
template <class M> struct lock_guard {
  using mutex_type = M;
  M& __m;
  explicit lock_guard(M& m) : __m(m) { m.lock(); }
  lock_guard(M& m, adopt_lock_t) : __m(m) {}
  lock_guard(const lock_guard&) = delete;
  lock_guard& operator=(const lock_guard&) = delete;
  ~lock_guard() { __m.unlock(); }
};
template <class... M> struct __ftl_scoped_mt {};
template <class M> struct __ftl_scoped_mt<M> { using mutex_type = M; };
template <class... M> struct scoped_lock : __ftl_scoped_mt<M...> {
  void* __p[sizeof...(M) + 1];
  void (*__u[sizeof...(M) + 1])(void*);
  explicit scoped_lock(M&... m) : __p{(void*)&m..., nullptr}, __u{&__ftl_lockops<M>::__unlock..., nullptr} {
    if constexpr (sizeof...(M) > 0) std::lock(m...);
  }
  scoped_lock(adopt_lock_t, M&... m) : __p{(void*)&m..., nullptr}, __u{&__ftl_lockops<M>::__unlock..., nullptr} {}
  scoped_lock(const scoped_lock&) = delete;
  scoped_lock& operator=(const scoped_lock&) = delete;
  ~scoped_lock() {
    for (unsigned long i = 0; i < sizeof...(M); ++i) __u[i](__p[i]);
  }
};
template <class... M> scoped_lock(adopt_lock_t, M&...) -> scoped_lock<M...>;
[[noreturn, gnu::cold, gnu::noinline]] inline void __ftl_throw_sys(int e) { throw system_error(e, generic_category()); }
template <class M> void __ftl_lock_check(M* m, bool own) {
  if (!m) __ftl_throw_sys(1);
  if (own) __ftl_throw_sys(35);
}
#define __FTL_LOCK_CLASS(L, S)                                                                                         \
template <class M> struct L {                                                                                          \
  using mutex_type = M;                                                                                                \
  M* __m = nullptr;                                                                                                    \
  bool __own = false;                                                                                                  \
  L() noexcept {}                                                                                                      \
  explicit L(M& m) : __m(std::addressof(m)), __own(true) { m.lock##S(); }                                              \
  L(M& m, defer_lock_t) noexcept : __m(std::addressof(m)) {}                                                           \
  L(M& m, try_to_lock_t) : __m(std::addressof(m)) { __own = m.try_lock##S(); }                                         \
  L(M& m, adopt_lock_t) : __m(std::addressof(m)), __own(true) {}                                                       \
  template <class D> L(M& m, const D& d) requires(requires { d.count(); }) : __m(std::addressof(m)) {                  \
    __own = m.try_lock##S##_for(d);                                                                                    \
  }                                                                                                                    \
  template <class T> L(M& m, const T& t) requires(requires { T::clock::now(); }) : __m(std::addressof(m)) {            \
    __own = m.try_lock##S##_until(t);                                                                                  \
  }                                                                                                                    \
  L(const L&) = delete;                                                                                                \
  L(L&& o) noexcept : __m(o.__m), __own(o.__own) {                                                                     \
    o.__m = nullptr;                                                                                                   \
    o.__own = false;                                                                                                   \
  }                                                                                                                    \
  L& operator=(L&& o) noexcept {                                                                                       \
    if (this != &o) {                                                                                                  \
      if (__own) __m->unlock##S();                                                                                     \
      __m = o.__m;                                                                                                     \
      __own = o.__own;                                                                                                 \
      o.__m = nullptr;                                                                                                 \
      o.__own = false;                                                                                                 \
    }                                                                                                                  \
    return *this;                                                                                                      \
  }                                                                                                                    \
  ~L() {                                                                                                               \
    if (__own) __m->unlock##S();                                                                                       \
  }                                                                                                                    \
  void lock() {                                                                                                        \
    __ftl_lock_check(__m, __own);                                                                                      \
    __m->lock##S();                                                                                                    \
    __own = true;                                                                                                      \
  }                                                                                                                    \
  bool try_lock() { return __ftl_lock_check(__m, __own), __own = __m->try_lock##S(); }                                 \
  template <class D> bool try_lock_for(const D& d) {                                                                   \
    return __ftl_lock_check(__m, __own), __own = __m->try_lock##S##_for(d);                                            \
  }                                                                                                                    \
  template <class T> bool try_lock_until(const T& t) {                                                                 \
    return __ftl_lock_check(__m, __own), __own = __m->try_lock##S##_until(t);                                          \
  }                                                                                                                    \
  void unlock() {                                                                                                      \
    if (!__own) __ftl_throw_sys(1);                                                                                    \
    __m->unlock##S();                                                                                                  \
    __own = false;                                                                                                     \
  }                                                                                                                    \
  friend void swap(L& a, L& b) noexcept { a.swap(b); }                                                                 \
  void swap(L& o) noexcept {                                                                                           \
    std::swap(__m, o.__m);                                                                                             \
    std::swap(__own, o.__own);                                                                                         \
  }                                                                                                                    \
  bool owns_lock() const noexcept { return __own; }                                                                    \
  explicit operator bool() const noexcept { return __own; }                                                            \
  M* mutex() const noexcept { return __m; }                                                                            \
  M* release() noexcept {                                                                                              \
    M* m = __m;                                                                                                        \
    __m = nullptr;                                                                                                     \
    __own = false;                                                                                                     \
    return m;                                                                                                          \
  }                                                                                                                    \
};
__FTL_LOCK_CLASS(unique_lock, )
struct once_flag {
  int __s = 0;
  constexpr once_flag() noexcept {}
  once_flag(const once_flag&) = delete;
  once_flag& operator=(const once_flag&) = delete;
};
template <class F, class... A> void call_once(once_flag& f, F&& fn, A&&... a) {
  if (__builtin_ftl_asm(11 | 4 << 8, 0, &f.__s) == 2) return;
  for (;;) {
    int v = (int)__builtin_ftl_asm(15 | 4 << 8, 0, &f.__s, 1);
    if (v == 0) break;
    if (v == 2) return;
    __ftl_futex_wait(&f.__s, v);
  }
  try {
    invoke(static_cast<F&&>(fn), static_cast<A&&>(a)...);
  } catch (...) {
    __builtin_ftl_asm(13 | 4 << 8, 0, &f.__s, 0);
    __ftl_futex_wake(&f.__s, 0x7fffffff);
    throw;
  }
  __builtin_ftl_asm(13 | 4 << 8, 0, &f.__s, 2);
  __ftl_futex_wake(&f.__s, 0x7fffffff);
}
enum class cv_status { no_timeout, timeout };
struct condition_variable {
  long __c[3] = {0, 0, 0};
  condition_variable() {}
  condition_variable(const condition_variable&) = delete;
  condition_variable& operator=(const condition_variable&) = delete;
  void notify_one() noexcept { __ftl_cond_notify(__c, 0); }
  void notify_all() noexcept { __ftl_cond_notify(__c, 1); }
  void wait(unique_lock<mutex>& l) { __ftl_cond_wait_ns(__c, &l.mutex()->__s, -1); }
  template <class P> void wait(unique_lock<mutex>& l, P pred) {
    while (!pred()) wait(l);
  }
  cv_status __wait_ns(unique_lock<mutex>& l, long ns) {
    if (ns < 0) ns = 0;
    long end = __ftl_now_ns() + ns;
    __ftl_cond_wait_ns(__c, &l.mutex()->__s, ns);
    return __ftl_now_ns() >= end ? cv_status::timeout : cv_status::no_timeout;
  }
  template <class P> bool __wait_ns(unique_lock<mutex>& l, long ns, P pred) {
    long end = __ftl_now_ns() + ns;
    while (!pred()) {
      long left = end - __ftl_now_ns();
      if (left <= 0) return pred();
      __ftl_cond_wait_ns(__c, &l.mutex()->__s, left);
    }
    return true;
  }
  template <class D> cv_status wait_for(unique_lock<mutex>& l, const D& d) { return __wait_ns(l, __ftl_dur_ns(d)); }
  template <class D, class P> bool wait_for(unique_lock<mutex>& l, const D& d, P pred) {
    return __wait_ns(l, __ftl_dur_ns(d), pred);
  }
  template <class T> cv_status wait_until(unique_lock<mutex>& l, const T& t) { return __wait_ns(l, __ftl_until_ns(t)); }
  template <class T, class P> bool wait_until(unique_lock<mutex>& l, const T& t, P pred) {
    while (!pred())
      if (wait_until(l, t) == cv_status::timeout) return pred();
    return true;
  }
};
template <class F> struct stop_callback;
struct condition_variable_any {
  long __c[3] = {0, 0, 0};
  condition_variable_any() {}
  condition_variable_any(const condition_variable_any&) = delete;
  condition_variable_any& operator=(const condition_variable_any&) = delete;
  void notify_one() noexcept { __ftl_cond_notify(__c, 0); }
  void notify_all() noexcept { __ftl_cond_notify(__c, 1); }
  template <class L> void __wait(L& l, long ns) {
    long node[3];
    __ftl_cond_enter(__c, node);
    l.unlock();
    __ftl_cond_sleep(__c, node, ns);
    l.lock();
  }
  template <class L> void wait(L& l) { __wait(l, -1); }
  template <class L, class P> void wait(L& l, P pred) {
    while (!pred()) __wait(l, -1);
  }
  template <class L, class T, class P> bool wait(L& l, T st, P pred) { return __wait_stop(l, st, -1, pred); }
  template <class L, class T, class D, class P> bool wait_for(L& l, T st, const D& d, P pred) {
    return __wait_stop(l, st, __ftl_dur_ns(d), pred);
  }
  template <class L, class T, class C, class D, class P> bool wait_until(L& l, T st, const chrono::time_point<C, D>& t, P pred) {
    return __wait_stop(l, st, __ftl_until_ns(t), pred);
  }
  template <class L, class T, class P> bool __wait_stop(L& l, T& st, long ns, P& pred) {
    auto wake = [this] { notify_all(); };
    stop_callback<decltype(wake)> cb(st, wake);
    long end = __ftl_now_ns() + ns;
    while (!st.stop_requested()) {
      if (pred()) return true;
      long node[3];
      __ftl_cond_enter(__c, node);
      long left = ns < 0 ? -1 : end - __ftl_now_ns();
      if (st.stop_requested() || (ns >= 0 && left <= 0)) {
        __ftl_cond_sleep(__c, node, 0);
        break;
      }
      l.unlock();
      __ftl_cond_sleep(__c, node, left);
      l.lock();
    }
    return pred();
  }
  template <class L, class P> bool __wait_ns(L& l, long ns, P pred) {
    long end = __ftl_now_ns() + ns;
    while (!pred()) {
      long left = end - __ftl_now_ns();
      __wait(l, left > 0 ? left : 0);
      if (__ftl_now_ns() >= end) return pred();
    }
    return true;
  }
  template <class L, class D> cv_status wait_for(L& l, const D& d) {
    long ns = __ftl_dur_ns(d), end = __ftl_now_ns() + ns;
    __wait(l, ns);
    return __ftl_now_ns() >= end ? cv_status::timeout : cv_status::no_timeout;
  }
  template <class L, class D, class P> bool wait_for(L& l, const D& d, P pred) {
    return __wait_ns(l, __ftl_dur_ns(d), pred);
  }
  template <class L, class T, class P> bool wait_until(L& l, const T& t, P pred) {
    while (!pred())
      if (wait_until(l, t) == cv_status::timeout) return pred();
    return true;
  }
  template <class L, class T> cv_status wait_until(L& l, const T& t) {
    long ns = __ftl_until_ns(t);
    __wait(l, ns > 0 ? ns : 0);
    return T::clock::now() >= t ? cv_status::timeout : cv_status::no_timeout;
  }
};
struct shared_mutex {
  static constexpr int __R = 0xfffff, __WW1 = 1 << 20, __WW = 0x3ff << 20, __W = 1 << 30, __SLEEP = (int)(1u << 31);
  int __s = 0;
  shared_mutex() {}
  shared_mutex(const shared_mutex&) = delete;
  shared_mutex& operator=(const shared_mutex&) = delete;
  int __get() { return (int)__builtin_ftl_asm(11 | 4 << 8, 0, &__s); }
  bool __cas(int& v, int n) {
    int o = (int)__builtin_ftl_asm(15 | 4 << 8, v, &__s, n);
    if (o == v) return true;
    v = o;
    return false;
  }
  bool __sleep(int v, long end) {
    if (!(v & __SLEEP) && !__cas(v, v | __SLEEP)) return true;
    if (end < 0) {
      __ftl_futex_wait(&__s, v | __SLEEP);
    } else {
      long left = end - __ftl_now_ns();
      if (left <= 0) return false;
      __ftl_futex_wait_ns(&__s, v | __SLEEP, left);
    }
    return true;
  }
  void __drop(int d) {
    int v = __get();
    for (;;) {
      int n = v - d;
      bool wake = (n & __SLEEP) && (d != 1 || !(n & __R));
      if (wake) n &= ~__SLEEP;
      if (__cas(v, n)) {
        if (wake) __ftl_futex_wake(&__s, 0x7fffffff);
        return;
      }
    }
  }
  bool __lock(long end) {
    int v = __get();
    for (;;) {
      if (!(v & (__R | __W))) {
        if (__cas(v, v | __W)) return true;
      } else if ((v & __WW) != __WW) {
        if (__cas(v, v + __WW1)) break;
      } else {
        if (!__sleep(v, end)) return false;
        v = __get();
      }
    }
    v += __WW1;
    for (;;) {
      if (!(v & (__R | __W))) {
        if (__cas(v, v - __WW1 + __W)) return true;
        continue;
      }
      if (!__sleep(v, end)) {
        __drop(__WW1);
        return false;
      }
      v = __get();
    }
  }
  bool __lock_shared(long end) {
    int v = __get();
    for (;;) {
      if (!((v + 1) & (__W | __WW))) {
        if (__cas(v, v + 1)) return true;
        continue;
      }
      if (!__sleep(v, end)) return false;
      v = __get();
    }
  }
  void lock() { __lock(-1); }
  bool try_lock() {
    for (int v = __get(); !(v & (__R | __W));)
      if (__cas(v, v | __W)) return true;
    return false;
  }
  void unlock() { __drop(__W); }
  void lock_shared() { __lock_shared(-1); }
  bool try_lock_shared() {
    for (int v = __get(); !((v + 1) & (__W | __WW));)
      if (__cas(v, v + 1)) return true;
    return false;
  }
  void unlock_shared() { __drop(1); }
};
struct shared_timed_mutex : shared_mutex {
  bool __ftl_lock_ns(long ns) { return __lock(__ftl_now_ns() + ns); }
  bool __lock_shared_ns(long ns) { return __lock_shared(__ftl_now_ns() + ns); }
  template <class D> bool try_lock_for(const D& d) { return __ftl_lock_ns(__ftl_dur_ns(d)); }
  template <class T> bool try_lock_until(const T& t) { return __ftl_lock_ns(__ftl_until_ns(t)); }
  template <class D> bool try_lock_shared_for(const D& d) { return __lock_shared_ns(__ftl_dur_ns(d)); }
  template <class T> bool try_lock_shared_until(const T& t) { return __lock_shared_ns(__ftl_until_ns(t)); }
};
__FTL_LOCK_CLASS(shared_lock, _shared)
#undef __FTL_LOCK_CLASS
template <long Max = 0x7fffffff> struct counting_semaphore {
  int __n;
  explicit counting_semaphore(long n) : __n((int)n) {}
  counting_semaphore(const counting_semaphore&) = delete;
  counting_semaphore& operator=(const counting_semaphore&) = delete;
  static constexpr long max() { return Max; }
  void release(long k = 1) {
    __builtin_ftl_asm(14 | 4 << 8, 0, &__n, k);
    __ftl_atomic_notify(&__n);
  }
  bool try_acquire() {
    int v = (int)__builtin_ftl_asm(11 | 4 << 8, 0, &__n);
    while (v > 0) {
      int o = (int)__builtin_ftl_asm(15 | 4 << 8, v, &__n, v - 1);
      if (o == v) return true;
      v = o;
    }
    return false;
  }
  void acquire() {
    while (!try_acquire()) __ftl_atomic_wait(&__n, 0, 4);
  }
  template <class D> bool try_acquire_for(const D& d) { return __acquire_ns(__ftl_dur_ns(d)); }
  template <class T> bool try_acquire_until(const T& t) { return __acquire_ns(__ftl_until_ns(t)); }
  bool __acquire_ns(long ns) {
    long end = __ftl_now_ns() + ns;
    for (;;) {
      if (try_acquire()) return true;
      long left = end - __ftl_now_ns();
      if (left <= 0) return false;
      __ftl_atomic_wait_ns(&__n, 0, left);
    }
  }
};
using binary_semaphore = counting_semaphore<1>;
struct latch {
  long __n;
  explicit latch(long n) : __n(n) {}
  latch(const latch&) = delete;
  latch& operator=(const latch&) = delete;
  static constexpr long max() { return 0x7fffffffffffffffL; }
  void count_down(long k = 1) {
    if (__builtin_ftl_asm(14 | 8 << 8, 0, &__n, -k) == k) __ftl_atomic_notify(&__n);
  }
  bool try_wait() const { return __builtin_ftl_asm(11 | 8 << 8, 0, &__n) == 0; }
  void wait() const {
    for (long v; (v = __builtin_ftl_asm(11 | 8 << 8, 0, &__n)) != 0;) __ftl_atomic_wait(&__n, v, 8);
  }
  void arrive_and_wait(long k = 1) {
    count_down(k);
    wait();
  }
};
struct __ftl_noop_completion { void operator()() noexcept {} };
template <class F = __ftl_noop_completion> struct barrier {
  mutex __m;
  condition_variable __c;
  long __expected, __left;
  unsigned long __phase = 0;
  F __f;
  explicit barrier(long n, F f = F()) : __expected(n), __left(n), __f(static_cast<F&&>(f)) {}
  barrier(const barrier&) = delete;
  barrier& operator=(const barrier&) = delete;
  static constexpr long max() { return 0x7fffffffffffffffL; }
  struct arrival_token {
    unsigned long __phase;
  };
  arrival_token arrive(long k = 1) { return __arrive(k, 0); }
  arrival_token __arrive(long k, long dropped) {
    unique_lock<mutex> l(__m);
    arrival_token t{__phase};
    __expected -= dropped;
    if ((__left -= k) <= 0) {
      __f();
      __left = __expected;
      ++__phase;
      __c.notify_all();
    }
    return t;
  }
  void wait(arrival_token&& t) const {
    unique_lock<mutex> l(const_cast<mutex&>(__m));
    while (__phase == t.__phase) const_cast<condition_variable&>(__c).wait(l);
  }
  void arrive_and_wait() { wait(arrive()); }
  void arrive_and_drop() { __arrive(1, 1); }
};
template <class F> barrier(long, F) -> barrier<F>;
struct __ftl_stop_cb {
  __ftl_stop_cb* __next = nullptr;
  bool __unlinked = false;
  bool __done = false;
  void* __runner = nullptr;
  bool* __gone = nullptr;
  void (*__run_fn)(__ftl_stop_cb*) = nullptr;
  void __run() { __run_fn(this); }
};
struct __ftl_stop_state {
  bool requested = false;
  long refs = 1;
  long sources = 1;
  mutex m;
  __ftl_stop_cb* cbs = nullptr;
};
inline __ftl_stop_state* __ftl_stop_ref(__ftl_stop_state* s) {
  if (s) __builtin_ftl_asm(14 | 8 << 8, 0, &s->refs, 1 __FTL_ORDER(0));
  return s;
}
inline void __ftl_stop_drop(__ftl_stop_state* s) {
  if (s && __builtin_ftl_asm(14 | 8 << 8, 0, &s->refs, -1 __FTL_ORDER(4)) == 1) delete s;
}
struct stop_token {
  __ftl_stop_state* __s = nullptr;
  stop_token() noexcept {}
  stop_token(const stop_token& o) noexcept : __s(__ftl_stop_ref(o.__s)) {}
  stop_token(stop_token&& o) noexcept : __s(o.__s) { o.__s = nullptr; }
  stop_token& operator=(const stop_token& o) noexcept {
    stop_token(o).swap(*this);
    return *this;
  }
  stop_token& operator=(stop_token&& o) noexcept {
    stop_token(static_cast<stop_token&&>(o)).swap(*this);
    return *this;
  }
  ~stop_token() { __ftl_stop_drop(__s); }
  void swap(stop_token& o) noexcept { std::swap(__s, o.__s); }
  friend void swap(stop_token& a, stop_token& b) noexcept { a.swap(b); }
  friend bool operator==(const stop_token& a, const stop_token& b) noexcept { return a.__s == b.__s; }
  bool stop_requested() const noexcept { return __s && __builtin_ftl_asm(11 | 1 << 8, 0, &__s->requested) & 1; }
  bool stop_possible() const noexcept {
    return __s && (stop_requested() || __builtin_ftl_asm(11 | 8 << 8, 0, &__s->sources) > 0);
  }
};
struct nostopstate_t { explicit nostopstate_t() = default; };
inline constexpr nostopstate_t nostopstate{};
struct stop_source {
  __ftl_stop_state* __s;
  stop_source() : __s(new __ftl_stop_state) {}
  explicit stop_source(nostopstate_t) noexcept : __s(nullptr) {}
  stop_source(const stop_source& o) noexcept : __s(__ftl_stop_ref(o.__s)) {
    if (__s) __builtin_ftl_asm(14 | 8 << 8, 0, &__s->sources, 1);
  }
  stop_source(stop_source&& o) noexcept : __s(o.__s) { o.__s = nullptr; }
  stop_source& operator=(const stop_source& o) noexcept {
    stop_source(o).swap(*this);
    return *this;
  }
  stop_source& operator=(stop_source&& o) noexcept {
    stop_source(static_cast<stop_source&&>(o)).swap(*this);
    return *this;
  }
  ~stop_source() {
    if (__s) __builtin_ftl_asm(14 | 8 << 8, 0, &__s->sources, -1);
    __ftl_stop_drop(__s);
  }
  void swap(stop_source& o) noexcept { std::swap(__s, o.__s); }
  friend void swap(stop_source& a, stop_source& b) noexcept { a.swap(b); }
  friend bool operator==(const stop_source& a, const stop_source& b) noexcept { return a.__s == b.__s; }
  stop_token get_token() const noexcept {
    stop_token t;
    t.__s = __ftl_stop_ref(__s);
    return t;
  }
  bool request_stop() noexcept {
    if (!__s) return false;
    for (bool first = true;; first = false) {
      __ftl_stop_cb* c;
      bool gone = false;
      {
        lock_guard<mutex> l(__s->m);
        if (first && __builtin_ftl_asm(13 | 1 << 8, 0, &__s->requested, 1) & 1) return false;
        c = __s->cbs;
        if (c) __s->cbs = c->__next, c->__unlinked = true, c->__runner = __ftl_self_tp(), c->__gone = &gone;
      }
      if (!c) break;
      c->__run();
      if (!gone) __builtin_ftl_asm(13 | 1 << 8, 0, &c->__done, 1);
    }
    return true;
  }
  bool stop_requested() const noexcept { return __s && __builtin_ftl_asm(11 | 1 << 8, 0, &__s->requested) & 1; }
  bool stop_possible() const noexcept { return __s != nullptr; }
};
template <class F> struct stop_callback : __ftl_stop_cb {
  F __f;
  stop_token __keep;
  bool __reg = false;
  using callback_type = F;
  template <class C>
    requires is_constructible_v<F, C>
  explicit stop_callback(const stop_token& t, C&& c) noexcept(is_nothrow_constructible_v<F, C>)
      : __f(static_cast<C&&>(c)), __keep(t) {
    __register();
  }
  template <class C>
    requires is_constructible_v<F, C>
  explicit stop_callback(stop_token&& t, C&& c) noexcept(is_nothrow_constructible_v<F, C>)
      : __f(static_cast<C&&>(c)), __keep(static_cast<stop_token&&>(t)) {
    __register();
  }
  void __register() noexcept {
    this->__run_fn = &__invoke;
    __ftl_stop_state* s = __keep.__s;
    if (!s) return;
    {
      lock_guard<mutex> l(s->m);
      if (!__keep.stop_requested()) {
        __reg = true;
        this->__next = s->cbs;
        s->cbs = this;
        return;
      }
    }
    static_cast<F&&>(__f)();
  }
  stop_callback(const stop_callback&) = delete;
  stop_callback(stop_callback&&) = delete;
  stop_callback& operator=(const stop_callback&) = delete;
  stop_callback& operator=(stop_callback&&) = delete;
  ~stop_callback() {
    if (!__reg) return;
    __ftl_stop_state* s = __keep.__s;
    {
      lock_guard<mutex> l(s->m);
      if (!this->__unlinked) {
        for (__ftl_stop_cb** p = &s->cbs; *p; p = &(*p)->__next)
          if (*p == this) {
            *p = this->__next;
            break;
          }
        return;
      }
    }
    if (__builtin_ftl_asm(11 | 1 << 8, 0, &this->__done) & 1) return;
    if (this->__runner == __ftl_self_tp()) {
      *this->__gone = true;
      return;
    }
    while (!(__builtin_ftl_asm(11 | 1 << 8, 0, &this->__done) & 1)) sched_yield();
  }
  static void __invoke(__ftl_stop_cb* c) { static_cast<F&&>(static_cast<stop_callback*>(c)->__f)(); }
};
template <class F> stop_callback(stop_token, F) -> stop_callback<F>;
struct __ftl_thread_body {
  virtual void __run() = 0;
  virtual ~__ftl_thread_body() {}
};
template <class C> struct __ftl_thread_fn : __ftl_thread_body {
  C __c;
  __ftl_thread_fn(C&& c) : __c(static_cast<C&&>(c)) {}
  template <class... X> __ftl_thread_fn(int, X&&... x) : __c(0, static_cast<X&&>(x)...) {}
  void __run() override { __c(); }
};
struct __ftl_exit_note {
  condition_variable* cv;
  void* arg;
  __ftl_exit_note* next;
  void (*fn)(void*) = nullptr;
};
inline thread_local __ftl_exit_note* __ftl_exit_notes = nullptr;
inline void __ftl_exit_notes_go() {
  while (__ftl_exit_note* n = __ftl_exit_notes) {
    __ftl_exit_notes = n->next;
    if (n->fn) {
      n->fn(n->arg);
    } else {
      n->cv->notify_all();
      ((mutex*)n->arg)->unlock();
    }
    delete n;
  }
}
inline void __ftl_exit_note_add(condition_variable* cv, void* arg, void (*fn)(void*)) {
  __ftl_exit_notes = new __ftl_exit_note{cv, arg, __ftl_exit_notes, fn};
  __ftl_exit_notes_run = &__ftl_exit_notes_go;
}
inline void notify_all_at_thread_exit(condition_variable& cv, unique_lock<mutex> l) {
  __ftl_exit_note_add(&cv, l.release(), nullptr);
}
inline void* __ftl_thread_entry(void* p) noexcept {
  __ftl_thread_body* b = (__ftl_thread_body*)p;
  b->__run();
  delete b;
  return nullptr;
}
template <class T> T&& __ftl_targ(T& x) { return static_cast<T&&>(x); }
template <class F, class Tup, unsigned long... I> decltype(auto) __ftl_tinvoke(F& f, Tup& t, index_sequence<I...>) {
  return invoke(static_cast<F&&>(f), __ftl_targ(std::get<I>(t))...);
}
template <class F, class... A> struct __ftl_bound {
  F __f;
  tuple<A...> __t;
  template <class G, class... X> __ftl_bound(int, G&& g, X&&... x) : __f(static_cast<G&&>(g)), __t(static_cast<X&&>(x)...) {}
  decltype(auto) operator()() { return __ftl_tinvoke(__f, __t, index_sequence_for<A...>{}); }
};
template <class F, class... A> __ftl_bound<decay_t<F>, decay_t<A>...> __ftl_bind(F&& f, A&&... a) {
  return __ftl_bound<decay_t<F>, decay_t<A>...>(0, static_cast<F&&>(f), static_cast<A&&>(a)...);
}
inline void* __ftl_thread_start_body(__ftl_thread_body* b) {
  void* h = __ftl_thread_create(&__ftl_thread_entry, b, 0, 0);
  if (!h) {
    delete b;
    __ftl_throw_sys(11);
  }
  return h;
}
template <class F, class... A> void* __ftl_thread_start_bound(F&& f, A&&... a) {
  using B = __ftl_bound<decay_t<F>, decay_t<A>...>;
  return __ftl_thread_start_body(new __ftl_thread_fn<B>(0, static_cast<F&&>(f), static_cast<A&&>(a)...));
}
inline void* __ftl_tp_of(void* h) { return (char*)h - 64; }
inline void __ftl_join_check(void* h, bool join) {
  if (!h) __ftl_throw_sys(22);
  if (join && __ftl_tp_of(h) == __ftl_self_tp()) __ftl_throw_sys(35);
}
#define __FTL_THREAD_JOIN                                                                                              \
  bool joinable() const noexcept { return __h != nullptr; }                                                            \
  void join() {                                                                                                        \
    __ftl_join_check(__h, true);                                                                                       \
    __ftl_thread_join(__h);                                                                                            \
    __h = nullptr;                                                                                                     \
  }                                                                                                                    \
  void detach() {                                                                                                      \
    __ftl_join_check(__h, false);                                                                                      \
    __ftl_thread_detach(__h);                                                                                          \
    __h = nullptr;                                                                                                     \
  }                                                                                                                    \
  id get_id() const noexcept { return id(__h ? (long)__ftl_tp_of(__h) : 0); }                                         \
  using native_handle_type = void*;                                                                                    \
  native_handle_type native_handle() { return __h; }                                                                   \
  static unsigned hardware_concurrency() noexcept { return __ftl_hw_threads(); }
struct thread {
  struct id {
    long __v = 0;
    id() noexcept {}
    explicit id(long v) : __v(v) {}
    bool operator==(const id& o) const { return __v == o.__v; }
    strong_ordering operator<=>(const id& o) const { return __v <=> o.__v; }
    string __ftl_fmt_text() const { return __v ? std::to_string(__v) : "thread::id of a non-executing thread"; }
  };
  friend unsigned long __ftl_hash(const id& i) { return (unsigned long)i.__v; }
  void* __h = nullptr;
  thread() noexcept {}
  template <class F, class... A>
    requires(!is_same_v<remove_cvref_t<F>, thread>)
  explicit thread(F&& f, A&&... a) {
    __h = __ftl_thread_start_bound(static_cast<F&&>(f), static_cast<A&&>(a)...);
  }
  thread(const thread&) = delete;
  thread(thread&& o) noexcept : __h(o.__h) { o.__h = nullptr; }
  thread& operator=(thread&& o) noexcept {
    if (__h) terminate();
    __h = o.__h;
    o.__h = nullptr;
    return *this;
  }
  ~thread() {
    if (__h) terminate();
  }
  __FTL_THREAD_JOIN
  friend void swap(thread& a, thread& b) noexcept { a.swap(b); }
  void swap(thread& o) noexcept { std::swap(__h, o.__h); }
};
struct jthread {
  using id = thread::id;
  void* __h = nullptr;
  stop_source __ss;
  jthread() noexcept : __ss(nostopstate) {}
  template <class F, class... A>
    requires(!is_same_v<remove_cvref_t<F>, jthread>)
  explicit jthread(F&& f, A&&... a) {
    stop_token tok = __ss.get_token();
    if constexpr (is_invocable_v<decay_t<F>, stop_token, decay_t<A>...>)
      __h = __ftl_thread_start_bound(static_cast<F&&>(f), tok, static_cast<A&&>(a)...);
    else
      __h = __ftl_thread_start_bound(static_cast<F&&>(f), static_cast<A&&>(a)...);
  }
  jthread(const jthread&) = delete;
  jthread& operator=(const jthread&) = delete;
  jthread(jthread&& o) noexcept : __h(o.__h), __ss(static_cast<stop_source&&>(o.__ss)) { o.__h = nullptr; }
  jthread& operator=(jthread&& o) noexcept {
    if (this == &o) return *this;
    if (__h) {
      request_stop();
      join();
    }
    __h = o.__h;
    __ss = static_cast<stop_source&&>(o.__ss);
    o.__h = nullptr;
    return *this;
  }
  void swap(jthread& o) noexcept {
    std::swap(__h, o.__h);
    __ss.swap(o.__ss);
  }
  friend void swap(jthread& a, jthread& b) noexcept { a.swap(b); }
  ~jthread() {
    if (__h) {
      request_stop();
      join();
    }
  }
  __FTL_THREAD_JOIN
  bool request_stop() noexcept { return __ss.request_stop(); }
  stop_source get_stop_source() noexcept { return __ss; }
  stop_token get_stop_token() const noexcept { return __ss.get_token(); }
};
namespace this_thread {
inline thread::id get_id() { return thread::id((long)__ftl_self_tp()); }
}
template <class C, class Tr> basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const thread::id& i) {
  if constexpr (is_same_v<basic_ostream<C, Tr>, ostream>) return os << i.__ftl_fmt_text();
  else return i.__v ? os << i.__v : os << i.__ftl_fmt_text().c_str();
}
//@section future
#if defined(__aarch64__)
#define __FTL_ORDER(...) , __VA_ARGS__
#else
#define __FTL_ORDER(...)
#endif
enum class future_status { ready, timeout, deferred };
enum class future_errc { future_already_retrieved = 1, promise_already_satisfied = 2, no_state = 3, broken_promise = 4 };
enum class launch { async = 1, deferred = 2 };
constexpr launch operator|(launch a, launch b) { return launch((int)a | (int)b); }
constexpr launch operator&(launch a, launch b) { return launch((int)a & (int)b); }
constexpr launch operator^(launch a, launch b) { return launch((int)a ^ (int)b); }
constexpr launch operator~(launch a) { return launch(~(int)a); }
inline launch& operator|=(launch& a, launch b) { return a = a | b; }
inline launch& operator&=(launch& a, launch b) { return a = a & b; }
inline launch& operator^=(launch& a, launch b) { return a = a ^ b; }
struct __ftl_future_category final : error_category {
  const char* name() const noexcept override { return "future"; }
  string message(int ev) const override {
    return ev == 1 ? "Future already retrieved" : ev == 2 ? "Promise already satisfied" : ev == 3 ? "No associated state"
         : ev == 4 ? "Broken promise" : "Unknown error";
  }
};
inline const error_category& future_category() noexcept {
  alignas(8) static unsigned char b[sizeof(__ftl_future_category)];
  static const error_category* c = new (b) __ftl_future_category();
  return *c;
}
inline error_code make_error_code(future_errc e) noexcept { return error_code((int)e, future_category()); }
inline error_condition make_error_condition(future_errc e) noexcept { return error_condition((int)e, future_category()); }
class future_error : public logic_error {
 public:
  error_code __ec;
  explicit future_error(future_errc c)
      : logic_error(c == future_errc::broken_promise             ? "std::future_error: Broken promise"
                    : c == future_errc::future_already_retrieved ? "std::future_error: Future already retrieved"
                    : c == future_errc::promise_already_satisfied ? "std::future_error: Promise already satisfied"
                                                                  : "std::future_error: No associated state"),
        __ec(make_error_code(c)) {}
  const error_code& code() const noexcept { return __ec; }
};
template <class T> struct __ftl_fstate {
  long refs = 1;
  bool ready = false, retrieved = false, abandoned = false, claimed = false;
  conditional_t<is_void_v<T>, char, T>* value = nullptr;
  exception_ptr error;
  mutex m;
  condition_variable cv;
  __ftl_thread_body* deferred = nullptr;
  void* worker = nullptr;
  void (*release)(__ftl_fstate*) = nullptr;
  ~__ftl_fstate() {
    if (worker) __ftl_thread_join(worker);
    delete value;
    delete deferred;
  }
  void claim() {
    lock_guard<mutex> l(m);
    if (claimed || ready) throw future_error(future_errc::promise_already_satisfied);
    claimed = true;
  }
  bool is_ready() const { return __ftl_aload(&ready __FTL_ORDER(2)); }
  void wait() {
    if (is_ready()) return;
    __ftl_thread_body* d;
    {
      lock_guard<mutex> l(m);
      d = deferred;
      deferred = nullptr;
    }
    if (d) {
      d->__run();
      delete d;
    }
    unique_lock<mutex> l(m);
    while (!ready && !abandoned) cv.wait(l);
  }
  void finish() {
    lock_guard<mutex> l(m);
    __ftl_astore(&ready, true, 3);
    cv.notify_all();
  }
};
template <class T> void __ftl_fstate_abandon(__ftl_fstate<T>* s) {
  if (!s) return;
  {
    lock_guard<mutex> l(s->m);
    if (s->ready || s->claimed) return;
    s->abandoned = true;
  }
  s->cv.notify_all();
}
template <class T> void __ftl_fstate_drop(__ftl_fstate<T>*& s) {
  if (s && __builtin_ftl_asm(14 | 8 << 8, 0, &s->refs, -1 __FTL_ORDER(4)) == 1) {
    if (s->release) s->release(s);
    else delete s;
  }
  s = nullptr;
}
template <class T, class A> struct __ftl_fstate_alloc : __ftl_fstate<T> {
  using __R = typename allocator_traits<A>::template rebind_alloc<__ftl_fstate_alloc>;
  A a;
  explicit __ftl_fstate_alloc(const A& x) : a(x) { this->release = &__free; }
  static void __free(__ftl_fstate<T>* p) {
    __ftl_fstate_alloc* s = static_cast<__ftl_fstate_alloc*>(p);
    __R r(s->a);
    s->~__ftl_fstate_alloc();
    allocator_traits<__R>::deallocate(r, s, 1);
  }
  static __ftl_fstate<T>* __make(const A& x) {
    __R r(x);
    __ftl_fstate_alloc* s = allocator_traits<__R>::allocate(r, 1);
    try {
      ::new ((void*)s) __ftl_fstate_alloc(x);
    } catch (...) {
      allocator_traits<__R>::deallocate(r, s, 1);
      throw;
    }
    return s;
  }
};
template <class T> void __ftl_fstate_exit_ready(void* p) {
  __ftl_fstate<T>* s = (__ftl_fstate<T>*)p;
  s->finish();
  __ftl_fstate_drop(s);
}
template <class T> void __ftl_fstate_at_exit(__ftl_fstate<T>* s) {
  __builtin_ftl_asm(14 | 8 << 8, 0, &s->refs, 1 __FTL_ORDER(0));
  __ftl_exit_note_add(nullptr, s, &__ftl_fstate_exit_ready<T>);
}
template <class T> struct __ftl_fbase {
  using __ftl_lazy_members = void;
  __ftl_fstate<T>* __s = nullptr;
  bool valid() const { return __s != nullptr; }
  void wait() const {
    if (!__s) throw future_error(future_errc::no_state);
    __s->wait();
  }
  template <class D> future_status wait_for(const D& d) const { return __wait_ns(__ftl_dur_ns(d)); }
  template <class P> future_status wait_until(const P& t) const { return __wait_ns(__s && __s->is_ready() ? 0 : __ftl_until_ns(t)); }
  future_status __wait_ns(long ns) const {
    if (!__s) throw future_error(future_errc::no_state);
    if (__s->is_ready()) return future_status::ready;
    unique_lock<mutex> l(__s->m);
    if (__s->deferred) return future_status::deferred;
    long end = __ftl_now_ns() + ns;
    while (!__s->ready && !__s->abandoned) {
      long left = end - __ftl_now_ns();
      if (left <= 0) return future_status::timeout;
      __ftl_cond_wait_ns(__s->cv.__c, &__s->m.__s, left);
    }
    return future_status::ready;
  }
  void __check() const {
    if (!__s) throw future_error(future_errc::no_state);
    __s->wait();
    if (!__s->ready) throw future_error(future_errc::broken_promise);
    if (__s->error) rethrow_exception(__s->error);
  }
};
template <class T> class shared_future;
template <class T> class future : public __ftl_fbase<T> {
  using __ftl_lazy_members = void;
 public:
  future() noexcept {}
  explicit future(__ftl_fstate<T>* s) { this->__s = s; }
  future(future&& o) noexcept {
    this->__s = o.__s;
    o.__s = nullptr;
  }
  future& operator=(future&& o) noexcept {
    if (this != &o) {
      __ftl_fstate_drop(this->__s);
      this->__s = o.__s;
      o.__s = nullptr;
    }
    return *this;
  }
  ~future() { __ftl_fstate_drop(this->__s); }
  T get() {
    if (!this->__s) throw future_error(future_errc::no_state);
    this->__s->wait();
    if (!this->__s->ready) {
      __ftl_fstate_drop(this->__s);
      throw future_error(future_errc::broken_promise);
    }
    if (this->__s->error) {
      exception_ptr e = this->__s->error;
      __ftl_fstate_drop(this->__s);
      rethrow_exception(e);
    }
    if constexpr (is_void_v<T>) __ftl_fstate_drop(this->__s);
    else {
      T v = std::move(*this->__s->value);
      __ftl_fstate_drop(this->__s);
      return v;
    }
  }
  shared_future<T> share() noexcept;
};
template <class T> class shared_future : public __ftl_fbase<T> {
  using __ftl_lazy_members = void;
 public:
  shared_future() noexcept {}
  shared_future(const shared_future& o) noexcept {
    this->__s = o.__s;
    if (this->__s) __builtin_ftl_asm(14 | 8 << 8, 0, &this->__s->refs, 1 __FTL_ORDER(0));
  }
  shared_future(future<T>&& f) noexcept {
    this->__s = f.__s;
    f.__s = nullptr;
  }
  shared_future(shared_future&& o) noexcept {
    this->__s = o.__s;
    o.__s = nullptr;
  }
  shared_future& operator=(shared_future&& o) noexcept {
    if (this != &o) {
      __ftl_fstate_drop(this->__s);
      this->__s = o.__s;
      o.__s = nullptr;
    }
    return *this;
  }
  shared_future& operator=(const shared_future& o) noexcept {
    if (this != &o) {
      if (o.__s) __builtin_ftl_asm(14 | 8 << 8, 0, &o.__s->refs, 1 __FTL_ORDER(0));
      __ftl_fstate_drop(this->__s);
      this->__s = o.__s;
    }
    return *this;
  }
  ~shared_future() { __ftl_fstate_drop(this->__s); }
  conditional_t<is_void_v<T>, void, const T&> get() const {
    this->__check();
    if constexpr (!is_void_v<T>) return *this->__s->value;
  }
};
template <class T> shared_future<T> future<T>::share() noexcept { return shared_future<T>(std::move(*this)); }
template <class T> future<T> __ftl_fstate_future(__ftl_fstate<T>* s) {
  if (!s) throw future_error(future_errc::no_state);
  if (s->retrieved) throw future_error(future_errc::future_already_retrieved);
  s->retrieved = true;
  __builtin_ftl_asm(14 | 8 << 8, 0, &s->refs, 1 __FTL_ORDER(0));
  return future<T>(s);
}
template <class T> class __ftl_promise_base {
  using __ftl_lazy_members = void;
 public:
  __ftl_fstate<T>* __s;
  __ftl_promise_base() : __s(new __ftl_fstate<T>) {}
  template <class A> __ftl_promise_base(allocator_arg_t, const A& a) : __s(__ftl_fstate_alloc<T, A>::__make(a)) {}
  __ftl_promise_base(__ftl_promise_base&& o) noexcept : __s(o.__s) { o.__s = nullptr; }
  __ftl_promise_base& operator=(__ftl_promise_base&& o) noexcept {
    if (this != &o) {
      __abandon();
      __ftl_fstate_drop(__s);
      __s = o.__s;
      o.__s = nullptr;
    }
    return *this;
  }
  ~__ftl_promise_base() {
    __abandon();
    __ftl_fstate_drop(__s);
  }
  void __abandon() { __ftl_fstate_abandon(__s); }
  future<T> get_future() { return __ftl_fstate_future(__s); }
  void __satisfy() {
    if (!__s) throw future_error(future_errc::no_state);
    __s->claim();
  }
  void __done(bool at_exit) {
    if (at_exit) __ftl_fstate_at_exit(__s);
    else __s->finish();
  }
  template <class... U> void __set(bool at_exit, U&&... u) {
    __satisfy();
    if constexpr (!is_void_v<T>) try {
      __s->value = new T(static_cast<U&&>(u)...);
    } catch (...) {
      lock_guard<mutex> l(__s->m);
      __s->claimed = false;
      throw;
    }
    __done(at_exit);
  }
  void __fail(bool at_exit, exception_ptr e) {
    __satisfy();
    __s->error = e;
    __done(at_exit);
  }
  void set_exception(exception_ptr e) { __fail(false, e); }
  void set_exception_at_thread_exit(exception_ptr e) { __fail(true, e); }
  void swap(__ftl_promise_base& o) noexcept { std::swap(__s, o.__s); }
};
template <class T> class promise : public __ftl_promise_base<T> {
 public:
  promise() = default;
  template <class A> promise(allocator_arg_t t, const A& a) : __ftl_promise_base<T>(t, a) {}
  void set_value(const T& v) { this->__set(false, v); }
  void set_value(T&& v) { this->__set(false, std::move(v)); }
  void set_value_at_thread_exit(const T& v) { this->__set(true, v); }
  void set_value_at_thread_exit(T&& v) { this->__set(true, std::move(v)); }
  friend void swap(promise& a, promise& b) noexcept { a.swap(b); }
};
template <> class promise<void> : public __ftl_promise_base<void> {
 public:
  promise() = default;
  template <class A> promise(allocator_arg_t t, const A& a) : __ftl_promise_base<void>(t, a) {}
  void set_value() { __set(false); }
  void set_value_at_thread_exit() { __set(true); }
  friend void swap(promise& a, promise& b) noexcept { a.swap(b); }
};
template <class R, class C> void __ftl_fulfill(__ftl_fstate<R>* s, C& c, bool at_exit = false) {
  try {
    if constexpr (is_void_v<R>) c();
    else s->value = new R(c());
  } catch (...) {
    s->error = current_exception();
  }
  if (at_exit) __ftl_fstate_at_exit(s);
  else s->finish();
}
template <class T> class shared_future<T&> {
 public:
  shared_future<T*> __f;
  shared_future() noexcept {}
  shared_future(future<T&>&& f);
  bool valid() const { return __f.valid(); }
  void wait() const { __f.wait(); }
  template <class D> future_status wait_for(const D& d) const { return __f.wait_for(d); }
  template <class P> future_status wait_until(const P& t) const { return __f.wait_until(t); }
  T& get() const { return *__f.get(); }
};
template <class T> class future<T&> {
 public:
  future<T*> __f;
  future() noexcept {}
  explicit future(future<T*>&& f) : __f(std::move(f)) {}
  bool valid() const { return __f.valid(); }
  void wait() const { __f.wait(); }
  template <class D> future_status wait_for(const D& d) const { return __f.wait_for(d); }
  template <class P> future_status wait_until(const P& t) const { return __f.wait_until(t); }
  T& get() { return *__f.get(); }
  shared_future<T&> share() noexcept { return shared_future<T&>(std::move(*this)); }
};
template <class T> shared_future<T&>::shared_future(future<T&>&& f) : __f(std::move(f.__f)) {}
template <class T> class promise<T&> {
 public:
  promise<T*> __p;
  promise() = default;
  template <class A> promise(allocator_arg_t t, const A& a) : __p(t, a) {}
  future<T&> get_future() { return future<T&>(__p.get_future()); }
  void set_value(T& v) { __p.set_value(&v); }
  template <class U> requires(is_same_v<U, T> && !is_const_v<T>) void set_value(U&&) = delete;
  void set_exception(exception_ptr e) { __p.set_exception(e); }
  void set_value_at_thread_exit(T& v) { __p.set_value_at_thread_exit(&v); }
  void set_exception_at_thread_exit(exception_ptr e) { __p.set_exception_at_thread_exit(e); }
  void swap(promise& o) noexcept { __p.swap(o.__p); }
  friend void swap(promise& a, promise& b) noexcept { a.swap(b); }
};
template <class S> class packaged_task;
template <class R, class... A> class packaged_task<R(A...)> {
 public:
  using __V = conditional_t<is_lvalue_reference_v<R>, remove_reference_t<R>*, R>;
  __ftl_fstate<__V>* __s = nullptr;
  function<R(A...)> __f;
  packaged_task() noexcept {}
  template <class F>
    requires(!is_same_v<remove_cvref_t<F>, packaged_task>)
  explicit packaged_task(F&& f) : __s(new __ftl_fstate<__V>), __f(static_cast<F&&>(f)) {}
  packaged_task(const packaged_task&) = delete;
  packaged_task(packaged_task&& o) noexcept : __s(o.__s), __f(std::move(o.__f)) { o.__s = nullptr; }
  packaged_task& operator=(packaged_task&& o) noexcept {
    if (this != &o) {
      __ftl_fstate_abandon(__s);
      __ftl_fstate_drop(__s);
      __s = o.__s;
      __f = std::move(o.__f);
      o.__s = nullptr;
    }
    return *this;
  }
  ~packaged_task() {
    __ftl_fstate_abandon(__s);
    __ftl_fstate_drop(__s);
  }
  bool valid() const noexcept { return __s != nullptr; }
  void swap(packaged_task& o) noexcept {
    std::swap(__s, o.__s);
    __f.swap(o.__f);
  }
  friend void swap(packaged_task& a, packaged_task& b) noexcept { a.swap(b); }
  future<R> get_future() { return future<R>(__ftl_fstate_future(__s)); }
  __V __call(A&... a) {
    if constexpr (is_lvalue_reference_v<R>) return std::addressof(__f(static_cast<A&&>(a)...));
    else return __f(static_cast<A&&>(a)...);
  }
  void __run(bool at_exit, A&... a) {
    if (!__s) throw future_error(future_errc::no_state);
    __s->claim();
    auto c = [&]() { return __call(a...); };
    __ftl_fulfill(__s, c, at_exit);
  }
  void operator()(A... a) { __run(false, a...); }
  void make_ready_at_thread_exit(A... a) { __run(true, a...); }
  void reset() {
    if (!__s) throw future_error(future_errc::no_state);
    __ftl_fstate_abandon(__s);
    __ftl_fstate_drop(__s);
    __s = new __ftl_fstate<__V>;
  }
};
template <class R, class... A> packaged_task(R (*)(A...)) -> packaged_task<R(A...)>;
template <class M> struct __ftl_call_sig {};
template <class R, class... A> struct __ftl_call_sig<R (*)(A...)> { using type = R(A...); };
template <class R, class... A> struct __ftl_call_sig<R (*)(A...) noexcept> { using type = R(A...); };
#define __FTL_CALL_SIG(Q)                                                                                              \
  template <class R, class G, class... A> struct __ftl_call_sig<R (G::*)(A...) Q> { using type = R(A...); };          \
  template <class R, class G, class... A> struct __ftl_call_sig<R (G::*)(A...) Q noexcept> { using type = R(A...); };
__FTL_CALL_SIG() __FTL_CALL_SIG(&) __FTL_CALL_SIG(const) __FTL_CALL_SIG(const&) __FTL_CALL_SIG(volatile)
__FTL_CALL_SIG(volatile&) __FTL_CALL_SIG(const volatile) __FTL_CALL_SIG(const volatile&)
#undef __FTL_CALL_SIG
template <class F> packaged_task(F) -> packaged_task<typename __ftl_call_sig<decltype(&F::operator())>::type>;
template <class F, class... A> auto async(launch pol, F&& fn, A&&... a) -> future<invoke_result_t<decay_t<F>, decay_t<A>...>> {
  using R = invoke_result_t<decay_t<F>, decay_t<A>...>;
  using S = conditional_t<is_lvalue_reference_v<R>, remove_reference_t<R>*, R>;
  auto* s = new __ftl_fstate<S>;
  s->retrieved = true;
  auto task = [s, c = __ftl_bind(static_cast<F&&>(fn), static_cast<A&&>(a)...)]() mutable {
    if constexpr (is_lvalue_reference_v<R>) {
      auto p = [&c]() { return std::addressof(c()); };
      __ftl_fulfill(s, p);
    } else {
      __ftl_fulfill(s, c);
    }
  };
  auto* b = new __ftl_thread_fn<decltype(task)>(std::move(task));
#if defined(__STDCPP_THREADS__)
  if (!((int)pol & 1) || !(s->worker = __ftl_thread_create(&__ftl_thread_entry, b, 0, 0))) s->deferred = b;
  if (!s->worker && ((int)pol & 3) == 1) {
    delete s;
    __ftl_throw_sys(11);
  }
#else
  if (!((int)pol & 1) || ((int)pol & 2)) s->deferred = b;
  else s->worker = __ftl_thread_start_body(b);
#endif
  if constexpr (is_lvalue_reference_v<R>) return future<R>(future<S>(s));
  else return future<R>(s);
}
template <class F, class... A> auto async(F&& fn, A&&... a) -> future<invoke_result_t<decay_t<F>, decay_t<A>...>> {
  return async(launch::async | launch::deferred, static_cast<F&&>(fn), static_cast<A&&>(a)...);
}
