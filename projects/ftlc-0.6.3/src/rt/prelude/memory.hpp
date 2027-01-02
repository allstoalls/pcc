// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section memory
#if defined(__aarch64__)
#define __FTL_ORDER(...) , __VA_ARGS__
#else
#define __FTL_ORDER(...)
#endif
template <class T> struct default_delete;
template <class T, class D = default_delete<T>> class unique_ptr;
template <class T> constexpr bool __ftl_own_dd = !requires { typename default_delete<T>::__ftl_std; };
template <class T>
class unique_ptr<T, default_delete<T>> {
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
 public:
  using element_type = T;
  using pointer = T*;
  T* __p;
  unique_ptr() noexcept : __p(nullptr) {}
  explicit unique_ptr(type_identity_t<T>* q) noexcept : __p(q) {}
  unique_ptr(type_identity_t<T>* q, const default_delete<T>&) noexcept : __p(q) {}
  unique_ptr(type_identity_t<T>* q, default_delete<T>&&) noexcept : __p(q) {}
  void swap(unique_ptr& o) noexcept { std::swap(__p, o.__p); }
  using deleter_type = default_delete<T>;
  deleter_type& get_deleter() noexcept { return *reinterpret_cast<deleter_type*>(this); }
  const deleter_type& get_deleter() const noexcept { return *reinterpret_cast<const deleter_type*>(this); }
  unique_ptr(decltype(nullptr)) noexcept : __p(nullptr) {}
  unique_ptr(const unique_ptr&) = delete;
  unique_ptr& operator=(const unique_ptr&) = delete;
  unique_ptr& operator=(decltype(nullptr)) noexcept {
    reset();
    return *this;
  }
  unique_ptr(unique_ptr&& o) noexcept : __p(o.__p) { o.__p = nullptr; }
  template <class U> requires(is_convertible_v<U*, T*> && (!(__ftl_own_dd<T> || __ftl_own_dd<U>)
                                                           || is_convertible_v<default_delete<U>, default_delete<T>>))
  unique_ptr(unique_ptr<U>&& o) noexcept : __p(o.__p) { o.__p = nullptr; }
  ~unique_ptr() { if constexpr (__ftl_own_dd<T>) { if (__p) default_delete<T>()(__p); } else delete __p; }
  unique_ptr& operator=(unique_ptr&& o) noexcept {
    reset(o.release());
    return *this;
  }
  T* operator->() const { return __p; }
  T& operator*() const { return *__p; }
  T* get() const { return __p; }
  T* release() { T* q = __p; __p = nullptr; return q; }
  void reset(T* q = nullptr) { T* old = __p; __p = q;
    if constexpr (__ftl_own_dd<T>) { if (old) default_delete<T>()(old); } else delete old;
  }
  explicit operator bool() const { return __p != nullptr; }
  bool operator==(const unique_ptr& o) const { return __p == o.__p; }
  bool operator<(const unique_ptr& o) const { return __p < o.__p; }
};

template <class T>
class unique_ptr<T[], default_delete<T[]>> {
  using __ftl_relocatable = void;
 public:
  using element_type = T;
  using pointer = T*;
  T* __p;
  unique_ptr() noexcept : __p(nullptr) {}
  template <class U> requires(is_same_v<remove_cv_t<U>, remove_cv_t<T>> && is_convertible_v<U (*)[], T (*)[]>)
  explicit unique_ptr(U* q) noexcept : __p(q) {}
  template <class U> requires(is_same_v<remove_cv_t<U>, remove_cv_t<T>> && is_convertible_v<U (*)[], T (*)[]>)
  unique_ptr(U* q, const default_delete<T[]>&) noexcept : __p(q) {}
  unique_ptr(decltype(nullptr)) noexcept : __p(nullptr) {}
  unique_ptr(const unique_ptr&) = delete;
  unique_ptr& operator=(const unique_ptr&) = delete;
  unique_ptr& operator=(decltype(nullptr)) noexcept {
    reset();
    return *this;
  }
  unique_ptr(unique_ptr&& o) noexcept : __p(o.__p) { o.__p = nullptr; }
  template <class U> requires(!is_same_v<U, T> && is_convertible_v<U (*)[], T (*)[]>)
  unique_ptr(unique_ptr<U[]>&& o) noexcept : __p(o.__p) { o.__p = nullptr; }
  ~unique_ptr() { if constexpr (__ftl_own_dd<T[]>) { if (__p) default_delete<T[]>()(__p); } else delete[] __p; }
  unique_ptr& operator=(unique_ptr&& o) noexcept {
    reset(o.release());
    return *this;
  }
  T& operator[](long i) const { return __p[i]; }
  T* get() const { return __p; }
  T* release() { T* q = __p; __p = nullptr; return q; }
  template <class U> requires(is_pointer_v<U> && is_convertible_v<remove_pointer_t<U> (*)[], T (*)[]>)
  void reset(U q) { T* old = __p; __p = q;
    if constexpr (__ftl_own_dd<T[]>) { if (old) default_delete<T[]>()(old); } else delete[] old;
  }
  void reset(decltype(nullptr) = nullptr) { reset<T*>(nullptr); }
  explicit operator bool() const { return __p != nullptr; }
  bool operator==(const unique_ptr& o) const { return __p == o.__p; }
  void swap(unique_ptr& o) noexcept { T* t = __p; __p = o.__p; o.__p = t; }
  using deleter_type = default_delete<T[]>;
  deleter_type& get_deleter() noexcept { return *reinterpret_cast<deleter_type*>(this); }
  const deleter_type& get_deleter() const noexcept { return *reinterpret_cast<const deleter_type*>(this); }
};

template <class T> struct default_delete {
  using __ftl_std = void;
  constexpr default_delete() noexcept = default;
  template <class U> requires is_convertible_v<U*, T*> default_delete(const default_delete<U>&) noexcept {}
  void operator()(T* p) const { delete p; }
};
template <class T> struct default_delete<T[]> {
  using __ftl_std = void;
  constexpr default_delete() noexcept = default;
  template <class U> requires is_convertible_v<U (*)[], T (*)[]> default_delete(const default_delete<U[]>&) noexcept {}
  template <class U> requires is_convertible_v<U (*)[], T (*)[]> void operator()(U* p) const { delete[] p; }
};
template <class T> struct __ftl_unique_elem { using type = T; };
template <class T> struct __ftl_unique_elem<T[]> { using type = T; };
template <class T, class D> struct __ftl_deleter_pointer { using type = T*; };
template <class T, class D> requires requires { typename remove_reference_t<D>::pointer; }
struct __ftl_deleter_pointer<T, D> { using type = typename remove_reference_t<D>::pointer; };
template <class Src, class Tp, class D> constexpr bool __ftl_ud_conv = false;
template <template <class, class> class UD, class U, class E, class Tp, class D>
constexpr bool __ftl_ud_conv<UD<U, E>, Tp, D> =
    is_array_v<U> == is_array_v<Tp>
    && (is_array_v<Tp> ? is_same_v<typename UD<U, E>::pointer, remove_extent_t<U>*>
                             && is_convertible_v<remove_extent_t<U> (*)[], remove_extent_t<Tp> (*)[]>
                       : is_convertible_v<typename UD<U, E>::pointer, typename __ftl_deleter_pointer<Tp, D>::type>);
