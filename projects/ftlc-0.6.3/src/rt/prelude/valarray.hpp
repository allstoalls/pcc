// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section valarray
class slice {
 public:
  unsigned long __st = 0, __sz = 0, __sd = 0;
  slice() {}
  slice(unsigned long st, unsigned long sz, unsigned long sd) : __st(st), __sz(sz), __sd(sd) {}
  unsigned long start() const { return __st; }
  unsigned long size() const { return __sz; }
  unsigned long stride() const { return __sd; }
  friend bool operator==(const slice& a, const slice& b) { return a.__st == b.__st && a.__sz == b.__sz && a.__sd == b.__sd; }
};
struct __ftl_va_ix : slice {
  vector<unsigned long> __v;
  unsigned long size() const { return __v.empty() ? __sz : __v.size(); }
  unsigned long operator[](unsigned long i) const { return __v.empty() ? __st + i * __sd : __v[i]; }
};
template <class T> class valarray;
template <class T> class __ftl_va_ref {
 public:
  using value_type = T;
  T* __d;
  __ftl_va_ix __ix;
  void operator=(const valarray<T>& v) const { for (unsigned long i = 0; i < __ix.size(); i++) __d[__ix[i]] = v[i]; }
  void operator=(const T& x) const { for (unsigned long i = 0; i < __ix.size(); i++) __d[__ix[i]] = x; }
  const __ftl_va_ref& operator=(const __ftl_va_ref& o) const {
    for (unsigned long i = 0; i < __ix.size(); i++) __d[__ix[i]] = o.__d[o.__ix[i]];
    return *this;
  }
};
template <class T> using slice_array = __ftl_va_ref<T>;
template <class T> using gslice_array = __ftl_va_ref<T>;
template <class T> using mask_array = __ftl_va_ref<T>;
template <class T> using indirect_array = __ftl_va_ref<T>;
class gslice;
struct __ftl_va_uninit {};
template <class T> struct __ftl_va_buf {
  T* __p = nullptr;
  unsigned long __n = 0;
  static T* __raw(unsigned long n) {
    if (n > ~0ul / sizeof(T)) throw bad_array_new_length();
    return n ? (T*)::operator new(n * sizeof(T)) : nullptr;
  }
  __ftl_va_buf() noexcept {}
  explicit __ftl_va_buf(unsigned long n) : __p(__raw(n)), __n(n) {
    for (unsigned long i = 0; i < n; i++) new (__p + i) T();
  }
  __ftl_va_buf(unsigned long n, __ftl_va_uninit) : __p(__raw(n)), __n(n) {
    if constexpr (!is_trivially_default_constructible_v<T>)
      for (unsigned long i = 0; i < n; i++) new (__p + i) T;
  }
  __ftl_va_buf(unsigned long n, const T& x) : __p(__raw(n)), __n(n) {
    for (unsigned long i = 0; i < n; i++) new (__p + i) T(x);
  }
  __ftl_va_buf(const T* f, const T* l) : __p(__raw((unsigned long)(l - f))), __n((unsigned long)(l - f)) {
    for (unsigned long i = 0; i < __n; i++) new (__p + i) T(f[i]);
  }
  __ftl_va_buf(initializer_list<T> il) : __ftl_va_buf(il.begin(), il.end()) {}
  __ftl_va_buf(const __ftl_va_buf& o) : __ftl_va_buf(o.__p, o.__p + o.__n) {}
  __ftl_va_buf(__ftl_va_buf&& o) noexcept : __p(o.__p), __n(o.__n) {
    o.__p = nullptr;
    o.__n = 0;
  }
  ~__ftl_va_buf() {
    if constexpr (!is_trivially_destructible_v<T>)
      for (unsigned long i = 0; i < __n; i++) __p[i].~T();
    ::operator delete(__p);
  }
  __ftl_va_buf& operator=(const __ftl_va_buf& o) {
    if (this != &o) {
      if (__n != o.__n) {
        __ftl_va_buf t(o);
        swap(t);
      } else {
        for (unsigned long i = 0; i < __n; i++) __p[i] = o.__p[i];
      }
    }
    return *this;
  }
  __ftl_va_buf& operator=(__ftl_va_buf&& o) noexcept {
    __ftl_va_buf t(static_cast<__ftl_va_buf&&>(o));
    swap(t);
    return *this;
  }
  void swap(__ftl_va_buf& o) noexcept {
    std::swap(__p, o.__p);
    std::swap(__n, o.__n);
  }
  void assign(unsigned long n, const T& x) {
    __ftl_va_buf t(n, x);
    swap(t);
  }
  T* data() { return __p; }
  const T* data() const { return __p; }
  unsigned long size() const { return __n; }
  T& operator[](unsigned long i) { return __p[i]; }
  const T& operator[](unsigned long i) const { return __p[i]; }
  T* begin() { return __p; }
  T* end() { return __p + __n; }
  const T* begin() const { return __p; }
  const T* end() const { return __p + __n; }
};
template <class T> class valarray {
  using __ftl_lazy_members = void;
 public:
  __ftl_va_buf<T> __v;
  using value_type = T;
  valarray() noexcept {}
  explicit valarray(unsigned long n) : __v(n) {}
  valarray(unsigned long n, __ftl_va_uninit u) : __v(n, u) {}
  valarray(const T& x, unsigned long n) : __v(n, x) {}
  valarray(const T* p, unsigned long n) : __v(p, p + n) {}
  valarray(initializer_list<T> il) : __v(il) {}
  valarray(const __ftl_va_ref<T>& r) : __v(r.__ix.size(), __ftl_va_uninit{}) {
    for (unsigned long i = 0; i < r.__ix.size(); i++) __v[i] = r.__d[r.__ix[i]];
  }
  valarray& operator=(const T& x) {
    for (T& e : __v) e = x;
    return *this;
  }
  valarray& operator=(initializer_list<T> il) {
    __v = __ftl_va_buf<T>(il);
    return *this;
  }
  valarray& operator=(const __ftl_va_ref<T>& r) { return *this = valarray(r); }
  unsigned long size() const { return __v.size(); }
  void resize(unsigned long n, T x = T()) { __v.assign(n, x); }
  void swap(valarray& o) noexcept { __v.swap(o.__v); }
  T& operator[](unsigned long i) { return __v[i]; }
  const T& operator[](unsigned long i) const { return __v[i]; }
  valarray operator[](slice s) const { return valarray(__ref(s)); }
  __ftl_va_ref<T> operator[](slice s) { return __ref(s); }
  valarray operator[](const gslice& g) const { return valarray(__ref(g)); }
  __ftl_va_ref<T> operator[](const gslice& g) { return __ref(g); }
  valarray operator[](const valarray<bool>& m) const { return valarray(__ref(m)); }
  __ftl_va_ref<T> operator[](const valarray<bool>& m) { return __ref(m); }
  valarray operator[](const valarray<unsigned long>& ix) const { return valarray(__ref(ix)); }
  __ftl_va_ref<T> operator[](const valarray<unsigned long>& ix) { return __ref(ix); }
  __ftl_va_ref<T> __ref(slice s) const { return {(T*)__v.data(), {s, {}}}; }
  __ftl_va_ref<T> __ref(const gslice& g) const;
  __ftl_va_ref<T> __ref(const valarray<bool>& m) const {
    __ftl_va_ref<T> r{(T*)__v.data(), {}};
    unsigned long n = 0;
    for (unsigned long i = 0; i < m.size(); i++) n += m[i];
    r.__ix.__v.reserve(n);
    for (unsigned long i = 0; i < m.size(); i++)
      if (m[i]) r.__ix.__v.push_back(i);
    return r;
  }
  __ftl_va_ref<T> __ref(const valarray<unsigned long>& ix) const {
    __ftl_va_ref<T> r{(T*)__v.data(), {}};
    r.__ix.__v.reserve(ix.size());
    for (unsigned long i = 0; i < ix.size(); i++) r.__ix.__v.push_back(ix[i]);
    return r;
  }
  T* begin() { return __v.data(); }
  T* end() { return __v.data() + __v.size(); }
  const T* begin() const { return __v.data(); }
  const T* end() const { return __v.data() + __v.size(); }
  T sum() const {
    T s = __v[0];
    for (unsigned long i = 1; i < __v.size(); i++) s += __v[i];
    return s;
  }
  T min() const { T m = __v[0]; for (const T& x : __v) if (x < m) m = x; return m; }
  T max() const { T m = __v[0]; for (const T& x : __v) if (m < x) m = x; return m; }
  valarray shift(int n) const {
    valarray r(__v.size(), __ftl_va_uninit{});
    long sz = (long)__v.size(), lo = n < -sz ? sz : n < 0 ? -(long)n : 0, hi = n > sz ? 0 : n > 0 ? sz - n : sz;
    for (long i = 0; i < lo; i++) r.__v[i] = T();
    for (long i = lo; i < hi; i++) r.__v[i] = __v[i + n];
    for (long i = hi; i < sz; i++) r.__v[i] = T();
    return r;
  }
  valarray cshift(int n) const {
    valarray r(__v.size(), __ftl_va_uninit{});
    long sz = (long)__v.size();
    if (!sz) return r;
    long k = n % sz;
    if (k < 0) k += sz;
    for (long i = 0; i < sz - k; i++) r.__v[i] = __v[i + k];
    for (long i = sz - k; i < sz; i++) r.__v[i] = __v[i + k - sz];
    return r;
  }
  valarray apply(T f(T)) const { return apply<T (*)(T)>(f); }
  valarray apply(T f(const T&)) const { return apply<T (*)(const T&)>(f); }
  template <class F> valarray apply(F f) const {
    valarray r(__v.size(), __ftl_va_uninit{});
    for (unsigned long i = 0; i < __v.size(); i++) r.__v[i] = f(__v[i]);
    return r;
  }
  valarray operator+() const { return *this; }
  valarray operator-() const { valarray r(*this); for (T& x : r.__v) x = -x; return r; }
  valarray operator~() const { valarray r(*this); for (T& x : r.__v) x = ~x; return r; }
  valarray<bool> operator!() const {
    valarray<bool> r(__v.size(), __ftl_va_uninit{});
    for (unsigned long i = 0; i < __v.size(); i++) r[i] = !__v[i];
    return r;
  }
};
template <class T, unsigned long N> valarray(const T (&)[N], unsigned long) -> valarray<T>;
template <class T> valarray(const __ftl_va_ref<T>&) -> valarray<T>;
#define __FTL_VA_BINOP(op, op_eq)                                                                                     \
  template <class T> valarray<T> operator op(const valarray<T>& a, const valarray<T>& b) {                            \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    T* pr = r.__v.data();                                                                                             \
    const T* pb = b.__v.data();                                                                                       \
    const T* pa = a.__v.data();                                                                                       \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pr[i] = pa[i] op pb[i];                                       \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T> operator op(const valarray<T>& a, const typename valarray<T>::value_type& x) {       \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    T* pr = r.__v.data();                                                                                             \
    const T* pa = a.__v.data();                                                                                       \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pr[i] = pa[i] op x;                                           \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T> operator op(const typename valarray<T>::value_type& x, const valarray<T>& a) {       \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    T* pr = r.__v.data();                                                                                             \
    const T* pa = a.__v.data();                                                                                       \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pr[i] = x op pa[i];                                           \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T>& operator op_eq(valarray<T>& a, const valarray<T>& b) {                             \
    T* p = a.__v.data();                                                                                              \
    const T* q = b.__v.data();                                                                                        \
    for (unsigned long i = 0, n = a.__v.size(); i < n; i++) p[i] op_eq q[i];                                          \
    return a;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T>& operator op_eq(valarray<T>& a, const typename valarray<T>::value_type& x) {        \
    for (T& e : a.__v) e op_eq x;                                                                                     \
    return a;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T>& operator op_eq(valarray<T>& a, const __ftl_va_ref<T>& r) { \
    return a op_eq valarray<T>(r);                                                                                    \
  }                                                                                                                   \
  template <class T> void operator op_eq(const __ftl_va_ref<T>& r, const valarray<T>& v) {                            \
    for (unsigned long i = 0; i < r.__ix.size(); i++) r.__d[r.__ix[i]] op_eq v[i];                                    \
  }                                                                                                                   \
  template <class T> void operator op_eq(const __ftl_va_ref<T>& r, const __ftl_va_ref<T>& v) { \
    r op_eq valarray<T>(v);                                                                                           \
  }
__FTL_VA_BINOP(+, +=) __FTL_VA_BINOP(-, -=) __FTL_VA_BINOP(*, *=) __FTL_VA_BINOP(/, /=)   __FTL_VA_BINOP(%, %=)
__FTL_VA_BINOP(&, &=) __FTL_VA_BINOP(|, |=) __FTL_VA_BINOP(^, ^=) __FTL_VA_BINOP(<<, <<=) __FTL_VA_BINOP(>>, >>=)
#undef __FTL_VA_BINOP
#define __FTL_VA_REUSE(op)                                                                                            \
  template <class T> valarray<T> operator op(valarray<T>&& a, const valarray<T>& b) {                                 \
    T* pa = a.__v.data();                                                                                             \
    const T* pb = b.__v.data();                                                                                       \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pa[i] = pa[i] op pb[i];                                       \
    return static_cast<valarray<T>&&>(a);                                                                             \
  }                                                                                                                   \
  template <class T> valarray<T> operator op(const valarray<T>& a, valarray<T>&& b) {                                 \
    const T* pa = a.__v.data();                                                                                       \
    T* pb = b.__v.data();                                                                                             \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pb[i] = pa[i] op pb[i];                                       \
    return static_cast<valarray<T>&&>(b);                                                                             \
  }                                                                                                                   \
  template <class T> valarray<T> operator op(valarray<T>&& a, valarray<T>&& b) {                                      \
    return static_cast<valarray<T>&&>(a) op static_cast<const valarray<T>&>(b);                                       \
  }                                                                                                                   \
  template <class T> valarray<T> operator op(valarray<T>&& a, const typename valarray<T>::value_type& x) {            \
    T* pa = a.__v.data();                                                                                             \
    const T v = x;                                                                                                    \
    for (unsigned long i = 0, n = a.size(); i < n; i++) pa[i] = pa[i] op v;                                           \
    return static_cast<valarray<T>&&>(a);                                                                             \
  }
__FTL_VA_REUSE(+) __FTL_VA_REUSE(-) __FTL_VA_REUSE(*) __FTL_VA_REUSE(/) __FTL_VA_REUSE(%)
__FTL_VA_REUSE(&) __FTL_VA_REUSE(|) __FTL_VA_REUSE(^) __FTL_VA_REUSE(<<) __FTL_VA_REUSE(>>)
#undef __FTL_VA_REUSE
#define __FTL_VA_CMP(op)                                                                                              \
  template <class T> valarray<bool> operator op(const valarray<T>& a, const valarray<T>& b) {                         \
    valarray<bool> r(a.size(), __ftl_va_uninit{});                                                                    \
    for (unsigned long i = 0; i < a.size(); i++) r[i] = a.__v[i] op b.__v[i];                                         \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<bool> operator op(const valarray<T>& a, const typename valarray<T>::value_type& x) {    \
    valarray<bool> r(a.size(), __ftl_va_uninit{});                                                                    \
    for (unsigned long i = 0; i < a.size(); i++) r[i] = a.__v[i] op x;                                                \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<bool> operator op(const typename valarray<T>::value_type& x, const valarray<T>& a) {    \
    valarray<bool> r(a.size(), __ftl_va_uninit{});                                                                    \
    for (unsigned long i = 0; i < a.size(); i++) r[i] = x op a.__v[i];                                                \
    return r;                                                                                                         \
  }
__FTL_VA_CMP(==)  __FTL_VA_CMP(!=)  __FTL_VA_CMP(<)   __FTL_VA_CMP(>)
__FTL_VA_CMP(<=)  __FTL_VA_CMP(>=)  __FTL_VA_CMP(&&)  __FTL_VA_CMP(||)
#undef __FTL_VA_CMP
#define __FTL_VA_FN(f)                                                                                                \
  template <class T> valarray<T> f(const valarray<T>& a) {                                                            \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    for (unsigned long i = 0; i < a.size(); i++) r.__v[i] = (T)f(a.__v[i]);                                           \
    return r;                                                                                                         \
  }
#define __FTL_VA_FN2(f)                                                                                               \
  template <class T> valarray<T> f(const valarray<T>& a, const valarray<T>& b) {                                      \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    for (unsigned long i = 0; i < a.size(); i++) r.__v[i] = (T)f(a.__v[i], b.__v[i]);                                 \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T> f(const valarray<T>& a, const typename valarray<T>::value_type& x) {                 \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    for (unsigned long i = 0; i < a.size(); i++) r.__v[i] = (T)f(a.__v[i], x);                                        \
    return r;                                                                                                         \
  }                                                                                                                   \
  template <class T> valarray<T> f(const typename valarray<T>::value_type& x, const valarray<T>& a) {                 \
    valarray<T> r(a.size(), __ftl_va_uninit{});                                                                       \
    for (unsigned long i = 0; i < a.size(); i++) r.__v[i] = (T)f(x, a.__v[i]);                                        \
    return r;                                                                                                         \
  }
__FTL_VA_FN(abs)   __FTL_VA_FN(sqrt) __FTL_VA_FN(exp)  __FTL_VA_FN(log)
__FTL_VA_FN(log10) __FTL_VA_FN(sin)  __FTL_VA_FN(cos)  __FTL_VA_FN(tan)
__FTL_VA_FN(asin)  __FTL_VA_FN(acos) __FTL_VA_FN(atan) __FTL_VA_FN(sinh)
__FTL_VA_FN(cosh)  __FTL_VA_FN(tanh) __FTL_VA_FN2(pow) __FTL_VA_FN2(atan2)
#undef __FTL_VA_FN2
#undef __FTL_VA_FN
template <class T> void swap(valarray<T>& a, valarray<T>& b) noexcept { a.swap(b); }
class gslice {
 public:
  unsigned long __st = 0;
  valarray<unsigned long> __len, __str;
  vector<unsigned long> __ix;
  gslice() {}
  gslice(unsigned long st, const valarray<unsigned long>& len, const valarray<unsigned long>& str)
      : __st(st), __len(len), __str(str) {
    unsigned long nd = len.size(), total = nd ? 1 : 0;
    for (unsigned long d = 0; d < nd; d++) total *= len[d];
    vector<unsigned long> idx(nd, 0);
    __ix.reserve(total);
    for (unsigned long k = 0; k < total; k++) {
      unsigned long off = st;
      for (unsigned long d = 0; d < nd; d++) off += idx[d] * str[d];
      __ix.push_back(off);
      for (long d = (long)nd - 1; d >= 0; d--) {
        if (++idx[d] < len[d]) break;
        idx[d] = 0;
      }
    }
  }
  unsigned long start() const { return __st; }
  valarray<unsigned long> size() const { return __len; }
  valarray<unsigned long> stride() const { return __str; }
};
template <class T> __ftl_va_ref<T> valarray<T>::__ref(const gslice& g) const {
  return {(T*)__v.data(), {{}, g.__ix}};
}
