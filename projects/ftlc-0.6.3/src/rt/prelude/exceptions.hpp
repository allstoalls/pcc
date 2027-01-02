// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section memory
template <class T>
class weak_ptr {
  using __ftl_relocatable = void;
 public:
  using element_type = remove_extent_t<T>;
  element_type* __p = nullptr;
  long* __n = nullptr;
  weak_ptr() noexcept {}
  weak_ptr(const weak_ptr& o) noexcept : __p(o.__p), __n(o.__n) { __inc(); }
  weak_ptr(weak_ptr&& o) noexcept : __p(o.__p), __n(o.__n) {
    o.__p = nullptr;
    o.__n = nullptr;
  }
  template <class U> requires __ftl_sp_compat<U, T> weak_ptr(const weak_ptr<U>& o) noexcept : __p(o.__p), __n(o.__n) { __inc(); }
  template <class U> requires __ftl_sp_compat<U, T> weak_ptr(weak_ptr<U>&& o) noexcept : __p(o.__p), __n(o.__n) { o.__p = nullptr, o.__n = nullptr; }
  template <class U> requires __ftl_sp_compat<U, T> weak_ptr(const shared_ptr<U>& s) noexcept : __p(s.__p), __n(s.__n) { __inc(); }
  ~weak_ptr() { __dec(); }
  void __inc() {
    if (__n) __ftl_cb_inc(&((__ftl_cb*)__n)->w);
  }
  void __dec() {
    if (__n) __ftl_cb_weak_release(__n);
  }
  weak_ptr& operator=(const weak_ptr& o) noexcept {
    element_type* p = o.__p;
    long* n = o.__n;
    if (n) __ftl_cb_inc(&((__ftl_cb*)n)->w);
    __dec();
    __p = p;
    __n = n;
    return *this;
  }
  weak_ptr& operator=(weak_ptr&& o) noexcept {
    if (this != &o) {
      element_type* p = o.__p;
      long* n = o.__n;
      o.__p = nullptr;
      o.__n = nullptr;
      __dec();
      __p = p;
      __n = n;
    }
    return *this;
  }
  template <class U> weak_ptr& operator=(const shared_ptr<U>& s) noexcept {
    element_type* p = s.__p;
    long* n = s.__n;
    if (n) __ftl_cb_inc(&((__ftl_cb*)n)->w);
    __dec();
    __p = p;
    __n = n;
    return *this;
  }
  bool expired() const { return !__n || __builtin_ftl_asm(11 | 8 << 8, 0, __n) == 0; }
  void reset() {
    __dec();
    __p = nullptr;
    __n = nullptr;
  }
  void swap(weak_ptr& o) {
    element_type* p = __p;
    long* n = __n;
    __p = o.__p;
    __n = o.__n;
    o.__p = p;
    o.__n = n;
  }
  long use_count() const { return __n ? (long)__builtin_ftl_asm(11 | 8 << 8, 0, __n) : 0; }
  shared_ptr<T> lock() const {
    shared_ptr<T> r;
    if (__n && __ftl_cb_inc_nz(__n)) {
      r.__p = __p;
      r.__n = __n;
    }
    return r;
  }
  template <class U> bool owner_before(const shared_ptr<U>& o) const { return __n < o.__n; }
  template <class U> bool owner_before(const weak_ptr<U>& o) const { return __n < o.__n; }
};
template <class T = void> struct owner_less {
  template <class A, class B> bool operator()(const A& a, const B& b) const { return a.owner_before(b); }
};
template <> struct owner_less<void> {
  using is_transparent = void;
  template <class A, class B> bool operator()(const A& a, const B& b) const { return a.owner_before(b); }
};
template <class T> weak_ptr(shared_ptr<T>) -> weak_ptr<T>;
template <class T> shared_ptr(weak_ptr<T>) -> shared_ptr<T>;
template <class T, class D> shared_ptr(unique_ptr<T, D>) -> shared_ptr<T>;
template <class T>
class enable_shared_from_this : public __ftl_esft_base {
 public:
  shared_ptr<T> shared_from_this() {
    if (!__owner_cb || !__ftl_cb_inc_nz(__owner_cb)) __ftl_throw_bad_weak_ptr();
    shared_ptr<T> r;
    r.__p = (T*)__owner_obj;
    r.__n = __owner_cb;
    return r;
  }
  shared_ptr<const T> shared_from_this() const {
    if (!__owner_cb || !__ftl_cb_inc_nz(__owner_cb)) __ftl_throw_bad_weak_ptr();
    shared_ptr<const T> r;
    r.__p = (const T*)__owner_obj;
    r.__n = __owner_cb;
    return r;
  }
  weak_ptr<T> weak_from_this() noexcept {
    weak_ptr<T> w;
    if (__owner_cb) {
      w.__p = (T*)__owner_obj;
      w.__n = __owner_cb;
      w.__inc();
    }
    return w;
  }
  weak_ptr<const T> weak_from_this() const noexcept { return const_cast<enable_shared_from_this*>(this)->weak_from_this(); }
 protected:
  constexpr enable_shared_from_this() noexcept {}
  enable_shared_from_this(const enable_shared_from_this&) noexcept {}
  enable_shared_from_this& operator=(const enable_shared_from_this&) noexcept { return *this; }
  ~enable_shared_from_this() noexcept {}
};
//@section *
template <class T> void __ftl_destroy_nx(T* p, long n) noexcept;
template <class T> void __ftl_vec_erase_mv(T* d, long size, long at, long n) {
  for (long k = at; n && k + n < size; k++) d[k] = static_cast<T&&>(d[k + n]);
  __ftl_destroy_nx(d + size - n, n);
}
//@cuda
//@else
struct __ftl_vraw {
  char* p;
  long n, cap;
};
//@end-cuda
template <class T, class X, class F = void*> T* __ftl_vec_insert_obs(void* vp, long at, X* val, F make = nullptr) {
  constexpr bool rv = !is_const_v<X>;
//@cuda
  __ftl_vec* v = (__ftl_vec*)vp;
//@else
  __ftl_vraw* v = (__ftl_vraw*)vp;
//@end-cuda
  T* d = (T*)v->p;
  long n = v->n;
  if (n < v->cap) {
    if (at == n) {
      if constexpr (rv) new (d + n) T(static_cast<T&&>(*val));
      else new (d + n) T(*val);
      v->n = n + 1;
      return d + at;
    }
    if constexpr (rv) {
      new (d + n) T(static_cast<T&&>(d[n - 1]));
      v->n = n + 1;
      for (long k = n - 1; k > at; k--) d[k] = static_cast<T&&>(d[k - 1]);
      d[at] = static_cast<T&&>(*val);
    } else {
      T tmp(*val);
      new (d + n) T(static_cast<T&&>(d[n - 1]));
      v->n = n + 1;
      for (long k = n - 1; k > at; k--) d[k] = static_cast<T&&>(d[k - 1]);
      d[at] = static_cast<T&&>(tmp);
    }
    return d + at;
  }
  long nc = n ? 2 * n : 1;
  T* nb = (T*)(alignof(T) > 16 ? __ftl_alloc_aligned(alignof(T), nc * sizeof(T)) : __ftl_alloc_raw(nc * sizeof(T)));
  if constexpr (!is_same_v<F, void*>) {
    try {
      make(nb + at);
    } catch (...) {
      ::free(nb);
      throw;
    }
  } else if constexpr (rv ? is_nothrow_move_constructible_v<T> : is_nothrow_copy_constructible_v<T>) {
    if constexpr (rv) new (nb + at) T(static_cast<T&&>(*val));
    else new (nb + at) T(*val);
  } else {
    try {
      if constexpr (rv) new (nb + at) T(static_cast<T&&>(*val));
      else new (nb + at) T(*val);
    } catch (...) {
      ::free(nb);
      throw;
    }
  }
  if constexpr (is_nothrow_move_constructible_v<T> || !is_copy_constructible_v<T>) {
    for (long k = 0; k < at; k++) {
      new (nb + k) T(static_cast<T&&>(d[k]));
      d[k].~T();
    }
    for (long k = at; k < n; k++) {
      new (nb + k + 1) T(static_cast<T&&>(d[k]));
      d[k].~T();
    }
  } else {
    long k = 0;
    try {
      for (; k < n; k++) new (nb + (k < at ? k : k + 1)) T(static_cast<const T&>(d[k]));
    } catch (...) {
      for (long j = 0; j < k; j++) nb[j < at ? j : j + 1].~T();
      nb[at].~T();
      ::free(nb);
      throw;
    }
    for (long k = 0; k < n; k++) d[k].~T();
  }
  ::free(d);
  v->p = (char*)nb;
  v->n = n + 1;
  v->cap = nc;
  return nb + at;
}
[[ftl::hooks(lib_vec_reloc_copy = __ftl_vec_reloc_copy)]];
template <class T> void __ftl_vec_reloc_copy(T* d, T* s, long n, T* x) {
  long i = 0;
  try {
    for (; i < n; i++)
      if constexpr (is_copy_constructible_v<T>) new (d + i) T(static_cast<const T&>(s[i]));
      else new (d + i) T(static_cast<T&&>(s[i]));
  } catch (...) {
    for (long j = 0; j < i; j++) d[j].~T();
    x->~T();
    ::free(d);
    throw;
  }
  for (long k = 0; k < n; k++) s[k].~T();
}
template <class V, class X> void __ftl_vec_put(V& v, X&& x) {
  using E = remove_cvref_t<decltype(v[0])>;
//@cuda
  __ftl_vec* r = (__ftl_vec*)(void*)&v;
//@else
  __ftl_vraw* r = (__ftl_vraw*)(void*)&v;
//@end-cuda
  ::new ((void*)((E*)r->p + r->n)) E(static_cast<X&&>(x));
  r->n++;
}
template <bool End = false, class V, class It> void __ftl_insert_k(V& v, long at, long k, It src) {
  long old = v.size(), tail = old - at;
  if constexpr (is_scalar_v<typename V::value_type>)
    if (End || !tail || (long)v.capacity() < old + k) {
      using E = typename V::value_type;
      constexpr bool ok = is_constructible_v<E, decltype(src[0])>;
      constexpr bool drops = is_pointer_v<E> && is_convertible_v<decltype(src[0]), const volatile remove_pointer_t<E>*>;
      static_assert(ok || !drops, "invalid conversion of the range's element to the vector's pointer element type (it drops a qualifier)");
      static_assert(ok || drops, "invalid conversion of the range's element to the vector's element type (no direct-initialization of the element from it)");
      auto put = [&](V& o) {
//@cuda
        __ftl_vec* r = (__ftl_vec*)(void*)&o;
//@else
        __ftl_vraw* r = (__ftl_vraw*)(void*)&o;
//@end-cuda
        E* d = (E*)r->p + r->n;
        for (long i = 0; i < k; i++) d[i] = static_cast<E>(src[i]);
        r->n += k;
      };
      if ((long)v.capacity() >= old + k) return put(v);
      V nv;
      nv.reserve(old + (old > k ? old : k));
      if (at) __ftl_vec_insert_copy((char*)&nv, 0, (const char*)v.data(), at, (long)sizeof(E));
      put(nv);
      if (tail) __ftl_vec_insert_copy((char*)&nv, at + k, (const char*)(v.data() + at), tail, (long)sizeof(E));
      v.swap(nv);
      return;
    }
  if ((long)v.capacity() >= old + k) {
    if (tail > k) {
      for (long i = old - k; i < old; i++) __ftl_vec_put(v, std::move(v[i]));
      if constexpr (!End) for (long i = old - k - 1; i >= at; i--) v[i + k] = std::move(v[i]);
      if constexpr (!End) for (long i = 0; i < k; i++) v[at + i] = src[i];
    } else {
      try {
        for (long i = tail; i < k; i++) __ftl_vec_put(v, src[i]);
        for (long i = at; i < old; i++) __ftl_vec_put(v, std::move(v[i]));
      } catch (...) {
        while ((long)v.size() > old) v.pop_back();
        throw;
      }
      if constexpr (!End) for (long i = 0; i < tail; i++) v[at + i] = src[i];
    }
    return;
  }
  V nv;
  nv.reserve(old + (old > k ? old : k));
  using E = remove_cvref_t<decltype(v[0])>;
  constexpr bool mv = is_nothrow_move_constructible_v<E> || !is_copy_constructible_v<E>;
  for (long i = 0; i < at; i++)
    if constexpr (mv) __ftl_vec_put(nv, std::move(v[i]));
    else __ftl_vec_put(nv, static_cast<const E&>(v[i]));
  for (long i = 0; i < k; i++) __ftl_vec_put(nv, src[i]);
  for (long i = at; i < old; i++)
    if constexpr (mv) __ftl_vec_put(nv, std::move(v[i]));
    else __ftl_vec_put(nv, static_cast<const E&>(v[i]));
  v.swap(nv);
}
template <class V, class T> void __ftl_insert_n(V& v, long at, long n, const T& x) {
  if (n <= 0) return;
  using E = typename V::value_type;
  struct Rep {
    const E* e;
    const E& operator[](long) const { return *e; }
  };
  E c(x);
  if constexpr ((is_arithmetic_v<E> && !is_same_v<E, bool>) || is_pointer_v<E>) {
    long need = (long)v.size() + n;
    if (need > (long)v.capacity()) __ftl_alloc_guard(need, (long)sizeof(E));
    E* p = (E*)__ftl_vec_insert_gap((__ftl_vec*)&v, at, n, (long)sizeof(E));
    for (long i = 0; i < n; i++) p[i] = c;
    return;
  }
  __ftl_insert_k(v, at, n, Rep{&c});
}
template <class It> struct __ftl_fwd_at {
  It f, cur;
  long ci = 0;
  decltype(auto) operator[](long i) {
    if (i < ci) cur = f, ci = 0;
    for (; ci < i; ++ci) ++cur;
    return *cur;
  }
};
template <class T> struct __ftl_mv_ptr {
  T* p;
  T&& operator[](long i) const { return static_cast<T&&>(p[i]); }
};
template <bool End = false, class V, class It> void __ftl_insert_range(V& v, long at, It f, It l) {
  if constexpr (requires { l - f; } && !__builtin_ftl_lvalue(*declval<It&>())) {
    long k = l - f;
    if (k > 0) __ftl_insert_k<End>(v, at, k, __ftl_fwd_at<It>{f, f});
    return;
  } else if constexpr (requires { l - f; v.data(); } && __ftl_fwd17<It>()) {
    long old = v.size(), k = l - f;
    if (k <= 0) return;
    const void* src = &*f;
    if (!(src >= (const void*)v.data() && src < (const void*)(v.data() + old))) {
      using T = remove_cvref_t<decltype(*v.data())>;
      using E = remove_cvref_t<decltype(*f)>;
      if constexpr (__ftl_direct_v<It> && is_trivially_copyable_v<T>
                    && (is_same_v<E, T> || (is_integral_v<E> && is_integral_v<T> && sizeof(E) == sizeof(T) && !is_same_v<T, bool>))) {
        __ftl_vec_insert_copy((char*)&v, at, (const char*)src, k, (long)sizeof(T));
        return;
      }
      if constexpr (requires { f[0L]; }) __ftl_insert_k<End>(v, at, k, f);
      else __ftl_insert_k<End>(v, at, k, __ftl_fwd_at<It>{f, f});
      return;
    }
  }
  if constexpr (!requires { l - f; } && __ftl_fwd17<It>()) {
    long k = 0;
    for (It i = f; i != l; ++i) ++k;
    if (k) __ftl_insert_k<End>(v, at, k, __ftl_fwd_at<It>{f, f});
    return;
  }
  V tmp;
  for (; f != l; ++f) tmp.emplace_back(*f);
  long k = tmp.size();
  if (!k) return;
  using T = remove_reference_t<decltype(*tmp.data())>;
  constexpr bool safe_move = is_nothrow_move_constructible_v<T> && (End || is_nothrow_move_assignable_v<T>);
  if constexpr (is_scalar_v<T> || (!safe_move && is_copy_constructible_v<T>)) __ftl_insert_k<End>(v, at, k, tmp.data());
  else __ftl_insert_k<End>(v, at, k, __ftl_mv_ptr<T>{tmp.data()});
}
inline void __ftl_alloc_guard(long n, long esz);
void __ftl_str_length_fail(const char* what);
void __ftl_str_resize(string& s, long n, int c) {
  __ftl_string* r = (__ftl_string*)(void*)&s;
  long len = __ftl_slen(r);
  if ((unsigned long)n > 0x7ffffffffffffffeUL) __ftl_str_length_fail("basic_string::_M_replace_aux");
  if (n > len) {
    __ftl_alloc_guard(n, 1);
    __ftl_str_reserve(r, n);
    memset(__ftl_sdata(r) + len, c, (unsigned long)(n - len));
  }
  __ftl_ssetlen(r, n);
}
template <class V> concept __ftl_string_source = is_convertible_v<const V&, string_view>
    && !is_convertible_v<const V&, const char*>;