template <class Tp, class D>
class unique_ptr {
  using T = typename __ftl_unique_elem<Tp>::type;
 public:
  using element_type = T;
  using pointer = typename __ftl_deleter_pointer<T, D>::type;
  using deleter_type = D;
  pointer __p;
  __ftl_no_unique_address D __d;
  unique_ptr() noexcept requires(!is_pointer_v<D> && is_default_constructible_v<D>) : __p(), __d() {}
  unique_ptr(nullptr_t) noexcept requires(!is_pointer_v<D> && is_default_constructible_v<D>) : __p(), __d() {}
  using __DC = conditional_t<is_reference_v<D>, D, const D&>;
  using __DR = remove_reference_t<D>&&;
  template <class U> static constexpr bool __arr_ok = is_same_v<U, pointer> || is_null_pointer_v<U>
      || (is_same_v<pointer, T*> && is_pointer_v<U> && is_convertible_v<remove_pointer_t<U> (*)[], T (*)[]>);
  explicit unique_ptr(pointer q) noexcept requires(!is_array_v<Tp> && !is_pointer_v<D> && is_default_constructible_v<D>)
      : __p(q), __d() {}
  template <class U> requires(is_array_v<Tp> && __arr_ok<U> && !is_pointer_v<D> && is_default_constructible_v<D>)
  explicit unique_ptr(U q) noexcept : __p(q), __d() {}
  struct __nope {};
  template <class X> using __if_ptr = conditional_t<is_pointer_v<D>, X, __nope>;
  template <class X> using __if_obj = conditional_t<is_pointer_v<D>, __nope, X>;
  unique_ptr(pointer q, __if_obj<__DC> d) noexcept requires(!is_array_v<Tp> && !is_reference_v<D> && !is_pointer_v<D> && is_constructible_v<D, __DC>)
      : __p(q), __d(d) {}
  unique_ptr(pointer q, __if_obj<__DR> d) noexcept requires(!is_array_v<Tp> && !is_reference_v<D> && !is_pointer_v<D> && is_constructible_v<D, __DR>)
      : __p(q), __d(static_cast<__DR>(d)) {}
  unique_ptr(pointer q, __if_ptr<D> d) noexcept requires(!is_array_v<Tp> && is_pointer_v<D>) : __p(q), __d(d) {}
  template <class E> requires(!is_array_v<Tp> && is_reference_v<D> && is_lvalue_reference_v<E&&>
                              && is_convertible_v<remove_reference_t<E>*, remove_reference_t<D>*>)
  unique_ptr(pointer q, E&& d) noexcept : __p(q), __d(d) {}
  template <class U> requires(is_array_v<Tp> && __arr_ok<U> && !is_reference_v<D> && is_constructible_v<D, __DC>)
  unique_ptr(U q, __DC d) noexcept : __p(q), __d(d) {}
  template <class U> requires(is_array_v<Tp> && __arr_ok<U> && !is_reference_v<D> && is_constructible_v<D, __DR>)
  unique_ptr(U q, __DR d) noexcept : __p(q), __d(static_cast<__DR>(d)) {}
  template <class U, class E> requires(is_array_v<Tp> && __arr_ok<U> && is_reference_v<D> && is_lvalue_reference_v<E&&>
                                       && is_convertible_v<remove_reference_t<E>*, remove_reference_t<D>*>)
  unique_ptr(U q, E&& d) noexcept : __p(q), __d(d) {}
  unique_ptr(const unique_ptr&) = delete;
  unique_ptr& operator=(const unique_ptr&) = delete;
  unique_ptr& operator=(decltype(nullptr)) noexcept {
    reset();
    return *this;
  }
  unique_ptr(unique_ptr&& o) noexcept : __p(o.__p), __d(static_cast<D&&>(o.__d)) { o.__p = pointer(); }
  template <class U, class E> requires(!is_same_v<unique_ptr<U, E>, unique_ptr> && __ftl_ud_conv<unique_ptr<U, E>, Tp, D>
                                       && (is_reference_v<D> ? is_same_v<E, D> : is_convertible_v<E, D>))
  unique_ptr(unique_ptr<U, E>&& o) noexcept : __p(o.__p), __d(static_cast<E&&>(o.get_deleter())) { o.__p = typename unique_ptr<U, E>::pointer(); }
  template <class U, class E> requires(!is_same_v<unique_ptr<U, E>, unique_ptr> && __ftl_ud_conv<unique_ptr<U, E>, Tp, D>
                                       && is_assignable_v<D&, E&&>)
  unique_ptr& operator=(unique_ptr<U, E>&& o) noexcept {
    reset(o.release());
    __d = static_cast<E&&>(o.get_deleter());
    return *this;
  }
  ~unique_ptr() {
    if (__p != nullptr) __d(__p);
  }
  unique_ptr& operator=(unique_ptr&& o) noexcept requires is_move_assignable_v<D> {
    reset(o.release());
    __d = static_cast<D&&>(o.__d);
    return *this;
  }
  pointer operator->() const requires(!is_array_v<Tp>) { return __p; }
  T& operator*() const requires(!is_array_v<Tp>) { return *__p; }
  pointer get() const { return __p; }
  T& operator[](long i) const requires is_array_v<Tp> { return __p[i]; }
  D& get_deleter() { return __d; }
  const D& get_deleter() const { return __d; }
  pointer release() { pointer q = __p; __p = pointer(); return q; }
  void reset(pointer q = pointer()) requires(!is_array_v<Tp>) {
    pointer old = __p;
    __p = q;
    if (old != nullptr) __d(old);
  }
  template <class U = pointer> requires(is_array_v<Tp> && __arr_ok<U>) void reset(U q = U()) {
    pointer old = __p;
    __p = q;
    if (old != nullptr) __d(old);
  }
  void swap(unique_ptr& o) noexcept {
    pointer q = __p;
    __p = o.__p;
    o.__p = q;
    __ftl_adl_swap(__d, o.__d);
  }
  explicit operator bool() const { return __p != nullptr; }
  bool operator==(const unique_ptr& o) const { return __p == o.__p; }
};

