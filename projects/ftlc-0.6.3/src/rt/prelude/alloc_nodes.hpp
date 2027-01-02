// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

template <class NT, class NA, class N> struct __ftl_anode_guard {
  NA& a;
  N* n;
  ~__ftl_anode_guard() {
    if (n) NT::__dealloc(a, n, 1);
  }
};
template <class T> using __ftl_pmr_list = list<T, pmr::polymorphic_allocator<T>>;
template <class T> inline constexpr bool __ftl_nt_move = is_nothrow_move_constructible_v<T>;
template <class X> inline constexpr bool __ftl_nt_move<const X> = is_trivially_copy_constructible_v<X>;
template <class X, class Y> inline constexpr bool __ftl_nt_move<pair<X, Y>> = __ftl_nt_move<X> && __ftl_nt_move<Y>;
template <class K, class M, class T, class A, class N> class __ftl_anode_handle {
  using __NA = __ftl_rebind<A, N>;
  using __NT = allocator_traits<__NA>;
  static constexpr bool __is_map = !is_same_v<K, T>;
  alignas(__NA) unsigned char __ab[sizeof(__NA)];
  __NA& __al() const { return *reinterpret_cast<__NA*>(const_cast<unsigned char*>(__ab)); }
  void __steal(__ftl_anode_handle& o) {
    __p = o.__p;
    ::new ((void*)__ab) __NA(static_cast<__NA&&>(o.__al()));
    o.__al().~__NA();
    o.__p = nullptr;
  }
 public:
  N* __p = nullptr;
  using key_type = K;
  using mapped_type = M;
  using value_type = T;
  using allocator_type = A;
  __ftl_anode_handle() noexcept {}
  __ftl_anode_handle(N* p, const __NA& a) : __p(p) { ::new ((void*)__ab) __NA(a); }
  __ftl_anode_handle(__ftl_anode_handle&& o) noexcept {
    if (o.__p) __steal(o);
  }
  __ftl_anode_handle& operator=(__ftl_anode_handle&& o) noexcept {
    if (this == &o) return *this;
    if (__p && o.__p && !__NT::propagate_on_container_move_assignment::value) {
      __NT::destroy(__al(), __v());
      __NT::__dealloc(__al(), __p, 1);
      __p = o.__release();
    } else {
      __reset();
      if (o.__p) __steal(o);
    }
    return *this;
  }
  ~__ftl_anode_handle() { __reset(); }
  T* __v() const { return (T*)(void*)&__p->kv; }
  void __reset() {
    if (!__p) return;
    __NT::destroy(__al(), __v());
    __NT::__dealloc(__al(), __p, 1);
    __al().~__NA();
    __p = nullptr;
  }
  N* __release() {
    N* p = __p;
    __al().~__NA();
    __p = nullptr;
    return p;
  }
  bool empty() const noexcept { return !__p; }
  explicit operator bool() const noexcept { return __p != nullptr; }
  A get_allocator() const { return A(__al()); }
  K& key() const requires(__is_map) { return const_cast<K&>(__v()->first); }
  M& mapped() const requires(__is_map) { return __v()->second; }
  T& value() const requires(!__is_map) { return *__v(); }
  void swap(__ftl_anode_handle& o) noexcept {
    if (__p && o.__p) {
      std::swap(__p, o.__p);
      return __ftl_aswap(__al(), o.__al());
    }
    __ftl_anode_handle t(static_cast<__ftl_anode_handle&&>(o));
    o = static_cast<__ftl_anode_handle&&>(*this);
    *this = static_cast<__ftl_anode_handle&&>(t);
  }
  friend void swap(__ftl_anode_handle& a, __ftl_anode_handle& b) noexcept { a.swap(b); }
};
#define __FTL_AO_PRIMARY(X, ...)                                                                                       \
  class X : public __VA_ARGS__, public __ftl_seq_ops<X> {                                                              \
    typedef __VA_ARGS__ __ftl_b;                                                                                       \
   public:                                                                                                             \
    X() noexcept(is_nothrow_default_constructible_v<__ftl_b>) = default;                                               \
    friend void swap(X& a, X& b) noexcept(noexcept(a.swap(b))) { a.swap(b); }                                         \
    using __ftl_member_swap = void; \
    using __ftl_b::__ftl_b;                                                                                            \
    using __ftl_b::operator=;                                                                                          \
  };