[[ftl::hooks(lib_str_members = __ftl_str_members)]];
template <class C> struct __ftl_str_members {
  using __ftl_lazy_members = void;
  using N = unsigned long;
  using P = const C*;
  static constexpr N npos = (N)-1;
  template <class A = allocator<C>> void __ftl_construct(N, C);
  void __ftl_construct(P, N);
  void __ftl_construct(const string&, N, N = -1);
  template <class V> requires (is_convertible_v<const V&, string_view>) void __ftl_construct(const V&, N, N);
  template <class It> requires (__ftl_iter_arg<It>) void __ftl_construct(It, It);
  template <class R> requires (__ranges_input_range<R>) void __ftl_construct(from_range_t, R&&);
  void __ftl_operand(C);
  void __ftl_operand(P);
  void __ftl_operand(const string&);
  template <class V> requires (__ftl_string_source<V>) void __ftl_operand(const V&);
  void push_back(C);
  N length() const noexcept;
  P c_str() const noexcept;
  void shrink_to_fit() noexcept { __ftl_str_shrink(__r()); }
  void reserve() { shrink_to_fit(); }
  void reserve(N n) {
    __ftl_str_len_check(n, 0, "basic_string::_M_create");
    __ftl_alloc_guard(n, 1);
    __ftl_str_reserve(__r(), n);
  }
  void resize(N n, C c = 0) { __ftl_str_resize(__s(), n, c); }
  string substr(N pos = 0, N n = -1) const {
    __ftl_str_range(pos, __s().size(), "substr");
    string r;
    __ftl_str_substr((__ftl_string*)(void*)&r, (__ftl_string*)(void*)&__s(), (long)pos, (long)n);
    return r;
  }
  void remove_prefix(N n) { erase(0, n); }
  void remove_suffix(N n) { resize(__s().size() - n); }
  using I = __ftl_string_iter<C>;
  using CI = __ftl_string_iter<const C>;
  string& __splice(N at, N cut, string_view s) {
    __ftl_str_range(at, __s().size(), "replace");
    __ftl_str_len_check(s.size(), __s().size() - min(cut, __s().size() - at), "basic_string::_M_replace");
    __ftl_str_splice(__r(), at, cut, s.data(), s.size(), 0);
    return __s();
  }
  string& erase(N at = 0, N n = -1) {
    __ftl_str_range(at, __s().size(), "erase");
    __ftl_str_splice(__r(), at, n, nullptr, 0, 0);
    return __s();
  }
  I erase(CI i) { return erase(i, i + 1); }
  I erase(CI f, CI l) {
    long at = f.p - __ftl_sdata(__r());
    __ftl_str_splice(__r(), at, l - f, nullptr, 0, 0);
    return I(__ftl_sdata(__r()) + at);
  }
  string& append(P p, N n) {
    if (n > 0x3fffffffffffffffUL) __ftl_str_len_check(n, __s().size(), "basic_string::append");
    __ftl_str_append_raw(__r(), p, (long)n);
    return __s();
  }
  string& assign(P p, N n) {
    __ftl_str_set(__r(), p, __ftl_str_len_check(n, 0, "basic_string::_M_replace"));
    return __s();
  }
  string& append(N n, C c) {
    if (n == 1) __ftl_str_push(__r(), c);
    else {
      __ftl_str_len_check(n, __s().size(), "basic_string::_M_replace_aux");
      __s().resize(__s().size() + n, c);
    }
    return __s();
  }
  string& assign(N n, C c) {
    __ftl_str_fill(__r(), __ftl_str_len_check(n, 0, "basic_string::_M_replace_aux"), c);
    return __s();
  }
  string& append(P p) { return append(p, strlen(p)); }
  string& append(const string& s) { return append(s.data(), s.size()); }
  string& append(const string& s, N pos, N n = -1) {
    __ftl_str_range(pos, s.size(), "append");
    return append(s.data() + pos, min(n, s.size() - pos));
  }
  string& append(initializer_list<C> l) { return append(l.begin(), l.size()); }
  template <class It> requires (__ftl_iter_arg<It>) string& append(It f, It l) {
    if constexpr (__ftl_direct_v<It> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, C>) return append(__ftl_raw_it(f), (N)(l - f));
    else return append(string(f, l));
  }
  template <class V> requires (__ftl_string_source<V>) string& append(const V& v) {
    string_view s(v);
    return append(s.data(), s.size());
  }
  template <class V> requires (__ftl_string_source<V>) string& append(const V& v, N pos, N n = -1) {
    return append(string_view(v).substr(pos, n));
  }
  string& assign(P p) { return assign(p, strlen(p)); }
  string& assign(const string& s) { return assign(s.data(), s.size()); }
  string& assign(const string& s, N pos, N n = -1) {
    __ftl_str_range(pos, s.size(), "assign");
    return assign(s.data() + pos, min(n, s.size() - pos));
  }
  string& assign(initializer_list<C> l) { return assign(l.begin(), l.size()); }
  template <class It> requires (__ftl_iter_arg<It>) string& assign(It f, It l) {
    if constexpr (__ftl_direct_v<It> && is_same_v<remove_cv_t<__ftl_elem_t<It>>, C>) return assign(__ftl_raw_it(f), (N)(l - f));
    else return assign(string(f, l));
  }
  template <class V> requires (__ftl_string_source<V>) string& assign(const V& v) {
    string_view s(v);
    return assign(s.data(), s.size());
  }
  template <class V> requires (__ftl_string_source<V>) string& assign(const V& v, N pos, N n = -1) {
    return assign(string_view(v).substr(pos, n));
  }
  string& assign(string&& s) noexcept { return __s() = static_cast<string&&>(s); }
  string& insert(N i, const string& s) { return __splice(i, 0, s); }
  string& insert(N i, const string& s, N pos, N n = -1) {
    __ftl_str_range(pos, s.size(), "insert");
    return __splice(i, 0, string_view(s).substr(pos, n));
  }
  string& insert(N i, P p) { return __splice(i, 0, p); }
  string& insert(N i, P p, N n) { return __splice(i, 0, string_view(p, n)); }
  string& insert(N i, N n, C c) {
    __ftl_str_range(i, __s().size(), "insert");
    return replace(i, 0, n, c);
  }
  I insert(CI i, C c) { return insert(i, 1, c); }
  I insert(CI i, N n, C c) {
    N at = i.p - __ftl_sdata(__r());
    insert(at, n, c);
    return I(__ftl_sdata(__r()) + at);
  }
  I insert(CI i, initializer_list<C> l) { return insert(i, l.begin(), l.end()); }
  template <class It> requires (__ftl_iter_arg<It>) I insert(CI i, It f, It l) {
    N at = i.p - __ftl_sdata(__r());
    insert(at, string(f, l));
    return I(__ftl_sdata(__r()) + at);
  }
  template <class V> requires (__ftl_string_source<V>) string& insert(N i, const V& s) { return __splice(i, 0, s); }
  template <class V> requires (__ftl_string_source<V>) string& insert(N i, const V& s, N pos, N n = -1) {
    return __splice(i, 0, string_view(s).substr(pos, n));
  }
  string& replace(N i, N k, const string& s, N pos, N n = -1) {
    __ftl_str_range(pos, s.size(), "replace");
    return __splice(i, k, string_view(s).substr(pos, n));
  }
  string& replace(N i, N k, const string& s) { return __splice(i, k, s); }
  string& replace(N i, N k, P p) { return __splice(i, k, p); }
  string& replace(N i, N k, P p, N n) { return __splice(i, k, string_view(p, n)); }
  string& replace(N i, N k, N n, C c) {
    N size = __s().size();
    __ftl_str_range(i, size, "replace");
    __ftl_str_len_check(n, size - min(k, size - i), "basic_string::_M_replace_aux");
    __ftl_str_splice(__r(), i, k, nullptr, n, c);
    return __s();
  }
  template <class V> requires (__ftl_string_source<V>) string& replace(N i, N k, const V& s) { return __splice(i, k, s); }
  template <class V> requires (__ftl_string_source<V>) string& replace(N i, N k, const V& s, N pos, N n = -1) {
    return __splice(i, k, string_view(s).substr(pos, n));
  }
  string& replace(CI f, CI l, const string& s) { return __splice(f.p - __ftl_sdata(__r()), l - f, s); }
  string& replace(CI f, CI l, P p) { return __splice(f.p - __ftl_sdata(__r()), l - f, p); }
  string& replace(CI f, CI l, P p, N n) { return __splice(f.p - __ftl_sdata(__r()), l - f, string_view(p, n)); }
  string& replace(CI f, CI l, N n, C c) { return replace(f.p - __ftl_sdata(__r()), l - f, n, c); }
  template <class V> requires (__ftl_string_source<V>) string& replace(CI f, CI l, const V& s) {
    return __splice(f.p - __ftl_sdata(__r()), l - f, s);
  }
  template <class It> requires (__ftl_iter_arg<It>) string& replace(CI f, CI l, It a, It b) {
    return __splice(f.p - __ftl_sdata(__r()), l - f, string(a, b));
  }
  string& replace(CI f, CI l, initializer_list<C> s) { return replace(f, l, s.begin(), s.end()); }
  string_view __view() const { return __s(); }
  string_view __part(N pos, N n) const {
    __ftl_str_range(pos, __s().size(), "compare");
    return __view().substr(pos, n);
  }
  int compare(const string& s) const { return __view().compare(s); }
  int compare(N i, N k, const string& s) const { return __part(i, k).compare(s); }
  int compare(N i, N k, const string& s, N pos, N n = -1) const {
    auto part = __part(i, k);
    __ftl_str_range(pos, s.size(), "compare");
    return part.compare(string_view(s).substr(pos, n));
  }
  int compare(P s) const noexcept { return __view().compare(s); }
  int compare(N i, N k, P s) const { return __part(i, k).compare(s); }
  int compare(N i, N k, P s, N n) const { return __part(i, k).compare(string_view(s, n)); }
  template <class V> requires (__ftl_string_source<V>) int compare(const V& s) const noexcept(is_same_v<V, string_view>) { return __view().compare(string_view(s)); }
  template <class V> requires (__ftl_string_source<V>) int compare(N i, N k, const V& s) const { return __part(i, k).compare(string_view(s)); }
  template <class V> requires (__ftl_string_source<V>) int compare(N i, N k, const V& s, N pos, N n = -1) const {
    return __part(i, k).compare(string_view(s).substr(pos, n));
  }
  N find(const string& s, N i = 0) const noexcept { return __view().find(string_view(s), i); }
  N find(P s, N i = 0) const noexcept { return __view().find(s, i); }
  N find(P s, N i, N n) const noexcept { return __view().find(s, i, n); }
  N find(C c, N i = 0) const noexcept { return __view().find(c, i); }
  template <class V> requires (__ftl_string_source<V>) N find(const V& s, N i = 0) const noexcept(is_same_v<V, string_view>) {
    return __view().find(string_view(s), i);
  }
  N rfind(const string& s, N i = -1) const noexcept { return __view().rfind(string_view(s), i); }
  N rfind(P s, N i = -1) const noexcept { return __view().rfind(s, i); }
  N rfind(P s, N i, N n) const noexcept { return __view().rfind(s, i, n); }
  N rfind(C c, N i = -1) const noexcept { return __view().rfind(c, i); }
  template <class V> requires (__ftl_string_source<V>) N rfind(const V& s, N i = -1) const noexcept(is_same_v<V, string_view>) {
    return __view().rfind(string_view(s), i);
  }
  N find_first_of(const string& s, N i = 0) const noexcept { return __view().find_first_of(string_view(s), i); }
  N find_first_of(P s, N i = 0) const noexcept { return __view().find_first_of(s, i); }
  N find_first_of(P s, N i, N n) const noexcept { return __view().find_first_of(s, i, n); }
  N find_first_of(C c, N i = 0) const noexcept { return __view().find_first_of(c, i); }
  template <class V> requires (__ftl_string_source<V>) N find_first_of(const V& s, N i = 0) const noexcept(is_same_v<V, string_view>) {
    return __view().find_first_of(string_view(s), i);
  }
  N find_last_of(const string& s, N i = -1) const noexcept { return __view().find_last_of(string_view(s), i); }
  N find_last_of(P s, N i = -1) const noexcept { return __view().find_last_of(s, i); }
  N find_last_of(P s, N i, N n) const noexcept { return __view().find_last_of(s, i, n); }
  N find_last_of(C c, N i = -1) const noexcept { return __view().find_last_of(c, i); }
  template <class V> requires (__ftl_string_source<V>) N find_last_of(const V& s, N i = -1) const noexcept(is_same_v<V, string_view>) {
    return __view().find_last_of(string_view(s), i);
  }
  N find_first_not_of(const string& s, N i = 0) const noexcept { return __view().find_first_not_of(string_view(s), i); }
  N find_first_not_of(P s, N i = 0) const noexcept { return __view().find_first_not_of(s, i); }
  N find_first_not_of(P s, N i, N n) const noexcept { return __view().find_first_not_of(s, i, n); }
  N find_first_not_of(C c, N i = 0) const noexcept { return __view().find_first_not_of(c, i); }
  template <class V> requires (__ftl_string_source<V>) N find_first_not_of(const V& s, N i = 0) const noexcept(is_same_v<V, string_view>) {
    return __view().find_first_not_of(string_view(s), i);
  }
  N find_last_not_of(const string& s, N i = -1) const noexcept { return __view().find_last_not_of(string_view(s), i); }
  N find_last_not_of(P s, N i = -1) const noexcept { return __view().find_last_not_of(s, i); }
  N find_last_not_of(P s, N i, N n) const noexcept { return __view().find_last_not_of(s, i, n); }
  N find_last_not_of(C c, N i = -1) const noexcept { return __view().find_last_not_of(c, i); }
  template <class V> requires (__ftl_string_source<V>) N find_last_not_of(const V& s, N i = -1) const noexcept(is_same_v<V, string_view>) {
    return __view().find_last_not_of(string_view(s), i);
  }
  bool starts_with(C c) const noexcept { return __view().starts_with(c); }
  bool starts_with(P p) const noexcept { return __view().starts_with(p); }
  bool starts_with(string_view s) const noexcept { return __view().starts_with(s); }
  bool ends_with(C c) const noexcept { return __view().ends_with(c); }
  bool ends_with(P p) const noexcept { return __view().ends_with(p); }
  bool ends_with(string_view s) const noexcept { return __view().ends_with(s); }
  bool contains(C c) const noexcept { return __view().contains(c); }
  bool contains(P p) const noexcept { return __view().contains(p); }
  bool contains(string_view s) const noexcept { return __view().contains(s); }
  C* __p;
  long __n, __cap;
  __ftl_string* __r() { return (__ftl_string*)(void*)this; }
  const string& __s() const { return *(const string*)(const void*)this; }
  unsigned long max_size() const noexcept { return 0x7fffffffffffffffUL / sizeof(C) - 1; }
  allocator<C> get_allocator() const noexcept { return allocator<C>(); }
  unsigned long copy(char* d, unsigned long n, unsigned long pos = 0) const {
    __ftl_str_range(pos, __s().size(), "copy");
    string_view s = __s();
    if (n > s.size() - pos) n = s.size() - pos;
    memcpy(d, s.data() + pos, n);
    return n;
  }
  template <class Op> void resize_and_overwrite(unsigned long n, Op op) {
    if (n > __s().max_size()) throw length_error("basic_string::_M_create");
    if ((long)n > __ftl_slen(__r())) __ftl_str_reserve(__r(), (long)n);
    long k = (long)static_cast<Op&&>(op)(__ftl_sdata(__r()), static_cast<unsigned long&&>(n));
    if (__r()->cap < 0) __ftl_ssetlen(__r(), k);
    else __ftl_spad(__r(), k);
  }
  string& __s() { return *(string*)(void*)this; }
  template <class R> static string __gather(R& r) {
    string t;
    for (auto i = __ftl_rb(r); i != __ftl_re(r); ++i) t.push_back(*i);
    return t;
  }
  template <class R> string& append_range(R&& r) {
    if constexpr (requires { string_view(r.data(), r.size()); }) return __s().append(r.data(), r.size());
    else return __s().append(__gather(r));
  }
  template <class R> string& assign_range(R&& r) {
    if constexpr (requires { string_view(r.data(), r.size()); }) return __s().assign(string(r.data(), r.size()));
    else return __s().assign(__gather(r));
  }
  template <class Range> I insert_range(CI pos, Range&& r) {
    long at = pos.p - __ftl_sdata(__r());
    if constexpr (requires { string_view(r.data(), r.size()); }) __s().insert((unsigned long)at, string(r.data(), r.size()));
    else __s().insert((unsigned long)at, __gather(r));
    return I(__ftl_sdata(__r()) + at);
  }
  template <class Range> string& replace_with_range(CI a, CI b, Range&& r) {
    unsigned long at = (unsigned long)(a.p - __ftl_sdata(__r())), n = (unsigned long)(b - a);
    if constexpr (requires { string_view(r.data(), r.size()); }) return __s().replace(at, n, string(r.data(), r.size()));
    else return __s().replace(at, n, __gather(r));
  }
};
template <class T> void __ftl_reverse_any(__ftl_contig_iter<T> f, __ftl_contig_iter<T> l) {
  static_assert(!is_const_v<T> || is_move_assignable_v<T>, "reversing requires writable elements");
  std::reverse(f.p, l.p);
}
template <class It> void __ftl_reverse_any(It first, It last) {
  while (first != last) {
    --last;
    if (first == last) break;
    if constexpr (__builtin_ftl_lvalue(*first)) __ftl_iswap_deref(first, last);
    else __ftl_iswap(first, last);
    ++first;
  }
}
class exception {
 public:
  exception() noexcept {}
  virtual ~exception() {}
  virtual const char* what() const noexcept { return "std::exception"; }
};
class __ftl_msg_error : public exception {
 public:
  string __msg;
  __ftl_msg_error(const string& m) : __msg(m) {}
  __ftl_msg_error(const __ftl_msg_error& o) noexcept : exception(o), __msg(o.__msg) {}
  __ftl_msg_error& operator=(const __ftl_msg_error& o) noexcept {
    __msg = o.__msg;
    return *this;
  }
  const char* what() const noexcept override { return __msg.c_str(); }
};
class runtime_error : public __ftl_msg_error {
 public:
  explicit runtime_error(const string& m) : __ftl_msg_error(m) {}
};
class logic_error : public __ftl_msg_error {
 public:
  explicit logic_error(const string& m) : __ftl_msg_error(m) {}
};
class invalid_argument : public logic_error { public: explicit invalid_argument(const string& m) : logic_error(m) {} };
class out_of_range : public logic_error { public: explicit out_of_range(const string& m) : logic_error(m) {} };
class length_error : public logic_error { public: explicit length_error(const string& m) : logic_error(m) {} };
class domain_error : public logic_error { public: explicit domain_error(const string& m) : logic_error(m) {} };
class overflow_error : public runtime_error { public: explicit overflow_error(const string& m) : runtime_error(m) {} };
class underflow_error : public runtime_error { public: explicit underflow_error(const string& m) : runtime_error(m) {} };
class range_error : public runtime_error { public: explicit range_error(const string& m) : runtime_error(m) {} };
//@section system_error filesystem fstream thread future mutex condition_variable shared_mutex stop_token locale ios iomanip sstream iostream istream ostream streambuf syncstream spanstream format print
class error_code;
class error_condition;
class error_category {
 public:
  constexpr error_category() noexcept {}
  error_category(const error_category&) = delete;
  error_category& operator=(const error_category&) = delete;
  virtual ~error_category() {}
  virtual const char* name() const noexcept = 0;
  virtual string message(int ev) const = 0;
  virtual error_condition default_error_condition(int ev) const noexcept;
  virtual bool equivalent(int code, const error_condition& cond) const noexcept;
  virtual bool equivalent(const error_code& code, int cond) const noexcept;
  bool operator==(const error_category& o) const noexcept { return this == &o; }
  strong_ordering operator<=>(const error_category& o) const noexcept { return (unsigned long)this <=> (unsigned long)&o; }
};
struct __ftl_generic_category final : error_category {
  const char* name() const noexcept override { return "generic"; }
  string message(int ev) const override { return string(strerror(ev)); }
};
struct __ftl_system_category final : error_category {
  const char* name() const noexcept override { return "system"; }
  string message(int ev) const override { return string(strerror(ev)); }
  error_condition default_error_condition(int ev) const noexcept override;
};
inline const error_category& generic_category() noexcept {
  alignas(8) static unsigned char b[sizeof(__ftl_generic_category)];
  static const error_category* c = new (b) __ftl_generic_category();
  return *c;
}
inline const error_category& system_category() noexcept {
  alignas(8) static unsigned char b[sizeof(__ftl_system_category)];
  static const error_category* c = new (b) __ftl_system_category();
  return *c;
}
enum class io_errc;
enum class future_errc;
template <class T> struct is_error_code_enum : bool_constant<is_same_v<T, io_errc> || is_same_v<T, future_errc>> {};
template <class T> struct is_error_condition_enum : bool_constant<is_same_v<T, errc>> {};
template <class T> inline constexpr bool is_error_code_enum_v = is_error_code_enum<T>::value;
template <class T> inline constexpr bool is_error_condition_enum_v = is_error_condition_enum<T>::value;
//@expand
#define __FTL_ERRC(CLS, CAT, ENUM, MAKE, EXTRA)                                                                      \
class CLS {                                                                                                          \
 public:                                                                                                             \
  int __v = 0;                                                                                                       \
  const error_category* __c = &CAT();                                                                                \
  friend unsigned long __ftl_hash(const CLS& e) noexcept { return (unsigned long)e.__v ^ ((unsigned long)e.__c << 7); } \
  CLS() noexcept {}                                                                                                  \
  CLS(int v, const error_category& c) noexcept : __v(v), __c(&c) {}                                                  \
  template <class E> requires(ENUM<E>::value)                                                                        \
  CLS(E e) noexcept { *this = MAKE(e); }                                                                             \
  template <class E> requires(ENUM<E>::value)                                                                        \
  CLS& operator=(E e) noexcept { return *this = MAKE(e); }                                                           \
  int value() const noexcept { return __v; }                                                                         \
  const error_category& category() const noexcept { return *__c; }                                                   \
  EXTRA                                                                                                              \
  string message() const { return __c->message(__v); }                                                               \
  explicit operator bool() const noexcept { return __v != 0; }                                                       \
  void clear() noexcept { __v = 0; __c = &CAT(); }                                                                   \
  void assign(int v, const error_category& c) noexcept { __v = v; __c = &c; }                                        \
  bool operator==(const CLS& o) const noexcept { return __v == o.__v && __c == o.__c; }                              \
  strong_ordering operator<=>(const CLS& o) const noexcept { return __c != o.__c ? *__c <=> *o.__c : __v <=> o.__v; } \
};
__FTL_ERRC(error_code, system_category, is_error_code_enum, make_error_code, error_condition default_error_condition() const noexcept;)
inline error_code make_error_code(errc e) noexcept { return error_code((int)e, generic_category()); }
template <class C, class Tr> basic_ostream<C, Tr>& operator<<(basic_ostream<C, Tr>& os, const error_code& e) {
  return os << e.category().name() << ':' << e.value();
}
__FTL_ERRC(error_condition, generic_category, is_error_condition_enum, make_error_condition, )
inline error_condition make_error_condition(errc e) noexcept { return error_condition((int)e, generic_category()); }
inline error_condition error_category::default_error_condition(int ev) const noexcept { return error_condition(ev, *this); }
inline bool error_category::equivalent(int code, const error_condition& cond) const noexcept {
  return default_error_condition(code) == cond;
}
inline bool error_category::equivalent(const error_code& code, int cond) const noexcept {
  return *this == code.category() && code.value() == cond;
}
inline error_condition __ftl_system_category::default_error_condition(int ev) const noexcept {
  if (ev >= 0 && ev <= 133) return error_condition(ev, generic_category());
  return error_condition(ev, *this);
}
inline error_condition error_code::default_error_condition() const noexcept { return __c->default_error_condition(__v); }
inline bool operator==(const error_code& c, const error_condition& d) noexcept {
  return c.category().equivalent(c.value(), d) || d.category().equivalent(c, d.value());
}
class system_error : public runtime_error {
 public:
  error_code __ec;
  system_error(error_code ec) : runtime_error(ec.message()), __ec(ec) {}
  system_error(error_code ec, const string& w) : runtime_error(w + ": " + ec.message()), __ec(ec) {}
  system_error(int ev, const error_category& c) : runtime_error(c.message(ev)), __ec(ev, c) {}
  system_error(int ev, const error_category& c, const string& w) : runtime_error(w + ": " + c.message(ev)), __ec(ev, c) {}
  const error_code& code() const { return __ec; }
};
enum class io_errc { stream = 1 };
struct __ftl_iostream_category final : error_category {
  const char* name() const noexcept override { return "iostream"; }
  string message(int ev) const override { return ev == 1 ? "iostream error" : "Unknown error"; }
};
inline const error_category& iostream_category() noexcept {
  alignas(8) static unsigned char b[sizeof(__ftl_iostream_category)];
  static const error_category* c = new (b) __ftl_iostream_category();
  return *c;
}
inline error_code make_error_code(io_errc e) noexcept { return error_code((int)e, iostream_category()); }
inline error_condition make_error_condition(io_errc e) noexcept { return error_condition((int)e, iostream_category()); }
//@section locale ios iomanip sstream iostream fstream istream ostream streambuf filesystem syncstream spanstream
class __ftl_ios_failure : public system_error {
 public:
  explicit __ftl_ios_failure(const string& m, const error_code& ec = io_errc::stream) : system_error(ec, m) {}
  explicit __ftl_ios_failure(const char* m, const error_code& ec = io_errc::stream) : system_error(ec, m) {}
};
inline void __ftl_throw_ios_failure() { throw __ftl_ios_failure("basic_ios::clear"); }
//@section *
[[ftl::hooks(lib_new_probe = __ftl_new_probe, lib_new_zero_or_throw = __ftl_new_zero_or_throw,
             lib_str_range = __ftl_str_range, lib_throw_bad_cast = __ftl_throw_bad_cast,
             lib_throw_bad_function_call = __ftl_throw_bad_function_call,
             lib_throw_bad_typeid = __ftl_throw_bad_typeid, lib_alloc_guard = __ftl_alloc_guard)]];