template <class T> struct __ftl_make_uniq { using single = unique_ptr<T>; };
template <class T> struct __ftl_make_uniq<T[]> { using array = unique_ptr<T[]>; using elem = T; };
template <class T, unsigned long N> struct __ftl_make_uniq<T[N]> { struct invalid; };
template <class T, class... A> typename __ftl_make_uniq<T>::single make_unique(A&&... a) noexcept(false) {
  return unique_ptr<T>(new T(static_cast<A&&>(a)...));
}
template <class T> typename __ftl_make_uniq<T>::array make_unique(unsigned long n) noexcept(false) {
  return unique_ptr<T>(new typename __ftl_make_uniq<T>::elem[n]());
}
template <class T, class... A> typename __ftl_make_uniq<T>::invalid make_unique(A&&...) = delete;
template <class T> typename __ftl_make_uniq<T>::single make_unique_for_overwrite() noexcept(false) { return unique_ptr<T>(new T); }
template <class T> typename __ftl_make_uniq<T>::array make_unique_for_overwrite(unsigned long n) noexcept(false) {
  return unique_ptr<T>(new typename __ftl_make_uniq<T>::elem[n]);
}
template <class T, class... A> typename __ftl_make_uniq<T>::invalid make_unique_for_overwrite(A&&...) = delete;

template <class P> inline constexpr bool __ftl_is_uptr = false;
template <class T, class D> inline constexpr bool __ftl_is_uptr<unique_ptr<T, D>> = true;
template <class T, class D, class U, class E> bool operator==(const unique_ptr<T, D>& a, const unique_ptr<U, E>& b) { return a.get() == b.get(); }
template <class T, class D, class U, class E> bool operator<(const unique_ptr<T, D>& a, const unique_ptr<U, E>& b) { return a.get() < b.get(); }
template <class T, class D, class U, class E> auto operator<=>(const unique_ptr<T, D>& a, const unique_ptr<U, E>& b) { return a.get() <=> b.get(); }
template <class T, class D> bool operator==(const unique_ptr<T, D>& a, decltype(nullptr)) { return !a.get(); }
template <class T, class D> auto operator<=>(const unique_ptr<T, D>& a, decltype(nullptr)) {
  return compare_three_way()(a.get(), static_cast<typename unique_ptr<T, D>::pointer>(nullptr));
}
struct __ftl_esft_base {
  mutable long* __owner_cb = nullptr;
  mutable void* __owner_obj = nullptr;
  __ftl_esft_base() noexcept {}
  __ftl_esft_base(const __ftl_esft_base&) noexcept {}
  __ftl_esft_base& operator=(const __ftl_esft_base&) noexcept { return *this; }
  inline ~__ftl_esft_base();
  inline void __link(long* n, void* obj);
};
template <class T> class enable_shared_from_this;
template <class X> X* __ftl_esft_of(const enable_shared_from_this<X>*);
struct __ftl_cb {
  long n;
  void (*op)(__ftl_cb*, int);
  void* obj;
  long w;
};
extern int __ftl_threaded;
inline void __ftl_cb_inc(long* n) {
  if (__builtin_expect(__ftl_threaded, 0)) __builtin_ftl_asm(14 | 8 << 8, 0, n, 1L __FTL_ORDER(0));
  else ++*n;
}
inline bool __ftl_cb_inc_nz(long* n) {
  if (__builtin_expect(__ftl_threaded, 0)) {
    long c = __builtin_ftl_asm(11 | 8 << 8, 0, n __FTL_ORDER(0));
    while (c > 0) {
      long o = __builtin_ftl_asm(15 | 8 << 8, c, n, c + 1 __FTL_ORDER(4));
      if (o == c) return true;
      c = o;
    }
    return false;
  }
  if (*n <= 0) return false;
  ++*n;
  return true;
}
__attribute__((noinline)) inline void __ftl_cb_free(__ftl_cb* b) { b->op(b, 1); }
inline void __ftl_cb_weak_release(long* n) {
  __ftl_cb* b = (__ftl_cb*)n;
  if (__builtin_expect(__ftl_threaded, 0)) {
    if (__builtin_ftl_asm(14 | 8 << 8, 0, &b->w, -1L __FTL_ORDER(4)) == 1) __ftl_cb_free(b);
  } else if (--b->w == 0) __ftl_cb_free(b);
}
__attribute__((noinline)) inline void __ftl_cb_destroy_object(__ftl_cb* b) {
  b->op(b, 0);
  __ftl_cb_weak_release(&b->n);
}
__ftl_esft_base::~__ftl_esft_base() {
  if (__owner_cb) __ftl_cb_weak_release(__owner_cb);
}
void __ftl_esft_base::__link(long* n, void* obj) {
  if (!n || (__owner_cb && *__owner_cb > 0)) return;
  __ftl_cb_inc(&((__ftl_cb*)n)->w);
  if (__owner_cb) __ftl_cb_weak_release(__owner_cb);
  __owner_cb = n;
  __owner_obj = obj;
}
inline void __ftl_cb_release(long* n) {
  if (__builtin_expect(__ftl_threaded, 0)) {
    if (__builtin_ftl_asm(14 | 8 << 8, 0, n, -1L __FTL_ORDER(4)) == 1) __ftl_cb_destroy_object((__ftl_cb*)n);
  } else if (--*n == 0) __ftl_cb_destroy_object((__ftl_cb*)n);
}
template <class T> struct __ftl_cb_ptr {
  static void run(__ftl_cb* b, int op) {
    if (op) delete b;
    else if constexpr (is_array_v<T>) delete[] (remove_extent_t<T>*)b->obj;
    else delete (T*)b->obj;
  }
};
template <class D> struct __ftl_cb_del {
  __ftl_cb h;
  void (*call)(D&, void*);
  D d;
  template <class T> __ftl_cb_del(T* p, D dd) : call(&__ftl_cb_del::template del_as<T>), d(static_cast<D&&>(dd)) {
    h.n = 1;
    h.w = 1;
    h.op = &__ftl_cb_del<D>::run;
    h.obj = (void*)p;
  }
  template <class T> static void del_as(D& d, void* p) {
    if constexpr (is_null_pointer_v<T>) d(nullptr);
    else d((T*)p);
  }
  static void run(__ftl_cb* b, int op) {
    __ftl_cb_del* s = (__ftl_cb_del*)b;
    if (op) delete s;
    else s->call(s->d, b->obj);
  }
};
template <class A, class U> struct __ftl_rebind_of;
template <class A> struct allocator_traits;
template <class D> struct __ftl_cb_dhdr {
  __ftl_cb h;
  void (*fin)(__ftl_cb*, int);
  D d;
  static void run(__ftl_cb* b, int op) { ((__ftl_cb_dhdr*)b)->fin(b, op); }
};
template <class T, class D, class A> struct __ftl_cb_dela : __ftl_cb_dhdr<D> {
  A a;
  __ftl_cb_dela(T* p, D dd, const A& aa)
      : __ftl_cb_dhdr<D>{{1, &__ftl_cb_dhdr<D>::run, (void*)p, 1}, &__ftl_cb_dela::run, static_cast<D&&>(dd)}, a(aa) {}
  static void run(__ftl_cb* b, int op) {
    __ftl_cb_dela* s = (__ftl_cb_dela*)b;
    if (op) {
      typename __ftl_rebind_of<A, __ftl_cb_dela>::type ra(s->a);
      s->~__ftl_cb_dela();
      allocator_traits<decltype(ra)>::__dealloc(ra, s, 1);
    } else if constexpr (is_null_pointer_v<T>) s->d(nullptr);
    else s->d((T*)b->obj);
  }
};
template <class A, class U, class... V> void __ftl_al_make(A& a, U* p, V&&... v) {
  if constexpr (is_array_v<U>) for (unsigned long i = 0; i < extent_v<U>; i++) __ftl_al_make(a, *p + i, v[i]...);
  else {
    typename __ftl_rebind_of<A, remove_cv_t<U>>::type ea(a);
    allocator_traits<decltype(ea)>::construct(ea, (remove_cv_t<U>*)p, static_cast<V&&>(v)...);
  }
}
template <class A, class U> void __ftl_al_destroy(A& a, U* p) {
  if constexpr (is_array_v<U>) for (unsigned long i = extent_v<U>; i-- > 0;) __ftl_al_destroy(a, *p + i);
  else {
    typename __ftl_rebind_of<A, remove_cv_t<U>>::type ea(a);
    allocator_traits<decltype(ea)>::destroy(ea, (remove_cv_t<U>*)p);
  }
}
template <class T, class A, bool Ov> struct __ftl_cb_alloc {
  __ftl_cb h;
  A a;
  alignas(T) unsigned char st[sizeof(T)];
  static void run(__ftl_cb* b, int op) {
    __ftl_cb_alloc* s = (__ftl_cb_alloc*)b;
    if (op) {
      typename __ftl_rebind_of<A, __ftl_cb_alloc>::type ra(s->a);
      s->a.~A();
      allocator_traits<decltype(ra)>::__dealloc(ra, s, 1);
    } else if constexpr (Ov) ((T*)b->obj)->~T();
    else __ftl_al_destroy(s->a, (T*)b->obj);
  }
};
template <class Y> long* __ftl_cb_new(void* q) {
  __ftl_cb* b = new __ftl_cb;
  b->n = 1;
  b->w = 1;
  b->op = &__ftl_cb_ptr<Y>::run;
  b->obj = q;
  return &b->n;
}
template <class Y> long* __ftl_cb_own(void* q) {
  try {
    return __ftl_cb_new<Y>(q);
  } catch (...) {
    if constexpr (is_array_v<Y>) delete[] (remove_extent_t<Y>*)q;
    else delete (Y*)q;
    throw;
  }
}
template <class D, class T> long* __ftl_cb_del_new(T* q, D& d) { return &(new __ftl_cb_del<D>(q, static_cast<D&&>(d)))->h.n; }
template <class D, class T> long* __ftl_cb_del_own(T* q, D& d) {
  try {
    return __ftl_cb_del_new<D>(q, d);
  } catch (...) {
    if constexpr (is_null_pointer_v<T>) d(nullptr);
    else d(q);
    throw;
  }
}
template <class T> struct __ftl_cb_gptr {
  static void run(__ftl_cb* b, int op) {
    if (op) delete b;
    else ::delete (T*)b->obj;
  }
};
template <class S> void __ftl_cb_global(S& s) {
  if (s.__n) ((__ftl_cb*)s.__n)->op = &__ftl_cb_gptr<typename S::element_type>::run;
}
template <class T> class weak_ptr;
template <class Y, class T> concept __ftl_sp_ptr_ok = (is_array_v<T> && is_convertible_v<Y (*)[], remove_extent_t<T> (*)[]>)
                                                      || (!is_array_v<T> && is_convertible_v<Y*, T*>);