template <class K, class M, class Cmp, class A> __FTL_AO_PRIMARY(map, __ftl_aomap<K, M, Cmp, A>)
template <class K, class M, class Cmp, class A> __FTL_AO_PRIMARY(multimap, __ftl_aommap<K, M, Cmp, A>)
template <class K, class Cmp, class A> __FTL_AO_PRIMARY(set, __ftl_aoset<K, Cmp, A>)
template <class K, class Cmp, class A> __FTL_AO_PRIMARY(multiset, __ftl_aomset<K, Cmp, A>)
template <class K, class M, class Cmp = less<K>> using __ftl_pmr_map = map<K, M, Cmp, pmr::polymorphic_allocator<pair<const K, M>>>;
template <class K, class M, class Cmp = less<K>>
using __ftl_pmr_multimap = multimap<K, M, Cmp, pmr::polymorphic_allocator<pair<const K, M>>>;
template <class K, class Cmp = less<K>> using __ftl_pmr_set = set<K, Cmp, pmr::polymorphic_allocator<K>>;
template <class K, class Cmp = less<K>> using __ftl_pmr_multiset = multiset<K, Cmp, pmr::polymorphic_allocator<K>>;
template <class K, class V, class H, class E, class A> class unordered_map : public __ftl_aumap<K, V, H, E, A> {
 public:
  using __ftl_member_swap = void;
  using __ftl_aumap<K, V, H, E, A>::__ftl_aumap;
  unordered_map& operator=(initializer_list<pair<const K, V>> il) {
    return __ftl_aumap<K, V, H, E, A>::operator=(il), *this;
  }
};
template <class K, class H, class E, class A> class unordered_set : public __ftl_auset<K, H, E, A> {
 public:
  using __ftl_member_swap = void;
  using __ftl_auset<K, H, E, A>::__ftl_auset;
  unordered_set& operator=(initializer_list<K> il) { return __ftl_auset<K, H, E, A>::operator=(il), *this; }
};
template <class K, class V, class H, class E, class A> class unordered_multimap : public __ftl_aummap<K, V, H, E, A> {
 public:
  using __ftl_member_swap = void;
  using __ftl_aummap<K, V, H, E, A>::__ftl_aummap;
  unordered_multimap& operator=(initializer_list<pair<const K, V>> il) {
    return __ftl_aummap<K, V, H, E, A>::operator=(il), *this;
  }
};
template <class K, class H, class E, class A> class unordered_multiset : public __ftl_aumset<K, H, E, A> {
 public:
  using __ftl_member_swap = void;
  using __ftl_aumset<K, H, E, A>::__ftl_aumset;
  unordered_multiset& operator=(initializer_list<K> il) { return __ftl_aumset<K, H, E, A>::operator=(il), *this; }
};
template <class K, class M, class H = hash<K>, class E = equal_to<K>>
using __ftl_pmr_unordered_map = unordered_map<K, M, H, E, pmr::polymorphic_allocator<pair<const K, M>>>;
template <class K, class M, class H = hash<K>, class E = equal_to<K>>
using __ftl_pmr_unordered_multimap = unordered_multimap<K, M, H, E, pmr::polymorphic_allocator<pair<const K, M>>>;
template <class K, class H = hash<K>, class E = equal_to<K>>
using __ftl_pmr_unordered_set = unordered_set<K, H, E, pmr::polymorphic_allocator<K>>;
template <class K, class H = hash<K>, class E = equal_to<K>>
using __ftl_pmr_unordered_multiset = unordered_multiset<K, H, E, pmr::polymorphic_allocator<K>>;
template <class T> using __ftl_pmr_deque = deque<T, pmr::polymorphic_allocator<T>>;
template <class T> using __ftl_pmr_forward_list = forward_list<T, pmr::polymorphic_allocator<T>>;