class bad_exception : public exception {
 public:
  const char* what() const noexcept override { return "std::bad_exception"; }
};
class bad_cast : public exception {
 public:
  const char* what() const noexcept override { return "std::bad_cast"; }
};
class bad_alloc : public exception {
 public:
  const char* what() const noexcept override { return "std::bad_alloc"; }
};
inline void __ftl_alloc_guard(long n, long esz) {
  if (n <= 0 || (unsigned long)n <= (1UL << 30) / (unsigned long)esz) return;
  void* p = (unsigned long)n > 0x7fffffffffffffffUL / (unsigned long)esz ? nullptr : malloc((unsigned long)n * (unsigned long)esz);
  if (!p) throw bad_alloc();
  free(p);
}
inline void (*__ftl_new_handler)() = nullptr;
//@section new memory
using new_handler = void (*)();
inline new_handler set_new_handler(new_handler h) noexcept {
  new_handler o = __ftl_new_handler;
  __ftl_new_handler = h;
  return o;
}
inline new_handler get_new_handler() noexcept { return __ftl_new_handler; }
//@section *
inline bool __ftl_new_handler_nothrow() {
  try {
    __ftl_new_handler();
  } catch (const bad_alloc&) {
    return false;
  }
  return true;
}
inline void* __ftl_new_handled(unsigned long n, unsigned long a, bool nothrow) {
  for (;;) {
    void* p = a ? aligned_alloc(a, n ? n : 1) : malloc(n ? n : 1);
    if (p) return p;
    if (!__ftl_new_handler) {
      if (nothrow) return nullptr;
      throw bad_alloc();
    }
    if (!nothrow) __ftl_new_handler();
    else if (!__ftl_new_handler_nothrow()) return nullptr;
  }
}
inline void* __ftl_opnew(unsigned long n) { return __ftl_new_handled(n, 0, false); }
inline void* __ftl_opnew(unsigned long n, const nothrow_t&) noexcept { return __ftl_new_handled(n, 0, true); }
inline void* __ftl_opnew(unsigned long n, align_val_t a) { return __ftl_new_handled(n, (unsigned long)a, false); }
inline void* __ftl_opnew(unsigned long n, align_val_t a, const nothrow_t&) noexcept { return __ftl_new_handled(n, (unsigned long)a, true); }
inline void* __ftl_opnew(unsigned long, void* p) noexcept { return p; }
inline void __ftl_opdel(void* p) noexcept { free(p); }
inline void __ftl_opdel(void* p, unsigned long) noexcept { free(p); }
inline void __ftl_opdel(void* p, const nothrow_t&) noexcept { free(p); }
inline void __ftl_opdel(void* p, align_val_t) noexcept { free(p); }
inline void __ftl_opdel(void* p, unsigned long, align_val_t) noexcept { free(p); }
inline void __ftl_opdel(void* p, align_val_t, const nothrow_t&) noexcept { free(p); }
inline void __ftl_opdel(void*, void*) noexcept {}
inline void* __ftl_new_nothrow_via(void* (*f)(unsigned long), unsigned long n) noexcept {
  try {
    return f(n);
  } catch (const bad_alloc&) {
    return nullptr;
  }
}
void* __ftl_new_or_throw(unsigned long n) {
  for (;;) {
    void* p = malloc(n ? n : 1);
    if (p) return p;
    if (!__ftl_new_handler) throw bad_alloc();
    __ftl_new_handler();
  }
}
class bad_array_new_length : public bad_alloc {
 public:
  const char* what() const noexcept override { return "std::bad_array_new_length"; }
};
inline void* __ftl_new_zero_or_throw(unsigned long n, int zero) {
  void* p = n > 0x7fffffffffffffffUL ? nullptr : zero ? calloc(1, n ? n : 1) : malloc(n ? n : 1);
  if (!p) throw bad_alloc();
  return p;
}
inline void __ftl_new_array_length(long count, unsigned long size, unsigned long header) {
  if (count < 0 || (unsigned long)count > (0x7fffffffffffffffUL - header) / size) throw bad_array_new_length();
}
inline void __ftl_new_array_init_length(long count, long given) {
  if (count < given) throw bad_array_new_length();
}
inline void* __ftl_new_array_or_throw(long count, unsigned long size, unsigned long header, int zero) {
  __ftl_new_array_length(count, size, header);
  return __ftl_new_zero_or_throw((unsigned long)count * size + header, zero);
}
inline bool __ftl_new_probe(long count, unsigned long size) {
  if (count < 0 || (unsigned long)count > (0x7fffffffffffffffUL - 16) / size) return false;
  void* p = malloc((unsigned long)count * size + 16);
  free(p);
  return p != nullptr;
}
class bad_weak_ptr : public exception {
 public:
  const char* what() const noexcept override { return "bad_weak_ptr"; }
};
void __ftl_throw_bad_weak_ptr() { throw bad_weak_ptr(); }
class bad_optional_access : public exception {
 public:
  const char* what() const noexcept override { return "bad optional access"; }
};
void __ftl_throw_bad_optional() { throw bad_optional_access(); }
void __ftl_throw_bad_cast() { throw bad_cast(); }
class bad_typeid : public exception {
 public:
  const char* what() const noexcept override { return "std::bad_typeid"; }
};
void __ftl_throw_bad_typeid() { throw bad_typeid(); }
class bad_function_call : public exception {
 public:
  const char* what() const noexcept override { return "bad_function_call"; }
};
void __ftl_throw_bad_function_call() { throw bad_function_call(); }
[[ftl::hooks(rt_callable_manage = __ftl_callable_manage)]];
void* __ftl_callable_manage(long id, void* obj, int op);
class type_info;
[[ftl::hooks(fn_base = __ftl_function_base, fn_ttp = __ftl_function_ttp, fn_move_ttp = __ftl_move_function_ttp, fn_id = __id, fn_obj = __obj, fn_x = __x)]];
template <class S> struct __ftl_function_ttp;
template <class S> struct __ftl_move_function_ttp;
template <class S> struct __ftl_function_base;
template <class R, class... A> struct __ftl_function_base<R(A...)> {
  using __ftl_relocatable = void;
  union { long __id; };
  union { void* __obj; };
  union { void* __x; };
  using result_type = R;
  __ftl_function_base() : __id(0), __obj(nullptr), __x(nullptr) {}
  __ftl_function_base(const __ftl_function_base& o)
      : __id(o.__id), __obj(o.__heap() ? __ftl_callable_manage(o.__id, o.__obj, 0) : o.__obj), __x(o.__x) {}
  __ftl_function_base(__ftl_function_base&& o) noexcept : __id(o.__id), __obj(o.__obj), __x(o.__x) {
    o.__id = 0;
    o.__obj = nullptr;
  }
  ~__ftl_function_base() {
    if (__heap()) __ftl_callable_manage(__id, __obj, 1);
  }
  __ftl_function_base& operator=(const __ftl_function_base& o) {
    if (this != &o) {
      void* p = o.__heap() ? __ftl_callable_manage(o.__id, o.__obj, 0) : o.__obj;
      long i = __id;
      void* old = __obj;
      __id = o.__id;
      __obj = p;
      __x = o.__x;
      if (__on_heap(i)) __ftl_callable_manage(i, old, 1);
    }
    return *this;
  }
  __ftl_function_base& operator=(__ftl_function_base&& o) noexcept {
    if (this != &o) {
      long i = __id;
      void* old = __obj;
      __id = o.__id;
      __obj = o.__obj;
      __x = o.__x;
      o.__id = 0;
      o.__obj = nullptr;
      if (__on_heap(i)) __ftl_callable_manage(i, old, 1);
    }
    return *this;
  }
  static bool __on_heap(long i) noexcept { return i < 0 && (i & 1); }
  bool __heap() const noexcept { return __on_heap(__id); }
  void __reset() {
    long i = __id;
    void* old = __obj;
    __id = 0;
    __obj = nullptr;
    if (__on_heap(i)) __ftl_callable_manage(i, old, 1);
  }
  void swap(__ftl_function_base& o) noexcept {
    long i = __id;
    void* p = __obj;
    __id = o.__id;
    __obj = o.__obj;
    o.__id = i;
    o.__obj = p;
    p = __x;
    __x = o.__x;
    o.__x = p;
  }
  const type_info& target_type() const noexcept {
    if (__id < 0) return *(const type_info*)__ftl_callable_manage(__id, __obj, 2);
    if (__id > 0) return typeid(R (*)(A...));
    return typeid(void);
  }
  template <class T> T* target() noexcept {
    if (__id == 0 || target_type() != typeid(T)) return nullptr;
    return __id < 0 ? (T*)__ftl_callable_manage(__id, (void*)&__obj, 3) : (T*)(void*)&__id;
  }
  template <class T> const T* target() const noexcept {
    if (__id == 0 || target_type() != typeid(T)) return nullptr;
    return __id < 0 ? (const T*)__ftl_callable_manage(__id, (void*)&__obj, 3) : (const T*)(const void*)&__id;
  }
};
[[ftl::hooks(exc_obj = __o, exc_type = __t)]];
struct exception_ptr {
  void* __o = nullptr;
  int __t = 0;
  exception_ptr() noexcept {}
  exception_ptr(decltype(nullptr)) noexcept {}
  exception_ptr(const exception_ptr& o) noexcept : __o(o.__o), __t(o.__t) { __builtin_ftl_exc_ref(__o); }
  exception_ptr(exception_ptr&& o) noexcept : __o(o.__o), __t(o.__t) { o.__o = nullptr; }
  exception_ptr& operator=(const exception_ptr& o) noexcept {
    __builtin_ftl_exc_ref(o.__o);
    __builtin_ftl_exc_unref(__o, __t);
    __o = o.__o;
    __t = o.__t;
    return *this;
  }
  exception_ptr& operator=(exception_ptr&& o) noexcept {
    if (this != &o) {
      __builtin_ftl_exc_unref(__o, __t);
      __o = o.__o;
      __t = o.__t;
      o.__o = nullptr;
    }
    return *this;
  }
  ~exception_ptr() { __builtin_ftl_exc_unref(__o, __t); }
  explicit operator bool() const noexcept { return __o != nullptr; }
  bool operator==(const exception_ptr& b) const noexcept { return __o == b.__o; }
};
template <class E> exception_ptr __ftl_make_eptr_copy(E e) noexcept {
  try { throw e; } catch (...) { return current_exception(); }
}
inline void terminate() noexcept;
template <class T> void __ftl_destroy_nx(T* p, long n) noexcept {
  if constexpr (is_nothrow_destructible_v<T>) for (long i = 0; i < n; i++) p[i].~T();
  else try { for (long i = 0; i < n; i++) p[i].~T(); } catch (...) { terminate(); }
}
class nested_exception {
 public:
  exception_ptr __p;
  nested_exception() noexcept : __p(current_exception()) {}
  virtual ~nested_exception() {}
  void rethrow_nested() const {
    if (!__p) terminate();
    rethrow_exception(__p);
  }
  exception_ptr nested_ptr() const noexcept { return __p; }
};
template <class T> struct __ftl_nested : public T, public nested_exception {
  __ftl_nested(T&& t) : T(static_cast<T&&>(t)) {}
  __ftl_nested(const T& t) : T(t) {}
};
template <class T> void throw_with_nested(T&& t) {
  using U = remove_cvref_t<T>;
  if constexpr (is_class_v<U> && !is_final_v<U> && !is_base_of_v<nested_exception, U>)
    throw __ftl_nested<U>(static_cast<T&&>(t));
  else
    throw static_cast<T&&>(t);
}
template <class E> void rethrow_if_nested(const E& e) {
  if constexpr (is_polymorphic_v<E>
                && (!is_base_of_v<nested_exception, E> || is_convertible_v<const E*, const nested_exception*>))
    if (const nested_exception* p = dynamic_cast<const nested_exception*>(__builtin_addressof(e))) p->rethrow_nested();
}
using terminate_handler = void (*)();
inline terminate_handler __ftl_terminate_handler = nullptr;
const char* __ftl_exc_current(const char** what);
inline const char* __ftl_exc_what(const exception* e) { return e->what(); }
template <class T> const char* __ftl_exc_what_of(const T* e) { return e->T::what(); }
[[ftl::hooks(rt_uncaught = __ftl_uncaught, lib_exc_current = __ftl_exc_current, lib_exc_what = __ftl_exc_what,
             lib_term_report = __ftl_terminate_report)]];