template <class U, class T> concept __ftl_sp_compat = is_convertible_v<U*, T*>
    || (is_bounded_array_v<U> && is_unbounded_array_v<T> && is_convertible_v<remove_extent_t<U> (*)[], remove_extent_t<T> (*)[]>);
template <class T>
class shared_ptr {
  using __ftl_lazy_members = void;
  using __ftl_relocatable = void;
 public:
  using element_type = remove_extent_t<T>;
  using weak_type = weak_ptr<T>;
  element_type* __p;
  long* __n;
  shared_ptr() noexcept : __p(nullptr), __n(nullptr) {}
  shared_ptr(decltype(nullptr)) noexcept : __p(nullptr), __n(nullptr) {}
  template <class = void> explicit shared_ptr(element_type* q) requires(!is_array_v<T>) : __p(q), __n(nullptr) {
    __n = __ftl_cb_own<T>((void*)q);
    __adopt();
  }
  template <class Y> requires __ftl_sp_ptr_ok<Y, T> explicit shared_ptr(Y* q) : __p(q), __n(nullptr) {
    __n = __ftl_cb_own<conditional_t<is_array_v<T>, Y[], Y>>((void*)q);
    __adopt(q);
  }
  template <class Y, class D> requires __ftl_sp_ptr_ok<Y, T> shared_ptr(Y* q, D d) : __p(q), __n(nullptr) {
    __n = __ftl_cb_del_own<D>(q, d);
    __adopt(q);
  }
  template <class Y, class D, class A> requires __ftl_sp_ptr_ok<Y, T> shared_ptr(Y* q, D d, A a) : __p(q), __n(nullptr) {
    __own(q, d, a);
    __adopt(q);
  }
  template <class D, class A> shared_ptr(decltype(nullptr), D d, A a) : __p(nullptr), __n(nullptr) { __own((decltype(nullptr)*)nullptr, d, a); }
  template <class Y, class D, class A> void __own(Y* q, D& d, A& a) {
    using B = __ftl_cb_dela<Y, D, A>;
    typename __ftl_rebind_of<A, B>::type ra(a);
    B* b = nullptr;
    try {
      b = allocator_traits<decltype(ra)>::__alloc(ra, 1);
      ::new ((void*)b) B(q, static_cast<D&&>(d), a);
    } catch (...) {
      if (b) allocator_traits<decltype(ra)>::__dealloc(ra, b, 1);
      if constexpr (is_null_pointer_v<Y>) d(nullptr);
      else d(q);
      throw;
    }
    __n = &b->h.n;
  }
  template <class U, class D> requires(!is_same_v<D, default_delete<U>> && __ftl_sp_compat<U, T> && is_convertible_v<typename unique_ptr<U, D>::pointer, element_type*>)
  shared_ptr(unique_ptr<U, D>&& o) : __p(nullptr), __n(nullptr) {
    if (o.__p) {
      auto q = o.__p;
      if constexpr (is_reference_v<D>) {
        reference_wrapper<remove_reference_t<D>> d(o.__d);
        __n = __ftl_cb_del_new<decltype(d)>(q, d);
      } else {
        __n = __ftl_cb_del_new<D>(q, o.__d);
      }
      __p = q;
      o.__p = nullptr;
      __adopt(q);
    }
  }
  template <class D> shared_ptr(decltype(nullptr), D d) : __p(nullptr), __n(nullptr) {
    __n = __ftl_cb_del_own<D>((decltype(nullptr)*)nullptr, d);
  }
  template <class U> shared_ptr(const shared_ptr<U>& o, element_type* q) noexcept : __p(q), __n(o.__n) { if (__n) __ftl_cb_inc(__n); }
  template <class U> shared_ptr(shared_ptr<U>&& o, element_type* q) noexcept : __p(q), __n(o.__n) {
    o.__p = nullptr;
    o.__n = nullptr;
  }
  template <class U> requires __ftl_sp_compat<U, T> explicit shared_ptr(const weak_ptr<U>& w) : __p(w.__p), __n(w.__n) {
    if (!__n || !__ftl_cb_inc_nz(__n)) __ftl_throw_bad_weak_ptr();
  }
  void __adopt() { __adopt(__p); }
  template <class Y> void __adopt(Y* q) {
    if constexpr (requires { __ftl_esft_of(q); }) {
      using X = remove_pointer_t<decltype(__ftl_esft_of(q))>;
      if (q) ((__ftl_esft_base*)(const X*)q)->__link(__n, (void*)(const X*)q);
    }
  }
  shared_ptr(const shared_ptr& o) noexcept : __p(o.__p), __n(o.__n) { if (__n) __ftl_cb_inc(__n); }
  shared_ptr(shared_ptr&& o) noexcept : __p(o.__p), __n(o.__n) {
    o.__p = nullptr;
    o.__n = nullptr;
  }
  template <class U> requires __ftl_sp_compat<U, T>
  shared_ptr(const shared_ptr<U>& o) noexcept : __p(o.__p), __n(o.__n) { if (__n) __ftl_cb_inc(__n); }
  template <class U> requires __ftl_sp_compat<U, T> shared_ptr(shared_ptr<U>&& o) noexcept : __p(o.__p), __n(o.__n) {
    o.__p = nullptr;
    o.__n = nullptr;
  }
  template <class U> requires(!is_array_v<T> && is_convertible_v<U*, element_type*>)
  shared_ptr(unique_ptr<U>&& o) : __p(nullptr), __n(nullptr) {
    if (U* q = o.get()) {
      default_delete<U> d;
      __n = __ftl_cb_del_new<default_delete<U>>(q, d);
      __p = o.release();
      __adopt(q);
    }
  }
  template <class U> requires __ftl_sp_compat<U[], T>
  shared_ptr(unique_ptr<U[]>&& o) : __p(o.__p), __n(nullptr) {
    default_delete<U[]> d;
    if (o.__p) __n = __ftl_cb_del_new<default_delete<U[]>>(o.__p, d), o.__p = nullptr;
  }
  ~shared_ptr() { __release(); }
  void __release() {
    long* n = __n;
    __p = nullptr;
    __n = nullptr;
    if (n) __ftl_cb_release(n);
  }
  shared_ptr& operator=(const shared_ptr& o) noexcept {
    element_type* p = o.__p;
    long* n = o.__n;
    if (__n != n) {
      if (n) __ftl_cb_inc(n);
      long* old = __n;
      __p = p;
      __n = n;
      if (old) __ftl_cb_release(old);
    } else {
      __p = p;
    }
    return *this;
  }
  shared_ptr& operator=(shared_ptr&& o) noexcept {
    if (this != &o) {
      element_type* p = o.__p;
      long* n = o.__n;
      o.__p = nullptr;
      o.__n = nullptr;
      long* old = __n;
      __p = p;
      __n = n;
      if (old) __ftl_cb_release(old);
    }
    return *this;
  }
  template <class U, class D> requires(!is_same_v<D, default_delete<U>> && __ftl_sp_compat<U, T> && is_convertible_v<typename unique_ptr<U, D>::pointer, element_type*>)
  shared_ptr& operator=(unique_ptr<U, D>&& o) {
    shared_ptr t(static_cast<unique_ptr<U, D>&&>(o));
    swap(t);
    return *this;
  }
  template <class U> requires(!is_array_v<T> && is_convertible_v<U*, element_type*>)
  shared_ptr& operator=(unique_ptr<U>&& o) {
    shared_ptr t(static_cast<unique_ptr<U>&&>(o));
    swap(t);
    return *this;
  }
  element_type* operator->() const { return __p; }
  template <class E = element_type> requires(!is_void_v<E> && !is_array_v<T>) E& operator*() const { return *__p; }
  template <class E = element_type> requires is_array_v<T> E& operator[](long i) const { return __p[i]; }
  element_type* get() const { return __p; }
  long use_count() const { return __n ? (long)__builtin_ftl_asm(11 | 8 << 8, 0, __n __FTL_ORDER(0)) : 0; }
  bool unique() const { return use_count() == 1; }
  void reset() { __release(); }
  template <class Y> requires __ftl_sp_ptr_ok<Y, T> void reset(Y* q) {
    shared_ptr t(q);
    swap(t);
  }
  template <class Y, class D> requires __ftl_sp_ptr_ok<Y, T> void reset(Y* q, D d) {
    shared_ptr t(q, d);
    swap(t);
  }
  template <class Y, class D, class A> requires __ftl_sp_ptr_ok<Y, T> void reset(Y* q, D d, A a) {
    shared_ptr t(q, d, a);
    swap(t);
  }
  void swap(shared_ptr& o) {
    element_type* p = __p;
    long* n = __n;
    __p = o.__p;
    __n = o.__n;
    o.__p = p;
    o.__n = n;
  }
  template <class U> bool owner_before(const shared_ptr<U>& o) const { return __n < o.__n; }
  template <class U> bool owner_before(const weak_ptr<U>& o) const { return __n < o.__n; }
  explicit operator bool() const { return __p != nullptr; }
  bool operator==(const shared_ptr& o) const { return __p == o.__p; }
  bool operator!=(const shared_ptr& o) const { return __p != o.__p; }
};
template <class T> struct __ftl_make_sh { using single = shared_ptr<T>; };
template <class T> struct __ftl_make_sh<T[]> { using unbounded = shared_ptr<T[]>; using elem = T; };
template <class T, unsigned long N> struct __ftl_make_sh<T[N]> { using bounded = shared_ptr<T[N]>; using elem = T; };
template <class T> struct __ftl_cb_one {
  __ftl_cb h;
  __ftl_cb_one() {}
  alignas(T) unsigned char st[sizeof(T)];
  static void run(__ftl_cb* b, int op) {
    if (op) ::operator delete((void*)b);
    else ((T*)b->obj)->~T();
  }
};
struct __ftl_cb_one_guard {
  void* b;
  ~__ftl_cb_one_guard() {
    if (b) ::operator delete(b);
  }
};
template <class T, bool Ov, class... A> shared_ptr<T> __ftl_make_shared1(A&&... a) {
  if constexpr (alignof(T) > 16) {
    shared_ptr<T> r;
    if constexpr (Ov) r = shared_ptr<T>(::new T);
    else r = shared_ptr<T>(::new T(static_cast<A&&>(a)...));
    __ftl_cb_global(r);
    return r;
  } else {
    using B = __ftl_cb_one<T>;
    B* b = ::new B();
    __ftl_cb_one_guard g{b};
    T* p;
    if constexpr (Ov) p = ::new ((void*)b->st) T;
    else p = ::new ((void*)b->st) T(static_cast<A&&>(a)...);
    g.b = nullptr;
    b->h.n = 1, b->h.w = 1, b->h.op = &B::run, b->h.obj = (void*)p;
    shared_ptr<T> r;
    r.__p = p;
    r.__n = &b->h.n;
    r.__adopt();
    return r;
  }
}
template <class T, class... A> typename __ftl_make_sh<T>::single make_shared(A&&... a) noexcept(false) {
  return __ftl_make_shared1<T, false>(static_cast<A&&>(a)...);
}
template <class T> typename __ftl_make_sh<T>::single make_shared_for_overwrite() noexcept(false) {
  return __ftl_make_shared1<T, true>();
}
template <class U> struct __ftl_sh_arr_del {
  unsigned long n;
  template <class P> void operator()(P* q) const {
    for (unsigned long i = n; i--;) ((U*)q)[i].~U();
    allocator<U>().deallocate((U*)q, n);
  }
};
template <class T, class E = typename __ftl_make_sh<T>::elem> shared_ptr<T> __ftl_make_shared_arr(unsigned long n, const type_identity_t<E>* v) {
  using U = remove_all_extents_t<E>;
  if (n > 0x7fffffffffffffffUL / sizeof(E)) throw bad_array_new_length();
  unsigned long m = sizeof(E) / sizeof(U), cnt = n * m, i = 0;
  if constexpr (is_trivial_v<U>) {
    E* p = ::new E[n]();
    if (v) for (; i < cnt; i++) ((U*)p)[i] = ((const U*)v)[i % m];
    return shared_ptr<T>(p);
  } else {
    U* p = allocator<U>().allocate(cnt);
    try {
      for (; i < cnt; i++) v ? (void)::new ((void*)(p + i)) U(((const U*)v)[i % m]) : (void)::new ((void*)(p + i)) U();
    } catch (...) {
      for (unsigned long j = 0; j < i; j++) p[j].~U();
      allocator<U>().deallocate(p, cnt);
      throw;
    }
    return shared_ptr<T>((E*)p, __ftl_sh_arr_del<U>{cnt});
  }
}
template <class T> typename __ftl_make_sh<T>::unbounded make_shared(unsigned long n) noexcept(false) {
  return __ftl_make_shared_arr<T>(n, nullptr);
}
template <class T> typename __ftl_make_sh<T>::unbounded make_shared(unsigned long n, const typename __ftl_make_sh<T>::elem& v) noexcept(false) {
  return __ftl_make_shared_arr<T>(n, &v);
}
template <class T> typename __ftl_make_sh<T>::unbounded make_shared_for_overwrite(unsigned long n) noexcept(false) {
  return shared_ptr<T>(::new typename __ftl_make_sh<T>::elem[n]);
}
template <class T> typename __ftl_make_sh<T>::bounded make_shared() noexcept(false) {
  return __ftl_make_shared_arr<T>(extent_v<T>, nullptr);
}
template <class T> typename __ftl_make_sh<T>::bounded make_shared(const typename __ftl_make_sh<T>::elem& v) noexcept(false) {
  return __ftl_make_shared_arr<T>(extent_v<T>, &v);
}
template <class T> typename __ftl_make_sh<T>::bounded make_shared_for_overwrite() noexcept(false) {
  return shared_ptr<T>(::new typename __ftl_make_sh<T>::elem[extent_v<T>]);
}
template <class T> unsigned long __ftl_hash(const shared_ptr<T>& p) { return hash<typename shared_ptr<T>::element_type*>()(p.get()); }
template <class T, class D, class P = typename unique_ptr<T, D>::pointer> requires is_invocable_v<hash<P>, const P&>
unsigned long __ftl_hash(const unique_ptr<T, D>& p) noexcept(noexcept(hash<P>()(p.get()))) {
  return hash<P>()(p.get());
}
template <class T, class U> bool operator==(const shared_ptr<T>& a, const shared_ptr<U>& b) {
  return a.get() == b.get();
}
template <class T, class U> bool operator<(const shared_ptr<T>& a, const shared_ptr<U>& b) {
  return (const void*)a.get() < (const void*)b.get();
}
template <class T, class U> strong_ordering operator<=>(const shared_ptr<T>& a, const shared_ptr<U>& b) {
  return compare_three_way()(a.get(), b.get());
}
template <class T> bool operator==(const shared_ptr<T>& a, decltype(nullptr)) { return !a.get(); }
template <class T> bool operator<(const shared_ptr<T>& a, decltype(nullptr)) {
  return a.get() < (typename shared_ptr<T>::element_type*)nullptr;
}
template <class T> bool operator<(decltype(nullptr), const shared_ptr<T>& a) {
  return (typename shared_ptr<T>::element_type*)nullptr < a.get();
}
template <class T> strong_ordering operator<=>(const shared_ptr<T>& a, decltype(nullptr)) {
  return compare_three_way()(a.get(), (typename shared_ptr<T>::element_type*)nullptr);
}
template <class T> void swap(shared_ptr<T>& a, shared_ptr<T>& b) { a.swap(b); }
template <class C, class Tr, class T>
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const shared_ptr<T>& p) { return os << p.get(); }
template <class C, class Tr, class P>
requires(__ftl_is_uptr<P> && requires(basic_ostream<C, Tr>& os, const P& p) { os << p.get(); })
basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const P& p) { return os << p.get(); }
template <class CD, class T> CD* get_deleter(const shared_ptr<T>& p) {
  using D = remove_cv_t<CD>;
  if (!p.__n) return nullptr;
  __ftl_cb* b = (__ftl_cb*)p.__n;
  if (b->op == &__ftl_cb_del<D>::run) return &((__ftl_cb_del<D>*)b)->d;
  if (b->op == &__ftl_cb_dhdr<D>::run) return &((__ftl_cb_dhdr<D>*)b)->d;
  return nullptr;
}
template <class T, bool Ov, class Al, class... Args> shared_ptr<T> __ftl_alloc_shared1(const Al& al, Args&&... args) {
  using B = __ftl_cb_alloc<T, Al, Ov>;
  typename __ftl_rebind_of<Al, B>::type ra(al);
  B* b = allocator_traits<decltype(ra)>::__alloc(ra, 1);
  ::new ((void*)&b->a) Al(al);
  b->h.n = 1;
  b->h.w = 1;
  b->h.op = &B::run;
  T* p;
  try {
    if constexpr (Ov) p = ::new ((void*)b->st) T;
    else __ftl_al_make(b->a, p = (T*)b->st, static_cast<Args&&>(args)...);
  } catch (...) {
    B::run(&b->h, 1);
    throw;
  }
  b->h.obj = (void*)p;
  shared_ptr<T> r;
  r.__p = p;
  r.__n = &b->h.n;
  r.__adopt();
  return r;
}
template <class U, class A, bool Ov> struct __ftl_cb_allocn {
  __ftl_cb h;
  A a;
  long k, n;
  alignas(U) unsigned char st[sizeof(U)];
  static void run(__ftl_cb* b, int op) {
    __ftl_cb_allocn* s = (__ftl_cb_allocn*)b;
    if (op) {
      typename __ftl_rebind_of<A, __ftl_cb_allocn>::type ra(s->a);
      long k = s->k;
      s->a.~A();
      allocator_traits<decltype(ra)>::__dealloc(ra, s, k);
    } else {
      for (long i = s->n; i-- > 0;)
        if constexpr (Ov) std::destroy_at((U*)s->st + i);
        else __ftl_al_destroy(s->a, (U*)s->st + i);
    }
  }
};
template <class T, bool Ov, class Al, class... V> shared_ptr<T> __ftl_alloc_shared_arr(const Al& al, long n, const V&... v) {
  using U = remove_extent_t<T>;
  if ((unsigned long)n > 0x7fffffffffffffffUL / sizeof(U)) throw bad_array_new_length();
  using B = __ftl_cb_allocn<U, Al, Ov>;
  typename __ftl_rebind_of<Al, B>::type ra(al);
  long k = 1 + (n > 1 ? ((unsigned long)(n - 1) * sizeof(U) + sizeof(B) - 1) / sizeof(B) : 0);
  B* b = allocator_traits<decltype(ra)>::__alloc(ra, k);
  ::new ((void*)&b->a) Al(al);
  b->h.n = 1;
  b->h.w = 1;
  b->h.op = &B::run;
  b->k = k;
  b->n = 0;
  U* p = (U*)b->st;
  try {
    for (; b->n < n; ++b->n)
      if constexpr (Ov) ::new ((void*)(p + b->n)) U;
      else __ftl_al_make(b->a, p + b->n, v...);
  } catch (...) {
    B::run(&b->h, 0);
    B::run(&b->h, 1);
    throw;
  }
  b->h.obj = (void*)p;
  shared_ptr<T> r;
  r.__p = p;
  r.__n = &b->h.n;
  r.__adopt();
  return r;
}
template <class T, class Al, class... Args> requires(!is_array_v<T>)
shared_ptr<T> allocate_shared(const Al& al, Args&&... args) { return __ftl_alloc_shared1<T, false>(al, static_cast<Args&&>(args)...); }
template <class T, class Al> requires is_unbounded_array_v<T>
shared_ptr<T> allocate_shared(const Al& al, size_t n) { return __ftl_alloc_shared_arr<T, false>(al, (long)n); }
template <class T, class Al> requires is_unbounded_array_v<T>
shared_ptr<T> allocate_shared(const Al& al, size_t n, const remove_extent_t<T>& v) { return __ftl_alloc_shared_arr<T, false>(al, (long)n, v); }
template <class T, class Al> requires is_bounded_array_v<T>
shared_ptr<T> allocate_shared(const Al& al) { return __ftl_alloc_shared_arr<T, false>(al, (long)extent_v<T>); }
template <class T, class Al> requires is_bounded_array_v<T>
shared_ptr<T> allocate_shared(const Al& al, const remove_extent_t<T>& v) { return __ftl_alloc_shared_arr<T, false>(al, (long)extent_v<T>, v); }
template <class T, class Al> requires(!is_unbounded_array_v<T>) shared_ptr<T> allocate_shared_for_overwrite(const Al& al) {
  if constexpr (is_array_v<T>) return __ftl_alloc_shared_arr<T, true>(al, (long)extent_v<T>);
  else return __ftl_alloc_shared1<T, true>(al);
}
template <class T, class Al> requires is_unbounded_array_v<T>
shared_ptr<T> allocate_shared_for_overwrite(const Al& al, size_t n) { return __ftl_alloc_shared_arr<T, true>(al, (long)n); }
template <class T, class U> shared_ptr<T> static_pointer_cast(const shared_ptr<U>& o) {
  shared_ptr<T> r;
  r.__p = (typename shared_ptr<T>::element_type*)o.__p;
  r.__n = o.__n;
  if (r.__n) __ftl_cb_inc(r.__n);
  return r;
}
template <class T, class U> shared_ptr<T> dynamic_pointer_cast(const shared_ptr<U>& o) {
  shared_ptr<T> r;
  auto* q = dynamic_cast<typename shared_ptr<T>::element_type*>(o.__p);
  if (q) {
    r.__p = q;
    r.__n = o.__n;
    if (r.__n) __ftl_cb_inc(r.__n);
  }
  return r;
}
template <class T, class U> shared_ptr<T> const_pointer_cast(const shared_ptr<U>& o) { return static_pointer_cast<T>(o); }
template <class T, class U> shared_ptr<T> reinterpret_pointer_cast(const shared_ptr<U>& o) {
  return shared_ptr<T>(o, reinterpret_cast<typename shared_ptr<T>::element_type*>(o.get()));
}
template <class T, class U> shared_ptr<T> static_pointer_cast(shared_ptr<U>&& o) {
  shared_ptr<T> r;
  r.__p = (typename shared_ptr<T>::element_type*)o.__p;
  r.__n = o.__n;
  o.__p = nullptr;
  o.__n = nullptr;
  return r;
}
template <class T, class U> shared_ptr<T> dynamic_pointer_cast(shared_ptr<U>&& o) {
  shared_ptr<T> r;
  if (auto* q = dynamic_cast<typename shared_ptr<T>::element_type*>(o.__p)) {
    r.__p = q;
    r.__n = o.__n;
    o.__p = nullptr;
    o.__n = nullptr;
  }
  return r;
}
template <class T, class U> shared_ptr<T> const_pointer_cast(shared_ptr<U>&& o) {
  return static_pointer_cast<T>(static_cast<shared_ptr<U>&&>(o));
}
template <class T, class U> shared_ptr<T> reinterpret_pointer_cast(shared_ptr<U>&& o) {
  return shared_ptr<T>(static_cast<shared_ptr<U>&&>(o), reinterpret_cast<typename shared_ptr<T>::element_type*>(o.get()));
}

template <class O> void uninitialized_default_construct(O first, O last) {
  O s = first;
  try {
    for (; first != last; ++first) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>;
  } catch (...) {
    __ftl_undo(s, first);
    throw;
  }
}
template <class O, class N> O uninitialized_default_construct_n(O first, N n) {
  O s = first;
  try {
    for (; n > 0; ++first, (void)--n) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>;
  } catch (...) {
    __ftl_undo(s, first);
    throw;
  }
  return first;
}
template <class O> void uninitialized_value_construct(O first, O last) {
  O s = first;
  try {
    for (; first != last; ++first) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>();
  } catch (...) {
    __ftl_undo(s, first);
    throw;
  }
}
template <class O, class N> O uninitialized_value_construct_n(O first, N n) {
  O s = first;
  try {
    for (; n > 0; ++first, (void)--n) ::new ((void*)&*first) remove_cvref_t<decltype(*first)>();
  } catch (...) {
    __ftl_undo(s, first);
    throw;
  }
  return first;
}
template <class I, class N, class O> pair<I, O> uninitialized_move_n(I first, N n, O out) {
  O s = out;
  try {
    for (; n > 0; ++first, (void)++out, (void)--n) ::new ((void*)&*out) remove_cvref_t<decltype(*out)>(static_cast<remove_cvref_t<decltype(*first)>&&>(*first));
  } catch (...) {
    __ftl_undo(s, out);
    throw;
  }
  return pair<I, O>(first, out);
}
inline void* align(unsigned long alignment, unsigned long size, void*& ptr, unsigned long& space) noexcept {
  unsigned long p = (unsigned long)ptr, a = (p + alignment - 1) & ~(alignment - 1), d = a - p;
  if (space < size || d > space - size) return nullptr;
  space -= d;
  return ptr = (void*)a;
}
template <unsigned long N, class T> constexpr T* assume_aligned(T* p) { return p; }
#define __FTL_SLA(CV)                                                                                             \
  template <class T> CV T* start_lifetime_as(CV void* p) noexcept { return __builtin_ftl_asm(10), (CV T*)p; } \
  template <class T> CV T* start_lifetime_as_array(CV void* p, unsigned long) noexcept {                      \
    return __builtin_ftl_asm(10), (CV T*)p;                                                                   \
  }