[[gnu::cold, gnu::noinline]] void __ftl_terminate_report(const char* name, const char* what) {
  __ftl_flush_synced();
  if (terminate_handler h = __ftl_terminate_handler) {
    __ftl_terminate_handler = nullptr;
    __builtin_ftl_exc_park();
    h();
  } else {
    __ftl_terminate_msg(name, what);
  }
  abort();
}
[[gnu::cold, gnu::noinline]] void __ftl_terminate_default() {
  const char* what = nullptr;
  const char* name = __ftl_exc_current(&what);
  __ftl_terminate_msg(name, what);
  abort();
}
void __ftl_uncaught() {
  const char* what = nullptr;
  const char* name = __ftl_exc_current(&what);
  __ftl_terminate_report(name, what);
}
inline terminate_handler get_terminate() noexcept {
  return __ftl_terminate_handler ? __ftl_terminate_handler : &__ftl_terminate_default;
}
inline terminate_handler set_terminate(terminate_handler h) noexcept {
  terminate_handler old = get_terminate();
  __ftl_terminate_handler = h == &__ftl_terminate_default ? nullptr : h;
  return old;
}
inline void terminate() noexcept { __ftl_uncaught(); }
[[gnu::cold, gnu::noinline]] void __ftl_oor_fail(const char* a, const char* b, const char* c, unsigned long x,
                                                 const char* d, unsigned long y) {
  char m[320];
  char* e = __ftl_msg_put(__ftl_msg_put(__ftl_msg_put(__ftl_msg_put(m, a, 0, 0), b, 0, 0), c, x, 1), d, y, 1);
  e[0] = ')', e[1] = 0;
  if constexpr (!__builtin_ftl_exceptions()) __ftl_terminate_report("std::out_of_range", m);
  else throw out_of_range(m);
}
[[gnu::cold, gnu::noinline]] void __ftl_str_range_fail(unsigned long pos, unsigned long size, const char* what) {
  __ftl_oor_fail("basic_string::", what, ": __pos (which is ", pos, ") > this->size() (which is ", size);
}
[[gnu::cold, gnu::noinline]] void __ftl_str_length_fail(const char* what) { throw length_error(what); }
inline long __ftl_str_len_check(unsigned long n, unsigned long cur, const char* what) {
  if (n > 0x7ffffffffffffffeUL - cur) __ftl_str_length_fail(what);
  return (long)n;
}
inline void __ftl_str_range(unsigned long pos, unsigned long size, const char* what) {
  if (pos > size) __ftl_str_range_fail(pos, size, what);
}
[[gnu::cold, gnu::noinline]] long __ftl_index_fail(long i, long n, int isString) {
  __ftl_oor_fail(isString == 1 ? "basic_string::at: __n" : isString ? "vector<bool>::_M_range_check: __n"
                                : "vector::_M_range_check: __n", "", " (which is ",
                 (unsigned long)i, ") >= this->size() (which is ", (unsigned long)n);
  return 0;
}
inline long __ftl_check_index(long i, long n, int isString) {
  if ((unsigned long)i >= (unsigned long)n) return __ftl_index_fail(i, n, isString);
  return i;
}
[[gnu::cold, gnu::noinline]] void __ftl_sto_fail(const char* name, bool range) {
  if (range) throw out_of_range(name);
  throw invalid_argument(name);
}
template <class R, bool U> R __ftl_stoa(const char* name, const string& s, unsigned long* idx, int base, bool int_range = false) {
  const char* p = s.c_str();
  char* end;
  int saved = errno;
  errno = 0;
  long v = U ? (long)strtoul(p, &end, base) : strtol(p, &end, base);
  if (end == p) {
    if (base == 1 || base < 0 || base > 36) return 0;
    __ftl_sto_fail(name, false);
  }
  if (errno == 34 || (int_range && (v < -2147483648L || v > 2147483647L))) __ftl_sto_fail(name, true);
  if (errno == 0) errno = saved;
  if (idx) *idx = (unsigned long)(end - p);
  return (R)v;
}
template <class R> R __ftl_stof(const char* name, const string& s, unsigned long* idx) {
  const char* p = s.c_str();
  char* end;
  int saved = errno;
  errno = 0;
  R v;
  if constexpr (is_same_v<R, long double>) v = strtold(p, &end);
  else v = is_same_v<R, float> ? (R)strtof(p, &end) : (R)strtod(p, &end);
  if (end == p) __ftl_sto_fail(name, false);
  if (errno == 34) __ftl_sto_fail(name, true);
  if (errno == 0) errno = saved;
  if (idx) *idx = (unsigned long)(end - p);
  return v;
}
inline int stoi(const string& s, unsigned long* idx = nullptr, int base = 10) { return __ftl_stoa<int, false>("stoi", s, idx, base, true); }
inline long stol(const string& s, unsigned long* idx = nullptr, int base = 10) { return __ftl_stoa<long, false>("stol", s, idx, base); }
inline long long stoll(const string& s, unsigned long* idx = nullptr, int base = 10) { return __ftl_stoa<long long, false>("stoll", s, idx, base); }
inline unsigned long stoul(const string& s, unsigned long* idx = nullptr, int base = 10) { return __ftl_stoa<unsigned long, true>("stoul", s, idx, base); }
inline unsigned long long stoull(const string& s, unsigned long* idx = nullptr, int base = 10) { return __ftl_stoa<unsigned long long, true>("stoull", s, idx, base); }
inline double stod(const string& s, unsigned long* idx = nullptr) { return __ftl_stof<double>("stod", s, idx); }
inline float stof(const string& s, unsigned long* idx = nullptr) { return __ftl_stof<float>("stof", s, idx); }
inline long double stold(const string& s, unsigned long* idx = nullptr) { return __ftl_stof<long double>("stold", s, idx); }
template <class T> bool operator==(const vector<T>& a, const vector<T>& b) {
  if (a.size() != b.size()) return false;
  if constexpr (is_integral_v<T> || is_pointer_v<T>)
    return __ftl_sv_eq((const char*)a.data(), long(a.size() * sizeof(T)), (const char*)b.data(), long(b.size() * sizeof(T)));
  for (long i = 0; i < (long)a.size(); i++)
    if (!(a[i] == b[i])) return false;
  return true;
}
template <class T> bool operator!=(const vector<T>& a, const vector<T>& b) { return !(a == b); }
//@cuda
template <class T> concept __ftl_partial_el = requires(const T& x) {
  requires is_same_v<decltype(x <=> x), partial_ordering>
    || (is_class_v<T>
        && (is_same_v<decltype(x <=> x), strong_ordering> || is_same_v<decltype(x <=> x), weak_ordering>));
};
//@else
template <class T> concept __ftl_partial_el = requires(const T& x) { requires is_same_v<decltype(x <=> x), partial_ordering>; };
//@end-cuda
template <class T> requires(__ftl_lt_el<T> && !__ftl_partial_el<T>) bool operator<(const vector<T>& a, const vector<T>& b) {
  if constexpr (is_unsigned_v<T> && sizeof(T) == 1) return __ftl_cmp_bytes((const char*)a.data(), long(a.size()), (const char*)b.data(), long(b.size())) < 0;
  long n = a.size() < b.size() ? a.size() : b.size();
  for (long i = 0; i < n; i++) {
    if (a[i] < b[i]) return true;
    if (b[i] < a[i]) return false;
  }
  return a.size() < b.size();
}
//@section vector deque queue stack list forward_list map set
template <class A, class B> int __ftl_seq_cmp3(const A& a, const B& b) {
  auto i = a.begin();
  auto j = b.begin();
  for (; i != a.end() && j != b.end(); ++i, (void)++j) {
    partial_ordering c = *i <=> *j;
    if (c < 0) return -1;
    if (c > 0) return 1;
    if (c != 0) return 2;
  }
  return i != a.end() ? 1 : j != b.end() ? -1 : 0;
}
template <int Op, class A, class B> bool __ftl_seq_rel(const A& a, const B& b) {
  int r = __ftl_seq_cmp3(a, b);
  if constexpr (Op == 0) return r == -1;
  else if constexpr (Op == 1) return r == 1;
  else if constexpr (Op == 2) return r == -1 || r == 0;
  else return r == 1 || r == 0;
}
template <class T> requires(__ftl_lt_el<T> && __ftl_partial_el<T>) bool operator<(const vector<T>& a, const vector<T>& b) { return __ftl_seq_rel<0>(a, b); }
template <class T> requires(__ftl_lt_el<T> && __ftl_partial_el<T>) bool operator>(const vector<T>& a, const vector<T>& b) { return __ftl_seq_rel<1>(a, b); }
template <class T> requires(__ftl_lt_el<T> && __ftl_partial_el<T>) bool operator<=(const vector<T>& a, const vector<T>& b) { return __ftl_seq_rel<2>(a, b); }
template <class T> requires(__ftl_lt_el<T> && __ftl_partial_el<T>) bool operator>=(const vector<T>& a, const vector<T>& b) { return __ftl_seq_rel<3>(a, b); }
template <class A, class B> bool __ftl_seq_eq(const A& a, const B& b) {
  constexpr bool sized = requires { a.size(); };
  if constexpr (sized)
    if (a.size() != b.size()) return false;
  if constexpr (is_same_v<A, B> && requires { a.data(); })
    if constexpr (is_integral_v<typename A::value_type> || is_pointer_v<typename A::value_type>)
      return std::equal(a.data(), a.data() + a.size(), b.data());
  auto i = a.begin();
  auto j = b.begin();
  if constexpr (sized && __ftl_seg_v<decltype(i)> && __ftl_seg_v<decltype(j)>) return std::equal(i, a.end(), j);
  for (; i != a.end(); ++i, (void)++j) {
    if constexpr (!sized)
      if (j == b.end()) return false;
    if (!(*i == *j)) return false;
  }
  return sized || j == b.end();
}
template <class A, class B> bool __ftl_seq_lt(const A& a, const B& b) {
  if constexpr (is_same_v<A, B> && requires { a.data(); })
    if constexpr (is_unsigned_v<typename A::value_type> && sizeof(typename A::value_type) == 1)
      if (!__builtin_is_constant_evaluated()) {
        unsigned long n = a.size() < b.size() ? a.size() : b.size();
        int r = n ? __builtin_memcmp(a.data(), b.data(), n) : 0;
        return r ? r < 0 : a.size() < b.size();
      }
  auto i = a.begin();
  auto j = b.begin();
  for (; i != a.end() && j != b.end(); ++i, (void)++j) {
    if (*i < *j) return true;
    if (*j < *i) return false;
  }
  return i == a.end() && j != b.end();
}
template <int Op, class M> bool __ftl_seq_relop(const M& a, const M& b) {
  if constexpr (__ftl_partial_el<typename M::value_type>) return __ftl_seq_rel<Op>(a, b);
  else if constexpr (Op == 0) return __ftl_seq_lt(a, b);
  else if constexpr (Op == 1) return __ftl_seq_lt(b, a);
  else if constexpr (Op == 2) return !__ftl_seq_lt(b, a);
  else return !__ftl_seq_lt(a, b);
}
//@section *
template <class It, class P> It stable_partition(It first, It last, P p) {
  using V = typename iterator_traits<It>::value_type;
  vector<V> no;
  no.reserve(std::distance(first, last));
  It out = first;
  for (It i = first; i != last; ++i) {
    if (!p(*i)) no.push_back(static_cast<V&&>(*i));
    else {
      if (out != i) *out = static_cast<V&&>(*i);
      ++out;
    }
  }
  It mid = out;
  for (long k = 0; k < (long)no.size(); k++, (void)++out) *out = static_cast<V&&>(no[k]);
  return mid;
}
template <class It, class P> It partition(It first, It last, P p) {
  if constexpr (requires(It i) { --i; }) {
    for (;;) {
      for (;; ++first) {
        if (first == last) return first;
        if (!p(*first)) break;
      }
      for (;;) {
        --last;
        if (first == last) return first;
        if (p(*last)) break;
      }
      std::iter_swap(first, last);
      ++first;
    }
  } else {
    while (first != last && p(*first)) ++first;
    if (first == last) return first;
    It scan = first;
    for (++scan; scan != last; ++scan)
      if (p(*scan)) {
        std::iter_swap(first, scan);
        ++first;
      }
    return first;
  }
}