__FTL_SLA() __FTL_SLA(const) __FTL_SLA(volatile) __FTL_SLA(const volatile)
#undef __FTL_SLA
template <class S, class P> struct __ftl_pointer_of_or { using type = P; };
template <class S, class P> requires is_pointer_v<S> struct __ftl_pointer_of_or<S, P> { using type = S; };
template <class S, class P> requires requires { typename S::element_type; } && (!requires { typename S::pointer; })
struct __ftl_pointer_of_or<S, P> { using type = typename S::element_type*; };
template <class S, class P> requires requires { typename S::pointer; } struct __ftl_pointer_of_or<S, P> { using type = typename S::pointer; };
template <class S, class P, class... X> void __ftl_ptr_store(S& s, P p, X&&... x) {
  using SP = typename __ftl_pointer_of_or<S, P>::type;
  if constexpr (is_pointer_v<S>) s = static_cast<SP>(p);
  else if constexpr (requires { s.reset(static_cast<SP>(p), static_cast<X&&>(x)...); }) s.reset(static_cast<SP>(p), static_cast<X&&>(x)...);
  else s = S(static_cast<SP>(p), static_cast<X&&>(x)...);
}
template <class... A> struct __ftl_ptr_args {
  template <class S, class P, class... D> void store(S& s, P p, D&&... d) { __ftl_ptr_store(s, p, static_cast<D&&>(d)...); }
};
template <class A, class... R> struct __ftl_ptr_args<A, R...> {
  A a;
  __ftl_ptr_args<R...> r;
  __ftl_ptr_args(A x, R... y) : a(static_cast<A&&>(x)), r(static_cast<R&&>(y)...) {}
  template <class S, class P, class... D> void store(S& s, P p, D&&... d) { r.store(s, p, static_cast<D&&>(d)..., static_cast<A&&>(a)); }
};
template <class S, class P, class... A> class out_ptr_t {
  S& __s;
  mutable P __p = P();
  __ftl_ptr_args<A...> __a;
 public:
  explicit out_ptr_t(S& s, A... a) : __s(s), __a(static_cast<A&&>(a)...) {
    if constexpr (requires { s.reset(); }) s.reset();
    else if constexpr (is_constructible_v<S>) s = S();
  }
  out_ptr_t(const out_ptr_t&) = delete;
  ~out_ptr_t() {
    if (__p) __a.store(__s, __p);
  }
  operator P*() const noexcept { return &__p; }
  operator void**() const noexcept requires(!is_same_v<P, void*>) { return (void**)&__p; }
};
template <class S, class P, class... A> class inout_ptr_t {
  S& __s;
  mutable P __p;
  __ftl_ptr_args<A...> __a;
  static P __take(S& s) {
    if constexpr (is_pointer_v<S>) return (P)s;
    else {
      P q = (P)s.get();
      s.release();
      return q;
    }
  }
 public:
  explicit inout_ptr_t(S& s, A... a) : __s(s), __p(__take(s)), __a(static_cast<A&&>(a)...) {}
  inout_ptr_t(const inout_ptr_t&) = delete;
  ~inout_ptr_t() {
    if (is_pointer_v<S> || __p) __a.store(__s, __p);
  }
  operator P*() const noexcept { return &__p; }
  operator void**() const noexcept requires(!is_same_v<P, void*>) { return (void**)&__p; }
};
template <class P = void, class S, class... A> auto out_ptr(S& s, A&&... a) {
  using Q = conditional_t<is_void_v<P>, typename __ftl_pointer_of_or<S, P>::type, P>;
  return out_ptr_t<S, Q, A&&...>(s, static_cast<A&&>(a)...);
}
template <class P = void, class S, class... A> auto inout_ptr(S& s, A&&... a) {
  using Q = conditional_t<is_void_v<P>, typename __ftl_pointer_of_or<S, P>::type, P>;
  return inout_ptr_t<S, Q, A&&...>(s, static_cast<A&&>(a)...);
}
